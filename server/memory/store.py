# Last updated: 2026-12-10 19:05 UTC · Claude (Sonnet 5.5) · NEW — per-user memory service: Postgres access (one connection per operation, user set per transaction)
"""Connection handling for the memory tables.

Same convention as user_accounts.PgStore: one short-lived psycopg2 connection per call (Neon pools badly across threads).
Every operation runs in ONE transaction that starts by setting app.user_id with set_config(..., is_local := true), which is what
the row-level security policies of migration 0045 read. A parameterised set_config, never SET with a formatted string, and local to
the transaction, so nothing leaks to the next caller of a pooled connection.

The role this connects as must be a dedicated LOGIN role WITHOUT BYPASSRLS (header of 0045 lists the grants); with an owner or other
BYPASSRLS role the policies would not apply, so the store refuses to start on such a role unless explicitly told not to check.
"""
from contextlib import contextmanager

from .errors import InvalidInput, NotConfigured


def _user_id(value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise InvalidInput("user id must be a positive integer")
    return value


class PgStore:
    def __init__(self, url, *, check_role=True, connect_timeout=15):
        if not url:
            raise NotConfigured("no database url for the memory tables")
        self.url = url
        self.connect_timeout = connect_timeout
        self._role_checked = not check_role

    def _connect(self):
        import psycopg2
        from psycopg2.extras import RealDictCursor
        conn = psycopg2.connect(self.url, connect_timeout=self.connect_timeout)
        return conn, conn.cursor(cursor_factory=RealDictCursor)

    def _check_role(self, cur):
        cur.execute("SELECT rolsuper OR rolbypassrls AS bypass FROM pg_roles WHERE rolname = current_user")
        row = cur.fetchone()
        if row is None or row["bypass"]:
            raise NotConfigured("the memory service must connect as a role without BYPASSRLS (row-level security would not apply)")
        self._role_checked = True

    @contextmanager
    def tx(self, user_id):
        """One transaction acting as `user_id`. Commits on success, rolls back on any exception, always closes."""
        uid = _user_id(user_id)
        conn, cur = self._connect()
        try:
            if not self._role_checked:
                self._check_role(cur)
            cur.execute("SELECT set_config('app.user_id', %s, true)", (str(uid),))
            yield cur
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def user_ids(self):
        """All account ids, for the per-user maintenance loop. Needs only `GRANT SELECT (id) ON public.app_users` (no emails, no hashes)."""
        import psycopg2.errors
        conn, cur = self._connect()
        try:
            cur.execute("SELECT id FROM public.app_users ORDER BY id")
            return [r["id"] for r in cur.fetchall()]
        except psycopg2.errors.InsufficientPrivilege:
            raise NotConfigured("maintenance needs GRANT SELECT (id) ON public.app_users for the service role") from None
        finally:
            conn.close()
