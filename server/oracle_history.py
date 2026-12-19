"""Browser-scoped product Oracle history, independent of optional research capture."""
import hashlib
import json
import re
from urllib.parse import urlsplit


class InputError(ValueError):
    pass


_ID = re.compile(r"^[A-Za-z0-9_-]{1,96}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", re.I)
_STATUSES = frozenset(("submitted", "complete", "failed", "clarification", "interrupted"))


def _text(value, minimum, maximum):
    if not isinstance(value, str) or not minimum <= len(value) <= maximum:
        raise InputError("Invalid text field")
    if any(ord(c) < 32 and c not in "\n\r\t" for c in value):
        raise InputError("Invalid control character")
    return value


def _client_ref(token):
    if not isinstance(token, str) or not _UUID.fullmatch(token):
        raise InputError("Invalid browser token")
    return hashlib.sha256(("meatcode-product-history-v1:" + token.lower()).encode()).hexdigest()


def _conversation(payload):
    if not isinstance(payload, dict):
        raise InputError("Conversation must be an object")
    identifier = payload.get("id")
    if not isinstance(identifier, str) or not _ID.fullmatch(identifier):
        raise InputError("Invalid conversation id")
    first_question = _text(payload.get("q"), 1, 12000)
    title = payload.get("title")
    if title is not None:
        title = _text(title, 1, 120).strip() or None
    if type(payload.get("pinned")) is not bool or type(payload.get("archived", False)) is not bool:
        raise InputError("Invalid conversation state")
    raw_turns = payload.get("turns", [])
    if not isinstance(raw_turns, list) or len(raw_turns) > 100:
        raise InputError("Invalid turns")
    turns = []
    for position, raw in enumerate(raw_turns, 1):
        if not isinstance(raw, dict):
            raise InputError("Invalid turn")
        turn_id = raw.get("id")
        if not isinstance(turn_id, str) or not _ID.fullmatch(turn_id):
            raise InputError("Invalid turn id")
        index = raw.get("index", position)
        if type(index) is not int or not 1 <= index <= 1000000:
            raise InputError("Invalid turn index")
        status = raw.get("status", "complete" if raw.get("a") else "submitted")
        if status not in _STATUSES:
            raise InputError("Invalid turn status")
        source_ids = raw.get("source_ids", [])
        if (not isinstance(source_ids, list) or len(source_ids) > 100 or
                any(type(item) is not int or not 1 <= item <= 9223372036854775807 for item in source_ids)):
            raise InputError("Invalid sources")
        turns.append({"id": turn_id, "index": index,
                      "q": _text(raw.get("q"), 1, 12000),
                      "a": _text(raw.get("a", ""), 0, 64000),
                      "source_ids": list(dict.fromkeys(source_ids)), "status": status})
    return {"id": identifier, "q": first_question, "title": title,
            "pinned": payload["pinned"], "archived": payload.get("archived", False), "turns": turns}


def sync(database_url, payload):
    if not database_url or not isinstance(payload, dict):
        raise InputError("History storage unavailable")
    client_ref = _client_ref(payload.get("client_token"))
    conversation = _conversation(payload.get("conversation"))
    import psycopg2
    conn = psycopg2.connect(database_url, connect_timeout=5)
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("""INSERT INTO product_history.browser_clients(client_ref)
                    VALUES(%s) ON CONFLICT(client_ref) DO UPDATE SET last_seen_at=now()""", (client_ref,))
                cur.execute("""INSERT INTO product_history.oracle_conversations
                    (client_ref,conversation_id,first_question,title,pinned,archived_at)
                    VALUES(%s,%s,%s,%s,%s,CASE WHEN %s THEN now() ELSE NULL END)
                    ON CONFLICT(client_ref,conversation_id) DO UPDATE SET
                      title=EXCLUDED.title,pinned=EXCLUDED.pinned,
                      archived_at=EXCLUDED.archived_at,updated_at=now()""",
                    (client_ref, conversation["id"], conversation["q"], conversation["title"],
                     conversation["pinned"], conversation["archived"]))
                for turn in conversation["turns"]:
                    cur.execute("""INSERT INTO product_history.oracle_turns
                        (client_ref,conversation_id,turn_id,turn_index,question,answer,source_ids,status)
                        VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT(client_ref,conversation_id,turn_id) DO UPDATE SET
                          answer=CASE WHEN char_length(EXCLUDED.answer)>=char_length(product_history.oracle_turns.answer)
                            THEN EXCLUDED.answer ELSE product_history.oracle_turns.answer END,
                          source_ids=CASE WHEN cardinality(EXCLUDED.source_ids)>0 THEN EXCLUDED.source_ids
                            ELSE product_history.oracle_turns.source_ids END,
                          status=EXCLUDED.status,updated_at=now()""",
                        (client_ref, conversation["id"], turn["id"], turn["index"], turn["q"],
                         turn["a"], turn["source_ids"], turn["status"]))
        return {"ok": True, "conversation_id": conversation["id"], "turns": len(conversation["turns"])}
    finally:
        conn.close()


def load(database_url, payload):
    if not database_url or not isinstance(payload, dict):
        raise InputError("History storage unavailable")
    client_ref = _client_ref(payload.get("client_token"))
    import psycopg2
    from psycopg2.extras import RealDictCursor
    conn = psycopg2.connect(database_url, connect_timeout=5)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""SELECT conversation_id,first_question,title,pinned,
                       extract(epoch from updated_at)*1000 AS updated_ms
                    FROM product_history.oracle_conversations
                    WHERE client_ref=%s AND archived_at IS NULL
                    ORDER BY updated_at DESC LIMIT 50""", (client_ref,))
            conversations = [dict(row) for row in cur.fetchall()]
            for conversation in conversations:
                cur.execute("""SELECT turn_id,turn_index,question,answer,source_ids,status
                    FROM product_history.oracle_turns
                    WHERE client_ref=%s AND conversation_id=%s
                    ORDER BY turn_index LIMIT 100""", (client_ref, conversation["conversation_id"]))
                conversation["turns"] = [dict(row) for row in cur.fetchall()]
        return {"ok": True, "conversations": conversations}
    finally:
        conn.close()


def _same_origin(headers):
    origin, host = headers.get("Origin"), headers.get("Host")
    if not origin or not host or headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
        return False
    try:
        parsed = urlsplit(origin)
        return (parsed.scheme in ("http", "https") and parsed.netloc.lower() == host.lower()
                and not parsed.path and not parsed.query and not parsed.fragment)
    except ValueError:
        return False


def handle(handler, path, database_url):
    handler.close_connection = True
    if path not in ("/api/oracle-history/sync", "/api/oracle-history/load"):
        return handler._send_json({"ok": False, "error": "not found"}, 404)
    if not _same_origin(handler.headers):
        return handler._send_json({"ok": False, "error": "same origin required"}, 403)
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError:
        length = 0
    if not 0 < length <= 1024 * 1024 or handler.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
        return handler._send_json({"ok": False, "error": "invalid request"}, 400)
    try:
        payload = json.loads(handler.rfile.read(length).decode("utf-8"))
        result = sync(database_url, payload) if path.endswith("/sync") else load(database_url, payload)
        return handler._send_json(result)
    except InputError:
        return handler._send_json({"ok": False, "error": "invalid history input"}, 400)
    except Exception:
        return handler._send_json({"ok": False, "error": "history storage unavailable"}, 503)
