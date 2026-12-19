# Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5) · NEW: Like / Dislike under the ordinary Oracle's answers, kept per person (server/oracle_feedback.py, switch oracle_feedback)
"""Rules of the per-person like / dislike (no database), its wiring into the server and the page, and the route on the real
Handler (harness of test_accounts_server). The database part is in test_oracle_feedback_pg.py."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
import oracle_feedback as fb

TOKEN = 't' * 32
BODY = dict(question='Where does meaty flavor come from?', answer='Mostly the Maillard reaction [1].',
            sources=[dict(id=12, title='Maillard reaction in meat flavour'), dict(id='x9', name='Lipid oxidation')], conversation_id='chat-1')


def press(store, choice, key='u:7', **extra):
    return fb.press(dict(BODY, choice=choice, **extra), key, store)


class PressRules(unittest.TestCase):
    def setUp(self):
        self.store = fb.MemoryStore()

    def test_a_like_is_stored_with_the_question_the_answer_and_the_sources_under_the_person(self):
        status, reply = press(self.store, 'up')
        self.assertEqual((status, reply['ok'], reply['rating']), (200, True, 'up'))
        item = self.store.items[reply['item_id']]
        self.assertEqual((item['tester_key'], item['oracle'], item['rating'], item['conversation_id']), ('u:7', 'classic', 'up', 'chat-1'))
        self.assertEqual((item['question'], item['answer']), (BODY['question'], BODY['answer']))
        self.assertEqual(item['sources'], [dict(id='12', title='Maillard reaction in meat flavour'), dict(id='x9', title='Lipid oxidation')])
        self.assertEqual(self.store.presses, [dict(item_id=reply['item_id'], tester_key='u:7', oracle='classic', action='up')])

    def test_switching_and_taking_back_keep_one_item_and_every_press(self):
        first = press(self.store, 'up')[1]
        second = press(self.store, 'down', item_id=first['item_id'])[1]
        third = press(self.store, 'clear', item_id=first['item_id'])[1]
        fourth = press(self.store, 'up', item_id=first['item_id'])[1]
        self.assertEqual({first['item_id'], second['item_id'], third['item_id'], fourth['item_id']}, {first['item_id']})
        self.assertEqual(len(self.store.items), 1)
        self.assertEqual([r['rating'] for r in (first, second, third, fourth)], ['up', 'down', None, 'up'])
        self.assertEqual([p['action'] for p in self.store.presses], ['up', 'down', 'clear', 'up'])
        self.assertEqual(self.store.items[first['item_id']]['rating'], 'up')

    def test_nobody_can_change_someone_elses_item(self):
        mine = press(self.store, 'up')[1]['item_id']
        theirs = press(self.store, 'down', key='u:8', item_id=mine)[1]['item_id']       # their press makes THEIR item, not mine
        self.assertNotEqual(theirs, mine)
        self.assertEqual(self.store.items[mine]['rating'], 'up')
        self.assertEqual(self.store.items[theirs]['tester_key'], 'u:8')
        self.assertEqual(press(self.store, 'clear', key='u:9', item_id=mine)[1], dict(ok=True, item_id=None, rating=None))
        self.assertEqual(self.store.items[mine]['rating'], 'up')                         # and a stranger's take-back did nothing

    def test_a_take_back_with_nothing_to_take_back_is_quietly_fine_and_logs_nothing(self):
        self.assertEqual(fb.press(dict(choice='clear'), 'u:7', self.store), (200, dict(ok=True, item_id=None, rating=None)))
        self.assertEqual((self.store.items, self.store.presses), ({}, []))

    def test_bad_requests_are_refused_and_write_nothing(self):
        for body in (dict(BODY, choice='love'), dict(BODY, choice=None), dict(BODY, choice='up', oracle='lightrag'),
                     dict(BODY, choice='up', answer='  '), dict(BODY, choice='up', question=''), {}):
            self.assertEqual(fb.press(body, 'u:7', self.store)[0], 400, body)
        self.assertEqual((self.store.items, self.store.presses), ({}, []))

    def test_text_is_clipped_and_odd_ids_are_ignored(self):
        status, reply = fb.press(dict(BODY, choice='up', question='q' * 5000, answer='a' * 50000, item_id='not-a-uuid', conversation_id='bad id!',
                                      sources=[dict(id=i, title='t' * 900) for i in range(40)] + ['junk', None]), 'u:7', self.store)
        item = self.store.items[reply['item_id']]
        self.assertEqual((status, len(item['question']), len(item['answer']), len(item['sources']), len(item['sources'][0]['title'])),
                         (200, fb.MAX_QUESTION, fb.MAX_ANSWER, fb.MAX_SOURCES, 300))
        self.assertIsNone(item['conversation_id'])

    def test_expired_items_go_with_their_presses(self):
        item = press(self.store, 'up')[1]['item_id']
        press(self.store, 'up', key='u:8')
        self.store.items[item]['expires_at'] = 0
        self.assertEqual(self.store.purge(), 1)
        self.assertEqual(len(self.store.items), 1)
        self.assertEqual({p['tester_key'] for p in self.store.presses}, {'u:8'})

    def test_retention_is_90_days_and_can_be_set_but_not_to_nonsense(self):
        self.assertEqual(fb.retention_days({}), 90)
        self.assertEqual(fb.retention_days({'ORACLE_FEEDBACK_RETENTION_DAYS': '30'}), 30)
        self.assertEqual(fb.retention_days({'ORACLE_FEEDBACK_RETENTION_DAYS': 'soon'}), 90)
        self.assertEqual(fb.retention_days({'ORACLE_FEEDBACK_RETENTION_DAYS': '0'}), 1)

    def test_the_clean_up_runs_at_most_once_an_hour_and_never_breaks_a_press(self):
        class Broken:
            calls = 0
            def purge(self):
                Broken.calls += 1
                raise RuntimeError('database asleep')
        fb._purge_state['at'] = 0.0
        fb.purge_now_and_then(Broken(), now=10_000.0)
        fb.purge_now_and_then(Broken(), now=10_100.0)
        fb.purge_now_and_then(Broken(), now=10_000.0 + fb.PURGE_EVERY + 1)
        self.assertEqual(Broken.calls, 2)


class WhoIsPressing(unittest.TestCase):
    def test_a_signed_in_person_is_their_account_and_a_visitor_is_a_hash_of_the_browser_token(self):
        self.assertEqual(fb.tester_key({'id': 7}, 'ignored'), 'u:7')
        self.assertEqual(fb.tester_key({'id': 7}, ''), 'u:7')
        key = fb.tester_key(None, TOKEN)
        self.assertRegex(key, r'^s:[0-9a-f]{40}$')
        self.assertNotIn(TOKEN, key)
        self.assertEqual(fb.tester_key(None, 'short'), '')
        self.assertEqual(fb.tester_key(None, ''), '')

    def test_it_is_the_key_of_the_blind_test_so_one_person_has_one_key(self):
        import oracle_ab
        for person, token in (({'id': 3}, TOKEN), (None, TOKEN), (None, 'x' * 40)):
            self.assertEqual(fb.tester_key(person, token), oracle_ab.tester_key(person, token))


class Wiring(unittest.TestCase):
    def test_the_switch_is_registered_off_in_production(self):
        flag = json.loads((ROOT / 'Release Center' / 'features.json').read_text(encoding='utf-8'))['flags']['oracle_feedback']
        self.assertEqual((flag['prod'], flag['module']), (False, 'oracle'))
        for part in ('label', 'description', 'kind', 'added', 'status', 'where', 'note', 'dev'):
            self.assertIn(part, flag)

    def test_the_route_is_behind_the_switch_and_the_reply_is_never_cached(self):
        src = (ROOT / 'server' / 'meatcode_server.py').read_text(encoding='utf-8')
        self.assertIn('if oracle_feedback is None or not _flag_on("oracle_feedback"):', src)
        self.assertIn('oracle_feedback.handle(self, path.rsplit("/", 1)[-1], dict(person=person))', src)
        self.assertIn('"/api/oracle-feedback/")):', src)

    def test_the_site_password_is_checked_before_the_route(self):
        src = (ROOT / 'server' / 'meatcode_server.py').read_text(encoding='utf-8')
        route = src.index('if path.startswith("/api/oracle-feedback/"):')
        guard = src.rindex('if not self._authorized():', 0, route)
        self.assertGreater(guard, src.rindex('def do_POST', 0, route))               # inside do_POST, in front of the route

    def test_the_page_attaches_the_buttons_to_a_new_answer_and_to_a_reopened_chat_and_leaves_the_blind_test_alone(self):
        page = (ROOT / 'app' / 'meatcode_mockup.html').read_text(encoding='utf-8')
        self.assertEqual(page.count('/app/assets/oracle-feedback.js'), 1)
        self.assertEqual(page.count('/app/assets/oracle-feedback.css'), 1)
        self.assertEqual(page.count('window.MCOracleFeedback.attach('), 2)       # finalizeAnswer and mcRenderConversation
        self.assertIn("abTurnRec.ab = 1", page)                                    # blind-test turns carry no ordinary-Oracle buttons

    def test_a_reopened_chat_keeps_the_rating_and_its_row_id(self):
        """mcLoadOracleChats rebuilds every saved turn from a fixed field list. The rating (fb), the id of its row in the
        person's log (fb_id) and the blind-test mark (ab) must survive it, or a reopened chat shows nothing lit and the next press
        files a second item. Runs the page's own loader in node (skipped without node)."""
        import shutil, subprocess, tempfile
        if not shutil.which('node'):
            self.skipTest('node is not installed')
        page = (ROOT / 'app' / 'assets' / '..' / 'meatcode_mockup.html').read_text(encoding='utf-8')

        def grab(name):
            start = page.index('function %s(' % name)
            return page[start:page.index('\n}\n', start) + 3]
        funcs = '\n'.join(grab(n) for n in ('mcOracleRecent', 'mcCapOracleChats', 'mcLoadOracleChats', 'mcCleanOracleSources'))
        item = '0f8fad5b-d9cb-469f-a165-70867728950e'
        script = funcs + """
var MC_ORACLE_MAX = 50, MC_ORACLE_ANS_MAX = 20000, MC_ORACLE_TURN_MAX = 30;
function mcClaimLegacyOracleChats() {} function mcOracleKey() { return 'k'; } function mcSeedOracleChats() { return []; }
function mcOracleId() { return 'x'; }
var store = { k: JSON.stringify([{ id: 'c1', q: 'Q', ts: 1, turns: [
  { q: 'Q', a: 'A', sources: [{ id: 3, title: 'T' }], fb: 'down', fb_id: '%s', ab: 1 },
  { q: 'Q2', a: 'A2', fb: 'sideways', fb_id: 'not-a-uuid; drop table' },
  { q: 'Q3', a: 'A3' }] }]) };
var localStorage = { getItem: function (k) { return store[k] || null; } };
var out = mcLoadOracleChats()[0].turns;
process.stdout.write(JSON.stringify(out));
""" % item
        with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False) as handle:
            handle.write(script)
        run = subprocess.run(['node', handle.name], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        turns = json.loads(run.stdout)
        self.assertEqual((turns[0].get('fb'), turns[0].get('fb_id'), turns[0].get('ab')), ('down', item, 1))
        self.assertEqual(turns[0]['sources'][0]['title'], 'T')
        self.assertNotIn('fb', turns[1]); self.assertNotIn('fb_id', turns[1])        # junk is dropped, not carried into the log
        self.assertNotIn('fb', turns[2]); self.assertNotIn('ab', turns[2])

    def test_the_script_rules(self):
        js = (ROOT / 'app' / 'assets' / 'oracle-feedback.js').read_text(encoding='utf-8')
        self.assertIn("record.ab) return null", js)
        self.assertIn("pressed.dataset.choice === record.fb ? 'clear'", js)          # the lit button again takes it back
        self.assertLess(js.index('record.fb = choice'), js.index('paint();', js.index('record.fb = choice')))   # lit only after the save
        self.assertLess(js.index("send({"), js.index('record.fb = choice'))
        self.assertIn("'Not saved. Press again to retry.'", js)
        self.assertIn("'Like this answer'", js); self.assertIn("'Dislike this answer'", js)
        self.assertNotIn('useful', js.lower())
        self.assertIn("X-AB-Session", js)
        css = (ROOT / 'app' / 'assets' / 'oracle-feedback.css').read_text(encoding='utf-8')
        self.assertIn('.ofb-row { display: none;', css)
        self.assertIn('body.ff-oracle_feedback .ofb-row { display: flex;', css)      # hidden unless the switch is on
        import shutil, subprocess
        if shutil.which('node'):
            self.assertEqual(subprocess.run(['node', '--check', str(ROOT / 'app' / 'assets' / 'oracle-feedback.js')], capture_output=True).returncode, 0)

    def test_migration_matches_the_store(self):
        sql = (ROOT / 'db' / 'migrations' / '0051_oracle_feedback.sql').read_text(encoding='utf-8')
        for part in ('CREATE SCHEMA IF NOT EXISTS oracle_feedback', 'CREATE TABLE IF NOT EXISTS oracle_feedback.item',
                     'CREATE TABLE IF NOT EXISTS oracle_feedback.press', "CHECK (action IN ('up', 'down', 'clear'))",
                     'REFERENCES oracle_feedback.item(item_id) ON DELETE CASCADE', 'expires_at'):
            self.assertIn(part, sql)
        self.assertNotIn('DROP ', sql.upper())
        store = (ROOT / 'server' / 'oracle_feedback.py').read_text(encoding='utf-8')
        for part in ('INSERT INTO oracle_feedback.item', 'INSERT INTO oracle_feedback.press', 'DELETE FROM oracle_feedback.item WHERE expires_at < now()'):
            self.assertIn(part, store)


class OverTheRealServer(unittest.TestCase):
    """The route on the real Handler, with the in-memory store."""
    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_accounts_server as base
        self.base, self.server = base, base.server
        base.AccountsServerTests.setUp(self)
        self.switch, self.person = {'on': True}, {'who': None}
        self.memory = fb.MemoryStore()
        fb._purge_state['at'] = 0.0
        for p in (patch.object(self.server, '_flag_on', lambda key: key == 'oracle_feedback' and self.switch['on']),
                  patch.object(self.server, '_accounts_on', lambda: False),
                  patch.object(self.server.Handler, '_session_user', lambda handler: self.person['who'], create=True),
                  patch.object(fb, 'store', lambda environ=None: self.memory)):
            p.start(); self.addCleanup(p.stop)

    def post(self, action, body=None, token=TOKEN, auth=True):
        headers = dict(self.base.BASIC if auth else {}, **({'X-AB-Session': token} if token else {}))
        return self.base.AccountsServerTests.call(self, 'POST', '/api/oracle-feedback/' + action, body or {}, headers)[:2]

    def test_switch_off_is_404(self):
        self.switch['on'] = False
        self.assertEqual(self.post('press', dict(BODY, choice='up')), (404, {'error': 'not found'}))
        self.assertEqual(self.memory.items, {})

    def test_a_visitor_presses_and_it_is_filed_under_their_browser(self):
        self.assertEqual(self.post('press', dict(BODY, choice='up'), token='')[0], 400)             # no session at all
        status, reply = self.post('press', dict(BODY, choice='up'))
        self.assertEqual((status, reply['rating']), (200, 'up'))
        item = self.memory.items[reply['item_id']]
        self.assertEqual(item['tester_key'], fb.tester_key(None, TOKEN))
        self.assertEqual(self.post('press', dict(BODY, choice='down', item_id=reply['item_id']))[1]['rating'], 'down')
        self.assertEqual(self.post('press', dict(BODY, choice='up', item_id=reply['item_id']), token='z' * 32)[1]['item_id'] != reply['item_id'], True)   # another browser: its own item
        self.assertEqual([p['action'] for p in self.memory.presses], ['up', 'down', 'up'])

    def test_a_signed_in_person_is_filed_under_their_account_whatever_the_browser_says(self):
        self.person['who'] = {'id': 41, 'email': 'someone@example.invalid'}
        status, reply = self.post('press', dict(BODY, choice='down', tester_key='u:1', person={'id': 1}), token='')
        self.assertEqual(status, 200)
        self.assertEqual(self.memory.items[reply['item_id']]['tester_key'], 'u:41')
        self.assertEqual({p['tester_key'] for p in self.memory.presses}, {'u:41'})

    def test_bad_input_is_refused(self):
        self.assertEqual(self.post('press', dict(BODY, choice='sideways'))[0], 400)
        self.assertEqual(self.post('nothing', dict(BODY, choice='up'))[0], 404)

    def test_a_broken_database_is_a_503_and_not_a_crash(self):
        class Down:
            def press(self, *a):
                raise RuntimeError('database asleep')
        self.memory = Down()
        status, reply = self.post('press', dict(BODY, choice='up'))
        self.assertEqual((status, reply), (503, {'error': 'Rating is not available right now.'}))


if __name__ == '__main__':
    unittest.main()
