# Last updated: 2026-12-02 12:40 UTC · Claude (Fable 5.2) · a refusal by the model service (no credit, rate limit, overload, timeout) is told in plain words. Prior: 2026-11-22 UTC · Claude (Fable 5.2) · the model call must fit the installed Anthropic SDK; unexpected failures are logged
"""Regression for dev 2026-11-21: `messages.create(temperature=0, …)` raised TypeError on the Anthropic SDK 2.x (no such
argument), and the module's catch-all showed only "Graph Oracle is unavailable" with nothing in the log."""
import contextlib
import inspect
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import graph_oracle as g
from anthropic.resources.messages import Messages


class FakeHandler:
    def __init__(self):
        self.headers, self.sent = {"Content-Length": "2", "X-KG-Session": "s" * 40}, None

    def _read_json_body(self):
        return {"question": "q"}

    def _send_json(self, obj, code=200):
        self.sent = (code, obj)


def sdk_shaped_client(calls):
    """A client whose create() rejects exactly what the real SDK's create() rejects."""
    signature = inspect.signature(Messages.create)

    def create(**kw):
        signature.bind(None, **kw)                              # TypeError on any argument the SDK does not have
        calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="MODEL TEXT")])
    return SimpleNamespace(messages=SimpleNamespace(create=create))


class ModelCallTests(unittest.TestCase):
    def run_ask(self, client, dispatch):
        handler = FakeHandler()
        with patch.object(g, "dispatch", dispatch), patch.object(g, "source_label", lambda: "hosted_lightrag_graph"):
            g.handle(handler, "ask", client, "claude-test-model")
        return handler.sent

    def test_model_call_uses_only_arguments_the_installed_sdk_accepts(self):
        calls = []
        sent = self.run_ask(sdk_shaped_client(calls), lambda action, body, session, reason: {"answer": reason("PROMPT")})
        self.assertEqual(sent, (200, {"answer": "MODEL TEXT"}))
        self.assertEqual(calls[0]["model"], "claude-test-model")
        self.assertEqual(calls[0]["messages"], [{"role": "user", "content": "PROMPT"}])
        self.assertNotIn("temperature", calls[0])

    def test_unexpected_failure_is_named_in_the_log_but_not_to_the_person(self):
        def boom(action, body, session, reason):
            raise TypeError("unexpected keyword argument 'x'")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, body = self.run_ask(sdk_shaped_client([]), boom)
        self.assertEqual(code, 503)
        self.assertNotIn("keyword", body["error"])
        self.assertIn("[graph-oracle] ask failed: TypeError unexpected keyword argument 'x'", err.getvalue())
        self.assertEqual(body["code"], "internal")

    def refused(self, exc):
        def failing(action, body, session, reason):
            raise exc
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, body = self.run_ask(sdk_shaped_client([]), failing)
        self.assertEqual(code, 503)
        self.assertIn("[graph-oracle] ask failed: " + type(exc).__name__, err.getvalue())          # the log still says exactly what happened
        for word in ("anthropic", "claude", "api key", "req_"):                                     # vendor-neutral, no identifiers
            self.assertNotIn(word, body["error"].lower())
        return body

    def test_a_refusal_by_the_model_service_is_told_in_plain_words(self):
        """2026-12-02: the account ran out of credit and the page said only "Graph Oracle is unavailable"."""
        def error(name, status=None, message="", kind=None):                                       # shaped like the SDK's errors, any SDK version
            exc = type(name, (Exception,), {})("Error code: %s - {'type': 'error', 'error': {'message': %r}, 'request_id': 'req_011Cabc'}" % (status, message))
            exc.status_code, exc.type = status, kind
            return exc
        credit = self.refused(error("BadRequestError", 400, "Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to upgrade or purchase credits.", "invalid_request_error"))
        self.assertEqual(credit["code"], "model_account"); self.assertIn("out of credit", credit["error"]); self.assertIn("Nothing is wrong with your question", credit["error"])
        self.assertEqual(self.refused(error("BadRequestError", 400, "You have reached your specified API usage limits. You will regain access on 2027-01-01 at 00:00 UTC."))["code"], "model_account")
        self.assertEqual(self.refused(error("PaymentRequiredError", 402, "payment required", "billing_error"))["code"], "model_account")
        self.assertEqual(self.refused(error("RateLimitError", 429, "rate limited", "rate_limit_error"))["code"], "model_busy")
        self.assertEqual(self.refused(error("OverloadedError", 529, "Overloaded", "overloaded_error"))["code"], "model_overloaded")
        self.assertEqual(self.refused(error("InternalServerError", 500, "boom"))["code"], "model_overloaded")
        self.assertEqual(self.refused(error("BadRequestError", 400, "prompt is too long: 345320 tokens > 199999 maximum"))["code"], "question_too_large")
        slow = self.refused(error("APITimeoutError", None, "Request timed out."))
        self.assertEqual(slow["code"], "model_timeout"); self.assertIn("took too long", slow["error"])
        self.assertEqual(self.refused(error("APIConnectionError", None, "Connection error."))["code"], "model_unreachable")
        self.assertEqual(self.refused(error("CreditsRequired", None, "credits required"))["code"], "your_credit")   # raised by the linked-billing client
        other = self.refused(error("BadRequestError", 400, "messages: text content blocks must be non-empty", "invalid_request_error"))
        self.assertEqual(other["code"], "internal"); self.assertIn("Graph Oracle is unavailable", other["error"])   # our own fault keeps the fixed wording

    def test_the_installed_sdk_raises_errors_of_the_shape_the_wording_relies_on(self):
        import anthropic
        for name in ("BadRequestError", "RateLimitError", "APITimeoutError", "APIConnectionError"):
            self.assertTrue(issubclass(getattr(anthropic, name), Exception), name)
        self.assertIn("status_code", anthropic.APIStatusError.__annotations__)
        self.assertEqual(g.model_fault(TimeoutError("timed out"))[0], "model_timeout")
        self.assertIsNone(g.model_fault(KeyError("x")))


if __name__ == "__main__":
    unittest.main()
