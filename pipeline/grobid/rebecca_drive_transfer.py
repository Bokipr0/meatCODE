# Last updated: 2026-11-19 15:55 UTC · Codex · verified atomic transfer of Rebecca's Drive PDFs into priority inbox.
"""Transfer authenticated, short-lived Drive file references from stdin.

Each input line is JSON with ``drive_id``, ``download_url``, and
``expected_bytes``. The URL is never logged or stored. Only a complete PDF
is renamed into the inbox, where the separate GROBID worker can see it.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
import urllib.parse
import urllib.request


ROOT = Path(__file__).resolve().parents[2]
INBOX = ROOT / "data/grobid/inbox/00_rebecca"
LOG = ROOT / "data/grobid/batch/rebecca_download_status.jsonl"
MAX_PDF_BYTES = 250 * 1024 * 1024


def transfer(item: dict) -> dict:
    drive_id = str(item["drive_id"])
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", drive_id):
        raise ValueError("invalid Drive file ID")
    expected = int(item["expected_bytes"])
    if expected < 5 or expected > MAX_PDF_BYTES:
        raise ValueError("unexpected PDF size")
    url = str(item["download_url"])
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or not parsed.hostname.endswith(".oaiusercontent.com"):
        raise ValueError("unexpected file reference host")

    INBOX.mkdir(parents=True, exist_ok=True)
    final = INBOX / f"{drive_id}.pdf"
    if final.exists():
        if final.stat().st_size == expected and b"%PDF-" in final.open("rb").read(1024):
            return {"drive_id": drive_id, "status": "already_present", "bytes": expected}
        raise ValueError("existing PDF differs from Drive metadata; no overwrite")
    partial = INBOX / f"{drive_id}.pdf.partial"
    sha = hashlib.sha256()
    received = 0
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MeatCODE-Drive-Transfer/1.0"})
        with urllib.request.urlopen(req, timeout=180) as response, partial.open("wb") as out:
            while chunk := response.read(1024 * 1024):
                received += len(chunk)
                if received > MAX_PDF_BYTES:
                    raise ValueError("download exceeds PDF size limit")
                sha.update(chunk)
                out.write(chunk)
        if received != expected:
            raise ValueError(f"PDF size mismatch: received {received}, expected {expected}")
        with partial.open("rb") as stream:
            if b"%PDF-" not in stream.read(1024):
                raise ValueError("download is not a PDF")
        partial.rename(final)
        return {"drive_id": drive_id, "status": "queued", "bytes": received, "sha256": sha.hexdigest()}
    finally:
        if partial.exists():
            partial.unlink()


def main() -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    for line in sys.stdin:
        item = {}
        try:
            item = json.loads(line)
            if item.get("op") == "stop":
                return
            result = transfer(item)
        except Exception as error:
            result = {"drive_id": item.get("drive_id", "unknown") if isinstance(item, dict) else "unknown",
                      "status": "download_failed", "error": f"{type(error).__name__}: {error}"}
        with LOG.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(result, sort_keys=True) + "\n")
        print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
