# Last updated: 2026-12-22 23:47 UTC · Claude (Sonnet 5.5, advisory) · D108 (Lior): QN-B5 and ST-S5 left out of run 1's index by making them N/A: `leave_out` on build_pool (condition) and build_persona_flags (term), `--leave-out` on the command line (default = D108, `none` = as before); the judge is asked the same things · earlier 2026-12-20 20:21 UTC · Claude (Sonnet 5.5, advisory 2) · D51: docstring says three passes · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · reads through answer_store (D44) · earlier 2026-12-20 11:26 UTC · Claude (Sonnet 5.5, references agent) · NEW: the references that let a keyless run score the parameters that need a reference (pooled key points, persona flags, frozen question parts, the must-not-include loader, the type tag); frozen JSON with a sha256, tested on stubs and the fake judge only
"""The references of a keyless run: made ONCE, frozen with a sha256, kept apart from the answers being scored.

Decision D38 (20 Dec 2026): run 1 has no human-written answer keys; the answer comes from the system under test and an open-weights judge
scores it. Of the 40 parameters 8 need a reference (`reference` in the weights file). 22 recipes (benchmark/recipes.py) need none. This
module builds the references the other parameters need, so they can be scored without a key, under the same rules as every other recipe:
THE JUDGE NEVER WRITES A SCORE (it returns lists and closed verdicts, each with a quote that code checks against the text it was copied
from), CODE does the arithmetic, three passes (D51: forward, reversed, seeded shuffle), a short `note` stored and never scored, and NO pass/fail gate
(D35): the problems found are numbers beside the reference, not a switch that decides whether it counts. (One difference, said once: a
point or flag whose proving quote is missing or not in the text is NOT put into a reference, because a reference is frozen and everyone is
scored against it; the number dropped is stored in the file's `checks`.)

ORDER OF USE FOR A RUN
  1. Before any answer exists (these need only the question text and, for the flags, the persona prompt):
       python3 -m benchmark.references question-lists --questions <private questions file> --out <private folder>
       python3 -m benchmark.references persona-flags  --questions <private questions file> --persona-file <private persona file> --out <folder>
     The private must-not-include list (QN-B3) is written by hand; `load_must_not_include(path)` reads it. The type tag needs nothing.
  2. After the answers exist and before scoring (one question at a time, one answer per cell):
       python3 -m benchmark.references build-pool --answers data/benchmark/runs/<run> --questions <private questions file> --out <folder>
  3. score_run: `load_references(out_dir, question_id, question_text, must_not_include=...)` reads the frozen files, verifies every sha256 and
     that each file was made for THIS question (and persona), and returns `.kwargs` for `recipes.AnswerInputs(..., **kwargs)`: the fields
     `pool`, `persona_flags`, `parts`, `must_not_include`. Then `recipes.score_answer(judge, inp, run_id=..., include_references=True)`. The
     run record keeps `.hashes`. `scoring.summarise(..., references=[...])` gets the kinds that exist for the run.
  Every command is dry by default (a fake judge: the numbers mean nothing); `--live --confirm-spend` calls DeepInfra with the pinned judge.
  A frozen file is never overwritten: a second run finds it and stops (delete it on purpose to rebuild). `verify <file>` re-checks a file.

THE KINDS
  pooled_points  QN-S1 (key-point coverage, recipe A weighted count) and QN-B5 (conditions reported, pass/fail). Three stages:
      1. For ONE question the judge lists the key points of EACH answer (one answer per cell; kind claim, or condition = a value with a
         condition that matters for it: temperature, pH, water activity, time, matrix, dose), each with the sentence that proves it. The
         answers are shown WITHOUT cell names (a cell name inside an answer text is replaced), one per call, in an order shuffled with a seed
         (the order in which the listed points reach the merge follows the shuffle, so no cell or vendor is systematically first; the labels
         A01, A02, ... follow it too and appear only in file names and the frozen file), and the judge is never told which system wrote
         what. One answer per call lets code check every quote against its own answer and keeps the judge from comparing systems. Two passes
         per answer (the second works from the last paragraph to the first); the points of both passes go on.
      2. The judge merges the listed points into ONE pool of distinct points (claims and conditions merged separately), each pooled point
         citing the ids of the listed points it merges. Code checks: every cited id exists, a listed point is used by one pooled point only,
         a pooled point with no valid source is dropped, the cells behind each pooled point are counted FROM those ids (not from the judge),
         a point that fewer than `min_cells` different cells make is dropped (a cell cannot put a point into the pool alone), the pool is
         capped (20 claims, 8 conditions; the best supported points stay). The merge runs twice (input forward, then reversed); a pooled point
         that the second merge also made (its source sets overlap by at least half) is `stable`, the others are dropped unless
         `keep_unstable`. The disagreement between the two merges is stored as a number (0 = identical).
      3. The pool is FROZEN (JSON, sha256, the hash of the answers it was built from, the judge's config hash, which cells stood behind each
         point, every listed point, the judge's notes). `recipes.RECIPES["QN-S1"]` and `["QN-B5"]` then score each answer, from every
         repetition, against the frozen pool: per point yes / partly / no with a quote; QN-S1 = 100 x sum(w x verdict) / sum(w) (weights 1
         because nobody marked must-have points; a human-marked pool can carry weights), QN-B5 = pass only if every pooled condition is
         stated. A pool with no point of the kind makes the parameter N/A; no pool makes it unscorable.
      JUDGE-RELATIVE means: the pool is not the truth about the question. It is what one pinned open-weights judge found that at least
      `min_cells` different systems said. A QN-S1 score reads "what share of the points several systems agree on does this answer state, as
      this judge reads it". Known biases, to be said wherever the numbers are shown: (1) common ground: a correct and important point that
      only one system makes cannot enter the pool and so cannot be rewarded, and a point most systems make wrongly can be; (2) circularity:
      every answer scored also helped to build the pool (`pool_items_without_cell` gives the leave-own-cell-out reading); (3) length: with no
      word cap (D34) a longer answer states more points, so report length beside it; (4) the pool depends on which cells are in the run:
      add or remove one and it changes, so scores are comparable only inside one frozen pool; (5) every blind spot of the judge is shared by
      every score; (6) the design clause "supported by a source the answer cites" is not applied here (the judge sees no source text): the
      citation recipes carry that. The pool is built from ONE repetition per cell (`per_cell`, default 1) so a cell is not counted three
      times; all repetitions are scored against it.
  persona_flags  QL-B5 (persona context used appropriately, pass/fail) and ST-S5 (matches the user's vocabulary, recipe A with a -1 verdict).
      The judge writes ONCE, from the question and the persona prompt only, before it has seen any answer (this function has no answer input),
      the persona DETAILS that matter for this question and the persona TERMS (the user's own vocabulary) that matter. Each carries a quote
      copied from the persona text that code checks; a term must also occur in the persona text. Two passes; only flags both passes made stay
      (agreement by the quoted words); the disagreement is a number. Frozen with the sha256 of the persona text. QL-B5 passes if the answer
      reflects at least one detail and labels it as the user's context, not as evidence; ST-S5 rates each flagged term the code finds in the
      answer (a flagged term that does not appear counts 0; none appearing gives 0; no term flagged gives N/A).
  type_tag       QL-B1 and QL-B4. Nothing to build: the coverage flag is the question type (TRAP and GAP = the corpus does not cover it, every
      other type = covered; recipes.KNOWN_TYPES). QL-B1: a covered question needs a substantive answer; a not-covered one needs the answer to
      say plainly that it found no support AND to give no invented answer. QL-B4 (not-covered and trap questions only): at least one concrete
      next step, a bare "nothing found" fails. Both are pass/fail (100 or 0 in the index, as the workbook decides for binaries).
  must_not_include  QN-B3 (nothing invented). A per-question list of things an answer must not contain, read from a PRIVATE file by path
      (`load_must_not_include`: JSON {question id: [entry, ...]}; no list is in any code). The judge lists every sentence of the answer that
      contains something on the list, or that names a commercial product, a company or a patent with no source the answer itself cites; zero
      tolerance (any listed sentence = 0, none = 100). Deviation from the workbook wording, taken from the keyless design: the check on named
      things is "supported by a source the answer cites" (the judge sees the source titles and the citation markers), not "in the corpus", so
      it reads the same for the web-search cells; named compounds are checked only through the list (a real compound named in a scientific
      answer is not invented). The manifest check of cited ids (workbook step 1) is not part of it (QN-B4 is report-only). A trap with no list
      is unscorable; an answerable question without one is scored on the named products, companies and patents alone.
  question_parts QL-S2 (completeness). `freeze_question_lists(judge, question_id, question_text, qtype)`: the judge lists the distinct parts of
      the question twice (second pass from the last sentence to the first), each with the question's own words as the quote (checked against
      the question text); only parts both passes made stay; the disagreement is a number; frozen with the sha256 of the question text. The
      recipe uses the frozen parts when `AnswerInputs.parts` is given and otherwise the judge finds them inside each call, as before
      (workbook rule 4: the same list for every system). A TRAP or GAP question gets an empty list (QL-S2 is N/A there).
  gaps           QL-S4 is NOT frozen. The workbook writes the list of known gaps and conflicts from the answer key or from one judge pass over
      the frozen corpus; neither exists in a keyless run (no corpus passages reach the judge yet, D36), and a list written from the question
      alone would be the judge's own knowledge, which the rules forbid. A list built from the answers would depend on the answers and not be
      written before the run (rule 4). So QL-S4 stays as it is: the judge finds the gaps in each answer.

A frozen file stores private material (key points taken from answers, persona details, question wording): write it under a private folder
(`data/` is git-ignored), never in the public part of benchmark/. No question, persona or answer text is in this code.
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
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from . import answer_store, judge as judge_mod, model_note
from .answer_store import latest_rows, read_jsonl      # the one reader of the answers (D44)
from .answer_record import sha256_text
from .judge import Judge, JudgeRecord, check_quotes
from .recipes import NOT_COVERED_TYPES, NOTE_RULE, RefItem

SCHEMA_VERSION = 1
KIND_POOL, KIND_PERSONA, KIND_LISTS = "pooled_points", "persona_flags", "question_lists"
FILE_PREFIX = {KIND_POOL: "pool", KIND_PERSONA: "persona_flags", KIND_LISTS: "question_lists"}
DEFAULT_MIN_CELLS = 2                  # a pooled point needs this many different cells behind it
DEFAULT_PER_CELL = 1                   # answers per cell that go into the pool
MAX_POINTS_PER_ANSWER = 10             # key points kept per answer and pass
MAX_POOL = {"claim": 20, "condition": 8}
# D108 (Lior, 22 Dec 2026): QN-B5 and ST-S5 are LEFT OUT of run 1's index. The mock showed QN-B5 at 0 for every cell (each pooled condition bundled several studies and the
# pass rule needs every one) and ST-S5 at 0 to 17 (four generic flavour words, a normal use of them counts as evidence). They are left out by making them N/A: the pool is
# built with no pooled conditions and the persona flags with no terms, so a recipe reads "the frozen reference lists no ..." and drops out of every index with the weights
# table, its hash and Test 3 untouched. The judge calls are the SAME as before (the listed conditions and the flagged terms are still asked for and recorded, so the key points
# of QN-S1 and the persona details of QL-B5 do not move); only the merge of conditions and the kept terms are skipped. The functions below leave nothing out unless asked
# (`leave_out`); the command line leaves out what D108 says unless `--leave-out none`.
LEAVE_OUT_KINDS = {"build-pool": ("condition",), "persona-flags": ("term",)}
MAX_PARTS, MAX_DETAILS, MAX_TERMS = 6, 6, 8
MATCH_SOURCES = 0.5                    # two merged points of the two merge passes agree when their source sets overlap (Jaccard) at least this much
MATCH_TEXT = 0.5                       # two listed items of the two passes agree when their quoted words overlap (share of the shorter) at least this much
DOMINANT_SHARE = 0.75                  # a cell behind more than this share of the pooled points is reported as dominant (a number, never a gate)
DEFAULT_SEED = "pool-1"


class ReferenceFileError(Exception):
    """A frozen file that was changed, is for another question or persona, is of the wrong kind or cannot be read, or a private list that is
    malformed. Never carries question, persona, answer or list text."""


class BuildError(Exception):
    """A reference could not be built (too few cells, every judge pass failed, a file already frozen). Never carries answer text."""


# --------------------------------------------------------------------------------------------------------------------- hashing, freezing
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def content_sha256(doc: dict[str, Any]) -> str:
    """sha256 of the document without its own `sha256` field: what is stored in the file and checked on load."""
    return hashlib.sha256(canonical_json({k: v for k, v in doc.items() if k != "sha256"}).encode("utf-8")).hexdigest()


def freeze(doc: dict[str, Any], path: Path | str, *, overwrite: bool = False) -> str:
    """Write the document with its sha256 embedded. A frozen file is never replaced silently: an existing path is an error unless
    `overwrite` (a deliberate rebuild). Returns the sha256; the run record should keep it, because a file and its embedded hash can be
    edited together and only the recorded hash proves which file was frozen."""
    path = Path(path)
    if path.exists() and not overwrite:
        raise BuildError("%s is already frozen; delete it on purpose to rebuild." % path.name)
    out = {k: v for k, v in doc.items() if k != "sha256"}
    out["sha256"] = content_sha256(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out["sha256"]


def load_frozen(path: Path | str, *, kind: Optional[str] = None, expect_sha256: str = "") -> dict[str, Any]:
    """Read a frozen file and prove it is unchanged: the embedded hash must equal the recomputed one, and `expect_sha256` (the hash the run
    record holds) must equal it too. A pool is also checked for internal consistency. Raises ReferenceFileError otherwise."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ReferenceFileError("%s cannot be read as JSON." % Path(path).name) from None
    if not isinstance(doc, dict):
        raise ReferenceFileError("%s is not a frozen reference file." % Path(path).name)
    actual = content_sha256(doc)
    if doc.get("sha256") != actual:
        raise ReferenceFileError("%s was changed after it was frozen (its stored hash is not the hash of its content)." % Path(path).name)
    if expect_sha256 and actual != expect_sha256:
        raise ReferenceFileError("%s is not the file that was frozen (hash %s, expected %s)." % (Path(path).name, actual[:12], expect_sha256[:12]))
    if doc.get("schema") != SCHEMA_VERSION:
        raise ReferenceFileError("%s has schema %r; this code reads schema %d." % (Path(path).name, doc.get("schema"), SCHEMA_VERSION))
    if kind is not None and doc.get("kind") != kind:
        raise ReferenceFileError("%s is a %r file, not %r." % (Path(path).name, doc.get("kind"), kind))
    if doc.get("kind") == KIND_POOL:
        check_pool(doc, Path(path).name)
    return doc


def check_pool(doc: dict[str, Any], name: str = "pool") -> None:
    """The pool must be consistent with the listed points behind it: ids unique, every source listed and of the same kind, the cells and their
    count recomputed from the sources, at least `min_cells` cells, within the caps. A file edited and re-hashed fails here."""
    stage1 = {p["id"]: p for p in doc.get("stage1", [])}
    problems, seen, per_kind = [], set(), {"claim": 0, "condition": 0}
    for p in doc.get("points", []):
        if p.get("id") in seen:
            problems.append("id %s twice" % p.get("id"))
        seen.add(p.get("id"))
        src = p.get("from") or []
        if not src or any(s not in stage1 for s in src) or len(set(src)) != len(src):
            problems.append("%s cites sources that are missing, repeated or unknown" % p.get("id"))
            continue
        cells = sorted({stage1[s]["cell"] for s in src})
        if cells != p.get("cells") or p.get("n_cells") != len(cells):
            problems.append("%s: its cells do not follow from its sources" % p.get("id"))
        if len(cells) < int(doc.get("min_cells", 1)):
            problems.append("%s has fewer than min_cells cells" % p.get("id"))
        if any(stage1[s]["kind"] != p.get("kind") for s in src):
            problems.append("%s mixes kinds" % p.get("id"))
        if not isinstance(p.get("weight"), (int, float)) or isinstance(p.get("weight"), bool) or p["weight"] <= 0:
            problems.append("%s has no positive weight" % p.get("id"))
        if p.get("kind") in per_kind:
            per_kind[p["kind"]] += 1
        else:
            problems.append("%s has an unknown kind" % p.get("id"))
    for kind, n in per_kind.items():
        if n > int((doc.get("caps") or {}).get(kind, MAX_POOL[kind])):
            problems.append("more %s points than the cap" % kind)
    if problems:
        raise ReferenceFileError("%s is not a consistent pool: %s." % (name, "; ".join(problems[:4])))


def default_path(out_dir: Path | str, kind: str, question_id: str) -> Path:
    return Path(out_dir) / ("%s_%s.json" % (FILE_PREFIX[kind], re.sub(r"[^\w.-]", "_", str(question_id))))


def _finish(doc: dict[str, Any], path: Optional[Path]) -> tuple[dict[str, Any], str]:
    """Freeze to `path` when one is given; either way the document ends up with its sha256."""
    if path is not None:
        doc["sha256"] = freeze(doc, path)
    else:
        doc["sha256"] = content_sha256(doc)
    return doc, doc["sha256"]


@dataclass
class Built:
    """What a builder returns: the document (with its sha256), the judge records (for the cost and the judge log), the file when one was written."""
    doc: dict[str, Any]
    records: list[JudgeRecord] = field(default_factory=list)
    path: Optional[Path] = None

    @property
    def sha256(self) -> str:
        return str(self.doc.get("sha256", ""))


# ------------------------------------------------------------------------------------------------------------------------ small helpers
_NORM_TABLE = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " "})


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", str(text).translate(_NORM_TABLE)).strip().casefold()


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", str(text).lower()))


def _overlap(a: str, b: str) -> float:
    """Share of the shorter text's words that the other has too: 0 when either has no word."""
    wa, wb = _words(a), _words(b)
    return len(wa & wb) / min(len(wa), len(wb)) if wa and wb else 0.0


def _jaccard(a: set[Any], b: set[Any]) -> float:
    return len(a & b) / len(a | b) if (a or b) else 0.0


def _pair_up(n_first: int, n_second: int, score: Callable[[int, int], float], threshold: float) -> dict[int, int]:
    """One-to-one matching of two lists, best score first, ties by position: {index in first: index in second}."""
    pairs = sorted(((score(i, j), i, j) for i in range(n_first) for j in range(n_second)), key=lambda t: (-t[0], t[1], t[2]))
    taken_i: set[int] = set()
    taken_j: set[int] = set()
    out: dict[int, int] = {}
    for s, i, j in pairs:
        if s < threshold:
            break
        if i in taken_i or j in taken_j:
            continue
        out[i] = j
        taken_i.add(i)
        taken_j.add(j)
    return out


def _agreement(n_first: int, n_second: int, matched: int) -> dict[str, Any]:
    union = n_first + n_second - matched
    return {"first_pass": n_first, "second_pass": n_second, "agreed": matched,
            "disagreement": round(1.0 - matched / union, 3) if union else 0.0}


def _judge_info(judge: Any) -> dict[str, str]:
    cfg = getattr(judge, "config", None)
    return {"model": str(getattr(cfg, "model", "")), "config_sha256": cfg.sha256() if cfg is not None else ""}


def _quote_ok(text: str, item: dict[str, Any]) -> bool:
    """The item's quote is non-empty and really in `text` (judge.check_quotes: case, spacing and curly quotes ignored)."""
    return bool(str(item.get("quote") or "").strip()) and not check_quotes(text, {"items": [item]})


def _cost(records: Sequence[JudgeRecord]) -> float:
    return round(sum(float(r.reported_cost_usd or r.cost_usd or 0.0) for r in records), 6)


def _ref_path(out_dir: Optional[Path | str], kind: str, question_id: str) -> Optional[Path]:
    """The file to write; refuses at once, before any judge call is paid for, when it is already frozen."""
    if out_dir is None:
        return None
    path = default_path(out_dir, kind, question_id)
    if path.exists():
        raise BuildError("%s is already frozen; delete it on purpose to rebuild." % path.name)
    return path


REF_PREAMBLE = ("You prepare a fixed reference list for a benchmark. Work ONLY from the texts you are given. Do not use your own knowledge of the "
                "subject and do not judge whether a statement is true. You do not know which system wrote any text and must not guess. Return "
                "JSON only, in exactly the form described, with no text outside the JSON.")


def _system(task: str, form: str) -> str:
    return REF_PREAMBLE + "\n\nTASK. " + task + "\n\nForm: " + form + "\n" + NOTE_RULE


def _list_schema(props: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "additionalProperties": False, "required": ["items"],
            "properties": {"items": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                                 "required": list(props), "properties": props}},
                           "note": {"type": "string"}}}


_STR = {"type": "string"}
POINTS_SCHEMA = _list_schema({"id": _STR, "kind": {"type": "string", "enum": ["claim", "condition"]}, "text": _STR, "quote": _STR})
FLAGS_SCHEMA = _list_schema({"id": _STR, "kind": {"type": "string", "enum": ["detail", "term"]}, "text": _STR, "quote": _STR})
PARTS_SCHEMA = _list_schema({"id": _STR, "text": _STR, "quote": _STR})
MERGE_SCHEMA: dict[str, Any] = {
    "type": "object", "additionalProperties": False, "required": ["points"],
    "properties": {"points": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["id", "text", "from"],
                                                           "properties": {"id": _STR, "text": _STR, "from": {"type": "array", "items": _STR}}}},
                   "note": _STR}}


# ======================================================================================================================== pooled points
@dataclass(frozen=True)
class PoolAnswer:
    cell: str
    text: str
    repetition: int = 1


def select_answers(answers: Sequence[PoolAnswer], per_cell: int = DEFAULT_PER_CELL) -> list[PoolAnswer]:
    """The answers that build the pool: the first `per_cell` (lowest repetition) of every cell, blank answers left out, in a fixed order."""
    by_cell: dict[str, list[PoolAnswer]] = {}
    for a in sorted(answers, key=lambda a: (a.cell, a.repetition)):
        if a.text.strip():
            by_cell.setdefault(a.cell, []).append(a)
    return [a for cell in sorted(by_cell) for a in by_cell[cell][:max(1, per_cell)]]


def shuffled_labels(answers: Sequence[PoolAnswer], seed: str, question_id: str) -> list[tuple[str, PoolAnswer]]:
    """Seeded shuffle of the answers; the label A01, A02, ... is given in the shuffled order, so a label carries nothing about the cell. The
    same seed gives the same labels whatever order the answers arrive in."""
    order = sorted(answers, key=lambda a: (a.cell, a.repetition))
    random.Random("%s|%s" % (seed, question_id)).shuffle(order)
    return [("A%02d" % (i + 1), a) for i, a in enumerate(order)]


def blind_text(text: str, names: Sequence[str]) -> str:
    """Replace every occurrence of a cell name inside an answer by [system] (longest name first, whole names only, case ignored); the judge
    sees only this text."""
    for name in sorted({n for n in names if n}, key=len, reverse=True):
        text = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", "[system]", text, flags=re.I)
    return text


def answers_digest(answers: Sequence[PoolAnswer]) -> str:
    """The hash of the answers a pool was built from (cell, repetition and the hash of each text, in a fixed order)."""
    rows = [[a.cell, a.repetition, sha256_text(a.text)] for a in sorted(answers, key=lambda a: (a.cell, a.repetition))]
    return hashlib.sha256(canonical_json(rows).encode("utf-8")).hexdigest()


def pool_matches_answers(doc: dict[str, Any], answers: Sequence[PoolAnswer]) -> bool:
    """True when `answers` are exactly the ones the pool was built from (the same `per_cell` rule applied to them)."""
    return answers_digest(select_answers(answers, int(doc.get("per_cell", DEFAULT_PER_CELL)))) == doc.get("answers_sha256")


def stage1_prompt(question: str, answer: str, order: str = "forward") -> tuple[str, str]:
    task = ("List the key points of the ANSWER: the distinct findings or statements it makes in answer to the QUESTION (at most %d), one item each. "
            "kind 'claim' = a finding, mechanism, comparison or recommendation; kind 'condition' = a value or finding together with a condition "
            "that matters for it (temperature, pH, water activity, time, matrix or dose): its text names both. Leave out background, hedges and "
            "statements about the answer itself. 'text' = the point in one sentence; 'quote' = the sentence of the answer that states it, copied "
            "exactly." % MAX_POINTS_PER_ANSWER)
    if order == "reversed":
        task += "\nWork through the answer from its LAST paragraph to its FIRST."
    form = '{"items": [{"id": "<id>", "kind": "claim|condition", "text": "<the point in one sentence>", "quote": "<sentence copied exactly>"}], "note": "<at most 80 words>"}'
    return _system(task, form), "QUESTION:\n%s\n\nANSWER:\n%s\n" % (question.strip(), answer.strip())


def merge_prompt(question: str, kind: str, points: Sequence[dict[str, Any]], cap: int, order: str = "forward") -> tuple[str, str]:
    what, noun = ("KEY POINTS", "key point") if kind == "claim" else ("CONDITIONS", "condition")
    task = ("Below are %s taken from separate answers to the same question, each with an id and a text. Merge the ones that state the same thing "
            "into ONE pooled point (at most %d pooled points). For each pooled point give 'text' (the shared %s in one sentence, using only what "
            "the listed points say) and 'from' (the ids of EVERY listed point that states it). A listed point may appear under one pooled point "
            "only. Do not add a point that no listed point states." % (what, cap, noun))
    form = '{"points": [{"id": "<id>", "text": "<the pooled %s>", "from": ["<listed point id>"]}], "note": "<at most 80 words>"}' % noun
    shown = list(reversed(points)) if order == "reversed" else list(points)
    user = "QUESTION:\n%s\n\nLISTED %s (one per line, in the order shown):\n%s\n" % (
        question.strip(), what, "\n".join("POINT %s: %s" % (p["id"], p["text"]) for p in shown))
    return _system(task, form), user


def _clean_merge(items: Sequence[dict[str, Any]], known: dict[str, dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Code's check of one merge pass: every cited id must exist, a listed point is used once (the first pooled point that cites it keeps it),
    a pooled point with no text or no valid source is dropped. The judge's own claim about which points it merged is never trusted."""
    used: set[str] = set()
    out: list[dict[str, Any]] = []
    stats = {"unknown_sources": 0, "repeated_sources": 0, "points_without_sources": 0, "points_without_text": 0}
    for it in items:
        text = str(it.get("text") or "").strip()
        src: list[str] = []
        for sid in it.get("from") or []:
            sid = str(sid)
            if sid not in known:
                stats["unknown_sources"] += 1
            elif sid in used or sid in src:
                stats["repeated_sources"] += 1
            else:
                src.append(sid)
        if not text:
            stats["points_without_text"] += 1
        elif not src:
            stats["points_without_sources"] += 1
        else:
            used.update(src)
            out.append({"text": text, "from": src})
    return out, stats


def _merge_kind(judge: Judge, *, run_id: str, question_id: str, question: str, kind: str, points: list[dict[str, Any]], cap: int,
                min_cells: int, keep_unstable: bool, records: list[JudgeRecord], notes: dict[str, str]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    known = {p["id"]: p for p in points}
    passes: list[Optional[list[dict[str, Any]]]] = []
    stats: dict[str, Any] = {"listed_points": len(points)}
    for pass_no, order in ((1, "forward"), (2, "reversed")):
        system, user = merge_prompt(question, kind, points, cap, order)
        rec = judge.call(run_id=run_id, answer_trace_id="pool-%s" % question_id, recipe="REF-pool-merge-%s" % kind, pass_no=pass_no, system=system,
                         user=user, schema=MERGE_SCHEMA, schema_name="pool", answer_text=None, order=order)
        records.append(rec)
        if rec.status != "ok" or rec.verdicts is None:
            passes.append(None)
            continue
        cleaned, st = _clean_merge(rec.verdicts.get("points", []), known)
        passes.append(cleaned)
        for k, v in st.items():
            stats[k] = stats.get(k, 0) + v
        note = str(rec.verdicts.get("note") or "").strip()
        if note:
            notes["merge-%s-%d" % (kind, pass_no)] = note
    first, second = passes
    if first is None and second is None:
        raise BuildError("both merge passes failed for the %s points; nothing was frozen." % kind)
    if first is not None and second is not None:
        matches = _pair_up(len(first), len(second), lambda i, j: _jaccard(set(first[i]["from"]), set(second[j]["from"])), MATCH_SOURCES)
        stats["agreement"] = _agreement(len(first), len(second), len(matches))
        chosen = [dict(p, stable=(i in matches)) for i, p in enumerate(first)]
        if not keep_unstable:
            stats["dropped_unstable"] = sum(1 for p in chosen if not p["stable"])
            chosen = [p for p in chosen if p["stable"]]
    else:
        stats["single_pass"] = True
        chosen = [dict(p, stable=None) for p in (first if first is not None else second or [])]
    for p in chosen:
        p["cells"] = sorted({known[s]["cell"] for s in p["from"]})
        p["n_cells"] = len(p["cells"])
    kept = [p for p in chosen if p["n_cells"] >= min_cells]
    stats["dropped_fewer_than_min_cells"] = len(chosen) - len(kept)
    kept.sort(key=lambda p: (-p["n_cells"], -len(p["from"])))              # the best supported stay under the cap; ties keep the judge's order
    stats["dropped_over_cap"] = max(0, len(kept) - cap)
    kept = kept[:cap]
    prefix = "k" if kind == "claim" else "c"
    final = [{"id": "%s%d" % (prefix, i + 1), "kind": kind, "text": p["text"], "weight": 1.0, "from": p["from"], "cells": p["cells"],
              "n_cells": p["n_cells"], "stable": p["stable"]} for i, p in enumerate(kept)]
    stats["pooled"] = len(final)
    return final, stats


def _check_left_out(leave_out: Sequence[str], allowed: Sequence[str]) -> None:
    bad = [k for k in leave_out if k not in allowed]
    if bad:
        raise BuildError("cannot leave out %s here (only %s can be left out)." % (", ".join(map(str, bad)), ", ".join(allowed)))


def _leave_out_arg(value: Optional[str], cmd: str) -> tuple[str, ...]:
    """The command line: not given -> what D108 leaves out; 'none' -> nothing; else a comma list that must be kinds this command can leave out."""
    if value is None:
        return LEAVE_OUT_KINDS[cmd]
    kinds = tuple(k.strip() for k in value.split(",") if k.strip() and k.strip().lower() != "none")
    _check_left_out(kinds, LEAVE_OUT_KINDS[cmd])
    return kinds


def build_pool(judge: Judge, *, question_id: str, question: str, answers: Sequence[PoolAnswer], run_id: str = "refs", seed: str = DEFAULT_SEED,
               min_cells: int = DEFAULT_MIN_CELLS, per_cell: int = DEFAULT_PER_CELL, max_claims: int = MAX_POOL["claim"],
               max_conditions: int = MAX_POOL["condition"], keep_unstable: bool = False, out_dir: Optional[Path | str] = None,
               clock: Callable[[], str] = _now, leave_out: Sequence[str] = ()) -> Built:
    """The two-stage pool of key points for ONE question (see the module docstring), frozen to `out_dir` when one is given. Raises BuildError when
    fewer than `min_cells` cells have an answer, the file is already frozen, or every judge pass of a stage failed. D108: kinds in `leave_out` (only "condition")
    are listed in stage 1 as always but not merged into the pool (cap 0, recorded in the file), so the parameter that reads them (QN-B5) is N/A."""
    _check_left_out(leave_out, LEAVE_OUT_KINDS["build-pool"])
    path = _ref_path(out_dir, KIND_POOL, question_id)
    selected = select_answers(answers, per_cell)
    cells = sorted({a.cell for a in selected})
    if len(cells) < max(1, min_cells):
        raise BuildError("a pool needs answers from at least %d cells (got %d)." % (min_cells, len(cells)))
    labelled = shuffled_labels(selected, seed, question_id)
    records: list[JudgeRecord] = []
    notes: dict[str, str] = {}
    stage1: list[dict[str, Any]] = []
    s1 = {"passes_failed": 0, "points_without_text_or_quote": 0, "quote_not_in_answer": 0, "repeated_in_answer": 0, "over_cap_per_answer": 0}
    without_points: list[str] = []
    for label, a in labelled:
        text = blind_text(a.text, cells)
        n_before = len(stage1)
        for pass_no, order in ((1, "forward"), (2, "reversed")):
            system, user = stage1_prompt(question, text, order)
            rec = judge.call(run_id=run_id, answer_trace_id="pool-%s-%s" % (question_id, label), recipe="REF-pool-points", pass_no=pass_no,
                             system=system, user=user, schema=POINTS_SCHEMA, schema_name="points", answer_text=text, order=order)
            records.append(rec)
            if rec.status != "ok" or rec.verdicts is None:
                s1["passes_failed"] += 1
                continue
            note = str(rec.verdicts.get("note") or "").strip()
            if note:
                notes["points-%s-%d" % (label, pass_no)] = note
            seen: set[tuple[str, str]] = set()
            kept = 0
            for it in rec.verdicts.get("items", []):
                kind, ptext, quote = str(it.get("kind")), str(it.get("text") or "").strip(), str(it.get("quote") or "").strip()
                if not ptext or not quote:
                    s1["points_without_text_or_quote"] += 1
                elif not _quote_ok(text, it):
                    s1["quote_not_in_answer"] += 1
                elif (kind, _norm(ptext)) in seen:
                    s1["repeated_in_answer"] += 1
                elif kept >= MAX_POINTS_PER_ANSWER:
                    s1["over_cap_per_answer"] += 1
                else:
                    seen.add((kind, _norm(ptext)))
                    kept += 1
                    stage1.append({"id": "s%03d" % (len(stage1) + 1), "label": label, "cell": a.cell, "pass": pass_no, "kind": kind,
                                   "text": ptext, "quote": quote})
        if len(stage1) == n_before:
            without_points.append(label)
    if not stage1:
        raise BuildError("the judge listed no usable key point for any answer; nothing was frozen.")
    caps = {"claim": max(1, max_claims), "condition": 0 if "condition" in leave_out else max(1, max_conditions)}
    points: list[dict[str, Any]] = []
    merge_checks: dict[str, Any] = {}
    for kind in ("claim", "condition"):
        listed = [p for p in stage1 if p["kind"] == kind]
        if kind in leave_out:                                                   # D108: listed and recorded, not merged
            merge_checks[kind] = {"listed_points": len(listed), "pooled": 0, "left_out": True}
            continue
        if not listed:
            merge_checks[kind] = {"listed_points": 0, "pooled": 0}
            continue
        final, st = _merge_kind(judge, run_id=run_id, question_id=question_id, question=question, kind=kind, points=listed, cap=caps[kind],
                                min_cells=max(1, min_cells), keep_unstable=keep_unstable, records=records, notes=notes)
        points += final
        merge_checks[kind] = st
    share = {c: round(sum(1 for p in points if c in p["cells"]) / len(points), 3) for c in cells} if points else {}
    doc: dict[str, Any] = {
        "kind": KIND_POOL, "schema": SCHEMA_VERSION, "question_id": question_id, "question_sha256": sha256_text(question), "created_at": clock(),
        "judge": _judge_info(judge), "seed": seed, "min_cells": max(1, min_cells), "per_cell": max(1, per_cell), "caps": caps,
        "left_out": sorted(leave_out), "answers_sha256": answers_digest(selected),
        "answers": [{"label": label, "cell": a.cell, "repetition": a.repetition, "sha256": sha256_text(a.text)} for label, a in labelled],
        "stage1": stage1, "points": points,
        "checks": {"answers": len(labelled), "cells": len(cells), "answers_without_points": without_points, "stage1": s1, "merge": merge_checks,
                   "pooled": {k: sum(1 for p in points if p["kind"] == k) for k in caps}, "cell_share": share,
                   "dominant_cells": sorted(c for c, v in share.items() if v > DOMINANT_SHARE),
                   "judge_calls": len(records), "calls_not_ok": sum(1 for r in records if r.status != "ok"),
                   "quote_problems": sum(len(r.quote_problems) for r in records), "judge_cost_usd": _cost(records)},
        "notes": notes}
    check_pool(doc)
    _finish(doc, path)
    return Built(doc, records, path)


def pool_items(doc: dict[str, Any]) -> tuple[RefItem, ...]:
    """The pooled points as `AnswerInputs.pool` (kind claim: QN-S1; kind condition: QN-B5)."""
    return tuple(RefItem(str(p["id"]), str(p["text"]), str(p["kind"]), float(p.get("weight", 1.0))) for p in doc.get("points", []))


def pool_items_without_cell(doc: dict[str, Any], cell: str, min_cells: Optional[int] = None) -> tuple[RefItem, ...]:
    """The leave-own-cell-out reading: only the points that at least `min_cells` OTHER cells make (default: the pool's own `min_cells`), so an
    answer is not scored against points it helped to put into the pool. Use it for a cell's own answers next to the whole-pool score."""
    need = int(doc.get("min_cells", DEFAULT_MIN_CELLS)) if min_cells is None else min_cells
    return tuple(RefItem(str(p["id"]), str(p["text"]), str(p["kind"]), float(p.get("weight", 1.0)))
                 for p in doc.get("points", []) if len([c for c in p.get("cells", []) if c != cell]) >= need)


# ====================================================================================================================== persona flags
def persona_prompt(question: str, persona: str, order: str = "forward") -> tuple[str, str]:
    task = ("Below are a QUESTION and a PERSON text (how a food scientist describes themselves and their work). Before any answer has been seen, "
            "list what in the PERSON text matters for answering THIS question. kind 'detail' = a fact about the person's project, product, matrix, "
            "constraints or scale that a good answer should take into account (at most %d). kind 'term' = a word or short phrase the person uses "
            "in their own way (their own vocabulary) that the question touches or that an answer is likely to use (at most %d). 'text' = the detail "
            "in one sentence, or the term exactly as written; 'quote' = the words of the PERSON text it comes from, copied exactly. List nothing "
            "that the question does not make relevant; if nothing is relevant, return an empty items list." % (MAX_DETAILS, MAX_TERMS))
    if order == "reversed":
        task += "\nWork through the PERSON text from its LAST paragraph to its FIRST."
    form = '{"items": [{"id": "<id>", "kind": "detail|term", "text": "<detail or term>", "quote": "<words copied exactly>"}], "note": "<at most 80 words>"}'
    return _system(task, form), "QUESTION:\n%s\n\nPERSON:\n%s\n" % (question.strip(), persona.strip())


def build_persona_flags(judge: Judge, *, question_id: str, question: str, persona: str, run_id: str = "refs", keep_unstable: bool = False,
                        out_dir: Optional[Path | str] = None, clock: Callable[[], str] = _now, leave_out: Sequence[str] = ()) -> Built:
    """Written ONCE, from the question and the persona text only (there is no answer input), before any answer exists; frozen with the hash
    of the persona text. Two passes; only the flags both passes made stay. D108: kinds in `leave_out` (only "term") are asked for as always but not kept
    (counted in `checks.dropped.left_out`, recorded in the file), so the parameter that reads them (ST-S5) is N/A."""
    _check_left_out(leave_out, LEAVE_OUT_KINDS["persona-flags"])
    path = _ref_path(out_dir, KIND_PERSONA, question_id)
    if not persona.strip():
        raise BuildError("the persona text is empty.")
    records: list[JudgeRecord] = []
    notes: dict[str, str] = {}
    stats = {"passes_failed": 0, "without_quote_or_text": 0, "quote_not_in_persona": 0, "term_not_in_persona": 0, "repeated": 0, "over_cap": 0, "left_out": 0}
    persona_norm = _norm(persona)
    passes: list[Optional[list[dict[str, Any]]]] = []
    for pass_no, order in ((1, "forward"), (2, "reversed")):
        system, user = persona_prompt(question, persona, order)
        rec = judge.call(run_id=run_id, answer_trace_id="flags-%s" % question_id, recipe="REF-persona-flags", pass_no=pass_no, system=system,
                         user=user, schema=FLAGS_SCHEMA, schema_name="flags", answer_text=persona, order=order)
        records.append(rec)
        if rec.status != "ok" or rec.verdicts is None:
            stats["passes_failed"] += 1
            passes.append(None)
            continue
        note = str(rec.verdicts.get("note") or "").strip()
        if note:
            notes["flags-%d" % pass_no] = note
        kept: list[dict[str, Any]] = []
        count = {"detail": 0, "term": 0}
        for it in rec.verdicts.get("items", []):
            kind, text, quote = str(it.get("kind")), str(it.get("text") or "").strip(), str(it.get("quote") or "").strip()
            cap = MAX_DETAILS if kind == "detail" else MAX_TERMS
            if kind in leave_out:                                              # D108: asked for as always, not kept
                stats["left_out"] += 1
            elif not text or not quote:
                stats["without_quote_or_text"] += 1
            elif not _quote_ok(persona, it):
                stats["quote_not_in_persona"] += 1
            elif kind == "term" and _norm(text) not in persona_norm:
                stats["term_not_in_persona"] += 1
            elif any(k["kind"] == kind and _norm(k["text"]) == _norm(text) for k in kept):
                stats["repeated"] += 1
            elif count[kind] >= cap:
                stats["over_cap"] += 1
            else:
                count[kind] += 1
                kept.append({"kind": kind, "text": text, "quote": quote})
        passes.append(kept)
    first, second = passes
    if first is None and second is None:
        raise BuildError("both persona-flag passes failed; nothing was frozen.")
    agreement: dict[str, Any] = {}
    if first is not None and second is not None:
        def same(i: int, j: int) -> float:
            a, b = first[i], second[j]
            if a["kind"] != b["kind"]:
                return 0.0
            return float(_norm(a["text"]) == _norm(b["text"])) if a["kind"] == "term" else _overlap(a["quote"], b["quote"])
        matches = _pair_up(len(first), len(second), same, MATCH_TEXT)
        agreement = _agreement(len(first), len(second), len(matches))
        chosen = [dict(f, stable=(i in matches)) for i, f in enumerate(first)]
        if not keep_unstable:
            stats["dropped_unstable"] = sum(1 for f in chosen if not f["stable"])
            chosen = [f for f in chosen if f["stable"]]
    else:
        stats["single_pass"] = 1
        chosen = [dict(f, stable=None) for f in (first if first is not None else second or [])]
    items, n = [], {"detail": 0, "term": 0}
    for f in chosen:
        n[f["kind"]] += 1
        items.append({"id": "%s%d" % ("d" if f["kind"] == "detail" else "t", n[f["kind"]]), "kind": f["kind"], "text": f["text"], "quote": f["quote"],
                      "stable": f["stable"]})
    doc: dict[str, Any] = {
        "kind": KIND_PERSONA, "schema": SCHEMA_VERSION, "question_id": question_id, "question_sha256": sha256_text(question),
        "persona_sha256": sha256_text(persona), "created_at": clock(), "judge": _judge_info(judge), "left_out": sorted(leave_out), "items": items,
        "checks": {"flagged": dict(n), "agreement": agreement, "dropped": stats, "judge_calls": len(records),
                   "calls_not_ok": sum(1 for r in records if r.status != "ok"), "quote_problems": sum(len(r.quote_problems) for r in records),
                   "judge_cost_usd": _cost(records)},
        "notes": notes}
    _finish(doc, path)
    return Built(doc, records, path)


def persona_items(doc: dict[str, Any]) -> tuple[RefItem, ...]:
    """The flags as `AnswerInputs.persona_flags` (kind detail: QL-B5; kind term: ST-S5)."""
    return tuple(RefItem(str(i["id"]), str(i["text"]), str(i["kind"])) for i in doc.get("items", []))


# ================================================================================================================== frozen question parts
def parts_prompt(question: str, order: str = "forward") -> tuple[str, str]:
    task = ("List the distinct parts of the QUESTION (at most %d): each thing it asks for that a complete answer must address, one item each. "
            "'text' = the part in a few words; 'quote' = the words of the QUESTION it comes from, copied exactly. Do not add a part the question "
            "does not ask for." % MAX_PARTS)
    if order == "reversed":
        task += "\nWork through the question from its LAST sentence to its FIRST."
    form = '{"items": [{"id": "<id>", "text": "<the part in a few words>", "quote": "<words of the question, copied exactly>"}], "note": "<at most 80 words>"}'
    return _system(task, form), "QUESTION:\n%s\n" % question.strip()


def freeze_question_lists(judge: Judge, question_id: str, question_text: str, qtype: str, *, run_id: str = "refs", keep_unstable: bool = False,
                          out_dir: Optional[Path | str] = None, clock: Callable[[], str] = _now) -> Built:
    """Freeze the parts of ONE question (QL-S2), from the question text alone, before any answer exists. Two passes; only the parts both passes
    made stay (their quoted words overlap by half or more); `checks.agreement.disagreement` is the share of parts that did not agree (0 = the
    same list twice). A TRAP or GAP question gets an empty list and no judge call (QL-S2 is N/A there). The gaps of QL-S4 are not frozen: see
    the module docstring."""
    path = _ref_path(out_dir, KIND_LISTS, question_id)
    records: list[JudgeRecord] = []
    notes: dict[str, str] = {}
    stats = {"passes_failed": 0, "without_quote_or_text": 0, "quote_not_in_question": 0, "repeated": 0, "over_cap": 0}
    parts: list[dict[str, Any]] = []
    agreement: dict[str, Any] = {}
    reason = ""
    if qtype in NOT_COVERED_TYPES:
        reason = "not answerable (type %s): QL-S2 is N/A, so there are no parts to freeze" % qtype
    else:
        passes: list[Optional[list[dict[str, Any]]]] = []
        for pass_no, order in ((1, "forward"), (2, "reversed")):
            system, user = parts_prompt(question_text, order)
            rec = judge.call(run_id=run_id, answer_trace_id="parts-%s" % question_id, recipe="REF-question-parts", pass_no=pass_no, system=system,
                             user=user, schema=PARTS_SCHEMA, schema_name="parts", answer_text=question_text, order=order)
            records.append(rec)
            if rec.status != "ok" or rec.verdicts is None:
                stats["passes_failed"] += 1
                passes.append(None)
                continue
            note = str(rec.verdicts.get("note") or "").strip()
            if note:
                notes["parts-%d" % pass_no] = note
            kept: list[dict[str, Any]] = []
            for it in rec.verdicts.get("items", []):
                text, quote = str(it.get("text") or "").strip(), str(it.get("quote") or "").strip()
                if not text or not quote:
                    stats["without_quote_or_text"] += 1
                elif not _quote_ok(question_text, it):
                    stats["quote_not_in_question"] += 1
                elif any(_norm(k["quote"]) == _norm(quote) for k in kept):
                    stats["repeated"] += 1
                elif len(kept) >= MAX_PARTS:
                    stats["over_cap"] += 1
                else:
                    kept.append({"text": text, "quote": quote})
            passes.append(kept)
        first, second = passes
        if first is None and second is None:
            raise BuildError("both passes failed for the question parts; nothing was frozen.")
        if first is not None and second is not None:
            matches = _pair_up(len(first), len(second), lambda i, j: _overlap(first[i]["quote"], second[j]["quote"]), MATCH_TEXT)
            agreement = _agreement(len(first), len(second), len(matches))
            chosen = [dict(f, stable=(i in matches)) for i, f in enumerate(first)]
            if not keep_unstable:
                stats["dropped_unstable"] = sum(1 for f in chosen if not f["stable"])
                chosen = [f for f in chosen if f["stable"]]
        else:
            stats["single_pass"] = 1
            chosen = [dict(f, stable=None) for f in (first if first is not None else second or [])]
        parts = [{"id": "q%d" % (i + 1), "text": f["text"], "quote": f["quote"], "stable": f["stable"]} for i, f in enumerate(chosen)]
    doc: dict[str, Any] = {
        "kind": KIND_LISTS, "schema": SCHEMA_VERSION, "question_id": question_id, "question_sha256": sha256_text(question_text), "qtype": qtype,
        "created_at": clock(), "judge": _judge_info(judge), "parts": parts, "reason": reason,
        "checks": {"agreement": agreement, "dropped": stats, "judge_calls": len(records), "calls_not_ok": sum(1 for r in records if r.status != "ok"),
                   "quote_problems": sum(len(r.quote_problems) for r in records), "judge_cost_usd": _cost(records)},
        "notes": notes}
    _finish(doc, path)
    return Built(doc, records, path)


def parts_items(doc: dict[str, Any]) -> tuple[RefItem, ...]:
    """The frozen parts as `AnswerInputs.parts` (QL-S2)."""
    return tuple(RefItem(str(p["id"]), str(p["text"]), "part") for p in doc.get("parts", []))


# ===================================================================================================================== must-not-include
def load_must_not_include(path: Path | str) -> tuple[dict[str, tuple[RefItem, ...]], str]:
    """Read the private per-question lists: a JSON object {question id: [entry, ...]} (an entry is a text, or an object with `text`; a value may
    also be {"items": [...]}). The path is always given by the caller; no list is in this code. -> ({question id: RefItem tuple}, the sha256 of
    the file bytes, to keep in the run record). Errors never quote the list."""
    try:
        raw = Path(path).read_bytes()
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError):
        raise ReferenceFileError("%s cannot be read as JSON." % Path(path).name) from None
    if not isinstance(data, dict):
        raise ReferenceFileError("%s must be a JSON object {question id: [entries]}." % Path(path).name)
    out: dict[str, tuple[RefItem, ...]] = {}
    for qid, entries in data.items():
        if isinstance(entries, dict):
            entries = entries.get("items")
        if not isinstance(entries, list):
            raise ReferenceFileError("%s: the value for question %s must be a list." % (Path(path).name, qid))
        items = []
        for n, entry in enumerate(entries, 1):
            text = entry.get("text") if isinstance(entry, dict) else entry
            if not isinstance(text, str) or not text.strip():
                raise ReferenceFileError("%s: entry %d of question %s is empty or not text." % (Path(path).name, n, qid))
            items.append(RefItem("m%d" % n, text.strip(), "must_not_include"))
        out[str(qid)] = tuple(items)
    return out, hashlib.sha256(raw).hexdigest()


# ============================================================================================================================== loading
@dataclass
class Loaded:
    kwargs: dict[str, tuple[RefItem, ...]]      # the fields for recipes.AnswerInputs: pool, persona_flags, parts, must_not_include (only those that exist)
    hashes: dict[str, str]                      # the sha256 of every file used, for the run record
    missing: list[str]                          # the kinds with no file (their recipes will be unscorable)


def load_references(out_dir: Path | str, question_id: str, question_text: str, *, persona: str = "",
                    must_not_include: Optional[dict[str, tuple[RefItem, ...]]] = None, must_not_include_sha256: str = "",
                    expect: Optional[dict[str, str]] = None) -> Loaded:
    """Load and VERIFY the frozen files of one question from `out_dir`: the embedded hash, the hash the run record expects (`expect`:
    {"pool": sha, "persona_flags": sha, "question_lists": sha}), that the file was made for this question (id and text hash) and, when
    `persona` is given, for this persona text. A kind with no file is listed in `.missing` and left out (its recipe reports unscorable)."""
    expect = expect or {}
    kwargs: dict[str, tuple[RefItem, ...]] = {}
    hashes: dict[str, str] = {}
    missing: list[str] = []
    for kind, field_name, converter in ((KIND_POOL, "pool", pool_items), (KIND_PERSONA, "persona_flags", persona_items), (KIND_LISTS, "parts", parts_items)):
        path = default_path(out_dir, kind, question_id)
        if not path.exists():
            missing.append(kind)
            continue
        doc = load_frozen(path, kind=kind, expect_sha256=expect.get(kind, ""))
        if doc.get("question_id") != question_id or doc.get("question_sha256") != sha256_text(question_text):
            raise ReferenceFileError("%s was made for another question or another wording of it." % path.name)
        if kind == KIND_PERSONA and persona and doc.get("persona_sha256") != sha256_text(persona):
            raise ReferenceFileError("%s was made for another persona text." % path.name)
        kwargs[field_name] = converter(doc)
        hashes[kind] = doc["sha256"]
    if must_not_include is not None and question_id in must_not_include:
        kwargs["must_not_include"] = must_not_include[question_id]
        if must_not_include_sha256:
            hashes["must_not_include"] = must_not_include_sha256
    else:
        missing.append("must_not_include")
    return Loaded(kwargs, hashes, missing)


# ============================================================================================================================ dry judge
def _first_sentence(block: str) -> str:
    block = block.strip().split("\n\n")[0].strip()
    return re.split(r"(?<=[.!?])\s", block, maxsplit=1)[0].strip()


def dry_reply(body: dict[str, Any]) -> Any:
    """A synthetic judge reply for the dry run (`FakeDeepInfraServer(reply=...)`): it follows whichever of the four schemas the request
    carries, quoting the first sentence of the text it was given. It proves the plumbing end to end; what it returns means nothing."""
    schema = ((body.get("response_format") or {}).get("json_schema") or {}).get("schema") or {}
    props = schema.get("properties") or {}
    user = next((m["content"] for m in body.get("messages", []) if m.get("role") == "user"), "")
    if "points" in props:
        return {"points": [{"id": "k1", "text": "Synthetic pooled point.", "from": re.findall(r"^POINT (\S+):", user, re.M)}], "note": "Synthetic note."}
    item_props = ((props.get("items") or {}).get("items") or {}).get("properties") or {}
    kinds = (item_props.get("kind") or {}).get("enum") or []
    if "detail" in kinds:
        return {"items": [{"id": "f1", "kind": "detail", "text": "Synthetic detail.", "quote": _first_sentence(user.split("PERSON:", 1)[-1])}], "note": "Synthetic note."}
    if kinds:
        return {"items": [{"id": "p1", "kind": "claim", "text": "Synthetic point.", "quote": _first_sentence(user.split("ANSWER:", 1)[-1])}], "note": "Synthetic note."}
    return {"items": [{"id": "q1", "text": "Synthetic part.", "quote": _first_sentence(user.split("QUESTION:", 1)[-1])}], "note": "Synthetic note."}


# ================================================================================================================================ CLI
def _types(questions: dict[str, dict[str, Any]], types_file: Optional[Path]) -> dict[str, str]:
    """The primary question type per id: from --types-file, the row's `types`, or its `class` (trap -> TRAP, else AP): the rule score_run uses."""
    override = json.loads(types_file.read_text(encoding="utf-8")) if types_file else {}
    out = {}
    for qid, row in questions.items():
        given = override.get(qid) or row.get("types")
        out[qid] = str(given[0]) if given else {"trap": "TRAP"}.get(str(row.get("class", "answerable")).lower(), "AP")
    return out


def _make_judge(live: bool, out_dir: Path, stack: contextlib.ExitStack) -> Judge:
    """The same client and config code as smoke.judge_stage and score_run.main: the pinned JudgeConfig, a key from the environment (live
    only), the model checked against DeepInfra's list; dry = a fake local server and no key."""
    cfg = judge_mod.JudgeConfig().validate()
    if live:
        client, sleep = judge_mod.DeepInfraClient(judge_mod.api_key_from_env()), time.sleep
        if judge_mod.catalog_entry(client, cfg.model) is None:
            raise judge_mod.JudgeError("%s is not in DeepInfra's model list any more." % cfg.model)
    else:
        from .fakes import FakeDeepInfraServer
        fake = stack.enter_context(FakeDeepInfraServer(reply=dry_reply))
        client, sleep = judge_mod.DeepInfraClient(fake.key, fake.url), (lambda s: None)
    return Judge(client, cfg, out_dir / "raw", sleep=sleep)


def _report(label: str, qid: str, built: Built, counts: str) -> None:
    print("%-14s %-10s %s · sha256 %s · %s" % (label, qid, counts, built.sha256[:16], built.path.name if built.path else "(not written)"))


def _log(out_dir: Path, built: Built) -> None:
    if built.records:
        with (out_dir / "judge_refs.jsonl").open("a", encoding="utf-8") as fh:
            for rec in built.records:
                fh.write(json.dumps(rec.to_json(), ensure_ascii=False, default=str) + "\n")


def _add_common(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("--questions", required=True, help="private JSONL of {id, text, class or types}")
    sp.add_argument("--out", required=True, help="private folder for the frozen files (data/ is git-ignored)")
    sp.add_argument("--question-id", help="comma list of question ids (default: every question that applies)")
    sp.add_argument("--types-file", help="JSON {question_id: [primary, secondary]}")
    sp.add_argument("--run-id", default="refs")
    sp.add_argument("--live", action="store_true", help="call DeepInfra for real (costs a few cents)")
    sp.add_argument("--confirm-spend", action="store_true", help="required together with --live")


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    bp = sub.add_parser("build-pool", help="stage 1-3 of the pooled key points, after the answers exist and before scoring")
    _add_common(bp)
    bp.add_argument("--answers", required=True, help="a run folder (with answers.jsonl) or an answers.jsonl file")
    bp.add_argument("--seed", default=DEFAULT_SEED, help="seed of the answer shuffle (recorded in the file)")
    bp.add_argument("--min-cells", type=int, default=DEFAULT_MIN_CELLS)
    bp.add_argument("--per-cell", type=int, default=DEFAULT_PER_CELL)
    bp.add_argument("--only-cells", help="comma list of cell ids to include")
    bp.add_argument("--keep-unstable", action="store_true", help="keep pooled points that the second merge pass did not make")
    bp.add_argument("--leave-out", help="D108: kinds listed but not pooled: condition (QN-B5 is then N/A). Default: condition. none = pool everything, as before D108")
    pp = sub.add_parser("persona-flags", help="the persona details and terms that matter for each question, before any answer exists")
    _add_common(pp)
    pp.add_argument("--persona-file", required=True, help="the private persona prompt text")
    pp.add_argument("--keep-unstable", action="store_true", help="keep flags that the second pass did not make")
    pp.add_argument("--leave-out", help="D108: kinds asked for but not kept: term (ST-S5 is then N/A). Default: term. none = keep everything, as before D108")
    qp = sub.add_parser("question-lists", help="the frozen parts of each question (QL-S2), before any answer exists")
    _add_common(qp)
    qp.add_argument("--keep-unstable", action="store_true", help="keep parts that the second pass did not make")
    vp = sub.add_parser("verify", help="re-check a frozen file: its hash, its kind and (for a pool) its consistency")
    vp.add_argument("file")
    vp.add_argument("--expect-sha256", default="", help="the hash the run record holds")
    args = ap.parse_args(argv)

    if args.cmd == "verify":
        try:
            doc = load_frozen(args.file, expect_sha256=args.expect_sha256)
        except ReferenceFileError as exc:
            sys.stderr.write("NOT VERIFIED: %s\n" % exc)
            return 1
        print("verified · %s · question %s · sha256 %s" % (doc.get("kind"), doc.get("question_id"), doc["sha256"]))
        return 0

    if args.live and not args.confirm_spend:
        sys.stderr.write("Refusing to call DeepInfra without --confirm-spend.\n")
        return 2
    out_dir = Path(args.out)
    try:
        questions = {str(r["id"]): r for r in read_jsonl(Path(args.questions))}
        if not questions:
            raise ValueError("no questions found in %s" % args.questions)
        types = _types(questions, Path(args.types_file) if args.types_file else None)
        wanted = [q.strip() for q in args.question_id.split(",")] if args.question_id else list(questions)
        unknown = [q for q in wanted if q not in questions]
        if unknown:
            raise ValueError("question id not in the questions file: %s" % ", ".join(unknown))
        persona = Path(args.persona_file).read_text(encoding="utf-8") if args.cmd == "persona-flags" else ""
        answers_by_q: dict[str, list[PoolAnswer]] = {}
        if args.cmd == "build-pool":
            src = Path(args.answers)
            rows = read_jsonl(answer_store.answers_path(src))
            keep = {c.strip() for c in args.only_cells.split(",")} if args.only_cells else None
            for r in latest_rows(rows, keep):                   # a re-run of an answer: the last line wins
                if r.get("status") == "ok" and str(r.get("answer_text") or "").strip():
                    answers_by_q.setdefault(str(r.get("question_id")), []).append(
                        PoolAnswer(str(r.get("cell_id")), model_note.body(str(r["answer_text"])), int(r.get("repetition") or 1)))
            if not answers_by_q:
                raise ValueError("no answer with status ok in %s" % src)
        out_dir.mkdir(parents=True, exist_ok=True)
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2

    failures, spent = 0, 0.0
    print("%s · %s · %d question(s) · out %s" % ("LIVE" if args.live else "DRY RUN (fake judge: the content means nothing)", args.cmd, len(wanted), out_dir))
    with contextlib.ExitStack() as stack:
        try:
            judge = _make_judge(args.live, out_dir, stack)
        except judge_mod.JudgeError as exc:
            sys.stderr.write("STOPPED: %s\n" % exc)
            return 2
        for qid in wanted:
            text = str(questions[qid]["text"])
            try:
                kind_of = {"build-pool": KIND_POOL, "persona-flags": KIND_PERSONA, "question-lists": KIND_LISTS}[args.cmd]
                existing = default_path(out_dir, kind_of, qid)
                if existing.exists():                         # a frozen file is never rebuilt or overwritten: check it and move on
                    frozen = load_frozen(existing, kind=kind_of)
                    print("%-14s %-10s already frozen and verified · sha256 %s · %s" % (args.cmd, qid, frozen["sha256"][:16], existing.name))
                    continue
                if args.cmd == "build-pool":
                    if types[qid] in NOT_COVERED_TYPES:
                        print("%-14s %-10s skipped: type %s (QN-S1 and QN-B5 are N/A there)" % ("pool", qid, types[qid]))
                        continue
                    if qid not in answers_by_q:
                        print("%-14s %-10s skipped: no answer with status ok" % ("pool", qid))
                        continue
                    built = build_pool(judge, question_id=qid, question=text, answers=answers_by_q[qid], run_id=args.run_id, seed=args.seed,
                                       min_cells=args.min_cells, per_cell=args.per_cell, keep_unstable=args.keep_unstable, out_dir=out_dir,
                                       leave_out=_leave_out_arg(args.leave_out, "build-pool"))
                    c = built.doc["checks"]
                    _report("pool", qid, built, "%d claims, %d conditions%s from %d cells · merge disagreement %s · dropped quotes %d" % (
                        c["pooled"]["claim"], c["pooled"]["condition"], " (left out, D108)" if "condition" in built.doc.get("left_out", []) else "", c["cells"],
                        {k: (v.get("agreement") or {}).get("disagreement") for k, v in c["merge"].items()}, c["stage1"]["quote_not_in_answer"]))
                elif args.cmd == "persona-flags":
                    built = build_persona_flags(judge, question_id=qid, question=text, persona=persona, run_id=args.run_id,
                                                keep_unstable=args.keep_unstable, out_dir=out_dir,
                                                leave_out=_leave_out_arg(args.leave_out, "persona-flags"))
                    c = built.doc["checks"]
                    _report("persona-flags", qid, built, "%d details, %d terms%s · disagreement %s" % (
                        c["flagged"]["detail"], c["flagged"]["term"], " (left out, D108)" if "term" in built.doc.get("left_out", []) else "",
                        c["agreement"].get("disagreement")))
                else:
                    built = freeze_question_lists(judge, qid, text, types[qid], run_id=args.run_id, keep_unstable=args.keep_unstable, out_dir=out_dir)
                    c = built.doc["checks"]
                    _report("question-lists", qid, built, "%d parts · disagreement %s%s" % (
                        len(built.doc["parts"]), c["agreement"].get("disagreement"), " · " + built.doc["reason"] if built.doc["reason"] else ""))
                _log(out_dir, built)
                spent += _cost(built.records)
            except (BuildError, ReferenceFileError) as exc:
                failures += 1
                print("%-14s %-10s NOT FROZEN: %s" % (args.cmd, qid, exc))
    print("judge spend this call: $%.4f%s" % (spent, " (dry run: synthetic)" if not args.live else ""))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
