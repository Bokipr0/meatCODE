# Last updated: 2026-12-21 21:17 UTC · Claude (Sonnet 5.5, advisory 2) · D82 summarise(calibration=...): calibration cells are scored but not ranked, left out of rank changes and the four-views order · earlier 2026-12-20 20:21 UTC · Claude (Sonnet 5.5, advisory 2) · D51: docstring says pass agreement · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: comparison views (graded and without pass/fail) beside Test 1 and Test 2 · earlier 2026-12-20 10:44 UTC · Claude (Sonnet 5.5, advisory) · per-question parameters (ST-S6) are counted once per (question, cell) in the parameter table, not once per repetition · earlier 2026-12-19 23:54 UTC · Claude (Sonnet 5.5, advisory) · references switch (a run without answer keys is scored on what needs none) · earlier 2026-12-19 23:44 UTC: NEW: the index of the benchmark (weights table, per-answer index, Test 1 and Test 2 from the same scores, per-parameter table, bootstrap) and the `check` command that shows what a weights table does
"""From per-parameter scores to the benchmark's numbers. Code only: no model, no network, no key, no cost.

Brief 6C.5, 6D.3, decisions D13, D24, D27, D33, D35. The judge returns verdicts, the recipes turn them into 0-100 scores per parameter
(WP4, not written yet), and THIS module turns the scores into indexes:

  * `WeightTable`: parameter weights per question type, loaded from a private JSON file (the weights are private; none are in this
    code). The sha256 of the file is carried into every result so a freeze can be checked afterwards.
  * `question_weights`: the weight of each parameter for one question. Primary type only, or (2 x primary + secondary) / 3. A parameter
    whose weight is 0 is out of the index (reported, not counted). A parameter that `requires` a prompt rule counts only when that rule
    is in the prompt that was run (a model cannot be scored on a rule it was never given). Test 1 gives every in-index parameter weight 1,
    Test 2 uses the table; both read the same scores.
  * References: a parameter may need a reference (an answer key, a coverage flag, a list). `references` says which kinds exist for the run; a
    parameter whose kind is missing is left out of both tests but still reported. With none, the reference-free core is scored (D37/D38:
    run 1 has no answer keys from Daniel).
  * `answer_index`: sum(w x score) / sum(w) over the in-index parameters that have a score. A parameter with no score because the key says
    N/A is left out; one that is missing is counted in `missing` and also left out, so the report shows how complete the answer is.
  * `summarise`: per cell, the index of every answer, the mean of the repetitions of a question, the mean over questions (each question
    weighs the same), a bootstrap interval over questions and repetitions (D33), and a per-parameter table (mean, spread, scored, N/A).
    Test 1 against Test 2 is shown as two rankings of the cells.

There is NO pass/fail gate (D35, 20 Dec 2026). The self-check numbers of the judge (planted errors, padding and order-swap probes,
pass agreement, quote check) travel beside the scores in `checks` and are reported; they never drop, flag or change a score.

    python3 -m benchmark.scoring check --weights <weights.json> --types AP,TRAP [--rules reading_line,paraphrase_only] [--references type_tag,...]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

BOOTSTRAP_DEFAULT = 2000
PER_QUESTION_PARAMS = frozenset({"ST-S6"})    # scored once per (question, cell) and carried on every repetition: counted once in the parameter table


class ScoringError(Exception):
    """A clear reason a weights table, a score or a question type cannot be used. Never holds question or answer text."""


@dataclass(frozen=True)
class ParamSpec:
    id: str
    tab: str
    weights: Mapping[str, float]
    requires: tuple[str, ...] = ()      # prompt rules that must have been in the prompt that was run
    reference: Optional[str] = None     # the kind of reference the recipe needs (a key, a flag, a list); None: it scores from the answer alone


@dataclass(frozen=True)
class WeightTable:
    version: str
    types: tuple[str, ...]
    params: Mapping[str, ParamSpec]
    sha256: str


def table_from_dict(data: Mapping[str, Any], sha256: Optional[str] = None) -> WeightTable:
    """Validate and build a table. Shape: {"version": str, "types": [..], "params": [{"id", "tab", "weights": {type: number}, "requires": [..]}]}"""
    if not isinstance(data, Mapping) or not isinstance(data.get("params"), list) or not isinstance(data.get("types"), list):
        raise ScoringError("A weights table needs \"version\", \"types\" and a list \"params\".")
    types = tuple(str(t) for t in data["types"])
    if not types or len(set(types)) != len(types):
        raise ScoringError("The weight types must be a non-empty list without repeats.")
    params: dict[str, ParamSpec] = {}
    for item in data["params"]:
        pid = str(item.get("id", "")).strip() if isinstance(item, Mapping) else ""
        if not pid:
            raise ScoringError("Every parameter needs an id.")
        if pid in params:
            raise ScoringError(f"Parameter {pid} appears twice.")
        weights = item.get("weights")
        if not isinstance(weights, Mapping):
            raise ScoringError(f"Parameter {pid} has no weights.")
        clean: dict[str, float] = {}
        for t, w in weights.items():
            if t not in types:
                raise ScoringError(f"Parameter {pid} has a weight for an unknown type {t!r}.")
            if isinstance(w, bool) or not isinstance(w, (int, float)) or not math.isfinite(w) or w < 0:
                raise ScoringError(f"Parameter {pid}: the weight for {t} must be a number of at least 0.")
            clean[t] = float(w)
        params[pid] = ParamSpec(id=pid, tab=str(item.get("tab", "")), weights=clean,
                                requires=tuple(str(r) for r in (item.get("requires") or ())),
                                reference=(str(item["reference"]) if item.get("reference") else None))
    if not params:
        raise ScoringError("A weights table needs at least one parameter.")
    digest = sha256 or hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return WeightTable(version=str(data.get("version", "")), types=types, params=params, sha256=digest)


def load_weights(path: str | Path) -> WeightTable:
    raw = Path(path).read_bytes()
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise ScoringError(f"The weights file is not valid JSON: {exc}") from None
    return table_from_dict(data, hashlib.sha256(raw).hexdigest())


def question_weights(table: WeightTable, primary: str, secondary: Optional[str] = None, *,
                     rules: Optional[Iterable[str]] = None, references: Optional[Iterable[str]] = None,
                     test: int = 2) -> dict[str, float]:
    """The weight of every parameter for one question. `rules`: the prompt rules that were really in the prompt (None: all of them).
    `references`: the kinds of reference that exist for this run (None: all of them); a parameter whose reference is not among them is
    left out of both tests, so a run without answer keys can still be scored on what needs none."""
    if test not in (1, 2):
        raise ScoringError("test must be 1 (every in-index weight 1) or 2 (the table).")
    for t in (primary, secondary):
        if t is not None and t not in table.types:
            raise ScoringError(f"Unknown question type {t!r}; the table has {list(table.types)}.")
    present = None if rules is None else set(rules)
    have = None if references is None else set(references)
    out: dict[str, float] = {}
    for pid, spec in table.params.items():
        wp = spec.weights.get(primary, 0.0)
        w = wp if secondary is None else (2.0 * wp + spec.weights.get(secondary, 0.0)) / 3.0
        if present is not None and any(r not in present for r in spec.requires):
            w = 0.0
        if have is not None and spec.reference is not None and spec.reference not in have:
            w = 0.0
        out[pid] = (1.0 if w > 0 else 0.0) if test == 1 else w
    return out


@dataclass(frozen=True)
class IndexResult:
    index: Optional[float]          # 0-100, or None when no in-index parameter has a score
    weight_used: float
    used: int                       # in-index parameters that have a score
    na: int                         # in-index parameters the key marks N/A
    missing: tuple[str, ...]        # in-index parameters with no score and no N/A: the answer is incomplete


def check_scores(scores: Mapping[str, Optional[float]], weights: Mapping[str, float]) -> None:
    for pid, value in scores.items():
        if pid not in weights:
            raise ScoringError(f"A score for {pid!r} was given, but the weights table has no such parameter.")
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.0 <= value <= 100.0):
            raise ScoringError(f"The score for {pid} must be a number from 0 to 100, or None for N/A.")


def answer_index(scores: Mapping[str, Optional[float]], weights: Mapping[str, float]) -> IndexResult:
    check_scores(scores, weights)
    total = acc = 0.0
    used = na = 0
    missing: list[str] = []
    for pid, w in weights.items():
        if w <= 0:
            continue
        if pid not in scores:
            missing.append(pid)
        elif scores[pid] is None:
            na += 1
        else:
            acc += w * float(scores[pid])
            total += w
            used += 1
    return IndexResult(acc / total if total > 0 else None, total, used, na, tuple(missing))


def average_passes(passes: Sequence[Mapping[str, Optional[float]]]) -> dict[str, Optional[float]]:
    """Average the judge's passes per parameter (D18). None only if every pass says N/A; a parameter a pass lacks uses the other passes."""
    out: dict[str, Optional[float]] = {}
    for pid in dict.fromkeys(p for one in passes for p in one):
        values = [one[pid] for one in passes if pid in one and one[pid] is not None]
        out[pid] = sum(values) / len(values) if values else None
    return out


def _mean(values: Sequence[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _bootstrap(per_question: Mapping[str, Sequence[float]], seed: str, n: int) -> Optional[list[float]]:
    """95% interval of the cell index: resample the questions, then the repetitions inside each chosen question."""
    questions = [q for q, v in per_question.items() if v]
    if n <= 0 or not questions:
        return None
    rng = random.Random(seed)
    means: list[float] = []
    for _ in range(n):
        picked = [rng.choice(questions) for _ in questions]
        means.append(sum(sum(rng.choice(per_question[q]) for _ in per_question[q]) / len(per_question[q]) for q in picked) / len(picked))
    means.sort()
    return [round(means[int(0.025 * (n - 1))], 3), round(means[int(math.ceil(0.975 * (n - 1)))], 3)]


VIEWS = ("graded", "without_pass_fail")          # D51: the two comparison views beside the official Test 1 and Test 2
VIEW_KEYS = {(1, None): 1, (2, None): 2, (1, "graded"): "graded1", (2, "graded"): "graded2", (1, "without_pass_fail"): "nopf1", (2, "without_pass_fail"): "nopf2"}


def _block(per_q: Mapping[str, Sequence[float]], rows: Sequence[Mapping[str, Any]], cell: str, seed: str, bootstrap: int) -> dict[str, Any]:
    q_means = {q: _mean(v) for q, v in per_q.items() if v}
    return {"index": _mean([m for m in q_means.values() if m is not None]), "interval_95": _bootstrap(per_q, seed, bootstrap),
            "questions": {q: round(m, 3) for q, m in sorted(q_means.items()) if m is not None},
            "questions_without_index": sorted(q for q in {str(r['question_id']) for r in rows if str(r['cell']) == cell} if q not in q_means)}


def _ranks(result_cells: Mapping[str, Any], pick: Any) -> dict[str, int]:
    have = {c: pick(v) for c, v in result_cells.items()}
    ordered = sorted((c for c, b in have.items() if b and b.get("index") is not None), key=lambda c: -have[c]["index"])
    return {c: i + 1 for i, c in enumerate(ordered)}


def summarise(answers: Iterable[Mapping[str, Any]], table: WeightTable, question_types: Mapping[str, Sequence[Optional[str]]], *,
              rules: Optional[Iterable[str]] = None, references: Optional[Iterable[str]] = None, run_id: str = "",
              bootstrap: int = BOOTSTRAP_DEFAULT, passfail_params: Iterable[str] = (), calibration: Iterable[str] = ()) -> dict[str, Any]:
    """answers: dicts with cell, question_id, repetition, scores {parameter: 0-100 or None} (the judge's passes already averaged) and
    optionally checks {...} and graded_scores {pass/fail parameter: 100 x the share of its units that passed}. question_types: {question_id:
    (primary, secondary or None)}.

    D51 (Lior, 20 Dec): with `passfail_params` (the pass/fail recipes) the result also carries two COMPARISON VIEWS computed from the same verdicts,
    beside the official Test 1 and Test 2 which stay exactly as defined: `graded` (each pass/fail parameter that has a graded value uses it instead
    of its 100 or 0) and `without_pass_fail` (those parameters left out, the other weights renormalised, as `answer_index` always does). Each view
    is given for both weightings (`views[view]["test1"|"test2"]`); the report's four headline views use Test 2's weights. `view_order` says whether
    the order of the cells holds across the four headline views. Nothing here decides a winner (open item 22).

    D82 (Lior, 21 Dec): the cells named in `calibration` (see benchmark/calibration.py) are computed like any other cell (index, interval, parameters) and marked
    `calibration: true`, but they get NO rank, are left out of the rank changes and of the order across the four views, and are listed in `calibration_cells`."""
    pf = set(passfail_params)
    cal_given = {str(c) for c in calibration}
    rules = None if rules is None else sorted(set(rules))
    references = None if references is None else sorted(set(references))
    rows = list(answers)
    cells: dict[str, dict[str, Any]] = {}
    for row in rows:
        cell, qid = str(row["cell"]), str(row["question_id"])
        if qid not in question_types:
            raise ScoringError(f"Question {qid!r} has no type in the question types given.")
        primary, secondary = (tuple(question_types[qid]) + (None,))[:2]
        entry = cells.setdefault(cell, {"answers": 0, "idx": {k: {} for k in VIEW_KEYS.values()}, "params": {}, "incomplete": 0, "checks": 0, "seen": set()})
        entry["answers"] += 1
        entry["checks"] += 1 if row.get("checks") else 0                     # carried and counted, never used to change a score
        scores = row.get("scores") or {}
        graded = {k: float(v) for k, v in (row.get("graded_scores") or {}).items() if k in pf and scores.get(k) is not None and v is not None}
        for test in (1, 2):
            w = question_weights(table, primary, secondary, rules=rules, references=references, test=test)
            res = answer_index(scores, w)
            if res.index is not None:
                entry["idx"][test].setdefault(qid, []).append(res.index)
            if test == 2 and res.missing:
                entry["incomplete"] += 1
            if pf:                                                                  # D51: the comparison views, from the same verdicts
                res_g = answer_index({**scores, **graded}, w)
                if res_g.index is not None:
                    entry["idx"][VIEW_KEYS[(test, "graded")]].setdefault(qid, []).append(res_g.index)
                res_n = answer_index(scores, {k: (0.0 if k in pf else v) for k, v in w.items()})
                if res_n.index is not None:
                    entry["idx"][VIEW_KEYS[(test, "without_pass_fail")]].setdefault(qid, []).append(res_n.index)
        for pid, value in scores.items():
            if pid in PER_QUESTION_PARAMS:
                if (qid, pid) in entry["seen"]:
                    continue
                entry["seen"].add((qid, pid))
            slot = entry["params"].setdefault(pid, {"values": [], "na": 0})
            if value is None:
                slot["na"] += 1
            else:
                slot["values"].append(float(value))
    result_cells: dict[str, Any] = {}
    for cell, entry in sorted(cells.items()):
        out: dict[str, Any] = {"answers": entry["answers"], "answers_with_missing_scores": entry["incomplete"],
                               "answers_with_checks": entry["checks"]}
        if cell in cal_given:
            out["calibration"] = True                                              # D82: shown beside the ranked cells, never ranked
        for test in (1, 2):
            out[f"test{test}"] = _block(entry["idx"][test], rows, cell, f"{run_id}|{cell}|test{test}", bootstrap)
        if pf:
            out["views"] = {v: {f"test{t}": _block(entry["idx"][VIEW_KEYS[(t, v)]], rows, cell, f"{run_id}|{cell}|{v}|test{t}", bootstrap) for t in (1, 2)}
                            for v in VIEWS}
        out["parameters"] = {pid: {"scored": len(s["values"]), "na": s["na"],
                                   "mean": round(_mean(s["values"]), 3) if s["values"] else None,
                                   "sd": round(statistics.stdev(s["values"]), 3) if len(s["values"]) > 1 else (0.0 if s["values"] else None)}
                             for pid, s in sorted(entry["params"].items())}
        result_cells[cell] = out
    cal = sorted(c for c in result_cells if c in cal_given)
    ranked_cells = {c: v for c, v in result_cells.items() if c not in cal_given}        # D82: the calibration cells are not ranked
    ranks = {}
    for test in (1, 2):
        ordered = sorted((c for c in ranked_cells if ranked_cells[c][f"test{test}"]["index"] is not None),
                         key=lambda c: -ranked_cells[c][f"test{test}"]["index"])
        ranks[f"test{test}"] = {c: i + 1 for i, c in enumerate(ordered)}
    changed = {c: [ranks["test1"][c], ranks["test2"][c]] for c in ranks["test1"] if c in ranks["test2"] and ranks["test1"][c] != ranks["test2"][c]}
    result: dict[str, Any] = {"weights_version": table.version, "weights_sha256": table.sha256, "rules_in_prompt": rules, "references_available": references,
                              "run_id": run_id, "gate": "none (D35): checks are reported beside the scores and never change them", "cells": result_cells,
                              "ranks": ranks, "rank_changes_test1_to_test2": changed, "calibration_cells": cal}
    if pf:
        ranks["graded"] = _ranks(ranked_cells, lambda v: v["views"]["graded"]["test2"])
        ranks["without_pass_fail"] = _ranks(ranked_cells, lambda v: v["views"]["without_pass_fail"]["test2"])
        everywhere = [c for c in ranked_cells if all(c in ranks[k] for k in ("test1", "test2", "graded", "without_pass_fail"))]
        order_of = lambda k: [c for c in sorted(everywhere, key=lambda c: ranks[k][c])]      # noqa: E731
        moves = {c: {k: ranks[k][c] for k in ("test1", "test2", "graded", "without_pass_fail")} for c in everywhere
                 if len({ranks[k][c] for k in ("test1", "test2", "graded", "without_pass_fail")}) > 1}
        result["view_order"] = {"views": ["test1", "test2", "graded", "without_pass_fail"], "cells_compared": len(everywhere),
                                "same_order_in_all_views": bool(everywhere) and not moves and all(order_of(k) == order_of("test2") for k in ranks),
                                "cells_whose_rank_differs": moves, "passfail_params": sorted(pf),
                                "weights_of_the_two_comparison_views": "Test 2 (the table); the Test 1 versions are in cells[...][views]"}
    return result


# ---------------------------------------------------------------- check: what does a weights table do? --------------------------------
def check_table(table: WeightTable, types: Sequence[str], rules: Optional[Iterable[str]] = None,
                references: Optional[Iterable[str]] = None) -> dict[str, Any]:
    """For each question type: the in-index parameters, the weight per tab, the heaviest parameters, and how far Test 2 is from Test 1."""
    out: dict[str, Any] = {"weights_version": table.version, "weights_sha256": table.sha256,
                           "rules_in_prompt": None if rules is None else sorted(set(rules)),
                           "references_available": None if references is None else sorted(set(references)), "types": {}}
    for t in types:
        w2 = question_weights(table, t, rules=rules, references=references, test=2)
        inx = {p: w for p, w in w2.items() if w > 0}
        total = sum(inx.values())
        tabs: dict[str, dict[str, float]] = {}
        for p, w in inx.items():
            slot = tabs.setdefault(table.params[p].tab or "?", {"params": 0, "weight": 0.0})
            slot["params"] += 1
            slot["weight"] += w
        n = len(inx)
        cosine = (sum(inx.values()) / (math.sqrt(n) * math.sqrt(sum(w * w for w in inx.values())))) if n else None
        out["types"][t] = {
            "in_index": n, "total_weight": round(total, 3),
            "tabs": {k: {"params": v["params"], "weight": round(v["weight"], 3),
                         "share_test2": round(v["weight"] / total, 4) if total else None,
                         "share_test1": round(v["params"] / n, 4) if n else None} for k, v in tabs.items()},
            "heaviest": sorted(((p, w) for p, w in inx.items()), key=lambda x: (-x[1], x[0]))[:8],
            "cosine_test1_test2": round(cosine, 4) if cosine is not None else None,
            "out_by_rule_or_reference": sorted(p for p, s in table.params.items() if s.weights.get(t, 0) > 0 and w2[p] == 0),
            "references_needed": sorted({s.reference for p, s in table.params.items() if p in inx and s.reference}),
            "zero_weight": sorted(p for p, s in table.params.items() if s.weights.get(t, 0) == 0)}
    return out


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    ck = sub.add_parser("check", help="show what a weights table does for the chosen question types")
    ck.add_argument("--weights", required=True, help="the private weights JSON")
    ck.add_argument("--types", required=True, help="comma-separated question types, e.g. AP,TRAP")
    ck.add_argument("--references", default=None, help="comma-separated kinds of reference that exist (omit: all; empty: none, the reference-free core)")
    ck.add_argument("--rules", default=None, help="comma-separated prompt rules that were in the prompt (omit: all count; empty: none)")
    args = ap.parse_args(argv)
    try:
        table = load_weights(args.weights)
        rules = None if args.rules is None else [r for r in args.rules.split(",") if r.strip()]
        refs = None if args.references is None else [r for r in args.references.split(",") if r.strip()]
        report = check_table(table, [t.strip() for t in args.types.split(",") if t.strip()], rules, refs)
    except (ScoringError, OSError) as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
