# Last updated: 2026-12-10 16:30 UTC · Claude (Sonnet 5.5) · NEW — row-level-security isolation test for migration 0047 (per-user memory service), synthetic users only
"""
Proves that, with the 0047 schema, one user cannot read, change, delete or create another user's memory rows,
when the connection uses a role WITHOUT BYPASSRLS (the way the memory service must connect).

Needs a SCRATCH Postgres database, normally a Neon branch (never production, never a database holding real accounts):

    MEMORY_RLS_TEST_DATABASE_URL='postgresql://<admin>:<pw>@<host>/<db_with_test_in_its_name>?sslmode=require' \
        python3 -m unittest discover -s tests -p test_memory_rls_isolation.py -v

The URL must be an ADMIN of that database (it creates the 0031 + 0047 schema if missing, creates one throw-away
LOGIN role and three synthetic users). Skipped when the variable is unset, so the normal suite stays green.

Safety guards (the test refuses to run, and writes nothing, when any of them fails):
  * the database name must contain "test";
  * public.app_users must hold NO rows before the test starts (so it can never run against a real accounts database);
  * every row it writes belongs to synthetic users with an @example.invalid address, removed again at the end.
It never reads or prints any other data and uses no real user data.
"""
import os
import re
import secrets
import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

try:
    import psycopg2
    from psycopg2 import sql
except ImportError:  # pragma: no cover
    psycopg2 = None

URL = os.environ.get("MEMORY_RLS_TEST_DATABASE_URL", "").strip()
REPO = Path(__file__).resolve().parents[1]
MIGRATIONS = REPO / "db" / "migrations"
APP_ROLE = "memory_rls_test_app"
TABLES = ["memory_imports", "memory_import_raw", "memory_facts", "memory_profile", "memory_access_log"]
RLS_VIOLATION, FK_VIOLATION, CHECK_VIOLATION, BAD_TEXT = "42501", "23503", "23514", "22P02"
EMBEDDING = "array_fill(0.1::real, ARRAY[1024])::vector"   # a synthetic 1024-d vector


def _dsn_for(url, role, password):
    p = urlsplit(url)
    port = f":{p.port}" if p.port else ""
    return urlunsplit((p.scheme, f"{quote(role, safe='')}:{quote(password, safe='')}@{p.hostname}{port}", p.path, p.query, p.fragment))


@unittest.skipUnless(URL and psycopg2, "set MEMORY_RLS_TEST_DATABASE_URL to a scratch database to run the RLS isolation test")
class MemoryRlsIsolation(unittest.TestCase):
    # ------------------------------------------------------------------ fixture
    @classmethod
    def setUpClass(cls):
        cls.admin = psycopg2.connect(URL, connect_timeout=30)
        cls.admin.autocommit = True
        cls.app = None
        cls._cleanup_done = False
        cls._guards_ok = False   # teardown touches nothing until the safety guards have passed
        try:
            cls._guard_and_build()
        except BaseException:
            cls._teardown()
            raise

    @classmethod
    def _guard_and_build(cls):
        cur = cls.admin.cursor()
        cur.execute("SELECT current_database()")
        cls.dbname = cur.fetchone()[0]
        if "test" not in cls.dbname:
            raise RuntimeError(f"refusing to run: database name {cls.dbname!r} does not contain 'test'")
        cur.execute("SELECT to_regclass('public.app_users')")
        if cur.fetchone()[0] is None:
            cls._apply("0031_user_accounts_claude_link.sql")
        cur.execute("SELECT count(*) FROM public.app_users")
        if cur.fetchone()[0] != 0:
            raise RuntimeError("refusing to run: public.app_users already has rows (this must be a scratch database with no real accounts)")
        cls._guards_ok = True
        cls._apply("0047_memory_service.sql")

        # The service-like role: LOGIN, explicitly no BYPASSRLS / superuser. Created fresh for each run.
        cls._drop_role(cur)
        cls.app_password = secrets.token_urlsafe(24)
        cur.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD {}")
                    .format(sql.Identifier(APP_ROLE), sql.Literal(cls.app_password)))
        # Deliberately a little MORE than the migration header recommends (DELETE on memory_imports is granted here) so
        # that the tests prove the policies, not the missing grant, stop the service role from deleting consent records.
        role = sql.Identifier(APP_ROLE)
        cur.execute(sql.SQL("GRANT USAGE ON SCHEMA memory_module TO {}").format(role))
        cur.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA memory_module TO {}").format(role))
        cur.execute(sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA memory_module TO {}").format(role))
        cls.app = psycopg2.connect(_dsn_for(URL, APP_ROLE, cls.app_password), connect_timeout=30)

        cls.users = {}
        for label in ("a", "b"):
            cls.users[label] = cls._synthetic_user(cur, label)
        cls.A, cls.B = cls.users["a"], cls.users["b"]
        cls.ids = {cls.A: cls._seed(cls.A, "A"), cls.B: cls._seed(cls.B, "B")}

    @classmethod
    def _apply(cls, name):
        cls.admin.cursor().execute((MIGRATIONS / name).read_text(encoding="utf-8"))

    @classmethod
    def _synthetic_user(cls, cur, label):
        cur.execute("INSERT INTO public.app_users (email, password_hash, display_name) VALUES (%s, 'not-a-real-hash', %s) RETURNING id",
                    (f"rls-test-{label}-{secrets.token_hex(3)}@example.invalid", f"Synthetic {label.upper()}"))
        return cur.fetchone()[0]

    @classmethod
    def _seed(cls, uid, label):
        """Insert one user's rows THROUGH the restricted role, as that user (this also proves the role can write its own rows)."""
        out = {}
        with cls.tx(uid) as cur:
            cur.execute("""INSERT INTO memory_module.memory_imports (user_id, source, source_label, categories, policy_version, consented_at)
                           VALUES (%s, 'paste', %s, %s, 'test-v0', now()) RETURNING id""",
                        (uid, f"synthetic {label}", ["persona", "interests"]))
            out["import"] = cur.fetchone()[0]
            cur.execute("""UPDATE memory_module.memory_imports SET status = 'committed', committed_at = now(),
                           facts_proposed = 2, facts_accepted = 1 WHERE id = %s""", (out["import"],))
            cur.execute("INSERT INTO memory_module.memory_import_raw (import_id, user_id, content) VALUES (%s, %s, %s)",
                        (out["import"], uid, f"synthetic raw text of {label}"))
            cur.execute(f"""INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, accepted_at, embedding)
                            VALUES (%s, %s, 'persona', 'persona', %s, 'accepted', now(), {EMBEDDING}) RETURNING id""",
                        (uid, out["import"], f"synthetic persona fact of {label}"))
            out["fact_accepted"] = cur.fetchone()[0]
            cur.execute("""INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, expires_at)
                           VALUES (%s, %s, 'interest', 'interests', %s, 'draft', now() + interval '7 days') RETURNING id""",
                        (uid, out["import"], f"synthetic draft interest of {label}"))
            out["fact_draft"] = cur.fetchone()[0]
            cur.execute("INSERT INTO memory_module.memory_profile (user_id, summary) VALUES (%s, %s)", (uid, f"synthetic summary of {label}"))
            cur.execute("INSERT INTO memory_module.memory_access_log (user_id, agent, task, fact_ids) VALUES (%s, 'retriever', 'synthetic', %s) RETURNING id",
                        (uid, [out["fact_accepted"]]))
            out["log"] = cur.fetchone()[0]
        return out

    @classmethod
    def _drop_role(cls, cur):
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (APP_ROLE,))
        if cur.fetchone():
            role = sql.Identifier(APP_ROLE)
            cur.execute("SELECT to_regnamespace('memory_module') IS NOT NULL")
            if cur.fetchone()[0]:   # the role owns nothing; it only holds the grants made in _guard_and_build
                for stmt in ("REVOKE ALL ON ALL TABLES IN SCHEMA memory_module FROM {}",
                             "REVOKE ALL ON ALL SEQUENCES IN SCHEMA memory_module FROM {}",
                             "REVOKE ALL ON SCHEMA memory_module FROM {}"):
                    cur.execute(sql.SQL(stmt).format(role))
            cur.execute(sql.SQL("DROP ROLE {}").format(role))

    @classmethod
    def _teardown(cls):
        if cls._cleanup_done:
            return
        cls._cleanup_done = True
        try:
            if cls.app is not None:
                cls.app.close()
            if cls._guards_ok:
                cur = cls.admin.cursor()
                cur.execute("DELETE FROM public.app_users WHERE email LIKE 'rls-test-%@example.invalid'")   # cascades to every memory row
                cls._drop_role(cur)
        finally:
            cls.admin.close()

    @classmethod
    def tearDownClass(cls):
        cls._teardown()

    # ------------------------------------------------------------------ helpers
    @classmethod
    @contextmanager
    def tx(cls, uid):
        """One transaction on the restricted role, acting as `uid` (None = no user context at all)."""
        cur = cls.app.cursor()
        try:
            if uid is not None:
                cur.execute("SELECT set_config('app.user_id', %s, true)", (str(uid),))
            yield cur
            cls.app.commit()
        except BaseException:
            cls.app.rollback()
            raise

    def expect_error(self, uid, statement, params=(), codes=(), setting=None):
        cur = self.app.cursor()
        try:
            if setting is not None:
                cur.execute("SELECT set_config('app.user_id', %s, true)", (setting,))
            elif uid is not None:
                cur.execute("SELECT set_config('app.user_id', %s, true)", (str(uid),))
            with self.assertRaises(psycopg2.Error) as cm:
                cur.execute(statement, params)
            if codes:
                self.assertIn(cm.exception.pgcode, codes, f"{statement[:70]!r} raised {cm.exception.pgcode}: {cm.exception}")
            return cm.exception
        finally:
            self.app.rollback()

    def admin_rows(self, statement, params=()):
        cur = self.admin.cursor()
        cur.execute(statement, params)
        return cur.fetchall()

    def by_user(self, cur, table):
        cur.execute(f"SELECT user_id, count(*) FROM memory_module.{table} GROUP BY user_id ORDER BY user_id")
        return dict(cur.fetchall())

    EXPECTED = {"memory_imports": 1, "memory_import_raw": 1, "memory_facts": 2, "memory_profile": 1, "memory_access_log": 1}

    # ------------------------------------------------------------------ the role and the schema
    def test_00_service_role_has_no_bypass_and_admin_control_sees_everything(self):
        rows = self.admin_rows("SELECT rolbypassrls, rolsuper FROM pg_roles WHERE rolname = %s", (APP_ROLE,))
        self.assertEqual(rows, [(False, False)], "the test role must have neither BYPASSRLS nor superuser")
        # Control: the rows really exist for both users, so an empty result for the restricted role means RLS, not missing data.
        for table, n in self.EXPECTED.items():
            self.assertEqual(self.by_user(self.admin.cursor(), table), {self.A: n, self.B: n}, table)

    def test_01_rls_enabled_and_forced_with_expected_policies(self):
        rows = self.admin_rows("""SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c
                                  JOIN pg_namespace n ON n.oid = c.relnamespace
                                  WHERE n.nspname = 'memory_module' AND c.relname = ANY(%s) ORDER BY 1""", (TABLES,))
        self.assertEqual(sorted(r[0] for r in rows), sorted(TABLES))
        for name, enabled, forced in rows:
            self.assertTrue(enabled and forced, f"{name}: RLS must be enabled AND forced")
        policies = {}
        for table, cmd in self.admin_rows("SELECT tablename, cmd FROM pg_policies WHERE schemaname = 'memory_module'"):
            policies.setdefault(table, set()).add(cmd)
        for table in TABLES:
            if table == "memory_imports":
                self.assertEqual(policies[table], {"SELECT", "INSERT", "UPDATE"}, "memory_imports has no delete policy by design")
            else:
                self.assertEqual(policies[table], {"ALL"}, table)

    def test_02_migration_is_idempotent(self):
        before = self.admin_rows("SELECT tablename, policyname, cmd FROM pg_policies WHERE schemaname = 'memory_module' ORDER BY 1, 2")
        self._apply("0047_memory_service.sql")
        self._apply("0047_memory_service.sql")
        self.assertEqual(self.admin_rows("SELECT tablename, policyname, cmd FROM pg_policies WHERE schemaname = 'memory_module' ORDER BY 1, 2"), before)
        self.assertEqual(self.admin_rows("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN ('memory_imports_guard', 'memory_facts_guard')"), [(2,)])

    def test_03_no_privileges_leak_to_public_or_unrelated_roles(self):
        """Nothing in the migration grants access; only the owner, the test role and RLS-bypassing roles may hold any privilege."""
        for table in TABLES:
            rows = self.admin_rows("""SELECT a.grantee, COALESCE(r.rolname, 'PUBLIC'), COALESCE(r.rolsuper OR r.rolbypassrls, false), (a.grantee = c.relowner)
                                      FROM pg_class c, aclexplode(c.relacl) a LEFT JOIN pg_roles r ON r.oid = a.grantee
                                      WHERE c.oid = %s::regclass""", (f"memory_module.{table}",))
            for _, name, privileged, is_owner in rows:
                self.assertNotEqual(name, "PUBLIC", f"{table}: PUBLIC must hold no privilege")
                self.assertTrue(name == APP_ROLE or privileged or is_owner,
                                f"{table}: unexpected grantee {name!r} holds a privilege (default privileges?)")

    # ------------------------------------------------------------------ isolation: read
    def test_10_each_user_sees_only_own_rows_in_every_table(self):
        for me, other in ((self.A, self.B), (self.B, self.A)):
            with self.tx(me) as cur:
                for table, n in self.EXPECTED.items():
                    self.assertEqual(self.by_user(cur, table), {me: n}, f"{table} as {me}: must show only own rows")
                cur.execute("SELECT count(*) FROM memory_module.memory_facts WHERE user_id = %s", (other,))
                self.assertEqual(cur.fetchone()[0], 0, "asking for the other user's rows by id returns nothing")
                cur.execute("SELECT id FROM memory_module.memory_facts WHERE id = ANY(%s)", ([self.ids[other]["fact_accepted"], self.ids[other]["fact_draft"]],))
                self.assertEqual(cur.fetchall(), [], "the other user's fact ids are invisible even when named")

    def test_11_vector_search_never_returns_the_other_users_facts(self):
        with self.tx(self.A) as cur:
            cur.execute(f"SELECT id FROM memory_module.memory_facts WHERE status = 'accepted' ORDER BY embedding <=> {EMBEDDING} LIMIT 10")
            self.assertEqual([r[0] for r in cur.fetchall()], [self.ids[self.A]["fact_accepted"]])

    # ------------------------------------------------------------------ isolation: write
    def test_20_user_cannot_update_or_delete_the_other_users_rows(self):
        b = self.ids[self.B]
        targets = [("memory_import_raw", "import_id", b["import"]), ("memory_facts", "id", b["fact_accepted"]),
                   ("memory_access_log", "id", b["log"]), ("memory_imports", "id", b["import"])]
        before = self.admin_rows("SELECT text FROM memory_module.memory_facts WHERE id = %s", (b["fact_accepted"],))
        with self.tx(self.A) as cur:
            cur.execute("UPDATE memory_module.memory_facts SET text = 'overwritten by A' WHERE id = %s", (b["fact_accepted"],))
            self.assertEqual(cur.rowcount, 0)
            cur.execute("UPDATE memory_module.memory_profile SET summary = 'overwritten by A' WHERE user_id = %s", (self.B,))
            self.assertEqual(cur.rowcount, 0)
            cur.execute("UPDATE memory_module.memory_imports SET source_label = 'overwritten by A' WHERE id = %s", (b["import"],))
            self.assertEqual(cur.rowcount, 0)
            for table, col, val in targets:
                cur.execute(f"DELETE FROM memory_module.{table} WHERE {col} = %s", (val,))
                self.assertEqual(cur.rowcount, 0, f"A deleted B's row in {table}")
            cur.execute("DELETE FROM memory_module.memory_profile WHERE user_id = %s", (self.B,))
            self.assertEqual(cur.rowcount, 0)
        self.assertEqual(self.admin_rows("SELECT text FROM memory_module.memory_facts WHERE id = %s", (b["fact_accepted"],)), before)
        for table, n in self.EXPECTED.items():
            self.assertEqual(self.by_user(self.admin.cursor(), table), {self.A: n, self.B: n}, f"{table}: B's data must be untouched")

    def test_21_user_cannot_insert_rows_for_the_other_user(self):
        b = self.ids[self.B]
        strict = (RLS_VIOLATION,)               # tables without a trigger: the policy itself must refuse
        self.expect_error(self.A, "INSERT INTO memory_module.memory_profile (user_id) VALUES (%s)", (self.B,), strict)
        self.expect_error(self.A, "INSERT INTO memory_module.memory_access_log (user_id, agent) VALUES (%s, 'x')", (self.B,), strict)
        self.expect_error(self.A, """INSERT INTO memory_module.memory_imports (user_id, source, categories, policy_version, consented_at)
                                     VALUES (%s, 'paste', ARRAY['persona'], 'v', now())""", (self.B,), strict)
        self.expect_error(self.A, "INSERT INTO memory_module.memory_import_raw (import_id, user_id, content) VALUES (%s, %s, 'x')", (b["import"], self.B), strict)
        # facts also have a consent trigger that may fire first; either way the row must not exist afterwards
        self.expect_error(self.A, """INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, expires_at)
                                     VALUES (%s, %s, 'interest', 'interests', 'planted by A', 'draft', now() + interval '1 day')""",
                          (self.B, b["import"]), (RLS_VIOLATION, CHECK_VIOLATION))
        self.assertEqual(self.admin_rows("SELECT count(*) FROM memory_module.memory_facts WHERE text = 'planted by A'"), [(0,)])

    def test_22_user_cannot_hand_own_rows_to_the_other_user(self):
        self.expect_error(self.A, "UPDATE memory_module.memory_profile SET user_id = %s WHERE user_id = %s", (self.B, self.A), (RLS_VIOLATION,))
        self.expect_error(self.A, "UPDATE memory_module.memory_access_log SET user_id = %s WHERE user_id = %s", (self.B, self.A), (RLS_VIOLATION,))
        self.expect_error(self.A, "UPDATE memory_module.memory_facts SET user_id = %s WHERE user_id = %s", (self.B, self.A), (RLS_VIOLATION, CHECK_VIOLATION))
        self.assertEqual(self.by_user(self.admin.cursor(), "memory_facts"), {self.A: 2, self.B: 2})

    def test_23_a_row_cannot_be_attached_to_the_other_users_import(self):
        """The composite (import_id, user_id) keys: checked even with RLS out of the picture (admin bypasses it)."""
        b = self.ids[self.B]
        cur = self.admin.cursor()
        # B gets a second import with NO raw row yet, so the primary key on memory_import_raw.import_id cannot fire before the foreign key.
        cur.execute("""INSERT INTO memory_module.memory_imports (user_id, source, categories, policy_version, consented_at)
                       VALUES (%s, 'paste', ARRAY['persona'], 'test-v0', now()) RETURNING id""", (self.B,))
        b_import = cur.fetchone()[0]
        self.addCleanup(lambda: self.admin.cursor().execute("DELETE FROM memory_module.memory_imports WHERE id = %s", (b_import,)))
        with self.assertRaises(psycopg2.Error) as cm:
            cur.execute("INSERT INTO memory_module.memory_import_raw (import_id, user_id, content) VALUES (%s, %s, 'x')", (b_import, self.A))
        self.assertEqual(cm.exception.pgcode, FK_VIOLATION)
        with self.assertRaises(psycopg2.Error) as cm:
            cur.execute("""INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, expires_at)
                           VALUES (%s, %s, 'interest', 'interests', 'x', 'draft', now() + interval '1 day')""", (self.A, b["import"]))
        self.assertIn(cm.exception.pgcode, (FK_VIOLATION, CHECK_VIOLATION))
        # As the restricted role, another user's import id (one with no raw row) and a made-up id are indistinguishable to A.
        outcomes = set()
        for import_id in (b_import, "00000000-0000-4000-8000-000000000000"):
            err = self.expect_error(self.A, "INSERT INTO memory_module.memory_import_raw (import_id, user_id, content) VALUES (%s, %s, 'x')", (import_id, self.A))
            outcomes.add((err.pgcode, getattr(err.diag, "constraint_name", None)))
        self.assertEqual(len(outcomes), 1, f"existence of another user's import id leaks through errors: {outcomes}")
        # CHARACTERISATION of a limit no policy can remove (Postgres checks unique keys without row-level security): for an import that
        # ALREADY has a raw row, A gets 'duplicate key' instead of a foreign-key error, so A could confirm that one exact raw-row UUID exists.
        # Low risk because ids are random uuids and the service looks an id up under RLS before it ever writes with it; recorded, not fixed.
        err = self.expect_error(self.A, "INSERT INTO memory_module.memory_import_raw (import_id, user_id, content) VALUES (%s, %s, 'x')", (b["import"], self.A))
        self.assertEqual(err.pgcode, "23505")

    # ------------------------------------------------------------------ isolation: no / bad context
    def test_30_no_user_context_means_no_access_at_all(self):
        with self.tx(None) as cur:
            for table in TABLES:
                self.assertEqual(self.by_user(cur, table), {}, f"{table}: rows visible with no app.user_id")
        self.expect_error(None, "INSERT INTO memory_module.memory_profile (user_id) VALUES (%s)", (self.A,), (RLS_VIOLATION,))
        with self.tx(None) as cur:
            for table in TABLES:
                if table != "memory_imports":
                    cur.execute(f"DELETE FROM memory_module.{table}")
                    self.assertEqual(cur.rowcount, 0, f"{table}: deleted rows with no app.user_id")
        for table, n in self.EXPECTED.items():
            self.assertEqual(self.by_user(self.admin.cursor(), table), {self.A: n, self.B: n})

    def test_31_empty_zero_and_garbage_user_ids_fail_closed(self):
        for setting in ("", "0", "-1"):
            with self.tx(None) as cur:
                cur.execute("SELECT set_config('app.user_id', %s, true)", (setting,))
                for table in TABLES:
                    self.assertEqual(self.by_user(cur, table), {}, f"{table} with app.user_id={setting!r}")
        self.expect_error(None, "SELECT count(*) FROM memory_module.memory_facts", (), (BAD_TEXT,), setting="abc")
        self.expect_error(None, "SELECT count(*) FROM memory_module.memory_facts", (), (BAD_TEXT,), setting="1 OR 1=1")

    def test_32_user_context_does_not_leak_into_the_next_transaction(self):
        """set_config(..., is_local := true) must end with the transaction, or a pooled connection would serve the next caller as the last user."""
        with self.tx(self.A) as cur:
            self.assertEqual(self.by_user(cur, "memory_facts"), {self.A: 2})
        with self.tx(None) as cur:
            cur.execute("SELECT current_setting('app.user_id', true)")
            self.assertIn(cur.fetchone()[0], (None, ""))
            self.assertEqual(self.by_user(cur, "memory_facts"), {})

    def test_33_characterisation_cross_user_maintenance_deletes_nothing_without_user_context(self):
        """NOT a feature: documents the limit stated in the migration header. A purge written as one cross-user DELETE and run
        as the restricted role silently affects 0 rows, so maintenance jobs need a per-user loop or a separate path (decision for Lior)."""
        with self.tx(None) as cur:
            cur.execute("DELETE FROM memory_module.memory_import_raw WHERE expires_at < now() + interval '1000 years'")
            self.assertEqual(cur.rowcount, 0)
            cur.execute("DELETE FROM memory_module.memory_access_log WHERE created_at < now() + interval '1000 years'")
            self.assertEqual(cur.rowcount, 0)
        self.assertEqual(self.by_user(self.admin.cursor(), "memory_import_raw"), {self.A: 1, self.B: 1})
        with self.tx(self.A) as cur:   # the per-user loop works
            cur.execute("DELETE FROM memory_module.memory_access_log WHERE created_at < now() + interval '1000 years'")
            self.assertEqual(cur.rowcount, 1)
        # restore A's log row so the other tests keep their fixture
        with self.tx(self.A) as cur:
            cur.execute("INSERT INTO memory_module.memory_access_log (user_id, agent, task, fact_ids) VALUES (%s, 'retriever', 'synthetic', %s)",
                        (self.A, [self.ids[self.A]["fact_accepted"]]))

    # ------------------------------------------------------------------ the consent rules the schema enforces
    def _new_import(self, uid, categories=("persona", "interests")):
        with self.tx(uid) as cur:
            cur.execute("""INSERT INTO memory_module.memory_imports (user_id, source, categories, policy_version, consented_at)
                           VALUES (%s, 'paste', %s, 'test-v0', now()) RETURNING id""", (uid, list(categories)))
            import_id = cur.fetchone()[0]
        self.addCleanup(lambda: self.admin.cursor().execute("DELETE FROM memory_module.memory_imports WHERE id = %s", (import_id,)))
        return import_id

    def test_40_consent_record_cannot_be_rewritten(self):
        imp = self.ids[self.A]["import"]
        for column, value in (("policy_version", "'sneaky-v9'"), ("consented_at", "now() + interval '1 day'"),
                              ("categories", "ARRAY['persona','interests','sensitive']"), ("source", "'connected'"), ("created_at", "now() + interval '1 day'")):
            self.expect_error(self.A, f"UPDATE memory_module.memory_imports SET {column} = {value} WHERE id = %s", (imp,), (CHECK_VIOLATION,))
        with self.tx(self.A) as cur:   # what the service legitimately changes still works
            cur.execute("UPDATE memory_module.memory_imports SET source_label = 'renamed', facts_accepted = 1 WHERE id = %s", (imp,))
            self.assertEqual(cur.rowcount, 1)

    def test_41_import_status_only_moves_forward_and_deleted_is_terminal(self):
        imp = self._new_import(self.A)
        self.expect_error(self.A, "UPDATE memory_module.memory_imports SET status = 'committed' WHERE id = %s", (imp,), (CHECK_VIOLATION,))  # committed_at missing
        with self.tx(self.A) as cur:
            cur.execute("UPDATE memory_module.memory_imports SET status = 'committed', committed_at = now() WHERE id = %s", (imp,))
        self.expect_error(self.A, "UPDATE memory_module.memory_imports SET status = 'draft' WHERE id = %s", (imp,), (CHECK_VIOLATION,))
        self.expect_error(self.A, "UPDATE memory_module.memory_imports SET status = 'discarded' WHERE id = %s", (imp,), (CHECK_VIOLATION,))
        with self.tx(self.A) as cur:
            cur.execute("UPDATE memory_module.memory_imports SET status = 'deleted', deleted_at = now() WHERE id = %s", (imp,))
        for status in ("committed", "draft", "discarded"):
            self.expect_error(self.A, "UPDATE memory_module.memory_imports SET status = %s, committed_at = now() WHERE id = %s", (status, imp), (CHECK_VIOLATION,))

    def test_42_a_fact_must_be_in_a_category_the_import_consented_to(self):
        imp = self.ids[self.A]["import"]   # consented to persona + interests only
        self.expect_error(self.A, """INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, expires_at)
                                     VALUES (%s, %s, 'style', 'style', 'x', 'draft', now() + interval '1 day')""", (self.A, imp), (CHECK_VIOLATION,))
        self.expect_error(self.A, """INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, expires_at)
                                     VALUES (%s, %s, 'avoid', 'sensitive', 'x', 'draft', now() + interval '1 day')""", (self.A, imp), (CHECK_VIOLATION,))
        self.expect_error(self.A, "UPDATE memory_module.memory_facts SET category = 'sensitive' WHERE id = %s", (self.ids[self.A]["fact_draft"],), (CHECK_VIOLATION,))
        with self.tx(self.A) as cur:   # a consented category is fine
            cur.execute("""INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, expires_at)
                           VALUES (%s, %s, 'interest', 'interests', 'consented category', 'draft', now() + interval '1 day') RETURNING id""", (self.A, imp))
            fact_id = cur.fetchone()[0]
            cur.execute("DELETE FROM memory_module.memory_facts WHERE id = %s", (fact_id,))

    def test_43_a_draft_needs_an_expiry_and_an_accepted_fact_needs_its_timestamp(self):
        imp = self.ids[self.A]["import"]
        self.expect_error(self.A, """INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status)
                                     VALUES (%s, %s, 'interest', 'interests', 'no expiry', 'draft')""", (self.A, imp), (CHECK_VIOLATION,))
        self.expect_error(self.A, """INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status)
                                     VALUES (%s, %s, 'interest', 'interests', 'no accepted_at', 'accepted')""", (self.A, imp), (CHECK_VIOLATION,))
        self.expect_error(self.A, """INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, expires_at)
                                     VALUES (%s, %s, 'interest', 'interests', '   ', 'draft', now() + interval '1 day')""", (self.A, imp), (CHECK_VIOLATION,))

    def test_44_the_service_role_cannot_delete_the_consent_record_even_with_delete_granted(self):
        """DELETE is granted to the test role on purpose; memory_imports has no delete policy, so it is the policy that stops this."""
        imp = self.ids[self.A]["import"]
        with self.tx(self.A) as cur:
            cur.execute("DELETE FROM memory_module.memory_imports WHERE id = %s", (imp,))
            self.assertEqual(cur.rowcount, 0)
        self.assertEqual(self.admin_rows("SELECT count(*) FROM memory_module.memory_imports WHERE id = %s", (imp,)), [(1,)])
        with self.tx(self.A) as cur:   # deleting the CONTENT (facts, raw) is allowed: that is what 'delete my data' does
            cur.execute("""INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, expires_at)
                           VALUES (%s, %s, 'interest', 'interests', 'to delete', 'draft', now() + interval '1 day') RETURNING id""", (self.A, imp))
            cur.execute("DELETE FROM memory_module.memory_facts WHERE id = %s", (cur.fetchone()[0],))
            self.assertEqual(cur.rowcount, 1)

    # ------------------------------------------------------------------ account deletion
    def test_90_deleting_an_account_removes_only_that_users_memory(self):
        c = self._synthetic_user(self.admin.cursor(), "c")
        cur = self.admin.cursor()   # admin bypasses RLS: set up C's rows directly
        cur.execute("""INSERT INTO memory_module.memory_imports (user_id, source, categories, policy_version, consented_at)
                       VALUES (%s, 'paste', ARRAY['persona'], 'test-v0', now()) RETURNING id""", (c,))
        imp = cur.fetchone()[0]
        cur.execute("INSERT INTO memory_module.memory_import_raw (import_id, user_id, content) VALUES (%s, %s, 'x')", (imp, c))
        cur.execute(f"""INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, accepted_at, embedding)
                        VALUES (%s, %s, 'persona', 'persona', 'x', 'accepted', now(), {EMBEDDING})""", (c, imp))
        cur.execute("INSERT INTO memory_module.memory_profile (user_id) VALUES (%s)", (c,))
        cur.execute("INSERT INTO memory_module.memory_access_log (user_id, agent) VALUES (%s, 'x')", (c,))
        for table in TABLES:
            self.assertEqual(self.by_user(cur, table).get(c), 1, f"{table}: C's row exists before the account is deleted")
        cur.execute("DELETE FROM public.app_users WHERE id = %s", (c,))
        for table, n in self.EXPECTED.items():
            self.assertEqual(self.by_user(cur, table), {self.A: n, self.B: n}, f"{table}: C gone, A and B intact (incl. the imports row, despite no delete policy)")


if __name__ == "__main__":
    unittest.main()
