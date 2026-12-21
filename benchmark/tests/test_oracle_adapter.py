# Last updated: 2026-12-21 23:32 UTC · Claude (Sonnet 5.5, advisory) · D95: the answer-contract flag · earlier 2026-12-21 23:14 UTC · Claude (Sonnet 5.5, advisory) · D92: graph replies with numbered paper references · earlier 2026-12-21 13:52 UTC · Claude (Sonnet 5.5, advisory 2) · D68 run.json condenser block test · earlier 2026-12-21 13:44 UTC · Claude (Sonnet 5.5, advisory) · D69: the live-run test injects a fake condenser · earlier 2026-12-21 13:26 UTC · Claude (Sonnet 5.5, advisory 2) · graph answer + detail tests · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · no-sources note tests (both facts needed) · earlier 2026-12-21 08:35 UTC · Claude (Sonnet 5.5, advisory 2) · D59: schema 3 · earlier 2026-12-20 11:24 UTC · Claude (Sonnet 5.5, advisory) · PassageTests: passages stored per source and checked against their hashes · earlier 2026-12-20 10:46 UTC · Claude (Sonnet 5.5, advisory) · source_ids_in_order is kept for the scorer · earlier 2026-12-20 10:33 UTC · Claude (Sonnet 5.5, advisory) · M3 tests: corpus report stored and checked (pool, counts, manifest pin, drift, missing), no_list answers 503 · earlier 2026-12-19 23:18 UTC · Claude (Sonnet 5.5, advisory) · effort/cap verification tests · earlier 2026-12-19 22:53 UTC: repetition tests (D33) · earlier 22:34 UTC: tests for the runner-side adapter of the MeatCODE Oracle cells (benchmark/oracle_adapter.py); a fake local Oracle (benchmark/fakes.py), no network, no cost
"""Run:  /usr/local/bin/python3 benchmark/tests/test_oracle_adapter.py   (from anywhere)"""
import contextlib
import io
import json
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark.answer_record import sha256_text
from unittest import mock

from benchmark.condenser import Condenser
from benchmark.fakes import FAKE_PASSAGES, GRAPH_PAPER_TEXTS, FakeCondenserClient, FakeOracleServer
from benchmark.oracle_adapter import (OracleAdapter, OracleCell, OracleClient, OracleError, _cited_ids, _safe_run_id,
                                      load_run_env, preflight)
from benchmark.run_pilot import main as pilot_main, parse_cells

TOKEN = "t" * 40
PERSONA = "PERSONA-MARKER: a synthetic persona."
QUESTION = "A synthetic question about thiols?"


class Case(unittest.TestCase):
    def serve(self, **kw):
        server = FakeOracleServer(token=TOKEN, **kw)
        server.__enter__()
        self.addCleanup(server.__exit__, None, None, None)
        return server

    def adapter(self, server, kind="classic-full", token=TOKEN, **cell_kw):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        sleeps = []
        ad = OracleAdapter(OracleClient(server.url, token), OracleCell(kind=kind, **cell_kw), tmp / "raw", sleep=sleeps.append)
        ad.sleeps, ad.tmp = sleeps, tmp
        return ad

    def ask(self, ad, qid="q1", persona=PERSONA):
        return ad.answer(run_id="bm-test-1", question_id=qid, question_text=QUESTION, system_text=persona)


class ClassicTests(Case):
    def test_an_answer_becomes_a_record(self):
        server = self.serve()
        ad = self.adapter(server)
        rec = self.ask(ad)
        self.assertEqual((rec.status, rec.errors), ("ok", []))
        self.assertEqual((rec.arm, rec.vendor, rec.cell_id, rec.level), ("meatcode", "meatcode", "meatcode:meatcode:classic-full:high", "high"))
        self.assertEqual((rec.model_requested, rec.model_returned, rec.stop_reason), ("claude-sonnet-5-5", "claude-sonnet-5-5", "end_turn"))
        self.assertIn("We read this as", rec.answer_text)
        self.assertIn("Detail with a second source [102].", rec.answer_text)
        self.assertIn("\n\n", rec.answer_text)                                       # the detail boundary is kept readable
        self.assertEqual(rec.usage, {"input_tokens": 1000, "output_tokens": 500})
        self.assertAlmostEqual(rec.cost_usd["total"], 1000 / 1e6 * 2 + 500 / 1e6 * 10, places=6)
        self.assertEqual([s.title for s in rec.sources], ["Synthetic paper A", "Synthetic paper B"])
        self.assertEqual([s.doi for s in rec.sources], ["10.1234/synthetic.a", None])  # DOIs are lower-cased
        self.assertEqual([s.cited for s in rec.sources], [True, True])
        self.assertEqual(len(rec.citations), 2)
        self.assertEqual((rec.search_count_logged, rec.zero_search, rec.segments, rec.attempts), (0, False, 1, 1))
        self.assertEqual(rec.settings["persona_sha256"], sha256_text(PERSONA))
        self.assertEqual((rec.settings["server_commit"], rec.settings["cell"], rec.settings["effort"]), ("fake0001abcd", "classic-full", "high"))
        self.assertEqual(rec.settings["source_ids_in_event"], rec.settings["source_ids_in_report"])
        self.assertEqual(rec.settings["timings"]["first_chunk_s"], 0.2)
        self.assertEqual(rec.trace_id, ad.trace_id("bm-test-1", "q1"))

    def test_a_classic_answer_whose_retrieval_found_nothing_gets_a_note_and_a_normal_one_does_not(self):      # trial of 21 Dec: sources [] and used_fallback true
        rec = self.ask(self.adapter(self.serve(mode="no_sources")))
        self.assertEqual((rec.status, rec.errors, len(rec.sources)), ("ok", [], 0))
        self.assertEqual(rec.settings["used_fallback"], True)
        self.assertTrue(any("Retrieval returned no sources" in n for n in rec.notes), rec.notes)
        ok = self.ask(self.adapter(self.serve()))
        self.assertEqual(ok.settings["used_fallback"], False)
        self.assertFalse(any("Retrieval returned no sources" in n for n in ok.notes))

    def test_the_no_sources_note_needs_both_facts_no_sources_and_the_fallback_flag(self):                   # 21 Dec: the looser fallback query CAN return sources
        def note_for(used_fallback, with_sources):
            rec = self.ask(self.adapter(self.serve()))
            if not with_sources:
                rec.sources = []
            rec.notes = []
            self.adapter(self.serve())._report(rec, {"used_fallback": used_fallback, "calls": []}, PERSONA, None)
            return any("Retrieval returned no sources" in n for n in rec.notes)
        self.assertTrue(note_for(True, False))                                      # fallback used and nothing found
        self.assertFalse(note_for(True, True))                                      # fallback used and it found sources: a normal grounded answer
        self.assertFalse(note_for(False, False))                                    # no fallback flag: no claim about why the list is empty
        self.assertFalse(note_for(None, False))

    def test_the_graph_answer_joins_its_short_answer_and_its_detail_as_the_page_shows_them(self):       # Lior, 21 Dec: answer plus answer_detail
        rec = self.ask(self.adapter(self.serve(mode="graph_detail"), "graph"))
        self.assertEqual((rec.status, rec.errors), ("ok", []))
        self.assertEqual(rec.answer_text, "Synthetic graph answer about thiols.\n\nWorking from: thiols come from cysteine and ribose (synthetic detail).")
        note = [n for n in rec.notes if "answer_detail" in n]
        self.assertEqual(len(note), 1, rec.notes)
        self.assertIn("(36 chars)", note[0])                                           # the short part, counted before the join
        plain = self.ask(self.adapter(self.serve(), "graph"))                          # no detail in the reply: the answer is the short part alone, and no note
        self.assertEqual(plain.answer_text, "Synthetic graph answer about thiols.")
        self.assertFalse(any("answer_detail" in n for n in plain.notes))

    def test_a_graph_reply_with_only_a_detail_or_with_list_parts_is_read_whole(self):
        ad = self.adapter(self.serve(), "graph")
        from benchmark.answer_record import AnswerRecord
        def read(result):
            rec = self.ask(ad)
            rec.notes = []
            ad._read_graph(rec, json.dumps(result), PERSONA)
            return rec.answer_text
        self.assertEqual(read({"answer": "", "answer_detail": "Only detail."}), "Only detail.")
        self.assertEqual(read({"answer": ["a", "b"], "answer_detail": ["c", "d"]}), "a\nb\n\nc\nd")
        self.assertEqual(read({"answer": "Short.", "answer_detail": "   "}), "Short.")

    def test_what_is_sent_is_narrow_and_blank(self):
        server = self.serve()
        ad = self.adapter(server)
        self.ask(ad)
        post = [r for r in server.requests if r["method"] == "POST"][0]
        self.assertEqual(post["path"], "/api/ask")
        self.assertEqual(sorted(post["body"]), ["benchmark", "question"])             # no history, no files, no guided
        self.assertEqual(post["body"]["benchmark"], {"cell": "classic-full", "run_id": "bm-test-1", "system_extra": PERSONA, "consensus": False})
        self.assertEqual(post["body"]["question"], QUESTION)
        self.assertEqual(post["headers"].get("X-Benchmark-Token"), TOKEN)
        self.assertNotIn("X-KG-Session", post["headers"])

    def test_the_token_is_in_no_record_and_no_raw_file(self):
        server = self.serve()
        ad = self.adapter(server)
        rec = self.ask(ad)
        self.assertNotIn(TOKEN, json.dumps(rec.to_json()))
        raws = list((ad.tmp / "raw").iterdir())
        self.assertEqual(len(raws), 2)
        for f in raws:
            self.assertNotIn(TOKEN, f.read_text(encoding="utf-8"))
        self.assertEqual(len(rec.raw_paths), 2)
        self.assertEqual([sha256_text(Path(p).read_text(encoding="utf-8")) for p in rec.raw_paths], rec.raw_sha256)

    def test_an_empty_persona_is_allowed_and_hashed_as_empty(self):
        server = self.serve()
        rec = self.ask(self.adapter(server), persona=None)
        self.assertEqual((rec.status, rec.errors), ("ok", []))
        self.assertEqual(rec.settings["persona_sha256"], sha256_text(""))


class GraphTests(Case):
    def test_an_answer_and_a_fresh_session_each_time(self):
        server = self.serve()
        ad = self.adapter(server, "graph")
        first, second = self.ask(ad, "q1"), self.ask(ad, "q2")
        self.assertEqual((first.status, first.errors), ("ok", []))
        self.assertEqual(first.cell_id, "meatcode:meatcode:graph:high")
        self.assertEqual(first.answer_text, "Synthetic graph answer about thiols.")
        self.assertEqual([s.title for s in first.sources], ["Synthetic paper A", "An entity"])
        self.assertEqual(first.sources[0].doi, "10.1234/synthetic.a")
        self.assertEqual(first.sources[0].url, "https://doi.org/10.1234/synthetic.a")
        self.assertTrue(any("best-effort" in n for n in first.notes))
        self.assertEqual(first.settings["graph_source"], "knowledge_graph_only")
        posts = [r for r in server.requests if r["method"] == "POST"]
        self.assertEqual({p["path"] for p in posts}, {"/api/graph-oracle/ask"})
        sessions = [p["headers"]["X-KG-Session"] for p in posts]
        self.assertEqual(len(set(sessions)), 2)                                         # a blank session per answer (D25)
        for s in sessions:
            self.assertTrue(re.fullmatch(r"[a-zA-Z0-9_-]{30,100}", s))
        self.assertEqual(sorted(posts[0]["body"]), ["benchmark", "question"])

    def test_a_reply_without_references_counts_nothing_as_cited_and_says_so(self):
        rec = self.ask(self.adapter(self.serve(), "graph"))
        self.assertEqual((rec.citations, [s.cited for s in rec.sources]), ([], [False, False]))
        self.assertEqual(rec.settings["citation_style"], "entities")
        self.assertTrue(any("graph concepts, not papers" in n for n in rec.notes))

    def test_numbered_paper_references_are_the_sources_and_the_numbers_in_the_answer_are_the_citations(self):       # D92
        rec = self.ask(self.adapter(self.serve(mode="graph_papers"), "graph"))
        self.assertEqual((rec.status, rec.errors), ("ok", []))
        self.assertEqual([s.title for s in rec.sources], ["Synthetic paper A", "Synthetic paper B", "(document not in the corpus table) doi-cdcdcdcd"])
        self.assertEqual(rec.settings["source_ids_in_order"], [195, 874, 900001])
        self.assertEqual([s.cited for s in rec.sources], [True, True, True])
        self.assertEqual(len(rec.citations), 3)
        self.assertEqual((rec.sources[0].doi, rec.sources[0].url), ("10.1234/synthetic.a", "https://doi.org/10.1234/synthetic.a"))
        self.assertEqual((rec.sources[2].doi, rec.sources[2].url), (None, "meatcode://source/900001"))     # a document the corpus table does not hold
        self.assertEqual((rec.settings["citation_style"], rec.settings["references_n"], rec.settings["references_synthetic_n"],
                          rec.settings["references_cited_n"], rec.settings["references_not_retrieved_n"]), ("papers", 3, 1, 3, 1))
        self.assertFalse(any("best-effort" in n for n in rec.notes))
        self.assertIs(rec.settings["answer_contract"], True)                          # D95: the fake server says its output contract was in the prompt
        self.assertTrue(any("output contract" in n and "D95" in n for n in rec.notes), rec.notes)
        self.assertTrue(any("3 of 3 listed papers are cited" in n and "1 of them are documents the corpus table does not hold" in n for n in rec.notes), rec.notes)
        self.assertTrue(any("never shown" in n and "4242" in n for n in rec.notes), rec.notes)

    def test_the_excerpts_the_model_read_are_stored_on_their_papers_and_checked_against_their_hashes(self):
        rec = self.ask(self.adapter(self.serve(mode="graph_papers"), "graph"))
        self.assertEqual([s.passages for s in rec.sources], [list(GRAPH_PAPER_TEXTS[195]), [], list(GRAPH_PAPER_TEXTS[900001])])
        self.assertTrue(all(len(s.passage_sha256) == len(s.passages) for s in rec.sources))
        bad = self.ask(self.adapter(self.serve(mode="graph_papers_bad"), "graph"))
        self.assertEqual(bad.status, "failed")
        self.assertTrue(any("does not match the hashes" in e and "195" in e for e in bad.errors), bad.errors)
        self.assertEqual(bad.sources[0].passages, [])                                 # nothing of a text nobody can vouch for is stored

    def test_the_contract_flag_is_recorded_only_when_the_server_says_so(self):                                # D95
        ad = self.adapter(self.serve(), "graph")
        def read(result):
            rec = self.ask(ad)
            rec.notes, rec.sources, rec.citations, rec.settings = [], [], [], {}
            ad._read_graph(rec, json.dumps(result), PERSONA)
            return rec
        for value in (None, False, "yes", 1, "true"):
            rec = read({"answer": "A claim.", "answer_contract": value} if value is not None else {"answer": "A claim."})
            self.assertNotIn("answer_contract", rec.settings, value)                  # only the boolean true counts
            self.assertFalse(any("output contract" in n for n in rec.notes), value)
        rec = read({"answer": "A claim.", "answer_contract": True})
        self.assertIs(rec.settings["answer_contract"], True)
        self.assertEqual(sum("output contract" in n for n in rec.notes), 1)

    def test_only_the_papers_the_answer_names_count_as_cited_and_odd_references_are_ignored(self):
        ad = self.adapter(self.serve(), "graph")
        def read(result):
            rec = self.ask(ad)
            rec.notes, rec.sources, rec.citations, rec.settings = [], [], [], {}
            ad._read_graph(rec, json.dumps(result), PERSONA)
            return rec
        refs = [{"id": 195, "title": "A"}, {"id": 874, "title": "B"}, {"id": "x", "title": "string id"}, "not a dict", {"title": "no id"}]
        rec = read({"answer": "One claim [195].", "references": refs})
        self.assertEqual([s.title for s in rec.sources], ["A", "B"])                  # an entry without a numeric id is not a paper
        self.assertEqual([s.cited for s in rec.sources], [True, False])
        self.assertEqual((rec.settings["references_n"], rec.settings["references_cited_n"]), (2, 1))
        none = read({"answer": "A claim [195].", "references": [{"id": "x"}, "y"]})    # nothing usable: back to graph concepts
        self.assertEqual(none.settings["citation_style"], "entities")
        self.assertTrue(any("graph concepts, not papers" in n for n in none.notes))
        numbers = read({"answer": "A claim [1] and [2].", "evidence": [{"id": 1, "name": "Entity one"}, {"id": 2, "name": "Entity two"}]})
        self.assertEqual((numbers.citations, [s.cited for s in numbers.sources]), ([], [False, False]))   # a concept's number is not a citation

    def test_a_clarifying_question_is_not_an_answer(self):
        rec = self.ask(self.adapter(self.serve(mode="graph_ask"), "graph"))
        self.assertEqual(rec.status, "failed")
        self.assertTrue(any("asked a question instead of answering" in e for e in rec.errors))


class PassageTests(Case):
    """The server's report (since the passages patch of 20 Dec) lists, per source, the excerpts the model saw: stored, and checked against their hashes."""

    def test_the_passages_are_stored_on_the_matching_source_with_their_hashes_and_licence(self):
        rec = self.ask(self.adapter(self.serve(), "classic-full"))
        self.assertEqual((rec.status, rec.errors), ("ok", []))
        first, second = rec.sources
        self.assertEqual(first.passages, list(FAKE_PASSAGES))
        self.assertEqual(first.passage_sha256, [sha256_text(t) for t in FAKE_PASSAGES])
        self.assertEqual((first.pdf_access, first.pdf_license), ("open_access", "CC BY"))
        self.assertEqual((second.passages, second.passage_sha256, second.pdf_access, second.pdf_license), ([], [], None, None))     # a source with no stored text
        self.assertEqual(rec.to_json()["sources"][0]["passages"], list(FAKE_PASSAGES))                                              # and it reaches the record file

    def test_the_partial_cell_stores_them_too_and_the_graph_has_none(self):
        self.assertEqual(self.ask(self.adapter(self.serve(), "classic-partial")).sources[0].passages, list(FAKE_PASSAGES))
        graph = self.ask(self.adapter(self.serve(), "graph"))
        self.assertTrue(all(s.passages == [] for s in graph.sources))

    def test_a_text_that_does_not_match_its_hash_fails_the_answer_and_nothing_of_it_is_stored(self):
        rec = self.ask(self.adapter(self.serve(mode="passages_bad"), "classic-full"))
        self.assertEqual(rec.status, "failed")
        self.assertTrue(any("does not match the hashes" in e and "101" in e for e in rec.errors), rec.errors)
        self.assertEqual(rec.sources[0].passages, [])
        self.assertEqual(rec.sources[0].passage_sha256, [])

    def test_a_different_number_of_texts_and_hashes_fails_too(self):
        rec = self.ask(self.adapter(self.serve(mode="passages_short"), "classic-full"))
        self.assertEqual(rec.status, "failed")
        self.assertTrue(any("does not match the hashes" in e for e in rec.errors))

    def test_a_server_without_the_patch_gives_hashes_only_and_a_note_not_a_failure(self):
        rec = self.ask(self.adapter(self.serve(mode="no_passages"), "classic-full"))
        self.assertEqual((rec.status, rec.errors), ("ok", []))
        self.assertTrue(all(s.passages == [] and s.passage_sha256 == [] for s in rec.sources))
        self.assertTrue(any("without the passages patch" in n for n in rec.notes), rec.notes)

    def test_a_licence_field_that_is_not_text_is_not_stored(self):
        from benchmark.answer_record import AnswerRecord, Source
        ad = self.adapter(self.serve(), "classic-full")
        rec = AnswerRecord(run_id="r", cell_id="c", arm="meatcode", vendor="meatcode", model_requested="m", level="high", question_id="q", trace_id="t", started_at="now")
        rec.sources = [Source(url="u")]
        rec.settings["source_ids_in_order"] = [7]
        ad._attach_passages(rec, {"sources": [{"id": 7, "passage_sha256": [], "passages": [], "pdf_access": 5, "pdf_license": ["x"]}]})
        self.assertEqual((rec.sources[0].pdf_access, rec.sources[0].pdf_license, rec.errors), (None, None, []))

    def test_a_passage_that_is_not_text_fails_even_when_the_rest_matches(self):
        from benchmark.answer_record import AnswerRecord, Source
        ad = self.adapter(self.serve(), "classic-full")
        rec = AnswerRecord(run_id="r", cell_id="c", arm="meatcode", vendor="meatcode", model_requested="m", level="high", question_id="q", trace_id="t", started_at="now")
        rec.sources = [Source(url="u")]
        rec.settings["source_ids_in_order"] = [7]
        ad._attach_passages(rec, {"sources": [{"id": 7, "passage_sha256": [sha256_text("x")], "passages": ["x", 5]}]})
        self.assertTrue(any("does not match" in e for e in rec.errors))
        self.assertEqual(rec.sources[0].passages, [])

    def test_misaligned_ids_store_nothing_instead_of_guessing(self):
        from benchmark.answer_record import AnswerRecord, Source
        ad = self.adapter(self.serve(), "classic-full")
        rec = AnswerRecord(run_id="r", cell_id="c", arm="meatcode", vendor="meatcode", model_requested="m", level="high", question_id="q", trace_id="t", started_at="now")
        rec.sources = [Source(url="u"), Source(url="v")]
        rec.settings["source_ids_in_order"] = [7]                       # one id for two sources: cannot be matched
        ad._attach_passages(rec, {"sources": [{"id": 7, "passage_sha256": [sha256_text("x")], "passages": ["x"]}]})
        self.assertEqual([s.passages for s in rec.sources], [[], []])


class FailureTests(Case):
    def failed(self, mode, kind="classic-full", needle=""):
        rec = self.ask(self.adapter(self.serve(mode=mode), kind))
        self.assertEqual(rec.status, "failed", (mode, rec.errors))
        self.assertTrue(any(needle in e for e in rec.errors), (mode, rec.errors))
        self.assertNotIn(TOKEN, json.dumps(rec.to_json()))
        return rec

    def test_a_missing_report_fails_the_answer_even_if_there_is_text(self):
        rec = self.failed("no_report", needle="No benchmark report")
        self.assertTrue(rec.answer_text)
        self.failed("no_report", "graph", "No benchmark report")

    def test_the_report_is_checked_against_what_was_sent(self):
        self.failed("wrong_model", needle="was requested")
        self.failed("persona_mismatch", needle="hash differs")
        self.failed("persona_mismatch", "graph", "hash differs")

    def test_the_effort_and_the_cap_the_server_ran_with_must_match_the_cell(self):
        self.failed("wrong_effort", needle="effort='medium', but this cell needs 'high'")
        self.failed("wrong_effort", "graph", "effort='medium'")
        rec = self.failed("wrong_cap", needle="max_tokens=12000, but this cell needs 16000")
        self.assertTrue(any("calls used max_tokens [12000]" in e for e in rec.errors))
        ok = self.ask(self.adapter(self.serve()))
        self.assertEqual((ok.status, ok.errors, ok.settings["max_tokens"], ok.settings["effort"]), ("ok", [], 16000, "high"))
        low = self.ask(self.adapter(self.serve(), level="low"))                               # a cell asking for another effort sees the mismatch
        self.assertEqual(low.status, "failed")

    def test_a_report_that_hides_its_settings_is_noted_not_failed(self):
        server = self.serve()
        server.effort = server.max_tokens = None
        rec = self.ask(self.adapter(server))
        self.assertEqual(rec.status, "ok")
        self.assertTrue(any("does not show its effort" in n for n in rec.notes))
        self.assertTrue(any("does not show its max_tokens" in n for n in rec.notes))

    def test_an_error_event_and_http_refusals(self):
        self.failed("error_event", needle="reported error")
        self.failed("no_list", "classic-partial", "HTTP 503")
        self.failed("cap", needle="HTTP 429")
        self.failed("cap", "graph", "HTTP 429")

    def test_a_wrong_token_or_a_cut_connection_is_refused_not_retried_forever(self):
        rec = self.ask(self.adapter(self.serve(), token="wrong-" + TOKEN))
        self.assertEqual(rec.status, "failed")
        self.assertTrue(any("HTTP 401" in e for e in rec.errors))
        server = self.serve(mode="reset")
        ad = self.adapter(server)
        rec = self.ask(ad)
        self.assertEqual((rec.status, rec.attempts), ("failed", 2))                      # one retry, then stop
        self.assertEqual(ad.sleeps, [3.0])
        self.assertTrue(any("No reply from the Oracle" in e for e in rec.errors))
        self.assertNotIn(TOKEN, json.dumps(rec.to_json()))

    def test_a_timeout_is_not_retried(self):
        server = self.serve(mode="slow")
        ad = self.adapter(server, timeout_s=0.3)
        rec = self.ask(ad)
        self.assertEqual((rec.status, rec.attempts), ("failed", 1))
        self.assertTrue(any("timeout" in e for e in rec.errors))
        self.assertEqual(len([r for r in server.requests if r["method"] == "POST"]), 1)  # the question was sent once

    def test_a_truncated_answer_is_marked_not_failed(self):
        rec = self.ask(self.adapter(self.serve(mode="truncated")))
        self.assertEqual((rec.status, rec.errors), ("truncated", []))
        self.assertTrue(any("max_tokens" in n for n in rec.notes))

    def test_the_partial_cell_answers_and_its_corpus_is_recorded(self):
        ad = self.adapter(self.serve(), "classic-partial")
        rec = self.ask(ad)
        self.assertEqual((rec.status, rec.errors), ("ok", []))
        self.assertEqual(rec.cell_id, "meatcode:meatcode:classic-partial:high")
        self.assertFalse(any("501" in n or "not applied" in n for n in rec.notes))            # M3: the old "answers 501" note is gone
        self.assertEqual((rec.settings["corpus"]["corpus_id"], rec.settings["corpus"]["papers"], rec.settings["corpus"]["excluded_papers"]),
                         ("classic-partial", 172, 61))
        pin = json.loads(ad.pin_path.read_text(encoding="utf-8"))
        self.assertEqual((pin["manifest_sha256"], pin["papers"], pin["excluded_papers"]), (rec.settings["corpus"]["manifest_sha256"], 172, 61))
        self.assertEqual(set(pin), {"cell", "manifest_sha256", "papers", "excluded_papers", "first_trace_id"})   # hashes and counts only

    def test_the_source_ids_are_kept_in_the_order_of_the_sources(self):
        rec = self.ask(self.adapter(self.serve(), "classic-full"))
        self.assertEqual(rec.settings["source_ids_in_order"], [101, 102])
        self.assertEqual(len(rec.sources), len(rec.settings["source_ids_in_order"]))
        graph = self.ask(self.adapter(self.serve(), "graph"))
        self.assertEqual(len(graph.settings["source_ids_in_order"]), len(graph.sources))

    def test_the_full_cell_records_its_pool_and_the_graph_has_none_to_check(self):
        rec = self.ask(self.adapter(self.serve(), "classic-full"))
        self.assertEqual((rec.status, rec.settings["corpus"]["corpus_id"]), ("ok", "classic-full"))
        graph = self.ask(self.adapter(self.serve(), "graph"))
        self.assertEqual((graph.status, "corpus" in graph.settings, any("corpus" in n for n in graph.notes)), ("ok", False, False))

    def test_a_partial_manifest_hash_must_be_a_sha256(self):
        from benchmark.answer_record import AnswerRecord
        ad = self.adapter(self.serve(), "classic-partial")
        for bad in ("short", "", None, "G" * 64):
            rec = AnswerRecord(run_id="r", cell_id="c", arm="meatcode", vendor="meatcode", model_requested="m", level="high",
                               question_id="q", trace_id="t", started_at="now")
            ad._check_corpus(rec, {"corpus": {"corpus_id": "classic-partial", "papers": 172, "excluded_papers": 61, "manifest_sha256": bad}})
            self.assertTrue(any("manifest hash is missing" in e for e in rec.errors), (bad, rec.errors))
        self.assertFalse(ad.pin_path.exists())

    def test_an_answer_from_another_pool_or_other_counts_fails(self):
        self.failed("wrong_pool", "classic-partial", "pool 'classic-full'")
        self.failed("wrong_pool", "classic-full", "pool 'classic-partial'")
        rec = self.failed("corpus_wrong", "classic-partial", "233 papers and 0 excluded")
        self.assertIn("233", json.dumps(rec.settings["corpus"]))

    def test_a_wrong_list_is_never_pinned(self):
        ad = self.adapter(self.serve(mode="corpus_wrong"), "classic-partial")
        self.ask(ad)
        self.assertFalse(ad.pin_path.exists())

    def test_a_report_without_corpus_fails_the_partial_cell_and_only_notes_the_full_one(self):
        self.failed("corpus_missing", "classic-partial", "does not show its corpus")
        full = self.ask(self.adapter(self.serve(mode="corpus_missing"), "classic-full"))
        self.assertEqual(full.status, "ok")
        self.assertTrue(any("does not show its corpus" in n for n in full.notes))

    def test_a_manifest_that_changes_during_the_run_fails_the_later_answers(self):
        server = self.serve(mode="corpus_drift")
        ad = self.adapter(server, "classic-partial")
        first, second = self.ask(ad, "q1"), self.ask(ad, "q2")
        self.assertEqual(first.status, "ok")
        self.assertEqual(second.status, "failed")
        self.assertTrue(any("changed during the run" in e for e in second.errors))
        # a resumed run (a new adapter over the same run folder) is checked against the start of the run, not against its own first answer
        again = OracleAdapter(OracleClient(server.url, TOKEN), OracleCell(kind="classic-partial"), ad.raw_dir, sleep=lambda s: None)
        self.assertEqual(self.ask(again, "q3").status, "failed")

    def test_the_same_manifest_across_the_run_passes(self):
        ad = self.adapter(self.serve(), "classic-partial")
        self.assertEqual([self.ask(ad, "q%d" % i).status for i in range(3)], ["ok", "ok", "ok"])


class SafetyTests(Case):
    def test_one_request_at_a_time(self):
        server = self.serve()
        ad = self.adapter(server)
        done = []
        threads = [threading.Thread(target=lambda i=i: done.append(self.ask(ad, "q%d" % i))) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(len(done), 4)
        self.assertEqual(server.max_in_flight, 1)

    def test_the_token_goes_only_to_a_loopback_address(self):
        for url in ("http://example.org:8765", "https://127.0.0.1:8765", "http://192.168.1.20:8765", "http://0.0.0.0:8765"):
            with self.assertRaises(OracleError) as ctx:
                OracleClient(url, TOKEN)
            self.assertNotIn(TOKEN, str(ctx.exception))
        OracleClient("http://127.0.0.1:8765", TOKEN)
        OracleClient("http://localhost:8765", TOKEN)

    def test_unknown_cell_kind(self):
        with self.assertRaises(ValueError):
            OracleCell(kind="nope").validate()

    def test_helpers(self):
        self.assertEqual(_cited_ids("a [101] b [102, 103] c [7][8] [x] [1;2]"), {101, 102, 103, 7, 8, 1, 2})
        self.assertEqual(_safe_run_id("bm pilot/2026 12:19"), "bm-pilot-2026-12:19")
        self.assertEqual(len(_safe_run_id("x" * 100)), 64)

    def test_the_run_file(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "run.env"
            with self.assertRaises(OracleError):
                load_run_env(f)
            f.write_text("BENCHMARK_ORACLE_URL=http://127.0.0.1:8765\n")
            with self.assertRaises(OracleError) as ctx:
                load_run_env(f)
            self.assertIn("BENCHMARK_TOKEN", str(ctx.exception))
            f.write_text("BENCHMARK_ORACLE_URL=http://127.0.0.1:8765\nBENCHMARK_TOKEN=%s\nOTHER=1\n" % TOKEN)
            env = load_run_env(f)
            self.assertEqual((env["BENCHMARK_ORACLE_URL"], env["BENCHMARK_TOKEN"]), ("http://127.0.0.1:8765", TOKEN))


class PreflightTests(Case):
    def test_a_good_server(self):
        server = self.serve()
        out = preflight(OracleClient(server.url, TOKEN))
        self.assertEqual((out["answer_model"], out["graph_source"], out["graph_version"]), ("claude-sonnet-5-5", "hosted_lightrag_graph", "fake-graph-v1"))
        self.assertTrue(out["commit"].startswith("fake0001abcd"))

    def test_each_way_it_can_be_wrong(self):
        cases = [
            (dict(), "wrong-" + TOKEN, "refused the benchmark token"),
            (dict(model="claude-sonnet-4-6"), TOKEN, "not 'claude-sonnet-5-5'"),
            (dict(graph_ready=False), TOKEN, "graph is not connected"),
            (dict(env="prod"), TOKEN, "not say it is a dev server"),
        ]
        for kw, token, needle in cases:
            server = self.serve(**kw)
            with self.assertRaises(OracleError) as ctx:
                preflight(OracleClient(server.url, token))
            self.assertIn(needle, str(ctx.exception))
            self.assertNotIn(TOKEN, str(ctx.exception))
        self.assertEqual(preflight(OracleClient(self.serve(graph_ready=False).url, TOKEN), need_graph=False)["answer_model"], "claude-sonnet-5-5")

    def test_a_server_that_is_not_running(self):
        import socket
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        with self.assertRaises(OracleError) as ctx:
            preflight(OracleClient("http://127.0.0.1:%d" % port, TOKEN))
        self.assertIn("run_oracle_local.command", str(ctx.exception))


class RunPilotTests(Case):
    def run_pilot(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = pilot_main(argv)
        return code, out.getvalue(), err.getvalue()

    def rows(self, d):
        return [json.loads(line) for line in (Path(d) / "answers.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_cells_are_parsed(self):
        cells = parse_cells("oracle:graph,sonnet-5-5:low")
        self.assertEqual((type(cells[0]).__name__, cells[0].cell), ("OracleCell", "meatcode:meatcode:graph:high"))
        self.assertEqual(type(cells[1]).__name__, "AnthropicCell")
        with self.assertRaises(ValueError):
            parse_cells("oracle:everything")

    def test_run_json_carries_the_condenser_block_with_the_keywords_and_a_graph_only_run_has_none(self):          # D68: my recording part
        with tempfile.TemporaryDirectory() as d:
            code, out, err = self.run_pilot(["--cells", "oracle:classic-full,oracle:classic-partial", "--no-langfuse", "--out", d, "--run-id", "t68"])
            rows = self.rows(d)
            run = json.loads((Path(d) / "run.json").read_text(encoding="utf-8"))
        self.assertEqual((code, err), (0, ""))
        block = run["condenser"]
        self.assertIn("benchmark adapter, not the product", block["condenser"])
        self.assertEqual(set(block["questions"]), {r["question_id"] for r in rows})
        for qid, one in block["questions"].items():
            self.assertTrue(one["terms"] and one["terms_n"] == len(one["terms"]), one)                                      # run.json is a private file: the terms are in it
            self.assertEqual(len(one["query_sha256"]), 64)
        for r in rows:
            self.assertEqual(r["retrieval_terms"], block["questions"][r["question_id"]]["terms"])                            # the same keywords, per answer, in answers.jsonl
            self.assertEqual(r["settings"]["retrieval_query_sha256"], block["questions"][r["question_id"]]["query_sha256"])
        with tempfile.TemporaryDirectory() as d:
            self.run_pilot(["--cells", "oracle:graph", "--no-langfuse", "--out", d, "--run-id", "t68g"])
            self.assertNotIn("condenser", json.loads((Path(d) / "run.json").read_text(encoding="utf-8")))

    def test_a_dry_run_of_the_meatcode_cells_needs_no_server_and_no_key(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, err = self.run_pilot(["--cells", "oracle:classic-full,oracle:graph", "--no-langfuse", "--out", d, "--run-id", "t1"])
            rows = self.rows(d)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(len(rows), 4)
        self.assertEqual({(r["arm"], r["vendor"], r["status"]) for r in rows}, {("meatcode", "meatcode", "ok")})
        self.assertEqual({r["cell_id"] for r in rows}, {"meatcode:meatcode:classic-full:high", "meatcode:meatcode:graph:high"})

    def test_three_repetitions_run_as_three_complete_rounds_and_resume_cleanly(self):
        argv = ["--cells", "oracle:classic-full,oracle:graph,sonnet-5-5:low", "--no-langfuse", "--run-id", "t3", "--repetitions", "3"]
        with tempfile.TemporaryDirectory() as d:
            code, out, err = self.run_pilot(argv + ["--out", d])
            rows = self.rows(d)
            code2, out2, err2 = self.run_pilot(argv + ["--out", d])           # same run id again: everything is already recorded
            rows2 = self.rows(d)
            raw_files = list((Path(d) / "raw").iterdir())
        self.assertEqual((code, err, code2, err2), (0, "", 0, ""))
        self.assertIn("a full run is 2 questions x 3 cells x 3 repetitions = 18", out)
        self.assertEqual(len(rows), 18)
        self.assertEqual([r["repetition"] for r in rows], [1] * 6 + [2] * 6 + [3] * 6)       # complete rounds, in order
        self.assertEqual(len({r["trace_id"] for r in rows}), 18)
        groups = {}
        for r in rows:
            groups.setdefault((r["question_id"], r["cell_id"]), []).append(r["repetition"])
        self.assertEqual(len(groups), 6)
        self.assertTrue(all(sorted(v) == [1, 2, 3] for v in groups.values()))               # a scorer can group by (question, cell)
        self.assertTrue(all(r["status"] == "ok" and r["schema_version"] == 3 for r in rows))
        self.assertIn("0 answers to run", out2)
        self.assertEqual(len(rows2), 18)                                                      # nothing was answered twice
        self.assertEqual(len(raw_files), len({f.name for f in raw_files}))

    def test_one_oracle_cell_keeps_its_repetitions_apart(self):
        server = self.serve()
        ad = self.adapter(server, kind="graph")
        r1 = ad.answer(run_id="bm-test-1", question_id="q1", question_text=QUESTION, system_text=PERSONA, repetition=1)
        r2 = ad.answer(run_id="bm-test-1", question_id="q1", question_text=QUESTION, system_text=PERSONA, repetition=2)
        self.assertEqual((r1.status, r2.status, r1.repetition, r2.repetition), ("ok", "ok", 1, 2))
        self.assertNotEqual(r1.trace_id, r2.trace_id)
        self.assertTrue(set(r1.raw_paths).isdisjoint(r2.raw_paths))
        posts = [p for p in server.requests if p["method"] == "POST"]
        sessions = [p["headers"].get("X-KG-Session") or p["headers"].get("x-kg-session") for p in posts]
        self.assertEqual(len(set(sessions)), 2)                                               # a blank graph session for each repetition
        self.assertEqual(posts[0]["body"], posts[1]["body"])                                  # the server is told nothing that tells the repetitions apart

    def test_a_live_run_checks_the_server_first_and_records_the_preflight(self):
        server = self.serve()
        with tempfile.TemporaryDirectory() as d:
            env = Path(d) / "run.env"
            env.write_text("BENCHMARK_ORACLE_URL=%s\nBENCHMARK_TOKEN=%s\n" % (server.url, TOKEN))
            questions = Path(d) / "q.jsonl"
            questions.write_text(json.dumps({"id": "q1", "text": QUESTION}) + "\n")
            persona = Path(d) / "persona.txt"
            persona.write_text(PERSONA)
            out_dir = Path(d) / "out"
            with mock.patch("benchmark.run_pilot.build_condenser",            # D68: a live run builds the keyword condenser; here a fake one, never the real API
                            lambda cells, out, live, client=None: Condenser(FakeCondenserClient(), out)):
                code, out, err = self.run_pilot(["--live", "--confirm-spend", "--cells", "oracle:classic-full,oracle:graph", "--questions", str(questions),
                                                 "--system-file", str(persona), "--oracle-env", str(env), "--out", str(out_dir), "--no-langfuse",
                                                 "--max-answers", "2"])
            rows = self.rows(out_dir)
            preflight_file = json.loads((out_dir / "oracle_preflight.json").read_text())
            raw_text = "".join(f.read_text(encoding="utf-8") for f in (out_dir / "raw").iterdir())
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(sorted(r["status"] for r in rows), ["ok", "ok"])
        self.assertEqual(preflight_file["answer_model"], "claude-sonnet-5-5")
        self.assertIn("Oracle preflight ok", out)
        self.assertNotIn(TOKEN, out + err + json.dumps(rows) + raw_text)
        posts = [r for r in server.requests if r["method"] == "POST"]
        self.assertEqual({p["body"]["benchmark"]["system_extra"] for p in posts}, {PERSONA})     # the persona text reached both cells

    def test_a_live_run_without_the_server_stops_with_a_clear_message(self):
        with tempfile.TemporaryDirectory() as d:
            questions = Path(d) / "q.jsonl"
            questions.write_text(json.dumps({"id": "q1", "text": QUESTION}) + "\n")
            code, out, err = self.run_pilot(["--live", "--confirm-spend", "--cells", "oracle:graph", "--questions", str(questions),
                                             "--oracle-env", str(Path(d) / "missing.env"), "--out", str(Path(d) / "out"), "--no-langfuse"])
        self.assertEqual(code, 2)
        self.assertIn("run_oracle_local.command", err)
        self.assertNotIn("ANTHROPIC_API_KEY", err)                                       # model cells were not asked for, so no key is needed


if __name__ == "__main__":
    unittest.main(verbosity=1)
