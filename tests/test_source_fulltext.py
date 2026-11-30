# Last updated: 2026-11-30 UTC · Claude (Fable 5.2) · the Oracle reads stored PDF text of its retrieved sources and marks them in the citation list
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import source_fulltext as ft

with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "local-fixture-not-a-key", "DATABASE_URL": "", "APP_ENV": "dev"}):
    import meatcode_server as server

PAPER = """Introduction

Meat flavour develops during cooking through several pathways and many reviews summarise the general background of it at length.

Results

Cysteine reacted with ribose at pH 5.5 and produced 2-methyl-3-furanthiol, the key meaty thiol, in yields that fell sharply above pH 7. This is the passage about cysteine and ribose that the question needs.

Lipid oxidation of linoleic acid gave hexanal, which correlated with green off-notes in the pea protein samples stored for six weeks at room temperature in the dark.

References

1. Someone A. Cysteine ribose cysteine ribose cysteine ribose thiol Maillard cysteine ribose pH. J Food Chem. 2001.
"""


def stored(source_id, text=PAPER, basis="open_access"):
    return {"source_id": source_id, "access_basis": basis, "license": "cc-by", "page_count": 9, "full_text": text}


class ExcerptTests(unittest.TestCase):
    def test_picks_the_passage_that_answers_and_never_the_reference_list(self):
        got = ft.excerpts(PAPER, "How does cysteine react with ribose?")
        self.assertTrue(got[0].startswith("Cysteine reacted with ribose at pH 5.5"))
        self.assertFalse(any("Someone A." in p for p in got))
        self.assertEqual(ft.excerpts(PAPER, "what is the"), [])                        # nothing but stop words: no excerpt

    def test_long_paragraphs_are_cut_to_bounded_pieces(self):
        long = ("Hexanal forms from linoleic acid. " * 200).strip()
        pieces = ft.windows(long)
        self.assertTrue(pieces and all(len(p) <= ft.PASSAGE_CHARS for p in pieces))
        self.assertLessEqual(len(ft.excerpts(long, "hexanal linoleic")), ft.PASSAGES_PER_SOURCE)


class AttachTests(unittest.TestCase):
    def rows(self):
        return [{"id": 7, "title": "A"}, {"id": 8, "title": "B"}, {"id": 9, "title": "C"}]

    def test_marks_sources_with_text_and_asks_for_every_stored_copy_by_default(self):
        seen = []

        def fetch(sql, params):
            seen.append((sql, params))
            return [stored(7), stored(9, "no relevant words here at all " * 30)]
        rows = ft.attach(self.rows(), "cysteine ribose", fetch, {})
        self.assertNotIn("access_basis = 'open_access'", seen[0][0])
        self.assertEqual(seen[0][1], ([7, 8, 9],))
        self.assertTrue(rows[0]["has_full_text"] and rows[0]["fulltext_passages"])
        self.assertNotIn("has_full_text", rows[1])                                    # no stored PDF: untouched
        self.assertEqual(rows[2]["fulltext_passages"], [])                            # stored, but nothing relevant to quote

    def test_university_copies_are_read_unless_switched_off(self):
        seen = []
        ft.attach(self.rows(), "cysteine", lambda sql, params: seen.append(sql) or [], {})
        self.assertNotIn("open_access", seen[0])                                      # default: every stored copy
        ft.attach(self.rows(), "cysteine", lambda sql, params: seen.append(sql) or [], {"ORACLE_FULLTEXT_INCLUDE_INSTITUTIONAL": "0"})
        self.assertIn("access_basis = 'open_access'", seen[1])
        self.assertTrue(ft.include_institutional({"ORACLE_FULLTEXT_INCLUDE_INSTITUTIONAL": "1"}))

    def test_total_budget_is_respected_and_goes_to_the_best_ranked_sources_first(self):
        text = "\n\n".join("Cysteine and ribose paragraph number %d %s" % (i, "x" * 700) for i in range(6))
        rows = ft.attach(self.rows(), "cysteine ribose", lambda sql, params: [stored(7, text), stored(8, text), stored(9, text)],
                         {"ORACLE_FULLTEXT_CHARS": "2500"})
        used = sum(len(p) for r in rows for p in r.get("fulltext_passages", []))
        self.assertLessEqual(used, 2500)
        self.assertEqual(len(rows[0]["fulltext_passages"]), 3)
        self.assertEqual(rows[2]["fulltext_passages"], [])
        self.assertEqual(ft.attach(self.rows(), "cysteine", lambda *a: self.fail("no query when the budget is 0"), {"ORACLE_FULLTEXT_CHARS": "0"}), self.rows())


class OracleWiringTests(unittest.TestCase):
    ROW = {"id": 42, "title": "Thiols in cooked meat", "year": 2020, "journal": "J", "doi": "10.1000/x", "url": "u", "abstract": "Abstract text."}

    def test_passages_reach_the_prompt_under_the_same_citation_number(self):
        with patch.object(server, "pg_rows", lambda sql, params=(): [stored(42)]):
            rows = server._with_full_text([dict(self.ROW)], "cysteine ribose")
        prompt = server._grounding_system_prompt(rows)
        entry = prompt[prompt.index("[42] Thiols in cooked meat"):]
        self.assertIn("FULL-TEXT EXCERPTS from this paper's PDF:", entry)
        self.assertIn("Cysteine reacted with ribose at pH 5.5", entry)
        self.assertIn("never quote more than 150 consecutive characters", prompt)
        self.assertNotIn("Someone A.", prompt)

    def test_citation_list_says_which_sources_were_read_in_full(self):
        with patch.object(server, "pg_rows", lambda sql, params=(): [stored(42)]):
            rows = server._with_full_text([dict(self.ROW), {**self.ROW, "id": 43}], "cysteine ribose")
        public = server._public_source_fields(rows)
        self.assertEqual([(p["id"], p["full_text"]) for p in public], [(42, True), (43, False)])
        self.assertNotIn("fulltext_passages", public[0])                              # the passages themselves stay server-side

    def test_without_the_table_the_oracle_answers_as_before(self):
        def broken(sql, params=()):
            raise RuntimeError('relation "source_pdfs" does not exist')
        with patch.object(server, "pg_rows", broken):
            rows = server._with_full_text([dict(self.ROW)], "cysteine")
        self.assertEqual(rows, [self.ROW])
        prompt = server._grounding_system_prompt(rows)
        self.assertNotIn("FULL-TEXT EXCERPTS", prompt)
        self.assertEqual(server._public_source_fields(rows)[0]["full_text"], False)

    def test_page_keeps_the_flag_and_draws_the_badge(self):
        page = (Path(__file__).resolve().parents[1] / "app" / "meatcode_mockup.html").read_text(encoding="utf-8")
        self.assertIn("full_text:p.full_text===true", page)
        self.assertIn('class="oracle-fulltext"', page)


if __name__ == "__main__":
    unittest.main()
