# Last updated: 2026-12-19 17:40 UTC · Claude (Sonnet 5.5, advisory) · new: tests for the answer-step switches of the two Oracles (ORACLE_ANSWER_MODEL / _MAX_TOKENS / _TIMEOUT / _EFFORT); no network
"""Run:  python3 tests/test_oracle_answer_settings.py"""
import contextlib
import importlib
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))

import oracle_answer_settings as settings
import oracle_ab

SWITCHES = ("ORACLE_ANSWER_MODEL", "ORACLE_ANSWER_MAX_TOKENS", "ORACLE_ANSWER_TIMEOUT", "ORACLE_ANSWER_EFFORT",
            "KG_ORACLE_MODEL", "KG_ORACLE_MAX_TOKENS")


@contextlib.contextmanager
def clean_env(**extra):
    """The switches are removed (not blanked: an empty KG_ORACLE_MODEL would be read as '' by the old code),
    then `extra` is set; everything is restored afterwards."""
    saved = {k: os.environ.pop(k) for k in SWITCHES if k in os.environ}
    try:
        with patch.dict(os.environ, extra):
            yield
    finally:
        os.environ.update(saved)


class Block:
    type = "text"

    def __init__(self, text):
        self.text = text


class Response:
    stop_reason = "end_turn"

    def __init__(self, text="An answer [1]."):
        self.content = [Block(text)]


class FakeLLM:
    def __init__(self):
        self.calls = []

    class _M:
        def __init__(self, outer):
            self.outer = outer

        def create(self, **kw):
            self.outer.calls.append(kw)
            return Response()

    @property
    def messages(self):
        return FakeLLM._M(self)


class SettingsModuleTests(unittest.TestCase):
    def test_unset_empty_and_invalid_leave_the_defaults(self):
        with clean_env():
            self.assertEqual(settings.model("claude-sonnet-4-6"), "claude-sonnet-4-6")
            self.assertEqual(settings.max_tokens(1600), 1600)
            self.assertEqual(settings.timeout(60), 60)
            self.assertEqual(settings.extra_kwargs(), {})
        with clean_env(ORACLE_ANSWER_MODEL="  ", ORACLE_ANSWER_MAX_TOKENS="lots", ORACLE_ANSWER_TIMEOUT="-5",
                       ORACLE_ANSWER_EFFORT="turbo"):
            self.assertEqual(settings.model("m"), "m")
            self.assertEqual(settings.max_tokens(1600), 1600)
            self.assertEqual(settings.timeout(60), 60)
            self.assertEqual(settings.extra_kwargs(), {})
        with clean_env(ORACLE_ANSWER_MAX_TOKENS="0"):
            self.assertEqual(settings.max_tokens(1600), 1600)

    def test_valid_values_are_used(self):
        with clean_env(ORACLE_ANSWER_MODEL="claude-sonnet-5-5", ORACLE_ANSWER_MAX_TOKENS="12000",
                       ORACLE_ANSWER_TIMEOUT="300", ORACLE_ANSWER_EFFORT=" HIGH "):
            self.assertEqual(settings.model("x"), "claude-sonnet-5-5")
            self.assertEqual(settings.max_tokens(1600), 12000)
            self.assertEqual(settings.timeout(60), 300.0)
            self.assertEqual(settings.extra_kwargs(), {"output_config": {"effort": "high"}})


class ClassicEngineTests(unittest.TestCase):
    def run_engine(self, max_tokens=1600):
        llm = FakeLLM()
        rows = [{"id": i, "title": f"Paper {i}"} for i in range(1, 5)]   # four papers: no keyword call
        run = oracle_ab.corpus_engine("a question", llm, "claude-sonnet-4-6", max_tokens, lambda q: (rows, False),
                                      lambda r, f: "system prompt")
        run()
        self.assertEqual(len(llm.calls), 1)
        return llm.calls[0]

    def test_defaults_are_unchanged(self):
        with clean_env():
            call = self.run_engine()
        self.assertEqual((call["model"], call["max_tokens"], call["timeout"]), ("claude-sonnet-4-6", 1600, 120))
        self.assertNotIn("output_config", call)

    def test_switches_reach_the_call(self):
        # the engine takes its token limit from the server (ServerWiringTests cover where that comes from)
        with clean_env(ORACLE_ANSWER_TIMEOUT="300", ORACLE_ANSWER_EFFORT="high"):
            call = self.run_engine(max_tokens=12000)
        self.assertEqual((call["max_tokens"], call["timeout"], call["output_config"]), (12000, 300.0, {"effort": "high"}))


class GraphEngineTests(unittest.TestCase):
    class GraphStub:
        class ModelText(str):          # the real one is a str that also carries `.cut`
            pass

        @staticmethod
        def funnel_on():
            return False

        @staticmethod
        def dispatch(action, body, owner, reason):
            reason("a prompt")
            return {"answer": "An answer.", "evidence": [], "map": {}}

    def run_engine(self, model="claude-sonnet-4-6"):
        llm = FakeLLM()
        oracle_ab.graph_engine("a question", llm, model, self.GraphStub, "owner")()
        self.assertEqual(len(llm.calls), 1)
        return llm.calls[0]

    def test_defaults_are_unchanged(self):
        with clean_env():
            call = self.run_engine()
        self.assertEqual((call["model"], call["max_tokens"], call["timeout"]), ("claude-sonnet-4-6", 3500, 60))
        self.assertNotIn("output_config", call)

    def test_switches_reach_the_call_and_the_old_graph_variables_still_win(self):
        with clean_env(ORACLE_ANSWER_MAX_TOKENS="12000", ORACLE_ANSWER_TIMEOUT="300", ORACLE_ANSWER_EFFORT="high"):
            call = self.run_engine("claude-sonnet-5-5")
        self.assertEqual((call["model"], call["max_tokens"], call["timeout"], call["output_config"]),
                         ("claude-sonnet-5-5", 12000, 300.0, {"effort": "high"}))
        with clean_env(ORACLE_ANSWER_MAX_TOKENS="12000", KG_ORACLE_MODEL="claude-opus-5-5", KG_ORACLE_MAX_TOKENS="9000"):
            call = self.run_engine("claude-sonnet-5-5")
        self.assertEqual((call["model"], call["max_tokens"]), ("claude-opus-5-5", 9000))


class ServerWiringTests(unittest.TestCase):
    """The server reads the switches once, at start: unset = MODEL / MAX_TOKENS, set = the new values."""

    def load(self, **extra):
        env = {"ANTHROPIC_API_KEY": "local-fixture-not-a-key", "DATABASE_URL": "", "APP_ENV": "dev"}
        env.update(extra)
        with clean_env(**env):
            sys.modules.pop("meatcode_server", None)
            return importlib.import_module("meatcode_server")

    def test_default_is_the_old_behaviour(self):
        server = self.load()
        self.assertEqual((server.ORACLE_ANSWER_MODEL, server.ORACLE_ANSWER_MAX_TOKENS, server.ORACLE_ANSWER_KW),
                         (server.MODEL, server.MAX_TOKENS, {}))

    def test_switches_are_read(self):
        server = self.load(ORACLE_ANSWER_MODEL="claude-sonnet-5-5", ORACLE_ANSWER_MAX_TOKENS="12000",
                           ORACLE_ANSWER_EFFORT="high")
        self.assertEqual((server.ORACLE_ANSWER_MODEL, server.ORACLE_ANSWER_MAX_TOKENS, server.ORACLE_ANSWER_KW),
                         ("claude-sonnet-5-5", 12000, {"output_config": {"effort": "high"}}))
        self.assertEqual(server.MODEL, "claude-sonnet-4-6")   # the small decision call keeps its own model

    def test_the_answer_streams_use_the_switches(self):
        source = (ROOT / "server" / "meatcode_server.py").read_text(encoding="utf-8")
        self.assertEqual(source.count("model=ORACLE_ANSWER_MODEL,\n                max_tokens=ORACLE_ANSWER_MAX_TOKENS,\n"
                                      "                **ORACLE_ANSWER_KW,"), 2)
        self.assertIn("max_tokens=500", source)   # the decision step is deliberately not switched


if __name__ == "__main__":
    unittest.main(verbosity=1)
