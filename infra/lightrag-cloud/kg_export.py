#!/usr/bin/env python3
# Last updated: 2026-12-03 UTC · Claude (Fable 5.2, graph audit session) · answers 409 while LightRAG serves from Postgres (the files are frozen then) · prev 2026-12-01 UTC · Lior with Claude (Fable 5.2) · private export of the whole LightRAG workspace for the nightly backup.
"""Serve the LightRAG working folder as one tar.gz, on the PRIVATE network only.

Runs beside lightrag-server in the same container (the only place the disk is mounted). Render routes
the public address to LightRAG's own port, so this port (default 9700) is reachable only from the
other services of the same Render account. The caller must present the LightRAG API key.

GET /export   header X-Export-Token: <LIGHTRAG_API_KEY>   -> application/gzip stream (tar of WORKING_DIR)
GET /health                                               -> ok

Nothing is written or changed. If this helper fails, LightRAG itself is unaffected.
"""
import hmac
import os
import sys
import tarfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(os.environ.get("WORKING_DIR", "/app/data/rag_storage"))
KEY = os.environ.get("LIGHTRAG_API_KEY", "")
# Written by entrypoint-lightrag.sh while LightRAG serves from Postgres. The files are then a frozen copy, and
# handing them out as "the graph" would make every reader (backup, mirror, audit) silently stale: refuse instead.
RETIRED = ROOT.parent / "serving-from-postgres"


def members(root: Path):
    """Regular files under the workspace, stable order; temp and hidden files left out."""
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if path.is_file() and not any(part.startswith(".") for part in rel.parts) and not path.name.endswith(".tmp"):
            yield path, rel.as_posix()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):       # path only; never headers
        sys.stderr.write("[kg-export] %s %s\n" % (self.command, self.path.split("?")[0]))

    def do_GET(self):
        if self.path == "/health":
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"ok")
            return
        given = self.headers.get("X-Export-Token") or ""
        if self.path != "/export" or len(KEY) < 32 or not hmac.compare_digest(given.encode(), KEY.encode()):
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers()
            return
        if RETIRED.exists():
            body = b"LightRAG serves from Postgres; the file export is retired. Read the database instead."
            self.send_response(409); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/gzip")
        self.send_header("Connection", "close")
        self.end_headers()
        # Streamed: nothing is staged on the disk and memory use stays small. A cut-off stream is an
        # invalid gzip, which the backup job detects when it reads the archive back.
        with tarfile.open(fileobj=self.wfile, mode="w|gz") as archive:
            for path, name in members(ROOT):
                try:
                    archive.add(str(path), arcname=name, recursive=False)
                except FileNotFoundError:    # replaced by LightRAG while we were reading: the job re-checks the archive
                    continue
        self.close_connection = True


def main() -> None:
    port = int(os.environ.get("KG_EXPORT_PORT", "9700"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
