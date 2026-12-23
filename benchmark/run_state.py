# Last updated: 2026-12-23 00:08 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: one free line saying how many answers a run folder already holds (for the run launchers; D111)
"""What a run folder already holds, in one line (read-only, free, no model call, no network).

    python3 -m benchmark.run_state --run-dir data/benchmark/runs/<run id>

The two-part launcher of run 1 (api cells first, local Oracle cells later, one run id) prints this line before the plan so that
whoever types the word sees which run id it is, and what is already in it. Counts only: no question text, no answer text.
A record belongs to the local Oracle cells when its cell id starts with "meatcode:" or "local:"; every other cell is an API model cell.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Optional, Sequence

LOCAL_PREFIXES = ("meatcode:", "local:")


def count_answers(run_dir: Any) -> dict[str, int]:
    """Rows of <run_dir>/answers.jsonl by group. A malformed or blank line is skipped, a missing file gives zeros."""
    out = {"rows": 0, "ok": 0, "not_ok": 0, "api_ok": 0, "local_ok": 0}
    path = Path(run_dir) / "answers.jsonl"
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        out["rows"] += 1
        if rec.get("status") == "ok":
            out["ok"] += 1
            local = str(rec.get("cell_id") or "").startswith(LOCAL_PREFIXES)
            out["local_ok" if local else "api_ok"] += 1
        else:
            out["not_ok"] += 1
    return out


def sessions_of(run_dir: Any) -> Optional[int]:
    """How many start-ups run.json recorded (None when there is no readable run.json)."""
    path = Path(run_dir) / "run.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    sessions = data.get("sessions") if isinstance(data, dict) else None
    return len(sessions) if isinstance(sessions, list) else None


def describe(run_dir: Any) -> str:
    c = count_answers(run_dir)
    if not Path(run_dir).is_dir():
        return "This run folder does not exist yet: a new run, no answers recorded."
    if c["rows"] == 0:
        return "This run folder exists and holds no answers yet."
    n = sessions_of(run_dir)
    tail = "" if n is None else "; %d start(s) recorded in run.json" % n
    return "Answers already recorded: %d ok (%d from API cells, %d from local Oracle cells), %d not ok (asked again on the next start)%s." % (
        c["ok"], c["api_ok"], c["local_ok"], c["not_ok"], tail)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run-dir", required=True)
    a = ap.parse_args(argv)
    print(describe(a.run_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
