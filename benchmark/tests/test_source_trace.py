# Last updated: 2026-12-22 21:50 UTC · Claude (Sonnet 5.5, advisory) · NEW (D104): tests of the retrieved-sources trace: the Google redirect resolver (one request to Google's host, no publisher fetch), the OpenAI merge of searches, the sheet column
"""Run:  /usr/local/bin/python3 benchmark/tests/test_source_trace.py   (from anywhere). No network except loopback servers the tests start themselves."""
import http.server
import json
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import answer_record, google_adapter as ga, openai_adapter as oa, sheet_sync
from benchmark.answer_record import Source
from benchmark.fakes import FakeGoogleSheetsServer, fake_service_account

REDIRECT = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/"


class _Hits:
    def __init__(self):
        self.paths: list[str] = []


def _serve(handler_cls):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    t.start()
    return srv


def _stop(srv):
    srv.shutdown()
    srv.server_close()


class ResolverTests(unittest.TestCase):
    """resolve_redirect_once against a loopback 'Google redirect host' and a loopback 'publisher' that must never be contacted."""

    def setUp(self):
        self.publisher_hits = _Hits()
        ph = self.publisher_hits

        class Publisher(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                ph.paths.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.publisher = _serve(Publisher)
        self.addCleanup(_stop, self.publisher)
        self.page = "http://localhost:%d/the-real-page" % self.publisher.server_address[1]       # a different host name from the redirect host (127.0.0.1)
        self.google_hits = _Hits()
        gh, page = self.google_hits, self.page

        class Redirector(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                gh.paths.append(self.path)
                if self.path.startswith("/to-page"):
                    self.send_response(302)
                    self.send_header("Location", page)
                elif self.path.startswith("/to-another-redirect"):
                    self.send_response(302)
                    self.send_header("Location", "http://127.0.0.1:%d/next" % self.server.server_address[1])
                elif self.path.startswith("/relative"):
                    self.send_response(302)
                    self.send_header("Location", "/just/a/path")
                elif self.path.startswith("/script"):
                    self.send_response(302)
                    self.send_header("Location", "javascript:alert(1)")
                else:
                    self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.redirector = _serve(Redirector)
        self.addCleanup(lambda: _stop(self.redirector) if self.redirector is not None else None)
        self.base = "http://127.0.0.1:%d" % self.redirector.server_address[1]

    def resolve(self, path):
        return ga.resolve_redirect_once(self.base + path, timeout=3.0, host="127.0.0.1")

    def test_one_request_to_the_redirect_host_reads_the_location_and_the_publisher_is_never_contacted(self):
        self.assertEqual(self.resolve("/to-page"), self.page)
        self.assertEqual(self.google_hits.paths, ["/to-page"])                                   # exactly one request
        self.assertEqual(self.publisher_hits.paths, [])                                          # nothing fetched from the publisher

    def test_a_reply_without_a_location_a_relative_one_a_script_one_and_another_redirect_are_not_resolved(self):
        for path in ("/no-location", "/relative", "/script", "/to-another-redirect"):
            self.assertIsNone(self.resolve(path), path)
        self.assertEqual(self.publisher_hits.paths, [])

    def test_a_url_that_is_not_on_the_redirect_host_is_never_requested(self):
        self.assertIsNone(ga.resolve_redirect_once(self.base + "/to-page", timeout=3.0))         # the default host is Google's: a loopback url is refused unasked
        self.assertIsNone(ga.resolve_redirect_once("https://example.org/page", timeout=3.0))
        self.assertIsNone(ga.resolve_redirect_once("not a url", timeout=3.0))
        self.assertEqual(self.google_hits.paths, [])

    def test_a_dead_host_gives_none_and_not_an_exception(self):
        port = self.redirector.server_address[1]
        _stop(self.redirector)
        self.redirector = None
        self.assertIsNone(ga.resolve_redirect_once("http://127.0.0.1:%d/to-page" % port, timeout=1.0, host="127.0.0.1"))

    def test_is_redirect_url_looks_at_the_host_not_at_a_substring(self):
        self.assertTrue(ga.is_redirect_url(REDIRECT + "AbC"))
        self.assertFalse(ga.is_redirect_url("https://evil.example/?x=vertexaisearch.cloud.google.com"))
        self.assertFalse(ga.is_redirect_url("https://vertexaisearch.cloud.google.com.evil.example/x"))
        self.assertFalse(ga.is_redirect_url(""))


class ResolveSourcesTests(unittest.TestCase):
    def sources(self):
        return [Source(url=REDIRECT + "a", title="a.org", cited=True), Source(url="https://plain.org/p", title="plain", cited=True),
                Source(url=REDIRECT + "b", title="b.org", cited=True), Source(url=REDIRECT + "c", title="c.org", cited=True),
                Source(url=REDIRECT + "d", title="d.org", cited=True)]

    def test_only_redirect_links_are_tried_and_a_failure_leaves_the_source_unresolved(self):
        calls: list[str] = []

        def resolver(url):
            calls.append(url)
            if url.endswith("b"):
                raise RuntimeError("boom")
            if url.endswith("c"):
                return None
            if url.endswith("d"):
                return "javascript:x"
            return "https://real.org/a"

        srcs = self.sources()
        self.assertEqual(ga.resolve_sources(srcs, resolver), (1, 4))
        self.assertEqual(sorted(calls), sorted(s.url for s in srcs if s.url.startswith(REDIRECT)))
        self.assertEqual([s.resolved_url for s in srcs], ["https://real.org/a", None, None, None, None])
        self.assertEqual(ga.resolve_sources([Source(url="https://plain.org/p")], resolver), (0, 0))

    def test_a_resolver_that_returns_another_google_redirect_does_not_count(self):
        srcs = [Source(url=REDIRECT + "a")]
        self.assertEqual(ga.resolve_sources(srcs, lambda u: REDIRECT + "again"), (0, 1))
        self.assertIsNone(srcs[0].resolved_url)


def google_resp(n_cited=3):
    anns = [{"type": "url_citation", "url": REDIRECT + "id%d" % i, "title": "site%d.org" % i, "start_index": 0, "end_index": 6} for i in range(n_cited)]
    return {"model": "gemini-4-carbon", "status": "completed",
            "steps": [{"type": "google_search_call", "id": "s1", "arguments": {"queries": ["first query", "second query"]}}, {"type": "google_search_result"},
                      {"type": "model_output", "content": [{"type": "text", "text": "Answer text here.", "annotations": anns}]}],
            "usage": {"total_input_tokens": 10, "total_output_tokens": 5}}


class GoogleRecordTests(unittest.TestCase):
    def tmp(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        return d

    def record(self, resolver):
        cell = ga.GoogleCell(model="gemini-4-carbon", level="low")
        return ga.build_record(cell, "r1", "q1", google_resp(), started_at="t", latency_s=1.0, attempts=1, trace_id="tr", resolver=resolver)

    def test_with_a_resolver_the_record_keeps_the_redirect_and_the_real_link_and_says_how_many_resolved(self):
        rec = self.record(lambda u: "https://real.org/" + u[-3:] if u.endswith(("id0", "id1")) else None)
        self.assertEqual([(s.url, s.resolved_url) for s in rec.sources],
                         [(REDIRECT + "id0", "https://real.org/id0"), (REDIRECT + "id1", "https://real.org/id1"), (REDIRECT + "id2", None)])
        self.assertTrue(any("2 of 3 resolved" in n and "nothing was fetched from the publisher" in n for n in rec.notes), rec.notes)
        self.assertEqual([s.domain for s in rec.sources], ["vertexaisearch.cloud.google.com"] * 3)            # scoring still sees what it saw before
        self.assertEqual(rec.to_json()["sources"][0]["resolved_url"], "https://real.org/id0")

    def test_without_a_resolver_nothing_changes(self):
        rec = self.record(None)
        self.assertEqual([s.resolved_url for s in rec.sources], [None, None, None])
        self.assertFalse(any("resolved" in n for n in rec.notes))

    def test_the_adapter_resolves_only_against_the_real_google_api_unless_told(self):
        d = self.tmp()
        cell = ga.GoogleCell(model="gemini-4-carbon", level="low")
        real = ga.GoogleAdapter(ga.make_client("k-not-used"), cell, d)
        self.assertIs(real._resolver, ga.resolve_redirect_once)
        from benchmark.vendor_http import VendorHTTP
        loop = ga.GoogleAdapter(VendorHTTP("http://127.0.0.1:1", ga.HOST, {}), cell, d)
        self.assertIsNone(loop._resolver)                                                                  # a loopback client never reaches the network
        self.assertIsNone(ga.GoogleAdapter(ga.make_client("k-not-used"), cell, d, resolver=False)._resolver)
        stub = lambda u: None
        self.assertIs(ga.GoogleAdapter(VendorHTTP("http://127.0.0.1:1", ga.HOST, {}), cell, d, resolver=stub)._resolver, stub)


class OpenAIMergeTests(unittest.TestCase):
    def test_a_page_that_several_searches_return_is_one_source_with_every_search(self):
        resp = {"output": [
            {"type": "web_search_call", "id": "w0", "status": "completed", "action": {"type": "open_page", "url": "https://o.org/5"}},
            {"type": "web_search_call", "id": "w1", "status": "completed", "action": {"type": "search", "queries": ["one", "one b"],
                                                                                    "sources": [{"url": "https://x.org/1", "title": ""}, {"url": "https://y.org/2", "title": "Y"}]}},
            {"type": "web_search_call", "id": "w2", "status": "completed", "action": {"type": "search", "queries": ["two"],
                                                                                    "sources": [{"url": "https://x.org/1", "title": "X later"}, {"url": "https://z.org/3", "title": ""},
                                                                                              {"url": "https://o.org/5", "title": ""}]}},
            {"type": "web_search_call", "id": "w3", "status": "completed", "action": {"type": "open_page", "url": "https://q.org/4"}},
            {"type": "web_search_call", "id": "w4", "status": "completed", "action": {"type": "open_page", "url": "https://z.org/3"}},
            {"type": "message", "content": [{"type": "output_text", "text": "Done.", "annotations": []}]}],
            "usage": {"input_tokens": 1, "output_tokens": 1}}
        parsed = oa.parse_response(resp)
        by = {s.url: s for s in parsed["sources"]}
        self.assertEqual(list(by), ["https://o.org/5", "https://x.org/1", "https://y.org/2", "https://z.org/3", "https://q.org/4"])        # no repeats, vendor order
        self.assertEqual((by["https://o.org/5"].query_index, by["https://o.org/5"].query_indices), (2, [2]))       # opened first, then returned by a search: that search is recorded
        self.assertEqual(by["https://x.org/1"].query_indices, [0, 2])                       # search 0 holds two queries (0 and 1); the second search starts at query index 2
        self.assertEqual(by["https://x.org/1"].query_index, 0)                              # stays the first
        self.assertEqual(by["https://x.org/1"].title, "X later")                            # a later search supplied the title the first lacked
        self.assertEqual(by["https://z.org/3"].searches(), [2])                             # opened later by the model: no new search number
        self.assertEqual((by["https://q.org/4"].query_index, by["https://q.org/4"].query_indices), (None, []))         # only opened, never returned by a search


def row_for(rec):
    return dict(zip(sheet_sync.ANSWER_HEADER, sheet_sync.answer_row(rec, lane="L", question="Q?", at="t", qtype="x")))


def rec_with(sources, **kw):
    rec = {"cell_id": "models:v:m:low", "arm": "models", "vendor": "anthropic", "question_id": "q1", "repetition": 1, "status": "ok", "answer_text": "A [1].",
           "sources": sources, "queries": [{"query": "first"}, {"query": "second"}], "usage": {}, "cost_usd": {}}
    rec.update(kw)
    return rec


class SheetColumnTests(unittest.TestCase):
    COL = "sources retrieved (name | link)"

    def text(self, rec):
        return row_for(rec)[self.COL]

    def test_the_column_is_the_last_one_and_every_row_has_the_header_width(self):
        self.assertEqual(sheet_sync.ANSWER_HEADER[-1], self.COL)
        self.assertEqual(len(sheet_sync.answer_row(rec_with([]))), len(sheet_sync.ANSWER_HEADER))

    def test_one_line_per_distinct_source_with_number_name_link_searches_and_cited_or_retrieved_only(self):
        rec = rec_with([{"url": "https://a.org/1", "title": "Paper A", "domain": "a.org", "query_index": 0, "cited": True},
                        {"url": "https://b.org/2", "title": "", "domain": "b.org", "query_index": 1, "cited": False},
                        {"url": "https://c.org/3", "title": "", "domain": "", "doi": "10.1/xyz", "cited": False}])
        self.assertEqual(self.text(rec).split("\n"), [
            "[1] Paper A | https://a.org/1 | found by search q1 | cited",
            "[2] b.org | https://b.org/2 | found by search q2 | retrieved only",
            "[3] 10.1/xyz | https://c.org/3 | search not recorded | retrieved only"])                  # title, else domain, else DOI

    def test_a_page_listed_twice_or_returned_by_several_searches_is_one_line_with_every_number_and_search(self):
        rec = rec_with([{"url": "https://a.org/1", "title": "A", "query_index": 0, "cited": False},
                        {"url": "https://b.org/2", "title": "B", "query_index": 0, "cited": False},
                        {"url": "https://a.org/1", "title": "A", "query_index": 1, "cited": True}])             # Anthropic: the same page returned by two searches
        self.assertEqual(self.text(rec).split("\n"), ["[1, 3] A | https://a.org/1 | found by search q1, q2 | cited", "[2] B | https://b.org/2 | found by search q1 | retrieved only"])
        first_cited = rec_with([{"url": "https://a.org/1", "title": "A", "query_index": 0, "cited": True}, {"url": "https://a.org/1", "title": "A", "query_index": 1, "cited": False}])
        self.assertTrue(self.text(first_cited).endswith("| cited"))                                          # cited in either listing = cited
        rec2 = rec_with([{"url": "https://a.org/1", "title": "", "domain": "a.org", "query_index": 0, "query_indices": [0, 1]}])                # OpenAI: one source, two searches
        self.assertEqual(self.text(rec2), "[1] a.org | https://a.org/1 | found by search q1, q2 | retrieved only")

    def test_the_numbers_are_the_ones_of_the_judges_view_for_a_meatcode_answer(self):
        rec = rec_with([{"url": "https://c.org/1", "title": "Paper", "cited": True}, {"url": "https://c.org/2", "title": "Other"}], arm="meatcode", vendor="meatcode",
                       settings={"source_ids_in_order": [101, 205]})
        self.assertEqual(self.text(rec).split("\n"), ["[101] Paper | https://c.org/1 | search not recorded | cited", "[205] Other | https://c.org/2 | search not recorded | retrieved only"])

    def test_a_google_answer_says_google_lists_cited_pages_only_and_shows_the_real_link_or_says_it_is_not_resolved(self):
        rec = rec_with([{"url": REDIRECT + "id0", "resolved_url": "https://real.org/page", "title": "real.org", "cited": True},
                        {"url": REDIRECT + "id1", "title": "other.org", "cited": True}], vendor="google")
        lines = self.text(rec).split("\n")
        self.assertEqual(lines[0], "(Google lists cited pages only)")
        self.assertEqual(lines[1], "[1] real.org | https://real.org/page | search not recorded | cited")
        self.assertEqual(lines[2], "[2] other.org | redirect not resolved (recorded: %sid1) | search not recorded | cited" % REDIRECT)
        self.assertEqual(self.text(rec_with([], vendor="google")), "none retrieved; Google lists cited pages only")

    def test_empty_cells_say_why_in_words(self):
        self.assertEqual(self.text(rec_with([], arm=answer_record.CALIBRATION_ARM, vendor="deepinfra")), "no retrieval tool (answered from the model alone)")
        self.assertEqual(self.text(rec_with([], zero_search=True)), "none retrieved (the model ran no search)")
        self.assertEqual(self.text(rec_with([])), "none retrieved")

    def test_no_id_key_or_address_of_a_sheet_is_in_the_text_and_a_source_without_a_link_says_so(self):
        text = self.text(rec_with([{"url": "", "title": "Offline source", "cited": False}]))
        self.assertEqual(text, "[1] Offline source | no link recorded | search not recorded | retrieved only")


class SheetWideningTests(unittest.TestCase):
    def test_a_tab_written_before_this_column_gets_the_new_header_cell_and_keeps_every_row(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        key, pub = fake_service_account(d)
        srv = FakeGoogleSheetsServer(public_key=pub)
        srv.__enter__()
        self.addCleanup(lambda: srv.__exit__(None, None, None))
        env = {sheet_sync.ENV_ID: srv.sheet_id, sheet_sync.ENV_KEY_FILE: str(key), sheet_sync.ENV_API_BASE: srv.url, sheet_sync.ENV_TOKEN_URL: srv.token_url}
        cfg = sheet_sync.config_from_env(env)
        c = sheet_sync.SheetClient(cfg, sheet_sync.ServiceAccountAuth(cfg), sleep=lambda s: None)
        old = sheet_sync.ANSWER_HEADER[:-1]
        c.ensure_tab("r-answers", old)
        c.append("r-answers", [["row"] + [""] * (len(old) - 1)])
        c.ensure_tab("r-answers", sheet_sync.ANSWER_HEADER)
        self.assertEqual(srv.tabs["r-answers"][0], sheet_sync.ANSWER_HEADER)
        self.assertEqual(len(srv.tabs["r-answers"]), 2)
        self.assertEqual(srv.tabs["r-answers"][1][0], "row")


if __name__ == "__main__":
    unittest.main()
