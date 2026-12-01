#!/usr/bin/env python3
"""Create verified Neon pg_dump archives and upload them to a versioned S3 bucket.

Last updated: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · also backs up the code: when BACKUP_CODE_DIR
names a full git checkout, every branch and tag with its history is packed into one `code.bundle`, verified
and uploaded beside the database archives. A code failure never stops the database backup.

This program is intentionally dependency-free. It delegates database backup/validation to
Postgres' pg_dump/pg_restore and storage to the AWS CLI. Credentials are accepted only via
environment variables and are never placed in command arguments or output.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping
from urllib.parse import parse_qs, unquote, urlsplit


DATABASE_URL_VARIABLES = (
    ("science", "SCIENCE_DATABASE_URL_UNPOOLED"),
    ("research", "RESEARCH_DATABASE_URL_UNPOOLED"),
)


class BackupError(RuntimeError):
    """An expected backup precondition or verification failed."""


@dataclass(frozen=True)
class DatabaseTarget:
    label: str
    variable: str
    connection_env: dict[str, str]
    identity: tuple[str, int, str]


def _required(env: Mapping[str, str], name: str) -> str:
    value = str(env.get(name, "")).strip()
    if not value:
        raise BackupError(f"Required environment variable {name} is not set")
    return value


def postgres_connection(url: str) -> tuple[dict[str, str], tuple[str, int, str]]:
    """Convert a direct Postgres URL into libpq environment variables.

    Keeping the URL out of pg_dump's command line prevents credentials from appearing in
    process listings or error messages. Pooled Neon URLs are rejected rather than silently
    rewritten so the configured secret is explicit and testable.
    """
    parsed = urlsplit(url)
    if parsed.scheme not in {"postgres", "postgresql"}:
        raise BackupError("Database URL must use postgres:// or postgresql://")
    if not parsed.hostname or not parsed.username or not parsed.path.strip("/"):
        raise BackupError("Database URL must include host, user, and database name")
    if "-pooler." in parsed.hostname:
        raise BackupError("Use Neon's direct/unpooled URL; the hostname must not contain '-pooler'")

    query = parse_qs(parsed.query)
    database = unquote(parsed.path.lstrip("/"))
    port = parsed.port or 5432
    connection = {
        "PGHOST": parsed.hostname,
        "PGPORT": str(port),
        "PGDATABASE": database,
        "PGUSER": unquote(parsed.username),
        "PGSSLMODE": query.get("sslmode", ["require"])[0],
        "PGCONNECT_TIMEOUT": "30",
    }
    if parsed.password is not None:
        connection["PGPASSWORD"] = unquote(parsed.password)
    if query.get("channel_binding"):
        connection["PGCHANNELBINDING"] = query["channel_binding"][0]
    return connection, (parsed.hostname, port, database)


def load_targets(env: Mapping[str, str]) -> list[DatabaseTarget]:
    targets: list[DatabaseTarget] = []
    for label, variable in DATABASE_URL_VARIABLES:
        connection, identity = postgres_connection(_required(env, variable))
        targets.append(DatabaseTarget(label, variable, connection, identity))
    if len({target.identity for target in targets}) != len(targets):
        raise BackupError("Science and research backup URLs point to the same database")
    return targets


def _run(args: list[str], *, env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            args,
            env=dict(env) if env is not None else None,
            check=True,
            text=True,
            capture_output=True,
            timeout=45 * 60,
        )
    except FileNotFoundError as exc:
        raise BackupError(f"Required program is not installed: {args[0]}") from exc
    except subprocess.CalledProcessError as exc:
        diagnostic = (exc.stderr or exc.stdout or "command failed").strip()[:500]
        raise BackupError(f"{Path(args[0]).name} failed: {diagnostic}") from exc
    except subprocess.TimeoutExpired as exc:
        raise BackupError(f"{Path(args[0]).name} exceeded the 45 minute timeout") from exc


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _database_process_env(connection: Mapping[str, str]) -> dict[str, str]:
    process_env = dict(os.environ)
    # pg_dump needs neither the original database URLs nor temporary AWS credentials.
    # Remove them so each child process receives only the credential class it requires.
    for _, variable in DATABASE_URL_VARIABLES:
        process_env.pop(variable, None)
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        process_env.pop(key, None)
    for key in (
        "PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD", "PGSSLMODE",
        "PGCONNECT_TIMEOUT", "PGSERVICE", "PGSERVICEFILE", "PGPASSFILE",
    ):
        process_env.pop(key, None)
    process_env.update(connection)
    return process_env


def _aws_process_env() -> dict[str, str]:
    process_env = dict(os.environ)
    for _, variable in DATABASE_URL_VARIABLES:
        process_env.pop(variable, None)
    for key in ("PGPASSWORD", "PGPASSFILE"):
        process_env.pop(key, None)
    return process_env


def _plain_process_env() -> dict[str, str]:
    """Environment for git: it needs neither database nor AWS credentials."""
    process_env = dict(os.environ)
    for _, variable in DATABASE_URL_VARIABLES:
        process_env.pop(variable, None)
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "PGPASSWORD", "PGPASSFILE"):
        process_env.pop(key, None)
    return process_env


def create_code_bundle(repo_dir: Path, output: Path) -> dict[str, object]:
    """Pack every branch and tag of the checkout, with full history, into one git bundle.

    Works on a private mirror so the checkout itself is never changed. A CI checkout holds the other
    branches only as origin/<name>; they are restored to plain branch names inside the mirror, so the
    backup is recovered with an ordinary `git clone code.bundle`.
    """
    git_env = _plain_process_env()
    if _run(["git", "-C", str(repo_dir), "rev-parse", "--is-shallow-repository"], env=git_env).stdout.strip() != "false":
        raise BackupError("Code checkout is shallow; the backup needs full history (checkout fetch-depth: 0)")
    mirror = output.parent / "code-mirror.git"
    _run(["git", "clone", "--quiet", "--mirror", str(repo_dir), str(mirror)], env=git_env)
    git = ["git", "--git-dir", str(mirror)]
    remote_refs = _run(git + ["for-each-ref", "--format=%(refname)", "refs/remotes/origin/"], env=git_env).stdout.split()
    for ref in remote_refs:
        name = ref[len("refs/remotes/origin/"):]
        if name and name != "HEAD":
            _run(git + ["update-ref", f"refs/heads/{name}", ref], env=git_env)
    # HEAD goes in too, so a plain clone of the bundle also checks out the files of the default branch.
    _run(git + ["bundle", "create", str(output), "HEAD", "--branches", "--tags"], env=git_env)
    if not output.is_file() or output.stat().st_size == 0:
        raise BackupError("git created an empty code bundle")
    _run(git + ["bundle", "verify", str(output)], env=git_env)
    heads = _run(git + ["bundle", "list-heads", str(output)], env=git_env).stdout.splitlines()
    branches = sorted(line.split(" ", 1)[1][len("refs/heads/"):] for line in heads if " refs/heads/" in line)
    if not branches:
        raise BackupError("The code bundle contains no branch")
    return {
        "bytes": output.stat().st_size,
        "sha256": _sha256(output),
        "branches": branches,
        "tags": sum(1 for line in heads if " refs/tags/" in line),
        "bundle_verified": True,
    }


def verify_bucket(bucket: str) -> None:
    aws_env = _aws_process_env()
    versioning = json.loads(_run([
        "aws", "s3api", "get-bucket-versioning", "--bucket", bucket, "--output", "json"
    ], env=aws_env).stdout or "{}")
    if versioning.get("Status") != "Enabled":
        raise BackupError("S3 bucket versioning must be Enabled before backups can run")

    encryption = json.loads(_run([
        "aws", "s3api", "get-bucket-encryption", "--bucket", bucket, "--output", "json"
    ], env=aws_env).stdout or "{}")
    rules = encryption.get("ServerSideEncryptionConfiguration", {}).get("Rules", [])
    if not rules:
        raise BackupError("S3 bucket default encryption is not configured")

    public_access = json.loads(_run([
        "aws", "s3api", "get-public-access-block", "--bucket", bucket, "--output", "json"
    ], env=aws_env).stdout or "{}").get("PublicAccessBlockConfiguration", {})
    required = ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets")
    if not all(public_access.get(key) is True for key in required):
        raise BackupError("All four S3 public-access-block settings must be enabled")


def upload_verified(path: Path, *, bucket: str, key: str, sha256: str, content_type: str) -> None:
    aws_env = _aws_process_env()
    _run([
        "aws", "s3", "cp", str(path), f"s3://{bucket}/{key}",
        "--only-show-errors", "--sse", "AES256", "--content-type", content_type,
        "--metadata", f"sha256={sha256}",
    ], env=aws_env)
    head = json.loads(_run([
        "aws", "s3api", "head-object", "--bucket", bucket, "--key", key, "--output", "json"
    ], env=aws_env).stdout)
    if int(head.get("ContentLength", -1)) != path.stat().st_size:
        raise BackupError(f"S3 size verification failed for {key}")
    if str(head.get("Metadata", {}).get("sha256", "")) != sha256:
        raise BackupError(f"S3 checksum metadata verification failed for {key}")
    if head.get("ServerSideEncryption") not in {"AES256", "aws:kms", "aws:kms:dsse"}:
        raise BackupError(f"S3 encryption verification failed for {key}")


def create_archive(target: DatabaseTarget, output: Path) -> dict[str, object]:
    process_env = _database_process_env(target.connection_env)
    _run([
        "pg_dump", "--format=custom", "--compress=6", "--no-owner", "--no-privileges",
        "--no-password", f"--file={output}",
    ], env=process_env)
    if not output.is_file() or output.stat().st_size == 0:
        raise BackupError(f"pg_dump created an empty archive for {target.label}")
    listing = _run(["pg_restore", "--list", str(output)]).stdout
    entries = sum(1 for line in listing.splitlines() if line and not line.startswith(";"))
    if entries == 0:
        raise BackupError(f"pg_restore found no archive entries for {target.label}")
    return {
        "database": target.label,
        "bytes": output.stat().st_size,
        "sha256": _sha256(output),
        "archive_entries": entries,
        "archive_list_verified": True,
    }


def main(env: Mapping[str, str] | None = None) -> int:
    source_env = dict(os.environ if env is None else env)
    bucket = _required(source_env, "BACKUP_S3_BUCKET")
    prefix = str(source_env.get("BACKUP_S3_PREFIX", "meatcode")).strip("/") or "meatcode"
    targets = load_targets(source_env)
    verify_bucket(bucket)

    now = datetime.now(timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%SZ")
    base_key = f"{prefix}/nightly/{now:%Y/%m/%d}/{run_id}"
    manifest: dict[str, object] = {
        "format_version": 1,
        "created_utc": now.isoformat(),
        "run_id": run_id,
        "git_commit": source_env.get("GITHUB_SHA", "local"),
        "github_run_id": source_env.get("GITHUB_RUN_ID"),
        "restore_tested": False,
        "databases": [],
        "code": None,
    }
    code_dir = str(source_env.get("BACKUP_CODE_DIR", "")).strip()
    code_error = None

    with tempfile.TemporaryDirectory(prefix="meatcode-nightly-backup-") as temp:
        temp_dir = Path(temp)
        for target in targets:
            archive = temp_dir / f"{target.label}.dump"
            result = create_archive(target, archive)
            key = f"{base_key}/{target.label}.dump"
            upload_verified(
                archive, bucket=bucket, key=key, sha256=str(result["sha256"]),
                content_type="application/octet-stream",
            )
            result["s3_key"] = key
            manifest["databases"].append(result)  # type: ignore[union-attr]
            print(f"Uploaded and verified {target.label}: {result['bytes']} bytes")

        if code_dir:
            # After the databases, and never fatal to them: a code problem is recorded in the manifest
            # and fails the run at the end, once the database archives and the manifest are safely stored.
            try:
                bundle = temp_dir / "code.bundle"
                result = create_code_bundle(Path(code_dir), bundle)
                key = f"{base_key}/code.bundle"
                upload_verified(
                    bundle, bucket=bucket, key=key, sha256=str(result["sha256"]),
                    content_type="application/octet-stream",
                )
                result["s3_key"] = key
                manifest["code"] = result
                print(f"Uploaded and verified code: {result['bytes']} bytes, {len(result['branches'])} branches")
            except BackupError as exc:
                code_error = str(exc)
                manifest["code"] = {"error": code_error}

        manifest_path = temp_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        manifest_sha = _sha256(manifest_path)
        upload_verified(
            manifest_path, bucket=bucket, key=f"{base_key}/manifest.json",
            sha256=manifest_sha, content_type="application/json",
        )
        # This stable object is the easy entry point for recovery tooling. Bucket versioning
        # preserves every prior value while the timestamped manifest remains immutable.
        upload_verified(
            manifest_path, bucket=bucket, key=f"{prefix}/latest/manifest.json",
            sha256=manifest_sha, content_type="application/json",
        )

    if code_error:
        raise BackupError(f"Databases are backed up, but the code backup failed: {code_error}")
    print(f"Nightly backup complete: s3://{bucket}/{base_key}/manifest.json")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BackupError as exc:
        print(f"BACKUP FAILED: {exc}", file=os.sys.stderr)
        raise SystemExit(1)
