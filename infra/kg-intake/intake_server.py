#!/usr/bin/env python3
# Last updated: 2026-12-08 22:06 UTC · Claude (Opus 5.5) · GET /api/parsed-export (machine key only): everything the worker made from the PDFs (GROBID TEI XML, body text, claim files, a consistent ledger copy), the upload records and the audit log, as one tar.gz with a per-file sha256 manifest, for the nightly sources backup to S3 · prior: 2026-12-08 · Claude (Fable 5.2) · live indicator no longer downloads the whole graph (GET /graphs label=* took LightRAG down on 8 Dec, most likely by running its 2 GB instance out of memory); node count comes from the list of entity names, connections are no longer counted, failures back off · prior: 2026-12-03 · Claude (Fable 5.2, graph audit session) · /api/kg-export relays LightRAG's 409 (graph served from Postgres, file export retired) instead of reporting it unreachable · prior: 2026-12-02 · Claude (Fable 5.2) · Pause / Resume: POST /api/pause and /api/resume write or remove the worker's pause file (batch/pause.json, on the disk, survives restarts); /api/status reports who paused, when, and whether a paper is still finishing · prior: 2026-12-01 · Claude (Opus 5.5) · every paper row in /api/status carries its uploader (from the upload's provenance record) · prior: 2026-12-01 · Claude (Opus 5.5) · live LightRAG indicator: documents, nodes, connections, last active, building-now (read in the background, cached) · prior: 2026-12-01 UTC · Claude (Opus 5.5) · every accepted PDF is stored in Neon (kg-lightrag: knowledge_graph.pdf_source) before it enters the parsing queue; background sync backfills · prior: 2026-12-01 · Claude (Opus 5.5) · every failed / held-for-review paper listed (no cap) with its reason and uploader; signed-in users can open its PDF and extracted text · prior: 2026-11-30 · Claude (Sonnet 5.5) · uploader name mandatory, Rights choice removed (server accepts none) · prior: 2026-11-22 17:40 UTC · Claude (Fable 5.2) · POST /api/retry-failed re-queues papers that failed before reaching the graph · 05:45 · status lists received files as 'waiting' before their first ledger row · 05:05 · licence/permission note made optional (field removed from the page) · 04:10 · people sign in with a username + password (HTTP Basic, same pair as the MeatCODE site); the key is an optional machine credential; status lists recent papers · prev 2026-11-21 Opus 5.5 · keyed upload page + rights gate + supervised worker
"""MeatCODE cloud KG intake (Render).

PDF upload (username + password sign-in, uploader name required; rights basis optional) -> Neon copy of the original PDF
(kg-lightrag branch, knowledge_graph.pdf_source; pdf_store.py) -> disk inbox -> the existing
guarded worker (pipeline/grobid/batch_worker.py: GROBID parse, DOI/hash/overlap checks, ledger,
claim extraction, one paper at a time) -> hosted LightRAG. The only Neon write is the original-PDF copy on the
kg-lightrag branch; nothing here touches scientific tables or promotes canonical knowledge. Never logs or returns secrets.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import threading
import time
import urllib.parse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pdf_store  # noqa: E402

DATA = Path(os.environ.get("INTAKE_DATA", "/data"))
INBOX, BATCH, PROV = DATA / "inbox", DATA / "batch", DATA / "provenance"
AUDIT = DATA / "audit.jsonl"
MAX_BYTES = int(os.environ.get("INTAKE_MAX_MB", "50")) * 1024 * 1024
RIGHTS = {"open_access", "rights_cleared"}
RATE = int(os.environ.get("INTAKE_MAX_UPLOADS_PER_HOUR", "60"))
_recent: deque[float] = deque()
_lock = threading.Lock()
HERE = Path(__file__).resolve().parent
PAGE = (HERE / "upload.html").read_bytes() if (HERE / "upload.html").exists() else b"<h1>MeatCODE KG intake</h1>"


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def audit(**event) -> None:
    event["at"] = now()
    with _lock, AUDIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def key_ok(given: str | None) -> bool:
    """Optional machine credential (scripts). People use the username + password below."""
    expected = os.environ.get("INTAKE_API_KEY", "")
    return len(expected) >= 32 and bool(given) and hmac.compare_digest(given.encode(), expected.encode())


_fails: dict[str, deque] = {}
LOCK_AFTER, LOCK_WINDOW = 10, 900          # 10 wrong passwords per address -> refused for 15 minutes


def client_ip(handler) -> str:
    return (handler.headers.get("X-Forwarded-For") or handler.client_address[0]).split(",")[0].strip()[:64]


def locked(ip: str) -> bool:
    t = time.time()
    with _lock:
        q = _fails.get(ip)
        while q and t - q[0] > LOCK_WINDOW:
            q.popleft()
        return bool(q) and len(q) >= LOCK_AFTER


def signed_in(handler) -> str | None:
    """Name of the authenticated caller, or None. Never logs credentials."""
    if key_ok(handler.headers.get("X-Intake-Key")):
        return "machine"
    user, password = os.environ.get("INTAKE_USER", ""), os.environ.get("INTAKE_PASSWORD", "")
    header = handler.headers.get("Authorization") or ""
    if not user or len(password) < 6 or not header.startswith("Basic "):
        return None
    ip = client_ip(handler)
    if locked(ip):
        return None
    try:
        given_user, _, given_password = base64.b64decode(header[6:], validate=True).decode("utf-8").partition(":")
    except (ValueError, UnicodeDecodeError):
        return None
    ok = hmac.compare_digest(given_user.encode(), user.encode()) & hmac.compare_digest(given_password.encode(), password.encode())
    if not ok:
        with _lock:
            _fails.setdefault(ip, deque()).append(time.time())
        audit(action="refused", reason="bad_password")
        return None
    return given_user


def safe_name(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name or "paper.pdf").name)[:80].strip("._") or "paper"
    return stem if stem.lower().endswith(".pdf") else stem + ".pdf"


def rate_ok() -> bool:
    t = time.time()
    with _lock:
        while _recent and t - _recent[0] > 3600:
            _recent.popleft()
        if len(_recent) >= RATE:
            return False
        _recent.append(t)
        return True


# Papers a person has to look at. "failed" never reached the graph or LightRAG rejected it; "review" was held back.
FAILED_STATUSES = ("failed", "submission_unknown")
REVIEW_STATUSES = ("review_required", "quarantined")
SHA = re.compile(r"[0-9a-f]{64}")


def inside_data(value: str | None) -> Path | None:
    """The file at `value` if it exists and lies inside the intake data folder; never anything else."""
    if not value:
        return None
    try:
        path = Path(value).resolve()
        root = DATA.resolve()
    except OSError:
        return None
    return path if path.is_file() and path.is_relative_to(root) else None


def uploader_of(sha: str) -> str:
    try:
        return json.loads((PROV / f"{sha}.json").read_text()).get("uploader") or ""
    except (OSError, ValueError):
        return ""


def uploaders_by_file() -> dict:
    """Inbox file name -> uploader, from the provenance records written at upload time (one small JSON per PDF)."""
    out = {}
    for path in PROV.glob("*.json") if PROV.exists() else []:
        try:
            meta = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if meta.get("file"):
            out[meta["file"]] = meta.get("uploader") or ""
    return out


def paper_row(sha: str) -> dict | None:
    path = BATCH / "papers.sqlite"
    if not SHA.fullmatch(sha or "") or not path.exists():
        return None
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM papers WHERE pdf_sha256=?", (sha,)).fetchone()
        return dict(row) if row else None
    finally:
        con.close()


def review_list(con: sqlite3.Connection) -> list[dict]:
    """Every failed or held paper (not just the latest few), newest first, with what a reviewer needs to open it."""
    con.row_factory = sqlite3.Row
    marks = ",".join("?" * len(FAILED_STATUSES + REVIEW_STATUSES))
    rows = con.execute(f"SELECT * FROM papers WHERE status IN ({marks}) ORDER BY updated_at DESC LIMIT 5000",
                       FAILED_STATUSES + REVIEW_STATUSES).fetchall()
    con.row_factory = None
    out = []
    for r in rows:
        r = dict(r)
        sha = r.get("pdf_sha256") or ""
        out.append({"id": sha if SHA.fullmatch(sha) else None, "file": Path(r.get("pdf_path") or "").name,
                    "status": r.get("status"), "group": "failed" if r.get("status") in FAILED_STATUSES else "review",
                    "reason": r.get("reason"), "doi": r.get("paper_doi"), "updated": r.get("updated_at") or "",
                    "uploader": uploader_of(sha) if SHA.fullmatch(sha) else "",
                    "has_pdf": bool(inside_data(r.get("pdf_path"))), "has_text": bool(inside_data(r.get("body_path")))})
    return out


PAUSE = BATCH / "pause.json"            # the worker reads this file (pipeline/grobid/ingestion_control.py)
IN_FLIGHT = ("extracting_claims", "submitted", "reprocessing")   # a paper already being worked on


def pause_state() -> dict:
    """Whether processing is paused, and by whom. An unreadable file counts as paused (as the worker treats it)."""
    if not PAUSE.exists():
        return {"paused": False}
    try:
        policy = json.loads(PAUSE.read_text())
        if not isinstance(policy, dict):
            raise ValueError
    except (OSError, ValueError):
        return {"paused": True, "by": "", "at": ""}
    return {"paused": bool(policy.get("paused", True)), "by": str(policy.get("by") or "")[:80], "at": str(policy.get("at") or "")[:40]}


def set_paused(paused: bool, who: str) -> dict:
    """Pause: no new paper starts (the one in progress finishes). Resume: the worker continues on its next pass.
    Uploads are accepted either way. Written atomically so the worker never reads half a file."""
    BATCH.mkdir(parents=True, exist_ok=True)
    with _lock:
        if paused:
            if not pause_state()["paused"]:
                tmp = PAUSE.with_suffix(".tmp")
                tmp.write_text(json.dumps({"paused": True, "by": who[:80], "at": now(), "source": "intake_page"}))
                os.replace(tmp, PAUSE)
        else:
            PAUSE.unlink(missing_ok=True)
    return pause_state()


def ledger_status() -> dict:
    path = BATCH / "papers.sqlite"
    counts, attention, recent, ledger_files, review = {}, [], [], set(), []
    if path.exists():
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            counts = dict(con.execute("SELECT status, count(*) FROM papers GROUP BY status"))
            attention = [{"file": Path(p).name, "status": s, "reason": r} for p, s, r in con.execute(
                "SELECT pdf_path,status,reason FROM papers WHERE status IN "
                "('review_required','submission_unknown','retry_wait','failed') ORDER BY updated_at DESC LIMIT 50")]
            ledger_files = {Path(r[0]).name for r in con.execute("SELECT pdf_path FROM papers")}
            recent = [{"id": h if SHA.fullmatch(h or "") else None, "file": Path(p).name, "status": st, "doi": d, "note": r,
                       "updated": u, "has_pdf": bool(inside_data(p)),
                       "uploader": uploader_of(h) if SHA.fullmatch(h or "") else ""} for h, p, st, d, r, u in con.execute(
                "SELECT pdf_sha256,pdf_path,status,paper_doi,reason,updated_at FROM papers ORDER BY updated_at DESC LIMIT 40")]
            review = review_list(con)
        finally:
            con.close()
    queued = sorted(p.name for p in INBOX.glob("*.pdf")) if INBOX.exists() else []
    # Files received but not yet in the ledger (GROBID + claim extraction take minutes before the first ledger row).
    seen = {r["file"] for r in recent}
    who = uploaders_by_file() if queued else {}
    waiting = [{"file": n, "status": "waiting", "doi": None, "note": "received; parsing starts in turn", "updated": "",
                "uploader": who.get(n, "")}
               for n in queued if n not in seen and n not in ledger_files]
    recent = waiting[:40] + recent
    return {"ledger": counts, "attention": attention, "review": review, "recent": recent, "inbox_files": len(queued),
            "graph_url": os.environ.get("LIGHTRAG_URL", "").rstrip("/") + "/webui/",
            "worker": WORKER_STATE.copy(), "paused": pause_state()["paused"], "pause": pause_state(),
            "in_flight": sum(counts.get(s, 0) for s in IN_FLIGHT),
            "pdf_store": pdf_store.status(), "graph": dict(GRAPH_LIVE), "received": len(list(PROV.glob("*.json"))) if PROV.exists() else 0}


# Live view of the hosted LightRAG, read in the background so /api/status never waits on it.
# NEVER read the whole graph here (GET /graphs label=*): from 1 to 8 Dec 2026 this loop did, every 5 minutes and every
# 30 seconds after a failure. Once LightRAG served from Postgres that request took the service down on 8 Dec and kept
# it down across restarts. Only small requests are allowed: counts, pipeline state, and the list of entity names.
GRAPH_LIVE: dict = {"ok": None}
DOCS_EVERY, NODES_EVERY, BACKOFF_MAX = 30, 900, 600   # seconds: counts + pipeline; entity-name count; longest wait after failures


def lightrag_call(method: str, path: str, body: dict | None = None, query: dict | None = None):
    base = os.environ.get("LIGHTRAG_URL", "").rstrip("/")
    if not base:
        raise ValueError("LIGHTRAG_URL not set")
    url = base + path + ("?" + urllib.parse.urlencode(query) if query else "")
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if os.environ.get("LIGHTRAG_API_KEY"):
        headers["X-API-Key"] = os.environ["LIGHTRAG_API_KEY"]
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=60) as r:
        return json.load(r)


def refresh_graph_live(with_nodes: bool) -> dict:
    """One read of LightRAG: document counts, newest document activity, pipeline state and (optionally) how many
    entities the graph holds. Keeps the previous node count when it is not re-read. Never stores error text."""
    state = dict(GRAPH_LIVE)
    state.pop("edges", None); state.pop("truncated", None)
    try:
        page = lightrag_call("POST", "/documents/paginated",
                             {"page": 1, "page_size": 10, "sort_field": "updated_at", "sort_direction": "desc"})
        counts = {str(k).lower(): v for k, v in (page.get("status_counts") or {}).items()}
        newest = (page.get("documents") or [{}])[0].get("updated_at") if page.get("documents") else None
        pipe = lightrag_call("GET", "/documents/pipeline_status")
        state.update(ok=True, error=None, documents=counts.get("all", sum(v for k, v in counts.items() if k != "all")),
                     processed=counts.get("processed", 0), failed=counts.get("failed", 0),
                     in_progress=sum(counts.get(k, 0) for k in ("pending", "processing", "preprocessed")),
                     last_document_update=newest, busy=bool(pipe.get("busy")),
                     job_start=pipe.get("job_start") if pipe.get("busy") else None)
        if with_nodes and not pipe.get("busy"):          # one SELECT of ids on LightRAG's side; skipped while it is building
            names = lightrag_call("GET", "/graph/label/list")
            if isinstance(names, list):
                state.update(nodes=len(names), graph_checked_at=now())
    except Exception as error:                 # network, auth, JSON: report the kind only
        state.update(ok=False, error=type(error).__name__)
    state["checked_at"] = now()
    GRAPH_LIVE.pop("edges", None); GRAPH_LIVE.pop("truncated", None)
    GRAPH_LIVE.update(state)                   # update in place: readers never see a half-empty dict
    return state


def next_wait(failures: int) -> int:
    """Seconds until the next read: 30 while LightRAG answers; 60, 120, ... up to 10 minutes while it does not, so a
    service that is starting or struggling is not hit again straight away."""
    return DOCS_EVERY if failures <= 0 else min(BACKOFF_MAX, DOCS_EVERY * 2 ** min(failures, 10))


def graph_live_loop() -> None:
    last_nodes, failures = 0.0, 0
    while True:
        want_nodes = time.time() - last_nodes >= NODES_EVERY
        if want_nodes:
            last_nodes = time.time()           # counted as tried whether or not it works: never retried in a tight loop
        failures = 0 if refresh_graph_live(want_nodes).get("ok") else failures + 1
        time.sleep(next_wait(failures))


def requeue_failed_parses() -> int:
    """Forget papers that failed BEFORE reaching the graph (no track id) so the worker parses them again.
    Papers that were submitted to LightRAG are never touched here (they are retried on the LightRAG side)."""
    path = BATCH / "papers.sqlite"
    if not path.exists():
        return 0
    con = sqlite3.connect(path, timeout=30)
    try:
        n = con.execute("DELETE FROM papers WHERE status='failed' AND track_id IS NULL").rowcount
        try:
            con.execute("DELETE FROM attempts WHERE pdf_sha256 NOT IN (SELECT pdf_sha256 FROM papers)")
        except sqlite3.OperationalError:
            pass
        con.commit()
        return n
    finally:
        con.close()


class Handler(BaseHTTPRequestHandler):
    server_version = "meatcode-kg-intake"

    def _json(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):  # path only; never headers
        sys.stderr.write("%s %s\n" % (self.command, self.path.split("?")[0]))

    def _challenge(self):
        if locked(client_ip(self)):
            return self._json(429, {"error": "Too many wrong passwords. Try again in 15 minutes."})
        data = b'{"error": "Sign in required"}'
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="MeatCODE knowledge-graph intake", charset="UTF-8"')
        self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data)))
        self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            return self._json(200, {"status": "ok"})
        if not signed_in(self):
            return self._challenge()
        if self.path in ("/", "/index.html"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
            self.send_header("Content-Length", str(len(PAGE)))
            self.end_headers()
            self.wfile.write(PAGE)
        elif self.path == "/api/status":
            self._json(200, ledger_status())
        elif self.path == "/api/kg-export":
            self._kg_export()
        elif self.path == "/api/ledger-export":
            self._ledger_export()
        elif self.path == "/api/parsed-export":
            self._parsed_export()
        elif re.fullmatch(r"/api/papers/[0-9a-f]{64}/(pdf|text)", self.path):
            self._paper_file(self.path.split("/")[3], self.path.split("/")[4])
        else:
            self._json(404, {"error": "Not found"})

    def _ledger_export(self) -> None:
        """A consistent copy of the worker ledger (status and DOI per paper; no paper text). Machine key only.
        Used by the nightly job to map each LightRAG document to its DOI."""
        if not key_ok(self.headers.get("X-Intake-Key")):
            return self._json(403, {"error": "The ledger export needs the machine key."})
        path = BATCH / "papers.sqlite"
        if not path.exists():
            return self._json(404, {"error": "No ledger yet."})
        copy = Path(tempfile.mkstemp(suffix=".sqlite")[1])
        try:
            source = sqlite3.connect(f"file:{path}?mode=ro", uri=True); target = sqlite3.connect(copy)
            try:
                source.backup(target)
            finally:
                source.close(); target.close()
            body = copy.read_bytes()
        finally:
            copy.unlink(missing_ok=True)
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.sqlite3")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        audit(event="ledger_export", bytes=len(body), ip=client_ip(self))

    def _parsed_export(self) -> None:
        """Everything the worker made from the PDFs, for the nightly sources backup. Machine key only: it holds the
        papers' text. Streamed as tar.gz: batch/ (GROBID TEI XML and body text, claim files, a consistent copy of the
        ledger papers.sqlite), provenance/ (upload records) and audit.jsonl. The PDFs themselves are not included:
        they are in Neon (knowledge_graph.pdf_source) and backed up from there. manifest.json comes last and lists
        each file with its size and sha256, so the reader can check that nothing was cut off or changed in transit."""
        if not key_ok(self.headers.get("X-Intake-Key")):
            return self._json(403, {"error": "The parsed-papers export needs the machine key."})
        manifest = {"format_version": 1, "created_utc": now(), "files": [], "skipped": []}

        def add(tar, name: str, data: bytes, mtime: float) -> None:
            info = tarfile.TarInfo(name)
            info.size, info.mtime, info.mode = len(data), int(mtime), 0o644
            tar.addfile(info, io.BytesIO(data))
            manifest["files"].append({"name": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})

        self.send_response(200)
        self.send_header("Content-Type", "application/gzip")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            with tarfile.open(fileobj=self.wfile, mode="w|gz") as tar:
                for name, path in parsed_files():
                    try:
                        size = path.stat().st_size
                        if size > PARSED_MAX_FILE:
                            manifest["skipped"].append({"name": name, "reason": "larger than %d MB" % (PARSED_MAX_FILE >> 20)})
                            continue
                        data, mtime = path.read_bytes(), path.stat().st_mtime
                    except OSError as exc:          # removed or replaced by the worker meanwhile
                        manifest["skipped"].append({"name": name, "reason": type(exc).__name__})
                        continue
                    add(tar, name, data, mtime)
                ledger = BATCH / "papers.sqlite"
                if ledger.exists():                 # the live file may be mid-write: copy it through SQLite
                    copy = Path(tempfile.mkstemp(suffix=".sqlite")[1])
                    try:
                        source = sqlite3.connect(f"file:{ledger}?mode=ro", uri=True); target = sqlite3.connect(copy)
                        try:
                            source.backup(target)
                        finally:
                            source.close(); target.close()
                        add(tar, "batch/papers.sqlite", copy.read_bytes(), time.time())
                    finally:
                        copy.unlink(missing_ok=True)
                body = (json.dumps(manifest, indent=1) + "\n").encode()
                info = tarfile.TarInfo("manifest.json"); info.size, info.mtime, info.mode = len(body), int(time.time()), 0o644
                tar.addfile(info, io.BytesIO(body))
        except (OSError, sqlite3.Error) as exc:     # the reader went away, or the ledger copy failed: it sees no manifest and rejects the archive
            audit(event="parsed_export_failed", reason=type(exc).__name__)
            self.close_connection = True
            return
        self.close_connection = True
        audit(event="parsed_export", files=len(manifest["files"]), skipped=len(manifest["skipped"]), ip=client_ip(self))

    def _kg_export(self) -> None:
        """Whole LightRAG workspace as tar.gz, for the nightly backup. Machine key only: the archive holds
        the papers' text, so a browser sign-in is not enough. Streamed from LightRAG over the private network."""
        if not key_ok(self.headers.get("X-Intake-Key")):
            return self._json(403, {"error": "The knowledge-graph export needs the machine key."})
        upstream = os.environ.get("KG_EXPORT_UPSTREAM", "").strip()
        token = os.environ.get("LIGHTRAG_API_KEY", "")
        if not upstream.startswith("http://") or len(token) < 32:
            return self._json(503, {"error": "The knowledge-graph export is not configured."})
        try:
            source = urllib.request.urlopen(urllib.request.Request(upstream, headers={"X-Export-Token": token}), timeout=120)
        except urllib.error.HTTPError as exc:
            if exc.code == 409:       # LightRAG serves from Postgres: its files are frozen, the export is retired
                audit(event="kg_export_retired")
                return self._json(409, {"error": "The knowledge graph is served from Postgres; the file export is retired."})
            audit(event="kg_export_failed", reason="HTTP %s" % exc.code)
            return self._json(502, {"error": "LightRAG's export answered HTTP %s." % exc.code})
        except (OSError, ValueError) as exc:
            audit(event="kg_export_failed", reason=type(exc).__name__)
            return self._json(502, {"error": "LightRAG's export is unreachable (%s)." % type(exc).__name__})
        sent = 0
        with source:
            self.send_response(200)
            self.send_header("Content-Type", "application/gzip")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                while True:
                    block = source.read(1 << 20)
                    if not block:
                        break
                    self.wfile.write(block)
                    sent += len(block)
            except OSError:
                pass                      # either side went away: the reader sees a cut-off gzip and rejects it
        self.close_connection = True
        audit(event="kg_export", bytes=sent, ip=client_ip(self))

    def _paper_file(self, sha: str, kind: str) -> None:
        """A signed-in reviewer opens one paper's PDF or its extracted text (GROBID body), inline in the browser."""
        row = paper_row(sha)
        path = inside_data(row.get("pdf_path" if kind == "pdf" else "body_path")) if row else None
        if not path:
            return self._json(404, {"error": "This file is no longer on the intake disk." if row else "Not found"})
        data = path.read_bytes()
        if kind == "pdf" and not data.startswith(b"%PDF-"):
            return self._json(404, {"error": "Not a PDF file"})
        audit(action="viewed", sha256=sha, kind=kind, file=path.name)
        self.send_response(200)
        self.send_header("Content-Type", "application/pdf" if kind == "pdf" else "text/plain; charset=utf-8")
        name = urllib.parse.quote(path.name if kind == "pdf" else Path(row.get("pdf_path") or "paper").stem + ".txt")
        self.send_header("Content-Disposition", f"inline; filename*=UTF-8''{name}")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "private, no-store")
        if kind == "text":
            self.send_header("Content-Security-Policy", "sandbox")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path not in ("/api/retry-failed", "/api/pause", "/api/resume"):
            return self._json(404, {"error": "Not found"})
        who = signed_in(self)
        if not who:
            return self._challenge()
        if self.path in ("/api/pause", "/api/resume"):
            pausing = self.path == "/api/pause"
            name = urllib.parse.unquote(self.headers.get("X-Uploader") or "").strip()[:80] or who
            before = pause_state()["paused"]
            state = set_paused(pausing, name)
            if before != state["paused"]:
                audit(action="paused" if pausing else "resumed", by=name)
            return self._json(200, {**state, "in_flight": ledger_status()["in_flight"]})
        n = requeue_failed_parses()
        audit(action="retry_failed", count=n, uploader=who)
        return self._json(200, {"requeued": n})

    def do_PUT(self):
        if self.path != "/api/upload":
            return self._json(404, {"error": "Not found"})
        who = signed_in(self)
        if not who:
            return self._challenge()
        rights = (self.headers.get("X-Rights") or "").strip()          # optional since 2026-11-30 (Lior removed the Rights choice from the page)
        evidence = (self.headers.get("X-Rights-Evidence") or "").strip()
        uploader = (urllib.parse.unquote(self.headers.get("X-Uploader") or "").strip()[:80])
        name = safe_name(urllib.parse.unquote(self.headers.get("X-Filename") or ""))
        if not uploader:                                                # the uploader's name is mandatory (2026-11-30, Lior)
            audit(action="refused", reason="no_name", file=name, uploader=who)
            return self._json(400, {"error": "Enter your name before uploading."})
        if (rights and rights not in RIGHTS) or len(evidence) > 500:    # a script may still declare a basis; it must be a known one
            audit(action="refused", reason="rights", rights=rights[:40], file=name, uploader=uploader)
            return self._json(400, {"error": "Unknown rights basis."})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 5 <= length <= MAX_BYTES:
            return self._json(413 if length > MAX_BYTES else 400, {"error": f"PDF must be 1 byte to {MAX_BYTES // 1048576} MB"})
        if not rate_ok():
            return self._json(429, {"error": "Too many uploads this hour; retry later"})
        body = self.rfile.read(length)
        if len(body) != length or not body.startswith(b"%PDF-"):
            audit(action="refused", reason="not_pdf", file=name, uploader=uploader)
            return self._json(400, {"error": "Not a PDF file"})
        digest = hashlib.sha256(body).hexdigest()
        INBOX.mkdir(parents=True, exist_ok=True); PROV.mkdir(parents=True, exist_ok=True)
        target = INBOX / f"{digest[:12]}-{name}"
        prov = PROV / f"{digest}.json"
        if prov.exists():
            audit(action="duplicate_upload", sha256=digest, file=name, uploader=uploader)
            return self._json(200, {"status": "already_received", "sha256": digest})
        tmp = target.with_suffix(".part")
        tmp.write_bytes(body)
        meta = {"sha256": digest, "file": target.name, "rights": rights,
                "rights_evidence": evidence, "uploader": uploader, "received_at": now()}
        prov.write_text(json.dumps(meta))
        in_neon = pdf_store.store_now(meta, body)   # original PDF to Neon BEFORE the worker can see (parse) it
        os.replace(tmp, target)  # the worker only sees complete files (.pdf suffix)
        audit(action="accepted", sha256=digest, file=target.name, rights=rights, rights_evidence=evidence, uploader=uploader,
              stored_in_neon=in_neon)
        return self._json(202, {"status": "queued", "sha256": digest, "stored_in_neon": in_neon,
                                "note": "The worker parses, checks DOI/duplicates/overlap, then submits one paper at a time."})


# Parsed-papers export (nightly sources backup): the worker's live ledger is copied through SQLite, never read raw.
PARSED_SKIP = {"papers.sqlite", "papers.sqlite-wal", "papers.sqlite-shm", "papers.sqlite-journal"}
PARSED_MAX_FILE = 64 << 20


def parsed_files() -> list[tuple[str, Path]]:
    """(name in the archive, file) for the parsed-papers export: batch/ and provenance/ on the intake disk, and the
    audit log. Not the inbox: the PDFs are in Neon. Unfinished temporary files and links are left out."""
    files: list[tuple[str, Path]] = []
    for root, prefix in ((BATCH, "batch"), (PROV, "provenance")):
        if root.is_dir():
            for path in sorted(root.rglob("*")):
                if path.is_file() and not path.is_symlink() and path.name not in PARSED_SKIP and not path.name.endswith(".tmp"):
                    files.append((f"{prefix}/{path.relative_to(root).as_posix()}", path))
    if AUDIT.is_file():
        files.append(("audit.jsonl", AUDIT))
    return files


WORKER_STATE = {"running": False, "restarts": 0, "last_exit": None}


def supervise_worker() -> None:
    lightrag = os.environ.get("LIGHTRAG_URL", "https://meatcode-lightrag.onrender.com")
    cmd = [sys.executable, str(Path(os.environ.get("PIPELINE_DIR", "/app/pipeline/grobid")) / "batch_worker.py"),
           "--watch", "--inbox", str(INBOX), "--output", str(BATCH),
           "--graph", str(DATA / "graph/kv_store_full_docs.json"), "--lightrag-url", lightrag,
           "--interval", os.environ.get("INTAKE_WORKER_INTERVAL", "60")]
    while True:
        WORKER_STATE["running"] = True
        code = subprocess.call(cmd)
        WORKER_STATE.update(running=False, last_exit=code, restarts=WORKER_STATE["restarts"] + 1)
        time.sleep(min(300, 15 * WORKER_STATE["restarts"]))


def main() -> None:
    for p in (INBOX, BATCH, PROV):
        p.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=graph_live_loop, name="graph-live", daemon=True).start()
    threading.Thread(target=pdf_store.sync_loop, args=(PROV, INBOX), kwargs={"interval": 120, "ledger": BATCH / "papers.sqlite"}, name="pdf-store", daemon=True).start()   # PDFs + each paper's status to Neon
    if os.environ.get("INTAKE_WORKER", "1") == "1":
        threading.Thread(target=supervise_worker, name="grobid-worker", daemon=True).start()
    port = int(os.environ.get("PORT", "10000"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
