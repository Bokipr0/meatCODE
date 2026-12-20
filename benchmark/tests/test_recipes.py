# Last updated: 2026-12-20 00:02 UTC · Claude (Sonnet 5.5, advisory) · NEW: tests for benchmark/recipes.py (the 22 reference-free scoring recipes: text helpers, code checks, the arithmetic of every shape, applicability, the two passes, the judge's note, no gate, ST-S6) on a stub judge and the scripted fake judge server; synthetic text only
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
        for p in ("ST-B1", "ST-B3", "ST-B4"):
            self.assertEqual(R.run_recipe(judge, R.RECIPES[p], inputs(), "run").status, "scored")
        self.assertEqual(judge.calls, [])


class ArithmeticTests(unittest.TestCase):
    def test_count_is_yes_one_partly_half_no_zero(self):
        res, _ = run("QL-S1", inputs(), {"QL-S1": items(("c1", "yes"), ("c2", "partly"), ("c3", "no"), ("c4", "yes"))})
        self.assertEqual((res.status, res.score, res.units), ("scored", 62.5, 4))

    def test_the_two_passes_are_averaged(self):
        res, _ = run("QL-S1", inputs(), {("QL-S1", 1): items(("c1", "yes")), ("QL-S1", 2): items(("c1", "no"))})
        self.assertEqual((res.score, res.pass_scores), (50.0, [100.0, 0.0]))
        self.assertEqual(res.agreement["verdicts_changed"], ["c1"])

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
        self.assertEqual((res.score, len(judge.calls)), (100.0, 2))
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
        fwd, rev = (c["user"] for c in judge.calls)
        self.assertLess(fwd.index("ITEM 1:"), fwd.index("ITEM 2:"))
        self.assertLess(rev.index("ITEM 2:"), rev.index("ITEM 1:"))
        self.assertEqual([c["order"] for c in judge.calls], ["forward", "reversed"])
        _, judge = run("QL-S1", inputs(), {"QL-S1": items(("c1", "yes"))})
        self.assertNotIn("LAST paragraph", judge.calls[0]["system"])
        self.assertIn("LAST paragraph", judge.calls[1]["system"])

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
        self.assertIn('"note"', system)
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
        self.assertEqual((a.checks["quote_problems"], b.checks["quote_problems"]), (0, 2))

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

    def test_the_run_averages_two_passes_and_shows_the_answers_in_reverse_in_pass_two(self):
        parsed = {"conclusions": [{"id": "c1", "text": "a", "present_in": [1, 2, 3]}], "note": "Same gist."}
        judge = StubJudge({"ST-S6": parsed})
        res = R.score_consistency(judge, QUESTION, ["Answer one.", "Answer two.", "Answer three."], run_id="r", trace_id="t")
        self.assertEqual((res.status, res.score, res.note), ("scored", 100.0, "Same gist."))
        fwd, rev = (c["user"] for c in judge.calls)
        self.assertLess(fwd.index("ANSWER 1:"), fwd.index("ANSWER 3:"))
        self.assertLess(rev.index("ANSWER 3:"), rev.index("ANSWER 1:"))
        self.assertEqual(R.score_consistency(judge, QUESTION, ["only one"], run_id="r", trace_id="t").status, "unscorable")
        self.assertEqual(R.score_consistency(StubJudge({}), QUESTION, ["a", "b"], run_id="r", trace_id="t").status, "failed")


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
        self.assertEqual((res.status, res.score, res.pass_scores), ("scored", 75.0, [75.0, 75.0]))
        self.assertEqual([r.quote_problems for r in res.judge_records], [[], []])
        self.assertEqual(len(server.requests), 2)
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
        self.assertEqual((res.score, [r.quote_problems for r in res.judge_records]), (50.0, [[], []]))


class ListCommandTests(unittest.TestCase):
    def test_the_list_says_what_waits_for_source_text(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = R.main(["list"])
        self.assertEqual(code, 0)
        self.assertIn("22 recipes, 18 run without source text, 4 wait for it", out.getvalue())
        self.assertEqual(len(R.PER_ANSWER) + len(R.PER_QUESTION), 22)


if __name__ == "__main__":
    unittest.main(verbosity=1)
