# Last updated: 2026-12-22 21:30 UTC · Claude (Sonnet 5.5, advisory) · D104: a page that several searches return is ONE source carrying every search number (query_indices) · earlier 2026-12-20 19:46 UTC · Claude (Sonnet 5.5, advisory) · D50: citations carry answer_start/answer_end · earlier 2026-12-19 23:15 UTC · Claude (Sonnet 5.5, advisory) · NEW: OpenAI adapter (GPT-6.2 Sol with the Responses API's own web_search tool) for the model arm; plain HTTPS from the standard library
"""OpenAI adapter for the model arm (D21: each model on its OWN web search, no Oracle, no corpus).

Written from OpenAI's pages read on 19 Dec 2026 (developers.openai.com: tools-web-search, models/gpt-6.2-sol, reasoning, pricing),
NOT yet run against the real API. Settings follow D23: cap 5 searches (`max_tool_calls`, which all built-in tools share), the same
`user_location` country as the other vendors, everything else at the vendor default. `tool_choice` is left on auto (search is
optional; an answer with no search is kept and flagged). No temperature or top_p (reasoning model). The persona goes in
`instructions`. `store` is False: the question and answer are not kept in OpenAI's stored responses (it changes no behaviour).

Calls use the Responses API with `stream: true` and read the final `response.completed` event, so a long reasoning answer does not
sit on an idle connection. The raw final response JSON is written to disk BEFORE it is parsed; the AnswerRecord is an index over it.

What is read from the response: `web_search_call` items (action `search` with its query or queries and, because the request asks for
`web_search_call.action.sources`, the full list of consulted URLs; `open_page` and `find_in_page` with their URL), the `message`
item's text with its `url_citation` annotations (a span of the ANSWER, stored as `claim_text`), a `refusal` content part, `usage`
(reasoning tokens are inside `output_tokens`), `status` and `incomplete_details`.

VERIFY in the 5-answer pilot (not stated on the pages read):
  * the allowed `reasoning.effort` values on gpt-6.2-sol for `low` and `high` (the page says it rejects `none`; `low` to `max` are
    listed for the Responses API) and that effort combines with web_search and `max_tool_calls`;
  * whether `max_tool_calls` counts open_page and find_in_page, and what happens when it is hit;
  * whether `store: false` and `include` together work; the exact shape of the `sources` items (parsed tolerantly: `url`, `title`);
  * that the stream really ends with a `response.completed` event, and how long a high-effort answer takes.
OpenAI reports no counter of billed searches: the cost counts the search actions in the response (search_count_billed stays None).
"""
from __future__ import annotations

import json
import os
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from . import cite_view
from .answer_record import (AnswerRecord, Citation, SearchQuery, Source, cell_id, doi_from_url, domain_of, sha256_text,
                            trace_id_for, trace_seed)
from .vendor_http import VendorError, VendorHTTP, error_text

VENDOR = "openai"
ARM = "models"
HOST = "api.openai.com"
BASE_URL = "https://api.openai.com"
ENV_KEYS = ("BENCHMARK_OPENAI_API_KEY", "OPENAI_API_KEY")      # names only; the dedicated benchmark key is used if it is set
# USD per million tokens (input, output, cached input), gpt-6.2-sol model page, standard tier, short context (up to 272K input tokens).
PRICES_USD_PER_MTOK = {"gpt-6.2-sol": (2.0, 10.0, 0.10)}
SEARCH_USD_PER_CALL = 0.01      # 10 USD per 1,000 calls; search content tokens are billed as ordinary input tokens
LEVELS = ("low", "medium", "high", "xhigh", "max")
RETRYABLE_STATUS = (408, 409, 429, 500, 502, 503, 504)
FINAL_EVENTS = ("response.completed", "response.incomplete", "response.failed")


@dataclass(frozen=True)
class OpenAICell:
    model: str
    level: str
    max_tool_calls: int = 5     # D23: the same cap of 5 on every vendor; shared by all built-in tools
    country: str = "US"
    max_output_tokens: int = 16000  # reasoning tokens count against it; the same cap as the Anthropic cells
    store: bool = False
    timeout_s: float = 900.0    # longest silence on the stream
    max_attempts: int = 3

    @property
    def cell(self) -> str:
        return cell_id(ARM, VENDOR, self.model, self.level)

    def validate(self) -> None:
        if self.model not in PRICES_USD_PER_MTOK:
            raise ValueError(f"unknown model {self.model!r}; known: {sorted(PRICES_USD_PER_MTOK)}")
        if self.level not in LEVELS:
            raise ValueError(f"unknown effort level {self.level!r}; known: {LEVELS}")
        if self.max_tool_calls < 1:
            raise ValueError("max_tool_calls must be at least 1")


def api_key_from_env(environ: Optional[dict[str, str]] = None) -> str:
    env = os.environ if environ is None else environ
    for name in ENV_KEYS:
        if env.get(name):
            return env[name]
    raise VendorError("No OpenAI key in the environment (looked for %s). Use a dedicated benchmark key." % " or ".join(ENV_KEYS))


def make_client(api_key: str, base_url: str = BASE_URL) -> VendorHTTP:
    return VendorHTTP(base_url, HOST, {"Authorization": "Bearer " + api_key})


def build_request(cell: OpenAICell, question_text: str, system_text: Optional[str] = None) -> dict[str, Any]:
    """The exact request body sent to POST /v1/responses. Pure, so a test can pin every setting."""
    cell.validate()
    req: dict[str, Any] = {
        "model": cell.model,
        "input": question_text,
        "tools": [{"type": "web_search", "user_location": {"type": "approximate", "country": cell.country}}],
        "max_tool_calls": cell.max_tool_calls,
        "reasoning": {"effort": cell.level},
        "max_output_tokens": cell.max_output_tokens,
        "include": ["web_search_call.action.sources"],
        "store": cell.store,
        "stream": True,
    }
    if system_text:
        req["instructions"] = system_text
    return req


def settings_for(cell: OpenAICell) -> dict[str, Any]:
    return {
        "tool": "web_search (Responses API)",
        "max_tool_calls": cell.max_tool_calls,
        "user_location_country": cell.country,
        "reasoning_effort": cell.level,
        "max_output_tokens": cell.max_output_tokens,
        "tool_choice": "not set (auto)",
        "search_context_size": "not set (vendor default)",
        "domain_filters": "none",
        "temperature_top_p": "not set",
        "store": cell.store,
        "fallback_model": "none",
        "streaming": True,
    }


def _text_blocks(item: dict[str, Any]) -> list[dict[str, Any]]:
    return [c for c in (item.get("content") or []) if isinstance(c, dict)]


def parse_response(resp: dict[str, Any]) -> dict[str, Any]:
    """Turn the raw final response of one answer into queries, sources, citations, answer text and usage.
    Unknown item types are counted, not dropped silently."""
    items = [i for i in (resp.get("output") or []) if isinstance(i, dict)]
    queries: list[SearchQuery] = []
    sources: list[Source] = []
    citations: list[Citation] = []
    texts: list[tuple[int, str]] = []
    text_keys: list[int] = []
    block_types: Counter = Counter()
    errors: list[str] = []
    by_url: dict[str, Source] = {}                    # D104: a page that several searches return stays ONE source, with every search that returned it
    n_search_actions = 0
    last_search_pos = -1
    refusal = ""

    def add_source(url: str, title: str, qidx: Optional[int]) -> None:
        if not url:
            return
        have = by_url.get(url)
        if have is not None:
            if qidx is not None:
                if qidx not in have.query_indices:
                    have.query_indices.append(qidx)
                if have.query_index is None:             # first opened by the model, then returned by a search
                    have.query_index = qidx
            if title and not have.title:
                have.title = title
            return
        src = Source(url=url, title=title, domain=domain_of(url), doi=doi_from_url(url), query_index=qidx, query_indices=[] if qidx is None else [qidx])
        by_url[url] = src
        sources.append(src)

    for pos, item in enumerate(items):
        t = str(item.get("type") or "?")
        block_types[t] += 1
        if t == "web_search_call":
            last_search_pos = pos
            act = item.get("action") or {}
            at = act.get("type")
            block_types["web_search_call:" + str(at)] += 1
            if at == "search":
                n_search_actions += 1
                qs = [str(q) for q in (act.get("queries") or [])] or ([str(act["query"])] if act.get("query") else [])
                first = len(queries)
                for q in qs or [""]:                         # a search whose query is not shown is still a search
                    queries.append(SearchQuery(index=len(queries), query=q, tool_use_id=str(item.get("id", "")),
                                               caller="direct"))
                for s in act.get("sources") or []:
                    if isinstance(s, dict):
                        add_source(str(s.get("url", "")), str(s.get("title", "")), first)
                        queries[first].n_results += 1
            elif at in ("open_page", "find_in_page"):
                add_source(str(act.get("url", "")), "", None)
            if str(item.get("status") or "") == "failed":
                errors.append("a web_search_call failed")
        elif t == "message":
            for j, block in enumerate(_text_blocks(item)):
                bt = block.get("type")
                if bt == "output_text":
                    text = str(block.get("text", ""))
                    texts.append((pos, text))
                    text_keys.append(pos * 100 + j)
                    for a in block.get("annotations") or []:
                        if isinstance(a, dict) and a.get("type") == "url_citation":
                            s, e = int(a.get("start_index", -1)), int(a.get("end_index", -1))
                            claim = text[s:e][:600] if 0 <= s <= e <= len(text) else ""
                            citations.append(Citation(url=str(a.get("url", "")), title=str(a.get("title", "")),
                                                      block_index=pos * 100 + j, claim_text=claim, start_index=s, end_index=e))
                elif bt == "refusal":
                    refusal = str(block.get("refusal", "")) or "refusal"
    cited_urls = {c.url for c in citations}
    for c in citations:                                      # a cited page the source list did not show is still a source
        add_source(c.url, c.title, None)
    for s in sources:
        s.cited = s.url in cited_urls

    answer = "".join(tx for p, tx in texts if p > last_search_pos)
    pre = "".join(tx for p, tx in texts if p < last_search_pos)
    cite_view.assign_offsets([(p, k, tx) for (p, tx), k in zip(texts, text_keys)], last_search_pos, citations)    # D50
    u = resp.get("usage") or {}
    usage = {"input_tokens": int(u.get("input_tokens") or 0), "output_tokens": int(u.get("output_tokens") or 0),
             "cached_input_tokens": int((u.get("input_tokens_details") or {}).get("cached_tokens") or 0),
             "reasoning_tokens": int((u.get("output_tokens_details") or {}).get("reasoning_tokens") or 0)}
    return {"queries": queries, "sources": sources, "citations": citations, "answer": answer, "pre": pre,
            "block_types": dict(block_types), "usage": usage, "search_actions": n_search_actions, "refusal": refusal,
            "errors": errors}


def cost_usd(model: str, usage: dict[str, int], search_actions: int) -> dict[str, float]:
    p_in, p_out, p_cached = PRICES_USD_PER_MTOK[model]
    cached = min(usage.get("cached_input_tokens", 0), usage.get("input_tokens", 0))
    c_in = ((usage.get("input_tokens", 0) - cached) * p_in + cached * p_cached) / 1e6
    c_out = usage.get("output_tokens", 0) / 1e6 * p_out
    c_search = search_actions * SEARCH_USD_PER_CALL
    return {"input": round(c_in, 6), "output": round(c_out, 6), "web_search": round(c_search, 6),
            "total": round(c_in + c_out + c_search, 6)}


def status_of(resp: dict[str, Any], parsed: dict[str, Any]) -> tuple[str, str]:
    """-> (status, stop_reason). Statuses as in the Anthropic adapter: ok | truncated | refusal | failed."""
    st = str(resp.get("status") or "")
    reason = str((resp.get("incomplete_details") or {}).get("reason") or "")
    if st == "completed":
        return ("refusal" if parsed["refusal"] and not parsed["answer"].strip() else "ok"), "completed"
    if st == "incomplete":
        if reason == "max_output_tokens":
            return "truncated", reason
        return ("refusal" if reason == "content_filter" else "failed"), reason or "incomplete"
    return "failed", st or "no_status"


def build_record(cell: OpenAICell, run_id: str, question_id: str, resp: Optional[dict[str, Any]], *, started_at: str,
                 latency_s: float, attempts: int, trace_id: str, raw_paths: Optional[list[str]] = None,
                 raw_sha256: Optional[list[str]] = None, errors: Optional[list[str]] = None, repetition: int = 1) -> AnswerRecord:
    rec = AnswerRecord(run_id=run_id, cell_id=cell.cell, arm=ARM, vendor=VENDOR, model_requested=cell.model, level=cell.level,
                       question_id=question_id, trace_id=trace_id, started_at=started_at, repetition=repetition,
                       attempts=attempts, latency_s=round(latency_s, 3), settings=settings_for(cell),
                       raw_paths=raw_paths or [], raw_sha256=raw_sha256 or [], errors=list(errors or []))
    if resp is None:
        rec.status = "failed"
        return rec
    parsed = parse_response(resp)
    rec.model_returned = str(resp.get("model") or "")
    rec.segments = 1
    rec.status, rec.stop_reason = status_of(resp, parsed)
    rec.answer_text, rec.pre_search_text = parsed["answer"], parsed["pre"]
    rec.queries, rec.sources, rec.citations = parsed["queries"], parsed["sources"], parsed["citations"]
    rec.search_count_logged = parsed["search_actions"]
    rec.search_count_billed = None
    rec.zero_search = parsed["search_actions"] == 0
    rec.usage = parsed["usage"]
    rec.cost_usd = cost_usd(cell.model, parsed["usage"], parsed["search_actions"])
    rec.block_types = parsed["block_types"]
    rec.errors += parsed["errors"]
    if resp.get("error"):
        rec.errors.append("response error: %s" % str((resp["error"] or {}).get("message", resp["error"]))[:200])
    if rec.zero_search:
        rec.notes.append("No web search was run for this answer.")
    rec.notes.append("OpenAI reports no billed-search counter: the cost counts the search actions in the response.")
    if parsed["refusal"]:
        rec.notes.append("The model refused: %s" % parsed["refusal"][:200])
    if rec.status == "ok" and not rec.answer_text.strip():
        rec.status = "failed"
        rec.errors.append("The response holds no answer text after the last search.")
    return rec


class OpenAIAdapter:
    def __init__(self, client: VendorHTTP, cell: OpenAICell, raw_dir: Path,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        cell.validate()
        self.client, self.cell, self.raw_dir = client, cell, Path(raw_dir)
        self._sleep, self._clock = sleep, clock

    def trace_id(self, run_id: str, question_id: str, repetition: int = 1) -> str:
        return trace_id_for(trace_seed(run_id, self.cell.cell, question_id, repetition))

    def _save(self, name: str, payload: Any) -> tuple[str, str]:
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=1, default=str)
        path = self.raw_dir / name
        path.write_text(text, encoding="utf-8")
        return str(path), sha256_text(text)

    def _call(self, req: dict[str, Any]) -> tuple[Optional[dict[str, Any]], int, list[str]]:
        """-> (final response dict or None, attempts, errors). Retries 429 and 5xx and cut connections with a back-off."""
        errors: list[str] = []
        for attempt in range(1, self.cell.max_attempts + 1):
            status = None
            try:
                status, headers, text, events = self.client.post("/v1/responses", req, timeout=self.cell.timeout_s, stream=True)
            except (ConnectionError, TimeoutError) as exc:
                errors.append("%s (attempt %d)" % (exc or type(exc).__name__, attempt))
            else:
                if status == 200:
                    final, problem = _fold_events(events, text)
                    if final is not None:
                        return final, attempt, errors
                    errors.append("%s (attempt %d)" % (problem, attempt))
                elif status in RETRYABLE_STATUS:
                    errors.append("HTTP %s (attempt %d)" % (status, attempt))
                else:
                    msg = "OpenAI refused the key (HTTP %s)." % status if status in (401, 403) else "OpenAI answered HTTP %s: %s" % (status, error_text(text))
                    errors.append(msg)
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
            p, h = self._save(f"{trace_id}.response.json", resp)
            paths.append(p)
            hashes.append(h)
        return build_record(self.cell, run_id, question_id, resp, started_at=started, latency_s=self._clock() - t0,
                            attempts=attempts, trace_id=trace_id, raw_paths=paths, raw_sha256=hashes,
                            errors=errors if resp is None else [], repetition=repetition)


def _fold_events(events: list[tuple[str, str]], raw_text: str) -> tuple[Optional[dict[str, Any]], str]:
    """The final response of a stream: the `response` of its last response.completed / incomplete / failed event.
    Also accepts a plain JSON reply (a server that ignored `stream`)."""
    if not events:
        try:
            body = json.loads(raw_text)
            if isinstance(body, dict) and body.get("object") == "response":
                return body, ""
        except ValueError:
            pass
        return None, "The reply held no events."
    final = None
    stream_error = ""
    for name, data in events:
        try:
            d = json.loads(data)
        except ValueError:
            continue
        kind = d.get("type") or name
        if kind in FINAL_EVENTS and isinstance(d.get("response"), dict):
            final = d["response"]
        elif kind == "error":
            stream_error = str(d.get("message") or (d.get("error") or {}).get("message") or "stream error")[:200]
    if final is None:
        return None, ("The stream ended with an error: %s" % stream_error) if stream_error else "The stream ended without a final response."
    return final, ""
