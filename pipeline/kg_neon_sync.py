#!/usr/bin/env python3
"""Nightly: load the LightRAG graph into the Neon tables of the kg-lightrag branch.

Last updated: 2026-12-01 17:53 UTC · Lior with Claude (Fable 5.2) · loads the WHOLE graph (every finished paper, one snapshot;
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
  * one snapshot is kept (the newest), so the row counts in Neon are the graph's own numbers;
  * the tables follow the graph down as well as up (an entity merged or a paper removed in LightRAG leaves the
    tables too), but a snapshot with under half of the previous one's entities is treated as a damaged export
    and refused. After a deliberate large clean-up, set the repository variable KG_NEON_ALLOW_SHRINK=1 for one run.
Target guard: the address must be the kg-lightrag branch endpoint. Production and dev are refused.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import tarfile
import urllib.request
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


def full_load_write(original_write, migration_body):
    """The loader's own write step, prepared for this branch: papers may lack a `sources` row or a DOI, and the
    tables mirror the graph instead of only ever growing."""
    def write(cur, payload, keep, allow_shrink):
        cur.execute(migration_body())           # recreates any table that has gone missing (all IF NOT EXISTS)
        cur.execute("ALTER TABLE lightrag_demo.documents ALTER COLUMN source_id DROP NOT NULL, ALTER COLUMN doi DROP NOT NULL")
        cur.execute("SELECT manifest FROM lightrag_demo.batches ORDER BY created_at DESC LIMIT 1")
        latest = cur.fetchone()
        before = ((latest[0] or {}).get("expected_counts") or {}).get("entities") if latest else None
        now = payload["manifest"]["expected_counts"]["entities"]
        if before and now < SHRINK_FLOOR * before and not ALLOW_ANY_SHRINK[0]:
            LAST_PROBLEM.append(f"this export has {now} loadable entities and the tables hold {before}; a drop that large "
                                "is treated as a damaged export, so nothing was written (if it is deliberate, set the "
                                "repository variable KG_NEON_ALLOW_SHRINK=1 for one run)")
            raise ValueError("snapshot much smaller than the previous one")
        return original_write(cur, payload, keep, True)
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


def sync(archive: Path, env: Mapping[str, str], temp: Path) -> dict | None:
    """Returns a short result for the manifest, None when not configured. Raises SyncProblem on failure."""
    database_url = str(env.get("KG_NEON_DATABASE_URL", "")).strip()
    if not database_url:
        return None
    if KG_BRANCH_ENDPOINT not in database_url.split("@")[-1]:
        raise SyncProblem("KG_NEON_DATABASE_URL is not the kg-lightrag branch address; nothing was written")
    if "-pooler" in database_url.split("@")[-1]:
        raise SyncProblem("KG_NEON_DATABASE_URL must be the direct address (no '-pooler')")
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
        loader.write = full_load_write(loader.write, loader.base.migration_body)
    LAST_PROBLEM.clear()
    LAST_DOCUMENTS.clear()
    ALLOW_ANY_SHRINK[0] = str(env.get("KG_NEON_ALLOW_SHRINK", "")).strip().lower() in ("1", "true", "yes")
    try:
        result = loader.run(workspace, env_file, ledger, apply=True, keep=1)
    finally:
        env_file.unlink(missing_ok=True)
    status = result.get("status")
    summary = {"status": status, "batch_id": result.get("batch_id"), "counts": result.get("counts"),
               "pruned_batches": result.get("pruned_batches")}
    summary["documents"] = dict(LAST_DOCUMENTS)
    if isinstance(result.get("skipped"), dict):      # counts only: graph totals, items left out and why
        summary["skipped"] = result["skipped"]
    if status not in ("synced", "unchanged", "skipped_lightrag_busy"):
        if LAST_PROBLEM:
            raise SyncProblem("The Neon tables were left as they were: " + LAST_PROBLEM[0])
        detail = result.get("error") or result.get("where") or ""
        raise SyncProblem(f"The Neon table load ended as '{status}' {detail}".strip())
    return summary
