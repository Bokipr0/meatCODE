# Last updated: 2026-12-02 13:20 UTC · Claude (Fable 5.2) · first version: staging-only server-side log of Graph Oracle turns (dev database, schema kg_research, migration 0040)
"""Staging log of Knowledge Graph Oracle questions.

Lior, 2026-12-02: questions asked on the staging site should be saved too. The research capture (research_http,
kg_research.py, schema kg_research in database research_prod) is production-only by design: consented outside
testers, internal browsers excluded. This module does not touch it. It is a plain server-side record for the team:

  * runs ONLY on the staging server (APP_ENV=dev on Render); never in production, never on a local machine;
  * writes to the server's own DEV database (DATABASE_URL), schema kg_research (migration 0040);
  * one row per question in oracle_turns and one in events; a map correction also adds a row in feedback;
  * the browser's graph session token is never stored, only an ID derived from it;
  * written from a background thread after the reply is ready: it can never delay or fail an answer;
  * rows older than 90 days are removed now and then. KG_STAGING_LOG=0 switches it off.
"""
import hashlib
import json
import os
import random
import sys
import threading
import uuid

SPACE = uuid.UUID('6f1f4f0e-6f52-4a0a-9a59-0b7a3c1d2e40')     # fixed namespace for derived IDs
KEEP_DAYS = 90


def on(environ=None):
    """True only on the staging server: dev site, on Render, with a database, not switched off."""
    env = os.environ if environ is None else environ
    return (str(env.get('APP_ENV', 'prod')).strip().lower() == 'dev' and str(env.get('RENDER', '')).strip().lower() == 'true'
            and bool(env.get('DATABASE_URL')) and str(env.get('KG_STAGING_LOG', '1')).strip() != '0')


def _clip(value, limit):
    return ''.join(c for c in str(value) if c == '\n' or c == '\t' or ord(c) >= 32)[:limit] if isinstance(value, str) else None


def _uuid_or_none(value):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        return None


def rows(session_header, action, body, result=None, error=None, duration_ms=None, commit=None):
    """What to store for one request, as plain values. `error` is (code, words shown to the person)."""
    body = body if isinstance(body, dict) else {}
    session_id = str(uuid.uuid5(SPACE, hashlib.sha256(str(session_header or '').encode()).hexdigest()))
    duration = max(0, min(int(duration_ms), 3600000)) if isinstance(duration_ms, (int, float)) else None
    event = dict(event_id=str(uuid.uuid4()), session_id=session_id, duration_ms=duration, error_code=None, evidence_count=None, turn_id=None)
    if action == 'feedback':
        event.update(name='kg.feedback', error_code=error[0] if error else None)
        note = dict(event_id=event['event_id'], session_id=session_id, comment=_clip(body.get('comment'), 2000) or '',
                    context=json.dumps({'map_id': _uuid_or_none(body.get('map_id'))}))
        return dict(turn=None, event=event, feedback=note)
    history = [t for t in body.get('history') or [] if isinstance(t, dict) and isinstance(t.get('content'), str)]
    said = [t['content'] for t in history if t.get('role') == 'user']
    question = _clip(body.get('question'), 12000) or ''
    opening = (said[0] if said else question)[:300] + '|' + str(body.get('map_id') or '')
    turn = dict(turn_id=str(uuid.uuid4()), session_id=session_id, conversation_id=str(uuid.uuid5(uuid.UUID(session_id), opening)),
                turn_index=len(said) + 1, question=question, answer='', status='complete', entity_ids=[], error_code=None,
                answer_detail='', topic=None, search_phrase=None, question_type=None, parameters='[]', ask_action=None, ask_options=[],
                skipped=body.get('skip') is True, retrieval=None, supplemented=None, supplement_note=None, evidence_count=None,
                map_id=None, map_title=None, map_stages=None, graph_version=None, duration_ms=duration, site_commit=_clip(commit, 40))
    result = result if isinstance(result, dict) else {}
    ask = result.get('ask') if isinstance(result.get('ask'), dict) else None
    if error:
        turn.update(status='failed', error_code=_clip(error[0], 40), answer=_clip(error[1], 2000) or '')
        event.update(name='kg.failed', error_code=turn['error_code'])
    elif ask:
        turn.update(status='clarification', answer=_clip(ask.get('question'), 2000) or '', ask_action=_clip(ask.get('action'), 20),
                    ask_options=[_clip(o, 200) for o in ask.get('options') or [] if isinstance(o, str)][:6],
                    topic=_clip(ask.get('topic'), 300), search_phrase=_clip(ask.get('search'), 400), question_type=_clip(ask.get('intent'), 40),
                    parameters=json.dumps(ask.get('params') if isinstance(ask.get('params'), list) else [])[:8000])
        event.update(name='kg.clarified')
    else:
        brief = result.get('brief') if isinstance(result.get('brief'), dict) else {}
        evidence = [n.get('id') for n in result.get('evidence') or [] if isinstance(n, dict) and isinstance(n.get('id'), str)]
        graph_map = result.get('map') if isinstance(result.get('map'), dict) else {}
        turn.update(answer=_clip(result.get('answer'), 64000) or '', answer_detail=_clip(result.get('answer_detail'), 16000) or '',
                    entity_ids=[_clip(i, 300) for i in evidence][:100], evidence_count=len(evidence),
                    retrieval=_clip(result.get('retrieval'), 40), supplemented=result.get('supplemented') if isinstance(result.get('supplemented'), bool) else None,
                    supplement_note=_clip(result.get('supplement_note'), 200), graph_version=_clip(result.get('graph_version'), 80),
                    topic=_clip(brief.get('topic'), 300), search_phrase=_clip(brief.get('search'), 400), question_type=_clip(brief.get('question_type'), 40),
                    parameters=json.dumps(brief.get('parameters') if isinstance(brief.get('parameters'), list) else [])[:8000],
                    map_id=_uuid_or_none(graph_map.get('id')), map_title=_clip(graph_map.get('title'), 200),
                    map_stages=json.dumps(graph_map.get('stages')) if isinstance(graph_map.get('stages'), dict) else None)
        event.update(name='kg.completed', evidence_count=len(evidence))
    event['turn_id'] = turn['turn_id']
    return dict(turn=turn, event=event, feedback=None)


TURN_COLUMNS = ('turn_id', 'session_id', 'conversation_id', 'turn_index', 'question', 'answer', 'status', 'entity_ids', 'error_code',
                'answer_detail', 'topic', 'search_phrase', 'question_type', 'parameters', 'ask_action', 'ask_options', 'skipped',
                'retrieval', 'supplemented', 'supplement_note', 'evidence_count', 'map_id', 'map_title', 'map_stages', 'graph_version',
                'duration_ms', 'site_commit')
EVENT_COLUMNS = ('event_id', 'session_id', 'name', 'duration_ms', 'error_code', 'evidence_count', 'turn_id')
FEEDBACK_COLUMNS = ('event_id', 'session_id', 'comment', 'context')


def write(database_url, record):
    """Store one record. Raises on any fault; the caller (store) contains it."""
    import psycopg2
    conn = psycopg2.connect(database_url, connect_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '6s'")
            cur.execute("SET LOCAL lock_timeout = '3s'")
            for table, columns, row in (('oracle_turns', TURN_COLUMNS, record.get('turn')), ('events', EVENT_COLUMNS, record.get('event')),
                                        ('feedback', FEEDBACK_COLUMNS, record.get('feedback'))):
                if row:
                    cur.execute('INSERT INTO kg_research.%s (%s) VALUES (%s)' % (table, ', '.join(columns), ', '.join(['%s'] * len(columns))),
                                [row[c] for c in columns])
            if random.random() < 0.02:              # now and then: drop what is older than the retention period
                for table in ('oracle_turns', 'events', 'feedback'):
                    cur.execute("DELETE FROM kg_research.%s WHERE created_at < now() - interval '%d days'" % (table, KEEP_DAYS))
        conn.commit()
    finally:
        conn.close()


def store(database_url, record):
    try:
        write(database_url, record)
    except Exception as exc:                        # never the question, the answer or the address: only what kind of fault
        sys.stderr.write('[kg-staging-log] not written: %s\n' % type(exc).__name__)


def record(session_header, action, body, result=None, error=None, duration_ms=None, environ=None):
    """Called by the Graph Oracle after each question or map correction. Returns at once; never raises."""
    try:
        env = os.environ if environ is None else environ
        if action not in ('ask', 'feedback') or not on(env):
            return False
        prepared = rows(session_header, action, body, result, error, duration_ms, env.get('RENDER_GIT_COMMIT', '')[:12])
        threading.Thread(target=store, args=(env['DATABASE_URL'], prepared), daemon=True).start()
        return True
    except Exception as exc:
        sys.stderr.write('[kg-staging-log] skipped: %s\n' % type(exc).__name__)
        return False
