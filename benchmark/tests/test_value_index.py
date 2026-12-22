# Last updated: 2026-12-22 13:20 UTC · Claude (Fable 5.2) for Lior · NEW (D96): tests of the cost, speed and source-economy scores and of the value index
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import score_run, value_index as vi          # noqa: E402
from benchmark.scoring import summarise, table_from_dict   # noqa: E402

TABLE = table_from_dict({"version": "t", "types": ["AA"], "params": [
    {"id": "P1", "tab": "x", "weights": {"AA": 1.0}, "requires": []},
    *[{"id": p, "tab": "x", "weights": {"AA": 0.0}, "requires": []} for p in vi.PARAMS]]})


class ScoreTests(unittest.TestCase):
    def test_cost_is_a_log_scale_between_the_two_thresholds(self):
        self.assertEqual(vi.cost_score(0.01), 100.0)
        self.assertEqual(vi.cost_score(0.001), 100.0)
        self.assertEqual(vi.cost_score(1.0), 0.0)
        self.assertEqual(vi.cost_score(5.0), 0.0)
        self.assertAlmostEqual(vi.cost_score(0.1), 50.0, places=3)

    def test_speed_is_linear_between_the_two_thresholds(self):
        self.assertEqual(vi.speed_score(5), 100.0)
        self.assertEqual(vi.speed_score(120), 0.0)
        self.assertEqual(vi.speed_score(400), 0.0)
        self.assertAlmostEqual(vi.speed_score(65), 50.0, places=3)

    def test_a_missing_cost_or_time_is_na_never_zero(self):
        for bad in (None, 0, 0.0, -1, "3", True, float("nan")):
            self.assertIsNone(vi.cost_score(bad))
            self.assertIsNone(vi.speed_score(bad))

    def test_source_economy_keeps_a_short_list_and_cuts_a_long_one(self):
        self.assertEqual(vi.economy_score(60.0, 6), 60.0)
        self.assertEqual(vi.economy_score(60.0, vi.LIST_CAP), 60.0)
        self.assertAlmostEqual(vi.economy_score(75.0, 30), 25.0, places=3)
        self.assertIsNone(vi.economy_score(None, 6))
        self.assertIsNone(vi.economy_score(100.0, 0))

    def test_answer_scores_read_the_record_and_explain_themselves(self):
        scores, notes = vi.answer_scores({"latency_s": 65, "cost_usd": {"total": 0.1}}, 80.0, 20)
        self.assertEqual({k: round(v, 1) for k, v in scores.items()}, {"QN-S6": 50.0, "QN-S7": 50.0, "QN-S8": 40.0})
        self.assertTrue(all(n.startswith("code:") for n in notes.values()))
        scores, notes = vi.answer_scores({}, None, 0)
        self.assertEqual(scores, {"QN-S6": None, "QN-S7": None, "QN-S8": None})


class ValueIndexTests(unittest.TestCase):
    def test_the_value_index_is_the_shares_of_its_four_parts(self):
        got = vi.cell_value(60.0, {"QN-S7": 100.0, "QN-S6": 80.0, "QN-S8": 40.0})
        self.assertAlmostEqual(got["index"], 0.7 * 60 + 10 + 8 + 4, places=3)
        self.assertEqual(got["missing"], [])

    def test_a_missing_part_is_left_out_and_named(self):
        got = vi.cell_value(60.0, {"QN-S7": 100.0})
        self.assertAlmostEqual(got["index"], (0.7 * 60 + 10) / 0.8, places=3)
        self.assertEqual(got["missing"], ["QN-S6", "QN-S8"])
        self.assertIsNone(vi.cell_value(None, {"QN-S7": 100.0})["index"])

    def rows(self, value_params):
        line = lambda cell, p1, s: {"trace_id": cell, "cell": cell, "question_id": "q", "repetition": 1,          # noqa: E731
                                    "scores": {"P1": p1, "QN-S6": s, "QN-S7": s, "QN-S8": s}}
        return score_run.build_rows([line("good", 70.0, 0.0), line("cheap", 60.0, 100.0), line("cal", 99.0, 100.0)], [], value_params)

    def test_the_quality_index_does_not_move_and_the_value_rank_can(self):
        with_value = summarise(self.rows(vi.PARAMS), TABLE, {"q": ("AA", None)}, bootstrap=0, calibration=["cal"])
        without = summarise(self.rows(()), TABLE, {"q": ("AA", None)}, bootstrap=0, calibration=["cal"])
        for cell in ("good", "cheap"):
            self.assertEqual(with_value["cells"][cell]["test2"]["index"], without["cells"][cell]["test2"]["index"])
        self.assertEqual(with_value["ranks"]["test2"], {"good": 1, "cheap": 2})
        block = vi.summarise(with_value)
        self.assertEqual(block["ranks"], {"cheap": 1, "good": 2})
        self.assertTrue(block["cells"]["cal"]["calibration"])
        self.assertNotIn("cal", block["ranks"])
        self.assertIn("after the smoke tests", block["disclosure"])

    def test_a_table_without_the_three_parameters_still_scores_the_run(self):
        small = table_from_dict({"version": "t", "types": ["AA"], "params": [{"id": "P1", "tab": "x", "weights": {"AA": 1.0}, "requires": []}]})
        res = summarise(self.rows(()), small, {"q": ("AA", None)}, bootstrap=0)
        self.assertEqual(res["cells"]["good"]["test2"]["index"], 70.0)
        self.assertIsNone(vi.summarise(res)["cells"]["good"]["parts"]["QN-S7"])


if __name__ == "__main__":
    unittest.main()
