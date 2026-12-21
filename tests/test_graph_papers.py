# Last updated: 2026-12-21 23:16 UTC · Claude (Sonnet 5.5, advisory) · NEW (D92): graph document names -> corpus papers
"""Run:  python3 tests/test_graph_papers.py

server/graph_papers.py turns the name the knowledge graph gives a document ("doi-<20 hex>.txt", "<number>.tei.xml", a plain
file name) into the corpus paper it is, so an answer can cite the paper by its corpus number. The database reader is a
stand-in here; nothing touches a database or the network.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT))

import graph_papers as gp

DOI_A, DOI_B, DOI_C = "10.1000/Alpha.1", "10.1000/beta.2", "10.1000/gamma.3"


def rows_for(sql, params=()):
    """The tables the module reads: sources (a row with its own DOI, one with a resolver prefix and capitals, one with a
    DOI only in its url, one with none), and source_pdfs (a stored PDF that names the DOI of a row that has none)."""
    if "FROM source_pdfs" in sql:
        return [{"doi": DOI_C, "source_id": 300}]
    return [
        {"id": 195, "title": "Alpha paper", "year": 2020, "journal": "J. A", "doi": DOI_A.lower(), "url": None},
        {"id": 196, "title": "Beta paper", "year": 2021, "journal": None, "doi": "https://doi.org/" + DOI_B.upper(), "url": None},
        {"id": 275, "title": "Numbered paper", "year": 2019, "journal": None, "doi": None, "url": None},
        {"id": 300, "title": "Gamma paper (stored PDF names its DOI)", "year": 2018, "journal": None, "doi": None, "url": None},
        {"id": 301, "title": "Url paper", "year": 2022, "journal": None, "doi": None, "url": "https://doi.org/10.1000/url.4"},
    ]


def hashed(doi):
    return "doi-%s.txt" % gp.doi_hash(gp.normalise_doi(doi))


class Names(unittest.TestCase):
    def setUp(self):
        gp.forget()
        self.r = gp.Resolver(gp.build_index(rows_for))

    def test_the_hash_is_the_first_twenty_hex_characters_of_sha256_of_the_normalised_doi(self):
        self.assertEqual(gp.doi_hash("10.1000/x"), "2d34647db194a11e84e7")          # pinned: the graph's file names depend on this exact rule
        self.assertEqual(len(gp.doi_hash("10.1000/x")), 20)
        self.assertEqual(gp.normalise_doi(" https://doi.org/10.1000/ABC "), "10.1000/abc")
        self.assertEqual(gp.normalise_doi("doi: 10.1000/ABC"), "10.1000/abc")
        self.assertIsNone(gp.normalise_doi("  "))
        self.assertIsNone(gp.normalise_doi(None))

    def test_same_hash_rule_as_the_corpus_manifest(self):
        try:
            from pipeline import benchmark_corpus as bc
        except Exception:                                         # the pipeline needs packages this machine may lack
            self.skipTest("pipeline.benchmark_corpus not importable here")
        for doi in (DOI_A, "https://doi.org/10.1000/ABC", "doi:10.5555/x.y-z"):
            self.assertEqual(gp.normalise_doi(doi), bc.normalise_doi(doi))
            self.assertEqual(gp.doi_hash(gp.normalise_doi(doi)), bc.graph_file_hash(bc.normalise_doi(doi)))

    def test_a_hashed_name_is_the_paper_whose_doi_hashes_to_it_whatever_the_stored_spelling(self):
        self.assertEqual(self.r.one(hashed(DOI_A))["id"], 195)
        beta = self.r.one(hashed(DOI_B))                          # stored with a resolver prefix and capitals
        self.assertEqual((beta["id"], beta["doi"], beta["url"]), (196, "10.1000/beta.2", "https://doi.org/10.1000/beta.2"))

    def test_three_routes_stored_pdf_and_url_as_well_as_the_row_doi(self):
        self.assertEqual(self.r.one(hashed(DOI_C))["id"], 300)    # source_pdfs names the DOI
        self.assertEqual(self.r.one(hashed("10.1000/url.4"))["id"], 301)   # only the url holds it
        self.assertEqual(self.r.one(hashed(DOI_A))["id"], 195)    # and the row's own DOI is the strongest route
        self.assertEqual(self.r.one(hashed(DOI_C))["doi"], "10.1000/gamma.3")

    def test_a_numbered_name_is_that_corpus_number(self):
        paper = self.r.one("275.tei.xml")
        self.assertEqual((paper["id"], paper["title"], paper["year"]), (275, "Numbered paper", 2019))
        self.assertNotIn("synthetic", paper)

    def test_a_directory_in_the_stored_path_is_ignored(self):
        self.assertEqual(self.r.one("/data/inputs/" + hashed(DOI_A))["id"], 195)
        self.assertEqual(gp.file_name("/x/y/paperA.pdf"), "paperA.pdf")
        self.assertEqual(gp.file_name(None), "")

    def test_a_document_the_corpus_does_not_hold_gets_a_labelled_synthetic_number_once(self):
        unknown = "doi-" + "ab" * 10 + ".txt"
        first = self.r.one(unknown)
        self.assertEqual(first["id"], gp.SYNTHETIC_START)
        self.assertTrue(first["synthetic"])
        self.assertEqual(first["title"], "(document not in the corpus table) doi-abababab")   # a hash is not a title: the start of it only
        self.assertEqual((first["doi"], first["url"], first["year"]), (None, None, None))
        self.assertIs(self.r.one(unknown), first)                  # the same document, the same number
        second = self.r.one("Meat Flavour - NAMQ2 - searchable.pdf.tei.xml")
        self.assertEqual(second["id"], gp.SYNTHETIC_START + 1)
        self.assertIn("Meat Flavour - NAMQ2", second["title"])     # a readable file name is kept
        self.assertEqual(self.r.one("999999.tei.xml")["id"], gp.SYNTHETIC_START + 2)   # a number the corpus lacks is synthetic too

    def test_numbers_are_per_resolver(self):
        other = gp.Resolver(gp.build_index(rows_for))
        self.r.one("a.pdf"); self.r.one("b.pdf")
        self.assertEqual(other.one("b.pdf")["id"], gp.SYNTHETIC_START)

    def test_nothing_or_the_placeholder_is_no_paper(self):
        for value in (None, "", "  ", "unknown_source", "/x/unknown_source"):
            self.assertEqual(self.r.resolve(value), [], value)

    def test_several_documents_in_one_path_keep_their_order_and_lose_repeats(self):
        found = self.r.resolve("<SEP>".join([hashed(DOI_B), "275.tei.xml", hashed(DOI_B), "unknown_source", hashed(DOI_A)]))
        self.assertEqual([p["id"] for p in found], [196, 275, 195])

    def test_a_name_that_only_looks_like_a_hash_is_not_one(self):
        for name in ("doi-ABCDEF.txt", "doi-" + "a" * 19 + ".txt", "doi-" + "a" * 21 + ".txt", "x" + hashed(DOI_A), hashed(DOI_A) + ".bak"):
            self.assertTrue(self.r.one(name).get("synthetic"), name)


class Index(unittest.TestCase):
    def setUp(self):
        gp.forget()

    def test_the_index_is_read_once_per_ttl(self):
        calls = []
        def run(sql, params=()):
            calls.append(sql[:30])
            return rows_for(sql, params)
        first = gp.get_index(run, now=1000.0)
        n = len(calls)
        self.assertIs(gp.get_index(run, now=1000.0 + gp.TTL_SECONDS - 1), first)
        self.assertEqual(len(calls), n)
        again = gp.get_index(run, now=1000.0 + gp.TTL_SECONDS + 1)
        self.assertIsNot(again, first)
        self.assertGreater(len(calls), n)

    def test_a_missing_pdf_table_does_not_lose_the_other_routes(self):
        def run(sql, params=()):
            if "source_pdfs" in sql:
                raise RuntimeError("relation does not exist")
            return rows_for(sql, params)
        index = gp.build_index(run)
        self.assertEqual(gp.Resolver(index).one(hashed(DOI_A))["id"], 195)
        self.assertTrue(gp.Resolver(index).one(hashed(DOI_C)).get("synthetic"))   # only that route is gone

    def test_a_failing_sources_read_raises_and_caches_nothing(self):
        def run(sql, params=()):
            raise RuntimeError("down")
        with self.assertRaises(RuntimeError):
            gp.get_index(run, now=5.0)
        self.assertEqual(gp.get_index(rows_for, now=6.0)["by_id"][195]["title"], "Alpha paper")


if __name__ == "__main__":
    unittest.main()
