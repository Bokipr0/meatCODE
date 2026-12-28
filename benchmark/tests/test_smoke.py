# Last updated: 2026-12-28 11:53 UTC · Claude (Opus 5.6) for Lior · D113: run 1 has 5 questions (195 answers) · earlier 2026-12-21 23:41 UTC · Claude (Sonnet 5.5, advisory 2) · D94: run 1 is 13 cells (counts follow) · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · D60 12-cell defaults, default_cells, class copy · earlier 2026-12-21 08:25 UTC · Claude (Sonnet 5.5, advisory 2) · D57: per-question Carbon high lane in the store check (41 tests) · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: 32 calls at once test (41 tests) · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: host check, shared prefix, marks (40 tests) · earlier 2026-12-20 19:46 UTC · Claude (Sonnet 5.5, advisory) · D50: citation form test for links already in the text · earlier 2026-12-20 16:37 UTC · Claude (Sonnet 5.5, advisory 2) · lane counts after the Carbon split (D50): 7 lanes, 8 with --split-oracle · earlier 2026-12-20 16:33 UTC · Claude (Sonnet 5.5, advisory) · D50: citation-form tests follow benchmark/cite_view · earlier 2026-12-20 15:11 UTC · Claude (Sonnet 5.5, advisory 2) · live-sheet check test (D46) · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · store stage tests (D44) · earlier 2026-12-20 11:33 UTC · Claude (Sonnet 5.5, advisory) · tests of the judge-cost projection · earlier 2026-12-20 10:47 UTC · Claude (Sonnet 5.5, advisory) · tests for the citation-form check · earlier 2026-12-20 10:38 UTC · Claude (Sonnet 5.5, advisory) · NEW: tests of benchmark/smoke.py (the one-question smoke test on every adapter)
"""Run:  /usr/local/bin/python3 benchmark/tests/test_smoke.py   (from anywhere)"""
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

from benchmark import run_pilot, smoke
from benchmark.answer_record import sha256_text

MARKER = "QMARK-a synthetic question that must never reach a report"
CELL = lambda spec: run_pilot.parse_cells(spec)[0]   # noqa: E731


def quiet(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = smoke.main(argv)
    return rc, out.getvalue(), err.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))

    def raw(self, text="{}"):
        p = self.d / "raw.json"
        p.write_text(text, encoding="utf-8")
        return str(p), sha256_text(text)

    def rec(self, **kw):
        path, digest = self.raw()
        base = {"status": "ok", "answer_text": "x" * 300 + " [1]", "model_requested": "claude-sonnet-5-5", "model_returned": "claude-sonnet-5-5",
                "usage": {"input_tokens": 10}, "cost_usd": {"total": 0.1}, "raw_paths": [path], "raw_sha256": [digest], "leak_flags": [],
                "search_count_logged": 3, "search_count_billed": 3, "sources": [{"url": "u"}], "errors": [], "notes": [],
                "citations": [{"url": "u", "block_index": 1, "claim_text": "x" * 300, "start_index": 0, "end_index": 300}],
                "settings": {}, "stop_reason": "end_turn"}
        base.update(kw)
        return base

    def levels(self, rec, spec="sonnet-5-5:high"):
        return {name: (level, detail) for name, level, detail in smoke.check_record(rec, CELL(spec))}


class CheckRecordTests(Case):
    def test_a_good_model_answer_passes_every_check(self):
        checks = smoke.check_record(self.rec(), CELL("sonnet-5-5:high"))
        self.assertEqual({lv for _, lv, _ in checks}, {smoke.PASS}, checks)
        self.assertEqual(smoke.verdict_of(checks), smoke.PASS)

    def test_a_failed_answer_fails_and_shows_the_reason_without_a_key(self):
        lv = self.levels(self.rec(status="failed", answer_text="", errors=["HTTP 401: Incorrect API key provided: sk-abcdef123456789"]))
        self.assertEqual((lv["answered"][0], lv["text"][0]), (smoke.FAIL, smoke.FAIL))
        self.assertIn("HTTP 401", lv["answered"][1])
        self.assertNotIn("abcdef123456789", lv["answered"][1])

    def test_a_truncated_or_short_answer_only_warns(self):
        lv = self.levels(self.rec(status="truncated", stop_reason="max_tokens", answer_text="short"))
        self.assertEqual((lv["answered"][0], lv["text"][0]), (smoke.WARN, smoke.WARN))

    def test_the_model_the_vendor_names_is_compared_with_the_one_asked_for(self):
        self.assertEqual(self.levels(self.rec(model_returned="claude-sonnet-5-5-20261201"))["model"][0], smoke.PASS)   # a dated alias is fine
        self.assertEqual(self.levels(self.rec(model_returned="other-model"))["model"][0], smoke.WARN)
        self.assertEqual(self.levels(self.rec(model_returned=""))["model"][0], smoke.WARN)

    def test_missing_usage_or_cost_warns(self):
        self.assertEqual(self.levels(self.rec(usage={}))["usage"][0], smoke.WARN)
        self.assertEqual(self.levels(self.rec(cost_usd={}))["usage"][0], smoke.WARN)

    def test_the_raw_file_must_exist_and_match_its_hash(self):
        self.assertEqual(self.levels(self.rec(raw_sha256=["0" * 64]))["raw record"][0], smoke.FAIL)
        self.assertEqual(self.levels(self.rec(raw_paths=[str(self.d / "gone.json")]))["raw record"][0], smoke.FAIL)
        self.assertEqual(self.levels(self.rec(raw_paths=[], raw_sha256=[]))["raw record"][0], smoke.WARN)
        path, digest = self.raw()
        self.assertEqual(self.levels(self.rec(raw_paths=[path, path], raw_sha256=[digest]))["raw record"][0], smoke.FAIL)   # a file without a hash

    def test_reaching_our_own_site_is_a_fail(self):
        lv = self.levels(self.rec(leak_flags=["meatcode :: https://example.org/x"]))
        self.assertEqual(lv["own site"][0], smoke.FAIL)

    def test_search_counts(self):
        self.assertEqual(self.levels(self.rec(search_count_logged=0, search_count_billed=0))["search"][0], smoke.WARN)
        self.assertEqual(self.levels(self.rec(search_count_billed=None))["search count"][0], smoke.WARN)
        lv = self.levels(self.rec(search_count_billed=5))
        self.assertEqual(lv["search count"][0], smoke.WARN)
        self.assertIn("logged 3, billed 5", lv["search count"][1])

    def test_structured_citations_reach_the_judge_as_markers_and_the_cases_without_any_warn(self):    # D50: benchmark/cite_view
        placed = self.levels(self.rec(answer_text="x" * 300))
        self.assertEqual(placed["citation form"][0], smoke.PASS)
        self.assertIn("1 structured citation(s): 1 shown to the judge as [n] marker(s), 0 already links in the text", placed["citation form"][1])
        link = "[example](https://example.org/a)"                                                          # OpenAI: the cited span IS the link the model wrote
        in_text = self.levels(self.rec(answer_text="x" * 300 + " " + link, sources=[{"url": "https://example.org/a"}],
                                       citations=[{"url": "https://example.org/a", "block_index": 1, "claim_text": link, "start_index": 301, "end_index": 301 + len(link),
                                                   "answer_start": 301, "answer_end": 301 + len(link)}]))
        self.assertEqual(in_text["citation form"][0], smoke.PASS)
        self.assertIn("0 shown to the judge as [n] marker(s), 1 already links in the text", in_text["citation form"][1])
        no_span = self.levels(self.rec(answer_text="x" * 300, citations=[{"url": "u"}]))                # a citation that says nothing about where it belongs
        self.assertEqual(no_span["citation form"][0], smoke.WARN)
        self.assertIn("none could be placed", no_span["citation form"][1])
        linked = self.levels(self.rec(answer_text="x" * 300 + " see [example](https://example.org/a)", citations=[]))
        self.assertEqual(linked["citation form"][0], smoke.PASS)
        self.assertIn("the API sent no structured citation", linked["citation form"][1])
        none = self.levels(self.rec(answer_text="x" * 300, citations=[]))                               # nothing from the API, nothing in the text
        self.assertEqual(none["citation form"][0], smoke.WARN)
        self.assertIn("no citation at all", none["citation form"][1])

    def test_sources_and_citations(self):
        lv = self.levels(self.rec(sources=[], citations=[]))
        self.assertEqual((lv["sources"][0], lv["citations"][0]), (smoke.WARN, smoke.WARN))

    def test_oracle_cells_have_no_search_checks_and_show_their_corpus(self):
        corpus = {"corpus_id": "classic-partial", "papers": 172, "excluded_papers": 61, "manifest_sha256": "6c4e3f21d6cafc18" + "0" * 48}
        lv = self.levels(self.rec(settings={"corpus": corpus}), "oracle:classic-partial")
        self.assertNotIn("search", lv)
        self.assertNotIn("own site", lv)                                   # the leak check asks about a model's web search, not about our own pool
        self.assertEqual(lv["corpus"], (smoke.PASS, "172 papers listed, 61 excluded, manifest 6c4e3f21d6cafc18"))
        self.assertEqual(self.levels(self.rec(), "oracle:classic-partial")["corpus"][0], smoke.FAIL)    # the partial pool must be shown
        self.assertEqual(self.levels(self.rec(), "oracle:classic-full")["corpus"][0], smoke.WARN)
        self.assertNotIn("corpus", self.levels(self.rec(), "oracle:graph"))

    def test_the_known_partial_cell_stop_is_named_in_the_reason(self):
        lv = self.levels(self.rec(status="failed", errors=["HTTP 501: not available"]), "oracle:classic-partial")
        self.assertIn("M3", lv["answered"][1])
        self.assertNotIn("M3", self.levels(self.rec(status="failed", errors=["HTTP 501: not available"]), "oracle:graph")["answered"][1])

    def test_one_fail_makes_the_cell_fail_and_a_warn_makes_it_warn(self):
        self.assertEqual(smoke.verdict_of([("a", smoke.PASS, ""), ("b", smoke.WARN, "")]), smoke.WARN)
        self.assertEqual(smoke.verdict_of([("a", smoke.WARN, ""), ("b", smoke.FAIL, "")]), smoke.FAIL)


class JudgeProjectionTests(Case):
    def test_the_judge_cost_of_the_full_run_is_the_one_answer_times_the_answers_and_is_set_against_the_old_figure(self):
        def proj(per, answers=195):
            return smoke.project_judge_cost({"judge_cost_usd": per, "judge_calls": 23, "judge_tokens_in": 70000, "judge_tokens_out": 6000}, answers)
        p = proj(0.01)
        self.assertEqual((p["judge_usd_full_run"], p["judge_calls_one_answer"], p["answers"], p["old_estimate_usd"]), (1.95, 23, 195, 7.0))
        self.assertEqual(proj(0.01)["against_old_estimate"], "below")                 # $1.95 against $7
        self.assertEqual(proj(0.03)["against_old_estimate"], "about the same")        # $5.85
        self.assertEqual(proj(0.05)["against_old_estimate"], "about the same")        # $9.75: 1.39 times
        self.assertEqual(proj(0.06)["against_old_estimate"], "above")                 # $11.70: 1.67 times
        self.assertEqual(proj(0.08)["against_old_estimate"], "much above")            # $15.60: 2.2 times
        self.assertEqual(proj(0.0)["judge_usd_full_run"], 0.0)
        self.assertEqual(smoke.project_judge_cost({}, 195)["judge_usd_full_run"], 0.0)
        self.assertEqual(proj(0.01, answers=10)["judge_usd_full_run"], 0.1)


class HelperTests(Case):
    def test_redact_hides_key_like_text_and_keeps_ordinary_text(self):
        text = "Bearer abcdef123456 and sk-proj-AbCd123456 and AIzaSyA1234567890 and 0123456789abcdef0123456789abcdef01 but a plain sentence stays"
        out = smoke.redact(text)
        for secret in ("abcdef123456", "AbCd123456", "SyA1234567890", "0123456789abcdef0123456789abcdef01"):
            self.assertNotIn(secret, out)
        self.assertIn("but a plain sentence stays", out)
        self.assertEqual(smoke.redact("The model gpt-6.2-sol answered with HTTP 429."), "The model gpt-6.2-sol answered with HTTP 429.")

    def test_a_cell_with_no_record_fails_with_the_reason_the_family_stopped(self):
        pairs = list(zip(["sonnet-5-5:high", "oracle:graph"], run_pilot.parse_cells("sonnet-5-5:high,oracle:graph")))
        reports = smoke.build_cell_reports(pairs, {}, {"oracle": "STOPPED: the Oracle does not answer"})
        self.assertEqual([r.verdict for r in reports], [smoke.FAIL, smoke.FAIL])
        self.assertIn("the Oracle does not answer", reports[1].checks[0][2])
        self.assertIn("no record", reports[0].checks[0][2])

    def test_the_projection_prices_only_cells_that_reported_a_cost(self):
        reports = [smoke.CellReport("a", "x", facts={"cost_usd": 0.5}), smoke.CellReport("b", "x", facts={"cost_usd": 1.5}),
                   smoke.CellReport("c", "x", facts={"cost_usd": None})]
        p = smoke.project_cost(reports, {"a": 1.0, "b": 1.0, "c": 9.0}, 5, 3)
        self.assertEqual((p["cells_priced"], p["cells_not_priced"], p["full_run_answers"]), (2, 1, 45))
        self.assertEqual((p["one_question_all_cells_usd"], p["full_run_usd_from_this_sample"], p["full_run_usd_by_the_17_dec_estimate"]), (2.0, 30.0, 30.0))

    def test_pick_question(self):
        f = self.d / "q.jsonl"
        f.write_text('{"id": "a", "text": "one"}\n\n{"id": "b", "text": "two", "class": "trap"}\n', encoding="utf-8")
        self.assertEqual(smoke.pick_question(str(f), None)["id"], "a")
        self.assertEqual(smoke.pick_question(str(f), "b")["text"], "two")
        with self.assertRaisesRegex(ValueError, "no question with id 'zz'.*a, b"):
            smoke.pick_question(str(f), "zz")
        self.assertEqual(smoke.pick_question(None, None)["id"], "sample-q1")

    def test_read_records_keeps_the_last_line_of_a_cell_and_only_this_run_and_question(self):
        f = self.d / "answers.jsonl"
        rows = [{"run_id": "r", "question_id": "q", "cell_id": "c1", "status": "failed"}, {"run_id": "r", "question_id": "q", "cell_id": "c1", "status": "ok"},
                {"run_id": "other", "question_id": "q", "cell_id": "c2"}, {"run_id": "r", "question_id": "q2", "cell_id": "c3"}]
        f.write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n", encoding="utf-8")
        got = smoke.read_records(f, "r", "q")
        self.assertEqual({k: v["status"] for k, v in got.items()}, {"c1": "ok"})

    def test_pick_answer_prefers_a_model_answer_with_sources(self):
        recs = {"m1": {"status": "ok", "arm": "meatcode", "answer_text": "a", "sources": [1], "cell_id": "m1"},
                "x1": {"status": "ok", "arm": "models", "answer_text": "a", "sources": [], "cell_id": "x1"},
                "x2": {"status": "ok", "arm": "models", "answer_text": "a", "sources": [1], "cell_id": "x2"},
                "bad": {"status": "failed", "arm": "models", "answer_text": "a", "sources": [1], "cell_id": "bad"}}
        self.assertEqual(smoke.pick_answer(recs)["cell_id"], "x2")
        self.assertIsNone(smoke.pick_answer({"bad": recs["bad"]}))

    def test_run_family_turns_a_crash_into_a_result_and_hides_keys(self):
        def crash(argv):
            print("log line with Bearer abcdef123456789")
            raise RuntimeError("boom")
        with mock.patch.object(smoke.run_pilot, "main", crash):
            rc, out, err = smoke.run_family(["--x"])
        self.assertEqual(rc, 99)
        self.assertIn("RuntimeError: boom", err)
        self.assertNotIn("abcdef123456789", out)


class StoreStageTests(Case):
    """D44: the smoke test also debugs the answer module: the file, the lanes, the index and the way the judge route reads the answers."""

    def questions(self):
        f = self.d / "q.jsonl"
        f.write_text(json.dumps({"id": "inv-x", "text": MARKER, "class": "answerable"}) + "\n", encoding="utf-8")
        return str(f)

    def dry(self, *extra):
        out = self.d / "out"
        rc, stdout, stderr = quiet(["--out", str(out), "--run-id", "bm-smoke-t", "--questions", self.questions(), "--question-id", "inv-x",
                                    "--cells", smoke.DEFAULT_CELLS + ",gemini-4-carbon:high", *extra])         # the 13 cells: the cut Carbon high cell keeps its per-question lane covered
        self.assertEqual((rc, stderr), (0, ""), stdout)
        return out, json.loads((out / "smoke_report.json").read_text(encoding="utf-8")), stdout

    def cells(self):
        return [c for c in run_pilot.parse_cells(smoke.DEFAULT_CELLS + ",gemini-4-carbon:high")]            # 14 since D94: the 13 cells of run 1 plus the cut Carbon high cell, which keeps its per-question lane covered

    def test_the_dry_smoke_run_passes_every_store_check_and_projects_the_time(self):
        out, report, stdout = self.dry()
        st = report["stages"]["store"]
        self.assertEqual({c["level"] for c in st["checks"]}, {"pass"}, st["checks"])
        self.assertEqual(st["data"]["answers"], 14)
        want = sorted(k if k != "google:gemini-4-carbon:high" else k + ":inv-x" for k in smoke.lanes_mod.lane_layout(self.cells()))      # D57: Carbon high is one lane per question
        self.assertEqual(sorted(st["data"]["by_lane"]), want)
        self.assertTrue((out / "answers.sqlite").is_file())
        t = report["projection"]["time"]
        self.assertEqual((len(t["lanes"]), t["limit_min"]), (7 + 5, 120))      # D57: Carbon high is one lane per question (D113: the plan of the full run has 5 questions); 7 whole lanes since D94 (the local graph lane)
        self.assertIn("Answers stage projected from this one question", stdout)

    def test_together_mode_asks_every_cell_in_one_call_with_all_lanes(self):
        out, report, stdout = self.dry("--mode", "together")
        self.assertEqual({c["level"] for c in report["stages"]["store"]["checks"]}, {"pass"})
        self.assertEqual(len(report["stages"]["store"]["data"]["by_lane"]), 8)
        self.assertTrue((out / "smoke_all.log").is_file())
        self.assertFalse((out / "smoke_anthropic.log").exists())
        self.assertEqual(len(json.loads((out / "run.json").read_text(encoding="utf-8"))["sessions"]), 1)    # ONE call

    def test_split_oracle_is_followed_through(self):
        out, report, _ = self.dry("--mode", "together", "--split-oracle")
        self.assertEqual({c["level"] for c in report["stages"]["store"]["checks"]}, {"pass"})
        self.assertEqual(len(report["stages"]["store"]["data"]["by_lane"]), 9)

    def run_store(self, out):
        return smoke.store_stage(out, "bm-smoke-t", "inv-x", self.cells(), False)

    def level(self, checks, name):
        return {n: lv for n, lv, _ in checks}[name]

    def test_a_torn_line_a_missing_answer_and_a_wrong_lane_are_each_found(self):
        out, _, _ = self.dry()
        path = out / "answers.jsonl"
        good = path.read_text(encoding="utf-8")
        path.write_text(good + '{"trace_id": "x", "torn', encoding="utf-8")
        self.assertEqual(self.level(self.run_store(out)[0], "lines whole"), smoke.FAIL)
        lines = good.splitlines()
        path.write_text("\n".join(lines[1:]) + "\n", encoding="utf-8")                           # one cell's answer is gone
        checks = self.run_store(out)[0]
        self.assertEqual(self.level(checks, "one answer per cell"), smoke.FAIL)
        path.write_text(good, encoding="utf-8")
        lanes_path = out / "lanes.jsonl"
        events = [json.loads(l) for l in lanes_path.read_text(encoding="utf-8").splitlines()]
        events[0]["lane"] = "not-a-lane"
        lanes_path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
        self.assertEqual(self.level(self.run_store(out)[0], "lane of every answer"), smoke.FAIL)
        lanes_path.write_text("", encoding="utf-8")                                              # no lane events at all
        self.assertEqual(self.level(self.run_store(out)[0], "lane of every answer"), smoke.FAIL)

    def test_an_index_that_disagrees_with_the_file_fails_the_store_stage(self):
        out, _, _ = self.dry()
        with mock.patch.object(smoke.answer_store.AnswerStore, "check_index", return_value=["the index has 5 answers, answers.jsonl has 13"]):
            checks = self.run_store(out)[0]
        self.assertEqual(self.level(checks, "index agrees with the file"), smoke.FAIL)
        with mock.patch.object(smoke.answer_store.AnswerStore, "build_index", side_effect=OSError("disk full")):
            checks = self.run_store(out)[0]
        self.assertEqual(self.level(checks, "index agrees with the file"), smoke.FAIL)

    def test_an_unfinished_run_record_is_a_warning(self):
        out, _, _ = self.dry()
        rec = json.loads((out / "run.json").read_text(encoding="utf-8"))
        del rec["sessions"][-1]["finished_at"]
        (out / "run.json").write_text(json.dumps(rec), encoding="utf-8")
        self.assertEqual(self.level(self.run_store(out)[0], "run record"), smoke.WARN)

    def test_the_live_sheet_check_passes_when_every_answer_was_sent_and_only_warns_when_not(self):
        out, _, _ = self.dry()
        checks = self.run_store(out)[0]
        self.assertNotIn("live sheet", [n for n, _, _ in checks])                     # no sheet in the run: no line about it
        rec = json.loads((out / "run.json").read_text(encoding="utf-8"))
        for sheet, want in (({"rows_pushed": 14, "rows_pending": 0, "stopped": ""}, smoke.PASS),
                            ({"rows_pushed": 10, "rows_pending": 4, "stopped": ""}, smoke.WARN),
                            ({"rows_pushed": 14, "rows_pending": 0, "stopped": "server"}, smoke.WARN),
                            ({"rows_pushed": 5, "rows_pending": 0, "stopped": ""}, smoke.WARN)):
            rec["sessions"][-1]["sheet"] = sheet
            (out / "run.json").write_text(json.dumps(rec), encoding="utf-8")
            checks = self.run_store(out)[0]
            self.assertEqual(self.level(checks, "live sheet"), want, sheet)
        self.assertEqual({lv for n, lv, _ in checks if n != "live sheet"}, {smoke.PASS})   # a gap in the view never fails the answers

    def test_project_time_uses_the_measured_latencies_and_compares_with_the_limit(self):
        cells = self.cells()
        reports = [smoke.CellReport(c.cell, "x", [], {"latency_s": 30.0}) for c in cells]
        t = smoke.project_time(reports, cells, 5, 3)
        self.assertEqual((t["source"], t["cells_measured"], t["fits"]), ("measured", 14, True))
        self.assertAlmostEqual(t["serial_s"], 210 * 30.0)
        slow = smoke.project_time([smoke.CellReport(c.cell, "x", [], {"latency_s": 600.0}) for c in cells], cells, 5, 3)
        self.assertFalse(slow["fits"])
        self.assertEqual(smoke.project_time([], cells, 5, 3)["source"], "assumed")


class MainTests(Case):
    def questions(self):
        f = self.d / "q.jsonl"
        f.write_text(json.dumps({"id": "inv-x", "text": MARKER, "class": "answerable"}) + "\n", encoding="utf-8")
        return str(f)

    def test_the_dry_run_covers_the_13_cells_of_run_1_the_judge_and_the_recipes_and_leaks_no_question_text(self):
        out = self.d / "out"
        rc, stdout, stderr = quiet(["--out", str(out), "--run-id", "bm-smoke-t", "--questions", self.questions(), "--question-id", "inv-x", "--score"])
        self.assertEqual((rc, stderr), (0, ""), stdout)
        report = json.loads((out / "smoke_report.json").read_text(encoding="utf-8"))
        self.assertEqual((report["mode"], report["question_id"], len(report["cells"])), ("dry", "inv-x", 13))
        self.assertNotEqual(report["verdict"], smoke.FAIL)
        self.assertEqual({c["family"] for c in report["cells"]}, set(smoke.FAMILIES))
        self.assertEqual(set(report["stages"]), {"judge", "recipes", "store"})        # the store stage is the answer module checked (D44)
        self.assertEqual(report["stages"]["recipes"]["data"]["cell_scored"].split(":")[0], "models")
        self.assertEqual(report["projection"]["full_run_answers"], 195)                 # D94, D113: 13 cells x 5 questions x 3 repetitions
        jp = report["projection"]["judge"]                                           # the judge cost of the full run, from the one scored answer
        self.assertGreater(jp["judge_calls_one_answer"], 15)
        self.assertEqual(jp["answers"], 195)
        self.assertAlmostEqual(jp["judge_usd_full_run"], round(jp["judge_usd_one_answer"] * 195, 2), delta=0.02)
        self.assertEqual(jp["old_estimate_usd"], 7.0)
        self.assertIn("Judge cost projected from the one scored answer (DRY RUN", stdout)
        for text in (json.dumps(report), stdout):
            self.assertNotIn(MARKER, text)
        self.assertEqual(len((out / "answers.jsonl").read_text(encoding="utf-8").splitlines()), 13)
        self.assertTrue(all((out / ("smoke_%s.log" % f)).exists() for f in smoke.FAMILIES))

    def test_the_default_cells_are_run_1s_and_a_live_test_without_the_oracle_leaves_the_meatcode_cells_out(self):      # smoke test 3 / D60
        self.assertEqual(smoke.DEFAULT_CELLS, run_pilot.RUN1_CELLS)
        self.assertNotIn("carbon:high", smoke.DEFAULT_CELLS)
        absent, present = self.d / "no_run.env", self.d / "run.env"
        present.write_text("x", encoding="utf-8")
        self.assertEqual(smoke.default_cells(False, absent), smoke.DEFAULT_CELLS)                      # dry: the fake servers cover the three cells
        self.assertEqual(smoke.default_cells(True, present), smoke.DEFAULT_CELLS)                      # live with the local Oracle's run file
        ten = smoke.default_cells(True, absent)
        self.assertEqual(len(ten.split(",")), 10)                                                       # D94: the 13 cells minus the three server cells; the local graph cell needs no Oracle
        self.assertFalse(any(s.startswith("oracle:") for s in ten.split(",")))
        self.assertIn("gemini-4-hydrogen:high", ten)
        self.assertIn("local:graph-improved:high", ten)
        self.assertEqual(smoke.default_cells(True, absent, ["oracle", "judge"]), smoke.DEFAULT_CELLS)   # asked for by name

    def test_a_cells_argument_is_used_as_given_and_carbon_high_still_runs(self):
        out = self.d / "out_c"
        rc, stdout, stderr = quiet(["--out", str(out), "--run-id", "bm-smoke-c", "--questions", self.questions(), "--question-id", "inv-x", "--only", "google",
                                    "--cells", "gemini-4-carbon:high,gemini-4-hydrogen:low"])
        self.assertEqual((rc, stderr), (0, ""), stdout)
        report = json.loads((out / "smoke_report.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(c["cell"] for c in report["cells"]), ["models:google:gemini-4-carbon:high", "models:google:gemini-4-hydrogen:low"])

    def test_the_question_file_the_runner_gets_keeps_the_question_class(self):                          # smoke test 3: the trace had an empty question class
        out = self.d / "out_q"
        quiet(["--out", str(out), "--run-id", "bm-smoke-q", "--questions", self.questions(), "--question-id", "inv-x", "--only", "judge"])
        row = json.loads((out / "question.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual((row["id"], row["class"]), ("inv-x", "answerable"))
        f = self.d / "noclass.jsonl"
        f.write_text(json.dumps({"id": "inv-y", "text": "no class here"}) + "\n", encoding="utf-8")
        out2 = self.d / "out_q2"
        quiet(["--out", str(out2), "--run-id", "bm-smoke-q2", "--questions", str(f), "--question-id", "inv-y", "--only", "judge"])
        self.assertNotIn("class", json.loads((out2 / "question.jsonl").read_text(encoding="utf-8").splitlines()[0]))

    def test_the_judge_stage_tries_32_calls_at_once_and_reports_the_host_numbers(self):                  # D56 (Lior, 20 Dec)
        out = self.d / "out_par"
        rc, stdout, stderr = quiet(["--out", str(out), "--run-id", "bm-smoke-p", "--questions", self.questions(), "--question-id", "inv-x", "--only", "judge"])
        self.assertEqual((rc, stderr), (0, ""), stdout)
        report = json.loads((out / "smoke_report.json").read_text(encoding="utf-8"))
        names = {c["name"]: c for c in report["stages"]["judge"]["checks"]}
        self.assertEqual(names["host: 32 calls at once"]["level"], smoke.PASS)
        self.assertIn("32 of 32 ok", names["host: 32 calls at once"]["detail"])
        par = report["stages"]["judge"]["data"]["host_check"]["parallel"]
        self.assertEqual((par["workers"], par["calls"], par["ok"], par["http_429"], par["clean"]), (32, 32, 32, 0, True))
        self.assertGreaterEqual(report["stages"]["judge"]["data"]["cost_usd"], par["cost_usd"])            # counted in the stage's cost

    def test_the_judge_host_check_and_the_three_pass_marks_are_in_the_report(self):                       # D51 items 3, 4 and 7
        out = self.d / "out_host"
        rc, stdout, stderr = quiet(["--out", str(out), "--run-id", "bm-smoke-h", "--questions", self.questions(), "--question-id", "inv-x", "--score", "--only", "judge,anthropic"])
        self.assertEqual((rc, stderr), (0, ""), stdout)
        report = json.loads((out / "smoke_report.json").read_text(encoding="utf-8"))
        host = report["stages"]["judge"]["data"]["host_check"]
        self.assertEqual((host["model_returned_is_pinned"], host["strict_json_ok"], host["http_429"], host["fallback_host"]), (True, True, 0, "none"))
        self.assertEqual((host["pinned"], host["calls"], len(host["latency_s"])), (smoke.judge_mod.DEFAULT_MODEL, 2, 2))
        self.assertIsNone(host["cached_prompt_tokens"])                                          # the fake's usage block carries no cached count: "not reported"
        checks = {c["name"]: c for c in report["stages"]["recipes"]["checks"]}
        self.assertEqual(checks["shared prefix"]["level"], smoke.PASS)
        self.assertEqual(checks["three passes"]["level"], smoke.PASS)
        self.assertIn("not reported", checks["cached tokens"]["detail"])
        self.assertIn("marks", checks)
        data = report["stages"]["recipes"]["data"]
        self.assertGreater(data["judge_host"]["requests_made"], 30)                              # three readings of each recipe that runs
        self.assertIsNone(data["judge_host"]["cached_prompt_tokens"])
        self.assertIn("host: seconds a call / HTTP 429", {c["name"] for c in report["stages"]["judge"]["checks"]})
        self.assertIn("not reported", stdout)

    def test_cached_tokens_are_read_from_the_usage_block_when_the_host_sends_them(self):
        res = {"with_effort": {"model_returned": "m/x", "latency_s": 4.0, "status": "ok", "schema_problems": [], "errors": ["HTTP 429: slow down"],
                               "usage": {"prompt_tokens": 100, "prompt_tokens_details": {"cached_tokens": 60}}},
               "with_none": {"model_returned": "m/x", "latency_s": 2.0, "status": "ok", "schema_problems": [], "errors": [], "usage": {"prompt_tokens": 100}},
               "honoured": True}
        cfg = smoke.judge_mod.JudgeConfig(model="m/x")
        h = smoke.host_check(res, cfg)
        self.assertEqual((h["cached_prompt_tokens"], h["http_429"], h["latency_s_mean"], h["model_returned_is_pinned"]), (60, 1, 3.0, True))
        res["with_effort"]["model_returned"] = "m/other"
        self.assertFalse(smoke.host_check(res, cfg)["model_returned_is_pinned"])
        res["with_none"]["status"] = "invalid"
        self.assertFalse(smoke.host_check(res, cfg)["strict_json_ok"])

    def test_the_shared_prefix_check_fails_when_one_recipe_does_not_start_with_the_shared_block(self):
        inp = smoke.recipes.AnswerInputs(question="A question?", answer="An answer with a claim [1].", qtype="AP",
                                         sources=(smoke.recipes.SourceView("1", "https://example.org/a", "T"),), trace_id="t")
        level, detail = smoke.shared_prefix_check(inp)
        self.assertEqual(level, smoke.PASS, detail)
        real = smoke.recipes.Recipe.build

        def broken(self, inp, order, seed=""):
            system, user = real(self, inp, order, seed)
            return (system, "NOTE FIRST\n" + user) if self.param == "ST-S4" else (system, user)
        with mock.patch.object(smoke.recipes.Recipe, "build", broken):
            level, detail = smoke.shared_prefix_check(inp)
        self.assertEqual(level, smoke.FAIL)
        self.assertIn("ST-S4", detail)
        real_sys = real

        def other_system(self, inp, order, seed=""):
            system, user = real_sys(self, inp, order, seed)
            return (system + " extra", user) if self.param == "QL-S1" else (system, user)
        with mock.patch.object(smoke.recipes.Recipe, "build", other_system):
            self.assertEqual(smoke.shared_prefix_check(inp)[0], smoke.FAIL)

    def test_a_family_that_crashes_does_not_hide_the_others(self):
        real = run_pilot.main

        def flaky(argv):
            if "gpt-6.2-sol:low,gpt-6.2-sol:high" in argv:
                raise RuntimeError("the OpenAI adapter exploded")
            return real(argv)
        out = self.d / "out"
        with mock.patch.object(smoke.run_pilot, "main", flaky):
            rc, stdout, _ = quiet(["--out", str(out), "--run-id", "bm-smoke-t"])
        self.assertEqual(rc, 1)
        report = json.loads((out / "smoke_report.json").read_text(encoding="utf-8"))
        by = {c["cell"]: c for c in report["cells"]}
        openai = [c for c in report["cells"] if c["family"] == "openai"]
        self.assertEqual([c["verdict"] for c in openai], [smoke.FAIL, smoke.FAIL])
        self.assertIn("the OpenAI adapter exploded", openai[0]["checks"][0]["detail"])
        self.assertTrue(all(c["verdict"] != smoke.FAIL for c in report["cells"] if c["family"] != "openai"), by)
        self.assertEqual(report["verdict"], smoke.FAIL)

    def test_a_rerun_with_the_same_run_id_asks_nothing_again(self):
        out = self.d / "out"
        quiet(["--out", str(out), "--run-id", "bm-smoke-t", "--only", "anthropic"])
        before = (out / "answers.jsonl").read_text(encoding="utf-8")
        rc, _, _ = quiet(["--out", str(out), "--run-id", "bm-smoke-t", "--only", "anthropic"])
        self.assertEqual(rc, 0)
        self.assertEqual((out / "answers.jsonl").read_text(encoding="utf-8"), before)

    def test_only_selects_families_and_the_judge(self):
        out = self.d / "out"
        rc, _, _ = quiet(["--out", str(out), "--only", "google,judge"])
        report = json.loads((out / "smoke_report.json").read_text(encoding="utf-8"))
        self.assertEqual((rc, {c["family"] for c in report["cells"]}, set(report["stages"])), (0, {"google"}, {"judge", "store"}))

    def test_a_live_run_without_confirm_spend_is_refused_before_anything_else(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k"}, clear=True), mock.patch.object(smoke.run_pilot, "main") as pilot:
            rc, _, stderr = quiet(["--live", "--only", "anthropic", "--out", str(self.d / "o"), "--questions", self.questions()])
        self.assertEqual(rc, 2)
        self.assertIn("--confirm-spend", stderr)
        pilot.assert_not_called()

    def test_refusals(self):
        self.assertEqual(quiet(["--live", "--confirm-spend", "--out", str(self.d / "o2")])[0], 2)                         # no questions file
        self.assertEqual(quiet(["--only", "nope", "--out", str(self.d / "o3")])[0], 2)
        self.assertEqual(quiet(["--score", "--only", "anthropic", "--out", str(self.d / "o4")])[0], 2)                    # recipes need the judge
        self.assertEqual(quiet(["--question-id", "zz", "--questions", self.questions(), "--out", str(self.d / "o5")])[0], 2)

    def test_a_live_run_with_missing_keys_stops_before_any_call_and_prints_names_only(self):
        out = self.d / "out"
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(smoke.run_pilot, "main") as pilot:
            rc, stdout, stderr = quiet(["--live", "--confirm-spend", "--out", str(out), "--questions", self.questions(), "--oracle-env", str(self.d / "none.env")])
        self.assertEqual(rc, 2)
        pilot.assert_not_called()
        self.assertFalse((out / "answers.jsonl").exists())
        self.assertIn("MISSING  ANTHROPIC_API_KEY", stdout)
        self.assertIn("MISSING  BENCHMARK_OPENAI_API_KEY or OPENAI_API_KEY", stdout)
        self.assertIn("STOPPED before any call", stderr)

    def test_the_stage_without_an_answer_fails_instead_of_scoring_nothing(self):
        import contextlib as cl
        with cl.ExitStack() as stack:
            checks, _ = smoke.score_stage(False, self.d, stack, None, question="q", qtype="AP", persona="", run_id="r")
        self.assertEqual(checks[0][1], smoke.FAIL)


if __name__ == "__main__":
    unittest.main()
