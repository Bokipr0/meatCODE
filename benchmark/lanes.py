# Last updated: 2026-12-21 22:25 UTC · Claude (Sonnet 5.5, advisory) · D87: provider_lane knows the local graph cell (own lane `local:<kind>`) · earlier 2026-12-21 21:16 UTC · Claude (Sonnet 5.5, advisory) · D82: provider_lane knows the DeepInfra calibration cell (own lane `deepinfra:<model>`) · earlier 2026-12-21 08:25 UTC · Claude (Sonnet 5.5, advisory 2) · D57: Carbon high cut into one lane per question (SPLIT_BY_QUESTION, lane_of_task), projection per question lane · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: reask hook (a cut-off answer is asked once more, never trips the breaker) · earlier 2026-12-20 16:39 UTC · Claude (Sonnet 5.5, advisory 2) · D50 (Lior): the Gemini Carbon cells run on two lanes, low and high, side by side · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D44, Lior: the answer run must finish in under 2 hours): one sequential lane per provider, lanes in parallel, one writer
"""Lanes: how the answers of a run are spread over time (D42, D44).

The work of the answer step is waiting for APIs, not computing, so the answers of different providers can run at the same time. A LANE is
the list of answers that go to one backend; the answers of a lane run one after another (so a vendor never sees two requests from us at once
on one lane, and the order inside the lane keeps the seeded shuffle), the lanes run side by side:

    anthropic:claude-sonnet-5-5   (the low and the high cell)        openai:gpt-6.2-sol
    anthropic:claude-opus-5-5     (low, high)                        google:gemini-4-hydrogen   (low, high)
                                                                     google:gemini-4-carbon:low   (D50: Carbon is cut by thinking level, because one
                                                                     measured high answer took 588 s and the single lane would miss 2 h)
                                                                     google:gemini-4-carbon:high:<question id>   (D57: the high cell is cut once more, ONE LANE
                                                                     PER QUESTION, so that the window also holds when every high answer is cut off and asked again)
    oracle                        ALL THREE MeatCODE cells on ONE lane: they share the local server, the dev database and the hosted graph
                                  service (0.5 CPU), and one stream keeps the latency figures clean. (`--split-oracle`: the graph cell on its own
                                  lane, only if the smoke test shows one Oracle lane is too slow for the time limit.)

Rules the code keeps (each one has a test, and a mutation check that breaks it):
  * ONE writer. Lane threads only call `execute(task)` (the adapter) and put the result on a queue; `deliver(outcome)` runs on the calling
    thread alone, so answers.jsonl, the tracer and the screen are written by one thread, never interleaved.
  * A lane that fails does not stop the others. A lane stops itself after `breaker` failed answers in a row (a wrong key would otherwise fail
    every answer and cost time), and says so. Re-running the answers stage asks only the missing ones.
  * A vendor lane asks its failed answers once more after a cool-down (a rate-limit burst); the oracle lane never does (the Oracle adapter
    deliberately does not send a question twice: the server may still be working on it).
  * A spend cap (`Budget`) stops every lane from STARTING a new answer once it is reached; answers in flight finish (at most one per lane).
  * Ctrl+C once: the lanes finish the answer they are on, everything finished is written, then the run ends. Ctrl+C twice: quit at once.
"""
from __future__ import annotations

import queue
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from .anthropic_adapter import AnthropicCell
from .deepinfra_adapter import DeepInfraCell
from .graph_local import GraphLocalCell
from .google_adapter import GoogleCell
from .openai_adapter import OpenAICell
from .oracle_adapter import OracleCell

Task = tuple[dict, Any, int]                 # (question, cell, repetition): what run_pilot.plan_run makes
ORACLE_LANE = "oracle"
SERIAL_LANE = "all"
DEFAULT_BREAKER = 3
DEFAULT_COOLDOWN_S = 30.0
# D50 (Lior, 20 Dec, after the models smoke run): these provider lanes are cut by thinking level, the low cell and the high cell each get a lane of their
# own and run side by side. Gemini Carbon: one high answer took 588 s (two attempts), a low one 102 s, so one lane for its 30 answers projected 2 h 52 min
# against the 2 h of D44. Only Carbon is cut; every other model keeps one lane for its levels, and the Oracle lane assumptions are untouched.
SPLIT_BY_LEVEL = ("google:gemini-4-carbon",)
# D57 (Lior, 20 Dec, after smoke test 2: the Carbon high answer was cut off at the cap): a lane named here is cut once more, one lane per question (its repetitions
# stay together on it). In the worst case the plan prints (every Carbon high answer cut off and asked once more, D56) one lane would need about 3 h; five lanes need
# about a fifth. The Google daily quota is NOT helped by this: the same searches are made, only sooner.
SPLIT_BY_QUESTION = ("google:gemini-4-carbon:high",)

# What one answer takes on the wall clock, GUESSED until the smoke test measures it (nothing has run live). Used only for the plan's projection.
ASSUMED_LATENCY_S = {"low": 45.0, "high": 120.0, "oracle:classic-full": 90.0, "oracle:classic-partial": 90.0, "oracle:graph": 150.0}


def is_oracle_lane(lane: str) -> bool:
    return lane == ORACLE_LANE or lane.startswith(ORACLE_LANE + ":")


def provider_lane(cell: Any) -> str:
    """`family:model` of a model cell (what a key and a rate limit belong to), whatever lane the cell runs on."""
    if isinstance(cell, OpenAICell):
        return "openai:%s" % cell.model
    if isinstance(cell, GoogleCell):
        return "google:%s" % cell.model
    if isinstance(cell, GraphLocalCell):                 # D87: the local graph cell calls Anthropic, DeepInfra and two Postgres databases: its own lane, never behind the Oracle lanes
        return "local:%s" % cell.kind
    if isinstance(cell, DeepInfraCell):                  # D82: the calibration cell has its own lane (DeepInfra's key and rate limit)
        return "deepinfra:%s" % cell.model
    if isinstance(cell, AnthropicCell):
        return "anthropic:%s" % cell.model
    raise ValueError("no lane for a cell of type %s" % type(cell).__name__)


def provider_of_lane(lane: str) -> str:
    """`family:model` of a lane name: the thinking-level suffix of a split lane (`google:gemini-4-carbon:high`) is dropped."""
    return ":".join(lane.split(":")[:2])


def lane_of(cell: Any, split_oracle: bool = False, question_id: Optional[str] = None) -> str:
    """The lane of a cell: the Oracle cells share one (`split_oracle`: the graph cell gets a lane of its own, the two classic cells keep theirs: a
    switch for the case that one Oracle lane is too slow for the time limit; the graph service then sees one query at a time, the classic route none);
    a model cell goes to the lane of its provider and model (its low and high cells together), except the models in SPLIT_BY_LEVEL (D50), whose
    cells go to one lane per thinking level. A lane in SPLIT_BY_QUESTION (D57) is cut again by question: with a `question_id` the name gets it as a
    suffix (`google:gemini-4-carbon:high:QL-S1`); without one it is the lane of the cell as a whole (what a key check and a connection check group by)."""
    if isinstance(cell, OracleCell):
        if split_oracle:
            return "oracle:graph" if cell.kind == "graph" else "oracle:classic"
        return ORACLE_LANE
    lane = provider_lane(cell)
    lane = "%s:%s" % (lane, cell.level) if lane in SPLIT_BY_LEVEL else lane
    return "%s:%s" % (lane, question_id) if question_id is not None and lane in SPLIT_BY_QUESTION else lane


def lane_of_task(task: Task, split_oracle: bool = False) -> str:
    """The lane an answer runs on: the lane of its cell, cut by its question where D57 says so."""
    return lane_of(task[1], split_oracle, str(task[0].get("id")))


def lane_layout(cells: list[Any], split_oracle: bool = False) -> dict[str, list[Any]]:
    """lane -> its cells, lanes in the order of their first cell. A lane cut by question (D57) is listed whole here: the cells of a provider are what a key
    or a connection check groups by; `split` and `project` cut it by question."""
    out: dict[str, list[Any]] = {}
    for c in cells:
        out.setdefault(lane_of(c, split_oracle), []).append(c)
    return out


def split(plan: list[Task], serial: bool = False, split_oracle: bool = False) -> dict[str, list[Task]]:
    """The plan cut into lanes, each keeping the plan's order. `serial=True` is one lane holding the whole plan in its own order (the
    old behaviour: one answer after another)."""
    if serial:
        return {SERIAL_LANE: list(plan)}
    out: dict[str, list[Task]] = {}
    for task in plan:
        out.setdefault(lane_of_task(task, split_oracle), []).append(task)
    return out


class Budget:
    """A spend cap shared by all lanes. `cap=None` never stops anything."""

    def __init__(self, cap: Optional[float] = None):
        self.cap = cap
        self._spent = 0.0
        self._lock = threading.Lock()

    def add(self, usd: float) -> None:
        with self._lock:
            self._spent += float(usd or 0.0)

    @property
    def spent(self) -> float:
        with self._lock:
            return self._spent

    @property
    def exhausted(self) -> bool:
        return self.cap is not None and self.spent >= self.cap


@dataclass
class Outcome:
    lane: str
    task: Task
    record: Any                      # the adapter's AnswerRecord, or None when `execute` raised
    error: Optional[str]
    started_at: str
    wall_s: float
    pass_no: int                     # 1 = first try, 2 = asked again after a cool-down


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _failed(rec: Any) -> bool:
    return getattr(rec, "status", None) == "failed"


def _cost(rec: Any) -> float:
    try:
        return float((getattr(rec, "cost_usd", None) or {}).get("total") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def run_lanes(lanes: dict[str, list[Task]], *, execute: Callable[[Task], Any], deliver: Callable[[Outcome], None],
              max_parallel: Optional[int] = None, budget: Optional[Budget] = None, breaker: int = DEFAULT_BREAKER,
              retry_passes: int = 1, retry_lane: Callable[[str], bool] = lambda lane: not is_oracle_lane(lane),
              is_failed: Callable[[Any], bool] = _failed, reask: Callable[[Any], bool] = lambda rec: False, cost_of: Callable[[Any], float] = _cost, cooldown_s: float = DEFAULT_COOLDOWN_S,
              sleep: Callable[[float], None] = time.sleep, scrub: Callable[[str], str] = lambda s: s,
              notice: Callable[[str], None] = lambda s: sys.stderr.write(s + "\n")) -> dict[str, Any]:
    """Run every lane on its own thread. `execute(task)` runs on a lane thread; `deliver(outcome)` runs on THIS thread only.
    -> {"lanes": {lane: {planned, delivered (outcomes, retries included), failed (answers whose LAST try failed), skipped (never started),
    tripped, retried, wall_s}}, "wall_s", "interrupted", "budget_stopped", "crashes", "delivered", "failed"}"""
    stop = threading.Event()
    results: "queue.Queue[tuple]" = queue.Queue()
    slots = threading.Semaphore(max_parallel) if max_parallel and 0 < max_parallel < len(lanes) else None
    info: dict[str, dict[str, Any]] = {lane: {"planned": len(tasks), "delivered": 0, "failed": 0, "skipped": 0, "tripped": False, "retried": 0,
                                              "wall_s": 0.0} for lane, tasks in lanes.items()}
    t_start = time.monotonic()

    def attempt(lane: str, task: Task, pass_no: int) -> Outcome:
        t0, started = time.monotonic(), _now()
        try:
            rec, err = execute(task), None
        except Exception as exc:                          # an adapter bug is a finding, never a crash of the other lanes
            rec, err = None, scrub("%s: %s" % (type(exc).__name__, str(exc)[:200]))
        if budget is not None and rec is not None:
            budget.add(cost_of(rec))                      # counted the moment the answer ends, not when the writer gets to it
        return Outcome(lane, task, rec, err, started, round(time.monotonic() - t0, 3), pass_no)

    def worker(lane: str, tasks: list[Task]) -> None:
        began = time.monotonic()
        skipped, tripped, retried = 0, False, 0
        try:
            if slots is not None:
                slots.acquire()
            try:
                again: list[Task] = []
                consecutive = 0
                for i, task in enumerate(tasks):
                    if stop.is_set() or (budget is not None and budget.exhausted):
                        skipped += len(tasks) - i
                        break
                    out = attempt(lane, task, 1)
                    results.put(("outcome", out))
                    if out.record is None or is_failed(out.record):
                        consecutive += 1
                        if out.record is not None:
                            again.append(task)
                    else:
                        consecutive = 0
                        if reask(out.record):                      # D56: a cut-off answer is asked once more; it is no outage, so it never trips the breaker
                            again.append(task)
                    if consecutive >= breaker:
                        tripped, skipped = True, skipped + len(tasks) - i - 1
                        break
                passes = 0
                while again and not tripped and not stop.is_set() and passes < retry_passes and retry_lane(lane):
                    passes += 1
                    sleep(cooldown_s * passes)
                    left: list[Task] = []
                    consecutive = 0
                    for task in again:
                        if stop.is_set() or (budget is not None and budget.exhausted):
                            left.append(task)                  # stays an unresolved failure; the next run of the stage asks it again
                            continue
                        out = attempt(lane, task, passes + 1)
                        results.put(("outcome", out))
                        retried += 1
                        if out.record is None or is_failed(out.record):
                            consecutive += 1
                            left.append(task)
                            if consecutive >= breaker:
                                tripped = True
                                break
                        else:
                            consecutive = 0
                    again = left
            finally:
                if slots is not None:
                    slots.release()
        except BaseException as exc:                       # never let a lane die silently: the main loop must still hear that it ended
            results.put(("crash", lane, "%s: %s" % (type(exc).__name__, scrub(str(exc))[:200])))
        finally:
            results.put(("done", lane, {"skipped": skipped, "tripped": tripped, "retried": retried, "wall_s": round(time.monotonic() - began, 3)}))

    order = sorted(lanes.items(), key=lambda kv: -len(kv[1]))      # the longest lane starts first
    threads = [threading.Thread(target=worker, args=(lane, tasks), name="lane-" + lane, daemon=True) for lane, tasks in order]
    for t in threads:
        t.start()

    live = len(threads)
    delivered = 0
    last_bad: dict[tuple, bool] = {}              # (lane, question, cell, repetition) -> was its LAST outcome a failure
    deliver_error: list[BaseException] = []
    crashes: list[str] = []

    def drain() -> None:
        nonlocal live, delivered
        while live:
            try:
                msg = results.get(timeout=0.25)
            except queue.Empty:
                if not any(t.is_alive() for t in threads) and results.empty():
                    live = 0
                continue
            kind = msg[0]
            if kind == "done":
                live -= 1
                info[msg[1]].update(msg[2])
            elif kind == "crash":
                crashes.append("lane %s crashed: %s" % (msg[1], msg[2]))
                notice(crashes[-1])
            else:
                out: Outcome = msg[1]
                bad = out.record is None or is_failed(out.record)
                info[out.lane]["delivered"] += 1
                last_bad[(out.lane, str(out.task[0].get("id")), out.task[1].cell, out.task[2])] = bad
                try:
                    deliver(out)                           # the ONLY place that writes
                except Exception as exc:                   # e.g. a full disk: stop the lanes, but keep trying to write what is in flight
                    deliver_error.append(exc)
                    stop.set()
                delivered += 1

    interrupted = False
    try:
        drain()
    except KeyboardInterrupt:
        interrupted = True
        stop.set()
        notice("Ctrl+C: the lanes finish the answer they are on, everything finished is written, then the run ends (Ctrl+C again quits at once).")
        drain()
    for t in threads:
        t.join(timeout=5.0)
    for key, bad in last_bad.items():
        info[key[0]]["failed"] += 1 if bad else 0           # answers whose last try failed: what a re-run of the stage will ask again
    if deliver_error:
        raise deliver_error[0]
    return {"lanes": info, "wall_s": round(time.monotonic() - t_start, 3), "interrupted": interrupted, "crashes": crashes,
            "budget_stopped": bool(budget is not None and budget.exhausted), "delivered": delivered,
            "failed": sum(st["failed"] for st in info.values())}


# --------------------------------------------------------------------------------------------------------- the projection of the wall time
def assumed_latency_s(cell: Any) -> float:
    if isinstance(cell, OracleCell):
        return ASSUMED_LATENCY_S["oracle:" + cell.kind] if ("oracle:" + cell.kind) in ASSUMED_LATENCY_S else ASSUMED_LATENCY_S["oracle:classic-full"]
    return ASSUMED_LATENCY_S["low" if getattr(cell, "level", "high") == "low" else "high"]


def project(cells: list[Any], n_questions: int, repetitions: int, *, max_parallel: Optional[int] = None,
            latency_by_cell: Optional[dict[str, float]] = None, split_oracle: bool = False, question_ids: Optional[list[str]] = None) -> dict[str, Any]:
    """The wall time of the answers stage with lanes, and one after another, from a latency per cell (seconds; the smoke test's measured median
    where `latency_by_cell` has it, otherwise the ASSUMED table above). Lanes beyond `max_parallel` wait for a free slot (longest first). A lane in
    SPLIT_BY_QUESTION (D57) is one row per question (`question_ids`, or q1, q2, ... when the caller has none), each with the repetitions of its cells."""
    measured = latency_by_cell or {}
    rows, used_measured, used_assumed = [], 0, 0
    for lane, lane_cells in lane_layout(cells, split_oracle).items():
        per_answer = 0.0
        for c in lane_cells:
            if c.cell in measured and measured[c.cell] > 0:
                lat, used_measured = float(measured[c.cell]), used_measured + 1
            else:
                lat, used_assumed = assumed_latency_s(c), used_assumed + 1
            per_answer += lat
        if lane in SPLIT_BY_QUESTION:
            ids = [str(q) for q in question_ids] if question_ids is not None else ["q%d" % i for i in range(1, n_questions + 1)]
            for qid in ids:
                rows.append({"lane": "%s:%s" % (lane, qid), "cells": [c.cell for c in lane_cells], "answers": len(lane_cells) * repetitions,
                             "est_s": per_answer * repetitions})
        else:
            rows.append({"lane": lane, "cells": [c.cell for c in lane_cells], "answers": len(lane_cells) * n_questions * repetitions,
                         "est_s": per_answer * n_questions * repetitions})
    rows.sort(key=lambda r: -r["est_s"])
    slots = [0.0] * (max_parallel if max_parallel and 0 < max_parallel < len(rows) else max(1, len(rows)))
    for r in rows:                                                     # longest lane first onto the least loaded slot
        i = slots.index(min(slots))
        slots[i] += r["est_s"]
    serial = sum(r["est_s"] for r in rows)
    source = "measured" if used_assumed == 0 and used_measured else "assumed" if used_measured == 0 else "part measured, part assumed"
    return {"lanes": rows, "wall_s": max(slots) if slots else 0.0, "serial_s": serial, "source": source, "max_parallel": max_parallel}


def fmt_duration(seconds: float) -> str:
    m = int(round(seconds / 60.0))
    return "%d min" % m if m < 60 else "%d h %02d min" % (m // 60, m % 60)
