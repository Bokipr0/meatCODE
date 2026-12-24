# Last updated: 2026-12-24 16:43 UTC · Claude (Sonnet 5.5, advisory) · freeze(allow_mixed) and `freeze --allow-mixed`: the terms of two drafts in one frozen folder (manifest mixed, source_prompt_sha256_all, source_model_all); without the flag the one-draft guard is unchanged · earlier 2026-12-21 14:48 UTC · Claude (Sonnet 5.5, advisory) · D73: `freeze` (frozen keywords of an earlier draft, no model call); earlier 14:03 UTC D69 question-words filter; first written 2026-12-21 13:44 UTC: keyword condensing in front of the classic MeatCODE cells' retrieval, benchmark-only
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

Every word of every term must occur in the question (BM session, 21 Dec: words in no paper carry the largest idf weight in the relevance gate, so the model's
added synonyms, spelling variants and abbreviation expansions shrink every paper's coverage): the prompt says so and a code filter enforces it after the call. The
dropped words and terms are kept in the cache file and in run.json, so the filter is auditable; the model's own list is kept beside the kept one.

Frozen terms (D73, Lior's choice (b) of 21 Dec): the keywords of an EARLIER prompt draft can be frozen into a run folder with `freeze`: the draft's own list is kept
as `terms_raw`, the current question-words filter is applied to it, the file says where it came from (a label, the sha256 of the source file, the prompt hash of the
draft that made it) and does NOT claim the current prompt hash. A run folder with a frozen manifest never calls the model: a missing file is an error, and a frozen
file made with another filter version, for another question text, or edited by hand fails closed.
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
ACCEPT_MIN, ACCEPT_MAX = 4, 12      # what is accepted without a second ask (the model's own list, before the filter)
KEPT_MIN = 3                        # fewest terms left after the filter that count as a usable list
FILTER = "every word of every term must occur in the question (up to plural and -ing/-ed forms); other words are dropped and recorded (v1)"
MAX_TERM_CHARS = 60
CACHE_SUBDIR = "condenser"
FROZEN_MANIFEST = "_frozen.json"      # D73: written by `freeze`; its presence makes the run folder frozen (no model call, ever)
FROZEN_SCHEMA = 1

SYSTEM_PROMPT = (
    "You prepare a search of a database of scientific paper titles and abstracts. You are given ONE question. "
    "Reply with JSON only, in exactly this form: {\"terms\": [\"term one\", \"term two\"]}\n"
    "\n"
    "The search keeps a paper only when it holds a good share of your words, and a paper uses ONE spelling or name for an idea, never several. "
    "So the list must be short and must name each idea once.\n"
    "\n"
    "Rules:\n"
    "1. Give 6 to 10 terms. A term is one word or a short phrase of at most two words. All terms together use at most 12 different words.\n"
    "2. Use only words that appear in the question (a plural or an -ing or -ed form of such a word is fine). Do NOT add synonyms, spelling variants, "
    "abbreviations or spelled-out abbreviations: a program checks your list against the question and removes every word that is not in it. Name each idea "
    "once: never give two terms for the same idea.\n"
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
                                   "thinking": "disabled", "sampling": "not set", "filter": FILTER}, sort_keys=True))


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


def _forms(word: str) -> set[str]:
    """The word and its plausible base forms (plural, -ing, -ed): two words match when their forms meet. Close to what the search's English stemming does, and
    deliberately plain: a British spelling ('flavour' for 'flavor') or a synonym does not match."""
    out = {word}
    for suffix, add in (("ies", "y"), ("es", ""), ("s", ""), ("ing", ""), ("ing", "e"), ("ed", ""), ("ed", "e")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            out.add(word[:-len(suffix)] + add)
    return out


def question_forms(question: str) -> set[str]:
    """All forms of every word of the question, and of the parts of its hyphenated words."""
    forms: set[str] = set()
    for word in _WORD.findall(question.lower()):
        forms |= _forms(word)
        for part in re.split(r"[-/'.]", word):
            if part:
                forms |= _forms(part)
    return forms


def filter_to_question(terms: list[str], question: str) -> tuple[list[str], list[str], list[str]]:
    """(kept terms, dropped words, terms dropped whole). A word stays when it is a word of the question (up to plural, -ing and -ed), or when it is hyphenated and
    every part is. A term loses its words that do not stay; a term left with no word disappears; a repeat after the filter is dropped. The dropped words are the
    synonyms, spelling variants, abbreviation expansions and added ideas of the model: reported for the reader, never silently used."""
    have = question_forms(question)
    kept: list[str] = []
    dropped_words: list[str] = []
    dropped_terms: list[str] = []
    for term in terms:
        stay = []
        for word in _WORD.findall(term):
            parts = [p for p in re.split(r"[-/'.]", word) if p]
            if _forms(word) & have or (parts and all(_forms(p) & have for p in parts)):
                stay.append(word)
            elif word not in dropped_words:
                dropped_words.append(word)
        text = " ".join(stay)
        if not text:
            dropped_terms.append(term)
        elif text not in kept:
            kept.append(text)
    return kept, dropped_words, dropped_terms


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
    dropped_words: tuple[str, ...] = ()
    usage: dict = field(default_factory=dict)
    frozen_from: str = ""                 # D73: the label of the earlier draft these terms were frozen from ("" for terms made in this run)

    def record_fields(self) -> dict[str, Any]:
        """What may travel in an answer record or a trace: hashes, counts, the model and the shared cost. No term."""
        out = {"keyword_condensing": True, "condenser_model": self.model, "condenser_prompt_sha256": self.prompt_sha256,
               "retrieval_query_sha256": self.query_sha256, "retrieval_terms_n": len(self.terms), "retrieval_query_words": len(self.query.split()),
               "retrieval_terms_dropped_words_n": len(self.dropped_words),
               "condenser_cost_usd_shared": self.cost_usd}
        if self.frozen_from:                  # the prompt hash above is then the one of the draft that made the terms, not the current prompt
            out["condenser_frozen_from"] = self.frozen_from
        return out


def _file_name(question_id: str) -> str:
    return (re.sub(r"[^A-Za-z0-9._-]", "_", str(question_id))[:80] or "question") + ".json"


def filter_sha256() -> str:
    """The hash of the filter text: a frozen file is valid only while this is the filter that made it."""
    return sha256_text(FILTER)


def frozen_manifest(run_dir: Any) -> Optional[dict[str, Any]]:
    """The manifest of a frozen run folder (`<run>/condenser/_frozen.json`), or None when the folder is not frozen. A manifest that cannot be read, or that was made
    with another filter version, is an error: a frozen run never falls back to a model call."""
    path = Path(run_dir) / CACHE_SUBDIR / FROZEN_MANIFEST
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise CondenserError(f"the frozen-keywords manifest of this run folder cannot be read ({CACHE_SUBDIR}/{FROZEN_MANIFEST}): restore it or use a new run id") from None
    if not isinstance(data, dict) or data.get("frozen") is not True or not str(data.get("frozen_from") or "").strip():
        raise CondenserError(f"{CACHE_SUBDIR}/{FROZEN_MANIFEST} is not a frozen-keywords manifest")
    if data.get("filter_sha256") != filter_sha256():
        raise CondenserError("the frozen keywords of this run folder were filtered with another version of the question-words filter: they are not used "
                             "(freeze them again from the source folder with this code, or use a new run id)")
    return data


class Condenser:
    """One call per question, cached in `<run folder>/condenser/`. `client` is an Anthropic SDK client (or the fake): only `client.messages.stream` is used.
    A run folder holding a frozen manifest (see `freeze`) never calls the client: `client` may then be None."""

    def __init__(self, client: Any, run_dir: Path, *, model: str = CONDENSER_MODEL, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        if model not in PRICES_USD_PER_MTOK:
            raise CondenserError(f"unknown condenser model {model!r}; known: {sorted(PRICES_USD_PER_MTOK)}")
        self.client, self.model = client, model
        self.dir = Path(run_dir) / CACHE_SUBDIR
        self._sleep, self._clock = sleep, clock
        self._lock = threading.Lock()
        self._done: dict[str, Condensed] = {}
        self.manifest = frozen_manifest(run_dir)          # None for a run that makes its own keywords

    # ---- files ------------------------------------------------------------------------------------------------------
    def _path(self, question_id: str) -> Path:
        return self.dir / _file_name(question_id)

    def _read(self, question_id: str, question_sha: str, question: str = "") -> Optional[Condensed]:
        path = self._path(question_id)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise CondenserError(f"the saved condenser result of {question_id} cannot be read: delete {CACHE_SUBDIR}/ in the run folder to start it again") from None
        if data.get("question_sha256") != question_sha:
            raise CondenserError(f"the saved condenser result of {question_id} was made for another question text: this run folder belongs to another question file")
        if self.manifest is not None or data.get("frozen"):
            return self._read_frozen(question_id, data, question)
        if data.get("model") != self.model or data.get("prompt_sha256") != prompt_sha256():
            raise CondenserError(f"the saved condenser result of {question_id} was made with another model or prompt: a run never mixes two (use a new run id)")
        terms = tuple(clean_terms(data.get("terms")))
        if not terms:
            raise CondenserError(f"the saved condenser result of {question_id} has no terms")
        return Condensed(question_id, terms, query_text(list(terms)), sha256_text(query_text(list(terms))), self.model, data["prompt_sha256"],
                         float(data.get("cost_usd") or 0.0), True, tuple(data.get("dropped_words") or ()), dict(data.get("usage") or {}))

    def _read_frozen(self, question_id: str, data: dict[str, Any], question: str) -> Condensed:
        """A frozen file: valid only in a frozen run folder, with the current filter, and only if its kept terms are exactly what the filter makes of its raw list for
        this question's text (so a file edited by hand, or made for other words, fails closed)."""
        if self.manifest is None or data.get("frozen") is not True:
            raise CondenserError(f"the saved condenser result of {question_id} does not match this run folder (frozen and fresh keyword files are never mixed): use a new run id")
        if data.get("filter_sha256") != filter_sha256():
            raise CondenserError(f"the frozen keywords of {question_id} were filtered with another version of the question-words filter: freeze them again or use a new run id")
        raw = data.get("terms_raw")
        if not isinstance(raw, list) or not all(isinstance(t, str) for t in raw):
            raise CondenserError(f"the frozen keyword file of {question_id} has no raw list")
        kept, dropped_words, dropped_terms = filter_to_question(raw, question)
        if kept != list(data.get("terms") or []) or dropped_words != list(data.get("dropped_words") or []) or dropped_terms != list(data.get("dropped_terms") or []):
            raise CondenserError(f"the frozen keywords of {question_id} are not what the question-words filter makes of their raw list: the file was changed after it was frozen")
        terms = tuple(kept)
        if len(terms) < KEPT_MIN:
            raise CondenserError(f"the frozen keyword file of {question_id} has too few terms")
        qtext = query_text(list(terms))
        if sha256_text(qtext) != data.get("query_sha256"):
            raise CondenserError(f"the frozen keyword file of {question_id} has a query hash that does not match its terms")
        return Condensed(question_id, terms, qtext, sha256_text(qtext), str(data.get("model") or ""), str(data.get("source_prompt_sha256") or ""), 0.0, True,
                         tuple(dropped_words), {}, str(data.get("frozen_from") or ""))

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
                hit = self._read(question_id, qsha, question)
            if hit is not None:
                self._done[question_id] = hit
                return hit
            if self.manifest is not None:
                raise CondenserError(f"this run folder holds frozen keywords ({self.manifest.get('frozen_from')}) and has none for {question_id}: no fresh model call is made for a frozen run")
            if self.client is None:
                raise CondenserError("no model client was given and no saved keywords exist for this question")
            t0 = self._clock()
            text, usage, stop, returned, attempts = self._ask(question)
            got = self._accepted(text, question)
            if got is None:                                # unusable count, or too few terms left after the filter: one more ask that restates the rules, never a silent pass
                text2, usage2, stop, returned, attempts2 = self._ask(question, f"\n\n(Give between {ASK_MIN} and {ASK_MAX} terms, using only words of the question.)")
                usage = {k: usage.get(k, 0) + usage2.get(k, 0) for k in ("input_tokens", "output_tokens")}
                attempts += attempts2
                got = self._accepted(text2, question)
                if got is None:
                    raise CondenserError(f"the condenser did not return between {ACCEPT_MIN} and {ACCEPT_MAX} terms with at least {KEPT_MIN} left after the question-words filter for {question_id} in two asks")
                text = text2
            raw_terms, terms, dropped_words, dropped_terms = got
            latency = round(self._clock() - t0, 3)
            cost = cost_usd(self.model, usage)
            qtext = query_text(terms)
            payload = {"schema": SCHEMA, "question_id": question_id, "question_sha256": qsha, "question_chars": len(question), "model": self.model,
                       "model_returned": returned, "effort": EFFORT, "prompt_sha256": prompt_sha256(), "filter": FILTER, "terms_raw": raw_terms, "terms": terms,
                       "dropped_words": dropped_words, "dropped_terms": dropped_terms, "query": qtext,
                       "query_sha256": sha256_text(qtext), "n_terms": len(terms), "usage": usage, "cost_usd": cost,
                       "stop_reason": stop, "attempts": attempts, "latency_s": latency, "reply_sha256": sha256_text(text),
                       "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            self._write(question_id, payload)
            hit = Condensed(question_id, tuple(terms), qtext, payload["query_sha256"], self.model, payload["prompt_sha256"], cost, False, tuple(dropped_words), usage)
            self._done[question_id] = hit
            return hit

    @staticmethod
    def _accepted(text: str, question: str) -> Optional[tuple[list[str], list[str], list[str], list[str]]]:
        """(the model's terms, the terms kept by the question-words filter, the dropped words, the terms dropped whole), or None when the list is unusable."""
        try:
            raw = parse_reply(text)
        except CondenserError:
            return None
        if not ACCEPT_MIN <= len(raw) <= ACCEPT_MAX:
            return None
        kept, dropped_words, dropped_terms = filter_to_question(raw[:ASK_MAX + 2], question)
        return (raw, kept, dropped_words, dropped_terms) if len(kept) >= KEPT_MIN else None

    # ---- for run.json -----------------------------------------------------------------------------------------------
    def summary(self, with_terms: bool = False) -> dict[str, Any]:
        """What run.json may carry: the model, the prompt hash and per question the hashes and counts; `with_terms=True` adds each question's terms (run.json is a private
        file; the report and the sheet take the hash-only form). Built from the files, so a resumed run is complete."""
        per: dict[str, Any] = {}
        total = 0.0
        if self.dir.is_dir():
            for path in sorted(self.dir.glob("*.json")):
                if path.name == FROZEN_MANIFEST:
                    continue
                try:
                    d = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                one = {"query_sha256": d.get("query_sha256"), "terms_n": d.get("n_terms"), "dropped_words_n": len(d.get("dropped_words") or []),
                       "cost_usd": d.get("cost_usd"), "attempts": d.get("attempts")}
                if d.get("frozen"):
                    one["frozen_source_sha256"] = d.get("frozen_source_sha256")
                if with_terms:
                    one["terms"] = list(d.get("terms") or [])
                    one["terms_raw"] = list(d.get("terms_raw") or [])
                    one["dropped_words"] = list(d.get("dropped_words") or [])
                    one["dropped_terms"] = list(d.get("dropped_terms") or [])
                per[str(d.get("question_id"))] = one
                total += float(d.get("cost_usd") or 0.0)
        out = {"condenser": "keyword condensing before the classic retrieval (benchmark adapter, not the product)", "model": self.model, "effort": EFFORT,
               "thinking": "disabled", "sampling": "not set (rejected on these models); repeatability = one call per question, cached",
               "prompt_sha256": prompt_sha256(), "filter": FILTER, "questions": per, "cost_usd": round(total, 8), "frozen": False}
        if self.manifest is not None:                      # D73: frozen terms: where they came from, never the current prompt hash, counts only for the selection history
            m = self.manifest
            out.update({"frozen": True, "frozen_from": m.get("frozen_from"), "model": m.get("source_model"), "prompt_sha256": None,
                        "prompt_sha256_not_claimed": "the terms were made by an earlier prompt draft; the filter and the run code are the current ones",
                        "source_prompt_sha256": m.get("source_prompt_sha256"), "filter_sha256": m.get("filter_sha256"),
                        "frozen_source_files_sha256": m.get("source_files_sha256"), "frozen_at": m.get("frozen_at"),
                        "selection": m.get("selection"), "selection_history": m.get("selection_history"), "cost_usd": 0.0})
            if m.get("mixed"):                              # 24 Dec: the terms of two drafts in one folder (freeze --allow-mixed); the single fields above show the sorted first
                out.update({"mixed": True, "source_prompt_sha256_all": m.get("source_prompt_sha256_all"), "source_model_all": m.get("source_model_all")})
        return out


# ------------------------------------------------------------------------------------------------------------------ freeze (D73)
HISTORY_KEYS = {"gate", "steps"}
SELECTION_NOTE = ("terms frozen from an earlier prompt draft, selected by retrieval counts and titles before the run, no answer read; "
                  "the question-words filter and the run code are the current ones")


def validate_history(obj: Any) -> dict[str, Any]:
    """The selection history as COUNTS ONLY: {"gate": 0.4, "steps": [{"step": "draft 1 ...", "rows": {"<question id>": [rows full, rows partial]}}]}. Any other key,
    any text beyond a short step label and a question id, any value that is not a small whole number is refused, so no keyword and no title can travel with it."""
    if not isinstance(obj, dict) or set(obj) - HISTORY_KEYS:
        raise CondenserError("the selection history must be an object with only the keys gate and steps")
    gate = obj.get("gate")
    if gate is not None and (isinstance(gate, bool) or not isinstance(gate, (int, float)) or not 0 < gate <= 1):
        raise CondenserError("the selection history's gate must be a number between 0 and 1")
    steps = obj.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 12:
        raise CondenserError("the selection history needs 1 to 12 steps")
    out_steps = []
    for st in steps:
        if not isinstance(st, dict) or set(st) != {"step", "rows"} or not isinstance(st["step"], str) or not 1 <= len(st["step"]) <= 80 or not isinstance(st["rows"], dict):
            raise CondenserError("each selection-history step needs a short label (step) and the row counts (rows)")
        rows = {}
        for qid, pair in st["rows"].items():
            if (not isinstance(qid, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", qid) or not isinstance(pair, list) or len(pair) != 2
                    or any(isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= 1000 for n in pair)):
                raise CondenserError("the selection history's rows are {question id: [rows on the full cell, rows on the partial cell]} with whole numbers only")
            rows[qid] = [int(pair[0]), int(pair[1])]
        out_steps.append({"step": st["step"], "rows": rows})
    out: dict[str, Any] = {"steps": out_steps}
    if gate is not None:
        out["gate"] = float(gate)
    return out


def freeze(source_dir: Any, questions: list[dict[str, Any]], run_dir: Any, *, label: str, history: Optional[dict[str, Any]] = None,
           now: Optional[Callable[[], str]] = None, allow_mixed: bool = False) -> dict[str, Any]:
    """Freeze the keywords of an EARLIER prompt draft into a run folder: for every question, read `<source_dir>/<question id>.json` (a cache file of that draft: its
    `terms_raw`, else its `terms`), apply the CURRENT question-words filter, and write the run's own cache file (`frozen: true`, the label, the sha256 of the source
    file, the prompt hash of the draft that made it; the current prompt hash is not claimed) plus the manifest that makes the folder frozen. Nothing is written unless
    every question has a source file and keeps at least KEPT_MIN terms. A folder that already holds fresh keyword files, or a frozen manifest made from other source
    files, is refused. Source files made by more than one prompt or model are refused too (one freeze takes one draft), unless `allow_mixed` (24 Dec, run 1: the five
    replacement questions keep the terms they were screened with and the two traps keep the terms of the validated draft): every cache file keeps its OWN source prompt
    hash and model, and the manifest then also lists `source_prompt_sha256_all` and `source_model_all` and says `mixed: true` (its `source_prompt_sha256` stays the sorted
    first one, so nothing that reads that field changes). A freeze of one draft writes exactly the manifest it always did. -> counts and hashes only (no term)."""
    label = str(label or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9 ._()+-]{1,60}", label):
        raise CondenserError("the freeze label must be 1 to 60 plain characters (letters, digits, space, . _ ( ) + -), for example: draft 3")
    if not questions:
        raise CondenserError("no questions to freeze keywords for")
    hist = validate_history(history) if history is not None else None
    source_dir, run_dir = Path(source_dir), Path(run_dir)
    cdir = run_dir / CACHE_SUBDIR
    stamp = (now or (lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")))()
    plans: list[tuple[str, dict[str, Any]]] = []
    sources: dict[str, str] = {}
    source_prompts: set[str] = set()
    source_models: set[str] = set()
    for q in questions:
        qid, text = str(q["id"]), str(q.get("text") or "").strip()
        if not text:
            raise CondenserError(f"question {qid} has no text")
        src = source_dir / _file_name(qid)
        if not src.is_file():
            raise CondenserError(f"no source keyword file for {qid} in the source folder: nothing was frozen")
        raw_bytes = src.read_bytes()
        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except (OSError, ValueError):
            raise CondenserError(f"the source keyword file of {qid} cannot be read: nothing was frozen") from None
        if not isinstance(data, dict):
            raise CondenserError(f"the source keyword file of {qid} is not a keyword file: nothing was frozen")
        if data.get("question_sha256") not in (None, sha256_text(text)):
            raise CondenserError(f"the source keyword file of {qid} was made for another question text: nothing was frozen")
        listed = data.get("terms_raw") if isinstance(data.get("terms_raw"), list) else data.get("terms")
        if not isinstance(listed, list) or not all(isinstance(t, str) for t in listed):
            raise CondenserError(f"the source keyword file of {qid} has no list of terms: nothing was frozen")
        raw = clean_terms(listed)
        kept, dropped_words, dropped_terms = filter_to_question(raw, text)
        if len(kept) < KEPT_MIN:
            raise CondenserError(f"fewer than {KEPT_MIN} terms of {qid} survive the question-words filter: nothing was frozen")
        qtext = query_text(kept)
        sources[qid] = hashlib.sha256(raw_bytes).hexdigest()
        if data.get("prompt_sha256"):
            source_prompts.add(str(data["prompt_sha256"]))
        source_models.add(str(data.get("model") or ""))
        plans.append((qid, {"schema": SCHEMA, "question_id": qid, "question_sha256": sha256_text(text), "question_chars": len(text),
                            "frozen": True, "frozen_from": label, "frozen_source_sha256": sources[qid], "source_prompt_sha256": str(data.get("prompt_sha256") or ""),
                            "model": str(data.get("model") or ""), "prompt_sha256": None, "filter": FILTER, "filter_sha256": filter_sha256(),
                            "terms_raw": raw, "terms": kept, "dropped_words": dropped_words, "dropped_terms": dropped_terms, "query": qtext,
                            "query_sha256": sha256_text(qtext), "n_terms": len(kept), "usage": {}, "cost_usd": 0.0, "attempts": 0, "frozen_at": stamp}))
    mixed = len(source_prompts) > 1 or len(source_models) > 1
    if mixed and not allow_mixed:
        raise CondenserError("the source files were made by more than one prompt or model: one freeze takes one draft (a run that must keep terms of two drafts says so with --allow-mixed)")
    old = cdir / FROZEN_MANIFEST
    if old.is_file():
        have = frozen_manifest(run_dir) or {}
        if have.get("source_files_sha256") != sources or have.get("frozen_from") != label:
            raise CondenserError("this run folder is already frozen from other source files or another label: use a new run id")
    elif cdir.is_dir() and any(p.suffix == ".json" for p in cdir.iterdir()):
        raise CondenserError("this run folder already holds fresh keyword files: a run never mixes fresh and frozen keywords (use a new run id)")
    manifest = {"schema": FROZEN_SCHEMA, "frozen": True, "frozen_from": label, "frozen_at": stamp, "filter": FILTER, "filter_sha256": filter_sha256(),
                "source_files_sha256": sources, "source_prompt_sha256": sorted(source_prompts)[0] if source_prompts else "",
                "source_model": sorted(source_models)[0] if source_models else "", "questions": sorted(sources), "selection": SELECTION_NOTE,
                "selection_history": hist}
    if mixed:
        manifest.update({"mixed": True, "source_prompt_sha256_all": sorted(source_prompts), "source_model_all": sorted(source_models)})
    cdir.mkdir(parents=True, exist_ok=True)
    for qid, payload in plans:
        path = cdir / _file_name(qid)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    tmp = old.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(old)
    return {"frozen_from": label, "questions": len(plans), "terms_kept": {qid: len(p["terms"]) for qid, p in plans},
            "dropped_words": {qid: len(p["dropped_words"]) for qid, p in plans}, "query_sha256": {qid: p["query_sha256"][:12] for qid, p in plans},
            "source_files_sha256": {qid: h[:12] for qid, h in sources.items()}, "source_prompt_sha256": manifest["source_prompt_sha256"][:12],
            "filter_sha256": manifest["filter_sha256"][:12], "history_steps": len(hist["steps"]) if hist else 0, "mixed": mixed,
            "source_prompt_sha256_all": [h[:12] for h in sorted(source_prompts)]}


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
    0.0001 USD each). `freeze`: no model call at all: write the run's keyword files from the files of an earlier prompt draft (its raw terms, through the current
    question-words filter), labelled as frozen, with the sha256 of each source file and, optionally, the selection history as counts only. Both print counts
    and hashes only; the terms are in the files."""
    import argparse
    ap = argparse.ArgumentParser(description=main.__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    mk = sub.add_parser("make", help="make (or reuse) the keyword file of every question of a question file")
    mk.add_argument("--questions", required=True, help="private JSONL of {id, text}")
    mk.add_argument("--run-dir", required=True, help="the run folder; the files go to <run-dir>/condenser/")
    mk.add_argument("--keys-file", default=None, help="a keys file with ANTHROPIC_API_KEY (only that name is read); default: the environment")
    fz = sub.add_parser("freeze", help="freeze the keywords of an earlier prompt draft into a run folder (no model call)")
    fz.add_argument("--from", dest="source", required=True, help="the folder of the earlier draft's keyword files (<question id>.json)")
    fz.add_argument("--questions", required=True, help="private JSONL of {id, text}")
    fz.add_argument("--run-dir", required=True, help="the run folder; the files go to <run-dir>/condenser/")
    fz.add_argument("--label", required=True, help="what the source is called in the record, for example: draft 3")
    fz.add_argument("--history", default=None, help="a JSON file with the selection history as counts only (see validate_history)")
    fz.add_argument("--allow-mixed", action="store_true", help="accept source files made by more than one prompt or model (the five replacement questions' screened terms with the "
                    "traps' draft terms); each file keeps its own hashes and the manifest says mixed: true. Without it more than one draft is refused")
    args = ap.parse_args(argv)
    if args.cmd == "freeze":
        try:
            rows = [json.loads(line) for line in Path(args.questions).read_text(encoding="utf-8").splitlines() if line.strip()]
            hist = json.loads(Path(args.history).read_text(encoding="utf-8")) if args.history else None
            out = freeze(args.source, [{"id": r["id"], "text": r["text"]} for r in rows], args.run_dir, label=args.label, history=hist, allow_mixed=bool(args.allow_mixed))
        except (CondenserError, OSError, ValueError, KeyError) as exc:
            sys.stderr.write("STOPPED: %s\n" % (exc if isinstance(exc, CondenserError) else "could not read an input file (%s)" % type(exc).__name__))
            return 2
        for qid in out["terms_kept"]:
            print("%s · frozen from %s · %d terms kept, %d word(s) dropped by the question-words filter · query sha256 %s · source file sha256 %s" % (
                qid, out["frozen_from"], out["terms_kept"][qid], out["dropped_words"][qid], out["query_sha256"][qid], out["source_files_sha256"][qid]))
        print("done: %d question(s) frozen from %s · source prompt sha256 %s%s · filter sha256 %s · selection-history steps %d · no model call, cost $0.00000 · files in %s" % (
            out["questions"], out["frozen_from"], out["source_prompt_sha256"], (" (MIXED: %d drafts, %s)" % (len(out["source_prompt_sha256_all"]), ", ".join(out["source_prompt_sha256_all"]))) if out["mixed"] else "",
            out["filter_sha256"], out["history_steps"], Path(args.run_dir) / CACHE_SUBDIR))
        return 0
    try:
        frozen = frozen_manifest(args.run_dir) is not None             # a frozen folder needs no key: it never calls the model
    except CondenserError as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2
    key = None if frozen else _key_from(args.keys_file)
    if not key and not frozen:
        sys.stderr.write("STOPPED: ANTHROPIC_API_KEY is not set (environment or --keys-file).\n")
        return 2
    if frozen:
        cond = Condenser(None, Path(args.run_dir))
    else:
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
            print("%s · %d terms, %d words, %d word(s) dropped by the question-words filter, %s · query sha256 %s" % (
                row["id"], len(got.terms), len(got.query.split()), len(got.dropped_words), "reused" if got.from_cache else "made $%.5f" % got.cost_usd, got.query_sha256[:12]))
    except CondenserError as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2
    s = cond.summary()
    print("done: %d made, %d reused · model %s · prompt sha256 %s · cost $%.5f · files in %s" % (made, reused, s["model"], (s["prompt_sha256"] or "not claimed (frozen terms)")[:12], s["cost_usd"], cond.dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
