# Last updated: 2026-12-12 UTC · Claude (Fable 5.2) · blind test of the two Oracles: rules of server/oracle_ab.py and the page hooks
"""No network, no database, no model: fake engines and the in-memory store."""
import json
import random
import sys
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
import oracle_ab as ab

KEY = ab.tester_key(None, 'a' * 32)


def answer(engine, text=None):
    return ab.shaped(engine, text or ('Answer from ' + engine + '[1].'), 'Detail.', lambda token: [dict(key='k', title='Paper')])


def engines(corpus=None, graph=None, calls=None):
    def make(name, behaviour):
        def run():
            if calls is not None:
                calls.append(name)
            if isinstance(behaviour, Exception):
                raise behaviour
            if callable(behaviour):
                return behaviour()
            return answer(name)
        return run
    return dict(corpus=make('corpus', corpus), graph=make('graph', graph))


def wait_for(check, seconds=3.0):
    end = time.time() + seconds
    while time.time() < end and not check():
        time.sleep(0.01)
    return check()


class Rules(unittest.TestCase):
    def setUp(self):
        self.store = ab.MemoryStore()
        self.store.tester(KEY)
        self.store.consent(KEY, ab.CONSENT_VERSION)
        self.env = {'APP_ENV': 'dev'}

    def ask(self, question='Why does ribose brown faster than glucose?', **kw):
        return ab.ask({'question': question}, KEY, kw.pop('engines', engines()), self.store, environ=self.env,
                      rng=kw.pop('rng', random.Random(1)))

    def test_nothing_is_asked_before_agreement(self):
        other, calls = ab.tester_key(None, 'b' * 32), []
        status, reply = ab.ask({'question': 'q'}, other, engines(calls=calls), self.store, environ=self.env)
        self.assertEqual((status, reply), (403, {'error': 'consent_required'}))
        self.assertEqual(calls, [])

    def test_two_single_answers_then_a_pair(self):
        modes = []
        for _ in range(6):
            status, reply = self.ask()
            self.assertEqual(status, 200)
            modes.append(reply['mode'])
            if reply['mode'] == 'paired':                   # no vote: the visible engine stays
                self.assertEqual([a['slot'] for a in reply['answers']], ['A', 'B'])
        self.assertEqual(modes, ['single', 'single', 'paired', 'single', 'single', 'paired'])

    def test_first_answers_come_from_the_corpus_and_both_engines_always_run(self):
        calls = []
        status, reply = self.ask(engines=engines(calls=calls))
        self.assertEqual(reply['answers'][0]['short'], 'Answer from corpus[1].')
        self.assertTrue(wait_for(lambda: sorted(calls) == ['corpus', 'graph']))
        turn = self.store.turns[reply['turn_id']]
        self.assertTrue(wait_for(lambda: set(turn['answers']) == {'corpus', 'graph'}))     # the hidden answer is stored too
        self.assertTrue(turn['answers']['graph']['ok'])
        self.assertEqual((turn['mode'], turn['shown']), ('single', ['corpus']))

    def test_single_answer_does_not_wait_for_the_hidden_engine(self):
        release = threading.Event()
        def slow():
            release.wait(5)
            return answer('graph')
        started = time.time()
        status, reply = self.ask(engines=engines(graph=slow))
        self.assertLess(time.time() - started, 2)
        self.assertEqual(reply['mode'], 'single')
        release.set()
        self.assertTrue(wait_for(lambda: 'graph' in self.store.turns[reply['turn_id']]['answers']))

    def test_the_reply_never_names_an_engine(self):
        for _ in range(3):
            status, reply = self.ask()
            text = json.dumps(reply).lower()
            self.assertNotIn('"engine"', text)
            self.assertNotIn('graph', text.replace('answer from graph', ''))
            self.assertNotIn('"extra"', text)
            self.assertEqual(sorted(reply), ['answers', 'mode', 'turn_id'])
            self.assertTrue(all(sorted(a) == ['detail', 'short', 'slot', 'sources'] for a in reply['answers']))

    def pair(self, rng=None):
        self.ask(); self.ask()
        status, reply = self.ask(rng=rng or random.Random(1))
        self.assertEqual(reply['mode'], 'paired')
        return reply

    def test_preferring_the_other_engine_makes_it_the_visible_one(self):
        reply = self.pair()
        turn = self.store.turns[reply['turn_id']]
        slot = 'A' if turn['slot_a'] == 'graph' else 'B'
        self.assertEqual(ab.vote({'turn_id': reply['turn_id'], 'choice': slot, 'reasons': ['clearer', 'nonsense'],
                                  'comment': ' better units ', 'decision_ms': 4200}, KEY, self.store), (200, {'ok': True}))
        saved = self.store.votes[reply['turn_id']]
        self.assertEqual((saved['chosen_engine'], saved['reasons'], saved['comment'], saved['decision_ms']),
                         ('graph', ['clearer'], 'better units', 4200))
        status, nxt = self.ask()
        self.assertEqual((nxt['mode'], nxt['answers'][0]['short']), ('single', 'Answer from graph[1].'))

    def test_tie_both_bad_and_skip_leave_the_visible_engine(self):
        for choice in ('tie', 'both_bad', 'skip'):
            reply = self.pair()
            self.assertEqual(ab.vote({'turn_id': reply['turn_id'], 'choice': choice}, KEY, self.store)[0], 200)
            self.assertEqual(self.store.testers[KEY]['visible_engine'], 'corpus')
            self.assertIsNone(self.store.votes[reply['turn_id']]['chosen_engine'])

    def test_position_is_random_and_the_mapping_is_kept(self):
        seen = set()
        for seed in range(12):
            self.setUp()
            reply = self.pair(random.Random(seed))
            turn = self.store.turns[reply['turn_id']]
            self.assertEqual({turn['slot_a'], turn['slot_b']}, {'corpus', 'graph'})
            self.assertEqual(reply['answers'][0]['short'], 'Answer from %s[1].' % turn['slot_a'])
            seen.add(turn['slot_a'])
        self.assertEqual(seen, {'corpus', 'graph'})

    def test_votes_are_checked(self):
        status, single = self.ask()
        self.assertEqual(ab.vote({'turn_id': single['turn_id'], 'choice': 'A'}, KEY, self.store)[0], 400)   # a thumb only
        self.assertEqual(ab.vote({'turn_id': single['turn_id'], 'choice': 'down'}, KEY, self.store)[0], 200)
        self.assertEqual(ab.vote({'turn_id': single['turn_id'], 'choice': 'up'}, 's:someone-else', self.store)[0], 404)
        self.assertEqual(ab.vote({'turn_id': 'not-an-id', 'choice': 'up'}, KEY, self.store)[0], 400)
        self.assertEqual(self.store.testers[KEY]['visible_engine'], 'corpus')

    def test_one_engine_down_still_answers_and_the_pair_stays_due(self):
        status, reply = self.ask(engines=engines(corpus=RuntimeError('database asleep')))
        self.assertEqual((status, reply['mode'], reply['answers'][0]['short']), (200, 'single', 'Answer from graph[1].'))
        self.ask()
        status, reply = self.ask(engines=engines(graph=RuntimeError('graph down')))        # the third question: a pair is due
        self.assertEqual((reply['mode'], len(reply['answers'])), ('single', 1))
        status, reply = self.ask()
        self.assertEqual(reply['mode'], 'paired')
        status, reply = self.ask(engines=engines(corpus=ValueError('x'), graph=ValueError('y')))
        self.assertEqual(status, 503)

    def test_question_limits(self):
        self.assertEqual(self.ask(question='   ')[0], 400)
        self.assertEqual(self.ask(question='x' * 2001)[0], 400)


class OneFormat(unittest.TestCase):
    def test_paper_numbers_become_1_2_3_in_order_of_use(self):
        rows = [dict(id=812, title='Ribose and cysteine', journal='Food Chem', year=2019, doi='10.1/x', url=None),
                dict(id=45, title='Thiamine', journal=None, year=2021, doi=None, url='https://example.org/t')]
        short, detail, sources = ab.renumber('Thiamine matters [45]. Ribose too [812][999].', 'Again [45, 812].', ab.corpus_resolver(rows))
        self.assertEqual(short, 'Thiamine matters[1]. Ribose too[2].')
        self.assertEqual(detail, 'Again[1][2].')
        self.assertEqual(sources, [dict(n=1, title='Thiamine', meta='2021', url='https://example.org/t'),
                                   dict(n=2, title='Ribose and cysteine', meta='Food Chem · 2019', url='https://doi.org/10.1/x')])

    def test_graph_record_names_stay_as_words_and_get_numbered_papers(self):
        nodes = [dict(id='Methional', name='Methional', papers=['zhang_2020_beef_aroma.pdf']),
                 dict(id='2-Methyl-3-Furanthiol', name='2-Methyl-3-Furanthiol', papers=['zhang_2020_beef_aroma.pdf', '275.tei.xml']),
                 dict(id='Hexanal', name='Hexanal', papers=['Meat Flavour - NAMQ2 - searchable.pdf.tei.xml']),
                 dict(id='Cysteine', name='Cysteine', papers=[])]
        asked = []
        def lookup(ids):
            asked.append(ids)
            return [dict(id='275', title='Protein-flavor interactions', journal='CRFSFS', year=2025, doi='10.1/y', url=None)]
        short, detail, sources = ab.renumber(
            'The beany note is driven by [Hexanal] (see [hexanal]), notably [Hexanal]. LAB lowers it [Fermentation-Soy Protein, Beany Flavor-Fermentation]. '
            'MFT gives the meaty note of cooked meat [2-Methyl-3-Furanthiol], [Methional]. It forms from [Cysteine] on heating.',
            'Unknown mark [Not A Record]. The [Beyond Burger] and [Impossible Burger] records agree, and [Soy Leghemoglobin] is added.', ab.graph_resolver(nodes, lookup), keep_names=True)
        self.assertEqual(short, 'The beany note is driven by Hexanal[1] (see[1]), notably[1]. LAB lowers it. '
                                'MFT gives the meaty note of cooked meat[2][3],[2]. It forms from Cysteine on heating.')
        self.assertEqual(detail, 'Unknown mark. The Beyond Burger and Impossible Burger records agree, and Soy Leghemoglobin is added.')
        self.assertEqual(sources, [dict(n=1, title='Meat Flavour - NAMQ2', meta='', url=''),
                                   dict(n=2, title='zhang 2020 beef aroma', meta='', url=''),
                                   dict(n=3, title='Protein-flavor interactions', meta='CRFSFS · 2025', url='https://doi.org/10.1/y')])
        self.assertEqual(ab.paper_title('doi-19983a151ad3a0548555.tei.xml'), 'Paper without a stored title (ref 19983a15)')
        self.assertEqual(asked, [['275']])
        self.assertNotIn('[Hexanal]', short)

    def test_tester_identity(self):
        self.assertEqual(ab.tester_key({'id': 7}, ''), 'u:7')
        self.assertEqual(ab.tester_key(None, 'short'), '')
        key = ab.tester_key(None, 'f' * 48)
        self.assertTrue(key.startswith('s:') and 'f' * 20 not in key)
        self.assertEqual(ab.clean_code('ab-12'), 'ab-12')
        self.assertIsNone(ab.clean_code('<script>'))


class Wiring(unittest.TestCase):
    def test_switch_is_registered_and_off_in_production(self):
        flags = json.loads((ROOT / 'Release Center' / 'features.json').read_text(encoding='utf-8'))
        entry = next(v['oracle_ab'] for v in [flags] + [x for x in flags.values() if isinstance(x, dict)] if 'oracle_ab' in v)
        self.assertIs(entry['prod'], False)

    def test_route_is_behind_the_switch(self):
        source = (ROOT / 'server' / 'meatcode_server.py').read_text(encoding='utf-8')
        block = source[source.index('if path.startswith("/api/oracle-ab/")'):][:400]
        self.assertIn('_flag_on("oracle_ab")', block)
        self.assertIn('404', block)
        self.assertLess(source.index('if not self._authorized():\n            return self._deny()\n        if path == "/api/oracle/uploads"'),
                        source.index('if path.startswith("/api/oracle-ab/")'))

    def test_page_hooks(self):
        page = (ROOT / 'app' / 'meatcode_mockup.html').read_text(encoding='utf-8')
        self.assertIn('/app/assets/oracle-ab.js', page)
        self.assertIn('/app/assets/oracle-ab.css', page)
        ask = page[page.index('function askOracle()'):page.index('function streamSSE(')]
        self.assertLess(ask.index('MCOracleAB.needsWelcome()'), ask.index('mcRecordOracleQuestion(q)'))    # nothing is filed before agreement
        self.assertLess(ask.index('MCOracleAB.active()'), ask.index("fetch(API_BASE + '/api/ask'"))

    def test_page_script_cannot_name_an_engine(self):
        script = (ROOT / 'app' / 'assets' / 'oracle-ab.js').read_text(encoding='utf-8')
        code = '\n'.join(line for line in script.split('\n') if not line.strip().startswith(('/*', '*', '//', '-')))
        for word in ('corpus', 'knowledge graph', 'lightrag', 'classic'):
            self.assertNotIn(word, code.lower())
        self.assertIn("ff-oracle_ab", script)
        self.assertIn("el.addEventListener('click'", script)             # a pair is voted by clicking the answer itself
        self.assertNotIn('data-choice="A"', script)
        self.assertIn('function notePopup(', script)
        self.assertIn('Which answer do you prefer?', script)               # the banner asks and explains, without buttons
        self.assertNotIn('data-choice="tie"', script)
        css = (ROOT / 'app' / 'assets' / 'oracle-ab.css').read_text(encoding='utf-8')
        self.assertIn('body.ff-oracle_ab:not(.ab-declined) [data-mod-chip="graphoracle"]', css)

    def test_migration_matches_the_store(self):
        sql = (ROOT / 'db' / 'migrations' / '0046_oracle_ab.sql').read_text(encoding='utf-8')
        for table in ('oracle_ab.tester', 'oracle_ab.turn', 'oracle_ab.answer', 'oracle_ab.vote'):
            self.assertIn('CREATE TABLE IF NOT EXISTS ' + table, sql)
        self.assertNotIn('DROP ', sql.upper())


class OverTheRealServer(unittest.TestCase):
    """The route on the real Handler (harness of test_accounts_server), with fake engines and the in-memory store."""
    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_accounts_server as base
        from unittest.mock import patch
        self.base, self.server = base, base.server
        base.AccountsServerTests.setUp(self)
        self.switch = {'on': True}
        self.memory = ab.MemoryStore()
        fake = lambda name: (lambda *a, **k: (lambda: answer(name)))
        for p in (patch.object(self.server, '_flag_on', lambda key: key == 'oracle_ab' and self.switch['on']),
                  patch.object(self.server, '_accounts_on', lambda: False),
                  patch.object(ab, 'store', lambda environ=None: self.memory),
                  patch.object(ab, 'corpus_engine', fake('corpus')), patch.object(ab, 'graph_engine', fake('graph'))):
            p.start(); self.addCleanup(p.stop)

    def post(self, action, body=None, token='t' * 32, auth=True):
        headers = dict(self.base.BASIC if auth else {}, **({'X-AB-Session': token} if token else {}))
        return self.base.AccountsServerTests.call(self, 'POST', '/api/oracle-ab/' + action, body or {}, headers)[:2]

    def test_switch_off_is_404(self):                    # the site password check in front of it: Wiring.test_route_is_behind_the_switch
        self.switch['on'] = False
        self.assertEqual(self.post('state'), (404, {'error': 'not found'}))

    def test_a_round_through_http(self):
        self.assertEqual(self.post('state', token='')[0], 400)                      # no tester session
        status, state = self.post('state')
        self.assertEqual((status, state['consented'], state['consent_version']), (200, False, ab.CONSENT_VERSION))
        self.assertEqual(self.post('ask', {'question': 'Why?'}), (403, {'error': 'consent_required'}))
        self.assertEqual(self.post('consent', {'agree': True, 'version': 'old'})[0], 400)
        self.assertEqual(self.post('consent', {'agree': True, 'version': ab.CONSENT_VERSION}), (200, {'ok': True, 'consented': True}))
        self.assertTrue(self.post('state')[1]['consented'])
        modes = []
        for _ in range(3):
            status, reply = self.post('ask', {'question': 'Which precursors give a roasted note?', 'tester_code': 'lab-07'})
            self.assertEqual(status, 200)
            modes.append(reply['mode'])
        self.assertEqual(modes, ['single', 'single', 'paired'])
        self.assertNotIn('engine', json.dumps(reply))
        self.assertEqual(self.post('vote', {'turn_id': reply['turn_id'], 'choice': 'B', 'reasons': ['clearer']}), (200, {'ok': True}))
        turn = self.memory.turns[reply['turn_id']]
        self.assertEqual(self.memory.testers[turn['tester_key']]['visible_engine'], turn['slot_b'])
        self.assertEqual((turn['tester_code'], turn['environment']), ('lab-07', self.server.APP_ENV))
        self.assertEqual(self.post('vote', {'turn_id': reply['turn_id'], 'choice': 'A'}, token='z' * 32)[0], 404)   # another browser


class RealEngineCode(unittest.TestCase):
    """The two adapters against the engines' own code: the Graph Oracle on a small local graph, the classic Oracle's
    real grounding prompt. Only the model is a stand-in."""
    class Model:
        def __init__(self, text):
            self.text, self.calls = text, []
            self.messages = self
        def create(self, **kw):
            self.calls.append(kw)
            block = type('B', (), {'type': 'text', 'text': self.text})()
            return type('R', (), {'content': [block], 'stop_reason': 'end_turn'})()

    def test_graph_adapter_runs_the_real_graph_oracle(self):
        import os, tempfile
        from unittest.mock import patch
        import graph_oracle as g
        graphml = ('<graphml xmlns="http://graphml.graphdrawing.org/xmlns"><key id="d" attr.name="description"/>'
                   '<key id="s" attr.name="source_id"/><key id="f" attr.name="file_path"/><graph edgedefault="undirected">'
                   '<node id="ribose"><data key="d">Ribose is a pentose precursor</data><data key="s">c1</data><data key="f">mottram_1998.pdf</data></node>'
                   '<node id="furanthiol"><data key="d">2-methyl-3-furanthiol from ribose</data><data key="s">c1</data><data key="f">mottram_1998.pdf</data></node>'
                   '<edge id="e1" source="ribose" target="furanthiol"><data key="d">forms</data><data key="s">c1</data></edge></graph></graphml>')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'graph.graphml'
            path.write_text(graphml)
            env = {'KG_ORACLE_GRAPH_PATH': str(path), 'KG_ORACLE_STATE_DIR': str(Path(tmp) / 'state'),
                   'KG_ORACLE_URL': '', 'KG_ORACLE_LIGHTRAG_URL': ''}
            with patch.dict(os.environ, env):
                g.CACHE.clear()
                model = self.Model(json.dumps({'ingredient_question': True, 'focus': 'Precursors', 'stages': {'Precursors': ['ribose']},
                                               'relation_ids': [], 'title': 'Ribose', 'same_process': False,
                                               'answer': 'Ribose drives the meaty note [ribose]. Next step: test it.' + ab.DETAIL_MARKER + 'More [furanthiol].'}))
                out = ab.graph_engine('ribose precursor', model, 'model-x', g, ab.graph_owner('u:7'))()
        self.assertEqual(out['engine'], 'graph')
        self.assertEqual(out['short'], 'Ribose drives the meaty note[1]. Next step: test it.')
        self.assertEqual(out['detail'], 'More[1].')
        self.assertEqual([s['title'] for s in out['sources']], ['mottram 1998'])
        self.assertEqual(len(model.calls), 1)                         # straight to the answer: no guided question call
        self.assertTrue(model.calls[0]['messages'][0]['content'].startswith(ab.BLIND_WORDING))
        self.assertEqual(ab.renumber('Furans form on pan-frying [X],. See the study (doi-232963e2cc6324ad4cca) too.', '', lambda t: None, True)[0],
                         'Furans form on pan-frying. See the study too.')
        self.assertNotIn('ribose]', out['short'])

    def test_corpus_adapter_uses_the_real_grounding_prompt(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_accounts_server as base
        rows = [dict(id=812, title='Ribose and cysteine', journal='Food Chem', year=2019, doi='10.1/x', url=None,
                     abstract='Ribose reacts with cysteine.', main_claim=None)]
        model = self.Model('Use ribose with cysteine [812]. Next step: run a model reaction.\n' + ab.DETAIL_MARKER + '\nIt reacts faster [812].')
        out = ab.corpus_engine('Which sugar?', model, 'model-x', 900, lambda q: (rows, False), base.server._grounding_system_prompt)()
        self.assertEqual((out['short'], out['detail']), ('Use ribose with cysteine[1]. Next step: run a model reaction.', 'It reacts faster[1].'))
        self.assertEqual(out['sources'], [dict(n=1, title='Ribose and cysteine', meta='Food Chem · 2019', url='https://doi.org/10.1/x')])
        call = model.calls[0]
        self.assertEqual((call['model'], call['max_tokens']), ('model-x', 900))
        self.assertIn('[812]', call['system'])
        self.assertEqual(out['extra']['source_ids'], [812])


if __name__ == '__main__':
    unittest.main()
