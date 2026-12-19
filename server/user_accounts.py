# Last updated: 2026-12-19 18:44 UTC · Claude (Sonnet 5.5) · sessions last 7 days (was 30), counted from sign-in and never extended; every session issued before SESSIONS_VALID_FROM (19 Dec 2026) is refused once, so everybody who used the site before signs in again. Prior: 2026-12-03 UTC · Claude (Fable 5.2) · sign-up checks the repeated password and can be opened by the caller (staging pop-up); profile fields (organisation, role), change password, sign out everywhere else. Prior: 2026-11-21 UTC · Claude (Sonnet 5.5) · Claude-first profiles (start with the Claude link; name + optional credentials afterwards; pending sessions are not sign-ins). Prior: NEW — individual user accounts (signup / login / sessions) for the `user_accounts` flag
"""Individual MeatCODE user accounts.

Why this exists: the site is gated by ONE shared password (SITE_PASSWORD, HTTP Basic). To let each person
connect *their own* Claude organization (server/claude_link.py) we first need to know who they are.

Scope, deliberately small and stdlib-only (no new dependency):
  * email + password sign-up / login / logout, cookie sessions, a /me probe
  * scrypt password hashes; session tokens stored only as SHA-256 hashes
  * invite-gated sign-up by default (SIGNUP_MODE=invite + SIGNUP_INVITE_CODE) — open registration would
    hand the corpus API to anyone on the internet, which is a product decision, not a default
  * in-memory brute-force throttle, same-origin check on every state-changing request

Nothing here talks to Claude. The functions take a `store` (see PgStore) so tests run without Postgres.
"""
import base64
import hashlib
import hmac
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

SESSION_COOKIE = "mc_session"
SESSION_DAYS = 7                  # a sign-in lasts 7 days from the moment it was made (absolute: using the site does not extend it)
# One-time refresh (Lior, 19 Dec 2026): a session issued before this instant is never accepted, so everybody who used the site
# under the old 30-day rule signs in again. New sessions are issued after it, so they are unaffected. Do not move it forward
# without meaning to sign everyone out again.
SESSIONS_VALID_FROM = datetime(2026, 12, 19, 18, 44, tzinfo=timezone.utc)
MIN_PASSWORD = 10
MAX_PASSWORD = 256            # bounds the cost of one scrypt call
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2 ** 14, 8, 1
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ─── passwords ───────────────────────────────────────────────────────────────
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32)
    return "scrypt$%d$%d$%d$%s$%s" % (_SCRYPT_N, _SCRYPT_R, _SCRYPT_P,
                                      base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, dk_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(dk_b64)
        got = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt_b64),
                             n=int(n), r=int(r), p=int(p), dklen=len(expected))
        return hmac.compare_digest(got, expected)
    except Exception:
        return False


_DUMMY_HASH = hash_password("not-a-real-password")   # equalises timing when the email is unknown


def normalize_email(email):
    e = (email or "").strip()
    if len(e) > 254 or not _EMAIL_RE.match(e):
        return None
    return e.lower()


# ─── sign-up policy ──────────────────────────────────────────────────────────
def signup_mode(env) -> str:
    """invite (default) | open | closed. Anything unrecognised is treated as closed — fail safe."""
    mode = (env.get("SIGNUP_MODE") or "invite").strip().lower()
    return mode if mode in ("invite", "open", "closed") else "closed"


def signup_allowed(env, invite_code) -> (bool, str):
    mode = signup_mode(env)
    if mode == "closed":
        return False, "Sign-up is closed."
    if mode == "open":
        return True, ""
    expected = (env.get("SIGNUP_INVITE_CODE") or "").strip()
    if not expected:
        return False, "Sign-up is by invitation and no invitation code is configured."
    if not hmac.compare_digest((invite_code or "").strip().encode(), expected.encode()):
        return False, "That invitation code isn't valid."
    return True, ""


# ─── throttle (per process; Render runs one instance) ───────────────────────
class Throttle:
    def __init__(self, limit=8, window=900):
        self.limit, self.window = limit, window
        self._hits, self._lock = {}, threading.Lock()

    def _live(self, key, now):
        hits = [t for t in self._hits.get(key, []) if now - t < self.window]
        self._hits[key] = hits
        return hits

    def blocked(self, *keys) -> bool:
        now = time.time()
        with self._lock:
            return any(len(self._live(k, now)) >= self.limit for k in keys)

    def fail(self, *keys):
        now = time.time()
        with self._lock:
            for k in keys:
                self._live(k, now).append(now)
            if len(self._hits) > 5000:                      # hard cap: drop the stalest half
                for k in sorted(self._hits, key=lambda k: max(self._hits[k] or [0]))[:2500]:
                    self._hits.pop(k, None)

    def reset(self, *keys):
        with self._lock:
            for k in keys:
                self._hits.pop(k, None)


THROTTLE = Throttle()


# ─── request helpers ─────────────────────────────────────────────────────────
def same_origin(headers) -> bool:
    """State-changing requests must come from this site. Browsers always send Origin on cross-site POSTs;
    a request with no Origin (curl, server-side) can't be a cross-site form post and is allowed."""
    origin = headers.get("Origin")
    if not origin:
        return True
    host = headers.get("X-Forwarded-Host") or headers.get("Host") or ""
    return urlparse(origin).netloc.lower() == host.split(",")[0].strip().lower()


def session_token_from_headers(headers) -> str:
    for part in (headers.get("Cookie") or "").split(";"):
        name, _, val = part.strip().partition("=")
        if name == SESSION_COOKIE and val:
            return val
    return ""


def session_ref(headers) -> str:
    """Short, non-reversible id of this login session (first 12 hex of its stored hash). Lets the usage log group a
    person's requests by session without ever storing the cookie."""
    token = session_token_from_headers(headers)
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:12] if token else ""


def _is_https(headers) -> bool:
    return (headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower() == "https"


def cookie_header(token: str, headers, clear=False) -> str:
    parts = ["%s=%s" % (SESSION_COOKIE, "" if clear else token), "Path=/", "HttpOnly", "SameSite=Lax",
             "Max-Age=%d" % (0 if clear else SESSION_DAYS * 86400)]
    if _is_https(headers):
        parts.append("Secure")
    return "; ".join(parts)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def public_user(u) -> dict:
    email = u.get("email")
    name = u.get("display_name") or (email.split("@")[0] if email else "")
    claude_only = bool(u.get("claude_only"))
    out = {"id": u["id"], "email": email, "display_name": name, "claude_only": claude_only,
           "has_credentials": bool(email),                          # can sign in with email + password
           "needs_name": claude_only and not (u.get("display_name") or "").strip()}
    for key in ("organization", "job_title"):                       # profile fields (migration 0041); absent before it
        if u.get(key):
            out[key] = u[key]
    for key in ("created_at", "last_login_at"):
        if u.get(key) is not None:
            out[key] = u[key].isoformat() if hasattr(u[key], "isoformat") else str(u[key])
    return out


# ─── operations: each returns (http_status, payload, set_cookie_or_None) ────
def _ref(token: str) -> str:
    """Same short session id as session_ref(), from a token we just issued."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


def audit(store, user_id, event, ref="", headers=None, detail=None):
    """One line in the person's audit trail (sign-up, sign-in, sign-out, profile and password changes). Best effort:
    a store without the audit table (migration 0042 not applied) or a database blip never affects the request."""
    try:
        store.add_audit(user_id, event, ref or None, ((headers.get("User-Agent") or "")[:200] if headers else None), detail)
    except Exception:
        pass


NOTE_MAX = 2000


def op_denver_note(store, user, body, headers):
    """A signed-in person's note from Denver's box (staging only; the server decides where this route exists).
    Stored with their account id. Returns (status, payload)."""
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        return 400, {"error": "Write a note first."}
    text = text.strip()
    if len(text) > NOTE_MAX or any(ord(c) < 32 and c not in "\n\r\t" for c in text):
        return 400, {"error": "A note can hold up to %d characters." % NOTE_MAX}
    chat = body.get("chat_id")
    chat = chat.strip()[:80] if isinstance(chat, str) and chat.strip() else None
    store.add_note(user["id"], text, session_ref(headers) or None, chat, ((headers.get("User-Agent") or "")[:200] or None))
    return 200, {"ok": True}


def op_signup(store, body, env, ip, headers, allow_open=False, require_profile=False):
    """require_profile: organisation and role are mandatory (the sign-up pop-up asks for them).
    allow_open: the caller has already decided this request may register without an invitation (the staging
    sign-up pop-up, for people who passed the shared site password). Everything else is unchanged."""
    ok, why = (True, "") if allow_open else signup_allowed(env, body.get("invite_code"))
    if THROTTLE.blocked("ip:" + ip):
        return 429, {"error": "Too many attempts. Try again in a few minutes."}, None
    if not ok:
        THROTTLE.fail("ip:" + ip)
        return 403, {"error": why}, None
    email = normalize_email(body.get("email"))
    password = body.get("password") or ""
    if not email:
        return 400, {"error": "Enter a valid email address."}, None
    if not isinstance(password, str) or len(password) < MIN_PASSWORD or len(password) > MAX_PASSWORD:
        return 400, {"error": "Use a password of at least %d characters." % MIN_PASSWORD}, None
    if "password_confirm" in body and body.get("password_confirm") != password:
        return 400, {"error": "The two passwords do not match."}, None
    organization, job_title = _clean(body.get("organization"), 120) or "", _clean(body.get("job_title"), 80) or ""
    if require_profile:
        if not (2 <= len(organization) <= 120):
            return 400, {"error": "Enter your organisation."}, None
        if not (2 <= len(job_title) <= 80):
            return 400, {"error": "Enter your role."}, None
    if store.get_user_by_email(email):
        return 409, {"error": "An account with this email already exists — sign in instead."}, None
    name = (body.get("display_name") or "").strip()[:80] or None
    user = store.create_user(email, hash_password(password), name)
    if require_profile:
        store.set_profile(user["id"], organization, job_title)
        user = dict(user, organization=organization, job_title=job_title)
    token = secrets.token_urlsafe(32)
    store.create_session(_hash_token(token), user["id"], SESSION_DAYS, headers.get("User-Agent", "")[:200])
    audit(store, user["id"], "signup", _ref(token), headers)
    return 201, {"ok": True, "user": public_user(user)}, cookie_header(token, headers)


def op_login(store, body, ip, headers):
    email = normalize_email(body.get("email")) or ""
    keys = ("ip:" + ip, "email:" + email)
    if THROTTLE.blocked(*keys):
        return 429, {"error": "Too many attempts. Try again in a few minutes."}, None
    password = body.get("password") or ""
    user = store.get_user_by_email(email) if email and isinstance(password, str) and len(password) <= MAX_PASSWORD else None
    good = verify_password(password if isinstance(password, str) else "", user["password_hash"] if user else _DUMMY_HASH)
    if not (user and good) or user.get("disabled"):
        THROTTLE.fail(*keys)
        return 401, {"error": "Email or password is incorrect."}, None
    THROTTLE.reset(*keys)
    token = secrets.token_urlsafe(32)
    store.create_session(_hash_token(token), user["id"], SESSION_DAYS, headers.get("User-Agent", "")[:200])
    store.touch_login(user["id"])
    audit(store, user["id"], "login", _ref(token), headers)
    return 200, {"ok": True, "user": public_user(user)}, cookie_header(token, headers)


def op_logout(store, headers):
    token = session_token_from_headers(headers)
    if token:
        try:
            who = store.session_user(_hash_token(token))
        except Exception:
            who = None
        if who:
            audit(store, who["id"], "logout", _ref(token), headers)
        store.delete_session(_hash_token(token))
    return 200, {"ok": True}, cookie_header("", headers, clear=True)


def current_user(store, headers, allow_pending=False):
    """The signed-in user for this request, or None. Never raises: a store outage reads as 'signed out'.
    A *pending* session (handed out when Claude linking starts, before it completes) is NOT a sign-in: it is
    only returned when the caller explicitly allows it, to finish the link."""
    token = session_token_from_headers(headers)
    if not token:
        return None
    try:
        u = store.session_user(_hash_token(token))
    except Exception:
        return None
    if not u or u.get("disabled"):
        return None
    if u.get("pending") and not allow_pending:
        return None
    return u


# ─── Claude-first accounts: start with the Claude link, add a name (and optionally credentials) afterwards ───
def op_start_claude_profile(store, ip, headers):
    """First click on 'Link your Claude organization' from a visitor with no session: create an unnamed,
    credential-less profile and a PENDING session so the browser can finish the approval. Grants no access.
    Returns (user, set_cookie) or (None, None) when this IP is starting too many."""
    if THROTTLE.blocked("start:" + ip):
        return None, None
    THROTTLE.fail("start:" + ip)                                  # every anonymous start counts, success or not
    try:
        store.purge_stale_provisional()
    except Exception:
        pass
    user = store.create_claude_user()
    token = secrets.token_urlsafe(32)
    store.create_session(_hash_token(token), user["id"], 1, headers.get("User-Agent", "")[:200], pending=True)
    return user, cookie_header(token, headers)


def op_set_name(store, user, body):
    name = " ".join(str(body.get("display_name") or "").split())      # collapse whitespace/newlines
    if len(name) < 2 or len(name) > 80 or any(ord(c) < 32 for c in name):
        return 400, {"error": "Enter a name between 2 and 80 characters."}
    store.set_display_name(user["id"], name)
    return 200, {"ok": True, "display_name": name}


def _clean(value, limit):
    text = " ".join(str(value or "").split())
    return None if any(ord(c) < 32 for c in text) or len(text) > limit else text


def op_update_profile(store, user, body):
    """Name (required) plus optional organisation and role. A body with only display_name behaves as op_set_name."""
    name = _clean(body.get("display_name"), 80)
    if name is None or len(name) < 2:
        return 400, {"error": "Enter a name between 2 and 80 characters."}
    store.set_display_name(user["id"], name)
    out = {"ok": True, "display_name": name}
    if "organization" in body or "job_title" in body:
        organization, job_title = _clean(body.get("organization"), 120), _clean(body.get("job_title"), 80)
        if organization is None or job_title is None:
            return 400, {"error": "Organisation is limited to 120 characters and role to 80."}
        store.set_profile(user["id"], organization or None, job_title or None)
        out.update(organization=organization, job_title=job_title)
    return 200, out


def audit_admins(env) -> set:
    """Emails allowed to open the user audit (AUDIT_ADMIN_EMAILS, comma separated). Empty = nobody."""
    return {e for e in (normalize_email(x) for x in (env.get("AUDIT_ADMIN_EMAILS") or "").split(",")) if e}


def is_audit_admin(user, env) -> bool:
    email = normalize_email((user or {}).get("email"))
    return bool(email and email in audit_admins(env))


def op_change_password(store, user, body, ip, headers):
    """Needs the current password. On success every OTHER session of this person is signed out."""
    keys = ("ip:" + ip, "pw:%s" % user["id"])
    if THROTTLE.blocked(*keys):
        return 429, {"error": "Too many attempts. Try again in a few minutes."}
    current, new = body.get("current_password") or "", body.get("new_password") or ""
    stored = store.password_hash(user["id"])
    if not stored:
        return 409, {"error": "This profile has no password yet. Add an email and password first."}
    if not isinstance(current, str) or len(current) > MAX_PASSWORD or not verify_password(current, stored):
        THROTTLE.fail(*keys)
        return 401, {"error": "The current password is incorrect."}
    if not isinstance(new, str) or len(new) < MIN_PASSWORD or len(new) > MAX_PASSWORD:
        return 400, {"error": "Use a password of at least %d characters." % MIN_PASSWORD}
    if body.get("new_password_confirm") != new:
        return 400, {"error": "The two passwords do not match."}
    if new == current:
        return 400, {"error": "Choose a password different from the current one."}
    THROTTLE.reset(*keys)
    store.set_password(user["id"], hash_password(new))
    store.delete_other_sessions(user["id"], _hash_token(session_token_from_headers(headers) or ""))
    audit(store, user["id"], "password_changed", session_ref(headers), headers)
    return 200, {"ok": True}


def profile_details(store, user):
    """The user plus the profile fields, tolerant of a database that has not had migration 0041 yet."""
    try:
        extra = store.profile_fields(user["id"]) or {}
    except Exception:
        extra = {}
    return {**user, **extra}


def op_set_credentials(store, user, body):
    """A Claude-only profile can add email + password so it can sign in from another device."""
    if user.get("email"):
        return 409, {"error": "This profile already has an email."}
    email = normalize_email(body.get("email"))
    password = body.get("password") or ""
    if not email:
        return 400, {"error": "Enter a valid email address."}
    if not isinstance(password, str) or len(password) < MIN_PASSWORD or len(password) > MAX_PASSWORD:
        return 400, {"error": "Use a password of at least %d characters." % MIN_PASSWORD}
    if store.get_user_by_email(email) or not store.set_credentials(user["id"], email, hash_password(password)):
        return 409, {"error": "That email is already used by another account."}
    return 200, {"ok": True, "email": email}


# ─── Postgres store ──────────────────────────────────────────────────────────
class PgStore:
    """Thin psycopg2 wrapper. One short-lived connection per call (Neon pools badly across threads)."""

    def __init__(self, database_url):
        self.url = database_url

    def _run(self, sql, params=(), fetch="none"):
        import psycopg2
        from psycopg2.extras import RealDictCursor
        conn = psycopg2.connect(self.url)
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, params)
                out = None
                if fetch == "one" and cur.description:
                    row = cur.fetchone()
                    out = dict(row) if row else None
                elif fetch == "all" and cur.description:
                    out = [dict(r) for r in cur.fetchall()]
            conn.commit()
            return out
        finally:
            conn.close()

    def get_user_by_email(self, email):
        return self._run("SELECT id, email, password_hash, display_name, disabled FROM app_users WHERE lower(email)=lower(%s)",
                         (email,), "one")

    def create_user(self, email, password_hash, display_name):
        return self._run("INSERT INTO app_users (email, password_hash, display_name) VALUES (%s,%s,%s) "
                         "RETURNING id, email, display_name, disabled", (email, password_hash, display_name), "one")

    def create_claude_user(self):
        return self._run("INSERT INTO app_users (claude_only) VALUES (TRUE) "
                         "RETURNING id, email, display_name, disabled, claude_only", (), "one")

    def set_display_name(self, user_id, name):
        self._run("UPDATE app_users SET display_name=%s WHERE id=%s", (name, user_id))

    def set_profile(self, user_id, organization, job_title):
        self._run("UPDATE app_users SET organization=%s, job_title=%s WHERE id=%s", (organization, job_title, user_id))

    def add_audit(self, user_id, event, ref, user_agent, detail=None):
        self._run("INSERT INTO app_audit_log (user_id, event, session_ref, user_agent, detail) VALUES (%s,%s,%s,%s,%s)",
                  (user_id, event[:40], ref, user_agent, (detail or None) and str(detail)[:300]))

    def add_note(self, user_id, text, ref, chat_id, user_agent):
        # app_denver_notes (migration 0044): one row per note a signed-in person sends from Denver's box on staging.
        self._run("INSERT INTO app_denver_notes (user_id, note, session_ref, chat_id, user_agent) VALUES (%s,%s,%s,%s,%s)",
                  (user_id, text, ref, chat_id, user_agent))

    # ── audit views (admin only; see AUDIT_ADMIN_EMAILS) ──
    def audit_users(self):
        return self._run(
            "SELECT u.id, u.email, u.display_name, u.organization, u.job_title, u.disabled, u.created_at, u.last_login_at, "
            "(SELECT count(*)::int FROM app_sessions s WHERE s.user_id=u.id AND s.expires_at > now() AND s.created_at >= %s) AS open_sessions, "
            "(SELECT count(*)::int FROM app_usage_log l WHERE l.user_id=u.id) AS requests, "
            "(SELECT max(l.created_at) FROM app_usage_log l WHERE l.user_id=u.id) AS last_request_at, "
            "(SELECT c.status FROM claude_connections c WHERE c.user_id=u.id) AS claude_status "
            "FROM app_users u ORDER BY u.created_at DESC LIMIT 500", (SESSIONS_VALID_FROM,), "all") or []

    def audit_user(self, user_id, limit=500):
        user = self._run(
            "SELECT id, email, display_name, organization, job_title, disabled, claude_only, created_at, last_login_at "
            "FROM app_users WHERE id=%s", (user_id,), "one")
        if not user:
            return None
        sessions = self._run(
            "SELECT left(token_hash, 12) AS session_ref, created_at, expires_at, user_agent, pending FROM app_sessions "
            "WHERE user_id=%s ORDER BY created_at DESC", (user_id,), "all") or []
        try:
            events = self._run(
                "SELECT created_at, event, session_ref, user_agent, detail FROM app_audit_log WHERE user_id=%s "
                "ORDER BY created_at DESC, id DESC LIMIT %s", (user_id, int(limit)), "all") or []
        except Exception:                                    # migration 0042 not applied yet
            events = None
        activity = self._run(
            "SELECT created_at, route, kind, model, input_tokens, output_tokens, status, billed_to, session_ref, "
            "input_text, output_text FROM app_usage_log WHERE user_id=%s ORDER BY created_at DESC, id DESC LIMIT %s",
            (user_id, int(limit)), "all") or []
        claude = self._run(
            "SELECT status, linked_at, last_used_at, last_error, needs_credits FROM claude_connections WHERE user_id=%s",
            (user_id,), "one")
        return {"user": user, "sessions": sessions, "events": events, "activity": activity, "claude": claude}

    def profile_fields(self, user_id):
        return self._run("SELECT organization, job_title, created_at, last_login_at FROM app_users WHERE id=%s",
                         (user_id,), "one")

    def password_hash(self, user_id):
        row = self._run("SELECT password_hash FROM app_users WHERE id=%s", (user_id,), "one")
        return (row or {}).get("password_hash")

    def set_password(self, user_id, password_hash):
        self._run("UPDATE app_users SET password_hash=%s WHERE id=%s", (password_hash, user_id))

    def delete_other_sessions(self, user_id, keep_token_hash):
        self._run("DELETE FROM app_sessions WHERE user_id=%s AND token_hash<>%s", (user_id, keep_token_hash))

    def set_credentials(self, user_id, email, password_hash):
        """False when the email is taken (unique index) — never raises for that."""
        import psycopg2
        try:
            self._run("UPDATE app_users SET email=%s, password_hash=%s WHERE id=%s AND email IS NULL",
                      (email, password_hash, user_id))
            return True
        except psycopg2.errors.UniqueViolation:
            return False

    def activate_sessions(self, user_id):
        """The Claude link completed: this person's pending session becomes a real one — and counts as a login."""
        self._run("UPDATE app_sessions SET pending=FALSE, created_at=now(), expires_at = now() + (%s || ' days')::interval "
                  "WHERE user_id=%s AND pending", (str(SESSION_DAYS), user_id))
        self._run("UPDATE app_users SET last_login_at=now() WHERE id=%s", (user_id,))

    def purge_stale_provisional(self):
        """Claude-only profiles that never finished linking (abandoned clicks) are removed after a day."""
        self._run("DELETE FROM app_users u WHERE u.claude_only AND u.created_at < now() - interval '1 day' "
                  "AND NOT EXISTS (SELECT 1 FROM claude_connections c WHERE c.user_id=u.id AND c.status='linked')")

    def touch_login(self, user_id):
        self._run("UPDATE app_users SET last_login_at=now() WHERE id=%s", (user_id,))

    def create_session(self, token_hash, user_id, days, user_agent, pending=False):
        self._run("DELETE FROM app_sessions WHERE expires_at < now() OR created_at < %s", (SESSIONS_VALID_FROM,))
        self._run("INSERT INTO app_sessions (token_hash, user_id, expires_at, user_agent, pending) "
                  "VALUES (%s,%s, now() + (%s || ' days')::interval, %s, %s)",
                  (token_hash, user_id, str(days), user_agent, bool(pending)))

    def session_user(self, token_hash):
        return self._run("SELECT u.id, u.email, u.display_name, u.disabled, u.claude_only, s.pending FROM app_sessions s "
                         "JOIN app_users u ON u.id = s.user_id WHERE s.token_hash=%s AND s.expires_at > now() AND s.created_at >= %s",
                         (token_hash, SESSIONS_VALID_FROM), "one")

    def delete_session(self, token_hash):
        self._run("DELETE FROM app_sessions WHERE token_hash=%s", (token_hash,))
