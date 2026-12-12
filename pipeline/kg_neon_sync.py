#!/usr/bin/env python3
"""Keep the Neon tables of the kg-lightrag branch equal to the LightRAG graph.

Two callers, one code path:
  * every hour, on its own (`python3 pipeline/kg_neon_sync.py`, workflow "Knowledge graph to Neon"): asks the
    intake service how large the graph is, compares with what the tables hold, and only when they differ
    downloads the graph and writes the rows that changed. So each paper added to the graph reaches Neon
    within about an hour without anyone doing anything (Lior, 2026-12-01: "autonomous, initiated each time a
    document is added to the LightRAG knowledge graph");
  * every night, inside the backup job (`sync()` on the archive that job has just stored), which compares the
    full content and so also catches changes that leave the graph's size unchanged.

Last updated: 2026-12-01 18:25 UTC · Lior with Claude (Fable 5.2) · runs hourly on its own and updates changed rows in place
(Lior: "autonomous, initiated each time a document is added") · prev: loads the WHOLE graph (every finished paper, one snapshot;
Lior: "sync all the missing information from the graph") · prev: first version (Lior: "upload the existing chunks,
embeddings, entities, relations, evidence to the Neon lightrag branch and keep the tables updated").

Runs inside the nightly backup job, on the graph archive that job has just downloaded and checked. It unpacks
the archive, fetches the intake worker's ledger (the DOI of each paper), and hands both to the existing loader
`sync_lightrag_to_neon.py`, which writes one complete snapshot batch into schema `knowledge_graph`
(batches, documents, chunks, entities, relations, evidence, embeddings).

What is uploaded on this branch (changed 2026-12-01, Lior: "sync all the missing information from the graph"):
  * EVERY paper LightRAG has finished, not only those with a row in `sources`. A paper's DOI comes from the
    intake ledger when known; its `sources` row is attached when exactly one matches; both may be empty.
    (The dev projection keeps the stricter rule; that is why the two functions below replace the loader's.)
  * a node or link when all its evidence chunks belong to finished papers; the rest are counted, not written;
  * vectors are copied as stored (BGE-M3, 1024-d); no raw chunk text is uploaded;
  * one snapshot is kept, so the row counts in Neon are the graph's own numbers. It is updated in place: only
    rows that are new, changed or gone are written (a new paper touches a few hundred rows, not all of them);
  * the tables follow the graph down as well as up (an entity merged or a paper removed in LightRAG leaves the
    tables too), but a snapshot with under half of the previous one's entities is treated as a damaged export
    and refused. After a deliberate large clean-up, set the repository variable KG_NEON_ALLOW_SHRINK=1 for one run.
Target guard: the address must be the kg-lightrag branch endpoint. Production and dev are refused.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

sys.path.insert(0, str(Path(__file__).resolve().parent))

KG_BRANCH_ENDPOINT = "ep-lucky-base-almg2v17"       # Neon branch kg-lightrag (br-crimson-fog-alm2s63w)
# On this branch the tables live in schema `knowledge_graph` (renamed from lightrag_demo on 2026-12-01, Lior:
# "it is not a demo anymore"). The loader's SQL still says lightrag_demo (dev keeps that name), so every
# statement sent to this branch has the schema name swapped on the way out.
LOADER_SCHEMA, BRANCH_SCHEMA = "lightrag_demo", "knowledge_graph"
_SCHEMA_TEXT = re.compile(r"\b%s\b" % LOADER_SCHEMA)
_SCHEMA_BYTES = re.compile(rb"\b%s\b" % LOADER_SCHEMA.encode())


def to_branch_schema(query):
    """The same statement, addressed to the branch's schema. Index and lock names (lightrag_demo_...) are untouched."""
    if isinstance(query, bytes):
        return _SCHEMA_BYTES.sub(BRANCH_SCHEMA.encode(), query)
    if isinstance(query, str):
        return _SCHEMA_TEXT.sub(BRANCH_SCHEMA, query)
    return query


LAST_DOCUMENTS: dict = {}

# Papers that entered the graph before the cloud intake existed, so the intake ledger does not know them.
# LightRAG file name -> DOI (public identifiers; from the earlier local worker ledger and the October import).
EARLIER_PAPER_DOIS = {
    "275.tei.xml": "10.1111/1541-4337.70318",
    "857.tei.xml": "10.1371/journal.pone.0325622",
    "833.tei.xml": "10.3389/fnut.2026.1791530",
    "doi-facad5af9d3cfaee0333.txt": "10.17113/ftb.62.02.24.8356",
    "doi-05f33602b4226546d780.txt": "10.4014/jmb.2312.12049",
    "doi-ee099d7367cc060f950e.txt": "10.21203/rs.3.rs-9195775/v1",
    "doi-a41556d4f087330dbbaa.txt": "10.3389/fnut.2025.1638121",
    "doi-1783b8ce56ef2c1c4a87.txt": "10.21203/rs.3.rs-9037636/v1",
    "doi-7be1f2e1d79d7bee6772.txt": "10.5851/kosfa.2024.e129",
    "doi-2bdd786e3a23a9840264.txt": "10.1371/journal.pone.0345657",
    "doi-76b20ef50a00f17b2639.txt": "10.3390/foods14193400",
    "doi-6af94a9a5b987e645ea1.txt": "10.3390/foods13111688",
    "doi-265ebd0f7a5af49385ec.txt": "10.3390/toxics13110986",
    "doi-2efea659bdcc529348a9.txt": "10.3390/foods14111881",
    "doi-d02d19ab98a7776665f4.txt": "10.5851/kosfa.2024.e124",
    "doi-163231e13a4283d92932.txt": "10.1016/j.fochx.2023.101113",
    "doi-2cf20cd9656e870b6f26.txt": "10.1016/j.fochx.2026.103935",
    "doi-75abf73e09434bce79b7.txt": "10.1016/j.fochx.2024.101570",
}


def all_documents(workspace, ledger):
    """({document: {doi, via}}, {document: reason}) for every paper LightRAG has finished. A paper still being
    processed is left out of this snapshot (its half-written items fail the evidence check) instead of
    stopping the whole load, so the load also works while the queue is running."""
    statuses = json.loads((Path(workspace) / "rag_storage" / "kv_store_doc_status.json").read_text())
    by_source = {}
    if ledger and Path(ledger).exists():
        con = sqlite3.connect(f"file:{ledger}?mode=ro", uri=True)
        try:
            by_source = {name: re.sub(r"^https?://(?:dx\.)?doi.org/", "", (doi or "").strip().lower())
                         for name, doi in con.execute("SELECT source_id, paper_doi FROM papers WHERE source_id IS NOT NULL "
                                                      "AND paper_doi IS NOT NULL AND status='processed'")}
        except sqlite3.Error:
            by_source = {}
        finally:
            con.close()
    docs, skipped = {}, {}
    for key, row in statuses.items():
        if not isinstance(row, dict) or row.get("status") != "processed":
            skipped[key] = "not_finished_in_lightrag"
            continue
        name = Path(row.get("file_path") or "").name
        if by_source.get(name):
            docs[key] = {"doi": by_source[name], "via": "worker_ledger"}
        elif name in EARLIER_PAPER_DOIS:
            docs[key] = {"doi": EARLIER_PAPER_DOIS[name], "via": "earlier_record"}
        else:
            docs[key] = {"doi": None, "via": "doi_unknown"}
    return docs, skipped


def resolve_all(cur, docs):
    """Keep every document; attach the `sources` row when its DOI matches exactly one. Nothing is skipped here."""
    mapped, matched = {}, 0
    for key, meta in docs.items():
        source_id = None
        if meta.get("doi"):
            cur.execute("SELECT id FROM sources WHERE lower(regexp_replace(btrim(doi), "
                        "'^https?://(dx\\.)?doi.org/', '')) = %s", (meta["doi"],))
            ids = cur.fetchall()
            if len(ids) == 1:
                source_id = ids[0][0]
                matched += 1
        mapped[key] = dict(meta, source_id=source_id)
    LAST_DOCUMENTS.clear()
    LAST_DOCUMENTS.update(loaded=len(mapped), with_doi=sum(1 for m in mapped.values() if m["doi"]), matched_to_a_source=matched)
    return mapped, {}


SHRINK_FLOOR = 0.5          # a new snapshot below this share of the previous one's entities is refused ...
ALLOW_ANY_SHRINK = [False]  # ... unless KG_NEON_ALLOW_SHRINK=1 says the drop is deliberate
LAST_PROBLEM: list = []
LAST_CHANGES: dict = {}
LOCK_KEY = "meatcode_lightrag_demo_import"      # the loader's own lock: two loads never interleave
GRAPH_TABLES = ("batches", "documents", "chunks", "entities", "relations", "embeddings", "evidence")
_MISSING = object()


def _md5(text) -> str:
    return hashlib.md5((text or "").encode()).hexdigest()


def diff_rows(stored: dict, wanted: dict):
    """(keys to write, keys to remove). A key is written when it is new or its value differs."""
    return [k for k, v in wanted.items() if stored.get(k, _MISSING) != v], [k for k in stored if k not in wanted]


def live_update(cur, payload, label) -> dict:
    """Bring the one snapshot in the tables (batch `label`) to the content of this export, writing only rows that
    are new, changed or gone. Same rows and values as a full load would write; verified by comparing both.
    New and changed rows go in parent-first, removals child-first, so every reference holds at each step."""
    from psycopg2.extras import execute_values, Json
    cur.execute("SET LOCAL statement_timeout = '180s'")

    def stored(query):
        cur.execute(query, (label,))
        return cur.fetchall()

    docs = {k: (v["source_id"], v["doi"]) for k, v in payload["docs"].items()}
    chunks = {k: (v["full_doc_id"], v.get("chunk_order_index")) for k, v in payload["chunks"].items()}
    entities = {k: (v.get("entity_type"), _md5(v.get("description", ""))) for k, v in payload["entities"].items()}
    items, relations, relation_rows, records = {}, {}, {}, {}
    for r in payload["records"]:
        records[r["item_id"]] = r
        items[r["item_id"]] = (r["kind"], r["entity_id"], r["relation_id"], r["content_sha256"])
        if r["kind"] == "relation":
            row, g = r["row"], r["row"]["graph"]
            full = (row["src_id"], row["tgt_id"], g.get("description", ""), g.get("keywords"), float(g.get("weight") or 0))
            relation_rows[r["relation_id"]] = full
            relations[r["relation_id"]] = (full[0], full[1], _md5(full[2]), full[3], full[4])
    evidence = {(i, c) for _, i, c in payload["evidence"]}

    have_docs = {k: (a, b) for k, a, b in stored("SELECT document_id, source_id, doi FROM knowledge_graph.documents WHERE batch_id=%s")}
    have_chunks = {k: (a, b) for k, a, b in stored("SELECT chunk_id, document_id, chunk_order FROM knowledge_graph.chunks WHERE batch_id=%s")}
    have_entities = {k: (a, b) for k, a, b in stored("SELECT entity_id, entity_type, md5(description) FROM knowledge_graph.entities WHERE batch_id=%s")}
    have_relations = {k: (a, b, c, d, e) for k, a, b, c, d, e in stored(
        "SELECT relation_id, source_entity, target_entity, md5(description), keywords, weight FROM knowledge_graph.relations WHERE batch_id=%s")}
    have_items = {k: (a, b, c, d) for k, a, b, c, d in stored(
        "SELECT item_id, kind, entity_id, relation_id, content_sha256 FROM knowledge_graph.embeddings WHERE batch_id=%s")}
    have_evidence = {(i, c) for i, c in stored("SELECT item_id, chunk_id FROM knowledge_graph.evidence WHERE batch_id=%s")}

    written, removed = {}, {}
    write, removed["documents"] = diff_rows(have_docs, docs)
    if write:
        execute_values(cur, "INSERT INTO knowledge_graph.documents VALUES %s ON CONFLICT (batch_id, document_id) "
                            "DO UPDATE SET source_id=EXCLUDED.source_id, doi=EXCLUDED.doi", [(label, k) + docs[k] for k in write])
    written["documents"] = len(write)
    write, removed["chunks"] = diff_rows(have_chunks, chunks)
    if write:
        execute_values(cur, "INSERT INTO knowledge_graph.chunks VALUES %s ON CONFLICT (batch_id, chunk_id) "
                            "DO UPDATE SET document_id=EXCLUDED.document_id, chunk_order=EXCLUDED.chunk_order", [(label, k) + chunks[k] for k in write])
    written["chunks"] = len(write)
    write, removed["entities"] = diff_rows(have_entities, entities)
    if write:
        execute_values(cur, "INSERT INTO knowledge_graph.entities VALUES %s ON CONFLICT (batch_id, entity_id) "
                            "DO UPDATE SET entity_type=EXCLUDED.entity_type, description=EXCLUDED.description",
                       [(label, k, payload["entities"][k].get("entity_type"), payload["entities"][k].get("description", "")) for k in write])
    written["entities"] = len(write)
    write, removed["relations"] = diff_rows(have_relations, relations)
    if write:
        execute_values(cur, "INSERT INTO knowledge_graph.relations VALUES %s ON CONFLICT (batch_id, relation_id) DO UPDATE SET "
                            "source_entity=EXCLUDED.source_entity, target_entity=EXCLUDED.target_entity, description=EXCLUDED.description, "
                            "keywords=EXCLUDED.keywords, weight=EXCLUDED.weight", [(label, k) + relation_rows[k] for k in write])
    written["relations"] = len(write)
    write, removed["embeddings"] = diff_rows(have_items, items)
    if write:
        execute_values(cur, "INSERT INTO knowledge_graph.embeddings(batch_id,item_id,kind,entity_id,relation_id,content,content_sha256,embedding) "
                            "VALUES %s ON CONFLICT (batch_id, item_id) DO UPDATE SET kind=EXCLUDED.kind, entity_id=EXCLUDED.entity_id, "
                            "relation_id=EXCLUDED.relation_id, content=EXCLUDED.content, content_sha256=EXCLUDED.content_sha256, embedding=EXCLUDED.embedding",
                       [(label, k, records[k]["kind"], records[k]["entity_id"], records[k]["relation_id"], records[k]["content"],
                         records[k]["content_sha256"], records[k]["embedding"]) for k in write], page_size=100)
    written["embeddings"] = len(write)
    new_pairs, old_pairs = sorted(evidence - have_evidence), sorted(have_evidence - evidence)
    if new_pairs:
        execute_values(cur, "INSERT INTO knowledge_graph.evidence VALUES %s", [(label, i, c) for i, c in new_pairs], page_size=500)
    written["evidence"] = len(new_pairs)
    if old_pairs:
        execute_values(cur, "DELETE FROM knowledge_graph.evidence e USING (VALUES %s) AS gone(batch_id, item_id, chunk_id) "
                            "WHERE e.batch_id=gone.batch_id AND e.item_id=gone.item_id AND e.chunk_id=gone.chunk_id",
                       [(label, i, c) for i, c in old_pairs], page_size=500)
    for table, column in (("embeddings", "item_id"), ("relations", "relation_id"), ("entities", "entity_id"),
                          ("chunks", "chunk_id"), ("documents", "document_id")):
        if removed[table]:
            cur.execute(f"DELETE FROM knowledge_graph.{table} WHERE batch_id=%s AND {column} = ANY(%s)", (label, list(removed[table])))
    removed = dict({k: len(v) for k, v in removed.items()}, evidence=len(old_pairs))

    manifest = dict(payload["manifest"], kind="live_mirror", content_id=payload["batch"],
                    synced_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    cur.execute("UPDATE knowledge_graph.batches SET manifest=%s WHERE batch_id=%s", (Json(manifest), label))
    for table, expected in payload["manifest"]["expected_counts"].items():
        if table not in GRAPH_TABLES:
            raise ValueError("Unexpected table in the counts")
        cur.execute("SELECT count(*) FROM knowledge_graph." + table + " WHERE batch_id=%s", (label,))
        if cur.fetchone()[0] != expected:
            raise ValueError("Reconciliation failed for " + table)
    cur.execute("SELECT count(*) FROM knowledge_graph.embeddings WHERE batch_id=%s AND vector_dims(embedding)<>1024", (label,))
    if cur.fetchone()[0]:
        raise ValueError("Unexpected stored vector dimension")
    return {"written": sum(written.values()), "removed": sum(removed.values()),
            "by_table": {t: [written.get(t, 0), removed.get(t, 0)] for t in GRAPH_TABLES[1:] if written.get(t) or removed.get(t)}}


def mirror_write(original_write, migration_body):
    """The write step for this branch. The tables hold one snapshot that follows the graph: papers may lack a
    `sources` row or a DOI, rows are updated in place, and the snapshot may shrink (within SHRINK_FLOOR).
    The loader's own full write is used only when the tables are empty or hold several snapshots."""
    def write(cur, payload, keep, allow_shrink):
        cur.execute("SELECT count(*) FROM information_schema.columns WHERE table_schema=%s AND column_name='batch_id' "
                    "AND table_name = ANY(%s)", (BRANCH_SCHEMA, list(GRAPH_TABLES)))
        if cur.fetchone()[0] != len(GRAPH_TABLES):
            cur.execute(migration_body())       # recreates any table that has gone missing (all IF NOT EXISTS)
        cur.execute("SELECT count(*) FROM information_schema.columns WHERE table_schema=%s AND table_name='documents' "
                    "AND column_name IN ('source_id', 'doi') AND is_nullable='NO'", (BRANCH_SCHEMA,))
        if cur.fetchone()[0]:
            cur.execute("ALTER TABLE lightrag_demo.documents ALTER COLUMN source_id DROP NOT NULL, ALTER COLUMN doi DROP NOT NULL")
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (LOCK_KEY,))
        cur.execute("SELECT batch_id, manifest FROM lightrag_demo.batches ORDER BY created_at DESC, batch_id")
        snapshots = cur.fetchall()
        before = ((snapshots[0][1] or {}).get("expected_counts") or {}).get("entities") if snapshots else None
        now = payload["manifest"]["expected_counts"]["entities"]
        if before and now < SHRINK_FLOOR * before and not ALLOW_ANY_SHRINK[0]:
            LAST_PROBLEM.append(f"this export has {now} loadable entities and the tables hold {before}; a drop that large "
                                "is treated as a damaged export, so nothing was written (if it is deliberate, set the "
                                "repository variable KG_NEON_ALLOW_SHRINK=1 for one run)")
            raise ValueError("snapshot much smaller than the previous one")
        if len(snapshots) != 1:
            return original_write(cur, payload, keep, True)
        label, manifest = snapshots[0]
        if payload["batch"] in (label, (manifest or {}).get("content_id")):
            return "unchanged", []
        LAST_CHANGES.update(live_update(cur, payload, label))
        return "synced", []
    write.full_load = True
    return write


def branch_connect(env_file: Path):
    """Connection to the kg-lightrag branch whose cursors rewrite the schema name. Refuses any other database."""
    import psycopg2
    import psycopg2.extensions
    url = ""
    for line in Path(env_file).read_text().splitlines():
        if line.startswith("DATABASE_URL="):
            url = line.split("=", 1)[1].strip()
    if KG_BRANCH_ENDPOINT not in url.split("@")[-1]:
        raise ValueError("Refusing: target is not the kg-lightrag branch")

    class BranchCursor(psycopg2.extensions.cursor):
        def execute(self, query, vars=None):
            return super().execute(to_branch_schema(query), vars)

        def mogrify(self, query, vars=None):
            return super().mogrify(to_branch_schema(query), vars)

    return psycopg2.connect(url, connect_timeout=15, cursor_factory=BranchCursor)


class SyncProblem(RuntimeError):
    """A precondition failed; the message is safe to show (never contains an address or key)."""


def unpack(archive: Path, workspace: Path) -> Path:
    """Unpack the graph archive as <workspace>/rag_storage, refusing anything that is not a plain file inside it."""
    storage = workspace / "rag_storage"
    storage.mkdir(parents=True)
    with tarfile.open(archive, "r:gz") as source:
        for member in source:
            name = Path(member.name)
            if not member.isfile() or name.is_absolute() or ".." in name.parts:
                continue
            target = storage / name.name            # the loader reads the storage files from the top level
            with source.extractfile(member) as data, target.open("wb") as out:
                while True:
                    block = data.read(1 << 20)
                    if not block:
                        break
                    out.write(block)
    # The loader checks the workspace's embedding settings. The cloud service names the same model
    # "BAAI/bge-m3" (hosted); its vectors were verified identical to the local "bge-m3:latest" ones.
    (workspace / ".env").write_text("EMBEDDING_MODEL=bge-m3:latest\nEMBEDDING_DIM=1024\n")
    return storage


def fetch_ledger(url: str, key: str, target: Path) -> None:
    if not url.startswith("https://"):
        raise SyncProblem("KG_LEDGER_URL must be an https address")
    try:
        request = urllib.request.Request(url, headers={"X-Intake-Key": key})
        with urllib.request.urlopen(request, timeout=120) as response, target.open("wb") as out:
            out.write(response.read(200_000_001))
    except urllib.error.HTTPError as exc:
        raise SyncProblem(f"The ledger download answered HTTP {exc.code}") from None
    except OSError as exc:
        raise SyncProblem(f"The ledger download is unreachable ({type(exc).__name__})") from None
    if target.read_bytes()[:16] != b"SQLite format 3\x00":
        raise SyncProblem("The ledger download is not a database file")


def checked_database_url(env: Mapping[str, str]) -> str:
    """The kg-lightrag branch address, or "" when not configured. Any other database is refused."""
    database_url = str(env.get("KG_NEON_DATABASE_URL", "")).strip()
    if not database_url:
        return ""
    if KG_BRANCH_ENDPOINT not in database_url.split("@")[-1]:
        raise SyncProblem("KG_NEON_DATABASE_URL is not the kg-lightrag branch address; nothing was written")
    if "-pooler" in database_url.split("@")[-1]:
        raise SyncProblem("KG_NEON_DATABASE_URL must be the direct address (no '-pooler')")
    return database_url


def sync(archive: Path, env: Mapping[str, str], temp: Path) -> dict | None:
    """Returns a short result for the manifest, None when not configured. Raises SyncProblem on failure."""
    database_url = checked_database_url(env)
    if not database_url:
        return None
    key = str(env.get("KG_EXPORT_KEY", "")).strip()
    ledger_url = str(env.get("KG_LEDGER_URL", "")).strip() or str(env.get("KG_EXPORT_URL", "")).replace("/api/kg-export", "/api/ledger-export")
    workspace = temp / "kg-workspace"
    unpack(archive, workspace)
    ledger = temp / "papers.sqlite"
    fetch_ledger(ledger_url, key, ledger)
    env_file = temp / "kg-neon.env"
    env_file.touch(mode=0o600)
    env_file.write_text(f"DATABASE_URL={database_url}\n")
    try:
        import sync_lightrag_to_neon as loader
    except ImportError as exc:
        raise SyncProblem(f"The loader could not be imported ({exc.name})") from None
    loader.DEV_ENDPOINT = KG_BRANCH_ENDPOINT        # same guard, pointed at the kg-lightrag branch
    loader.connect = branch_connect                 # and its statements addressed to schema knowledge_graph
    loader.document_dois = all_documents            # every finished paper ...
    loader.resolve_sources = resolve_all            # ... with or without a row in `sources`
    if not getattr(loader.write, "full_load", False):
        loader.write = mirror_write(loader.write, loader.base.migration_body)
    LAST_PROBLEM.clear()
    LAST_DOCUMENTS.clear()
    LAST_CHANGES.clear()
    ALLOW_ANY_SHRINK[0] = str(env.get("KG_NEON_ALLOW_SHRINK", "")).strip().lower() in ("1", "true", "yes")
    try:
        result = loader.run(workspace, env_file, ledger, apply=True, keep=1)
    finally:
        env_file.unlink(missing_ok=True)
    status = result.get("status")
    summary = {"status": status, "batch_id": result.get("batch_id"), "counts": result.get("counts"),
               "pruned_batches": result.get("pruned_batches")}
    summary["documents"] = dict(LAST_DOCUMENTS)
    if LAST_CHANGES:                                 # rows written and removed by an in-place update
        summary["changes"] = dict(LAST_CHANGES)
    if isinstance(result.get("skipped"), dict):      # counts only: graph totals, items left out and why
        summary["skipped"] = result["skipped"]
    if status not in ("synced", "unchanged", "skipped_lightrag_busy"):
        if LAST_PROBLEM:
            raise SyncProblem("The Neon tables were left as they were: " + LAST_PROBLEM[0])
        detail = result.get("error") or result.get("where") or ""
        raise SyncProblem(f"The Neon table load ended as '{status}' {detail}".strip())
    return summary


# ---------------------------------------------------------------------------------------------------------
# Hourly, on its own: has the graph changed since the tables were last written? Only then download and write.

def graph_state(export_url: str, key: str) -> dict | None:
    """What LightRAG holds right now, as the intake service reports it: finished papers, nodes, links.
    None when it cannot be read at this moment (a restart or a deploy); a refused key is a real problem."""
    if not export_url.startswith("https://") or "/api/kg-export" not in export_url:
        raise SyncProblem("KG_EXPORT_URL must be the https address of the intake's /api/kg-export")
    request = urllib.request.Request(export_url.replace("/api/kg-export", "/api/status"), headers={"X-Intake-Key": key})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            graph = (json.loads(response.read(5_000_000)) or {}).get("graph") or {}
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise SyncProblem(f"The intake service refused the machine key (HTTP {exc.code})") from None
        return None
    except (OSError, ValueError):
        return None
    if not graph.get("ok") or graph.get("processed") is None:
        return None
    counted = bool(graph.get("nodes")) and not graph.get("truncated")
    return {"papers": int(graph["processed"]), "entities": int(graph["nodes"]) if counted else None,
            "relations": int(graph.get("edges") or 0) if counted else None}


def stored_state(database_url: str) -> dict | None:
    """What the tables hold, from the snapshot's own record. None when that cannot be read (then a sync is tried)."""
    try:
        import psycopg2
        connection = psycopg2.connect(database_url, connect_timeout=15)
    except Exception:  # noqa: BLE001 - never show connection errors (they can carry the address)
        return None
    try:
        connection.set_session(readonly=True)
        with connection.cursor() as cur:
            cur.execute(f"SELECT manifest FROM {BRANCH_SCHEMA}.batches ORDER BY created_at DESC, batch_id LIMIT 2")
            rows = cur.fetchall()
        if len(rows) != 1:
            return None
        manifest = rows[0][0] or {}
        totals = (manifest.get("skipped") or {}).get("graph_totals") or {}
        return {"papers": int(manifest["expected_counts"]["documents"]), "entities": int(totals["entities"]),
                "relations": int(totals["relations"])}
    except Exception:  # noqa: BLE001
        return None
    finally:
        connection.close()


def same_state(live: dict, stored: dict) -> bool:
    """Same finished papers, and (when LightRAG could count them) the same number of nodes and links."""
    if live["papers"] != stored["papers"]:
        return False
    return live["entities"] is None or (live["entities"], live["relations"]) == (stored["entities"], stored["relations"])


def result_line(result: Mapping[str, object]) -> str:
    counts, totals = result.get("counts") or {}, (result.get("skipped") or {}).get("graph_totals") or {}
    line = (f"{counts.get('documents')} papers, {counts.get('entities')} of {totals.get('entities')} entities, "
            f"{counts.get('relations')} of {totals.get('relations')} relations")
    changes = result.get("changes")
    if isinstance(changes, dict):
        line += f"; {changes.get('written')} rows added or changed, {changes.get('removed')} removed"
    return line


def main(env: Mapping[str, str] | None = None) -> int:
    env = dict(os.environ if env is None else env)
    on_github = env.get("GITHUB_ACTIONS") == "true"

    def say(level: str, title: str, text: str) -> None:
        print(f"::{level} title={title}::{text}" if on_github else f"{title}: {text}")

    try:
        database_url = checked_database_url(env)
        export_url, key = str(env.get("KG_EXPORT_URL", "")).strip(), str(env.get("KG_EXPORT_KEY", "")).strip()
        missing = [name for name, value in (("KG_NEON_DATABASE_URL", database_url), ("KG_EXPORT_URL", export_url), ("KG_EXPORT_KEY", key)) if not value]
        if missing:
            raise SyncProblem("Not set up: " + ", ".join(missing) + " missing in the repository's Actions settings")
        live = graph_state(export_url, key)
        if live is None:
            say("warning", "Graph not readable just now", "LightRAG did not report its size (restarting or busy), so nothing was "
                                                          "changed. The next run tries again.")
            return 0
        stored = stored_state(database_url)
        if stored and same_state(live, stored) and str(env.get("KG_NEON_FORCE", "")).strip() != "1":
            say("notice", "No change", f"Neon already holds the graph: {stored['papers']} papers, {stored['entities']} entities, "
                                       f"{stored['relations']} relations.")
            return 0
        import nightly_s3_backup as backup
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder) / "kg.tar.gz"
            try:
                backup.download_graph_archive(export_url, key, archive)
            except backup.BackupError as exc:
                raise SyncProblem(backup.public_summary(exc)) from None
            result = sync(archive, env, Path(folder))
        title = "Neon tables updated" if result.get("status") == "synced" else "No change in content"
        say("notice", title, result_line(result))
        return 0
    except SyncProblem as exc:
        say("error", "Graph to Neon failed", str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
