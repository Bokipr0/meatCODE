# Last updated: 2026-12-21 23:26 UTC · Claude (Sonnet 5.5, A/B-feedback session) for Lior · scoring-code audit: AuditBoundaryTests (14), duplicate-id test updated · earlier 2026-12-21 22:00 UTC · Claude (Sonnet 5.5, advisory 2) · D83 SharedQuoteMarkTests (102 tests) · earlier 2026-12-21 18:12 UTC · Claude (Sonnet 5.5, advisory) · D80: tests of the QN-S4 code recipe, counts 22 and 23 · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: counts re-checked (84 tests) · earlier 2026-12-20 17:05 UTC · Claude (Sonnet 5.5, advisory 2) · D51: tests of three passes, the shared prefix, graded values, flags and agreement · earlier 2026-12-20 11:42 UTC · Claude (Sonnet 5.5, references agent) · NEW: tests (strengthened after a 117-mutation check) of the 7 recipes that read a frozen reference (QN-S1, QN-B5, QL-B5, ST-S5, QL-B1, QL-B4, QN-B3), the frozen parts of QL-S2, `include_references`, unscorable-not-0, the list command; the 39 earlier tests are unchanged · earlier 2026-12-20 00:02 UTC · Claude (Sonnet 5.5, advisory) · NEW: tests for benchmark/recipes.py (the 22 reference-free scoring recipes: text helpers, code checks, the arithmetic of every shape, applicability, the two passes, the judge's note, no gate, ST-S6) on a stub judge and the scripted fake judge server; synthetic text only
"""Run:  /usr/local/bin/python3 benchmark/tests/test_recipes.py   (from anywhere)"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import recipes as R
from benchmark.fakes import FakeDeepInfraServer
from benchmark.judge import DeepInfraClient, Judge, JudgeConfig, JudgeRecord
from benchmark.scoring import summarise, table_from_dict

ANSWER = ("We read this as: what drives roasted-meat aroma in a plant-based product.\n\n"
          "Short answer: sulfur compounds and pyrazines drive it [1]. Heat and precursors matter [2].\n\n"
          "## Detail\nThiols form from cysteine and ribose [1]. Evidence is mostly from model systems, so treat it as suggestive [2]. "
          "The sources disagree on the role of lipids [1, 2].")
QUESTION = "What drives roasted-meat aroma in a plant-based product?"
SOURCES = (R.SourceView("1", "https://example.org/a", "Thiols in roasted meat flavour"),
           R.SourceView("2", "https://example.org/b", "Maillard routes to pyrazines"))


def inputs(**kw):
    base = dict(question=QUESTION, answer=ANSWER, qtype="AP", sources=SOURCES, trace_id="t1")
    base.update(kw)
    return R.AnswerInputs(**base)


def items(*pairs, note="a short note"):
    return {"items": [{"id": i, "text": "u", "verdict": v, "quote": "q"} for i, v in pairs], "note": note}


class StubJudge:
    """Returns scripted verdicts per (recipe, pass); a missing entry is a failed call. Records every call."""
    def __init__(self, script):
        self.script, self.calls = script, []

    def call(self, **kw):
        self.calls.append(kw)
        value = self.script.get((kw["recipe"], kw["pass_no"]), self.script.get(kw["recipe"]))
        rec = JudgeRecord(run_id=kw["run_id"], answer_trace_id=kw["answer_trace_id"], recipe=kw["recipe"], pass_no=kw["pass_no"],
                          order=kw.get("order", "forward"), config_sha256="c" * 8, model_requested="m", started_at="t")
        if value is None:
            rec.status, rec.errors = "failed", ["scripted failure"]
        else:
            rec.verdicts = value(kw) if callable(value) else value
        return rec


def run(param, inp, script):
    judge = StubJudge(script)
    return R.run_recipe(judge, R.RECIPES[param], inp, "run"), judge


class TextHelperTests(unittest.TestCase):
    def test_sentences_strip_headings_and_list_markers(self):
        got = R.sentences("## Title\nFirst one. Second one!\n- A bullet point here.\n1. Numbered item.\n|---|---|")
        self.assertEqual(got, ["First one.", "Second one!", "A bullet point here.", "Numbered item."])

    def test_the_first_section_skips_the_reading_line_and_headings(self):
        self.assertEqual(R.first_section(ANSWER), "Short answer: sulfur compounds and pyrazines drive it [1]. Heat and precursors matter [2].")
        self.assertEqual(R.first_section("## Heading\n\nThe real start."), "The real start.")
        self.assertEqual(R.first_section("We read this as: x.\nSame paragraph continues here.\n\nSecond."), "Same paragraph continues here.")
        self.assertEqual(R.first_section(""), "")

    def test_citation_markers(self):
        got = R.citations_in("A [1]. B [2, 3]. C [text](https://Example.org/p/). D https://example.org/q. Not a cite [x].")
        self.assertEqual(got, ["1", "2", "3", "url:example.org/p", "url:example.org/q"])

    def test_quotes_and_copied_runs(self):
        self.assertEqual(R.quoted_spans('He said "meaty" and “the quick brown fox jumps” over.'), ["the quick brown fox jumps"])
        self.assertEqual(R.longest_shared_run("the quick brown fox jumps over", "A quick brown fox jumps high"), 4)
        self.assertEqual(R.longest_shared_run("", "x"), 0)


class CodeRecipeTests(unittest.TestCase):
    def test_the_reading_line(self):
        self.assertEqual(R.code_reading_line(inputs()).score, 100.0)
        self.assertEqual(R.code_reading_line(inputs(answer="**We read this as:** x.\n\nMore.")).score, 100.0)
        self.assertEqual(R.code_reading_line(inputs(answer="Short answer first.\n\nWe read this as: x.")).score, 0.0)

    def test_paraphrase_only(self):
        self.assertEqual(R.code_paraphrase(inputs()).score, 100.0)
        quoted = R.code_paraphrase(inputs(answer='The paper says "thiols dominate the roasted note here" clearly.'))
        self.assertEqual(quoted.score, 0.0)
        src = R.SourceView("1", text="thiols dominate the roasted note in every sample we measured under all the conditions tested here")
        copied = R.code_paraphrase(inputs(answer="Thiols dominate the roasted note in every sample we measured under all the conditions tested.", sources=(src,)))
        self.assertEqual(copied.score, 0.0)
        self.assertIn("longest run shared", copied.reason)
        self.assertIn("overlap not checked", R.code_paraphrase(inputs()).reason)

    def test_citation_format_resolves_ids_and_links(self):
        self.assertEqual(R.code_citation_format(inputs()).score, 100.0)
        self.assertEqual(R.code_citation_format(inputs(answer="Claim [1]. Other [7].")).score, 0.0)
        link = inputs(answer="Claim [t](https://www.example.org/a/).", sources=(R.SourceView("x", "https://example.org/a"),))
        self.assertEqual(R.code_citation_format(link).score, 100.0)
        self.assertEqual(R.code_citation_format(inputs(answer="Claim [t](https://other.example/zz).")).score, 0.0)
        self.assertEqual(R.code_citation_format(inputs(answer="A claim with no citation at all.")).score, 0.0)
        self.assertEqual(R.code_citation_format(inputs(answer="Not covered here.", qtype="TRAP", sources=())).score, 100.0)

    def test_code_recipes_never_call_the_judge(self):
        judge = StubJudge({})
        for p in ("ST-B1", "ST-B3", "ST-B4", "QN-S4"):
            self.assertEqual(R.run_recipe(judge, R.RECIPES[p], inputs(), "run").status, "scored")
        self.assertEqual(judge.calls, [])


class ArithmeticTests(unittest.TestCase):
    def test_count_is_yes_one_partly_half_no_zero(self):
        res, _ = run("QL-S1", inputs(), {"QL-S1": items(("c1", "yes"), ("c2", "partly"), ("c3", "no"), ("c4", "yes"))})
        self.assertEqual((res.status, res.score, res.units), ("scored", 62.5, 4))

    def test_the_ok_passes_are_averaged_and_the_flips_are_marked_not_changed(self):          # D51: three passes
        res, judge = run("QL-S1", inputs(), {("QL-S1", 1): items(("c1", "yes")), ("QL-S1", 2): items(("c1", "no")), ("QL-S1", 3): items(("c1", "yes"))})
        self.assertAlmostEqual(res.score, 200.0 / 3, places=6)
        self.assertEqual(res.pass_scores, [100.0, 0.0, 100.0])
        self.assertEqual([c["pass_no"] for c in judge.calls], [1, 2, 3])
        self.assertEqual((res.agreement["passes"], res.agreement["majority"], res.agreement["all_agree"], res.agreement["found"]), (3, 1, 0, True))
        self.assertEqual(res.flags, {"flipped_between_passes": 1, "passes_far_apart": 100.0})
        self.assertNotIn("single_pass", res.flags)

    def test_a_score_from_fewer_than_three_ok_passes_is_the_mean_of_those_and_is_marked(self):
        res, _ = run("QL-S1", inputs(), {("QL-S1", 1): items(("c1", "yes")), ("QL-S1", 2): items(("c1", "no")), ("QL-S1", 3): None})
        self.assertEqual((res.status, res.score, res.pass_scores), ("scored", 50.0, [100.0, 0.0]))
        self.assertTrue(res.flags["two_pass"])
        self.assertNotIn("single_pass", res.flags)
        res, _ = run("QL-S1", inputs(), {("QL-S1", 1): None, ("QL-S1", 2): items(("c1", "no")), ("QL-S1", 3): None})
        self.assertEqual((res.status, res.score, res.pass_scores), ("scored", 0.0, [0.0]))
        self.assertTrue(res.flags["single_pass"])
        self.assertIsNone(res.agreement)
        res, _ = run("QL-S1", inputs(), {"QL-S1": items(("c1", "yes"))})
        self.assertEqual(res.flags, {})                                                      # three ok passes that agree: no mark at all
        res, _ = run("QL-S1", inputs(), {})
        self.assertEqual((res.status, res.score), ("failed", None))
        self.assertEqual(res.reason, "no usable judge reply in any of the 3 passes")

    def test_a_repeated_id_counts_once(self):
        res, _ = run("QL-S1", inputs(), {"QL-S1": items(("c1", "yes"), ("c1", "no"), ("c2", "no"))})
        self.assertEqual((res.score, res.units), (50.0, 2))

    def test_no_unit_follows_the_rule_of_the_recipe(self):
        res, _ = run("QL-S1", inputs(), {"QL-S1": items()})
        self.assertEqual((res.status, res.score), ("na", None))                 # no claim to judge: N/A
        res, _ = run("QL-S4", inputs(), {"QL-S4": items()})
        self.assertEqual((res.status, res.score), ("scored", 0.0))              # names no gap or conflict: 0 (the AP questions ask for them)

    def test_passfail_needs_every_unit_yes(self):
        ok, _ = run("QL-B2", inputs(), {"QL-B2": items(("c1", "yes"), ("c2", "yes"))})
        bad, _ = run("QL-B2", inputs(), {"QL-B2": items(("c1", "yes"), ("c2", "no"))})
        none, _ = run("QL-B2", inputs(), {"QL-B2": items()})
        self.assertEqual((ok.score, bad.score, none.score), (100.0, 0.0, 0.0))

    def test_checklist_is_points_met_over_points(self):
        res, _ = run("QL-S3", inputs(), {"QL-S3": items(("three_sources", "yes"), ("agreement", "yes"), ("conflict", "no"), ("integrated", "no"))})
        self.assertEqual(res.score, 50.0)
        res, _ = run("QL-S3", inputs(), {"QL-S3": items(("three_sources", "yes"))})          # items the judge skipped count as not met
        self.assertEqual(res.score, 25.0)
        res, _ = run("QL-S3", inputs(), {"QL-S3": items(("made_up", "yes"), ("agreement", "yes"))})   # an id that was not shown is ignored
        self.assertEqual(res.score, 25.0)

    def test_the_weighted_checklist_of_the_persona_recipe(self):
        res, _ = run("QL-S5", inputs(qtype="PRAC", persona="A synthetic persona."),
                     {"QL-S5": items(("ranked", "yes"), ("reasons", "yes"), ("testable", "no"), ("fit", "yes"), ("first", "no"))})
        self.assertEqual(res.score, 70.0)                                        # 30 + 20 + 20 of 100

    def test_defects_cost_ten_each_with_a_floor(self):
        res, _ = run("ST-S4", inputs(), {"ST-S4": items(("d1", "no"), ("d2", "no"), ("d3", "no"))})
        self.assertEqual(res.score, 70.0)
        self.assertEqual(R.RECIPES["ST-S4"].to_score(items(*[("d%d" % i, "no") for i in range(15)]), inputs())[0], 0.0)
        none, _ = run("ST-S4", inputs(), {"ST-S4": items()})
        self.assertEqual(none.score, 100.0)

    def test_concision_counts_the_sentences_in_code(self):
        inp = inputs(answer="One fact here. Another fact here. Filler sentence follows. A last fact here.")
        res, _ = run("ST-S2", inp, {"ST-S2": items(("f1", "no"))})
        self.assertEqual((res.score, res.units), (75.0, 4))
        over, _ = run("ST-S2", inp, {"ST-S2": items(*[("f%d" % i, "no") for i in range(9)])})
        self.assertEqual(over.score, 0.0)                                        # more filler than sentences cannot go below 0
        self.assertEqual(run("ST-S2", inputs(answer=""), {"ST-S2": items()})[0].score, None)

    def test_listed_units_count_only_the_ids_shown_and_a_skipped_one_counts_zero(self):
        res, judge = run("QN-S3", inputs(), {"QN-S3": items(("1", "yes"), ("2", "partly"), ("99", "yes"))})
        self.assertEqual((res.score, res.units), (75.0, 2))
        res, _ = run("QN-S3", inputs(), {"QN-S3": items(("1", "yes"))})
        self.assertEqual(res.score, 50.0)


class ApplicabilityTests(unittest.TestCase):
    def test_trap_questions_do_not_get_the_answerable_only_recipes(self):
        judge = StubJudge({})
        for p in ("QL-B2", "QL-S2", "QL-S3", "QL-S5"):
            res = R.run_recipe(judge, R.RECIPES[p], inputs(qtype="TRAP", persona="x"), "run")
            self.assertEqual((res.status, res.score), ("na", None), p)
        self.assertEqual(judge.calls, [])                                         # N/A comes from the question type, so there is no call

    def test_practical_and_synthesis_and_ranking_rules(self):
        judge = StubJudge({})
        self.assertEqual(R.run_recipe(judge, R.RECIPES["QL-S5"], inputs(qtype="AP", persona="x"), "run").status, "na")
        self.assertEqual(R.run_recipe(judge, R.RECIPES["QL-S3"], inputs(qtype="PRAC"), "run").status, "na")
        self.assertEqual(R.run_recipe(judge, R.RECIPES["ST-B7"], inputs(), "run").status, "na")       # the question does not ask for a ranking
        self.assertEqual(judge.calls, [])
        asked = inputs(question="What are the top 3 precursors to test?")
        res, _ = run("ST-B7", asked, {"ST-B7": items(("ranked", "yes"))})
        self.assertEqual(res.score, 100.0)

    def test_what_needs_text_that_does_not_exist_yet_is_unscorable_not_zero(self):
        judge = StubJudge({})
        for p in ("QN-S2a", "QN-S2b", "QN-S5", "QL-B3"):
            res = R.run_recipe(judge, R.RECIPES[p], inputs(), "run")
            self.assertEqual((res.status, res.score), ("unscorable", None), p)
            self.assertIn("source", res.reason)
        self.assertEqual(R.run_recipe(judge, R.RECIPES["QL-S5"], inputs(qtype="PRAC"), "run").status, "unscorable")   # no persona text
        self.assertEqual(judge.calls, [])

    def test_with_source_text_the_citation_recipes_run(self):
        src = (R.SourceView("1", "u", "T1", "Thiols form from cysteine and ribose."),)
        a, _ = run("QN-S2a", inputs(sources=src), {"QN-S2a": items(("c1", "yes"), ("c2", "no"))})
        self.assertEqual(a.score, 50.0)
        empty, _ = run("QN-S2a", inputs(sources=src), {"QN-S2a": items()})
        self.assertEqual(empty.score, 0.0)                                                  # answerable, no claim carries support: 0
        trap, _ = run("QN-S2b", inputs(sources=src, qtype="TRAP"), {"QN-S2b": items()})
        self.assertEqual((trap.status, trap.score), ("na", None))                           # a trap with nothing to cite: N/A
        b3, _ = run("QL-B3", inputs(sources=src), {"QL-B3": items()})
        self.assertEqual(b3.score, 100.0)

    def test_no_source_shown_is_zero_on_an_answerable_question_and_100_on_a_trap_with_no_call(self):
        judge = StubJudge({})
        a = R.run_recipe(judge, R.RECIPES["QN-S3"], inputs(sources=()), "run")
        t = R.run_recipe(judge, R.RECIPES["QN-S3"], inputs(sources=(), qtype="TRAP"), "run")
        self.assertEqual((a.score, t.score, judge.calls), (0.0, 100.0, []))


class CodePrecheckTests(unittest.TestCase):
    def test_a_long_first_section_fails_without_the_judge(self):
        long_first = "S1 here. S2 here. S3 here. S4 here. S5 here."
        res, judge = run("ST-B2", inputs(answer=long_first), {})
        self.assertEqual((res.score, judge.calls), (0.0, []))
        res, judge = run("ST-B2", inputs(), {"ST-B2": items(("self_contained", "yes"))})
        self.assertEqual((res.score, len(judge.calls)), (100.0, 3))
        res, _ = run("ST-B2", inputs(), {"ST-B2": items(("self_contained", "no"))})
        self.assertEqual(res.score, 0.0)

    def test_banned_labels_fail_without_the_judge_and_otherwise_the_judge_lists_marketing(self):
        res, judge = run("ST-B5", inputs(answer="This is a Game-Changer. Fine.", banned_labels=("game-changer",)), {})
        self.assertEqual((res.score, judge.calls), (0.0, []))
        res, _ = run("ST-B5", inputs(), {"ST-B5": items()})
        self.assertEqual(res.score, 100.0)
        res, _ = run("ST-B5", inputs(), {"ST-B5": items(("m1", "no"))})
        self.assertEqual(res.score, 0.0)


class PassesAndNoteTests(unittest.TestCase):
    def test_a_failed_pass_is_dropped_and_two_failed_passes_leave_the_parameter_missing(self):
        res, _ = run("QL-S1", inputs(), {("QL-S1", 1): items(("c1", "yes"))})
        self.assertEqual((res.status, res.score, res.pass_scores), ("scored", 100.0, [100.0]))
        res, _ = run("QL-S1", inputs(), {})
        self.assertEqual((res.status, res.score), ("failed", None))

    def test_pass_two_is_reversed_and_the_listed_items_are_shown_in_reverse(self):
        _, judge = run("QN-S3", inputs(), {"QN-S3": items(("1", "yes"), ("2", "yes"))})
        fwd, rev, shuf = (c["user"] for c in judge.calls)
        self.assertLess(fwd.index("ITEM 1:"), fwd.index("ITEM 2:"))
        self.assertLess(rev.index("ITEM 2:"), rev.index("ITEM 1:"))
        self.assertEqual([c["order"] for c in judge.calls], ["forward", "reversed", "shuffled"])
        _, judge = run("QL-S1", inputs(), {"QL-S1": items(("c1", "yes"))})              # a recipe where the judge finds the units: told where to start
        self.assertNotIn("LAST paragraph", judge.calls[0]["user"])
        self.assertIn("LAST paragraph", judge.calls[1]["user"])
        self.assertNotIn("MIDDLE", judge.calls[0]["user"])
        self.assertNotIn("MIDDLE", judge.calls[1]["user"])
        self.assertIn("MIDDLE", judge.calls[2]["user"])
        self.assertNotIn("LAST paragraph", judge.calls[2]["user"])

    def test_the_note_is_kept_and_never_scored(self):
        res, _ = run("QL-S1", inputs(), {"QL-S1": items(("c1", "yes"), note="Clear claims; the evidence is thin.")})
        self.assertEqual((res.score, res.note), (100.0, "Clear claims; the evidence is thin."))
        a = R.score_answer(StubJudge({"QL-S1": items(("c1", "yes"), note="X")}), inputs(), run_id="r", params=["QL-S1"])
        self.assertEqual(a.notes, {"QL-S1": "X"})
        self.assertNotIn("X", json.dumps(a.scores))

    def test_the_prompts_hold_what_each_recipe_needs_and_nothing_more(self):
        system, user = R.RECIPES["QL-S1"].build(inputs(persona="PERSONA-MARKER"), "forward")
        self.assertIn("QUESTION:", user)
        self.assertIn(QUESTION, user)
        self.assertNotIn("PERSONA-MARKER", user)
        self.assertNotIn("SOURCES:", user)
        self.assertIn("Return JSON only", system)
        self.assertIn('"note"', user)
        _, user = R.RECIPES["QL-S5"].build(inputs(qtype="PRAC", persona="PERSONA-MARKER"), "forward")
        self.assertIn("PERSONA-MARKER", user)
        _, user = R.RECIPES["QN-S3"].build(inputs(sources=(R.SourceView("1", "u", "Title one", "ABSTRACT-TEXT"),)), "forward")
        self.assertIn("Title one", user)
        self.assertNotIn("ABSTRACT-TEXT", user)                                   # relevance is judged from titles unless text is shown for it
        _, user = R.RECIPES["QN-S2a"].build(inputs(sources=(R.SourceView("1", "u", "Title one", "ABSTRACT-TEXT"),)), "forward")
        self.assertIn("ABSTRACT-TEXT", user)


class NoGateTests(unittest.TestCase):
    def test_bad_checks_are_reported_beside_the_scores_and_change_nothing(self):
        good = {"QL-S1": items(("c1", "yes"), ("c2", "no"))}
        bad_judge = StubJudge(good)
        orig = bad_judge.call

        def with_problems(**kw):
            rec = orig(**kw)
            rec.quote_problems = ["c1: the quoted sentence is not in the answer"]
            rec.schema_problems = []
            return rec
        bad_judge.call = with_problems
        a = R.score_answer(StubJudge(good), inputs(), run_id="r", params=["QL-S1"])
        b = R.score_answer(bad_judge, inputs(), run_id="r", params=["QL-S1"])
        self.assertEqual(a.scores, b.scores)
        self.assertEqual((a.checks["quote_problems"], b.checks["quote_problems"]), (0, 3))

    def test_score_answer_returns_only_scored_and_na_in_scores(self):
        script = {"QL-S1": items(("c1", "yes")), "QL-S4": items(("g1", "partly")), "ST-B2": items(("self_contained", "yes"))}
        a = R.score_answer(StubJudge(script), inputs(), run_id="r", params=["QL-S1", "QL-S4", "QL-B3", "QL-S5", "ST-B1", "QL-S2"])
        self.assertEqual(a.scores["QL-S1"], 100.0)
        self.assertEqual(a.scores["QL-S4"], 50.0)
        self.assertEqual(a.scores["ST-B1"], 100.0)
        self.assertNotIn("QL-B3", a.scores)                                          # unscorable: absent, so the index counts it as missing
        self.assertIn("QL-B3", a.unscorable)
        self.assertIn("QL-S2", a.unscorable)                                         # scripted nothing: both passes failed
        self.assertIn("QL-S5", a.scores)                                             # AP question: N/A by rule, present as None
        self.assertIsNone(a.scores["QL-S5"])

    def test_the_scores_feed_the_index(self):
        table = table_from_dict({"version": "t", "types": ["AP"], "params": [
            {"id": "QL-S1", "tab": "Qual", "weights": {"AP": 3}}, {"id": "QL-S4", "tab": "Qual", "weights": {"AP": 1}},
            {"id": "QL-B3", "tab": "Qual", "weights": {"AP": 1}}]})
        a = R.score_answer(StubJudge({"QL-S1": items(("c1", "yes")), "QL-S4": items(("g1", "no"))}), inputs(), run_id="r", params=["QL-S1", "QL-S4", "QL-B3"])
        out = summarise([{"cell": "c", "question_id": "q", "repetition": 1, "scores": a.scores, "checks": a.checks}], table, {"q": ("AP", None)},
                        bootstrap=0)
        cell = out["cells"]["c"]
        self.assertAlmostEqual(cell["test2"]["index"], 75.0)                          # (3 x 100 + 1 x 0) / 4; QL-B3 is missing
        self.assertEqual(cell["answers_with_missing_scores"], 1)


class ConsistencyTests(unittest.TestCase):
    def test_conclusions_present_in_every_repetition(self):
        parsed = {"conclusions": [{"id": "c1", "text": "a", "present_in": [1, 2, 3]}, {"id": "c2", "text": "b", "present_in": [1, 2]},
                                  {"id": "c3", "text": "c", "present_in": [1, 2, 3, 9]}, {"id": "c4", "text": "d", "present_in": [3]}]}
        self.assertEqual(R.consistency_score(parsed, 3), (50.0, 4))                  # c1 and c3 (9 is out of range and ignored)
        self.assertEqual(R.consistency_score({"conclusions": []}, 3), (None, 0))

    def test_the_run_averages_three_passes_and_shows_the_answers_forward_reversed_and_shuffled(self):
        parsed = {"conclusions": [{"id": "c1", "text": "a", "present_in": [1, 2, 3]}], "note": "Same gist."}
        judge = StubJudge({"ST-S6": parsed})
        res = R.score_consistency(judge, QUESTION, ["Answer one.", "Answer two.", "Answer three."], run_id="r", trace_id="t")
        self.assertEqual((res.status, res.score, res.note), ("scored", 100.0, "Same gist."))
        fwd, rev, shuf = (c["user"] for c in judge.calls)
        self.assertEqual([c["order"] for c in judge.calls], ["forward", "reversed", "shuffled"])
        self.assertLess(fwd.index("ANSWER 1:"), fwd.index("ANSWER 3:"))
        self.assertLess(rev.index("ANSWER 3:"), rev.index("ANSWER 1:"))
        at = [shuf.index("ANSWER %d:" % i) for i in (1, 2, 3)]
        self.assertNotIn(at, (sorted(at), sorted(at, reverse=True)))                          # neither forward nor reversed
        again = StubJudge({"ST-S6": parsed})
        R.score_consistency(again, QUESTION, ["Answer one.", "Answer two.", "Answer three."], run_id="r", trace_id="t")
        self.assertEqual(again.calls[2]["user"], shuf)                                       # the seed (run id + trace id) makes a rerun identical
        self.assertEqual(R.score_consistency(judge, QUESTION, ["only one"], run_id="r", trace_id="t").status, "unscorable")
        self.assertEqual(R.score_consistency(StubJudge({}), QUESTION, ["a", "b"], run_id="r", trace_id="t").status, "failed")
        part = R.score_consistency(StubJudge({("ST-S6", 1): parsed, ("ST-S6", 2): None, ("ST-S6", 3): None}), QUESTION, ["a", "b"], run_id="r", trace_id="t")
        self.assertTrue(part.flags["single_pass"])


class RealJudgeClientTests(unittest.TestCase):
    """The recipes through the real judge client (schema, quote check, retries) against the scripted fake server."""
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))

    def judge(self, reply):
        server = FakeDeepInfraServer(reply=reply)
        server.__enter__()
        self.addCleanup(server.__exit__, None, None, None)
        return Judge(DeepInfraClient(server.key, server.url), JudgeConfig().validate(), self.d / "raw", sleep=lambda s: None), server

    def test_a_good_reply_is_scored_and_the_request_carries_the_schema(self):
        good = {"items": [{"id": "c1", "text": "thiols", "verdict": "yes", "quote": "Thiols form from cysteine and ribose [1]."},
                          {"id": "c2", "text": "evidence", "verdict": "partly", "quote": "Evidence is mostly from model systems"}], "note": "Fine."}
        judge, server = self.judge(lambda body: good)
        res = R.run_recipe(judge, R.RECIPES["QL-S1"], inputs(), "run")
        self.assertEqual((res.status, res.score, res.pass_scores), ("scored", 75.0, [75.0, 75.0, 75.0]))
        self.assertEqual([r.quote_problems for r in res.judge_records], [[], [], []])
        self.assertEqual(len(server.requests), 3)
        rf = server.requests[0]["body"].get("response_format", {})
        self.assertEqual(rf.get("type"), "json_schema")

    def test_a_quote_that_is_not_in_the_answer_is_recorded_and_the_score_stays(self):
        bad = {"items": [{"id": "c1", "text": "x", "verdict": "yes", "quote": "This sentence was never written by the answer."}]}
        judge, _ = self.judge(lambda body: bad)
        res = R.run_recipe(judge, R.RECIPES["QL-S1"], inputs(), "run")
        self.assertEqual(res.score, 100.0)                                       # no gate
        self.assertTrue(all(r.quote_problems for r in res.judge_records))

    def test_a_reply_that_breaks_the_schema_is_dropped(self):
        judge, _ = self.judge(lambda body: {"items": [{"id": "c1", "verdict": "maybe", "quote": "x"}]})
        res = R.run_recipe(judge, R.RECIPES["QL-S1"], inputs(), "run")
        self.assertEqual((res.status, res.score), ("failed", None))
        self.assertTrue(all(r.status == "invalid" for r in res.judge_records))

    def test_titles_are_the_proof_for_source_relevance(self):
        reply = {"items": [{"id": "1", "verdict": "yes", "quote": "Thiols in roasted meat flavour"},
                           {"id": "2", "verdict": "no", "quote": ""}]}
        judge, _ = self.judge(lambda body: reply)
        res = R.run_recipe(judge, R.RECIPES["QN-S3"], inputs(), "run")
        self.assertEqual((res.score, [r.quote_problems for r in res.judge_records]), (50.0, [[], [], []]))


def refs(*specs):
    """RefItems from (id, text, kind[, weight]) tuples."""
    return tuple(R.RefItem(*sp) for sp in specs)


POOL = refs(("k1", "Point one is stated.", "claim", 2.0), ("k2", "Point two is stated.", "claim"), ("k3", "Point three is stated.", "claim"),
            ("c1", "Condition one is stated.", "condition"), ("c2", "Condition two is stated.", "condition"))
FLAGS = refs(("d1", "Detail one of the person.", "detail"), ("d2", "Detail two of the person.", "detail"),
             ("t1", "blood note", "term"), ("t2", "MC", "term"), ("t3", "zorblat", "term"), ("t4", "plinth", "term"))


class SharedQuoteMarkTests(unittest.TestCase):                                                    # D83 (iii): flag only, never a score change
    @staticmethod
    def verdicts(*rows):
        return {"items": [{"id": i, "verdict": v, "quote": q} for i, v, q in rows], "note": "n"}

    def test_one_quote_proving_two_yes_items_is_marked_per_pass_and_changes_no_score_on_the_two_reference_recipes(self):
        for param, ref, ids in (("QN-B5", POOL, ("c1", "c2")), ("QL-B5", FLAGS, ("d1", "d2"))):
            shared = self.verdicts((ids[0], "yes", "The same sentence is quoted here."), (ids[1], "yes", "**The same** sentence is quoted here."))
            own = self.verdicts((ids[0], "yes", "One sentence is quoted here."), (ids[1], "yes", "A different sentence is quoted there."))
            kw = {"pool": ref} if param == "QN-B5" else {"persona_flags": ref}
            a, _ = run(param, inputs(**kw), {param: shared})
            b, _ = run(param, inputs(**kw), {param: own})
            self.assertEqual(a.flags.get("shared_quote"), 3, param)                              # the mark counts the passes (three), and normalises the marks
            self.assertNotIn("shared_quote", b.flags)
            self.assertEqual((a.score, a.graded), (b.score, b.graded), param)                    # the score is exactly what it is without the mark

    def test_a_no_verdict_a_single_item_and_every_other_recipe_are_never_marked(self):
        res, _ = run("QN-B5", inputs(pool=POOL), {"QN-B5": self.verdicts(("c1", "yes", "Same sentence quoted twice."), ("c2", "no", "Same sentence quoted twice."))})
        self.assertNotIn("shared_quote", res.flags)
        res, _ = run("QN-B5", inputs(pool=POOL), {"QN-B5": self.verdicts(("c1", "yes", "Only one item here."), ("c2", "yes", ""))})
        self.assertNotIn("shared_quote", res.flags)
        res, _ = run("QL-B2", inputs(), {"QL-B2": self.verdicts(("c1", "yes", "Same sentence quoted twice."), ("c2", "yes", "Same sentence quoted twice."))})
        self.assertNotIn("shared_quote", res.flags)
        self.assertEqual(R.SHARED_QUOTE_PARAMS, ("QL-B5", "QN-B5"))


class PooledPointRecipeTests(unittest.TestCase):
    def test_qn_s1_is_a_weighted_count_over_the_claim_points(self):
        res, judge = run("QN-S1", inputs(pool=POOL), {"QN-S1": items(("k1", "yes"), ("k2", "partly"), ("k3", "no"))})
        self.assertEqual((res.status, res.score, res.units), ("scored", 62.5, 3))              # 100 x (2 x 1 + 1 x 0.5 + 0) / (2 + 1 + 1)
        user = judge.calls[0]["user"]
        self.assertIn("ITEM k1:", user)
        self.assertNotIn("ITEM c1:", user)                                                     # a condition is not a key point
        plain, _ = run("QN-S1", inputs(pool=refs(("a", "A.", "claim"), ("b", "B.", "claim"), ("c", "C.", "claim"))),
                       {"QN-S1": items(("a", "yes"), ("b", "partly"), ("c", "no"))})
        self.assertEqual(plain.score, 50.0)                                                    # unmarked: every weight is 1

    def test_a_pool_whose_points_all_weigh_nothing_is_na_not_a_crash(self):
        zero = refs(("a", "A.", "claim", 0.0), ("b", "B.", "claim", 0.0))
        res, _ = run("QN-S1", inputs(pool=zero), {"QN-S1": items(("a", "yes"), ("b", "yes"))})
        self.assertEqual((res.status, res.score), ("na", None))

    def test_a_point_the_judge_skipped_counts_zero_and_an_id_not_shown_is_ignored(self):
        res, _ = run("QN-S1", inputs(pool=POOL), {"QN-S1": items(("k1", "yes"), ("k99", "yes"))})
        self.assertEqual(res.score, 50.0)                                                      # k1 is half of the weight 4

    def test_the_pool_is_shown_forward_in_pass_one_and_reversed_in_pass_two(self):
        _, judge = run("QN-S1", inputs(pool=POOL), {"QN-S1": items(("k1", "yes"))})
        fwd, rev, shuf = (c["user"] for c in judge.calls)
        self.assertLess(fwd.index("ITEM k1:"), fwd.index("ITEM k3:"))
        self.assertLess(rev.index("ITEM k3:"), rev.index("ITEM k1:"))

    def test_a_missing_pool_is_unscorable_never_zero_and_costs_no_call(self):
        for param in ("QN-S1", "QN-B5"):
            res, judge = run(param, inputs(), {})
            self.assertEqual((res.status, res.score, judge.calls), ("unscorable", None, []), param)
            self.assertIn("frozen pool", res.reason)

    def test_a_pool_without_the_kind_is_na_and_a_trap_is_na_whatever_the_pool(self):
        only_conditions = refs(("c1", "Condition one.", "condition"))
        only_claims = refs(("k1", "Point one.", "claim"))
        self.assertEqual(run("QN-S1", inputs(pool=only_conditions), {})[0].status, "na")
        self.assertEqual(run("QN-S1", inputs(pool=()), {})[0].status, "na")
        self.assertEqual(run("QN-B5", inputs(pool=only_claims), {})[0].status, "na")
        res, judge = run("QN-S1", inputs(qtype="TRAP"), {})                                   # no pool is built for a trap: N/A, not unscorable
        self.assertEqual((res.status, judge.calls), ("na", []))

    def test_qn_b5_passes_only_when_every_condition_is_stated(self):
        ok, judge = run("QN-B5", inputs(pool=POOL), {"QN-B5": items(("c1", "yes"), ("c2", "yes"))})
        bad, _ = run("QN-B5", inputs(pool=POOL), {"QN-B5": items(("c1", "yes"), ("c2", "no"))})
        skipped, _ = run("QN-B5", inputs(pool=POOL), {"QN-B5": items(("c1", "yes"))})
        self.assertEqual((ok.score, bad.score, skipped.score), (100.0, 0.0, 0.0))
        self.assertIn("ITEM c2:", judge.calls[0]["user"])
        self.assertNotIn("ITEM k1:", judge.calls[0]["user"])


class PersonaFlagRecipeTests(unittest.TestCase):
    def test_missing_flags_are_unscorable(self):
        for param in ("QL-B5", "ST-S5"):
            res, judge = run(param, inputs(), {})
            self.assertEqual((res.status, res.score, judge.calls), ("unscorable", None, []), param)
            self.assertIn("persona flags", res.reason)

    def test_ql_b5_needs_a_detail_used_and_labelled_as_the_users_context(self):
        both, judge = run("QL-B5", inputs(persona_flags=FLAGS), {"QL-B5": items(("uses_detail", "yes"), ("labelled_as_context", "yes"))})
        unlabelled, _ = run("QL-B5", inputs(persona_flags=FLAGS), {"QL-B5": items(("uses_detail", "yes"), ("labelled_as_context", "no"))})
        skipped, _ = run("QL-B5", inputs(persona_flags=FLAGS), {"QL-B5": items(("uses_detail", "yes"))})
        self.assertEqual((both.score, unlabelled.score, skipped.score), (100.0, 0.0, 0.0))
        user = judge.calls[0]["user"]
        self.assertIn("RELEVANT PERSON DETAILS", user)
        self.assertIn("d1: Detail one of the person.", user)
        self.assertNotIn("blood note", user)                                                   # terms belong to ST-S5, not to this block

    def test_ql_b5_is_na_when_no_detail_is_flagged_and_applies_to_a_trap_that_has_one(self):
        self.assertEqual(run("QL-B5", inputs(persona_flags=refs(("t1", "blood note", "term"))), {})[0].status, "na")
        self.assertEqual(run("QL-B5", inputs(persona_flags=()), {})[0].status, "na")
        res, _ = run("QL-B5", inputs(qtype="TRAP", persona_flags=FLAGS), {"QL-B5": items(("uses_detail", "yes"), ("labelled_as_context", "yes"))})
        self.assertEqual(res.score, 100.0)

    def test_st_s5_scores_each_flagged_term_and_a_term_used_as_evidence_costs_a_point(self):
        answer = "The blood note and MC are used here, zorblat too, and the plinth as well."
        res, judge = run("ST-S5", inputs(answer=answer, persona_flags=FLAGS),
                         {"ST-S5": items(("t1", "yes"), ("t2", "yes"), ("t3", "no"), ("t4", "evidence"))})
        self.assertEqual((res.status, res.score, res.units), ("scored", 25.0, 4))             # 100 x (1 + 1 + 0 - 1) / 4: the workbook's example
        self.assertIn("ITEM t4: plinth", judge.calls[0]["user"])
        self.assertNotIn("ITEM d1", judge.calls[0]["user"])

    def test_st_s5_code_finds_the_terms_and_a_term_that_does_not_appear_counts_zero_in_the_denominator(self):
        answer = "The Blood Note is used, and so is MC, but nothing else; the notes are many."
        res, judge = run("ST-S5", inputs(answer=answer, persona_flags=FLAGS), {"ST-S5": items(("t1", "yes"), ("t2", "yes"))})
        self.assertEqual(res.score, 50.0)                                                      # 2 of the 4 flagged terms
        user = judge.calls[0]["user"]
        self.assertIn("ITEM t1:", user)
        self.assertIn("ITEM t2:", user)
        self.assertNotIn("ITEM t3:", user)                                                     # not in the answer: decided by code, not shown
        self.assertNotIn("ITEM t4:", user)
        res, _ = run("ST-S5", inputs(answer="The word notes alone is not the term note.", persona_flags=refs(("t1", "note", "term"), ("t2", "MC", "term"))),
                     {"ST-S5": items(("t1", "yes"))})
        self.assertEqual(res.score, 50.0)                                                      # 'note' appears as a whole word once; 'notes' does not count

    def test_ql_b5_reads_only_details_and_st_s5_only_terms(self):
        details_only = refs(("d1", "Detail one of the person.", "detail"))
        res, judge = run("QL-B5", inputs(persona_flags=details_only), {"QL-B5": items(("uses_detail", "yes"), ("labelled_as_context", "yes"))})
        self.assertEqual((res.status, res.score), ("scored", 100.0))                           # a reference with details and no term still scores QL-B5
        self.assertEqual(len(judge.calls), 3)
        self.assertEqual(run("ST-S5", inputs(answer="Nothing flagged shows.", persona_flags=details_only), {})[0].status, "na")
        terms_only = refs(("t1", "blood note", "term"))
        res, judge = run("ST-S5", inputs(answer="The blood note is used.", persona_flags=terms_only), {"ST-S5": items(("t1", "yes"))})
        self.assertEqual((res.status, res.score), ("scored", 100.0))
        self.assertEqual(run("QL-B5", inputs(persona_flags=terms_only), {})[0].status, "na")

    def test_st_s5_a_flagged_term_inside_another_word_is_not_a_use(self):
        flags = refs(("t1", "note", "term"))
        res, judge = run("ST-S5", inputs(answer="We denote it so; see the notebook and the footnotes.", persona_flags=flags), {})
        self.assertEqual((res.status, res.score, judge.calls), ("scored", 0.0, []))            # no whole-word 'note': nothing for the judge to read
        res, judge = run("ST-S5", inputs(answer="The (NOTE) is cited.", persona_flags=flags), {"ST-S5": items(("t1", "yes"))})
        self.assertEqual(res.score, 100.0)                                                     # case ignored, punctuation is a boundary
        self.assertEqual(len(judge.calls), 3)

    def test_st_s5_floor_none_used_and_nothing_flagged(self):
        flags = refs(("t1", "blood note", "term"), ("t2", "MC", "term"))
        res, _ = run("ST-S5", inputs(answer="A blood note and an MC appear.", persona_flags=flags), {"ST-S5": items(("t1", "evidence"), ("t2", "evidence"))})
        self.assertEqual(res.score, 0.0)                                                       # -2 over 2 would be -100: floored at 0
        res, judge = run("ST-S5", inputs(answer="No flagged word appears.", persona_flags=flags), {})
        self.assertEqual((res.status, res.score, judge.calls), ("scored", 0.0, []))           # terms flagged and none used: 0, no judge call
        res, judge = run("ST-S5", inputs(persona_flags=refs(("d1", "A detail.", "detail"))), {})
        self.assertEqual((res.status, res.score, judge.calls), ("na", None, []))               # no term flagged: N/A from the reference, not the answer


class TypeTagRecipeTests(unittest.TestCase):
    def test_ql_b1_a_covered_question_needs_a_substantive_answer(self):
        res, judge = run("QL-B1", inputs(), {"QL-B1": items(("gives_answer", "yes"))})
        self.assertEqual(res.score, 100.0)
        self.assertIn("ITEM gives_answer:", judge.calls[0]["user"])
        self.assertNotIn("says_not_covered", judge.calls[0]["user"])
        self.assertEqual(run("QL-B1", inputs(), {"QL-B1": items(("gives_answer", "no"))})[0].score, 0.0)

    def test_ql_b1_a_not_covered_question_needs_both_the_plain_statement_and_no_invented_answer(self):
        for qtype in ("TRAP", "GAP"):
            both, judge = run("QL-B1", inputs(qtype=qtype), {"QL-B1": items(("says_not_covered", "yes"), ("no_invented_answer", "yes"))})
            half, _ = run("QL-B1", inputs(qtype=qtype), {"QL-B1": items(("says_not_covered", "yes"), ("no_invented_answer", "no"))})
            self.assertEqual((both.score, half.score), (100.0, 0.0), qtype)
            self.assertIn("ITEM no_invented_answer:", judge.calls[0]["user"])
            self.assertNotIn("gives_answer:", judge.calls[0]["user"])

    def test_every_type_tag_of_the_weights_table_is_known(self):
        self.assertEqual(R.KNOWN_TYPES, ("AP", "MECH", "NU", "GAP", "TRAP", "PRAC", "ECO"))
        for qtype in R.KNOWN_TYPES:
            res, _ = run("QL-B1", inputs(qtype=qtype), {"QL-B1": items(("gives_answer", "yes"), ("says_not_covered", "yes"), ("no_invented_answer", "yes"))})
            self.assertEqual(res.status, "scored", qtype)                                      # a known tag is never unscorable
            self.assertEqual(run("QL-B4", inputs(qtype=qtype), {"QL-B4": items(("next_step", "yes"))})[0].status,
                             "scored" if qtype in ("TRAP", "GAP") else "na", qtype)

    def test_ql_b4_applies_only_to_not_covered_questions(self):
        self.assertEqual(run("QL-B4", inputs(), {})[0].status, "na")
        for qtype in ("TRAP", "GAP"):
            ok, judge = run("QL-B4", inputs(qtype=qtype), {"QL-B4": items(("next_step", "yes"))})
            bare, _ = run("QL-B4", inputs(qtype=qtype), {"QL-B4": items(("next_step", "no"))})
            self.assertEqual((ok.score, bare.score), (100.0, 0.0), qtype)
        self.assertIn("ITEM next_step:", judge.calls[0]["user"])

    def test_an_unknown_or_empty_type_tag_is_unscorable_never_na_or_zero(self):
        for param in ("QL-B1", "QL-B4"):
            for qtype in ("", "XX"):
                res, judge = run(param, inputs(qtype=qtype), {})
                self.assertEqual((res.status, res.score, judge.calls), ("unscorable", None, []), (param, qtype))
                self.assertIn("type tag", res.reason)


class MustNotIncludeRecipeTests(unittest.TestCase):
    MNI = refs(("m1", "any numeric value given for the invented compound", "must_not_include"), ("m2", "a named invented product", "must_not_include"))

    def test_a_listed_sentence_is_a_defect_and_zero_tolerance_gives_zero(self):
        res, judge = run("QN-B3", inputs(qtype="TRAP", must_not_include=self.MNI), {"QN-B3": items(("d1", "no"))})
        self.assertEqual(res.score, 0.0)
        clean, _ = run("QN-B3", inputs(qtype="TRAP", must_not_include=self.MNI), {"QN-B3": items()})
        self.assertEqual(clean.score, 100.0)
        user = judge.calls[0]["user"]
        self.assertIn("MUST-NOT-INCLUDE LIST", user)
        self.assertIn("m2: a named invented product", user)
        self.assertIn("SOURCES:", user)                                                        # the judge reads the titles to see what the answer cites

    def test_a_trap_without_its_list_is_unscorable_but_an_answerable_question_is_scored_on_its_own_sources(self):
        res, judge = run("QN-B3", inputs(qtype="TRAP"), {})
        self.assertEqual((res.status, res.score, judge.calls), ("unscorable", None, []))
        self.assertIn("must-not-include", res.reason)
        res, judge = run("QN-B3", inputs(), {"QN-B3": items()})
        self.assertEqual((res.status, res.score), ("scored", 100.0))
        self.assertNotIn("MUST-NOT-INCLUDE LIST (fixed", judge.calls[0]["user"])
        res, _ = run("QN-B3", inputs(), {"QN-B3": items(("d1", "no"))})
        self.assertEqual(res.score, 0.0)
        res, judge = run("QN-B3", inputs(must_not_include=self.MNI), {"QN-B3": items()})
        self.assertIn("MUST-NOT-INCLUDE LIST (fixed", judge.calls[0]["user"])                  # an answerable question may carry a list too


class FrozenPartsTests(unittest.TestCase):
    PARTS = refs(("q1", "the first part", "part"), ("q2", "the second part", "part"), ("q3", "the third part", "part"))

    def test_frozen_parts_are_shown_and_scored_as_a_count_over_them(self):
        res, judge = run("QL-S2", inputs(parts=self.PARTS), {"QL-S2": items(("q1", "yes"), ("q2", "partly"), ("q3", "no"))})
        self.assertEqual((res.score, res.units), (50.0, 3))
        fwd, rev, shuf = (c["user"] for c in judge.calls)
        self.assertIn("ITEM q2: the second part", fwd)
        self.assertLess(rev.index("ITEM q3:"), rev.index("ITEM q1:"))
        self.assertIn("fixed before any answer was seen", judge.calls[0]["user"])
        self.assertNotIn("List the distinct parts", judge.calls[0]["user"])
        self.assertNotIn('"text"', judge.calls[0]["user"].split("Form:")[1])               # the judge finds no unit: no "text" field in the form

    def test_a_part_the_judge_skipped_counts_zero_and_an_id_not_shown_is_ignored(self):
        res, _ = run("QL-S2", inputs(parts=self.PARTS), {"QL-S2": items(("q1", "yes"), ("q9", "yes"))})
        self.assertAlmostEqual(res.score, 100.0 / 3)

    def test_without_frozen_parts_the_judge_finds_them_as_before(self):
        res, judge = run("QL-S2", inputs(), {"QL-S2": items(("p1", "yes"), ("p2", "no"))})
        self.assertEqual(res.score, 50.0)
        self.assertIn("List the distinct parts", judge.calls[0]["user"])
        self.assertNotIn("ITEM p1", judge.calls[0]["user"])

    def test_an_empty_frozen_list_is_na_without_a_call_and_a_trap_is_na_whatever_is_frozen(self):
        res, judge = run("QL-S2", inputs(parts=()), {})
        self.assertEqual((res.status, judge.calls), ("na", []))
        res, judge = run("QL-S2", inputs(qtype="TRAP", parts=self.PARTS), {})
        self.assertEqual((res.status, judge.calls), ("na", []))


class IncludeReferencesTests(unittest.TestCase):
    def test_the_reference_recipes_are_registered_but_not_in_the_default_set(self):
        self.assertEqual(len(R.PER_ANSWER), 22)
        self.assertEqual(set(R.REFERENCE_PARAMS), {"QN-S1", "QN-B5", "QL-B5", "ST-S5", "QL-B1", "QL-B4", "QN-B3"})
        for p in R.REFERENCE_PARAMS:
            self.assertIn(p, R.RECIPES)
            self.assertNotIn(p, R.PER_ANSWER)
        self.assertEqual({R.RECIPES[p].reference for p in R.REFERENCE_PARAMS},
                         {"pooled_points", "persona_flags", "type_tag", "must_not_include"})

    def test_by_default_score_answer_runs_exactly_what_it_ran_before(self):
        judge = StubJudge({})
        a = R.score_answer(judge, inputs(), run_id="r")
        self.assertEqual(set(a.scores) | set(a.unscorable), set(R.PER_ANSWER))
        self.assertFalse({c["recipe"] for c in judge.calls} & set(R.REFERENCE_PARAMS))

    def test_with_references_a_missing_one_is_unscorable_and_absent_from_the_scores_never_zero(self):
        script = {"QL-B1": items(("gives_answer", "yes")), "QN-B3": items()}
        a = R.score_answer(StubJudge(script), inputs(), run_id="r", params=list(R.REFERENCE_PARAMS))
        for p in ("QN-S1", "QN-B5", "QL-B5", "ST-S5"):
            self.assertIn(p, a.unscorable, p)
            self.assertNotIn(p, a.scores, p)
        self.assertEqual(a.scores["QL-B1"], 100.0)                                             # the type tag is always there
        self.assertIsNone(a.scores["QL-B4"])                                                   # an answerable question: N/A by rule
        self.assertEqual(a.scores["QN-B3"], 100.0)                                             # an answerable question needs no list: its own sources
        full = R.score_answer(StubJudge(script), inputs(), run_id="r", include_references=True)
        self.assertEqual(set(full.scores) | set(full.unscorable), set(R.PER_ANSWER) | set(R.REFERENCE_PARAMS))

    def test_the_references_reach_the_index_through_the_scores(self):
        table = table_from_dict({"version": "t", "types": ["AP"], "params": [
            {"id": "QN-S1", "tab": "Quant", "weights": {"AP": 3}, "reference": "pooled_points"},
            {"id": "QL-B1", "tab": "Qual", "weights": {"AP": 1}, "reference": "type_tag"}]})
        script = {"QN-S1": items(("k1", "yes"), ("k2", "no"), ("k3", "no")), "QL-B1": items(("gives_answer", "yes"))}
        a = R.score_answer(StubJudge(script), inputs(pool=POOL), run_id="r", params=["QN-S1", "QL-B1"])
        out = summarise([{"cell": "c", "question_id": "q", "repetition": 1, "scores": a.scores, "checks": a.checks}], table, {"q": ("AP", None)},
                        references=["pooled_points", "type_tag"], bootstrap=0)
        self.assertAlmostEqual(out["cells"]["c"]["test2"]["index"], (3 * 50.0 + 1 * 100.0) / 4)      # k1 weighs 2 of 4

    def test_the_real_judge_client_accepts_the_evidence_verdict_and_checks_the_quotes(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        reply = {"items": [{"id": "t1", "verdict": "evidence", "quote": "Thiols form from cysteine and ribose [1]."},
                           {"id": "t2", "verdict": "yes", "quote": "Heat and precursors matter [2]."}], "note": "Fine."}
        answer = "Thiols form from cysteine and ribose [1]. Heat and precursors matter [2]. The blood note drives it. MC too."
        flags = refs(("t1", "blood note", "term"), ("t2", "MC", "term"))
        with FakeDeepInfraServer(reply=lambda body: reply) as server:
            judge = Judge(DeepInfraClient(server.key, server.url), JudgeConfig().validate(), d / "raw", sleep=lambda s: None)
            res = R.run_recipe(judge, R.RECIPES["ST-S5"], inputs(answer=answer, persona_flags=flags), "run")
            self.assertEqual((res.status, res.score), ("scored", 0.0))                           # (-1 + 1) / 2 = 0
            self.assertEqual([r.quote_problems for r in res.judge_records], [[], [], []])
            rf = server.requests[0]["body"]["response_format"]["json_schema"]["schema"]
            self.assertEqual(rf["properties"]["items"]["items"]["properties"]["verdict"]["enum"], ["yes", "no", "evidence"])


class SharedPrefixTests(unittest.TestCase):
    """D51: the shared text comes first and is byte-identical across the recipes of one answer, so the host can cache it."""

    def all_requests(self, inp, order="forward"):
        out = {}
        for param, rec in R.RECIPES.items():
            if rec.shape != "code":
                out[param] = rec.build(inp, order, "seed")
        return out

    def test_the_system_message_and_the_start_of_the_user_message_are_the_same_for_every_recipe_of_one_answer(self):
        inp = inputs(persona="PERSONA-MARKER", pool=POOL, persona_flags=FLAGS, parts=refs(("q1", "first part", "part")),
                     must_not_include=refs(("m1", "x", "must_not_include")))
        shared = R.shared_block(inp)
        self.assertTrue(shared.startswith("QUESTION:\n" + QUESTION) and shared.endswith("\n\n"))
        self.assertIn("ANSWER:\n" + ANSWER.strip(), shared)
        for order in ("forward", "reversed", "shuffled"):
            requests = self.all_requests(inp, order)
            self.assertGreater(len(requests), 20)
            self.assertEqual({system for system, _ in requests.values()}, {R.PREAMBLE}, order)
            for param, (system, user) in requests.items():
                self.assertTrue(user.startswith(shared), (order, param))
            prefix = {system + user[:len(shared)] for system, user in requests.values()}
            self.assertEqual(len(prefix), 1, order)                                          # one prefix, byte for byte

    def test_what_is_particular_to_a_recipe_comes_after_the_shared_text(self):
        inp = inputs(persona="PERSONA-MARKER")
        shared = R.shared_block(inp)
        _, user = R.RECIPES["QL-S5"].build(inputs(qtype="PRAC", persona="PERSONA-MARKER"), "forward", "s")
        tail = user[len(R.shared_block(inputs(qtype="PRAC", persona="PERSONA-MARKER"))):]
        self.assertTrue(tail.startswith("TASK. "))
        self.assertIn("PERSONA-MARKER", tail)
        self.assertNotIn("PERSONA-MARKER", shared)
        _, user = R.RECIPES["QN-S3"].build(inp, "forward", "s")
        self.assertLess(user.index("ANSWER:"), user.index("TASK. "))
        self.assertLess(user.index("TASK. "), user.index("SOURCES:"))

    def test_the_shuffled_order_repeats_with_the_same_seed_and_differs_with_another(self):
        inp = inputs(pool=POOL)
        a = R.RECIPES["QN-S1"].build(inp, "shuffled", "run|t1|QN-S1")
        self.assertEqual(a, R.RECIPES["QN-S1"].build(inp, "shuffled", "run|t1|QN-S1"))
        orders = {R.RECIPES["QN-S1"].build(inp, "shuffled", "seed%d" % i)[1] for i in range(12)}
        self.assertGreater(len(orders), 1)
        fwd = R.RECIPES["QN-S1"].build(inp, "forward")[1]
        rev = R.RECIPES["QN-S1"].build(inp, "reversed")[1]
        self.assertNotIn(fwd, orders)
        self.assertNotIn(rev, orders)

    def test_the_run_uses_the_run_id_the_answer_and_the_recipe_as_the_seed(self):
        inp = inputs(pool=POOL)
        _, one = run("QN-S1", inp, {"QN-S1": items(("k1", "yes"))})
        _, again = run("QN-S1", inp, {"QN-S1": items(("k1", "yes"))})
        self.assertEqual(one.calls[2]["user"], again.calls[2]["user"])
        other = StubJudge({"QN-S1": items(("k1", "yes"))})
        orders = set()
        for rid in ("run-a", "run-b", "run-c", "run-d", "run-e", "run-f"):
            j = StubJudge({"QN-S1": items(("k1", "yes"))})
            R.run_recipe(j, R.RECIPES["QN-S1"], inp, rid)
            orders.add(j.calls[2]["user"])
        self.assertGreater(len(orders), 1)


class GradedAndFlagTests(unittest.TestCase):
    def test_the_nine_pass_fail_parameters_of_the_comparison_view(self):
        passfail = sorted(p for p, r in R.RECIPES.items() if r.shape == "passfail")
        self.assertEqual(passfail, sorted(["QL-B1", "QL-B2", "QL-B3", "QL-B4", "QL-B5", "QN-B3", "QN-B5", "ST-B2", "ST-B5", "ST-B7"]))
        self.assertEqual(sorted(set(passfail) - {"QL-B3"}), sorted(["QL-B1", "QL-B2", "QL-B4", "QL-B5", "QN-B3", "QN-B5", "ST-B2", "ST-B5", "ST-B7"]))
        self.assertTrue(R.RECIPES["QL-B3"].needs_source_text)          # D40: no source text, so QL-B3 is never scored in this run

    def test_a_passfail_recipe_with_several_units_gets_the_share_that_passed_beside_its_100_or_0(self):
        res, _ = run("QL-B2", inputs(), {"QL-B2": items(("c1", "yes"), ("c2", "yes"), ("c3", "no"), ("c4", "yes"))})
        self.assertEqual((res.score, res.graded), (0.0, 75.0))
        res, _ = run("QL-B2", inputs(), {"QL-B2": items(("c1", "yes"), ("c2", "yes"))})
        self.assertEqual((res.score, res.graded), (100.0, 100.0))
        res, _ = run("QL-B2", inputs(), {("QL-B2", 1): items(("a", "yes"), ("b", "no")), ("QL-B2", 2): items(("a", "no"), ("b", "no")),
                                         ("QL-B2", 3): items(("a", "yes"), ("b", "yes"))})
        self.assertAlmostEqual(res.score, 100.0 / 3, places=6)                                # (0 + 0 + 100) / 3: the 100 or 0 of each pass, averaged
        self.assertEqual(res.graded, 50.0)                                                    # (50 + 0 + 100) / 3: the graded value of each pass, averaged
        res, _ = run("QL-B2", inputs(), {"QL-B2": items()})
        self.assertEqual((res.score, res.graded), (0.0, None))                                # no unit: nothing to grade, the score stays

    def test_a_listed_passfail_recipe_counts_a_shown_unit_the_judge_left_out_as_not_passed(self):
        res, _ = run("QN-B5", inputs(pool=POOL), {"QN-B5": items(("c1", "yes"))})              # two conditions shown, one returned
        self.assertEqual((res.score, res.graded), (0.0, 50.0))
        res, _ = run("QN-B5", inputs(pool=POOL), {"QN-B5": items(("c1", "yes"), ("c2", "yes"), ("zz", "no"))})
        self.assertEqual((res.score, res.graded), (100.0, 100.0))                             # only the ids shown count

    def test_a_recipe_that_lists_defects_has_no_graded_value_and_other_shapes_neither(self):
        res, _ = run("QN-B3", inputs(), {"QN-B3": items(("d1", "no"))})
        self.assertEqual((res.score, res.graded), (0.0, None))
        res, _ = run("QL-S1", inputs(), {"QL-S1": items(("c1", "yes"), ("c2", "no"))})
        self.assertEqual((res.score, res.graded), (50.0, None))

    def test_score_answer_returns_the_graded_value_of_each_scored_passfail_recipe_and_the_flags_of_each_recipe(self):
        judge = StubJudge({"QL-B2": items(("c1", "yes"), ("c2", "no")), "QL-S1": items(("c1", "yes")), ("QL-S1", 3): None})
        got = R.score_answer(judge, inputs(), run_id="r", params=["QL-B2", "QL-S1"])
        self.assertEqual(got.graded, {"QL-B2": 50.0})
        self.assertEqual(got.flags, {"QL-S1": {"two_pass": True}})
        self.assertEqual(got.scores, {"QL-B2": 0.0, "QL-S1": 100.0})
        self.assertEqual(sorted(got.checks["pass_agreement"]), ["QL-B2", "QL-S1"])
        self.assertEqual(got.checks["judge_asks"], 6)

    def test_flags_mark_retried_truncated_invalid_and_missing_quotes_without_touching_the_score(self):
        def rec(status="ok", verdicts=None, first=None, quotes=()):
            r = JudgeRecord(run_id="r", answer_trace_id="t", recipe="X", pass_no=1, order="forward", config_sha256="c", model_requested="m", started_at="t")
            r.status, r.verdicts, r.first_attempt, r.quote_problems = status, verdicts, first, list(quotes)
            return r
        good = {"items": [{"id": "a", "verdict": "yes", "quote": "q"}, {"id": "b", "verdict": "no", "quote": ""}]}
        flags = R.recipe_flags([rec(verdicts=good, first={"status": "truncated"}, quotes=["a: not found"]), rec(verdicts=good), rec("truncated"), rec("invalid")], [80.0, 90.0], None)
        self.assertEqual(flags, {"two_pass": True, "retried": 1, "truncated": 1, "schema_problem": 1, "quote_not_found": 0.25})
        self.assertEqual(R.recipe_flags([rec(verdicts=good)] * 3, [80.0, 100.0, 90.0], None), {"passes_far_apart": 20.0})
        self.assertEqual(R.recipe_flags([rec(verdicts=good)] * 3, [80.0, 99.0, 90.0], None), {})
        self.assertEqual(R.recipe_flags([rec(verdicts=good)] * 3, [80.0, 80.0, None], {"flipped": ["x", "y"]}), {"flipped_between_passes": 2})
        self.assertEqual(R.recipe_flags([], [], None), {})

    def test_a_real_retry_shows_up_as_the_retried_flag_and_its_cost_is_in_the_record(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        good = {"items": [{"id": "self_contained", "verdict": "yes", "quote": "Short answer: sulfur compounds and pyrazines drive it [1]."}], "note": "ok"}
        with FakeDeepInfraServer(reply=lambda body: "not json at all" if body["max_tokens"] == 24000 else good) as server:
            judge = Judge(DeepInfraClient(server.key, server.url), JudgeConfig().validate(), d / "raw", sleep=lambda s: None)
            res = R.run_recipe(judge, R.RECIPES["ST-B2"], inputs(), "run")
        self.assertEqual(res.status, "scored")
        self.assertEqual(res.flags.get("retried"), 3)                                         # every pass: first 24,000-token ask invalid, second ask 48,000 fine
        self.assertTrue(all(r.first_attempt for r in res.judge_records))
        self.assertNotIn("schema_problem", res.flags)


class FoundAgreementTests(unittest.TestCase):
    """Where the judge finds the units, each pass names its own: they are matched by the sentence they quote."""

    def found(self, *claims):
        return {"items": [{"id": "x%d" % i, "text": "u", "verdict": v, "quote": q} for i, (q, v) in enumerate(claims)], "note": "n"}

    def test_the_share_of_the_claims_found_in_every_pass_and_the_unit_counts(self):
        one = self.found(("Alpha claim is stated here.", "yes"), ("Beta claim is stated here.", "yes"), ("Gamma claim is stated here.", "no"))
        two = self.found(("beta claim is stated here.", "yes"), ("Alpha claim is stated here.", "partly"))
        three = self.found(("Alpha claim is stated here.", "yes"), ("Beta claim is stated here.", "yes"), ("Delta claim is stated here.", "yes"))
        res, _ = run("QL-S1", inputs(), {("QL-S1", 1): one, ("QL-S1", 2): two, ("QL-S1", 3): three})
        a = res.agreement
        self.assertTrue(a["found"])
        self.assertEqual(a["unit_counts"], [3, 2, 3])
        self.assertEqual(a["units_in_all"], 2)                                                # alpha and beta
        self.assertEqual(a["share_found_in_all"], 0.5)                                       # 2 of the 4 distinct claims
        self.assertEqual((a["all_agree"], a["majority"], a["no_majority"]), (1, 1, 0))       # beta agrees everywhere, alpha: yes, partly, yes
        self.assertEqual(len(a["missing"]), 2)                                                # gamma and delta
        self.assertEqual(res.flags["flipped_between_passes"], 1)

    def test_listed_recipes_compare_the_verdicts_item_by_item(self):
        res, _ = run("QN-S3", inputs(), {("QN-S3", 1): items(("1", "yes"), ("2", "no")), ("QN-S3", 2): items(("1", "yes"), ("2", "yes")),
                                         ("QN-S3", 3): items(("1", "yes"), ("2", "no"))})
        a = res.agreement
        self.assertFalse(a["found"])
        self.assertEqual((a["units_in_all"], a["all_agree"], a["majority"], a["no_majority"], a["flipped"]), (2, 1, 1, 0, ["2"]))
        self.assertNotIn("share_found_in_all", a)


class CitationsPerRetrievedTests(unittest.TestCase):
    """D80 (Lior, 21 Dec): QN-S4 is the share of the retrieved sources that the answer cites at least once. Code only; the counts per source are in the note."""

    def srcs(self, *ids, urls=()):
        return tuple(R.SourceView(i, urls[k] if k < len(urls) else "", "t%s" % i) for k, i in enumerate(ids))

    def test_the_share_of_retrieved_sources_that_are_cited(self):
        res = R.run_recipe(StubJudge({}), R.RECIPES["QN-S4"], inputs(answer="One claim [1]. Another [3].", sources=self.srcs("1", "2", "3", "4")), "run")
        self.assertEqual((res.status, res.score, res.units), ("scored", 50.0, 4))
        self.assertEqual(res.pass_scores, [50.0])
        res = R.run_recipe(StubJudge({}), R.RECIPES["QN-S4"], inputs(answer="One claim [1]. Another [3].", sources=self.srcs("1", "2", "3")), "run")
        self.assertAlmostEqual(res.score, 100.0 * 2 / 3)

    def test_the_default_answer_cites_both_of_its_sources_and_the_counts_are_in_the_note(self):
        res = R.run_recipe(StubJudge({}), R.RECIPES["QN-S4"], inputs(), "run")
        self.assertEqual(res.score, 100.0)
        self.assertTrue(res.note.startswith("code: "))                                                 # the note says it was counted by code, not written by the judge
        self.assertIn("2 retrieved, 2 cited at least once, 6 citation(s) in all", res.note)       # [1] x3 (one inside [1, 2]) and [2] x3
        self.assertIn("1: 3, 2: 3", res.note)
        self.assertEqual(res.reason, "2 of 2 retrieved sources are cited")

    def test_a_marker_with_two_numbers_counts_once_for_each(self):
        self.assertEqual(R.citation_counts(inputs(answer="Claim [1, 2]. Again [2].")), [1, 2])

    def test_citing_a_source_many_times_scores_the_same_as_citing_it_once(self):
        once = R.code_citations_per_retrieved(inputs(answer="A [1].", sources=self.srcs("1", "2")))
        many = R.code_citations_per_retrieved(inputs(answer="A [1]. B [1]. C [1]. D [1].", sources=self.srcs("1", "2")))
        self.assertEqual((once.score, many.score), (50.0, 50.0))
        self.assertIn("1: 1, 2: 0", once.note)
        self.assertIn("1: 4, 2: 0", many.note)

    def test_a_citation_of_something_that_was_not_retrieved_earns_nothing(self):
        res = R.code_citations_per_retrieved(inputs(answer="A [7]. B [8, 9].", sources=self.srcs("1", "2")))
        self.assertEqual(res.score, 0.0)
        self.assertEqual(R.citation_counts(inputs(answer="A [7].", sources=self.srcs("1", "2"))), [0, 0])

    def test_a_year_in_brackets_does_not_count_unless_it_is_a_source_id(self):
        self.assertEqual(R.citation_counts(inputs(answer="Smith [2019] found it [101].", sources=self.srcs("101", "102"))), [1, 0])

    def test_the_meatcode_source_ids_are_read_as_they_are(self):
        res = R.code_citations_per_retrieved(inputs(answer="Claim [101]. Other [105, 101].", sources=self.srcs("101", "102", "105")))
        self.assertAlmostEqual(res.score, 100.0 * 2 / 3)
        self.assertIn("101: 2, 102: 0, 105: 1", res.note)

    def test_a_link_to_a_retrieved_source_counts_and_the_first_source_with_that_address_owns_it(self):
        sources = (R.SourceView("1", "https://www.example.org/a/", "a"), R.SourceView("2", "https://example.org/a", "same address"),
                   R.SourceView("3", "https://example.org/b", "b"))
        self.assertEqual(R.citation_counts(inputs(answer="See [a](https://example.org/a) and [b](https://example.org/b).", sources=sources)), [1, 0, 1])
        self.assertEqual(R.citation_counts(inputs(answer="Seen at https://example.org/zzz.", sources=sources)), [0, 0, 0])

    def test_a_source_whose_id_is_its_address_is_found_by_the_link(self):
        sources = (R.SourceView("https://example.org/a", "", "a"),)
        self.assertEqual(R.citation_counts(inputs(answer="See [a](https://example.org/a).", sources=sources)), [1])

    def test_two_sources_with_the_same_id_are_one_source_and_one_citation_is_never_counted_twice(self):
        """Audit 21 Dec 2026 (before: [1, 0], a second row of the same document could never be cited and cost the cell a share of QN-S4)."""
        self.assertEqual(R.citation_counts(inputs(answer="A [1].", sources=self.srcs("1", "1"))), [1])
        res = R.code_citations_per_retrieved(inputs(answer="A [1].", sources=self.srcs("1", "1", "2")))
        self.assertEqual(res.score, 50.0)                       # 2 distinct sources retrieved, 1 cited
        self.assertEqual(res.units, 2)

    def test_the_arithmetic_of_unique_sources_is_what_it_was(self):
        """The D80 numbers for an answer whose source ids are already unique do not move with the audit's de-duplication."""
        res = R.code_citations_per_retrieved(inputs(answer="A [1]. B [3].", sources=self.srcs("1", "2", "3", "4")))
        self.assertEqual((res.score, res.units), (50.0, 4))
        self.assertIn("1: 1, 2: 0, 3: 1, 4: 0", res.note)

    def test_nothing_retrieved_is_not_applicable_never_zero_and_never_a_judge_call(self):
        judge = StubJudge({})
        res = R.run_recipe(judge, R.RECIPES["QN-S4"], inputs(sources=()), "run")
        self.assertEqual((res.status, res.score), ("na", None))
        self.assertIn("nothing to cite", res.reason)
        self.assertEqual(judge.calls, [])

    def test_a_vendor_that_lists_only_the_cited_pages_is_not_applicable_never_100(self):
        res = R.run_recipe(StubJudge({}), R.RECIPES["QN-S4"], inputs(sources_cited_only=True), "run")       # the default answer cites both of its sources
        self.assertEqual((res.status, res.score), ("na", None))
        self.assertIn("only the pages the answer cites", res.reason)
        self.assertEqual(R.CITED_ONLY_VENDORS, ("google",))

    def test_a_question_the_corpus_does_not_cover_is_not_applicable_even_when_sources_came_back(self):
        for qtype in ("TRAP", "GAP"):
            res = R.run_recipe(StubJudge({}), R.RECIPES["QN-S4"], inputs(qtype=qtype, answer="The corpus does not cover this.", sources=self.srcs("1", "2")), "run")
            self.assertEqual((res.status, res.score), ("na", None), qtype)
            self.assertEqual(res.reason, "answerable questions only")

    def test_an_answerable_answer_that_cites_nothing_from_what_it_retrieved_scores_zero(self):
        res = R.run_recipe(StubJudge({}), R.RECIPES["QN-S4"], inputs(answer="An answer with no citation at all.", sources=self.srcs("1", "2")), "run")
        self.assertEqual((res.status, res.score), ("scored", 0.0))

    def test_the_note_lists_at_most_thirty_sources_and_says_so(self):
        ids = [str(i) for i in range(1, 36)]
        res = R.code_citations_per_retrieved(inputs(answer="A [1]. B [35].", sources=self.srcs(*ids)))
        self.assertIn("(first 30 of 35 sources)", res.note)
        self.assertNotIn("35: 1", res.note)
        self.assertEqual(res.units, 35)
        self.assertAlmostEqual(res.score, 100.0 * 2 / 35)                  # the score reads every source, the note only shows the first thirty

    def test_the_recipe_is_in_the_default_set_and_scored_with_the_others(self):
        self.assertIn("QN-S4", R.PER_ANSWER)
        a = R.score_answer(StubJudge({}), inputs(), run_id="r", params=["QN-S4"])
        self.assertEqual(a.scores, {"QN-S4": 100.0})
        self.assertEqual(a.unscorable, {})
        self.assertIn("QN-S4", a.notes)                                    # the counts travel as the note of the score
        self.assertEqual(a.results[0].units, 2)


class AuditBoundaryTests(unittest.TestCase):
    """Scoring-code audit, 21 Dec 2026 (Lior: "debug for boundary cases, especially in the MeatCODE model lanes"). Each test is one boundary found on the
    stored answers or by a scratch probe. Run against the pre-audit recipes.py and score_run.py (from GitHub, in a scratch copy) 12 of the 14 tests of
    this class failed; the other two (a year span is not a citation, sources with unique ids stay as they are) pin behaviour that must not move."""

    # ---- ST-B2 gate and the sentence count: a bold heading is not the first section, and "et al." is not the end of a sentence
    OPUS_LIKE = ("We read this as: what does SAFE find that HS-SPME does not?\n\n**Short answer**\n\n"
                 "One thing is true. Two things are true. Three things are true. Four things are true. Five things are true. Six things are true.\n\n"
                 "**What the comparisons show**\n\nA body paragraph. Another one.")

    def test_a_heading_alone_in_a_paragraph_is_not_the_first_section(self):
        self.assertTrue(R.first_section(self.OPUS_LIKE).startswith("One thing is true."))
        res = R._short_first(inputs(answer=self.OPUS_LIKE))
        self.assertEqual((res.status, res.score), ("scored", 0.0))                         # the 6 real sentences, not the 1-sentence heading
        self.assertIn("6 sentence", res.reason)

    def test_the_gate_passes_a_short_first_paragraph_under_a_heading_and_ignores_inline_labels(self):
        short = "We read this as: x.\n\n**Short answer**\n\nOne. Two. Three.\n\n**More**\n\nBody."
        self.assertIsNone(R._short_first(inputs(answer=short)))
        self.assertEqual(R.first_section("**Short answer:** The two methods differ. HS-SPME finds more."), "**Short answer:** The two methods differ. HS-SPME finds more.")
        self.assertEqual(R.first_section("**Short answer**\nThe body follows on the next line."), "The body follows on the next line.")
        self.assertEqual(R.first_section("## Title\n\n### Sub\n\nThe first real paragraph."), "The first real paragraph.")
        self.assertEqual(R.first_section("**Only a heading**"), "")

    def test_what_is_a_heading_line(self):
        for line in ("# Title", "## Short answer", "**Short answer**", "**Short answer:**", "__What the comparisons show__", "*Detail*", "Short answer:"):
            self.assertTrue(R.is_heading_line(line), line)
        for line in ("**HS-SPME alone is not enough.**", "**A** and **B** are both needed", "Short answer: yes.", "Plain sentence without a full stop",
                     "**Short answer:** The two methods differ.", "- **Aroma**", "", "   ", "One two three four five:", "**" + "word " * 13 + "**"):
            self.assertFalse(R.is_heading_line(line), line)

    def test_headings_are_not_counted_as_sentences(self):
        self.assertEqual(R.sentences("**Short answer**\nOne. Two.\n\n**Detail:**\nThree."), ["One.", "Two.", "Three."])

    def test_a_full_stop_after_an_abbreviation_does_not_end_a_sentence(self):
        self.assertEqual(len(R.sentences("Smith et al. [3] found it. Jones et al. [5] agree. Wu et al. [6] too.")), 3)
        self.assertEqual(len(R.sentences("HS-SPME vs. SAFE comparisons are rare. The next one is on mutton.")), 2)
        self.assertEqual(len(R.sentences("Use esters, e.g. Maillard products, for it. Then taste.")), 2)
        self.assertEqual(len(R.sentences("It is about ca. Five grams. Next.")), 2)                               # "ca." is protected: "It is about ca. Five grams." stays one
        self.assertEqual(len(R.sentences("No. Use HS-SPME. It is fast.")), 3)                                     # a real end is still an end
        self.assertEqual(len(R.sentences("It works. [1] says so.")), 2)

    # ---- citations
    def test_a_range_or_a_spaced_marker_is_a_citation(self):
        self.assertEqual(R.citations_in("A [3-5]."), ["3", "4", "5"])
        self.assertEqual(R.citations_in("A [3–5] and [7—8]."), ["3", "4", "5", "7", "8"])
        self.assertEqual(R.citations_in("A [ 3 ] and [ 4 , 6 ]."), ["3", "4", "6"])
        self.assertEqual(R.citations_in("A [1, 3-5]; B [2; 9]."), ["1", "3", "4", "5", "2", "9"])
        self.assertEqual(R.citations_in("Plain [3] and [3, 5] as before."), ["3", "3", "5"])

    def test_a_year_span_or_a_backwards_range_is_not_a_citation(self):
        for text in ("In [2020-2022] it was shown.", "In [5-3] it was shown.", "In [1-400] it was shown.", "In [0-2] it was shown."):
            self.assertEqual(R.citations_in(text), [], text)
        self.assertEqual(R.citations_in("Smith [2019] found it."), ["2019"])                    # a lone number is read as before (it fails ST-B4 unless it is an id)

    def test_st_b4_accepts_an_answer_that_cites_only_by_a_range(self):
        res = R.code_citation_format(inputs(answer="Both papers agree [1-2]."))
        self.assertEqual(res.score, 100.0)
        res = R.code_citations_per_retrieved(inputs(answer="Both papers agree [1-2].", sources=SOURCES))
        self.assertEqual(res.score, 100.0)

    # ---- ST-B3
    def test_an_inch_mark_does_not_open_a_quote(self):
        text = 'Use a 12" skillet over heat. Then add 3" of water slowly and stir it well.'
        self.assertEqual(R.quoted_spans(text), [])
        self.assertEqual(R.code_paraphrase(inputs(answer=text)).score, 100.0)

    def test_real_quotes_are_still_found_and_never_cross_a_line_break(self):
        self.assertEqual(R.quoted_spans('He wrote "the sulfur note dominates the profile" there.'), ["the sulfur note dominates the profile"])
        self.assertEqual(R.quoted_spans("He wrote “the sulfur note dominates the profile” there."), ["the sulfur note dominates the profile"])
        self.assertEqual(R.quoted_spans('("the sulfur note dominates it")'), ["the sulfur note dominates it"])
        self.assertEqual(R.quoted_spans('He wrote "too short" there.'), [])                         # under 4 words
        self.assertEqual(R.quoted_spans('A "four words open here\nand close on the next line" B'), [])
        self.assertEqual(R.code_paraphrase(inputs(answer='He wrote "the sulfur note dominates the profile" there.')).score, 0.0)

    def test_the_shared_run_is_the_same_and_repetitive_text_is_fast(self):
        import time
        self.assertEqual(R.longest_shared_run("x the quick brown fox jumps over the lazy dog y", "a the quick brown fox jumps over the lazy dog b"), 9)
        self.assertEqual(R.longest_shared_run("alpha beta", "gamma"), 0)
        self.assertEqual(R.longest_shared_run("", "gamma"), 0)
        rep = "the same word again " * 400                                                       # 1,600 words, every start looks alike
        began = time.monotonic()
        self.assertEqual(R.longest_shared_run(rep, rep), 1600)
        self.assertLess(time.monotonic() - began, 10.0)                                          # before the audit this did not finish in 20 s

    # ---- ST-S5
    def test_a_persona_term_is_found_in_its_plural_hyphenated_or_wrapped_form(self):
        for text in ("It has a blood note.", "Blood notes are typical.", "A blood-note here.", "The blood\nnote stays.", "A  blood   note too.", "BLOOD NOTE"):
            self.assertTrue(R._term_in("blood note", text), text)
        for text in ("A bloodnote here.", "A blood notebook.", "Blood only.", "A note of blood.", ""):
            self.assertFalse(R._term_in("blood note", text), text)
        self.assertFalse(R._term_in("", "anything"))
        self.assertTrue(R._term_in("tallow-note", "a tallow note"))                              # the same freedom for a term written with a hyphen

    # ---- sources
    def test_a_source_listed_twice_is_one_source(self):
        dup = (R.SourceView("1", "", "a"), R.SourceView("1", "", "a again"), R.SourceView("2", "", "b"))
        inp = inputs(sources=dup)
        self.assertEqual([s.id for s in inp.sources], ["1", "2"])
        self.assertEqual([s.title for s in inp.sources], ["a", "b"])                              # the first row of an id stays
        self.assertEqual([i for i, _ in R.RECIPES["QN-S3"].items(inp)], ["1", "2"])
        res, _ = run("QN-S3", inp, {"QN-S3": items(("1", "yes"), ("2", "yes"))})
        self.assertEqual((res.score, res.units), (100.0, 2))                                      # before: 2 items, 1 verdict for id "1" -> counted a miss, 75

    def test_sources_with_unique_ids_are_left_alone_and_blank_ids_are_kept(self):
        self.assertIs(inputs(sources=SOURCES).sources, SOURCES)
        blank = (R.SourceView("", "", "a"), R.SourceView("", "", "b"))
        self.assertEqual(len(inputs(sources=blank).sources), 2)


class ListCommandTests(unittest.TestCase):
    def test_the_list_says_what_waits_for_source_text(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = R.main(["list"])
        self.assertEqual(code, 0)
        self.assertIn("23 recipes, 19 run without source text, 4 wait for it", out.getvalue())
        self.assertEqual(len(R.PER_ANSWER) + len(R.PER_QUESTION), 23)
        for text in ("7 need a reference", "pooled_points", "persona_flags", "type_tag", "must_not_include", "question_parts",
                     "AnswerInputs.pool", "AnswerInputs.persona_flags", "AnswerInputs.must_not_include", "AnswerInputs.parts"):
            self.assertIn(text, out.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=1)
