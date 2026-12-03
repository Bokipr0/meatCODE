# Last updated: 2026-12-02 13:20 UTC · Claude (Fable 5.2) · staging-only log of Graph Oracle questions: where it runs, what a row holds, that it can never disturb an answer
import contextlib, io, json, sys, time, types, unittest, uuid
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
import kg_dev_log as log
import graph_oracle as g

STAGING = {'APP_ENV': 'dev', 'RENDER': 'true', 'DATABASE_URL': 'postgresql://u:pw@db.example/neondb', 'RENDER_GIT_COMMIT': 'abc123def4567890'}
SESSION = 's' * 40


class WhereItRuns(unittest.TestCase):
    def test_only_on_the_staging_server(self):
        self.assertTrue(log.on(STAGING))
        for change in ({'APP_ENV': 'prod'}, {'APP_ENV': ''}, {'RENDER': ''}, {'DATABASE_URL': ''}, {'KG_STAGING_LOG': '0'}):   # production, a laptop, no database, switched off
            self.assertFalse(log.on(dict(STAGING, **change)), change)
        self.assertFalse(log.on({}))                                                 # nothing set means production
        self.assertFalse(log.record(SESSION, 'ask', {'question': 'q'}, result={'answer': 'a'}, environ=dict(STAGING, APP_ENV='prod')))
        self.assertFalse(log.record(SESSION, 'status', {}, environ=STAGING))         # page status reads are not questions


class WhatARowHolds(unittest.TestCase):
    def test_an_answer(self):
        result = {'answer': 'Sear hot.', 'answer_detail': 'Working from: beef.', 'retrieval': 'lightrag_query', 'supplemented': True, 'supplement_note': 'grilling practice',
                  'graph_version': 'v' * 64, 'evidence': [{'id': 'Maillard reaction'}, {'id': 'Pyrazine'}, {'name': 'no id'}],
                  'map': {'id': str(uuid.uuid4()), 'title': 'Grilled steak', 'stages': {'Reactions': ['Maillard reaction']}},
                  'brief': {'question_type': 'LOOKUP', 'topic': 'steak flavour', 'search': 'maillard grilled beef', 'parameters': [{'name': 'Target note', 'value': 'grilled'}]}}
        body = {'question': 'How do I cook a tastier steak?', 'guided': True, 'history': [{'role': 'user', 'content': 'steak'}, {'role': 'assistant', 'content': 'Which note?'}]}
        out = log.rows(SESSION, 'ask', body, result=result, duration_ms=4321.7, commit='abc123def456')
        turn, event = out['turn'], out['event']
        self.assertEqual((turn['status'], turn['answer'], turn['answer_detail'], turn['turn_index']), ('complete', 'Sear hot.', 'Working from: beef.', 2))
        self.assertEqual((turn['entity_ids'], turn['evidence_count'], turn['retrieval'], turn['supplemented']), (['Maillard reaction', 'Pyrazine'], 2, 'lightrag_query', True))
        self.assertEqual((turn['topic'], turn['search_phrase'], turn['question_type'], json.loads(turn['parameters'])[0]['value']), ('steak flavour', 'maillard grilled beef', 'LOOKUP', 'grilled'))
        self.assertEqual((turn['map_title'], json.loads(turn['map_stages'])), ('Grilled steak', {'Reactions': ['Maillard reaction']}))
        self.assertEqual((turn['duration_ms'], turn['site_commit']), (4321, 'abc123def456'))
        self.assertEqual((event['name'], event['turn_id'], event['evidence_count'], event['duration_ms']), ('kg.completed', turn['turn_id'], 2, 4321))
        self.assertIsNone(out['feedback'])
        self.assertNotIn(SESSION, json.dumps(out)); uuid.UUID(turn['session_id'])                # the browser's session token is never stored
        again = log.rows(SESSION, 'ask', body, result=result)
        self.assertEqual((again['turn']['session_id'], again['turn']['conversation_id']), (turn['session_id'], turn['conversation_id']))   # same browser, same conversation
        self.assertNotEqual(again['turn']['turn_id'], turn['turn_id'])
        self.assertNotEqual(log.rows('t' * 40, 'ask', body, result=result)['turn']['session_id'], turn['session_id'])

    def test_a_question_back_a_failure_and_a_map_correction(self):
        ask = {'ask': {'question': 'Which direction?', 'options': ['Roasted notes', 'Fat oxidation', 7], 'action': 'clarify', 'intent': 'UNCLEAR', 'topic': 'burger flavour', 'search': 'burger', 'params': []}, 'answer': None}
        back = log.rows(SESSION, 'ask', {'question': 'burger flavour', 'skip': True}, result=ask)
        self.assertEqual((back['turn']['status'], back['turn']['answer'], back['turn']['ask_action'], back['turn']['ask_options'], back['turn']['skipped']),
                         ('clarification', 'Which direction?', 'clarify', ['Roasted notes', 'Fat oxidation'], True))
        self.assertEqual(back['event']['name'], 'kg.clarified')
        failed = log.rows(SESSION, 'ask', {'question': 'q'}, error=('model_account', 'The reasoning model account is out of credit.'), duration_ms=120)
        self.assertEqual((failed['turn']['status'], failed['turn']['error_code'], failed['event']['name'], failed['event']['error_code']), ('failed', 'model_account', 'kg.failed', 'model_account'))
        self.assertIn('out of credit', failed['turn']['answer'])
        map_id = str(uuid.uuid4())
        note = log.rows(SESSION, 'feedback', {'map_id': map_id, 'comment': 'Focus on the precursor'}, result={'answer': 'ok'})
        self.assertIsNone(note['turn']); self.assertEqual(note['event']['name'], 'kg.feedback')
        self.assertEqual((note['feedback']['comment'], json.loads(note['feedback']['context'])), ('Focus on the precursor', {'map_id': map_id}))

    def test_odd_input_never_breaks_it(self):
        for body, result in ((None, None), ({'question': 5, 'history': 'x'}, 'text'), ({'question': 'q' * 20000, 'history': [1, {'role': 'user'}]}, {'evidence': 'x', 'map': 7, 'brief': []})):
            out = log.rows(None, 'ask', body, result=result, duration_ms='soon')
            self.assertLessEqual(len(out['turn']['question']), 12000); self.assertIsNone(out['turn']['duration_ms'])


class NeverInTheWay(unittest.TestCase):
    def test_it_returns_at_once_and_a_database_fault_stays_quiet(self):
        slow = types.ModuleType('psycopg2')
        def connect(url, connect_timeout=0):
            time.sleep(0.6); raise RuntimeError('could not connect to db.example with password pw')
        slow.connect = connect
        err = io.StringIO()
        with patch.dict(sys.modules, {'psycopg2': slow}), contextlib.redirect_stderr(err):
            started = time.time()
            self.assertTrue(log.record(SESSION, 'ask', {'question': 'q'}, result={'answer': 'a'}, environ=STAGING))
            self.assertLess(time.time() - started, 0.3)                                    # the answer does not wait for the database
            time.sleep(0.9)
        self.assertIn('[kg-staging-log] not written: RuntimeError', err.getvalue())
        self.assertNotIn('pw', err.getvalue()); self.assertNotIn('db.example', err.getvalue())

    def test_the_rows_reach_the_three_tables(self):
        statements = []
        class Cursor:
            def execute(self, sql, values=None): statements.append((sql, values))
            def __enter__(self): return self
            def __exit__(self, *a): return False
        class Connection:
            committed = closed = False
            def cursor(self): return Cursor()
            def commit(self): Connection.committed = True
            def close(self): Connection.closed = True
        fake = types.ModuleType('psycopg2'); fake.connect = lambda url, connect_timeout=0: Connection()
        with patch.dict(sys.modules, {'psycopg2': fake}), patch.object(log.random, 'random', lambda: 0.5):
            log.write('postgresql://x', log.rows(SESSION, 'ask', {'question': 'q'}, result={'answer': 'a', 'evidence': [{'id': 'E'}]}))
            log.write('postgresql://x', log.rows(SESSION, 'feedback', {'map_id': str(uuid.uuid4()), 'comment': 'c'}))
        inserts = [s for s, v in statements if s.startswith('INSERT')]
        self.assertEqual([s.split(' (')[0] for s in inserts], ['INSERT INTO kg_research.oracle_turns', 'INSERT INTO kg_research.events', 'INSERT INTO kg_research.events', 'INSERT INTO kg_research.feedback'])
        for sql, values in statements:
            if sql.startswith('INSERT'):
                self.assertEqual(sql.count('%s'), len(values))
        self.assertTrue(Connection.committed and Connection.closed)
        self.assertFalse(any(s.startswith('DELETE') for s, v in statements))
        with patch.dict(sys.modules, {'psycopg2': fake}), patch.object(log.random, 'random', lambda: 0.0):           # now and then: the 90-day clean-up
            log.write('postgresql://x', log.rows(SESSION, 'ask', {'question': 'q'}, result={'answer': 'a'}))
        self.assertEqual(len([s for s, v in statements if s.startswith('DELETE') and "interval '90 days'" in s]), 3)


class FromTheOracle(unittest.TestCase):
    class Handler:
        def __init__(self, body):
            self.headers, self.body, self.sent = {'Content-Length': '2', 'X-KG-Session': SESSION}, body, None
        def _read_json_body(self): return self.body
        def _send_json(self, obj, code=200): self.sent = (code, obj)

    def run_handle(self, action, dispatch, body=None):
        seen, handler = [], self.Handler(body or {'question': 'q'})
        def record(session, act, body, result=None, error=None, duration_ms=None):
            seen.append(dict(session=session, action=act, result=result, error=error, duration_ms=duration_ms))
        with patch.object(g, 'dispatch', dispatch), patch.object(g, 'source_label', lambda: 'hosted_lightrag_graph'), patch.object(g.kg_dev_log, 'record', record), \
             contextlib.redirect_stderr(io.StringIO()):
            g.handle(handler, action, types.SimpleNamespace(), 'model')
        return handler.sent, seen

    def test_every_question_is_noted_with_its_outcome(self):
        sent, seen = self.run_handle('ask', lambda *a: {'answer': 'ok'})
        self.assertEqual(sent, (200, {'answer': 'ok'})); self.assertEqual((seen[0]['action'], seen[0]['result'], seen[0]['error']), ('ask', {'answer': 'ok'}, None))
        self.assertIsInstance(seen[0]['duration_ms'], int)
        def refuse(*a):
            exc = type('BadRequestError', (Exception,), {})('Your credit balance is too low'); exc.status_code = 400; raise exc
        sent, seen = self.run_handle('ask', refuse)
        self.assertEqual((sent[0], seen[0]['error'][0]), (503, 'model_account'))
        def down(*a): raise RuntimeError(g.SEARCH_DOWN)
        self.assertEqual(self.run_handle('ask', down)[1][0]['error'], ('graph_unavailable', g.SEARCH_DOWN))
        def bad(*a): raise ValueError('Enter a question of up to 2,000 characters.')
        self.assertEqual(self.run_handle('ask', bad)[1][0]['error'][0], 'invalid')
        def boom(*a): raise KeyError('x')
        self.assertEqual(self.run_handle('ask', boom)[1][0]['error'][0], 'internal')
        self.assertEqual(self.run_handle('status', lambda *a: {'ready': True})[1], [])           # status reads are not recorded

    def test_a_broken_log_never_changes_the_reply(self):
        handler = self.Handler({'question': 'q'})
        def explode(*a, **k): raise RuntimeError('log is broken')
        with patch.object(g, 'dispatch', lambda *a: {'answer': 'ok'}), patch.object(g, 'source_label', lambda: 'hosted_lightrag_graph'), patch.object(g.kg_dev_log, 'record', explode):
            g.handle(handler, 'ask', types.SimpleNamespace(), 'model')
        self.assertEqual(handler.sent, (200, {'answer': 'ok'}))
        with patch.object(g, 'dispatch', lambda *a: {'answer': 'ok'}), patch.object(g, 'source_label', lambda: 'hosted_lightrag_graph'), patch.object(g, 'kg_dev_log', None):
            g.handle(handler, 'ask', types.SimpleNamespace(), 'model')                            # module missing: same reply
        self.assertEqual(handler.sent, (200, {'answer': 'ok'}))


if __name__ == '__main__':
    unittest.main()
