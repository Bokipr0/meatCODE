# Last updated: 2026-12-20 11:16 UTC · Claude (Sonnet 5.5, advisory 2) · the benchmark report now carries each source's passage text (sources[].passages) and pdf_access/pdf_license next to the hashes, so the judge can check a claim against what the model saw · Prev: 2026-12-20 00:20 UTC · Claude (Sonnet 5.5, advisory 2 fork) · the cell classic-partial now answers: it retrieves from the frozen paper list (benchmark.corpus_manifest) and the report names the list's hash; no list = 503, never another pool · Prev: 2026-12-19 22:17 UTC · Claude (Sonnet 5.5, advisory) · NEW: token-gated benchmark access path for the two Oracle answer routes (benchmark decisions D28 to D30)
"""Benchmark access path for the Oracle answer routes.

LIVE ONLY when the environment variable BENCHMARK_TOKEN is set (24 characters or more) on the service AND APP_ENV is not
prod. Unset, short or on prod, every function here answers "no" and the routes behave exactly as before.

A request that carries the header X-Benchmark-Token (constant-time compare) may
  * POST /api/ask and POST /api/graph-oracle/ask without a personal sign-in, with a `benchmark` envelope;
  * GET /api/version, /api/health and /api/graph-oracle/status (read-only preflight).
Such a request has no person, so no memory and no per-person log; it takes ONLY `question` and `benchmark` (no history,
no files, no guided turn); the persona and agent-brief text (`system_extra`) goes into the answer prompt only, never into
retrieval; the consensus call is off unless the envelope asks for it; and the reply carries a `benchmark` report of what
the server really used. The token never appears in a reply or a log line.
"""
import hashlib
import hmac
import json
import os
import re
import threading
import time

import retrieval_gate

POST_ROUTES = {"/api/ask": "classic", "/api/graph-oracle/ask": "graph"}
GET_ROUTES = ("/api/version", "/api/health", "/api/graph-oracle/status")
CELLS = {"classic-full": "classic", "classic-partial": "classic", "graph": "graph"}
MAX_EXTRA = 20000
MIN_TOKEN = 24
DEFAULT_DAILY_CAP = 400
_RUN_ID = re.compile(r"[A-Za-z0-9._:-]{1,64}\Z")
_ENVELOPE_KEYS = {"cell", "run_id", "system_extra", "consensus"}
_LOCK = threading.Lock()
_COUNT = {"day": None, "n": 0}


PARTIAL_CELL = "classic-partial"
# The frozen paper list of the partial-corpus cell (migration 0054; built by pipeline/benchmark_corpus.py). The data lives only in the database.
MANIFEST_SUMMARY_SQL = "SELECT included, excluded, manifest_sha256 FROM benchmark.corpus_manifest_summary WHERE corpus_id = %s"
MANIFEST_IDS_SQL = ("SELECT source_id FROM benchmark.corpus_manifest "
                    "WHERE corpus_id = %s AND NOT excluded AND source_id IS NOT NULL ORDER BY source_id")
# Same query as the classic route's _RETRIEVAL_SQL; only the pool differs: the listed ids, not the relevance gate.
STRICT_SQL_IN = """
    SELECT * FROM (
        SELECT id, name AS title, year, COALESCE(journal, venue) AS journal, venue,
               doi, url, abstract, main_claim,
               ts_rank_cd(search_vec, websearch_to_tsquery('english', %s)) AS rank
        FROM sources
        WHERE search_vec IS NOT NULL AND id = ANY(%s)
    ) ranked
    WHERE rank > 0
    ORDER BY rank DESC
    LIMIT %s
"""


class ManifestError(Exception):
    """The paper list of the partial-corpus cell is missing or inconsistent. The message is safe to send to the runner."""


def load_manifest(pg_rows, corpus_id=PARTIAL_CELL):
    """-> dict(corpus_id, ids, included, excluded, manifest_sha256) from benchmark.corpus_manifest. Raises ManifestError."""
    try:
        summary = pg_rows(MANIFEST_SUMMARY_SQL, (corpus_id,))
        rows = pg_rows(MANIFEST_IDS_SQL, (corpus_id,))
    except Exception as e:                                   # no table, no connection...: the cell is simply not ready
        raise ManifestError("The paper list of the partial-corpus cell cannot be read (%s)." % type(e).__name__)
    if not summary or not summary[0].get("included") or not summary[0].get("manifest_sha256"):
        raise ManifestError("The paper list of the partial-corpus cell is not loaded.")
    ids = sorted(int(r["source_id"]) for r in rows)
    if len(ids) != int(summary[0]["included"]):
        raise ManifestError("The paper list of the partial-corpus cell is inconsistent (%d ids, %d counted)." % (len(ids), int(summary[0]["included"])))
    return dict(corpus_id=corpus_id, ids=ids, included=len(ids), excluded=int(summary[0].get("excluded") or 0),
                manifest_sha256=str(summary[0]["manifest_sha256"]))


def retrieve_in_pool(question, ids, pg_rows, with_full_text, limit):
    """Retrieval of the classic route (strict AND query, then the gated OR fallback; same top-K, same stored-PDF passages) over
    the papers in `ids` only. -> (rows, used_fallback). Errors propagate: the route then answers ungrounded and says so."""
    asked = question
    text = retrieval_gate.search_text(question)
    ids = [int(i) for i in ids]
    rows = pg_rows(STRICT_SQL_IN, (text, ids, limit))
    if rows:
        return with_full_text(rows, asked), False
    or_query = " OR ".join(text.split())
    if not or_query:
        return [], False
    rows = retrieval_gate.select_in(pg_rows, text, or_query, ids, limit,
                                    ungated=lambda: pg_rows(STRICT_SQL_IN, (or_query, ids, limit)))
    return with_full_text(rows, asked), True


def corpus_report(cell, manifest=None):
    """The `corpus` block of the benchmark report: which paper pool the retrieval used (hashes and counts only, no paper)."""
    if manifest:
        return dict(corpus=dict(corpus_id=manifest["corpus_id"], papers=manifest["included"], excluded_papers=manifest["excluded"],
                                manifest_sha256=manifest["manifest_sha256"],
                                rule="listed papers only; term-coverage gate over the list; no relevance_llm cut"))
    return dict(corpus=dict(corpus_id=cell, rule="citable pool: search_vec set and relevance_llm unset or at least 60"))


def sha256_text(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _token():
    return os.environ.get("BENCHMARK_TOKEN", "")


def enabled(app_env):
    """The path exists only with a long enough token and never on production."""
    return len(_token()) >= MIN_TOKEN and str(app_env or "prod").strip().lower() not in ("prod", "production")


def request_ok(headers, method, path, app_env):
    """True for a request that carries the right token AND asks for one of the few routes the path opens."""
    if not enabled(app_env):
        return False
    supplied = headers.get("X-Benchmark-Token", "") if headers is not None else ""
    if not supplied:
        return False
    if not ((method == "POST" and path in POST_ROUTES) or (method == "GET" and path in GET_ROUTES)):
        return False
    return hmac.compare_digest(supplied.encode("utf-8"), _token().encode("utf-8"))


def envelope(body, route):
    """Validate a benchmark request body -> the envelope dict. Raises ValueError (the routes answer 400)."""
    if not isinstance(body, dict):
        raise ValueError("A JSON object is required.")
    stray = sorted(set(body) - {"question", "benchmark"})
    if stray:
        raise ValueError("Benchmark requests take only 'question' and 'benchmark' (not: %s)." % ", ".join(str(k)[:20] for k in stray[:4]))
    bm = body.get("benchmark")
    if not isinstance(bm, dict):
        raise ValueError("A 'benchmark' object is required.")
    stray = sorted(set(bm) - _ENVELOPE_KEYS)
    if stray:
        raise ValueError("Unknown benchmark field: %s." % ", ".join(str(k)[:20] for k in stray[:4]))
    cell = bm.get("cell")
    if not isinstance(cell, str) or CELLS.get(cell) != route:
        raise ValueError("The cell does not belong to this route.")
    run_id = bm.get("run_id")
    if not isinstance(run_id, str) or not _RUN_ID.match(run_id):
        raise ValueError("run_id: 1 to 64 letters, digits or . _ : -")
    extra = bm.get("system_extra", "")
    if not isinstance(extra, str) or len(extra) > MAX_EXTRA:
        raise ValueError("system_extra must be text of up to %d characters." % MAX_EXTRA)
    consensus = bm.get("consensus", False)
    if not isinstance(consensus, bool):
        raise ValueError("consensus must be true or false.")
    extra = extra.strip()
    return dict(cell=cell, run_id=run_id, system_extra=extra, consensus=bool(consensus and route == "classic"),
                extra_chars=len(extra), extra_sha256=sha256_text(extra))


def allow():
    """Daily cap on benchmark answers (UTC day), BENCHMARK_DAILY_CAP, default 400. True while under the cap."""
    try:
        cap = int(os.environ.get("BENCHMARK_DAILY_CAP") or DEFAULT_DAILY_CAP)
    except ValueError:
        cap = DEFAULT_DAILY_CAP
    today = time.strftime("%Y-%m-%d", time.gmtime())
    with _LOCK:
        if _COUNT["day"] != today:
            _COUNT.update(day=today, n=0)
        if _COUNT["n"] >= max(cap, 0):
            return False
        _COUNT["n"] += 1
        return True


class Report:
    """What the server really did for one benchmark answer. Plain data; no secret, no question text."""

    def __init__(self, env, commit="", model="", extra_kwargs=None, max_tokens=None):
        self.env, self.t0, self.calls, self.marks = env, time.time(), [], {}
        self.settings = dict(model=model, max_tokens=max_tokens,
                             effort=((extra_kwargs or {}).get("output_config") or {}).get("effort"))
        self.commit = commit or ""

    def _now(self):
        return round(time.time() - self.t0, 3)

    def chunk(self):
        t = self._now()
        self.marks.setdefault("first_chunk_s", t)
        self.marks["last_chunk_s"] = t

    def call(self, kind, message=None, model=None, max_tokens=None):
        """Record one model call from its final message (any attribute may be missing: the report never breaks an answer)."""
        usage = getattr(message, "usage", None)
        self.calls.append(dict(kind=kind, requested_model=model or self.settings["model"],
                               model=getattr(message, "model", None), max_tokens=max_tokens or self.settings["max_tokens"],
                               input_tokens=getattr(usage, "input_tokens", None), output_tokens=getattr(usage, "output_tokens", None),
                               stop_reason=getattr(message, "stop_reason", None)))

    def call_from_stream(self, kind, stream):
        try:
            self.call(kind, stream.get_final_message())
        except Exception:                                # a missing report must never cost the person an answer
            self.call(kind, None)

    def as_dict(self, sources=(), used_fallback=None, grounded=None, extra=None):
        out = dict(schema=1, run_id=self.env["run_id"], cell=self.env["cell"], commit=self.commit, settings=self.settings,
                   calls=self.calls, timings=dict(self.marks, total_s=self._now()),
                   sources=[dict(id=r.get("id"), passage_sha256=[sha256_text(p) for p in (r.get("fulltext_passages") or [])],
                                 passages=list(r.get("fulltext_passages") or []),     # the exact excerpts the model was given, same order as the hashes
                                 pdf_access=r.get("pdf_access"), pdf_license=r.get("pdf_license"))
                            for r in (sources or [])],
                   used_fallback=used_fallback, grounded=grounded, consensus=self.env["consensus"],
                   echo=dict(history_turns=0, memory=False, files=0, guided=False,
                             system_extra_chars=self.env["extra_chars"], system_extra_sha256=self.env["extra_sha256"]))
        if extra:
            out.update(extra)
        return json.loads(json.dumps(out, default=str))
