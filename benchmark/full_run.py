# Last updated: 2026-12-28 13:53 UTC · Claude (Opus 5.6) for Lior · D112: the report stage writes sensitivity.json first (the ranking without each parameter) · earlier 2026-12-28 11:53 UTC · Claude (Opus 5.6) for Lior · D113: run 1 has 5 questions (195 answers) · earlier 2026-12-22 23:47 UTC · Claude (Sonnet 5.5, advisory) · D108: the plan says QN-B5 and ST-S5 are left out by design · earlier 2026-12-22 23:37 UTC · Claude (Fable 5.2) for Lior · D107 follow-up: the plan says a judge call the host never answers is asked once more at the stage end · earlier 2026-12-22 23:22 UTC · Claude (Sonnet 5.5, advisory) · D107: the plan's worker line prints the ladder, its rule and the time at 32 and at 16 workers (no more 'drop to 16 at the first HTTP 429') · earlier 2026-12-22 23:01 UTC · Claude (Sonnet 5.5, advisory 2) · the plan's judge time reads the newest scored LIVE run's real call time (latest_run_judge_timing; the mock: 55 s a call, 1.9 x the formula) before the smoke test's 19 s · earlier 2026-12-22 23:00 UTC · Claude (Sonnet 5.5, advisory 2) · D105/mock: the plan's judge call time is the mock's measured mean (55 s, was 43 s from 22 smoke calls) and the plan line says the mock took 1.9 x the formula · earlier 2026-12-22 22:55 UTC · Claude (Sonnet 5.5, advisory) · D105: the score stage computes Test 3 (the evidence profile, offline, free) from the same verdicts before the sheet push; --test3-factors, --test3-expect-sha256 (no default: the hash is frozen only after the mock); a plan line · earlier 2026-12-22 21:27 UTC · Claude (Sonnet 5.5, advisory) · D105 (edit written 2026-12-22 21:18 UTC): the plan line about the separate scores sheet names the results tabs from sheet_sync.results_tabs_words() (parameters, cells, models and test3) · earlier 2026-12-22 16:29 UTC · Claude (Sonnet 5.5, advisory) · D103: the plan names a separate judge sheet and the preflight checks it (check_judge_sheet) beside the scores sheet · earlier 2026-12-22 16:10 UTC · Claude (Sonnet 5.5, advisory) · D101: the prompt rules follow the text of the shared prompt (Setup.rules, a plan line, --rules only when given) · earlier 2026-12-21 23:44 UTC · Claude (Sonnet 5.5, advisory 2) · docstring: 13 cells / 273 answers (D94) · earlier 2026-12-21 22:45 UTC · Claude (Sonnet 5.5, advisory 2) · references estimate per question; docstring says 7 questions / 252 answers · earlier 2026-12-21 22:08 UTC · Claude (Sonnet 5.5, advisory 2) · D86 plan line: only the parameters and cells tabs go to the results sheet · earlier 2026-12-21 21:17 UTC · Claude (Sonnet 5.5, advisory 2) · D82 plan grid line counts a calibration cell apart, run 1's plan says it stays 12 cells / 180 answers · earlier 2026-12-21 18:24 UTC · Claude (Sonnet 5.5, advisory 2) · D81 the plan reads the sheet ids from the keys file (a copy) and names a SEPARATE scores sheet (the word only); the preflight checks it · earlier 2026-12-21 18:17 UTC · Claude (Sonnet 5.5, advisory 2) · D73 frozen keyword terms in the plan (cost 0, selection counts, rc 1 on a bad manifest) and in the preflight · earlier 2026-12-21 13:52 UTC · Claude (Sonnet 5.5, advisory 2) · D68 condenser cost counted once per question in the plan and the total · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · D60 default 12 cells; D61 provenance proof in preflight and after the answers; plan merges the newest smoke runs per cell (costs, latencies, Google queries), only the plan's own cells · earlier 2026-12-21 08:25 UTC · Claude (Sonnet 5.5, advisory 2) · D57: judge default 32 workers with the 16 fall-back, per-question worst case, auto picks the newest smoke report with cells and the newest host check · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: worst-case re-ask line, 32-worker lines in plan and preflight · earlier 2026-12-20 21:03 UTC · Claude (Sonnet 5.5, advisory 2) · D55: a cut-off smoke answer counts as a lower bound for cost, time and Google queries; --latency-from takes the smoke run's folder · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: three-pass plan lines, judge-compare stage, Google quota line, host line in preflight · earlier 2026-12-20 16:39 UTC · Claude (Sonnet 5.5, advisory 2) · D50: judge workers 16, judge seconds per call 43 (measured), the plan's cost line from the models smoke run · earlier 2026-12-20 15:40 UTC · Claude (Sonnet 5.5, advisory 2) · D47(b): the score stage fills the sheet's scores tab when scoring ends (never changes the stage's result) · earlier 2026-12-20 15:11 UTC · Claude (Sonnet 5.5, advisory 2) · --sheet passed on, plan line and preflight check for the live sheet; Langfuse on by default with --no-langfuse (D46) · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · lanes, per-lane connect checks in preflight, time projection in plan, answers cap, --latency-from, 12 judge workers (D44) · earlier 2026-12-20 13:36 UTC · Claude (Sonnet 5.5, advisory) · stages references, pool, probes; --no-references, --must-not-include, --with-probes; score gets --references-dir; cost estimate with the reference calls · earlier 2026-12-20 11:34 UTC · Claude (Sonnet 5.5, advisory) · NEW: the one-command run (plan, preflight, answers, check, score, report, all): dry on the fakes by default, nothing live without --live --confirm-spend
"""The whole benchmark run, one command per stage or all of them.

    python3 -m benchmark.full_run plan       # what would run and what it would cost: 13 cells x 5 questions x 3 repetitions = 195 answers (D60; D113: 5 questions since 28 Dec, 7 before; D94: the improved local graph cell is the 13th)
    python3 -m benchmark.full_run preflight  # is everything there? (key NAMES, the Oracle, the questions, the prompt, the weights, the partial list)
    python3 -m benchmark.full_run references # before the answers: frozen question parts and persona flags (judge, a few cents)
    python3 -m benchmark.full_run answers    # generate the answers: 195 for run 1 (resumable: a second call only does what is missing or failed)
    python3 -m benchmark.full_run check      # run_check: complete, same settings, one corpus pin; exit 1 if the run is not valid
    python3 -m benchmark.full_run pool       # after the check: the pooled key points (QN-S1, QN-B5), built blind and frozen (judge, a few cents)
    python3 -m benchmark.full_run score      # score_run: the recipes through the judge (worker pool, spend cap, resumable), with the frozen references; then Test 3 (D105, offline, free)
    python3 -m benchmark.full_run probes     # optional: judge probes (planted defects, padding, order), numbers only
    python3 -m benchmark.full_run judge-compare --out <smoke run folder>   # D53: the probes with two judge models on the SAME stored answers, one table (+ a sheet tab)
    python3 -m benchmark.full_run report     # report.md in the run folder
    python3 -m benchmark.full_run all        # preflight, references, answers, check, pool, score, report (+ probes with --with-probes); stops before the judge if the check finds a FAIL

DRY by default: every stage runs on the fakes (a fake Oracle, fake vendors, a fake judge), costs nothing and touches no key. A LIVE run needs both
`--live --confirm-spend`. Live, the keys come from the environment, or from benchmark/private/benchmark_keys.env (read here, names and values
never printed). The defaults point at the private files of this repo (questions, the shared prompt, the weights, the manifest of the partial list).
Questions run in ONE interleaved round per repetition across all cells (D33): never family by family, so a slow hour or a model change hits every
cell alike. The answers stage runs in LANES (D44, `--lanes auto`, the default): one sequential lane per provider and model, all lanes at the same time, so
the answers fit the 2-hour limit (`plan` projects the time); `--lanes 1` asks them one after another. Nothing here writes to a server, a database or git.
"""
from __future__ import annotations

import argparse
import contextlib
import glob
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from . import judge as judge_mod
from . import condenser as condenser_mod
from . import report as report_mod
from . import calibration as calibration_mod, connect as connect_mod, lanes as lanes_mod, model_note, probes as probes_mod, references as refs_mod, run_check, run_pilot, score_run, scoring, sensitivity, sheet_sync, test3 as test3_mod
from .oracle_adapter import (OracleClient, OracleError, OracleCell, load_run_env, parse_env_text, preflight as oracle_preflight)
from .fakes import FakeOracleServer

REPO = Path(__file__).resolve().parent.parent
PRIVATE = REPO / "benchmark" / "private"
DEFAULT_QUESTIONS = PRIVATE / "questions" / "oracle_run1_questions_DRAFT.jsonl"
DEFAULT_SYSTEM = PRIVATE / "prompts" / "shared_prompt_DRAFT.txt"
DEFAULT_WEIGHTS = PRIVATE / "parameters" / "weights_v0.2_PROPOSED.json"
DEFAULT_TEST3_FACTORS = PRIVATE / "parameters" / "test3_factors_v0.1.json"      # D105: the Test 3 factors (confirmed by Lior 22 Dec); its hash is frozen only after the mock rehearsal
DEFAULT_MANIFEST = PRIVATE / "corpus" / "classic_partial_manifest_PRIVATE.json"
DEFAULT_KEYS = PRIVATE / "benchmark_keys.env"
DEFAULT_MUST_NOT = PRIVATE / "questions" / "trap_must_not_include_DRAFT.json"
STAGES = ("plan", "preflight", "references", "answers", "check", "pool", "score", "probes", "judge-compare", "report", "all")
DEFAULT_COMPARE_MODELS = "deepseek-ai/DeepSeek-V4.1-Flash-1214,deepseek-ai/DeepSeek-V4-Pro-0813"      # D51 item 8: the pinned Flash checkpoint and Pro
REFERENCES_ASSUMED_CALLS_PER_QUESTION = 22       # the references' own judge calls per question: question lists, persona flags and the pooled key points (110 calls for the 5 questions of D33, the traps skipped): an assumption
# What the judge costs per answer is only an assumption until `smoke --score` has run on a real answer (it prints the real projection).
JUDGE_ASSUMED = {"calls": 34, "tokens_in": 4000, "tokens_out": 1500}      # per answer, the keyless core, THREE passes (D51); the dry run on the real files made 22.7 calls a answer with two, 34.05 with three
JUDGE_ASSUMED_CALL_S = 55.0               # seconds one judge call takes (reasoning on): the MEAN of the 1,293 real calls of the mock rehearsal bm-mock1-20261222 (22 Dec: median 28 s, p90 120 s, p95 221 s, max 892 s; the smoke run's 22 calls had said 43 s); used for the plan's judge-time line only
DEFAULT_JUDGE_WORKERS = 32                # D57 (Lior): 32 answers at once; D107: stepping down 32 -> 24 -> 16 on a burst of HTTP 429 and back up when quiet (score_run takes 1 to 32); a call takes about 55 s, so 4 would need days
FALLBACK_WORKERS = score_run.FALLBACK_WORKERS      # the lowest level the pool steps down to on a burst of HTTP 429 (D107, score_run.pool_run)
PROBE_MAX_WORKERS = 16                    # probes.py keeps its own maximum of 16: the planted-defect probes are small, and a 429 there is not worth a second pool
JUDGE_REFERENCE_CALLS_EXTRA = 11          # per answer, when the reference recipes run too (QN-S1, QN-B5, QL-B5, ST-S5, QL-B1, QL-B4, QN-B3), three passes: 45 calls in total (D51: 195 x 45 = 8,775 for 13 cells; D60: 180 x 45 = 8,100 for run 1's 12 cells)
CONDENSER_ASSUMED_USD_PER_QUESTION = 0.01   # D68: the keyword condenser is ONE cheap call per question (cached, shared by the repetitions and both classic cells); the real price is about 0.0001 USD a call, so this is a ceiling (BM: about 0.05 USD in all)
GOOGLE_DAILY_QUOTA = 1500                 # Grounding with Google Search: the default limit per project and day, per Google's pricing page (advisory, 20 Dec, D52); the console shows the real one
GOOGLE_FREE_MONTHLY = 5000                # free search requests a month, shared by Gemini 3 and newer; then 14 USD per 1,000 (the same page; scope per project or billing account not stated)


# D61 (Lior, 21 Dec): the read-only proof that the MeatCODE cells' answers come from the Render dev service's code, the Neon dev corpus and the hosted graph
# (tools/provenance_check.py; it prints no secret and changes nothing). It runs in a live preflight (start) and again right after the answers stage (end: a Render
# redeploy during the run would change the live commit); run_check lists both verdicts. Only a FAIL blocks; "could not run" is a warning that is said.
PROVENANCE_TOOL = Path(__file__).resolve().parent / "tools" / "provenance_check.py"
PROVENANCE_FILES = {"start": "oracle_provenance.json", "end": "oracle_provenance_end.json"}
PROVENANCE_TIMEOUT_S = 240


def provenance_call(out_file: Path) -> tuple[int, str]:
    """-> (exit code, the lines the tool printed). The one place that starts the tool (tests replace it). Exit 0 = no FAIL, 1 = a FAIL, 2 = it could not run."""
    if not PROVENANCE_TOOL.is_file():
        return 2, "tools/provenance_check.py was not found next to the runner"
    try:
        r = subprocess.run([sys.executable, "-B", str(PROVENANCE_TOOL), "--out", str(out_file)], capture_output=True, text=True, timeout=PROVENANCE_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 2, "the provenance check could not run (%s)" % type(exc).__name__
    return r.returncode, (r.stdout or "").strip()


def run_provenance(s: "Setup", when: str) -> tuple[str, str]:
    """-> (level, text); level is pass, warn or FAIL. 'Could not run' (exit 2) and an unreadable result are warn: the run goes on and says so."""
    s.out.mkdir(parents=True, exist_ok=True)
    out_file = s.out / PROVENANCE_FILES[when]
    rc, text = provenance_call(out_file)
    if rc == 1:
        return "FAIL", text
    if rc != 0:
        return "warn", text or "the provenance check could not run"
    try:
        verdict = str(json.loads(out_file.read_text(encoding="utf-8")).get("verdict"))
    except (OSError, ValueError, AttributeError):
        return "warn", (text + "\n" if text else "") + "the proof's result file could not be read"
    return ("pass" if verdict == "pass" else "warn"), text


def say_provenance(level: str, text: str, label: str) -> None:
    print("  %-7s MeatCODE cells' provenance (%s), read-only against Render dev and the Neon dev branch" % ("ok" if level == "pass" else level, label))
    for line in text.splitlines():
        print("          " + line)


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


def judge_calls_per_answer(references: bool) -> int:
    return JUDGE_ASSUMED["calls"] + (JUDGE_REFERENCE_CALLS_EXTRA if references else 0)


def has_classic(cells: Iterable[Any]) -> bool:
    return any(isinstance(c, OracleCell) and ":classic-" in c.cell for c in cells)


def calibration_ids_of(cells: Iterable[Any]) -> list[str]:
    return [c.cell for c in cells if calibration_mod.is_calibration(c.cell)]


def grid_lines(cells: list[Any], n_questions: int, repetitions: int, grid: int) -> list[str]:
    """The plan's grid line, and (D82) the note that a calibration cell is not a ranked cell. Without a calibration cell the wording is the one of run 1's plan."""
    cal = calibration_ids_of(cells)
    ranked = len(cells) - len(cal)
    if not cal:
        return ["  %d cells x %d questions x %d repetitions = %d answers" % (len(cells), n_questions, repetitions, grid)]
    return ["  %d cells (%d ranked + %d calibration, not ranked) x %d questions x %d repetitions = %d answers" % (len(cells), ranked, len(cal), n_questions, repetitions, grid),
            "  calibration cell%s: %s. The judge model answers too and the same judge scores its answers (self-judging); it is reported in its own section and never ranked; %s." % (
                "" if len(cal) == 1 else "s", ", ".join(cal), calibration_mod.RUN_NOTE)]


def frozen_terms(out: Path) -> tuple[Optional[dict[str, Any]], str]:
    """D73: the keyword terms frozen into a run folder (condenser freeze), or (None, "") when the folder holds none, or (None, problem) when the manifest is bad
    (a frozen run never falls back to a model call, so a bad manifest stops the run: say it in the plan and the preflight)."""
    try:
        return condenser_mod.frozen_manifest(out), ""
    except condenser_mod.CondenserError as exc:
        return None, str(exc)


def frozen_lines(manifest: dict[str, Any]) -> list[str]:
    """The plain-words statement of frozen terms and the selection history as COUNTS ONLY (rows on the full and the partial classic cell per question per step)."""
    lines = ["keyword terms for the classic MeatCODE cells: FROZEN from %s: %s. No model call, condenser cost 0." % (manifest.get("frozen_from"), manifest.get("selection") or "")]
    hist = manifest.get("selection_history") or {}
    for st in hist.get("steps") or []:
        rows = st.get("rows") or {}
        lines.append("  selection history, %s (gate %s; rows full/partial): %s" % (st.get("step"), hist.get("gate", "?"), ", ".join("%s %s/%s" % (q, v[0], v[1]) for q, v in rows.items())))
    return lines


def estimates(cells: list[Any], n_questions: int, repetitions: int, judge_model: str, references: bool = False,
              measured: Optional["Measured"] = None, condenser_frozen: bool = False) -> dict[str, Any]:
    """The plan's cost in dollars: answers by cell and the judge. A cell the smoke test PRICED (`measured`, D50: one real answer each) is
    counted at that real cost; every other cell (the three MeatCODE cells, and any model cell whose smoke answer failed or cost nothing, such as the OpenAI
    cells while the account had no credits) at run_pilot's assumed sizes, and the plan says which. The judge: the real cost per call of the smoke test's
    scored answer when there is one, else the assumed calls and tokens. `references`: the reference recipes and the building of the references are part
    of the run (more calls per answer, plus the references' own calls)."""
    m = measured or Measured()
    per_cell = {c.cell: (m.cells[c.cell] if c.cell in m.cells else run_pilot.estimate(c)) * n_questions * repetitions for c in cells}
    answers = n_questions * repetitions * len(cells)
    pin, pout, _ = judge_mod.PRICES.get(judge_model, (0.0, 0.0, 0.0))
    per_call = (JUDGE_ASSUMED["tokens_in"] * pin + JUDGE_ASSUMED["tokens_out"] * pout) / 1e6
    if m.judge_usd_per_answer and m.judge_calls:
        per_call = m.judge_usd_per_answer / m.judge_calls                      # the real mean price of one judge call, reasoning tokens included
    per_answer = judge_calls_per_answer(references) * per_call
    refs = per_call * REFERENCES_ASSUMED_CALLS_PER_QUESTION * n_questions if references else 0.0
    condenser = CONDENSER_ASSUMED_USD_PER_QUESTION * n_questions if has_classic(cells) and not condenser_frozen else 0.0       # D68: once per question, not per answer; D73: frozen terms cost nothing
    quota = google_quota(cells, n_questions, repetitions, m)
    return {"answers": answers, "judge_calls": answers * judge_calls_per_answer(references), "google": quota, "by_cell_usd": {k: round(v, 2) for k, v in per_cell.items()}, "answers_usd": round(sum(per_cell.values()), 2),
            "measured_cells": [c.cell for c in cells if c.cell in m.cells], "truncated_cells": [c.cell for c in cells if c.cell in m.truncated_cells], "assumed_cells": [c.cell for c in cells if c.cell not in m.cells],
            "cost_source": m.source, "judge_cost_source": "measured" if (m.judge_usd_per_answer and m.judge_calls) else "assumed",
            "judge_usd_per_answer_assumed": round(per_answer, 4), "judge_usd": round(per_answer * answers, 2), "references_usd": round(refs, 2),
            "condenser_usd": round(condenser, 2), "condenser_frozen": bool(condenser_frozen and has_classic(cells)), "total_usd": round(sum(per_cell.values()) + per_answer * answers + refs + condenser, 2)}


def google_quota(cells: list[Any], n_questions: int, repetitions: int, m: "Measured") -> dict[str, Any]:
    """D52 (advisory, 20 Dec): the Google Search queries of the Gemini cells against the default daily limit. Each cell's queries are the smoke test's
    logged count for one answer x the answers of that cell. A Gemini cell the smoke test did not measure is listed, not guessed."""
    per_cell = {c.cell: m.google_searches[c.cell] * n_questions * repetitions for c in cells if c.cell in m.google_searches}
    unmeasured = [c.cell for c in cells if ":google:" in c.cell and c.cell not in m.google_searches]
    total = sum(per_cell.values())
    return {"queries": total, "by_cell": per_cell, "unmeasured_cells": unmeasured, "daily_limit": GOOGLE_DAILY_QUOTA, "over": total > GOOGLE_DAILY_QUOTA,
            "share_that_fits_in_a_day": round(GOOGLE_DAILY_QUOTA / total, 2) if total > GOOGLE_DAILY_QUOTA else 1.0, "free_monthly": GOOGLE_FREE_MONTHLY}


RUN_JUDGE_MIN_CALLS = 200        # a scored LIVE run counts for the plan's judge time only with at least this many judge records (the smoke test's 19 s a call came from tiny prompts)


def latest_run_judge_timing(runs_dir: Optional[Path] = None) -> dict[str, Any]:
    """22 Dec (the mock rehearsal): the judge's real speed under a real load, from the newest scored LIVE run folder with at least RUN_JUDGE_MIN_CALLS judge
    records: {"run", "calls", "mean_s", "wall_s", "workers", "ratio"} where `ratio` is that run's judge wall time over calls x mean / workers (1.9 in the mock: the
    last answers wait for their slowest calls and retries). {} when there is no such run. Reads numbers only; a malformed folder is skipped."""
    base = Path(runs_dir) if runs_dir is not None else REPO / "data" / "benchmark" / "runs"
    files = sorted(glob.glob(str(base / "*" / "scoring" / "judge.jsonl")), key=os.path.getmtime, reverse=True)
    for f in files:
        folder = Path(f).parent
        try:
            if str(json.loads((folder / "results.json").read_text(encoding="utf-8")).get("mode")) != "live":
                continue
            rows = [json.loads(l) for l in Path(f).read_text(encoding="utf-8").splitlines() if l.strip()]
            workers = int(json.loads((folder / "judge_setup.json").read_text(encoding="utf-8")).get("workers") or 0)
            timed = [(datetime.fromisoformat(r["started_at"]), float(r["latency_s"])) for r in rows if r.get("latency_s") and r.get("started_at")]
        except (OSError, ValueError, TypeError, KeyError):
            continue
        if len(rows) < RUN_JUDGE_MIN_CALLS or not timed:
            continue
        mean = sum(t for _, t in timed) / len(timed)
        wall = (max(a.timestamp() + t for a, t in timed) - min(a.timestamp() for a, _ in timed))
        ratio = wall / (len(rows) * mean / workers) if workers and mean else 0.0
        return {"run": folder.parent.name, "calls": len(rows), "mean_s": round(mean, 1), "wall_s": round(wall), "workers": workers, "ratio": round(ratio, 2)}
    return {}


def judge_call_seconds(m: "Measured") -> tuple[float, str]:
    """-> (seconds a judge call takes for the plan's time line, where the figure comes from): the latest live smoke test's mean when it recorded one (D51)."""
    t = m.judge_run
    if t and t.get("mean_s"):
        return float(t["mean_s"]), "the real judge calls of the run %s: %.0f s a call over %s calls; that run's judge stage took %s, %s times its calls x seconds / %d workers, because the last answers wait for their slowest calls and retries" % (
            t["run"], t["mean_s"], format(t["calls"], ","), lanes_mod.fmt_duration(float(t["wall_s"])), t["ratio"], t["workers"])
    if m.judge_call_s:
        return m.judge_call_s, "the latest live smoke test: %.0f s a call" % m.judge_call_s
    return JUDGE_ASSUMED_CALL_S, "assumed %d s a call: the mean of the 1,293 real calls of the mock rehearsal (median 28 s, p95 221 s, max 892 s); the rehearsal itself took 69 min for 1,293 calls, 1.9 times its calls x seconds / workers figure, because the last answers wait for their slowest calls and retries; the smoke test's recipes stage records the real figure" % int(JUDGE_ASSUMED_CALL_S)


class Setup:
    """Everything the stages share, resolved once from the arguments."""

    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.live = bool(args.live)
        self.run_id = args.run_id or datetime.now(timezone.utc).strftime("bm-run1-%Y%m%d")
        suffix = "" if self.live else "-dry"
        self.out = Path(args.out) if args.out else REPO / "data" / "benchmark" / "runs" / (self.run_id + suffix)
        self.questions_path, self.system_path = Path(args.questions), Path(args.system_file)
        # D101 (Lior, 22 Dec): the prompt rules follow the text of the shared prompt, read now (every stage builds this again, so an edited prompt is picked up);
        # --rules still wins when it is given
        prompt_text = self.system_path.read_text(encoding="utf-8") if self.system_path.is_file() else None
        self.rules, self.rules_source = score_run.resolve_rules(args.rules, prompt_text)
        self.weights_path = Path(args.weights)
        self.manifest_path = Path(args.manifest) if args.manifest else None
        self.cells = run_pilot.parse_cells(args.cells)
        self.questions = read_questions(self.questions_path)
        self.repetitions = args.repetitions
        self.use_references = not args.no_references
        self.must_not_path = Path(args.must_not_include) if args.must_not_include else None
        self.judge_model = judge_mod.JudgeConfig().model
        self.measured = load_measured(getattr(args, "latency_from", "none"), [c.cell for c in self.cells])          # D50: the smoke test's real costs, when there is a live one

    @property
    def ref_dir(self) -> Path:
        return self.out / "references"

    @property
    def live_flags(self) -> list[str]:
        return ["--live", "--confirm-spend"] if self.live else []

    @property
    def grid(self) -> int:
        return len(self.questions) * len(self.cells) * self.repetitions


COUNTED_STATUSES = ("ok", "truncated")      # a smoke answer that was cut off still tells the plan its cost, time and search queries (lower bounds); a failed one tells nothing


def live_smoke_reports() -> list[tuple[Path, dict[str, Any]]]:
    """Every readable LIVE smoke report under data/benchmark/runs, newest first: (path, report)."""
    found = []
    for f in glob.glob(str(REPO / "data" / "benchmark" / "runs" / "*" / "smoke_report.json")):
        try:
            data = json.loads(Path(f).read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("mode") == "live":
                found.append((Path(f).stat().st_mtime, Path(f), data))
        except (OSError, ValueError):
            continue
    return [(path, data) for _, path, data in sorted(found, key=lambda t: -t[0])]


def read_smoke_report(spec: str) -> tuple[Optional[dict[str, Any]], Optional[Path], str]:
    """-> (the report or None, its path, why there is none). `spec`: `none` (no measurement), `auto` (the newest LIVE smoke report under
    data/benchmark/runs THAT HAS CELLS: a judge-only or sheet-only smoke run has none and must never blank the plan, D57), the path of a
    smoke_report.json, or the smoke run's folder."""
    if spec == "none":
        return None, None, "assumed (no measurement)"
    if spec == "auto":
        reports = live_smoke_reports()
        if not reports:
            return None, None, "assumed (no live smoke test yet)"
        path, data = next(((p, d) for p, d in reports if d.get("cells")), reports[0])         # no report with cells at all: the newest live one, as before
        return data, path, ""
    path = Path(spec)
    if path.is_dir():                                           # the smoke test's run FOLDER is accepted: its report is inside
        path = path / "smoke_report.json"
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")), Path(path), ""
    except OSError as exc:
        return None, Path(path), "assumed (smoke report not found or unreadable: %s; give the smoke_report.json file or the smoke run's folder)" % type(exc).__name__
    except ValueError as exc:
        return None, Path(path), "assumed (smoke report unreadable: %s)" % type(exc).__name__


def smoke_reports(spec: str) -> tuple[list[tuple[Path, dict[str, Any]]], str]:
    """-> ([(path, report), ...] newest first, why there is none). `auto` gives EVERY live smoke report that has cells, so the plan can take each
    cell from the newest smoke run that measured it (the models smoke run and the Oracle trial are different runs: the nine model cells from one,
    the three MeatCODE cells from the other); no report has cells at all: the newest live one. A named report or folder is read alone, never mixed."""
    if spec == "auto":
        reports = live_smoke_reports()
        if not reports:
            return [], "assumed (no live smoke test yet)"
        return ([(p, d) for p, d in reports if d.get("cells")] or reports[:1]), ""
    data, path, why = read_smoke_report(spec)
    return ([(path, data)] if data is not None and path is not None else []), why


def source_names(taken: dict[str, int]) -> str:
    """The smoke runs a plan's figures come from: one folder by its name, several with how many cells each supplied."""
    if len(taken) <= 1:
        return next(iter(taken), "")
    return ", ".join("%s (%d cell%s)" % (name, n, "" if n == 1 else "s") for name, n in taken.items())


def latest_host_check() -> dict[str, Any]:
    """D57: the judge host's check from the newest LIVE smoke report that has one, and its 32-calls-at-once test from the newest that has that
    (they can be different runs: a judge-only smoke run records the host and the parallel test, a full one records the host and a scored answer)."""
    host: dict[str, Any] = {}
    parallel: dict[str, Any] = {}
    for _, data in live_smoke_reports():
        check = (((data.get("stages") or {}).get("judge") or {}).get("data") or {}).get("host_check") or {}
        if isinstance(check, dict) and check:
            host = host or check
            parallel = parallel or (check.get("parallel") or {})
        if host and parallel:
            break
    return {**host, "parallel": parallel} if host and parallel else host


def load_latencies(spec: str, wanted: Optional[Iterable[str]] = None) -> tuple[dict[str, float], str]:
    """-> ({cell id: seconds}, where they come from). The smoke test asks every cell once, family by family, so each figure is one sample without
    contention."""
    reports, why = smoke_reports(spec)
    if not reports:
        return {}, why
    want = set(wanted) if wanted is not None else set()
    out: dict[str, float] = {}
    taken: dict[str, int] = {}
    for path, data in reports:                                   # newest first: a cell keeps the figure of the newest smoke run that measured it
        for c in data.get("cells", []):
            cell = str(c.get("cell"))
            if cell not in out and (wanted is None or cell in want) and (c.get("facts") or {}).get("latency_s"):
                out[cell] = float((c.get("facts") or {}).get("latency_s") or 0.0)
                taken[path.parent.name] = taken.get(path.parent.name, 0) + 1
    if not out:
        return {}, "assumed (the smoke report has no latencies)"
    return out, "measured by the smoke test%s %s" % ("" if len(taken) == 1 else "s", source_names(taken))


@dataclass
class Measured:
    """What the live smoke test measured about money (D50): the cost of one real answer per cell that was PRICED (status ok, cost above zero; a
    failed cell, such as OpenAI with no credits, has none and stays on the assumed sizes) and the judge's real cost of one scored answer."""
    cells: dict[str, float] = field(default_factory=dict)
    judge_usd_per_answer: float = 0.0
    judge_calls: int = 0
    judge_call_s: float = 0.0                                  # D51: seconds a judge call took in the latest live smoke test (0.0: the report has none: the assumed figure is used)
    google_searches: dict[str, int] = field(default_factory=dict)   # D52: logged Google Search queries of one answer, per Gemini cell
    host_check: dict[str, Any] = field(default_factory=dict)    # D51 item 7: the judge host's answers in the latest live smoke test
    source: str = "assumed (no measurement)"
    truncated_cells: list[str] = field(default_factory=list)    # cells in `cells` whose smoke answer was CUT OFF: their cost, time and queries are lower bounds
    judge_run: dict[str, Any] = field(default_factory=dict)     # the judge's real speed in the newest scored live run folder (latest_run_judge_timing); {} when there is none


def load_measured(spec: str, wanted: Optional[Iterable[str]] = None) -> Measured:
    reports, why = smoke_reports(spec)
    if not reports:
        return Measured(source=why)
    want = set(wanted) if wanted is not None else set()          # `wanted`: the plan's own cells; a cell nobody asked for is not taken from an older smoke run
    cells: dict[str, float] = {}
    truncated: list[str] = []
    searches: dict[str, int] = {}
    taken: dict[str, int] = {}                                   # smoke folder -> how many cells it supplied
    usd: Any = None
    calls: Any = None
    lat: Any = None
    judge_from = ""
    for path, data in reports:                                   # newest first: each cell, and the judge figures, come from the newest smoke run that has them
        name = path.parent.name
        for c in data.get("cells", []):
            facts = c.get("facts") or {}
            cell = str(c.get("cell"))
            if wanted is not None and cell not in want:
                continue
            cost = facts.get("cost_usd")
            if cell not in cells and isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost > 0 and facts.get("status", "ok") in COUNTED_STATUSES:
                cells[cell] = float(cost)                        # a cut-off answer was paid for in full up to the cut: counted, and said to be a lower bound
                taken[name] = taken.get(name, 0) + 1
                if facts.get("status") == "truncated":
                    truncated.append(cell)
            if cell not in searches and ":google:" in cell and isinstance(facts.get("searches"), int) and facts.get("status", "ok") in COUNTED_STATUSES:
                searches[cell] = int(facts["searches"])
        judge = ((data.get("projection") or {}).get("judge") or {})
        if usd is None and isinstance(judge.get("judge_usd_one_answer"), (int, float)) and judge["judge_usd_one_answer"] > 0 \
                and isinstance(judge.get("judge_calls_one_answer"), int) and judge["judge_calls_one_answer"] > 0:
            usd, calls, judge_from = judge["judge_usd_one_answer"], judge["judge_calls_one_answer"], name
        host = (((data.get("stages") or {}).get("recipes") or {}).get("data") or {}).get("judge_host") or {}
        if lat is None and isinstance(host.get("latency_s_mean"), (int, float)) and host["latency_s_mean"] > 0:
            lat = host["latency_s_mean"]
    ok = usd is not None
    if cells or ok:
        src = "measured by the smoke test%s %s (one answer per cell%s)" % (
            "" if len(taken) <= 1 else "s", source_names(taken) if taken else judge_from, "" if len(taken) <= 1 else ", each cell from the newest smoke test that has it")
        if ok and taken and judge_from not in taken:
            src += "; judge figures from %s" % judge_from
    else:
        src = "assumed (the smoke report has no costs)"
    stages = reports[0][1].get("stages") or {}
    host_check = latest_host_check() if spec == "auto" else (((stages.get("judge") or {}).get("data") or {}).get("host_check") or {})
    return Measured(cells, float(usd) if ok else 0.0, int(calls) if ok else 0, float(lat) if isinstance(lat, (int, float)) and lat > 0 else 0.0, searches,
                    host_check, src, truncated, judge_run=latest_run_judge_timing() if spec == "auto" else {})


# ------------------------------------------------------------------------------------------------------------------------- stages
def stage_plan(s: Setup) -> int:
    frozen, frozen_problem = frozen_terms(s.out) if has_classic(s.cells) else (None, "")
    est = estimates(s.cells, len(s.questions), s.repetitions, s.judge_model, s.use_references, s.measured, condenser_frozen=frozen is not None)
    print("PLAN · run %s · %s · out %s" % (s.run_id, "LIVE" if s.live else "DRY (fakes, nothing is spent)", s.out))
    for line in grid_lines(s.cells, len(s.questions), s.repetitions, s.grid):
        print(line)
    print("  questions: %s" % ", ".join(str(q["id"]) for q in s.questions))
    print("  cells:")
    for c in s.cells:
        print("    %-40s about $%.2f (%s)" % (c.cell, est["by_cell_usd"][c.cell], "the smoke test's real cost, but its answer was CUT OFF: a lower bound" if c.cell in est["truncated_cells"]
                                                    else "the smoke test's real cost" if c.cell in est["measured_cells"] else "assumed sizes"))
    for note in run_pilot.not_in_run_1([c.cell for c in s.cells]):           # D60: say it where the cells are listed
        print("    (%s; the cell stays defined: add it with --cells)" % note)
    if {c.cell for c in s.cells} == {c.cell for c in run_pilot.parse_cells(run_pilot.RUN1_CELLS)}:
        print("    (%s; the judge model's calibration cell, D82, is a separate run)" % calibration_mod.RUN_NOTE)       # D82: run 1's own plan says it stays as it is
    judge_how = ("the smoke test's real cost per judge call x %d calls an answer" % judge_calls_per_answer(s.use_references) if est["judge_cost_source"] == "measured"
                 else "assumed %d calls and %d tokens in / %d out per answer at the judge's price; python3 -m benchmark.smoke --score prints the real projection" % (
                     judge_calls_per_answer(s.use_references), JUDGE_ASSUMED["tokens_in"], JUDGE_ASSUMED["tokens_out"]))
    print("  answers about $%.2f · judge about $%.2f (%s)%s · total about $%.2f" % (
        est["answers_usd"], est["judge_usd"], judge_how,
        (" · building the references (key-point pool, persona flags, question lists) about $%.2f" % est["references_usd"]) if s.use_references
        else " · no references (--no-references: the keyless core only)", est["total_usd"]))
    if est["condenser_usd"]:
        print("  keyword condensing for the two classic MeatCODE cells (D68): one call per question, %d question%s, about $%.2f in all (a ceiling: the real price is about $0.0001 a call; counted once, "
              "not per answer; it is inside the total above)" % (len(s.questions), "" if len(s.questions) == 1 else "s", est["condenser_usd"]))
        print("  NOT FROZEN in this run folder: the answers stage would make fresh terms (not repeatable between runs). Freeze them first: run_full.command does it, or "
              "python3 -m benchmark.condenser freeze --from <draft folder> --questions <questions> --run-dir %s --label <draft> --history <history file>" % s.out)
    if frozen is not None:
        for line in frozen_lines(frozen):
            print("  " + line)
    if frozen_problem:
        print("  PROBLEM with the frozen keyword terms: %s" % frozen_problem)
    print("  cost source: %s · %d of %d cells at a real cost, %d on assumed sizes%s" % (
        est["cost_source"], len(est["measured_cells"]), len(s.cells), len(est["assumed_cells"]),
        (" (%s)" % ", ".join(c.split(":", 2)[-1] for c in est["assumed_cells"])) if est["assumed_cells"] else ""))
    if est["truncated_cells"]:
        print("  truncated in the smoke test (cut off, so their cost, time and search queries are LOWER BOUNDS): %s" % ", ".join(c.split(":", 2)[-1] for c in est["truncated_cells"]))
    set_cap = s.args.answers_max_cost
    print("  answers spend cap %s$%.2f (%s)" % ("" if s.live else "if live: ", set_cap if set_cap is not None else round(1.5 * est["answers_usd"], 2),
                                              "set by --answers-max-cost" if set_cap is not None else "1.5 x the answers estimate; --answers-max-cost sets another"))
    print("  judge model %s · judge spend cap for the score stage: $%.2f" % (s.judge_model, s.args.max_cost))
    try:                                                                       # D101: which prompt rules count, and what leaves the index because of it
        rules_table = scoring.load_weights(s.weights_path)
    except (OSError, ValueError, scoring.ScoringError):
        rules_table = None
    print("  %s (from %s)" % (score_run.describe_rules(s.rules, rules_table), s.rules_source))
    print("  %s" % test3_plan_line(s.args))
    if s.use_references:                                                                                  # D108 (Lior, 22 Dec): the reference builds leave two parameters out
        print("  left out of the index by design (D108): QN-B5 (conditions reported) and ST-S5 (the user's vocabulary): the key-point pool is built without pooled conditions and the "
              "persona flags without terms, so both read N/A for every cell; the weights table and its hash do not change; the judge is asked the same things as before, so QN-S1 and QL-B5 do not move")
    serial, max_parallel = run_pilot.parse_lanes(s.args.lanes)
    lat, lat_from = load_latencies(s.args.latency_from, [c.cell for c in s.cells])
    proj = lanes_mod.project(s.cells, len(s.questions), s.repetitions, max_parallel=max_parallel, latency_by_cell=lat, split_oracle=s.args.split_oracle,
                               question_ids=[str(q["id"]) for q in s.questions])
    print("  answers stage, %s:" % ("one answer after another (--lanes 1)" if serial else "one sequential lane per provider and model, lanes at the same time" +
                                    (" (at most %d at once)" % max_parallel if max_parallel else "")))
    for r in proj["lanes"]:
        print("    %-30s %3d answers · about %s" % (r["lane"], r["answers"], lanes_mod.fmt_duration(r["est_s"])))
    wall = proj["serial_s"] if serial else proj["wall_s"]
    limit_s = float(s.args.time_limit_min) * 60.0
    print("  answers wall time about %s%s · latencies: %s · limit %d min: %s" % (
        lanes_mod.fmt_duration(wall), "" if serial else " (one answer after another: about %s)" % lanes_mod.fmt_duration(proj["serial_s"]), lat_from,
        s.args.time_limit_min, "within" if wall <= limit_s else "OVER (use more lanes, or read the smoke test's real latencies first)"))
    if est["truncated_cells"]:                                   # D56 (Lior): a cut-off answer is asked ONCE more, so the worst case is every such answer twice
        n_each = len(s.questions) * s.repetitions
        cut = set(est["truncated_cells"])
        def lane_extra(r: dict[str, Any]) -> float:              # D57: a lane cut by question holds only its question's answers: its cut-off cells cost their latency x the answers it holds
            return sum(lat.get(c, 0.0) * r["answers"] / max(1, len(r["cells"])) for c in r["cells"] if c in cut)
        extra_total = sum(lat.get(c, 0.0) * n_each for c in cut)
        lane_worst = max((r["est_s"] + lane_extra(r) for r in proj["lanes"]), default=0.0)
        worst_wall = (proj["serial_s"] + extra_total) if serial else max(proj["wall_s"], lane_worst)
        extra_q = sum(s.measured.google_searches.get(c, 0) * n_each for c in cut)
        cut_lanes = [r for r in proj["lanes"] if cut & set(r["cells"])]
        print("  worst case if every answer of %s is cut off again and asked once more (D56: still cut off after that, it counts as the answer): up to about +$%.2f, "
              "+%s of lane time in all (%d lane%s, the longest %s with its re-asks), so the answers stage would take about %s against the %d min limit (%s)%s" % (
                  ", ".join(c.split(":", 2)[-1] for c in est["truncated_cells"]), sum(est["by_cell_usd"][c] for c in est["truncated_cells"]),
                  lanes_mod.fmt_duration(extra_total), len(cut_lanes), "" if len(cut_lanes) == 1 else "s",
                  lanes_mod.fmt_duration(max((r["est_s"] + lane_extra(r) for r in cut_lanes), default=0.0)), lanes_mod.fmt_duration(worst_wall), s.args.time_limit_min,
                  "within" if worst_wall <= limit_s else "OVER: that lane would need splitting further, or a longer window",
                  (" · +%s Google queries (about %s in all)" % (format(extra_q, ","), format(est["google"]["queries"] + extra_q, ","))) if extra_q else ""))
    g = est["google"]
    if g["queries"] or g["unmeasured_cells"]:
        print("  Google Search grounding: about %s queries (%s; the smoke test's logged count x the answers of each cell) · default limit %s a day per project: %s%s" % (
            format(g["queries"], ","), ", ".join("%s %s" % (c.split(":", 2)[-1], format(n, ",")) for c, n in g["by_cell"].items()) or "none measured", format(g["daily_limit"], ","),
            "within" if not g["over"] else "OVER (only about %d%% of them fit in one day: ask Google for a higher limit in the console, or spread the Gemini lanes over days)" % round(
                100 * g["share_that_fits_in_a_day"]), ("; not measured: %s" % ", ".join(g["unmeasured_cells"])) if g["unmeasured_cells"] else ""))
        print("    pricing (Google's page): %s free search requests a month, then $14 per 1,000; the answers estimate counts every logged query at $0.014, so it is a ceiling if the free allowance applies" % format(g["free_monthly"], ","))
    judge_calls = est["judge_calls"]
    judge_s, judge_s_from = judge_call_seconds(s.measured)
    mode = s.args.sheet
    sheet_env = dict(os.environ)                                    # the plan reads the keys file into a COPY (names only; a value is never printed): the sheet lines say what the stages will see
    load_keys_file(Path(s.args.keys_file), sheet_env)
    configured = bool(sheet_env.get(sheet_sync.ENV_ID, "").strip())
    print("  live sheet: %s" % ("off (--sheet off)" if mode == "off" else
                                "not configured (BENCHMARK_SHEET_ID is empty): the answers file is the only record" if not configured else
                                "on: a row per answer while the lanes answer (tabs %s-answers and %s-lanes), the scores when scoring ends (tab %s-scores)" % (
                                    s.run_id, s.run_id, s.run_id) if (s.live or mode == "on")
                                else "configured, but a dry run does not write to it (--sheet on does)"))
    judge_separate = mode != "off" and sheet_sync.judge_sheet_state(sheet_env) == "separate"
    if judge_separate:                                                                                  # D103: only the word, never the id
        print("  judge sheet: SEPARATE (BENCHMARK_JUDGE_SHEET_ID is set): the scores, by-cell, judge-setup, references and judge-comparison tabs go there; ONLY the answers and lane tabs stay in the answers sheet (D103)")
    if mode != "off" and sheet_sync.scores_sheet_state(sheet_env) == "separate":                  # D81: only the word, never the id
        print("  scores sheet: SEPARATE (BENCHMARK_SCORES_SHEET_ID is set): when scoring ends ONLY the %s tabs go there (D86, D91, D105); %s" % (
            sheet_sync.results_tabs_words(),
            "the scores, by-cell, judge-setup, references and judge-comparison tabs stay in the judge sheet, the answers and lane tabs in the answers sheet" if judge_separate else
            "the scores, by-cell, judge-setup, references, judge-comparison and answers tabs (and the lane tabs) stay in the main (judge) sheet"))
    print("  judge stage: THREE passes on everything (forward, reversed, seeded shuffle; D51) · %s requests (%d answers x %d calls) · about $%.2f · %d workers · about %s (%s)" % (
        format(judge_calls, ","), est["answers"], judge_calls_per_answer(s.use_references), est["judge_usd"], s.args.workers,
        lanes_mod.fmt_duration(judge_calls * judge_s / max(1, s.args.workers)), judge_s_from))
    one_by_one = judge_calls * judge_s / max(1, FALLBACK_WORKERS)
    if s.args.workers > FALLBACK_WORKERS:                                      # D57 (Lior): 32 answers at once; D107: the ladder 32 -> 24 -> 16 with a way back up
        print("    %d workers step down to %s on a burst of HTTP 429 from the judge host (%d or more in %d minutes and at least %.0f%% of the requests; one level at a time, never below %d) and climb back "
              "one level after %d minutes without a 429 (D107; the stage resumes where it stopped: --workers %d forces a level): about %s if the host never pushes back, about %s if it stays at %d for the whole stage" % (
                  s.args.workers, ", then ".join(str(lv) for lv in score_run.ladder(s.args.workers)[1:]), score_run.STEP_DOWN_MIN_429, round(score_run.WINDOW_S / 60), 100 * score_run.STEP_DOWN_SHARE,
                  FALLBACK_WORKERS, round(score_run.QUIET_S / 60), FALLBACK_WORKERS, lanes_mod.fmt_duration(judge_calls * judge_s / max(1, s.args.workers)),
                  lanes_mod.fmt_duration(one_by_one), FALLBACK_WORKERS))
    par = s.measured.host_check.get("parallel")
    if par:
        print("    %d judge calls at once in the latest live smoke test: %d of %d ok, %d HTTP 429, %s s a call%s; tiny prompts, so this shows no limit at %d, not how the host behaves under real %.0f s calls" % (
            par.get("workers") or 0, par.get("ok") or 0, par.get("calls") or 0, par.get("http_429") or 0, par.get("latency_s_mean"),
            "" if par.get("clean") else " · NOT clean", par.get("workers") or judge_mod.PARALLEL_WORKERS, judge_s))
    else:
        print("    %d judge calls at once: not tested yet (the next live smoke test does it, a few cents)" % judge_mod.PARALLEL_WORKERS)
    print("    a reply that is invalid or cut off is asked once more with a larger budget (the first ask is paid for and counted in the cap); a recipe with fewer than three ok passes keeps the mean of the passes it has and is MARKED (single_pass / two_pass) in the scores and counted per cell in the report")
    print("    a judge call the host never answers (three attempts met HTTP 429, a timeout or a server error) is asked ONCE more at the end of the stage, when the other calls are done (D107 follow-up); only that call is asked, the rest of the answer is read back from the record; one that fails again keeps its mark and is counted in the report")
    cap = float(s.args.max_cost)
    print("  judge spend cap $%.2f against the estimate $%.2f%s" % (cap, est["judge_usd"], "" if cap >= est["judge_usd"] * 1.25 else
                                                                  ": BELOW 1.25 x the estimate, so the stage may stop before the last answers (--max-cost sets another)"))
    return 1 if frozen_problem else 0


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
    with contextlib.ExitStack() as stack:                       # D44: every lane proves its connection with free listing calls, before any answer
        lane_checks = connect_mod.check_lanes(s.cells, live=s.live, stack=stack, judge=True)
    if a.langfuse:
        lf_check = connect_mod.check_langfuse(live=s.live)
        if lf_check is not None:
            lane_checks.append(lf_check)
    if a.sheet != "off":
        sheet_check = connect_mod.check_sheet(live=s.live)
        if sheet_check is not None:
            lane_checks.append(sheet_check)
        elif a.sheet == "on":
            problems.append("--sheet on, but BENCHMARK_SHEET_ID is not set")
        judge_check = connect_mod.check_judge_sheet(live=s.live)                                    # D103: the separate judge sheet, when there is one (words only, never an id)
        if judge_check is not None:
            lane_checks.append(judge_check)
        scores_check = connect_mod.check_scores_sheet(live=s.live)                                  # D81: the separate scores sheet, when there is one
        if scores_check is not None:
            lane_checks.append(scores_check)
    for lc in lane_checks:
        for name, level, detail in lc.checks:
            print("  %-7s lane %s · %s: %s" % ("ok" if level == connect_mod.PASS else level, lc.lane, name, detail))
            if level == connect_mod.FAIL:
                problems.append("lane %s: %s" % (lc.lane, detail))
        if lc.limits:
            print("          limits the vendor reports: " + ", ".join("%s=%s" % kv for kv in lc.limits.items()))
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
    if oracle_cells:
        if s.live:
            level, text = run_provenance(s, "start")
            say_provenance(level, text, "start of the run")
            if level == "FAIL":
                problems.append("the MeatCODE cells are not proven to run the Render dev code and the Neon dev corpus (provenance check FAIL, see above)")
            elif level == "warn":
                notes.append("the provenance proof is not clean (a warning, or it could not run): read it above before the run")
        else:
            notes.append("dry run: the provenance proof of the MeatCODE cells is not run (it reads Render, GitHub and Neon); the live preflight runs it")
    frozen: Optional[dict[str, Any]] = None
    if has_classic(s.cells):                                    # D73: the classic cells' keyword terms: frozen (no model call), unusable (the run would stop), or made fresh
        frozen, frozen_problem = frozen_terms(s.out)
        if frozen_problem:
            print("  FAILED  keyword terms: %s" % frozen_problem)
            problems.append("the frozen keyword terms of the run folder are unusable")
        elif frozen is not None:
            print("  ok      keyword terms frozen from %s (%d question(s); no model call, cost 0)" % (frozen.get("frozen_from"), len(frozen.get("questions") or [])))
            notes.append(frozen_lines(frozen)[0])
        elif s.live:
            notes.append("keyword terms are NOT frozen in this run folder: the answers stage would make fresh terms with one model call per question (not repeatable between runs); freeze them first (run_full.command does)")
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
    if s.use_references:
        if s.must_not_path and Path(s.must_not_path).is_file():
            try:
                lists, _ = refs_mod.load_must_not_include(Path(s.must_not_path))
                missing = [str(q["id"]) for q in s.questions if str(q.get("class", "")).lower() == "trap" and str(q["id"]) not in lists]
                print("  %-7s must-not-include lists for %d question(s)%s" % ("ok" if not missing else "WRONG", len(lists), "" if not missing else "; no list for trap question(s) " + ", ".join(missing)))
                if missing:
                    problems.append("QN-B3 has no must-not-include list for a trap question")
            except refs_mod.ReferenceFileError as exc:
                print("  FAILED  must-not-include file: %s" % exc)
                problems.append("the must-not-include file cannot be read")
        else:
            notes.append("no must-not-include file: QN-B3 reads unscorable on the trap questions (a missing reference is never a zero)")
    host = s.measured.host_check
    if host:
        pinned_ok = host.get("model_returned_is_pinned") is True
        print("  %-7s judge host (latest live smoke test): model returned %s (pinned %s) · effort %s %s · strict JSON %s · %s s a call · %s HTTP 429 · no fallback host" % (
            "ok" if pinned_ok and host.get("strict_json_ok") and host.get("effort_honoured") else "WARN", host.get("model_returned"), host.get("pinned"), host.get("effort"),
            "honoured" if host.get("effort_honoured") else "NOT honoured", "ok" if host.get("strict_json_ok") else "NOT ok", host.get("latency_s_mean"), host.get("http_429")))
        par = host.get("parallel")
        if par:
            print("  %-7s judge host with %d calls at once (latest live smoke test): %d of %d ok · %d HTTP 429 · %s s a call · %s s for all" % (
                "ok" if par.get("clean") else "WARN", par.get("workers"), par.get("ok"), par.get("calls"), par.get("http_429"), par.get("latency_s_mean"), par.get("wall_s")))
        else:
            notes.append("the latest live smoke test has no %d-calls-at-once test of the judge host (the next live smoke test does it, a few cents)" % judge_mod.PARALLEL_WORKERS)
        if not pinned_ok:
            problems.append("the judge host answered with another model than the pinned one in the smoke test: there is no fallback host (D51)")
    else:
        notes.append("no judge host check yet: the latest live smoke test has none (run python3 -m benchmark.smoke --live --confirm-spend --score again, or only --only judge)")
    for n in notes:
        print("  note    " + n)
    est = estimates(s.cells, len(s.questions), s.repetitions, s.judge_model, s.use_references, s.measured, condenser_frozen=frozen is not None)
    print("  cost projection: answers about $%.2f + judge about $%.2f%s = about $%.2f for %d answers" % (
        est["answers_usd"], est["judge_usd"], (" + references about $%.2f" % est["references_usd"]) if s.use_references else "", est["total_usd"], s.grid))
    if problems:
        print("PREFLIGHT: %d problem(s)%s" % (len(problems), "" if s.live else " (not blocking in a dry run)"))
        for p in problems:
            print("  - " + p)
        return 2 if s.live else 0
    print("PREFLIGHT: ready")
    return 0


def refs_argv(s: Setup, sub: str, *extra: str) -> list[str]:
    return [sub, "--questions", str(s.questions_path), "--out", str(s.ref_dir), "--run-id", s.run_id, *extra, *s.live_flags]


def stage_references(s: Setup) -> int:
    """Before any answer exists: the frozen question parts (QL-S2) and persona flags (QL-B5, ST-S5). Judge calls, a few cents; a frozen file is never rebuilt."""
    if not s.use_references:
        print("REFERENCES · skipped (--no-references): the keyless core only")
        return 0
    if s.live:
        load_keys_file(Path(s.args.keys_file))
    print("REFERENCES · %s · question lists and persona flags -> %s" % ("LIVE" if s.live else "DRY", s.ref_dir))
    rc = refs_mod.main(refs_argv(s, "question-lists"))
    return rc or refs_mod.main(refs_argv(s, "persona-flags", "--persona-file", str(s.system_path)))


def stage_pool(s: Setup) -> int:
    """After the answers exist and the run check passed: the pooled key points (QN-S1, QN-B5), built blind from one answer per cell and frozen."""
    if not s.use_references:
        print("POOL · skipped (--no-references)")
        return 0
    if s.live:
        load_keys_file(Path(s.args.keys_file))
    print("POOL · %s · pooled key points from one answer per cell -> %s" % ("LIVE" if s.live else "DRY", s.ref_dir))
    return refs_mod.main(refs_argv(s, "build-pool", "--answers", str(s.out)))


def stage_judge_compare(s: Setup) -> int:
    """D51 item 8 / D53: the probes (planted defects, padding, order) once per judge model on the SAME stored answers, then one table of the two. Meant for
    smoke test 2's answers (about 10), before the references stage; the table is also sent to the tab <run id>-judge-comparison of the live sheet when it is
    configured (a display copy: a sheet failure costs nothing). Prints numbers, names no winner."""
    a = s.args
    models = [m.strip() for m in a.compare_models.split(",") if m.strip()]
    if len(models) != 2 or models[0] == models[1]:
        sys.stderr.write("--compare-models needs two different judge models, owner/Name,owner/Name.\n")
        return 2
    if s.live:
        load_keys_file(Path(a.keys_file))
    print("JUDGE COMPARISON · %s · the probes on up to %d stored answers of %s with %s and %s, then one table" % ("LIVE" if s.live else "DRY", a.probe_n, s.out, *models))
    base = ["--answers", str(s.out), "--questions", str(s.questions_path), "--n", str(a.probe_n), "--bias-recipes", a.probe_bias_recipes, "--workers", str(min(a.workers, PROBE_MAX_WORKERS)),
            "--max-cost", str(a.probe_max_cost), "--run-id", s.run_id, *s.live_flags]
    folders = []
    for m in models:
        print("\n--- judge %s ---" % m)
        rc = probes_mod.main(base + ["--judge-model", m])
        if rc != 0:
            print("STOPPED: the probes with %s ended with exit %d; run the same command again to continue (every run resumes)." % (m, rc))
            return rc
        folders.append(s.out / ("probes" if m == judge_mod.DEFAULT_MODEL else "probes-" + probes_mod.model_slug(m)))
    print("\n=== the two judges side by side ===")
    return probes_mod.main(["--compare", *[str(f) for f in folders], "--sheet", a.sheet])


def stage_probes(s: Setup) -> int:
    a = s.args
    if s.live:
        load_keys_file(Path(a.keys_file))
    argv = ["--answers", str(s.out), "--questions", str(s.questions_path), "--n", str(a.probe_n), "--bias-recipes", a.probe_bias_recipes, "--workers", str(min(a.workers, PROBE_MAX_WORKERS)),
            "--max-cost", str(a.probe_max_cost), "--run-id", s.run_id, *s.live_flags]
    print("PROBES · %s · planted defects, padding, order on about %d answers (numbers only) -> %s" % ("LIVE" if s.live else "DRY", a.probe_n, s.out / "probes"))
    return probes_mod.main(argv)


def pilot_argv(s: Setup) -> list[str]:
    a = s.args
    argv = ["--run-id", s.run_id, "--cells", a.cells, "--questions", str(s.questions_path), "--system-file", str(s.system_path), "--out", str(s.out),
            "--repetitions", str(s.repetitions), "--max-answers", str(a.max_answers if a.max_answers else s.grid), "--oracle-env", a.oracle_env]
    if not a.langfuse:
        argv.append("--no-langfuse")
    argv += ["--lanes", str(a.lanes)] + (["--split-oracle"] if a.split_oracle else []) + ["--sheet", a.sheet]
    cap = answers_cap(s)
    if cap is not None:
        argv += ["--max-cost", str(cap)]
    if s.live:
        argv += ["--live", "--confirm-spend"]
    return argv


def answers_cap(s: Setup) -> Optional[float]:
    """The USD cap of the answers stage: --answers-max-cost, else 1.5 x the plan's answers estimate when live (a dry run costs nothing real), else none."""
    if s.args.answers_max_cost is not None:
        return s.args.answers_max_cost
    return round(1.5 * estimates(s.cells, len(s.questions), s.repetitions, s.judge_model, measured=s.measured)["answers_usd"], 2) if s.live else None


def stage_answers(s: Setup) -> int:
    if s.live:
        load_keys_file(Path(s.args.keys_file))
    est = estimates(s.cells, len(s.questions), s.repetitions, s.judge_model, measured=s.measured)
    cap = answers_cap(s)
    print("ANSWERS · %s · up to %d answers, about $%.2f%s (already recorded ones are skipped; failed or truncated ones are asked again)" % (
        "LIVE" if s.live else "DRY", s.grid, est["answers_usd"], (" · spend cap $%.2f" % cap) if cap is not None else ""))
    rc = run_pilot.main(pilot_argv(s))
    if s.live and any(isinstance(c, OracleCell) for c in s.cells):
        level, text = run_provenance(s, "end")                     # D61: again after the answers, so a Render redeploy during the run is seen
        print()
        say_provenance(level, text, "end of the answers stage")
        if level == "FAIL":
            print("  the run check will FAIL on this: the MeatCODE answers are not proven to come from the Render dev code and the Neon dev corpus")
    return rc


def stage_check(s: Setup) -> int:
    a = s.args
    argv = ["--answers", str(s.out), "--questions", str(s.questions_path), "--cells", a.cells, "--repetitions", str(s.repetitions)]
    if s.manifest_path and Path(s.manifest_path).is_file():
        if s.live:
            argv += ["--manifest", str(s.manifest_path)]
        else:
            print("  note: dry run: the manifest is not compared with the pin (the fake server has a hash of its own)")
    return run_check.main(argv)


def test3_plan_line(a: argparse.Namespace) -> str:
    """D105: one plan line about Test 3 (the evidence profile): offline, free, a third weighting of the SAME verdicts, its own tab on the results sheet."""
    factors = str(getattr(a, "test3_factors", "") or "")
    if not factors:
        return "Test 3 (evidence profile): OFF (no factors file given)"
    if not Path(factors).is_file():
        return "Test 3 (evidence profile): SKIPPED, the factors file is not there"
    frozen = str(getattr(a, "test3_expect_sha256", "") or "")
    try:
        digest = test3_mod.sha256_of(factors)
    except OSError:
        return "Test 3 (evidence profile): SKIPPED, the factors file cannot be read"
    state = ("must equal the frozen hash %s: %s" % (frozen[:12], "yes" if digest == frozen else "NO, it will be refused")) if frozen else "hash not frozen yet"
    return "Test 3 (evidence profile): offline view of the same verdicts, no model call, own tab on the results sheet; factors file %s (%s)" % (digest[:12], state)


def run_test3(s: Setup) -> None:
    """D105: after the scoring and before the sheet hand-over: Test 3 from the same verdicts. It NEVER changes the scores or the stage's result: whatever goes wrong
    is said once in words and the run goes on (Tests 1 and 2 are the official result; Test 3 is a third view, never retuned after a run)."""
    a = s.args
    factors = str(getattr(a, "test3_factors", "") or "")
    if not factors:
        return
    if not Path(factors).is_file():
        print("  Test 3 (evidence profile) skipped: the factors file is not there. The scores above are unchanged.")
        return
    try:
        d = test3_mod.compute(s.out, weights_path=s.weights_path, factors_path=factors, questions_path=s.questions_path,
                              expect_sha256=(str(getattr(a, "test3_expect_sha256", "") or "") or None))
    except Exception as exc:                                  # Test3Error with a plain reason, or anything unexpected: never stops the run
        print("  Test 3 (evidence profile) NOT computed: %s. The scores above are unchanged." % (exc,))
        return
    print("  Test 3 (evidence profile), computed offline from the same verdicts -> %s" % (s.out / test3_mod.OUT_DIR / test3_mod.OUT_FILE))
    test3_mod._print_cells(d)


def stage_score(s: Setup) -> int:
    a = s.args
    if s.live:
        load_keys_file(Path(a.keys_file))
    argv = ["--answers", str(s.out), "--questions", str(s.questions_path), "--weights", str(s.weights_path), "--system-file", str(s.system_path),
            "--workers", str(a.workers), "--max-cost", str(a.max_cost)]
    if a.rules is not None:                                                    # D101: only an explicit --rules is handed on; otherwise the scorer reads the same prompt file itself
        argv += ["--rules", a.rules]                                           # and says so in results.json ("rules_source")
    if s.use_references and s.ref_dir.is_dir():
        argv += ["--references-dir", str(s.ref_dir)]
        if s.must_not_path and Path(s.must_not_path).is_file():
            argv += ["--must-not-include", str(s.must_not_path)]
    if s.live:
        argv += ["--live", "--confirm-spend"]
    rc = score_run.main(argv)
    if rc in (0, 1):                                        # D47b: the scores tab of the live sheet, once, when scoring is over; never changes rc
        run_test3(s)                                        # D105: first Test 3 (its file feeds the sheet's test3 tab), then the hand-over
        sheet_sync.push_scores(a.sheet, live=s.live, run_dir=s.out, complete=(rc == 0))
    return rc


def stage_report(s: Setup) -> int:
    if (s.out / "scoring" / "results.json").is_file():          # D112: the ranking without each parameter, from the saved verdicts; free, and never stops the report
        sensitivity.main(["--run-dir", str(s.out), "--weights", str(s.weights_path), "--questions", str(s.questions_path)])
    rc = report_mod.main(["--run", str(s.out)])
    if rc == 0:
        rc = model_note.main(["--run", str(s.out)])         # D43: notes.md / notes.jsonl, the model's note beside the judge's notes
    return rc


def stage_all(s: Setup) -> int:
    stage_plan(s)
    steps = [("preflight", stage_preflight), ("references", stage_references), ("answers", stage_answers), ("check", stage_check), ("pool", stage_pool),
             ("score", stage_score)]
    if s.args.with_probes:
        steps.append(("probes", stage_probes))
    steps.append(("report", stage_report))
    for name, fn in steps:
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
    ap.add_argument("--test3-factors", default=str(DEFAULT_TEST3_FACTORS) if DEFAULT_TEST3_FACTORS.is_file() else "",
                    help="D105: the Test 3 factors file (default: the private v0.1 file when it exists); '' turns Test 3 off. Test 3 is offline and free: a third weighting of the same verdicts")
    ap.add_argument("--test3-expect-sha256", default=None, help="D105: the frozen sha256 of the factors file; a different file is refused (no default: the hash is frozen only after the mock rehearsal)")
    ap.add_argument("--workers", type=int, default=DEFAULT_JUDGE_WORKERS, help="answers judged at once in the score stage (1 to 32; default 32, which steps down to 24 and 16 on a burst of HTTP 429 and back up when quiet, D57, D107) and the probes (at most 16)")
    ap.add_argument("--lanes", default="auto", help="answers stage (D44): auto = one sequential lane per provider and model, all at the same time (default); "
                    "1 = one answer after another; N = the lanes, at most N at once")
    ap.add_argument("--sheet", choices=("auto", "on", "off"), default="auto", help="answers stage (D46) and the end of the score stage (D47b): the live Google Sheet; auto = on for a live run when "
                    "BENCHMARK_SHEET_ID is set (a dry run never writes to the real sheet); on = also for a dry run; off = never")
    ap.add_argument("--split-oracle", action="store_true", help="answers stage: the graph cell on its own lane (only if the smoke test shows one Oracle lane is too slow)")
    ap.add_argument("--answers-max-cost", type=float, default=None, help="USD cap of the answers stage (default live: 1.5 x the plan's estimate): no lane starts "
                    "a new answer once it is reached")
    ap.add_argument("--latency-from", "--measured-from", dest="latency_from", default="auto",
                    help="where the plan takes each cell's latency, real cost and Google queries from (D50): auto (the newest live smoke report), none, a smoke_report.json, or the smoke run's folder")
    ap.add_argument("--time-limit-min", type=int, default=120, help="the plan says whether the answers stage fits this many minutes (Lior's limit: 120)")
    ap.add_argument("--rules", default=None, help="prompt rules that count, comma list (default, D101: read from the text of --system-file)")
    ap.add_argument("--no-references", action="store_true", help="skip the references (pooled key points, persona flags, question lists): the keyless core only")
    ap.add_argument("--must-not-include", default=str(DEFAULT_MUST_NOT) if DEFAULT_MUST_NOT.is_file() else None, help="private JSON {question id: [entries]} for QN-B3")
    ap.add_argument("--with-probes", action="store_true", help="`all` also runs the judge probes (about 4 USD for the default size); off: run `probes` alone later")
    ap.add_argument("--probe-n", type=int, default=20, help="answers in the probe draw")
    ap.add_argument("--probe-bias-recipes", default="QL-S1,QL-S2,ST-S2,ST-S4")
    ap.add_argument("--probe-max-cost", type=float, default=6.0, help="USD cap on the probes' judge spend (per model in judge-compare)")
    ap.add_argument("--compare-models", default=DEFAULT_COMPARE_MODELS, help="judge-compare: the two judge checkpoints, owner/Name,owner/Name (default: the pinned Flash and Pro)")
    ap.add_argument("--langfuse", dest="langfuse", action="store_true", default=True,
                    help="trace the live answers to Langfuse (the default since 20 Dec, Lior; a dry run never sends anything); the preflight then needs the "
                    "three LANGFUSE_* names and checks the keys for free")
    ap.add_argument("--no-langfuse", dest="langfuse", action="store_false", help="run the answers without Langfuse tracing")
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
        run_pilot.parse_lanes(args.lanes)
    except ValueError:
        sys.stderr.write("--lanes takes auto, 1 or a number of lanes (2 or more).\n")
        return 2
    try:
        setup = Setup(args)
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write("STOPPED: %s\n" % (exc if isinstance(exc, (ValueError, KeyError)) else "%s: %s" % (type(exc).__name__, exc.filename if hasattr(exc, "filename") else "")))
        return 2
    stage = {"plan": stage_plan, "preflight": stage_preflight, "references": stage_references, "answers": stage_answers, "check": stage_check, "pool": stage_pool,
             "score": stage_score, "probes": stage_probes, "judge-compare": stage_judge_compare, "report": stage_report, "all": stage_all}[args.stage]
    return stage(setup)

if __name__ == "__main__":
    raise SystemExit(main())
