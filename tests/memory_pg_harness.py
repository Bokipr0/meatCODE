# Last updated: 2026-12-12 15:16 UTC · Claude (Sonnet 5.5) · NEW — scratch-database fixture for the memory service tests (synthetic users, service role with EXACTLY the grants documented in the 0047 header)
"""Fixture shared by tests/test_memory_service_pg.py. Not a test module (no tests are collected from it).

Needs a SCRATCH Postgres database with pgvector available (a Neon branch, or a throw-away local cluster); never production, never a
database holding real accounts:

    MEMORY_SVC_TEST_DATABASE_URL='postgresql://<admin>:<pw>@<host>/<db_with_test_in_its_name>?sslmode=require'
    (MEMORY_RLS_TEST_DATABASE_URL is accepted as a fallback, so one scratch URL serves both test files)

The URL must be an ADMIN of that database. Guards (the fixture refuses, and writes nothing, when one fails):
  * the database name must contain "test";
  * public.app_users must hold no rows before the run (so a real accounts database is never touched);
  * every row written belongs to synthetic users with an @example.invalid address, deleted again at the end (cascades).

The service role is created with the GRANT statements PARSED OUT OF THE 0045 MIGRATION HEADER, not retyped here, so the tests run
with exactly the privileges the ops step documents (no DELETE on memory_imports, a column-level SELECT on app_users(id) only).
"""
import hashlib
import math
import os
import re
import secrets
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

try:
    import psycopg2
    from psycopg2 import sql
except ImportError:  # pragma: no cover
    psycopg2 = None

URL = (os.environ.get("MEMORY_SVC_TEST_DATABASE_URL") or os.environ.get("MEMORY_RLS_TEST_DATABASE_URL") or "").strip()
REPO = Path(__file__).resolve().parents[1]
MIGRATIONS = REPO / "db" / "migrations"
MIGRATION = "0047_memory_service.sql"
SERVICE_ROLE = "memory_svc_test_app"
NOGRANT_ROLE = "memory_svc_test_nogrant"          # same grants, minus the app_users(id) column grant
USER_PREFIX = "svc-test-"
requires_db = unittest.skipUnless(URL and psycopg2, "set MEMORY_SVC_TEST_DATABASE_URL to a scratch database to run the DB-backed memory service tests")


def _dsn_for(url, role, password):
    p = urlsplit(url)
    port = f":{p.port}" if p.port else ""
    return urlunsplit((p.scheme, f"{quote(role, safe='')}:{quote(password, safe='')}@{p.hostname}{port}", p.path, p.query, p.fragment))


def header_grants():
    """The GRANT statements of the 0047 header, with <service_role> left in. Parsed, so the test cannot drift from the documentation."""
    text = (MIGRATIONS / MIGRATION).read_text(encoding="utf-8").split("\nBEGIN;", 1)[0]
    body = "\n".join(re.sub(r"^--", "", line) for line in text.splitlines())
    grants = [re.sub(r"\s+", " ", g).strip() for g in re.findall(r"(?m)^\s*(GRANT [^;]*;)", body)]      # only statements that START a comment line
    if len(grants) < 4 or not all("<service_role>" in g for g in grants):
        raise RuntimeError("could not parse the GRANT lines of the 0047 header: %r" % grants)
    return grants


class FakeClock:
    """Controllable clock for the service (consent time, expiry, decay, purge)."""

    def __init__(self, start=None):
        self.now = start or datetime.now(timezone.utc).replace(microsecond=0)

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)
        return self.now


class HashEmbedder:
    """Deterministic 1024-d bag-of-words embedder: texts that share words are close, unrelated texts are not. Records every call."""

    def __init__(self):
        self.calls = []          # list of lists of texts
        self.fail = False

    @staticmethod
    def vector(text):
        v = [0.0] * 1024
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            h = int(hashlib.sha256(word.encode()).hexdigest(), 16)
            v[h % 1024] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed(self, texts):
        self.calls.append(list(texts))
        if self.fail:
            from memory.errors import EmbeddingError
            raise EmbeddingError("scripted embedding failure")
        return [self.vector(t) for t in texts]

    @property
    def texts(self):
        return [t for call in self.calls for t in call]


class ScriptedDistiller:
    """Returns preset candidates and records exactly what text it was given (what a paid model would have seen)."""

    def __init__(self, candidates=None, error=None):
        self.candidates, self.error = candidates or [], error
        self.seen = []

    def distil(self, text, categories):
        self.seen.append((text, list(categories)))
        if self.error:
            raise self.error
        return [dict(c) for c in self.candidates]


class PgScratch:
    """Admin connection + service role + synthetic users. Use via setUpClass / tearDownClass."""

    def __init__(self):
        self.admin = psycopg2.connect(URL, connect_timeout=30)
        self.admin.autocommit = True
        self.guards_ok = False
        self.done = False
        self.service_url = self.nogrant_url = None

    def setup(self):
        try:
            cur = self.admin.cursor()
            cur.execute("SELECT current_database()")
            self.dbname = cur.fetchone()[0]
            if "test" not in self.dbname:
                raise RuntimeError(f"refusing to run: database name {self.dbname!r} does not contain 'test'")
            cur.execute("SELECT to_regclass('public.app_users')")
            if cur.fetchone()[0] is None:
                cur.execute((MIGRATIONS / "0031_user_accounts_claude_link.sql").read_text(encoding="utf-8"))
            cur.execute("SELECT count(*) FROM public.app_users")
            if cur.fetchone()[0] != 0:
                raise RuntimeError("refusing to run: public.app_users already has rows (scratch database with no real accounts required)")
            self.guards_ok = True
            cur.execute((MIGRATIONS / MIGRATION).read_text(encoding="utf-8"))
            self._create_roles(cur)
        except BaseException:
            self.teardown()
            raise

    def _create_roles(self, cur):
        self._drop_roles(cur)
        grants = header_grants()
        pw = {}
        for role in (SERVICE_ROLE, NOGRANT_ROLE):
            pw[role] = secrets.token_urlsafe(24)
            cur.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD {}")
                        .format(sql.Identifier(role), sql.Literal(pw[role])))
            for g in grants:
                if role == NOGRANT_ROLE and "app_users" in g:
                    continue
                cur.execute(g.replace("<service_role>", sql.Identifier(role).as_string(cur)))
        self.service_url = _dsn_for(URL, SERVICE_ROLE, pw[SERVICE_ROLE])
        self.nogrant_url = _dsn_for(URL, NOGRANT_ROLE, pw[NOGRANT_ROLE])

    def _drop_roles(self, cur):
        for role in (SERVICE_ROLE, NOGRANT_ROLE):
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,))
            if not cur.fetchone():
                continue
            ident = sql.Identifier(role)
            cur.execute("SELECT to_regnamespace('memory_module') IS NOT NULL")
            if cur.fetchone()[0]:
                for stmt in ("REVOKE ALL ON ALL TABLES IN SCHEMA memory_module FROM {}", "REVOKE ALL ON ALL SEQUENCES IN SCHEMA memory_module FROM {}",
                             "REVOKE ALL ON SCHEMA memory_module FROM {}"):
                    cur.execute(sql.SQL(stmt).format(ident))
            cur.execute(sql.SQL("REVOKE ALL ON public.app_users FROM {}").format(ident))      # column grants live on the table's ACL
            cur.execute(sql.SQL("DROP ROLE {}").format(ident))

    def new_user(self, label):
        cur = self.admin.cursor()
        cur.execute("INSERT INTO public.app_users (email, password_hash, display_name) VALUES (%s, 'not-a-real-hash', %s) RETURNING id",
                    (f"{USER_PREFIX}{label}-{secrets.token_hex(3)}@example.invalid", f"Synthetic {label}"))
        return cur.fetchone()[0]

    def rows(self, statement, params=()):
        """Admin (RLS-bypassing) read, for assertions about what is REALLY in the tables."""
        cur = self.admin.cursor()
        cur.execute(statement, params)
        return cur.fetchall()

    def scalar(self, statement, params=()):
        return self.rows(statement, params)[0][0]

    def execute(self, statement, params=()):
        self.admin.cursor().execute(statement, params)

    def teardown(self):
        if self.done:
            return
        self.done = True
        try:
            if self.guards_ok:
                cur = self.admin.cursor()
                cur.execute("DELETE FROM public.app_users WHERE email LIKE %s", (USER_PREFIX + "%@example.invalid",))    # cascades to every memory row
                self._drop_roles(cur)
        finally:
            self.admin.close()
