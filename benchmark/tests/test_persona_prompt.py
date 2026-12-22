# Last updated: 2026-12-22 16:18 UTC · Claude (Sonnet 5.5, advisory) · NEW (D101, Lior 22 Dec 2026: "make sure our tests and mocks run on this new prompt"): checks that run on the REAL shared prompt file, so an edit of it is tested the day it is saved; every test skips where the private file is absent (a public clone)
"""Run:  /usr/local/bin/python3 benchmark/tests/test_persona_prompt.py   (from anywhere)

The other tests use made-up prompt text on purpose (no persona text is ever in this public folder). These read the real private prompt from disk, at the time the
test runs, and check what the code depends on: which file every launcher reads, the prompt rules the scorer derives from it, the pieces other modules cut out of
it by their headings, the private word list, and a whole dry run (fakes, nothing spent) with the real text as the system prompt. No text of the prompt is written
here or printed: a failure names the rule or the heading, never the words."""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import full_run, graph_improved, model_note, recipes, references, score_run, scoring
from benchmark.tests.test_full_run import Case as DryRunCase, run as run_full

PROMPT = full_run.DEFAULT_SYSTEM
WEIGHTS = full_run.PRIVATE / "parameters" / "weights_v0.2_PROPOSED.json"
FORBIDDEN = full_run.PRIVATE / "forbidden_words.txt"
TOOLS = Path(__file__).resolve().parents[1] / "tools"


def real_prompt() -> str:
    if not PROMPT.is_file():
        raise unittest.SkipTest("the private shared prompt is not on this machine")
    return PROMPT.read_text(encoding="utf-8")


class RealPromptFileTests(unittest.TestCase):
    def setUp(self):
        self.text = real_prompt()

    def test_the_file_is_not_empty_and_is_plain_text(self):
        self.assertGreater(len(self.text.split()), 50)
        self.assertNotIn("\x00", self.text)

    def test_every_launcher_that_names_a_prompt_file_names_this_one(self):
        """A launcher that pinned an older prompt file would run a different persona than the others; the default of full_run is the one file."""
        seen = {}
        for path in sorted(TOOLS.glob("*.command")):
            for name in re.findall(r"prompts/([A-Za-z0-9_.\-]+\.txt)", path.read_text(encoding="utf-8")):
                seen.setdefault(name, []).append(path.name)
        self.assertLessEqual(set(seen), {PROMPT.name}, "a launcher names another prompt file: %s" % {k: v for k, v in seen.items() if k != PROMPT.name})
        self.assertEqual(full_run.build_parser().parse_args(["plan"]).system_file, str(PROMPT))

    def test_the_models_own_note_section_is_in_the_prompt_and_the_splitter_cuts_there(self):
        self.assertIn(model_note.MARKER, self.text)
        answer, note = model_note.split_note("An answer.\n\n%s\nA short note." % model_note.MARKER)
        self.assertEqual((answer.strip(), (note or "").strip()), ("An answer.", "A short note."))

    def test_the_improved_graph_cell_finds_the_own_words_section(self):
        block = graph_improved.own_words_block(self.text)
        self.assertTrue(block, "no section whose heading ends in OWN WORDS: the improved graph cell would restate nothing")
        self.assertGreaterEqual(len(block.splitlines()), 2)             # the heading and at least one definition

    def test_the_persona_flags_prompt_is_built_from_the_real_text(self):
        system, user = references.persona_prompt("A synthetic question?", self.text)
        self.assertIn(self.text.strip(), user)
        self.assertTrue(system)

    def test_none_of_the_private_forbidden_words_is_in_the_prompt(self):
        if not FORBIDDEN.is_file():
            self.skipTest("no forbidden-word list on this machine")
        words = [w.strip().lower() for w in FORBIDDEN.read_text(encoding="utf-8").splitlines() if w.strip() and not w.startswith("#")]
        lowered = self.text.lower()
        hits = sum(1 for w in words if w in lowered)
        self.assertEqual(hits, 0, "%d word(s) of private/forbidden_words.txt are in the prompt" % hits)


class RealPromptRulesTests(unittest.TestCase):
    def setUp(self):
        self.text = real_prompt()
        self.rules = set(score_run.rules_in_prompt(self.text))

    def test_the_derived_rules_are_known_rules_and_follow_the_words_of_the_prompt(self):
        self.assertLessEqual(self.rules, set(score_run.RULE_PATTERNS))
        self.assertEqual("reading_line" in self.rules, bool(re.search(r"we read this as", self.text, re.I)))
        self.assertEqual("paraphrase_only" in self.rules, bool(re.search(r"paraphras", self.text, re.I)))

    def test_with_the_real_weights_exactly_the_parameters_whose_rule_is_missing_leave_the_index(self):
        if not WEIGHTS.is_file():
            self.skipTest("the private weights table is not on this machine")
        table = scoring.load_weights(WEIGHTS)
        for types in (("AP", None), ("TRAP", None), ("PRAC", "AP")):
            with_rules = scoring.question_weights(table, *types, rules=sorted(self.rules), test=2)
            without_any = scoring.question_weights(table, *types, rules=None, test=2)             # None: every rule counts
            dropped = {p for p in with_rules if with_rules[p] == 0 and without_any[p] > 0}
            expected = {pid for pid, spec in table.params.items() if without_any[pid] > 0 and any(r not in self.rules for r in spec.requires)}
            self.assertEqual(dropped, expected, types)
        self.assertEqual("ST-B1" in {p for p, s in table.params.items() if any(r not in self.rules for r in s.requires)}, "reading_line" not in self.rules)

    def test_the_weights_file_names_only_rules_the_scorer_can_read_from_a_prompt(self):
        if not WEIGHTS.is_file():
            self.skipTest("the private weights table is not on this machine")
        table = scoring.load_weights(WEIGHTS)
        needed = {r for spec in table.params.values() for r in spec.requires}
        self.assertLessEqual(needed, set(score_run.RULE_PATTERNS), "a parameter requires a rule that score_run cannot detect in the prompt text")


class RealPromptDryRunTests(DryRunCase):
    """The whole dry run (plan, preflight, answers, check, score, report) with the real prompt as the system prompt and fakes everywhere else."""

    def setUp(self):
        real_prompt()
        super().setUp()
        self.sys = PROMPT                                           # the real file, read where it is (never copied)
        table = json.loads(self.w.read_text(encoding="utf-8"))
        needs = {"ST-B1": ["reading_line"], "ST-B3": ["paraphrase_only"], "ST-B6": ["word_cap"]}
        for p in table["params"]:
            p["requires"] = needs.get(p["id"], [])
        self.w.write_text(json.dumps(table), encoding="utf-8")

    def test_every_stage_runs_on_the_real_prompt_and_the_run_records_what_it_read(self):
        text = PROMPT.read_text(encoding="utf-8")
        expected = score_run.resolve_rules(None, text)[0]
        rc, out, err = run_full(self.args("all"))
        self.assertEqual(rc, 0, out + err)
        for head in ("=== preflight ===", "=== answers ===", "=== check ===", "=== score ===", "=== report ===", "ALL STAGES DONE"):
            self.assertIn(head, out)
        self.assertIn("rules counted:", out)
        res = json.loads((self.out / "scoring" / "results.json").read_text(encoding="utf-8"))
        self.assertEqual((res["rules"], res["rules_source"]), (expected, "the text of the shared prompt"))
        setup = json.loads((self.out / "scoring" / "judge_setup.json").read_text(encoding="utf-8"))
        self.assertEqual(setup["rules_in_prompt"], expected)
        self.assertEqual(setup["persona"]["sha256"], score_run.judge_mod.sha256_text(text))
        flags = sorted((self.out / "references").glob("persona_flags_*.json"))
        self.assertGreaterEqual(len(flags), 1)                       # the references stage built the persona flags from this text
        for f in flags:
            self.assertEqual(json.loads(f.read_text(encoding="utf-8"))["persona_sha256"], score_run.judge_mod.sha256_text(text))
        for blob in (out, (self.out / "report.md").read_text(encoding="utf-8")):
            self.assertNotIn(text.strip()[:60], blob)               # none of the prompt text is printed or written to the report


if __name__ == "__main__":
    unittest.main(verbosity=1)
