# Last updated: 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: ComparisonViewTests (9 tests, incl. each view's rank from its own Test 2 block) · earlier 2026-12-20 10:46 UTC · Claude (Sonnet 5.5, advisory) · a per-question parameter (ST-S6) is counted once per (question, cell) · earlier 2026-12-19 23:54 UTC · Claude (Sonnet 5.5, advisory) · reference tests · earlier 2026-12-19 23:45 UTC: NEW: tests for benchmark/scoring.py (weights table, per-answer index, Test 1 and Test 2, summaries, bootstrap, no gate, check command); synthetic weights only
"""Run:  /usr/local/bin/python3 benchmark/tests/test_scoring.py   (from anywhere)"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark.scoring import (ScoringError, answer_index, average_passes, check_table, load_weights, main as scoring_main,
                               question_weights, summarise, table_from_dict)

# Synthetic: three parameters per tab, three types, nothing taken from the real workbook.
DATA = {"version": "test-1", "types": ["AA", "BB", "EE"], "params": [
    {"id": "P1", "tab": "Quant", "weights": {"AA": 3, "BB": 1, "EE": 0}},
    {"id": "P2", "tab": "Quant", "weights": {"AA": 2, "BB": 2, "EE": 0}, "reference": "pooled_points"},
    {"id": "P3", "tab": "Qual", "weights": {"AA": 1, "BB": 3, "EE": 0}, "reference": "type_tag"},
    {"id": "P4", "tab": "Style", "weights": {"AA": 1, "BB": 1, "EE": 0}, "requires": ["rule_x"]},
    {"id": "P5", "tab": "Style", "weights": {"AA": 0, "BB": 0, "EE": 0}},          # reported, never in the index
]}
TABLE = table_from_dict(DATA)
QTYPES = {"q1": ("AA", None), "q2": ("BB", "AA"), "q3": ("EE", None)}


def row(cell, q, rep, **scores):
    return {"cell": cell, "question_id": q, "repetition": rep, "scores": scores}


class TableTests(unittest.TestCase):
    def bad(self, mutate, needle):
        data = json.loads(json.dumps(DATA))
        mutate(data)
        with self.assertRaises(ScoringError) as cm:
            table_from_dict(data)
        self.assertIn(needle, str(cm.exception))

    def test_a_bad_table_is_refused_with_a_reason(self):
        self.bad(lambda d: d.update(params=[]), "at least one parameter")
        self.bad(lambda d: d["params"].append(dict(d["params"][0])), "appears twice")
        self.bad(lambda d: d["params"][0]["weights"].update(ZZ=1), "unknown type")
        self.bad(lambda d: d["params"][0]["weights"].update(AA=-1), "at least 0")
        self.bad(lambda d: d["params"][0]["weights"].update(AA=True), "at least 0")
        self.bad(lambda d: d["params"][0]["weights"].update(AA=float("nan")), "at least 0")
        self.bad(lambda d: d.update(types=["AA", "AA"]), "without repeats")
        self.bad(lambda d: d["params"].append({"tab": "x", "weights": {}}), "needs an id")
        self.bad(lambda d: d["params"][0].pop("weights"), "no weights")

    def test_the_hash_is_the_files_bytes_and_a_change_shows(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        (d / "w.json").write_text(json.dumps(DATA), encoding="utf-8")
        a = load_weights(d / "w.json")
        (d / "w.json").write_text(json.dumps(DATA) + "\n", encoding="utf-8")
        self.assertNotEqual(a.sha256, load_weights(d / "w.json").sha256)
        (d / "bad.json").write_text("{not json", encoding="utf-8")
        with self.assertRaises(ScoringError):
            load_weights(d / "bad.json")


class WeightTests(unittest.TestCase):
    def test_primary_only_and_the_two_to_one_mix(self):
        self.assertEqual(question_weights(TABLE, "AA")["P1"], 3.0)
        mixed = question_weights(TABLE, "BB", "AA")                         # (2 x BB + AA) / 3
        self.assertAlmostEqual(mixed["P1"], (2 * 1 + 3) / 3)
        self.assertAlmostEqual(mixed["P3"], (2 * 3 + 1) / 3)

    def test_test_one_is_equal_weights_on_what_is_in_the_index(self):
        w1 = question_weights(TABLE, "AA", rules=["rule_x"], test=1)
        self.assertEqual(w1, {"P1": 1.0, "P2": 1.0, "P3": 1.0, "P4": 1.0, "P5": 0.0})
        self.assertEqual(question_weights(TABLE, "EE", test=1), {p: 0.0 for p in TABLE.params})   # a type with all zeros is out of the index

    def test_a_rule_that_was_not_in_the_prompt_takes_its_parameter_out_of_both_tests(self):
        for test in (1, 2):
            self.assertEqual(question_weights(TABLE, "AA", rules=[], test=test)["P4"], 0.0)
            self.assertGreater(question_weights(TABLE, "AA", rules=["rule_x"], test=test)["P4"], 0)
            self.assertGreater(question_weights(TABLE, "AA", rules=None, test=test)["P4"], 0)       # None: every rule counts

    def test_unknown_types_and_tests_are_refused(self):
        for args, kw in ((("ZZ",), {}), (("AA", "ZZ"), {}), (("AA",), {"test": 3})):
            with self.assertRaises(ScoringError):
                question_weights(TABLE, *args, **kw)


class ReferenceTests(unittest.TestCase):
    def test_a_parameter_whose_reference_does_not_exist_is_left_out_of_both_tests(self):
        for test in (1, 2):
            none = question_weights(TABLE, "AA", rules=["rule_x"], references=[], test=test)
            self.assertEqual((none["P2"], none["P3"]), (0.0, 0.0))
            self.assertGreater(none["P1"], 0)                                               # a parameter that needs no reference stays
            tag = question_weights(TABLE, "AA", rules=["rule_x"], references=["type_tag"], test=test)
            self.assertEqual((tag["P2"], tag["P3"] > 0), (0.0, True))
            every = question_weights(TABLE, "AA", rules=["rule_x"], references=None, test=test)
            self.assertTrue(every["P2"] > 0 and every["P3"] > 0)

    def test_the_reference_free_index_is_a_different_number_and_the_scores_are_still_reported(self):
        rows = [row("c", "q1", 1, P1=100, P2=0, P3=0, P4=100)]
        with_refs = summarise(rows, TABLE, QTYPES, rules=["rule_x"], bootstrap=0)
        core = summarise(rows, TABLE, QTYPES, rules=["rule_x"], references=[], bootstrap=0)
        self.assertAlmostEqual(with_refs["cells"]["c"]["test2"]["index"], (300 + 0 + 0 + 100) / 7)
        self.assertAlmostEqual(core["cells"]["c"]["test2"]["index"], 100.0)               # P1 and P4 only
        self.assertEqual(core["references_available"], [])
        self.assertIsNone(with_refs["references_available"])
        self.assertEqual(core["cells"]["c"]["parameters"]["P2"]["scored"], 1)             # left out of the index, still in the table

    def test_the_table_records_the_kind_of_reference_and_check_lists_what_is_needed(self):
        self.assertEqual((TABLE.params["P2"].reference, TABLE.params["P1"].reference), ("pooled_points", None))
        rep = check_table(TABLE, ["AA"], rules=["rule_x"])["types"]["AA"]
        self.assertEqual(rep["references_needed"], ["pooled_points", "type_tag"])
        none = check_table(TABLE, ["AA"], rules=["rule_x"], references=[])["types"]["AA"]
        self.assertEqual((none["in_index"], none["out_by_rule_or_reference"], none["references_needed"]), (2, ["P2", "P3"], []))


class IndexTests(unittest.TestCase):
    def test_the_weighted_mean(self):
        w = question_weights(TABLE, "AA", rules=["rule_x"])
        r = answer_index({"P1": 100, "P2": 50, "P3": 0, "P4": 100}, w)
        self.assertAlmostEqual(r.index, (3 * 100 + 2 * 50 + 1 * 0 + 1 * 100) / 7)
        self.assertEqual((r.used, r.na, r.missing, r.weight_used), (4, 0, (), 7.0))

    def test_na_is_left_out_missing_is_left_out_and_counted(self):
        w = question_weights(TABLE, "AA", rules=["rule_x"])
        r = answer_index({"P1": 80, "P2": None, "P3": 40}, w)               # P2 is N/A, P4 is missing
        self.assertAlmostEqual(r.index, (3 * 80 + 1 * 40) / 4)
        self.assertEqual((r.used, r.na, r.missing), (2, 1, ("P4",)))

    def test_a_zero_weight_parameter_is_reported_but_never_counted(self):
        w = question_weights(TABLE, "AA", rules=["rule_x"])
        a = answer_index({"P1": 80, "P2": 80, "P3": 80, "P4": 80, "P5": 0}, w)
        b = answer_index({"P1": 80, "P2": 80, "P3": 80, "P4": 80, "P5": 100}, w)
        self.assertEqual((a.index, a.missing), (b.index, ()))

    def test_nothing_to_average_is_none_not_zero(self):
        self.assertIsNone(answer_index({"P1": 50}, question_weights(TABLE, "EE")).index)
        self.assertIsNone(answer_index({}, question_weights(TABLE, "AA")).index)

    def test_bad_scores_are_refused(self):
        w = question_weights(TABLE, "AA")
        for bad in ({"P9": 50}, {"P1": 101}, {"P1": -1}, {"P1": True}, {"P1": "80"}):
            with self.assertRaises(ScoringError, msg=str(bad)):
                answer_index(bad, w)

    def test_the_two_judge_passes_are_averaged(self):
        self.assertEqual(average_passes([{"P1": 100, "P2": None, "P3": 20}, {"P1": 50, "P2": None}]), {"P1": 75.0, "P2": None, "P3": 20.0})
        self.assertEqual(average_passes([]), {})


class SummaryTests(unittest.TestCase):
    def answers(self):
        out = []
        for cell, shift in (("cellA", 0), ("cellB", 10)):
            for q, base in (("q1", 80), ("q2", 40)):
                for rep, delta in ((1, -5), (2, 0), (3, 5)):
                    s = base + shift + delta
                    out.append(row(cell, q, rep, P1=s, P2=s, P3=s, P4=s))
        return out

    def test_means_over_repetitions_then_over_questions(self):
        s = summarise(self.answers(), TABLE, QTYPES, rules=["rule_x"], run_id="r", bootstrap=0)
        a2, b2 = s["cells"]["cellA"]["test2"], s["cells"]["cellB"]["test2"]
        self.assertAlmostEqual(a2["questions"]["q1"], 80.0)
        self.assertAlmostEqual(a2["index"], 60.0)                              # (80 + 40) / 2, each question weighs the same
        self.assertAlmostEqual(b2["index"], 70.0)
        self.assertEqual((s["cells"]["cellA"]["answers"], s["weights_sha256"], s["weights_version"]), (6, TABLE.sha256, "test-1"))
        self.assertIsNone(a2["interval_95"])

    def test_each_question_weighs_the_same_even_with_unequal_repetitions(self):
        rows = [row("c", "q1", 1, P1=100, P2=100, P3=100, P4=100)] + [row("c", "q2", r, P1=0, P2=0, P3=0, P4=0) for r in (1, 2, 3, 4)]
        s = summarise(rows, TABLE, QTYPES, rules=["rule_x"], bootstrap=0)
        self.assertAlmostEqual(s["cells"]["c"]["test2"]["index"], 50.0)        # not 20.0: one question, one vote

    def test_test_one_and_test_two_read_the_same_scores_and_can_rank_differently(self):
        rows = [row("x", "q1", 1, P1=100, P2=0, P3=0, P4=0), row("y", "q1", 1, P1=0, P2=100, P3=100, P4=100)]
        s = summarise(rows, TABLE, QTYPES, rules=["rule_x"], bootstrap=0)
        self.assertAlmostEqual(s["cells"]["x"]["test2"]["index"], 3 / 7 * 100)         # P1 weighs 3 of 7
        self.assertAlmostEqual(s["cells"]["x"]["test1"]["index"], 25.0)                # equal weights: 1 of 4
        self.assertEqual(s["ranks"]["test1"], {"y": 1, "x": 2})
        self.assertEqual(s["ranks"]["test2"], {"y": 1, "x": 2})
        rows = [row("x", "q1", 1, P1=100, P2=30, P3=30, P4=30), row("y", "q1", 1, P1=20, P2=70, P3=70, P4=70)]       # x: strong on the heaviest parameter only
        s = summarise(rows, TABLE, QTYPES, rules=["rule_x"], bootstrap=0)
        self.assertEqual(s["ranks"]["test1"], {"y": 1, "x": 2})
        self.assertEqual(s["ranks"]["test2"], {"x": 1, "y": 2})
        self.assertEqual(s["rank_changes_test1_to_test2"], {"x": [2, 1], "y": [1, 2]})

    def test_there_is_no_gate_the_checks_never_change_a_score(self):
        plain = self.answers()
        checked = json.loads(json.dumps(plain))
        for r in checked:
            r["checks"] = {"two_pass_agreement": 0.0, "planted_errors_found": 0, "quote_check_failures": 9, "order_swap_flips": 5}
        a = summarise(plain, TABLE, QTYPES, rules=["rule_x"], bootstrap=0)
        b = summarise(checked, TABLE, QTYPES, rules=["rule_x"], bootstrap=0)
        for cell in a["cells"]:
            self.assertEqual(a["cells"][cell]["test1"], b["cells"][cell]["test1"])
            self.assertEqual(a["cells"][cell]["test2"], b["cells"][cell]["test2"])
            self.assertEqual(a["cells"][cell]["parameters"], b["cells"][cell]["parameters"])
        self.assertEqual(b["cells"]["cellA"]["answers_with_checks"], 6)
        self.assertEqual(a["cells"]["cellA"]["answers_with_checks"], 0)
        self.assertIn("none (D35)", a["gate"])

    def test_the_per_parameter_table_counts_na_and_spread(self):
        rows = [row("c", "q1", 1, P1=100, P2=None, P3=50, P4=0), row("c", "q1", 2, P1=50, P2=None, P3=50, P4=0)]
        p = summarise(rows, TABLE, QTYPES, rules=["rule_x"], bootstrap=0)["cells"]["c"]["parameters"]
        self.assertEqual((p["P1"]["scored"], p["P1"]["mean"], round(p["P1"]["sd"], 3)), (2, 75.0, 35.355))
        self.assertEqual((p["P2"]["scored"], p["P2"]["na"], p["P2"]["mean"], p["P2"]["sd"]), (0, 2, None, None))

    def test_a_question_with_no_index_and_an_incomplete_answer_are_shown(self):
        rows = [row("c", "q1", 1, P1=60, P2=60, P3=60), row("c", "q3", 1, P1=10)]      # q3 is type EE: out of the index; q1 lacks P4
        c = summarise(rows, TABLE, QTYPES, rules=["rule_x"], bootstrap=0)["cells"]["c"]
        self.assertEqual(c["test2"]["questions_without_index"], ["q3"])
        self.assertAlmostEqual(c["test2"]["index"], 60.0)
        self.assertEqual(c["answers_with_missing_scores"], 1)

    def test_an_unknown_question_is_refused(self):
        with self.assertRaises(ScoringError):
            summarise([row("c", "q9", 1, P1=1)], TABLE, QTYPES, bootstrap=0)

    def test_the_prompt_rules_change_the_index(self):
        rows = [row("c", "q1", 1, P1=100, P2=100, P3=100, P4=0)]
        with_rule = summarise(rows, TABLE, QTYPES, rules=["rule_x"], bootstrap=0)["cells"]["c"]["test2"]["index"]
        without = summarise(rows, TABLE, QTYPES, rules=[], bootstrap=0)["cells"]["c"]["test2"]["index"]
        self.assertAlmostEqual(with_rule, 600 / 7)
        self.assertAlmostEqual(without, 100.0)                                  # P4 was never asked for, so it cannot count against anyone

    def test_the_bootstrap_is_seeded_and_brackets_the_mean(self):
        rows = [row("c", q, r, P1=v, P2=v, P3=v, P4=v) for q, v0 in (("q1", 80), ("q2", 40)) for r, v in ((1, v0 - 5), (2, v0), (3, v0 + 5))]
        a = summarise(rows, TABLE, QTYPES, rules=["rule_x"], run_id="run-1", bootstrap=500)["cells"]["c"]["test2"]
        b = summarise(rows, TABLE, QTYPES, rules=["rule_x"], run_id="run-1", bootstrap=500)["cells"]["c"]["test2"]
        c = summarise(rows, TABLE, QTYPES, rules=["rule_x"], run_id="run-2", bootstrap=500)["cells"]["c"]["test2"]
        self.assertEqual(a["interval_95"], b["interval_95"])
        self.assertNotEqual(a["interval_95"], c["interval_95"])
        lo, hi = a["interval_95"]
        self.assertTrue(lo < a["index"] < hi, (lo, a["index"], hi))
        same = [row("k", "q1", r, P1=70, P2=70, P3=70, P4=70) for r in (1, 2, 3)]
        self.assertEqual(summarise(same, TABLE, QTYPES, rules=["rule_x"], bootstrap=200)["cells"]["k"]["test2"]["interval_95"], [70.0, 70.0])


class PerQuestionParameterTests(unittest.TestCase):
    def test_a_per_question_parameter_is_in_the_index_of_every_repetition_but_counted_once_in_the_table(self):
        data = {"version": "t", "types": ["AA"], "params": [{"id": "P1", "tab": "x", "weights": {"AA": 1}}, {"id": "ST-S6", "tab": "x", "weights": {"AA": 1}}]}
        rows = [row("c", "q1", r, P1=float(r * 10), **{"ST-S6": 90.0}) for r in (1, 2, 3)]
        res = summarise(rows, table_from_dict(data), {"q1": ("AA", None)}, bootstrap=10)
        params = res["cells"]["c"]["parameters"]
        self.assertEqual((params["P1"]["scored"], params["ST-S6"]["scored"]), (3, 1))
        self.assertEqual(params["ST-S6"]["mean"], 90.0)
        self.assertAlmostEqual(res["cells"]["c"]["test2"]["index"], (20.0 + 90.0) / 2)                     # every answer's index still has it

    def test_two_questions_count_twice(self):
        data = {"version": "t", "types": ["AA"], "params": [{"id": "ST-S6", "tab": "x", "weights": {"AA": 1}}]}
        rows = [row("c", q, r, **{"ST-S6": 50.0}) for q in ("q1", "q2") for r in (1, 2)]
        res = summarise(rows, table_from_dict(data), {"q1": ("AA", None), "q2": ("AA", None)}, bootstrap=10)
        self.assertEqual(res["cells"]["c"]["parameters"]["ST-S6"]["scored"], 2)


class CheckCommandTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))
        (self.d / "w.json").write_text(json.dumps(DATA), encoding="utf-8")

    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = scoring_main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_check_shows_shares_and_how_far_test_two_is_from_test_one(self):
        rep = check_table(TABLE, ["AA"], rules=["rule_x"])["types"]["AA"]
        self.assertEqual((rep["in_index"], rep["total_weight"]), (4, 7.0))
        self.assertAlmostEqual(rep["tabs"]["Quant"]["share_test2"], 5 / 7, places=3)
        self.assertAlmostEqual(rep["tabs"]["Quant"]["share_test1"], 0.5)
        self.assertEqual(rep["heaviest"][0], ("P1", 3.0))
        self.assertEqual(rep["zero_weight"], ["P5"])
        self.assertLess(rep["cosine_test1_test2"], 1.0)
        flat = check_table(table_from_dict({"version": "f", "types": ["AA"], "params": [{"id": "A", "weights": {"AA": 2}}, {"id": "B", "weights": {"AA": 2}}]}), ["AA"])
        self.assertAlmostEqual(flat["types"]["AA"]["cosine_test1_test2"], 1.0)
        out = check_table(TABLE, ["AA"], rules=[])["types"]["AA"]
        self.assertEqual(out["out_by_rule_or_reference"], ["P4"])

    def test_the_command_line(self):
        code, out, err = self.run_cli(["check", "--weights", str(self.d / "w.json"), "--types", "AA,BB", "--rules", "rule_x"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(sorted(json.loads(out)["types"]), ["AA", "BB"])
        code, out, _ = self.run_cli(["check", "--weights", str(self.d / "w.json"), "--types", "AA", "--rules", ""])
        self.assertEqual(json.loads(out)["types"]["AA"]["out_by_rule_or_reference"], ["P4"])             # empty list: no rule was in the prompt
        code, out, _ = self.run_cli(["check", "--weights", str(self.d / "w.json"), "--types", "AA", "--rules", "rule_x", "--references", ""])
        self.assertEqual(json.loads(out)["types"]["AA"]["in_index"], 2)                       # the reference-free core
        self.assertEqual(self.run_cli(["check", "--weights", str(self.d / "nope.json"), "--types", "AA"])[0], 2)
        self.assertEqual(self.run_cli(["check", "--weights", str(self.d / "w.json"), "--types", "ZZ"])[0], 2)


class ComparisonViewTests(unittest.TestCase):
    """D51 (Lior, 20 Dec): two comparison views beside the official Test 1 / Test 2, from the same verdicts. P1 stands in for a pass/fail parameter."""

    def two_cells(self, graded_a=100, graded_b=95):
        a, b = row("A", "q1", 1, P1=100, P2=60), row("B", "q1", 1, P1=0, P2=70)
        a["graded_scores"], b["graded_scores"] = {"P1": graded_a}, {"P1": graded_b}
        return [a, b]

    def run_it(self, rows, pf=("P1",)):
        return summarise(rows, TABLE, QTYPES, run_id="r", bootstrap=0, passfail_params=pf)

    def test_without_pass_fail_params_the_output_has_no_views_and_the_official_numbers_are_the_same(self):
        plain = summarise(self.two_cells(), TABLE, QTYPES, run_id="r", bootstrap=0)
        with_views = self.run_it(self.two_cells())
        self.assertNotIn("views", plain["cells"]["A"])
        self.assertNotIn("view_order", plain)
        self.assertEqual(sorted(plain["ranks"]), ["test1", "test2"])
        for cell in "AB":
            for k in ("test1", "test2"):
                self.assertEqual(plain["cells"][cell][k], with_views["cells"][cell][k])      # the official tests do not move
        self.assertEqual(plain["ranks"]["test2"], with_views["ranks"]["test2"])

    def test_graded_view_uses_the_graded_value_only_for_pass_fail_parameters_that_scored(self):
        s = self.run_it(self.two_cells())
        a, b = s["cells"]["A"]["views"]["graded"], s["cells"]["B"]["views"]["graded"]
        self.assertAlmostEqual(a["test2"]["index"], (3 * 100 + 2 * 60) / 5)
        self.assertAlmostEqual(b["test2"]["index"], (3 * 95 + 2 * 70) / 5)          # 95 instead of 0 for P1, P2 is not a pass/fail parameter
        self.assertAlmostEqual(s["cells"]["B"]["test2"]["index"], (3 * 0 + 2 * 70) / 5)
        rows = self.two_cells()
        rows[1]["graded_scores"] = {"P1": 95, "P2": 10}                              # P2 is not in passfail_params: its graded value is ignored
        self.assertAlmostEqual(self.run_it(rows)["cells"]["B"]["views"]["graded"]["test2"]["index"], (3 * 95 + 2 * 70) / 5)

    def test_a_pass_fail_parameter_that_did_not_score_is_not_given_a_graded_value(self):
        rows = self.two_cells()
        rows[1]["scores"]["P1"] = None                                                  # N/A on this answer
        s = self.run_it(rows)
        self.assertAlmostEqual(s["cells"]["B"]["views"]["graded"]["test2"]["index"], 70.0)

    def test_the_without_pass_fail_view_leaves_those_parameters_out_and_renormalises(self):
        s = self.run_it(self.two_cells())
        self.assertAlmostEqual(s["cells"]["A"]["views"]["without_pass_fail"]["test2"]["index"], 60.0)      # P2 alone
        self.assertAlmostEqual(s["cells"]["B"]["views"]["without_pass_fail"]["test2"]["index"], 70.0)
        rows = [row("A", "q1", 1, P1=100, P2=60, P3=20)]
        both = self.run_it(rows, pf=("P1", "P3"))["cells"]["A"]["views"]["without_pass_fail"]["test2"]["index"]
        self.assertAlmostEqual(both, 60.0)                                                  # P1 and P3 out
        self.assertAlmostEqual(self.run_it(rows, pf=("P1",))["cells"]["A"]["views"]["without_pass_fail"]["test2"]["index"], (2 * 60 + 1 * 20) / 3)

    def test_each_view_comes_with_test_one_weights_too_and_the_same_block_shape(self):
        s = self.run_it(self.two_cells())
        v = s["cells"]["A"]["views"]
        self.assertEqual(sorted(v), ["graded", "without_pass_fail"])
        self.assertEqual(sorted(v["graded"]), ["test1", "test2"])
        self.assertEqual(sorted(v["graded"]["test2"]), sorted(s["cells"]["A"]["test2"]))
        self.assertAlmostEqual(v["graded"]["test1"]["index"], (100 + 60) / 2)               # equal weights
        self.assertIn("q1", v["graded"]["test2"]["questions"])

    def test_the_four_views_are_ranked_and_the_report_says_whether_the_order_holds(self):
        s = self.run_it(self.two_cells())
        self.assertEqual(s["ranks"]["test2"], {"A": 1, "B": 2})
        self.assertEqual(s["ranks"]["graded"], {"B": 1, "A": 2})
        self.assertEqual(s["ranks"]["without_pass_fail"], {"B": 1, "A": 2})
        vo = s["view_order"]
        self.assertFalse(vo["same_order_in_all_views"])
        self.assertEqual(vo["cells_compared"], 2)
        self.assertEqual(vo["cells_whose_rank_differs"]["A"], {"test1": 1, "test2": 1, "graded": 2, "without_pass_fail": 2})
        self.assertEqual(vo["views"], ["test1", "test2", "graded", "without_pass_fail"])
        self.assertEqual(vo["passfail_params"], ["P1"])
        self.assertNotIn("winner", json.dumps(s).lower())                                   # open item 22: no win rule, nothing declares a winner

    def test_each_views_rank_is_read_from_its_own_test_two_block_not_test_one(self):
        # Test 1 (equal weights) ranks B first, Test 2 (the table) ranks A first; with graded values equal to the scores the graded view must follow Test 2
        a, b = row("A", "q1", 1, P1=100, P2=20), row("B", "q1", 1, P1=40, P2=90)
        a["graded_scores"], b["graded_scores"] = {"P1": 100}, {"P1": 40}
        s = self.run_it([a, b])
        self.assertEqual(s["ranks"]["test1"], {"B": 1, "A": 2})
        self.assertEqual(s["ranks"]["test2"], {"A": 1, "B": 2})
        self.assertEqual(s["ranks"]["graded"], {"A": 1, "B": 2})
        self.assertEqual(s["cells"]["A"]["views"]["graded"]["test1"]["index"], 60.0)
        self.assertEqual(s["cells"]["B"]["views"]["graded"]["test1"]["index"], 65.0)

    def test_when_the_order_does_not_change_the_line_says_so(self):
        rows = [row("A", "q1", 1, P1=100, P2=90), row("B", "q1", 1, P1=100, P2=50)]
        for r in rows:
            r["graded_scores"] = {"P1": 100}
        vo = self.run_it(rows)["view_order"]
        self.assertTrue(vo["same_order_in_all_views"])
        self.assertEqual(vo["cells_whose_rank_differs"], {})

    def test_a_cell_with_no_index_in_a_view_is_left_out_of_that_comparison(self):
        rows = self.two_cells() + [row("C", "q1", 1, P1=100)]                              # only a pass/fail score: nothing left when P1 is out
        s = self.run_it(rows)
        self.assertIsNone(s["cells"]["C"]["views"]["without_pass_fail"]["test2"]["index"])
        self.assertNotIn("C", s["ranks"]["without_pass_fail"])
        self.assertEqual(s["view_order"]["cells_compared"], 2)

    def test_the_view_bootstrap_is_seeded_and_the_views_carry_an_interval(self):
        rows = []
        for q in ("q1", "q2"):
            for rep, d in ((1, -5), (2, 0), (3, 5)):
                r = row("A", q, rep, P1=100, P2=60 + d)
                r["graded_scores"] = {"P1": 90 + d}
                rows.append(r)
        a = summarise(rows, TABLE, QTYPES, run_id="r", bootstrap=50, passfail_params=["P1"])
        b = summarise(rows, TABLE, QTYPES, run_id="r", bootstrap=50, passfail_params=["P1"])
        iv = a["cells"]["A"]["views"]["graded"]["test2"]["interval_95"]
        self.assertEqual(iv, b["cells"]["A"]["views"]["graded"]["test2"]["interval_95"])
        self.assertEqual(len(iv), 2)
        self.assertLessEqual(iv[0], a["cells"]["A"]["views"]["graded"]["test2"]["index"] + 1e-9)
        self.assertIsNotNone(a["cells"]["A"]["views"]["without_pass_fail"]["test2"]["interval_95"])


class RealTableTests(unittest.TestCase):
    PATH = Path(__file__).resolve().parents[1] / "private" / "parameters" / "weights_v0.2_PROPOSED.json"

    @unittest.skipUnless(PATH.exists(), "the private weights file is not in this checkout (it is never published)")
    def test_the_private_table_loads_and_keeps_the_decisions_that_are_already_made(self):
        t = load_weights(self.PATH)
        self.assertEqual(len(t.params), 41)                                                # D96: QN-S8 (source economy) added
        self.assertEqual([sum(t.params[p].weights.values()) for p in ("QN-S6", "QN-S7")], [0, 0])   # D96: cost and speed feed the value index only
        self.assertEqual(question_weights(t, "AP")["QN-S8"], 1)                            # D96: source economy is in the quality index at weight 1 (Lior)
        self.assertEqual(sum(t.params["ST-B6"].weights.values()), 0)                       # D34(b): no word cap
        self.assertEqual(question_weights(t, "AP", rules=[])["ST-B1"], 0)                  # a rule that is not in the prompt cannot count
        self.assertTrue(all(w >= 0 for s in t.params.values() for w in s.weights.values()))


if __name__ == "__main__":
    unittest.main(verbosity=1)
