"""One bounded, resumable overnight paper/KFO ingestion run. No canonical writes."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time

import batch_worker as worker
import claims
import ingestion_control

ROOT = worker.ROOT
RUN = ROOT / 'data/grobid/scheduled-20261119'
BATCH = worker.DEFAULT_OUTPUT
API = 'http://127.0.0.1:9621'
END = dt.datetime.fromisoformat('2026-11-20T06:00:00+01:00').timestamp()
KEY = os.environ.get('LIGHTRAG_API_KEY')


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2))
    tmp.replace(path)


def api(method, path, payload=None):
    return worker.api_json(API, method, path, payload, KEY)


def allowed():
    if time.time() >= END or ingestion_control.paused():
        raise RuntimeError('Authorized overnight window is closed')


def originals():
    rows = list(csv.DictReader((RUN/'original-60-papers.csv').open()))
    if len(rows) != 60:
        raise ValueError('The original paper manifest must contain 60 records')
    result = []
    for r in rows:
        p = worker.DEFAULT_INBOX/(r['id']+'.pdf')
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != r['sha256']:
            raise ValueError('An original paper is missing or its checksum changed: '+r['id'])
        result.append(p)
    return result


def prepare_tables():
    """Keep typed source rows; readable profile documents remain rebuildable."""
    from openpyxl import load_workbook
    manifest = json.loads((RUN/'kfo-manifest.json').read_text())
    destination = RUN/'kfo-records'
    docs = destination/'documents'
    docs.mkdir(parents=True, exist_ok=True)
    prepared = []
    for item in manifest['inputs']:
        src = Path(item['staged_path'])
        sha = hashlib.sha256(src.read_bytes()).hexdigest()
        if sha != item['sha256']:
            raise ValueError('Staged KFO workbook checksum mismatch')
        workbook = load_workbook(src, read_only=True, data_only=True)
        sheet = workbook[item['sheet']]
        rows = sheet.iter_rows(min_row=2, max_col=item['columns'], values_only=True)
        headers = list(next(rows))
        if headers != item['headers']:
            raise ValueError('KFO source headers changed')
        groups = {}
        count = 0
        rowfile = destination/(sha+'.rows.jsonl')
        with rowfile.open('w') as stream:
            for rownum, values in enumerate(rows, 3):
                if not any(v is not None for v in values):
                    continue
                record = {'source_id':f'kfo:{sha}:Sheet1:{rownum}',
                    'workbook':src.name, 'workbook_sha256':sha, 'sheet':'Sheet1',
                    'source_row':rownum, 'headers':headers, 'values':list(values),
                    'review_status':'candidate'}
                stream.write(json.dumps(record,ensure_ascii=False,allow_nan=False)+'\n')
                count += 1
                # One food profile per document; odorants are bounded 32-record groups.
                group = str(values[0]) if item['columns']==13 else str((count-1)//32)
                groups.setdefault(group, []).append(record)
        workbook.close()
        if count != item['data_rows']:
            raise ValueError('KFO source row inventory mismatch')
        for group, records in groups.items():
            kind = 'profile' if item['columns']==13 else 'odorants'
            source = f'kfo-{sha[:20]}-{kind}-{group}.txt'
            body = ('KFO-Atlas provided dataset. Candidate evidence, not independently validated.\n'
                    'Table co-occurrence and OAV values do not establish causation. '
                    'Unknown units remain unknown; preserve reported units and qualifiers.\n'
                    'Original column labels and row-level source IDs follow.\n')
            body += '\n'.join(json.dumps(r,ensure_ascii=False,allow_nan=False) for r in records)
            path = docs/source
            path.write_text(body)
            prepared.append({'source_id':source,'body_path':str(path),
                'body_sha256':hashlib.sha256(body.encode()).hexdigest(),
                'kind':kind,'source_rows':len(records)})
    write(destination/'index.json',prepared)
    write(destination/'validation.json',{'source_rows':sum(d['source_rows'] for d in prepared),
        'documents':len(prepared),'profiles':sum(d['kind']=='profile' for d in prepared),
        'odorant_rows':sum(d['source_rows'] for d in prepared if d['kind']=='odorants'),
        'input_checksums_verified':True,'original_values_preserved':True})
    return prepared


def download_citations():
    """Reuse the previously verified resolver, with a separate resumable ledger."""
    helper=ROOT/'data/grobid/acquisition-20261118/acquire.py'
    spec=importlib.util.spec_from_file_location('meatcode_pdf_acquisition',helper)
    acq=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(acq)
    acq.ROOT=RUN/'citation-acquisition'
    acq.ROOT.mkdir(exist_ok=True)
    acq.INBOX=worker.DEFAULT_INBOX/'zz_kfo_citations'
    acq.INBOX.mkdir(exist_ok=True)
    acq.TARGET=100000
    acq.DONE=json.loads((acq.ROOT/'results.json').read_text()) if (acq.ROOT/'results.json').exists() else []
    acq.SAVED={x['id'] for x in acq.DONE if x['status']=='downloaded'}
    acq.HASHES={hashlib.sha256(p.read_bytes()).hexdigest() for p in worker.DEFAULT_INBOX.rglob('*.pdf')}
    previous={x['doi']:x for x in acq.DONE}
    citations=json.loads((RUN/'kfo-cited-dois.json').read_text())
    original_get=acq.get
    for doi in sorted(citations):
        allowed()
        if doi in previous:
            continue
        item={'id':'kfo-'+hashlib.sha256(doi.encode()).hexdigest()[:20],
              'doi':doi,'name':'','cited_source_rows':len(citations[doi])}
        requests={}
        def bounded_get(url,js=False):
            allowed()
            requests[url]=requests.get(url,0)+1
            if requests[url]>2 or sum(requests.values())>16:
                raise ValueError('Public download route repeated or exceeded its bounded attempt budget')
            return original_get(url,js)
        acq.get=bounded_get
        try:
            if doi in acq.EXIST:
                outcome=dict(item,status='skipped',problem='Already available in the original batch or ingestion ledger')
            else:
                path=acq.ROOT/(item['id']+'-openalex.json')
                if path.exists():
                    metadata=json.loads(path.read_text())
                else:
                    try:
                        metadata=acq.get('https://api.openalex.org/works/https://doi.org/'+acq.quote(doi,safe='/'),True)
                    except Exception:
                        crossref=acq.get('https://api.crossref.org/works/'+acq.quote(doi,safe=''),True)['message']
                        metadata={'doi':crossref.get('DOI'),'title':(crossref.get('title') or [''])[0],
                            '_metadata_provider':'Crossref','locations':[
                                {'pdf_url':x['URL']} for x in crossref.get('link',[])
                                if x.get('content-type')=='application/pdf' and x.get('URL')]}
                if acq.doi(metadata.get('doi'))!=doi:
                    raise ValueError('DOI metadata identity mismatch')
                item['name']=metadata.get('title') or metadata.get('display_name') or ''
                if not item['name']:
                    raise ValueError('No verified bibliographic title')
                write(path,metadata)
                outcome=acq.fetch(acq.resolve(item))
        except Exception as e:
            outcome=dict(item,status='unavailable',problem=type(e).__name__+': '+str(e)[:120])
        acq.DONE.append(outcome)
        acq.save()
        write(RUN/'citation-progress.json',{'state':'running','attempted':len(acq.DONE),
            'total':len(citations),'downloaded':sum(x['status']=='downloaded' for x in acq.DONE),
            'reused':sum(x['status']=='skipped' for x in acq.DONE),
            'unavailable':sum(x['status']=='unavailable' for x in acq.DONE)})
    status=json.loads((RUN/'citation-progress.json').read_text())
    status['state']='finished'
    write(RUN/'citation-progress.json',status)


def busy():
    status=api('GET','/documents/pipeline_status')
    return bool(status.get('busy'))


def tables_ledger():
    db=sqlite3.connect(RUN/'table-ingestion.sqlite')
    db.row_factory=sqlite3.Row
    db.execute('CREATE TABLE IF NOT EXISTS documents(source_id TEXT PRIMARY KEY,status TEXT,track_id TEXT,reason TEXT)')
    db.commit()
    return db


def table_record(db, source, status, track=None, reason=None):
    db.execute('INSERT INTO documents VALUES(?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET '
        'status=excluded.status,track_id=excluded.track_id,reason=excluded.reason',
        (source,status,track,reason))
    db.commit()


def table_poll(db):
    for row in db.execute("SELECT * FROM documents WHERE status IN ('submitted','failed') AND track_id IS NOT NULL").fetchall():
        result=api('GET','/documents/track_status/'+row['track_id'])
        statuses={x.get('status') for x in result.get('documents',[])}
        if 'processed' in statuses:
            table_record(db,row['source_id'],'processed',row['track_id'])
        elif 'failed' in statuses:
            table_record(db,row['source_id'],'failed',row['track_id'],'LightRAG reported failed')


def recover_failed(papers,tables):
    """At most one explicit retry per owned track; do not re-upload a failed doc."""
    statuses=json.loads((Path.home()/'LightRAG/rag_storage/kv_store_doc_status.json').read_text())
    failed=[d for d in statuses.values() if d.get('status')=='failed']
    if not failed:
        return False
    owned={r[0] for r in papers.execute('SELECT track_id FROM papers WHERE track_id IS NOT NULL')}
    owned.update(r[0] for r in tables.execute('SELECT track_id FROM documents WHERE track_id IS NOT NULL'))
    if any(x.get('track_id') not in owned for x in failed):
        raise RuntimeError('Unrelated failed documents prevent a safely scoped bulk retry')
    p=RUN/'retries.json'
    retries=json.loads(p.read_text()) if p.exists() else {}
    tracks={x['track_id'] for x in failed}
    if any(retries.get(t,0)>=1 for t in tracks):
        raise RuntimeError('A document failed again after its explicit retry; queue retained')
    worker.check_runtime_reasoning(api('GET','/health'))
    for t in tracks:retries[t]=retries.get(t,0)+1
    write(p,retries)
    api('POST','/documents/reprocess_failed')
    return True


def table_submit(db, document):
    path=Path(document['body_path']);body=path.read_text()
    if hashlib.sha256(body.encode()).hexdigest()!=document['body_sha256']:
        raise ValueError('Prepared KFO document checksum mismatch')
    # Save intent before any network operation; uncertain outcomes are never retried blindly.
    table_record(db,document['source_id'],'submission_unknown')
    result=api('POST','/documents/text',{'text':body,'file_source':document['source_id']})
    track=result.get('track_id')
    if not track:raise RuntimeError('KFO submission returned no track ID; outcome requires reconciliation')
    table_record(db,document['source_id'],'submitted',track)


def work():
    with (BATCH/'worker.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        papers=worker.connect_ledger(BATCH/'papers.sqlite')
        tables=tables_ledger()
        selected=originals()
        selected_hashes={hashlib.sha256(p.read_bytes()).hexdigest() for p in selected}
        documents=prepare_tables()
        # Pilot one food profile and one bounded odorant group first.
        pilots=[next(x for x in documents if x['kind']==kind) for kind in ['profile','odorants']]
        documents=pilots+[d for d in documents if d not in pilots]
        existing=json.loads(worker.DEFAULT_GRAPH.read_text())
        statuses=json.loads((Path.home()/'LightRAG/rag_storage/kv_store_doc_status.json').read_text())
        for docid,d in existing.items():
            source=d.get('file_path')
            if source and source.startswith('kfo-') and statuses.get(docid,{}).get('status')=='processed':
                table_record(tables,source,'processed',statuses[docid].get('track_id'))
        turns=0
        while True:
            allowed()
            worker.check_runtime_reasoning(api('GET','/health'))
            worker.poll_submitted(papers,API,KEY)
            table_poll(tables)
            if papers.execute("SELECT 1 FROM papers WHERE status='submission_unknown'").fetchone() or tables.execute("SELECT 1 FROM documents WHERE status='submission_unknown'").fetchone():
                raise RuntimeError('An uncertain submission needs reconciliation; no duplicate submitted')
            write(RUN/'ingestion-progress.json',{'state':'running','paper_states':dict(papers.execute('SELECT status,count(*) FROM papers GROUP BY status')),
                'table_states':dict(tables.execute('SELECT status,count(*) FROM documents GROUP BY status')),
                'table_documents_total':len(documents),'updated_at':dt.datetime.now(dt.timezone.utc).isoformat()})
            if busy():
                time.sleep(15);continue
            if recover_failed(papers,tables):
                time.sleep(5);continue
            if papers.execute("SELECT 1 FROM papers WHERE status IN ('submitted','reprocessing')").fetchone() or tables.execute("SELECT 1 FROM documents WHERE status='submitted'").fetchone():
                time.sleep(10);continue
            # Backfill already-ingested claims, without modifying/re-uploading their graph documents.
            backfill=None
            for row in papers.execute("SELECT * FROM papers WHERE status IN ('processed','duplicate') AND body_path IS NOT NULL"):
                if (row['pdf_sha256'] not in selected_hashes
                        and row['track_id']!='insert_20261119_160343_9edb5260'):
                    continue
                if not (BATCH/(row['pdf_sha256']+'.anthropic.claims.json')).exists():
                    backfill=row;break
            if backfill:
                p=Path(backfill['body_path']);xml=p.with_name(p.name.replace('.body.txt','.tei.xml'))
                if xml.exists() and backfill['paper_doi']:
                    claims.extract(xml,BATCH,backfill['paper_doi'],backfill['pdf_sha256'],Path(backfill['pdf_path']).stem)
                    continue
            done={r['source_id']:r['status'] for r in tables.execute('SELECT * FROM documents')}
            remaining=[x for x in documents if done.get(x['source_id'])!='processed']
            pilot_done=all(done.get(x['source_id'])=='processed' for x in pilots)
            if not pilot_done or (remaining and turns%3!=2):
                table_submit(tables,remaining[0]);turns+=1;time.sleep(3);continue
            citations=sorted((worker.DEFAULT_INBOX/'zz_kfo_citations').glob('*.pdf'))
            pending=[]
            for path in selected+citations:
                sha=hashlib.sha256(path.read_bytes()).hexdigest()
                prev=papers.execute('SELECT status FROM papers WHERE pdf_sha256=?',(sha,)).fetchone()
                if not prev or prev['status'] in ('retry_wait','extracting_claims'):
                    pending.append(path)
            if pending:
                worker.process_pdf(pending[0],worker.DEFAULT_INBOX,BATCH,worker.DEFAULT_GRAPH,papers,API,KEY,0)
                turns+=1
            elif remaining:
                table_submit(tables,remaining[0]);turns+=1
            elif (RUN/'citation-progress.json').exists() and json.loads((RUN/'citation-progress.json').read_text()).get('state')=='finished':
                write(RUN/'ingestion-progress.json',{'state':'finished','paper_states':dict(papers.execute('SELECT status,count(*) FROM papers GROUP BY status')),'table_states':dict(tables.execute('SELECT status,count(*) FROM documents GROUP BY status'))})
                return
            else:time.sleep(15)


def shutdown(children):
    write(BATCH/'pause.json',{'paused':True,'reason':'Overnight window completed or stopped; resume requires another authorized task.'})
    for child in children:
        if child.poll() is None:
            os.killpg(child.pid,signal.SIGTERM)
    try:api('POST','/documents/cancel_pipeline')
    except Exception:pass
    for _ in range(12):
        try:
            if not busy():break
        except Exception:break
        time.sleep(2)
    import urllib.request
    try:
        with urllib.request.urlopen('http://127.0.0.1:11434/api/ps',timeout=8) as response:
            loaded=json.load(response).get('models',[])
    except Exception:loaded=[]
    for model in [m['name'] for m in loaded]:
        try:
            request=urllib.request.Request('http://127.0.0.1:11434/api/generate',
                data=json.dumps({'model':model,'keep_alive':0,'stream':False}).encode(),
                headers={'Content-Type':'application/json'})
            urllib.request.urlopen(request,timeout=20).close()
        except Exception:pass
    subprocess.run(['/usr/local/bin/docker','stop','meatcode-grobid'],capture_output=True,timeout=30)


def supervise():
    allowed()
    with (RUN/'supervisor.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        children=[]
        state='stopped'
        try:
            for mode,python in [('work',sys.executable),('download-citations','/Users/lior/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3')]:
                log=(RUN/(mode+'.log')).open('ab')
                children.append(subprocess.Popen([python,str(Path(__file__).resolve()),'--'+mode],
                    cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,start_new_session=True,
                    env={**os.environ,'PYTHONUNBUFFERED':'1'}))
            awake=subprocess.Popen(['/usr/bin/caffeinate','-i','-w',str(os.getpid())])
            write(RUN/'supervisor.json',{'state':'running','pid':os.getpid(),
                'child_pids':[x.pid for x in children],'stop_at':'2026-11-20T06:00:00+01:00'})
            while time.time()<END:
                if all(c.poll() is not None for c in children):
                    state='finished' if all(c.returncode==0 for c in children) else 'needs_attention';break
                time.sleep(15)
            else:state='cutoff_reached'
        finally:
            shutdown(children)
            if 'awake' in locals() and awake.poll() is None:awake.terminate()
            write(RUN/'supervisor.json',{'state':state,'stopped_at':dt.datetime.now(dt.timezone.utc).isoformat(),
                'exit_codes':[c.poll() for c in children]})


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for flag in ['prepare','work','download-citations','supervise']:parser.add_argument('--'+flag,action='store_true')
    args=parser.parse_args()
    try:
        if args.prepare:print(json.dumps({'table_documents':len(prepare_tables()),'original_pdfs':len(originals())}))
        elif args.work:work()
        elif args.download_citations:download_citations()
        elif args.supervise:supervise()
    except Exception as e:
        # No raw responses, credentials or request payloads in operational logs.
        write(RUN/('work-error.json' if args.work else 'download-error.json' if args.download_citations else 'supervisor-error.json'),
            {'error_type':type(e).__name__,'message':str(e)[:400],'at':dt.datetime.now(dt.timezone.utc).isoformat()})
        print(type(e).__name__+': '+str(e)[:200],flush=True)
        raise SystemExit(2)
