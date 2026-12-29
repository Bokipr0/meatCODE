# Last updated: 2026-12-29 22:49 UTC · Claude (Opus 5.6, advisory 2) for Lior · NEW: the improved Graph Oracle (server/graph_improved.py)
"""Run:  python3 -m unittest tests.test_graph_improved_server

The improved search, its evidence layout, and how the Graph Oracle, the guided questions and the blind test use it. The model, the embedding service, the
reranker, the graph store and the corpus reader are stand-ins; nothing leaves the machine. Where the server repeats a rule or a wording of the benchmark's
improved graph cell, the two are compared here, so that they cannot drift apart unnoticed.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'server'), str(ROOT)]
import graph_improved as gi
import graph_oracle as g
import graph_papers as gp
import oracle_ab as ab
from benchmark import evidence_cards as EC, graph_improved as BI, graph_local as BL

SECRET_URL, SECRET_KEY = 'postgresql://reader:pw-not-real@db.invalid/graph', 'key-not-real'
DOIS = {195: '10.1000/alpha.1', 874: '10.1000/beta.2', 301: '10.1000/gamma.3'}
DOC = {n: 'doi-%s.txt' % gp.doi_hash(d) for n, d in DOIS.items()}
DOC_UNKNOWN = 'doi-' + 'cd' * 10 + '.txt'
QUESTION = 'How does adding cysteine and ribose change the roasted aroma of a pea protein patty during frying?'
TABLE = {195: dict(id=195, study_type='experimental', main_claim='Cysteine raises thiols.', year=2020, journal='J. A', matrix=['beef patty'], method=['GC-MS']),
         874: dict(id=874, study_type='experimental', main_claim='Ribose reacts fast.', year=2021, journal=None, matrix='{model system}', method=[]),
         301: dict(id=301, study_type='review', main_claim='Overview.', year=2019, journal='J. C', matrix=[], method=[])}


def corpus(sql, params=()):
    if 'FROM source_pdfs' in sql:
        return []
    if 'study_type' in sql:
        return [TABLE[i] for i in params[0] if i in TABLE]
    return [dict(id=i, title='Paper %d' % i, year=TABLE[i]['year'], journal=TABLE[i]['journal'], doi=DOIS[i], url=None) for i in DOIS]


class FakeStore:
    """The graph store with four passages, three entities and two relations; `fail` makes the visit raise."""
    fail = None

    def __enter__(self):
        if self.fail:
            raise self.fail
        return self

    def __exit__(self, *_):
        pass

    def entities(self, vector, k):
        return [dict(name=n, text=n + '\n' + n + ' is described here', chunk_ids=['c3'], file_path='x') for n in ('Cysteine', 'Thiol', 'Note 7')]

    def relations(self, vector, k):
        return [dict(source='Thiol', target='Cysteine', text='heating, sulfur\tCysteine\nThiol\nCysteine gives thiols on heating', chunk_ids=['c4', 'c1'], file_path='x'),
                dict(source='Note 7', target='Cysteine', text='k\tNote 7\nCysteine\nsaid by a user', chunk_ids=[], file_path='x')]

    def chunks(self, vector, k):
        return [dict(id='c1', text='ALPHA passage', file_path=DOC[195]), dict(id='c2', text='BETA passage', file_path=DOC[874])]

    def chunks_by_id(self, ids):
        have = {'c3': dict(id='c3', text='GAMMA passage', file_path=DOC[301]), 'c4': dict(id='c4', text='UNKNOWN passage', file_path=DOC_UNKNOWN)}
        return {i: have[i] for i in ids if i in have}

    def nodes(self, names):
        kinds = {'Cysteine': 'compound', 'Thiol': 'compound', 'Note 7': 'MEATCODE_FEEDBACK'}
        return {n: dict(entity_type=kinds[n], description=n + ' record', source_id='doc-1', file_path=DOC[195]) for n in names if n in kinds}


def answer_json(answer='Cysteine raises thiols [195]. Ribose helps [874, 4242]. Never shown [777]. Next step: fry a test patty.' + g.DETAIL_MARKER + 'More [301].', **extra):
    return json.dumps(dict(dict(answer=answer, ingredient_question=True, focus='Reactions', title='Thiols', stages={'Precursors': ['Cysteine'], 'Volatiles': ['Thiol']},
                                relation_ids=['Cysteine-Thiol'], same_process=False), **extra))


class Model:
    """Stands in for the Anthropic client; answers by the step that asks."""

    def __init__(self, label='{"label": "agree", "reason": "same effect"}', answer=None, terms='{"terms": ["cysteine", "ribose", "roasted aroma", "invented word"]}'):
        self.calls, self.label, self.answer, self.terms = [], label, answer or answer_json(), terms
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        system = kwargs.get('system')
        text = self.terms if system == gi.TERMS_SYSTEM else self.label if system == gi.LABEL_SYSTEM else self.answer
        if isinstance(text, Exception):
            raise text
        return SimpleNamespace(content=[SimpleNamespace(type='text', text=text)], stop_reason='end_turn', usage=None)

    def by(self, system):
        return [c for c in self.calls if c.get('system') == system]

    def answers(self):
        return [c for c in self.calls if c.get('system') not in (gi.TERMS_SYSTEM, gi.LABEL_SYSTEM)]


class Setup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        graph = Path(self.tmp.name) / 'graph.graphml'                    # the earlier search's file: its state folder is still used
        graph.write_text('<graphml xmlns="http://graphml.graphdrawing.org/xmlns"><graph edgedefault="undirected"><node id="n"/></graph></graphml>')
        env = {'KG_ORACLE_IMPROVED_DATABASE_URL': SECRET_URL, 'KG_ORACLE_IMPROVED_DEEPINFRA_KEY': SECRET_KEY, 'KG_ORACLE_IMPROVED_PRIVATE_DIR': self.tmp.name,
               'KG_ORACLE_STATE_DIR': str(Path(self.tmp.name) / 'state'), 'KG_ORACLE_GRAPH_PATH': str(graph), 'KG_ORACLE_URL': '', 'KG_ORACLE_LIGHTRAG_URL': ''}
        self.embedded, self.ranked = [], []
        def embed(text):
            self.embedded.append(text)
            return [0.0] * 1024
        def rerank(question, passages):
            self.ranked.append((question, passages))
            return [float(len(passages) - i) for i in range(len(passages))]
        FakeStore.fail = None
        gp.forget()
        self.addCleanup(gp.forget)
        for p in (patch.dict(os.environ, env), patch.object(gi, 'embed', embed), patch.object(gi, 'rerank', rerank), patch.object(gi, 'Store', FakeStore),
                  patch.object(g, 'PAPER_ROWS', corpus), patch.object(g, 'graph_version', lambda: 'gv1')):
            p.start()
            self.addCleanup(p.stop)
        for name in ('KG_ORACLE_IMPROVED', 'KG_ORACLE_IMPROVED_MODEL', 'KG_ORACLE_IMPROVED_EFFORT', 'KG_ORACLE_PAPER_CITATIONS'):
            os.environ.pop(name, None)
        self.log = io.StringIO()
        quiet = contextlib.redirect_stderr(self.log)
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def call(self, model):
        return lambda prompt, files=None, step=None: g.improved_call(model, prompt, files, step) if step else g.ModelText(model.create(messages=[dict(role='user', content=prompt)], old=True).content[0].text)

    def ask(self, model=None, question=QUESTION, **more):
        self.model = model or Model()
        return g.build(question, 'u:1', self.call(self.model), **more)


class SameAsTheBenchmark(Setup):
    CARDS = [dict(study_type='experimental', year=2020, journal='J. A', main_claim='A ' * 300, matrix=['beef patty'], method=['GC-MS', 'panel'],
                  sample=dict(quote='n = 12 patties'), replicates=dict(quote='in triplicate'), extracted=True),
             dict(study_type='modeling', year=2021, journal=None, main_claim=None, matrix=['model system'], method=[], sample=None, replicates=None, extracted=True),
             dict(study_type='review', year=2019, journal='J. C', main_claim='Overview.', matrix=[], method=[], sample=dict(quote='not its own'), replicates=None, extracted=True),
             dict(study_type='method', year=None, journal='J. D', main_claim='x', matrix=['Model emulsion', 'pea protein'], method=['HPLC'], sample=None, replicates=None),
             dict(study_type=None, year=2018, journal='J. E', main_claim='y', matrix=['beef'], method=[])]

    def both(self, count):
        ids = range(1, count + 1)
        text = json.dumps(dict(version=EC.CARD_VERSION, extraction_done=True, cards={str(i): self.CARDS[i - 1] for i in ids}))
        (Path(self.tmp.name) / gi.CARDS_FILE).write_text(text)
        gi._FILES.clear()
        book, papers = EC.CardBook.from_json(text), [dict(id=i, title='t') for i in ids]
        return gi.cards_for(papers, corpus), [book.card_for(p) for p in papers]

    def test_the_cards_read_the_same(self):
        ours, theirs = self.both(5)
        for a, b in zip(ours, theirs):
            self.assertEqual(gi.render_card(a), EC.render_card(b))

    def test_the_counts_the_tier_and_the_overview_are_the_same(self):
        for count in range(6):
            ours, theirs = self.both(count)
            self.assertEqual(gi.overview(ours), EC.overview(theirs))
            for label in ('agree', 'complementary', 'conflicting', 'single study', 'no papers'):
                self.assertEqual(gi.overview_block(ours, label, ' why  so '), EC.overview_block(theirs, label, ' why  so '))

    def test_merge_wording_and_numbers_are_the_same(self):
        a, b, c = ([dict(id=i) for i in ids] for ids in ('abcde', 'bfga', 'hah'))
        for limit in (0, 1, 4, 7, 50):
            self.assertEqual(gi.merge_round_robin(a, b, c, limit=limit), BL.merge_round_robin(a, b, c, limit=limit))
        self.assertEqual(gi.LABEL_SYSTEM, BI.LABEL_SYSTEM)
        self.assertEqual(gi.TIER_TEXT, EC.TIER_TEXT)
        self.assertEqual((gi.ENT_K, gi.REL_K, gi.CHUNK_K, gi.POOL_K, gi.POOL_EXTRA, gi.NOTE_CHARS, gi.LABEL_PASSAGE_CHARS),
                         (BL.ENT_K, BL.REL_K, BL.CHUNK_K, BL.POOL_K, BL.POOL_EXTRA, BL.NOTE_CHARS, BI.LABEL_PASSAGE_CHARS))


class Search(Setup):
    def test_terms_come_from_the_question_only(self):
        model = Model()
        self.assertEqual(gi.search_text(QUESTION, self.call(model)), 'cysteine, ribose, roasted aroma')
        self.assertEqual(model.calls[0]['model'], 'claude-haiku-5-5')

    def test_the_guided_phrase_a_short_question_and_a_failed_call(self):
        model = Model()
        self.assertEqual(gi.search_text(QUESTION, self.call(model), search='thiols frying', known='160 C'), 'thiols frying 160 C')
        self.assertEqual(gi.search_text('What makes thiols?', self.call(model)), 'What makes thiols?')
        self.assertEqual(model.calls, [])
        self.assertEqual(gi.search_text(QUESTION, self.call(Model(terms=RuntimeError('x')))), QUESTION)

    def test_the_reranker_reads_the_question_and_feedback_is_not_evidence(self):
        pack = gi.gather(QUESTION, self.call(Model()), corpus)
        (question, passages), = self.ranked
        self.assertEqual(question, QUESTION)
        self.assertEqual(passages, ['ALPHA passage', 'GAMMA passage', 'UNKNOWN passage', 'BETA passage'])      # one of each list in turn
        self.assertEqual([e['name'] for e in pack['entities']], ['Cysteine', 'Thiol'])
        self.assertEqual(len(pack['relations']), 1)
        self.assertEqual([p['id'] for p in pack['papers']][:2], [195, 301])
        self.assertEqual((pack['label'], pack['tier']), ('agree', 'strong'))

    def test_a_paper_outside_the_corpus_takes_its_title_and_number_from_the_private_file(self):
        self.assertGreaterEqual(max(p['id'] for p in gi.gather(QUESTION, self.call(Model()), corpus)['papers']), 900001)
        (Path(self.tmp.name) / gi.UNLISTED_FILE).write_text(json.dumps(dict(papers={DOC_UNKNOWN: dict(id=910007, title='A real title', doi='10.1/x', year=2015, journal='J')})))
        gi._FILES.clear()
        paper = [p for p in gi.gather(QUESTION, self.call(Model()), corpus)['papers'] if p['id'] == 910007]
        self.assertEqual((paper[0]['title'], paper[0]['url'], paper[0]['synthetic']), ('A real title', 'https://doi.org/10.1/x', True))

    def test_a_failed_agreement_call_gives_the_careful_tier(self):
        for label in (RuntimeError('x'), 'no json', '{"label": "maybe"}'):
            pack = gi.gather(QUESTION, self.call(Model(label=label)), corpus)
            self.assertEqual((pack['label'], pack['tier']), ('not assessed', 'limited'))

    def test_a_failure_never_names_the_address_or_the_key(self):
        FakeStore.fail = RuntimeError('could not connect to ' + SECRET_URL + ' ' + SECRET_KEY)
        with self.assertRaises(gi.Unavailable) as caught:
            gi.gather(QUESTION, self.call(Model()), corpus)
        self.assertEqual(str(caught.exception), 'RuntimeError')
        self.assertIsNone(caught.exception.__cause__)

    def test_the_store_only_reads(self):
        source = (ROOT / 'server/graph_improved.py').read_text()
        self.assertIn('set_session(readonly=True', source)
        for word in ('INSERT ', 'UPDATE ', 'DELETE ', 'CREATE ', 'DROP ', 'ALTER '):
            self.assertNotIn(word, source)

    def test_on_needs_both_settings_and_has_an_off_switch(self):
        self.assertTrue(gi.on())
        for change in ({'KG_ORACLE_IMPROVED': '0'}, {'KG_ORACLE_IMPROVED_DATABASE_URL': ''}, {'KG_ORACLE_IMPROVED_DEEPINFRA_KEY': ''}):
            with patch.dict(os.environ, change):
                self.assertFalse(gi.on(), change)


class BusyServices(unittest.TestCase):
    """The embedding and reranker calls themselves, with a stand-in for the web request."""

    def attempt(self, reply, call):
        asked, lock = [], threading.Lock()
        def fake(path, body, timeout):
            with lock:
                asked.append(body.get('model') or 'reranker')
                n = len(asked)
            return reply(n, asked[n - 1])
        with patch.object(gi, '_deepinfra', fake), patch.object(gi, 'EMBED_PATIENCE', 0.05), patch.object(gi, 'EMBED_DEADLINE', 0.6), contextlib.redirect_stderr(io.StringIO()):
            try:
                return call(), asked
            except gi.Unavailable as exc:
                return str(exc), asked

    GOOD = {'data': [{'embedding': [0.5] * 1024}]}
    BUSY = staticmethod(lambda: urllib.error.HTTPError('https://x/' + SECRET_KEY, 429, 'busy', {}, None))

    def test_a_quick_copy_is_asked_once(self):
        vector, asked = self.attempt(lambda n, m: self.GOOD, lambda: gi.embed('q'))
        self.assertEqual((len(vector), asked), (1024, [gi.EMBED_MODELS[0]]))

    def test_a_slow_or_refusing_copy_is_helped_by_the_other(self):
        def slow(n, model):
            if n == 1:
                time.sleep(0.4)
            return self.GOOD
        def refuses(n, model):
            if model == gi.EMBED_MODELS[0]:
                raise self.BUSY()
            return self.GOOD
        for reply in (slow, refuses):
            vector, asked = self.attempt(reply, lambda: gi.embed('q'))
            self.assertEqual((len(vector), asked), (1024, list(gi.EMBED_MODELS)))

    def test_when_both_refuse_it_gives_up_with_a_safe_message(self):
        def refuse(n, model):
            raise self.BUSY()
        said, asked = self.attempt(refuse, lambda: gi.embed('q'))
        self.assertEqual((said, len(asked)), ('embedding: HTTP 429', 4))

    def test_when_nothing_answers_it_stops_at_the_deadline(self):
        started = time.monotonic()
        said, _ = self.attempt(lambda n, m: time.sleep(2), lambda: gi.embed('q'))
        self.assertEqual(said, 'embedding: no reply in time')
        self.assertLess(time.monotonic() - started, 1.5)

    def test_the_reranker_is_asked_twice_at_most(self):
        def second(n, model):
            if n == 1:
                raise self.BUSY()
            return {'scores': [0.1, 0.9]}
        with patch.object(gi.time, 'sleep', lambda s: None):
            self.assertEqual(self.attempt(second, lambda: gi.rerank('q', ['a', 'b'])), ([0.1, 0.9], ['reranker'] * 2))
            self.assertIn('3 passages', self.attempt(lambda n, m: {'scores': [1]}, lambda: gi.rerank('q', ['a', 'b', 'c']))[0])


class Answer(Setup):
    def test_the_answer_cites_papers_and_keeps_the_map(self):
        out = self.ask()
        self.assertEqual((out['retrieval'], out['citation_style'], out['evidence_tier'], out['agreement']), ('improved_v1', 'papers', 'strong', 'agree'))
        self.assertEqual(out['answer'], 'Cysteine raises thiols [195]. Ribose helps [874]. Never shown. Next step: fry a test patty.')
        self.assertEqual({r['id'] for r in out['references'] if r['cited']}, {195, 874, 301})
        self.assertNotIn('passages', out['references'][0])
        self.assertEqual(out['references_check']['not_retrieved'], [])
        self.assertEqual({n['id'] for n in out['map']['nodes']}, {'Cysteine', 'Thiol'})
        self.assertEqual([e['id'] for e in out['map']['edges']], ['Cysteine-Thiol'])
        self.assertIn('Cysteine gives thiols on heating', json.dumps(out['map']))

    def test_the_answer_step_and_the_order_of_the_prompt(self):
        self.ask(brief=dict(topic='Roasted patty', search='cysteine ribose', parameters=[dict(name='Heat', value='160 C', status='given')]))
        (call,) = self.model.answers()
        self.assertEqual((call['model'], call['max_tokens'], call['output_config'], call['timeout']), ('claude-sonnet-5-5', 16000, {'effort': 'high', 'format': gi.ANSWER_FORMAT}, 180))
        self.assertEqual(list(gi.ANSWER_FORMAT['schema']['properties'])[-1], 'answer')
        self.assertNotIn('system', call)
        prompt = call['messages'][0]['content']
        places = [prompt.index(p) for p in ('You are the MeatCODE', '\n<documents>\n', '[195] Paper 195 (2020)', 'Study card: primary experimental study', '</documents>\n', '\n<graph_leads>\n',
                                            'Cysteine-Thiol | ', 'EVIDENCE OVERVIEW (counted', 'CONTEXT {', 'RESTATED FROM YOUR INSTRUCTIONS', 'QUESTION\n' + QUESTION)]
        self.assertEqual(places, sorted(places))
        self.assertTrue(prompt.endswith(QUESTION))
        self.assertEqual(self.embedded, ['cysteine ribose 160 C'])

    def test_a_follow_up_ranks_with_its_subject(self):
        self.ask(question='And with less heat?', brief=dict(topic='Roasted patty', search='roasted patty heat'))
        self.assertEqual(self.ranked[0][0], 'Roasted patty And with less heat?')

    def test_when_the_search_fails_the_earlier_one_answers(self):
        FakeStore.fail = OSError('down')
        selection = dict(nodes=[dict(id='Cysteine', name='Cysteine', type='compound', description='d', source_ids=['a'], evidence_state='extracted', papers=[DOC[195]])], edges=[], feedback=[],
                         passages=[], retrieval='lightrag_query', relation_files={})
        with patch.object(g, 'find_evidence', lambda *a: dict(selection)):
            out = self.ask(Model(answer=answer_json('Cysteine helps [Cysteine]. Next step: test.', relation_ids=[], stages={'Precursors': ['Cysteine']})))
        self.assertEqual(out['retrieval'], 'lightrag_query')
        self.assertNotIn('evidence_tier', out)
        self.assertTrue(self.model.answers()[0].get('old'))                         # today's model call, not the improved step
        self.assertIn('OSError', self.log.getvalue())
        self.assertNotIn(SECRET_URL, self.log.getvalue())

    def test_when_the_answer_call_fails_the_earlier_oracle_answers(self):
        selection = dict(nodes=[dict(id='Cysteine', name='Cysteine', type='compound', description='d', source_ids=['a'], evidence_state='extracted', papers=[DOC[195]])], edges=[], feedback=[],
                         passages=[], retrieval='lightrag_query', relation_files={})
        plain = answer_json('Cysteine helps [Cysteine]. Next step: test.', relation_ids=[])
        for broken in (RuntimeError('api down ' + SECRET_KEY), 'focus: Methods\nanswer: text without the JSON', '{"answer": ""}'):
            model = Model(answer=broken)
            first = self.call(model)
            both = lambda prompt, files=None, step=None: first(prompt, files, step) if step else g.ModelText(plain)
            with patch.object(g, 'find_evidence', lambda *a: dict(selection)):
                out = g.build(QUESTION, 'u:1', both)
            self.assertEqual((out['retrieval'], out['answer']), ('lightrag_query', 'Cysteine helps [Cysteine]. Next step: test.'))
        self.assertNotIn(SECRET_KEY, self.log.getvalue())

    def test_switched_off_nothing_of_it_runs(self):
        os.environ['KG_ORACLE_IMPROVED'] = '0'
        with patch.object(g, 'find_evidence', side_effect=LookupError('earlier search')), self.assertRaises(LookupError):
            self.ask()
        self.assertEqual((self.embedded, self.model.calls), ([], []))

    def test_the_question_step_reads_names_only(self):
        with patch.object(g, 'find_evidence', side_effect=AssertionError('not used')):
            _, reuse = g.graph_decision([dict(role='user', content=QUESTION)], QUESTION, False, None, self.call(Model(answer='{"action": "answer"}')))
        self.assertIsNone(reuse)
        self.assertEqual(self.ranked, [])

    def test_stray_numbers_go_and_the_rest_stays(self):
        self.assertEqual(g.drop_citations('A [1, 2]. B [2]. C [3; 1] [x].', [2, 3]), 'A [1]. B. C [1] [x].')
        self.assertEqual(g.drop_citations('A [1].', []), 'A [1].')


class BlindTest(Setup):
    def test_the_blind_test_uses_it_marks_the_version_and_shows_the_papers(self):
        model = Model()
        out = ab.graph_engine(QUESTION, model, 'model-x', g, ab.graph_owner('u:7'), papers={}, papers_by_hash={})()
        self.assertEqual(out['short'], 'Cysteine raises thiols[1]. Ribose helps[2]. Never shown. Next step: fry a test patty.')
        self.assertEqual([(s['n'], s['title'], s['url']) for s in out['sources']],
                         [(1, 'Paper 195', 'https://doi.org/' + DOIS[195]), (2, 'Paper 874', 'https://doi.org/' + DOIS[874]), (3, 'Paper 301', 'https://doi.org/' + DOIS[301])])
        flat = json.dumps(out)
        for part in ('"improved_v1"', '"claude-sonnet-5-5"', '"evidence_tier": "strong"'):
            self.assertIn(part, flat)
        self.assertTrue(model.answers()[0]['messages'][0]['content'].startswith(ab.BLIND_WORDING))
        for call in model.by(gi.TERMS_SYSTEM) + model.by(gi.LABEL_SYSTEM):
            self.assertNotIn(ab.BLIND_WORDING, call['messages'][0]['content'])


if __name__ == '__main__':
    unittest.main()
