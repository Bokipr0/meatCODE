# Last updated: 2026-12-21 18:40 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D82): calibration cells: the one place that says which cells are shown beside the ranked cells and never ranked, and the gap table
"""D82 (Lior, 21 Dec 2026): a CALIBRATION CELL answers like any other cell (same shared prompt, record and trace) but is shown BESIDE the ranked cells and is never ranked.
The first one is the judge model itself (DeepSeek V4.1 Flash 1214 through DeepInfra, reasoning on, no search): the judge also answers, and the same judge scores its answers,
so its scores include self-judging. It is not in the win views, the intervals compared against the leader, the Test 1 / Test 2 tables or the rank changes; the report gives it its own section with
its index, its self-judged scores and, per parameter, the gap against the ranked cells.

THE ONE PLACE: `CALIBRATION_CELLS` below holds the cell ids (the `cell_id` of an answer record). Everything reads it from here: the grid and plan (`run_pilot`, `full_run`), the scorer
(`score_run` -> `scoring.summarise(calibration=...)`), the report, and the sheet. An answer record may also say `settings.calibration: true` (the adapter writes it), so a stored run describes
itself even if this set changes later; `calibration_set` takes both.

No model, no network, no key, no cost.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping, Optional

CALIBRATION_CELLS: frozenset[str] = frozenset()          # cell ids; the DeepSeek answerer's id is added here with its adapter (D82)

CALIBRATION_NOTE = "the judge also answered as a calibration cell; its own scores include self-judging"
RUN_NOTE = "run 1 stays 12 cells / 180 answers; the calibration cell is reported separately and is never ranked"
POOL_PARAMETERS = ("QN-S1", "QN-B5")                     # these two read a pool of key points built from the answers of ONE run: not like for like across two runs
LABEL_SUFFIX = " [calibration]"


def is_calibration(cell_id: Any) -> bool:
    return str(cell_id) in CALIBRATION_CELLS


def calibration_set(cell_ids: Iterable[Any], records: Iterable[Mapping[str, Any]] = ()) -> frozenset[str]:
    """The calibration cells among `cell_ids`: the ids in CALIBRATION_CELLS, plus any cell whose answer record says `settings.calibration: true`."""
    ids = {str(c) for c in cell_ids}
    out = {c for c in ids if c in CALIBRATION_CELLS}
    for r in records:
        if (r.get("settings") or {}).get("calibration") is True and str(r.get("cell_id") or r.get("cell") or "") in ids:
            out.add(str(r.get("cell_id") or r.get("cell")))
    return frozenset(out)


def split_cells(cell_ids: Iterable[Any]) -> tuple[list[str], list[str]]:
    """(ranked cells, calibration cells), each in the order given."""
    ranked, calib = [], []
    for c in cell_ids:
        (calib if is_calibration(c) else ranked).append(str(c))
    return ranked, calib


def _mean(values: list[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _r(v: Optional[float]) -> Optional[float]:
    return None if v is None else round(v, 3)


def gap_table(cal: Mapping[str, Any], others: Mapping[str, Any]) -> dict[str, Any]:
    """One calibration cell of a results summary (`cal`: its entry in summary["cells"]) against the other cells (`others`: {cell: entry}, ranked cells only):
    its index (Test 1, Test 2) and, per parameter, its mean, the mean of the other cells' means, and the gap. Cells with no mean for a parameter are left out of
    that parameter's average (`others_n` says how many were averaged). Numbers only."""
    out: dict[str, Any] = {"others_n": len(others), "index": {}, "parameters": {}}
    for test in ("test1", "test2"):
        mine = (cal.get(test) or {}).get("index")
        theirs = [v for v in ((e.get(test) or {}).get("index") for e in others.values()) if v is not None]
        avg = _mean(theirs)
        out["index"][test] = {"cell": _r(mine), "others_mean": _r(avg), "gap": _r(mine - avg) if mine is not None and avg is not None else None, "others_n": len(theirs)}
    for pid in sorted({p for e in [cal, *others.values()] for p in (e.get("parameters") or {})}):
        mine = ((cal.get("parameters") or {}).get(pid) or {}).get("mean")
        theirs = [v for v in ((((e.get("parameters") or {}).get(pid) or {}).get("mean")) for e in others.values()) if v is not None]
        avg = _mean(theirs)
        out["parameters"][pid] = {"cell": _r(mine), "others_mean": _r(avg), "gap": _r(mine - avg) if mine is not None and avg is not None else None, "others_n": len(theirs)}
    return out


def gaps_in_run(summary: Mapping[str, Any]) -> dict[str, Any]:
    """Per calibration cell of one results summary: the gap table against the RANKED cells of the same run. {} when the run has none."""
    cells = summary.get("cells") or {}
    cal = [c for c in (summary.get("calibration_cells") or []) if c in cells]
    others = {c: e for c, e in cells.items() if c not in set(summary.get("calibration_cells") or [])}
    return {c: gap_table(cells[c], others) for c in cal}


def gaps_against(summary: Mapping[str, Any], other_summary: Mapping[str, Any]) -> dict[str, Any]:
    """Per calibration cell of `summary` (for example a calibration run on its own): the gap table against the ranked cells of ANOTHER run's summary (for example
    run 1). Same shape as gaps_in_run; the caller says which run it is (the report does). The two runs have their own pools of key points (QN-S1, QN-B5)."""
    cells = summary.get("cells") or {}
    cal = [c for c in (summary.get("calibration_cells") or []) if c in cells]
    skip = set(other_summary.get("calibration_cells") or [])
    others = {c: e for c, e in (other_summary.get("cells") or {}).items() if c not in skip}
    return {c: gap_table(cells[c], others) for c in cal}
