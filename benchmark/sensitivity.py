# Last updated: 2026-12-28 16:11 UTC · Claude (Opus 5.6) for Lior · also the ranking without each question, and on the answerable and the trap questions alone · earlier 2026-12-28 13:53 UTC · Claude (Opus 5.6) for Lior · NEW (D112): the ranking without each parameter, from the saved verdicts
"""The ranking without each parameter (D112, Lior, 27 Dec 2026: "freeze v0.2 as is, show the sensitivity"). Code only: no model, no network, no key, no cost.

The weights table of a run is frozen and stays as it is. This module reads a finished score stage (`<run>/scoring/`), takes one parameter out of the index at a time (its weight
set to 0, the other weights renormalised as `scoring.answer_index` always does) and says what that does to the order of the cells in Test 2. It writes
`<run>/sensitivity.json`; the report prints it next to the ranking. It does the same with the questions: one left out at a time, then the answerable questions alone and the trap
questions alone. It is a view of the same verdicts: no score, weight or rank of the run changes.

    python3 -m benchmark.sensitivity --run-dir <run folder> --weights <weights.json> --questions <questions.jsonl> [--types-file T]
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from . import answer_store, scoring

OUT_FILE = "sensitivity.json"
MEATCODE_PREFIX = "meatcode"
TRAP = "TRAP"                                                  # the question type of a trap in the weights table


class SensitivityError(ValueError):
    """The run cannot be read; the message says why."""


def without(table: scoring.WeightTable, pid: str) -> scoring.WeightTable:
    """The same table with the weight of one parameter set to 0 for every question type."""
    spec = table.params[pid]
    return dataclasses.replace(table, params={**table.params, pid: dataclasses.replace(spec, weights={t: 0.0 for t in spec.weights})})


def shares(rows: Sequence[Mapping[str, Any]], table: scoring.WeightTable, types: Mapping[str, Sequence[Optional[str]]], rules: Any, references: Any) -> dict[str, float]:
    """The share of the Test 2 index each parameter really carries: per answer its weight over the weights of the parameters that have a score, averaged like the index
    (repetitions, then questions, then cells)."""
    per: dict[str, dict[str, list[dict[str, float]]]] = {}
    for r in rows:
        qid = str(r["question_id"])
        primary, secondary = (tuple(types[qid]) + (None,))[:2]
        w = scoring.question_weights(table, primary, secondary, rules=rules, references=references, test=2)
        used = {p: w[p] for p, v in (r.get("scores") or {}).items() if v is not None and w.get(p, 0.0) > 0}
        total = sum(used.values())
        if total > 0:
            per.setdefault(str(r["cell"]), {}).setdefault(qid, []).append({p: x / total for p, x in used.items()})
    out: dict[str, float] = {}
    for by_q in per.values():
        for reps in by_q.values():
            for one in reps:
                for p, x in one.items():
                    out[p] = out.get(p, 0.0) + x / len(reps) / len(by_q) / len(per)
    return out


def leave_one_out(rows: Sequence[Mapping[str, Any]], table: scoring.WeightTable, types: Mapping[str, Sequence[Optional[str]]], *, rules: Any = None, references: Any = None,
                  calibration: Sequence[str] = ()) -> dict[str, Any]:
    def run(t: scoring.WeightTable) -> tuple[dict[str, Optional[float]], dict[str, int]]:
        s = scoring.summarise(rows, t, types, rules=rules, references=references, bootstrap=0, calibration=calibration)
        return {c: v["test2"]["index"] for c, v in s["cells"].items() if c in s["ranks"]["test2"]}, s["ranks"]["test2"]

    index, rank = run(table)
    if len(rank) < 2:
        raise SensitivityError("fewer than two ranked cells have an index: there is no order to test")
    first = min(rank, key=lambda c: rank[c])
    own = [c for c in rank if c.split(":", 1)[0] == MEATCODE_PREFIX]
    share = shares([r for r in rows if str(r["cell"]) in rank], table, types, rules, references)
    out = []
    for pid in sorted(share, key=lambda p: (-share[p], p)):
        i2, r2 = run(without(table, pid))
        moved = {c: [rank[c], r2[c]] for c in rank if c in r2 and r2[c] != rank[c]}
        change = {c: i2[c] - index[c] for c in rank if i2.get(c) is not None and index[c] is not None}
        big = max(change, key=lambda c: abs(change[c])) if change else None
        out.append({"parameter": pid, "share": round(share[pid], 4), "first": min(r2, key=lambda c: r2[c]) if r2 else None, "cells_moved": moved,
                    "largest_move": max((abs(a - b) for a, b in moved.values()), default=0), "largest_index_change": {"cell": big, "points": round(change[big], 2)} if big else None,
                    "best_meatcode_rank": min((r2[c] for c in own if c in r2), default=None), "index": {c: round(v, 3) for c, v in i2.items() if v is not None}})
    return {"name": "ranking without each parameter (Test 2 weights, D112)", "first": first, "best_meatcode_rank": min((rank[c] for c in own), default=None), "rank": rank,
            "index": {c: round(v, 3) for c, v in index.items() if v is not None}, "first_changes_without": [r["parameter"] for r in out if r["first"] != first], "parameters": out}


def by_question(rows: Sequence[Mapping[str, Any]], table: scoring.WeightTable, types: Mapping[str, Sequence[Optional[str]]], *, rules: Any = None, references: Any = None,
                calibration: Sequence[str] = ()) -> dict[str, Any]:
    """The order of the cells in Test 2 on part of the questions: without each one, on the answerable ones alone, on the traps alone. Empty with fewer than two questions."""
    ids = sorted({str(r["question_id"]) for r in rows})
    traps = [q for q in ids if tuple(types[q])[0] == TRAP]
    views = [("without %s" % q, "question", [x for x in ids if x != q]) for q in ids]
    if traps and len(traps) < len(ids):
        views += [("answerable questions only", "group", [q for q in ids if q not in traps]), ("trap questions only", "group", traps)]
    if len(ids) < 2:
        return {"views": [], "first_changes": []}
    full = scoring.summarise(rows, table, types, rules=rules, references=references, bootstrap=0, calibration=calibration)["ranks"]["test2"]
    first, out = min(full, key=lambda c: full[c]), []
    for label, kind, keep in views:
        s = scoring.summarise([r for r in rows if str(r["question_id"]) in keep], table, types, rules=rules, references=references, bootstrap=0, calibration=calibration)
        rank = s["ranks"]["test2"]
        if len(rank) < 2:
            continue
        order = sorted(rank, key=lambda c: rank[c])
        index = {c: round(s["cells"][c]["test2"]["index"], 3) for c in order}
        out.append({"view": label, "kind": kind, "questions": keep, "order": order, "index": index, "rank_of_first": rank.get(first), "gap": round(index[order[0]] - index[order[1]], 3),
                    "best_meatcode_rank": min((rank[c] for c in order if c.split(":", 1)[0] == MEATCODE_PREFIX), default=None)})
    return {"views": out, "first_changes": [v["view"] for v in out if v["order"][0] != first]}


def compute(run_dir: str | Path, *, weights_path: str | Path, questions_path: str | Path, types_file: Optional[str | Path] = None) -> dict[str, Any]:
    from . import score_run                                    # imported here, as test3 does
    run_dir = Path(run_dir)
    src = run_dir / "scoring"
    try:
        results = json.loads((src / "results.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise SensitivityError("no readable scoring/results.json in the run folder: run the score stage first") from None
    summary = results.get("summary") or {}
    if not summary.get("cells"):
        raise SensitivityError("results.json has no cell index: run the score stage with --weights")
    table = scoring.load_weights(weights_path)
    if summary.get("weights_sha256") and summary["weights_sha256"] != table.sha256:
        raise SensitivityError("the weights file is not the one this run was scored with (its sha256 differs)")
    questions = {str(r["id"]): r for r in answer_store.read_jsonl(questions_path) if r.get("id")}
    types = score_run.load_types(questions, Path(types_file) if types_file else None)
    rows = score_run.build_rows(answer_store.read_jsonl(src / "scores.jsonl"), answer_store.read_jsonl(src / "consistency.jsonl"),
                                [p for p in score_run.value_index.PARAMS if p in table.params])
    out = leave_one_out(rows, table, types, rules=summary.get("rules_in_prompt"), references=summary.get("references_available"), calibration=summary.get("calibration_cells") or [])
    official = {c: ((summary["cells"].get(c) or {}).get("test2") or {}).get("index") for c in out["index"]}
    if any(v is None or abs(v - out["index"][c]) > 0.002 for c, v in official.items()):
        raise SensitivityError("the index recomputed from the saved verdicts is not the one in results.json: the table would not belong to this ranking")
    out["by_question"] = by_question(rows, table, types, rules=summary.get("rules_in_prompt"), references=summary.get("references_available"), calibration=summary.get("calibration_cells") or [])
    out.update(run_id=summary.get("run_id") or results.get("run_id"), weights_version=table.version, weights_sha256=table.sha256)
    (run_dir / OUT_FILE).write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--weights", required=True)
    ap.add_argument("--questions", required=True)
    ap.add_argument("--types-file")
    a = ap.parse_args(argv)
    try:
        out = compute(a.run_dir, weights_path=a.weights, questions_path=a.questions, types_file=a.types_file)
    except (SensitivityError, scoring.ScoringError, ValueError, OSError) as exc:
        sys.stderr.write("SENSITIVITY: not written: %s\n" % exc)
        return 2
    print("sensitivity written: %s (%d parameters; first place changes without %s · questions: it changes in %s)" % (
        Path(a.run_dir) / OUT_FILE, len(out["parameters"]), ", ".join(out["first_changes_without"]) or "none of them", ", ".join(out["by_question"]["first_changes"]) or "no view"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
