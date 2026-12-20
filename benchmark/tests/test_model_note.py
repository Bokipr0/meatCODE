# Last updated: 2026-12-20 14:55 UTC · Claude (Sonnet 5.5) for Lior · NEW (D43): tests of benchmark/model_note (the answering model's own note)
"""Run:  python3 benchmark/tests/test_model_note.py   (from anywhere). Synthetic text only."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import model_note as M, run_check, score_run

ANSWER = "We read this as: a synthetic question.\n\nThe synthetic answer is short [1]."
NOTE = "Fairly sure of the main point; the second claim rests on one study; I could not check the units."


class Split(unittest.TestCase):
    def test_plain_marker(self):
        body, note = M.split_note(ANSWER + "\n\nMODEL NOTE\n" + NOTE)
        self.assertEqual(body, ANSWER)
        self.assertEqual(note, NOTE)

    def test_marker_styles(self):
        for head in ("MODEL NOTE:", "**MODEL NOTE**", "## MODEL NOTE", "**Model note:**", "> model note:", "MODEL NOTE: " + NOTE.split(";")[0]):
            body, note = M.split_note(ANSWER + "\n\n" + head + "\n" + NOTE)
            self.assertEqual(body, ANSWER, head)
            self.assertIn("one study", note or "", head)

    def test_note_on_the_marker_line(self):
        body, note = M.split_note(ANSWER + "\n\nMODEL NOTE: " + NOTE)
        self.assertEqual((body, note), (ANSWER, NOTE))

    def test_no_marker_is_unchanged(self):
        self.assertEqual(M.split_note(ANSWER), (ANSWER, None))
        self.assertEqual(M.body(ANSWER), ANSWER)
        self.assertIsNone(M.note_of(ANSWER))

    def test_empty_note_is_no_note_but_the_line_is_cut(self):
        self.assertEqual(M.split_note(ANSWER + "\n\nMODEL NOTE:\n   \n"), (ANSWER, None))

    def test_last_marker_wins(self):
        text = ANSWER + "\n\nMODEL NOTE\nfirst\n\nMODEL NOTE\nsecond"
        body, note = M.split_note(text)
        self.assertEqual(note, "second")
        self.assertTrue(body.endswith("first"))

    def test_a_longer_word_or_inline_mention_is_not_a_marker(self):
        for text in (ANSWER + "\n\nMODEL NOTES are listed below.", ANSWER + "\n\nThe model note field is empty here.", ANSWER + "\n\nUse the MODEL NOTE marker."):
            self.assertEqual(M.split_note(text), (text, None), text)

    def test_empty_and_none(self):
        self.assertEqual(M.split_note(""), ("", None))
        self.assertEqual(M.split_note(None), ("", None))   # type: ignore[arg-type]

    def test_words(self):
        self.assertEqual(M.words(None), 0)
        self.assertEqual(M.words("one two three"), 3)


class ReachesTheJudge(unittest.TestCase):
    def rec(self):
        return {"trace_id": "t1", "cell_id": "models:x:y:low", "question_id": "q1", "repetition": 1, "status": "ok",
                "answer_text": ANSWER + "\n\nMODEL NOTE\n" + NOTE, "sources": []}

    def test_inputs_for_hides_the_note_from_the_judge(self):
        inp = score_run.inputs_for(self.rec(), {"text": "synthetic question"}, "AP", "", ())
        self.assertEqual(inp.answer, ANSWER)
        self.assertNotIn("MODEL NOTE", inp.answer)
        self.assertNotIn("one study", inp.answer)

    def test_the_raw_record_is_not_changed(self):
        rec = self.rec()
        score_run.inputs_for(rec, {"text": "synthetic question"}, "AP", "", ())
        self.assertIn("MODEL NOTE", rec["answer_text"])


class RunCheck(unittest.TestCase):
    def test_counts_notes_by_cell_and_never_fails(self):
        by_key = {("c1", "q1", 1): {"status": "ok", "cell_id": "models:a:m1:low", "answer_text": ANSWER + "\n\nMODEL NOTE\n" + NOTE},
                  ("c2", "q1", 1): {"status": "ok", "cell_id": "models:b:m2:low", "answer_text": ANSWER},
                  ("c2", "q1", 2): {"status": "failed", "cell_id": "models:b:m2:low", "answer_text": ""}}
        c = run_check.check_model_notes(by_key)
        self.assertEqual(c["level"], run_check.PASS)
        self.assertIn("1 of 2 answers carry a model note", c["detail"])
        self.assertIn("m2:low 1", c["detail"])
        self.assertEqual(c["data"], {"with_note": 1, "answers_ok": 2})


class NotesFile(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))
        (self.d / "scoring").mkdir()
        rows = [{"trace_id": "t1", "cell_id": "models:a:m1:low", "question_id": "q1", "repetition": 1, "status": "ok", "answer_text": ANSWER + "\n\nMODEL NOTE\n" + NOTE},
                {"trace_id": "t2", "cell_id": "models:b:m2:low", "question_id": "q1", "repetition": 1, "status": "ok", "answer_text": ANSWER},
                {"trace_id": "t3", "cell_id": "models:b:m2:low", "question_id": "q1", "repetition": 2, "status": "failed", "answer_text": ""}]
        (self.d / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        scores = [{"trace_id": "t1", "notes": {"QL-S1": "Covers the question; one claim is thin.", "ST-S4": ""}},
                  {"trace_id": "t2", "notes": {}}]
        (self.d / "scoring" / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in scores), encoding="utf-8")
        (self.d / "scoring" / "consistency.jsonl").write_text(json.dumps({"cell": "models:b:m2:low", "question_id": "q1", "note": "Repetitions agree."}) + "\n", encoding="utf-8")

    def test_rows_and_counts(self):
        built = M.build_notes(self.d)
        self.assertEqual([r["trace_id"] for r in built["rows"]], ["t1", "t2"])           # the failed answer is not listed
        t1 = built["rows"][0]
        self.assertEqual(t1["model_note"], NOTE)
        self.assertEqual(t1["judge_notes"], {"QL-S1": "Covers the question; one claim is thin."})   # empty notes are dropped
        self.assertIsNone(built["rows"][1]["model_note"])
        self.assertEqual(built["rows"][1]["judge_consistency_note"], "Repetitions agree.")
        c = built["counts"]
        self.assertEqual((c["answers_ok"], c["with_model_note"], c["judge_note_answers"]), (2, 1, 1))
        self.assertEqual(c["per_cell"]["models:a:m1:low"], {"with_note": 1, "answers": 1})

    def test_files_are_written_and_hold_no_answer_text(self):
        c = M.write_notes(self.d)
        self.assertEqual(c["with_model_note"], 1)
        md = (self.d / "notes.md").read_text(encoding="utf-8")
        self.assertIn("Model's note", md)
        self.assertIn(NOTE, md)
        self.assertIn("Judge's notes", md)
        self.assertNotIn("The synthetic answer is short", md)
        jl = (self.d / "notes.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("The synthetic answer is short", jl)
        self.assertEqual(len(jl.strip().splitlines()), 2)

    def test_rerun_last_line_wins(self):
        with open(self.d / "answers.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"trace_id": "t2", "cell_id": "models:b:m2:low", "question_id": "q1", "repetition": 1, "status": "ok",
                                "answer_text": ANSWER + "\n\nMODEL NOTE: later note"}) + "\n")
        rows = {r["trace_id"]: r for r in M.build_notes(self.d)["rows"]}
        self.assertEqual(rows["t2"]["model_note"], "later note")

    def test_refuses_a_public_folder(self):
        with self.assertRaises(ValueError):
            M.refuse_public(M.PACKAGE / "tests" / "somewhere")
        M.refuse_public(M.PACKAGE / "private" / "x")     # private is allowed
        M.refuse_public(self.d)                           # outside the package is allowed

    def test_main_needs_answers(self):
        self.assertEqual(M.main(["--run", str(self.d / "nowhere")]), 2)
        self.assertEqual(M.main(["--run", str(self.d)]), 0)


if __name__ == "__main__":
    unittest.main()
