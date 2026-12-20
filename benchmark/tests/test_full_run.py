# Last updated: 2026-12-20 11:35 UTC · Claude (Sonnet 5.5, advisory) · NEW: tests of benchmark/full_run.py (live guard, keys file, plan, preflight, each stage, all, resume, no question text)
"""Run:  /usr/local/bin/python3 benchmark/tests/test_full_run.py   (from anywhere)"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import full_run, recipes, report, run_check, run_pilot, score_run

MARKER = "QMARK-a synthetic question text that must not be printed"
CELLS = "sonnet-5-5:low,oracle:classic-partial"


def run(argv, env=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        if env is None:
            rc = full_run.main(argv)
        else:
            with mock.patch.dict(os.environ, env, clear=True):
                rc = full_run.main(argv)
    return rc, out.getvalue(), err.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))
        self.q = self.d / "q.jsonl"
        self.q.write_text(json.dumps({"id": "sample-q1", "text": MARKER, "class": "answerable"}) + "\n" + json.dumps({"id": "sample-q2", "text": "Second synthetic question?", "class": "trap"}) + "\n", encoding="utf-8")
        self.sys = self.d / "persona.txt"
        self.sys.write_text("A synthetic persona text.", encoding="utf-8")
        self.w = self.d / "w.json"
        self.w.write_text(json.dumps({"version": "synthetic", "types": ["AP", "TRAP"], "params": [
            {"id": p, "tab": "x", "weights": {"AP": 2, "TRAP": 1}} for p in list(recipes.RECIPES) + ["ST-S6"]]}), encoding="utf-8")
        self.out = self.d / "run"
        self.keys = self.d / "keys.env"
        self.keys.write_text("", encoding="utf-8")

    def args(self, stage, *extra, cells=CELLS, reps="2"):
        return [stage, "--questions", str(self.q), "--system-file", str(self.sys), "--weights", str(self.w), "--out", str(self.out), "--cells", cells,
                "--repetitions", reps, "--keys-file", str(self.keys), "--manifest", "", *extra]

    def answers(self):
        p = self.out / "answers.jsonl"
        return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


class SafetyTests(Case):
    def test_live_without_confirm_spend_is_refused_and_nothing_is_written(self):
        rc, out, err = run(self.args("all", "--live"))
        self.assertEqual(rc, 2)
        self.assertIn("--confirm-spend", err)
        self.assertFalse(self.out.exists())

    def test_confirm_spend_alone_is_called_a_dry_run(self):
        rc, out, err = run(self.args("plan", "--confirm-spend"))
        self.assertEqual(rc, 0)
        self.assertIn("dry run", err)

    def test_a_live_preflight_with_missing_keys_blocks_and_prints_names_not_values(self):
        rc, out, err = run(self.args("preflight", "--live", "--confirm-spend", cells="sonnet-5-5:low,gpt-6.2-sol:low"), env={"PATH": os.environ.get("PATH", "")})
        self.assertEqual(rc, 2)
        self.assertIn("MISSING ANTHROPIC_API_KEY", out)
        self.assertIn("BENCHMARK_DEEPINFRA_API_KEY", out)
        self.assertIn("problem(s)", out)
        self.assertNotIn("(not blocking", out)

    def test_a_live_answers_stage_hands_run_pilot_both_live_flags_and_the_whole_grid(self):
        with mock.patch.object(run_pilot, "main", return_value=0) as pilot:
            rc, out, err = run(self.args("answers", "--live", "--confirm-spend"), env={"ANTHROPIC_API_KEY": "x"})
        self.assertEqual(rc, 0)
        argv = pilot.call_args[0][0]
        self.assertIn("--live", argv)
        self.assertIn("--confirm-spend", argv)
        self.assertEqual(argv[argv.index("--max-answers") + 1], "8")          # 2 questions x 2 cells x 2 repetitions
        self.assertEqual(argv[argv.index("--repetitions") + 1], "2")
        self.assertIn("--no-langfuse", argv)

    def test_a_dry_answers_stage_never_passes_the_live_flags(self):
        with mock.patch.object(run_pilot, "main", return_value=0) as pilot:
            run(self.args("answers"))
        argv = pilot.call_args[0][0]
        self.assertNotIn("--live", argv)
        self.assertNotIn("--confirm-spend", argv)

    def test_the_run_folder_of_a_dry_run_is_kept_apart_from_a_live_one(self):
        ns = full_run.build_parser().parse_args(["plan", "--questions", str(self.q), "--run-id", "bm-x"])
        self.assertTrue(str(full_run.Setup(ns).out).endswith("bm-x-dry"))
        ns = full_run.build_parser().parse_args(["plan", "--questions", str(self.q), "--run-id", "bm-x", "--live", "--confirm-spend"])
        self.assertTrue(str(full_run.Setup(ns).out).endswith("bm-x"))
        self.assertFalse(str(full_run.Setup(ns).out).endswith("-dry"))

    def test_langfuse_is_off_unless_asked_for(self):
        with mock.patch.object(run_pilot, "main", return_value=0) as pilot:
            run(self.args("answers", "--langfuse"))
        self.assertNotIn("--no-langfuse", pilot.call_args[0][0])

    def test_bad_inputs_stop_with_exit_2(self):
        self.assertEqual(run(self.args("plan", "--repetitions", "0"))[0], 2)
        bad = self.d / "bad.jsonl"
        bad.write_text('{"nope": 1}\n', encoding="utf-8")
        rc, out, err = run(["plan", "--questions", str(bad), "--keys-file", str(self.keys), "--manifest", ""])
        self.assertEqual(rc, 2)
        self.assertIn("id and a text", err)
        self.assertEqual(run(["plan", "--questions", str(self.d / "missing.jsonl"), "--manifest", ""])[0], 2)


class KeysFileTests(Case):
    def test_only_non_empty_names_that_are_not_already_set_are_loaded_and_no_value_is_returned(self):
        self.keys.write_text("# comment\nANTHROPIC_API_KEY=value-one\nexport BENCHMARK_OPENAI_API_KEY='value-two'\nBENCHMARK_GEMINI_API_KEY=\nALREADY=new\n", encoding="utf-8")
        env = {"ALREADY": "kept"}
        names = full_run.load_keys_file(self.keys, env)
        self.assertEqual(sorted(names), ["ANTHROPIC_API_KEY", "BENCHMARK_OPENAI_API_KEY"])
        self.assertEqual((env["ANTHROPIC_API_KEY"], env["BENCHMARK_OPENAI_API_KEY"], env["ALREADY"]), ("value-one", "value-two", "kept"))
        self.assertNotIn("BENCHMARK_GEMINI_API_KEY", env)
        self.assertEqual(full_run.load_keys_file(self.d / "nothing.env", {}), [])

    def test_a_live_preflight_loads_the_file_and_prints_the_count_but_never_a_value(self):
        self.keys.write_text("ANTHROPIC_API_KEY=SECRETVALUE-aaaa1111\nBENCHMARK_DEEPINFRA_API_KEY=SECRETVALUE-bbbb2222\n", encoding="utf-8")
        rc, out, err = run(self.args("preflight", "--live", "--confirm-spend", cells="sonnet-5-5:low"), env={"PATH": os.environ.get("PATH", "")})
        self.assertEqual(rc, 0, out)
        self.assertIn("2 name(s) loaded", out)
        self.assertIn("set     ANTHROPIC_API_KEY", out)
        self.assertNotIn("SECRETVALUE", out + err)

    def test_a_dry_run_never_touches_the_keys_file(self):
        self.keys.write_text("ANTHROPIC_API_KEY=SECRETVALUE-cccc3333\n", encoding="utf-8")
        with mock.patch.object(full_run, "load_keys_file") as load:
            run(self.args("preflight"))
            run(self.args("answers"))
        load.assert_not_called()


class PlanTests(Case):
    def test_the_estimate_adds_up_and_the_plan_prints_the_grid_without_question_text(self):
        ns = full_run.build_parser().parse_args(self.args("plan"))
        s = full_run.Setup(ns)
        est = full_run.estimates(s.cells, 2, 2, s.judge_model)
        self.assertEqual(est["answers"], 8)
        self.assertAlmostEqual(est["total_usd"], est["answers_usd"] + est["judge_usd"] + est["references_usd"], delta=0.02)
        self.assertAlmostEqual(est["references_usd"], full_run.REFERENCES_ASSUMED_CALLS * (4000 * 0.20 + 1500 * 0.60) / 1e6, delta=0.01)
        self.assertGreater(est["references_usd"], 0.1)
        self.assertAlmostEqual(est["judge_usd"], est["judge_usd_per_answer_assumed"] * 8, delta=0.01)
        per = 23 * (4000 * 0.20 + 1500 * 0.60) / 1e6                                       # 23 calls at the judge's price per million tokens
        self.assertAlmostEqual(est["judge_usd_per_answer_assumed"], per, places=3)
        self.assertEqual(full_run.estimates(s.cells, 2, 2, "no/such-model")["judge_usd"], 0.0)
        rc, out, err = run(self.args("plan"))
        self.assertEqual(rc, 0)
        self.assertIn("2 cells x 2 questions x 2 repetitions = 8 answers", out)
        self.assertIn("sample-q1, sample-q2", out)
        self.assertIn("judge spend cap", out)
        self.assertNotIn(MARKER, out + err)
        self.assertFalse(self.out.exists())

    def test_the_default_run_is_13_cells_x_5_questions_x_3_repetitions(self):
        rc, out, err = run(["plan", "--manifest", ""])
        self.assertEqual(rc, 0, err)
        self.assertIn("13 cells x 5 questions x 3 repetitions = 195 answers", out)

    def test_the_defaults_point_at_the_private_files(self):
        for p in (full_run.DEFAULT_QUESTIONS, full_run.DEFAULT_SYSTEM, full_run.DEFAULT_WEIGHTS, full_run.DEFAULT_MANIFEST, full_run.DEFAULT_KEYS):
            self.assertIn(os.path.join("benchmark", "private"), str(p))


class PreflightTests(Case):
    def test_a_dry_preflight_reports_missing_names_but_does_not_block(self):
        rc, out, err = run(self.args("preflight"), env={"PATH": os.environ.get("PATH", "")})
        self.assertEqual(rc, 0)
        self.assertIn("MISSING ANTHROPIC_API_KEY", out)
        self.assertIn("not blocking in a dry run", out)
        self.assertIn("ok      Oracle:", out)
        self.assertIn("cost projection:", out)

    def test_missing_input_files_are_listed(self):
        rc, out, err = run(self.args("preflight", "--system-file", str(self.d / "nope.txt")))
        self.assertIn("MISSING shared prompt file", out)

    def test_the_manifest_is_checked_for_172_and_61(self):
        manifest = self.d / "m.json"
        papers = [{"doi": "10.1/a%d" % i, "excluded": i >= 172} for i in range(233)]
        manifest.write_text(json.dumps({"manifest_sha256": "ab" * 32, "papers": papers}), encoding="utf-8")
        rc, out, err = run(self.args("preflight", "--manifest", str(manifest)))
        self.assertIn("ok      partial list manifest: 172 included, 61 held back, hash abababababababab…", out)
        manifest.write_text(json.dumps({"manifest_sha256": "ab" * 32, "papers": papers[:100]}), encoding="utf-8")
        rc, out, err = run(self.args("preflight", "--manifest", str(manifest)))
        self.assertIn("WRONG", out)
        manifest.write_text("not json", encoding="utf-8")
        rc, out, err = run(self.args("preflight", "--manifest", str(manifest)))
        self.assertIn("unreadable", out)

    def test_an_oracle_that_is_not_ready_is_a_problem(self):
        with mock.patch.object(full_run, "oracle_preflight", side_effect=full_run.OracleError("The Oracle does not answer")):
            rc, out, err = run(self.args("preflight"))
        self.assertIn("FAILED  Oracle: The Oracle does not answer", out)
        self.assertIn("the Oracle is not ready", out)

    def test_a_model_only_run_has_no_oracle_or_manifest_lines(self):
        rc, out, err = run(self.args("preflight", cells="sonnet-5-5:low"))
        self.assertNotIn("Oracle:", out)
        self.assertNotIn("manifest", out)


class StageTests(Case):
    def test_answers_then_check_then_score_then_report_each_work_alone_and_the_answers_resume(self):
        self.assertEqual(run(self.args("answers"))[0], 0)
        self.assertEqual(len(self.answers()), 8)
        rc, out, err = run(self.args("answers"))                                            # a second call finds nothing to do
        self.assertEqual(len(self.answers()), 8)
        self.assertIn("0 answers to run", out)
        rc, out, err = run(self.args("check"))
        self.assertEqual(rc, 0, out)
        self.assertIn("all 8 planned answers", out)
        self.assertEqual(run(self.args("score"))[0], 0)
        self.assertTrue((self.out / "scoring" / "results.json").exists())
        rc, out, err = run(self.args("report"))
        self.assertEqual(rc, 0, err)
        self.assertTrue((self.out / "report.md").exists())

    def test_the_check_stage_returns_1_when_an_answer_is_missing(self):
        run(self.args("answers"))
        rows = self.answers()[1:]
        (self.out / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        rc, out, err = run(self.args("check"))
        self.assertEqual(rc, 1)
        self.assertIn("FAIL  grid", out)

    def test_the_manifest_is_compared_with_the_pin_only_in_a_live_run(self):
        manifest = self.d / "m.json"
        manifest.write_text(json.dumps({"manifest_sha256": "ab" * 32, "papers": []}), encoding="utf-8")
        with mock.patch.object(run_check, "main", return_value=0) as chk:
            run(self.args("check", "--manifest", str(manifest)))
            self.assertNotIn("--manifest", chk.call_args[0][0])
            run(self.args("check", "--manifest", str(manifest), "--live", "--confirm-spend"), env={})
            self.assertEqual(chk.call_args[0][0][chk.call_args[0][0].index("--manifest") + 1], str(manifest))

    def test_the_score_stage_passes_the_rules_the_cap_the_workers_and_the_live_flags_only_when_live(self):
        with mock.patch.object(score_run, "main", return_value=0) as sc:
            run(self.args("score", "--max-cost", "5.5", "--workers", "3"))
            argv = sc.call_args[0][0]
            self.assertEqual((argv[argv.index("--max-cost") + 1], argv[argv.index("--workers") + 1], argv[argv.index("--rules") + 1]), ("5.5", "3", "reading_line,paraphrase_only"))
            self.assertNotIn("--live", argv)
            self.assertNotIn("--source-texts", argv)                                       # D40
            run(self.args("score", "--live", "--confirm-spend"), env={})
            self.assertIn("--live", sc.call_args[0][0])
            self.assertIn("--confirm-spend", sc.call_args[0][0])


class AllTests(Case):
    def test_all_in_dry_mode_ends_in_a_report_and_leaks_no_question_text(self):
        rc, out, err = run(self.args("all"))
        self.assertEqual(rc, 0, out + err)
        for head in ("PLAN", "=== preflight ===", "=== answers ===", "=== check ===", "=== score ===", "=== report ===", "ALL STAGES DONE"):
            self.assertIn(head, out)
        text = (self.out / "report.md").read_text(encoding="utf-8")
        self.assertIn("THIS IS A DRY RUN", text)
        for blob in (out, text, (self.out / "run_check.json").read_text(encoding="utf-8")):
            self.assertNotIn(MARKER, blob)

    def test_all_stops_before_the_judge_when_the_check_fails(self):
        with mock.patch.object(run_check, "main", return_value=1), mock.patch.object(score_run, "main") as sc, mock.patch.object(report, "main") as rp:
            rc, out, err = run(self.args("all"))
        self.assertEqual(rc, 1)
        sc.assert_not_called()
        rp.assert_not_called()
        self.assertIn("STOPPED before scoring", out)
        self.assertIn("Nothing was sent to the judge", out)

    def test_all_stops_at_a_failed_preflight_when_live_and_asks_nothing(self):
        with mock.patch.object(run_pilot, "main") as pilot:
            rc, out, err = run(self.args("all", "--live", "--confirm-spend", cells="sonnet-5-5:low"), env={"PATH": os.environ.get("PATH", "")})
        self.assertEqual(rc, 2)
        pilot.assert_not_called()
        self.assertIn("STOPPED at preflight", out)

    def test_a_second_all_does_not_ask_or_score_again(self):
        run(self.args("all"))
        n_scores = len((self.out / "scoring" / "scores.jsonl").read_text(encoding="utf-8").splitlines())
        rc, out, err = run(self.args("all"))
        self.assertEqual(rc, 0)
        self.assertIn("0 answers to run", out)
        self.assertEqual(len(self.answers()), 8)
        self.assertEqual(len((self.out / "scoring" / "scores.jsonl").read_text(encoding="utf-8").splitlines()), n_scores)


if __name__ == "__main__":
    unittest.main(verbosity=1)
