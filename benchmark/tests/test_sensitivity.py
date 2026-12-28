# Last updated: 2026-12-28 13:54 UTC · Claude (Opus 5.6) for Lior · NEW (D112): tests of the ranking without each parameter and of the report's section and quote note
"""Run:  /usr/local/bin/python3 benchmark/tests/test_sensitivity.py   (from anywhere). Synthetic ids, weights and scores only; no network."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import report, score_run, scoring, sensitivity

WEIGHTS = {"version": "s-1", "types": ["AP", "TRAP"], "params": [
    {"id": "QN-S3", "tab": "Quant", "weights": {"AP": 2, "TRAP": 1}},
    {"id": "QL-B2", "tab": "Quali", "weights": {"AP": 3, "TRAP": 0}},
    {"id": "ST-S1", "tab": "Style", "weights": {"AP": 1, "TRAP": 1}},
    {"id": "ST-B1", "tab": "Style", "weights": {"AP": 1, "TRAP": 1}, "requires": ["reading_line"]},
]}
OURS, OTHER = "meatcode:meatcode:graph:high", "models:v:m:high"
TYPES = {"q1": ("AP", None), "q2": ("TRAP", None)}


def rows(ours=(60, 100, 50), other=(80, 0, 90)):
    out = []
    for cell, (a, b, c) in ((OURS, ours), (OTHER, other)):
        for q in TYPES:
            for rep in (1, 2):
                out.append({"cell": cell, "question_id": q, "repetition": rep, "scores": {"QN-S3": a, "QL-B2": b if q == "q1" else None, "ST-S1": c, "ST-B1": 0}})
    return out


class LeaveOneOutTests(unittest.TestCase):
    def setUp(self):
        self.t = scoring.table_from_dict(WEIGHTS)

    def run_it(self, r=None, **kw):
        return sensitivity.leave_one_out(r or rows(), self.t, TYPES, rules=[], references=[], **kw)

    def test_the_parameter_that_carries_the_first_place_is_named(self):
        d = self.run_it(rows(ours=(60, 100, 60), other=(70, 0, 70)))
        self.assertEqual((d["first"], d["best_meatcode_rank"]), (OURS, 1))
        self.assertEqual(d["first_changes_without"], ["QL-B2"])
        r = next(x for x in d["parameters"] if x["parameter"] == "QL-B2")
        self.assertEqual((r["first"], r["best_meatcode_rank"], r["largest_move"]), (OTHER, 2, 1))
        self.assertEqual(r["cells_moved"], {OURS: [1, 2], OTHER: [2, 1]})

    def test_the_index_without_a_parameter_is_the_renormalised_mean_worked_by_hand(self):
        d = self.run_it()
        r = next(x for x in d["parameters"] if x["parameter"] == "QL-B2")
        self.assertAlmostEqual(r["index"][OURS], round(((2 * 60 + 50) / 3 + (60 + 50) / 2) / 2, 3), places=3)
        self.assertAlmostEqual(d["index"][OURS], round(((2 * 60 + 3 * 100 + 50) / 6 + (60 + 50) / 2) / 2, 3), places=3)

    def test_shares_add_up_to_one_and_leave_out_what_does_not_count(self):
        d = self.run_it()
        got = {x["parameter"]: x["share"] for x in d["parameters"]}
        self.assertNotIn("ST-B1", got)                                              # its rule is not in the prompt
        self.assertAlmostEqual(sum(got.values()), 1.0, places=3)
        self.assertAlmostEqual(got["QL-B2"], 0.25, places=4)                         # 3 of 6 on q1, not applicable on q2
        self.assertEqual([x["parameter"] for x in d["parameters"]], ["QN-S3", "ST-S1", "QL-B2"])

    def test_the_table_given_is_not_changed_and_a_calibration_cell_is_not_ranked(self):
        before = self.t.params["QL-B2"].weights["AP"]
        d = self.run_it(rows() + [{**r, "cell": "models:j:cal:high"} for r in rows() if r["cell"] == OTHER], calibration=["models:j:cal:high"])
        self.assertEqual(self.t.params["QL-B2"].weights["AP"], before)
        self.assertEqual(set(d["rank"]), {OURS, OTHER})

    def test_one_cell_has_no_order(self):
        with self.assertRaises(sensitivity.SensitivityError):
            self.run_it([r for r in rows() if r["cell"] == OURS])


class RunFolderTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.w, self.q, self.run_dir = self.d / "w.json", self.d / "q.jsonl", self.d / "run"
        (self.run_dir / "scoring").mkdir(parents=True)
        self.w.write_text(json.dumps(WEIGHTS), encoding="utf-8")
        self.q.write_text("".join(json.dumps({"id": q, "text": "SECRET", "types": [t[0]]}) + "\n" for q, t in TYPES.items()), encoding="utf-8")
        lines = [{**r, "trace_id": "%s|%s|%s" % (r["cell"], r["question_id"], r["repetition"]), "flags": {"QN-S3": {"quote_not_found": 0.5}}} for r in rows()]
        (self.run_dir / "scoring" / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in lines), encoding="utf-8")
        (self.run_dir / "scoring" / "consistency.jsonl").write_text("", encoding="utf-8")
        self.table = scoring.load_weights(self.w)
        self.summary = scoring.summarise(score_run.build_rows(lines, [], []), self.table, TYPES, rules=[], references=[], run_id="r", bootstrap=0)
        self.save()

    def save(self):
        (self.run_dir / "scoring" / "results.json").write_text(json.dumps({"run_id": "r", "mode": "dry", "summary": self.summary}), encoding="utf-8")

    def go(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = sensitivity.main(["--run-dir", str(self.run_dir), "--weights", str(self.w), "--questions", str(self.q)])
        return rc, out.getvalue(), err.getvalue()

    def test_a_scored_run_gets_its_file_and_the_report_prints_the_table(self):
        rc, out, err = self.go()
        self.assertEqual(rc, 0, err)
        text = (self.run_dir / "sensitivity.json").read_text(encoding="utf-8")
        self.assertNotIn("SECRET", text)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(report.main(["--run", str(self.run_dir)]), 0)
        rep = (self.run_dir / "report.md").read_text(encoding="utf-8")
        self.assertIn("### The ranking without each parameter (Test 2)", rep)
        self.assertLess(rep.index("### Rank changes between the two tests"), rep.index("### The ranking without each parameter"))
        self.assertIn("QL-B2", rep)

    def test_other_weights_or_another_index_or_no_scores_write_nothing(self):
        self.w.write_text(json.dumps({**WEIGHTS, "version": "s-2"}), encoding="utf-8")
        self.assertEqual(self.go()[0], 2)
        self.w.write_text(json.dumps(WEIGHTS), encoding="utf-8")
        self.summary["cells"][OURS]["test2"]["index"] += 1.0
        self.save()
        rc, _, err = self.go()
        self.assertEqual(rc, 2)
        self.assertIn("not the one in results.json", err)
        (self.run_dir / "scoring" / "results.json").unlink()
        self.assertEqual(self.go()[0], 2)
        self.assertFalse((self.run_dir / "sensitivity.json").exists())


class ReportTextTests(unittest.TestCase):
    RES = {"summary": {"weights_sha256": "x", "cells": {}}}

    def sens(self, **kw):
        return {"first": OURS, "weights_sha256": "x", "first_changes_without": [], "parameters": [{"parameter": "QL-B2", "share": 0.25, "first": OURS, "cells_moved": {}, "largest_move": 0,
                "largest_index_change": {"cell": OTHER, "points": -1.5}, "best_meatcode_rank": 1}], **kw}

    def test_the_section_says_whether_the_first_place_holds(self):
        self.assertIn("whichever single parameter is left out", report.sensitivity_section(self.sens(), self.RES))
        self.assertIn("First place changes hands when one of these is left out: QL-B2", report.sensitivity_section(self.sens(first_changes_without=["QL-B2"]), self.RES))

    def test_no_file_or_a_file_of_other_weights_prints_nothing(self):
        self.assertEqual(report.sensitivity_section(None, self.RES), "")
        self.assertEqual(report.sensitivity_section(self.sens(weights_sha256="y"), self.RES), "")

    def test_the_quote_note_says_which_misses_are_source_titles(self):
        res = {"summary": {"cells": {}}, "stats": {"flags_by_cell": {OTHER: {"quote_not_found": 4, "quote_not_found_mean_share": 0.6}}}}
        score_rows = [{"trace_id": str(i), "cell": OTHER, "flags": {"QN-S3" if i < 3 else "QL-S1": {"quote_not_found": 0.6}}} for i in range(4)]
        misses = report.quote_misses_by_parameter(score_rows)
        self.assertEqual(misses, {OTHER: {"QN-S3": 3, "QL-S1": 1}})
        with_counts = "\n".join(report.caveats(res, None, None, None, misses))
        self.assertIn("3 of these 4 marked scores are source relevance (QN-S3)", with_counts)
        self.assertNotIn("the answer does not contain", with_counts)
        self.assertIn("a miss there is expected", "\n".join(report.caveats(res, None, None)))


if __name__ == "__main__":
    unittest.main()
