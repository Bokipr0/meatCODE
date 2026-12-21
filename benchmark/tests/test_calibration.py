# Last updated: 2026-12-21 22:45 UTC · Claude (Sonnet 5.5, advisory 2) · RUN_NOTE has no count · earlier 2026-12-21 21:17 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D82): tests of benchmark/calibration.py and of scoring.summarise(calibration=...)
"""Run:  /usr/local/bin/python3 benchmark/tests/test_calibration.py   (from anywhere)

D82: a calibration cell is scored like any other cell but never ranked, and the gap table says how it differs, per parameter, from the ranked cells."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import answer_record, calibration
from benchmark.scoring import summarise, table_from_dict

DATA = {"version": "test-1", "types": ["AA"], "params": [
    {"id": "P1", "tab": "Quant", "weights": {"AA": 1}},
    {"id": "P2", "tab": "Quant", "weights": {"AA": 1}},
]}
TABLE = table_from_dict(DATA)
QTYPES = {"q1": ("AA", None), "q2": ("AA", None)}
CAL = "calibration:deepinfra:synthetic-judge-model:high"


def row(cell, q, rep, **scores):
    return {"cell": cell, "question_id": q, "repetition": rep, "scores": scores}


def rows():
    out = []
    for cell, (a, b) in {"models:a:x:low": (80, 60), "models:b:y:low": (60, 40), CAL: (95, 90)}.items():
        for q in QTYPES:
            for rep in (1, 2):
                out.append(row(cell, q, rep, P1=a, P2=b))
    return out


class SetTests(unittest.TestCase):
    def test_the_arm_marks_a_calibration_cell_and_the_set_in_answer_record_can_add_others(self):
        self.assertTrue(calibration.is_calibration(CAL))                                                            # the arm alone says it
        self.assertFalse(calibration.is_calibration("models:a:x:low"))
        self.assertFalse(calibration.is_calibration("meatcode:x:graph"))
        self.assertEqual(calibration.split_cells(["models:a:x:low", CAL, "models:b:y:low"]), (["models:a:x:low", "models:b:y:low"], [CAL]))
        with mock.patch.object(answer_record, "CALIBRATION_CELLS", ("models:listed:elsewhere:high",)):     # a cell listed in the one place counts too
            self.assertTrue(calibration.is_calibration("models:listed:elsewhere:high"))
            self.assertEqual(calibration.calibration_set(["models:a:x:low", "models:listed:elsewhere:high", CAL]), frozenset({"models:listed:elsewhere:high", CAL}))
        with mock.patch.object(answer_record, "CALIBRATION_ARM", "other-arm"):
            self.assertFalse(calibration.is_calibration(CAL))                                                      # the arm is read from answer_record, not copied here

    def test_a_record_flag_adds_a_cell_and_a_stored_run_describes_itself(self):
        recs = [{"cell_id": "models:z:flagged:high", "settings": {"calibration": True}}, {"cell_id": "models:a:x:low", "settings": {"calibration": False}},
                {"cell_id": "models:other:not-in-this-run:high", "settings": {"calibration": True}}]
        self.assertEqual(calibration.calibration_set(["models:z:flagged:high", "models:a:x:low"], recs), frozenset({"models:z:flagged:high"}))
        self.assertEqual(calibration.calibration_set(["models:a:x:low"]), frozenset())

    def test_the_notes_say_what_the_decision_says_and_the_label_marks_the_cell(self):
        self.assertIn("self-judging", calibration.CALIBRATION_NOTE)
        self.assertIn("run 1 keeps its own cells, questions and answer count", calibration.RUN_NOTE)
        self.assertNotRegex(calibration.RUN_NOTE.replace("run 1", "run"), r"\d")              # no count in it: the question count changed from 5 to 7 on 21 Dec and the note must not go stale again
        self.assertIn("never ranked", calibration.RUN_NOTE)
        self.assertEqual(calibration.label("x (high)"), "x (high) [calibration]")


class SummariseTests(unittest.TestCase):
    def test_a_calibration_cell_is_scored_but_gets_no_rank_and_is_listed(self):
        s = summarise(rows(), TABLE, QTYPES, bootstrap=0, calibration=[CAL])
        self.assertTrue(s["cells"][CAL]["calibration"])
        self.assertNotIn("calibration", s["cells"]["models:a:x:low"])
        self.assertEqual(s["calibration_cells"], [CAL])
        self.assertAlmostEqual(s["cells"][CAL]["test1"]["index"], 92.5)                                              # scored like any cell
        for k in ("test1", "test2"):
            self.assertEqual(s["ranks"][k], {"models:a:x:low": 1, "models:b:y:low": 2})                              # the best index of the run is NOT rank 1
        self.assertEqual(s["rank_changes_test1_to_test2"], {})

    def test_without_the_flag_the_same_cell_is_ranked_first_as_before(self):
        s = summarise(rows(), TABLE, QTYPES, bootstrap=0)
        self.assertEqual(s["ranks"]["test1"][CAL], 1)
        self.assertEqual(s["calibration_cells"], [])
        self.assertNotIn("calibration", s["cells"][CAL])

    def test_a_calibration_cell_is_out_of_the_four_views_order_too(self):
        s = summarise(rows(), TABLE, QTYPES, bootstrap=0, calibration=[CAL], passfail_params=["P2"])
        self.assertEqual(s["view_order"]["cells_compared"], 2)
        for k in ("test1", "test2", "graded", "without_pass_fail"):
            self.assertNotIn(CAL, s["ranks"][k])
        self.assertNotIn(CAL, s["view_order"]["cells_whose_rank_differs"])

    def test_a_calibration_name_that_is_not_a_cell_of_the_run_is_ignored(self):
        s = summarise(rows(), TABLE, QTYPES, bootstrap=0, calibration=["models:nobody:here:high"])
        self.assertEqual(s["calibration_cells"], [])
        self.assertEqual(len(s["ranks"]["test1"]), 3)


class GapTests(unittest.TestCase):
    def setUp(self):
        self.s = summarise(rows(), TABLE, QTYPES, bootstrap=0, calibration=[CAL])

    def test_the_gap_is_the_cell_minus_the_mean_of_the_ranked_cells_per_parameter_and_for_the_index(self):
        g = calibration.gaps_in_run(self.s)
        self.assertEqual(list(g), [CAL])
        t = g[CAL]
        self.assertEqual(t["others_n"], 2)
        self.assertEqual(t["parameters"]["P1"], {"cell": 95.0, "others_mean": 70.0, "gap": 25.0, "others_n": 2})
        self.assertEqual(t["parameters"]["P2"], {"cell": 90.0, "others_mean": 50.0, "gap": 40.0, "others_n": 2})
        self.assertEqual(t["index"]["test1"], {"cell": 92.5, "others_mean": 60.0, "gap": 32.5, "others_n": 2})

    def test_a_run_without_a_calibration_cell_has_no_gap_table(self):
        self.assertEqual(calibration.gaps_in_run(summarise(rows(), TABLE, QTYPES, bootstrap=0)), {})

    def test_a_missing_mean_is_left_out_of_the_average_and_says_how_many_were_averaged(self):
        other = {"cells": {"models:a:x:low": {"test1": {"index": 50.0}, "test2": {"index": 50.0}, "parameters": {"P1": {"mean": 50.0}}},
                           "models:b:y:low": {"test1": {"index": None}, "test2": {"index": None}, "parameters": {"P1": {"mean": None}, "P2": {"mean": 30.0}}}},
                 "calibration_cells": []}
        t = calibration.gaps_against(self.s, other)[CAL]
        self.assertEqual(t["parameters"]["P1"], {"cell": 95.0, "others_mean": 50.0, "gap": 45.0, "others_n": 1})
        self.assertEqual(t["parameters"]["P2"], {"cell": 90.0, "others_mean": 30.0, "gap": 60.0, "others_n": 1})
        self.assertEqual(t["index"]["test1"]["others_n"], 1)

    def test_against_another_run_its_own_calibration_cells_are_not_among_the_others(self):
        other = {"cells": {"models:a:x:low": {"test1": {"index": 50.0}, "parameters": {}}, "models:judge:z:high": {"test1": {"index": 99.0}, "parameters": {}}},
                 "calibration_cells": ["models:judge:z:high"]}
        self.assertEqual(calibration.gaps_against(self.s, other)[CAL]["others_n"], 1)

    def test_a_cell_with_no_index_has_no_gap_and_no_crash(self):
        empty = {"cells": {"c": {"test1": {"index": None}, "test2": {"index": None}, "parameters": {}}}, "calibration_cells": ["c"]}
        t = calibration.gaps_in_run(empty)["c"]
        self.assertEqual(t["others_n"], 0)
        self.assertIsNone(t["index"]["test1"]["gap"])


if __name__ == "__main__":
    unittest.main()
