# Last updated: 2026-12-21 09:23 UTC · Claude (Sonnet 5.5, advisory) · D62: source_numbers, cited_numbers, marker_count, link_count (the sheet's judge columns) · earlier 2026-12-20 19:46 UTC · Claude (Sonnet 5.5, advisory) · D50: answer offsets from the adapters, links already in the text get no second marker · earlier 2026-12-20 16:30 UTC · Claude (Sonnet 5.5, advisory) · NEW (D50, Lior: "normalize the citation retrieval for the model APIs"): one step between what each vendor's API returns as citations and what the judge and the code recipes read
"""Citation view: the answer as the judge and the code recipes read it.

The three vendors hand back citations in three different ways:
  * Google and OpenAI: structured spans ("url_citation": a start and an end index in the answer text, a url, a title). The text itself holds no marker.
  * Anthropic: structured citations on a text block when the API sends them (the dynamic-filtering search tool sent none in the first smoke
    test, so there the only citations are the links the model wrote itself).
  * MeatCODE cells: the answer already carries its own [n] markers.
The recipes (ST-B4, QL-S1) and the judge prompts read only the TEXT. This module turns the structured citations into the form the text
already uses for the MeatCODE cells: a marker [n] at the end of the cited span, where n is the 1-based position of the source in the record's
source list (the numbering score_run.source_views already gives the recipes). Nothing stored changes: the view is computed from the stored
record at score time; taking the markers out gives back the stored text exactly.

What it does NOT do: it never invents a citation. A source the model retrieved but did not cite gets no marker. An answer whose API sent no
citations and whose text holds none stays without any; report() says so (form "none").

Run the tests:  python3 benchmark/tests/test_cite_view.py
"""
from __future__ import annotations

import re
from typing import Any

from . import recipes

MAX_CLAIM = 600     # the adapters keep at most this many characters of a cited span (claim_text); the indices still give the true length


def assign_offsets(blocks: list[tuple[int, int, str]], last_pos: int, citations: list[Any]) -> None:
    """Called by the adapters while they parse an answer. `blocks` = [(position in the response, the key a citation names in block_index, the block's
    text)] in order; the answer is the text of the blocks after `last_pos` (the last search), in order. Sets answer_start and answer_end of each
    citation (characters of the answer text) from its start_index and end_index inside its block, which the adapters give in characters (Google's
    bytes are converted; Anthropic cites the whole block, so its span is 0 to the block's length, and an empty block puts its citation at the end of
    the text before it). A citation whose block is not in the answer gets -2 in both."""
    base: dict[int, int] = {}
    acc = 0
    for pos, key, text in blocks:
        if pos > last_pos:
            base[key] = acc
            acc += len(text)
    for c in citations:
        if c.block_index not in base:
            c.answer_start, c.answer_end = -2, -2
        elif 0 <= c.start_index <= c.end_index:
            c.answer_start, c.answer_end = base[c.block_index] + c.start_index, base[c.block_index] + c.end_index


def _sources_by_url(rec: dict[str, Any]) -> dict[str, int]:
    """normalised url -> 1-based position in the record's source list (the id score_run.source_views gives it); first one wins."""
    out: dict[str, int] = {}
    for i, s in enumerate(rec.get("sources") or []):
        key = recipes._norm_url(str((s or {}).get("url") or ""))
        if key and key not in out:
            out[key] = i + 1
    return out


def _groups(citations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The citations grouped by the span they belong to (several urls can back one span), in the order the vendor gave them."""
    order: list[tuple] = []
    by: dict[tuple, dict[str, Any]] = {}
    for c in citations:
        if not isinstance(c, dict):
            continue
        key = (c.get("block_index", -1), c.get("start_index", -1), c.get("end_index", -1), c.get("claim_text") or "",
               c.get("answer_start", -1), c.get("answer_end", -1))
        if key not in by:
            by[key] = {"claim": str(c.get("claim_text") or ""), "start": int(c.get("start_index", -1)), "end": int(c.get("end_index", -1)),
                       "a_start": int(c.get("answer_start", -1)), "a_end": int(c.get("answer_end", -1)), "urls": []}
            order.append(key)
        url = str(c.get("url") or "")
        if url and url not in [u for u, _ in by[key]["urls"]]:
            by[key]["urls"].append((url, str(c.get("title") or "")))
    return [by[k] for k in order]


def _place(text: str, groups: list[dict[str, Any]]) -> tuple[list[tuple[int, int, dict[str, Any]]], int]:
    """-> ([(start, end position in the answer text, group)], number of groups whose span is not in the answer text).
    A span is found by its text (claim_text), searched forward from the last one found; the true length comes from the indices when the stored
    text was cut at MAX_CLAIM."""
    placed: list[tuple[int, int, dict[str, Any]]] = []
    missing, cursor = 0, 0
    for g in groups:
        claim = g["claim"]
        a0, a1 = g["a_start"], g["a_end"]
        if a1 == -2:
            missing += 1                   # the adapter says the span is not in the answer
            continue
        if 0 <= a0 <= a1 <= len(text) and text[a0:a1][:len(claim)] == claim[:len(text[a0:a1])]:
            placed.append((a0, a1, g))     # exact: the adapter wrote where the span is (an empty block's citation ends the text before it)
            continue
        if not claim:
            missing += 1
            continue
        pos = text.find(claim, cursor)
        if pos < 0:
            pos = text.find(claim)
        if pos < 0:
            missing += 1               # the span is not in the answer: narration written before the last search, or a block that was cut
            continue
        span = g["end"] - g["start"]
        end = pos + (span if g["start"] >= 0 and span > len(claim) else len(claim))
        placed.append((pos, min(end, len(text)), g))
        cursor = pos + 1
    return placed, missing


def _inside_word(text: str, pos: int) -> bool:
    """True when a cut at `pos` falls between two letters or digits: a span boundary there means the offsets are not in characters."""
    return 0 < pos < len(text) and text[pos - 1].isalnum() and text[pos].isalnum()


def marked(rec: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """-> (the answer text with [n] markers, the report). The text is returned unchanged for a MeatCODE cell, a record with no structured
    citation, and a span the text cannot place."""
    text = str(rec.get("answer_text") or "")
    citations = rec.get("citations") or []
    inline = len(recipes.citations_in(text))
    rep: dict[str, Any] = {"structured": len(citations), "spans": 0, "markers": 0, "link_form": 0, "not_in_answer": 0, "mid_word_cuts": 0, "in_text": 0, "inline": inline,
                           "retrieved": len(rec.get("sources") or []), "cited_sources": 0, "form": "none", "notes": []}
    if rec.get("arm") == "meatcode" or not citations or not text:
        rep["form"] = "inline" if inline else "none"
        if rec.get("arm") != "meatcode" and not citations and not inline:
            rep["notes"].append("no citation at all: the vendor's API sent none and the answer text holds none; ST-B4 and QL-S1 will find none")
        return text, rep
    ids = _sources_by_url(rec)
    groups = _groups(citations)
    rep["spans"] = len(groups)
    placed, rep["not_in_answer"] = _place(text, groups)
    at: dict[int, list[tuple[str, str]]] = {}
    cited: set[str] = set()
    inside = 0
    for start, end, g in placed:
        inside += _inside_word(text, start) or _inside_word(text, end)
        linked = {m[4:] for m in recipes.citations_in(text[start:end]) if m.startswith("url:")}      # OpenAI's cited span IS the link the model wrote
        for url, title in g["urls"]:
            cited.add(recipes._norm_url(url))
            if recipes._norm_url(url) in linked:
                rep["in_text"] += 1                 # the text already carries this citation as a link: no second marker
                continue
            at.setdefault(end, []).append((url, title))
    rep["cited_sources"] = len(cited)
    rep["mid_word_cuts"] = inside
    if len(placed) >= 3 and inside * 4 > len(placed):
        rep["notes"].append("%d of %d cited spans begin or end inside a word: the vendor's offsets are probably not characters of the stored text (bytes? "
                            "UTF-16?); the markers may sit in the wrong place" % (inside, len(placed)))
    out = text
    for end in sorted(at, reverse=True):
        nums, links, seen = [], [], set()
        for url, title in at[end]:
            n = ids.get(recipes._norm_url(url))
            if n is not None:
                if n not in seen:
                    seen.add(n)
                    nums.append(n)
            else:
                links.append("[%s](%s)" % ((title or url).replace("]", ")").replace("[", "("), url))
        mark = ""
        if nums:
            mark += "[%s]" % ", ".join(str(n) for n in sorted(nums))
        if links:
            mark += ("" if not mark else " ") + " ".join(links)
        if not mark:
            continue
        ins = end
        while ins > 0 and out[ins - 1].isspace():
            ins -= 1
        tail = out[ins:ins + 1]
        out = out[:ins] + " " + mark + (" " if tail and tail[0].isalnum() else "") + out[ins:]
        rep["markers"] += 1 if nums else 0
        rep["link_form"] += 1 if links else 0
    rep["form"] = ("both" if inline else "structured") if (rep["markers"] or rep["link_form"]) else ("inline" if inline else "none")
    if (rep["markers"] or rep["link_form"]) and any(not m.startswith("url:") for m in recipes.citations_in(text)):
        rep["notes"].append("the answer holds [n] markers of its own as well as the vendor's: a number the model wrote itself may not match the source list")
    if rep["not_in_answer"]:
        rep["notes"].append("%d cited span(s) are not in the answer text (narration before the last search): no marker" % rep["not_in_answer"])
    return out, rep


def marked_text(rec: dict[str, Any]) -> str:
    """The answer text the judge and the code recipes should read (callers cut the MODEL NOTE off this with model_note.body)."""
    return marked(rec)[0]


def report(rec: dict[str, Any]) -> dict[str, Any]:
    return marked(rec)[1]


def apply(rec: dict[str, Any]) -> dict[str, Any]:
    """A shallow copy of the record whose answer_text is the marked text: a drop-in for code that reads rec["answer_text"]. Never write it back."""
    out = dict(rec)
    out["answer_text"] = marked_text(rec)
    return out



def source_numbers(rec: dict[str, Any]) -> list[str]:
    """D62: the number each source of the record carries in the text the judge reads, in the record's source order. A MeatCODE answer cites its own
    source ids (`settings.source_ids_in_order`, for example [101]); a model's sources are numbered 1.. in the order the vendor returned them. This is
    the numbering score_run.source_views gives the recipes (a test keeps the two equal): the sheet prints it beside each source, so a [n] marker in
    the answer can be matched by eye."""
    rows = rec.get("sources") or []
    ids = (rec.get("settings") or {}).get("source_ids_in_order")
    use = ids if isinstance(ids, list) and len(ids) == len(rows) else [i + 1 for i in range(len(rows))]
    return [str(u) for u in use]


def cited_numbers(text: str, numbers: list[str]) -> list[str]:
    """D62: which of the source numbers carry at least one [n] marker in `text` (the marked answer), in source order."""
    found = {m for m in recipes.citations_in(text) if not m.startswith("url:")}
    return [n for n in numbers if n in found]


def marker_count(text: str) -> int:
    """D62: how many [n] / [n, m] markers `text` holds (a marker with two numbers counts once)."""
    return len(recipes._NUM_CITE.findall(text or ""))


def link_count(text: str) -> int:
    """D62: how many links `text` carries (a markdown link or a bare address). An OpenAI answer cites by the links the model wrote itself, so the judge reads
    NO [n] marker in it: the sheet says "links, no [n]" instead of a blank."""
    return sum(1 for m in recipes.citations_in(text or "") if m.startswith("url:"))
