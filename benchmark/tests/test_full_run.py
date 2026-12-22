# Last updated: 2026-12-22 23:47 UTC · Claude (Sonnet 5.5, advisory) · D108: the plan's D108 line (130 tests) · earlier 2026-12-22 23:22 UTC · Claude (Sonnet 5.5, advisory) · D107: the plan's ladder line (129 tests) · earlier 2026-12-22 23:02 UTC · Claude (Sonnet 5.5, advisory 2) · JudgeTimingFromARunTests (5 tests): the plan's judge time from the newest scored live run folder · earlier 2026-12-22 23:00 UTC · Claude (Sonnet 5.5, advisory 2) · the judge call time is the mock's measured 55 s (was 43 s): 5 assertions and one test name follow · earlier 2026-12-22 22:55 UTC · Claude (Sonnet 5.5, advisory) · D105: Test 3 in the score stage (Test3HandOffTests, 13 tests; the shared args switch Test 3 off unless a test asks) · earlier 2026-12-22 16:31 UTC · Claude (Sonnet 5.5, advisory) · D103: plan line and preflight check of the separate judge sheet (2 tests); the scores-sheet plan tests follow the models wording · earlier 2026-12-22 16:11 UTC · Claude (Sonnet 5.5, advisory) · D101: PromptRulesTests (4 tests: the plan line, the rules passed to the scorer, an edited prompt is picked up, --rules and a missing file) · earlier 2026-12-21 23:40 UTC · Claude (Sonnet 5.5, advisory 2) · D94: default plan is 13 cells (39 x questions answers) · earlier 2026-12-21 22:45 UTC · Claude (Sonnet 5.5, advisory 2) · default-plan tests follow the question file (7 since 21 Dec); references per question · earlier 2026-12-21 22:08 UTC · Claude (Sonnet 5.5, advisory 2) · D86 plan line wording (105 tests) · earlier 2026-12-21 21:21 UTC · Claude (Sonnet 5.5, advisory 2) · D82 the real calibration cell spec plans as one calibration cell (105 tests) · earlier 2026-12-21 21:17 UTC · Claude (Sonnet 5.5, advisory 2) · D82 CalibrationGridTests (3 tests) · earlier 2026-12-21 18:24 UTC · Claude (Sonnet 5.5, advisory 2) · D81 ScoresSheetWiringTests (3 tests; 101 in the file) · earlier 2026-12-21 18:17 UTC · Claude (Sonnet 5.5, advisory 2) · D73 FrozenTermsTests (4 tests; 98 in the file) · earlier 2026-12-21 13:52 UTC · Claude (Sonnet 5.5, advisory 2) · D68 condenser cost in the plan tests · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · D61 provenance wiring tests; per-cell merge of smoke runs (7 tests) · earlier 2026-12-21 08:25 UTC · Claude (Sonnet 5.5, advisory 2) · D57: 32-worker plan, per-question worst case, auto-report tests, probes clamp (78 tests) · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: worst case and 32-worker plan tests (75 tests) · earlier 2026-12-20 21:03 UTC · Claude (Sonnet 5.5, advisory 2) · D55: 3 tests (cut-off cell counted and labelled, failed cell not counted, folder accepted); 71 tests · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: ThreePassPlanTests, JudgeCompareStageTests (68 tests) · earlier 2026-12-20 16:39 UTC · Claude (Sonnet 5.5, advisory 2) · D50: tests of the score hand-over to the sheet (the 4 mutations that survived advisory's harness), the plan's real costs, 16 workers / 43 s · earlier 2026-12-20 15:11 UTC · Claude (Sonnet 5.5, advisory 2) · tests for --sheet, the plan line, Langfuse on by default (D46) · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · live preflight tests patch the connect step (D44) · earlier 2026-12-20 13:45 UTC · Claude (Sonnet 5.5, advisory) · tests for the probes keys-file guard, the no-references plan totals and both reference calls failing · earlier 2026-12-20 13:36 UTC · Claude (Sonnet 5.5, advisory) · 11 tests for the references, pool and probes stages, the preflight must-not check and the estimate with references · earlier 2026-12-20 11:35 UTC · Claude (Sonnet 5.5, advisory) · NEW: tests of benchmark/full_run.py (live guard, keys file, plan, preflight, each stage, all, resume, no question text)
"""Run:  /usr/local/bin/python3 benchmark/tests/test_full_run.py   (from anywhere)"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import full_run, probes, recipes, references, report, run_check, run_pilot, score_run

MARKER = "QMARK-a synthetic question text that must not be printed"
DEFAULT_N = sum(1 for _line in open(full_run.DEFAULT_QUESTIONS, encoding="utf-8") if _line.strip()) if full_run.DEFAULT_QUESTIONS.is_file() else 0     # the real run-1 question count (5 until 21 Dec, 7 after): tests of the DEFAULT plan follow the file, they do not hard-code it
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
                "--repetitions", reps, "--keys-file", str(self.keys), "--manifest", "", "--must-not-include", "",
                "--latency-from", "none", "--test3-factors", "", *extra]            # D50: the plan reads real costs from the newest smoke report; a test must not read the real data folder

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
        with mock.patch.object(full_run.connect_mod, "check_lanes", return_value=[]):         # a live check would reach the network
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
        self.assertNotIn("--no-langfuse", argv)                                   # Langfuse is on by default since 20 Dec (Lior)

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

    def test_langfuse_is_on_unless_switched_off(self):
        for extra, want_flag in (((), False), (("--langfuse",), False), (("--no-langfuse",), True)):
            with mock.patch.object(run_pilot, "main", return_value=0) as pilot:
                run(self.args("answers", *extra))
            self.assertEqual("--no-langfuse" in pilot.call_args[0][0], want_flag, extra)

    def test_the_preflight_asks_for_the_langfuse_names_unless_switched_off(self):
        names = lambda out: [l for l in out.splitlines() if l.strip().startswith("MISSING") and "LANGFUSE_" in l]          # noqa: E731
        self.assertEqual(len(names(run(self.args("preflight"), env={})[1])), 3)
        self.assertEqual(names(run(self.args("preflight", "--no-langfuse"), env={})[1]), [])

    def test_the_sheet_choice_reaches_run_pilot(self):
        for extra, want in (((), "auto"), (("--sheet", "off"), "off"), (("--sheet", "on"), "on")):
            with mock.patch.object(run_pilot, "main", return_value=0) as pilot:
                run(self.args("answers", *extra))
            argv = pilot.call_args[0][0]
            self.assertEqual(argv[argv.index("--sheet") + 1], want, extra)

    def test_the_plan_says_whether_the_live_sheet_is_on(self):
        said = lambda extra, env: [l.strip() for l in run(self.args("plan", *extra), env=dict(env, PATH=os.environ.get("PATH", "")))[1].splitlines()      # noqa: E731
                                   if l.strip().startswith("live sheet")][0]
        self.assertIn("not configured", said((), {}))
        self.assertIn("a dry run does not write to it", said((), {"BENCHMARK_SHEET_ID": "x" * 30}))
        self.assertIn("on: a row per answer", said(("--sheet", "on"), {"BENCHMARK_SHEET_ID": "x" * 30}))
        self.assertIn("off (--sheet off)", said(("--sheet", "off"), {"BENCHMARK_SHEET_ID": "x" * 30}))
        self.assertNotIn("x" * 30, said((), {"BENCHMARK_SHEET_ID": "x" * 30}))                                    # the id is never printed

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
        with mock.patch.object(full_run.connect_mod, "check_lanes", return_value=[]):         # a live check would reach the network
            rc, out, err = run(self.args("preflight", "--live", "--confirm-spend", "--no-langfuse", cells="sonnet-5-5:low"),
                                  env={"PATH": os.environ.get("PATH", "")})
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
        self.assertAlmostEqual(est["total_usd"], est["answers_usd"] + est["judge_usd"] + est["condenser_usd"], delta=0.02)
        self.assertEqual(est["references_usd"], 0.0)                                       # the keyless core builds no references
        per_call = (4000 * 0.20 + 1500 * 0.60) / 1e6
        with_refs = full_run.estimates(s.cells, 2, 2, s.judge_model, references=True)
        self.assertEqual(full_run.judge_calls_per_answer(True), 45)                          # D51: three passes: 34 + 11
        self.assertAlmostEqual(with_refs["judge_usd_per_answer_assumed"], 45 * per_call, places=3)
        self.assertAlmostEqual(with_refs["references_usd"], full_run.REFERENCES_ASSUMED_CALLS_PER_QUESTION * 2 * per_call, delta=0.006)      # 2 questions here
        self.assertGreater(with_refs["references_usd"], 0.03)
        four = full_run.estimates(s.cells, 4, 2, s.judge_model, references=True)
        self.assertAlmostEqual(four["references_usd"], 2 * with_refs["references_usd"], delta=0.011)           # the references' own calls grow with the number of questions (5 to 7 on 21 Dec)
        self.assertAlmostEqual(with_refs["total_usd"], with_refs["answers_usd"] + with_refs["judge_usd"] + with_refs["references_usd"] + with_refs["condenser_usd"], delta=0.02)
        self.assertAlmostEqual(est["judge_usd"], est["judge_usd_per_answer_assumed"] * 8, delta=0.01)
        per = 34 * (4000 * 0.20 + 1500 * 0.60) / 1e6                                       # 34 calls (three passes) at the judge's price per million tokens
        self.assertAlmostEqual(est["judge_usd_per_answer_assumed"], per, places=3)
        self.assertEqual(full_run.estimates(s.cells, 2, 2, "no/such-model")["judge_usd"], 0.0)
        rc, out, err = run(self.args("plan"))
        self.assertEqual(rc, 0)
        self.assertIn("2 cells x 2 questions x 2 repetitions = 8 answers", out)
        self.assertIn("sample-q1, sample-q2", out)
        self.assertIn("judge spend cap", out)
        self.assertNotIn(MARKER, out + err)
        self.assertFalse(self.out.exists())

    def test_the_default_run_is_13_cells_x_the_default_questions_x_3_repetitions(self):          # D60: Gemini Carbon high is cut from run 1; D94: the improved local graph cell is the 13th; the question count follows the private file (7 since 21 Dec)
        rc, out, err = run(["plan", "--manifest", ""])
        self.assertEqual(rc, 0, err)
        self.assertIn("13 cells x %d questions x 3 repetitions = %d answers" % (DEFAULT_N, 39 * DEFAULT_N), out)
        self.assertNotIn("models:google:gemini-4-carbon:high ", out)
        self.assertIn("Gemini Carbon high not run in run 1 (D60)", out)
        self.assertEqual(len(full_run.Setup(full_run.build_parser().parse_args(["plan"])).cells), 13)

    def test_the_cut_cell_is_still_defined_and_runnable_with_cells(self):                # D60
        rc, out, err = run(["plan", "--manifest", "", "--latency-from", "none", "--cells", run_check.DEFAULT_CELLS + ",gemini-4-carbon:high"])
        self.assertEqual(rc, 0, err)
        self.assertIn("14 cells x %d questions x 3 repetitions = %d answers" % (DEFAULT_N, 42 * DEFAULT_N), out)
        self.assertIn("models:google:gemini-4-carbon:high ", out)
        self.assertNotIn("not run in run 1", out)                                        # the cell is back: the plan does not say it is missing

    def test_a_plan_of_other_cells_says_nothing_about_run_1(self):                       # D60: a smoke-style or one-cell plan is not told it is missing a cell
        rc, out, err = run(["plan", "--manifest", "", "--latency-from", "none", "--cells", "sonnet-5-5:low,gemini-4-hydrogen:low"])
        self.assertEqual(rc, 0, err)
        self.assertNotIn("not run in run 1", out)

    def test_the_defaults_point_at_the_private_files(self):
        for p in (full_run.DEFAULT_QUESTIONS, full_run.DEFAULT_SYSTEM, full_run.DEFAULT_WEIGHTS, full_run.DEFAULT_MANIFEST, full_run.DEFAULT_KEYS):
            self.assertIn(os.path.join("benchmark", "private"), str(p))


class ProvenanceWiringTests(Case):
    """D61: the proof runs in a live preflight and after the live answers stage; a dry run never starts it; only a FAIL blocks."""
    def proof_file(self, verdict="pass"):
        def fake_call(out_file):
            Path(out_file).write_text(json.dumps({"verdict": verdict, "oracle_commit": "ab" * 20, "render_commit": "cd" * 20, "checks": []}), encoding="utf-8")
            return (1 if verdict == "FAIL" else 0), "  PASS  render service  ok\n  VERDICT: %s" % verdict.upper()
        return fake_call

    def live_preflight(self, call):
        with mock.patch.object(full_run, "provenance_call", side_effect=call) as pc, mock.patch.object(full_run.connect_mod, "check_lanes", return_value=[]), \
                mock.patch.object(run_pilot, "env_report", return_value=[]), mock.patch.object(full_run, "load_run_env", return_value={"BENCHMARK_ORACLE_URL": "http://127.0.0.1:9", "BENCHMARK_TOKEN": "t"}), \
                mock.patch.object(full_run, "oracle_preflight", return_value={"commit": "ab" * 20, "answer_model": "m", "graph_source": "g", "graph_papers": 3}), \
                mock.patch.object(full_run, "load_keys_file", return_value=[]):
            rc, out, err = run(self.args("preflight", "--live", "--confirm-spend", "--no-langfuse", "--sheet", "off", cells="oracle:graph"), env={"PATH": os.environ.get("PATH", "")})
        return rc, out, err, pc

    def test_a_dry_preflight_never_starts_the_tool_and_says_so(self):
        with mock.patch.object(full_run, "provenance_call", side_effect=AssertionError("started in a dry run")):
            rc, out, err = run(self.args("preflight", cells="oracle:graph"))
        self.assertIn("the provenance proof of the MeatCODE cells is not run", out)

    def test_a_live_preflight_runs_the_proof_into_the_run_folder_and_prints_its_lines(self):
        rc, out, err, pc = self.live_preflight(self.proof_file("pass"))
        self.assertEqual(rc, 0, out)
        pc.assert_called_once()
        self.assertEqual(Path(pc.call_args[0][0]).name, "oracle_provenance.json")
        self.assertEqual(Path(pc.call_args[0][0]).parent, self.out)
        self.assertIn("provenance (start of the run)", out)
        self.assertIn("VERDICT: PASS", out)

    def test_only_a_fail_blocks_and_a_warning_or_could_not_run_goes_on_with_a_note(self):
        rc, out, err, _ = self.live_preflight(self.proof_file("FAIL"))
        self.assertEqual(rc, 2)
        self.assertIn("provenance check FAIL", out)
        rc, out, err, _ = self.live_preflight(self.proof_file("warn"))
        self.assertEqual(rc, 0, out)
        self.assertIn("the provenance proof is not clean", out)
        rc, out, err, _ = self.live_preflight(lambda f: (2, "could not run: Render CLI not signed in"))
        self.assertEqual(rc, 0, out)
        self.assertIn("Render CLI not signed in", out)
        self.assertIn("the provenance proof is not clean", out)

    def test_run_provenance_maps_exit_codes_and_a_missing_result_file(self):
        s = full_run.Setup(full_run.build_parser().parse_args(self.args("preflight", cells="oracle:graph")))
        with mock.patch.object(full_run, "provenance_call", side_effect=self.proof_file("pass")):
            self.assertEqual(full_run.run_provenance(s, "end")[0], "pass")
        self.assertTrue((self.out / "oracle_provenance_end.json").exists())
        with mock.patch.object(full_run, "provenance_call", return_value=(0, "no file written")):
            level, text = full_run.run_provenance(s, "start")
            self.assertEqual(level, "warn")
            self.assertIn("could not be read", text)
        with mock.patch.object(full_run, "provenance_call", return_value=(2, "")):
            self.assertEqual(full_run.run_provenance(s, "start")[0], "warn")

    def test_the_tool_call_survives_a_missing_tool_and_a_timeout(self):
        with mock.patch.object(full_run, "PROVENANCE_TOOL", self.d / "nope.py"):
            self.assertEqual(full_run.provenance_call(self.d / "o.json")[0], 2)
        import subprocess as sp
        with mock.patch.object(full_run.subprocess, "run", side_effect=sp.TimeoutExpired("x", 1)):
            rc, text = full_run.provenance_call(self.d / "o.json")
        self.assertEqual(rc, 2)
        self.assertIn("TimeoutExpired", text)

    def test_the_answers_stage_runs_the_proof_again_at_the_end_when_live_with_oracle_cells_and_not_otherwise(self):
        s = full_run.Setup(full_run.build_parser().parse_args(self.args("answers", "--live", "--confirm-spend", "--no-langfuse", cells="oracle:graph")))
        with mock.patch.object(full_run, "provenance_call", side_effect=self.proof_file("FAIL")) as pc, mock.patch.object(full_run.run_pilot, "main", return_value=3), \
                mock.patch.object(full_run, "load_keys_file", return_value=[]):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = full_run.stage_answers(s)
        self.assertEqual(rc, 3)                                                    # the stage's own exit code is not changed; the run check carries the FAIL
        self.assertEqual(Path(pc.call_args[0][0]).name, "oracle_provenance_end.json")
        self.assertIn("the run check will FAIL on this", buf.getvalue())
        s2 = full_run.Setup(full_run.build_parser().parse_args(self.args("answers", "--live", "--confirm-spend", "--no-langfuse", cells="sonnet-5-5:low")))
        with mock.patch.object(full_run, "provenance_call", side_effect=AssertionError("no Oracle cell")), mock.patch.object(full_run.run_pilot, "main", return_value=0), \
                mock.patch.object(full_run, "load_keys_file", return_value=[]), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(full_run.stage_answers(s2), 0)
        s3 = full_run.Setup(full_run.build_parser().parse_args(self.args("answers", cells="oracle:graph")))              # dry
        with mock.patch.object(full_run, "provenance_call", side_effect=AssertionError("dry")), mock.patch.object(full_run.run_pilot, "main", return_value=0), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(full_run.stage_answers(s3), 0)


class ThreePassPlanTests(Case):
    """D51 item 9 and D52: the plan's three-pass lines, the judge time from the latest recorded latency, the Google quota line, the marked-scores line."""
    CARBON_L, CARBON_H = "models:google:gemini-4-carbon:low", "models:google:gemini-4-carbon:high"
    HYDRO_L, HYDRO_H = "models:google:gemini-4-hydrogen:low", "models:google:gemini-4-hydrogen:high"
    SONNET = "models:anthropic:claude-sonnet-5-5:low"

    def report(self, cells, *, judge=None, host=None, host_check=None, name="smoke_report.json"):
        path = self.d / name
        stages = {}
        if host is not None:
            stages["recipes"] = {"data": {"judge_host": host}}
        if host_check is not None:
            stages["judge"] = {"data": {"host_check": host_check}}
        data = {"mode": "live", "cells": [{"cell": c, "facts": f} for c, f in cells], "stages": stages}
        if judge is not None:
            data["projection"] = {"judge": judge}
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def plan(self, path, *extra, cells=None):
        argv = ["plan", "--latency-from", str(path), "--manifest", "", *extra]
        if cells:
            argv += ["--cells", cells]
        return run(argv)

    def test_the_default_grid_is_answers_x_45_calls_at_the_assumed_55_seconds_and_32_workers(self):      # D57, D60, D94: 13 cells; 195 answers and 8,775 requests with 5 questions, 273 and 12,285 with 7
        rc, out, err = run(["plan", "--manifest", "", "--latency-from", "none"])
        self.assertEqual(rc, 0, err)
        self.assertIn("THREE passes on everything (forward, reversed, seeded shuffle; D51)", out)
        answers, calls = 39 * DEFAULT_N, 39 * DEFAULT_N * 45
        fmt = full_run.lanes_mod.fmt_duration
        self.assertIn("{:,} requests ({} answers x 45 calls)".format(calls, answers), out)
        self.assertIn("32 workers", out)
        self.assertIn(fmt(calls * 55.0 / 32), out)                                             # calls x 55 s / 32 workers (the mock's measured mean call; 43 s before 22 Dec)
        self.assertIn("32 workers step down to 24, then 16 on a burst of HTTP 429", out)                # D107: the ladder, not a one-way drop
        self.assertIn("3 or more in 10 minutes and at least 3% of the requests", out)
        self.assertIn("one level at a time, never below 16", out)
        self.assertIn("climb back one level after 15 minutes without a 429", out)
        self.assertIn("about %s if the host never pushes back" % fmt(calls * 55.0 / 32), out)    # the best case: 32 all the way
        self.assertIn("about %s if it stays at 16 for the whole stage" % fmt(calls * 55.0 / 16), out)       # calls x 55 s / 16 workers: the worst case
        self.assertNotIn("drop to 16 for the rest of the stage", out)
        self.assertIn("assumed 55 s a call", out)
        self.assertIn("the mock rehearsal", out)                                              # where the figure comes from, and that the rehearsal took 1.9 x the formula
        self.assertIn("1.9 times", out)
        self.assertIn("judge spend cap $18.00", out)

    def test_the_plan_says_that_qn_b5_and_st_s5_are_left_out_by_design_and_does_not_when_there_are_no_references(self):      # D108
        rc, out, _ = run(self.args("plan"))
        self.assertEqual(rc, 0, out)
        line = next(l for l in out.splitlines() if "left out of the index by design (D108)" in l)
        self.assertIn("QN-B5 (conditions reported) and ST-S5 (the user's vocabulary)", line)
        self.assertIn("pool is built without pooled conditions", line)
        self.assertIn("persona flags without terms", line)
        self.assertIn("weights table and its hash do not change", line)
        self.assertIn("QN-S1 and QL-B5 do not move", line)
        rc, out, _ = run(self.args("plan", "--no-references"))
        self.assertNotIn("D108", out)

    def test_the_judge_time_reads_the_latest_recorded_judge_latency(self):
        path = self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})], host={"latency_s_mean": 20.0})
        rc, out, _ = run(self.args("plan", "--latency-from", str(path), "--workers", "10"))
        self.assertIn("the latest live smoke test: 20 s a call", out)
        self.assertNotIn("assumed 55 s", out)
        calls = full_run.judge_calls_per_answer(True) * 2 * 2 * 2                              # 2 cells x 2 questions x 2 repetitions
        self.assertIn("about %s (the latest live smoke test" % full_run.lanes_mod.fmt_duration(calls * 20.0 / 10), out)
        self.assertEqual(full_run.load_measured(str(path)).judge_call_s, 20.0)
        self.assertEqual(full_run.load_measured(str(self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})], name="b.json"))).judge_call_s, 0.0)    # a report without it: assumed

    def host_with(self, parallel):
        base = {"pinned": "m", "model_returned": "m", "model_returned_is_pinned": True, "effort": "high", "effort_honoured": True, "strict_json_ok": True,
                "latency_s_mean": 1.6, "http_429": 0}
        if parallel is not None:
            base["parallel"] = parallel
        return base

    def test_the_plan_runs_the_judge_at_32_with_the_fall_back_and_prints_the_32_call_test_with_its_limit(self):           # D57 (Lior)
        clean = {"workers": 32, "calls": 32, "ok": 32, "not_ok": 0, "http_429": 0, "latency_s_mean": 2.5, "wall_s": 5.0, "clean": True}
        path = self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})], host={"latency_s_mean": 40.0}, host_check=self.host_with(clean))
        rc, out, _ = run(self.args("plan", "--latency-from", str(path)))
        self.assertEqual(rc, 0, out)
        line = next(l for l in out.splitlines() if "judge calls at once in the latest live smoke test" in l)
        self.assertIn("32 of 32 ok, 0 HTTP 429", line)
        self.assertIn("tiny prompts, so this shows no limit at 32, not how the host behaves under real 40 s calls", line)
        self.assertNotIn("NOT clean", line)
        self.assertIn("32 workers", next(l for l in out.splitlines() if "judge stage: THREE passes" in l))
        self.assertEqual(full_run.build_parser().parse_args(self.args("plan")).workers, 32)
        self.assertIn("step down to 24, then 16", out)
        out20 = run(self.args("plan", "--latency-from", str(path), "--workers", "20"))[1]
        self.assertIn("20 workers step down to 16 on a burst", out20)                           # a shorter ladder says its own levels
        out16 = run(self.args("plan", "--latency-from", str(path), "--workers", "16"))[1]
        self.assertNotIn("step down", out16)                                                   # at 16 there is no lower level, so the line is not printed
        self.assertIn("16 workers", next(l for l in out16.splitlines() if "judge stage: THREE passes" in l))

    def test_the_plan_says_so_when_the_32_call_test_was_not_clean_or_not_run(self):
        bad = {"workers": 32, "calls": 32, "ok": 30, "not_ok": 2, "http_429": 9, "latency_s_mean": 9.0, "wall_s": 40.0, "clean": False}
        out = run(self.args("plan", "--latency-from", str(self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})], host_check=self.host_with(bad), name="b.json"))))[1]
        line = next(l for l in out.splitlines() if "judge calls at once in the latest live smoke test" in l)
        self.assertIn("30 of 32 ok, 9 HTTP 429", line)
        self.assertIn("NOT clean", line)
        out = run(self.args("plan", "--latency-from", str(self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})], host_check=self.host_with(None), name="c.json"))))[1]
        self.assertIn("32 judge calls at once: not tested yet", out)

    def test_the_preflight_prints_the_32_call_result_or_a_note(self):
        clean = {"workers": 32, "calls": 32, "ok": 32, "not_ok": 0, "http_429": 0, "latency_s_mean": 2.5, "wall_s": 5.0, "clean": True}
        out = run(self.args("preflight", "--latency-from", str(self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})], host_check=self.host_with(clean), name="d.json"))))[1]
        self.assertIn("judge host with 32 calls at once (latest live smoke test): 32 of 32 ok · 0 HTTP 429", out)
        out = run(self.args("preflight", "--latency-from", str(self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})], host_check=self.host_with(None), name="e.json"))))[1]
        self.assertIn("no 32-calls-at-once test of the judge host", out)

    def test_a_low_judge_cap_is_flagged_and_a_high_one_is_not(self):
        out = self.plan(self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})]), "--max-cost", "0.01")[1]
        self.assertIn("BELOW 1.25 x the estimate", out)
        out = self.plan(self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})], name="c.json"), "--max-cost", "500")[1]
        self.assertNotIn("BELOW", out)

    def test_marks_are_explained_in_the_plan(self):
        out = self.plan(self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})]))[1]
        self.assertIn("fewer than three ok passes keeps the mean of the passes it has and is MARKED (single_pass / two_pass)", out)
        self.assertIn("asked once more with a larger budget", out)
        self.assertIn("is asked ONCE more at the end of the stage", out)                 # D107 follow-up: the one re-ask of a call the host never answered

    def google_cells(self, searches):
        return [(c, {"cost_usd": 0.5, "status": "ok", "searches": n}) for c, n in zip((self.CARBON_L, self.CARBON_H, self.HYDRO_L, self.HYDRO_H), searches)]

    def test_the_google_queries_are_counted_against_the_daily_limit_and_over_is_said(self):
        cells = ",".join((self.CARBON_L, self.CARBON_H, self.HYDRO_L, self.HYDRO_H)).replace("models:google:", "")
        path = self.report(self.google_cells((56, 50, 6, 44)))
        rc, out, err = run(["plan", "--manifest", "", "--cells", cells, "--latency-from", str(path), "--repetitions", "3"])
        self.assertEqual(rc, 0, err)
        a = DEFAULT_N * 3                                                              # answers a cell: 15 with 5 questions (840 + 750 + 90 + 660 = 2,340 queries), 21 with 7
        total = (56 + 50 + 6 + 44) * a
        fit = round(1500.0 / total, 2)
        self.assertIn("about {:,} queries".format(total), out)
        self.assertIn("carbon:low {:,}".format(56 * a), out)
        self.assertIn("default limit 1,500 a day per project: OVER", out)
        self.assertIn("only about %d%% of them fit in one day" % round(fit * 100), out)
        self.assertIn("5,000 free search requests a month, then $14 per 1,000", out)
        g = full_run.google_quota(full_run.Setup(full_run.build_parser().parse_args(["plan", "--manifest", "", "--cells", cells, "--latency-from", str(path)])).cells, DEFAULT_N, 3,
                                  full_run.load_measured(str(path)))
        self.assertEqual((g["queries"], g["over"], g["share_that_fits_in_a_day"]), (total, True, fit))

    def test_a_small_google_load_is_within_and_an_unmeasured_cell_is_listed_not_guessed(self):
        path = self.report(self.google_cells((5, 5, 5, 5)))
        cells = ",".join((self.CARBON_L, self.HYDRO_H)).replace("models:google:", "")
        out = run(["plan", "--manifest", "", "--cells", cells, "--latency-from", str(path)])[1]
        self.assertIn("default limit 1,500 a day per project: within", out)
        self.assertNotIn("OVER (only", out)
        cells = "gemini-4-carbon:low,gemini-4-hydrogen:low"
        part = self.report([(self.CARBON_L, {"cost_usd": 0.5, "status": "ok", "searches": 56})], name="p.json")
        out = run(["plan", "--manifest", "", "--cells", cells, "--latency-from", str(part)])[1]
        self.assertIn("not measured: %s" % self.HYDRO_L, out)
        self.assertNotIn("Google Search grounding", run(["plan", "--manifest", "", "--cells", "sonnet-5-5:low", "--latency-from", "none"])[1])     # no Gemini cell: no line

    def test_a_failed_google_cell_adds_no_queries(self):
        path = self.report([(self.CARBON_L, {"cost_usd": 0.0, "status": "failed", "searches": 56})])
        self.assertEqual(full_run.load_measured(str(path)).google_searches, {})

    # ------------------------------------------------------------------------------------------------ the host check in the preflight
    def host_check(self, **kw):
        base = {"pinned": "deepseek-ai/DeepSeek-V4.1-Flash-1214", "model_returned": "deepseek-ai/DeepSeek-V4.1-Flash-1214", "model_returned_is_pinned": True,
                "effort": "high", "effort_honoured": True, "strict_json_ok": True, "latency_s_mean": 41.0, "http_429": 0, "fallback_host": "none"}
        return {**base, **kw}

    def test_the_preflight_shows_the_judge_host_check_of_the_latest_smoke_test(self):
        path = self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})], host_check=self.host_check())
        rc, out, err = run(["preflight", "--latency-from", str(path)], env={"PATH": os.environ.get("PATH", "")})
        self.assertEqual(rc, 0, err)
        self.assertIn("judge host (latest live smoke test): model returned deepseek-ai/DeepSeek-V4.1-Flash-1214 (pinned deepseek-ai/DeepSeek-V4.1-Flash-1214)", out)
        self.assertIn("effort high honoured · strict JSON ok · 41.0 s a call · 0 HTTP 429 · no fallback host", out)

    def test_a_host_that_answered_with_another_model_is_a_problem_and_blocks_a_live_run(self):
        path = self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})], host_check=self.host_check(model_returned="some/other-model", model_returned_is_pinned=False))
        rc, out, err = run(["preflight", "--latency-from", str(path)], env={"PATH": os.environ.get("PATH", "")})
        self.assertEqual(rc, 0)                                                              # a dry run reports it and does not block
        self.assertIn("another model than the pinned one", out)
        self.assertIn("WARN", out)

    def test_no_host_check_in_the_smoke_report_is_a_note_not_a_failure(self):
        path = self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})])
        rc, out, _ = run(["preflight", "--latency-from", str(path)], env={"PATH": os.environ.get("PATH", "")})
        self.assertEqual(rc, 0)
        self.assertIn("no judge host check yet", out)


class JudgeCompareStageTests(Case):
    def test_the_stage_runs_the_probes_for_each_model_on_the_same_answers_and_prints_one_table(self):
        out_dir = self.out
        out_dir.mkdir(parents=True, exist_ok=True)
        rows = []
        for i in range(3):
            rows.append({"run_id": "r", "trace_id": "t%d" % i, "cell_id": "cell:%d" % i, "question_id": "sample-q1", "repetition": 1, "status": "ok",
                         "answer_text": "We read this as: aroma.\n\nThiols form from cysteine at 140 °C [1]. Heat matters [1]. Next step: test one precursor.", "sources": [{"url": "https://example.org/a", "title": "T"}], "settings": {}})
        (out_dir / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        rc, out, err = run(self.args("judge-compare", "--probe-n", "3", "--probe-bias-recipes", "ST-S4"))
        self.assertEqual(rc, 0, err + out)
        self.assertIn("deepseek-ai/DeepSeek-V4-Pro-0813", out)
        self.assertIn("the two judges side by side", out)
        self.assertIn("planted defects: catch rate", out)
        self.assertTrue((out_dir / "probes" / "probes.json").is_file())
        self.assertTrue((out_dir / "probes-deepseek-v4-pro-0813" / "probes.json").is_file())
        self.assertTrue((out_dir / "probes_compare.json").is_file())
        self.assertNotRegex(out.lower(), r"winner|recommend")

    def test_two_models_are_needed_and_they_must_differ(self):
        for bad in ("only/one", "a/b,a/b", ""):
            rc, out, err = run(self.args("judge-compare", "--compare-models", bad))
            self.assertEqual(rc, 2, bad)
            self.assertIn("two different judge models", err)

    def test_the_defaults_are_the_pinned_flash_checkpoint_and_pro(self):
        self.assertEqual(full_run.DEFAULT_COMPARE_MODELS.split(",")[0], full_run.judge_mod.DEFAULT_MODEL)
        self.assertEqual(full_run.DEFAULT_COMPARE_MODELS.split(",")[1], "deepseek-ai/DeepSeek-V4-Pro-0813")
        self.assertIn("judge-compare", full_run.STAGES)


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


class FrozenTermsTests(Case):
    """D73: the classic cells' keyword terms may be frozen into the run folder before the run; the plan and the preflight say so and price the condenser at 0."""
    def freeze_manifest(self, **over):
        from benchmark import condenser
        d = self.out / condenser.CACHE_SUBDIR
        d.mkdir(parents=True, exist_ok=True)
        m = {"schema": 1, "frozen": True, "frozen_from": "draft 3", "filter_sha256": condenser.filter_sha256(), "questions": ["sample-q1", "sample-q2"],
             "selection": "selected by retrieval counts and titles before the run, no answer read",
             "selection_history": {"gate": 60.0, "steps": [{"step": "draft 1", "rows": {"sample-q1": [0, 3], "sample-q2": [2, 5]}}]}}
        m.update(over)
        (d / condenser.FROZEN_MANIFEST).write_text(json.dumps(m), encoding="utf-8")

    def test_a_frozen_run_folder_costs_nothing_in_the_condenser_and_the_plan_says_so_with_the_history_as_counts(self):
        s = full_run.Setup(full_run.build_parser().parse_args(self.args("plan")))
        self.assertGreater(full_run.estimates(s.cells, 2, 2, s.judge_model)["condenser_usd"], 0)
        frozen = full_run.estimates(s.cells, 2, 2, s.judge_model, condenser_frozen=True)
        self.assertEqual((frozen["condenser_usd"], frozen["condenser_frozen"]), (0.0, True))
        self.assertAlmostEqual(frozen["total_usd"], frozen["answers_usd"] + frozen["judge_usd"], delta=0.02)
        self.assertFalse(full_run.estimates([c for c in s.cells if ":classic-" not in c.cell], 2, 2, s.judge_model, condenser_frozen=True)["condenser_frozen"])   # no classic cell: nothing to freeze
        self.freeze_manifest()
        rc, out, err = run(self.args("plan"))
        self.assertEqual(rc, 0, out)
        self.assertIn("FROZEN from draft 3", out)
        self.assertIn("No model call, condenser cost 0", out)
        self.assertIn("selection history, draft 1 (gate 60.0; rows full/partial): sample-q1 0/3, sample-q2 2/5", out)
        self.assertNotIn("NOT FROZEN", out)
        self.assertNotIn(MARKER, out + err)

    def test_a_plan_without_frozen_terms_says_so_and_a_model_only_plan_says_nothing(self):
        rc, out, err = run(self.args("plan"))
        self.assertEqual(rc, 0, out)
        self.assertIn("NOT FROZEN", out)
        rc, out, err = run(self.args("plan", cells="sonnet-5-5:low"))
        self.assertNotIn("FROZEN", out)

    def test_a_bad_frozen_manifest_fails_the_plan_and_the_preflight(self):
        self.freeze_manifest(filter_sha256="0" * 64)                            # made with another version of the question-words filter
        rc, out, err = run(self.args("plan"))
        self.assertEqual(rc, 1, out)
        self.assertIn("PROBLEM with the frozen keyword terms", out)
        rc, out, err = run(self.args("preflight"), env={"PATH": os.environ.get("PATH", "")})
        self.assertIn("FAILED  keyword terms:", out)
        self.assertIn("the frozen keyword terms of the run folder are unusable", out)

    def test_the_preflight_says_frozen_or_notes_that_a_live_run_would_make_fresh_terms(self):
        self.freeze_manifest()
        rc, out, err = run(self.args("preflight"), env={"PATH": os.environ.get("PATH", "")})
        self.assertIn("ok      keyword terms frozen from draft 3 (2 question(s); no model call, cost 0)", out)
        self.assertNotIn("NOT frozen", out)
        s0 = full_run.Setup(full_run.build_parser().parse_args(self.args("preflight")))
        free = full_run.estimates(s0.cells, 2, 2, s0.judge_model, s0.use_references, s0.measured, condenser_frozen=True)["total_usd"]
        paid = full_run.estimates(s0.cells, 2, 2, s0.judge_model, s0.use_references, s0.measured)["total_usd"]
        self.assertLess(free, paid)
        self.assertIn("= about $%.2f for 8 answers" % free, out)                  # the preflight's cost projection counts the frozen terms as free
        shutil.rmtree(self.out)
        rc, out, err = run(self.args("preflight"), env={"PATH": os.environ.get("PATH", "")})              # dry: no note (nothing would be called)
        self.assertNotIn("NOT frozen", out)
        s = full_run.Setup(full_run.build_parser().parse_args(self.args("preflight", "--live", "--confirm-spend", "--no-langfuse", "--sheet", "off")))
        self.assertTrue(s.live)
        with mock.patch.object(full_run.connect_mod, "check_lanes", return_value=[]), mock.patch.object(run_pilot, "env_report", return_value=[]), \
                mock.patch.object(full_run, "load_run_env", return_value={"BENCHMARK_ORACLE_URL": "http://127.0.0.1:9", "BENCHMARK_TOKEN": "t"}), \
                mock.patch.object(full_run, "oracle_preflight", return_value={"commit": "ab" * 20, "answer_model": "m", "graph_source": "g", "graph_papers": 3}), \
                mock.patch.object(full_run, "provenance_call", return_value=(0, "")), mock.patch.object(full_run, "load_keys_file", return_value=[]):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                full_run.stage_preflight(s)
        self.assertIn("keyword terms are NOT frozen in this run folder", buf.getvalue())


class ScoresSheetWiringTests(Case):
    """D81: the plan says (in one word, never the id) when the score stage goes to a separate sheet; a live preflight checks it before any spend."""
    MAIN, SCORES = "m" * 30, "s" * 30

    def lines(self, name, *extra, env=None):
        rc, out, err = run(self.args(*name, *extra), env=dict(env or {}, PATH=os.environ.get("PATH", "")))
        return rc, out, [l.strip() for l in out.splitlines()]

    def test_the_plan_names_a_separate_scores_sheet_without_its_id_and_says_nothing_when_there_is_none(self):
        both = {"BENCHMARK_SHEET_ID": self.MAIN, "BENCHMARK_SCORES_SHEET_ID": self.SCORES}
        rc, out, lines = self.lines(("plan",), env=both)
        mine = [l for l in lines if l.startswith("scores sheet")]
        self.assertEqual(len(mine), 1)
        self.assertIn("SEPARATE", mine[0])
        self.assertIn("ONLY the parameters, cells, models and test3 tabs go there", mine[0])                                  # D86, D91 (was: six tab types)
        self.assertIn("answers tabs (and the lane tabs) stay in the main (judge) sheet", mine[0])
        self.assertNotIn(self.SCORES, out)
        self.assertNotIn(self.MAIN, out)
        for env in ({"BENCHMARK_SHEET_ID": self.MAIN}, {}, {"BENCHMARK_SHEET_ID": self.MAIN, "BENCHMARK_SCORES_SHEET_ID": self.MAIN}):               # one sheet for everything
            self.assertFalse([l for l in self.lines(("plan",), env=env)[2] if l.startswith("scores sheet")], env)
        self.assertFalse([l for l in self.lines(("plan", "--sheet", "off"), env=both)[2] if l.startswith("scores sheet")])                              # --sheet off: no sheet at all

    def test_the_plan_reads_the_sheet_ids_from_the_keys_file_too_without_changing_the_environment_or_printing_them(self):
        self.keys.write_text("BENCHMARK_SHEET_ID=%s\nBENCHMARK_SCORES_SHEET_ID=%s\n" % (self.MAIN, self.SCORES), encoding="utf-8")
        rc, out, lines = self.lines(("plan", "--live", "--confirm-spend"))
        self.assertIn("on: a row per answer while the lanes answer", [l for l in lines if l.startswith("live sheet")][0])
        self.assertEqual(len([l for l in lines if l.startswith("scores sheet: SEPARATE")]), 1)
        line = [l for l in lines if l.startswith("scores sheet: SEPARATE")][0]                                           # D86: only parameters and cells go to the results sheet
        self.assertIn("ONLY the parameters, cells, models and test3 tabs go there", line)
        goes, stays = line.split("go there (D86, D91, D105); ")
        self.assertIn("parameters, cells, models and test3", line)
        for tab in ("scores", "by-cell", "judge-setup", "references", "judge-comparison", "answers"):
            self.assertIn(tab, stays.split("stay in the main (judge) sheet")[0], tab)
        self.assertTrue(stays.endswith("stay in the main (judge) sheet"))
        self.assertNotIn("parameters", stays)
        self.assertNotIn(self.MAIN, out)
        self.assertNotIn(self.SCORES, out)
        with mock.patch.dict(os.environ, {"PATH": os.environ.get("PATH", "")}, clear=True):                          # the plan loads the file into a copy only
            s = full_run.Setup(full_run.build_parser().parse_args(self.args("plan")))
            with contextlib.redirect_stdout(io.StringIO()):
                full_run.stage_plan(s)
            self.assertNotIn("BENCHMARK_SHEET_ID", os.environ)
            self.assertNotIn("BENCHMARK_SCORES_SHEET_ID", os.environ)

    JUDGE = "j" * 30

    def test_the_plan_names_a_separate_judge_sheet_in_words_and_says_where_the_other_tabs_stay(self):      # D103
        three = {"BENCHMARK_SHEET_ID": self.MAIN, "BENCHMARK_JUDGE_SHEET_ID": self.JUDGE, "BENCHMARK_SCORES_SHEET_ID": self.SCORES}
        rc, out, lines = self.lines(("plan",), env=three)
        judge = [l for l in lines if l.startswith("judge sheet")]
        self.assertEqual(len(judge), 1)
        self.assertIn("SEPARATE", judge[0])
        self.assertIn("ONLY the answers and lane tabs stay in the answers sheet", judge[0])
        scores = [l for l in lines if l.startswith("scores sheet")]
        self.assertEqual(len(scores), 1)
        self.assertIn("tabs stay in the judge sheet, the answers and lane tabs in the answers sheet", scores[0])
        for secret in (self.MAIN, self.JUDGE, self.SCORES):
            self.assertNotIn(secret, out)
        for env in ({"BENCHMARK_SHEET_ID": self.MAIN}, {}, {"BENCHMARK_SHEET_ID": self.MAIN, "BENCHMARK_JUDGE_SHEET_ID": self.MAIN}, {"BENCHMARK_SHEET_ID": self.MAIN, "BENCHMARK_SCORES_SHEET_ID": self.SCORES}):
            self.assertFalse([l for l in self.lines(("plan",), env=env)[2] if l.startswith("judge sheet")], env)          # one sheet, the same sheet, or no judge sheet: no line
        self.assertFalse([l for l in self.lines(("plan", "--sheet", "off"), env=three)[2] if l.startswith("judge sheet")])  # --sheet off: no sheet at all

    def test_a_dry_preflight_lists_the_judge_sheet_check_and_a_live_failure_blocks_naming_the_judge_sheet(self):      # D103
        env = {"BENCHMARK_SHEET_ID": self.MAIN, "BENCHMARK_JUDGE_SHEET_ID": self.JUDGE, "BENCHMARK_SCORES_SHEET_ID": self.SCORES}
        rc, out, lines = self.lines(("preflight",), env=env)
        self.assertTrue([l for l in lines if "lane sheet:google-judge · judge sheet:" in l], out)
        self.assertTrue([l for l in lines if "lane sheet:google-scores · scores sheet:" in l], out)
        for secret in (self.MAIN, self.JUDGE, self.SCORES):
            self.assertNotIn(secret, out)
        bad = full_run.connect_mod.LaneCheck("sheet:google-judge")
        bad.checks.append(("judge sheet", full_run.connect_mod.FAIL, "the judge sheet was not shared with the service account"))
        s = full_run.Setup(full_run.build_parser().parse_args(self.args("preflight", "--live", "--confirm-spend", "--no-langfuse", cells="sonnet-5-5:low")))
        with mock.patch.object(full_run.connect_mod, "check_lanes", return_value=[]), mock.patch.object(full_run.connect_mod, "check_sheet", return_value=None), \
                mock.patch.object(full_run.connect_mod, "check_judge_sheet", return_value=bad), mock.patch.object(full_run.connect_mod, "check_scores_sheet", return_value=None), \
                mock.patch.object(run_pilot, "env_report", return_value=[]), mock.patch.object(full_run, "load_keys_file", return_value=[]):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = full_run.stage_preflight(s)
        self.assertEqual(rc, 2)
        self.assertIn("lane sheet:google-judge · judge sheet: the judge sheet was not shared with the service account", buf.getvalue())

    def test_a_dry_preflight_lists_the_scores_sheet_check_and_a_live_failure_blocks(self):
        rc, out, lines = self.lines(("preflight",), env={"BENCHMARK_SHEET_ID": self.MAIN, "BENCHMARK_SCORES_SHEET_ID": self.SCORES})
        self.assertTrue([l for l in lines if "lane sheet:google-scores · scores sheet:" in l], out)
        self.assertNotIn(self.SCORES, out)
        bad = connect_check_fail()
        s = full_run.Setup(full_run.build_parser().parse_args(self.args("preflight", "--live", "--confirm-spend", "--no-langfuse", cells="sonnet-5-5:low")))
        self.assertTrue(s.live)
        with mock.patch.object(full_run.connect_mod, "check_lanes", return_value=[]), mock.patch.object(full_run.connect_mod, "check_sheet", return_value=None), \
                mock.patch.object(full_run.connect_mod, "check_scores_sheet", return_value=bad), mock.patch.object(run_pilot, "env_report", return_value=[]), \
                mock.patch.object(full_run, "load_keys_file", return_value=[]):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = full_run.stage_preflight(s)
        self.assertEqual(rc, 2)
        self.assertIn("lane sheet:google-scores · scores sheet: the sheet was not shared with the service account", buf.getvalue())
        self.assertIn("lane sheet:google-scores: the sheet was not shared with the service account", buf.getvalue())


def connect_check_fail():
    lc = full_run.connect_mod.LaneCheck("sheet:google-scores")
    lc.checks.append(("scores sheet", full_run.connect_mod.FAIL, "the sheet was not shared with the service account"))
    return lc


class CalibrationGridTests(Case):
    """D82: the plan says a calibration cell is not a ranked cell, and run 1's own plan says it stays 12 cells / 180 answers."""
    CAL = "calibration:deepinfra:synthetic-judge-model:high"

    def cells(self, *ids):
        from types import SimpleNamespace
        return [SimpleNamespace(cell=i) for i in ids]

    def test_without_a_calibration_cell_the_grid_line_is_the_old_one(self):
        self.assertEqual(full_run.grid_lines(self.cells("models:a:x:low", "models:b:y:low"), 5, 3, 30), ["  2 cells x 5 questions x 3 repetitions = 30 answers"])
        self.assertEqual(full_run.calibration_ids_of(self.cells("models:a:x:low")), [])

    def test_with_one_the_grid_line_counts_it_apart_and_a_second_line_explains_it(self):
        lines = full_run.grid_lines(self.cells("models:a:x:low", self.CAL), 5, 3, 30)
        self.assertEqual(lines[0], "  2 cells (1 ranked + 1 calibration, not ranked) x 5 questions x 3 repetitions = 30 answers")
        self.assertIn(self.CAL, lines[1])
        self.assertIn("self-judging", lines[1])
        self.assertIn("never ranked", lines[1])
        self.assertIn("run 1 keeps its own cells, questions and answer count", lines[1])
        self.assertEqual(full_run.calibration_ids_of(self.cells("models:a:x:low", self.CAL)), [self.CAL])

    def test_the_real_calibration_cell_spec_plans_as_one_calibration_cell_and_no_pool_can_be_built_from_it(self):
        rc, out, err = run(self.args("plan", cells="deepseek-v4.1-flash-1214:high", reps="3"))
        self.assertEqual(rc, 0, err)
        self.assertIn("1 cells (0 ranked + 1 calibration, not ranked) x 2 questions x 3 repetitions = 6 answers", out)
        self.assertIn("calibration cell: calibration:deepinfra:deepseek-v4.1-flash-1214:high.", out)
        self.assertIn("deepinfra:deepseek-v4.1-flash-1214", out)                                                   # its own lane
        self.assertNotIn("%s; the judge model's calibration cell" % full_run.calibration_mod.RUN_NOTE, out)       # that sentence is run 1's own plan

    def test_run_1s_default_plan_says_it_stays_12_cells_and_a_smaller_plan_does_not(self):
        rc, out, err = run(["plan", "--manifest", "", "--latency-from", "none", "--questions", str(self.q), "--system-file", str(self.sys), "--weights", str(self.w),
                            "--keys-file", str(self.keys), "--out", str(self.out)])                                        # the default cells = run 1's 12; the inputs are the synthetic ones
        self.assertEqual(rc, 0, err)
        self.assertIn("(%s; the judge model's calibration cell, D82, is a separate run)" % full_run.calibration_mod.RUN_NOTE, out)
        self.assertEqual(out.count("run 1 keeps its own cells, questions and answer count"), 1)
        rc, out, err = run(self.args("plan"))
        self.assertNotIn("run 1 stays 12 cells", out)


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
        self.assertTrue((self.out / "notes.md").exists())          # D43: the model's note beside the judge's notes
        self.assertTrue((self.out / "notes.jsonl").exists())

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
            run(self.args("score", "--max-cost", "5.5", "--workers", "3", "--rules", "reading_line,paraphrase_only"))       # D101: handed on only when given
            argv = sc.call_args[0][0]
            self.assertEqual((argv[argv.index("--max-cost") + 1], argv[argv.index("--workers") + 1], argv[argv.index("--rules") + 1]), ("5.5", "3", "reading_line,paraphrase_only"))
            self.assertNotIn("--live", argv)
            self.assertNotIn("--source-texts", argv)                                       # D40
            run(self.args("score", "--live", "--confirm-spend"), env={})
            self.assertIn("--live", sc.call_args[0][0])
            self.assertIn("--confirm-spend", sc.call_args[0][0])


class ScoreHandOffTests(Case):
    """D47(b) hand-off of the score stage to the live sheet's scores tab: when it happens, with what, and that it never changes the stage's result.
    (The sheet side lives in test_sheet_sync; these tests pin what `full_run` passes, so a mutation of the hand-off cannot survive this file alone.)"""

    def hand_off(self, rc, *extra, env=None):
        calls = []
        with mock.patch.object(score_run, "main", side_effect=lambda argv: calls.append("score") or rc), \
                mock.patch.object(full_run.sheet_sync, "push_scores", side_effect=lambda *a, **k: calls.append("push")) as push:
            got, out, err = run(self.args("score", *extra), env=env)
        return got, push, calls

    def test_a_finished_scoring_fills_the_scores_tab_once_as_complete(self):
        got, push, calls = self.hand_off(0)
        self.assertEqual(got, 0)
        push.assert_called_once_with("auto", live=False, run_dir=self.out, complete=True)
        self.assertEqual(calls, ["score", "push"])                                      # after the scoring, never before

    def test_scoring_stopped_by_the_spend_cap_hands_over_as_not_complete_and_keeps_its_result(self):
        got, push, _ = self.hand_off(1)
        self.assertEqual(got, 1)
        push.assert_called_once_with("auto", live=False, run_dir=self.out, complete=False)

    def test_a_failed_scoring_never_touches_the_sheet(self):
        for rc in (2, 3, 130):
            got, push, calls = self.hand_off(rc)
            self.assertEqual(got, rc)
            push.assert_not_called()
            self.assertEqual(calls, ["score"])

    def test_the_sheet_mode_and_the_live_flag_reach_the_hand_over(self):
        for mode in ("on", "off", "auto"):
            _, push, _ = self.hand_off(0, "--sheet", mode)
            self.assertEqual(push.call_args[0], (mode,))
        got, push, _ = self.hand_off(0, "--live", "--confirm-spend", env={})
        self.assertEqual(got, 0)
        push.assert_called_once_with("auto", live=True, run_dir=self.out, complete=True)

    def test_the_stage_returns_the_scoring_result_whatever_the_hand_over_returns(self):
        with mock.patch.object(score_run, "main", return_value=0), mock.patch.object(full_run.sheet_sync, "push_scores", return_value={"scores_tab": "x"}):
            self.assertEqual(run(self.args("score"))[0], 0)
        with mock.patch.object(score_run, "main", return_value=1), mock.patch.object(full_run.sheet_sync, "push_scores", return_value=2):
            self.assertEqual(run(self.args("score"))[0], 1)


class Test3HandOffTests(Case):
    """D105: the score stage computes Test 3 (offline, free, the same verdicts, another weighting) after the scoring and BEFORE the sheet hand-over, so the sheet's test3 tab
    has its file. It never changes the scores or the stage's result. (The maths lives in test_test3; these tests pin what `full_run` passes and when.)"""

    def factors_file(self, name="f.json"):
        f = self.d / name
        f.write_text(json.dumps({"version": "t", "factors": {"QN-S3": 2}}), encoding="utf-8")
        return f

    def hand_off(self, rc, *extra, compute=None):
        calls = []
        fake = mock.Mock(side_effect=(lambda *a, **k: calls.append("test3") or {"cells": {}}) if compute is None else compute)
        with mock.patch.object(score_run, "main", side_effect=lambda argv: calls.append("score") or rc), \
                mock.patch.object(full_run.sheet_sync, "push_scores", side_effect=lambda *a, **k: calls.append("push")), \
                mock.patch.object(full_run.test3_mod, "compute", fake), mock.patch.object(full_run.test3_mod, "_print_cells"):
            got, out, err = run(self.args("score", *extra))
        return got, fake, calls, out

    def test_test3_runs_after_the_scoring_and_before_the_sheet_hand_over(self):
        f = self.factors_file()
        got, fake, calls, out = self.hand_off(0, "--test3-factors", str(f))
        self.assertEqual(got, 0)
        self.assertEqual(calls, ["score", "test3", "push"])
        fake.assert_called_once()
        self.assertEqual(fake.call_args[0], (self.out,))
        kw = fake.call_args[1]
        self.assertEqual((Path(kw["weights_path"]), Path(kw["factors_path"]), Path(kw["questions_path"])), (self.w, f, self.q))
        self.assertIsNone(kw["expect_sha256"])                                       # no hash is frozen yet: none is passed unless asked
        self.assertIn("Test 3 (evidence profile), computed offline", out)

    def test_the_frozen_hash_is_handed_on_when_given(self):
        f = self.factors_file()
        _, fake, _, _ = self.hand_off(0, "--test3-factors", str(f), "--test3-expect-sha256", "ab" * 32)
        self.assertEqual(fake.call_args[1]["expect_sha256"], "ab" * 32)

    def test_a_scoring_stopped_by_the_spend_cap_still_gets_its_test3(self):
        f = self.factors_file()
        got, fake, calls, _ = self.hand_off(1, "--test3-factors", str(f))
        self.assertEqual(got, 1)
        self.assertEqual(calls, ["score", "test3", "push"])

    def test_a_failed_scoring_computes_no_test3(self):
        f = self.factors_file()
        for rc in (2, 3, 130):
            got, fake, calls, _ = self.hand_off(rc, "--test3-factors", str(f))
            self.assertEqual(got, rc)
            fake.assert_not_called()
            self.assertEqual(calls, ["score"])

    def test_no_factors_file_given_means_test3_is_off_and_silent(self):
        got, fake, calls, out = self.hand_off(0)
        self.assertEqual(got, 0)
        fake.assert_not_called()
        self.assertEqual(calls, ["score", "push"])
        self.assertNotIn("Test 3 (evidence profile) NOT computed", out)

    def test_a_missing_factors_file_is_skipped_in_words_and_changes_nothing(self):
        got, fake, calls, out = self.hand_off(0, "--test3-factors", str(self.d / "nope.json"))
        self.assertEqual(got, 0)
        fake.assert_not_called()
        self.assertEqual(calls, ["score", "push"])
        self.assertIn("Test 3 (evidence profile) skipped", out)
        self.assertIn("The scores above are unchanged", out)

    def test_a_test3_error_is_said_once_in_words_and_never_changes_the_result_or_the_sheet_hand_over(self):
        f = self.factors_file()

        def boom(*a, **k):
            raise full_run.test3_mod.Test3Error("The factors file is not the frozen one.")
        got, _, calls, out = self.hand_off(0, "--test3-factors", str(f), compute=boom)
        self.assertEqual(got, 0)
        self.assertEqual(calls, ["score", "push"])                                      # Test 3 failed, the hand-over still happened
        self.assertEqual(out.count("Test 3 (evidence profile) NOT computed"), 1)
        self.assertIn("The factors file is not the frozen one.", out)
        self.assertIn("The scores above are unchanged", out)

    def test_an_unexpected_failure_of_test3_does_not_stop_the_stage(self):
        f = self.factors_file()
        pushes = []
        with mock.patch.object(score_run, "main", return_value=0), mock.patch.object(full_run.sheet_sync, "push_scores", side_effect=lambda *a, **k: pushes.append(1)), \
                mock.patch.object(full_run.test3_mod, "compute", side_effect=RuntimeError("synthetic")):
            got, out, _ = run(self.args("score", "--test3-factors", str(f)))
        self.assertEqual(got, 0)
        self.assertEqual(pushes, [1])
        self.assertIn("NOT computed: synthetic", out)

    def test_the_plan_names_test3_with_the_factors_hash_and_says_it_is_not_frozen(self):
        f = self.factors_file()
        rc, out, _ = run(self.args("plan", "--test3-factors", str(f)))
        self.assertEqual(rc, 0)
        line = [l for l in out.splitlines() if "Test 3 (evidence profile)" in l]
        self.assertEqual(len(line), 1)
        self.assertIn("offline view of the same verdicts", line[0])
        self.assertIn("own tab on the results sheet", line[0])
        self.assertIn(full_run.test3_mod.sha256_of(f)[:12], line[0])
        self.assertIn("hash not frozen yet", line[0])

    def test_the_plan_checks_the_frozen_hash_against_the_file(self):
        f = self.factors_file()
        good = full_run.test3_mod.sha256_of(f)
        _, out, _ = run(self.args("plan", "--test3-factors", str(f), "--test3-expect-sha256", good))
        self.assertIn("must equal the frozen hash %s: yes" % good[:12], out)
        _, out, _ = run(self.args("plan", "--test3-factors", str(f), "--test3-expect-sha256", "cd" * 32))
        self.assertIn("NO, it will be refused", out)

    def test_the_plan_says_when_test3_is_off_or_its_file_is_missing(self):
        _, out, _ = run(self.args("plan"))
        self.assertIn("Test 3 (evidence profile): OFF", out)
        _, out, _ = run(self.args("plan", "--test3-factors", str(self.d / "nope.json")))
        self.assertIn("Test 3 (evidence profile): SKIPPED, the factors file is not there", out)

    def test_the_default_factors_file_is_the_private_v01_file_when_it_exists(self):
        self.assertEqual(full_run.DEFAULT_TEST3_FACTORS.name, "test3_factors_v0.1.json")
        self.assertEqual(full_run.DEFAULT_TEST3_FACTORS.parent, full_run.PRIVATE / "parameters")
        ns = full_run.build_parser().parse_args(["plan"])
        self.assertEqual(ns.test3_factors, str(full_run.DEFAULT_TEST3_FACTORS) if full_run.DEFAULT_TEST3_FACTORS.is_file() else "")
        self.assertIsNone(ns.test3_expect_sha256)                                     # D105: no default hash; frozen only after the mock

    def test_a_dry_all_run_writes_the_real_test3_file_and_prints_its_table(self):
        f = self.factors_file()
        rc, out, err = run(self.args("all", "--test3-factors", str(f)))
        self.assertEqual(rc, 0, out + err)
        self.assertNotIn("NOT computed", out)
        self.assertTrue((self.out / "test3" / "test3.json").is_file())
        self.assertIn("Test 3", out)


class JudgeTimingFromARunTests(Case):
    """22 Dec (the mock rehearsal): the plan's judge time reads the judge's REAL speed from the newest scored LIVE run folder, before the smoke test's figure
    (which came from tiny prompts: 19 s a call against 55 s in a real run). Numbers only."""

    def run_folder(self, name, *, mode="live", workers=4, n=6, lat=10.0, gap=5.0, mtime=None, results=True, setup=True):
        folder = self.d / "runs" / name / "scoring"
        folder.mkdir(parents=True)
        rows = [{"started_at": "2026-12-22T10:%02d:%02d+00:00" % (i * gap // 60, i * gap % 60), "latency_s": lat, "status": "ok"} for i in range(n)]
        (folder / "judge.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        if results:
            (folder / "results.json").write_text(json.dumps({"mode": mode}), encoding="utf-8")
        if setup:
            (folder / "judge_setup.json").write_text(json.dumps({"workers": workers}), encoding="utf-8")
        if mtime is not None:
            os.utime(folder / "judge.jsonl", (mtime, mtime))
        return folder

    def timing(self, **kw):
        with mock.patch.object(full_run, "RUN_JUDGE_MIN_CALLS", 5):
            return full_run.latest_run_judge_timing(self.d / "runs")

    def test_it_reports_the_mean_call_the_wall_time_and_how_far_the_wall_time_is_from_the_formula(self):
        self.run_folder("r1", n=6, lat=10.0, gap=5.0, workers=4)
        t = self.timing()
        self.assertEqual((t["run"], t["calls"], t["mean_s"], t["workers"]), ("r1", 6, 10.0, 4))
        self.assertEqual(t["wall_s"], 35)                                      # first start 0 s, last start 25 s + its 10 s
        self.assertAlmostEqual(t["ratio"], round(35 / (6 * 10.0 / 4), 2))     # 35 s against calls x mean / workers = 15 s

    def test_only_a_live_run_with_enough_calls_and_its_setup_counts(self):
        self.run_folder("dry", mode="dry")
        self.run_folder("few", n=3)
        self.run_folder("nosetup", setup=False)
        self.run_folder("noresults", results=False)
        self.assertEqual(self.timing(), {})
        self.assertEqual(full_run.latest_run_judge_timing(self.d / "no_such_folder"), {})

    def test_the_newest_qualifying_run_wins_and_a_broken_folder_is_skipped(self):
        self.run_folder("old", lat=20.0, mtime=1_000_000)
        self.run_folder("new", lat=30.0, mtime=2_000_000)
        self.assertEqual((self.timing()["run"], self.timing()["mean_s"]), ("new", 30.0))
        broken = self.run_folder("broken", mtime=3_000_000)
        (broken / "judge.jsonl").write_text("{not json\n" * 6, encoding="utf-8")
        self.assertEqual(self.timing()["run"], "new")                          # skipped, not a crash

    def test_the_plan_prefers_the_real_run_then_the_smoke_figure_then_the_assumed_one(self):
        t = {"run": "bm-x", "calls": 1293, "mean_s": 55.0, "wall_s": 4140, "workers": 32, "ratio": 1.84}
        secs, why = full_run.judge_call_seconds(full_run.Measured(judge_call_s=19.0, judge_run=t))
        self.assertEqual(secs, 55.0)
        self.assertIn("the real judge calls of the run bm-x: 55 s a call over 1,293 calls", why)
        self.assertIn("1 h 09 min", why)
        self.assertIn("1.84 times its calls x seconds / 32 workers", why)
        secs, why = full_run.judge_call_seconds(full_run.Measured(judge_call_s=19.0))
        self.assertEqual((secs, why), (19.0, "the latest live smoke test: 19 s a call"))
        secs, why = full_run.judge_call_seconds(full_run.Measured())
        self.assertEqual(secs, full_run.JUDGE_ASSUMED_CALL_S)
        self.assertIn("assumed 55 s a call", why)

    def test_only_the_auto_setting_reads_run_folders(self):
        with mock.patch.object(full_run, "latest_run_judge_timing", return_value={"run": "x", "mean_s": 1.0}) as f:
            self.assertEqual(full_run.load_measured("none").judge_run, {})
            f.assert_not_called()


class MeasuredCostTests(Case):
    """D50: the plan counts a cell the smoke test priced at its real cost, the others at assumed sizes, and says which."""
    SONNET, ORACLE = "models:anthropic:claude-sonnet-5-5:low", "meatcode:meatcode:classic-partial:high"

    def report(self, cells, judge=None, mode="live", name="smoke_report.json"):
        path = self.d / name
        data = {"mode": mode, "cells": [{"cell": c, "facts": f} for c, f in cells]}
        if judge is not None:
            data["projection"] = {"judge": judge}
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def setup_for(self, path, *extra):
        return full_run.Setup(full_run.build_parser().parse_args(self.args("plan", "--latency-from", str(path), *extra)))

    def test_a_priced_cell_is_counted_at_its_real_cost_times_the_answers_and_the_other_at_assumed_sizes(self):
        s = self.setup_for(self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok", "latency_s": 9.0})]))
        est = full_run.estimates(s.cells, 2, 3, s.judge_model, measured=s.measured)
        self.assertAlmostEqual(est["by_cell_usd"][self.SONNET], 0.5 * 6)
        assumed = run_pilot.estimate(s.cells[1]) * 6
        self.assertAlmostEqual(est["by_cell_usd"][self.ORACLE], round(assumed, 2), places=2)
        self.assertEqual((est["measured_cells"], est["assumed_cells"]), ([self.SONNET], [self.ORACLE]))
        self.assertIn("measured by the smoke test", est["cost_source"])
        plain = full_run.estimates(s.cells, 2, 3, s.judge_model)
        self.assertEqual((plain["measured_cells"], plain["cost_source"]), ([], "assumed (no measurement)"))
        self.assertNotAlmostEqual(plain["by_cell_usd"][self.SONNET], est["by_cell_usd"][self.SONNET], places=2)

    def test_a_failed_or_free_or_unpriced_cell_stays_on_the_assumed_sizes(self):
        path = self.report([(self.SONNET, {"cost_usd": 0.0, "status": "failed"}), (self.ORACLE, {"cost_usd": 3.0, "status": "failed"})])
        s = self.setup_for(path)
        self.assertEqual(s.measured.cells, {})
        est = full_run.estimates(s.cells, 1, 1, s.judge_model, measured=s.measured)
        self.assertEqual(est["measured_cells"], [])
        self.assertAlmostEqual(est["by_cell_usd"][self.SONNET], round(run_pilot.estimate(s.cells[0]), 2), places=2)
        self.assertEqual(full_run.load_measured(str(self.report([(self.SONNET, {"cost_usd": True, "status": "ok"})], name="b.json"))).cells, {})

    def test_the_judge_cost_comes_from_the_real_price_of_one_call_and_scales_with_the_calls_per_answer(self):
        path = self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok"})], judge={"judge_usd_one_answer": 0.044, "judge_calls_one_answer": 22})
        s = self.setup_for(path)
        self.assertEqual((s.measured.judge_usd_per_answer, s.measured.judge_calls), (0.044, 22))
        est = full_run.estimates(s.cells, 2, 2, s.judge_model, measured=s.measured)
        self.assertEqual(est["judge_cost_source"], "measured")
        self.assertAlmostEqual(est["judge_usd_per_answer_assumed"], 34 * 0.044 / 22, places=4)         # the keyless core asks 34 calls an answer (three passes, D51)
        with_refs = full_run.estimates(s.cells, 2, 2, s.judge_model, references=True, measured=s.measured)
        self.assertAlmostEqual(with_refs["judge_usd_per_answer_assumed"], 45 * 0.044 / 22, places=4)
        self.assertAlmostEqual(with_refs["references_usd"], full_run.REFERENCES_ASSUMED_CALLS_PER_QUESTION * 2 * 0.044 / 22, delta=0.006)
        self.assertEqual(full_run.estimates(s.cells, 2, 2, s.judge_model)["judge_cost_source"], "assumed")

    def test_the_answers_cap_follows_the_real_cost(self):
        s = full_run.Setup(full_run.build_parser().parse_args(self.args("answers", "--live", "--confirm-spend", "--latency-from",
                                                                         str(self.report([(self.SONNET, {"cost_usd": 4.0, "status": "ok"})])))))
        est = full_run.estimates(s.cells, len(s.questions), 2, s.judge_model, measured=s.measured)["answers_usd"]
        self.assertAlmostEqual(full_run.answers_cap(s), round(1.5 * est, 2))
        self.assertGreater(full_run.answers_cap(s), 1.5 * 4.0 * len(s.questions) * 2 - 0.01)       # at least 1.5 x what the priced cell alone will cost

    def test_the_plan_says_where_each_figure_comes_from_and_prints_the_cap(self):
        path = self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok", "latency_s": 9.0})], judge={"judge_usd_one_answer": 0.03, "judge_calls_one_answer": 22})
        rc, out, _ = run(self.args("plan", "--latency-from", str(path)))
        self.assertEqual(rc, 0)
        self.assertIn("%s" % self.SONNET, out)
        self.assertIn("(the smoke test's real cost)", out)
        self.assertIn("(assumed sizes)", out)
        self.assertIn("1 of 2 cells at a real cost, 1 on assumed sizes (classic-partial:high)", out)
        self.assertIn("the smoke test's real cost per judge call x 45 calls an answer", out)      # references are on by default: 34 + 11 calls (three passes)
        self.assertIn("answers spend cap if live: $", out)
        rc, out, _ = run(self.args("plan", "--latency-from", "none", "--answers-max-cost", "9.5"))
        self.assertIn("answers spend cap if live: $9.50 (set by --answers-max-cost)", out)
        self.assertIn("0 of 2 cells at a real cost, 2 on assumed sizes", out)

    GEMINI = "models:google:gemini-4-carbon:high"

    def test_a_cut_off_smoke_answer_still_counts_for_cost_time_and_queries_and_the_plan_says_lower_bound(self):         # D55 (advisory): the plan priced it as assumed and left its queries out
        path = self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok", "latency_s": 9.0, "searches": 0}),
                            (self.GEMINI, {"cost_usd": 1.4, "status": "truncated", "latency_s": 360.0, "searches": 66})])
        m = full_run.load_measured(str(path))
        self.assertEqual((m.cells[self.GEMINI], m.truncated_cells, m.google_searches[self.GEMINI]), (1.4, [self.GEMINI], 66))
        rc, out, _ = run(self.args("plan", "--cells", "sonnet-5-5:low,gemini-4-carbon:high", "--latency-from", str(path)))
        self.assertEqual(rc, 0, out)
        self.assertIn("the smoke test's real cost, but its answer was CUT OFF: a lower bound", out)
        self.assertIn("2 of 2 cells at a real cost, 0 on assumed sizes", out)
        self.assertIn("LOWER BOUNDS): gemini-4-carbon:high", out)
        self.assertNotIn("not measured", out)
        est = full_run.estimates(full_run.Setup(full_run.build_parser().parse_args(self.args("plan", "--cells", "sonnet-5-5:low,gemini-4-carbon:high", "--latency-from", str(path)))).cells,
                                 1, 15, "deepseek-ai/DeepSeek-V4.1-Flash-1214", measured=m)
        self.assertAlmostEqual(est["by_cell_usd"][self.GEMINI], 1.4 * 15)
        self.assertEqual(est["google"]["queries"], 66 * 15)

    def test_the_plan_prints_the_worst_case_of_the_one_re_ask_of_a_cut_off_cell(self):                                   # D56 (advisory's suggestion), per question lane since D57
        path = self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok", "latency_s": 9.0}),
                            (self.GEMINI, {"cost_usd": 1.4, "status": "truncated", "latency_s": 360.0, "searches": 66})])
        rc, out, _ = run(self.args("plan", "--cells", "sonnet-5-5:low,gemini-4-carbon:high", "--latency-from", str(path), "--time-limit-min", "5"))
        self.assertEqual(rc, 0, out)
        line = next(l for l in out.splitlines() if "worst case if every answer of gemini-4-carbon:high" in l)
        self.assertIn("asked once more", line)
        self.assertIn("up to about +$", line)
        self.assertIn("OVER: that lane would need splitting further, or a longer window", line)
        self.assertIn("Google queries", line)
        # D57: the high cell has one lane per question (two questions in this fixture, two repetitions each): a lane holds 2 answers of 360 s, 12 min, 24 min with its re-asks
        self.assertIn("(2 lanes, the longest 24 min with its re-asks)", line)
        self.assertIn("+24 min of lane time in all", line)                       # 4 answers x 360 s, spread over the two lanes
        self.assertIn("google:gemini-4-carbon:high:%s  " % self.questions_ids()[0], out)
        self.assertIn("so the answers stage would take about 24 min against the 5 min limit", line)
        rc, out, _ = run(self.args("plan", "--cells", "sonnet-5-5:low,gemini-4-carbon:high", "--latency-from", str(path)))
        line = next(l for l in out.splitlines() if "worst case if every answer of gemini-4-carbon:high" in l)
        self.assertIn("against the 120 min limit (within)", line)               # the whole point of the split: one lane of 4 answers would need 48 min here, five questions' lanes hold the window
        rc, out, _ = run(self.args("plan", "--cells", "sonnet-5-5:low", "--latency-from", str(self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok", "latency_s": 9.0})], name="x.json"))))
        self.assertNotIn("worst case if every answer", out)

    def questions_ids(self):
        return [json.loads(l)["id"] for l in Path(self.q).read_text(encoding="utf-8").splitlines() if l.strip()]

    def test_a_failed_smoke_answer_is_still_not_counted(self):
        path = self.report([(self.GEMINI, {"cost_usd": 1.4, "status": "failed", "searches": 66})])
        m = full_run.load_measured(str(path))
        self.assertEqual((m.cells, m.truncated_cells, m.google_searches), ({}, [], {}))

    def test_the_smoke_runs_folder_is_accepted_and_a_missing_file_is_explained(self):                                  # D55 (advisory): IsADirectoryError
        self.report([(self.SONNET, {"cost_usd": 0.5, "status": "ok", "latency_s": 9.0})])
        self.assertIn(self.SONNET, full_run.load_measured(str(self.d)).cells)
        self.assertEqual(full_run.load_latencies(str(self.d))[0], {self.SONNET: 9.0})
        gone = full_run.load_measured(str(self.d / "nowhere"))
        self.assertIn("give the smoke_report.json file or the smoke run's folder", gone.source)
        self.assertNotIn("IsADirectoryError", full_run.load_measured(str(self.d / "empty_folder")).source)

    def test_nothing_measured_is_said_in_words(self):
        self.assertEqual(full_run.load_measured("none").source, "assumed (no measurement)")
        bad = self.d / "bad.json"
        bad.write_text("{nope", encoding="utf-8")
        self.assertIn("unreadable", full_run.load_measured(str(bad)).source)
        self.assertIn("no costs", full_run.load_measured(str(self.report([("c1", {"latency_s": 3.0})]))).source)
        with mock.patch.object(full_run, "REPO", self.d / "empty"):
            self.assertIn("no live smoke test yet", full_run.load_measured("auto").source)

    def test_only_a_live_smoke_report_counts_for_auto(self):
        runs = self.d / "data" / "benchmark" / "runs"
        for name, mode, cost in (("bm-smoke-dry", "dry", 9.0), ("bm-smoke-live", "live", 0.7)):
            (runs / name).mkdir(parents=True)
            (runs / name / "smoke_report.json").write_text(json.dumps({"mode": mode, "cells": [{"cell": "c1", "facts": {"cost_usd": cost, "status": "ok"}}]}), encoding="utf-8")
        with mock.patch.object(full_run, "REPO", self.d):
            m = full_run.load_measured("auto")
        self.assertEqual(m.cells, {"c1": 0.7})
        self.assertIn("bm-smoke-live", m.source)

    def auto_runs(self, reports):
        """reports: [(folder, report dict, mtime offset)]: written under a temporary data/benchmark/runs, oldest offset first."""
        runs = self.d / "data" / "benchmark" / "runs"
        for name, data, age in reports:
            (runs / name).mkdir(parents=True)
            f = runs / name / "smoke_report.json"
            f.write_text(json.dumps(data), encoding="utf-8")
            os.utime(f, (time.time() - age, time.time() - age))
        return mock.patch.object(full_run, "REPO", self.d)

    FULL = {"mode": "live", "cells": [{"cell": "c1", "facts": {"cost_usd": 0.7, "status": "ok", "latency_s": 11.0, "searches": 4}}],
            "stages": {"judge": {"data": {"host_check": {"latency_s_mean": 39.0, "http_429": 0, "model_returned_is_pinned": True}}},
                       "recipes": {"data": {"judge_host": {"latency_s_mean": 39.0}}}}, "projection": {"judge": {"judge_usd_one_answer": 0.05, "judge_calls_one_answer": 33}}}
    JUDGE_ONLY = {"mode": "live", "cells": [], "stages": {"judge": {"data": {"host_check": {"latency_s_mean": 4.3, "http_429": 0, "model_returned_is_pinned": True,
                                                                                        "parallel": {"workers": 32, "calls": 32, "ok": 32, "http_429": 0, "clean": True}}}}}}

    def test_auto_never_lets_a_judge_only_smoke_run_blank_the_plan_but_takes_its_32_call_test(self):                   # D57 (the BM-folder session)
        with self.auto_runs([("bm-smoke-full", self.FULL, 600), ("bm-smoke-judge-only", self.JUDGE_ONLY, 10)]):
            m = full_run.load_measured("auto")
            lat, from_ = full_run.load_latencies("auto")
        self.assertEqual(m.cells, {"c1": 0.7})                                              # the cells, costs and queries from the newest report THAT HAS CELLS
        self.assertEqual(m.google_searches, {})                                              # (c1 is no Google cell)
        self.assertIn("bm-smoke-full", m.source)
        self.assertEqual((m.judge_usd_per_answer, m.judge_calls, m.judge_call_s), (0.05, 33, 39.0))
        self.assertEqual(lat, {"c1": 11.0})
        self.assertIn("bm-smoke-full", from_)
        self.assertEqual(m.host_check["parallel"]["workers"], 32)                            # the 32-call test from the newer judge-only run
        self.assertEqual(m.host_check["latency_s_mean"], 4.3)                                # the host check itself from the newest report that has one

    def test_auto_takes_the_host_check_from_the_newest_report_and_the_32_call_test_from_the_newest_that_has_one(self):
        newest = {"mode": "live", "cells": [{"cell": "c2", "facts": {"cost_usd": 0.9, "status": "ok"}}],
                  "stages": {"judge": {"data": {"host_check": {"latency_s_mean": 41.0, "http_429": 0}}}}}
        with self.auto_runs([("bm-old-judge-only", self.JUDGE_ONLY, 900), ("bm-new-full", newest, 5)]):
            m = full_run.load_measured("auto")
        self.assertEqual(m.cells, {"c2": 0.9})
        self.assertEqual(m.host_check["latency_s_mean"], 41.0)                               # the newest host check ...
        self.assertEqual(m.host_check["parallel"]["calls"], 32)                              # ... plus the newest 32-call test, from the older run

    def test_auto_falls_back_to_the_newest_live_report_when_none_has_cells_and_a_named_report_is_read_as_it_is(self):
        with self.auto_runs([("bm-only-judge", self.JUDGE_ONLY, 5)]):
            m = full_run.load_measured("auto")
            self.assertEqual(m.cells, {})
            self.assertEqual(m.host_check["parallel"]["ok"], 32)
            self.assertIn("no costs", m.source)
        named = self.d / "named.json"
        named.write_text(json.dumps(self.JUDGE_ONLY), encoding="utf-8")
        self.assertEqual(full_run.load_measured(str(named)).host_check["latency_s_mean"], 4.3)   # a named report is never mixed with another one

    MODELS_RUN = {"mode": "live", "cells": [
        {"cell": "models:anthropic:claude-sonnet-5-5:low", "facts": {"cost_usd": 0.06, "status": "ok", "latency_s": 7.0}},
        {"cell": "models:google:gemini-4-carbon:low", "facts": {"cost_usd": 0.4, "status": "ok", "latency_s": 90.0, "searches": 24}}],
        "stages": {"recipes": {"data": {"judge_host": {"latency_s_mean": 27.0}}}}, "projection": {"judge": {"judge_usd_one_answer": 0.05, "judge_calls_one_answer": 33}}}
    ORACLE_RUN = {"mode": "live", "cells": [
        {"cell": "meatcode:meatcode:classic-partial:high", "facts": {"cost_usd": 0.04, "status": "ok", "latency_s": 32.0}},
        {"cell": "meatcode:meatcode:graph:high", "facts": {"cost_usd": 0.19, "status": "ok", "latency_s": 41.0}}]}

    def test_auto_takes_each_cell_from_the_newest_smoke_run_that_measured_it_and_names_every_run(self):       # BM request after the Oracle trial, 21 Dec
        with self.auto_runs([("bm-smoke-models", self.MODELS_RUN, 600), ("bm-oracle-trial", self.ORACLE_RUN, 10)]):
            m = full_run.load_measured("auto")
            lat, from_ = full_run.load_latencies("auto")
        self.assertEqual(m.cells, {"models:anthropic:claude-sonnet-5-5:low": 0.06, "models:google:gemini-4-carbon:low": 0.4,
                                   "meatcode:meatcode:classic-partial:high": 0.04, "meatcode:meatcode:graph:high": 0.19})
        self.assertEqual(lat["meatcode:meatcode:graph:high"], 41.0)
        self.assertEqual(lat["models:google:gemini-4-carbon:low"], 90.0)
        self.assertEqual(m.google_searches, {"models:google:gemini-4-carbon:low": 24})
        for text in (m.source, from_):
            self.assertIn("bm-smoke-models (2 cells)", text)
            self.assertIn("bm-oracle-trial (2 cells)", text)
        self.assertEqual((m.judge_usd_per_answer, m.judge_calls, m.judge_call_s), (0.05, 33, 27.0))       # the trial has no judge figures: the models run's stay

    def test_a_cell_measured_twice_keeps_the_newest_figure_and_a_failed_newest_one_never_hides_an_older_good_one(self):
        newer = {"mode": "live", "cells": [{"cell": "models:anthropic:claude-sonnet-5-5:low", "facts": {"cost_usd": 0.07, "status": "ok", "latency_s": 8.0}},
                                           {"cell": "models:google:gemini-4-carbon:low", "facts": {"cost_usd": 0.0, "status": "failed"}}]}
        with self.auto_runs([("bm-old", self.MODELS_RUN, 600), ("bm-new", newer, 10)]):
            m = full_run.load_measured("auto")
            lat, _ = full_run.load_latencies("auto")
        self.assertEqual(m.cells["models:anthropic:claude-sonnet-5-5:low"], 0.07)
        self.assertEqual(lat["models:anthropic:claude-sonnet-5-5:low"], 8.0)
        self.assertEqual(m.cells["models:google:gemini-4-carbon:low"], 0.4)                  # the failed newer answer measured nothing
        self.assertEqual(lat["models:google:gemini-4-carbon:low"], 90.0)

    def test_a_google_cells_search_count_comes_from_the_newest_run_that_measured_it(self):
        def run_with(searches):
            return {"mode": "live", "cells": [{"cell": "models:google:gemini-4-hydrogen:low", "facts": {"cost_usd": 0.1, "status": "ok", "searches": searches}}]}
        with self.auto_runs([("bm-old", run_with(24), 600), ("bm-new", run_with(30), 10)]):
            m = full_run.load_measured("auto")
        self.assertEqual(m.google_searches, {"models:google:gemini-4-hydrogen:low": 30})

    def test_judge_figures_come_from_the_newest_run_that_has_them_and_that_run_is_named_when_it_supplies_no_cell(self):
        newer = {"mode": "live", "cells": [{"cell": "models:anthropic:claude-sonnet-5-5:low", "facts": {"cost_usd": 0.07, "status": "ok"}},
                                           {"cell": "models:google:gemini-4-carbon:low", "facts": {"cost_usd": 0.5, "status": "ok"}}]}
        older_still = {"mode": "live", "cells": [{"cell": "models:anthropic:claude-sonnet-5-5:low", "facts": {"cost_usd": 0.01, "status": "ok"}}], "stages": {"recipes": {"data": {"judge_host": {"latency_s_mean": 50.0}}}},
                       "projection": {"judge": {"judge_usd_one_answer": 0.09, "judge_calls_one_answer": 40}}}
        with self.auto_runs([("bm-older-still", older_still, 900), ("bm-old-judge-figures", self.MODELS_RUN, 600), ("bm-new-cells", newer, 10)]):
            m = full_run.load_measured("auto")
        self.assertEqual((m.judge_usd_per_answer, m.judge_calls, m.judge_call_s), (0.05, 33, 27.0))        # the newest run that has them, not the oldest
        self.assertIn("bm-new-cells", m.source)
        self.assertIn("judge figures from bm-old-judge-figures", m.source)
        self.assertNotIn("each cell from the newest", m.source)                              # one run supplied every cell: no merge to explain

    def test_the_merge_takes_only_the_plans_own_cells_and_names_no_run_that_supplied_none_of_them(self):
        older = {"mode": "live", "cells": [{"cell": "models:google:gemini-4-carbon:high", "facts": {"cost_usd": 1.4, "status": "truncated", "latency_s": 200.0}}]}
        with self.auto_runs([("bm-old-other-cell", older, 600), ("bm-models", self.MODELS_RUN, 300), ("bm-oracle-trial", self.ORACLE_RUN, 10)]):
            s = full_run.Setup(full_run.build_parser().parse_args(self.args("plan", "--latency-from", "auto")))        # the test's plan cells: sonnet low + classic-partial
            lat, from_ = full_run.load_latencies("auto", [c.cell for c in s.cells])
        self.assertEqual(set(s.measured.cells), {self.SONNET, self.ORACLE})
        self.assertEqual(s.measured.truncated_cells, [])
        self.assertNotIn("bm-old-other-cell", s.measured.source)
        self.assertNotIn("bm-old-other-cell", from_)
        self.assertEqual(set(lat), {self.SONNET, self.ORACLE})

    def test_a_named_report_is_never_merged_with_another_run(self):
        with self.auto_runs([("bm-smoke-models", self.MODELS_RUN, 600), ("bm-oracle-trial", self.ORACLE_RUN, 10)]):
            m = full_run.load_measured(str(self.d / "data" / "benchmark" / "runs" / "bm-oracle-trial"))
            lat, from_ = full_run.load_latencies(str(self.d / "data" / "benchmark" / "runs" / "bm-oracle-trial"))
        self.assertEqual(set(m.cells), {"meatcode:meatcode:classic-partial:high", "meatcode:meatcode:graph:high"})
        self.assertEqual(m.source, "measured by the smoke test bm-oracle-trial (one answer per cell)")
        self.assertEqual(from_, "measured by the smoke test bm-oracle-trial")
        self.assertNotIn("models:anthropic:claude-sonnet-5-5:low", lat)

    def test_the_keyword_condenser_is_counted_once_per_question_in_the_total_and_only_with_a_classic_cell(self):       # D68
        classic = run_pilot.parse_cells("oracle:classic-full,oracle:classic-partial,oracle:graph")
        est = full_run.estimates(classic, 5, 3, "deepseek-ai/DeepSeek-V4.1-Flash-1214", references=False)
        self.assertEqual(est["condenser_usd"], 0.05)                                       # 5 questions x 0.01: per question, not per answer (45 answers) and not per classic cell
        base = full_run.estimates(classic, 5, 3, "deepseek-ai/DeepSeek-V4.1-Flash-1214", references=False)
        self.assertAlmostEqual(est["total_usd"], est["answers_usd"] + est["judge_usd"] + est["references_usd"] + 0.05, places=1)
        graph_only = full_run.estimates(run_pilot.parse_cells("oracle:graph,sonnet-5-5:low"), 5, 3, "deepseek-ai/DeepSeek-V4.1-Flash-1214")
        self.assertEqual(graph_only["condenser_usd"], 0.0)
        self.assertEqual(base["condenser_usd"], full_run.estimates(classic, 5, 3, "deepseek-ai/DeepSeek-V4.1-Flash-1214")["condenser_usd"])
        rc, out, err = run(self.args("plan", cells="oracle:classic-full,oracle:classic-partial,sonnet-5-5:low", reps="3"))        # the plan names it once
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(out.count("keyword condensing for the two classic MeatCODE cells (D68): one call per question, 2 questions, about $0.02 in all"), 1)
        rc, out, err = run(self.args("plan", cells="sonnet-5-5:low"))
        self.assertNotIn("keyword condensing", out)

    def test_the_plan_prints_every_run_its_figures_come_from(self):
        with self.auto_runs([("bm-smoke-models", self.MODELS_RUN, 600), ("bm-oracle-trial", self.ORACLE_RUN, 10)]):
            rc, out, err = run(self.args("plan", "--latency-from", "auto"))
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(out.count("bm-smoke-models (1 cell)"), 2)                           # the cost source line and the latencies line
        self.assertEqual(out.count("bm-oracle-trial (1 cell)"), 2)
        self.assertIn("2 of 2 cells at a real cost, 0 on assumed sizes", out)

    def test_the_score_stage_constants_follow_the_models_smoke_run(self):                    # D50
        self.assertEqual(full_run.DEFAULT_JUDGE_WORKERS, 32)                                   # D57 (Lior)
        self.assertEqual(full_run.FALLBACK_WORKERS, 16)
        self.assertLessEqual(full_run.DEFAULT_JUDGE_WORKERS, score_run.MAX_WORKERS)
        self.assertEqual(full_run.JUDGE_ASSUMED_CALL_S, 55.0)                                  # the mock rehearsal's measured mean call (22 Dec); 43.0 before
        self.assertEqual(full_run.build_parser().parse_args(["score"]).workers, 32)


class PromptRulesTests(Case):
    """D101 (Lior, 22 Dec 2026): the shared prompt's own text decides which prompt rules count; the plan says it and the score stage passes it on."""

    LINE = "Open with one line that starts \"We read this as:\".\n"
    OWN = "Use your own wording. Paraphrase; no quotation marks.\n"
    NOTE = "END WITH YOUR OWN NOTE\n- At most 80 words.\n"

    def prompt(self, text):
        self.sys.write_text(text, encoding="utf-8")
        table = json.loads(self.w.read_text(encoding="utf-8"))
        for p in table["params"]:
            p["requires"] = {"ST-B1": ["reading_line"], "ST-B3": ["paraphrase_only"], "ST-B6": ["word_cap"]}.get(p["id"], [])
        self.w.write_text(json.dumps(table), encoding="utf-8")

    def score_argv(self, *extra):
        with mock.patch.object(score_run, "main", return_value=0) as sc:
            run(self.args("score", *extra))
        sc.assert_called_once()
        argv = sc.call_args[0][0]
        return argv[argv.index("--rules") + 1] if "--rules" in argv else None          # None: the scorer reads the prompt file itself (rules_source says so)

    def test_a_prompt_without_the_reading_line_leaves_st_b1_out_and_the_plan_says_so(self):
        self.prompt(self.OWN + self.NOTE)
        rc, out, err = run(self.args("plan"))
        self.assertEqual(rc, 0, out + err)
        self.assertIn("rules counted: paraphrase_only / not counted (the prompt does not state them): reading_line, word_cap -> out of the index: ST-B1 (from the text of the shared prompt)", out)      # the synthetic table has no word-cap parameter
        self.assertIsNone(self.score_argv())

    def test_a_prompt_with_the_reading_line_keeps_it(self):
        self.prompt(self.LINE + self.OWN + self.NOTE)
        rc, out, err = run(self.args("plan"))
        self.assertIn("rules counted: paraphrase_only, reading_line / not counted (the prompt does not state them): word_cap (from the text of the shared prompt)", out)
        self.assertIsNone(self.score_argv())

    def test_the_score_stage_leaves_the_rules_to_the_scorer_which_reads_the_same_prompt_file(self):
        """No --rules is handed on unless the operator gave one, so results.json says where the rules came from (rules_source)."""
        self.prompt(self.LINE + self.OWN + self.NOTE)
        ns = full_run.Setup(full_run.build_parser().parse_args(self.args("score")))
        self.assertEqual((ns.rules, ns.rules_source), (["reading_line", "paraphrase_only"], "the text of the shared prompt"))
        self.assertIsNone(self.score_argv())
        self.prompt(self.OWN)                                                          # an edit between two stages is picked up
        ns = full_run.Setup(full_run.build_parser().parse_args(self.args("score")))
        self.assertEqual(ns.rules, ["paraphrase_only"])

    def test_the_rules_option_wins_and_a_missing_prompt_file_falls_back_to_the_old_pair(self):
        self.prompt(self.OWN)
        self.assertEqual(self.score_argv("--rules", "word_cap"), "word_cap")
        self.sys.unlink()
        ns = full_run.Setup(full_run.build_parser().parse_args(self.args("score")))
        self.assertEqual((ns.rules, "default" in ns.rules_source), (list(score_run.DEFAULT_RULES), True))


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


class ReferenceStageTests(Case):
    """The references (D39: judge-built pool, no human): question lists + persona flags before the answers, the pooled key points after the check."""

    def mni(self, data=None):
        p = self.d / "mni.json"
        p.write_text(json.dumps(data if data is not None else {"sample-q2": ["a synthetic forbidden claim"]}), encoding="utf-8")
        return str(p)

    def test_the_references_stage_freezes_the_question_parts_and_the_persona_flags_and_a_second_call_only_verifies(self):
        rc, out, err = run(self.args("references"))
        self.assertEqual(rc, 0, out + err)
        names = sorted(p.name for p in (self.out / "references").glob("*.json"))
        self.assertEqual(names, ["persona_flags_sample-q1.json", "persona_flags_sample-q2.json", "question_lists_sample-q1.json", "question_lists_sample-q2.json"])
        before = {n: (self.out / "references" / n).read_bytes() for n in names}
        self.assertEqual(run(self.args("references"))[0], 0)
        self.assertEqual({n: (self.out / "references" / n).read_bytes() for n in names}, before)         # a frozen file is never rebuilt
        self.assertNotIn(MARKER, out)

    def test_the_pool_stage_needs_the_answers_and_writes_the_pool_of_each_answerable_question(self):
        run(self.args("answers"))
        rc, out, err = run(self.args("pool"))
        self.assertEqual(rc, 0, out + err)
        self.assertTrue((self.out / "references" / "pool_sample-q1.json").exists())
        self.assertFalse((self.out / "references" / "pool_sample-q2.json").exists())                   # a trap has no key points
        self.assertIn("skipped: type TRAP", out)

    def test_no_references_skips_both_stages_and_scores_the_keyless_core(self):
        rc, out, err = run(self.args("all", "--no-references"))
        self.assertEqual(rc, 0, out + err)
        self.assertIn("REFERENCES · skipped", out)
        self.assertIn("POOL · skipped", out)
        self.assertFalse((self.out / "references").exists())
        res = json.loads((self.out / "scoring" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual((res["references"], res["reference_hashes"]), ([], {}))
        rc, out, err = run(self.args("plan", "--no-references"))
        self.assertIn("no references (--no-references: the keyless core only)", out)
        self.assertIn("assumed 34 calls", out)                                                         # the keyless core: no reference recipes, no references to build
        self.assertNotIn("building the references", out)
        ns = full_run.build_parser().parse_args(self.args("plan"))
        setup = full_run.Setup(ns)
        keyless = full_run.estimates(setup.cells, 2, 2, setup.judge_model, references=False)
        self.assertIn("judge about $%.2f" % keyless["judge_usd"], out)
        self.assertIn("total about $%.2f" % keyless["total_usd"], out)                                 # the total of the keyless core: no reference calls in it
        rc, out, err = run(self.args("plan"))
        self.assertIn("assumed 45 calls", out)
        self.assertIn("building the references", out)
        full = full_run.estimates(setup.cells, 2, 2, setup.judge_model, references=True)
        self.assertIn("total about $%.2f" % full["total_usd"], out)
        self.assertGreater(full["total_usd"], keyless["total_usd"])

    def test_all_runs_the_stages_in_order_and_the_score_uses_the_frozen_references(self):
        rc, out, err = run(self.args("all", "--must-not-include", self.mni()))
        self.assertEqual(rc, 0, out + err)
        order = [out.index("=== %s ===" % name) for name in ("preflight", "references", "answers", "check", "pool", "score", "report")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("=== probes ===", out)                                                         # not in `all` unless --with-probes
        res = json.loads((self.out / "scoring" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(res["references"]), ["must_not_include", "persona_flags", "pooled_points", "type_tag"])
        self.assertEqual(set(res["reference_hashes"]), {"sample-q1", "sample-q2"})
        self.assertNotIn(MARKER, out + (self.out / "report.md").read_text(encoding="utf-8"))

    def test_the_score_stage_passes_the_references_dir_and_the_must_not_file_only_when_they_exist(self):
        with mock.patch.object(score_run, "main", return_value=0) as sc:
            run(self.args("score"))
            self.assertNotIn("--references-dir", sc.call_args[0][0])                                    # no folder yet
            (self.out / "references").mkdir(parents=True)
            run(self.args("score"))
            argv = sc.call_args[0][0]
            self.assertEqual(argv[argv.index("--references-dir") + 1], str(self.out / "references"))
            self.assertNotIn("--must-not-include", argv)                                                # no file given
            run(self.args("score", "--must-not-include", self.mni()))
            argv = sc.call_args[0][0]
            self.assertEqual(argv[argv.index("--must-not-include") + 1], str(self.d / "mni.json"))
            run(self.args("score", "--must-not-include", str(self.d / "does_not_exist.json")))           # a path with no file: left out, the preflight says so
            self.assertNotIn("--must-not-include", sc.call_args[0][0])
            run(self.args("score", "--no-references", "--must-not-include", self.mni()))
            self.assertNotIn("--references-dir", sc.call_args[0][0])
            self.assertNotIn("--must-not-include", sc.call_args[0][0])

    def test_the_live_flags_reach_the_references_and_the_pool_only_when_live_and_the_keys_file_is_read_only_then(self):
        with mock.patch.object(references, "main", return_value=0) as rf, mock.patch.object(full_run, "load_keys_file") as load:
            run(self.args("references"))
            run(self.args("pool"))
            for call in rf.call_args_list:
                self.assertNotIn("--live", call[0][0])
                self.assertNotIn("--confirm-spend", call[0][0])
            load.assert_not_called()
            rf.reset_mock()
            run(self.args("references", "--live", "--confirm-spend"), env={})
            run(self.args("pool", "--live", "--confirm-spend"), env={})
            self.assertEqual([c[0][0][0] for c in rf.call_args_list], ["question-lists", "persona-flags", "build-pool"])
            for call in rf.call_args_list:
                self.assertIn("--live", call[0][0])
                self.assertIn("--confirm-spend", call[0][0])
            self.assertEqual(load.call_count, 2)
            persona_call = rf.call_args_list[1][0][0]
            self.assertEqual(persona_call[persona_call.index("--persona-file") + 1], str(self.sys))

    def test_either_failed_reference_call_fails_the_stage(self):
        for results in ([2, 0], [0, 2]):
            with mock.patch.object(references, "main", side_effect=results), contextlib.redirect_stdout(io.StringIO()):
                self.assertNotEqual(full_run.stage_references(full_run.Setup(full_run.build_parser().parse_args(self.args("references")))), 0)

    def test_a_failed_references_stage_stops_all_before_any_answer_is_asked(self):
        with mock.patch.object(references, "main", return_value=2), mock.patch.object(run_pilot, "main") as pilot:
            rc, out, err = run(self.args("all"))
        self.assertNotEqual(rc, 0)
        pilot.assert_not_called()

    def test_preflight_checks_the_must_not_file_against_the_trap_questions(self):
        rc, out, err = run(self.args("preflight", "--must-not-include", self.mni()))
        self.assertIn("ok      must-not-include lists for 1 question(s)", out)
        rc, out, err = run(self.args("preflight", "--must-not-include", self.mni({"sample-q1": ["x"]})))
        self.assertIn("no list for trap question(s) sample-q2", out)
        self.assertIn("QN-B3 has no must-not-include list for a trap question", out)
        bad = self.d / "bad.json"
        bad.write_text("not json", encoding="utf-8")
        rc, out, err = run(self.args("preflight", "--must-not-include", str(bad)))
        self.assertIn("FAILED  must-not-include file", out)
        self.assertIn("- the must-not-include file cannot be read", out)
        rc, out, err = run(self.args("preflight"))
        self.assertIn("no must-not-include file: QN-B3 reads unscorable on the trap questions", out)
        rc, out, err = run(self.args("preflight", "--no-references"))
        self.assertNotIn("must-not-include", out)


class ProbesStageTests(Case):
    def test_the_probes_stage_runs_the_small_plan_without_source_texts_and_only_live_flags_when_live(self):
        run(self.args("answers"))
        with mock.patch.object(probes, "main", return_value=0) as pr, mock.patch.object(full_run, "load_keys_file") as load:
            run(self.args("probes"))
            load.assert_not_called()                                                                    # a dry run never reads the keys file
            argv = pr.call_args[0][0]
            self.assertEqual((argv[argv.index("--n") + 1], argv[argv.index("--bias-recipes") + 1], argv[argv.index("--max-cost") + 1]), ("20", "QL-S1,QL-S2,ST-S2,ST-S4", "6.0"))
            self.assertEqual(argv[argv.index("--answers") + 1], str(self.out))
            self.assertEqual(argv[argv.index("--workers") + 1], "16")                                   # D57: the judge default is 32, the probes keep their maximum of 16
            run(self.args("probes", "--workers", "5"))
            self.assertEqual(pr.call_args[0][0][pr.call_args[0][0].index("--workers") + 1], "5")      # a lower setting passes through
            self.assertNotIn("--live", argv)
            self.assertNotIn("--source-texts", argv)                                                    # D40
            run(self.args("probes", "--probe-n", "30", "--probe-max-cost", "9", "--live", "--confirm-spend"), env={})
            argv = pr.call_args[0][0]
            self.assertEqual((argv[argv.index("--n") + 1], argv[argv.index("--max-cost") + 1]), ("30", "9.0"))
            self.assertIn("--live", argv)
            self.assertIn("--confirm-spend", argv)
            load.assert_called_once()

    def test_a_dry_probes_stage_writes_its_files_in_the_run_folder(self):
        run(self.args("answers"))
        rc, out, err = run(self.args("probes", "--probe-n", "4"))
        self.assertEqual(rc, 0, out + err)
        self.assertTrue((self.out / "probes" / "probes.json").exists())
        self.assertNotIn(MARKER, out + (self.out / "probes" / "probes.json").read_text(encoding="utf-8"))

    def test_all_with_probes_adds_the_stage_between_score_and_report(self):
        with mock.patch.object(probes, "main", return_value=0) as pr:
            rc, out, err = run(self.args("all", "--with-probes"))
        self.assertEqual(rc, 0, out + err)
        pr.assert_called_once()
        self.assertTrue(out.index("=== score ===") < out.index("=== probes ===") < out.index("=== report ===", out.index("=== probes ===")))


if __name__ == "__main__":
    unittest.main(verbosity=1)
