# Last updated: 2026-12-20 22:41 UTC · Claude (Sonnet 5.5, advisory) · D56: older search tool pinned · earlier 2026-12-19 22:53 UTC · Claude (Sonnet 5.5, advisory) · plan and record tests for repetitions (D33) · earlier 2026-12-19: tests for the benchmark runner scaffold (no network, no cost)
"""Run:  python3 tests/test_benchmark_scaffold.py   (from the repo root or anywhere)"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import fakes
from benchmark.anthropic_adapter import (AnthropicCell, AnthropicSearchAdapter, build_request, cost_usd,
                                         parse_segments, settings_for)
from benchmark.answer_record import doi_from_url, domain_of, trace_id_for, trace_seed
from benchmark.leak_check import check_record, flags_for, load_deny
from benchmark.run_pilot import main as pilot_main, parse_cells, plan_run
from benchmark.tracing import AnswerContext, JsonlSink, LangfuseTracer, build_tracer

CELL = AnthropicCell(model="claude-sonnet-5-5", level="high")


def adapter(responses, cell=CELL, tmp=None):
    client = fakes.FakeAnthropicClient(responses)
    sleeps = []
    ad = AnthropicSearchAdapter(client, cell, Path(tmp or tempfile.mkdtemp()) / "raw", sleep=sleeps.append)
    return ad, client, sleeps


class RequestTests(unittest.TestCase):
    def test_every_setting_is_pinned(self):
        req = build_request(CELL, "Q?", "persona")
        self.assertEqual(req["model"], "claude-sonnet-5-5")
        self.assertEqual(req["output_config"], {"effort": "high"})
        self.assertEqual(req["system"], "persona")
        tool = req["tools"][0]
        self.assertEqual(tool["type"], "web_search_20250305")  # D56
        self.assertEqual(tool["max_uses"], 5)
        self.assertEqual(tool["user_location"], {"type": "approximate", "country": "US"})
        self.assertNotIn("allowed_callers", tool)
        self.assertEqual(settings_for(CELL)["tool_version"], "web_search_20250305")
        for banned in ("temperature", "top_p", "top_k", "thinking", "tool_choice", "fallbacks", "betas", "metadata"):
            self.assertNotIn(banned, req)
        self.assertEqual(settings_for(CELL)["fallback_model"], "none")

    def test_direct_only_and_no_system(self):
        c = AnthropicCell(model="claude-opus-5-5", level="low", tool_version="web_search_20260318", allowed_callers=("direct",),
                          max_uses=3, country="IL")
        req = build_request(c, "Q?")
        self.assertNotIn("system", req)
        self.assertEqual(req["tools"][0]["type"], "web_search_20260318")
        self.assertEqual(req["tools"][0]["allowed_callers"], ["direct"])
        self.assertEqual(req["tools"][0]["max_uses"], 3)
        self.assertEqual(req["tools"][0]["user_location"]["country"], "IL")

    def test_the_older_tool_is_the_default_and_takes_no_allowed_callers(self):
        # D56: web_search_20250305 for every Anthropic cell; allowed_callers is a dynamic-filtering setting
        self.assertEqual(AnthropicCell(model="claude-opus-5-5", level="low").tool_version, "web_search_20250305")
        # the full run and the smoke test build their cells with no keywords: they get the older tool
        self.assertEqual([c.tool_version for c in parse_cells("sonnet-5-5:high,opus-5-5:low")], ["web_search_20250305"] * 2)
        self.assertEqual(parse_cells("sonnet-5-5:high", tool_version="web_search_20260318")[0].tool_version, "web_search_20260318")
        with self.assertRaises(ValueError):
            build_request(AnthropicCell(model="claude-opus-5-5", level="low", allowed_callers=("direct",)), "Q?")

    def test_bad_cells_are_rejected(self):
        with self.assertRaises(ValueError):
            build_request(AnthropicCell(model="claude-sonnet-5-5", level="turbo"), "Q?")
        with self.assertRaises(ValueError):
            build_request(AnthropicCell(model="gpt-6.2-sol", level="low"), "Q?")
        with self.assertRaises(ValueError):
            build_request(AnthropicCell(model="claude-sonnet-5-5", level="low", max_uses=0), "Q?")


class ParseTests(unittest.TestCase):
    def test_sample_answer(self):
        p = parse_segments([fakes.sample_message()])
        self.assertEqual([q.query for q in p["queries"]], ["sample query one", "sample query two"])
        self.assertEqual([q.n_results for q in p["queries"]], [2, 1])
        self.assertEqual(len(p["sources"]), 3)
        self.assertEqual({s.url for s in p["sources"] if s.cited}, {"https://example.org/a", "https://example.org/c"})
        self.assertEqual(p["answer"], "Sample answer, first part. Second part.")
        self.assertEqual(p["pre"], "I will search for this.")
        self.assertEqual(p["billed"], 2)
        self.assertEqual(p["block_types"]["server_tool_use"], 2)

    def test_error_result_is_recorded(self):
        msg = fakes.message([fakes.search_call("s1", "q"), fakes.search_result("s1", error="max_uses_exceeded"),
                             fakes.text_block("Answer without sources.")], web_searches=0)
        p = parse_segments([msg])
        self.assertEqual(p["queries"][0].error_code, "max_uses_exceeded")
        self.assertEqual(p["sources"], [])

    def test_doi_and_domain(self):
        self.assertEqual(doi_from_url("https://doi.org/10.1016/j.foodchem.2020.1234."), "10.1016/j.foodchem.2020.1234")
        self.assertEqual(domain_of("https://www.Example.org/x"), "example.org")
        self.assertIsNone(doi_from_url("https://example.org/a"))

    def test_cost(self):
        c = cost_usd("claude-sonnet-5-5", {"input_tokens": 1_000_000, "output_tokens": 100_000}, 5)
        self.assertEqual(c, {"input": 2.0, "output": 1.0, "web_search": 0.05, "total": 3.05})


class AdapterTests(unittest.TestCase):
    def test_answer_record_and_raw_files(self):
        ad, client, _ = adapter([fakes.sample_message()])
        rec = ad.answer(run_id="r1", question_id="q1", question_text="Q?", system_text="persona")
        self.assertEqual(rec.status, "ok")
        self.assertEqual((rec.search_count_logged, rec.search_count_billed, rec.zero_search), (2, 2, False))
        self.assertEqual(rec.notes, [])
        self.assertEqual(rec.trace_id, trace_id_for(trace_seed("r1", CELL.cell, "q1")))
        self.assertEqual((rec.repetition, rec.schema_version), (1, 3))      # D59: schema 3
        self.assertEqual(len(rec.raw_paths), 2)  # request + one segment
        for path in rec.raw_paths:
            self.assertTrue(Path(path).exists())
        self.assertEqual(json.loads(Path(rec.raw_paths[1]).read_text())["usage"]["input_tokens"], 20000)
        self.assertEqual(client.messages.requests[0]["tools"][0]["max_uses"], 5)

    def test_a_repetition_has_its_own_trace_id_and_raw_files(self):
        ad, client, _ = adapter([fakes.sample_message(), fakes.sample_message()])
        r1 = ad.answer(run_id="r1", question_id="q1", question_text="Q?", repetition=1)
        r2 = ad.answer(run_id="r1", question_id="q1", question_text="Q?", repetition=2)
        self.assertEqual((r1.repetition, r2.repetition), (1, 2))
        self.assertNotEqual(r1.trace_id, r2.trace_id)
        self.assertEqual(r2.trace_id, trace_id_for(trace_seed("r1", CELL.cell, "q1", 2)))
        self.assertTrue(set(r1.raw_paths).isdisjoint(r2.raw_paths))                          # nothing is overwritten
        self.assertEqual(r1.to_json()["repetition"], 1)

    def test_zero_search_is_noted(self):
        ad, _, _ = adapter([fakes.message([fakes.text_block("Answered from memory.")], web_searches=0)])
        rec = ad.answer(run_id="r1", question_id="q1", question_text="Q?")
        self.assertTrue(rec.zero_search)
        self.assertIn("No web search was run for this answer.", rec.notes)
        self.assertEqual(rec.answer_text, "Answered from memory.")

    def test_billed_differs_from_logged(self):
        msg = fakes.message([fakes.search_call("s1", "q"), fakes.search_result("s1", ["https://example.org/a"]),
                             fakes.text_block("A.")], web_searches=3)
        ad, _, _ = adapter([msg])
        rec = ad.answer(run_id="r1", question_id="q1", question_text="Q?")
        self.assertTrue(any("Billed searches (3) differ" in n for n in rec.notes))

    def test_pause_turn_is_resumed_and_usage_summed(self):
        first = fakes.message([fakes.search_call("s1", "q1"), fakes.search_result("s1", ["https://example.org/a"])],
                              stop_reason="pause_turn", input_tokens=1000, output_tokens=100, web_searches=1)
        second = fakes.message([fakes.text_block("Final.", [fakes.citation("https://example.org/a")])],
                               input_tokens=2000, output_tokens=200, web_searches=0)
        ad, client, _ = adapter([first, second])
        rec = ad.answer(run_id="r1", question_id="q1", question_text="Q?")
        self.assertEqual((rec.segments, rec.status), (2, "ok"))
        self.assertEqual((rec.usage["input_tokens"], rec.usage["output_tokens"]), (3000, 300))
        self.assertEqual(rec.search_count_billed, 1)
        self.assertEqual(rec.answer_text, "Final.")
        resumed = client.messages.requests[1]["messages"]
        self.assertEqual([m["role"] for m in resumed], ["user", "assistant"])
        self.assertEqual(client.messages.requests[1]["tools"], client.messages.requests[0]["tools"])

    def test_pause_turn_cap(self):
        paused = fakes.message([fakes.text_block("...")], stop_reason="pause_turn")
        cell = AnthropicCell(model="claude-sonnet-5-5", level="low", max_continuations=1)
        ad, client, _ = adapter([paused, paused], cell)
        rec = ad.answer(run_id="r1", question_id="q1", question_text="Q?")
        self.assertEqual((rec.status, rec.segments, len(client.messages.requests)), ("paused", 2, 2))

    def test_truncation_and_refusal(self):
        ad, _, _ = adapter([fakes.message([fakes.text_block("cut")], stop_reason="max_tokens")])
        rec = ad.answer(run_id="r1", question_id="q1", question_text="Q?")
        self.assertEqual(rec.status, "truncated")
        self.assertTrue(any("infrastructure failure" in n for n in rec.notes))
        ad, _, _ = adapter([fakes.message([], stop_reason="refusal")])
        self.assertEqual(ad.answer(run_id="r1", question_id="q2", question_text="Q?").status, "refusal")

    def test_transient_error_is_retried_and_counted(self):
        ad, client, sleeps = adapter([fakes.FakeAPIError(529), fakes.sample_message()])
        rec = ad.answer(run_id="r1", question_id="q1", question_text="Q?")
        self.assertEqual((rec.status, rec.attempts, len(client.messages.requests)), ("ok", 2, 2))
        self.assertEqual(len(sleeps), 1)

    def test_permanent_error_fails_without_retry(self):
        ad, client, sleeps = adapter([fakes.FakeAPIError(400, "bad request")])
        rec = ad.answer(run_id="r1", question_id="q1", question_text="Q?")
        self.assertEqual((rec.status, rec.segments, rec.attempts, sleeps), ("failed", 0, 1, []))
        self.assertIn("bad request", rec.errors[0])

    def test_dynamic_filtering_is_flagged(self):
        msg = fakes.message([fakes.search_call("s1", "q", caller="code_execution_20260120"),
                             fakes.search_result("s1", ["https://example.org/a"]), fakes.text_block("A.")], web_searches=1)
        ad, _, _ = adapter([msg])
        rec = ad.answer(run_id="r1", question_id="q1", question_text="Q?")
        self.assertTrue(any("Dynamic filtering" in n for n in rec.notes))


class LeakTests(unittest.TestCase):
    def test_flags(self):
        deny = load_deny(None)
        self.assertEqual(flags_for(["https://example.org/a"], deny), [])
        self.assertEqual(len(flags_for(["https://github.com/Bokipr0/meatCODE/blob/dev/x"], deny)), 1)
        ad, _, _ = adapter([fakes.message([fakes.search_call("s1", "q"),
                                           fakes.search_result("s1", ["https://www.meatcode.example/page"]),
                                           fakes.text_block("A.")], web_searches=1)])
        rec = ad.answer(run_id="r1", question_id="q1", question_text="Q?")
        self.assertEqual(len(check_record(rec, deny)), 1)


class PlanTests(unittest.TestCase):
    def test_deterministic_shuffle_and_resume(self):
        qs = [{"id": f"q{i}", "text": "t"} for i in range(4)]
        cells = parse_cells("sonnet-5-5:low,opus-5-5:high")
        trace_of = lambda c, qid, rep: trace_id_for(trace_seed("run", c.cell, qid, rep))
        a = plan_run(qs, cells, "run", set(), trace_of)
        b = plan_run(qs, cells, "run", set(), trace_of)
        self.assertEqual([(q["id"], c.cell, r) for q, c, r in a], [(q["id"], c.cell, r) for q, c, r in b])
        self.assertEqual(len(a), 8)
        self.assertEqual({r for _, _, r in a}, {1})
        done = {trace_of(a[0][1], a[0][0]["id"], 1)}
        self.assertEqual(len(plan_run(qs, cells, "run", done, trace_of)), 7)

    def test_repetitions_are_complete_rounds_in_order(self):
        qs = [{"id": f"q{i}", "text": "t"} for i in range(5)]
        cells = parse_cells("sonnet-5-5:low,opus-5-5:high,sonnet-5-5:high")
        trace_of = lambda c, qid, rep: trace_id_for(trace_seed("run", c.cell, qid, rep))
        plan = plan_run(qs, cells, "run", set(), trace_of, repetitions=3)
        self.assertEqual(len(plan), 5 * 3 * 3)
        self.assertEqual([r for _, _, r in plan], [1] * 15 + [2] * 15 + [3] * 15)       # round 2 starts only when round 1 is complete
        for rep in (1, 2, 3):
            pairs = [(q["id"], c.cell) for q, c, r in plan if r == rep]
            self.assertEqual(len(set(pairs)), 15)                                            # every pair exactly once per round
        self.assertEqual(len({trace_of(c, q["id"], r) for q, c, r in plan}), 45)              # no two answers share a trace id
        self.assertNotEqual([(q["id"], c.cell) for q, c, r in plan if r == 1],
                            [(q["id"], c.cell) for q, c, r in plan if r == 2])                # each round has its own order

    def test_resume_skips_exactly_the_recorded_answers(self):
        qs = [{"id": "q1", "text": "t"}, {"id": "q2", "text": "t"}]
        cells = parse_cells("sonnet-5-5:low,opus-5-5:high")
        trace_of = lambda c, qid, rep: trace_id_for(trace_seed("run", c.cell, qid, rep))
        full = plan_run(qs, cells, "run", set(), trace_of, repetitions=3)
        done = {trace_of(c, q["id"], r) for q, c, r in full if r == 1} | {trace_of(cells[0], "q1", 2)}
        rest = plan_run(qs, cells, "run", done, trace_of, repetitions=3)
        self.assertEqual(len(rest), 12 - 4 - 1)
        self.assertNotIn(("q1", cells[0].cell, 2), [(q["id"], c.cell, r) for q, c, r in rest])
        self.assertIn(("q1", cells[1].cell, 2), [(q["id"], c.cell, r) for q, c, r in rest])   # the same question and cell, another repetition, still to run

    def test_repetitions_out_of_range(self):
        for bad in (0, -1, 11):
            with self.assertRaises(ValueError):
                plan_run([{"id": "q", "text": "t"}], parse_cells("sonnet-5-5:low"), "run", set(), lambda c, q, r: "x", repetitions=bad)
            self.assertEqual(pilot_main(["--repetitions", str(bad)]), 2)

    def test_live_needs_confirmation(self):
        self.assertEqual(pilot_main(["--live"]), 2)


class TracingTests(unittest.TestCase):
    def ctx(self):
        return AnswerContext(run_id="r1", cell=CELL.cell, arm="models", vendor="anthropic", model=CELL.model,
                             level="high", question_id="q1", trace_id=trace_id_for("x"), settings=settings_for(CELL),
                             question_text="Q?", system_text="persona")

    def test_jsonl_roundtrip_and_resume_set(self):
        with tempfile.TemporaryDirectory() as d:
            sink = JsonlSink(Path(d))
            ad, _, _ = adapter([fakes.sample_message()], tmp=d)
            with sink.answer(self.ctx()) as h:
                rec = ad.answer(run_id="r1", question_id="q1", question_text="Q?")
                h.finish(rec)
            lines = (Path(d) / "answers.jsonl").read_text().splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["trace_id"], rec.trace_id)
            self.assertNotIn("Q?", lines[0])  # the question text is never in the record
            self.assertEqual(sink.done_trace_ids(), {rec.trace_id})

    def test_langfuse_is_off_without_keys_and_never_breaks_the_run(self):
        import os
        saved = {k: os.environ.pop(k, None) for k in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")}
        try:
            lf = LangfuseTracer()
            self.assertFalse(lf.enabled)
            with tempfile.TemporaryDirectory() as d:
                tr = build_tracer(Path(d), use_langfuse=True)
                with tr.answer(self.ctx()) as h:
                    h.finish(adapter([fakes.sample_message()], tmp=d)[0].answer(
                        run_id="r1", question_id="q1", question_text="Q?"))
                tr.close()
                self.assertEqual(len((Path(d) / "answers.jsonl").read_text().splitlines()), 1)
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v

    def test_hashes_policy_withholds_text(self):
        lf = LangfuseTracer.__new__(LangfuseTracer)
        lf.text_policy = "hashes"
        self.assertTrue(lf._text("a private question").startswith("[withheld sha256="))
        self.assertNotIn("private", lf._text("a private question"))
        lf.text_policy = "full"
        self.assertEqual(lf._text("x"), "x")

    def test_trace_id_matches_langfuse_when_installed(self):
        try:
            from langfuse import Langfuse
        except ImportError:
            self.skipTest("langfuse not installed")
        self.assertEqual(trace_id_for("seed-1"), Langfuse.create_trace_id(seed="seed-1"))


class DryRunTests(unittest.TestCase):
    def test_dry_run_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(pilot_main(["--out", d, "--run-id", "t1", "--cells", "sonnet-5-5:low"]), 0)
            rows = [json.loads(x) for x in (Path(d) / "answers.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), 2)
            # a second run with the same id finds nothing left to do
            self.assertEqual(pilot_main(["--out", d, "--run-id", "t1", "--cells", "sonnet-5-5:low"]), 0)
            self.assertEqual(len((Path(d) / "answers.jsonl").read_text().splitlines()), 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
