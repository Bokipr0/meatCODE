# Last updated: 2026-12-21 22:46 UTC · Claude (Sonnet 5.5, advisory) · NEW (D91): tests for benchmark/lane_debug.py, the stage-by-stage diagnosis of MeatCODE answers; hand-made synthetic records, no network, no cost
"""Run:  /usr/local/bin/python3 benchmark/tests/test_lane_debug.py   (from anywhere)"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import lane_debug as ld

CLASSIC, PARTIAL, GRAPH, LOCAL = ("meatcode:meatcode:classic-full:high", "meatcode:meatcode:classic-partial:high", "meatcode:meatcode:graph:high",
                                  "meatcode:meatcode:graph-curated:high")
FAKE_KEY = "sk-ant-" + "a1b2c3d4e5" * 4                                               # built at run time: the auto-commit job refuses a key-like literal in a file
TEXT = "A synthetic answer. " * 60 + "It cites [181] and [552]."


def src(i, passages=True, **kw):
    d = {"url": "https://doi.org/10.0000/s%d" % i, "title": "T%d" % i, "doi": "10.0000/s%d" % i, "cited": i in (181, 552), "passages": ["a passage"] if passages else [], "pdf_access": None}
    d.update(kw)
    return d


def classic(**over):
    r = {"cell_id": CLASSIC, "question_id": "q1", "repetition": 1, "trace_id": "t1", "status": "ok", "attempts": 1, "latency_s": 20.0, "answer_text": TEXT, "errors": [],
         "retrieval_terms": ["thiol", "meat"], "sources": [src(181), src(552)],
         "settings": {"keyword_condensing": True, "condenser_model": "claude-haiku-5-5", "condenser_frozen_from": "draft 3", "used_fallback": False,
                      "source_ids_in_order": [181, 552], "corpus": {"corpus_id": "classic-full"}, "timings": {"first_chunk_s": 7.0, "total_s": 20.0}}}
    r.update(over)
    return r


def graph(**over):
    r = {"cell_id": GRAPH, "question_id": "q1", "repetition": 1, "trace_id": "t2", "status": "ok", "attempts": 1, "latency_s": 40.0, "answer_text": TEXT, "errors": [],
         "sources": [src(1, url="https://doi.org/10.0000/x", doi="10.0000/x")], "settings": {"source_ids_in_order": ["Aldehydes"]}}
    r.update(over)
    return r


def local(**over):
    r = {"cell_id": LOCAL, "question_id": "q1", "repetition": 1, "trace_id": "t3", "status": "ok", "attempts": 1, "latency_s": 25.0, "answer_text": TEXT, "errors": [],
         "retrieval_terms": ["thiol"], "sources": [src(181), src(552)],
         "settings": {"keyword_condensing": True, "source_ids_in_order": [181, 552],
                      "retrieval": {"entities": 5, "relations": 4, "pool_size": 30, "chunks_kept": 8, "papers": 2, "papers_not_in_corpus_table": 0}}}
    r.update(over)
    return r


def by(rec):
    return {name: (level, detail) for name, level, detail in ld.stages_of(rec)}


class Kinds(unittest.TestCase):
    def test_every_meatcode_cell_has_its_kind_and_the_others_none(self):
        self.assertEqual([ld.kind_of(c) for c in (CLASSIC, PARTIAL, GRAPH, LOCAL)], ["classic-full", "classic-partial", "graph", "graph-curated"])
        self.assertEqual(ld.kind_of("meatcode:meatcode:graph-v3:high"), "graph-other")
        for other in ("models:anthropic:claude-sonnet-5-5:low", "calibration:deepinfra:x:high", "odd", None):
            self.assertIsNone(ld.kind_of(other))
        self.assertEqual(ld.stages_of({"cell_id": "models:anthropic:x:low"}), [])


class Classic(unittest.TestCase):
    def test_a_clean_classic_answer_passes_every_step(self):
        got = by(classic())
        self.assertEqual(list(got), ["condense", "ask", "retrieval", "corpus", "passages", "answer", "citations", "time"])
        self.assertTrue(all(level == ld.PASS for level, _ in got.values()), got)
        self.assertEqual(ld.first_problem(ld.stages_of(classic())), (ld.PASS, ""))

    def test_no_condensing_warns_and_no_terms_fails(self):
        r = classic()
        r["settings"] = dict(r["settings"], keyword_condensing=None)
        self.assertEqual(by(r)["condense"][0], ld.WARN)
        r = classic(retrieval_terms=[])
        self.assertEqual(by(r)["condense"][0], ld.FAIL)
        r["settings"] = dict(r["settings"], retrieval_terms_n=3)                                 # the count the record keeps when the list is not stored
        self.assertEqual(by(r)["condense"][0], ld.PASS)

    def test_condensed_live_or_frozen_is_said(self):
        self.assertIn("frozen from draft 3", by(classic())["condense"][1])
        r = classic()
        r["settings"] = {k: v for k, v in r["settings"].items() if k != "condenser_frozen_from"}
        self.assertIn("condensed live", by(r)["condense"][1])

    def test_nothing_retrieved_fails_at_retrieval_and_says_when_the_fallback_also_found_nothing(self):
        r = classic(sources=[])
        r["settings"] = dict(r["settings"], used_fallback=True)
        level, detail = by(r)["retrieval"]
        self.assertEqual(level, ld.FAIL)
        self.assertIn("fallback both found nothing", detail)
        self.assertEqual(ld.first_problem(ld.stages_of(r)), (ld.FAIL, "retrieval"))
        r["settings"] = dict(r["settings"], used_fallback=False)
        self.assertNotIn("fallback", by(r)["retrieval"][1])

    def test_a_trap_or_gap_question_may_retrieve_nothing(self):
        for cls in ld.NO_RETRIEVAL_EXPECTED:
            self.assertEqual(by(classic(sources=[], question_class=cls))["retrieval"][0], ld.PASS, cls)
        self.assertEqual(by(classic(sources=[], question_class="answerable"))["retrieval"][0], ld.FAIL)

    def test_sources_found_only_by_the_fallback_are_a_warning(self):
        r = classic()
        r["settings"] = dict(r["settings"], used_fallback=True)
        level, detail = by(r)["retrieval"]
        self.assertEqual(level, ld.WARN)
        self.assertIn("strict match found nothing", detail)

    def test_the_partial_pool_needs_its_manifest(self):
        ok = classic(cell_id=PARTIAL)
        ok["settings"] = dict(ok["settings"], corpus={"corpus_id": "classic-partial", "papers": 172, "excluded_papers": 61, "manifest_sha256": "ab" * 32})
        self.assertEqual(by(ok)["corpus"][0], ld.PASS)
        bad = classic(cell_id=PARTIAL)
        bad["settings"] = dict(bad["settings"], corpus={"corpus_id": "classic-partial", "papers": 0, "excluded_papers": 0})
        self.assertEqual(by(bad)["corpus"][0], ld.FAIL)
        none = classic(cell_id=PARTIAL)
        none["settings"] = {k: v for k, v in none["settings"].items() if k != "corpus"}
        self.assertEqual(by(none)["corpus"][0], ld.FAIL)
        full = classic()
        full["settings"] = {k: v for k, v in full["settings"].items() if k != "corpus"}
        self.assertEqual(by(full)["corpus"][0], ld.WARN)                                          # the full pool without a report: unverified, not a failure

    def test_sources_without_their_text_warn_and_name_why_or_fail_when_none_has_it(self):
        half = classic(sources=[src(181), src(552, passages=False, pdf_access="no_pdf")])
        level, detail = by(half)["passages"]
        self.assertEqual(level, ld.WARN)
        self.assertIn("1 of 2", detail)
        self.assertIn("no_pdf x1", detail)
        self.assertEqual(by(classic(sources=[src(181, passages=False), src(552, passages=False)]))["passages"][0], ld.FAIL)

    def test_a_short_or_empty_answer(self):
        self.assertEqual(by(classic(answer_text="x" * 500))["answer"][0], ld.WARN)
        self.assertIn("short form", by(classic(answer_text="x" * 500))["answer"][1])
        self.assertEqual(by(classic(answer_text="x" * 50))["answer"][0], ld.FAIL)
        self.assertEqual(by(classic(answer_text=""))["answer"][0], ld.FAIL)

    def test_citations_a_marker_with_no_source_fails_and_sources_never_cited_warn(self):
        self.assertEqual(by(classic(answer_text=TEXT + " Also [999]."))["citations"][0], ld.FAIL)
        self.assertIn("[999]", by(classic(answer_text=TEXT + " Also [999]."))["citations"][1])
        uncited = classic(answer_text="No marker here. " * 80, sources=[src(181, cited=False), src(552, cited=False)])
        self.assertEqual(by(uncited)["citations"][0], ld.WARN)
        self.assertEqual(by(classic(sources=[], answer_text="Plain. " * 100))["citations"][0], ld.SKIP)

    def test_time_slow_total_or_slow_first_chunk_warns(self):
        self.assertEqual(by(classic(latency_s=200.0))["time"][0], ld.WARN)
        slow = classic()
        slow["settings"] = dict(slow["settings"], timings={"first_chunk_s": 90.0})
        self.assertEqual(by(slow)["time"][0], ld.WARN)
        self.assertIn("first chunk after 7.0 s", by(classic())["time"][1])


class FailedAsk(unittest.TestCase):
    def test_a_failed_ask_is_the_first_failure_and_the_later_steps_are_not_blamed(self):
        r = classic(status="failed", sources=[], answer_text="", errors=["HTTP 501: the partial corpus manifest is not applied"])
        got = ld.stages_of(r)
        self.assertEqual(ld.first_problem(got), (ld.FAIL, "ask"))
        later = [lv for name, lv, _ in got if name not in ("condense", "ask")]
        self.assertTrue(later and all(lv == ld.SKIP for lv in later), got)
        self.assertIn("501", by(r)["ask"][1])

    def test_truncated_and_retried_answers_warn(self):
        self.assertEqual(by(classic(status="truncated", stop_reason="max_tokens"))["ask"][0], ld.WARN)
        self.assertEqual(by(classic(attempts=2))["ask"][0], ld.WARN)

    def test_an_error_text_is_scrubbed_and_cut(self):
        r = classic(status="failed", errors=["x-api-key: " + FAKE_KEY + " " + "y" * 400])
        detail = by(r)["ask"][1]
        self.assertNotIn(FAKE_KEY, detail)
        self.assertLessEqual(len(detail), 170)


class Graph(unittest.TestCase):
    def test_a_graph_answer_with_papers_passes_the_retrieval_step(self):
        got = by(graph())
        self.assertEqual(list(got), ["ask", "retrieval", "passages", "answer", "citations", "time"])
        self.assertEqual(got["retrieval"][0], ld.PASS)

    def test_sources_that_are_only_graph_concepts_fail_at_retrieval(self):
        concepts = [{"url": "meatcode://source/Aldehydes", "title": "Aldehydes", "doi": None, "cited": False, "passages": []},
                    {"url": "meatcode://source/Hexanal", "title": "Hexanal", "doi": None, "cited": False, "passages": []}]
        r = graph(sources=concepts, answer_text="short " * 80)
        got = by(r)
        self.assertEqual(got["retrieval"][0], ld.FAIL)
        self.assertIn("graph concepts", got["retrieval"][1])
        self.assertEqual(got["passages"][0], ld.FAIL)
        self.assertEqual(got["answer"][0], ld.WARN)                                              # 480 characters: the short form
        self.assertEqual(got["citations"][0], ld.WARN)
        self.assertEqual(ld.first_problem(ld.stages_of(r)), (ld.FAIL, "retrieval"))

    def test_a_numeric_corpus_source_url_counts_as_a_paper_and_the_concept_ids_skip_the_dangling_check(self):
        r = graph(sources=[{"url": "meatcode://source/195", "title": "t", "doi": None, "cited": True, "passages": ["x"]}], answer_text=TEXT + " [3]")
        self.assertEqual(by(r)["retrieval"][0], ld.PASS)
        self.assertNotEqual(by(r)["citations"][0], ld.FAIL)                                      # concept names, not ids: no marker can be checked against them

    def test_no_graph_source_fails(self):
        self.assertEqual(by(graph(sources=[]))["retrieval"][0], ld.FAIL)


class Local(unittest.TestCase):
    def test_a_clean_local_graph_answer(self):
        got = by(local())
        self.assertEqual(list(got), ["condense", "ask", "retrieval", "passages", "answer", "citations", "time"])
        self.assertTrue(all(level == ld.PASS for level, _ in got.values()), got)

    def test_the_retrieval_block(self):
        base = local()
        s = dict(base["settings"])
        gone = local()
        gone["settings"] = {k: v for k, v in s.items() if k != "retrieval"}
        self.assertEqual(by(gone)["retrieval"][0], ld.FAIL)
        none_kept = local()
        none_kept["settings"] = dict(s, retrieval=dict(s["retrieval"], chunks_kept=0))
        self.assertEqual(by(none_kept)["retrieval"][0], ld.FAIL)
        no_paper = local()
        no_paper["settings"] = dict(s, retrieval=dict(s["retrieval"], papers=0))
        self.assertEqual(by(no_paper)["retrieval"][0], ld.FAIL)
        synth = local()
        synth["settings"] = dict(s, retrieval=dict(s["retrieval"], papers_not_in_corpus_table=2))
        level, detail = by(synth)["retrieval"]
        self.assertEqual(level, ld.WARN)
        self.assertIn("2 paper(s) have no corpus row", detail)

    def test_a_harness_variant_is_checked_without_the_condense_step(self):
        got = by(graph(cell_id="meatcode:meatcode:graph-v3:high"))
        self.assertNotIn("condense", got)
        self.assertIn("retrieval", got)


class RunFolder(unittest.TestCase):
    def run_dir(self, rows, question_file=None):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        (d / "answers.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        if question_file:
            (d / "question.jsonl").write_text(question_file, encoding="utf-8")
        return d

    def test_only_meatcode_answers_are_diagnosed_and_the_latest_line_of_an_answer_wins(self):
        rows = [classic(status="failed", errors=["boom"]), classic(), graph(), {"cell_id": "models:anthropic:x:low", "trace_id": "m1", "question_id": "q1"}]
        entries = ld.diagnose(self.run_dir(rows))
        self.assertEqual(sorted(e["cell"] for e in entries), sorted([CLASSIC, GRAPH]))
        classic_entry = next(e for e in entries if e["cell"] == CLASSIC)
        self.assertEqual(classic_entry["first_problem"], {"level": ld.PASS, "step": ""})              # the re-asked, good line replaced the failed one

    def test_filters_by_cell_and_by_question(self):
        rows = [classic(), classic(trace_id="t9", question_id="q2"), graph(), local()]
        d = self.run_dir(rows)
        self.assertEqual(len(ld.diagnose(d, cells=["classic"])), 2)
        self.assertEqual(len(ld.diagnose(d, cells=["graph-curated", "meatcode:meatcode:graph:"])), 2)
        self.assertEqual([e["question"] for e in ld.diagnose(d, cells=["classic"], questions=["q2"])], ["q2"])

    def test_the_smoke_runs_question_file_gives_the_class_and_only_id_and_class_are_read(self):
        qfile = json.dumps({"id": "q1", "text": "SECRET QUESTION TEXT?", "class": "trap"}) + "\n"
        d = self.run_dir([classic(sources=[])], question_file=qfile)
        (entry,) = ld.diagnose(d)
        self.assertEqual(entry["first_problem"]["level"], ld.PASS)
        self.assertNotIn("SECRET QUESTION TEXT", json.dumps(entry))
        (plain,) = ld.diagnose(self.run_dir([classic(sources=[])]))
        self.assertEqual(plain["first_problem"], {"level": ld.FAIL, "step": "retrieval"})            # no class known: nothing retrieved is a failure
        (given,) = ld.diagnose(self.run_dir([classic(sources=[])]), classes={"q1": "gap"})
        self.assertEqual(given["first_problem"]["level"], ld.PASS)
        self.assertEqual(ld.read_classes(Path("/nonexistent/q.jsonl")), {})

    def test_the_summary_counts_the_first_problem_per_cell(self):
        rows = [classic(), classic(trace_id="a", sources=[]), classic(trace_id="b", sources=[]), classic(trace_id="c", answer_text="x" * 500), graph()]
        summary = ld.summarise(ld.diagnose(self.run_dir(rows)))
        c = summary[CLASSIC]
        self.assertEqual((c["answers"], c["clean"], dict(c["failed_at"]), dict(c["warned_at"])), (4, 1, {"retrieval": 2}, {"answer": 1}))
        self.assertEqual(summary[GRAPH]["clean"], 1)

    def test_the_cli_prints_ids_numbers_and_words_and_writes_json(self):
        rows = [classic(sources=[]), local()]
        d = self.run_dir(rows)
        out, err = io.StringIO(), io.StringIO()
        j = d / "out.json"
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = ld.main([str(d), "--json", str(j)])
        text = out.getvalue()
        self.assertEqual((rc, err.getvalue()), (0, ""))
        self.assertIn("FAILS at retrieval", text)
        self.assertIn("nothing was retrieved", text)
        self.assertIn("Per cell", text)
        self.assertNotIn("A synthetic answer", text)                                              # never an answer text
        self.assertEqual(len(json.loads(j.read_text(encoding="utf-8"))), 2)
        out2 = io.StringIO()
        with contextlib.redirect_stdout(out2):
            ld.main([str(d), "--brief"])
        self.assertNotIn("nothing was retrieved", out2.getvalue())

    def test_a_folder_without_answers_stops(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(ld.main([str(d)]), 2)
        self.assertIn("No answers.jsonl", err.getvalue())

    def test_no_meatcode_answer_says_so(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ld.render([])
        self.assertIn("No MeatCODE answer", out.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=1)
