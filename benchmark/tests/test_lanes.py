# Last updated: 2026-12-21 23:38 UTC · Claude (Sonnet 5.5, advisory 2) · D94: the grid of these tests is the 12 cells of D60 plus Carbon high (run 1 now has a 13th cell) · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · 13-cell grid with Carbon high for the per-question lane tests · earlier 2026-12-21 08:25 UTC · Claude (Sonnet 5.5, advisory 2) · D57: per-question Carbon high lane tests (50 tests) · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: ReAskOfCutOffAnswers, PilotCutOffReAsk (47 tests) · earlier 2026-12-20 16:39 UTC · Claude (Sonnet 5.5, advisory 2) · D50: Gemini Carbon on two lanes (7 lanes, 8 with --split-oracle) · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D44): tests of the answer lanes
"""Run:  /usr/local/bin/python3 benchmark/tests/test_lanes.py   (from anywhere)"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import answer_store, lanes, run_pilot
from benchmark.smoke import DEFAULT_CELLS as RUN1_CELLS

TWELVE_CELLS = RUN1_CELLS.replace(",local:graph-improved:high", "")      # the 12 cells of D60; D94 added a 13th to run 1 (the improved local graph cell: its lane is tested separately below)
DEFAULT_CELLS = TWELVE_CELLS + ",gemini-4-carbon:high"        # D60: a 13-cell grid (the 12 plus the cut Carbon high cell): these tests cover its per-question lanes

CELLS = run_pilot.parse_cells(DEFAULT_CELLS)
Q = [{"id": "q%d" % i, "text": "t"} for i in range(1, 4)]


def make_plan(cells=CELLS, questions=Q, reps=2):
    return [(q, c, r) for r in range(1, reps + 1) for q in questions for c in cells]


def ok(cost=0.1):
    return SimpleNamespace(status="ok", cost_usd={"total": cost})


def failed():
    return SimpleNamespace(status="failed", cost_usd={"total": 0.0})


class Layout(unittest.TestCase):
    def test_the_thirteen_cells_make_seven_lanes(self):
        layout = lanes.lane_layout(CELLS)
        self.assertEqual(sorted(layout), ["anthropic:claude-opus-5-5", "anthropic:claude-sonnet-5-5", "google:gemini-4-carbon:high", "google:gemini-4-carbon:low",
                                          "google:gemini-4-hydrogen", "openai:gpt-6.2-sol", "oracle"])
        self.assertEqual(sorted(c.cell for c in layout["anthropic:claude-sonnet-5-5"]), sorted(c.cell for c in CELLS if "sonnet" in c.cell))
        self.assertEqual(len(layout["oracle"]), 3)                          # classic-full, classic-partial and graph share ONE lane
        self.assertEqual({len(v) for k, v in layout.items() if k != "oracle" and "carbon" not in k}, {2})

    def test_the_improved_local_graph_cell_of_run_1_has_its_own_lane_beside_the_oracle_lane(self):                  # D94
        layout = lanes.lane_layout(run_pilot.parse_cells(RUN1_CELLS))
        self.assertEqual([c.cell for c in layout["local:graph-improved"]], ["meatcode:meatcode:graph-improved:high"])
        self.assertEqual(len(layout["oracle"]), 3)                                                               # the server cells keep their one lane
        self.assertEqual(len(layout), 7)                                                                         # 6 lanes of the 12 cells of D60 (Carbon low, Hydrogen, Sonnet, Opus, GPT, oracle) + the local one

    def test_gemini_carbon_runs_on_two_lanes_one_per_thinking_level_and_nothing_else_is_cut(self):     # D50
        layout = lanes.lane_layout(CELLS)
        for level in ("low", "high"):
            lane = layout["google:gemini-4-carbon:" + level]
            self.assertEqual([c.cell for c in lane], ["models:google:gemini-4-carbon:" + level])
        self.assertEqual(len([k for k in layout if k.startswith("google:")]), 3)            # carbon low, carbon high, hydrogen
        self.assertEqual({c.level for c in layout["google:gemini-4-hydrogen"]}, {"low", "high"})   # the other models keep their levels on one lane
        for k in ("anthropic:claude-sonnet-5-5", "anthropic:claude-opus-5-5", "openai:gpt-6.2-sol"):
            self.assertEqual({c.level for c in layout[k]}, {"low", "high"})
        self.assertEqual(lanes.SPLIT_BY_LEVEL, ("google:gemini-4-carbon",))
        self.assertEqual(len(layout), 7)

    def test_provider_of_lane_drops_the_level_suffix_only_of_a_split_lane(self):
        self.assertEqual(lanes.provider_of_lane("google:gemini-4-carbon:high"), "google:gemini-4-carbon")
        self.assertEqual(lanes.provider_of_lane("google:gemini-4-hydrogen"), "google:gemini-4-hydrogen")
        self.assertEqual(lanes.provider_of_lane("openai:gpt-6.2-sol"), "openai:gpt-6.2-sol")
        for c in CELLS:
            if not isinstance(c, lanes.OracleCell):
                self.assertEqual(lanes.provider_of_lane(lanes.lane_of(c)), lanes.provider_lane(c))

    CARBON_HIGH = "google:gemini-4-carbon:high"

    def test_carbon_low_is_one_lane_and_carbon_high_is_one_lane_per_question_in_the_plans_order(self):      # D50 + D57 (Lior): five lanes in the full run
        plan = make_plan()
        parts = lanes.split(plan)
        self.assertEqual(parts["google:gemini-4-carbon:low"], [t for t in plan if t[1].cell == "models:google:gemini-4-carbon:low"])
        self.assertEqual(len(parts["google:gemini-4-carbon:low"]), len(Q) * 2)
        self.assertNotIn(self.CARBON_HIGH, parts)                               # the high cell has no lane of its own as a whole any more
        for q in Q:
            lane = "%s:%s" % (self.CARBON_HIGH, q["id"])
            self.assertEqual(parts[lane], [t for t in plan if t[1].cell == "models:google:gemini-4-carbon:high" and t[0]["id"] == q["id"]])
            self.assertEqual([t[2] for t in parts[lane]], [1, 2])               # all repetitions of ONE question stay together, round 1 first
        self.assertEqual(len(parts), 6 + len(Q))                                # the six other lanes (low, hydrogen, sonnet, opus, gpt, oracle) + one per question
        apart = lanes.split(plan, split_oracle=True)
        for lane in [k for k in parts if "carbon" in k]:
            self.assertEqual(apart[lane], parts[lane])                           # split_oracle does not touch them
        self.assertEqual(lanes.split(plan, serial=True).keys(), {lanes.SERIAL_LANE})       # --lanes 1 is still one lane for everything

    def test_only_the_carbon_high_lane_is_cut_by_question(self):                  # D57: "the Carbon low lane and the other lanes unchanged"
        self.assertEqual(lanes.SPLIT_BY_QUESTION, (self.CARBON_HIGH,))
        parts = lanes.split(make_plan())
        for lane, tasks in parts.items():
            if lane.startswith(self.CARBON_HIGH + ":"):
                self.assertEqual(len({t[0]["id"] for t in tasks}), 1, lane)
            else:
                self.assertEqual(len({t[0]["id"] for t in tasks}), len(Q), lane)    # every other lane holds all the questions

    def test_lane_of_takes_a_question_only_for_the_cut_lane_and_a_task_knows_its_own_lane(self):
        high = next(c for c in CELLS if c.cell == "models:google:gemini-4-carbon:high")
        low = next(c for c in CELLS if c.cell == "models:google:gemini-4-carbon:low")
        self.assertEqual(lanes.lane_of(high), self.CARBON_HIGH)                  # without a question: the lane of the cell as a whole (what key and connection checks group by)
        self.assertEqual(lanes.lane_of(high, question_id="QL-S1"), self.CARBON_HIGH + ":QL-S1")
        self.assertEqual(lanes.lane_of(low, question_id="QL-S1"), "google:gemini-4-carbon:low")
        for c in CELLS:
            if c not in (high,):
                self.assertEqual(lanes.lane_of(c, question_id="QL-S1"), lanes.lane_of(c))
        self.assertEqual(lanes.lane_of_task(({"id": "QL-S1", "text": "t"}, high, 3)), self.CARBON_HIGH + ":QL-S1")
        self.assertEqual(lanes.provider_of_lane(self.CARBON_HIGH + ":QL-S1"), "google:gemini-4-carbon")      # still one key, one provider

    def test_split_keeps_the_plans_order_inside_each_lane(self):
        plan = make_plan()
        parts = lanes.split(plan)
        self.assertEqual(sum(len(v) for v in parts.values()), len(plan))
        for lane, tasks in parts.items():
            self.assertEqual(tasks, [t for t in plan if lanes.lane_of_task(t) == lane])

    def test_split_oracle_gives_the_graph_cell_its_own_lane(self):
        layout = lanes.lane_layout(CELLS, split_oracle=True)
        self.assertEqual(sorted(k for k in layout if lanes.is_oracle_lane(k)), ["oracle:classic", "oracle:graph"])
        self.assertEqual(len(layout["oracle:classic"]), 2)
        self.assertEqual(len(layout["oracle:graph"]), 1)
        self.assertEqual(len(layout), 8)
        self.assertTrue(lanes.is_oracle_lane("oracle") and not lanes.is_oracle_lane("openai:gpt-6.2-sol"))
        plan = make_plan()
        self.assertEqual(sum(len(v) for v in lanes.split(plan, split_oracle=True).values()), len(plan))
        whole, apart = lanes.project(CELLS, 5, 3), lanes.project(CELLS, 5, 3, split_oracle=True)
        self.assertLess(apart["wall_s"], whole["wall_s"])                 # the longest lane got shorter

    def test_the_oracle_lanes_never_ask_a_question_twice_even_when_split(self):
        calls = defaultdict(int)
        lock = threading.Lock()

        def execute(task):
            if lanes.is_oracle_lane(lanes.lane_of(task[1], True)) and task[0]["id"] == "q2":
                with lock:
                    calls[(task[0]["id"], task[1].cell, task[2])] += 1
                return failed()
            return ok()
        summary = lanes.run_lanes(lanes.split(make_plan(), split_oracle=True), execute=execute, deliver=lambda o: None, breaker=99, sleep=lambda s: None)
        self.assertEqual(set(calls.values()), {1})
        self.assertEqual(sum(st["retried"] for lane, st in summary["lanes"].items() if lanes.is_oracle_lane(lane)), 0)

    def test_serial_is_one_lane_in_the_plans_own_order(self):
        plan = make_plan()
        self.assertEqual(lanes.split(plan, serial=True), {"all": plan})


class Running(unittest.TestCase):
    def run_it(self, execute, plan=None, **kw):
        seen = []
        main = threading.get_ident()
        threads = []

        def deliver(out):
            threads.append(threading.get_ident())
            seen.append(out)
        summary = lanes.run_lanes(lanes.split(plan or make_plan()), execute=execute, deliver=deliver, cooldown_s=0.0, sleep=lambda s: None, **kw)
        self.assertTrue(all(t == main for t in threads), "deliver must run on the calling thread only")
        return summary, seen

    def test_every_answer_runs_once_and_is_delivered_once(self):
        calls = defaultdict(int)
        lock = threading.Lock()

        def execute(task):
            with lock:
                calls[(task[0]["id"], task[1].cell, task[2])] += 1
            return ok()
        plan = make_plan()
        summary, seen = self.run_it(execute, plan)
        self.assertEqual(len(seen), len(plan))
        self.assertEqual(set(calls.values()), {1})
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(sum(st["planned"] for st in summary["lanes"].values()), len(plan))

    def test_the_lanes_really_run_at_the_same_time(self):
        barrier = threading.Barrier(6 + len(Q), timeout=10)   # passes only if every lane (D50: Carbon low apart; D57: Carbon high one lane per question) is inside `execute` together
        first = set()
        lock = threading.Lock()

        def execute(task):
            lane = lanes.lane_of_task(task)
            with lock:
                fresh = lane not in first
                first.add(lane)
            if fresh:
                barrier.wait()
            return ok()
        summary, seen = self.run_it(execute)
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(len(first), 6 + len(Q))

    def test_a_lane_never_runs_two_answers_at_once(self):
        inflight, peak, lock = defaultdict(int), defaultdict(int), threading.Lock()

        def execute(task):
            lane = lanes.lane_of_task(task)
            with lock:
                inflight[lane] += 1
                peak[lane] = max(peak[lane], inflight[lane])
            time.sleep(0.002)
            with lock:
                inflight[lane] -= 1
            return ok()
        self.run_it(execute)
        self.assertEqual(set(peak.values()), {1}, dict(peak))
        self.assertEqual(peak["oracle"], 1)                    # the three Oracle cells are one stream

    def test_execute_never_runs_on_the_main_thread(self):
        main = threading.get_ident()
        used = set()

        def execute(task):
            used.add(threading.get_ident())
            return ok()
        self.run_it(execute)
        self.assertNotIn(main, used)

    def test_max_parallel_one_runs_one_lane_at_a_time(self):
        inflight, peak, lock = [0], [0], threading.Lock()

        def execute(task):
            with lock:
                inflight[0] += 1
                peak[0] = max(peak[0], inflight[0])
            time.sleep(0.001)
            with lock:
                inflight[0] -= 1
            return ok()
        summary, seen = self.run_it(execute, max_parallel=1)
        self.assertEqual(peak[0], 1)
        self.assertEqual(len(seen), len(make_plan()))

    def test_serial_mode_asks_in_the_plans_order(self):
        order = []
        plan = make_plan(reps=1)
        lanes.run_lanes(lanes.split(plan, serial=True), execute=lambda t: order.append((t[0]["id"], t[1].cell, t[2])) or ok(), deliver=lambda o: None)
        self.assertEqual(order, [(q["id"], c.cell, r) for q, c, r in plan])


class Failing(unittest.TestCase):
    def run_it(self, execute, **kw):
        seen = []
        summary = lanes.run_lanes(lanes.split(make_plan()), execute=execute, deliver=seen.append, cooldown_s=0.0, sleep=lambda s: None, **kw)
        return summary, seen

    def test_one_broken_lane_does_not_stop_the_others(self):
        def execute(task):
            if lanes.lane_of(task[1]) == "google:gemini-4-hydrogen":
                raise RuntimeError("boom with sk-ABCDEFGHIJKLMNOPQRSTUVWX inside")
            return ok()
        summary, seen = self.run_it(execute, scrub=lambda s: s.replace("sk-ABCDEFGHIJKLMNOPQRSTUVWX", "[hidden]"))
        bad = summary["lanes"]["google:gemini-4-hydrogen"]
        self.assertTrue(bad["tripped"])
        self.assertEqual(bad["delivered"], 3)                                  # stopped after three in a row
        self.assertEqual(bad["skipped"], bad["planned"] - 3)
        for lane, st in summary["lanes"].items():
            if lane != "google:gemini-4-hydrogen":
                self.assertEqual((st["delivered"], st["failed"], st["tripped"]), (st["planned"], 0, False), lane)
        errors = [o.error for o in seen if o.error]
        self.assertTrue(errors and all("[hidden]" in e and "sk-" not in e for e in errors))
        self.assertTrue(all(o.record is None for o in seen if o.error))

    def test_a_failed_answer_is_asked_once_more_after_a_cool_down_on_a_vendor_lane(self):
        seen_calls = defaultdict(int)
        lock = threading.Lock()

        def execute(task):
            key = (task[0]["id"], task[1].cell, task[2])
            with lock:
                seen_calls[key] += 1
                n = seen_calls[key]
            return failed() if (lanes.lane_of(task[1]) == "openai:gpt-6.2-sol" and task[0]["id"] == "q2" and n == 1) else ok()
        summary, seen = self.run_it(execute)
        st = summary["lanes"]["openai:gpt-6.2-sol"]
        self.assertEqual(st["retried"], 4)                                      # q2 in both cells and both repetitions
        self.assertEqual(st["failed"], 0)                                       # the second try worked
        self.assertEqual({o.pass_no for o in seen if lanes.lane_of(o.task[1]) == "openai:gpt-6.2-sol"}, {1, 2})
        self.assertEqual(summary["failed"], 0)

    def test_a_still_failing_answer_is_reported_after_the_one_extra_try(self):
        calls = defaultdict(int)
        lock = threading.Lock()

        def execute(task):
            if lanes.lane_of(task[1]) == "anthropic:claude-opus-5-5" and task[0]["id"] == "q3" and task[2] == 2 and task[1].level == "low":
                with lock:
                    calls["x"] += 1
                return failed()
            return ok()
        summary, _ = self.run_it(execute)
        self.assertEqual(calls["x"], 2)                                         # first try + one more, never a third
        self.assertEqual(summary["lanes"]["anthropic:claude-opus-5-5"]["failed"], 1)
        self.assertEqual(summary["failed"], 1)

    def test_the_oracle_lane_never_asks_a_question_twice(self):
        calls = defaultdict(int)
        lock = threading.Lock()

        def execute(task):
            if lanes.lane_of(task[1]) == "oracle" and task[0]["id"] == "q2":
                with lock:
                    calls[(task[0]["id"], task[1].cell, task[2])] += 1
                return failed()
            return ok()
        summary, seen = self.run_it(execute, breaker=99)
        self.assertEqual(set(calls.values()), {1})
        self.assertEqual(summary["lanes"]["oracle"]["retried"], 0)
        self.assertEqual(summary["lanes"]["oracle"]["failed"], 6)
        self.assertEqual({o.pass_no for o in seen if lanes.lane_of(o.task[1]) == "oracle"}, {1})

    def test_a_lane_that_fails_three_in_a_row_stops_and_does_not_retry(self):
        calls = defaultdict(int)
        lock = threading.Lock()

        def execute(task):
            if lanes.lane_of(task[1]) == "openai:gpt-6.2-sol":
                with lock:
                    calls["n"] += 1
                return failed()
            return ok()
        summary, _ = self.run_it(execute)
        st = summary["lanes"]["openai:gpt-6.2-sol"]
        self.assertTrue(st["tripped"])
        self.assertEqual(calls["n"], 3)                                         # a wrong key costs three tries, not the whole lane
        self.assertEqual(st["retried"], 0)

    def test_a_success_resets_the_failure_count(self):
        pattern = iter([failed(), failed(), ok(), failed(), failed(), ok()] + [ok()] * 50)
        lock = threading.Lock()

        def execute(task):
            if lanes.lane_of(task[1]) != "openai:gpt-6.2-sol":
                return ok()
            with lock:
                return next(pattern)
        summary, _ = self.run_it(execute, retry_passes=0)
        self.assertFalse(summary["lanes"]["openai:gpt-6.2-sol"]["tripped"])
        self.assertEqual(summary["lanes"]["openai:gpt-6.2-sol"]["failed"], 4)

    def test_a_lane_that_crashes_outside_an_answer_still_ends(self):
        def retry_lane(lane):
            raise RuntimeError("retry policy bug")
        notes = []

        def execute(task):
            return failed() if lanes.lane_of(task[1]) == "openai:gpt-6.2-sol" and task[0]["id"] == "q1" and task[2] == 1 else ok()
        summary = lanes.run_lanes(lanes.split(make_plan()), execute=execute, deliver=lambda o: None, retry_lane=retry_lane, notice=notes.append,
                                  cooldown_s=0.0, sleep=lambda s: None)
        self.assertTrue(summary["crashes"] and "retry policy bug" in summary["crashes"][0])
        self.assertTrue(notes)
        self.assertEqual(summary["lanes"]["oracle"]["delivered"], summary["lanes"]["oracle"]["planned"])


class Stopping(unittest.TestCase):
    def test_the_spend_cap_stops_new_answers_but_keeps_the_finished_ones(self):
        budget = lanes.Budget(0.5)
        seen = []
        summary = lanes.run_lanes(lanes.split(make_plan()), execute=lambda t: (time.sleep(0.002), ok(0.1))[1], deliver=seen.append, budget=budget)
        self.assertTrue(summary["budget_stopped"])
        self.assertGreaterEqual(budget.spent, 0.5)
        self.assertLessEqual(budget.spent, 0.5 + 0.1 * (6 + len(Q) - 1) + 1e-9)   # at most one answer per lane was in flight (7 lanes, Carbon high cut into one per question)
        self.assertLess(len(seen), len(make_plan()))
        self.assertEqual(sum(st["delivered"] + st["skipped"] for st in summary["lanes"].values()), len(make_plan()))

    def test_without_a_cap_nothing_stops(self):
        b = lanes.Budget(None)
        b.add(1e9)
        self.assertFalse(b.exhausted)

    def test_ctrl_c_ends_the_run_after_the_answers_in_flight_and_writes_them(self):
        written = []
        notes = []
        state = {"raised": False}

        def deliver(out):
            if not state["raised"]:
                state["raised"] = True
                raise KeyboardInterrupt
            written.append(out)
        summary = lanes.run_lanes(lanes.split(make_plan()), execute=lambda t: (time.sleep(0.005), ok())[1], deliver=deliver, notice=notes.append)
        self.assertTrue(summary["interrupted"])
        self.assertTrue(notes and "Ctrl+C" in notes[0])
        self.assertEqual(len(written), summary["delivered"])
        self.assertLess(len(written) + 1, len(make_plan()))                     # the run ended early
        self.assertEqual(sum(st["skipped"] for st in summary["lanes"].values()) > 0, True)

    def test_a_write_error_stops_the_lanes_and_is_raised_after_the_join(self):
        got = []

        def deliver(out):
            got.append(out)
            raise OSError("disk full")
        with self.assertRaises(OSError):
            lanes.run_lanes(lanes.split(make_plan()), execute=lambda t: (time.sleep(0.01), ok())[1], deliver=deliver)
        self.assertGreaterEqual(len(got), 1)
        self.assertLess(len(got), len(make_plan()))


class PilotIntegration(unittest.TestCase):
    """run_pilot with the lanes, on the loopback fakes: same answers as one after another, one writer, a run record, resume, a spend cap."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))

    def pilot(self, out, *extra, cells=DEFAULT_CELLS, reps="2"):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = run_pilot.main(["--out", str(out), "--run-id", "r1", "--cells", cells, "--repetitions", reps, "--max-answers", "500",
                                 "--no-langfuse", "--retry-cooldown", "0", *extra])
        return rc, buf.getvalue()

    def test_lanes_and_one_after_another_give_the_same_answers(self):
        rc1, _ = self.pilot(self.d / "serial", "--lanes", "1")
        rc2, out = self.pilot(self.d / "lanes", "--lanes", "auto")
        self.assertEqual((rc1, rc2), (0, 0))
        a, b = answer_store.AnswerStore(self.d / "serial"), answer_store.AnswerStore(self.d / "lanes")
        self.assertEqual(len(a.rows()), 52)                                      # 13 cells x 2 sample questions x 2 repetitions
        self.assertEqual({r["trace_id"] for r in a.rows()}, {r["trace_id"] for r in b.rows()})
        self.assertEqual(len(b.rows()), len({r["trace_id"] for r in b.rows()}))   # nothing written twice, nothing torn
        self.assertIn("lane summary", out)
        high = "google:gemini-4-carbon:high"
        asked = sorted({r["question_id"] for r in b.rows()})
        self.assertEqual(sorted({e["lane"] for e in b.lane_events()}), sorted([k for k in lanes.lane_layout(CELLS) if k != high] + ["%s:%s" % (high, q) for q in asked]))
        self.assertEqual({e["lane"] for e in a.lane_events()}, {"all"})

    def test_the_run_record_and_the_index(self):
        self.pilot(self.d / "r", "--lanes", "auto")
        store = answer_store.AnswerStore(self.d / "r")
        rec = json.loads((self.d / "r" / "run.json").read_text(encoding="utf-8"))
        s = rec["sessions"][0]
        self.assertEqual((rec["run_id"], rec["mode"], s["concurrency"], s["answers_planned"]), ("r1", "dry", "lanes", 52))
        self.assertEqual(sum(s["lanes"].values()), 52)
        self.assertIn("same time", s["note"])
        self.assertIn("finished_at", s)
        store.build_index()
        self.assertEqual(store.check_index(), [])

    def test_a_second_start_asks_nothing_twice(self):
        self.pilot(self.d / "r", "--lanes", "auto")
        before = answer_store.AnswerStore(self.d / "r").rows()
        rc, out = self.pilot(self.d / "r", "--lanes", "auto")
        self.assertEqual(rc, 0)
        self.assertIn("0 answers to run", out)
        self.assertEqual(len(answer_store.AnswerStore(self.d / "r").rows()), len(before))
        runs = json.loads((self.d / "r" / "run.json").read_text(encoding="utf-8"))["sessions"]
        self.assertEqual(len(runs), 2)                                            # both starts are on record

    def test_the_spend_cap_stops_the_lanes_with_code_3_and_a_re_run_finishes_the_job(self):
        rc, out = self.pilot(self.d / "r", "--lanes", "auto", "--max-cost", "0.3")
        self.assertEqual(rc, 3)
        self.assertIn("STOPPED by the spend cap", out)
        done = len(answer_store.AnswerStore(self.d / "r").rows())
        self.assertTrue(0 < done < 52)
        rc, _ = self.pilot(self.d / "r", "--lanes", "auto")
        self.assertEqual(rc, 0)
        self.assertEqual(len(answer_store.AnswerStore(self.d / "r").latest()), 52)

    def test_split_oracle_runs_and_is_on_record(self):
        rc, out = self.pilot(self.d / "r", "--lanes", "auto", "--split-oracle")
        self.assertEqual(rc, 0)
        store = answer_store.AnswerStore(self.d / "r")
        self.assertEqual(sorted({e["lane"] for e in store.lane_events() if str(e["lane"]).startswith("oracle")}), ["oracle:classic", "oracle:graph"])
        self.assertIn("graph apart", json.loads((self.d / "r" / "run.json").read_text(encoding="utf-8"))["sessions"][0]["oracle_lanes"])
        self.assertEqual(len(store.latest()), 52)

    def test_lanes_option_is_checked(self):
        for bad in ("-2", "x", "1.5"):
            rc, out = self.pilot(self.d / "bad", "--lanes", bad)
            self.assertEqual(rc, 2, bad)
        self.assertEqual(run_pilot.parse_lanes("auto"), (False, None))
        self.assertEqual(run_pilot.parse_lanes("0"), (False, None))
        self.assertEqual(run_pilot.parse_lanes("1"), (True, None))
        self.assertEqual(run_pilot.parse_lanes("3"), (False, 3))

    def test_a_stopped_lane_ends_the_stage_with_code_3(self):
        # an Oracle run file that does not exist: the live check cannot run, so use a dry run with a cell whose adapter always fails instead
        from benchmark import fakes
        orig = fakes.FakeOpenAIServer.handle
        fakes.FakeOpenAIServer.handle = lambda self, path, headers, body: (401, {"error": {"message": "bad key"}})
        try:
            rc, out = self.pilot(self.d / "r", "--lanes", "auto", cells="gpt-6.2-sol:low,gpt-6.2-sol:high,sonnet-5-5:low", reps="3")
        finally:
            fakes.FakeOpenAIServer.handle = orig
        self.assertEqual(rc, 3)
        self.assertIn("STOPPED after 3 failed answers in a row", out)
        store = answer_store.AnswerStore(self.d / "r")
        self.assertEqual(len([r for r in store.latest() if r["vendor"] == "anthropic"]), 6)       # the other lane was not touched
        self.assertTrue(all(r["status"] == "failed" for r in store.latest() if r["vendor"] == "openai"))


class SinkUsesTheStore(unittest.TestCase):
    def test_the_always_on_sink_writes_through_the_answer_store(self):
        from unittest import mock
        from benchmark import tracing
        from benchmark.answer_record import AnswerRecord
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        sink = tracing.JsonlSink(d)
        rec = AnswerRecord(run_id="r", cell_id="c", arm="models", vendor="anthropic", model_requested="m", level="low", question_id="q", trace_id="t1", started_at="now")
        ctx = tracing.AnswerContext(run_id="r", cell="c", arm="models", vendor="anthropic", model="m", level="low", question_id="q", trace_id="t1")
        with mock.patch.object(answer_store.AnswerStore, "append", autospec=True) as appended:
            with sink.answer(ctx) as handle:
                handle.finish(rec)
        self.assertEqual(appended.call_count, 1)
        with sink.answer(ctx) as handle:                                           # and for real
            handle.finish(rec)
        self.assertEqual([r["trace_id"] for r in answer_store.AnswerStore(d).rows()], ["t1"])
        self.assertEqual(sink.done_trace_ids(), {"t1"})


class Projection(unittest.TestCase):
    def test_the_lanes_take_as_long_as_the_longest_lane(self):
        p = lanes.project(CELLS, 5, 3)
        self.assertEqual(len(p["lanes"]), 6 + 5)                      # six whole lanes + Carbon high, one lane per question (D57)
        self.assertAlmostEqual(p["wall_s"], max(r["est_s"] for r in p["lanes"]))
        self.assertAlmostEqual(p["serial_s"], sum(r["est_s"] for r in p["lanes"]))
        self.assertEqual(sum(r["answers"] for r in p["lanes"]), 195)
        self.assertEqual(p["source"], "assumed")
        self.assertLess(p["wall_s"], p["serial_s"] / 3)

    def test_the_carbon_splits_shorten_the_projection_by_the_measured_figures_of_the_models_smoke_run(self):    # D50 (levels) and D57 (questions)
        lat = {"models:google:gemini-4-carbon:high": 588.0, "models:google:gemini-4-carbon:low": 102.0}
        ids = ["QL-S1", "QL-S2", "QL-S3", "QN-S1", "QN-S2"]
        p = lanes.project(CELLS, 5, 3, latency_by_cell=lat, question_ids=ids)
        by_lane = {r["lane"]: r for r in p["lanes"]}
        self.assertNotIn("google:gemini-4-carbon:high", by_lane)
        high = [by_lane["google:gemini-4-carbon:high:" + q] for q in ids]
        for r in high:
            self.assertAlmostEqual(r["est_s"], 588.0 * 3)                      # one question: its three repetitions after each other, 29 min
            self.assertEqual((r["answers"], r["cells"]), (3, ["models:google:gemini-4-carbon:high"]))
        self.assertAlmostEqual(sum(r["est_s"] for r in high), 588.0 * 15)       # the same work as the one lane of D50 (2 h 27 min), now in five pieces
        self.assertEqual(lanes.fmt_duration(588.0 * 3), "29 min")
        self.assertAlmostEqual(by_lane["google:gemini-4-carbon:low"]["est_s"], 102.0 * 15)
        self.assertAlmostEqual(p["serial_s"] - sum(r["est_s"] for r in p["lanes"] if r["lane"].startswith("google:gemini-4-carbon")), p["serial_s"] - (588.0 + 102.0) * 15)
        self.assertAlmostEqual(p["wall_s"], max(r["est_s"] for r in p["lanes"]))   # the Oracle lane (82 min) is the longest now, not Carbon
        self.assertEqual(max(p["lanes"], key=lambda r: r["est_s"])["lane"], "oracle")
        self.assertEqual(lanes.fmt_duration(690.0 * 15), "2 h 52 min")

    def test_a_projection_without_question_ids_names_the_cut_lanes_q1_to_qn(self):
        p = lanes.project(CELLS, 4, 2)
        names = sorted(r["lane"] for r in p["lanes"] if r["lane"].startswith("google:gemini-4-carbon:high"))
        self.assertEqual(names, ["google:gemini-4-carbon:high:q%d" % i for i in range(1, 5)])
        self.assertEqual(sum(r["answers"] for r in p["lanes"]), 4 * 13 * 2)

    def test_the_oracle_lane_is_not_touched_by_the_carbon_split(self):                      # D50: "do not touch the Oracle lane assumptions"
        p = lanes.project(CELLS, 5, 3)
        oracle = [r for r in p["lanes"] if r["lane"] == "oracle"]
        self.assertEqual(len(oracle), 1)
        self.assertEqual(oracle[0]["answers"], 45)
        self.assertAlmostEqual(oracle[0]["est_s"], (90.0 + 90.0 + 150.0) * 15)

    def test_measured_latencies_replace_the_guesses(self):
        lat = {c.cell: 10.0 for c in CELLS}
        p = lanes.project(CELLS, 5, 3, latency_by_cell=lat)
        self.assertEqual(p["source"], "measured")
        self.assertAlmostEqual(p["serial_s"], 195 * 10.0)
        part = lanes.project(CELLS, 5, 3, latency_by_cell={CELLS[0].cell: 10.0})
        self.assertEqual(part["source"], "part measured, part assumed")

    def test_fewer_slots_than_lanes_take_longer(self):
        full = lanes.project(CELLS, 5, 3)
        two = lanes.project(CELLS, 5, 3, max_parallel=2)
        one = lanes.project(CELLS, 5, 3, max_parallel=1)
        self.assertLessEqual(full["wall_s"], two["wall_s"])
        self.assertLessEqual(two["wall_s"], one["wall_s"])
        self.assertAlmostEqual(one["wall_s"], one["serial_s"])

    def test_durations_read_in_plain_words(self):
        self.assertEqual(lanes.fmt_duration(47 * 60), "47 min")
        self.assertEqual(lanes.fmt_duration(72 * 60), "1 h 12 min")



def cut_off():
    return SimpleNamespace(status="truncated", cost_usd={"total": 0.2})


class ReAskOfCutOffAnswers(unittest.TestCase):
    """D56: a cut-off answer is asked once more in its lane; a second cut-off counts as the answer. A cut-off is no outage, so it never trips the breaker."""

    def run_it(self, results, tasks=None, breaker=3, hook=True):
        tasks = tasks or [({"id": "q1", "text": "t"}, CELLS[0], 1)]
        log = answer_store.AskLog()                                  # the same bookkeeping as run_pilot: asks are counted where the answer is made
        asked: list = []
        got: list = []
        replies = iter(results)

        def execute(task):
            asked.append(task)
            rec = next(replies)
            rec.trace_id = "%s/%s" % (task[0]["id"], task[2])
            rec.asks = log.record(rec.trace_id, rec.status)
            return rec
        summary = lanes.run_lanes(lanes.split(tasks), execute=execute, deliver=got.append, breaker=breaker, cooldown_s=0, sleep=lambda s: None,
                                  **({"reask": lambda rec: rec.status == "truncated" and log.may_re_ask(rec.trace_id)} if hook else {}))
        return asked, got, summary

    def lane(self, summary):
        return summary["lanes"]["anthropic:claude-sonnet-5-5"]

    def test_a_cut_off_answer_is_asked_once_more_and_the_second_try_is_delivered_after_it(self):
        asked, got, summary = self.run_it([cut_off(), ok()])
        self.assertEqual([o.pass_no for o in got], [1, 2])
        self.assertEqual([o.record.status for o in got], ["truncated", "ok"])
        self.assertEqual([o.record.asks for o in got], [1, 2])
        self.assertEqual((len(asked), summary["failed"], self.lane(summary)["retried"]), (2, 0, 1))

    def test_a_second_cut_off_counts_and_there_is_no_third_ask(self):
        asked, got, summary = self.run_it([cut_off(), cut_off(), ok()])
        self.assertEqual(len(asked), 2)
        self.assertEqual(summary["failed"], 0)                      # a still-cut-off answer is not "failed": a re-run of the stage does not ask it again

    def test_without_the_hook_a_cut_off_answer_is_not_asked_again(self):
        asked, got, _ = self.run_it([cut_off(), ok()], hook=False)
        self.assertEqual(len(asked), 1)

    def test_cut_off_answers_never_trip_the_breaker(self):
        tasks = [({"id": "q%d" % i, "text": "t"}, CELLS[0], 1) for i in range(1, 6)]
        asked, got, summary = self.run_it([cut_off() for _ in range(10)], tasks=tasks, breaker=2)
        self.assertFalse(self.lane(summary)["tripped"])
        self.assertEqual((len(asked), self.lane(summary)["skipped"]), (10, 0))        # five answers, each asked twice

    def test_a_failed_answer_is_still_asked_again_beside_a_cut_off_one(self):
        tasks = [({"id": "q1", "text": "t"}, CELLS[0], 1), ({"id": "q2", "text": "t"}, CELLS[0], 1)]
        asked, got, summary = self.run_it([failed(), cut_off(), ok(), ok()], tasks=tasks)
        self.assertEqual(len(asked), 4)
        self.assertEqual(sorted(o.pass_no for o in got), [1, 1, 2, 2])
        self.assertEqual(summary["failed"], 0)


class PilotCutOffReAsk(unittest.TestCase):
    """run_pilot on the loopback fakes with a vendor that always cuts the answer off: one re-ask, then the answer counts and a re-run asks nothing."""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.d, ignore_errors=True))

    def pilot(self, out):
        from benchmark.fakes import FakeOpenAIServer
        buf = io.StringIO()
        with mock.patch.object(run_pilot, "FakeOpenAIServer", lambda: FakeOpenAIServer(mode="truncated")), contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = run_pilot.main(["--out", str(out), "--run-id", "r1", "--cells", "gpt-6.2-sol:low", "--repetitions", "1", "--max-answers", "50",
                                 "--no-langfuse", "--retry-cooldown", "0", "--lanes", "auto"])
        return rc, buf.getvalue()

    def test_a_cut_off_answer_is_asked_exactly_twice_and_the_second_try_is_recorded(self):
        rc, out = self.pilot(self.d / "r")
        self.assertEqual(rc, 0, out)
        rows = answer_store.AnswerStore(self.d / "r").rows()
        self.assertEqual(len(rows), 4)                                                 # 2 sample questions x (the ask and its one re-ask)
        self.assertEqual(sorted(r["asks"] for r in rows), [1, 1, 2, 2])
        self.assertEqual({r["status"] for r in rows}, {"truncated"})
        self.assertIn("CUT OFF, asked once more", out)
        self.assertIn("CUT OFF again: it counts as the answer", out)
        self.assertEqual(answer_store.cut_off_for_good(rows), {r["trace_id"] for r in rows})

    def test_a_second_start_does_not_ask_a_cut_off_answer_a_third_time(self):
        self.pilot(self.d / "r")
        rc, out = self.pilot(self.d / "r")
        self.assertEqual(rc, 0)
        self.assertIn("0 answers to run", out)
        self.assertEqual(len(answer_store.AnswerStore(self.d / "r").rows()), 4)

    def test_a_start_that_stopped_after_the_first_cut_off_asks_the_re_ask_and_no_more(self):
        self.pilot(self.d / "r")
        store = answer_store.AnswerStore(self.d / "r")
        rows = store.rows()
        keep = [r for r in rows if r["asks"] == 1]                                      # as if the session ended before any re-ask
        (self.d / "r" / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in keep), encoding="utf-8")
        self.pilot(self.d / "r")
        rows2 = answer_store.AnswerStore(self.d / "r").rows()
        self.assertEqual(len(rows2), 4)                                                 # each answer got exactly one more ask, not two


if __name__ == "__main__":
    unittest.main()
