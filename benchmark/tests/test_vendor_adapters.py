# Last updated: 2026-12-21 08:35 UTC · Claude (Sonnet 5.5, advisory 2) · D59: schema 3 · earlier 2026-12-19 23:15 UTC · Claude (Sonnet 5.5, advisory) · NEW: tests for the OpenAI and Google adapters (benchmark/openai_adapter.py, google_adapter.py, vendor_http.py) and their cells in run_pilot, against fake loopback servers; no network, no cost
"""Run:  /usr/local/bin/python3 benchmark/tests/test_vendor_adapters.py   (from anywhere)"""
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

from benchmark import google_adapter as ga, openai_adapter as oa
from benchmark.fakes import FakeGoogleServer, FakeOpenAIServer
from benchmark.leak_check import check_record, load_deny
from benchmark.run_pilot import env_report, main as pilot_main, parse_cells
from benchmark.vendor_http import VendorError, VendorHTTP

Q = "A synthetic question about thiols?"
PERSONA = "PERSONA-MARKER: a synthetic persona."


class Base(unittest.TestCase):
    def tmp(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        return d

    def all_text(self, rec):
        raw = "".join(Path(p).read_text(encoding="utf-8") for p in rec.raw_paths)
        return raw + json.dumps(rec.to_json())


# ---------------------------------------------------------------------------------------------------------------------------
class OpenAIRequestTests(unittest.TestCase):
    def test_every_setting_is_pinned(self):
        req = oa.build_request(oa.OpenAICell(model="gpt-6.2-sol", level="high"), Q, PERSONA)
        self.assertEqual(req, {
            "model": "gpt-6.2-sol", "input": Q, "instructions": PERSONA,
            "tools": [{"type": "web_search", "user_location": {"type": "approximate", "country": "US"}}],
            "max_tool_calls": 5, "reasoning": {"effort": "high"}, "max_output_tokens": 16000,
            "include": ["web_search_call.action.sources"], "store": False, "stream": True})
        for absent in ("temperature", "top_p", "tool_choice", "previous_response_id", "background"):
            self.assertNotIn(absent, req)
        self.assertNotIn("instructions", oa.build_request(oa.OpenAICell(model="gpt-6.2-sol", level="low"), Q))

    def test_cells_are_validated(self):
        for bad in (dict(model="gpt-9"), dict(level="none"), dict(level="minimal"), dict(max_tool_calls=0)):
            with self.assertRaises(ValueError, msg=str(bad)):
                oa.OpenAICell(**{"model": "gpt-6.2-sol", "level": "low", **bad}).validate()
        self.assertEqual(oa.OpenAICell(model="gpt-6.2-sol", level="low").cell, "models:openai:gpt-6.2-sol:low")

    def test_the_cost_formula(self):
        usage = {"input_tokens": 24000, "cached_input_tokens": 4000, "output_tokens": 3000}
        c = oa.cost_usd("gpt-6.2-sol", usage, 2)
        self.assertAlmostEqual(c["total"], (20000 * 2.0 + 4000 * 0.10) / 1e6 + 3000 * 10.0 / 1e6 + 0.02, places=6)


class OpenAIAnswerTests(Base):
    def run_one(self, mode="ok", repetition=1, **cell_kw):
        server = FakeOpenAIServer(mode=mode)
        server.__enter__()
        self.addCleanup(server.__exit__, None, None, None)
        sleeps = []
        cell = oa.OpenAICell(model="gpt-6.2-sol", level="high", **cell_kw)
        ad = oa.OpenAIAdapter(oa.make_client(server.key, server.url), cell, self.tmp() / "raw", sleep=sleeps.append)
        rec = ad.answer(run_id="r1", question_id="q1", question_text=Q, system_text=PERSONA, repetition=repetition)
        return rec, server, sleeps, ad

    def test_a_good_answer_becomes_a_record(self):
        rec, server, sleeps, ad = self.run_one()
        self.assertEqual((rec.status, rec.errors, rec.stop_reason, rec.attempts), ("ok", [], "completed", 1))
        self.assertEqual((rec.arm, rec.vendor, rec.cell_id, rec.level), ("models", "openai", "models:openai:gpt-6.2-sol:high", "high"))
        self.assertEqual(rec.answer_text, FakeOpenAIServer.TEXT)
        self.assertEqual([q.query for q in rec.queries], ["synthetic query one"])
        self.assertEqual([(s.url, s.cited) for s in rec.sources], [("https://example.org/a", True), ("https://example.org/b", False)])
        self.assertEqual(rec.sources[0].domain, "example.org")
        c = rec.citations[0]
        self.assertEqual((c.url, c.title, c.claim_text, c.cited_text), ("https://example.org/a", "Synthetic page A", "A second claim carries a citation.", ""))
        self.assertEqual(FakeOpenAIServer.TEXT[c.start_index:c.end_index], c.claim_text)
        self.assertEqual((rec.search_count_logged, rec.search_count_billed, rec.zero_search), (1, None, False))
        self.assertEqual(rec.usage, {"input_tokens": 24000, "output_tokens": 3000, "cached_input_tokens": 4000, "reasoning_tokens": 2000})
        self.assertAlmostEqual(rec.cost_usd["total"], oa.cost_usd("gpt-6.2-sol", rec.usage, 1)["total"], places=6)
        self.assertEqual(rec.block_types["web_search_call:open_page"], 1)
        self.assertEqual((rec.repetition, rec.schema_version, rec.settings["max_tool_calls"], rec.settings["store"]), (1, 3, 5, False))
        self.assertEqual(rec.trace_id, ad.trace_id("r1", "q1", 1))
        self.assertEqual(len(rec.raw_paths), 2)

    def test_what_the_server_received(self):
        rec, server, _, _ = self.run_one()
        req = server.requests[0]
        self.assertEqual(req["path"], "/v1/responses")
        self.assertEqual(req["headers"]["Authorization"], "Bearer " + server.key)
        self.assertEqual(req["body"], oa.build_request(oa.OpenAICell(model="gpt-6.2-sol", level="high"), Q, PERSONA))
        self.assertEqual(len(server.requests), 1)

    def test_the_key_is_in_no_record_and_no_raw_file(self):
        rec, server, _, _ = self.run_one()
        self.assertNotIn(server.key, self.all_text(rec))
        rec, server, _, _ = self.run_one(mode="unauthorized")
        self.assertEqual(rec.status, "failed")
        self.assertNotIn(server.key, self.all_text(rec))

    def test_repetitions_have_their_own_trace_and_raw_files(self):
        r1, _, _, _ = self.run_one(repetition=1)
        r2, _, _, _ = self.run_one(repetition=2)
        self.assertEqual((r1.repetition, r2.repetition), (1, 2))
        self.assertNotEqual(r1.trace_id, r2.trace_id)

    def test_no_search_is_kept_and_flagged(self):
        rec, _, _, _ = self.run_one(mode="no_search")
        self.assertEqual((rec.status, rec.zero_search, rec.search_count_logged), ("ok", True, 0))
        self.assertIn("No web search was run for this answer.", rec.notes)
        self.assertEqual(rec.cost_usd["web_search"], 0.0)

    def test_truncation_refusal_and_failure_are_results_not_crashes(self):
        for mode, status, stop in (("truncated", "truncated", "max_output_tokens"), ("content_filter", "refusal", "content_filter"),
                                   ("failed", "failed", "failed")):
            rec, _, sleeps, _ = self.run_one(mode=mode)
            self.assertEqual((rec.status, rec.stop_reason, rec.attempts, sleeps), (status, stop, 1, []), mode)
        rec, _, _, _ = self.run_one(mode="failed")
        self.assertTrue(any("synthetic failure" in e for e in rec.errors))
        rec, _, _, _ = self.run_one(mode="refusal")
        self.assertEqual(rec.status, "ok" if rec.answer_text.strip() else "refusal")      # a refusal part with no text is a refusal
        self.assertTrue(any("refused" in n for n in rec.notes))

    def test_rate_limit_is_retried_with_a_back_off(self):
        rec, server, sleeps, _ = self.run_one(mode="rate_limit")
        self.assertEqual((rec.status, rec.attempts, sleeps), ("ok", 2, [2.0]))
        self.assertEqual(len(server.requests), 2)

    def test_server_errors_fail_after_the_attempts_and_a_bad_key_at_once(self):
        rec, _, sleeps, _ = self.run_one(mode="server_error")
        self.assertEqual((rec.status, rec.attempts, sleeps), ("failed", 3, [2.0, 4.0]))
        rec, server, sleeps, _ = self.run_one(mode="unauthorized")
        self.assertEqual((rec.status, rec.attempts, sleeps, len(server.requests)), ("failed", 1, [], 1))
        self.assertIn("refused the key", " ".join(rec.errors))

    def test_a_stream_without_a_final_event_fails_and_a_plain_json_reply_is_read(self):
        rec, _, _, _ = self.run_one(mode="no_final")
        self.assertEqual((rec.status, rec.attempts), ("failed", 3))
        self.assertTrue(any("without a final response" in e for e in rec.errors))
        rec, _, _, _ = self.run_one(mode="plain_json")
        self.assertEqual(rec.status, "ok")

    def test_the_leak_check_works_on_these_records(self):
        rec, _, _, _ = self.run_one()
        self.assertEqual(check_record(rec, load_deny(None)), [])
        self.assertEqual(len(check_record(rec, ("example.org/a",))), 1)                   # the source and the citation are the same URL: one flag


# ---------------------------------------------------------------------------------------------------------------------------
class GoogleRequestTests(unittest.TestCase):
    def test_every_setting_is_pinned(self):
        req = ga.build_request(ga.GoogleCell(model="gemini-4-carbon", level="high"), Q, PERSONA)
        self.assertEqual(req, {"model": "gemini-4-carbon", "input": Q, "system_instruction": PERSONA, "tools": [{"type": "google_search"}],
                               "generation_config": {"thinking_level": "high", "max_output_tokens": 16000}, "store": False})
        self.assertNotIn("system_instruction", ga.build_request(ga.GoogleCell(model="gemini-4-hydrogen", level="low"), Q))

    def test_levels_depend_on_the_model(self):
        ga.GoogleCell(model="gemini-4-hydrogen", level="xhigh").validate()
        for model, level in (("gemini-4-carbon", "xhigh"), ("gemini-4-carbon", "minimal"), ("gemini-9", "low")):
            with self.assertRaises(ValueError, msg=(model, level)):
                ga.GoogleCell(model=model, level=level).validate()

    def test_the_client_sends_the_key_and_the_api_revision_only_in_headers(self):
        c = ga.make_client("k" * 20)
        self.assertEqual(sorted(c._headers), ["Api-Revision", "x-goog-api-key"])
        self.assertEqual(c._headers["Api-Revision"], "2026-05-20")


class GoogleAnswerTests(Base):
    def run_one(self, mode="ok", model="gemini-4-carbon", level="high", repetition=1):
        server = FakeGoogleServer(mode=mode, model=model)
        server.__enter__()
        self.addCleanup(server.__exit__, None, None, None)
        sleeps = []
        ad = ga.GoogleAdapter(ga.make_client(server.key, server.url), ga.GoogleCell(model=model, level=level), self.tmp() / "raw", sleep=sleeps.append)
        rec = ad.answer(run_id="r1", question_id="q1", question_text=Q, system_text=PERSONA, repetition=repetition)
        return rec, server, sleeps

    def test_a_good_answer_becomes_a_record(self):
        rec, server, _ = self.run_one()
        self.assertEqual((rec.status, rec.errors, rec.stop_reason), ("ok", [], "completed"))
        self.assertEqual((rec.arm, rec.vendor, rec.cell_id), ("models", "google", "models:google:gemini-4-carbon:high"))
        self.assertEqual(rec.answer_text, FakeGoogleServer.TEXT)
        self.assertEqual([q.query for q in rec.queries], ["synthetic query one", "synthetic query two"])
        self.assertEqual([(s.url, s.cited) for s in rec.sources], [("https://example.org/g", True)])
        c = rec.citations[0]
        self.assertEqual(FakeGoogleServer.TEXT[c.start_index:c.end_index], c.claim_text)
        self.assertEqual((rec.search_count_logged, rec.search_count_billed, rec.zero_search), (2, None, False))
        self.assertEqual(rec.usage, {"input_tokens": 6000, "output_tokens": 900, "thought_tokens": 1500, "total_tokens": 8400})
        want = 6000 / 1e6 * 4.0 + (900 + 1500) / 1e6 * 20.0 + 2 * 0.014
        self.assertAlmostEqual(rec.cost_usd["total"], want, places=6)
        self.assertEqual(rec.block_types, {"thought": 1, "google_search_call": 1, "google_search_result": 1, "model_output": 1})
        self.assertIn("not the billed count", " ".join(rec.notes))
        self.assertIn("none possible", rec.settings["search_cap"])
        self.assertEqual(len(rec.raw_paths), 2)

    def test_what_the_server_received(self):
        rec, server, _ = self.run_one()
        req = server.requests[0]
        self.assertEqual(req["path"], "/v1beta/interactions")
        self.assertEqual((req["headers"]["x-goog-api-key"], req["headers"]["Api-Revision"]), (server.key, "2026-05-20"))
        self.assertEqual(req["body"], ga.build_request(ga.GoogleCell(model="gemini-4-carbon", level="high"), Q, PERSONA))

    def test_the_key_is_in_no_record_and_no_raw_file(self):
        rec, server, _ = self.run_one()
        self.assertNotIn(server.key, self.all_text(rec))
        rec, server, _ = self.run_one(mode="unauthorized")
        self.assertEqual((rec.status, rec.attempts), ("failed", 1))
        self.assertNotIn(server.key, self.all_text(rec))

    def test_redirect_links_are_noted_and_no_search_is_flagged(self):
        rec, _, _ = self.run_one(mode="redirect")
        self.assertTrue(any("redirect links" in n for n in rec.notes))
        rec, _, _ = self.run_one(mode="no_search")
        self.assertEqual((rec.zero_search, rec.search_count_logged), (True, 0))
        self.assertIn("No web search was run for this answer.", rec.notes)

    def test_each_way_an_answer_can_end(self):
        rec, _, sleeps = self.run_one(mode="incomplete")
        self.assertEqual((rec.status, rec.stop_reason), ("truncated", "incomplete"))
        rec, _, _ = self.run_one(mode="failed")
        self.assertEqual(rec.status, "failed")
        self.assertTrue(any("synthetic failure" in e for e in rec.errors))
        rec, _, _ = self.run_one(mode="empty_answer")
        self.assertEqual(rec.status, "failed")
        self.assertTrue(any("no model_output text" in e for e in rec.errors))
        rec, _, sleeps = self.run_one(mode="bad_shape")
        self.assertEqual((rec.status, rec.attempts, sleeps), ("failed", 1, []))

    def test_rate_limit_is_retried(self):
        rec, server, sleeps = self.run_one(mode="rate_limit")
        self.assertEqual((rec.status, rec.attempts, sleeps), ("ok", 2, [2.0]))

    def test_hydrogen_at_low(self):
        rec, server, _ = self.run_one(model="gemini-4-hydrogen", level="low")
        self.assertEqual((rec.status, rec.cell_id), ("ok", "models:google:gemini-4-hydrogen:low"))
        self.assertAlmostEqual(rec.cost_usd["total"], 6000 / 1e6 * 1.5 + 2400 / 1e6 * 7.5 + 2 * 0.014, places=6)
        self.assertEqual(server.requests[0]["body"]["generation_config"]["thinking_level"], "low")


# ---------------------------------------------------------------------------------------------------------------------------
class ClientSafetyTests(unittest.TestCase):
    def test_the_key_goes_only_to_the_vendor_host_or_loopback(self):
        VendorHTTP("https://api.openai.com", "api.openai.com", {"Authorization": "Bearer x"})
        VendorHTTP("http://127.0.0.1:9", "api.openai.com", {"Authorization": "Bearer x"})
        for bad in ("https://example.org", "http://api.openai.com", "https://api.openai.com.evil.test", "http://evil.test:80", "ftp://127.0.0.1"):
            with self.assertRaises(VendorError, msg=bad):
                VendorHTTP(bad, "api.openai.com", {"Authorization": "Bearer x"})
        with self.assertRaises(VendorError):
            oa.make_client("k", "https://generativelanguage.googleapis.com")
        with self.assertRaises(VendorError):
            ga.make_client("k", "https://api.openai.com")

    def test_keys_come_from_the_environment_by_name_and_the_dedicated_one_wins(self):
        self.assertEqual(oa.api_key_from_env({"OPENAI_API_KEY": "general", "BENCHMARK_OPENAI_API_KEY": "dedicated"}), "dedicated")
        self.assertEqual(ga.api_key_from_env({"GOOGLE_API_KEY": "g", "GEMINI_API_KEY": "gem"}), "gem")
        for fn, name in ((oa.api_key_from_env, "BENCHMARK_OPENAI_API_KEY"), (ga.api_key_from_env, "BENCHMARK_GEMINI_API_KEY")):
            with self.assertRaises(VendorError) as cm:
                fn({})
            self.assertIn(name, str(cm.exception))


class PilotTests(Base):
    def run_pilot(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = pilot_main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_cells_are_parsed(self):
        cells = parse_cells("gpt-6.2-sol:low,gemini-4-carbon:high,gemini-4-hydrogen:low,sonnet-5-5:high", max_uses=3, country="GB")
        self.assertEqual([type(c).__name__ for c in cells], ["OpenAICell", "GoogleCell", "GoogleCell", "AnthropicCell"])
        self.assertEqual((cells[0].max_tool_calls, cells[0].country), (3, "GB"))                    # D23: the same cap and country as Anthropic
        with self.assertRaises(ValueError):
            parse_cells("gemini-4-carbon:xhigh")
        with self.assertRaises(ValueError):
            parse_cells("gpt-6.2-sol:none")

    def test_a_dry_run_of_all_vendors_with_three_repetitions(self):
        d = str(self.tmp())
        code, out, err = self.run_pilot(["--cells", "gpt-6.2-sol:low,gpt-6.2-sol:high,gemini-4-carbon:high,gemini-4-hydrogen:low,sonnet-5-5:low,oracle:graph",
                                         "--repetitions", "3", "--no-langfuse", "--out", d, "--run-id", "tv"])
        rows = [json.loads(line) for line in (Path(d) / "answers.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(len(rows), 2 * 6 * 3)
        self.assertEqual({r["status"] for r in rows}, {"ok"})
        self.assertEqual({r["vendor"] for r in rows}, {"openai", "google", "anthropic", "meatcode"})
        groups = {}
        for r in rows:
            groups.setdefault((r["question_id"], r["cell_id"]), []).append(r["repetition"])
        self.assertTrue(all(sorted(v) == [1, 2, 3] for v in groups.values()))
        self.assertEqual(len({r["trace_id"] for r in rows}), len(rows))

    def test_the_persona_text_stays_out_of_the_records_and_only_the_raw_requests_keep_it(self):
        d = self.tmp()
        marker = "PERSONA-TEXT-MARKER-" + "z" * 12
        persona = d / "persona.txt"
        persona.write_text(marker + " synthetic persona.", encoding="utf-8")
        out = d / "run"
        code, _, err = self.run_pilot(["--cells", "gpt-6.2-sol:low,gemini-4-hydrogen:low,sonnet-5-5:low", "--no-langfuse", "--out", str(out),
                                       "--run-id", "tp", "--system-file", str(persona)])
        self.assertEqual((code, err), (0, ""))
        files = [p for p in out.rglob("*") if p.is_file()]
        holders = sorted(p.name.split(".", 1)[1] if p.name.endswith(".request.json") else p.name
                         for p in files if marker in p.read_text(encoding="utf-8", errors="replace"))
        self.assertEqual(holders, ["request.json"] * 6)               # 3 cells x 2 questions; the raw request is the audit copy
        records = (out / "answers.jsonl").read_text(encoding="utf-8")
        self.assertNotIn(marker, records)

    def test_check_env_lists_names_only(self):
        secret = "S3CRET-" + "v" * 30
        env = {"OPENAI_API_KEY": secret, "ANTHROPIC_API_KEY": secret}
        cells = parse_cells("gpt-6.2-sol:low,gemini-4-carbon:low,sonnet-5-5:low")
        report = env_report(cells, langfuse=True, judge=True, oracle_env=Path("/nonexistent.env"), environ=env)
        self.assertEqual([(n, ok) for n, ok in report], [
            ("ANTHROPIC_API_KEY", True), ("BENCHMARK_OPENAI_API_KEY or OPENAI_API_KEY", True),
            ("BENCHMARK_GEMINI_API_KEY or GEMINI_API_KEY or GOOGLE_API_KEY", False),
            ("BENCHMARK_DEEPINFRA_API_KEY or DEEPINFRA_API_KEY", False), ("LANGFUSE_PUBLIC_KEY", False),
            ("LANGFUSE_SECRET_KEY", False), ("LANGFUSE_BASE_URL", False)])
        self.assertNotIn(secret, json.dumps(report))
        with mock.patch.dict(os.environ, env, clear=True):
            code, out, err = self.run_pilot(["--cells", "gpt-6.2-sol:low,gemini-4-carbon:low", "--check-env"])
        self.assertEqual(code, 2)
        self.assertIn("MISSING  BENCHMARK_GEMINI_API_KEY", out)
        self.assertNotIn(secret, out + err)

    def test_a_live_run_stops_early_and_names_what_is_missing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            code, out, err = self.run_pilot(["--live", "--confirm-spend", "--cells", "gpt-6.2-sol:low", "--questions", str(Path(__file__)),
                                             "--no-langfuse", "--out", str(self.tmp())])
        self.assertEqual(code, 2)
        self.assertIn("BENCHMARK_OPENAI_API_KEY or OPENAI_API_KEY", err)
        self.assertNotIn("ANTHROPIC", err)                                           # no Anthropic cell was asked for
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "x" * 20}, clear=True):
            code, out, err = self.run_pilot(["--live", "--confirm-spend", "--cells", "gpt-6.2-sol:low", "--questions", str(Path(__file__)),
                                             "--out", str(self.tmp())])
        self.assertEqual(code, 2)
        self.assertIn("LANGFUSE_PUBLIC_KEY", err)
        self.assertIn("--no-langfuse", err)


if __name__ == "__main__":
    unittest.main(verbosity=1)
