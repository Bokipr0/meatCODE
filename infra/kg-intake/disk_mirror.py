# Last updated: 2026-12-08 22:18 UTC · Claude (Opus 5.5) · first version (Lior: "make sure no data is being kept in the Render service storage")
"""Every file a Render service keeps on its disk is also in Neon; an empty disk is rebuilt from Neon.

Used by the KG intake (GROBID output, claim files, paper ledger, upload records, audit log, pause state, overlap
inventory) and the KG audit service (audit.sqlite). Rows live in knowledge_graph.service_file on the kg-lightrag
branch (infra/kg-intake/neon_service_files.sql), one per (service, path relative to the disk).

* restore(): runs when the disk has no marker file (.neon-mirror): a new, empty or replaced disk. Writes back every
  file Neon holds for this service that is not on the disk, never overwriting a file that is, then the service's
  own extra step (the intake puts its unfinished PDFs back), then the marker. Until the marker exists the service
  must not start work that reads these files (the intake worker waits; the audit service waits to start).
* sync(): every minute. Uploads files that are new or changed (size or time changed, then compared by sha256),
  and marks rows whose file was removed from the disk as deleted (the content is kept). SQLite databases are
  copied through SQLite's backup, never read raw, so a copy is always consistent. Runs only once the disk is
  marked, so a half-rebuilt disk is never mistaken for deletions.
* Excluded: folders the service names (the intake inbox: its PDFs are already in knowledge_graph.pdf_source; the
  audit's graph snapshot: a cache), unfinished temporary files, SQLite side files, links, and files over 64 MB
  (listed in status() so they are not missed silently).

Neon problems never stop the service: they are retried, and reported in status(). Never logs the address.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable

TABLE = "knowledge_graph.service_file"
MARKER = ".neon-mirror"
SKIP_SUFFIXES = (".tmp", "-wal", "-shm", "-journal", ".part")
MAX_FILE = 64 << 20


class Mirror:
    def __init__(self, service: str, root: Path, connect: Callable, *, exclude: Iterable[str] = (),
                 sqlite: Iterable[str] = (), extra_restore: Callable | None = None, max_file: int = MAX_FILE):
        self.service, self.root, self.connect = service, Path(root), connect
        self.exclude = {str(name).strip("/") for name in exclude}
        self.sqlite = set(sqlite)
        self.extra_restore = extra_restore
        self.max_file = max_file
        self.ready_event = threading.Event()
        self._seen: dict[str, tuple] = {}            # path -> (change key, sha256) as last confirmed in Neon
        self._wake = threading.Event()
        self.state: dict = {"ready": False, "restored": None, "files": None, "uploaded": 0, "deleted": 0,
                            "too_large": [], "last_sync": None, "last_error": None}
        if self.is_ready():
            self.ready_event.set(); self.state["ready"] = True

    # ------------------------------------------------------------ the disk
    def is_ready(self) -> bool:
        return (self.root / MARKER).is_file()

    def _inside(self, rel: str) -> Path | None:
        target = (self.root / rel).resolve()
        root = self.root.resolve()
        return target if target != root and root in target.parents else None

    def local_files(self) -> dict[str, Path]:
        files: dict[str, Path] = {}
        if not self.root.is_dir():
            return files
        for path in sorted(self.root.rglob("*")):
            rel = path.relative_to(self.root).as_posix()
            if rel.split("/", 1)[0] in self.exclude or rel == MARKER:
                continue
            if path.is_symlink() or not path.is_file() or path.name.endswith(SKIP_SUFFIXES):
                continue
            files[rel] = path
        return files

    def _change_key(self, rel: str, path: Path) -> tuple:
        parts = [path] + ([Path(str(path) + "-wal")] if rel in self.sqlite else [])
        key = []
        for part in parts:
            try:
                st = part.stat()
                key.append((st.st_size, st.st_mtime_ns))
            except OSError:
                key.append(None)
        return tuple(key)

    def _read(self, rel: str, path: Path) -> bytes:
        if rel not in self.sqlite:
            return path.read_bytes()
        handle, name = tempfile.mkstemp(suffix=".sqlite")
        os.close(handle)
        copy = Path(name)
        try:
            source = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
            target = sqlite3.connect(copy)
            try:
                source.backup(target)
            finally:
                source.close(); target.close()
            return copy.read_bytes()
        finally:
            copy.unlink(missing_ok=True)

    # ------------------------------------------------------------ Neon -> disk
    def restore(self) -> dict:
        """Fill the disk from Neon (never overwriting), run the service's extra step, then mark the disk."""
        written = kept = skipped = 0
        self.root.mkdir(parents=True, exist_ok=True)
        con = self.connect()
        try:
            with con.cursor() as cur:
                cur.execute(f"SELECT path, sha256 FROM {TABLE} WHERE service = %s AND deleted_at IS NULL ORDER BY path",
                            (self.service,))
                wanted = cur.fetchall()
            for rel, sha in wanted:
                target = self._inside(rel)
                if target is None:
                    skipped += 1
                    continue
                if target.exists():
                    kept += 1
                    continue
                with con.cursor() as cur:
                    cur.execute(f"SELECT content, modified_at FROM {TABLE} WHERE service = %s AND path = %s",
                                (self.service, rel))
                    content, modified = cur.fetchone()
                body = bytes(content)
                if hashlib.sha256(body).hexdigest() != sha:
                    raise ValueError(f"stored copy of {rel} does not match its sha256")
                target.parent.mkdir(parents=True, exist_ok=True)
                part = target.with_name(target.name + ".part")
                part.write_bytes(body)
                os.replace(part, target)
                if modified is not None:
                    stamp = modified.timestamp()
                    os.utime(target, (stamp, stamp))
                written += 1
            extra = self.extra_restore(con) if self.extra_restore else None
        finally:
            con.close()
        (self.root / MARKER).write_text(datetime.now(timezone.utc).isoformat() + "\n")
        result = {"written": written, "already_on_disk": kept, "refused_paths": skipped, "extra": extra,
                  "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        self.state.update(ready=True, restored=result)
        self.ready_event.set()
        print(f"disk-mirror {self.service}: disk rebuilt from Neon: {written} file(s) written, {kept} already present"
              + (f"; {extra}" if extra else ""), flush=True)
        return result

    # ------------------------------------------------------------ disk -> Neon
    def sync(self) -> dict:
        if not self.is_ready():
            raise RuntimeError("the disk is not marked as complete; restore() first")
        local = self.local_files()
        uploaded = deleted = 0
        too_large = []
        con = self.connect()
        try:
            with con.cursor() as cur:
                cur.execute(f"SELECT path, sha256 FROM {TABLE} WHERE service = %s AND deleted_at IS NULL", (self.service,))
                remote = dict(cur.fetchall())
            for rel, path in local.items():
                key = self._change_key(rel, path)
                seen = self._seen.get(rel)
                if seen and seen[0] == key and remote.get(rel) == seen[1]:
                    continue
                try:
                    if path.stat().st_size > self.max_file:
                        too_large.append(rel)
                        continue
                    body = self._read(rel, path)
                    modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
                except (OSError, sqlite3.Error):
                    continue                      # replaced or removed meanwhile: the next pass sees its new state
                sha = hashlib.sha256(body).hexdigest()
                if remote.get(rel) != sha:
                    import psycopg2
                    with con.cursor() as cur:
                        cur.execute(
                            f"INSERT INTO {TABLE} (service, path, content, size_bytes, sha256, modified_at) "
                            "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (service, path) DO UPDATE SET "
                            "content = EXCLUDED.content, size_bytes = EXCLUDED.size_bytes, sha256 = EXCLUDED.sha256, "
                            "modified_at = EXCLUDED.modified_at, synced_at = now(), deleted_at = NULL",
                            (self.service, rel, psycopg2.Binary(body), len(body), sha, modified))
                    con.commit()
                    uploaded += 1
                self._seen[rel] = (key, sha)
            gone = [rel for rel in remote if rel not in local and rel.split("/", 1)[0] not in self.exclude]
            for rel in gone:
                with con.cursor() as cur:
                    cur.execute(f"UPDATE {TABLE} SET deleted_at = now() WHERE service = %s AND path = %s AND deleted_at IS NULL",
                                (self.service, rel))
                self._seen.pop(rel, None)
                deleted += 1
            con.commit()
        finally:
            con.close()
        self.state.update(files=len(local), uploaded=self.state["uploaded"] + uploaded,
                          deleted=self.state["deleted"] + deleted, too_large=too_large,
                          last_sync=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), last_error=None)
        if uploaded or deleted:
            print(f"disk-mirror {self.service}: {uploaded} file(s) stored in Neon, {deleted} marked deleted", flush=True)
        return {"uploaded": uploaded, "deleted": deleted, "files": len(local), "too_large": too_large}

    # ------------------------------------------------------------ background
    def step(self) -> None:
        """One pass: rebuild if the disk is not marked yet, then sync. Errors are recorded, never raised."""
        try:
            if not self.is_ready():
                self.restore()
            self.sync()
        except Exception as error:  # noqa: BLE001 - Neon being away must never stop the service
            self.state["last_error"] = f"{type(error).__name__}"
            print(f"disk-mirror {self.service}: {type(error).__name__}; will retry", flush=True)

    def run_forever(self, interval: float = 60) -> None:
        while True:
            self.step()
            self._wake.wait(interval if self.state["last_error"] is None else min(interval, 30))
            self._wake.clear()

    def wake(self) -> None:
        self._wake.set()

    def status(self) -> dict:
        return dict(self.state)
