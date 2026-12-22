# Last updated: 2026-12-22 23:34 UTC · Claude (Fable 5.2) for Lior · A5: 3 tests on the restated short-answer rule (27 tests) · earlier 2026-12-21 23:42 UTC · Claude (Sonnet 5.5, advisory 2) · WiringTests (run_pilot, lanes, report, sheet_sync, lane_debug) · earlier 2026-12-21 23:29 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D94): tests for the improved local graph cell (graph_improved.py), on fakes only
"""Run:  /usr/local/bin/python3 benchmark/tests/test_graph_improved.py   (from anywhere). No network, no database, no key."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_graph_local as TG
from benchmark import evidence_cards as EC
from benchmark import graph_improved as GI
from benchmark import graph_local as G
from benchmark.fakes import FakeAnthropicClient, message, text_block

QUESTION = TG.QUESTION
PERSONA = "PERSONA-MARKER: a synthetic persona.\n\nHOW TO ANSWER\n- Be brief.\n\nTHIS PERSON'S OWN WORDS (their definitions, never evidence)\n- \"widget\": a synthetic term.\n- \"gizmo\": another.\n\nEND WITH YOUR OWN NOTE\n- A note.\n"
LABEL_REPLY = '{"label": "complementary", "reason": "different matrices, no contradiction"}'
ANSWER = "Short answer. [195] and [874, 999]\n\nMODEL NOTE\nA note."


def book():
    rows = {195: {"study_type": "experimental", "year": 2024, "journal": "J1", "main_claim": "Claim one.", "matrix": ["Pork analogue"], "method": ["GC-MS"]},
            874: {"study_type": "review", "year": 2020, "journal": "J2", "main_claim": "Claim two.", "matrix": [], "method": []}}
    return EC.CardBook.from_json(EC.book_to_json(rows))


def label_msg(text=LABEL_REPLY, **kw):
    return message([text_block(text)], input_tokens=kw.get("input_tokens", 3000), output_tokens=kw.get("output_tokens", 100))


def answer_msg(text=ANSWER):
    return message([text_block(text)], input_tokens=24071, output_tokens=3929)


class HelperTests(unittest.TestCase):
    def test_the_cell_has_its_own_id_and_validates_like_the_plain_cell(self):
        c = GI.ImprovedGraphCell()
        self.assertEqual((c.cell, c.kind), ("meatcode:meatcode:graph-improved:high", "graph-improved"))
        c.validate()
        self.assertEqual(G.GraphLocalCell().cell, "meatcode:meatcode:graph-curated:high")          # the plain cell is unchanged
        with self.assertRaises(ValueError):
            GI.ImprovedGraphCell(level="ultra").validate()

    def test_the_own_words_section_is_found_by_its_heading_and_taken_word_for_word_up_to_the_blank_line(self):
        block = GI.own_words_block(PERSONA)
        self.assertEqual(block, "THIS PERSON'S OWN WORDS (their definitions, never evidence)\n- \"widget\": a synthetic term.\n- \"gizmo\": another.")
        self.assertEqual(GI.own_words_block("HOW TO ANSWER\n- x\n"), "")
        self.assertEqual(GI.own_words_block(""), "")
        self.assertEqual(GI.own_words_block(None), "")

    def test_a_label_reply_must_be_json_with_an_allowed_label(self):
        self.assertEqual(GI.parse_label('Here: {"label": "Agree", "reason": "same result"} thanks'), ("agree", "same result"))
        for bad in ("no json here", '{"label": "maybe"}', '{"label": ', '{"reason": "x"}', '{"label": "single study"}'):
            with self.assertRaises(G.GraphError):
                GI.parse_label(bad)

    def test_the_user_turn_has_the_evidence_first_then_the_overview_then_the_own_words_and_the_question_last(self):
        papers = [{"id": 195, "title": "Paper one", "year": 2024, "passages": ["First passage."]}, {"id": 874, "title": "Paper two", "year": None, "passages": ["Second.", "Third."]}]
        cards = [book().card_for(p) for p in papers]
        text = GI.compose(papers, cards, [{"name": "E", "text": "entity text"}], [{"source": "A", "target": "B", "text": "rel text"}],
                          EC.overview_block(cards, "agree"), GI.own_words_block(PERSONA), QUESTION)
        order = ["<documents>", "[195] Paper one (2024)", "Study card: primary experimental study", "  - First passage.", "</documents>", "<graph_leads>", "EVIDENCE OVERVIEW",
                 "THIS PERSON'S OWN WORDS", "QUESTION\n" + QUESTION]
        pos = [text.index(s) for s in order]
        self.assertEqual(pos, sorted(pos))
        self.assertTrue(text.endswith("QUESTION\n" + QUESTION))
        self.assertIn("[874] Paper two\n  Study card: review (2020, J2).", text)
        self.assertEqual(text.count("<document>"), 2)
        self.assertIn("never evidence and never a source", text)
        no_own = GI.compose(papers, cards, [], [], "OVERVIEW", "", QUESTION)
        self.assertNotIn("RESTATED FROM YOUR INSTRUCTIONS", no_own)

    def test_the_short_answer_rule_is_found_in_the_prompt_text_and_taken_word_for_word(self):          # A5 (22 Dec, mock finding)
        prompt = "WHO IS ASKING\nA synthetic person.\n\nHOW TO ANSWER\n- give a short, usable answer first (two to four sentences), then the detail.\n- cite.\n"
        self.assertEqual(GI.short_answer_rule(prompt), "give a short, usable answer first (two to four sentences), then the detail.")
        self.assertEqual(GI.short_answer_rule("* Short answer FIRST, then the rest."), "Short answer FIRST, then the rest.")
        for none in (PERSONA, "", None, "- answer first, at length.", "- be short.\n- answer.\n- first things first."):       # the three words must be on ONE line
            self.assertEqual(GI.short_answer_rule(none), "", none)

    def test_the_rule_is_restated_after_the_own_words_and_just_before_the_question_only_when_there_is_one(self):
        papers = [{"id": 195, "title": "Paper one", "year": 2024, "passages": ["First passage."]}]
        cards = [book().card_for(p) for p in papers]
        text = GI.compose(papers, cards, [], [], "OVERVIEW", GI.own_words_block(PERSONA), QUESTION, "give a short answer first (two to four sentences).")
        tail = "RESTATED FROM YOUR INSTRUCTIONS, unchanged. This rule sets how your answer opens:\ngive a short answer first (two to four sentences).\n\nQUESTION\n" + QUESTION
        self.assertTrue(text.endswith(tail))
        self.assertLess(text.index("THIS PERSON'S OWN WORDS"), text.index("This rule sets how your answer opens"))
        self.assertEqual(text.count("RESTATED FROM YOUR INSTRUCTIONS"), 2)
        self.assertNotIn("This rule sets how your answer opens", GI.compose(papers, cards, [], [], "OVERVIEW", "", QUESTION))


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def adapter(self, responses, retr=None, sleep=lambda s: None, bk=None):
        client = FakeAnthropicClient(responses)
        return GI.ImprovedGraphAdapter(retr or TG.retriever()[0], TG.resolver(), client, GI.ImprovedGraphCell(), self.tmp / "raw", book=bk or book(),
                                       condenser=TG.FakeCondenser(), sleep=sleep), client

    def test_two_requests_go_out_the_label_call_then_the_answer_and_the_answer_sees_cards_overview_own_words_and_question(self):
        ad, client = self.adapter([label_msg(), answer_msg()])
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA, repetition=2)
        lab, ans = client.messages.requests
        self.assertEqual((lab["system"], lab["model"], lab["output_config"], lab["max_tokens"]), (GI.LABEL_SYSTEM, "claude-sonnet-5-5", {"effort": "low"}, GI.LABEL_MAX_TOKENS))
        self.assertIn("QUESTION\n" + QUESTION, lab["messages"][0]["content"])
        self.assertNotIn("tools", lab)
        self.assertEqual(ans["system"], PERSONA.strip())                                                  # the shared persona goes out unchanged, so its hash is every cell's
        self.assertEqual((ans["model"], ans["output_config"], ans["max_tokens"]), ("claude-sonnet-5-5", {"effort": "high"}, 16000))
        content = ans["messages"][0]["content"]
        self.assertIn("Study card: primary experimental study (2024, J1).", content)
        self.assertIn("Study card: study details not recorded.", content)                                 # paper 275 is not in the table
        self.assertIn("Agreement across the papers: complementary (different matrices, no contradiction).", content)
        self.assertIn("Evidence tier: moderate.", content)
        self.assertLess(content.index("EVIDENCE OVERVIEW"), content.index("THIS PERSON'S OWN WORDS"))
        self.assertTrue(content.endswith("QUESTION\n" + QUESTION))
        self.assertEqual((rec.cell_id, rec.status, rec.repetition, rec.level), ("meatcode:meatcode:graph-improved:high", "ok", 2, "high"))

    def test_the_record_adds_the_label_call_to_the_cost_and_says_what_the_cell_did_in_its_settings(self):
        ad, _ = self.adapter([label_msg(), answer_msg()])
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA)
        self.assertEqual(rec.cost_usd["total"], round(0.087432 + 0.007, 6))
        self.assertEqual(rec.usage, {"input_tokens": 24071, "output_tokens": 3929})                       # the answer's own usage; the label call is in the cost
        imp = rec.settings["improved"]
        self.assertEqual((imp["agreement_label"], imp["evidence_tier"], imp["label_call"], imp["retry_step"], imp["own_words_found"]), ("complementary", "moderate", True, False, True))
        self.assertEqual(imp["card_table_sha256"], book().sha256)
        self.assertEqual((imp["overview"]["papers"], imp["overview"]["not_recorded"]), (3, 1))
        self.assertEqual(rec.settings["cell"], "graph-improved")
        self.assertEqual(rec.settings["source_ids_in_order"], [195, 874, 275])
        self.assertEqual([s.cited for s in rec.sources], [True, True, False])
        self.assertTrue(any("D94" in n for n in rec.notes))
        self.assertTrue(any("details not recorded" in n for n in rec.notes))
        self.assertNotIn("hs-spme", json.dumps(rec.settings))

    def test_one_paper_is_a_single_study_by_count_and_makes_no_label_call(self):
        store = TG.FakeStore(chunks=[TG.chunk("c1", "SAFE found more compounds.")])
        ad, client = self.adapter([answer_msg("Answer [195].")], retr=TG.retriever(store)[0])
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA)
        self.assertEqual(len(client.messages.requests), 1)
        self.assertEqual((rec.settings["improved"]["agreement_label"], rec.settings["improved"]["evidence_tier"], rec.settings["improved"]["label_call"]), ("single study", "limited", False))
        self.assertEqual(rec.cost_usd["total"], 0.087432)

    def test_no_retrieved_paper_is_very_uncertain_and_still_makes_no_label_call(self):
        ad, client = self.adapter([answer_msg("Nothing found.")], retr=TG.retriever(TG.FakeStore(), TG.FakeTools())[0])
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA)
        self.assertEqual(len(client.messages.requests), 1)
        self.assertEqual((rec.settings["improved"]["agreement_label"], rec.settings["improved"]["evidence_tier"]), ("no papers", "very uncertain"))
        self.assertIn("Evidence tier: very uncertain.", client.messages.requests[0]["messages"][0]["content"])

    def test_a_label_reply_that_is_not_json_marks_the_answer_failed_and_the_answer_request_is_never_sent(self):
        ad, client = self.adapter([label_msg("I think they agree.")])
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA)
        self.assertEqual(rec.status, "failed")
        self.assertIn("Evidence preparation failed: GraphError", rec.errors[0])
        self.assertEqual(len(client.messages.requests), 1)

    def test_a_label_call_that_errors_is_retried_when_transient_and_fails_the_answer_otherwise(self):
        class Overloaded(Exception):
            status_code = 529
        slept = []
        ad, client = self.adapter([Overloaded("busy"), label_msg(), answer_msg()], sleep=slept.append)
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA)
        self.assertEqual((rec.status, slept, len(client.messages.requests)), ("ok", [2.0], 3))
        ad, client = self.adapter([RuntimeError("bad request")])
        rec = ad.answer(run_id="r2", question_id="q1", question_text=QUESTION, system_text=PERSONA)
        self.assertEqual((rec.status, len(client.messages.requests)), ("failed", 1))
        self.assertIn("RuntimeError", rec.errors[0])

    def test_there_is_no_code_check_and_no_retry_inside_the_answer_step_a_long_answer_is_sent_back_as_it_is(self):
        long = "One. Two. Three. Four. Five. Six. Seven. [195]"
        ad, client = self.adapter([label_msg(), answer_msg(long)])
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA)
        self.assertEqual((rec.status, rec.answer_text, len(client.messages.requests)), ("ok", long, 2))

    def test_a_persona_without_an_own_words_section_is_noted_and_nothing_is_restated(self):
        ad, client = self.adapter([label_msg(), answer_msg()])
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text="PERSONA-MARKER only.")
        self.assertFalse(rec.settings["improved"]["own_words_found"])
        self.assertFalse(rec.settings["improved"]["short_answer_rule_restated"])
        self.assertNotIn("RESTATED FROM YOUR INSTRUCTIONS", client.messages.requests[1]["messages"][0]["content"])
        self.assertTrue(any("no section of the person's own words" in n for n in rec.notes))

    def test_a_prompt_with_the_short_answer_rule_gets_it_restated_in_the_answer_request_and_the_record_says_so(self):      # A5
        prompt = PERSONA.replace("- Be brief.", "- Give a short answer first (two to four sentences), then the detail.")
        ad, client = self.adapter([label_msg(), answer_msg()])
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=prompt)
        user = client.messages.requests[1]["messages"][0]["content"]
        self.assertIn("This rule sets how your answer opens:\nGive a short answer first (two to four sentences), then the detail.\n\nQUESTION\n" + QUESTION, user)
        self.assertEqual(client.messages.requests[1]["system"].strip(), prompt.strip())                              # the persona goes out unchanged: same hash as every other cell
        self.assertNotIn("This rule sets how your answer opens", client.messages.requests[0]["messages"][0]["content"])      # not in the label call
        self.assertTrue(rec.settings["improved"]["short_answer_rule_restated"])

    def test_a_synthetic_paper_gets_the_not_recorded_card_even_if_its_id_were_in_the_table(self):
        store = TG.FakeStore(chunks=[TG.chunk("c1", "SAFE", fp="doi-" + "d" * 20 + ".txt")])
        ad, client = self.adapter([answer_msg("Answer [900001].")], retr=TG.retriever(store)[0])
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA)
        self.assertIn("Study card: study details not recorded.", client.messages.requests[0]["messages"][0]["content"])
        self.assertEqual(rec.settings["retrieval"]["papers_not_in_corpus_table"], 1)

    def test_a_condenser_failure_still_sends_nothing(self):
        retr, store = TG.retriever()
        ad = GI.ImprovedGraphAdapter(retr, TG.resolver(), FakeAnthropicClient([]), GI.ImprovedGraphCell(), self.tmp / "raw", book=book(),
                                     condenser=TG.FakeCondenser(error=TG.CondenserError("no terms")))
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION)
        self.assertEqual((rec.status, ad.client.messages.requests, store.calls), ("failed", [], []))

    def test_the_scorer_reads_the_record_like_any_meatcode_record(self):
        from benchmark import score_run
        ad, _ = self.adapter([label_msg(), answer_msg()])
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA).to_json()
        self.assertEqual([v.id for v in score_run.source_views(rec)], ["195", "874", "275"])

    def test_the_plain_adapter_is_unchanged_by_the_hooks_it_sends_one_request_and_no_overview(self):
        client = FakeAnthropicClient([answer_msg()])
        plain = G.GraphLocalAdapter(TG.retriever()[0], TG.resolver(), client, G.GraphLocalCell(), self.tmp / "raw2", condenser=TG.FakeCondenser())
        rec = plain.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA)
        self.assertEqual((rec.cell_id, rec.cost_usd["total"], len(client.messages.requests)), ("meatcode:meatcode:graph-curated:high", 0.087432, 1))
        self.assertNotIn("EVIDENCE OVERVIEW", client.messages.requests[0]["messages"][0]["content"])
        self.assertNotIn("improved", rec.settings)


class WiringTests(unittest.TestCase):
    """D94: the improved cell as the 13th cell of run 1, through the runner's own functions (dry: fakes, no database, no network)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def pilot(self, argv):
        import contextlib
        import io
        from benchmark import run_pilot
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run_pilot.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_the_spec_estimate_arm_settings_and_lane_of_the_cell(self):
        from benchmark import lanes, run_pilot
        (c,) = run_pilot.parse_cells("local:graph-improved:high")
        self.assertIsInstance(c, GI.ImprovedGraphCell)
        self.assertEqual((c.cell, run_pilot.estimate(c), run_pilot.arm_vendor(c)), ("meatcode:meatcode:graph-improved:high", GI.ESTIMATE_USD, ("meatcode", "meatcode")))
        self.assertGreater(GI.ESTIMATE_USD, G.ESTIMATE_USD)
        self.assertEqual(run_pilot.settings_of(c)["cell"], "graph-improved")
        self.assertEqual(lanes.provider_lane(c), "local:graph-improved")
        with self.assertRaises(ValueError):
            run_pilot.parse_cells("local:graph-nothing:high")
        names = [n for n, _ in run_pilot.env_report([c], langfuse=False, judge=False, oracle_env=Path("/nonexistent"), environ={})]
        self.assertIn(G.ENV_GRAPH_DSN, names)
        self.assertIn(G.ENV_SOURCES_DSN, names)

    def test_a_dry_run_of_the_cell_answers_with_cards_and_the_fake_label_and_records_the_improved_settings(self):
        out = self.tmp / "run"
        code, _, err = self.pilot(["--cells", "local:graph-improved:high", "--no-langfuse", "--out", str(out), "--run-id", "tp"])
        self.assertEqual((code, err), (0, ""))
        rows = [json.loads(x) for x in (out / "answers.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual((r["cell_id"], r["status"]), ("meatcode:meatcode:graph-improved:high", "ok"))
            imp = r["settings"]["improved"]
            self.assertEqual((imp["agreement_label"], imp["label_call"], imp["retry_step"]), ("complementary", False, False))
            self.assertEqual(imp["overview"]["papers"], 2)

    def test_the_live_builder_stops_naming_the_card_table_when_it_is_missing_and_builds_the_adapter_when_it_is_there(self):
        from benchmark import run_pilot
        (c,) = run_pilot.parse_cells("local:graph-improved:high")
        env = {G.ENV_GRAPH_DSN: "g", G.ENV_SOURCES_DSN: "s", "BENCHMARK_DEEPINFRA_API_KEY": "k", GI.ENV_CARDS_FILE: str(self.tmp / "nope.json")}

        class Conn:
            def cursor(self):
                return self

            def execute(self, *a):
                pass

            def fetchall(self):
                return []

            def close(self):
                pass
        kw = dict(live=True, client=object(), condenser=None, raw=self.tmp / "raw", connect=lambda dsn, what: Conn(), tools=object())
        with self.assertRaises(run_pilot.VendorError) as cm:
            run_pilot.build_graph_adapter(c, environ=env, **kw)
        self.assertIn("nope.json", str(cm.exception))
        path = self.tmp / "cards.json"
        path.write_text(EC.book_to_json({1: {"study_type": "review", "year": 2020}}), encoding="utf-8")
        ad = run_pilot.build_graph_adapter(c, environ=dict(env, **{GI.ENV_CARDS_FILE: str(path)}), **kw)
        self.assertIsInstance(ad, GI.ImprovedGraphAdapter)
        self.assertEqual(ad.book.sha256, EC.CardBook.load(path).sha256)

    def test_the_default_card_table_is_under_the_private_graph_folder_and_the_env_name_overrides_it(self):
        self.assertTrue(str(GI.cards_path({})).endswith("benchmark/private/graph/cards/evidence_cards_v1.json"))
        self.assertEqual(GI.cards_path({GI.ENV_CARDS_FILE: "/x/y.json"}), Path("/x/y.json"))
        with self.assertRaises(G.GraphError):
            GI.load_book({GI.ENV_CARDS_FILE: str(self.tmp / "missing.json")})
        bad = self.tmp / "bad.json"
        bad.write_text(json.dumps({"version": "cards-v0", "cards": {}}), encoding="utf-8")
        with self.assertRaises(G.GraphError):
            GI.load_book({GI.ENV_CARDS_FILE: str(bad)})

    def test_the_report_the_sheet_and_the_diagnosis_know_the_cell(self):
        from benchmark import lane_debug, report, sheet_sync
        cid = "meatcode:meatcode:graph-improved:high"
        self.assertEqual(report.cell_label(cid), "MeatCODE graph, improved (local)")
        self.assertTrue(sheet_sync._is_condensed(cid))
        self.assertFalse(sheet_sync._is_condensed("meatcode:meatcode:graph:high"))
        self.assertEqual(lane_debug.kind_of(cid), "graph-improved")


class ConnectCheckTests(unittest.TestCase):
    def test_the_card_table_check_is_dry_pass_live_fail_when_missing_warn_without_extraction_and_pass_with_it(self):
        from benchmark import connect
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp, ignore_errors=True))
        self.assertEqual(connect.check_cards_table(False)[0][1], connect.PASS)
        env = {GI.ENV_CARDS_FILE: str(tmp / "missing.json")}
        name, level, detail = connect.check_cards_table(True, environ=env)[0]
        self.assertEqual((name, level), ("card table", connect.FAIL))
        self.assertIn("missing.json", detail)
        plain = tmp / "plain.json"
        plain.write_text(EC.book_to_json({1: {"study_type": "review"}, 2: {"study_type": None}}), encoding="utf-8")
        name, level, detail = connect.check_cards_table(True, environ={GI.ENV_CARDS_FILE: str(plain)})[0]
        self.assertEqual(level, connect.WARN)
        self.assertIn("2 cards, 1 with study details", detail)
        full = tmp / "full.json"
        full.write_text(EC.book_to_json({1: {"study_type": "review"}}, {1: {"sample": {"quote": "n = 3"}, "replicates": None}}), encoding="utf-8")
        self.assertEqual(connect.check_cards_table(True, environ={GI.ENV_CARDS_FILE: str(full)})[0][1], connect.PASS)

    def test_the_lane_of_the_improved_cell_gets_the_card_table_check_in_the_dry_preflight(self):
        import contextlib
        from benchmark import connect, run_pilot
        cells = run_pilot.parse_cells("local:graph-improved:high")
        with contextlib.ExitStack() as st:
            lanes = connect.check_lanes(cells, live=False, stack=st, judge=False)
        (lc,) = [x for x in lanes if x.lane == "local:graph-improved"]
        self.assertIn("card table", [n for n, _, _ in lc.checks])
        self.assertIn("graph store", [n for n, _, _ in lc.checks])


class HygieneTests(unittest.TestCase):
    def test_the_module_holds_no_address_key_or_persona_wording(self):
        text = Path(GI.__file__).read_text(encoding="utf-8")
        for bad in ("postgres://", "postgresql://", "sk-", "neon.tech", "blood note", "tallow", "senior R&D"):
            self.assertNotIn(bad, text)


if __name__ == "__main__":
    unittest.main(verbosity=1)
