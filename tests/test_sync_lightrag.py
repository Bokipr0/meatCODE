# Last updated: 2026-11-22 UTC · Claude (Sonnet 5.5) · tests for the LightRAG→Neon sync planning (no network, no Postgres)
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'pipeline'))
import sync_lightrag_to_neon as sync  # noqa: E402

DIM = 1024
VEC = [0.01] * DIM


def graphml(nodes, edges):
    nodes = [(i, d, s.replace('<', '&lt;').replace('>', '&gt;')) for i, d, s in nodes]
    keys = ''.join(f'<key id="{k}" for="{f}" attr.name="{n}" attr.type="string"/>' for k, f, n in [
        ('n0', 'node', 'entity_type'), ('n1', 'node', 'description'), ('n2', 'node', 'source_id'),
        ('e0', 'edge', 'description'), ('e1', 'edge', 'keywords'), ('e2', 'edge', 'weight'), ('e3', 'edge', 'source_id')])
    ns = ''.join(f'<node id="{i}"><data key="n0">t</data><data key="n1">{d}</data><data key="n2">{s}</data></node>'
                 for i, d, s in nodes)
    es = ''.join(f'<edge source="{a}" target="{b}"><data key="e0">{d}</data><data key="e1">k</data>'
                 f'<data key="e2">1</data><data key="e3">{s}</data></edge>' for a, b, d, s in edges)
    return f'<?xml version="1.0"?><graphml xmlns="http://graphml.graphdrawing.org/xmlns">{keys}<graph>{ns}{es}</graph></graphml>'


def make_workspace(root, desc_a='about A', statuses=None):
    ws = Path(root) / 'LightRAG'
    st = ws / 'rag_storage'
    st.mkdir(parents=True)
    (ws / 'inputs/__parsed__').mkdir(parents=True)
    (ws / '.env').write_text('EMBEDDING_MODEL=bge-m3:latest\nEMBEDDING_DIM=1024\n')
    # docA is a paper (ledger knows it); docB is a profile text with no DOI.
    status = statuses or {'docA': {'status': 'processed', 'file_path': 'doi-aaa.txt'},
                          'docB': {'status': 'processed', 'file_path': 'kfo-profile.txt'}}
    (st / 'kv_store_doc_status.json').write_text(json.dumps(status))
    (st / 'kv_store_text_chunks.json').write_text(json.dumps({
        'c1': {'full_doc_id': 'docA', 'chunk_order_index': 0}, 'c2': {'full_doc_id': 'docB', 'chunk_order_index': 0}}))
    (st / 'graph_chunk_entity_relation.graphml').write_text(graphml(
        [('A', desc_a, 'c1'), ('B', 'about B', 'c1'), ('C', 'about C', 'c1<SEP>c2'), ('D', 'about D', 'c2')],
        [('A', 'B', 'a-b', 'c1'), ('B', 'C', 'b-c', 'c1')]))
    rows = [{'__id__': f'ent-{n}', 'entity_name': n, 'content': f'{n}\nabout', 'vector': VEC,
             'source_id': s} for n, s in [('A', 'c1'), ('B', 'c1'), ('C', 'c1<SEP>c2'), ('D', 'c2')]]
    (st / 'vdb_entities.json').write_text(json.dumps({'embedding_dim': DIM, 'data': rows}))
    (st / 'vdb_relationships.json').write_text(json.dumps({'embedding_dim': DIM, 'data': [
        {'__id__': 'rel-ab', 'src_id': 'A', 'tgt_id': 'B', 'content': 'A B', 'vector': VEC, 'source_id': 'c1'},
        {'__id__': 'rel-bc', 'src_id': 'B', 'tgt_id': 'C', 'content': 'B C', 'vector': VEC, 'source_id': 'c1'}]}))
    ledger = Path(root) / 'papers.sqlite'
    con = sqlite3.connect(ledger)
    con.execute('CREATE TABLE papers (source_id TEXT, paper_doi TEXT, status TEXT)')
    con.execute("INSERT INTO papers VALUES ('doi-aaa.txt','https://doi.org/10.1/AAA','processed')")
    con.execute("INSERT INTO papers VALUES ('doi-dup.txt','10.1/dup','duplicate')")
    con.commit()
    con.close()
    return ws, ledger


class SyncPlanTests(unittest.TestCase):
    def plan(self, **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ws, ledger = make_workspace(tmp.name, **kw)
        docs, skips = sync.document_dois(ws, ledger)
        mapped = {k: dict(v, source_id=7) for k, v in docs.items()}
        return ws, docs, skips, mapped

    def test_ledger_maps_paper_and_profile_text_is_skipped(self):
        _, docs, skips, _ = self.plan()
        self.assertEqual(docs, {'docA': {'doi': '10.1/aaa', 'via': 'worker_ledger'}})   # DOI normalised
        self.assertEqual(skips, {'docB': 'no_readable_tei'})

    def test_only_fully_mapped_items_are_synced(self):
        ws, _, skips, mapped = self.plan()
        p = sync.build_payload(ws, mapped, skips)
        self.assertEqual(set(p['entities']), {'A', 'B'})            # C cites unmapped c2; D is all unmapped
        self.assertEqual([r['item_id'] for r in p['records'] if r['kind'] == 'relation'], ['rel-ab'])
        counts = p['manifest']['expected_counts']
        self.assertEqual(counts, {'documents': 1, 'chunks': 1, 'entities': 2, 'relations': 1,
                                  'embeddings': 3, 'evidence': 3})
        self.assertEqual(p['manifest']['skipped']['partially_mapped_items'], {'entity': 1})
        self.assertEqual(p['manifest']['skipped']['items']['relation_endpoint_not_synced'], 1)
        self.assertTrue(all(len(e) == 3 and e[0] == p['batch'] for e in p['evidence']))
        self.assertEqual(p['manifest']['review_state'], 'extracted_demo')

    def test_batch_id_is_stable_and_changes_with_content(self):
        ws, _, skips, mapped = self.plan()
        first = sync.build_payload(ws, mapped, skips)['batch']
        self.assertEqual(first, sync.build_payload(ws, mapped, skips)['batch'])
        ws2, _, skips2, mapped2 = self.plan(desc_a='A was edited')
        self.assertNotEqual(first, sync.build_payload(ws2, mapped2, skips2)['batch'])

    def test_busy_while_lightrag_is_processing(self):
        with self.assertRaises(sync.Busy):
            self.plan(statuses={'docA': {'status': 'processing', 'file_path': 'doi-aaa.txt'}})

    def test_failed_document_is_reported_not_synced(self):
        _, docs, skips, _ = self.plan(statuses={'docA': {'status': 'processed', 'file_path': 'doi-aaa.txt'},
                                                'docB': {'status': 'failed', 'file_path': 'x.txt'}})
        self.assertEqual(skips, {'docB': 'failed_in_lightrag'})

    def test_refuses_non_dev_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = Path(tmp) / '.env'
            env.write_text('DATABASE_URL=postgresql://u:p@ep-blue-moon-x.neon.tech/neondb\n')
            with self.assertRaises(ValueError):
                sync.connect(env)
            self.assertEqual(sync.run(env_file=env, apply=True), {'status': 'refused_not_dev_endpoint'})


if __name__ == '__main__':
    unittest.main()
