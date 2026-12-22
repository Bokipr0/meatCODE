# Last updated: 2026-12-22 21:25 UTC · Claude (Sonnet 5.5, advisory) · D104: each Google redirect link is followed ONCE (to Google's own host only, nothing fetched from the publisher) and the real page address is kept beside the redirect · earlier 2026-12-19 23:15 UTC · Claude (Sonnet 5.5, advisory) · NEW: Google adapter (Gemini 4 Carbon and Hydrogen with Grounding with Google Search, through the Interactions API) for the model arm; plain HTTPS from the standard library
"""Google adapter for the model arm (D21: each model on its OWN web search, no Oracle, no corpus).

Written from Google's pages read on 19 Dec 2026 (ai.google.dev: google-search, interactions, thinking, models, pricing),
NOT yet run against the real API. It uses the Interactions API (`POST /v1beta/interactions`, header `Api-Revision: 2026-05-20`,
key in `x-goog-api-key`), which Google calls the recommended interface since June 2026. Settings follow D23 where Google lets us:
the `google_search` tool, `thinking_level` set explicitly, `max_output_tokens` the same as the other vendors, `store: false`.
Google has NO cap on the number of searches and NO location setting, so the "same cap of 5" and "same country" of D23 cannot
hold here; that is recorded in the settings of every record. The persona goes in `system_instruction`.

What is read from the interaction: `steps` of type `google_search_call` (`arguments.queries`), `google_search_result` (only a
search-suggestions HTML widget: counted, not stored in the record), `model_output` (text with `url_citation` annotations: url, title,
start_index, end_index; a span of the ANSWER, stored as `claim_text`), `thought` (counted), `usage` (`total_input_tokens`,
`total_output_tokens`, `total_thought_tokens`; thinking is billed as output) and `status`.
Google's own warning: the queries in the response are NOT the billed count (uncited queries are billed but may be missing), so
`search_count_billed` stays None, the cost counts the logged queries at 14 USD per 1,000, and the real number is in the Cloud Billing
console. 5,000 queries a month are free across Gemini 3 and newer, so the true search cost of a small run can be zero.

VERIFY in the 5-answer pilot (not stated on the pages read):
  * the exact `status` values and what a safety block looks like (parsed: completed = ok, incomplete = truncated, failed or
    cancelled = failed, a completed interaction with no answer text = failed);
  * whether source URLs are direct or Google redirect links (a redirect hides the real domain: it is noted on the record);
  * `thinking_level` low and high on both models; the field `total_cached_tokens`, if any; how long a high-level answer takes
    (the call is synchronous; the default output cap of a foreground call is 65,536 tokens, 32,768 for Carbon without streaming);
  * which queries are billed but not listed.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from . import cite_view
from .answer_record import (AnswerRecord, Citation, SearchQuery, Source, cell_id, doi_from_url, domain_of, sha256_text,
                            trace_id_for, trace_seed)
from .vendor_http import VendorError, VendorHTTP, error_text

VENDOR = "google"
ARM = "models"
HOST = "generativelanguage.googleapis.com"
BASE_URL = "https://generativelanguage.googleapis.com"
API_REVISION = "2026-05-20"
ENV_KEYS = ("BENCHMARK_GEMINI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY")     # names only; the dedicated key wins
# USD per million tokens (input, output including thinking), ai.google.dev/gemini-api/docs/pricing, standard paid tier.
PRICES_USD_PER_MTOK = {"gemini-4-carbon": (4.0, 20.0), "gemini-4-hydrogen": (1.5, 7.5)}
SEARCH_USD_PER_QUERY = 0.014    # 14 USD per 1,000 queries after 5,000 free a month (shared by all Gemini 3 and newer models)
LEVELS = {"gemini-4-carbon": ("low", "medium", "high"), "gemini-4-hydrogen": ("low", "medium", "high", "xhigh")}
RETRYABLE_STATUS = (408, 409, 429, 500, 502, 503, 504)
REDIRECT_MARKERS = ("vertexaisearch.cloud.google.com", "grounding-api-redirect")
REDIRECT_HOST = "vertexaisearch.cloud.google.com"                  # D104: the ONLY host the redirect resolver ever contacts (Google's own); a publisher is never fetched
REDIRECT_TIMEOUT_S = 8.0
REDIRECT_WORKERS = 8


def is_redirect_url(url: str, host: str = REDIRECT_HOST) -> bool:
    """True for a Google grounding redirect link (its host is Google's redirect host; `host` is only changed by a test that serves a redirect on a loopback address)."""
    try:
        return (urlsplit(url or "").hostname or "").lower() == host
    except ValueError:
        return False


class _NoFollow(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):            # never follow: the reply is read for its Location header only
        return None


def resolve_redirect_once(url: str, timeout: float = REDIRECT_TIMEOUT_S, host: str = REDIRECT_HOST) -> Optional[str]:
    """D104 (Lior, 22 Dec): where does one Google grounding redirect point? ONE request to Google's redirect host, redirects NOT followed; the `Location` header is
    the real page address. Nothing is fetched from the publisher, no cookies, no key sent. -> the address, or None (not a redirect link, no Location, not an
    http(s) address, still a Google redirect, any network error)."""
    if not is_redirect_url(url, host):
        return None
    opener = urllib.request.build_opener(_NoFollow)
    req = urllib.request.Request(url, headers={"User-Agent": "benchmark-source-resolver/1", "Accept": "*/*"}, method="GET")
    try:
        with opener.open(req, timeout=timeout) as resp:                          # a 2xx reply has no Location: nothing to read
            loc = resp.headers.get("Location")
    except urllib.error.HTTPError as exc:
        loc = exc.headers.get("Location") if exc.code in (301, 302, 303, 307, 308) and exc.headers else None
        exc.close()
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return clean_location(loc, host)


def clean_location(loc: Optional[str], host: str = REDIRECT_HOST) -> Optional[str]:
    """The Location header as a page address: absolute http(s) only, and not another Google redirect (one hop is all that is followed)."""
    loc = (loc or "").strip()
    if not loc or urlsplit(loc).scheme not in ("http", "https") or is_redirect_url(loc, host):
        return None
    return loc


def resolve_sources(sources: list[Source], resolver: Callable[[str], Optional[str]], workers: int = REDIRECT_WORKERS) -> tuple[int, int]:
    """Set `resolved_url` on every source whose url is a Google redirect link. -> (resolved, redirect links tried). A resolver that raises or returns something
    that is not a page address leaves the source unresolved (the sheet then says so); the answer is never failed by this."""
    todo = [s for s in sources if is_redirect_url(s.url)]
    if not todo:
        return 0, 0

    def one(src: Source) -> Optional[str]:
        try:
            return clean_location(resolver(src.url))
        except Exception:                                                       # a resolver must never break an answer
            return None

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(todo)))) as pool:
        for src, real in zip(todo, pool.map(one, todo)):
            src.resolved_url = real
    return sum(1 for s in todo if s.resolved_url), len(todo)


@dataclass(frozen=True)
class GoogleCell:
    model: str
    level: str
    max_output_tokens: int = 16000  # thinking tokens count against it; the same cap as the other vendors
    store: bool = False
    timeout_s: float = 900.0
    max_attempts: int = 3

    @property
    def cell(self) -> str:
        return cell_id(ARM, VENDOR, self.model, self.level)

    def validate(self) -> None:
        if self.model not in PRICES_USD_PER_MTOK:
            raise ValueError(f"unknown model {self.model!r}; known: {sorted(PRICES_USD_PER_MTOK)}")
        if self.level not in LEVELS[self.model]:
            raise ValueError(f"thinking level {self.level!r} is not offered on {self.model}; offered: {LEVELS[self.model]}")


def api_key_from_env(environ: Optional[dict[str, str]] = None) -> str:
    env = os.environ if environ is None else environ
    for name in ENV_KEYS:
        if env.get(name):
            return env[name]
    raise VendorError("No Gemini key in the environment (looked for %s). Use a dedicated benchmark key." % " or ".join(ENV_KEYS))


def make_client(api_key: str, base_url: str = BASE_URL) -> VendorHTTP:
    return VendorHTTP(base_url, HOST, {"x-goog-api-key": api_key, "Api-Revision": API_REVISION})


def build_request(cell: GoogleCell, question_text: str, system_text: Optional[str] = None) -> dict[str, Any]:
    """The exact request body sent to POST /v1beta/interactions. Pure, so a test can pin every setting."""
    cell.validate()
    req: dict[str, Any] = {
        "model": cell.model,
        "input": question_text,
        "tools": [{"type": "google_search"}],
        "generation_config": {"thinking_level": cell.level, "max_output_tokens": cell.max_output_tokens},
        "store": cell.store,
    }
    if system_text:
        req["system_instruction"] = system_text
    return req


def settings_for(cell: GoogleCell) -> dict[str, Any]:
    return {
        "tool": "google_search (Interactions API)",
        "api_revision": API_REVISION,
        "thinking_level": cell.level,
        "max_output_tokens": cell.max_output_tokens,
        "search_cap": "none possible (D23's cap of 5 does not apply to Google)",
        "user_location": "none possible (D23's country does not apply to Google)",
        "temperature_top_p": "not set",
        "store": cell.store,
        "fallback_model": "none",
        "streaming": False,
    }


def _char_span(text: str, start: int, end: int) -> tuple[int, int]:
    """Google counts the indices of a url_citation in UTF-8 BYTES of the text block, not in characters (found in the 20 Dec smoke test: read as
    characters, 71 of the 92 spans of one answer began or ended inside a word; read as bytes, none did). -> the same span in characters, which is
    what Citation.start_index and end_index mean for every vendor; (-1, -1) when the span does not fit the text. The raw response keeps the original."""
    raw = text.encode("utf-8")
    if not 0 <= start <= end <= len(raw):
        return -1, -1
    return len(raw[:start].decode("utf-8", "ignore")), len(raw[:end].decode("utf-8", "ignore"))


def parse_interaction(resp: dict[str, Any]) -> dict[str, Any]:
    """Turn the raw interaction of one answer into queries, sources, citations, answer text and usage."""
    steps = [s for s in (resp.get("steps") or []) if isinstance(s, dict)]
    queries: list[SearchQuery] = []
    sources: list[Source] = []
    citations: list[Citation] = []
    texts: list[tuple[int, str]] = []
    text_keys: list[int] = []
    block_types: Counter = Counter()
    errors: list[str] = []
    seen: set[str] = set()
    last_search_pos = -1

    for pos, step in enumerate(steps):
        t = str(step.get("type") or "?")
        block_types[t] += 1
        if t == "google_search_call":
            last_search_pos = pos
            for q in (step.get("arguments") or {}).get("queries") or []:
                queries.append(SearchQuery(index=len(queries), query=str(q), tool_use_id=str(step.get("id", "")), caller="direct"))
        elif t == "google_search_result":
            last_search_pos = pos
        elif t == "model_output":
            for j, block in enumerate(step.get("content") or []):
                if not isinstance(block, dict) or block.get("type") != "text":
                    continue
                text = str(block.get("text", ""))
                texts.append((pos, text))
                text_keys.append(pos * 100 + j)
                for a in block.get("annotations") or []:
                    if isinstance(a, dict) and a.get("type") == "url_citation":
                        s, e = _char_span(text, int(a.get("start_index", -1)), int(a.get("end_index", -1)))
                        claim = text[s:e][:600] if s >= 0 else ""
                        citations.append(Citation(url=str(a.get("url", "")), title=str(a.get("title", "")), block_index=pos * 100 + j,
                                                  claim_text=claim, start_index=s, end_index=e))
    for c in citations:                                    # Google lists only the cited pages, so the sources are the cited URLs
        if c.url and c.url not in seen:
            seen.add(c.url)
            sources.append(Source(url=c.url, title=c.title, domain=domain_of(c.url), doi=doi_from_url(c.url), cited=True))
    answer = "".join(tx for p, tx in texts if p > last_search_pos)
    pre = "".join(tx for p, tx in texts if p < last_search_pos)
    cite_view.assign_offsets([(p, k, tx) for (p, tx), k in zip(texts, text_keys)], last_search_pos, citations)    # D50
    u = resp.get("usage") or {}
    usage = {"input_tokens": int(u.get("total_input_tokens") or 0), "output_tokens": int(u.get("total_output_tokens") or 0),
             "thought_tokens": int(u.get("total_thought_tokens") or 0), "total_tokens": int(u.get("total_tokens") or 0)}
    for extra in ("total_cached_tokens", "total_tool_use_tokens"):
        if extra in u:
            usage[extra.replace("total_", "")] = int(u[extra] or 0)
    redirected = any(any(m in s.url for m in REDIRECT_MARKERS) for s in sources)
    return {"queries": queries, "sources": sources, "citations": citations, "answer": answer, "pre": pre,
            "block_types": dict(block_types), "usage": usage, "errors": errors, "redirected": redirected}


def cost_usd(model: str, usage: dict[str, int], logged_queries: int) -> dict[str, float]:
    p_in, p_out = PRICES_USD_PER_MTOK[model]
    c_in = usage.get("input_tokens", 0) / 1e6 * p_in                   # cached input is priced as full input: an upper bound
    c_out = (usage.get("output_tokens", 0) + usage.get("thought_tokens", 0)) / 1e6 * p_out
    c_search = logged_queries * SEARCH_USD_PER_QUERY                   # before the free allowance; the billed count may be higher
    return {"input": round(c_in, 6), "output": round(c_out, 6), "web_search": round(c_search, 6),
            "total": round(c_in + c_out + c_search, 6)}


def status_of(resp: dict[str, Any], parsed: dict[str, Any]) -> tuple[str, str]:
    st = str(resp.get("status") or "")
    if st == "completed":
        return "ok", st
    if st == "incomplete":
        return "truncated", st
    return "failed", st or "no_status"


def build_record(cell: GoogleCell, run_id: str, question_id: str, resp: Optional[dict[str, Any]], *, started_at: str,
                 latency_s: float, attempts: int, trace_id: str, raw_paths: Optional[list[str]] = None,
                 raw_sha256: Optional[list[str]] = None, errors: Optional[list[str]] = None, repetition: int = 1,
                 resolver: Optional[Callable[[str], Optional[str]]] = None) -> AnswerRecord:
    rec = AnswerRecord(run_id=run_id, cell_id=cell.cell, arm=ARM, vendor=VENDOR, model_requested=cell.model, level=cell.level,
                       question_id=question_id, trace_id=trace_id, started_at=started_at, repetition=repetition,
                       attempts=attempts, latency_s=round(latency_s, 3), settings=settings_for(cell),
                       raw_paths=raw_paths or [], raw_sha256=raw_sha256 or [], errors=list(errors or []))
    if resp is None:
        rec.status = "failed"
        return rec
    parsed = parse_interaction(resp)
    rec.model_returned = str(resp.get("model") or "")
    rec.segments = 1
    rec.status, rec.stop_reason = status_of(resp, parsed)
    rec.answer_text, rec.pre_search_text = parsed["answer"], parsed["pre"]
    rec.queries, rec.sources, rec.citations = parsed["queries"], parsed["sources"], parsed["citations"]
    rec.search_count_logged = len(parsed["queries"])
    rec.search_count_billed = None
    rec.zero_search = len(parsed["queries"]) == 0
    rec.usage = parsed["usage"]
    rec.cost_usd = cost_usd(cell.model, parsed["usage"], len(parsed["queries"]))
    rec.block_types = parsed["block_types"]
    if resp.get("error"):
        rec.errors.append("interaction error: %s" % str((resp["error"] or {}).get("message", resp["error"]))[:200])
    if rec.zero_search:
        rec.notes.append("No web search was run for this answer.")
    rec.notes.append("Google's logged queries are not the billed count (uncited queries are billed but may be missing): see the Cloud "
                     "Billing console. The cost counts the logged queries before the 5,000 free a month.")
    if parsed["redirected"]:
        rec.notes.append("Google returned redirect links: the real source domains are not visible without following them.")
        if resolver is not None:                                              # D104: follow each redirect once, only to read where it points
            ok, tried = resolve_sources(rec.sources, resolver)
            rec.notes.append("Each Google redirect link was followed once to read the real page address (nothing was fetched from the publisher): %d of %d resolved." % (ok, tried))
    if rec.status == "ok" and not rec.answer_text.strip():
        rec.status = "failed"
        rec.errors.append("The interaction holds no model_output text after the last search.")
    return rec


class GoogleAdapter:
    def __init__(self, client: VendorHTTP, cell: GoogleCell, raw_dir: Path,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 resolver: Any = None):
        """`resolver` (D104): None = follow each Google redirect link once ONLY when the client talks to the real Google API (a test's loopback client never
        touches the network); False = never; a function url -> page address (or None) = use it (tests)."""
        cell.validate()
        self.client, self.cell, self.raw_dir = client, cell, Path(raw_dir)
        self._sleep, self._clock = sleep, clock
        if resolver is None:
            resolver = resolve_redirect_once if getattr(client, "host", "") == HOST and getattr(client, "scheme", "") == "https" else False
        self._resolver = resolver or None

    def trace_id(self, run_id: str, question_id: str, repetition: int = 1) -> str:
        return trace_id_for(trace_seed(run_id, self.cell.cell, question_id, repetition))

    def _save(self, name: str, payload: Any) -> tuple[str, str]:
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=1, default=str)
        path = self.raw_dir / name
        path.write_text(text, encoding="utf-8")
        return str(path), sha256_text(text)

    def _call(self, req: dict[str, Any]) -> tuple[Optional[dict[str, Any]], int, list[str]]:
        errors: list[str] = []
        for attempt in range(1, self.cell.max_attempts + 1):
            try:
                status, headers, text, _events = self.client.post("/v1beta/interactions", req, timeout=self.cell.timeout_s)
            except (ConnectionError, TimeoutError) as exc:
                errors.append("%s (attempt %d)" % (exc or type(exc).__name__, attempt))
            else:
                if status == 200:
                    try:
                        body = json.loads(text)
                        if isinstance(body, dict) and "steps" in body:
                            return body, attempt, errors
                    except ValueError:
                        pass
                    errors.append("The reply was not an interaction with steps (attempt %d)." % attempt)
                    return None, attempt, errors
                if status in RETRYABLE_STATUS:
                    errors.append("HTTP %s (attempt %d)" % (status, attempt))
                else:
                    errors.append("Google refused the key (HTTP %s)." % status if status in (401, 403)
                                  else "Google answered HTTP %s: %s" % (status, error_text(text)))
                    return None, attempt, errors
            if attempt < self.cell.max_attempts:
                self._sleep(2.0 * 2 ** (attempt - 1))
        return None, self.cell.max_attempts, errors

    def answer(self, *, run_id: str, question_id: str, question_text: str, system_text: Optional[str] = None,
               repetition: int = 1) -> AnswerRecord:
        trace_id = self.trace_id(run_id, question_id, repetition)
        started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        t0 = self._clock()
        req = build_request(self.cell, question_text, system_text)
        paths: list[str] = []
        hashes: list[str] = []
        p, h = self._save(f"{trace_id}.request.json", req)                # no key: it is only in the client's header
        paths.append(p)
        hashes.append(h)
        resp, attempts, errors = self._call(req)
        if resp is not None:
            p, h = self._save(f"{trace_id}.interaction.json", resp)
            paths.append(p)
            hashes.append(h)
        return build_record(self.cell, run_id, question_id, resp, started_at=started, latency_s=self._clock() - t0,
                            attempts=attempts, trace_id=trace_id, raw_paths=paths, raw_sha256=hashes,
                            errors=errors if resp is None else [], repetition=repetition, resolver=self._resolver)
