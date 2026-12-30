# Last updated: 2026-12-29 UTC · Yochai (PM) with Claude (Opus 5.6) · NEW: usage and feedback dashboard: who may open it, what counts as unclassified, and (with a throw-away Postgres) saving labels, tasks and team marks
"""The last class needs USAGE_TEST_DATABASE_URL: a throw-away Postgres whose database name contains "test". It is skipped otherwise."""
import http.client
import json
import os
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
with patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'local-fixture-not-a-key', 'DATABASE_URL': '', 'APP_ENV': 'dev'}):
    import meatcode_server as server
import usage_dashboard as usage

PG = os.environ.get('USAGE_TEST_DATABASE_URL', '')


def empty():
    return {name: [] for name in usage.SETS}


class FakeModel:
    """Answers like the model: one tool call. `make(items)` builds the results."""
    def __init__(self, make):
        self.calls, self.messages = [], SimpleNamespace(create=self._create)
        self.make = make

    def _create(self, **kw):
        payload = json.loads(kw['messages'][0]['content'])
        self.calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(type='tool_use', input={'results': self.make(payload['items'])})])


class Pending(unittest.TestCase):
    def test_new_items_only(self):
        data = empty()
        data['turns_staging'] = [dict(item='a', question='how?'), dict(item='b', question='why?')]
        data['notes_staging'] = [dict(item='n-1', text='slow')]
        data['feedback_prod'] = [dict(item='f-1', text=None, rating='helpful')]
        labels = [dict(item='a', about='question')]
        self.assertEqual([(i['item'], i['type']) for i in usage.pending(data, labels)], [('b', 'question'), ('n-1', 'note')])

    def test_production_never_falls_back(self):
        self.assertEqual(usage.urls({}, 'main', 'accounts')['production'], '')

    def test_a_missing_database_is_named_not_fatal(self):
        data, missing = usage.read_sources({'staging': '', 'accounts': '', 'production': ''})
        self.assertEqual(sorted(missing), ['accounts', 'production', 'staging'])
        self.assertEqual(data, empty())

    def test_no_email_or_name_is_read(self):
        sql = ' '.join(q for group in usage.QUERIES.values() for q in group.values())
        self.assertNotIn('email', sql)
        self.assertNotIn('display_name', sql)


class Gate(unittest.TestCase):
    """Through the real Handler."""
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def call(self, method, path, admin, on=True, body=None):
        def handle(handler, *a):
            return handler._send_json({'ok': True})
        with patch.object(server, 'SITE_PASSWORD', ''), patch.object(server, '_flag_on', lambda k: on and k == 'usage_dashboard'), \
                patch.object(server.Handler, '_uploads_admin', lambda self: admin), patch.object(usage, 'handle', handle):
            c = http.client.HTTPConnection('127.0.0.1', self.httpd.server_port, timeout=10)
            c.request(method, path, body=body)
            r = c.getresponse()
            r.read()
            c.close()
            return r

    def test_administrator_only(self):
        self.assertEqual(self.call('GET', '/api/admin/usage/data', True).status, 200)
        self.assertEqual(self.call('GET', '/api/admin/usage/data', False).status, 404)
        self.assertEqual(self.call('POST', '/api/admin/usage/refresh', False, body='{}').status, 404)

    def test_switch_off_means_no_route(self):
        self.assertEqual(self.call('GET', '/api/admin/usage/data', True, on=False).status, 404)

    def test_never_cached(self):
        self.assertEqual(self.call('GET', '/api/admin/usage/data', True).getheader('Cache-Control'), 'no-store')

    def test_other_site_cannot_write(self):
        with patch.object(server, 'DATABASE_URL', 'x'), patch.object(server, 'SITE_PASSWORD', ''), \
                patch.object(server, '_flag_on', lambda k: k == 'usage_dashboard'), patch.object(server.Handler, '_uploads_admin', lambda self: True):
            c = http.client.HTTPConnection('127.0.0.1', self.httpd.server_port, timeout=10)
            c.request('POST', '/api/admin/usage/task', body='{}', headers={'Origin': 'https://evil.test', 'Content-Type': 'application/json'})
            r = c.getresponse()
            r.read()
            c.close()
            self.assertEqual(r.status, 403)


@unittest.skipUnless(PG and 'test' in PG.rsplit('/', 1)[-1], 'needs USAGE_TEST_DATABASE_URL')
class Storage(unittest.TestCase):
    def setUp(self):
        import psycopg2
        c = psycopg2.connect(PG)
        c.autocommit = True
        for _ in range(2):                                   # applying it twice must be harmless
            c.cursor().execute((ROOT / 'db/migrations/0055_usage_insights.sql').read_text())
        c.cursor().execute('TRUNCATE usage_insights.task, usage_insights.label, usage_insights.person, usage_insights.run')
        c.cursor().execute("INSERT INTO usage_insights.task (id, title, kind, priority) VALUES ('t01','Cite every claim','improvement',2)")
        c.close()
        self.data = empty()
        self.data['turns_staging'] = [dict(item='q1', question='why did you add an ingredient that is not on my list?')]
        self.data['notes_staging'] = [dict(item='n-1', text='slow'), dict(item='n-2', text='cite more')]

    @staticmethod
    def good(items):
        out = []
        for i in items:
            if i['text'] == 'cite more':
                out.append(dict(n=i['n'], topic=None, feedback=dict(kind='improvement', sentiment='negative', theme='sources', task='t01')))
            else:
                out.append(dict(n=i['n'], topic=None, feedback=dict(kind='bug', sentiment='negative', theme='speed', task='new',
                                                                     new_task=dict(title='Make answers faster', priority=1))))
        return out

    def test_labels_and_new_task_once(self):
        model = FakeModel(self.good)
        self.assertEqual(usage.classify(PG, self.data, model, 'm'), 3)
        got = usage.read_insights(PG)
        self.assertEqual([t['id'] for t in got['tasks']], ['t01', 't02'])          # the same new title makes one task
        self.assertEqual({(r['item'], r['about']): r['task'] for r in got['labels']},
                         {('q1', 'question'): None, ('q-q1', 'feedback'): 't02', ('n-1', 'feedback'): 't02', ('n-2', 'feedback'): 't01'})
        self.assertEqual(usage.classify(PG, self.data, model, 'm'), 0)             # nothing left, so no second call
        self.assertEqual(len(model.calls), 1)

    def test_bad_model_output_is_skipped_and_stays_pending(self):
        bad = FakeModel(lambda items: [
            dict(n=0, topic='nonsense', feedback=None),
            dict(n=1, topic=None, feedback=dict(kind='x', sentiment='y', theme='z', task=None)),
            dict(n=99, topic=None, feedback=None), 'text',
            dict(n=2, topic=None, feedback=dict(kind='bug', sentiment='negative', theme='speed', task='t999'))])
        self.assertEqual(usage.classify(PG, self.data, bad, 'm'), 2)
        got = usage.read_insights(PG)
        self.assertEqual({r['item']: r['task'] for r in got['labels']}, {'q1': None, 'n-2': None})
        self.assertEqual([i['item'] for i in usage.pending(self.data, got['labels'])], ['n-1'])

    def test_model_failure_is_recorded(self):
        def boom(items):
            raise RuntimeError('no credit')
        self.assertEqual(usage.classify(PG, self.data, FakeModel(boom), 'm'), 0)
        self.assertEqual(usage.read_insights(PG)['run']['error'], 'RuntimeError')

    def test_status_and_team(self):
        self.assertTrue(usage.set_task_status(PG, 't01', 'done'))
        self.assertFalse(usage.set_task_status(PG, 't01', 'drop table'))
        self.assertFalse(usage.set_task_status(PG, 't77', 'done'))
        self.assertTrue(usage.set_team(PG, 'u:3', True))
        self.assertTrue(usage.set_team(PG, 'u:3', False))
        self.assertFalse(usage.set_team(PG, 'p:?', True))
        self.assertEqual(usage.read_insights(PG)['people'], [dict(id='u:3', team=False)])


if __name__ == '__main__':
    unittest.main()
