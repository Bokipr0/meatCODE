# Last updated: 2026-12-20 11:16 UTC · Claude (Sonnet 5.5, advisory 2) · report tests: sources[].passages, pdf_access and pdf_license · Prev: 2026-12-20 00:25 UTC · Claude (Sonnet 5.5, advisory 2 fork) · the partial-corpus cell is built: tests for the frozen paper list, the pool retrieval and the report (replaces the 501 test) · Prev: 2026-12-19 22:17 UTC · Claude (Sonnet 5.5, advisory) · new: tests for the token-gated benchmark path of the two Oracle answer routes (benchmark decisions D28 to D30); fake model client, no network
"""Run:  python3 tests/test_oracle_benchmark.py

The benchmark path (server/oracle_benchmark.py) lets ONE machine that holds BENCHMARK_TOKEN ask the Oracles without a
personal sign-in, with a `benchmark` envelope, and read back what the server really used. These tests drive the REAL
request handlers on a loopback port with a fake model client (nothing leaves the machine) and check the four promises:
  1. closed by default: no token set, a short token, production, a wrong token, or the wrong route -> exactly today's 401;
  2. narrow: only `question` + `benchmark`; no history, files, guided turn or memory; consensus off unless asked;
  3. private: the persona text reaches the answer prompt only (never retrieval); no staging log, no audit hook;
  4. honest: the reply says what was used (model, tokens, sources by hash), and the token appears in no reply.
"""
import http.client
import importlib
import json
import os
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))

import oracle_benchmark as bmk

TOKEN = "t" * 12 + "-fixture-not-a-secret-" + "k" * 6          # 40 characters
PERSONA = "PERSONA-MARKER: you are a fixture persona. Answer in plain words."
QUESTION = "How does cysteine with ribose give a meaty aroma?"
PASSAGE = "PASSAGE-MARKER heating cysteine with ribose forms thiols."
RESET = ("BENCHMARK_TOKEN", "BENCHMARK_DAILY_CAP", "ORACLE_ANSWER_MODEL", "ORACLE_ANSWER_MAX_TOKENS",
         "ORACLE_ANSWER_TIMEOUT", "ORACLE_ANSWER_EFFORT", "KG_ORACLE_MODEL", "KG_ORACLE_MAX_TOKENS",
         "SITE_PASSWORD", "ACCOUNTS_DATABASE_URL")


def bm_body(cell="classic-full", question=QUESTION, **extra):
    envelope = dict(cell=cell, run_id="run-1", system_extra=PERSONA)
    envelope.update(extra)
    return {"question": question, "benchmark": envelope}


class EnvelopeAndModuleTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, {"BENCHMARK_TOKEN": TOKEN})
        patcher.start()
        self.addCleanup(patcher.stop)
        bmk._COUNT.update(day=None, n=0)

    def test_it_exists_only_with_a_long_token_and_never_on_production(self):
        self.assertTrue(bmk.enabled("dev"))
        self.assertTrue(bmk.enabled("staging"))
        for env in ("prod", "PROD", " production ", "", None):
            self.assertFalse(bmk.enabled(env), env)
        with patch.dict(os.environ, {"BENCHMARK_TOKEN": "x" * (bmk.MIN_TOKEN - 1)}):
            self.assertFalse(bmk.enabled("dev"))
        with patch.dict(os.environ, {"BENCHMARK_TOKEN": "x" * bmk.MIN_TOKEN}):
            self.assertTrue(bmk.enabled("dev"))
        with patch.dict(os.environ, {"BENCHMARK_TOKEN": ""}):
            self.assertFalse(bmk.enabled("dev"))
            self.assertFalse(bmk.request_ok({"X-Benchmark-Token": ""}, "POST", "/api/ask", "dev"))

    def test_the_token_opens_only_a_few_routes(self):
        ok = lambda headers, method, path, env="dev": bmk.request_ok(headers, method, path, env)   # noqa: E731
        good = {"X-Benchmark-Token": TOKEN}
        self.assertTrue(ok(good, "POST", "/api/ask"))
        self.assertTrue(ok(good, "POST", "/api/graph-oracle/ask"))
        for path in ("/api/version", "/api/health", "/api/graph-oracle/status"):
            self.assertTrue(ok(good, "GET", path), path)
        self.assertFalse(ok(good, "GET", "/api/ask"))                    # right path, wrong method
        self.assertFalse(ok(good, "POST", "/api/version"))
        for path in ("/api/experts", "/api/oracle/uploads", "/api/flags/set", "/api/graph-oracle/feedback", "/", ""):
            self.assertFalse(ok(good, "POST", path), path)
            self.assertFalse(ok(good, "GET", path), path)
        self.assertFalse(ok({"X-Benchmark-Token": TOKEN + "x"}, "POST", "/api/ask"))
        self.assertFalse(ok({"X-Benchmark-Token": TOKEN[:-1]}, "POST", "/api/ask"))
        self.assertFalse(ok({}, "POST", "/api/ask"))
        self.assertFalse(ok(None, "POST", "/api/ask"))
        self.assertFalse(ok(good, "POST", "/api/ask", "prod"))

    def test_a_valid_envelope(self):
        env = bmk.envelope(bm_body(), "classic")
        self.assertEqual((env["cell"], env["run_id"], env["consensus"]), ("classic-full", "run-1", False))
        self.assertEqual((env["system_extra"], env["extra_chars"]), (PERSONA, len(PERSONA)))
        self.assertEqual(env["extra_sha256"], bmk.sha256_text(PERSONA))
        self.assertEqual(bmk.envelope(bm_body(consensus=True), "classic")["consensus"], True)
        self.assertEqual(bmk.envelope(bm_body("graph", consensus=True), "graph")["consensus"], False)   # classic only
        no_persona = bm_body()
        del no_persona["benchmark"]["system_extra"]
        self.assertEqual(bmk.envelope(no_persona, "classic")["system_extra"], "")

    def test_everything_else_is_refused(self):
        bad = [
            "not an object",
            {"question": "q"},                                                       # no envelope
            dict(bm_body(), history=[{"role": "user", "content": "x"}]),
            dict(bm_body(), guided=True),
            dict(bm_body(), skip=True),
            dict(bm_body(), _files=[{"name": "a"}]),
            dict(bm_body(), files=["abc"]),
            bm_body(extra_field=1),
            bm_body(cell="graph"),                                                   # a graph cell on the classic route
            bm_body(cell="nope"),
            bm_body(cell=None),
            bm_body(run_id=""), bm_body(run_id="x" * 65), bm_body(run_id="has space"), bm_body(run_id=7),
            bm_body(system_extra="x" * (bmk.MAX_EXTRA + 1)), bm_body(system_extra=["a"]),
            bm_body(consensus="yes"), bm_body(consensus=1),
            {"question": "q", "benchmark": "classic-full"},
        ]
        for body in bad:
            with self.assertRaises(ValueError, msg=repr(body)[:80]):
                bmk.envelope(body, "classic")
        with self.assertRaises(ValueError):
            bmk.envelope(bm_body("classic-full"), "graph")                           # and the other way round

    def test_the_daily_cap(self):
        with patch.dict(os.environ, {"BENCHMARK_DAILY_CAP": "2"}):
            self.assertEqual([bmk.allow(), bmk.allow(), bmk.allow()], [True, True, False])
            bmk._COUNT["day"] = "1970-01-01"                                         # a new UTC day starts again
            self.assertTrue(bmk.allow())
        with patch.dict(os.environ, {"BENCHMARK_DAILY_CAP": "lots"}):
            bmk._COUNT.update(day=None, n=0)
            self.assertTrue(bmk.allow())                                             # unreadable value -> the default cap

    def test_the_report_never_breaks_an_answer_and_holds_no_secret(self):
        env = bmk.envelope(bm_body(), "classic")
        report = bmk.Report(env, "abcdef123456", "claude-sonnet-5-5", {"output_config": {"effort": "high"}}, 12000)
        report.chunk()
        report.call("answer", SimpleNamespace(model="claude-sonnet-5-5", stop_reason="end_turn",
                                              usage=SimpleNamespace(input_tokens=11, output_tokens=22)))
        report.call("odd", object())                                                 # a message with no usage at all
        report.call_from_stream("answer", SimpleNamespace(get_final_message=lambda: 1 / 0))   # a stream that fails
        out = report.as_dict(sources=[{"id": 5, "fulltext_passages": [PASSAGE], "abstract": "ABSTRACT-MARKER",
                                       "pdf_access": "open_access", "pdf_license": "cc-by"}],
                             used_fallback=False, grounded=True)
        self.assertEqual((out["schema"], out["run_id"], out["cell"], out["commit"]), (1, "run-1", "classic-full", "abcdef123456"))
        self.assertEqual(out["settings"], dict(model="claude-sonnet-5-5", max_tokens=12000, effort="high"))
        self.assertEqual([c["input_tokens"] for c in out["calls"]], [11, None, None])
        self.assertEqual(out["calls"][0]["output_tokens"], 22)
        self.assertEqual(out["sources"], [{"id": 5, "passage_sha256": [bmk.sha256_text(PASSAGE)], "passages": [PASSAGE],
                                           "pdf_access": "open_access", "pdf_license": "cc-by"}])   # the excerpts the model saw, next to their hashes
        self.assertEqual(out["echo"], dict(history_turns=0, memory=False, files=0, guided=False,
                                           system_extra_chars=len(PERSONA), system_extra_sha256=bmk.sha256_text(PERSONA)))
        self.assertIn("first_chunk_s", out["timings"])
        blob = json.dumps(out)
        for secret in ("ABSTRACT-MARKER", PERSONA, QUESTION, TOKEN):     # no abstract, persona, question or token; passages only under sources
            self.assertNotIn(secret, blob)
        self.assertEqual(blob.count(PASSAGE), 1)
        for sha_hash in (bmk.sha256_text(p) for p in out["sources"][0]["passages"]):
            self.assertIn(sha_hash, out["sources"][0]["passage_sha256"])      # the stored text matches its hash

    def test_a_source_with_no_stored_text_has_empty_lists(self):
        env = bmk.envelope(bm_body(), "classic")
        out = bmk.Report(env, "abcdef123456", "m", {}, 100).as_dict(sources=[{"id": 9}, {"id": 10, "fulltext_passages": None}])
        self.assertEqual(out["sources"], [dict(id=9, passage_sha256=[], passages=[], pdf_access=None, pdf_license=None),
                                          dict(id=10, passage_sha256=[], passages=[], pdf_access=None, pdf_license=None)])


class PartialCorpusModuleTests(unittest.TestCase):
    """The paper list and the pool retrieval (server/oracle_benchmark.py, server/retrieval_gate.py), with a fake database."""
    SUMMARY = [dict(included=3, excluded=2, manifest_sha256="cd" * 32)]
    IDS = [dict(source_id=13), dict(source_id=11), dict(source_id=12)]

    def db(self, summary=None, ids=None, fail=None):
        calls = []

        def pg_rows(sql, params=None):
            calls.append((sql, params))
            if fail:
                raise fail
            if "corpus_manifest_summary" in sql:
                return list(self.SUMMARY if summary is None else summary)
            if "FROM benchmark.corpus_manifest" in sql:
                return list(self.IDS if ids is None else ids)
            return []
        return pg_rows, calls

    def test_the_manifest_is_read_sorted_and_counted(self):
        pg_rows, calls = self.db()
        m = bmk.load_manifest(pg_rows)
        self.assertEqual((m["ids"], m["included"], m["excluded"], m["manifest_sha256"]), ([11, 12, 13], 3, 2, "cd" * 32))
        self.assertTrue(all(p == ("classic-partial",) for _, p in calls))
        self.assertIn("NOT excluded", calls[1][0])                                   # the excluded papers are never in the pool

    def test_a_missing_or_inconsistent_list_is_an_error_with_a_safe_message(self):
        for kwargs in (dict(summary=[]), dict(summary=[dict(included=0, excluded=61, manifest_sha256=None)]),
                       dict(ids=[dict(source_id=11)]), dict(fail=RuntimeError("relation does not exist: secret-host"))):
            pg_rows, _ = self.db(**kwargs)
            with self.assertRaises(bmk.ManifestError) as ctx:
                bmk.load_manifest(pg_rows)
            self.assertNotIn("secret-host", str(ctx.exception))                      # only the error class is passed on

    def test_the_pool_is_the_list_and_the_search_text_is_the_questions_without_phrasing(self):
        seen = []

        def pg_rows(sql, params=None):
            seen.append((sql, params))
            return [dict(id=11, title="T", rank=0.5)] if sql is bmk.STRICT_SQL_IN else []
        rows, fallback = bmk.retrieve_in_pool("walk me through meaty aroma", [13, "11", 12], pg_rows, lambda r, asked: [dict(x, asked=asked) for x in r], 6)
        self.assertFalse(fallback)                                                   # a strict hit returns at once, like the classic route
        import retrieval_gate
        searched = retrieval_gate.search_text("walk me through meaty aroma")
        self.assertNotIn("walk", searched)                                           # a request-phrasing word is not a search term
        self.assertEqual(seen[0][1], (searched, [13, 11, 12], 6))                    # ids are integers, in the order given
        self.assertEqual(rows[0]["asked"], "walk me through meaty aroma")            # the passages are picked with the words as asked
        self.assertIn("id = ANY(%s)", bmk.STRICT_SQL_IN)
        self.assertNotIn("relevance_llm", bmk.STRICT_SQL_IN)

    def test_the_gated_fallback_runs_over_the_list_and_never_over_the_relevance_pool(self):
        import retrieval_gate
        seen = []

        def pg_rows(sql, params=None):
            seen.append((sql, params))
            return [dict(id=12, title="T", rank=0.1, coverage=0.55)] if sql is retrieval_gate.GATED_SQL_IN else []
        rows, fallback = bmk.retrieve_in_pool("an unlikely question about cysteine", [11, 12], pg_rows, lambda r, asked: r, 6)
        self.assertTrue(fallback)
        sql, params = seen[-1]
        self.assertIs(sql, retrieval_gate.GATED_SQL_IN)
        self.assertEqual(params["ids"], [11, 12])
        self.assertEqual(rows, [dict(id=12, title="T", rank=0.1, coverage=0.55)])
        self.assertNotIn("relevance_llm IS NULL", retrieval_gate.GATED_SQL_IN)
        self.assertIn("id = ANY(%(ids)s)", retrieval_gate.GATED_SQL_IN)

    def test_the_list_query_is_the_production_gate_with_only_its_pool_changed(self):
        import retrieval_gate
        back = retrieval_gate.GATED_SQL_IN.replace("WHERE search_vec IS NOT NULL AND id = ANY(%(ids)s)", retrieval_gate._POOL_CLAUSE)
        self.assertEqual(back, retrieval_gate.GATED_SQL)

    def test_an_error_in_the_pool_query_is_not_swallowed(self):
        def pg_rows(sql, params=None):
            if params is not None and not isinstance(params, dict):
                return []                                                            # the strict query finds nothing
            raise RuntimeError("database went away")
        with self.assertRaises(RuntimeError):                                        # the classic gate would fall back to another query;
            bmk.retrieve_in_pool("an unlikely question about cysteine", [11], pg_rows, lambda r, a: r, 6)   # the benchmark cell must not

    def test_if_the_gate_query_changes_the_cell_refuses_instead_of_using_another_pool(self):
        import retrieval_gate
        with patch.object(retrieval_gate, "GATED_SQL_IN", None):
            with self.assertRaises(RuntimeError):
                retrieval_gate.select_in(lambda *a, **k: [], "q", "q", [1], 6, ungated=lambda: [])

    def test_with_the_gate_off_the_plain_or_query_runs_over_the_same_list(self):
        import retrieval_gate
        seen = []

        def pg_rows(sql, params=None):
            seen.append((sql, params))
            return []
        with patch.object(retrieval_gate, "MIN_COVERAGE", 0.0):
            bmk.retrieve_in_pool("cysteine ribose thiol", [11, 12], pg_rows, lambda r, a: r, 6)
        self.assertEqual(seen[-1], (bmk.STRICT_SQL_IN, ("cysteine OR ribose OR thiol", [11, 12], 6)))

    def test_the_corpus_block_of_the_report(self):
        self.assertEqual(bmk.corpus_report("classic-full")["corpus"]["corpus_id"], "classic-full")
        m = dict(corpus_id="classic-partial", ids=[1, 2], included=2, excluded=5, manifest_sha256="ef" * 32)
        block = bmk.corpus_report("classic-partial", m)["corpus"]
        self.assertEqual((block["papers"], block["excluded_papers"], block["manifest_sha256"]), (2, 5, "ef" * 32))
        self.assertNotIn("ids", block)


class FakeStream:
    text_stream = ["An answer ", "about thiols [101]."]

    def get_final_message(self):
        return SimpleNamespace(model="claude-sonnet-5-5", stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=11, output_tokens=22))


class FakeStreamCM:
    def __enter__(self):
        return FakeStream()

    def __exit__(self, *exc):
        return False


class FakeLLM:
    """Records every model call the server makes."""

    def __init__(self):
        self.streams, self.creates = [], []
        self.messages = SimpleNamespace(stream=self._stream, create=self._create)

    def _stream(self, **kw):
        self.streams.append(kw)
        return FakeStreamCM()

    def _create(self, **kw):
        self.creates.append(kw)
        text = '{"central_claim": "thiols", "per_source": [{"id": 101, "stance": "agree"}]}' if "SOURCES:" in str(kw.get("messages")) \
            else "A graph answer."
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn", model=kw.get("model"),
                               usage=SimpleNamespace(input_tokens=5, output_tokens=6))


def read_reply(response):
    """Status, headers and the whole body; a server-sent stream is read to its `done` / `error` event (the server keeps
    the connection open afterwards)."""
    status, headers = response.status, dict(response.getheaders())
    if "text/event-stream" not in headers.get("Content-Type", ""):
        return status, headers, response.read().decode("utf-8", "replace"), []
    events, name, data, raw = [], None, [], []
    while True:
        line = response.readline()
        if not line:
            break
        text = line.decode("utf-8", "replace").rstrip("\n")
        raw.append(text)
        if text.startswith("event: "):
            name = text[7:]
        elif text.startswith("data:"):
            data.append(text[6:] if text.startswith("data: ") else "")
        elif text == "" and name:
            events.append((name, "\n".join(data)))
            if name in ("done", "error"):
                break
            name, data = None, []
    return status, headers, "\n".join(raw), events


class ServerCase(unittest.TestCase):
    """A real Handler on a loopback port; only the model client and the corpus retrieval are replaced."""
    app_env = "dev"
    token = TOKEN
    site_password = "fixture-site-password"

    @classmethod
    def setUpClass(cls):
        saved = {k: os.environ.pop(k) for k in RESET if k in os.environ}
        cls.addClassCleanup(os.environ.update, saved)
        env = dict(ANTHROPIC_API_KEY="local-fixture-not-a-key", APP_ENV=cls.app_env,
                   DATABASE_URL="postgresql://nobody:none@127.0.0.1:1/none",          # dummy: only makes the route call the stub below
                   RENDER_GIT_COMMIT="0123456789abcdef0123")
        if cls.site_password:
            env["SITE_PASSWORD"] = cls.site_password
        if cls.token:
            env["BENCHMARK_TOKEN"] = cls.token
        patcher = patch.dict(os.environ, env)
        patcher.start()
        cls.addClassCleanup(patcher.stop)
        sys.modules.pop("meatcode_server", None)
        cls.server = importlib.import_module("meatcode_server")
        cls.addClassCleanup(sys.modules.pop, "meatcode_server", None)
        cls.httpd = cls.server.ThreadingHTTPServer(("127.0.0.1", 0), cls.server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.httpd.server_close)
        cls.addClassCleanup(cls.httpd.shutdown)
        cls.port = cls.httpd.server_address[1]

    def setUp(self):
        s = self.server
        self.llm, self.retrieved, self.logged, self.audited = FakeLLM(), [], [], []
        rows = [dict(id=101, title="Fixture A", year=2020, journal="J", abstract="ABSTRACT-MARKER", main_claim=None, doi=None,
                     url=None, fulltext_passages=[PASSAGE])]
        for obj, name, value in (
            (s, "client", self.llm),
            (s, "_retrieve_sources", lambda q, limit=6: (self.retrieved.append(q), (list(rows), False))[1]),
            (s, "_attach_claims", lambda r: r),
            (s, "_flag_on", lambda *a, **k: False),
            (s, "_accounts_on", lambda: True),                  # the accounts layer is ON, as on dev: with no person,
            (s, "_landing_on", lambda: True),                   # the sign-in gate and the billing choice must be passed by the token
        ):
            patcher = patch.object(obj, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(s.Handler, "_audit_graph_turn", lambda h, b, r: self.audited.append(b), create=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        import graph_oracle                                     # its engine and team log are replaced too: no graph, no database
        self.g, self.prompts = graph_oracle, []

        def dispatch(action, body, owner, reason):
            self.prompts.append(body)
            return {"answer": reason("A PROMPT built from the map."), "evidence": [], "map": {}}

        class Log:
            @staticmethod
            def record(*a, **k):
                self.logged.append((a, k))
        for name, value in (("dispatch", dispatch), ("source_label", lambda: "hosted_lightrag_graph"), ("kg_dev_log", Log)):
            patcher = patch.object(graph_oracle, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        bmk._COUNT.update(day=None, n=0)
        self.seen = []                                          # every reply, for the "the token never leaks" check
        self.addCleanup(self.assert_token_never_in_a_reply)

    def assert_token_never_in_a_reply(self):
        for text in self.seen:
            self.assertNotIn(TOKEN, text)

    def call(self, method, path, body=None, token=TOKEN, raw=None, headers=None, bodyless=False):
        """`bodyless`: a POST with an empty body. The gate answers 401 without reading the body (as it always has) and
        closes the socket, so a POST that carries a body can lose that 401 to a connection reset: refusal checks use
        an empty body to see the 401 reliably (and one test below covers the reset)."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        payload = "" if bodyless else (raw if raw is not None else (json.dumps(body) if body is not None else None))
        hdrs = {"Content-Type": "application/json"} if payload is not None else {}
        if token:
            hdrs["X-Benchmark-Token"] = token
        hdrs.update(headers or {})
        conn.request(method, path, payload, hdrs)
        status, resp_headers, text, events = read_reply(conn.getresponse())
        conn.close()
        self.seen.append(text + json.dumps(resp_headers))
        return status, resp_headers, text, events


class DisabledPathTests(ServerCase):
    """BENCHMARK_TOKEN unset: the header does nothing at all."""
    token = None

    def test_the_header_is_ignored(self):
        for method, path, body in (("POST", "/api/ask", bm_body()), ("POST", "/api/graph-oracle/ask", bm_body("graph")),
                                   ("GET", "/api/graph-oracle/status", None)):
            status, _, _, _ = self.call(method, path, body, token=TOKEN, bodyless=method == "POST")
            self.assertEqual(status, 401, path)
        self.assertEqual((self.llm.streams, self.llm.creates), ([], []))


class LocalServerTests(ServerCase):
    """The way the benchmark really runs: a server on the runner's own Mac, NO site password, the sign-in gate and the
    accounts layer on. The token must still be enough for both answer routes, and nothing else changes."""
    site_password = None

    def test_both_answer_routes_work_with_the_token_alone(self):
        status, _, _, events = self.call("POST", "/api/ask", bm_body())
        self.assertEqual(status, 200)
        self.assertEqual([n for n, _ in events][-2:], ["benchmark", "done"])
        status, _, text, _ = self.call("POST", "/api/graph-oracle/ask", bm_body("graph"))
        self.assertEqual(status, 200)
        self.assertIn("benchmark", json.loads(text))
        self.assertEqual((len(self.llm.streams), len(self.llm.creates)), (1, 1))      # one answer per route, on the shared client

    def test_without_the_token_the_sign_in_gate_still_answers(self):
        for path in ("/api/ask", "/api/graph-oracle/ask"):
            for token in (None, "wrong-" + TOKEN):
                status, _, text, _ = self.call("POST", path, token=token, bodyless=True)
                self.assertEqual(status, 401, path)
                self.assertEqual(json.loads(text)["error"], "sign_in_required")
        self.assertEqual((self.llm.streams, self.llm.creates, self.retrieved), ([], [], []))


class ProductionTests(ServerCase):
    """The token is set but the environment is prod: still nothing."""
    app_env = "prod"

    def test_production_never_honours_the_token(self):
        for method, path, body in (("POST", "/api/ask", bm_body()), ("POST", "/api/graph-oracle/ask", bm_body("graph")),
                                   ("GET", "/api/graph-oracle/status", None)):
            status, _, _, _ = self.call(method, path, body, bodyless=method == "POST")
            self.assertEqual(status, 401, path)
        self.assertEqual((self.llm.streams, self.llm.creates), ([], []))


class ClassicRouteTests(ServerCase):
    def ask(self, body=None, **kw):
        return self.call("POST", "/api/ask", bm_body() if body is None else body, **kw)

    def test_the_billing_choice_never_goes_looking_for_a_person(self):
        """Belt and braces: today `_basic_ok` already sends a benchmark request to the shared client; this holds the line
        even if that ever changes (the branch that asks a person to sign in or to connect their own Claude is forced)."""
        handler = object.__new__(self.server.Handler)                # a bare handler: any look at headers or a session fails
        handler.__dict__["_bm_memo"] = True
        with patch.object(self.server, "SITE_PASSWORD", "x"), patch.object(self.server.Handler, "_basic_ok", lambda h: False):
            self.assertIs(handler._resolve_llm(), self.llm)

    def test_the_hook_never_raises_on_a_bare_handler(self):
        bare = object.__new__(self.server.Handler)                   # no headers, command or path (as in older presentation tests)
        self.assertFalse(bare._benchmark_request())
        self.assertFalse(bare._benchmark_request())                  # and the answer is remembered

    def test_a_wrong_or_missing_token_gets_the_normal_401(self):
        for token in ("wrong-" + TOKEN, TOKEN[:-1], "", None):
            status, headers, _, _ = self.call("POST", "/api/ask", token=token, bodyless=True)
            self.assertEqual(status, 401)
            self.assertIn("Basic", headers.get("WWW-Authenticate", ""))
        self.assertEqual((self.llm.streams, self.llm.creates, self.retrieved), ([], [], []))

    def test_a_wrong_token_with_a_body_is_refused_even_if_the_connection_is_cut(self):
        """The gate does not read the body before it refuses, so a client may see the 401 or a reset: a runner must treat
        both as "refused". Either way nothing is asked of the model."""
        for _ in range(5):
            try:
                status = self.ask(token="wrong-" + TOKEN)[0]
            except ConnectionError:
                continue
            self.assertEqual(status, 401)
        self.assertEqual((self.llm.streams, self.llm.creates, self.retrieved), ([], [], []))

    def test_the_token_does_not_open_other_routes(self):
        for method, path in (("GET", "/api/experts"), ("POST", "/api/oracle/uploads"), ("GET", "/api/oracle-ab/status"),
                             ("POST", "/api/graph-oracle/feedback")):
            status, _, _, _ = self.call(method, path, bodyless=method == "POST")
            self.assertEqual(status, 401, path)

    def test_an_answer_with_the_report(self):
        status, _, text, events = self.ask()
        self.assertEqual(status, 200)
        names = [n for n, _ in events]
        self.assertEqual(names[-2:], ["benchmark", "done"])                           # the report comes just before `done`
        self.assertIn("sources", names)
        self.assertNotIn("consensus", names)                                         # decision D30
        self.assertEqual(self.llm.creates, [])                                       # ...so no second model call at all
        self.assertEqual("".join(d for n, d in events if n == "chunk"), "An answer about thiols [101].")
        self.assertEqual(len(self.llm.streams), 1)
        call = self.llm.streams[0]
        self.assertIn(PERSONA, call["system"])                                       # the persona reaches the answer prompt...
        self.assertEqual(call["messages"], [{"role": "user", "content": QUESTION}])  # ...beside the question, never inside it
        self.assertEqual(self.retrieved, [QUESTION])                                 # ...and never reaches retrieval
        report = json.loads(dict(events)["benchmark"])
        self.assertEqual((report["schema"], report["cell"], report["run_id"], report["commit"]),
                         (1, "classic-full", "run-1", "0123456789ab"))
        self.assertEqual(report["calls"][0]["model"], "claude-sonnet-5-5")
        self.assertEqual((report["calls"][0]["input_tokens"], report["calls"][0]["output_tokens"]), (11, 22))
        self.assertEqual(report["calls"][0]["requested_model"], call["model"])
        self.assertEqual(report["calls"][0]["max_tokens"], call["max_tokens"])
        self.assertEqual(report["sources"], [{"id": 101, "passage_sha256": [bmk.sha256_text(PASSAGE)], "passages": [PASSAGE],
                                               "pdf_access": None, "pdf_license": None}])
        self.assertEqual((report["grounded"], report["used_fallback"], report["consensus"]), (True, False, False))
        self.assertEqual(report["echo"]["history_turns"], 0)
        self.assertEqual(report["echo"]["system_extra_sha256"], bmk.sha256_text(PERSONA))
        self.assertIn("first_chunk_s", report["timings"])
        self.assertNotIn(PERSONA, json.dumps(report))                                # a report holds hashes, not the persona
        self.assertEqual(json.dumps(report).count(PASSAGE), 1)                       # the excerpt appears once: under sources[].passages

    def test_no_persona_means_the_normal_prompt(self):
        body = bm_body()
        del body["benchmark"]["system_extra"]
        self.assertEqual(self.ask(body)[0], 200)
        self.assertNotIn("PERSONA-MARKER", self.llm.streams[0]["system"])

    def test_consensus_only_when_the_envelope_asks_for_it(self):
        status, _, _, events = self.ask(bm_body(consensus=True))
        self.assertEqual(status, 200)
        names = [n for n, _ in events]
        self.assertIn("consensus", names)
        self.assertEqual(len(self.llm.creates), 1)
        self.assertEqual(json.loads(dict(events)["benchmark"])["consensus"], True)

    def test_the_narrow_envelope_is_enforced_before_any_model_call(self):
        refused = [
            dict(bm_body(), history=[{"role": "user", "content": "x"}]),
            dict(bm_body(), guided=True),
            dict(bm_body(), _files=[{"name": "a"}]),
            bm_body(cell="graph"),
            bm_body(cell="unknown"),
            bm_body(run_id="no spaces allowed"),
            {"question": QUESTION},
        ]
        for body in refused:
            status, _, text, _ = self.ask(body)
            self.assertEqual(status, 400, repr(body)[:80])
            self.assertIn("error", json.loads(text))
        self.assertEqual((self.llm.streams, self.llm.creates, self.retrieved), ([], [], []))

    MANIFEST = dict(corpus_id="classic-partial", ids=[11, 12, 13], included=3, excluded=2, manifest_sha256="ab" * 32)

    def partial_ask(self, manifest=None, **kw):
        """Ask the partial-corpus cell with the paper list and the pool retrieval replaced by recorders."""
        manifest = self.MANIFEST if manifest is None else manifest
        pooled = []
        rows = [dict(id=11, title="Fixture list paper", year=2021, journal="J", abstract="ABSTRACT-MARKER", main_claim=None, doi=None,
                     url=None, fulltext_passages=[PASSAGE])]

        def retrieve_in(question, ids, limit=6):
            pooled.append((question, list(ids)))
            return list(rows), True
        with patch.object(bmk, "load_manifest", lambda pg_rows, corpus_id="classic-partial": dict(manifest)), \
                patch.object(self.server, "_retrieve_sources_in", retrieve_in):
            return self.ask(bm_body("classic-partial"), **kw), pooled

    def test_the_partial_corpus_cell_answers_from_the_paper_list(self):
        (status, _, text, events), pooled = self.partial_ask()
        self.assertEqual(status, 200)                                                # no longer the 501 of the first build
        self.assertEqual(pooled, [(QUESTION, [11, 12, 13])])                         # the pool is the list, with the question as asked
        self.assertEqual(self.retrieved, [])                                         # the ordinary relevance pool is never touched
        self.assertEqual(len(self.llm.streams), 1)
        report = json.loads(dict(events)["benchmark"])
        self.assertEqual(report["cell"], "classic-partial")
        self.assertEqual(report["corpus"], dict(corpus_id="classic-partial", papers=3, excluded_papers=2, manifest_sha256="ab" * 32,
                                                rule="listed papers only; term-coverage gate over the list; no relevance_llm cut"))
        self.assertEqual(report["sources"], [{"id": 11, "passage_sha256": [bmk.sha256_text(PASSAGE)], "passages": [PASSAGE],
                                               "pdf_access": None, "pdf_license": None}])
        self.assertTrue(report["used_fallback"])
        self.assertNotIn(PERSONA, json.dumps(pooled))                                # the persona never reaches retrieval here either
        self.assertNotIn("13", json.dumps(report["corpus"]).replace("manifest_sha256", ""))   # a report names counts and a hash, not ids

    def test_the_partial_corpus_cell_refuses_when_no_list_is_loaded(self):
        def missing(pg_rows, corpus_id="classic-partial"):
            raise bmk.ManifestError("The paper list of the partial-corpus cell is not loaded.")
        with patch.object(bmk, "load_manifest", missing):
            status, _, text, _ = self.ask(bm_body("classic-partial"))
        self.assertEqual(status, 503)                                                # not a 501, and never another pool
        self.assertIn("not loaded", json.loads(text)["error"])
        self.assertEqual((self.llm.streams, self.retrieved), ([], []))

    def test_the_full_cell_never_reads_the_list(self):
        def boom(*a, **k):
            raise AssertionError("classic-full must not look at the paper list")
        with patch.object(bmk, "load_manifest", boom), patch.object(self.server, "_retrieve_sources_in", boom):
            status, _, _, events = self.ask()
        self.assertEqual(status, 200)
        self.assertEqual(self.retrieved, [QUESTION])
        report = json.loads(dict(events)["benchmark"])
        self.assertEqual(report["corpus"]["corpus_id"], "classic-full")
        self.assertIn("relevance_llm", report["corpus"]["rule"])

    def test_the_daily_cap(self):
        with patch.dict(os.environ, {"BENCHMARK_DAILY_CAP": "1"}):
            self.assertEqual(self.ask()[0], 200)
            status, _, _, _ = self.ask()
        self.assertEqual(status, 429)
        self.assertEqual(len(self.llm.streams), 1)

    def test_the_answer_settings_of_the_server_are_what_the_report_says(self):
        with patch.object(self.server, "ORACLE_ANSWER_MODEL", "claude-sonnet-5-5"), \
                patch.object(self.server, "ORACLE_ANSWER_MAX_TOKENS", 12000), \
                patch.object(self.server, "ORACLE_ANSWER_KW", {"output_config": {"effort": "high"}}):
            _, _, _, events = self.ask()
        report = json.loads(dict(events)["benchmark"])
        self.assertEqual(report["settings"], dict(model="claude-sonnet-5-5", max_tokens=12000, effort="high"))
        self.assertEqual(self.llm.streams[0]["output_config"], {"effort": "high"})

    def test_preflight_routes(self):
        for path in ("/api/version", "/api/health", "/api/graph-oracle/status"):    # the first two are open to everyone anyway
            self.assertNotEqual(self.call("GET", path)[0], 401, path)
        status, _, text, _ = self.call("GET", "/api/graph-oracle/status")
        self.assertIn(status, (200, 503))                                           # the graph engine's own answer, not the gate's
        self.assertEqual(self.call("GET", "/api/graph-oracle/status", token=None)[0], 401)   # the one gated route needs the token


class GraphRouteTests(ServerCase):
    def ask(self, body=None, **kw):
        return self.call("POST", "/api/graph-oracle/ask", bm_body("graph") if body is None else body, **kw)

    def test_a_wrong_token_gets_the_normal_401(self):
        for token in ("wrong-" + TOKEN, None):
            self.assertEqual(self.call("POST", "/api/graph-oracle/ask", token=token, bodyless=True)[0], 401)
        self.assertEqual((self.llm.creates, self.prompts), ([], []))

    def test_an_answer_with_the_report_and_no_trace(self):
        status, _, text, _ = self.ask()
        self.assertEqual(status, 200)
        out = json.loads(text)
        self.assertEqual(out["answer"], "A graph answer.")
        self.assertEqual(len(self.llm.creates), 1)
        call = self.llm.creates[0]
        self.assertEqual(call["system"], PERSONA)                                    # the persona: the answer prompt only
        self.assertEqual(call["messages"], [{"role": "user", "content": "A PROMPT built from the map."}])
        self.assertNotIn("benchmark", self.prompts[0])                               # the engine never sees the envelope
        self.assertNotIn(PERSONA, json.dumps(self.prompts))
        report = out["benchmark"]
        self.assertEqual((report["schema"], report["cell"], report["run_id"]), (1, "graph", "run-1"))
        self.assertEqual(report["calls"][0]["kind"], "graph-model")
        self.assertEqual((report["calls"][0]["input_tokens"], report["calls"][0]["output_tokens"]), (5, 6))
        self.assertEqual(report["calls"][0]["model"], call["model"])
        self.assertEqual(report["graph_source"], "hosted_lightrag_graph")
        self.assertEqual(report["echo"]["system_extra_sha256"], bmk.sha256_text(PERSONA))
        self.assertEqual((self.logged, self.audited), ([], []))                      # private: no team log, no activity log

    def test_without_a_persona_there_is_no_system_argument(self):
        body = bm_body("graph")
        del body["benchmark"]["system_extra"]
        self.assertEqual(self.ask(body)[0], 200)
        self.assertNotIn("system", self.llm.creates[0])

    def test_the_persona_fits_through_the_size_limit(self):
        big = "P" * 19000                                                              # the normal cap is 16384 bytes in all
        body = bm_body("graph", system_extra=big)
        self.assertEqual(self.ask(body)[0], 200)
        self.assertEqual(self.llm.creates[0]["system"], big)

    def test_the_narrow_envelope_is_enforced_here_too(self):
        refused = [dict(bm_body("graph"), history=[{"role": "user", "content": "x"}]), dict(bm_body("graph"), _files=["a"]),
                   bm_body("classic-full"), bm_body("graph", consensus="no"), {"question": QUESTION}]
        for body in refused:
            status, _, text, _ = self.ask(body)
            self.assertEqual(status, 400, repr(body)[:80])
        self.assertEqual((self.llm.creates, self.prompts), ([], []))

    def test_the_daily_cap(self):
        with patch.dict(os.environ, {"BENCHMARK_DAILY_CAP": "1"}):
            self.assertEqual(self.ask()[0], 200)
            self.assertEqual(self.ask()[0], 429)
        self.assertEqual(len(self.llm.creates), 1)

    def test_a_person_without_the_token_still_has_the_old_behaviour(self):
        """The hooks are inert for everyone else: staging_record still logs a normal question, the audit hook still runs."""
        class Plain:                                                                 # a handler with no benchmark hook at all
            headers = {"X-KG-Session": "s" * 40}
        self.g.staging_record(Plain(), "ask", {"question": "q"}, 0.0, result={"answer": "a"})
        self.assertEqual(len(self.logged), 1)

        class Signed(Plain):
            _benchmark_request = staticmethod(lambda: False)
        self.g.staging_record(Signed(), "ask", {"question": "q"}, 0.0, result={"answer": "a"})
        self.assertEqual(len(self.logged), 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
