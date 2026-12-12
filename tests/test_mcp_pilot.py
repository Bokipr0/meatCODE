"""Boundary checks without network access or model calls."""
import unittest
from unittest.mock import patch
from server.mcp_pilot.backend import Backend

class MCPBoundaries(unittest.TestCase):
    def test_bad_queries_never_open_database(self):
        b=Backend()
        with patch.object(b,'db',side_effect=AssertionError('database should not open')):
            for query in ['', ' ', 'x'*1001]:
                with self.assertRaises(ValueError):b.search(query)
            for limit in [0,11,True,1.2]:
                with self.assertRaises(ValueError):b.graph_search('Maillard',limit)

    def test_bad_ids_never_open_database(self):
        b=Backend()
        with patch.object(b,'db',side_effect=AssertionError('database should not open')):
            for ident in ['../.env','1; SELECT password','１２','1'*11]:
                with self.assertRaises(ValueError):b.fetch(ident)

    def test_publisher_url_fallback(self):
        source=Backend.source({'id':1,'url':'javascript:alert(1)','doi':None})
        self.assertTrue(source['url'].startswith('https://meatcode-oracle.onrender.com/'))
        self.assertEqual(Backend.source({'id':2,'url':None,'doi':'10.1234/test'})['url'],'https://doi.org/10.1234/test')

    def test_explicit_lexical_graph_does_not_embed(self):
        from server import lightrag_retrieval as graph
        def run(sql,args=()):
            if 'to_regclass' in sql:return [{'installed':True}]
            if 'FROM lightrag_demo.batches' in sql:return [{'batch_id':'test','created_at':None,'embedding_model':'test','embedding_dimension':1024,'manifest':{'expected_counts':{}},'review_state':'extracted_demo'}]
            return []
        with patch.object(graph,'embedding',side_effect=AssertionError('No model call')):
            result=graph.search('Maillard cysteine',run,use_vectors=False)
        self.assertEqual(result['mode'],'lexical_graph')
        self.assertEqual(result['embedding_issue'],'not_requested')
        self.assertEqual(result['items'],[])

class GraphOracleEngine(unittest.TestCase):
    """search_knowledge_graph through the Graph Oracle's retrieval. A stand-in engine: no network."""
    FOUND = dict(retrieval='lightrag_query',
        nodes=[dict(id='Cysteine', name='Cysteine', type='precursor', description='C' * 4000, papers=['doi-1.txt'], source_ids=['chunk-1'], evidence_state='extracted'),
               dict(id='Ribose', name='Ribose', type='', description='A reducing sugar.', papers=[], source_ids=[], evidence_state='extracted')],
        edges=[dict(id='Cysteine-Ribose', source='Cysteine', target='Ribose', description='R' * 4000, keywords='maillard', source_ids=['chunk-1'], evidence_state='extracted', directed=False),
               dict(id='Cysteine-Ghost', source='Cysteine', target='Ghost', description='dangling', keywords='', source_ids=[], evidence_state='extracted', directed=False)],
        passages=[dict(paper='doi-1.txt', text='Verbatim paper text. ' * 200)], feedback=[])

    def engine(self, found=None, error=None):
        calls = []
        class Engine:
            @staticmethod
            def find_evidence(wanted, feedback):
                calls.append((wanted, feedback))
                if error: raise error
                return dict(found or GraphOracleEngine.FOUND)
            @staticmethod
            def graph_version(): return 'v-test'
        return Engine, calls

    def search(self, limit=5, env=None, **kw):
        engine, calls = self.engine(**kw)
        with patch.dict('os.environ', env or {}, clear=False), patch.object(Backend, 'engine', staticmethod(lambda: engine)):
            return Backend().graph_search('  cysteine ribose meaty aroma ', limit), calls

    def test_the_engine_is_asked_exactly_as_the_graph_oracle_asks_it(self):
        out, calls = self.search()
        self.assertEqual(calls, [('cysteine ribose meaty aroma', [])])
        self.assertEqual((out['status'], out['engine'], out['mode'], out['graph_version']), ('ok', 'graph_oracle', 'lightrag_query', 'v-test'))
        self.assertEqual([e['id'] for e in out['entities']], ['Cysteine', 'Ribose'])
        self.assertEqual([r['id'] for r in out['relations']], ['Cysteine-Ribose'])       # a relation to an entity not returned is left out
        self.assertFalse(out['relations'][0]['directed'])

    def test_limit_five_gives_what_the_oracle_model_reads_and_lower_limits_give_less_text(self):
        full, _ = self.search(5)
        self.assertEqual((len(full['entities'][0]['description']), len(full['relations'][0]['description'])), (1500, 1000))
        short, _ = self.search(1)
        self.assertEqual((len(short['entities'][0]['description']), len(short['relations'][0]['description'])), (300, 200))
        self.assertEqual([e['id'] for e in short['entities']], [e['id'] for e in full['entities']])   # never different entities

    def test_paper_text_is_returned_by_default_and_the_owner_can_switch_it_off(self):
        import os
        with patch.dict('os.environ', {}, clear=False):
            os.environ.pop('MCP_GRAPH_PASSAGES', None)
            self.assertTrue(Backend.passages_allowed())                               # on unless switched off
            default, _ = self.search()
        self.assertEqual((len(default['passages']), default['passages_withheld']), (1, 0))
        self.assertIn('never quote more than a short phrase', default['notice'])
        out, _ = self.search(env={'MCP_GRAPH_PASSAGES': '0'})
        self.assertEqual((out['passages'], out['passages_found'], out['passages_withheld']), ([], 1, 1))
        self.assertNotIn('Verbatim paper text', repr(out))
        self.assertIn('withheld', out['notice'])
        shown, _ = self.search(env={'MCP_GRAPH_PASSAGES': '1'})
        self.assertEqual(len(shown['passages']), 1)
        self.assertEqual(len(shown['passages'][0]['text']), 1800)
        self.assertEqual(shown['passages_withheld'], 0)

    def test_an_unreachable_graph_is_reported_in_plain_words_not_raised(self):
        out, _ = self.search(error=RuntimeError('The knowledge graph search is not answering right now. Ask again in a minute.'))
        self.assertEqual((out['status'], out['entities'], out['relations']), ('unavailable', [], []))
        self.assertIn('not answering', out['notice'])

    def test_name_match_fallback_is_labelled(self):
        out, _ = self.search(found=dict(self.FOUND, retrieval='keyword', passages=[]))
        self.assertEqual(out['mode'], 'keyword')
        self.assertIn('entity names matched', out['retrieval'])

    def test_bad_input_never_reaches_the_engine(self):
        engine, calls = self.engine()
        with patch.object(Backend, 'engine', staticmethod(lambda: engine)):
            for query, limit in (('', 5), ('x' * 1001, 5), ('Maillard', 0), ('Maillard', 11), ('Maillard', True)):
                with self.assertRaises(ValueError): Backend().graph_search(query, limit)
        self.assertEqual(calls, [])

    def test_without_the_hosted_graph_the_earlier_demo_path_is_used(self):
        with patch.dict('os.environ', {'KG_ORACLE_REMOTE_URL': ''}, clear=False):
            self.assertIsNone(Backend.engine())
        with patch.dict('os.environ', {'KG_ORACLE_REMOTE_URL': 'https://graph.example', 'KG_ORACLE_REMOTE_API_KEY': 'k' * 40, 'MCP_GRAPH_ENGINE': '0'}, clear=False):
            self.assertIsNone(Backend.engine())                                          # the owner's off switch

    def test_with_the_hosted_graph_configured_the_real_engine_module_is_used(self):
        with patch.dict('os.environ', {'KG_ORACLE_REMOTE_URL': 'https://graph.example', 'KG_ORACLE_REMOTE_API_KEY': 'k' * 40}, clear=False):
            import os
            for name in ('MCP_GRAPH_ENGINE', 'KG_ORACLE_REMOTE_WHOLE_GRAPH', 'KG_ORACLE_REMOTE_QUERY'):
                os.environ.pop(name, None)
            engine = Backend.engine()
        self.assertEqual(engine.__name__, 'graph_oracle')
        self.assertTrue(callable(engine.find_evidence) and callable(engine.select_lean) and callable(engine.select_by_name))

    def test_the_tool_keeps_its_name_and_says_what_it_searches(self):
        import asyncio
        from server.mcp_pilot.main import create_server
        tools = asyncio.run(create_server(Backend()).list_tools())
        self.assertEqual([t.name for t in tools], ['search', 'fetch', 'search_knowledge_graph'])
        self.assertIn('Graph Oracle', [t.description for t in tools if t.name == 'search_knowledge_graph'][0])


if __name__=='__main__':unittest.main()
