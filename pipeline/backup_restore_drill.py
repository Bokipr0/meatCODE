#!/usr/bin/env python3
"""Restore drill: prove the newest nightly backup can really be loaded.

Last updated: 2026-12-04 UTC · Claude (Fable 5.2, graph audit session) · the drill database password reaches dropdb / createdb / psql / pg_restore (drill #2 failed on "dropdb failed" because it was stripped) · prev: 2026-12-03 same session, vector extension in the drill database · prev: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · first version.

Reads `<prefix>/latest/manifest.json` from the backup bucket, downloads every file it lists, checks each
against its recorded SHA-256, then:
  * databases  - restores each dump into a throwaway Postgres (the job's own service container), and
                 checks that every table in the archive exists afterwards and counts its rows;
  * code       - verifies the git bundle and clones it;
  * graph      - reads the knowledge-graph archive back (every JSON parses, the graph has nodes).
Neon-only objects (the pg_session_jwt extension and things that depend on it or on Neon roles) cannot exist
in plain Postgres; they are skipped or reported, never counted as a failure. A table or its data failing is.
Writes a report next to the backups and a one-line result on the run summary. Changes nothing in Neon.
"""
from __future__ import annotations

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
    restore = run(["pg_restore", "--no-owner", "--no-privileges", "--dbname", name,
                   "--use-list", str(temp / f"{label}.list"), str(dump)], env=pg_env, check=False)
    kinds, critical = classify_errors(restore.stderr)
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
            "skipped_neon_only_errors": kinds, "problems": problems}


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
        else f"{title}: {r.get('nodes')} nodes, {r.get('edges')} edges" if "nodes" in r else f"{title}: failed"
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
