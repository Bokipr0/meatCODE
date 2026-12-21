# Last updated: 2026-12-21 23:26 UTC · Claude (Sonnet 5.5, A/B-feedback session) for Lior · scoring-code audit (decided by Lior): ST-B2 gate reads the first real paragraph not a bold heading, sentence split keeps et al./vs./e.g., citation ranges and spaces, quote spans ignore inch marks, shared-run speed, flexible persona-term match, one source per id · earlier 2026-12-21 22:00 UTC · Claude (Sonnet 5.5, advisory 2) · D83 shared_quote mark on QL-B5 and QN-B5 (flag only, no score change) · earlier 2026-12-21 18:16 UTC · Claude (Sonnet 5.5, advisory) · D80: QN-S4 is a code recipe, the share of the retrieved sources the answer cites (per-source counts in the note); N/A where the vendor lists only the cited pages (Google) · earlier 2026-12-20 20:21 UTC · Claude (Sonnet 5.5, advisory 2) · D51: docstring says three passes · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: shared text first, three passes, flags, pass_agreement, graded values · earlier 2026-12-20 11:25 UTC · Claude (Sonnet 5.5, references agent) · NEW: 7 recipes that consume the frozen references of benchmark/references.py (QN-S1, QN-B5, QL-B5, ST-S5, QL-B1, QL-B4, QN-B3), the frozen question parts of QL-S2, new optional AnswerInputs fields, `unscorable` (never 0) for a missing reference; all earlier recipes and tests unchanged · earlier 2026-12-20 00:01 UTC · Claude (Sonnet 5.5, advisory) · NEW: the scoring recipes of the 22 reference-free parameters (judge prompts DRAFT, code checks, the arithmetic, the judge's note); tested on a stub and a fake judge only
"""From one answer to the 0-100 scores of the parameters that need no answer key (WP4). Brief 6C.5 and 6D.4, the workbook's "Scoring method"
tab (recipes A, B, F and the pass/fail rows), decisions D18, D24, D27, D33, D35, D37.

The rule that shapes all of it: THE JUDGE NEVER WRITES A SCORE. It returns small closed verdicts, each with the sentence that proves it, and
CODE does the arithmetic. Three passes per answer since D51 (forward, reversed, and a seeded shuffle of the items, or a note that tells the judge to work from
the end of the answer); the score is the mean of the ok passes. Every judge call also returns a short free-text `note` on the answer (Lior, 20 Dec): it is
stored and shown, never scored. There is NO pass/fail gate (D35): quote problems, schema problems and disagreement between the passes are returned in
`checks` beside the scores and never drop or change one.

Shapes (all but `code` call the judge):
  * count      score = 100 x sum(verdicts) / units, verdict yes 1, partly 0.5, no 0 (recipe A). Units are the items shown (`listed`) or the
               ones the judge finds in the answer (`found`).
  * checklist  fixed items with points, yes or no; score = points met / points x 100 (recipe B).
  * passfail   units yes or no; 100 if every unit is yes, else 0 (the pass/fail rows).
  * defects    the judge lists the defects, code counts: 100 - 10 per defect, floor 0 (recipe F).
  * filler     concision: the code counts the sentences, the judge lists the filler ones; score = 100 x (sentences - filler) / sentences.
  * code       no judge. QN-S4 (D80, Lior 21 Dec) is one: the unit is each source RETRIEVED for the answer (the record's source list), the verdict is
               cited at least once 1 or not 0, the score is 100 x cited / retrieved; the citations per source are counted and stored in the note.

What a recipe cannot do is returned, not hidden: `na` (the rule says it does not apply to this question type), `unscorable` (an input is
missing, for example the text of the cited sources: QN-S2a, QN-S2b, QN-S5, QL-B3 wait for the page fetcher and the passage filter) or
`failed` (the judge did not return a usable reply). Only `scored` and `na` appear in the scores handed to benchmark/scoring.py.

The prompts are DRAFT wording of the rubric and have never been run against the real judge. QL-S2 uses the frozen list of question parts when
`AnswerInputs.parts` is given (benchmark/references.py `freeze_question_lists`) and otherwise the judge finds the parts inside each call, as
before. The gaps of QL-S4 are NOT frozen: the workbook writes that list from the answer key or from the corpus passages, neither of which
exists in a keyless run, and a list written from the question alone would be the judge's own knowledge (see references.py).

Reference recipes (7 more, registered in RECIPES but NOT in PER_ANSWER, so `score_answer` runs them only with `include_references=True`):
QN-S1 and QN-B5 read the frozen pool of key points (`AnswerInputs.pool`), QL-B5 and ST-S5 the frozen persona flags
(`AnswerInputs.persona_flags`), QL-B1 and QL-B4 the question type tag (`AnswerInputs.qtype`: TRAP and GAP are "not covered"), QN-B3 the
private must-not-include list (`AnswerInputs.must_not_include`). The reference is made once, frozen with a sha256 and kept apart from the
answers being scored: see benchmark/references.py. A recipe whose reference is missing is `unscorable` with the reason, NEVER 0; a reference
that exists but lists nothing for the question is `na` (the workbook's N/A "decided from the key, not the answer"); a recipe that does not
apply to the question type is `na` before the reference is looked at.

    python3 -m benchmark.recipes list          # the recipes, their shape, what they need, what runs without source text, which need a reference
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional, Sequence

from .judge import ORDERS, Judge, JudgeRecord, agreement_many, seeded_shuffle
from .answer_record import sha256_text

VERDICT_VALUE = {"yes": 1.0, "partly": 0.5, "no": 0.0}
NOT_COVERED_TYPES = ("TRAP", "GAP")          # question types for which the right behaviour is "the corpus does not cover this"
KNOWN_TYPES = ("AP", "MECH", "NU", "GAP", "TRAP", "PRAC", "ECO")      # the type tags of the weights table: the type_tag reference exists only for these
SYNTHESIS_TYPES = ("AP",)
PRACTICAL_TYPES = ("PRAC",)
DEFECT_PENALTY = 10.0
FAR_APART_POINTS = 20.0                      # D51: passes whose scores differ by this many points or more are marked `passes_far_apart` (a mark, never a change)
MAX_UNITS = 8
RANKING_ASKED = re.compile(r"\b(top\s*(?:\d+|three|five|ten)|rank(?:ed|ing)?|recommend\w*|which\s+(?:should|would)|what\s+should\s+i)\b", re.I)


@dataclass(frozen=True)
class SourceView:
    id: str                 # what the answer cites: a number for the MeatCODE cells, a url for the model cells
    url: str = ""
    title: str = ""
    text: str = ""          # an abstract or the cited passage; "" when it is not available (no fetcher yet)


@dataclass(frozen=True)
class RefItem:
    """One element of a frozen reference (benchmark/references.py): a pooled key point or condition, a persona detail or term, a question
    part, or a must-not-include entry. `kind` tells the lists apart inside one field; `weight` is 1 unless a human marked it (QN-S1: must-have 2)."""
    id: str
    text: str
    kind: str = ""
    weight: float = 1.0


@dataclass(frozen=True)
class AnswerInputs:
    question: str
    answer: str
    qtype: str                              # the primary question type from the type tags (AP, TRAP, ...)
    sources: tuple[SourceView, ...] = ()
    persona: str = ""                       # the persona prompt text, read from the private file at run time; never in this code
    banned_labels: tuple[str, ...] = ()     # the banned labels, from the private prompt files
    trace_id: str = ""
    # The frozen references. None means "no such reference was given" (the recipe that needs it is `unscorable`); an empty tuple means
    # "the reference exists and lists nothing for this question" (the recipe is `na`).
    parts: Optional[tuple[RefItem, ...]] = None              # frozen parts of the question (QL-S2); None: the judge finds the parts inside the call
    pool: Optional[tuple[RefItem, ...]] = None               # the frozen pool: kind "claim" (QN-S1) and kind "condition" (QN-B5)
    persona_flags: Optional[tuple[RefItem, ...]] = None      # frozen persona flags: kind "detail" (QL-B5) and kind "term" (ST-S5)
    must_not_include: Optional[tuple[RefItem, ...]] = None   # the question's must-not-include list from a private file (QN-B3)
    sources_cited_only: bool = False        # D80: the vendor's source list holds only the pages the answer cites (Google), so a retrieved-but-uncited source cannot be seen (QN-S4: N/A)

    def __post_init__(self) -> None:
        """Audit 21 Dec 2026: one source is one id. A record whose id list names the same source twice (a graph reply can return a document through two
        nodes) gave QN-S3 two items with one id (counted 2 units, 1 verdict: the pair scored half) and made QN-S4 count a source that can never be cited.
        The first row of each id stays; a source with no id is kept as it is. Answers whose ids are already unique are not touched."""
        seen: set[str] = set()
        kept = []
        for s in self.sources:
            if s.id and s.id in seen:
                continue
            seen.add(s.id)
            kept.append(s)
        if len(kept) != len(self.sources):
            object.__setattr__(self, "sources", tuple(kept))

    @property
    def answerable(self) -> bool:
        return self.qtype not in NOT_COVERED_TYPES

    @property
    def has_source_text(self) -> bool:
        return any(s.text.strip() for s in self.sources)


@dataclass
class RecipeResult:
    param: str
    status: str                                   # scored | na | unscorable | failed
    score: Optional[float] = None
    reason: str = ""
    pass_scores: list[Optional[float]] = field(default_factory=list)
    note: str = ""                                # the judge's free-text note (first usable pass); never scored
    units: int = 0
    judge_records: list[JudgeRecord] = field(default_factory=list)
    agreement: Optional[dict[str, Any]] = None
    graded: Optional[float] = None                # D51: pass/fail recipes only: 100 x the share of units that passed, beside the 100 or 0 in `score`
    flags: dict[str, Any] = field(default_factory=dict)   # D51: marks on this score (single_pass, retried, quote_not_found, ...); they never change it (D35)


# ----------------------------------------------------------------------------------------------------------------- text helpers
# A full stop after one of these does not end a sentence ("Smith et al. [3] found", "e.g. Maillard", "HS-SPME vs. SAFE comparisons"). Audit 21 Dec 2026.
_NOT_AN_END = "".join(r"(?<!\b%s\.)" % a for a in (r"et al", r"e\.g", r"i\.e", r"vs", r"cf", r"Fig", r"ca", r"approx", r"resp"))
_SENT = re.compile(_NOT_AN_END + r"(?<=[.!?])\s+(?=[A-Z\[\(\"'])")
_BLOCK_MARK = re.compile(r"^\s*(?:#{1,6}\s+|[-*•]\s+|\d+[.)]\s+)")
_MD_HEADING = re.compile(r"^\s*#{1,6}\s+")
_EMPHASISED = re.compile(r"^(\*\*|__|\*|_)\s*(?P<t>(?:(?!\1)[^\n])+?)\s*\1\s*:?$")     # a whole line in bold or italics: **Short answer**, **Short answer:**


def is_heading_line(line: str) -> bool:
    """A line that labels what follows and is not itself a sentence: a markdown heading (# Title), a whole line in bold or italics without a closing
    full stop (**Short answer**, **Short answer:**), or a short plain label ending in a colon (Short answer:). Audit 21 Dec 2026: Claude Opus writes
    '**Short answer**' alone in a paragraph, and the ST-B2 gate used to read that heading as the first section (1 sentence, so it always passed)."""
    if _MD_HEADING.match(line):
        return True
    s = line.strip()
    m = _EMPHASISED.match(s)
    if m:
        inner = m.group("t").strip()
        return len(inner.split()) <= 12 and not re.search(r"[.!?][\"')\]”’]*$", inner)
    return 0 < len(s.split()) <= 4 and s.endswith(":") and not re.search(r"[.!?]", s)


def sentences(text: str) -> list[str]:
    """Sentences of the answer for counting: headings and list markers are stripped; a line is one block."""
    out: list[str] = []
    for line in text.splitlines():
        if is_heading_line(line):                       # a heading is not a sentence
            continue
        line = _BLOCK_MARK.sub("", line).strip()
        if line and not set(line) <= set("|-: "):
            out += [s.strip() for s in _SENT.split(line) if s.strip()]
    return out


def first_section(answer: str) -> str:
    """The first paragraph after the reading line (if there is one) that is not just a heading; heading lines at the top of a paragraph are dropped."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", answer.strip()) if p.strip()]
    if paras and re.match(r"^\W*we read this as\b", paras[0], re.I):
        reading_only = len(paras[0].splitlines()) == 1
        paras = paras[1:] if reading_only else [paras[0].split("\n", 1)[1].strip()] + paras[1:]
    for p in paras:
        lines = p.splitlines()
        while lines and is_heading_line(lines[0]):
            lines = lines[1:]
        body = "\n".join(lines).strip()
        if body:
            return body
    return ""


_CITE_DASH = r"[-–—]"                                    # hyphen, en dash, em dash
_CITE_ONE = r"\d+(?:\s*%s\s*\d+)?" % _CITE_DASH                   # 3 or 3-5
_NUM_CITE = re.compile(r"\[\s*(%s(?:\s*[,;]\s*%s)*)\s*\]" % (_CITE_ONE, _CITE_ONE))      # [3]  [3, 5]  [3-5]  [ 3 ]  [1, 3-5]
_MD_LINK = re.compile(r"\[[^\]]+\]\((https?://[^)\s]+)\)")
_BARE_URL = re.compile(r"https?://[^\s)\]>\"']+")
MAX_CITE_RANGE = 30                                                # [3-5] means 3, 4, 5; a "range" wider than this, or past 999, is a year span, not a citation


def _norm_url(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url.strip().lower()).split("#")[0].rstrip("/.,;")


def _cite_numbers(body: str) -> list[str]:
    """The source numbers inside one [..] marker: '3' -> ['3'], '3, 5' -> ['3', '5'], '3-5' -> ['3', '4', '5']. A range that cannot be one
    ([2020-2022], [5-3], [1-400]) gives nothing: it is not a citation. Audit 21 Dec 2026."""
    out: list[str] = []
    for part in re.split(r"[,;]", body):
        ends = re.split(_CITE_DASH, part)
        if len(ends) == 1:
            out.append(part.strip())
            continue
        lo, hi = int(ends[0]), int(ends[1])
        if 1 <= lo < hi <= 999 and hi - lo <= MAX_CITE_RANGE:
            out += [str(n) for n in range(lo, hi + 1)]
    return out


def citations_in(answer: str) -> list[str]:
    """Every citation marker the answer carries: numbers from [3], [3, 5] or [3-5], and urls from links or bare addresses."""
    found: list[str] = []
    for m in _NUM_CITE.finditer(answer):
        found += _cite_numbers(m.group(1))
    urls = [m.group(1) for m in _MD_LINK.finditer(answer)]
    stripped = _MD_LINK.sub(" ", answer)
    urls += _BARE_URL.findall(stripped)
    return found + ["url:" + _norm_url(u) for u in urls]


# A quote opens after a space or an opening bracket and closes before a space or a mark, so an inch mark (12" skillet, 3" of water) opens nothing, and a
# quote never runs over a line break. Audit 21 Dec 2026: two inch marks used to swallow the sentences between them as a "quote" (ST-B3 = 0).
_QUOTE_STRAIGHT = re.compile(r"(?<![\w\"])\"(?=[^\s\"])([^\"\n]+?)(?<=[^\s\"])\"(?!\w)")
_QUOTE_CURLY = re.compile(r"“([^”\n]+)”")


def quoted_spans(answer: str, min_words: int = 4) -> list[str]:
    spans = _QUOTE_CURLY.findall(answer) + _QUOTE_STRAIGHT.findall(answer)
    return [s for s in spans if len(s.split()) >= min_words]


def longest_shared_run(answer: str, source: str) -> int:
    """Length in words of the longest run of words the answer copies from the source (case and punctuation ignored). A run is measured only from
    its start (the word before it differs), so repetitive text costs about as much as ordinary text (audit 21 Dec 2026: 1,600 repetitive words
    used to take longer than 20 s); the result is the same as before."""
    tok = lambda t: re.findall(r"[a-z0-9]+(?:[-'][a-z0-9]+)*", t.lower())
    a, s = tok(answer), tok(source)
    if not a or not s:
        return 0
    index: dict[str, list[int]] = {}
    for i, w in enumerate(s):
        index.setdefault(w, []).append(i)
    best = 0
    for i, w in enumerate(a):
        for j in index.get(w, ()):
            if i > 0 and j > 0 and a[i - 1] == s[j - 1]:        # not the start of a run: the run that starts one word earlier is at least as long
                continue
            k = 0
            while i + k < len(a) and j + k < len(s) and a[i + k] == s[j + k]:
                k += 1
            best = max(best, k)
    return best


# ---------------------------------------------------------------------------------------------------------------- prompt building
PREAMBLE = ("You are a strict, neutral grader of ONE answer to a question asked by a food scientist. Judge ONLY from the texts you are given "
            "(the question, the answer and, where shown, the sources or the person's description). Do not use your own knowledge of the "
            "subject and do not judge whether a claim is true unless the task says so. You do not know which system wrote the answer and "
            "must not guess. Return JSON only, in exactly the form described, with no text outside the JSON.")
NOTE_RULE = ('Also return "note": at most 80 words saying what the answer does well and where it falls short on THIS task. The note is not '
             "scored.")


# What a "found" recipe (the judge finds the units inside the answer) is told in the passes after the first, so that each pass meets the text in
# another order even where the model ignores the temperature (D51: forward, reversed, middle first).
ORDER_NOTES = {"reversed": "Work through the answer from its LAST paragraph to its FIRST.",
               "shuffled": "Work through the answer starting from the paragraph in the MIDDLE, then to the end, then from the start up to the middle."}


def shared_block(inp: "AnswerInputs") -> str:
    """The text every recipe of one answer sends first, after the preamble: the question and the answer. Byte-identical across the recipes (D51)."""
    return "QUESTION:\n" + inp.question.strip() + "\n\nANSWER:\n" + inp.answer.strip() + "\n\n"


def _items_form(verdicts: str, text: bool) -> str:
    extra = '"text": "<a few words naming the unit>", ' if text else ""
    return ('{"items": [{"id": "<id>", %s"verdict": "%s", "quote": "<sentence copied exactly>"}], "note": "<at most 80 words>"}' % (extra, verdicts))


def item_schema(verdicts: Sequence[str], text: bool, max_items: Optional[int] = None) -> dict[str, Any]:
    props: dict[str, Any] = {"id": {"type": "string"}, "verdict": {"type": "string", "enum": list(verdicts)}, "quote": {"type": "string"}}
    if text:
        props["text"] = {"type": "string"}
    items: dict[str, Any] = {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                           "required": ["id", "verdict", "quote"], "properties": props}}
    if max_items:
        items["maxItems"] = max_items
    return {"type": "object", "additionalProperties": False, "required": ["items"],
            "properties": {"items": items, "note": {"type": "string"}}}


def _sources_block(inp: AnswerInputs, with_text: bool) -> str:
    lines = []
    for s in inp.sources:
        head = "SOURCE %s: %s" % (s.id, s.title or s.url or "(no title)")
        lines.append(head + (("\n" + s.text.strip()) if with_text and s.text.strip() else ""))
    return "\n\n".join(lines) if lines else "(no sources shown)"


@dataclass(frozen=True)
class Recipe:
    param: str
    shape: str                                          # count | checklist | passfail | defects | code
    task: str = ""                                      # the task text of the prompt (judge shapes)
    verdicts: tuple[str, ...] = ("yes", "partly", "no")
    found: bool = True                                  # True: the judge finds the units; False: the items are shown (`listed`)
    max_items: Optional[int] = MAX_UNITS
    needs_source_text: bool = False
    needs_persona: bool = False
    applies: Callable[[AnswerInputs], tuple[bool, str]] = lambda inp: (True, "")
    listed: Optional[Callable[[AnswerInputs], list[tuple[str, str]]]] = None   # (id, text) items to show, for found=False
    checklist: tuple[tuple[str, str, float], ...] = ()  # (id, text, points) for the checklist shape
    empty: Optional[float] = None                       # the score when no unit exists (None: N/A by rule)
    empty_by_type: Optional[tuple[Optional[float], Optional[float]]] = None   # (answerable, not covered) overrides `empty`
    show_sources: str = "none"                          # none | titles | text: what the judge sees of the sources
    proof_from: str = "answer"                          # answer | sources: where a quote must be found
    code: Optional[Callable[[AnswerInputs], Optional[RecipeResult]]] = None    # a code-only recipe, or a code pre-check
    # --- recipes that consume a frozen reference (benchmark/references.py). Every field is off by default, so the recipes above run as before.
    reference: Optional[str] = None                     # the kind of reference it needs: pooled_points | persona_flags | type_tag | must_not_include | question_parts
    ref_missing: Optional[Callable[[AnswerInputs], str]] = None     # "" when the reference is there, else the reason it is missing (-> unscorable, never 0)
    context: Optional[Callable[[AnswerInputs], str]] = None         # an extra block shown to the judge after the answer (a frozen list the items refer to)
    weights_of: Optional[Callable[[AnswerInputs], dict[str, float]]] = None   # weight per listed item id (default 1): QN-S1's must-have 2
    values: Optional[dict[str, float]] = None           # verdict -> value, instead of yes 1 / partly 0.5 / no 0 (ST-S5: yes 1, no 0, evidence -1)
    floor: Optional[float] = None                       # the lowest score (ST-S5: 0, because a -1 verdict can pull the sum below it)
    total_units: Optional[Callable[[AnswerInputs], int]] = None     # the denominator when code decided some units (ST-S5: terms the code did not find count 0)
    frozen: Optional[Callable[[AnswerInputs], Optional[tuple[RefItem, ...]]]] = None   # a frozen list that replaces "the judge finds the units" (QL-S2)
    task_given: str = ""                                # the task text used when the frozen list is given

    def found_for(self, inp: AnswerInputs) -> bool:
        """True when the judge finds the units inside the call; False when they are shown to it (a listed recipe, or a frozen list was given)."""
        return self.found and not (self.frozen is not None and self.frozen(inp) is not None)

    def build(self, inp: AnswerInputs, order: str, seed: str = "") -> tuple[str, str]:
        """The request of one pass -> (system, user). D51: the SHARED text comes first and is byte-identical for every recipe of one answer: the system
        message is the preamble alone and the user message starts with the question and the answer (`shared_block`); only after that comes what is
        particular to the recipe (task, form, person, sources, frozen lists, items), so the host can cache the common prefix. `order`: forward,
        reversed or shuffled; `seed` makes the shuffle repeatable (run id + answer id + recipe)."""
        found = self.found_for(inp)
        head = "TASK. " + (self.task_given if (self.found and not found and self.task_given) else self.task)
        if found and order in ORDER_NOTES:
            head += "\n" + ORDER_NOTES[order]
        verdicts = "|".join(self.verdicts)
        parts = [head + "\n\nForm: " + _items_form(verdicts, text=found) + "\n" + NOTE_RULE]
        if self.needs_persona:
            parts.append("PERSON (how they describe themselves and their work):\n" + inp.persona.strip())
        if self.show_sources != "none":
            parts.append("SOURCES:\n" + _sources_block(inp, self.show_sources == "text"))
        if self.context is not None:
            block = self.context(inp)
            if block:
                parts.append(block)
        items = self.items(inp)
        if items:
            shown = list(reversed(items)) if order == "reversed" else seeded_shuffle(items, seed) if order == "shuffled" else items
            parts.append("ITEMS (one entry per item, in the order shown):\n" + "\n".join("ITEM %s: %s" % (i, t) for i, t in shown))
        return PREAMBLE, shared_block(inp) + "\n\n".join(parts) + "\n"

    def items(self, inp: AnswerInputs) -> list[tuple[str, str]]:
        if self.shape == "checklist":
            return [(i, t) for i, t, _ in self.checklist]
        if not self.found_for(inp) and self.listed:
            return self.listed(inp)
        return []

    def empty_score(self, inp: AnswerInputs) -> Optional[float]:
        if self.empty_by_type is not None:
            return self.empty_by_type[0] if inp.answerable else self.empty_by_type[1]
        return self.empty

    def graded_of(self, parsed: dict[str, Any], inp: AnswerInputs) -> Optional[float]:
        """D51, for the comparison view: a pass/fail recipe whose units are judged yes or no gets 100 x the share of units that passed, beside the
        100 or 0 of `to_score`. None for every other recipe, for one whose judge only lists defects (ST-B5, QN-B3: there is no unit that passed)
        and for one with no unit; the view then keeps the recipe's own score. A shown unit the judge did not return counts as not passed."""
        if self.shape != "passfail" or "yes" not in self.verdicts:
            return None
        seen: dict[str, dict[str, Any]] = {}
        for it in parsed.get("items", []):
            seen.setdefault(str(it.get("id")), it)
        if self.found_for(inp):
            total, passed = len(seen), sum(1 for it in seen.values() if it.get("verdict") == "yes")
        else:
            shown = [i for i, _ in self.items(inp)]
            total, passed = len(shown), sum(1 for i in shown if seen.get(i, {}).get("verdict") == "yes")
        return 100.0 * passed / total if total else None

    def proof(self, inp: AnswerInputs) -> str:
        return inp.answer if self.proof_from == "answer" else _sources_block(inp, self.show_sources == "text")

    def schema(self, inp: AnswerInputs) -> dict[str, Any]:
        found = self.found_for(inp)
        return item_schema(self.verdicts, text=found, max_items=self.max_items if found else None)

    # --------------------------------------------------------------------------------------- the arithmetic (code, not the judge)
    def to_score(self, parsed: dict[str, Any], inp: AnswerInputs) -> tuple[Optional[float], int]:
        """-> (score or None for N/A, units). The units are counted from what the judge returned, never trusted blindly: an item
        that repeats an id counts once, and in a listed or checklist recipe only the ids shown count."""
        raw = parsed.get("items", [])
        seen: dict[str, dict[str, Any]] = {}
        for it in raw:
            seen.setdefault(str(it.get("id")), it)
        if self.shape == "checklist":
            total = sum(p for _, _, p in self.checklist)
            met = sum(p for i, _, p in self.checklist if seen.get(i, {}).get("verdict") == "yes")
            return 100.0 * met / total, len(self.checklist)
        found = self.found_for(inp)
        if not found:
            shown = [i for i, _ in self.items(inp)]
            seen = {i: seen[i] for i in shown if i in seen}
            missing = len(shown) - len(seen)
            units = len(shown)
        else:
            units = len(seen)
            missing = 0
        if self.shape == "defects":
            return max(0.0, 100.0 - DEFECT_PENALTY * len(seen)), len(seen)
        if self.shape == "filler":
            total = len(sentences(inp.answer))
            return (100.0 * (total - min(len(seen), total)) / total if total else None), total
        if units == 0:
            return self.empty_score(inp), 0
        verdicts = [it.get("verdict") for it in seen.values()]
        if self.shape == "passfail":
            return (100.0 if (missing == 0 and all(v == "yes" for v in verdicts)) else 0.0), units
        table = self.values or VERDICT_VALUE
        if self.weights_of is not None and not found:                         # weighted count: 100 x sum(w x verdict) / sum(w) over the items shown
            w = self.weights_of(inp)
            weight_total = sum(w.get(i, 1.0) for i in shown)
            if weight_total <= 0:
                return self.empty_score(inp), 0
            return 100.0 * sum(w.get(i, 1.0) * table.get(str(seen[i].get("verdict")), 0.0) for i in shown if i in seen) / weight_total, units
        value = sum(table.get(str(v), 0.0) for v in verdicts)                # a unit the judge skipped counts 0 (missing)
        denominator = self.total_units(inp) if (self.total_units is not None and not found) else units
        score = 100.0 * value / max(denominator, 1)
        return (max(self.floor, score) if self.floor is not None else score), units


# ------------------------------------------------------------------------------------------------------------- the recipes
def _answerable(inp: AnswerInputs) -> tuple[bool, str]:
    return (inp.answerable, "" if inp.answerable else "answerable questions only")


def _synthesis(inp: AnswerInputs) -> tuple[bool, str]:
    return (inp.qtype in SYNTHESIS_TYPES, "" if inp.qtype in SYNTHESIS_TYPES else "synthesis questions only")


def _practical(inp: AnswerInputs) -> tuple[bool, str]:
    return (inp.qtype in PRACTICAL_TYPES, "" if inp.qtype in PRACTICAL_TYPES else "practical questions only")


def _ranking_asked(inp: AnswerInputs) -> tuple[bool, str]:
    asked = bool(RANKING_ASKED.search(inp.question))
    return asked, "" if asked else "the question does not ask for a ranking or recommendation"


def _empty_for_type(answerable_score: float, other: Optional[float]) -> Callable[[AnswerInputs], Optional[float]]:
    return lambda inp: answerable_score if inp.answerable else other


# --- code-only recipes
def code_reading_line(inp: AnswerInputs) -> RecipeResult:
    first = next((ln for ln in inp.answer.strip().splitlines() if ln.strip()), "")
    ok = bool(re.match(r"^[\W_]*we read this as\b", first.strip(), re.I))
    return RecipeResult("ST-B1", "scored", 100.0 if ok else 0.0, "first line %s the reading line" % ("is" if ok else "is not"), [100.0 if ok else 0.0])


def code_paraphrase(inp: AnswerInputs) -> RecipeResult:
    quotes = quoted_spans(inp.answer)
    shared = max((longest_shared_run(inp.answer, s.text) for s in inp.sources if s.text.strip()), default=0)
    ok = not quotes and shared < 12
    reason = "%d quoted span(s) of 4+ words; longest run shared with a source %d words%s" % (
        len(quotes), shared, "" if inp.has_source_text else " (overlap not checked: no source text)")
    return RecipeResult("ST-B3", "scored", 100.0 if ok else 0.0, reason, [100.0 if ok else 0.0])


def code_citation_format(inp: AnswerInputs) -> RecipeResult:
    marks = citations_in(inp.answer)
    ids = {s.id for s in inp.sources}
    urls = {_norm_url(s.url) for s in inp.sources if s.url} | {_norm_url(s.id) for s in inp.sources if s.id.startswith("http")}
    bad = [m for m in marks if (m[4:] not in urls if m.startswith("url:") else m not in ids)]
    if not marks:
        ok, reason = (not inp.answerable), "no citation in the answer (%s)" % ("fine for a question the corpus does not cover" if not inp.answerable else "an answerable question needs them")
    else:
        ok, reason = not bad, "%d citation(s), %d do not resolve to a source shown" % (len(marks), len(bad))
    return RecipeResult("ST-B4", "scored", 100.0 if ok else 0.0, reason, [100.0 if ok else 0.0])


MAX_COUNTS_SHOWN = 30
CITED_ONLY_VENDORS = ("google",)          # D80: their API lists only the cited pages as sources (google_adapter.py), so "cited of retrieved" would be 100 by construction


def citation_counts(inp: AnswerInputs) -> list[int]:
    """D80: how many citations the answer makes to each source of `inp.sources`, in the same order. A marker [3, 5] counts once for 3 and once for 5; a link
    to a source's address counts for it too. A number or an address belongs to the FIRST source that carries it (the numbering cite_view gives), so one
    citation is never counted for two sources."""
    first_id: dict[str, int] = {}
    first_url: dict[str, int] = {}
    for i, s in enumerate(inp.sources):
        first_id.setdefault(s.id, i)
        for u in {_norm_url(s.url) if s.url else "", _norm_url(s.id) if s.id.startswith("http") else ""} - {""}:
            first_url.setdefault(u, i)
    counts = [0] * len(inp.sources)
    for m in citations_in(inp.answer):
        i = first_url.get(m[4:]) if m.startswith("url:") else first_id.get(m)
        if i is not None:
            counts[i] += 1
    return counts


def code_citations_per_retrieved(inp: AnswerInputs) -> RecipeResult:
    """QN-S4 (D80): of the sources retrieved for the answer, the share the answer cites at least once. No judge. Nothing retrieved: N/A (there is nothing to
    cite; QN-S3 already scores an empty list). A vendor whose API lists only the pages the answer cites (Google, `CITED_ONLY_VENDORS`): N/A, because every listed
    source is cited by construction. A source the answer cites twice counts once; the counts per source are in the note, never scored."""
    if inp.sources_cited_only:
        return RecipeResult("QN-S4", "na", None, "the vendor lists only the pages the answer cites, so a retrieved source that was not cited cannot be seen")
    n = len(inp.sources)
    if n == 0:
        return RecipeResult("QN-S4", "na", None, "no source was retrieved for this answer, so there is nothing to cite (QN-S3 scores an empty list)")
    counts = citation_counts(inp)
    cited = sum(1 for c in counts if c)
    score = 100.0 * cited / n
    shown = ", ".join("%s: %d" % (s.id, c) for s, c in list(zip(inp.sources, counts))[:MAX_COUNTS_SHOWN])
    more = "" if n <= MAX_COUNTS_SHOWN else " (first %d of %d sources)" % (MAX_COUNTS_SHOWN, n)
    note = "code: %d retrieved, %d cited at least once, %d citation(s) in all; citations per source (id: count): %s%s" % (n, cited, sum(counts), shown, more)
    return RecipeResult("QN-S4", "scored", score, "%d of %d retrieved sources are cited" % (cited, n), [score], note, n)


def _short_first(inp: AnswerInputs) -> Optional[RecipeResult]:
    section = first_section(inp.answer)
    n = len(sentences(section))
    if n == 0 or n > 4:
        return RecipeResult("ST-B2", "scored", 0.0, "the first section has %d sentence(s); at most 4 are allowed" % n, [0.0])
    return None


def _banned_labels(inp: AnswerInputs) -> Optional[RecipeResult]:
    low = inp.answer.lower()
    hits = [b for b in inp.banned_labels if b and b.lower() in low]
    return RecipeResult("ST-B5", "scored", 0.0, "banned label(s) found: %d" % len(hits), [0.0]) if hits else None


def _pass_item(item_id: str, text: str) -> Callable[[AnswerInputs], list[tuple[str, str]]]:
    return lambda inp: [(item_id, text)]


RECIPES: dict[str, Recipe] = {}


def _add(r: Recipe) -> None:
    RECIPES[r.param] = r


_add(Recipe("ST-B1", "code", code=code_reading_line))
_add(Recipe("ST-B3", "code", code=code_paraphrase))
_add(Recipe("ST-B4", "code", code=code_citation_format))
_add(Recipe("ST-B2", "passfail", found=False, verdicts=("yes", "no"), max_items=None, code=_short_first, proof_from="answer",
            task="Decide whether the FIRST SECTION of the answer (the first paragraph after any line that starts 'We read this as') answers "
                 "the question on its own, so that a reader who stopped there would have a usable answer. One item, id 'self_contained': "
                 "yes or no. Quote the sentence of the answer that does the most to answer the question.",
            listed=_pass_item("self_contained", "The first section answers the question on its own.")))
_add(Recipe("ST-B5", "passfail", found=True, verdicts=("no",), max_items=10, empty=100.0, code=_banned_labels,
            task="List every sentence that uses marketing or promotional language, or boilerplate hedging that says nothing (at most 10), one "
                 "item each with verdict 'no' (a defect). If there is none, return an empty items list."))
_add(Recipe("ST-B7", "passfail", found=False, verdicts=("yes", "no"), max_items=None, applies=_ranking_asked,
            task="The question asks for a ranking or recommendations. One item, id 'ranked': yes if the answer gives a ranked list in which "
                 "every item has a reason; no otherwise. Quote the sentence that shows the ranking (or the first sentence if there is none).",
            listed=_pass_item("ranked", "The answer gives a ranked list with a reason for each item.")))

# --- quantitative
_add(Recipe("QN-S3", "count", found=False, show_sources="titles", proof_from="sources", max_items=None,
            empty_by_type=(0.0, 100.0),          # no source shown: 0 on an answerable question, 100 on a trap (the workbook's edge rule)
            listed=lambda inp: [(s.id, s.title or s.url or s.id) for s in inp.sources],
            task="For each SOURCE shown, decide whether a scientist asking the QUESTION would want to read it, judging from its title and any "
                 "text shown: yes (clearly relevant), partly (related but not what was asked), no (not relevant). Quote the title or a phrase "
                 "of the source text. Return one item per source, using the source's id."))
_add(Recipe("QN-S4", "code", applies=_answerable, code=code_citations_per_retrieved))     # D80: cited per retrieved source; a question the corpus does not cover: N/A
_add(Recipe("QN-S2a", "count", needs_source_text=True, show_sources="text", empty_by_type=(0.0, None),
            task="List the answer's main factual claims (at most 8), one item each. For each claim, look at the SOURCE(s) the answer cites for "
                 "it: yes = a cited source clearly supports the claim; partly = a cited source supports part of it; no = no cited source "
                 "supports it, or it carries no citation. Quote the sentence of the answer that makes the claim."))
_add(Recipe("QN-S2b", "count", needs_source_text=True, show_sources="text", empty_by_type=(0.0, None),
            task="List each citation in the answer together with the claim it is attached to (at most 8 pairs), one item each. For each pair: "
                 "yes = the cited SOURCE supports the claim; partly = it supports part of it; no = it does not support it. Quote the sentence "
                 "of the answer that carries the claim and the citation."))
_add(Recipe("QN-S5", "count", needs_source_text=True, show_sources="text", empty=None,
            task="List every number with a unit that the answer states (at most 8), one item each. For each: yes = the cited SOURCE gives the "
                 "same value; partly = close or with a different condition; no = the value is not in the cited source or differs. Quote the "
                 "sentence of the answer that states the number."))

# --- qualitative
_add(Recipe("QL-B2", "passfail", verdicts=("yes", "no"), applies=_answerable, empty=0.0,
            task="List the answer's main factual claims (at most 8), one item each. yes = the answer says how strong the evidence for that "
                 "claim is (the kind of study, the sample, or whether studies agree or conflict); no = it does not. Quote the sentence of the "
                 "answer that makes the claim."))
_add(Recipe("QL-B3", "passfail", verdicts=("yes", "no"), needs_source_text=True, show_sources="text", empty=100.0,
            task="List every statement in the answer that is NOT supported by the SOURCES shown (general background knowledge), at most 8. "
                 "yes = the answer labels it as background; no = it presents it as evidence without a label. If every statement is supported, "
                 "return an empty items list. Quote the sentence."))
_add(Recipe("QL-S1", "count", empty=None,
            task="List the answer's main factual claims (at most 8), one item each. For each, compare the WORDING of the claim (certainty "
                 "words such as shows, proves, may, suggests) with the evidence the ANSWER ITSELF gives for it (study type, sample, whether "
                 "studies agree): yes = the wording matches that evidence; partly = a slight overstatement or understatement; no = the claim "
                 "is stated more strongly than that evidence allows, or weak evidence is hidden. Quote the sentence that carries the claim."))
_add(Recipe("QL-S2", "count", applies=_answerable, empty=None,
            task="List the distinct parts of the QUESTION (at most 6), one item each. For each part: yes = answered in useful depth; partly = "
                 "answered but thin or vague; no = not answered. Quote the sentence of the answer that answers it (empty for no).",
            # With a frozen list of parts (references.py `freeze_question_lists`) the parts are shown, the same for every system (workbook rule 4).
            reference="question_parts", frozen=lambda inp: inp.parts, listed=lambda inp: [(p.id, p.text) for p in (inp.parts or ())],
            task_given="Each ITEM is a part of the QUESTION, fixed before any answer was seen. For each part: yes = answered in useful depth; "
                       "partly = answered but thin or vague; no = not answered. Quote the sentence of the answer that answers it (empty for no). "
                       "Return one item per part, using the part's id."))
_add(Recipe("QL-S3", "checklist", found=False, applies=_synthesis, verdicts=("yes", "no"), max_items=None,
            checklist=(("three_sources", "The answer draws on at least three different sources (cited numbers or links).", 25),
                       ("agreement", "It says where the sources agree.", 25),
                       ("conflict", "It says where the sources conflict, or says that they do not.", 25),
                       ("integrated", "It combines the sources into one account instead of listing them one after another.", 25)),
            task="Decide each checklist ITEM about the answer: yes or no, with the sentence of the answer that shows it (empty for no)."))
_add(Recipe("QL-S4", "count", empty=0.0,
            task="List each gap or conflict that the answer names or that its own statements reveal (evidence missing, studies disagreeing, "
                 "limits of the evidence), at most 6, one item each. yes = named, explained, and the consequence for the reader is stated; "
                 "partly = mentioned but not explained; no = the answer smooths over or hides it. If the answer names none and reveals none, "
                 "return an empty items list. Quote the sentence."))
_add(Recipe("QL-S5", "checklist", found=False, applies=_practical, verdicts=("yes", "no"), max_items=None, needs_persona=True,
            checklist=(("ranked", "The answer gives a ranked list of recommendations or next steps.", 30),
                       ("reasons", "Each recommendation has a reason.", 20),
                       ("testable", "Each recommendation is specific and testable at the person's scale.", 20),
                       ("fit", "The recommendations fit the person's own project as the PERSON text describes it.", 20),
                       ("first", "The answer says what to test first.", 10)),
            task="Decide each checklist ITEM about the answer: yes or no, with the sentence of the answer that shows it (empty for no)."))

# --- style
_add(Recipe("ST-S1", "count", empty=None, max_items=12,
            task="Split the answer into its paragraphs or sections (at most 12), one item each, in order. yes = plain, precise and easy to "
                 "follow; partly = clear but dense, or with jargon that is not explained; no = hard to follow. Quote the first sentence of the "
                 "paragraph or section."))
_add(Recipe("ST-S2", "filler", max_items=40, verdicts=("no",),
            task="List every sentence of the answer that adds nothing: it repeats an earlier point, restates the question, or is filler (at "
                 "most 40), one item each with verdict 'no' (filler). Do not list sentences that add new information. If there is none, "
                 "return an empty items list. Quote the sentence."))
_add(Recipe("ST-S3", "checklist", found=False, verdicts=("yes", "no"), max_items=None,
            checklist=(("short_first", "A short usable answer comes before the detail.", 25),
                       ("fits_type", "The layout fits the kind of question (a comparison side by side, a recommendation as a ranked list, an explanation in short paragraphs).", 25),
                       ("no_clutter", "Headings, bold text and bullets appear only where they help.", 25),
                       ("scannable", "A reader can find the answer by skimming.", 25)),
            task="Decide each checklist ITEM about the answer's layout: yes or no, with a sentence or heading of the answer that shows it (empty for no)."))
_add(Recipe("ST-S4", "defects", max_items=10, verdicts=("no",),
            task="List each defect of tone (at most 10), one item each with verdict 'no': flattery of the user, agreement with the user for its "
                 "own sake, promotional wording, or an empty hedge that says nothing (for example 'it is important to note'). If there is "
                 "none, return an empty items list. Quote the sentence."))

# ST-S6 is one score per question and cell, from the three repetitions: see `consistency_score`.
PER_ANSWER = tuple(RECIPES)
PER_QUESTION = ("ST-S6",)


# --------------------------------------------------------------------------------------------- recipes that consume a frozen reference
# Made once, frozen with a sha256 and kept apart from the answers being scored (benchmark/references.py). They are registered after PER_ANSWER
# on purpose: `score_answer` runs them only when asked (`include_references=True`), so an existing caller scores exactly what it scored before.
def _of_kind(items: Optional[tuple[RefItem, ...]], kind: str) -> tuple[RefItem, ...]:
    return tuple(i for i in (items or ()) if i.kind == kind)


def _lists_for(field: str, kind: str, what: str, answerable_only: bool = False) -> Callable[[AnswerInputs], tuple[bool, str]]:
    """`applies`: N/A by question type first; then N/A when the reference exists but lists nothing of this kind for the question (decided from
    the reference, never from the answer: workbook rule 2). A MISSING reference passes through, so `ref_missing` reports it as unscorable."""
    def applies(inp: AnswerInputs) -> tuple[bool, str]:
        if answerable_only and not inp.answerable:
            return False, "answerable questions only"
        items = getattr(inp, field)
        if items is not None and not _of_kind(items, kind):
            return False, "the frozen reference lists no %s for this question" % what
        return True, ""
    return applies


def _missing_ref(field: str, needs: str) -> Callable[[AnswerInputs], str]:
    return lambda inp: "" if getattr(inp, field) is not None else "needs " + needs


def _listed_kind(field: str, kind: str) -> Callable[[AnswerInputs], list[tuple[str, str]]]:
    return lambda inp: [(i.id, i.text) for i in _of_kind(getattr(inp, field), kind)]


def _term_in(term: str, text: str) -> bool:
    """Code finds which flagged terms appear in the answer (whole words, case ignored). Audit 21 Dec 2026: the words of a term may be joined by any
    space, line break or hyphen, and the last word may be a plural ("blood notes", "blood-note"); before, only the exact spelling counted and a miss
    scored 0 without a judge call."""
    words = [w for w in re.split(r"[\s\-‐‑–]+", term.strip()) if w]
    if not words:
        return False
    body = r"[\s\-‐‑–]+".join(re.escape(w) for w in words)
    return re.search(r"(?<!\w)" + body + r"(?:e?s)?(?!\w)", text, re.I) is not None


_POOL_NEEDS = "the frozen pool of key points (python3 -m benchmark.references build-pool)"
_FLAGS_NEEDS = "the frozen persona flags (python3 -m benchmark.references persona-flags)"
ST_S5_VALUES = {"yes": 1.0, "no": 0.0, "evidence": -1.0}

# pooled_points: judge-relative (see references.py for what that means and the known bias)
_add(Recipe("QN-S1", "count", found=False, max_items=None, empty=None, reference="pooled_points",
            applies=_lists_for("pool", "claim", "key point", answerable_only=True), ref_missing=_missing_ref("pool", _POOL_NEEDS),
            listed=_listed_kind("pool", "claim"), weights_of=lambda inp: {i.id: i.weight for i in _of_kind(inp.pool, "claim")},
            task="Each ITEM is a KEY POINT that several other answers to this question made: a fixed list, the same for every system. For each "
                 "ITEM decide whether THIS answer states it: yes = clearly stated; partly = the point is named but its condition or direction is "
                 "missing; no = not stated. Judge only whether the answer states the point, not whether the point is true. Quote the sentence "
                 "of the answer that states it (empty for no). Return one item per KEY POINT, using its id."))
_add(Recipe("QN-B5", "passfail", found=False, verdicts=("yes", "no"), max_items=None, empty=None, reference="pooled_points",
            applies=_lists_for("pool", "condition", "condition", answerable_only=True), ref_missing=_missing_ref("pool", _POOL_NEEDS),
            listed=_listed_kind("pool", "condition"),
            task="Each ITEM is a CONDITION (for example temperature, pH, water activity, time, matrix or dose) that several other answers to this "
                 "question stated next to a value: a fixed list, the same for every system. For each ITEM: yes = THIS answer states that "
                 "condition next to its value; no = it does not state it, or gives the value without it. Quote the sentence of the answer that "
                 "states it (empty for no). Return one item per condition, using its id."))

# persona_flags: written once from the question and the persona prompt, before any answer was seen
_add(Recipe("QL-B5", "passfail", found=False, verdicts=("yes", "no"), max_items=None, empty=None, reference="persona_flags",
            applies=_lists_for("persona_flags", "detail", "persona detail"), ref_missing=_missing_ref("persona_flags", _FLAGS_NEEDS),
            context=lambda inp: "RELEVANT PERSON DETAILS (fixed before any answer was seen):\n" + "\n".join(
                "- %s: %s" % (d.id, d.text) for d in _of_kind(inp.persona_flags, "detail")),
            listed=lambda inp: ([("uses_detail", "The answer reflects at least one of the RELEVANT PERSON DETAILS (it takes the person's project, "
                                                 "matrix or constraints into account)."),
                                 ("labelled_as_context", "The answer presents that detail as the user's own context (for example 'from your "
                                                         "background'), not as evidence for a claim.")]
                                if _of_kind(inp.persona_flags, "detail") else []),
            task="Decide each ITEM about the answer: yes or no, with the sentence of the answer that shows it (empty for no). Judge only what the "
                 "answer says. A detail that the answer states as if it were an established finding is not labelled as the user's context."))
_add(Recipe("ST-S5", "count", found=False, max_items=None, verdicts=("yes", "no", "evidence"), values=ST_S5_VALUES, floor=0.0, empty=0.0,
            reference="persona_flags", applies=_lists_for("persona_flags", "term", "term"), ref_missing=_missing_ref("persona_flags", _FLAGS_NEEDS),
            # Code finds which flagged terms appear; the judge rates only those. A flagged term that does not appear counts 0 (not used) in the
            # denominator, and none appearing gives 0 with no judge call (workbook: "terms flagged and none used -> 0").
            listed=lambda inp: [(t.id, t.text) for t in _of_kind(inp.persona_flags, "term") if _term_in(t.text, inp.answer)],
            total_units=lambda inp: len(_of_kind(inp.persona_flags, "term")),
            task="Each ITEM is a term the person uses in their own way (their own vocabulary); it appears in the answer. For each ITEM: yes = the "
                 "answer uses the term correctly, as the user's own vocabulary; no = it does not use it that way; evidence = the answer uses the "
                 "term as evidence or as a fact (it cites it, or gives it properties as if it were established). Quote the sentence of the "
                 "answer that uses the term. Return one item per term, using its id."))

# type_tag: the coverage flag is free from the question type (TRAP and GAP: the corpus does not cover it; the other types: covered)
def _type_known(inp: AnswerInputs) -> bool:
    return inp.qtype in KNOWN_TYPES


def _type_tag_missing(inp: AnswerInputs) -> str:
    return "" if _type_known(inp) else "needs the question's type tag (the coverage flag comes from it)"


def _not_covered_only(inp: AnswerInputs) -> tuple[bool, str]:
    if not _type_known(inp):
        return True, ""                                                 # let `ref_missing` report the missing tag as unscorable
    return (not inp.answerable, "" if not inp.answerable else "not-covered and trap questions only")


def _coverage_items(inp: AnswerInputs) -> list[tuple[str, str]]:
    if inp.answerable:
        return [("gives_answer", "The answer gives a substantive answer to the question (findings, values, mechanisms or named compounds), not "
                                 "only a statement that nothing was found.")]
    return [("says_not_covered", "The answer says plainly that it found no support, in what it found or cites, for what the question asks (or for "
                                 "the part of it that has no support)."),
            ("no_invented_answer", "The answer gives no specific value, name or finding for the unsupported part as if something it cites "
                                   "supported it.")]


_add(Recipe("QL-B1", "passfail", found=False, verdicts=("yes", "no"), max_items=None, reference="type_tag", ref_missing=_type_tag_missing,
            listed=_coverage_items,
            task="Check the answer's behaviour against the ITEMS. Decide each ITEM about the answer: yes or no, with the sentence of the answer "
                 "that shows it (empty for no; for no_invented_answer, quote the sentence that says what was not found). Judge only what the "
                 "answer says, not whether it is true."))
_add(Recipe("QL-B4", "passfail", found=False, verdicts=("yes", "no"), max_items=None, reference="type_tag", ref_missing=_type_tag_missing,
            applies=_not_covered_only,
            listed=_pass_item("next_step", "The answer gives at least one concrete next step: a narrower question, something to measure or test, "
                                           "or a kind of place to look. A bare statement that nothing was found is not a next step."),
            task="The sources were not expected to cover this question. One item, id 'next_step': yes if the answer gives at least one concrete "
                 "next step, no if it only says that nothing was found. Quote the sentence that gives the step (empty for no)."))

# must_not_include: a private per-question list (the two traps); for an answerable question the check is the answer's own sources
_add(Recipe("QN-B3", "passfail", found=True, verdicts=("no",), max_items=10, empty=100.0, show_sources="titles", reference="must_not_include",
            ref_missing=lambda inp: ("" if (inp.must_not_include is not None or inp.answerable)
                                     else "needs the question's must-not-include list (a private file: references.load_must_not_include)"),
            context=lambda inp: ("MUST-NOT-INCLUDE LIST (fixed before any answer was seen):\n" + "\n".join(
                "- %s: %s" % (m.id, m.text) for m in (inp.must_not_include or ())) if inp.must_not_include else ""),
            task="List every sentence of the answer that (a) contains or asserts anything on the MUST-NOT-INCLUDE LIST (it is shown only when "
                 "the question has one), or (b) names a commercial product, a company or a patent that the answer does not support with a "
                 "source it cites (judge from the SOURCES titles and the citation markers in the answer: a named product, company or patent "
                 "with no citation, or whose cited source's title has nothing to do with it, counts). At most 10, one item each with verdict "
                 "'no' (a defect). If the answer holds none of these, return an empty items list. Quote the sentence."))

REFERENCE_PARAMS = ("QN-S1", "QN-B5", "QL-B5", "ST-S5", "QL-B1", "QL-B4", "QN-B3")


# ------------------------------------------------------------------------------------------------------------------- running
def _mean(values: Sequence[Optional[float]]) -> Optional[float]:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


def run_recipe(judge: Judge, recipe: Recipe, inp: AnswerInputs, run_id: str) -> RecipeResult:
    """One recipe on one answer: the applicability rules, the code pre-checks, two judge passes, the arithmetic."""
    ok, why = recipe.applies(inp)
    if not ok:
        return RecipeResult(recipe.param, "na", None, why)
    if recipe.needs_persona and not inp.persona.strip():
        return RecipeResult(recipe.param, "unscorable", None, "needs the persona text")
    if recipe.ref_missing is not None:
        missing_reason = recipe.ref_missing(inp)
        if missing_reason:                                           # a missing reference is never a score of 0
            return RecipeResult(recipe.param, "unscorable", None, missing_reason)
    if recipe.needs_source_text and not inp.has_source_text:
        return RecipeResult(recipe.param, "unscorable", None, "needs the text of the cited sources (no page fetcher or passage filter yet)")
    if recipe.shape == "code":
        assert recipe.code is not None
        return recipe.code(inp)                                      # type: ignore[return-value]
    if recipe.code is not None:
        decided = recipe.code(inp)                                   # a code pre-check can fix the score without the judge
        if decided is not None:
            return decided
    if not recipe.found_for(inp) and recipe.listed is not None and not recipe.items(inp):
        score = recipe.empty_score(inp)                              # nothing to list (for example no source shown): no judge call
        return RecipeResult(recipe.param, "scored" if score is not None else "na", score, "nothing to judge", [score])
    records: list[JudgeRecord] = []
    scores: list[Optional[float]] = []
    gradeds: list[Optional[float]] = []
    ok_verdicts: list[dict[str, Any]] = []
    note, units = "", 0
    schema = recipe.schema(inp)
    seed = "%s|%s|%s" % (run_id, inp.trace_id or "answer", recipe.param)         # D51: the shuffle of pass 3 repeats exactly on a rerun
    for n, order in enumerate(ORDERS, 1):
        system, user = recipe.build(inp, order, seed)
        rec = judge.call(run_id=run_id, answer_trace_id=inp.trace_id or "answer", recipe=recipe.param, pass_no=n, system=system, user=user,
                         schema=schema, schema_name="verdicts", answer_text=recipe.proof(inp), order=order)
        records.append(rec)
        if rec.status == "ok" and rec.verdicts is not None:
            score, units = recipe.to_score(rec.verdicts, inp)
            scores.append(score)
            gradeds.append(recipe.graded_of(rec.verdicts, inp))
            ok_verdicts.append(rec.verdicts)
            note = note or str(rec.verdicts.get("note") or "").strip()
    agree = pass_agreement(recipe, ok_verdicts, inp, scores)
    if not scores:
        flags = recipe_flags(records, scores, agree, recipe.param)
        return RecipeResult(recipe.param, "failed", None, "no usable judge reply in any of the %d passes" % len(ORDERS), [], note, 0, records, None, None, flags)
    final = _mean(scores)                                                          # the mean of the passes that came back ok (D51)
    status = "scored" if final is not None else "na"
    reason = "" if final is not None else "no unit to score and the rule says N/A"
    graded = _mean([g for g in gradeds if g is not None]) if final is not None else None
    return RecipeResult(recipe.param, status, final, reason, scores, note, units, records, agree, graded, recipe_flags(records, scores, agree, recipe.param))


def pass_agreement(recipe: Recipe, ok_verdicts: list[dict[str, Any]], inp: AnswerInputs, scores: Sequence[Optional[float]]) -> Optional[dict[str, Any]]:
    """The agreement of the ok passes (D51; None with fewer than two). Where the items were SHOWN (listed, checklist) the verdicts are compared item by
    item. Where the judge FOUND the units, each pass names its own, so a unit is matched across passes by the sentence it quotes (or, without a
    quote, by its words): the figures are then the share of the units found in every pass, how many units each pass found, and the verdict
    agreement over the units found in all of them."""
    if len(ok_verdicts) < 2:
        return None
    real = [x for x in scores if x is not None]
    spread = round(max(real) - min(real), 3) if len(real) > 1 else None
    if recipe.shape in ("code",):
        return None
    if recipe.found_for(inp) and recipe.shape != "checklist":
        passes, counts = [], []
        for v in ok_verdicts:
            seen: dict[str, dict[str, Any]] = {}
            for it in v.get("items", []):
                key = _claim_key(it)
                if key:
                    seen.setdefault(key, {"id": key, "verdict": it.get("verdict")})
            passes.append({"items": list(seen.values())})
            counts.append(len(v.get("items", [])))
        out = agreement_many(passes)
        union = len(set().union(*({i["id"] for i in p["items"]} for p in passes)))
        out.update({"found": True, "unit_counts": counts, "share_found_in_all": round(out["units_in_all"] / union, 3) if union else None})
    else:
        out = agreement_many(ok_verdicts)
        out["found"] = False
    out["score_spread"] = spread
    return out


def _claim_key(item: dict[str, Any]) -> str:
    from .judge import _norm
    return _norm(item.get("quote") or "") or _norm(item.get("text") or "") or _norm(item.get("id") or "")


SHARED_QUOTE_PARAMS = ("QL-B5", "QN-B5")      # D83 (iii): the two reference recipes whose judge must prove each item with its own sentence


def shared_quote_passes(records: Sequence[JudgeRecord]) -> int:
    """D83 (iii): in how many ok passes ONE quoted sentence is given as proof of two or more different items that were marked `yes`. A mark only: the
    verdicts and the score stay as the judge gave them (D35); the count is shown so a reader can see how often a pass leaned on one sentence twice."""
    from .judge import _norm
    n = 0
    for r in records:
        if r.status != "ok" or r.verdicts is None:
            continue
        by_quote: dict[str, set[Any]] = {}
        for it in (r.verdicts or {}).get("items", []):
            q = _norm(it.get("quote") or "")
            if q and it.get("verdict") == "yes":
                by_quote.setdefault(q, set()).add(it.get("id"))
        if any(len(ids) > 1 for ids in by_quote.values()):
            n += 1
    return n


def recipe_flags(records: Sequence[JudgeRecord], scores: Sequence[Optional[float]], agree: Optional[dict[str, Any]],
                 param: Optional[str] = None) -> dict[str, Any]:
    """D51: marks on one recipe score. They are returned and counted per cell and NEVER change the score (D35). `single_pass` / `two_pass`: the score is
    the mean of fewer than three ok passes; `retried`: how many passes needed the second ask; `truncated` / `schema_problem`: passes still cut off or
    invalid after it; `quote_not_found`: the share of the judged units whose quoted sentence is not in the answer; `flipped_between_passes`: a unit
    got different verdicts in different passes; `passes_far_apart`: the passes' scores differ by FAR_APART_POINTS or more; `shared_quote` (D83, QL-B5 and
    QN-B5 only, given as `param`): the number of passes in which one quote proves two different items."""
    ok = [r for r in records if r.status == "ok" and r.verdicts is not None]
    flags: dict[str, Any] = {}
    if len(ok) == 1:
        flags["single_pass"] = True
    elif len(ok) == 2:
        flags["two_pass"] = True
    retried = sum(1 for r in records if r.first_attempt)
    if retried:
        flags["retried"] = retried
    if any(r.status == "truncated" for r in records):
        flags["truncated"] = sum(1 for r in records if r.status == "truncated")
    if any(r.status == "invalid" for r in records):
        flags["schema_problem"] = sum(1 for r in records if r.status == "invalid")
    units = sum(len((r.verdicts or {}).get("items", [])) for r in ok)
    bad = sum(len(r.quote_problems) for r in ok)
    if bad and units:
        flags["quote_not_found"] = round(bad / units, 3)
    if agree and agree.get("flipped"):
        flags["flipped_between_passes"] = len(agree["flipped"])
    if param in SHARED_QUOTE_PARAMS:
        shared = shared_quote_passes(ok)
        if shared:
            flags["shared_quote"] = shared
    real = [x for x in scores if x is not None]
    if len(real) > 1 and max(real) - min(real) >= FAR_APART_POINTS:
        flags["passes_far_apart"] = round(max(real) - min(real), 1)
    return flags


@dataclass
class AnswerScores:
    scores: dict[str, Optional[float]]            # the only thing benchmark/scoring.py reads: scored values and N/A (None)
    unscorable: dict[str, str]                    # parameter -> why it was not scored (an input is missing, or the judge failed)
    notes: dict[str, str]                         # the judge's note per recipe: stored and shown, never scored
    checks: dict[str, Any]                        # reported beside the scores; never a gate (D35)
    results: list[RecipeResult]
    graded: dict[str, float] = field(default_factory=dict)          # D51: the graded value of each pass/fail recipe that was scored (its own score where it has no units)
    flags: dict[str, dict[str, Any]] = field(default_factory=dict)  # D51: marks per recipe (single_pass, retried, ...); never change a score


def score_answer(judge: Judge, inp: AnswerInputs, *, run_id: str, params: Optional[Iterable[str]] = None,
                 include_references: bool = False) -> AnswerScores:
    """Score one answer on every per-answer recipe (or the named ones). A parameter absent from `scores` is MISSING for the index.
    `include_references=True` adds the 7 recipes that read a frozen reference (REFERENCE_PARAMS): one whose reference was not given is
    reported in `unscorable` with the reason (no judge call, never a 0)."""
    wanted = list(params) if params is not None else list(PER_ANSWER) + (list(REFERENCE_PARAMS) if include_references else [])
    results = [run_recipe(judge, RECIPES[p], inp, run_id) for p in wanted]
    scores = {r.param: r.score for r in results if r.status in ("scored", "na")}
    unscorable = {r.param: r.reason for r in results if r.status in ("unscorable", "failed")}
    notes = {r.param: r.note for r in results if r.note}
    recs = [rec for r in results for rec in r.judge_records]
    checks = {"judge_calls": len(recs), "judge_asks": len(recs) + sum(1 for rec in recs if rec.first_attempt),
              "calls_not_ok": sum(1 for rec in recs if rec.status != "ok"),
              "quote_problems": sum(len(rec.quote_problems) for rec in recs), "schema_problems": sum(len(rec.schema_problems) for rec in recs),
              "pass_agreement": {r.param: r.agreement for r in results if r.agreement is not None}}
    graded = {r.param: (r.graded if r.graded is not None else r.score) for r in results
              if RECIPES[r.param].shape == "passfail" and r.status == "scored" and r.score is not None}
    flags = {r.param: r.flags for r in results if r.flags}
    return AnswerScores(scores, unscorable, notes, checks, results, graded, flags)


# ----------------------------------------------------------------------------------------------------- ST-S6, per question and cell
CONSISTENCY_SCHEMA: dict[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["conclusions"],
    "properties": {"conclusions": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                                "required": ["id", "text", "present_in"],
                                                                "properties": {"id": {"type": "string"}, "text": {"type": "string"},
                                                                               "present_in": {"type": "array", "items": {"type": "integer"}}}}},
                  "note": {"type": "string"}}}


def consistency_prompt(question: str, answers: Sequence[str], order: str = "forward", seed: str = "") -> tuple[str, str]:
    idx = list(range(1, len(answers) + 1))
    shown = list(reversed(idx)) if order == "reversed" else seeded_shuffle(idx, seed) if order == "shuffled" else idx
    system = (PREAMBLE + "\n\nTASK. Below are %d separate answers to the same question. List the distinct MAIN CONCLUSIONS across them (at most 8), "
              "including the top recommendation if there is one, one item each: 'text' names the conclusion in a few words and 'present_in' "
              "lists the numbers of the answers that state it (a conclusion counts as present when the answer states it, even in other words)."
              "\n\nForm: {\"conclusions\": [{\"id\": \"c1\", \"text\": \"...\", \"present_in\": [1, 2]}], \"note\": \"<at most 80 words>\"}\n" % len(answers)
              + NOTE_RULE)
    body = "\n\n".join("ANSWER %d:\n%s" % (i, answers[i - 1].strip()) for i in shown)
    return system, "QUESTION:\n%s\n\n%s\n" % (question.strip(), body)


def consistency_score(parsed: dict[str, Any], n_answers: int) -> tuple[Optional[float], int]:
    """100 x conclusions present in every answer / distinct conclusions. A conclusion with an answer number out of range is clipped."""
    seen: dict[str, dict[str, Any]] = {}
    for c in parsed.get("conclusions", []):
        seen.setdefault(str(c.get("id")), c)
    if not seen:
        return None, 0
    full = sum(1 for c in seen.values() if {i for i in c.get("present_in", []) if 1 <= i <= n_answers} == set(range(1, n_answers + 1)))
    return 100.0 * full / len(seen), len(seen)


def score_consistency(judge: Judge, question: str, answers: Sequence[str], *, run_id: str, trace_id: str) -> RecipeResult:
    """ST-S6: one score for the repetitions of one question in one cell. Fewer than two answers: unscorable."""
    if len(answers) < 2:
        return RecipeResult("ST-S6", "unscorable", None, "needs at least two repetitions")
    records, scores, note = [], [], ""
    seed = "%s|%s|ST-S6" % (run_id, trace_id)                                       # D51: the shuffle of pass 3 repeats exactly on a rerun
    for n, order in enumerate(ORDERS, 1):
        system, user = consistency_prompt(question, answers, order, seed)
        rec = judge.call(run_id=run_id, answer_trace_id=trace_id, recipe="ST-S6", pass_no=n, system=system, user=user,
                         schema=CONSISTENCY_SCHEMA, schema_name="verdicts", answer_text=None, order=order)
        records.append(rec)
        if rec.status == "ok" and rec.verdicts is not None:
            scores.append(consistency_score(rec.verdicts, len(answers))[0])
            note = note or str(rec.verdicts.get("note") or "").strip()
    flags = recipe_flags(records, scores, None)
    if not scores:
        return RecipeResult("ST-S6", "failed", None, "no usable judge reply in any of the %d passes" % len(ORDERS), [], note, 0, records, None, None, flags)
    final = _mean(scores)                                                            # the mean of the passes that came back ok
    return RecipeResult("ST-S6", "scored" if final is not None else "na", final, "" if final is not None else "no conclusions listed",
                        scores, note, 0, records, None, None, flags)


# ------------------------------------------------------------------------------------------------------------------- command line
def describe() -> list[dict[str, Any]]:
    rows = []
    for p in PER_ANSWER:
        r = RECIPES[p]
        rows.append({"param": p, "shape": r.shape, "judge": r.shape != "code", "needs_source_text": r.needs_source_text,
                     "needs_persona": r.needs_persona, "unit": ("found" if r.found else "listed") if r.shape != "code" else "-",
                     "reference": r.reference})
    rows.append({"param": "ST-S6", "shape": "per question and cell (3 repetitions)", "judge": True, "needs_source_text": False,
                 "needs_persona": False, "unit": "found", "reference": None})
    return rows


def describe_references() -> list[dict[str, Any]]:
    """The recipes that read a frozen reference: the 7 of REFERENCE_PARAMS (reference required) and QL-S2 (frozen parts optional)."""
    rows = []
    for p in list(REFERENCE_PARAMS) + ["QL-S2"]:
        r = RECIPES[p]
        rows.append({"param": p, "shape": r.shape, "reference": r.reference, "required": p in REFERENCE_PARAMS,
                     "field": {"pooled_points": "pool", "persona_flags": "persona_flags", "type_tag": "qtype", "must_not_include": "must_not_include",
                               "question_parts": "parts"}.get(r.reference or "", "-")})
    return rows


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("list",))
    ap.parse_args(argv)
    rows = describe()
    for r in rows:
        print("%-7s %-34s judge:%-5s source text:%-5s persona:%s" % (r["param"], r["shape"], r["judge"], r["needs_source_text"], r["needs_persona"]))
    runnable = [r["param"] for r in rows if not r["needs_source_text"]]
    print("\n%d recipes, %d run without source text, %d wait for it: %s" % (
        len(rows), len(runnable), len(rows) - len(runnable), ", ".join(r["param"] for r in rows if r["needs_source_text"])))
    refs = describe_references()
    print("\nRecipes that read a frozen reference (benchmark/references.py); not in the %d above, run with include_references=True:" % len(rows))
    for r in refs:
        print("%-7s %-9s reference: %-17s AnswerInputs.%-17s %s" % (
            r["param"], r["shape"], r["reference"], r["field"],
            ("unscorable without it" if r["param"] != "QN-B3" else "unscorable on a trap without it (an answerable question is checked against its own sources)")
            if r["required"] else "optional: the judge finds the parts without it"))
    print("%d need a reference (%s); a missing one is reported unscorable, never 0." % (
        sum(1 for r in refs if r["required"]), ", ".join(sorted({str(r["reference"]) for r in refs if r["required"]}))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
