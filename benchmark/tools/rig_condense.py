# Last updated: 2026-12-21 14:05 UTC · Claude (Sonnet 5.5, advisory) · NEW (D68): the keyword-condensing patch of the LOCAL Oracle rig (benchmark only; nothing in server/)
"""D68 (Lior, 21 Dec 2026): the classic MeatCODE cells search with a short keyword list instead of the whole long question.

This file is loaded ONLY by `tools/oracle_local.py serve`, the benchmark's local Oracle rig, and it patches the checked-out dev server module IN THAT
PROCESS. Nothing in `server/` changes, nothing is deployed, Render dev and production never see it, and a tester cannot reach this rig (127.0.0.1 only,
benchmark token required).

What the patch does (and nothing else):
  * `oracle_benchmark.envelope` accepts one more field inside `benchmark`: `retrieval_terms`, a list of 1 to 12 short strings sent by the runner
    (`benchmark/condenser.py` made them from the question, once). The field is checked here, removed, and the server's own envelope check runs on the rest.
  * `_retrieve_sources` and `_retrieve_sources_in` (the classic-full and classic-partial retrieval) then search with the terms joined by spaces instead of
    the question: the same SQL, the same strict-AND-then-gated-OR steps, the SAME 0.40 coverage gate, the same top-K. A request without the field goes through
    the untouched original functions.
  * `_with_full_text` still picks the stored-PDF passages with the ORIGINAL question (the product picks them with the tester's own words).
  * the answer model still receives the original question: the patch never touches `question` anywhere else.
  * the benchmark report gains `retrieval = {keyword_condensing, query_sha256, terms_n, query_words}` (hashes and counts, no term), so the runner can check
    that the server really searched with what it sent.
  * fails closed: an unpatched server answers HTTP 400 "Unknown benchmark field", and the runner marks the answer failed; it never answers without terms.
"""
from __future__ import annotations

import hashlib
import threading
from typing import Any

FIELD = "retrieval_terms"
MAX_TERMS = 12
MAX_TERM_CHARS = 60
_CTX = threading.local()          # per request thread: set by envelope(), consumed by the retrieval wrapper, echoed by corpus_report()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def validate_terms(value: Any) -> list[str]:
    """The terms as a clean list, or ValueError with a message that holds no term (the route answers 400)."""
    if not isinstance(value, list) or not 1 <= len(value) <= MAX_TERMS:
        raise ValueError("retrieval_terms must be a list of 1 to %d strings." % MAX_TERMS)
    out: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError("retrieval_terms must hold strings only.")
        term = " ".join(item.split())
        if not term or len(term) > MAX_TERM_CHARS:
            raise ValueError("each retrieval term needs 1 to %d characters." % MAX_TERM_CHARS)
        if any(c in term for c in '"()<>!:&|\\') or term.startswith("-"):
            raise ValueError("a retrieval term holds a character a search string treats as an operator.")
        out.append(term)
    return out


def install(server: Any) -> dict[str, Any]:
    """Patch the imported `meatcode_server` module object (the checked-out dev code). Raises RuntimeError when it lacks a function this wraps, so the rig
    refuses to start instead of running unpatched. Safe to call twice."""
    if getattr(server, "_rig_condense_installed", False):
        return {"installed": True, "again": True}
    ob = getattr(server, "oracle_benchmark", None)
    needed = ("_retrieve_sources", "_retrieve_sources_in", "_with_full_text")
    missing = [n for n in needed if not callable(getattr(server, n, None))]
    if ob is None or not callable(getattr(ob, "envelope", None)) or not callable(getattr(ob, "corpus_report", None)):
        missing.append("oracle_benchmark.envelope/corpus_report")
    if missing:
        raise RuntimeError("the checked-out server lacks what the keyword patch wraps (%s): refusing to start unpatched." % ", ".join(missing))

    orig_envelope, orig_report = ob.envelope, ob.corpus_report
    orig_retrieve, orig_retrieve_in, orig_full_text = server._retrieve_sources, server._retrieve_sources_in, server._with_full_text

    def envelope(body: Any, route: str) -> dict[str, Any]:
        _CTX.state = _CTX.last = None
        terms = None
        if isinstance(body, dict) and isinstance(body.get("benchmark"), dict) and FIELD in body["benchmark"]:
            if route != "classic":
                raise ValueError("retrieval_terms belongs to the classic route only.")
            inner = dict(body["benchmark"])
            terms = validate_terms(inner.pop(FIELD))
            body = {**body, "benchmark": inner}
        env = orig_envelope(body, route)
        if terms:
            query = " ".join(terms)
            _CTX.state = {"question": str(body.get("question") or "").strip(), "query": query, "sha": sha256_text(query),
                          "terms_n": len(terms), "words": len(query.split())}
        return env

    def _take(question: str) -> Any:
        """The condensed query of THIS request, once; only when the question is the one the request carried."""
        state = getattr(_CTX, "state", None)
        if state and (question or "").strip() == state["question"]:
            _CTX.state, _CTX.last = None, state
            return state
        return None

    def retrieve(question: str, *args: Any, **kwargs: Any) -> Any:
        state = _take(question)
        return orig_retrieve(state["query"] if state else question, *args, **kwargs)

    def retrieve_in(question: str, ids: Any, *args: Any, **kwargs: Any) -> Any:
        state = _take(question)
        return orig_retrieve_in(state["query"] if state else question, ids, *args, **kwargs)

    def full_text(rows: Any, asked: str) -> Any:
        """The passages are chosen with the original question, as in the product, when the search ran on the condensed query."""
        last = getattr(_CTX, "last", None)
        if last and (asked or "").strip() == last["query"]:
            asked = last["question"]
        return orig_full_text(rows, asked)

    def corpus_report(cell: str, manifest: Any = None) -> dict[str, Any]:
        out = orig_report(cell, manifest)
        last = getattr(_CTX, "last", None)
        if last:
            out = dict(out, retrieval=dict(keyword_condensing=True, query_sha256=last["sha"], terms_n=last["terms_n"], query_words=last["words"]))
        return out

    ob.envelope, ob.corpus_report = envelope, corpus_report
    server._retrieve_sources, server._retrieve_sources_in, server._with_full_text = retrieve, retrieve_in, full_text
    server._rig_condense_installed = True
    return {"installed": True, "again": False}
