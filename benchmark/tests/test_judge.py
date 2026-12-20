# Last updated: 2026-12-20 16:50 UTC · Claude (Sonnet 5.5, advisory 2) · D50: the judge's token cap is 24,000 · earlier 2026-12-19 23:41 UTC · Claude (Sonnet 5.5, advisory) · default model is V4.1 Flash · earlier 2026-12-19 23:18 UTC: compare-effort tests · earlier 2026-12-19 22:57 UTC: NEW: tests for the DeepSeek judge through DeepInfra (benchmark/judge.py) against a fake local server; no network, no cost
"""Run:  /usr/local/bin/python3 benchmark/tests/test_judge.py   (from anywhere)"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark.fakes import FakeDeepInfraServer
from benchmark.judge import (DEFAULT_MODEL, KEYPOINT_SCHEMA, DeepInfraClient, Judge, JudgeConfig, JudgeError, agreement,
                             api_key_from_env, catalog_entry, check_quotes, compare_effort, check_schema, estimate_cost, keypoint_prompt,
                             main as judge_main, parse_json_reply, run_two_passes)

KEY = "k" * 32            # a made-up value; it must never be found in any record, file or message
ANSWER = "Two sulfur compounds are named as meaty. No odour thresholds are given for either of them."
POINTS = [("k1", "Names at least two aroma compounds."), ("k2", "Gives an odour threshold.")]


class Case(unittest.TestCase):
    def serve(self, **kw):
        server = FakeDeepInfraServer(key=KEY, **kw)
        server.__enter__()
        self.addCleanup(server.__exit__, None, None, None)
        return server

    def judge(self, server, **cfg):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        sleeps = []
        j = Judge(DeepInfraClient(KEY, server.url), JudgeConfig(**cfg), tmp / "raw", sleep=sleeps.append)
        j.sleeps, j.tmp = sleeps, tmp
        return j

    def call(self, j, pass_no=1, order="forward", answer=ANSWER, **kw):
        system, user = keypoint_prompt(answer, POINTS, order)
        return j.call(run_id="r1", answer_trace_id="abc123", recipe="example-keypoints", pass_no=pass_no, system=system, user=user,
                      schema=KEYPOINT_SCHEMA, answer_text=answer, order=order, **kw)


class CallTests(Case):
    def test_a_good_call_becomes_a_record(self):
        server = self.serve()
        j = self.judge(server)
        rec = self.call(j)
        self.assertEqual((rec.status, rec.errors, rec.schema_problems, rec.quote_problems), ("ok", [], [], []))
        self.assertEqual([i["id"] for i in rec.verdicts["items"]], ["k1", "k2"])
        self.assertEqual((rec.model_requested, rec.model_returned, rec.finish_reason, rec.attempts), (DEFAULT_MODEL, DEFAULT_MODEL, "stop", 1))
        self.assertEqual(rec.usage["prompt_tokens"], 1200)
        self.assertAlmostEqual(rec.cost_usd, 1200 / 1e6 * 0.20 + 800 / 1e6 * 0.60, places=6)
        self.assertEqual(rec.reported_cost_usd, 0.0036)
        self.assertEqual(len(rec.raw_paths), 2)
        for path in rec.raw_paths:
            self.assertTrue(Path(path).exists())
        self.assertEqual(rec.config_sha256, JudgeConfig().sha256())

    def test_what_is_sent_is_pinned_and_narrow(self):
        server = self.serve()
        self.call(self.judge(server))
        req = [r for r in server.requests if r["method"] == "POST"][0]
        body = req["body"]
        self.assertTrue(req["path"].endswith("/chat/completions"))
        self.assertEqual(req["headers"]["Authorization"], "Bearer " + KEY)
        self.assertEqual(body["model"], "deepseek-ai/DeepSeek-V4.1-Flash-1214")
        self.assertEqual((body["temperature"], body["reasoning_effort"], body["max_tokens"]), (0.0, "high", 24000))
        self.assertEqual(body["response_format"]["type"], "json_schema")
        self.assertTrue(body["response_format"]["json_schema"]["strict"])
        self.assertEqual(sorted(body), ["max_tokens", "messages", "model", "reasoning_effort", "response_format", "temperature"])
        self.assertEqual([m["role"] for m in body["messages"]], ["system", "user"])
        self.assertIn("ONLY from the answer text", body["messages"][0]["content"])

    def test_the_key_is_in_no_record_and_no_raw_file(self):
        server = self.serve()
        j = self.judge(server)
        rec = self.call(j)
        raw = "".join(Path(p).read_text(encoding="utf-8") for p in rec.raw_paths)
        self.assertNotIn(KEY, raw + json.dumps(rec.to_json()))
        bad = DeepInfraClient("wrong-" + KEY, server.url)
        rec = Judge(bad, JudgeConfig(), j.tmp / "raw2", sleep=lambda s: None).call(
            run_id="r1", answer_trace_id="x", recipe="r", pass_no=1, system="s", user="u", schema=KEYPOINT_SCHEMA)
        self.assertEqual(rec.status, "failed")
        self.assertNotIn(KEY, json.dumps(rec.to_json()))
        self.assertNotIn("wrong-", json.dumps(rec.to_json()))

    def test_json_in_a_fence_or_after_a_think_tag_is_read(self):
        for mode in ("fenced", "think"):
            server = self.serve(mode=mode)
            rec = self.call(self.judge(server))
            self.assertEqual((rec.status, len(rec.verdicts["items"])), ("ok", 2), mode)

    def test_bad_json_and_schema_violations_are_invalid_not_retried(self):
        for mode, expect in (("bad_json", "not valid JSON"), ("schema_bad", None)):
            server = self.serve(mode=mode)
            j = self.judge(server)
            rec = self.call(j)
            self.assertEqual((rec.status, rec.attempts, rec.verdicts), ("invalid", 1, None), mode)
            self.assertEqual(j.sleeps, [])
            if expect:
                self.assertIn(expect, " ".join(rec.errors))
            else:
                self.assertTrue(any("not one of" in p for p in rec.schema_problems))

    def test_a_truncated_reply_is_marked(self):
        rec = self.call(self.judge(self.serve(mode="truncated")))
        self.assertEqual(rec.status, "truncated")
        self.assertIsNone(rec.verdicts)

    def test_rate_limits_are_retried_with_the_back_off_the_server_asked_for(self):
        server = self.serve(mode="rate_limit")
        j = self.judge(server)
        rec = self.call(j)
        self.assertEqual((rec.status, rec.attempts), ("ok", 3))
        self.assertEqual(j.sleeps, [7.0, 7.0])                                   # Retry-After, capped at 60
        self.assertEqual(len([r for r in server.requests if r["method"] == "POST"]), 3)

    def test_a_server_error_fails_after_the_attempts_and_a_wrong_key_fails_at_once(self):
        j = self.judge(self.serve(mode="always_500"))
        rec = self.call(j)
        self.assertEqual((rec.status, rec.attempts), ("failed", 3))
        self.assertEqual(j.sleeps, [2.0, 4.0])
        server = self.serve(mode="unauthorized")
        j = self.judge(server)
        rec = self.call(j)
        self.assertEqual((rec.status, rec.attempts), ("failed", 1))
        self.assertIn("refused the key", " ".join(rec.errors))
        self.assertEqual(len(server.requests), 1)

    def test_a_different_model_than_the_pinned_one_fails_the_call(self):
        rec = self.call(self.judge(self.serve(mode="wrong_model")))
        self.assertEqual(rec.status, "failed")
        self.assertIn("not the pinned", " ".join(rec.errors))

    def test_a_reply_without_choices_fails(self):
        self.assertEqual(self.call(self.judge(self.serve(mode="no_choices"))).status, "failed")

    def test_a_connection_that_is_refused_fails_without_a_traceback(self):
        server = FakeDeepInfraServer(key=KEY)
        url = server.url
        server._httpd.server_close()                                             # the port is closed again: connecting is refused
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        sleeps = []
        j = Judge(DeepInfraClient(KEY, url), JudgeConfig(max_attempts=2, timeout_s=5), tmp, sleep=sleeps.append)
        rec = self.call(j)
        self.assertEqual((rec.status, rec.attempts, sleeps), ("failed", 2, [2.0]))
        self.assertNotIn(KEY, json.dumps(rec.to_json()))

    def test_a_model_that_is_not_in_the_price_table_is_noted_not_priced(self):
        server = self.serve(model="deepseek-ai/Some-New-Model-0101")
        rec = self.call(self.judge(server, model="deepseek-ai/Some-New-Model-0101"))
        self.assertEqual(rec.status, "ok")
        self.assertIsNone(rec.cost_usd)
        self.assertTrue(any("No price" in n for n in rec.notes))

    def test_the_seed_and_json_object_mode_are_sent_only_when_asked(self):
        server = self.serve()
        self.call(self.judge(server, seed=7, structured="json_object"))
        body = server.requests[-1]["body"]
        self.assertEqual((body["seed"], body["response_format"]), (7, {"type": "json_object"}))


class QuoteTests(unittest.TestCase):
    def items(self, *rows):
        return {"items": [{"id": i, "verdict": v, "quote": q} for i, v, q in rows]}

    def test_quotes_found_and_not_found(self):
        v = self.items(("a", "yes", "Two sulfur compounds are named as meaty."), ("b", "yes", "Invented sentence that is absent."),
                       ("c", "no", ""))
        self.assertEqual(check_quotes(ANSWER, v), ["b: the quoted sentence is not in the answer"])

    def test_case_spacing_and_curly_quotes_are_ignored(self):
        text = "The “meaty” note—roasted  \n beef—is linked to thiols."
        v = self.items(("a", "yes", 'the "MEATY" note-roasted beef-is linked to thiols.'))
        self.assertEqual(check_quotes(text, v), [])

    def test_an_elided_quote_must_have_every_piece_in_order(self):
        v = self.items(("a", "yes", "Two sulfur compounds ... No odour thresholds"), ("b", "yes", "No odour thresholds ... Two sulfur compounds"))
        self.assertEqual(check_quotes(ANSWER, v), ["b: the quoted sentence is not in the answer"])

    def test_a_verdict_needs_its_proof_and_a_tiny_quote_is_not_proof(self):
        v = self.items(("a", "yes", ""), ("b", "partly", "  "), ("c", "no", ""), ("d", "yes", "Two"))
        self.assertEqual(check_quotes(ANSWER, v), ["a: verdict yes without a quoted sentence", "b: verdict partly without a quoted sentence",
                                                   "d: the quoted sentence is not in the answer"])


class SchemaTests(unittest.TestCase):
    def test_the_subset(self):
        s = {"type": "object", "additionalProperties": False, "required": ["n", "tags"],
             "properties": {"n": {"type": "integer"}, "tags": {"type": "array", "minItems": 1, "maxItems": 2,
                                                              "items": {"type": "string", "enum": ["a", "b"]}}}}
        self.assertEqual(check_schema({"n": 1, "tags": ["a"]}, s), [])
        self.assertEqual(check_schema({"n": True, "tags": ["a"]}, s), ["$.n: expected integer"])
        self.assertEqual(check_schema({"n": 1}, s), ["$: missing tags"])
        self.assertEqual(check_schema({"n": 1, "tags": []}, s), ["$.tags: fewer than 1 items"])
        self.assertEqual(check_schema({"n": 1, "tags": ["a", "a", "b"]}, s), ["$.tags: more than 2 items"])
        self.assertEqual(check_schema({"n": 1, "tags": ["z"], "x": 1}, s),
                         ["$.tags[0]: 'z' is not one of ['a', 'b']", "$: unexpected field x"])
        self.assertEqual(check_schema([], s), ["$: expected object"])

    def test_parse_json_reply(self):
        self.assertEqual(parse_json_reply('{"a": 1}'), {"a": 1})
        self.assertEqual(parse_json_reply('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(parse_json_reply('<think>hm\n</think>\n{"a": 1}'), {"a": 1})
        with self.assertRaises(ValueError):
            parse_json_reply("no json here")


class TwoPassTests(Case):
    def run_passes(self, server):
        j = self.judge(server)
        return run_two_passes(j, build=lambda order: keypoint_prompt(ANSWER, POINTS, order), schema=KEYPOINT_SCHEMA, run_id="r1",
                              answer_trace_id="abc123", recipe="example-keypoints", answer_text=ANSWER), j

    def test_pass_two_shows_the_items_reversed_and_the_passes_agree(self):
        server = self.serve(verdicts={"k2": "no"})
        (r1, r2, agree), _ = self.run_passes(server)
        users = [r["body"]["messages"][1]["content"] for r in server.requests if r["method"] == "POST"]
        self.assertLess(users[0].index("KEY POINT k1"), users[0].index("KEY POINT k2"))
        self.assertLess(users[1].index("KEY POINT k2"), users[1].index("KEY POINT k1"))
        self.assertEqual((r1.pass_no, r2.pass_no, r1.order, r2.order), (1, 2, "forward", "reversed"))
        self.assertEqual(agree, {"n": 2, "flipped": [], "missing": [], "mean_abs_diff": 0.0})
        self.assertNotEqual(r1.prompt_sha256, r2.prompt_sha256)
        self.assertEqual(len({p for p in r1.raw_paths + r2.raw_paths}), 4)       # four files, nothing overwritten

    def test_a_flip_between_the_passes_is_reported(self):
        (r1, r2, agree), _ = self.run_passes(self.serve(mode="flip"))
        self.assertEqual(agree["flipped"], ["k1"])
        self.assertEqual(agree["mean_abs_diff"], 25.0)                           # yes vs partly on one of two items

    def test_no_agreement_is_computed_when_a_pass_failed(self):
        (r1, r2, agree), _ = self.run_passes(self.serve(mode="bad_json"))
        self.assertEqual((r1.status, r2.status, agree), ("invalid", "invalid", None))

    def test_agreement_lists_missing_items(self):
        a = {"items": [{"id": "x", "verdict": "yes"}, {"id": "y", "verdict": "no"}]}
        b = {"items": [{"id": "x", "verdict": "partly"}]}
        self.assertEqual(agreement(a, b), {"n": 1, "flipped": ["x"], "missing": ["y"], "mean_abs_diff": 50.0})

    def test_a_quote_that_is_not_in_the_answer_is_flagged_on_the_record(self):
        rec = self.call(self.judge(self.serve(mode="quote_wrong")))
        self.assertEqual(rec.status, "ok")
        self.assertEqual(len(rec.quote_problems), 2)
        self.assertTrue(any("quote" in n for n in rec.notes))


class SafetyTests(Case):
    def test_the_key_goes_only_to_deepinfra_or_loopback(self):
        DeepInfraClient(KEY, "https://api.deepinfra.com/v1/openai")
        DeepInfraClient(KEY, "http://127.0.0.1:9999/v1/openai")
        for bad in ("https://example.org/v1", "http://api.deepinfra.com/v1/openai", "https://api.deepinfra.com.evil.test/v1",
                    "http://evil.test:80/", "ftp://127.0.0.1/"):
            with self.assertRaises(JudgeError, msg=bad):
                DeepInfraClient(KEY, bad)

    def test_the_key_comes_from_the_environment_by_name_and_the_dedicated_one_wins(self):
        self.assertEqual(api_key_from_env({"DEEPINFRA_API_KEY": "general", "BENCHMARK_DEEPINFRA_API_KEY": "dedicated"}), "dedicated")
        self.assertEqual(api_key_from_env({"DEEPINFRA_API_KEY": "general"}), "general")
        with self.assertRaises(JudgeError) as cm:
            api_key_from_env({})
        self.assertIn("BENCHMARK_DEEPINFRA_API_KEY", str(cm.exception))

    def test_the_config_is_validated_and_hashed(self):
        for bad in (dict(model="nope"), dict(reasoning_effort="extreme"), dict(temperature=5), dict(max_tokens=10),
                    dict(structured="xml"), dict(max_attempts=0)):
            with self.assertRaises(JudgeError, msg=str(bad)):
                JudgeConfig(**bad).validate()
        base = JudgeConfig().sha256()
        self.assertEqual(base, JudgeConfig().sha256())
        for change in (dict(model="deepseek-ai/DeepSeek-V4-Flash-0731"), dict(reasoning_effort="low"), dict(temperature=0.5),
                       dict(max_tokens=8000), dict(structured="json_object"), dict(seed=1)):
            self.assertNotEqual(base, JudgeConfig(**change).sha256(), change)
        self.assertEqual(base, JudgeConfig(timeout_s=10, max_attempts=2).sha256())        # how we call is not what the judge is

    def test_the_catalog_check(self):
        server = self.serve()
        self.assertEqual(catalog_entry(DeepInfraClient(KEY, server.url), DEFAULT_MODEL)["id"], DEFAULT_MODEL)
        self.assertEqual(server.requests[-1]["headers"].get("Authorization"), None)       # the public list is read without the key
        gone = self.serve(mode="catalog_missing")
        self.assertIsNone(catalog_entry(DeepInfraClient(KEY, gone.url), DEFAULT_MODEL))

    def test_estimate_cost(self):
        self.assertEqual(estimate_cost("deepseek-ai/DeepSeek-V4-Flash-0731", {"prompt_tokens": 1_000_000, "completion_tokens": 1_000_000}), 0.24)
        self.assertEqual(estimate_cost("deepseek-ai/DeepSeek-V4-Flash-0731",
                                       {"prompt_tokens": 1_000_000, "completion_tokens": 0, "prompt_tokens_details": {"cached_tokens": 1_000_000}}), 0.015)
        self.assertIsNone(estimate_cost("unknown/Model", {"prompt_tokens": 5}))


class SmokeCliTests(unittest.TestCase):
    def run_cli(self, argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = judge_main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_a_dry_run_needs_no_key_and_no_network(self):
        code, out, err = self.run_cli(["smoke"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("DRY RUN", out)
        self.assertIn('"status": "ok"', out)

    def test_live_needs_confirmation_and_a_key(self):
        self.assertEqual(self.run_cli(["smoke", "--live"])[0], 2)
        import os
        saved = {k: os.environ.pop(k, None) for k in ("BENCHMARK_DEEPINFRA_API_KEY", "DEEPINFRA_API_KEY")}
        try:
            code, out, err = self.run_cli(["smoke", "--live", "--confirm-spend"])
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v
        self.assertEqual(code, 2)
        self.assertIn("No DeepInfra key", err)

    def test_compare_effort_sees_whether_the_effort_changes_the_reasoning_tokens(self):
        code, out, err = self.run_cli(["smoke", "--compare-effort"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn('"verdict": "honoured', out)
        self.assertIn('"high": 600', out)
        self.assertIn('"none": 0', out)

    def test_a_host_that_ignores_the_effort_is_caught(self):
        with FakeDeepInfraServer(mode="ignores_effort") as fake, tempfile.TemporaryDirectory() as tmp:
            res = compare_effort(DeepInfraClient(fake.key, fake.url), JudgeConfig().validate(), Path(tmp), sleep=lambda s: None)
        self.assertFalse(res["honoured"])
        self.assertTrue(res["verdict"].startswith("NOT HONOURED"), res["verdict"])
        self.assertEqual([r["body"]["reasoning_effort"] for r in fake.requests], ["high", "none"])

    def test_compare_effort_needs_an_effort_to_compare(self):
        self.assertEqual(self.run_cli(["smoke", "--compare-effort", "--effort", "none"])[0], 2)

    def test_the_smoke_result_shows_the_reasoning_tokens(self):
        code, out, err = self.run_cli(["smoke"])
        self.assertIn('"reasoning_tokens": 600', out)

    def test_a_bad_setting_is_refused(self):
        self.assertEqual(self.run_cli(["smoke", "--model", "nope"])[0], 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
