# Last updated: 2026-12-22 23:08 UTC · Claude (Sonnet 5.5, advisory 2) · the plan's assumed judge call is 55 s (was 43 s) · earlier 2026-12-22 16:31 UTC · Claude (Sonnet 5.5, advisory) · D103: JudgeSheetCheck (3 tests) · earlier 2026-12-22 11:09 UTC · Claude (Sonnet 5.5, advisory 2) · the dry questions have real words (the fake keyword condenser needs three; with one-word texts the dry answers stage failed on any run id whose shuffle put three classic cells in a row on the Oracle lane, e.g. the default id of 22 Dec) · earlier 2026-12-21 23:38 UTC · Claude (Sonnet 5.5, advisory 2) · D94: the grid of these tests is the 12 cells of D60 plus Carbon high (run 1 now has a 13th cell) · earlier 2026-12-21 18:24 UTC · Claude (Sonnet 5.5, advisory 2) · D81 ScoresSheetCheck (3 tests; 26 in the file) · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · 13-cell grid with Carbon high for the per-question lane tests · earlier 2026-12-21 08:25 UTC · Claude (Sonnet 5.5, advisory 2) · D57: plan shows 32 workers and the five Carbon high lanes (23 tests) · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: the plan's judge line is the three-pass wording · earlier 2026-12-20 16:39 UTC · Claude (Sonnet 5.5, advisory 2) · D50: plan shows 16 judge workers, 43 s a call and the two Carbon lanes · earlier 2026-12-20 15:11 UTC · Claude (Sonnet 5.5, advisory 2) · Langfuse check tests (D46) · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D44): tests of the free connect check per lane, the plan's lane lines and the answers cap
"""Run:  /usr/local/bin/python3 benchmark/tests/test_connect.py   (from anywhere)"""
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

from benchmark import connect, fakes, full_run, run_pilot
from benchmark.smoke import DEFAULT_CELLS as RUN1_CELLS

TWELVE_CELLS = RUN1_CELLS.replace(",local:graph-improved:high", "")      # the 12 cells of D60; D94 added a 13th to run 1 (the improved local graph cell: its lane is tested separately below)
DEFAULT_CELLS = TWELVE_CELLS + ",gemini-4-carbon:high"        # D60: a 13-cell grid (the 12 plus the cut Carbon high cell): these tests cover its per-question lanes

CELLS = run_pilot.parse_cells(DEFAULT_CELLS)
SECRET = "sk-SECRETSECRETSECRET1234567890"


def levels(lc):
    return {n: lv for n, lv, _ in lc.checks}


class Check(unittest.TestCase):
    def test_every_non_oracle_lane_and_the_judge_are_checked_dry_against_the_fakes(self):
        with contextlib.ExitStack() as stack:
            res = connect.check_lanes(CELLS, live=False, stack=stack)
        self.assertEqual([lc.lane for lc in res], ["anthropic:claude-sonnet-5-5", "anthropic:claude-opus-5-5", "openai:gpt-6.2-sol",
                                                   "google:gemini-4-carbon", "google:gemini-4-hydrogen", "judge:deepinfra"])
        for lc in res[:-1]:
            self.assertEqual(levels(lc), {"key": "pass", "model": "pass"}, lc.lane)
            self.assertTrue(lc.limits, lc.lane)                              # the vendor's limits are shown
        self.assertEqual(levels(res[-1]), {"model": "pass", "key": "warn"})   # the judge's key cannot be tested by a public list

    def test_a_refused_key_fails_that_lane_only(self):
        with contextlib.ExitStack() as stack:
            bad = stack.enter_context(fakes.FakeOpenAIServer(mode="unauthorized"))
            good = stack.enter_context(fakes.FakeOpenAIServer())
            clients = {"anthropic": fakes.FakeAnthropicClient(), "openai": run_pilot.openai_adapter.make_client(bad.key, bad.url),
                       "google": run_pilot.google_adapter.make_client("k", good.url)}
            res = connect.check_lanes(CELLS, live=False, stack=stack, judge=False, clients=clients)
        by = {lc.lane: lc for lc in res}
        self.assertEqual(by["openai:gpt-6.2-sol"].level, connect.FAIL)
        self.assertIn("refused the key", by["openai:gpt-6.2-sol"].checks[0][2])
        self.assertEqual(by["anthropic:claude-opus-5-5"].level, connect.PASS)
        self.assertEqual(by["google:gemini-4-hydrogen"].level, connect.PASS)

    def test_an_unknown_model_id_is_a_warning_not_a_failure(self):
        err = fakes.FakeAPIError(404, "model not found")
        with contextlib.ExitStack() as stack:
            res = connect.check_lanes(run_pilot.parse_cells("sonnet-5-5:low"), live=False, stack=stack, judge=False,
                                      clients={"anthropic": fakes.FakeAnthropicClient(models_error=err)})
        self.assertEqual(res[0].level, connect.WARN)
        self.assertIn("claude-sonnet-5-5", res[0].checks[0][2])

    def test_an_anthropic_401_and_a_dead_connection_fail(self):
        for exc, word in ((fakes.FakeAPIError(401, "x"), "refused the key"), (ConnectionError("reset"), "did not answer")):
            with contextlib.ExitStack() as stack:
                res = connect.check_lanes(run_pilot.parse_cells("opus-5-5:low"), live=False, stack=stack, judge=False,
                                          clients={"anthropic": fakes.FakeAnthropicClient(models_error=exc)})
            self.assertEqual(res[0].level, connect.FAIL)
            self.assertIn(word, res[0].checks[0][2])

    def test_a_missing_key_fails_its_lane_and_names_the_variable_not_a_value(self):
        with mock.patch.dict(os.environ, {"PATH": os.environ.get("PATH", "")}, clear=True), contextlib.ExitStack() as stack:
            res = connect.check_lanes(run_pilot.parse_cells("sonnet-5-5:low,gpt-6.2-sol:low"), live=True, stack=stack, judge=False)
        self.assertEqual([lc.level for lc in res], [connect.FAIL, connect.FAIL])
        self.assertIn("ANTHROPIC_API_KEY", res[0].checks[0][2])

    def test_a_key_in_an_error_text_is_scrubbed(self):
        class Boom(Exception):
            pass
        with contextlib.ExitStack() as stack:
            res = connect.check_lanes(run_pilot.parse_cells("opus-5-5:low"), live=False, stack=stack, judge=False,
                                      clients={"anthropic": fakes.FakeAnthropicClient(models_error=Boom("failed with " + SECRET))})
        text = json.dumps(res[0].to_json())
        self.assertNotIn("SECRETSECRET", text)
        self.assertIn("[hidden]", text)

    def test_only_rate_limit_numbers_are_kept_from_the_headers(self):
        got = connect.rate_limit_facts({"Authorization": "Bearer " + SECRET, "x-ratelimit-limit-requests": "500", "anthropic-ratelimit-tokens-reset": "2026-12-20T14:00:00Z",
                                        "content-type": "application/json", "request-id": "req_1", "retry-after": "3"})
        self.assertEqual(sorted(got), ["anthropic-ratelimit-tokens-reset", "x-ratelimit-limit-requests"])

    def test_the_oracle_lane_is_left_to_the_oracle_preflight(self):
        with contextlib.ExitStack() as stack:
            res = connect.check_lanes(run_pilot.parse_cells("oracle:graph,oracle:classic-full"), live=False, stack=stack, judge=False)
        self.assertEqual(res, [])

    def test_a_judge_model_that_is_gone_fails(self):
        with contextlib.ExitStack() as stack:
            lc = connect.check_judge(False, judge_config(model="owner/Gone-Model"), stack)
        self.assertEqual(levels(lc)["model"], "FAIL")


def judge_config(**kw):
    from benchmark import judge
    return judge.JudgeConfig(**kw)


def run_cli(argv, env=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        if env is None:
            rc = full_run.main(argv)
        else:
            with mock.patch.dict(os.environ, env, clear=True):
                rc = full_run.main(argv)
    return rc, out.getvalue(), err.getvalue()


class Setup(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))
        self.q = self.d / "q.jsonl"
        self.q.write_text("".join(json.dumps({"id": "q%d" % i, "text": "Does roasting change meaty aroma compounds in sample number %s?" % ("one", "two", "three", "four", "five")[i - 1], "class": "answerable"}) + "\n" for i in range(1, 6)), encoding="utf-8")

    def args(self, stage, *extra, cells=DEFAULT_CELLS):
        return [stage, "--questions", str(self.q), "--out", str(self.d / "run"), "--cells", cells, "--repetitions", "3", "--keys-file", str(self.d / "k.env"),
                "--manifest", "", "--must-not-include", "", "--latency-from", "none", *extra]


class PlanAndPreflight(Setup):
    def test_the_plan_shows_the_lanes_and_whether_they_fit_the_time_limit(self):
        rc, out, _ = run_cli(self.args("plan"))
        self.assertEqual(rc, 0)
        self.assertIn("one sequential lane per provider and model", out)
        for lane in ("oracle ", "anthropic:claude-sonnet-5-5", "google:gemini-4-hydrogen"):
            self.assertIn(lane, out)
        self.assertIn("(one answer after another: about", out)
        self.assertIn("limit 120 min: within", out)
        self.assertIn("assumed (no measurement)", out)
        self.assertIn("judge stage: THREE passes", out)                     # D51: forward, reversed, shuffled
        self.assertIn("8,775 requests (195 answers x 45 calls)", out)
        self.assertIn("32 workers", out)                                    # D57: score_run's maximum and the run's setting
        self.assertIn("55 s a call", out)                                              # the mock rehearsal's measured mean judge call (22 Dec); 43 s before
        self.assertIn("google:gemini-4-carbon:low ", out)                                      # D50: Carbon low on a lane of its own
        for q in ("q1", "q2", "q3", "q4", "q5"):                                               # D57: Carbon high on one lane per question
            self.assertIn("google:gemini-4-carbon:high:%s " % q, out)
        self.assertIn("answers spend cap if live", out)

    def test_the_plan_says_over_when_the_lanes_do_not_fit(self):
        rc, out, _ = run_cli(self.args("plan", "--time-limit-min", "30"))
        self.assertIn("limit 30 min: OVER", out)
        rc, out, _ = run_cli(self.args("plan", "--lanes", "1"))
        self.assertIn("one answer after another (--lanes 1)", out)
        self.assertIn("OVER", out)                                          # 195 answers one after another do not fit 2 hours

    def test_measured_latencies_from_a_smoke_report_replace_the_guesses(self):
        rep = self.d / "smoke_report.json"
        rep.write_text(json.dumps({"mode": "live", "cells": [{"cell": c.cell, "facts": {"latency_s": 5.0}} for c in CELLS]}), encoding="utf-8")
        rc, out, _ = run_cli(self.args("plan", "--latency-from", str(rep)))
        self.assertIn("measured by the smoke test", out)
        self.assertIn("within", out)
        bad = self.d / "bad.json"
        bad.write_text("{nope", encoding="utf-8")
        rc, out, _ = run_cli(self.args("plan", "--latency-from", str(bad)))
        self.assertIn("unreadable", out)

    def test_latencies_are_found_automatically_only_from_a_live_smoke_report(self):
        runs = self.d / "runs"
        for name, mode in (("bm-smoke-old", "dry"), ("bm-smoke-new", "live")):
            (runs / name).mkdir(parents=True)
            (runs / name / "smoke_report.json").write_text(json.dumps({"mode": mode, "cells": [{"cell": "c1", "facts": {"latency_s": 7.0}}]}), encoding="utf-8")
        with mock.patch.object(full_run, "REPO", self.d):
            (self.d / "data" / "benchmark").mkdir(parents=True)
            shutil.move(str(runs), str(self.d / "data" / "benchmark" / "runs"))
            lat, src = full_run.load_latencies("auto")
        self.assertEqual(lat, {"c1": 7.0})
        self.assertIn("bm-smoke-new", src)
        with mock.patch.object(full_run, "REPO", self.d / "empty"):
            self.assertEqual(full_run.load_latencies("auto")[0], {})

    def test_a_dry_preflight_lists_every_lane(self):
        rc, out, _ = run_cli(self.args("preflight"), env={"PATH": os.environ.get("PATH", "")})
        for lane in ("anthropic:claude-sonnet-5-5", "anthropic:claude-opus-5-5", "openai:gpt-6.2-sol", "google:gemini-4-carbon", "google:gemini-4-hydrogen", "judge:deepinfra"):
            self.assertIn("lane " + lane, out)
        self.assertIn("limits the vendor reports", out)

    def test_a_refused_key_in_a_live_preflight_blocks(self):
        bad = [connect.LaneCheck("openai:gpt-6.2-sol", [("key", connect.FAIL, "OpenAI refused the key (HTTP 401).")])]
        keys = self.d / "k.env"
        keys.write_text("", encoding="utf-8")
        with mock.patch.object(full_run.connect_mod, "check_lanes", return_value=bad):
            rc, out, _ = run_cli(self.args("preflight", "--live", "--confirm-spend", cells="gpt-6.2-sol:low"),
                                 env={"PATH": os.environ.get("PATH", ""), "BENCHMARK_OPENAI_API_KEY": "x", "BENCHMARK_DEEPINFRA_API_KEY": "y"})
        self.assertEqual(rc, 2)
        self.assertIn("lane openai:gpt-6.2-sol: OpenAI refused the key", out)


class AnswersStage(Setup):
    def test_a_live_run_gets_a_spend_cap_of_one_and_a_half_times_the_estimate_and_a_dry_run_none(self):
        s_live = full_run.Setup(full_run.build_parser().parse_args(self.args("answers", "--live", "--confirm-spend")))
        s_dry = full_run.Setup(full_run.build_parser().parse_args(self.args("answers")))
        est = full_run.estimates(s_live.cells, len(s_live.questions), 3, s_live.judge_model)["answers_usd"]
        self.assertAlmostEqual(full_run.answers_cap(s_live), round(1.5 * est, 2))
        self.assertIsNone(full_run.answers_cap(s_dry))
        s_set = full_run.Setup(full_run.build_parser().parse_args(self.args("answers", "--live", "--confirm-spend", "--answers-max-cost", "9.5")))
        self.assertEqual(full_run.answers_cap(s_set), 9.5)

    def test_the_lane_options_reach_the_runner(self):
        s = full_run.Setup(full_run.build_parser().parse_args(self.args("answers", "--lanes", "3", "--split-oracle")))
        argv = full_run.pilot_argv(s)
        self.assertEqual(argv[argv.index("--lanes") + 1], "3")
        self.assertIn("--split-oracle", argv)
        self.assertNotIn("--max-cost", argv)                                 # dry: no cap
        s2 = full_run.Setup(full_run.build_parser().parse_args(self.args("answers", "--live", "--confirm-spend")))
        a2 = full_run.pilot_argv(s2)
        self.assertEqual(a2[a2.index("--lanes") + 1], "auto")
        self.assertIn("--max-cost", a2)

    def test_a_bad_lanes_value_is_refused(self):
        rc, _, err = run_cli(self.args("plan", "--lanes", "fast"))
        self.assertEqual(rc, 2)
        self.assertIn("--lanes takes", err)

    def test_the_dry_answers_stage_runs_in_lanes_and_writes_the_store(self):
        rc, out, _ = run_cli(self.args("answers", "--max-answers", "30"))
        self.assertEqual(rc, 0)
        self.assertIn("lanes at the same time", out)
        self.assertTrue((self.d / "run" / "lanes.jsonl").is_file())
        self.assertTrue((self.d / "run" / "run.json").is_file())


class LangfuseCheck(unittest.TestCase):
    """The free Langfuse check (the SDK's own auth_check: nothing billed, no text sent), on by default for a live run (20 Dec, Lior)."""

    class Client:
        def __init__(self, answer=True, boom=None):
            self.answer, self.boom, self.calls = answer, boom, 0

        def auth_check(self):
            self.calls += 1
            if self.boom:
                raise self.boom
            return self.answer

    def test_a_dry_run_sends_and_checks_nothing(self):
        c = self.Client()
        self.assertIsNone(connect.check_langfuse(False, names_set=True, factory=lambda: c))
        self.assertEqual(c.calls, 0)

    def test_accepted_keys_pass_and_refused_keys_fail(self):
        lc = connect.check_langfuse(True, names_set=True, factory=lambda: self.Client(True))
        self.assertEqual((lc.lane, lc.level), ("langfuse", connect.PASS))
        self.assertEqual(connect.check_langfuse(True, names_set=True, factory=lambda: self.Client(False)).level, connect.FAIL)

    def test_missing_names_skip_the_call_and_only_warn(self):
        c = self.Client()
        lc = connect.check_langfuse(True, names_set=False, factory=lambda: c)
        self.assertEqual((lc.level, c.calls), (connect.WARN, 0))

    def test_a_missing_package_and_a_crashing_sdk_fail_without_leaking_their_text(self):
        def no_package():
            raise ImportError("No module named langfuse")
        self.assertIn("pip install langfuse", connect.check_langfuse(True, names_set=True, factory=no_package).checks[0][2])
        boom = connect.check_langfuse(True, names_set=True, factory=lambda: self.Client(boom=RuntimeError("secret-looking sk-abcdefghijklmnop1234567890abcd")))
        self.assertEqual(boom.level, connect.FAIL)
        self.assertNotIn("sk-", boom.checks[0][2])
        self.assertIn("RuntimeError", boom.checks[0][2])


class ScoresSheetCheck(unittest.TestCase):
    """D81: the separate scores sheet is checked like the main one (free), and only when there is one."""
    def test_nothing_to_check_when_the_scores_go_to_the_same_sheet_or_no_sheet_is_set(self):
        for state in ("same", "none"):
            with mock.patch.object(connect.sheet_sync, "scores_sheet_state", return_value=state), mock.patch.object(connect.sheet_sync, "check_scores", side_effect=AssertionError("called")):
                self.assertIsNone(connect.check_scores_sheet(True, {}), state)
                self.assertIsNone(connect.check_scores_sheet(False, {}), state)

    def test_a_dry_run_only_says_it_is_configured_and_never_calls_the_sheet(self):
        with mock.patch.object(connect.sheet_sync, "scores_sheet_state", return_value="separate"), mock.patch.object(connect.sheet_sync, "check_scores", side_effect=AssertionError("called")):
            lc = connect.check_scores_sheet(False, {})
        self.assertEqual((lc.lane, lc.level), ("sheet:google-scores", connect.PASS))
        self.assertIn("not tested in a dry run", lc.checks[0][2])

    def test_a_live_run_passes_warns_or_fails_with_the_sheets_own_words(self):
        for given, want in (("pass", connect.PASS), ("warn", connect.WARN), ("FAIL", connect.FAIL)):
            with mock.patch.object(connect.sheet_sync, "scores_sheet_state", return_value="separate"), \
                    mock.patch.object(connect.sheet_sync, "check_scores", return_value=(given, "scores sheet", "detail %s" % given)):
                lc = connect.check_scores_sheet(True, {})
            self.assertEqual((lc.level, lc.checks[0][0], lc.checks[0][2]), (want, "scores sheet", "detail %s" % given))
        with mock.patch.object(connect.sheet_sync, "scores_sheet_state", return_value="separate"), mock.patch.object(connect.sheet_sync, "check_scores", return_value=None):
            self.assertIsNone(connect.check_scores_sheet(True, {}))


class JudgeSheetCheck(unittest.TestCase):
    """D103: the separate JUDGE sheet is checked like the scores sheet (free), only when there is one, and the check says "judge sheet" in words."""
    def test_nothing_to_check_when_the_judge_tabs_go_to_the_answers_sheet_or_no_sheet_is_set(self):
        for state in ("same", "none"):
            with mock.patch.object(connect.sheet_sync, "judge_sheet_state", return_value=state), mock.patch.object(connect.sheet_sync, "check_judge", side_effect=AssertionError("called")):
                self.assertIsNone(connect.check_judge_sheet(True, {}), state)
                self.assertIsNone(connect.check_judge_sheet(False, {}), state)

    def test_a_dry_run_only_says_it_is_configured_and_never_calls_the_sheet(self):
        with mock.patch.object(connect.sheet_sync, "judge_sheet_state", return_value="separate"), mock.patch.object(connect.sheet_sync, "check_judge", side_effect=AssertionError("called")):
            lc = connect.check_judge_sheet(False, {})
        self.assertEqual((lc.lane, lc.level, lc.checks[0][0]), ("sheet:google-judge", connect.PASS, "judge sheet"))
        self.assertIn("not tested in a dry run", lc.checks[0][2])

    def test_a_live_run_passes_warns_or_fails_with_the_sheets_own_words(self):
        for given, want in (("pass", connect.PASS), ("warn", connect.WARN), ("FAIL", connect.FAIL)):
            with mock.patch.object(connect.sheet_sync, "judge_sheet_state", return_value="separate"), \
                    mock.patch.object(connect.sheet_sync, "check_judge", return_value=(given, "judge sheet", "detail %s" % given)):
                lc = connect.check_judge_sheet(True, {})
            self.assertEqual((lc.level, lc.checks[0][0], lc.checks[0][2]), (want, "judge sheet", "detail %s" % given))
        with mock.patch.object(connect.sheet_sync, "judge_sheet_state", return_value="separate"), mock.patch.object(connect.sheet_sync, "check_judge", return_value=None):
            self.assertIsNone(connect.check_judge_sheet(True, {}))


if __name__ == "__main__":
    unittest.main()
