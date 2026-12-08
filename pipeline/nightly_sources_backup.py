#!/usr/bin/env python3
"""Nightly backup of the papers' sources to S3: the original PDFs and everything GROBID made from them.

Last updated: 2026-12-08 22:20 UTC · Claude (Opus 5.5) · first version (Lior: "add a new action workflow that also
saves the PDFs" and "make sure all of the parsed, chunked and vectorized data is saved in the S3 backup").

Why a second job: the main nightly job (nightly_s3_backup.py) already stores LightRAG's own database, which holds
the text chunks, the vectors, the graph and the full text each paper was given to LightRAG with. Two things were
in no backup:

  1. The original PDFs. They live in Neon (branch kg-lightrag, database neondb, table knowledge_graph.pdf_source),
     a database the main job does not dump.
  2. What the intake worker made from them, kept only on the intake service's Render disk: GROBID's TEI XML and
     extracted body text, the Claude-extracted claim files, the paper ledger (papers.sqlite: status, DOI and reason
     per paper, including papers held for review, duplicates and failures that never reached LightRAG) and the
     upload records.

What this job stores, in the same bucket and prefix as the main job:

  * meatcode/pdfs/<sha256>.pdf: each PDF once, kept for good (no expiry rule covers meatcode/pdfs/). A PDF
    never changes, so a night only uploads the PDFs that are new. Which PDFs are already stored is recorded in
    meatcode/pdfs/index.json (the backup role may not list the bucket). If that index cannot be read, every PDF
    is uploaded again: slower, never incomplete.
  * meatcode/nightly/YYYY-MM-DD/pdf_index.json: every PDF row of that night (file name, uploader, DOI, status,
    size) without the bytes, with the key of its stored copy.
  * meatcode/nightly/YYYY-MM-DD/parsed_papers.tar.gz: the intake's /api/parsed-export archive, read back in full
    before upload (every file's size and sha256 against the archive's own manifest; the ledger must open).
  * meatcode/nightly/YYYY-MM-DD/sources-manifest.json and meatcode/latest/sources-manifest.json: what was stored.

Uploads use the main job's checks (bucket versioning, encryption and public-access block; size, sha256 and
encryption read back after each upload). The database is opened read-only. No address, key or paper text is printed.

Settings (GitHub): KG_LIGHTRAG_DATABASE_URL_UNPOOLED (the same branch; this job opens its database
KG_SOURCES_DATABASE, default neondb, with the same login) or KG_SOURCES_DATABASE_URL_UNPOOLED to give the address
directly; KG_EXPORT_URL + KG_EXPORT_KEY (the parsed export sits beside the graph export on the intake service;
KG_PARSED_EXPORT_URL overrides); BACKUP_S3_BUCKET, BACKUP_S3_PREFIX.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import sqlite3
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nightly_s3_backup import (  # noqa: E402  (sibling module)
    BackupError, _aws_process_env, _required, _run, _sha256, postgres_connection, public_summary, upload_verified,
    verify_bucket,
)

PDF_TABLE = "knowledge_graph.pdf_source"
INDEX_SAVE_EVERY = 25          # PDFs uploaded between two saves of the index, so a cut-off night keeps its progress
SECRET_VARIABLES = ("KG_SOURCES_DATABASE_URL_UNPOOLED", "KG_LIGHTRAG_DATABASE_URL_UNPOOLED", "KG_EXPORT_KEY")


# ---------------------------------------------------------------- where to read from

def sources_database_url(env: Mapping[str, str]) -> str:
    """Address of the database that holds the PDFs. Checked like every backup address (direct host, not pooled)."""
    explicit = str(env.get("KG_SOURCES_DATABASE_URL_UNPOOLED", "")).strip()
    if explicit:
        url, name = explicit, "KG_SOURCES_DATABASE_URL_UNPOOLED"
    else:
        base = str(env.get("KG_LIGHTRAG_DATABASE_URL_UNPOOLED", "")).strip()
        if not base:
            raise BackupError("Set KG_LIGHTRAG_DATABASE_URL_UNPOOLED (or KG_SOURCES_DATABASE_URL_UNPOOLED) to back up the PDFs")
        database = str(env.get("KG_SOURCES_DATABASE", "neondb")).strip() or "neondb"
        if "/" in database or "?" in database:
            raise BackupError("KG_SOURCES_DATABASE must be a plain database name")
        parts = urlsplit(base)
        url, name = urlunsplit(parts._replace(path="/" + database)), "KG_LIGHTRAG_DATABASE_URL_UNPOOLED"
    try:
        postgres_connection(url)
    except BackupError as exc:
        raise BackupError(f"{name}: {exc}") from None
    return url


def parsed_export_url(env: Mapping[str, str]) -> str:
    explicit = str(env.get("KG_PARSED_EXPORT_URL", "")).strip()
    if explicit:
        url = explicit
    else:
        graph = _required(env, "KG_EXPORT_URL").rstrip("/")
        if not graph.endswith("/api/kg-export"):
            raise BackupError("KG_EXPORT_URL does not end in /api/kg-export; set KG_PARSED_EXPORT_URL instead")
        url = graph[: -len("/api/kg-export")] + "/api/parsed-export"
    if not url.startswith("https://"):
        raise BackupError("The parsed-papers export address must start with https://")
    return url


# ---------------------------------------------------------------- PDFs

def _json_value(value):
    return value.isoformat() if isinstance(value, (datetime, date)) else value


def read_pdf_index(bucket: str, key: str, temp_dir: Path) -> tuple[dict[str, int], str | None]:
    """{sha256: bytes} of the PDFs already stored. Unreadable or missing: empty, with the reason."""
    target = temp_dir / "pdf-index-previous.json"
    try:
        _run(["aws", "s3", "cp", f"s3://{bucket}/{key}", str(target), "--only-show-errors"], env=_aws_process_env())
        data = json.loads(target.read_text())
        stored = {str(sha): int(size) for sha, size in (data.get("pdfs") or {}).items()}
        return stored, None
    except (BackupError, OSError, ValueError, AttributeError, TypeError):
        return {}, "no readable index of stored PDFs (first run, or it was removed): every PDF was uploaded"


def write_pdf_index(stored: Mapping[str, int], bucket: str, key: str, temp_dir: Path) -> None:
    path = temp_dir / "pdf-index.json"
    path.write_text(json.dumps({"format_version": 1, "updated_utc": datetime.now(timezone.utc).isoformat(),
                                "pdfs": dict(sorted(stored.items()))}, indent=1) + "\n")
    upload_verified(path, bucket=bucket, key=key, sha256=_sha256(path), content_type="application/json")


def backup_pdfs(connection, *, bucket: str, prefix: str, base_key: str, temp_dir: Path) -> dict[str, object]:
    """Upload every PDF that is not stored yet, then the dated list of all of them. `connection` is a read-only
    DB-API connection to the database that holds knowledge_graph.pdf_source."""
    with connection.cursor() as cur:
        cur.execute(f"SELECT sha256, file_name, uploader, rights, size_bytes, received_at, stored_at, graph_status, "
                    f"doi, status_detail, status_updated_at FROM {PDF_TABLE} ORDER BY stored_at, sha256")
        columns = [d[0] for d in cur.description]
        rows = [dict(zip(columns, (_json_value(v) for v in row))) for row in cur.fetchall()]
    if not rows:
        raise BackupError(f"{PDF_TABLE} holds no PDFs; nothing was stored (wrong database?)")

    index_key = f"{prefix}/pdfs/index.json"
    stored, index_note = read_pdf_index(bucket, index_key, temp_dir)
    uploaded = 0
    for row in rows:
        sha, size = row["sha256"], int(row["size_bytes"])
        row["s3_key"] = f"{prefix}/pdfs/{sha}.pdf"
        if stored.get(sha) == size:
            continue
        with connection.cursor() as cur:
            cur.execute(f"SELECT pdf FROM {PDF_TABLE} WHERE sha256 = %s", (sha,))
            found = cur.fetchone()
        if found is None:                       # removed since the list was read: nothing to keep
            row["s3_key"] = None
            continue
        body = bytes(found[0])
        if len(body) != size or hashlib.sha256(body).hexdigest() != sha:
            raise BackupError(f"A stored PDF does not match its recorded size or sha256 ({sha[:12]}); nothing more was uploaded")
        path = temp_dir / "pdf-upload.pdf"
        path.write_bytes(body)
        upload_verified(path, bucket=bucket, key=row["s3_key"], sha256=sha, content_type="application/pdf")
        path.unlink()
        stored[sha] = size
        uploaded += 1
        if uploaded % INDEX_SAVE_EVERY == 0:
            write_pdf_index(stored, bucket, index_key, temp_dir)
    if uploaded or index_note:
        write_pdf_index(stored, bucket, index_key, temp_dir)

    listing = temp_dir / "pdf_index.json"
    listing.write_text(json.dumps({"format_version": 1, "table": PDF_TABLE, "pdfs": rows}, indent=1) + "\n")
    list_key = f"{base_key}/pdf_index.json"
    upload_verified(listing, bucket=bucket, key=list_key, sha256=_sha256(listing), content_type="application/json")
    by_status: dict[str, int] = {}
    for row in rows:
        by_status[str(row.get("graph_status"))] = by_status.get(str(row.get("graph_status")), 0) + 1
    result: dict[str, object] = {
        "pdfs": len(rows), "bytes": sum(int(r["size_bytes"]) for r in rows), "uploaded_tonight": uploaded,
        "already_stored": len(rows) - uploaded, "by_status": by_status, "index_key": index_key, "list_key": list_key,
    }
    if index_note:
        result["note"] = index_note
    return result


def open_sources_database(url: str):
    try:
        import psycopg2
    except ImportError:
        raise BackupError("psycopg2 is not installed") from None
    try:
        connection = psycopg2.connect(url, connect_timeout=30, application_name="meatcode-sources-backup")
        connection.set_session(readonly=True)
        return connection
    except psycopg2.Error as exc:     # its message can name the host: class name only
        raise BackupError(f"Could not open the PDF database ({type(exc).__name__})") from None


# ---------------------------------------------------------------- parsed papers

def inspect_parsed_archive(path: Path, temp_dir: Path) -> dict[str, object]:
    """Read the whole archive back. Every file must match the size and sha256 its manifest gives, the manifest must
    list exactly the files present, and the ledger copy must open as a database with a papers table."""
    found: dict[str, tuple[int, str]] = {}
    manifest = None
    ledger = temp_dir / "parsed-ledger.sqlite"
    try:
        with gzip.open(path, "rb") as whole:          # to the very end: a cut-off download fails the gzip check
            while whole.read(1 << 20):
                pass
        with tarfile.open(path, mode="r:gz") as archive:
            for member in archive:
                if not member.isfile():
                    continue
                data = archive.extractfile(member).read()
                if member.name == "manifest.json":
                    manifest = json.loads(data)
                    continue
                if member.name in found:
                    raise BackupError(f"The parsed-papers archive holds {member.name} twice")
                found[member.name] = (len(data), hashlib.sha256(data).hexdigest())
                if member.name == "batch/papers.sqlite":
                    ledger.write_bytes(data)
    except (OSError, EOFError, ValueError, tarfile.TarError) as exc:
        raise BackupError(f"The parsed-papers archive is incomplete or unreadable ({type(exc).__name__})") from None
    if not isinstance(manifest, dict):
        raise BackupError("The parsed-papers archive has no manifest (the export stopped before the end)")
    listed = {f["name"]: (int(f["bytes"]), f["sha256"]) for f in manifest.get("files") or []}
    if listed != found:
        missing, extra = sorted(set(listed) - set(found)), sorted(set(found) - set(listed))
        changed = sorted(n for n in set(listed) & set(found) if listed[n] != found[n])
        raise BackupError(f"The parsed-papers archive does not match its manifest ({len(missing)} missing, "
                          f"{len(extra)} unlisted, {len(changed)} changed)")
    if "batch/papers.sqlite" not in found:
        raise BackupError("The parsed-papers archive holds no ledger (batch/papers.sqlite)")
    try:
        con = sqlite3.connect(f"file:{ledger}?mode=ro", uri=True)
        try:
            statuses = dict(con.execute("SELECT status, count(*) FROM papers GROUP BY status").fetchall())
        finally:
            con.close()
    except sqlite3.Error as exc:
        raise BackupError(f"The ledger in the parsed-papers archive does not open ({type(exc).__name__})") from None
    names = list(found)
    return {
        "files": len(found),
        "tei_xml": sum(n.endswith(".tei.xml") for n in names),
        "body_text": sum(n.endswith(".body.txt") for n in names),
        "claim_files": sum(n.endswith(".claims.json") for n in names),
        "upload_records": sum(n.startswith("provenance/") for n in names),
        "ledger_papers": sum(statuses.values()),
        "ledger_by_status": statuses,
        "skipped_by_export": manifest.get("skipped") or [],
        "archive_verified": True,
    }


def download_parsed_archive(url: str, key: str, output: Path, temp_dir: Path) -> dict[str, object]:
    """Download and check the export. One retry: the worker can replace a file while the archive is written."""
    last: BackupError | None = None
    for attempt in (1, 2):
        try:
            request = urllib.request.Request(url, headers={"X-Intake-Key": key, "Accept": "application/gzip"})
            with urllib.request.urlopen(request, timeout=300) as response, output.open("wb") as target:
                while True:
                    block = response.read(1 << 20)
                    if not block:
                        break
                    target.write(block)
            result = inspect_parsed_archive(output, temp_dir)
            result.update(bytes=output.stat().st_size, sha256=_sha256(output))
            return result
        except urllib.error.HTTPError as exc:
            last = BackupError(f"The parsed-papers export answered HTTP {exc.code}"
                               + (" (the intake service does not have /api/parsed-export yet)" if exc.code == 404 else ""))
        except OSError as exc:
            last = BackupError(f"The parsed-papers export is unreachable ({type(exc).__name__})")
        except BackupError as exc:
            last = exc
        if attempt == 1:
            time.sleep(int(os.environ.get("KG_EXPORT_RETRY_SECONDS", "60")))
    raise last  # type: ignore[misc]


# ---------------------------------------------------------------- run

def run_summary(manifest: Mapping[str, object]) -> str:
    parts = []
    pdfs = manifest.get("pdfs") or {}
    if pdfs.get("error"):
        parts.append("PDFs FAILED")
    elif pdfs:
        parts.append(f"PDFs {pdfs['pdfs']} ({int(pdfs['bytes']) // (1 << 20)} MB): {pdfs['uploaded_tonight']} uploaded tonight, "
                     f"{pdfs['already_stored']} already stored")
    parsed = manifest.get("parsed_papers") or {}
    if parsed.get("error"):
        parts.append("parsed papers FAILED")
    elif parsed:
        parts.append(f"parsed papers {parsed['files']} files ({parsed['tei_xml']} TEI, {parsed['body_text']} body texts, "
                     f"{parsed['claim_files']} claim files), ledger {parsed['ledger_papers']} papers")
    return "; ".join(parts)[:900]


def main(env: Mapping[str, str] | None = None) -> int:
    source_env = dict(os.environ if env is None else env)
    if env is None:
        for name in SECRET_VARIABLES:          # child programs (aws) get none of these
            os.environ.pop(name, None)
    bucket = _required(source_env, "BACKUP_S3_BUCKET")
    prefix = str(source_env.get("BACKUP_S3_PREFIX", "meatcode")).strip("/") or "meatcode"
    verify_bucket(bucket)
    now = datetime.now(timezone.utc)
    base_key = f"{prefix}/nightly/{now:%Y-%m-%d}"
    manifest: dict[str, object] = {
        "format_version": 1, "created_utc": now.isoformat(), "git_commit": source_env.get("GITHUB_SHA", "local"),
        "github_run_id": source_env.get("GITHUB_RUN_ID"), "pdfs": None, "parsed_papers": None,
    }
    problems = []
    with tempfile.TemporaryDirectory(prefix="meatcode-sources-backup-") as temp:
        temp_dir = Path(temp)
        try:
            connection = open_sources_database(sources_database_url(source_env))
            try:
                manifest["pdfs"] = backup_pdfs(connection, bucket=bucket, prefix=prefix, base_key=base_key, temp_dir=temp_dir)
            finally:
                connection.close()
            print("PDFs: " + json.dumps({k: v for k, v in manifest["pdfs"].items() if k != "by_status"}))
        except BackupError as exc:
            manifest["pdfs"] = {"error": public_summary(exc)}
            problems.append(f"PDFs: {public_summary(exc)}")

        try:
            archive = temp_dir / "parsed_papers.tar.gz"
            result = download_parsed_archive(parsed_export_url(source_env), _required(source_env, "KG_EXPORT_KEY"),
                                             archive, temp_dir)
            key = f"{base_key}/parsed_papers.tar.gz"
            upload_verified(archive, bucket=bucket, key=key, sha256=str(result["sha256"]), content_type="application/gzip")
            result["s3_key"] = key
            manifest["parsed_papers"] = result
            print(f"Parsed papers: {result['files']} files, {result['bytes']} bytes, ledger {result['ledger_papers']} papers")
        except BackupError as exc:
            manifest["parsed_papers"] = {"error": public_summary(exc)}
            problems.append(f"parsed papers: {public_summary(exc)}")

        path = temp_dir / "sources-manifest.json"
        path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        digest = _sha256(path)
        upload_verified(path, bucket=bucket, key=f"{base_key}/sources-manifest.json", sha256=digest, content_type="application/json")
        upload_verified(path, bucket=bucket, key=f"{prefix}/latest/sources-manifest.json", sha256=digest, content_type="application/json")

    if source_env.get("GITHUB_ACTIONS") == "true":
        print("::notice title=Sources backup result::" + run_summary(manifest))
    if problems:
        raise BackupError("; ".join(problems))
    print(f"Sources backup complete: s3://{bucket}/{base_key}/sources-manifest.json")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BackupError as exc:
        print(f"SOURCES BACKUP FAILED: {exc}", file=sys.stderr)
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::error title=Sources backup failed::{public_summary(exc)}")
        raise SystemExit(1)
