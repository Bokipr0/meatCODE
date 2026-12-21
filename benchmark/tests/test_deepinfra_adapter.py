# Last updated: 2026-12-21 23:38 UTC · Claude (Sonnet 5.5, advisory 2) · D94: run 1 is 13 cells · earlier 2026-12-21 21:20 UTC · Claude (Sonnet 5.5, advisory) · NEW (D82): tests for the DeepSeek V4.1 Flash CALIBRATION cell (benchmark/deepinfra_adapter.py, answer_record calibration constants, the fake answerer, run_pilot / lanes / smoke wiring); fake loopback server only, no network, no cost
"""Run:  /usr/local/bin/python3 benchmark/tests/test_deepinfra_adapter.py   (from anywhere)"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import answer_record, connect, deepinfra_adapter as da, judge as judge_mod, lanes, smoke
from benchmark.fakes import FakeDeepInfraAnswerServer
from benchmark.run_pilot import RUN1_CELLS, arm_vendor, env_report, estimate, main as pilot_main, parse_cells, settings_of
from benchmark.vendor_http import VendorError

Q = "A synthetic question about thiols?"
SYSTEM = "SYSTEM-MARKER: a synthetic shared prompt."
MARKER = FakeDeepInfraAnswerServer.REASONING_MARKER
CELL = "calibration:deepinfra:deepseek-v4.1-flash-1214:high"


class Base(unittest.TestCase):
    def tmp(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        return d

    def ask(self, mode="ok", *, key=None, repetition=1, level="high"):
        """One answer through the adapter against the fake server -> (record, fake, raw folder, the waits the adapter asked for)."""
        waits: list = []
        raw = self.tmp()
        with FakeDeepInfraAnswerServer(mode=mode) as fake:
            client = da.make_client(key or fake.key, fake.url)
            adapter = da.DeepInfraAdapter(client, da.DeepInfraCell(model="deepseek-v4.1-flash-1214", level=level), raw, sleep=waits.append)
            rec = adapter.answer(run_id="rt", question_id="q1", question_text=Q, system_text=SYSTEM, repetition=repetition)
        return rec, fake, raw, waits

    def everything(self, rec):
        """The record as written to answers.jsonl, plus every raw file it points at."""
        return json.dumps(rec.to_json()), "".join(Path(p).read_text(encoding="utf-8") for p in rec.raw_paths)


# ---------------------------------------------------------------------------------------------------------------------------
class DefinitionTests(unittest.TestCase):
    def test_the_cell_id_and_the_one_place_that_defines_it(self):
        cell = da.DeepInfraCell(model="deepseek-v4.1-flash-1214")
        self.assertEqual(cell.cell, CELL)
        self.assertEqual(cell.level, "high")
        self.assertEqual(cell.api_model, "deepseek-ai/DeepSeek-V4.1-Flash-1214")
        self.assertEqual(answer_record.CALIBRATION_ARM, "calibration")
        self.assertEqual(answer_record.CALIBRATION_CELLS, (CELL,))
        self.assertEqual(da.ARM, answer_record.CALIBRATION_ARM)

    def test_is_calibration_reads_the_id_the_record_and_the_flag(self):
        self.assertTrue(answer_record.is_calibration(CELL))
        self.assertFalse(answer_record.is_calibration("models:openai:gpt-6.2-sol:low"))
        self.assertFalse(answer_record.is_calibration("meatcode:meatcode:oracle:graph"))
        self.assertTrue(answer_record.is_calibration({"cell_id": CELL}))
        self.assertTrue(answer_record.is_calibration({"cell_id": "x:y:z:w", "arm": "calibration"}))
        self.assertTrue(answer_record.is_calibration({"cell_id": "models:a:b:c", "settings": {"calibration": True}}))
        self.assertFalse(answer_record.is_calibration({"cell_id": "models:a:b:c", "settings": {"calibration": False}}))
        self.assertFalse(answer_record.is_calibration({"cell_id": "models:a:b:c"}))
        self.assertFalse(answer_record.is_calibration({}))

    def test_the_cell_is_validated(self):
        for bad in (dict(model="deepseek-v9"), dict(level="none"), dict(level="xhigh")):
            with self.assertRaises(ValueError, msg=str(bad)):
                da.DeepInfraCell(**{"model": "deepseek-v4.1-flash-1214", **bad}).validate()
        for level in ("low", "medium", "high", "max"):
            da.DeepInfraCell(model="deepseek-v4.1-flash-1214", level=level).validate()

    def test_it_shares_the_judges_host_key_names_and_price(self):
        self.assertEqual((da.HOST, da.BASE_URL, da.ENV_KEYS), (judge_mod.HOST, judge_mod.BASE_URL, judge_mod.ENV_KEYS))
        self.assertEqual(judge_mod.PRICES[da.MODELS["deepseek-v4.1-flash-1214"]], (0.20, 0.60, 0.006))

    def test_the_key_goes_to_the_judges_host_only(self):
        with self.assertRaises(VendorError):
            da.make_client("k", "https://api.openai.com/v1")
        da.make_client("k", "https://api.deepinfra.com/v1/openai")
        da.make_client("k", "http://127.0.0.1:9/v1/openai")

    def test_keys_come_from_the_environment_by_name_and_the_dedicated_one_wins(self):
        self.assertEqual(da.api_key_from_env({"DEEPINFRA_API_KEY": "general", "BENCHMARK_DEEPINFRA_API_KEY": "dedicated"}), "dedicated")
        self.assertEqual(da.api_key_from_env({"DEEPINFRA_API_KEY": "general"}), "general")
        with self.assertRaises(VendorError) as cm:
            da.api_key_from_env({})
        self.assertIn("BENCHMARK_DEEPINFRA_API_KEY", str(cm.exception))


class RequestTests(unittest.TestCase):
    def test_every_setting_is_pinned(self):
        req = da.build_request(da.DeepInfraCell(model="deepseek-v4.1-flash-1214", level="high"), Q, SYSTEM)
        self.assertEqual(req, {"model": "deepseek-ai/DeepSeek-V4.1-Flash-1214",
                               "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": Q}],
                               "reasoning_effort": "high", "max_tokens": 16000})
        for absent in ("temperature", "top_p", "top_k", "seed", "response_format", "tools", "tool_choice", "stream", "web_search", "stop"):
            self.assertNotIn(absent, req)

    def test_without_a_shared_prompt_there_is_only_the_question(self):
        req = da.build_request(da.DeepInfraCell(model="deepseek-v4.1-flash-1214"), Q)
        self.assertEqual(req["messages"], [{"role": "user", "content": Q}])

    def test_the_settings_say_calibration_no_tools_and_no_reasoning_in_the_record(self):
        s = da.settings_for(da.DeepInfraCell(model="deepseek-v4.1-flash-1214"))
        self.assertIs(s["calibration"], True)
        self.assertIn("no web search", s["tool"])
        self.assertEqual((s["pinned_model"], s["host"], s["reasoning_effort"], s["max_tokens"]),
                         ("deepseek-ai/DeepSeek-V4.1-Flash-1214", "api.deepinfra.com", "high", 16000))
        self.assertIn("never", s["reasoning_in_record"])


class ReplyAndCostTests(unittest.TestCase):
    def reply(self, content, **usage):
        return {"model": "m", "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": content, "reasoning_content": "HIDDEN"}}],
                "usage": usage or {"prompt_tokens": 10, "completion_tokens": 20}}

    def test_a_think_block_in_the_content_is_cut_out(self):
        p = da.parse_reply(self.reply("<think>step one\nstep two</think>\n\nThe answer."))
        self.assertEqual((p["answer"], p["had_think"]), ("The answer.", True))
        p = da.parse_reply(self.reply("<THINK>x</THINK>A<think>y</think>B"))
        self.assertEqual(p["answer"], "AB")

    def test_an_unclosed_think_block_is_not_an_answer(self):
        p = da.parse_reply(self.reply("<think>the reasoning never ended"))
        self.assertEqual(p["answer"], "")
        self.assertEqual(da.status_of(p)[0], "failed")

    def test_the_reasoning_content_is_noticed_but_never_returned_as_text(self):
        p = da.parse_reply(self.reply("Plain answer."))
        self.assertTrue(p["reasoning_present"])
        self.assertEqual(p["answer"], "Plain answer.")
        self.assertNotIn("HIDDEN", json.dumps(p))

    def test_usage_is_read_with_cached_and_reasoning_tokens(self):
        p = da.parse_reply(self.reply("A", prompt_tokens=1500, completion_tokens=5000, total_tokens=6500, estimated_cost=0.0033,
                                      prompt_tokens_details={"cached_tokens": 500}, completion_tokens_details={"reasoning_tokens": 4200}))
        self.assertEqual(p["usage"], {"input_tokens": 1500, "output_tokens": 5000, "total_tokens": 6500, "cached_input_tokens": 500, "reasoning_tokens": 4200})
        self.assertEqual(p["reported_cost_usd"], 0.0033)

    def test_missing_usage_parts_are_left_out_not_invented(self):
        p = da.parse_reply(self.reply("A", prompt_tokens=10, completion_tokens=20))
        self.assertNotIn("reasoning_tokens", p["usage"])
        self.assertEqual((p["usage"]["total_tokens"], p["usage"]["cached_input_tokens"], p["reported_cost_usd"]), (30, 0, None))

    def test_a_reply_that_is_no_chat_completion_raises(self):
        for bad in ({}, {"choices": []}, {"choices": [{}]}, {"choices": ["x"]}, {"choices": [{"message": None}]}):
            with self.assertRaises(ValueError, msg=str(bad)):
                da.parse_reply(bad)

    def test_the_cost_formula(self):
        usage = {"input_tokens": 1500, "cached_input_tokens": 500, "output_tokens": 5000}
        c = da.cost_usd("deepseek-ai/DeepSeek-V4.1-Flash-1214", usage)
        self.assertAlmostEqual(c["input"], (1000 * 0.20 + 500 * 0.006) / 1e6, places=6)
        self.assertAlmostEqual(c["output"], 5000 * 0.60 / 1e6, places=6)
        self.assertAlmostEqual(c["total"], c["input"] + c["output"], places=6)
        self.assertAlmostEqual(da.cost_usd("deepseek-ai/DeepSeek-V4.1-Flash-1214", {"input_tokens": 100, "cached_input_tokens": 900, "output_tokens": 0})["input"],
                               100 * 0.006 / 1e6, places=6)                       # cached tokens cannot exceed the input tokens

    def test_status_follows_the_finish_reason(self):
        base = {"answer": "text", "finish_reason": "stop"}
        self.assertEqual(da.status_of(base), ("ok", "stop"))
        self.assertEqual(da.status_of({**base, "finish_reason": "length"}), ("truncated", "length"))
        self.assertEqual(da.status_of({**base, "finish_reason": "content_filter"}), ("refusal", "content_filter"))
        self.assertEqual(da.status_of({**base, "answer": ""})[0], "failed")


# ---------------------------------------------------------------------------------------------------------------------------
class AdapterTests(Base):
    def test_a_good_answer_fills_the_shared_record(self):
        rec, fake, raw, _ = self.ask()
        self.assertEqual((rec.status, rec.stop_reason, rec.attempts), ("ok", "stop", 1))
        self.assertEqual((rec.cell_id, rec.arm, rec.vendor, rec.level), (CELL, "calibration", "deepinfra", "high"))
        self.assertEqual((rec.model_requested, rec.model_returned), ("deepseek-ai/DeepSeek-V4.1-Flash-1214", "deepseek-ai/DeepSeek-V4.1-Flash-1214"))
        self.assertEqual(rec.answer_text, FakeDeepInfraAnswerServer.TEXT)
        self.assertEqual((rec.question_id, rec.repetition, rec.run_id), ("q1", 1, "rt"))
        self.assertTrue(rec.trace_id)
        self.assertIs(rec.settings["calibration"], True)
        self.assertEqual((rec.sources, rec.citations), ([], []))
        self.assertEqual((rec.search_count_logged, rec.search_count_billed, rec.zero_search), (0, None, False))
        self.assertEqual(rec.usage["reasoning_tokens"], 4200)
        self.assertEqual(rec.usage["reported_cost_usd"], 0.0033)
        self.assertAlmostEqual(rec.cost_usd["total"], (1000 * 0.20 + 500 * 0.006) / 1e6 + 5000 * 0.60 / 1e6, places=6)
        self.assertEqual(rec.block_types, {"message": 1, "reasoning": 1})
        self.assertTrue(any("Calibration cell" in n for n in rec.notes))
        self.assertTrue(answer_record.is_calibration(rec))

    def test_the_request_on_the_wire_is_the_pinned_one(self):
        rec, fake, raw, _ = self.ask()
        post = [r for r in fake.requests if r["method"] == "POST"]
        self.assertEqual(len(post), 1)
        self.assertEqual(post[0]["path"], "/v1/openai/chat/completions")
        self.assertEqual(post[0]["body"], da.build_request(da.DeepInfraCell(model="deepseek-v4.1-flash-1214"), Q, SYSTEM))

    def test_the_key_is_only_in_the_header(self):
        rec, fake, raw, _ = self.ask()
        self.assertEqual(fake.requests[0]["headers"]["Authorization"], "Bearer " + fake.key)
        for text in self.everything(rec):
            self.assertNotIn(fake.key, text)
        self.assertNotIn(fake.key, json.dumps(fake.requests[0]["body"]))

    def test_the_hidden_reasoning_is_in_the_raw_file_only(self):
        rec, fake, raw, _ = self.ask()
        record_json, raw_text = self.everything(rec)
        self.assertIn(MARKER, raw_text)                         # the raw reply is kept exactly as received
        self.assertNotIn(MARKER, record_json)                   # the record is an index over it: no reasoning
        self.assertNotIn(MARKER, rec.answer_text)
        self.assertEqual(len(rec.raw_paths), 2)
        self.assertEqual(len(rec.raw_sha256), 2)

    def test_the_raw_files_match_their_hashes(self):
        rec, *_ = self.ask()
        for path, sha in zip(rec.raw_paths, rec.raw_sha256):
            self.assertEqual(answer_record.sha256_text(Path(path).read_text(encoding="utf-8")), sha)
        names = sorted(Path(p).name for p in rec.raw_paths)
        self.assertTrue(names[0].endswith(".request.json") and names[1].endswith(".response.json"))

    def test_the_shared_prompt_is_in_the_raw_request_only(self):
        rec, *_ = self.ask()
        record_json, _ = self.everything(rec)
        self.assertNotIn("SYSTEM-MARKER", record_json)
        self.assertIn("SYSTEM-MARKER", Path(rec.raw_paths[0]).read_text(encoding="utf-8"))

    def test_an_inline_think_block_is_cut_out_and_said(self):
        rec, _, _, _ = self.ask("think_inline")
        self.assertEqual((rec.status, rec.answer_text), ("ok", FakeDeepInfraAnswerServer.TEXT))
        self.assertNotIn(MARKER, rec.answer_text)
        self.assertNotIn(MARKER, self.everything(rec)[0])
        self.assertIn(MARKER, self.everything(rec)[1])
        self.assertTrue(any("<think>" in n for n in rec.notes))

    def test_an_unclosed_think_block_fails_the_answer(self):
        rec, *_ = self.ask("think_unclosed")
        self.assertEqual(rec.status, "failed")
        self.assertEqual(rec.answer_text, "")
        self.assertNotIn(MARKER, self.everything(rec)[0])

    def test_a_cut_off_reply_is_truncated(self):
        rec, *_ = self.ask("truncated")
        self.assertEqual((rec.status, rec.stop_reason), ("truncated", "length"))
        self.assertTrue(any("max_tokens" in n for n in rec.notes))
        self.assertTrue(rec.answer_text)

    def test_a_content_filter_is_a_refusal(self):
        rec, *_ = self.ask("content_filter")
        self.assertEqual((rec.status, rec.stop_reason), ("refusal", "content_filter"))

    def test_an_empty_answer_fails(self):
        rec, *_ = self.ask("empty_content")
        self.assertEqual(rec.status, "failed")
        self.assertTrue(any("no answer" in e for e in rec.errors))

    def test_a_reply_from_another_model_fails(self):
        rec, *_ = self.ask("wrong_model")
        self.assertEqual(rec.status, "failed")
        self.assertTrue(any("not the pinned" in e for e in rec.errors))

    def test_a_reply_without_choices_fails(self):
        rec, *_ = self.ask("no_choices")
        self.assertEqual(rec.status, "failed")
        self.assertTrue(rec.errors)
        self.assertEqual(rec.answer_text, "")

    def test_a_reply_that_is_not_a_json_object_is_tried_again_then_fails(self):
        rec, fake, _, waits = self.ask("not_json")
        self.assertEqual((rec.status, rec.attempts), ("failed", 3))
        self.assertEqual(len([r for r in fake.requests if r["method"] == "POST"]), 3)
        self.assertEqual(waits, [2.0, 4.0])

    def test_a_rate_limit_is_retried_with_a_back_off(self):
        rec, fake, _, waits = self.ask("rate_limit")
        self.assertEqual((rec.status, rec.attempts), ("ok", 2))
        self.assertEqual(waits, [2.0])
        self.assertEqual(len([r for r in fake.requests if r["method"] == "POST"]), 2)

    def test_a_server_error_is_tried_three_times_then_the_answer_fails(self):
        rec, fake, raw, waits = self.ask("always_500")
        self.assertEqual((rec.status, rec.attempts), ("failed", 3))
        self.assertEqual(waits, [2.0, 4.0])
        self.assertTrue(any("HTTP 500" in e for e in rec.errors))
        self.assertEqual(len(rec.raw_paths), 1)                 # only the request: there is no reply to keep
        self.assertEqual(rec.answer_text, "")

    def test_a_refused_key_stops_at_once_and_says_so(self):
        rec, fake, _, waits = self.ask(key="the-wrong-key")
        self.assertEqual((rec.status, rec.attempts), ("failed", 1))
        self.assertEqual(waits, [])
        self.assertTrue(any("refused the key" in e for e in rec.errors))
        self.assertNotIn("the-wrong-key", json.dumps(rec.to_json()))

    def test_a_rate_limit_waits_what_the_host_asks_but_never_more_than_a_minute(self):
        class Stub:
            def __init__(self, retry_after):
                self.retry_after, self.calls = retry_after, 0

            def post(self, path, body, timeout=0.0, stream=False):
                self.calls += 1
                if self.calls == 1:
                    return 429, {"retry-after": self.retry_after}, "{}", []
                return 200, {}, json.dumps({"model": da.MODELS["deepseek-v4.1-flash-1214"], "choices": [{"finish_reason": "stop", "message": {"content": "A"}}],
                                            "usage": {"prompt_tokens": 1, "completion_tokens": 1}}), []
        for header, expected in (("7", 7.0), ("999", 60.0), ("soon", 2.0)):
            waits: list = []
            a = da.DeepInfraAdapter(Stub(header), da.DeepInfraCell(model="deepseek-v4.1-flash-1214"), self.tmp(), sleep=waits.append)
            rec = a.answer(run_id="r", question_id="q", question_text=Q)
            self.assertEqual((rec.status, rec.attempts, waits), ("ok", 2, [expected]), header)

    def test_the_trace_id_is_stable_and_differs_by_repetition_and_question(self):
        a = da.DeepInfraAdapter(None, da.DeepInfraCell(model="deepseek-v4.1-flash-1214"), Path("."))
        self.assertEqual(a.trace_id("r", "q1", 1), a.trace_id("r", "q1", 1))
        self.assertNotEqual(a.trace_id("r", "q1", 1), a.trace_id("r", "q1", 2))
        self.assertNotEqual(a.trace_id("r", "q1", 1), a.trace_id("r", "q2", 1))
        self.assertNotEqual(a.trace_id("r", "q1", 1), a.trace_id("s", "q1", 1))
        rec = self.ask(repetition=2)[0]
        self.assertEqual(rec.trace_id, da.DeepInfraAdapter(None, da.DeepInfraCell(model="deepseek-v4.1-flash-1214"), Path(".")).trace_id("rt", "q1", 2))

    def test_the_level_is_what_is_asked(self):
        rec, fake, *_ = self.ask(level="low")
        self.assertEqual(fake.requests[0]["body"]["reasoning_effort"], "low")
        self.assertEqual(rec.cell_id, "calibration:deepinfra:deepseek-v4.1-flash-1214:low")


# ---------------------------------------------------------------------------------------------------------------------------
class PilotTests(Base):
    def run_pilot(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = pilot_main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_the_cell_is_parsed_with_its_level(self):
        (c,) = parse_cells("deepseek-v4.1-flash-1214:high")
        self.assertIsInstance(c, da.DeepInfraCell)
        self.assertEqual((c.cell, c.level), (CELL, "high"))
        self.assertEqual(parse_cells("deepseek-v4.1-flash-1214")[0].level, "high")
        self.assertEqual(parse_cells("deepseek-v4.1-flash-1214:low")[0].level, "low")
        with self.assertRaises(ValueError):
            parse_cells("deepseek-v4.1-flash-1214:none")
        with self.assertRaises(ValueError):
            parse_cells("deepseek-v9:high")

    def test_run_1_has_no_calibration_cell_and_stays_the_twelve_of_d60_plus_the_improved_graph_cell(self):
        cells = parse_cells(RUN1_CELLS)
        self.assertEqual(len(cells), 13)                                     # D94: 12 + the improved local graph cell
        self.assertFalse(any(answer_record.is_calibration(c.cell) for c in cells))

    def test_the_estimate_is_the_price_of_a_short_prompt_and_a_long_reasoned_answer(self):
        (c,) = parse_cells("deepseek-v4.1-flash-1214:high")
        self.assertAlmostEqual(estimate(c), (1500 * 0.20 + 5000 * 0.60) / 1e6, places=6)

    def test_the_environment_check_names_the_judges_key_once(self):
        cells = parse_cells("deepseek-v4.1-flash-1214:high")
        self.assertEqual(env_report(cells, langfuse=False, judge=False, oracle_env=Path("/nonexistent.env"), environ={}),
                         [("BENCHMARK_DEEPINFRA_API_KEY or DEEPINFRA_API_KEY", False)])
        both = env_report(cells, langfuse=False, judge=True, oracle_env=Path("/nonexistent.env"), environ={"DEEPINFRA_API_KEY": "x" * 20})
        self.assertEqual(both, [("BENCHMARK_DEEPINFRA_API_KEY or DEEPINFRA_API_KEY", True)])
        self.assertNotIn("x" * 20, json.dumps(both))

    def test_the_tracing_context_and_the_settings_say_calibration(self):
        (c,) = parse_cells("deepseek-v4.1-flash-1214:high")
        self.assertEqual(arm_vendor(c), ("calibration", "deepinfra"))
        self.assertEqual(settings_of(c), da.settings_for(c))
        self.assertIs(settings_of(c)["calibration"], True)

    def test_the_lane_is_its_own(self):
        (c,) = parse_cells("deepseek-v4.1-flash-1214:high")
        self.assertEqual(lanes.provider_lane(c), "deepinfra:deepseek-v4.1-flash-1214")
        self.assertEqual(lanes.lane_of(c), "deepinfra:deepseek-v4.1-flash-1214")

    def test_a_dry_run_of_the_cell_beside_other_cells(self):
        d = str(self.tmp())
        code, out, err = self.run_pilot(["--cells", "deepseek-v4.1-flash-1214:high,sonnet-5-5:low,oracle:graph", "--repetitions", "2",
                                         "--no-langfuse", "--out", d, "--run-id", "td"])
        rows = [json.loads(line) for line in (Path(d) / "answers.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(len(rows), 2 * 3 * 2)
        self.assertEqual({r["status"] for r in rows}, {"ok"})
        mine = [r for r in rows if r["cell_id"] == CELL]
        self.assertEqual(len(mine), 4)
        self.assertEqual({(r["arm"], r["vendor"]) for r in mine}, {("calibration", "deepinfra")})
        self.assertTrue(all(r["settings"]["calibration"] is True for r in mine))
        self.assertTrue(all(answer_record.is_calibration(r) for r in mine))
        self.assertFalse(any(answer_record.is_calibration(r) for r in rows if r["cell_id"] != CELL))
        self.assertEqual(len({r["trace_id"] for r in rows}), len(rows))
        self.assertTrue(all(MARKER not in json.dumps(r) for r in rows))

    def test_the_persona_text_stays_out_of_the_records(self):
        d = self.tmp()
        marker = "PERSONA-TEXT-MARKER-" + "z" * 12
        persona = d / "persona.txt"
        persona.write_text(marker + " synthetic persona.", encoding="utf-8")
        out = d / "run"
        code, _, err = self.run_pilot(["--cells", "deepseek-v4.1-flash-1214:high", "--no-langfuse", "--out", str(out), "--run-id", "tp", "--system-file", str(persona)])
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn(marker, (out / "answers.jsonl").read_text(encoding="utf-8"))
        holders = [p.name for p in out.rglob("*.request.json") if marker in p.read_text(encoding="utf-8")]
        self.assertEqual(len(holders), 2)                       # the raw requests of the two synthetic questions are the audit copy


# ---------------------------------------------------------------------------------------------------------------------------
class ConnectTests(Base):
    def test_the_calibration_lane_is_checked_against_the_public_model_list_and_never_as_google(self):
        cells = parse_cells("deepseek-v4.1-flash-1214:high")
        with contextlib.ExitStack() as stack:
            (lc,) = [x for x in connect.check_lanes(cells, live=False, stack=stack, judge=False)]
        self.assertEqual(lc.lane, "deepinfra:deepseek-v4.1-flash-1214")
        self.assertEqual([(n, level) for n, level, _ in lc.checks], [("model", connect.PASS), ("key", connect.WARN)])
        self.assertIn("DeepSeek-V4.1-Flash-1214", lc.checks[0][2])
        self.assertFalse(any("Google" in d for _, _, d in lc.checks))

    def test_a_model_the_list_no_longer_offers_is_a_failure(self):
        from unittest import mock
        from benchmark.fakes import FakeDeepInfraServer
        with mock.patch.object(connect, "FakeDeepInfraServer", lambda: FakeDeepInfraServer(mode="catalog_missing")), contextlib.ExitStack() as stack:
            checks = connect.check_calibration_lane("deepseek-v4.1-flash-1214", False, stack)
        self.assertEqual(checks[0][:2], ("model", connect.FAIL))
        self.assertIn("not in DeepInfra's model list", checks[0][2])


# ---------------------------------------------------------------------------------------------------------------------------
class SmokeTests(Base):
    def record(self, **changes):
        rec, *_ = self.ask()
        d = rec.to_json()
        d.update(changes)
        return d

    def checks(self, rec):
        return {name: (level, detail) for name, level, detail in smoke.check_record(rec, da.DeepInfraCell(model="deepseek-v4.1-flash-1214"))}

    def test_the_family_is_its_own_and_not_in_the_default_cells(self):
        (c,) = parse_cells("deepseek-v4.1-flash-1214:high")
        self.assertEqual(smoke.family_of(c), "deepinfra")
        self.assertIn("deepinfra", smoke.ALL_FAMILIES)
        self.assertIn("deepinfra", smoke.STAGES)
        self.assertNotIn("deepinfra", smoke.FAMILIES)                  # the default smoke test covers the run 1 families only
        self.assertNotIn("deepseek", smoke.DEFAULT_CELLS)

    def test_a_good_calibration_answer_passes_its_own_checks_and_has_no_source_checks(self):
        got = self.checks(self.record())
        for name in ("answered", "raw record", "search", "answer text", "reasoning", "settings", "citation form"):
            self.assertEqual(got[name][0], smoke.PASS, (name, got[name]))
        for name in ("sources", "citations", "search count", "own site"):
            self.assertNotIn(name, got)

    def test_the_smoke_runner_tests_the_cell_alone_with_no_failure(self):
        d = self.tmp()
        q = d / "q.jsonl"
        q.write_text(json.dumps({"id": "smk-x", "text": Q, "class": "practical"}) + "\n", encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = smoke.main(["--cells", "deepseek-v4.1-flash-1214:high", "--only", "deepinfra", "--out", str(d / "o"), "--run-id", "bm-smoke-cal",
                             "--questions", str(q), "--question-id", "smk-x"])
        self.assertEqual((rc, err.getvalue()), (0, ""), out.getvalue())
        report = json.loads((d / "o" / "smoke_report.json").read_text(encoding="utf-8"))
        self.assertNotEqual(report["verdict"], smoke.FAIL)
        self.assertEqual([(c["cell"], c["family"]) for c in report["cells"]], [(CELL, "deepinfra")])
        self.assertTrue((d / "o" / "smoke_deepinfra.log").exists())
        self.assertNotIn(Q, json.dumps(report) + out.getvalue())          # the question text stays out of the report and the screen

    def test_a_missing_calibration_flag_fails(self):
        rec = self.record()
        rec["settings"] = {k: v for k, v in rec["settings"].items() if k != "calibration"}
        self.assertEqual(self.checks(rec)["settings"][0], smoke.FAIL)

    def test_a_think_tag_in_the_answer_text_fails(self):
        self.assertEqual(self.checks(self.record(answer_text="<think>x</think> The answer."))["answer text"][0], smoke.FAIL)

    def test_no_reasoning_tokens_with_reasoning_on_warns(self):
        rec = self.record()
        rec["usage"] = {k: v for k, v in rec["usage"].items() if k != "reasoning_tokens"}
        self.assertEqual(self.checks(rec)["reasoning"][0], smoke.WARN)

    def test_a_logged_search_fails_the_search_check(self):
        self.assertEqual(self.checks(self.record(search_count_logged=2))["search"][0], smoke.FAIL)


if __name__ == "__main__":
    unittest.main(verbosity=1)
