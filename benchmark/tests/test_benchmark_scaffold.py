# Last updated: 2026-12-28 12:19 UTC · Claude (Opus 5.6) for Lior · D114: tests of the Langfuse chat sessions · earlier 2026-12-22 16:35 UTC · Claude (Sonnet 5.5, advisory 2) · D104: SourceFieldsTests (2 tests) · earlier 2026-12-21 23:38 UTC · Claude (Sonnet 5.5, advisory 2) · D94: run 1 is 13 cells · earlier 2026-12-21 13:52 UTC · Claude (Sonnet 5.5, advisory 2) · D68 retrieval_terms field test · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · one stripped hash for all vendors; whitespace-only prompt; RunOneCellsTests (D60) · earlier 2026-12-21 09:23 UTC · Claude (Sonnet 5.5, advisory) · D62: the citations column is found by name · earlier 2026-12-21 08:35 UTC · Claude (Sonnet 5.5, advisory 2) · D59: seal, trace payload and warning filter tests (42 tests) · earlier 2026-12-20 22:41 UTC · Claude (Sonnet 5.5, advisory) · D56: older search tool pinned · earlier 2026-12-19 22:53 UTC · Claude (Sonnet 5.5, advisory) · plan and record tests for repetitions (D33) · earlier 2026-12-19: tests for the benchmark runner scaffold (no network, no cost)
"""Run:  python3 tests/test_benchmark_scaffold.py   (from the repo root or anywhere)"""
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import fakes
from benchmark.anthropic_adapter import (AnthropicCell, AnthropicSearchAdapter, build_request, cost_usd,
                                         parse_segments, settings_for)
from benchmark import answer_record, anthropic_adapter, tracing
from benchmark.answer_record import doi_from_url, domain_of, trace_id_for, trace_seed
from benchmark.leak_check import check_record, flags_for, load_deny
from benchmark import run_pilot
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


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class FakeObservation:
    def __init__(self, kw, log):
        self.kw, self.updates = kw, []
        log.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def update(self, **kw):
        self.updates.append(kw)


class FakeLangfuse:
    def __init__(self):
        self.obs = []

    def start_as_current_observation(self, **kw):
        return FakeObservation(kw, self.obs)


class SealTests(unittest.TestCase):
    """D59 (BM-folder audit of smoke test 2): the record names what was sent, by hash, and counts what came back."""
    def record(self, vendor="anthropic", settings=None, n_cit=2, n_src=3):
        rec = answer_record.AnswerRecord(run_id="r", cell_id="c", arm="models", vendor=vendor, model_requested="m", level="low", question_id="q1", trace_id="t", started_at="x")
        rec.settings = settings if settings is not None else {"tool_version": "web_search_20250305", "tool": "ignored"}
        rec.citations = [answer_record.Citation(url="u%d" % i) for i in range(n_cit)]
        rec.sources = [answer_record.Source(url="s%d" % i) for i in range(n_src)]
        return rec

    def test_a_new_record_is_schema_3_and_an_old_line_is_still_readable(self):
        self.assertEqual(answer_record.SCHEMA_VERSION, 3)
        rec = self.record()
        self.assertEqual((rec.schema_version, rec.prompt_sha256, rec.question_sha256, rec.tool_version, rec.citation_count, rec.source_count), (3, "", "", "", 0, 0))
        old = {k: v for k, v in rec.to_json().items() if k not in ("prompt_sha256", "question_sha256", "tool_version", "citation_count", "source_count")}
        old["schema_version"] = 2
        from benchmark import sheet_sync
        row = sheet_sync.answer_row(old)                                                    # a schema 2 line goes through the sheet row builder as before
        self.assertEqual(len(row), len(sheet_sync.ANSWER_HEADER))
        self.assertEqual(row[sheet_sync.ANSWER_HEADER.index("citations")], len(old["citations"]))      # no citation_count in the line: counted from the list (by column name: D62 added columns at the right end)

    def test_seal_hashes_what_was_sent_counts_what_came_back_and_names_the_tool(self):
        rec = answer_record.seal(self.record(), question_text="Why is a roast brown?", system_text="Shared prompt text. ")
        self.assertEqual(rec.prompt_sha256, sha("Shared prompt text."))                     # one hash per prompt: whitespace at either end is not part of it (21 Dec: BM trial)
        self.assertEqual(rec.question_sha256, sha("Why is a roast brown?"))
        self.assertEqual((rec.tool_version, rec.citation_count, rec.source_count), ("web_search_20250305", 2, 3))
        self.assertNotIn("Why is a roast brown", json.dumps(rec.to_json()))                 # hashes, never the text
        self.assertNotIn("Shared prompt text", json.dumps(rec.to_json()))

    def test_no_prompt_sent_means_an_empty_prompt_hash_and_every_vendor_hashes_the_stripped_text(self):
        self.assertEqual(answer_record.seal(self.record(), question_text="q", system_text=None).prompt_sha256, "")
        self.assertEqual(answer_record.seal(self.record(), question_text="q", system_text="").prompt_sha256, "")
        self.assertEqual(answer_record.seal(self.record(), question_text="q", system_text="  \n ").prompt_sha256, "")      # nothing but whitespace is no prompt
        hashes = {v: answer_record.seal(self.record(vendor=v), question_text="q", system_text="  persona\n").prompt_sha256 for v in ("meatcode", "google", "anthropic", "openai")}
        self.assertEqual(set(hashes.values()), {sha("persona")})                              # the same prompt gives the same hash in every cell (the Oracle adapter echoes this one)

    def test_the_tool_version_falls_back_to_the_tool_name_and_then_to_empty(self):
        self.assertEqual(answer_record.seal(self.record(settings={"tool": "web_search (Responses API)"}), question_text="q", system_text=None).tool_version, "web_search (Responses API)")
        self.assertEqual(answer_record.seal(self.record(settings={}), question_text="q", system_text=None).tool_version, "")

    def test_the_retrieval_terms_field_is_empty_by_default_and_travels_in_the_json_line_only(self):         # D68
        rec = self.record()
        self.assertEqual(rec.retrieval_terms, [])
        self.assertEqual(rec.to_json()["retrieval_terms"], [])
        rec.retrieval_terms = ["thiol", "maillard"]
        sealed = answer_record.seal(rec, question_text="Why is a roast brown?", system_text="Shared prompt text. ")
        self.assertEqual(sealed.to_json()["retrieval_terms"], ["thiol", "maillard"])
        self.assertNotIn("thiol", json.dumps(sealed.settings))                                                  # the terms are not part of the settings that reach Langfuse

    def test_the_usage_extras_are_read_under_each_vendors_names_and_a_zero_stays_a_zero(self):
        self.assertEqual(answer_record.usage_extras({"input_tokens": 5, "output_tokens": 6}), {})
        self.assertEqual(answer_record.usage_extras({"reasoning_tokens": 264, "cached_input_tokens": 0}), {"reasoning": 264, "cache_read_input": 0})
        self.assertEqual(answer_record.usage_extras({"thought_tokens": 20196, "total_tokens": 27060}), {"reasoning": 20196, "total": 27060})
        self.assertEqual(answer_record.usage_extras({"cache_creation_input_tokens": 9, "cache_read_input_tokens": 7}), {"cache_creation_input": 9, "cache_read_input": 7})
        self.assertEqual(answer_record.usage_extras({"reasoning_tokens": True, "thought_tokens": "x"}), {})      # not a count: ignored

    def test_the_run_stamps_every_record_with_what_was_really_sent(self):
        """Through run_pilot, for all four vendors: the stored hash equals the hash of the system text found in the raw request file of that answer."""
        with tempfile.TemporaryDirectory() as d:
            sysf, qf = Path(d) / "sys.txt", Path(d) / "q.jsonl"
            sysf.write_text("A shared prompt with a trailing line.\n", encoding="utf-8")
            qf.write_text(json.dumps({"id": "qa", "text": "A question text for the hash.", "class": "answerable"}) + "\n", encoding="utf-8")
            out = Path(d) / "run"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = pilot_main(["--out", str(out), "--run-id", "t59", "--cells", "sonnet-5-5:low,gpt-6.2-sol:low,gemini-4-carbon:low,oracle:graph", "--questions", str(qf),
                                 "--system-file", str(sysf), "--max-answers", "4", "--no-langfuse", "--lanes", "1"])
            self.assertEqual(rc, 0)
            rows = [json.loads(l) for l in (out / "answers.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual({r["vendor"] for r in rows}, {"anthropic", "openai", "google", "meatcode"})
            for r in rows:
                self.assertEqual(r["schema_version"], 3)
                self.assertEqual(r["question_sha256"], sha("A question text for the hash."))
                self.assertEqual(r["citation_count"], len(r["citations"]))
                self.assertEqual(r["source_count"], len(r["sources"]))
                self.assertTrue(r["tool_version"] or r["vendor"] == "meatcode", r["vendor"])
                self.assertEqual(r["prompt_sha256"], sha("A shared prompt with a trailing line."), r["vendor"])               # one hash in all four vendors, trailing newline not counted
                sent = None
                for path in r["raw_paths"]:
                    if path.endswith("request.json"):
                        req = json.loads(Path(path).read_text(encoding="utf-8"))
                        sent = req.get("system") or req.get("instructions") or req.get("system_instruction") or (req.get("benchmark") or {}).get("system_extra")
                if sent is not None:                                                         # the model vendors' request files hold the text itself
                    self.assertEqual(sha(sent.strip()), r["prompt_sha256"], r["vendor"])
            session = json.loads((out / "run.json").read_text(encoding="utf-8"))["sessions"][-1]
            self.assertEqual(session["system_prompt_file_sha256"], hashlib.sha256(sysf.read_bytes()).hexdigest())
            self.assertEqual(session["questions_file_sha256"], hashlib.sha256(qf.read_bytes()).hexdigest())
            self.assertEqual(session["system_prompt_sha256"], sha("A shared prompt with a trailing line."))
            self.assertNotEqual(session["system_prompt_file_sha256"], session["system_prompt_sha256"])                  # the file's exact bytes keep their own hash
            self.assertNotIn("A shared prompt", (out / "run.json").read_text(encoding="utf-8"))

    def test_a_whitespace_only_prompt_file_gets_no_prompt_hash_in_run_json(self):                  # the hash of "" would look like a real prompt
        with tempfile.TemporaryDirectory() as d:
            sysf, qf = Path(d) / "sys.txt", Path(d) / "q.jsonl"
            sysf.write_text("  \n \n", encoding="utf-8")
            qf.write_text(json.dumps({"id": "qa", "text": "A question text for the hash.", "class": "answerable"}) + "\n", encoding="utf-8")
            out = Path(d) / "run"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = pilot_main(["--out", str(out), "--run-id", "t59b", "--cells", "sonnet-5-5:low", "--questions", str(qf), "--system-file", str(sysf),
                                 "--max-answers", "1", "--no-langfuse", "--lanes", "1"])
            self.assertEqual(rc, 0)
            session = json.loads((out / "run.json").read_text(encoding="utf-8"))["sessions"][-1]
            self.assertIsNone(session["system_prompt_sha256"])
            self.assertEqual(session["system_prompt_file_sha256"], hashlib.sha256(sysf.read_bytes()).hexdigest())


class TracePayloadTests(unittest.TestCase):
    """D59: what Langfuse is told about an answer, with a fake client (the text policy stays `hashes`)."""
    def tracer(self):
        lf = LangfuseTracer.__new__(LangfuseTracer)
        lf.text_policy, lf.enabled, lf._lf = "hashes", True, FakeLangfuse()
        seen = []

        @contextlib.contextmanager
        def propagate(**kw):
            seen.append(kw)
            yield
        lf._propagate = propagate
        return lf, seen

    def rec(self, usage, model_returned="claude-x-returned"):
        rec = answer_record.AnswerRecord(run_id="r1", cell_id="c", arm="models", vendor="anthropic", model_requested="claude-x", level="low", question_id="q1", trace_id="t1",
                                         started_at="s", model_returned=model_returned, answer_text="The secret answer text.")
        rec.usage = usage
        rec.settings = {"tool_version": "web_search_20250305"}
        rec.citations = [answer_record.Citation(url="u")]
        return answer_record.seal(rec, question_text="The secret question text.", system_text="The secret prompt text.")

    def run_one(self, usage, **kw):
        lf, seen = self.tracer()
        ctx = AnswerContext(run_id="r1", cell="c", arm="models", vendor="anthropic", model="claude-x", level="low", question_id="q1", trace_id="t1",
                            question_text="The secret question text.", system_text="The secret prompt text.", question_class="trap")
        with lf.answer(ctx) as h:
            h.finish(self.rec(usage, **kw))
        gen = next(o for o in lf._lf.obs if o.kw.get("as_type") == "generation")
        return gen, seen, lf

    def test_the_generation_carries_reasoning_cached_and_total_tokens_under_their_own_keys_and_the_model_that_answered(self):
        gen, _, _ = self.run_one({"input_tokens": 100, "output_tokens": 50, "thought_tokens": 20196, "cache_read_input_tokens": 0, "total_tokens": 20346})
        upd = gen.updates[-1]
        self.assertEqual(upd["usage_details"], {"input": 100, "output": 50, "reasoning": 20196, "cache_read_input": 0, "total": 20346})
        self.assertEqual(upd["model"], "claude-x-returned")
        self.assertEqual(gen.kw["model"], "claude-x")                                       # opened with the requested model, updated with the returned one

    def test_nothing_is_folded_into_output_and_a_vendor_without_extras_adds_none(self):
        gen, _, _ = self.run_one({"input_tokens": 7, "output_tokens": 8})
        self.assertEqual(gen.updates[-1]["usage_details"], {"input": 7, "output": 8})
        self.assertEqual(tracing.usage_details({"input_tokens": 1, "output_tokens": 2, "reasoning_tokens": 99})["output"], 2)

    def test_an_empty_model_returned_does_not_overwrite_the_model(self):
        gen, _, _ = self.run_one({"input_tokens": 1, "output_tokens": 1}, model_returned="")
        self.assertNotIn("model", gen.updates[-1])

    def test_metadata_has_hashes_versions_and_counts_and_no_text_anywhere(self):
        gen, seen, lf = self.run_one({"input_tokens": 1, "output_tokens": 1})
        meta = gen.updates[-1]["metadata"]
        self.assertEqual((meta["prompt_sha256"], meta["question_sha256"], meta["tool_version"], meta["citation_count"], meta["source_count"], meta["schema_version"]),
                         (sha("The secret prompt text."), sha("The secret question text."), "web_search_20250305", 1, 0, 3))
        trace = seen[0]["metadata"]
        self.assertEqual((trace["prompt_sha256"], trace["question_sha256"], trace["question_class"]), (sha("The secret prompt text."), sha("The secret question text."), "trap"))
        everything = json.dumps([o.kw for o in lf._lf.obs] + [o.updates for o in lf._lf.obs] + seen, default=str)
        for secret in ("secret question", "secret prompt", "secret answer"):
            self.assertNotIn(secret, everything)                                            # text policy `hashes`: ids, hashes, labels, numbers only

    def test_each_model_setting_is_its_own_session_and_the_run_is_a_tag(self):          # D114
        _, seen, _ = self.run_one({"input_tokens": 1, "output_tokens": 1})
        self.assertEqual(seen[0]["session_id"], "r1|c")
        self.assertIn("run:r1", seen[0]["tags"])
        self.assertEqual(seen[0]["metadata"]["run_id"], "r1")
        self.assertNotEqual(tracing.chat_session_id("r1", "a:low"), tracing.chat_session_id("r1", "a:high"))
        self.assertEqual(tracing.chat_session_id("r1", "a:low"), tracing.chat_session_id("r1", "a:low"))
        long = tracing.chat_session_id("r" * 300, "c\u00e9")
        self.assertTrue(long.isascii() and len(long) < 200)                                 # Langfuse drops any other id

    def test_the_generation_shows_the_chat_prompt_then_question(self):                      # D114
        gen, _, lf = self.run_one({"input_tokens": 1, "output_tokens": 1})
        self.assertEqual([m["role"] for m in gen.kw["input"]], ["system", "user"])
        self.assertTrue(all(m["content"].startswith("[withheld sha256=") for m in gen.kw["input"]))
        lf.text_policy = "full"
        ctx = AnswerContext(run_id="r1", cell="c", arm="models", vendor="anthropic", model="m", level="low", question_id="q1", trace_id="t1", question_text="Q?", system_text=" P \n")
        self.assertEqual(lf._chat(ctx), [{"role": "system", "content": "P"}, {"role": "user", "content": "Q?"}])
        ctx.system_text = ""
        self.assertEqual(lf._chat(ctx), [{"role": "user", "content": "Q?"}])

    def test_the_trace_metadata_leaves_the_class_out_when_there_is_none(self):
        ctx = AnswerContext(run_id="r", cell="c", arm="models", vendor="meatcode", model="m", level="l", question_id="q", trace_id="t", question_text="Q", system_text=" P ")
        meta = tracing.trace_metadata(ctx)
        self.assertNotIn("question_class", meta)
        self.assertEqual(meta["prompt_sha256"], sha("P"))                                   # the Oracle adapter sends the stripped persona
        ctx.vendor = "anthropic"
        self.assertEqual(tracing.trace_metadata(ctx)["prompt_sha256"], sha("P"))              # and the model cells carry the same hash of the same prompt


class PydanticNoiseTests(unittest.TestCase):
    def test_only_the_serializer_warning_is_silenced_and_every_other_warning_stays(self):
        with warnings.catch_warnings(record=True) as seen:
            warnings.resetwarnings()
            warnings.simplefilter("always")
            anthropic_adapter.quiet_pydantic_serializer_warnings()                          # the filter goes in front of the simple one above
            warnings.warn("Pydantic serializer warnings:\n  PydanticSerializationUnexpectedValue(Expected `X` - serialized value may not be as expected)", UserWarning)
            warnings.warn("a different UserWarning that matters", UserWarning)
            warnings.warn("Pydantic is deprecated here", DeprecationWarning)
        self.assertEqual(sorted(str(w.message)[:20] for w in seen), ["Pydantic is deprecat", "a different UserWarn"])

    def test_the_filter_is_installed_when_the_adapter_is_imported(self):
        self.assertTrue(any(f[0] == "ignore" and f[1] is not None and "Pydantic serializer warnings" in f[1].pattern for f in warnings.filters))


class RunOneCellsTests(unittest.TestCase):
    """D60: Gemini Carbon high is cut but stays a defined, runnable cell. D94: run 1 is 13 cells (the 12 of D60 plus the improved local graph cell)."""
    WORDING = "Gemini Carbon high not run in run 1 (D60)"

    def run1_ids(self):
        return [c.cell for c in run_pilot.parse_cells(run_pilot.RUN1_CELLS)]

    def test_run_1_is_thirteen_cells_with_the_four_meatcode_cells_and_no_carbon_high(self):
        ids = self.run1_ids()
        self.assertEqual(len(ids), 13)
        self.assertEqual(len(set(ids)), 13)
        self.assertNotIn("models:google:gemini-4-carbon:high", ids)
        self.assertEqual(sum(1 for i in ids if i.startswith("meatcode:")), 4)
        self.assertEqual(ids[-1], "meatcode:meatcode:graph-improved:high")                         # D94: the 13th cell
        self.assertNotIn("meatcode:meatcode:graph-curated:high", ids)                                # the plain local graph cell is not a run 1 cell
        self.assertEqual(sum(1 for i in ids if ":google:" in i), 3)

    def test_the_cut_cell_is_still_defined_and_the_note_names_that_very_cell(self):
        cut = run_pilot.parse_cells("gemini-4-carbon:high")
        self.assertEqual([c.cell for c in cut], ["models:google:gemini-4-carbon:high"])
        self.assertEqual(list(run_pilot.NOT_IN_RUN_1), ["models:google:gemini-4-carbon:high"])
        self.assertEqual(len(run_pilot.parse_cells(run_pilot.RUN1_CELLS + ",gemini-4-carbon:high")), 14)

    def test_the_note_is_said_only_for_exactly_the_run_1_cells(self):
        ids = self.run1_ids()
        self.assertEqual(run_pilot.not_in_run_1(ids), [self.WORDING])
        self.assertEqual(run_pilot.not_in_run_1(reversed(ids)), [self.WORDING])                    # order does not matter
        self.assertEqual(run_pilot.not_in_run_1(c for c in ids), [self.WORDING])                   # any iterable
        self.assertEqual(run_pilot.not_in_run_1(ids[:-1]), [])                                      # a trial of fewer cells is not told it is missing one
        self.assertEqual(run_pilot.not_in_run_1(ids + ["models:google:gemini-4-carbon:high"]), []) # the cut cell added back: nothing is missing
        self.assertEqual(run_pilot.not_in_run_1([]), [])
        self.assertEqual(run_pilot.not_in_run_1(["models:anthropic:claude-sonnet-5-5:low"]), [])


class DryRunTests(unittest.TestCase):
    def test_dry_run_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(pilot_main(["--out", d, "--run-id", "t1", "--cells", "sonnet-5-5:low"]), 0)
            rows = [json.loads(x) for x in (Path(d) / "answers.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), 2)
            # a second run with the same id finds nothing left to do
            self.assertEqual(pilot_main(["--out", d, "--run-id", "t1", "--cells", "sonnet-5-5:low"]), 0)
            self.assertEqual(len((Path(d) / "answers.jsonl").read_text().splitlines()), 2)


class SourceFieldsTests(unittest.TestCase):                                                  # D104
    def test_the_new_fields_are_optional_and_an_old_record_shape_still_works(self):
        src = answer_record.Source(url="https://example.org/a", query_index=2)
        self.assertEqual((src.resolved_url, src.query_indices), (None, []))
        self.assertEqual(src.searches(), [2])                                     # an older record: the one query_index
        self.assertEqual(src.real_url(), "https://example.org/a")
        self.assertEqual(answer_record.Source(url="u").searches(), [])
        self.assertEqual(answer_record.SCHEMA_VERSION, 3)                         # additive: the schema number does not move

    def test_a_resolved_link_is_the_one_to_show_and_the_searches_are_all_of_them(self):
        src = answer_record.Source(url="https://redirect.example/x", resolved_url="https://journal.example/paper", query_index=3, query_indices=[3, 1, 3, 5])
        self.assertEqual(src.real_url(), "https://journal.example/paper")
        self.assertEqual(src.searches(), [1, 3, 5])
        rec = answer_record.AnswerRecord(run_id="r", cell_id="c", arm="models", vendor="google", model_requested="m", level="high", question_id="q",
                                         trace_id="t", started_at="2026-12-22T00:00:00+00:00")
        rec.sources = [src]
        d = json.loads(json.dumps(rec.to_json()))
        self.assertEqual((d["sources"][0]["resolved_url"], d["sources"][0]["query_indices"]), ("https://journal.example/paper", [3, 1, 3, 5]))


if __name__ == "__main__":
    unittest.main(verbosity=1)
