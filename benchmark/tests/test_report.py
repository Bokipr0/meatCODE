# Last updated: 2026-12-22 23:47 UTC · Claude (Sonnet 5.5, advisory) · D108: LeftOutD108CaveatTests (64 tests) · earlier 2026-12-22 23:22 UTC · Claude (Sonnet 5.5, advisory) · D107: the judge workers row with steps and from a record without them (59 tests) · earlier 2026-12-22 23:03 UTC · Claude (Sonnet 5.5, advisory 2) · QuoteCheckCaveatTests (2 tests) · earlier 2026-12-22 16:10 UTC · Claude (Sonnet 5.5, advisory 2) · D101: ReadingLineCaveatTests · earlier 2026-12-21 22:00 UTC · Claude (Sonnet 5.5, advisory 2) · D83 QuoteCheckReportTests (54 tests) · earlier 2026-12-21 21:43 UTC · Claude (Sonnet 5.5, advisory 2) · assertions for the no-sources note added to an existing test (still 53 tests) · earlier 2026-12-21 21:17 UTC · Claude (Sonnet 5.5, advisory 2) · D82 CalibrationReportTests (6 tests) and one end-to-end test with --compare-to · earlier 2026-12-21 18:19 UTC · Claude (Sonnet 5.5, advisory 2) · D73 two tests of the frozen-terms wording (45 tests) · earlier 2026-12-21 13:52 UTC · Claude (Sonnet 5.5, advisory 2) · D68 label, finding, per-question warning tests · earlier 2026-12-21 13:26 UTC · Claude (Sonnet 5.5, advisory 2) · D66 corpus-evidence caveat tests (40 tests) · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · D60 cells-cut wording · earlier 2026-12-21 08:25 UTC · Claude (Sonnet 5.5, advisory 2) · D57: judge section 429 rows (34 tests) · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: cut-off column test (33 tests) · earlier 2026-12-20 20:21 UTC · Claude (Sonnet 5.5, advisory 2) · D51: label 'between the passes' · earlier 2026-12-20 14:41 UTC · Claude (Sonnet 5.5, advisory) · 8 tests of the lane layout section and the speed caption · earlier 2026-12-20 13:45 UTC · Claude (Sonnet 5.5, advisory) · dry banner by either signal, n_done · earlier 2026-12-20 13:36 UTC · Claude (Sonnet 5.5, advisory) · tests of the structured probes section and the automatic probes file · earlier 2026-12-20 11:31 UTC · Claude (Sonnet 5.5, advisory) · NEW: tests of benchmark/report.py (sections, caveats built from facts, D40 four-recipe line, no gate words, no question or answer text)
"""Run:  /usr/local/bin/python3 benchmark/tests/test_report.py   (from anywhere)"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import recipes, report, run_check, run_pilot, score_run

FULL, PARTIAL, GRAPH = "meatcode:meatcode:classic-full:high", "meatcode:meatcode:classic-partial:high", "meatcode:meatcode:graph:high"
SLOW, SHIGH = "models:anthropic:claude-sonnet-5-5:low", "models:anthropic:claude-sonnet-5-5:high"


def cell(index, iv, answers=6, params=None):
    return {"answers": answers, "answers_with_missing_scores": 1, "test1": {"index": index, "interval_95": iv, "questions": {"q1": index, "q2": index}},
            "test2": {"index": index + 1.0, "interval_95": [iv[0] + 1.0, iv[1] + 1.0], "questions": {"q1": index, "q2": index}}, "parameters": params or {"ST-B1": {"scored": 6, "na": 0, "mean": 50.0, "sd": 1.0}}}


def results(mode="live", unscorable=None, refs=None, changes=None):
    cells = {FULL: cell(60.0, [55.0, 65.0]), PARTIAL: cell(58.0, [52.0, 64.0]), GRAPH: cell(40.0, [34.0, 46.0]), SLOW: cell(50.0, [44.0, 56.0]), SHIGH: cell(52.0, [47.0, 57.0])}
    cells[FULL]["parameters"]["QN-S2a"] = {"scored": 0, "na": 0, "mean": None, "sd": None}
    return {"run_id": "r9", "mode": mode, "judge_spend_usd_this_call": 1.234, "stopped_by_cap": False, "skipped_by_status": {},
            "summary": {"weights_version": "v0.2", "weights_sha256": "ab" * 32, "rules_in_prompt": ["reading_line"], "references_available": refs or [], "cells": cells,
                        "ranks": {"test1": {FULL: 1, PARTIAL: 2, SHIGH: 3, SLOW: 4, GRAPH: 5}, "test2": {FULL: 1, PARTIAL: 3, SHIGH: 2, SLOW: 4, GRAPH: 5}},
                        "rank_changes_test1_to_test2": changes if changes is not None else {PARTIAL: [2, 3], SHIGH: [3, 2]}},
            "stats": {"answers_scored": 30, "answers_with_error": 0, "recipes_failed": 0, "judge_calls": 700, "judge_calls_not_ok": 2, "quote_problems": 3, "schema_problems": 1,
                      "flipped_verdicts_between_passes": 4, "judge_cost_usd": 1.2, "unscorable_by_parameter": unscorable if unscorable is not None else
                      {"QN-S2a": 30, "QN-S2b": 30, "QN-S5": 30, "QL-B3": 30, "QL-S5": 5}}}


def check_doc(by_cell=None, verdict="warn"):
    checks = [{"name": "grid", "level": "pass", "detail": "all 30 planned answers are there with status ok"},
              {"name": "leaks", "level": "warn", "detail": "1 answer(s) whose web search reached our own material"}]
    if by_cell is not None:
        checks.append({"name": "held back (note)", "level": "pass", "detail": "note: ...", **({"data": {"by_cell": by_cell}} if by_cell else {})})
    return {"verdict": verdict, "answers_in_file": 31, "superseded_lines": 1, "plan": {"cells": [FULL], "questions": ["inv-02", "inv-03"], "repetitions": 3}, "checks": checks,
            "readings": {FULL: {"answers_ok": 6, "latency_median_s": 12.34, "latency_p90_s": 20.0, "cost_per_answer_usd": 0.0123, "cost_total_usd": 0.07, "searches_median": None,
                                "answer_chars_median": 3000, "answers_with_retries": 1}}}


class SectionTests(unittest.TestCase):
    def test_cell_labels_are_readable(self):
        self.assertEqual(report.cell_label(FULL), "MeatCODE classic, full pool")
        self.assertEqual(report.cell_label(PARTIAL), "MeatCODE classic, 172 listed papers")
        self.assertEqual(report.cell_label(GRAPH), "MeatCODE graph")
        self.assertEqual(report.cell_label(SLOW), "claude-sonnet-5-5 (low)")
        self.assertEqual(report.cell_label("odd"), "odd")

    def test_the_ranking_is_in_rank_order_with_the_overlap_against_the_leader(self):
        text = report.ranking(results(), 1)
        rows = [l for l in text.splitlines() if l.startswith("| ") and "rank" not in l][0:]
        order = [r.split("|")[2].strip() for r in rows]
        self.assertEqual(order[0], "MeatCODE classic, full pool")
        self.assertEqual(order[-1], "MeatCODE graph")
        self.assertIn("| 60.0 | [55.0, 65.0] |", text)
        graph = next(r for r in rows if "graph" in r)
        self.assertTrue(graph.rstrip().endswith("below |"), graph)            # [34, 46] does not touch [55, 65]
        partial = next(r for r in rows if "172" in r)
        self.assertTrue(partial.rstrip().endswith("not separated |"), partial)
        self.assertNotIn("pass", text.replace("Neither is a pass or a fail", ""))
        self.assertNotIn("FAIL", text)

    def test_test_2_uses_its_own_ranks(self):
        text = report.ranking(results(), 2)
        rows = [l for l in text.splitlines() if l.startswith("| ") and "rank" not in l]
        self.assertEqual([r.split("|")[2].strip() for r in rows][:3], ["MeatCODE classic, full pool", "claude-sonnet-5-5 (high)", "MeatCODE classic, 172 listed papers"])
        self.assertIn("| 61.0 | [56.0, 66.0] |", text)                                    # Test 2's own index and interval, not Test 1's

    def test_rank_changes_and_the_no_change_sentence(self):
        rows = {l.split("|")[1].strip(): l.split("|")[2].strip() for l in report.rank_changes(results()).splitlines() if l.startswith("| ") and "→" in l and "rank in" not in l}
        self.assertEqual(rows, {"MeatCODE classic, 172 listed papers": "2 → 3", "claude-sonnet-5-5 (high)": "3 → 2"})
        self.assertIn("No cell changes rank", report.rank_changes(results(changes={})))

    def test_the_effort_table_pairs_low_and_high_of_a_model(self):
        text = report.effort_table(results())
        self.assertIn("claude-sonnet-5-5 | 50.0 | 52.0 | 2.0 | overlap", text)
        self.assertEqual(report.effort_table({"summary": {"cells": {FULL: cell(1.0, [0.0, 2.0])}}}), "")

    def test_overlap_without_an_interval_never_claims_a_separation(self):
        self.assertTrue(report.overlap(None, [1, 2]))
        self.assertTrue(report.overlap([1, 2], [2, 3]))
        self.assertFalse(report.overlap([1, 2], [3, 4]))

    def test_the_parameter_matrix_says_why_the_four_are_not_scored(self):
        text = report.parameter_matrix(results())
        self.assertIn("| ST-B1 | 50.0 (6) |", text)
        qn = next(l for l in text.splitlines() if l.startswith("| QN-S2a"))
        self.assertEqual(qn.count("not scored: no source text"), 5)               # one per cell, with or without a row of its own
        self.assertNotIn("not scored: no source text", next(l for l in text.splitlines() if l.startswith("| ST-B1")))
        self.assertIn("never scored", text)

    def test_cut_off_answers_after_the_re_ask_are_a_column_and_a_caveat_in_the_readings(self):          # D56
        doc = check_doc()
        cell = next(iter(doc["readings"]))
        doc["readings"][cell]["answers_cut_off"] = 3
        table = report.readings_table(doc)
        self.assertIn("cut off after re-ask", table)
        self.assertIn("3 answer(s) were cut off at the output cap even after their one re-ask", table)
        self.assertIn("scored on their partial text", table)
        self.assertNotIn("were cut off at the output cap", report.readings_table(check_doc()))

    def test_the_readings_integrity_judge_and_probes_sections(self):
        self.assertIn("12.3", report.readings_table(check_doc()))
        self.assertIn("0.0123", report.readings_table(check_doc()))
        self.assertIn("not run on this folder", report.readings_table(None))
        integ = report.integrity(check_doc())
        self.assertIn("**warn**", integ)
        self.assertIn("| warn | leaks |", integ)
        self.assertIn("UNCHECKED", report.integrity(None))
        judge = report.judge_section(results(), "some/Judge-1")
        for want in ("some/Judge-1", "| calls not ok | 2 |", "| quote problems | 3 |", "| schema problems | 1 |", "between the passes | 4 |", "1.23"):
            self.assertIn(want, judge)
        self.assertIn("UNMEASURED", report.probes_section(None))
        probes = report.probes_section({"planted": {"caught": 0.8, "n": 30}, "padding": {"delta": 1.5}})
        self.assertIn("planted › caught: 0.800", probes)
        self.assertIn("padding › delta: 1.500", probes)

    def test_the_judge_section_says_what_the_stage_end_re_ask_did_and_reads_an_older_record(self):       # D107 follow-up (Lior, 22 Dec)
        res = results()
        old = report.judge_section(res, "some/Judge-1")
        self.assertIn("| calls not ok | 2 |", old)
        self.assertNotIn("asked once more", old)
        res["stats"]["judge_calls_asked_again"] = {"asked": 4, "ok": 3, "still_failed": 1, "not_asked_yet": 0, "not_ok_now": 1}
        new = report.judge_section(res, "some/Judge-1")
        self.assertIn("| calls the host never answered, asked once more at the stage end | 4 asked: 3 came back ok, 1 failed again (their recipes keep the single_pass / two_pass mark) |", new)
        self.assertIn("| calls not ok in the record that counts (after the re-ask) | 1 |", new)
        self.assertIn("| calls not ok (every call made, a failed first call included) | 2 |", new)
        self.assertNotIn("still waiting", new)
        res["stats"]["judge_calls_asked_again"]["not_asked_yet"] = 2
        self.assertIn("; 2 still waiting for their re-ask (the stage has not reached its end) |", report.judge_section(res, "some/Judge-1"))

    def test_the_judge_section_reports_the_429s_and_what_the_worker_pool_did(self):                  # D57 (Lior): the judge runs at 32; D107: it steps down on a burst of 429 and back up when quiet
        res = results()
        self.assertNotIn("HTTP 429", report.judge_section(res, "j"))                                  # a run scored before D57 has neither: nothing is made up
        res["stats"]["judge_host"] = {"http_429": 41, "requests_made": 1293}
        steps = [{"after_units": 41, "at_min": 40.0, "from": 32, "to": 24, "why": "x"}, {"after_units": 52, "at_min": 45.0, "from": 24, "to": 16, "why": "x"},
                 {"after_units": 90, "at_min": 90.0, "from": 16, "to": 24, "why": "x"}]
        res["stats"]["workers_this_call"] = {"asked": 32, "at_end": 24, "answers_judged_this_call": 195, "http_429": 41, "fell_back_after_units": 41, "steps": steps}
        text = report.judge_section(res, "j")
        self.assertIn("| HTTP 429 from the judge host (every call of the run) | 41 of 1293 requests |", text)
        self.assertIn("| judge workers in the last scoring call | 32 asked, 24 at the end (down to 24 after 41 answers and groups, down to 16 after 52 answers and groups, "
                      "back up to 24 after 90 answers and groups) |", text)
        res["stats"]["workers_this_call"] = {"asked": 32, "at_end": 32, "answers_judged_this_call": 195, "http_429": 0, "fell_back_after_units": None, "steps": []}
        res["stats"]["judge_host"] = {"http_429": 0, "requests_made": 8775}
        text = report.judge_section(res, "j")
        self.assertIn("0 of 8775 requests", text)
        self.assertIn("| judge workers in the last scoring call | 32 asked, no step down |", text)

    def test_the_judge_section_still_reads_a_record_made_before_the_ladder(self):                     # the mock's results.json: one drop to 16, no steps key
        res = results()
        res["stats"]["judge_host"] = {"http_429": 3, "requests_made": 8790}
        res["stats"]["workers_this_call"] = {"asked": 32, "at_end": 16, "answers_judged_this_call": 195, "http_429": 3, "fell_back_after_units": 41}
        self.assertIn("| judge workers in the last scoring call | 32 asked, 16 at the end (dropped to 16 at the first HTTP 429, after 41 answers and groups) |", report.judge_section(res, "j"))

    def test_the_structured_probes_file_is_read_as_defects_padding_and_order(self):
        doc = {"mode": "live", "numbers_are_meaningful": True, "partial": False, "stopped_by_spend_cap": False, "seeds": {"sample_and_mutations": 2026}, "sample": {"n_done": 28, "n_drawn": 40},
               "planted_defects": {"defect_types": {"add_flattery": {"cells": [
                   {"defect": "add_flattery", "recipe": "ST-S4", "kind": "judge", "expected": "down", "n_with_room": 20, "n_moved_expected": 17, "share_moved_expected": 0.85, "mean_change": -12.34, "n_not_scored": 1}]}},
                   "saw_nothing_cells": [{"recipe": "ST-B5", "defect": "add_flattery", "n_with_room": 3}],
                   "no_data_cells": [{"recipe": "QN-S5", "defect": "change_number"}]},
               "bias_probes": {"padding": {"pooled": {"mean_change": 4.56, "n_up": 9, "n_down": 2, "n_pairs": 40}, "by_recipe": {"ST-S2": {"mean_change": 22.5}, "QL-S1": {"mean_change": 0.4}},
                                           "length": {"mean_words_added": 31.2}},
                               "order": {"two_readings": {"verdicts_flipped": 6, "units_compared": 300, "share_flipped": 0.02, "mean_abs_score_difference": 1.234, "max_abs_score_difference": 25.0},
                                         "paragraph_swap": {"mean_change": -0.7, "n_pairs": 12}}},
               "judge": {"calls": 1500, "calls_not_ok": 3, "quote_problems": 2, "schema_problems": 1, "cost_usd": 11.9}}
        text = report.probes_section(doc)
        self.assertNotIn("DRY RUN", text)
        self.assertNotIn("Partial", text)
        for want in ("on 28 answers (seed 2026)", "| add_flattery | ST-S4 | judge | down | 20 | 17 | 85% | -12.3 | 1 |", "Did not move at all: ST-B5 × add_flattery.",
                     "No scored pair", "QN-S5 × change_number", "about 31.2 words added", "pooled mean change 4.6 points (9 up, 2 down, over 40 pairs)", "ST-S2 22.5; QL-S1 0.4",
                     "6 of 300 items changed verdict (2%)", "mean absolute score difference 1.23 points, largest 25.0", "Paragraph swap**: mean change -0.7 points over 12 pairs",
                     "Probe judge calls: 1500, not ok 3, quote problems 2, schema problems 1, cost about $11.90"):
            self.assertIn(want, text)
        dry = report.probes_section(dict(doc, mode="dry", numbers_are_meaningful=False))
        self.assertIn("DRY RUN: a fake judge made these numbers", dry)
        self.assertIn("DRY RUN", report.probes_section(dict(doc, numbers_are_meaningful=False)))      # either signal is enough
        self.assertIn("DRY RUN", report.probes_section(dict(doc, mode="dry")))
        part = report.probes_section(dict(doc, partial=True, stopped_by_spend_cap=True))
        self.assertIn("Partial: the probes stopped early at the spend cap", part)
        self.assertIn("Partial: the probes stopped early.", report.probes_section(dict(doc, partial=True)))


class CaveatTests(unittest.TestCase):
    def text(self, res, check=None, judge="J"):
        return "\n".join(report.caveats(res, check, judge))

    def test_a_dry_run_is_flagged_and_a_live_run_is_not(self):
        self.assertIn("THIS IS A DRY RUN", self.text(results(mode="dry")))
        self.assertNotIn("DRY RUN", self.text(results(mode="live")))

    def test_the_judge_is_named_and_the_draft_status_and_sample_are_stated(self):
        t = self.text(results(), judge="deepseek/X")
        self.assertIn("deepseek/X", t)
        self.assertIn("no human check", t)
        self.assertIn("`v0.2`", t)
        self.assertIn("`abababababab`", t)
        self.assertIn("2 question(s)", t)

    def test_the_partial_corpus_caveat_only_when_the_partial_cell_is_there(self):
        self.assertIn("61 papers held back", self.text(results()))
        no_partial = results()
        del no_partial["summary"]["cells"][PARTIAL]
        self.assertNotIn("61 papers", self.text(no_partial))

    def test_answers_citing_a_held_back_paper_are_named_with_their_cells(self):
        t = self.text(results(), check_doc(by_cell={GRAPH: ["t1", "t2"]}))
        self.assertIn("MeatCODE graph: 2", t)
        self.assertNotIn("MeatCODE graph: ", self.text(results(), check_doc(by_cell={})))
        self.assertNotIn("held-back papers (by DOI)", self.text(results(), None))

    def test_the_four_recipes_without_source_text_are_one_line(self):
        t = self.text(results())
        line = [l for l in t.splitlines() if l.startswith("Not scored: no source text")]
        self.assertEqual(len(line), 1)
        self.assertIn("QN-S2a, QN-S2b, QN-S5, QL-B3", line[0])
        self.assertIn("D40", line[0])
        self.assertIn("QL-S5 5", t)                                              # the other unscorable parameter keeps its count
        self.assertNotIn("QN-S2a 30", t)
        self.assertEqual([l for l in self.text(results(unscorable={})).splitlines() if "no source text" in l], [])

    def test_a_run_with_references_does_not_claim_a_keyless_core(self):
        self.assertIn("keyless core", self.text(results()))
        self.assertNotIn("keyless core", self.text(results(refs=["question_parts"])))

    def test_scoring_errors_and_skipped_answers_are_stated(self):
        res = results()
        res["stats"]["answers_with_error"] = 2
        res["skipped_by_status"] = {"truncated": 3}
        t = self.text(res)
        self.assertIn("2 answer(s) had a scoring error", t)
        self.assertIn("truncated", t)


class ReportTests(unittest.TestCase):
    def test_the_whole_report_has_every_section_and_no_gate_words(self):
        res = results()
        text = report.build_report(res, check_doc(by_cell={}), {"commit": "abcdef1234567890", "answer_model": "m", "graph_source": "knowledge_graph_only", "graph_version": "v7", "graph_papers": 233},
                                   {"manifest_sha256": "6c4e3f21d6cafc18" + "0" * 48, "papers": 172, "excluded_papers": 61}, "J", None, now="2026-12-20 12:00 UTC")
        for head in ("# Benchmark report · run `r9`", "## Run", "## Read this first", "## Test 1", "## Test 2", "### Rank changes", "### Low against high effort", "## Per parameter",
                     "## Speed and cost", "## Run integrity", "## The judge", "## Judge probes", "## Not measured"):
            self.assertIn(head, text)
        self.assertIn("2026-12-20 12:00 UTC", text)
        self.assertIn("`abcdef123456`", text)
        self.assertIn("6c4e3f21d6cafc18…", text)
        self.assertIn("questions: inv-02, inv-03", text)
        self.assertIn("No gate (D35)", text)
        self.assertNotIn("passed", text.lower())

    def test_the_not_measured_list_follows_the_facts(self):
        self.assertTrue(any("need a reference" in n for n in report.not_measured(results(), None, None)))
        self.assertFalse(any("need a reference" in n for n in report.not_measured(results(refs=["question_parts"]), check_doc(), {"x": 1})))
        self.assertFalse(any("probes" in n or "sensitivity" in n for n in report.not_measured(results(), check_doc(), {"x": 1})))

    def test_a_report_without_the_run_check_says_what_is_unchecked(self):
        text = report.build_report(results(), None, None, None, None, None)
        self.assertIn("UNCHECKED", text)
        self.assertIn("no raw readings", text.lower())
        self.assertIn("Run integrity (the run check was not run)", text)


class ReadingLineCaveatTests(unittest.TestCase):                                                  # D101
    def lines(self, rules):
        res = results()
        res["summary"]["rules_in_prompt"] = rules
        return [c for c in report.caveats(res, None, "judge-x") if "ST-B1" in c]

    def test_the_caveat_names_the_dropped_parameter_when_the_prompt_does_not_ask_for_the_reading_line(self):
        got = self.lines(["paraphrase_only"])
        self.assertEqual(len(got), 1)
        self.assertIn("D101", got[0])
        self.assertIn("left out of every cell's index", got[0])

    def test_no_caveat_when_the_rule_is_in_the_prompt_or_the_rules_were_not_recorded(self):
        self.assertEqual(self.lines(["reading_line", "paraphrase_only"]), [])
        self.assertEqual(self.lines(None), [])


class QuoteCheckCaveatTests(unittest.TestCase):                                                  # 22 Dec, from the mock rehearsal
    def lines(self, flags, cal=()):
        res = results()
        res["stats"]["flags_by_cell"] = flags
        if cal:
            res["summary"]["calibration_cells"] = list(cal)                        # calibration_ids only counts a cell the summary lists (the test passes one of the fixture's)
        return [c for c in report.caveats(res, None, "judge-x") if c.startswith("Quote check")]

    def test_a_cell_with_many_missing_quotes_is_named_with_its_share_and_the_note_says_nothing_changed(self):
        got = self.lines({"models:google:g:high": {"quote_not_found": 5, "quote_not_found_mean_share": 0.513}, "models:openai:o:high": {"quote_not_found": 8, "quote_not_found_mean_share": 0.231}})
        self.assertEqual(len(got), 1)
        self.assertIn("51%, 5 scores", got[0])
        self.assertIn("23%, 8 scores", got[0])
        self.assertLess(got[0].index("51%"), got[0].index("23%"))                  # the worst first
        self.assertIn("no score was changed or dropped (D35)", got[0])

    def test_small_shares_no_marks_and_the_calibration_cell_are_not_named(self):
        self.assertEqual(self.lines({"a:b:c:high": {"quote_not_found": 1, "quote_not_found_mean_share": 0.12}}), [])
        self.assertEqual(self.lines({"a:b:c:high": {"quote_not_found": 0, "quote_not_found_mean_share": None}}), [])
        cal = next(iter(results()["summary"]["cells"]))
        self.assertEqual(self.lines({cal: {"quote_not_found": 3, "quote_not_found_mean_share": 0.9}}, cal=[cal]), [])
        self.assertEqual(len(self.lines({cal: {"quote_not_found": 3, "quote_not_found_mean_share": 0.9}})), 1)      # the same flags without the calibration mark are named
        self.assertEqual(self.lines({}), [])


class LeftOutD108CaveatTests(unittest.TestCase):                                                  # D108 (Lior, 22 Dec): QN-B5 and ST-S5 left out of run 1's index
    def text(self, res):
        return "\n".join(report.caveats(res, None, "J"))

    def zeroed(self, refs, pids=("QN-B5", "ST-S5")):
        res = results(refs=refs)
        for c in res["summary"]["cells"].values():
            for pid in pids:
                c["parameters"][pid] = {"scored": 0, "na": 6, "mean": None, "sd": None}
        return res

    def test_both_parameters_are_named_with_the_reason_when_the_references_exist_and_nothing_was_scored(self):
        t = self.text(self.zeroed(["pooled_points", "persona_flags"]))
        lines = [l for l in t.splitlines() if l.startswith("Not scored: QN-B5") or l.startswith("Not scored: ST-S5")]
        self.assertEqual(len(lines), 2)
        self.assertIn("(conditions reported)", lines[0])
        self.assertIn("D108", lines[0])
        self.assertIn("the weights table did not change", lines[0])
        self.assertIn("bundled the figures of several studies", lines[0])
        self.assertIn("(matches the user's vocabulary)", lines[1])
        self.assertIn("built without terms", lines[1])

    def test_a_parameter_that_was_scored_for_any_cell_gets_no_line(self):
        res = self.zeroed(["pooled_points", "persona_flags"])
        res["summary"]["cells"][FULL]["parameters"]["QN-B5"] = {"scored": 2, "na": 0, "mean": 50.0, "sd": 1.0}
        t = self.text(res)
        self.assertNotIn("Not scored: QN-B5", t)
        self.assertIn("Not scored: ST-S5", t)

    def test_without_the_reference_of_that_kind_there_is_no_line_the_no_reference_note_covers_it(self):
        t = self.text(self.zeroed([]))
        self.assertNotIn("D108", t)
        self.assertIn("No reference material", t)
        only_pool = self.text(self.zeroed(["pooled_points"]))
        self.assertIn("Not scored: QN-B5", only_pool)
        self.assertNotIn("Not scored: ST-S5", only_pool)

    def test_a_run_whose_cells_have_no_entry_for_the_parameter_at_all_is_also_named(self):
        res = results(refs=["pooled_points", "persona_flags"])
        for c in res["summary"]["cells"].values():
            c["parameters"].pop("QN-B5", None)
            c["parameters"].pop("ST-S5", None)
        self.assertIn("Not scored: QN-B5", self.text(res))


class CutCellTests(unittest.TestCase):
    """D60: Gemini Carbon high is not part of run 1. The report says so where the cells are listed; no table, rank or integrity line treats it as a hole."""
    WORDING = "Gemini Carbon high not run in run 1 (D60)"

    def doc(self):
        d = check_doc()
        d["checks"].append({"name": report.CUT_CELLS_CHECK, "level": "pass", "detail": "note: %s (the cell stays defined: add it with --cells)" % self.WORDING})
        return d

    def test_the_wording_comes_out_of_the_run_check_note_exactly(self):
        self.assertEqual(report.cells_cut_note(self.doc()), self.WORDING)
        self.assertEqual(report.cells_cut_note(check_doc()), "")
        self.assertEqual(report.cells_cut_note(None), "")

    def test_the_run_facts_and_the_not_measured_list_carry_the_wording(self):
        text = report.build_report(results(), self.doc(), None, None, None, None, now="2026-12-21 09:00 UTC")
        facts = text.split("## Run")[1].split("## Read this first")[0]
        self.assertIn("- Cells: 5 · questions: inv-02, inv-03 · repetitions: 3 · " + self.WORDING, facts)
        self.assertIn("- " + self.WORDING + ".", text.split("## Not measured")[1])
        self.assertIn("| pass | cells cut from run 1 (note) |", text)                                  # shown in the integrity table as a pass, not a warning

    def test_a_report_without_the_note_says_nothing_about_run_1_and_has_no_hole(self):
        text = report.build_report(results(), check_doc(), None, None, None, None, now="2026-12-21 09:00 UTC")
        self.assertNotIn("not run in run 1", text)
        self.assertNotIn("carbon", text.lower())
        self.assertIn("- Cells: 5 · questions: inv-02, inv-03 · repetitions: 3\n", text)


class CorpusEvidenceTests(unittest.TestCase):
    """D66 (Lior, 21 Dec): the classic MeatCODE cells run as the product is. When their retrieval found nothing the report says so FIRST, per cell, with the counts."""
    FULL, PART = "meatcode:meatcode:classic-full:high", "meatcode:meatcode:classic-partial:high"

    def doc(self, by_cell, level="warn"):
        d = check_doc()
        d["checks"].append({"name": report.RETRIEVAL_CHECK, "level": level, "detail": "x", "data": {"by_cell": by_cell}})
        return d

    def counts(self, empty, fell, answers=15, failed=0):
        return {"answers": answers, "no_sources": empty, "used_fallback": fell, "retrieval_failed": failed}

    def test_the_caveat_names_each_classic_cell_with_its_counts_and_says_what_the_cells_then_measure(self):
        text = report.build_report(results(), self.doc({self.FULL: self.counts(15, 15), self.PART: self.counts(12, 11)}), None, None, None, None, now="2026-12-21 09:00 UTC")
        first = text.split("## Read this first")[1].split("\n- ")[1]                      # the FIRST caveat
        self.assertTrue(first.startswith("**No corpus evidence in the classic MeatCODE cells.**"), first[:120])
        self.assertIn("MeatCODE classic, full pool: 15 of 15 answers had no corpus evidence (empty sources, used_fallback true on 15)", first)
        self.assertIn("MeatCODE classic, 172 listed papers: 12 of 15 answers had no corpus evidence (empty sources, used_fallback true on 11)", first)
        self.assertIn("cannot show what the corpus adds; the graph cell is the grounded MeatCODE cell", first)

    def test_nothing_is_said_when_every_classic_answer_had_a_source_and_a_dry_run_note_still_comes_first(self):
        text = report.build_report(results(), self.doc({self.FULL: self.counts(0, 0)}, "pass"), None, None, None, None, now="2026-12-21 09:00 UTC")
        self.assertNotIn("No corpus evidence", text)
        self.assertEqual(report.corpus_evidence_caveat(None), [])
        both = report.caveats({**results(), "mode": "dry"}, self.doc({self.FULL: self.counts(2, 2)}), None)
        self.assertTrue(both[0].startswith("**THIS IS A DRY RUN.**"))
        self.assertTrue(both[1].startswith("**No corpus evidence"))

    def cond(self, empty, answers=15, by_q=None, failed=0, condensed=None):
        return {"answers": answers, "no_sources": empty, "used_fallback": empty, "retrieval_failed": failed, "keyword_condensing": answers if condensed is None else condensed,
                "no_sources_by_question": by_q or {}}

    def test_with_keyword_condensing_the_label_and_the_finding_are_said_once_and_the_d66_wording_is_gone(self):         # D68 (Lior, 21 Dec)
        text = report.build_report(results(), self.doc({self.FULL: self.cond(0), self.PART: self.cond(0)}, "pass"), None, None, None, None, now="2026-12-21 09:00 UTC")
        first = text.split("## Read this first")[1].split("\n- ")[1]
        self.assertIn('"classic Oracle + keyword condensing (benchmark adapter, not the product)"', first)
        self.assertIn("the product as it is returns 0 papers on 5 of 5 long questions (cut 0.40, whole-question query)", first)
        self.assertIn("ORIGINAL question", first)
        self.assertEqual(text.count("returns 0 papers on 5 of 5 long questions"), 1)                                      # once
        self.assertNotIn("No corpus evidence in the classic MeatCODE cells", text)
        self.assertNotIn("Still no corpus evidence", text)                                                                # every answer had a source: no per-question warning

    def test_an_answer_that_still_has_no_source_after_condensing_is_listed_per_question(self):
        doc = self.doc({self.FULL: self.cond(3, by_q={"inv-19": 3}), self.PART: self.cond(5, by_q={"inv-19": 3, "inv-42": 2})})
        out = report.corpus_evidence_caveat(doc)
        self.assertEqual(len(out), 2)
        self.assertIn("**Still no corpus evidence after keyword condensing:** MeatCODE classic, full pool: inv-19 (3 answers); MeatCODE classic, 172 listed papers: inv-19 (3 answers), inv-42 (2 answers)", out[1])
        self.assertIn("a retrieval miss of the product's gate (0.40)", out[1])

    FROZEN = {"frozen": True, "frozen_from": "draft 3", "selection": "terms frozen from an earlier prompt draft, selected by retrieval counts and titles before the run, no answer read; the question-words filter and the run code are the current ones",
              "selection_history": {"gate": 0.4, "steps": [{"step": "draft 1", "rows": {"inv-02": [4, 3], "inv-03": [0, 0]}}, {"step": "option b", "rows": {"inv-02": [6, 6], "inv-03": [6, 6]}}]}}

    def test_frozen_terms_are_said_in_plain_words_with_the_selection_counts_and_no_model_call_claim_remains(self):          # D73
        doc = self.doc({self.FULL: self.cond(0), self.PART: self.cond(0)}, "pass")
        out = report.corpus_evidence_caveat(doc, self.FROZEN)
        self.assertEqual(len(out), 1)
        self.assertIn("FROZEN before the run from an earlier prompt draft (draft 3), so no model call made keywords in this run", out[0])
        self.assertIn("selected by retrieval counts and titles before the run, no answer read", out[0])
        self.assertIn("draft 1 (papers found on full pool / 172 listed, per question: inv-02 4/3, inv-03 0/0); option b (papers found on full pool / 172 listed, per question: inv-02 6/6, inv-03 6/6)", out[0])
        self.assertIn("(gate 0.4)", out[0])
        self.assertNotIn("One cheap model call condenses", out[0])
        self.assertIn("ORIGINAL question", out[0])
        self.assertIn('"classic Oracle + keyword condensing (benchmark adapter, not the product)"', out[0])
        text = report.build_report(results(), doc, None, None, None, None, now="2026-12-21 09:00 UTC", run_record={"condenser": self.FROZEN})
        self.assertIn("FROZEN before the run", text.split("## Read this first")[1].split("\n- ")[1])

    def test_terms_made_in_the_run_or_a_block_that_is_not_frozen_keep_the_one_call_wording(self):                           # D73
        doc = self.doc({self.FULL: self.cond(0), self.PART: self.cond(0)}, "pass")
        for block in (None, {}, {"frozen": False}, {"frozen": True}, {"frozen": True, "frozen_from": "  "}, {"frozen": False, "frozen_from": "draft 3"}, "not a dict"):
            out = report.corpus_evidence_caveat(doc, block)
            self.assertIn("One cheap model call condenses each question", out[0], block)
            self.assertNotIn("FROZEN", out[0])
        self.assertEqual(report.frozen_terms_sentence({"frozen": True, "frozen_from": "x"}).count("not recorded"), 1)       # no history: said so, no crash

    def test_a_cell_asked_without_condensing_keeps_the_d66_wording(self):                                               # one classic cell not condensed: not a condensed run
        out = report.corpus_evidence_caveat(self.doc({self.FULL: self.cond(15), self.PART: self.cond(15, condensed=0)}))
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0].startswith("**No corpus evidence in the classic MeatCODE cells.**"))

    def test_a_retrieval_error_is_a_separate_caveat(self):
        out = report.corpus_evidence_caveat(self.doc({self.FULL: self.counts(0, 0, failed=3)}, "FAIL"))
        self.assertEqual(len(out), 1)
        self.assertIn("MeatCODE classic, full pool: 3 answer(s) reported grounded=false", out[0])
        self.assertTrue(out[0].startswith("**Retrieval errors"))


CAL = "calibration:deepinfra:deepseek-v4.1-flash-1214:high"


def results_with_calibration():
    """D82: the five cells of results() plus a calibration cell that scores highest (self-judging) and is NOT in the ranks."""
    r = results()
    cells = r["summary"]["cells"]
    cells[CAL] = cell(90.0, [85.0, 95.0], answers=6, params={"ST-B1": {"scored": 6, "na": 0, "mean": 80.0, "sd": 2.0}, "QN-S1": {"scored": 6, "na": 0, "mean": 70.0, "sd": 2.0}})
    for k in cells:
        if k != CAL:
            cells[k]["parameters"].setdefault("QN-S1", {"scored": 6, "na": 0, "mean": 40.0, "sd": 1.0})
    r["summary"]["calibration_cells"] = [CAL]
    return r


class QuoteCheckReportTests(unittest.TestCase):                                                  # D83: the normaliser version and the shared-quote count
    def test_the_judge_section_names_the_normaliser_version_and_counts_the_shared_quote_marks(self):
        r = results()
        r["stats"]["quote_normaliser"] = [2]
        r["stats"]["flags_by_cell"] = {FULL: {"shared_quote": 3}, PARTIAL: {"shared_quote": 1}, GRAPH: {}}
        text = report.judge_section(r, "some/Judge-1")
        self.assertIn("| quote problems | 3 |", text)
        self.assertIn("(normaliser version; 1 = case, spacing, quotes; 2 = also markdown marks) | 2 |", text)
        self.assertIn("| recipe scores (QL-B5, QN-B5) where one quote proves two different items (a mark only, no score changes) | 4 |", text)
        self.assertLess(text.index("quote problems"), text.index("normaliser version"))
        old = report.judge_section(results(), "some/Judge-1")                                    # a results file from before D83 shows neither row
        self.assertNotIn("normaliser version", old)
        self.assertNotIn("one quote proves two", old)


class CalibrationReportTests(unittest.TestCase):                                                         # D82
    def test_the_label_names_the_judge_model_cell_as_a_calibration_cell(self):
        self.assertEqual(report.cell_label(CAL), "deepseek-v4.1-flash-1214 (high) [calibration]")

    def test_the_cell_is_in_no_ranking_and_the_ranking_says_where_it_went(self):
        r = results_with_calibration()
        for test in (1, 2):
            text = report.ranking(r, test)
            self.assertNotIn("deepseek", text.split("Not ranked here")[0])
            self.assertIn("Not ranked here (calibration cell, see below): deepseek-v4.1-flash-1214 (high) [calibration].", text)
            self.assertEqual(text.count("| 1 |"), 1)
            self.assertIn("MeatCODE classic, full pool", [l for l in text.splitlines() if l.startswith("| 1 |")][0])                    # the leader is still the best RANKED cell
        self.assertNotIn("Not ranked here", report.ranking(results(), 1))                                    # a run without one says nothing

    def test_the_caveat_and_the_facts_line_name_the_calibration_cell_first_among_the_judge_caveats(self):
        r = results_with_calibration()
        cav = report.caveats(r, None, "judge-x")
        mine = [c for c in cav if c.startswith("**Calibration cell (not ranked)")]
        self.assertEqual(len(mine), 1)
        self.assertIn("The judge model also answered as a calibration cell; its own scores include self-judging", mine[0])
        self.assertLess(cav.index(mine[0]), next(i for i, c in enumerate(cav) if c.startswith("Every quality number")))
        text = report.build_report(r, None, None, None, None, None, now="2026-12-21 09:00 UTC")
        self.assertIn("- Cells: 5 ranked + 1 calibration (not ranked) · questions:", text)
        self.assertEqual([c for c in report.caveats(results(), None, "judge-x") if "Calibration cell" in c], [])

    def test_the_section_has_the_index_and_the_gap_to_the_ranked_cells_per_parameter(self):
        r = results_with_calibration()
        text = report.build_report(r, None, None, None, None, None, now="2026-12-21 09:00 UTC")
        sec = text.split("## The calibration cell (not ranked)")[1].split("\n## ")[0]
        self.assertIn("| deepseek-v4.1-flash-1214 (high) [calibration] | 90.0 | [85.0, 95.0] | 91.0 | [86.0, 96.0] | 6 |", sec)
        self.assertIn("against the 5 ranked cell(s) of this run", sec)
        self.assertIn("| ST-B1 | 80.0 | 50.0 | 30.0 | 5 |", sec)                                                        # 80 against the mean of five cells at 50
        self.assertIn("| QN-S1 | 70.0 | 40.0 | 30.0 | 5 |", sec)
        self.assertIn("| index, Test 1 (equal weights) | 90.0 | 52.0 | 38.0 | 5 |", sec)                                  # ranked cells: 60, 58, 40, 50, 52 -> mean 52
        self.assertIn("This cell does not search and has no sources, so QN-S3 reads 0 on answerable questions and QN-S4 is N/A", sec)   # advisory, 21 Dec: say it beside the index
        self.assertLess(sec.index("QN-S3 reads 0"), sec.index("| deepseek-v4.1-flash-1214 (high) [calibration] | 90.0"))
        self.assertNotIn("†", sec)                                                                                       # one run: the same pool, nothing to flag
        self.assertNotIn("Test 1 · rank", sec)
        self.assertNotIn("## The calibration cell", report.build_report(results(), None, None, None, None, None, now="2026-12-21 09:00 UTC"))

    def test_against_another_run_the_pool_parameters_carry_a_dagger_and_the_label_names_the_run(self):
        r = results_with_calibration()
        other = {"run_id": "run-one", "summary": {"cells": {SLOW: cell(70.0, [60.0, 80.0], params={"ST-B1": {"scored": 6, "na": 0, "mean": 60.0, "sd": 1.0}, "QN-S1": {"scored": 6, "na": 0, "mean": 30.0, "sd": 1.0}}),
                                                  SHIGH: cell(72.0, [62.0, 82.0], params={"ST-B1": {"scored": 6, "na": 0, "mean": 64.0, "sd": 1.0}})},
                                         "calibration_cells": []}}
        text = report.build_report(r, None, None, None, None, None, now="2026-12-21 09:00 UTC", compare=other, compare_label="run `run-one`")
        sec = text.split("## The calibration cell (not ranked)")[1].split("\n## ")[0]
        self.assertIn("against the 2 ranked cell(s) of run `run-one`", sec)
        self.assertIn("| ST-B1 | 80.0 | 62.0 | 18.0 | 2 |", sec)
        self.assertIn("| QN-S1 † | 70.0 | 30.0 | 40.0 | 1 |", sec)                                                          # one cell had a number: the count says so
        self.assertIn("† QN-S1 and QN-B5 read a pool of key points that each run builds from its own answers", sec)

    def test_the_parameter_matrix_puts_the_calibration_column_last(self):
        head = report.parameter_matrix(results_with_calibration()).splitlines()[0]
        self.assertTrue(head.rstrip().endswith("deepseek-v4.1-flash-1214 (high) [calibration] |"), head)

    def test_a_calibration_cell_with_no_ranked_cell_to_compare_says_so(self):
        r = results_with_calibration()
        r["summary"]["cells"] = {CAL: r["summary"]["cells"][CAL]}
        r["summary"]["ranks"] = {"test1": {}, "test2": {}}
        sec = report.calibration_section(r)
        self.assertIn("No ranked cell in this run to compare deepseek-v4.1-flash-1214 (high) [calibration] with.", sec)
        self.assertNotIn("Traceback", sec)


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))

    def main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = report.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_a_folder_without_results_stops(self):
        rc, out, err = self.main(["--run", str(self.d)])
        self.assertEqual(rc, 2)
        self.assertIn("score_run", err)
        (self.d / "scoring").mkdir()
        (self.d / "scoring" / "results.json").write_text(json.dumps({"summary": {"cells": {}}}), encoding="utf-8")
        self.assertEqual(self.main(["--run", str(self.d)])[0], 2)

    def test_a_calibration_cell_goes_through_score_and_report_unranked_and_compare_to_reads_another_run(self):                     # D82
        marker = "QMARK-the question text must not reach the report"
        def make(name, cells):
            run = self.d / name
            with contextlib.redirect_stdout(io.StringIO()):
                run_pilot.main(["--out", str(run), "--run-id", name, "--cells", cells, "--repetitions", "2", "--no-langfuse"])
            return run
        q = self.d / "q.jsonl"
        q.write_text(json.dumps({"id": "sample-q1", "text": marker, "class": "answerable"}) + "\n" + json.dumps({"id": "sample-q2", "text": "Another synthetic question?", "class": "trap"}) + "\n", encoding="utf-8")
        w = self.d / "w.json"
        w.write_text(json.dumps({"version": "synthetic", "types": ["AP", "TRAP"], "params": [{"id": p, "tab": "x", "weights": {"AP": 2, "TRAP": 1}} for p in list(recipes.RECIPES) + ["ST-S6"]]}), encoding="utf-8")
        both = make("both", "sonnet-5-5:low,gpt-6.2-sol:low")
        rows = [json.loads(l) for l in (both / "answers.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        for r in rows:
            if r["cell_id"].endswith("gpt-6.2-sol:low"):
                r["cell_id"] = CAL
        (both / "answers.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        alone = self.d / "alone"
        alone.mkdir()
        (alone / "answers.jsonl").write_text("\n".join(json.dumps(r) for r in rows if r["cell_id"] == CAL) + "\n", encoding="utf-8")
        for folder in (both, alone):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(score_run.main(["--answers", str(folder), "--questions", str(q), "--weights", str(w)]), 0)
        rc, out, err = self.main(["--run", str(both)])
        self.assertEqual(rc, 0, err)
        text = (both / "report.md").read_text(encoding="utf-8")
        self.assertIn("## The calibration cell (not ranked)", text)
        self.assertIn("against the 1 ranked cell(s) of this run", text)
        self.assertNotIn(marker, text)
        rc, out, err = self.main(["--run", str(alone), "--compare-to", str(both)])                                              # a calibration run read beside another run
        self.assertEqual(rc, 0, err)
        text = (alone / "report.md").read_text(encoding="utf-8")
        self.assertIn("No ranked cell in this run to compare", text)
        self.assertIn("against the 1 ranked cell(s) of run `both`", text)
        self.assertIn("each run builds from its own answers", text)
        rc, out, err = self.main(["--run", str(alone), "--compare-to", str(self.d / "nowhere")])
        self.assertEqual(rc, 2)
        self.assertIn("--compare-to", err)

    def test_the_whole_chain_in_dry_mode_ends_in_a_report_without_question_or_answer_text(self):
        run = self.d / "run"
        marker = "QMARK-the question text must not reach the report"
        with contextlib.redirect_stdout(io.StringIO()):
            run_pilot.main(["--out", str(run), "--run-id", "r1", "--cells", "sonnet-5-5:low,oracle:classic-full,oracle:classic-partial", "--repetitions", "2", "--no-langfuse"])
        q = self.d / "q.jsonl"
        q.write_text(json.dumps({"id": "sample-q1", "text": marker, "class": "answerable"}) + "\n" + json.dumps({"id": "sample-q2", "text": "Another synthetic question?", "class": "trap"}) + "\n", encoding="utf-8")
        w = self.d / "w.json"
        w.write_text(json.dumps({"version": "synthetic", "types": ["AP", "TRAP"], "params": [{"id": p, "tab": "x", "weights": {"AP": 2, "TRAP": 1}} for p in list(recipes.RECIPES) + ["ST-S6"]]}), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run_check.main(["--answers", str(run), "--questions", str(q), "--cells", "sonnet-5-5:low,oracle:classic-full,oracle:classic-partial", "--repetitions", "2"]), 0)
            self.assertEqual(score_run.main(["--answers", str(run), "--questions", str(q), "--weights", str(w)]), 0)
        rc, out, err = self.main(["--run", str(run)])
        self.assertEqual(rc, 0, err)
        text = (run / "report.md").read_text(encoding="utf-8")
        self.assertNotIn(marker, text)
        self.assertNotIn("Another synthetic question", text)
        self.assertIn("THIS IS A DRY RUN", text)
        self.assertIn("Run check verdict", text)
        self.assertIn("questions: sample-q1, sample-q2", text)
        self.assertIn("Not scored: no source text", text)
        self.assertIn("MeatCODE classic, 172 listed papers", text)

    def test_out_and_probes_are_honoured(self):
        (self.d / "scoring").mkdir()
        (self.d / "scoring" / "results.json").write_text(json.dumps(results()), encoding="utf-8")
        probes = self.d / "p.json"
        probes.write_text(json.dumps({"planted": {"caught": 0.5}}), encoding="utf-8")
        dest = self.d / "elsewhere" / "r.md"
        rc, out, err = self.main(["--run", str(self.d), "--out", str(dest), "--probes", str(probes)])
        self.assertEqual(rc, 0)
        self.assertIn("planted › caught: 0.500", dest.read_text(encoding="utf-8"))

    def test_the_probes_file_of_the_run_folder_is_read_without_a_flag_and_the_flag_wins(self):
        (self.d / "scoring").mkdir()
        (self.d / "scoring" / "results.json").write_text(json.dumps(results()), encoding="utf-8")
        (self.d / "probes").mkdir()
        (self.d / "probes" / "probes.json").write_text(json.dumps({"planted_defects": {"defect_types": {}}, "bias_probes": {"padding": {"pooled": {"mean_change": 9.87, "n_pairs": 3}}},
                                                                    "sample": {"n_done": 7}}), encoding="utf-8")
        rc, out, err = self.main(["--run", str(self.d)])
        self.assertEqual(rc, 0)
        text = (self.d / "report.md").read_text(encoding="utf-8")
        self.assertIn("pooled mean change 9.9 points", text)
        self.assertNotIn("UNMEASURED", text)
        other = self.d / "p.json"
        other.write_text(json.dumps({"planted": {"caught": 0.5}}), encoding="utf-8")
        self.main(["--run", str(self.d), "--probes", str(other)])
        text = (self.d / "report.md").read_text(encoding="utf-8")
        self.assertIn("planted › caught: 0.500", text)
        self.assertNotIn("pooled mean change 9.9", text)

    def test_without_any_probes_file_the_report_says_unmeasured(self):
        (self.d / "scoring").mkdir()
        (self.d / "scoring" / "results.json").write_text(json.dumps(results()), encoding="utf-8")
        self.main(["--run", str(self.d)])
        self.assertIn("UNMEASURED", (self.d / "report.md").read_text(encoding="utf-8"))


def run_record(concurrency="lanes", **extra):
    session = {"started_at": "2026-12-20T14:39:27+00:00", "answers_planned": 195, "concurrency": concurrency, "oracle_lanes": "one lane for all three MeatCODE cells",
               "lanes": {"oracle": 45, "openai:gpt-6.2-sol": 30}, "wall_s": 4500.0, "spent_usd": 27.4321,
               "lane_results": {"oracle": {"planned": 45, "delivered": 40, "failed": 3, "skipped": 2, "tripped": True, "retried": 5, "wall_s": 4400.0},
                                "openai:gpt-6.2-sol": {"planned": 30, "delivered": 30, "failed": 0, "skipped": 0, "tripped": False, "retried": 1, "wall_s": 80.0}},
               "interrupted": False, "budget_stopped": False, "crashes": []}
    session.update(extra)
    return {"run_id": "r", "sessions": [session]}


class LaneLayoutTests(unittest.TestCase):
    def test_wall_time_reads_in_seconds_minutes_or_hours(self):
        self.assertEqual([report.fmt_wall(x) for x in (0.4, 59, 89.9, 90, 3600, 5399, 5400, 7200)], ["0 s", "59 s", "90 s", "2 min", "60 min", "90 min", "1.5 h", "2.0 h"])
        self.assertEqual((report.fmt_wall(None), report.fmt_wall("x")), ("–", "–"))

    def test_the_lane_table_shows_each_lane_and_the_session_line(self):
        text = report.lanes_section(run_record())
        for want in ("Session 1 of 1 (2026-12-20 14:39): lanes · 195 answers planned · wall time 75 min · recorded spend $27.43", "MeatCODE cells: one lane for all three MeatCODE cells.",
                     "| oracle | 45 | 40 | 3 | 2 | yes | 5 | 73 min |", "| openai:gpt-6.2-sol | 30 | 30 | 0 | 0 | no | 1 | 80 s |"):
            self.assertIn(want, text)
        self.assertLess(text.index("| openai:gpt-6.2-sol |"), text.index("| oracle |"))                 # sorted by lane name
        self.assertNotIn("This session was", text)

    def test_an_interrupted_stopped_or_crashed_session_says_so(self):
        self.assertIn("**This session was interrupted.**", report.lanes_section(run_record(interrupted=True)))
        self.assertIn("**This session was stopped by the spend cap.**", report.lanes_section(run_record(budget_stopped=True)))
        both = report.lanes_section(run_record(interrupted=True, crashes=[{"lane": "oracle"}, {"lane": "x"}]))
        self.assertIn("**This session was interrupted and 2 lane crash(es).**", both)

    def test_several_sessions_of_a_resumed_run_are_all_listed(self):
        rec = run_record()
        rec["sessions"].append(dict(rec["sessions"][0], started_at="2026-12-21T08:00:00+00:00"))
        text = report.lanes_section(rec)
        self.assertIn("Session 1 of 2 (2026-12-20 14:39)", text)
        self.assertIn("Session 2 of 2 (2026-12-21 08:00)", text)

    def test_no_run_record_is_said_plainly_and_does_not_break(self):
        for rec in (None, {}, {"sessions": []}, {"sessions": "x"}, {"sessions": [None, 5]}):
            self.assertIn("No run record (run.json)", report.lanes_section(rec))
            self.assertFalse(report.ran_in_lanes(rec))

    def test_the_speed_caption_follows_how_the_answers_were_scheduled(self):
        lanes = report.readings_table(check_doc(), run_record("lanes"))
        self.assertIn("latencies were measured with the provider lanes running at the same time", lanes)
        self.assertNotIn("interleaved", lanes)
        one = report.readings_table(check_doc(), run_record("sequential"))
        self.assertNotIn("same time", one)
        self.assertIn("asked one after another", one)
        none = report.readings_table(check_doc(), None)
        self.assertIn("no run record", none)
        self.assertNotIn("same time", none)
        self.assertNotIn("interleaved", none)

    def test_the_report_has_the_run_layout_section_and_a_facts_line_when_lanes_ran(self):
        text = report.build_report(results(), check_doc(), None, None, None, None, run_record=run_record())
        self.assertIn("### Run layout", text)
        self.assertIn("### Readings", text)
        self.assertLess(text.index("### Run layout"), text.index("### Readings"))
        self.assertIn("- Answers were asked in 2 provider lanes at the same time", text)
        plain = report.build_report(results(), check_doc(), None, None, None, None)
        self.assertNotIn("provider lanes at the same time (see", plain)
        self.assertIn("No run record (run.json)", plain)

    def test_main_reads_run_json_from_the_run_folder(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        (d / "scoring").mkdir()
        (d / "scoring" / "results.json").write_text(json.dumps(results()), encoding="utf-8")
        (d / "run.json").write_text(json.dumps(run_record()), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(report.main(["--run", str(d)]), 0)
        self.assertIn("| oracle | 45 | 40 | 3 | 2 | yes | 5 | 73 min |", (d / "report.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
