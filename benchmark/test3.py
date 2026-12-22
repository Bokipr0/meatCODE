# Last updated: 2026-12-22 17:05 UTC · Claude (Sonnet 5.5) for Lior · D104: Test 3, the evidence profile, a third weighting of the same verdicts, computed offline beside Test 1 and Test 2
"""Test 3, the evidence profile (D104). Code only: no model, no network, no key, no cost.

Lior, 22 Dec 2026, in the question dialog: "do a 3rd test and publish on google sheet according to rules". Test 1 weights every parameter equally, Test 2 uses the
weights table (v0.2). Test 3 is a THIRD weighting of the SAME judge verdicts: the Test 2 table with each parameter's weights multiplied by one fixed factor
(a private file of factors, chosen BEFORE a run by a stated principle and never retuned on scores). It asks the question the MeatCODE claim is about: is the
answer focused, cited, relevant to its question and honest about the strength of its evidence, and is it the same from one repetition to the next?

What this module does and does not do:
  * It reads a finished score stage (`<run>/scoring/scores.jsonl`, `consistency.jsonl`, `results.json`) and calls `scoring.summarise` with a derived weights table.
    The judge is never called again, `scoring.py`, `score_run.py` and `sheet_sync.py` are not changed, and Tests 1 and 2 stay exactly as they were computed.
  * It writes `<run>/test3/test3.json`, and `tab_rows(run_dir)` gives the rows of the results tab `<run id>-test3` (the sheet code decides where it goes: a results tab).
  * The factors file is frozen by its sha256. `--expect-sha256` refuses a file that is not the one that was frozen, so nobody can retune the factors after a run.
  * Beside the index it reports what no weighting can hide: the parameters at the ceiling for every cell (they carry no information), a table of how often the best
    MeatCODE cell beats each other cell under RANDOM weightings (seeded), the spread of a cell's index between its repetitions, and how much the source sets of the
    repetitions of one question overlap. The last two read the run's own repetitions (a blank chat each time): they measure run-to-run noise, not context drift.

    python3 -m benchmark.test3 check --weights <weights.json> --factors <factors.json>
    python3 -m benchmark.test3 score --run-dir <run folder> --weights <weights.json> --factors <factors.json> --questions <questions.jsonl> [--types-file T] [--expect-sha256 H]
    python3 -m benchmark.test3 show  --run-dir <run folder>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

from . import answer_store, scoring

VERSION = "test3-1"
NAME = "Test 3 (evidence profile)"
OUT_DIR, OUT_FILE = "test3", "test3.json"
DRAWS_DEFAULT = 5000
SEED_DEFAULT = "test3-sensitivity-v1"
CEILING = 95.0                          # a parameter whose mean is at least this for EVERY ranked cell separates nothing
MEATCODE_PREFIX = "meatcode"            # cell ids read `<arm>:<vendor>:<model or cell>:<level>`; the arm of the MeatCODE cells is `meatcode`

TAB_HEADER = ["cell", "answers", "Test 3 index", "95% low", "95% high", "rank Test 3", "Test 2 index", "rank Test 2", "Test 1 index", "rank Test 1",
              "rank change Test 2 to 3", "share of random weightings with this cell first (%)", "median rank under random weightings",
              "spread of the index between repetitions (SD, points)", "questions with 2+ repetitions", "source overlap between repetitions (%)", "calibration"]


class Test3Error(Exception):
    """A clear reason Test 3 cannot be computed. Never holds question or answer text."""


def sha256_of(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def code_sha256() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def load_factors(path: str | Path) -> dict[str, Any]:
    """{"version": str, "factors": {parameter id: number >= 0}, "why": {id: short reason}} (a private file). A factor of 1 is a parameter left as in the table."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Test3Error(f"The factors file cannot be read: {exc}") from None
    if not isinstance(data, Mapping) or not isinstance(data.get("factors"), Mapping) or not data["factors"]:
        raise Test3Error('The factors file needs a "version" and a non-empty object "factors" {parameter id: factor}.')
    for pid, f in data["factors"].items():
        if isinstance(f, bool) or not isinstance(f, (int, float)) or not math.isfinite(f) or f < 0:
            raise Test3Error(f"The factor for {pid} must be a number of at least 0.")
    return dict(data)


def derive_raw(base: Mapping[str, Any], factors: Mapping[str, Any], version: str = "") -> dict[str, Any]:
    """The Test 2 table (as read from its JSON) with every parameter's weights multiplied by its factor (default 1). A factor for a parameter the table does not
    have is an ERROR (a misspelt id must not pass as a no-op). The table's own `requires` and `reference` rules stay, so a parameter that is out of the index
    in Test 2 (a prompt rule or a reference is missing) is out in Test 3 as well."""
    ids = {str(p.get("id")) for p in base.get("params", [])}
    unknown = sorted(set(factors) - ids)
    if unknown:
        raise Test3Error("The factors file names parameter(s) the weights table does not have: %s." % ", ".join(unknown))
    out = json.loads(json.dumps(base))
    for p in out["params"]:
        f = float(factors.get(str(p["id"]), 1.0))
        p["weights"] = {t: round(float(w) * f, 6) for t, w in p["weights"].items()}
    out["version"] = "%s x test3-%s" % (base.get("version", ""), version or "factors")
    return out


def derive_table(weights_path: str | Path, factors_path: str | Path) -> tuple[scoring.WeightTable, scoring.WeightTable, dict[str, Any]]:
    """-> (the base table as Test 2 uses it, the Test 3 table, the hashes and versions that identify both)."""
    raw = Path(weights_path).read_bytes()
    base_data = json.loads(raw.decode("utf-8"))
    base = scoring.table_from_dict(base_data, hashlib.sha256(raw).hexdigest())
    fac = load_factors(factors_path)
    derived = derive_raw(base_data, fac["factors"], str(fac.get("version", "")))
    d_sha = hashlib.sha256(json.dumps(derived, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    table3 = scoring.table_from_dict(derived, d_sha)
    info = {"test3_version": VERSION, "factors_version": str(fac.get("version", "")), "factors_sha256": sha256_of(factors_path),
            "factors": {k: float(v) for k, v in sorted(fac["factors"].items())}, "why": {k: str(v) for k, v in (fac.get("why") or {}).items()},
            "base_weights_version": base.version, "base_weights_sha256": base.sha256, "test3_weights_sha256": d_sha, "code_sha256": code_sha256()}
    return base, table3, info


def is_meatcode(cell: str) -> bool:
    return str(cell).split(":", 1)[0] == MEATCODE_PREFIX


# ---------------------------------------------------------------- the per-answer numbers

def _qweights(table: scoring.WeightTable, types: Mapping[str, Sequence[Optional[str]]], qid: str, rules: Any, references: Any, test: int) -> dict[str, float]:
    primary, secondary = (tuple(types[qid]) + (None,))[:2]
    return scoring.question_weights(table, primary, secondary, rules=rules, references=references, test=test)


def answer_indexes(rows: Sequence[Mapping[str, Any]], table: scoring.WeightTable, types: Mapping[str, Sequence[Optional[str]]], rules: Any, references: Any
                   ) -> dict[str, dict[str, list[float]]]:
    """{cell: {question id: [index of each repetition]}} with the table's own weights (the same rule `scoring.summarise` applies for Test 2)."""
    out: dict[str, dict[str, list[float]]] = {}
    for r in rows:
        qid = str(r["question_id"])
        w = _qweights(table, types, qid, rules, references, 2)
        res = scoring.answer_index(r.get("scores") or {}, w)
        if res.index is not None:
            out.setdefault(str(r["cell"]), {}).setdefault(qid, []).append(res.index)
    return out


def repetition_spread(per_q: Mapping[str, Sequence[float]]) -> tuple[Optional[float], int]:
    """Mean over the questions that have two or more repetitions of the sample SD of the repetitions' indexes -> (mean SD or None, such questions)."""
    sds = [statistics.stdev(v) for v in per_q.values() if len(v) >= 2]
    return (sum(sds) / len(sds) if sds else None), len(sds)


def _source_key(s: Mapping[str, Any]) -> str:
    doi = str(s.get("doi") or "").strip().lower()
    if doi:
        return "doi:" + doi.removeprefix("https://doi.org/")
    url = str(s.get("url") or s.get("id") or s.get("title") or "").strip().lower()
    for pre in ("https://", "http://", "www."):
        url = url.removeprefix(pre)
    return "url:" + url.rstrip("/")


def source_overlap(answer_rows: Iterable[Mapping[str, Any]]) -> dict[str, Optional[float]]:
    """{cell: mean pairwise Jaccard overlap (0-100) of the source sets of the repetitions of one question, averaged over the questions}. A question with fewer
    than two answered repetitions, or whose repetitions all show no source, is left out; a cell with no such question gets None."""
    by: dict[tuple[str, str], list[set[str]]] = {}
    for r in answer_rows:
        if str(r.get("status")) not in ("ok", "truncated"):
            continue
        by.setdefault((str(r.get("cell_id")), str(r.get("question_id"))), []).append({_source_key(s) for s in (r.get("sources") or []) if isinstance(s, Mapping)})
    per_cell: dict[str, list[float]] = {}
    for (cell, _q), sets in by.items():
        if len(sets) < 2 or not any(sets):
            continue
        pairs = [(a, b) for i, a in enumerate(sets) for b in sets[i + 1:]]
        j = [100.0 * len(a & b) / len(a | b) if (a | b) else 100.0 for a, b in pairs]
        per_cell.setdefault(cell, []).append(sum(j) / len(j))
    cells = {str(r.get("cell_id")) for r in answer_rows}
    return {c: (sum(per_cell[c]) / len(per_cell[c]) if per_cell.get(c) else None) for c in sorted(cells)}


# ---------------------------------------------------------------- random weightings

def sensitivity(rows: Sequence[Mapping[str, Any]], base: scoring.WeightTable, types: Mapping[str, Sequence[Optional[str]]], rules: Any, references: Any,
                ranked: Sequence[str], *, draws: int = DRAWS_DEFAULT, seed: str = SEED_DEFAULT) -> dict[str, Any]:
    """How the order of the cells depends on the weighting. Each draw gives every parameter an independent exponential weight (no table, no type); an answer's
    index is the weighted mean of the scores of the parameters that are in the index for its question (Test 1's set: in the table, rule and reference met) and have a
    score. A cell's index is the mean over its questions of the mean over its repetitions, as everywhere else. -> shares of draws in which a cell is first, the median
    rank, and how often the BEST MeatCODE cell of the draw beats each other cell. Seeded: the same rows and seed give the same table."""
    ranked = [c for c in ranked]
    pids = sorted(base.params)
    pos = {p: i for i, p in enumerate(pids)}
    groups: dict[str, dict[str, list[list[tuple[int, float]]]]] = {c: {} for c in ranked}
    for r in rows:
        cell, qid = str(r["cell"]), str(r["question_id"])
        if cell not in groups:
            continue
        inset = _qweights(base, types, qid, rules, references, 1)
        scores = r.get("scores") or {}
        items = [(pos[p], float(v)) for p, v in scores.items() if p in pos and v is not None and inset.get(p, 0.0) > 0]
        if items:
            groups[cell].setdefault(qid, []).append(items)
    usable = [c for c in ranked if groups[c]]
    if len(usable) < 2 or draws <= 0:
        return {"draws": 0, "seed": seed, "cells": usable, "note": "fewer than two cells with scores, or no draws asked: no table"}
    rng = random.Random(seed)
    first = {c: 0 for c in usable}
    rank_lists: dict[str, list[int]] = {c: [] for c in usable}
    mc = [c for c in usable if is_meatcode(c)]
    others = [c for c in usable if not is_meatcode(c)]
    beats = {c: 0 for c in others}
    for _ in range(draws):
        u = [rng.expovariate(1.0) for _ in pids]
        idx: dict[str, float] = {}
        for c in usable:
            qm = []
            for lists in groups[c].values():
                reps = []
                for items in lists:
                    den = sum(u[i] for i, _ in items)
                    reps.append(sum(u[i] * s for i, s in items) / den if den > 0 else 0.0)
                qm.append(sum(reps) / len(reps))
            idx[c] = sum(qm) / len(qm)
        order = sorted(usable, key=lambda c: -idx[c])
        first[order[0]] += 1
        for k, c in enumerate(order):
            rank_lists[c].append(k + 1)
        if mc:
            best = max(idx[c] for c in mc)
            for c in others:
                beats[c] += 1 if best > idx[c] else 0
    pct = lambda n: round(100.0 * n / draws, 1)          # noqa: E731
    return {"draws": draws, "seed": seed, "cells": usable, "first_share_pct": {c: pct(first[c]) for c in usable},
            "median_rank": {c: statistics.median(rank_lists[c]) for c in usable},
            "best_meatcode_beats_pct": {c: pct(beats[c]) for c in others} if mc else {},
            "meatcode_cells": mc, "weighting": "independent exponential weight per parameter; scores of the parameters in the index for the question"}


def ceiling_parameters(summary: Mapping[str, Any], ranked: Sequence[str]) -> list[str]:
    """Parameters scored for every ranked cell whose mean is at least CEILING for each of them: no weighting can use them to tell the cells apart."""
    per_cell = [((summary.get("cells") or {}).get(c) or {}).get("parameters") or {} for c in ranked]
    if not per_cell:
        return []
    common = set.intersection(*[set(p) for p in per_cell]) if per_cell else set()
    return sorted(p for p in common if all((pc[p].get("mean") is not None and pc[p]["mean"] >= CEILING) for pc in per_cell))


# ---------------------------------------------------------------- the run

def compute(run_dir: str | Path, *, weights_path: str | Path, factors_path: str | Path, questions_path: str | Path, types_file: Optional[str | Path] = None,
            scoring_dir: Optional[str | Path] = None, bootstrap: int = scoring.BOOTSTRAP_DEFAULT, draws: int = DRAWS_DEFAULT, seed: str = SEED_DEFAULT,
            expect_sha256: Optional[str] = None) -> dict[str, Any]:
    """Read a scored run and write `<run>/test3/test3.json`. Raises Test3Error with a plain reason; writes nothing then."""
    from . import score_run                                    # imported here: the module is also used by tools that never need the scorer
    run_dir = Path(run_dir)
    src = Path(scoring_dir) if scoring_dir else run_dir / "scoring"
    if expect_sha256 and sha256_of(factors_path) != expect_sha256:
        raise Test3Error("The factors file is not the frozen one (its sha256 differs from --expect-sha256): Test 3 is not retuned after a run.")
    results = json.loads((src / "results.json").read_text(encoding="utf-8")) if (src / "results.json").is_file() else {}
    summary = results.get("summary") or {}
    if not summary.get("cells"):
        raise Test3Error("No scored run found (no summary in results.json): run the score stage with --weights first.")
    base, table3, info = derive_table(weights_path, factors_path)
    info["weights_same_as_score_stage"] = (not summary.get("weights_sha256")) or summary["weights_sha256"] == base.sha256     # the table may have been edited since the run was scored
    rules, references, cal = summary.get("rules_in_prompt"), summary.get("references_available"), summary.get("calibration_cells") or []
    questions = {str(r["id"]): r for r in answer_store.read_jsonl(questions_path) if r.get("id")}
    try:
        types = score_run.load_types(questions, Path(types_file) if types_file else None)
    except ValueError as exc:
        raise Test3Error(str(exc)) from None
    score_rows, cons_rows = answer_store.read_jsonl(src / "scores.jsonl"), answer_store.read_jsonl(src / "consistency.jsonl")
    rows = score_run.build_rows(score_rows, cons_rows, [p for p in score_run.value_index.PARAMS if p in table3.params])
    try:
        r3 = scoring.summarise(rows, table3, types, rules=rules, references=references, run_id=str(summary.get("run_id") or results.get("run_id") or ""),
                               bootstrap=bootstrap, passfail_params=score_run.PASSFAIL_PARAMS, calibration=cal)
        r2 = scoring.summarise(rows, base, types, rules=rules, references=references, run_id=str(summary.get("run_id") or ""), bootstrap=0,
                               passfail_params=score_run.PASSFAIL_PARAMS, calibration=cal)
    except scoring.ScoringError as exc:
        raise Test3Error(str(exc)) from None
    # the official Test 2 index the score stage wrote must equal the one recomputed here from the same verdicts and table
    diffs = [c for c, v in r2["cells"].items() if abs((v["test2"]["index"] or 0.0) - (((summary["cells"].get(c) or {}).get("test2") or {}).get("index") or 0.0)) > 1e-6]
    info["matches_official_test2"] = not diffs
    if diffs:
        info["test2_differs_in_cells"] = sorted(diffs)
    ranked = [c for c in r3["cells"] if c not in set(cal)]
    spread_src = answer_indexes(rows, table3, types, rules, references)
    answers = answer_store.read_jsonl(answer_store.answers_path(run_dir))
    overlap = source_overlap(answer_store.latest_rows(answers))
    sens = sensitivity(rows, base, types, rules, references, ranked, draws=draws, seed=seed)
    cells: dict[str, Any] = {}
    for c, v in r3["cells"].items():
        sd, nq = repetition_spread(spread_src.get(c, {}))
        off = summary["cells"].get(c) or {}
        cells[c] = {"answers": v["answers"], "test3": v["test2"], "test2_index": (r2["cells"].get(c) or {}).get("test2", {}).get("index"),
                    "test1_index": (off.get("test1") or {}).get("index"), "rank_test3": r3["ranks"]["test2"].get(c), "rank_test2": r2["ranks"]["test2"].get(c),
                    "rank_test1": r3["ranks"]["test1"].get(c), "calibration": bool(v.get("calibration")), "spread_sd": sd, "questions_with_repetitions": nq,
                    "source_overlap_pct": overlap.get(c)}
    out = {"name": NAME, **info, "run_id": summary.get("run_id") or results.get("run_id"), "rules_in_prompt": rules, "references_available": references,
           "cells": cells, "ceiling_parameters": ceiling_parameters(r3, ranked), "sensitivity": sens,
           "meaning": ("Test 3 is the Test 2 table with fixed factors (private file, frozen by hash) on the same verdicts; it is a view, not a second score. "
                       "No factor was tuned on scores. Differences under about 8 points are noise at this sample size; ceiling parameters are gates, not information.")}
    folder = run_dir / OUT_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / OUT_FILE).write_text(json.dumps(out, indent=1, default=str, ensure_ascii=False), encoding="utf-8")
    return out


# ---------------------------------------------------------------- the sheet tab (rows only; the sheet code decides where the tab goes)

def _num(v: Any, nd: int = 1) -> Any:
    return "" if v is None else round(float(v), nd)


def tab_rows(run_dir: str | Path) -> Optional[tuple[list[str], list[list[Any]]]]:
    """-> (header, rows) of the `<run id>-test3` tab, or None when `compute` has not written `<run>/test3/test3.json`. Numbers and parameter ids only: no question,
    answer, key or address. The tab holds four blocks under one header: the cells, the best-MeatCODE-cell table, the definition, the factors."""
    path = Path(run_dir) / OUT_DIR / OUT_FILE
    if not path.is_file():
        return None
    d = json.loads(path.read_text(encoding="utf-8"))
    sens = d.get("sensitivity") or {}
    first, med = sens.get("first_share_pct") or {}, sens.get("median_rank") or {}
    rows: list[list[Any]] = []
    for c, v in sorted(d["cells"].items(), key=lambda kv: (kv[1].get("rank_test3") is None, kv[1].get("rank_test3") or 0, kv[0])):
        t3, r2, r3 = v.get("test3") or {}, v.get("rank_test2"), v.get("rank_test3")
        iv = t3.get("interval_95") or ["", ""]
        rows.append([c, v["answers"], _num(t3.get("index")), iv[0], iv[1], r3 if r3 is not None else "", _num(v.get("test2_index")), r2 if r2 is not None else "",
                     _num(v.get("test1_index")), v.get("rank_test1") if v.get("rank_test1") is not None else "",
                     (r3 - r2) if (r3 is not None and r2 is not None) else "", first.get(c, ""), med.get(c, ""), _num(v.get("spread_sd"), 2),
                     v.get("questions_with_repetitions", ""), _num(v.get("source_overlap_pct")), "yes" if v.get("calibration") else ""])
    blank = [""] * len(TAB_HEADER)
    rows += [blank, ["Best MeatCODE cell against each other cell, under %s random weightings (seed %s)" % (sens.get("draws", 0), sens.get("seed", ""))],
             ["cell", "share of random weightings where the best MeatCODE cell scores higher (%)"]]
    rows += [[c, p] for c, p in sorted((sens.get("best_meatcode_beats_pct") or {}).items(), key=lambda kv: -kv[1])]
    rows += [blank, ["Definition of this tab"],
             ["name", d.get("name")], ["Test 3 version", d.get("test3_version")], ["factors version", d.get("factors_version")],
             ["factors file hash (first 12)", str(d.get("factors_sha256", ""))[:12]], ["base weights version", d.get("base_weights_version")],
             ["base weights hash (first 12)", str(d.get("base_weights_sha256", ""))[:12]], ["Test 3 weights hash (first 12)", str(d.get("test3_weights_sha256", ""))[:12]],
             ["Test 2 recomputed here equals the official Test 2 of the score stage", "yes" if d.get("matches_official_test2") else "NO: see the run's test3.json"],
             ["weights file is the one the score stage used", "yes" if d.get("weights_same_as_score_stage", True) else "NO (edited since the run was scored)"],
             ["ceiling parameters (mean 95+ for every ranked cell: they separate nothing)", ", ".join(d.get("ceiling_parameters") or []) or "none"],
             ["how to read it", d.get("meaning", "")], blank, ["Factors (Test 3 weight = Test 2 weight x factor; parameters not listed have factor 1)"],
             ["parameter", "factor", "reason"]]
    why = d.get("why") or {}
    rows += [[p, f, why.get(p, "")] for p, f in sorted((d.get("factors") or {}).items()) if f != 1.0]
    return list(TAB_HEADER), rows


# ---------------------------------------------------------------- command line

def _print_cells(d: Mapping[str, Any]) -> None:
    print("%-46s %8s %6s %6s %6s %5s %9s" % ("cell", "Test 3", "T3 rk", "T2 rk", "T1 rk", "n", "spread"))
    for c, v in sorted(d["cells"].items(), key=lambda kv: (kv[1].get("rank_test3") is None, kv[1].get("rank_test3") or 0)):
        ix = (v.get("test3") or {}).get("index")
        print("%-46s %8s %6s %6s %6s %5d %9s" % (c + (" [cal]" if v.get("calibration") else ""), "-" if ix is None else "%.1f" % ix, v.get("rank_test3") or "-",
                                                  v.get("rank_test2") or "-", v.get("rank_test1") or "-", v["answers"], "-" if v.get("spread_sd") is None else "%.2f" % v["spread_sd"]))
    s = d.get("sensitivity") or {}
    if s.get("best_meatcode_beats_pct"):
        print("best MeatCODE cell beats, under %d random weightings: %s" % (s["draws"], ", ".join("%s %.1f%%" % (c.split(":", 2)[-1], p) for c, p in s["best_meatcode_beats_pct"].items())))
    print("ceiling parameters: %s" % (", ".join(d.get("ceiling_parameters") or []) or "none"))
    print("recomputed Test 2 equals the official Test 2: %s ; weights file same as the score stage's: %s" % (
        "yes" if d.get("matches_official_test2") else "NO", "yes" if d.get("weights_same_as_score_stage", True) else "NO"))


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Test 3, the evidence profile: a third weighting of the same verdicts (offline, free).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="derive the Test 3 table and print the factor of every parameter (free)")
    c.add_argument("--weights", required=True)
    c.add_argument("--factors", required=True)
    s = sub.add_parser("score", help="compute Test 3 for a scored run and write <run>/test3/test3.json")
    s.add_argument("--run-dir", required=True)
    s.add_argument("--weights", required=True)
    s.add_argument("--factors", required=True)
    s.add_argument("--questions", required=True)
    s.add_argument("--types-file")
    s.add_argument("--scoring-dir")
    s.add_argument("--bootstrap", type=int, default=scoring.BOOTSTRAP_DEFAULT)
    s.add_argument("--draws", type=int, default=DRAWS_DEFAULT)
    s.add_argument("--seed", default=SEED_DEFAULT)
    s.add_argument("--expect-sha256", help="the frozen sha256 of the factors file: a different file is refused")
    w = sub.add_parser("show", help="print the stored Test 3 of a run")
    w.add_argument("--run-dir", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            base, t3, info = derive_table(a.weights, a.factors)
            print("factors file sha256 %s ; base weights %s ; Test 3 weights %s" % (info["factors_sha256"][:12], base.version, t3.version))
            for pid, spec in sorted(base.params.items()):
                f = info["factors"].get(pid, 1.0)
                print("  %-7s factor %-4s  max type weight %s -> %s" % (pid, f, max(spec.weights.values() or [0]), max(t3.params[pid].weights.values() or [0])))
            return 0
        if a.cmd == "score":
            d = compute(a.run_dir, weights_path=a.weights, factors_path=a.factors, questions_path=a.questions, types_file=a.types_file, scoring_dir=a.scoring_dir,
                        bootstrap=a.bootstrap, draws=a.draws, seed=a.seed, expect_sha256=a.expect_sha256)
            _print_cells(d)
            return 0
        path = Path(a.run_dir) / OUT_DIR / OUT_FILE
        if not path.is_file():
            sys.stderr.write("No Test 3 for this run yet: run `score` first.\n")
            return 2
        _print_cells(json.loads(path.read_text(encoding="utf-8")))
        return 0
    except Test3Error as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
