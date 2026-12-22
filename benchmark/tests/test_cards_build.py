# Last updated: 2026-12-22 11:04 UTC · Claude (Sonnet 5.5, advisory 2) · reply parser tests: text after the object, objects without the answer keys · earlier 2026-12-21 23:32 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D94): tests for cards_build.py (passages, string check, hard cost cap, resume, table, spot-check), on fakes only
"""Run:  /usr/local/bin/python3 benchmark/tests/test_cards_build.py   (from anywhere). No network, no database, no key."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import cards_build as CB
from benchmark import evidence_cards as EC
from benchmark.fakes import FakeAnthropicClient, message, text_block

SAMPLE_TEXT = "Ten trained panellists scored each sample. All treatments were prepared in triplicate."
FILLER = "This passage discusses volatile compounds and heating without stating any design numbers. " * 6


def reply(sample=None, replicates=None, **kw):
    return message([text_block(json.dumps({"sample": {"quote": sample}, "replicates": {"quote": replicates}}))], input_tokens=kw.get("i", 1500), output_tokens=kw.get("o", 60))


class FakeCursor:
    def __init__(self, tables):
        self.tables, self.sql = tables, ""

    def execute(self, sql, args=None):
        self.sql = sql

    def fetchall(self):
        for key, rows in self.tables.items():
            if key in self.sql:
                return rows
        return []


class FakeConn:
    def __init__(self, tables):
        self.tables = tables

    def cursor(self):
        return FakeCursor(self.tables)


class PassageTests(unittest.TestCase):
    def test_only_chunks_with_a_sample_or_replicate_cue_are_chosen_best_first_but_returned_in_reading_order(self):
        chunks = [FILLER, "Samples were run in triplicate.", FILLER, SAMPLE_TEXT, "n = 12 panelists, in duplicate and in triplicate."]
        got = CB.select_passages(chunks, k=2)
        self.assertEqual(len(got), 2)
        self.assertIn("n = 12 panelists", got[1])                                  # the chunk with the most distinct cues is kept, and it is later in the text
        self.assertIn("Ten trained panellists", got[0])
        self.assertEqual(CB.select_passages([FILLER, FILLER]), [])
        self.assertEqual(CB.select_passages([]), [])

    def test_a_long_chunk_is_cut_around_its_first_cue(self):
        long = "x " * 3000 + SAMPLE_TEXT + " y" * 3000
        (p,) = CB.select_passages([long], clip=400)
        self.assertLessEqual(len(p), 400)
        self.assertIn("Ten trained panellists", p)

    def test_the_request_has_the_generic_system_no_tools_and_the_passages_numbered(self):
        req = CB.extraction_request(["First.", "Second."])
        self.assertEqual((req["system"], req["max_tokens"], req["output_config"]), (CB.EXTRACT_SYSTEM, CB.MAX_TOKENS, {"effort": "low"}))
        self.assertNotIn("tools", req)
        self.assertEqual(req["messages"][0]["content"], "PASSAGE 1\nFirst.\n\nPASSAGE 2\nSecond.")
        self.assertGreater(CB.worst_case_usd(req), CB.expected_usd(req))


class QuoteTests(unittest.TestCase):
    def test_a_reply_is_read_as_two_quotes_or_none(self):
        self.assertEqual(CB.parse_extraction('{"sample": {"quote": "ten panellists"}, "replicates": {"quote": null}}'), {"sample": "ten panellists", "replicates": None})
        self.assertEqual(CB.parse_extraction('x {"sample": "n = 3", "replicates": ""} y'), {"sample": "n = 3", "replicates": None})
        for bad in ("nothing", '{"sample": '):
            with self.assertRaises(CB.CardsError):
                CB.parse_extraction(bad)

    def test_words_or_braces_after_the_object_do_not_spoil_the_reading(self):
        # the first live run lost 37 of 184 replies to "Extra data": the object was fine, text followed it
        want = {"sample": "n = 3", "replicates": "in triplicate"}
        for reply in ('{"sample": "n = 3", "replicates": "in triplicate"}\n\nNote: quotes copied word for word.',
                      '```json\n{"sample": "n = 3", "replicates": "in triplicate"}\n```\nThe {first} passage states it.',
                      '{"sample": "n = 3", "replicates": "in triplicate"} {"sample": null, "replicates": null}',
                      'Here is the result: {"sample": "n = 3", "replicates": "in triplicate"}'):
            self.assertEqual(CB.parse_extraction(reply), want, reply)

    def test_an_object_without_the_answer_keys_is_never_taken_and_a_broken_one_is_still_an_error(self):
        for bad in ('{"quote": "n = 3"}', 'see {"a": 1} and {"b": 2}', '{"sample": "n = 3", "replicates": }', '{"sample": {"quote": "n = 3"'):
            with self.assertRaises(CB.CardsError, msg=bad):
                CB.parse_extraction(bad)

    def test_a_quote_that_is_not_in_the_passages_is_dropped_and_counted_and_a_real_one_is_kept(self):
        kept, failed = CB.validate_quotes({"sample": "Ten trained panellists", "replicates": "in quadruplicate"}, [SAMPLE_TEXT])
        self.assertEqual((kept, failed), ({"sample": "Ten trained panellists", "replicates": None}, {"sample": False, "replicates": True}))
        kept, failed = CB.validate_quotes({"sample": None, "replicates": None}, [SAMPLE_TEXT])
        self.assertEqual((kept, failed), ({"sample": None, "replicates": None}, {"sample": False, "replicates": False}))

    def test_a_quote_longer_than_the_limit_is_dropped_even_if_it_is_in_the_text(self):
        long = "word " * 200
        kept, failed = CB.validate_quotes({"sample": long.strip()}, [long])
        self.assertEqual((kept["sample"], failed["sample"]), (None, True))

    def test_the_context_shows_the_text_around_the_quote(self):
        self.assertIn("scored each sample", CB.context_around("Ten trained panellists", [SAMPLE_TEXT]))
        self.assertEqual(CB.context_around(None, [SAMPLE_TEXT]), "")
        self.assertEqual(CB.context_around("absent", [SAMPLE_TEXT]), "")


class CapTests(unittest.TestCase):
    def test_the_guard_reserves_before_a_call_settles_after_and_refuses_what_could_pass_the_cap(self):
        g = CB.CostGuard(1.0)
        self.assertTrue(g.reserve(0.6))
        self.assertFalse(g.reserve(0.5))                          # 0.6 reserved + 0.5 > 1.0
        g.settle(0.6, 0.2)
        self.assertTrue(g.reserve(0.7))                           # 0.2 spent + 0.7 <= 1.0
        self.assertAlmostEqual(g.spent, 0.2)
        g.settle(0.7, 0.7)
        self.assertFalse(g.reserve(0.2))                          # 0.9 spent


class ExtractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.progress = self.tmp / "p.jsonl"

    def papers(self):
        return {1: [FILLER, SAMPLE_TEXT], 2: [FILLER, "We used n = 6 animals in two independent batches."], 3: [FILLER, FILLER]}

    def test_each_paper_with_a_cue_costs_one_call_a_paper_without_one_costs_none_and_a_made_up_quote_is_dropped(self):
        client = FakeAnthropicClient([reply("Ten trained panellists", "in triplicate"), reply("n = 99 animals", "two independent batches")])
        rep = CB.extract_all(self.papers(), client, self.progress, workers=1)
        self.assertEqual((rep.papers_total, rep.asked, rep.no_passage, rep.done, rep.errors, rep.stopped_by_cap), (3, 2, 1, 3, 0, False))
        self.assertEqual((rep.sample_found, rep.replicates_found, rep.failed_string_check), (2 - 1, 2, 1))
        self.assertEqual(rep.spent_usd, round(2 * (1500 * 2.0 / 1e6 + 60 * 10.0 / 1e6), 6))
        recs = CB.load_progress(self.progress)
        self.assertEqual(recs[1]["sample"], {"quote": "Ten trained panellists"})
        self.assertIsNone(recs[2]["sample"])                                               # "n = 99 animals" is not in the text
        self.assertEqual(recs[2]["replicates"], {"quote": "two independent batches"})
        self.assertEqual((recs[3]["calls"], recs[3]["no_passage"], recs[3]["cost"]), (0, True, 0.0))
        self.assertIn("scored each sample", recs[1]["context"]["sample"])
        self.assertEqual(len(client.messages.requests), 2)

    def test_a_second_run_asks_nobody_again_and_does_not_pay_twice(self):
        CB.extract_all(self.papers(), FakeAnthropicClient([reply("Ten trained panellists"), reply(None)]), self.progress, workers=1)
        client = FakeAnthropicClient([])
        rep = CB.extract_all(self.papers(), client, self.progress, workers=1)
        self.assertEqual((rep.asked, rep.skipped_resume, len(client.messages.requests)), (0, 3, 0))
        self.assertGreater(rep.spent_usd, 0)                                               # the earlier spend still counts toward the cap

    def test_the_cap_stops_the_run_before_the_call_that_could_pass_it_and_the_rest_are_not_reached(self):
        req = CB.extraction_request(CB.select_passages(self.papers()[1]))
        cap = CB.worst_case_usd(req) * 1.5                                                  # room for one call's worst case, not for two
        client = FakeAnthropicClient([reply("Ten trained panellists", "in triplicate", i=1200, o=900), reply(None), reply(None)])   # a call that costs about its worst case
        rep = CB.extract_all(self.papers(), client, self.progress, cap=cap, workers=1)
        self.assertTrue(rep.stopped_by_cap)
        self.assertLessEqual(rep.spent_usd, cap)
        self.assertEqual((rep.asked, len(client.messages.requests)), (1, 1))
        self.assertEqual(sorted(rep.not_reached), [2, 3])                                   # paper 2 could not be afforded; paper 3 was behind it
        self.assertNotIn(2, CB.load_progress(self.progress))                               # not marked as looked at: a later run asks it

    def test_a_failed_call_is_recorded_charged_at_the_expected_cost_and_asked_again_next_time(self):
        client = FakeAnthropicClient([RuntimeError("bad request"), reply("n = 6 animals")])
        rep = CB.extract_all({2: self.papers()[2]}, client, self.progress, workers=1)
        self.assertEqual((rep.errors, rep.asked, rep.done), (1, 1, 0))
        self.assertGreater(rep.spent_usd, 0)
        self.assertIn("RuntimeError", CB.load_progress(self.progress)[2]["error"])
        rep2 = CB.extract_all({2: self.papers()[2]}, client, self.progress, workers=1)
        self.assertEqual((rep2.errors, rep2.done, rep2.skipped_resume), (0, 1, 0))
        self.assertEqual(CB.load_progress(self.progress)[2]["sample"], {"quote": "n = 6 animals"})

    def test_an_unparseable_reply_is_an_error_not_a_card(self):
        rep = CB.extract_all({1: self.papers()[1]}, FakeAnthropicClient([message([text_block("I cannot tell.")])]), self.progress, workers=1)
        self.assertEqual((rep.errors, rep.done), (1, 0))

    def test_a_transient_error_is_retried_once(self):
        class Overloaded(Exception):
            status_code = 529
        slept = []
        rep = CB.extract_all({1: self.papers()[1]}, FakeAnthropicClient([Overloaded("busy"), reply("Ten trained panellists")]), self.progress, workers=1, sleep=slept.append)
        self.assertEqual((rep.errors, rep.done, slept), (0, 1, [2.0]))

    def test_an_unknown_model_is_refused_before_anything_is_asked(self):
        with self.assertRaises(ValueError):
            CB.extract_all(self.papers(), FakeAnthropicClient([]), self.progress, model="nope")


class TableTests(unittest.TestCase):
    def rows(self):
        return {1: {"study_type": "experimental", "year": 2024, "journal": "J", "main_claim": "Claim.", "matrix": ["Pork analogue"], "method": ["GC-MS"], "title": "Paper one"},
                2: {"study_type": None, "year": 2021, "journal": None, "main_claim": None, "matrix": [], "method": [], "title": "Paper two"}}

    def test_the_rows_come_from_the_corpus_table_and_the_documents_from_the_chunk_table(self):
        conn = FakeConn({"from sources": [(1, "experimental", 2024, "J", "Claim.", ["Pork analogue"], ["GC-MS"], "Paper one")],
                         "lightrag_vdb_chunks": [("a.txt", "one"), ("a.txt", "two"), ("b.txt", "three")]})
        self.assertEqual(CB.fetch_rows(conn)[1]["title"], "Paper one")
        self.assertEqual(CB.fetch_doc_texts(conn), {"a.txt": ["one", "two"], "b.txt": ["three"]})

    def test_a_graph_document_without_a_corpus_row_gets_no_extraction(self):
        from benchmark import graph_local as G
        h = "a" * 20
        resolver = G.PaperResolver({h: {"id": 195, "title": "P", "year": 2024, "doi": "10.1/x"}})
        got = CB.papers_with_text({"doi-%s.txt" % h: ["c1", "c2"], "other.pdf": ["c3"]}, resolver)
        self.assertEqual(got, {195: ["c1", "c2"]})

    def test_the_table_has_every_corpus_row_and_the_quotes_of_the_papers_that_were_looked_at(self):
        progress = {1: {"id": 1, "sample": {"quote": "ten panellists"}, "replicates": None}, 2: {"id": 2, "error": "x"}}
        book = EC.CardBook.from_json(CB.build_table_text(self.rows(), progress))
        self.assertEqual((sorted(book.cards), book.extraction_done), ([1, 2], True))
        self.assertEqual((book.cards[1].sample, book.cards[1].extraction_done), ("ten panellists", True))
        self.assertFalse(book.cards[2].recorded)
        self.assertFalse(book.cards[2].extraction_done)                                    # the failed one was not looked at
        plain = EC.CardBook.from_json(CB.build_table_text(self.rows(), {}))
        self.assertFalse(plain.extraction_done)

    def test_the_spot_check_list_is_a_seeded_draw_of_papers_with_a_quote_and_shows_the_context(self):
        progress = {i: {"id": i, "sample": {"quote": "n = %d" % i}, "replicates": None, "context": {"sample": "text around n = %d" % i}} for i in range(1, 41)}
        progress[99] = {"id": 99, "sample": None, "replicates": None}
        rows = {i: {"title": "Paper %d" % i} for i in range(1, 41)}
        a, b = CB.spot_check_text(rows, progress, n=25, seed=21), CB.spot_check_text(rows, progress, n=25, seed=21)
        self.assertEqual(a, b)
        self.assertEqual(a.count("\n## ["), 25)
        self.assertNotIn("[99]", a)
        self.assertIn("context: ...text around n =", a)
        self.assertNotEqual(a, CB.spot_check_text(rows, progress, n=25, seed=22))


class CommandLineTests(unittest.TestCase):
    def test_the_plan_text_counts_papers_and_prices_them_under_the_cap(self):
        text, exp, worst = CB.plan_text({1: [FILLER, SAMPLE_TEXT], 2: [FILLER]}, CB.DEFAULT_MODEL, 5.0)
        self.assertIn("Papers with graph text and a corpus row: 2. With a passage that looks like it states a sample or replicates: 1 (the other 1 need no call).", text)
        self.assertIn("cap 5.00 USD", text)
        self.assertGreater(worst, exp)
        self.assertGreater(exp, 0)

    def test_extract_without_confirm_spend_or_a_key_stops_before_anything_is_asked(self):
        import contextlib
        import io
        from unittest import mock
        g = FakeConn({"from sources": [], "lightrag_vdb_chunks": []})
        with mock.patch.object(CB, "_connect", return_value=g), mock.patch("benchmark.graph_local.source_maps", return_value=({}, {})),                 mock.patch.dict("os.environ", {}, clear=False), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            out = Path(tempfile.mkdtemp())
            self.assertEqual(CB.main(["--mode", "extract", "--out-dir", str(out)]), 2)
            self.assertEqual(CB.main(["--mode", "extract", "--out-dir", str(out), "--confirm-spend"]), 2)
            self.assertEqual(CB.main(["--mode", "plan", "--out-dir", str(out)]), 0)
            self.assertEqual(CB.main(["--mode", "table", "--out-dir", str(out)]), 0)
            self.assertTrue((out / "evidence_cards_v1.json").exists())
            __import__("shutil").rmtree(out, ignore_errors=True)


class HygieneTests(unittest.TestCase):
    def test_the_module_holds_no_address_or_key(self):
        text = Path(CB.__file__).read_text(encoding="utf-8")
        for bad in ("postgres://", "postgresql://", "sk-ant", "neon.tech"):
            self.assertNotIn(bad, text)

    def test_the_default_cap_is_the_5_usd_lior_set(self):
        self.assertEqual(CB.CAP_USD, 5.0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
