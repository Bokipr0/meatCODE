# Last updated: 2026-12-23 00:01 UTC · Claude (Sonnet 5.5, advisory 2) · tests of merge-terms (D111) · earlier 2026-12-22 23:48 UTC · Claude (Sonnet 5.5, advisory 2) · test of the human-step sentence and the types line · earlier 2026-12-22 23:45 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: tests of the D99 screening test module (terms, pass rule, retrieval rows, report, commands); synthetic ids only
"""Run:  /usr/local/bin/python3 benchmark/tests/test_screen.py   (from anywhere)

Synthetic question ids and texts only: the real questions are private and never appear in a public test."""
import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import condenser, screen
from benchmark.graph_local import PaperResolver
from benchmark.screen import ScreenError

REPO = Path(__file__).resolve().parents[2]
MARK = "QMARK synthetic question text that must not reach the report"


def hexname(n: int) -> str:
    return "%020x" % n


def write_jsonl(path: Path, rows) -> None:
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def question(i: int, status: str = "screening candidate") -> dict:
    return {"id": "sq-%d" % i, "text": "%s %d" % (MARK, i), "status": status}


def term_file(q: dict) -> dict:
    return {"schema": 1, "question_id": q["id"], "question_sha256": condenser.sha256_text(q["text"]), "terms": ["alpha beta", "gamma delta", "epsilon zeta"]}


def src(i: int, cited: bool = True, doi: str = "") -> dict:
    return {"url": "https://example.org/%d" % i, "title": "Synthetic %d" % i, "doi": doi or "10.0000/syn.%d" % i, "cited": cited}


def answer(q: str, cell: str, n_sources: int = 5, n_cited: int = 4, held=(), status: str = "ok", rep: int = 1, cost: float = 0.1) -> dict:
    sources = [src(i, cited=i < n_cited, doi=(held[i] if i < len(held) else "")) for i in range(n_sources)]
    return {"question_id": q, "cell_id": cell, "repetition": rep, "status": status, "sources": sources, "trace_id": "t-%s-%s" % (q, cell), "cost_usd": {"total": cost},
            "settings": {"server_commit": "abc123def456"}}


def score_row(q: str, cell: str, qlb1: float = 100.0, qns3: float = 80.0, rep: int = 1) -> dict:
    return {"question_id": q, "cell": cell, "repetition": rep, "scores": {"QL-B1": qlb1, "QN-S3": qns3}}


FULL, PART, GRAPH = "meatcode:meatcode:classic-full:high", "meatcode:meatcode:classic-partial:high", "meatcode:meatcode:graph:high"
CELLS = [FULL, PART, GRAPH]


class Case(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)


class PrepareTermsTests(Case):
    def setUp(self):
        super().setUp()
        self.qs = [question(1), question(2)]
        self.old, self.new = self.d / "old", self.d / "new"
        (self.old / "condenser").mkdir(parents=True)
        for q in self.qs:
            (self.old / "condenser" / condenser._file_name(q["id"])).write_text(json.dumps(term_file(q)), encoding="utf-8")

    def test_copies_the_files_of_the_questions_only(self):
        extra = question(9)
        (self.old / "condenser" / condenser._file_name(extra["id"])).write_text(json.dumps(term_file(extra)), encoding="utf-8")
        res = screen.prepare_terms(self.qs, self.old, self.new)
        self.assertEqual(sorted(res["copied"]), ["sq-1", "sq-2"])
        self.assertEqual(sorted(p.name for p in (self.new / "condenser").iterdir()), ["sq-1.json", "sq-2.json"])

    def test_a_second_call_finds_them_present(self):
        screen.prepare_terms(self.qs, self.old, self.new)
        res = screen.prepare_terms(self.qs, self.old, self.new)
        self.assertEqual((res["copied"], sorted(res["present"])), ([], ["sq-1", "sq-2"]))

    def test_missing_and_stale_are_listed(self):
        (self.old / "condenser" / "sq-2.json").unlink()
        stale = dict(self.qs[0], text="another text")
        res = screen.prepare_terms([stale, self.qs[1]], self.old, self.new)
        self.assertEqual((res["missing"], res["stale"], res["copied"]), (["sq-2"], ["sq-1"], []))

    def test_a_frozen_folder_is_refused_on_either_side(self):
        (self.old / "condenser" / condenser.FROZEN_MANIFEST).write_text("{}", encoding="utf-8")
        with self.assertRaises(ScreenError):
            screen.prepare_terms(self.qs, self.old, self.new)

    def test_a_different_file_already_in_the_new_folder_is_refused(self):
        screen.prepare_terms(self.qs, self.old, self.new)
        changed = term_file(self.qs[0])
        changed["terms"] = ["other terms"]
        (self.new / "condenser" / "sq-1.json").write_text(json.dumps(changed), encoding="utf-8")
        with self.assertRaises(ScreenError):
            screen.prepare_terms(self.qs, self.old, self.new)

    def test_cli_exits_2_and_says_nothing_was_spent_when_a_file_is_missing(self):
        (self.old / "condenser" / "sq-1.json").unlink()
        write_jsonl(self.d / "q.jsonl", self.qs)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = screen.main(["prepare", "--questions", str(self.d / "q.jsonl"), "--from-run", str(self.old), "--run-dir", str(self.new)])
        self.assertEqual(rc, 2)
        self.assertIn("Nothing was spent", out.getvalue())

    def test_cli_exits_0_when_all_are_there(self):
        write_jsonl(self.d / "q.jsonl", self.qs)
        with contextlib.redirect_stdout(io.StringIO()):
            rc = screen.main(["prepare", "--questions", str(self.d / "q.jsonl"), "--from-run", str(self.old), "--run-dir", str(self.new)])
        self.assertEqual(rc, 0)


class MergeTermsTests(Case):
    def setUp(self):
        super().setUp()
        self.qs = [question(1), question(2), question(3)]
        self.a, self.b, self.out = self.d / "a", self.d / "b", self.d / "out"
        self.a.mkdir()
        self.b.mkdir()

    def put(self, folder, q, text=None, **kw):
        data = term_file(dict(q, text=text if text is not None else q["text"]))
        data.update(kw)
        (folder / condenser._file_name(q["id"])).write_text(json.dumps(data), encoding="utf-8")

    def test_the_first_folder_with_a_good_file_wins_and_counts_are_per_folder(self):
        self.put(self.a, self.qs[0])
        self.put(self.b, self.qs[0], terms=["from the second folder"])
        self.put(self.b, self.qs[1])
        self.put(self.a, self.qs[2])
        res = screen.merge_terms(self.qs, [self.a, self.b], self.out)
        self.assertEqual((res["from_source"], res["missing"], res["stale"]), ([2, 1], [], []))
        self.assertEqual(json.loads((self.out / "sq-1.json").read_text())["terms"], term_file(self.qs[0])["terms"])

    def test_a_file_made_for_another_text_is_skipped_for_the_next_folder(self):
        self.put(self.a, self.qs[0], text="an older wording")
        self.put(self.b, self.qs[0])
        self.put(self.a, self.qs[1])
        self.put(self.b, self.qs[2])
        self.assertEqual(screen.merge_terms(self.qs, [self.a, self.b], self.out)["from_source"], [1, 2])

    def test_missing_and_stale_questions_are_told_apart(self):
        self.put(self.a, self.qs[0], text="an older wording")
        self.put(self.a, self.qs[1])
        res = screen.merge_terms(self.qs, [self.a, self.b], self.out)
        self.assertEqual((res["stale"], res["missing"]), (["sq-1"], ["sq-3"]))

    def test_running_it_twice_changes_nothing(self):
        for q in self.qs:
            self.put(self.a, q)
        screen.merge_terms(self.qs, [self.a], self.out)
        before = {p.name: p.read_bytes() for p in self.out.iterdir()}
        screen.merge_terms(self.qs, [self.a], self.out)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.out.iterdir()})

    def test_the_command_exits_2_and_says_nothing_was_spent_when_a_question_has_no_file(self):
        self.put(self.a, self.qs[0])
        write_jsonl(self.d / "q.jsonl", self.qs[:2])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = screen.main(["merge-terms", "--questions", str(self.d / "q.jsonl"), "--from", str(self.a), "--out", str(self.out)])
        self.assertEqual(rc, 2)
        self.assertIn("Nothing was spent", out.getvalue())

    def test_the_record_names_the_folder_and_hash_of_every_question_and_is_the_same_on_a_second_run(self):
        for q in self.qs[:2]:
            self.put(self.a, q)
        write_jsonl(self.d / "q.jsonl", self.qs[:2])
        recs = []
        for _ in range(2):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(screen.main(["merge-terms", "--questions", str(self.d / "q.jsonl"), "--from", str(self.a), "--out", str(self.out), "--record", str(self.d / "rec.json")]), 0)
            recs.append((self.d / "rec.json").read_text(encoding="utf-8"))
        self.assertEqual(recs[0], recs[1])
        data = json.loads(recs[0])
        self.assertEqual((sorted(data["chosen"]), data["chosen"]["sq-1"]["source_index"], len(data["chosen"]["sq-1"]["file_sha256"])), (["sq-1", "sq-2"], 0, 64))

    def test_the_command_exits_0_and_prints_counts_only(self):
        for q in self.qs[:2]:
            self.put(self.a, q)
        write_jsonl(self.d / "q.jsonl", self.qs[:2])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = screen.main(["merge-terms", "--questions", str(self.d / "q.jsonl"), "--from", str(self.a), "--from", str(self.b), "--out", str(self.out)])
        self.assertEqual(rc, 0)
        self.assertIn("2 from folder 1, 0 from folder 2", out.getvalue())
        self.assertNotIn("sq-1", out.getvalue())


class RuleTests(unittest.TestCase):
    def facts(self, **kw):
        base = {"status": "ok", "returned": 5, "cited": 4, "held_back": 0}
        base.update(kw)
        return base

    def verdict(self, facts=None, qlb1=100.0, qns3=80.0):
        return screen.cell_verdict(facts or self.facts(), {"QL-B1": qlb1, "QN-S3": qns3})

    def test_a_good_answer_passes(self):
        self.assertTrue(self.verdict()["passes"])

    def test_the_boundaries_pass(self):
        self.assertTrue(self.verdict(self.facts(returned=4, cited=3, held_back=1), qlb1=50.0, qns3=60.0)["passes"])

    def test_each_rule_fails_on_its_own(self):
        cases = [(self.facts(returned=3), 100.0, 80.0, "returned"), (self.facts(cited=2), 100.0, 80.0, "cited"), (self.facts(held_back=2), 100.0, 80.0, "held-back"),
                 (self.facts(), 33.3, 80.0, "QL-B1"), (self.facts(), 100.0, 59.9, "QN-S3"), (self.facts(status="failed"), 100.0, 80.0, "status")]
        for facts, a, b, word in cases:
            v = self.verdict(facts, a, b)
            self.assertFalse(v["passes"], word)
            self.assertTrue(any(word in p for p in v["problems"]), (word, v["problems"]))

    def test_unscored_parameters_fail_and_say_so(self):
        v = screen.cell_verdict(self.facts(), {})
        self.assertEqual(sorted(v["problems"]), ["QL-B1 not scored", "QN-S3 not scored"])

    def test_no_answer_record_fails(self):
        self.assertEqual(screen.cell_verdict(None, None)["problems"], ["no answer record"])

    def test_the_server_graph_cell_is_told_from_the_local_ones(self):
        self.assertTrue(screen.is_server_graph(GRAPH))
        self.assertFalse(screen.is_server_graph("meatcode:meatcode:graph-improved:high"))
        self.assertFalse(screen.is_server_graph("local:graph-improved:high"))
        self.assertFalse(screen.is_server_graph(FULL))


class AnswersAndScoresTests(Case):
    def test_last_line_wins_and_the_lowest_repetition_is_used(self):
        write_jsonl(self.d / "a.jsonl", [answer("sq-1", FULL, status="failed"), answer("sq-1", FULL, status="ok"), answer("sq-1", FULL, rep=2, status="failed")])
        got = screen.answers_by_key(self.d / "a.jsonl")
        self.assertEqual(got[("sq-1", FULL)]["status"], "ok")

    def test_held_back_is_matched_by_normalised_doi_in_the_field_and_in_the_url(self):
        rec = answer("sq-1", FULL, n_sources=3, n_cited=1, held=["https://doi.org/10.0000/Held.One", "", ""])
        rec["sources"][1].update(doi="", url="https://doi.org/10.0000/held.two")
        facts = screen.facts_of(rec, {"10.0000/held.one", "10.0000/held.two"})
        self.assertEqual((facts["returned"], facts["cited"], facts["held_back"]), (3, 1, 2))

    def test_scores_are_read_by_question_and_cell(self):
        write_jsonl(self.d / "s.jsonl", [score_row("sq-1", FULL, 100.0, 71.5), score_row("sq-1", FULL, 0.0, 10.0, rep=2)])
        got = screen.scores_by_key(self.d / "s.jsonl")
        self.assertEqual(got[("sq-1", FULL)], {"QL-B1": 100.0, "QN-S3": 71.5})

    def test_no_scores_file_gives_no_scores(self):
        self.assertEqual(screen.scores_by_key(self.d / "none.jsonl"), {})


class EvaluateTests(unittest.TestCase):
    def run_eval(self, answers, scores, questions=None):
        qs = questions or [question(1), question(2, status="screening candidate (extra)")]
        ans = {(a["question_id"], a["cell_id"]): a for a in answers}
        sc = {(s["question_id"], s["cell"]): s["scores"] for s in scores}
        return screen.evaluate(qs, CELLS, ans, sc, set())

    def everything(self, bad_cell=None, bad_q="sq-2"):
        answers = [answer(q, c, n_cited=(1 if (q == bad_q and c == bad_cell) else 4)) for q in ("sq-1", "sq-2") for c in CELLS]
        scores = [score_row(q, c) for q in ("sq-1", "sq-2") for c in CELLS]
        return answers, scores

    def test_all_pass(self):
        v = self.run_eval(*self.everything())
        self.assertEqual([x["passes"] for x in v], [True, True])
        self.assertEqual([x["exception"] for x in v], [False, True])

    def test_failing_only_on_the_server_graph_cell_is_flagged_apart(self):
        v = self.run_eval(*self.everything(bad_cell=GRAPH))
        self.assertFalse(v[1]["passes"])
        self.assertTrue(v[1]["only_server_graph_fails"])
        self.assertEqual(v[1]["failing_cells"], [GRAPH])

    def test_failing_on_a_classic_cell_is_not_flagged_as_graph_only(self):
        v = self.run_eval(*self.everything(bad_cell=PART))
        self.assertFalse(v[1]["only_server_graph_fails"])

    def test_a_missing_answer_makes_the_question_fail(self):
        answers, scores = self.everything()
        answers = [a for a in answers if not (a["question_id"] == "sq-1" and a["cell_id"] == PART)]
        v = self.run_eval(answers, scores)
        self.assertFalse(v[0]["passes"])
        self.assertEqual(v[0]["cells"][PART]["problems"], ["no answer record"])

    def test_the_exception_word_is_read_from_the_status_field(self):
        self.assertTrue(screen.is_exception({"status": "screening candidate (Extra)"}))
        self.assertFalse(screen.is_exception({"status": "screening candidate"}))
        self.assertFalse(screen.is_exception({}))


class StubRetriever:
    def __init__(self, n_docs: int, fail: bool = False):
        self.n_docs, self.fail = n_docs, fail

    def retrieve(self, question, terms):
        if self.fail:
            raise RuntimeError("down")
        return SimpleNamespace(chunks=[{"id": "c%d" % i, "text": "passage %d" % i, "file_path": "doi-%s.txt" % hexname(i)} for i in range(self.n_docs)])


def resolver(held_ids=()):
    by_hash = {hexname(i): {"id": 100 + i, "title": "Synthetic %d" % i, "year": 2024, "doi": ("10.0000/held.%d" % i) if i in held_ids else "10.0000/ok.%d" % i} for i in range(10)}
    return PaperResolver(by_hash, {}, title_of=lambda n: n)


class RetrievalRowsTests(Case):
    def setUp(self):
        super().setUp()
        self.qs = [question(1), question(2)]
        for q in self.qs[:1]:
            (self.d / condenser._file_name(q["id"])).write_text(json.dumps(term_file(q)), encoding="utf-8")

    def test_enough_distinct_papers_pass(self):
        rows = screen.retrieval_rows(self.qs[:1], self.d, StubRetriever(5), resolver(), set())
        self.assertEqual((rows[0]["papers"], rows[0]["held_back"], rows[0]["passes"], rows[0]["terms"]), (5, 0, True, 3))

    def test_too_few_papers_fail_and_the_row_says_why(self):
        row = screen.retrieval_rows(self.qs[:1], self.d, StubRetriever(3), resolver(), set())[0]
        self.assertFalse(row["passes"])
        self.assertEqual(row["problem"], "3 distinct papers (need 4)")

    def test_two_held_back_papers_fail_and_one_passes(self):
        held = {"10.0000/held.0", "10.0000/held.1"}
        two = screen.retrieval_rows(self.qs[:1], self.d, StubRetriever(5), resolver({0, 1}), held)[0]
        one = screen.retrieval_rows(self.qs[:1], self.d, StubRetriever(5), resolver({0}), held)[0]
        self.assertEqual((two["held_back"], two["passes"], one["held_back"], one["passes"]), (2, False, 1, True))
        self.assertEqual(two["problem"], "2 held back (at most 1)")

    def test_a_question_without_a_keyword_file_is_a_failed_row_not_a_stop(self):
        rows = screen.retrieval_rows(self.qs, self.d, StubRetriever(5), resolver(), set())
        self.assertEqual([r["passes"] for r in rows], [True, False])
        self.assertIn("no keyword file", rows[1]["problem"])

    def test_a_failed_retrieval_is_a_failed_row_that_names_the_error_class_only(self):
        row = screen.retrieval_rows(self.qs[:1], self.d, StubRetriever(5, fail=True), resolver(), set())[0]
        self.assertEqual((row["passes"], row["problem"]), (False, "retrieval failed (RuntimeError)"))

    def test_the_dry_command_writes_the_rows_with_the_fakes(self):
        write_jsonl(self.d / "c.jsonl", self.qs[:1])
        out = self.d / "out" / "r.json"
        with contextlib.redirect_stdout(io.StringIO()):
            rc = screen.main(["retrieval", "--candidates", str(self.d / "c.jsonl"), "--terms-dir", str(self.d), "--out", str(out), "--manifest", str(self.d / "none.json")])
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual((rc, data["live"], len(data["rows"])), (0, False, 1))


class ReportTests(Case):
    def make_run(self, bad=None, with_retrieval=True):
        run = self.d / "run-x"
        (run / screen.FOCUS_DIR).mkdir(parents=True)
        qs = [question(1), question(2, status="screening candidate (extra)")]
        write_jsonl(self.d / "q.jsonl", qs)
        write_jsonl(run / "answers.jsonl", [answer(q["id"], c, n_cited=(1 if (bad and q["id"] == bad[0] and c == bad[1]) else 4)) for q in qs for c in CELLS])
        write_jsonl(run / screen.FOCUS_DIR / "scores.jsonl", [score_row(q["id"], c) for q in qs for c in CELLS])
        write_jsonl(run / screen.FOCUS_DIR / "judge.jsonl", [{"cost_usd": 0.01}, {"cost_usd": 0.02}])
        if with_retrieval:
            (run / screen.RETRIEVAL_NAME).write_text(json.dumps({"rows": [{"question_id": "sq-1", "terms": 3, "papers": 6, "held_back": 0, "passes": True},
                                                                         {"question_id": "sq-7", "terms": 3, "papers": 2, "held_back": 0, "passes": False}]}), encoding="utf-8")
        return run

    def test_a_clean_run_reports_all_pass_and_the_exception_by_name(self):
        run = self.make_run()
        text, verdicts = screen.build_report(run, self.d / "q.jsonl", None, None, "T")
        self.assertTrue(all(v["passes"] for v in verdicts))
        self.assertIn("Pass on all cells (2 of 2): sq-1, sq-2", text)
        self.assertIn("NAMED EXCEPTION (sq-2)", text)
        self.assertIn("sq-2 passes the answer rule: it may enter", text)
        self.assertNotIn("Fewer questions pass", text)
        self.assertIn("`abc123def456`", text)

    def test_a_failing_exception_goes_back_to_lior_and_fewer_passing_says_ask(self):
        run = self.make_run(bad=("sq-2", PART))
        text, _ = screen.build_report(run, self.d / "q.jsonl")
        self.assertIn("does NOT pass: it goes back to Lior, no silent replacement", text)
        self.assertIn("Fewer questions pass than were screened (1 of 2): ask Lior", text)
        self.assertIn("Fail on a classic cell (with or without the graph cell): sq-2", text)

    def test_the_report_names_the_human_step_and_the_types_of_the_passing_questions(self):
        run = self.make_run()
        qs = [dict(question(1), types=["MECH", "AP"]), dict(question(2, status="screening candidate (extra)"), **{"class": "answerable"})]
        write_jsonl(self.d / "q.jsonl", qs)
        text, _ = screen.build_report(run, self.d / "q.jsonl")
        self.assertIn("Types of the passing questions: sq-1 (MECH/AP), sq-2 (answerable)", text)
        self.assertIn("Human step after this report (D99): keep the best passing questions with a spread of types", text)
        self.assertIn("Nothing here picks, drops or replaces a question.", text)

    def test_a_graph_only_failure_is_listed_apart(self):
        run = self.make_run(bad=("sq-1", GRAPH))
        text, _ = screen.build_report(run, self.d / "q.jsonl")
        self.assertIn("Fail ONLY on the server graph cell (reported to Lior, not dropped): sq-1", text)

    def test_the_retrieval_table_is_read_from_the_run_folder_and_unscreened_rows_are_not_counted(self):
        text, _ = screen.build_report(self.make_run(), self.d / "q.jsonl")
        self.assertIn("## Improved local graph cell: retrieval only", text)
        self.assertIn("| sq-7 | 3 | 2 | 0 | - | FAIL", text)
        self.assertIn("Fail the retrieval rule among the screened questions: none", text)

    def test_no_retrieval_file_means_no_retrieval_section(self):
        text, _ = screen.build_report(self.make_run(with_retrieval=False), self.d / "q.jsonl")
        self.assertNotIn("retrieval only", text)

    def test_spend_adds_the_answers_and_the_judge(self):
        money = screen.spend(self.make_run())
        self.assertAlmostEqual(money["answers_usd"], 0.6)
        self.assertAlmostEqual(money["judge_usd"], 0.03)
        self.assertAlmostEqual(money["total_usd"], 0.63)

    def test_the_question_text_never_reaches_the_report(self):
        text, _ = screen.build_report(self.make_run(), self.d / "q.jsonl")
        self.assertNotIn("QMARK", text)

    def test_the_report_command_writes_the_file_in_the_run_folder(self):
        run = self.make_run()
        with contextlib.redirect_stdout(io.StringIO()):
            rc = screen.main(["report", "--run-dir", str(run), "--questions", str(self.d / "q.jsonl"), "--manifest", str(self.d / "none.json")])
        self.assertEqual(rc, 0)
        self.assertIn("D99 screening test", (run / screen.REPORT_NAME).read_text(encoding="utf-8"))


class ScoreCommandTests(Case):
    def args(self, **kw):
        base = dict(run_dir=self.d, questions=self.d / "q.jsonl", weights=self.d / "w.json", system_file=self.d / "p.txt", workers=16, max_cost=1.0, live=False,
                    confirm_spend=False, keys_file=str(self.d / "k.env"))
        base.update(kw)
        return SimpleNamespace(**base)

    def test_only_the_two_parameters_are_asked_for_and_the_cap_is_handed_on(self):
        argv = screen.score_argv(self.args())
        self.assertEqual(argv[argv.index("--params") + 1], "QL-B1,QN-S3")
        self.assertEqual(argv[argv.index("--max-cost") + 1], "1.0")
        self.assertNotIn("--live", argv)

    def test_live_adds_both_flags(self):
        argv = screen.score_argv(self.args(live=True, confirm_spend=True))
        self.assertIn("--live", argv)
        self.assertIn("--confirm-spend", argv)

    def test_a_live_scoring_without_confirm_spend_is_refused_before_anything_runs(self):
        with self.assertRaises(ScreenError):
            screen.cmd_score(self.args(live=True, confirm_spend=False))

    def test_the_main_function_turns_a_refusal_into_exit_2(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = screen.main(["score", "--run-dir", str(self.d), "--questions", str(self.d / "q.jsonl"), "--live"])
        self.assertEqual(rc, 2)
        self.assertIn("--confirm-spend", out.getvalue())


class LauncherTests(unittest.TestCase):
    PATH = REPO / "benchmark" / "tools" / "run_screen.command"

    def setUp(self):
        self.text = self.PATH.read_text(encoding="utf-8")

    def test_it_is_executable_and_its_shell_syntax_is_valid(self):
        self.assertTrue(self.PATH.stat().st_mode & 0o111)
        import subprocess
        self.assertEqual(subprocess.run(["bash", "-n", str(self.PATH)]).returncode, 0)

    def test_nothing_runs_before_the_typed_word(self):
        word_prompt = self.text.index('read -r -p "Word: "')
        self.assertIn('[ "$WORD" = "SCREEN" ] ||', self.text)
        for needle in ("for STAGE in preflight answers check", "benchmark.screen retrieval --live", "benchmark.screen score --live"):
            self.assertGreater(self.text.index(needle), word_prompt, needle)

    def test_plan_mode_stops_before_the_prompt(self):
        self.assertLess(self.text.index("Plan only: nothing was started"), self.text.index('read -r -p "Word: "'))

    def test_the_grid_the_caps_and_the_switches_are_the_decided_ones(self):
        for needle in ("--repetitions 1", "--no-references", "--sheet off", "--answers-max-cost 4", "--max-cost 1", 'CELLS="oracle:classic-full,oracle:classic-partial,oracle:graph"'):
            self.assertIn(needle, self.text)

    def test_the_judge_is_the_focused_one_never_the_full_score_stage(self):
        self.assertIn("benchmark.screen score", self.text)
        self.assertNotIn("full_run score", self.text)
        self.assertNotIn("full_run all", self.text)

    def test_it_tests_the_database_port_before_asking_for_the_word(self):
        self.assertLess(self.text.index("create_connection"), self.text.index('read -r -p "Word: "'))


class PublicTextTests(unittest.TestCase):
    """The module, this test and the launcher are public text: no question id of the real inventory may appear in them."""
    PATTERN = re.compile("in" + "v-\\d")

    def test_no_real_question_id_in_the_public_files(self):
        for rel in ("benchmark/screen.py", "benchmark/tests/test_screen.py", "benchmark/tools/run_screen.command"):
            path = REPO / rel
            if path.is_file():
                self.assertIsNone(self.PATTERN.search(path.read_text(encoding="utf-8")), rel)


if __name__ == "__main__":
    unittest.main()
