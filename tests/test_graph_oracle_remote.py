# Last updated: 2026-12-02 13:00 UTC · Claude (Fable 5.2) · the search sends its own keywords; entity names are matched when the search by meaning does not answer. Prior: 2026-12-02 12:40 UTC · Claude (Fable 5.2) · hosted graph without the download (LeanTests), one read at a time (OneReadTests); the whole-graph tests now set KG_ORACLE_REMOTE_WHOLE_GRAPH=1. Prior: 2026-11-21 22:45 UTC · Claude (Opus 5.5) · hosted LightRAG source: auth header, mapping, truncation flag, URL/key guards, no write-back
import importlib.util, json, os, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
spec = importlib.util.spec_from_file_location('graph_oracle_remote_t', Path(__file__).parents[1] / 'server/graph_oracle.py')
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
KEY = 'k' * 48
PAYLOAD = {'nodes': [
    {'id': 'Ingredient', 'labels': ['Ingredient'], 'properties': {'entity_id': 'Ingredient', 'entity_type': 'chemical', 'description': 'Ingredient precursor', 'source_id': 'chunk-1<SEP>chunk-2', 'file_path': '/x/paperA.pdf'}},
    {'id': 'Reaction', 'labels': ['Reaction'], 'properties': {'entity_id': 'Reaction', 'entity_type': 'process', 'description': 'Ingredient reaction', 'source_id': 'chunk-1'}},
    {'id': 'note', 'labels': ['note'], 'properties': {'entity_type': 'MEATCODE_FEEDBACK'}}],
  'edges': [{'id': 'Ingredient-Reaction', 'type': 'DIRECTED', 'source': 'Ingredient', 'target': 'Reaction', 'properties': {'description': 'links', 'keywords': 'k', 'source_id': 'chunk-1'}},
            {'id': 'note-Ingredient', 'type': 'DIRECTED', 'source': 'note', 'target': 'Ingredient', 'properties': {}}],
  'is_truncated': True}
SEEN = []
LABELS = ['Ingredient', 'Reaction', 'Pyrazine']        # LightRAG's light list of entity names
ONE = [{'id': 'Cysteine', 'labels': ['Cysteine'], 'properties': {'entity_id': 'Cysteine', 'entity_type': 'chemical', 'description': 'Sulfur amino acid precursor',
                                                                   'source_id': 'chunk-9', 'file_path': '/x/paperC.pdf'}}]
SLOW = {'seconds': 0}                                  # how long the stand-in LightRAG takes to answer a GET
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        SEEN.append((self.path, self.headers.get('X-API-Key')))
        if self.headers.get('X-API-Key') != KEY:
            self.send_response(403); self.end_headers(); return
        time.sleep(SLOW['seconds'])
        q = parse_qs(urlsplit(self.path).query)
        if self.path.startswith('/graph/label/list'):
            reply = LABELS
        elif self.path.startswith('/graph/label/search'):                             # entity names containing the word
            reply = [n for n in LABELS + ['Roasted beef note'] if q['q'][0].lower() in n.lower()]
        elif q['label'][0] == '*':                                                    # the whole graph
            reply = PAYLOAD
        elif q['max_nodes'][0] == '1':                                                # one entity by name: LightRAG returns it alone
            reply = {'nodes': [n for n in ONE if n['id'] == q['label'][0]], 'edges': [], 'is_truncated': True}
        else:                                                                         # an entity with its direct neighbours
            near = q['label'][0] in ('Ingredient', 'Reaction')
            reply = {'nodes': PAYLOAD['nodes'][:2] if near else [], 'edges': PAYLOAD['edges'][:1] if near else [], 'is_truncated': False}
        body = json.dumps(reply).encode(); self.send_response(200)
        self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(body)
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', '0')))
        SEEN.append((self.path, self.headers.get('X-API-Key'), json.loads(body)))
        if self.path == '/documents/paginated' and self.headers.get('X-API-Key') == KEY:
            out = json.dumps({'documents': [], 'status_counts': {'all': 9, 'processed': 7, 'failed': 2}}).encode(); self.send_response(200)
            self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(out); return
        if QUERY['data'] is None or self.headers.get('X-API-Key') != KEY:
            self.send_response(500); self.end_headers(); return
        out = json.dumps({'status': 'success', 'data': QUERY['data']}).encode(); self.send_response(200)
        self.send_header('Content-Type', 'application/json'); self.end_headers(); self.wfile.write(out)
    def log_message(self, *a): pass
QUERY = {'data': None}
class RemoteTests(unittest.TestCase):
    """The whole graph downloaded into the web server: kept behind KG_ORACLE_REMOTE_WHOLE_GRAPH=1 (2026-12-02)."""
    WHOLE = '1'
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(('127.0.0.1', 0), H); threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = 'http://127.0.0.1:%d' % cls.srv.server_port
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); g.CACHE.clear(); g.RECORDS.clear(); SEEN.clear(); SLOW['seconds'] = 0
        self.env = patch.dict(os.environ, {'KG_ORACLE_REMOTE_URL': self.url, 'KG_ORACLE_REMOTE_API_KEY': KEY, 'KG_ORACLE_STATE_DIR': self.tmp.name,
                                           'KG_ORACLE_REMOTE_WHOLE_GRAPH': self.WHOLE}, clear=False)
        self.env.start(); os.environ.pop('KG_ORACLE_GRAPH_PATH', None); os.environ.pop('KG_ORACLE_LIGHTRAG_URL', None)
    def tearDown(self): self.env.stop(); self.tmp.cleanup()
    def test_status_maps_graph_and_flags_truncation(self):
        s = g.dispatch('status', {}, '', None)
        self.assertTrue(s['ready']); self.assertEqual((s['nodes'], s['connections']), (2, 1))
        self.assertEqual(s['source'], 'hosted_lightrag_graph'); self.assertTrue(s['graph_truncated'])
        self.assertEqual(s['feedback_annotations'], 1); self.assertEqual(s['feedback_target'], 'provenance_overlay_only')
        self.assertIn('label=%2A', SEEN[0][0]); self.assertIn('max_nodes=20000', SEEN[0][0])
    def test_edges_are_undirected_and_cached(self):
        d = g.graph(); g.graph()
        self.assertFalse(d['edges']['Ingredient-Reaction']['directed']); self.assertEqual(d['nodes']['Ingredient']['papers'], ['paperA.pdf'])
        self.assertEqual(len(SEEN), 1)
    def test_ask_uses_hosted_records_only(self):
        session = 'tester-session-capability-0123456789'
        model = lambda p: json.dumps({'answer': 'ok [Ingredient]', 'ingredient_question': True, 'focus': 'Precursors', 'title': 't',
                                      'stages': {'Precursors': ['Ingredient', 'Invented'], 'Reactions': ['Reaction']}, 'relation_ids': ['Ingredient-Reaction']})
        m = g.dispatch('ask', {'question': 'ingredient'}, session, model)['map']
        self.assertEqual(m['stages']['Precursors'], ['Ingredient']); self.assertEqual(m['source'], 'hosted_lightrag_graph')
    def test_ask_retrieves_through_lightrag_and_keeps_passages_server_side(self):
        QUERY['data'] = {'entities': [{'entity_name': 'Reaction'}, {'entity_name': 'Not in graph'}],
                         'relationships': [{'src_id': 'Reaction', 'tgt_id': 'Ingredient'}],
                         'chunks': [{'content': 'PASSAGE-TEXT about browning', 'file_path': '/x/paperA.pdf'}]}
        prompts = []
        def model(p):
            prompts.append(p)
            return json.dumps({'answer': 'ok [Reaction]', 'ingredient_question': True, 'focus': 'Reactions', 'title': 't',
                               'stages': {'Precursors': ['Ingredient'], 'Reactions': ['Reaction']}, 'relation_ids': ['Ingredient-Reaction']})
        try:
            out = g.dispatch('ask', {'question': 'zzzz qqqq'}, 'tester-session-capability-0123456789', model)   # no keyword match
        finally:
            QUERY['data'] = None
        self.assertEqual(out['retrieval'], 'lightrag_query'); self.assertEqual(len(out['map']['edges']), 1)
        self.assertEqual(sorted(n['id'] for n in out['evidence']), ['Ingredient', 'Reaction'])
        self.assertIn('PASSAGE-TEXT', prompts[-1]); self.assertNotIn('PASSAGE-TEXT', json.dumps(out))
        post = [s for s in SEEN if s[0] == '/query/data'][0]
        self.assertEqual(post[1], KEY); self.assertEqual(post[2]['query'], 'zzzz qqqq'); self.assertFalse(post[2]['enable_rerank'])
    def test_retrieval_fault_falls_back_to_keywords(self):
        model = lambda p: json.dumps({'answer': 'ok', 'ingredient_question': False, 'stages': {}})
        out = g.dispatch('ask', {'question': 'ingredient'}, 'tester-session-capability-0123456789', model)   # POST answers 500
        self.assertEqual(out['retrieval'], 'keyword'); self.assertEqual(g.dispatch('status', {}, '', None)['retrieval'], 'lightrag_query')
        with patch.dict(os.environ, {'KG_ORACLE_REMOTE_QUERY': '0'}):
            self.assertEqual(g.dispatch('status', {}, '', None)['retrieval'], 'keyword')
    def test_wrong_key_is_a_clear_error(self):
        with patch.dict(os.environ, {'KG_ORACLE_REMOTE_API_KEY': 'x' * 40}):
            s = g.dispatch('status', {}, '', None)
        self.assertFalse(s['ready']); self.assertIn('HTTP 403', s['message'])
    def test_refuses_plain_http_remote_short_key_and_embedded_creds(self):
        for url, key in (('http://kg.example.com', KEY), ('https://kg.example.com', 'short'), ('https://u:p@kg.example.com', KEY)):
            with patch.dict(os.environ, {'KG_ORACLE_REMOTE_URL': url, 'KG_ORACLE_REMOTE_API_KEY': key}):
                self.assertFalse(g.dispatch('status', {}, '', None)['ready'])
        self.assertEqual(SEEN, [])


SESSION = 'tester-session-capability-0123456789'
FOUND = {'entities': [{'entity_name': 'Reaction', 'entity_type': 'process', 'description': 'Maillard browning step', 'source_id': 'chunk-2<SEP>chunk-1',
                       'file_path': '/x/paperA.pdf<SEP>/y/paperB.pdf', 'created_at': 1},
                      {'entity_name': 'Pyrazine', 'entity_type': 'UNKNOWN', 'description': 'Roasted note volatile', 'source_id': 'chunk-3', 'file_path': 'unknown_source'}],
         'relationships': [{'src_id': 'Reaction', 'tgt_id': 'Pyrazine', 'description': 'forms', 'keywords': 'roasting', 'weight': 2.0, 'source_id': 'chunk-3'},
                           {'src_id': 'Reaction', 'tgt_id': 'Cysteine', 'description': 'consumes', 'keywords': 'precursor', 'source_id': 'chunk-2'},
                           {'src_id': 'Unlisted thing', 'tgt_id': 'Reaction', 'description': 'mentions'},
                           {'src_id': 'Pyrazine', 'tgt_id': 'Reaction', 'description': 'same link again'}],
         'chunks': [{'content': 'PASSAGE-TEXT about browning', 'file_path': '/x/paperA.pdf', 'chunk_id': 'chunk-2'}], 'references': []}


class LeanTests(RemoteTests):
    """Default for a hosted graph since 2026-12-02: nothing is downloaded; the evidence is LightRAG's own search result.
    (Staging loaded the whole graph into a 512 MB web server and restarted when the graph passed 17,700 entities.)"""
    WHOLE = '0'
    test_status_maps_graph_and_flags_truncation = test_edges_are_undirected_and_cached = None      # whole-graph behaviour
    test_ask_uses_hosted_records_only = test_ask_retrieves_through_lightrag_and_keeps_passages_server_side = None
    test_retrieval_fault_falls_back_to_keywords = None

    def downloads(self):
        return [x for x in SEEN if x[0].startswith('/graphs') and 'label=%2A' in x[0]]

    def test_status_counts_entities_and_papers_without_downloading_the_graph(self):
        s = g.dispatch('status', {}, '', None); g.dispatch('status', {}, '', None)
        self.assertTrue(s['ready']); self.assertEqual((s['nodes'], s['papers']), (3, 7)); self.assertEqual(s['retrieval'], 'lightrag_query')
        self.assertEqual((s['connections'], s['connections_known']), (0, False))          # a number, so a page loaded earlier still renders
        self.assertEqual(len(s['graph_version']), 64); self.assertFalse(s['graph_truncated']); self.assertEqual(s['source'], 'hosted_lightrag_graph')
        self.assertEqual(self.downloads(), [])
        self.assertEqual([x[0] for x in SEEN], ['/graph/label/list', '/documents/paginated'])      # two small reads, then the cache

    def test_evidence_is_exactly_what_the_search_returned(self):
        QUERY['data'] = FOUND
        prompts = []
        def model(p):
            prompts.append(p)
            return json.dumps({'answer': 'ok [Reaction]', 'ingredient_question': True, 'focus': 'Reactions', 'title': 't',
                               'stages': {'Precursors': ['Cysteine', 'Invented'], 'Reactions': ['Reaction'], 'Volatiles': ['Pyrazine']},
                               'relation_ids': ['Pyrazine-Reaction', 'Cysteine-Reaction', 'made-up']})
        try:
            out = g.dispatch('ask', {'question': 'how do roasted notes form'}, SESSION, model)
            singles = [x[0] for x in SEEN if 'max_nodes=1' in x[0]]
            g.select_lean('again', [])                                                       # same neighbours: remembered, not read twice
            self.assertEqual(len([x for x in SEEN if 'max_nodes=1' in x[0]]), len(singles))
        finally:
            QUERY['data'] = None
        by_id = {n['id']: n for n in out['evidence']}
        self.assertEqual(sorted(by_id), ['Cysteine', 'Pyrazine', 'Reaction', 'Unlisted thing'])
        self.assertEqual((by_id['Reaction']['type'], by_id['Reaction']['description'], by_id['Reaction']['source_ids'], by_id['Reaction']['papers']),
                         ('process', 'Maillard browning step', ['chunk-1', 'chunk-2'], ['paperA.pdf', 'paperB.pdf']))
        self.assertEqual((by_id['Pyrazine']['type'], by_id['Pyrazine']['papers']), ('', []))        # LightRAG's placeholders are not shown as facts
        # an end of a link that the search did not list is read on its own: full record when LightRAG has it, the name alone otherwise
        self.assertEqual((by_id['Cysteine']['type'], by_id['Cysteine']['description'], by_id['Cysteine']['papers']), ('chemical', 'Sulfur amino acid precursor', ['paperC.pdf']))
        self.assertEqual((by_id['Unlisted thing']['description'], by_id['Unlisted thing']['source_ids']), ('', []))
        self.assertEqual(len(singles), 2); self.assertTrue(all('max_depth=1' in x for x in singles))
        self.assertEqual(sorted(e['id'] for e in out['map']['edges']), ['Cysteine-Reaction', 'Pyrazine-Reaction'])   # LightRAG's own link IDs, once each
        self.assertFalse(out['map']['edges'][0]['directed']); self.assertEqual(out['map']['stages']['Precursors'], ['Cysteine'])
        self.assertEqual(out['retrieval'], 'lightrag_query'); self.assertEqual(out['map']['graph_version'], g.dispatch('status', {}, '', None)['graph_version'])
        self.assertIn('PASSAGE-TEXT', prompts[-1]); self.assertNotIn('PASSAGE-TEXT', json.dumps(out))
        self.assertEqual(self.downloads(), [])
        post = [x for x in SEEN if x[0] == '/query/data'][0][2]                                    # the search text travels as the keywords,
        self.assertEqual((post['hl_keywords'], post['ll_keywords']), (['how do roasted notes form'], ['how do roasted notes form']))   # so LightRAG asks no model for them
        with patch.dict(os.environ, {'KG_ORACLE_REMOTE_OWN_KEYWORDS': '0'}):
            QUERY['data'] = FOUND
            try:
                g.select_lean('switch', [])
            finally:
                QUERY['data'] = None
        self.assertNotIn('hl_keywords', [x for x in SEEN if x[0] == '/query/data'][-1][2])

    def test_nothing_found_is_an_answer_beyond_the_graph_or_a_plain_no_match(self):
        QUERY['data'] = {'entities': [], 'relationships': [], 'chunks': []}
        try:
            out = g.dispatch('ask', {'question': 'grilling a steak'}, SESSION, lambda p: json.dumps({'answer': 'General knowledge.', 'ingredient_question': False,
                                                                                                    'stages': None, 'relation_ids': None, 'supplemented': True}))
            with patch.dict(os.environ, {'KG_ORACLE_SUPPLEMENT': '0'}):
                closed = g.dispatch('ask', {'question': 'grilling a steak'}, SESSION, lambda p: self.fail('model should not run'))
        finally:
            QUERY['data'] = None
        self.assertEqual((out['evidence'], out['map'], out['supplemented']), ([], None, True)); self.assertIn('General knowledge', out['answer'])
        self.assertIn('no matching evidence', closed['answer']); self.assertEqual(self.downloads(), [])

    def test_when_the_search_by_meaning_does_not_answer_entity_names_are_matched(self):
        """2026-12-02 on staging: LightRAG's search did not answer and the person got no answer at all."""
        model = lambda p: json.dumps({'answer': 'ok [Reaction]', 'ingredient_question': True, 'focus': 'Reactions', 'title': 't',
                                      'stages': {'Precursors': ['Ingredient'], 'Reactions': ['Reaction']}, 'relation_ids': ['Ingredient-Reaction']})
        out = g.dispatch('ask', {'question': 'Which reaction gives the roasted note?'}, SESSION, model)   # the stand-in answers 500 to /query/data
        self.assertEqual(out['retrieval'], 'keyword'); self.assertEqual(sorted(n['id'] for n in out['evidence']), ['Ingredient', 'Reaction'])
        self.assertEqual(out['evidence'][0]['papers'], ['paperA.pdf']); self.assertEqual([e['id'] for e in out['map']['edges']], ['Ingredient-Reaction'])
        words = sorted(parse_qs(urlsplit(x[0]).query)['q'][0] for x in SEEN if x[0].startswith('/graph/label/search'))
        self.assertEqual(words, ['gives', 'note', 'reaction', 'roasted'])                              # filler words are not searched
        self.assertEqual(self.downloads(), [])
        self.assertIsNone(g.select_by_name('zzzz qqqq', []))                                           # no entity name matches

    def test_lightrag_out_of_reach_is_said_plainly(self):
        def no_route(*a, **k):
            raise RuntimeError('The hosted graph is unreachable. It may be starting; retry shortly.')
        with patch.object(g, 'remote_fetch', no_route), self.assertRaisesRegex(RuntimeError, 'knowledge graph search is not answering'):
            g.dispatch('ask', {'question': 'ingredient reaction'}, SESSION, lambda p: self.fail('model should not run'))

    def test_switches_bring_back_the_whole_graph(self):
        self.assertTrue(g.lean_on())
        for switch in ({'KG_ORACLE_REMOTE_WHOLE_GRAPH': '1'}, {'KG_ORACLE_REMOTE_QUERY': '0'}):   # keyword matching needs every record
            with patch.dict(os.environ, switch):
                self.assertFalse(g.lean_on())
        with patch.dict(os.environ, {'KG_ORACLE_REMOTE_URL': ''}):
            self.assertFalse(g.lean_on())                                                          # a local graph file is read whole


class OneReadTests(RemoteTests):
    """Requests that arrive while the graph is being read must not each start their own read (2026-12-02: three
    overlapping whole-graph downloads needed over 500 MB and restarted the staging server)."""
    test_status_maps_graph_and_flags_truncation = test_edges_are_undirected_and_cached = None
    test_ask_uses_hosted_records_only = test_ask_retrieves_through_lightrag_and_keeps_passages_server_side = None
    test_retrieval_fault_falls_back_to_keywords = test_wrong_key_is_a_clear_error = None
    test_refuses_plain_http_remote_short_key_and_embedded_creds = None

    def together(self, call, n=6):
        results, threads = [], [threading.Thread(target=lambda: results.append(call())) for _ in range(n)]
        [t.start() for t in threads]; [t.join() for t in threads]
        return results

    def test_overlapping_requests_share_one_download(self):
        SLOW['seconds'] = 0.4
        first = self.together(g.graph)
        self.assertEqual(len([x for x in SEEN if x[0].startswith('/graphs')]), 1); self.assertTrue(all(r is first[0] for r in first))
        g.CACHE['fetched'] = 0                                   # the copy is now too old
        started = time.time(); again = self.together(g.graph)
        self.assertEqual(len([x for x in SEEN if x[0].startswith('/graphs')]), 2)                  # one refresh ...
        self.assertEqual(len([r for r in again if r is first[0]]), 5)                              # ... the other five answered from the previous copy
        self.assertLess(time.time() - started, 2.0)

    def test_overlapping_status_requests_share_one_overview(self):
        SLOW['seconds'] = 0.4
        with patch.dict(os.environ, {'KG_ORACLE_REMOTE_WHOLE_GRAPH': '0'}):
            seen = self.together(lambda: g.dispatch('status', {}, '', None))
        self.assertTrue(all(s['ready'] and s['nodes'] == 3 for s in seen))
        self.assertEqual(len([x for x in SEEN if x[0] == '/graph/label/list']), 1)


if __name__ == '__main__': unittest.main()


class ExplorerUrlTests(unittest.TestCase):
    """The address behind the page's "Open the full knowledge graph" button (2026-11-22)."""

    def url(self, **env):
        import graph_oracle as module
        clean = {k: v for k, v in os.environ.items() if not k.startswith('KG_ORACLE_')}
        with patch.dict(os.environ, {**clean, **env}, clear=True):
            return module.explorer_url()

    def test_hosted_graph_points_at_its_own_viewer_without_any_secret(self):
        out = self.url(KG_ORACLE_REMOTE_URL='https://graph.example.org/', KG_ORACLE_REMOTE_API_KEY='k' * 40)
        self.assertEqual(out, 'https://graph.example.org/webui/')
        self.assertNotIn('k' * 40, out)

    def test_explicit_address_wins(self):
        self.assertEqual(self.url(KG_ORACLE_REMOTE_URL='https://graph.example.org', KG_ORACLE_EXPLORER_URL='https://kg.example.org/view'),
                         'https://kg.example.org/view')

    def test_nothing_unsafe_or_local_is_ever_offered(self):
        self.assertIsNone(self.url())                                                     # local graph file: no button
        for bad in ('http://graph.example.org', 'https://user:pw@graph.example.org', 'https://graph.example.org/?key=1',
                    'javascript:alert(1)', 'http://127.0.0.1:9621'):
            self.assertIsNone(self.url(KG_ORACLE_EXPLORER_URL=bad), bad)
        self.assertIsNone(self.url(KG_ORACLE_REMOTE_URL='http://127.0.0.1:9621'))         # loopback sandbox: nothing public to open
