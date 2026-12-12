# Last updated: 2026-12-01 21:50 UTC · Claude (Fable 5.2) · research logs of the Knowledge Graph Oracle chat (schema kg_research, migration 0039)
"""Private storage for Graph Oracle research logs: the same contract as user_research's Oracle chat capture.

Rows live in schema kg_research (oracle_turns, events, feedback) and belong to the SAME research sessions as the
classic Oracle (user_research.sessions): one consent, one session lock, one withdrawal that erases everything by
cascade. Callers own HTTP auth, Origin checks, production-only gating and browser exclusion (research_http).
Browser-observed, like the classic transcript: not a tamper-proof server audit.
"""
import json
import uuid

import user_research as research

InputError = research.InputError
QUESTION_TYPES = frozenset(('LOOKUP', 'FORMULATION', 'METHOD', 'LANDSCAPE', 'GAP', 'FIND', 'OUT_OF_SCOPE', 'UNCLEAR'))
STATUSES = ('submitted', 'complete', 'failed', 'clarification', 'interrupted')
EVENT_OF = {'complete': 'kg.completed', 'failed': 'kg.failed', 'clarification': 'kg.clarified', 'interrupted': 'kg.interrupted'}
STAGES = ('Precursors', 'Reactions', 'Volatiles', 'Descriptors', 'Methods')
BASE = ('session_id', 'consent', 'consent_version', 'full_chat_consent', 'turn_id', 'conversation_id', 'turn_index',
        'question', 'answer', 'status', 'revision', 'entity_ids', 'truncated')
OPTIONAL = ('error_code', 'answer_detail', 'topic', 'search_phrase', 'question_type', 'parameters', 'ask_action',
            'ask_options', 'skipped', 'retrieval', 'supplemented', 'supplement_note', 'evidence_count', 'map_id',
            'map_title', 'map_stages', 'graph_version', 'duration_ms')
COLUMNS = ('answer', 'status', 'revision', 'entity_ids', 'error_code', 'truncated', 'answer_detail', 'topic',
           'search_phrase', 'question_type', 'parameters', 'ask_action', 'ask_options', 'skipped', 'retrieval',
           'supplemented', 'supplement_note', 'evidence_count', 'map_id', 'map_title', 'map_stages', 'graph_version',
           'duration_ms')


def _text(value, maximum, minimum=0):
    if not isinstance(value, str) or not minimum <= len(value) <= maximum or any(ord(c) < 32 and c not in '\n\r\t' for c in value):
        raise InputError('Invalid transcript text.')
    return value


def _texts(value, count, length):
    if not isinstance(value, list) or len(value) > count:
        raise InputError('Invalid list.')
    return list(dict.fromkeys(_text(item, length, 1) for item in value))


def _integer(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise InputError('Research numeric property is outside the supported range.')
    return value


def validate_chat(payload):
    research._object(payload, BASE + OPTIONAL + research.JOURNEY_FIELDS + ('elapsed_ms',), BASE, max_bytes=393216)
    sid = research._consent(payload)
    if payload['full_chat_consent'] is not True:
        raise InputError('Explicit full-chat consent is required.')
    turn = {'turn_id': research._uuid(payload['turn_id']), 'conversation_id': research._uuid(payload['conversation_id'])}
    for key, minimum in (('turn_index', 1), ('revision', 0)):
        if type(payload[key]) is not int or not minimum <= payload[key] <= 1000000:
            raise InputError('Invalid turn order.')
        turn[key] = payload[key]
    turn['question'] = _text(payload['question'], 12000, 1)
    turn['answer'] = _text(payload['answer'], 64000)
    turn['status'] = research._choice(payload['status'], STATUSES)
    turn['entity_ids'] = _texts(payload['entity_ids'], 100, 300)
    if type(payload['truncated']) is not bool:
        raise InputError('Invalid truncation flag.')
    turn['truncated'] = payload['truncated']
    turn['error_code'] = research._choice(payload['error_code'], research.ERROR_CODES) if payload.get('error_code') is not None else None
    turn['answer_detail'] = _text(payload.get('answer_detail') or '', 16000)
    for key, maximum in (('topic', 300), ('search_phrase', 400), ('supplement_note', 200), ('map_title', 200), ('graph_version', 80)):
        turn[key] = _text(payload[key], maximum) if payload.get(key) is not None else None
    turn['question_type'] = research._choice(payload['question_type'], QUESTION_TYPES) if payload.get('question_type') is not None else None
    turn['ask_action'] = research._choice(payload['ask_action'], ('ask', 'clarify')) if payload.get('ask_action') is not None else None
    turn['ask_options'] = _texts(payload.get('ask_options') or [], 6, 120)
    turn['retrieval'] = research._choice(payload['retrieval'], ('lightrag_query', 'keyword')) if payload.get('retrieval') is not None else None
    for key in ('skipped', 'supplemented'):
        if payload.get(key) is not None and type(payload[key]) is not bool:
            raise InputError('Invalid flag.')
    turn['skipped'] = payload.get('skipped') is True
    turn['supplemented'] = payload.get('supplemented')
    turn['evidence_count'] = _integer(payload['evidence_count'], 1000) if payload.get('evidence_count') is not None else None
    turn['duration_ms'] = _integer(payload['duration_ms'], 3600000) if payload.get('duration_ms') is not None else None
    turn['map_id'] = research._uuid(payload['map_id']) if payload.get('map_id') is not None else None
    parameters = payload.get('parameters') or []
    if not isinstance(parameters, list) or len(parameters) > 8:
        raise InputError('Invalid parameters.')
    turn['parameters'] = []
    for item in parameters:
        research._object(item, ('name', 'value', 'status'), ('name',), max_bytes=1024)
        turn['parameters'].append({'name': _text(item['name'], 40, 1),
                                   'value': _text(item['value'], 80) if item.get('value') is not None else None,
                                   'status': research._choice(item.get('status', 'given'), ('given', 'implied', 'open', 'missing'))})
    stages = payload.get('map_stages')
    if stages is not None:
        research._object(stages, STAGES, (), max_bytes=8192)
        stages = {name: _texts(ids, 3, 300) for name, ids in stages.items()}
    turn['map_stages'] = stages
    turn.update(research._journey(payload, sid))
    turn['elapsed_ms'] = research._elapsed(payload.get('elapsed_ms'))
    turn['consent_version'] = payload['consent_version']
    return sid, turn


def _write_chat(cur, environment, sid, turn):
    research._session(cur, environment, sid, {key: turn[key] for key in research.JOURNEY_FIELDS if key in turn},
                      turn.get('consent_version', research.CONSENT_VERSION))   # same lock/tombstone boundary as the classic capture
    cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', ('kg-research-chat:' + environment + ':' + turn['conversation_id'],))
    cur.execute('SELECT session_id FROM kg_research.oracle_turns WHERE conversation_id=%s AND environment=%s LIMIT 1',
                (turn['conversation_id'], environment))
    previous = cur.fetchone()
    if previous and str(previous[0]) != sid:
        raise InputError('Conversation ownership differs.')
    cur.execute('SELECT session_id,conversation_id,turn_index,question FROM kg_research.oracle_turns WHERE turn_id=%s AND environment=%s',
                (turn['turn_id'], environment))
    previous = cur.fetchone()
    if previous and (str(previous[0]), str(previous[1]), previous[2], previous[3]) != (sid, turn['conversation_id'], turn['turn_index'], turn['question']):
        raise InputError('Turn identity differs.')
    new = previous is None
    values = dict(turn, parameters=json.dumps(turn['parameters']),
                  map_stages=json.dumps(turn['map_stages']) if turn['map_stages'] is not None else None)
    cur.execute('''INSERT INTO kg_research.oracle_turns AS existing
      (turn_id,environment,session_id,conversation_id,turn_index,question,consent_version,elapsed_ms,%s)
      VALUES(%%s,%%s,%%s,%%s,%%s,%%s,%%s,%%s,%s)
      ON CONFLICT(turn_id,environment) DO UPDATE SET %s,updated_at=now()
      WHERE existing.status='submitted' AND EXCLUDED.revision>existing.revision''' % (
        ','.join(COLUMNS), ','.join(['%s'] * len(COLUMNS)), ','.join('%s=EXCLUDED.%s' % (c, c) for c in COLUMNS)),
        [turn['turn_id'], environment, sid, turn['conversation_id'], turn['turn_index'], turn['question'],
         turn.get('consent_version', research.CONSENT_VERSION), turn.get('elapsed_ms')] + [values[c] for c in COLUMNS])
    result = {'ok': True, 'accepted': cur.rowcount}
    if not result['accepted']:
        return result
    # Lifecycle rows, as the classic Oracle's oracle.submitted / oracle.completed / oracle.failed events.
    names = (['kg.submitted'] if new else []) + ([EVENT_OF[turn['status']]] if turn['status'] in EVENT_OF else [])
    for name in names:
        terminal = name != 'kg.submitted'
        cur.execute('''INSERT INTO kg_research.events(event_id,environment,session_id,name,duration_ms,error_code,evidence_count,elapsed_ms,turn_id)
                       VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                    (str(uuid.uuid4()), environment, sid, name, turn['duration_ms'] if terminal else None,
                     turn['error_code'] if terminal else None, turn['evidence_count'] if terminal else None,
                     turn.get('elapsed_ms'), turn['turn_id']))
    if turn['status'] == 'complete' and turn['answer'].strip():
        cur.execute("""UPDATE kg_research.oracle_turns SET answer_number=(
                         SELECT GREATEST(COALESCE(MAX(answer_number)+1, 0), COUNT(*))
                         FROM kg_research.oracle_turns
                         WHERE session_id=%s AND environment=%s AND status='complete' AND answer ~ '[^[:space:]]')
                       WHERE turn_id=%s AND environment=%s""", (sid, environment, turn['turn_id'], environment))
    return result


def write_chat(db_url, app_env, payload):
    sid, turn = validate_chat(payload)
    with research.transaction(db_url) as cur:
        return _write_chat(cur, research._environment(app_env), sid, turn)


def validate_feedback(payload):
    fields = ('session_id', 'event_id', 'consent', 'consent_version', 'full_chat_consent', 'rating', 'category', 'comment',
              'elapsed_ms', 'turn_id', 'conversation_id', 'map_id', 'entity_ids')
    research._object(payload, fields + research.JOURNEY_FIELDS, ('session_id', 'event_id', 'consent', 'consent_version', 'category'))
    sid = research._consent(payload)
    identity = research._journey(payload, sid)
    comment = _text(payload.get('comment') or '', 2000).strip()
    if comment and payload.get('full_chat_consent') is not True:
        raise InputError('Explicit full-chat consent is required for written feedback.')
    rating = research._choice(payload['rating'], ('helpful', 'neutral', 'unhelpful')) if payload.get('rating') is not None else None
    if rating is None and not comment:
        raise InputError('Feedback needs a rating or a comment.')
    context = {}
    for key in ('turn_id', 'conversation_id', 'map_id'):
        if payload.get(key) is not None:
            context[key] = research._uuid(payload[key])
    if payload.get('entity_ids'):
        context['entity_ids'] = _texts(payload['entity_ids'], 30, 300)
    return sid, {'event_id': research._uuid(payload['event_id']), 'rating': rating,
                 'category': research._choice(payload['category'], ('map', 'answer', 'other')), 'comment': comment,
                 'elapsed_ms': research._elapsed(payload.get('elapsed_ms')), 'context': context}, identity


def _write_feedback(cur, environment, sid, feedback, identity, version):
    research._session(cur, environment, sid, identity, version)
    cur.execute('''INSERT INTO kg_research.feedback(event_id,environment,session_id,rating,category,comment,elapsed_ms,context)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT(event_id,environment) DO NOTHING''',
                (feedback['event_id'], environment, sid, feedback['rating'], feedback['category'], feedback['comment'],
                 feedback['elapsed_ms'], json.dumps(feedback['context'])))
    accepted = cur.rowcount
    if accepted:
        cur.execute('''INSERT INTO kg_research.events(event_id,environment,session_id,name,elapsed_ms,turn_id)
                       VALUES(%s,%s,%s,'kg.feedback',%s,%s)''',
                    (str(uuid.uuid4()), environment, sid, feedback['elapsed_ms'], feedback['context'].get('turn_id')))
    return {'ok': True, 'accepted': accepted, 'duplicate': 1 - accepted}


def write_feedback(db_url, app_env, payload):
    sid, feedback, identity = validate_feedback(payload)
    with research.transaction(db_url) as cur:
        return _write_feedback(cur, research._environment(app_env), sid, feedback, identity, payload['consent_version'])
