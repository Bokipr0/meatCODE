#!/usr/bin/env python3
"""Nightly backup of the papers' sources to S3: the original PDFs and everything GROBID made from them.

Last updated: 2026-12-08 22:36 UTC · Claude (Opus 5.5) · the parsed papers now come from Neon: the intake and audit
disks are mirrored to knowledge_graph.service_file, which this job dumps (pg_dump, read back); the intake's
/api/parsed-export is removed · prev: 2026-12-08 22:20 UTC · first version (Lior: "add a new action workflow that also
saves the PDFs" and "make sure all of the parsed, chunked and vectorized data is saved in the S3 backup").

Why a second job: the main nightly job (nightly_s3_backup.py) already stores LightRAG's own database, which holds
the text chunks, the vectors, the graph and the full text each paper was given to LightRAG with. Two things were
in no backup:

  1. The original PDFs. They live in Neon (branch kg-lightrag, database neondb, table knowledge_graph.pdf_source),
     a database the main job does not dump.
  2. What the intake worker made from them: GROBID's TEI XML and extracted body text, the Claude-extracted claim
     files, the paper ledger (papers.sqlite: status, DOI and reason per paper, including papers held for review,
     duplicates and failures that never reached LightRAG), the upload records; and the audit service's
     audit.sqlite (proposals, edits, change log). Since 2026-12-08 these are mirrored from the Render disks to
     Neon, table knowledge_graph.service_file (infra/kg-intake/disk_mirror.py), beside the PDFs.

What this job stores, in the same bucket and prefix as the main job:

  * meatcode/pdfs/<sha256>.pdf: each PDF once, kept for good (no expiry rule covers meatcode/pdfs/). A PDF
    never changes, so a night only uploads the PDFs that are new. Which PDFs are already stored is recorded in
    meatcode/pdfs/index.json (the backup role may not list the bucket). If that index cannot be read, every PDF
    is uploaded again: slower, never incomplete.
  * meatcode/nightly/YYYY-MM-DD/pdf_index.json: every PDF row of that night (file name, uploader, DOI, status,
    size) without the bytes, with the key of its stored copy.
  * meatcode/nightly/YYYY-MM-DD/service_files.dump: pg_dump of knowledge_graph.service_file (custom format),
    checked with pg_restore --list; its row and byte counts per service are in the manifest.
  * meatcode/nightly/YYYY-MM-DD/sources-manifest.json and meatcode/latest/sources-manifest.json: what was stored.

Uploads use the main job's checks (bucket versioning, encryption and public-access block; size, sha256 and
encryption read back after each upload). The database is opened read-only. No address, key or paper text is printed.

Settings (GitHub): KG_LIGHTRAG_DATABASE_URL_UNPOOLED (the same branch; this job opens its database
KG_SOURCES_DATABASE, default neondb, with the same login) or KG_SOURCES_DATABASE_URL_UNPOOLED to give the address
directly; BACKUP_S3_BUCKET, BACKUP_S3_PREFIX. Needs pg_dump/pg_restore (PostgreSQL client 18) and psycopg2.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Mapping
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nightly_s3_backup import (  # noqa: E402  (sibling module)
    BackupError, _aws_process_env, _database_process_env, _required, _run, _sha256, postgres_connection, public_summary,
    upload_verified, verify_bucket,
)

PDF_TABLE = "knowledge_graph.pdf_source"
FILES_TABLE = "knowledge_graph.service_file"
INDEX_SAVE_EVERY = 25          # PDFs uploaded between two saves of the index, so a cut-off night keeps its progress
SECRET_VARIABLES = ("KG_SOURCES_DATABASE_URL_UNPOOLED", "KG_LIGHTRAG_DATABASE_URL_UNPOOLED")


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


# ---------------------------------------------------------------- the services' files

def service_file_counts(connection) -> dict[str, dict[str, int]]:
    """Files per service as Neon holds them (current and deleted), with their size."""
    with connection.cursor() as cur:
        cur.execute(f"SELECT service, count(*) FILTER (WHERE deleted_at IS NULL), count(*) FILTER (WHERE deleted_at IS NOT NULL), "
                    f"coalesce(sum(size_bytes), 0) FROM {FILES_TABLE} GROUP BY service ORDER BY service")
        return {service: {"files": int(live), "deleted": int(gone), "bytes": int(size)} for service, live, gone, size in cur.fetchall()}


def dump_service_files(url: str, output: Path) -> dict[str, object]:
    """pg_dump of the mirror table alone, then pg_restore --list must show its data. The address goes to pg_dump only
    as libpq settings in its environment, never on its command line."""
    connection_env, _ = postgres_connection(url)
    _run(["pg_dump", "--format=custom", "--compress=6", "--no-owner", "--no-privileges", "--no-password",
          f"--table={FILES_TABLE}", f"--file={output}"], env=_database_process_env(connection_env))
    if not output.is_file() or output.stat().st_size == 0:
        raise BackupError("pg_dump created an empty archive of the service files")
    listing = _run(["pg_restore", "--list", str(output)]).stdout
    if not any("TABLE DATA knowledge_graph service_file" in line for line in listing.splitlines()):
        raise BackupError("The service-files archive holds no table data")
    return {"bytes": output.stat().st_size, "sha256": _sha256(output), "archive_list_verified": True}


# ---------------------------------------------------------------- run

def run_summary(manifest: Mapping[str, object]) -> str:
    parts = []
    pdfs = manifest.get("pdfs") or {}
    if pdfs.get("error"):
        parts.append("PDFs FAILED")
    elif pdfs:
        parts.append(f"PDFs {pdfs['pdfs']} ({int(pdfs['bytes']) // (1 << 20)} MB): {pdfs['uploaded_tonight']} uploaded tonight, "
                     f"{pdfs['already_stored']} already stored")
    files = manifest.get("service_files") or {}
    if files.get("error"):
        parts.append("service files FAILED")
    elif files:
        per = files.get("services") or {}
        parts.append("service files " + (", ".join(f"{name} {v['files']} ({v['bytes'] // (1 << 20)} MB)" for name, v in per.items())
                                         or "none yet"))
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
        "github_run_id": source_env.get("GITHUB_RUN_ID"), "pdfs": None, "service_files": None,
    }
    problems = []
    with tempfile.TemporaryDirectory(prefix="meatcode-sources-backup-") as temp:
        temp_dir = Path(temp)
        try:
            url = sources_database_url(source_env)
            connection = open_sources_database(url)
        except BackupError as exc:
            url, connection = None, None
            manifest["pdfs"] = manifest["service_files"] = {"error": public_summary(exc)}
            problems.append(f"database: {public_summary(exc)}")
        if connection is not None:
            try:
                try:
                    manifest["pdfs"] = backup_pdfs(connection, bucket=bucket, prefix=prefix, base_key=base_key, temp_dir=temp_dir)
                    print("PDFs: " + json.dumps({k: v for k, v in manifest["pdfs"].items() if k != "by_status"}))
                except BackupError as exc:
                    manifest["pdfs"] = {"error": public_summary(exc)}
                    problems.append(f"PDFs: {public_summary(exc)}")
                except Exception as exc:  # noqa: BLE001 - a database error names no secret by class
                    manifest["pdfs"] = {"error": f"database error ({type(exc).__name__})"}
                    problems.append(f"PDFs: database error ({type(exc).__name__})")
                connection.rollback()                  # the next step starts on a clean transaction
                try:
                    counts = service_file_counts(connection)
                    archive = temp_dir / "service_files.dump"
                    result = dump_service_files(url, archive)
                    key = f"{base_key}/service_files.dump"
                    upload_verified(archive, bucket=bucket, key=key, sha256=str(result["sha256"]),
                                    content_type="application/octet-stream")
                    result.update(s3_key=key, services=counts)
                    manifest["service_files"] = result
                    print(f"Service files: {json.dumps(counts)}, archive {result['bytes']} bytes")
                except BackupError as exc:
                    manifest["service_files"] = {"error": public_summary(exc)}
                    problems.append(f"service files: {public_summary(exc)}")
                except Exception as exc:  # noqa: BLE001 - a database error names no secret by class
                    manifest["service_files"] = {"error": f"database error ({type(exc).__name__})"}
                    problems.append(f"service files: database error ({type(exc).__name__})")
            finally:
                connection.close()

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
