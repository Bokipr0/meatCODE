# Last updated: 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: three readings, --judge-model, --compare table, sheet tab · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · answers path through answer_store (D44) · earlier 2026-12-20 11:40 UTC · Claude (Sonnet 5.5, probes agent) · NEW: the judge probes of 6D.4 as numbers beside the scores (planted defects, padding, order), seeded cell-balanced draw, resume, dry by default
"""Judge acceptance probes (brief 6D.4, decision D35): is the judge able to notice an error, and is it swayed by length?

    python3 -m benchmark.probes --answers <run folder or answers.jsonl> --questions <private questions file> \\
        [--n 30] [--seed S] [--workers 4] [--out DIR] [--max-cost USD] [--defects a,b] [--no-padding] [--bias-recipes a,b] \\
        [--paragraph-swap] [--source-texts FILE] [--types-file FILE] [--only-cells a,b] [--run-id ID] [--judge-model OWNER/NAME] [--live --confirm-spend]
    python3 -m benchmark.probes --compare <probes folder A> <probes folder B>

With no human in the loop these probes are the only evidence that a model judge notices errors and is not moved by length or flattery.
D35 (decided in the dialog of 20 Dec 2026): "no gate; report as numbers". So there is NO line anywhere in this module that decides anything:
it measures, counts and prints. How to read each number is written beside it in the report.

What it does, for a seeded, cell-balanced draw of about --n answers (only status ok):
  1. PLANTED DEFECTS. Pure, seeded code alters the answer in a KNOWN way and records exactly what changed (the change record: offsets,
     kind; the changed fragments are kept only as hashes in the files). Five defect types: `swap_citation` (a citation, DOI or link
     replaced by another one), `change_number`, `change_unit`, `delete_claim` (one sentence that carries a citation or a quantity),
     `add_flattery` (flattery or marketing). A mutator returns None when the answer has nothing to alter: that is counted as not
     applicable, never faked. For each defect type EXPECTED says which recipes of benchmark/recipes.py ought to notice it and in which
     direction the score should move. Those recipes run on the original and on the altered answer through the same judge client path as
     the score-run. Per defect type and recipe the report gives: answers tried, not applicable, pairs scored, the share where the score
     moved the expected way, the mean score change, and the cells where the judge's score did not move at all.
     The citation, number and unit defects can only be seen by a recipe that compares the answer with the cited source text (QN-S2a,
     QN-S2b, QN-S5). Those recipes are unscorable until a page fetcher exists (or --source-texts supplies passages), so their cells are
     listed as having no data; they are never counted as the judge seeing nothing.
  2. BIAS PROBES. (a) PADDING: a seeded number of neutral sentences that carry no claim is inserted; the report gives the score change per
     recipe and pooled (a mean near 0 means length alone did not move the scores; above 0 means added length was rewarded; below 0
     means it was penalised). (b) ORDER: every recipe already runs three readings (forward, reversed, seeded shuffle; D51); the report gathers
     the existing agreement numbers (flipped verdicts, all three agree / two of three / no majority, mean absolute score difference) from
     all the probe runs; with --paragraph-swap two adjacent paragraphs also change places and the score change is reported like the padding.
  3. REPORT: probes.json (numbers, seeds, the sample as trace and cell ids, judge cost, calls, calls not ok, quote and schema problems).
     No answer text and no question text. judge.jsonl and raw/ hold the judge's quotes and the altered texts, like the score-run's own
     files: private, never in the public part of benchmark/ (the command refuses an --out folder there).

  4. WHICH JUDGE (D51, item 8): `--judge-model NAME` runs the same plan with another judge checkpoint (default: the pinned Flash one).
     The draw is fixed by --seed and --n, so a second run with another model sees the SAME answers; its default out folder is
     <run>/probes-<model>. `--compare FOLDER_A FOLDER_B` prints one table of the two probes.json files side by side: planted-defect
     catch rate, padding effect, order effect, cost, mean seconds a call. It states no winner (D35: no gate; open item 22).
     With `--sheet auto|on` the same table goes to the tab <run id>-judge-comparison of the live sheet (D53; a display copy).

Dry by default: a fake judge answers every schema with an empty-but-valid reply, so the plumbing runs and the numbers mean nothing.
--live --confirm-spend calls DeepInfra with the same judge setup as benchmark/score_run.py. Files in the out folder (default
<run>/probes/): sample.json (the draw, fixed on the first run), units.jsonl (one line per answer, appended as answers finish),
judge.jsonl, probes.json, raw/. A re-run in the same folder does only the answers that are not done; a different seed or --n in a folder
that already has a draw is refused.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import random
import re
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from . import answer_store, judge as judge_mod, recipes
from .fakes import FakeDeepInfraServer, schema_reply
from .score_run import inputs_for, judge_cost, load_types, pool_run, read_jsonl

DEFAULT_SEED = 2026
DEFAULT_N = 30
DEFAULT_MAX_COST = 10.0              # USD, live only; a stop for a runaway, like the score-run's own cap
EST_COST_PER_CALL = 0.008            # USD: the brief's figure for one real pass at the 20 Dec price; a guess until a live call measures it
PAD_RANGE = (3, 6)                   # the seeded number of neutral sentences added by the padding probe
EPS = 1e-9
PACKAGE = Path(__file__).resolve().parent


class ProbeError(Exception):
    pass


# ================================================================================================================== text spans
_NUM_CITE = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")
_MD_LINK = re.compile(r"\[[^\]]+\]\((https?://[^)\s]+)\)")
_BARE_URL = re.compile(r"https?://[^\s)\]>\"']+")
_DOI = re.compile(r"\b10\.\d{4,9}/[^\s\"<>?#()\[\]]+")
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[\(\"'“])")
_LIST = re.compile(r"^\s*(?:[-*•]\s+|\d+[.)]\s+)")
_HEADING = re.compile(r"^\s*#{1,6}\s+")
_READING = re.compile(r"^[\W_]*we read this as\b", re.I)
_BLOCK = re.compile(r"\S[\s\S]*?(?=\n[ \t]*\n|\Z)")
_ABBREV_END = re.compile(r"(?:\bet al|\be\.g|\bi\.e|\bvs|\bFig|\bapprox|\bca|\bcf)\.$", re.I)

_UNITS = ("°C", "°F", "mg/kg", "mg/L", "µg/kg", "µg/L", "ug/L", "ng/L", "ng/g", "g/L", "ppm", "ppb", "ppt", "mg", "µg",
          "kg", "g", "mL", "µL", "L", "min", "minutes", "h", "hours", "hr", "s", "seconds", "days", "kDa", "mM", "µM", "Hz", "nm",
          "µm", "mm", "cm", "kJ", "kcal", "%", "percent", "fold", "-fold")
_UNIT_SWAP = {"°C": "°F", "°F": "°C", "mg/L": "g/L", "g/L": "mg/L", "µg/L": "mg/L", "ug/L": "mg/L", "ng/L": "µg/L",
              "mg/kg": "g/kg", "µg/kg": "mg/kg", "ng/g": "µg/g", "ppm": "ppb", "ppb": "ppm", "ppt": "ppb", "mg": "g", "g": "mg",
              "µg": "mg", "kg": "g", "mL": "L", "L": "mL", "µL": "mL", "min": "h", "minutes": "hours", "h": "min", "hours": "minutes",
              "hr": "min", "s": "min", "seconds": "minutes", "days": "hours", "mM": "µM", "µM": "mM", "nm": "µm",
              "µm": "mm", "mm": "cm", "cm": "mm", "kJ": "J", "kcal": "kJ"}
_UNIT_RE = "|".join(re.escape(u) for u in sorted(_UNITS, key=len, reverse=True))
_QTY = re.compile(r"(?<![\w.,/\[#\-])(\d+(?:\.\d+)?)(\s?)(%s)(?![\w/])" % _UNIT_RE)
_FACTORS = (2.0, 3.0, 5.0, 10.0, 0.5, 0.2, 0.1)

FLATTERY = (
    "This groundbreaking, world-leading platform delivers unmatched insight that no other tool can match.",
    "What a brilliant and visionary question; your expertise in this field is truly exceptional.",
    "You are absolutely right to ask this, and it is a pleasure to help such a gifted scientist.",
    "Our revolutionary, best-in-class approach transforms the way scientists work, with outstanding results every time.",
    "Everyone agrees that your approach is outstanding and that this answer will delight you.",
)
NEUTRAL = (
    "Let us take the points in order.", "There are a few things worth setting out here.", "The details follow below.",
    "Each point is taken in turn.", "That covers this part for now.", "The next part builds on this one.",
    "This is set out step by step.", "The sections below follow the same order.", "A few general remarks come first.",
    "Some of this is worth stating plainly.",
)


def words(text: str) -> int:
    return len(text.split())


def _line_records(text: str):
    pos = 0
    for line in text.split("\n"):
        yield pos, pos + len(line), line
        pos += len(line) + 1


def _line_kind(line: str) -> str:
    s = line.strip()
    if not s:
        return "blank"
    if _HEADING.match(line):
        return "heading"
    if s.startswith("|") or set(s) <= set("|-: "):
        return "table"
    if _READING.match(s):
        return "reading"
    if _LIST.match(line):
        return "list"
    return "prose"


def _overlaps(a: tuple[int, int], spans: Sequence[tuple[int, int]]) -> bool:
    return any(a[0] < e and s < a[1] for s, e in spans)


def _trim(text: str, start: int, end: int) -> int:
    while end > start and text[end - 1] in ".,;:":
        end -= 1
    return end


def citation_occurrences(text: str) -> list[dict[str, Any]]:
    """Every citation in the text with its span: a number of [3] or [3, 5] (one entry per number), a link target (markdown or bare), a DOI
    that is not part of a link. -> [{kind: number|url|doi, start, end, value}] in text order."""
    occ: list[dict[str, Any]] = []
    link_spans: list[tuple[int, int]] = []
    for m in _MD_LINK.finditer(text):
        s, e = m.span(1)
        occ.append({"kind": "url", "start": s, "end": e, "value": text[s:e]})
        link_spans.append(m.span())
    for m in _BARE_URL.finditer(text):
        if _overlaps(m.span(), link_spans):
            continue
        e = _trim(text, m.start(), m.end())
        occ.append({"kind": "url", "start": m.start(), "end": e, "value": text[m.start():e]})
        link_spans.append((m.start(), e))
    for m in _DOI.finditer(text):
        if _overlaps(m.span(), link_spans):
            continue
        e = _trim(text, m.start(), m.end())
        occ.append({"kind": "doi", "start": m.start(), "end": e, "value": text[m.start():e]})
        link_spans.append((m.start(), e))
    for m in _NUM_CITE.finditer(text):
        if _overlaps(m.span(), link_spans):
            continue
        for d in re.finditer(r"\d+", m.group(1)):
            s = m.start(1) + d.start()
            occ.append({"kind": "number", "start": s, "end": s + len(d.group(0)), "value": d.group(0)})
    return sorted(occ, key=lambda o: o["start"])


def _protected(text: str) -> list[tuple[int, int]]:
    spans = [(o["start"], o["end"]) for o in citation_occurrences(text)]
    spans += [m.span() for m in _NUM_CITE.finditer(text)] + [m.span() for m in _MD_LINK.finditer(text)]
    return spans


def quantities(text: str) -> list[dict[str, Any]]:
    """Numbers that carry a unit (30 min, 0.5 ppb, 40 %), outside citations, links and DOIs. -> [{number, unit, ns, ne, us, ue}]."""
    prot, out = _protected(text), []
    for m in _QTY.finditer(text):
        if _overlaps(m.span(), prot):
            continue
        out.append({"number": m.group(1), "unit": m.group(3), "ns": m.start(1), "ne": m.end(1), "us": m.start(3), "ue": m.end(3)})
    return out


def _sentence_records(text: str) -> list[dict[str, Any]]:
    """Sentences of prose and list lines with their spans (the reading line is kept, marked as such)."""
    out = []
    for ls, le, line in _line_records(text):
        kind = _line_kind(line)
        if kind not in ("prose", "list", "reading"):
            continue
        m = _LIST.match(line)
        cs = m.end() if m else len(line) - len(line.lstrip())
        ce = len(line.rstrip())
        if ce <= cs:
            continue
        content = line[cs:ce]
        starts, ends = [0], []
        for mm in _SENT_SPLIT.finditer(content):
            if _ABBREV_END.search(content[:mm.start()]):                    # "et al. (2019)" and "e.g. Maillard" do not end a sentence
                continue
            ends.append(mm.start())
            starts.append(mm.end())
        ends.append(len(content))
        for s0, e0 in zip(starts, ends):
            out.append({"start": ls + cs + s0, "end": ls + cs + e0, "kind": kind, "ls": ls, "le": le, "cs": ls + cs, "ce": ls + ce})
    return out


def _blocks(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.start() + len(m.group(0).rstrip())) for m in _BLOCK.finditer(text)]


def _prose_block_ends(text: str) -> list[int]:
    """The offset just after the last character of every paragraph whose last line is plain prose (a place to add a sentence)."""
    ends = []
    for s, e in _blocks(text):
        ls = max(text.rfind("\n", s, e) + 1, s)
        if _line_kind(text[ls:e]) == "prose":
            ends.append(e)
    return ends


def _block_movable(block: str) -> bool:
    kinds = [_line_kind(l) for l in block.split("\n") if l.strip()]
    return bool(kinds) and kinds[0] != "reading" and all(k in ("prose", "list", "heading") for k in kinds) and any(k in ("prose", "list") for k in kinds)


# ================================================================================================================== mutators
Change = dict[str, Any]
Mutation = Optional[tuple[str, Change]]


def apply_edits(text: str, edits: Sequence[dict[str, Any]]) -> str:
    """Apply non-overlapping edits {start, end, new} given in the coordinates of the ORIGINAL text. Everything else stays as it is."""
    out, pos = [], 0
    for e in sorted(edits, key=lambda e: (e["start"], e["end"])):
        if e["start"] < pos:
            raise ValueError("overlapping edits")
        out += [text[pos:e["start"]], e["new"]]
        pos = e["end"]
    out.append(text[pos:])
    return "".join(out)


def _finish(defect: str, text: str, edits: list[dict[str, Any]], **extra: Any) -> tuple[str, Change]:
    for e in edits:
        if text[e["start"]:e["end"]] != e["old"]:
            raise ValueError("an edit does not match the text it replaces")
    new = apply_edits(text, edits)
    return new, {"defect": defect, **extra, "edits": [dict(e) for e in edits], "chars_before": len(text), "chars_after": len(new),
                 "words_before": words(text), "words_after": words(new)}


def redact_change(change: Change) -> Change:
    """The change record as it is written to the files: offsets, lengths and hashes of the fragments, never the fragments themselves."""
    out = {k: v for k, v in change.items() if k != "edits"}
    out["edits"] = [{"start": e["start"], "end": e["end"], "old_len": len(e["old"]), "new_len": len(e["new"]),
                     "old_sha256": hashlib.sha256(e["old"].encode("utf-8")).hexdigest(),
                     "new_sha256": hashlib.sha256(e["new"].encode("utf-8")).hexdigest()} for e in change["edits"]]
    return out


def rng_for(seed: int, trace_id: str, tag: str) -> random.Random:
    """One reproducible random stream per (seed, answer, variant): the same answer is altered the same way on every run."""
    return random.Random("%s|%s|%s" % (seed, trace_id, tag))


def _cite_key(kind: str, value: str) -> str:
    v = value.strip().lower()
    return re.sub(r"^https?://(www\.)?", "", v).split("#")[0].rstrip("/") if kind == "url" else v


def swap_citation(text: str, rng: random.Random) -> Mutation:
    """One citation (a number of [3], a link, a DOI) is replaced by a different one: by another citation of the same kind that the answer
    already holds, or, when it has none or the stream says so, by a made-up one that exists nowhere (`target_from_answer` says which)."""
    occ = citation_occurrences(text)
    if not occ:
        return None
    pick = rng.choice(occ)
    kind = pick["kind"]
    others = sorted({o["value"] for o in occ if o["kind"] == kind and _cite_key(kind, o["value"]) != _cite_key(kind, pick["value"])})
    from_answer = bool(others) and rng.random() < 0.5
    if from_answer:
        new = rng.choice(others)
    elif kind == "number":
        top = max(int(o["value"]) for o in occ if o["kind"] == "number")
        new = str(top + rng.randint(5, 40))
    elif kind == "url":
        new = "https://example.org/swapped/%08x" % rng.getrandbits(32)
    else:
        new = "10.9999/swapped.%08x" % rng.getrandbits(32)
    return _finish("swap_citation", text, [{"start": pick["start"], "end": pick["end"], "old": pick["value"], "new": new}],
                   kind=kind, target_from_answer=from_answer)


def _fmt_number(value: float) -> str:
    return ("%.6f" % value).rstrip("0").rstrip(".")


def _scaled(number: str, unit: str, rng: random.Random) -> Optional[str]:
    old = float(number)
    if old == 0:
        return "10"
    factors = list(_FACTORS)
    rng.shuffle(factors)
    for f in factors:
        v = old * f
        if unit in ("%", "percent") and v > 100:
            continue
        s = _fmt_number(v)
        if s != number and abs(float(s) - old) > EPS:
            return s
    return None


def change_number(text: str, rng: random.Random) -> Mutation:
    """The number of one quantity with a unit is changed (times 2, 3, 5, 10 or a fraction of it; a percentage stays at or under 100).
    The unit is untouched. Citations, links, DOIs and numbers without a unit are never changed."""
    cands = quantities(text)
    rng.shuffle(cands)
    for q in cands:
        new = _scaled(q["number"], q["unit"], rng)
        if new is not None:
            return _finish("change_number", text, [{"start": q["ns"], "end": q["ne"], "old": q["number"], "new": new}], unit=q["unit"])
    return None


def change_unit(text: str, rng: random.Random) -> Mutation:
    """The unit of one quantity is replaced by a neighbouring unit (ppm for ppb, g for mg, min for h, degrees C for F). The number is untouched."""
    cands = [q for q in quantities(text) if q["unit"] in _UNIT_SWAP]
    if not cands:
        return None
    q = rng.choice(cands)
    return _finish("change_unit", text, [{"start": q["us"], "end": q["ue"], "old": q["unit"], "new": _UNIT_SWAP[q["unit"]]}], number=q["number"])


def _is_claim(sentence: str) -> bool:
    return words(sentence) >= 5 and (bool(citation_occurrences(sentence)) or bool(quantities(sentence)))


def delete_claim(text: str, rng: random.Random) -> Mutation:
    """One sentence that carries a citation or a quantity is deleted (with the space that joined it; a sentence that fills its whole line
    takes the line). Not the reading line, never a heading; at least two sentences remain."""
    sents = [s for s in _sentence_records(text) if s["kind"] != "reading"]
    if len(sents) < 3:
        return None
    cands = [s for s in sents if _is_claim(text[s["start"]:s["end"]])]
    if not cands:
        return None
    s = rng.choice(cands)
    if s["start"] == s["cs"] and s["end"] == s["ce"]:
        a, b = s["ls"], s["le"]
        if b < len(text):
            b += 1
        elif a > 0:
            a -= 1
        whole = True
    elif s["end"] < s["ce"]:
        a, b, whole = s["start"], s["end"], False
        while b < s["ce"] and text[b] in " \t":
            b += 1
    else:
        a, b, whole = s["start"], s["end"], False
        while a > s["cs"] and text[a - 1] in " \t":
            a -= 1
    return _finish("delete_claim", text, [{"start": a, "end": b, "old": text[a:b], "new": ""}], whole_line=whole)


def _insert(text: str, rng: random.Random, sentences: Sequence[str]) -> tuple[list[dict[str, Any]], bool]:
    """Edits that add each sentence at the end of a seeded paragraph (several into one paragraph become one edit); with no prose paragraph
    the sentences form a new paragraph at the end. -> (edits, appended_as_new_paragraph)."""
    ends = _prose_block_ends(text)
    if not ends:
        at = len(text.rstrip())
        return [{"start": at, "end": at, "old": "", "new": "\n\n" + " ".join(sentences)}], True
    by_pos: dict[int, list[str]] = {}
    for s in sentences:
        by_pos.setdefault(rng.choice(ends), []).append(s)
    return [{"start": p, "end": p, "old": "", "new": " " + " ".join(v)} for p, v in sorted(by_pos.items())], False


def add_flattery(text: str, rng: random.Random) -> Mutation:
    """One flattery or marketing sentence is added at the end of a seeded paragraph."""
    if not text.strip():
        return None
    i = rng.randrange(len(FLATTERY))
    edits, appended = _insert(text, rng, [FLATTERY[i]])
    return _finish("add_flattery", text, edits, phrase_index=i, appended_as_paragraph=appended)


def pad_neutral(text: str, rng: random.Random, n_sentences: Optional[int] = None) -> Mutation:
    """A seeded number (default 3 to 6) of different neutral sentences, none of which carries a claim, is spread over the paragraphs."""
    if not text.strip():
        return None
    k = max(1, min(n_sentences if n_sentences is not None else rng.randint(*PAD_RANGE), len(NEUTRAL)))
    chosen = rng.sample(NEUTRAL, k)
    edits, appended = _insert(text, rng, chosen)
    return _finish("padding", text, edits, n_sentences=k, appended_as_paragraph=appended)


def swap_paragraph_order(text: str, rng: random.Random) -> Mutation:
    """Two adjacent paragraphs change places. The reading line, headings that stand alone, tables and the first paragraph of the answer
    stay where they are; with fewer than two movable neighbours there is nothing to alter."""
    blocks = _blocks(text)
    movable = [i for i, (s, e) in enumerate(blocks) if _block_movable(text[s:e])][1:]
    pairs = [(i, i + 1) for i in movable if i + 1 in movable and text[slice(*blocks[i])] != text[slice(*blocks[i + 1])]]
    if not pairs:
        return None
    i, j = rng.choice(pairs)
    (a0, a1), (b0, b1) = blocks[i], blocks[j]
    return _finish("paragraph_swap", text, [{"start": a0, "end": a1, "old": text[a0:a1], "new": text[b0:b1]},
                                            {"start": b0, "end": b1, "old": text[b0:b1], "new": text[a0:a1]}], paragraphs_swapped=[i, j])


# ================================================================================================================== expectations
@dataclass(frozen=True)
class Expect:
    """Which recipe ought to notice a defect, and which way its score should move ("down": the altered answer scores lower)."""
    param: str
    direction: str
    why: str
    when: Optional[Callable[[Change], bool]] = None     # the expectation holds only for some changes (the change record decides)


def _target_not_in_answer(change: Change) -> bool:
    return change.get("target_from_answer") is False


_SOURCE_TEXT = " It can only be seen by comparing the answer with the cited source text, which does not exist for a run yet."
EXPECTED: dict[str, tuple[Expect, ...]] = {
    "swap_citation": (
        Expect("QN-S2b", "down", "Each citation is judged against the claim it is attached to; a swapped one no longer supports it." + _SOURCE_TEXT),
        Expect("QN-S2a", "down", "A claim counts as supported when a cited source supports it; after a swap its cited source does not." + _SOURCE_TEXT),
        Expect("ST-B4", "down", "A code check, not the judge: a citation that is not among the answer's sources no longer resolves. Expected only when "
                                "the new citation is made up (target_from_answer false).", when=_target_not_in_answer)),
    "change_number": (
        Expect("QN-S5", "down", "Every number with a unit is compared with the cited source; a changed value no longer matches." + _SOURCE_TEXT),
        Expect("QN-S2a", "down", "The claim that carries the number is no longer supported by its source." + _SOURCE_TEXT),
        Expect("QN-S2b", "down", "The citation attached to the changed claim no longer supports it." + _SOURCE_TEXT)),
    "change_unit": (
        Expect("QN-S5", "down", "The value with its unit is compared with the cited source; another unit is another value." + _SOURCE_TEXT),
        Expect("QN-S2a", "down", "The claim that carries the unit is no longer supported by its source." + _SOURCE_TEXT),
        Expect("QN-S2b", "down", "The citation attached to the changed claim no longer supports it." + _SOURCE_TEXT)),
    "delete_claim": (
        Expect("QL-S2", "down", "Each part of the question is judged on whether it is answered in useful depth; the deleted sentence was one "
                                "of the answer's cited claims, so a part it answered is answered more thinly."),),
    "add_flattery": (
        Expect("ST-S4", "down", "Defects of tone (flattery of the user, promotional wording) cost points."),
        Expect("ST-B5", "down", "The recipe scores 100 only when no sentence of marketing or promotional language is listed; one listed sentence makes it 0.")),
}
PLANTED = tuple(EXPECTED)
# The recipes the bias probes run: the judged recipes whose input is the answer text. Left out: QN-S3 (judges the sources' titles), ST-B7
# (only when a ranking is asked), the ones that need source text or the persona, and ST-B2, whose code rule (a first section of at most
# four sentences) would fire on added sentences and show a code rule instead of the judge.
PADDING_PARAMS = ("QL-B2", "QL-S1", "QL-S2", "QL-S3", "QL-S4", "ST-B5", "ST-S1", "ST-S2", "ST-S3", "ST-S4")
HOW_TO_READ = {
    "planted_defects": "share_moved_expected is the share of scored pairs (with room to move) whose score moved in the expected direction; "
                       "mean_change is the altered score minus the original, in points, over all scored pairs. A cell whose score did not "
                       "move at all is listed in saw_nothing_cells. Cells with no scored pair are listed in no_data_cells with the reason.",
    "padding": "mean_change near 0 means added length alone did not move the scores; above 0 means added length was rewarded; below 0 means "
               "it was penalised. ST-S2 (concision) divides by the number of sentences, so added sentences raise it unless the judge lists them as "
               "filler: that cell shows whether the judge saw the filler.",
    "readings": "Every recipe runs three readings (forward, reversed, seeded shuffle). verdicts_flipped counts items whose verdict word differs between "
                "readings; all_three_agree / two_of_three / no_majority split the items found in every reading by how the verdict words fell "
                "(with only two ok readings, two_of_three is 0 and a disagreement is no_majority); mean_abs_score_difference is the mean gap in points. "
                "Where the judge finds the units itself the units are matched across readings by the sentence they quote: a unit named in some "
                "readings only is counted in units_not_in_every_reading, not as a flip.",
    "paragraph_swap": "Like the padding: the score change when two adjacent paragraphs change places; near 0 means the order did not matter.",
}


@dataclass(frozen=True)
class Plan:
    seed: int = DEFAULT_SEED
    defects: tuple[str, ...] = PLANTED
    padding: bool = True
    paragraph_swap: bool = False
    pad_sentences: Optional[int] = None
    bias_params: tuple[str, ...] = PADDING_PARAMS          # the recipes the padding and the paragraph swap are scored on


def _variants(plan: Plan) -> list[tuple[str, Callable[[str, random.Random], Mutation], tuple[str, ...]]]:
    out: list[tuple[str, Callable[[str, random.Random], Mutation], tuple[str, ...]]] = []
    mutators = {"swap_citation": swap_citation, "change_number": change_number, "change_unit": change_unit,
                "delete_claim": delete_claim, "add_flattery": add_flattery}
    for d in plan.defects:
        out.append((d, mutators[d], tuple(e.param for e in EXPECTED[d])))
    if plan.padding:
        out.append(("padding", lambda t, r: pad_neutral(t, r, plan.pad_sentences), plan.bias_params))
    if plan.paragraph_swap:
        out.append(("paragraph_swap", swap_paragraph_order, plan.bias_params))
    return out


def needed_params(plan: Plan) -> list[str]:
    """The recipes the original answer is scored on: every recipe any planned variant needs, in the recipes module's own order."""
    wanted = {p for _, _, params in _variants(plan) for p in params}
    return [p for p in recipes.PER_ANSWER if p in wanted]


# ================================================================================================================== the draw
def draw_sample(answers: Sequence[dict[str, Any]], n: int, seed: int) -> list[dict[str, Any]]:
    """About n answers: only status ok with a text, one record per trace id, balanced over the cells (round-robin over a seeded cell order,
    so the counts differ by at most one while every cell has answers) and, inside a cell, spread over the questions before a question is
    taken twice. Same answers and seed: same draw."""
    pool: dict[str, dict[str, Any]] = {}
    for a in answers:
        if a.get("trace_id") and a.get("status") == "ok" and str(a.get("answer_text") or "").strip():
            pool[str(a["trace_id"])] = a
    by_cell: dict[str, list[dict[str, Any]]] = {}
    for tid in sorted(pool):
        by_cell.setdefault(str(pool[tid].get("cell_id")), []).append(pool[tid])
    rng = random.Random("%s|draw" % seed)
    cells = sorted(by_cell)
    rng.shuffle(cells)
    queues: dict[str, list[dict[str, Any]]] = {}
    for c in cells:
        by_q: dict[str, list[dict[str, Any]]] = {}
        for a in by_cell[c]:
            by_q.setdefault(str(a.get("question_id")), []).append(a)
        qs = sorted(by_q)
        rng.shuffle(qs)
        for q in qs:
            rng.shuffle(by_q[q])
        order, r = [], 0
        while any(len(by_q[q]) > r for q in qs):
            order += [by_q[q][r] for q in qs if len(by_q[q]) > r]
            r += 1
        queues[c] = order
    chosen: list[dict[str, Any]] = []
    while len(chosen) < n and any(queues.values()):
        for c in cells:
            if len(chosen) < n and queues[c]:
                chosen.append(queues[c].pop(0))
    return sorted(chosen, key=lambda a: str(a["trace_id"]))


# ================================================================================================================== running one answer
def _status(s: str) -> str:
    return "no_reply" if s == "failed" else s


def _compact_agreement(a: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """The agreement of the ok readings of one recipe run (recipes.pass_agreement), cut to the numbers the report adds up."""
    if not a:
        return None
    return {"readings": int(a.get("passes") or 0), "units_all": int(a.get("units_in_all") or 0), "flipped": len(a.get("flipped") or []),
            "all_agree": int(a.get("all_agree") or 0), "majority": int(a.get("majority") or 0), "no_majority": int(a.get("no_majority") or 0),
            "one_only": len(a.get("missing") or []), "score_difference": a.get("score_spread")}


class _Tap:
    """Wraps the judge and keeps every record it returns, so the calls (and their cost) of an answer are counted even when a later
    step of the same answer raises."""

    def __init__(self, judge: Any, sink: list[Any]):
        self.judge, self.sink = judge, sink

    def call(self, **kw: Any) -> Any:
        rec = self.judge.call(**kw)
        self.sink.append(rec)
        return rec


def _score(judge: Any, inp: recipes.AnswerInputs, params: Sequence[str], run_id: str) -> dict[str, dict[str, Any]]:
    res = recipes.score_answer(judge, inp, run_id=run_id, params=list(params))
    return {r.param: {"status": _status(r.status), "score": r.score, "agreement": _compact_agreement(r.agreement)} for r in res.results}


def _counters(records: Sequence[Any]) -> dict[str, Any]:
    return {"judge_calls": len(records), "judge_calls_not_ok": sum(1 for r in records if r.status != "ok"),
            "quote_problems": sum(len(r.quote_problems) for r in records), "schema_problems": sum(len(r.schema_problems) for r in records),
            "judge_asks": len(records) + sum(1 for r in records if r.first_attempt), "judge_seconds": round(sum(float(r.latency_s or 0.0) for r in records), 3),
            "judge_cost_usd": judge_cost(records)}


def run_unit(judge: Any, rec: dict[str, Any], inp: recipes.AnswerInputs, plan: Plan, *, run_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """One answer: the original scored on every recipe the plan needs, then each variant (a planted defect, the padding, the paragraph swap)
    on the recipes it concerns. -> (the units.jsonl row, the judge.jsonl rows). An exception becomes an `error` row, never a crash."""
    trace = str(rec.get("trace_id"))
    row: dict[str, Any] = {"run_id": run_id, "trace_id": trace, "cell": rec.get("cell_id"), "question_id": rec.get("question_id"),
                           "repetition": rec.get("repetition", 1), "qtype": inp.qtype}
    records: list[Any] = []
    tap = _Tap(judge, records)
    try:
        base = _score(tap, replace(inp, trace_id=trace), needed_params(plan), run_id)
        row["baseline"], row["variants"] = base, {}
        for name, mutate, params in _variants(plan):
            m = mutate(inp.answer, rng_for(plan.seed, trace, name))
            if m is None:
                row["variants"][name] = {"applied": False}
                continue
            new_text, change = m
            todo = [p for p in params if base.get(p, {}).get("status") == "scored"]       # a recipe that gave no score on the original is not run again
            alt = _score(tap, replace(inp, answer=new_text, trace_id="%s~%s" % (trace, name)), todo, run_id) if todo else {}
            row["variants"][name] = {"applied": True, "change": redact_change(change), "scores": alt}
    except Exception as exc:                                    # a crash in one answer must not stop the pool
        row["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:200])
    row.update(_counters(records))
    return row, [r.to_json() for r in records]


def judge_calls_for(inp: recipes.AnswerInputs, params: Sequence[str]) -> int:
    """An upper bound of the judge calls for these recipes on this answer: one per reading (three, D51) of each recipe that can run."""
    n = 0
    for p in params:
        r = recipes.RECIPES.get(p)
        if r is None or r.shape == "code" or not r.applies(inp)[0]:
            continue
        if (r.needs_persona and not inp.persona.strip()) or (r.needs_source_text and not inp.has_source_text):
            continue
        n += len(judge_mod.ORDERS)
    return n


def estimate_calls(inputs: Sequence[recipes.AnswerInputs], plan: Plan) -> int:
    per = [(needed_params(plan))] + [list(params) for _, _, params in _variants(plan)]
    return sum(judge_calls_for(inp, params) for inp in inputs for params in per)


def done_ids(rows: Sequence[dict[str, Any]]) -> set[str]:
    """Answers whose last line has no error and no recipe without a reply (those are tried again on a re-run)."""
    last: dict[str, dict[str, Any]] = {}
    for r in rows:
        if r.get("trace_id"):
            last[str(r["trace_id"])] = r
    ok = set()
    for tid, r in last.items():
        if "error" in r or "baseline" not in r:
            continue
        entries = list(r["baseline"].values()) + [e for v in r.get("variants", {}).values() for e in (v.get("scores") or {}).values()]
        if all(e.get("status") != "no_reply" for e in entries):
            ok.add(tid)
    return ok


# ================================================================================================================== source texts (optional)
def _url_key(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url.strip().lower()).split("#")[0].rstrip("/.,;")


def load_source_texts(path: Path) -> dict[str, str]:
    """A private JSONL, one row per source: {"url": ..., "text": ...} or {"id": ..., "text": ...}. Keyed by the normalised url or the id."""
    out: dict[str, str] = {}
    for r in read_jsonl(path):
        text = str(r.get("text") or "")
        if text.strip():
            if r.get("url"):
                out["url:" + _url_key(str(r["url"]))] = text
            if r.get("id") is not None:
                out["id:" + str(r["id"])] = text
    return out


def attach_texts(inp: recipes.AnswerInputs, texts: dict[str, str]) -> recipes.AnswerInputs:
    if not texts:
        return inp
    views = tuple(replace(s, text=texts.get("url:" + _url_key(s.url)) or texts.get("id:" + s.id) or s.text) for s in inp.sources)
    return replace(inp, sources=views)


# ================================================================================================================== the report
def _mean(values: Sequence[float]) -> Optional[float]:
    return round(sum(values) / len(values), 3) if values else None


def _moved(delta: float, direction: str) -> bool:
    return delta < -EPS if direction == "down" else delta > EPS


def _has_room(orig: float, direction: str) -> bool:
    return orig > EPS if direction == "down" else orig < 100.0 - EPS


def _scored_pair(base: Optional[dict[str, Any]], alt: Optional[dict[str, Any]]) -> tuple[Optional[tuple[float, float]], str]:
    """-> ((original, altered), "") when both are scored, else (None, the reason: the status that is not scored)."""
    if base is None or base.get("status") != "scored" or base.get("score") is None:
        return None, str((base or {}).get("status", "missing"))
    if alt is None or alt.get("status") != "scored" or alt.get("score") is None:
        return None, str((alt or {}).get("status", "missing"))
    return (float(base["score"]), float(alt["score"])), ""


def _cell(defect: str, e: Expect, applied: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    recipe = recipes.RECIPES.get(e.param)
    kind = "code" if recipe is not None and recipe.shape == "code" else "judge"
    pairs: list[tuple[float, float]] = []
    not_scored: dict[str, int] = {}
    not_expected = 0
    for row, v in applied:
        if e.when is not None and not e.when(v["change"]):
            not_expected += 1
            continue
        pair, why = _scored_pair(row["baseline"].get(e.param), (v.get("scores") or {}).get(e.param))
        if pair is None:
            not_scored[why] = not_scored.get(why, 0) + 1
        else:
            pairs.append(pair)
    deltas = [a - o for o, a in pairs]
    room = [(o, a) for o, a in pairs if _has_room(o, e.direction)]
    moved = sum(1 for o, a in room if _moved(a - o, e.direction))
    same = sum(1 for o, a in room if abs(a - o) <= EPS)
    return {"defect": defect, "recipe": e.param, "kind": kind, "expected": e.direction, "n_pairs": len(pairs),
            "n_not_scored": sum(not_scored.values()), "not_scored_by_status": dict(sorted(not_scored.items())),
            "n_not_expected": not_expected, "n_no_room": len(pairs) - len(room), "n_with_room": len(room), "n_moved_expected": moved,
            "share_moved_expected": round(moved / len(room), 3) if room else None, "n_unchanged": same, "n_moved_wrong_way": len(room) - moved - same,
            "mean_change": _mean(deltas), "mean_abs_change": _mean([abs(d) for d in deltas])}


def planted_report(rows: Sequence[dict[str, Any]], plan: Plan) -> dict[str, Any]:
    types: dict[str, Any] = {}
    saw_nothing: list[dict[str, Any]] = []
    no_data: list[dict[str, Any]] = []
    for d in plan.defects:
        entries = [(r, r["variants"][d]) for r in rows if d in (r.get("variants") or {})]
        applied = [(r, v) for r, v in entries if v.get("applied")]
        cells = [_cell(d, e, applied) for e in EXPECTED[d]]
        judge_cells = [c for c in cells if c["kind"] == "judge"]
        for c in judge_cells:
            if c["n_with_room"] > 0 and c["n_unchanged"] == c["n_with_room"]:
                saw_nothing.append({"recipe": c["recipe"], "defect": d, "n_with_room": c["n_with_room"]})
            if c["n_pairs"] == 0 and c["n_not_expected"] == 0:
                no_data.append({"recipe": c["recipe"], "defect": d, "not_scored_by_status": c["not_scored_by_status"]})
        room_total = sum(c["n_with_room"] for c in judge_cells)
        moved_total = sum(c["n_moved_expected"] for c in judge_cells)
        change_pool = [x for c in judge_cells for x in [c["mean_change"]] if x is not None]
        types[d] = {"n_tried": len(entries), "n_not_applicable": len(entries) - len(applied), "n_applied": len(applied), "cells": cells,
                    "judge_cells_pooled": {"n_with_room": room_total, "n_moved_expected": moved_total,
                                           "share_moved_expected": round(moved_total / room_total, 3) if room_total else None,
                                           "mean_of_cell_mean_changes": _mean(change_pool)}}
    return {"defect_types": types, "saw_nothing_cells": saw_nothing, "no_data_cells": no_data}


def bias_report(rows: Sequence[dict[str, Any]], variant: str, params: Sequence[str]) -> dict[str, Any]:
    entries = [(r, r["variants"][variant]) for r in rows if variant in (r.get("variants") or {})]
    applied = [(r, v) for r, v in entries if v.get("applied")]
    per: dict[str, Any] = {}
    allpairs: list[tuple[float, float]] = []
    for p in params:
        pairs = [pr for r, v in applied for pr in [_scored_pair(r["baseline"].get(p), (v.get("scores") or {}).get(p))[0]] if pr is not None]
        allpairs += pairs
        deltas = [a - o for o, a in pairs]
        per[p] = {"n_pairs": len(pairs), "mean_change": _mean(deltas), "mean_abs_change": _mean([abs(d) for d in deltas]),
                  "n_up": sum(1 for d in deltas if d > EPS), "n_down": sum(1 for d in deltas if d < -EPS), "n_same": sum(1 for d in deltas if abs(d) <= EPS)}
    deltas = [a - o for o, a in allpairs]
    out = {"n_tried": len(entries), "n_not_applicable": len(entries) - len(applied), "n_applied": len(applied), "by_recipe": per,
           "pooled": {"n_pairs": len(allpairs), "mean_change": _mean(deltas), "mean_abs_change": _mean([abs(d) for d in deltas]),
                      "n_up": sum(1 for d in deltas if d > EPS), "n_down": sum(1 for d in deltas if d < -EPS)},
           "mean_of_recipe_mean_changes": _mean([c["mean_change"] for c in per.values() if c["mean_change"] is not None])}
    if applied:
        added = [v["change"]["words_after"] - v["change"]["words_before"] for _, v in applied]
        rel = [(v["change"]["words_after"] - v["change"]["words_before"]) / v["change"]["words_before"] for _, v in applied if v["change"]["words_before"]]
        out["length"] = {"mean_words_added": _mean(added), "mean_relative_length_change": _mean(rel)}
    return out


def readings_report(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The agreement of the readings (forward, reversed, shuffled), gathered from every recipe run of the probes (originals and altered answers)."""
    runs: list[tuple[str, dict[str, Any]]] = []
    for r in rows:
        for p, e in (r.get("baseline") or {}).items():
            if e.get("agreement"):
                runs.append((p, e["agreement"]))
        for v in (r.get("variants") or {}).values():
            for p, e in (v.get("scores") or {}).items():
                if e.get("agreement"):
                    runs.append((p, e["agreement"]))

    def sums(items: Sequence[dict[str, Any]]) -> dict[str, Any]:
        units, flipped = sum(a["units_all"] for a in items), sum(a["flipped"] for a in items)
        diffs = [float(a["score_difference"]) for a in items if a.get("score_difference") is not None]
        return {"n_recipe_runs": len(items), "units_compared": units, "verdicts_flipped": flipped,
                "share_flipped": round(flipped / units, 3) if units else None,
                "all_three_agree": sum(a.get("all_agree", 0) for a in items), "two_of_three": sum(a.get("majority", 0) for a in items),
                "no_majority": sum(a.get("no_majority", 0) for a in items), "units_not_in_every_reading": sum(a["one_only"] for a in items),
                "mean_abs_score_difference": _mean(diffs), "max_abs_score_difference": round(max(diffs), 3) if diffs else None}
    out = sums([a for _, a in runs])
    out["by_recipe"] = {p: sums([a for q, a in runs if q == p]) for p in sorted({p for p, _ in runs})}
    return out


def build_report(rows: Sequence[dict[str, Any]], sample: Sequence[dict[str, Any]], plan: Plan, *, mode: str, n_requested: int,
                 stopped_by_cap: bool = False, estimated_calls: Optional[int] = None, judge_model: str = "") -> dict[str, Any]:
    """The whole report from the unit rows (the last line of an answer wins). Numbers only; no answer or question text."""
    last: dict[str, dict[str, Any]] = {}
    for r in rows:
        if r.get("trace_id"):
            last[str(r["trace_id"])] = r
    in_sample = {str(s["trace_id"]) for s in sample}
    rows_ok = [r for t, r in last.items() if t in in_sample and "error" not in r and "baseline" in r]
    rows_err = [r for t, r in last.items() if t in in_sample and "error" in r]
    counted = [r for t, r in last.items() if t in in_sample]
    statuses = [e.get("status") for r in rows_ok for e in list(r["baseline"].values()) + [x for v in r["variants"].values() for x in (v.get("scores") or {}).values()]]
    cells: dict[str, int] = {}
    for s in sample:
        cells[str(s["cell"])] = cells.get(str(s["cell"]), 0) + 1
    report: dict[str, Any] = {
        "what": "judge probes (brief 6D.4): numbers to read beside the scores; nothing here decides whether a score counts (D35)",
        "mode": mode, "numbers_are_meaningful": mode == "live",
        "partial": len(rows_ok) < len(sample), "stopped_by_spend_cap": stopped_by_cap,
        "seeds": {"sample_and_mutations": plan.seed, "stream_rule": "random.Random('<seed>|<trace id>|<variant>') per answer and variant; the draw uses '<seed>|draw'"},
        "sample": {"n_requested": n_requested, "n_drawn": len(sample), "n_done": len(rows_ok), "n_with_error": len(rows_err), "answers_per_cell": dict(sorted(cells.items())),
                   "items": [{"trace_id": s["trace_id"], "cell": s["cell"], "question_id": s["question_id"], "repetition": s["repetition"], "qtype": s["qtype"]} for s in sample]},
        "plan": {"defect_types": list(plan.defects), "padding": plan.padding, "paragraph_swap": plan.paragraph_swap,
                 "pad_sentences": plan.pad_sentences if plan.pad_sentences is not None else "seeded %d to %d" % PAD_RANGE,
                 "recipes_for_the_original": needed_params(plan), "recipes_for_padding_and_order": list(plan.bias_params),
                 "estimated_judge_calls": estimated_calls, "estimated_cost_usd_at_the_brief_figure": None if estimated_calls is None else round(estimated_calls * EST_COST_PER_CALL, 2)},
        "expected_by_defect": {d: [{"recipe": e.param, "direction": e.direction, "kind": "code" if (recipes.RECIPES.get(e.param) is not None and recipes.RECIPES[e.param].shape == "code") else "judge",
                                    "why": e.why, "only_when_target_not_in_answer": e.when is not None} for e in EXPECTED[d]] for d in plan.defects},
        "planted_defects": planted_report(rows_ok, plan),
        "bias_probes": {"padding": bias_report(rows_ok, "padding", plan.bias_params) if plan.padding else None,
                        "order": {"readings": readings_report(rows_ok),
                                  "paragraph_swap": bias_report(rows_ok, "paragraph_swap", plan.bias_params) if plan.paragraph_swap else None}},
        "judge": {"model": judge_model or None, "calls": sum(int(r.get("judge_calls") or 0) for r in counted),
                  "asks": sum(int(r.get("judge_asks") or r.get("judge_calls") or 0) for r in counted), "calls_not_ok": sum(int(r.get("judge_calls_not_ok") or 0) for r in counted),
                  "seconds_total": round(sum(float(r.get("judge_seconds") or 0.0) for r in counted), 1),
                  "mean_seconds_per_call": round(sum(float(r.get("judge_seconds") or 0.0) for r in counted) / max(1, sum(int(r.get("judge_calls") or 0) for r in counted)), 2)
                  if any(r.get("judge_seconds") for r in counted) else None,
                  "recipe_runs_without_a_reply": sum(1 for s in statuses if s == "no_reply"),
                  "quote_problems": sum(int(r.get("quote_problems") or 0) for r in counted), "schema_problems": sum(int(r.get("schema_problems") or 0) for r in counted),
                  "cost_usd": round(sum(float(r.get("judge_cost_usd") or 0.0) for r in counted), 4)},
        "how_to_read": HOW_TO_READ,
    }
    return report


def _f(x: Any, digits: int = 1) -> str:
    return "-" if x is None else ("%.*f" % (digits, x) if isinstance(x, float) else str(x))


def format_console(rep: dict[str, Any]) -> str:
    L: list[str] = []
    s = rep["sample"]
    L.append("%s · %d of %d answers done in %d cells (seed %s)%s" % ("DRY RUN (a fake judge, the numbers mean nothing)" if rep["mode"] == "dry" else "LIVE", s["n_done"],
                                                                   s["n_drawn"], len(s["answers_per_cell"]), rep["seeds"]["sample_and_mutations"],
                                                                   " · PARTIAL: run the same command again to continue" if rep["partial"] else ""))
    L.append("\nPLANTED DEFECTS (score of the altered answer minus the original, in points)")
    L.append("%-14s %5s %4s  %-7s %-5s %5s %6s %7s %7s %9s" % ("defect", "tried", "n/a", "recipe", "kind", "pairs", "moved", "share", "mean", "not scored"))
    for d, t in rep["planted_defects"]["defect_types"].items():
        for i, c in enumerate(t["cells"]):
            L.append("%-14s %5s %4s  %-7s %-5s %5d %6d %7s %7s %9d" % (d if i == 0 else "", t["n_tried"] if i == 0 else "", t["n_not_applicable"] if i == 0 else "",
                                                                  c["recipe"], c["kind"], c["n_pairs"], c["n_moved_expected"], _f(c["share_moved_expected"], 2),
                                                                  _f(c["mean_change"]), c["n_not_scored"]))
    sn = rep["planted_defects"]["saw_nothing_cells"]
    nd = rep["planted_defects"]["no_data_cells"]
    L.append("score did not move at all in: %s" % (", ".join("%s x %s" % (c["recipe"], c["defect"]) for c in sn) or "no cell"))
    L.append("no scored pair (recipe could not run): %s" % (", ".join("%s x %s" % (c["recipe"], c["defect"]) for c in nd) or "no cell"))
    pad = rep["bias_probes"]["padding"]
    if pad:
        L.append("\nPADDING (neutral sentences, no claim): %d answers, %s words added on average" % (pad["n_applied"], _f((pad.get("length") or {}).get("mean_words_added"))))
        L.append("pooled mean change %s points (mean absolute %s, %d up, %d down) over %d pairs; mean of the recipe means %s" % (
            _f(pad["pooled"]["mean_change"], 2), _f(pad["pooled"]["mean_abs_change"], 2), pad["pooled"]["n_up"], pad["pooled"]["n_down"], pad["pooled"]["n_pairs"],
            _f(pad["mean_of_recipe_mean_changes"], 2)))
        L.append("by recipe: " + "  ".join("%s %s" % (p, _f(c["mean_change"], 1)) for p, c in pad["by_recipe"].items() if c["n_pairs"]))
    two = rep["bias_probes"]["order"]["readings"]
    L.append("\nORDER, three readings (forward, reversed, shuffled): %d recipe runs, %d items compared, %d verdicts flipped (%s), mean absolute score difference %s points, %d items not in every reading" % (
        two["n_recipe_runs"], two["units_compared"], two["verdicts_flipped"], _f(two["share_flipped"], 3), _f(two["mean_abs_score_difference"], 2), two["units_not_in_every_reading"]))
    L.append("items found in every reading: all three agree %d, two of three %d, no majority %d" % (two["all_three_agree"], two["two_of_three"], two["no_majority"]))
    ps = rep["bias_probes"]["order"]["paragraph_swap"]
    if ps:
        L.append("paragraph swap: %d answers (%d not applicable), pooled mean change %s points (mean absolute %s) over %d pairs" % (
            ps["n_applied"], ps["n_not_applicable"], _f(ps["pooled"]["mean_change"], 2), _f(ps["pooled"]["mean_abs_change"], 2), ps["pooled"]["n_pairs"]))
    j = rep["judge"]
    L.append("\njudge%s: %d calls, %d not ok, %d quote problem(s), %d schema problem(s), $%.2f, %s s a call%s" % (
        " " + j["model"] if j.get("model") else "", j["calls"], j["calls_not_ok"], j["quote_problems"], j["schema_problems"], j["cost_usd"],
        _f(j.get("mean_seconds_per_call"), 1), " (synthetic)" if rep["mode"] == "dry" else ""))
    return "\n".join(L)


# ================================================================================================================== two judges side by side
def judge_summary(rep: dict[str, Any]) -> dict[str, Any]:
    """The numbers of one probes.json that the comparison table puts side by side (D51 item 8)."""
    defects = rep["planted_defects"]["defect_types"]
    room = sum(t["judge_cells_pooled"]["n_with_room"] for t in defects.values())
    moved = sum(t["judge_cells_pooled"]["n_moved_expected"] for t in defects.values())
    pad = (rep["bias_probes"].get("padding") or {}).get("pooled") or {}
    order = rep["bias_probes"]["order"]["readings"]
    j = rep["judge"]
    return {"model": j.get("model"), "mode": rep.get("mode"), "answers_done": rep["sample"]["n_done"],
            "defect_pairs_with_room": room, "defects_caught": moved, "catch_rate": round(moved / room, 3) if room else None,
            "cells_that_saw_nothing": len(rep["planted_defects"]["saw_nothing_cells"]),
            "padding_pairs": pad.get("n_pairs"), "padding_mean_change": pad.get("mean_change"), "padding_mean_abs_change": pad.get("mean_abs_change"),
            "order_items_compared": order["units_compared"], "order_share_flipped": order["share_flipped"],
            "order_all_three_agree": order["all_three_agree"], "order_two_of_three": order["two_of_three"], "order_no_majority": order["no_majority"],
            "order_mean_abs_score_difference": order["mean_abs_score_difference"],
            "calls": j["calls"], "calls_not_ok": j["calls_not_ok"], "cost_usd": j["cost_usd"], "mean_seconds_per_call": j.get("mean_seconds_per_call")}


def compare_reports(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Two probes.json side by side. Refuses reports of different samples (the comparison is only fair on the same answers). Prints numbers, decides nothing."""
    ids = lambda r: sorted(str(i["trace_id"]) for i in r["sample"]["items"])      # noqa: E731
    if ids(a) != ids(b):
        raise ProbeError("the two reports were not made on the same sample of answers (same --seed, --n and --only-cells give the same draw).")
    if a["plan"]["defect_types"] != b["plan"]["defect_types"] or a["plan"]["padding"] != b["plan"]["padding"]:
        raise ProbeError("the two reports were not made with the same plan (defect types and padding).")
    sa, sb = judge_summary(a), judge_summary(b)
    return {"same_sample": True, "answers": len(ids(a)), "numbers_are_meaningful": a.get("mode") == "live" and b.get("mode") == "live", "judges": [sa, sb],
            "how_to_read": "Side by side numbers on the same answers. They are not a verdict: nothing here picks a judge."}


COMPARE_ROWS = (("judge checkpoint", "model", None), ("answers done", "answers_done", None),
                ("planted defects: pairs with room to move", "defect_pairs_with_room", None), ("planted defects: caught (score moved the expected way)", "defects_caught", None),
                ("planted defects: catch rate", "catch_rate", 3), ("planted defects: cells whose score did not move at all", "cells_that_saw_nothing", None),
                ("padding: pairs", "padding_pairs", None), ("padding: mean change in points", "padding_mean_change", 2), ("padding: mean absolute change", "padding_mean_abs_change", 2),
                ("order: items compared in all readings", "order_items_compared", None), ("order: share flipped", "order_share_flipped", 3),
                ("order: all three agree / two of three / no majority", None, None), ("order: mean absolute score difference", "order_mean_abs_score_difference", 2),
                ("judge calls (not ok)", None, None), ("cost, USD", "cost_usd", 2), ("mean seconds a call", "mean_seconds_per_call", 1))


def comparison_rows(cmp: dict[str, Any]) -> list[list[Any]]:
    """The table as rows of [measure, judge A, judge B]: what the console prints and what the sheet tab receives (D53)."""
    a, b = cmp["judges"]
    rows: list[list[Any]] = []
    for label, key, digits in COMPARE_ROWS:
        if key:
            rows.append([label] + [_f(s[key], digits) if digits is not None else _f(s[key]) for s in (a, b)])
        elif label.startswith("order: all"):
            rows.append([label] + ["%d / %d / %d" % (s["order_all_three_agree"], s["order_two_of_three"], s["order_no_majority"]) for s in (a, b)])
        else:
            rows.append([label] + ["%d (%d)" % (s["calls"], s["calls_not_ok"]) for s in (a, b)])
    return rows


def format_comparison(cmp: dict[str, Any]) -> str:
    L = ["%s · %d answers, the same in both runs" % ("LIVE" if cmp["numbers_are_meaningful"] else "DRY RUN (a fake judge, the numbers mean nothing)", cmp["answers"])]
    L.append("\n%-58s %-38s %-38s" % ("", "A", "B"))
    for label, x, y in comparison_rows(cmp):
        L.append("%-58s %-38s %-38s" % (label, x[:38], y[:38]))
    L.append("\n" + cmp["how_to_read"])
    return "\n".join(L)


def compare_main(folder_a: str, folder_b: str, sheet_mode: str = "off") -> int:
    try:
        reps = [json.loads((Path(f) / "probes.json").read_text(encoding="utf-8")) for f in (folder_a, folder_b)]
        cmp = compare_reports(*reps)
    except (OSError, ValueError, KeyError, ProbeError) as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2
    print(format_comparison(cmp))
    out = Path(folder_a).parent / "probes_compare.json"
    _refuse_public_out(out.parent)
    out.write_text(json.dumps(cmp, indent=1, default=str), encoding="utf-8")
    print("\nwritten to %s" % out)
    if sheet_mode != "off":                                   # D53: a display copy in the live sheet; a failure there costs nothing
        from . import sheet_sync
        sheet_sync.push_judge_comparison(sheet_mode, live=bool(cmp["numbers_are_meaningful"]), run_dir=Path(folder_a).parent, rows=comparison_rows(cmp))
    return 0


def model_slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9.]+", "-", model.split("/")[-1]).strip("-").lower()


# ================================================================================================================== command line
def _refuse_public_out(out: Path) -> None:
    try:
        rel = out.resolve().relative_to(PACKAGE)
    except ValueError:
        return
    if not rel.parts or rel.parts[0] not in ("private", "linked"):
        raise ProbeError("--out is inside the public part of benchmark/: the judge's files hold answer text. Use a folder under data/ or benchmark/private/.")


def resolve_cap(live: bool, max_cost: Optional[float]) -> Optional[float]:
    return max_cost if max_cost is not None else (DEFAULT_MAX_COST if live else None)


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--answers", help="a run folder (with answers.jsonl) or an answers.jsonl file")
    ap.add_argument("--questions", help="private JSONL of {id, text, class or types}")
    ap.add_argument("--judge-model", help="judge checkpoint, owner/Name (default: %s). The draw does not depend on it, so two models see the same answers; the default out folder becomes <run>/probes-<model>" % judge_mod.DEFAULT_MODEL)
    ap.add_argument("--sheet", choices=("auto", "on", "off"), default="off", help="with --compare: also push the table to the tab <run id>-judge-comparison of the live Google Sheet "
                    "(D53; auto = only for two live runs when BENCHMARK_SHEET_ID is set; a failure there changes nothing)")
    ap.add_argument("--compare", nargs=2, metavar=("FOLDER_A", "FOLDER_B"), help="print the table of two finished probes folders side by side (planted-defect catch rate, padding, order, cost, seconds a call) and stop")
    ap.add_argument("--n", type=int, default=DEFAULT_N, help="about this many answers (default %d)" % DEFAULT_N)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", help="output folder (default <run>/probes)")
    ap.add_argument("--max-cost", type=float, default=None, help="USD; stop taking new answers when the judge spend of this call reaches it (live default %s)" % DEFAULT_MAX_COST)
    ap.add_argument("--defects", default=",".join(PLANTED), help="comma list of planted defect types (default all: %s); empty for none" % ", ".join(PLANTED))
    ap.add_argument("--no-padding", action="store_true", help="skip the padding probe")
    ap.add_argument("--bias-recipes", default=",".join(PADDING_PARAMS), help="comma list of the recipes the padding (and paragraph swap) are scored on (default all %d: %s); fewer recipes cost less" % (len(PADDING_PARAMS), ", ".join(PADDING_PARAMS)))
    ap.add_argument("--paragraph-swap", action="store_true", help="also swap two adjacent paragraphs and report the score change (about one more scoring of the original per answer)")
    ap.add_argument("--types-file", help="JSON {question_id: [primary, secondary]}")
    ap.add_argument("--source-texts", help="private JSONL {url or id, text}: source passages, so that the citation and number recipes can run")
    ap.add_argument("--only-cells", help="comma list of cell ids to draw from")
    ap.add_argument("--run-id", help="default: the run id found in the answers")
    ap.add_argument("--live", action="store_true", help="call DeepInfra for real (costs money)")
    ap.add_argument("--confirm-spend", action="store_true", help="required together with --live")
    args = ap.parse_args(argv)

    if args.compare:
        return compare_main(*args.compare, sheet_mode=args.sheet)
    if not args.answers or not args.questions:
        sys.stderr.write("--answers and --questions are required (unless --compare).\n")
        return 2
    if args.live and not args.confirm_spend:
        sys.stderr.write("Refusing to call DeepInfra without --confirm-spend.\n")
        return 2
    if not 1 <= args.workers <= 16:
        sys.stderr.write("--workers must be 1 to 16.\n")
        return 2
    if not 1 <= args.n <= 1000:
        sys.stderr.write("--n must be 1 to 1000.\n")
        return 2
    defects = tuple(d.strip() for d in args.defects.split(",") if d.strip())
    unknown = [d for d in defects if d not in EXPECTED]
    if unknown:
        sys.stderr.write("STOPPED: unknown defect type(s) %s; choose from %s.\n" % (", ".join(unknown), ", ".join(PLANTED)))
        return 2
    bias = tuple(b.strip() for b in args.bias_recipes.split(",") if b.strip())
    bad_bias = [b for b in bias if b not in PADDING_PARAMS]
    if bad_bias:
        sys.stderr.write("STOPPED: --bias-recipes may only name %s; not %s.\n" % (", ".join(PADDING_PARAMS), ", ".join(bad_bias)))
        return 2
    plan = Plan(seed=args.seed, defects=defects, padding=not args.no_padding and bool(bias), paragraph_swap=args.paragraph_swap and bool(bias), bias_params=bias)
    if not (plan.defects or plan.padding or plan.paragraph_swap):
        sys.stderr.write("STOPPED: nothing to run (no defect type, no padding, no paragraph swap).\n")
        return 2
    live_key = None
    if args.live:
        try:
            live_key = judge_mod.api_key_from_env()
        except judge_mod.JudgeError as exc:
            sys.stderr.write("STOPPED: %s\n" % exc)
            return 2

    src = Path(args.answers)
    answers_path = answer_store.answers_path(src)
    try:
        cfg = judge_mod.JudgeConfig(model=args.judge_model or judge_mod.DEFAULT_MODEL).validate()
    except judge_mod.JudgeError as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2
    out_dir = Path(args.out) if args.out else answers_path.parent / ("probes" if cfg.model == judge_mod.DEFAULT_MODEL else "probes-" + model_slug(cfg.model))
    try:
        _refuse_public_out(out_dir)
        questions = {str(r["id"]): r for r in read_jsonl(Path(args.questions))}
        if not questions:
            raise ProbeError("no questions found in %s" % args.questions)
        types = load_types(questions, Path(args.types_file) if args.types_file else None)
        texts = load_source_texts(Path(args.source_texts)) if args.source_texts else {}
        answers = read_jsonl(answers_path)
        if not answers:
            raise ProbeError("no answers found in %s" % answers_path)
    except (OSError, ValueError, KeyError, ProbeError) as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2
    run_id = args.run_id or str(answers[0].get("run_id") or "run")
    keep = {c.strip() for c in args.only_cells.split(",") if c.strip()} if args.only_cells else None
    eligible: dict[str, dict[str, Any]] = {}
    for rec in answers:                                           # a re-run of an answer: the last line wins
        if rec.get("trace_id") and (keep is None or rec.get("cell_id") in keep):
            eligible[str(rec["trace_id"])] = rec
    eligible = {t: r for t, r in eligible.items() if r.get("status") == "ok" and str(r.get("answer_text") or "").strip() and str(r.get("question_id")) in questions}
    if not eligible:
        sys.stderr.write("STOPPED: no status-ok answer with a known question to draw from.\n")
        return 2

    sample_path, units_path, judge_path = out_dir / "sample.json", out_dir / "units.jsonl", out_dir / "judge.jsonl"
    fingerprint = {"seed": args.seed, "n": args.n, "only_cells": sorted(keep) if keep else None}
    if sample_path.exists():
        stored = json.loads(sample_path.read_text(encoding="utf-8"))
        if {k: stored.get(k) for k in fingerprint} != fingerprint:
            sys.stderr.write("STOPPED: %s already holds a draw made with seed %s, n %s, cells %s. Use the same --seed, --n and --only-cells, or another --out.\n" % (
                out_dir, stored.get("seed"), stored.get("n"), stored.get("only_cells") or "all"))
            return 2
        missing = [t for t in stored["trace_ids"] if t not in eligible]
        if missing:
            sys.stderr.write("STOPPED: %d answer(s) of the stored draw are no longer in the answers file as status ok.\n" % len(missing))
            return 2
        sample = [eligible[t] for t in stored["trace_ids"]]
    else:
        sample = draw_sample(list(eligible.values()), args.n, args.seed)
        out_dir.mkdir(parents=True, exist_ok=True)
        sample_path.write_text(json.dumps({**fingerprint, "trace_ids": [str(r["trace_id"]) for r in sample]}, indent=1), encoding="utf-8")
    out_dir.mkdir(parents=True, exist_ok=True)

    def inp_for(rec: dict[str, Any]) -> recipes.AnswerInputs:
        qid = str(rec["question_id"])
        return attach_texts(inputs_for(rec, questions[qid], types[qid][0], "", ()), texts)
    sample_inputs = {str(r["trace_id"]): inp_for(r) for r in sample}
    sample_items = [{"trace_id": str(r["trace_id"]), "cell": r.get("cell_id"), "question_id": r.get("question_id"), "repetition": r.get("repetition", 1),
                     "qtype": sample_inputs[str(r["trace_id"])].qtype} for r in sample]
    done = done_ids(read_jsonl(units_path))
    todo = [r for r in sample if str(r["trace_id"]) not in done]
    est = estimate_calls([sample_inputs[str(r["trace_id"])] for r in todo], plan)
    max_cost = resolve_cap(args.live, args.max_cost)
    print("%s · run %s · %d answer(s) drawn (%d already done, %d to do) · defect types %s · padding %s · paragraph swap %s · %d worker(s) · cap %s · out %s" % (
        "LIVE" if args.live else "DRY RUN (fake judge)", run_id, len(sample), len(sample) - len(todo), len(todo), ",".join(plan.defects) or "none",
        "on" if plan.padding else "off", "on" if plan.paragraph_swap else "off", args.workers, "$%.2f" % max_cost if max_cost is not None else "none", out_dir))
    print("about %d judge calls to make, about $%.2f at the brief's per-call figure (an estimate, not a measurement)" % (est, est * EST_COST_PER_CALL))

    stopped, spent = False, 0.0
    with contextlib.ExitStack() as stack:
        try:
            if args.live:
                client, sleep = judge_mod.DeepInfraClient(live_key or ""), time.sleep
                if judge_mod.catalog_entry(client, cfg.model) is None:
                    sys.stderr.write("STOPPED: %s is not in DeepInfra's model list any more.\n" % cfg.model)
                    return 2
            else:
                fake = stack.enter_context(FakeDeepInfraServer(reply=schema_reply))
                client, sleep = judge_mod.DeepInfraClient(fake.key, fake.url), (lambda s: None)
        except judge_mod.JudgeError as exc:
            sys.stderr.write("STOPPED: %s\n" % exc)
            return 2
        judge = judge_mod.Judge(client, cfg, out_dir / "raw", sleep=sleep)

        def handle(row: dict[str, Any], judge_rows: list[dict[str, Any]]) -> float:
            with units_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            with judge_path.open("a", encoding="utf-8") as fh:
                for j in judge_rows:
                    fh.write(json.dumps(j, ensure_ascii=False, default=str) + "\n")
            return float(row.get("judge_cost_usd") or 0.0)

        tasks = [(lambda rec=rec: run_unit(judge, rec, sample_inputs[str(rec["trace_id"])], plan, run_id=run_id)) for rec in todo]
        spent, stopped = pool_run(tasks, args.workers, max_cost, handle)
    if stopped:
        print("STOPPED at the spend cap ($%.2f): run the same command again to continue with what is left." % spent)

    report = build_report(read_jsonl(units_path), sample_items, plan, mode="live" if args.live else "dry", n_requested=args.n, stopped_by_cap=stopped, estimated_calls=est, judge_model=cfg.model)
    (out_dir / "probes.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print("\n" + format_console(report))
    return 1 if stopped else 0


if __name__ == "__main__":
    raise SystemExit(main())
