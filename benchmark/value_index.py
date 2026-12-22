# Last updated: 2026-12-22 13:45 UTC · Claude (Fable 5.2) for Lior · D96 second dialog: shares and list cap DECIDED, QN-S8 also in the quality index at weight 1 (weights table) · earlier 2026-12-22 13:10 UTC · NEW (D96): cost, speed and source economy scored 0-100 by code, and the value index beside the quality index
"""Cost, speed and source economy as scores, and the VALUE INDEX (D96, Lior, 22 Dec 2026). Code only: no model, no network, no key, no cost.

Decided by Lior: cost (QN-S7) and speed (QN-S6) get a 0 to 100 score with fixed thresholds, a new parameter QN-S8 (source economy) is scored, and
all three feed a SECOND headline number, the value index. Cost and speed carry weight 0 in the weights table, so they move no quality number.
QN-S8 is ALSO in the quality index at weight 1 (Lior's second dialog answer, 22 Dec): the weights table says so, not this file. It reads the
QN-S3 verdicts, so source relevance counts twice there, and QN-S8 counts both inside the quality part and as its own share of the value index.

The three scores (one per answer, from the answer record and the QN-S3 score; no judge call of their own):

  * QN-S7 cost     recipe E on a log scale: 100 at COST_GOOD_USD or less, 0 at COST_BAD_USD or more.
                   score = 100 x (ln bad - ln x) / (ln bad - ln good), clipped. x = the answer's total cost in USD as the record holds it
                   (tokens and search fees; the judge's cost, hosting and the corpus work are not in it). No cost in the record: N/A.
  * QN-S6 speed    recipe E, linear: 100 at SPEED_GOOD_S seconds or less, 0 at SPEED_BAD_S or more. x = seconds from sending the question to
                   the full answer. No time in the record: N/A. Cells run in lanes at the same time, so the seconds are not stand-alone.
  * QN-S8 economy  QN-S3 (the share of the shown sources that are relevant, 0 to 100) x min(1, LIST_CAP / sources shown). A list of
                   LIST_CAP sources or fewer keeps its QN-S3 score; a longer list loses in proportion to its length. No source shown or no
                   QN-S3 score: N/A (QN-S3 already scores an empty list).

The value index of a cell = SHARES["quality"] x its quality index (Test 2) + the shares of the three parameter means of the cell. A part that
has no value (N/A in every answer) is left out and the other shares are renormalised; the block names the missing parts.

The thresholds, the list cap and the shares were set on 22 Dec 2026, BEFORE run 1 and AFTER the smoke tests' cost and time figures had been seen.
The report says so. They are frozen with the weights; changing them later changes every earlier value index.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Optional

COST_GOOD_USD, COST_BAD_USD = 0.01, 1.00       # DECIDED (Lior, 22 Dec): "wide, user-based"
SPEED_GOOD_S, SPEED_BAD_S = 10.0, 120.0        # DECIDED (Lior, 22 Dec)
LIST_CAP = 10                                  # DECIDED (Lior, 22 Dec): the longest source list that carries no penalty
SHARES = {"quality": 0.70, "QN-S7": 0.10, "QN-S6": 0.10, "QN-S8": 0.10}     # DECIDED (Lior, 22 Dec): the parts of the value index
PARAMS = ("QN-S6", "QN-S7", "QN-S8")
NAMES = {"QN-S6": "Speed (time to the full answer)", "QN-S7": "Cost (dollars per answer)", "QN-S8": "Source economy"}
DISCLOSURE = ("The value index is a second headline number beside the quality index. Its thresholds (cost: %g USD = 100, %g USD = 0, log scale; "
              "time to the full answer: %g s = 100, %g s = 0), its list cap (%d sources) and its shares (quality %d%%, cost %d%%, speed %d%%, source economy %d%%) "
              "were set before run 1 and after the smoke tests' cost and time figures had been seen. Cost is the marginal model and search cost of one answer: "
              "hosting and the corpus work are not in it. Source economy (QN-S8) reads the same verdicts as QN-S3 and favours short source lists by design; where the weights table "
              "gives it a weight (D96: 1), it also counts inside the quality index, so it enters the value index twice." % (
                  COST_GOOD_USD, COST_BAD_USD, SPEED_GOOD_S, SPEED_BAD_S, LIST_CAP, round(100 * SHARES["quality"]), round(100 * SHARES["QN-S7"]),
                  round(100 * SHARES["QN-S6"]), round(100 * SHARES["QN-S8"])))


def _number(v: Any) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) else None


def _clip(v: float) -> float:
    return round(max(0.0, min(100.0, v)), 3)


def cost_score(usd: Any) -> Optional[float]:
    x = _number(usd)
    if x is None or x <= 0:
        return None
    return _clip(100.0 * (math.log(COST_BAD_USD) - math.log(x)) / (math.log(COST_BAD_USD) - math.log(COST_GOOD_USD)))


def speed_score(seconds: Any) -> Optional[float]:
    x = _number(seconds)
    if x is None or x <= 0:
        return None
    return _clip(100.0 * (SPEED_BAD_S - x) / (SPEED_BAD_S - SPEED_GOOD_S))


def economy_score(relevance: Any, shown: Any) -> Optional[float]:
    r, n = _number(relevance), _number(shown)
    if r is None or n is None or n <= 0:
        return None
    return _clip(r * min(1.0, LIST_CAP / n))


def answer_scores(rec: Mapping[str, Any], relevance: Any, shown: int) -> tuple[dict[str, Optional[float]], dict[str, str]]:
    """-> ({parameter: 0-100 or None}, {parameter: a one-line note}) for one answer. `rec` is the answer record's row (latency_s, cost_usd.total),
    `relevance` the answer's QN-S3 score, `shown` the number of sources shown with it. A None is N/A, never 0."""
    seconds, usd = _number(rec.get("latency_s")), _number((rec.get("cost_usd") or {}).get("total"))
    scores = {"QN-S6": speed_score(seconds), "QN-S7": cost_score(usd), "QN-S8": economy_score(relevance, shown)}
    notes = {"QN-S6": "code: %.1f s to the full answer (%g s = 100, %g s = 0)" % (seconds, SPEED_GOOD_S, SPEED_BAD_S) if scores["QN-S6"] is not None
             else "code: no time in the answer record",
             "QN-S7": "code: %.4f USD for this answer (%g USD = 100, %g USD = 0, log scale)" % (usd, COST_GOOD_USD, COST_BAD_USD) if scores["QN-S7"] is not None
             else "code: no cost in the answer record",
             "QN-S8": "code: QN-S3 %.1f x min(1, %d / %d sources shown)" % (float(relevance), LIST_CAP, shown) if scores["QN-S8"] is not None
             else "code: no source shown or no QN-S3 score"}
    return scores, notes


def cell_value(quality: Any, means: Mapping[str, Any]) -> dict[str, Any]:
    """One cell's value index from its quality index and its parameter means. A missing part is left out and the rest renormalised."""
    parts = {"quality": _number(quality), **{p: _number(means.get(p)) for p in PARAMS}}
    have = {k: v for k, v in parts.items() if v is not None}
    weight = sum(SHARES[k] for k in have)
    index = round(sum(SHARES[k] * v for k, v in have.items()) / weight, 3) if "quality" in have and weight > 0 else None
    return {"index": index, "parts": {k: (None if v is None else round(v, 3)) for k, v in parts.items()}, "missing": sorted(k for k, v in parts.items() if v is None)}


def summarise(summary: Mapping[str, Any]) -> dict[str, Any]:
    """The value-index block of a run, from the result of `scoring.summarise`. Calibration cells get a value and no rank, as in the quality index."""
    cells = {}
    for cell, c in (summary.get("cells") or {}).items():
        params = c.get("parameters") or {}
        block = cell_value((c.get("test2") or {}).get("index"), {p: (params.get(p) or {}).get("mean") for p in PARAMS})
        if c.get("calibration"):
            block["calibration"] = True
        cells[cell] = block
    ordered = sorted((c for c, b in cells.items() if b["index"] is not None and not b.get("calibration")), key=lambda c: -cells[c]["index"])
    return {"cells": cells, "ranks": {c: i + 1 for i, c in enumerate(ordered)}, "shares": dict(SHARES), "quality_index_used": "Test 2",
            "thresholds": {"cost_usd": {"100": COST_GOOD_USD, "0": COST_BAD_USD, "scale": "log"}, "seconds": {"100": SPEED_GOOD_S, "0": SPEED_BAD_S, "scale": "linear"},
                           "list_cap": LIST_CAP}, "disclosure": DISCLOSURE}
