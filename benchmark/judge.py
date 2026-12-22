# Last updated: 2026-12-22 23:40 UTC · Claude (Fable 5.2) for Lior · mock finding: a call that meets a busy or silent host on every quick attempt waits and is asked again (PATIENT_ROUNDS, 60/120/240 s); not part of the pinned settings hash · earlier 2026-12-21 22:00 UTC · Claude (Sonnet 5.5, advisory 2) · D83 quote check ignores markdown marks (QUOTE_NORMALISER_VERSION 2, on the judge record) · earlier 2026-12-21 18:34 UTC · Claude (Sonnet 5.5, advisory 2) · D82 docstring: the judge model also answers as a calibration cell (never ranked) · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: parallel_check (32 calls at once) · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: three passes (ORDERS), one re-ask with a larger budget (first_attempt, spent_usd), agreement_many, seeded shuffle · earlier 2026-12-20 16:39 UTC · Claude (Sonnet 5.5, advisory 2) · D50 (Lior): max_tokens 12,000 -> 24,000 (QL-S1 pass 2 spent all 12,000 on reasoning and gave no verdict) · earlier 2026-12-19 23:41 UTC · Claude (Sonnet 5.5, advisory) · default judge model is DeepSeek V4.1 Flash 1214 (decided 20 Dec) · earlier 2026-12-19 23:18 UTC: smoke --compare-effort (reasoning tokens at the chosen effort vs none), temperature-may-be-ignored note · earlier 2026-12-19 22:56 UTC: NEW: the DeepSeek judge through DeepInfra (client, verdict record, schema and quote checks, two passes with the item order swapped, smoke test); no scoring recipes yet; stdlib only
"""The judge: DeepSeek (open weights) called through DeepInfra's OpenAI-compatible API.

Decisions: D18 (one judge outside the Claude family, no human, two passes per answer), D20 (DeepSeek), 19 Dec 2026 (Lior: "deepseek
with a deepinfra provider"). Brief 6C.5 and 6D.4: the judge returns closed verdicts, each with the sentence that proves it; CODE
checks the verdicts (shape, the quoted sentence really is in the answer) and computes every score. The judge never sees a weight.
D82 (Lior, 21 Dec 2026): the judge model ALSO answers, as a CALIBRATION cell shown beside the ranked cells and never ranked (benchmark/calibration.py); the same judge scores
its answers, so those scores include self-judging. The judge is still outside the Claude family (D18); it is no longer "not itself a system under test".

What is here:
  * `JudgeConfig`: the pinned model id, reasoning effort, temperature, token cap; its sha256 goes into every record so a freeze
    can be checked afterwards. Model DECIDED by Lior on 20 Dec 2026 (D35): the dated checkpoint `deepseek-ai/DeepSeek-V4.1-Flash-1214`
    (0.20 / 0.60 USD per million tokens in / out). The reasoning effort (high) and temperature 0 are still PROPOSED defaults (sent and recorded, but a model in thinking mode may
    ignore it, and a host may ignore `reasoning_effort`: `smoke --compare-effort` checks the second against the reasoning tokens).
  * `DeepInfraClient`: stdlib HTTPS to api.deepinfra.com only (loopback http for the tests). The key goes in one header, never in a
    record, a raw file or an error text. Retries 429 and 5xx with a back-off, never a 401 or a bad request.
  * `Judge.call`: one request, one `JudgeRecord` (status ok | invalid | truncated | failed), raw request and reply kept in the run's
    raw folder (they hold answer texts and keys: private, `data/` is git-ignored).
  * `check_schema`, `check_quotes`, `agreement`, `agreement_many`, `run_passes`: the code-side checks. D51: THREE passes: forward, reversed, a seeded
    shuffle, so even if temperature is ignored each pass is a real order change and test-retest, not a repeat of the same call; a reply that is
    invalid or cut off is asked again once with a larger token budget (the first attempt is kept in the record).
  * `python3 -m benchmark.judge smoke`: one tiny synthetic request (dry by default against a fake local server; `--live
    --confirm-spend` calls DeepInfra once and costs a fraction of a cent).

What is NOT here: the scoring recipes of the 32 judged parameters (they need Daniel's answer keys and the workbook's recipes A to F)
and the Langfuse wiring of judge calls (a record carries `answer_trace_id` so they can be linked).
Data: DeepInfra's docs (read 19 Dec 2026) say inputs and outputs are not stored to disk and not used for training; its legal terms
were NOT read, and the rights check (open item 2) still decides whether corpus passages may be sent there.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import random
import re
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from .answer_record import sha256_text

BASE_URL = "https://api.deepinfra.com/v1/openai"
HOST = "api.deepinfra.com"
LOOPBACK = ("127.0.0.1", "localhost", "::1")
ENV_KEYS = ("BENCHMARK_DEEPINFRA_API_KEY", "DEEPINFRA_API_KEY")    # names only; the dedicated benchmark key is used if it is set
DEFAULT_MODEL = "deepseek-ai/DeepSeek-V4.1-Flash-1214"      # DECIDED by Lior on 20 Dec 2026 (D35); a dated checkpoint, so it stays fixed
EFFORTS = ("none", "low", "medium", "high", "max")
RETRY_STATUS = (408, 429, 500, 502, 503, 504)
# USD per million tokens (input, output, cached input), DeepInfra's public model list read on 19 Dec 2026. An estimate: DeepInfra's own
# `estimated_cost` (kept in the record when present) is the bill.
PRICES = {
    "deepseek-ai/DeepSeek-V4-Pro-0813": (1.30, 2.60, 0.10),
    "deepseek-ai/DeepSeek-V4-Flash-0731": (0.06, 0.18, 0.015),
    "deepseek-ai/DeepSeek-V4.1-Flash-1214": (0.20, 0.60, 0.006),
}
QUOTE_NORMALISER_VERSION = 2   # D83 (21 Dec): 1 = case, spacing, curly quotes, dashes; 2 = also markdown marks. A quote-problem count is only comparable with another of the same version.
SCORE_OF = {"yes": 100, "partly": 50, "no": 0}
# D51 (Lior, 20 Dec): THREE passes on everything. Pass 1 shows the items forward, pass 2 reversed, pass 3 in a seeded shuffle (for a list the judge
# writes itself: the paragraphs read from the middle first). The first two keep their old names, so two-pass records still read.
ORDERS = ("forward", "reversed", "shuffled")
# D51: an invalid or cut-off reply is asked again ONCE with a larger token budget: REASK_FACTOR x the configured budget, at most REASK_MAX_TOKENS
# (48,000: twice the 24,000 of D50; the request timeout is 1.5 x longer for it). The second reply replaces the first in the record; the first is kept
# in `first_attempt` so its cost is still counted.
REASK_FACTOR = 2
REASK_MAX_TOKENS = 48000
REASK_TIMEOUT_FACTOR = 1.5
REASK_STATUSES = ("invalid", "truncated")
# 22 Dec 2026 (found in the mock rehearsal): a call whose three quick attempts all met HTTP 429 or a timeout was marked failed and never asked again, so its
# recipe kept the mean of one or two passes. The quick attempts sit inside one burst of the host (seconds apart). The call now WAITS and tries again:
# PATIENT_ROUNDS more rounds of max_attempts tries, after 60 s, 120 s and 240 s. Only for a busy or silent host (RETRY_STATUS, a timeout, a dropped
# connection), never for a refused key or a bad request. How we call, not what the judge is: neither figure is part of the pinned settings or their hash.
PATIENT_ROUNDS = 3
PATIENT_WAIT_S = 60.0


class JudgeError(Exception):
    pass


# --------------------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class JudgeConfig:
    model: str = DEFAULT_MODEL
    reasoning_effort: str = "high"          # "none" switches the reasoning trace off
    temperature: float = 0.0                # a reasoning model may ignore it; the sent value is still recorded
    max_tokens: int = 24000                 # reasoning and the JSON together (D50: was 12,000; one QL-S1 call used all of them on reasoning and returned no verdict)
    reask: bool = True                      # D51: ask an invalid or cut-off reply once more with a larger budget (how we call, not part of the pinned settings)
    structured: str = "json_schema"         # "json_schema" (strict) or "json_object"; the smoke test shows which one the model accepts
    seed: Optional[int] = None
    timeout_s: float = 420.0
    max_attempts: int = 3
    patient_rounds: int = PATIENT_ROUNDS    # 22 Dec (mock finding): after max_attempts busy or silent tries, wait and try the same call again, this many more rounds
    patient_wait_s: float = PATIENT_WAIT_S  # the wait before the first such round; it doubles for each later round
    base_url: str = BASE_URL

    def validate(self) -> "JudgeConfig":
        if not re.fullmatch(r"[\w.\-]+/[\w.\-]+", self.model):
            raise JudgeError("model must look like 'owner/Name'.")
        if self.reasoning_effort not in EFFORTS:
            raise JudgeError("reasoning_effort must be one of %s." % ", ".join(EFFORTS))
        if not 0.0 <= self.temperature <= 2.0:
            raise JudgeError("temperature must be between 0 and 2.")
        if not 256 <= self.max_tokens <= 100000:
            raise JudgeError("max_tokens must be between 256 and 100000.")
        if self.structured not in ("json_schema", "json_object"):
            raise JudgeError("structured must be json_schema or json_object.")
        if not 1 <= self.max_attempts <= 6:
            raise JudgeError("max_attempts must be 1 to 6.")
        if not 0 <= self.patient_rounds <= 6:
            raise JudgeError("patient_rounds must be 0 to 6.")
        if not 0.0 <= self.patient_wait_s <= 600.0:
            raise JudgeError("patient_wait_s must be between 0 and 600.")
        return self

    def settings(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("timeout_s"), d.pop("max_attempts"), d.pop("base_url"), d.pop("reask"), d.pop("patient_rounds"), d.pop("patient_wait_s")   # how we call, not what the judge is
        return d

    def sha256(self) -> str:
        return sha256_text(json.dumps(self.settings(), sort_keys=True))


def api_key_from_env(environ: Optional[dict[str, str]] = None) -> str:
    env = os.environ if environ is None else environ
    for name in ENV_KEYS:
        if env.get(name):
            return env[name]
    raise JudgeError("No DeepInfra key in the environment (looked for %s). Use a dedicated benchmark key." % " or ".join(ENV_KEYS))


# --------------------------------------------------------------------------------------------------------------------------
class DeepInfraClient:
    """Plain HTTPS to api.deepinfra.com. The key is sent only there (or to a loopback address in the tests)."""

    def __init__(self, api_key: str, base_url: str = BASE_URL):
        parts = urlsplit(base_url)
        host = parts.hostname or ""
        if not ((parts.scheme == "https" and host == HOST) or (parts.scheme == "http" and host in LOOPBACK)):
            raise JudgeError("The DeepInfra key is only sent to https://%s (or a loopback address in tests)." % HOST)
        self.scheme, self.host, self.port = parts.scheme, host, parts.port or (443 if parts.scheme == "https" else 80)
        self.prefix = parts.path.rstrip("/")
        self._key = api_key

    def _conn(self, timeout: float) -> http.client.HTTPConnection:
        if self.scheme == "https":
            return http.client.HTTPSConnection(self.host, self.port, timeout=timeout)
        return http.client.HTTPConnection(self.host, self.port, timeout=timeout)

    def request(self, method: str, path: str, body: Optional[dict] = None, timeout: float = 420.0,
                auth: bool = True) -> tuple[int, dict[str, str], str]:
        """-> (status, headers, text). Raises ConnectionError or TimeoutError; never puts the key in an exception text."""
        hdrs = {"Accept": "application/json", "User-Agent": "benchmark-judge/1"}
        data = None
        if auth:
            hdrs["Authorization"] = "Bearer " + self._key
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        conn = self._conn(timeout)
        try:
            try:
                conn.request(method, self.prefix + path, data, hdrs)
                resp = conn.getresponse()
                text = resp.read().decode("utf-8", "replace")
            except (http.client.HTTPException, OSError) as exc:
                if isinstance(exc, TimeoutError):
                    raise TimeoutError("DeepInfra did not answer in time.") from None
                raise ConnectionError(type(exc).__name__) from None
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, text
        finally:
            conn.close()


def catalog_entry(client: DeepInfraClient, model: str) -> Optional[dict[str, Any]]:
    """The public model list (no key sent): the entry of `model`, or None if it is not offered any more."""
    status, _, text = client.request("GET", "/models", auth=False, timeout=60.0)
    if status != 200:
        raise JudgeError("The DeepInfra model list answered HTTP %s." % status)
    try:
        rows = json.loads(text)
        rows = rows.get("data", rows) if isinstance(rows, dict) else rows
    except ValueError:
        raise JudgeError("The DeepInfra model list was not JSON.") from None
    for row in rows:
        if isinstance(row, dict) and row.get("id") == model:
            return row
    return None


# --------------------------------------------------------------------------------------------------------------------------
@dataclass
class JudgeRecord:
    run_id: str
    answer_trace_id: str
    recipe: str
    pass_no: int
    order: str                      # "forward", "reversed" or "shuffled" (D51): the order the items were shown in
    config_sha256: str
    model_requested: str
    started_at: str
    prompt_sha256: str = ""
    model_returned: str = ""
    status: str = "ok"              # ok | invalid | truncated | failed
    finish_reason: str = ""
    verdicts: Optional[dict[str, Any]] = None
    schema_problems: list[str] = field(default_factory=list)
    quote_problems: list[str] = field(default_factory=list)
    quote_normaliser: int = QUOTE_NORMALISER_VERSION   # D83: which normaliser the quote check used (absent in a file written before D83 = 1)
    attempts: int = 0
    patient_rounds: int = 0                           # how many times the call waited and was asked again after a round of busy or silent tries (22 Dec)
    latency_s: float = 0.0
    usage: dict[str, Any] = field(default_factory=dict)
    cost_usd: Optional[float] = None            # estimate from the price table; None for a model that is not in it
    reported_cost_usd: Optional[float] = None   # DeepInfra's own `estimated_cost`, when it sends one
    settings: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    raw_paths: list[str] = field(default_factory=list)
    raw_sha256: list[str] = field(default_factory=list)
    first_attempt: Optional[dict[str, Any]] = None   # D51: set when this reply is the re-ask of an invalid or cut-off first one (what the first one was and cost)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    def own_cost_usd(self) -> float:
        return float(self.reported_cost_usd or self.cost_usd or 0.0)

    def spent_usd(self) -> float:
        """What this record cost, the discarded first attempt of a re-ask included."""
        first = self.first_attempt or {}
        return self.own_cost_usd() + float(first.get("reported_cost_usd") or first.get("cost_usd") or 0.0)

    def attempt_summary(self, max_tokens: int) -> dict[str, Any]:
        return {"status": self.status, "finish_reason": self.finish_reason, "max_tokens": max_tokens, "usage": self.usage, "cost_usd": self.cost_usd,
                "reported_cost_usd": self.reported_cost_usd, "latency_s": self.latency_s, "errors": list(self.errors),
                "schema_problems": list(self.schema_problems), "raw_paths": list(self.raw_paths)}


def estimate_cost(model: str, usage: dict[str, Any]) -> Optional[float]:
    price = PRICES.get(model)
    if not price or not usage:
        return None
    pin, pout, pcache = price
    prompt = int(usage.get("prompt_tokens") or 0)
    cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
    out = int(usage.get("completion_tokens") or 0)
    return round((max(prompt - cached, 0) * pin + cached * pcache + out * pout) / 1e6, 6)


# ---- the checks code applies to what the judge returned ---------------------------------------------------------------------
def check_schema(value: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """A small JSON-Schema subset: type, enum, required, properties, additionalProperties false, items, minItems, maxItems."""
    problems: list[str] = []
    typ = schema.get("type")
    kinds = {"object": dict, "array": list, "string": str, "boolean": bool}
    if typ in kinds:
        if not isinstance(value, kinds[typ]):
            return ["%s: expected %s" % (path, typ)]
    elif typ == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            return ["%s: expected integer" % path]
    elif typ == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return ["%s: expected number" % path]
    if "enum" in schema and value not in schema["enum"]:
        problems.append("%s: %r is not one of %s" % (path, value, schema["enum"]))
    if typ == "object":
        for name in schema.get("required", []):
            if name not in value:
                problems.append("%s: missing %s" % (path, name))
        props = schema.get("properties", {})
        for name, sub in props.items():
            if name in value:
                problems += check_schema(value[name], sub, "%s.%s" % (path, name))
        if schema.get("additionalProperties") is False:
            problems += ["%s: unexpected field %s" % (path, k) for k in value if k not in props]
    if typ == "array":
        if "minItems" in schema and len(value) < schema["minItems"]:
            problems.append("%s: fewer than %d items" % (path, schema["minItems"]))
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            problems.append("%s: more than %d items" % (path, schema["maxItems"]))
        for i, item in enumerate(value):
            problems += check_schema(item, schema.get("items", {}), "%s[%d]" % (path, i))
    return problems


_NORM = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " "})


_MD_LINK = re.compile(r"!?\[([^\]\n]*)\]\([^)\s]*(?:\s+\"[^\"]*\")?\)")                      # [text](url) -> text
_MD_LINE_START = re.compile(r"(?m)^[ \t]*(?:#{1,6}[ \t]+|>[ \t]?|(?:[-+*\u2022]|\d{1,3}[.)])[ \t]+)")   # heading, quote, bullet or number at the start of a line
_MD_MARKS = re.compile(r"\*+|~~|`+|(?<!\w)_+(?=\S)|(?<=\S)_+(?!\w)")                           # emphasis, strike-through, code; a snake_case underscore stays


def _norm(text: str) -> str:
    """D83: case, spacing, curly quotes and dashes, and (version 2) the markdown marks of the answer: **bold**, *italic*, `code`, [text](url), headings and list
    markers. Applied to the answer and to the judge's quote alike, so a quote that leaves the marks out still matches. Marks only: no score reads this."""
    t = _MD_LINK.sub(r"\1", str(text).translate(_NORM))
    t = _MD_MARKS.sub("", _MD_LINE_START.sub("", t))
    return re.sub(r"\s+", " ", t).strip().casefold()


def check_quotes(answer_text: str, verdicts: dict[str, Any], *, list_key: str = "items", id_key: str = "id",
                 verdict_key: str = "verdict", quote_key: str = "quote", min_chars: int = 8) -> list[str]:
    """6D.1: the sentence the judge quotes must exist in the answer. Case, spacing and curly quotes are ignored; a quote with an
    ellipsis (... or the ellipsis character) is split and every piece must be found, in order. A `yes` or `partly` verdict with no
    quote is a problem too (a verdict needs its proof); a `no` may have none. Returns one problem text per item that fails."""
    hay = _norm(answer_text)
    problems = []
    for item in verdicts.get(list_key, []):
        ident, verdict, quote = item.get(id_key), item.get(verdict_key), str(item.get(quote_key) or "")
        if not _norm(quote):
            if verdict in ("yes", "partly"):
                problems.append("%s: verdict %s without a quoted sentence" % (ident, verdict))
            continue
        pos, ok = 0, True
        for piece in re.split(r"\.\.\.|…", quote):
            piece = _norm(piece).strip(" .,;:")
            if not piece:
                continue
            if len(piece) < min_chars:
                ok = False
                break
            at = hay.find(piece, pos)
            if at < 0:
                ok = False
                break
            pos = at + len(piece)
        if not ok:
            problems.append("%s: the quoted sentence is not in the answer" % ident)
    return problems


def agreement(first: dict[str, Any], second: dict[str, Any], *, list_key: str = "items", id_key: str = "id",
              verdict_key: str = "verdict") -> dict[str, Any]:
    """Test-retest of two passes over the same items (6D.4: mean difference of 5 points or less and no flipped verdict).
    A flip is a different verdict word. Items missing from either pass are listed, not guessed."""
    a = {i.get(id_key): i.get(verdict_key) for i in first.get(list_key, [])}
    b = {i.get(id_key): i.get(verdict_key) for i in second.get(list_key, [])}
    both = [k for k in a if k in b]
    flips = [k for k in both if a[k] != b[k]]
    diffs = [abs(SCORE_OF[a[k]] - SCORE_OF[b[k]]) for k in both if a[k] in SCORE_OF and b[k] in SCORE_OF]
    return {"n": len(both), "flipped": flips, "missing": sorted(set(a) ^ set(b), key=str),
            "mean_abs_diff": round(sum(diffs) / len(diffs), 3) if diffs else None}


def agreement_many(passes: list[dict[str, Any]], *, list_key: str = "items", id_key: str = "id", verdict_key: str = "verdict") -> dict[str, Any]:
    """Agreement of the verdicts of the ok passes over the items every pass returned (D51). Per item: all passes the same verdict word
    (`all_agree`), all but one the same (`majority`; with three passes: two of three), or no word held by more than one pass (`no_majority`).
    Items missing from some pass are listed, not guessed. `flipped` = the items without full agreement."""
    maps = [{str(i.get(id_key)): i.get(verdict_key) for i in (p or {}).get(list_key, [])} for p in passes]
    n = len(maps)
    if n == 0:
        return {"passes": 0, "units_in_all": 0, "all_agree": 0, "majority": 0, "no_majority": 0, "flipped": [], "missing": [], "mean_abs_diff": None}
    ids = [k for k in maps[0] if all(k in m for m in maps)]
    all_agree = majority = none = 0
    flipped, diffs = [], []
    for k in ids:
        words = [m[k] for m in maps]
        top = max(words.count(w) for w in set(words))
        if top == n:
            all_agree += 1
        else:
            flipped.append(k)
            if top >= 2 and top == n - 1:
                majority += 1
            else:
                none += 1
        scores = [SCORE_OF[w] for w in words if w in SCORE_OF]
        if len(scores) > 1:
            diffs.append(max(scores) - min(scores))
    everything = set().union(*maps)
    return {"passes": n, "units_in_all": len(ids), "all_agree": all_agree, "majority": majority, "no_majority": none, "flipped": flipped,
            "missing": sorted(everything - set(ids), key=str), "mean_abs_diff": round(sum(diffs) / len(diffs), 3) if diffs else None}


# --------------------------------------------------------------------------------------------------------------------------
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S | re.I)
_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)


def parse_json_reply(content: str) -> Any:
    text = _THINK.sub("", content or "").strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1)
    return json.loads(text)


class Judge:
    def __init__(self, client: DeepInfraClient, config: JudgeConfig, raw_dir: Path,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        self.client, self.config, self.raw_dir = client, config.validate(), Path(raw_dir)
        self._sleep, self._clock = sleep, clock

    def request_body(self, system: str, user: str, schema: dict[str, Any], schema_name: str, max_tokens: Optional[int] = None) -> dict[str, Any]:
        cfg = self.config
        body: dict[str, Any] = {
            "model": cfg.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": cfg.temperature, "max_tokens": max_tokens or cfg.max_tokens,
            "reasoning_effort": cfg.reasoning_effort,
            "response_format": ({"type": "json_schema", "json_schema": {"name": schema_name, "strict": True, "schema": schema}}
                                if cfg.structured == "json_schema" else {"type": "json_object"}),
        }
        if cfg.seed is not None:
            body["seed"] = cfg.seed
        return body

    def _save(self, name: str, payload: str) -> tuple[str, str]:
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        path = self.raw_dir / name
        path.write_text(payload, encoding="utf-8")
        return str(path), sha256_text(payload)

    def call(self, *, run_id: str, answer_trace_id: str, recipe: str, pass_no: int, system: str, user: str,
             schema: dict[str, Any], schema_name: str = "verdicts", answer_text: Optional[str] = None,
             order: str = "forward", quote_opts: Optional[dict[str, Any]] = None) -> JudgeRecord:
        """One pass: one request, and, for an invalid or cut-off reply, ONE more with a larger token budget (D51; `JudgeConfig.reask`)."""
        kw: dict[str, Any] = dict(run_id=run_id, answer_trace_id=answer_trace_id, recipe=recipe, pass_no=pass_no, system=system, user=user,
                                  schema=schema, schema_name=schema_name, answer_text=answer_text, order=order, quote_opts=quote_opts)
        rec = self._ask(**kw)
        if not (self.config.reask and rec.status in REASK_STATUSES):
            return rec
        before = self.config.max_tokens
        bigger = max(before, min(before * REASK_FACTOR, REASK_MAX_TOKENS))
        second = self._ask(**kw, max_tokens=bigger, timeout_s=self.config.timeout_s * REASK_TIMEOUT_FACTOR, suffix=".retry")
        second.first_attempt = rec.attempt_summary(before)
        second.notes.append("The first reply was %s; asked once more with %d tokens instead of %d." % (rec.status, bigger, before))
        return second

    def _ask(self, *, run_id: str, answer_trace_id: str, recipe: str, pass_no: int, system: str, user: str,
             schema: dict[str, Any], schema_name: str, answer_text: Optional[str], order: str, quote_opts: Optional[dict[str, Any]],
             max_tokens: Optional[int] = None, timeout_s: Optional[float] = None, suffix: str = "") -> JudgeRecord:
        cfg = self.config
        rec = JudgeRecord(run_id=run_id, answer_trace_id=answer_trace_id, recipe=recipe, pass_no=pass_no, order=order,
                          config_sha256=cfg.sha256(), model_requested=cfg.model, settings=dict(cfg.settings(), max_tokens=max_tokens or cfg.max_tokens),
                          started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                          prompt_sha256=sha256_text(system + "\n\x00\n" + user))
        body = self.request_body(system, user, schema, schema_name, max_tokens)
        stem = "%s.%s.p%d%s" % (answer_trace_id, re.sub(r"[^\w.-]", "_", recipe), pass_no, suffix)
        p, h = self._save(stem + ".request.json", json.dumps(body, ensure_ascii=False, indent=1))
        rec.raw_paths.append(p), rec.raw_sha256.append(h)
        t0 = self._clock()
        status, headers, text = None, {}, ""
        for round_no in range(cfg.patient_rounds + 1):
            if round_no:                                                             # every quick attempt met a busy or silent host: wait, then the same call again
                wait = cfg.patient_wait_s * 2 ** (round_no - 1)
                rec.errors.append("Waited %d s and asked again (patient round %d of %d)." % (wait, round_no, cfg.patient_rounds))
                rec.patient_rounds = round_no
                self._sleep(wait)
            for attempt in range(1, cfg.max_attempts + 1):
                rec.attempts += 1
                try:
                    status, headers, text = self.client.request("POST", "/chat/completions", body, timeout=timeout_s or cfg.timeout_s)
                except (ConnectionError, TimeoutError) as exc:
                    rec.errors.append("%s (attempt %d)" % (exc or type(exc).__name__, rec.attempts))
                    status = None
                else:
                    if status not in RETRY_STATUS:
                        break
                    rec.errors.append("HTTP %s (attempt %d)" % (status, rec.attempts))
                if attempt < cfg.max_attempts:
                    wait = 2.0 * 2 ** (attempt - 1)
                    try:
                        wait = min(max(float(headers.get("retry-after", wait)), 0.0), 60.0) if status == 429 else wait
                    except ValueError:
                        pass
                    self._sleep(wait)
            if status is not None and status not in RETRY_STATUS:
                break
        rec.latency_s = round(self._clock() - t0, 3)
        if text:
            p, h = self._save(stem + ".reply.json", text)
            rec.raw_paths.append(p), rec.raw_sha256.append(h)
        if status is None or status in RETRY_STATUS:
            rec.status = "failed"
            rec.errors.append("No usable reply from DeepInfra after %d attempts." % rec.attempts)
            return rec
        if status in (401, 403):
            rec.status = "failed"
            rec.errors.append("DeepInfra refused the key (HTTP %s): check that it is the right one and has credit." % status)
            return rec
        if status != 200:
            rec.status = "failed"
            rec.errors.append("DeepInfra answered HTTP %s: %s" % (status, _error_text(text)))
            return rec
        try:
            reply = json.loads(text)
            choice = reply["choices"][0]
            content = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            rec.status = "failed"
            rec.errors.append("The reply was not a chat completion.")
            return rec
        rec.model_returned = str(reply.get("model") or "")
        rec.finish_reason = str(choice.get("finish_reason") or "")
        usage = reply.get("usage") or {}
        rec.usage = {k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens", "prompt_tokens_details",
                                           "completion_tokens_details") if k in usage}
        rec.cost_usd = estimate_cost(cfg.model, usage)
        if isinstance(usage.get("estimated_cost"), (int, float)):
            rec.reported_cost_usd = float(usage["estimated_cost"])
        if cfg.model not in PRICES:
            rec.notes.append("No price in the table for this model: the cost is not estimated.")
        if rec.model_returned and rec.model_returned != cfg.model:
            rec.status = "failed"
            rec.errors.append("The provider answered with model %r, not the pinned %r." % (rec.model_returned, cfg.model))
            return rec
        if rec.finish_reason == "length":
            rec.status = "truncated"
            rec.errors.append("The reply hit max_tokens before the JSON was complete.")
            return rec
        try:
            verdicts = parse_json_reply(content)
        except ValueError:
            rec.status = "invalid"
            rec.errors.append("The reply was not valid JSON.")
            return rec
        rec.schema_problems = check_schema(verdicts, schema)
        if rec.schema_problems:
            rec.status = "invalid"
            return rec
        rec.verdicts = verdicts
        if answer_text is not None:
            rec.quote_problems = check_quotes(answer_text, verdicts, **(quote_opts or {}))
            if rec.quote_problems:
                rec.notes.append("%d verdict(s) have a quote that is missing or not in the answer." % len(rec.quote_problems))
        return rec


def _error_text(text: str) -> str:
    try:
        err = json.loads(text).get("error")
        msg = err.get("message") if isinstance(err, dict) else err
        return str(msg)[:200]
    except (ValueError, AttributeError):
        return text[:200].replace("\n", " ")


def seeded_shuffle(items: list[Any], seed: str) -> list[Any]:
    """A shuffle that a rerun repeats exactly (the seed is run id + answer id + recipe, built by the caller). With three items or more it is
    neither the original order nor the reversed one (those are passes 1 and 2); with fewer there is nothing to shuffle beyond them."""
    items = list(items)
    if len(items) < 3:
        return items
    reverse = items[::-1]
    for k in range(50):
        pick = items[:]
        random.Random(sha256_text("%s|%d" % (seed, k))).shuffle(pick)
        if pick != items and pick != reverse:
            return pick
    return items[1:] + items[:1]                    # cannot happen for a fair shuffle; a rotation is still a different order


def run_passes(judge: Judge, *, build: Callable[[str], tuple[str, str]], schema: dict[str, Any], run_id: str,
               answer_trace_id: str, recipe: str, answer_text: Optional[str] = None, schema_name: str = "verdicts",
               quote_opts: Optional[dict[str, Any]] = None, agree_opts: Optional[dict[str, Any]] = None,
               orders: tuple[str, ...] = ORDERS) -> tuple[list[JudgeRecord], Optional[dict[str, Any]]]:
    """D51: every pass in `orders` (default: forward, reversed, shuffled); `build(order)` returns the system and user text. -> (the records,
    the agreement of the ok passes, or None when fewer than two are ok)."""
    recs = []
    for n, order in enumerate(orders, 1):
        system, user = build(order)
        recs.append(judge.call(run_id=run_id, answer_trace_id=answer_trace_id, recipe=recipe, pass_no=n, system=system, user=user,
                               schema=schema, schema_name=schema_name, answer_text=answer_text, order=order, quote_opts=quote_opts))
    ok = [r.verdicts for r in recs if r.status == "ok" and r.verdicts is not None]
    return recs, (agreement_many(ok, **(agree_opts or {})) if len(ok) >= 2 else None)    # type: ignore[arg-type]


def run_two_passes(judge: Judge, *, build: Callable[[str], tuple[str, str]], schema: dict[str, Any], run_id: str,
                   answer_trace_id: str, recipe: str, answer_text: Optional[str] = None, schema_name: str = "verdicts",
                   quote_opts: Optional[dict[str, Any]] = None, agree_opts: Optional[dict[str, Any]] = None
                   ) -> tuple[JudgeRecord, JudgeRecord, Optional[dict[str, Any]]]:
    """The two-pass form of D18, kept for the old tests and the old records: pass 1 forward, pass 2 reversed. D51 replaced it by `run_passes`."""
    recs = []
    for n, order in ((1, "forward"), (2, "reversed")):
        system, user = build(order)
        recs.append(judge.call(run_id=run_id, answer_trace_id=answer_trace_id, recipe=recipe, pass_no=n, system=system, user=user,
                               schema=schema, schema_name=schema_name, answer_text=answer_text, order=order, quote_opts=quote_opts))
    ok = all(r.status == "ok" and r.verdicts is not None for r in recs)
    return recs[0], recs[1], (agreement(recs[0].verdicts, recs[1].verdicts, **(agree_opts or {})) if ok else None)  # type: ignore[arg-type]


# ---- an EXAMPLE recipe, to prove the harness end to end. It is not one of the 40 parameters. -------------------------------
KEYPOINT_SCHEMA: dict[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "minItems": 1, "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "verdict", "quote"],
        "properties": {"id": {"type": "string"}, "verdict": {"type": "string", "enum": ["yes", "partly", "no"]},
                       "quote": {"type": "string"}}}}},
}
KEYPOINT_SYSTEM = (
    "You are a strict grader. Judge ONLY from the answer text you are given. Do not use your own knowledge of the subject and do not "
    "judge whether the key point is true; judge whether the answer states it. For each key point return a verdict: yes (clearly "
    "stated), partly (stated in part or vaguely) or no (not stated). For yes and partly, quote the shortest sentence from the answer "
    "that proves it, copied exactly; for no, use an empty string. Return JSON only, in the form "
    '{"items": [{"id": "...", "verdict": "yes|partly|no", "quote": "..."}]}, one entry per key point, in the order shown.')


def keypoint_prompt(answer: str, points: list[tuple[str, str]], order: str = "forward", seed: str = "") -> tuple[str, str]:
    shown = list(reversed(points)) if order == "reversed" else seeded_shuffle(points, seed) if order == "shuffled" else list(points)
    lines = "\n".join("KEY POINT %s: %s" % (pid, text) for pid, text in shown)
    return KEYPOINT_SYSTEM, "ANSWER:\n%s\n\nKEY POINTS:\n%s\n" % (answer.strip(), lines)


# ---- smoke test --------------------------------------------------------------------------------------------------------------
SMOKE_ANSWER = ("Synthetic example. Two sulfur compounds are named as contributors to a roasted-meat aroma. "
                "No odour thresholds are given for either of them.")
SMOKE_POINTS = [("k1", "The answer names at least two aroma compounds."), ("k2", "The answer gives an odour threshold for a compound.")]


def reasoning_tokens(usage: dict[str, Any]) -> Optional[int]:
    """The reasoning tokens a reply reports (`completion_tokens_details.reasoning_tokens`), or None when it reports none."""
    value = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") if isinstance(usage, dict) else None
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def compare_effort(client: DeepInfraClient, config: JudgeConfig, out_dir: Path, *,
                   sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """Run the smoke request at the configured effort and again with reasoning off ("none") and compare the reasoning tokens.
    A host that ignores `reasoning_effort` shows the same count both times; the judge freeze must not rely on a setting that does nothing."""
    if config.reasoning_effort == "none":
        raise JudgeError("--compare-effort compares the chosen effort with none; choose another --effort.")
    with_effort = smoke(client, config, out_dir / "effort", sleep=sleep)
    without = smoke(client, replace(config, reasoning_effort="none"), out_dir / "none", sleep=sleep)
    a, b = with_effort["reasoning_tokens"], without["reasoning_tokens"]
    if a is None or b is None:
        verdict = "unknown: the reply reports no reasoning token count"
    elif a > b:
        verdict = "honoured: more reasoning tokens at %s than at none" % config.reasoning_effort
    else:
        verdict = "NOT HONOURED: %s reasoning tokens at %s, %s at none" % (a, config.reasoning_effort, b)
    return {"with_effort": with_effort, "with_none": without, "reasoning_tokens": {config.reasoning_effort: a, "none": b},
            "verdict": verdict, "honoured": bool(a is not None and b is not None and a > b)}


def smoke(client: DeepInfraClient, config: JudgeConfig, out_dir: Path, *, sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """One synthetic request: does the key work, does the pinned model exist and answer in the requested JSON form, do the checks
    pass? Only safe fields are returned (no key, no text)."""
    judge = Judge(client, config, out_dir / "raw", sleep=sleep)
    rec = judge.call(run_id="smoke", answer_trace_id="smoke-" + sha256_text(SMOKE_ANSWER)[:12], recipe="example-keypoints", pass_no=1,
                     system=keypoint_prompt(SMOKE_ANSWER, SMOKE_POINTS)[0], user=keypoint_prompt(SMOKE_ANSWER, SMOKE_POINTS)[1],
                     schema=KEYPOINT_SCHEMA, answer_text=SMOKE_ANSWER)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "judge_smoke.json").write_text(json.dumps(rec.to_json(), indent=1, ensure_ascii=False), encoding="utf-8")
    return {"status": rec.status, "model_requested": rec.model_requested, "model_returned": rec.model_returned,
            "structured": config.structured, "reasoning_effort": config.reasoning_effort, "finish_reason": rec.finish_reason,
            "reasoning_tokens": reasoning_tokens(rec.usage),
            "attempts": rec.attempts, "latency_s": rec.latency_s, "usage": rec.usage, "cost_usd_estimate": rec.cost_usd,
            "cost_usd_reported": rec.reported_cost_usd, "schema_problems": rec.schema_problems, "quote_problems": rec.quote_problems,
            "errors": rec.errors, "config_sha256": rec.config_sha256[:16]}


PARALLEL_WORKERS = 32          # D56 (Lior, 20 Dec): the host check tries this many judge calls at the same time; the run's default stays at 16 workers


def parallel_check(client: DeepInfraClient, config: JudgeConfig, out_dir: Path, *, workers: int = PARALLEL_WORKERS,
                   sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """D56: `workers` copies of the tiny smoke request at the same moment (each a few hundred tokens, so the whole test costs a few cents at most). Does the host
    answer them all in the pinned form, how many HTTP 429 does it send, how long does a call take under that load? Numbers only. `clean` is True when every
    call came back ok in the requested JSON form with no 429; only then does the plan say that the worker maximum could be raised."""
    judge = Judge(client, config, out_dir / "raw", sleep=sleep)
    system, user = keypoint_prompt(SMOKE_ANSWER, SMOKE_POINTS)

    def one(i: int) -> "JudgeRecord":
        return judge.call(run_id="smoke-parallel", answer_trace_id="parallel-%02d" % i, recipe="example-keypoints", pass_no=1,
                          system=system, user=user, schema=KEYPOINT_SCHEMA, answer_text=SMOKE_ANSWER)

    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        recs = list(pool.map(one, range(workers)))
    wall = round(time.monotonic() - t0, 2)
    lat = sorted(float(r.latency_s or 0.0) for r in recs)
    ok = sum(1 for r in recs if r.status == "ok")
    n429 = sum(1 for r in recs for e in (r.errors or []) if "429" in str(e))
    models: dict[str, int] = {}
    for r in recs:
        models[r.model_returned or ""] = models.get(r.model_returned or "", 0) + 1
    strict = not any(r.schema_problems for r in recs)
    return {"workers": workers, "calls": len(recs), "ok": ok, "not_ok": len(recs) - ok, "http_429": n429, "calls_that_needed_a_retry": sum(1 for r in recs if (r.attempts or 1) > 1),
            "strict_json_ok": strict, "wall_s": wall, "latency_s_mean": round(sum(lat) / len(lat), 2) if lat else None,
            "latency_s_median": round(lat[len(lat) // 2], 2) if lat else None, "latency_s_max": round(lat[-1], 2) if lat else None,
            "cost_usd": round(sum(r.spent_usd() for r in recs), 6),
            "model_returned": dict(sorted(models.items())), "clean": ok == len(recs) and n429 == 0 and strict}


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sm = sub.add_parser("smoke", help="one synthetic judge request (dry against a fake server unless --live)")
    sm.add_argument("--live", action="store_true", help="call DeepInfra for real (a fraction of a cent)")
    sm.add_argument("--confirm-spend", action="store_true", help="required together with --live")
    sm.add_argument("--model", default=DEFAULT_MODEL)
    sm.add_argument("--effort", default="high", choices=EFFORTS)
    sm.add_argument("--compare-effort", action="store_true", help="also run with reasoning off and compare the reasoning tokens")
    sm.add_argument("--structured", default="json_schema", choices=("json_schema", "json_object"))
    sm.add_argument("--out", help="output folder (default: a temporary one for a dry run, data/benchmark/judge_smoke for --live)")
    args = ap.parse_args(argv)
    if args.live and not args.confirm_spend:
        sys.stderr.write("Refusing to call DeepInfra without --confirm-spend.\n")
        return 2
    try:
        cfg = JudgeConfig(model=args.model, reasoning_effort=args.effort, structured=args.structured).validate()
        if args.live:
            client = DeepInfraClient(api_key_from_env())
            entry = catalog_entry(client, cfg.model)
            if entry is None:
                sys.stderr.write("STOPPED: %s is not in DeepInfra's model list any more. Pick another dated checkpoint.\n" % cfg.model)
                return 2
            price = (entry.get("metadata") or {}).get("pricing") or {}
            print("model listed · price per million tokens in/out %s/%s" % (price.get("input_tokens"), price.get("output_tokens")))
            out = Path(args.out) if args.out else Path(__file__).resolve().parent.parent / "data" / "benchmark" / "judge_smoke"
            result = compare_effort(client, cfg, out) if args.compare_effort else smoke(client, cfg, out)
        else:
            from .fakes import FakeDeepInfraServer
            with FakeDeepInfraServer() as fake, tempfile.TemporaryDirectory() as tmp:
                fake_client, where = DeepInfraClient("fake-key-for-the-dry-run", fake.url), (Path(args.out) if args.out else Path(tmp))
                result = (compare_effort(fake_client, cfg, where, sleep=lambda s: None) if args.compare_effort
                          else smoke(fake_client, cfg, where, sleep=lambda s: None))
            print("DRY RUN against a fake local server: no key, no network, no cost")
    except JudgeError as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2
    print(json.dumps(result, indent=1))
    if args.compare_effort:
        parts = (result["with_effort"], result["with_none"])
        return 0 if all(p["status"] == "ok" and not p["quote_problems"] for p in parts) and result["honoured"] else 1
    return 0 if result["status"] == "ok" and not result["quote_problems"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
