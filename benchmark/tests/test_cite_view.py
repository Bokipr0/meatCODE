# Last updated: 2026-12-20 16:30 UTC · Claude (Sonnet 5.5, advisory) · NEW (D50): tests of benchmark/cite_view (the citation view the judge and the code recipes read)
"""Run:  python3 benchmark/tests/test_cite_view.py   (from anywhere). Synthetic text only."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import cite_view as C, fakes, recipes
from benchmark.anthropic_adapter import parse_segments
from benchmark.google_adapter import _char_span, parse_interaction

A, B, X = "https://example.org/a", "https://www.example.org/b/", "https://example.org/x"
TEXT = "First claim is here. Second claim has more words.\n\nThird claim ends the answer."


def span(sub: str, *urls: str, block: int = 500, titles: dict | None = None, text: str = TEXT):
    s = text.index(sub)
    return [{"url": u, "title": (titles or {}).get(u, "T " + u[-1]), "cited_text": "", "block_index": block, "claim_text": sub, "start_index": s,
             "end_index": s + len(sub)} for u in urls]


def rec(citations, sources=(A, B, X), text=TEXT, **kw):
    r = {"arm": "models", "vendor": "google", "status": "ok", "answer_text": text, "citations": citations,
         "sources": [{"url": u, "title": "T " + u[-1]} for u in sources]}
    r.update(kw)
    return r


def unmark(text: str) -> str:
    return re.sub(r" \[\d+(?:, \d+)*\]", "", re.sub(r" \[[^\]]*\]\(https?://[^)]*\)", "", text))


class Placement(unittest.TestCase):
    def test_marker_at_the_end_of_each_span_and_sources_by_position(self):
        cites = span("First claim is here.", A) + span("Second claim has more words.", B, X)
        out, rep = C.marked(rec(cites))
        self.assertEqual(out, "First claim is here. [1] Second claim has more words. [2, 3]\n\nThird claim ends the answer.")
        self.assertEqual((rep["form"], rep["spans"], rep["markers"], rep["link_form"], rep["not_in_answer"], rep["cited_sources"]), ("structured", 2, 2, 0, 0, 3))

    def test_taking_the_markers_out_gives_the_stored_text(self):
        cites = span("First claim is here.", A) + span("Third claim ends the answer.", X, A)
        self.assertEqual(unmark(C.marked_text(rec(cites))), TEXT)

    def test_a_marker_follows_the_last_visible_character_not_the_blank_lines(self):
        t = "One claim.\n\nNext paragraph."
        cites = span("One claim.\n\n", A, text=t)
        self.assertEqual(C.marked_text(rec(cites, text=t)), "One claim. [1]\n\nNext paragraph.")

    def test_urls_are_matched_after_normalising(self):
        cites = span("First claim is here.", "http://www.example.org/a/")
        self.assertEqual(C.marked_text(rec(cites, sources=(B, A))), "First claim is here. [2] Second claim has more words.\n\nThird claim ends the answer.")

    def test_several_spans_ending_at_the_same_place_give_one_marker(self):
        cites = span("Second claim has more words.", A) + span("claim has more words.", B)
        self.assertEqual(C.marked_text(rec(cites)).count("["), 1)
        self.assertIn("words. [1, 2]", C.marked_text(rec(cites)))

    def test_the_same_url_twice_on_a_span_is_listed_once(self):
        cites = span("First claim is here.", A, A, B)
        self.assertIn("here. [1, 2] ", C.marked_text(rec(cites)))

    def test_repeated_claim_text_is_placed_at_successive_occurrences(self):
        t = "Same words. Same words. Last."
        c1 = [{"url": A, "title": "", "block_index": 1, "claim_text": "Same words.", "start_index": 0, "end_index": 11}]
        c2 = [{"url": B, "title": "", "block_index": 1, "claim_text": "Same words.", "start_index": 12, "end_index": 23}]
        self.assertEqual(C.marked_text(rec(c1 + c2, text=t)), "Same words. [1] Same words. [2] Last.")

    def test_a_cut_claim_uses_the_true_length_from_the_indices(self):
        long = "word " * 200                                  # 1000 characters
        t = long + "End."
        c = [{"url": A, "title": "", "block_index": 1, "claim_text": long[:600], "start_index": 0, "end_index": len(long)}]
        out = C.marked_text(rec(c, text=t))
        self.assertTrue(out.startswith(long.rstrip() + " [1]"))
        self.assertEqual(unmark(out), t)


class WhatItLeavesAlone(unittest.TestCase):
    def test_no_citation_no_change_and_the_report_says_so(self):
        out, rep = C.marked(rec([]))
        self.assertEqual(out, TEXT)
        self.assertEqual(rep["form"], "none")
        self.assertTrue(any("no citation at all" in n for n in rep["notes"]))

    def test_inline_links_the_model_wrote_are_kept_and_counted(self):
        t = "A claim ([site](https://example.org/a))."
        out, rep = C.marked(rec([], text=t))
        self.assertEqual((out, rep["form"], rep["inline"]), (t, "inline", 1))

    def test_meatcode_answers_are_never_touched(self):
        r = rec(span("First claim is here.", A), arm="meatcode", vendor="meatcode")
        self.assertEqual(C.marked_text(r), TEXT)

    def test_a_cited_source_the_list_does_not_hold_becomes_a_link(self):
        out, rep = C.marked(rec(span("First claim is here.", X, titles={X: "Other page"}), sources=(A, B)))
        self.assertIn("here. [Other page](https://example.org/x) Second", out)
        self.assertEqual((rep["markers"], rep["link_form"]), (0, 1))
        self.assertEqual(recipes.citations_in(out), ["url:example.org/x"])

    def test_a_span_that_is_not_in_the_answer_gets_no_marker(self):
        c = span("First claim is here.", A)
        c[0]["claim_text"] = "Narration that was written before the last search."
        out, rep = C.marked(rec(c))
        self.assertEqual((out, rep["not_in_answer"], rep["markers"]), (TEXT, 1, 0))

    def test_retrieved_but_uncited_sources_get_no_marker(self):
        out, rep = C.marked(rec(span("First claim is here.", A), sources=(A, B, X)))
        self.assertEqual((out.count("["), rep["retrieved"], rep["cited_sources"]), (1, 3, 1))

    def test_both_forms_are_reported_with_a_warning_note(self):
        t = "Claim one [7]. Claim two."
        out, rep = C.marked(rec(span("Claim two.", A, text=t), text=t))
        self.assertEqual(rep["form"], "both")
        self.assertTrue(rep["notes"])

    def test_the_stored_record_is_not_changed(self):
        r = rec(span("First claim is here.", A))
        before = repr(r)
        C.apply(r)
        C.marked(r)
        self.assertEqual(repr(r), before)
        self.assertEqual(C.apply(r)["answer_text"], C.marked_text(r))


class WhyItMatters(unittest.TestCase):
    def inputs(self, answer, r):
        sources = tuple(recipes.SourceView(str(i + 1), s["url"], s["title"]) for i, s in enumerate(r["sources"]))
        return recipes.AnswerInputs(question="q", answer=answer, qtype="AP", sources=sources)

    def test_the_format_recipe_sees_the_vendors_citations_only_through_the_view(self):
        r = rec(span("First claim is here.", A) + span("Third claim ends the answer.", B))
        raw = recipes.code_citation_format(self.inputs(r["answer_text"], r))
        view = recipes.code_citation_format(self.inputs(C.marked_text(r), r))
        self.assertEqual((raw.score, view.score), (0.0, 100.0))


class AnthropicTextBlocks(unittest.TestCase):
    def test_the_adapter_gives_a_block_citation_its_span_and_the_view_places_it(self):
        seg = fakes.message([fakes.search_call("s1", "q"), fakes.search_result("s1", [A, B]),
                             fakes.text_block("Final answer text.", [fakes.citation(A, "Title of a")])])
        parsed = parse_segments([seg])
        c = parsed["citations"][0]
        self.assertEqual((c.claim_text, c.start_index, c.end_index), ("Final answer text.", 0, len("Final answer text.")))
        record = {"arm": "models", "status": "ok", "answer_text": parsed["answer"], "sources": [{"url": s.url, "title": s.title} for s in parsed["sources"]],
                  "citations": [{"url": x.url, "title": x.title, "block_index": x.block_index, "claim_text": x.claim_text, "start_index": x.start_index,
                                 "end_index": x.end_index} for x in parsed["citations"]]}
        self.assertEqual(C.marked_text(record), "Final answer text. [1]")


class Edges(unittest.TestCase):
    def test_numbers_are_listed_in_ascending_order(self):
        self.assertIn("here. [2, 3] ", C.marked_text(rec(span("First claim is here.", X, B))))

    def test_two_urls_that_are_one_source_give_one_number(self):
        self.assertIn("here. [1] ", C.marked_text(rec(span("First claim is here.", A, "http://www.example.org/a/"))))

    def test_a_span_that_ends_inside_a_word_keeps_the_word_apart(self):
        t = "alphabet soup"
        self.assertEqual(C.marked_text(rec(span("alpha", A, text=t), text=t)), "alpha [1] bet soup")

    def test_spans_given_out_of_order_are_all_found(self):
        out = C.marked_text(rec(span("Third claim ends the answer.", A) + span("First claim is here.", B)))
        self.assertIn("here. [2] ", out)
        self.assertTrue(out.endswith("answer. [1]"))

    def test_a_span_longer_than_the_text_is_clamped_to_the_end(self):
        t = "Intro. Tail."
        c = [{"url": A, "title": "", "block_index": 1, "claim_text": "Tail.", "start_index": 0, "end_index": 1000}]
        self.assertEqual(C.marked_text(rec(c, text=t)), "Intro. Tail. [1]")

    def test_the_same_span_in_two_blocks_is_two_spans(self):
        t = "Same words. Same words."
        c1 = [{"url": A, "title": "", "block_index": 1, "claim_text": "Same words.", "start_index": 0, "end_index": 11}]
        c2 = [{"url": B, "title": "", "block_index": 2, "claim_text": "Same words.", "start_index": 0, "end_index": 11}]
        self.assertEqual(C.marked_text(rec(c1 + c2, text=t)), "Same words. [1] Same words. [2]")

    def test_a_cited_page_missing_from_the_list_is_linked_once(self):
        out = C.marked_text(rec(span("First claim is here.", X, X), sources=(A, B)))
        self.assertEqual(out.count("](https://example.org/x)"), 1)

    def test_the_first_of_two_equal_sources_is_the_number(self):
        self.assertIn("here. [1] ", C.marked_text(rec(span("First claim is here.", A), sources=(A, A, B))))

    def test_brackets_in_a_title_do_not_break_the_link(self):
        out = C.marked_text(rec(span("First claim is here.", X, titles={X: "Page [v2]"}), sources=(A,)))
        self.assertIn("[Page (v2)](https://example.org/x)", out)
        self.assertEqual(recipes.citations_in(out), ["url:example.org/x"])


class OffsetSelfCheck(unittest.TestCase):
    def test_spans_cut_inside_words_raise_a_note(self):
        t = "alpha beta gamma delta epsilon zeta eta theta iota kappa"
        cites = []
        for sub in ("lpha beta", "amma delt", "psilon zet", "heta iot"):      # every one starts or ends inside a word
            cites += span(sub, A, text=t)
        out, rep = C.marked(rec(cites, text=t))
        self.assertEqual(rep["mid_word_cuts"], 4)
        self.assertTrue(any("inside a word" in n for n in rep["notes"]))

    def test_clean_spans_raise_no_note(self):
        cites = span("First claim is here.", A) + span("Second claim has more words.", B)
        self.assertEqual(C.report(rec(cites))["mid_word_cuts"], 0)
        self.assertFalse([n for n in C.report(rec(cites))["notes"] if "inside a word" in n])


class GoogleCountsBytes(unittest.TestCase):
    def test_char_span_converts_utf8_byte_offsets(self):
        text = "caf\u00e9 \u2014 grilled steak is rich. Next sentence."          # two multi-byte characters before the span
        raw = text.encode("utf-8")
        s = raw.index(b"grilled")
        e = s + len(b"grilled steak is rich.")
        cs, ce = _char_span(text, s, e)
        self.assertEqual(text[cs:ce], "grilled steak is rich.")
        self.assertNotEqual((cs, ce), (s, e))
        self.assertEqual(_char_span(text, -1, 3), (-1, -1))
        self.assertEqual(_char_span(text, 0, len(raw) + 1), (-1, -1))

    def test_the_parser_stores_character_offsets_and_the_right_claim(self):
        text = "Caf\u00e9 \u2014 intro. Grilled steak is rich. Closing words."
        raw = text.encode("utf-8")
        s = raw.index(b"Grilled")
        e = s + len(b"Grilled steak is rich.")
        resp = {"steps": [{"type": "google_search_call", "arguments": {"queries": ["q"]}}, {"type": "google_search_result"},
                          {"type": "model_output", "content": [{"type": "text", "text": text, "annotations": [
                              {"type": "url_citation", "url": A, "title": "T", "start_index": s, "end_index": e}]}]}]}
        c = parse_interaction(resp)["citations"][0]
        self.assertEqual(c.claim_text, "Grilled steak is rich.")
        self.assertEqual(text[c.start_index:c.end_index], c.claim_text)
        record = {"arm": "models", "status": "ok", "answer_text": text, "sources": [{"url": A, "title": "T"}],
                  "citations": [{"url": c.url, "title": c.title, "block_index": c.block_index, "claim_text": c.claim_text,
                                 "start_index": c.start_index, "end_index": c.end_index}]}
        self.assertEqual(C.marked_text(record), "Caf\u00e9 \u2014 intro. Grilled steak is rich. [1] Closing words.")


if __name__ == "__main__":
    unittest.main()
