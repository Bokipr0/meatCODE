# Last updated: 2026-12-20 14:40 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D43): tests of the answer lanes
"""Run:  /usr/local/bin/python3 benchmark/tests/test_lanes.py   (from anywhere)"""
import sys
import threading
import time
import unittest
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import lanes, run_pilot
from benchmark.smoke import DEFAULT_CELLS

CELLS = run_pilot.parse_cells(DEFAULT_CELLS)
Q = [{"id": "q%d" % i, "text": "t"} for i in range(1, 4)]


def make_plan(cells=CELLS, questions=Q, reps=2):
    return [(q, c, r) for r in range(1, reps + 1) for q in questions for c in cells]


def ok(cost=0.1):
    return SimpleNamespace(status="ok", cost_usd={"total": cost})


def failed():
    return SimpleNamespace(status="failed", cost_usd={"total": 0.0})


class Layout(unittest.TestCase):
    def test_the_thirteen_cells_make_six_lanes(self):
        layout = lanes.lane_layout(CELLS)
        self.assertEqual(sorted(layout), ["anthropic:claude-opus-5-5", "anthropic:claude-sonnet-5-5", "google:gemini-4-carbon",
                                          "google:gemini-4-hydrogen", "openai:gpt-6.2-sol", "oracle"])
        self.assertEqual(sorted(c.cell for c in layout["anthropic:claude-sonnet-5-5"]), sorted(c.cell for c in CELLS if "sonnet" in c.cell))
        self.assertEqual(len(layout["oracle"]), 3)                          # classic-full, classic-partial and graph share ONE lane
        self.assertEqual({len(v) for k, v in layout.items() if k != "oracle"}, {2})

    def test_split_keeps_the_plans_order_inside_each_lane(self):
        plan = make_plan()
        parts = lanes.split(plan)
        self.assertEqual(sum(len(v) for v in parts.values()), len(plan))
        for lane, tasks in parts.items():
            self.assertEqual(tasks, [t for t in plan if lanes.lane_of(t[1]) == lane])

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
        barrier = threading.Barrier(6, timeout=10)            # passes only if all six lanes are inside `execute` together
        first = set()
        lock = threading.Lock()

        def execute(task):
            lane = lanes.lane_of(task[1])
            with lock:
                fresh = lane not in first
                first.add(lane)
            if fresh:
                barrier.wait()
            return ok()
        summary, seen = self.run_it(execute)
        self.assertEqual(summary["failed"], 0)
        self.assertEqual(len(first), 6)

    def test_a_lane_never_runs_two_answers_at_once(self):
        inflight, peak, lock = defaultdict(int), defaultdict(int), threading.Lock()

        def execute(task):
            lane = lanes.lane_of(task[1])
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
            if lanes.lane_of(task[1]) == "google:gemini-4-carbon":
                raise RuntimeError("boom with sk-ABCDEFGHIJKLMNOPQRSTUVWX inside")
            return ok()
        summary, seen = self.run_it(execute, scrub=lambda s: s.replace("sk-ABCDEFGHIJKLMNOPQRSTUVWX", "[hidden]"))
        bad = summary["lanes"]["google:gemini-4-carbon"]
        self.assertTrue(bad["tripped"])
        self.assertEqual(bad["delivered"], 3)                                  # stopped after three in a row
        self.assertEqual(bad["skipped"], bad["planned"] - 3)
        for lane, st in summary["lanes"].items():
            if lane != "google:gemini-4-carbon":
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

        def deliver(out):
            seen.append(out)
            budget.add(out.record.cost_usd["total"])
        summary = lanes.run_lanes(lanes.split(make_plan()), execute=lambda t: (time.sleep(0.002), ok(0.1))[1], deliver=deliver, budget=budget)
        self.assertTrue(summary["budget_stopped"])
        self.assertGreaterEqual(budget.spent, 0.5)
        self.assertLessEqual(budget.spent, 0.5 + 0.1 * 6 + 1e-9)               # at most one answer per lane was in flight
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


class Projection(unittest.TestCase):
    def test_the_lanes_take_as_long_as_the_longest_lane(self):
        p = lanes.project(CELLS, 5, 3)
        self.assertEqual(len(p["lanes"]), 6)
        self.assertAlmostEqual(p["wall_s"], max(r["est_s"] for r in p["lanes"]))
        self.assertAlmostEqual(p["serial_s"], sum(r["est_s"] for r in p["lanes"]))
        self.assertEqual(sum(r["answers"] for r in p["lanes"]), 195)
        self.assertEqual(p["source"], "assumed")
        self.assertLess(p["wall_s"], p["serial_s"] / 3)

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


if __name__ == "__main__":
    unittest.main()
