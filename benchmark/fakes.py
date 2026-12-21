# Last updated: 2026-12-21 23:36 UTC · Claude (Sonnet 5.5, advisory 2) · fake_card_book and fake_labeller for the improved graph cell's dry runs (D94) · earlier 2026-12-21 23:32 UTC · Claude (Sonnet 5.5, advisory) · D95: the graph_papers modes also report answer_contract · earlier 2026-12-21 23:14 UTC · Claude (Sonnet 5.5, advisory) · D92: FakeOracleServer modes graph_papers / graph_papers_bad (a graph reply with numbered paper references and the excerpts' hashes in the report) · earlier 2026-12-21 22:24 UTC · Claude (Sonnet 5.5, advisory) · D87 wiring: FakeGraphStore, FakeGraphTools, fake_graph_parts (dry run of the curated graph cell) · earlier 2026-12-21 22:11 UTC · Claude (Sonnet 5.5, advisory) · D86: FakeGoogleSheetsServer.second_sheet (two sheets on one fake) · earlier 2026-12-21 13:44 UTC · Claude (Sonnet 5.5, advisory) · D69: condenser_message, FAKE_TERMS, the fake rig's retrieval echo and the unpatched/terms_not_echoed/terms_wrong_hash modes · earlier 2026-12-21 13:26 UTC · Claude (Sonnet 5.5, advisory 2) · graph_detail mode (the graph reply has answer_detail) · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · no_sources mode (classic reply with an empty source list and used_fallback) · earlier 2026-12-21 09:23 UTC · Claude (Sonnet 5.5, advisory) · D62: the fake sheet has a column grid and refuses what Google refuses · earlier 2026-12-21 08:35 UTC · Claude (Sonnet 5.5, advisory 2) · D59: the fake sheet answers GET values · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: FakeDeepInfraServer modes bad_json_once and truncated_once · earlier 2026-12-20 15:11 UTC · Claude (Sonnet 5.5, advisory 2) · FakeGoogleSheetsServer and fake_service_account for the live-sheet tests (D46) · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · fake models listing and GET handler for the connect checks (D44) · earlier 2026-12-20 11:24 UTC · Claude (Sonnet 5.5, advisory) · the Oracle fake sends passages, pdf_access and pdf_license per source as the live server does (modes no_passages, passages_bad, passages_short) · earlier 2026-12-20 10:33 UTC · Claude (Sonnet 5.5, advisory) · the Oracle fake reports `corpus` for the classic cells (M3) and has the modes no_list (503), wrong_pool, corpus_wrong, corpus_drift, corpus_missing · earlier 2026-12-20 10:30 UTC · Claude (Sonnet 5.5, advisory) · schema_reply(): a generic judge reply that satisfies any recipe schema (used by the dry run of benchmark/smoke.py) · earlier 2026-12-20 00:01 UTC · Claude (Sonnet 5.5, advisory) · the judge fake can return scripted replies (`reply=`) · earlier 2026-12-19 23:41 UTC: judge fake defaults to the V4.1 Flash checkpoint · earlier 2026-12-19 23:18 UTC: Oracle fake reports effort/max_tokens (wrong_effort, wrong_cap modes), judge fake reports reasoning tokens (ignores_effort mode) · earlier 2026-12-19 23:11 UTC: FakeOpenAIServer and FakeGoogleServer added (the two vendor APIs, synthetic) · earlier: 2026-12-19 22:56 UTC · Claude (Sonnet 5.5, advisory) · FakeDeepInfraServer added (the judge's API, synthetic) · earlier 22:34 UTC: FakeOracleServer (the local MeatCODE Oracle's benchmark path, synthetic) · earlier 2026-12-19: new: fake Anthropic client and response builders (tests and --dry-run; no network, no cost)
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


FAKE_TERMS = ("thiol", "heated matrix", "lipid", "precursor", "volatile", "aroma", "model system")


def condenser_message(terms: Optional[Any] = None, *, text: Optional[str] = None, model: str = "claude-haiku-5-5") -> dict[str, Any]:
    """The keyword condenser's reply (D68): `{"terms": [...]}` as one text block, synthetic terms. `text` replaces the whole reply (to test unusable ones)."""
    body = text if text is not None else json.dumps({"terms": list(FAKE_TERMS if terms is None else terms)})
    return message([text_block(body)], model=model, input_tokens=420, output_tokens=60)


class FakeCondenserClient:
    """The keyword condenser's client for a dry run (D69): answers with the first distinct longer words of the question it is shown, so the question-words filter
    keeps them. `messages.stream(**req)` like the real SDK; the requests are kept for a test."""

    def __init__(self) -> None:
        self.messages = self
        self.requests: list[dict[str, Any]] = []

    def stream(self, **req: Any) -> "_Stream":
        self.requests.append(copy.deepcopy(req))
        question = str(req["messages"][0]["content"]).split("QUESTION:\n", 1)[-1].lower()
        words: list[str] = []
        for w in re.findall(r"[a-z]{4,}", question) + re.findall(r"[a-z]{2,3}", question):
            if w not in words:
                words.append(w)
        return _Stream(condenser_message(words[:6]))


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


class _FakeRawModel:
    def __init__(self, obj: Any, headers: dict[str, str]):
        self._obj, self.headers = obj, headers

    def parse(self) -> Any:
        return self._obj


class FakeModels:
    """client.models.retrieve(id) and client.models.with_raw_response.retrieve(id), the free check of the connect step (D44)."""

    FAKE_HEADERS = {"anthropic-ratelimit-requests-limit": "4000", "anthropic-ratelimit-requests-remaining": "3999",
                    "anthropic-ratelimit-input-tokens-limit": "2000000", "request-id": "req_fake"}

    def __init__(self, error: Optional[Exception] = None):
        self.error = error
        self.retrieved: list[str] = []

    def retrieve(self, model: str) -> Any:
        self.retrieved.append(model)
        if self.error is not None:
            raise self.error
        return type("Model", (), {"id": model})()

    @property
    def with_raw_response(self) -> Any:
        outer = self

        class Raw:
            def retrieve(self, model: str) -> _FakeRawModel:
                return _FakeRawModel(outer.retrieve(model), dict(FakeModels.FAKE_HEADERS))
        return Raw()


class FakeAnthropicClient:
    def __init__(self, responses: Optional[list[Any]] = None, factory: Optional[Callable[[], dict[str, Any]]] = None,
                 models_error: Optional[Exception] = None):
        self.messages = FakeMessages(responses, factory)
        self.models = FakeModels(models_error)


class FakeAPIError(Exception):
    def __init__(self, status_code: int, message: str = "fake error"):
        super().__init__(message)
        self.status_code = status_code


FAKE_PASSAGES = ("Synthetic passage one about a thiol in a heated matrix.", "Synthetic passage two about a lipid precursor.")


def fake_report_sources(mode: str) -> list[dict[str, Any]]:
    """The `sources` of the fake server's benchmark report, as the server with the passages patch sends them (20 Dec).
    mode no_passages = a server without the patch (hashes only); passages_bad = a text that does not match its hash; passages_short = one text for two hashes."""
    hashes = [hashlib.sha256(t.encode("utf-8")).hexdigest() for t in FAKE_PASSAGES]
    if mode == "no_passages":
        return [{"id": 101, "passage_sha256": hashes}, {"id": 102, "passage_sha256": []}]
    texts = list(FAKE_PASSAGES)
    if mode == "passages_bad":
        texts[1] = texts[1] + " (edited)"
    elif mode == "passages_short":
        texts = texts[:1]
    return [{"id": 101, "passage_sha256": hashes, "passages": texts, "pdf_access": "open_access", "pdf_license": "CC BY"},
            {"id": 102, "passage_sha256": [], "passages": [], "pdf_access": None, "pdf_license": None}]


GRAPH_PAPER_TEXTS = {195: ("Synthetic graph passage about thiols from cysteine.",), 874: (), 900001: ("Synthetic passage from a document outside the corpus table.",)}
GRAPH_PAPER_ANSWER = "Thiols form from cysteine on heating [195]. Lipids add roasted notes [874, 900001]. One more claim [4242]. A graph label [Cysteine]."


def fake_graph_papers(bad_text: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """D92: (references, report sources) as the server with numbered paper citations sends them to a benchmark request: two corpus papers and one
    document the corpus table does not hold (synthetic number from 900001), with the excerpts the model read and their hashes in the report.
    bad_text: one excerpt differs from its hash."""
    meta = {195: dict(title="Synthetic paper A", year=2020, journal="J", doi="10.1234/synthetic.a", url="https://doi.org/10.1234/synthetic.a", synthetic=False, relations=[]),
            874: dict(title="Synthetic paper B", year=2021, journal=None, doi="10.1234/synthetic.b", url="https://doi.org/10.1234/synthetic.b", synthetic=False, relations=["Cysteine-Thiol"]),
            900001: dict(title="(document not in the corpus table) doi-cdcdcdcd", year=None, journal=None, doi=None, url=None, synthetic=True, relations=[])}
    refs, report = [], []
    for number, texts in GRAPH_PAPER_TEXTS.items():
        hashes = [hashlib.sha256(t.encode("utf-8")).hexdigest() for t in texts]
        shown = [t + " (edited)" if bad_text and number == 195 else t for t in texts]
        refs.append(dict(id=number, cited=number in (195, 874, 900001), passages=shown, **meta[number]))
        report.append({"id": number, "passage_sha256": hashes, "passages": shown, "pdf_access": None, "pdf_license": None})
    return refs, report


class FakeOracleServer:
    """A stand-in for the local MeatCODE Oracle on its benchmark path (server/oracle_benchmark.py): the same routes, the same
    server-sent events for the classic route and the same JSON for the graph route. All text is synthetic. Used by the tests and
    by `run_pilot` dry runs; it listens on 127.0.0.1 only.

    `mode` picks one behaviour: ok | no_report | error_event | truncated | wrong_model | persona_mismatch | no_list (the partial cell
    answers 503: no list is loaded) | cap | graph_ask | reset | slow | wrong_effort | wrong_cap | wrong_pool (a classic cell reports another
    pool) | corpus_wrong (the partial cell reports 233 papers, none excluded) | corpus_drift (the manifest hash changes from the second
    answer on) | corpus_missing (no `corpus` in the report) | unpatched (D68: a rig without the keyword patch answers 400 to `retrieval_terms`) | terms_not_echoed | terms_wrong_hash (the report's keyword hash is missing or wrong) | no_sources (a classic reply whose retrieval found nothing: `sources` is [] and the report says used_fallback, as the trial of 21 Dec showed) | graph_detail (the graph reply also has `answer_detail`, as the real server's funnel does). `requests` records every request; `max_in_flight` the largest number at once.
    Modes graph_papers and graph_papers_bad (D92): the graph reply carries numbered paper `references` and the report lists the excerpts with their hashes (_bad: one excerpt does not match its hash).
    `effort` and `max_tokens` are what the fake server reports it ran with (a real server reports its own switches)."""

    def __init__(self, token: str = "t" * 40, mode: str = "ok", model: str = "claude-sonnet-5-5", graph_ready: bool = True,
                 env: str = "dev"):
        self.token, self.mode, self.model, self.graph_ready, self.env = token, mode, model, graph_ready, env
        self.effort = "medium" if mode == "wrong_effort" else "high"
        self.max_tokens = 12000 if mode == "wrong_cap" else 16000
        self.answers = 0                                  # reports built so far (the drift mode needs the count)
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
                if outer.mode == "no_list" and (body.get("benchmark") or {}).get("cell") == "classic-partial":
                    return self._json(503, {"error": "The partial-corpus list is not loaded on this server."})
                if outer.mode == "cap":
                    return self._json(429, {"error": "The daily benchmark cap is reached."})
                if outer.mode == "unpatched" and "retrieval_terms" in (body.get("benchmark") or {}):      # a rig without the D68 patch refuses the unknown field
                    return self._json(400, {"error": "Unknown benchmark field: retrieval_terms."})
                if outer.mode == "slow":
                    time.sleep(1.0)
                bm = body.get("benchmark") or {}
                extra = (bm.get("system_extra") or "").strip()
                sha = hashlib.sha256(("changed" if outer.mode == "persona_mismatch" else extra).encode("utf-8")).hexdigest()
                is_graph = self.path.endswith("/graph-oracle/ask")
                model = "claude-other-model" if outer.mode == "wrong_model" else outer.model
                report = {"schema": 1, "run_id": bm.get("run_id"), "cell": bm.get("cell"), "commit": "fake0001abcd",
                          "settings": {"model": outer.model, "max_tokens": outer.max_tokens, "effort": outer.effort},
                          "calls": [{"kind": "graph-model" if is_graph else "answer", "requested_model": outer.model, "model": model,
                                     "max_tokens": outer.max_tokens, "input_tokens": 1000, "output_tokens": 500,
                                     "stop_reason": "max_tokens" if outer.mode == "truncated" else "end_turn"}],
                          "timings": {"first_chunk_s": 0.2, "last_chunk_s": 1.1, "total_s": 1.2},
                          "sources": [] if is_graph or outer.mode == "no_sources" else fake_report_sources(outer.mode),
                          "used_fallback": outer.mode == "no_sources", "grounded": True, "consensus": False,
                          "echo": {"history_turns": 0, "memory": False, "files": 0, "guided": False,
                                   "system_extra_chars": len(extra), "system_extra_sha256": sha}}
                kind = bm.get("cell")
                if kind in ("classic-full", "classic-partial") and outer.mode != "corpus_missing":
                    outer.answers += 1
                    if kind == "classic-partial":
                        sha = ("deadbeef" if outer.mode == "corpus_drift" and outer.answers > 1 else "6c4e3f21d6cafc18") .ljust(64, "0")
                        big = outer.mode == "corpus_wrong"
                        report["corpus"] = {"corpus_id": "classic-full" if outer.mode == "wrong_pool" else "classic-partial",
                                            "papers": 233 if big else 172, "excluded_papers": 0 if big else 61, "manifest_sha256": sha,
                                            "rule": "listed papers only; term-coverage gate, no relevance cut"}
                    else:
                        report["corpus"] = {"corpus_id": "classic-partial" if outer.mode == "wrong_pool" else "classic-full",
                                            "rule": "citable pool: relevance gate"}
                terms = bm.get("retrieval_terms")
                if kind in ("classic-full", "classic-partial") and isinstance(terms, list) and terms and outer.mode != "terms_not_echoed":
                    query = " ".join(terms)       # what the D68 rig patch reports: hashes and counts, no term
                    shown = hashlib.sha256(("another query" if outer.mode == "terms_wrong_hash" else query).encode("utf-8")).hexdigest()
                    report["retrieval"] = {"keyword_condensing": True, "query_sha256": shown, "terms_n": len(terms), "query_words": len(query.split())}
                if is_graph:
                    session = self.headers.get("X-KG-Session", "")
                    if not re.fullmatch(r"[a-zA-Z0-9_-]{30,100}", session):
                        return self._json(400, {"error": "A valid browser session is required."})
                    if outer.mode == "graph_ask":
                        return self._json(200, {"ask": {"question": "Which aspect?", "options": []}, "answer": None, "benchmark": report})
                    out = {"answer": "Synthetic graph answer about thiols.", "source": "knowledge_graph_only",
                           "evidence": [{"id": "n1", "title": "Synthetic paper A", "doi": "10.1234/synthetic.a"}, {"id": "n2", "name": "An entity"}]}
                    if outer.mode in ("graph_papers", "graph_papers_bad"):
                        refs, report["sources"] = fake_graph_papers(outer.mode == "graph_papers_bad")
                        out.update(answer=GRAPH_PAPER_ANSWER, citation_style="papers", references=refs, answer_contract=True,
                                   references_check={"cited": [195, 874, 900001], "not_retrieved": [4242]},
                                   relations=[{"id": "Cysteine-Thiol", "source": "Cysteine", "target": "Thiol", "paper_ids": [874]}])
                    if outer.mode == "graph_detail":
                        out["answer_detail"] = "Working from: thiols come from cysteine and ribose (synthetic detail)."
                        out["shortened"] = False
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
                send("sources", json.dumps([] if outer.mode == "no_sources" else [{"id": 101, "title": "Synthetic paper A", "year": 2020, "journal": "J", "doi": "10.1234/Synthetic.A",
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

    `reply` (optional): a function from the request body to the JSON to return (the tests of the recipes use it).
    `mode`: ok | bad_json | fenced | think | schema_bad | truncated | rate_limit (429 twice, then ok) | always_500 | unauthorized |
    wrong_model | quote_wrong | no_choices | flip (the first key point changes its verdict when the list is reversed) |
    catalog_missing | ignores_effort (reasoning tokens do not follow reasoning_effort) | bad_json_once and truncated_once (only the FIRST reply is spoiled: the re-ask of D51 gets a good one). `verdicts` maps an id to yes | partly | no (default yes). `requests` records every request."""

    def __init__(self, key: str = "fake-key-for-the-dry-run", mode: str = "ok", model: str = "deepseek-ai/DeepSeek-V4.1-Flash-1214",
                 verdicts: Optional[dict[str, str]] = None, reply: Optional[Callable[[dict[str, Any]], Any]] = None):
        self.key, self.mode, self.model, self.verdicts = key, mode, model, dict(verdicts or {})
        self.reply = reply        # a function from the request body to the JSON the judge "returns": it replaces the key-point logic
        self.requests: list[dict[str, Any]] = []
        self._rate_limited = 0
        self._served = 0                # replies of the key-point logic so far (the `*_once` modes spoil only the first)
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
                if outer.reply is not None:
                    scripted = outer.reply(body)
                    return self._json(200, {"id": "fake-2", "object": "chat.completion", "created": 0, "model": outer.model,
                                            "choices": [{"index": 0, "finish_reason": "stop", "message": {
                                                "role": "assistant", "content": scripted if isinstance(scripted, str) else json.dumps(scripted)}}],
                                            "usage": {"prompt_tokens": 900, "completion_tokens": 300, "total_tokens": 1200}})
                outer._served += 1
                first = outer._served == 1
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
                if outer.mode == "bad_json" or (outer.mode == "bad_json_once" and first):
                    content = "I think the answer states both points, but here is no JSON."
                elif outer.mode == "fenced":
                    content = "```json\n" + content + "\n```"
                elif outer.mode == "think":
                    content = "<think>checking the first key point</think>" + content
                reply = {"id": "fake-1", "object": "chat.completion", "created": 0,
                         "model": "some-other/Model" if outer.mode == "wrong_model" else outer.model,
                         "choices": [{"index": 0, "finish_reason": "length" if (outer.mode == "truncated" or (outer.mode == "truncated_once" and first)) else "stop",
                                      "message": {"role": "assistant", "content": content, "reasoning_content": "synthetic reasoning"}}],
                         "usage": {"prompt_tokens": 1200, "completion_tokens": 800, "total_tokens": 2000, "estimated_cost": 0.0036,
                                   "completion_tokens_details": {"reasoning_tokens": 0 if (body.get("reasoning_effort") == "none"
                                                                                         and outer.mode != "ignores_effort") else 600}}}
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


class _FakeVendorServer:
    """Base for the loopback stand-ins of the OpenAI and Google APIs. `handle(path, headers, body)` returns
    (status, content_type, payload_bytes, extra_headers); a server-sent stream is returned as a list of (event, json) pairs."""

    def __init__(self, key: str, mode: str, model: str):
        self.key, self.mode, self.model = key, mode, model
        self.requests: list[dict[str, Any]] = []
        self._count = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:
                pass

            def do_GET(self) -> None:
                outer.requests.append(dict(method="GET", path=self.path, headers=dict(self.headers), body={}))
                status, result, extra = outer.handle_get(self.path, self.headers)
                data = json.dumps(result).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    for k, v in extra.items():
                        self.send_header(k, v)
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def do_POST(self) -> None:
                n = int(self.headers.get("Content-Length", "0"))
                try:
                    body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
                except ValueError:
                    body = {}
                outer.requests.append(dict(method="POST", path=self.path, headers=dict(self.headers), body=body))
                outer._count += 1
                status, result = outer.handle(self.path, self.headers, body)
                try:
                    if isinstance(result, list):                     # a server-sent stream
                        self.send_response(status)
                        self.send_header("Content-Type", "text/event-stream")
                        self.end_headers()
                        for name, obj in result:
                            self.wfile.write(("event: %s\ndata: %s\n\n" % (name, json.dumps(obj))).encode("utf-8"))
                            self.wfile.flush()
                        return
                    data = json.dumps(result).encode()
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self.url = "http://127.0.0.1:%d" % self.port
        self._thread = threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)

    GET_HEADERS = {"x-ratelimit-limit-requests": "500", "x-ratelimit-remaining-requests": "499", "x-ratelimit-limit-tokens": "800000"}

    def handle_get(self, path: str, headers: Any) -> tuple[int, Any, dict[str, str]]:
        """GET /v1/models/<id> (OpenAI) and /v1beta/models/<id> (Google): the free check of the connect step (D44)."""
        if self.mode == "unauthorized":
            return 401, {"error": {"message": "bad key"}}, {}
        for prefix in ("/v1/models/", "/v1beta/models/"):
            if path.startswith(prefix) and len(path) > len(prefix):
                return 200, {"id": path[len(prefix):]}, dict(self.GET_HEADERS)
        return 404, {"error": {"message": "no such route"}}, {}

    def handle(self, path: str, headers: Any, body: dict[str, Any]) -> tuple[int, Any]:  # pragma: no cover
        raise NotImplementedError

    def __enter__(self) -> Any:
        self._thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()


class FakeOpenAIServer(_FakeVendorServer):
    """POST /v1/responses as the OpenAI adapter uses it, answered as a server-sent stream that ends with response.completed.
    `mode`: ok | no_search | truncated | refusal | failed | content_filter | rate_limit (429 once) | server_error | unauthorized |
    no_final (a stream with no final event) | plain_json (a JSON body although a stream was asked for)."""

    TEXT = "Synthetic OpenAI answer about thiols. A second claim carries a citation."

    def __init__(self, key: str = "o" * 32, mode: str = "ok", model: str = "gpt-6.2-sol"):
        super().__init__(key, mode, model)

    def _response(self, body: dict[str, Any], status: str = "completed") -> dict[str, Any]:
        m = self.mode
        text = self.TEXT
        start = text.index("A second claim")
        out: list[dict[str, Any]] = [{"type": "reasoning", "id": "rs_1", "summary": []}]
        if m != "no_search":
            out.append({"type": "web_search_call", "id": "ws_1", "status": "completed",
                        "action": {"type": "search", "query": "synthetic query one",
                                   "sources": [{"type": "url", "url": "https://example.org/a"}, {"type": "url", "url": "https://example.org/b"}]}})
            out.append({"type": "web_search_call", "id": "ws_2", "status": "completed", "action": {"type": "open_page", "url": "https://example.org/a"}})
        if m == "refusal":
            content: list[dict[str, Any]] = [{"type": "refusal", "refusal": "I cannot help with that."}]
        else:
            content = [{"type": "output_text", "text": text, "annotations": [
                {"type": "url_citation", "start_index": start, "end_index": len(text), "url": "https://example.org/a", "title": "Synthetic page A"}]}]
        out.append({"type": "message", "id": "msg_1", "status": "completed", "role": "assistant", "content": content})
        resp: dict[str, Any] = {"id": "resp_fake", "object": "response", "status": status, "model": body.get("model", self.model),
                                "output": out, "error": None, "incomplete_details": None,
                                "usage": {"input_tokens": 24000, "input_tokens_details": {"cached_tokens": 4000}, "output_tokens": 3000,
                                          "output_tokens_details": {"reasoning_tokens": 2000}, "total_tokens": 27000}}
        if m == "truncated":
            resp["status"], resp["incomplete_details"] = "incomplete", {"reason": "max_output_tokens"}
        elif m == "content_filter":
            resp["status"], resp["incomplete_details"] = "incomplete", {"reason": "content_filter"}
        elif m == "failed":
            resp["status"], resp["error"], resp["output"] = "failed", {"code": "server_error", "message": "synthetic failure"}, []
        return resp

    def handle(self, path: str, headers: Any, body: dict[str, Any]) -> tuple[int, Any]:
        if self.mode == "unauthorized" or headers.get("Authorization") != "Bearer " + self.key:
            return 401, {"error": {"message": "Incorrect API key provided"}}
        if self.mode == "server_error":
            return 500, {"error": {"message": "boom"}}
        if self.mode == "rate_limit" and self._count == 1:
            return 429, {"error": {"message": "Rate limit reached"}}
        resp = self._response(body)
        if self.mode == "plain_json":
            return 200, resp
        created = dict(resp, status="in_progress", output=[], usage=None)
        events: list[tuple[str, Any]] = [("response.created", {"type": "response.created", "response": created})]
        if self.mode != "no_final":
            kind = {"incomplete": "response.incomplete", "failed": "response.failed"}.get(resp["status"], "response.completed")
            events.append((kind, {"type": kind, "response": resp}))
        return 200, events


class FakeGoogleServer(_FakeVendorServer):
    """POST /v1beta/interactions as the Google adapter uses it (key in x-goog-api-key, header Api-Revision 2026-05-20).
    `mode`: ok | no_search | incomplete | failed | redirect | empty_answer | bad_shape | rate_limit (429 once) | unauthorized."""

    TEXT = "Synthetic Gemini answer about thiols. A second claim carries a citation."

    def __init__(self, key: str = "g" * 32, mode: str = "ok", model: str = "gemini-4-carbon"):
        super().__init__(key, mode, model)

    def handle(self, path: str, headers: Any, body: dict[str, Any]) -> tuple[int, Any]:
        if self.mode == "unauthorized" or headers.get("x-goog-api-key") != self.key:
            return 403, {"error": {"message": "API key not valid"}}
        if headers.get("Api-Revision") != "2026-05-20":
            return 400, {"error": {"message": "Unknown Api-Revision"}}
        if self.mode == "rate_limit" and self._count == 1:
            return 429, {"error": {"message": "Resource exhausted"}}
        if self.mode == "bad_shape":
            return 200, {"id": "x", "status": "completed", "outputs": []}
        m, text = self.mode, self.TEXT
        start = text.index("A second claim")
        url = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AbCd" if m == "redirect" else "https://example.org/g"
        steps: list[dict[str, Any]] = [{"type": "thought", "summary": [{"type": "text", "text": "thinking"}], "signature": "sig"}]
        if m != "no_search":
            steps.append({"type": "google_search_call", "arguments": {"queries": ["synthetic query one", "synthetic query two"]}})
            steps.append({"type": "google_search_result", "call_id": "search_001", "result": [{"search_suggestions": "<div>widget</div>"}]})
        blocks: list[dict[str, Any]] = [] if m == "empty_answer" else [
            {"type": "text", "text": text, "annotations": [
                {"type": "url_citation", "url": url, "title": "example.org", "start_index": start, "end_index": len(text)}]}]
        steps.append({"type": "model_output", "content": blocks})
        status = {"incomplete": "incomplete", "failed": "failed"}.get(m, "completed")
        resp: dict[str, Any] = {"id": "v1_fake", "object": "interaction", "status": status, "model": body.get("model", self.model),
                                "steps": steps, "usage": {"total_tokens": 8400, "total_input_tokens": 6000, "total_output_tokens": 900,
                                                          "total_thought_tokens": 1500}}
        if m == "failed":
            resp["error"] = {"message": "synthetic failure"}
        return 200, resp


class FakeDeepInfraAnswerServer(_FakeVendorServer):
    """POST /v1/openai/chat/completions as the DeepInfra ANSWERER of the calibration cell uses it (D82; the judge's fake above answers key-point
    JSON, this one answers a free-text question). Key in `Authorization: Bearer`. Loopback only, synthetic text.
    The reply carries a hidden reasoning (`message.reasoning_content`, which holds REASONING_MARKER so a test can prove it never reaches the record
    or the answer text), `usage` with cached prompt tokens, reasoning tokens inside the completion tokens and DeepInfra's `estimated_cost`.
    `mode`: ok | think_inline (a <think> block inside `content`) | think_unclosed | truncated (finish_reason length) | content_filter |
    empty_content | no_reasoning | rate_limit (429 once) | always_500 | unauthorized | wrong_model | no_choices | not_json."""

    TEXT = "Synthetic DeepSeek answer about thiols. A second claim follows without any source."
    REASONING_MARKER = "HIDDEN-REASONING-MARKER-7F3A"

    def __init__(self, key: str = "d" * 32, mode: str = "ok", model: str = "deepseek-ai/DeepSeek-V4.1-Flash-1214"):
        super().__init__(key, mode, model)
        self.url = "http://127.0.0.1:%d/v1/openai" % self.port

    def handle(self, path: str, headers: Any, body: dict[str, Any]) -> tuple[int, Any]:
        if self.mode == "unauthorized" or headers.get("Authorization") != "Bearer " + self.key:
            return 401, {"error": {"message": "Invalid token"}}
        if not path.endswith("/v1/openai/chat/completions"):
            return 404, {"error": {"message": "no such route"}}
        if self.mode == "always_500":
            return 500, {"error": {"message": "boom"}}
        if self.mode == "rate_limit" and self._count == 1:
            return 429, {"error": {"message": "Rate limited"}}
        if self.mode == "not_json":
            return 200, "this is not a chat completion"
        if self.mode == "no_choices":
            return 200, {"id": "x", "object": "chat.completion", "model": self.model, "choices": []}
        m, text = self.mode, self.TEXT
        content = text
        if m == "think_inline":
            content = "<think>%s inline reasoning</think>%s" % (self.REASONING_MARKER, text)
        elif m == "think_unclosed":
            content = "<think>%s the reasoning ran out of tokens" % self.REASONING_MARKER
        elif m == "empty_content":
            content = ""
        message: dict[str, Any] = {"role": "assistant", "content": content}
        if m != "no_reasoning":
            message["reasoning_content"] = "%s step by step about thiols" % self.REASONING_MARKER
        finish = "length" if m == "truncated" else "content_filter" if m == "content_filter" else "stop"
        return 200, {"id": "fake-answer", "object": "chat.completion", "created": 0,
                     "model": "some-other/Model" if m == "wrong_model" else body.get("model", self.model),
                     "choices": [{"index": 0, "finish_reason": finish, "message": message}],
                     "usage": {"prompt_tokens": 1500, "completion_tokens": 5000, "total_tokens": 6500, "estimated_cost": 0.0033,
                               "prompt_tokens_details": {"cached_tokens": 500},
                               "completion_tokens_details": {"reasoning_tokens": 4200 if m != "no_reasoning" else 0}}}


GRAPH_HASH_ONE, GRAPH_HASH_TWO = "a" * 20, "b" * 20             # D87: the 20-hex document names of the two synthetic papers of the fake graph store


class FakeGraphStore:
    """D87: a stand-in for the curated LightRAG store (`graph_local.GraphStore`): synthetic entities, relations and chunks, no database. A dry run of the
    `local:graph-curated` cell uses it. `calls` records what was asked."""

    def __init__(self, entities: Any = None, relations: Any = None, chunks: Any = None, by_id: Optional[dict[str, dict[str, Any]]] = None, fail: bool = False):
        c = lambda cid, text, h: {"id": cid, "text": text, "file_path": "doi-%s.txt" % h}      # noqa: E731
        self._e = list(entities) if entities is not None else [{"name": "thiol", "text": "Thiols are sulfur compounds that carry a meaty aroma.", "chunk_ids": ["c3"],
                                                                 "file_path": "doi-%s.txt" % GRAPH_HASH_ONE}]
        self._r = list(relations) if relations is not None else [{"source": "thiol", "target": "meaty aroma", "text": "Thiols give a meaty aroma.", "chunk_ids": [],
                                                                   "file_path": "doi-%s.txt" % GRAPH_HASH_ONE}]
        self._c = list(chunks) if chunks is not None else [c("c1", "Synthetic passage one about thiols and heat.", GRAPH_HASH_ONE),
                                                           c("c2", "Synthetic passage two about lipids.", GRAPH_HASH_TWO)]
        self._by = dict(by_id) if by_id is not None else {"c3": c("c3", "Synthetic linked passage about thiols.", GRAPH_HASH_TWO)}
        self.fail, self.calls = fail, []

    def _check(self) -> None:
        if self.fail:
            raise RuntimeError("the fake graph store is switched off")

    def entities(self, vector: list[float], k: int) -> list[dict[str, Any]]:
        self.calls.append(("entities", k))
        self._check()
        return self._e[:k]

    def relations(self, vector: list[float], k: int) -> list[dict[str, Any]]:
        self.calls.append(("relations", k))
        self._check()
        return self._r[:k]

    def chunks(self, vector: list[float], k: int) -> list[dict[str, Any]]:
        self.calls.append(("chunks", k))
        self._check()
        return self._c[:k]

    def chunks_by_id(self, ids: Any) -> dict[str, dict[str, Any]]:
        self.calls.append(("chunks_by_id", list(ids)))
        self._check()
        return {i: self._by[i] for i in ids if i in self._by}


class FakeGraphTools:
    """D87: embeddings and a reranker without a network (`graph_local.RetrievalTools`): a fixed vector, and a score that is higher for a passage that mentions thiols."""

    def __init__(self) -> None:
        self.embedded: list[list[str]] = []
        self.reranked: list[tuple[str, list[str]]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.embedded.append(list(texts))
        return [[0.1, 0.2, 0.3] for _ in texts]

    def rerank(self, query: str, docs: list[str]) -> list[float]:
        self.reranked.append((query, list(docs)))
        return [1.0 if "thiol" in d.lower() else 0.1 for d in docs]


def fake_graph_parts() -> tuple[Any, Any, Any]:
    """D87: (store, tools, resolver) for a dry run of the curated graph cell: two synthetic corpus papers (ids 195 and 874) behind the fake store's two documents."""
    from .graph_local import PaperResolver
    resolver = PaperResolver({GRAPH_HASH_ONE: {"id": 195, "title": "Synthetic paper one", "year": 2024, "doi": "10.0000/synthetic.one"},
                              GRAPH_HASH_TWO: {"id": 874, "title": "Synthetic paper two", "year": 2025, "doi": "10.0000/synthetic.two"}}, {},
                             title_of=lambda name: "Introduction of " + name)
    return FakeGraphStore(), FakeGraphTools(), resolver


def fake_card_book() -> Any:
    """D94: a card table for the two synthetic papers of the fake graph (ids 195 and 874), and the label a dry run uses instead of a model call."""
    from . import evidence_cards as EC
    rows = {195: {"study_type": "experimental", "year": 2024, "journal": "Synthetic Journal", "main_claim": "Synthetic finding one.", "matrix": ["Pork analogue"], "method": ["GC-MS"]},
            874: {"study_type": "review", "year": 2025, "journal": "Synthetic Reviews", "main_claim": "Synthetic finding two.", "matrix": [], "method": []}}
    return EC.CardBook.from_json(EC.book_to_json(rows, built_at="fake", note="synthetic"))


def fake_labeller(question: str, papers: Any, cards: Any) -> tuple[str, str, None]:
    return "complementary", "synthetic papers, a dry run", None


def schema_reply(body: dict[str, Any]) -> Any:
    """A reply for `FakeDeepInfraServer(reply=...)` that satisfies WHATEVER JSON schema the request carries: one element per array, the
    last enum value (a recipe's "no") for a verdict, an empty string elsewhere, a short synthetic `note`. It proves that a stage runs end to
    end; the numbers it produces mean nothing."""
    schema = ((body.get("response_format") or {}).get("json_schema") or {}).get("schema") or {}

    def make(node: Any, name: str = "") -> Any:
        if not isinstance(node, dict):
            return None
        if node.get("enum"):
            return node["enum"][-1]
        kind = node.get("type")
        if kind == "object":
            props = node.get("properties") or {}
            return {k: make(v, k) for k, v in props.items() if k in (node.get("required") or props)}
        if kind == "array":
            return [make(node.get("items") or {}, name)]
        if kind == "string":
            return "Synthetic note." if name == "note" else ("x1" if name == "id" else "")
        if kind in ("integer", "number"):
            return 0
        if kind == "boolean":
            return False
        return None
    return make(schema) if schema else {"items": [], "note": "Synthetic note."}


# ============================================================================================================ fake Google (D46)
def fake_service_account(folder: Any) -> tuple[Any, Any]:
    """Write a throwaway service-account key file (a fresh RSA key made with openssl) and its public half into `folder`.
    -> (key file, public key file). The key is worthless and exists only in the test's temporary folder."""
    import os
    import subprocess
    from pathlib import Path
    folder = Path(folder)
    pem, pub = folder / "throwaway.pem", folder / "throwaway_pub.pem"
    subprocess.run(["openssl", "genrsa", "-out", str(pem), "2048"], check=True, capture_output=True, timeout=60)
    subprocess.run(["openssl", "rsa", "-in", str(pem), "-pubout", "-out", str(pub)], check=True, capture_output=True, timeout=60)
    key = folder / "service_account.json"
    key.write_text(json.dumps({"type": "service_account", "project_id": "fake-project", "client_email": "bench@fake-project.iam.gserviceaccount.com",
                               "private_key": pem.read_text(), "token_uri": "https://oauth2.googleapis.com/token"}), encoding="utf-8")
    os.chmod(key, 0o600)
    pem.unlink()                                              # only the JSON file keeps the private half, like Google's download
    return key, pub


class FakeGoogleSheetsServer:
    """Loopback stand-in for oauth2.googleapis.com/token and sheets.googleapis.com (D46): a sign-in that checks the signed request
    (and its RS256 signature when `public_key` is given) and the few Sheets calls sheet_sync.py makes. The tabs live in `.tabs`
    (title -> list of rows, the header row first).
    `mode`: ok | bad_key (the sign-in refuses) | forbidden (403) | not_found (404) | rate_limit_once (429 once, Retry-After 0) |
    server_error (500 on every sheet call) | no_header_write (never used by the tests; kept for symmetry)."""

    SHEET_ID = "fake-sheet-id-0123456789abcdefABCDEF"

    def __init__(self, mode: str = "ok", public_key: Any = None, sheet_id: Optional[str] = None):
        import re as _re
        import urllib.parse as _up
        self.mode, self.public_key = mode, public_key
        self.sheet_id = sheet_id or self.SHEET_ID
        self.tabs: dict[str, list[list[Any]]] = {}
        self._extra: dict[str, Any] = {}                     # D86: further sheets this one fake also serves (`second_sheet`), each with its own tabs
        self.cols: dict[str, int] = {}                       # D62: the grid width of each tab (26 unless the tab was made wider): a write beyond it is refused, as by Google
        self.requests: list[dict[str, Any]] = []
        self.tokens_issued = 0
        self.reject_tokens_below = 0                         # a sheet call with an older token gets 401 (the token was revoked)
        self.formats = 0
        self._lock = threading.Lock()
        self._rate_limited = False
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a: Any) -> None:
                pass

            def _send(self, status: int, obj: Any, extra: Optional[dict[str, str]] = None) -> None:
                data = json.dumps(obj).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    for k, v in (extra or {}).items():
                        self.send_header(k, v)
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def _handle(self, method: str) -> None:
                n = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(n).decode("utf-8") if n else ""
                parsed = _up.urlsplit(self.path)
                with outer._lock:
                    outer.requests.append({"method": method, "path": _up.unquote(parsed.path), "query": parsed.query,
                                           "has_bearer": (self.headers.get("Authorization") or "").startswith("Bearer ")})
                    if parsed.path == "/token":
                        status, obj, extra = outer._token(raw)
                    else:
                        try:
                            body = json.loads(raw) if raw else {}
                        except ValueError:
                            body = {}
                        status, obj, extra = outer._sheets(method, _up.unquote(parsed.path), _up.parse_qs(parsed.query), body,
                                                           self.headers.get("Authorization") or "")
                self._send(status, obj, extra)

            def do_GET(self) -> None:
                self._handle("GET")

            def do_POST(self) -> None:
                self._handle("POST")

        self._re = _re
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self._httpd.server_address[1]
        self.token_url = self.url + "/token"
        self._thread = threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)

    # ------------------------------------------------------------------------------------------------------------- the sign-in
    def _token(self, raw: str) -> tuple[int, Any, dict[str, str]]:
        import base64
        import os
        import subprocess
        import tempfile
        import urllib.parse as up
        form = {k: v[0] for k, v in up.parse_qs(raw).items()}
        refuse = (400, {"error": "invalid_grant", "error_description": "Invalid JWT Signature."}, {})
        if self.mode == "bad_key" or form.get("grant_type") != "urn:ietf:params:oauth:grant-type:jwt-bearer":
            return refuse
        parts = (form.get("assertion") or "").split(".")
        if len(parts) != 3:
            return refuse
        pad = lambda t: t + "=" * (-len(t) % 4)                    # noqa: E731
        try:
            head = json.loads(base64.urlsafe_b64decode(pad(parts[0])))
            claims = json.loads(base64.urlsafe_b64decode(pad(parts[1])))
            sig = base64.urlsafe_b64decode(pad(parts[2]))
        except ValueError:
            return refuse
        if (head.get("alg") != "RS256" or not str(claims.get("iss", "")).endswith("iam.gserviceaccount.com")
                or claims.get("scope") != "https://www.googleapis.com/auth/spreadsheets" or claims.get("aud") != self.token_url
                or int(claims.get("exp", 0)) - int(claims.get("iat", 0)) != 3600):
            return refuse
        if self.public_key is not None:
            with tempfile.TemporaryDirectory() as d:
                sigfile = os.path.join(d, "sig")
                with open(sigfile, "wb") as fh:
                    fh.write(sig)
                ok = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(self.public_key), "-signature", sigfile],
                                    input=(parts[0] + "." + parts[1]).encode("ascii"), capture_output=True, timeout=20).returncode == 0
            if not ok:
                return refuse
        self.tokens_issued += 1
        return 200, {"access_token": "fake-token-%d" % self.tokens_issued, "expires_in": 3600, "token_type": "Bearer"}, {}

    # ------------------------------------------------------------------------------------------------------------- the Sheets calls
    def _range(self, text: str) -> tuple[str, str]:
        m = self._re.match(r"^'((?:[^']|'')*)'!(.*)$", text)
        if not m:
            raise ValueError(text)
        return m.group(1).replace("''", "'"), m.group(2)

    def second_sheet(self, sheet_id: str) -> Any:
        """D86: serve one more sheet (its own tabs and grid widths) next to this fake's own, under the same sign-in and the same mode: the routing of the score
        stage between the Judge sheet and the results sheet is tested against two sheets that cannot see each other's tabs. -> an object with `.sheet_id`, `.tabs`, `.cols`."""
        import types
        extra = types.SimpleNamespace(sheet_id=sheet_id, tabs={}, cols={})
        self._extra[sheet_id] = extra
        return extra

    def _sheets(self, method: str, path: str, query: dict[str, list[str]], body: dict[str, Any], auth: str) -> tuple[int, Any, dict[str, str]]:
        for sid, extra in self._extra.items():                       # a call for a further sheet runs the same code on that sheet's own tabs
            if path.startswith("/v4/spreadsheets/" + sid):
                own = (self.tabs, self.cols, self.sheet_id)
                self.tabs, self.cols, self.sheet_id = extra.tabs, extra.cols, sid
                try:
                    return self._sheets_of_one(method, path, query, body, auth)
                finally:
                    self.tabs, self.cols, self.sheet_id = own
        return self._sheets_of_one(method, path, query, body, auth)

    def _sheets_of_one(self, method: str, path: str, query: dict[str, list[str]], body: dict[str, Any], auth: str) -> tuple[int, Any, dict[str, str]]:
        prefix = "/v4/spreadsheets/" + self.sheet_id
        token_no = int(auth.rsplit("-", 1)[-1]) if auth.startswith("Bearer fake-token-") and auth.rsplit("-", 1)[-1].isdigit() else -1
        if token_no < 0 or token_no < self.reject_tokens_below:
            return 401, {"error": {"message": "invalid credentials"}}, {}
        if self.mode == "forbidden":
            return 403, {"error": {"message": "The caller does not have permission"}}, {}
        if self.mode == "not_found" or not path.startswith(prefix):
            return 404, {"error": {"message": "Requested entity was not found."}}, {}
        if self.mode == "server_error":
            return 500, {"error": {"message": "backend error"}}, {}
        if self.mode == "rate_limit_once" and not self._rate_limited:
            self._rate_limited = True
            return 429, {"error": {"message": "quota"}}, {"Retry-After": "0"}
        rest = path[len(prefix):]
        if method == "GET" and rest == "":
            return 200, {"sheets": [{"properties": {"sheetId": i + 1, "title": t, "gridProperties": {"columnCount": self.cols.get(t, 26)}}}
                                    for i, t in enumerate(self.tabs)]}, {}
        if method == "GET" and rest.startswith("/values/"):                     # D59: the first row of a tab (the header check of ensure_tab)
            tab, _ = self._range(rest[len("/values/"):])
            if tab not in self.tabs:
                return 400, {"error": {"message": "Unable to parse range: %s" % tab}}, {}
            first = self.tabs[tab][0] if self.tabs[tab] else []
            return 200, {"majorDimension": "ROWS", **({"values": [first]} if first else {})}, {}
        if rest == ":batchUpdate":
            replies: list[Any] = []
            for req in body.get("requests", []):
                if "addSheet" in req:
                    title = req["addSheet"]["properties"]["title"]
                    if title in self.tabs:
                        return 400, {"error": {"message": "A sheet with the name %s already exists." % title}}, {}
                    self.tabs[title] = []
                    self.cols[title] = int((req["addSheet"]["properties"].get("gridProperties") or {}).get("columnCount") or 26)
                    replies.append({"addSheet": {"properties": {"sheetId": len(self.tabs), "title": title}}})
                elif "appendDimension" in req:
                    ad = req["appendDimension"]
                    title = list(self.tabs)[int(ad["sheetId"]) - 1]
                    if ad.get("dimension") != "COLUMNS" or int(ad.get("length", 0)) < 1:
                        return 400, {"error": {"message": "this fake only appends columns"}}, {}
                    self.cols[title] = self.cols.get(title, 26) + int(ad["length"])
                    replies.append({})
                elif "repeatCell" in req:
                    self.formats += 1
                    replies.append({})
            return 200, {"replies": replies}, {}
        if rest == "/values:batchUpdate":
            if body.get("valueInputOption") != "RAW":
                return 400, {"error": {"message": "this fake only takes RAW values"}}, {}
            for item in body.get("data", []):
                tab, cell = self._range(item["range"])
                if tab not in self.tabs or cell != "A1":
                    return 400, {"error": {"message": "Unable to parse range"}}, {}
                if any(len(row) > self.cols.get(tab, 26) for row in item["values"]):
                    return 400, {"error": {"message": "Range exceeds grid limits. Max columns: %d" % self.cols.get(tab, 26)}}, {}
                for i, row in enumerate(item["values"]):
                    while len(self.tabs[tab]) <= i:
                        self.tabs[tab].append([])
                    self.tabs[tab][i] = row
            return 200, {"totalUpdatedRows": 1}, {}
        if rest.startswith("/values/") and rest.endswith(":append"):
            tab, _ = self._range(rest[len("/values/"):-len(":append")])
            if tab not in self.tabs:
                return 400, {"error": {"message": "Unable to parse range: %s" % tab}}, {}
            if query.get("valueInputOption") != ["RAW"] or query.get("insertDataOption") != ["INSERT_ROWS"]:
                return 400, {"error": {"message": "this fake needs RAW and INSERT_ROWS"}}, {}
            if any(len(row) > self.cols.get(tab, 26) for row in body.get("values", [])):
                return 400, {"error": {"message": "Range exceeds grid limits. Max columns: %d" % self.cols.get(tab, 26)}}, {}
            self.tabs[tab].extend(body.get("values", []))
            return 200, {"updates": {"updatedRows": len(body.get("values", []))}}, {}
        if rest.startswith("/values/") and rest.endswith(":clear"):
            tab, cell = self._range(rest[len("/values/"):-len(":clear")])
            m = self._re.fullmatch(r"A2:([A-Z]{1,2})", cell)
            width = sum((ord(ch) - 64) * 26 ** i for i, ch in enumerate(reversed(m.group(1)))) if m else 0
            if tab not in self.tabs or not m:
                return 400, {"error": {"message": "Unable to parse range"}}, {}
            if width > self.cols.get(tab, 26):                                              # D62: a range beyond the grid is refused, like Google
                return 400, {"error": {"message": "Range exceeds grid limits. Max columns: %d" % self.cols.get(tab, 26)}}, {}
            self.tabs[tab] = self.tabs[tab][:1]
            return 200, {}, {}
        return 404, {"error": {"message": "no such route"}}, {}

    def calls(self, kind: str) -> int:
        """How many requests of one kind: sheet (any), append, write, clear, token."""
        want = {"append": lambda r: r["path"].endswith(":append"), "write": lambda r: r["path"].endswith("/values:batchUpdate"),
                "clear": lambda r: r["path"].endswith(":clear"), "token": lambda r: r["path"] == "/token",
                "sheet": lambda r: r["path"] != "/token"}[kind]
        return sum(1 for r in self.requests if want(r))

    def __enter__(self) -> Any:
        self._thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
