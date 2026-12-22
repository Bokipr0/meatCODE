# Last updated: 2026-12-22 16:35 UTC · Claude (Sonnet 5.5) for Lior · D105: tests of Test 3 (the evidence profile): factors, derived table, spread, source overlap, random weightings, the offline run and the tab rows
"""Run:  /usr/local/bin/python3 benchmark/tests/test_test3.py   (from anywhere)"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import score_run, scoring, test3
from benchmark.test3 import Test3Error

# Synthetic: real parameter ids (the offline run reads the scorer's own lists), invented weights and scores.
BASE = {"version": "t-1", "types": ["AP", "TRAP"], "params": [
    {"id": "QN-S3", "tab": "Quant", "weights": {"AP": 2, "TRAP": 1}},
    {"id": "QL-B2", "tab": "Quali", "weights": {"AP": 2, "TRAP": 1}},
    {"id": "ST-S1", "tab": "Style", "weights": {"AP": 1, "TRAP": 1}},
    {"id": "ST-B1", "tab": "Style", "weights": {"AP": 1, "TRAP": 1}, "requires": ["reading_line"]},
    {"id": "QN-S1", "tab": "Quant", "weights": {"AP": 3, "TRAP": 0}, "reference": "pooled_points"},
]}
FACTORS = {"version": "t", "factors": {"QN-S3": 2, "ST-S1": 0.5}, "why": {"QN-S3": "relevant", "ST-S1": "style"}}
SECRET_QUESTION = "SECRETQUESTIONTEXT about flavour"


def write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


def write_lines(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


class DeriveTests(unittest.TestCase):
    def test_factors_multiply_and_default_to_one(self):
        raw = test3.derive_raw(BASE, FACTORS["factors"], "t")
        w = {p["id"]: p["weights"] for p in raw["params"]}
        self.assertEqual(w["QN-S3"], {"AP": 4.0, "TRAP": 2.0})
        self.assertEqual(w["ST-S1"], {"AP": 0.5, "TRAP": 0.5})
        self.assertEqual(w["QL-B2"], {"AP": 2.0, "TRAP": 1.0})            # no factor: unchanged
        self.assertIn("test3-t", raw["version"])

    def test_base_is_not_changed(self):
        before = json.dumps(BASE, sort_keys=True)
        test3.derive_raw(BASE, FACTORS["factors"])
        self.assertEqual(json.dumps(BASE, sort_keys=True), before)

    def test_requires_and_reference_are_kept(self):
        raw = test3.derive_raw(BASE, {"ST-B1": 2, "QN-S1": 2})
        by = {p["id"]: p for p in raw["params"]}
        self.assertEqual(by["ST-B1"]["requires"], ["reading_line"])
        self.assertEqual(by["QN-S1"]["reference"], "pooled_points")
        t = scoring.table_from_dict(raw)
        w = scoring.question_weights(t, "AP", None, rules=[], references=[], test=2)        # the rule and the reference are missing: both out, as in Test 2
        self.assertEqual((w["ST-B1"], w["QN-S1"]), (0.0, 0.0))

    def test_a_misspelt_parameter_is_an_error_not_a_no_op(self):
        with self.assertRaises(Test3Error) as cm:
            test3.derive_raw(BASE, {"QN-S33": 2})
        self.assertIn("QN-S33", str(cm.exception))

    def test_bad_factors_files(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        for name, body in (("a", {"version": "x"}), ("b", {"factors": {}}), ("c", {"factors": {"QN-S3": -1}}), ("d", {"factors": {"QN-S3": True}}),
                           ("e", {"factors": {"QN-S3": "2"}}), ("f", {"factors": {"QN-S3": float("nan")}})):
            write(d / name, body)
            with self.assertRaises(Test3Error, msg=name):
                test3.load_factors(d / name)
        (d / "g").write_text("not json", encoding="utf-8")
        with self.assertRaises(Test3Error):
            test3.load_factors(d / "g")
        with self.assertRaises(Test3Error):
            test3.load_factors(d / "missing")

    def test_derived_table_hash_follows_the_factors(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        write(d / "w.json", BASE)
        write(d / "f1.json", FACTORS)
        write(d / "f2.json", {**FACTORS, "factors": {"QN-S3": 3}})
        _, t1, i1 = test3.derive_table(d / "w.json", d / "f1.json")
        _, t1b, i1b = test3.derive_table(d / "w.json", d / "f1.json")
        _, t2, i2 = test3.derive_table(d / "w.json", d / "f2.json")
        self.assertEqual(i1["test3_weights_sha256"], i1b["test3_weights_sha256"])
        self.assertNotEqual(i1["test3_weights_sha256"], i2["test3_weights_sha256"])
        self.assertNotEqual(i1["factors_sha256"], i2["factors_sha256"])
        self.assertEqual(i1["base_weights_sha256"], scoring.load_weights(d / "w.json").sha256)


class SpreadAndOverlapTests(unittest.TestCase):
    def test_spread_counts_only_questions_with_two_repetitions(self):
        sd, n = test3.repetition_spread({"q1": [80.0, 60.0], "q2": [70.0], "q3": [50.0, 50.0, 50.0]})
        self.assertEqual(n, 2)
        self.assertAlmostEqual(sd, (14.142135623730951 + 0.0) / 2)
        self.assertEqual(test3.repetition_spread({"q1": [70.0]}), (None, 0))
        self.assertEqual(test3.repetition_spread({}), (None, 0))

    def answer(self, cell, q, sources, status="ok"):
        return {"cell_id": cell, "question_id": q, "status": status, "sources": [dict(s) for s in sources]}

    def test_overlap_is_a_jaccard_between_repetitions(self):
        a = [{"doi": "10.1/A"}, {"doi": "10.1/B"}]
        b = [{"doi": "https://doi.org/10.1/a"}, {"url": "https://www.Example.org/x/"}]
        out = test3.source_overlap([self.answer("c", "q", a), self.answer("c", "q", b)])
        self.assertAlmostEqual(out["c"], 100.0 / 3)                # {A,B} against {A,x}: 1 of 3
        same = test3.source_overlap([self.answer("c", "q", a), self.answer("c", "q", a)])
        self.assertEqual(same["c"], 100.0)
        disjoint = test3.source_overlap([self.answer("c", "q", a), self.answer("c", "q", [{"url": "http://z.org"}])])
        self.assertEqual(disjoint["c"], 0.0)

    def test_overlap_skips_single_repetitions_empty_source_sets_and_failed_answers(self):
        self.assertIsNone(test3.source_overlap([self.answer("c", "q", [{"doi": "1"}])])["c"])
        self.assertIsNone(test3.source_overlap([self.answer("c", "q", []), self.answer("c", "q", [])])["c"])
        failed = test3.source_overlap([self.answer("c", "q", [{"doi": "1"}]), self.answer("c", "q", [{"doi": "2"}], status="error")])
        self.assertIsNone(failed["c"])
        self.assertEqual(test3.source_overlap([]), {})

    def test_overlap_averages_over_questions(self):
        rows = [self.answer("c", "q1", [{"doi": "1"}]), self.answer("c", "q1", [{"doi": "1"}]),
                self.answer("c", "q2", [{"doi": "1"}]), self.answer("c", "q2", [{"doi": "2"}])]
        self.assertEqual(test3.source_overlap(rows)["c"], 50.0)


def srow(cell, q, rep, scores):
    return {"cell": cell, "question_id": q, "repetition": rep, "scores": scores}


class SensitivityTests(unittest.TestCase):
    TYPES = {"q1": ("AP", None), "q2": ("TRAP", None)}
    TABLE = scoring.table_from_dict(BASE)

    def rows(self):
        rows = []
        for q in ("q1", "q2"):
            for rep in (1, 2):
                rows.append(srow("meatcode:meatcode:a:high", q, rep, {"QN-S3": 90, "QL-B2": 90, "ST-S1": 90}))
                rows.append(srow("models:x:m:high", q, rep, {"QN-S3": 60, "QL-B2": 60, "ST-S1": 60}))
                rows.append(srow("models:y:n:high", q, rep, {"QN-S3": 95, "QL-B2": 95, "ST-S1": 95}))
        return rows

    def test_a_cell_that_wins_every_parameter_wins_under_every_weighting(self):
        s = test3.sensitivity(self.rows(), self.TABLE, self.TYPES, None, None,
                              ["meatcode:meatcode:a:high", "models:x:m:high", "models:y:n:high"], draws=300)
        self.assertEqual(s["first_share_pct"]["models:y:n:high"], 100.0)
        self.assertEqual(s["median_rank"]["models:y:n:high"], 1)
        self.assertEqual(s["best_meatcode_beats_pct"]["models:x:m:high"], 100.0)
        self.assertEqual(s["best_meatcode_beats_pct"]["models:y:n:high"], 0.0)
        self.assertEqual(s["meatcode_cells"], ["meatcode:meatcode:a:high"])

    def test_seeded_and_repeatable(self):
        args = (self.rows(), self.TABLE, self.TYPES, None, None, ["meatcode:meatcode:a:high", "models:x:m:high"])
        self.assertEqual(test3.sensitivity(*args, draws=200), test3.sensitivity(*args, draws=200))
        self.assertEqual(test3.sensitivity(*args, draws=200)["seed"], test3.SEED_DEFAULT)

    def test_crossing_cells_give_a_share_between_zero_and_one_hundred(self):
        rows = [srow("meatcode:meatcode:a:high", "q1", 1, {"QN-S3": 100, "QL-B2": 0, "ST-S1": 50}),
                srow("models:x:m:high", "q1", 1, {"QN-S3": 0, "QL-B2": 100, "ST-S1": 50})]
        s = test3.sensitivity(rows, self.TABLE, self.TYPES, None, None, ["meatcode:meatcode:a:high", "models:x:m:high"], draws=2000)
        self.assertTrue(30 < s["best_meatcode_beats_pct"]["models:x:m:high"] < 70)
        self.assertAlmostEqual(sum(s["first_share_pct"].values()), 100.0, delta=0.2)

    def test_a_parameter_that_is_out_of_the_index_for_the_question_is_ignored(self):
        # QN-S1 needs a reference that is not there: a huge score on it must not move anything
        rows = [srow("models:x:m:high", "q1", 1, {"QN-S3": 10, "QN-S1": 100}), srow("models:y:n:high", "q1", 1, {"QN-S3": 20, "QN-S1": 0})]
        s = test3.sensitivity(rows, self.TABLE, self.TYPES, None, [], ["models:x:m:high", "models:y:n:high"], draws=200)
        self.assertEqual(s["first_share_pct"]["models:y:n:high"], 100.0)

    def test_no_table_for_fewer_than_two_cells_or_no_draws(self):
        self.assertEqual(test3.sensitivity(self.rows(), self.TABLE, self.TYPES, None, None, ["models:x:m:high"], draws=50)["draws"], 0)
        self.assertEqual(test3.sensitivity(self.rows(), self.TABLE, self.TYPES, None, None, ["models:x:m:high", "models:y:n:high"], draws=0)["draws"], 0)
        self.assertEqual(test3.sensitivity([], self.TABLE, self.TYPES, None, None, ["a", "b"], draws=50)["draws"], 0)

    def test_without_a_meatcode_cell_there_is_no_best_meatcode_table(self):
        s = test3.sensitivity(self.rows(), self.TABLE, self.TYPES, None, None, ["models:x:m:high", "models:y:n:high"], draws=50)
        self.assertEqual(s["best_meatcode_beats_pct"], {})


class CeilingTests(unittest.TestCase):
    def test_only_parameters_at_the_ceiling_for_every_ranked_cell(self):
        summary = {"cells": {"a": {"parameters": {"P1": {"mean": 100.0}, "P2": {"mean": 96.0}, "P3": {"mean": 100.0}}},
                             "b": {"parameters": {"P1": {"mean": 99.0}, "P2": {"mean": 80.0}}}}}
        self.assertEqual(test3.ceiling_parameters(summary, ["a", "b"]), ["P1"])        # P3 is not scored for b; P2 is below for b
        self.assertEqual(test3.ceiling_parameters(summary, []), [])
        self.assertEqual(test3.ceiling_parameters({"cells": {"a": {"parameters": {"P1": {"mean": None}}}}}, ["a"]), [])


class RunTests(unittest.TestCase):
    """An offline run on a synthetic scored folder, built with the scorer's own functions so the official Test 2 is the real one."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.run = self.dir / "run"
        (self.run / "scoring").mkdir(parents=True)
        self.weights, self.factors, self.questions = self.dir / "w.json", self.dir / "f.json", self.dir / "q.jsonl"
        write(self.weights, BASE)
        write(self.factors, FACTORS)
        write_lines(self.questions, [{"id": "q1", "class": "answerable", "text": SECRET_QUESTION}, {"id": "q2", "class": "trap", "text": SECRET_QUESTION}])
        # a: strong on relevance (QN-S3), weak on style and evidence strength; b: the reverse. Test 2 puts b first, Test 3 (relevance x2, style x0.5) puts a first.
        scores = {"a": {"QN-S3": 90, "QL-B2": 30, "ST-S1": 20}, "b": {"QN-S3": 40, "QL-B2": 60, "ST-S1": 90}}
        self.cells = {"a": "meatcode:meatcode:graph:high", "b": "models:x:m:high"}
        score_rows, answers, n = [], [], 0
        for key, cell in self.cells.items():
            for q in ("q1", "q2"):
                for rep in (1, 2):
                    n += 1
                    tid = "t%d" % n
                    sc = {k: v + (rep - 1) * 2 for k, v in scores[key].items()}
                    score_rows.append({"trace_id": tid, "cell": cell, "question_id": q, "repetition": rep, "qtype": "AP", "scores": sc})
                    answers.append({"trace_id": tid, "cell_id": cell, "question_id": q, "repetition": rep, "status": "ok", "run_id": "r-test",
                                    "sources": [{"doi": "10.1/%s" % (rep if key == "b" else 1)}]})
        write_lines(self.run / "scoring" / "scores.jsonl", score_rows)
        write_lines(self.run / "answers.jsonl", answers)
        types = {"q1": ("AP", None), "q2": ("TRAP", None)}
        rows = score_run.build_rows(score_rows, [], [])
        base = scoring.load_weights(self.weights)
        summary = scoring.summarise(rows, base, types, rules=[], references=["pooled_points"], run_id="r-test", bootstrap=50, passfail_params=score_run.PASSFAIL_PARAMS)
        write(self.run / "scoring" / "results.json", {"run_id": "r-test", "summary": summary})

    def go(self, **kw):
        return test3.compute(self.run, weights_path=self.weights, factors_path=self.factors, questions_path=self.questions, draws=300, bootstrap=50, **kw)

    def test_tab_rows_are_none_before_compute(self):
        self.assertIsNone(test3.tab_rows(self.run))

    def test_test3_orders_the_cells_by_its_own_weights_and_test2_stays_official(self):
        d = self.go()
        a, b = self.cells["a"], self.cells["b"]
        self.assertTrue(d["matches_official_test2"])
        self.assertTrue(d["weights_same_as_score_stage"])
        official = json.loads((self.run / "scoring" / "results.json").read_text())["summary"]
        for c in (a, b):                                                              # Test 2 recomputed here is the official one
            self.assertAlmostEqual(d["cells"][c]["test2_index"], official["cells"][c]["test2"]["index"], places=9)
        self.assertEqual((d["cells"][a]["rank_test2"], d["cells"][b]["rank_test2"]), (2, 1))
        self.assertEqual((official["ranks"]["test2"][a], official["ranks"]["test2"][b]), (2, 1))
        self.assertEqual(d["cells"][a]["rank_test3"], 1)                              # relevance counts double and style half: a moves up
        self.assertEqual(d["cells"][b]["rank_test3"], 2)
        self.assertGreater(d["cells"][a]["test3"]["index"], d["cells"][b]["test3"]["index"])
        self.assertTrue((self.run / "test3" / "test3.json").is_file())

    def test_by_hand_value_of_test3(self):
        d = self.go()
        # q1 is AP: weights QN-S3 2x2=4, QL-B2 2, ST-S1 1x0.5=0.5 (ST-B1 is out: its rule is missing; QN-S1 has no score); cell a rep 1: (4*90+2*30+0.5*20)/6.5
        rep1 = (4 * 90 + 2 * 30 + 0.5 * 20) / 6.5
        rep2 = (4 * 92 + 2 * 32 + 0.5 * 22) / 6.5
        # q2 is TRAP: QN-S3 1x2=2, QL-B2 1, ST-S1 0.5 -> /3.5
        t1, t2 = (2 * 90 + 30 + 0.5 * 20) / 3.5, (2 * 92 + 32 + 0.5 * 22) / 3.5
        want = ((rep1 + rep2) / 2 + (t1 + t2) / 2) / 2
        self.assertAlmostEqual(d["cells"][self.cells["a"]]["test3"]["index"], want, places=9)

    def test_spread_and_overlap_come_from_the_repetitions(self):
        d = self.go()
        a, b = d["cells"][self.cells["a"]], d["cells"][self.cells["b"]]
        self.assertEqual(a["questions_with_repetitions"], 2)
        self.assertGreater(a["spread_sd"], 0.0)
        self.assertEqual(a["source_overlap_pct"], 100.0)                              # a cites the same source every time
        self.assertEqual(b["source_overlap_pct"], 0.0)                                # b a different one each time

    def test_the_frozen_hash_is_enforced_and_nothing_is_written_when_it_fails(self):
        good = test3.sha256_of(self.factors)
        self.go(expect_sha256=good)
        shutil.rmtree(self.run / "test3")
        with self.assertRaises(Test3Error) as cm:
            self.go(expect_sha256="0" * 64)
        self.assertIn("frozen", str(cm.exception))
        self.assertFalse((self.run / "test3").exists())
        write(self.factors, {**FACTORS, "factors": {"QN-S3": 5}})                      # retuned after the freeze: refused
        with self.assertRaises(Test3Error):
            self.go(expect_sha256=good)

    def test_an_edited_weights_file_is_reported_not_hidden(self):
        raw = json.loads(self.weights.read_text())
        raw["params"][2]["weights"]["AP"] = 3
        write(self.weights, raw)
        d = self.go()
        self.assertFalse(d["weights_same_as_score_stage"])
        self.assertFalse(d["matches_official_test2"])
        self.assertTrue(d["test2_differs_in_cells"])

    def test_no_scored_run_and_unknown_question_types_stop_with_a_reason(self):
        (self.run / "scoring" / "results.json").unlink()
        with self.assertRaises(Test3Error):
            self.go()

    def test_a_question_with_an_unknown_class_stops(self):
        write_lines(self.questions, [{"id": "q1", "class": "weird"}, {"id": "q2", "class": "trap"}])
        with self.assertRaises(Test3Error):
            self.go()

    def test_tab_rows_hold_numbers_and_ids_but_no_question_text(self):
        self.go()
        header, rows = test3.tab_rows(self.run)
        self.assertEqual(header, test3.TAB_HEADER)
        text = json.dumps([header, rows])
        self.assertNotIn("SECRETQUESTIONTEXT", text)
        cells = [r for r in rows if len(r) == len(header) and str(r[0]).startswith(("meatcode:", "models:"))]        # the cells block only
        self.assertEqual([r[0] for r in cells][:2], [self.cells["a"], self.cells["b"]])      # sorted by the Test 3 rank
        self.assertEqual([r[5] for r in cells][:2], [1, 2])
        flat = [str(x) for r in rows for x in r]
        self.assertIn("Definition of this tab", flat)
        self.assertIn("QN-S3", flat)                                                   # the factor table is there, with its reason
        self.assertIn("relevant", flat)
        self.assertTrue(all(len(r) <= len(header) for r in rows))

    def test_calibration_cells_are_shown_but_not_ranked(self):
        results = json.loads((self.run / "scoring" / "results.json").read_text())
        results["summary"]["calibration_cells"] = [self.cells["b"]]
        write(self.run / "scoring" / "results.json", results)
        d = self.go()
        self.assertTrue(d["cells"][self.cells["b"]]["calibration"])
        self.assertIsNone(d["cells"][self.cells["b"]]["rank_test3"])
        self.assertNotIn(self.cells["b"], d["sensitivity"].get("cells", []))


class CommandLineTests(unittest.TestCase):
    def test_check_and_show(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        write(d / "w.json", BASE)
        write(d / "f.json", FACTORS)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(test3.main(["check", "--weights", str(d / "w.json"), "--factors", str(d / "f.json")]), 0)
        self.assertIn("QN-S3", out.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(test3.main(["show", "--run-dir", str(d)]), 2)
        self.assertIn("score", err.getvalue())
        write(d / "bad.json", {"factors": {"NOPE": 2}})
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(test3.main(["check", "--weights", str(d / "w.json"), "--factors", str(d / "bad.json")]), 2)


if __name__ == "__main__":
    unittest.main()
