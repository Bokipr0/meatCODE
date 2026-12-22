# Last updated: 2026-12-22 23:35 UTC · Claude (Fable 5.2) for Lior · D107 follow-up: AskAgainTests (10 tests, 16 deliberate breaks of the new code caught: the one stage-end re-ask of a call the host never answered) · earlier 2026-12-22 23:22 UTC · Claude (Sonnet 5.5, advisory) · D107: the pool ladder on a fake clock (95 tests) · earlier 2026-12-22 16:11 UTC · Claude (Sonnet 5.5, advisory) · D101: RulesFromPromptTests (8 tests: rules read from the prompt text, the note limit is not a cap, order of sources, the plan line, ST-B1 weight with and without the line) · earlier 2026-12-21 23:26 UTC · Claude (Sonnet 5.5, A/B-feedback session) for Lior · scoring-code audit: type, source-id and warning tests (6) · earlier 2026-12-21 22:08 UTC · Claude (Sonnet 5.5, advisory 2) · D86 JudgeModelOptionTests (58 tests) · earlier 2026-12-21 22:00 UTC · Claude (Sonnet 5.5, advisory 2) · D83 shared_quote per cell, version in the stats (53 tests) · earlier 2026-12-21 21:21 UTC · Claude (Sonnet 5.5, advisory 2) · D82 a calibration-only run (4 tests in CalibrationCellTests; 51 in the file) · earlier 2026-12-21 21:17 UTC · Claude (Sonnet 5.5, advisory 2) · D82 CalibrationCellTests (3 tests) · earlier 2026-12-21 18:16 UTC · Claude (Sonnet 5.5, advisory) · D80: inputs_for marks the vendor that lists only cited pages · earlier 2026-12-21 08:25 UTC · Claude (Sonnet 5.5, advisory 2) · D57: PoolPaceTests, 32 maximum, shared pace (46 tests) · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: 2 tests of scoring cut-off answers (36 tests) · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: flags, views, host stats, cap (34 tests) · earlier 2026-12-20 16:38 UTC · Claude (Sonnet 5.5, advisory 2) · test: inputs_for reads the answer through the citation view (D50) · earlier 2026-12-20 13:36 UTC · Claude (Sonnet 5.5, advisory) · 6 tests of the references wiring (load, hashes, no dir, wrong question or persona, tampered file, missing kind) · earlier 2026-12-20 11:27 UTC · Claude (Sonnet 5.5, advisory) · D40 tests: source text only with --source-texts · earlier 2026-12-20 11:25 UTC · Claude (Sonnet 5.5, advisory) · test: stored passages become source text · earlier 2026-12-20 10:46 UTC · Claude (Sonnet 5.5, advisory) · NEW: tests of benchmark/score_run.py (the whole-run scorer: worker pool, resume, spend cap, ST-S6 groups, the summary)
"""Run:  /usr/local/bin/python3 benchmark/tests/test_score_run.py   (from anywhere)"""
import contextlib
import io
import json
import math
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import recipes, references as refs_mod, run_pilot, score_run

MARKER = "QMARK-a synthetic question text that must not reach the results file"


def quiet(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = score_run.main(argv)
    return rc, out.getvalue(), err.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))

    def make_run(self, reps=3, cells="sonnet-5-5:low,gpt-6.2-sol:low"):
        run = self.d / "run"
        with contextlib.redirect_stdout(io.StringIO()):
            run_pilot.main(["--out", str(run), "--run-id", "r1", "--cells", cells, "--repetitions", str(reps), "--no-langfuse"])
        q = self.d / "q.jsonl"
        q.write_text(json.dumps({"id": "sample-q1", "text": MARKER, "class": "answerable"}) + "\n" +
                     json.dumps({"id": "sample-q2", "text": "Synthetic sample question 2.", "class": "trap"}) + "\n", encoding="utf-8")
        w = self.d / "w.json"
        w.write_text(json.dumps({"version": "synthetic", "types": ["AP", "TRAP"], "params": [
            {"id": p, "tab": "x", "weights": {"AP": 2, "TRAP": 1}} for p in list(recipes.RECIPES) + ["ST-S6"]]}), encoding="utf-8")
        return run, q, w

    def lines(self, path):
        return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


class InputTests(Case):
    def test_question_types_come_from_the_file_the_class_or_an_override(self):
        qs = {"a": {"class": "answerable"}, "b": {"class": "trap"}, "c": {"types": ["MECH", "GAP"]}, "d": {}, "e": {"class": "trap"}}
        f = self.d / "t.json"
        f.write_text(json.dumps({"e": ["PRAC", None]}), encoding="utf-8")
        got = score_run.load_types(qs, f)
        self.assertEqual(got, {"a": ("AP", None), "b": ("TRAP", None), "c": ("MECH", "GAP"), "d": ("AP", None), "e": ("PRAC", None)})
        self.assertEqual(score_run.load_types({"a": {"class": "trap"}})["a"], ("TRAP", None))

    def test_an_unknown_class_or_type_tag_stops_the_run_instead_of_becoming_ap(self):
        """Audit 21 Dec 2026: a class without a type ("practical") used to become AP silently, so QL-S5 and ST-B7 were never asked."""
        with self.assertRaises(ValueError) as cm:
            score_run.load_types({"smk-17": {"class": "practical"}})
        self.assertIn("smk-17", str(cm.exception))
        self.assertIn("types", str(cm.exception))
        self.assertEqual(score_run.load_types({"smk-17": {"class": "practical", "types": ["PRAC"]}})["smk-17"], ("PRAC", None))
        with self.assertRaises(ValueError):
            score_run.load_types({"q": {"class": "answerable", "types": ["PRACT"]}})                    # a typo in a type tag
        with self.assertRaises(ValueError):
            score_run.load_types({"q": {"class": "answerable", "types": ["AP", "NOPE"]}})
        f = self.d / "t.json"
        f.write_text(json.dumps({"q": ["MECH", "BAD"]}), encoding="utf-8")
        with self.assertRaises(ValueError):
            score_run.load_types({"q": {"class": "answerable"}}, f)                                      # the override file is checked too
        self.assertEqual(score_run.load_types({"q": {"types": ["ECO", None]}})["q"], ("ECO", None))      # a None second tag is fine

    def test_the_official_run_one_questions_all_have_a_type(self):
        official = Path(__file__).resolve().parents[1] / "private" / "questions" / "oracle_run1_questions_DRAFT.jsonl"
        if not official.is_file():
            self.skipTest("the private questions file is not on this machine")
        rows = {str(r["id"]): r for r in (json.loads(l) for l in official.read_text(encoding="utf-8").splitlines() if l.strip())}
        self.assertEqual(set(score_run.load_types(rows)), set(rows))                                      # raises if one question has no usable type

    def test_the_sources_of_a_record_either_fit_their_ids_or_the_run_says_so(self):
        ok = {"sources": [{}, {}], "settings": {"source_ids_in_order": [101, 205]}}
        self.assertEqual(score_run.source_id_problem(ok), "")
        self.assertEqual(score_run.source_id_problem({"sources": [{}, {}], "settings": {}}), "")           # a model cell has no id list: positions are right
        self.assertEqual(score_run.source_id_problem({"sources": [], "settings": {"source_ids_in_order": []}}), "")
        self.assertEqual(score_run.source_id_problem({}), "")
        self.assertIn("1 ids for 2 sources", score_run.source_id_problem({"sources": [{}, {}], "settings": {"source_ids_in_order": [101]}}))
        self.assertIn("no id", score_run.source_id_problem({"sources": [{}, {}], "settings": {"source_ids_in_order": [101, None]}}))
        self.assertIn("no id", score_run.source_id_problem({"sources": [{}, {}], "settings": {"source_ids_in_order": [101, " "]}}))
        self.assertIn("not a list", score_run.source_id_problem({"sources": [{}], "settings": {"source_ids_in_order": "101"}}))

    def test_the_code_hash_list_still_holds_the_two_files_the_audit_changed(self):
        for name in ("recipes.py", "score_run.py", "cite_view.py", "scoring.py", "judge.py"):
            self.assertIn(name, score_run.CODE_FILES)

    def test_a_meatcode_answer_keeps_its_own_source_ids_and_a_model_answer_is_numbered_from_one(self):
        rows = [{"url": "u1", "title": "t1"}, {"url": "u2", "title": "t2"}]
        oracle = score_run.source_views({"sources": rows, "settings": {"source_ids_in_order": [101, 205]}})
        self.assertEqual([s.id for s in oracle], ["101", "205"])
        model = score_run.source_views({"sources": rows, "settings": {}})
        self.assertEqual([s.id for s in model], ["1", "2"])
        broken = score_run.source_views({"sources": rows, "settings": {"source_ids_in_order": [101]}})   # a list that does not fit is not trusted
        self.assertEqual([s.id for s in broken], ["1", "2"])
        self.assertEqual(oracle[0].text, "")                                                              # no source text without a fetcher

    def test_stored_passages_are_source_text_only_when_the_switch_is_on_d40(self):
        rows = [{"url": "u1", "title": "t1", "passages": ["  First excerpt. ", "", "Second excerpt."]}, {"url": "u2", "title": "t2", "passages": []},
                {"url": "u3", "title": "t3"}, {"url": "u4", "title": "t4", "passages": "not a list"}, {"url": "u5", "title": "t5", "passages": [5, None, "ok"]}]
        rec = {"sources": rows, "settings": {"source_ids_in_order": [1, 2, 3, 4, 5]}}
        self.assertEqual([v.text for v in score_run.source_views(rec)], ["", "", "", "", ""])                        # D40: off by default
        views = score_run.source_views(rec, source_texts=True)
        self.assertEqual([v.text for v in views], ["First excerpt.\n\nSecond excerpt.", "", "", "", "ok"])
        full = {"answer_text": "a", "sources": rows, "settings": {}, "trace_id": "t"}
        self.assertFalse(score_run.inputs_for(full, {"text": "q"}, "AP", "", ()).has_source_text)
        inp = score_run.inputs_for(full, {"text": "q"}, "AP", "", (), source_texts=True)
        self.assertTrue(inp.has_source_text)
        none = score_run.inputs_for({"answer_text": "a", "sources": [{"url": "u"}], "settings": {}, "trace_id": "t"}, {"text": "q"}, "AP", "", ())
        self.assertFalse(none.has_source_text)

    def test_the_recipes_read_the_answer_with_the_citation_markers_the_citation_view_writes(self):       # D50 (cite_view)
        text = "First claim is here. Second claim has more words."
        rec = {"arm": "models", "vendor": "google", "status": "ok", "answer_text": text, "trace_id": "t", "settings": {},
               "sources": [{"url": "https://example.org/a", "title": "A"}, {"url": "https://example.org/b", "title": "B"}],
               "citations": [{"url": "https://example.org/b", "title": "B", "cited_text": "", "block_index": 0, "claim_text": "Second claim has more words.",
                              "start_index": text.index("Second"), "end_index": len(text)}]}
        inp = score_run.inputs_for(rec, {"text": "q"}, "AP", "", ())
        self.assertEqual(inp.answer, text + " [2]")                                                      # source 2 of the record's list, at the end of the span
        self.assertEqual(rec["answer_text"], text)                                                       # nothing stored changes
        plain = dict(rec, citations=[])
        self.assertEqual(score_run.inputs_for(plain, {"text": "q"}, "AP", "", ()).answer, text)          # no structured citations: the text as stored
        noted = dict(rec, answer_text=text + "\n\nMODEL NOTE\nA note the judge must not read.")
        self.assertNotIn("A note the judge", score_run.inputs_for(noted, {"text": "q"}, "AP", "", ()).answer)   # the note is still cut off

    def test_qn_s4_reads_the_retrieved_sources_of_each_cell_and_is_na_for_the_vendor_that_lists_only_cited_pages(self):       # D80 (Lior, 21 Dec)
        from benchmark import recipes
        sources = [{"url": "https://example.org/a", "title": "A"}, {"url": "https://example.org/b", "title": "B"}, {"url": "https://example.org/c", "title": "C"}]
        base = {"status": "ok", "trace_id": "t", "settings": {}, "sources": sources, "citations": []}
        q = {"text": "q"}

        def qn_s4(rec):
            return recipes.code_citations_per_retrieved(score_run.inputs_for(rec, q, "AP", "", ()))

        anthropic = dict(base, arm="models", vendor="anthropic", answer_text="A claim [2]. Another claim [2].")
        res = qn_s4(anthropic)
        self.assertEqual((res.status, round(res.score, 1), res.units), ("scored", 33.3, 3))                 # one of three retrieved sources is cited
        google = dict(base, arm="models", vendor="google", answer_text="A claim [2].")
        self.assertFalse(score_run.inputs_for(anthropic, q, "AP", "", ()).sources_cited_only)
        self.assertTrue(score_run.inputs_for(google, q, "AP", "", ()).sources_cited_only)
        self.assertEqual((qn_s4(google).status, qn_s4(google).score), ("na", None))
        classic = dict(base, arm="meatcode", vendor="meatcode", answer_text="A claim [101]. Another [103].", settings={"source_ids_in_order": [101, 102, 103]})
        self.assertAlmostEqual(qn_s4(classic).score, 100.0 * 2 / 3)
        none = dict(classic, sources=[], settings={"source_ids_in_order": []})
        self.assertEqual((qn_s4(none).status, qn_s4(none).score), ("na", None))

    def test_a_citation_to_a_meatcode_source_id_resolves_in_st_b4(self):
        rec = {"answer_text": "A claim [101] and another [205].", "sources": [{"url": "u1", "title": "t"}, {"url": "u2", "title": "t"}],
               "settings": {"source_ids_in_order": [101, 205]}, "trace_id": "t"}
        inp = score_run.inputs_for(rec, {"text": "q"}, "AP", "", ())
        self.assertEqual(recipes.code_citation_format(inp).score, 100.0)
        rec["settings"] = {}                                                                              # positional ids 1, 2: [101] would not resolve
        self.assertEqual(recipes.code_citation_format(score_run.inputs_for(rec, {"text": "q"}, "AP", "", ())).score, 0.0)


class SummaryTests(Case):
    def test_build_rows_takes_the_last_line_drops_errors_and_adds_st_s6_only_when_scored(self):
        rows = [{"trace_id": "a", "cell": "c1", "question_id": "q", "repetition": 1, "scores": {"P": 10.0}},
                {"trace_id": "a", "cell": "c1", "question_id": "q", "repetition": 1, "scores": {"P": 50.0}},
                {"trace_id": "b", "cell": "c1", "question_id": "q", "repetition": 2, "error": "boom"},
                {"trace_id": "c", "cell": "c2", "question_id": "q", "repetition": 1, "scores": {"P": 70.0}}]
        cons = [{"cell": "c1", "question_id": "q", "status": "scored", "score": 80.0}, {"cell": "c2", "question_id": "q", "status": "unscorable", "score": None},
                {"cell": "c3", "question_id": "q", "status": "failed", "score": 33.0}]                       # a group that did not score never lends its number
        rows.append({"trace_id": "d", "cell": "c3", "question_id": "q", "repetition": 1, "scores": {"P": 1.0}})
        got = {r["cell"]: r["scores"] for r in score_run.build_rows(rows, cons)}
        self.assertEqual(got, {"c1": {"P": 50.0, "ST-S6": 80.0}, "c2": {"P": 70.0}, "c3": {"P": 1.0}})

    def test_run_stats_count_what_the_checks_report(self):
        rows = [{"trace_id": "a", "recipe_status": {"X": "scored", "Y": "failed"}, "unscorable": {"Q": "no text"},
                 "checks": {"two_pass_agreement": {"X": {"flipped": ["c1"]}, "Z": None}}}, {"trace_id": "b", "error": "boom"}]
        judge = [{"status": "ok", "quote_problems": ["x"], "schema_problems": [], "cost_usd": 0.01}, {"status": "invalid", "quote_problems": [], "schema_problems": ["s1", "s2"], "reported_cost_usd": 0.02}]
        st = score_run.run_stats(rows, [{"status": "scored"}, {"status": "unscorable"}], judge)
        self.assertEqual((st["answers_scored"], st["answers_with_error"], st["recipes_failed"], st["flipped_verdicts_between_passes"]), (1, 1, 1, 1))
        self.assertEqual((st["judge_calls"], st["judge_calls_not_ok"], st["quote_problems"], st["schema_problems"], st["judge_cost_usd"]), (2, 1, 1, 2, 0.03))
        self.assertEqual(st["unscorable_by_parameter"], {"Q": 1})

    def test_build_rows_carries_the_graded_values_and_the_marks_to_the_scoring(self):      # D51
        rows = [{"trace_id": "a", "cell": "c1", "question_id": "q", "repetition": 1, "scores": {"P": 10.0}, "graded_scores": {"P": 90.0}, "flags": {"two_pass": True}},
                {"trace_id": "b", "cell": "c1", "question_id": "q", "repetition": 2, "scores": {"P": 20.0}}]
        got = {r["repetition"]: r for r in score_run.build_rows(rows, [])}
        self.assertEqual((got[1]["graded_scores"], got[1]["flags"]), ({"P": 90.0}, {"two_pass": True}))
        self.assertEqual((got[2]["graded_scores"], got[2]["flags"]), ({}, {}))                 # a row written before D51 still reads

    def test_the_pass_fail_parameters_are_the_pass_fail_recipes(self):
        self.assertEqual(set(score_run.PASSFAIL_PARAMS), {p for p, r in recipes.RECIPES.items() if r.shape == "passfail"})
        self.assertEqual(len(score_run.PASSFAIL_PARAMS), 10)
        self.assertIn("ST-B2", score_run.PASSFAIL_PARAMS)
        self.assertNotIn("ST-S6", score_run.PASSFAIL_PARAMS)

    def test_the_spend_counts_the_first_attempt_of_a_re_ask_and_the_cap_is_the_three_pass_cap(self):
        class R:
            def __init__(self, own, first=None):
                self.reported_cost_usd, self.cost_usd, self.first_attempt = None, own, first
            def spent_usd(self):
                return self.cost_usd + float((self.first_attempt or {}).get("cost_usd") or 0.0)
        self.assertAlmostEqual(score_run.judge_cost([R(0.01), R(0.02, {"cost_usd": 0.05})]), 0.08)
        self.assertEqual(score_run.DEFAULT_MAX_COST, 18.0)
        judge = [{"status": "ok", "cost_usd": 0.02, "first_attempt": {"cost_usd": 0.05}}, {"status": "ok", "reported_cost_usd": 0.01, "cost_usd": 0.5}]
        st = score_run.run_stats([], [], judge)
        self.assertAlmostEqual(st["judge_cost_usd"], 0.08)                                      # 0.02 + 0.05 first attempt + the host's own 0.01
        self.assertEqual((st["judge_calls"], st["judge_asks"], st["judge_calls_re_asked"]), (2, 3, 1))

    def test_flips_are_read_from_the_three_pass_agreement_and_from_old_two_pass_records(self):
        rows = [{"trace_id": "a", "checks": {"pass_agreement": {"X": {"flipped": ["c1", "c2"]}, "Z": None}}},
                {"trace_id": "b", "checks": {"two_pass_agreement": {"X": {"flipped": ["c9"]}}}}]
        self.assertEqual(score_run.run_stats(rows, [], [])["flipped_verdicts_between_passes"], 3)

    def test_marks_are_counted_per_cell_and_never_touch_a_score(self):
        rows = [{"trace_id": "a", "cell": "c1", "recipe_status": {"X": "scored", "Y": "scored"}, "flags": {"X": {"single_pass": True, "retried": 1}}},
                {"trace_id": "b", "cell": "c1", "recipe_status": {"X": "scored"}, "flags": {"X": {"quote_not_found": 0.25}}},
                {"trace_id": "c", "cell": "c2", "recipe_status": {"X": "scored"}, "flags": {}}]
        # the stored shape is {recipe: {flag: value}}: the counts are over recipe scores carrying the flag
        got = score_run.flag_counts(rows)
        self.assertEqual(sorted(got), ["c1", "c2"])
        self.assertEqual(got["c1"]["recipe_scores"], 3)
        self.assertEqual((got["c1"]["single_pass"], got["c1"]["retried"], got["c1"]["quote_not_found"]), (1, 1, 1))
        self.assertEqual(got["c1"]["quote_not_found_mean_share"], 0.25)
        self.assertEqual((got["c2"]["marked"], got["c2"]["quote_not_found_mean_share"]), (0, None))
        self.assertEqual(got["c1"]["marked"], 3)

    def test_the_shared_quote_mark_is_counted_per_cell_and_named_in_the_printed_marks(self):             # D83 (iii)
        rows = [{"trace_id": "a", "cell": "c1", "recipe_status": {"QN-B5": "scored", "QL-B5": "scored"}, "flags": {"QN-B5": {"shared_quote": 2}, "QL-B5": {}}},
                {"trace_id": "b", "cell": "c1", "recipe_status": {"QN-B5": "scored"}, "flags": {"QN-B5": {"shared_quote": 1}}}]
        got = score_run.flag_counts(rows)
        self.assertEqual((got["c1"]["shared_quote"], got["c1"]["marked"], got["c1"]["recipe_scores"]), (2, 2, 3))      # recipe scores carrying the mark, not passes
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            score_run.print_flags(got)
        self.assertIn("one quote for two items 2", buf.getvalue())

    def test_the_stats_carry_the_quote_normaliser_version_of_the_judge_rows(self):                    # D83 (i)
        from benchmark import judge as judge_mod
        st = score_run.run_stats([], [], [{"status": "ok", "quote_problems": [], "quote_normaliser": 2}, {"status": "ok", "quote_problems": []}])
        self.assertEqual(st["quote_normaliser"], [1, 2])                                                # a row written before D83 counts as version 1
        self.assertEqual(score_run.run_stats([], [], [{"status": "ok", "quote_problems": [], "quote_normaliser": 2}])["quote_normaliser"], [2])
        self.assertEqual(score_run.run_stats([], [], [])["quote_normaliser"], [judge_mod.QUOTE_NORMALISER_VERSION])

    def test_an_st_s6_group_adds_one_score_and_its_own_marks_to_the_cell(self):
        cons = [{"cell": "c1", "status": "scored", "flags": {"two_pass": True}}, {"cell": "c1", "status": "failed", "flags": {"two_pass": True}}]
        got = score_run.flag_counts([], cons)
        self.assertEqual((got["c1"]["recipe_scores"], got["c1"]["two_pass"], got["c1"]["marked"]), (1, 1, 1))     # only the group that scored counts

    def test_the_judge_host_stats_say_not_reported_when_the_usage_block_has_no_cached_count(self):
        j = [{"latency_s": 10.0, "model_returned": "m-1", "usage": {"prompt_tokens": 100}, "errors": []},
             {"latency_s": 30.0, "model_returned": "m-1", "usage": {"prompt_tokens": 100}, "errors": ["HTTP 429"], "first_attempt": {"cost_usd": 0.0}}]
        h = score_run.host_stats(j)
        self.assertEqual((h["latency_s_mean"], h["latency_s_max"], h["http_429"], h["requests_made"]), (20.0, 30.0, 1, 3))
        self.assertEqual(h["model_returned"], {"m-1": 2})
        self.assertIsNone(h["cached_prompt_tokens"])
        self.assertIsNone(h["cached_share"])
        j[0]["usage"]["prompt_tokens_details"] = {"cached_tokens": 40}
        h = score_run.host_stats(j)
        self.assertEqual((h["cached_prompt_tokens"], h["cached_share"], h["usage_blocks_with_cached_count"]), (40, 0.2, 1))
        self.assertEqual(score_run.host_stats([])["latency_s_mean"], None)

    def test_the_four_views_and_the_order_line_print_and_no_winner_is_named(self):
        from benchmark import scoring
        table = scoring.table_from_dict({"version": "t", "types": ["AP"], "params": [{"id": "ST-B2", "tab": "x", "weights": {"AP": 3}}, {"id": "ST-B1", "tab": "x", "weights": {"AP": 2}}]})
        rows = [{"cell": "A", "question_id": "q", "repetition": 1, "scores": {"ST-B2": 100.0, "ST-B1": 60.0}, "graded_scores": {"ST-B2": 100.0}},
                {"cell": "B", "question_id": "q", "repetition": 1, "scores": {"ST-B2": 0.0, "ST-B1": 70.0}, "graded_scores": {"ST-B2": 95.0}}]
        result = scoring.summarise(rows, table, {"q": ("AP", None)}, run_id="r", bootstrap=0, passfail_params=score_run.PASSFAIL_PARAMS)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            score_run.print_summary(result, score_run.run_stats([], [], []), {}, dry=True)
        text = out.getvalue()
        self.assertIn("graded pass/fail", text)
        self.assertIn("without pass/fail", text)
        self.assertIn("NOT the same in all four views", text)
        self.assertNotIn("winner", text.lower())
        self.assertNotIn("best cell", text.lower())


class PoolTests(Case):
    def test_every_task_runs_and_the_results_are_handled_on_the_calling_thread(self):
        seen, threads = [], set()
        tasks = [(lambda i=i: ({"i": i}, [])) for i in range(12)]
        def handle(row, jr):
            threads.add(threading.get_ident())
            seen.append(row["i"])
            return 0.5
        spent, stopped = score_run.pool_run(tasks, 4, None, handle)
        self.assertEqual((sorted(seen), spent, stopped), (list(range(12)), 6.0, False))
        self.assertEqual(threads, {threading.get_ident()})

    def test_the_spend_cap_stops_new_work(self):
        started = []
        def task(i):
            started.append(i)
            return {"i": i}, []
        spent, stopped = score_run.pool_run([(lambda i=i: task(i)) for i in range(50)], 1, 2.0, lambda row, jr: 1.0)
        self.assertTrue(stopped)
        self.assertLess(len(started), 10)                      # two units reach the cap; only the ones already queued finish
        self.assertGreaterEqual(spent, 2.0)

    def test_the_tasks_really_run_in_parallel(self):
        gate = threading.Barrier(3, timeout=5)
        def task():
            gate.wait()                                         # three threads must be inside at the same time
            return {}, []
        score_run.pool_run([task, task, task], 3, None, lambda r, j: 0.0)


class FakeClock:
    """A clock the test moves by hand (seconds)."""
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


class PoolPaceTests(Case):
    """D57 (Lior): the judge stage runs 32 answers at once. D107: it steps 32 -> 24 -> 16 on a burst of HTTP 429 from the judge host and back up after a quiet spell
    (it used to drop to 16 for good at the first 429)."""
    R429 = [{"errors": ["HTTP 429 (attempt 1)"]}]
    PER_MIN = 33                                                           # requests a minute at 32 answers at once (the mock: 33)

    def test_the_count_reads_only_http_429_entries(self):
        rows = [{"errors": ["HTTP 429 (attempt 1)", "HTTP 429 (attempt 2)"]}, {"errors": ["HTTP 503 (attempt 1)", "timed out (attempt 429)"]}, {"errors": None}, {}]
        self.assertEqual(score_run.count_429(rows), 2)
        self.assertEqual(score_run.count_429([]), 0)

    def test_the_ladder_is_the_asked_level_then_24_then_16_and_nothing_at_16_or_less(self):
        self.assertEqual(score_run.ladder(32), [32, 24, 16])
        self.assertEqual(score_run.ladder(24), [24, 16])
        self.assertEqual(score_run.ladder(20), [20, 16])
        self.assertEqual(score_run.ladder(17), [17, 16])
        self.assertEqual((score_run.ladder(16), score_run.ladder(4), score_run.ladder(1)), ([16], [4], [1]))
        self.assertEqual(score_run.FALLBACK_WORKERS, 16)

    # ---- the live tally
    def test_the_pulse_counts_what_is_inside_the_window_and_forgets_what_is_older_than_an_hour(self):
        clock = FakeClock()
        pulse = score_run.HostPulse(clock)
        pulse.note(10, 2)
        clock.t += 400
        pulse.note(5, 0)
        clock.t += 400
        pulse.note(1, 1)
        self.assertEqual(pulse.window(100), (1, 1))
        self.assertEqual(pulse.window(500), (6, 1))
        self.assertEqual(pulse.window(900), (16, 3))
        clock.t += 3700
        pulse.note(1, 0)
        self.assertEqual(pulse.window(7200), (1, 0))                       # the older ones were dropped

    def test_the_pulse_can_be_written_from_many_threads(self):
        pulse = score_run.HostPulse()
        def work():
            for _ in range(500):
                pulse.note(1, 1)
        ts = [threading.Thread(target=work) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(pulse.window(60), (4000, 4000))

    class _Inner:
        host = "inner-host"
        def __init__(self, statuses):
            self.statuses, self.calls = list(statuses), []
        def request(self, *a, **kw):
            self.calls.append((a, kw))
            st = self.statuses.pop(0)
            if isinstance(st, BaseException):
                raise st
            return st, {"retry-after": "7"}, "text"

    def test_the_watched_client_passes_every_request_through_and_tallies_it(self):
        pulse = score_run.HostPulse()
        inner = self._Inner([200, 429, 500, 429])
        client = score_run.WatchedClient(inner, pulse)
        self.assertEqual(client.request("POST", "/x", {"a": 1}, timeout=9.0), (200, {"retry-after": "7"}, "text"))
        self.assertEqual(inner.calls[0], (("POST", "/x", {"a": 1}), {"timeout": 9.0}))
        for _ in range(3):
            client.request("POST", "/x")
        self.assertEqual(pulse.window(60), (4, 2))                           # the 500 is a request, not a 429
        self.assertEqual(client.host, "inner-host")                          # everything else is passed on

    def test_a_request_that_times_out_counts_as_a_request_and_the_error_still_reaches_the_judge(self):
        pulse = score_run.HostPulse()
        client = score_run.WatchedClient(self._Inner([TimeoutError("DeepInfra did not answer in time."), ConnectionError("OSError")]), pulse)
        with self.assertRaises(TimeoutError):
            client.request("POST", "/x")
        with self.assertRaises(ConnectionError):
            client.request("POST", "/x")
        self.assertEqual(pulse.window(60), (2, 0))

    # ---- the rule, on its own
    def drive(self, schedule, minutes, asked=32, per_min=None):
        """One tick a minute: note that minute's requests (`schedule(minute)` -> HTTP 429 that minute), ask next_level, apply it. -> [(minute, from, to)]"""
        clock = FakeClock(0.0)
        pulse, levels, level, last, steps = score_run.HostPulse(clock), score_run.ladder(asked), asked, None, []
        for m in range(minutes + 1):
            clock.t = m * 60.0
            pulse.note(self.PER_MIN if per_min is None else per_min, schedule(m))
            new, why = score_run.next_level(levels, level, math.inf if last is None else clock.t - last, pulse)
            if new != level:
                self.assertTrue(why)
                steps.append((m, level, new))
                level, last = new, clock.t
        return steps

    def test_a_burst_steps_the_pool_down_one_level_at_a_time_and_quiet_brings_it_back_up_one_level_at_a_time(self):
        burst = lambda m: 5 if 10 <= m < 20 else 0                         # ten minutes at 15 % (the mock's burst was 26 % for ten minutes)
        # 10 429 in the 10-minute window are 3 % of its 330 requests (minute 11); 5 minutes later the burst still goes on: the second step; the last 429 is in minute 19, so the first
        # window of 15 clean minutes ends in minute 34 (and the one after that, 15 minutes later, in 49): one step up at a time
        self.assertEqual(self.drive(burst, 70), [(11, 32, 24), (16, 24, 16), (34, 16, 24), (49, 24, 32)])

    def test_the_mocks_early_rate_of_about_one_percent_does_not_step_the_pool_down(self):
        early = lambda m: 1 if m % 3 == 0 else 0                           # 11 in 33 minutes of 33 requests a minute: 1 %, up to 4 in a window
        self.assertEqual(self.drive(early, 120), [])

    def test_a_few_429_in_a_thin_stream_still_step_down_when_they_are_3_percent_of_it(self):
        self.assertEqual(self.drive(lambda m: 1 if m >= 5 else 0, 40, per_min=3), [(7, 32, 24), (12, 24, 16)])   # 3 of 24 requests (12 %): the share is what counts, not the volume

    def test_a_step_waits_five_minutes_after_the_last_one_even_in_a_storm(self):
        steps = self.drive(lambda m: 20, 40)
        self.assertEqual([m for m, _, _ in steps], [0, 5])                  # the first as soon as the host shows it; the second 5 minutes later; 16 is the floor
        self.assertEqual([(a, b) for _, a, b in steps], [(32, 24), (24, 16)])

    def test_the_evidence_for_the_next_step_is_only_what_came_after_the_last_step(self):
        # one stormy minute (0) makes the first step; at minute 5 the window is only what came after it: nothing, so no second step
        self.assertEqual(self.drive(lambda m: 20 if m == 0 else 0, 12), [(0, 32, 24)])
        # a burst that goes on after the step is evidence again: stormy minutes 0 to 3 -> the second step at minute 5
        self.assertEqual(self.drive(lambda m: 20 if m < 4 else 0, 12), [(0, 32, 24), (5, 24, 16)])

    def test_the_reason_a_step_gives_is_the_evidence_in_words(self):
        clock = FakeClock(0.0)
        pulse = score_run.HostPulse(clock)
        pulse.note(300, 12)
        clock.t = 10.0
        self.assertEqual(score_run.next_level([32, 24, 16], 32, math.inf, pulse), (24, "12 HTTP 429 in 300 requests in the last 10 minutes"))
        clock.t = 400.0
        pulse.note(100, 9)
        self.assertEqual(score_run.next_level([32, 24, 16], 24, 300.0, pulse), (16, "9 HTTP 429 in 100 requests in the last 5 minutes"))      # only since the step (300 s)
        clock.t = 5000.0
        pulse.note(150, 0)
        self.assertEqual(score_run.next_level([32, 24, 16], 16, 2000.0, pulse), (24, "no HTTP 429 in 150 requests in the last 15 minutes"))

    def test_a_level_the_ladder_does_not_have_counts_as_the_next_one_below_it(self):
        clock = FakeClock(0.0)
        pulse = score_run.HostPulse(clock)
        pulse.note(300, 40)
        clock.t = 10.0
        self.assertEqual(score_run.next_level([32, 24, 16], 20, math.inf, pulse)[0], 20)       # nothing lower to go to
        clock.t = 5000.0
        pulse.note(300, 0)
        self.assertEqual(score_run.next_level([32, 24, 16], 20, math.inf, pulse)[0], 24)       # and up one step from there

    def test_the_pool_never_goes_below_16_or_above_the_asked_level(self):
        steps = self.drive(lambda m: 30 if m < 60 else 0, 200)
        self.assertTrue(all(16 <= a <= 32 and 16 <= b <= 32 for _, a, b in steps))
        self.assertEqual(steps[-1][2], 32)                                   # and it ends where it started once the host is quiet
        self.assertEqual(self.drive(lambda m: 30, 30, asked=16), [])         # nothing to step to at 16 ...
        self.assertEqual(self.drive(lambda m: 30, 30, asked=4), [])
        self.assertEqual(self.drive(lambda m: 30 if m < 3 else 0, 80, asked=20), [(0, 20, 16), (17, 16, 20)])   # ... and a short ladder has two levels

    def test_a_silent_host_is_not_a_quiet_one_the_pool_climbs_back_only_on_real_traffic(self):
        # 5 requests a minute is 80 in 15 minutes: under the 100 a quiet spell needs
        steps = self.drive(lambda m: 2 if m < 3 else 0, 60, per_min=5)
        self.assertEqual(steps, [(1, 32, 24)])                               # no way back up on so little traffic, even after 59 quiet minutes

    def test_a_single_429_now_and_then_is_not_a_quiet_spell_for_the_climb_back(self):
        steps = self.drive(lambda m: 12 if m < 2 else (1 if m % 10 == 0 else 0), 120)
        self.assertEqual([(a, b) for _, a, b in steps[:1]], [(32, 24)])
        self.assertTrue(all(b < a for _, a, b in steps))                    # a 429 in every 15 minutes: it never climbs back

    # ---- the pool
    def test_32_workers_really_run_32_answers_at_once_and_stay_there_without_a_429(self):
        gate = threading.Barrier(32, timeout=10)
        pace = {}
        def task():
            gate.wait()                                          # 32 threads must be inside at the same time
            return {}, []
        score_run.pool_run([task] * 32, 32, None, lambda r, j: 0.0, pace=pace, notice=lambda m: self.fail("no 429: no notice"))
        self.assertEqual((pace["workers_asked"], pace["workers_now"], pace["units"], pace["http_429"], pace["steps"]), (32, 32, 32, 0, []))
        self.assertNotIn("fell_back_after_units", pace)

    def run_pool_with_a_burst(self, burst=range(5, 60), total=240):
        """The tally is the test's: every finished answer moves the clock 30 s and notes 33 requests (what the live client would have noted), those numbered in `burst` with 6 HTTP 429
        each. (The tasks finish at once, so the pool sees them in batches of up to 32 and looks in between: the exact unit of a step varies, the sequence of levels does not.)"""
        clock = FakeClock(0.0)
        pulse, pace, notes, k = score_run.HostPulse(clock), {}, [], [0]
        def handle(row, jr):
            clock.t += 30.0
            pulse.note(33, 6 if k[0] in burst else 0)
            k[0] += 1
            return 0.0
        score_run.pool_run([(lambda i=i: ({"i": i}, [])) for i in range(total)], 32, None, handle, pace=pace, notice=notes.append, pulse=pulse)
        return pace, notes

    def test_a_burst_steps_the_pool_down_says_so_and_loses_no_answer(self):
        pace, notes = self.run_pool_with_a_burst()
        steps = pace["steps"]
        self.assertGreaterEqual(len(steps), 1)
        self.assertEqual((steps[0]["from"], steps[0]["to"]), (32, 24))
        self.assertEqual(pace["fell_back_after_units"], steps[0]["after_units"])
        self.assertEqual(pace["units"], 240)                                  # every answer was still judged
        self.assertEqual(len(notes), len(steps))                              # one notice a step
        self.assertIn("stepping down", notes[0])
        self.assertIn("24 answers at a time", notes[0])
        self.assertIn("HTTP 429 in", notes[0])
        self.assertEqual(pace["workers_asked"], 32)

    def test_every_step_moves_one_level_and_a_quiet_stretch_after_the_burst_brings_the_pool_back_to_32(self):
        pace, notes = self.run_pool_with_a_burst(total=500)
        levels = [32] + [st["to"] for st in pace["steps"]]
        self.assertTrue(all(abs(levels.index(b) - levels.index(a)) <= 2 for a, b in zip(levels, levels[1:])))
        for st in pace["steps"]:
            self.assertIn((st["from"], st["to"]), [(32, 24), (24, 16), (16, 24), (24, 32)])
            self.assertTrue(st["why"])
        self.assertGreater(len(pace["steps"]), 1)
        self.assertEqual(pace["steps"][-1]["to"], 32)
        self.assertEqual(pace["workers_now"], 32)
        self.assertTrue(any("back up" in n for n in notes))
        self.assertEqual([st["after_units"] for st in pace["steps"]], sorted(st["after_units"] for st in pace["steps"]))
        json.dumps(pace)                                                      # the pace goes into results.json: nothing in it may be an object

    def test_the_pool_looks_between_answers_a_burst_is_seen_while_every_answer_is_still_running(self):
        # an answer takes the better part of an hour, so the pool must not wait for one to finish before it reads the host's answers
        clock, release, started = FakeClock(0.0), threading.Event(), threading.Semaphore(0)
        pulse, pace, notes = score_run.HostPulse(clock), {}, []
        def task():
            started.release()
            release.wait(30)
            return {}, []
        with mock.patch.object(score_run, "TICK_S", 0.01):
            runner = threading.Thread(target=score_run.pool_run, args=([task] * 40, 32, None, lambda r, j: 0.0),
                                      kwargs={"pace": pace, "notice": notes.append, "pulse": pulse}, daemon=True)
            runner.start()
            for _ in range(32):
                self.assertTrue(started.acquire(timeout=10))                 # 32 answers are running and none has finished
            pulse.note(33, 10)                                               # the host pushes back
            for _ in range(500):
                if pace.get("steps"):
                    break
                time.sleep(0.01)
            seen = list(pace.get("steps") or [])
            release.set()
            runner.join(30)
        self.assertEqual([(st["from"], st["to"], st["after_units"]) for st in seen], [(32, 24, 0)])
        self.assertEqual(len(notes), 1)
        self.assertEqual(pace["units"], 40)

    def test_without_a_burst_the_pool_never_steps(self):
        pace, notes = self.run_pool_with_a_burst(burst=range(0))
        self.assertEqual((pace["steps"], pace["workers_now"], notes), ([], 32, []))

    def run_at_a_carried_level(self, level, total=100):
        pace = {"workers_asked": 32, "workers_now": level, "units": 5, "http_429": 1, "steps": [{"after_units": 5, "at_min": 1.0, "from": 32, "to": level, "why": "x"}]}
        lock, inflight, peak = threading.Lock(), [0], [0]
        def task():
            with lock:
                inflight[0] += 1
                peak[0] = max(peak[0], inflight[0])
            time.sleep(0.01)
            with lock:
                inflight[0] -= 1
            return {}, []
        notes = []
        score_run.pool_run([task] * total, 32, None, lambda r, j: 0.0, pace=pace, notice=notes.append, pulse=score_run.HostPulse(FakeClock()))
        return peak[0], pace, notes

    def test_the_lowered_level_carries_into_the_next_pool_of_the_same_stage(self):
        peak, pace, notes = self.run_at_a_carried_level(24)
        self.assertLessEqual(peak, 24)                                        # the consistency groups of the stage do not jump back to 32 ...
        self.assertEqual((pace["workers_now"], len(pace["steps"]), notes), (24, 1, []))    # ... and nothing changes without evidence
        peak16, _, _ = self.run_at_a_carried_level(16)
        self.assertLessEqual(peak16, 16)

    def test_the_control_without_a_lowered_level_the_same_pool_goes_past_24_at_once(self):
        peak, pace, notes = self.run_at_a_carried_level(32)
        self.assertGreater(peak, 24)

    def test_without_a_live_tally_the_pool_reads_the_calls_and_429_in_each_finished_answers_records(self):
        calls = [{"errors": ["HTTP 429 (attempt 1)"]}] * 3 + [{"errors": []}] * 7                 # 3 in 10: 30 %
        with mock.patch.object(score_run, "STEP_COOLDOWN_S", 0.0):
            pace, notes = {}, []
            score_run.pool_run([(lambda: ({}, calls))] + [(lambda: ({}, []))] * 40, 32, None, lambda r, j: 0.0, pace=pace, notice=notes.append)
        self.assertEqual(pace["http_429"], 3)
        self.assertEqual((pace["steps"][0]["from"], pace["steps"][0]["to"]), (32, 24))
        self.assertEqual(len(notes), len(pace["steps"]))

    def test_without_a_live_tally_a_few_429_among_many_calls_do_not_step_the_pool_down(self):
        calls = [{"errors": ["HTTP 429 (attempt 1)"]}] * 3 + [{"errors": []}] * 197                 # 3 in 200: 1.5 %, under the 3 %
        with mock.patch.object(score_run, "STEP_COOLDOWN_S", 0.0):
            pace, notes = {}, []
            score_run.pool_run([(lambda: ({}, calls))] + [(lambda: ({}, []))] * 40, 32, None, lambda r, j: 0.0, pace=pace, notice=notes.append)
        self.assertEqual((pace["http_429"], pace["steps"], notes), (3, [], []))

    def test_at_16_workers_or_fewer_a_429_is_counted_but_there_is_no_lower_level(self):
        calls = [{"errors": ["HTTP 429 (attempt 1)"]}] * 5
        with mock.patch.object(score_run, "STEP_COOLDOWN_S", 0.0):
            pace, notes = {}, []
            score_run.pool_run([(lambda: ({}, calls))] * 10, 16, None, lambda r, j: 0.0, pace=pace, notice=notes.append)
        self.assertEqual((pace["workers_now"], pace["http_429"], pace["steps"], notes), (16, 50, [], []))
        self.assertNotIn("fell_back_after_units", pace)

    def test_the_spend_cap_still_stops_new_work_at_32(self):
        started = []
        def task(i):
            started.append(i)
            return {"i": i}, []
        spent, stopped = score_run.pool_run([(lambda i=i: task(i)) for i in range(400)], 32, 40.0, lambda row, jr: 1.0)
        self.assertTrue(stopped)
        self.assertLessEqual(len(started), 40 + 2 * 32)                       # at most the answers in flight when the cap was reached


class CalibrationCellTests(Case):
    """D82: a calibration cell (the judge model answering) is scored like any cell but never ranked; the stored run says so."""
    CAL = "calibration:deepinfra:synthetic-judge-model:high"

    def relabelled_run(self, flag=False):
        run, q, w = self.make_run(reps=2)
        rows = self.lines(run / "answers.jsonl")
        for r in rows:
            if r["cell_id"].endswith("gpt-6.2-sol:low"):
                r["cell_id"] = self.CAL
                if flag:
                    r["settings"]["calibration"] = True
        (run / "answers.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        return run, q, w

    def test_the_calibration_arm_is_scored_marked_and_left_out_of_every_rank(self):
        run, q, w = self.relabelled_run()
        rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "4"])
        self.assertEqual((rc, err), (0, ""), out)
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))["summary"]
        self.assertEqual(res["calibration_cells"], [self.CAL])
        self.assertTrue(res["cells"][self.CAL]["calibration"])
        self.assertIsNotNone(res["cells"][self.CAL]["test1"]["index"])                                                 # scored like any cell
        for k in ("test1", "test2", "graded", "without_pass_fail"):
            self.assertNotIn(self.CAL, res["ranks"][k])
        self.assertEqual(res["ranks"]["test1"], {"models:anthropic:claude-sonnet-5-5:low": 1})
        self.assertIn(self.CAL + " [calibration]", out)                                                                # the printed table says so

    def test_a_run_of_a_calibration_cell_alone_has_no_order_to_compare_and_says_so(self):                         # the calibration run is one cell
        run, q, w = self.make_run(reps=1, cells="gpt-6.2-sol:low")
        rows = self.lines(run / "answers.jsonl")
        for r in rows:
            r["cell_id"] = self.CAL
        (run / "answers.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "4"])
        self.assertEqual((rc, err), (0, ""), out)
        self.assertIn("no ranked cell in this run (calibration cell(s) only), so there is no order to compare", out)
        self.assertNotIn("NOT the same in all four views", out)
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))["summary"]
        self.assertEqual((res["calibration_cells"], res["ranks"]["test1"]), ([self.CAL], {}))

    def test_a_record_flag_alone_marks_the_cell_for_a_stored_run(self):
        run, q, w = self.make_run(reps=1)
        rows = self.lines(run / "answers.jsonl")
        for r in rows:
            if r["cell_id"].endswith("gpt-6.2-sol:low"):
                r["settings"]["calibration"] = True                                                                    # no calibration arm in the id: the flag says it
        (run / "answers.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "4"])
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))["summary"]
        self.assertEqual(res["calibration_cells"], ["models:openai:gpt-6.2-sol:low"])
        self.assertEqual(list(res["ranks"]["test1"]), ["models:anthropic:claude-sonnet-5-5:low"])

    def test_a_run_without_a_calibration_cell_is_ranked_as_before(self):
        run, q, w = self.make_run(reps=1)
        quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "4"])
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))["summary"]
        self.assertEqual((res["calibration_cells"], len(res["ranks"]["test1"])), ([], 2))


class MainTests(Case):
    def test_source_ids_that_do_not_fit_their_sources_are_warned_about_and_listed(self):
        """Audit 21 Dec 2026: the fallback to positions 1..n stays, but it is no longer silent."""
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "2"])
        self.assertEqual(rc, 0, err)
        self.assertNotIn("WARNING", out)
        self.assertEqual(json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))["source_id_problems"], {})
        shutil.rmtree(run / "scoring", ignore_errors=True)
        rows = self.lines(run / "answers.jsonl")
        victim = rows[0]
        victim.setdefault("settings", {})["source_ids_in_order"] = ["a"] * (len(victim.get("sources") or []) + 1)
        (run / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "2"])
        self.assertEqual(rc, 0, err)
        self.assertIn("WARNING: 1 answer(s) have source ids that do not fit their sources", out)
        problems = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))["source_id_problems"]
        self.assertEqual(list(problems), [victim["trace_id"]])
        self.assertIn("positions 1..n are used instead", problems[victim["trace_id"]])

    def test_an_unknown_question_class_stops_the_score_stage_before_any_judge_call(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        q.write_text(json.dumps({"id": "sample-q1", "text": MARKER, "class": "practical"}) + "\n" +
                     json.dumps({"id": "sample-q2", "text": "Synthetic sample question 2.", "class": "trap"}) + "\n", encoding="utf-8")
        rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "2"])
        self.assertEqual(rc, 2)
        self.assertIn("STOPPED:", err)
        self.assertIn("sample-q1", err)
        self.assertFalse((run / "scoring" / "judge.jsonl").exists())

    def test_a_dry_run_scores_every_answer_and_writes_the_files_and_the_summary(self):
        run, q, w = self.make_run()
        rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "4"])
        self.assertEqual((rc, err), (0, ""), out)
        sc = run / "scoring"
        self.assertEqual(len(self.lines(sc / "scores.jsonl")), 12)
        self.assertEqual(len(self.lines(sc / "consistency.jsonl")), 4)                                   # 2 questions x 2 cells
        self.assertTrue(all(r["status"] in ("scored", "unscorable") for r in self.lines(sc / "consistency.jsonl")))
        judge_rows = self.lines(sc / "judge.jsonl")
        self.assertGreater(len(judge_rows), 12 * 10)
        res = json.loads((sc / "results.json").read_text(encoding="utf-8"))
        self.assertEqual(set(res["summary"]["cells"]), {"models:anthropic:claude-sonnet-5-5:low", "models:openai:gpt-6.2-sol:low"})
        self.assertEqual(res["summary"]["rules_in_prompt"], ["paraphrase_only", "reading_line"])
        self.assertEqual(res["summary"]["references_available"], [])
        self.assertEqual(res["stats"]["answers_scored"], 12)
        self.assertEqual(res["stats"]["judge_calls"], len(judge_rows))
        self.assertEqual(res["mode"], "dry")
        for text in (json.dumps(res), out):
            self.assertNotIn(MARKER, text)
        self.assertEqual(sorted({r["pass_no"] for r in judge_rows}), [1, 2, 3])                           # D51: three passes on everything
        self.assertEqual({r["order"] for r in judge_rows}, {"forward", "reversed", "shuffled"})
        self.assertTrue(all("graded_scores" in r and "flags" in r for r in self.lines(sc / "scores.jsonl")))
        cell = next(iter(res["summary"]["cells"].values()))
        self.assertEqual(sorted(cell["views"]), ["graded", "without_pass_fail"])                          # D51: the comparison views are in the results file
        self.assertIn("view_order", res["summary"])
        self.assertIn("four views", out)
        self.assertIn("marks per cell", out)
        self.assertIn("judge host:", out)
        self.assertNotIn("winner", out.lower())
        self.assertEqual(set(res["stats"]["flags_by_cell"]), set(res["summary"]["cells"]))
        for r in self.lines(sc / "scores.jsonl"):
            self.assertEqual(r["qtype"], "AP" if r["question_id"] == "sample-q1" else "TRAP")

    def test_no_source_text_reaches_the_judge_unless_the_switch_is_on_d40(self):
        run, q, w = self.make_run(reps=1, cells="oracle:classic-full")
        for flag, expected in (([], "unscorable"), (["--source-texts"], "scored")):
            out = self.d / ("out" + str(len(flag)))
            rc, text, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--out", str(out), *flag])
            self.assertEqual(rc, 0, err)
            rows = self.lines(out / "scores.jsonl")
            for r in rows:
                for param in ("QN-S2a", "QN-S2b", "QN-S5", "QL-B3"):
                    self.assertEqual(r["recipe_status"][param], expected, (flag, param))
            sent = "\n".join(f.read_text(encoding="utf-8") for f in sorted((out / "raw").glob("*.request.json")))          # what the judge was really sent
            self.assertTrue(sent)
            self.assertEqual("Synthetic passage one" in sent, bool(flag))

    def test_st_s6_is_attached_to_every_repetition_but_counted_once_in_the_parameter_table(self):
        run, q, w = self.make_run()
        quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w)])
        sc = run / "scoring"
        cons = {(r["cell"], r["question_id"]): r for r in self.lines(sc / "consistency.jsonl")}
        scored = [k for k, r in cons.items() if r["status"] == "scored"]
        self.assertTrue(scored, cons)
        rows = score_run.build_rows(self.lines(sc / "scores.jsonl"), list(cons.values()))
        k = scored[0]
        reps = [r for r in rows if (r["cell"], r["question_id"]) == k]
        self.assertEqual(len(reps), 3)
        self.assertEqual({r["scores"]["ST-S6"] for r in reps}, {cons[k]["score"]})
        res = json.loads((sc / "results.json").read_text(encoding="utf-8"))["summary"]
        self.assertEqual(res["cells"][k[0]]["parameters"]["ST-S6"]["scored"], sum(1 for kk in scored if kk[0] == k[0]))   # once per question, not per repetition

    def test_a_rerun_scores_nothing_again_and_a_failed_recipe_is_tried_again(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        base = ["--answers", str(run), "--questions", str(q), "--weights", str(w)]
        quiet(base)
        sc = run / "scoring"
        read = lambda: tuple((sc / n).read_text(encoding="utf-8") for n in ("scores.jsonl", "judge.jsonl", "consistency.jsonl"))   # noqa: E731
        before = read()
        rc, out, _ = quiet(base)
        self.assertEqual(rc, 0)
        self.assertIn("0 answer(s) to score (2 already done)", out)
        self.assertEqual(read(), before)                                                                     # not a line of any file again
        rows = self.lines(sc / "scores.jsonl")
        rows[0]["recipe_status"]["ST-S1"] = "failed"
        (sc / "scores.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        rc, out, _ = quiet(base)
        self.assertIn("1 answer(s) to score (1 already done)", out)
        self.assertEqual(len(self.lines(sc / "scores.jsonl")), 3)                                           # the new line is appended; the last line of an answer wins

    def test_only_answers_with_status_ok_are_scored_and_the_rest_are_listed(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        rows = self.lines(run / "answers.jsonl")
        rows[0]["status"] = "truncated"
        (run / "answers.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        rc, out, _ = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w)])
        self.assertEqual(rc, 0)
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual((res["skipped_by_status"], res["stats"]["answers_scored"]), ({"truncated": 1}, 1))

    def test_an_answer_cut_off_even_after_its_re_ask_is_scored_on_its_partial_text_and_counted_per_cell(self):         # D56
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        rows = self.lines(run / "answers.jsonl")
        cut = dict(rows[0], status="truncated", asks=1)
        again = dict(rows[0], status="truncated", asks=2)
        (run / "answers.jsonl").write_text("\n".join(json.dumps(r) for r in [cut, again] + rows[1:]) + "\n", encoding="utf-8")
        rc, out, _ = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w)])
        self.assertEqual(rc, 0)
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual((res["skipped_by_status"], res["stats"]["answers_scored"]), ({}, 2))
        cell = rows[0]["cell_id"]
        self.assertEqual(res["stats"]["answers_cut_off_by_cell"], {cell: {"answers_scored": 2, "cut_off": 1}})
        scored = {r["trace_id"]: r for r in self.lines(run / "scoring" / "scores.jsonl")}
        self.assertTrue(scored[rows[0]["trace_id"]]["answer_cut_off"])
        self.assertNotIn("answer_cut_off", scored[rows[1]["trace_id"]])
        self.assertIn("cut off at the output cap even after their one re-ask", out)
        self.assertIn("scores may be lower than complete answers would earn", out)

    def test_a_cut_off_answer_whose_re_ask_has_not_happened_is_listed_not_scored(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        rows = self.lines(run / "answers.jsonl")
        rows[0]["status"] = "truncated"
        rows[0]["asks"] = 1
        (run / "answers.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w)])
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual((res["skipped_by_status"], res["stats"]["answers_scored"], res["stats"]["answers_cut_off_by_cell"]), ({"truncated": 1}, 1, {}))

    def test_the_cap_stops_the_run_and_the_same_command_finishes_it(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low,sonnet-5-5:high,opus-5-5:low")
        base = ["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "1"]
        rc, out, _ = quiet(base + ["--max-cost", "0.0001"])
        self.assertEqual(rc, 1)
        self.assertIn("STOPPED at the spend cap", out)
        sc = run / "scoring"
        partial = len(self.lines(sc / "scores.jsonl"))
        self.assertLess(partial, 6)
        self.assertTrue(json.loads((sc / "results.json").read_text(encoding="utf-8"))["stopped_by_cap"])
        rc, out, _ = quiet(base)
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.lines(sc / "scores.jsonl")), 6)

    def test_limit_scores_a_trial_and_no_weights_means_no_index(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        rc, out, _ = quiet(["--answers", str(run), "--questions", str(q), "--limit", "1"])
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.lines(run / "scoring" / "scores.jsonl")), 1)
        self.assertIn("no index computed", out)
        self.assertEqual(json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))["summary"], {})

    def test_a_dry_run_at_32_workers_records_what_the_pool_did_in_the_results_and_the_summary(self):          # D57
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "32"])
        self.assertEqual((rc, err), (0, ""), out)
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))
        pace = res["stats"]["workers_this_call"]
        self.assertEqual((pace["asked"], pace["at_end"], pace["http_429"], pace["fell_back_after_units"]), (32, 32, 0, None))
        self.assertEqual(pace["steps"], [])
        self.assertGreaterEqual(pace["answers_judged_this_call"], 1)
        self.assertIn("judge workers this call: 32, no HTTP 429 seen by the pool", out)
        self.assertEqual(res["stats"]["judge_host"]["http_429"], 0)

    def test_the_answers_pool_and_the_consistency_pool_of_one_call_share_one_pace(self):           # D57: a drop to 16 in the first pool must hold in the second
        run, q, w = self.make_run(reps=2, cells="sonnet-5-5:low")
        paces = []
        real = score_run.pool_run
        def spy(*a, **kw):
            paces.append(kw.get("pace"))
            return real(*a, **kw)
        with mock.patch.object(score_run, "pool_run", side_effect=spy):
            rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "32"])
        self.assertEqual((rc, err), (0, ""), out)
        self.assertEqual(len(paces), 2)                                                          # the answers, then the (question, cell) groups
        self.assertIsNotNone(paces[0])
        self.assertIs(paces[0], paces[1])

    def test_the_judge_is_built_on_a_watched_client_and_both_pools_share_its_tally(self):          # D107
        run, q, w = self.make_run(reps=2, cells="sonnet-5-5:low")
        pulses = []
        real = score_run.pool_run
        def spy(*a, **kw):
            pulses.append(kw.get("pulse"))
            return real(*a, **kw)
        with mock.patch.object(score_run, "pool_run", side_effect=spy):
            rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "32"])
        self.assertEqual((rc, err), (0, ""), out)
        self.assertEqual(len(pulses), 2)
        self.assertIsInstance(pulses[0], score_run.HostPulse)
        self.assertIs(pulses[0], pulses[1])
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual(pulses[0].window(3600), (res["stats"]["judge_calls"], 0))                 # every judge call went through the client the pool watches (the fake host answers every one)

    def test_the_steps_the_pool_made_reach_the_results_and_the_summary(self):                    # D107
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        real = score_run.pool_run
        def spy(*a, **kw):
            out = real(*a, **kw)
            pace = kw["pace"]
            if not pace["steps"]:
                pace["steps"].append({"after_units": 1, "at_min": 3.5, "from": 32, "to": 24, "why": "test"})
                pace["workers_now"] = 24
            return out
        with mock.patch.object(score_run, "pool_run", side_effect=spy):
            rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "32"])
        self.assertEqual((rc, err), (0, ""), out)
        pace = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))["stats"]["workers_this_call"]
        self.assertEqual(pace["steps"], [{"after_units": 1, "at_min": 3.5, "from": 32, "to": 24, "why": "test"}])
        self.assertEqual((pace["asked"], pace["at_end"]), (32, 24))
        self.assertIn("judge workers this call: asked 32, down to 24 after 1 answers; 24 at the end; 0 HTTP 429 seen in all", out)

    def test_the_workers_line_says_what_the_pool_did(self):
        steps = [{"after_units": 11, "at_min": 40.0, "from": 32, "to": 24, "why": "x"}, {"after_units": 20, "at_min": 50.0, "from": 24, "to": 16, "why": "x"},
                 {"after_units": 31, "at_min": 70.0, "from": 16, "to": 24, "why": "x"}]
        self.assertEqual(score_run.workers_line({"asked": 32, "at_end": 24, "http_429": 41, "fell_back_after_units": 11, "steps": steps}),
                         "asked 32, down to 24 after 11 answers, down to 16 after 20 answers, back up to 24 after 31 answers; 24 at the end; 41 HTTP 429 seen in all")
        self.assertEqual(score_run.workers_line({"asked": 32, "at_end": 32, "http_429": 0, "fell_back_after_units": None, "steps": []}), "32, no HTTP 429 seen by the pool")
        self.assertEqual(score_run.workers_line({"asked": 32, "at_end": 32, "http_429": 4, "fell_back_after_units": None, "steps": []}), "32, 4 HTTP 429 seen (not enough of them to step down)")
        self.assertEqual(score_run.workers_line({"asked": 16, "at_end": 16, "http_429": 2, "fell_back_after_units": None, "steps": []}), "16, 2 HTTP 429 seen (no lower level to drop to)")

    def test_the_workers_line_still_reads_a_record_made_before_the_ladder(self):                 # the mock's results.json has no steps
        self.assertEqual(score_run.workers_line({"asked": 32, "at_end": 16, "http_429": 3, "fell_back_after_units": 11}),
                         "asked 32, dropped to 16 after the first HTTP 429 (11 answers and groups done by then); 3 HTTP 429 seen in all")
        self.assertEqual(score_run.workers_line({"asked": 32, "at_end": 32, "http_429": 0, "fell_back_after_units": None}), "32, no HTTP 429 seen by the pool")

    def test_stops_and_refusals(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        base = ["--answers", str(run), "--questions", str(q), "--weights", str(w)]
        with mock.patch.object(score_run.judge_mod, "api_key_from_env", side_effect=AssertionError("the key must not be read without --confirm-spend")):
            self.assertEqual(quiet(base + ["--live"])[0], 2)                                                 # no --confirm-spend
        self.assertEqual(quiet(base + ["--workers", "0"])[0], 2)
        rc, _, err = quiet(base + ["--workers", "33"])
        self.assertEqual((rc, "1 to 32" in err), (2, True))                                                  # D57: the maximum is 32 now
        self.assertEqual(quiet(["--answers", str(self.d / "nowhere"), "--questions", str(q)])[0], 2)         # no answers
        q2 = self.d / "q2.jsonl"
        q2.write_text(json.dumps({"id": "other", "text": "x"}) + "\n", encoding="utf-8")
        rc, _, err = quiet(["--answers", str(run), "--questions", str(q2)])
        self.assertEqual(rc, 2)
        self.assertIn("which the questions file does not have", err)
        bad = self.d / "t.json"
        bad.write_text(json.dumps({"sample-q1": ["NOPE", None]}), encoding="utf-8")
        self.assertEqual(quiet(base + ["--types-file", str(bad)])[0], 2)                                     # a type the weights do not have

    def test_a_live_run_without_a_key_stops_before_any_call(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        with mock.patch.dict(os.environ, {}, clear=True):
            rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--live", "--confirm-spend"])
        self.assertEqual(rc, 2)
        self.assertIn("No DeepInfra key", err)
        self.assertFalse((run / "scoring" / "scores.jsonl").exists())

    def test_the_prompt_rules_and_references_reach_the_scorer(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--rules", "reading_line", "--references", "type_tag,persona_flags"])
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual((res["rules"], res["references"]), (["reading_line"], ["type_tag", "persona_flags"]))
        self.assertEqual(res["summary"]["rules_in_prompt"], ["reading_line"])


class RulesFromPromptTests(Case):
    """D101 (Lior, 22 Dec 2026): the prompt rules that count are read from the text of the shared prompt, so a prompt edit changes what is scored without a code change."""

    WITH_LINE = "Open with one line that starts \"We read this as:\".\nUse your own wording. Paraphrase; no quotation marks.\n"
    NOTE = "END WITH YOUR OWN NOTE\n- Write at most 80 words under it.\n"

    def test_the_rules_are_the_ones_the_prompt_states(self):
        both = score_run.rules_in_prompt(self.WITH_LINE + self.NOTE)
        self.assertEqual(both, ("reading_line", "paraphrase_only"))
        self.assertEqual(score_run.rules_in_prompt("Use your own wording. Paraphrase.\n" + self.NOTE), ("paraphrase_only",))
        self.assertEqual(score_run.rules_in_prompt("Plain English.\n" + self.NOTE), ())
        self.assertEqual(score_run.rules_in_prompt(""), ())
        self.assertEqual(score_run.rules_in_prompt("OPEN WITH WE READ THIS AS: x"), ("reading_line",))       # case does not matter

    def test_the_word_limit_of_the_models_own_note_is_not_an_answer_cap(self):
        self.assertNotIn("word_cap", score_run.rules_in_prompt("Plain.\n" + self.NOTE))
        self.assertIn("word_cap", score_run.rules_in_prompt("Keep the answer to at most 300 words.\n" + self.NOTE))
        self.assertIn("word_cap", score_run.rules_in_prompt("No more than 1,200 words.\n"))                  # no note section: the whole text counts

    def test_a_prompt_that_allows_quotes_does_not_state_the_paraphrase_rule(self):
        self.assertEqual(score_run.rules_in_prompt("Use quotation marks for exact wording."), ())

    def test_the_rules_come_from_the_command_line_then_the_prompt_then_the_old_pair(self):
        self.assertEqual(score_run.resolve_rules("reading_line, word_cap", self.WITH_LINE), (["reading_line", "word_cap"], "--rules"))
        self.assertEqual(score_run.resolve_rules("", self.WITH_LINE), ([], "--rules"))                      # an empty list is a choice: no rule counts
        rules, source = score_run.resolve_rules(None, "Paraphrase.")
        self.assertEqual((rules, source), (["paraphrase_only"], "the text of the shared prompt"))
        for nothing in (None, "", "   \n"):
            rules, source = score_run.resolve_rules(None, nothing)
            self.assertEqual(rules, list(score_run.DEFAULT_RULES))
            self.assertIn("default", source)

    def test_the_line_names_the_rules_and_the_parameters_that_leave_the_index(self):
        table = score_run.scoring.table_from_dict({"version": "t", "types": ["AP"], "params": [
            {"id": "ST-B1", "tab": "x", "weights": {"AP": 1}, "requires": ["reading_line"]}, {"id": "ST-B3", "tab": "x", "weights": {"AP": 1}, "requires": ["paraphrase_only"]},
            {"id": "ST-B6", "tab": "x", "weights": {"AP": 1}, "requires": ["word_cap"]}, {"id": "ST-B2", "tab": "x", "weights": {"AP": 1}}]}, "h")
        line = score_run.describe_rules(["paraphrase_only"], table)
        self.assertEqual(line, "rules counted: paraphrase_only / not counted (the prompt does not state them): reading_line, word_cap -> out of the index: ST-B1, ST-B6")
        self.assertEqual(score_run.describe_rules(["reading_line", "paraphrase_only", "word_cap"], table), "rules counted: paraphrase_only, reading_line, word_cap")
        self.assertIn("not counted", score_run.describe_rules([], None))                                     # no table: the three known rules, no parameter names

    def test_a_prompt_without_the_reading_line_takes_st_b1_out_of_the_weights_and_with_it_puts_it_back(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        table_dict = json.loads(w.read_text(encoding="utf-8"))
        for p in table_dict["params"]:
            p["requires"] = {"ST-B1": ["reading_line"], "ST-B3": ["paraphrase_only"], "ST-B6": ["word_cap"]}.get(p["id"], [])
        w.write_text(json.dumps(table_dict), encoding="utf-8")
        table = score_run.scoring.load_weights(w)
        for text, expected_b1 in ((self.WITH_LINE + self.NOTE, 2.0), ("Use your own wording. Paraphrase.\n" + self.NOTE, 0.0)):
            persona = self.d / "persona.txt"
            persona.write_text(text, encoding="utf-8")
            out_dir = self.d / ("scored-b1-weight-%s" % expected_b1)
            rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--system-file", str(persona), "--out", str(out_dir)])
            self.assertEqual(rc, 0, out + err)
            res = json.loads((out_dir / "results.json").read_text(encoding="utf-8"))
            self.assertEqual(res["rules_source"], "the text of the shared prompt")
            self.assertEqual(res["summary"]["rules_in_prompt"], sorted(res["rules"]))      # the summary lists them sorted
            self.assertIn("rules counted", out)
            self.assertEqual(score_run.scoring.question_weights(table, "AP", rules=res["rules"], test=2)["ST-B1"], expected_b1)
            self.assertEqual(score_run.scoring.question_weights(table, "AP", rules=res["rules"], test=2)["ST-B3"], 2.0)      # the paraphrase rule stays in both

    def test_the_rules_option_still_wins_over_the_prompt(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        persona = self.d / "persona.txt"
        persona.write_text("Paraphrase.\n", encoding="utf-8")
        quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--system-file", str(persona), "--rules", "reading_line"])
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual((res["rules"], res["rules_source"]), (["reading_line"], "--rules"))

    def test_without_a_prompt_file_the_old_pair_is_the_fallback_and_the_results_say_so(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w)])
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual(res["rules"], list(score_run.DEFAULT_RULES))
        self.assertIn("default", res["rules_source"])


class ReferenceWiringTests(Case):
    """--references-dir / --must-not-include: the frozen references are loaded, verified and used; nothing is used quietly when it does not fit."""

    def make_refs(self, run, q, persona_text="A synthetic persona text.", with_pool=True):
        persona = self.d / "persona.txt"
        persona.write_text(persona_text, encoding="utf-8")
        refs = self.d / "refs"
        common = ["--questions", str(q), "--out", str(refs), "--run-id", "r1"]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(refs_mod.main(["question-lists", *common]), 0)
            self.assertEqual(refs_mod.main(["persona-flags", *common, "--persona-file", str(persona)]), 0)
            if with_pool:
                self.assertEqual(refs_mod.main(["build-pool", *common, "--answers", str(run)]), 0)
        mni = self.d / "mni.json"
        mni.write_text(json.dumps({"sample-q2": ["a synthetic forbidden claim", "a second synthetic forbidden claim"]}), encoding="utf-8")
        return refs, persona, mni

    def argv(self, run, q, w, refs, persona, mni=None):
        a = ["--answers", str(run), "--questions", str(q), "--weights", str(w), "--system-file", str(persona), "--references-dir", str(refs)]
        return a + (["--must-not-include", str(mni)] if mni else [])

    def results(self, run):
        return json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))

    def test_the_frozen_references_are_loaded_the_kinds_come_from_the_files_and_the_hashes_are_recorded(self):
        run, q, w = self.make_run(reps=1)
        refs, persona, mni = self.make_refs(run, q)
        rc, out, err = quiet(self.argv(run, q, w, refs, persona, mni))
        self.assertEqual((rc, err), (0, ""), out)
        res = self.results(run)
        self.assertEqual(res["references"], ["type_tag", "pooled_points", "persona_flags", "must_not_include"])
        self.assertEqual(set(res["reference_hashes"]), {"sample-q1", "sample-q2"})
        self.assertEqual(set(res["reference_hashes"]["sample-q1"]), {"pooled_points", "persona_flags", "question_lists"})   # no must-not list for an answerable question
        self.assertIn("must_not_include", res["reference_hashes"]["sample-q2"])
        self.assertEqual(sorted(res["summary"]["references_available"]), sorted(res["references"]))
        self.assertNotIn(MARKER, json.dumps(res) + out)
        rows = self.lines(run / "scoring" / "scores.jsonl")
        by_q = {}
        for r in rows:
            by_q.setdefault(r["question_id"], []).append(r)
        for r in by_q["sample-q1"]:                                                        # answerable: key points and persona flags exist, so they are scored
            self.assertIsNotNone(r["scores"]["QN-S1"])
            self.assertIsNotNone(r["scores"]["QL-B5"])
        for r in by_q["sample-q2"]:                                                        # trap: the private must-not list exists, so QN-B3 is scored
            self.assertIsNotNone(r["scores"]["QN-B3"])
            self.assertNotIn("QN-B3", r["unscorable"])

    def test_without_the_directory_nothing_changes_and_no_hashes_are_written(self):
        run, q, w = self.make_run(reps=1)
        quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w)])
        res = self.results(run)
        self.assertEqual((res["references"], res["reference_hashes"]), ([], {}))

    def test_a_must_not_include_file_without_a_references_dir_is_refused(self):
        run, q, w = self.make_run(reps=1)
        refs, persona, mni = self.make_refs(run, q)
        rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--must-not-include", str(mni)])
        self.assertEqual(rc, 2)
        self.assertIn("--must-not-include needs --references-dir", err)
        self.assertFalse((run / "scoring" / "scores.jsonl").exists())

    def test_a_reference_made_for_another_wording_or_another_persona_stops_the_run_before_any_judge_call(self):
        run, q, w = self.make_run(reps=1)
        refs, persona, mni = self.make_refs(run, q)
        q2 = self.d / "q2.jsonl"
        q2.write_text(q.read_text(encoding="utf-8").replace("Synthetic sample question 2.", "A reworded second question."), encoding="utf-8")
        rc, out, err = quiet(self.argv(run, q2, w, refs, persona, mni))
        self.assertEqual(rc, 2)
        self.assertIn("another question or another wording", err)
        other = self.d / "other_persona.txt"
        other.write_text("A different persona text.", encoding="utf-8")
        rc, out, err = quiet(self.argv(run, q, w, refs, other, mni))
        self.assertEqual(rc, 2)
        self.assertIn("another persona text", err)
        self.assertFalse((run / "scoring" / "scores.jsonl").exists())

    def test_a_tampered_reference_file_stops_the_run(self):
        run, q, w = self.make_run(reps=1)
        refs, persona, mni = self.make_refs(run, q)
        target = next(refs.glob("pool_sample-q1.json"))
        target.write_text(target.read_text(encoding="utf-8").replace("Synthetic pooled point.", "A changed point."), encoding="utf-8")
        rc, out, err = quiet(self.argv(run, q, w, refs, persona, mni))
        self.assertEqual(rc, 2)
        self.assertIn("STOPPED", err)

    def test_a_kind_with_no_file_is_left_out_and_its_parameter_reads_unscorable_never_zero(self):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        refs, persona, mni = self.make_refs(run, q, with_pool=False)
        rc, out, err = quiet(self.argv(run, q, w, refs, persona))
        self.assertEqual((rc, err), (0, ""), out)
        res = self.results(run)
        self.assertEqual(res["references"], ["type_tag", "persona_flags"])
        self.assertNotIn("pooled_points", res["references"])
        rows = self.lines(run / "scoring" / "scores.jsonl")
        for r in (r for r in rows if r["question_id"] == "sample-q1"):
            self.assertIsNone(r["scores"].get("QN-S1"))                                    # a missing reference is never a zero
            self.assertIn("QN-S1", r["unscorable"])
            self.assertIsNotNone(r["scores"]["QL-B5"])



class JudgeModelOptionTests(Case):                                                                        # D86: --judge-model, a judge COMPARISON run
    PRO = "deepseek-ai/DeepSeek-V4-Pro-0813"

    def go(self, *extra):
        run, q, w = self.make_run(reps=1, cells="sonnet-5-5:low")
        rc, out, err = quiet(["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "2", *extra])
        return run, rc, out, err

    def test_the_default_is_the_pinned_judge_in_the_usual_folder(self):
        run, rc, out, _ = self.go()
        self.assertEqual(rc, 0)
        self.assertNotIn("JUDGE COMPARISON", out)
        setup = json.loads((run / "scoring" / "judge_setup.json").read_text(encoding="utf-8"))
        res = json.loads((run / "scoring" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual((setup["judge"]["model"], setup["judge_is_pinned"], setup["pinned_judge"]), (score_run.judge_mod.DEFAULT_MODEL, True, score_run.judge_mod.DEFAULT_MODEL))
        self.assertEqual(res["judge"], {"model": score_run.judge_mod.DEFAULT_MODEL, "pinned": True, "pinned_judge": score_run.judge_mod.DEFAULT_MODEL})
        self.assertEqual(res["run_id"], "r1")

    def test_another_judge_goes_to_its_own_folder_and_its_labels_name_it(self):
        run, rc, out, _ = self.go("--judge-model", self.PRO)
        self.assertEqual(rc, 0)
        self.assertFalse((run / "scoring").exists())                                                      # it can never mix with the pinned judge's scores
        folder = run / "scoring-deepseek-v4-pro-0813"
        setup = json.loads((folder / "judge_setup.json").read_text(encoding="utf-8"))
        res = json.loads((folder / "results.json").read_text(encoding="utf-8"))
        self.assertEqual((setup["judge"]["model"], setup["judge_is_pinned"]), (self.PRO, False))
        self.assertEqual((res["judge"]["model"], res["judge"]["pinned"]), (self.PRO, False))
        self.assertEqual((res["run_id"], setup["run_id"]), ("r1-judge-deepseek-v4-pro-0813",) * 2)       # the sheet's tab names come from this id
        self.assertIn("JUDGE COMPARISON: scoring with %s, not the pinned judge" % self.PRO, out)
        self.assertIn(str(folder), out)

    def test_an_explicit_run_id_and_out_folder_are_kept_as_given(self):
        run, rc, _, _ = self.go("--judge-model", self.PRO, "--run-id", "mine", "--out", str(self.d / "elsewhere"))
        self.assertEqual(rc, 0)
        res = json.loads((self.d / "elsewhere" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual((res["run_id"], res["judge"]["model"]), ("mine", self.PRO))
        self.assertFalse((run / "scoring-deepseek-v4-pro-0813").exists())

    def test_a_malformed_model_stops_the_run_and_a_live_comparison_needs_a_cap(self):
        run, rc, _, err = self.go("--judge-model", "not a model")
        self.assertEqual(rc, 2)
        self.assertIn("--judge-model", err)
        self.assertFalse((run / "scoring").exists())
        run, rc, _, err = self.go("--judge-model", self.PRO, "--live", "--confirm-spend")                  # refused before any call or key is read
        self.assertEqual(rc, 2)
        self.assertIn("explicit --max-cost", err)

    def test_the_pro_checkpoint_has_a_price_entry_so_its_cost_can_be_estimated(self):
        self.assertIn(self.PRO, score_run.judge_mod.PRICES)
        self.assertEqual(score_run.judge_slug(self.PRO), "deepseek-v4-pro-0813")
        self.assertEqual(score_run.judge_slug(score_run.judge_mod.DEFAULT_MODEL), "deepseek-v4.1-flash-1214")


class AskAgainTests(Case):
    """D107 follow-up (Lior, 22 Dec): a judge call the host never answered is asked ONCE more at the stage end; the rest of the answer is read back."""
    NO_REPLY = ["HTTP 429 (attempt 1)", "HTTP 429 (attempt 2)", "HTTP 429 (attempt 3)", "No usable reply from DeepInfra after 3 attempts."]

    def scored(self):
        run, q, w = self.make_run(reps=2, cells="sonnet-5-5:low")
        argv = ["--answers", str(run), "--questions", str(q), "--weights", str(w), "--workers", "2"]
        rc, out, _ = quiet(argv)
        self.assertEqual(rc, 0, out)
        return run / "scoring", argv

    def break_call(self, sc, pick, errors=None, **extra):
        """Rewrite judge.jsonl so the picked call looks as if the host never answered it. -> its key."""
        rows = self.lines(sc / "judge.jsonl")
        victim = [j for j in rows if pick(j)][0]
        victim.update(status="failed", verdicts=None, errors=list(self.NO_REPLY if errors is None else errors), attempts=3, **extra)
        (sc / "judge.jsonl").write_text("".join(json.dumps(j) + "\n" for j in rows), encoding="utf-8")
        return score_run.call_key(victim)

    def test_the_mark_this_code_looks_for_is_the_one_the_judge_writes(self):
        from benchmark.fakes import FakeDeepInfraServer
        from benchmark.judge import DeepInfraClient, Judge, JudgeConfig, KEYPOINT_SCHEMA
        with FakeDeepInfraServer(mode="always_500") as server:
            j = Judge(DeepInfraClient(server.key, server.url), JudgeConfig(), self.d / "raw", sleep=lambda s: None)
            rec = j.call(run_id="r", answer_trace_id="t", recipe="x", pass_no=1, system="s", user="u", schema=KEYPOINT_SCHEMA)
        self.assertTrue(score_run.wants_again(rec.to_json()))

    def test_only_a_call_the_host_never_answered_and_not_yet_asked_again_is_picked(self):
        base = {"answer_trace_id": "t1", "recipe": "QL-S1", "pass_no": 2, "status": "failed", "errors": list(self.NO_REPLY)}
        self.assertTrue(score_run.wants_again(base))
        self.assertFalse(score_run.wants_again({**base, "status": "ok"}))
        self.assertFalse(score_run.wants_again({**base, "status": "invalid"}))
        self.assertFalse(score_run.wants_again({**base, "asked_again": {"first_status": "failed"}}))                      # once only
        self.assertFalse(score_run.wants_again({**base, "errors": ["DeepInfra refused the key (HTTP 401): check that it is the right one and has credit."]}))
        rows = [base, {**base, "pass_no": 3}, {**base, "answer_trace_id": "t2", "status": "ok", "errors": []},
                {**base, "pass_no": 3, "status": "ok", "errors": [], "asked_again": {"first_status": "failed"}}]         # the later line of t1 pass 3 wins
        self.assertEqual(score_run.again_plan(rows), {"t1": [("t1", "QL-S1", 2)]})
        self.assertEqual(score_run.again_stats(rows), {"asked": 1, "ok": 1, "still_failed": 0, "not_asked_yet": 1, "not_ok_now": 1})

    def test_a_clean_stage_asks_nothing_again(self):
        sc, argv = self.scored()
        before = (sc / "judge.jsonl").read_text(encoding="utf-8"), (sc / "scores.jsonl").read_text(encoding="utf-8")
        rc, out, _ = quiet(argv)
        self.assertEqual(rc, 0)
        self.assertNotIn("asking again", out)
        self.assertEqual(before, ((sc / "judge.jsonl").read_text(encoding="utf-8"), (sc / "scores.jsonl").read_text(encoding="utf-8")))
        self.assertEqual(json.loads((sc / "results.json").read_text())["stats"]["judge_calls_asked_again"],
                         {"asked": 0, "ok": 0, "still_failed": 0, "not_asked_yet": 0, "not_ok_now": 0})

    def test_a_failed_pass_is_asked_once_more_on_the_next_run_and_only_that_call(self):
        sc, argv = self.scored()
        n_judge, n_scores = len(self.lines(sc / "judge.jsonl")), len(self.lines(sc / "scores.jsonl"))
        key = self.break_call(sc, lambda j: j["recipe"] == "QL-S1" and j["pass_no"] == 2)
        rc, out, _ = quiet(argv)
        self.assertEqual(rc, 0, out)
        self.assertIn("asking again, once: 1 judge call(s) the host never answered, in 1 answer(s) and 0 consistency group(s)", out)
        self.assertIn("failed judge calls asked once more at the stage end: 1 (1 came back ok, 0 failed again", out)
        rows = self.lines(sc / "judge.jsonl")
        self.assertEqual(len(rows), n_judge + 1)                                                  # ONE new call, nothing else was asked
        new = rows[-1]
        self.assertEqual((score_run.call_key(new), new["status"]), (key, "ok"))
        self.assertEqual(new["asked_again"]["first_status"], "failed")
        self.assertIn("No usable reply", " ".join(new["asked_again"]["first_errors"]))
        self.assertTrue(any(".again." in p for p in new["raw_paths"]))                            # the failed call's raw files are not overwritten
        scores = self.lines(sc / "scores.jsonl")
        self.assertEqual(len(scores), n_scores + 1)                                               # the answer's row is written again; the last line wins
        row = scores[-1]
        self.assertEqual((row["trace_id"], row["asked_again"]), (key[0], {"calls": 1, "ok": 1}))
        self.assertEqual(row["checks"]["calls_not_ok"], 0)
        self.assertEqual(len([v for v in row["pass_scores"]["QL-S1"] if v is not None]), 3)
        self.assertNotIn("two_pass", json.dumps(row["flags"].get("QL-S1") or {}))
        first = [r for r in scores[:-1] if r["trace_id"] == key[0]][0]
        same = [p for p in first["scores"] if p != "QL-S1"]
        self.assertEqual({p: first["scores"][p] for p in same}, {p: row["scores"][p] for p in same})       # every other parameter is read back, not judged again
        self.assertEqual(first["pass_scores"]["ST-S1"], row["pass_scores"]["ST-S1"])
        stats = json.loads((sc / "results.json").read_text())["stats"]
        self.assertEqual(stats["judge_calls_asked_again"], {"asked": 1, "ok": 1, "still_failed": 0, "not_asked_yet": 0, "not_ok_now": 0})
        self.assertEqual(stats["judge_calls"], n_judge + 1)
        rc, out, _ = quiet(argv)                                                                  # a third run: nothing left to ask
        self.assertNotIn("asking again", out)
        self.assertEqual(len(self.lines(sc / "judge.jsonl")), n_judge + 1)

    def test_a_call_that_was_already_asked_again_and_failed_again_is_never_asked_a_third_time(self):
        sc, argv = self.scored()
        n = len(self.lines(sc / "judge.jsonl"))
        self.break_call(sc, lambda j: j["recipe"] == "QL-S1" and j["pass_no"] == 3, asked_again={"first_status": "failed"})
        rc, out, _ = quiet(argv)
        self.assertNotIn("asking again", out)
        self.assertEqual(len(self.lines(sc / "judge.jsonl")), n)
        self.assertIn("0 still waiting for their re-ask; 1 call(s) not ok in the record that counts", out)
        self.assertEqual(json.loads((sc / "results.json").read_text())["stats"]["judge_calls_asked_again"],
                         {"asked": 1, "ok": 0, "still_failed": 1, "not_asked_yet": 0, "not_ok_now": 1})

    def test_a_refused_key_or_an_invalid_reply_is_not_asked_again(self):
        sc, argv = self.scored()
        n = len(self.lines(sc / "judge.jsonl"))
        self.break_call(sc, lambda j: j["recipe"] == "QL-S1" and j["pass_no"] == 1, errors=["DeepInfra refused the key (HTTP 401): check that it is the right one and has credit."])
        rc, out, _ = quiet(argv)
        self.assertNotIn("asking again", out)
        self.assertEqual(len(self.lines(sc / "judge.jsonl")), n)

    def test_a_failed_pass_of_the_consistency_group_is_asked_again_too(self):
        sc, argv = self.scored()
        n_cons = len(self.lines(sc / "consistency.jsonl"))
        key = self.break_call(sc, lambda j: j["recipe"] == "ST-S6" and j["pass_no"] == 2)
        rc, out, _ = quiet(argv)
        self.assertIn("in 0 answer(s) and 1 consistency group(s)", out)
        cons = self.lines(sc / "consistency.jsonl")
        self.assertEqual(len(cons), n_cons + 1)
        self.assertEqual(("%s|%s" % (cons[-1]["cell"], cons[-1]["question_id"]), cons[-1]["status"], cons[-1]["asked_again"]), (key[0], "scored", {"calls": 1, "ok": 1}))

    def test_a_stored_record_made_for_another_prompt_stops_the_recompute_and_the_earlier_row_stays(self):
        sc, argv = self.scored()
        n_scores = len(self.lines(sc / "scores.jsonl"))
        key = self.break_call(sc, lambda j: j["recipe"] == "QL-S1" and j["pass_no"] == 2)
        rows = self.lines(sc / "judge.jsonl")
        for j in rows:
            if j["answer_trace_id"] == key[0] and j["recipe"] == "ST-B5" and j["pass_no"] == 1:
                j["prompt_sha256"] = "0" * 64
        (sc / "judge.jsonl").write_text("".join(json.dumps(j) + "\n" for j in rows), encoding="utf-8")
        rc, out, _ = quiet(argv)
        self.assertEqual(rc, 0)
        self.assertIn("could not be computed again after the re-ask; their earlier rows stay", out)
        self.assertEqual(len(self.lines(sc / "scores.jsonl")), n_scores)                           # no error row is written over the good one
        self.assertEqual(json.loads((sc / "results.json").read_text())["stats"]["answers_with_error"], 0)

    def test_the_replay_judge_asks_only_the_failed_call_and_passes_everything_else_through(self):
        calls = []

        class Inner:
            config = "cfg"

            def call(self, **kw):
                calls.append(kw)
                return score_run.judge_mod.JudgeRecord(run_id="r", answer_trace_id=kw["answer_trace_id"], recipe=kw["recipe"], pass_no=kw["pass_no"], order="forward",
                                                       config_sha256="c", model_requested="m", started_at="t")
        h = score_run.judge_mod.sha256_text("s" + "\n\x00\n" + "u")
        ok = {"run_id": "r", "answer_trace_id": "t", "recipe": "A", "pass_no": 1, "order": "forward", "config_sha256": "c", "model_requested": "m", "started_at": "t0",
              "prompt_sha256": h, "status": "ok", "verdicts": {"items": []}, "a_field_of_a_later_version": 1}
        bad = {**ok, "pass_no": 2, "status": "failed", "verdicts": None, "errors": list(self.NO_REPLY), "attempts": 3}
        rj = score_run.ReplayJudge(Inner(), score_run.latest_calls([ok, bad]))
        kw = dict(run_id="r", answer_trace_id="t", recipe="A", system="s", user="u", schema={})
        first = rj.call(pass_no=1, **kw)
        self.assertEqual((first.status, first.verdicts, first.started_at, calls), ("ok", {"items": []}, "t0", []))
        second = rj.call(pass_no=2, **kw)
        self.assertEqual((len(calls), calls[0]["suffix"], second.asked_again["first_attempts"], len(rj.asked)), (1, ".again", 3, 1))
        self.assertEqual(rj.config, "cfg")
        with self.assertRaises(score_run.ReplayMismatch):
            rj.call(pass_no=3, **kw)
        spent = {**bad, "pass_no": 3, "asked_again": {"first_status": "failed"}}                # it had its one re-ask and failed again: read back, never asked
        refused = {**bad, "pass_no": 4, "errors": ["DeepInfra refused the key (HTTP 401)."]}
        rj2 = score_run.ReplayJudge(Inner(), score_run.latest_calls([ok, spent, refused]))
        self.assertEqual((rj2.call(pass_no=3, **kw).status, rj2.call(pass_no=4, **kw).status, len(calls), rj2.asked), ("failed", "failed", 1, []))
        with self.assertRaises(score_run.ReplayMismatch):
            rj.call(pass_no=1, **{**kw, "user": "another prompt"})

    def test_the_cost_of_the_re_ask_pool_is_the_new_calls_only(self):
        probs = []
        handle = score_run.again_writer(self.d / "s.jsonl", self.d / "j.jsonl", probs)
        self.assertEqual(handle({"trace_id": "t", "judge_cost_usd": 9.0}, [{"cost_usd": 0.002, "first_attempt": {"cost_usd": 0.001}}]), 0.003)
        self.assertEqual(handle({"trace_id": "t", "error": "ReplayMismatch: x"}, [{"cost_usd": 0.004}]), 0.004)       # paid for, so recorded; the row is not written
        self.assertEqual(handle({"trace_id": "u"}, []), 0.0)                                                         # nothing was asked: nothing is written
        self.assertEqual((len(self.lines(self.d / "s.jsonl")), len(self.lines(self.d / "j.jsonl")), probs), (1, 2, ["ReplayMismatch: x"]))


if __name__ == "__main__":
    unittest.main()
