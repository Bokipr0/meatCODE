# Last updated: 2026-12-22 23:58 UTC · Claude (Sonnet 5.5, advisory) · 9 tests for the prompt and question check · earlier 2026-12-22 23:55 UTC · Claude (Sonnet 5.5, advisory 2) · test: the server graph cell's reference counts are per question · earlier 2026-12-22 12:39 UTC · Claude (Sonnet 5.5, advisory 2) · mock rehearsal: 2 tests for the nested per-question settings · earlier 2026-12-21 23:41 UTC · Claude (Sonnet 5.5, advisory 2) · D94: 13 cells, ImprovedCellCheckTests (5 tests) · earlier 2026-12-21 22:24 UTC · Claude (Sonnet 5.5, advisory 2) · test for the n/a searches line (57 tests) · earlier 2026-12-21 18:20 UTC · Claude (Sonnet 5.5, advisory 2) · D73 two tests of the frozen label in the retrieval check (56 tests) · earlier 2026-12-21 14:01 UTC · Claude (Sonnet 5.5, advisory 2) · D69: the per-question dropped-words count varies between questions and is no drift · earlier 2026-12-21 13:52 UTC · Claude (Sonnet 5.5, advisory 2) · D68 condensing and per-question tests · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · D61 provenance tests; retrieval tests; volatile-settings test · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: 2 tests of the cut-off rule (37 tests) · earlier 2026-12-20 11:28 UTC · Claude (Sonnet 5.5, advisory) · D40: held-back tests (a note) · earlier 2026-12-20 11:19 UTC · Claude (Sonnet 5.5, advisory) · NEW: tests of benchmark/run_check.py (grid, settings, model drift, Oracle commit/persona/pin/manifest, held-back DOIs, leaks, readings, exit codes)
"""Run:  /usr/local/bin/python3 benchmark/tests/test_run_check.py   (from anywhere)"""
import contextlib
import copy
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import run_check, run_pilot

CELLS = "sonnet-5-5:low,gpt-6.2-sol:low,oracle:classic-full,oracle:classic-partial,oracle:graph"
PARTIAL = "meatcode:meatcode:classic-partial:high"
FULL = "meatcode:meatcode:classic-full:high"
GRAPH = "meatcode:meatcode:graph:high"
SONNET = "models:anthropic:claude-sonnet-5-5:low"
HELD_DOI = "10.9999/held.back.one"


def quiet(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = run_check.main(argv)
    return rc, out.getvalue(), err.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))
        self.run_dir = self.d / "run"
        with contextlib.redirect_stdout(io.StringIO()):
            run_pilot.main(["--out", str(self.run_dir), "--run-id", "r1", "--cells", CELLS, "--repetitions", "3", "--no-langfuse"])
        self.q = self.d / "q.jsonl"
        self.q.write_text(json.dumps({"id": "sample-q1", "text": "synthetic one"}) + "\n" + json.dumps({"id": "sample-q2", "text": "synthetic two"}) + "\n", encoding="utf-8")
        self.manifest = self.d / "manifest.json"
        self.write_manifest()

    def write_manifest(self, sha=None):
        sha = sha or "6c4e3f21d6cafc18".ljust(64, "0")
        papers = [{"doi": "10.1234/synthetic.a", "source_id": 1, "excluded": False}] + [{"doi": "10.7777/listed.%d" % i, "source_id": i + 2, "excluded": False} for i in range(171)]
        papers += [{"doi": HELD_DOI, "source_id": None, "excluded": True}] + [{"doi": "10.8888/held.%d" % i, "source_id": None, "excluded": True} for i in range(60)]
        self.manifest.write_text(json.dumps({"corpus_id": "classic-partial", "manifest_sha256": sha, "included": 172, "excluded": 61, "papers": papers}), encoding="utf-8")   # the real shape

    def rows(self):
        return [json.loads(l) for l in (self.run_dir / "answers.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]

    def save(self, rows):
        (self.run_dir / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def edit(self, fn, where=None):
        rows = self.rows()
        for r in rows:
            if where is None or where(r):
                fn(r)
        self.save(rows)

    def check(self, extra=(), manifest=True):
        argv = ["--answers", str(self.run_dir), "--questions", str(self.q), "--cells", CELLS, "--repetitions", "3", *extra]
        if manifest:
            argv += ["--manifest", str(self.manifest)]
        rc, out, err = quiet(argv)
        result = json.loads((self.run_dir / "run_check.json").read_text(encoding="utf-8")) if (self.run_dir / "run_check.json").exists() else None
        return rc, out, err, result

    def level(self, result, name):
        return next(c["level"] for c in result["checks"] if c["name"] == name)

    def detail(self, result, name):
        return next(c["detail"] for c in result["checks"] if c["name"] == name)


class GridTests(Case):
    def test_a_complete_clean_run_passes_with_no_fail(self):
        rc, out, err, res = self.check()
        self.assertEqual(rc, 0, out)
        self.assertNotEqual(res["verdict"], "FAIL")
        self.assertEqual(self.level(res, "grid"), "pass")
        self.assertIn("all 30 planned answers", self.detail(res, "grid"))     # 5 cells x 2 questions x 3 repetitions

    def test_a_missing_answer_is_a_fail_and_exit_1(self):
        rows = [r for r in self.rows() if not (r["cell_id"] == SONNET and r["question_id"] == "sample-q2" and r["repetition"] == 3)]
        self.save(rows)
        rc, out, err, res = self.check()
        self.assertEqual(rc, 1)
        self.assertEqual(self.level(res, "grid"), "FAIL")
        self.assertEqual(res["checks"][0]["data"]["by_status"]["missing"], 1)
        self.assertIn("sample-q2/", self.detail(res, "grid"))

    def test_a_failed_or_truncated_answer_is_a_hole_not_a_result(self):
        for status in ("failed", "truncated"):
            with self.subTest(status=status):
                rows = self.rows()
                rows[0]["status"] = status
                self.save(rows)
                rc, _, _, res = self.check()
                self.assertEqual(rc, 1)
                self.assertEqual(res["checks"][0]["data"]["by_status"][status], 1)
                self.setUp()      # fresh run for the next status

    def test_the_last_line_wins_when_an_answer_was_run_again(self):
        rows = self.rows()
        bad = copy.deepcopy(rows[0])
        bad["status"] = "failed"
        self.save([bad] + rows)                  # a failed first try, then the good one
        rc, _, _, res = self.check()
        self.assertEqual(rc, 0)
        self.assertEqual(res["superseded_lines"], 1)
        # and the other way round: a good answer overwritten by a later failure is a hole
        self.save(rows + [bad])
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)

    def test_an_answer_cut_off_even_after_its_re_ask_counts_and_is_listed_per_cell(self):             # D56 (Lior, 20 Dec): changes 6C.7
        rows = self.rows()
        rows[0]["status"] = "truncated"
        again = copy.deepcopy(rows[0])
        again["asks"] = 2
        self.save([rows[0], again] + rows[1:])                      # the first ask and its one re-ask, both cut off
        rc, out, _, res = self.check()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.level(res, "grid"), "pass")
        self.assertIn("1 cut off after their re-ask", self.detail(res, "grid"))
        self.assertEqual(self.level(res, "cut off"), "warn")
        self.assertIn("marked truncated", self.detail(res, "cut off"))
        cell = rows[0]["cell_id"]
        self.assertEqual(res["readings"][cell]["answers_cut_off"], 1)
        self.assertEqual(sum(r["answers_cut_off"] for r in res["readings"].values()), 1)
        self.assertNotEqual(res["verdict"], "FAIL")

    def test_a_cut_off_answer_without_its_re_ask_is_still_a_hole_and_so_is_a_missing_one(self):
        rows = self.rows()
        rows[0]["status"] = "truncated"
        self.save(rows)                                              # one line only: its re-ask has not happened
        rc, _, _, res = self.check()
        self.assertEqual((rc, self.level(res, "grid")), (1, "FAIL"))
        both = copy.deepcopy(rows[0])
        gone = [r for r in rows[1:] if not (r["cell_id"] == rows[1]["cell_id"] and r["question_id"] == rows[1]["question_id"] and r["repetition"] == rows[1]["repetition"])]
        self.save([rows[0], both] + gone)                            # the cut-off one now counts, but another answer is missing
        rc, _, _, res = self.check()
        self.assertEqual((rc, self.level(res, "grid")), (1, "FAIL"))
        self.assertIn("1 missing", self.detail(res, "grid"))
        self.assertNotIn("truncated", self.detail(res, "grid").split(":")[0])

    def test_an_answer_outside_the_plan_is_a_warning_not_a_failure(self):
        rows = self.rows()
        extra = copy.deepcopy(rows[0])
        extra["repetition"] = 7
        self.save(rows + [extra])
        rc, _, _, res = self.check()
        self.assertEqual(rc, 0)
        self.assertEqual(self.level(res, "extras"), "warn")
        self.assertEqual(res["checks"][1]["data"]["extra"][0][2], 7)

    def test_question_ids_narrow_the_plan(self):
        rc, out, err, res = self.check(["--question-ids", "sample-q1"])
        self.assertEqual(rc, 0)
        self.assertEqual(res["plan"]["questions"], ["sample-q1"])
        self.assertEqual(self.level(res, "extras"), "warn")                   # the q2 answers are now outside the plan
        rc, out, err, res = self.check(["--question-ids", "nope"])
        self.assertEqual(rc, 2)
        self.assertIn("nope", err)

    def test_bad_inputs_stop_with_exit_2(self):
        self.assertEqual(quiet(["--answers", str(self.d / "nothing"), "--questions", str(self.q)])[0], 2)
        self.assertEqual(quiet(["--answers", str(self.run_dir), "--questions", str(self.q), "--repetitions", "0"])[0], 2)
        self.assertEqual(quiet(["--answers", str(self.run_dir), "--questions", str(self.d / "missing.jsonl")])[0], 2)


class SettingsTests(Case):
    def test_settings_that_change_inside_a_cell_fail_but_per_answer_values_do_not(self):
        rows = self.rows()
        for i, r in enumerate(r for r in rows if r["cell_id"] == GRAPH):
            r["settings"]["timings"] = {"total_s": float(i)}                            # these differ per answer by nature
            r["settings"]["source_ids_in_order"] = [100 + i]
            r["settings"]["source_ids_in_report"] = [100 + i]
        self.save(rows)
        rc, _, _, res = self.check()
        self.assertEqual(self.level(res, "settings (within a cell)"), "pass")
        rows = self.rows()
        hit = [r for r in rows if r["cell_id"] == SONNET][0]
        hit["settings"]["effort"] = "high"
        self.save(rows)
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)
        self.assertEqual(self.level(res, "settings (within a cell)"), "FAIL")
        self.assertIn("effort", self.detail(res, "settings (within a cell)"))

    def test_a_model_name_that_moved_is_a_warning(self):
        rows = self.rows()
        [r for r in rows if r["cell_id"] == SONNET][0]["model_returned"] = "claude-sonnet-5-5-later"
        self.save(rows)
        rc, _, _, res = self.check()
        self.assertEqual(rc, 0)
        self.assertEqual(self.level(res, "model (within a cell)"), "warn")
        self.assertIn("claude-sonnet-5-5-later", self.detail(res, "model (within a cell)"))

    def test_different_search_caps_across_vendors_are_a_warning(self):
        self.edit(lambda r: r["settings"].__setitem__("max_uses", 9), where=lambda r: r["cell_id"] == SONNET)
        rc, _, _, res = self.check()
        self.assertEqual(self.level(res, "settings (across model cells)"), "warn")
        self.assertIn("search cap", self.detail(res, "settings (across model cells)"))


    def test_different_countries_across_vendors_are_a_warning(self):
        self.edit(lambda r: r["settings"].__setitem__("user_location_country", "DE"), where=lambda r: r["cell_id"] == SONNET)
        res = self.check()[3]
        self.assertEqual(self.level(res, "settings (across model cells)"), "warn")
        self.assertIn("country", self.detail(res, "settings (across model cells)"))


class OracleTests(Case):
    def test_two_server_commits_fail(self):
        rows = self.rows()
        [r for r in rows if r["cell_id"] == GRAPH][0]["settings"]["server_commit"] = "other0002"
        self.save(rows)
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)
        self.assertEqual(self.level(res, "oracle: server commit"), "FAIL")

    def test_the_preflight_commit_must_be_the_one_in_the_answers(self):
        (self.run_dir / "oracle_preflight.json").write_text(json.dumps({"commit": "fake0001abcdef1234"}), encoding="utf-8")
        self.assertEqual(self.level(self.check()[3], "oracle: server commit"), "pass")
        (self.run_dir / "oracle_preflight.json").write_text(json.dumps({"commit": "ffffffffffff"}), encoding="utf-8")
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("preflight", self.detail(res, "oracle: server commit"))

    def test_two_persona_hashes_fail(self):
        self.edit(lambda r: r["settings"].__setitem__("persona_sha256", "b" * 64), where=lambda r: r["cell_id"] == FULL and r["question_id"] == "sample-q2")
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)
        self.assertEqual(self.level(res, "oracle: persona"), "FAIL")

    def test_the_partial_cell_must_show_172_and_61_and_one_hash_equal_to_pin_and_manifest(self):
        self.assertEqual(self.level(self.check()[3], "oracle: partial corpus"), "pass")
        # counts wrong
        self.edit(lambda r: r["settings"]["corpus"].__setitem__("papers", 233), where=lambda r: r["cell_id"] == PARTIAL)
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("233", self.detail(res, "oracle: partial corpus"))

    def test_a_hash_that_changes_during_the_run_fails(self):
        rows = self.rows()
        [r for r in rows if r["cell_id"] == PARTIAL][-1]["settings"]["corpus"]["manifest_sha256"] = "a" * 64
        self.save(rows)
        rc, _, _, res = self.check(manifest=False)
        self.assertEqual(rc, 1)
        self.assertIn("different manifest hashes", self.detail(res, "oracle: partial corpus"))

    def test_the_pin_file_must_exist_and_equal_the_answers(self):
        pin = self.run_dir / "oracle_corpus_pin.json"
        data = json.loads(pin.read_text(encoding="utf-8"))
        pin.write_text(json.dumps({**data, "manifest_sha256": "c" * 64}), encoding="utf-8")
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("pin", self.detail(res, "oracle: partial corpus"))
        pin.unlink()
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("no oracle_corpus_pin.json", self.detail(res, "oracle: partial corpus"))

    def test_the_manifest_file_hash_must_be_the_one_the_server_used(self):
        self.write_manifest("d" * 64)
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("manifest file", self.detail(res, "oracle: partial corpus"))

    def test_missing_corpus_block_in_a_partial_answer_fails(self):
        self.edit(lambda r: r["settings"].pop("corpus"), where=lambda r: r["cell_id"] == PARTIAL and r["question_id"] == "sample-q1")
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("no manifest hash", self.detail(res, "oracle: partial corpus"))

    def test_the_full_cell_must_report_its_own_pool(self):
        self.edit(lambda r: r["settings"]["corpus"].__setitem__("corpus_id", "classic-partial"), where=lambda r: r["cell_id"] == FULL)
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)
        self.assertEqual(self.level(res, "oracle: full corpus"), "FAIL")

    def test_a_run_without_meatcode_cells_has_no_oracle_checks(self):
        res = run_check.run_checks([r for r in self.rows() if r["cell_id"] == SONNET],
                                   run_check.plan_keys([SONNET], ["sample-q1", "sample-q2"], 3), self.run_dir, None)
        self.assertFalse([c for c in res["checks"] if c["name"].startswith("oracle")])


class HeldBackTests(Case):
    def cite(self, cell, doi=None, url=None, only=None):
        def f(r):
            r["sources"].append({"url": url or "https://example.org/x", "title": "t", "domain": "example.org", "doi": doi, "cited": True})
        self.edit(f, where=lambda r: r["cell_id"] == cell and (only is None or r["question_id"] == only))

    def test_without_a_manifest_there_is_no_held_back_line_at_all(self):
        rc, _, _, res = self.check(manifest=False)
        self.assertFalse([c for c in res["checks"] if c["name"].startswith("held back")])

    def test_nobody_cites_a_held_back_paper_is_a_note_that_says_so(self):
        res = self.check()[3]
        self.assertEqual(self.level(res, "held back (note)"), "pass")
        self.assertIn("no answer cites", self.detail(res, "held back (note)"))

    def test_a_graph_answer_citing_a_held_back_paper_is_counted_by_normalised_doi_but_never_warns(self):
        self.cite(GRAPH, doi="https://doi.org/" + HELD_DOI.upper() + ".", only="sample-q1")
        self.edit(lambda r: r.__setitem__("answer_text", "x" * 400))
        rc, _, _, res = self.check()
        self.assertEqual(rc, 0)
        self.assertEqual(self.level(res, "held back (note)"), "pass")                  # D40: no warning, no gate
        self.assertEqual(res["verdict"], "pass")
        data = next(c for c in res["checks"] if c["name"] == "held back (note)")["data"]
        self.assertEqual(sorted(data["by_cell"]), [GRAPH])
        self.assertEqual(len(data["by_cell"][GRAPH]), 3)                       # q1 x 3 repetitions

    def test_a_doi_inside_a_url_counts_and_a_model_cell_is_counted_too(self):
        self.cite(SONNET, url="https://doi.org/" + HELD_DOI, only="sample-q2")
        res = self.check()[3]
        data = next(c for c in res["checks"] if c["name"] == "held back (note)")["data"]
        self.assertEqual(sorted(data["by_cell"]), [SONNET])

    def test_a_listed_paper_is_not_counted(self):
        self.cite(PARTIAL, doi="10.1234/synthetic.a")
        self.assertIn("no answer cites", self.detail(self.check()[3], "held back (note)"))

    def test_doi_normalisation_matches_the_rule_of_the_corpus_tool(self):
        n = run_check.normalise_doi
        self.assertEqual(n("https://doi.org/10.1/ABC."), "10.1/abc")
        self.assertEqual(n("DOI:10.1/Abc)"), "10.1/abc")
        self.assertEqual(n("http://dx.doi.org/10.1/abc"), "10.1/abc")
        self.assertEqual(n(None), "")

    def test_load_manifest_reads_only_the_hash_and_the_held_back_dois(self):
        m = run_check.load_manifest(self.manifest)
        self.assertIn(HELD_DOI, m["held_back"])
        self.assertEqual((len(m["held_back"]), m["included_n"], m["excluded_n"]), (61, 172, 61))
        self.assertEqual(m["manifest_sha256"][:16], "6c4e3f21d6cafc18")
        self.assertIsNone(run_check.load_manifest(None))


class ContentAndReadingsTests(Case):
    def test_leaks_are_listed_with_trace_ids_not_dropped(self):
        rows = self.rows()
        hit = [r for r in rows if r["cell_id"] == SONNET][0]
        hit["leak_flags"] = ["own-site"]
        self.save(rows)
        rc, _, _, res = self.check()
        self.assertEqual(rc, 0)
        self.assertEqual(self.level(res, "leaks"), "warn")
        self.assertEqual(next(c for c in res["checks"] if c["name"] == "leaks")["data"]["trace_ids"], [hit["trace_id"]])

    def test_the_searches_line_says_n_a_for_a_run_without_a_searching_model_cell_and_names_the_calibration_cell(self):                    # advisory, 21 Dec
        calib = {"cell_id": "calibration:deepinfra:deepseek-v4.1-flash-1214:high", "arm": "calibration", "status": "ok", "search_count_logged": 0, "trace_id": "t-cal", "question_id": "q1"}
        res = run_check.check_content({("c", "q1", 1): calib})
        line = next(c for c in res if c["name"] == "searches")
        self.assertEqual(line["level"], "pass")
        self.assertEqual(line["detail"], "n/a: no model cell with a web search in this run (the calibration cell has no search by design, D82)")
        plain = run_check.check_content({("c", "q1", 1): dict(calib, cell_id="meatcode:meatcode:graph:high", arm="meatcode")})
        self.assertEqual(next(c for c in plain if c["name"] == "searches")["detail"], "n/a: no model cell with a web search in this run")
        both = run_check.check_content({("c", "q1", 1): calib, ("d", "q1", 1): {"cell_id": SONNET, "status": "ok", "search_count_logged": 2, "trace_id": "t-s"}})
        self.assertEqual(next(c for c in both if c["name"] == "searches")["detail"], "every model answer ran at least one search")

    def test_a_model_answer_with_no_search_and_a_very_short_answer_are_warnings(self):
        self.edit(lambda r: r.__setitem__("search_count_logged", 0), where=lambda r: r["cell_id"] == SONNET)
        res = self.check()[3]
        self.assertEqual(self.level(res, "searches"), "warn")
        self.edit(lambda r: r.__setitem__("answer_text", "x" * 400))
        res = self.check()[3]
        self.assertEqual(self.level(res, "short answers"), "pass")
        self.edit(lambda r: r.__setitem__("answer_text", "tiny"), where=lambda r: r["cell_id"] == GRAPH)
        res = self.check()[3]
        self.assertEqual(self.level(res, "short answers"), "warn")

    def test_the_readings_per_cell_are_numbers_from_the_ok_answers(self):
        rows = self.rows()
        for i, r in enumerate([r for r in rows if r["cell_id"] == SONNET]):
            r["latency_s"] = [1.0, 2.0, 3.0, 4.0, 5.0, 12.0][i]       # median 3.5, mean 4.5
            r["cost_usd"] = {"total": 0.5}
        [r for r in rows if r["cell_id"] == SONNET][0]["attempts"] = 2
        self.save(rows)
        rd = self.check()[3]["readings"][SONNET]
        self.assertEqual(rd["answers_ok"], 6)
        self.assertEqual(rd["latency_median_s"], 3.5)
        self.assertEqual(rd["latency_p90_s"], 5.0)                 # nearest rank on 6 values: index round(0.9*5)=4 -> 5.0
        self.assertEqual(rd["cost_total_usd"], 3.0)
        self.assertEqual(rd["cost_per_answer_usd"], 0.5)
        self.assertEqual(rd["answers_with_retries"], 1)
        self.assertEqual(rd["searches_median"], 2)
        self.assertIsNone(self.check()[3]["readings"][GRAPH]["searches_median"])       # only model cells search

    def test_failed_answers_do_not_count_in_the_readings(self):
        rows = self.rows()
        [r for r in rows if r["cell_id"] == SONNET][0]["status"] = "failed"
        self.save(rows)
        rd = self.check()[3]["readings"][SONNET]
        self.assertEqual((rd["answers_ok"], rd["answers_all"]), (5, 6))

    def test_the_verdict_is_pass_warn_or_fail(self):
        self.edit(lambda r: r.__setitem__("answer_text", "x" * 400))
        self.assertEqual(self.check()[3]["verdict"], "pass")
        self.edit(lambda r: r.__setitem__("leak_flags", ["own-site"]), where=lambda r: r["cell_id"] == SONNET)
        self.assertEqual(self.check()[3]["verdict"], "warn")
        self.edit(lambda r: r.__setitem__("status", "failed"), where=lambda r: r["cell_id"] == SONNET)
        self.assertEqual(self.check()[3]["verdict"], "FAIL")

    def test_the_output_has_ids_and_numbers_but_no_question_or_answer_text(self):
        rows = self.rows()
        rows[0]["answer_text"] = "ANSWER-MARKER-text that must not be copied"
        self.save(rows)
        rc, out, err, res = self.check()
        blob = out + (self.run_dir / "run_check.json").read_text(encoding="utf-8")
        self.assertNotIn("ANSWER-MARKER", blob)
        self.assertNotIn("synthetic one", blob)                  # the question text
        self.assertNotIn("synthetic two", blob)

    def test_out_can_be_somewhere_else_and_exit_code_follows_the_verdict(self):
        dest = self.d / "elsewhere" / "rc.json"
        rc, out, err, _ = self.check(["--out", str(dest)])
        self.assertEqual(rc, 0)
        self.assertTrue(dest.exists())
        self.assertIn("RUN CHECK RESULT", out)


class RetrievalTests(Case):
    """Trial of 21 Dec: a classic answer can have no retrieved source (legitimate). The run check counts them per classic cell as a WARNING, never a failure."""
    def test_every_classic_answer_with_a_source_is_a_pass(self):
        rc, out, err, res = self.check()
        self.assertEqual(self.level(res, "oracle: retrieval"), "pass")
        data = next(c for c in res["checks"] if c["name"] == "oracle: retrieval")["data"]["by_cell"]
        self.assertEqual(sorted(data), [FULL, PARTIAL])                                                        # the graph cell is not counted
        self.assertTrue(all(v["no_sources"] == 0 for v in data.values()))

    def test_answers_with_no_source_are_counted_per_cell_as_a_warning_and_the_verdict_is_not_a_failure(self):
        self.edit(lambda r: r["settings"].pop("keyword_condensing", None), where=lambda r: r["cell_id"] in (FULL, PARTIAL))      # answers of a run without the D68 condenser (the dry fakes condense now)
        def empty(r):
            r["sources"] = []
            r["settings"]["used_fallback"] = True
        self.edit(empty, where=lambda r: r["cell_id"] == FULL and r["question_id"] == "sample-q1")
        self.edit(lambda r: r.__setitem__("sources", []), where=lambda r: r["cell_id"] == PARTIAL and r["repetition"] == 1 and r["question_id"] == "sample-q2")
        self.edit(lambda r: r.__setitem__("sources", []), where=lambda r: r["cell_id"] == GRAPH)                 # not a classic cell: not counted
        rc, out, err, res = self.check()
        self.assertEqual(rc, 0)
        self.assertEqual(self.level(res, "oracle: retrieval"), "warn")
        d = self.detail(res, "oracle: retrieval")
        self.assertIn("classic-full: 3 of 6 answers have no retrieved source (3 marked used_fallback; by question: sample-q1 3)", d)
        self.assertIn("classic-partial: 1 of 6 answers have no retrieved source (0 marked used_fallback; by question: sample-q2 1)", d)
        self.assertNotIn("EVEN AFTER keyword condensing", d)                                                  # no condensing in these answers: the D66 wording
        self.assertNotIn("graph", d)
        self.assertEqual(next(c for c in res["checks"] if c["name"] == "oracle: retrieval")["data"]["by_cell"][FULL], {"answers": 6, "no_sources": 3, "used_fallback": 3, "retrieval_failed": 0,
                                                                                                                                                                       "keyword_condensing": 0, "no_sources_by_question": {"sample-q1": 3}, "frozen_from": [], "frozen_answers": 0})

    def test_with_keyword_condensing_the_per_question_query_facts_are_no_settings_drift_and_the_warning_says_even_after_condensing(self):     # D68
        def condensed(r):
            q = r["question_id"]
            r["settings"].update(keyword_condensing=True, condenser_model="claude-haiku-5-5", condenser_prompt_sha256="ab" * 32, retrieval_query_sha256=q * 4,
                                 retrieval_terms_n=5 if q == "sample-q1" else 7, retrieval_query_words=9 if q == "sample-q1" else 11,
                                 retrieval_terms_dropped_words_n=2 if q == "sample-q1" else 0,                   # D69: the words filter dropped some for one question and none for the other
                                 condenser_cost_usd_shared=0.0001 if q == "sample-q1" else 0.0002, retrieval_terms_echo_ok=True)
        self.edit(condensed, where=lambda r: r["cell_id"] in (FULL, PARTIAL))
        self.edit(lambda r: r.__setitem__("sources", []), where=lambda r: r["cell_id"] == FULL and r["question_id"] == "sample-q2")
        rc, out, err, res = self.check()
        self.assertEqual(rc, 0, out)
        self.assertFalse([c["name"] for c in res["checks"] if c["level"] == "FAIL"])                              # no FAIL anywhere, so no false settings drift
        self.assertEqual(self.level(res, "oracle: retrieval"), "warn")
        d = self.detail(res, "oracle: retrieval")
        self.assertIn("by question: sample-q2 3", d)
        self.assertIn("EVEN AFTER keyword condensing", d)
        data = next(c for c in res["checks"] if c["name"] == "oracle: retrieval")["data"]["by_cell"]
        self.assertEqual((data[FULL]["keyword_condensing"], data[PARTIAL]["keyword_condensing"]), (6, 6))
        self.assertEqual(data[FULL]["no_sources_by_question"], {"sample-q2": 3})
        self.assertEqual(data[PARTIAL]["no_sources_by_question"], {})

    def test_frozen_keyword_terms_are_named_in_the_retrieval_check_and_a_partly_frozen_run_is_flagged(self):     # D73
        def condensed(r, frozen=True):
            r["settings"].update(keyword_condensing=True, condenser_model="claude-haiku-5-5", condenser_prompt_sha256="ab" * 32, retrieval_query_sha256=r["question_id"] * 4,
                                 retrieval_terms_n=5, retrieval_query_words=9, retrieval_terms_dropped_words_n=0, condenser_cost_usd_shared=0.0, retrieval_terms_echo_ok=True)
            if frozen:
                r["settings"]["condenser_frozen_from"] = "draft 3"
        self.edit(condensed, where=lambda r: r["cell_id"] in (FULL, PARTIAL))
        rc, out, err, res = self.check()
        self.assertEqual(self.level(res, "oracle: retrieval"), "pass")
        self.assertIn("(keyword terms frozen from draft 3, no model call in the run)", self.detail(res, "oracle: retrieval"))
        data = next(c for c in res["checks"] if c["name"] == "oracle: retrieval")["data"]["by_cell"]
        self.assertEqual((data[FULL]["frozen_from"], data[PARTIAL]["frozen_from"]), (["draft 3"], ["draft 3"]))
        self.edit(lambda r: r["settings"].pop("condenser_frozen_from"), where=lambda r: r["cell_id"] == PARTIAL and r["question_id"] == "sample-q1")        # one answer without the label
        d = self.detail(self.check()[3], "oracle: retrieval")
        self.assertIn("NOT on every classic answer or from more than one source", d)
        self.edit(lambda r: r.__setitem__("sources", []), where=lambda r: r["cell_id"] == FULL and r["question_id"] == "sample-q2")
        d = self.detail(self.check()[3], "oracle: retrieval")                                                  # the warning keeps the label too
        self.assertIn("EVEN AFTER keyword condensing", d)
        self.assertIn("keyword terms frozen from draft 3", d)

    def mixed_run(self, manifest=None, per_question=None, answers=None):                                        # D115: terms frozen on purpose from two drafts
        per_question = per_question or {"sample-q1": "ab" * 32, "sample-q2": "cd" * 32}
        folder = self.run_dir / "condenser"
        folder.mkdir(exist_ok=True)
        full = {"frozen": True, "mixed": True, "source_prompt_sha256_all": ["ab" * 32, "cd" * 32]}
        full.update(manifest or {})
        (folder / "_frozen.json").write_text(json.dumps(full), encoding="utf-8")
        for q, h in per_question.items():
            (folder / (q + ".json")).write_text(json.dumps({"question_id": q, "frozen": True, "source_prompt_sha256": h}), encoding="utf-8")
        used = answers or per_question
        self.edit(lambda r: r["settings"].update(keyword_condensing=True, condenser_model="claude-haiku-5-5", condenser_prompt_sha256=used[r["question_id"]],
                                                 condenser_frozen_from="draft 3"), where=lambda r: r["cell_id"] in (FULL, PARTIAL))
        return self.check()

    def test_terms_frozen_on_purpose_from_two_drafts_are_a_warning_and_not_a_settings_fail(self):
        rc, out, err, res = self.mixed_run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.level(res, "settings (within a cell)"), "pass")
        self.assertEqual(self.level(res, "keyword terms (two drafts)"), "warn")
        d = self.detail(res, "keyword terms (two drafts)")
        self.assertIn("abababababab for sample-q1; cdcdcdcdcdcd for sample-q2", d)

    def test_two_drafts_stay_a_fail_without_the_mixed_mark_or_when_an_answer_does_not_match_its_frozen_file(self):
        cases = {"not marked mixed": dict(manifest={"mixed": False}), "not frozen": dict(manifest={"frozen": False}), "one hash listed": dict(manifest={"source_prompt_sha256_all": ["ab" * 32]}),
                 "a file outside the list": dict(per_question={"sample-q1": "ab" * 32, "sample-q2": "ef" * 32}),
                 "swapped answers": dict(answers={"sample-q1": "cd" * 32, "sample-q2": "ab" * 32})}
        for name, kw in cases.items():
            with self.subTest(name):
                rc, out, err, res = self.mixed_run(**kw)
                self.assertEqual(rc, 1)
                self.assertEqual(self.level(res, "settings (within a cell)"), "FAIL")
                self.assertIn("condenser_prompt_sha256", self.detail(res, "settings (within a cell)"))
        self.mixed_run()
        self.edit(lambda r: r["settings"].update(condenser_prompt_sha256="cd" * 32), where=lambda r: r["cell_id"] == FULL and r["question_id"] == "sample-q1" and r["repetition"] == 2)
        self.assertEqual(self.level(self.check()[3], "settings (within a cell)"), "FAIL")                       # one answer off its frozen file
        self.mixed_run()
        self.edit(lambda r: r["settings"].update(temperature=0.1 if r["question_id"] == "sample-q1" else 0.2), where=lambda r: r["cell_id"] == FULL)
        d = self.detail(self.check()[3], "settings (within a cell)")                                            # another difference still fails, and only it is named
        self.assertIn("temperature", d)
        self.assertNotIn("condenser_prompt_sha256", d)

    def test_two_classic_cells_frozen_from_different_drafts_are_flagged(self):                                  # D73: one run takes one draft
        def condensed(r):
            r["settings"].update(keyword_condensing=True, condenser_model="claude-haiku-5-5", condenser_prompt_sha256="ab" * 32, retrieval_query_sha256=r["question_id"] * 4,
                                 retrieval_terms_n=5, retrieval_query_words=9, retrieval_terms_dropped_words_n=0, condenser_cost_usd_shared=0.0, retrieval_terms_echo_ok=True,
                                 condenser_frozen_from="draft 3" if r["cell_id"] == FULL else "draft 4")
        self.edit(condensed, where=lambda r: r["cell_id"] in (FULL, PARTIAL))
        d = self.detail(self.check()[3], "oracle: retrieval")
        self.assertIn("keyword terms frozen from draft 3 and draft 4", d)
        self.assertIn("NOT on every classic answer or from more than one source", d)

    def test_what_retrieval_did_may_differ_between_the_questions_of_one_cell_and_is_not_a_settings_drift(self):     # a real run has both kinds
        self.edit(lambda r: r["settings"].__setitem__("used_fallback", True), where=lambda r: r["cell_id"] == FULL and r["question_id"] == "sample-q1")
        self.edit(lambda r: r["settings"].__setitem__("used_fallback", False), where=lambda r: r["cell_id"] == FULL and r["question_id"] == "sample-q2")
        self.edit(lambda r: r["settings"].__setitem__("graph_source", "knowledge_graph_plus_model"), where=lambda r: r["cell_id"] == GRAPH and r["question_id"] == "sample-q1")
        self.edit(lambda r: r["settings"].__setitem__("graph_source", "knowledge_graph_only"), where=lambda r: r["cell_id"] == GRAPH and r["question_id"] == "sample-q2")
        rc, out, err, res = self.check()
        self.assertEqual((rc, self.level(res, "settings (within a cell)")), (0, "pass"))
        self.edit(lambda r: r["settings"].__setitem__("max_tokens", 5000), where=lambda r: r["cell_id"] == FULL and r["question_id"] == "sample-q1")
        self.assertEqual(self.level(self.check()[3], "settings (within a cell)"), "FAIL")                      # a real setting still must not drift

    def test_the_server_graph_cells_reference_counts_are_per_question_and_not_a_settings_drift(self):       # found by the D99 screen: five questions, one graph cell
        for n, q in enumerate(("sample-q1", "sample-q2")):
            self.edit(lambda r, n=n: r["settings"].update(references_n=20 + n, references_cited_n=5 + n, references_synthetic_n=n, references_not_retrieved_n=n),
                      where=lambda r, q=q: r["cell_id"] == GRAPH and r["question_id"] == q)
        rc, out, err, res = self.check()
        self.assertEqual((rc, self.level(res, "settings (within a cell)")), (0, "pass"))
        self.edit(lambda r: r["settings"].__setitem__("max_tokens", 5000), where=lambda r: r["cell_id"] == GRAPH and r["question_id"] == "sample-q1")
        self.assertEqual(self.level(self.check()[3], "settings (within a cell)"), "FAIL")                      # a real setting still must not drift

    def test_a_retrieval_error_is_a_failure_even_when_every_answer_of_the_cell_has_it(self):
        self.edit(lambda r: r["settings"].__setitem__("grounded", False), where=lambda r: r["cell_id"] == PARTIAL)                    # all 6: no drift, still wrong
        rc, out, err, res = self.check()
        self.assertEqual((rc, res["verdict"], self.level(res, "oracle: retrieval")), (1, "FAIL", "FAIL"))
        self.assertEqual(self.level(res, "settings (within a cell)"), "pass")
        self.assertIn("classic-partial: 6 of 6 answers report grounded=false", self.detail(res, "oracle: retrieval"))
        self.assertEqual(next(c for c in res["checks"] if c["name"] == "oracle: retrieval")["data"]["by_cell"][PARTIAL]["retrieval_failed"], 6)

    def test_a_failed_answer_is_not_counted_and_a_run_without_classic_cells_has_no_such_check(self):
        self.edit(lambda r: r.__setitem__("status", "failed"), where=lambda r: r["cell_id"] == FULL and r["repetition"] == 1)
        self.edit(lambda r: r.__setitem__("sources", []), where=lambda r: r["cell_id"] == FULL and r["repetition"] == 1)
        res = self.check()[3]
        self.assertEqual(self.level(res, "oracle: retrieval"), "pass")
        self.assertEqual(next(c for c in res["checks"] if c["name"] == "oracle: retrieval")["data"]["by_cell"][FULL]["answers"], 4)
        self.assertEqual(run_check.check_retrieval({GRAPH: [{"status": "ok", "sources": []}], "models:x": []}), [])


class ProvenanceTests(Case):
    """D61: the verdict of oracle_provenance.json (start) and oracle_provenance_end.json (end) is listed; a FAIL stops before the judge, a warning is shown."""
    def proof(self, name="oracle_provenance.json", verdict="pass", oracle=None, render="b6ae1e3c3a0d" + "0" * 28, checks=None):
        (self.run_dir / name).write_text(json.dumps({"verdict": verdict, "oracle_commit": oracle or self.commit(), "render_commit": render,
                                                      "checks": checks if checks is not None else [{"level": "pass", "name": "database", "detail": "same"}]}), encoding="utf-8")

    def commit(self):
        return next(r["settings"]["server_commit"] for r in self.rows() if r["cell_id"].startswith("meatcode:"))

    def test_a_dry_folder_without_a_proof_says_nothing(self):
        rc, out, err, res = self.check()
        self.assertEqual([c["name"] for c in res["checks"] if "provenance" in c["name"]], [])

    def test_a_live_run_without_a_proof_is_a_warning_not_a_failure(self):
        (self.run_dir / "oracle_preflight.json").write_text(json.dumps({"commit": self.commit()}), encoding="utf-8")
        rc, out, err, res = self.check()
        self.assertEqual(self.level(res, "oracle: provenance"), "warn")
        self.assertIn("not proven", self.detail(res, "oracle: provenance"))
        self.assertEqual(rc, 0)

    def test_a_passing_proof_is_listed_with_both_commits(self):
        self.proof()
        rc, out, err, res = self.check()
        self.assertEqual(self.level(res, "oracle: provenance (start)"), "pass")
        d = self.detail(res, "oracle: provenance (start)")
        self.assertIn(self.commit()[:12], d)
        self.assertIn("b6ae1e3c3a0d", d)
        self.assertEqual(rc, 0)

    def test_a_failed_proof_fails_the_run_check_and_a_warning_is_shown(self):
        self.proof(verdict="FAIL", checks=[{"level": "FAIL", "name": "server code", "detail": "x"}, {"level": "pass", "name": "database", "detail": "y"}])
        rc, out, err, res = self.check()
        self.assertEqual((rc, res["verdict"], self.level(res, "oracle: provenance (start)")), (1, "FAIL", "FAIL"))
        self.assertIn("needs a look: server code", self.detail(res, "oracle: provenance (start)"))
        self.proof(verdict="warn", checks=[{"level": "warn", "name": "answer model", "detail": "x"}])
        rc, out, err, res = self.check()
        self.assertEqual((rc, self.level(res, "oracle: provenance (start)")), (0, "warn"))
        self.assertEqual(res["verdict"], "warn")

    def test_the_end_proof_is_listed_and_a_changed_render_commit_is_a_warning(self):
        self.proof()
        self.proof("oracle_provenance_end.json", render="c7d1e2f3a4b5" + "0" * 28)
        rc, out, err, res = self.check()
        self.assertEqual(self.level(res, "oracle: provenance (end)"), "pass")
        self.assertEqual(self.level(res, "oracle: provenance (change)"), "warn")
        self.assertIn("b6ae1e3c3a0d", self.detail(res, "oracle: provenance (change)"))
        self.proof("oracle_provenance_end.json")
        self.assertNotIn("oracle: provenance (change)", [c["name"] for c in self.check()[3]["checks"]])

    def test_a_proof_made_for_another_oracle_commit_is_a_failure(self):
        self.proof(oracle="1234567890ab" + "0" * 28)
        rc, out, err, res = self.check()
        self.assertEqual((rc, self.level(res, "oracle: provenance (start)")), (1, "FAIL"))
        self.assertIn("1234567890ab", self.detail(res, "oracle: provenance (start)"))

    def test_an_unreadable_or_odd_proof_file_is_a_warning(self):
        (self.run_dir / "oracle_provenance.json").write_text("not json", encoding="utf-8")
        self.assertEqual(self.level(self.check()[3], "oracle: provenance (start)"), "warn")
        (self.run_dir / "oracle_provenance.json").write_text(json.dumps({"verdict": "maybe"}), encoding="utf-8")
        self.assertEqual(self.level(self.check()[3], "oracle: provenance (start)"), "warn")


class CutCellTests(Case):
    """D60: run 1 is the 12 cells without Gemini Carbon high. The cut cell is a NOTE in the run check, never a hole or a failure."""
    NOTE = "cells cut from run 1 (note)"
    WORDING = "Gemini Carbon high not run in run 1 (D60)"

    def run1(self):
        d = self.d / "run1"
        with contextlib.redirect_stdout(io.StringIO()):
            run_pilot.main(["--out", str(d), "--run-id", "r1", "--cells", run_pilot.RUN1_CELLS, "--repetitions", "1", "--no-langfuse"])
        return d

    def test_the_default_cells_are_the_thirteen_of_run_1_and_carbon_high_is_not_one_of_them(self):      # D94: the 12 of D60 plus the improved local graph cell
        ids = [c.cell for c in run_pilot.parse_cells(run_check.DEFAULT_CELLS)]
        self.assertEqual(len(ids), 13)
        self.assertNotIn("models:google:gemini-4-carbon:high", ids)
        self.assertEqual(run_check.DEFAULT_CELLS, run_pilot.RUN1_CELLS)
        self.assertEqual(len(run_pilot.parse_cells(run_check.DEFAULT_CELLS + ",gemini-4-carbon:high")), 14)        # the cell stays defined and runnable

    def test_a_complete_run_1_passes_with_the_note_and_no_hole(self):
        d = self.run1()
        rc, out, err = quiet(["--answers", str(d), "--questions", str(self.q), "--repetitions", "1"])
        self.assertEqual(rc, 0, out)
        res = json.loads((d / "run_check.json").read_text(encoding="utf-8"))
        self.assertEqual(self.level(res, "grid"), "pass")
        self.assertIn("all 26 planned answers", self.detail(res, "grid"))                                # 13 cells x 2 questions x 1 repetition
        self.assertEqual(self.level(res, self.NOTE), "pass")                                              # a note: never a warning, never a gate
        self.assertIn(self.WORDING, self.detail(res, self.NOTE))
        self.assertNotEqual(res["verdict"], "FAIL")
        self.assertEqual(len(res["plan"]["cells"]), 13)
        self.assertNotIn("carbon:high", json.dumps(res["readings"]))
        self.assertIn(self.WORDING, out)

    def test_the_note_never_changes_the_verdict_or_hides_a_real_failure(self):
        d = self.run1()
        rows = [json.loads(l) for l in (d / "answers.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        rows = [r for r in rows if not (r["cell_id"] == SONNET and r["question_id"] == "sample-q2")]
        (d / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        rc, out, err = quiet(["--answers", str(d), "--questions", str(self.q), "--repetitions", "1"])
        res = json.loads((d / "run_check.json").read_text(encoding="utf-8"))
        self.assertEqual((rc, res["verdict"], self.level(res, "grid")), (1, "FAIL", "FAIL"))
        self.assertEqual(self.level(res, self.NOTE), "pass")

    def test_other_plans_get_no_note(self):
        rc, out, err, res = self.check()                                                                  # the 5-cell trial plan of this file
        self.assertNotIn(self.NOTE, [c["name"] for c in res["checks"]])
        d = self.run1()
        quiet(["--answers", str(d), "--questions", str(self.q), "--repetitions", "1", "--cells", run_pilot.RUN1_CELLS + ",gemini-4-carbon:high"])       # the cell added back
        res = json.loads((d / "run_check.json").read_text(encoding="utf-8"))
        self.assertNotIn(self.NOTE, [c["name"] for c in res["checks"]])
        self.assertEqual(self.level(res, "grid"), "FAIL")                                                 # asked for, so a missing Carbon high IS a hole


class ImprovedCellCheckTests(unittest.TestCase):
    """D94: the local graph cells are not server cells (no server commit, no server persona hash); the improved cell has its own check."""

    def rec(self, cell="meatcode:meatcode:graph-improved:high", sha="a" * 64, retry=False, extracted=True, status="ok", improved=True):
        settings = {"improved": {"card_table_sha256": sha, "retry_step": retry, "sample_extraction_done": extracted}} if improved else {}
        return {"cell_id": cell, "status": status, "settings": settings, "sources": []}

    def test_local_graph_cells_do_not_count_as_server_answers_in_the_oracle_checks(self):
        server = {"meatcode:meatcode:graph:high": [{"cell_id": "meatcode:meatcode:graph:high", "status": "ok", "settings": {"server_commit": "abc123def456", "persona_sha256": "p" * 64}, "sources": []}]}
        both = dict(server, **{"meatcode:meatcode:graph-improved:high": [self.rec()], "meatcode:meatcode:graph-curated:high": [self.rec("meatcode:meatcode:graph-curated:high")]})
        names = {c["name"]: c["level"] for c in run_check.check_oracle(both, Path("/nonexistent"), None)}
        self.assertEqual(names["oracle: server commit"], "pass")
        self.assertEqual(names["oracle: persona"], "pass")
        self.assertTrue(run_check.is_local_graph("meatcode:meatcode:graph-improved:high"))
        self.assertTrue(run_check.is_local_graph("meatcode:meatcode:graph-curated:high"))
        self.assertFalse(run_check.is_local_graph("meatcode:meatcode:graph:high"))

    def test_no_improved_cell_no_check(self):
        self.assertEqual(run_check.check_improved({"meatcode:meatcode:graph:high": [self.rec("meatcode:meatcode:graph:high", improved=False)]}), [])

    def test_one_card_table_and_no_retry_passes(self):
        out = run_check.check_improved({"meatcode:meatcode:graph-improved:high": [self.rec(), self.rec()]})
        self.assertEqual([(c["name"], c["level"]) for c in out], [("improved cell: card table and steps", "pass")])
        self.assertIn("one card table (hash aaaaaaaaaaaa) in all 2 answers", out[0]["detail"])

    def test_two_card_tables_a_retry_step_or_a_missing_record_fail(self):
        for recs, text in (([self.rec(), self.rec(sha="b" * 64)], "2 different card tables"), ([self.rec(retry=True)], "report a retry step"), ([self.rec(improved=False)], "carry no improved-cell record")):
            out = run_check.check_improved({"meatcode:meatcode:graph-improved:high": recs})
            self.assertEqual(out[0]["level"], "FAIL")
            self.assertIn(text, out[0]["detail"])

    def test_a_table_without_the_extraction_is_a_warning_and_a_failed_answer_is_not_counted(self):
        out = run_check.check_improved({"meatcode:meatcode:graph-improved:high": [self.rec(extracted=False), self.rec(status="failed", improved=False)]})
        self.assertEqual([(c["name"], c["level"]) for c in out], [("improved cell: card table and steps", "pass"), ("improved cell: sample quotes", "warn")])
        self.assertIn("1 of 1 answers", out[1]["detail"])


class NestedSettingsTests(unittest.TestCase):
    """22 Dec (dry mock): the local graph cells keep what retrieval found, and the improved cell its label and tier, per QUESTION inside one nested block."""

    def recs(self, **changes):
        base = {"retrieval": {"recipe": "terms+reranker", "embedding_model": "m", "reranker": "r", "entities": 30, "pool_size": 3, "chunks_kept": 3, "papers": 2, "search_text_sha256": "x"},
                "improved": {"version": "D94", "card_table_version": "v1", "card_table_sha256": "a" * 64, "sample_extraction_done": True, "retry_step": False,
                             "agreement_label": "agree", "evidence_tier": "strong", "overview": {"papers": 2}, "own_words_found": True, "label_call": True}}
        out = []
        for i in range(2):
            rec = {"cell_id": "meatcode:meatcode:graph-improved:high", "settings": json.loads(json.dumps(base))}
            if i == 1:
                rec["settings"]["retrieval"].update(entities=12, pool_size=9, chunks_kept=5, papers=4, search_text_sha256="y")
                rec["settings"]["improved"].update(agreement_label="mixed", evidence_tier="thin", overview={"papers": 4}, own_words_found=False, label_call=False)
                for key, (sub, val) in changes.items():
                    rec["settings"][key][sub] = val
            out.append(rec)
        return {"meatcode:meatcode:graph-improved:high": out}

    def level(self, by_cell):
        return run_check.check_settings(by_cell)[0]["level"]

    def test_what_differs_by_question_inside_the_nested_blocks_is_no_drift(self):
        self.assertEqual(self.level(self.recs()), "pass")

    def test_a_constant_inside_the_nested_blocks_that_moved_is_a_failure(self):
        self.assertEqual(self.level(self.recs(retrieval=("reranker", "other"))), "FAIL")
        self.assertEqual(self.level(self.recs(improved=("card_table_sha256", "b" * 64))), "FAIL")
        self.assertEqual(self.level(self.recs(improved=("retry_step", True))), "FAIL")


PQ = "prompt (one for every answer)"
QQ = "questions (one text for every question id)"
SS = "sessions (same prompt and question file)"


class PromptAndQuestionTests(Case):
    """22 Dec (advisory, two-phase run 1): the shared prompt and each question must be the same for every answer of the run, also across phases on one run id."""

    def stamp(self, prompt="p" * 64, question=True):
        def fn(r):
            r["prompt_sha256"] = prompt
            if question:
                r["question_sha256"] = ("q-" + str(r["question_id"])).ljust(64, "0")
        self.edit(fn)

    def test_one_prompt_and_one_text_per_question_pass(self):
        self.stamp()
        rc, _, _, res = self.check()
        self.assertEqual(self.level(res, PQ), "pass")
        self.assertIn("pppppppppppp", self.detail(res, PQ))
        self.assertEqual(self.level(res, QQ), "pass")

    def test_a_prompt_that_changed_between_two_phases_fails_and_names_the_cells(self):
        self.stamp()
        self.edit(lambda r: r.update(prompt_sha256="n" * 64), where=lambda r: r["cell_id"] in (FULL, PARTIAL, GRAPH))        # the second phase was asked with an edited prompt
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)
        self.assertEqual(self.level(res, PQ), "FAIL")
        d = self.detail(res, PQ)
        self.assertIn("2 different prompts", d)
        self.assertIn("pppppppppppp", d)
        self.assertIn("nnnnnnnnnnnn", d)
        self.assertIn("classic-full", d)

    def test_a_question_whose_text_changed_between_phases_fails_and_names_it(self):
        self.stamp()
        self.edit(lambda r: r.update(question_sha256="z" * 64), where=lambda r: r["cell_id"] == GRAPH and r["question_id"] == "sample-q2")
        rc, _, _, res = self.check()
        self.assertEqual(rc, 1)
        self.assertEqual(self.level(res, QQ), "FAIL")
        self.assertIn("sample-q2", self.detail(res, QQ))
        self.assertEqual(self.level(res, PQ), "pass")

    def test_answers_with_no_recorded_hash_are_a_note_and_never_a_failure(self):
        self.edit(lambda r: (r.pop("prompt_sha256", None), r.pop("question_sha256", None)))
        rc, _, _, res = self.check()
        self.assertEqual(self.level(res, PQ), "pass")
        self.assertIn("no answer records a prompt hash", self.detail(res, PQ))
        self.assertEqual(self.level(res, QQ), "pass")
        self.assertIn("no answer records a question hash", self.detail(res, QQ))

    def test_an_answer_without_a_hash_is_not_counted_as_a_second_prompt(self):
        self.stamp()
        self.edit(lambda r: r.pop("prompt_sha256", None), where=lambda r: r["cell_id"] == SONNET)
        _, _, _, res = self.check()
        self.assertEqual(self.level(res, PQ), "pass")

    def test_only_the_latest_line_of_a_re_asked_answer_counts(self):
        self.stamp()
        rows = self.rows()
        old = dict(rows[0])
        old["prompt_sha256"] = "o" * 64                       # an earlier line of the same answer, asked again later with the right prompt
        self.save([old] + rows)
        _, _, _, res = self.check()
        self.assertEqual(self.level(res, PQ), "pass")

    def run_json(self, sessions):
        (self.run_dir / "run.json").write_text(json.dumps({"run_id": "r1", "sessions": sessions}), encoding="utf-8")

    def test_sessions_that_recorded_another_prompt_are_a_warning_when_the_answers_agree(self):
        self.stamp()
        self.run_json([{"system_prompt_sha256": "a" * 64, "questions_file_sha256": "f" * 64}, {"system_prompt_sha256": "b" * 64, "questions_file_sha256": "f" * 64}])
        rc, _, _, res = self.check()
        self.assertEqual(self.level(res, SS), "warn")
        self.assertIn("shared prompt", self.detail(res, SS))
        self.assertNotIn("question file", self.detail(res, SS))
        self.assertEqual(self.level(res, PQ), "pass")

    def test_sessions_with_another_question_file_are_a_warning(self):
        self.stamp()
        self.run_json([{"system_prompt_sha256": "a" * 64, "questions_file_sha256": "1" * 64}, {"system_prompt_sha256": "a" * 64, "questions_file_sha256": "2" * 64}])
        _, _, _, res = self.check()
        self.assertEqual(self.level(res, SS), "warn")
        self.assertIn("question file", self.detail(res, SS))

    def test_sessions_that_agree_pass_and_a_run_with_no_sessions_has_no_line(self):
        self.stamp()
        self.run_json([{"system_prompt_sha256": "a" * 64, "questions_file_sha256": "f" * 64}] * 2)
        _, _, _, res = self.check()
        self.assertEqual(self.level(res, SS), "pass")
        self.assertIn("2 session(s)", self.detail(res, SS))
        (self.run_dir / "run.json").write_text("{not json", encoding="utf-8")
        _, _, _, res = self.check()
        self.assertNotIn(SS, [c["name"] for c in res["checks"]])


if __name__ == "__main__":
    unittest.main(verbosity=1)
