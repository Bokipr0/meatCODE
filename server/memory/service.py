# Last updated: 2026-12-12 15:56 UTC · Claude (Sonnet 5.5) · review fixes: per-user advisory lock on every mutation, expiry in its own transaction, expired drafts hidden, size ceiling after cleaning, stricter id/label/retention validation. Prev: 2026-12-12 14:51 UTC · Claude (Sonnet 5.5) · NEW — per-user memory service: MemoryService (import, review, commit, context packs, pause/delete, maintenance)
"""The per-user memory service (deliverable 2 of AGENT_BRIEF.md).

Hard rules this module keeps (each has a test in tests/test_memory_service_pg.py):
  * consent is per import: start_import() writes the consent record; there is no "always import" path;
  * identifiers are removed BEFORE anything is stored or sent to a model (the original text never touches the database);
  * nothing is `accepted` without commit_facts(); onboarding calls it only after explicit category consent and candidate
    validation, then deletes rejected drafts;
  * embeddings exist only for accepted facts and are computed from the (possibly user-edited) final text;
  * get_context_pack() returns nothing when personalisation is paused, and never a category the import did not consent to;
  * delete_* really delete (facts, embeddings, raw text). Only the memory_imports row stays, as proof, with status 'deleted';
  * every query filters on user_id AND runs under row-level security with app.user_id set (a second lock, see store.py);
  * nothing here writes to the shared LightRAG graph or corpus. Graph links are names looked up read-only through `linker`.

Failure policy: the service fails CLOSED. No configured policy version -> no import can start. No distiller -> no proposal.
No embedder -> nothing can be accepted. It never falls back to something that would send user text somewhere unreviewed.
Errors carry ids and short reasons, never user text (errors.py).
"""
import json
import logging
import math
import os
import re
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from . import constants as C
from . import profile as P
from .distill import normalise_candidates
from .embed import OllamaEmbedder, validate_vector, vector_literal
from .errors import (ConsentError, DistillationError, EmbeddingError, InvalidInput, InvalidState, MemoryServiceError,
                     NotConfigured, NotFound)
from .minimise import contains_sensitive, minimise, minimise_report
from .store import PgStore

log = logging.getLogger("memory.service")        # ids, step names and exception class names only: never user text

_LABEL_RE = re.compile(r"[a-z0-9_.:-]{1,40}")                 # used with fullmatch: a trailing newline is NOT accepted
_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
_MAX_TASK_CHARS = 2000            # the question text is embedded in memory only (never stored); this bounds that call
_MAX_ENTITIES = 10

_IMPORT_COLUMNS = ("id, source, source_label, categories, policy_version, consented_at, status, facts_proposed, "
                   "facts_accepted, created_at, committed_at, deleted_at")
_FACT_COLUMNS = ("id, import_id, kind, category, text, weight, confidence, status, user_edited, graph_entity_ids, "
                 "accepted_at, last_used_at")
_DRAFT_COLUMNS = "id, import_id, kind, category, text, support_snippet, confidence, status, graph_entity_ids, expires_at"
# The facts that may feed the profile and the packs: accepted, from a committed import, in a category that import consented to.
_ELIGIBLE_FROM = ("FROM memory_module.memory_facts f JOIN memory_module.memory_imports i ON i.id = f.import_id AND i.user_id = f.user_id "
                  "WHERE f.user_id = %s AND f.status = 'accepted' AND i.status = 'committed' AND f.category = ANY (i.categories)")
_ELIGIBLE_COLUMNS = "f.id, f.import_id, f.kind, f.category, f.text, f.weight, f.confidence, f.accepted_at, f.graph_entity_ids"


def _plain(value):
    """JSON-safe copy of a row (datetime -> ISO string, UUID/Decimal -> str/float)."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    return value


def _uid(value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise InvalidInput("user id must be a positive integer")
    return value


def _import_id(value):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise InvalidInput("import id must be a UUID") from None


def _fact_id(value):
    if isinstance(value, bool):
        raise InvalidInput("fact id must be a positive integer")
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 19:     # JSON object keys arrive as strings
        value = int(value)
    if not isinstance(value, int) or value <= 0:
        raise InvalidInput("fact id must be a positive integer")
    return value


def _has_content(text):
    """True when something other than removal placeholders, spaces and punctuation is left."""
    rest = text
    for p in C.PLACEHOLDERS:
        rest = rest.replace(p, " ")
    return re.search(r"\w", rest) is not None


class MemoryService:
    """See the module docstring. `store` is a PgStore (or anything with .tx(user_id) and .user_ids()).

    distiller   object with distil(text, categories) -> list[dict]  (distill.LLMDistiller). None = proposing is not configured.
    embedder    object with embed(list[str]) -> list[1024-d vectors] (embed.OllamaEmbedder). None = accepting is not configured.
    linker      optional object with link(text) -> list[str] of LightRAG entity NAMES (read-only lookup, errors are swallowed).
    policy_versions  the consent-text versions that may be consented to (open decision 4: Lior owns the text). None/empty = no import can start.
    clock       callable returning an aware datetime (tests inject one; maintenance and expiry use it, not the database clock).
    """

    def __init__(self, store, *, distiller=None, embedder=None, linker=None, policy_versions=None, clock=None,
                 delete_raw_on_commit=True, decay_half_life_days=C.DECAY_HALF_LIFE_DAYS, weight_floor=C.WEIGHT_FLOOR,
                 access_log_days=C.ACCESS_LOG_DAYS, min_snippet_similarity=C.MIN_SNIPPET_SIMILARITY):
        self.store = store
        self.distiller = distiller
        self.embedder = embedder
        self.linker = linker
        self.policy_versions = frozenset(policy_versions or ())
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self.delete_raw_on_commit = delete_raw_on_commit
        self.decay_half_life_days = decay_half_life_days
        self.weight_floor = weight_floor
        self.access_log_days = access_log_days
        self.min_snippet_similarity = min_snippet_similarity
        self._lock = threading.Lock()
        self._inflight = set()

    @classmethod
    def from_env(cls, environ=None, **kwargs):
        """MEMORY_DATABASE_URL (the dedicated NOBYPASSRLS role; NOT the accounts owner DSN) and MEMORY_POLICY_VERSIONS (comma list).
        The embedder is the local Ollama bge-m3; a distiller is NOT created here (open decision 5), pass one in."""
        env = os.environ if environ is None else environ
        versions = [v.strip() for v in (env.get("MEMORY_POLICY_VERSIONS") or "").split(",") if v.strip()]
        if "embedder" not in kwargs:
            kwargs["embedder"] = OllamaEmbedder()
        return cls(PgStore(env.get("MEMORY_DATABASE_URL")), policy_versions=versions, **kwargs)

    # ------------------------------------------------------------------ small helpers

    def _now(self):
        now = self._clock()
        if now.tzinfo is None:
            raise InvalidInput("clock must return an aware datetime")
        return now

    def _lock_user(self, cur, user_id):
        """Serialise every MUTATION of one user's memory: first statement of each writing transaction, before any row lock.

        Without it two overlapping requests of one user lose updates (both rebuild the profile from their own snapshot, the last write
        wins, and a deleted or paused fact can linger in the stored summary) and delete_all can miss drafts that a concurrent proposal is
        still committing or deadlock with a commit. A transaction-level advisory lock is released at commit/rollback; reads never take it.
        """
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('memory_module.user'), %s)", (user_id % 2147483647,))

    def _get_import(self, cur, user_id, import_id, *, lock=False):
        cur.execute("SELECT " + _IMPORT_COLUMNS + " FROM memory_module.memory_imports WHERE id = %s AND user_id = %s"
                    + (" FOR UPDATE" if lock else ""), (import_id, user_id))
        row = cur.fetchone()
        if row is None:
            raise NotFound("import not found")
        return row

    def _categories(self, categories):
        if isinstance(categories, (str, bytes)) or not hasattr(categories, "__iter__"):
            raise InvalidInput("categories must be a list")
        cats = list(categories)
        if not cats:
            raise ConsentError("no category was ticked: nothing to consent to")
        if any(c not in C.CATEGORIES for c in cats):
            raise InvalidInput("unknown category")
        return [c for c in C.CATEGORIES if c in cats]               # canonical order, no duplicates

    def _eligible_facts(self, cur, user_id):
        cur.execute("SELECT " + _ELIGIBLE_COLUMNS + " " + _ELIGIBLE_FROM, (user_id,))
        return cur.fetchall()

    def _link(self, text):
        """Read-only graph entity names for a term fact. Never raises: a missing link is not an error."""
        if self.linker is None:
            return []
        try:
            found = self.linker.link(text)
        except Exception:
            return []
        out = []
        if isinstance(found, (list, tuple)):
            for name in found:
                if isinstance(name, str) and 0 < len(name.strip()) <= 120 and name.strip() not in out and len(out) < _MAX_ENTITIES:
                    out.append(name.strip())
        return out

    def _embed(self, texts):
        if self.embedder is None:
            raise NotConfigured("no embedder configured: facts cannot be accepted")
        try:
            vectors = self.embedder.embed(list(texts))
        except MemoryServiceError:
            raise
        except Exception as exc:
            raise EmbeddingError("embedding failed: " + type(exc).__name__) from None
        if len(vectors) != len(texts):
            raise EmbeddingError("embedder returned the wrong number of vectors")
        return [vector_literal(validate_vector(v)) for v in vectors]

    def _rebuild_profile(self, cur, user_id, now):
        """Recompute summary + profile JSON from the eligible facts and bump the version. Leaves the pause switch alone. Returns the new version."""
        summary, profile = P.build_profile(self._eligible_facts(cur, user_id))
        cur.execute(
            "INSERT INTO memory_module.memory_profile (user_id, version, summary, profile, updated_at) VALUES (%s, 1, %s, %s::jsonb, %s) "
            "ON CONFLICT (user_id) DO UPDATE SET version = memory_module.memory_profile.version + 1, summary = EXCLUDED.summary, "
            "profile = EXCLUDED.profile, updated_at = EXCLUDED.updated_at RETURNING version",
            (user_id, summary, json.dumps(profile), now))
        return cur.fetchone()["version"]

    # ------------------------------------------------------------------ 1. consent + import

    def start_import(self, user_id, source, categories, policy_version, *, text, source_label=None, retention_hours=None):
        """Write the consent record and store the MINIMISED paste. Returns the import id and what was removed (counts only).

        Deviation from the brief's literal signature: `text` is a required keyword, so the consent record and the raw row are
        created in ONE transaction (no consent record without content, no content without a consent record).
        """
        user_id = _uid(user_id)
        if source not in ("paste", "export_file"):
            raise ConsentError("unsupported import source")
        cats = self._categories(categories)
        if not self.policy_versions:
            raise NotConfigured("no consent policy version is configured")
        if not isinstance(policy_version, str) or policy_version not in self.policy_versions:
            raise ConsentError("unknown policy version")
        hours = C.RAW_TTL_HOURS if retention_hours is None else retention_hours
        if isinstance(hours, bool) or not isinstance(hours, (int, float)) or not math.isfinite(hours) or hours <= 0:
            raise InvalidInput("retention_hours must be a positive number")
        if hours > C.RAW_TTL_HOURS:
            raise ConsentError("raw uploads are kept at most %d hours in v1" % C.RAW_TTL_HOURS)
        if not isinstance(text, str) or not text.strip():
            raise InvalidInput("nothing to import")
        if len(text) > C.MAX_PASTE_CHARS:
            raise InvalidInput("paste is over %d characters" % C.MAX_PASTE_CHARS)
        label = None
        if source_label is not None:
            if not isinstance(source_label, str) or len(source_label) > C.MAX_LABEL_CHARS:
                raise InvalidInput("label must be text of at most %d characters" % C.MAX_LABEL_CHARS)
            label = minimise(source_label).strip() or None

        clean, removed = minimise_report(text, allow_sensitive="sensitive" in cats)      # BEFORE anything is stored
        if not _has_content(clean):
            raise InvalidInput("nothing is left of the paste after personal identifiers were removed")
        if len(clean) > C.MAX_PASTE_CHARS:         # placeholders can be longer than what they replace ("@ab" -> "[handle]"): the size ceiling holds AFTER cleaning too
            raise InvalidInput("paste is over %d characters once personal identifiers are replaced" % C.MAX_PASTE_CHARS)

        now = self._now()
        expires = now + timedelta(hours=hours)
        try:
            with self.store.tx(user_id) as cur:
                cur.execute(
                    "INSERT INTO memory_module.memory_imports (user_id, source, source_label, categories, policy_version, consented_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                    (user_id, source, label, cats, policy_version, now))
                import_id = str(cur.fetchone()["id"])
                cur.execute("INSERT INTO memory_module.memory_import_raw (import_id, user_id, content, expires_at) VALUES (%s, %s, %s, %s)",
                            (import_id, user_id, clean, expires))
        except Exception as exc:
            import psycopg2.errors
            if isinstance(exc, psycopg2.errors.ForeignKeyViolation):
                raise NotFound("user not found") from None
            raise
        return {"import_id": import_id, "status": "draft", "categories": cats, "policy_version": policy_version,
                "consented_at": now.isoformat(), "raw_expires_at": expires.isoformat(), "removed": removed, "chars_kept": len(clean)}

    # ------------------------------------------------------------------ 2. proposals (distillation)

    def propose_facts(self, user_id, import_id):
        """Distil the stored (minimised) text into DRAFT facts. One bounded model call; validation precedes acceptance."""
        user_id, iid = _uid(user_id), _import_id(import_id)
        if self.distiller is None:
            raise NotConfigured("no distiller configured")
        key = (user_id, iid)
        with self._lock:
            if key in self._inflight:
                raise InvalidState("a proposal for this import is already running")
            self._inflight.add(key)
        try:
            with self.store.tx(user_id) as cur:
                imp = self._get_import(cur, user_id, iid)
                text = self._proposable_text(cur, user_id, imp)
            cats = list(imp["categories"])
            text = minimise(text, allow_sensitive="sensitive" in cats)           # again: the filter may have improved since the upload
            try:
                candidates = self.distiller.distil(text, cats)                   # OUTSIDE any transaction: a slow model must not hold a connection
            except MemoryServiceError:
                raise
            except Exception as exc:
                raise DistillationError("distiller failed: " + type(exc).__name__) from None
            facts, dropped = normalise_candidates(candidates, text, cats)
            for fact in facts:
                fact["graph_entity_ids"] = self._link(fact["text"]) if fact["kind"] == "term" else []

            with self.store.tx(user_id) as cur:
                self._lock_user(cur, user_id)
                imp = self._get_import(cur, user_id, iid, lock=True)
                expires = self._proposable_expiry(cur, user_id, imp)
                ids = []
                for fact in facts:
                    cur.execute(
                        "INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, support_snippet, confidence, "
                        "status, graph_entity_ids, expires_at) VALUES (%s, %s, %s, %s, %s, %s, %s, 'draft', %s, %s) RETURNING id",
                        (user_id, iid, fact["kind"], fact["category"], fact["text"], fact["support_snippet"], fact["confidence"],
                         fact["graph_entity_ids"], expires))
                    ids.append(cur.fetchone()["id"])
                cur.execute("UPDATE memory_module.memory_imports SET facts_proposed = %s WHERE id = %s AND user_id = %s",
                            (len(ids), iid, user_id))
                cur.execute("SELECT " + _DRAFT_COLUMNS + " FROM memory_module.memory_facts WHERE user_id = %s AND import_id = %s "
                            "AND status = 'draft' ORDER BY id", (user_id, iid))
                drafts = cur.fetchall()
            return {"import_id": iid, "proposed": len(drafts), "dropped": dropped, "facts": _plain(drafts)}
        finally:
            with self._lock:
                self._inflight.discard(key)

    def _proposable_text(self, cur, user_id, imp):
        if imp["status"] != "draft":
            raise InvalidState("import is %s, not draft" % imp["status"])
        cur.execute("SELECT content, expires_at FROM memory_module.memory_import_raw WHERE import_id = %s AND user_id = %s",
                    (imp["id"], user_id))
        raw = cur.fetchone()
        if raw is None or raw["expires_at"] <= self._now():
            raise InvalidState("the raw upload has expired or was removed; start a new import")
        cur.execute("SELECT count(*) AS n FROM memory_module.memory_facts WHERE user_id = %s AND import_id = %s", (user_id, imp["id"]))
        if cur.fetchone()["n"] or imp["facts_proposed"]:
            raise InvalidState("facts were already proposed for this import")      # a second call would be paid for twice
        return raw["content"]

    def _proposable_expiry(self, cur, user_id, imp):
        cur.execute("SELECT expires_at FROM memory_module.memory_import_raw WHERE import_id = %s AND user_id = %s", (imp["id"], user_id))
        raw = cur.fetchone()
        if imp["status"] != "draft" or raw is None or raw["expires_at"] <= self._now():
            raise InvalidState("import changed while proposing")
        cur.execute("SELECT count(*) AS n FROM memory_module.memory_facts WHERE user_id = %s AND import_id = %s", (user_id, imp["id"]))
        if cur.fetchone()["n"]:
            raise InvalidState("facts were already proposed for this import")
        return raw["expires_at"]               # drafts live exactly as long as the raw upload they came from

    # ------------------------------------------------------------------ 3. reading drafts before the category-consented submit commits them

    def get_review(self, user_id, import_id):
        """The import and its validated DRAFT facts (with their source excerpts)."""
        user_id, iid = _uid(user_id), _import_id(import_id)
        with self.store.tx(user_id) as cur:
            imp = self._get_import(cur, user_id, iid)
            cur.execute("SELECT " + _DRAFT_COLUMNS + " FROM memory_module.memory_facts WHERE user_id = %s AND import_id = %s "
                        "AND status = 'draft' AND expires_at > %s ORDER BY id", (user_id, iid, self._now()))     # expired drafts are gone for the user even before maintenance runs
            drafts = cur.fetchall()
        return {"import": _plain(imp), "facts": _plain(drafts)}

    def list_imports(self, user_id):
        user_id = _uid(user_id)
        with self.store.tx(user_id) as cur:
            cur.execute(
                "SELECT " + ", ".join("i." + c.strip() for c in _IMPORT_COLUMNS.split(",")) + ", "
                "(SELECT count(*) FROM memory_module.memory_facts f WHERE f.import_id = i.id AND f.user_id = i.user_id "
                "   AND f.status IN ('accepted', 'paused')) AS live_facts, "
                "(SELECT r.expires_at FROM memory_module.memory_import_raw r WHERE r.import_id = i.id AND r.user_id = i.user_id) AS raw_expires_at "
                "FROM memory_module.memory_imports i WHERE i.user_id = %s ORDER BY i.created_at DESC, i.id", (user_id,))
            return _plain(cur.fetchall())

    def list_facts(self, user_id, *, import_id=None, include_drafts=False):
        """The user's facts, never with embeddings. Default: accepted and paused ("What the Oracle knows about you")."""
        user_id = _uid(user_id)
        sql, args = "SELECT " + _FACT_COLUMNS + " FROM memory_module.memory_facts WHERE user_id = %s AND status IN ('accepted', 'paused')", [user_id]
        if include_drafts:
            sql = sql[:-len("status IN ('accepted', 'paused')")] + "(status IN ('accepted', 'paused') OR (status = 'draft' AND expires_at > %s))"
            args.append(self._now())
        if import_id is not None:
            sql, args = sql + " AND import_id = %s", args + [_import_id(import_id)]
        with self.store.tx(user_id) as cur:
            cur.execute(sql + " ORDER BY id", args)
            return _plain(cur.fetchall())

    def get_profile(self, user_id):
        user_id = _uid(user_id)
        with self.store.tx(user_id) as cur:
            cur.execute("SELECT version, summary, profile, personalization_enabled, updated_at FROM memory_module.memory_profile "
                        "WHERE user_id = %s", (user_id,))
            row = cur.fetchone()
        return _plain(row) if row else {"version": 0, "summary": None, "profile": {}, "personalization_enabled": True, "updated_at": None}

    # ------------------------------------------------------------------ 4. commit facts the user consented to by category

    def commit_facts(self, user_id, import_id, accepted_ids, edits=None):
        """Accept the listed drafts (with optional text edits), delete every other draft, embed, rebuild the profile, delete the raw upload.

        Atomic: if embedding any accepted fact fails, nothing is accepted. An empty `accepted_ids` rejects everything (import -> 'discarded').
        """
        user_id, iid = _uid(user_id), _import_id(import_id)
        if not isinstance(accepted_ids, (list, tuple, set, frozenset)):
            raise InvalidInput("accepted_ids must be a list")
        ids = sorted({_fact_id(i) for i in accepted_ids})
        if len(ids) > C.MAX_FACTS_PER_IMPORT:
            raise InvalidInput("too many facts")
        raw_edits = {}
        if edits is not None:
            if not isinstance(edits, dict):
                raise InvalidInput("edits must be a mapping of fact id to text")
            raw_edits = {_fact_id(k): v for k, v in edits.items()}
            if not set(raw_edits) <= set(ids):
                raise InvalidInput("only accepted facts can be edited")

        with self.store.tx(user_id) as cur:
            imp = self._get_import(cur, user_id, iid)
            drafts = self._load_drafts(cur, user_id, iid, imp, ids)
        final = {}
        for fid in ids:
            draft = drafts[fid]
            text = draft["text"]
            if fid in raw_edits:
                text = self._clean_fact_text(raw_edits[fid], draft["category"])
            final[fid] = text
        # Only short memory snippets need semantic vectors. Persona, interests, terms and style
        # are already structured and usable without an embedding service in the dev MVP.
        vector_ids = [i for i in ids if drafts[i]["kind"] == "snippet"]
        vectors = dict(zip(vector_ids, self._embed([final[i] for i in vector_ids]))) if vector_ids else {}
        links = {i: (self._link(final[i]) if drafts[i]["kind"] == "term" and final[i] != drafts[i]["text"] else None) for i in ids}

        now = self._now()
        with self.store.tx(user_id) as cur:
            self._lock_user(cur, user_id)
            imp = self._get_import(cur, user_id, iid, lock=True)
            self._load_drafts(cur, user_id, iid, imp, ids, lock=True)         # re-check under the lock: nothing changed since the read
            for fid in ids:
                edited = final[fid] != drafts[fid]["text"]
                cur.execute(
                    "UPDATE memory_module.memory_facts SET status = 'accepted', text = %s, user_edited = %s, embedding = %s::vector, "
                    "support_snippet = NULL, expires_at = NULL, accepted_at = %s, weight = COALESCE(confidence, 0.5), updated_at = %s, "
                    "graph_entity_ids = COALESCE(%s, graph_entity_ids) "
                    "WHERE id = %s AND user_id = %s AND import_id = %s AND status = 'draft'",
                    (final[fid], edited, vectors.get(fid), now, now, links[fid], fid, user_id, iid))
                if cur.rowcount != 1:
                    raise InvalidState("a draft changed while committing")
            cur.execute("DELETE FROM memory_module.memory_facts WHERE user_id = %s AND import_id = %s AND status = 'draft'", (user_id, iid))
            rejected = cur.rowcount
            if ids:
                cur.execute("UPDATE memory_module.memory_imports SET status = 'committed', committed_at = %s, facts_accepted = %s "
                            "WHERE id = %s AND user_id = %s", (now, len(ids), iid, user_id))
            else:
                cur.execute("UPDATE memory_module.memory_imports SET status = 'discarded' WHERE id = %s AND user_id = %s", (iid, user_id))
            raw_deleted = False
            if self.delete_raw_on_commit or not ids:
                cur.execute("DELETE FROM memory_module.memory_import_raw WHERE import_id = %s AND user_id = %s", (iid, user_id))
                raw_deleted = cur.rowcount > 0
            version = self._rebuild_profile(cur, user_id, now) if ids else None
        return {"import_id": iid, "status": "committed" if ids else "discarded", "accepted": len(ids), "rejected": rejected,
                "profile_version": version, "raw_deleted": raw_deleted}

    def _load_drafts(self, cur, user_id, iid, imp, ids, *, lock=False):
        if imp["status"] != "draft":
            raise InvalidState("import is %s, not draft" % imp["status"])
        cur.execute("SELECT id, kind, category, text, expires_at FROM memory_module.memory_facts WHERE user_id = %s AND import_id = %s "
                    "AND status = 'draft' ORDER BY id" + (" FOR UPDATE" if lock else ""), (user_id, iid))
        drafts = {r["id"]: r for r in cur.fetchall()}
        if not set(ids) <= set(drafts):
            raise NotFound("some facts are not drafts of this import")
        now = self._now()
        if ids and any(d["expires_at"] is not None and d["expires_at"] <= now for d in drafts.values()):     # rejecting everything stays possible
            raise InvalidState("the drafts expired before they were reviewed; start a new import")
        return drafts

    def _clean_fact_text(self, text, category):
        """A user's own edit: identifiers are removed again, and health/finance/politics/religion text is only allowed in the 'sensitive' category."""
        if not isinstance(text, str):
            raise InvalidInput("fact text must be a string")
        clean = minimise(text, allow_sensitive=(category == "sensitive")).strip()
        if not clean or not _has_content(clean) or len(clean) > C.MAX_FACT_CHARS or any(p in clean for p in C.PLACEHOLDERS):
            raise InvalidInput("fact text is empty, too long (max %d) or contains personal identifiers" % C.MAX_FACT_CHARS)
        if category != "sensitive" and contains_sensitive(clean):
            raise InvalidInput("health, money, politics, religion and similar facts need the 'sensitive' category (tick it when importing)")
        return clean

    # ------------------------------------------------------------------ 5. what each agent sees

    def get_context_pack(self, user_id, agent, task=None, *, request_id=None, task_label=None):
        """The slice of memory `agent` may use for this task, or None (paused, nothing accepted, or nothing relevant).

        `task` (the user's question) is used in memory only, to rank snippets for the answer_writer; it is NEVER stored. The access
        log gets fact ids, the agent, the profile version and the optional short `task_label` / `request_id`.
        """
        user_id = _uid(user_id)
        if agent not in C.AGENTS:
            raise InvalidInput("unknown agent")
        if task is not None and not isinstance(task, str):
            raise InvalidInput("task must be text")
        if task_label is not None and not (isinstance(task_label, str) and _LABEL_RE.fullmatch(task_label)):
            raise InvalidInput("task_label must be a short slug (a-z, 0-9, _ . : -), not free text")
        if request_id is not None and not (isinstance(request_id, str) and _REQUEST_ID_RE.fullmatch(request_id)):
            raise InvalidInput("request_id must be a short id")

        query = None
        if agent == "answer_writer" and task and task.strip() and self.embedder is not None:
            with self.store.tx(user_id) as cur:                       # gate first: a paused user's question is not even embedded
                gate = self._pack_gate(cur, user_id)
            if gate is None:
                return None
            if gate["has_snippets"]:
                try:
                    query = self._embed([task.strip()[:_MAX_TASK_CHARS]])[0]
                except EmbeddingError:
                    query = None                                      # personalisation degrades; it must never block an answer
        now = self._now()
        with self.store.tx(user_id) as cur:
            gate = self._pack_gate(cur, user_id)
            if gate is None:
                return None
            facts = self._eligible_facts(cur, user_id)
            snippets = []
            if query is not None:
                cur.execute(
                    "SELECT " + _ELIGIBLE_COLUMNS + ", 1 - (f.embedding <=> %s::vector) AS similarity "
                    + _ELIGIBLE_FROM + " AND f.kind = 'snippet' AND f.category <> 'sensitive' AND f.embedding IS NOT NULL "
                    "ORDER BY f.embedding <=> %s::vector LIMIT %s", (query, user_id, query, C.PACK_MAX_SNIPPETS * 3))
                snippets = cur.fetchall()
            pack = P.slice_pack(agent, facts, profile_version=gate["version"], summary=gate["summary"], snippets=snippets,
                                min_similarity=self.min_snippet_similarity)
            if pack is None:
                return None
            cur.execute("INSERT INTO memory_module.memory_access_log (user_id, agent, task, fact_ids, profile_version, request_id) "
                        "VALUES (%s, %s, %s, %s::bigint[], %s, %s)",
                        (user_id, agent, task_label, pack["fact_ids"], gate["version"], request_id))
            if pack["fact_ids"]:
                cur.execute("UPDATE memory_module.memory_facts SET last_used_at = %s WHERE id IN (SELECT id FROM memory_module.memory_facts "
                            "WHERE user_id = %s AND id = ANY (%s) ORDER BY id FOR UPDATE SKIP LOCKED)",       # an answer never waits for a writer; ordered, so no deadlock
                            (now, user_id, pack["fact_ids"]))
        return _plain(pack)

    def _pack_gate(self, cur, user_id):
        """None when personalisation is off or there is no profile; otherwise what the pack builder needs."""
        cur.execute("SELECT version, summary, personalization_enabled FROM memory_module.memory_profile WHERE user_id = %s", (user_id,))
        row = cur.fetchone()
        if row is None or not row["personalization_enabled"]:
            return None
        cur.execute("SELECT EXISTS (" + "SELECT 1 " + _ELIGIBLE_FROM + " AND f.kind = 'snippet' AND f.category <> 'sensitive') AS has_snippets", (user_id,))
        row["has_snippets"] = cur.fetchone()["has_snippets"]
        return row

    # ------------------------------------------------------------------ 6. pause / resume / edit / delete

    def pause(self, user_id, fact_id=None):
        """Without `fact_id`: stop ALL personalisation (no pack is served). With it: ignore that one fact (kept, not used)."""
        return self._set_paused(user_id, fact_id, True)

    def resume(self, user_id, fact_id=None):
        return self._set_paused(user_id, fact_id, False)

    def _set_paused(self, user_id, fact_id, paused):
        user_id = _uid(user_id)
        now = self._now()
        if fact_id is None:
            with self.store.tx(user_id) as cur:
                self._lock_user(cur, user_id)
                cur.execute(
                    "INSERT INTO memory_module.memory_profile (user_id, version, personalization_enabled, updated_at) VALUES (%s, 1, %s, %s) "
                    "ON CONFLICT (user_id) DO UPDATE SET "
                    "version = CASE WHEN memory_module.memory_profile.personalization_enabled IS DISTINCT FROM EXCLUDED.personalization_enabled "
                    "               THEN memory_module.memory_profile.version + 1 ELSE memory_module.memory_profile.version END, "
                    "updated_at = CASE WHEN memory_module.memory_profile.personalization_enabled IS DISTINCT FROM EXCLUDED.personalization_enabled "
                    "                  THEN EXCLUDED.updated_at ELSE memory_module.memory_profile.updated_at END, "
                    "personalization_enabled = EXCLUDED.personalization_enabled RETURNING version, personalization_enabled",
                    (user_id, not paused, now))
                row = cur.fetchone()
            return {"personalization_enabled": row["personalization_enabled"], "profile_version": row["version"]}
        fid = _fact_id(fact_id)
        with self.store.tx(user_id) as cur:
            self._lock_user(cur, user_id)
            cur.execute("SELECT status FROM memory_module.memory_facts WHERE id = %s AND user_id = %s FOR UPDATE", (fid, user_id))
            row = cur.fetchone()
            if row is None:
                raise NotFound("fact not found")
            want, have = ("paused" if paused else "accepted"), row["status"]
            if have == "draft":
                raise InvalidState("a draft fact has to be accepted or rejected first")
            version = None
            if have != want:
                cur.execute("UPDATE memory_module.memory_facts SET status = %s, updated_at = %s WHERE id = %s AND user_id = %s",
                            (want, now, fid, user_id))
                version = self._rebuild_profile(cur, user_id, now)
        return {"fact_id": fid, "status": want, "profile_version": version}

    def edit_fact(self, user_id, fact_id, text):
        """Change the text of an accepted or paused fact. Identifiers are removed again and the embedding is recomputed."""
        user_id, fid = _uid(user_id), _fact_id(fact_id)
        with self.store.tx(user_id) as cur:
            cur.execute("SELECT kind, category, status FROM memory_module.memory_facts WHERE id = %s AND user_id = %s", (fid, user_id))
            fact = cur.fetchone()
        if fact is None:
            raise NotFound("fact not found")
        if fact["status"] not in ("accepted", "paused"):
            raise InvalidState("only accepted or paused facts can be edited (drafts are edited while committing)")
        clean = self._clean_fact_text(text, fact["category"])
        vector = self._embed([clean])[0] if fact["kind"] == "snippet" else None
        links = self._link(clean) if fact["kind"] == "term" else None
        now = self._now()
        with self.store.tx(user_id) as cur:
            self._lock_user(cur, user_id)
            cur.execute(
                "UPDATE memory_module.memory_facts SET text = %s, user_edited = TRUE, embedding = %s::vector, updated_at = %s, "
                "graph_entity_ids = COALESCE(%s, graph_entity_ids) WHERE id = %s AND user_id = %s AND status IN ('accepted', 'paused') "
                "RETURNING status", (clean, vector, now, links, fid, user_id))
            row = cur.fetchone()
            if row is None:
                raise InvalidState("the fact changed meanwhile")
            version = self._rebuild_profile(cur, user_id, now) if row["status"] == "accepted" else None
        return {"fact_id": fid, "status": row["status"], "profile_version": version}

    def delete_fact(self, user_id, fact_id):
        """Hard-delete one fact (its text and embedding are gone)."""
        user_id, fid = _uid(user_id), _fact_id(fact_id)
        now = self._now()
        with self.store.tx(user_id) as cur:
            self._lock_user(cur, user_id)
            cur.execute("DELETE FROM memory_module.memory_facts WHERE id = %s AND user_id = %s RETURNING status", (fid, user_id))
            row = cur.fetchone()
            if row is None:
                raise NotFound("fact not found")
            version = self._rebuild_profile(cur, user_id, now) if row["status"] == "accepted" else None
        return {"fact_id": fid, "deleted": True, "profile_version": version}

    def delete_import(self, user_id, import_id):
        """Delete everything that came from one import: facts, embeddings, raw text. The import row stays as proof, status 'deleted'. Idempotent."""
        user_id, iid = _uid(user_id), _import_id(import_id)
        now = self._now()
        with self.store.tx(user_id) as cur:
            self._lock_user(cur, user_id)
            imp = self._get_import(cur, user_id, iid, lock=True)
            cur.execute("DELETE FROM memory_module.memory_facts WHERE user_id = %s AND import_id = %s RETURNING status", (user_id, iid))
            gone = cur.fetchall()                                    # also when the import is already 'deleted': a repeat call clears any straggler
            cur.execute("DELETE FROM memory_module.memory_import_raw WHERE import_id = %s AND user_id = %s", (iid, user_id))
            if imp["status"] != "deleted":
                cur.execute("UPDATE memory_module.memory_imports SET status = 'deleted', deleted_at = %s, source_label = NULL "
                            "WHERE id = %s AND user_id = %s", (now, iid, user_id))
            version = self._rebuild_profile(cur, user_id, now) if any(r["status"] == "accepted" for r in gone) else None
        return {"import_id": iid, "status": "deleted", "facts_deleted": len(gone), "profile_version": version}

    def delete_all(self, user_id):
        """Erase everything the service holds about the user's memory: facts, embeddings, raw text. Import rows stay as proof of
        consent and deletion (status 'deleted', label cleared). The profile row is RESET, not removed: the pause switch is a preference,
        and the version keeps counting up so caches keyed on (user, version) cannot serve stale data. The access log (ids only, no text)
        is left to the 90-day purge, as the brief says."""
        user_id = _uid(user_id)
        now = self._now()
        with self.store.tx(user_id) as cur:
            self._lock_user(cur, user_id)
            cur.execute("DELETE FROM memory_module.memory_facts WHERE user_id = %s", (user_id,))
            facts = cur.rowcount
            cur.execute("DELETE FROM memory_module.memory_import_raw WHERE user_id = %s", (user_id,))
            raw = cur.rowcount
            cur.execute("UPDATE memory_module.memory_imports SET status = 'deleted', deleted_at = %s, source_label = NULL "
                        "WHERE user_id = %s AND status <> 'deleted'", (now, user_id))
            imports = cur.rowcount
            cur.execute("UPDATE memory_module.memory_profile SET version = version + 1, summary = NULL, profile = '{}'::jsonb, updated_at = %s "
                        "WHERE user_id = %s RETURNING version", (now, user_id))
            row = cur.fetchone()
        return {"facts_deleted": facts, "raw_deleted": raw, "imports_marked_deleted": imports, "profile_version": row["version"] if row else None}

    # ------------------------------------------------------------------ 7. maintenance (per-user loop; see migration header)

    def expire_drafts_and_raw(self, user_ids=None):
        return self._maintain(user_ids, ("expire",))

    def decay_weights(self, user_ids=None):
        return self._maintain(user_ids, ("decay",))

    def purge_access_log(self, user_ids=None):
        return self._maintain(user_ids, ("purge",))

    def run_maintenance(self, user_ids=None):
        """All three jobs, one transaction per user. A failing user is counted and skipped; it never stops the others."""
        return self._maintain(user_ids, ("expire", "decay", "purge"))

    def _maintain(self, user_ids, steps):
        users = list(self.store.user_ids()) if user_ids is None else [_uid(u) for u in user_ids]
        totals = {"users": 0, "drafts_expired": 0, "raw_expired": 0, "imports_discarded": 0, "weights_decayed": 0,
                  "log_rows_purged": 0, "errors": []}
        for uid in users:
            clean = True
            for step in steps:                                     # each step in its own transaction: expiry (privacy) never depends on decay or purge
                try:
                    result = self._maintain_step(uid, step)
                except Exception as exc:                           # isolate: one failure must not stop the other steps or users; record ids and class only
                    clean = False
                    totals["errors"].append({"user_id": uid, "step": step, "error": type(exc).__name__})
                    log.warning("memory maintenance step %s failed for user %s: %s", step, uid, type(exc).__name__)
                    continue
                for k, v in result.items():
                    totals[k] += v
            if clean:
                totals["users"] += 1
        return totals

    def _maintain_step(self, user_id, step):
        now = self._now()
        out = {}
        with self.store.tx(user_id) as cur:
            self._lock_user(cur, user_id)
            if step == "expire":
                cur.execute("DELETE FROM memory_module.memory_facts WHERE user_id = %s AND status = 'draft' AND expires_at <= %s", (user_id, now))
                out["drafts_expired"] = cur.rowcount
                cur.execute("DELETE FROM memory_module.memory_import_raw WHERE user_id = %s AND expires_at <= %s", (user_id, now))
                out["raw_expired"] = cur.rowcount
                cur.execute(
                    "UPDATE memory_module.memory_imports i SET status = 'discarded' WHERE i.user_id = %s AND i.status = 'draft' "
                    "AND NOT EXISTS (SELECT 1 FROM memory_module.memory_import_raw r WHERE r.import_id = i.id AND r.user_id = i.user_id) "
                    "AND NOT EXISTS (SELECT 1 FROM memory_module.memory_facts f WHERE f.import_id = i.id AND f.user_id = i.user_id)", (user_id,))
                out["imports_discarded"] = cur.rowcount
            elif step == "decay":
                cur.execute(
                    "UPDATE memory_module.memory_facts SET "
                    "weight = GREATEST(%(floor)s::real, (weight * power(0.5, EXTRACT(EPOCH FROM (%(now)s - GREATEST(updated_at, COALESCE(last_used_at, updated_at)))) "
                    "                                       / 86400.0 / %(half)s))::real), updated_at = %(now)s "
                    "WHERE user_id = %(uid)s AND status = 'accepted' AND weight > %(floor)s::real "     # ::real: a stored 0.05 is not > 0.05
                    "AND %(now)s - GREATEST(updated_at, COALESCE(last_used_at, updated_at)) >= %(min_gap)s",
                    {"floor": self.weight_floor, "now": now, "half": float(self.decay_half_life_days), "uid": user_id,
                     "min_gap": timedelta(days=C.DECAY_MIN_INTERVAL_DAYS)})
                out["weights_decayed"] = cur.rowcount
                if cur.rowcount:
                    self._rebuild_profile(cur, user_id, now)       # the stored profile carries weights
            elif step == "purge":
                cur.execute("DELETE FROM memory_module.memory_access_log WHERE user_id = %s AND created_at < %s",
                            (user_id, now - timedelta(days=self.access_log_days)))
                out["log_rows_purged"] = cur.rowcount
            else:
                raise InvalidInput("unknown maintenance step")
        return out
