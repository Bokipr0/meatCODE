# Last updated: 2026-12-12 UTC · Claude (Sonnet 5.5) · the Oracle's retrieval no longer returns exactly 6 sources for every question
"""Wiring and safety of the relevance gate. The coverage MATH runs in the database (retrieval_gate.GATED_SQL); its
behaviour on the real corpus is audited with analysis/oracle_eval/gate_audit.py, not faked here."""
import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import retrieval_gate as gate  # noqa: E402

with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "local-fixture-not-a-key", "DATABASE_URL": "", "APP_ENV": "dev"}):
    import meatcode_server as server  # noqa: E402


def row(i, coverage=0.5):
    return {"id": i, "title": "paper %s" % i, "rank": 10 - i, "coverage": coverage}


class SqlTests(unittest.TestCase):
    def test_every_named_parameter_is_provided_and_nothing_else_is_expected(self):
        used = set(re.findall(r"%\((\w+)\)s", gate.GATED_SQL))
        self.assertEqual(used, set(gate.params("q", "q", 60, 6)))
        self.assertNotIn("%s", gate.GATED_SQL)                                  # no positional placeholder mixed in

    def test_gate_only_looks_at_citable_papers_and_skips_hyphenated_compounds(self):
        self.assertIn("search_vec IS NOT NULL AND (relevance_llm IS NULL OR relevance_llm >= %(minrel)s)", gate.GATED_SQL)
        self.assertIn("lexeme !~ '-'", gate.GATED_SQL)
        self.assertIn("LIMIT %(max_terms)s", gate.GATED_SQL)                    # only the most specific terms count

    def test_idf_weights_rarity_and_an_absent_term_gets_the_highest_weight(self):
        # idf = ln((N+1) / (df+0.5)): the formula the calibration used, written out in the statement
        self.assertIn("ln(((SELECT n FROM n) + 1) /", gate.GATED_SQL)
        self.assertIn("+ 0.5)) AS idf", gate.GATED_SQL)

    def test_survivors_keep_the_old_ranking_order_and_the_cut_uses_the_threshold(self):
        self.assertIn("ORDER BY rank DESC, id", gate.GATED_SQL)
        self.assertIn("WHERE cov.coverage >= %(min_cov)s", gate.GATED_SQL)

    def test_default_threshold_is_the_calibrated_one(self):
        self.assertEqual(gate.MIN_COVERAGE, 0.40)
        self.assertEqual(gate.MAX_TERMS, 8)


class SelectTests(unittest.TestCase):
    def test_returns_the_gated_rows_with_rounded_coverage(self):
        calls = []
        def fake(sql, p=()):
            calls.append((sql, p)); return [dict(row(1), coverage=0.52239)]
        got = gate.select(fake, "what is x", "what OR is OR x", 60, 6, ungated=lambda: self.fail("old query used"))
        self.assertEqual([r["id"] for r in got], [1]); self.assertEqual(got[0]["coverage"], 0.522)
        self.assertEqual(calls[0][0], gate.GATED_SQL)
        self.assertEqual(calls[0][1]["limit"], 6); self.assertEqual(calls[0][1]["or_query"], "what OR is OR x")

    def test_zero_result_is_returned_as_zero_not_padded(self):
        self.assertEqual(gate.select(lambda s, p=(): [], "capital of france", "capital OR france", 60, 6,
                                     ungated=lambda: self.fail("old query used")), [])

    def test_threshold_zero_is_the_old_behaviour(self):
        old = [row(i) for i in range(1, 7)]
        got = gate.select(lambda s, p=(): self.fail("gate query ran"), "q", "q", 60, 6, ungated=lambda: old, min_coverage=0)
        self.assertEqual(got, old)

    def test_a_failing_gate_falls_back_to_the_old_query_and_never_raises(self):
        def broken(sql, p=()):
            raise RuntimeError("db down")
        old = [row(i) for i in range(1, 7)]
        self.assertEqual(gate.select(broken, "q", "q", 60, 6, ungated=lambda: old), old)


class RetrieveSourcesTests(unittest.TestCase):
    """_retrieve_sources wiring: strict AND first, gated OR fallback second, 0..limit rows returned."""
    def run_with(self, and_rows, gated_rows, question="What drives roast flavor in beef?"):
        seen = []
        def fake(sql, p=()):
            seen.append("and_or_old" if sql is server._RETRIEVAL_SQL else "gated" if sql is gate.GATED_SQL else "other")
            if sql is gate.GATED_SQL:
                return gated_rows
            return and_rows if len([s for s in seen if s == "and_or_old"]) == 1 else []
        with patch.object(server, "pg_rows", fake), patch.object(server, "_with_full_text", lambda r, q: r):
            return server._retrieve_sources(question), seen

    def test_strict_match_is_returned_as_before_without_the_gate(self):
        (rows, used_fallback), seen = self.run_with([row(1), row(2)], [])
        self.assertEqual(([r["id"] for r in rows], used_fallback, seen), ([1, 2], False, ["and_or_old"]))

    def test_fallback_goes_through_the_gate_and_can_return_fewer_than_six(self):
        (rows, used_fallback), seen = self.run_with([], [row(9, 0.62)])
        self.assertEqual(([r["id"] for r in rows], used_fallback), ([9], True))
        self.assertEqual(seen, ["and_or_old", "gated"])

    def test_fallback_can_honestly_return_nothing(self):
        (rows, used_fallback), _ = self.run_with([], [], question="What is the capital of France?")
        self.assertEqual((rows, used_fallback), ([], True))

    def test_empty_question_returns_nothing_and_skips_the_gate(self):
        (rows, used_fallback), seen = self.run_with([], [row(1)], question="   ")
        self.assertEqual((rows, used_fallback, seen), ([], False, ["and_or_old"]))

    def test_gate_failure_degrades_to_the_old_fallback_query(self):
        old = [row(i) for i in range(1, 7)]
        calls = []
        def fake(sql, p=()):
            calls.append(sql)
            if sql is gate.GATED_SQL:
                raise RuntimeError("syntax")
            return [] if len(calls) == 1 else old
        with patch.object(server, "pg_rows", fake), patch.object(server, "_with_full_text", lambda r, q: r):
            rows, used_fallback = server._retrieve_sources("What drives roast flavor in beef?")
        self.assertEqual(([r["id"] for r in rows], used_fallback), ([1, 2, 3, 4, 5, 6], True))


if __name__ == "__main__":
    unittest.main()
