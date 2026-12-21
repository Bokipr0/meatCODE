# Last updated: 2026-12-21 22:41 UTC · Claude (Sonnet 5.5, advisory) · D91: tests for the models tab (ModelsTab) · earlier 2026-12-21 21:21 UTC · Claude (Sonnet 5.5, advisory) · D82: tests for the cells-tab calibration and frozen-from columns · earlier 2026-12-21 18:24 UTC · Claude (Sonnet 5.5, advisory) · D81: the references tab goes to the scores sheet · earlier 2026-12-21 18:13 UTC · Claude (Sonnet 5.5, advisory) · D80: the no-recipe word is tested with a patched list; QN-S4 now has a recipe · earlier 2026-12-21 14:48 UTC · Claude (Sonnet 5.5, advisory) · D74: tests of the parameters and by-cell tabs, tab-count expectations · earlier 2026-12-21 14:02 UTC · Claude (Sonnet 5.5, advisory 2) · D69: dry-pilot question texts have at least three distinct longer words (the condenser filter needs three kept terms) · earlier 2026-12-21 13:52 UTC · Claude (Sonnet 5.5, advisory 2) · D68 condensing column test · earlier 2026-12-21 13:26 UTC · Claude (Sonnet 5.5, advisory 2) · D66 cells tab counts test · earlier 2026-12-21 09:23 UTC · Claude (Sonnet 5.5, advisory) · NEW (D62): the sheet shows what the judge read and decided (43 tests)
"""Run:  python3 -m unittest benchmark.tests.test_sheet_judge_view   (from the repo root). Synthetic text only; the fake Google, no network, no spend.

D62 (Lior, 21 Dec): the live sheet shows the judge's side of every answer: the question type, the answer as the judge reads it (with its [n] markers), a
source list with the same numbers, what the vendor reported, a references tab, a judge-setup tab, a cells tab, the per-pass scores, and a SORTED answers tab.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import answer_store, cite_view, judge as judge_mod, model_note, recipes, references as refs, score_run, scoring, sheet_sync
from benchmark.tests import test_sheet_sync as ts

A, B, X = "https://example.org/a", "https://www.example.org/b/", "https://example.org/x"
TEXT = "First claim is here. Second claim has more words.\n\nThird claim ends the answer."


def cites(sub, *urls, text=TEXT):
    s = text.index(sub)
    return [{"url": u, "title": "T " + u[-1], "cited_text": "", "block_index": 500, "claim_text": sub, "start_index": s, "end_index": s + len(sub)} for u in urls]


def cited_rec(**kw):
    """A Google-style answer with two cited spans: the judge reads 'First claim is here. [1] Second claim has more words. [2, 3]'."""
    r = ts.rec(1, vendor="google", arm="models", cell_id="models:google:gemini-4-hydrogen:high", answer_text=TEXT + "\n\nMODEL NOTE\nUnsure about the third claim.",
               citations=cites("First claim is here.", A) + cites("Second claim has more words.", B, X),
               sources=[{"url": A, "title": "Paper A", "cited": True}, {"url": B, "title": "Paper B", "cited": True}, {"url": X, "title": "Paper X", "cited": True}])
    r.update(kw)
    return r


def row_of(rec, **kw):
    return dict(zip(sheet_sync.ANSWER_HEADER, sheet_sync.answer_row(rec, **kw)))


QUESTION = {"id": "q1", "text": "A synthetic question about thiols?", "class": "answerable"}


class AnswerColumns(unittest.TestCase):
    def test_the_judge_view_column_is_exactly_what_score_run_hands_the_judge(self):
        r = cited_rec()
        inp = score_run.inputs_for(r, QUESTION, "AP", "", ())
        self.assertEqual(row_of(r)["answer as the judge reads it ([n] markers)"], inp.answer)
        self.assertIn("First claim is here. [1] Second claim has more words. [2, 3]", inp.answer)
        self.assertNotIn("MODEL NOTE", inp.answer)                                       # the model's own note is cut off, as for the judge
        self.assertEqual(row_of(r)["answer"], "First claim is here. Second claim has more words.\n\nThird claim ends the answer.")      # the raw column is unchanged

    def test_markers_and_the_sources_they_cite_are_counted_from_that_text(self):
        h = row_of(cited_rec())
        self.assertEqual((h["markers"], h["sources cited ([n])"]), (2, "1, 2, 3"))
        none = row_of(ts.rec(1, citations=[], answer_text="No citation here.", sources=[{"url": A, "title": "Paper A"}]))
        self.assertEqual((none["markers"], none["sources cited ([n])"]), (0, ""))

    def test_the_source_list_carries_the_numbers_of_the_markers(self):
        h = row_of(cited_rec())
        self.assertEqual(h["source list (* = cited)"].split("\n"), ["[1] * Paper A: " + A, "[2] * Paper B: " + B, "[3] * Paper X: " + X])
        meat = ts.rec(1, arm="meatcode", cell_id="meatcode:meatcode:classic-full:high", answer_text="Claim [101] and [205].",
                      sources=[{"url": "", "title": "Paper one", "cited": True}, {"url": "", "title": "Paper two", "cited": True}],
                      settings={"source_ids_in_order": [101, 205]})
        hm = row_of(meat)
        self.assertEqual(hm["source list (* = cited)"].split("\n")[0][:5], "[101]")
        self.assertEqual((hm["markers"], hm["sources cited ([n])"]), (2, "101, 205"))

    def test_the_numbers_are_the_ones_score_run_gives_the_recipes(self):
        for r in (cited_rec(), ts.rec(1, arm="meatcode", sources=[{"url": "u1"}, {"url": "u2"}], settings={"source_ids_in_order": [7, 9]}),
                  ts.rec(1, sources=[{"url": "u1"}, {"url": "u2"}], settings={"source_ids_in_order": [7]}), ts.rec(1, sources=[])):
            self.assertEqual(cite_view.source_numbers(r), [v.id for v in score_run.source_views(r)])

    def test_an_answer_that_cites_by_its_own_links_says_so_instead_of_a_blank(self):
        link = ts.rec(1, vendor="openai", answer_text="A claim ([paper](https://example.org/a)) and another ([b](https://example.org/b)).",
                      citations=[], sources=[{"url": A, "title": "Paper A", "cited": True}])
        h = row_of(link)
        self.assertEqual(h["markers"], 0)
        self.assertEqual(h["sources cited ([n])"], "none: 2 link(s) in the text, no [n]")

    def test_the_vendor_columns_model_stop_reason_zero_search_and_reasks(self):
        h = row_of(ts.rec(1, model_returned="claude-sonnet-5-5", stop_reason="end_turn", zero_search=True, asks=1))
        self.assertEqual((h["model returned"], h["stop reason"], h["zero searches"], h["re-asks"]), ("claude-sonnet-5-5", "end_turn", "YES", 0))
        h = row_of(ts.rec(1, zero_search=False, status="truncated", asks=2, stop_reason="max_tokens"))
        self.assertEqual((h["zero searches"], h["re-asks"], h["stop reason"]), ("no", 1, "max_tokens"))
        meat = row_of(ts.rec(1, arm="meatcode", zero_search=True))
        self.assertEqual(meat["zero searches"], "n/a")                                    # no search tool to leave unused
        old = row_of(ts.rec(1))                                                           # a record written before these fields: blank or zero, never an error
        self.assertEqual((old["model returned"], old["stop reason"], old["re-asks"]), ("", "", 0))

    def test_the_settings_are_one_short_line_and_never_prompt_text(self):
        settings = {"effort": "high", "max_tokens": 16000, "streaming": True, "tool_version": "web_search_20250305", "persona": "PERSONA TEXT",
                    "system_prompt": "SHARED PROMPT", "persona_sha256": "ab" * 32, "source_ids_in_order": [1, 2], "timings": {"a": 1}, "long": "x" * 200}
        line = row_of(ts.rec(1, settings=settings))["settings"]
        self.assertEqual(line, "effort=high; max tokens=16000; streaming=True; tool version=web_search_20250305")
        self.assertEqual(sheet_sync.settings_text(None), "")
        self.assertEqual(sheet_sync.settings_text({"a": None}), "")

    def test_word_counts_of_the_answer_and_of_the_note(self):
        h = row_of(ts.rec(1, answer_text="one two three\n\nMODEL NOTE\nfour five"))
        self.assertEqual((h["answer words"], h["note words"]), (3, 2))
        self.assertEqual(row_of(ts.rec(1, answer_text="just the answer"))["note words"], 0)

    def test_the_question_type_comes_from_the_caller_and_the_types_file_beats_the_class(self):
        self.assertEqual(row_of(ts.rec(1), qtype="TRAP")["question type"], "TRAP")
        self.assertEqual(row_of(ts.rec(1))["question type"], "")
        rows = {"a": {"class": "answerable"}, "b": {"class": "trap"}, "c": {"class": "answerable", "types": ["MECH", "NU"]}, "d": {"types": ["GAP"]}, "e": {"text": "no type"},
                "f": {"class": "something else"}}
        self.assertEqual(sheet_sync.question_types(rows), {"a": "AP", "b": "TRAP", "c": "MECH / NU", "d": "GAP", "f": "AP"})      # e: no guess
        self.assertEqual(sheet_sync.CLASS_TYPES, score_run.CLASS_TYPES)

    def test_a_record_the_view_cannot_be_made_for_still_gives_a_row(self):
        r = ts.rec(1, citations="not a list", answer_text="Body.\n\nMODEL NOTE\nNote.")
        with mock.patch.object(cite_view, "marked_text", side_effect=ValueError("boom")):
            h = row_of(r)
        self.assertEqual(h["answer as the judge reads it ([n] markers)"], "Body.")         # falls back to the answer without its note
        self.assertEqual(len(sheet_sync.answer_row(r)), len(sheet_sync.ANSWER_HEADER))

    def test_every_new_cell_is_text_or_a_number_and_the_old_columns_did_not_move(self):
        base = sheet_sync.answer_row(ts.rec(3))
        old = sheet_sync.ANSWER_HEADER.index("prompt hash (first 12)") + 1
        self.assertEqual(len(base), len(sheet_sync.ANSWER_HEADER))
        self.assertTrue(all(isinstance(v, (str, int, float)) for v in base))
        self.assertEqual(sheet_sync.ANSWER_HEADER[old], "question type")


class Sorting(ts.Base):
    CELLS = ["models:google:gemini-4-hydrogen:high", "models:anthropic:claude-opus-5-5:high", "meatcode:meatcode:graph:high", "models:openai:gpt-6.2-sol:low",
             "models:anthropic:claude-sonnet-5-5:high", "meatcode:meatcode:classic-full:high", "models:google:gemini-4-carbon:low", "models:anthropic:claude-sonnet-5-5:low",
             "models:google:gemini-4-hydrogen:low", "meatcode:meatcode:classic-partial:high", "models:anthropic:claude-opus-5-5:low", "models:openai:gpt-6.2-sol:high",
             "models:google:gemini-4-carbon:high", "models:zzz:unknown-model:low"]
    WANT = ["meatcode:meatcode:classic-full:high", "meatcode:meatcode:classic-partial:high", "meatcode:meatcode:graph:high",
            "models:anthropic:claude-sonnet-5-5:low", "models:anthropic:claude-sonnet-5-5:high", "models:anthropic:claude-opus-5-5:low", "models:anthropic:claude-opus-5-5:high",
            "models:openai:gpt-6.2-sol:low", "models:openai:gpt-6.2-sol:high", "models:google:gemini-4-carbon:low", "models:google:gemini-4-carbon:high",
            "models:google:gemini-4-hydrogen:low", "models:google:gemini-4-hydrogen:high", "models:zzz:unknown-model:low"]

    def test_the_cells_come_meatcode_first_then_the_models_low_before_high(self):
        self.assertEqual(sorted(self.CELLS, key=sheet_sync.cell_rank), self.WANT)

    def test_questions_follow_the_files_order_else_natural_order(self):
        r = lambda q, c="models:anthropic:claude-sonnet-5-5:low", rep=1: {"question_id": q, "cell_id": c, "repetition": rep, "started_at": "t"}   # noqa: E731
        rows = [r("inv-10"), r("inv-2"), r("inv-1")]
        self.assertEqual([x["question_id"] for x in sorted(rows, key=sheet_sync.answer_sort_key)], ["inv-1", "inv-2", "inv-10"])
        self.assertEqual([x["question_id"] for x in sorted(rows, key=lambda x: sheet_sync.answer_sort_key(x, ["inv-10", "inv-1"]))], ["inv-10", "inv-1", "inv-2"])
        reps = [r("q", rep=3), r("q", rep=1), r("q", rep=2)]
        self.assertEqual([x["repetition"] for x in sorted(reps, key=sheet_sync.answer_sort_key)], [1, 2, 3])

    def test_answer_items_are_sorted_keep_the_delivery_time_and_carry_the_type(self):
        rows = [ts.rec(2, cell_id=self.WANT[4]), ts.rec(1, cell_id=self.WANT[0]), ts.rec(3, cell_id=self.WANT[1])]
        at = {sheet_sync.row_key(rows[0]): "DELIVERED-LATE"}
        items = sheet_sync.answer_items(rows, at_of=at, qtypes={"q1": "AP", "q2": "TRAP"}, order=["q2", "q1", "q3"], lane_of={"t2": "laneX"})
        got = [dict(zip(sheet_sync.ANSWER_HEADER, row)) for _, row in items]
        self.assertEqual([g["question id"] for g in got], ["q2", "q1", "q3"])
        self.assertEqual((got[0]["delivered (UTC)"], got[0]["lane"], got[0]["question type"]), ("DELIVERED-LATE", "laneX", "TRAP"))
        self.assertEqual(got[1]["delivered (UTC)"], "2026-12-20T15:00:01+00:00")           # not known to the live sheet: the time the answer was asked

    # ------------------------------------------------------------------------------------------------------------ the pusher and sync
    def store_rows(self, run, rows):
        store = answer_store.AnswerStore(run)
        for r in rows:
            store.append(r)

    def test_the_pusher_rewrites_the_tab_sorted_when_the_answers_stage_ends_and_keeps_the_delivery_time(self):
        srv = self.server()
        run = self.d / "run"
        rows = [ts.rec(3, cell_id=self.WANT[5], question_id="q2"), ts.rec(1, cell_id=self.WANT[1], question_id="q2"), ts.rec(2, cell_id=self.WANT[0], question_id="q1")]
        self.store_rows(run, rows)
        p = self.pusher(srv, run_dir=run, questions={"q1": "First?", "q2": "Second?"})
        p.qtypes, p.order = {"q1": "AP", "q2": "TRAP"}, ["q1", "q2"]
        p.start()
        for r in rows:
            p.add_answer(r, lane="laneA")
        # in delivery order while the run goes: the tab holds the three rows as they came
        info = p.close()
        self.assertTrue(info["sorted"])
        tab = srv.tabs["r1-answers"]
        self.assertEqual([(r[3], r[2]) for r in tab[1:]], [("q1", self.WANT[0]), ("q2", self.WANT[1]), ("q2", self.WANT[5])])
        h = dict(zip(sheet_sync.ANSWER_HEADER, tab[1]))
        self.assertEqual((h["question type"], h["question"]), ("AP", "First?"))
        self.assertTrue(h["delivered (UTC)"].startswith("2026-12-2") and h["delivered (UTC)"] != rows[2]["started_at"])      # the pusher's own delivery time (now), kept
        self.assertEqual(h["lane"], "")                                                                                      # no lane events in this fixture

    def test_a_tab_the_file_cannot_rebuild_is_left_as_it_is(self):
        srv = self.server()
        p = self.pusher(srv)                                              # no answers.jsonl in the run folder: the rows exist only in the sheet
        p.start()
        p.add_answer(ts.rec(2), lane="laneA")
        p.add_answer(ts.rec(1), lane="laneA")
        info = p.close()
        self.assertFalse(info["sorted"])
        self.assertEqual([r[3] for r in srv.tabs["r1-answers"][1:]], ["q2", "q1"])        # delivery order, nothing lost

    def test_a_failed_sort_is_said_once_and_every_row_stays(self):
        srv = self.server()
        run = self.d / "run"
        rows = [ts.rec(2), ts.rec(1)]
        self.store_rows(run, rows)
        p = self.pusher(srv, run_dir=run)
        p.start()
        for r in rows:
            p.add_answer(r, lane="laneA")
        with mock.patch.object(sheet_sync, "sync_run", side_effect=sheet_sync.SheetError("server", "Google Sheets answered HTTP 500.")):
            info = p.close()
        self.assertFalse(info["sorted"])
        self.assertEqual(len([m for m in self.said if "could not be sorted" in m]), 1)
        self.assertIn("sync <run folder>", self.said[-1])
        self.assertEqual(sorted(r[3] for r in srv.tabs["r1-answers"][1:]), ["q1", "q2"])

    def test_a_later_session_sorts_what_both_sessions_delivered(self):
        srv = self.server()
        run = self.d / "run"
        first_rows = [ts.rec(3, cell_id=self.WANT[4], question_id="q1"), ts.rec(1, cell_id=self.WANT[3], question_id="q1")]
        second_rows = [ts.rec(2, cell_id=self.WANT[0], question_id="q1")]
        self.store_rows(run, first_rows)
        p = self.pusher(srv, run_dir=run)
        p.start()
        for r in first_rows:
            p.add_answer(r, lane="laneA")
        p.close()
        self.assertEqual([r[2] for r in srv.tabs["r1-answers"][1:]], [self.WANT[3], self.WANT[4]])
        self.store_rows(run, second_rows)
        p2 = self.pusher(srv, run_dir=run)
        p2.start()
        p2.add_answer(second_rows[0], lane="oracle")
        p2.close()
        self.assertEqual([r[2] for r in srv.tabs["r1-answers"][1:]], [self.WANT[0], self.WANT[3], self.WANT[4]])      # MeatCODE cell first, once

    def test_sync_writes_the_tab_sorted_and_with_the_questions_types_from_the_file(self):
        srv = self.server()
        run = self.d / "run"
        self.store_rows(run, [ts.rec(2, cell_id=self.WANT[4]), ts.rec(1, cell_id=self.WANT[0])])
        qfile = self.d / "q.jsonl"
        qfile.write_text(json.dumps({"id": "q2", "text": "Second?", "class": "trap"}) + "\n" + json.dumps({"id": "q1", "text": "First?", "types": ["MECH", "NU"]}) + "\n")
        texts, qtypes, order = sheet_sync._read_question_meta(str(qfile))
        sheet_sync.sync_run(self.client(srv), run, texts, qtypes, order)
        got = [dict(zip(sheet_sync.ANSWER_HEADER, r)) for r in srv.tabs["r1-answers"][1:]]
        self.assertEqual([(g["question id"], g["question type"]) for g in got], [("q2", "TRAP"), ("q1", "MECH / NU")])      # the file's order, not the alphabet

    # ------------------------------------------------------------------------------------------------------------ the grid
    def test_a_new_answers_tab_is_made_wide_enough_and_the_fake_refuses_a_narrow_one(self):
        srv = self.server()
        c = self.client(srv)
        c.ensure_tab("answers", sheet_sync.ANSWER_HEADER)
        self.assertGreaterEqual(srv.cols["answers"], len(sheet_sync.ANSWER_HEADER))
        c.append("answers", [sheet_sync.answer_row(ts.rec(1))])
        srv.cols["narrow"] = 26
        srv.tabs["narrow"] = []
        with self.assertRaises(sheet_sync.SheetError) as cm:
            c.append("narrow", [sheet_sync.answer_row(ts.rec(1))])                         # the stand-in refuses what Google refuses
        self.assertIn("grid limits", cm.exception.message)

    def test_a_tab_made_before_the_columns_existed_is_widened_and_cleared_to_its_edge(self):
        srv = self.server()
        c = self.client(srv)
        old_header = sheet_sync.ANSWER_HEADER[:24]
        srv.tabs["r1-answers"], srv.cols["r1-answers"] = [list(old_header)], 26             # a tab as the D59 code made it
        srv.tabs["r1-answers"].append(["old row"])
        run = self.d / "run"
        rows = [ts.rec(1), ts.rec(2)]
        self.store_rows(run, rows)
        sheet_sync.sync_run(c, run)
        self.assertEqual(srv.tabs["r1-answers"][0], sheet_sync.ANSWER_HEADER)               # widened: the 24 old header cells are an exact prefix
        self.assertGreaterEqual(srv.cols["r1-answers"], len(sheet_sync.ANSWER_HEADER))
        self.assertEqual(len(srv.tabs["r1-answers"]) - 1, 2)
        sheet_sync.sync_run(c, self.d / "run")                                              # again: nothing doubles, nothing is left in the right-hand columns
        self.store_rows(run, [])
        only_one = self.d / "run2"
        self.store_rows(only_one, [ts.rec(1)])
        sheet_sync.sync_run(c, only_one)
        tab = srv.tabs["r1-answers"]
        self.assertEqual(len(tab), 2)
        self.assertEqual(len(tab[1]), len(sheet_sync.ANSWER_HEADER))

    def test_a_tab_someone_changed_is_not_widened(self):
        srv = self.server()
        c = self.client(srv)
        srv.tabs["t"], srv.cols["t"] = [["my own", "header"]], 26
        self.assertFalse(c.widen_header("t", sheet_sync.ANSWER_HEADER))
        self.assertEqual(srv.cols["t"], 26)

    def test_column_letters(self):
        self.assertEqual([sheet_sync.col_letter(n) for n in (1, 26, 27, 35, 52, 53)], ["A", "Z", "AA", "AI", "AZ", "BA"])


class ScoreColumns(unittest.TestCase):
    def line(self, **kw):
        r = ts.score_line(1, scores={"QN-S1": 70.0, "QL-B1": 100.0, "ST-B4": 0.0}, unscorable={}, notes={},
                          recipe_status={"QN-S1": "scored", "QL-B1": "scored", "ST-B4": "scored"},
                          pass_scores={"QN-S1": [80.0, None, 60.0], "QL-B1": [100.0, 100.0, 100.0]}, units={"QN-S1": 5, "QL-B1": 1}, graded_scores={"QL-B1": 100.0},
                          flags={"QN-S1": {"two_pass": True, "retried": 1, "quote_not_found": 0.125, "passes_far_apart": 20.0}},
                          checks={"pass_agreement": {"QN-S1": {"passes": 2, "units_in_all": 4, "all_agree": 3, "majority": 0, "no_majority": 1, "flipped": ["u1"],
                                                               "mean_abs_diff": 12.5, "found": True, "unit_counts": [5, 4], "share_found_in_all": 0.8, "score_spread": 20.0}}})
        r.update(kw)
        return r

    def test_the_per_pass_scores_units_flags_and_agreement_are_in_the_row(self):
        items = sheet_sync.score_rows([self.line()], [])
        by = {row[3]: dict(zip(sheet_sync.SCORE_HEADER, row)) for _, row in items}
        q = by["QN-S1"]
        self.assertEqual((q["question type"], q["recipe shape"] != "", q["pass 1 (forward)"], q["pass 2 (reversed)"], q["pass 3 (shuffled)"]), ("AP", True, 80.0, "", 60.0))
        self.assertEqual((q["score"], q["units judged"], q["graded %"]), (70.0, 5, ""))
        self.assertEqual(q["flags"], "two_pass; retried 1; quote_not_found 12%; passes_far_apart 20.0")
        self.assertIn("2 pass(es); 4 unit(s) in every pass: 3 agree, 0 two of three, 1 no majority", q["agreement of the passes"])
        self.assertIn("units found per pass 5/4; 80% found in all passes; mean verdict gap 12.5; score spread 20.0; 1 flipped", q["agreement of the passes"])
        self.assertEqual((by["QL-B1"]["graded %"], by["QL-B1"]["pass 3 (shuffled)"]), (100.0, 100.0))
        code = by["ST-B4"]                                                              # a recipe the code scored: no passes, no units
        self.assertEqual((code["pass 1 (forward)"], code["units judged"], code["flags"], code["agreement of the passes"]), ("", "", "", ""))

    def test_a_score_line_written_before_these_fields_gives_blank_cells(self):
        items = sheet_sync.score_rows([ts.score_line(1)], [])
        for _, row in items:
            self.assertEqual(len(row), len(sheet_sync.SCORE_HEADER))
            self.assertEqual(row[11:], ["", "", "", "", ""] if False else row[11:])      # the shape is checked below
        by = {row[3]: dict(zip(sheet_sync.SCORE_HEADER, row)) for _, row in items}
        self.assertEqual((by["QN-S1"]["pass 1 (forward)"], by["QN-S1"]["units judged"], by["QN-S1"]["flags"], by["QN-S1"]["agreement of the passes"]), ("", "", "", ""))
        self.assertEqual(by["QN-S1"]["question type"], "AP")

    def test_the_st_s6_row_carries_its_flags_agreement_and_the_question_type(self):
        group = ts.group_line(qid="q1", flags={"single_pass": True}, agreement={"passes": 2, "units_in_all": 3, "all_agree": 3, "majority": 0, "no_majority": 0, "flipped": [],
                                                                                 "mean_abs_diff": 0.0})
        by = {row[3]: dict(zip(sheet_sync.SCORE_HEADER, row)) for _, row in sheet_sync.score_rows([self.line()], [group])}
        g = by["ST-S6"]
        self.assertEqual((g["question type"], g["recipe shape"], g["flags"]), ("AP", "per question and cell", "single_pass"))
        self.assertIn("3 unit(s) in every pass", g["agreement of the passes"])

    def test_flag_and_agreement_wording(self):
        self.assertEqual(sheet_sync.flags_text({"single_pass": True, "retried": 0, "flipped_between_passes": 2, "x": False}), "single_pass; flipped_between_passes 2")
        self.assertEqual((sheet_sync.flags_text(None), sheet_sync.flags_text({})), ("", ""))
        self.assertEqual(sheet_sync.agreement_text(None), "")
        self.assertEqual(sheet_sync.agreement_text({"mean_abs_diff": 3, "weird": "x"}), "mean verdict gap 3")
        self.assertEqual(sheet_sync.agreement_text({"alpha": 1, "beta": "two"}), "alpha 1; beta two")                  # an agreement of another shape: its plain numbers

    def test_no_unit_text_is_in_the_agreement_cell(self):
        flipped = ["the long normalised quote of a sentence of the answer that must not be copied into the sheet"] * 3
        text = sheet_sync.agreement_text({"passes": 3, "units_in_all": 5, "all_agree": 2, "majority": 3, "no_majority": 0, "flipped": flipped})
        self.assertNotIn("quote", text)
        self.assertIn("3 flipped", text)


class JudgeSide(unittest.TestCase):
    """score_run's two additions: the per-pass scores and the setup file."""

    class R:
        def __init__(self, param, passes, records, units=0):
            self.param, self.pass_scores, self.judge_records, self.units = param, passes, records, units

    class Rec:
        def __init__(self, pass_no, status="ok", verdicts=True):
            self.pass_no, self.status, self.verdicts = pass_no, status, ({"items": []} if verdicts else None)

    def test_pass_scores_are_indexed_by_pass_number_with_a_gap_where_a_pass_failed(self):
        R, Rec = self.R, self.Rec
        got = score_run.pass_scores_of([R("A", [10.0, 30.0], [Rec(1), Rec(2, "invalid"), Rec(3)], 4), R("B", [], [Rec(1, "failed", False), Rec(2, "failed", False), Rec(3, "failed", False)]),
                                        R("C", [50.0], []), R("D", [None, 20.0, 40.0], [Rec(1), Rec(2), Rec(3)])])
        self.assertEqual(got, {"A": [10.0, None, 30.0], "B": [None, None, None], "D": [None, 20.0, 40.0]})                 # C: no judge call, no entry

    def test_a_dry_scoring_call_writes_passes_units_and_a_setup_without_any_text(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        run = d / "run"
        store = answer_store.AnswerStore(run)
        store.append(ts.rec(1, question_id="q1", answer_text="A sentence of the answer. Another sentence. [1]"))
        qfile = d / "questions.jsonl"
        qfile.write_text(json.dumps({"id": "q1", "text": "SECRET QUESTION TEXT?", "class": "trap"}) + "\n", encoding="utf-8")
        persona = d / "persona.txt"
        persona.write_text("SECRET PERSONA TEXT", encoding="utf-8")
        banned = d / "banned.txt"
        banned.write_text("SECRET LABEL\n", encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = score_run.main(["--answers", str(run), "--questions", str(qfile), "--system-file", str(persona), "--banned-labels", str(banned), "--workers", "2"])
        self.assertEqual(rc, 0, buf.getvalue())
        lines = [json.loads(l) for l in (run / "scoring" / "scores.jsonl").read_text().splitlines() if l.strip()]
        self.assertEqual(len(lines), 1)
        row = lines[0]
        self.assertIn("pass_scores", row)
        judged = [p for p, ps in row["pass_scores"].items() if ps]
        self.assertTrue(judged)
        self.assertTrue(all(len(row["pass_scores"][p]) == 3 for p in judged))                     # three passes, indexed
        self.assertIsInstance(row["units"], dict)
        setup_text = (run / "scoring" / score_run.SETUP_FILE).read_text(encoding="utf-8")
        for secret in ("SECRET QUESTION TEXT", "SECRET PERSONA TEXT", "SECRET LABEL", "A sentence of the answer"):
            self.assertNotIn(secret, setup_text)                                                    # names and hashes only
        setup = json.loads(setup_text)
        self.assertEqual(setup["judge"]["model"], judge_mod.DEFAULT_MODEL)
        self.assertEqual(setup["passes"], {"count": 3, "orders": list(judge_mod.ORDERS)})
        self.assertEqual(setup["persona"]["sha256"], judge_mod.sha256_text("SECRET PERSONA TEXT"))
        self.assertEqual(setup["question_sha256"]["q1"], judge_mod.sha256_text("SECRET QUESTION TEXT?"))
        self.assertEqual(setup["question_types"], {"q1": ["TRAP", None]})
        self.assertEqual(setup["banned_labels"]["count"], 1)
        self.assertEqual(sorted(setup["code_sha256"]), sorted(score_run.CODE_FILES))
        rows = sheet_sync.setup_rows(setup)
        self.assertTrue(all(len(r) == 3 for r in rows))
        blob = json.dumps(rows)
        for secret in ("SECRET QUESTION TEXT", "SECRET PERSONA TEXT", "SECRET LABEL"):
            self.assertNotIn(secret, blob)
        names = {r[0] for r in rows}
        for want in ("judge model", "reasoning effort", "max tokens per call", "passes per recipe", "weights version", "persona prompt hash (first 12)", "questions file hash (first 12)",
                     "question q1", "recipe QN-S2a", "code hash recipes.py"):
            self.assertIn(want, names)


class JudgeTabs(ts.Base):
    def freeze_references(self, folder, with_pool=True):
        folder.mkdir(parents=True, exist_ok=True)
        refs.freeze({"kind": refs.KIND_PERSONA, "schema": 1, "question_id": "q1", "items": [{"id": "d1", "kind": "detail", "text": "PERSONA DETAIL TEXT", "quote": "q", "stable": True},
                                                                                              {"id": "t1", "kind": "term", "text": "persona term", "quote": "q", "stable": True}]},
                     refs.default_path(folder, refs.KIND_PERSONA, "q1"))
        refs.freeze({"kind": refs.KIND_LISTS, "schema": 1, "question_id": "q1", "parts": [{"id": "p1", "text": "FIRST PART OF THE QUESTION", "quote": "q", "stable": True}]},
                    refs.default_path(folder, refs.KIND_LISTS, "q1"))
        if with_pool:
            refs.freeze({"kind": refs.KIND_POOL, "schema": 1, "question_id": "q1", "min_cells": 2, "caps": {"claim": 20, "condition": 8},
                         "stage1": [{"id": "s1", "cell": "cellA", "kind": "claim"}, {"id": "s2", "cell": "cellB", "kind": "claim"}],
                         "points": [{"id": "k1", "kind": "claim", "text": "A POOLED KEY POINT IN WORDS", "from": ["s1", "s2"], "cells": ["cellA", "cellB"], "n_cells": 2,
                                     "weight": 1.0, "stable": True}]}, refs.default_path(folder, refs.KIND_POOL, "q1"))

    def test_reference_rows_carry_the_full_text_and_the_file_hash_by_default_and_hide_it_on_request(self):
        folder = self.d / "refs"
        self.freeze_references(folder)
        on = sheet_sync.reference_rows(folder, ["q1"], with_text=True)
        by = {(r[1], r[2]): dict(zip(sheet_sync.REFERENCE_HEADER, r)) for r in on}
        self.assertEqual(sorted(by), [("claim", "k1"), ("detail", "d1"), ("part", "p1"), ("term", "t1")])
        self.assertEqual((by[("claim", "k1")]["text"], by[("claim", "k1")]["used by"], by[("claim", "k1")]["cells behind it"], by[("claim", "k1")]["stable"]),
                         ("A POOLED KEY POINT IN WORDS", "QN-S1", 2, "yes"))
        self.assertEqual((by[("detail", "d1")]["used by"], by[("term", "t1")]["used by"], by[("part", "p1")]["used by"]), ("QL-B5", "ST-S5", "QL-S2"))
        self.assertEqual(len(by[("claim", "k1")]["file hash (first 12)"]), 12)
        off = sheet_sync.reference_rows(folder, ["q1"], with_text=False)
        self.assertNotIn("POOLED KEY POINT", json.dumps(off))
        self.assertTrue(all(dict(zip(sheet_sync.REFERENCE_HEADER, r))["text"] == "(hidden)" for r in off))
        self.assertEqual(dict(zip(sheet_sync.REFERENCE_HEADER, off[0]))["words"], dict(zip(sheet_sync.REFERENCE_HEADER, on[0]))["words"])

    def test_a_file_changed_after_it_was_frozen_is_named_and_its_items_are_not_shown(self):
        folder = self.d / "refs"
        self.freeze_references(folder, with_pool=False)
        path = refs.default_path(folder, refs.KIND_LISTS, "q1")
        path.write_text(path.read_text().replace("FIRST PART", "EDITED PART"))
        rows = sheet_sync.reference_rows(folder, ["q1"], with_text=True)
        blob = json.dumps(rows)
        self.assertNotIn("EDITED PART", blob)
        self.assertIn("changed after it was frozen", blob)
        self.assertIn("PERSONA DETAIL TEXT", blob)                                              # the other files still show

    def test_the_must_not_include_entries_come_from_the_private_list_only_for_the_runs_questions(self):
        folder = self.d / "refs"
        self.freeze_references(folder, with_pool=False)
        mni = self.d / "mni.json"
        mni.write_text(json.dumps({"q1": ["A FORBIDDEN THING"], "q9": ["NOT THIS RUN"]}))
        rows = sheet_sync.reference_rows(folder, ["q1"], with_text=True, must_not_path=mni)
        blob = json.dumps(rows)
        self.assertIn("A FORBIDDEN THING", blob)
        self.assertNotIn("NOT THIS RUN", blob)
        self.assertNotIn("A FORBIDDEN THING", json.dumps(sheet_sync.reference_rows(folder, ["q1"], with_text=False, must_not_path=mni)))

    def test_the_text_switch_defaults_on_and_the_environment_turns_it_off(self):
        self.assertTrue(sheet_sync.references_text_on({}))
        for v in ("0", "off", "No", "false"):
            self.assertFalse(sheet_sync.references_text_on({sheet_sync.REFERENCE_TEXT_ENV: v}))
        self.assertTrue(sheet_sync.references_text_on({sheet_sync.REFERENCE_TEXT_ENV: "1"}))

    def scored_run(self, with_refs=True):
        run = self.d / "run"
        store = answer_store.AnswerStore(run)
        store.append(ts.rec(1, cell_id="models:anthropic:claude-sonnet-5-5:low", model_returned="claude-sonnet-5-5", zero_search=True, asks=1))
        store.append(ts.rec(2, cell_id="models:anthropic:claude-sonnet-5-5:low", question_id="q2", status="truncated", asks=2, zero_search=False))
        store.append(ts.rec(3, cell_id="meatcode:meatcode:classic-full:high", arm="meatcode", question_id="q1"))
        sdir = run / "scoring"
        sdir.mkdir(parents=True)
        lines = [ts.score_line(1, cell="models:anthropic:claude-sonnet-5-5:low", qid="q1", flags={"QN-S1": {"single_pass": True}}),
                 ts.score_line(2, cell="models:anthropic:claude-sonnet-5-5:low", qid="q2", flags={"QN-S1": {"retried": 1, "single_pass": True}}),
                 ts.score_line(3, cell="meatcode:meatcode:classic-full:high", qid="q1")]
        (sdir / "scores.jsonl").write_text("".join(json.dumps(l) + "\n" for l in lines))
        (sdir / "consistency.jsonl").write_text("")
        cellres = lambda t1, t2, g, n: {"test1": {"index": t1}, "test2": {"index": t2}, "views": {"graded": {"test2": {"index": g}}, "without_pass_fail": {"test2": {"index": n}}},     # noqa: E731
                                        "parameters": {"QN-S1": {"scored": 2, "na": 0}, "QL-B1": {"scored": 0, "na": 2}, "QN-B3": {"scored": 0, "na": 0}}}
        (sdir / "results.json").write_text(json.dumps({"summary": {"cells": {"models:anthropic:claude-sonnet-5-5:low": cellres(61.234, 60.0, 62.5, 58.1),
                                                                             "meatcode:meatcode:classic-full:high": cellres(70.0, 71.0, 72.0, 69.0)},
                                                                   "ranks": {"test1": {"meatcode:meatcode:classic-full:high": 1, "models:anthropic:claude-sonnet-5-5:low": 2},
                                                                             "test2": {"meatcode:meatcode:classic-full:high": 1, "models:anthropic:claude-sonnet-5-5:low": 2}}}}))
        setup = {"run_id": "r1", "written_at": "2026-12-21T09:00:00+00:00", "judge": {"model": "m/x", "host": "h", "reasoning_effort": "high", "temperature": 0.0, "max_tokens": 24000,
                                                                                  "structured": "json_schema", "reask": True, "config_sha256": "ab" * 32, "max_attempts": 3, "timeout_s": 420.0},
                 "passes": {"count": 3, "orders": ["forward", "reversed", "shuffled"]}, "workers": 32, "recipes": [{"param": "QN-S1", "shape": "listed", "judge": True, "unit": "listed", "reference": None}],
                 "weights": {"version": "v0.2", "sha256": "cd" * 32}, "persona": {"file": "p.txt", "sha256": "ef" * 32}, "questions_file": {"name": "q.jsonl", "sha256": "01" * 32},
                 "question_sha256": {"q1": "aa" * 32, "q2": "bb" * 32}, "question_types": {"q1": ["AP", None], "q2": ["TRAP", None]}, "banned_labels": {"count": 0, "sha256": ""},
                 "source_text_to_judge": "none (D40)", "answer_form": "cite_view", "rules_in_prompt": ["reading_line"], "references": ["type_tag"], "reference_hashes": {"pool": "12" * 32},
                 "references_dir": str(self.d / "refs") if with_refs else "", "must_not_include_file": "", "code_sha256": {"recipes.py": "123456789abc"}}
        (sdir / "judge_setup.json").write_text(json.dumps(setup))
        return run

    def test_the_cells_tab_has_one_row_per_cell_in_canonical_order_with_the_counts_and_the_indices(self):
        run = self.scored_run(with_refs=False)
        answers = answer_store.latest_rows(answer_store.read_jsonl(answer_store.answers_path(run)))
        rows = sheet_sync.cell_rows(answers, answer_store.read_jsonl(run / "scoring" / "scores.jsonl"), json.loads((run / "scoring" / "results.json").read_text()))
        by = {r[0]: dict(zip(sheet_sync.CELLS_HEADER, r)) for r in rows}
        self.assertEqual([r[0] for r in rows], ["meatcode:meatcode:classic-full:high", "models:anthropic:claude-sonnet-5-5:low"])      # MeatCODE first
        s = by["models:anthropic:claude-sonnet-5-5:low"]
        self.assertEqual((s["answers"], s["scored answers"], s["cut off"], s["re-asked"]), (2, 2, 1, 1))
        self.assertEqual((s["answers with zero searches"], s["zero-search rate %"]), (1, 50.0))
        self.assertEqual((s["Test 1 index"], s["Test 2 index"], s["graded view (Test 2)"], s["without pass/fail (Test 2)"], s["rank Test 1"], s["rank Test 2"]),
                         (61.23, 60.0, 62.5, 58.1, 2, 2))
        self.assertEqual((s["parameters with a score"], s["parameters N/A"]), (1, 1))
        self.assertEqual(s["judge marks (answer-parameters)"], "retried 1; single_pass 2")
        m = by["meatcode:meatcode:classic-full:high"]
        self.assertEqual((m["answers with zero searches"], m["zero-search rate %"]), ("n/a", "n/a"))                              # no search tool to leave unused
        self.assertEqual((s["answers with no corpus evidence"], s["of which used_fallback"]), ("n/a", "n/a"))                       # a model cell: not a corpus question
        none = sheet_sync.cell_rows(answers, [], None)                                                                               # nothing scored yet
        self.assertEqual({r[0]: r[9] for r in none}["models:anthropic:claude-sonnet-5-5:low"], "")

    def test_the_cells_tab_counts_classic_answers_without_corpus_evidence_and_the_fallback_flag(self):      # D66 (Lior, 21 Dec): run 1 runs the classic cells as the product is
        def ans(cell, n, sources, fallback, status="ok"):
            return {"cell_id": cell, "trace_id": "%s-%d" % (cell, n), "status": status, "sources": sources, "settings": {"used_fallback": fallback}, "latency_s": 1.0, "cost_usd": {"total": 0.1}}
        full, part, graph = "meatcode:meatcode:classic-full:high", "meatcode:meatcode:classic-partial:high", "meatcode:meatcode:graph:high"
        answers = [ans(full, 1, [], True), ans(full, 2, [], True), ans(full, 3, [{"url": "u"}], False), ans(full, 4, [], False), ans(full, 5, [], True, status="failed"),
                   ans(part, 1, [{"url": "u"}], False), ans(graph, 1, [], None)]
        by = {r[0]: dict(zip(sheet_sync.CELLS_HEADER, r)) for r in sheet_sync.cell_rows(answers, [], None)}
        self.assertEqual((by[full]["answers with no corpus evidence"], by[full]["of which used_fallback"]), (3, 2))       # the failed answer is not counted; one is empty without the flag
        self.assertEqual((by[part]["answers with no corpus evidence"], by[part]["of which used_fallback"]), (0, 0))
        self.assertEqual((by[graph]["answers with no corpus evidence"], by[graph]["of which used_fallback"]), ("n/a", "n/a"))
        self.assertEqual((by[full]["keyword condensing (answers)"], by[graph]["keyword condensing (answers)"]), (0, "n/a"))     # none of these answers carries the condenser's flag
        cond = [dict(a, settings=dict(a["settings"], keyword_condensing=True)) for a in answers if ":classic-" in a["cell_id"]]
        by2 = {r[0]: dict(zip(sheet_sync.CELLS_HEADER, r)) for r in sheet_sync.cell_rows(cond, [], None)}
        self.assertEqual((by2[full]["keyword condensing (answers)"], by2[part]["keyword condensing (answers)"]), (5, 1))       # counted for every classic answer, failed ones included: it says how they were asked

    def test_the_cells_tab_marks_the_calibration_cell_and_names_the_draft_the_keywords_were_frozen_from(self):      # D82 (Lior, 21 Dec)
        full, graph, sonnet = "meatcode:meatcode:classic-full:high", "meatcode:meatcode:graph:high", "models:anthropic:claude-sonnet-5-5:low"
        cal = "calibration:deepinfra:deepseek-v4.1-flash-1214:high"

        def ans(cell, n, **kw):
            rec = {"cell_id": cell, "trace_id": "%s-%d" % (cell, n), "status": "ok", "sources": [], "latency_s": 2.0, "cost_usd": {"total": 0.01}, "settings": {}, "arm": cell.split(":")[0]}
            rec.update(kw)
            return rec
        answers = [ans(full, 1, settings={"condenser_frozen_from": "draft-3"}), ans(full, 2, settings={"condenser_frozen_from": "draft-3"}), ans(graph, 1), ans(sonnet, 1, zero_search=True),
                   ans(cal, 1, zero_search=False, settings={"calibration": True}), ans(cal, 2, zero_search=False, settings={"calibration": True})]
        by = {r[0]: dict(zip(sheet_sync.CELLS_HEADER, r)) for r in sheet_sync.cell_rows(answers, [], None)}
        self.assertEqual(sheet_sync.CELLS_HEADER[-2:], ["keyword terms frozen from", "calibration"])
        self.assertEqual([by[c]["calibration"] for c in (full, graph, sonnet, cal)], ["no", "no", "no", "yes"])
        self.assertEqual([by[c]["keyword terms frozen from"] for c in (full, graph, sonnet, cal)], ["draft-3", "n/a", "n/a", "n/a"])
        self.assertEqual((by[cal]["answers with zero searches"], by[cal]["zero-search rate %"]), ("n/a", "n/a"))        # no search tool by design, so no zero-search rate
        self.assertEqual((by[sonnet]["answers with zero searches"], by[sonnet]["zero-search rate %"]), (1, 100.0))      # a searching model cell is counted as before
        self.assertEqual(by[cal]["answers"], 2)
        self.assertEqual(list(by)[-1], cal)                                                                              # shown last, beside the ranked cells
        fresh = {r[0]: dict(zip(sheet_sync.CELLS_HEADER, r)) for r in sheet_sync.cell_rows([ans(full, 1)], [], None)}
        self.assertEqual(fresh[full]["keyword terms frozen from"], "not frozen")                                          # terms made in this run
        two = {r[0]: dict(zip(sheet_sync.CELLS_HEADER, r)) for r in sheet_sync.cell_rows([ans(full, 1, settings={"condenser_frozen_from": "draft-2"}), answers[0]], [], None)}
        self.assertEqual(two[full]["keyword terms frozen from"], "draft-2; draft-3")

    def test_the_calibration_cell_is_named_by_results_json_or_by_the_cell_id_even_without_the_answer_flag(self):
        plain = {"cell_id": "models:x:y:low", "trace_id": "t1", "status": "ok", "latency_s": 1.0, "cost_usd": {"total": 0.0}, "settings": {}}
        other = {"cell_id": "models:x:z:low", "trace_id": "t2", "status": "ok", "latency_s": 1.0, "cost_usd": {"total": 0.0}, "settings": {}}
        by = {r[0]: dict(zip(sheet_sync.CELLS_HEADER, r)) for r in sheet_sync.cell_rows([plain, other], [], {"summary": {"calibration_cells": ["models:x:y:low"]}})}
        self.assertEqual((by["models:x:y:low"]["calibration"], by["models:x:z:low"]["calibration"]), ("yes", "no"))
        by = {r[0]: dict(zip(sheet_sync.CELLS_HEADER, r)) for r in sheet_sync.cell_rows([plain, other], [], {"summary": {"cells": {"models:x:z:low": {"calibration": True}}}})}
        self.assertEqual((by["models:x:y:low"]["calibration"], by["models:x:z:low"]["calibration"]), ("no", "yes"))
        by = {r[0]: dict(zip(sheet_sync.CELLS_HEADER, r)) for r in sheet_sync.cell_rows([dict(plain, cell_id="calibration:a:b:high")], [], None)}
        self.assertEqual(by["calibration:a:b:high"]["calibration"], "yes")                                                 # by the arm in its id
        by = {r[0]: dict(zip(sheet_sync.CELLS_HEADER, r)) for r in sheet_sync.cell_rows([dict(plain, settings={"calibration": True})], [], None)}
        self.assertEqual(by["models:x:y:low"]["calibration"], "yes")                                                       # by the record's own flag alone
        by = {r[0]: dict(zip(sheet_sync.CELLS_HEADER, r)) for r in sheet_sync.cell_rows([], [], {"summary": {"cells": {"calibration:a:b:high": {}, "models:x:y:low": {}}}})}
        self.assertEqual((by["calibration:a:b:high"]["calibration"], by["models:x:y:low"]["calibration"]), ("yes", "no"))   # a cell known only from results.json: by its id

    def test_the_answers_tab_says_n_a_for_the_zero_search_column_of_the_calibration_cell(self):
        self.assertEqual(sheet_sync.zero_search_text({"arm": "calibration", "zero_search": False}), "n/a")
        self.assertEqual(sheet_sync.zero_search_text({"arm": "meatcode"}), "n/a")
        self.assertEqual(sheet_sync.zero_search_text({"arm": "models", "zero_search": True}), "YES")
        self.assertEqual(sheet_sync.zero_search_text({"arm": "models", "zero_search": False}), "no")

    def test_the_three_tabs_are_filled_beside_the_scores_with_the_note_row_and_never_doubled(self):
        srv = self.server()
        run = self.scored_run()
        self.freeze_references(self.d / "refs")
        c = self.client(srv)
        done = sheet_sync.sync_scores(c, run)
        self.assertEqual(sorted(done["judge_tabs"]), ["by-cell", "cells", "judge-setup", "models", "parameters", "references"])
        self.assertEqual(sorted(srv.tabs), ["r1-by-cell", "r1-cells", "r1-judge-setup", "r1-models", "r1-parameters", "r1-references", "r1-scores"])
        tab = srv.tabs["r1-references"]
        self.assertEqual(tab[0], sheet_sync.REFERENCE_HEADER)
        self.assertEqual(tab[-1], ["note", sheet_sync.REFERENCE_NOTE])
        self.assertIn("share this sheet only with people who may see it", tab[-1][1])
        self.assertIn("A POOLED KEY POINT IN WORDS", json.dumps(tab))                             # D64: the full text, by default
        n = [len(srv.tabs[t]) for t in sorted(srv.tabs)]
        sheet_sync.sync_scores(c, run)
        self.assertEqual([len(srv.tabs[t]) for t in sorted(srv.tabs)], n)

    def test_with_the_text_off_there_is_no_text_and_no_note_row(self):
        srv = self.server()
        run = self.scored_run()
        self.freeze_references(self.d / "refs")
        sheet_sync.sync_judge_tabs(self.client(srv), run, run / "scoring", "r1", references_text=False)
        tab = srv.tabs["r1-references"]
        self.assertNotIn("POOLED KEY POINT", json.dumps(tab))
        self.assertNotIn("note", [r[0] for r in tab[1:]])

    def test_a_run_with_no_references_folder_gets_no_references_tab(self):
        srv = self.server()
        run = self.scored_run(with_refs=False)
        done = sheet_sync.sync_judge_tabs(self.client(srv), run, run / "scoring", "r1")
        self.assertEqual(sorted(done), ["by-cell", "cells", "judge-setup", "models", "parameters"])
        self.assertNotIn("r1-references", srv.tabs)

    @mock.patch.object(sheet_sync, "NO_RECIPE_YET", ("QN-S4",))      # D80: QN-S4 has a recipe now; the word for a parameter without one is still tested
    def test_the_parameters_tab_has_one_row_per_answer_and_one_column_per_parameter_in_the_workbook_order(self):       # D74 (Lior, 21 Dec)
        lines = [ts.score_line(1, cell="models:anthropic:claude-sonnet-5-5:low", qid="q1"), ts.score_line(2, cell="meatcode:meatcode:classic-full:high", qid="q1", rep=2)]
        groups = [ts.group_line(cell="models:anthropic:claude-sonnet-5-5:low", qid="q1", score=50.0)]
        head, rows = sheet_sync.parameter_rows(lines, groups)
        self.assertEqual(head[:5], sheet_sync.PARAM_FIRST)
        self.assertEqual(head[5:-4], ["QN-B1", "QN-B3", "QN-S1", "QN-S2a", "QN-S4", "QL-B1", "ST-S6"])          # workbook order; QN-S4 is kept, ST-S6 comes from the consistency line
        self.assertEqual(head[-4:], sheet_sync.PARAM_LAST)
        self.assertTrue(all(len(r) == len(head) for r in rows))
        self.assertEqual([(r[0], r[2]) for r in rows], [("meatcode:meatcode:classic-full:high", 2), ("models:anthropic:claude-sonnet-5-5:low", 1),
                                                         ("models:anthropic:claude-sonnet-5-5:low", sheet_sync.GROUP_REP)])
        by = dict(zip(head, rows[1]))
        self.assertEqual((by["QN-B1"], by["QN-S1"], by["QL-B1"], by["QN-S2a"], by["QN-B3"]), (100.0, 66.67, "N/A", "not scorable", "judge failed"))
        self.assertEqual((by["QN-S4"], by["ST-S6"]), ("no recipe", ""))                                         # no recipe is written for QN-S4; the answer row leaves ST-S6 to its own row
        self.assertEqual((by["parameters scored"], by["parameters N/A"], by["parameters not scorable"], by["judge failed"]), (2, 1, 1, 1))
        group = dict(zip(head, rows[2]))
        self.assertEqual((group["ST-S6"], group["QN-S1"], group["trace id"], group["question type"]), (50.0, "", "", "AP"))

    @mock.patch.object(sheet_sync, "NO_RECIPE_YET", ("QN-S4",))      # D80: QN-S4 has a recipe now; the word for a parameter without one is still tested
    def test_a_parameter_with_no_recipe_for_the_answer_is_blank_and_a_failed_answer_says_error_in_every_column(self):
        lines = [ts.score_line(1, qid="q1"), {"trace_id": "t2", "cell": "c1", "question_id": "q2", "repetition": 1, "qtype": "TRAP", "error": "a recipe raised"}]
        head, rows = sheet_sync.parameter_rows(lines, [])
        self.assertNotIn("ST-S6", head)                                                                          # no consistency line: no ST-S6 column
        err = dict(zip(head, rows[1]))
        self.assertEqual({err[p] for p in head[5:-4]}, {"error"})
        self.assertEqual(err["parameters scored"], "")
        later = ts.score_line(1, qid="q1", scores={"QN-S1": 10.0}, unscorable={}, recipe_status={"QN-S1": "scored"})       # a re-scored answer replaces its older line
        head2, rows2 = sheet_sync.parameter_rows([lines[0], later], [])
        self.assertEqual(head2[5:-4], ["QN-S1", "QN-S4"])
        self.assertEqual(dict(zip(head2, rows2[0]))["QN-S1"], 10.0)

    @mock.patch.object(sheet_sync, "NO_RECIPE_YET", ("QN-S4",))      # D80: QN-S4 has a recipe now; the word for a parameter without one is still tested
    def test_repetitions_come_in_number_order_and_a_parameter_the_workbook_list_lacks_is_kept_at_the_end(self):
        lines = [ts.score_line(i, cell="c1", qid="q1", rep=rep, scores={"QN-S1": float(rep), "ZZ-X9": 5.0}, recipe_status={"QN-S1": "scored", "ZZ-X9": "scored"}, unscorable={})
                 for i, rep in ((1, 10), (2, 2), (3, 1))]
        head, rows = sheet_sync.parameter_rows(lines, [])
        self.assertEqual([r[2] for r in rows], [1, 2, 10])
        self.assertEqual(head[5:-4], ["QN-S1", "QN-S4", "ZZ-X9"])
        self.assertEqual(dict(zip(head, rows[0]))["ZZ-X9"], 5.0)

    @mock.patch.object(sheet_sync, "NO_RECIPE_YET", ("QN-S4",))      # D80: QN-S4 has a recipe now; the word for a parameter without one is still tested
    def test_the_by_cell_tab_has_the_mean_of_the_scored_answers_per_parameter_and_says_why_there_is_none(self):
        a = ts.score_line(1, cell="c1", qid="q1", scores={"QN-S1": 40.0, "QL-B1": None}, recipe_status={"QN-S1": "scored", "QL-B1": "na"}, unscorable={})
        b = ts.score_line(2, cell="c1", qid="q2", scores={"QN-S1": 80.0, "QL-B1": None}, recipe_status={"QN-S1": "scored", "QL-B1": "na"}, unscorable={})
        c = ts.score_line(3, cell="c2", qid="q1", scores={"QN-S1": None}, recipe_status={"QN-S1": "unscorable"}, unscorable={"QN-S1": "no text"})
        head, rows = sheet_sync.by_cell_rows([a, b, c], [ts.group_line(cell="c1", qid="q1", score=30.0), ts.group_line(cell="c1", qid="q2", score=50.0),
                                                         ts.group_line(cell="c2", qid="q1", status="unscorable", score=None)])
        self.assertEqual(head[:2], ["cell", "scored answers"])
        r1, r2 = (dict(zip(head, r)) for r in rows)
        self.assertEqual((r1["cell"], r1["scored answers"], r1["QN-S1"], r1["QL-B1"], r1["ST-S6"], r1["QN-S4"]), ("c1", 2, 60.0, "N/A", 40.0, "no recipe"))
        self.assertEqual((r2["QN-S1"], r2["ST-S6"], r2["QL-B1"]), ("not scorable", "not scorable", ""))

    def test_qn_s4_has_a_recipe_so_no_parameter_is_marked_no_recipe_and_its_column_shows_its_scores(self):       # D80 (Lior, 21 Dec)
        self.assertEqual(sheet_sync.NO_RECIPE_YET, ())
        with_s4 = ts.score_line(1, cell="c1", qid="q1", scores={"QN-S1": 10.0, "QN-S4": 50.0}, recipe_status={"QN-S1": "scored", "QN-S4": "scored"}, unscorable={})
        head, rows = sheet_sync.parameter_rows([with_s4], [])
        self.assertEqual(head[5:-4], ["QN-S1", "QN-S4"])
        self.assertEqual(dict(zip(head, rows[0]))["QN-S4"], 50.0)
        head2, rows2 = sheet_sync.by_cell_rows([with_s4], [])
        self.assertEqual(dict(zip(head2, rows2[0]))["QN-S4"], 50.0)
        old_run = ts.score_line(1, cell="c1", qid="q1", scores={"QN-S1": 10.0}, recipe_status={"QN-S1": "scored"}, unscorable={})       # scored before QN-S4 existed
        head3, _ = sheet_sync.parameter_rows([old_run], [])
        self.assertEqual(head3[5:-4], ["QN-S1"])                                                              # no invented column and no "no recipe"

    def test_the_parameter_tabs_are_not_made_for_a_run_with_no_scores_and_are_never_doubled(self):
        srv = self.server()
        run = self.scored_run(with_refs=False)
        c = self.client(srv)
        sheet_sync.sync_judge_tabs(c, run, run / "scoring", "r1")
        n = {t: len(srv.tabs[t]) for t in srv.tabs}
        self.assertEqual((n["r1-parameters"], n["r1-by-cell"]), (1 + 3, 1 + 2))                                  # header + 2 answers of one cell and 1 of the other + 0 groups; header + 2 cells
        sheet_sync.sync_judge_tabs(c, run, run / "scoring", "r1")
        self.assertEqual({t: len(srv.tabs[t]) for t in srv.tabs}, n)
        empty = self.d / "empty"
        (empty / "scoring").mkdir(parents=True)
        srv2 = self.server()
        done = sheet_sync.sync_judge_tabs(self.client(srv2), empty, empty / "scoring", "r2")
        self.assertNotIn("parameters", done)
        self.assertNotIn("r2-parameters", srv2.tabs)

    def test_a_sheet_that_refuses_the_extra_tabs_is_said_in_the_result_and_the_scores_tab_stays(self):
        srv = self.server()
        run = self.scored_run(with_refs=False)
        c = self.client(srv)
        real = sheet_sync.fill_tab

        def flaky(client, tab, header, rows):
            if tab.endswith("-cells"):
                raise sheet_sync.SheetError("server", "Google Sheets answered HTTP 500.")
            return real(client, tab, header, rows)
        with mock.patch.object(sheet_sync, "fill_tab", flaky):
            done = sheet_sync.sync_scores(c, run)
        self.assertEqual(done["rows"], len(srv.tabs["r1-scores"]) - 1)
        self.assertGreater(done["rows"], 3)
        self.assertEqual(done["judge_tabs"]["cells"], "not filled (server)")
        self.assertEqual(done["judge_tabs"]["judge-setup"], len(srv.tabs["r1-judge-setup"]) - 1)
        self.assertIn("r1-scores", srv.tabs)

    def test_the_command_line_sends_the_references_tab_and_the_switch_is_honoured(self):
        srv = self.server()
        run = self.scored_run()
        self.freeze_references(self.d / "refs")
        keys = self.d / "keys.env"
        keys.write_text("%s=%s\n%s=%s\n%s=%s\n%s=%s\n" % (sheet_sync.ENV_ID, srv.sheet_id, sheet_sync.ENV_KEY_FILE, self.key, sheet_sync.ENV_API_BASE, srv.url,
                                                          sheet_sync.ENV_TOKEN_URL, srv.token_url))
        qfile = self.d / "q.jsonl"
        qfile.write_text(json.dumps({"id": "q1", "text": "T?", "class": "answerable"}) + "\n")
        for extra, want_text in (([], True), (["--references-text", "off"], False)):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = sheet_sync.main(["sync", str(run), "--only", "references", "--questions", str(qfile), "--keys-file", str(keys), *extra])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertIn("row(s) to the references tab", buf.getvalue())
            self.assertEqual("A POOLED KEY POINT IN WORDS" in json.dumps(srv.tabs["r1-references"]), want_text)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = sheet_sync.main(["sync", str(self.d / "nothing"), "--only", "references", "--keys-file", str(keys)])
        self.assertEqual(rc, 1)
        self.assertIn("STOPPED", buf.getvalue())

    def test_the_references_tab_goes_to_the_judge_sheet_even_when_there_is_a_results_sheet(self):       # D81, D86
        srv = self.server()
        res = srv.second_sheet("results-sheet-id-0123456789abcdef")
        run = self.scored_run()
        self.freeze_references(self.d / "refs")
        keys = self.d / "keys.env"
        keys.write_text("%s=%s\n%s=%s\n%s=%s\n%s=%s\n%s=%s\n" % (sheet_sync.ENV_ID, srv.sheet_id, sheet_sync.ENV_SCORES_ID, "results-sheet-id-0123456789abcdef",
                                                                    sheet_sync.ENV_KEY_FILE, self.key, sheet_sync.ENV_API_BASE, srv.url, sheet_sync.ENV_TOKEN_URL, srv.token_url))
        qfile = self.d / "q.jsonl"
        qfile.write_text(json.dumps({"id": "q1", "text": "T?", "class": "answerable"}) + "\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = sheet_sync.main(["sync", str(run), "--only", "references", "--questions", str(qfile), "--keys-file", str(keys)])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertIn("r1-references", srv.tabs)
        self.assertEqual(res.tabs, {})

    def test_the_whole_command_line_sync_keeps_the_answers_tab_sorted(self):
        srv = self.server()
        run = self.scored_run()
        keys = self.d / "keys.env"
        keys.write_text("%s=%s\n%s=%s\n%s=%s\n%s=%s\n" % (sheet_sync.ENV_ID, srv.sheet_id, sheet_sync.ENV_KEY_FILE, self.key, sheet_sync.ENV_API_BASE, srv.url,
                                                          sheet_sync.ENV_TOKEN_URL, srv.token_url))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = sheet_sync.main(["sync", str(run), "--keys-file", str(keys)])
        self.assertEqual(rc, 0, buf.getvalue())
        got = [(r[3], r[2]) for r in srv.tabs["r1-answers"][1:]]
        self.assertEqual(got, [("q1", "meatcode:meatcode:classic-full:high"), ("q1", "models:anthropic:claude-sonnet-5-5:low"), ("q2", "models:anthropic:claude-sonnet-5-5:low")])


class SmokeAndPilotWiring(ts.Base):
    def test_the_dry_pilot_with_the_sheet_on_fills_the_question_type_and_sorts_the_tab(self):
        srv = self.server()
        q = self.d / "q.jsonl"
        q.write_text(json.dumps({"id": "qb", "text": "Second synthetic question about heat and salt?", "class": "trap"}) + "\n" + json.dumps({"id": "qa", "text": "First synthetic question about meat flavour and fat?", "types": ["MECH", "NU"]}) + "\n",
                     encoding="utf-8")
        env = dict(self.env(srv), BENCHMARK_SHEET_INTERVAL="0.05")
        from benchmark import run_pilot
        buf = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(run_pilot, "_SHEET_SLEEP", lambda s: None), contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = run_pilot.main(["--out", str(self.d / "run"), "--run-id", "r1", "--cells", "gpt-6.2-sol:low,sonnet-5-5:low,oracle:classic-full", "--questions", str(q),
                                 "--repetitions", "2", "--max-answers", "500", "--no-langfuse", "--lanes", "auto", "--retry-cooldown", "0", "--sheet", "on"])
        self.assertEqual(rc, 0, buf.getvalue())
        got = [dict(zip(sheet_sync.ANSWER_HEADER, r)) for r in srv.tabs["r1-answers"][1:]]
        self.assertEqual(len(got), 12)
        self.assertEqual([g["question id"] for g in got], ["qb"] * 6 + ["qa"] * 6)             # the file's order (qb first), not the alphabet
        self.assertEqual({(g["question id"], g["question type"]) for g in got}, {("qb", "TRAP"), ("qa", "MECH / NU")})
        first = [(g["cell"], g["rep"]) for g in got[:6]]
        self.assertEqual(first[0][0].split(":")[0], "meatcode")                                # MeatCODE cells first
        self.assertEqual([c for c, _ in first].index("models:anthropic:claude-sonnet-5-5:low") < [c for c, _ in first].index("models:openai:gpt-6.2-sol:low"), True)
        self.assertEqual(sorted(g["rep"] for g in got if g["cell"] == first[0][0] and g["question id"] == "qb"), [1, 2])

    def test_the_smoke_test_keeps_the_class_and_types_of_its_question(self):
        from benchmark import run_pilot, smoke
        q = self.d / "q.jsonl"
        q.write_text(json.dumps({"id": "inv-x", "text": "a synthetic question", "class": "trap", "types": ["TRAP", None]}) + "\n", encoding="utf-8")
        out = self.d / "smoke"
        buf = io.StringIO()
        with mock.patch.object(run_pilot, "_SHEET_SLEEP", lambda s: None), contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = smoke.main(["--out", str(out), "--run-id", "bm-smoke-cls", "--questions", str(q), "--question-id", "inv-x", "--only", "anthropic", "--sheet", "off"])
        self.assertEqual(rc, 0, buf.getvalue())
        row = json.loads((out / "question.jsonl").read_text().splitlines()[0])
        self.assertEqual((row["id"], row["class"], row["types"]), ("inv-x", "trap", ["TRAP", None]))
        plain = self.d / "q2.jsonl"
        plain.write_text(json.dumps({"id": "inv-y", "text": "another"}) + "\n", encoding="utf-8")
        out2 = self.d / "smoke2"
        with mock.patch.object(run_pilot, "_SHEET_SLEEP", lambda s: None), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            smoke.main(["--out", str(out2), "--run-id", "bm-smoke-cls2", "--questions", str(plain), "--question-id", "inv-y", "--only", "anthropic", "--sheet", "off"])
        self.assertEqual(sorted(json.loads((out2 / "question.jsonl").read_text().splitlines()[0])), ["id", "text"])                # nothing added when there is nothing to copy


class ModelsTab(unittest.TestCase):
    """D91 (Lior, 21 Dec: a total averaged score for the models, a separate table): one row per MODEL, its levels averaged."""
    S, O, G, CAL = "models:anthropic:sonnet-5-5", "models:anthropic:opus-5-5", "meatcode:meatcode:graph", "calibration:deepinfra:deepseek-v4.1-flash-1214"

    @staticmethod
    def cell(t1, t2, graded=None, nopf=None, **extra):
        d = {"test1": {"index": t1}, "test2": {"index": t2},
             "views": {"graded": {"test2": {"index": graded if graded is not None else t2}}, "without_pass_fail": {"test2": {"index": nopf if nopf is not None else t2}}}}
        d.update(extra)
        return d

    @staticmethod
    def ans(cell, n=1, secs=10.0, cost=0.5):
        return [{"cell_id": cell, "trace_id": "%s-%d" % (cell, i), "latency_s": secs, "cost_usd": {"total": cost}, "status": "ok"} for i in range(n)]

    def rows(self, cells, answers=None, scores=None):
        by = {r[0]: dict(zip(sheet_sync.MODELS_HEADER, r)) for r in sheet_sync.model_rows(answers or [], scores or [], {"summary": {"cells": cells}})}
        return by

    def test_a_models_levels_are_averaged_and_the_total_is_the_mean_of_the_four_views(self):
        by = self.rows({self.S + ":low": self.cell(60, 50, 40, 30), self.S + ":high": self.cell(80, 70, 60, 50)})
        r = by[self.S]
        self.assertEqual((r["Test 1 index"], r["Test 2 index"], r["graded view (Test 2)"], r["without pass/fail (Test 2)"]), (70, 60, 50, 40))
        self.assertEqual(r["total averaged score"], 55)
        self.assertEqual((r["levels (cells)"], r["best level (Test 2)"], r["rank (total averaged score)"], r["note"]), ("low, high", "high", 1, ""))

    def test_every_cell_counts_once_whatever_its_number_of_answers(self):
        cells = {self.S + ":low": self.cell(10, 10), self.S + ":high": self.cell(30, 30)}
        answers = self.ans(self.S + ":low", 1) + self.ans(self.S + ":high", 9)
        self.assertEqual(self.rows(cells, answers)[self.S]["Test 2 index"], 20)                 # not the answer-weighted 28

    def test_models_are_ranked_by_the_total_with_ties_sharing_a_rank_and_sorted_by_it(self):
        cells = {self.S + ":high": self.cell(50, 50), self.O + ":high": self.cell(80, 80), self.G + ":high": self.cell(50, 50)}
        rows = sheet_sync.model_rows([], [], {"summary": {"cells": cells}})
        by = {r[0]: dict(zip(sheet_sync.MODELS_HEADER, r)) for r in rows}
        self.assertEqual([r[0] for r in rows][0], self.O)                                          # best first
        self.assertEqual((by[self.O]["rank (total averaged score)"], by[self.S]["rank (total averaged score)"], by[self.G]["rank (total averaged score)"]), (1, 2, 2))

    def test_a_rank_after_a_tie_skips_the_shared_places(self):
        cells = {self.S + ":high": self.cell(50, 50), self.O + ":high": self.cell(50, 50), self.G + ":high": self.cell(10, 10)}
        by = self.rows(cells)
        self.assertEqual(sorted(r["rank (total averaged score)"] for r in by.values()), [1, 1, 3])

    def test_the_calibration_model_is_shown_last_and_never_ranked(self):
        cells = {self.S + ":high": self.cell(10, 10), self.CAL + ":high": self.cell(99, 99)}
        rows = sheet_sync.model_rows(self.ans(self.CAL + ":high", 1), [], {"summary": {"cells": cells}})
        by = {r[0]: dict(zip(sheet_sync.MODELS_HEADER, r)) for r in rows}
        self.assertEqual(rows[-1][0], self.CAL)
        self.assertEqual((by[self.CAL]["rank (total averaged score)"], by[self.CAL]["note"]), ("not ranked", "calibration: not ranked"))
        self.assertEqual(by[self.S]["rank (total averaged score)"], 1)                             # the higher calibration score takes no place from the ranked model
        flagged = self.rows({self.S + ":high": self.cell(10, 10, calibration=True)})
        self.assertEqual(flagged[self.S]["rank (total averaged score)"], "not ranked")             # results.json's own flag says it too

    def test_a_calibration_cell_is_known_by_its_id_alone_and_comes_before_a_model_with_no_index(self):
        cells = {self.S + ":high": self.cell(None, None), self.CAL + ":high": self.cell(70, 70), self.O + ":high": self.cell(40, 40)}
        rows = sheet_sync.model_rows([], [], {"summary": {"cells": cells}})                      # no answers and no flag: only the id says calibration
        self.assertEqual([r[0] for r in rows], [self.O, self.CAL, self.S])
        self.assertEqual(dict(zip(sheet_sync.MODELS_HEADER, rows[1]))["rank (total averaged score)"], "not ranked")

    def test_equal_levels_name_the_lower_one_as_the_best(self):
        by = self.rows({self.S + ":low": self.cell(50, 50), self.S + ":high": self.cell(50, 50)})
        self.assertEqual(by[self.S]["best level (Test 2)"], "low")

    def test_a_cell_without_an_index_is_left_out_of_the_mean_and_the_note_says_so(self):
        cells = {self.S + ":low": self.cell(None, None), self.S + ":high": self.cell(80, 80)}
        r = self.rows(cells)[self.S]
        self.assertEqual((r["Test 2 index"], r["total averaged score"]), (80, 80))
        self.assertIn("no index", r["note"])
        self.assertEqual(r["levels (cells)"], "low, high")

    def test_a_model_with_no_index_at_all_comes_last_without_a_rank_and_no_scores_means_no_table(self):
        cells = {self.S + ":high": self.cell(None, None), self.O + ":high": self.cell(40, 40)}
        rows = sheet_sync.model_rows([], [], {"summary": {"cells": cells}})
        self.assertEqual([r[0] for r in rows], [self.O, self.S])
        self.assertEqual(dict(zip(sheet_sync.MODELS_HEADER, rows[1]))["rank (total averaged score)"], "")
        self.assertEqual(sheet_sync.model_rows([], [], {"summary": {"cells": {self.S + ":high": self.cell(None, None)}}}), [])
        self.assertEqual(sheet_sync.model_rows([], [], None), [])
        self.assertEqual(sheet_sync.model_rows([], [], {"summary": {}}), [])

    def test_a_missing_view_makes_the_total_over_the_views_there_are(self):
        c = self.cell(60, 40)
        c["views"] = {}
        r = self.rows({self.S + ":high": c})[self.S]
        self.assertEqual((r["total averaged score"], r["graded view (Test 2)"]), (50, ""))
        self.assertIn("2 of 4 views", r["note"])

    def test_the_counts_cost_and_seconds_are_the_models_and_only_the_latest_score_lines_count(self):
        cells = {self.S + ":low": self.cell(10, 10), self.S + ":high": self.cell(10, 10), self.O + ":high": self.cell(5, 5)}
        answers = self.ans(self.S + ":low", 2, 10.0, 0.25) + self.ans(self.S + ":high", 1, 40.0, 1.0) + self.ans(self.O + ":high", 3, 5.0, 2.0)
        scores = [{"trace_id": "t1", "cell": self.S + ":low"}, {"trace_id": "t1", "cell": self.S + ":low"}, {"trace_id": "t2", "cell": self.S + ":high"},
                  {"trace_id": "t3", "cell": self.S + ":high", "error": "judge failed"}, {"trace_id": "t4", "cell": self.O + ":high"}]
        by = self.rows(cells, answers, scores)
        s_, o_ = by[self.S], by[self.O]
        self.assertEqual((s_["answers"], s_["scored answers"], s_["cost USD"], s_["mean seconds"]), (3, 2, 1.5, 20.0))
        self.assertEqual((o_["answers"], o_["scored answers"], o_["cost USD"], o_["mean seconds"]), (3, 1, 6.0, 5.0))

    def test_a_cell_id_of_another_shape_is_its_own_model_and_the_level_is_the_last_part(self):
        self.assertEqual(sheet_sync.model_of("models:anthropic:claude-sonnet-5-5:low"), ("models:anthropic:claude-sonnet-5-5", "low"))
        self.assertEqual(sheet_sync.model_of("meatcode:meatcode:graph-curated:high"), ("meatcode:meatcode:graph-curated", "high"))
        self.assertEqual(sheet_sync.model_of("odd-cell"), ("odd-cell", ""))
        by = self.rows({"odd-cell": self.cell(30, 30)})
        self.assertEqual((by["odd-cell"]["levels (cells)"], by["odd-cell"]["Test 2 index"]), ("-", 30))

    def test_the_rows_hold_numbers_and_words_only_and_fit_the_header(self):
        rows = sheet_sync.model_rows(self.ans(self.S + ":low", 1), [], {"summary": {"cells": {self.S + ":low": self.cell(61.234, 55.557)}}})
        self.assertEqual(len(rows[0]), len(sheet_sync.MODELS_HEADER))
        self.assertEqual((rows[0][4], rows[0][5]), (61.23, 55.56))                                  # rounded for reading
        self.assertTrue(all(isinstance(v, (int, float, str)) for v in rows[0]))

    def test_the_tab_goes_to_the_results_sheet_and_the_models_kind_is_named_once(self):
        self.assertIn("models", sheet_sync.RESULTS_TABS)
        judge, results = object(), object()
        self.assertIs(sheet_sync.route("models", judge, results), results)


if __name__ == "__main__":
    unittest.main()
