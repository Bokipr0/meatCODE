# Last updated: 2026-12-22 21:40 UTC · Claude (Sonnet 5.5) for Lior · D106: focused scoring: named groups of parameters for a judge pass on only the parameters tied to the newest builds
"""Focused scoring (Lior, 22 Dec 2026: "we will run a specialized, focused scoring on those parameters associated with the updated D builds"). Code only.

A full score stage asks the judge about every parameter of every answer (about 45 calls an answer). After a build that changes only how the sources of an
answer are recorded or shown (D104), or only how the parameters are weighted (D105, Test 3), most of those calls tell nothing new. A FOCUSED scoring judges only
the named parameters, into its own folder, and says on every output that its index covers those parameters only.

Groups (a name stands for a list of parameter ids; ids can also be given one by one):
  sources  what an answer shows and cites of its sources: QN-S3 (relevance of the shown sources), QN-S4 (citations per retrieved source, a code recipe, D80),
           QN-S8 (source economy, from QN-S3 and the number of sources shown, D96; it pulls QN-S3 in with it), QN-S6 and QN-S7 (speed and cost, code, D96), ST-B4 (the
           [n] citation format), QN-S2a and QN-S2b (citation recall and precision: they need the text of the sources, so they report "not scorable" until a run
           gives it, D40). NOTE (checked by the session that built D104): D104, the exact-sources column, changes NO scoring parameter; it only displays the stored
           source records. The group is "the source parameters", not "what D104 changed".
  claim    the parameters Test 3 (D105) weights above 1, read from the private factors file (`--factors`): the parameters the MeatCODE claim is about.
  dbuilds  `sources` and `claim` together (the parameters that the recent builds and decisions D80, D96 and D105 are about).

Rules: a focused run has its OWN folder (default `<run>/scoring-focus`) and `folder_problem` refuses to put focused rows in a folder that holds full scores, full rows
in a folder that holds focused ones, or two different focused sets in one folder (a resume would then skip answers that were scored for other parameters). Its
results.json carries no weights hash (a focused index must never be mistaken for the run's frozen Test 2) and a `focus` block with the parameter list.

What it does NOT do: it never touches the full scoring folder, never pushes to a sheet, and never changes a recipe or a weight. The weights table is the same
file, so the index of a focused run is the same weighted mean over the parameters that were scored (the others are left out on purpose, see `results.json`).

    python3 -m benchmark.focus list [--factors <factors.json>]
    python3 -m benchmark.focus plan --params dbuilds --factors <factors.json> [--answers N] [--groups N]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Iterable, Optional, Sequence

from . import recipes, value_index

CONSISTENCY_PARAM = "ST-S6"                      # judged once per (question, cell) over its repetitions, not per answer
DEPENDS = {"QN-S8": ("QN-S3",)}                  # QN-S8 reads the QN-S3 score: asking for it alone would give N/A everywhere, so the scorer asks for both
SOURCES = ("QN-S3", "QN-S4", "QN-S8", "QN-S6", "QN-S7", "ST-B4", "QN-S2a", "QN-S2b")
GROUP_NAMES = ("sources", "claim", "dbuilds")
FOCUS_DIR = "scoring-focus"
MARK = "focus"                                     # the key a focused score row carries (the list of parameters), so a folder can never mix the two kinds


class FocusError(Exception):
    """A clear reason a focus spec cannot be used. Never holds question or answer text."""


def known() -> tuple[str, ...]:
    """Every parameter id a focused scoring can name."""
    return tuple(sorted(set(recipes.RECIPES) | set(value_index.PARAMS) | {CONSISTENCY_PARAM}))


def claim_params(factors_path: Optional[str | Path]) -> list[str]:
    """The parameters the Test 3 factors file weights above 1 (its claim group), in the file's order."""
    if not factors_path:
        raise FocusError("the group `claim` is read from the Test 3 factors file: give --factors <file>.")
    from . import test3
    try:
        fac = test3.load_factors(factors_path)
    except test3.Test3Error as exc:
        raise FocusError(str(exc)) from None
    return [p for p, f in fac["factors"].items() if float(f) > 1.0]


def resolve(spec: str, factors_path: Optional[str | Path] = None) -> list[str]:
    """A comma list of group names and parameter ids -> the parameter ids, each once, in the order given. An unknown name stops with a reason."""
    names = [s.strip() for s in str(spec or "").split(",") if s.strip()]
    if not names:
        raise FocusError("no parameter named: give group names (%s) or parameter ids." % ", ".join(GROUP_NAMES))
    out: list[str] = []
    ids = set(known())
    for name in names:
        if name == "sources":
            part: Iterable[str] = SOURCES
        elif name == "claim":
            part = claim_params(factors_path)
        elif name == "dbuilds":
            part = list(SOURCES) + claim_params(factors_path)
        elif name in ids:
            part = (name,)
        else:
            raise FocusError("%r is neither a group (%s) nor a parameter id the scorer knows." % (name, ", ".join(GROUP_NAMES)))
        for p in part:
            if p not in ids:
                raise FocusError("%r (in a group) is not a parameter the scorer knows." % p)
            if p not in out:
                out.append(p)
    for p in list(out):
        for need in DEPENDS.get(p, ()):
            if need not in out:
                out.append(need)
    return out


def split(params: Sequence[str]) -> dict[str, list[str]]:
    """The parameters sorted by how they are scored: `recipe` (per answer, through `recipes.score_answer`), `value` (code scores of value_index), `consistency`
    (ST-S6, one judge call group per question and cell)."""
    return {"recipe": [p for p in params if p in recipes.RECIPES],
            "value": [p for p in params if p in value_index.PARAMS],
            "consistency": [p for p in params if p == CONSISTENCY_PARAM]}


def judged(params: Sequence[str]) -> list[str]:
    """The recipes among `params` that call the judge (the others are code)."""
    return [p for p in split(params)["recipe"] if recipes.RECIPES[p].shape != "code"]


def calls_per_answer(params: Sequence[str]) -> int:
    """Judge calls an answer needs at most: one per pass (THREE, D51) for each judged recipe. A recipe with nothing to judge (no source shown) makes none."""
    return len(judged(params)) * len(recipes.ORDERS)


def plan(params: Sequence[str], answers: int, groups: int = 0, full_calls: int = 45) -> dict[str, object]:
    """Numbers for a plan line (no price: the judge's price lives in judge.py and the plan of full_run): calls of the focused scoring against a full pass."""
    per = calls_per_answer(params)
    cons = len(recipes.ORDERS) * groups if CONSISTENCY_PARAM in params else 0
    total = per * answers + cons
    full = full_calls * answers
    return {"params": list(params), "judged_recipes": judged(params), "code_recipes": [p for p in split(params)["recipe"] if p not in judged(params)],
            "value_params": split(params)["value"], "consistency": CONSISTENCY_PARAM in params, "calls_per_answer": per, "answers": answers,
            "consistency_calls": cons, "calls": total, "full_pass_calls": full, "share_of_full_pass": round(total / full, 3) if full else None}


def setup_block(params: Sequence[str]) -> dict[str, object]:
    """What a focused run records about itself (names and short hashes only)."""
    import hashlib
    here = Path(__file__).resolve()
    return {"params": list(params), "params_sha256_12": hashlib.sha256("\n".join(sorted(params)).encode("utf-8")).hexdigest()[:12],
            "code_sha256_12": hashlib.sha256(here.read_bytes()).hexdigest()[:12], "decision": "D106",
            "note": "focused scoring: the index covers only these parameters; not Test 1 or Test 2 of the run; no weights hash is recorded"}


def folder_problem(out_dir: str | Path, params: Optional[Sequence[str]]) -> str:
    """"" when `out_dir` can take this scoring, else the reason in words. `params` None: a full scoring."""
    from . import answer_store
    rows = answer_store.read_jsonl(Path(out_dir) / "scores.jsonl")
    if not rows:
        return ""
    marks = [r.get(MARK) for r in rows]
    if params is None:
        return ("%s holds a FOCUSED scoring: a full scoring needs its own folder (default <run>/scoring)." % out_dir) if any(m is not None for m in marks) else ""
    if any(m is None for m in marks):
        return "%s holds full scores: a focused scoring needs its own folder (default <run>/%s)." % (out_dir, FOCUS_DIR)
    have = {tuple(sorted(m)) for m in marks}
    if have != {tuple(sorted(params))}:
        return "%s already holds a focused scoring of other parameters (%s): use another --out." % (out_dir, "; ".join(", ".join(h) for h in sorted(have)))
    return ""


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Focused scoring: groups of parameters for a judge pass on only the parameters tied to the newest builds (free).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    l = sub.add_parser("list", help="print the groups and what each one holds")
    l.add_argument("--factors")
    p = sub.add_parser("plan", help="how many judge calls a focused scoring needs, against a full pass")
    p.add_argument("--params", required=True)
    p.add_argument("--factors")
    p.add_argument("--answers", type=int, default=1)
    p.add_argument("--groups", type=int, default=0, help="the number of (question, cell) groups, for ST-S6")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "list":
            for g in GROUP_NAMES:
                try:
                    ps = resolve(g, a.factors)
                    print("%-8s %s" % (g, ", ".join(ps)))
                except FocusError as exc:
                    print("%-8s (%s)" % (g, exc))
            return 0
        ps = resolve(a.params, a.factors)
        d = plan(ps, a.answers, a.groups)
        print("focused scoring on %d parameter(s): %s" % (len(ps), ", ".join(ps)))
        print("  judged: %s ; code, no judge call: %s ; value (code): %s ; ST-S6 group call: %s" % (
            ", ".join(d["judged_recipes"]) or "none", ", ".join(d["code_recipes"]) or "none", ", ".join(d["value_params"]) or "none", "yes" if d["consistency"] else "no"))
        print("  at most %d judge call(s) an answer x %d answer(s)%s = %d call(s), %s of a full pass (%d)" % (
            d["calls_per_answer"], d["answers"], (" + %d for ST-S6" % d["consistency_calls"]) if d["consistency"] else "", d["calls"],
            "%.0f%%" % (100 * d["share_of_full_pass"]) if d["share_of_full_pass"] is not None else "-", d["full_pass_calls"]))
        return 0
    except FocusError as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
