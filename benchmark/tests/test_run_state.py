# Last updated: 2026-12-23 00:08 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: tests for run_state (the one-line state of a run folder)
import json
import tempfile
import unittest
from pathlib import Path

from benchmark import run_state


def make(rows, sessions=None):
    d = Path(tempfile.mkdtemp())
    (d / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    if sessions is not None:
        (d / "run.json").write_text(json.dumps({"sessions": [{}] * sessions}), encoding="utf-8")
    return d


class CountTests(unittest.TestCase):
    def test_it_splits_api_and_local_cells_and_counts_failures(self):
        d = make([{"cell_id": "sonnet-5-5:low", "status": "ok"}, {"cell_id": "gpt-6.2-sol:high", "status": "ok"},
                  {"cell_id": "meatcode:meatcode:graph:high", "status": "ok"}, {"cell_id": "local:graph-improved:high", "status": "ok"},
                  {"cell_id": "opus-5-5:low", "status": "failed"}])
        self.assertEqual(run_state.count_answers(d), {"rows": 5, "ok": 4, "not_ok": 1, "api_ok": 2, "local_ok": 2})

    def test_a_missing_file_or_folder_gives_zeros(self):
        self.assertEqual(run_state.count_answers(Path(tempfile.mkdtemp()))["rows"], 0)
        self.assertEqual(run_state.count_answers("/nonexistent/run")["rows"], 0)

    def test_blank_malformed_and_non_object_lines_are_skipped(self):
        d = Path(tempfile.mkdtemp())
        (d / "answers.jsonl").write_text('\n{not json\n[1, 2]\n{"cell_id": "a:low", "status": "ok"}\n', encoding="utf-8")
        self.assertEqual(run_state.count_answers(d)["rows"], 1)


class DescribeTests(unittest.TestCase):
    def test_a_new_run(self):
        self.assertIn("does not exist yet", run_state.describe("/nonexistent/run"))

    def test_an_empty_folder(self):
        self.assertIn("holds no answers yet", run_state.describe(Path(tempfile.mkdtemp())))

    def test_the_line_has_counts_and_sessions_and_no_text(self):
        d = make([{"cell_id": "sonnet-5-5:low", "status": "ok", "answer_text": "SECRET WORDS"}], sessions=2)
        line = run_state.describe(d)
        self.assertIn("1 ok (1 from API cells, 0 from local Oracle cells)", line)
        self.assertIn("2 start(s)", line)
        self.assertNotIn("SECRET", line)

    def test_a_broken_run_json_is_not_a_crash(self):
        d = make([{"cell_id": "a:low", "status": "ok"}])
        (d / "run.json").write_text("{broken", encoding="utf-8")
        self.assertNotIn("start(s)", run_state.describe(d))

    def test_main_prints_one_line_and_returns_zero(self):
        d = make([{"cell_id": "a:low", "status": "ok"}])
        self.assertEqual(run_state.main(["--run-dir", str(d)]), 0)


if __name__ == "__main__":
    unittest.main()
