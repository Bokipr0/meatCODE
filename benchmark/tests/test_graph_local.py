# Last updated: 2026-12-22 23:36 UTC · Claude (Fable 5.2) for Lior · 3 tests on the private lookup file of unlisted graph documents · earlier 2026-12-21 22:20 UTC · Claude (Sonnet 5.5, advisory 2) · 19 tests (D87) · earlier 2026-12-21 22:19 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D87): tests for the new graph cell (graph_local.py), on fakes only
"""Run:  /usr/local/bin/python3 benchmark/tests/test_graph_local.py   (from anywhere). No network, no database, no key."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import graph_local as G
from benchmark import score_run
from benchmark.answer_record import sha256_text
from benchmark.condenser import Condensed, CondenserError
from benchmark.fakes import FakeAnthropicClient, message, text_block

QUESTION = "A synthetic question about two extraction methods?"
PERSONA = "  PERSONA-MARKER: a synthetic persona.\n"
H1, H2 = "a" * 20, "b" * 20


def chunk(cid, text="Passage text.", fp="doi-%s.txt" % H1, **kw):
    return dict({"id": cid, "text": text, "file_path": fp}, **kw)


class FakeStore:
    def __init__(self, entities=(), relations=(), chunks=(), by_id=None):
        self._e, self._r, self._c, self._by = list(entities), list(relations), list(chunks), dict(by_id or {})
        self.calls = []

    def entities(self, vector, k):
        self.calls.append(("entities", k))
        return self._e[:k]

    def relations(self, vector, k):
        self.calls.append(("relations", k))
        return self._r[:k]

    def chunks(self, vector, k):
        self.calls.append(("chunks", k))
        return self._c[:k]

    def chunks_by_id(self, ids):
        self.calls.append(("chunks_by_id", list(ids)))
        return {i: self._by[i] for i in ids if i in self._by}


class FakeTools:
    def __init__(self, score=lambda doc: 0.0, wrong_length=False):
        self.embedded, self.reranked, self.score, self.wrong_length = [], [], score, wrong_length

    def embed(self, texts):
        self.embedded.append(list(texts))
        return [[0.1, 0.2, 0.3] for _ in texts]

    def rerank(self, query, docs):
        self.reranked.append((query, list(docs)))
        out = [self.score(d) for d in docs]
        return out[:-1] if self.wrong_length else out


class FakeCondenser:
    def __init__(self, terms=("hs-spme", "safe"), error=None):
        self.terms, self.error, self.asked = terms, error, []

    def terms_for(self, question_id, question_text):
        self.asked.append((question_id, question_text))
        if self.error:
            raise self.error
        return Condensed(question_id=question_id, terms=tuple(self.terms), query=" ".join(self.terms), query_sha256="q" * 8, model="claude-haiku-5-5",
                         prompt_sha256="p" * 8, cost_usd=0.0, from_cache=True)


def resolver():
    return G.PaperResolver({H1: {"id": 195, "title": "Paper one", "year": 2024, "doi": "10.1/one"}, H2: {"id": 874, "title": "Paper two", "year": None, "doi": "10.1/two"}},
                           {275: {"id": 275, "title": "Paper tei", "year": 2026, "doi": "10.1/tei"}}, title_of=lambda fp: "Introduction first words of " + fp)


def retriever(store=None, tools=None):
    store = store or FakeStore(chunks=[chunk("c1", "SAFE found more compounds.", ), chunk("c2", "HS-SPME is quick.", fp="doi-%s.txt" % H2),
                                chunk("c3", "An unrelated passage.", fp="275.tei.xml")])
    return G.GraphRetriever(store, tools or FakeTools(score=lambda d: 1.0 if "SAFE" in d else 0.1)), store


class CellAndHelperTests(unittest.TestCase):
    def test_the_cell_id_and_validation(self):
        c = G.GraphLocalCell()
        self.assertEqual(c.cell, "meatcode:meatcode:graph-curated:high")
        c.validate()
        for bad in (G.GraphLocalCell(model="nope"), G.GraphLocalCell(level="ultra")):
            with self.assertRaises(ValueError):
                bad.validate()

    def test_round_robin_takes_one_of_each_in_turn_skips_taken_chunks_and_stops_at_the_limit(self):
        a, b, c = [{"id": "1"}, {"id": "2"}], [{"id": "1"}, {"id": "3"}], [{"id": "4"}]
        self.assertEqual([x["id"] for x in G.merge_round_robin(a, b, c, limit=10)], ["1", "3", "4", "2"])   # a:1, b:1 taken so 3, c:4, then a:2
        self.assertEqual([x["id"] for x in G.merge_round_robin(a, b, c, limit=2)], ["1", "3"])
        self.assertEqual(G.merge_round_robin([], [], limit=5), [])

    def test_the_resolver_maps_doi_hash_and_tei_names_and_gives_synthetic_ids_to_the_rest(self):
        r = resolver()
        self.assertEqual(r.resolve("doi-%s.txt" % H1)[0]["id"], 195)
        self.assertEqual(r.resolve("275.tei.xml")[0]["id"], 275)
        self.assertEqual([p["id"] for p in r.resolve("doi-%s.txt<SEP>doi-%s.txt" % (H1, H2))], [195, 874])
        x, y = r.resolve("doi-" + "c" * 20 + ".txt")[0], r.resolve("other.pdf")[0]
        self.assertEqual((x["id"], y["id"]), (G.SYNTHETIC_ID_START, G.SYNTHETIC_ID_START + 1))
        self.assertTrue(x["synthetic"] and x["title"].startswith("(document not in the corpus table) Introduction first words"))
        self.assertEqual(r.resolve("doi-" + "c" * 20 + ".txt")[0]["id"], G.SYNTHETIC_ID_START)                     # the same document keeps its id
        self.assertEqual(r.resolve(None), [])

    def unlisted_file(self, papers, raw=None):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        f = d / "unlisted.json"
        f.write_text(raw if raw is not None else json.dumps({"version": "t", "papers": papers}), encoding="utf-8")
        return {G.ENV_UNLISTED_FILE: str(f)}

    def test_the_lookup_file_names_a_document_without_a_corpus_row_and_a_missing_file_changes_nothing(self):     # 22 Dec (mock finding)
        name = "doi-" + "c" * 20 + ".txt"
        env = self.unlisted_file({name: {"id": 910007, "title": "  A real\n title ", "doi": "10.0000/unlisted.one", "year": 2021, "journal": "J"},
                                  "table-3.txt": {"id": 910008, "title": "A dataset table", "doi": None, "year": None}})
        book = G.load_unlisted(env)
        self.assertEqual(book[name], {"id": 910007, "title": "A real title", "year": 2021, "doi": "10.0000/unlisted.one"})
        self.assertIsNone(book["table-3.txt"]["doi"])
        self.assertEqual(G.load_unlisted({G.ENV_UNLISTED_FILE: "/nonexistent/unlisted.json"}), {})
        self.assertTrue(str(G.unlisted_path({})).endswith(G.DEFAULT_UNLISTED_FILE))
        self.assertIn("/private/", G.DEFAULT_UNLISTED_FILE)                                                      # never committed, never packaged
        r = G.PaperResolver({H1: {"id": 195, "title": "T", "year": 2024, "doi": "10.0000/x"}}, {}, lambda n: "Introduction first words", unlisted=book)
        x = r.resolve(name)[0]
        self.assertEqual((x["id"], x["title"], x["doi"], x["year"], x["synthetic"], x["unlisted"]), (910007, "A real title", "10.0000/unlisted.one", 2021, True, True))
        self.assertEqual(r.resolve("doi-%s.txt" % H1)[0]["id"], 195)                                           # a corpus row always wins
        y = r.resolve("not-in-the-file.pdf")[0]
        self.assertEqual((y["id"], y["title"]), (G.SYNTHETIC_ID_START, "(document not in the corpus table) Introduction first words"))
        self.assertNotIn("unlisted", y)
        self.assertEqual(G.PaperResolver({}, {}, None).resolve(name)[0]["id"], G.SYNTHETIC_ID_START)            # without the file: the old behaviour
        self.assertGreater(G.UNLISTED_ID_START, G.SYNTHETIC_ID_START + 1000)                                    # the two id ranges cannot meet

    def test_a_lookup_file_that_would_mislabel_a_source_stops_with_the_file_name(self):
        good = {"id": 910001, "title": "T", "doi": None}
        for papers, raw in (({"a": {**good, "id": 900001}}, None), ({"a": {**good, "title": " "}}, None), ({"a": good, "b": dict(good)}, None),
                            ({"a": {"title": "T"}}, None), ({"a": "not an object"}, None), (None, "{not json"), (None, json.dumps({"no_papers": {}}))):
            env = self.unlisted_file(papers, raw)
            with self.assertRaises(G.GraphError) as cm:
                G.load_unlisted(env)
            self.assertIn(env[G.ENV_UNLISTED_FILE], str(cm.exception))

    def test_the_context_groups_passages_under_the_paper_id_and_lists_the_graph_leads_apart(self):
        chunks = [chunk("c1", "First passage.", fp="doi-%s.txt" % H1), chunk("c2", "Second passage.", fp="doi-%s.txt" % H2), chunk("c3", "Third passage.", fp="doi-%s.txt" % H1)]
        text, papers = G.build_context([{"name": "SAFE", "text": "SAFE is a distillation method"}], [{"source": "SAFE", "target": "GC-O", "text": "SAFE feeds GC-O"}], chunks, resolver())
        self.assertEqual([p["id"] for p in papers], [195, 874])
        self.assertEqual(papers[0]["passages"], ["First passage.", "Third passage."])
        self.assertIn("[195] Paper one (2024)\n  - First passage.\n  - Third passage.", text)
        self.assertIn("[874] Paper two\n  - Second passage.", text)
        self.assertLess(text.index("PAPERS (passages)"), text.index("GRAPH LEADS: entities"))
        self.assertIn("  - SAFE -> GC-O: SAFE feeds GC-O", text)
        self.assertIn("Entities and relations are leads from the knowledge graph, not sources.", text)

    def test_the_cost_is_input_and_output_tokens_at_the_models_price(self):
        self.assertEqual(G.cost_usd("claude-sonnet-5-5", {"input_tokens": 24071, "output_tokens": 3929}), {"input": 0.048142, "output": 0.03929, "web_search": 0.0, "total": 0.087432})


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


class SourceMapTests(unittest.TestCase):
    def test_three_routes_lead_to_the_same_source_and_the_strongest_wins(self):
        from pipeline.benchmark_corpus import graph_file_hash
        conn = FakeConn({"from source_pdfs": [("https://doi.org/10.2/two", 2), ("10.1/ONE", 1)],
                         "from sources where url": [(3, "https://doi.org/10.3/three"), (1, "https://doi.org/10.9/other")],
                         "from sources": [(1, "Paper one", 2024, "10.1/one"), (2, "Paper two", 2025, None), (3, "Paper three", None, "")]})
        by_hash, by_id = G.source_maps(conn)
        self.assertEqual(sorted(by_id), [1, 2, 3])
        self.assertEqual(by_hash[graph_file_hash("10.1/one")]["id"], 1)                                     # sources.doi
        self.assertEqual((by_hash[graph_file_hash("10.2/two")]["id"], by_hash[graph_file_hash("10.2/two")]["doi"]), (2, "10.2/two"))   # a PDF row, the source has no DOI
        self.assertEqual(by_hash[graph_file_hash("10.3/three")]["id"], 3)                                  # a doi.org address
        self.assertEqual(by_hash[graph_file_hash("10.9/other")]["id"], 1)                                  # a weaker route only adds what the stronger ones lack
        self.assertEqual(len(by_hash), 4)
        r = G.PaperResolver(by_hash, by_id)
        self.assertEqual(r.resolve("doi-%s.txt" % graph_file_hash("10.2/two"))[0]["title"], "Paper two")
        self.assertEqual(r.resolve("3.tei.xml")[0]["id"], 3)


class RetrieverTests(unittest.TestCase):
    def test_the_terms_are_the_search_text_the_reranker_sees_the_question_and_8_chunks_are_kept_best_first(self):
        chunks = [chunk("c%d" % i, ("SAFE " if i == 7 else "") + "text %d" % i) for i in range(12)]
        r, store = retriever(FakeStore(chunks=chunks), FakeTools(score=lambda d: 1.0 if "SAFE" in d else 0.1))
        got = r.retrieve(QUESTION, ("hs-spme", "safe"))
        self.assertEqual(r.tools.embedded, [["hs-spme, safe"]])                                          # one embedding, of the terms
        self.assertEqual(r.tools.reranked[0][0], QUESTION)                                                 # but the reranker reads the question
        self.assertEqual((len(got.chunks), got.chunks[0]["id"], got.pool_size, got.search_text), (8, "c7", 12, "hs-spme, safe"))
        self.assertEqual([c["rerank"] for c in got.chunks][:2], [1.0, 0.1])
        self.assertIn(("entities", 30), store.calls)
        self.assertIn(("relations", 30), store.calls)
        self.assertIn(("chunks", 30), store.calls)

    def test_with_no_terms_the_question_is_the_search_text(self):
        r, _ = retriever()
        self.assertEqual(r.retrieve(QUESTION, ()).search_text, QUESTION)

    def test_chunks_linked_to_entities_and_relations_join_the_pool_but_a_chunk_already_found_is_not_fetched_again(self):
        store = FakeStore(entities=[{"name": "E", "text": "e", "chunk_ids": ["c1", "x1"], "file_path": ""}],
                          relations=[{"source": "E", "target": "F", "text": "r", "chunk_ids": ["x2", "nope"], "file_path": ""}],
                          chunks=[chunk("c1")], by_id={"x1": chunk("x1", "linked by entity"), "x2": chunk("x2", "linked by relation")})
        r, _ = retriever(store)
        got = r.retrieve(QUESTION, ("t",))
        self.assertIn(("chunks_by_id", ["x1", "x2", "nope"]), store.calls)
        self.assertEqual(sorted(c["id"] for c in got.chunks), ["c1", "x1", "x2"])
        self.assertEqual({c["id"]: c["how"] for c in got.chunks}, {"c1": "vector", "x1": "entity", "x2": "relation"})

    def test_an_empty_pool_skips_the_reranker_and_a_wrong_score_count_is_an_error(self):
        r, _ = retriever(FakeStore(), FakeTools())
        got = r.retrieve(QUESTION, ("t",))
        self.assertEqual((got.chunks, got.pool_size, r.tools.reranked), ([], 0, []))
        r2, _ = retriever(tools=FakeTools(wrong_length=True))
        with self.assertRaises(G.GraphError):
            r2.retrieve(QUESTION, ("t",))


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def adapter(self, client=None, condenser=None, retr=None, sleep=lambda s: None):
        client = client or FakeAnthropicClient([message([text_block("Short answer. [195] and [874, 999]\n\nMODEL NOTE\nA note.")], input_tokens=24071, output_tokens=3929)])
        return G.GraphLocalAdapter(retr or retriever()[0], resolver(), client, G.GraphLocalCell(), self.tmp / "raw", condenser=condenser or FakeCondenser(), sleep=sleep), client

    def test_a_good_answer_becomes_a_record_like_the_other_meatcode_cells(self):
        ad, client = self.adapter()
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA, repetition=2)
        self.assertEqual((rec.cell_id, rec.arm, rec.vendor, rec.status, rec.repetition, rec.level), ("meatcode:meatcode:graph-curated:high", "meatcode", "meatcode", "ok", 2, "high"))
        self.assertEqual(rec.trace_id, ad.trace_id("r1", "q1", 2))
        self.assertEqual(rec.retrieval_terms, ["hs-spme", "safe"])
        self.assertEqual(rec.settings["retrieval_terms_n"], 2)                                               # the condenser's counts and hashes, no term
        self.assertNotIn("hs-spme", json.dumps(rec.settings))
        self.assertEqual([s.cited for s in rec.sources], [True, True, False])                                # [195] and [874]; 999 was never retrieved; 275 retrieved, not cited
        self.assertEqual([c.title for c in rec.citations], ["Paper one", "Paper two"])
        self.assertEqual(rec.sources[0].passage_sha256, [sha256_text(t) for t in rec.sources[0].passages])
        self.assertEqual(rec.settings["source_ids_in_order"], [195, 874, 275])
        self.assertEqual((rec.citation_count, rec.source_count), (0, 0))                                      # `seal` fills these counts in the runner
        self.assertEqual((rec.usage, rec.cost_usd["total"]), ({"input_tokens": 24071, "output_tokens": 3929}, 0.087432))
        self.assertEqual((rec.search_count_logged, rec.zero_search, rec.segments), (0, False, 1))
        rt = rec.settings["retrieval"]
        self.assertEqual((rt["recipe"], rt["pool_size"], rt["chunks_kept"], rt["papers"], rt["papers_not_in_corpus_table"]), ("terms+reranker", 3, 3, 3, 0))
        self.assertEqual(rt["embedding_model"], G.EMBED_MODEL)
        self.assertEqual(rt["reranker"], G.RERANK_MODEL)

    def test_the_request_has_the_persona_as_system_the_evidence_and_question_as_the_user_turn_and_no_tools(self):
        ad, client = self.adapter()
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA)
        req = client.messages.requests[0]
        self.assertEqual(req["system"], "PERSONA-MARKER: a synthetic persona.")                              # stripped, as every cell's prompt hash assumes
        self.assertEqual((req["model"], req["output_config"], req["max_tokens"]), ("claude-sonnet-5-5", {"effort": "high"}, 16000))
        self.assertNotIn("tools", req)
        self.assertTrue(req["messages"][0]["content"].endswith("\n\nQUESTION\n" + QUESTION))
        self.assertIn("[195] Paper one (2024)", req["messages"][0]["content"])
        raw = [Path(p) for p in rec.raw_paths]
        self.assertEqual(len(raw), 2)
        self.assertEqual([sha256_text(p.read_text(encoding="utf-8")) for p in raw], rec.raw_sha256)

    def test_the_search_uses_the_condensers_terms_and_the_question_text_is_still_what_the_model_is_asked(self):
        cond = FakeCondenser(terms=("a-term", "b-term"))
        retr, _ = retriever()
        ad, _ = self.adapter(condenser=cond, retr=retr)
        ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA)
        self.assertEqual(cond.asked, [("q1", QUESTION)])
        self.assertEqual(retr.tools.embedded, [["a-term, b-term"]])

    def test_a_synthetic_paper_is_flagged_in_the_settings_and_the_notes(self):
        store = FakeStore(chunks=[chunk("c1", "SAFE", fp="doi-" + "d" * 20 + ".txt")])
        ad, _ = self.adapter(client=FakeAnthropicClient([message([text_block("Answer [900001].")])]), retr=retriever(store)[0])
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION)
        self.assertEqual((rec.settings["retrieval"]["papers_not_in_corpus_table"], rec.sources[0].cited, rec.sources[0].doi), (1, True, None))
        self.assertEqual(rec.sources[0].url, "meatcode://source/900001")
        self.assertTrue(any("synthetic ids" in n for n in rec.notes))

    def test_a_paper_named_by_the_lookup_file_reaches_the_record_with_its_title_and_doi_link(self):          # 22 Dec (mock finding)
        name = "doi-" + "d" * 20 + ".txt"
        store = FakeStore(chunks=[chunk("c1", "SAFE", fp=name)])
        res = G.PaperResolver({}, {}, lambda n: "Introduction first words", unlisted={name: {"id": 910003, "title": "A named paper", "year": 2022, "doi": "10.0000/named"}})
        client = FakeAnthropicClient([message([text_block("Answer [910003].")])])
        ad = G.GraphLocalAdapter(retriever(store)[0], res, client, G.GraphLocalCell(), self.tmp / "raw", condenser=FakeCondenser(), sleep=lambda s: None)
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION)
        src = rec.sources[0]
        self.assertEqual((src.title, src.url, src.doi, src.domain, src.cited), ("A named paper", "https://doi.org/10.0000/named", "10.0000/named", "doi.org", True))
        self.assertEqual(rec.settings["retrieval"]["papers_not_in_corpus_table"], 1)                           # still counted: it has no corpus row
        self.assertIn("[910003] A named paper (2022)", client.messages.requests[0]["messages"][0]["content"])
        self.assertNotIn("document not in the corpus table", client.messages.requests[0]["messages"][0]["content"])

    def test_a_condenser_failure_marks_the_answer_failed_and_nothing_is_searched_or_sent(self):
        retr, store = retriever()
        ad, client = self.adapter(condenser=FakeCondenser(error=CondenserError("no terms")), retr=retr)
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION)
        self.assertEqual(rec.status, "failed")
        self.assertIn("Keyword condensing failed", rec.errors[0])
        self.assertEqual((store.calls, client.messages.requests, retr.tools.embedded), ([], [], []))

    def test_a_retrieval_failure_marks_the_answer_failed_and_nothing_is_sent_to_the_model(self):
        retr, _ = retriever(tools=FakeTools(wrong_length=True))
        ad, client = self.adapter(retr=retr)
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION)
        self.assertEqual(rec.status, "failed")
        self.assertIn("Graph retrieval failed: GraphError", rec.errors[0])
        self.assertEqual(client.messages.requests, [])

    def test_a_cut_off_answer_is_truncated_not_scored_as_a_quality_result_and_a_transient_error_is_retried(self):
        ad, _ = self.adapter(client=FakeAnthropicClient([message([text_block("Cut off")], stop_reason="max_tokens")]))
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION)
        self.assertEqual((rec.status, rec.stop_reason), ("truncated", "max_tokens"))
        self.assertTrue(any("max_tokens" in n for n in rec.notes))

        class Overloaded(Exception):
            status_code = 529
        slept = []
        ad, client = self.adapter(client=FakeAnthropicClient([Overloaded("busy"), message([text_block("Fine [195].")])]), sleep=slept.append)
        rec = ad.answer(run_id="r2", question_id="q1", question_text=QUESTION)
        self.assertEqual((rec.status, rec.attempts, slept), ("ok", 2, [2.0]))

        ad, client = self.adapter(client=FakeAnthropicClient([RuntimeError("bad request")]))
        rec = ad.answer(run_id="r3", question_id="q1", question_text=QUESTION)
        self.assertEqual((rec.status, rec.attempts), ("failed", 1))
        self.assertIn("RuntimeError", rec.errors[0])

    def test_the_scorer_reads_the_record_like_any_meatcode_record(self):                                    # QN-S4 needs the ids in order and the cited flags
        ad, _ = self.adapter()
        rec = ad.answer(run_id="r1", question_id="q1", question_text=QUESTION, system_text=PERSONA).to_json()
        views = score_run.source_views(rec)
        self.assertEqual([v.id for v in views], ["195", "874", "275"])

    def test_the_module_holds_no_address_or_key(self):
        text = Path(G.__file__).read_text(encoding="utf-8")
        for bad in ("postgres://", "postgresql://", "sk-", "neon.tech"):
            self.assertNotIn(bad, text)


if __name__ == "__main__":
    unittest.main(verbosity=1)
