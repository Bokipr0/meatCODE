# Last updated: 2026-12-01 19:30 UTC · Claude (Opus 5.5) · + the classic 'what are you looking for?' check (type options kept, also with no records); ask replies carry action/asked/max. Prior: 2026-12-01 UTC · graph-aware question funnel + short answers in the Graph Oracle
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
        self.assertIn("branches that these records actually contain", p)
        self.assertIn('action "clarify"', p)
        self.assertIsNone(out["answer"])
        self.assertEqual(out["ask"]["question"], ASK["question"])
        self.assertEqual((out["ask"]["action"], out["ask"]["asked"], out["ask"]["max"]), ("ask", 1, 2))

    def test_options_are_only_branches_present_in_the_graph(self):
        out = self.ask({"question": "meaty sulfur notes from cysteine or thiamine", "guided": True, "history": []}, ASK)
        self.assertEqual(out["ask"]["options"], ["Cysteine", "Thiamine"])          # "Bacon" has no record: dropped

    def test_a_question_without_two_graph_branches_becomes_an_answer(self):
        bad = dict(ASK, options=["Bacon", "Chicken fat", "Cysteine"])             # only one option is in the graph
        out = self.ask({"question": "meaty notes from cysteine", "guided": True, "history": []}, bad, MAP)
        self.assertNotIn("ask", out)
        self.assertEqual(out["answer"], SHORT)
        self.assertEqual(len(self.prompts), 2)

    def test_budget_is_two_questions_and_parameters_are_still_read(self):
        out = self.ask({"question": "cysteine", "guided": True, "history": self.asks(2)}, ASK, MAP)
        self.assertNotIn("ask", out)
        self.assertEqual(out["brief"]["parameters"][0]["value"], "meaty")         # the decision call still ran
        self.assertEqual(len(self.prompts), 2)

    def test_one_question_asked_still_allows_a_second(self):
        out = self.ask({"question": "meaty notes", "guided": True, "history": self.asks(1)}, ASK)
        self.assertIn("ask", out)
        self.assertIn("1 of 2", self.prompts[0])

    def test_no_graph_records_still_allows_the_what_are_you_looking_for_check(self):
        out = self.ask({"question": "zzzz qqqq", "guided": True, "history": []}, CLARIFY)
        self.assertIn("- (no records found)", self.prompts[0])
        self.assertEqual(out["ask"]["options"], CLARIFY["options"])
        self.assertEqual(out["ask"]["action"], "clarify")

    def test_no_graph_records_and_a_branch_question_means_answer(self):
        out = self.ask({"question": "zzzz qqqq", "guided": True, "history": []}, dict(ASK, params=[]))
        self.assertNotIn("ask", out)
        self.assertIn("no matching evidence", out["answer"])

    def test_clarify_keeps_its_question_type_options(self):
        out = self.ask({"question": "tell me about cysteine", "guided": True, "history": []}, CLARIFY)
        self.assertEqual(out["ask"]["options"], ["Compound lookup", "Formulation help", "Analytical method", "Research landscape"])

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
