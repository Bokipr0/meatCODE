# Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5) · NEW: the per-person like / dislike on a real Postgres (migration 0051)
"""Needs a throwaway Postgres: set ORACLE_AB_TEST_DATABASE_URL (the database name must contain "test"). It applies migration 0051,
EMPTIES schema oracle_feedback, then drives the real PgStore.
    ORACLE_AB_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:55432/ab_test python3 -m unittest tests.test_oracle_feedback_pg
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
import oracle_feedback as fb

URL = os.environ.get('ORACLE_AB_TEST_DATABASE_URL', '').strip()
BODY = dict(question='Where does meaty flavor come from?', answer='Mostly the Maillard reaction [1].',
            sources=[dict(id=12, title='Maillard reaction in meat flavour')], conversation_id='chat-1')


def connect():
    import psycopg2
    return psycopg2.connect(URL, connect_timeout=10)


def sql(statement, args=()):
    connection = connect()
    try:
        with connection, connection.cursor() as cursor:
            cursor.execute(statement, args)
            if cursor.description is None:
                return []
            names = [d[0] for d in cursor.description]
            return [dict(zip(names, row)) for row in cursor.fetchall()]
    finally:
        connection.close()


def apply_migration():
    connection = connect()
    try:
        with connection, connection.cursor() as cursor:
            cursor.execute((ROOT / 'db' / 'migrations' / '0051_oracle_feedback.sql').read_text())
    finally:
        connection.close()


@unittest.skipUnless(URL, 'set ORACLE_AB_TEST_DATABASE_URL to a throwaway Postgres to run the database tests')
class PerPersonFeedback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        name = sql('SELECT current_database() AS d')[0]['d']
        if 'test' not in name:
            raise unittest.SkipTest('refusing to empty oracle_feedback in database %r: its name must contain "test"' % name)
        apply_migration()

    def setUp(self):
        sql('TRUNCATE oracle_feedback.item CASCADE')
        self.store = fb.PgStore(URL)

    def press(self, choice, key='u:7', **extra):
        return fb.press(dict(BODY, choice=choice, **extra), key, self.store)

    def test_a_like_lands_in_the_persons_log_with_text_sources_and_a_press(self):
        status, reply = self.press('up')
        self.assertEqual((status, reply['rating']), (200, 'up'))
        row = sql('SELECT * FROM oracle_feedback.v_feedback_log')[0]
        self.assertEqual((row['tester_key'], row['oracle'], row['rating'], row['conversation_id'], row['presses']), ('u:7', 'classic', 'up', 'chat-1', 1))
        self.assertEqual((row['question'], row['answer']), (BODY['question'], BODY['answer']))
        self.assertEqual(row['sources'], [dict(id='12', title='Maillard reaction in meat flavour')])
        self.assertEqual(str(row['item_id']), reply['item_id'])

    def test_switch_take_back_and_like_again_keep_one_item_and_the_whole_history(self):
        item = self.press('up')[1]['item_id']
        for choice in ('down', 'clear', 'up'):
            self.assertEqual(self.press(choice, item_id=item)[1]['item_id'], item)
        self.assertEqual(sql('SELECT count(*) AS n FROM oracle_feedback.item')[0]['n'], 1)
        self.assertEqual([r['action'] for r in sql('SELECT action FROM oracle_feedback.press ORDER BY press_id')], ['up', 'down', 'clear', 'up'])
        self.assertEqual(sql('SELECT rating FROM oracle_feedback.item')[0]['rating'], 'up')
        self.press('clear', item_id=item)
        self.assertIsNone(sql('SELECT rating FROM oracle_feedback.item')[0]['rating'])          # taken back: the row and its text stay until it expires

    def test_two_people_keep_their_own_items_and_nobody_can_change_another_persons(self):
        mine = self.press('up', key='u:7')[1]['item_id']
        theirs = self.press('down', key='u:8', item_id=mine)[1]['item_id']                     # u:8 names u:7's item: gets their own
        self.assertNotEqual(mine, theirs)
        self.assertEqual(self.press('clear', key='u:9', item_id=mine)[1]['item_id'], None)
        rows = {r['tester_key']: r['rating'] for r in sql('SELECT tester_key, rating FROM oracle_feedback.item')}
        self.assertEqual(rows, {'u:7': 'up', 'u:8': 'down'})
        self.assertEqual(sql('SELECT count(*) AS n FROM oracle_feedback.press p JOIN oracle_feedback.item i USING (item_id) WHERE p.tester_key <> i.tester_key')[0]['n'], 0)

    def test_an_item_and_its_press_are_written_together_or_not_at_all(self):
        with self.assertRaises(Exception):
            self.store.press('u:7', None, 'not-an-oracle', None, 'q', 'a', [], 'up', 90)        # breaks the CHECK on oracle
        self.assertEqual((sql('SELECT count(*) AS n FROM oracle_feedback.item')[0]['n'], sql('SELECT count(*) AS n FROM oracle_feedback.press')[0]['n']), (0, 0))

    def test_every_item_expires_and_expired_ones_leave_with_their_presses(self):
        item = self.press('up')[1]['item_id']
        self.store.press('u:8', None, 'classic', None, 'q', 'a', [], 'up', 30)
        days = {r['tester_key']: r['d'] for r in sql("SELECT tester_key, extract(epoch FROM expires_at - now()) / 86400 AS d FROM oracle_feedback.item")}
        self.assertTrue(89.9 < days['u:7'] < 90.1 and 29.9 < days['u:8'] < 30.1, days)
        sql("UPDATE oracle_feedback.item SET expires_at = now() - interval '1 minute' WHERE item_id = %s", (item,))
        self.assertEqual(self.store.purge(), 1)
        self.assertEqual([r['tester_key'] for r in sql('SELECT tester_key FROM oracle_feedback.item')], ['u:8'])
        self.assertEqual({r['tester_key'] for r in sql('SELECT tester_key FROM oracle_feedback.press')}, {'u:8'})

    def test_a_new_press_gives_the_item_a_fresh_retention_period(self):
        item = self.press('up')[1]['item_id']
        sql("UPDATE oracle_feedback.item SET expires_at = now() + interval '1 day' WHERE item_id = %s", (item,))
        self.press('down', item_id=item)
        self.assertGreater(sql("SELECT extract(epoch FROM expires_at - now()) / 86400 AS d FROM oracle_feedback.item")[0]['d'], 89)

    def test_a_missing_schema_is_an_error_the_route_turns_into_a_503_and_the_migration_can_run_again(self):
        sql('DROP SCHEMA oracle_feedback CASCADE')
        try:
            with self.assertRaises(Exception) as caught:
                self.press('up')
            self.assertEqual(type(caught.exception).__name__, 'UndefinedTable')
        finally:
            apply_migration()
        apply_migration()                                                                         # idempotent
        self.assertEqual(self.press('up')[0], 200)

    def test_a_person_can_be_erased_with_one_statement(self):
        self.press('up', key='u:7'); self.press('down', key='u:8')
        sql("DELETE FROM oracle_feedback.item WHERE tester_key = 'u:7'")
        self.assertEqual([r['tester_key'] for r in sql('SELECT tester_key FROM oracle_feedback.press')], ['u:8'])


if __name__ == '__main__':
    unittest.main()
