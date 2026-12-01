# Last updated: 2026-12-01 UTC · Claude (Opus 5.5) · original intake PDFs stored in Neon (kg-lightrag branch) before parsing
"""Store every PDF the intake accepts in Neon: kg_intake.pdf_source on the kg-lightrag branch.

* store_now(): called by the upload handler BEFORE the file is moved into the inbox, so a PDF is in Neon before
  the worker can start parsing it. A Neon problem never refuses an upload: the file is still queued and the
  background sync stores it later.
* sync_loop(): on start and every few minutes (or right after a failed store_now) it stores any accepted PDF
  that is not in Neon yet — this also backfills everything received before this feature existed.
* Off when KG_PDF_DATABASE_URL is not set. Never logs the URL or credentials.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

URL_ENV = "KG_PDF_DATABASE_URL"
INSERT = ("INSERT INTO kg_intake.pdf_source (sha256, file_name, uploader, rights, size_bytes, pdf, received_at) "
          "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (sha256) DO NOTHING")
_wake = threading.Event()
_state = {"stored": None, "missing_files": 0, "last_sync": None, "last_error": None}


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


def sync_once(prov: Path, inbox: Path) -> int:
    """Store every accepted PDF (provenance record + file in the inbox) that Neon does not have. Returns how many."""
    con = _connect()
    added = missing = 0
    try:
        with con.cursor() as cur:
            cur.execute("SELECT sha256 FROM kg_intake.pdf_source")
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
        return added
    finally:
        con.close()


def sync_loop(prov: Path, inbox: Path, interval: float = 300) -> None:
    while True:
        if configured():
            try:
                sync_once(prov, inbox)
            except Exception as error:  # noqa: BLE001
                _note_error("sync", error)
        _wake.wait(interval if _state["last_error"] is None else min(interval, 120))
        _wake.clear()


def wake() -> None:
    _wake.set()


def status() -> dict:
    return {"configured": configured(), **_state}
