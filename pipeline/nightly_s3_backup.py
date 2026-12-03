#!/usr/bin/env python3
"""Create verified Neon pg_dump archives and upload them to a versioned S3 bucket.

Last updated: 2026-12-03 UTC · Claude (Fable 5.2, graph audit session) · optional third database (LightRAG's Postgres storage, KG_LIGHTRAG_DATABASE_URL_UNPOOLED); a 409 from the file export is not a failure when that database is dumped · prev: 2026-12-01 17:53 UTC · Lior with Claude (Fable 5.2) · one "Backup result" line of counts on the run page · prev: 2026-12-01 14:35 UTC · Claude (Opus 5.5) · one dated folder per night (nightly/YYYY-MM-DD/) · prev: Lior with Claude (Fable 5.2) · also backs up the code: when BACKUP_CODE_DIR
names a full git checkout, every branch and tag with its history is packed into one `code.bundle`, verified
and uploaded beside the database archives. A code failure never stops the database backup. Also backs up the LightRAG knowledge graph
(KG_EXPORT_URL + KG_EXPORT_KEY: whole workspace as kg.tar.gz, read back before upload; optional copy to Neon
storage with NEON_KG_*). Each night's files go in
one folder named by its UTC date: meatcode/nightly/YYYY-MM-DD/. A failure
also writes a one-line cause to the run summary (program output is kept to the step log).

This program is intentionally dependency-free. It delegates database backup/validation to
Postgres' pg_dump/pg_restore and storage to the AWS CLI. Credentials are accepted only via
environment variables and are never placed in command arguments or output.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping
from urllib.parse import parse_qs, unquote, urlsplit


sys.path.insert(0, str(Path(__file__).resolve().parent))      # sibling module kg_neon_sync

DATABASE_URL_VARIABLES = (
    ("science", "SCIENCE_DATABASE_URL_UNPOOLED"),
    ("research", "RESEARCH_DATABASE_URL_UNPOOLED"),
)
# Backed up only when its secret is set. knowledge_graph = LightRAG's own Postgres storage (Neon branch kg-lightrag,
# database lightrag): once LightRAG serves from Postgres, this dump IS the knowledge-graph backup.
OPTIONAL_DATABASE_URL_VARIABLES = (
    ("knowledge_graph", "KG_LIGHTRAG_DATABASE_URL_UNPOOLED"),
)
ALL_DATABASE_URL_VARIABLES = DATABASE_URL_VARIABLES + OPTIONAL_DATABASE_URL_VARIABLES


class BackupError(RuntimeError):
    """An expected backup precondition or verification failed."""


class GraphInDatabase(BackupError):
    """The export refused because LightRAG's files are no longer the live graph (it serves from Postgres)."""


class CommandError(BackupError):
    """A program (pg_dump, aws, git) failed. Its own output may name hosts or users, so only the
    program name is shown in the run summary; the full text stays in the step log."""

    def __init__(self, message: str, summary: str):
        super().__init__(message)
        self.summary = summary


def public_summary(exc: BackupError) -> str:
    """One line that is safe to show on the run's summary page (readable without opening the log)."""
    text = exc.summary if isinstance(exc, CommandError) else str(exc)
    return " ".join(text.split())[:300]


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
        raise BackupError("the value must start with postgresql:// (paste only the address, without 'psql' or quotes)")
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
    wanted = DATABASE_URL_VARIABLES + tuple(
        pair for pair in OPTIONAL_DATABASE_URL_VARIABLES if str(env.get(pair[1], "")).strip())
    for label, variable in wanted:
        try:
            connection, identity = postgres_connection(_required(env, variable))
        except BackupError as exc:
            # Name the secret at fault (never its value) so the fix is obvious from the run summary.
            if variable in str(exc):
                raise
            raise BackupError(f"{variable}: {exc}") from None
        targets.append(DatabaseTarget(label, variable, connection, identity))
    if len({target.identity for target in targets}) != len(targets):
        raise BackupError("Two of the backup URLs point to the same database")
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
        name = Path(args[0]).name
        raise CommandError(f"{name} failed: {diagnostic}", f"{name} failed; open this step's log for its message") from exc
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
    for _, variable in ALL_DATABASE_URL_VARIABLES:
        process_env.pop(variable, None)
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
                "KG_EXPORT_KEY", "NEON_KG_ACCESS_KEY_ID", "NEON_KG_SECRET_ACCESS_KEY", "KG_NEON_DATABASE_URL"):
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
    for _, variable in ALL_DATABASE_URL_VARIABLES:
        process_env.pop(variable, None)
    for key in ("PGPASSWORD", "PGPASSFILE", "KG_EXPORT_KEY", "NEON_KG_ACCESS_KEY_ID", "NEON_KG_SECRET_ACCESS_KEY", "KG_NEON_DATABASE_URL"):
        process_env.pop(key, None)
    return process_env


def _plain_process_env() -> dict[str, str]:
    """Environment for git: it needs neither database nor AWS credentials."""
    process_env = dict(os.environ)
    for _, variable in ALL_DATABASE_URL_VARIABLES:
        process_env.pop(variable, None)
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "PGPASSWORD", "PGPASSFILE",
                "KG_EXPORT_KEY", "NEON_KG_ACCESS_KEY_ID", "NEON_KG_SECRET_ACCESS_KEY", "KG_NEON_DATABASE_URL"):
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


def inspect_graph_archive(path: Path) -> dict[str, object]:
    """Read the whole knowledge-graph archive back: every JSON file must parse and the graph file must hold
    nodes. A download that was cut off, or taken while LightRAG was rewriting a file, fails here."""
    files, nodes, edges, documents, graph_seen = 0, 0, 0, None, False
    try:
        with gzip.open(path, "rb") as whole:      # to the very end: a missing tail fails the gzip check
            while whole.read(1 << 20):
                pass
        with tarfile.open(path, mode="r:gz") as archive:
            for member in archive:
                if not member.isfile():
                    continue
                files += 1
                handle = archive.extractfile(member)
                name = member.name.rsplit("/", 1)[-1]
                if name.endswith(".json"):
                    data = json.load(handle)
                    if name == "kv_store_doc_status.json" and isinstance(data, dict):
                        documents = (documents or 0) + len(data)
                elif name.endswith(".graphml"):
                    graph_seen = True
                    for _, element in ET.iterparse(handle):
                        tag = element.tag.rsplit("}", 1)[-1]
                        if tag == "node":
                            nodes += 1
                        elif tag == "edge":
                            edges += 1
                        element.clear()
                else:
                    while handle.read(1 << 20):
                        pass
    except (OSError, EOFError, ValueError, tarfile.TarError, ET.ParseError) as exc:
        raise BackupError(f"The knowledge-graph archive is incomplete or unreadable ({type(exc).__name__})") from None
    if not graph_seen or nodes == 0:
        raise BackupError("The knowledge-graph archive holds no graph nodes")
    return {"files": files, "nodes": nodes, "edges": edges, "documents": documents}


def download_graph_archive(url: str, key: str, output: Path) -> dict[str, object]:
    """Download the LightRAG workspace through the intake service and check it. One retry: an archive
    taken at the moment LightRAG rewrites a file can be inconsistent."""
    if not url.startswith("https://"):
        raise BackupError("KG_EXPORT_URL must be an https address")
    last = None
    for attempt in (1, 2):
        try:
            request = urllib.request.Request(url, headers={"X-Intake-Key": key, "Accept": "application/gzip"})
            with urllib.request.urlopen(request, timeout=300) as response, output.open("wb") as target:
                while True:
                    block = response.read(1 << 20)
                    if not block:
                        break
                    target.write(block)
            result = inspect_graph_archive(output)
            result.update(bytes=output.stat().st_size, sha256=_sha256(output), archive_verified=True)
            return result
        except urllib.error.HTTPError as exc:
            if exc.code == 409:      # LightRAG serves from Postgres: its files are frozen and must not be stored as current
                raise GraphInDatabase("The knowledge graph is served from Postgres; the file export is retired") from None
            last = BackupError(f"The knowledge-graph export answered HTTP {exc.code}")
        except OSError as exc:
            last = BackupError(f"The knowledge-graph export is unreachable ({type(exc).__name__})")
        except BackupError as exc:
            last = exc
        if attempt == 1:
            time.sleep(int(os.environ.get("KG_EXPORT_RETRY_SECONDS", "60")))
    raise last


def copy_graph_to_neon(path: Path, env: Mapping[str, str], sha256: str) -> str | None:
    """Second home for the graph archive: the Neon project's object storage (S3-compatible). Optional;
    runs only when all four NEON_KG_* settings exist. Seven rolling copies, one per weekday."""
    names = ("NEON_KG_S3_ENDPOINT", "NEON_KG_BUCKET", "NEON_KG_ACCESS_KEY_ID", "NEON_KG_SECRET_ACCESS_KEY")
    values = [str(env.get(name, "")).strip() for name in names]
    if not any(values):
        return None
    if not all(values):
        raise BackupError("Neon copy of the graph needs all of: " + ", ".join(names))
    endpoint, bucket, access, secret = values
    if not endpoint.startswith("https://"):
        raise BackupError("NEON_KG_S3_ENDPOINT must be an https address")
    key = f"nightly/weekday-{datetime.now(timezone.utc).isoweekday()}/rag_storage.tar.gz"
    neon_env = _plain_process_env()
    neon_env.update(AWS_ACCESS_KEY_ID=access, AWS_SECRET_ACCESS_KEY=secret,
                    AWS_DEFAULT_REGION=str(env.get("NEON_KG_REGION", "eu-central-1")), AWS_EC2_METADATA_DISABLED="true")
    neon_env.pop("AWS_SESSION_TOKEN", None)
    base = ["aws", "--endpoint-url", endpoint]
    _run(base + ["configure", "set", "default.s3.addressing_style", "path"], env=neon_env)
    _run(base + ["s3", "cp", str(path), f"s3://{bucket}/{key}", "--only-show-errors", "--metadata", f"sha256={sha256}"], env=neon_env)
    head = json.loads(_run(base + ["s3api", "head-object", "--bucket", bucket, "--key", key, "--output", "json"], env=neon_env).stdout)
    if int(head.get("ContentLength", -1)) != path.stat().st_size:
        raise BackupError("Neon size verification failed for the graph archive")
    return f"{bucket}/{key}"


def run_summary(manifest: Mapping[str, object]) -> str:
    """What this run stored, as one line of counts. No addresses, keys or paper text."""
    parts = []
    for entry in manifest.get("databases") or []:
        parts.append(f"{entry.get('database')} database {int(entry.get('bytes', 0)) // 1024} KB")
    code = manifest.get("code")
    if isinstance(code, dict) and code.get("branches"):
        parts.append(f"code {len(code['branches'])} branches")
    graph = manifest.get("knowledge_graph")
    if not isinstance(graph, dict):
        parts.append("knowledge graph NOT included (KG_EXPORT_URL is not set)")
    elif graph.get("in_database_backup"):
        parts.append("knowledge graph: in the knowledge_graph database archive (LightRAG serves from Postgres)")
    elif graph.get("error"):
        parts.append("knowledge graph FAILED")
    else:
        parts.append(f"knowledge graph {graph.get('nodes')} nodes, {graph.get('edges')} edges, {graph.get('documents')} documents")
        parts.append("Neon file copy: " + ("stored" if graph.get("neon_copy") else "failed" if graph.get("neon_copy_error") else "not set up"))
        tables = graph.get("neon_tables")
        if isinstance(tables, dict):
            counts, docs = tables.get("counts") or {}, tables.get("documents") or {}
            totals = (tables.get("skipped") or {}).get("graph_totals") or {}
            parts.append(f"Neon tables {tables.get('status')}: {counts.get('entities')} of {totals.get('entities')} entities, "
                         f"{counts.get('relations')} of {totals.get('relations')} relations, {counts.get('documents')} papers "
                         f"({docs.get('matched_to_a_source')} matched to a source)")
        else:
            parts.append("Neon tables: " + ("failed" if graph.get("neon_tables_error") else "not set up"))
    return "; ".join(parts)[:900]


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
    # One folder per night, named by its date (e.g. nightly/2026-12-01/), so a month shows ~30 dated folders.
    # A second run on the same date writes into the same folder; the bucket keeps the replaced files as
    # older versions (31-day lifecycle), so nothing is lost.
    base_key = f"{prefix}/nightly/{now:%Y-%m-%d}"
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
    manifest["knowledge_graph"] = None
    code_dir = str(source_env.get("BACKUP_CODE_DIR", "")).strip()
    code_error = None
    graph_url = str(source_env.get("KG_EXPORT_URL", "")).strip()
    graph_error = None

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

        if graph_url:
            # The LightRAG knowledge graph (graph, text chunks, vectors): downloaded whole, read back, stored
            # beside the databases, and copied to Neon storage when that is configured. Never fatal to the rest.
            try:
                archive = temp_dir / "kg.tar.gz"
                result = download_graph_archive(graph_url, _required(source_env, "KG_EXPORT_KEY"), archive)
                key = f"{base_key}/kg.tar.gz"
                upload_verified(
                    archive, bucket=bucket, key=key, sha256=str(result["sha256"]),
                    content_type="application/gzip",
                )
                result["s3_key"] = key
                manifest["knowledge_graph"] = result
                print(f"Uploaded and verified knowledge graph: {result['bytes']} bytes, "
                      f"{result['nodes']} nodes, {result['edges']} edges, {result['documents']} documents")
                try:
                    result["neon_copy"] = copy_graph_to_neon(archive, source_env, str(result["sha256"]))
                    if result["neon_copy"]:
                        print(f"Copied the knowledge graph to Neon storage: {result['neon_copy']}")
                except BackupError as exc:
                    graph_error = f"stored in S3, but the Neon copy failed: {public_summary(exc)}"
                    result["neon_copy_error"] = graph_error
                # The same archive, loaded into the Neon tables of the kg-lightrag branch (optional: KG_NEON_DATABASE_URL).
                try:
                    import kg_neon_sync
                    result["neon_tables"] = kg_neon_sync.sync(archive, source_env, temp_dir)
                    if result["neon_tables"]:
                        print(f"Neon tables (kg-lightrag): {result['neon_tables']['status']} {result['neon_tables'].get('counts')}")
                except Exception as exc:  # noqa: BLE001 - never fatal to the backup; message is class-safe
                    text = str(exc) if type(exc).__name__ == "SyncProblem" else f"unexpected {type(exc).__name__}"
                    result["neon_tables_error"] = text
                    graph_error = "; ".join(filter(None, [graph_error, f"stored in S3, but the Neon table load failed: {text}"]))
            except GraphInDatabase as exc:
                if any(target.label == "knowledge_graph" for target in targets):
                    manifest["knowledge_graph"] = {"in_database_backup": True}
                    print("Knowledge graph: served from Postgres; stored tonight as the knowledge_graph database archive")
                else:
                    graph_error = str(exc) + ", and KG_LIGHTRAG_DATABASE_URL_UNPOOLED is not set: the graph was NOT backed up"
                    manifest["knowledge_graph"] = {"error": graph_error}
            except BackupError as exc:
                graph_error = str(exc)
                manifest["knowledge_graph"] = {"error": public_summary(exc)}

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

    if source_env.get("GITHUB_ACTIONS") == "true":
        # One line on the run page (counts only), so the result can be read without opening the bucket.
        print("::notice title=Backup result::" + run_summary(manifest))
    problems = [text for text in (code_error and f"code backup failed: {code_error}",
                                  graph_error and f"knowledge-graph backup: {graph_error}") if text]
    if problems:
        raise BackupError("Databases are backed up, but the " + "; ".join(problems))
    print(f"Nightly backup complete: s3://{bucket}/{base_key}/manifest.json")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BackupError as exc:
        print(f"BACKUP FAILED: {exc}", file=os.sys.stderr)
        if os.environ.get("GITHUB_ACTIONS") == "true":
            # Shown on the run's summary page as an annotation, so the cause is visible without the log.
            print(f"::error title=Backup failed::{public_summary(exc)}")
        raise SystemExit(1)
