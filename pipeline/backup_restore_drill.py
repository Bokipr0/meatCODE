#!/usr/bin/env python3
"""Restore drill: prove the newest nightly backup can really be loaded.

Last updated: 2026-12-10 UTC · Claude (Opus 5.5) · also drills the newest PDFs-and-parsed-papers backup (latest/sources-manifest.json): every PDF downloaded and checked against its sha256 and size, the services' files archive restored and every file's content checked against its sha256 · prev: 2026-12-04 UTC · Claude (Fable 5.2, graph audit session) · the drill database password reaches dropdb / createdb / psql / pg_restore (drill #2 failed on "dropdb failed" because it was stripped) · prev: 2026-12-03 same session, vector extension in the drill database · prev: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · first version.

Reads `<prefix>/latest/manifest.json` from the backup bucket, downloads every file it lists, checks each
against its recorded SHA-256, then:
  * databases  - restores each dump into a throwaway Postgres (the job's own service container), and
                 checks that every table in the archive exists afterwards and counts its rows;
  * code       - verifies the git bundle and clones it;
  * graph      - reads the knowledge-graph archive back (every JSON parses, the graph has nodes).
  * sources    - the newest PDFs-and-parsed-papers backup: every PDF in that night's list is downloaded and checked
                 against its sha256, size and PDF header; the services' files archive is restored into the throwaway
                 Postgres and every file's content is checked against the sha256 recorded with it.
Neon-only objects (the pg_session_jwt extension and things that depend on it or on Neon roles) cannot exist
in plain Postgres; they are skipped or reported, never counted as a failure. A table or its data failing is.
Writes a report next to the backups and a one-line result on the run summary. Changes nothing in Neon.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nightly_s3_backup as backup  # noqa: E402  (shared: checksums, child environments, graph check)

CRITICAL = {"TABLE", "TABLE DATA", "SCHEMA", "SEQUENCE SET"}
TOC_LINE = re.compile(r"^\d+; \d+ \d+ (TABLE DATA|TABLE) (\S+) (\S+) \S+$")
ERROR_ENTRY = re.compile(r"from TOC entry \d+; \d+ \d+ (.+)$")


def run(args: list[str], *, env=None, check=True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(args, env=env, text=True, capture_output=True, timeout=30 * 60)
    if check and result.returncode != 0:
        raise backup.CommandError(f"{Path(args[0]).name} failed: {(result.stderr or result.stdout).strip()[:500]}",
                                  f"{Path(args[0]).name} failed; open this step's log for its message")
    return result


def toc_tables(listing: str) -> tuple[set[str], set[str], list[str]]:
    """(tables, tables with data, the restore list without extension entries) from `pg_restore --list`."""
    tables, with_data, keep = set(), set(), []
    for line in listing.splitlines():
        if not line.startswith(";") and (" EXTENSION " in line or re.search(r" COMMENT - EXTENSION ", line)):
            continue
        keep.append(line)
        match = TOC_LINE.match(line)
        if match:
            (with_data if match.group(1) == "TABLE DATA" else tables).add(f"{match.group(2)}.{match.group(3)}")
    return tables, with_data, keep


def classify_errors(stderr: str) -> tuple[dict[str, int], list[str]]:
    """Count pg_restore errors by the kind of object they hit; list the ones that matter."""
    kinds: dict[str, int] = {}
    critical: list[str] = []
    for line in stderr.splitlines():
        match = ERROR_ENTRY.search(line)
        if not match:
            continue
        words = match.group(1).split(" ")
        size = 0
        while size < len(words) and words[size].isupper():      # the kind is the leading upper-case words
            size += 1
        kind, rest = " ".join(words[:size]) or "OTHER", words[size:]
        kinds[kind] = kinds.get(kind, 0) + 1
        if kind in CRITICAL:
            critical.append(f"{kind} {'.'.join(rest[:2])}")
    return kinds, critical


def fetch(bucket: str, key: str, target: Path, sha256: str) -> None:
    run(["aws", "s3", "cp", f"s3://{bucket}/{key}", str(target), "--only-show-errors"], env=backup._aws_process_env())
    if backup._sha256(target) != sha256:
        raise backup.BackupError(f"Checksum mismatch after download: {key}")


def drill_pg_env(source=None) -> dict[str, str]:
    """Environment for dropdb / createdb / psql / pg_restore against the job's own throwaway Postgres.

    The shared helper removes every credential, PGPASSWORD included, so on 3 Dec (drill #2) dropdb could not sign
    in to the throwaway database and every database part failed. That one password is put back here; it belongs
    to the job's local Postgres only. Real database URLs and AWS keys stay removed."""
    env = backup._plain_process_env()
    password = (os.environ if source is None else source).get("PGPASSWORD")
    if password:
        env["PGPASSWORD"] = password
    return env


# Neon stamps columns with a storage option of its own (`pg_attver`, seen on every LightRAG table on 10 Dec 2026).
# Plain Postgres rejects it, and pg_restore runs a table's CREATE together with those ALTERs as one command, so the
# whole table was lost. The table definitions are therefore restored from SQL with that option taken out.
NEON_ATTVER = re.compile(r"^ALTER TABLE ONLY \S+ ALTER COLUMN \S+ SET \(pg_attver=\d+\);\n", re.M)
NEON_ATTVER_OPTION = re.compile(r"(?:,\s*pg_attver=\d+|pg_attver=\d+,\s*)")


def portable_restore(dump: Path, name: str, temp: Path, label: str, pg_env: dict, use_list: Path | None = None):
    """Restore `dump` into database `name` of the throwaway Postgres. Table definitions go through SQL with Neon's
    column option removed; data and indexes/constraints through pg_restore (its errors keep their TOC entries).
    Returns (pg_restore stderr for data and constraints, psql stderr for definitions, Neon options removed)."""
    listing = ["--use-list", str(use_list)] if use_list else []
    pre = temp / f"{label}.pre-data.sql"
    run(["pg_restore", "--no-owner", "--no-privileges", "--section=pre-data", "--file", str(pre), *listing, str(dump)], env=pg_env)
    text = pre.read_text()
    removed = len(NEON_ATTVER.findall(text)) + len(NEON_ATTVER_OPTION.findall(text))
    pre.write_text(NEON_ATTVER_OPTION.sub("", NEON_ATTVER.sub("", text)))
    definitions = run(["psql", "-q", "-X", "-d", name, "-f", str(pre)], env=pg_env, check=False)
    rest = run(["pg_restore", "--no-owner", "--no-privileges", "--section=data", "--section=post-data",
                "--dbname", name, *listing, str(dump)], env=pg_env, check=False)
    return rest.stderr, definitions.stderr, removed


def drill_database(entry: dict, bucket: str, temp: Path) -> dict:
    label = re.sub(r"[^a-z0-9_]", "", str(entry["database"]).lower()) or "db"
    dump, name = temp / f"{label}.dump", f"drill_{label}"
    fetch(bucket, entry["s3_key"], dump, entry["sha256"])
    pg_env = drill_pg_env()
    listing = run(["pg_restore", "--list", str(dump)], env=pg_env).stdout
    tables, with_data, keep = toc_tables(listing)
    (temp / f"{label}.list").write_text("\n".join(keep) + "\n")
    run(["dropdb", "--if-exists", name], env=pg_env)
    run(["createdb", name], env=pg_env)
    # Extension entries are left out of the restore (most are Neon-only). pgvector is the exception: tables with
    # vector columns (the knowledge graph's embeddings) cannot be created without it, and the job's Postgres has it.
    wants_vector = bool(re.search(r"^\d+; \d+ \d+ EXTENSION - vector\b", listing, re.M))
    vector_ready = wants_vector and run(["psql", "-At", "-d", name, "-c", "CREATE EXTENSION IF NOT EXISTS vector"],
                                        env=pg_env, check=False).returncode == 0
    restore_errors, _definition_errors, neon_options = portable_restore(dump, name, temp, label, pg_env, temp / f"{label}.list")
    kinds, critical = classify_errors(restore_errors)
    found = set(run(["psql", "-At", "-d", name, "-c",
                     "SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema')"],
                    env=pg_env).stdout.split())
    missing = sorted(tables - found)
    rows = {}
    for table in sorted(tables & found):
        schema, _, relation = table.partition(".")
        rows[table] = int(run(["psql", "-At", "-d", name, "-c", f'SELECT count(*) FROM "{schema}"."{relation}"'], env=pg_env).stdout.strip())
    run(["dropdb", "--if-exists", name], env=pg_env)
    problems = [f"missing table {t}" for t in missing] + [f"restore error on {c}" for c in critical]
    if wants_vector and not vector_ready:
        problems.append("the archive needs the vector extension, which the drill database does not have")
    if not tables:
        problems.append("the archive lists no tables")
    return {"database": entry["database"], "tables_in_archive": len(tables), "tables_restored": len(tables & found),
            "tables_with_data": len(with_data), "rows_restored": sum(rows.values()),
            "largest_tables": dict(sorted(rows.items(), key=lambda kv: -kv[1])[:10]),
            "skipped_neon_only_errors": kinds, "neon_column_options_removed": neon_options, "problems": problems}


def drill_code(entry: dict, bucket: str, temp: Path) -> dict:
    bundle = temp / "code.bundle"
    fetch(bucket, entry["s3_key"], bundle, entry["sha256"])
    git_env = backup._plain_process_env()
    clone = temp / "code-restored"
    run(["git", "clone", "--quiet", str(bundle), str(clone)], env=git_env)
    run(["git", "-C", str(clone), "fsck", "--no-dangling"], env=git_env)
    commits = int(run(["git", "-C", str(clone), "rev-list", "--all", "--count"], env=git_env).stdout.strip())
    branches = sorted(line.strip()[len("origin/"):] for line in
                      run(["git", "-C", str(clone), "branch", "-r", "--format=%(refname:short)"], env=git_env).stdout.splitlines()
                      if line.strip().startswith("origin/") and not line.strip().endswith("/HEAD"))
    problems = [] if set(entry.get("branches", [])) <= set(branches) else ["branches missing after clone"]
    return {"commits": commits, "branches": len(branches), "problems": problems}


def drill_graph(entry: dict, bucket: str, temp: Path) -> dict:
    archive = temp / "kg.tar.gz"
    fetch(bucket, entry["s3_key"], archive, entry["sha256"])
    seen = backup.inspect_graph_archive(archive)
    problems = [] if (seen["nodes"], seen["edges"]) == (entry.get("nodes"), entry.get("edges")) else ["graph counts differ from the manifest"]
    return dict(seen, problems=problems)


PDF_MAGIC = b"%PDF"


def drill_pdfs(entry: dict, bucket: str, temp: Path) -> dict:
    """Every PDF listed for that night: download, then size, sha256 and the PDF header must match the list."""
    listing = temp / "pdf_index.json"
    run(["aws", "s3", "cp", f"s3://{bucket}/{entry['list_key']}", str(listing), "--only-show-errors"],
        env=backup._aws_process_env())
    rows = json.loads(listing.read_text()).get("pdfs") or []
    problems, checked, total = [], 0, 0
    if len(rows) != entry.get("pdfs"):
        problems.append(f"the night's list holds {len(rows)} PDFs, the manifest says {entry.get('pdfs')}")
    target = temp / "pdf-check.pdf"
    for row in rows:
        key, sha, size = row.get("s3_key"), str(row.get("sha256")), int(row.get("size_bytes") or 0)
        if not key:
            continue
        try:
            run(["aws", "s3", "cp", f"s3://{bucket}/{key}", str(target), "--only-show-errors"], env=backup._aws_process_env())
        except backup.BackupError:
            problems.append(f"PDF {sha[:12]} could not be downloaded")
            continue
        body = target.read_bytes()
        target.unlink()
        if len(body) != size or hashlib.sha256(body).hexdigest() != sha or not body.startswith(PDF_MAGIC):
            problems.append(f"PDF {sha[:12]} does not match its size, sha256 or PDF header")
            continue
        checked += 1
        total += size
    statuses: dict[str, int] = {}
    for row in rows:
        statuses[str(row.get("graph_status"))] = statuses.get(str(row.get("graph_status")), 0) + 1
    return {"pdfs_listed": len(rows), "pdfs_checked": checked, "pdf_bytes_checked": total, "by_status": statuses,
            "problems": problems[:20]}


def drill_service_files(entry: dict, bucket: str, temp: Path) -> dict:
    """Restore knowledge_graph.service_file alone; per service the counts must match the backup's, and every file's
    content must still hash to the sha256 stored beside it (that is what a rebuilt service disk is made from)."""
    dump, name = temp / "service_files.dump", "drill_service_files"
    fetch(bucket, entry["s3_key"], dump, entry["sha256"])
    pg_env = drill_pg_env()
    run(["dropdb", "--if-exists", name], env=pg_env)
    run(["createdb", name], env=pg_env)
    run(["psql", "-At", "-d", name, "-c", "CREATE SCHEMA IF NOT EXISTS knowledge_graph"], env=pg_env)
    restore_errors, _definition_errors, neon_options = portable_restore(dump, name, temp, "service_files", pg_env)
    kinds, critical = classify_errors(restore_errors)
    rows = run(["psql", "-At", "-F", "|", "-d", name, "-c",
                "SELECT service, count(*) FILTER (WHERE deleted_at IS NULL), count(*) FILTER (WHERE deleted_at IS NOT NULL), "
                "coalesce(sum(size_bytes), 0), count(*) FILTER (WHERE encode(sha256(content), 'hex') <> sha256 "
                "OR octet_length(content) <> size_bytes) FROM knowledge_graph.service_file GROUP BY service ORDER BY service"],
               env=pg_env, check=False)
    run(["dropdb", "--if-exists", name], env=pg_env)
    problems = [f"restore error on {c}" for c in critical]
    services: dict[str, dict[str, int]] = {}
    if rows.returncode != 0:
        problems.append("the services' files table is not readable after the restore")
    for line in rows.stdout.split():
        service, live, gone, size, bad = line.split("|")
        services[service] = {"files": int(live), "deleted": int(gone), "bytes": int(size)}
        if int(bad):
            problems.append(f"{service}: {bad} files whose content does not match their sha256")
    expected = entry.get("services") or {}
    if services != expected:
        problems.append(f"restored files per service {services} differ from the backup's {expected}")
    return {"services": services, "skipped_neon_only_errors": kinds, "neon_column_options_removed": neon_options,
            "problems": problems}


def sources_parts(bucket: str, prefix: str, temp: Path) -> tuple[list, dict]:
    """(drill parts, short facts) for the newest PDFs-and-parsed-papers backup."""
    path = temp / "sources-manifest.json"
    run(["aws", "s3", "cp", f"s3://{bucket}/{prefix}/latest/sources-manifest.json", str(path), "--only-show-errors"],
        env=backup._aws_process_env())
    manifest = json.loads(path.read_text())
    facts = {"sources_backup_utc": manifest.get("created_utc"), "sources_run_id": manifest.get("github_run_id")}
    parts = []
    pdfs, files = manifest.get("pdfs") or {}, manifest.get("service_files") or {}
    parts.append(("PDFs", drill_pdfs, pdfs) if pdfs.get("list_key") else
                 ("PDFs", lambda e, b, t: {"problems": [str(e.get("error") or "no PDF list in the backup")]}, pdfs))
    parts.append(("services' files", drill_service_files, files) if files.get("s3_key") else
                 ("services' files", lambda e, b, t: {"problems": [str(e.get("error") or "no services' files archive in the backup")]}, files))
    return parts, facts


def main(env=None) -> int:
    source = dict(os.environ if env is None else env)
    bucket = backup._required(source, "BACKUP_S3_BUCKET")
    prefix = str(source.get("BACKUP_S3_PREFIX", "meatcode")).strip("/") or "meatcode"
    report: dict[str, object] = {"drill_utc": datetime.now(timezone.utc).isoformat(), "github_run_id": source.get("GITHUB_RUN_ID")}
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="meatcode-restore-drill-") as temp_name:
        temp = Path(temp_name)
        manifest_path = temp / "manifest.json"
        run(["aws", "s3", "cp", f"s3://{bucket}/{prefix}/latest/manifest.json", str(manifest_path), "--only-show-errors"],
            env=backup._aws_process_env())
        manifest = json.loads(manifest_path.read_text())
        report["backup_run_id"] = manifest.get("run_id")
        parts = [("database " + str(e.get("database")), drill_database, e) for e in manifest.get("databases", [])]
        for title, key, function in (("code", "code", drill_code), ("knowledge graph", "knowledge_graph", drill_graph)):
            if isinstance(manifest.get(key), dict) and manifest[key].get("s3_key"):
                parts.append((title, function, manifest[key]))
        try:
            more, facts = sources_parts(bucket, prefix, temp)
            parts += more
            report.update(facts)
        except (backup.BackupError, ValueError) as exc:
            parts.append(("sources", lambda e, b, t: {"problems": ["the PDFs-and-parsed-papers backup could not be read: " + str(e)]},
                          backup.public_summary(exc) if isinstance(exc, backup.BackupError) else "its manifest is not valid JSON"))
        results = {}
        for title, function, entry in parts:
            try:
                results[title] = function(entry, bucket, temp)
            except backup.BackupError as exc:
                results[title] = {"problems": [backup.public_summary(exc)]}
                print(f"DRILL PROBLEM in {title}: {exc}", file=sys.stderr)
            problems += [f"{title}: {p}" for p in results[title]["problems"]]
        report["results"], report["passed"] = results, not problems
        report_path = temp / "drill.json"
        report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        print(report_path.read_text())
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup.upload_verified(report_path, bucket=bucket, key=f"{prefix}/restore-drills/{stamp}.json",
                               sha256=backup._sha256(report_path), content_type="application/json")
    line = "; ".join(
        f"{title}: {r.get('tables_restored')}/{r.get('tables_in_archive')} tables, {r.get('rows_restored')} rows" if "tables_in_archive" in r
        else f"{title}: {r.get('commits')} commits, {r.get('branches')} branches" if "commits" in r
        else f"{title}: {r.get('nodes')} nodes, {r.get('edges')} edges" if "nodes" in r
        else f"{title}: {r.get('pdfs_checked')}/{r.get('pdfs_listed')} checked ({int(r.get('pdf_bytes_checked') or 0) >> 20} MB)" if "pdfs_listed" in r
        else f"{title}: " + ", ".join(f"{s} {v['files']} files" for s, v in r["services"].items()) if r.get("services") else f"{title}: failed"
        for title, r in results.items())
    if source.get("GITHUB_ACTIONS") == "true":
        level = "error" if problems else "notice"
        print(f"::{level} title=Restore drill of backup {report['backup_run_id']}::{(('FAILED: ' + '; '.join(problems)) if problems else ('PASSED. ' + line))[:900]}")
    if problems:
        raise backup.BackupError("Restore drill failed: " + "; ".join(problems))
    print("Restore drill passed. " + line)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except backup.BackupError as exc:
        print(f"RESTORE DRILL FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)
