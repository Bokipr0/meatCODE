# Last updated: 2026-12-12 · Claude (Opus 5.5) · dev list F1/F2: testers are known by a code from a personal link (?t=<code>, sessions.tester_code), never by name — a typed name is accepted from older pages but no longer stored; every turn stores duration_ms, variant and tester_code; ratings and notes store the answer's turn_id as a column. Prior: 2026-12-01 21:50 UTC · Claude (Fable 5.2) · + write_kg_chat / write_kg_feedback: Graph Oracle research logs (server/kg_research.py, schema kg_research). Prior: 2026-10-31 · Self-reported name linked immutably to one research session.
"""Private server-side storage; callers own HTTP auth, Origin checks and feature gating.

Transcript capture requires a versioned research policy and enabled full-chat field.
Demo policy records first-interaction activation, not an explicit checkbox choice. No account/profile lookup, URLs,
IP addresses or user-agent collection. Session IDs are deletion capabilities: never expose them.
"""
from contextlib import contextmanager
import json
import re
import uuid

CONSENT_VERSION = '2026-10-29-journey-v1'
DEMO_VERSION = '2026-10-29-demo-v1'
JOURNEY_VERSIONS = frozenset((CONSENT_VERSION, DEMO_VERSION))
ACCEPTED_CONSENT_VERSIONS = JOURNEY_VERSIONS | frozenset(('2026-10-29-chat-v1',))
JOURNEY_FIELDS = ('user_ref','clarity_ref','tester_label','tester_code')
SESSION_KEYS = ('user_ref','clarity_ref','tester_code')   # stored on the session, immutable once set
TESTER_CODE = re.compile(r'[a-z0-9][a-z0-9-]{1,31}')
VARIANTS = frozenset(('A-plain','B-abstracts','C-graph'))   # dev list F3: plain model, abstract retrieval, knowledge graph
RETENTION_DAYS = 90
EVENT_NAMES = frozenset(('session.started','scene.viewed','module.clicked','oracle.submitted','oracle.completed',
                         'oracle.failed','feedback.submitted'))
SCENES = frozenset(('oracle','research','science','ecosystem','simulate','analytics',
                    'database','map','papers','dev','inventory','other'))
ERROR_CODES = frozenset(('network','model_unavailable','session_expired','unknown'))


class InputError(ValueError):
    code = 'invalid_research_input'
    status = 400


class StorageError(Exception):
    code = 'research_storage_unavailable'
    status = 503

    def __init__(self):
        super().__init__('Research storage is temporarily unavailable.')


class WithdrawnError(Exception):
    code = 'research_session_withdrawn'
    status = 410

    def __init__(self):
        super().__init__('This research session was withdrawn.')


def _environment(value):
    if value not in ('dev', 'prod'):
        raise InputError('environment must be dev or prod')
    return value


def config(environ, app_env):
    project = str(environ.get('CLARITY_PROJECT_ID', 'z4upnrbddu')).strip()
    if not re.fullmatch(r'[a-zA-Z0-9]{1,32}', project):
        project = ''
    enabled = str(environ.get('USER_RESEARCH_ENABLED', '')).strip().lower() in ('1','true','yes','on')
    token = str(environ.get('POSTHOG_PROJECT_TOKEN', '')).strip()
    host = str(environ.get('POSTHOG_API_HOST', '')).strip().rstrip('/')
    if not re.fullmatch(r'phc_[A-Za-z0-9]{16,200}', token):
        token = ''
    if host not in ('https://us.i.posthog.com', 'https://eu.i.posthog.com'):
        host = ''
    demo = str(environ.get('RESEARCH_DEMO_MODE', 'true')).strip().lower() in ('1','true','yes','on')
    return {'enabled': enabled, 'demo_mode': demo,
            'environment': _environment(app_env), 'clarity_project_id': project,
            'consent_version': DEMO_VERSION if demo else CONSENT_VERSION, 'retention_days': RETENTION_DAYS,
            'posthog': {'enabled': bool(enabled and token and host),
                        'project_token': token, 'api_host': host}}


def _object(value, allowed, required, max_bytes=32768):
    if not isinstance(value, dict) or set(value) - set(allowed) or set(required) - set(value):
        raise InputError('Missing or unexpected research fields.')
    try:
        if len(json.dumps(value, ensure_ascii=False).encode('utf-8')) > max_bytes:
            raise InputError('Research payload is too large.')
    except (TypeError, ValueError, RecursionError) as exc:
        if isinstance(exc, InputError):
            raise
        raise InputError('Research input must be plain JSON.') from None
    return value


def _uuid(value):
    if not isinstance(value, str):
        raise InputError('Research identifiers must be UUIDv4 strings.')
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        raise InputError('Research identifiers must be UUIDv4 strings.') from None
    if parsed.version != 4 or str(parsed) != value.lower():
        raise InputError('Research identifiers must be UUIDv4 strings.')
    return str(parsed)


def _consent(payload):
    if payload.get('consent') is not True or payload.get('consent_version') not in ACCEPTED_CONSENT_VERSIONS:
        raise InputError('Current explicit research consent is required.')
    return _uuid(payload.get('session_id'))


def _elapsed(value):
    if value is not None and (type(value) is not int or not 0 <= value <= 86400000):
        raise InputError('Journey time is outside the supported range.')
    return value


def _journey(payload, session_id):
    result={}
    for key in ('user_ref','clarity_ref'):
        if key in payload and payload[key] is not None:result[key]=_uuid(payload[key])
    if any(value==session_id for value in result.values()) or (result.get('user_ref') and result.get('user_ref')==result.get('clarity_ref')):
        raise InputError('Research references must be distinct.')
    if payload.get('tester_label') is not None:
        # 2026-12-12 (dev list F2): no name is stored any more; an older page may still send one, which is checked and dropped.
        label=payload['tester_label']
        if not isinstance(label,str) or len(label)>80 or any(ord(c)<32 for c in label):raise InputError('Tester label must be at most 80 characters.')
    if payload.get('tester_code') is not None:
        code=payload['tester_code']
        if not isinstance(code,str) or not TESTER_CODE.fullmatch(code.strip().lower()):raise InputError('A tester code is 2-32 letters, digits or dashes.')
        result['tester_code']=code.strip().lower()
    if (result or payload.get('elapsed_ms') is not None) and payload.get('consent_version') not in JOURNEY_VERSIONS:
        raise InputError('Fresh consent is required for journey references.')
    return result


def _choice(value, values):
    if not isinstance(value, str) or value not in values:
        raise InputError('Research selection is not supported.')
    return value


def validate_events(payload):
    _object(payload, ('session_id','consent','consent_version','events')+JOURNEY_FIELDS,
            ('session_id','consent','consent_version','events'))
    session_id = _consent(payload)
    _journey(payload,session_id)
    events = payload['events']
    if not isinstance(events, list) or not 1 <= len(events) <= 20:
        raise InputError('Send between one and twenty research events.')
    result = []
    for event in events:
        _object(event, ('event_id','name','scene','properties','elapsed_ms'), ('event_id','name','scene'))
        if (event.get('elapsed_ms') is not None or event.get('name')=='module.clicked') and payload['consent_version'] not in JOURNEY_VERSIONS:raise InputError('Fresh journey consent is required.')
        properties = _object(event.get('properties', {}), ('duration_ms','error_code','source_count'), ())
        for key, maximum in (('duration_ms',3600000),('source_count',1000)):
            if key in properties and (type(properties[key]) is not int or not 0 <= properties[key] <= maximum):
                raise InputError('Research numeric property is outside the supported range.')
        if 'error_code' in properties:
            _choice(properties['error_code'], ERROR_CODES)
        result.append({'event_id': _uuid(event['event_id']), 'name': _choice(event['name'], EVENT_NAMES),
                       'scene': _choice(event['scene'], SCENES), 'elapsed_ms':_elapsed(event.get('elapsed_ms')), **properties})
    return session_id, result


def validate_feedback(payload):
    _object(payload, ('session_id','event_id','consent','consent_version','rating','category','comment','elapsed_ms')+JOURNEY_FIELDS,
            ('session_id','event_id','consent','consent_version','rating','category'))
    session_id = _consent(payload)
    _journey(payload,session_id)
    comment = payload.get('comment', '')
    if not isinstance(comment, str) or len(comment) > 2000 or any(ord(c) < 32 and c not in '\n\r\t' for c in comment):
        raise InputError('Feedback comment must be text of at most 2000 characters.')
    return session_id, {'event_id':_uuid(payload['event_id']),
                        'rating':_choice(payload['rating'], ('helpful','neutral','unhelpful')),
                        'category':_choice(payload['category'], ('answer','usability','bug','other')),
                        'comment':comment,'elapsed_ms':_elapsed(payload.get('elapsed_ms'))}


@contextmanager
def transaction(db_url):
    conn = None
    try:
        if not db_url:
            raise StorageError()
        import psycopg2
        conn = psycopg2.connect(db_url, connect_timeout=5)
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '6s'")
            cur.execute("SET LOCAL lock_timeout = '3s'")
            yield cur
        conn.commit()
    except (InputError, WithdrawnError):
        if conn is not None:
            conn.rollback()
        raise
    except Exception:
        if conn is not None:
            conn.rollback()
        raise StorageError() from None
    finally:
        if conn is not None:
            conn.close()


def _lock_session(cur, environment, session_id):
    # Same transaction-scoped lock for every write AND withdrawal prevents late
    # queued events from resurrecting deleted sessions. No process-local lock.
    cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',
                ('user_research:'+environment+':'+session_id,))


def _session(cur, environment, session_id, journey=None, consent_version=CONSENT_VERSION):
    _lock_session(cur, environment, session_id)
    cur.execute('SELECT 1 FROM user_research.sessions WHERE session_id=%s AND environment=%s AND withdrawn_at IS NOT NULL',
                (session_id, environment))
    if cur.fetchone():
        raise WithdrawnError()
    cur.execute('''INSERT INTO user_research.sessions AS existing(session_id,environment,consent_version)
                   VALUES(%s,%s,%s) ON CONFLICT(session_id,environment)
                   DO UPDATE SET last_seen_at=now(),consent_version=EXCLUDED.consent_version,
                   consent_at=CASE WHEN existing.consent_version IS DISTINCT FROM EXCLUDED.consent_version
                       THEN now() ELSE existing.consent_at END''', (session_id,environment,consent_version))

    if journey:
        cur.execute('SELECT user_ref,clarity_ref,tester_code FROM user_research.sessions WHERE session_id=%s AND environment=%s',(session_id,environment))
        previous=cur.fetchone()
        for index,key in enumerate(SESSION_KEYS):
            proposed=journey.get(key)
            if previous[index] is not None and proposed is not None and str(previous[index])!=str(proposed):raise InputError('Research references cannot change within a session.')
        cur.execute('UPDATE user_research.sessions SET user_ref=COALESCE(user_ref,%s::uuid),clarity_ref=COALESCE(clarity_ref,%s::uuid),tester_code=COALESCE(tester_code,%s) WHERE session_id=%s AND environment=%s',
                    (journey.get('user_ref'),journey.get('clarity_ref'),journey.get('tester_code'),session_id,environment))


def _write_events(cur, environment, session_id, events, journey=None, consent_version=CONSENT_VERSION):
    _session(cur, environment, session_id, journey, consent_version)
    accepted = 0
    for event in events:
        cur.execute('''INSERT INTO user_research.events
                       (event_id,environment,session_id,name,scene,duration_ms,error_code,source_count,elapsed_ms)
                       VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT(event_id,environment) DO NOTHING''',
                    (event['event_id'], environment, session_id, event['name'], event['scene'],
                     event.get('duration_ms'),event.get('error_code'),event.get('source_count'),event.get('elapsed_ms')))
        accepted += cur.rowcount
    return {'ok':True,'session_id':session_id,'accepted':accepted,'duplicate':len(events)-accepted}


def write_events(db_url, app_env, payload):
    environment = _environment(app_env)
    session_id, events = validate_events(payload)
    with transaction(db_url) as cur:
        return _write_events(cur, environment, session_id, events, _journey(payload,session_id), payload['consent_version'])


def name_session(db_url, app_env, payload):
    """Kept for pages loaded before 2026-12-12, which still ask for a name: the name is checked and NOT stored (dev
    list F2: testers are known by code only). The session and any code it carries are recorded as usual."""
    environment = _environment(app_env)
    _object(payload, ('session_id','consent','consent_version')+JOURNEY_FIELDS,
            ('session_id','consent','consent_version','tester_label'))
    session_id = _consent(payload)
    journey = _journey(payload, session_id)
    if not str(payload.get('tester_label') or '').strip():
        raise InputError('A name is required.')
    with transaction(db_url) as cur:
        _session(cur, environment, session_id, journey, payload['consent_version'])
    return {'ok': True, 'stored': False}


def _write_feedback(cur, environment, session_id, feedback, journey=None, consent_version=CONSENT_VERSION):
    _session(cur, environment, session_id, journey, consent_version)
    cur.execute('''INSERT INTO user_research.feedback(event_id,environment,session_id,rating,category,comment,elapsed_ms)
                   VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(event_id,environment) DO NOTHING''',
                (feedback['event_id'],environment,session_id,feedback['rating'],feedback['category'],feedback['comment'],feedback.get('elapsed_ms')))
    accepted = cur.rowcount
    return {'ok':True,'session_id':session_id,'accepted':accepted,'duplicate':1-accepted}


def write_feedback(db_url, app_env, payload):
    environment = _environment(app_env)
    session_id, feedback = validate_feedback(payload)
    with transaction(db_url) as cur:
        return _write_feedback(cur, environment, session_id, feedback, _journey(payload,session_id), payload['consent_version'])


def validate_note(payload):
    fields=('session_id','event_id','consent','consent_version','comment','elapsed_ms',
            'opened_elapsed_ms','turn_id','conversation_id','anchor_event_id')+JOURNEY_FIELDS
    _object(payload,fields,('session_id','event_id','consent','consent_version','comment'))
    sid=_consent(payload)
    identity=_journey(payload,sid)
    comment=payload['comment']
    if not isinstance(comment,str) or not 1<=len(comment.strip())<=2000 or any(ord(c)<32 and c not in '\n\r\t' for c in comment):
        raise InputError('A note must contain 1–2000 characters.')
    note={'event_id':_uuid(payload['event_id']),'comment':comment.strip(),
          'elapsed_ms':_elapsed(payload.get('elapsed_ms')),'opened_elapsed_ms':_elapsed(payload.get('opened_elapsed_ms'))}
    if note['opened_elapsed_ms'] is not None and note['elapsed_ms'] is not None and note['opened_elapsed_ms']>note['elapsed_ms']:
        raise InputError('Note timing is invalid.')
    for key in ('turn_id','conversation_id','anchor_event_id'):
        note[key]=_uuid(payload[key]) if payload.get(key) is not None else None
    if bool(note['turn_id'])!=bool(note['conversation_id']):raise InputError('Incomplete Oracle context.')
    return sid,note,identity


def _write_note(cur,environment,sid,note,identity,version):
    _session(cur,environment,sid,identity,version)
    # 2026-12-10 · Lior: a note no longer needs a name. The session's consent (checked by _session above) is enough;
    # a session that did give a name keeps it, so its notes still read as that person's.
    cur.execute('SELECT session_id,comment,source FROM user_research.feedback WHERE event_id=%s AND environment=%s',(note['event_id'],environment))
    previous=cur.fetchone()
    if previous:
        if (str(previous[0]),previous[1],previous[2])!=(sid,note['comment'],'denver'):raise InputError('Note identity differs.')
        return {'ok':True,'duplicate':True}
    context={'opened_elapsed_ms':note['opened_elapsed_ms'],'scene':'oracle',
             'turn_status':'none','event_status':'none'}
    if note['turn_id']:
        cur.execute('SELECT session_id,conversation_id,turn_index FROM user_research.oracle_turns WHERE turn_id=%s AND environment=%s',(note['turn_id'],environment))
        turn=cur.fetchone()
        if turn:
            if (str(turn[0]),str(turn[1]))!=(sid,note['conversation_id']):raise InputError('Turn ownership differs.')
            context.update(turn_id=note['turn_id'],conversation_id=note['conversation_id'],turn_index=turn[2],turn_status='linked')
        else:context['turn_status']='unavailable'
    if note['anchor_event_id']:
        cur.execute('SELECT session_id,name FROM user_research.events WHERE event_id=%s AND environment=%s',(note['anchor_event_id'],environment))
        anchor=cur.fetchone()
        if anchor:
            if str(anchor[0])!=sid:raise InputError('Event ownership differs.')
            context.update(anchor_event_id=note['anchor_event_id'],anchor_event_name=anchor[1],event_status='linked')
        else:context['event_status']='unavailable'
    cur.execute('''INSERT INTO user_research.feedback
      (event_id,environment,session_id,rating,category,comment,elapsed_ms,source,context,turn_id)
      VALUES(%s,%s,%s,NULL,'other',%s,%s,'denver',%s::jsonb,%s)''',
      (note['event_id'],environment,sid,note['comment'],note['elapsed_ms'],json.dumps(context),
       context.get('turn_id')))
    return {'ok':True,'duplicate':False}


def write_answer_rating(db_url, app_env, payload):
    fields = ('session_id','consent','consent_version','turn_id','rating','elapsed_ms')
    _object(payload, fields, ('session_id','consent','consent_version','turn_id','rating'))
    sid = _consent(payload)
    environment = _environment(app_env)
    turn_id = _uuid(payload['turn_id'])
    rating = _choice(payload['rating'], ('helpful','neutral','unhelpful'))
    with transaction(db_url) as cur:
        return _save_answer_rating(cur, environment, sid, turn_id, rating, _elapsed(payload.get('elapsed_ms')))


def _save_answer_rating(cur, environment, sid, turn_id, rating, elapsed_ms):
    # The same lock serializes answers, ratings and withdrawal. A rating never creates a session.
    _lock_session(cur, environment, sid)
    cur.execute("""SELECT t.conversation_id,t.turn_index,t.answer_number
                   FROM user_research.oracle_turns t JOIN user_research.sessions s USING(session_id,environment)
                   WHERE t.turn_id=%s AND t.session_id=%s AND t.environment=%s AND t.status='complete'
                     AND s.tester_code IS NOT NULL AND s.withdrawn_at IS NULL""", (turn_id,sid,environment))
    turn = cur.fetchone()
    if not turn or not turn[2] or turn[2] % 2:
        raise InputError('This answer is not eligible for a Denver rating.')
    context = {'kind':'denver.answer_rating','turn_id':turn_id,'turn_index':turn[1],
               'conversation_id':str(turn[0]),'answer_number':turn[2]}
    cur.execute("""INSERT INTO user_research.feedback(event_id,environment,session_id,rating,category,elapsed_ms,context,turn_id)
                   VALUES(%s,%s,%s,%s,'answer',%s,%s::jsonb,%s)
                   ON CONFLICT(event_id,environment) DO NOTHING""",
                (turn_id,environment,sid,rating,elapsed_ms,json.dumps(context),turn_id))
    if not cur.rowcount:
        cur.execute("""SELECT 1 FROM user_research.feedback WHERE event_id=%s AND session_id=%s
                       AND environment=%s AND rating=%s AND context->>'kind'='denver.answer_rating'""",
                    (turn_id,sid,environment,rating))
        if not cur.fetchone():
            raise InputError('This answer already has a different rating.')
    return {'ok':True}


def write_note(db_url,app_env,payload):
    sid,note,identity=validate_note(payload)
    with transaction(db_url) as cur:
        return _write_note(cur,_environment(app_env),sid,note,identity,payload['consent_version'])


def _withdraw(cur, environment, session_id):
    _lock_session(cur, environment, session_id)
    # Cascades erase all research children; only the deletion capability and time survive.
    cur.execute('DELETE FROM user_research.sessions WHERE session_id=%s AND environment=%s AND withdrawn_at IS NULL',
                (session_id,environment))
    cur.execute('''INSERT INTO user_research.sessions
                   (session_id,environment,consent_at,withdrawn_at,created_at,last_seen_at)
                   VALUES(%s,%s,NULL,now(),now(),now()) ON CONFLICT(session_id,environment) DO NOTHING''',
                (session_id,environment))
    return {'ok':True,'withdrawn':True,'session_id':session_id}


def withdraw(db_url, app_env, payload):
    _object(payload, ('session_id',), ('session_id',))
    session_id, environment = _uuid(payload['session_id']), _environment(app_env)
    with transaction(db_url) as cur:
        return _withdraw(cur, environment, session_id)


def validate_chat(payload):
    fields=('session_id','consent','consent_version','full_chat_consent','turn_id','conversation_id','turn_index','question','answer','status','revision','source_ids','error_code','truncated')
    _object(payload,fields+JOURNEY_FIELDS+('elapsed_ms','duration_ms','variant'),tuple(x for x in fields if x!='error_code'),max_bytes=393216)
    sid=_consent(payload)
    if payload['full_chat_consent'] is not True:raise InputError('Explicit full-chat consent is required.')
    turn={k:payload[k] for k in fields if k not in ('session_id','consent','consent_version','full_chat_consent') and k in payload}
    turn['turn_id']=_uuid(turn['turn_id']);turn['conversation_id']=_uuid(turn['conversation_id'])
    for key,minimum in (('turn_index',1),('revision',0)):
        if type(turn[key]) is not int or not minimum<=turn[key]<=1000000:raise InputError('Invalid turn order.')
    for key,minimum,maximum in (('question',1,12000),('answer',0,64000)):
        value=turn[key]
        if not isinstance(value,str) or not minimum<=len(value)<=maximum or any(ord(c)<32 and c not in '\n\r\t' for c in value):raise InputError('Invalid transcript text.')
    _choice(turn['status'],('submitted','complete','failed','clarification','interrupted'))
    if 'error_code' in turn:_choice(turn['error_code'],ERROR_CODES)
    if type(turn['truncated']) is not bool:raise InputError('Invalid truncation flag.')
    if not isinstance(turn['source_ids'],list) or len(turn['source_ids'])>100 or any(type(x) is not int or not 1<=x<=9223372036854775807 for x in turn['source_ids']):raise InputError('Invalid citations.')
    turn['source_ids']=list(dict.fromkeys(turn['source_ids']))
    turn.update(_journey(payload,sid));turn['elapsed_ms']=_elapsed(payload.get('elapsed_ms'));turn['consent_version']=payload['consent_version']
    duration=payload.get('duration_ms')
    if duration is not None and (type(duration) is not int or not 0<=duration<=3600000):raise InputError('Answer time is outside the supported range.')
    turn['duration_ms']=duration
    turn['variant']=_choice(payload['variant'],VARIANTS) if payload.get('variant') is not None else 'B-abstracts'
    return sid,turn


def _write_chat(cur,environment,sid,turn):
    _session(cur,environment,sid,{key:turn[key] for key in JOURNEY_FIELDS if key in turn},turn.get('consent_version',CONSENT_VERSION)) # same lock/tombstone boundary as capture and deletion
    cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',('research-chat:'+environment+':'+turn['conversation_id'],))
    cur.execute('SELECT session_id FROM user_research.oracle_turns WHERE conversation_id=%s AND environment=%s LIMIT 1',(turn['conversation_id'],environment))
    previous=cur.fetchone()
    if previous and str(previous[0])!=sid:raise InputError('Conversation ownership differs.')
    cur.execute('SELECT session_id,conversation_id,turn_index,question FROM user_research.oracle_turns WHERE turn_id=%s AND environment=%s',(turn['turn_id'],environment))
    previous=cur.fetchone()
    if previous and (str(previous[0]),str(previous[1]),previous[2],previous[3])!=(sid,turn['conversation_id'],turn['turn_index'],turn['question']):raise InputError('Turn identity differs.')
    cur.execute("""INSERT INTO user_research.oracle_turns AS existing
      (turn_id,environment,session_id,conversation_id,turn_index,question,answer,status,revision,source_ids,error_code,truncated,consent_version,elapsed_ms,
       duration_ms,variant,tester_code)
      VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
             (SELECT tester_code FROM user_research.sessions WHERE session_id=%s AND environment=%s))
      ON CONFLICT(turn_id,environment) DO UPDATE SET answer=EXCLUDED.answer,status=EXCLUDED.status,
      revision=EXCLUDED.revision,source_ids=EXCLUDED.source_ids,error_code=EXCLUDED.error_code,
      truncated=EXCLUDED.truncated,duration_ms=COALESCE(EXCLUDED.duration_ms,existing.duration_ms),updated_at=now()
      WHERE existing.status='submitted' AND EXCLUDED.revision>existing.revision""",
      (turn['turn_id'],environment,sid,turn['conversation_id'],turn['turn_index'],turn['question'],turn['answer'],turn['status'],turn['revision'],turn['source_ids'],turn.get('error_code'),turn['truncated'],turn.get('consent_version',CONSENT_VERSION),turn.get('elapsed_ms'),
       turn.get('duration_ms'),turn.get('variant','B-abstracts'),sid,environment))
    result = {'ok':True, 'accepted':cur.rowcount}
    if result['accepted'] and turn['status']=='complete' and turn['answer'].strip():
        # _session already holds the per-session transaction lock. An SSE duplicate
        # cannot advance the ordinal because terminal updates are immutable.
        cur.execute("""UPDATE user_research.oracle_turns SET answer_number=(
                         SELECT GREATEST(COALESCE(MAX(answer_number)+1, 0), COUNT(*))
                         FROM user_research.oracle_turns
                         WHERE session_id=%s AND environment=%s AND status='complete' AND answer ~ '[^[:space:]]')
                       WHERE turn_id=%s AND environment=%s RETURNING answer_number""",
                    (sid, environment, turn['turn_id'], environment))
        number = cur.fetchone()[0]
        if number % 2 == 0:
            result['rate_answer'] = number
    return result


def write_chat(db_url,app_env,payload):
    sid,turn=validate_chat(payload)
    with transaction(db_url) as cur:return _write_chat(cur,_environment(app_env),sid,turn)


# Knowledge Graph Oracle logs: same sessions, consent and withdrawal; own tables (schema kg_research).
def write_kg_chat(db_url, app_env, payload):
    import kg_research
    return kg_research.write_chat(db_url, app_env, payload)


def write_kg_feedback(db_url, app_env, payload):
    import kg_research
    return kg_research.write_feedback(db_url, app_env, payload)

