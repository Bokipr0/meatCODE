# Last updated: 2026-12-22 22:55 UTC · Claude (Sonnet 5.5, advisory) · D105/D104: the test3 results tab (4 tests), references tab to the judge sheet only, the new last answers column · earlier 2026-12-22 16:30 UTC · Claude (Sonnet 5.5, advisory) · D103: ThreeSheets (route by kind, states, config, the score stage, sync, checks, use-judge-sheet); the route test follows the new signature · earlier 2026-12-21 22:12 UTC · Claude (Sonnet 5.5, advisory) · D86: tests for the results-sheet routing (two tabs only) · earlier 2026-12-21 18:21 UTC · Claude (Sonnet 5.5, advisory) · D81: tests of the second sheet for the score stage · earlier 2026-12-21 14:48 UTC · Claude (Sonnet 5.5, advisory) · D74: the scores-stage tab lists include the parameters and by-cell tabs · earlier 2026-12-21 14:02 UTC · Claude (Sonnet 5.5, advisory 2) · D69: dry-pilot question texts have at least three distinct longer words (the condenser filter needs three kept terms) · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · D60 notes rows tests · earlier 2026-12-21 09:23 UTC · Claude (Sonnet 5.5, advisory) · D62: expectations for the new columns, tabs and sorted rebuild · earlier 2026-12-21 08:35 UTC · Claude (Sonnet 5.5, advisory 2) · D59: new columns, header widening, lanes total (137 tests) · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: CUT OFF flag and lane board tests (131 tests) · earlier 2026-12-20 20:33 UTC · Claude (Sonnet 5.5, advisory 2) · 2 tests of the smoke test's --sheet switch (129 tests) · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: JudgeComparisonTab (127 tests) · earlier 2026-12-20 16:22 UTC · Claude (Sonnet 5.5, advisory 2) · test: a key downloaded just before the setup window opened is found · earlier 2026-12-20 15:58 UTC · Claude (Sonnet 5.5, advisory 2) · tests of the guided setup (key finding, install, keys-file edit, clipboard, full flow on the fakes) · earlier 2026-12-20 15:49 UTC · Claude (Sonnet 5.5, advisory 2) · test: a later session of the same run replaces the lane rows and adds to the answers · earlier 2026-12-20 15:45 UTC · Claude (Sonnet 5.5, advisory 2) · test: an OAuth-client file is named as the wrong credential · earlier 2026-12-20 15:40 UTC · Claude (Sonnet 5.5, advisory 2) · D47(b): tests of the scores tab (rows, sync, push step, command line, full_run score wiring) · earlier 2026-12-20 15:11 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D46): tests of the live Google Sheet (sign-in, client, rows, pusher, sync, connect check, run_pilot wiring) against the loopback fake
"""Run:  /usr/local/bin/python3 benchmark/tests/test_sheet_sync.py   (from anywhere). Needs the system's `openssl` (it signs the sign-in request)."""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import answer_store, build_package, connect, run_pilot, sheet_sync
from benchmark.fakes import FakeGoogleSheetsServer, fake_service_account

HAVE_OPENSSL = shutil.which("openssl") is not None
SECRET_HEADER = re.compile(rb"-----BEGIN " + rb"[A-Z ]*PRIVATE KEY")             # the pattern of the auto-commit's refusal, built in two pieces


def rec(i=1, **kw):
    r = {"run_id": "r1", "cell_id": "models:anthropic:claude-sonnet-5-5:low", "arm": "models", "question_id": "q%d" % i, "repetition": 1,
         "trace_id": "t%d" % i, "started_at": "2026-12-20T15:00:%02d+00:00" % i, "status": "ok", "latency_s": 12.34,
         "answer_text": "Body of answer %d.\n\nMODEL NOTE\nI am fairly sure." % i, "queries": [{"query": "thiols in beef"}, {"query": "heme and flavour"}],
         "sources": [{"url": "https://example.org/a", "title": "Paper A", "cited": True}, {"url": "https://example.org/b", "title": "Paper B", "cited": False}],
         "search_count_logged": 2, "search_count_billed": 2, "usage": {"input_tokens": 1000, "output_tokens": 500},
         "cost_usd": {"total": 0.0753}, "leak_flags": [], "notes": [], "errors": [], "raw_paths": ["/secret/place/raw1.json"]}
    r.update(kw)
    return r


@unittest.skipUnless(HAVE_OPENSSL, "openssl is needed to sign the sign-in request")
class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keydir = Path(tempfile.mkdtemp())
        cls.key, cls.pub = fake_service_account(cls.keydir)
        cls.key2, cls.pub2 = fake_service_account(Path(tempfile.mkdtemp()))        # a second key pair: a signature the server does not know

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.keydir, ignore_errors=True)

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))
        self.said: list[str] = []

    def server(self, **kw):
        srv = FakeGoogleSheetsServer(public_key=kw.pop("public_key", self.pub), **kw)
        srv.__enter__()
        self.addCleanup(lambda: srv.__exit__(None, None, None))
        return srv

    def env(self, srv, key=None):
        return {sheet_sync.ENV_ID: srv.sheet_id, sheet_sync.ENV_KEY_FILE: str(key or self.key), sheet_sync.ENV_API_BASE: srv.url,
                sheet_sync.ENV_TOKEN_URL: srv.token_url}

    def client(self, srv, attempts=5, sleeps=None, now=None):
        cfg = sheet_sync.config_from_env(self.env(srv))
        auth = sheet_sync.ServiceAccountAuth(cfg, **({"now": now} if now else {}))
        return sheet_sync.SheetClient(cfg, auth, sleep=(sleeps.append if sleeps is not None else (lambda s: None)), attempts=attempts)

    def pusher(self, srv, plan=None, questions=None, interval=0.05, max_failures=5, client=None, run_dir=None):
        p = sheet_sync.SheetPusher(client or self.client(srv, attempts=2), "r1", run_dir or self.d / "run", mode="live", questions=questions,
                                   lane_plan=plan if plan is not None else {"laneA": [1, 2, 3, 4], "laneB": [1, 2]}, interval=interval,
                                   max_failures=max_failures, say=self.said.append)
        return p


class Config(Base):
    def test_no_id_means_no_sheet(self):
        self.assertIsNone(sheet_sync.config_from_env({}))
        self.assertIsNone(sheet_sync.config_from_env({sheet_sync.ENV_ID: "   "}))

    def test_the_whole_address_is_accepted(self):
        sid = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abc"
        self.assertEqual(sheet_sync.parse_sheet_id("https://docs.google.com/spreadsheets/d/%s/edit#gid=0" % sid), sid)
        self.assertEqual(sheet_sync.parse_sheet_id(sid), sid)

    def test_a_nonsense_id_is_refused_in_words(self):
        for bad in ("short", "has spaces in it and more", "a/b/c/d/e/f/g/h"):
            with self.assertRaises(sheet_sync.SheetError) as cm:
                sheet_sync.parse_sheet_id(bad)
            self.assertEqual(cm.exception.kind, "config")

    def test_a_missing_key_file_names_the_variable_not_the_path(self):
        env = {sheet_sync.ENV_ID: "x" * 30, sheet_sync.ENV_KEY_FILE: str(self.d / "nowhere" / "k.json")}
        with self.assertRaises(sheet_sync.SheetError) as cm:
            sheet_sync.config_from_env(env)
        self.assertIn(sheet_sync.ENV_KEY_FILE, cm.exception.message)
        self.assertNotIn("nowhere", cm.exception.message)

    def test_a_file_that_is_not_a_service_account_key_is_refused(self):
        for text in ("not json", json.dumps({"client_email": "a@b"}), json.dumps({"type": "authorized_user", "client_email": "a@b.c", "private_key": "x"})):
            f = self.d / "k.json"
            f.write_text(text)
            cfg = sheet_sync.SheetConfig("x" * 30, f)
            with self.assertRaises(sheet_sync.SheetError) as cm:
                sheet_sync.ServiceAccountAuth(cfg)
            self.assertEqual(cm.exception.kind, "config")
            self.assertNotIn("OAuth", cm.exception.message)                       # only the OAuth-client file gets the special explanation

    def test_an_oauth_client_file_is_named_as_the_wrong_credential_and_never_echoed(self):
        for top in ("web", "installed"):
            f = self.d / "client_secret_x.json"
            f.write_text(json.dumps({top: {"client_id": "dummy-id.apps.googleusercontent.com", "project_id": "dummy-project", "client_secret": "dummy-secret-value"}}))
            with self.assertRaises(sheet_sync.SheetError) as cm:
                sheet_sync.ServiceAccountAuth(sheet_sync.SheetConfig("x" * 30, f))
            self.assertEqual(cm.exception.kind, "config")
            self.assertIn("OAuth client", cm.exception.message)
            self.assertIn("SERVICE ACCOUNT", cm.exception.message)
            for bad in ("dummy-secret-value", "dummy-id", "dummy-project", str(f)):
                self.assertNotIn(bad, cm.exception.message)

    def test_credentials_go_only_to_googles_hosts_or_loopback(self):
        srv = self.server()
        cfg = sheet_sync.config_from_env(self.env(srv))
        for api, tok in (("https://evil.example.com", cfg.token_url), ("http://example.com", cfg.token_url)):
            with self.assertRaises(sheet_sync.SheetError):
                sheet_sync.SheetClient(sheet_sync.SheetConfig(cfg.sheet_id, cfg.key_file, api, cfg.token_url), sheet_sync.ServiceAccountAuth(cfg))
        for tok in ("https://evil.example.com/token", "http://example.com/token"):
            with self.assertRaises(sheet_sync.SheetError):
                sheet_sync.ServiceAccountAuth(sheet_sync.SheetConfig(cfg.sheet_id, cfg.key_file, cfg.api_base, tok))
        sheet_sync.ServiceAccountAuth(sheet_sync.SheetConfig(cfg.sheet_id, cfg.key_file, cfg.api_base, "https://oauth2.googleapis.com/token"))

    def test_repr_hides_the_id_and_the_path(self):
        srv = self.server()
        cfg = sheet_sync.config_from_env(self.env(srv))
        auth = sheet_sync.ServiceAccountAuth(cfg)
        for obj in (cfg, auth):
            self.assertNotIn(srv.sheet_id, repr(obj))
            self.assertNotIn(str(self.key), repr(obj))
            self.assertNotIn("iam.gserviceaccount", repr(obj))


class SignIn(Base):
    def test_the_request_is_signed_and_the_server_verifies_the_signature(self):
        srv = self.server()
        self.assertTrue(self.client(srv).check().endswith("tab(s)"))
        self.assertEqual(srv.tokens_issued, 1)

    def test_a_signature_from_another_key_is_refused(self):
        srv = self.server(public_key=self.pub2)
        with self.assertRaises(sheet_sync.SheetError) as cm:
            self.client(srv).check()
        self.assertEqual(cm.exception.kind, "bad_key")
        self.assertEqual(srv.calls("sheet"), 0)                         # no sheet call was made without a token

    def test_a_refusing_sign_in_is_a_bad_key_and_the_key_text_is_not_in_the_message(self):
        srv = self.server(mode="bad_key")
        with self.assertRaises(sheet_sync.SheetError) as cm:
            self.client(srv).check()
        pem = json.loads(self.key.read_text())["private_key"]
        self.assertEqual(cm.exception.kind, "bad_key")
        self.assertNotIn(pem.splitlines()[1][:30], cm.exception.message)

    def test_the_token_is_kept_until_shortly_before_it_ends(self):
        srv = self.server()
        clock = [1000.0]
        c = self.client(srv, now=lambda: clock[0])
        c.tabs(); c.tabs(); c.tabs()
        self.assertEqual(srv.tokens_issued, 1)
        clock[0] += 3600 - 60                                            # inside the last two minutes: a new one
        c.tabs()
        self.assertEqual(srv.tokens_issued, 2)

    def test_a_revoked_token_is_replaced_once_and_the_call_goes_through(self):
        srv = self.server()
        c = self.client(srv)
        c.tabs()
        srv.reject_tokens_below = 2
        c.tabs()
        self.assertEqual(srv.tokens_issued, 2)

    def test_a_signing_failure_is_a_bad_key_in_words(self):
        with mock.patch.object(sheet_sync.subprocess, "run", return_value=mock.Mock(returncode=1, stdout=b"", stderr=b"boom")):
            with self.assertRaises(sheet_sync.SheetError) as cm:
                sheet_sync.sign_rs256("pem text", b"data")
        self.assertEqual(cm.exception.kind, "bad_key")

    def test_the_temporary_key_file_is_removed_and_private(self):
        seen = {}

        def fake_run(cmd, **kw):
            path = cmd[-1]
            seen["mode"] = oct(os.stat(path).st_mode & 0o777)
            seen["path"] = path
            return mock.Mock(returncode=0, stdout=b"sig", stderr=b"")
        with mock.patch.object(sheet_sync.subprocess, "run", side_effect=fake_run):
            sheet_sync.sign_rs256("pem text", b"data")
        self.assertEqual(seen["mode"], "0o600")
        self.assertFalse(os.path.exists(seen["path"]))


class Client(Base):
    def test_a_new_tab_gets_a_bold_frozen_header_once(self):
        srv = self.server()
        c = self.client(srv)
        self.assertTrue(c.ensure_tab("t-answers", sheet_sync.ANSWER_HEADER))
        self.assertEqual(srv.tabs["t-answers"], [sheet_sync.ANSWER_HEADER])
        self.assertEqual(srv.formats, 2)
        before = srv.calls("write")
        self.assertFalse(c.ensure_tab("t-answers", sheet_sync.ANSWER_HEADER))
        self.assertEqual(srv.calls("write"), before)                     # the header is not written again, nothing is clobbered

    def test_an_older_tab_with_a_shorter_header_gets_the_new_header_cells_and_its_rows_stay(self):              # D59
        srv = self.server()
        c = self.client(srv)
        old = ["a", "b", "c"]
        c.ensure_tab("t-old", old)
        c.append("t-old", [["1", "2", "3"], ["4", "5", "6"]])
        self.assertFalse(c.ensure_tab("t-old", old + ["d", "e"]))                       # not created: it existed
        self.assertEqual(srv.tabs["t-old"], [["a", "b", "c", "d", "e"], ["1", "2", "3"], ["4", "5", "6"]])   # header widened, data rows untouched
        writes = srv.calls("write")
        self.assertFalse(c.ensure_tab("t-old", old + ["d", "e"]))
        self.assertEqual(srv.calls("write"), writes)                                    # nothing to widen the second time

    def test_a_tab_whose_header_is_not_the_old_prefix_is_never_overwritten(self):
        srv = self.server()
        c = self.client(srv)
        c.ensure_tab("t-mine", ["x", "y"])
        c.append("t-mine", [["1", "2"]])
        before = srv.calls("write")
        c.ensure_tab("t-mine", ["a", "b", "c"])
        self.assertEqual(srv.tabs["t-mine"], [["x", "y"], ["1", "2"]])
        self.assertEqual(srv.calls("write"), before)
        c.ensure_tab("t-same", ["a", "b"])
        before = srv.calls("write")
        c.ensure_tab("t-same", ["a"])                                                   # a LONGER tab header than the wanted one: left alone
        self.assertEqual((srv.tabs["t-same"], srv.calls("write")), ([["a", "b"]], before))

    def test_the_answers_tab_of_an_earlier_run_is_widened_by_the_real_header_pair(self):
        srv = self.server()
        c = self.client(srv)
        c.ensure_tab("r-answers", Rows.OLD_HEADER)
        c.append("r-answers", [["row"] + [""] * 18])
        c.ensure_tab("r-answers", sheet_sync.ANSWER_HEADER)
        self.assertEqual(srv.tabs["r-answers"][0], sheet_sync.ANSWER_HEADER)
        self.assertEqual(len(srv.tabs["r-answers"]), 2)

    def test_values_are_sent_raw_so_an_answer_starting_with_an_equals_sign_stays_text(self):
        srv = self.server()
        c = self.client(srv)
        c.ensure_tab("t", ["a"])
        c.append("t", [["=SUM(1,2)"], ["+1"]])                           # the fake answers 400 unless valueInputOption=RAW and INSERT_ROWS
        self.assertEqual(srv.tabs["t"][1:], [["=SUM(1,2)"], ["+1"]])

    def test_a_tab_name_with_a_quote_and_spaces_works(self):
        srv = self.server()
        c = self.client(srv)
        c.ensure_tab("o'brien run", ["a"])
        c.append("o'brien run", [["x"]])
        self.assertEqual(srv.tabs["o'brien run"], [["a"], ["x"]])

    def test_a_rate_limit_is_waited_out_and_retried(self):
        srv = self.server(mode="rate_limit_once")
        sleeps = []
        self.assertTrue(self.client(srv, sleeps=sleeps).check())
        self.assertEqual(srv.calls("sheet"), 2)
        self.assertEqual(len(sleeps), 1)

    def test_a_server_error_is_given_up_after_the_tries_with_growing_waits(self):
        srv = self.server(mode="server_error")
        sleeps = []
        with self.assertRaises(sheet_sync.SheetError) as cm:
            self.client(srv, attempts=4, sleeps=sleeps).check()
        self.assertEqual((cm.exception.kind, srv.calls("sheet")), ("server", 4))
        self.assertEqual(sleeps, sorted(sleeps))
        self.assertGreater(sleeps[-1], sleeps[0])

    def test_no_access_says_whom_to_share_with_and_never_the_sheet_id(self):
        srv = self.server(mode="forbidden")
        with self.assertRaises(sheet_sync.SheetError) as cm:
            self.client(srv).check()
        self.assertEqual(cm.exception.kind, "forbidden")
        self.assertIn("bench@fake-project.iam.gserviceaccount.com", cm.exception.message)
        self.assertNotIn(srv.sheet_id, cm.exception.message)
        self.assertEqual(srv.calls("sheet"), 1)                          # a refusal is not retried

    def test_an_unknown_sheet_is_not_found(self):
        srv = self.server(mode="not_found")
        with self.assertRaises(sheet_sync.SheetError) as cm:
            self.client(srv).check()
        self.assertEqual(cm.exception.kind, "not_found")

    def test_unreachable_is_a_network_error_after_the_tries(self):
        srv = self.server()
        c = self.client(srv, attempts=2)
        srv.__exit__(None, None, None)
        with self.assertRaises(sheet_sync.SheetError) as cm:
            c.check()
        self.assertEqual(cm.exception.kind, "network")

    def test_clear_keeps_the_header(self):
        srv = self.server()
        c = self.client(srv)
        c.ensure_tab("t", ["h"])
        c.append("t", [["1"], ["2"]])
        c.clear_below_header("t")
        self.assertEqual(srv.tabs["t"], [["h"]])

    def test_error_text_is_scrubbed_of_the_id_and_the_key_path(self):
        srv = self.server()
        c = self.client(srv)
        text = c._scrub("failed for %s using %s with Bearer abcdefghijklmnop" % (srv.sheet_id, self.key))
        for bad in (srv.sheet_id, str(self.key), "abcdefghijklmnop"):
            self.assertNotIn(bad, text)


class Rows(unittest.TestCase):
    def test_the_columns_of_an_answer_row(self):
        row = sheet_sync.answer_row(rec(3), lane="laneA", question="What makes beef smell meaty?", at="2026-12-20T15:00:09+00:00")
        h = dict(zip(sheet_sync.ANSWER_HEADER, row))
        self.assertEqual(len(row), len(sheet_sync.ANSWER_HEADER))
        self.assertEqual((h["lane"], h["question id"], h["rep"], h["status"], h["trace id"]), ("laneA", "q3", 1, "ok", "t3"))
        self.assertEqual(h["question"], "What makes beef smell meaty?")
        self.assertEqual(h["answer"], "Body of answer 3.")                 # the model's own note is cut off ...
        self.assertEqual(h["model's note"], "I am fairly sure.")           # ... and has a column of its own
        self.assertEqual(h["sources"], 2)
        self.assertEqual(h["source list (* = cited)"], "[1] * Paper A: https://example.org/a\n[2] Paper B: https://example.org/b")      # D62: numbered like the judge's view
        self.assertEqual(h["search queries"], "thiols in beef\nheme and flavour")
        self.assertEqual((h["searches logged / billed"], h["seconds"], h["cost USD"], h["tokens in"], h["tokens out"]), ("2 / 2", 12.3, 0.0753, 1000, 500))

    OLD_HEADER = ["delivered (UTC)", "lane", "cell", "question id", "rep", "status", "question", "answer", "model's note", "sources",
                  "source list (* = cited)", "search queries", "searches logged / billed", "seconds", "cost USD", "tokens in", "tokens out",
                  "flags", "trace id"]

    def test_the_new_columns_are_appended_at_the_right_end_and_fit_the_grid_of_a_new_tab(self):                       # D59
        self.assertEqual(sheet_sync.ANSWER_HEADER[:len(self.OLD_HEADER)], self.OLD_HEADER)                           # the 19 old columns did not move
        self.assertEqual(sheet_sync.ANSWER_HEADER[len(self.OLD_HEADER):len(self.OLD_HEADER) + 5],
                         ["thinking tokens", "cached tokens read", "tool version", "citations", "prompt hash (first 12)"])
        self.assertEqual(sheet_sync.ANSWER_HEADER[len(self.OLD_HEADER) + 5:],                                         # D62: eleven more, again at the right end; D104: one more
                         ["question type", "answer as the judge reads it ([n] markers)", "markers", "sources cited ([n])", "model returned", "stop reason",
                          "zero searches", "re-asks", "settings", "answer words", "note words", "sources retrieved (name | link)"])
        base = sheet_sync.answer_row(rec(3))
        self.assertEqual(len(base), len(sheet_sync.ANSWER_HEADER))
        self.assertEqual(base[:len(self.OLD_HEADER)], sheet_sync.answer_row(rec(3))[:len(self.OLD_HEADER)])

    def test_the_new_cells_show_thinking_and_cached_tokens_the_tool_version_the_citations_and_the_prompt_hash(self):      # D59
        r = rec(3)
        r.update({"schema_version": 3, "usage": {"input_tokens": 1000, "output_tokens": 500, "thought_tokens": 8786, "cache_read_input_tokens": 0},
                  "tool_version": "web_search_20250305", "citation_count": 4, "prompt_sha256": "ab" * 32})
        h = dict(zip(sheet_sync.ANSWER_HEADER, sheet_sync.answer_row(r)))
        self.assertEqual((h["thinking tokens"], h["cached tokens read"], h["tool version"], h["citations"], h["prompt hash (first 12)"]),
                         (8786, 0, "web_search_20250305", 4, "ab" * 6))
        self.assertEqual((h["tokens in"], h["tokens out"]), (1000, 500))                                             # nothing was folded into the old columns
        old = dict(zip(sheet_sync.ANSWER_HEADER, sheet_sync.answer_row(rec(4))))
        self.assertEqual((old["thinking tokens"], old["cached tokens read"], old["tool version"], old["prompt hash (first 12)"]), ("", "", "", ""))   # blank: not reported
        self.assertEqual(old["citations"], len(rec(4).get("citations") or []))                                       # a schema 2 line: counted from the list

    def test_a_cut_off_answer_carries_a_flag_with_the_number_of_asks(self):                      # D56
        row = dict(zip(sheet_sync.ANSWER_HEADER, sheet_sync.answer_row(rec(1, status="truncated", asks=2))))
        self.assertEqual(row["status"], "truncated")
        self.assertIn("CUT OFF at the output cap (asked 2 time(s))", row["flags"])
        self.assertNotIn("CUT OFF", dict(zip(sheet_sync.ANSWER_HEADER, sheet_sync.answer_row(rec(2))))["flags"])

    def test_flags_collect_leaks_notes_and_errors(self):
        row = dict(zip(sheet_sync.ANSWER_HEADER, sheet_sync.answer_row(rec(1, leak_flags=["repo url"], notes=["no billed counter"], errors=["timeout"]))))
        self.assertEqual(row["flags"], "LEAK repo url; no billed counter; ERROR timeout")

    def test_a_missing_billed_count_shows_a_question_mark(self):
        row = dict(zip(sheet_sync.ANSWER_HEADER, sheet_sync.answer_row(rec(1, search_count_billed=None))))
        self.assertEqual(row["searches logged / billed"], "2 / ?")

    def test_a_long_text_is_cut_below_the_sheets_limit_and_says_so(self):
        row = dict(zip(sheet_sync.ANSWER_HEADER, sheet_sync.answer_row(rec(1, answer_text="x" * 80_000), question="q" * 60_000)))
        for col in ("answer", "question"):
            self.assertLessEqual(len(row[col]), sheet_sync.CELL_LIMIT)
            self.assertTrue(row[col].endswith(sheet_sync.CUT_MARK))
        short = dict(zip(sheet_sync.ANSWER_HEADER, sheet_sync.answer_row(rec(1, answer_text="y" * sheet_sync.CELL_LIMIT))))
        self.assertEqual(len(short["answer"]), sheet_sync.CELL_LIMIT)       # exactly at the limit is not cut
        self.assertFalse(short["answer"].endswith(sheet_sync.CUT_MARK))

    def test_nothing_private_to_the_run_is_in_a_row(self):
        text = json.dumps(sheet_sync.answer_row(rec(1, settings={"persona": "PERSONA TEXT"}, system_text="SHARED PROMPT")))
        for bad in ("/secret/place", "PERSONA TEXT", "SHARED PROMPT"):
            self.assertNotIn(bad, text)

    def test_row_keys_tell_two_lines_of_one_answer_apart(self):
        self.assertNotEqual(sheet_sync.row_key(rec(1)), sheet_sync.row_key(rec(1, started_at="2026-12-20T16:00:00+00:00")))
        self.assertEqual(sheet_sync.row_key(rec(1)), sheet_sync.row_key(rec(1)))

    def test_chunks_follow_the_size_limit_and_keep_the_order(self):
        items = [("k%d" % i, ["x" * 400]) for i in range(10)]
        chunks = sheet_sync.chunks_by_size(items, limit=1000)
        self.assertGreater(len(chunks), 3)
        self.assertEqual([k for ch in chunks for k, _ in ch], [k for k, _ in items])
        self.assertTrue(all(chunks))
        self.assertEqual(len(sheet_sync.chunks_by_size(items, limit=10 ** 9)), 1)
        self.assertEqual(sheet_sync.chunks_by_size([]), [])


class Board(unittest.TestCase):
    def test_counts_cost_left_and_total(self):
        b = sheet_sync.LaneBoard("r1", "live", {"A": [1] * 4, "B": [1] * 2})
        b.note("A", "ok", 10.0, 0.5, "t1")
        b.note("A", "failed", 20.0, 0.0, "t2")
        b.note("B", "refusal", 30.0, 0.25, "t3")
        rows = {r[0]: r for r in b.rows("now")[1:] if r and r[0] in ("A", "B", "total")}
        self.assertEqual(rows["A"][1:7], [4, 1, 1, 2, 15.0, 0.5])
        self.assertEqual(rows["B"][1:5], [2, 1, 0, 1])                    # a refusal is an answer
        self.assertEqual(rows["total"][1:7], [6, 2, 1, 3, 20.0, 0.75])
        self.assertEqual(rows["A"][8], "running")

    def test_the_total_row_has_a_state_and_only_the_spacer_and_footer_rows_have_none(self):                 # D59 (BM-folder audit: blanks in the state column)
        b = sheet_sync.LaneBoard("r1", "live", {"A": [1] * 2, "B": [1] * 1})
        rows = b.rows("now")
        self.assertEqual([r[-1] for r in rows[1:3]], ["waiting", "waiting"])
        self.assertEqual(next(r for r in rows if r and r[0] == "total")[8], "waiting")
        b.note("A", "ok", 1.0, 0.1, "t1")
        self.assertEqual(next(r for r in b.rows("now") if r and r[0] == "total")[8], "running")
        b.note("A", "ok", 1.0, 0.1, "t2")
        b.note("B", "ok", 1.0, 0.1, "t3")
        b.finish({"lanes": {"A": {}, "B": {}}})
        rows = b.rows("now")
        self.assertEqual(next(r for r in rows if r and r[0] == "total")[8], "done")
        blanks = [r for r in rows[1:] if len(r) < 9 or r[8] == ""]
        self.assertEqual(len(blanks), 2)                                                              # the empty spacer row and the `run ... updated` footer: by design
        b.lanes["B"]["state"] = "stopped (breaker)"
        self.assertEqual(next(r for r in b.rows("now") if r and r[0] == "total")[8], "stopped or mixed")

    def test_run_level_notes_are_footer_rows_after_the_run_row(self):                           # D60
        b = sheet_sync.LaneBoard("r1", "live", {"A": [1]}, notes=["Gemini Carbon high not run in run 1 (D60)", "  "])
        rows = b.rows("now")
        self.assertEqual(rows[-2][0], "run")
        self.assertEqual(rows[-1], ["note", "Gemini Carbon high not run in run 1 (D60)"])           # a blank note is dropped
        self.assertEqual([r[0] for r in rows if r and r[0] == "note"], ["note"])
        self.assertEqual(sheet_sync.LaneBoard("r1", "live", {"A": [1]}).rows("now")[-1][0], "run")  # no notes: the footer is as before
        self.assertEqual(sheet_sync.LaneBoard("r1", "live", {"A": [1]}, None).notes, [])

    def test_a_cut_off_answer_counts_as_done_after_its_second_try_and_as_open_before(self):    # D56
        b = sheet_sync.LaneBoard("r1", "live", {"A": [1] * 2})
        b.note("A", "truncated", 1.0, 0.0, "t1")                                                # the first ask: cut off, its re-ask is still to come
        row = {r[0]: r for r in b.rows("now")[1:] if r}["A"]
        self.assertEqual(row[1:5], [2, 0, 1, 1])
        b.note("A", "truncated", 1.0, 0.0, "t2", pass_no=2)                                     # cut off again: it counts as the answer
        row = {r[0]: r for r in b.rows("now")[1:] if r}["A"]
        self.assertEqual(row[1:5], [2, 1, 0, 1])

    def test_a_second_try_replaces_the_first_failure(self):
        b = sheet_sync.LaneBoard("r1", "live", {"A": [1] * 2})
        b.note("A", "failed", 1.0, 0.0, "t1")
        b.note("A", "ok", 1.0, 0.1, "t2", pass_no=2)
        row = [r for r in b.rows("now") if r and r[0] == "A"][0]
        self.assertEqual(row[2:4], [1, 0])

    def test_final_states(self):
        b = sheet_sync.LaneBoard("r1", "live", {"A": [1], "B": [1], "C": [1]})
        b.finish({"lanes": {"A": {"tripped": False, "skipped": 0}, "B": {"tripped": True, "skipped": 1}, "C": {"tripped": False, "skipped": 0}},
                  "interrupted": False, "budget_stopped": False})
        states = {r[0]: r[8] for r in b.rows("now")[1:4]}
        self.assertEqual(states, {"A": "done", "B": "stopped (breaker)", "C": "done"})
        b.finish({"lanes": {"A": {"tripped": False, "skipped": 1}}, "interrupted": True, "budget_stopped": False})
        self.assertEqual([r for r in b.rows("now") if r and r[0] == "A"][0][8], "interrupted")

    def test_the_run_line_and_empty_rows_are_valid(self):
        rows = sheet_sync.LaneBoard("r1", "dry", {"A": [1]}).rows("2026-12-20T15:00:00+00:00")
        self.assertEqual(rows[-1], ["run", "r1", "mode", "dry", "updated (UTC)", "2026-12-20T15:00:00+00:00"])
        self.assertEqual(rows[-2], [])


class Pusher(Base):
    def test_rows_and_lane_counts_arrive_in_order_and_close_flushes_at_once(self):
        srv = self.server()
        p = self.pusher(srv, interval=30.0, questions={"q1": "Question one?"})
        self.assertTrue(p.start())
        for i in (1, 2, 3):
            p.add_answer(rec(i), lane="laneA", wall_s=10.0)
        t0 = time.monotonic()
        info = p.close({"lanes": {"laneA": {"tripped": False, "skipped": 0}, "laneB": {"tripped": False, "skipped": 0}}, "interrupted": False,
                        "budget_stopped": False})
        self.assertLess(time.monotonic() - t0, 5.0)                       # not the 30 s interval
        tab = srv.tabs["r1-answers"]
        self.assertEqual([r[3] for r in tab[1:]], ["q1", "q2", "q3"])
        self.assertEqual(tab[1][6], "Question one?")
        lanes = {r[0]: r for r in srv.tabs["r1-lanes"] if r}
        self.assertEqual(lanes["laneA"][2], 3)
        self.assertEqual(lanes["laneA"][8], "done")
        self.assertEqual((info["rows_pushed"], info["rows_pending"], info["stopped"]), (3, 0, ""))

    def test_rows_that_arrive_together_go_out_in_one_call(self):
        srv = self.server()
        p = self.pusher(srv, interval=0.4)
        p.start()
        for i in range(1, 7):
            p.add_answer(rec(i), lane="laneA")
        p.close()
        self.assertEqual(len(srv.tabs["r1-answers"]) - 1, 6)
        self.assertLessEqual(srv.calls("append"), 2)

    def test_adding_never_waits_for_the_sheet(self):
        srv = self.server()
        gate = threading.Event()

        class Blocked(sheet_sync.SheetClient):
            def append(self, tab, rows):
                gate.wait(20)
                return super().append(tab, rows)
        cfg = sheet_sync.config_from_env(self.env(srv))
        p = self.pusher(srv, client=Blocked(cfg, sheet_sync.ServiceAccountAuth(cfg), sleep=lambda s: None), interval=0.05)
        p.start()
        t0 = time.monotonic()
        for i in range(1, 301):
            p.add_answer(rec(i % 9 + 1, trace_id="t%d" % i), lane="laneA")
        self.assertLess(time.monotonic() - t0, 1.0)
        gate.set()
        self.assertEqual(p.close()["rows_pushed"], 300)

    def test_nothing_that_goes_wrong_in_adding_reaches_the_caller(self):
        srv = self.server()
        p = self.pusher(srv)
        p.start()
        p.add_answer(None, lane="laneA")                                  # not even a dict
        p.add_answer(rec(1, cost_usd="not a dict"), lane="laneA")         # a record that cannot be turned into a row
        p.add_answer(rec(2), lane="laneA")
        info = p.close()
        self.assertGreaterEqual(info["build_errors"], 1)
        self.assertEqual([r[3] for r in srv.tabs["r1-answers"][1:]], ["q2"])  # the good row was not lost with the bad ones

    def test_a_failure_in_the_middle_stops_the_pushing_once_and_the_run_does_not_notice(self):
        srv = self.server()
        p = self.pusher(srv, max_failures=2)
        p.start()
        srv.mode = "server_error"
        for i in range(1, 6):
            p.add_answer(rec(i), lane="laneA")
            time.sleep(0.12)
        info = p.close()
        self.assertEqual(info["stopped"], "server")
        self.assertEqual(len([s for s in self.said if "LIVE SHEET STOPPED" in s]), 1)
        self.assertIn("answers.jsonl", self.said[0])
        self.assertGreater(info["dropped_after_stop"] + info["rows_pending"], 0)
        p.add_answer(rec(9), lane="laneA")                                # still harmless after the stop

    def test_a_refusal_stops_at_once_and_names_whom_to_share_with(self):
        srv = self.server()
        p = self.pusher(srv, max_failures=5)
        p.start()
        srv.mode = "forbidden"
        p.add_answer(rec(1), lane="laneA")
        for _ in range(60):                                               # a refusal cannot get better: it stops by itself, before anyone closes
            if p.stopped:
                break
            time.sleep(0.05)
        self.assertEqual(p.stopped, "forbidden")
        calls = srv.calls("sheet")
        p.add_answer(rec(2), lane="laneA")
        time.sleep(0.3)
        self.assertEqual(srv.calls("sheet"), calls)                       # nothing more is asked of Google
        info = p.close()
        self.assertEqual(info["stopped"], "forbidden")
        self.assertEqual(info["failed_calls"], 1)
        self.assertIn("bench@fake-project.iam.gserviceaccount.com", self.said[0])

    def test_a_sheet_that_cannot_start_is_reported_and_adding_is_harmless(self):
        srv = self.server(mode="forbidden")
        p = self.pusher(srv)
        self.assertFalse(p.start())
        self.assertEqual(p.stopped, "forbidden")
        p.add_answer(rec(1), lane="laneA")
        p.add_failure("laneA")
        self.assertEqual(p.close()["rows_pushed"], 0)

    def test_after_a_restart_rows_already_sent_are_not_sent_again(self):
        srv = self.server()
        p = self.pusher(srv)
        p.start()
        p.add_answer(rec(1), lane="laneA")
        p.close()
        p2 = self.pusher(srv)
        self.assertTrue(p2.start())
        p2.add_answer(rec(1), lane="laneA")                               # the same line again: skipped
        p2.add_answer(rec(1, status="failed", started_at="2026-12-20T15:30:00+00:00"), lane="laneA")   # a new line of the same answer: sent
        p2.add_answer(rec(2), lane="laneA")
        self.assertEqual(p2.close()["rows_pushed"], 2)
        self.assertEqual([r[3] for r in srv.tabs["r1-answers"][1:]], ["q1", "q1", "q2"])

    def test_another_sheet_does_not_inherit_the_state(self):
        srv, other = self.server(), self.server(sheet_id="another-sheet-id-0123456789abcdefAB")
        p = self.pusher(srv)
        p.start()
        p.add_answer(rec(1), lane="laneA")
        p.close()
        p2 = self.pusher(other)
        p2.start()
        p2.add_answer(rec(1), lane="laneA")
        self.assertEqual(p2.close()["rows_pushed"], 1)

    def test_the_state_file_holds_a_hash_and_row_keys_but_no_id_and_no_text(self):
        srv = self.server()
        p = self.pusher(srv)
        p.start()
        p.add_answer(rec(1, answer_text="DISTINCTIVE ANSWER BODY"), lane="laneA")
        p.close()
        text = (self.d / "run" / sheet_sync.STATE_FILE).read_text()
        self.assertNotIn(srv.sheet_id, text)
        self.assertNotIn("DISTINCTIVE", text)
        self.assertIn(sheet_sync.row_key(rec(1)), text)

    def test_the_lane_board_counts_failures_too(self):
        srv = self.server()
        p = self.pusher(srv)
        p.start()
        p.add_failure("laneA", 3.0)
        p.add_answer(rec(1, status="failed"), lane="laneA")
        p.close()
        row = [r for r in srv.tabs["r1-lanes"] if r and r[0] == "laneA"][0]
        self.assertEqual(row[2:4], [0, 2])

    def test_a_later_session_of_the_same_run_replaces_the_lane_rows_and_adds_to_the_answers(self):
        """The split run: the ten model cells now, the three MeatCODE cells later (another network). One run folder, one sheet, two sessions."""
        srv = self.server()
        run = self.d / "run"
        first = self.pusher(srv, plan={"laneA": [1, 2], "laneB": [1], "laneC": [1], "laneD": [1]}, run_dir=run)
        first.start()
        first.add_answer(rec(1), lane="laneA")
        first.add_answer(rec(2), lane="laneB")
        first.close({"lanes": {"laneA": {}, "laneB": {}, "laneC": {}, "laneD": {}}})
        self.assertEqual([r[0] for r in srv.tabs["r1-lanes"] if r], ["lane", "laneA", "laneB", "laneC", "laneD", "total", "run"])
        second = self.pusher(srv, plan={"oracle": [1, 2, 3]}, run_dir=run)
        second.start()
        second.add_answer(rec(3), lane="oracle")
        second.add_answer(rec(1), lane="oracle")                         # an answer of the first session that is asked again: not sent twice
        info = second.close({"lanes": {"oracle": {}}})
        self.assertEqual([r[0] for r in srv.tabs["r1-lanes"] if r], ["lane", "oracle", "total", "run"])      # nothing left over from session one
        self.assertEqual(len(srv.tabs["r1-lanes"]), 5)                   # header, oracle, total, blank, run
        self.assertEqual(sorted(r[3] for r in srv.tabs["r1-answers"][1:]), ["q1", "q2", "q3"])                # every answer of both sessions, once
        self.assertEqual(info["rows_pushed"], 1)


class Sync(Base):
    def make_run(self):
        store = answer_store.AnswerStore(self.d / "run")
        store.append(rec(1, status="failed", started_at="2026-12-20T15:00:01+00:00"))
        store.append(rec(2))
        store.append(rec(1, started_at="2026-12-20T15:00:05+00:00"))       # the same answer asked again and finished: this line wins
        store.append_lane_event({"trace_id": "t1", "lane": "laneA"})
        store.append_lane_event({"trace_id": "t2", "lane": "laneB"})
        return self.d / "run"

    def test_rebuilds_the_answers_tab_from_the_file_latest_line_per_answer(self):
        srv = self.server()
        run = self.make_run()
        done = sheet_sync.sync_run(self.client(srv), run, {"q1": "First?", "q2": "Second?"})
        self.assertEqual(done["rows"], 2)
        tab = srv.tabs["r1-answers"]
        self.assertEqual([(r[1], r[3], r[5], r[6]) for r in tab[1:]], [("laneA", "q1", "ok", "First?"), ("laneB", "q2", "ok", "Second?")])      # D62: sorted by question

    def test_running_it_twice_does_not_double_the_rows_and_a_live_pusher_then_skips_them(self):
        srv = self.server()
        run = self.make_run()
        c = self.client(srv)
        sheet_sync.sync_run(c, run)
        sheet_sync.sync_run(c, run)
        self.assertEqual(len(srv.tabs["r1-answers"]) - 1, 2)
        p = self.pusher(srv, run_dir=run)
        p.start()
        p.add_answer(rec(1, started_at="2026-12-20T15:00:05+00:00"), lane="laneA")
        self.assertEqual(p.close()["rows_pushed"], 0)

    def test_the_command_line_sync_and_check(self):
        srv = self.server()
        run = self.make_run()
        keys = self.d / "keys.env"
        keys.write_text("ANTHROPIC_API_KEY=not-a-real-key-value\n%s=%s\n%s=%s\n%s=%s\n%s=%s\n" % (
            sheet_sync.ENV_ID, srv.sheet_id, sheet_sync.ENV_KEY_FILE, self.key, sheet_sync.ENV_API_BASE, srv.url, sheet_sync.ENV_TOKEN_URL, srv.token_url))
        for argv, want in ((["check", "--keys-file", str(keys)], "pass"), (["sync", str(run), "--keys-file", str(keys)], "sent 2 row(s)")):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = sheet_sync.main(argv)
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertIn(want, buf.getvalue())
            for bad in (srv.sheet_id, str(self.key), "not-a-real-key-value"):
                self.assertNotIn(bad, buf.getvalue())

    def test_sync_without_a_sheet_configured_stops_in_words(self):
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=False), contextlib.redirect_stdout(buf):
            os.environ.pop(sheet_sync.ENV_ID, None)
            rc = sheet_sync.main(["sync", str(self.d)])
        self.assertEqual(rc, 2)
        self.assertIn(sheet_sync.ENV_ID, buf.getvalue())


class OpenAndCheck(Base):
    def open(self, mode, live, srv, env=None, run_dir=None):
        return sheet_sync.open_for_run(mode, live=live, run_id="r1", run_dir=run_dir or self.d / "run", questions={}, lane_plan={"A": [1]},
                                       say=self.said.append, env=env if env is not None else self.env(srv), sleep=lambda s: None, interval=0.05)

    def test_off_and_a_dry_auto_run_never_touch_the_sheet(self):
        srv = self.server()
        self.assertIsNone(self.open("off", True, srv))
        self.assertIsNone(self.open("auto", False, srv))
        self.assertEqual(srv.requests, [])                                # not even a sign-in

    def test_auto_without_a_configured_sheet_is_quietly_off_and_on_is_an_error(self):
        srv = self.server()
        self.assertIsNone(self.open("auto", True, srv, env={}))
        with self.assertRaises(sheet_sync.SheetError):
            self.open("on", False, srv, env={})

    def test_auto_live_starts_and_on_starts_in_a_dry_run_too(self):
        srv = self.server()
        for mode, live in (("auto", True), ("on", False)):
            p = self.open(mode, live, srv, run_dir=self.d / ("run-" + mode))
            self.assertIsNotNone(p)
            p.close()
        self.assertEqual(self.said, [])

    def test_auto_reports_a_broken_sheet_and_the_run_goes_on_on_stops(self):
        srv = self.server(mode="forbidden")
        p = self.open("auto", True, srv, run_dir=self.d / "a")           # the run goes on with a pusher that has stopped, and says so once
        self.assertEqual(p.stopped, "forbidden")
        self.assertEqual(len([s for s in self.said if "LIVE SHEET STOPPED" in s]), 1)
        p.add_answer(rec(1), lane="A")
        self.assertEqual(p.close()["rows_pushed"], 0)
        with self.assertRaises(sheet_sync.SheetError) as cm:
            self.open("on", True, srv, run_dir=self.d / "b")
        self.assertEqual(cm.exception.kind, "forbidden")

    def test_auto_with_a_broken_key_file_says_so_and_goes_on(self):
        srv = self.server()
        bad = self.d / "bad.json"
        bad.write_text("{}")
        self.assertIsNone(self.open("auto", True, srv, env=self.env(srv, key=bad)))
        self.assertIn("live sheet not used", self.said[-1])
        self.assertNotIn(str(bad), self.said[-1])

    def test_the_connect_check_levels(self):
        srv = self.server()
        self.assertEqual(sheet_sync.check({})[0], "warn")
        level, _, detail = sheet_sync.check(self.env(srv), sleep=lambda s: None)
        self.assertEqual(level, "pass")
        self.assertIn("bench@fake-project.iam.gserviceaccount.com", detail)
        self.assertEqual(srv.calls("write") + srv.calls("append"), 0)       # free: nothing was written
        for mode, why in (("forbidden", "share the sheet"), ("not_found", "no sheet with that id"), ("bad_key", "service-account key")):
            level, _, detail = sheet_sync.check(self.env(self.server(mode=mode)), sleep=lambda s: None)
            self.assertEqual(level, "FAIL")
            self.assertIn(why, detail)
        broken = self.d / "x.json"
        broken.write_text("nope")
        self.assertEqual(sheet_sync.check(self.env(srv, key=broken))[0], "FAIL")

    def test_the_connect_step_wraps_it_and_a_dry_run_does_not_test_it(self):
        srv = self.server()
        self.assertIsNone(connect.check_sheet(False, {}))                  # nothing configured, dry: nothing to say
        lc = connect.check_sheet(False, self.env(srv))
        self.assertEqual((lc.lane, lc.level), ("sheet:google", connect.PASS))
        self.assertEqual(srv.requests, [])
        self.assertEqual(connect.check_sheet(True, self.env(srv)).level, connect.PASS)
        self.assertEqual(connect.check_sheet(True, {}).level, connect.WARN)
        self.assertEqual(connect.check_sheet(True, self.env(self.server(mode="forbidden"))).level, connect.FAIL)


class WithRunPilot(Base):
    """run_pilot on the loopback fakes with the fake Google: the same answers, a row for each, a run record without the id."""

    def pilot(self, srv, *extra, env_extra=None, cells="sonnet-5-5:low,gpt-6.2-sol:low,oracle:classic-full", reps="2", out=None):
        out = out or self.d / "run"
        env = dict(self.env(srv), BENCHMARK_SHEET_INTERVAL="0.05", **(env_extra or {}))
        buf = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(run_pilot, "_SHEET_SLEEP", lambda s: None), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = run_pilot.main(["--out", str(out), "--run-id", "r1", "--cells", cells, "--repetitions", reps, "--max-answers", "500",
                                 "--no-langfuse", "--lanes", "auto", "--retry-cooldown", "0", *extra])
        return rc, buf.getvalue()

    def test_the_run_1_cells_put_the_d60_note_on_the_lanes_tab_and_other_cells_do_not(self):     # D60
        srv = self.server()
        rc, out = self.pilot(srv, "--sheet", "on", cells=run_pilot.RUN1_CELLS, reps="1")
        self.assertEqual(rc, 0, out)
        notes = [r for r in srv.tabs["r1-lanes"] if r and r[0] == "note"]
        self.assertEqual(notes, [["note", "Gemini Carbon high not run in run 1 (D60)"]])
        self.assertEqual({r[0] for r in srv.tabs["r1-lanes"] if r and r[0].startswith("google:")}, {"google:gemini-4-carbon:low", "google:gemini-4-hydrogen"})
        srv2 = self.server()
        rc, out = self.pilot(srv2, "--sheet", "on", out=self.d / "other")                          # three cells: not run 1, so no note
        self.assertEqual(rc, 0, out)
        self.assertEqual([r for r in srv2.tabs["r1-lanes"] if r and r[0] == "note"], [])

    def test_every_answer_becomes_a_row_and_the_lane_tab_ends_done(self):
        srv = self.server()
        rc, out = self.pilot(srv, "--sheet", "on")
        self.assertEqual(rc, 0, out)
        rows = answer_store.AnswerStore(self.d / "run").rows()
        self.assertEqual(len(rows), 12)
        tab = srv.tabs["r1-answers"]
        self.assertEqual(sorted(r[18] for r in tab[1:]), sorted(r["trace_id"] for r in rows))
        self.assertTrue(all(r[1] for r in tab[1:]))                        # every row names its lane
        lanes = {r[0]: r for r in srv.tabs["r1-lanes"] if r}
        self.assertEqual({lanes[n][8] for n in ("oracle", "openai:gpt-6.2-sol", "anthropic:claude-sonnet-5-5")}, {"done"})
        self.assertEqual(lanes["total"][2], 12)
        self.assertIn("live sheet: 12 row(s) sent", out)

    def test_the_dry_smoke_test_with_the_sheet_on_sends_its_answers_and_says_so_in_the_report(self):                 # Lior, 20 Dec: dry smoke test with the sheet on
        from benchmark import smoke
        srv = self.server()
        q = self.d / "q.jsonl"
        q.write_text(json.dumps({"id": "inv-x", "text": "a synthetic question", "class": "answerable"}) + "\n", encoding="utf-8")
        out = self.d / "smoke"
        env = dict(self.env(srv), BENCHMARK_SHEET_INTERVAL="0.05")
        buf = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(run_pilot, "_SHEET_SLEEP", lambda s: None), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = smoke.main(["--out", str(out), "--run-id", "bm-smoke-sheet", "--questions", str(q), "--question-id", "inv-x", "--only", "anthropic", "--sheet", "on"])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertGreaterEqual(len(srv.tabs["bm-smoke-sheet-answers"]), 3)                          # the header and a row for each of the two Anthropic answers
        report = json.loads((out / "smoke_report.json").read_text(encoding="utf-8"))
        checks = {c["name"]: c for c in report["stages"]["store"]["checks"]}
        self.assertEqual(checks["live sheet"]["level"], smoke.PASS)
        self.assertNotIn(srv.sheet_id, json.dumps(report) + (out / "run.json").read_text(encoding="utf-8"))

    def test_the_dry_smoke_test_without_the_switch_never_touches_the_sheet(self):
        from benchmark import smoke
        srv = self.server()
        q = self.d / "q.jsonl"
        q.write_text(json.dumps({"id": "inv-x", "text": "a synthetic question", "class": "answerable"}) + "\n", encoding="utf-8")
        buf = io.StringIO()
        with mock.patch.dict(os.environ, self.env(srv)), contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = smoke.main(["--out", str(self.d / "smoke2"), "--run-id", "bm-smoke-nosheet", "--questions", str(q), "--question-id", "inv-x", "--only", "anthropic"])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertNotIn("bm-smoke-nosheet-answers", srv.tabs)

    def test_the_run_record_has_counts_and_no_id_no_path_no_text(self):
        srv = self.server()
        self.pilot(srv, "--sheet", "on")
        raw = (self.d / "run" / "run.json").read_text(encoding="utf-8")
        s = json.loads(raw)["sessions"][-1]["sheet"]
        self.assertEqual((s["rows_pushed"], s["rows_pending"], s["stopped"]), (12, 0, ""))
        for bad in (srv.sheet_id, str(self.key), "iam.gserviceaccount"):
            self.assertNotIn(bad, raw)
        everything = "".join(p.read_text(encoding="utf-8", errors="replace") for p in (self.d / "run").glob("*") if p.is_file() and p.name != "answers.jsonl")
        self.assertNotIn(srv.sheet_id, everything)
        self.assertNotIn(str(self.key), everything)

    def test_a_dry_run_in_auto_never_writes_to_the_real_sheet(self):
        srv = self.server()
        rc, out = self.pilot(srv)
        self.assertEqual(rc, 0)
        self.assertEqual(srv.requests, [])
        self.assertNotIn("sheet", json.loads((self.d / "run" / "run.json").read_text())["sessions"][-1])

    def test_off_is_off_even_when_configured(self):
        srv = self.server()
        self.pilot(srv, "--sheet", "off")
        self.assertEqual(srv.requests, [])

    def test_on_without_a_sheet_stops_before_the_first_answer(self):
        srv = self.server()
        rc, out = self.pilot(srv, "--sheet", "on", env_extra={sheet_sync.ENV_ID: ""})
        self.assertEqual(rc, 2)
        self.assertIn("STOPPED before the first answer", out)
        self.assertEqual(answer_store.AnswerStore(self.d / "run").rows(), [])

    def test_on_with_a_refusing_sheet_stops_before_any_answer_is_paid_for(self):
        srv = self.server(mode="forbidden")
        rc, out = self.pilot(srv, "--sheet", "on")
        self.assertEqual(rc, 2)
        self.assertEqual(answer_store.AnswerStore(self.d / "run").rows(), [])
        self.assertIn("share the sheet", out)
        self.assertNotIn(srv.sheet_id, out)

    def test_a_sheet_that_breaks_during_the_run_costs_no_answer(self):
        class AppendFails(FakeGoogleSheetsServer):
            def _sheets(self, method, path, *a):
                if path.endswith(":append"):
                    return 500, {"error": {"message": "backend error"}}, {}
                return super()._sheets(method, path, *a)
        srv = AppendFails(public_key=self.pub)
        srv.__enter__()
        self.addCleanup(lambda: srv.__exit__(None, None, None))
        rc, out = self.pilot(srv, "--sheet", "on")
        self.assertEqual(rc, 0, out)
        self.assertEqual(len(answer_store.AnswerStore(self.d / "run").rows()), 12)       # every answer was written
        s = json.loads((self.d / "run" / "run.json").read_text())["sessions"][-1]["sheet"]
        self.assertEqual(s["stopped"], "server")
        self.assertIn("LIVE SHEET STOPPED", out)
        # ... and the file can refill the sheet afterwards
        working = self.server()
        sheet_sync.sync_run(self.client(working), self.d / "run")
        self.assertEqual(len(working.tabs["r1-answers"]) - 1, 12)

    def test_the_answers_are_the_same_with_and_without_the_sheet(self):
        srv = self.server()
        self.pilot(srv, "--sheet", "on", out=self.d / "with")
        self.pilot(srv, "--sheet", "off", out=self.d / "without")
        ids = lambda d: sorted(r["trace_id"] for r in answer_store.AnswerStore(self.d / d).rows())   # noqa: E731
        self.assertEqual(ids("with"), ids("without"))


def score_line(i=1, cell="c1", qid=None, rep=1, **kw):
    r = {"run_id": "r1", "trace_id": "t%d" % i, "cell": cell, "question_id": qid or "q%d" % i, "repetition": rep, "qtype": "AP",
         "scores": {"QN-S1": 66.6666, "QL-B1": None, "QN-B1": 100.0},
         "unscorable": {"QN-S2a": "needs source text, none given", "QN-B3": "no usable judge reply"},
         "recipe_status": {"QN-S1": "scored", "QL-B1": "na", "QN-B1": "scored", "QN-S2a": "unscorable", "QN-B3": "failed"},
         "notes": {"QN-S1": "The answer states two of the three points."}, "checks": {"judge_calls": 7}, "judge_cost_usd": 0.0123}
    r.update(kw)
    return r


def group_line(cell="c1", qid="q1", **kw):
    r = {"run_id": "r1", "cell": cell, "question_id": qid, "n_answers": 3, "status": "scored", "score": 50.0, "reason": "", "note": "Two of four conclusions recur.",
         "agreement": None, "judge_cost_usd": 0.002}
    r.update(kw)
    return r


class ScoreRows(unittest.TestCase):
    def test_one_row_per_answer_and_parameter_in_recipe_order_with_the_columns_of_the_header(self):
        items = sheet_sync.score_rows([score_line(1)], [])
        self.assertEqual([k for k, _ in items], ["t1|QN-S1", "t1|QL-B1", "t1|QN-B1", "t1|QN-S2a", "t1|QN-B3"])
        self.assertEqual(len(sheet_sync.SCORE_HEADER), 18)                    # D62: nine old columns and nine at the right end
        self.assertTrue(all(len(row) == len(sheet_sync.SCORE_HEADER) for _, row in items))
        by = {row[3]: row for _, row in items}
        self.assertEqual(by["QN-S1"][:9], ["c1", "q1", 1, "QN-S1", 66.67, "scored", "", "The answer states two of the three points.", "t1"])
        self.assertEqual(sheet_sync.SCORE_HEADER[:9], ["cell", "question id", "rep", "parameter", "score", "verdict", "why there is no score", "judge's note", "trace id"])
        self.assertEqual(by["QL-B1"][4:6], ["", "N/A (nothing to score)"])
        self.assertEqual(by["QN-S2a"][4:7], ["", "not scorable", "needs source text, none given"])
        self.assertEqual(by["QN-B3"][4:7], ["", "judge failed", "no usable judge reply"])

    def test_a_score_of_zero_is_a_score_and_is_not_blank(self):
        items = sheet_sync.score_rows([score_line(1, scores={"QN-S1": 0.0}, recipe_status={"QN-S1": "scored"}, unscorable={}, notes={})], [])
        self.assertEqual(items[0][1][4], 0.0)
        self.assertEqual(items[0][1][4] == "", False)

    def test_the_last_line_of_an_answer_wins_and_a_retried_recipe_replaces_its_failure(self):
        first = score_line(1, scores={}, unscorable={"QN-B1": "no usable judge reply"}, recipe_status={"QN-B1": "failed"}, notes={})
        second = score_line(1, scores={"QN-B1": 75.0}, unscorable={}, recipe_status={"QN-B1": "scored"}, notes={})
        items = sheet_sync.score_rows([first, second], [])
        self.assertEqual([(k, row[4], row[5]) for k, row in items], [("t1|QN-B1", 75.0, "scored")])

    def test_an_answer_whose_recipe_raised_has_one_row_that_says_so(self):
        items = sheet_sync.score_rows([{"run_id": "r1", "trace_id": "t9", "cell": "c1", "question_id": "q9", "repetition": 2,
                                        "error": "ValueError: bad judge reply"}], [])
        self.assertEqual(items, [("t9|(all)", ["c1", "q9", 2, "(all)", "", "error", "ValueError: bad judge reply", "", "t9", ""])])      # D62: the question type, blank here

    def test_the_st_s6_row_of_a_question_and_cell_follows_its_answers_and_the_last_line_wins(self):
        lines = [score_line(1, qid="q1", rep=1), score_line(2, qid="q1", rep=2), score_line(3, qid="q2", rep=1)]
        groups = [group_line(qid="q1", score=10.0), group_line(qid="q1", score=50.0), group_line(qid="q2", status="unscorable", score=None, reason="needs at least two repetitions")]
        items = sheet_sync.score_rows(lines, groups)
        keys = [k for k, _ in items]
        self.assertEqual(keys.index("ST-S6|c1|q1"), 10)
        self.assertEqual(keys[-2:], ["t3|QN-B3", "ST-S6|c1|q2"])
        by = dict(items)
        self.assertEqual(by["ST-S6|c1|q1"][:9], ["c1", "q1", sheet_sync.GROUP_REP, "ST-S6", 50.0, "scored", "", "Two of four conclusions recur.", ""])
        self.assertEqual(len(by["ST-S6|c1|q1"]), len(sheet_sync.SCORE_HEADER))
        self.assertEqual(by["ST-S6|c1|q2"][4:7], ["", "not scorable", "needs at least two repetitions"])

    def test_rows_are_sorted_by_question_then_cell_then_repetition(self):
        lines = [score_line(1, cell="b", qid="q2", rep=1), score_line(2, cell="a", qid="q2", rep=2), score_line(3, cell="a", qid="q2", rep=1), score_line(4, cell="z", qid="q1", rep=1)]
        order = [(row[1], row[0], row[2]) for _, row in sheet_sync.score_rows(lines, []) if row[3] == "QN-S1"]
        self.assertEqual(order, [("q1", "z", 1), ("q2", "a", 1), ("q2", "a", 2), ("q2", "b", 1)])

    def test_without_recipe_status_the_verdict_is_worked_out_from_the_scores(self):
        r = score_line(1, scores={"A": 5.0, "B": None}, unscorable={"C": "why"}, notes={})
        del r["recipe_status"]
        self.assertEqual([(row[3], row[5]) for _, row in sheet_sync.score_rows([r], [])], [("A", "scored"), ("B", "N/A (nothing to score)"), ("C", "not scorable")])

    def test_a_line_without_a_trace_id_is_ignored_and_empty_input_gives_no_rows(self):
        self.assertEqual(sheet_sync.score_rows([score_line(1, trace_id="")], []), [])
        self.assertEqual(sheet_sync.score_rows([], []), [])

    def test_key_like_text_in_a_note_or_a_reason_is_hidden_and_a_long_note_is_cut(self):
        key = "sk-" + "A1b2C3d4" * 5
        long = "x" * 60_000
        err = {"run_id": "r1", "trace_id": "t8", "cell": "c1", "question_id": "q8", "repetition": 1, "error": "KeyError: " + key}
        items = sheet_sync.score_rows([score_line(1, notes={"QN-S1": "see " + key + " here", "QN-B1": long}, unscorable={"QN-S2a": "echoed " + key}), err],
                                      [group_line(qid="q1", reason="echoed " + key, note="see " + key)])
        self.assertNotIn(key, json.dumps(items))                            # not in a note, a reason, an error line or a consistency row
        by = {row[3]: row for _, row in items if row[8] == "t1"}
        self.assertNotIn(key, by["QN-S1"][7])
        self.assertIn("[hidden]", by["QN-S1"][7])
        self.assertNotIn(key, by["QN-S2a"][6])
        self.assertLessEqual(len(by["QN-B1"][7]), sheet_sync.CELL_LIMIT)
        self.assertIn("cut here", by["QN-B1"][7])

    def test_a_note_that_starts_with_an_equals_sign_is_kept_as_text(self):
        items = sheet_sync.score_rows([score_line(1, notes={"QN-S1": "=SUM(A1:A9) is quoted from the answer"})], [])
        self.assertEqual([row[7] for _, row in items if row[3] == "QN-S1"], ["=SUM(A1:A9) is quoted from the answer"])

    def test_nothing_but_the_nine_columns_leaves_the_row(self):
        blob = json.dumps(sheet_sync.score_rows([score_line(1)], [group_line()]))
        for bad in ("judge_cost", "0.0123", "judge_calls", "checks", "qtype", "recipe_status"):
            self.assertNotIn(bad, blob)


class ScoresTab(Base):
    def run_with_scores(self, *, answers=True, lines=None, groups=None):
        run = self.d / "run"
        if answers:
            answer_store.AnswerStore(run).append(rec(1))
        sdir = run / "scoring"
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in (lines if lines is not None else [score_line(1, cell="models:anthropic:claude-sonnet-5-5:low"),
                                                                                                                 score_line(2, rep=2)])), encoding="utf-8")
        (sdir / "consistency.jsonl").write_text("".join(json.dumps(r) + "\n" for r in (groups if groups is not None else [group_line()])), encoding="utf-8")
        return run

    def test_the_tab_is_created_with_a_header_and_every_row_in_order(self):
        srv = self.server()
        run = self.run_with_scores()
        done = sheet_sync.sync_scores(self.client(srv), run)
        self.assertEqual((done["rows"], done["tab"], sorted(done["judge_tabs"])), (11, "r1-scores", ["by-cell", "cells", "parameters"]))        # D62: the cells tab comes with the scores; D74: and the two parameter tabs
        tab = srv.tabs["r1-scores"]
        self.assertEqual(tab[0], sheet_sync.SCORE_HEADER)
        self.assertEqual(len(tab) - 1, 11)                                  # 5 parameters x 2 answers + the one ST-S6 row
        self.assertEqual([r[3] for r in tab[1:]].count("ST-S6"), 1)

    def test_a_second_call_replaces_the_rows_and_never_doubles_them(self):
        srv = self.server()
        run = self.run_with_scores()
        c = self.client(srv)
        sheet_sync.sync_scores(c, run)
        sheet_sync.sync_scores(c, run)
        self.assertEqual(len(srv.tabs["r1-scores"]) - 1, 11)
        run2 = self.run_with_scores(lines=[score_line(1)], groups=[])      # fewer rows now: the old ones must not stay behind
        sheet_sync.sync_scores(c, run2)
        self.assertEqual(len(srv.tabs["r1-scores"]) - 1, 5)

    def test_nothing_scored_creates_no_tab_and_writes_nothing(self):
        srv = self.server()
        run = self.run_with_scores(lines=[], groups=[])
        self.assertEqual(sheet_sync.sync_scores(self.client(srv), run), {"rows": 0, "tab": ""})
        self.assertEqual(srv.tabs, {})
        self.assertEqual(srv.calls("write") + srv.calls("append") + srv.calls("clear"), 0)
        self.assertEqual(sheet_sync.sync_scores(self.client(srv), self.d / "no-such-run"), {"rows": 0, "tab": ""})

    def test_the_tab_is_named_after_the_run_id_in_the_answers_else_the_folder(self):
        srv = self.server()
        run = self.run_with_scores()
        sheet_sync.sync_scores(self.client(srv), run)
        self.assertEqual([t for t in srv.tabs if t.endswith("-scores")], ["r1-scores"])
        srv2 = self.server()
        run2 = self.d / "bm-run1-x"
        (run2 / "scoring").mkdir(parents=True)
        (run2 / "scoring" / "scores.jsonl").write_text(json.dumps(score_line(1)) + "\n", encoding="utf-8")
        sheet_sync.sync_scores(self.client(srv2), run2)
        self.assertEqual([t for t in srv2.tabs if t.endswith("-scores")], ["bm-run1-x-scores"])

    def test_the_answers_tab_and_the_scores_tab_are_independent(self):
        srv = self.server()
        run = self.run_with_scores()
        c = self.client(srv)
        sheet_sync.sync_run(c, run)
        sheet_sync.sync_scores(c, run)
        self.assertEqual(sorted(srv.tabs), ["r1-answers", "r1-by-cell", "r1-cells", "r1-parameters", "r1-scores"])
        self.assertEqual(len(srv.tabs["r1-answers"]) - 1, 1)

    # ------------------------------------------------------------------------------------------------ the last step of the score stage
    def push(self, mode, live, run, srv, **kw):
        return sheet_sync.push_scores(mode, live=live, run_dir=run, say=self.said.append, env=kw.pop("env", self.env(srv)), sleep=lambda s: None, **kw)

    def test_off_and_a_dry_auto_run_never_touch_the_sheet(self):
        srv = self.server()
        run = self.run_with_scores()
        self.assertIsNone(self.push("off", True, run, srv))
        self.assertIsNone(self.push("auto", False, run, srv))
        self.assertEqual(srv.requests, [])
        self.assertFalse((run / "run.json").exists())

    def test_auto_without_a_configured_sheet_is_quietly_off_and_on_says_what_is_missing_without_raising(self):
        srv = self.server()
        run = self.run_with_scores()
        self.assertIsNone(self.push("auto", True, run, srv, env={}))
        self.assertEqual(self.said, [])
        info = self.push("on", False, run, srv, env={})
        self.assertEqual(info["stopped"], "config")
        self.assertIn(sheet_sync.ENV_ID, self.said[-1])
        self.assertEqual(srv.requests, [])

    def test_auto_live_fills_the_tab_and_records_counts_only_in_the_run_record(self):
        srv = self.server()
        run = self.run_with_scores()
        info = self.push("auto", True, run, srv)
        self.assertEqual((info["rows_sent"], info["scores_tab"], info["stopped"]), (11, "r1-scores", ""))
        self.assertEqual(len(srv.tabs["r1-scores"]) - 1, 11)
        self.assertEqual(self.said, ["  scores tab: 11 row(s) sent to the live sheet", "  judge tabs: cells 2, parameters 3, by-cell 2"])
        raw = (run / "run.json").read_text(encoding="utf-8")
        rec_ = json.loads(raw)["sheet_scores"]
        self.assertEqual((rec_["rows_sent"], rec_["scores_tab"], rec_["stopped"]), (11, "r1-scores", ""))
        for bad in (srv.sheet_id, str(self.key), "iam.gserviceaccount", "The answer states", "66.67"):
            self.assertNotIn(bad, raw + " ".join(self.said))

    def test_on_fills_the_tab_in_a_dry_run_too_and_keeps_the_sessions_of_the_run_record(self):
        srv = self.server()
        run = self.run_with_scores()
        answer_store.AnswerStore(run).update_run_record(session={"started_at": "x"})
        self.assertEqual(self.push("on", False, run, srv)["rows_sent"], 11)
        data = json.loads((run / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data["sessions"]), 1)
        self.assertIn("sheet_scores", data)

    def test_scoring_that_stopped_at_its_cap_fills_nothing_and_says_how_to_finish(self):
        srv = self.server()
        run = self.run_with_scores()
        info = self.push("auto", True, run, srv, complete=False)
        self.assertEqual((info["stopped"], info["rows_sent"]), ("incomplete", 0))
        self.assertEqual(srv.requests, [])
        self.assertIn("--only scores", self.said[-1])
        self.assertEqual(json.loads((run / "run.json").read_text())["sheet_scores"]["stopped"], "incomplete")
        self.assertIsNone(self.push("auto", True, run, srv, complete=False, env={}))          # nothing configured: quiet, whatever the state

    def test_nothing_scored_says_so_and_creates_no_tab(self):
        srv = self.server()
        run = self.run_with_scores(lines=[], groups=[])
        info = self.push("auto", True, run, srv)
        self.assertEqual((info["rows_sent"], info["scores_tab"], info["stopped"]), (0, "", ""))
        self.assertIn("nothing to send", self.said[-1])
        self.assertEqual(srv.tabs, {})

    def test_a_sheet_that_refuses_is_reported_in_words_and_never_raises(self):
        run = self.run_with_scores()
        for mode, why in (("forbidden", "share the sheet"), ("not_found", "no sheet with that id"), ("bad_key", "service-account key"), ("server_error", "HTTP 500")):
            srv = self.server(mode=mode)
            self.said.clear()
            info = self.push("auto", True, run, srv)
            self.assertEqual(info["stopped"], {"forbidden": "forbidden", "not_found": "not_found", "bad_key": "bad_key", "server_error": "server"}[mode], mode)
            self.assertEqual(info["rows_sent"], 0)
            self.assertEqual(len(self.said), 1, mode)
            self.assertIn("SCORES TAB NOT FILLED", self.said[0])
            self.assertIn(why, self.said[0])
            self.assertIn("scoring/scores.jsonl", self.said[0])
            for bad in (srv.sheet_id, str(self.key)):
                self.assertNotIn(bad, self.said[0])
            self.assertEqual(json.loads((run / "run.json").read_text())["sheet_scores"]["stopped"], info["stopped"])

    def test_a_broken_key_file_is_reported_not_raised(self):
        srv = self.server()
        run = self.run_with_scores()
        bad = self.d / "bad.json"
        bad.write_text("{}")
        info = self.push("auto", True, run, srv, env=self.env(srv, key=bad))
        self.assertEqual(info["stopped"], "config")
        self.assertNotIn(str(bad), self.said[0])

    def test_a_failed_push_can_be_repeated_by_the_sync_command_without_doubles(self):
        run = self.run_with_scores()
        self.push("auto", True, run, self.server(mode="forbidden"))
        working = self.server()
        self.assertEqual(sheet_sync.sync_scores(self.client(working), run)["rows"], 11)
        self.assertEqual(len(working.tabs["r1-scores"]) - 1, 11)

    # ------------------------------------------------------------------------------------------------ the command line
    def keys_file(self, srv):
        keys = self.d / "keys.env"
        keys.write_text("ANTHROPIC_API_KEY=not-a-real-key-value\n%s=%s\n%s=%s\n%s=%s\n%s=%s\n" % (
            sheet_sync.ENV_ID, srv.sheet_id, sheet_sync.ENV_KEY_FILE, self.key, sheet_sync.ENV_API_BASE, srv.url, sheet_sync.ENV_TOKEN_URL, srv.token_url))
        return keys

    def cli(self, srv, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = sheet_sync.main([*argv, "--keys-file", str(self.keys_file(srv))])
        for bad in (srv.sheet_id, str(self.key), "not-a-real-key-value"):
            self.assertNotIn(bad, buf.getvalue())
        return rc, buf.getvalue()

    def test_sync_sends_both_tabs_when_the_run_has_scores(self):
        srv = self.server()
        run = self.run_with_scores()
        rc, out = self.cli(srv, "sync", str(run))
        self.assertEqual(rc, 0, out)
        self.assertIn("sent 1 row(s) to the answers tab", out)
        self.assertIn("sent 11 row(s) to the scores tab", out)
        self.assertIn("cells tab: 2", out)
        self.assertEqual(sorted(srv.tabs), ["r1-answers", "r1-by-cell", "r1-cells", "r1-parameters", "r1-scores"])

    def test_sync_only_one_tab(self):
        run = self.run_with_scores()
        srv = self.server()
        rc, out = self.cli(srv, "sync", str(run), "--only", "scores")
        self.assertEqual((rc, sorted(srv.tabs)), (0, ["r1-by-cell", "r1-cells", "r1-parameters", "r1-scores"]))
        self.assertNotIn("answers tab", out)
        srv2 = self.server()
        rc, out = self.cli(srv2, "sync", str(run), "--only", "answers")
        self.assertEqual((rc, sorted(srv2.tabs)), (0, ["r1-answers"]))

    def test_sync_without_scores_says_nothing_about_them_and_only_scores_stops_in_words(self):
        srv = self.server()
        run = self.d / "run"
        answer_store.AnswerStore(run).append(rec(1))
        rc, out = self.cli(srv, "sync", str(run))
        self.assertEqual(rc, 0)
        self.assertNotIn("scores", out)
        rc, out = self.cli(srv, "sync", str(run), "--only", "scores")
        self.assertEqual(rc, 1)
        self.assertIn("no scores found", out)


class JudgeComparisonTab(Base):
    ROWS = [["judge checkpoint", "m/a", "m/b"], ["planted defects: catch rate", 0.8, 0.9], ["mean seconds a call", 41.2, 63.5]]

    def run_dir(self, answers=True):
        run = self.d / "run"
        if answers:
            answer_store.AnswerStore(run).append(rec(1))
        run.mkdir(parents=True, exist_ok=True)
        return run

    def push(self, mode, live, run, srv, **kw):
        return sheet_sync.push_judge_comparison(mode, live=live, run_dir=run, rows=kw.pop("rows", self.ROWS), say=self.said.append,
                                                env=kw.pop("env", self.env(srv)), sleep=lambda s: None, **kw)

    def test_the_tab_is_created_with_a_header_and_refilled_not_doubled(self):
        srv = self.server()
        run = self.run_dir()
        c = self.client(srv)
        self.assertEqual(sheet_sync.sync_judge_comparison(c, run, self.ROWS), {"rows": 3, "tab": "r1-judge-comparison"})
        sheet_sync.sync_judge_comparison(c, run, self.ROWS)
        tab = srv.tabs["r1-judge-comparison"]
        self.assertEqual(tab[0], sheet_sync.JUDGE_COMPARISON_HEADER)
        self.assertEqual(len(tab) - 1, 3)
        sheet_sync.sync_judge_comparison(c, run, self.ROWS[:1])                 # fewer rows later: the old ones do not stay behind
        self.assertEqual(len(srv.tabs["r1-judge-comparison"]) - 1, 1)

    def test_no_rows_means_no_tab(self):
        srv = self.server()
        self.assertEqual(sheet_sync.sync_judge_comparison(self.client(srv), self.run_dir(), []), {"rows": 0, "tab": ""})
        self.assertEqual(srv.tabs, {})

    def test_off_and_a_dry_auto_run_never_touch_the_sheet_and_auto_without_a_sheet_is_quiet(self):
        srv = self.server()
        run = self.run_dir()
        self.assertIsNone(self.push("off", True, run, srv))
        self.assertIsNone(self.push("auto", False, run, srv))
        self.assertIsNone(self.push("auto", True, run, srv, env={}))
        self.assertEqual((srv.requests, self.said), ([], []))
        info = self.push("on", False, run, srv, env={})
        self.assertEqual(info["stopped"], "config")
        self.assertIn(sheet_sync.ENV_ID, self.said[-1])

    def test_auto_live_fills_the_tab_and_the_run_record_holds_counts_only(self):
        srv = self.server()
        run = self.run_dir()
        info = self.push("auto", True, run, srv)
        self.assertEqual((info["rows_sent"], info["comparison_tab"], info["stopped"]), (3, "r1-judge-comparison", ""))
        self.assertEqual(self.said, ["  judge comparison tab: 3 row(s) sent to the live sheet"])
        raw = (run / "run.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(raw)["sheet_judge_comparison"]["rows_sent"], 3)
        for bad in (srv.sheet_id, str(self.key), "41.2", "m/b"):
            self.assertNotIn(bad, raw)

    def test_a_sheet_that_refuses_is_said_once_in_words_and_never_raises(self):
        run = self.run_dir()
        for mode in ("forbidden", "not_found", "bad_key", "server_error"):
            srv = self.server(mode=mode)
            self.said.clear()
            info = self.push("auto", True, run, srv)
            self.assertEqual(info["rows_sent"], 0, mode)
            self.assertEqual(len(self.said), 1, mode)
            self.assertIn("JUDGE COMPARISON TAB NOT FILLED", self.said[0])
            self.assertIn("nothing else is affected", self.said[0])
            for bad in (srv.sheet_id, str(self.key)):
                self.assertNotIn(bad, self.said[0])

    def test_key_like_text_in_a_cell_is_hidden(self):
        srv = self.server()
        key = "sk-" + "A1b2C3d4" * 5
        sheet_sync.sync_judge_comparison(self.client(srv), self.run_dir(), [["judge checkpoint", "echo " + key, "m/b"]])
        self.assertNotIn(key, json.dumps(srv.tabs))


class WithFullRun(Base):
    """`full_run score` on the loopback fakes (a fake judge, the fake Google): the scores tab is filled once, when scoring ends."""

    def setUp(self):
        super().setUp()
        from benchmark import recipes
        self.q = self.d / "q.jsonl"
        self.q.write_text(json.dumps({"id": "sample-q1", "text": "A synthetic question about meat flavour and fat?", "class": "answerable"}) + "\n" +
                          json.dumps({"id": "sample-q2", "text": "Another synthetic question about heat and salt?", "class": "trap"}) + "\n", encoding="utf-8")
        self.persona = self.d / "persona.txt"
        self.persona.write_text("A synthetic persona text.", encoding="utf-8")
        self.w = self.d / "w.json"
        self.w.write_text(json.dumps({"version": "synthetic", "types": ["AP", "TRAP"], "params": [
            {"id": p, "tab": "x", "weights": {"AP": 2, "TRAP": 1}} for p in list(recipes.RECIPES) + ["ST-S6"]]}), encoding="utf-8")
        self.keys = self.d / "keys.env"
        self.keys.write_text("", encoding="utf-8")
        self.out = self.d / "run"

    def fr(self, stage, srv, *extra, env_extra=None):
        from benchmark import full_run
        env = dict(self.env(srv), BENCHMARK_SHEET_INTERVAL="0.05", **(env_extra or {}))
        buf = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(run_pilot, "_SHEET_SLEEP", lambda s: None), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = full_run.main([stage, "--questions", str(self.q), "--system-file", str(self.persona), "--weights", str(self.w), "--out", str(self.out),
                                "--run-id", "r1", "--cells", "sonnet-5-5:low,oracle:classic-partial", "--repetitions", "2", "--keys-file", str(self.keys),
                                "--manifest", "", "--must-not-include", "", "--no-references", "--no-langfuse", *extra])
        return rc, buf.getvalue()

    def test_the_scores_tab_is_filled_once_scoring_has_ended_beside_the_answers_and_lanes_tabs(self):
        srv = self.server()
        rc, out = self.fr("answers", srv, "--sheet", "on")
        self.assertEqual(rc, 0, out)
        self.assertEqual(sorted(srv.tabs), ["r1-answers", "r1-lanes"])            # nothing about scores while the answers come in
        rc, out = self.fr("score", srv, "--sheet", "on")
        self.assertEqual(rc, 0, out)
        self.assertEqual(sorted(srv.tabs), ["r1-answers", "r1-by-cell", "r1-cells", "r1-judge-setup", "r1-lanes", "r1-models", "r1-parameters", "r1-scores"])      # D91: the models tab; D62: the judge's tabs come with the scores; D74: and the parameter tabs
        tab = srv.tabs["r1-scores"]
        self.assertEqual(tab[0], sheet_sync.SCORE_HEADER)
        scored = {json.loads(l)["trace_id"] for l in (self.out / "scoring" / "scores.jsonl").read_text().splitlines() if l.strip()}
        self.assertEqual({r[8] for r in tab[1:] if r[8]}, scored)                    # every scored answer is in the tab
        self.assertEqual(len({(r[0], r[1]) for r in tab[1:] if r[3] == "ST-S6"}), 4)   # 2 questions x 2 cells
        self.assertIn("scores tab: %d row(s) sent" % (len(tab) - 1), out)
        data = json.loads((self.out / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(data["sheet_scores"]["rows_sent"], len(tab) - 1)
        self.assertIn("sheet", data["sessions"][-1])                                # the answers session is still there

    def test_scoring_again_gives_the_same_tab_without_doubles(self):
        srv = self.server()
        self.fr("answers", srv, "--sheet", "off")
        self.fr("score", srv, "--sheet", "on")
        n = len(srv.tabs["r1-scores"])
        self.fr("score", srv, "--sheet", "on")
        self.assertEqual(len(srv.tabs["r1-scores"]), n)

    def test_a_dry_run_in_auto_never_writes_the_scores_to_the_real_sheet_and_off_is_off(self):
        srv = self.server()
        self.fr("answers", srv, "--sheet", "off")
        for mode in ("auto", "off"):
            rc, out = self.fr("score", srv, "--sheet", mode)
            self.assertEqual(rc, 0, out)
        self.assertEqual(srv.requests, [])
        self.assertNotIn("sheet_scores", json.loads((self.out / "run.json").read_text(encoding="utf-8")))

    def test_a_sheet_that_refuses_never_changes_what_the_score_stage_returns_or_wrote(self):
        srv = self.server()
        self.fr("answers", srv, "--sheet", "off")
        bad = self.server(mode="forbidden")
        rc, out = self.fr("score", bad, "--sheet", "on")
        self.assertEqual(rc, 0, out)
        self.assertIn("SCORES TAB NOT FILLED (forbidden)", out)
        self.assertTrue((self.out / "scoring" / "results.json").exists())
        self.assertTrue((self.out / "scoring" / "scores.jsonl").stat().st_size > 0)
        self.assertNotIn(bad.sheet_id, out)
        # the same scores go to a working sheet afterwards
        self.assertEqual(sheet_sync.sync_scores(self.client(srv), self.out)["rows"] > 0, True)

    def test_the_stage_hands_the_sheet_mode_the_live_flag_and_whether_scoring_finished(self):
        from benchmark import score_run
        srv = self.server()
        for rc_in, want in ((0, True), (1, False)):
            with mock.patch.object(score_run, "main", return_value=rc_in), mock.patch.object(sheet_sync, "push_scores") as push:
                rc, out = self.fr("score", srv, "--sheet", "on")
            self.assertEqual(rc, rc_in)
            kw = push.call_args
            self.assertEqual(kw[0][0], "on")
            self.assertEqual((kw[1]["live"], kw[1]["complete"], Path(kw[1]["run_dir"]).name), (False, want, "run"))
        with mock.patch.object(score_run, "main", return_value=2), mock.patch.object(sheet_sync, "push_scores") as push:
            self.assertEqual(self.fr("score", srv, "--sheet", "on")[0], 2)
        push.assert_not_called()                                                     # a stage that stopped early has nothing to show

    def test_the_plan_names_the_scores_tab(self):
        srv = self.server()
        rc, out = self.fr("plan", srv, "--sheet", "on")
        self.assertIn("the scores when scoring ends (tab r1-scores)", out)
        self.assertNotIn(srv.sheet_id, out)


SHEET_URL = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcdefg/edit?gid=0#gid=0"
SHEET_ID_OF_URL = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789abcdefg"


class SetupPieces(Base):
    def test_a_service_account_key_is_told_from_an_oauth_client_file_and_never_returned(self):
        self.assertEqual(sheet_sync.read_service_account_key(self.key), "bench@fake-project.iam.gserviceaccount.com")
        for name, text in (("oauth.json", json.dumps({"web": {"client_id": "dummy.apps.googleusercontent.com", "client_secret": "dummy-secret"}})),
                           ("list.json", "[1, 2]"), ("junk.json", "not json"), ("partial.json", json.dumps({"type": "service_account", "client_email": "a@b.c"})),
                           ("user.json", json.dumps({"type": "authorized_user", "client_email": "a@b.c", "private_key": "x"}))):
            f = self.d / name
            f.write_text(text)
            self.assertIsNone(sheet_sync.read_service_account_key(f), name)
        self.assertIsNone(sheet_sync.read_service_account_key(self.d / "missing.json"))

    def test_the_newest_key_changed_since_the_start_is_found_and_the_rest_is_ignored(self):
        dl = self.d / "dl"
        dl.mkdir()
        old = dl / "old.json"
        old.write_text(self.key.read_text().replace("bench@", "old@"))
        os.utime(old, (time.time() - 3600, time.time() - 3600))
        (dl / "oauth.json").write_text(json.dumps({"web": {"client_id": "dummy"}}))
        (dl / "notes.txt").write_text("x")
        since = time.time() - 60
        self.assertIsNone(sheet_sync.find_new_key(dl, since))
        mid = dl / "project-122.json"                                           # an earlier download of this session: the newest one wins
        mid.write_text(self.key.read_text().replace("bench@", "mid@"))
        os.utime(mid, (time.time() - 30, time.time() - 30))
        self.assertEqual(sheet_sync.find_new_key(dl, since), (mid, "mid@fake-project.iam.gserviceaccount.com"))
        new = dl / "project-123.json"
        new.write_text(self.key.read_text())
        self.assertEqual(sheet_sync.find_new_key(dl, since), (new, "bench@fake-project.iam.gserviceaccount.com"))
        self.assertIsNone(sheet_sync.find_new_key(self.d / "no-such-folder", since))

    def test_install_moves_the_key_with_mode_600_and_keeps_an_older_one_beside_it(self):
        src = self.d / "download.json"
        src.write_text(self.key.read_text())
        dest = self.d / "private" / "google_sheets_key.json"
        sheet_sync.install_key(src, dest)
        self.assertFalse(src.exists())                                        # moved, so no second copy stays in Downloads
        self.assertEqual(oct(dest.stat().st_mode & 0o777), "0o600")
        src2 = self.d / "download2.json"
        src2.write_text(self.key.read_text().replace("bench@", "next@"))
        sheet_sync.install_key(src2, dest)
        self.assertEqual(sheet_sync.read_service_account_key(dest), "next@fake-project.iam.gserviceaccount.com")
        self.assertEqual(len(list(dest.parent.glob("google_sheets_key.json.before-*"))), 1)

    def test_set_env_line_changes_one_line_and_nothing_else(self):
        f = self.d / "keys.env"
        f.write_text("# a comment\n# BENCHMARK_SHEET_ID=commented-out\nANTHROPIC_API_KEY=not-a-real-key-value\nBENCHMARK_SHEET_ID=\nOTHER=1\n")
        os.chmod(f, 0o600)
        sheet_sync.set_env_line(f, "BENCHMARK_SHEET_ID", "newid123456789")
        self.assertEqual(f.read_text(), "# a comment\n# BENCHMARK_SHEET_ID=commented-out\nANTHROPIC_API_KEY=not-a-real-key-value\nBENCHMARK_SHEET_ID=newid123456789\nOTHER=1\n")
        self.assertEqual(oct(f.stat().st_mode & 0o777), "0o600")
        self.assertEqual([p.name for p in self.d.glob("keys.env*")], ["keys.env"])      # no temporary file left behind
        sheet_sync.set_env_line(f, "NEW_NAME", "v")
        self.assertTrue(f.read_text().endswith("OTHER=1\nNEW_NAME=v\n"))

    def test_a_sheet_address_is_read_from_the_clipboard_text(self):
        for text in (SHEET_URL, " %s \n" % SHEET_URL, "https://docs.google.com/spreadsheets/d/%s/edit?usp=sharing" % SHEET_ID_OF_URL, SHEET_ID_OF_URL):
            self.assertEqual(sheet_sync.sheet_id_from_clipboard(text), SHEET_ID_OF_URL, text)
        for text in ("", "hello", "bench@fake-project.iam.gserviceaccount.com", "https://example.com/spreadsheets/d/x", "short-id-123456789", "a b " * 20):
            self.assertEqual(sheet_sync.sheet_id_from_clipboard(text), "", text)


class GuidedSetup(Base):
    """`sheet_sync setup` with everything outside the Mac replaced: a Downloads folder in /tmp, a fake clipboard, the loopback fake Google."""

    def setUp(self):
        super().setUp()
        self.dl, self.priv = self.d / "Downloads", self.d / "private"
        self.dl.mkdir()
        self.priv.mkdir()
        self.keys, self.dest = self.priv / "benchmark_keys.env", self.priv / "google_sheets_key.json"
        self.opened, self.asked, self.copied, self.trashed = [], [], [], []
        self.clip = ""
        self.clips: list[str] = []
        self.on_ask = lambda prompt: None

    def server(self, **kw):
        kw.setdefault("sheet_id", SHEET_ID_OF_URL)                          # the fake Google then owns the very sheet the clipboard names
        return super().server(**kw)

    def write_keys(self, srv):
        self.keys.write_text("ANTHROPIC_API_KEY=not-a-real-key-value\nBENCHMARK_SHEET_ID=\nBENCHMARK_SHEET_KEY_FILE=%s\nBENCHMARK_SHEET_API_BASE=%s\n"
                             "BENCHMARK_SHEET_TOKEN_URL=%s\n" % (self.dest, srv.url, srv.token_url))
        os.chmod(self.keys, 0o600)

    def run_setup(self, srv, *, drop_key=True, wait_s=2.0, answers=None):
        def opener(url):
            self.opened.append(url)
            if url == sheet_sync.CONSOLE_CREATE_SA and drop_key:
                (self.dl / "project-276aa315-key.json").write_text(self.key.read_text())     # the browser saves the downloaded key
            return True

        def ask(prompt):
            self.asked.append(prompt)
            if prompt.startswith("Press Enter when the sheet") and self.clips:
                self.clip = self.clips.pop(0)                                     # Lior copies the address, then presses Enter
            self.on_ask(prompt)
            return (answers or {}).get(prompt[:12], "")

        def copy(text):
            self.copied.append(text)
            self.clip = text
            return True

        rc = sheet_sync.setup(downloads=self.dl, keys_file=self.keys, key_dest=self.dest, ask=ask, say=self.said.append, opener=opener, copy=copy,
                              paste=lambda: self.clip, trash=lambda p: self.trashed.append(p.name) or True, sleep=lambda s: None, wait_s=wait_s)
        return rc

    def test_the_whole_flow_installs_the_key_saves_the_address_and_checks_for_free(self):
        srv = self.server()
        self.write_keys(srv)
        self.clips = [SHEET_URL]
        rc = self.run_setup(srv)
        out = "\n".join(self.said)
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.opened, [sheet_sync.CONSOLE_CREATE_SA, sheet_sync.NEW_SHEET_URL])
        self.assertEqual(self.copied, ["bench@fake-project.iam.gserviceaccount.com"])          # the address to share is on the clipboard
        self.assertEqual(sheet_sync.read_service_account_key(self.dest), "bench@fake-project.iam.gserviceaccount.com")
        self.assertEqual(oct(self.dest.stat().st_mode & 0o777), "0o600")
        self.assertEqual(list(self.dl.glob("*.json")), [])                                       # the download was moved, not copied
        text = self.keys.read_text()
        self.assertIn("BENCHMARK_SHEET_ID=%s\n" % SHEET_ID_OF_URL, text)
        self.assertIn("ANTHROPIC_API_KEY=not-a-real-key-value\n", text)
        self.assertEqual(oct(self.keys.stat().st_mode & 0o777), "0o600")
        self.assertIn("pass  sheet:", out)
        self.assertIn("DONE", out)
        self.assertEqual(srv.calls("write") + srv.calls("append") + srv.calls("clear"), 0)       # the check is free: nothing was written
        pem_body = "".join(json.loads(self.dest.read_text())["private_key"].splitlines()[1:-1])
        for bad in (SHEET_ID_OF_URL, pem_body[30:70], str(self.dest), "not-a-real-key-value"):
            self.assertNotIn(bad, out)

    def test_an_oauth_client_file_and_an_old_key_in_downloads_are_left_alone(self):
        srv = self.server()
        self.write_keys(srv)
        oauth = self.dl / "client_secret_dummy.apps.googleusercontent.com.json"
        oauth.write_text(json.dumps({"web": {"client_id": "dummy.apps.googleusercontent.com", "client_secret": "dummy-secret-value"}}))
        old = self.dl / "old-key.json"
        old.write_text(self.key.read_text().replace("bench@", "old@"))
        os.utime(old, (time.time() - 7200, time.time() - 7200))
        self.clips = [SHEET_URL]
        self.assertEqual(self.run_setup(srv), 0, "\n".join(self.said))
        self.assertEqual(sheet_sync.read_service_account_key(self.dest), "bench@fake-project.iam.gserviceaccount.com")
        self.assertTrue(oauth.exists() and old.exists())
        self.assertNotIn("dummy-secret-value", "\n".join(self.said))

    def test_a_key_already_in_place_skips_the_download_step(self):
        srv = self.server()
        self.write_keys(srv)
        shutil.copy(self.key, self.dest)
        self.clips = [SHEET_URL]
        self.assertEqual(self.run_setup(srv, drop_key=False), 0, "\n".join(self.said))
        self.assertEqual(self.opened, [sheet_sync.NEW_SHEET_URL])
        self.assertIn("already in place", "\n".join(self.said))

    def test_a_key_downloaded_a_few_minutes_before_the_window_opened_is_still_found_and_no_page_is_opened_for_it(self):
        srv = self.server()
        self.write_keys(srv)
        early = self.dl / "project-276aa315-key.json"
        early.write_text(self.key.read_text())
        os.utime(early, (time.time() - 600, time.time() - 600))
        self.clips = [SHEET_URL]
        self.assertEqual(self.run_setup(srv, drop_key=False), 0, "\n".join(self.said))
        self.assertEqual(self.opened, [sheet_sync.NEW_SHEET_URL])
        self.assertIn("downloaded a few minutes ago", "\n".join(self.said))
        self.assertFalse(early.exists())
        stale = self.dl / "stale.json"                                          # but a download from two hours ago is not taken
        stale.write_text(self.key.read_text().replace("bench@", "stale@"))
        os.utime(stale, (time.time() - 7200, time.time() - 7200))
        self.assertIsNone(sheet_sync.find_new_key(self.dl, time.time() - sheet_sync.RECENT_KEY_S))

    def test_no_key_downloaded_in_time_stops_in_words_and_changes_nothing(self):
        srv = self.server()
        self.write_keys(srv)
        before = self.keys.read_text()
        self.assertEqual(self.run_setup(srv, drop_key=False, wait_s=0.05), 1)
        self.assertIn("STOPPED: no service-account key was downloaded", "\n".join(self.said))
        self.assertEqual(self.keys.read_text(), before)
        self.assertFalse(self.dest.exists())

    def test_a_clipboard_without_a_sheet_address_is_asked_again_and_then_stops(self):
        srv = self.server()
        self.write_keys(srv)
        self.clips = ["hello", "bench@fake-project.iam.gserviceaccount.com", "nope"]
        self.assertEqual(self.run_setup(srv), 1)
        self.assertEqual(len([a for a in self.asked if a.startswith("Press Enter when the sheet")]), 3)
        self.assertIn("does not hold a sheet address", "\n".join(self.said))
        self.assertIn("BENCHMARK_SHEET_ID=\n", self.keys.read_text())                        # nothing was saved
        self.assertTrue(self.dest.exists())                                                     # but the key stays installed for the next try

    def test_a_wrong_clipboard_at_first_is_forgiven(self):
        srv = self.server()
        self.write_keys(srv)
        self.clips = ["hello", SHEET_URL]
        self.assertEqual(self.run_setup(srv), 0, "\n".join(self.said))

    def test_a_sheet_not_shared_yet_is_checked_again_after_enter(self):
        srv = self.server(mode="forbidden")
        self.write_keys(srv)
        self.clips = [SHEET_URL]
        self.on_ask = lambda prompt: setattr(srv, "mode", "ok") if prompt.startswith("Fix what") else None      # Lior shares the sheet, presses Enter
        self.assertEqual(self.run_setup(srv), 0, "\n".join(self.said))
        out = "\n".join(self.said)
        self.assertIn("FAIL  sheet:", out)
        self.assertIn("share the sheet", out)
        self.assertIn("pass  sheet:", out)

    def test_a_sheet_that_never_works_stops_after_three_checks(self):
        srv = self.server(mode="forbidden")
        self.write_keys(srv)
        self.clips = [SHEET_URL]
        self.assertEqual(self.run_setup(srv), 1)
        self.assertEqual(len([a for a in self.asked if a.startswith("Fix what")]), 3)
        self.assertIn("STOPPED: the check did not pass", "\n".join(self.said))
        self.assertNotIn(SHEET_ID_OF_URL, "\n".join(self.said))

    def test_the_oauth_leftover_is_moved_to_the_trash_only_when_yes(self):
        for answer, moved in (("y", True), ("", False), ("n", False)):
            self.trashed.clear()
            self.said.clear()
            srv = self.server()
            self.write_keys(srv)
            leftover = self.dl / "client_secret_dummy.apps.googleusercontent.com.json"
            leftover.write_text(json.dumps({"web": {"client_id": "dummy", "client_secret": "dummy-secret-value"}}))
            self.clips = [SHEET_URL]
            self.assertEqual(self.run_setup(srv, answers={"Move them to": answer}), 0, "\n".join(self.said))
            self.assertEqual(self.trashed, [leftover.name] if moved else [], answer)
            self.assertNotIn("dummy-secret-value", "\n".join(self.said))
            self.dest.unlink(missing_ok=True)

    def test_no_keys_file_stops_in_words(self):
        srv = self.server()
        self.assertEqual(self.run_setup(srv), 1)
        self.assertIn("keys file is missing", "\n".join(self.said))

    def test_the_command_hands_the_right_paths_to_the_setup_and_a_ctrl_c_is_not_a_traceback(self):
        srv = self.server()
        self.write_keys(srv)
        with mock.patch.object(sheet_sync, "setup", return_value=0) as s:
            self.assertEqual(sheet_sync.main(["setup", "--downloads", str(self.dl), "--keys-file", str(self.keys)]), 0)
        kw = s.call_args[1]
        self.assertEqual((kw["downloads"], kw["keys_file"], kw["key_dest"]), (self.dl, self.keys, self.dest))
        buf = io.StringIO()
        with mock.patch.object(sheet_sync, "setup", side_effect=KeyboardInterrupt), contextlib.redirect_stdout(buf):
            self.assertEqual(sheet_sync.main(["setup", "--downloads", str(self.dl), "--keys-file", str(self.keys)]), 1)
        self.assertIn("Stopped", buf.getvalue())


class ScoresSheet(Base):
    """D81 (Lior, 21 Dec), narrowed by D86: the JUDGE sheet (BENCHMARK_SHEET_ID) gets everything of a run but two tabs; the RESULTS sheet (BENCHMARK_SCORES_SHEET_ID) gets only
    `<run id>-parameters` and `<run id>-cells`. The fake serves the Judge sheet as its own and the results sheet as a second sheet with its own tabs."""
    MAIN = "main-sheet-id-0123456789abcdefABCDEF"
    RESULTS = "results-sheet-id-0123456789abcdefABCDEF"

    def env2(self, srv, scores=True):
        """The Judge sheet is the fake's own sheet (BENCHMARK_SHEET_ID); the results sheet is `self.RESULTS`, which the test may register with `srv.second_sheet`."""
        env = self.env(srv)
        if scores:
            env[sheet_sync.ENV_SCORES_ID] = self.RESULTS
        return env

    def run_scored(self):
        return ScoresTab.run_with_scores(self)

    def test_the_scores_config_is_the_scores_sheet_when_set_else_the_answers_sheet_with_the_same_key(self):
        srv = self.server()
        env = self.env2(srv)
        sc, main = sheet_sync.scores_config_from_env(env), sheet_sync.config_from_env(env)
        self.assertEqual((sc.sheet_id, main.sheet_id), (self.RESULTS, srv.sheet_id))
        self.assertEqual((sc.key_file, sc.api_base, sc.token_url), (main.key_file, main.api_base, main.token_url))
        env.pop(sheet_sync.ENV_SCORES_ID)
        self.assertEqual(sheet_sync.scores_config_from_env(env).sheet_id, srv.sheet_id)
        self.assertIsNone(sheet_sync.scores_config_from_env({}))
        env[sheet_sync.ENV_SCORES_ID] = "  "                                          # a blank line in the keys file is not a sheet
        self.assertEqual(sheet_sync.scores_config_from_env(env).sheet_id, srv.sheet_id)
        env[sheet_sync.ENV_SCORES_ID] = "not a sheet id!"
        with self.assertRaises(sheet_sync.SheetError) as ctx:
            sheet_sync.scores_config_from_env(env)
        self.assertIn(sheet_sync.ENV_SCORES_ID, ctx.exception.message)               # the message names the right setting

    def test_the_state_says_separate_same_or_none_without_naming_an_id(self):
        main, other = "abcdefghijklmnop", "qrstuvwxyz0123456"
        self.assertEqual(sheet_sync.scores_sheet_state({}), "none")
        self.assertEqual(sheet_sync.scores_sheet_state({sheet_sync.ENV_ID: main}), "same")
        self.assertEqual(sheet_sync.scores_sheet_state({sheet_sync.ENV_ID: main, sheet_sync.ENV_SCORES_ID: other}), "separate")
        self.assertEqual(sheet_sync.scores_sheet_state({sheet_sync.ENV_ID: main, sheet_sync.ENV_SCORES_ID: "https://docs.google.com/spreadsheets/d/%s/edit#gid=0" % main}), "same")
        self.assertEqual(sheet_sync.scores_sheet_state({sheet_sync.ENV_SCORES_ID: other}), "separate")
        self.assertEqual(sheet_sync.scores_sheet_state({sheet_sync.ENV_ID: main, sheet_sync.ENV_SCORES_ID: " "}), "same")

    def test_the_score_stage_sends_only_the_parameters_and_cells_tabs_to_the_results_sheet_and_says_so_with_words_only(self):      # D86
        srv = self.server()
        res = srv.second_sheet(self.RESULTS)
        run = self.run_scored()
        info = sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=self.env2(srv), sleep=lambda s: None)
        self.assertEqual((info["rows_sent"], info["scores_tab"], info["stopped"], info["scores_sheet"]), (11, "r1-scores", "", "separate"))
        self.assertEqual(info["results_tabs"], ["parameters", "cells", "models", "test3"])
        self.assertEqual(sorted(srv.tabs), ["r1-by-cell", "r1-scores"])                     # the Judge sheet: everything but the results tabs
        self.assertEqual(sorted(res.tabs), ["r1-cells", "r1-parameters"])                   # the results sheet: result tabs only (this run has no index, so no models tab)
        self.assertEqual(self.said[0], "  scores tab: 11 row(s) sent to the live sheet")
        self.assertTrue(any(line.startswith("  results sheet (separate): ") and "parameters" in line and "cells" in line for line in self.said), self.said)
        raw = (run / "run.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(raw)["sheet_scores"]["scores_sheet"], "separate")
        for bad in (srv.sheet_id, self.RESULTS, str(self.key), "iam.gserviceaccount"):
            self.assertNotIn(bad, raw + " ".join(self.said))

    def test_without_a_scores_sheet_nothing_changes_and_no_word_is_added_to_the_record(self):
        srv = self.server()
        run = self.run_scored()
        info = sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=self.env(srv), sleep=lambda s: None)
        self.assertNotIn("scores_sheet", info)
        self.assertEqual(self.said[0], "  scores tab: 11 row(s) sent to the live sheet")

    def test_a_results_sheet_that_does_not_exist_is_reported_and_its_two_tabs_do_not_fall_back_to_the_judge_sheet(self):      # D86
        srv = self.server()                                                                   # the results id is NOT registered with the fake: it answers 404 to it
        run = self.run_scored()
        info = sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=self.env2(srv), sleep=lambda s: None)
        self.assertEqual((info["stopped"], info["rows_sent"]), ("results_sheet", 11))
        self.assertEqual(sorted(srv.tabs), ["r1-by-cell", "r1-scores"])                       # the Judge sheet is complete without them
        self.assertIn("RESULTS SHEET TABS NOT FILLED", self.said[-1])
        self.assertIn("parameters", self.said[-1])
        self.assertEqual(info["judge_tabs"]["cells"], "not filled (not_found)")

    def test_the_judge_comparison_goes_to_the_judge_sheet_never_to_the_results_sheet(self):      # D86
        srv = self.server()
        res = srv.second_sheet(self.RESULTS)
        run = self.d / "run"
        answer_store.AnswerStore(run).append(rec(1))
        info = sheet_sync.push_judge_comparison("auto", live=True, run_dir=run, rows=[["measure", "a", "b"]], say=self.said.append, env=self.env2(srv), sleep=lambda s: None)
        self.assertEqual((info["stopped"], info["rows_sent"]), ("", 1))
        self.assertEqual(list(srv.tabs), ["r1-judge-comparison"])
        self.assertEqual(res.tabs, {})

    def test_a_missing_scores_setting_with_the_answers_setting_present_falls_back_to_the_answers_sheet(self):
        srv = self.server()
        run = self.run_scored()
        env = self.env(srv)
        env[sheet_sync.ENV_SCORES_ID] = ""
        self.assertEqual(sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=env, sleep=lambda s: None)["rows_sent"], 11)

    def test_check_scores_is_silent_for_one_sheet_and_checks_the_separate_one(self):
        srv = self.server()
        srv.second_sheet(self.RESULTS)
        self.assertIsNone(sheet_sync.check_scores(self.env(srv)))
        self.assertIsNone(sheet_sync.check_scores({}))
        level, name, detail = sheet_sync.check_scores(self.env2(srv))
        self.assertEqual((level, name), ("pass", "scores sheet"))
        self.assertNotIn(self.RESULTS, detail)
        bad = self.env2(srv)
        bad[sheet_sync.ENV_SCORES_ID] = "wrong-scores-sheet-id-0123456789ab"
        self.assertEqual(sheet_sync.check_scores(bad)[:2], ("FAIL", "scores sheet"))

    def keys_file(self, srv, main, scores):
        path = self.d / "keys.env"
        path.write_text("ANTHROPIC_API_KEY=x\n%s=%s\n%s=%s\n%s=%s\n%s=%s\n%s=%s\n" % (
            sheet_sync.ENV_ID, main, sheet_sync.ENV_SCORES_ID, scores, sheet_sync.ENV_KEY_FILE, self.key, sheet_sync.ENV_API_BASE, srv.url,
            sheet_sync.ENV_TOKEN_URL, srv.token_url), encoding="utf-8")
        return path

    def test_the_sync_command_sends_only_the_parameters_and_cells_tabs_to_the_results_sheet_and_never_the_answers_or_lanes_tabs(self):      # D86
        srv = self.server()
        res = srv.second_sheet(self.RESULTS)
        run = self.run_scored()
        keys = self.keys_file(srv, srv.sheet_id, self.RESULTS)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc1 = sheet_sync.main(["sync", str(run), "--only", "scores", "--keys-file", str(keys)])
            self.assertEqual((sorted(srv.tabs), sorted(res.tabs)), (["r1-by-cell", "r1-scores"], ["r1-cells", "r1-parameters"]))
            rc2 = sheet_sync.main(["sync", str(run), "--only", "answers", "--keys-file", str(keys)])
            rc3 = sheet_sync.main(["sync", str(run), "--keys-file", str(keys)])                # the whole sync
        self.assertEqual((rc1, rc2, rc3), (0, 0, 0))
        self.assertEqual(sorted(srv.tabs), ["r1-answers", "r1-by-cell", "r1-scores"])
        self.assertEqual(sorted(res.tabs), ["r1-cells", "r1-parameters"])                      # no answers tab, no lanes tab, nothing else
        self.assertNotIn(srv.sheet_id, buf.getvalue())
        self.assertNotIn(self.RESULTS, buf.getvalue())

    def test_the_live_sheet_of_a_run_never_reaches_the_results_sheet(self):      # D86: the answers and lanes tabs are written by open_for_run with the Judge sheet's config only
        srv = self.server()
        res = srv.second_sheet(self.RESULTS)
        run = self.d / "run"
        env = self.env2(srv)
        with mock.patch.dict(os.environ, env, clear=True):
            sheet = sheet_sync.open_for_run("on", live=True, run_id="r1", run_dir=run, questions={}, lane_plan={"laneA": [1]}, say=self.said.append,
                                            sleep=lambda s: None, interval=0.05)
            self.assertIsNotNone(sheet)
            sheet.add_answer(rec(1), lane="laneA", wall_s=1.0, pass_no=1)
            sheet.close(None)
        self.assertEqual(sorted(srv.tabs), ["r1-answers", "r1-lanes"])
        self.assertEqual(res.tabs, {})

    def test_the_models_table_goes_to_the_results_sheet_with_the_other_result_tabs_and_never_to_the_judge_sheet(self):      # D91
        srv = self.server()
        res = srv.second_sheet(self.RESULTS)
        run = self.run_scored()
        results = run / "scoring" / "results.json"
        data = json.loads(results.read_text(encoding="utf-8")) if results.exists() else {}
        cell = {"test1": {"index": 40.0}, "test2": {"index": 50.0}, "views": {"graded": {"test2": {"index": 55.0}}, "without_pass_fail": {"test2": {"index": 45.0}}}}
        data.setdefault("summary", {})["cells"] = {"models:anthropic:claude-sonnet-5-5:low": cell, "models:anthropic:claude-sonnet-5-5:high": cell}
        results.write_text(json.dumps(data), encoding="utf-8")
        sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=self.env2(srv), sleep=lambda s: None)
        self.assertEqual(sorted(res.tabs), ["r1-cells", "r1-models", "r1-parameters"])
        self.assertNotIn("r1-models", srv.tabs)
        self.assertEqual(res.tabs["r1-models"][0][0], "model")                                  # the header row, then one row for the one model
        self.assertEqual(len(res.tabs["r1-models"]), 2)                                         # one model (its two levels averaged) beside the run's one real answer
        row = dict(zip(res.tabs["r1-models"][0], res.tabs["r1-models"][1]))
        self.assertEqual((row["model"], row["levels (cells)"], row["answers"], row["scored answers"], row["total averaged score"], row["rank (total averaged score)"]),
                         ("models:anthropic:claude-sonnet-5-5", "low, high", 1, 1, 47.5, 1))
        self.assertTrue(any(line.startswith("  results sheet (separate): ") and "models" in line for line in self.said), self.said)

    def test_route_names_the_results_tabs_and_with_no_judge_sheet_sends_every_other_kind_to_the_one_sheet(self):      # D86, D103: the old two-sheet behaviour
        live, results = object(), object()
        self.assertEqual(sheet_sync.RESULTS_TABS, ("parameters", "cells", "models", "test3"))
        for kind in ("parameters", "cells", "models", "test3"):
            self.assertIs(sheet_sync.route(kind, live, None, results), results, kind)
        for kind in ("answers", "lanes", "scores", "by-cell", "judge-setup", "references", "judge-comparison", "a-tab-kind-added-later", ""):
            self.assertIs(sheet_sync.route(kind, live, None, results), live, kind)
        for kind in ("parameters", "cells", "models", "test3", "scores"):                              # no separate results sheet: everything stays in the one sheet
            self.assertIs(sheet_sync.route(kind, live, None, None), live, kind)

    def test_after_a_fatal_error_the_rest_of_that_sheets_tabs_are_not_tried_and_the_other_sheet_goes_on(self):      # D86
        srv = self.server()
        run = self.run_scored()
        src = run / "scoring"
        (src / "judge_setup.json").write_text(json.dumps({"x": 1}), encoding="utf-8")
        judge, results, calls = object(), object(), []

        def fill(client, tab, header, rows):
            calls.append((tab, client))
            if client is judge:
                raise sheet_sync.SheetError("not_found", "no such sheet")
        with mock.patch.object(sheet_sync, "fill_tab", fill), mock.patch.object(sheet_sync, "setup_rows", return_value=[["a", "b", "c"]]):
            out = sheet_sync.sync_judge_tabs(judge, run, src, "r1", results_client=results)
        self.assertEqual([t for t, c in calls if c is judge], ["r1-judge-setup"])                       # the second Judge sheet tab (by-cell) was not tried
        self.assertEqual([t for t, c in calls if c is results], ["r1-cells", "r1-parameters"])
        self.assertEqual((out["judge-setup"], out["by-cell"]), ("not filled (not_found)", "not filled (not_found)"))
        self.assertTrue(isinstance(out["cells"], int) and isinstance(out["parameters"], int))

    def test_a_dead_sheet_stops_only_its_own_tabs(self):      # D86
        srv = self.server()
        res = srv.second_sheet(self.RESULTS)
        run = self.run_scored()
        good = lambda sid: sheet_sync.SheetClient(sheet_sync.config_from_env({**self.env(srv), sheet_sync.ENV_ID: sid}),     # noqa: E731
                                                  sheet_sync.ServiceAccountAuth(sheet_sync.config_from_env({**self.env(srv), sheet_sync.ENV_ID: sid})), sleep=lambda s: None)
        out = sheet_sync.sync_judge_tabs(good("not-a-sheet-the-fake-knows-0123456789"), run, run / "scoring", "r1", results_client=good(self.RESULTS))
        self.assertEqual(out["by-cell"], "not filled (not_found)")                            # the Judge sheet is dead: its tab fails
        self.assertEqual((sorted(res.tabs), isinstance(out["cells"], int), isinstance(out["parameters"], int)), (["r1-cells", "r1-parameters"], True, True))
        self.assertEqual(srv.tabs, {})

    def test_the_check_command_prints_a_second_line_for_a_separate_scores_sheet(self):
        srv = self.server()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = sheet_sync.main(["check", "--keys-file", str(self.keys_file(srv, srv.sheet_id, "wrong-scores-sheet-id-0123456789ab"))])
        lines = buf.getvalue().splitlines()
        self.assertEqual(rc, 1)                                                           # the scores sheet fails, the answers sheet passes
        self.assertTrue(lines[0].startswith("pass") and "sheet:" in lines[0])
        self.assertTrue(lines[1].startswith("FAIL") and "scores sheet:" in lines[1])

    def test_use_scores_sheet_saves_one_line_in_the_keys_file_checks_it_and_never_prints_the_id(self):
        srv = self.server()
        keys = self.keys_file(srv, self.MAIN, "")
        keys.chmod(0o600)
        before = keys.read_text(encoding="utf-8")
        said: list[str] = []
        rc = sheet_sync.use_scores_sheet("https://docs.google.com/spreadsheets/d/%s/edit?gid=0#gid=0" % srv.sheet_id, keys, say=said.append, sleep=lambda s: None)
        after = keys.read_text(encoding="utf-8")
        self.assertEqual(rc, 0)
        self.assertIn("%s=%s" % (sheet_sync.ENV_SCORES_ID, srv.sheet_id), after)
        self.assertEqual([l for l in after.splitlines() if not l.startswith(sheet_sync.ENV_SCORES_ID)], [l for l in before.splitlines() if not l.startswith(sheet_sync.ENV_SCORES_ID)])
        self.assertEqual(keys.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(srv.sheet_id, " ".join(said))
        self.assertIn("scores sheet", " ".join(said))
        said2: list[str] = []
        self.assertEqual(sheet_sync.use_scores_sheet("same", keys, say=said2.append), 0)
        self.assertEqual(sheet_sync._env_from_keys_file(str(keys)).get(sheet_sync.ENV_SCORES_ID), os.environ.get(sheet_sync.ENV_SCORES_ID))     # the line is empty again: unset
        self.assertNotIn(srv.sheet_id, keys.read_text(encoding="utf-8"))

    def test_use_scores_sheet_refuses_something_that_is_not_a_sheet_and_changes_nothing(self):
        srv = self.server()
        keys = self.keys_file(srv, self.MAIN, "")
        before = keys.read_text(encoding="utf-8")
        said: list[str] = []
        self.assertEqual(sheet_sync.use_scores_sheet("hello there", keys, say=said.append), 1)
        self.assertEqual(keys.read_text(encoding="utf-8"), before)
        self.assertTrue(said[0].startswith("STOPPED"))

    def test_use_scores_sheet_with_a_sheet_the_key_cannot_reach_says_fail(self):
        srv = self.server()
        keys = self.keys_file(srv, self.MAIN, "")
        said: list[str] = []
        self.assertEqual(sheet_sync.use_scores_sheet("unreachable-sheet-id-0123456789abc", keys, say=said.append, sleep=lambda s: None), 1)
        self.assertTrue(any(l.startswith("FAIL") for l in said))


class ThreeSheets(Base):
    """D103 (Lior, 22 Dec 2026): the ANSWERS sheet (BENCHMARK_SHEET_ID) gets only the answers and lanes tabs, the JUDGE sheet (BENCHMARK_JUDGE_SHEET_ID) every other tab, the RESULTS
    sheet (BENCHMARK_SCORES_SHEET_ID) only parameters, cells, models and (D105) test3. The fake serves its own sheet as the answers sheet and two more sheets that cannot see each other's tabs."""
    JUDGE = "judge-sheet-id-0123456789abcdefABCDEF"
    RESULTS = "results-sheet-id-0123456789abcdefABCDEF"

    def env3(self, srv, judge=True, results=True):
        env = self.env(srv)
        if judge:
            env[sheet_sync.ENV_JUDGE_ID] = self.JUDGE
        if results:
            env[sheet_sync.ENV_SCORES_ID] = self.RESULTS
        return env

    def sheets(self):
        srv = self.server()
        return srv, srv.second_sheet(self.JUDGE), srv.second_sheet(self.RESULTS)

    def run_scored(self):
        return ScoresTab.run_with_scores(self)

    def keys3(self, srv, judge=None, results=None):
        path = self.d / "keys3.env"
        lines = ["ANTHROPIC_API_KEY=x", "%s=%s" % (sheet_sync.ENV_ID, srv.sheet_id), "%s=%s" % (sheet_sync.ENV_KEY_FILE, self.key), "%s=%s" % (sheet_sync.ENV_API_BASE, srv.url),
                 "%s=%s" % (sheet_sync.ENV_TOKEN_URL, srv.token_url)]
        if judge:
            lines.append("%s=%s" % (sheet_sync.ENV_JUDGE_ID, judge))
        if results:
            lines.append("%s=%s" % (sheet_sync.ENV_SCORES_ID, results))
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def test_route_sends_live_kinds_to_the_answers_sheet_results_kinds_to_the_results_sheet_and_every_other_kind_to_the_judge_sheet(self):
        live, judge, results = object(), object(), object()
        self.assertEqual(sheet_sync.LIVE_TABS, ("answers", "lanes"))
        for kind in ("answers", "lanes"):
            self.assertIs(sheet_sync.route(kind, live, judge, results), live, kind)
        for kind in ("parameters", "cells", "models", "test3"):
            self.assertIs(sheet_sync.route(kind, live, judge, results), results, kind)
        for kind in ("scores", "by-cell", "judge-setup", "references", "judge-comparison", "a-tab-kind-added-later", "probes", ""):         # a kind that is not listed: the judge sheet, never live or results
            self.assertIs(sheet_sync.route(kind, live, judge, results), judge, kind)
            self.assertIs(sheet_sync.route(kind, live, judge, None), judge, kind)

    def test_route_falls_back_when_a_sheet_is_not_set(self):
        live, judge, results = object(), object(), object()
        for kind in ("scores", "by-cell", "judge-setup", "references", "judge-comparison", "a-tab-kind-added-later"):
            self.assertIs(sheet_sync.route(kind, live, None, results), live, kind)              # no judge sheet: as before D103, the answers sheet
        for kind in ("parameters", "cells", "models"):
            self.assertIs(sheet_sync.route(kind, live, judge, None), judge, kind)               # no results sheet: the results tabs go with the judge tabs
            self.assertIs(sheet_sync.route(kind, live, None, None), live, kind)
        for kind in ("answers", "lanes"):
            self.assertIs(sheet_sync.route(kind, live, None, None), live, kind)
            self.assertIs(sheet_sync.route(kind, live, judge, results), live, kind)

    def test_the_states_compare_the_judge_sheet_with_the_answers_sheet_and_the_results_sheet_with_where_the_judge_tabs_go(self):
        a, b, c = "abcdefghijklmnop", "qrstuvwxyz0123456", "ABCDEFGHIJKLMNOPQ"
        E, J, S = sheet_sync.ENV_ID, sheet_sync.ENV_JUDGE_ID, sheet_sync.ENV_SCORES_ID
        self.assertEqual(sheet_sync.judge_sheet_state({}), "none")
        self.assertEqual(sheet_sync.judge_sheet_state({E: a}), "same")
        self.assertEqual(sheet_sync.judge_sheet_state({E: a, J: b}), "separate")
        self.assertEqual(sheet_sync.judge_sheet_state({E: a, J: "https://docs.google.com/spreadsheets/d/%s/edit#gid=0" % a}), "same")
        self.assertEqual(sheet_sync.judge_sheet_state({E: a, J: " "}), "same")                                   # a blank line in the keys file is not a sheet
        self.assertEqual(sheet_sync.judge_sheet_state({J: b}), "separate")
        self.assertEqual(sheet_sync.scores_sheet_state({E: a, J: b, S: c}), "separate")                          # three different sheets
        self.assertEqual(sheet_sync.scores_sheet_state({E: a, J: b, S: b}), "same")                              # the results tabs go with the judge tabs
        self.assertEqual(sheet_sync.scores_sheet_state({E: a, J: b, S: a}), "separate")                          # equal to the answers sheet, but the judge tabs go elsewhere
        self.assertEqual(sheet_sync.scores_sheet_state({E: a, J: b}), "same")
        self.assertEqual(sheet_sync.scores_sheet_state({E: a, S: a}), "same")                                    # the D81 two-sheet cases still hold
        self.assertEqual(sheet_sync.scores_sheet_state({E: a, S: c}), "separate")

    def test_the_judge_config_is_the_judge_sheet_when_set_else_the_answers_sheet_with_the_same_key(self):
        srv = self.server()
        env = self.env3(srv)
        jc, main = sheet_sync.judge_config_from_env(env), sheet_sync.config_from_env(env)
        self.assertEqual((jc.sheet_id, main.sheet_id), (self.JUDGE, srv.sheet_id))
        self.assertEqual((jc.key_file, jc.api_base, jc.token_url), (main.key_file, main.api_base, main.token_url))
        self.assertEqual(sheet_sync.scores_config_from_env(env).sheet_id, self.RESULTS)
        env.pop(sheet_sync.ENV_SCORES_ID)
        self.assertEqual(sheet_sync.scores_config_from_env(env).sheet_id, self.JUDGE)           # no results sheet: it falls back to the judge sheet
        env.pop(sheet_sync.ENV_JUDGE_ID)
        self.assertEqual(sheet_sync.judge_config_from_env(env).sheet_id, srv.sheet_id)
        self.assertIsNone(sheet_sync.judge_config_from_env({}))
        env[sheet_sync.ENV_JUDGE_ID] = "not a sheet id!"
        with self.assertRaises(sheet_sync.SheetError) as ctx:
            sheet_sync.judge_config_from_env(env)
        self.assertIn(sheet_sync.ENV_JUDGE_ID, ctx.exception.message)                              # the message names the right setting

    def test_the_score_stage_sends_the_judge_tabs_to_the_judge_sheet_the_results_tabs_to_the_results_sheet_and_nothing_to_the_answers_sheet(self):
        srv, judge, results = self.sheets()
        run = self.run_scored()
        info = sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=self.env3(srv), sleep=lambda s: None)
        self.assertEqual((info["rows_sent"], info["scores_tab"], info["stopped"], info["scores_sheet"], info["judge_sheet"]), (11, "r1-scores", "", "separate", "separate"))
        self.assertEqual(sorted(judge.tabs), ["r1-by-cell", "r1-scores"])
        self.assertEqual(sorted(results.tabs), ["r1-cells", "r1-parameters"])
        self.assertEqual(srv.tabs, {})                                                        # the answers sheet got nothing from the score stage
        self.assertEqual(self.said[0], "  scores tab: 11 row(s) sent to the judge sheet")
        raw = (run / "run.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(raw)["sheet_scores"]["judge_sheet"], "separate")
        for bad in (srv.sheet_id, self.JUDGE, self.RESULTS, str(self.key), "iam.gserviceaccount"):
            self.assertNotIn(bad, raw + " ".join(self.said))

    def test_without_a_judge_setting_the_judge_tabs_go_to_the_answers_sheet_as_before_and_no_word_is_added(self):
        srv = self.server()
        results = srv.second_sheet(self.RESULTS)
        run = self.run_scored()
        info = sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=self.env3(srv, judge=False), sleep=lambda s: None)
        self.assertNotIn("judge_sheet", info)
        self.assertEqual(sorted(srv.tabs), ["r1-by-cell", "r1-scores"])
        self.assertEqual(sorted(results.tabs), ["r1-cells", "r1-parameters"])
        self.assertEqual(self.said[0], "  scores tab: 11 row(s) sent to the live sheet")

    def test_with_a_judge_sheet_and_no_results_sheet_the_results_tabs_go_with_the_judge_tabs(self):
        srv, judge, results = self.sheets()
        run = self.run_scored()
        sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=self.env3(srv, results=False), sleep=lambda s: None)
        self.assertEqual(sorted(judge.tabs), ["r1-by-cell", "r1-cells", "r1-parameters", "r1-scores"])
        self.assertEqual((srv.tabs, results.tabs), ({}, {}))

    def test_a_judge_sheet_that_does_not_exist_is_reported_and_its_tabs_do_not_fall_back_to_the_answers_sheet(self):
        srv = self.server()
        results = srv.second_sheet(self.RESULTS)                                              # the judge id is NOT registered with the fake: it answers 404 to it
        run = self.run_scored()
        info = sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=self.env3(srv), sleep=lambda s: None)
        self.assertEqual(info["stopped"], "not_found")
        self.assertEqual(srv.tabs, {})                                                        # nothing reached the answers sheet
        self.assertEqual(results.tabs, {})
        self.assertIn("SCORES TAB NOT FILLED (not_found)", self.said[-1])

    def test_the_judge_comparison_goes_to_the_judge_sheet_only(self):
        srv, judge, results = self.sheets()
        run = self.d / "run"
        answer_store.AnswerStore(run).append(rec(1))
        info = sheet_sync.push_judge_comparison("auto", live=True, run_dir=run, rows=[["measure", "a", "b"]], say=self.said.append, env=self.env3(srv), sleep=lambda s: None)
        self.assertEqual((info["stopped"], info["rows_sent"]), ("", 1))
        self.assertEqual(list(judge.tabs), ["r1-judge-comparison"])
        self.assertEqual((srv.tabs, results.tabs), ({}, {}))
        self.assertIn("judge sheet", self.said[0])

    def test_the_live_sheet_of_a_run_writes_only_the_answers_and_lanes_tabs_to_the_answers_sheet(self):
        srv, judge, results = self.sheets()
        run = self.d / "run"
        with mock.patch.dict(os.environ, self.env3(srv), clear=True):
            sheet = sheet_sync.open_for_run("on", live=True, run_id="r1", run_dir=run, questions={}, lane_plan={"laneA": [1]}, say=self.said.append,
                                            sleep=lambda s: None, interval=0.05)
            self.assertIsNotNone(sheet)
            sheet.add_answer(rec(1), lane="laneA", wall_s=1.0, pass_no=1)
            sheet.close(None)
        self.assertEqual(sorted(srv.tabs), ["r1-answers", "r1-lanes"])
        self.assertEqual((judge.tabs, results.tabs), ({}, {}))

    def test_the_sync_command_sends_every_tab_where_route_says(self):
        srv, judge, results = self.sheets()
        run = self.run_scored()
        keys = self.keys3(srv, self.JUDGE, self.RESULTS)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc1 = sheet_sync.main(["sync", str(run), "--only", "scores", "--keys-file", str(keys)])
            self.assertEqual((srv.tabs, sorted(judge.tabs), sorted(results.tabs)), ({}, ["r1-by-cell", "r1-scores"], ["r1-cells", "r1-parameters"]))
            rc2 = sheet_sync.main(["sync", str(run), "--only", "answers", "--keys-file", str(keys)])
            rc3 = sheet_sync.main(["sync", str(run), "--keys-file", str(keys)])                # the whole sync
        self.assertEqual((rc1, rc2, rc3), (0, 0, 0))
        self.assertEqual(sorted(srv.tabs), ["r1-answers"])                                   # the answers sheet: the answers tab only
        self.assertEqual(sorted(judge.tabs), ["r1-by-cell", "r1-scores"])
        self.assertEqual(sorted(results.tabs), ["r1-cells", "r1-parameters"])
        for bad in (srv.sheet_id, self.JUDGE, self.RESULTS):
            self.assertNotIn(bad, buf.getvalue())

    def test_the_sync_command_sends_the_references_tab_to_the_judge_sheet_only(self):
        srv, judge, results = self.sheets()
        run = self.run_scored()
        refs = self.d / "frozen-refs"
        refs.mkdir()
        keys = self.keys3(srv, self.JUDGE, self.RESULTS)
        row = ["q1", "kind", "item1", "recipe", "(hidden)", 1, "", "", "", "abc123"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), mock.patch.object(sheet_sync, "reference_rows", return_value=[row]):
            rc = sheet_sync.main(["sync", str(run), "--only", "references", "--references-dir", str(refs), "--keys-file", str(keys)])
        self.assertEqual(rc, 0)
        self.assertEqual((srv.tabs, sorted(judge.tabs), results.tabs), ({}, ["r1-references"], {}))              # D103: references are a judge tab (neither live nor results)
        self.assertIn("1 row(s) to the references tab", buf.getvalue())

    def write_test3(self, run):
        """A small test3.json as benchmark/test3.py writes it: numbers, cell ids and parameter ids only."""
        doc = {"name": "Test 3 (evidence profile)", "test3_version": "test3-1", "factors_version": "v0.1", "factors_sha256": "a" * 64, "base_weights_version": "v0.2",
               "base_weights_sha256": "b" * 64, "test3_weights_sha256": "c" * 64, "matches_official_test2": True, "weights_same_as_score_stage": True,
               "ceiling_parameters": ["QN-S1"], "meaning": "how to read it", "factors": {"QN-S2": 1.5, "QN-S3": 1.0}, "why": {"QN-S2": "a stated reason"},
               "cells": {"meatcode:oracle:graph:x": {"answers": 3, "test3": {"index": 61.2, "interval_95": [55.0, 66.0]}, "rank_test3": 1, "rank_test2": 2,
                                                      "test2_index": 58.0, "test1_index": 50.0, "rank_test1": 1, "spread_sd": 2.5, "questions_with_repetitions": 2,
                                                      "source_overlap_pct": 40.0},
                         "baseline:m:one:high": {"answers": 3, "test3": {"index": 40.0, "interval_95": [30.0, 50.0]}, "rank_test3": 2, "rank_test2": 1,
                                                 "test2_index": 59.0, "test1_index": 49.0, "rank_test1": 2}},
               "sensitivity": {"draws": 100, "seed": "s", "first_share_pct": {"meatcode:oracle:graph:x": 80.0}, "median_rank": {"meatcode:oracle:graph:x": 1},
                               "best_meatcode_beats_pct": {"baseline:m:one:high": 91.0}}}
        out = Path(run) / "test3"
        out.mkdir(exist_ok=True)
        (out / "test3.json").write_text(json.dumps(doc), encoding="utf-8")
        return doc

    def test_the_test3_tab_goes_to_the_results_sheet_only_and_a_second_push_never_doubles_a_row(self):          # D105
        srv, judge, results = self.sheets()
        run = self.run_scored()
        self.write_test3(run)
        for _ in range(2):
            info = sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=self.env3(srv), sleep=lambda s: None)
        self.assertEqual(info["stopped"], "")
        self.assertEqual(sorted(results.tabs), ["r1-cells", "r1-parameters", "r1-test3"])
        self.assertEqual(sorted(judge.tabs), ["r1-by-cell", "r1-scores"])                                         # never the judge sheet
        self.assertEqual(srv.tabs, {})                                                                            # never the answers sheet
        header, rows = results.tabs["r1-test3"][0], results.tabs["r1-test3"][1:]
        from benchmark import test3 as test3_mod
        want_header, want_rows = test3_mod.tab_rows(run)
        self.assertEqual(header, want_header)
        self.assertEqual(len(rows), len(want_rows))                                                              # twice pushed, once present
        self.assertEqual(rows[0][0], "meatcode:oracle:graph:x")
        self.assertTrue(any("test3 %d" % len(want_rows) in line for line in self.said), self.said)              # the count in the results-sheet line

    def test_no_test3_file_means_no_test3_tab_and_nothing_else_changes(self):                                    # D105
        srv, judge, results = self.sheets()
        run = self.run_scored()
        sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=self.env3(srv), sleep=lambda s: None)
        self.assertEqual(sorted(results.tabs), ["r1-cells", "r1-parameters"])
        self.assertEqual(sorted(judge.tabs), ["r1-by-cell", "r1-scores"])

    def test_test3_goes_with_the_other_judge_tabs_when_there_is_no_separate_results_sheet(self):                  # D105 back-compat
        srv, judge, results = self.sheets()
        run = self.run_scored()
        self.write_test3(run)
        sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=self.env3(srv, results=False), sleep=lambda s: None)
        self.assertIn("r1-test3", judge.tabs)
        self.assertEqual((srv.tabs, results.tabs), ({}, {}))

    def test_the_test3_tab_is_not_part_of_the_models_tab_and_holds_no_text_of_a_question_or_an_answer(self):     # D105 (D91 stays)
        self.assertNotIn("Test 3", " ".join(sheet_sync.MODELS_HEADER))
        srv, judge, results = self.sheets()
        run = self.run_scored()
        self.write_test3(run)
        answers = answer_store.latest_rows(answer_store.read_jsonl(answer_store.answers_path(run)))
        score_lines = answer_store.read_jsonl(run / "scoring" / "scores.jsonl")
        summary = sheet_sync._read_json(run / "scoring" / "results.json")
        with_file = sheet_sync.model_rows(answers, score_lines, summary)
        (run / "test3" / "test3.json").unlink()
        self.assertEqual(sheet_sync.model_rows(answers, score_lines, summary), with_file)                         # the models rows do not read the test3 file
        self.assertFalse([h for h in sheet_sync.MODELS_HEADER if "test 3" in h.lower() or "test3" in h.lower()])
        self.write_test3(run)
        sheet_sync.push_scores("auto", live=True, run_dir=run, say=self.said.append, env=self.env3(srv), sleep=lambda s: None)
        flat = json.dumps(results.tabs["r1-test3"])
        for bad in (srv.sheet_id, self.JUDGE, self.RESULTS, "total averaged"):
            self.assertNotIn(bad, flat)

    def test_a_live_tab_kind_can_never_be_filled_as_a_judge_tab(self):
        srv, judge, results = self.sheets()
        run = self.run_scored()
        with mock.patch.object(sheet_sync, "LIVE_TABS", ("answers", "lanes", "cells")):
            with self.assertRaises(ValueError):
                sheet_sync.sync_judge_tabs(self.client(srv), run, run / "scoring", "r1", results_client=None)

    def test_the_keys_file_reader_takes_the_judge_line_too(self):
        srv = self.server()
        keys = self.keys3(srv, self.JUDGE, self.RESULTS)
        env = sheet_sync._env_from_keys_file(str(keys))
        self.assertEqual((env[sheet_sync.ENV_JUDGE_ID], env[sheet_sync.ENV_SCORES_ID]), (self.JUDGE, self.RESULTS))

    # ---------------------------------------------------------------------------------------------------- the free checks
    def test_check_judge_is_silent_for_one_sheet_and_checks_the_separate_one_in_words(self):
        srv, judge, results = self.sheets()
        self.assertIsNone(sheet_sync.check_judge(self.env(srv)))
        self.assertIsNone(sheet_sync.check_judge({}))
        level, name, detail = sheet_sync.check_judge(self.env3(srv, results=False))
        self.assertEqual((level, name), ("pass", "judge sheet"))
        self.assertNotIn(self.JUDGE, detail)
        bad = self.env3(srv, results=False)
        bad[sheet_sync.ENV_JUDGE_ID] = "wrong-judge-sheet-id-0123456789abc"
        self.assertEqual(sheet_sync.check_judge(bad)[:2], ("FAIL", "judge sheet"))

    def test_check_says_answers_sheet_when_there_is_more_than_one_sheet_and_plain_sheet_when_there_is_one(self):
        srv, judge, results = self.sheets()
        self.assertEqual(sheet_sync.check(self.env(srv))[:2], ("pass", "sheet"))
        self.assertEqual(sheet_sync.check(self.env3(srv))[:2], ("pass", "answers sheet"))
        self.assertEqual(sheet_sync.check(self.env3(srv, results=False))[:2], ("pass", "answers sheet"))
        gone = self.env3(srv)
        gone[sheet_sync.ENV_ID] = "wrong-answers-sheet-id-0123456789ab"
        self.assertEqual(sheet_sync.check(gone)[:2], ("FAIL", "answers sheet"))

    def test_the_check_command_prints_one_line_per_sheet_and_names_the_failing_one(self):
        srv, judge, results = self.sheets()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = sheet_sync.main(["check", "--keys-file", str(self.keys3(srv, self.JUDGE, self.RESULTS))])
            bad = sheet_sync.main(["check", "--keys-file", str(self.keys3(srv, "wrong-judge-sheet-id-0123456789abc", self.RESULTS))])
        lines = buf.getvalue().splitlines()
        self.assertEqual((ok, bad), (0, 1))
        self.assertEqual([l.split(":")[0] for l in lines[:3]], ["pass  answers sheet", "pass  judge sheet", "pass  scores sheet"])
        self.assertEqual([l.split(":")[0] for l in lines[3:]], ["pass  answers sheet", "FAIL  judge sheet", "pass  scores sheet"])
        for secret in (srv.sheet_id, self.JUDGE, self.RESULTS, "wrong-judge-sheet-id"):
            self.assertNotIn(secret, buf.getvalue())

    # ---------------------------------------------------------------------------------------------------- use-judge-sheet
    def test_use_judge_sheet_saves_one_line_in_the_keys_file_checks_it_and_never_prints_the_id(self):
        srv = self.server()
        keys = self.keys3(srv)
        keys.chmod(0o600)
        before = keys.read_text(encoding="utf-8")
        said: list[str] = []
        judge = srv.second_sheet(self.JUDGE)
        rc = sheet_sync.use_judge_sheet("https://docs.google.com/spreadsheets/d/%s/edit?gid=0#gid=0" % self.JUDGE, keys, say=said.append, sleep=lambda s: None)
        after = keys.read_text(encoding="utf-8")
        self.assertEqual(rc, 0)
        self.assertIn("%s=%s" % (sheet_sync.ENV_JUDGE_ID, self.JUDGE), after)
        self.assertEqual([l for l in after.splitlines() if not l.startswith(sheet_sync.ENV_JUDGE_ID)], [l for l in before.splitlines() if not l.startswith(sheet_sync.ENV_JUDGE_ID)])
        self.assertEqual(keys.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(self.JUDGE, " ".join(said))
        self.assertIn("judge sheet", " ".join(said))
        said2: list[str] = []
        self.assertEqual(sheet_sync.use_judge_sheet("same", keys, say=said2.append), 0)
        self.assertNotIn(self.JUDGE, keys.read_text(encoding="utf-8"))
        self.assertIn("answers sheet", " ".join(said2))

    def test_use_judge_sheet_refuses_something_that_is_not_a_sheet_and_a_sheet_the_key_cannot_reach_says_fail(self):
        srv = self.server()
        keys = self.keys3(srv)
        before = keys.read_text(encoding="utf-8")
        said: list[str] = []
        self.assertEqual(sheet_sync.use_judge_sheet("hello there", keys, say=said.append), 1)
        self.assertEqual(keys.read_text(encoding="utf-8"), before)
        self.assertTrue(said[0].startswith("STOPPED"))
        said2: list[str] = []
        self.assertEqual(sheet_sync.use_judge_sheet("unreachable-sheet-id-0123456789abc", keys, say=said2.append, sleep=lambda s: None), 1)
        self.assertTrue(any(l.startswith("FAIL") for l in said2))


class NothingLeaks(Base):
    def test_no_sheet_id_key_path_or_key_text_in_anything_the_pusher_prints_or_stores(self):
        pem_body = "".join(json.loads(self.key.read_text())["private_key"].splitlines()[1:-1])
        fragments = [pem_body[30:70], str(self.key)]
        for mode in ("ok", "forbidden", "server_error", "bad_key"):
            srv = self.server(mode=mode)
            said: list[str] = []
            p = sheet_sync.SheetPusher(self.client(srv, attempts=2), "r1", self.d / ("run-" + mode), mode="live", questions={}, lane_plan={"A": [1]},
                                       interval=0.05, max_failures=2, say=said.append)
            p.start()
            p.add_answer(rec(1), lane="A")
            info = p.close()
            blob = " ".join(said) + json.dumps(info) + "".join(f.read_text() for f in (self.d / ("run-" + mode)).glob("*") if f.is_file())
            for bad in fragments + [srv.sheet_id]:
                self.assertNotIn(bad, blob, mode)

    def test_the_public_files_contain_nothing_the_auto_commit_would_refuse(self):
        bench = Path(__file__).resolve().parents[1]
        for name in ("sheet_sync.py", "fakes.py", "tests/test_sheet_sync.py", "connect.py", "run_pilot.py", "full_run.py"):
            data = (bench / name).read_bytes()
            self.assertIsNone(SECRET_HEADER.search(data), name)
            self.assertIsNone(re.search(rb"sk-[A-Za-z0-9]{32,}|AIza[0-9A-Za-z_-]{30,}", data), name)

    def test_the_package_never_holds_a_keys_file_or_the_service_account_key(self):
        paths = [p for _, p, _, _ in build_package.FILES]
        for p in paths:
            low = p.lower()
            self.assertFalse(low.endswith(".env") or "benchmark_keys" in low or "sheets_key" in low or "service_account" in low, p)
        self.assertIn("benchmark/sheet_sync.py", paths)
        self.assertIn("benchmark/tests/test_sheet_sync.py", paths)


if __name__ == "__main__":
    unittest.main()
