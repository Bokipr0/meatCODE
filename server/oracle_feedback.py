# Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5) · NEW: Like / Dislike under the answers of the ordinary Oracle, kept per person (switch oracle_feedback)
"""Like / Dislike under the answers of the ordinary Oracle (the Ask box with the blind test off).

Lior, 2026-12-19: the buttons existed only under single answers inside the blind test (server/oracle_ab.py). "Build it, per
account": every answer of the ordinary Oracle can be liked or disliked, and the press is stored under the person who made it.

  POST /api/oracle-feedback/press   {choice: up | down | clear, oracle, question, answer, sources, conversation_id, item_id}
        -> {ok, item_id, rating}      (switch `oracle_feedback`, schema oracle_feedback, migration 0051)

WHO: the signed-in person (`u:<account id>`, from the sign-in on the server, never from the request), else a key made from the
browser's random token (`s:<hash>`). It is the key the blind test uses, so one person's two logs line up.
WHAT IS STORED: the question and the answer TEXT as the page showed them, the sources listed under it, which Oracle wrote it, the
rating that stands now, and every press (so a change of mind is not lost). Nothing is stored until a button is pressed.
RETENTION: answer text sits next to a person, so each item expires RETENTION_DAYS (90) after its last press; the server deletes
expired items, with their presses, as it writes. Erase one person: DELETE FROM oracle_feedback.item WHERE tester_key = 'u:123'.
The text comes from the page that rated it (the server does not keep answers it has not been asked to), so a person can only
misreport their own log.
"""
import hashlib
import json
import os
import re
import sys
import threading
import time
import uuid

ORACLES = ('classic', 'graph')
CHOICES = ('up', 'down', 'clear')
MAX_QUESTION = 2000
MAX_ANSWER = 20000
MAX_SOURCES = 12
MAX_BODY = 65536
RETENTION_DAYS = 90
PURGE_EVERY = 3600                  # seconds between two clean-ups of expired items


def retention_days(environ=None):
    raw = (os.environ if environ is None else environ).get('ORACLE_FEEDBACK_RETENTION_DAYS')
    try:
        return max(1, min(3650, int(raw))) if raw else RETENTION_DAYS
    except ValueError:
        return RETENTION_DAYS


def tester_key(person, token):
    """Stable ID of the person: the signed-in account, else derived from the browser's random token ('' = none).
    Same rule and same salt as oracle_ab.tester_key, so one person's feedback and blind-test rows share a key."""
    if person and person.get('id') is not None:
        return 'u:%s' % person['id']
    token = str(token or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{16,100}', token):
        return ''
    return 's:' + hashlib.sha256(('oracle-ab|' + token).encode()).hexdigest()[:40]


def _clip(value, limit):
    return str(value if value is not None else '')[:limit]


def clean_sources(raw):
    """The sources listed under the answer, as [{id, title}] (what the person saw; nothing else is kept)."""
    out = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        ident = _clip(item.get('id'), 40).strip()
        title = _clip(item.get('title') or item.get('name'), 300).strip()
        if ident or title:
            out.append(dict(id=ident, title=title))
        if len(out) >= MAX_SOURCES:
            break
    return out


def _uuid(value):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        return None


# ── Storage ─────────────────────────────────────────────────────────────────────────────────────────────────
class MemoryStore:
    """Used when the server has no database (a local run) and by the tests. Same behaviour as PgStore."""
    def __init__(self):
        self.items, self.presses, self.lock = {}, [], threading.Lock()

    def press(self, key, item_id, oracle, conversation, question, answer, sources, choice, days):
        rating = None if choice == 'clear' else choice
        expires = time.time() + days * 86400
        with self.lock:
            row = self.items.get(item_id) if item_id else None
            if row and row['tester_key'] == key:
                row.update(rating=rating, rated_at=time.time(), expires_at=expires)
            elif rating:
                item_id = str(uuid.uuid4())
                row = self.items[item_id] = dict(item_id=item_id, tester_key=key, oracle=oracle, conversation_id=conversation,
                                                 question=question, answer=answer, sources=list(sources), rating=rating,
                                                 created_at=time.time(), rated_at=time.time(), expires_at=expires)
            else:
                return None
            self.presses.append(dict(item_id=row['item_id'], tester_key=key, oracle=row['oracle'], action=choice))
            return row['item_id']

    def purge(self):
        with self.lock:
            gone = [i for i, r in self.items.items() if r['expires_at'] < time.time()]
            for i in gone:
                del self.items[i]
            self.presses[:] = [p for p in self.presses if p['item_id'] in self.items]
            return len(gone)


class PgStore:
    """schema oracle_feedback (migration 0051). One connection per press: one transaction, so an item and its press row
    are written together or not at all."""
    def __init__(self, url):
        self.url = url

    def _connect(self):
        import psycopg2
        return psycopg2.connect(self.url, connect_timeout=10)

    def press(self, key, item_id, oracle, conversation, question, answer, sources, choice, days):
        rating = None if choice == 'clear' else choice
        connection = self._connect()
        try:
            with connection, connection.cursor() as cursor:
                found = None
                if item_id:                                    # only the person's own item can be changed
                    cursor.execute("UPDATE oracle_feedback.item SET rating = %s, rated_at = now(), "
                                   "expires_at = now() + make_interval(days => %s) WHERE item_id = %s AND tester_key = %s "
                                   "RETURNING item_id", (rating, days, item_id, key))
                    row = cursor.fetchone()
                    found = str(row[0]) if row else None
                if not found and rating:                       # first press on this answer (or its item has expired)
                    cursor.execute("INSERT INTO oracle_feedback.item (tester_key, oracle, conversation_id, question, answer, "
                                   "sources, rating, expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s, now() + make_interval(days => %s)) "
                                   "RETURNING item_id", (key, oracle, conversation, question, answer, json.dumps(sources), rating, days))
                    found = str(cursor.fetchone()[0])
                if found:
                    cursor.execute("INSERT INTO oracle_feedback.press (item_id, tester_key, oracle, action) "
                                   "SELECT item_id, tester_key, oracle, %s FROM oracle_feedback.item WHERE item_id = %s",
                                   (choice, found))
                return found
        finally:
            connection.close()

    def purge(self):
        connection = self._connect()
        try:
            with connection, connection.cursor() as cursor:
                cursor.execute("DELETE FROM oracle_feedback.item WHERE expires_at < now()")
                return cursor.rowcount
        finally:
            connection.close()


_MEMORY = MemoryStore()
_purge_state = {'at': 0.0}


def store(environ=None):
    url = (os.environ if environ is None else environ).get('DATABASE_URL')
    return PgStore(url.strip()) if url else _MEMORY


def purge_now_and_then(backend, now=None):
    """Delete expired items at most once an hour per process. Never raises: a failed clean-up must not fail a press."""
    now = time.time() if now is None else now
    if now - _purge_state['at'] < PURGE_EVERY:
        return
    _purge_state['at'] = now
    try:
        backend.purge()
    except Exception as error:
        sys.stderr.write('[oracle-feedback] clean-up failed: %s\n' % str(error)[:120])


# ── One press ────────────────────────────────────────────────────────────────────────────────────────────────
def press(body, key, backend, days=RETENTION_DAYS):
    """-> (status, reply). `key` is the person (see tester_key); nothing in `body` can name another one."""
    choice = body.get('choice')
    if choice not in CHOICES:
        return 400, dict(error='Choose like or dislike.')
    oracle = body.get('oracle') or 'classic'
    if oracle not in ORACLES:
        return 400, dict(error='Unknown Oracle.')
    item_id = _uuid(body.get('item_id')) if body.get('item_id') else None
    question = _clip(body.get('question'), MAX_QUESTION).strip()
    answer = _clip(body.get('answer'), MAX_ANSWER).strip()
    if choice != 'clear' and not (question and answer):
        return 400, dict(error='There is no answer to rate.')
    conversation = _clip(body.get('conversation_id'), 80)
    conversation = conversation if re.fullmatch(r'[A-Za-z0-9_.:-]{1,80}', conversation) else None
    saved = backend.press(key, item_id, oracle, conversation, question, answer, clean_sources(body.get('sources')), choice, days)
    return 200, dict(ok=True, item_id=saved, rating=None if choice == 'clear' or not saved else choice)


def handle(handler, action, deps):
    """POST /api/oracle-feedback/press. `deps`: person (the signed-in account or None), store (tests)."""
    if action != 'press':
        return handler._send_json({'error': 'not found'}, 404)
    try:
        length = int(handler.headers.get('Content-Length', '0') or 0)
    except ValueError:
        length = -1
    if length < 0 or length > MAX_BODY:
        handler.close_connection = True
        return handler._send_json({'error': 'Request is too large.'}, 413)
    body = handler._read_json_body()
    if not isinstance(body, dict):
        return handler._send_json({'error': 'A JSON object is required.'}, 400)
    key = tester_key(deps.get('person'), handler.headers.get('X-AB-Session', ''))
    if not key:
        return handler._send_json({'error': 'A session is required.'}, 400)
    backend = deps.get('store') or store()
    try:
        status, reply = press(body, key, backend, retention_days())
    except Exception as error:
        sys.stderr.write('[oracle-feedback] %s: %s\n' % (type(error).__name__, str(error)[:160]))
        if type(error).__name__ == 'UndefinedTable':
            sys.stderr.write('[oracle-feedback] schema oracle_feedback missing: apply migration 0051\n')
        return handler._send_json({'error': 'Rating is not available right now.'}, 503)
    if status == 200:
        purge_now_and_then(backend)
    return handler._send_json(reply, status)
