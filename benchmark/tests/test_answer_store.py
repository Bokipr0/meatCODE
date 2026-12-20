# Last updated: 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D44): tests of the shared answer store
"""Run:  /usr/local/bin/python3 benchmark/tests/test_answer_store.py   (from anywhere)"""
import contextlib
import io
import json
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import answer_store as store_mod
from benchmark.answer_store import AnswerStore, answers_path, read_jsonl


def rec(tid, cell="models:anthropic:claude-sonnet-5-5:low", q="q1", rep=1, status="ok", text="An answer.", cost=0.1, **extra):
    r = {"trace_id": tid, "run_id": "r1", "cell_id": cell, "arm": "models", "vendor": "anthropic", "model_requested": "claude-sonnet-5-5",
         "level": "low", "question_id": q, "repetition": rep, "status": status, "latency_s": 12.5, "answer_text": text,
         "cost_usd": {"total": cost}, "usage": {"input_tokens": 10, "output_tokens": 20}, "attempts": 1,
         "sources": [{"url": "https://a.example/x", "domain": "a.example", "doi": None, "title": "T", "cited": True}],
         "queries": [{"index": 0, "query": "search words"}], "citations": [], "errors": []}
    r.update(extra)
    return r


class Case(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))
        self.run_dir = self.d / "run"
        self.store = AnswerStore(self.run_dir)


class PathAndReading(Case):
    def test_a_folder_a_file_and_a_folder_that_does_not_exist_yet(self):
        self.run_dir.mkdir()
        self.assertEqual(answers_path(self.run_dir), self.run_dir / "answers.jsonl")
        self.assertEqual(answers_path(self.run_dir / "answers.jsonl"), self.run_dir / "answers.jsonl")
        self.assertEqual(answers_path(self.d / "not-yet"), self.d / "not-yet" / "answers.jsonl")
        self.assertEqual(answers_path(str(self.d / "x.jsonl")), self.d / "x.jsonl")

    def test_reading_survives_damage(self):
        self.assertEqual(read_jsonl(self.d / "missing.jsonl"), [])
        p = self.d / "a.jsonl"
        p.write_text('{"a": 1}\n\n   \n[1, 2]\n"text"\n{"b": 2}\n{"torn": tr', encoding="utf-8")
        self.assertEqual(read_jsonl(p), [{"a": 1}, {"b": 2}])        # blank, non-object and a torn last line are skipped, nothing raised


class Writing(Case):
    def test_many_lanes_writing_at_once_lose_nothing_and_tear_nothing(self):
        big = "x" * 30000                                              # larger than one buffered write
        def work(k):
            for i in range(40):
                self.store.append(rec("t-%d-%d" % (k, i), text=big + str(k)))
        threads = [threading.Thread(target=work, args=(k,)) for k in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        rows = self.store.rows()
        self.assertEqual(len(rows), 320)
        self.assertEqual(len({r["trace_id"] for r in rows}), 320)
        self.assertTrue(all(r["answer_text"].startswith(big) for r in rows))
        self.assertEqual(len(self.store.path.read_text(encoding="utf-8").splitlines()), 320)

    def test_the_run_record_merges_and_keeps_every_session(self):
        self.store.update_run_record(run_id="r1", mode="dry", session={"started_at": "t1", "lanes": {"a": 2}})
        data = self.store.update_run_record(finish_session={"finished_at": "t2"})
        data = self.store.update_run_record(session={"started_at": "t3"})
        self.assertEqual(data["run_id"], "r1")
        self.assertEqual([s["started_at"] for s in data["sessions"]], ["t1", "t3"])
        self.assertEqual(data["sessions"][0]["finished_at"], "t2")
        self.assertNotIn("finished_at", data["sessions"][1])
        self.assertFalse((self.run_dir / "run.json.tmp").exists())


class Reading(Case):
    def test_a_re_asked_answer_replaces_the_failed_one(self):
        self.store.append(rec("a", status="failed", text=""))
        self.store.append(rec("b"))
        self.store.append(rec("a", status="ok", text="now fine"))
        self.assertEqual(len(self.store.rows()), 3)
        latest = self.store.latest()
        self.assertEqual([r["trace_id"] for r in latest], ["a", "b"])
        self.assertEqual(latest[0]["answer_text"], "now fine")
        self.assertEqual(self.store.done_trace_ids(), {"a", "b"})
        self.assertEqual(self.store.get("a")["status"], "ok")
        self.assertIsNone(self.store.get("zzz"))

    def test_only_ok_and_refusal_are_done(self):
        for tid, st in (("a", "ok"), ("b", "refusal"), ("c", "failed"), ("d", "truncated"), ("e", "paused")):
            self.store.append(rec(tid, status=st))
        self.assertEqual(self.store.done_trace_ids(), {"a", "b"})

    def test_a_failed_line_after_an_ok_line_shows_as_failed_but_the_answer_is_never_asked_again(self):
        # the file's last line is the state (run_check calls a good answer overwritten by a failure a hole), but an answer with a finished
        # line anywhere is never asked, or paid for, twice
        self.store.append(rec("a", status="ok", text="paid for"))
        self.store.append(rec("a", status="failed", text=""))
        self.assertEqual(self.store.latest()[0]["status"], "failed")
        self.assertEqual(self.store.done_trace_ids(), {"a"})

    def test_latest_rows_takes_a_key_and_a_cell_filter_and_drops_rows_without_one(self):
        rows = [rec("a", cell="c1"), rec("a", cell="c1", text="again"), rec("b", cell="c2"), {"status": "ok", "cell_id": "c3"}]
        self.assertEqual([r["trace_id"] for r in store_mod.latest_rows(rows)], ["a", "b"])
        self.assertEqual([r["trace_id"] for r in store_mod.latest_rows(rows, keep_cells=["c2"])], ["b"])
        self.assertEqual({r["cell_id"] for r in store_mod.latest_rows(rows, key=lambda r: r.get("cell_id"))}, {"c1", "c2", "c3"})
        self.assertEqual(store_mod.latest_rows([], key=lambda r: 1), [])

    def test_groups_are_ordered_by_repetition(self):
        for rep in (3, 1, 2):
            self.store.append(rec("t%d" % rep, rep=rep))
        g = self.store.groups()
        self.assertEqual([r["repetition"] for r in g[("q1", "models:anthropic:claude-sonnet-5-5:low")]], [1, 2, 3])

    def test_the_summary_holds_counts_and_no_text(self):
        self.store.append(rec("a", text="SECRET ANSWER WORDS"))
        self.store.append(rec("b", cell="meatcode:meatcode:graph:high", status="truncated", cost=0.5))
        s = self.store.summary()
        self.assertEqual(s["answers"], 2)
        self.assertAlmostEqual(s["cost_usd"], 0.6)
        self.assertEqual(s["cells"]["meatcode:meatcode:graph:high"]["status"], {"truncated": 1})
        self.assertNotIn("SECRET", json.dumps(s))


class Index(Case):
    def fill(self):
        self.store.append(rec("a", q="q1", rep=1))
        self.store.append(rec("b", q="q1", rep=2, text="Second repetition."))
        self.store.append(rec("c", q="q2", cell="meatcode:meatcode:graph:high", status="failed", text=""))
        self.store.append_lane_event({"trace_id": "a", "lane": "anthropic:claude-sonnet-5-5", "wall_s": 12.7})

    def test_the_index_agrees_with_the_file_and_carries_the_lane(self):
        self.fill()
        path = self.store.build_index()
        self.assertEqual(path.name, "answers.sqlite")
        self.assertEqual(self.store.check_index(), [])
        con = sqlite3.connect(str(path))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM answers").fetchone()[0], 3)
        self.assertEqual(con.execute("SELECT lane FROM answers WHERE trace_id='a'").fetchone()[0], "anthropic:claude-sonnet-5-5")
        self.assertEqual(con.execute("SELECT COUNT(*) FROM sources").fetchone()[0], 3)
        self.assertEqual(con.execute("SELECT query FROM queries LIMIT 1").fetchone()[0], "search words")
        self.assertEqual(json.loads(con.execute("SELECT record_json FROM answers WHERE trace_id='b'").fetchone()[0])["answer_text"], "Second repetition.")
        con.close()
        self.assertFalse((self.run_dir / "answers.sqlite.tmp").exists())

    def test_a_rebuild_follows_a_re_asked_answer(self):
        self.fill()
        self.store.build_index()
        self.store.append(rec("c", q="q2", cell="meatcode:meatcode:graph:high", status="ok", text="fixed"))
        self.assertNotEqual(self.store.check_index(), [])                # the index is stale until it is rebuilt
        self.store.build_index()
        self.assertEqual(self.store.check_index(), [])
        con = sqlite3.connect(str(self.run_dir / "answers.sqlite"))
        self.assertEqual(con.execute("SELECT status FROM answers WHERE trace_id='c'").fetchone()[0], "ok")
        con.close()

    def test_a_changed_file_is_noticed(self):
        self.fill()
        self.store.build_index()
        self.store.append(rec("d"))
        problems = self.store.check_index()
        self.assertTrue(problems and "answers" in problems[0])
        lines = self.store.path.read_text(encoding="utf-8").splitlines()
        edited = [json.dumps(dict(json.loads(l), answer_text="CHANGED")) if json.loads(l)["trace_id"] == "a" else l for l in lines]
        self.store.path.write_text("\n".join(edited) + "\n", encoding="utf-8")
        self.store.build_index()
        self.assertEqual(self.store.check_index(), [])                   # rebuilt: agrees again

    def test_an_index_with_the_same_count_but_other_answers_is_not_trusted(self):
        self.fill()
        self.store.build_index()
        text = self.store.path.read_text(encoding="utf-8").replace('"trace_id": "a"', '"trace_id": "z"')     # same number of answers, one of them another
        self.store.path.write_text(text, encoding="utf-8")
        problems = self.store.check_index()
        self.assertTrue(any("different trace ids" in p for p in problems), problems)

    def test_the_missing_index_is_reported_and_open_index_builds_it(self):
        self.fill()
        self.assertIn("no index file", self.store.check_index()[0])
        con = store_mod.open_index(self.run_dir)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM answers").fetchone()[0], 3)
        with self.assertRaises(sqlite3.OperationalError):
            con.execute("DELETE FROM answers")                           # read-only
        con.close()

    def test_open_index_rebuilds_a_stale_file(self):
        self.fill()
        store_mod.open_index(self.run_dir).close()
        import os, time
        time.sleep(0.02)
        self.store.append(rec("e"))
        os.utime(self.store.path, (time.time() + 5, time.time() + 5))
        con = store_mod.open_index(self.run_dir)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM answers").fetchone()[0], 4)
        con.close()


class CommandLine(Case):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = store_mod.main(list(argv))
        return rc, out.getvalue(), err.getvalue()

    def test_summary_index_and_query(self):
        self.store.append(rec("a", text="PRIVATE WORDS"))
        rc, out, _ = self.run_cli("summary", str(self.run_dir))
        self.assertEqual(rc, 0)
        self.assertIn("1 answers", out)
        self.assertNotIn("PRIVATE", out)
        rc, out, _ = self.run_cli("index", str(self.run_dir))
        self.assertEqual(rc, 0)
        self.assertIn("agrees", out)
        rc, out, _ = self.run_cli("query", str(self.run_dir), "SELECT cell_id, status FROM answers")
        self.assertEqual(rc, 0)
        self.assertIn("ok", out)
        rc, _, err = self.run_cli("query", str(self.run_dir), "DELETE FROM answers")
        self.assertEqual(rc, 2)
        self.assertIn("SQL error", err)
        self.assertEqual(self.store.check_index(), [])                   # the delete did not touch the index

    def test_a_missing_run_is_a_clear_error(self):
        rc, _, err = self.run_cli("summary", str(self.d / "nothing"))
        self.assertEqual(rc, 2)
        self.assertIn("No answers.jsonl", err)



class CutOffTests(Case):
    """D56 (Lior, 20 Dec): a cut-off answer is asked once more at the same cap; if it is cut off again it counts as the answer."""

    def test_two_cut_off_lines_make_an_answer_that_counts_and_one_does_not(self):
        one = [rec("a", status="truncated")]
        two = [rec("a", status="truncated"), rec("a", status="truncated")]
        self.assertEqual(store_mod.cut_off_for_good(one), set())
        self.assertEqual(store_mod.cut_off_for_good(two), {"a"})

    def test_a_cut_off_answer_that_then_came_out_whole_or_failed_is_not_cut_off_for_good(self):
        self.assertEqual(store_mod.cut_off_for_good([rec("a", status="truncated"), rec("a", status="ok")]), set())
        self.assertEqual(store_mod.cut_off_for_good([rec("a", status="truncated"), rec("a", status="truncated"), rec("a", status="ok")]), set())
        self.assertEqual(store_mod.cut_off_for_good([rec("a", status="truncated"), rec("a", status="failed")]), set())
        self.assertEqual(store_mod.cut_off_for_good([rec("a", status="failed"), rec("a", status="truncated")]), set())

    def test_an_answer_cut_off_after_its_re_ask_is_done_and_one_without_its_re_ask_is_asked_again(self):
        st = AnswerStore(self.d / "run")
        st.append(rec("a", status="truncated"))
        st.append(rec("b", status="truncated"))
        st.append(rec("b", status="truncated"))
        st.append(rec("c", status="ok"))
        self.assertEqual(st.done_trace_ids(), {"b", "c"})

    def test_the_ask_log_counts_every_ask_and_allows_exactly_one_re_ask_across_sessions(self):
        log = store_mod.AskLog([rec("a", status="truncated"), rec("b", status="failed")])          # asked in an earlier session
        self.assertTrue(log.may_re_ask("a") is False or True)                                      # (see below: decided by the cut-off count)
        self.assertTrue(log.may_re_ask("a"))                                                       # one cut-off so far: the re-ask is still to come
        self.assertEqual(log.record("a", "truncated"), 2)                                          # the re-ask was cut off again
        self.assertFalse(log.may_re_ask("a"))                                                      # no third ask
        self.assertEqual(log.record("b", "truncated"), 2)                                          # a failure and then a cut-off: the first cut-off
        self.assertTrue(log.may_re_ask("b"))
        self.assertEqual(log.record("new", "ok"), 1)
        self.assertTrue(log.may_re_ask("new"))


if __name__ == "__main__":
    unittest.main()
