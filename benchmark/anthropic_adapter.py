# Last updated: 2026-12-22 12:32 UTC · Claude (Sonnet 5.5) · docstring only: the one-off older-tool launcher was deleted · earlier 2026-12-21 08:35 UTC · Claude (Sonnet 5.5, advisory 2) · D59: the Pydantic serializer warning filtered, nothing else · earlier 2026-12-20 22:41 UTC · Claude (Sonnet 5.5, advisory) · D56: older search tool is the default · earlier 2026-12-20 19:46 UTC · Claude (Sonnet 5.5, advisory) · D50: citations carry answer_start/answer_end · earlier 2026-12-20 16:30 UTC · Claude (Sonnet 5.5, advisory) · D50: a text-block citation now carries its span (claim_text, start and end) so cite_view can place the marker · earlier 2026-12-19 UTC · new: Anthropic adapter (Sonnet 5.5 / Opus 5.5 with the vendor's own web search) for the model arm
"""Anthropic adapter for the model arm (D21: each model on its OWN web search, no Oracle, no corpus).

Settings follow D23 (19 Dec 2026): cap 5 searches, one user_location country on every vendor, everything
else at the vendor default, tool_choice left on auto, and NO server-side fallback model (a fallback would put
another model's answer into a cell, 6C.7). No temperature/top_p/top_k is sent (rejected on these models);
thinking is not configured (adaptive is the default); effort is set explicitly (default differs per model).

The raw vendor JSON of every API call is written to disk BEFORE it is parsed; the parsed AnswerRecord is an
index over it. Parsing works on plain dicts, so a saved raw file can be re-parsed later without the SDK.

VERIFY in the 5-answer pilot (not stated on the vendor pages read on 17-19 Dec 2026):
  * the search tool together with adaptive thinking and an explicit effort on both models;
  * tool version: DECIDED by Lior on 20 Dec 2026 (D56): web_search_20250305 (default here, no dynamic filtering). The newer
    web_search_20260318 (dynamic filtering through code execution) sent NO structured citations on any of four answers in smoke
    test 2 and lists only some results; the older tool sent 10 on each of two answers. The older tool has been seen live on all four
    Anthropic cells (smoke test 3, D56; the one-off check launcher was deleted on 22 Dec). `allowed_callers` has no meaning
    on the older tool (it has no code-execution caller): leave it unset there;
  * how many searches the model runs on its own and whether max_uses ends the turn when it is hit.
"""
from __future__ import annotations

import json
import time
import warnings
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from . import cite_view
from .answer_record import (AnswerRecord, Citation, SearchQuery, Source, cell_id, doi_from_url,
                            domain_of, sha256_text, trace_id_for, trace_seed)

VENDOR = "anthropic"
ARM = "models"

# USD per million tokens (input, output). Read from Anthropic's pages on 17 Dec 2026; re-verify on freeze day.
PRICES_USD_PER_MTOK = {
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
}
SEARCH_USD_PER_CALL = 0.01  # 10 USD per 1,000 searches; failed searches are not billed
LEVELS = ("low", "medium", "high", "xhigh", "max")
RETRYABLE_STATUS = (408, 409, 429, 500, 502, 503, 504, 529)


@dataclass(frozen=True)
class AnthropicCell:
    model: str
    level: str
    tool_version: str = "web_search_20250305"  # D56: the older tool; the newer web_search_20260318 sends no structured citations
    max_uses: int = 5
    country: str = "US"        # same country on every vendor; OpenAI falls back to the US if omitted
    max_tokens: int = 16000    # thinking counts against it; a truncation is logged as an infrastructure failure
    allowed_callers: Optional[tuple] = None  # None = vendor default; only for web_search_20260318: ("direct",) switches dynamic filtering off
    max_continuations: int = 4  # pause_turn resumes allowed per answer
    max_attempts: int = 3

    @property
    def cell(self) -> str:
        return cell_id(ARM, VENDOR, self.model, self.level)

    def validate(self) -> None:
        if self.model not in PRICES_USD_PER_MTOK:
            raise ValueError(f"unknown model {self.model!r}; known: {sorted(PRICES_USD_PER_MTOK)}")
        if self.level not in LEVELS:
            raise ValueError(f"unknown effort level {self.level!r}; known: {LEVELS}")
        if self.max_uses < 1:
            raise ValueError("max_uses must be at least 1")
        if self.allowed_callers is not None and self.tool_version == "web_search_20250305":
            raise ValueError("allowed_callers belongs to the dynamic-filtering tool (web_search_20260318); the older tool has no code-execution caller")


def quiet_pydantic_serializer_warnings() -> None:
    """D59: the SDK's response blocks make pydantic print one 'Pydantic serializer warnings: PydanticSerializationUnexpectedValue ...' for every block type it
    does not know when we `model_dump` a message (the raw JSON we keep is complete either way). That noise filled the logs and could hide a real warning, so exactly
    that message is ignored, once, for the whole process (a global filter is thread-safe; `catch_warnings` is not). Every other warning stays."""
    warnings.filterwarnings("ignore", message=r"(?s)Pydantic serializer warnings", category=UserWarning)


quiet_pydantic_serializer_warnings()


def build_request(cell: AnthropicCell, question_text: str, system_text: Optional[str] = None) -> dict[str, Any]:
    """The exact request sent to the Messages API. Pure, so a test can pin every setting."""
    cell.validate()
    tool: dict[str, Any] = {
        "type": cell.tool_version,
        "name": "web_search",
        "max_uses": cell.max_uses,
        "user_location": {"type": "approximate", "country": cell.country},
    }
    if cell.allowed_callers is not None:
        tool["allowed_callers"] = list(cell.allowed_callers)
    req: dict[str, Any] = {
        "model": cell.model,
        "max_tokens": cell.max_tokens,
        "messages": [{"role": "user", "content": question_text}],
        "tools": [tool],
        "output_config": {"effort": cell.level},
    }
    if system_text:
        req["system"] = system_text
    return req


def settings_for(cell: AnthropicCell) -> dict[str, Any]:
    """What was set, and what was deliberately left at the default, for the run record."""
    return {
        "tool_version": cell.tool_version,
        "max_uses": cell.max_uses,
        "user_location_country": cell.country,
        "effort": cell.level,
        "max_tokens": cell.max_tokens,
        "allowed_callers": list(cell.allowed_callers) if cell.allowed_callers is not None else "vendor default",
        "thinking": "not set (adaptive default)",
        "temperature_top_p_top_k": "not set (rejected on these models)",
        "tool_choice": "not set (auto)",
        "fallback_model": "none",
        "caching": "none",
        "streaming": True,
    }


def _caller(block: dict[str, Any]) -> str:
    c = block.get("caller")
    if isinstance(c, dict):
        return str(c.get("type") or "direct")
    return str(c) if c else "direct"


def parse_segments(segments: list[dict[str, Any]]) -> dict[str, Any]:
    """Turn the raw message dicts of one answer (one per API call) into queries, sources, citations,
    answer text and usage. Unknown block types are counted, not dropped silently."""
    flat: list[dict[str, Any]] = []
    for seg in segments:
        flat.extend(seg.get("content") or [])

    queries: list[SearchQuery] = []
    sources: list[Source] = []
    citations: list[Citation] = []
    texts: list[tuple[int, str]] = []
    block_types: Counter = Counter()
    by_id: dict[str, SearchQuery] = {}
    last_result_pos = -1
    errors: list[str] = []

    for i, blk in enumerate(flat):
        t = blk.get("type") or "?"
        block_types[t] += 1
        if t == "server_tool_use" and blk.get("name") == "web_search":
            q = SearchQuery(index=len(queries), query=str((blk.get("input") or {}).get("query", "")),
                            tool_use_id=str(blk.get("id", "")), caller=_caller(blk))
            queries.append(q)
            by_id[q.tool_use_id] = q
        elif t == "web_search_tool_result":
            q = by_id.get(str(blk.get("tool_use_id", "")))
            content = blk.get("content")
            if isinstance(content, dict):  # an error arrives inside a normal 200 response
                code = str(content.get("error_code") or "unknown_error")
                if q is not None:
                    q.error_code = code
                else:
                    errors.append(f"search error {code} on an unknown query")
            else:
                for r in content or []:
                    if r.get("type") != "web_search_result":
                        continue
                    url = str(r.get("url", ""))
                    sources.append(Source(url=url, title=str(r.get("title", "")), domain=domain_of(url),
                                          doi=doi_from_url(url), page_age=r.get("page_age"),
                                          query_index=q.index if q is not None else None))
                    if q is not None:
                        q.n_results += 1
            last_result_pos = i
        elif t == "text":
            block_text = str(blk.get("text", ""))
            texts.append((i, block_text))
            for c in blk.get("citations") or []:
                if c.get("type") == "web_search_result_location":
                    # Anthropic attaches a citation to the WHOLE text block, so the block is the cited span (D50: benchmark/cite_view.py places the marker at its end)
                    citations.append(Citation(url=str(c.get("url", "")), title=str(c.get("title", "")),
                                              cited_text=str(c.get("cited_text", "")), block_index=i,
                                              claim_text=block_text[:600], start_index=0, end_index=len(block_text)))

    cited_urls = {c.url for c in citations}
    for s in sources:
        s.cited = s.url in cited_urls

    answer = "".join(t for pos, t in texts if pos > last_result_pos)
    pre = "".join(t for pos, t in texts if pos < last_result_pos)
    cite_view.assign_offsets([(pos, pos, t) for pos, t in texts], last_result_pos, citations)     # D50: where each citation sits in the answer

    usage = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    billed: Optional[int] = None
    for seg in segments:
        u = seg.get("usage") or {}
        for k in usage:
            usage[k] += int(u.get(k) or 0)
        stu = u.get("server_tool_use") or {}
        if "web_search_requests" in stu:
            billed = (billed or 0) + int(stu["web_search_requests"] or 0)

    return {"queries": queries, "sources": sources, "citations": citations, "answer": answer, "pre": pre,
            "block_types": dict(block_types), "usage": usage, "billed": billed, "errors": errors}


def cost_usd(model: str, usage: dict[str, int], billed_searches: Optional[int]) -> dict[str, float]:
    p_in, p_out = PRICES_USD_PER_MTOK[model]
    c_in = usage.get("input_tokens", 0) / 1e6 * p_in
    c_out = usage.get("output_tokens", 0) / 1e6 * p_out
    c_search = (billed_searches or 0) * SEARCH_USD_PER_CALL
    return {"input": round(c_in, 6), "output": round(c_out, 6), "web_search": round(c_search, 6),
            "total": round(c_in + c_out + c_search, 6)}


def build_record(cell: AnthropicCell, run_id: str, question_id: str, segments: list[dict[str, Any]],
                 *, started_at: str, latency_s: float, attempts: int, trace_id: str,
                 raw_paths: Optional[list[str]] = None, raw_sha256: Optional[list[str]] = None,
                 errors: Optional[list[str]] = None, repetition: int = 1) -> AnswerRecord:
    parsed = parse_segments(segments)
    last = segments[-1] if segments else {}
    stop = str(last.get("stop_reason") or "")
    status = {"end_turn": "ok", "stop_sequence": "ok", "max_tokens": "truncated", "refusal": "refusal",
              "pause_turn": "paused"}.get(stop, "failed" if not segments else "ok")
    rec = AnswerRecord(
        run_id=run_id, cell_id=cell.cell, arm=ARM, vendor=VENDOR, model_requested=cell.model, level=cell.level,
        question_id=question_id, trace_id=trace_id, started_at=started_at, repetition=repetition,
        model_returned=str(last.get("model") or ""), status=status, stop_reason=stop,
        segments=len(segments), attempts=attempts, latency_s=round(latency_s, 3),
        answer_text=parsed["answer"], pre_search_text=parsed["pre"],
        queries=parsed["queries"], sources=parsed["sources"], citations=parsed["citations"],
        search_count_logged=len(parsed["queries"]), search_count_billed=parsed["billed"],
        zero_search=len(parsed["queries"]) == 0, usage=parsed["usage"],
        cost_usd=cost_usd(cell.model, parsed["usage"], parsed["billed"]) if segments else {},
        settings=settings_for(cell), block_types=parsed["block_types"],
        raw_paths=raw_paths or [], raw_sha256=raw_sha256 or [], errors=list(errors or []) + parsed["errors"],
    )
    if rec.zero_search and segments:
        rec.notes.append("No web search was run for this answer.")
    if rec.search_count_billed is not None and rec.search_count_billed != rec.search_count_logged:
        rec.notes.append(f"Billed searches ({rec.search_count_billed}) differ from logged queries ({rec.search_count_logged}).")
    for q in rec.queries:
        if q.error_code:
            rec.notes.append(f"Search {q.index} returned error {q.error_code}.")
    if any(q.caller != "direct" for q in rec.queries) or any("code_execution" in t for t in rec.block_types):
        rec.notes.append("Dynamic filtering (code execution) was active: some results may not be listed. VERIFY response_inclusion.")
    if status == "truncated":
        rec.notes.append("Stopped at max_tokens: an infrastructure failure, not a quality result (6C.7).")
    if status == "paused":
        rec.notes.append(f"Still paused after {cell.max_continuations} continuations.")
    if status == "refusal":
        rec.notes.append("The model or a safety classifier declined; recorded as a result, no fallback model used (6C.7).")
    if rec.usage.get("cache_read_input_tokens") or rec.usage.get("cache_creation_input_tokens"):
        rec.notes.append("Cache tokens appeared although caching is not used; cost is understated. VERIFY.")
    return rec


class AnthropicSearchAdapter:
    def __init__(self, client: Any, cell: AnthropicCell, raw_dir: Path,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        cell.validate()
        self.client, self.cell, self.raw_dir = client, cell, Path(raw_dir)
        self._sleep, self._clock = sleep, clock

    def trace_id(self, run_id: str, question_id: str, repetition: int = 1) -> str:
        return trace_id_for(trace_seed(run_id, self.cell.cell, question_id, repetition))

    def _call(self, req: dict[str, Any]) -> tuple[Any, int]:
        """One streamed API call with a small retry loop that counts its attempts."""
        last_exc: Optional[Exception] = None
        for attempt in range(1, self.cell.max_attempts + 1):
            try:
                with self.client.messages.stream(**req) as stream:
                    return stream.get_final_message(), attempt
            except Exception as exc:  # the SDK's typed errors are matched by status code, not by class
                last_exc = exc
                status = getattr(exc, "status_code", None)
                transient = status in RETRYABLE_STATUS or type(exc).__name__ in ("APIConnectionError", "APITimeoutError")
                if not transient or attempt == self.cell.max_attempts:
                    exc.attempts = attempt  # type: ignore[attr-defined]
                    raise
                self._sleep(2.0 * 2 ** (attempt - 1))
        raise last_exc  # pragma: no cover

    def _save(self, name: str, payload: Any) -> tuple[str, str]:
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        text = json.dumps(payload, ensure_ascii=False, indent=1, default=str)
        path = self.raw_dir / name
        path.write_text(text, encoding="utf-8")
        return str(path), sha256_text(text)

    def answer(self, *, run_id: str, question_id: str, question_text: str,
               system_text: Optional[str] = None, repetition: int = 1) -> AnswerRecord:
        trace_id = self.trace_id(run_id, question_id, repetition)
        started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        t0 = self._clock()
        req = build_request(self.cell, question_text, system_text)
        paths: list[str] = []
        hashes: list[str] = []
        p, h = self._save(f"{trace_id}.request.json", req)
        paths.append(p)
        hashes.append(h)
        segments: list[dict[str, Any]] = []
        attempts = 0
        errors: list[str] = []
        try:
            for k in range(self.cell.max_continuations + 1):
                msg, n = self._call(req)
                attempts += n
                dump = msg.model_dump(mode="json")
                p, h = self._save(f"{trace_id}.seg{k}.json", dump)
                paths.append(p)
                hashes.append(h)
                segments.append(dump)
                if dump.get("stop_reason") != "pause_turn":
                    break
                # resume: send the paused turn back unchanged, same tools (vendor guidance for pause_turn)
                req = dict(req)
                req["messages"] = list(req["messages"]) + [{"role": "assistant", "content": msg.content}]
        except Exception as exc:
            attempts += int(getattr(exc, "attempts", 1))
            errors.append(f"{type(exc).__name__}: {str(exc)[:300]}")
        rec = build_record(self.cell, run_id, question_id, segments, started_at=started,
                           latency_s=self._clock() - t0, attempts=attempts, trace_id=trace_id,
                           raw_paths=paths, raw_sha256=hashes, errors=errors, repetition=repetition)
        if errors and not segments:
            rec.status = "failed"
        return rec
