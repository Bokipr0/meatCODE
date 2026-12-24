# Last updated: 2026-12-24 16:44 UTC · Claude (Sonnet 5.5, advisory) · 7 tests for freeze --allow-mixed · earlier 2026-12-21 14:48 UTC · Claude (Sonnet 5.5, advisory) · D73: freeze tests added (66); earlier 14:03 UTC D69 filter tests; first written 13:44 UTC: tests of the keyword condenser, the rig patch and the adapter hooks
"""Run:  /usr/local/bin/python3 -B -m unittest benchmark.tests.test_condenser   (from the repo root)

The condenser (benchmark/condenser.py), the local rig's patch (benchmark/tools/rig_condense.py) and the Oracle adapter's use of both, on fakes only:
no network, no key, no cost. All text is synthetic."""
import importlib.util
import json
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import condenser as cd
from benchmark.fakes import FAKE_TERMS, FakeAnthropicClient, FakeAPIError, FakeCondenserClient, FakeOracleServer, condenser_message
from benchmark.oracle_adapter import OracleAdapter, OracleCell, OracleClient

TOKEN = "t" * 40
QUESTION = "How does a synthetic zorbylene-7 change thiol release in heated ribose cysteine model systems?"
TERMS = ["zorbylene-7", "thiol release", "ribose", "cysteine", "model system", "heated"]      # every word is a word of QUESTION


def load_rig():
    spec = importlib.util.spec_from_file_location("rig_condense_under_test", Path(__file__).resolve().parents[1] / "tools" / "rig_condense.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def client_returning(*replies):
    return FakeAnthropicClient(responses=[r if isinstance(r, (dict, Exception)) else condenser_message(r) for r in replies])


class CondenserCase(unittest.TestCase):
    def condenser(self, *replies, **kw):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        client = client_returning(*replies)
        c = cd.Condenser(client, tmp, sleep=lambda s: None, **kw)
        c.tmp, c.fake = tmp, client
        return c


class CleaningTests(unittest.TestCase):
    def test_a_term_can_never_negate_phrase_or_group(self):
        self.assertEqual(cd.clean_term('-"Off-Flavor" (beef)!'), "off-flavor beef")
        self.assertEqual(cd.clean_term("  Thiol   Release "), "thiol release")
        self.assertEqual(cd.clean_term("2-methyl-3-furanthiol"), "2-methyl-3-furanthiol")
        self.assertEqual(len(cd.clean_term("a" * 200)), cd.MAX_TERM_CHARS)

    def test_terms_are_distinct_and_a_bare_operator_word_is_not_a_term(self):
        self.assertEqual(cd.clean_terms(["Ribose", "ribose", "OR", "and", "", None, "cysteine"]), ["ribose", "cysteine"])
        self.assertEqual(cd.clean_terms("not a list"), [])

    def test_the_reply_is_read_from_the_first_json_object_and_nothing_else_passes(self):
        self.assertEqual(cd.parse_reply('Here: {"terms": ["A", "b"]} done'), ["a", "b"])
        for bad in ("no json at all", "{not json}", '{"other": []}', '{"terms": "x"}', "["):
            with self.assertRaises(cd.CondenserError):
                cd.parse_reply(bad)

    def test_the_filter_keeps_question_words_in_any_plural_or_ing_ed_form_and_drops_the_rest_with_a_record(self):
        q = "How do thiols form in cooked model systems while heating beef?"
        kept, words, terms = cd.filter_to_question(
            ["thiol", "model system", "cook meat", "heated beef", "gc-olfactometry", "flavour compounds", "solvent assisted evaporation", "thiols"], q)
        self.assertEqual(kept, ["thiol", "model system", "cook", "heated beef", "thiols"])
        self.assertEqual(words, ["meat", "gc-olfactometry", "flavour", "compounds", "solvent", "assisted", "evaporation"])
        self.assertEqual(terms, ["gc-olfactometry", "flavour compounds", "solvent assisted evaporation"])

    def test_two_terms_that_become_the_same_text_after_the_filter_are_kept_once(self):
        kept, words, terms = cd.filter_to_question(["beef flavour", "beef", "tasty beef"], "What drives the aroma of beef?")
        self.assertEqual(kept, ["beef"])
        self.assertEqual(words, ["flavour", "tasty"])
        self.assertEqual(terms, [])

    def test_a_british_spelling_or_a_synonym_is_not_a_question_word(self):
        self.assertEqual(cd.filter_to_question(["flavour"], "What is the flavor of beef?")[0], [])
        self.assertEqual(cd.filter_to_question(["flavor", "beef"], "What is the flavor of beef?")[0], ["flavor", "beef"])

    def test_a_hyphenated_word_stays_when_the_question_has_it_or_all_its_parts(self):
        q = "Is HS-SPME alone enough for aroma-active compounds, and what about solid phase work?"
        self.assertEqual(cd.filter_to_question(["hs-spme", "aroma-active", "solid-phase", "solid-state"], q)[0], ["hs-spme", "aroma-active", "solid-phase"])

    def test_the_prompt_says_question_words_only_and_the_hash_follows_the_filter(self):
        self.assertIn("Use only words that appear in the question", cd.SYSTEM_PROMPT)
        self.assertIn("removes every word that is not in it", cd.SYSTEM_PROMPT)
        before = cd.prompt_sha256()
        with mock.patch.object(cd, "FILTER", cd.FILTER + " (v2)"):
            self.assertNotEqual(cd.prompt_sha256(), before)

    def test_the_prompt_is_generic_and_its_hash_follows_its_text(self):
        for word in ("zorbylene", "ribose", "cysteine", "thiol"):                      # no word of any question is in the public prompt text
            self.assertNotIn(word, (cd.SYSTEM_PROMPT + cd.USER_TEMPLATE).lower())
        before = cd.prompt_sha256()
        with mock.patch.object(cd, "SYSTEM_PROMPT", cd.SYSTEM_PROMPT + " "):
            self.assertNotEqual(cd.prompt_sha256(), before)
        self.assertEqual(cd.prompt_sha256(), before)

    def test_cost_is_the_haiku_price_on_the_reported_tokens(self):
        self.assertAlmostEqual(cd.cost_usd("claude-haiku-5-5", {"input_tokens": 420, "output_tokens": 60}), (420 * 0.10 + 60 * 0.50) / 1e6, places=9)
        self.assertEqual(cd.cost_usd("unknown", {"input_tokens": 1}), 0.0)


class CondenserTests(CondenserCase):
    def test_one_call_per_question_with_the_pinned_settings_and_nothing_else_in_the_request(self):
        c = self.condenser(TERMS)
        got = c.terms_for("q1", QUESTION)
        (req,) = c.fake.messages.requests
        self.assertEqual((req["model"], req["output_config"], req["thinking"], req["system"]), ("claude-haiku-5-5", {"effort": "low"}, {"type": "disabled"}, cd.SYSTEM_PROMPT))
        self.assertEqual(req["messages"], [{"role": "user", "content": "QUESTION:\n" + QUESTION}])
        self.assertTrue({"temperature", "top_p", "top_k", "tools"}.isdisjoint(req))           # the current models reject sampling parameters
        self.assertEqual(got.terms, tuple(TERMS))
        self.assertEqual(got.query, " ".join(TERMS))
        self.assertFalse(got.from_cache)
        self.assertAlmostEqual(got.cost_usd, (420 * 0.10 + 60 * 0.50) / 1e6, places=9)

    def test_the_second_ask_and_a_resumed_run_use_the_saved_result_not_a_new_call(self):
        c = self.condenser(TERMS)
        first = c.terms_for("q1", QUESTION)
        again = c.terms_for("q1", QUESTION)
        resumed = cd.Condenser(FakeAnthropicClient(responses=[]), c.tmp).terms_for("q1", QUESTION)       # an empty fake: any call would raise IndexError
        self.assertEqual(len(c.fake.messages.requests), 1)
        self.assertEqual((again.terms, resumed.terms, resumed.from_cache), (first.terms, first.terms, True))
        saved = json.loads((c.tmp / "condenser" / "q1.json").read_text(encoding="utf-8"))
        self.assertEqual((saved["terms"], saved["query_sha256"], saved["n_terms"], saved["model"], saved["prompt_sha256"]),
                         (TERMS, first.query_sha256, 6, "claude-haiku-5-5", cd.prompt_sha256()))
        self.assertEqual((saved["terms_raw"], saved["dropped_words"], saved["dropped_terms"]), (TERMS, [], []))

    def test_two_threads_asking_the_same_question_make_one_call(self):
        c = self.condenser(TERMS)
        out = []
        threads = [threading.Thread(target=lambda: out.append(c.terms_for("q1", QUESTION).terms)) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(c.fake.messages.requests), 1)
        self.assertEqual(out, [tuple(TERMS)] * 4)

    def test_a_run_folder_never_mixes_questions_prompts_or_models(self):
        c = self.condenser(TERMS)
        c.terms_for("q1", QUESTION)
        with self.assertRaises(cd.CondenserError):
            cd.Condenser(FakeAnthropicClient(responses=[]), c.tmp).terms_for("q1", QUESTION + " changed")
        with mock.patch.object(cd, "SYSTEM_PROMPT", cd.SYSTEM_PROMPT + " more"), self.assertRaises(cd.CondenserError):
            cd.Condenser(FakeAnthropicClient(responses=[]), c.tmp).terms_for("q1", QUESTION)
        with mock.patch.dict(cd.PRICES_USD_PER_MTOK, {"claude-other": (1.0, 1.0)}), self.assertRaises(cd.CondenserError):
            cd.Condenser(FakeAnthropicClient(responses=[]), c.tmp, model="claude-other").terms_for("q1", QUESTION)

    def test_too_few_terms_get_one_more_ask_and_two_bad_asks_fail_without_a_file(self):
        c = self.condenser(["a", "b"], TERMS)
        self.assertEqual(c.terms_for("q1", QUESTION).terms, tuple(TERMS))
        self.assertEqual(len(c.fake.messages.requests), 2)
        self.assertIn("between 6 and 10", c.fake.messages.requests[1]["messages"][0]["content"])
        saved = json.loads((c.tmp / "condenser" / "q1.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["attempts"], 2)
        self.assertAlmostEqual(saved["cost_usd"], 2 * (420 * 0.10 + 60 * 0.50) / 1e6, places=9)      # both asks are paid
        c2 = self.condenser(["a", "b"], ["c"])
        with self.assertRaises(cd.CondenserError) as ctx:
            c2.terms_for("q2", QUESTION)
        self.assertFalse((c2.tmp / "condenser" / "q2.json").exists())
        self.assertNotIn("zorbylene", str(ctx.exception))

    def test_the_saved_file_keeps_the_models_list_the_kept_list_and_what_the_filter_dropped(self):
        raw = TERMS + ["maillard", "flavour"]
        c = self.condenser(raw)
        got = c.terms_for("q1", QUESTION)
        saved = json.loads((c.tmp / "condenser" / "q1.json").read_text(encoding="utf-8"))
        self.assertEqual((saved["terms_raw"], saved["terms"], saved["dropped_words"], saved["dropped_terms"]), (raw, TERMS, ["maillard", "flavour"], ["maillard", "flavour"]))
        self.assertEqual((got.terms, got.dropped_words, got.query), (tuple(TERMS), ("maillard", "flavour"), " ".join(TERMS)))
        self.assertEqual(saved["query_sha256"], cd.sha256_text(" ".join(TERMS)))
        self.assertEqual(c.summary(with_terms=True)["questions"]["q1"]["dropped_words"], ["maillard", "flavour"])
        self.assertEqual(c.summary()["questions"]["q1"]["dropped_words_n"], 2)
        self.assertEqual(got.record_fields()["retrieval_terms_dropped_words_n"], 2)

    def test_a_list_the_filter_leaves_too_short_gets_the_second_ask_and_then_an_error(self):
        mostly_added = ["maillard", "flavour", "aroma", "odour", "zorbylene-7", "thiol"]      # two question words left
        c = self.condenser(mostly_added, TERMS)
        self.assertEqual(c.terms_for("q1", QUESTION).terms, tuple(TERMS))
        self.assertIn("using only words of the question", c.fake.messages.requests[1]["messages"][0]["content"])
        c2 = self.condenser(mostly_added, mostly_added)
        with self.assertRaises(cd.CondenserError) as ctx:
            c2.terms_for("q1", QUESTION)
        self.assertIn("question-words filter", str(ctx.exception))

    def test_a_transient_error_is_retried_a_hard_one_stops_and_neither_message_holds_the_question(self):
        c = self.condenser(FakeAPIError(529), TERMS)
        self.assertEqual(c.terms_for("q1", QUESTION).terms, tuple(TERMS))
        c2 = self.condenser(FakeAPIError(400, "bad request about zorbylene-7"))
        with self.assertRaises(cd.CondenserError) as ctx:
            c2.terms_for("q1", QUESTION)
        self.assertIn("HTTP 400", str(ctx.exception))
        self.assertNotIn("zorbylene", str(ctx.exception))
        self.assertEqual(len(c2.fake.messages.requests), 1)

    def test_a_cut_off_or_refused_reply_is_an_error_never_a_partial_list(self):
        for stop in ("max_tokens", "refusal"):
            msg = condenser_message(TERMS)
            msg["stop_reason"] = stop
            with self.assertRaises(cd.CondenserError):
                self.condenser(msg).terms_for("q1", QUESTION)

    def test_an_empty_question_is_refused_before_any_call(self):
        c = self.condenser(TERMS)
        with self.assertRaises(cd.CondenserError):
            c.terms_for("q1", "   ")
        self.assertEqual(c.fake.messages.requests, [])

    def test_what_may_travel_in_a_record_or_a_trace_holds_no_term(self):
        got = self.condenser(TERMS).terms_for("q1", QUESTION)
        text = json.dumps(got.record_fields())
        for term in TERMS:
            self.assertNotIn(term, text)
        self.assertEqual(got.record_fields()["retrieval_terms_n"], 6)

    def test_the_summary_is_hash_only_unless_terms_are_asked_for_and_adds_up_the_cost(self):
        c = self.condenser(TERMS, ["second", "synthetic", "question", "lipid", "oxidation", "volatiles"])
        c.terms_for("q1", QUESTION)
        c.terms_for("q2", "A second synthetic question about lipid oxidation volatiles?")
        plain, full = c.summary(), c.summary(with_terms=True)
        self.assertNotIn("zorbylene", json.dumps(plain))
        self.assertNotIn("terms", plain["questions"]["q1"])
        self.assertEqual(full["questions"]["q1"]["terms"], TERMS)
        self.assertEqual((plain["model"], plain["effort"], plain["prompt_sha256"]), ("claude-haiku-5-5", "low", cd.prompt_sha256()))
        self.assertAlmostEqual(plain["cost_usd"], 2 * (420 * 0.10 + 60 * 0.50) / 1e6, places=9)


class FakeServer:
    """A stand-in for the checked-out dev server module and its oracle_benchmark module, recording what the retrieval was asked."""

    def __init__(self):
        self.calls = []
        ob = types.SimpleNamespace()

        def envelope(body, route):          # the real envelope's strictness on stray fields
            stray = sorted(set(body) - {"question", "benchmark"})
            if stray:
                raise ValueError("Benchmark requests take only 'question' and 'benchmark'.")
            extra = sorted(set(body["benchmark"]) - {"cell", "run_id", "system_extra", "consensus"})
            if extra:
                raise ValueError("Unknown benchmark field: %s." % ", ".join(extra))
            return {"cell": body["benchmark"]["cell"], "run_id": body["benchmark"]["run_id"]}

        ob.envelope = envelope
        ob.corpus_report = lambda cell, manifest=None: {"corpus": {"corpus_id": cell}}
        self.oracle_benchmark = ob
        self.passages = []

        def with_full_text(rows, asked):
            self.passages.append(asked)
            return rows

        self._with_full_text = with_full_text

        def retrieve(question, limit=6):
            self.calls.append(("full", question))
            return self._with_full_text([{"id": 1}], question), False

        def retrieve_in(question, ids, limit=6):
            self.calls.append(("partial", question))
            return self._with_full_text([{"id": 2}], question), False

        self._retrieve_sources, self._retrieve_sources_in = retrieve, retrieve_in


def request(question=QUESTION, terms=None, cell="classic-full"):
    bm = {"cell": cell, "run_id": "r1", "system_extra": "", "consensus": False}
    if terms is not None:
        bm["retrieval_terms"] = terms
    return {"question": question, "benchmark": bm}


class RigPatchTests(unittest.TestCase):
    def setUp(self):
        self.rig = load_rig()
        self.srv = FakeServer()
        self.rig.install(self.srv)

    def run_request(self, body, route="classic", retrieve="_retrieve_sources"):
        env = self.srv.oracle_benchmark.envelope(body, route)
        question = body["question"].strip()
        out = getattr(self.srv, retrieve)(question, [1, 2]) if retrieve == "_retrieve_sources_in" else getattr(self.srv, retrieve)(question)
        return env, out, self.srv.oracle_benchmark.corpus_report(env["cell"])

    def test_a_request_with_terms_is_searched_with_the_terms_and_its_passages_are_picked_with_the_question(self):
        env, _, report = self.run_request(request(terms=TERMS))
        self.assertEqual(self.srv.calls, [("full", " ".join(TERMS))])
        self.assertEqual(self.srv.passages, [QUESTION])
        self.assertEqual(report["retrieval"], {"keyword_condensing": True, "query_sha256": self.rig.sha256_text(" ".join(TERMS)), "terms_n": 6, "query_words": 8})
        self.assertNotIn("zorbylene", json.dumps(report))

    def test_the_partial_pool_is_searched_the_same_way(self):
        self.run_request(request(terms=TERMS, cell="classic-partial"), retrieve="_retrieve_sources_in")
        self.assertEqual(self.srv.calls, [("partial", " ".join(TERMS))])
        self.assertEqual(self.srv.passages, [QUESTION])

    def test_a_request_without_terms_goes_through_the_untouched_path_and_reports_nothing_extra(self):
        _, _, report = self.run_request(request())
        self.assertEqual(self.srv.calls, [("full", QUESTION)])
        self.assertEqual(self.srv.passages, [QUESTION])
        self.assertNotIn("retrieval", report)

    def test_the_terms_of_one_request_never_reach_the_next_on_the_same_thread(self):
        self.run_request(request(terms=TERMS))
        _, _, report = self.run_request(request())
        self.assertEqual(self.srv.calls[-1], ("full", QUESTION))
        self.assertNotIn("retrieval", report)

    def test_a_retrieval_for_another_question_is_not_touched(self):
        self.srv.oracle_benchmark.envelope(request(terms=TERMS), "classic")
        self.srv._retrieve_sources("a different question")
        self.assertEqual(self.srv.calls, [("full", "a different question")])

    def test_two_requests_at_once_each_use_their_own_terms(self):
        barrier = threading.Barrier(2)
        errors = []

        def one(name):
            try:
                body = request(question=f"question {name}", terms=[f"term {name}", "shared", "words", "here", "four", "five"])
                self.srv.oracle_benchmark.envelope(body, "classic")
                barrier.wait(timeout=5)
                self.srv._retrieve_sources(f"question {name}")
            except Exception as exc:                # noqa: BLE001
                errors.append(exc)
        threads = [threading.Thread(target=one, args=(n,)) for n in ("a", "b")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(sorted(q for _, q in self.srv.calls), ["term a shared words here four five", "term b shared words here four five"])

    def test_bad_terms_are_refused_with_a_message_that_holds_no_term(self):
        for bad in ("not a list", [], ["x"] * 13, [5], [""], ["a" * 61], ['has "quote"'], ["(group)"], ["-negated"], ["a:b"], ["a | b"]):
            with self.assertRaises(ValueError) as ctx:
                self.srv.oracle_benchmark.envelope(request(terms=bad), "classic")
            self.assertNotIn("quote", str(ctx.exception))

    def test_the_graph_route_does_not_take_terms_and_a_stray_top_level_field_is_still_refused(self):
        with self.assertRaises(ValueError):
            self.srv.oracle_benchmark.envelope(request(terms=TERMS, cell="graph"), "graph")
        body = request()
        body["retrieval_terms"] = TERMS
        with self.assertRaises(ValueError):
            self.srv.oracle_benchmark.envelope(body, "classic")

    def test_a_server_without_what_the_patch_wraps_is_refused_not_started_unpatched(self):
        for name in ("_retrieve_sources", "_retrieve_sources_in", "_with_full_text", "oracle_benchmark"):
            srv = FakeServer()
            delattr(srv, name)
            with self.assertRaises(RuntimeError) as ctx:
                load_rig().install(srv)
            self.assertIn("refusing to start", str(ctx.exception))

    def test_installing_twice_wraps_once(self):
        self.assertTrue(self.rig.install(self.srv)["again"])
        self.run_request(request(terms=TERMS))
        self.assertEqual(self.srv.calls, [("full", " ".join(TERMS))])

    def test_oracle_local_serve_installs_the_patch_before_it_listens(self):
        text = (Path(__file__).resolve().parents[1] / "tools" / "oracle_local.py").read_text(encoding="utf-8")
        self.assertLess(text.index("rig_condense.install(s)"), text.index("ThreadingHTTPServer(("))


class AdapterTests(CondenserCase):
    def serve(self, **kw):
        server = FakeOracleServer(token=TOKEN, **kw)
        server.__enter__()
        self.addCleanup(server.__exit__, None, None, None)
        return server

    def adapter(self, server, kind="classic-full", condenser=None):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        return OracleAdapter(OracleClient(server.url, TOKEN), OracleCell(kind=kind), tmp / "raw", sleep=lambda s: None, condenser=condenser)

    def ask(self, ad, rep=1, qid="q1"):
        return ad.answer(run_id="bm-test", question_id=qid, question_text=QUESTION, system_text="PERSONA", repetition=rep)

    def test_a_classic_answer_sends_the_terms_keeps_them_in_the_record_and_only_hashes_in_the_settings(self):
        server = self.serve()
        c = self.condenser(TERMS)
        rec = self.ask(self.adapter(server, condenser=c))
        (post,) = [p for p in server.requests if p["method"] == "POST"]
        self.assertEqual(post["body"]["benchmark"]["retrieval_terms"], TERMS)
        self.assertEqual(post["body"]["question"], QUESTION)                       # the model still gets the original question
        self.assertEqual((rec.status, rec.errors), ("ok", []))
        self.assertEqual(rec.retrieval_terms, TERMS)
        s = rec.settings
        self.assertEqual((s["keyword_condensing"], s["condenser_model"], s["retrieval_terms_n"], s["retrieval_terms_echo_ok"]), (True, "claude-haiku-5-5", 6, True))
        self.assertEqual(s["retrieval_query_sha256"], cd.sha256_text(" ".join(TERMS)))
        for term in TERMS:
            self.assertNotIn(term, json.dumps(s))

    def test_a_frozen_run_sends_the_frozen_terms_marks_the_record_and_never_touches_the_model(self):               # D73
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        src = tmp / "draft"
        src.mkdir()
        (src / "q1.json").write_text(json.dumps({"question_sha256": cd.sha256_text(QUESTION), "model": "claude-haiku-5-5", "prompt_sha256": "ab" * 32, "terms": DRAFT_RAW}), encoding="utf-8")
        cd.freeze(src, [{"id": "q1", "text": QUESTION}], tmp / "run", label="draft 3")
        server = self.serve()
        rec = self.ask(self.adapter(server, condenser=cd.Condenser(ExplodingClient(), tmp / "run")))
        (post,) = [p for p in server.requests if p["method"] == "POST"]
        self.assertEqual(post["body"]["benchmark"]["retrieval_terms"], DRAFT_KEPT)
        self.assertEqual((rec.status, rec.errors, rec.retrieval_terms), ("ok", [], DRAFT_KEPT))
        self.assertEqual((rec.settings["condenser_frozen_from"], rec.settings["condenser_cost_usd_shared"], rec.settings["retrieval_terms_echo_ok"]), ("draft 3", 0.0, True))
        self.assertEqual(rec.settings["retrieval_terms_dropped_words_n"], 3)

    def test_both_classic_cells_and_all_repetitions_share_one_condenser_call_and_the_graph_cell_gets_none(self):
        server = self.serve()
        c = self.condenser(TERMS)
        full, part, graph = (self.adapter(server, k, c) for k in ("classic-full", "classic-partial", "graph"))
        recs = [self.ask(ad, rep) for rep in (1, 2, 3) for ad in (full, part)]
        grec = self.ask(graph)
        self.assertEqual(len(c.fake.messages.requests), 1)
        self.assertEqual({tuple(r.retrieval_terms) for r in recs}, {tuple(TERMS)})
        gpost = [p for p in server.requests if p["method"] == "POST" and p["body"]["benchmark"]["cell"] == "graph"][0]
        self.assertNotIn("retrieval_terms", gpost["body"]["benchmark"])
        self.assertNotIn("keyword_condensing", grec.settings)
        self.assertEqual(grec.retrieval_terms, [])

    def test_a_server_that_does_not_echo_the_query_hash_makes_the_answer_an_error(self):
        for mode in ("terms_not_echoed", "terms_wrong_hash"):
            rec = self.ask(self.adapter(self.serve(mode=mode), condenser=self.condenser(TERMS)))
            self.assertFalse(rec.settings["retrieval_terms_echo_ok"], mode)
            self.assertTrue(any("keyword query that was sent" in e for e in rec.errors), mode)

    def test_a_rig_without_the_patch_answers_400_and_the_answer_is_failed_not_ungrounded(self):
        rec = self.ask(self.adapter(self.serve(mode="unpatched"), condenser=self.condenser(TERMS)))
        self.assertEqual(rec.status, "failed")
        self.assertTrue(any("HTTP 400" in e and "retrieval_terms" in e for e in rec.errors))

    def test_a_condenser_failure_sends_nothing_and_never_falls_back_to_the_long_question(self):
        server = self.serve()
        rec = self.ask(self.adapter(server, condenser=self.condenser(FakeAPIError(400))))
        self.assertEqual(rec.status, "failed")
        self.assertTrue(any("Keyword condensing failed" in e and "was not sent" in e for e in rec.errors))
        self.assertEqual([p for p in server.requests if p["method"] == "POST"], [])

    def test_without_a_condenser_nothing_changes_and_a_report_that_claims_keywords_is_an_error(self):
        server = self.serve()
        rec = self.ask(self.adapter(server))
        (post,) = [p for p in server.requests if p["method"] == "POST"]
        self.assertNotIn("retrieval_terms", post["body"]["benchmark"])
        self.assertEqual((rec.status, rec.errors, rec.retrieval_terms), ("ok", [], []))
        self.assertNotIn("retrieval_terms_echo_ok", rec.settings)

    def test_the_no_sources_note_says_the_search_used_the_keywords(self):
        rec = self.ask(self.adapter(self.serve(mode="no_sources"), condenser=self.condenser(TERMS)))
        self.assertTrue(any("searching with the condensed keywords" in n for n in rec.notes))
        plain = self.ask(self.adapter(self.serve(mode="no_sources")))
        self.assertTrue(any("found nothing): the answer is the model's own" in n for n in plain.notes))

    def test_the_raw_request_file_keeps_the_terms_for_the_reader(self):
        server = self.serve()
        ad = self.adapter(server, condenser=self.condenser(TERMS))
        rec = self.ask(ad)
        saved = json.loads(Path(next(p for p in rec.raw_paths if p.endswith(".request.json"))).read_text(encoding="utf-8"))
        self.assertEqual(saved["benchmark"]["retrieval_terms"], TERMS)


class PilotTests(unittest.TestCase):
    def test_build_condenser_only_for_runs_with_a_classic_cell_and_never_the_real_client_in_a_dry_run(self):
        from benchmark import run_pilot
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        self.assertIsNone(run_pilot.build_condenser(run_pilot.parse_cells("oracle:graph,sonnet-5-5:low"), tmp, False))
        dry = run_pilot.build_condenser(run_pilot.parse_cells("oracle:classic-full"), tmp, False)
        self.assertIsInstance(dry.client, FakeCondenserClient)

    def test_a_live_run_without_a_key_stops_and_names_the_variable(self):
        from benchmark import run_pilot
        with mock.patch.dict("os.environ", {}, clear=True), self.assertRaises(run_pilot.VendorError) as ctx:
            run_pilot.build_condenser(run_pilot.parse_cells("oracle:classic-partial"), Path(tempfile.mkdtemp()), True)
        self.assertIn("ANTHROPIC_API_KEY", str(ctx.exception))

    def test_a_live_run_reuses_the_runs_own_anthropic_client(self):
        from benchmark import run_pilot
        shared = FakeAnthropicClient(responses=[])
        got = run_pilot.build_condenser(run_pilot.parse_cells("oracle:classic-full,sonnet-5-5:low"), Path(tempfile.mkdtemp()), True, shared)
        self.assertIs(got.client, shared)

    def test_a_dry_run_of_a_classic_cell_writes_the_condenser_files_and_the_terms_into_the_answers(self):
        import contextlib
        import io
        from benchmark.run_pilot import main as pilot_main
        with tempfile.TemporaryDirectory() as d:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = pilot_main(["--cells", "oracle:classic-full,oracle:classic-partial,oracle:graph", "--no-langfuse", "--out", d, "--run-id", "tc1", "--repetitions", "3"])
            rows = [json.loads(line) for line in (Path(d) / "answers.jsonl").read_text(encoding="utf-8").splitlines()]
            files = sorted(p.name for p in (Path(d) / "condenser").iterdir())
        self.assertEqual(code, 0)
        self.assertEqual(len(rows), 2 * 3 * 3)
        self.assertEqual(files, ["sample-q1.json", "sample-q2.json"])                                    # one file per question, not per answer or cell
        classic = [r for r in rows if "classic" in r["cell_id"]]
        self.assertTrue(classic and all(len(r["retrieval_terms"]) >= 3 and r["status"] == "ok" for r in classic))
        self.assertEqual(len({tuple(r["retrieval_terms"]) for r in classic if r["question_id"] == "sample-q1"}), 1)       # the same terms for both cells and all repetitions
        self.assertTrue(all(r["retrieval_terms"] == [] for r in rows if "graph" in r["cell_id"]))


class ExplodingClient:
    """A client that fails the test if anything calls the model."""
    def __getattr__(self, name):
        raise AssertionError("the model client was touched: a frozen run must never call it")


DRAFT_RAW = ["zorbylene-7", "thiol release", "ribose", "cysteine", "synthetic flavour evaporation", "heated", "off-notes"]      # two words (flavour, evaporation) and a term (off-notes) are not in QUESTION
HISTORY = {"gate": 0.4, "steps": [{"step": "draft 1, synonyms allowed", "rows": {"q1": [1, 2], "q2": [0, 0]}}, {"step": "option b", "rows": {"q1": [6, 6], "q2": [1, 0]}}]}
QUESTION2 = "Does zorbylene-7 change thiol release in ribose cysteine model systems that are heated?"
DRAFT_KEPT = ["zorbylene-7", "thiol release", "ribose", "cysteine", "synthetic", "heated"]      # DRAFT_RAW through the filter: flavour, evaporation and off-notes are not words of QUESTION


class FreezeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.src, self.run = self.tmp / "draft", self.tmp / "run"
        self.src.mkdir()
        self.questions = [{"id": "q1", "text": QUESTION}, {"id": "q2", "text": QUESTION2}]
        for q in self.questions:                                                    # the files of an earlier draft: only `terms` (no terms_raw), as draft 3 left them
            (self.src / ("%s.json" % q["id"])).write_text(json.dumps({"question_id": q["id"], "question_sha256": cd.sha256_text(q["text"]), "model": "claude-haiku-5-5",
                                                                     "prompt_sha256": "ab" * 32, "terms": DRAFT_RAW}), encoding="utf-8")

    def freeze(self, **kw):
        kw.setdefault("label", "draft 3")
        kw.setdefault("history", HISTORY)
        return cd.freeze(self.src, self.questions, self.run, **kw)

    def files(self):
        return sorted(p.name for p in (self.run / "condenser").iterdir()) if (self.run / "condenser").is_dir() else []

    def test_freeze_writes_the_runs_files_with_the_draft_list_the_filtered_list_and_where_they_came_from_and_calls_no_model(self):
        out = self.freeze()
        self.assertEqual(self.files(), ["_frozen.json", "q1.json", "q2.json"])
        d = json.loads((self.run / "condenser" / "q1.json").read_text(encoding="utf-8"))
        self.assertEqual(d["terms_raw"], DRAFT_RAW)                                  # the draft's own list, kept
        self.assertEqual(d["terms"], DRAFT_KEPT)
        self.assertEqual((d["dropped_words"], d["dropped_terms"]), (["flavour", "evaporation", "off-notes"], ["off-notes"]))
        self.assertEqual((d["frozen"], d["frozen_from"], d["cost_usd"], d["attempts"], d["usage"]), (True, "draft 3", 0.0, 0, {}))
        self.assertIsNone(d["prompt_sha256"])                                        # the current prompt hash is NOT claimed
        self.assertEqual((d["source_prompt_sha256"], d["filter_sha256"]), ("ab" * 32, cd.filter_sha256()))
        self.assertEqual(d["frozen_source_sha256"], __import__("hashlib").sha256((self.src / "q1.json").read_bytes()).hexdigest())
        self.assertEqual(d["question_sha256"], cd.sha256_text(QUESTION))
        self.assertEqual(d["query_sha256"], cd.sha256_text(" ".join(d["terms"])))
        self.assertEqual((out["questions"], out["frozen_from"], out["history_steps"]), (2, "draft 3", 2))
        blob = json.dumps(out)
        for term in DRAFT_RAW:
            self.assertNotIn(term, blob)                                             # the returned counts hold no term

    def test_the_manifest_names_the_sources_the_filter_and_the_selection_history_as_counts_only(self):
        self.freeze()
        m = cd.frozen_manifest(self.run)
        self.assertEqual((m["frozen"], m["frozen_from"], m["filter_sha256"], m["source_prompt_sha256"], m["source_model"]), (True, "draft 3", cd.filter_sha256(), "ab" * 32, "claude-haiku-5-5"))
        self.assertEqual(sorted(m["source_files_sha256"]), ["q1", "q2"])
        self.assertEqual(m["selection_history"]["steps"][1], {"step": "option b", "rows": {"q1": [6, 6], "q2": [1, 0]}})
        self.assertIn("no answer read", m["selection"])
        self.assertIn("earlier prompt draft", m["selection"])
        self.assertIsNone(cd.frozen_manifest(self.tmp / "nothing"))

    def test_a_frozen_run_folder_serves_the_files_without_the_client_and_marks_the_record(self):
        self.freeze()
        c = cd.Condenser(ExplodingClient(), self.run)
        got = c.terms_for("q1", QUESTION)
        self.assertEqual((got.terms, got.from_cache, got.cost_usd, got.frozen_from), (tuple(DRAFT_KEPT), True, 0.0, "draft 3"))
        rec = got.record_fields()
        self.assertEqual((rec["condenser_frozen_from"], rec["condenser_prompt_sha256"], rec["condenser_model"], rec["condenser_cost_usd_shared"]), ("draft 3", "ab" * 32, "claude-haiku-5-5", 0.0))
        self.assertEqual(rec["retrieval_terms_dropped_words_n"], len(got.dropped_words))
        self.assertNotIn("condenser_frozen_from", cd.Condensed("q", ("a",), "a", "h", "m", "p", 0.0, False).record_fields())      # a fresh run's record has no such key
        self.assertIs(c.terms_for("q1", QUESTION), got)

    def test_a_missing_file_in_a_frozen_folder_is_an_error_and_never_a_model_call(self):
        self.freeze()
        (self.run / "condenser" / "q2.json").unlink()
        client = FakeAnthropicClient(responses=[condenser_message(TERMS)])
        c = cd.Condenser(client, self.run)
        with self.assertRaises(cd.CondenserError) as ctx:
            c.terms_for("q2", QUESTION2)
        self.assertIn("frozen", str(ctx.exception))
        self.assertEqual(client.messages.requests, [])
        self.assertNotIn("q2.json", self.files())

    def test_a_client_less_condenser_with_nothing_saved_says_so(self):
        with self.assertRaises(cd.CondenserError):
            cd.Condenser(None, self.tmp / "fresh").terms_for("q1", QUESTION)

    def test_a_frozen_file_made_with_another_filter_version_fails_closed(self):
        self.freeze()
        with mock.patch.object(cd, "FILTER", cd.FILTER + " (v2)"), self.assertRaises(cd.CondenserError) as ctx:
            cd.Condenser(ExplodingClient(), self.run)
        self.assertIn("another version of the question-words filter", str(ctx.exception))
        path = self.run / "condenser" / "q1.json"                                     # the manifest is fine but one file claims another filter
        d = json.loads(path.read_text())
        d["filter_sha256"] = "00" * 32
        path.write_text(json.dumps(d))
        with self.assertRaises(cd.CondenserError):
            cd.Condenser(ExplodingClient(), self.run).terms_for("q1", QUESTION)

    def test_a_frozen_file_changed_by_hand_or_read_for_another_question_text_fails_closed(self):
        self.freeze()
        path = self.run / "condenser" / "q1.json"
        d = json.loads(path.read_text())
        d["terms"] = d["terms"] + ["ribose cysteine"]
        path.write_text(json.dumps(d))
        with self.assertRaises(cd.CondenserError) as ctx:
            cd.Condenser(ExplodingClient(), self.run).terms_for("q1", QUESTION)
        self.assertIn("changed after it was frozen", str(ctx.exception))
        with self.assertRaises(cd.CondenserError) as ctx2:
            cd.Condenser(ExplodingClient(), self.run).terms_for("q2", QUESTION)           # q2's file, asked with q1's text
        self.assertIn("another question text", str(ctx2.exception))

    def test_a_frozen_file_whose_query_hash_does_not_match_its_terms_fails_closed(self):
        self.freeze()
        path = self.run / "condenser" / "q1.json"
        d = json.loads(path.read_text())
        d["query_sha256"] = "00" * 32
        path.write_text(json.dumps(d))
        with self.assertRaises(cd.CondenserError) as ctx:
            cd.Condenser(ExplodingClient(), self.run).terms_for("q1", QUESTION)
        self.assertIn("query hash", str(ctx.exception))

    def test_a_fresh_file_in_a_frozen_folder_and_a_frozen_file_in_a_fresh_folder_are_both_refused(self):
        self.freeze()
        path = self.run / "condenser" / "q1.json"
        d = json.loads(path.read_text())
        d["frozen"] = False
        path.write_text(json.dumps(d))
        with self.assertRaises(cd.CondenserError):
            cd.Condenser(ExplodingClient(), self.run).terms_for("q1", QUESTION)
        other = self.tmp / "other" / "condenser"
        other.mkdir(parents=True)
        (other / "q1.json").write_text((self.run / "condenser" / "q2.json").read_text())      # a frozen file copied without its manifest
        d2 = json.loads((other / "q1.json").read_text())
        d2["question_id"], d2["question_sha256"] = "q1", cd.sha256_text(QUESTION)
        (other / "q1.json").write_text(json.dumps(d2))
        with self.assertRaises(cd.CondenserError):
            cd.Condenser(FakeAnthropicClient(responses=[]), self.tmp / "other").terms_for("q1", QUESTION)

    def test_freeze_writes_nothing_when_one_source_is_missing_or_too_few_terms_survive(self):
        (self.src / "q2.json").unlink()
        with self.assertRaises(cd.CondenserError) as ctx:
            self.freeze()
        self.assertIn("nothing was frozen", str(ctx.exception))
        self.assertEqual(self.files(), [])
        (self.src / "q2.json").write_text(json.dumps({"prompt_sha256": "ab" * 32, "model": "claude-haiku-5-5", "terms": ["flavour", "evaporation", "volatile", "solvent", "zorbylene-7"]}))      # one term survives
        with self.assertRaises(cd.CondenserError) as ctx2:
            self.freeze()
        self.assertIn("survive the question-words filter", str(ctx2.exception))
        self.assertEqual(self.files(), [])

    def test_freeze_refuses_a_folder_with_fresh_files_and_a_second_freeze_from_other_files_but_repeats_the_same_one(self):
        (self.run / "condenser").mkdir(parents=True)
        (self.run / "condenser" / "q1.json").write_text("{}")
        with self.assertRaises(cd.CondenserError) as ctx:
            self.freeze()
        self.assertIn("fresh keyword files", str(ctx.exception))
        (self.run / "condenser" / "q1.json").unlink()
        self.freeze()
        first = (self.run / "condenser" / "q1.json").read_text()
        self.freeze()                                                                  # the same sources: fine
        self.assertEqual(json.loads((self.run / "condenser" / "q1.json").read_text())["terms"], json.loads(first)["terms"])
        (self.src / "q1.json").write_text(json.dumps({"prompt_sha256": "ab" * 32, "model": "claude-haiku-5-5", "terms": DRAFT_RAW[:5]}))
        with self.assertRaises(cd.CondenserError) as ctx2:
            self.freeze()
        self.assertIn("already frozen", str(ctx2.exception))

    def test_a_source_made_for_another_question_text_or_by_two_drafts_is_refused(self):
        d = json.loads((self.src / "q1.json").read_text())
        d["question_sha256"] = "cd" * 32
        (self.src / "q1.json").write_text(json.dumps(d))
        with self.assertRaises(cd.CondenserError) as ctx:
            self.freeze()
        self.assertIn("another question text", str(ctx.exception))
        d["question_sha256"], d["prompt_sha256"] = cd.sha256_text(QUESTION), "ef" * 32
        (self.src / "q1.json").write_text(json.dumps(d))
        with self.assertRaises(cd.CondenserError) as ctx2:
            self.freeze()
        self.assertIn("more than one prompt", str(ctx2.exception))

    def test_the_label_is_plain_text(self):
        for bad in ("", "draft 3 \n and more", "x" * 61, "draft/3"):
            with self.assertRaises(cd.CondenserError):
                self.freeze(label=bad)
        self.assertEqual(self.files(), [])

    def test_the_selection_history_takes_counts_only(self):
        self.assertEqual(cd.validate_history(HISTORY)["steps"][0]["rows"]["q1"], [1, 2])
        bad = [{"steps": [{"step": "x", "rows": {"q1": [1, 2]}}], "terms": ["zorbylene"]},                  # an extra key
               {"steps": [{"step": "x", "rows": {"q1": ["zorbylene", 2]}}]},                              # text where a count belongs
               {"steps": [{"step": "x", "rows": {"q1": [1, 2, 3]}}]}, {"steps": [{"step": "x", "rows": {"q1": [True, 2]}}]},
               {"steps": [{"step": "x" * 81, "rows": {}}]}, {"steps": [{"step": "x", "rows": {"a b": [1, 1]}}]},
               {"steps": [{"step": "x", "rows": {"q1": [1, 5000]}}]}, {"steps": [{"step": "x", "rows": {"q1": [1, 1]}, "titles": ["t"]}]},
               {"steps": []}, {"gate": 2, "steps": [{"step": "x", "rows": {}}]}, "text", None]
        for b in bad:
            with self.assertRaises(cd.CondenserError, msg=str(b)):
                cd.validate_history(b)

    def test_the_summary_of_a_frozen_run_says_so_claims_no_prompt_hash_and_costs_nothing(self):
        self.freeze()
        c = cd.Condenser(None, self.run)
        for q in self.questions:
            c.terms_for(q["id"], q["text"])
        s = c.summary()
        self.assertEqual((s["frozen"], s["frozen_from"], s["prompt_sha256"], s["cost_usd"], s["model"]), (True, "draft 3", None, 0.0, "claude-haiku-5-5"))
        self.assertEqual((s["source_prompt_sha256"], s["filter_sha256"]), ("ab" * 32, cd.filter_sha256()))
        self.assertEqual(sorted(s["questions"]), ["q1", "q2"])                         # the manifest is not a question
        self.assertEqual(sorted(s["frozen_source_files_sha256"]), ["q1", "q2"])
        self.assertEqual(s["selection_history"]["steps"][0]["step"], "draft 1, synonyms allowed")
        self.assertIn("no answer read", s["selection"])
        self.assertEqual(s["questions"]["q1"]["frozen_source_sha256"], s["frozen_source_files_sha256"]["q1"])
        for term in DRAFT_RAW:
            self.assertNotIn(term, json.dumps(s))                                      # no keyword in the hash-only form
        self.assertIn("ribose", json.dumps(c.summary(with_terms=True)))
        fresh = cd.Condenser(FakeAnthropicClient(responses=[]), self.tmp / "fresh").summary()
        self.assertEqual((fresh["frozen"], fresh["prompt_sha256"] == cd.prompt_sha256()), (False, True))

    def test_the_command_line_freezes_prints_counts_and_hashes_only_and_stops_on_a_bad_input(self):
        import contextlib
        import io
        qfile, hfile = self.tmp / "q.jsonl", self.tmp / "h.json"
        qfile.write_text("".join(json.dumps(q) + "\n" for q in self.questions), encoding="utf-8")
        hfile.write_text(json.dumps(HISTORY), encoding="utf-8")
        base = ["freeze", "--from", str(self.src), "--questions", str(qfile), "--run-dir", str(self.run), "--label", "draft 3"]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cd.main(base + ["--history", str(hfile)])
        self.assertEqual((code, err.getvalue()), (0, ""))
        for term in DRAFT_RAW + TERMS[:2]:
            self.assertNotIn(term, out.getvalue())
        self.assertIn("2 question(s) frozen from draft 3", out.getvalue())
        self.assertIn("no model call", out.getvalue())
        bad = self.tmp / "bad.json"
        bad.write_text(json.dumps({"steps": [{"step": "x", "rows": {"q1": ["zorbylene", 1]}}]}))
        out2, err2 = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out2), contextlib.redirect_stderr(err2):
            code2 = cd.main(["freeze", "--from", str(self.src), "--questions", str(qfile), "--run-dir", str(self.tmp / "run2"), "--label", "draft 3", "--history", str(bad)])
        self.assertEqual(code2, 2)
        self.assertIn("STOPPED", err2.getvalue())
        self.assertNotIn("zorbylene", err2.getvalue())
        self.assertFalse((self.tmp / "run2" / "condenser").exists())

    # ---- 24 Dec (run 1): the terms of two drafts in one frozen folder (freeze --allow-mixed)
    def two_drafts(self, model2="claude-haiku-5-5"):
        d = json.loads((self.src / "q2.json").read_text())
        d["prompt_sha256"], d["model"] = "cd" * 32, model2                     # q1 stays from draft "ab", q2 from another prompt (and maybe another model)
        (self.src / "q2.json").write_text(json.dumps(d))

    def test_two_drafts_are_refused_without_the_flag_and_nothing_is_written(self):
        self.two_drafts()
        with self.assertRaises(cd.CondenserError) as ctx:
            self.freeze()
        self.assertIn("more than one prompt or model", str(ctx.exception))
        self.assertIn("--allow-mixed", str(ctx.exception))
        self.assertEqual(self.files(), [])

    def test_with_the_flag_every_file_keeps_its_own_prompt_hash_and_the_manifest_lists_both(self):
        self.two_drafts(model2="claude-haiku-5-6")
        out = self.freeze(allow_mixed=True)
        self.assertEqual(self.files(), ["_frozen.json", "q1.json", "q2.json"])
        self.assertEqual(json.loads((self.run / "condenser" / "q1.json").read_text())["source_prompt_sha256"], "ab" * 32)
        self.assertEqual(json.loads((self.run / "condenser" / "q2.json").read_text())["source_prompt_sha256"], "cd" * 32)
        self.assertEqual(json.loads((self.run / "condenser" / "q2.json").read_text())["model"], "claude-haiku-5-6")
        m = cd.frozen_manifest(self.run)
        self.assertIs(m["mixed"], True)
        self.assertEqual(m["source_prompt_sha256_all"], ["ab" * 32, "cd" * 32])
        self.assertEqual(m["source_model_all"], ["claude-haiku-5-5", "claude-haiku-5-6"])
        self.assertEqual((m["source_prompt_sha256"], m["source_model"]), ("ab" * 32, "claude-haiku-5-5"))        # the old single fields: the sorted first, unchanged in meaning
        self.assertEqual((out["mixed"], out["source_prompt_sha256_all"], out["source_prompt_sha256"]), (True, ["ab" * 6, "cd" * 6], "ab" * 6))
        for term in DRAFT_RAW:
            self.assertNotIn(term, json.dumps(out))

    def test_a_difference_in_the_model_alone_counts_as_two_drafts_too(self):
        d = json.loads((self.src / "q2.json").read_text())
        d["model"] = "claude-haiku-5-6"                                        # the same prompt hash, another model
        (self.src / "q2.json").write_text(json.dumps(d))
        with self.assertRaises(cd.CondenserError):
            self.freeze()
        out = self.freeze(allow_mixed=True)
        m = cd.frozen_manifest(self.run)
        self.assertEqual((out["mixed"], m["mixed"], m["source_prompt_sha256_all"], m["source_model_all"]), (True, True, ["ab" * 32], ["claude-haiku-5-5", "claude-haiku-5-6"]))

    def test_a_freeze_of_one_draft_writes_the_manifest_it_always_did_with_or_without_the_flag(self):
        self.freeze(allow_mixed=True)
        m = cd.frozen_manifest(self.run)
        for key in ("mixed", "source_prompt_sha256_all", "source_model_all"):
            self.assertNotIn(key, m)
        self.assertIs(self.freeze(allow_mixed=True)["mixed"], False)          # the same files again: idempotent, still one draft
        self.assertNotIn("mixed", cd.frozen_manifest(self.run))

    def test_a_mixed_freeze_is_idempotent_and_a_changed_source_is_still_refused(self):
        self.two_drafts()
        self.freeze(allow_mixed=True)
        first = {p: (self.run / "condenser" / p).read_text() for p in ("q1.json", "q2.json")}
        self.freeze(allow_mixed=True)                                          # the same sources: fine
        self.assertEqual({p: json.loads((self.run / "condenser" / p).read_text())["terms"] for p in first}, {p: json.loads(t)["terms"] for p, t in first.items()})
        self.assertIs(cd.frozen_manifest(self.run)["mixed"], True)
        (self.src / "q1.json").write_text(json.dumps({"prompt_sha256": "ab" * 32, "model": "claude-haiku-5-5", "terms": DRAFT_RAW[:5]}))
        with self.assertRaises(cd.CondenserError) as ctx:
            self.freeze(allow_mixed=True)
        self.assertIn("already frozen", str(ctx.exception))

    def test_the_other_guards_still_hold_with_the_flag(self):
        self.two_drafts()
        d = json.loads((self.src / "q1.json").read_text())
        d["question_sha256"] = "ee" * 32
        (self.src / "q1.json").write_text(json.dumps(d))
        with self.assertRaises(cd.CondenserError) as ctx:
            self.freeze(allow_mixed=True)
        self.assertIn("another question text", str(ctx.exception))
        (self.src / "q1.json").unlink()
        with self.assertRaises(cd.CondenserError) as ctx2:
            self.freeze(allow_mixed=True)
        self.assertIn("no source keyword file", str(ctx2.exception))
        self.assertEqual(self.files(), [])

    def test_a_mixed_frozen_folder_serves_each_question_with_its_own_draft_hash_and_the_summary_says_mixed(self):
        self.two_drafts()
        self.freeze(allow_mixed=True)
        c = cd.Condenser(ExplodingClient(), self.run)
        self.assertEqual(c.terms_for("q1", QUESTION).record_fields()["condenser_prompt_sha256"], "ab" * 32)
        self.assertEqual(c.terms_for("q2", QUESTION2).record_fields()["condenser_prompt_sha256"], "cd" * 32)
        self.assertEqual(c.terms_for("q2", QUESTION2).record_fields()["condenser_frozen_from"], "draft 3")          # one label for the folder
        s = c.summary(with_terms=False)
        self.assertEqual((s["frozen"], s["mixed"], s["source_prompt_sha256_all"]), (True, True, ["ab" * 32, "cd" * 32]))
        self.assertEqual(s["source_prompt_sha256"], "ab" * 32)

    def test_the_command_line_needs_the_flag_for_two_drafts_and_says_mixed(self):
        import contextlib
        import io
        self.two_drafts()
        qfile = self.tmp / "q.jsonl"
        qfile.write_text("".join(json.dumps(q) + "\n" for q in self.questions), encoding="utf-8")
        base = ["freeze", "--from", str(self.src), "--questions", str(qfile), "--run-dir", str(self.run), "--label", "draft 3"]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cd.main(base)
        self.assertEqual(code, 2)
        self.assertIn("--allow-mixed", err.getvalue())
        self.assertFalse((self.run / "condenser").exists())
        out2, err2 = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out2), contextlib.redirect_stderr(err2):
            code2 = cd.main(base + ["--allow-mixed"])
        self.assertEqual((code2, err2.getvalue()), (0, ""))
        self.assertIn("MIXED: 2 drafts, abababababab, cdcdcdcdcdcd", out2.getvalue())
        for term in DRAFT_RAW:
            self.assertNotIn(term, out2.getvalue())

    def test_make_on_a_frozen_folder_reuses_the_files_needs_no_key_and_calls_nothing(self):
        import contextlib
        import io
        self.freeze()
        qfile = self.tmp / "q.jsonl"
        qfile.write_text("".join(json.dumps(q) + "\n" for q in self.questions), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict("os.environ", {}, clear=True), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cd.main(["make", "--questions", str(qfile), "--run-dir", str(self.run)])
        self.assertEqual((code, err.getvalue()), (0, ""))
        self.assertIn("0 made, 2 reused", out.getvalue())
        self.assertIn("not claimed", out.getvalue())

    def test_run_pilot_builds_a_clientless_condenser_for_a_frozen_folder_even_live_and_without_a_key_and_stops_on_a_bad_manifest(self):
        from benchmark import run_pilot
        self.freeze()
        cells = run_pilot.parse_cells("oracle:classic-full")
        with mock.patch.dict("os.environ", {}, clear=True):
            got = run_pilot.build_condenser(cells, self.run, True)
        self.assertIsNone(got.client)
        self.assertIsNotNone(got.manifest)
        got2 = run_pilot.build_condenser(cells, self.run, False)                        # a dry run over a frozen folder reads the frozen files, not the fake model
        self.assertIsNone(got2.client)
        (self.run / "condenser" / cd.FROZEN_MANIFEST).write_text("not json")
        with self.assertRaises(run_pilot.VendorError):
            run_pilot.build_condenser(cells, self.run, True)


class MakeCommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.qfile = self.tmp / "q.jsonl"
        self.qfile.write_text(json.dumps({"id": "q1", "text": QUESTION}) + "\n" + json.dumps({"id": "q2", "text": "Does zorbylene-7 change thiol release in ribose cysteine model systems that are heated?"}) + "\n", encoding="utf-8")

    def run_make(self, key="k" * 20, extra=()):
        import contextlib
        import io
        out, err = io.StringIO(), io.StringIO()
        fake = FakeAnthropicClient(factory=lambda: condenser_message(TERMS))
        env = {"ANTHROPIC_API_KEY": key} if key else {}
        with mock.patch.dict("os.environ", env, clear=True), mock.patch("anthropic.Anthropic", lambda **kw: fake), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cd.main(["make", "--questions", str(self.qfile), "--run-dir", str(self.tmp / "run"), *extra])
        return code, out.getvalue(), err.getvalue(), fake

    def test_make_writes_one_file_per_question_prints_no_term_and_a_second_run_reuses_them(self):
        code, out, err, fake = self.run_make()
        self.assertEqual((code, err, len(fake.messages.requests)), (0, "", 2))
        self.assertEqual(sorted(p.name for p in (self.tmp / "run" / "condenser").iterdir()), ["q1.json", "q2.json"])
        for term in TERMS:
            self.assertNotIn(term, out)
        self.assertIn("2 made, 0 reused", out)
        code2, out2, err2, fake2 = self.run_make()
        self.assertEqual((code2, len(fake2.messages.requests)), (0, 0))
        self.assertIn("0 made, 2 reused", out2)

    def test_make_without_a_key_stops_before_any_call(self):
        code, out, err, fake = self.run_make(key=None)
        self.assertEqual(code, 2)
        self.assertIn("ANTHROPIC_API_KEY", err)
        self.assertEqual(fake.messages.requests, [])


if __name__ == "__main__":
    unittest.main()
