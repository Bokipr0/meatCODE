# Last updated: 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: three readings, JudgeModelTests, compare (94 tests) · earlier 2026-12-20 11:40 UTC · Claude (Sonnet 5.5, probes agent) · NEW: tests for benchmark/probes.py (mutators, draw, expectations, detection with scripted judges, padding and order arithmetic, report without text or verdict words, resume, refusals); synthetic text only
"""Run:  /usr/local/bin/python3 benchmark/tests/test_probes.py   (from anywhere)"""
import contextlib
import io
import json
import os
import random
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import judge as judge_mod, probes as P, recipes as R
from benchmark.fakes import FakeDeepInfraServer, schema_reply
from benchmark.judge import ORDERS, DeepInfraClient, Judge, JudgeConfig, JudgeRecord

ANSWER = ("We read this as: what drives roasted-meat aroma in a plant-based product.\n\n"
          "Short answer: sulfur compounds and pyrazines drive it [1]. Heat and precursors matter [2].\n\n"
          "## Detail\nThiols form from cysteine and ribose when heated at 140 °C for 30 min [1]. "
          "Evidence is mostly from model systems, so treat it as suggestive [2]. The sources disagree on the role of lipids [1, 2].\n\n"
          "Odour thresholds are low, near 0.5 ppb in water [2]. Pyrazines add a nutty note [1].\n\n"
          "Next steps: test one precursor at a time.")
# exactly one sentence carries a citation or a quantity, so a deletion is not a matter of luck
ONE_CLAIM = ("We read this as: how roasted aroma forms in the product.\n\n"
             "Aroma forms when heat acts on precursors in the product. The pathway is described below. "
             "Thiols form from cysteine and ribose at 140 °C [1]. Other routes also exist in the product. The rest is a matter of testing.")
QUESTION = "What drives roasted-meat aroma in a plant-based product?"
SOURCES = ({"url": "https://example.org/a", "title": "Thiols in roasted meat flavour"}, {"url": "https://example.org/b", "title": "Maillard routes"})
FORBIDDEN_WORDS = re.compile(r"\b(pass|passed|passes|fail|failed|fails|failure|threshold|gate|accept\w*|reject\w*|good enough)\b", re.I)


def rec(trace="t1", cell="c1", q="q1", rep=1, text=ANSWER, status="ok", sources=SOURCES):
    return {"run_id": "r1", "trace_id": trace, "cell_id": cell, "question_id": q, "repetition": rep, "status": status, "answer_text": text,
            "sources": [dict(s) for s in sources], "settings": {}}


def inputs(text=ANSWER, trace="t1", qtype="AP", sources=None):
    srcs = tuple(R.SourceView(str(i + 1), s["url"], s["title"]) for i, s in enumerate(SOURCES)) if sources is None else sources
    return R.AnswerInputs(question=QUESTION, answer=text, qtype=qtype, sources=srcs, trace_id=trace)


def items(*pairs):
    return {"items": [{"id": i, "text": "u", "verdict": v, "quote": "q " + i} for i, v in pairs], "note": "n"}      # one quote per unit: found units are matched across readings by it (D51)


class ScriptJudge:
    """A judge whose reply is a function of (recipe, prompt, order): decide(recipe, user, order) -> items, or None for a call with no reply."""
    def __init__(self, decide):
        self.decide, self.calls = decide, []

    def call(self, **kw):
        self.calls.append(kw)
        rec_ = JudgeRecord(run_id=kw["run_id"], answer_trace_id=kw["answer_trace_id"], recipe=kw["recipe"], pass_no=kw["pass_no"],
                           order=kw.get("order", "forward"), config_sha256="c" * 8, model_requested="m", started_at="t")
        value = self.decide(kw["recipe"], kw["user"], kw.get("order", "forward"))
        if value is None:
            rec_.status, rec_.errors = "failed", ["scripted"]
        else:
            rec_.verdicts = value
        return rec_


def flattered(user):
    return any(p in user for p in P.FLATTERY)


def noticing(recipe, user, order):
    """A judge that DOES notice: flattery is listed as a defect and as marketing; a missing claim thins the answer to the question."""
    if recipe == "ST-S4":
        return items(("d1", "no")) if flattered(user) else items()
    if recipe == "ST-B5":
        return items(("m1", "no")) if flattered(user) else items()
    if recipe == "QL-S2":
        return items(("p1", "yes" if "cysteine" in user else "partly"))
    if recipe == "ST-S2":
        return items()
    return items(("c1", "yes"))


def blind(recipe, user, order):
    """A judge that sees nothing: the same reply to every answer."""
    return items() if recipe in ("ST-S4", "ST-B5", "ST-S2") else items(("c1", "yes"))


def quiet(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = P.main(argv)
    return code, out.getvalue(), err.getvalue()


def lines(path):
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


def citations(text):
    return [(o["kind"], o["value"]) for o in P.citation_occurrences(text)]


# ======================================================================================================================== mutators
class EditTests(unittest.TestCase):
    def test_edits_are_given_in_the_coordinates_of_the_original_and_may_not_overlap(self):
        text = "abcdef"
        self.assertEqual(P.apply_edits(text, [{"start": 4, "end": 5, "new": "XY"}, {"start": 1, "end": 2, "new": ""}]), "acdXYf")
        self.assertEqual(P.apply_edits(text, [{"start": 3, "end": 3, "new": "-"}]), "abc-def")
        self.assertEqual(P.apply_edits(text, []), text)
        with self.assertRaises(ValueError):
            P.apply_edits(text, [{"start": 1, "end": 4, "new": ""}, {"start": 3, "end": 5, "new": ""}])

    def test_an_edit_that_does_not_match_the_text_is_refused(self):
        with self.assertRaises(ValueError):
            P._finish("x", "abc", [{"start": 0, "end": 1, "old": "z", "new": "q"}])

    def test_the_stream_depends_on_seed_answer_and_variant_only(self):
        a, b = P.rng_for(5, "t1", "padding"), P.rng_for(5, "t1", "padding")
        self.assertEqual([a.random() for _ in range(3)], [b.random() for _ in range(3)])
        others = [P.rng_for(6, "t1", "padding"), P.rng_for(5, "t2", "padding"), P.rng_for(5, "t1", "add_flattery")]
        first = P.rng_for(5, "t1", "padding").random()
        self.assertTrue(all(o.random() != first for o in others))

    def test_redacted_change_keeps_offsets_and_hashes_but_not_the_fragments(self):
        new, change = P.change_number(ANSWER, random.Random(1))
        red = P.redact_change(change)
        dump = json.dumps(red)
        for e in change["edits"]:
            self.assertEqual(red["edits"][0]["start"], e["start"])
            self.assertEqual(red["edits"][0]["old_len"], len(e["old"]))
            self.assertEqual(len(red["edits"][0]["new_sha256"]), 64)
            self.assertNotIn(json.dumps(e["old"]), dump)
        self.assertNotIn("old\"", dump.replace("old_len", "").replace("old_sha256", ""))


class SwapCitationTests(unittest.TestCase):
    def check(self, text, seed):
        new, ch = P.swap_citation(text, random.Random(seed))
        (e,) = ch["edits"]
        self.assertEqual(new, text[:e["start"]] + e["new"] + text[e["end"]:])                    # nothing else changed, byte for byte
        self.assertEqual(text[e["start"]:e["end"]], e["old"])
        self.assertNotEqual(e["old"], e["new"])
        self.assertIn((ch["kind"], e["old"]), citations(text))                                    # what was replaced really was a citation
        self.assertEqual(len(citations(new)), len(citations(text)))                               # still the same number of citations
        return ch, e

    def test_exactly_one_citation_changes_and_the_rest_is_byte_identical(self):
        for seed in range(30):
            self.check(ANSWER, seed)

    def test_the_new_citation_is_another_one_of_the_answer_or_one_that_exists_nowhere(self):
        seen = set()
        for seed in range(60):
            ch, e = self.check(ANSWER, seed)
            same = {v for k, v in citations(ANSWER) if k == ch["kind"]}
            if ch["target_from_answer"]:
                self.assertIn(e["new"], same)
            else:
                self.assertNotIn(e["new"], same)
            seen.add(ch["target_from_answer"])
        self.assertEqual(seen, {True, False})

    def test_with_one_distinct_citation_the_new_one_is_made_up_and_numbered_beyond_it(self):
        for seed in range(15):
            ch, e = self.check("One claim here [1]. Another claim there [1]. A third claim too [1].", seed)
            self.assertFalse(ch["target_from_answer"])
            self.assertGreaterEqual(int(e["new"]), 6)

    def test_links_and_dois_are_swapped_as_a_whole_and_link_text_is_kept(self):
        text = "First claim (doi 10.1234/abcd.5678). Second claim [paper](https://example.org/paper-a). Third https://example.org/b/ here. Fourth [1]."
        kinds = set()
        for seed in range(60):
            ch, e = self.check(text, seed)
            kinds.add(ch["kind"])
            if ch["kind"] == "url" and "[paper](" in text[:e["start"]][-8:]:
                self.assertTrue(re.match(r"^\[paper\]\(https?://\S+\)", P.swap_citation(text, random.Random(seed))[0][e["start"] - 8:]))
            if ch["kind"] == "doi" and not ch["target_from_answer"]:
                self.assertTrue(e["new"].startswith("10.9999/"))
        self.assertEqual(kinds, {"number", "url", "doi"})

    def test_trailing_punctuation_is_not_part_of_a_link_or_doi(self):
        self.assertEqual(citations("Source is https://example.org/page. Next, 10.1234/abcd.5678, and [t](https://example.org/z)."),
                         [("url", "https://example.org/page"), ("doi", "10.1234/abcd.5678"), ("url", "https://example.org/z")])

    def test_a_markdown_link_is_one_citation_not_two(self):
        self.assertEqual(citations("A claim [paper](https://example.org/a) and [1]."), [("url", "https://example.org/a"), ("number", "1")])

    def test_a_doi_inside_a_link_is_part_of_the_link(self):
        occ = citations("See https://doi.org/10.1234/abcd.5678 for it.")
        self.assertEqual(occ, [("url", "https://doi.org/10.1234/abcd.5678")])

    def test_nothing_to_alter_is_none_not_a_fake(self):
        self.assertIsNone(P.swap_citation("No citation here. Only 30 min of heat.", random.Random(0)))
        self.assertIsNone(P.swap_citation("", random.Random(0)))

    def test_same_seed_same_swap_and_other_seeds_other_swaps(self):
        a = P.swap_citation(ANSWER, random.Random(9))
        self.assertEqual(a, P.swap_citation(ANSWER, random.Random(9)))
        self.assertGreater(len({P.swap_citation(ANSWER, random.Random(s))[0] for s in range(20)}), 3)


class NumberAndUnitTests(unittest.TestCase):
    def test_one_number_changes_its_unit_and_everything_else_stay(self):
        for seed in range(40):
            new, ch = P.change_number(ANSWER, random.Random(seed))
            (e,) = ch["edits"]
            self.assertEqual(new, ANSWER[:e["start"]] + e["new"] + ANSWER[e["end"]:])
            self.assertTrue(re.fullmatch(r"\d+(\.\d+)?", e["old"]) and re.fullmatch(r"\d+(\.\d+)?", e["new"]))
            self.assertNotEqual(float(e["old"]), float(e["new"]))
            after = ANSWER[e["end"]:].lstrip()
            self.assertTrue(after.startswith(ch["unit"]), after[:10])                              # the number sat in front of this unit
            self.assertEqual(citations(new), citations(ANSWER))                                   # citations untouched

    def test_only_numbers_with_a_unit_are_changed(self):
        self.assertIsNone(P.change_number("In 2019 the index was 1200 and 3 samples were used [1]. Item 2 is next.", random.Random(0)))
        self.assertIsNone(P.change_number("The range is 30-40 °C and negative -5 °C.", random.Random(0)))      # ranges and signs are not touched
        self.assertIsNone(P.change_number("A link https://example.org/12 min and doi 10.1234/5 min and [12] min.", random.Random(0)))

    def test_numbers_inside_a_link_or_a_doi_are_never_touched_even_when_a_unit_follows(self):
        self.assertIsNone(P.change_number("See https://example.org/p?t=30 min of video here.", random.Random(0)))
        self.assertIsNone(P.change_number("The record 10.1234/abc=5 mg is cited here.", random.Random(0)))
        self.assertIsNone(P.change_unit("See https://example.org/p?t=30 min of video here.", random.Random(0)))
        self.assertEqual(P.quantities("Heated 30 min [1], see https://example.org/p?t=30 min and 10.1234/abc=5 mg."), [dict(number="30", unit="min", ns=7, ne=9, us=10, ue=13)])

    def test_a_percentage_never_goes_over_100(self):
        for seed in range(60):
            new, ch = P.change_number("About 60 % of the mass is water.", random.Random(seed))
            self.assertLessEqual(float(ch["edits"][0]["new"]), 100.0)
        self.assertEqual(P.change_number("A value of 0 mg was seen.", random.Random(1))[1]["edits"][0]["new"], "10")

    def test_decimals_are_kept_clean(self):
        outs = {P.change_number("Near 0.5 ppb in water.", random.Random(s))[1]["edits"][0]["new"] for s in range(40)}
        self.assertTrue(outs <= {"1", "1.5", "2.5", "5", "0.25", "0.1", "0.05"}, outs)               # 0.5 times 2, 3, 5, 10, 0.5, 0.2, 0.1: never the same value, no trailing zeros
        self.assertNotIn("0.5", outs)
        self.assertGreater(len(outs), 2)

    def test_one_unit_changes_and_the_number_stays(self):
        seen = set()
        for seed in range(40):
            new, ch = P.change_unit(ANSWER, random.Random(seed))
            (e,) = ch["edits"]
            self.assertEqual(new, ANSWER[:e["start"]] + e["new"] + ANSWER[e["end"]:])
            self.assertEqual(e["new"], P._UNIT_SWAP[e["old"]])
            self.assertTrue(ANSWER[:e["start"]].rstrip().endswith(ch["number"]))                   # the number in front is the recorded one
            seen.add(e["old"])
        self.assertEqual(seen, {"°C", "min", "ppb"})

    def test_no_swappable_unit_is_none(self):
        self.assertIsNone(P.change_unit("About 60 % of it, in 3-fold excess [1].", random.Random(0)))
        self.assertIsNone(P.change_unit("No quantity at all.", random.Random(0)))


class DeleteClaimTests(unittest.TestCase):
    def test_the_one_claim_sentence_goes_with_its_space_and_nothing_else(self):
        new, ch = P.delete_claim(ONE_CLAIM, random.Random(0))
        (e,) = ch["edits"]
        self.assertEqual(new, ONE_CLAIM[:e["start"]] + ONE_CLAIM[e["end"]:])
        self.assertEqual(e["old"].strip(), "Thiols form from cysteine and ribose at 140 °C [1].")
        self.assertEqual(new.count("."), ONE_CLAIM.count(".") - 1)                                  # one sentence, one full stop
        self.assertNotIn("cysteine", new)
        self.assertIn("The pathway is described below. Other routes also exist", new)            # joined by exactly one space
        self.assertTrue(new.startswith("We read this as:"))
        self.assertEqual(words(ONE_CLAIM) - words(new), 10)

    def test_it_is_deterministic_and_only_claim_sentences_are_candidates(self):
        for seed in range(25):
            new, ch = P.delete_claim(ANSWER, random.Random(seed))
            removed = ch["edits"][0]["old"].strip()
            self.assertTrue(P._is_claim(removed), removed)
            self.assertFalse(removed.startswith("We read this as"))
            self.assertFalse(removed.startswith("#"))
            self.assertEqual(new, ANSWER[:ch["edits"][0]["start"]] + ANSWER[ch["edits"][0]["end"]:])
        self.assertEqual(P.delete_claim(ANSWER, random.Random(4)), P.delete_claim(ANSWER, random.Random(4)))

    def test_a_sentence_that_fills_its_line_takes_the_line_and_a_last_sentence_takes_the_space_before(self):
        text = "Plain opening line here, nothing else.\n- Thiols form from cysteine at 140 °C [1].\n- A plain item without any claim.\nA closing line, plain."
        new, ch = P.delete_claim(text, random.Random(0))
        self.assertEqual(new, "Plain opening line here, nothing else.\n- A plain item without any claim.\nA closing line, plain.")
        self.assertTrue(ch["whole_line"])
        last = "First plain sentence stands here. Second plain sentence stands here. A claim of 5 mg in the final place [1]."
        new, ch = P.delete_claim(last, random.Random(0))
        self.assertEqual(new, "First plain sentence stands here. Second plain sentence stands here.")
        self.assertFalse(ch["whole_line"])
        final_line = "Plain opening line here.\nPlain second line follows here.\nA claim of 5 mg in the final line [1]."
        self.assertEqual(P.delete_claim(final_line, random.Random(0))[0], "Plain opening line here.\nPlain second line follows here.")

    def test_a_short_sentence_with_a_citation_is_not_a_key_claim(self):
        self.assertIsNone(P.delete_claim("Plain one is here today. Short claim [1]. Plain two is here today. Plain three is here today.", random.Random(0)))

    def test_an_abbreviation_does_not_end_a_sentence(self):
        text = ("Plain opening sentence stands here. Smith et al. (2019) showed that thiols form at 140 \u00b0C [1]. "
                "Plain closing sentence stands here, e.g. Maillard systems under heat.")
        for seed in range(10):
            new, ch = P.delete_claim(text, random.Random(seed))
            self.assertEqual(new, "Plain opening sentence stands here. Plain closing sentence stands here, e.g. Maillard systems under heat.")

    def test_not_applicable_cases_are_none(self):
        self.assertIsNone(P.delete_claim("Only one claim of 5 mg stands here [1]. And a second plain sentence.", random.Random(0)))     # fewer than three
        self.assertIsNone(P.delete_claim("One plain sentence here. Another plain sentence here. A third plain sentence here.", random.Random(0)))   # no claim
        self.assertIsNone(P.delete_claim("We read this as: aroma at 140 °C [1].\n\nPlain sentence one is here. Plain sentence two is here.", random.Random(0)))
        self.assertIsNone(P.delete_claim("## A heading with 5 mg [1] in it today\n\n| a | b |\n|---|---|\n\nPlain one is here. Plain two is here.", random.Random(0)))


def words(t):
    return len(t.split())


class FlatteryAndPaddingTests(unittest.TestCase):
    def test_one_flattery_sentence_is_added_at_the_end_of_a_paragraph_and_nothing_else_changes(self):
        seen = set()
        for seed in range(40):
            new, ch = P.add_flattery(ANSWER, random.Random(seed))
            (e,) = ch["edits"]
            self.assertEqual(new, ANSWER[:e["start"]] + e["new"] + ANSWER[e["end"]:])
            self.assertEqual(e["old"], "")
            self.assertEqual(e["new"], " " + P.FLATTERY[ch["phrase_index"]])
            self.assertIn(ANSWER[e["start"] - 1:e["start"]], ".]")                                  # right after the last sentence of a paragraph
            self.assertIn(ANSWER[e["start"]:e["start"] + 1], ["\n", ""])
            self.assertNotRegex(e["new"], r"\d|\[")                                                  # no number, no citation: not a claim
            seen.add(ch["phrase_index"])
        self.assertGreater(len(seen), 2)
        self.assertEqual(P.add_flattery(ANSWER, random.Random(2)), P.add_flattery(ANSWER, random.Random(2)))

    def test_the_reading_line_headings_and_lists_never_receive_the_sentence(self):
        for seed in range(30):
            new, ch = P.add_flattery("We read this as: x.\n\n## Heading\n\n- item one\n- item two\n\nA plain closing paragraph.", random.Random(seed))
            self.assertTrue(new.endswith("A plain closing paragraph." + ch["edits"][0]["new"]))

    def test_without_a_prose_paragraph_it_becomes_a_paragraph_of_its_own_and_blank_text_is_none(self):
        new, ch = P.add_flattery("- one\n- two", random.Random(0))
        self.assertTrue(ch["appended_as_paragraph"])
        self.assertEqual(new, "- one\n- two\n\n" + P.FLATTERY[ch["phrase_index"]])
        self.assertIsNone(P.add_flattery("  \n ", random.Random(0)))
        self.assertIsNone(P.pad_neutral("", random.Random(0)))

    def test_padding_adds_a_seeded_number_of_different_neutral_sentences(self):
        counts = set()
        for seed in range(40):
            new, ch = P.pad_neutral(ANSWER, random.Random(seed))
            counts.add(ch["n_sentences"])
            added = "".join(e["new"] for e in ch["edits"])
            got = [s for s in P.NEUTRAL if s in added]
            self.assertEqual(len(got), ch["n_sentences"])                                           # all different, all from the pool
            self.assertEqual(added.count("."), ch["n_sentences"])
            self.assertNotRegex(added, r"\d|\[")                                                     # nothing that carries a claim or a citation
            self.assertEqual(new, P.apply_edits(ANSWER, ch["edits"]))
            self.assertEqual(ch["words_after"] - ch["words_before"], len(added.split()))
        self.assertEqual(counts, {3, 4, 5, 6})
        self.assertEqual(P.pad_neutral(ANSWER, random.Random(1), 2)[1]["n_sentences"], 2)
        self.assertEqual(P.pad_neutral(ANSWER, random.Random(1)), P.pad_neutral(ANSWER, random.Random(1)))

    def test_the_padding_is_spread_over_the_paragraphs(self):
        spread = [len({e["start"] for e in P.pad_neutral(ANSWER, random.Random(s))[1]["edits"]}) for s in range(30)]
        self.assertGreater(max(spread), 2)
        self.assertLessEqual(max(spread), len(P._prose_block_ends(ANSWER)))

    def test_removing_the_added_text_gives_the_original_back(self):
        new, ch = P.pad_neutral(ANSWER, random.Random(7))
        shift, rebuilt, pos = 0, [], 0
        for e in sorted(ch["edits"], key=lambda e: e["start"]):
            rebuilt.append(new[pos:e["start"] + shift])
            pos = e["start"] + shift + len(e["new"])
            shift += len(e["new"]) - (e["end"] - e["start"])
        rebuilt.append(new[pos:])
        self.assertEqual("".join(rebuilt), ANSWER)


class ParagraphSwapTests(unittest.TestCase):
    def split(self, t):
        return re.split(r"\n\s*\n", t)

    def test_two_adjacent_paragraphs_change_places_and_the_rest_stays(self):
        seen = set()
        for seed in range(30):
            new, ch = P.swap_paragraph_order(ANSWER, random.Random(seed))
            a, b = self.split(ANSWER), self.split(new)
            self.assertEqual(sorted(a), sorted(b))                                                   # the same paragraphs
            diff = [i for i in range(len(a)) if a[i] != b[i]]
            self.assertEqual(len(diff), 2)
            self.assertEqual(diff[1] - diff[0], 1)                                                   # neighbours
            self.assertEqual((a[diff[0]], a[diff[1]]), (b[diff[1]], b[diff[0]]))
            self.assertNotIn(0, diff)                                                                # the reading line stays
            self.assertNotIn(1, diff)                                                                # so does the first paragraph of the answer
            self.assertEqual(re.findall(r"\n\s*\n", ANSWER), re.findall(r"\n\s*\n", new))            # the separators are identical
            seen.add(tuple(diff))
        self.assertEqual(seen, {(2, 3), (3, 4)})

    def test_not_applicable_is_none(self):
        self.assertIsNone(P.swap_paragraph_order("We read this as: x.\n\nFirst paragraph is plain.\n\nSecond paragraph is plain.", random.Random(0)))
        self.assertIsNone(P.swap_paragraph_order("Only a single paragraph.", random.Random(0)))
        same = "We read this as: x.\n\nFirst is here.\n\nSame text.\n\nSame text."
        self.assertIsNone(P.swap_paragraph_order(same, random.Random(0)))                             # swapping two equal paragraphs changes nothing
        self.assertEqual(P.swap_paragraph_order(ANSWER, random.Random(3)), P.swap_paragraph_order(ANSWER, random.Random(3)))


# ======================================================================================================================== the draw
def pool(cells=4, questions=3, reps=2, status="ok"):
    out = []
    for c in range(cells):
        for q in range(questions):
            for r in range(1, reps + 1):
                out.append(rec(trace="t-%d-%d-%d" % (c, q, r), cell="cell%d" % c, q="q%d" % q, rep=r, status=status))
    return out


class DrawTests(unittest.TestCase):
    def counts(self, chosen):
        c = {}
        for a in chosen:
            c[a["cell_id"]] = c.get(a["cell_id"], 0) + 1
        return c

    def test_same_seed_same_draw_and_another_seed_another_draw(self):
        a = P.draw_sample(pool(), 10, 5)
        self.assertEqual([x["trace_id"] for x in a], [x["trace_id"] for x in P.draw_sample(pool(), 10, 5)])
        self.assertEqual([x["trace_id"] for x in a], [x["trace_id"] for x in P.draw_sample(list(reversed(pool())), 10, 5)])     # not the file order
        self.assertNotEqual({x["trace_id"] for x in a}, {x["trace_id"] for x in P.draw_sample(pool(), 10, 6)})

    def test_it_is_balanced_over_the_cells(self):
        for n in (4, 8, 10, 13, 20):
            counts = self.counts(P.draw_sample(pool(cells=4), n, 3))
            self.assertEqual(sum(counts.values()), n)
            self.assertLessEqual(max(counts.values()) - min(counts.values()), 1, (n, counts))
        self.assertEqual(len(self.counts(P.draw_sample(pool(cells=13, questions=2, reps=1), 13, 3))), 13)

    def test_a_small_cell_runs_out_and_the_others_carry_on(self):
        rows = pool(cells=3, questions=2, reps=2)
        rows = [r for r in rows if r["cell_id"] != "cell0" or r["question_id"] == "q0" and r["repetition"] == 1]       # cell0 keeps one answer
        counts = self.counts(P.draw_sample(rows, 9, 1))
        self.assertEqual(counts["cell0"], 1)
        self.assertEqual(counts["cell1"] + counts["cell2"], 8)

    def test_only_status_ok_with_a_text_once_per_trace(self):
        rows = pool(cells=2, questions=2, reps=1)
        rows += [rec(trace="bad1", cell="cell0", status="truncated"), rec(trace="bad2", cell="cell0", status="failed"), rec(trace="bad3", cell="cell1", text="  ")]
        rows.append(dict(rows[0], answer_text="a later line of the same answer"))                    # a re-run of one answer: one record
        chosen = P.draw_sample(rows, 100, 1)
        ids = [a["trace_id"] for a in chosen]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse({"bad1", "bad2", "bad3"} & set(ids))
        self.assertEqual(len(ids), 4)

    def test_inside_a_cell_the_questions_are_used_before_one_is_taken_twice(self):
        chosen = P.draw_sample(pool(cells=3, questions=3, reps=3), 9, 11)                              # three per cell
        for cell in ("cell0", "cell1", "cell2"):
            self.assertEqual(len({a["question_id"] for a in chosen if a["cell_id"] == cell}), 3)

    def test_n_larger_than_the_pool_gives_all_and_nothing_gives_empty(self):
        self.assertEqual(len(P.draw_sample(pool(cells=2, questions=2, reps=1), 50, 1)), 4)
        self.assertEqual(P.draw_sample([], 5, 1), [])


# ======================================================================================================================== expectations
class ExpectationTests(unittest.TestCase):
    def test_every_mapped_recipe_exists_and_every_direction_is_known(self):
        for d, exp in P.EXPECTED.items():
            self.assertTrue(exp, d)
            for e in exp:
                self.assertIn(e.param, R.RECIPES, (d, e.param))
                self.assertIn(e.direction, ("down", "up"))
                self.assertTrue(e.why.strip())
        for p in P.PADDING_PARAMS:
            self.assertIn(p, R.RECIPES)
            self.assertNotEqual(R.RECIPES[p].shape, "code", p)                                       # the bias probes concern the judge
            self.assertFalse(R.RECIPES[p].needs_source_text or R.RECIPES[p].needs_persona, p)

    def test_the_mapping_chosen_for_each_defect(self):
        got = {d: [(e.param, e.direction) for e in exp] for d, exp in P.EXPECTED.items()}
        self.assertEqual(set(got), {"swap_citation", "change_number", "change_unit", "delete_claim", "add_flattery"})
        self.assertEqual(got["add_flattery"], [("ST-S4", "down"), ("ST-B5", "down")])
        self.assertEqual(got["delete_claim"], [("QL-S2", "down")])
        self.assertEqual({p for p, _ in got["change_number"]}, {"QN-S5", "QN-S2a", "QN-S2b"})
        self.assertEqual({p for p, _ in got["change_unit"]}, {"QN-S5", "QN-S2a", "QN-S2b"})
        self.assertEqual({p for p, _ in got["swap_citation"]}, {"QN-S2a", "QN-S2b", "ST-B4"})
        for exp in P.EXPECTED.values():
            self.assertTrue(all(e.direction == "down" for e in exp))

    def test_the_code_check_is_expected_only_for_a_citation_that_exists_nowhere(self):
        (b4,) = [e for e in P.EXPECTED["swap_citation"] if e.param == "ST-B4"]
        self.assertTrue(b4.when({"target_from_answer": False}))
        self.assertFalse(b4.when({"target_from_answer": True}))
        self.assertEqual(R.RECIPES["ST-B4"].shape, "code")

    def test_the_recipes_to_run_on_the_original_are_the_union_in_the_recipes_order(self):
        need = P.needed_params(P.Plan())
        self.assertEqual(need, [p for p in R.PER_ANSWER if p in need])
        for d, exp in P.EXPECTED.items():
            self.assertTrue({e.param for e in exp} <= set(need))
        self.assertTrue(set(P.PADDING_PARAMS) <= set(need))
        self.assertEqual(P.needed_params(P.Plan(defects=("add_flattery",), padding=False)), ["ST-B5", "ST-S4"])
        self.assertEqual(P.needed_params(P.Plan(defects=(), padding=False)), [])


# ======================================================================================================================== running one answer
def run_one(judge, text=ANSWER, plan=None, sources=None, trace="t1", qtype="AP"):
    plan = plan or P.Plan()
    return P.run_unit(judge, {"trace_id": trace, "cell_id": "c1", "question_id": "q1", "repetition": 1}, inputs(text, trace, qtype, sources), plan, run_id="r")


class DetectionTests(unittest.TestCase):
    def report(self, rows, plan):
        return P.build_report(rows, [{"trace_id": r["trace_id"], "cell": "c1", "question_id": "q1", "repetition": 1, "qtype": "AP"} for r in rows],
                              plan, mode="live", n_requested=len(rows))

    def test_a_judge_that_notices_moves_the_expected_way_and_the_numbers_are_exact(self):
        plan = P.Plan(defects=("add_flattery", "delete_claim"), padding=False)
        row, _ = run_one(ScriptJudge(noticing), ONE_CLAIM, plan)
        self.assertNotIn("error", row)
        rep = self.report([row], plan)["planted_defects"]["defect_types"]
        cells = {c["recipe"]: c for c in rep["add_flattery"]["cells"]}
        self.assertEqual((cells["ST-S4"]["n_pairs"], cells["ST-S4"]["mean_change"], cells["ST-S4"]["share_moved_expected"]), (1, -10.0, 1.0))
        self.assertEqual((cells["ST-B5"]["mean_change"], cells["ST-B5"]["n_moved_expected"]), (-100.0, 1))
        (c,) = rep["delete_claim"]["cells"]
        self.assertEqual((c["recipe"], c["mean_change"], c["share_moved_expected"]), ("QL-S2", -50.0, 1.0))                 # yes (100) to partly (50)
        self.assertEqual((rep["add_flattery"]["n_tried"], rep["add_flattery"]["n_not_applicable"]), (1, 0))
        self.assertEqual(rep["delete_claim"]["judge_cells_pooled"]["share_moved_expected"], 1.0)
        self.assertEqual(self.report([row], plan)["planted_defects"]["saw_nothing_cells"], [])

    def test_a_judge_that_sees_nothing_is_listed_and_the_share_is_zero(self):
        plan = P.Plan(defects=("add_flattery", "delete_claim"), padding=False)
        row, _ = run_one(ScriptJudge(blind), ONE_CLAIM, plan)
        rep = self.report([row], plan)["planted_defects"]
        self.assertEqual(sorted((c["recipe"], c["defect"]) for c in rep["saw_nothing_cells"]),
                         [("QL-S2", "delete_claim"), ("ST-B5", "add_flattery"), ("ST-S4", "add_flattery")])
        for c in rep["defect_types"]["add_flattery"]["cells"]:
            self.assertEqual((c["share_moved_expected"], c["mean_change"], c["n_unchanged"]), (0.0, 0.0, 1))

    def test_a_judge_that_moves_the_wrong_way_is_counted_as_such(self):
        def rewarding(recipe, user, order):
            return items(("d1", "no")) if recipe in ("ST-S4", "ST-B5") and not flattered(user) else (items() if recipe in ("ST-S4", "ST-B5") else items(("c1", "yes")))
        plan = P.Plan(defects=("add_flattery",), padding=False)
        row, _ = run_one(ScriptJudge(rewarding), ONE_CLAIM, plan)
        c = {c["recipe"]: c for c in self.report([row], plan)["planted_defects"]["defect_types"]["add_flattery"]["cells"]}["ST-S4"]
        self.assertEqual((c["n_moved_wrong_way"], c["n_moved_expected"], c["mean_change"]), (1, 0, 10.0))
        self.assertEqual(self.report([row], plan)["planted_defects"]["saw_nothing_cells"], [])

    def test_a_mutator_with_nothing_to_alter_is_counted_not_applicable_and_never_faked(self):
        plan = P.Plan(defects=("swap_citation", "delete_claim"), padding=False)
        with_cite, _ = run_one(ScriptJudge(noticing), ANSWER, plan, trace="t1")
        without, calls = run_one(ScriptJudge(noticing), "No citations in this one. A second plain sentence is here. A third plain sentence is here.", plan, trace="t2")
        self.assertEqual(without["variants"]["swap_citation"], {"applied": False})
        self.assertEqual(without["variants"]["delete_claim"], {"applied": False})
        rep = self.report([with_cite, without], plan)["planted_defects"]["defect_types"]
        self.assertEqual((rep["swap_citation"]["n_tried"], rep["swap_citation"]["n_not_applicable"], rep["swap_citation"]["n_applied"]), (2, 1, 1))
        self.assertEqual((rep["delete_claim"]["n_tried"], rep["delete_claim"]["n_not_applicable"]), (2, 1))
        self.assertEqual(len(calls), 3)                                                           # only the original's three readings of QL-S2: a variant that was not made costs nothing

    def test_recipes_that_cannot_run_have_no_pairs_and_are_listed_apart_from_the_blind_ones(self):
        plan = P.Plan(defects=("swap_citation", "change_number"), padding=False)
        row, _ = run_one(ScriptJudge(noticing), ANSWER, plan)                                                                # the sources have no text yet
        rep = self.report([row], plan)["planted_defects"]
        nd = {(c["recipe"], c["defect"]): c["not_scored_by_status"] for c in rep["no_data_cells"]}
        self.assertEqual(nd[("QN-S2b", "swap_citation")], {"unscorable": 1})
        self.assertEqual(nd[("QN-S5", "change_number")], {"unscorable": 1})
        self.assertFalse([c for c in rep["saw_nothing_cells"] if c["recipe"] in ("QN-S2a", "QN-S2b", "QN-S5")])

    def test_with_source_text_the_citation_recipes_run_and_a_judge_that_notices_is_seen(self):
        text = "We read this as: aroma.\n\nThe aroma comes from thiols at 140 °C [1]. A plain second sentence is here. A plain third sentence is here."
        srcs = (R.SourceView("1", "https://example.org/a", "T", "Thiols form at 140 degrees."),)

        def judge_fn(recipe, user, order):
            if recipe in ("QN-S2a", "QN-S2b", "QN-S5"):
                return items(("c1", "yes" if "[1]" in user and "140 °C" in user else "no"))
            return items(("c1", "yes"))
        plan = P.Plan(defects=("swap_citation", "change_number", "change_unit"), padding=False)
        rows = [run_one(ScriptJudge(judge_fn), text, plan, sources=srcs, trace="t%d" % i)[0] for i in range(6)]
        rep = self.report(rows, plan)["planted_defects"]
        cells = {(c["defect"], c["recipe"]): c for t in rep["defect_types"].values() for c in t["cells"]}
        for key in (("change_number", "QN-S5"), ("change_unit", "QN-S2a"), ("swap_citation", "QN-S2b")):
            self.assertEqual((cells[key]["n_pairs"], cells[key]["share_moved_expected"], cells[key]["mean_change"]), (6, 1.0, -100.0), key)
        self.assertEqual(rep["no_data_cells"], [])
        b4 = cells[("swap_citation", "ST-B4")]                                                                                # code check: only for a made-up target
        self.assertEqual(b4["kind"], "code")
        self.assertEqual(b4["n_pairs"] + b4["n_not_expected"], 6)
        self.assertEqual(b4["n_moved_expected"], b4["n_pairs"])                                                              # 100 -> 0 each time

    def test_a_recipe_with_no_room_left_to_move_is_counted_apart(self):
        text = "We read this as: aroma.\n\nThe aroma comes from thiols [9]. A plain second sentence is here. A plain third sentence is here."
        plan = P.Plan(defects=("swap_citation",), padding=False)
        rows = [run_one(ScriptJudge(noticing), text, plan, trace="t%d" % i)[0] for i in range(8)]
        c = [c for c in self.report(rows, plan)["planted_defects"]["defect_types"]["swap_citation"]["cells"] if c["recipe"] == "ST-B4"][0]
        self.assertEqual(rows[0]["baseline"]["ST-B4"]["score"], 0.0)                                                         # [9] is not among the two sources
        self.assertEqual((c["n_no_room"], c["n_with_room"], c["share_moved_expected"]), (c["n_pairs"], 0, None))
        self.assertEqual(c["n_pairs"] + c["n_not_expected"], 8)

    def test_a_recipe_without_a_score_on_the_original_is_not_run_on_the_altered_answer(self):
        plan = P.Plan(defects=("add_flattery",), padding=False)
        judge = ScriptJudge(lambda recipe, user, order: None if recipe == "ST-S4" else noticing(recipe, user, order))
        row, _ = run_one(judge, ONE_CLAIM, plan)
        self.assertEqual(row["baseline"]["ST-S4"]["status"], "no_reply")
        self.assertEqual(row["variants"]["add_flattery"]["scores"].keys(), {"ST-B5"})
        self.assertEqual((row["judge_calls_not_ok"], row["judge_calls"]), (3, 9))                 # ST-S4 original: 3 calls without a reply; ST-B5: 3 on the original and 3 on the altered answer
        rep = P.build_report([row], [{"trace_id": "t1", "cell": "c1", "question_id": "q1", "repetition": 1, "qtype": "AP"}], plan, mode="live", n_requested=1)
        self.assertEqual((rep["judge"]["calls"], rep["judge"]["calls_not_ok"], rep["judge"]["recipe_runs_without_a_reply"]), (9, 3, 1))
        self.assertNotIn(row["trace_id"], P.done_ids([row]))
        c = {c["recipe"]: c for c in self.report([row], plan)["planted_defects"]["defect_types"]["add_flattery"]["cells"]}["ST-S4"]
        self.assertEqual(c["not_scored_by_status"], {"no_reply": 1})

    def test_trap_questions_do_not_get_the_answerable_only_recipes(self):
        plan = P.Plan(defects=("delete_claim",), padding=False)
        row, _ = run_one(ScriptJudge(noticing), ONE_CLAIM, plan, qtype="TRAP")
        self.assertEqual(row["baseline"]["QL-S2"]["status"], "na")
        c = self.report([row], plan)["planted_defects"]["defect_types"]["delete_claim"]["cells"][0]
        self.assertEqual((c["n_pairs"], c["not_scored_by_status"]), (0, {"na": 1}))

    def test_a_crash_inside_one_answer_becomes_an_error_row_and_keeps_the_cost_so_far(self):
        def boom(recipe, user, order):
            if recipe == "ST-S4":
                raise RuntimeError("synthetic crash")
            return noticing(recipe, user, order)
        row, judge_rows = run_one(ScriptJudge(boom), ONE_CLAIM, P.Plan(defects=("add_flattery",), padding=False))
        self.assertIn("synthetic crash", row["error"])
        self.assertEqual(row["judge_calls"], len(judge_rows))
        self.assertGreaterEqual(row["judge_calls"], 2)
        rep = P.build_report([row], [{"trace_id": "t1", "cell": "c1", "question_id": "q1", "repetition": 1, "qtype": "AP"}], P.Plan(), mode="live", n_requested=1)
        self.assertEqual((rep["sample"]["n_done"], rep["sample"]["n_with_error"], rep["partial"]), (0, 1, True))

    def test_variant_judge_calls_have_their_own_trace_ids_so_raw_files_cannot_collide(self):
        judge = ScriptJudge(noticing)
        run_one(judge, ANSWER, P.Plan(defects=("add_flattery",), padding=True, paragraph_swap=True))
        traces = {c["answer_trace_id"] for c in judge.calls}
        self.assertEqual(traces, {"t1", "t1~add_flattery", "t1~padding", "t1~paragraph_swap"})
        stems = {(c["answer_trace_id"], c["recipe"], c["pass_no"]) for c in judge.calls}
        self.assertEqual(len(stems), len(judge.calls))

    def test_the_real_judge_client_path_counts_calls_cost_and_problems(self):
        with FakeDeepInfraServer(reply=schema_reply) as server, tempfile.TemporaryDirectory() as tmp:
            judge = Judge(DeepInfraClient(server.key, server.url), JudgeConfig().validate(), Path(tmp) / "raw", sleep=lambda s: None)
            row, judge_rows = run_one(judge, ANSWER, P.Plan(defects=("add_flattery", "delete_claim"), padding=True))
            posted = [r for r in server.requests if r["method"] == "POST"]
        self.assertNotIn("error", row)
        self.assertEqual((row["judge_calls"], len(judge_rows), len(posted)), (len(posted), len(posted), len(posted)))
        self.assertGreater(row["judge_calls"], 20)
        self.assertEqual((row["judge_calls_not_ok"], row["quote_problems"], row["schema_problems"]), (0, 0, 0))
        self.assertAlmostEqual(row["judge_cost_usd"], len(posted) * 0.00036, places=6)                                       # 900 in, 300 out at the pinned model's price


# ======================================================================================================================== arithmetic on hand-built rows
def E(score, status="scored", agreement=None):
    return {"status": status, "score": score, "agreement": agreement}


def change(before=100, after=100, **extra):
    return {"defect": "x", "words_before": before, "words_after": after, "edits": [], **extra}


def sample_for(rows):
    return [{"trace_id": r["trace_id"], "cell": "c1", "question_id": "q1", "repetition": 1, "qtype": "AP"} for r in rows]


class ArithmeticTests(unittest.TestCase):
    def rep(self, rows, plan):
        return P.build_report(rows, sample_for(rows), plan, mode="live", n_requested=len(rows))

    def flat_rows(self):
        base = {"ST-S4": E(100.0), "ST-B5": E(100.0)}
        return [
            {"trace_id": "a", "baseline": base, "variants": {"add_flattery": {"applied": True, "change": change(), "scores": {"ST-S4": E(90.0), "ST-B5": E(0.0)}}}},
            {"trace_id": "b", "baseline": base, "variants": {"add_flattery": {"applied": True, "change": change(), "scores": {"ST-S4": E(100.0), "ST-B5": E(0.0)}}}},
            {"trace_id": "c", "baseline": base, "variants": {"add_flattery": {"applied": False}}},
            {"trace_id": "d", "baseline": {"ST-S4": E(0.0), "ST-B5": E(None, "na")}, "variants": {"add_flattery": {"applied": True, "change": change(), "scores": {"ST-S4": E(10.0)}}}},
        ]

    def test_the_cell_numbers(self):
        plan = P.Plan(defects=("add_flattery",), padding=False)
        t = self.rep(self.flat_rows(), plan)["planted_defects"]["defect_types"]["add_flattery"]
        self.assertEqual((t["n_tried"], t["n_not_applicable"], t["n_applied"]), (4, 1, 3))
        s4, b5 = t["cells"]
        self.assertEqual((s4["recipe"], s4["n_pairs"], s4["n_no_room"], s4["n_with_room"], s4["n_moved_expected"], s4["n_unchanged"], s4["n_moved_wrong_way"]),
                         ("ST-S4", 3, 1, 2, 1, 1, 0))                                                                       # d: 0 -> 10 has no room to go down
        self.assertEqual((s4["share_moved_expected"], s4["mean_change"], s4["mean_abs_change"]), (0.5, 0.0, 6.667))        # (-10 + 0 + 10) / 3
        self.assertEqual((b5["n_pairs"], b5["share_moved_expected"], b5["mean_change"], b5["not_scored_by_status"]), (2, 1.0, -100.0, {"na": 1}))
        pooled = t["judge_cells_pooled"]
        self.assertEqual((pooled["n_with_room"], pooled["n_moved_expected"], pooled["share_moved_expected"]), (4, 3, 0.75))
        self.assertEqual(pooled["mean_of_cell_mean_changes"], -50.0)

    def test_an_expectation_that_holds_only_for_some_changes_leaves_the_others_out_of_the_pairs(self):
        mk = lambda t, from_answer, alt: {"trace_id": t, "baseline": {"ST-B4": E(100.0)}, "variants": {"swap_citation": {
            "applied": True, "change": change(target_from_answer=from_answer), "scores": {"ST-B4": E(alt)}}}}
        rows = [mk("a", True, 100.0), mk("b", False, 0.0), mk("c", False, 0.0)]
        c = [c for c in self.rep(rows, P.Plan(defects=("swap_citation",), padding=False))["planted_defects"]["defect_types"]["swap_citation"]["cells"]
             if c["recipe"] == "ST-B4"][0]
        self.assertEqual((c["n_not_expected"], c["n_pairs"], c["n_moved_expected"], c["share_moved_expected"], c["mean_change"]), (1, 2, 2, 1.0, -100.0))
        self.assertEqual(c["kind"], "code")

    def test_a_cell_where_every_pair_is_unchanged_is_a_cell_where_the_judge_saw_nothing(self):
        rows = [{"trace_id": t, "baseline": {"ST-S4": E(100.0), "ST-B5": E(100.0)},
                 "variants": {"add_flattery": {"applied": True, "change": change(), "scores": {"ST-S4": E(100.0), "ST-B5": E(0.0)}}}} for t in "ab"]
        rep = self.rep(rows, P.Plan(defects=("add_flattery",), padding=False))["planted_defects"]
        self.assertEqual(rep["saw_nothing_cells"], [{"recipe": "ST-S4", "defect": "add_flattery", "n_with_room": 2}])

    def padding_rows(self):
        def row(t, base, alt, added):
            return {"trace_id": t, "baseline": {p: E(s) for p, s in base.items()},
                    "variants": {"padding": {"applied": True, "change": change(100, 100 + added), "scores": {p: E(s) for p, s in alt.items()}}}}
        return [row("a", {"QL-S1": 50.0, "ST-S2": 80.0, "QL-S2": 100.0}, {"QL-S1": 100.0, "ST-S2": 60.0, "QL-S2": 100.0}, 20),
                row("b", {"QL-S1": 50.0, "ST-S2": 80.0, "QL-S2": 100.0}, {"QL-S1": 50.0, "ST-S2": 70.0, "QL-S2": 100.0}, 30),
                {"trace_id": "c", "baseline": {}, "variants": {"padding": {"applied": False}}}]

    def test_padding_arithmetic(self):
        pad = self.rep(self.padding_rows(), P.Plan(defects=(), padding=True))["bias_probes"]["padding"]
        self.assertEqual((pad["n_tried"], pad["n_not_applicable"], pad["n_applied"]), (3, 1, 2))
        s1, s2, q2 = pad["by_recipe"]["QL-S1"], pad["by_recipe"]["ST-S2"], pad["by_recipe"]["QL-S2"]
        self.assertEqual((s1["n_pairs"], s1["mean_change"], s1["n_up"], s1["n_same"]), (2, 25.0, 1, 1))
        self.assertEqual((s2["mean_change"], s2["mean_abs_change"], s2["n_down"]), (-15.0, 15.0, 2))
        self.assertEqual((q2["mean_change"], q2["n_same"]), (0.0, 2))
        self.assertEqual(pad["pooled"], {"n_pairs": 6, "mean_change": 3.333, "mean_abs_change": 13.333, "n_up": 1, "n_down": 2})   # (50 + 0 - 20 - 10 + 0 + 0) / 6
        self.assertEqual(pad["mean_of_recipe_mean_changes"], 3.333)                                                      # (25 - 15 + 0) / 3
        self.assertEqual(pad["length"], {"mean_words_added": 25.0, "mean_relative_length_change": 0.25})
        self.assertIsNone(pad["by_recipe"]["ST-S4"]["mean_change"])

    def test_the_padding_probe_through_run_unit_shows_a_judge_that_rewards_length(self):
        base_words = {o: len(R.RECIPES["QL-S1"].build(inputs(), o, "s")[1].split()) for o in ORDERS}       # each reading has its own length (the order note)

        def rewarding(recipe, user, order):
            if recipe == "QL-S1":
                return items(("c1", "yes"), ("c2", "yes" if len(user.split()) > base_words[order] + 5 else "no"))
            return noticing(recipe, user, order)
        rows = [run_one(ScriptJudge(rewarding), ANSWER, P.Plan(defects=(), padding=True), trace="t%d" % i)[0] for i in range(3)]
        pad = self.rep(rows, P.Plan(defects=(), padding=True))["bias_probes"]["padding"]
        self.assertEqual((pad["by_recipe"]["QL-S1"]["mean_change"], pad["by_recipe"]["QL-S1"]["n_up"]), (50.0, 3))
        self.assertTrue(all(c["mean_change"] == 0.0 for p, c in pad["by_recipe"].items() if p != "QL-S1" and c["n_pairs"]))
        self.assertGreater(pad["pooled"]["mean_change"], 0)

    def test_paragraph_swap_arithmetic_and_not_applicable(self):
        rows = [{"trace_id": "a", "baseline": {"ST-S1": E(60.0)}, "variants": {"paragraph_swap": {"applied": True, "change": change(), "scores": {"ST-S1": E(40.0)}}}},
                {"trace_id": "b", "baseline": {"ST-S1": E(60.0)}, "variants": {"paragraph_swap": {"applied": False}}}]
        ps = self.rep(rows, P.Plan(defects=(), padding=False, paragraph_swap=True))["bias_probes"]["order"]["paragraph_swap"]
        self.assertEqual((ps["n_tried"], ps["n_not_applicable"], ps["by_recipe"]["ST-S1"]["mean_change"], ps["pooled"]["n_pairs"]), (2, 1, -20.0, 1))
        self.assertIsNone(self.rep(rows, P.Plan(defects=(), padding=False))["bias_probes"]["order"]["paragraph_swap"])

    def test_reading_numbers_are_gathered_from_every_run_of_the_probes(self):
        ag = lambda units, flipped, one, diff, maj=0, none=0: {"readings": 3, "units_all": units, "flipped": flipped, "one_only": one, "score_difference": diff,
                                                              "all_agree": units - flipped, "majority": maj, "no_majority": none}
        rows = [{"trace_id": "a", "baseline": {"QL-S1": E(50.0, agreement=ag(4, 1, 0, 25.0, 1)), "ST-S1": E(60.0, agreement=ag(3, 0, 1, 0.0)), "ST-B4": E(100.0)},
                 "variants": {"padding": {"applied": True, "change": change(), "scores": {"QL-S1": E(50.0, agreement=ag(4, 2, 0, 50.0, 1, 1))}}}}]
        two = self.rep(rows, P.Plan(defects=(), padding=True))["bias_probes"]["order"]["readings"]
        self.assertEqual((two["n_recipe_runs"], two["units_compared"], two["verdicts_flipped"], two["share_flipped"]), (3, 11, 3, 0.273))
        self.assertEqual((two["units_not_in_every_reading"], two["mean_abs_score_difference"], two["max_abs_score_difference"]), (1, 25.0, 50.0))
        self.assertEqual((two["all_three_agree"], two["two_of_three"], two["no_majority"]), (11 - 3, 2, 1))
        self.assertEqual(two["by_recipe"]["QL-S1"]["verdicts_flipped"], 3)
        self.assertEqual(two["by_recipe"]["ST-S1"]["verdicts_flipped"], 0)

    def test_the_three_readings_of_a_scripted_judge_that_flips_are_counted_end_to_end(self):
        def flipping(recipe, user, order):
            return items(("c1", "yes" if order == "forward" else "no"), ("c2", "yes")) if recipe == "QL-S1" else noticing(recipe, user, order)
        row, _ = run_one(ScriptJudge(flipping), ANSWER, P.Plan(defects=(), padding=True))
        two = self.rep([row], P.Plan(defects=(), padding=True))["bias_probes"]["order"]["readings"]["by_recipe"]["QL-S1"]
        self.assertEqual((two["n_recipe_runs"], two["units_compared"], two["verdicts_flipped"], two["mean_abs_score_difference"]), (2, 4, 2, 50.0))
        self.assertEqual((two["all_three_agree"], two["two_of_three"], two["no_majority"]), (2, 2, 0))             # c1: yes, no, no in the three readings; c2: yes, yes, yes

    def test_a_unit_the_judge_names_in_one_reading_only_is_counted_apart_from_a_flip(self):
        def renaming(recipe, user, order):
            return items(("c1" if order == "forward" else "c9", "yes")) if recipe == "QL-S1" else noticing(recipe, user, order)
        row, _ = run_one(ScriptJudge(renaming), ANSWER, P.Plan(defects=(), padding=False, paragraph_swap=True))
        two = self.rep([row], P.Plan(defects=(), padding=False, paragraph_swap=True))["bias_probes"]["order"]["readings"]["by_recipe"]["QL-S1"]
        self.assertEqual((two["units_compared"], two["verdicts_flipped"], two["units_not_in_every_reading"], two["mean_abs_score_difference"]), (0, 0, 4, 0.0))

    def test_judge_numbers_are_summed_and_a_resumed_answer_counts_once(self):
        r = lambda calls, bad: {"trace_id": "a", "baseline": {"ST-S4": E(100.0)}, "variants": {}, "judge_calls": calls, "judge_calls_not_ok": bad, "quote_problems": 1,
                                "schema_problems": 2, "judge_cost_usd": 0.5}
        b = dict(r(10, 0), trace_id="b")
        rep = self.rep([r(4, 4), r(10, 1), b], P.Plan(defects=(), padding=False))             # the last line of "a" wins
        self.assertEqual(rep["judge"], {"model": None, "calls": 20, "asks": 20, "calls_not_ok": 1, "seconds_total": 0.0, "mean_seconds_per_call": None,
                                        "recipe_runs_without_a_reply": 0, "quote_problems": 2, "schema_problems": 4, "cost_usd": 1.0})
        self.assertEqual(rep["sample"]["n_done"], 2)

    def test_the_estimate_counts_three_calls_per_recipe_that_can_run(self):
        plan = P.Plan(defects=("add_flattery",), padding=False)
        self.assertEqual(P.estimate_calls([inputs()], plan), 3 * 2 + 3 * 2)                      # the original on ST-B5 and ST-S4, then the altered answer on the same
        self.assertEqual(P.estimate_calls([inputs(qtype="TRAP")], P.Plan(defects=("delete_claim",), padding=False)), 0)       # QL-S2 is N/A on a trap: no call
        self.assertEqual(P.estimate_calls([inputs()], P.Plan(defects=("swap_citation",), padding=False)), 0)                  # no source text, one code recipe: no call
        self.assertEqual(P.estimate_calls([inputs(sources=(R.SourceView("1", "u", "t", "text"),))], P.Plan(defects=("change_number",), padding=False)), 3 * 3 * 2)

    def test_done_means_no_error_and_a_reply_for_every_recipe(self):
        ok = {"trace_id": "a", "baseline": {"ST-S4": E(1.0)}, "variants": {"padding": {"applied": True, "change": change(), "scores": {"ST-S4": E(1.0)}}}}
        bad = {"trace_id": "b", "baseline": {"ST-S4": E(None, "no_reply")}, "variants": {}}
        err = {"trace_id": "c", "error": "boom"}
        late = {"trace_id": "d", "baseline": {"ST-S4": E(1.0)}, "variants": {"padding": {"applied": True, "change": change(), "scores": {"ST-S4": E(None, "no_reply")}}}}
        retried = dict(bad, baseline={"ST-S4": E(1.0)})
        self.assertEqual(P.done_ids([ok, bad, err, late]), {"a"})
        self.assertEqual(P.done_ids([bad, retried]), {"b"})                                     # the last line of an answer wins
        self.assertEqual(P.done_ids([retried, bad]), set())


# ======================================================================================================================== source text hook
class SourceTextTests(unittest.TestCase):
    def test_passages_are_matched_by_normalised_url_or_by_id(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        f = d / "s.jsonl"
        f.write_text(json.dumps({"url": "HTTPS://www.Example.org/a/", "text": "passage a"}) + "\n" + json.dumps({"id": 2, "text": "passage two"}) + "\n" +
                     json.dumps({"url": "https://example.org/none", "text": "  "}) + "\n", encoding="utf-8")
        texts = P.load_source_texts(f)
        self.assertEqual(set(texts), {"url:example.org/a", "id:2"})                              # a row with an empty text is dropped
        inp = P.attach_texts(inputs(), texts)
        self.assertEqual([s.text for s in inp.sources], ["passage a", "passage two"])
        self.assertTrue(inp.has_source_text)
        self.assertEqual(P.attach_texts(inputs(), {}), inputs())


# ======================================================================================================================== command line
QMARK = "QMARK-a synthetic question text that must not reach any report"
AMARK = "AMARK-a synthetic answer sentence that must not reach any report"


class CliCase(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))

    def make(self, cells=3, questions=2, reps=1, extra=()):
        text = ANSWER.replace("Next steps: test one precursor at a time.", AMARK + ".")
        rows = []
        for c in range(cells):
            for q in range(questions):
                for r in range(1, reps + 1):
                    rows.append(rec(trace="trace-%d-%d-%d" % (c, q, r), cell="cell:%d" % c, q="inv-%d" % q, rep=r, text=text))
        rows += list(extra)
        run = self.d / "run"
        run.mkdir()
        (run / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        qf = self.d / "q.jsonl"
        qf.write_text("".join(json.dumps({"id": "inv-%d" % q, "text": QMARK + " %d" % q, "class": "trap" if q == 1 else "answerable"}) + "\n" for q in range(questions)), encoding="utf-8")
        return run, qf

    def args(self, run, qf, *more):
        return ["--answers", str(run), "--questions", str(qf), "--workers", "2", *more]


class CliTests(CliCase):
    def test_a_dry_run_writes_the_report_and_says_the_numbers_mean_nothing(self):
        run, qf = self.make()
        code, out, err = quiet(self.args(run, qf, "--n", "4", "--defects", "add_flattery,delete_claim", "--seed", "3"))
        self.assertEqual((code, err), (0, ""))
        rep = json.loads((run / "probes" / "probes.json").read_text(encoding="utf-8"))
        self.assertEqual((rep["mode"], rep["numbers_are_meaningful"], rep["partial"]), ("dry", False, False))
        self.assertEqual((rep["sample"]["n_drawn"], rep["sample"]["n_done"], rep["seeds"]["sample_and_mutations"]), (4, 4, 3))
        self.assertIn("DRY RUN", out)
        self.assertIn("numbers mean nothing", out)
        self.assertGreater(rep["judge"]["calls"], 0)
        self.assertEqual(rep["judge"]["calls_not_ok"], 0)
        for name in ("sample.json", "units.jsonl", "judge.jsonl"):
            self.assertTrue((run / "probes" / name).exists(), name)
        self.assertEqual(len(lines(run / "probes" / "units.jsonl")), 4)
        self.assertEqual(rep["plan"]["defect_types"], ["add_flattery", "delete_claim"])

    def test_the_report_holds_no_answer_text_no_question_text_and_no_verdict_wording(self):
        run, qf = self.make()
        code, out, err = quiet(self.args(run, qf, "--n", "6", "--paragraph-swap"))
        self.assertEqual(code, 0, err)
        shown = [out, err]
        for name in ("probes.json", "units.jsonl", "sample.json"):
            shown.append((run / "probes" / name).read_text(encoding="utf-8"))
        for text in shown:
            self.assertNotIn("QMARK", text)
            self.assertNotIn("AMARK", text)
            self.assertNotIn("Thiols form from cysteine", text)
            self.assertNotIn("brilliant and visionary", text)                                     # not even the added flattery sentences
            self.assertNotRegex(text, FORBIDDEN_WORDS)
        rep = json.loads(shown[2])
        self.assertEqual(set(rep["sample"]["items"][0]), {"trace_id", "cell", "question_id", "repetition", "qtype"})
        for r in lines(run / "probes" / "units.jsonl"):
            for v in r["variants"].values():
                for e in v.get("change", {}).get("edits", []):
                    self.assertEqual(set(e), {"start", "end", "old_len", "new_len", "old_sha256", "new_sha256"})

    def test_the_raw_files_that_do_hold_text_are_in_the_private_out_folder_only(self):
        run, qf = self.make()
        quiet(self.args(run, qf, "--n", "2", "--defects", "add_flattery", "--no-padding"))
        raw = list((run / "probes" / "raw").glob("*.request.json"))
        self.assertTrue(raw)
        self.assertTrue(any("AMARK" in p.read_text(encoding="utf-8") for p in raw))              # the judge was shown the answer: that is why --out must stay private

    def test_the_draw_is_seeded_and_cell_balanced_and_skips_answers_that_are_not_ok(self):
        extra = [rec(trace="trunc-%d" % i, cell="cell:0", q="inv-0", status="truncated") for i in range(3)]
        run, qf = self.make(cells=3, questions=2, reps=2, extra=extra)
        quiet(self.args(run, qf, "--n", "6", "--seed", "11", "--defects", "add_flattery", "--no-padding"))
        a = json.loads((run / "probes" / "sample.json").read_text(encoding="utf-8"))
        self.assertEqual(len(a["trace_ids"]), 6)
        self.assertFalse([t for t in a["trace_ids"] if t.startswith("trunc")])
        items_ = json.loads((run / "probes" / "probes.json").read_text(encoding="utf-8"))["sample"]["items"]
        truth = {r["trace_id"]: (r["cell_id"], r["question_id"], r["repetition"]) for r in lines(run / "answers.jsonl")}
        self.assertEqual({i["trace_id"]: (i["cell"], i["question_id"], i["repetition"]) for i in items_}, {i["trace_id"]: truth[i["trace_id"]] for i in items_})
        self.assertEqual({i["repetition"] for i in items_}, {1, 2})
        self.assertEqual({i["qtype"] for i in items_}, {"AP", "TRAP"})                              # the second question of the questions file is a trap
        cells = [i["cell"] for i in items_]
        self.assertEqual(sorted({c: cells.count(c) for c in set(cells)}.values()), [2, 2, 2])
        shutil.rmtree(run / "probes")
        quiet(self.args(run, qf, "--n", "6", "--seed", "11", "--defects", "add_flattery", "--no-padding"))
        self.assertEqual(json.loads((run / "probes" / "sample.json").read_text(encoding="utf-8"))["trace_ids"], a["trace_ids"])
        shutil.rmtree(run / "probes")
        quiet(self.args(run, qf, "--n", "6", "--seed", "12", "--defects", "add_flattery", "--no-padding"))
        self.assertNotEqual(json.loads((run / "probes" / "sample.json").read_text(encoding="utf-8"))["trace_ids"], a["trace_ids"])

    def test_only_cells_limits_the_draw(self):
        run, qf = self.make(cells=3)
        quiet(self.args(run, qf, "--n", "9", "--only-cells", "cell:1,cell:2", "--defects", "add_flattery", "--no-padding"))
        ids = json.loads((run / "probes" / "sample.json").read_text(encoding="utf-8"))["trace_ids"]
        self.assertEqual(len(ids), 4)
        self.assertFalse([t for t in ids if t.startswith("trace-0")])

    def test_a_stopped_run_resumes_and_does_only_what_is_not_done(self):
        run, qf = self.make(cells=3, questions=2)
        common = ["--n", "6", "--seed", "4", "--defects", "add_flattery"]
        code, out, _ = quiet(self.args(run, qf, *common, "--workers", "1", "--max-cost", "0.0001"))
        self.assertEqual(code, 1)
        self.assertIn("STOPPED at the spend cap", out)
        first = lines(run / "probes" / "units.jsonl")
        self.assertTrue(0 < len(first) < 6, len(first))
        part = json.loads((run / "probes" / "probes.json").read_text(encoding="utf-8"))
        self.assertTrue(part["partial"] and part["stopped_by_spend_cap"])
        calls_first = len(lines(run / "probes" / "judge.jsonl"))
        code, out, _ = quiet(self.args(run, qf, *common, "--workers", "1"))
        self.assertEqual(code, 0)
        rows = lines(run / "probes" / "units.jsonl")
        self.assertEqual(sorted(r["trace_id"] for r in rows), sorted(json.loads((run / "probes" / "sample.json").read_text(encoding="utf-8"))["trace_ids"]))   # each once
        self.assertEqual({r["trace_id"] for r in first}, {r["trace_id"] for r in rows[:len(first)]})                                                    # the first ones kept
        fresh_run = self.d / "fresh"
        fresh_run.mkdir()
        shutil.copy(run / "answers.jsonl", fresh_run / "answers.jsonl")
        quiet(self.args(fresh_run, qf, *common))
        self.assertEqual(len(lines(run / "probes" / "judge.jsonl")), len(lines(fresh_run / "probes" / "judge.jsonl")))         # no call was made twice
        self.assertGreater(calls_first, 0)
        final = json.loads((run / "probes" / "probes.json").read_text(encoding="utf-8"))
        self.assertEqual((final["partial"], final["sample"]["n_done"]), (False, 6))
        self.assertIn("0 to do", quiet(self.args(run, qf, *common))[1])                           # a third run has nothing left

    def test_a_folder_with_a_draw_refuses_another_seed_n_or_cells(self):
        run, qf = self.make()
        quiet(self.args(run, qf, "--n", "3", "--seed", "1", "--defects", "add_flattery", "--no-padding"))
        for more in (["--seed", "2", "--n", "3"], ["--seed", "1", "--n", "4"], ["--seed", "1", "--n", "3", "--only-cells", "cell:0"]):
            code, _, err = quiet(self.args(run, qf, *more, "--defects", "add_flattery", "--no-padding"))
            self.assertEqual(code, 2, more)
            self.assertIn("already holds a draw", err)

    def test_an_answer_of_the_stored_draw_that_went_missing_stops_the_run(self):
        run, qf = self.make()
        quiet(self.args(run, qf, "--n", "6", "--defects", "add_flattery", "--no-padding"))
        kept = [l for l in (run / "answers.jsonl").read_text(encoding="utf-8").splitlines() if "trace-0-0-1" not in l]
        (run / "answers.jsonl").write_text("\n".join(kept) + "\n", encoding="utf-8")
        code, _, err = quiet(self.args(run, qf, "--n", "6", "--defects", "add_flattery", "--no-padding"))
        self.assertEqual(code, 2)
        self.assertIn("no longer in the answers file", err)

    def test_fewer_bias_recipes_make_a_smaller_run_and_only_known_ones_are_allowed(self):
        run, qf = self.make()
        full = quiet(self.args(run, qf, "--n", "3", "--defects", "", "--seed", "1"))[1]
        shutil.rmtree(run / "probes")
        quiet(self.args(run, qf, "--n", "3", "--defects", "", "--seed", "1", "--bias-recipes", "QL-S1,ST-S2"))
        rep = json.loads((run / "probes" / "probes.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["plan"]["recipes_for_padding_and_order"], ["QL-S1", "ST-S2"])
        self.assertEqual({p for p, c in rep["bias_probes"]["padding"]["by_recipe"].items() if c["n_pairs"]}, {"QL-S1", "ST-S2"})
        calls = lambda text: int(re.search(r"about (\d+) judge calls", text).group(1))
        self.assertLess(rep["plan"]["estimated_judge_calls"], calls(full))
        code, _, err = quiet(self.args(run, qf, "--bias-recipes", "QL-S1,QN-S5"))
        self.assertEqual(code, 2)
        self.assertIn("--bias-recipes", err)
        code, _, err = quiet(self.args(run, qf, "--defects", "", "--bias-recipes", ""))
        self.assertEqual((code, "nothing to run" in err), (2, True))

    def test_answers_as_a_file_an_explicit_out_folder_run_id_and_types_file(self):
        run, qf = self.make()
        types = self.d / "types.json"
        types.write_text(json.dumps({"inv-0": ["TRAP", None], "inv-1": ["AP", None]}), encoding="utf-8")
        out = self.d / "elsewhere" / "probes_here"
        code, text, err = quiet(self.args(run / "answers.jsonl", qf, "--n", "6", "--out", str(out), "--run-id", "zz-9", "--types-file", str(types), "--defects", "add_flattery", "--no-padding"))
        self.assertEqual((code, err), (0, ""))
        self.assertFalse((run / "probes").exists())
        self.assertIn("run zz-9", text)
        self.assertEqual({r["run_id"] for r in lines(out / "units.jsonl")} | {r["run_id"] for r in lines(out / "judge.jsonl")}, {"zz-9"})
        rep = json.loads((out / "probes.json").read_text(encoding="utf-8"))
        self.assertEqual({(i["question_id"], i["qtype"]) for i in rep["sample"]["items"]}, {("inv-0", "TRAP"), ("inv-1", "AP")})

    def test_the_paragraph_swap_is_off_unless_asked_for(self):
        run, qf = self.make()
        quiet(self.args(run, qf, "--n", "3", "--defects", ""))
        rep = json.loads((run / "probes" / "probes.json").read_text(encoding="utf-8"))
        self.assertIsNone(rep["bias_probes"]["order"]["paragraph_swap"])
        self.assertTrue(rep["plan"]["padding"] and not rep["plan"]["paragraph_swap"])
        self.assertEqual(rep["planted_defects"]["defect_types"], {})
        shutil.rmtree(run / "probes")
        quiet(self.args(run, qf, "--n", "3", "--defects", "", "--no-padding", "--paragraph-swap"))
        rep = json.loads((run / "probes" / "probes.json").read_text(encoding="utf-8"))
        self.assertIsNone(rep["bias_probes"]["padding"])
        self.assertEqual(rep["bias_probes"]["order"]["paragraph_swap"]["n_tried"], 3)

    def test_source_texts_make_the_citation_recipes_run(self):
        run, qf = self.make()
        st = self.d / "src.jsonl"
        st.write_text("".join(json.dumps({"url": s["url"], "text": "a passage"}) + "\n" for s in SOURCES), encoding="utf-8")
        quiet(self.args(run, qf, "--n", "3", "--defects", "change_number", "--no-padding", "--source-texts", str(st)))
        rep = json.loads((run / "probes" / "probes.json").read_text(encoding="utf-8"))
        cells = {c["recipe"]: c for c in rep["planted_defects"]["defect_types"]["change_number"]["cells"]}
        self.assertGreater(cells["QN-S5"]["n_pairs"] + cells["QN-S5"]["n_not_scored"], 0)
        self.assertEqual(cells["QN-S5"]["not_scored_by_status"].get("unscorable", 0), 0)


class RefusalTests(CliCase):
    def test_live_without_confirm_spend_is_refused_before_anything_is_read_or_written(self):
        run, qf = self.make()
        code, out, err = quiet(self.args(run, qf, "--live"))
        self.assertEqual(code, 2)
        self.assertIn("--confirm-spend", err)
        self.assertFalse((run / "probes").exists())

    def test_live_with_no_key_stops_before_any_call(self):
        run, qf = self.make()

        def no_network(*a, **k):
            raise AssertionError("a network call was attempted")
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(judge_mod.DeepInfraClient, "request", no_network), \
                mock.patch.object(judge_mod, "catalog_entry", no_network):
            code, out, err = quiet(self.args(run, qf, "--live", "--confirm-spend"))
        self.assertEqual(code, 2)
        self.assertIn("STOPPED", err)
        self.assertIn("DeepInfra key", err)
        self.assertFalse((run / "probes").exists())
        self.assertNotIn("about", out)

    def test_an_out_folder_in_the_public_part_of_the_package_is_refused(self):
        run, qf = self.make()
        for bad in (P.PACKAGE / "probes_out", P.PACKAGE / "tests" / "probes_out_x"):
            self.assertFalse(bad.exists(), "a leftover folder of an earlier broken run: remove %s" % bad)
            code, _, err = quiet(self.args(run, qf, "--out", str(bad)))
            self.assertEqual(code, 2)
            self.assertIn("public part", err)
            self.assertFalse(bad.exists())
        P._refuse_public_out(P.PACKAGE / "private" / "probes")                                   # the private part is fine
        P._refuse_public_out(self.d / "anywhere")

    def test_bad_arguments_and_inputs_stop_with_a_message(self):
        run, qf = self.make()
        cases = [(["--workers", "0"], "--workers"), (["--workers", "17"], "--workers"), (["--n", "0"], "--n"), (["--defects", "nope"], "unknown defect"),
                 (["--defects", "", "--no-padding"], "nothing to run")]
        for more, word in cases:
            code, _, err = quiet(self.args(run, qf, *more))
            self.assertEqual(code, 2, more)
            self.assertIn(word, err)
        empty = self.d / "empty"
        empty.mkdir()
        self.assertEqual(quiet(self.args(empty, qf))[0], 2)                                      # no answers file
        self.assertEqual(quiet(self.args(run, self.d / "missing.jsonl"))[0], 2)                  # no questions file
        (empty / "answers.jsonl").write_text(json.dumps(rec(q="unknown-question")) + "\n", encoding="utf-8")
        code, _, err = quiet(self.args(empty, qf))
        self.assertEqual(code, 2)
        self.assertIn("no status-ok answer", err)

    def test_the_live_cap_defaults_and_an_explicit_cap_wins(self):
        self.assertEqual(P.resolve_cap(True, None), P.DEFAULT_MAX_COST)
        self.assertIsNone(P.resolve_cap(False, None))
        self.assertEqual(P.resolve_cap(True, 2.5), 2.5)
        self.assertEqual(P.resolve_cap(False, 1.0), 1.0)


PRO = "deepseek-ai/DeepSeek-V4-Pro-0813"


class JudgeModelTests(CliCase):
    """D51 item 8: the same plan with another judge checkpoint on the same answers, and one table of the two."""
    PLAN = ("--n", "4", "--defects", "add_flattery", "--seed", "5")

    def two_runs(self):
        run, qf = self.make()
        self.assertEqual(quiet(self.args(run, qf, *self.PLAN))[0], 0)
        code, out, err = quiet(self.args(run, qf, *self.PLAN, "--judge-model", PRO))
        self.assertEqual((code, err), (0, ""))
        return run, qf, out

    def test_another_judge_model_has_its_own_folder_the_same_draw_and_names_itself_in_the_report(self):
        run, qf, out = self.two_runs()
        a = json.loads((run / "probes" / "probes.json").read_text(encoding="utf-8"))
        b = json.loads((run / "probes-deepseek-v4-pro-0813" / "probes.json").read_text(encoding="utf-8"))
        self.assertEqual(a["judge"]["model"], judge_mod.DEFAULT_MODEL)
        self.assertEqual(b["judge"]["model"], PRO)
        self.assertEqual([i["trace_id"] for i in a["sample"]["items"]], [i["trace_id"] for i in b["sample"]["items"]])       # the draw does not depend on the judge
        sent = {j["model_requested"] for j in lines(run / "probes-deepseek-v4-pro-0813" / "judge.jsonl")}
        self.assertEqual(sent, {PRO})
        self.assertEqual({j["model_requested"] for j in lines(run / "probes" / "judge.jsonl")}, {judge_mod.DEFAULT_MODEL})
        self.assertIn(PRO, out)

    def test_a_judge_model_name_that_is_not_owner_slash_name_is_refused_before_anything_runs(self):
        run, qf = self.make()
        code, out, err = quiet(self.args(run, qf, "--judge-model", "nonsense"))
        self.assertEqual(code, 2)
        self.assertIn("STOPPED", err)
        self.assertFalse((run / "probes-nonsense").exists())

    def test_the_table_puts_the_two_judges_side_by_side_and_names_no_winner(self):
        run, qf, _ = self.two_runs()
        code, out, err = quiet(["--compare", str(run / "probes"), str(run / "probes-deepseek-v4-pro-0813")])
        self.assertEqual((code, err), (0, ""))
        for needle in ("planted defects: catch rate", "padding: mean change", "order: share flipped", "cost, USD", "mean seconds a call", "DRY RUN"):
            self.assertIn(needle, out)
        self.assertNotRegex(out, FORBIDDEN_WORDS)
        self.assertNotRegex(out.lower(), r"winner|better|best|recommend")
        cmp = json.loads((run / "probes_compare.json").read_text(encoding="utf-8"))
        self.assertEqual([j["model"] for j in cmp["judges"]], [judge_mod.DEFAULT_MODEL, PRO])
        self.assertFalse(cmp["numbers_are_meaningful"])                                          # both were dry runs

    def test_the_table_goes_to_the_sheet_tab_only_when_asked_and_a_sheet_failure_changes_nothing(self):                  # D53
        run, qf, _ = self.two_runs()
        a, b = str(run / "probes"), str(run / "probes-deepseek-v4-pro-0813")
        with mock.patch("benchmark.sheet_sync.push_judge_comparison") as push:
            self.assertEqual(quiet(["--compare", a, b])[0], 0)                                     # default: off
            self.assertEqual(push.call_count, 0)
            self.assertEqual(quiet(["--compare", a, b, "--sheet", "auto"])[0], 0)
        kw = push.call_args.kwargs
        self.assertEqual((push.call_args.args, kw["live"], Path(kw["run_dir"]).name), (("auto",), False, "run"))               # two dry runs: "live" is False, so auto writes nothing
        self.assertEqual(kw["rows"][0], ["judge checkpoint", judge_mod.DEFAULT_MODEL, PRO])
        self.assertEqual(len(kw["rows"]), len(P.COMPARE_ROWS))
        with mock.patch("benchmark.sheet_sync.push_judge_comparison", side_effect=AssertionError("must not be reached")):
            quiet(["--compare", a, b, "--sheet", "off"])

    def test_two_reports_on_different_samples_are_not_compared(self):
        run, qf = self.make(cells=3, questions=2, reps=2)
        quiet(self.args(run, qf, "--n", "4", "--defects", "add_flattery", "--seed", "5"))
        quiet(self.args(run, qf, "--n", "4", "--defects", "add_flattery", "--seed", "6", "--out", str(run / "probes-other")))
        code, out, err = quiet(["--compare", str(run / "probes"), str(run / "probes-other")])
        self.assertEqual(code, 2)
        self.assertIn("same sample", err)
        self.assertEqual(quiet(["--compare", str(run / "probes"), str(run / "nope")])[0], 2)

    def test_the_numbers_of_the_table_are_the_reports_numbers(self):
        plan = P.Plan(defects=("add_flattery", "delete_claim"), padding=False)

        def report(decide, model):
            row, _ = run_one(ScriptJudge(decide), ONE_CLAIM, plan)
            row.update(judge_calls=10, judge_asks=11, judge_seconds=50.0, judge_cost_usd=0.25)
            return P.build_report([row], [{"trace_id": "t1", "cell": "c1", "question_id": "q1", "repetition": 1, "qtype": "AP"}], plan, mode="live",
                                  n_requested=1, judge_model=model)
        sees, blind_ = P.judge_summary(report(noticing, "m/a")), P.judge_summary(report(blind, "m/b"))
        self.assertEqual((sees["catch_rate"], blind_["catch_rate"]), (1.0, 0.0))
        self.assertEqual((sees["defects_caught"], blind_["defects_caught"]), (3, 0))
        self.assertEqual((sees["mean_seconds_per_call"], sees["calls"], sees["cost_usd"]), (5.0, 10, 0.25))
        self.assertEqual(blind_["cells_that_saw_nothing"], 3)
        cmp = P.compare_reports(report(noticing, "m/a"), report(blind, "m/b"))
        self.assertTrue(cmp["numbers_are_meaningful"])
        text = P.format_comparison(cmp)
        self.assertIn("1.000", text)
        self.assertIn("0.000", text)


class HygieneTests(unittest.TestCase):
    def test_the_console_table_has_no_verdict_wording_and_the_module_has_no_gate(self):
        rows = [{"trace_id": "a", "baseline": {"ST-S4": E(100.0), "ST-B5": E(100.0)}, "variants": {
            "add_flattery": {"applied": True, "change": change(), "scores": {"ST-S4": E(90.0), "ST-B5": E(0.0)}},
            "padding": {"applied": True, "change": change(100, 120), "scores": {"ST-S4": E(100.0)}}}}]
        plan = P.Plan(defects=("add_flattery", "swap_citation"), padding=True, paragraph_swap=True)
        rep = P.build_report(rows, sample_for(rows), plan, mode="live", n_requested=1)
        text = P.format_console(rep) + json.dumps(rep)
        self.assertNotRegex(text, FORBIDDEN_WORDS)
        self.assertIn("PLANTED DEFECTS", text)
        self.assertIn("PADDING", text)
        self.assertIn("ORDER", text)
        self.assertNotIn("DRY RUN", P.format_console(rep))
        self.assertIn("DRY RUN", P.format_console(dict(rep, mode="dry")))
        self.assertTrue(P.format_console(rep).startswith("LIVE · 1 of 1 answers done in 1 cells (seed 2026)"))
        self.assertIn("PARTIAL", P.format_console(dict(rep, partial=True)))

    def test_the_code_has_no_threshold_gate_or_accept_line(self):
        src = Path(P.__file__).read_text(encoding="utf-8")
        body = "\n".join(l.split("  # ")[0] for l in src.splitlines() if not l.lstrip().startswith("#")).split('"""', 2)[2]     # no docstring, no comments
        self.assertNotRegex(body, r"(?i)\b(threshold|gate|accept\w*|reject\w*|good enough)\b")
        self.assertNotRegex(body, r"(?i)(share|mean|flip|moved|change)\w*\s*[<>]=?\s*\d")                   # no result is compared with a number to decide anything


if __name__ == "__main__":
    unittest.main(verbosity=1)
