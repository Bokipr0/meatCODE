# Last updated: 2026-12-20 11:34 UTC · Claude (Sonnet 5.5, advisory) · NEW: the one-command run (plan, preflight, answers, check, score, report, all): dry on the fakes by default, nothing live without --live --confirm-spend
"""The whole benchmark run, one command per stage or all of them.

    python3 -m benchmark.full_run plan       # what would run and what it would cost: 13 cells x 5 questions x 3 repetitions = 195 answers
    python3 -m benchmark.full_run preflight  # is everything there? (key NAMES, the Oracle, the questions, the prompt, the weights, the partial list)
    python3 -m benchmark.full_run answers    # generate the 195 answers (resumable: a second call only does what is missing or failed)
    python3 -m benchmark.full_run check      # run_check: complete, same settings, one corpus pin; exit 1 if the run is not valid
    python3 -m benchmark.full_run score      # score_run: the recipes through the judge (worker pool, spend cap, resumable)
    python3 -m benchmark.full_run report     # report.md in the run folder
    python3 -m benchmark.full_run all        # preflight, answers, check, score, report; stops before scoring if the check finds a FAIL

DRY by default: every stage runs on the fakes (a fake Oracle, fake vendors, a fake judge), costs nothing and touches no key. A LIVE run needs both
`--live --confirm-spend`. Live, the keys come from the environment, or from benchmark/private/benchmark_keys.env (read here, names and values
never printed). The defaults point at the private files of this repo (questions, the shared prompt, the weights, the manifest of the partial list).
Questions run in ONE interleaved round per repetition across all cells (D33): never family by family, so a slow hour or a model change hits every
cell alike. Nothing here writes to a server, a database or git.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from . import judge as judge_mod
from . import report as report_mod
from . import run_check, run_pilot, score_run
from .oracle_adapter import (OracleClient, OracleError, OracleCell, load_run_env, parse_env_text, preflight as oracle_preflight)
from .fakes import FakeOracleServer

REPO = Path(__file__).resolve().parent.parent
PRIVATE = REPO / "benchmark" / "private"
DEFAULT_QUESTIONS = PRIVATE / "questions" / "oracle_run1_questions_DRAFT.jsonl"
DEFAULT_SYSTEM = PRIVATE / "prompts" / "shared_prompt_DRAFT.txt"
DEFAULT_WEIGHTS = PRIVATE / "parameters" / "weights_v0.2_PROPOSED.json"
DEFAULT_MANIFEST = PRIVATE / "corpus" / "classic_partial_manifest_PRIVATE.json"
DEFAULT_KEYS = PRIVATE / "benchmark_keys.env"
STAGES = ("plan", "preflight", "answers", "check", "score", "report", "all")
# What the judge costs per answer is only an assumption until `smoke --score` has run on a real answer (it prints the real projection).
JUDGE_ASSUMED = {"calls": 23, "tokens_in": 4000, "tokens_out": 1500}


def load_keys_file(path: Path, environ: Optional[dict[str, str]] = None) -> list[str]:
    """Put the NAME=value lines of the keys file into the environment (a name already set, or an empty value, is left alone).
    Returns the NAMES that were loaded. A value is never printed, logged or returned."""
    env = os.environ if environ is None else environ
    if not Path(path).is_file():
        return []
    loaded = []
    text = "\n".join(re.sub(r"^\s*export\s+", "", line) for line in Path(path).read_text(encoding="utf-8").splitlines())    # `source`-style files may say `export NAME=...`
    for name, value in parse_env_text(text).items():
        if value and not env.get(name):
            env[name] = value
            loaded.append(name)
    return loaded


def read_questions(path: Path) -> list[dict[str, Any]]:
    rows = [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
    if not rows or any("id" not in r or "text" not in r for r in rows):
        raise ValueError("%s must hold one JSON object per line with an id and a text" % path)
    return rows


def estimates(cells: list[Any], n_questions: int, repetitions: int, judge_model: str) -> dict[str, Any]:
    """The plan's cost in dollars: answers by cell (run_pilot's assumed sizes) and the judge (assumed calls and tokens)."""
    per_cell = {c.cell: run_pilot.estimate(c) * n_questions * repetitions for c in cells}
    answers = n_questions * repetitions * len(cells)
    pin, pout, _ = judge_mod.PRICES.get(judge_model, (0.0, 0.0, 0.0))
    per_answer = JUDGE_ASSUMED["calls"] * (JUDGE_ASSUMED["tokens_in"] * pin + JUDGE_ASSUMED["tokens_out"] * pout) / 1e6
    return {"answers": answers, "by_cell_usd": {k: round(v, 2) for k, v in per_cell.items()}, "answers_usd": round(sum(per_cell.values()), 2),
            "judge_usd_per_answer_assumed": round(per_answer, 4), "judge_usd": round(per_answer * answers, 2),
            "total_usd": round(sum(per_cell.values()) + per_answer * answers, 2)}


class Setup:
    """Everything the stages share, resolved once from the arguments."""

    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.live = bool(args.live)
        self.run_id = args.run_id or datetime.now(timezone.utc).strftime("bm-run1-%Y%m%d")
        suffix = "" if self.live else "-dry"
        self.out = Path(args.out) if args.out else REPO / "data" / "benchmark" / "runs" / (self.run_id + suffix)
        self.questions_path, self.system_path = Path(args.questions), Path(args.system_file)
        self.weights_path = Path(args.weights)
        self.manifest_path = Path(args.manifest) if args.manifest else None
        self.cells = run_pilot.parse_cells(args.cells)
        self.questions = read_questions(self.questions_path)
        self.repetitions = args.repetitions
        self.judge_model = judge_mod.JudgeConfig().model

    @property
    def grid(self) -> int:
        return len(self.questions) * len(self.cells) * self.repetitions


# ------------------------------------------------------------------------------------------------------------------------- stages
def stage_plan(s: Setup) -> int:
    est = estimates(s.cells, len(s.questions), s.repetitions, s.judge_model)
    print("PLAN · run %s · %s · out %s" % (s.run_id, "LIVE" if s.live else "DRY (fakes, nothing is spent)", s.out))
    print("  %d cells x %d questions x %d repetitions = %d answers" % (len(s.cells), len(s.questions), s.repetitions, s.grid))
    print("  questions: %s" % ", ".join(str(q["id"]) for q in s.questions))
    print("  cells:")
    for c in s.cells:
        print("    %-40s about $%.2f" % (c.cell, est["by_cell_usd"][c.cell]))
    print("  answers about $%.2f · judge about $%.2f (assumed %d calls and %d tokens in / %d out per answer at the judge's price; "
          "python3 -m benchmark.smoke --score prints the real projection) · total about $%.2f" % (
              est["answers_usd"], est["judge_usd"], JUDGE_ASSUMED["calls"], JUDGE_ASSUMED["tokens_in"], JUDGE_ASSUMED["tokens_out"], est["total_usd"]))
    print("  judge model %s · judge spend cap for the score stage: $%.2f" % (s.judge_model, s.args.max_cost))
    return 0


def stage_preflight(s: Setup) -> int:
    """Everything that can be checked without spending: key names, the Oracle (version, health, graph), the inputs. Blocking only when live."""
    a = s.args
    problems: list[str] = []
    notes: list[str] = []
    print("PREFLIGHT · %s" % ("LIVE" if s.live else "DRY: the checks run, nothing is blocking (a dry run needs no keys)"))
    if s.live:
        loaded = load_keys_file(Path(a.keys_file))
        print("  keys file %s: %s" % (a.keys_file, ("%d name(s) loaded" % len(loaded)) if Path(a.keys_file).is_file() else "not found (the environment is used as it is)"))
    for name, ok in run_pilot.env_report(s.cells, langfuse=bool(a.langfuse), judge=True, oracle_env=Path(a.oracle_env)):
        print("  %-7s %s" % ("set" if ok else "MISSING", name))
        if not ok:
            problems.append("environment name not set: " + name)
    for label, path in (("questions", s.questions_path), ("shared prompt", s.system_path), ("weights", s.weights_path)):
        ok = Path(path).is_file()
        print("  %-7s %s file" % ("found" if ok else "MISSING", label))
        if not ok:
            problems.append("%s file not found: %s" % (label, path))
    oracle_cells = [c for c in s.cells if isinstance(c, OracleCell)]
    if oracle_cells:
        try:
            if s.live:
                env = load_run_env(Path(a.oracle_env))
                summary = oracle_preflight(OracleClient(env["BENCHMARK_ORACLE_URL"], env["BENCHMARK_TOKEN"]), expect_model=oracle_cells[0].model,
                                           need_graph=any(c.kind == "graph" for c in oracle_cells))
            else:
                with FakeOracleServer() as fake:
                    summary = oracle_preflight(OracleClient(fake.url, fake.token), expect_model=oracle_cells[0].model, need_graph=True)
            print("  ok      Oracle: commit %s, answers by %s, graph %s (%s papers)" % (str(summary["commit"])[:12], summary["answer_model"], summary["graph_source"], summary["graph_papers"]))
        except OracleError as exc:
            print("  FAILED  Oracle: %s" % exc)
            problems.append("the Oracle is not ready")
    if any(":classic-partial" in c.cell for c in s.cells):
        if s.manifest_path and Path(s.manifest_path).is_file():
            try:
                m = run_check.load_manifest(Path(s.manifest_path))
                good = (m["included_n"], m["excluded_n"]) == (172, 61)
                print("  %-7s partial list manifest: %d included, %d held back, hash %s…" % ("ok" if good else "WRONG", m["included_n"], m["excluded_n"], m["manifest_sha256"][:16]))
                if not good:
                    problems.append("the manifest does not list 172 papers and 61 held back")
            except (OSError, ValueError, KeyError) as exc:
                print("  FAILED  partial list manifest unreadable: %s" % type(exc).__name__)
                problems.append("the manifest cannot be read")
        else:
            notes.append("no manifest file: the run check cannot compare the pin with the manifest (the pin itself is still written and checked)")
    for n in notes:
        print("  note    " + n)
    est = estimates(s.cells, len(s.questions), s.repetitions, s.judge_model)
    print("  cost projection: answers about $%.2f + judge about $%.2f = about $%.2f for %d answers" % (est["answers_usd"], est["judge_usd"], est["total_usd"], s.grid))
    if problems:
        print("PREFLIGHT: %d problem(s)%s" % (len(problems), "" if s.live else " (not blocking in a dry run)"))
        for p in problems:
            print("  - " + p)
        return 2 if s.live else 0
    print("PREFLIGHT: ready")
    return 0


def pilot_argv(s: Setup) -> list[str]:
    a = s.args
    argv = ["--run-id", s.run_id, "--cells", a.cells, "--questions", str(s.questions_path), "--system-file", str(s.system_path), "--out", str(s.out),
            "--repetitions", str(s.repetitions), "--max-answers", str(a.max_answers if a.max_answers else s.grid), "--oracle-env", a.oracle_env]
    if not a.langfuse:
        argv.append("--no-langfuse")
    if s.live:
        argv += ["--live", "--confirm-spend"]
    return argv


def stage_answers(s: Setup) -> int:
    if s.live:
        load_keys_file(Path(s.args.keys_file))
    est = estimates(s.cells, len(s.questions), s.repetitions, s.judge_model)
    print("ANSWERS · %s · up to %d answers, about $%.2f (already recorded ones are skipped; failed or truncated ones are asked again)" % ("LIVE" if s.live else "DRY", s.grid, est["answers_usd"]))
    return run_pilot.main(pilot_argv(s))


def stage_check(s: Setup) -> int:
    a = s.args
    argv = ["--answers", str(s.out), "--questions", str(s.questions_path), "--cells", a.cells, "--repetitions", str(s.repetitions)]
    if s.manifest_path and Path(s.manifest_path).is_file():
        if s.live:
            argv += ["--manifest", str(s.manifest_path)]
        else:
            print("  note: dry run: the manifest is not compared with the pin (the fake server has a hash of its own)")
    return run_check.main(argv)


def stage_score(s: Setup) -> int:
    a = s.args
    if s.live:
        load_keys_file(Path(a.keys_file))
    argv = ["--answers", str(s.out), "--questions", str(s.questions_path), "--weights", str(s.weights_path), "--system-file", str(s.system_path),
            "--workers", str(a.workers), "--max-cost", str(a.max_cost), "--rules", a.rules]
    if s.live:
        argv += ["--live", "--confirm-spend"]
    return score_run.main(argv)


def stage_report(s: Setup) -> int:
    return report_mod.main(["--run", str(s.out)])


def stage_all(s: Setup) -> int:
    stage_plan(s)
    for name, fn in (("preflight", stage_preflight), ("answers", stage_answers), ("check", stage_check), ("score", stage_score), ("report", stage_report)):
        print("\n=== %s ===" % name)
        rc = fn(s)
        if rc != 0:
            if name == "check":
                print("\nSTOPPED before scoring: the run check found a FAIL (see above). Nothing was sent to the judge. Fix it (python3 -m benchmark.full_run answers "
                      "asks again for the missing or failed answers), then run `check`, `score` and `report`.")
            else:
                print("\nSTOPPED at %s (exit %d). Run it again after fixing what it printed: every stage resumes." % (name, rc))
            return rc
    print("\nALL STAGES DONE · run %s · report %s" % (s.run_id, s.out / "report.md"))
    return 0


# --------------------------------------------------------------------------------------------------------------------------- main
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=STAGES)
    ap.add_argument("--run-id", help="default: bm-run1-<date>")
    ap.add_argument("--out", help="run folder (default data/benchmark/runs/<run-id>, with -dry added for a dry run)")
    ap.add_argument("--questions", default=str(DEFAULT_QUESTIONS))
    ap.add_argument("--system-file", default=str(DEFAULT_SYSTEM), help="the shared prompt (D38)")
    ap.add_argument("--weights", default=str(DEFAULT_WEIGHTS))
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST) if DEFAULT_MANIFEST.is_file() else None, help="private manifest of the partial list (optional)")
    ap.add_argument("--keys-file", default=str(DEFAULT_KEYS))
    ap.add_argument("--oracle-env", default=str(run_pilot.DEFAULT_ENV_FILE), help="run file written by the Oracle launcher")
    ap.add_argument("--cells", default=run_check.DEFAULT_CELLS)
    ap.add_argument("--repetitions", type=int, default=3)
    ap.add_argument("--max-answers", type=int, default=None, help="a trial: stop the answers stage after this many (default: the whole grid)")
    ap.add_argument("--max-cost", type=float, default=score_run.DEFAULT_MAX_COST, help="USD cap on the judge spend of the score stage")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--rules", default=",".join(score_run.DEFAULT_RULES))
    ap.add_argument("--langfuse", action="store_true", help="also trace to Langfuse (off: the Langfuse project is still an open item)")
    ap.add_argument("--live", action="store_true", help="the real APIs, the real Oracle and the real judge (costs money)")
    ap.add_argument("--confirm-spend", action="store_true", help="required together with --live")
    return ap


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.live and not args.confirm_spend:
        sys.stderr.write("Refusing to run live without --confirm-spend.\n")
        return 2
    if args.confirm_spend and not args.live:
        sys.stderr.write("--confirm-spend means nothing without --live (this is a dry run, nothing is spent).\n")
    if not 1 <= args.repetitions <= run_pilot.MAX_REPETITIONS:
        sys.stderr.write("--repetitions must be 1 to %d.\n" % run_pilot.MAX_REPETITIONS)
        return 2
    try:
        setup = Setup(args)
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write("STOPPED: %s\n" % (exc if isinstance(exc, (ValueError, KeyError)) else "%s: %s" % (type(exc).__name__, exc.filename if hasattr(exc, "filename") else "")))
        return 2
    stage = {"plan": stage_plan, "preflight": stage_preflight, "answers": stage_answers, "check": stage_check, "score": stage_score, "report": stage_report, "all": stage_all}[args.stage]
    return stage(setup)

if __name__ == "__main__":
    raise SystemExit(main())
