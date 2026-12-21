# Last updated: 2026-12-21 13:44 UTC · Claude (Sonnet 5.5, advisory) · NEW (D69, for Lior's D68): keyword condensing in front of the classic MeatCODE cells' retrieval, benchmark-only
"""Keyword condensing for the two classic MeatCODE cells (decision D68, Lior, 21 Dec 2026). Benchmark-only: nothing here is in the product.

Why: the product's classic retrieval was tuned on short labels (about 10 words). Our questions are 23 to 43 words long, the term-coverage gate (cut 0.40)
then keeps no paper, and the classic cells would answer with no corpus evidence. So ONE cheap model call turns each question into 6 to 10 keywords or
short phrases, and the unchanged retrieval (same SQL, same 0.40 gate, same stored-PDF passages) searches with those. The answering model still receives
the ORIGINAL question; only the search text changes.

What is fixed here:
  * the model (Anthropic Haiku class, `claude-haiku-5-5`), effort `low`, thinking off, no sampling parameter (the current models reject temperature, so
    repeatability comes from the cache, not from temperature 0): ONE call per question, kept in the run folder and shared by the three repetitions and by
    both classic cells. A resumed run reuses it; a run never mixes two prompts or two models.
  * the prompt is generic text: no question text, no keyword. Its sha256 is recorded with every result.
  * nothing silent: when the call fails or the reply is unusable the caller gets `CondenserError`, never the raw question as a fallback.
  * the keywords stay in the run folder (cache file and the raw request). What goes into an answer record or a trace is hashes and counts only.

The words the model used that are NOT in the question (standard synonyms, plurals, abbreviation expansions) are listed in the cache file for the person
who reads the titles; they are reported, never used to drop a term (D35 style: checks beside the result, not a gate).
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from .anthropic_adapter import RETRYABLE_STATUS

CONDENSER_MODEL = "claude-haiku-5-5"
EFFORT = "low"
MAX_TOKENS = 700
MAX_ATTEMPTS = 3
# USD per million tokens (input, output), prompts up to 100K tokens, read from Anthropic's page on 21 Dec 2026.
PRICES_USD_PER_MTOK = {"claude-haiku-5-5": (0.10, 0.50)}
SCHEMA = 1
ASK_MIN, ASK_MAX = 6, 10            # what the prompt asks for (D68)
ACCEPT_MIN, ACCEPT_MAX = 4, 12      # what is accepted without a second ask
MAX_TERM_CHARS = 60
CACHE_SUBDIR = "condenser"

SYSTEM_PROMPT = (
    "You prepare a search of a database of scientific paper titles and abstracts. You are given ONE question. "
    "Reply with JSON only, in exactly this form: {\"terms\": [\"term one\", \"term two\"]}\n"
    "\n"
    "The search keeps a paper only when it holds a good share of your words, and a paper uses ONE spelling or name for an idea, never several. "
    "So the list must be short and must name each idea once.\n"
    "\n"
    "Rules:\n"
    "1. Give 6 to 10 terms. A term is one word or a short phrase of at most two words. All terms together use at most 12 different words.\n"
    "2. Name each idea once: never give two terms for the same idea (no synonym, plural, spelling variant or spelled-out abbreviation next to the term "
    "it stands for). Take the form of the word most likely to be written in a paper's title or abstract; use the question's own word unless an abbreviation "
    "or an unusual spelling would hide it, and then give the standard full name or the abbreviation instead.\n"
    "3. Use only ideas that the question itself names. If the question names a technique, a material and a property, those are your terms. Do not add a "
    "mechanism, reaction, process, compound, method, material or species that the question does not name, even if it is closely related and even if you "
    "know it matters: nothing from your own knowledge of the subject.\n"
    "4. Leave out words that only phrase the request or the reasoning (for example describe, explain, compare, list, what, why, how, whether, which, "
    "difference) and general filler words.\n"
    "5. Put the most specific terms (named techniques, materials, compounds, organisms, processes) first and the more general terms last. No duplicates.\n"
    "6. Lower case. No explanation, no other keys, no text outside the JSON."
)
USER_TEMPLATE = "QUESTION:\n{question}"


class CondenserError(Exception):
    """A clear, secret-free reason the keywords could not be made. Never holds question text."""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def prompt_sha256() -> str:
    """The hash of the generic prompt (system text plus user template plus the settings that shape the reply)."""
    return sha256_text(json.dumps({"system": SYSTEM_PROMPT, "user": USER_TEMPLATE, "effort": EFFORT, "max_tokens": MAX_TOKENS,
                                   "thinking": "disabled", "sampling": "not set"}, sort_keys=True))


_WORD = re.compile(r"[a-z0-9]+(?:[-/'.][a-z0-9]+)*")


def clean_term(raw: Any) -> str:
    """One term as a plain search phrase. Characters that mean something to a web-style search string (quotes, a leading minus, brackets, parentheses,
    colons) are removed so a term can never negate or phrase-match; a hyphen inside a word stays."""
    text = str(raw or "").lower()
    words = _WORD.findall(text)
    return " ".join(words)[:MAX_TERM_CHARS].strip()


def clean_terms(raw: Any) -> list[str]:
    """The list of distinct, cleaned, non-empty terms in the order given; a bare `or`/`and` is not a term."""
    out: list[str] = []
    seen: set[str] = set()
    for item in raw if isinstance(raw, (list, tuple)) else []:
        term = clean_term(item)
        if term and term not in ("or", "and", "not") and term not in seen:
            seen.add(term)
            out.append(term)
    return out


def parse_reply(text: str) -> list[str]:
    """The terms of the model's reply. Takes the first JSON object in the text; raises CondenserError (no text in the message) when there is none."""
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise CondenserError("the reply holds no JSON object")
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        raise CondenserError("the reply is not valid JSON") from None
    if not isinstance(data, dict) or not isinstance(data.get("terms"), list):
        raise CondenserError('the reply has no "terms" list')
    return clean_terms(data["terms"])


def _stem(word: str) -> str:
    for suffix in ("ies", "es", "s"):
        if word.endswith(suffix) and len(word) > len(suffix) + 2:
            return word[:-len(suffix)] + ("y" if suffix == "ies" else "")
    return word


def words_not_in_question(terms: list[str], question: str) -> list[str]:
    """The words of the terms that are not (up to a plural) words of the question: the synonyms and expansions the model added, for the reader of the titles."""
    have = {_stem(w) for w in _WORD.findall(question.lower())}
    have |= {_stem(p) for w in _WORD.findall(question.lower()) for p in re.split(r"[-/'.]", w) if p}
    extra: list[str] = []
    for term in terms:
        for word in _WORD.findall(term):
            if _stem(word) not in have and word not in extra:
                extra.append(word)
    return extra


def query_text(terms: list[str]) -> str:
    """The search text the retrieval receives: the terms, one space apart."""
    return " ".join(terms)


def cost_usd(model: str, usage: dict[str, int]) -> float:
    price = PRICES_USD_PER_MTOK.get(model)
    if not price:
        return 0.0
    return round((int(usage.get("input_tokens") or 0) * price[0] + int(usage.get("output_tokens") or 0) * price[1]) / 1_000_000, 8)


@dataclass(frozen=True)
class Condensed:
    question_id: str
    terms: tuple[str, ...]
    query: str
    query_sha256: str
    model: str
    prompt_sha256: str
    cost_usd: float
    from_cache: bool
    new_words: tuple[str, ...] = ()
    usage: dict = field(default_factory=dict)

    def record_fields(self) -> dict[str, Any]:
        """What may travel in an answer record or a trace: hashes, counts, the model and the shared cost. No term."""
        return {"keyword_condensing": True, "condenser_model": self.model, "condenser_prompt_sha256": self.prompt_sha256,
                "retrieval_query_sha256": self.query_sha256, "retrieval_terms_n": len(self.terms), "retrieval_query_words": len(self.query.split()),
                "condenser_cost_usd_shared": self.cost_usd}


class Condenser:
    """One call per question, cached in `<run folder>/condenser/`. `client` is an Anthropic SDK client (or the fake): only `client.messages.stream` is used."""

    def __init__(self, client: Any, run_dir: Path, *, model: str = CONDENSER_MODEL, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        if model not in PRICES_USD_PER_MTOK:
            raise CondenserError(f"unknown condenser model {model!r}; known: {sorted(PRICES_USD_PER_MTOK)}")
        self.client, self.model = client, model
        self.dir = Path(run_dir) / CACHE_SUBDIR
        self._sleep, self._clock = sleep, clock
        self._lock = threading.Lock()
        self._done: dict[str, Condensed] = {}

    # ---- files ------------------------------------------------------------------------------------------------------
    def _path(self, question_id: str) -> Path:
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", str(question_id))[:80] or "question"
        return self.dir / f"{safe}.json"

    def _read(self, question_id: str, question_sha: str) -> Optional[Condensed]:
        path = self._path(question_id)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise CondenserError(f"the saved condenser result of {question_id} cannot be read: delete {CACHE_SUBDIR}/ in the run folder to start it again") from None
        if data.get("question_sha256") != question_sha:
            raise CondenserError(f"the saved condenser result of {question_id} was made for another question text: this run folder belongs to another question file")
        if data.get("model") != self.model or data.get("prompt_sha256") != prompt_sha256():
            raise CondenserError(f"the saved condenser result of {question_id} was made with another model or prompt: a run never mixes two (use a new run id)")
        terms = tuple(clean_terms(data.get("terms")))
        if not terms:
            raise CondenserError(f"the saved condenser result of {question_id} has no terms")
        return Condensed(question_id, terms, query_text(list(terms)), sha256_text(query_text(list(terms))), self.model, data["prompt_sha256"],
                         float(data.get("cost_usd") or 0.0), True, tuple(data.get("words_not_in_question") or ()), dict(data.get("usage") or {}))

    def _write(self, question_id: str, payload: dict[str, Any]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self._path(question_id)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)

    # ---- the call ---------------------------------------------------------------------------------------------------
    def _ask(self, question: str, extra_note: str = "") -> tuple[str, dict[str, int], str, str, int]:
        req: dict[str, Any] = {"model": self.model, "max_tokens": MAX_TOKENS, "system": SYSTEM_PROMPT,
                               "messages": [{"role": "user", "content": USER_TEMPLATE.format(question=question) + extra_note}],
                               "output_config": {"effort": EFFORT}, "thinking": {"type": "disabled"}}
        last: Optional[Exception] = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                with self.client.messages.stream(**req) as stream:
                    msg = stream.get_final_message()
                break
            except Exception as exc:                      # the SDK's typed errors are matched by status code, not by class
                last = exc
                status = getattr(exc, "status_code", None)
                transient = status in RETRYABLE_STATUS or type(exc).__name__ in ("APIConnectionError", "APITimeoutError")
                if not transient or attempt == MAX_ATTEMPTS:
                    raise CondenserError(f"the condenser call failed ({type(exc).__name__}{'' if status is None else ' HTTP %s' % status}) after {attempt} attempt(s)") from None
                self._sleep(2.0 * 2 ** (attempt - 1))
        else:                                              # pragma: no cover
            raise CondenserError(f"the condenser call failed: {type(last).__name__}")
        stop = str(getattr(msg, "stop_reason", "") or "")
        if stop in ("max_tokens", "refusal"):
            raise CondenserError(f"the condenser reply stopped early ({stop})")
        parts = []
        for block in getattr(msg, "content", None) or []:
            kind = getattr(block, "type", None) or (block.get("type") if isinstance(block, dict) else None)
            text = getattr(block, "text", None) if not isinstance(block, dict) else block.get("text")
            if kind == "text" and text:
                parts.append(text)
        usage_obj = getattr(msg, "usage", None)
        dump = msg.model_dump(mode="json") if hasattr(msg, "model_dump") else {}
        usage_src = (dump.get("usage") or {}) if isinstance(dump, dict) else {}
        usage = {"input_tokens": int(getattr(usage_obj, "input_tokens", None) or usage_src.get("input_tokens") or 0),
                 "output_tokens": int(getattr(usage_obj, "output_tokens", None) or usage_src.get("output_tokens") or 0)}
        returned = str(getattr(msg, "model", None) or (dump.get("model") if isinstance(dump, dict) else "") or "")
        return "".join(parts), usage, stop, returned, attempt

    def terms_for(self, question_id: str, question_text: str) -> Condensed:
        """The keywords of one question: from the run folder when already made, else one call. Raises CondenserError (never returns the question)."""
        question = (question_text or "").strip()
        if not question:
            raise CondenserError(f"question {question_id} has no text to condense")
        qsha = sha256_text(question)
        with self._lock:
            hit = self._done.get(question_id)
            if hit is None:
                hit = self._read(question_id, qsha)
            if hit is not None:
                self._done[question_id] = hit
                return hit
            t0 = self._clock()
            text, usage, stop, returned, attempts = self._ask(question)
            terms = self._accepted(text)
            if terms is None:                              # outside 4..12 terms or unusable: one more ask that restates the count, never a silent pass
                text2, usage2, stop, returned, attempts2 = self._ask(question, f"\n\n(Give between {ASK_MIN} and {ASK_MAX} terms.)")
                usage = {k: usage.get(k, 0) + usage2.get(k, 0) for k in ("input_tokens", "output_tokens")}
                attempts += attempts2
                terms = self._accepted(text2)
                if terms is None:
                    raise CondenserError(f"the condenser did not return between {ACCEPT_MIN} and {ACCEPT_MAX} usable terms for {question_id} in two asks")
                text = text2
            latency = round(self._clock() - t0, 3)
            cost = cost_usd(self.model, usage)
            qtext = query_text(terms)
            extra = words_not_in_question(terms, question)
            payload = {"schema": SCHEMA, "question_id": question_id, "question_sha256": qsha, "question_chars": len(question), "model": self.model,
                       "model_returned": returned, "effort": EFFORT, "prompt_sha256": prompt_sha256(), "terms": terms, "query": qtext,
                       "query_sha256": sha256_text(qtext), "n_terms": len(terms), "words_not_in_question": extra, "usage": usage, "cost_usd": cost,
                       "stop_reason": stop, "attempts": attempts, "latency_s": latency, "reply_sha256": sha256_text(text),
                       "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            self._write(question_id, payload)
            hit = Condensed(question_id, tuple(terms), qtext, payload["query_sha256"], self.model, payload["prompt_sha256"], cost, False, tuple(extra), usage)
            self._done[question_id] = hit
            return hit

    @staticmethod
    def _accepted(text: str) -> Optional[list[str]]:
        try:
            terms = parse_reply(text)
        except CondenserError:
            return None
        return terms[:ASK_MAX + 2] if ACCEPT_MIN <= len(terms) <= ACCEPT_MAX else None

    # ---- for run.json -----------------------------------------------------------------------------------------------
    def summary(self, with_terms: bool = False) -> dict[str, Any]:
        """What run.json may carry: the model, the prompt hash and per question the hashes and counts; `with_terms=True` adds each question's terms (run.json is a private
        file; the report and the sheet take the hash-only form). Built from the files, so a resumed run is complete."""
        per: dict[str, Any] = {}
        total = 0.0
        if self.dir.is_dir():
            for path in sorted(self.dir.glob("*.json")):
                try:
                    d = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                one = {"query_sha256": d.get("query_sha256"), "terms_n": d.get("n_terms"), "new_words_n": len(d.get("words_not_in_question") or []),
                       "cost_usd": d.get("cost_usd"), "attempts": d.get("attempts")}
                if with_terms:
                    one["terms"] = list(d.get("terms") or [])
                per[str(d.get("question_id"))] = one
                total += float(d.get("cost_usd") or 0.0)
        return {"condenser": "keyword condensing before the classic retrieval (benchmark adapter, not the product)", "model": self.model, "effort": EFFORT,
                "thinking": "disabled", "sampling": "not set (rejected on these models); repeatability = one call per question, cached",
                "prompt_sha256": prompt_sha256(), "questions": per, "cost_usd": round(total, 8)}


# ---------------------------------------------------------------------------------------------------------------- command line
def _key_from(keys_file: Optional[str]) -> Optional[str]:
    """ANTHROPIC_API_KEY from the environment, else from the keys file (that one name only; the other lines are never read into memory as values)."""
    import os
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"]
    if keys_file and Path(keys_file).is_file():
        for line in Path(keys_file).read_text(encoding="utf-8").splitlines():
            if line.startswith("ANTHROPIC_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None


def main(argv: Optional[list[str]] = None) -> int:
    """`make`: write the keyword files of a question file into a run folder BEFORE the run, so they can be read and approved first and the run reuses
    exactly them (the cache checks the question hash, the model and the prompt hash). Live: one Haiku call per question that has no file yet (about
    0.0001 USD each). Prints counts and hashes only; the terms are in the files."""
    import argparse
    ap = argparse.ArgumentParser(description=main.__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make", help="make (or reuse) the keyword file of every question of a question file")
    mk.add_argument("--questions", required=True, help="private JSONL of {id, text}")
    mk.add_argument("--run-dir", required=True, help="the run folder; the files go to <run-dir>/condenser/")
    mk.add_argument("--keys-file", default=None, help="a keys file with ANTHROPIC_API_KEY (only that name is read); default: the environment")
    args = ap.parse_args(argv)
    key = _key_from(args.keys_file)
    if not key:
        sys.stderr.write("STOPPED: ANTHROPIC_API_KEY is not set (environment or --keys-file).\n")
        return 2
    import anthropic
    cond = Condenser(anthropic.Anthropic(api_key=key, max_retries=0, timeout=120.0), Path(args.run_dir))
    made = reused = 0
    try:
        for line in Path(args.questions).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            got = cond.terms_for(str(row["id"]), str(row["text"]))
            made, reused = (made, reused + 1) if got.from_cache else (made + 1, reused)
            print("%s · %d terms, %d words, %d word(s) not in the question, %s · query sha256 %s" % (
                row["id"], len(got.terms), len(got.query.split()), len(got.new_words), "reused" if got.from_cache else "made $%.5f" % got.cost_usd, got.query_sha256[:12]))
    except CondenserError as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2
    s = cond.summary()
    print("done: %d made, %d reused · model %s · prompt sha256 %s · cost $%.5f · files in %s" % (made, reused, s["model"], s["prompt_sha256"][:12], s["cost_usd"], cond.dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
