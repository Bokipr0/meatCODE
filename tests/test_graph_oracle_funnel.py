# Last updated: 2026-12-09 23:30 UTC · Claude (Fable 5.2) · per-subject question budget, one reading + directions for a broad request, word limit with the answer last, cut-off replies repaired or asked again. Prior: 2026-12-01 21:00 UTC · Claude (Fable 5.2) · interest-first funnel: subject questions (no type check), topic + search phrase, filler-free retrieval, focused answer rules. Prior: 2026-12-01 20:10 UTC · Claude (Fable 5.2) · + tolerant reading of the model reply; + supplementary knowledge beyond the graph (flagged), incl. no-record answers. Prior: 2026-12-01 19:30 UTC · Claude (Opus 5.5) · + the classic 'what are you looking for?' check (type options kept, also with no records); ask replies carry action/asked/max. Prior: 2026-12-01 UTC · graph-aware question funnel + short answers in the Graph Oracle
"""The Graph Oracle searches the graph BEFORE deciding whether to ask; it asks at most 2 questions, only about branches
the retrieved records contain (options named from the graph), and answers in the classic Oracle's short style with the
supporting detail split off. KG_ORACLE_GRAPH_FUNNEL=0 restores the previous behaviour (test_graph_oracle_guided.py)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import graph_oracle as g


def node(i, desc, kind):
    return '<node id="%s"><data key="d">%s</data><data key="s">c</data><data key="t">%s</data></node>' % (i, desc, kind)


FIXTURE = ('<graphml xmlns="http://graphml.graphdrawing.org/xmlns"><key id="d" attr.name="description"/>'
           '<key id="s" attr.name="source_id"/><key id="t" attr.name="entity_type"/><graph edgedefault="undirected">'
           + node("cysteine", "Cysteine is a sulfur amino acid precursor of meaty notes.", "precursor")
           + node("thiamine", "Thiamine degradation gives meaty sulfur notes.", "precursor")
           + node("ribose", "Ribose is a reducing sugar for the Maillard reaction.", "precursor")
           + node("roasting", "Roasting is a dry heat process.", "process")
           + '<edge id="e1" source="cysteine" target="ribose"><data key="d">Cysteine reacts with ribose.</data><data key="s">c</data></edge>'
           + '</graph></graphml>')

ASK = {"intent": "FORMULATION", "action": "ask", "question": "Which precursor route do you want: cysteine or thiamine?",
       "options": ["Cysteine", "Thiamine", "Bacon"], "why": "They give different sulfur volatiles.",
       "params": [{"name": "Target note", "value": "meaty", "status": "given"}]}
TOPIC = {"topic": "burger flavour", "search": "burger flavour roasted notes", "intent": "UNCLEAR", "action": "clarify",
         "question": "Which side of burger flavour interests you?",
         "options": ["Maillard and roasted notes", "Meaty sulfur volatiles", "Off-notes in plant proteins"],
         "why": "The subject is broad.", "params": []}
CLARIFY = {"intent": "UNCLEAR", "action": "clarify", "question": "What are you looking for?",
           "options": ["Compound lookup", "Formulation help", "Analytical method", "Research landscape"],
           "why": "The request is open.", "params": []}
ANSWER_NOW = {"intent": "FORMULATION", "action": "answer", "question": "", "options": [], "why": "Enough is known.",
              "params": [{"name": "Target note", "value": "meaty", "status": "given"}]}
SHORT = "Combine [cysteine] with [ribose] under dry heat. Next step: run a small GC-MS check."
DETAIL = "Working from: meaty note. Open: none.\n\nThe graph links cysteine and ribose."
MAP = {"answer": SHORT + "\n[[MEATCODE_DETAILS]]\n" + DETAIL, "ingredient_question": True, "focus": "Precursors",
       "title": "T", "stages": {"Precursors": ["cysteine", "ribose"]}, "relation_ids": ["e1"]}


class GraphFunnelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name) / "graph.graphml"
        path.write_text(FIXTURE)
        self.env = patch.dict(os.environ, {"KG_ORACLE_GRAPH_PATH": str(path),
                                           "KG_ORACLE_STATE_DIR": str(Path(self.tmp.name) / "state")})
        self.env.start()
        os.environ.pop("KG_ORACLE_GRAPH_FUNNEL", None)
        os.environ.pop("KG_ORACLE_SUPPLEMENT", None)
        g.CACHE.clear()
        self.session, self.prompts = "tester-session-capability-0123456789", []

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def model(self, *replies):
        queue = [json.dumps(r) if not isinstance(r, (str, Exception)) else r for r in replies]

        def call(prompt):
            self.prompts.append(prompt)
            reply = queue.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply
        return call

    def ask(self, body, *replies):
        return g.dispatch("ask", body, self.session, self.model(*replies))

    @staticmethod
    def asks(n):
        h = []
        for i in range(n):
            h += [{"role": "user", "content": "meaty notes %d" % i}, {"role": "assistant", "kind": "ask", "content": "ask %d" % i}]
        return h

    # --- the question step ---------------------------------------------------------------------------------------
    def test_question_step_sees_the_graph_records_and_the_two_question_budget(self):
        out = self.ask({"question": "meaty sulfur notes from cysteine or thiamine", "guided": True, "history": []}, ASK)
        self.assertEqual(len(self.prompts), 1)
        p = self.prompts[0]
        self.assertIn("GRAPH RECORDS FOUND", p)
        self.assertIn("- cysteine (precursor)", p)
        self.assertIn("- thiamine (precursor)", p)
        self.assertIn("0 of 2", p)
        self.assertIsNone(out["answer"])
        self.assertEqual(out["ask"]["question"], ASK["question"])
        self.assertEqual((out["ask"]["action"], out["ask"]["asked"], out["ask"]["max"]), ("ask", 1, 2))

    def test_question_step_asks_about_the_subject_never_the_type_of_help(self):
        self.ask({"question": "burger flavour", "guided": True, "history": []}, TOPIC)
        p = self.prompts[0]
        self.assertIn("What is the user interested in?", p)
        self.assertIn('never ask "what kind of help do you need?"', p)
        self.assertIn('"search"', p)
        self.assertNotIn("FORMULATION needs five parameters", p)          # the classic parameter list is not used
        self.assertNotIn("Research landscape", p.split("## Output format")[0].replace('"Formulation help"', ""))

    def test_a_direction_question_keeps_its_options_as_written(self):
        out = self.ask({"question": "burger flavour", "guided": True, "history": []}, TOPIC)
        self.assertEqual(out["ask"]["options"], TOPIC["options"])
        self.assertEqual(out["ask"]["action"], "clarify")

    def test_a_question_with_fewer_than_two_options_becomes_an_answer(self):
        out = self.ask({"question": "meaty notes from cysteine", "guided": True, "history": []}, dict(ASK, options=["Cysteine"]), MAP)
        self.assertNotIn("ask", out)
        self.assertEqual(out["answer"], SHORT)
        self.assertEqual(len(self.prompts), 2)

    def test_topic_and_search_phrase_steer_retrieval_and_reach_the_answer_prompt(self):
        calls = []
        real = g.select

        def counting(*a):
            calls.append(a[0])
            return real(*a)
        decision = dict(ANSWER_NOW, params=[], topic="how thiamine gives meaty notes", search="thiamine degradation meaty sulfur volatiles")
        with patch.object(g, "select", counting):
            out = self.ask({"question": "lets go", "guided": True,
                            "history": [{"role": "user", "content": "Not sure"}]}, decision, MAP)
        self.assertTrue(calls[1].startswith("thiamine degradation meaty sulfur volatiles"))
        self.assertNotIn("lets go", calls[1])
        self.assertNotIn("Not sure", calls[1])
        self.assertEqual(out["brief"]["topic"], "how thiamine gives meaty notes")
        payload = json.loads(self.prompts[1][self.prompts[1].index('{"question"'):])
        self.assertEqual(payload["brief"]["topic"], "how thiamine gives meaty notes")
        self.assertIn("thiamine", {n["id"] for n in payload["graph"]["nodes"]})

    def test_filler_turns_are_left_out_of_the_first_search(self):
        self.assertEqual(g.interest_text([{"role": "user", "content": "burger flavour"}, {"role": "assistant", "content": "q", "kind": "ask"},
                                          {"role": "user", "content": "Not sure"}], "Just answer with what you have."), "burger flavour")
        self.assertEqual(g.interest_text([], "lets go"), "")

    def test_answer_prompt_fits_the_interest_and_forbids_non_answers(self):
        self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, MAP)
        p = self.prompts[0]
        for text in ("FIT THE USER'S INTEREST", "silently ignore records", "Never open with what is missing",
                     "never a request for more information", "not bulk ingredients or finished products"):
            self.assertIn(text, p)

    def test_budget_is_two_questions_and_parameters_are_still_read(self):
        out = self.ask({"question": "cysteine", "guided": True, "history": self.asks(2)}, ASK, MAP)
        self.assertNotIn("ask", out)
        self.assertEqual(out["brief"]["parameters"][0]["value"], "meaty")         # the decision call still ran
        self.assertEqual(len(self.prompts), 2)

    def test_one_question_asked_still_allows_a_second(self):
        out = self.ask({"question": "meaty notes", "guided": True, "history": self.asks(1)}, ASK)
        self.assertIn("ask", out)
        self.assertIn("1 of 2", self.prompts[0])

    def test_no_graph_records_still_allows_a_direction_question(self):
        out = self.ask({"question": "zzzz qqqq", "guided": True, "history": []}, TOPIC)
        self.assertIn("- (no records found)", self.prompts[0])
        self.assertEqual(out["ask"]["options"], TOPIC["options"])

    def test_no_graph_records_in_graph_only_mode_says_so(self):
        os.environ["KG_ORACLE_SUPPLEMENT"] = "0"
        out = self.ask({"question": "zzzz qqqq", "guided": True, "history": []}, dict(ASK, options=[], params=[]))
        self.assertNotIn("ask", out)
        self.assertIn("no matching evidence", out["answer"])

    def test_clarify_with_fewer_than_two_options_answers(self):
        out = self.ask({"question": "cysteine", "guided": True, "history": []}, dict(CLARIFY, options=["Compound lookup"]), MAP)
        self.assertNotIn("ask", out)
        self.assertEqual(out["answer"], SHORT)

    def test_off_switch_question_reports_the_classic_budget(self):
        os.environ["KG_ORACLE_GRAPH_FUNNEL"] = "0"
        out = self.ask({"question": "cysteine", "guided": True, "history": []}, ASK)
        self.assertEqual(out["ask"]["max"], 3)

    def test_skip_answers_without_the_question_step(self):
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, MAP)
        self.assertEqual(len(self.prompts), 1)
        self.assertNotIn("GRAPH RECORDS FOUND", self.prompts[0])
        self.assertEqual(out["answer"], SHORT)

    def test_a_failed_or_garbled_question_step_never_blocks_the_answer(self):
        for bad in (RuntimeError("model down"), "not json"):
            self.prompts.clear()
            out = self.ask({"question": "cysteine", "guided": True, "history": []}, bad, MAP)
            self.assertEqual(out["answer"], SHORT)

    def test_answer_turn_reuses_the_search_when_nothing_new_was_chosen(self):
        calls = []
        real = g.select

        def counting(*a):
            calls.append(a[0])
            return real(*a)
        with patch.object(g, "select", counting):
            self.ask({"question": "cysteine", "guided": True, "history": []},
                     dict(ANSWER_NOW, params=[]), MAP)
        self.assertEqual(len(calls), 1)

    def test_answer_turn_searches_again_for_the_chosen_branch(self):
        calls = []
        real = g.select

        def counting(*a):
            calls.append(a[0])
            return real(*a)
        with patch.object(g, "select", counting):
            self.ask({"question": "cysteine", "guided": True, "history": []}, ANSWER_NOW, MAP)
        self.assertEqual(len(calls), 2)
        self.assertIn("meaty", calls[1])

    # --- the answer ----------------------------------------------------------------------------------------------
    def test_answer_is_split_into_short_answer_and_detail(self):
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, MAP)
        self.assertEqual(out["answer"], SHORT)
        self.assertEqual(out["answer_detail"], DETAIL)
        self.assertNotIn("[[MEATCODE_DETAILS]]", out["answer"] + out["answer_detail"])
        self.assertIsNotNone(out["map"])

    def test_answer_prompt_carries_the_classic_short_style(self):
        self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, MAP)
        p = self.prompts[0]
        self.assertIn("at most 100 words", p)
        self.assertIn("Next step:", p)
        self.assertIn("[[MEATCODE_DETAILS]]", p)
        self.assertIn("Working from:", p)

    def test_answer_and_detail_are_capped_together(self):
        long = dict(MAP, answer="A" * 2500 + "\n[[MEATCODE_DETAILS]]\n" + "B" * 2500)
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, long)
        self.assertEqual(len(out["answer"]) + len(out["answer_detail"]), g.ANSWER_MAX_CHARS)

    def test_answer_without_marker_has_empty_detail(self):
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, dict(MAP, answer=SHORT))
        self.assertEqual(out["answer_detail"], "")

    # --- reading the model reply ---------------------------------------------------------------------------------
    def test_text_after_the_json_does_not_fail_the_request(self):
        reply = json.dumps(MAP) + "\n\nNote: I kept the answer short as requested."
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, reply)
        self.assertEqual(out["answer"], SHORT)

    def test_text_before_the_json_fences_and_raw_line_breaks_are_accepted(self):
        raw = 'Here is the result:\n```json\n{"answer": "Line one.\nNext step: check [cysteine].", "ingredient_question": false}\n```'
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, raw)
        self.assertIn("Next step:", out["answer"])

    def test_a_reply_without_json_is_used_as_the_answer(self):
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, "Plain words. Next step: ask again.")
        self.assertEqual(out["answer"], "Plain words. Next step: ask again.")
        self.assertIsNone(out["map"])

    def test_a_reply_cut_off_twice_is_refused_in_plain_words(self):
        with self.assertRaises(ValueError) as ctx:
            self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True},
                     '{"answer": "Combine cys', '{"answer": "Combine')
        self.assertIn("incomplete reply", str(ctx.exception))
        self.assertIn("narrower question", str(ctx.exception))
        self.assertNotIn("char", str(ctx.exception))

    def test_a_cut_off_reply_with_a_usable_answer_is_kept_not_failed(self):
        whole = ("Combine [cysteine] with [ribose] under dry heat for a roasted, meaty note. Keep the pH near 5.5. "
                 "Next step: run a small GC-MS check.\n[[MEATCODE_DETAILS]]\nThe graph links cysteine and ribose. "
                 "A second point that the reply never finishes because the lim")
        cut = ('{"ingredient_question": true, "focus": "Precursors", "stages": {"Precursors": ["cysteine", "ribose"]}, '
               '"relation_ids": ["e1"], "title": "T", "answer": ' + json.dumps(whole)[:-1])
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, cut)
        self.assertEqual(len(self.prompts), 1)                                    # no second model call was needed
        self.assertTrue(out["shortened"])
        self.assertTrue(out["answer"].endswith("GC-MS check."))
        self.assertEqual(out["answer_detail"], "The graph links cysteine and ribose.")   # the unfinished sentence is dropped
        self.assertEqual(out["map"]["stages"]["Precursors"], ["cysteine", "ribose"])    # the map fields arrived first

    def test_a_reply_cut_off_before_a_usable_answer_is_asked_again_once(self):
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, '{"answer": "Combine cys', MAP)
        self.assertEqual(len(self.prompts), 2)
        self.assertIn("CUT OFF", self.prompts[1])
        self.assertIn("at most 120 words", self.prompts[1])
        self.assertEqual(out["answer"], SHORT)
        self.assertTrue(out["shortened"])

    def test_a_complete_reply_is_not_marked_shortened(self):
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, MAP)
        self.assertFalse(out["shortened"])

    def test_off_switch_still_refuses_a_cut_off_reply(self):
        os.environ["KG_ORACLE_GRAPH_FUNNEL"] = "0"
        with self.assertRaises(ValueError) as ctx:
            self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, '{"answer": "Combine cys')
        self.assertIn("incomplete reply", str(ctx.exception))

    def test_repair_keeps_the_fields_that_arrived(self):
        self.assertIsNone(g.repair_model('{"answer": "whole"}'))                  # complete: nothing to repair
        self.assertIsNone(g.repair_model("no json here"))
        got = g.repair_model('{"title": "T", "stages": {"Precursors": ["cysteine", "rib')
        self.assertEqual(got["title"], "T")
        got = g.repair_model('{"title": "T", "answer": "A line.\\nSecond \\u00e')    # cut inside an escape
        self.assertEqual(got["title"], "T")
        self.assertTrue(got["answer"].startswith("A line."))
        got = g.repair_model('{"title": "T", "same_process": tr')                 # cut inside a bare value
        self.assertEqual(got, {"title": "T"})

    def test_answer_prompt_sets_a_word_limit_and_puts_the_answer_last(self):
        self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, MAP)
        self.assertIn("at most %d words" % g.ANSWER_MAX_WORDS, self.prompts[0])
        self.assertIn("The answer comes LAST", self.prompts[0])

    def test_the_stored_detail_never_stops_in_mid_sentence(self):
        long = dict(MAP, answer=SHORT + "\n[[MEATCODE_DETAILS]]\n" + "A full sentence about the reaction. " * 200)
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, long)
        self.assertLessEqual(len(out["answer"]) + len(out["answer_detail"]), g.ANSWER_MAX_CHARS)
        self.assertTrue(out["answer_detail"].endswith("reaction."))

    def test_the_model_call_reports_a_reply_that_hit_the_token_limit(self):
        client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: SimpleNamespace(
            stop_reason="max_tokens", content=[SimpleNamespace(type="text", text="x")])))
        seen = []

        class H:
            headers = {"Content-Length": "2", "X-KG-Session": "s" * 40}
            def _read_json_body(self): return {}
            def _send_json(self, obj, code=200): pass
        with patch.object(g, "source_label", lambda: "hosted_lightrag_graph"), \
             patch.object(g, "dispatch", lambda a, b, s, reason: (seen.append(reason("P")), {"answer": "ok"})[1]):
            g.handle(H(), "ask", client, "m")
        self.assertEqual(seen[0], "x")
        self.assertTrue(seen[0].cut)

    # --- narrowing a broad request ------------------------------------------------------------------------------
    def test_the_question_budget_restarts_after_an_answer(self):
        history = self.asks(2) + [{"role": "user", "content": "Cysteine"},
                                  {"role": "assistant", "kind": "answer", "content": "Combine cysteine with ribose."}]
        out = self.ask({"question": "can you help me make my burger tastier?", "guided": True, "history": history}, TOPIC)
        self.assertIn("ask", out)                                                 # a new subject may be narrowed again
        self.assertEqual(out["ask"]["asked"], 1)
        self.assertIn("0 of 2", self.prompts[0])

    def test_two_questions_on_the_same_subject_are_still_the_limit(self):
        history = [{"role": "user", "content": "roasting"}, {"role": "assistant", "kind": "answer", "content": "Done."}] + self.asks(2)
        out = self.ask({"question": "burger", "guided": True, "history": history}, TOPIC, MAP)
        self.assertNotIn("ask", out)
        self.assertIn("2 of 2", self.prompts[0])

    def test_out_of_questions_the_unasked_options_become_directions_under_the_answer(self):
        out = self.ask({"question": "burger flavour", "guided": True, "history": self.asks(2)}, TOPIC, MAP)
        self.assertNotIn("ask", out)
        self.assertEqual(out["directions"], TOPIC["options"])

    def test_a_broad_answer_takes_one_reading_and_offers_the_other_directions(self):
        decided = dict(ANSWER_NOW, topic="a tastier burger", reading="more roasted, grilled notes",
                       directions=["Meatier, savoury notes", "Juicier, fattier bite", "x" * 60, "", "Fifth", "Sixth"])
        out = self.ask({"question": "make my burger tastier", "guided": True, "history": self.asks(2)}, decided, MAP)
        self.assertEqual(out["brief"]["reading"], "more roasted, grilled notes")
        self.assertIn('"reading": "more roasted, grilled notes"', self.prompts[1])
        self.assertIn("ONE READING", self.prompts[1])
        self.assertEqual(len(out["directions"]), 4)
        self.assertEqual(len(out["directions"][2]), 40)

    def test_a_specific_answer_carries_no_directions(self):
        out = self.ask({"question": "cysteine", "guided": True, "history": []}, ANSWER_NOW, MAP)
        self.assertNotIn("directions", out)
        self.assertNotIn("reading", out["brief"])

    def test_a_question_card_carries_no_reading_or_directions(self):
        out = self.ask({"question": "burger flavour", "guided": True, "history": []},
                       dict(TOPIC, reading="roasted notes", directions=["A b", "C d"]))
        self.assertIn("ask", out)
        self.assertNotIn("directions", out)

    def test_question_step_is_told_how_to_narrow_a_practical_request(self):
        self.ask({"question": "make my burger tastier", "guided": True, "history": []}, TOPIC)
        self.assertIn("make my burger tastier", self.prompts[0])
        self.assertIn("The goal: which flavour note", self.prompts[0])
        self.assertIn('"directions"', self.prompts[0])

    # --- beyond the graph ----------------------------------------------------------------------------------------
    def test_prompt_makes_the_graph_primary_not_closed(self):
        self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, MAP)
        p = self.prompts[0]
        self.assertIn("PRIMARY evidence", p)
        self.assertIn("not a closed dataset", p)
        self.assertIn("NO entity ID in brackets", p)
        self.assertNotIn("Use ONLY the supplied", p)

    def test_supplemented_answer_is_flagged_and_the_map_stays_graph_only(self):
        reply = dict(MAP, supplemented=True, supplement_note="Strecker degradation background",
                     stages={"Precursors": ["cysteine", "ribose", "glutathione"]})
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, reply)
        self.assertTrue(out["supplemented"])
        self.assertEqual(out["supplement_note"], "Strecker degradation background")
        self.assertEqual(out["source"], "knowledge_graph_plus_model")
        self.assertEqual(out["map"]["stages"]["Precursors"], ["cysteine", "ribose"])   # "glutathione" is not a record

    def test_graph_only_answer_is_not_flagged(self):
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, MAP)
        self.assertFalse(out["supplemented"])
        self.assertEqual(out["source"], "knowledge_graph_only")

    def test_no_graph_records_still_gets_an_answer_flagged_as_beyond_the_graph(self):
        reply = {"answer": "The Maillard reaction is... Next step: open a review.", "ingredient_question": False}
        out = self.ask({"question": "zzzz qqqq", "guided": True, "history": [], "skip": True}, reply)
        self.assertIn("Maillard", out["answer"])
        self.assertTrue(out["supplemented"])
        self.assertIsNone(out["map"])
        self.assertEqual(out["evidence"], [])

    def test_supplement_switch_restores_graph_only(self):
        os.environ["KG_ORACLE_SUPPLEMENT"] = "0"
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, dict(MAP, supplemented=True))
        self.assertIn("Use ONLY the supplied", self.prompts[0])
        self.assertNotIn("supplemented", out)

    # --- the off switch ------------------------------------------------------------------------------------------
    def test_off_switch_restores_the_previous_answer(self):
        os.environ["KG_ORACLE_GRAPH_FUNNEL"] = "0"
        out = self.ask({"question": "cysteine", "guided": True, "history": [], "skip": True}, MAP)
        self.assertEqual(out["answer"], MAP["answer"])
        self.assertNotIn("answer_detail", out)
        self.assertNotIn("at most 100 words", self.prompts[0])

    def test_model_call_budget_follows_the_switch(self):
        sizes = []
        client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: (sizes.append(kw["max_tokens"]),
                                 SimpleNamespace(content=[SimpleNamespace(type="text", text="x")]))[1]))

        class H:
            headers = {"Content-Length": "2", "X-KG-Session": "s" * 40}
            def _read_json_body(self): return {}
            def _send_json(self, obj, code=200): pass
        with patch.object(g, "source_label", lambda: "hosted_lightrag_graph"):
            for flag in ("1", "0"):
                os.environ["KG_ORACLE_GRAPH_FUNNEL"] = flag
                with patch.object(g, "dispatch", lambda a, b, s, reason: {"answer": reason("P")}):
                    g.handle(H(), "ask", client, "m")
        self.assertEqual(sizes, [2000, 3500])


if __name__ == "__main__":
    unittest.main()
