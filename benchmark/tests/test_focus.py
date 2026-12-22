# Last updated: 2026-12-22 21:50 UTC · Claude (Sonnet 5.5) for Lior · D106: tests of focused scoring: the groups, the folder guard, score_run --params (dry runs with the fake judge)
"""Run:  /usr/local/bin/python3 benchmark/tests/test_focus.py   (from anywhere)"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import focus, recipes, run_pilot, score_run, test3, value_index
from benchmark.focus import FocusError

MARKER = "QMARK-a synthetic question text that must not reach the results file"
FACTORS = {"version": "t", "factors": {"QN-S3": 2, "QL-B2": 2, "ST-S6": 2, "QN-S2a": 2, "ST-S1": 0.5, "QL-S3": 1}}


def quiet(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = score_run.main(argv)
    return rc, out.getvalue(), err.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))
        self.factors = self.d / "factors.json"
        self.factors.write_text(json.dumps(FACTORS), encoding="utf-8")

    def lines(self, path):
        return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]

    def make_run(self, reps=2, cells="sonnet-5-5:low,gpt-6.2-sol:low"):
        run = self.d / "run"
        with contextlib.redirect_stdout(io.StringIO()):
            run_pilot.main(["--out", str(run), "--run-id", "r1", "--cells", cells, "--repetitions", str(reps), "--no-langfuse"])
        q = self.d / "q.jsonl"
        q.write_text(json.dumps({"id": "sample-q1", "text": MARKER, "class": "answerable"}) + "\n" +
                     json.dumps({"id": "sample-q2", "text": "Synthetic sample question 2.", "class": "trap"}) + "\n", encoding="utf-8")
        w = self.d / "w.json"
        w.write_text(json.dumps({"version": "synthetic", "types": ["AP", "TRAP"], "params": [
            {"id": p, "tab": "x", "weights": {"AP": 2, "TRAP": 1}} for p in list(recipes.RECIPES) + ["ST-S6"]]}), encoding="utf-8")
        return run, q, w


class ResolveTests(Case):
    def test_ids_groups_order_and_duplicates(self):
        self.assertEqual(focus.resolve("QL-B2,QN-S3,QL-B2"), ["QL-B2", "QN-S3"])
        self.assertEqual(focus.resolve(" QN-S4 , ST-B4 "), ["QN-S4", "ST-B4"])
        src = focus.resolve("sources")
        self.assertEqual(src[:3], ["QN-S3", "QN-S4", "QN-S8"])
        self.assertEqual(len(src), len(set(src)))
        self.assertEqual(focus.resolve("QN-S3,sources")[0], "QN-S3")                    # an id given first keeps its place

    def test_qn_s8_brings_qn_s3_with_it(self):
        self.assertEqual(focus.resolve("QN-S8"), ["QN-S8", "QN-S3"])
        self.assertEqual(focus.resolve("QN-S3,QN-S8"), ["QN-S3", "QN-S8"])

    def test_claim_is_read_from_the_factors_file_above_one(self):
        self.assertEqual(focus.claim_params(self.factors), ["QN-S3", "QL-B2", "ST-S6", "QN-S2a"])
        self.assertEqual(focus.resolve("claim", self.factors), ["QN-S3", "QL-B2", "ST-S6", "QN-S2a"])
        both = focus.resolve("dbuilds", self.factors)
        self.assertTrue(set(focus.SOURCES) | {"QL-B2", "ST-S6"} <= set(both))
        self.assertEqual(len(both), len(set(both)))

    def test_bad_specs_stop_with_a_reason(self):
        for spec in ("", " , ", "QN-S33", "sources,NOPE", None):
            with self.assertRaises(FocusError, msg=repr(spec)):
                focus.resolve(spec)
        with self.assertRaises(FocusError) as cm:
            focus.resolve("claim")
        self.assertIn("--factors", str(cm.exception))
        with self.assertRaises(FocusError):
            focus.resolve("claim", self.d / "missing.json")
        bad = self.d / "bad.json"
        bad.write_text(json.dumps({"factors": {"QN-S3": -1}}), encoding="utf-8")
        with self.assertRaises(FocusError):
            focus.claim_params(bad)

    def test_every_group_member_is_a_real_parameter(self):
        for p in focus.SOURCES:
            self.assertIn(p, focus.known())
        self.assertIn("ST-S6", focus.known())
        for p in value_index.PARAMS:
            self.assertIn(p, focus.known())


class SplitAndPlanTests(Case):
    def test_split_judged_and_calls(self):
        ps = ["QN-S3", "QN-S4", "QN-S8", "ST-B4", "ST-S6", "QL-B2"]
        s = focus.split(ps)
        self.assertEqual(s["recipe"], ["QN-S3", "QN-S4", "ST-B4", "QL-B2"])
        self.assertEqual(s["value"], ["QN-S8"])
        self.assertEqual(s["consistency"], ["ST-S6"])
        self.assertEqual(focus.judged(ps), ["QN-S3", "QL-B2"])                         # QN-S4 and ST-B4 are code
        self.assertEqual(focus.calls_per_answer(ps), 2 * len(recipes.ORDERS))
        self.assertEqual(focus.calls_per_answer(["QN-S4", "QN-S8"]), 0)

    def test_plan_counts_and_share(self):
        d = focus.plan(["QN-S3", "ST-S6"], answers=10, groups=4, full_calls=45)
        self.assertEqual((d["calls_per_answer"], d["consistency_calls"]), (3, 12))
        self.assertEqual(d["calls"], 3 * 10 + 12)
        self.assertEqual(d["share_of_full_pass"], round(42 / 450, 3))
        self.assertEqual(focus.plan(["QN-S3"], answers=0)["share_of_full_pass"], None)

    def test_the_command_line(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(focus.main(["plan", "--params", "QN-S3,QL-B2", "--answers", "28"]), 0)
            self.assertEqual(focus.main(["list", "--factors", str(self.factors)]), 0)
        self.assertIn("2 parameter(s)", out.getvalue())
        self.assertIn("claim", out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(focus.main(["plan", "--params", "NOPE"]), 2)
        self.assertIn("STOPPED", err.getvalue())


class FolderTests(Case):
    def write_rows(self, rows):
        f = self.d / "scoring-x"
        f.mkdir(exist_ok=True)
        (f / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        return f

    def test_empty_or_missing_folder_takes_anything(self):
        self.assertEqual(focus.folder_problem(self.d / "nope", ["QN-S3"]), "")
        self.assertEqual(focus.folder_problem(self.d / "nope", None), "")

    def test_full_rows_refuse_a_focused_run_and_the_other_way_round(self):
        full = self.write_rows([{"trace_id": "a", "scores": {}}])
        self.assertIn("holds full scores", focus.folder_problem(full, ["QN-S3"]))
        self.assertEqual(focus.folder_problem(full, None), "")
        foc = self.write_rows([{"trace_id": "a", "focus": ["QN-S3", "QL-B2"], "scores": {}}])
        self.assertIn("FOCUSED", focus.folder_problem(foc, None))
        self.assertEqual(focus.folder_problem(foc, ["QL-B2", "QN-S3"]), "")            # the same set, in any order, resumes
        self.assertIn("other parameters", focus.folder_problem(foc, ["QN-S3"]))

    def test_a_mixed_folder_is_refused_for_both(self):
        mixed = self.write_rows([{"trace_id": "a", "scores": {}}, {"trace_id": "b", "focus": ["QN-S3"], "scores": {}}])
        self.assertNotEqual(focus.folder_problem(mixed, ["QN-S3"]), "")

    def test_setup_block_has_no_weights_hash(self):
        b = focus.setup_block(["QN-S3", "QL-B2"])
        self.assertEqual(b["params"], ["QN-S3", "QL-B2"])
        self.assertEqual(b["params_sha256_12"], focus.setup_block(["QL-B2", "QN-S3"])["params_sha256_12"])
        self.assertNotEqual(b["params_sha256_12"], focus.setup_block(["QN-S3"])["params_sha256_12"])
        self.assertFalse([k for k in b if "weight" in k])
        self.assertEqual(len(b["code_sha256_12"]), 12)


class ScoreRunFocusTests(Case):
    ARGS = ["--workers", "2"]

    def run_focus(self, run, q, w, params, *extra):
        return quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--params", params, *self.ARGS, *extra])

    def test_only_the_named_parameters_are_scored_and_judged_and_the_full_folder_is_not_touched(self):
        run, q, w = self.make_run(reps=2, cells="sonnet-5-5:low")
        rc, out, err = self.run_focus(run, q, w, "QN-S3,QL-B2,QN-S4")
        self.assertEqual((rc, err), (0, ""), out)
        sc = run / "scoring-focus"
        self.assertFalse((run / "scoring").exists())
        rows = self.lines(sc / "scores.jsonl")
        self.assertEqual(len(rows), 4)                                                   # 2 questions x 2 repetitions
        for r in rows:
            self.assertEqual(r["focus"], ["QN-S3", "QL-B2", "QN-S4"])
            self.assertLessEqual(set(r["scores"]), {"QN-S3", "QL-B2", "QN-S4"})
            self.assertLessEqual(set(r["recipe_status"]), {"QN-S3", "QL-B2", "QN-S4"})
        recipes_judged = {j["recipe"] for j in self.lines(sc / "judge.jsonl")}
        self.assertLessEqual(recipes_judged, {"QN-S3", "QL-B2"})                         # QN-S4 is code
        self.assertFalse((sc / "consistency.jsonl").exists() and self.lines(sc / "consistency.jsonl"))      # no ST-S6 group call unless asked for
        self.assertIn("FOCUSED scoring (D106) on 3 parameter(s)", out)
        self.assertIn("FOCUSED RUN:", out)

    def test_results_say_focused_and_carry_no_weights_hash(self):
        run, q, w = self.make_run(reps=2, cells="sonnet-5-5:low")
        rc, out, err = self.run_focus(run, q, w, "QN-S3,QL-B2")
        self.assertEqual(rc, 0, err)
        res = json.loads((run / "scoring-focus" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual(res["focus"]["params"], ["QN-S3", "QL-B2"])
        self.assertEqual(res["summary"]["focus"]["params"], ["QN-S3", "QL-B2"])
        self.assertIsNone(res["summary"]["weights_sha256"])
        setup = json.loads((run / "scoring-focus" / "judge_setup.json").read_text(encoding="utf-8"))
        self.assertEqual(setup["focus"]["params"], ["QN-S3", "QL-B2"])
        self.assertEqual(setup["weights"]["sha256"], "")
        self.assertNotIn(score_run.scoring.load_weights(w).sha256, json.dumps(res) + json.dumps(setup))
        self.assertNotIn(MARKER, json.dumps(res) + json.dumps(setup))

    def test_an_index_over_the_focused_parameters_only(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        self.assertEqual(self.run_focus(run, q, w, "QL-B2")[0], 0)
        res = json.loads((run / "scoring-focus" / "results.json").read_text(encoding="utf-8"))
        cell = res["summary"]["cells"]["models:anthropic:claude-sonnet-5-5:low"]
        rows = self.lines(run / "scoring-focus" / "scores.jsonl")
        vals = [r["scores"]["QL-B2"] for r in rows if r["scores"].get("QL-B2") is not None]
        self.assertTrue(vals)
        self.assertAlmostEqual(cell["test2"]["index"], sum(vals) / len(vals), places=6)     # one parameter: the index is that parameter's mean

    def test_st_s6_runs_only_when_asked_for(self):
        run, q, w = self.make_run(reps=2, cells="sonnet-5-5:low")
        self.assertEqual(self.run_focus(run, q, w, "QL-B2,ST-S6")[0], 0)
        cons = self.lines(run / "scoring-focus" / "consistency.jsonl")
        self.assertEqual(len(cons), 2)                                                   # one group per question

    def test_qn_s8_is_scored_with_qn_s3_and_value_parameters_only_when_named(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        self.assertEqual(self.run_focus(run, q, w, "QN-S8")[0], 0)
        rows = self.lines(run / "scoring-focus" / "scores.jsonl")
        self.assertEqual(rows[0]["focus"], ["QN-S8", "QN-S3"])
        self.assertIn("QN-S8", rows[0]["scores"])
        self.assertNotIn("QN-S6", rows[0]["scores"])
        self.assertNotIn("QN-S7", rows[0]["scores"])
        shutil.rmtree(run / "scoring-focus")
        self.assertEqual(self.run_focus(run, q, w, "QN-S6,QN-S7")[0], 0)
        rows = self.lines(run / "scoring-focus" / "scores.jsonl")
        self.assertEqual(set(rows[0]["scores"]) , {"QN-S6", "QN-S7"})
        self.assertFalse(self.lines(run / "scoring-focus" / "judge.jsonl") if (run / "scoring-focus" / "judge.jsonl").exists() else [])

    def test_resume_skips_scored_answers_and_another_set_in_the_same_folder_is_refused(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        self.assertEqual(self.run_focus(run, q, w, "QL-B2")[0], 0)
        n = len(self.lines(run / "scoring-focus" / "scores.jsonl"))
        rc, out, err = self.run_focus(run, q, w, "QL-B2")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.lines(run / "scoring-focus" / "scores.jsonl")), n)       # nothing scored twice
        rc, out, err = self.run_focus(run, q, w, "QN-S3")
        self.assertEqual(rc, 2)
        self.assertIn("other parameters", err)

    def test_a_focused_run_refuses_the_full_folder_and_a_full_run_refuses_the_focused_one(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        full = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), *self.ARGS])
        self.assertEqual(full[0], 0, full[2])
        rc, out, err = self.run_focus(run, q, w, "QL-B2", "--out", str(run / "scoring"))
        self.assertEqual(rc, 2)
        self.assertIn("holds full scores", err)
        self.assertEqual(self.run_focus(run, q, w, "QL-B2")[0], 0)
        rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--out", str(run / "scoring-focus"), *self.ARGS])
        self.assertEqual(rc, 2)
        self.assertIn("FOCUSED", err)

    def test_bad_params_stop_before_any_judge_call(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        rc, out, err = self.run_focus(run, q, w, "QN-S33")
        self.assertEqual(rc, 2)
        self.assertIn("--params", err)
        self.assertFalse((run / "scoring-focus").exists())
        rc, out, err = self.run_focus(run, q, w, "claim")
        self.assertEqual(rc, 2)
        self.assertIn("--factors", err)

    def test_claim_group_through_the_factors_file(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        rc, out, err = self.run_focus(run, q, w, "claim", "--factors", str(self.factors))
        self.assertEqual(rc, 0, err)
        row = self.lines(run / "scoring-focus" / "scores.jsonl")[0]
        self.assertEqual(row["focus"], ["QN-S3", "QL-B2", "ST-S6", "QN-S2a"])

    def test_without_the_option_nothing_changes(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), *self.ARGS])
        self.assertEqual(rc, 0, err)
        self.assertNotIn("FOCUSED", out)
        rows = self.lines(run / "scoring" / "scores.jsonl")
        self.assertTrue(all("focus" not in r for r in rows))
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))
        self.assertNotIn("focus", res)
        self.assertEqual(res["summary"]["weights_sha256"], score_run.scoring.load_weights(w).sha256)

    def test_test3_reads_a_focused_folder_without_calling_it_the_frozen_weights(self):
        run, q, w = self.make_run(reps=2, cells="sonnet-5-5:low")
        self.assertEqual(self.run_focus(run, q, w, "QN-S3,QL-B2")[0], 0)
        d = test3.compute(run, weights_path=w, factors_path=self.factors, questions_path=q, scoring_dir=run / "scoring-focus", draws=50, bootstrap=20)
        self.assertTrue(d["weights_same_as_score_stage"])                                 # a focused folder records no hash to disagree with
        self.assertIn("models:anthropic:claude-sonnet-5-5:low", d["cells"])


if __name__ == "__main__":
    unittest.main()
