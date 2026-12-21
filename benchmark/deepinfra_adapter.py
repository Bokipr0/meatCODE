# Last updated: 2026-12-21 18:30 UTC · Claude (Sonnet 5.5, advisory) · NEW (D82, Lior via the BM session): the DeepSeek V4.1 Flash answerer, a CALIBRATION cell (reasoning on, no search, no tools), same shared prompt and record as the other cells
"""DeepInfra adapter for the CALIBRATION cell (D82: the judge model also answers the run questions, as a reference shown beside the 12 cells).

The cell is `calibration:deepinfra:deepseek-v4.1-flash-1214:high`: arm "calibration" (not "models", so nothing that groups by arm picks it up by
accident; the shared definition is `answer_record.CALIBRATION_ARM`), vendor "deepinfra". It is DeepSeek V4.1 Flash 1214 on the judge's own host and
key (api.deepinfra.com, BENCHMARK_DEEPINFRA_API_KEY or DEEPINFRA_API_KEY), reasoning ON (`reasoning_effort` high), NO web search and NO tools (the model has none),
the same shared system prompt and question as every other cell, and the same AnswerRecord, trace id and cost fields. It answers from its own knowledge, so
it is a floor for "what the judge family knows without any retrieval"; because the judge scores it, its scores include self-judging.

What the request holds: model, one system message (the shared prompt) and one user message (the question), `reasoning_effort`, `max_tokens` (reasoning and
answer share it: the same 16,000 as the other cells). No temperature, top_p, seed or response_format: the vendor default, like every other cell.

What is read from the reply (an OpenAI-compatible chat completion, non-streaming): `choices[0].message.content` is the ANSWER and the only thing the
answer text and the judge ever see; `message.reasoning_content` (the hidden reasoning) stays in the raw reply file and is never put in the record; a
`<think>...</think>` block that a host leaves inside `content` is cut out of the answer text, said in a note, and kept in the raw file. `usage` gives
prompt, completion and total tokens, the cached prompt tokens and `completion_tokens_details.reasoning_tokens` (inside the completion tokens); the cost is
computed from the price table (0.20 input, 0.60 output, 0.006 cached USD per million tokens) and DeepInfra's own `estimated_cost`, when it sends one, is kept
beside it. `finish_reason` length -> status `truncated` (the runner asks a cut-off answer once more, D56); an empty answer -> `failed`; a reply from another
model than the pinned one -> `failed` (as the judge does).

The raw request (no key) and the raw reply are written to disk BEFORE anything is parsed; the AnswerRecord is an index over them.
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from . import judge as judge_mod
from .answer_record import (AnswerRecord, CALIBRATION_ARM, cell_id, sha256_text, trace_id_for, trace_seed)
from .vendor_http import VendorError, VendorHTTP, error_text

VENDOR = "deepinfra"
ARM = CALIBRATION_ARM
HOST = judge_mod.HOST
BASE_URL = judge_mod.BASE_URL
ENV_KEYS = judge_mod.ENV_KEYS                       # the judge's own key names: one DeepInfra key serves the judge and this cell
MODELS = {"deepseek-v4.1-flash-1214": "deepseek-ai/DeepSeek-V4.1-Flash-1214"}      # the cell's short name -> the pinned model id on the host
LEVELS = ("low", "medium", "high", "max")           # `none` is not offered: a calibration answerer reasons (D82)
RETRYABLE_STATUS = judge_mod.RETRY_STATUS
THINK_BLOCK = re.compile(r"<think>.*?</think>", re.S | re.I)
THINK_OPEN = re.compile(r"<think>.*", re.S | re.I)


@dataclass(frozen=True)
class DeepInfraCell:
    model: str                   # the short name, a key of MODELS
    level: str = "high"
    max_output_tokens: int = 16000      # reasoning tokens count against it; the same cap as the other cells
    timeout_s: float = 900.0     # longest silence on the connection
    max_attempts: int = 3

    @property
    def cell(self) -> str:
        return cell_id(ARM, VENDOR, self.model, self.level)

    @property
    def api_model(self) -> str:
        return MODELS[self.model]

    def validate(self) -> None:
        if self.model not in MODELS:
            raise ValueError(f"unknown model {self.model!r}; known: {sorted(MODELS)}")
        if self.level not in LEVELS:
            raise ValueError(f"unknown reasoning level {self.level!r}; known: {LEVELS}")
        if self.api_model not in judge_mod.PRICES:
            raise ValueError(f"no price in the judge's table for {self.api_model!r}")


def api_key_from_env(environ: Optional[dict[str, str]] = None) -> str:
    import os
    env = os.environ if environ is None else environ
    for name in ENV_KEYS:
        if env.get(name):
            return env[name]
    raise VendorError("No DeepInfra key in the environment (looked for %s). It is the judge's key." % " or ".join(ENV_KEYS))


def make_client(api_key: str, base_url: str = BASE_URL) -> VendorHTTP:
    return VendorHTTP(base_url, HOST, {"Authorization": "Bearer " + api_key})


def build_request(cell: DeepInfraCell, question_text: str, system_text: Optional[str] = None) -> dict[str, Any]:
    """The exact request body sent to POST /chat/completions. Pure, so a test can pin every setting."""
    cell.validate()
    messages: list[dict[str, str]] = []
    if system_text:
        messages.append({"role": "system", "content": system_text})
    messages.append({"role": "user", "content": question_text})
    return {"model": cell.api_model, "messages": messages, "reasoning_effort": cell.level, "max_tokens": cell.max_output_tokens}


def settings_for(cell: DeepInfraCell) -> dict[str, Any]:
    return {
        "calibration": True,
        "tool": "none (no web search or tools)",
        "pinned_model": cell.api_model,
        "host": HOST,
        "reasoning_effort": cell.level,
        "max_tokens": cell.max_output_tokens,
        "temperature_top_p": "not set (vendor default)",
        "response_format": "none (free text)",
        "fallback_model": "none",
        "streaming": False,
        "reasoning_in_record": "never (the raw reply file only)",
    }


def parse_reply(reply: dict[str, Any]) -> dict[str, Any]:
    """-> {answer, content_raw_has_think, reasoning_present, finish_reason, model, usage, reported_cost_usd, errors}. Raises ValueError for a reply that is not a chat completion."""
    try:
        choice = reply["choices"][0]
        message = choice["message"]
        content = message.get("content")
    except (KeyError, IndexError, TypeError, AttributeError):
        raise ValueError("The reply was not a chat completion.") from None
    content = content if isinstance(content, str) else ""
    had_think = bool(re.search(r"<think>", content, re.I))
    answer = THINK_BLOCK.sub("", content)
    answer = THINK_OPEN.sub("", answer).strip()                   # a block left open (the reasoning ran out of tokens) is not an answer
    usage = reply.get("usage") or {}
    prompt, completion = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
    cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
    reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    rec_usage: dict[str, Any] = {"input_tokens": prompt, "output_tokens": completion, "total_tokens": int(usage.get("total_tokens") or prompt + completion),
                                 "cached_input_tokens": cached}
    if isinstance(reasoning, (int, float)) and not isinstance(reasoning, bool):
        rec_usage["reasoning_tokens"] = int(reasoning)
    reported = usage.get("estimated_cost")
    return {"answer": answer, "had_think": had_think, "reasoning_present": bool(str(message.get("reasoning_content") or message.get("reasoning") or "").strip()),
            "finish_reason": str(choice.get("finish_reason") or ""), "model": str(reply.get("model") or ""), "usage": rec_usage,
            "reported_cost_usd": float(reported) if isinstance(reported, (int, float)) and not isinstance(reported, bool) else None}


def cost_usd(model: str, usage: dict[str, Any]) -> dict[str, float]:
    """USD from the judge's price table (the host's own `estimated_cost` is kept beside it in the usage). Reasoning tokens are inside the output tokens."""
    p_in, p_out, p_cached = judge_mod.PRICES[model]
    cached = min(int(usage.get("cached_input_tokens", 0)), int(usage.get("input_tokens", 0)))
    c_in = ((int(usage.get("input_tokens", 0)) - cached) * p_in + cached * p_cached) / 1e6
    c_out = int(usage.get("output_tokens", 0)) / 1e6 * p_out
    return {"input": round(c_in, 6), "output": round(c_out, 6), "total": round(c_in + c_out, 6)}


def status_of(parsed: dict[str, Any]) -> tuple[str, str]:
    """-> (status, stop_reason): ok | truncated | refusal | failed, as in the other adapters."""
    reason = parsed["finish_reason"]
    if reason == "length":
        return "truncated", reason
    if reason == "content_filter":
        return "refusal", reason
    if not parsed["answer"]:
        return "failed", reason or "no_answer"
    return "ok", reason or "stop"


def build_record(cell: DeepInfraCell, run_id: str, question_id: str, reply: Optional[dict[str, Any]], *, started_at: str, latency_s: float, attempts: int,
                 trace_id: str, raw_paths: Optional[list[str]] = None, raw_sha256: Optional[list[str]] = None, errors: Optional[list[str]] = None,
                 repetition: int = 1) -> AnswerRecord:
    rec = AnswerRecord(run_id=run_id, cell_id=cell.cell, arm=ARM, vendor=VENDOR, model_requested=cell.api_model, level=cell.level,
                       question_id=question_id, trace_id=trace_id, started_at=started_at, repetition=repetition, attempts=attempts,
                       latency_s=round(latency_s, 3), settings=settings_for(cell), raw_paths=raw_paths or [], raw_sha256=raw_sha256 or [],
                       errors=list(errors or []))
    rec.zero_search = False                  # no search tool exists for this cell by design: not a missing search, so nothing to flag
    rec.search_count_logged, rec.search_count_billed = 0, None
    rec.notes.append("Calibration cell (D82): no web search and no tools; the model answers from its own knowledge. The judge scores it, so the scores include self-judging.")
    if reply is None:
        rec.status = "failed"
        return rec
    try:
        parsed = parse_reply(reply)
    except ValueError as exc:
        rec.status = "failed"
        rec.errors.append(str(exc))
        return rec
    rec.model_returned = parsed["model"]
    rec.segments = 1
    rec.status, rec.stop_reason = status_of(parsed)
    rec.answer_text = parsed["answer"]
    rec.usage = parsed["usage"]
    if parsed["reported_cost_usd"] is not None:
        rec.usage["reported_cost_usd"] = parsed["reported_cost_usd"]
    rec.cost_usd = cost_usd(cell.api_model, parsed["usage"])
    rec.block_types = dict(Counter({"message": 1, **({"reasoning": 1} if parsed["reasoning_present"] else {})}))
    if parsed["had_think"]:
        rec.notes.append("A <think> block in the reply's content was cut out of the answer text; the raw reply file keeps it.")
    if parsed["model"] and parsed["model"] != cell.api_model:
        rec.status = "failed"
        rec.errors.append("The provider answered with model %r, not the pinned %r." % (parsed["model"], cell.api_model))
    elif rec.status == "truncated":
        rec.notes.append("The reply hit max_tokens (%d, reasoning included) before the answer was complete." % cell.max_output_tokens)
    elif rec.status == "failed":
        rec.errors.append("The reply holds no answer text.")
    return rec


class DeepInfraAdapter:
    def __init__(self, client: VendorHTTP, cell: DeepInfraCell, raw_dir: Path,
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

    def _call(self, req: dict[str, Any]) -> tuple[Optional[dict[str, Any]], Optional[str], int, list[str]]:
        """-> (reply dict or None, raw reply text or None, attempts, errors). Retries 429 and 5xx and cut connections with a back-off."""
        errors: list[str] = []
        for attempt in range(1, self.cell.max_attempts + 1):
            wait = 2.0 * 2 ** (attempt - 1)
            try:
                status, headers, text, _events = self.client.post("/chat/completions", req, timeout=self.cell.timeout_s)
            except (ConnectionError, TimeoutError) as exc:
                errors.append("%s (attempt %d)" % (exc or type(exc).__name__, attempt))
            else:
                if status == 200:
                    try:
                        body = json.loads(text)
                    except ValueError:
                        body = None
                    if isinstance(body, dict):
                        return body, text, attempt, errors
                    errors.append("The reply was not JSON (attempt %d)." % attempt)
                elif status in RETRYABLE_STATUS:
                    errors.append("HTTP %s (attempt %d)" % (status, attempt))
                    if status == 429:
                        try:
                            wait = min(max(float(headers.get("retry-after", wait)), 0.0), 60.0)
                        except ValueError:
                            pass
                else:
                    msg = ("DeepInfra refused the key (HTTP %s): check that it is the right one and has credit." % status if status in (401, 403)
                           else "DeepInfra answered HTTP %s: %s" % (status, error_text(text)))
                    errors.append(msg)
                    return None, None, attempt, errors
            if attempt < self.cell.max_attempts:
                self._sleep(wait)
        return None, None, self.cell.max_attempts, errors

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
        reply, raw_text, attempts, errors = self._call(req)
        if raw_text is not None:
            p, h = self._save(f"{trace_id}.response.json", raw_text)      # the reply exactly as received, hidden reasoning included
            paths.append(p)
            hashes.append(h)
        return build_record(self.cell, run_id, question_id, reply, started_at=started, latency_s=self._clock() - t0, attempts=attempts,
                            trace_id=trace_id, raw_paths=paths, raw_sha256=hashes, errors=errors if reply is None else [], repetition=repetition)
