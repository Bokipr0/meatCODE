# Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5) · NO CONSENT STEP: a tester who never agreed is answered and logged as NO_CONSENT_ASKED; no pop-up in the page or the styles. Prev: 2026-12-19 UTC · Claude (Sonnet 5.5) · LikeDislike: like / dislike buttons under a single answer, press log, take-back. Earlier today: 2026-12-19 UTC · Claude (Sonnet 5.5) · keyword help for a thin corpus search, graph papers named by a hashed DOI, votes say which Oracle they are about, phrasing words (see class KeywordHelp, GraphTitles, VoteEngine) · Prior 2026-12-17 · follow-ups: the standalone question, the chat's earlier turns, both engines get the same question, the corpus engine is told to use the papers it found
# Prev 2026-12-12 UTC · Claude (Fable 5.2) · blind test of the two Oracles: rules of server/oracle_ab.py and the page hooks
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

    def test_nobody_is_asked_to_agree_first_and_the_log_says_so(self):
        """Lior, 19 Dec 2026: the service does not depend on the user's consent. A tester who never agreed is answered, and the
        tester row records that no consent was asked; one who agreed to the earlier wording keeps that version."""
        other, calls = ab.tester_key(None, 'b' * 32), []
        status, reply = ab.ask({'question': 'q'}, other, engines(calls=calls), self.store, environ=self.env)
        self.assertEqual(status, 200)
        self.assertTrue(reply['answers'])
        self.assertEqual(self.store.testers[other]['consent_version'], ab.NO_CONSENT_ASKED)
        self.assertNotEqual(ab.NO_CONSENT_ASKED, ab.CONSENT_VERSION)
        self.assertTrue(calls)                                                          # the engines were really called
        ab.ask({'question': 'again'}, KEY, engines(), self.store, environ=self.env)     # KEY agreed to the old wording
        self.assertEqual(self.store.testers[KEY]['consent_version'], ab.CONSENT_VERSION)
        ab.ask({'question': 'once more'}, other, engines(), self.store, environ=self.env)
        self.assertEqual(self.store.testers[other]['consent_version'], ab.NO_CONSENT_ASKED)   # not overwritten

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


class FollowUps(unittest.TestCase):
    """A follow-up ("please elaborate") is read with the earlier turns of the same chat and becomes one standalone
    question. On staging (15 to 17 Dec 2026) both engines answered such messages with "there is no earlier question"."""
    class Model:
        def __init__(self, text=None, error=None):
            self.text, self.error, self.calls, self.messages = text, error, [], self
        def create(self, **kw):
            self.calls.append(kw)
            if self.error:
                raise self.error
            return type('R', (), {'content': [type('B', (), {'type': 'text', 'text': self.text})()]})()

    HISTORY = [dict(question='How to cook a burger?', answer='Grill at about 200 C to a core of 74 C.')]

    def test_without_earlier_turns_the_model_is_not_called(self):
        model = self.Model('anything')
        self.assertEqual(ab.standalone('please elaborate', [], model, 'm'), 'please elaborate')
        self.assertEqual(model.calls, [])

    def test_a_follow_up_is_rewritten_from_the_earlier_turns(self):
        model = self.Model('"How to cook a burger in more detail?"')
        self.assertEqual(ab.standalone('please elaborate', self.HISTORY, model, 'model-x'), 'How to cook a burger in more detail?')
        call = model.calls[0]
        self.assertEqual((call['model'], call['system']), ('model-x', ab.STANDALONE_RULES))
        self.assertIn('How to cook a burger?', call['messages'][0]['content'])
        self.assertIn('<new_message>\nplease elaborate\n</new_message>', call['messages'][0]['content'])

    def test_the_testers_own_words_stay_when_the_rewrite_is_not_usable(self):
        for model in (self.Model('SAME'), self.Model('same.'), self.Model(''), self.Model('Line one\nline two'),
                      self.Model('x' * 500), self.Model(error=RuntimeError('down'))):
            self.assertEqual(ab.standalone('What is hexanal?', self.HISTORY, model, 'm'), 'What is hexanal?')

    def test_earlier_turns_are_this_testers_and_this_chats_and_prefer_the_voted_answer(self):
        store, other = ab.MemoryStore(), ab.tester_key(None, 'c' * 32)
        for key in (KEY, other):
            store.tester(key)
            store.consent(key, ab.CONSENT_VERSION)
        env, ask = {'APP_ENV': 'dev', 'ORACLE_AB_PAIR_AFTER': '0'}, None
        def ask(key, question, chat, asked_as=None):
            status, reply = ab.ask({'question': question}, key, engines(), store, environ=env, rng=random.Random(1),
                                   conversation=chat, asked_as=asked_as)
            self.assertEqual((status, reply['mode']), (200, 'paired'))
            return reply['turn_id']
        first = ask(KEY, 'How to cook a burger?', 'oq-1')
        ask(KEY, 'Another chat', 'oq-2')
        ask(other, 'Another person', 'oq-1')
        self.assertEqual(store.history(KEY, 'oq-1'), [dict(question='How to cook a burger?', answer='Answer from %s[1].' % store.turns[first]['slot_a'])])
        ab.vote({'turn_id': first, 'choice': 'B'}, KEY, store)
        self.assertEqual(store.history(KEY, 'oq-1')[0]['answer'], 'Answer from %s[1].' % store.turns[first]['slot_b'])
        second = ask(KEY, 'please elaborate', 'oq-1', asked_as='How to cook a burger in more detail?')
        self.assertEqual((store.turns[second]['question'], store.turns[second]['asked_as'], store.turns[second]['conversation_id']),
                         ('please elaborate', 'How to cook a burger in more detail?', 'oq-1'))
        self.assertEqual([t['question'] for t in store.history(KEY, 'oq-1')], ['How to cook a burger?', 'How to cook a burger in more detail?'])
        self.assertIsNone(store.turns[ask(KEY, 'Same words', 'oq-3', asked_as='Same words')]['asked_as'])   # NULL = the tester's own words

    def test_chat_ids(self):
        self.assertEqual(ab.clean_conversation('oq-mj1x2-ab3de'), 'oq-mj1x2-ab3de')
        for bad in ('', None, 'a b', 'x' * 81, "x';--"):
            self.assertIsNone(ab.clean_conversation(bad))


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

    def test_an_answer_without_marks_lists_what_the_engine_built_it_on(self):
        papers = [dict(key='g:a.pdf', title='Paper A'), dict(key='g:a.pdf', title='Paper A'), dict(key='g:b.pdf', title='Paper B', url='https://x')]
        plain = ab.shaped('graph', 'Kosowska et al. (2017) rank the thiols. Next step: read it.', '', lambda t: None, keep_names=True, built_on=papers)
        self.assertEqual(plain['sources'], [dict(n=1, title='Paper A', meta='', url=''), dict(n=2, title='Paper B', meta='', url='https://x')])
        self.assertEqual(plain['extra']['sources_from'], 'map')
        cited = ab.shaped('graph', 'Thiols matter [x].', '', lambda t: [dict(key='g:c.pdf', title='Paper C')], keep_names=True, built_on=papers)
        self.assertEqual([x['title'] for x in cited['sources']], ['Paper C'])          # cited sources win; nothing is added
        self.assertNotIn('sources_from', cited['extra'])
        self.assertEqual(ab.shaped('graph', 'No map.', '', lambda t: None, built_on=[])['sources'], [])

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
        self.assertNotIn('needsWelcome', ask)                                  # no consent step: a question never waits for a pop-up
        self.assertNotIn('welcome(', ask)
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
        self.assertIn('body.ff-oracle_ab [data-mod-chip="graphoracle"]', css)
        self.assertNotIn('ab-welcome', css)                                    # no welcome / consent pop-up styles left
        self.assertNotIn('ab-welcome', script)
        self.assertNotIn("showModal", script.split('function notePopup(')[0])   # nothing modal opens on landing; only the vote note does
        self.assertNotIn("'consent'", script)
        self.assertNotIn('consent_required', script)

    def test_migration_matches_the_store(self):
        sql = (ROOT / 'db' / 'migrations' / '0046_oracle_ab.sql').read_text(encoding='utf-8')
        for table in ('oracle_ab.tester', 'oracle_ab.turn', 'oracle_ab.answer', 'oracle_ab.vote'):
            self.assertIn('CREATE TABLE IF NOT EXISTS ' + table, sql)
        self.assertNotIn('DROP ', sql.upper())
        later = (ROOT / 'db' / 'migrations' / '0048_oracle_ab_conversation.sql').read_text(encoding='utf-8')
        store = (ROOT / 'server' / 'oracle_ab.py').read_text(encoding='utf-8')
        for column in ('conversation_id', 'asked_as'):
            self.assertIn('ALTER TABLE oracle_ab.turn ADD COLUMN IF NOT EXISTS ' + column, later)
            self.assertIn(column, store[store.index('class PgStore'):store.index('_MEMORY = MemoryStore()')])
        self.assertNotIn('DROP ', later.upper())

    def test_the_page_names_the_chat_with_every_question(self):
        script = (ROOT / 'app' / 'assets' / 'oracle-ab.js').read_text(encoding='utf-8')
        self.assertIn('if (options.conversationId) body.conversation_id = String(options.conversationId);', script)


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
        self.assertEqual((status, state['consented'], state['consent_required']), (200, True, False))   # a cached old page must not open its pop-up
        self.assertEqual(self.post('consent', {'agree': True, 'version': 'old'})[0], 400)               # the old endpoint still refuses a wrong wording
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

    def test_a_follow_up_reaches_both_engines_as_the_same_standalone_question(self):
        from unittest.mock import patch
        got = []
        def record(name):
            def make(question, *a, **k):
                got.append((name, question))
                if name == 'corpus':
                    earlier.append(list(a[-1]))                   # the chat's earlier questions, for a follow-up only
                return lambda: answer(name)
            return make
        earlier = []
        rewrite = lambda question, history, llm, model: 'How to cook a burger in more detail?' if history else question
        with patch.object(ab, 'corpus_engine', record('corpus')), patch.object(ab, 'graph_engine', record('graph')), \
                patch.object(ab, 'standalone', rewrite):
            asked = [('How to cook a burger?', 'oq-1'), ('please elaborate', 'oq-1'), ('please elaborate', 'oq-2'), ('please elaborate', None)]
            turns = []
            for question, chat in asked:
                status, reply = self.post('ask', dict({'question': question}, **({'conversation_id': chat} if chat else {})))
                self.assertEqual(status, 200)
                turns.append(self.memory.turns[reply['turn_id']])
        expected = ['How to cook a burger?', 'How to cook a burger in more detail?', 'please elaborate', 'please elaborate']
        self.assertEqual(got, [(engine, question) for question in expected for engine in ('corpus', 'graph')])
        self.assertEqual([t['asked_as'] for t in turns], [None, 'How to cook a burger in more detail?', None, None])
        self.assertEqual([t['conversation_id'] for t in turns], ['oq-1', 'oq-1', 'oq-2', None])
        self.assertEqual(earlier, [[], ['How to cook a burger?'], [], []])


class RealEngineCode(unittest.TestCase):
    """The two adapters against the engines' own code: the Graph Oracle on a small local graph, the classic Oracle's
    real grounding prompt. Only the model is a stand-in."""
    class Model:
        def __init__(self, text, keywords='NONE'):
            self.text, self.keywords, self.calls, self.keyword_calls = text, keywords, [], []
            self.messages = self
        def create(self, **kw):
            if kw.get('system') == ab.KEYWORD_RULES:                  # the small keyword call, kept apart from the answer calls
                self.keyword_calls.append(kw)
                text = self.keywords
            else:
                self.calls.append(kw)
                text = self.text
            block = type('B', (), {'type': 'text', 'text': text})()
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
        self.assertIn('does not replace a bracket citation', ab.BLIND_WORDING)
        with tempfile.TemporaryDirectory() as tmp:                    # the same question, answered without any mark
            path = Path(tmp) / 'graph.graphml'
            path.write_text(graphml)
            with patch.dict(os.environ, {'KG_ORACLE_GRAPH_PATH': str(path), 'KG_ORACLE_STATE_DIR': str(Path(tmp) / 'state'),
                                         'KG_ORACLE_URL': '', 'KG_ORACLE_LIGHTRAG_URL': ''}):
                g.CACHE.clear()
                bare = self.Model(json.dumps({'ingredient_question': True, 'focus': 'Precursors', 'stages': {'Precursors': ['ribose']},
                                              'relation_ids': [], 'title': 'Ribose', 'same_process': False,
                                              'answer': 'Ribose drives the meaty note, as Mottram (1998) showed. Next step: test it.'}))
                out = ab.graph_engine('ribose precursor', bare, 'model-x', g, ab.graph_owner('u:8'))()
        self.assertEqual(([x['title'] for x in out['sources']], out['extra']['sources_from']), (['mottram 1998'], 'map'))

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
        self.assertTrue(call['system'].endswith(ab.USE_THE_SOURCES))        # papers were found: the answer is to be built on them
        empty = self.Model('General answer. Next step: test it.')
        ab.corpus_engine('Which sugar?', empty, 'model-x', 900, lambda q: ([], True), base.server._grounding_system_prompt)()
        self.assertNotIn(ab.USE_THE_SOURCES, empty.calls[0]['system'])      # no paper found: nothing to build on
        # A follow-up whose own wording finds nothing uses the papers of the chat's latest earlier question that finds some.
        asked, found = [], {'Which sugar browns fastest?': rows}
        def retrieve(question):
            asked.append(question)
            return found.get(question, []), False
        follow = self.Model('Ribose, because it is a pentose [812].')
        out = ab.corpus_engine('Why is ribose the fastest?', follow, 'model-x', 900, retrieve, base.server._grounding_system_prompt,
                               earlier=['An unrelated earlier question', 'Which sugar browns fastest?', 'Never reached'])()
        self.assertEqual(asked, ['Why is ribose the fastest?', 'An unrelated earlier question', 'Which sugar browns fastest?'])
        self.assertEqual((out['extra']['retrieved'], out['extra']['retrieved_with'], out['extra']['fallback'], len(out['sources'])),
                         (1, 'Which sugar browns fastest?', True, 1))
        self.assertIsNone(ab.corpus_engine('Which sugar browns fastest?', self.Model('Ribose [812].'), 'model-x', 900, retrieve,
                                           base.server._grounding_system_prompt, earlier=['x'])()['extra']['retrieved_with'])


class KeywordHelp(unittest.TestCase):
    """19 Dec 2026: a conversational question found no paper although the corpus holds papers on its subject."""
    class Model(RealEngineCode.Model):
        pass

    def rows(self, *ids):
        return [dict(id=i, title='Paper %d' % i, journal='J', year=2020, doi=None, url=None, abstract='a', main_claim=None) for i in ids]

    def test_a_thin_search_is_helped_by_keywords_and_keeps_its_own_papers_first(self):
        model = self.Model('x', keywords='pea protein, beany off-flavour, legume')
        seen = []
        def retrieve(question):
            seen.append(question)
            return (self.rows(1), False) if question == 'Why is my burger beany?' else (self.rows(1, 2, 3), True)
        rows, fallback, keywords = ab.add_found_by_keywords(self.rows(1), False, 'Why is my burger beany?', retrieve, model)
        self.assertEqual([r['id'] for r in rows], [1, 2, 3])                  # its own paper first, no duplicate
        self.assertEqual((fallback, keywords), (True, 'pea protein beany off-flavour legume'))
        self.assertEqual(seen, ['pea protein beany off-flavour legume'])
        self.assertEqual(model.keyword_calls[0]['model'], ab.KEYWORD_MODEL)
        self.assertIn('Why is my burger beany?', model.keyword_calls[0]['messages'][0]['content'])

    def test_a_search_that_found_enough_makes_no_model_call(self):
        model = self.Model('x', keywords='a, b')
        rows, fallback, keywords = ab.add_found_by_keywords(self.rows(1, 2, 3), False, 'q', lambda q: self.fail('no search'), model)
        self.assertEqual((len(rows), fallback, keywords, model.keyword_calls), (3, False, None, []))

    def test_no_subject_means_no_papers(self):                                 # "how do you work": the plain search returns six unrelated papers
        for reply in ('NONE', 'none.', ''):
            rows, fallback, keywords = ab.add_found_by_keywords([], False, 'how do you work', lambda q: self.fail('no search'),
                                                                self.Model('x', keywords=reply))
            self.assertEqual((rows, keywords), ([], None), reply)

    def test_the_helper_never_raises_and_never_returns_a_bad_line(self):
        class Boom:
            class messages:
                @staticmethod
                def create(**kw):
                    raise TimeoutError('slow')
        self.assertEqual(ab.search_keywords('q', Boom), '')
        self.assertEqual(ab.search_keywords('q', self.Model('x', keywords='one line\nand another')), '')   # not one line
        self.assertEqual(ab.search_keywords('q', self.Model('x', keywords='x')), '')                       # not enough words
        self.assertEqual(ab.search_keywords('q', self.Model('x', keywords='  Heme , meat flavour. ')), 'Heme meat flavour')
        rows, fb, kw = ab.add_found_by_keywords(self.rows(7), False, 'q', lambda q: (_ for _ in ()).throw(RuntimeError('db')),
                                                self.Model('x', keywords='heme, meat'))
        self.assertEqual(([r['id'] for r in rows], fb, kw), ([7], False, 'heme meat'))                    # the plain papers stay

    def test_the_papers_are_capped_and_the_engine_logs_the_keywords(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_accounts_server as base
        model = self.Model('Heme gives the note [3].', keywords='heme, meat flavour')
        out = ab.corpus_engine('Where does it come from?', model, 'model-x', 900,
                               lambda q: (self.rows(1), False) if 'heme' not in q else (self.rows(*range(1, 11)), True),
                               base.server._grounding_system_prompt)()
        self.assertEqual(out['extra']['keywords'], 'heme meat flavour')
        self.assertEqual(out['extra']['retrieved'], ab.MAX_PAPERS)
        self.assertTrue(out['extra']['fallback'])
        self.assertEqual(len(model.keyword_calls), 1)
        self.assertIn('[3]', model.calls[0]['system'])                          # the answer call sees the added papers
        plain = ab.corpus_engine('Where does it come from?', self.Model('Heme [1].'), 'model-x', 900, lambda q: (self.rows(1, 2, 3, 4), False),
                                 base.server._grounding_system_prompt)()
        self.assertIsNone(plain['extra']['keywords'])


class GraphTitles(unittest.TestCase):
    """The graph names most papers "doi-<20 hex>": sha256 of the DOI. 26 of 35 untitled sources in the staging log were in the corpus."""
    def test_the_file_name_hash_is_sha256_of_the_doi(self):
        import hashlib
        for name, doi in (('doi-facad5af9d3cfaee0333', '10.17113/ftb.62.02.24.8356'), ('doi-05f33602b4226546d780', '10.4014/jmb.2312.12049')):
            self.assertEqual(ab.doi_hash(name), hashlib.sha256(doi.encode()).hexdigest()[:20])      # the pairs pipeline/kg_neon_sync.py holds
        self.assertEqual(ab.doi_hash('doi-facad5af9d3cfaee0333.txt'.replace('.txt', '')), 'facad5af9d3cfaee0333')
        self.assertIsNone(ab.doi_hash('275'))
        self.assertIsNone(ab.doi_hash('doi-xyz'))

    def test_hashed_names_resolve_to_the_corpus_paper_and_the_rest_stay_neutral(self):
        nodes = [dict(id='Hexanal', papers=['doi-facad5af9d3cfaee0333.txt', '275.tei.xml']), dict(id='Furfural', papers=['doi-00000000000000000000.txt'])]
        lookup = lambda ids: [dict(id=275, title='A numbered paper', journal='J1', year=2019, doi='10.1/n', url=None)]
        by_hash = lambda hashes: [dict(id=41, title='A hashed paper', journal='Food Chem', year=2024, doi='10.17113/ftb.62.02.24.8356', url=None,
                                       file_hash='facad5af9d3cfaee0333')]
        resolve = ab.graph_resolver(nodes, lookup, by_hash)
        hexanal = resolve('Hexanal')
        self.assertEqual([s['title'] for s in hexanal], ['A hashed paper', 'A numbered paper'])
        self.assertEqual(hexanal[0]['meta'], 'Food Chem · 2024')
        self.assertTrue(hexanal[0]['url'].startswith('https://doi.org/'))
        furfural = resolve('Furfural')
        self.assertEqual(furfural[0]['title'], 'Paper without a stored title (ref 00000000)')
        self.assertTrue(furfural[0].get('unresolved'))
        self.assertEqual(ab.graph_resolver(nodes, lookup, lambda h: (_ for _ in ()).throw(RuntimeError('db')))('Hexanal')[0]['title'],
                         'Paper without a stored title (ref facad5af)')                            # a failed lookup is not an error

    def test_uncited_map_sources_list_titled_papers_first(self):
        built = [dict(key='g:a', title='Paper without a stored title (ref aaaaaaaa)', unresolved=True), dict(key='p:1', title='Real title', meta='J · 2020'),
                 dict(key='g:b', title='Paper without a stored title (ref bbbbbbbb)', unresolved=True), dict(key='p:2', title='Another real title')]
        out = ab.shaped('graph', 'Short answer without a mark.', '', lambda t: None, built_on=built)
        self.assertEqual([s['title'] for s in out['sources']][:2], ['Real title', 'Another real title'])
        self.assertEqual([s['n'] for s in out['sources']], [1, 2, 3, 4])
        self.assertEqual(out['extra']['sources_from'], 'map')


class VoteEngine(unittest.TestCase):
    """Every vote says which Oracle it is about, thumbs included (migration 0049)."""
    def setUp(self):
        self.store = ab.MemoryStore()
        self.store.tester(KEY)
        self.store.consent(KEY, ab.CONSENT_VERSION)

    def asked(self, engines_=None):
        status, reply = ab.ask({'question': 'Which sugar browns fastest?'}, KEY, engines_ or engines(), self.store, environ={'APP_ENV': 'dev'},
                               rng=random.Random(3))
        return reply

    def test_a_thumb_is_about_the_oracle_that_was_shown(self):
        reply = self.asked()
        ab.vote({'turn_id': reply['turn_id'], 'choice': 'down'}, KEY, self.store)
        vote = self.store.votes[reply['turn_id']]
        self.assertEqual((vote['choice'], vote['engine'], vote['chosen_engine']), ('down', 'corpus', None))

    def test_a_choice_in_a_pair_is_about_the_preferred_oracle_and_ties_are_about_none(self):
        self.asked(); self.asked()
        pair = self.asked()
        turn = self.store.turns[pair['turn_id']]
        ab.vote({'turn_id': pair['turn_id'], 'choice': 'B'}, KEY, self.store)
        self.assertEqual(self.store.votes[pair['turn_id']]['engine'], turn['slot_b'])
        ab.vote({'turn_id': pair['turn_id'], 'choice': 'tie'}, KEY, self.store)
        self.assertIsNone(self.store.votes[pair['turn_id']]['engine'])


class LikeDislike(unittest.TestCase):
    """19 Dec 2026: a single answer carries Like / Dislike buttons. Every press is stored at once, belongs to the signed-in tester,
    names the Oracle that wrote the answer shown, and is also appended to the press log (migration 0050)."""
    def setUp(self):
        self.store = ab.MemoryStore()
        self.store.tester(KEY)
        self.store.consent(KEY, ab.CONSENT_VERSION)
        self.reply = ab.ask({'question': 'Which sugar browns fastest?'}, KEY, engines(), self.store, environ={'APP_ENV': 'dev'},
                            rng=random.Random(3))[1]
        self.turn = self.reply['turn_id']

    def press(self, choice, key=KEY, **extra):
        return ab.vote(dict(turn_id=self.turn, choice=choice, **extra), key, self.store)

    def test_a_like_is_stored_at_once_for_this_tester_and_this_oracle(self):
        self.assertEqual(self.press('up', decision_ms=1800)[0], 200)
        self.assertEqual(self.store.votes[self.turn]['choice'], 'up')
        self.assertEqual(self.store.presses, [dict(engine='corpus', action='up', has_note=False, turn_id=self.turn, tester_key=KEY)])

    def test_changing_your_mind_keeps_one_vote_and_every_press(self):
        self.press('up'); self.press('down')
        self.assertEqual(self.store.votes[self.turn]['choice'], 'down')
        self.assertEqual([p['action'] for p in self.store.presses], ['up', 'down'])

    def test_pressing_the_lit_button_again_takes_it_back_and_the_log_remembers(self):
        self.press('up')
        self.assertEqual(self.press('clear')[0], 200)
        self.assertNotIn(self.turn, self.store.votes)
        self.assertEqual([p['action'] for p in self.store.presses], ['up', 'clear'])
        self.assertTrue(all(p['engine'] == 'corpus' and p['tester_key'] == KEY for p in self.store.presses))

    def test_a_note_after_a_dislike_is_flagged_on_its_press(self):
        self.press('down'); self.press('down', reasons=['wrong'], comment='no source for the 90 C claim')
        self.assertEqual([p['has_note'] for p in self.store.presses], [False, True])
        self.assertEqual(self.store.votes[self.turn]['reasons'], ['wrong'])

    def test_a_press_cannot_be_made_for_someone_elses_answer_or_with_a_made_up_choice(self):
        self.assertEqual(self.press('up', key='s:someone-else')[0], 404)
        self.assertEqual(self.press('love')[0], 400)
        self.assertEqual(self.press('A')[0], 400)                       # A / B belong to a pair
        self.assertEqual((self.store.votes, self.store.presses), ({}, []))

    def test_the_tester_is_the_signed_in_person_never_a_field_of_the_request(self):
        ab.vote({'turn_id': self.turn, 'choice': 'up', 'tester_key': 'u:999', 'tester': 'u:999'}, KEY, self.store)
        self.assertEqual(self.store.presses[0]['tester_key'], KEY)

    def test_a_signed_in_person_is_u_plus_their_account_id_and_their_presses_carry_it(self):
        key = ab.tester_key({'id': 7}, 'a-browser-token-that-is-long-enough')
        self.assertEqual(key, 'u:7')                                     # the same person on any browser; the browser token is ignored
        self.store.tester(key); self.store.consent(key, ab.CONSENT_VERSION)
        reply = ab.ask({'question': 'Signed-in question?'}, key, engines(), self.store, environ={'APP_ENV': 'dev'}, rng=random.Random(3))[1]
        ab.vote({'turn_id': reply['turn_id'], 'choice': 'down'}, key, self.store)
        self.assertEqual([(p['tester_key'], p['action']) for p in self.store.presses], [('u:7', 'down')])
        self.assertEqual(ab.vote({'turn_id': reply['turn_id'], 'choice': 'up'}, 'u:8', self.store)[0], 404)   # another account cannot rate it

    def test_a_pair_cannot_be_cleared_and_leaves_no_press(self):
        ab.ask({'question': 'second'}, KEY, engines(), self.store, environ={'APP_ENV': 'dev'}, rng=random.Random(3))
        pair = ab.ask({'question': 'third'}, KEY, engines(), self.store, environ={'APP_ENV': 'dev'}, rng=random.Random(3))[1]
        self.assertEqual(pair['mode'], 'paired')
        self.assertEqual(ab.vote({'turn_id': pair['turn_id'], 'choice': 'clear'}, KEY, self.store)[0], 400)
        self.assertEqual(ab.vote({'turn_id': pair['turn_id'], 'choice': 'A'}, KEY, self.store)[0], 200)
        self.assertEqual(self.store.presses, [])

    def test_the_buttons_replace_the_useful_question_on_the_page(self):
        script = (ROOT / 'app' / 'assets' / 'oracle-ab.js').read_text(encoding='utf-8')
        thumb = script[script.index('function thumbButton('):script.index('function render(')]
        self.assertNotIn('useful', thumb.lower())                       # no "Was this answer useful?" any more
        self.assertNotIn('>Yes<', thumb); self.assertNotIn('>No<', thumb)
        for part in ('data-choice="', "'Like this answer'", "'Dislike this answer'", 'aria-pressed', 'aria-label', 'role="status"'):
            self.assertIn(part, thumb)
        self.assertIn("button.dataset.choice === current ? 'clear'", thumb)    # the lit button again = take it back
        self.assertIn("sendVote(turnId, send", thumb)
        self.assertLess(thumb.index('sendVote(turnId, send'), thumb.index('paint();'))   # lit only after the server has stored it
        self.assertIn("'Not saved. Press again to retry.'", thumb)
        css = (ROOT / 'app' / 'assets' / 'oracle-ab.css').read_text(encoding='utf-8')
        self.assertIn('.ab-like[aria-pressed="true"]', css)

    def test_press_migration_matches_the_store(self):
        sql = (ROOT / 'db' / 'migrations' / '0050_oracle_ab_press_log.sql').read_text(encoding='utf-8')
        self.assertIn('CREATE TABLE IF NOT EXISTS oracle_ab.press', sql)
        self.assertIn("CHECK (action IN ('up', 'down', 'clear'))", sql)
        self.assertIn('REFERENCES oracle_ab.turn(turn_id) ON DELETE CASCADE', sql)
        self.assertNotIn('DROP ', sql.upper())
        store = (ROOT / 'server' / 'oracle_ab.py').read_text(encoding='utf-8')
        self.assertIn('INSERT INTO oracle_ab.press (turn_id, tester_key, engine, action, has_note)', store)


class PhrasingWords(unittest.TestCase):
    def test_request_phrasing_is_not_searched_for(self):
        import retrieval_gate as gate
        q = 'Where does meaty flavor come from when meat is cooked? Walk me through the roles of juice, fat and the meat matrix.'
        text = gate.search_text(q)
        self.assertNotIn('Walk', text); self.assertNotIn('come', text)
        for word in ('meaty', 'flavor', 'juice', 'fat', 'matrix', 'cooked'):
            self.assertIn(word, text)
        self.assertEqual(gate.search_text('Tell me about zorbylene-7, please'), 'me about zorbylene-7,')      # a made-up name stays
        self.assertEqual(gate.search_text('walk me through it'), 'walk me through it')                         # only phrasing: left whole
        self.assertEqual(gate.search_text('What is the capital of France?'), 'What is the capital of France?')
        old, gate.PHRASING_FILTER = gate.PHRASING_FILTER, False
        try:
            self.assertEqual(gate.search_text(q), q)
        finally:
            gate.PHRASING_FILTER = old

    def test_the_search_uses_the_filtered_text_but_the_passages_use_the_testers_words(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_accounts_server as base
        server, calls, passages = base.server, [], []
        def rows(sql, params=()):
            calls.append(params)
            return [dict(id=1, title='T', year=2020, journal='J', venue=None, doi=None, url=None, abstract='a', main_claim=None, rank=1.0)]
        old_rows, old_ft = server.pg_rows, server._with_full_text
        server.pg_rows, server._with_full_text = rows, lambda r, q: (passages.append(q), r)[1]
        try:
            server._retrieve_sources('Walk me through how meat gets its flavor')
        finally:
            server.pg_rows, server._with_full_text = old_rows, old_ft
        self.assertNotIn('Walk', calls[0][0])
        self.assertEqual(passages, ['Walk me through how meat gets its flavor'])


if __name__ == '__main__':
    unittest.main()
