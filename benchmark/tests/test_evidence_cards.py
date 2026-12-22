# Last updated: 2026-12-22 11:05 UTC · Claude (Sonnet 5.5, advisory 2) · test: a review card shows no sample or replicate quote · earlier 2026-12-21 23:28 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D94): tests for evidence_cards.py (cards, quote check, tier rule, card table), on synthetic rows only
"""Run:  /usr/local/bin/python3 benchmark/tests/test_evidence_cards.py   (from anywhere). No network, no database, no key."""
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import evidence_cards as EC

ROW = {"study_type": "experimental", "year": 2024, "journal": "Journal of Tests", "main_claim": "Heating the sample for 20 min raised the pyrazine level.",
       "matrix": ["Pork analogue"], "method": ["GC-MS"], "is_review": True}


def card(sid, kind="experimental", matrix=("Ground beef / burger",), method=("GC-MS",), **kw):
    return EC.card_from_row(sid, {"study_type": kind, "year": 2020, "journal": "J", "main_claim": "A claim.", "matrix": list(matrix), "method": list(method)}, kw or None)


class ListAndQuoteTests(unittest.TestCase):
    def test_a_typed_array_column_is_read_from_a_list_a_postgres_text_or_a_json_text_and_empty_means_nothing(self):
        self.assertEqual(EC._list(["GC-MS", " Descriptive   analysis "]), ("GC-MS", "Descriptive analysis"))
        self.assertEqual(EC._list("{GC-MS,\"Trained panel\"}"), ("GC-MS", "Trained panel"))
        self.assertEqual(EC._list('["a", "b"]'), ("a", "b"))
        for empty in (None, [], "", "{}", "[]", ["", "  "]):
            self.assertEqual(EC._list(empty), ())

    def test_a_quote_must_occur_in_the_paper_text_up_to_case_white_space_dashes_and_quote_marks(self):
        text = "Ten panellists scored the samples\n in triplicate (n = 10); the “meaty” score rose by 2–3 points."
        self.assertTrue(EC.quote_in_text("ten panellists scored the SAMPLES in triplicate", text))
        self.assertTrue(EC.quote_in_text('the "meaty" score rose by 2-3 points', text))
        self.assertFalse(EC.quote_in_text("twelve panellists", text))
        self.assertFalse(EC.quote_in_text("n = 10 panellists scored", text))        # words in a different order are not a quote
        self.assertFalse(EC.quote_in_text("", text))
        self.assertFalse(EC.quote_in_text("   ", text))


class CardTests(unittest.TestCase):
    def test_a_row_becomes_a_card_from_the_typed_columns_and_is_review_is_not_used(self):
        c = EC.card_from_row(195, dict(ROW, is_review=True))
        self.assertEqual((c.source_id, c.study_type, c.year, c.journal, c.matrix, c.method, c.recorded, c.kind), (195, "experimental", 2024, "Journal of Tests", ("Pork analogue",), ("GC-MS",), True, "primary"))
        self.assertEqual(EC.card_from_row(1, dict(ROW, study_type="review", is_review=False)).kind, "review")
        self.assertEqual([EC.card_from_row(1, dict(ROW, study_type=t)).kind for t in ("modeling", "method", "other")], ["primary", "other", "other"])

    def test_a_row_without_a_study_type_or_no_row_at_all_is_the_not_recorded_card(self):
        for row in (None, {}, {"study_type": "", "year": 2020, "main_claim": "x"}, {"study_type": None, "main_claim": "x"}):
            c = EC.card_from_row(7, row)
            self.assertFalse(c.recorded)
            self.assertEqual((c.kind, EC.render_card(c)), ("unknown", "  Study card: study details not recorded."))

    def test_the_rendered_card_names_the_study_type_year_journal_matrix_method_and_the_main_finding(self):
        text = EC.render_card(EC.card_from_row(195, ROW))
        self.assertEqual(text.split("\n")[0], "  Study card: primary experimental study (2024, Journal of Tests).")
        self.assertIn("  Matrix: Pork analogue. Method: GC-MS.", text)
        self.assertIn("Main finding (the database's summary of the paper): Heating the sample for 20 min raised the pyrazine level.", text)
        self.assertNotIn("Sample", text)                                               # no extraction yet: no sample line at all

    def test_matrix_and_method_that_are_not_recorded_say_so(self):
        text = EC.render_card(EC.card_from_row(1, dict(ROW, matrix=[], method=None)))
        self.assertIn("Matrix: not recorded. Method: not recorded.", text)

    def test_a_long_main_finding_is_cut_and_a_missing_one_is_left_out(self):
        text = EC.render_card(EC.card_from_row(1, dict(ROW, main_claim="word " * 200)))
        self.assertLessEqual(len(text.split("\n")[2]), len("  Main finding (the database's summary of the paper): ") + EC.CLAIM_CHARS)
        self.assertNotIn("Main finding", EC.render_card(EC.card_from_row(1, dict(ROW, main_claim=""))))

    def test_extracted_quotes_are_printed_as_quotes_and_an_extraction_that_found_nothing_says_not_stated(self):
        c = EC.card_from_row(1, ROW, {"sample": "ten trained panellists", "replicates": "in triplicate", "extraction_done": True})
        self.assertIn('Sample, quoted from the paper: "ten trained panellists". Replicates, quoted from the paper: "in triplicate".', EC.render_card(c))
        only = EC.card_from_row(1, ROW, {"sample": "n = 10", "extraction_done": True})
        self.assertIn('Sample, quoted from the paper: "n = 10".', EC.render_card(only))
        self.assertNotIn("Replicates", EC.render_card(only))
        none = EC.card_from_row(1, ROW, {"extraction_done": True})
        self.assertIn("Sample and replicates: not stated in the passages checked.", EC.render_card(none))

    def test_a_review_card_shows_no_sample_or_replicate_quote_because_those_belong_to_the_studies_it_cites(self):
        # spot-check of 22 Dec: a review's "sample" was another study's 927 vegetable samples
        review = dict(ROW, study_type="review")
        c = EC.card_from_row(1, review, {"sample": "Comparison of 927 samples", "replicates": "in triplicate", "extraction_done": True})
        text = EC.render_card(c)
        for word in ("Sample", "Replicates", "not stated", "927"):
            self.assertNotIn(word, text)
        self.assertIn("Study card: review", text)

    def test_the_model_system_flag_is_true_false_or_unknown(self):
        self.assertIsNone(card(1, matrix=()).model_system)
        self.assertTrue(card(1, matrix=("Model system",)).model_system)
        self.assertFalse(card(1, matrix=("Model system", "Pork analogue")).model_system)
        self.assertFalse(card(1, matrix=("Chicken",)).model_system)


class TierTests(unittest.TestCase):
    def test_the_overview_counts_distinct_papers_once_and_by_kind(self):
        cs = [card(1), card(1), card(2, "review"), card(3, "method"), EC.card_from_row(4, None), card(5, matrix=("Model system",))]
        self.assertEqual(EC.overview(cs), {"papers": 5, "reviews": 1, "primary": 2, "other": 1, "not_recorded": 1, "real_food": 3, "model_system": 1})

    def test_the_tier_is_strong_only_with_3_papers_2_primary_agreement_and_a_real_food_paper(self):
        three = [card(1), card(2), card(3, "review")]
        self.assertEqual(EC.evidence_tier(three, "agree"), "strong")
        self.assertEqual(EC.evidence_tier(three, "complementary"), "moderate")
        self.assertEqual(EC.evidence_tier(three, "conflicting"), "limited")
        self.assertEqual(EC.evidence_tier([card(1), card(2, "review"), card(3, "review")], "agree"), "moderate")          # only one primary study
        model_only = [card(i, matrix=("Model system",)) for i in (1, 2, 3)]
        self.assertEqual(EC.evidence_tier(model_only, "agree"), "moderate")                                                # no real food paper
        self.assertEqual(EC.evidence_tier([card(1, matrix=()), card(2, matrix=()), card(3, matrix=())], "agree"), "moderate")   # matrix unknown does not count as a real food

    def test_two_papers_that_agree_or_complement_are_moderate_one_paper_is_limited_and_none_is_very_uncertain(self):
        two = [card(1), card(2)]
        self.assertEqual([EC.evidence_tier(two, l) for l in ("agree", "complementary", "conflicting")], ["moderate", "moderate", "limited"])
        self.assertEqual(EC.evidence_tier([card(1)], "single study"), "limited")
        self.assertEqual(EC.evidence_tier([], "no papers"), "very uncertain")
        self.assertEqual(EC.evidence_tier([EC.card_from_row(1, None), EC.card_from_row(2, None)], "agree"), "moderate")   # counts papers, not details

    def test_every_tier_has_its_verbs_and_the_overview_block_shows_counts_label_tier_and_verbs(self):
        self.assertEqual(sorted(EC.TIER_TEXT), sorted(EC.TIERS))
        block = EC.overview_block([card(1), card(2)], "complementary", "different matrices")
        self.assertIn("Distinct papers: 2 (primary studies: 2, reviews: 0, other: 0, study details not recorded: 0).", block)
        self.assertIn("Agreement across the papers: complementary (different matrices).", block)
        self.assertIn("Evidence tier: moderate. " + EC.TIER_TEXT["moderate"], block)
        self.assertTrue(block.startswith("EVIDENCE OVERVIEW"))
        self.assertIn("Agreement across the papers: single study.", EC.overview_block([card(1)], "single study"))


class CardBookTests(unittest.TestCase):
    def rows(self):
        return {195: ROW, 874: dict(ROW, study_type="review", matrix=[], method=[]), 5: {"study_type": None, "year": 2021}}

    def test_the_table_round_trips_and_its_hash_is_the_hash_of_the_text(self):
        text = EC.book_to_json(self.rows(), built_at="t", note="n")
        book = EC.CardBook.from_json(text)
        self.assertEqual((book.sha256, book.version, book.extraction_done), (hashlib.sha256(text.encode()).hexdigest(), EC.CARD_VERSION, False))
        self.assertEqual((book.cards[195].study_type, book.cards[874].kind, book.cards[5].recorded), ("experimental", "review", False))
        self.assertEqual(EC.book_to_json(self.rows(), built_at="t", note="n"), text)                    # deterministic: the same rows give the same hash

    def test_a_paper_not_in_the_book_or_a_synthetic_one_gets_the_not_recorded_card_and_a_listed_one_its_own(self):
        book = EC.CardBook.from_json(EC.book_to_json(self.rows()))
        self.assertEqual(book.card_for({"id": 195, "year": 2024}).study_type, "experimental")
        self.assertFalse(book.card_for({"id": 999, "year": None}).recorded)
        self.assertFalse(book.card_for({"id": 195, "synthetic": True}).recorded)
        self.assertEqual(EC.render_card(book.card_for({"id": 900001, "synthetic": True})), "  Study card: study details not recorded.")

    def test_the_extraction_quotes_are_carried_and_only_papers_it_looked_at_say_not_stated(self):
        ext = {195: {"sample": {"quote": "ten panellists"}, "replicates": {"quote": None}}, 874: {"sample": None, "replicates": None}}
        book = EC.CardBook.from_json(EC.book_to_json(self.rows(), ext))
        self.assertTrue(book.extraction_done)
        self.assertEqual((book.cards[195].sample, book.cards[195].replicates, book.cards[195].extraction_done), ("ten panellists", None, True))
        self.assertNotIn("Sample", EC.render_card(book.cards[874]))                                     # a review: no quote and no "not stated" line (its sample belongs to the studies it cites)
        self.assertFalse(book.cards[5].extraction_done)                                                 # the extraction did not look at it
        self.assertTrue(book.card_for({"id": 999}).extraction_done)                                    # a missing paper: the table says extraction is done, the card has no details

    def test_a_table_of_another_version_is_refused(self):
        with self.assertRaises(ValueError):
            EC.CardBook.from_json(json.dumps({"version": "cards-v0", "cards": {}}))

    def test_an_empty_book_gives_every_paper_the_not_recorded_card(self):
        self.assertFalse(EC.empty_book().card_for({"id": 1}).recorded)


class HygieneTests(unittest.TestCase):
    def test_the_module_holds_no_address_or_key(self):
        text = Path(EC.__file__).read_text(encoding="utf-8")
        for bad in ("postgres://", "postgresql://", "sk-", "neon.tech"):
            self.assertNotIn(bad, text)


if __name__ == "__main__":
    unittest.main(verbosity=1)
