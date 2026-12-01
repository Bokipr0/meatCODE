#!/usr/bin/env python3
# Last updated: 2026-11-22 UTC · Claude (Sonnet 5.5) · incremental LightRAG→Neon dev sync (snapshot batch per change, mapped documents only)
"""Keep Neon dev's `lightrag_demo` projection in step with the LightRAG graph.

python3 pipeline/sync_lightrag_to_neon.py                 # dry run: reads Neon (SELECT only), writes nothing
python3 pipeline/sync_lightrag_to_neon.py --apply         # write a new snapshot batch if the graph changed

How it works (decided with Lior, 2026-11-22):
  * DEV ONLY. The target host must be the dev endpoint; prod is refused.
  * Only documents with a verified DOI -> exactly-one Neon `sources` row are synced. DOIs come from the
    GROBID worker ledger (LightRAG file_path `doi-<hash>.txt`) or, for older files, the parsed TEI header.
  * A node/edge is synced only when ALL of its evidence chunks belong to mapped documents, so every
    cited chunk resolves to a real Neon source. Everything else is counted in the report, never written.
  * Each change writes one complete, immutable snapshot batch (retrieval always searches the newest batch).
    The batch id is a content hash, so an unchanged graph is a no-op. Only the newest --keep batches stay.
  * Existing vectors are copied (BGE-M3, 1024-d); nothing is re-embedded. No raw chunk text is uploaded.
  * Skipped while LightRAG is still processing a document, and refuses to shrink the searchable graph
    unless --allow-shrink is given.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'pipeline'))
import import_lightrag_demo as base  # noqa: E402  (reuses vector decoding, migration, helpers)

DEV_ENDPOINT = 'ep-morning-sound'
DEFAULT_WORKSPACE = Path.home() / 'LightRAG'
DEFAULT_LEDGER = ROOT / 'data/grobid/batch/papers.sqlite'
STORAGE_FILES = ['graph_chunk_entity_relation.graphml', 'kv_store_doc_status.json', 'kv_store_text_chunks.json',
                 'vdb_entities.json', 'vdb_relationships.json']
LOCK_KEY = 'meatcode_lightrag_demo_import'      # same lock as the one-off importer


class Busy(Exception):
    """LightRAG is still processing a document; the files are mid-write."""


def document_dois(workspace, ledger):
    """processed LightRAG documents -> ({doc_id: {doi, via}}, {doc_id: reason})."""
    storage = workspace / 'rag_storage'
    statuses = base.load(storage / 'kv_store_doc_status.json')
    busy = [k for k, v in statuses.items() if v.get('status') not in ('processed', 'failed')]
    if busy:
        raise Busy(str(len(busy)))
    by_source = {}
    if ledger and Path(ledger).exists():
        con = sqlite3.connect(f'file:{ledger}?mode=ro', uri=True)
        try:
            by_source = {s: base.normal_doi(d) for s, d in con.execute(
                "SELECT source_id, paper_doi FROM papers WHERE source_id IS NOT NULL "
                "AND paper_doi IS NOT NULL AND status='processed'")}
        finally:
            con.close()
    ns = {'t': 'http://www.tei-c.org/ns/1.0'}
    docs, skipped = {}, {}
    for key, row in statuses.items():
        if row.get('status') != 'processed':
            skipped[key] = 'failed_in_lightrag'
            continue
        name = Path(row.get('file_path') or '').name
        if name in by_source and by_source[name]:
            docs[key] = {'doi': by_source[name], 'via': 'worker_ledger'}
            continue
        tei = workspace / 'inputs/__parsed__' / name
        try:
            header = ET.parse(tei).getroot().find('t:teiHeader', ns)
            dois = {base.normal_doi(x.text) for x in header.findall('.//t:idno', ns)
                    if x.get('type', '').lower() == 'doi' and x.text} if header is not None else set()
        except (OSError, ET.ParseError):
            skipped[key] = 'no_readable_tei'
            continue
        if len(dois) == 1:
            docs[key] = {'doi': dois.pop(), 'via': 'tei_header'}
        else:
            skipped[key] = 'no_unambiguous_doi'
    return docs, skipped


def resolve_sources(cur, docs):
    """Keep only docs whose DOI matches exactly one Neon source. Returns (mapped, skipped)."""
    mapped, skipped = {}, {}
    for key, meta in docs.items():
        cur.execute("SELECT id FROM sources WHERE lower(regexp_replace(btrim(doi), "
                    "'^https?://(dx\\.)?doi.org/', '')) = %s", (meta['doi'],))
        ids = cur.fetchall()
        if len(ids) == 1:
            mapped[key] = dict(meta, source_id=ids[0][0])
        else:
            skipped[key] = 'doi_not_in_sources' if not ids else 'doi_matches_several_sources'
    return mapped, skipped


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def build_payload(workspace, mapped, doc_skips=None, require_all_mapped=True):
    storage = workspace / 'rag_storage'
    hashes = {n: base.digest(storage / n) for n in STORAGE_FILES}
    config = base.dotenv(workspace / '.env')
    if config.get('EMBEDDING_MODEL') != 'bge-m3:latest' or int(config.get('EMBEDDING_DIM', '0')) != 1024:
        raise ValueError('This sync expects the BGE-M3 1024-dimensional workspace')
    if config.get('EMBEDDING_QUERY_PREFIX', '').strip() or config.get('EMBEDDING_DOCUMENT_PREFIX', '').strip():
        raise ValueError('Nonempty embedding prefixes require an explicit query adapter')
    chunks_all = base.load(storage / 'kv_store_text_chunks.json')
    chunks = {k: v for k, v in chunks_all.items() if v.get('full_doc_id') in mapped}
    ns = {'g': 'http://graphml.graphdrawing.org/xmlns'}
    graph = ET.parse(storage / 'graph_chunk_entity_relation.graphml').getroot()
    keys = {x.get('id'): x.get('attr.name') for x in graph.findall('g:key', ns)}

    def attrs(row):
        return {keys[x.get('key')]: x.text or '' for x in row.findall('g:data', ns)}
    entities = {x.get('id'): attrs(x) for x in graph.findall('.//g:node', ns)}
    edges, parallel = {}, set()
    for row in graph.findall('.//g:edge', ns):
        pair = tuple(sorted((row.get('source'), row.get('target'))))
        if pair in edges:
            parallel.add(pair)
        edges[pair] = attrs(row)

    skip = Counter()
    partial = Counter()

    def evidence_ok(ref_list, label):
        if not ref_list:
            skip[label + '_no_evidence'] += 1
            return False
        inside = [c for c in ref_list if c in chunks]
        if len(inside) == len(ref_list):
            return True
        if inside:
            partial[label] += 1
        skip[label + '_evidence_not_fully_mapped'] += 1
        return False

    def vector(row, label):
        try:
            return base.vector_literal(base.vector_values(row['vector']))
        except Exception:
            skip[label + '_bad_vector'] += 1
            return None

    records, evidence, entity_rows, kept_entities = [], [], {}, set()
    vdb_e = base.load(storage / 'vdb_entities.json')
    vdb_r = base.load(storage / 'vdb_relationships.json')
    if vdb_e.get('embedding_dim') != 1024 or vdb_r.get('embedding_dim') != 1024:
        raise ValueError('Embedding dimension mismatch')
    for row in vdb_e['data']:
        name = row.get('entity_name')
        if name not in entities:
            skip['entity_not_in_graph'] += 1
            continue
        graph_refs, vec_refs = base.refs(entities[name].get('source_id')), base.refs(row.get('source_id'))
        if graph_refs != vec_refs:
            skip['entity_graph_vector_evidence_differ'] += 1
            continue
        content = row.get('content')
        if not isinstance(content, str) or not content.strip():
            skip['entity_empty_content'] += 1
            continue
        if not evidence_ok(graph_refs, 'entity'):
            continue
        literal = vector(row, 'entity')
        if literal is None:
            continue
        kept_entities.add(name)
        entity_rows[name] = entities[name]
        records.append(dict(item_id=row['__id__'], kind='entity', entity_id=name, relation_id=None, content=content,
                            content_sha256=_sha(content), embedding=literal, row=row))
        evidence.extend((row['__id__'], c) for c in graph_refs)
    for row in vdb_r['data']:
        pair = tuple(sorted((row.get('src_id'), row.get('tgt_id'))))
        if pair in parallel:
            skip['relation_parallel_edges'] += 1
            continue
        if pair not in edges or set(pair) - entities.keys():
            skip['relation_not_in_graph'] += 1
            continue
        if not set(pair) <= kept_entities:
            skip['relation_endpoint_not_synced'] += 1
            continue
        graph_refs, vec_refs = base.refs(edges[pair].get('source_id')), base.refs(row.get('source_id'))
        if graph_refs != vec_refs:
            skip['relation_graph_vector_evidence_differ'] += 1
            continue
        content = row.get('content')
        if not isinstance(content, str) or not content.strip():
            skip['relation_empty_content'] += 1
            continue
        if not evidence_ok(graph_refs, 'relation'):
            continue
        literal = vector(row, 'relation')
        if literal is None:
            continue
        records.append(dict(item_id=row['__id__'], kind='relation', entity_id=None, relation_id=row['__id__'],
                            content=content, content_sha256=_sha(content), embedding=literal,
                            row=dict(row, graph=edges[pair])))
        evidence.extend((row['__id__'], c) for c in graph_refs)
    if any(base.digest(storage / n) != h for n, h in hashes.items()):
        raise Busy('workspace changed while preparing')
    digest = hashlib.sha256()
    for r in sorted(records, key=lambda r: r['item_id']):
        extra = json.dumps(entity_rows[r['entity_id']] if r['kind'] == 'entity' else r['row']['graph'],
                           sort_keys=True, default=str)
        digest.update(f"{r['item_id']}|{r['content_sha256']}|{_sha(r['embedding'])}|{_sha(extra)}\n".encode())
    for k in sorted(mapped):
        digest.update(f"{k}|{mapped[k]['source_id']}\n".encode())
    batch = 'lightrag-sync-' + digest.hexdigest()[:20]
    counts = {'documents': len(mapped), 'chunks': len(chunks), 'entities': len(entity_rows),
              'relations': sum(1 for r in records if r['kind'] == 'relation'), 'embeddings': len(records),
              'evidence': len(evidence)}
    manifest = {'kind': 'incremental_sync', 'input_hashes': hashes, 'expected_counts': counts,
                'documents': {k: {'doi': v['doi'], 'via': v['via']} for k, v in mapped.items()},
                'embedding_model': config['EMBEDDING_MODEL'], 'document_prefix': '', 'query_prefix': '',
                'embedding_revision': 'historical_digest_unknown',
                'vector_encoding': 'copied without regeneration', 'review_state': 'extracted_demo',
                'raw_chunk_text_uploaded': False,
                'skipped': {'documents': dict(Counter((doc_skips or {}).values())), 'items': dict(skip),
                            'partially_mapped_items': dict(partial),
                            'graph_totals': {'entities': len(entities), 'relations': len(edges)}}}
    return dict(batch=batch, docs=mapped, chunks=chunks, entities=entity_rows, records=records,
                evidence=[(batch, i, c) for i, c in evidence], manifest=manifest)


def connect(env_file):
    import psycopg2
    url = base.dotenv(env_file).get('DATABASE_URL', '')
    if DEV_ENDPOINT not in url.split('@')[-1]:
        raise ValueError('Refusing: target is not the Neon dev endpoint')
    return psycopg2.connect(url, connect_timeout=15)


def plan(workspace, ledger, cur):
    docs, doc_skips = document_dois(workspace, ledger)
    mapped, more = resolve_sources(cur, docs)
    doc_skips.update(more)
    if not mapped:
        raise ValueError('No document maps to a Neon source')
    return build_payload(workspace, mapped, doc_skips)


def write(cur, payload, keep, allow_shrink):
    from psycopg2.extras import execute_values, Json
    b = payload['batch']
    cur.execute("SET LOCAL statement_timeout = '180s'")
    cur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', (LOCK_KEY,))
    cur.execute('SELECT count(*) FROM sources')
    original_sources = cur.fetchone()[0]
    cur.execute(base.migration_body())
    cur.execute('SELECT manifest FROM lightrag_demo.batches WHERE batch_id=%s', (b,))
    existing = cur.fetchone()
    if existing:
        status = 'unchanged'
    else:
        cur.execute('SELECT manifest FROM lightrag_demo.batches ORDER BY created_at DESC LIMIT 1')
        latest = cur.fetchone()
        new_entities = payload['manifest']['expected_counts']['entities']
        if latest and not allow_shrink and new_entities < latest[0]['expected_counts']['entities']:
            raise ValueError('Refusing to replace the newest batch with a smaller graph (use --allow-shrink)')
        cur.execute('INSERT INTO lightrag_demo.batches(batch_id,embedding_model,embedding_dimension,manifest) '
                    'VALUES(%s,%s,1024,%s)', (b, payload['manifest']['embedding_model'], Json(payload['manifest'])))
        execute_values(cur, 'INSERT INTO lightrag_demo.documents VALUES %s',
                       [(b, k, v['source_id'], v['doi']) for k, v in payload['docs'].items()])
        execute_values(cur, 'INSERT INTO lightrag_demo.chunks VALUES %s',
                       [(b, k, v['full_doc_id'], v.get('chunk_order_index')) for k, v in payload['chunks'].items()])
        execute_values(cur, 'INSERT INTO lightrag_demo.entities VALUES %s',
                       [(b, k, v.get('entity_type'), v.get('description', '')) for k, v in payload['entities'].items()])
        relation_rows = []
        for r in payload['records']:
            if r['kind'] == 'relation':
                row, g = r['row'], r['row']['graph']
                relation_rows.append((b, r['relation_id'], row['src_id'], row['tgt_id'], g.get('description', ''),
                                      g.get('keywords'), float(g.get('weight') or 0)))
        execute_values(cur, 'INSERT INTO lightrag_demo.relations VALUES %s', relation_rows)
        execute_values(cur, 'INSERT INTO lightrag_demo.embeddings(batch_id,item_id,kind,entity_id,relation_id,'
                            'content,content_sha256,embedding) VALUES %s',
                       [(b, r['item_id'], r['kind'], r['entity_id'], r['relation_id'], r['content'],
                         r['content_sha256'], r['embedding']) for r in payload['records']], page_size=100)
        execute_values(cur, 'INSERT INTO lightrag_demo.evidence VALUES %s', payload['evidence'], page_size=500)
        status = 'synced'
    for table, expected in payload['manifest']['expected_counts'].items():
        cur.execute('SELECT count(*) FROM lightrag_demo.' + table + ' WHERE batch_id=%s', (b,))
        if cur.fetchone()[0] != expected:
            raise ValueError('Reconciliation failed for ' + table)
    cur.execute('SELECT count(*) FROM lightrag_demo.embeddings WHERE batch_id=%s AND vector_dims(embedding)<>1024', (b,))
    if cur.fetchone()[0]:
        raise ValueError('Unexpected stored vector dimension')
    cur.execute('SELECT count(*) FROM sources')
    if cur.fetchone()[0] != original_sources:
        raise ValueError('Scientific source count changed unexpectedly')
    pruned = []
    if status == 'synced' and keep > 0:
        cur.execute('SELECT batch_id FROM lightrag_demo.batches ORDER BY created_at DESC, batch_id OFFSET %s', (keep,))
        pruned = [r[0] for r in cur.fetchall() if r[0] != b]
        if pruned:
            for table in ('evidence', 'embeddings', 'relations', 'entities', 'chunks', 'documents', 'batches'):
                cur.execute('DELETE FROM lightrag_demo.' + table + ' WHERE batch_id = ANY(%s)', (pruned,))
    return status, pruned


def run(workspace=DEFAULT_WORKSPACE, env_file=ROOT / '.env.dev', ledger=DEFAULT_LEDGER, apply=False,
        keep=3, allow_shrink=False):
    """Returns a result dict. Never includes exception text (connection errors can carry credentials)."""
    try:
        connection = connect(env_file)
    except ValueError:
        return {'status': 'refused_not_dev_endpoint'}
    except Exception as exc:
        return {'status': 'error', 'where': 'connect', 'error': type(exc).__name__}
    try:
        if not apply:
            connection.set_session(readonly=True)
        with connection:
            with connection.cursor() as cur:
                try:
                    payload = plan(Path(workspace), ledger, cur)
                except Busy:
                    return {'status': 'skipped_lightrag_busy'}
                summary = {'batch_id': payload['batch'], 'counts': payload['manifest']['expected_counts'],
                           'skipped': payload['manifest']['skipped']}
                if not apply:
                    return dict(summary, status='dry_run_no_writes')
                status, pruned = write(cur, payload, keep, allow_shrink)
                return dict(summary, status=status, pruned_batches=pruned)
    except Exception as exc:
        return {'status': 'error', 'error': type(exc).__name__}
    finally:
        connection.close()


def hook(**kwargs):
    """For the GROBID worker: never raises, returns True only when Neon is confirmed in step."""
    try:
        result = run(apply=True, **kwargs)
    except Exception as exc:                       # pragma: no cover - run() already contains its errors
        print(f'lightrag->neon sync failed: {type(exc).__name__}')
        return False
    print('lightrag->neon sync: ' + result['status'])
    return result['status'] in ('synced', 'unchanged')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--workspace', type=Path, default=DEFAULT_WORKSPACE)
    parser.add_argument('--env-file', type=Path, default=ROOT / '.env.dev')
    parser.add_argument('--ledger', type=Path, default=DEFAULT_LEDGER)
    parser.add_argument('--keep', type=int, default=3, help='newest batches to keep (0 = never prune)')
    parser.add_argument('--allow-shrink', action='store_true')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    result = run(args.workspace, args.env_file, args.ledger, args.apply, args.keep, args.allow_shrink)
    print(json.dumps(result, indent=2, default=str))
    return 0 if result['status'] in ('dry_run_no_writes', 'synced', 'unchanged', 'skipped_lightrag_busy') else 1


if __name__ == '__main__':
    sys.exit(main())
