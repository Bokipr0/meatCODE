#!/usr/bin/env python3
"""Nightly: load the LightRAG graph into the Neon tables of the kg-lightrag branch.

Last updated: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · first version (Lior: "upload the existing chunks,
embeddings, entities, relations, evidence to the Neon lightrag branch and keep the tables updated").

Runs inside the nightly backup job, on the graph archive that job has just downloaded and checked. It unpacks
the archive, fetches the intake worker's ledger (the DOI of each paper), and hands both to the existing loader
`sync_lightrag_to_neon.py`, which writes one complete snapshot batch into schema `knowledge_graph`
(batches, documents, chunks, entities, relations, evidence, embeddings) and keeps the newest three.

What the loader does and does not upload (its rules, unchanged):
  * only papers whose DOI matches exactly one row of that database's `sources` table; the rest are counted as skipped;
  * a node or link only when all its evidence comes from such papers;
  * vectors are copied as stored (BGE-M3, 1024-d); no raw chunk text is uploaded.
Target guard: the address must be the kg-lightrag branch endpoint. Production and dev are refused.
"""
from __future__ import annotations

import os
import re
import sys
import tarfile
import urllib.request
from collections import Counter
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
    try:
        result = loader.run(workspace, env_file, ledger, apply=True, keep=3)
    finally:
        env_file.unlink(missing_ok=True)
    status = result.get("status")
    summary = {"status": status, "batch_id": result.get("batch_id"), "counts": result.get("counts"),
               "pruned_batches": result.get("pruned_batches")}
    skipped = result.get("skipped")
    if isinstance(skipped, dict):
        reasons = Counter(str(v) for v in skipped.values()) if all(not isinstance(v, (dict, list)) for v in skipped.values()) else None
        summary["skipped"] = dict(reasons) if reasons is not None else {k: (len(v) if hasattr(v, "__len__") else v) for k, v in skipped.items()}
    if status not in ("synced", "unchanged", "skipped_lightrag_busy"):
        detail = result.get("error") or result.get("where") or ""
        raise SyncProblem(f"The Neon table load ended as '{status}' {detail}".strip())
    return summary
