# Last updated: 2026-12-29 22:49 UTC · Claude (Opus 5.6, advisory 2) for Lior · the database reader is checked on both routes · earlier 2026-12-21 23:30 UTC · Claude (Sonnet 5.5, advisory) · D95: the answer contract (class Contract) · earlier 2026-12-21 23:16 UTC: NEW (D92): the Graph Oracle cites numbered corpus papers
"""Run:  python3 tests/test_graph_oracle_citations.py

D92: the Graph Oracle's answer used to cite graph labels ("[SAFE-SPME]") and its reply listed concepts, never papers. With
numbered paper citations the retrieved passages and relations are resolved to corpus papers, the answer cites [paper number],
and the reply carries `references`. On for token-gated benchmark requests by default, for everyone with
KG_ORACLE_PAPER_CITATIONS=1, never with 0; the page's own requests are unchanged by default. The model, the retrieval and the
corpus reader are stand-ins; nothing leaves the machine.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
spec = importlib.util.spec_from_file_location("graph_oracle_citations_t", ROOT / "server/graph_oracle.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
import graph_papers as gp

DOI_A, DOI_B = "10.1000/alpha.1", "10.1000/beta.2"
HASH_A, HASH_B = "doi-%s.txt" % gp.doi_hash(DOI_A), "doi-%s.txt" % gp.doi_hash(DOI_B)
HASH_UNKNOWN = "doi-" + "cd" * 10 + ".txt"
SESSION = "tester-session-capability-0123456789"
KEY = "k" * 48


def corpus(sql, params=()):
    if "FROM source_pdfs" in sql:
        return []
    return [{"id": 195, "title": "Alpha paper on thiols", "year": 2020, "journal": "J. A", "doi": DOI_A, "url": None},
            {"id": 874, "title": "Beta paper on lipids", "year": 2021, "journal": None, "doi": DOI_B, "url": None}]


def node(name, kind="compound"):
    return dict(id=name, name=name, type=kind, description=name + " is a thing", source_ids=["doc-aa-chunk-001", "doc-aa-chunk-002"],
                evidence_state="extracted", papers=[HASH_A, HASH_B, HASH_UNKNOWN])


def selection(**override):
    """What retrieval hands to build(): two entities, one relation, two passages (alpha, and a document the corpus lacks)."""
    out = dict(nodes=[node("Cysteine"), node("Thiol")],
               edges=[dict(id="Cysteine-Thiol", source="Cysteine", target="Thiol", description="Cysteine gives thiols on heating",
                           keywords="k", source_ids=["doc-aa-chunk-009"], evidence_state="extracted", directed=False)],
               feedback=[], retrieval="lightrag_query",
               passages=[dict(paper=HASH_A, text="PASSAGE-ALPHA thiols form from cysteine"),
                         dict(paper=HASH_UNKNOWN, text="PASSAGE-UNKNOWN a document outside the corpus table")],
               relation_files={"Cysteine-Thiol": [HASH_B]})
    out.update(override)
    return out


def model_reply(answer="Cysteine gives thiols [195]. Lipids add notes [874, 900001]. Not shown [4242]. Graph label [Cysteine].", **extra):
    reply = {"answer": answer, "ingredient_question": True, "focus": "Reactions", "title": "t",
             "stages": {"Precursors": ["Cysteine"], "Volatiles": ["Thiol"]}, "relation_ids": ["Cysteine-Thiol"]}
    reply.update(extra)
    return json.dumps(reply)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"KG_ORACLE_REMOTE_URL": "https://example.invalid", "KG_ORACLE_REMOTE_API_KEY": KEY,
                                           "KG_ORACLE_STATE_DIR": self.tmp.name, "KG_ORACLE_SUPPLEMENT": "0"})
        self.env.start()
        os.environ.pop("KG_ORACLE_PAPER_CITATIONS", None)
        self.saved_rows, self.prompts = g.PAPER_ROWS, []
        g.PAPER_ROWS = corpus
        gp.forget()
        self.patches = [patch.object(g, "find_evidence", lambda wanted, feedback: selection()),
                        patch.object(g, "graph_version", lambda: "v1")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        g.PAPER_ROWS = self.saved_rows
        gp.forget()
        self.env.stop()
        self.tmp.cleanup()

    def model(self, text=None):
        def call(prompt, files=None):
            self.prompts.append(prompt)
            return g.ModelText(text or model_reply())
        return call

    def build(self, **kw):
        return g.build("How do roasted notes form?", "owner-" + "x" * 30, self.model(kw.pop("text", None)), **kw)


class Switch(Base):
    def test_who_gets_numbered_citations(self):
        cases = [(None, False, False), (None, True, True), ("benchmark", False, False), ("benchmark", True, True), ("1", False, True), ("1", True, True),
                 ("0", False, False), ("0", True, False), ("", True, True), ("garbage", True, True), ("garbage", False, False), (" 1 ", False, True)]
        for value, bench, want in cases:
            with patch.dict(os.environ, {} if value is None else {"KG_ORACLE_PAPER_CITATIONS": value}):
                if value is None:
                    os.environ.pop("KG_ORACLE_PAPER_CITATIONS", None)
                self.assertEqual(g.paper_citations_on(bench), want, (value, bench))
        self.assertFalse(g.paper_citations_on())


class Prompt(Base):
    def test_the_model_is_given_numbered_papers_with_their_excerpts_and_told_to_cite_the_number(self):
        self.build(cite_papers=True)
        prompt = self.prompts[-1]
        self.assertIn("graph.papers, when present, are the numbered papers", prompt)
        self.assertIn("cite the supporting paper by its number in square brackets, for example [195]", prompt)
        self.assertNotIn("cite entity IDs in square brackets", prompt)        # not in the answer rule, not in the style
        self.assertNotIn("graph.passages", prompt)
        data = json.loads(prompt[prompt.rindex('{"question"'):])
        papers = {p["id"]: p for p in data["graph"]["papers"]}
        self.assertEqual(list(papers), [195, 900001, 874])                    # passage papers in order, then a paper only a relation rests on
        self.assertEqual(papers[195]["title"], "Alpha paper on thiols")
        self.assertEqual(papers[195]["passages"], ["PASSAGE-ALPHA thiols form from cysteine"])
        self.assertEqual(papers[874]["passages"], [])
        self.assertEqual(data["graph"]["edges"][0]["paper_ids"], [874])
        self.assertNotIn("passages", data["graph"])

    def test_hashed_file_names_and_chunk_ids_stay_out_of_the_prompt(self):
        self.build(cite_papers=True)
        prompt = self.prompts[-1]
        for text in (HASH_A, HASH_B, HASH_UNKNOWN, "doc-aa-chunk-001", "doc-aa-chunk-009", "source_ids"):
            self.assertNotIn(text, prompt, text)

    def test_the_synthetic_document_is_named_as_not_in_the_corpus_table(self):
        self.build(cite_papers=True)
        self.assertIn("(document not in the corpus table) doi-cdcdcdcd", self.prompts[-1])

    def test_without_the_switch_the_prompt_is_the_old_one(self):
        out = self.build()
        prompt = self.prompts[-1]
        self.assertIn("graph.passages, when present, are excerpts", prompt)
        self.assertIn("cite entity IDs in square brackets", prompt)
        self.assertNotIn("graph.papers", prompt)
        self.assertIn(HASH_A, prompt)                                         # the old prompt carried the hashed names (and the model could not use them)
        self.assertNotIn("citation_style", out)
        self.assertNotIn("references", out)
        self.assertNotIn("relations", out)

    def test_the_paper_versions_of_the_style_and_the_supplement_rule_really_differ(self):
        self.assertNotEqual(g.GRAPH_ANSWER_STYLE_PAPERS, g.GRAPH_ANSWER_STYLE)
        self.assertNotIn("cite entity IDs", g.GRAPH_ANSWER_STYLE_PAPERS)
        self.assertIn("cite the supporting paper by its number", g.GRAPH_ANSWER_STYLE_PAPERS)
        self.assertNotEqual(g.SUPPLEMENT_RULE_PAPERS, g.SUPPLEMENT_RULE)
        self.assertIn("NO paper number in brackets", g.SUPPLEMENT_RULE_PAPERS)
        self.assertNotIn("NO entity ID in brackets", g.SUPPLEMENT_RULE_PAPERS)

    def test_with_the_supplement_on_the_paper_wording_is_used_too(self):
        with patch.dict(os.environ, {"KG_ORACLE_SUPPLEMENT": "1"}):
            self.build(cite_papers=True)
            self.assertIn("NO paper number in brackets", self.prompts[-1])
            self.assertNotIn("NO entity ID in brackets", self.prompts[-1])
            self.build()
            self.assertIn("NO entity ID in brackets", self.prompts[-1])


class Reply(Base):
    def test_references_list_the_papers_with_what_cites_them(self):
        out = self.build(cite_papers=True)
        self.assertEqual(out["citation_style"], "papers")
        refs = {r["id"]: r for r in out["references"]}
        self.assertEqual(list(refs), [195, 900001, 874])
        a = refs[195]
        self.assertEqual((a["title"], a["year"], a["journal"], a["doi"], a["url"], a["synthetic"], a["cited"], a["relations"]),
                         ("Alpha paper on thiols", 2020, "J. A", DOI_A, "https://doi.org/" + DOI_A, False, True, []))
        self.assertEqual((refs[874]["cited"], refs[874]["relations"]), (True, ["Cysteine-Thiol"]))
        self.assertTrue(refs[900001]["synthetic"])
        self.assertTrue(refs[900001]["title"].startswith("(document not in the corpus table)"))
        self.assertEqual(out["relations"], [dict(id="Cysteine-Thiol", source="Cysteine", target="Thiol", paper_ids=[874])])

    def test_a_cited_number_the_model_was_never_shown_is_reported(self):
        out = self.build(cite_papers=True)
        self.assertEqual(out["references_check"], dict(cited=[195, 874, 900001], not_retrieved=[4242]))   # a graph label in brackets is not a number

    def test_the_excerpts_go_back_only_when_asked(self):
        plain = self.build(cite_papers=True)
        self.assertTrue(all("passages" not in r for r in plain["references"]))
        self.assertNotIn("PASSAGE-ALPHA", json.dumps(plain))                   # as before: the reply never carries passage text
        shown = self.build(cite_papers=True, show_passages=True)
        refs = {r["id"]: r for r in shown["references"]}
        self.assertEqual(refs[195]["passages"], ["PASSAGE-ALPHA thiols form from cysteine"])
        self.assertEqual(refs[874]["passages"], [])

    def test_the_entity_list_and_the_map_are_the_same_as_without_the_switch(self):
        old, new = self.build(), self.build(cite_papers=True)
        self.assertEqual(old["evidence"], new["evidence"])
        for key in ("stages", "title", "focus"):
            self.assertEqual(old["map"][key], new["map"][key])
        self.assertEqual([e["id"] for e in old["map"]["edges"]], [e["id"] for e in new["map"]["edges"]])

    def test_the_detail_after_the_marker_counts_as_cited(self):
        text = model_reply(answer="Short answer [195]. Next step: do it. %s Detail with lipids [874]." % g.DETAIL_MARKER)
        with patch.dict(os.environ, {"KG_ORACLE_GRAPH_FUNNEL": "1"}):
            out = self.build(cite_papers=True, text=text)
        self.assertEqual(out["references_check"]["cited"], [195, 874])

    def test_a_relation_with_many_papers_keeps_a_few_and_relation_only_papers_are_capped(self):
        many = {"link-%d" % i: ["doi-%s.txt" % ("%020x" % i)] for i in range(g.RELATION_ONLY_MAX + 8)}
        edges = [dict(id=k, source="Cysteine", target="Thiol", description="d", keywords="", source_ids=[], evidence_state="extracted", directed=False) for k in many]
        many["Cysteine-Thiol"] = ["doi-%s.txt" % ("%020x" % (1000 + i)) for i in range(g.RELATION_PAPERS_MAX + 4)]
        edges.append(dict(id="Cysteine-Thiol", source="Cysteine", target="Thiol", description="d", keywords="", source_ids=[], evidence_state="extracted", directed=False))
        found = g.paper_evidence(selection(edges=edges, passages=[]), many)
        self.assertEqual(len(found["papers"]), g.RELATION_ONLY_MAX)
        self.assertNotIn("Cysteine-Thiol", found["relations"])               # the budget was spent before this link's turn
        one = g.paper_evidence(selection(edges=edges[-1:], passages=[]), {"Cysteine-Thiol": many["Cysteine-Thiol"]})
        self.assertEqual(len(one["relations"]["Cysteine-Thiol"]), g.RELATION_PAPERS_MAX)   # one link keeps a few of its papers, in order
        self.assertEqual(len(one["papers"]), g.RELATION_PAPERS_MAX)


class Fallbacks(Base):
    def old_style(self, out):
        self.assertEqual(out["citation_style"], "entities")
        self.assertNotIn("references", out)
        self.assertIn("graph.passages, when present, are excerpts", self.prompts[-1])
        self.assertTrue(out["answer"])

    def test_no_database_reader_keeps_entity_citations_without_a_word_in_the_log(self):
        g.PAPER_ROWS = None
        errors = []
        with patch.object(sys, "stderr", new=SimpleNamespace(write=lambda text: errors.append(text))):
            self.old_style(self.build(cite_papers=True))
        self.assertEqual(errors, [])                                         # not configured is not a fault

    def test_a_database_that_fails_keeps_entity_citations_and_never_breaks_the_answer(self):
        def down(sql, params=()):
            raise RuntimeError("password authentication failed for user x")
        g.PAPER_ROWS = down
        with patch.object(sys, "stderr", new=SimpleNamespace(write=lambda text: errors.append(text))) as _:
            errors = []
            self.old_style(self.build(cite_papers=True))
        self.assertTrue(any("paper citations unavailable: RuntimeError" in e for e in errors))
        self.assertFalse(any("password" in e for e in errors))                # the reason is the type only, never the message

    def test_nothing_resolvable_keeps_entity_citations(self):
        with patch.object(g, "find_evidence", lambda wanted, feedback: selection(passages=[], relation_files={})):
            self.old_style(self.build(cite_papers=True))

    def test_passages_without_a_document_name_are_no_papers(self):
        with patch.object(g, "find_evidence", lambda wanted, feedback: selection(passages=[dict(paper="", text="x"), dict(paper="unknown_source", text="y")],
                                                                                 relation_files={})):
            self.old_style(self.build(cite_papers=True))


class Retrieval(Base):
    """The search's own records: the documents each link rests on are read from LightRAG's reply, not invented."""
    FOUND = {"entities": [{"entity_name": "Cysteine", "entity_type": "compound", "description": "d", "source_id": "c1", "file_path": "/in/" + HASH_A},
                          {"entity_name": "Thiol", "entity_type": "compound", "description": "d", "source_id": "c1", "file_path": "/in/" + HASH_A}],
             "relationships": [{"src_id": "Cysteine", "tgt_id": "Thiol", "description": "gives", "keywords": "k", "source_id": "c9",
                                "file_path": "/in/%s<SEP>%s<SEP>unknown_source<SEP>" % (HASH_B, "275.tei.xml")},
                               {"src_id": "Thiol", "tgt_id": "Cysteine", "description": "again"}],      # the same pair twice, no document named
             "chunks": [{"content": "PASSAGE-ALPHA text", "file_path": "/in/" + HASH_A}]}

    def setUp(self):
        super().setUp()
        for p in self.patches:
            p.stop()
        self.patches = [patch.object(g, "lightrag_context", lambda question, strict=False: self.FOUND),
                        patch.object(g, "remote_records", lambda *a, **k: {}), patch.object(g, "graph_version", lambda: "v1")]
        for p in self.patches:
            p.start()

    def test_select_lean_keeps_the_documents_of_each_link(self):
        found = g.select_lean("q", [])
        self.assertEqual(found["relation_files"], {"Cysteine-Thiol": [HASH_B, "275.tei.xml", "unknown_source"]})   # names only; the resolver drops the placeholder
        self.assertEqual([e["id"] for e in found["edges"]], ["Cysteine-Thiol"])
        self.assertEqual(found["passages"], [dict(paper=HASH_A, text="PASSAGE-ALPHA text")])

    def test_the_old_prompt_does_not_carry_the_link_documents(self):
        self.build()
        self.assertNotIn("relation_files", self.prompts[-1])
        self.assertNotIn(HASH_B, self.prompts[-1].replace(HASH_A, ""))

    def test_from_the_search_to_the_reply_a_link_that_rests_on_other_papers_adds_them(self):
        out = g.dispatch("ask", {"question": "How do roasted notes form?", "_paper_citations": True}, SESSION, self.model())
        refs = {r["id"]: r for r in out["references"]}
        self.assertEqual(list(refs), [195, 874, 900001])               # the passage's paper, then the link's two (the corpus has no number 275: synthetic)
        self.assertEqual(out["relations"], [dict(id="Cysteine-Thiol", source="Cysteine", target="Thiol", paper_ids=[874, 900001])])
        self.assertEqual((refs[195]["relations"], refs[874]["relations"]), ([], ["Cysteine-Thiol"]))
        self.assertTrue(refs[900001]["synthetic"])
        self.assertIn("275.tei.xml", refs[900001]["title"])


class Numbers(unittest.TestCase):
    def test_which_brackets_are_paper_numbers(self):
        self.assertEqual(g.cited_numbers("a [195] b [195, 874] c [12;13] d [ 7 ]"), {195, 874, 12, 13, 7})
        for text in ("[Reaction]", "[12a]", "(195)", "[1.5]", "[]", "[SAFE-SPME][Aroma Profile]", "", None, "[12345678]"):
            self.assertEqual(g.cited_numbers(text), set(), text)


class Fake:
    """A request handler as graph_oracle.handle() sees it."""
    close_connection = False

    def __init__(self, body, benchmark=False):
        self._body, self._bench, self.sent = body, benchmark, []
        self.headers = {"Content-Length": str(len(json.dumps(body))), "X-KG-Session": SESSION}

    def _read_json_body(self):
        return self._body

    def _benchmark_request(self):
        return self._bench

    def _send_json(self, payload, status=200):
        self.sent.append((status, payload))


class Client:
    def __init__(self):
        self.calls = []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=model_reply())], stop_reason="end_turn", model=kw.get("model"),
                               usage=SimpleNamespace(input_tokens=5, output_tokens=6))


class HandleTools(Base):
    def ask(self, body, benchmark=False, **env):
        with patch.dict(os.environ, env):
            handler, self.client = Fake(body, benchmark), Client()
            g.handle(handler, "ask", self.client, "claude-sonnet-5-5")
        (status, payload), = handler.sent
        self.assertEqual(status, 200, payload)
        return payload

    def bm(self):
        return {"question": "How do roasted notes form?", "benchmark": dict(cell="graph", run_id="run-1", system_extra="PERSONA")}


class Handle(HandleTools):
    def test_the_page_gets_the_old_reply_by_default(self):
        out = self.ask({"question": "How do roasted notes form?"})
        self.assertNotIn("references", out)
        self.assertNotIn("citation_style", out)

    def test_the_browser_cannot_switch_it_on(self):
        out = self.ask({"question": "How do roasted notes form?", "_paper_citations": True, "_paper_passages": True})
        self.assertNotIn("references", out)

    def test_the_switch_gives_everyone_references_but_never_the_excerpts(self):
        out = self.ask({"question": "How do roasted notes form?"}, KG_ORACLE_PAPER_CITATIONS="1")
        self.assertEqual([r["id"] for r in out["references"]], [195, 900001, 874])
        self.assertNotIn("PASSAGE-ALPHA", json.dumps(out))

    def test_a_benchmark_request_gets_references_and_the_excerpts_the_model_read(self):
        out = self.ask(self.bm(), benchmark=True)
        self.assertEqual(out["citation_style"], "papers")
        refs = {r["id"]: r for r in out["references"]}
        self.assertEqual(refs[195]["passages"], ["PASSAGE-ALPHA thiols form from cysteine"])
        self.assertEqual(out["benchmark"]["cell"], "graph")

    def test_the_report_lists_the_excerpts_with_their_hashes_for_the_judge(self):
        import hashlib
        out = self.ask(self.bm(), benchmark=True)
        by_id = {s["id"]: s for s in out["benchmark"]["sources"]}
        self.assertEqual(list(by_id), [195, 900001, 874])
        text = "PASSAGE-ALPHA thiols form from cysteine"
        self.assertEqual((by_id[195]["passages"], by_id[195]["passage_sha256"]), ([text], [hashlib.sha256(text.encode("utf-8")).hexdigest()]))
        self.assertEqual((by_id[874]["passages"], by_id[874]["passage_sha256"]), ([], []))
        g.PAPER_ROWS = None
        self.assertEqual(self.ask(self.bm(), benchmark=True)["benchmark"]["sources"], [])   # as before: a graph report lists no sources

    def test_off_means_off_even_for_the_benchmark(self):
        out = self.ask(self.bm(), benchmark=True, KG_ORACLE_PAPER_CITATIONS="0")
        self.assertNotIn("references", out)

    def test_no_database_reader_the_reply_is_the_old_one(self):
        g.PAPER_ROWS = None
        out = self.ask(self.bm(), benchmark=True)
        self.assertNotIn("references", out)
        self.assertNotIn("citation_style", out)

    def test_build_asks_for_nothing_unless_told(self):
        # the feedback action and the blind test call build / dispatch without the two internal keys: citations stay as they were
        self.assertEqual(g.build.__defaults__[-3:], (False, False, False))
        out = g.dispatch("ask", {"question": "How do roasted notes form?"}, SESSION, self.model())
        self.assertNotIn("references", out)


class Contract(Base):
    """D95: for a benchmark request that carries the shared persona, the prompt ends with an output contract."""
    def test_the_contract_comes_after_the_data_and_only_when_asked(self):
        self.build(cite_papers=True)
        plain = self.prompts[-1]
        self.build(cite_papers=True, contract=True)
        with_contract = self.prompts[-1]
        self.assertNotIn("OUTPUT CONTRACT", plain)
        self.assertTrue(with_contract.startswith(plain))                      # nothing before the data changed
        self.assertEqual(with_contract[len(plain):], g.answer_contract(True))
        self.assertTrue(with_contract[len(plain):].startswith("\n\nEND OF DATA. OUTPUT CONTRACT"))
        json.loads(plain[plain.rindex('{"question"'):])                         # the data is still the last thing of the old prompt, and valid

    def test_the_contract_says_which_side_wins_and_asks_for_the_agreed_things(self):
        text = g.answer_contract(True)
        for part in ("the system message wins", "Keep the JSON keys and the word limit above",
                     "1. Begin with the opening line the system message asks for, on a line of its own, before the short answer",
                     "2. Then the short answer: a self-contained reply of at most 4 sentences in all",
                     'a "Next step:" sentence counts as one',
                     "3. When the question touches the person's own words that the system message lists",
                     "they are never evidence and never cited",
                     "4. For each main claim say what kind of system the evidence comes from (meat, a plant-based product or a model system)",
                     "(shows, supports, suggests, is consistent with, not tested here)",
                     "weak or indirect",
                     "5. Cite only paper numbers listed in graph.papers",
                     "A number that is not listed there is an error",
                     "6. Anything the system message asks you to end the answer with comes last"):
            self.assertIn(part, text)
        self.assertNotIn("We read this as", text)                              # the persona's own words stay in the persona

    def test_without_papers_there_is_no_citation_line_and_the_last_point_is_five(self):
        text = g.answer_contract(False)
        self.assertNotIn("graph.papers", text)
        self.assertNotIn("Cite only", text)
        self.assertIn("5. Anything the system message asks you to end the answer with comes last", text)
        self.assertNotIn("6.", text)
        self.build(contract=True)                                              # entity citations kept (no paper numbers asked for)
        self.assertTrue(self.prompts[-1].endswith(text))
        self.assertIn("cite entity IDs in square brackets", self.prompts[-1])

    def test_the_reply_says_when_the_contract_was_in_the_prompt(self):
        self.assertIs(self.build(contract=True)["answer_contract"], True)
        self.assertNotIn("answer_contract", self.build())

    def test_who_gets_the_contract(self):
        cases = [(None, True, True, True), (None, True, False, False), (None, False, True, False), (None, False, False, False),
                 ("1", True, True, True), ("0", True, True, False), (" 0 ", True, True, False), ("", True, True, True), ("garbage", True, True, True),
                 ("1", False, True, False)]
        for value, bench, persona, want in cases:
            with patch.dict(os.environ, {} if value is None else {"KG_ORACLE_ANSWER_CONTRACT": value}):
                if value is None:
                    os.environ.pop("KG_ORACLE_ANSWER_CONTRACT", None)
                self.assertEqual(g.answer_contract_on(bench, persona), want, (value, bench, persona))
        self.assertFalse(g.answer_contract_on())
        self.assertFalse(g.answer_contract_on(True))


class ContractRequest(HandleTools):
    def prompt_sent(self):
        (call,) = self.client.calls
        return call["messages"][0]["content"]

    def test_a_benchmark_request_with_the_persona_gets_the_contract_after_the_data(self):
        out = self.ask(self.bm(), benchmark=True)
        prompt = self.prompt_sent()
        self.assertEqual(self.client.calls[0]["system"], "PERSONA")
        self.assertTrue(prompt.endswith(g.answer_contract(True)))
        self.assertIs(out["answer_contract"], True)

    def test_the_page_gets_no_contract_and_cannot_ask_for_one(self):
        out = self.ask({"question": "How do roasted notes form?", "_answer_contract": True})
        self.assertNotIn("OUTPUT CONTRACT", self.prompt_sent())
        self.assertNotIn("answer_contract", out)
        out = self.ask({"question": "How do roasted notes form?", "_answer_contract": True}, KG_ORACLE_PAPER_CITATIONS="1")
        self.assertNotIn("OUTPUT CONTRACT", self.prompt_sent())

    def test_a_benchmark_request_cannot_carry_the_internal_key_either(self):
        body = self.bm()
        body["_answer_contract"] = True
        handler, client = Fake(body, True), Client()
        g.handle(handler, "ask", client, "claude-sonnet-5-5")
        (status, payload), = handler.sent
        self.assertEqual(status, 400)                                          # the benchmark envelope takes only question and benchmark
        self.assertIn("_answer_contract", payload["error"])
        self.assertEqual(client.calls, [])

    def test_a_benchmark_request_without_a_persona_gets_no_contract(self):
        body = self.bm()
        body["benchmark"]["system_extra"] = ""
        out = self.ask(body, benchmark=True)
        self.assertNotIn("OUTPUT CONTRACT", self.prompt_sent())
        self.assertNotIn("system", self.client.calls[0])
        self.assertNotIn("answer_contract", out)

    def test_off_means_off(self):
        out = self.ask(self.bm(), benchmark=True, KG_ORACLE_ANSWER_CONTRACT="0")
        self.assertNotIn("OUTPUT CONTRACT", self.prompt_sent())
        self.assertNotIn("answer_contract", out)
        self.assertEqual(self.client.calls[0]["system"], "PERSONA")           # the persona is untouched by the switch
        self.assertEqual(out["citation_style"], "papers")                     # and so are the paper citations

    def test_the_contract_does_not_need_the_paper_citations(self):
        out = self.ask(self.bm(), benchmark=True, KG_ORACLE_PAPER_CITATIONS="0")
        self.assertTrue(self.prompt_sent().endswith(g.answer_contract(False)))
        self.assertNotIn("references", out)
        self.assertIs(out["answer_contract"], True)

    def test_without_a_database_reader_the_contract_asks_for_no_paper_numbers(self):
        g.PAPER_ROWS = None
        out = self.ask(self.bm(), benchmark=True)
        self.assertTrue(self.prompt_sent().endswith(g.answer_contract(False)))
        self.assertNotIn("references", out)


class ServerHook(unittest.TestCase):
    def test_the_graph_route_gives_graph_oracle_its_database_reader(self):
        text = (ROOT / "server/meatcode_server.py").read_text(encoding="utf-8")
        for call in ("return graph_oracle.handle(self, path.rsplit", "return oracle_ab.handle("):     # the Graph Oracle's own route and the blind test
            route = text.index(call)
            hook = text.rfind("graph_oracle.PAPER_ROWS = pg_rows", 0, route)
            self.assertGreater(hook, 0, call)
            self.assertLess(route - hook, 400, call)     # set right before the route hands over, not somewhere unrelated


if __name__ == "__main__":
    unittest.main()
