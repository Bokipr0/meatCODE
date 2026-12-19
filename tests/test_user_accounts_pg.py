# Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5) · NEW: the 7-day sign-in and the one-time refresh on a real Postgres (the SQL of PgStore)
"""Needs a throwaway Postgres: set ORACLE_AB_TEST_DATABASE_URL (the database name must contain "test").
It builds the accounts tables in a scratch schema (migrations 0031, 0032, 0033, 0034, 0035, 0041, 0042 in order) and drops the schema
afterwards, then drives the real user_accounts.PgStore.
    ORACLE_AB_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:55432/ab_test python3 -m unittest tests.test_user_accounts_pg
"""
import os
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
import user_accounts as ua

URL = os.environ.get('ORACLE_AB_TEST_DATABASE_URL', '').strip()
MIGRATIONS = ['0031_user_accounts_claude_link.sql', '0032_usage_log.sql', '0033_claude_first_accounts.sql', '0034_claude_user_log.sql',
              '0035_trial_and_credits.sql', '0041_user_profile_fields.sql', '0042_app_audit_log.sql']


def scratch_url(schema):
    sep = '&' if '?' in URL else '?'
    return URL + sep + 'options=' + quote('-csearch_path=%s' % schema)


@unittest.skipUnless(URL, 'set ORACLE_AB_TEST_DATABASE_URL to a throwaway Postgres to run the database tests')
class SessionsOnPostgres(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg2
        if 'test' not in URL.rsplit('/', 1)[-1].split('?')[0]:
            raise RuntimeError('the database name must contain "test"')
        cls.schema = 'ua_test_' + uuid.uuid4().hex[:8]
        admin = psycopg2.connect(URL)
        admin.autocommit = True
        admin.cursor().execute('CREATE SCHEMA %s' % cls.schema)
        admin.close()
        cls.url = scratch_url(cls.schema)
        conn = psycopg2.connect(cls.url)
        conn.autocommit = True
        for name in MIGRATIONS:
            conn.cursor().execute((ROOT / 'db' / 'migrations' / name).read_text(encoding='utf-8'))
        conn.close()
        cls.store = ua.PgStore(cls.url)

    @classmethod
    def tearDownClass(cls):
        import psycopg2
        admin = psycopg2.connect(URL)
        admin.autocommit = True
        admin.cursor().execute('DROP SCHEMA %s CASCADE' % cls.schema)
        admin.close()

    def setUp(self):
        self.store._run('DELETE FROM app_sessions')
        self.store._run('DELETE FROM app_users')
        self.user = self.store.create_user('p@example.com', 'x', 'P')
        self.n = 0

    def session(self, created_ago_days, expires_in_days, pending=False):
        """Insert a session as if it had been made `created_ago_days` ago (the table has no other writer in this test)."""
        self.n += 1
        token = 'hash-%d' % self.n
        self.store._run("INSERT INTO app_sessions (token_hash, user_id, created_at, expires_at, user_agent, pending) VALUES "
                        "(%s,%s, now() - (%s || ' days')::interval, now() + (%s || ' days')::interval, 'ua', %s)",
                        (token, self.user['id'], str(created_ago_days), str(expires_in_days), pending))
        return token

    def valid_from_days_ago(self):
        return (datetime.now(timezone.utc) - ua.SESSIONS_VALID_FROM) / timedelta(days=1)

    def test_a_new_sign_in_is_stored_for_seven_days_and_works(self):
        self.store.create_session('fresh', self.user['id'], ua.SESSION_DAYS, 'ua')
        row = self.store._run("SELECT expires_at - created_at AS span FROM app_sessions WHERE token_hash='fresh'", (), 'one')
        self.assertAlmostEqual(row['span'] / timedelta(days=1), 7, delta=0.01)
        self.assertEqual(self.store.session_user('fresh')['email'], 'p@example.com')

    def test_a_session_from_the_old_30_day_rule_is_refused_once_the_refresh_instant_has_passed(self):
        before = self.valid_from_days_ago() + 0.5                       # made half a day before the refresh instant
        old = self.session(created_ago_days=before, expires_in_days=29)  # still 29 days left under the old rule
        self.assertIsNone(self.store.session_user(old))
        after = self.session(created_ago_days=max(self.valid_from_days_ago() - 0.0001, 0), expires_in_days=6.9)
        self.assertIsNotNone(self.store.session_user(after))            # made after the instant: accepted

    def test_an_expired_new_session_is_refused(self):
        gone = self.session(created_ago_days=0.001, expires_in_days=-0.0005)
        self.assertIsNone(self.store.session_user(gone))

    def test_creating_a_session_clears_the_sessions_of_the_old_rule_and_the_expired_ones(self):
        old = self.session(created_ago_days=self.valid_from_days_ago() + 1, expires_in_days=20)
        expired = self.session(created_ago_days=0.001, expires_in_days=-0.0005)
        self.store.create_session('new', self.user['id'], ua.SESSION_DAYS, 'ua')
        left = [r['token_hash'] for r in self.store._run('SELECT token_hash FROM app_sessions', (), 'all')]
        self.assertEqual(left, ['new'])
        self.assertNotIn(old, left)
        self.assertNotIn(expired, left)

    def test_a_pending_claude_link_session_gets_its_seven_days_when_the_link_completes(self):
        self.store.create_session('pending', self.user['id'], 1, 'ua', pending=True)
        self.store._run("UPDATE app_sessions SET created_at = now() - interval '5 hours' WHERE token_hash='pending'")
        self.store.activate_sessions(self.user['id'])
        row = self.store._run("SELECT pending, now() - created_at AS age, expires_at - now() AS left FROM app_sessions WHERE token_hash='pending'", (), 'one')
        self.assertFalse(row['pending'])
        self.assertLess(row['age'], timedelta(minutes=1))               # counted from the completed link
        self.assertAlmostEqual(row['left'] / timedelta(days=1), 7, delta=0.01)
        self.assertIsNotNone(self.store.session_user('pending'))

    def test_the_admin_count_of_open_sessions_ignores_the_refused_ones(self):
        self.session(created_ago_days=self.valid_from_days_ago() + 1, expires_in_days=20)       # refused: made before the refresh
        self.store.create_session('ok', self.user['id'], ua.SESSION_DAYS, 'ua')                   # clears the old one, adds one valid
        self.session(created_ago_days=self.valid_from_days_ago() + 1, expires_in_days=20)       # a second refused one, inserted after the clean-up
        rows = {r['email']: r['open_sessions'] for r in self.store.audit_users()}
        self.assertEqual(rows['p@example.com'], 1)


if __name__ == '__main__':
    unittest.main()
