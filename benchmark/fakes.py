# Last updated: 2026-12-19 22:56 UTC · Claude (Sonnet 5.5, advisory) · FakeDeepInfraServer added (the judge's API, synthetic) · earlier 22:34 UTC: FakeOracleServer (the local MeatCODE Oracle's benchmark path, synthetic) · earlier 2026-12-19: new: fake Anthropic client and response builders (tests and --dry-run; no network, no cost)
"""A stand-in for `anthropic.Anthropic` that replays canned responses in the shape of
`Message.model_dump(mode="json")`. All text is synthetic (example.org); nothing here is a real answer."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional


def text_block(text: str, citations: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    return {"type": "text", "text": text, "citations": citations}


def citation(url: str, title: str = "", cited_text: str = "") -> dict[str, Any]:
    return {"type": "web_search_result_location", "url": url, "title": title, "cited_text": cited_text,
            "encrypted_index": "enc"}


def search_call(tool_id: str, query: str, caller: str = "direct") -> dict[str, Any]:
    return {"type": "server_tool_use", "id": tool_id, "name": "web_search", "input": {"query": query},
            "caller": {"type": caller}}


def search_result(tool_id: str, urls: Optional[list[str]] = None, error: Optional[str] = None) -> dict[str, Any]:
    if error:
        content: Any = {"type": "web_search_tool_result_error", "error_code": error}
    else:
        content = [{"type": "web_search_result", "url": u, "title": f"Title of {u}", "page_age": "May 1, 2026",
                    "encrypted_content": "enc"} for u in (urls or [])]
    return {"type": "web_search_tool_result", "tool_use_id": tool_id, "content": content,
            "caller": {"type": "direct"}}


def message(content: list[dict[str, Any]], *, stop_reason: str = "end_turn", model: str = "claude-sonnet-5-5",
            input_tokens: int = 20000, output_tokens: int = 1500, web_searches: Optional[int] = None) -> dict[str, Any]:
    usage: dict[str, Any] = {"input_tokens": input_tokens, "output_tokens": output_tokens,
                             "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    if web_searches is not None:
        usage["server_tool_use"] = {"web_search_requests": web_searches}
    return {"id": "msg_fake", "type": "message", "role": "assistant", "model": model, "content": content,
            "stop_reason": stop_reason, "stop_sequence": None, "usage": usage}


def sample_message(model: str = "claude-sonnet-5-5") -> dict[str, Any]:
    """Two searches, a narration block before them, an answer with two citations after them."""
    return message([
        text_block("I will search for this."),
        search_call("srvtoolu_01", "sample query one"),
        search_result("srvtoolu_01", ["https://example.org/a", "https://example.org/b"]),
        search_call("srvtoolu_02", "sample query two"),
        search_result("srvtoolu_02", ["https://example.org/c"]),
        text_block("Sample answer, first part. ", [citation("https://example.org/a", "Title of a", "cited words")]),
        text_block("Second part.", [citation("https://example.org/c", "Title of c", "more words")]),
    ], model=model, web_searches=2)


class _Msg:
    def __init__(self, d: dict[str, Any]):
        self._d = d
        self.content = copy.deepcopy(d["content"])
        self.stop_reason = d.get("stop_reason")

    def model_dump(self, mode: str = "json", **_: Any) -> dict[str, Any]:
        return copy.deepcopy(self._d)


class _Stream:
    def __init__(self, d: dict[str, Any]):
        self._d = d

    def __enter__(self) -> "_Stream":
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False

    def get_final_message(self) -> _Msg:
        return _Msg(self._d)


class FakeMessages:
    """`responses` is consumed in order; an Exception in the list is raised instead of returned.
    With `factory`, every call returns factory() (used by --dry-run)."""

    def __init__(self, responses: Optional[list[Any]] = None, factory: Optional[Callable[[], dict[str, Any]]] = None):
        self.responses = list(responses or [])
        self.factory = factory
        self.requests: list[dict[str, Any]] = []

    def stream(self, **req: Any) -> _Stream:
        self.requests.append(copy.deepcopy(req))
        item = self.factory() if self.factory is not None else self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return _Stream(item)


class FakeAnthropicClient:
    def __init__(self, responses: Optional[list[Any]] = None, factory: Optional[Callable[[], dict[str, Any]]] = None):
        self.messages = FakeMessages(responses, factory)


class FakeAPIError(Exception):
    def __init__(self, status_code: int, message: str = "fake error"):
        super().__init__(message)
        self.status_code = status_code


class FakeOracleServer:
    """A stand-in for the local MeatCODE Oracle on its benchmark path (server/oracle_benchmark.py): the same routes, the same
    server-sent events for the classic route and the same JSON for the graph route. All text is synthetic. Used by the tests and
    by `run_pilot` dry runs; it listens on 127.0.0.1 only.

    `mode` picks one behaviour: ok | no_report | error_event | truncated | wrong_model | persona_mismatch | partial | cap |
    graph_ask | reset | slow. `requests` records every request; `max_in_flight` the largest number at once."""

    def __init__(self, token: str = "t" * 40, mode: str = "ok", model: str = "claude-sonnet-5-5", graph_ready: bool = True,
                 env: str = "dev"):
        self.token, self.mode, self.model, self.graph_ready, self.env = token, mode, model, graph_ready, env
        self.requests: list[dict[str, Any]] = []
        self.max_in_flight = 0
        self._in_flight = 0
        self._lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:
                pass

            def _json(self, code: int, obj: Any) -> None:
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                outer.requests.append(dict(method="GET", path=self.path, headers=dict(self.headers), body=None))
                if self.path == "/api/version":
                    return self._json(200, {"env": outer.env, "commit": "fake0001abcd", "commit_full": "fake0001abcd" + "0" * 28})
                if self.path == "/api/health":
                    return self._json(200, {"ok": True, "db": True, "answer_model": outer.model})
                if self.headers.get("X-Benchmark-Token") != outer.token:
                    return self._json(401, {"error": "sign_in_required"})
                return self._json(200, {"ready": outer.graph_ready, "source": "hosted_lightrag_graph", "retrieval": "lightrag_query",
                                        "graph_version": "fake-graph-v1", "papers": 5})

            def do_POST(self) -> None:
                if outer.mode == "reset":                       # what the real gate can do to a POST with a body and a wrong token
                    self.connection.close()
                    return
                n = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(n).decode("utf-8") if n else ""
                try:
                    body = json.loads(raw or "{}")
                except ValueError:
                    body = {}
                outer.requests.append(dict(method="POST", path=self.path, headers=dict(self.headers), body=body))
                with outer._lock:
                    outer._in_flight += 1
                    outer.max_in_flight = max(outer.max_in_flight, outer._in_flight)
                try:
                    self._post(body)
                except (BrokenPipeError, ConnectionResetError):      # the client gave up (a timeout test): nothing to tell it
                    pass
                finally:
                    with outer._lock:
                        outer._in_flight -= 1

            def _post(self, body: dict[str, Any]) -> None:
                if self.headers.get("X-Benchmark-Token") != outer.token:
                    return self._json(401, {"error": "sign_in_required"})
                if outer.mode == "partial":
                    return self._json(501, {"error": "The partial-corpus cell is not available yet."})
                if outer.mode == "cap":
                    return self._json(429, {"error": "The daily benchmark cap is reached."})
                if outer.mode == "slow":
                    time.sleep(1.0)
                bm = body.get("benchmark") or {}
                extra = (bm.get("system_extra") or "").strip()
                sha = hashlib.sha256(("changed" if outer.mode == "persona_mismatch" else extra).encode("utf-8")).hexdigest()
                is_graph = self.path.endswith("/graph-oracle/ask")
                model = "claude-other-model" if outer.mode == "wrong_model" else outer.model
                report = {"schema": 1, "run_id": bm.get("run_id"), "cell": bm.get("cell"), "commit": "fake0001abcd",
                          "settings": {"model": outer.model, "max_tokens": 12000, "effort": "high"},
                          "calls": [{"kind": "graph-model" if is_graph else "answer", "requested_model": outer.model, "model": model,
                                     "max_tokens": 12000, "input_tokens": 1000, "output_tokens": 500,
                                     "stop_reason": "max_tokens" if outer.mode == "truncated" else "end_turn"}],
                          "timings": {"first_chunk_s": 0.2, "last_chunk_s": 1.1, "total_s": 1.2},
                          "sources": [] if is_graph else [{"id": 101, "passage_sha256": ["a" * 64]}, {"id": 102, "passage_sha256": []}],
                          "used_fallback": False, "grounded": True, "consensus": False,
                          "echo": {"history_turns": 0, "memory": False, "files": 0, "guided": False,
                                   "system_extra_chars": len(extra), "system_extra_sha256": sha}}
                if is_graph:
                    session = self.headers.get("X-KG-Session", "")
                    if not re.fullmatch(r"[a-zA-Z0-9_-]{30,100}", session):
                        return self._json(400, {"error": "A valid browser session is required."})
                    if outer.mode == "graph_ask":
                        return self._json(200, {"ask": {"question": "Which aspect?", "options": []}, "answer": None, "benchmark": report})
                    out = {"answer": "Synthetic graph answer about thiols.", "source": "knowledge_graph_only",
                           "evidence": [{"id": "n1", "title": "Synthetic paper A", "doi": "10.1234/synthetic.a"}, {"id": "n2", "name": "An entity"}]}
                    if outer.mode != "no_report":
                        out["benchmark"] = report
                    return self._json(200, out)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()

                def send(event: str, data: str) -> None:
                    payload = "event: %s\n%s\n\n" % (event, "\n".join("data: " + line for line in str(data).split("\n")))
                    self.wfile.write(payload.encode("utf-8"))
                    self.wfile.flush()
                send("status", "retrieving")
                send("sources", json.dumps([{"id": 101, "title": "Synthetic paper A", "year": 2020, "journal": "J", "doi": "10.1234/Synthetic.A",
                                             "url": None, "full_text": True},
                                            {"id": 102, "title": "Synthetic paper B", "year": 2019, "journal": "J", "doi": None, "url": None,
                                             "full_text": False}]))
                send("status", "answering")
                send("chunk", "We read this as: a synthetic question. ")
                send("chunk", "Synthetic answer about thiols [101].")
                send("answer_section", '{"section":"detail"}')
                send("chunk", "Detail with a second source [102].")
                if outer.mode == "error_event":
                    return send("error", "The MeatCODE Oracle is unavailable right now.")
                if outer.mode != "no_report":
                    send("benchmark", json.dumps(report))
                send("done", "")

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._httpd.daemon_threads = True

    @property
    def url(self) -> str:
        return "http://127.0.0.1:%d" % self._httpd.server_address[1]

    def __enter__(self) -> "FakeOracleServer":
        threading.Thread(target=lambda: self._httpd.serve_forever(poll_interval=0.02), daemon=True).start()   # quick shutdown
        return self

    def __exit__(self, *exc: Any) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()


class FakeDeepInfraServer:
    """A stand-in for DeepInfra's OpenAI-compatible API as the judge uses it (`/v1/openai/chat/completions` and `/v1/openai/models`).
    Loopback only, synthetic text. The reply follows the example recipe of benchmark/judge.py: it reads the `KEY POINT <id>:` lines
    of the user message and answers one item per key point, in the order shown, quoting the first sentence of the ANSWER.

    `mode`: ok | bad_json | fenced | think | schema_bad | truncated | rate_limit (429 twice, then ok) | always_500 | unauthorized |
    wrong_model | quote_wrong | no_choices | flip (the first key point changes its verdict when the list is reversed) |
    catalog_missing. `verdicts` maps an id to yes | partly | no (default yes). `requests` records every request."""

    def __init__(self, key: str = "fake-key-for-the-dry-run", mode: str = "ok", model: str = "deepseek-ai/DeepSeek-V4-Pro-0813",
                 verdicts: Optional[dict[str, str]] = None):
        self.key, self.mode, self.model, self.verdicts = key, mode, model, dict(verdicts or {})
        self.requests: list[dict[str, Any]] = []
        self._rate_limited = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:
                pass

            def _json(self, code: int, obj: Any, extra: Optional[dict[str, str]] = None) -> None:
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                outer.requests.append(dict(method="GET", path=self.path, headers=dict(self.headers), body=None))
                if self.path.endswith("/models"):
                    rows = [] if outer.mode == "catalog_missing" else [{"id": outer.model, "metadata": {"pricing": {"input_tokens": 1.3, "output_tokens": 2.6}}}]
                    return self._json(200, {"object": "list", "data": rows})
                self._json(404, {"error": "not found"})

            def do_POST(self) -> None:
                n = int(self.headers.get("Content-Length", "0"))
                try:
                    body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
                except ValueError:
                    body = {}
                outer.requests.append(dict(method="POST", path=self.path, headers=dict(self.headers), body=body))
                if outer.mode == "unauthorized" or self.headers.get("Authorization") != "Bearer " + outer.key:
                    return self._json(401, {"error": {"message": "Invalid token"}})
                if outer.mode == "always_500":
                    return self._json(500, {"error": {"message": "boom"}})
                if outer.mode == "rate_limit" and outer._rate_limited < 2:
                    outer._rate_limited += 1
                    return self._json(429, {"error": {"message": "Rate limited"}}, {"Retry-After": "7"})
                if outer.mode == "no_choices":
                    return self._json(200, {"id": "x", "object": "chat.completion", "model": outer.model, "choices": []})
                user = next((m["content"] for m in body.get("messages", []) if m.get("role") == "user"), "")
                answer = user.split("ANSWER:", 1)[-1].split("KEY POINTS:", 1)[0].strip()
                ids = re.findall(r"^KEY POINT (\S+?):", user, re.M)
                reversed_order = len(ids) > 1 and ids == sorted(ids, reverse=True)
                first_sentence = answer.split(". ")[0].strip() + "."
                items = []
                for i in ids:
                    v = outer.verdicts.get(i, "yes")
                    if outer.mode == "flip" and reversed_order and i == min(ids):
                        v = "partly"
                    q = "" if v == "no" else first_sentence
                    if outer.mode == "quote_wrong" and v != "no":
                        q = "This sentence was never written by the answer."
                    items.append({"id": i, "verdict": v, "quote": q})
                payload: Any = {"items": items}
                if outer.mode == "schema_bad":
                    payload = {"items": [{"id": "k1", "verdict": "maybe", "quote": ""}]}
                content = json.dumps(payload)
                if outer.mode == "bad_json":
                    content = "I think the answer states both points, but here is no JSON."
                elif outer.mode == "fenced":
                    content = "```json\n" + content + "\n```"
                elif outer.mode == "think":
                    content = "<think>checking the first key point</think>" + content
                reply = {"id": "fake-1", "object": "chat.completion", "created": 0,
                         "model": "some-other/Model" if outer.mode == "wrong_model" else outer.model,
                         "choices": [{"index": 0, "finish_reason": "length" if outer.mode == "truncated" else "stop",
                                      "message": {"role": "assistant", "content": content, "reasoning_content": "synthetic reasoning"}}],
                         "usage": {"prompt_tokens": 1200, "completion_tokens": 800, "total_tokens": 2000, "estimated_cost": 0.0036}}
                self._json(200, reply)

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self.url = "http://127.0.0.1:%d/v1/openai" % self.port
        self._thread = threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)

    def __enter__(self) -> "FakeDeepInfraServer":
        self._thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
