# Last updated: 2026-12-08 22:22 UTC · Claude (Opus 5.5) · restore_inbox(): an empty disk gets its unfinished papers' PDFs back from Neon; fetch_pdf(): one PDF from Neon for a reviewer · prior: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · each row also carries the paper's pipeline status, DOI and reason, copied from the worker ledger · prev Claude (Opus 5.5) · original intake PDFs stored in Neon (kg-lightrag branch) before parsing
"""Store every PDF the intake accepts in Neon: knowledge_graph.pdf_source on the kg-lightrag branch.

* store_now(): called by the upload handler BEFORE the file is moved into the inbox, so a PDF is in Neon before
  the worker can start parsing it. A Neon problem never refuses an upload: the file is still queued and the
  background sync stores it later.
* sync_loop(): on start and every few minutes (or right after a failed store_now) it stores any accepted PDF
  that is not in Neon yet — this also backfills everything received before this feature existed.
* sync_statuses(): on every sync it copies each paper's state from the worker ledger into its row:
  graph_status = waiting | in_progress | in_graph | duplicate | held_for_review | failed, plus the DOI GROBID
  found and the reason for a hold or failure. Rows that existed before are filled the same way.
* restore_inbox(): when the disk is rebuilt from Neon (disk_mirror.py), the PDFs of every paper that is not in the
  graph or a duplicate (waiting, in progress, held for review, failed) go back into the inbox, checked by sha256.
* fetch_pdf(): one PDF from Neon, for a reviewer, when the disk no longer holds it.
* Off when KG_PDF_DATABASE_URL is not set. Never logs the URL or credentials.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from pathlib import Path

URL_ENV = "KG_PDF_DATABASE_URL"
INSERT = ("INSERT INTO knowledge_graph.pdf_source (sha256, file_name, uploader, rights, size_bytes, pdf, received_at) "
          "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (sha256) DO NOTHING")
_wake = threading.Event()
_state = {"stored": None, "missing_files": 0, "last_sync": None, "last_error": None, "statuses": None}
# Worker ledger status -> the word stored in Neon. Anything else the worker is still busy with is "in_progress".
STATUS_OF = {"processed": "in_graph", "duplicate": "duplicate", "review_required": "held_for_review", "failed": "failed"}


def configured() -> bool:
    return bool(os.environ.get(URL_ENV, "").strip())


def _connect():
    import psycopg2
    return psycopg2.connect(os.environ[URL_ENV].strip(), connect_timeout=20, application_name="meatcode-kg-intake")


def _insert(con, meta: dict, body: bytes) -> None:
    import psycopg2
    if hashlib.sha256(body).hexdigest() != meta.get("sha256"):
        raise ValueError("content does not match its recorded sha256")
    with con.cursor() as cur:
        cur.execute(INSERT, (meta["sha256"], meta["file"], meta.get("uploader") or None, meta.get("rights") or None,
                             len(body), psycopg2.Binary(body), meta.get("received_at")))
    con.commit()


def _note_error(where: str, error: Exception) -> None:
    _state["last_error"] = f"{where}: {type(error).__name__}"
    print(f"pdf-store {where}: {type(error).__name__}; will retry", flush=True)   # class name only, never the URL


def store_now(meta: dict, body: bytes) -> bool:
    """Store one accepted upload. True = in Neon now. False = not configured or failed (sync retries)."""
    if not configured():
        return False
    try:
        con = _connect()
        try:
            _insert(con, meta, body)
        finally:
            con.close()
        return True
    except Exception as error:  # noqa: BLE001 — an upload must never fail because Neon is unavailable
        _note_error("store", error)
        _wake.set()
        return False


def ledger_states(ledger: Path | None) -> dict[str, tuple[str, str | None, str | None]]:
    """sha256 -> (graph_status, doi, reason) from the worker's ledger. Empty when there is no ledger yet."""
    if not ledger or not Path(ledger).is_file():
        return {}
    con = sqlite3.connect(f"file:{ledger}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT pdf_sha256, status, paper_doi, reason FROM papers").fetchall()
    except sqlite3.Error:
        return {}
    finally:
        con.close()
    return {sha: (STATUS_OF.get(status, "in_progress"), doi or None, (reason or "")[:300] or None) for sha, status, doi, reason in rows}


def sync_statuses(con, ledger: Path | None) -> int:
    """Bring every Neon row's status, DOI and reason in line with the ledger. Returns how many rows changed."""
    states = ledger_states(ledger)
    with con.cursor() as cur:
        cur.execute("SELECT sha256, graph_status, doi, status_detail FROM knowledge_graph.pdf_source")
        current = {row[0]: (row[1], row[2], row[3]) for row in cur}
    changed, counts = 0, {}
    for sha, have in current.items():
        want = states.get(sha, ("waiting", None, None))
        counts[want[0]] = counts.get(want[0], 0) + 1
        if want != have:
            with con.cursor() as cur:
                cur.execute("UPDATE knowledge_graph.pdf_source SET graph_status=%s, doi=%s, status_detail=%s, status_updated_at=now() "
                            "WHERE sha256=%s", (want[0], want[1], want[2], sha))
            changed += 1
    con.commit()
    _state["statuses"] = counts
    if changed:
        print(f"pdf-store sync: updated the status of {changed} paper(s) in Neon", flush=True)
    return changed


def sync_once(prov: Path, inbox: Path, ledger: Path | None = None) -> int:
    """Store every accepted PDF (provenance record + file in the inbox) that Neon does not have. Returns how many."""
    con = _connect()
    added = missing = 0
    try:
        with con.cursor() as cur:
            cur.execute("SELECT sha256 FROM knowledge_graph.pdf_source")
            have = {row[0] for row in cur}
        for record in sorted(prov.glob("*.json")):
            try:
                meta = json.loads(record.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not meta.get("sha256") or meta["sha256"] in have:
                continue
            pdf = inbox / Path(str(meta.get("file", ""))).name
            if not pdf.is_file():
                missing += 1
                continue
            _insert(con, meta, pdf.read_bytes())
            have.add(meta["sha256"]); added += 1
        _state.update(stored=len(have), missing_files=missing, last_sync=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                      last_error=None)
        if added:
            print(f"pdf-store sync: stored {added} PDF(s) in Neon; {len(have)} in total", flush=True)
        try:                                   # a status problem must never stop PDFs from being stored
            sync_statuses(con, ledger)
        except Exception as error:  # noqa: BLE001
            try:
                con.rollback()
            except Exception:  # noqa: BLE001
                pass
            _note_error("status", error)
        return added
    finally:
        con.close()


def sync_loop(prov: Path, inbox: Path, interval: float = 300, ledger: Path | None = None) -> None:
    while True:
        if configured():
            try:
                sync_once(prov, inbox, ledger)
            except Exception as error:  # noqa: BLE001
                _note_error("sync", error)
        _wake.wait(interval if _state["last_error"] is None else min(interval, 120))
        _wake.clear()


FINISHED = ("in_graph", "duplicate")    # papers whose PDF the worker never needs again


def restore_inbox(con, inbox: Path) -> str:
    """Put back the PDFs of all unfinished papers that are not in the inbox. Each is checked against its sha256 and
    written under a temporary name first, so the worker only ever sees complete files (.pdf suffix)."""
    inbox.mkdir(parents=True, exist_ok=True)
    with con.cursor() as cur:
        cur.execute("SELECT sha256, file_name FROM knowledge_graph.pdf_source WHERE graph_status NOT IN %s ORDER BY stored_at",
                    (FINISHED,))
        wanted = cur.fetchall()
    written = 0
    for sha, name in wanted:
        target = inbox / Path(name).name
        if target.exists():
            continue
        with con.cursor() as cur:
            cur.execute("SELECT pdf FROM knowledge_graph.pdf_source WHERE sha256 = %s", (sha,))
            body = bytes(cur.fetchone()[0])
        if hashlib.sha256(body).hexdigest() != sha:
            raise ValueError("a PDF in Neon does not match its sha256")
        part = target.with_name(target.name + ".part")
        part.write_bytes(body)
        os.replace(part, target)
        written += 1
    return f"{written} unfinished PDF(s) put back in the inbox ({len(wanted)} unfinished in all)"


def fetch_pdf(sha: str) -> bytes | None:
    """One PDF from Neon, or None (not configured, not there, or Neon unreachable)."""
    if not configured():
        return None
    try:
        con = _connect()
        try:
            with con.cursor() as cur:
                cur.execute("SELECT pdf FROM knowledge_graph.pdf_source WHERE sha256 = %s", (sha,))
                row = cur.fetchone()
        finally:
            con.close()
    except Exception as error:  # noqa: BLE001
        _note_error("fetch", error)
        return None
    body = bytes(row[0]) if row else None
    return body if body and hashlib.sha256(body).hexdigest() == sha else None


def wake() -> None:
    _wake.set()


def status() -> dict:
    return {"configured": configured(), **_state}
