# Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5) · NoConsentStep: a tester who never agreed is answered and stored with consent_version = NO_CONSENT_ASKED on the real tables. Prev: 2026-12-19 UTC · Claude (Sonnet 5.5) · LikeDislikePressLog: every like / dislike / take-back is appended to oracle_ab.press with its tester and Oracle (migration 0050). Earlier today: 2026-12-19 UTC · Claude (Sonnet 5.5) · NEW: the A/B log on a real Postgres: every answer, vote and preference is tied to the Oracle it belongs to (migration 0049 views, vote.engine, the missing-column fallback)
"""Needs a throwaway Postgres: set ORACLE_AB_TEST_DATABASE_URL (the database name must contain "test"). It applies
migrations 0046, 0048, 0049 and 0050, EMPTIES schema oracle_ab, then drives the real PgStore with fake engines.
    ORACLE_AB_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:55432/ab_test python3 -m unittest tests.test_oracle_ab_pg
"""
import os
import random
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
import oracle_ab as ab

URL = os.environ.get('ORACLE_AB_TEST_DATABASE_URL', '').strip()
MIGRATIONS = ('0046_oracle_ab.sql', '0048_oracle_ab_conversation.sql', '0049_oracle_ab_clear_log.sql', '0050_oracle_ab_press_log.sql')


def connect():
    import psycopg2
    return psycopg2.connect(URL, connect_timeout=10)


def sql(statement, args=(), many=True):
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


def apply_migrations(names=MIGRATIONS):
    connection = connect()
    try:
        with connection, connection.cursor() as cursor:
            for name in names:
                cursor.execute((ROOT / 'db' / 'migrations' / name).read_text())
    finally:
        connection.close()


def papers(*titles):
    return lambda token: [dict(key='k:' + t, title=t) for t in titles]


@unittest.skipUnless(URL, 'set ORACLE_AB_TEST_DATABASE_URL to a throwaway Postgres to run the database tests')
class ClearLog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        name = sql('SELECT current_database() AS d')[0]['d']
        if 'test' not in name:
            raise unittest.SkipTest('refusing to empty oracle_ab in database %r: its name must contain "test"' % name)
        apply_migrations()

    def setUp(self):
        sql('TRUNCATE oracle_ab.tester CASCADE')
        self.store = ab.PgStore(URL)
        self.key = ab.tester_key(None, 'z' * 32)
        self.store.tester(self.key)
        self.store.consent(self.key, ab.CONSENT_VERSION)

    def engines(self, corpus_sources=('Corpus paper',), graph_sources=('Graph paper one', 'Graph paper two')):
        def make(name, titles):
            def run():
                return ab.shaped(name, 'Answer from %s [1].' % name, 'Detail.', papers(*titles), extra=dict(retrieved=len(titles) + 4))
            return run
        return dict(corpus=make('corpus', corpus_sources), graph=make('graph', graph_sources))

    def ask(self, question, conversation='chat-1', **kw):
        status, reply = ab.ask({'question': question}, self.key, kw.pop('engines', None) or self.engines(), self.store,
                               environ={'APP_ENV': 'dev'}, rng=random.Random(5), conversation=conversation, asked_as=kw.pop('asked_as', None))
        self.assertEqual(status, 200, reply)
        return reply

    def settle(self, answers):
        end = time.time() + 5
        while time.time() < end and sql('SELECT count(*) AS n FROM oracle_ab.answer')[0]['n'] < answers:
            time.sleep(0.05)
        self.assertEqual(sql('SELECT count(*) AS n FROM oracle_ab.answer')[0]['n'], answers)

    def session(self):
        """Two single answers, then a pair: thumbs up on the first, thumbs down on the second, B in the pair."""
        first, second, pair = self.ask('First question?'), self.ask('Second question?'), self.ask('Third question?')
        self.settle(6)
        self.assertEqual((first['mode'], second['mode'], pair['mode']), ('single', 'single', 'paired'))
        for reply, choice in ((first, 'up'), (second, 'down'), (pair, 'B')):
            status, out = ab.vote({'turn_id': reply['turn_id'], 'choice': choice, 'reasons': ['clearer'] if choice == 'B' else []}, self.key, self.store)
            self.assertEqual(status, 200, out)
        return first, second, pair

    def test_a_tester_who_never_agreed_is_answered_and_the_row_says_no_consent_was_asked(self):
        """Lior, 19 Dec 2026: no consent step. The log must say what happened, not pretend an agreement."""
        newcomer = ab.tester_key(None, 'n' * 32)
        status, reply = ab.ask({'question': 'A question from someone who was never asked?'}, newcomer, self.engines(), self.store,
                               environ={'APP_ENV': 'dev'}, rng=random.Random(5), conversation='chat-9')
        self.assertEqual(status, 200, reply)
        row = sql('SELECT consent_version, consented_at FROM oracle_ab.tester WHERE tester_key = %s', (newcomer,))[0]
        self.assertEqual(row['consent_version'], ab.NO_CONSENT_ASKED)
        self.assertIsNotNone(row['consented_at'])
        old = sql('SELECT consent_version FROM oracle_ab.tester WHERE tester_key = %s', (self.key,))[0]
        self.assertEqual(old['consent_version'], ab.CONSENT_VERSION)                      # someone who agreed to the old wording keeps it
        self.ask('Still fine for the one who agreed?')
        self.assertEqual(sql('SELECT consent_version FROM oracle_ab.tester WHERE tester_key = %s', (self.key,))[0]['consent_version'], ab.CONSENT_VERSION)

    def test_every_answer_row_names_its_oracle_how_it_was_met_and_what_the_tester_made_of_it(self):
        first, second, pair = self.session()
        log = {(r['question'], r['engine']): r for r in sql('SELECT * FROM oracle_ab.v_answer_log')}
        self.assertEqual(len(log), 6)
        # singles: the visible engine (corpus) was shown, the other one stayed hidden; the thumb belongs to the shown one only
        up, hidden = log[('First question?', 'corpus')], log[('First question?', 'graph')]
        self.assertEqual((up['seen_as'], up['shown_to_tester'], up['verdict'], up['vote_engine']), ('shown', True, 'thumb_up', 'corpus'))
        self.assertEqual((hidden['seen_as'], hidden['shown_to_tester'], hidden['verdict']), ('hidden', False, 'not_rated'))
        self.assertEqual(log[('Second question?', 'corpus')]['verdict'], 'thumb_down')
        self.assertEqual(log[('Second question?', 'graph')]['verdict'], 'not_rated')
        # the pair: the engine behind slot B is preferred, the other is passed over, whatever order they were shown in
        turn = sql('SELECT slot_a, slot_b FROM oracle_ab.turn WHERE turn_id = %s', (pair['turn_id'],))[0]
        for engine in ('corpus', 'graph'):
            row = log[('Third question?', engine)]
            self.assertEqual(row['seen_as'], 'A' if engine == turn['slot_a'] else 'B')
            self.assertEqual(row['verdict'], 'preferred' if engine == turn['slot_b'] else 'not_preferred')
            self.assertTrue(row['shown_to_tester'])
        self.assertEqual({(r['engine'], r['sources_listed'], r['retrieved']) for r in log.values()}, {('corpus', 1, 5), ('graph', 2, 6)})

    def test_every_vote_row_names_the_oracle_voted_on_and_the_one_passed_over(self):
        first, second, pair = self.session()
        votes = {r['question']: r for r in sql('SELECT * FROM oracle_ab.v_vote_log')}
        self.assertEqual(len(votes), 3)
        self.assertEqual((votes['First question?']['engine_voted_on'], votes['First question?']['engine_passed_over'], votes['First question?']['choice']),
                         ('corpus', None, 'up'))                                   # a thumb rates one Oracle; none is passed over
        self.assertEqual((votes['Second question?']['engine_voted_on'], votes['Second question?']['choice']), ('corpus', 'down'))
        third = votes['Third question?']
        self.assertEqual((third['choice'], third['engine_voted_on'], third['engine_passed_over']), ('B', third['slot_b'], third['slot_a']))
        self.assertNotEqual(third['engine_voted_on'], third['engine_passed_over'])
        stored = sql('SELECT choice, engine, chosen_engine FROM oracle_ab.vote ORDER BY choice')
        self.assertEqual([(r['choice'], r['engine']) for r in stored if r['choice'] in ('up', 'down')], [('down', 'corpus'), ('up', 'corpus')])   # the column itself, not only the view
        self.assertTrue(all(r['chosen_engine'] is None for r in stored if r['choice'] in ('up', 'down')))     # a thumb is not a "pick"

    def test_ties_and_skips_belong_to_neither_oracle(self):
        self.ask('One?'); self.ask('Two?')
        pair = self.ask('Three?')
        self.settle(6)
        for choice in ('tie', 'skip'):
            ab.vote({'turn_id': pair['turn_id'], 'choice': choice}, self.key, self.store)
            row = sql('SELECT * FROM oracle_ab.v_vote_log WHERE turn_id = %s', (pair['turn_id'],))[0]
            self.assertEqual((row['choice'], row['engine_voted_on'], row['engine_passed_over']), (choice, None, None))
            self.assertEqual({r['verdict'] for r in sql('SELECT verdict FROM oracle_ab.v_answer_log WHERE turn_id = %s', (pair['turn_id'],))}, {choice})

    def test_each_oracle_has_its_own_session_per_chat(self):
        self.session()
        self.ask('A question in another chat?', conversation='chat-2')
        self.settle(8)
        rows = {(r['conversation_id'], r['engine']): r for r in sql('SELECT * FROM oracle_ab.v_session_log')}
        self.assertEqual(set(rows), {('chat-1', 'corpus'), ('chat-1', 'graph'), ('chat-2', 'corpus'), ('chat-2', 'graph')})
        corpus, graph = rows[('chat-1', 'corpus')], rows[('chat-1', 'graph')]
        self.assertEqual((corpus['questions_answered'], graph['questions_answered']), (3, 3))
        self.assertEqual((corpus['with_sources'], graph['with_sources']), (3, 3))
        self.assertEqual(corpus['thumbs_up'] + graph['thumbs_up'], 1)             # one thumb up in total, on exactly one Oracle
        self.assertEqual(corpus['thumbs_down'] + graph['thumbs_down'], 1)
        self.assertEqual(corpus['preferred'] + graph['preferred'], 1)
        self.assertEqual(corpus['passed_over'] + graph['passed_over'], 1)
        self.assertEqual(rows[('chat-2', 'corpus')]['thumbs_up'] + rows[('chat-2', 'corpus')]['preferred'], 0)  # nothing leaks between chats

    def test_old_votes_are_filled_in_by_the_migration(self):
        first, second, pair = self.session()
        sql('UPDATE oracle_ab.vote SET engine = NULL')
        apply_migrations(('0049_oracle_ab_clear_log.sql',))                         # idempotent: runs again without harm
        got = {r['choice']: r['engine'] for r in sql('SELECT choice, engine FROM oracle_ab.vote')}
        turn = sql('SELECT slot_b FROM oracle_ab.turn WHERE turn_id = %s', (pair['turn_id'],))[0]
        self.assertEqual((got['up'], got['down'], got['B']), ('corpus', 'corpus', turn['slot_b']))

    def test_a_vote_is_kept_even_when_the_migration_is_not_applied_yet(self):
        reply = self.ask('Before the migration?')
        self.settle(2)
        sql('DROP VIEW oracle_ab.v_session_log; DROP VIEW oracle_ab.v_answer_log; DROP VIEW oracle_ab.v_vote_log; '
            'ALTER TABLE oracle_ab.vote DROP COLUMN engine')
        try:
            status, out = ab.vote({'turn_id': reply['turn_id'], 'choice': 'up'}, self.key, self.store)
            self.assertEqual(status, 200, out)
            self.assertEqual(sql('SELECT choice FROM oracle_ab.vote WHERE turn_id = %s', (reply['turn_id'],))[0]['choice'], 'up')
        finally:
            apply_migrations(('0049_oracle_ab_clear_log.sql',))                      # leave the database as the other tests expect it
        self.assertEqual(sql('SELECT engine FROM oracle_ab.vote WHERE turn_id = %s', (reply['turn_id'],))[0]['engine'], 'corpus')

    # ── like / dislike (migration 0050) ───────────────────────────────────────────────────────────────────
    def press(self, turn_id, choice, key=None, **extra):
        return ab.vote(dict(turn_id=turn_id, choice=choice, **extra), key or self.key, self.store)

    def test_every_press_is_logged_for_this_tester_and_the_oracle_shown(self):
        reply = self.ask('Rate me?')
        self.settle(2)
        for choice, extra in (('up', {}), ('down', {}), ('down', dict(reasons=['wrong'], comment='no source')), ('clear', {}), ('up', {})):
            status, out = self.press(reply['turn_id'], choice, **extra)
            self.assertEqual(status, 200, out)
        log = sql('SELECT action, has_note, engine, tester_key FROM oracle_ab.press ORDER BY press_id')
        self.assertEqual([r['action'] for r in log], ['up', 'down', 'down', 'clear', 'up'])
        self.assertEqual([r['has_note'] for r in log], [False, False, True, False, False])
        self.assertTrue(all(r['engine'] == 'corpus' and r['tester_key'] == self.key for r in log))
        self.assertEqual(sql('SELECT choice, engine FROM oracle_ab.vote'), [dict(choice='up', engine='corpus')])   # one vote: the state that stands
        view = sql('SELECT action, latest FROM oracle_ab.v_press_log ORDER BY press_id')
        self.assertEqual([r['latest'] for r in view], [False, False, False, False, True])
        verdicts = {r['engine']: r['verdict'] for r in sql('SELECT engine, verdict FROM oracle_ab.v_answer_log')}
        self.assertEqual(verdicts, dict(corpus='thumb_up', graph='not_rated'))                  # the like is on the Oracle that was shown

    def test_taking_a_like_back_removes_the_vote_but_not_the_press(self):
        reply = self.ask('Undo me?')
        self.settle(2)
        self.press(reply['turn_id'], 'up'); self.press(reply['turn_id'], 'clear')
        self.assertEqual(sql('SELECT count(*) AS n FROM oracle_ab.vote')[0]['n'], 0)
        self.assertEqual([r['action'] for r in sql('SELECT action FROM oracle_ab.press ORDER BY press_id')], ['up', 'clear'])
        self.assertEqual({r['verdict'] for r in sql('SELECT verdict FROM oracle_ab.v_answer_log')}, {'no_vote'})

    def test_two_testers_keep_their_own_presses(self):
        other = ab.tester_key(None, 'y' * 32)
        self.store.tester(other); self.store.consent(other, ab.CONSENT_VERSION)
        mine = self.ask('My question?')
        status, theirs = ab.ask({'question': 'Their question?'}, other, self.engines(), self.store, environ={'APP_ENV': 'dev'}, rng=random.Random(5))
        self.settle(4)
        self.press(mine['turn_id'], 'up')
        self.press(theirs['turn_id'], 'down', key=other)
        self.assertEqual(self.press(mine['turn_id'], 'down', key=other)[0], 404)             # someone else's answer: refused, nothing written
        rows = {r['tester_key']: (r['action'], r['question']) for r in sql(
            'SELECT p.tester_key, p.action, t.question FROM oracle_ab.press p JOIN oracle_ab.turn t USING (turn_id)')}
        self.assertEqual(rows, {self.key: ('up', 'My question?'), other: ('down', 'Their question?')})
        self.assertEqual(sql('SELECT count(*) AS n FROM oracle_ab.press p JOIN oracle_ab.turn t USING (turn_id) WHERE p.tester_key <> t.tester_key')[0]['n'], 0)

    def test_a_press_is_kept_even_when_the_press_table_is_not_there_yet(self):
        reply = self.ask('Before 0050?')
        self.settle(2)
        sql('DROP VIEW oracle_ab.v_press_log; DROP TABLE oracle_ab.press')
        try:
            self.assertEqual(self.press(reply['turn_id'], 'up')[0], 200)
            self.assertEqual(sql('SELECT choice FROM oracle_ab.vote')[0]['choice'], 'up')
            self.assertEqual(self.press(reply['turn_id'], 'clear')[0], 200)
            self.assertEqual(sql('SELECT count(*) AS n FROM oracle_ab.vote')[0]['n'], 0)
        finally:
            apply_migrations(('0050_oracle_ab_press_log.sql',))

    def test_old_thumbs_get_one_press_each_and_the_migration_can_run_again(self):
        first, second = self.ask('One?'), self.ask('Two?')
        self.settle(4)
        self.press(first['turn_id'], 'up'); self.press(second['turn_id'], 'down', reasons=['wrong'])
        sql('DELETE FROM oracle_ab.press')
        apply_migrations(('0050_oracle_ab_press_log.sql',)); apply_migrations(('0050_oracle_ab_press_log.sql',))
        log = {r['action']: r for r in sql('SELECT action, has_note, engine FROM oracle_ab.press')}
        self.assertEqual((sorted(log), log['down']['has_note'], log['up']['has_note'], log['up']['engine']), (['down', 'up'], True, False, 'corpus'))

    def test_the_answer_log_carries_the_keywords_when_a_keyword_search_helped(self):
        def run():
            return ab.shaped('corpus', 'Heme matters [1].', '', papers('Heme paper'), extra=dict(retrieved=3, keywords='heme meat'))
        self.ask('Where does it come from?', engines=dict(corpus=run, graph=self.engines()['graph']))
        self.settle(2)
        row = sql("SELECT search_keywords FROM oracle_ab.v_answer_log WHERE engine = 'corpus'")[0]
        self.assertEqual(row['search_keywords'], 'heme meat')


if __name__ == '__main__':
    unittest.main()
