# Last updated: 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: cut_off_for_good, AskLog, done = ok or cut off after its re-ask · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D44, Lior's request): the one place every stage reads and writes the answers of a run
"""The answer store: the one place every stage reads and writes the answers of a run.

    data/benchmark/runs/<run_id>/            (git-ignored; never leaves the Mac)
        answers.jsonl      THE record. One line per answer, appended by ONE writer, whatever the number of lanes. A later line for the same
                           trace id replaces an earlier one (a failed answer asked again). Everything else is derived from this file.
        raw/               the vendors' raw replies, one file per call (the adapters write them; each record holds the path and the sha256)
        lanes.jsonl        one line per answer: which lane ran it, when, how long it took on the wall clock (answers_by_lane in the report)
        run.json           the run record: lane layout, concurrency, spend cap, one entry per start of the answers stage
        answers.sqlite     a read-only INDEX built from answers.jsonl (tables answers, sources, queries). Delete it any time: it is rebuilt.
        check/ scoring/ references/ probes/ report.md          what the later stages write

Why one module: five modules each had their own `read_jsonl` and their own `src / "answers.jsonl" if src.is_dir() else src`. A fix to one
(a torn last line, a re-run line) never reached the others. Now the judge route (score_run), the run check, the references, the probes, the page
fetcher, the report and the smoke test all read through here.

    python3 -m benchmark.answer_store summary <run folder>             # counts per cell and status, no answer text
    python3 -m benchmark.answer_store index <run folder>               # (re)build answers.sqlite and check it against answers.jsonl
    python3 -m benchmark.answer_store query <run folder> "SELECT ..."  # read-only SQL on the index; answer text is column record_json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import threading
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Union

ANSWERS_FILE = "answers.jsonl"
LANES_FILE = "lanes.jsonl"
RUN_FILE = "run.json"
INDEX_FILE = "answers.sqlite"
DONE_STATUSES = ("ok", "refusal")        # failed / truncated / paused answers may be asked again (run_pilot, tracing)
TRUNCATED_RE_ASKS = 1                    # D56 (Lior, 20 Dec): a cut-off answer is asked ONCE more at the same cap; if it is cut off again it counts as the answer

PathLike = Union[str, Path]


def answers_path(src: PathLike) -> Path:
    """A run folder or an answers.jsonl file -> the answers.jsonl path. A folder that does not exist yet counts as a folder."""
    p = Path(src)
    return p if (p.suffix == ".jsonl" and not p.is_dir()) else p / ANSWERS_FILE


def read_jsonl(path: PathLike) -> list[dict[str, Any]]:
    """Every JSON object of a .jsonl file. A missing file gives []; blank lines, a torn line (a run stopped mid-write) and lines that are
    not objects are skipped, never raised: one damaged line must not stop a stage."""
    p = Path(path)
    rows: list[dict[str, Any]] = []
    if not p.is_file():
        return rows
    with p.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def latest_rows(rows: Iterable[dict[str, Any]], keep_cells: Optional[Iterable[str]] = None,
                key: Optional[Callable[[dict[str, Any]], Any]] = None) -> list[dict[str, Any]]:
    """One row per answer: the LAST line written for it wins (a re-asked answer replaces the failed one; a good answer followed by a later
    failed line is shown as failed, so the anomaly is seen and not hidden). Order of first appearance. The answer is identified by its trace
    id unless `key` says otherwise (run_check: cell, question, repetition; smoke: the cell). Rows whose key is empty are dropped (the runner
    always writes a trace id). `keep_cells` limits the result to those cell ids."""
    keep = set(keep_cells) if keep_cells is not None else None
    keyf = key or (lambda r: r.get("trace_id"))
    seen: dict[Any, dict[str, Any]] = {}
    for r in rows:
        k = keyf(r)
        if k in (None, "") or (keep is not None and r.get("cell_id") not in keep):
            continue
        seen[k] = r
    return list(seen.values())


def cut_off_for_good(rows: Iterable[dict[str, Any]]) -> set[str]:
    """D56: trace ids whose LAST line is status `truncated` and which had their re-ask (so 1 + TRUNCATED_RE_ASKS lines with that status). Such an answer is
    not a hole and not asked again: it counts as the answer, is scored on its partial text and is reported as cut off. A cut-off answer that has not had
    its re-ask yet is not in this set (it is still to be asked)."""
    cut: dict[str, int] = defaultdict(int)
    last: dict[str, str] = {}
    for r in rows:
        tid = r.get("trace_id")
        if not tid:
            continue
        last[str(tid)] = str(r.get("status"))
        if r.get("status") == "truncated":
            cut[str(tid)] += 1
    return {t for t, n in cut.items() if n >= 1 + TRUNCATED_RE_ASKS and last.get(t) == "truncated"}


class AskLog:
    """D56: how many times each answer has been asked (every line of answers.jsonl is one ask) and how many of those were cut off, read once when the stage
    starts and kept up to date by the lane threads, so that a cut-off answer gets exactly one re-ask even across a stopped and resumed stage."""

    def __init__(self, rows: Iterable[dict[str, Any]] = ()):
        self._lock = threading.Lock()
        self.asks: dict[str, int] = defaultdict(int)
        self.cut: dict[str, int] = defaultdict(int)
        for r in rows:
            if r.get("trace_id"):
                self.asks[str(r["trace_id"])] += 1
                self.cut[str(r["trace_id"])] += 1 if r.get("status") == "truncated" else 0

    def record(self, trace_id: str, status: str) -> int:
        """Count one finished ask -> the number of asks of this answer so far, this one included."""
        with self._lock:
            self.asks[trace_id] += 1
            if status == "truncated":
                self.cut[trace_id] += 1
            return self.asks[trace_id]

    def may_re_ask(self, trace_id: str) -> bool:
        with self._lock:
            return self.cut[trace_id] < 1 + TRUNCATED_RE_ASKS


class AnswerStore:
    """One run's answers. Reads are plain functions of the file; `append` is the only write and is safe from any thread."""

    def __init__(self, src: PathLike):
        self.path = answers_path(src)
        self.run_dir = self.path.parent
        self._lock = threading.Lock()

    # ------------------------------------------------------------------------------------------------------------------ writing
    def _append_line(self, path: Path, obj: dict[str, Any]) -> None:
        line = json.dumps(obj, ensure_ascii=False) + "\n"
        with self._lock:                                    # one line = one write, never interleaved with another lane's
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()
                os.fsync(fh.fileno())                       # an answer that was paid for survives a crash of the runner

    def append(self, record: dict[str, Any]) -> None:
        self._append_line(self.path, record)

    def append_lane_event(self, event: dict[str, Any]) -> None:
        self._append_line(self.run_dir / LANES_FILE, event)

    def update_run_record(self, **fields: Any) -> dict[str, Any]:
        """Merge `fields` into run.json (created on first use). `sessions` is a list: pass `session=<dict>` to add one, or
        `finish_session=<dict>` to merge into the last one. Written atomically."""
        with self._lock:
            p = self.run_dir / RUN_FILE
            try:
                data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
            except ValueError:
                data = {}
            data.setdefault("created_at", now_iso())
            data.setdefault("sessions", [])
            session, finish = fields.pop("session", None), fields.pop("finish_session", None)
            data.update(fields)
            if session is not None:
                data["sessions"].append(session)
            if finish is not None and data["sessions"]:
                data["sessions"][-1].update(finish)
            self.run_dir.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, p)
            return data

    # ------------------------------------------------------------------------------------------------------------------ reading
    def rows(self) -> list[dict[str, Any]]:
        """Every line of answers.jsonl, in file order (a re-run answer appears twice: use `latest` for the current state)."""
        return read_jsonl(self.path)

    def latest(self, keep_cells: Optional[Iterable[str]] = None) -> list[dict[str, Any]]:
        """The current state of every answer: see `latest_rows`."""
        return latest_rows(self.rows(), keep_cells)

    def done_trace_ids(self) -> set[str]:
        """Trace ids with a finished line (ok, refusal) ANYWHERE in the file: such an answer is never asked, or paid for, again. D56: also an answer
        that was cut off and had its one re-ask (it counts as the answer)."""
        rows = self.rows()
        return {str(r.get("trace_id")) for r in rows if r.get("status") in DONE_STATUSES and r.get("trace_id")} | cut_off_for_good(rows)

    def ask_log(self) -> "AskLog":
        return AskLog(self.rows())

    def get(self, trace_id: str) -> Optional[dict[str, Any]]:
        for r in reversed(self.rows()):
            if r.get("trace_id") == trace_id:
                return r
        return None

    def by_cell(self) -> dict[str, list[dict[str, Any]]]:
        out: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in self.latest():
            out[str(r.get("cell_id"))].append(r)
        return dict(out)

    def groups(self) -> dict[tuple[str, str], list[dict[str, Any]]]:
        """(question_id, cell_id) -> its repetitions in order: what the consistency recipe and the judge route read."""
        out: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for r in self.latest():
            out[(str(r.get("question_id")), str(r.get("cell_id")))].append(r)
        for rows in out.values():
            rows.sort(key=lambda r: int(r.get("repetition") or 1))
        return dict(out)

    def lane_events(self) -> list[dict[str, Any]]:
        return read_jsonl(self.run_dir / LANES_FILE)

    def summary(self) -> dict[str, Any]:
        """Counts only: no question, answer or query text. What `summary` prints and the smoke test checks."""
        cells: dict[str, dict[str, Any]] = {}
        for cell, rows in sorted(self.by_cell().items()):
            status: dict[str, int] = defaultdict(int)
            for r in rows:
                status[str(r.get("status"))] += 1
            cells[cell] = {"answers": len(rows), "status": dict(status),
                           "cost_usd": round(sum(float((r.get("cost_usd") or {}).get("total") or 0.0) for r in rows), 4),
                           "latency_median_s": _median([float(r.get("latency_s") or 0.0) for r in rows])}
        latest = self.latest()
        return {"path": str(self.path), "lines": len(self.rows()), "answers": len(latest), "cells": cells,
                "questions": sorted({str(r.get("question_id")) for r in latest}),
                "cost_usd": round(sum(c["cost_usd"] for c in cells.values()), 4)}

    # ------------------------------------------------------------------------------------------------------------------ the index
    def build_index(self) -> Path:
        """(Re)build answers.sqlite from answers.jsonl (and lanes.jsonl). Atomic: a reader never sees a half-built file. Returns the path."""
        target = self.run_dir / INDEX_FILE
        tmp = target.with_suffix(".sqlite.tmp")
        if tmp.exists():
            tmp.unlink()
        self.run_dir.mkdir(parents=True, exist_ok=True)
        lanes = {str(e.get("trace_id")): e for e in self.lane_events() if e.get("trace_id")}      # the last event of a trace wins
        con = sqlite3.connect(str(tmp))
        try:
            con.executescript("""
                CREATE TABLE answers (
                    trace_id TEXT PRIMARY KEY, run_id TEXT, cell_id TEXT, arm TEXT, vendor TEXT, model_requested TEXT, model_returned TEXT,
                    level TEXT, question_id TEXT, repetition INTEGER, status TEXT, stop_reason TEXT, started_at TEXT, latency_s REAL,
                    cost_usd REAL, input_tokens INTEGER, output_tokens INTEGER, searches_logged INTEGER, searches_billed INTEGER,
                    n_sources INTEGER, n_citations INTEGER, answer_chars INTEGER, answer_sha256 TEXT, attempts INTEGER, n_errors INTEGER,
                    lane TEXT, lane_wall_s REAL, record_json TEXT NOT NULL);
                CREATE TABLE sources (trace_id TEXT, idx INTEGER, url TEXT, domain TEXT, doi TEXT, title TEXT, cited INTEGER);
                CREATE TABLE queries (trace_id TEXT, idx INTEGER, query TEXT);
                CREATE INDEX answers_cell ON answers (cell_id, question_id, repetition);
                CREATE INDEX answers_question ON answers (question_id);
                CREATE INDEX sources_trace ON sources (trace_id);
                CREATE INDEX queries_trace ON queries (trace_id);
            """)
            for r in self.latest():
                tid = str(r.get("trace_id"))
                usage, cost, text = r.get("usage") or {}, r.get("cost_usd") or {}, str(r.get("answer_text") or "")
                lane = lanes.get(tid) or {}
                con.execute("INSERT OR REPLACE INTO answers VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    tid, r.get("run_id"), r.get("cell_id"), r.get("arm"), r.get("vendor"), r.get("model_requested"), r.get("model_returned"),
                    r.get("level"), r.get("question_id"), int(r.get("repetition") or 1), r.get("status"), r.get("stop_reason"), r.get("started_at"),
                    float(r.get("latency_s") or 0.0), float(cost.get("total") or 0.0), _int(usage.get("input_tokens")), _int(usage.get("output_tokens")),
                    _int(r.get("search_count_logged")), r.get("search_count_billed"), len(r.get("sources") or []), len(r.get("citations") or []),
                    len(text.strip()), hashlib.sha256(text.encode("utf-8")).hexdigest(), _int(r.get("attempts")), len(r.get("errors") or []),
                    lane.get("lane"), lane.get("wall_s"), json.dumps(r, ensure_ascii=False)))
                for i, s in enumerate(r.get("sources") or []):
                    con.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?)", (tid, i, s.get("url"), s.get("domain"), s.get("doi"), s.get("title"),
                                                                              1 if s.get("cited") else 0))
                for i, q in enumerate(r.get("queries") or []):
                    con.execute("INSERT INTO queries VALUES (?,?,?)", (tid, i, q.get("query")))
            con.commit()
        finally:
            con.close()
        os.replace(tmp, target)
        return target

    def check_index(self) -> list[str]:
        """Problems between answers.jsonl and answers.sqlite (empty list = they agree)."""
        target = self.run_dir / INDEX_FILE
        if not target.is_file():
            return ["no index file: run `python3 -m benchmark.answer_store index <run folder>`"]
        problems: list[str] = []
        con = sqlite3.connect("file:%s?mode=ro" % target, uri=True)
        try:
            n_sql = con.execute("SELECT COUNT(*) FROM answers").fetchone()[0]
            ids_sql = {row[0] for row in con.execute("SELECT trace_id FROM answers")}
            ids_file = {str(r.get("trace_id")) for r in self.latest()}
            if n_sql != len(ids_file):
                problems.append("the index has %d answers, answers.jsonl has %d" % (n_sql, len(ids_file)))
            if ids_sql != ids_file:
                problems.append("the index and answers.jsonl list different trace ids (%d only in the index, %d only in the file)" % (
                    len(ids_sql - ids_file), len(ids_file - ids_sql)))
            for tid, digest in con.execute("SELECT trace_id, answer_sha256 FROM answers"):
                r = self.get(tid)
                if r is not None and hashlib.sha256(str(r.get("answer_text") or "").encode("utf-8")).hexdigest() != digest:
                    problems.append("the stored answer text of %s differs from the file" % tid[:12])
                    break
        finally:
            con.close()
        return problems


def open_index(src: PathLike) -> sqlite3.Connection:
    """A READ-ONLY connection to a run's answers.sqlite (built on demand if it is missing or older than answers.jsonl)."""
    store = AnswerStore(src)
    target = store.run_dir / INDEX_FILE
    if not target.is_file() or (store.path.is_file() and target.stat().st_mtime < store.path.stat().st_mtime):
        store.build_index()
    return sqlite3.connect("file:%s?mode=ro" % target, uri=True)


def _int(v: Any) -> Optional[int]:
    try:
        return None if v is None else int(v)
    except (TypeError, ValueError):
        return None


def _median(xs: Iterable[float]) -> Optional[float]:
    v = sorted(xs)
    if not v:
        return None
    mid = len(v) // 2
    return round(v[mid] if len(v) % 2 else (v[mid - 1] + v[mid]) / 2, 2)


# ------------------------------------------------------------------------------------------------------------------------- command line
def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("summary", "index", "query"):
        p = sub.add_parser(name)
        p.add_argument("run", help="a run folder (with answers.jsonl) or an answers.jsonl file")
        if name == "query":
            p.add_argument("sql", help="one SELECT statement; the connection is read-only")
    args = ap.parse_args(argv)
    store = AnswerStore(args.run)
    if not store.path.is_file():
        sys.stderr.write("No answers.jsonl at %s\n" % store.path)
        return 2
    if args.cmd == "summary":
        s = store.summary()
        print("%s · %d answers (%d lines) · recorded cost $%.2f" % (s["path"], s["answers"], s["lines"], s["cost_usd"]))
        for cell, c in s["cells"].items():
            print("  %-44s %3d answers  %s  $%.2f  median %ss" % (cell, c["answers"], ", ".join("%s %d" % kv for kv in sorted(c["status"].items())),
                                                                c["cost_usd"], c["latency_median_s"]))
        return 0
    if args.cmd == "index":
        path = store.build_index()
        problems = store.check_index()
        print("index %s · %s" % (path, "agrees with answers.jsonl" if not problems else "PROBLEMS: " + "; ".join(problems)))
        return 1 if problems else 0
    con = open_index(args.run)
    try:
        cur = con.execute(args.sql)
        print("\t".join(d[0] for d in cur.description or []))
        for row in cur.fetchmany(200):
            print("\t".join("" if v is None else str(v) for v in row))
    except sqlite3.Error as exc:
        sys.stderr.write("SQL error: %s\n" % exc)
        return 2
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
