# Last updated: 2026-12-28 11:55 UTC · Claude (Opus 5.6) for Lior · D113: the projection's default is 5 questions · earlier 2026-12-21 23:36 UTC · Claude (Sonnet 5.5, advisory 2) · D94: the local family is a run 1 family (the improved graph cell is the 13th cell) · earlier 2026-12-21 22:48 UTC · Claude (Sonnet 5.5, advisory) · D91: --score uses the question's own types (inv-17 PRAC), --full-questions default 7 (D90) · earlier 2026-12-21 22:26 UTC · Claude (Sonnet 5.5, advisory) · D87: family `local` (the local graph cell) and its own record checks (retrieval block, no search) · earlier 2026-12-21 21:16 UTC · Claude (Sonnet 5.5, advisory) · D82: family `deepinfra` (the calibration cell) and its own record checks (no search by design, reasoning not in the answer text) · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · D60 default cells = run 1 (12, or 9 without run.env), question class copied to question.jsonl · earlier 2026-12-21 09:23 UTC · Claude (Sonnet 5.5, advisory) · D62: question.jsonl keeps the question types too · earlier 2026-12-21 08:25 UTC · Claude (Sonnet 5.5, advisory 2) · D57: store check expects the per-question Carbon high lane · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: judge stage tries 32 calls at once · earlier 2026-12-20 20:33 UTC · Claude (Sonnet 5.5, advisory 2) · --sheet auto|on|off passed to the family runs (Lior: dry smoke test with the sheet on) · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: host check, shared-prefix check, three-pass and marks checks, cached tokens (advisory's check_record block untouched) · earlier 2026-12-20 19:46 UTC · Claude (Sonnet 5.5, advisory) · D50: citation form check knows links already in the text (OpenAI) · earlier 2026-12-20 16:33 UTC · Claude (Sonnet 5.5, advisory) · D50: the citation check and the recipe inputs use benchmark/cite_view · earlier 2026-12-20 15:11 UTC · Claude (Sonnet 5.5, advisory 2) · store stage warns when the live sheet is missing rows (D46) · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · store stage, lanes in the family runs, time projection, --mode together, scrubber moved to redact.py (D44) · earlier 2026-12-20 11:33 UTC · Claude (Sonnet 5.5, advisory) · projects the judge cost of the full run from the one scored answer (real tokens when live) and sets it against the old $7 figure · earlier 2026-12-20 10:47 UTC · Claude (Sonnet 5.5, advisory) · new check `citation form`: are the citations also IN the text the judge and the code recipes read? · earlier 2026-12-20 10:38 UTC · Claude (Sonnet 5.5, advisory) · NEW: the smoke test Lior asked for before the full run: ONE question on EVERY adapter (Anthropic, OpenAI, Google, the three MeatCODE Oracle cells), then the judge (DeepInfra, effort comparison) and, with --score, the recipes on one real answer
"""Smoke test before the full run (Lior, 20 Dec 2026): ONE question on EVERY adapter.

    python3 -m benchmark.smoke                                    # dry run: fake servers, no key, no network, no cost
    python3 -m benchmark.smoke --live --confirm-spend --questions <private questions file> --question-id <id> \\
        --system-file <private persona file> [--score] [--only anthropic,openai]

It runs the same code path as the full run (benchmark/run_pilot.py), one family at a time (anthropic, openai, google, oracle) so that
a stop in one family (a wrong key, the local Oracle not started) never hides the others, then a judge stage (the pinned DeepInfra model:
is it listed, does it answer in the requested JSON form, does the reasoning effort change anything) and, with --score, the scoring
recipes on one real answer, which is the first time the draft judge prompts meet the real judge.

What is checked is PLUMBING, never quality: the call worked, the answer has text, the raw file matches its hash, the vendor reported
its model, tokens and search count, sources and citations were parsed, our own site was not retrieved. Each check is pass, warn or
FAIL; the checks never touch a score (D35 is about scores, not about wiring). The report ends with the cost of the full run projected from
this one question: one question is one sample, so read it as an order of magnitude.

The answers go through the LANES of the full run (D44, benchmark/lanes.py) and are written by its one writer into the answer store
(benchmark/answer_store.py), so this smoke test also debugs the answer module itself: a `store` stage checks that every answer line is whole, that
each answer has a lane event in the right lane, that answers.sqlite agrees with answers.jsonl and that the judge route can read every answer. The
default asks one family at a time (a stop in one never hides the others; the families with two models run two lanes at once); `--mode together`
asks every cell in ONE call, all lanes at the same time, like the full run (needs the local Oracle running). The report ends with the wall time of
the full answers stage from THIS question's latencies, against the 2-hour limit.

A run with the same --run-id resumes: an answer already recorded as ok is not asked (or paid for) again, so after fixing one key only
the failed cells run. Nothing here is written outside data/ (git-ignored); the report holds numbers and flags, no question or answer text.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from . import answer_store, cite_view, judge as judge_mod, lanes as lanes_mod, model_note, recipes, run_pilot, score_run
from .answer_record import sha256_text
from .answer_store import answers_path, latest_rows, read_jsonl
from .anthropic_adapter import AnthropicCell
from .fakes import FakeDeepInfraServer, schema_reply
from .deepinfra_adapter import DeepInfraCell
from .graph_local import GraphLocalCell
from .google_adapter import GoogleCell
from .openai_adapter import OpenAICell
from .oracle_adapter import OracleCell
from .redact import redact          # a vendor's error message may echo (part of) a key: nothing key-like is printed or written (moved to redact.py, D44)

PASS, WARN, FAIL = "pass", "warn", "FAIL"
LOCAL_FAMILY = "local"                                          # D87: the local graph cells (meatcode:meatcode:graph-curated, the plain one, is NOT in run 1: `--cells local:graph-curated:high` tests it); D94: the improved local graph cell IS the 13th cell of run 1, so the family is in the default test
FAMILIES = ("anthropic", "openai", "google", "oracle", LOCAL_FAMILY)       # the families of the run 1 cells: what the default smoke test covers
CALIBRATION_FAMILY = "deepinfra"                                # D82: the calibration cell is NOT in run 1, so it is not in the default cells; `--cells ...` with it, or `--only deepinfra`, tests it
ALL_FAMILIES = FAMILIES + (CALIBRATION_FAMILY,)
STAGES = ALL_FAMILIES + ("judge",)
DEFAULT_CELLS = run_pilot.RUN1_CELLS         # D60 + smoke test 3 (21 Dec): the smoke test covers the cells of run 1 (13 since D94; Gemini Carbon high is cut and stays runnable with --cells)
MEATCODE_CELLS = "oracle:classic-full,oracle:classic-partial,oracle:graph"


def default_cells(live: bool, oracle_env: Path, only: Optional[list[str]] = None) -> str:
    """The cells when --cells is not given: run 1's cells. A LIVE test without the local Oracle (no run file) leaves the three MeatCODE cells out, since there is nothing for
    them to ask, unless the Oracle stage is asked for by name; a dry run uses the fake servers and keeps all thirteen."""
    if not live or Path(oracle_env).is_file() or (only and "oracle" in only):
        return DEFAULT_CELLS
    return ",".join(s for s in DEFAULT_CELLS.split(",") if s not in MEATCODE_CELLS.split(","))
MIN_ANSWER_CHARS = 200
Check = tuple[str, str, str]                # (name, level, detail)



def family_of(cell: Any) -> str:
    return ("oracle" if isinstance(cell, OracleCell) else "openai" if isinstance(cell, OpenAICell)
            else "google" if isinstance(cell, GoogleCell) else "deepinfra" if isinstance(cell, DeepInfraCell)
            else LOCAL_FAMILY if isinstance(cell, GraphLocalCell) else "anthropic")


def short(text: str, n: int = 160) -> str:
    text = " ".join(redact(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"


# -------------------------------------------------------------------------------------------------------------------- the checks
def check_record(rec: dict[str, Any], cell: Any) -> list[Check]:
    """Plumbing checks of one answer record (a dict as written to answers.jsonl). Pure: no file is changed."""
    out: list[Check] = []
    add = lambda name, level, detail="": out.append((name, level, detail))   # noqa: E731
    mine = isinstance(cell, (OracleCell, GraphLocalCell))     # D87: the local graph cell writes the MeatCODE [n] markers too
    local_graph = isinstance(cell, GraphLocalCell)
    calib = isinstance(cell, DeepInfraCell)                 # D82: the calibration cell has no search, no sources and no citations by design
    errors = [str(e) for e in rec.get("errors") or []]
    notes = [str(n) for n in rec.get("notes") or []]
    status = rec.get("status")
    if status == "ok":
        add("answered", PASS)
    elif status == "truncated":
        add("answered", WARN, "truncated (stop reason %s): the answer was cut off" % (rec.get("stop_reason") or "?"))
    else:
        known = (" · known: the partial-corpus manifest is not applied on the server yet (M3)"
                 if isinstance(cell, OracleCell) and cell.kind == "classic-partial" and any("501" in e for e in errors) else "")
        add("answered", FAIL, "status %s: %s%s" % (status, short("; ".join(errors)) or "no error text", known))
    n = len((rec.get("answer_text") or "").strip())
    add("text", PASS if n >= MIN_ANSWER_CHARS else WARN if n else FAIL, "%d characters" % n)

    asked, got = str(rec.get("model_requested") or ""), str(rec.get("model_returned") or "")
    if not got:
        add("model", WARN, "the vendor did not say which model answered")
    elif asked and asked.lower() not in got.lower() and got.lower() not in asked.lower():
        add("model", WARN, "asked for %s, got %s" % (asked, got))
    else:
        add("model", PASS, got)

    usage, total = rec.get("usage") or {}, (rec.get("cost_usd") or {}).get("total")
    if not usage:
        add("usage", WARN, "no token usage reported, so the cost is not verified")
    elif not total:
        add("usage", WARN, "usage reported but no cost was computed (model missing from the price table?)")
    else:
        add("usage", PASS, "$%.4f" % total)

    paths, hashes = rec.get("raw_paths") or [], rec.get("raw_sha256") or []
    if not paths:
        add("raw record", WARN, "no raw vendor file was recorded")
    else:
        bad = []
        for p, h in zip(paths, hashes):
            try:
                if sha256_text(Path(p).read_text(encoding="utf-8")) != h:
                    bad.append("%s: hash differs" % Path(p).name)
            except OSError:
                bad.append("%s: file missing" % Path(p).name)
        if len(paths) != len(hashes):
            bad.append("%d files but %d hashes" % (len(paths), len(hashes)))
        add("raw record", FAIL if bad else PASS, "; ".join(bad) or "%d file(s), hashes match" % len(paths))

    if calib:
        text_ = rec.get("answer_text") or ""
        add("search", PASS if not rec.get("search_count_logged") else FAIL, "none, by design: the calibration cell has no web search and no tools")
        add("answer text", FAIL if re.search(r"</?think>", text_, re.I) else PASS, "the hidden reasoning is not in the answer text" if not re.search(r"</?think>", text_, re.I)
            else "a <think> tag is in the answer text")
        rt = (rec.get("usage") or {}).get("reasoning_tokens")
        add("reasoning", PASS if rt else WARN, "%s reasoning token(s) recorded (reasoning is ON)" % rt if rt else "no reasoning tokens reported although reasoning is on: is the effort setting honoured?")
        add("settings", PASS if (rec.get("settings") or {}).get("calibration") is True else FAIL, "settings.calibration is true" if (rec.get("settings") or {}).get("calibration") is True
            else "settings.calibration is missing: the report would rank this cell")
        add("citation form", PASS, "no sources by design (QN-S3 scores 0 for an answerable question, QN-S4 is n/a)")
    if not mine and not calib:
        flags = rec.get("leak_flags") or []
        add("own site", FAIL if flags else PASS, ("the web search reached our own material: %s" % short("; ".join(flags))) if flags else "")
        logged, billed = rec.get("search_count_logged") or 0, rec.get("search_count_billed")
        add("search", PASS if logged else WARN, "%d search(es) logged" % logged if logged else "no web search was run (the model chose not to, or the tool did not run)")
        if billed is None:
            add("search count", WARN, "the vendor reports no search count: the search cost is unverified")
        else:
            add("search count", PASS if billed == logged else WARN, "logged %d, billed %s" % (logged, billed))
    n_src, n_cit = len(rec.get("sources") or []), len(rec.get("citations") or [])
    if not calib:
        add("sources", PASS if n_src else WARN, "%d source(s)" % n_src)
    if not mine and not calib:
        add("citations", PASS if n_cit else WARN, "%d citation(s)" % n_cit)
    view = cite_view.report(rec)          # D50: the judge and the code recipes read the cite_view text, in which structured citations are [n] markers
    if calib:
        pass                                                         # said above: no sources, no citations by design
    elif mine:
        add("citation form", PASS, "%d in the text (the MeatCODE cell's own [n] markers)" % view["inline"])
    elif view["notes"] and any("inside a word" in n for n in view["notes"]):
        add("citation form", WARN, short(next(n for n in view["notes"] if "inside a word" in n), 220))
    elif n_cit and not (view["markers"] or view["link_form"] or view["in_text"]):
        add("citation form", WARN, "%d structured citation(s) but none could be placed in the text (%d span(s) not in the answer): the judge and the code recipes "
                                   "(ST-B4, QL-S1) would see no citation" % (n_cit, view["not_in_answer"]))
    elif n_cit:
        add("citation form", PASS, "%d structured citation(s): %d shown to the judge as [n] marker(s)%s, %d already links in the text"
            % (n_cit, view["markers"], " and %d as link(s)" % view["link_form"] if view["link_form"] else "", view["in_text"]))
    elif view["inline"]:
        add("citation form", PASS, "%d link(s) or marker(s) the model wrote itself; the API sent no structured citation" % view["inline"])
    else:
        add("citation form", WARN, "no citation at all: the API sent none and the answer text holds none, so ST-B4 and QL-S1 will find none (D50: score as 0 or n/a is open)")
    if local_graph:                                                  # D87: no search (local retrieval), no server report; the retrieval block is the evidence
        retr = (rec.get("settings") or {}).get("retrieval")
        add("search", PASS if not rec.get("search_count_logged") else FAIL, "none: the retrieval runs locally on the curated graph, not as a web search")
        if not isinstance(retr, dict):
            add("retrieval", FAIL, "the record shows no retrieval block: what the model was given is unverified")
        elif not retr.get("chunks_kept"):
            add("retrieval", FAIL, "no passage was kept after the rerank: the answer had no sources to cite")
        else:
            add("retrieval", PASS, "%s entities, %s relations, %s passages kept of %s, %s paper(s)" % (retr.get("entities"), retr.get("relations"), retr.get("chunks_kept"),
                                                                                                  retr.get("pool_size"), retr.get("papers")))
            synth = retr.get("papers_not_in_corpus_table") or 0
            add("corpus match", WARN if synth else PASS, "%s retrieved paper(s) have no corpus row (synthetic ids): they cannot be resolved to a paper" % synth if synth
                else "every retrieved paper resolved to a corpus row")
        add("settings", PASS if (rec.get("settings") or {}).get("graph_source") == "curated_graph_local" else FAIL,
            "settings.graph_source is curated_graph_local" if (rec.get("settings") or {}).get("graph_source") == "curated_graph_local"
            else "settings.graph_source is missing: the report could not tell this cell from the server graph cell")
    if isinstance(cell, OracleCell) and cell.kind != "graph":
        corpus = (rec.get("settings") or {}).get("corpus")
        if not isinstance(corpus, dict):
            add("corpus", FAIL if cell.kind == "classic-partial" else WARN, "the server report shows no corpus: the pool of this answer is unverified")
        elif cell.kind == "classic-partial":
            add("corpus", PASS, "%s papers listed, %s excluded, manifest %s" % (corpus.get("papers"), corpus.get("excluded_papers"),
                                                                              str(corpus.get("manifest_sha256"))[:16]))
        else:
            add("corpus", PASS, str(corpus.get("corpus_id")))
    for note in notes:
        if mine and "unverified" in note:
            add("note", WARN, short(note, 200))
    return out


def verdict_of(checks: list[Check]) -> str:
    levels = {level for _, level, _ in checks}
    return FAIL if FAIL in levels else WARN if WARN in levels else PASS


@dataclass
class CellReport:
    cell: str
    family: str
    checks: list[Check] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)

    @property
    def verdict(self) -> str:
        return verdict_of(self.checks)

    def to_json(self) -> dict[str, Any]:
        return {"cell": self.cell, "family": self.family, "verdict": self.verdict, "facts": self.facts,
                "checks": [{"name": n, "level": lv, "detail": d} for n, lv, d in self.checks]}


def build_cell_reports(pairs: list[tuple[str, Any]], records: dict[str, dict[str, Any]], family_stops: dict[str, str]) -> list[CellReport]:
    reports = []
    for _spec, cell in pairs:
        fam, rec = family_of(cell), records.get(cell.cell)
        if rec is None:
            why = family_stops.get(fam) or "the run wrote no record for this cell"
            reports.append(CellReport(cell.cell, fam, [("answered", FAIL, "no record: " + short(why, 200))]))
            continue
        cost = (rec.get("cost_usd") or {}).get("total")
        reports.append(CellReport(cell.cell, fam, check_record(rec, cell), {
            "status": rec.get("status"), "latency_s": rec.get("latency_s"), "cost_usd": cost, "answer_chars": len((rec.get("answer_text") or "").strip()),
            "sources": len(rec.get("sources") or []), "citations": len(rec.get("citations") or []), "searches": rec.get("search_count_logged"),
            "searches_billed": rec.get("search_count_billed"), "attempts": rec.get("attempts")}))
    return reports


OLD_JUDGE_ESTIMATE_USD = 7.0      # the estimate before the recipes were built: $3 for the judge passes plus $4 for the self-check (D35, 20 Dec)


def project_judge_cost(data: dict[str, Any], answers: int) -> dict[str, Any]:
    """The judge cost of the full run from the ONE answer the recipes were run on (real token counts when the run is live). Per answer the recipes
    make about 34 judge calls (22 recipes, three passes where a recipe has them, D51); ST-S6 (consistency over the repetitions of one question) is not in one
    answer and adds a handful of calls per question and cell. Compared with the old $7 figure only to say how far above it the real one is."""
    per = float(data.get("judge_cost_usd") or 0.0)
    total = round(per * answers, 2)
    return {"judge_calls_one_answer": data.get("judge_calls"), "judge_tokens_in_one_answer": data.get("judge_tokens_in"),
            "judge_tokens_out_one_answer": data.get("judge_tokens_out"), "judge_usd_one_answer": round(per, 4), "answers": answers,
            "judge_usd_full_run": total, "old_estimate_usd": OLD_JUDGE_ESTIMATE_USD,
            "against_old_estimate": ("below" if total < OLD_JUDGE_ESTIMATE_USD * 0.5 else "about the same" if total <= OLD_JUDGE_ESTIMATE_USD * 1.5
                                         else "above" if total <= OLD_JUDGE_ESTIMATE_USD * 2 else "much above")}


def project_time(reports: list[CellReport], cells: list[Any], questions: int, repetitions: int, *, split_oracle: bool = False,
                 limit_min: int = 120) -> dict[str, Any]:
    """The wall time of the full answers stage from this one question's latency of each cell (a single sample each, asked without contention
    when the default mode ran), with the lanes and one after another, against the time limit."""
    lat = {r.cell: float(r.facts["latency_s"]) for r in reports if isinstance(r.facts.get("latency_s"), (int, float)) and r.facts["latency_s"] > 0}
    proj = lanes_mod.project(cells, questions, repetitions, latency_by_cell=lat, split_oracle=split_oracle)
    proj["limit_min"] = limit_min
    proj["fits"] = proj["wall_s"] <= limit_min * 60
    proj["cells_measured"] = len(lat)
    return proj


def project_cost(reports: list[CellReport], estimates: dict[str, float], questions: int, repetitions: int) -> dict[str, Any]:
    """The full run from this one question: the cost of every cell that reported one, times questions times repetitions."""
    priced = [r for r in reports if isinstance(r.facts.get("cost_usd"), (int, float)) and r.facts["cost_usd"] > 0]
    one = sum(r.facts["cost_usd"] for r in priced)
    est = sum(estimates.get(r.cell, 0.0) for r in priced)
    return {"cells_priced": len(priced), "cells_not_priced": len(reports) - len(priced), "one_question_all_cells_usd": round(one, 4),
            "full_run_answers": questions * repetitions * len(reports),
            "full_run_usd_from_this_sample": round(one * questions * repetitions, 2),
            "full_run_usd_by_the_17_dec_estimate": round(est * questions * repetitions, 2)}


# ---------------------------------------------------------------------------------------------------------------------- the stages
def read_records(path: Path, run_id: str, question_id: str) -> dict[str, dict[str, Any]]:
    mine = [r for r in read_jsonl(answers_path(path)) if r.get("run_id") == run_id and r.get("question_id") == question_id]
    return {rec["cell_id"]: rec for rec in latest_rows(mine, key=lambda r: r.get("cell_id"))}      # a later line is a re-run of the same cell


def run_family(argv: list[str]) -> tuple[int, str, str]:
    """One call of the pilot runner with its output captured. Whatever it raises becomes a result: the other families still run."""
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = run_pilot.main(argv)
    except SystemExit as exc:
        rc = exc.code if isinstance(exc.code, int) else 2
    except Exception as exc:                                    # an adapter bug is a finding, not a crash of the smoke test
        rc = 99
        err.write("%s: %s\n" % (type(exc).__name__, exc))
    return int(rc or 0), redact(out.getvalue()), redact(err.getvalue())


def store_stage(out_dir: Path, run_id: str, qid: str, cells: list[Any], split_oracle: bool) -> tuple[list[Check], dict[str, Any]]:
    """The answer module checked as a whole: the file, the lanes, the index, the way the judge route reads it. Plumbing only; nothing here reads a score."""
    checks: list[Check] = []
    store = answer_store.AnswerStore(out_dir)
    raw_lines = [l for l in (store.path.read_text(encoding="utf-8").splitlines() if store.path.is_file() else []) if l.strip()]
    rows = store.rows()
    checks.append(("lines whole", PASS if len(rows) == len(raw_lines) and rows else FAIL,
                   "%d lines, %d readable%s" % (len(raw_lines), len(rows), "" if rows else " (answers.jsonl is missing or empty)")))
    mine = [r for r in store.latest() if r.get("run_id") == run_id and r.get("question_id") == qid]
    expected = {c.cell for c in cells}
    got = {str(r.get("cell_id")) for r in mine}
    checks.append(("one answer per cell", PASS if got == expected and len(mine) == len(expected) else FAIL,
                   "%d of %d cells have an answer" % (len(got & expected), len(expected)) + ("" if got >= expected else "; missing: " + ", ".join(sorted(expected - got)[:4]))))
    ids = [str(r.get("trace_id")) for r in mine]
    checks.append(("no answer written twice", PASS if len(ids) == len(set(ids)) else FAIL, "%d trace ids, %d distinct" % (len(ids), len(set(ids)))))
    events = {str(e.get("trace_id")): e for e in store.lane_events() if e.get("trace_id")}
    want = {c.cell: lanes_mod.lane_of(c, split_oracle, question_id=qid) for c in cells}          # D57: Carbon high is one lane per question
    wrong = [str(r.get("cell_id")) for r in mine if str(r.get("trace_id")) not in events
             or (events[str(r.get("trace_id"))].get("lane") not in (want.get(str(r.get("cell_id"))), lanes_mod.SERIAL_LANE))]
    checks.append(("lane of every answer", PASS if not wrong else FAIL, "every answer has a lane event in its own lane" if not wrong else "wrong or missing lane event: " + ", ".join(wrong[:4])))
    try:
        store.build_index()
        problems = store.check_index()
    except Exception as exc:                                              # an index that cannot be built is a finding, not a crash
        problems = ["%s: %s" % (type(exc).__name__, short(str(exc), 100))]
    checks.append(("index agrees with the file", PASS if not problems else FAIL, "answers.sqlite matches answers.jsonl" if not problems else "; ".join(problems)))
    groups = store.groups()
    reachable = [c for c in expected if (qid, c) in groups]
    checks.append(("judge route can read it", PASS if len(reachable) == len(got) and got else FAIL,
                   "%d (question, cell) groups, each with its repetition" % len(reachable)))
    try:
        rec = json.loads((out_dir / answer_store.RUN_FILE).read_text(encoding="utf-8"))
        done = bool(rec.get("sessions") and rec["sessions"][-1].get("finished_at"))
    except (OSError, ValueError):
        done, rec = False, {}
    checks.append(("run record", PASS if done else WARN, "run.json has a finished session" if done else "run.json is missing or the last session has not finished"))
    sheets = [x["sheet"] for x in (rec.get("sessions") or []) if isinstance(x, dict) and x.get("sheet")]
    if sheets:                                                # D46: the live sheet is a view, so a gap in it is a WARN, never a FAIL
        sent, left = sum(int(x.get("rows_pushed") or 0) for x in sheets), sum(int(x.get("rows_pending") or 0) for x in sheets)
        stopped = [str(x.get("stopped")) for x in sheets if x.get("stopped")]
        full = not stopped and not left and sent >= len(mine)
        checks.append(("live sheet", PASS if full else WARN, "%d row(s) sent for %d answer(s)" % (sent, len(mine)) if full else
                       "%d row(s) sent, %d waiting for %d answer(s)%s: send the rest with python3 -m benchmark.sheet_sync sync <run folder>" % (
                           sent, left, len(mine), " (stopped: %s)" % ", ".join(stopped) if stopped else "")))
    by_lane: dict[str, dict[str, Any]] = {}
    for r in mine:
        e = events.get(str(r.get("trace_id"))) or {}
        d = by_lane.setdefault(str(e.get("lane")), {"answers": 0, "wall_s": 0.0})
        d["answers"] += 1
        d["wall_s"] = round(d["wall_s"] + float(e.get("wall_s") or 0.0), 2)
    return checks, {"answers": len(mine), "by_lane": by_lane, "index": str(out_dir / answer_store.INDEX_FILE)}


def judge_stage(live: bool, out_dir: Path, stack: contextlib.ExitStack) -> tuple[list[Check], dict[str, Any]]:
    """The pinned judge model: listed, answers in the requested JSON form, and does reasoning_effort change anything?"""
    cfg = judge_mod.JudgeConfig().validate()
    checks: list[Check] = []
    try:
        if live:
            client, sleep = judge_mod.DeepInfraClient(judge_mod.api_key_from_env()), time.sleep
            entry = judge_mod.catalog_entry(client, cfg.model)
            if entry is None:
                return [("model listed", FAIL, "%s is not in DeepInfra's model list any more: pick another dated checkpoint" % cfg.model)], {}
            price = (entry.get("metadata") or {}).get("pricing") or {}
            checks.append(("model listed", PASS, "price per million tokens in/out %s/%s" % (price.get("input_tokens"), price.get("output_tokens"))))
        else:
            fake = stack.enter_context(FakeDeepInfraServer())
            client, sleep = judge_mod.DeepInfraClient(fake.key, fake.url), (lambda s: None)
            checks.append(("model listed", PASS, "fake server"))
        res = judge_mod.compare_effort(client, cfg, out_dir / "judge", sleep=sleep)
    except Exception as exc:
        return checks + [("judge call", FAIL, short("%s: %s" % (type(exc).__name__, exc), 200))], {}
    for label in ("with_effort", "with_none"):
        part = res[label]
        checks.append(("call (%s)" % label, PASS if part["status"] == "ok" else FAIL,
                       "status %s %s" % (part["status"], short("; ".join(part["errors"]), 120))))
        checks.append(("JSON form (%s)" % label, FAIL if part["schema_problems"] else PASS, short("; ".join(part["schema_problems"]), 120)))
        checks.append(("quotes (%s)" % label, WARN if part["quote_problems"] else PASS, short("; ".join(part["quote_problems"]), 120)))
    returned = res["with_effort"]["model_returned"]
    checks.append(("model returned", PASS if returned == cfg.model else WARN, "%s (pinned %s)" % (returned or "none", cfg.model)))
    checks.append(("effort honoured", PASS if res["honoured"] else WARN, res["verdict"]))
    cost = sum(float(res[k]["cost_usd_reported"] or res[k]["cost_usd_estimate"] or 0) for k in ("with_effort", "with_none"))
    host = host_check(res, cfg)
    try:                                                              # D56 (Lior): 32 tiny calls at once; the run's default stays at 16 workers
        par = judge_mod.parallel_check(client, cfg, out_dir / "judge" / "parallel", workers=judge_mod.PARALLEL_WORKERS, sleep=sleep)
        host["parallel"] = par
        checks.append(("host: %d calls at once" % par["workers"], PASS if par["clean"] else WARN,
                       "%d of %d ok in the requested JSON form · %d HTTP 429 · %s s a call (median %s, longest %s) · %s s for all · %s calls needed a retry · cost %.4f USD" % (
                           par["ok"], par["calls"], par["http_429"], par["latency_s_mean"], par["latency_s_median"], par["latency_s_max"], par["wall_s"],
                           par["calls_that_needed_a_retry"], par["cost_usd"])))
        cost += par["cost_usd"]
    except Exception as exc:
        checks.append(("host: %d calls at once" % judge_mod.PARALLEL_WORKERS, WARN, short("not run: %s: %s" % (type(exc).__name__, exc), 200)))
    checks.append(("host: seconds a call / HTTP 429", PASS if not host["http_429"] else WARN,
                   "%s s a call (%s) · %d HTTP 429 in %d calls · cached prompt tokens %s · no fallback host" % (
                       host["latency_s_mean"], " / ".join("%.1f" % x for x in host["latency_s"]), host["http_429"], host["calls"],
                       "not reported" if host["cached_prompt_tokens"] is None else host["cached_prompt_tokens"])))
    return checks, {"verdict_effort": res["verdict"], "reasoning_tokens": res["reasoning_tokens"], "cost_usd": round(cost, 6),
                    "latency_s": [res[k]["latency_s"] for k in ("with_effort", "with_none")], "host_check": host}


def host_check(res: dict[str, Any], cfg: judge_mod.JudgeConfig) -> dict[str, Any]:
    """D51 item 7: how the judge host behaved in the two smoke calls, as plain facts for the report and the preflight: the model it sent back against
    the pinned name, whether the effort setting and the strict JSON form held, seconds a call, HTTP 429s, cached prompt tokens (None when the usage
    block carries no count). There is no fallback host: if this host does not answer as pinned, the run stops."""
    parts = [res[k] for k in ("with_effort", "with_none")]
    lat = [float(x["latency_s"] or 0.0) for x in parts]
    cached = [((x.get("usage") or {}).get("prompt_tokens_details") or {}).get("cached_tokens") for x in parts]
    return {"pinned": cfg.model, "model_returned": res["with_effort"]["model_returned"], "model_returned_is_pinned": res["with_effort"]["model_returned"] == cfg.model,
            "effort": cfg.reasoning_effort, "effort_honoured": bool(res["honoured"]), "structured": cfg.structured,
            "strict_json_ok": not any(x["schema_problems"] for x in parts) and all(x["status"] == "ok" for x in parts),
            "calls": len(parts), "latency_s": lat, "latency_s_mean": round(sum(lat) / len(lat), 2) if lat else None,
            "http_429": sum(1 for x in parts for e in (x.get("errors") or []) if "429" in str(e)),
            "cached_prompt_tokens": None if all(c is None for c in cached) else sum(int(c or 0) for c in cached), "fallback_host": "none"}


def pick_answer(records: dict[str, dict[str, Any]]) -> Optional[dict[str, Any]]:
    """The answer the recipes are tried on: a model cell's, with sources if possible; otherwise any answer with text."""
    ok = [r for r in records.values() if r.get("status") == "ok" and (r.get("answer_text") or "").strip()]
    ok.sort(key=lambda r: (r.get("arm") == "meatcode", not r.get("sources"), r.get("cell_id")))
    return ok[0] if ok else None


def shared_prefix_check(inp: recipes.AnswerInputs) -> tuple[str, str]:
    """D51 item 3: the text every judged recipe starts with (the preamble as the system message, then the question and the answer) is byte-identical across
    the recipes of one answer, so the host's prefix cache can reuse it. -> (level, detail)."""
    systems, users, n = set(), set(), 0
    block = recipes.shared_block(inp)
    for param in recipes.PER_ANSWER:
        r = recipes.RECIPES[param]
        if r.shape == "code" or not r.applies(inp)[0]:
            continue
        if (r.needs_persona and not inp.persona.strip()) or (r.needs_source_text and not inp.has_source_text):
            continue
        system, user = r.build(inp, "forward", "smoke")
        systems.add(system)
        users.add(user[:len(block)])
        if not user.startswith(block):
            return FAIL, "%s does not start with the shared question-and-answer block" % param
        n += 1
    if not n:
        return WARN, "no judged recipe could run on this answer"
    return (PASS, "%d recipes start with the same %d characters (preamble + question + answer)" % (n, len(block))) if len(systems) == 1 and len(users) == 1 else \
        (FAIL, "the start of the prompts differs between recipes (%d system texts, %d openings)" % (len(systems), len(users)))


def score_stage(live: bool, out_dir: Path, stack: contextlib.ExitStack, rec: Optional[dict[str, Any]], *, question: str, qtype: str,
                persona: str, run_id: str) -> tuple[list[Check], dict[str, Any]]:
    """The recipes on one real answer: every draft judge prompt meets the real judge once. Plumbing only: no score is judged."""
    if rec is None:
        return [("answer to score", FAIL, "no answer was recorded, so there is nothing to score")], {}
    cfg = judge_mod.JudgeConfig().validate()
    try:
        if live:
            client, sleep = judge_mod.DeepInfraClient(judge_mod.api_key_from_env()), time.sleep
        else:
            fake = stack.enter_context(FakeDeepInfraServer(reply=schema_reply))
            client, sleep = judge_mod.DeepInfraClient(fake.key, fake.url), (lambda s: None)
        judge = judge_mod.Judge(client, cfg, out_dir / "score" / "raw", sleep=sleep)
        sources = tuple(recipes.SourceView(str(i + 1), s.get("url", ""), s.get("title", "")) for i, s in enumerate(rec.get("sources") or []))
        inp = recipes.AnswerInputs(question=question, answer=model_note.body(cite_view.marked_text(rec)), qtype=qtype, sources=sources, persona=persona,
                                   trace_id=str(rec.get("trace_id") or ""))
        res = recipes.score_answer(judge, inp, run_id=run_id)
    except Exception as exc:
        return [("recipes", FAIL, short("%s: %s" % (type(exc).__name__, exc), 200))], {}
    by = {}
    for r in res.results:
        by.setdefault(r.status, []).append(r.param)
    chk = res.checks
    flips = sum(len((a or {}).get("flipped") or []) for a in chk["pass_agreement"].values())
    cost = sum(j.spent_usd() for r in res.results for j in r.judge_records)
    jrows = [j.to_json() for r in res.results for j in r.judge_records]
    host = score_run.host_stats(jrows)
    marked = {p: f for p, f in res.flags.items() if f}
    tok = lambda j, k: int(((j.usage or {}).get(k)) or 0)      # noqa: E731
    calls_n = sum(len(r.judge_records) for r in res.results)
    tok_in = sum(tok(j, "prompt_tokens") for r in res.results for j in r.judge_records)
    tok_out = sum(tok(j, "completion_tokens") for r in res.results for j in r.judge_records)
    checks: list[Check] = [
        ("recipes run", PASS, "%d recipes: %s" % (len(res.results), ", ".join("%d %s" % (len(v), k) for k, v in sorted(by.items())))),
        ("judge calls", PASS if chk["calls_not_ok"] == 0 else FAIL, "%d calls, %d not ok" % (chk["judge_calls"], chk["calls_not_ok"])),
        ("JSON form", FAIL if chk["schema_problems"] else PASS, "%d schema problem(s)" % chk["schema_problems"]),
        ("quotes", WARN if chk["quote_problems"] else PASS, "%d quote(s) not found in the answer" % chk["quote_problems"]),
        ("three passes", WARN if flips else PASS, "%d flipped verdict(s) between the forward, reversed and shuffled readings" % flips),
        ("marks", PASS, "%d of %d recipe score(s) carry a mark: %s" % (len(marked), len(res.results), ", ".join(
            "%s %s" % (p, "/".join(sorted(f))) for p, f in sorted(marked.items())) or "none")),
        ("shared prefix", *shared_prefix_check(inp)),
        ("judge host", PASS if not host["http_429"] else WARN, "%s s a call (median %s, p95 %s) · %d HTTP 429 in %d requests · model returned %s" % (
            host["latency_s_mean"], host["latency_s_median"], host["latency_s_p95"], host["http_429"], host["requests_made"], json.dumps(host["model_returned"]))),
        ("cached tokens", PASS, "not reported by the host (the usage block has no cached-token count)" if host["cached_prompt_tokens"] is None else
         "%d of %d prompt tokens read from the cache (%s)" % (host["cached_prompt_tokens"], host["prompt_tokens"], host["cached_share"]))]
    failed = by.get("failed", [])
    checks.append(("failed recipes", FAIL if failed else PASS, ", ".join(failed) or "none"))
    (out_dir / "score").mkdir(parents=True, exist_ok=True)
    (out_dir / "score" / "score_check.json").write_text(json.dumps(
        {"cell": rec.get("cell_id"), "scores": res.scores, "unscorable": res.unscorable, "notes": res.notes, "checks": chk}, indent=1, default=str), encoding="utf-8")
    return checks, {"cell_scored": rec.get("cell_id"), "statuses": by, "judge_cost_usd": round(cost, 6), "judge_calls": calls_n, "judge_tokens_in": tok_in,
                    "judge_tokens_out": tok_out, "unscorable_now": sorted(res.unscorable), "judge_asks": chk.get("judge_asks"), "judge_host": host,
                    "recipes_marked": sorted(marked)}


# -------------------------------------------------------------------------------------------------------------------------- main
def pick_question(path: Optional[str], question_id: Optional[str]) -> dict[str, Any]:
    if not path:
        return {"id": "sample-q1", "text": "Synthetic sample question 1.", "class": "answerable"}
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        raise ValueError("the questions file is empty")
    if question_id is None:
        return rows[0]
    for row in rows:
        if str(row.get("id")) == question_id:
            return row
    raise ValueError("no question with id %r in the file (ids: %s)" % (question_id, ", ".join(str(r.get("id")) for r in rows)))


def print_report(reports: list[CellReport], stages: dict[str, tuple[list[Check], dict[str, Any]]], projection: dict[str, Any], *, dry: bool) -> None:
    print("\n%-40s %-6s %-9s %6s %5s %5s %8s %7s" % ("cell", "result", "status", "chars", "srcs", "cites", "cost", "time"))
    for r in reports:
        f = r.facts
        print("%-40s %-6s %-9s %6s %5s %5s %8s %6.1fs" % (r.cell, r.verdict, f.get("status") or "-", f.get("answer_chars", "-"), f.get("sources", "-"),
                                                          f.get("citations", "-"), "$%.3f" % f["cost_usd"] if f.get("cost_usd") else "-", f.get("latency_s") or 0))
        for name, level, detail in r.checks:
            if level != PASS:
                print("    %-5s %s: %s" % (level, name, detail))
    for name, (checks, data) in stages.items():
        print("\n%s stage: %s" % (name, verdict_of(checks)))
        for cname, level, detail in checks:
            if level != PASS or name == "judge":
                print("    %-5s %s%s" % (level, cname, (": " + detail) if detail else ""))
        if data:
            print("    " + short(json.dumps(data, default=str), 300))
    p = projection
    print("\nFull run projected from this one question%s: %d answers, about $%.2f (the 17 Dec estimate for the same cells: $%.2f); %d cell(s) had no cost%s" % (
        " (DRY RUN: synthetic numbers)" if dry else "", p["full_run_answers"], p["full_run_usd_from_this_sample"],
        p["full_run_usd_by_the_17_dec_estimate"], p["cells_not_priced"], "" if p["cells_priced"] else " (no cell reported a cost)"))
    tp = p.get("time")
    if tp:
        print("Answers stage projected from this one question%s: with lanes about %s (one after another about %s) · latencies %d of %d cells measured · limit %d min: %s" % (
            " (DRY RUN: synthetic numbers)" if dry else "", lanes_mod.fmt_duration(tp["wall_s"]), lanes_mod.fmt_duration(tp["serial_s"]), tp["cells_measured"],
            sum(len(r["cells"]) for r in tp["lanes"]), tp["limit_min"], "within" if tp["fits"] else "OVER"))
        print("    " + " · ".join("%s %s" % (r["lane"], lanes_mod.fmt_duration(r["est_s"])) for r in tp["lanes"]))
    jp = p.get("judge")
    if jp:
        print("Judge cost projected from the one scored answer%s: %s calls, %s tokens in / %s out, $%.4f -> %d answers about $%.2f; the old estimate was $%.0f ($3 judge + $4 self-check): %s" % (
            " (DRY RUN: synthetic numbers)" if dry else "", jp["judge_calls_one_answer"], jp["judge_tokens_in_one_answer"], jp["judge_tokens_out_one_answer"],
            jp["judge_usd_one_answer"], jp["answers"], jp["judge_usd_full_run"], jp["old_estimate_usd"], jp["against_old_estimate"]))


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-id", default=datetime.now(timezone.utc).strftime("bm-smoke-%Y%m%d-%H%M"))
    ap.add_argument("--questions", help="private JSONL file of {id, text, ...}; without it a synthetic question is used (dry run only)")
    ap.add_argument("--question-id", help="the question to ask (default: the first in the file)")
    ap.add_argument("--system-file", help="persona prompt text file (private)")
    ap.add_argument("--cells", default=None, help="default: the cells of run 1 (D60); a live test without the local Oracle's run file leaves the three MeatCODE cells out")
    ap.add_argument("--only", help="comma list of %s (default: all)" % ", ".join(STAGES))
    ap.add_argument("--score", action="store_true", help="also run the scoring recipes on one answer (needs the judge key)")
    ap.add_argument("--qtype", help="question type for --score (default: the first of the question's own `types`, else AP for an answerable question, TRAP for a trap)")
    ap.add_argument("--live", action="store_true", help="call the real APIs (costs money)")
    ap.add_argument("--confirm-spend", action="store_true", help="required together with --live")
    ap.add_argument("--langfuse", action="store_true", help="also trace to Langfuse (off by default: the Langfuse project is still an open item)")
    ap.add_argument("--out", help="output directory (default data/benchmark/runs/<run-id>)")
    ap.add_argument("--oracle-env", default=str(run_pilot.DEFAULT_ENV_FILE))
    ap.add_argument("--deny-file")
    ap.add_argument("--mode", choices=("families", "together"), default="families",
                    help="families (default): one family at a time, a stop in one never hides the others; together: every cell in ONE call, all lanes at the same time (needs the Oracle)")
    ap.add_argument("--split-oracle", action="store_true", help="the graph cell on its own lane (as the full run would with --split-oracle)")
    ap.add_argument("--sheet", choices=("auto", "on", "off"), default="auto",
                    help="the live Google Sheet, as in run_pilot: auto = on for a live run when BENCHMARK_SHEET_ID is set; on = also for a dry run (the fake answers "
                         "become rows in two tabs named after --run-id, so give the dry run its own id) and the test stops before the first answer if the sheet "
                         "does not work; off = never")
    ap.add_argument("--time-limit-min", type=int, default=120, help="the limit the projected answers time is compared with")
    ap.add_argument("--full-questions", type=int, default=5, help="questions of the full run, for the projection (D113: 5; D90 had 7)")
    ap.add_argument("--full-repetitions", type=int, default=3, help="repetitions of the full run, for the projection (D33: 3)")
    args = ap.parse_args(argv)

    if args.live and not args.confirm_spend:
        sys.stderr.write("Refusing to call the live APIs without --confirm-spend.\n")
        return 2
    if args.live and not args.questions:
        sys.stderr.write("--live needs --questions (a private JSONL file).\n")
        return 2
    only = [s.strip() for s in args.only.split(",") if s.strip()] if args.only else list(STAGES)
    if any(s not in STAGES for s in only):
        sys.stderr.write("--only takes: %s\n" % ", ".join(STAGES))
        return 2
    if args.cells is None:
        args.cells = default_cells(args.live, Path(args.oracle_env), only)
    if args.score and "judge" not in only:
        sys.stderr.write("--score needs the judge stage (the recipes run on the judge).\n")
        return 2
    try:
        question = pick_question(args.questions, args.question_id)
        specs = [s.strip() for s in args.cells.split(",") if s.strip()]
        pairs = list(zip(specs, run_pilot.parse_cells(",".join(specs))))
    except (ValueError, OSError, KeyError) as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2
    qid, families = str(question["id"]), [f for f in ALL_FAMILIES if f in only and any(family_of(c) == f for _, c in pairs)]
    chosen = [c for _, c in pairs if family_of(c) in families]
    types = [t for t in (question.get("types") or []) if t]
    qtype = args.qtype or (str(types[0]) if types else "TRAP" if str(question.get("class", "")).lower() == "trap" else "AP")      # D91: a question that carries its types (inv-17: PRAC) is scored as that type, so QL-S5 and ST-B7 run
    out_dir = (Path(args.out) if args.out else run_pilot.REPO / "data" / "benchmark" / "runs" / args.run_id).resolve()
    estimates = {c.cell: run_pilot.estimate(c) for _, c in pairs}
    print("%s · smoke run %s · question %s · adapters: %s%s%s · live cost estimate about $%.2f (assumed sizes) · out %s" % (
        "LIVE" if args.live else "DRY RUN (fake servers)", args.run_id, qid, ", ".join(families) or "none",
        " + judge" if "judge" in only else "", " + recipes" if args.score else "", sum(estimates[c.cell] for c in chosen), out_dir))

    if args.live:
        report = run_pilot.env_report(chosen, langfuse=args.langfuse, judge="judge" in only, oracle_env=Path(args.oracle_env))
        missing = [n for n, ok in report if not ok]
        for name, ok in report:
            print("  %s  %s" % ("set    " if ok else "MISSING", name))
        if missing:
            sys.stderr.write("STOPPED before any call: %d environment name(s) missing (see the list above). Fill benchmark/private/benchmark_keys.env, "
                             "source it, and run again; pass --only to test a part.\n" % len(missing))
            return 2

    out_dir.mkdir(parents=True, exist_ok=True)
    qfile = out_dir / "question.jsonl"
    qrow = {"id": qid, "text": question["text"], **({"class": str(question["class"])} if question.get("class") else {}),
            **({"types": question["types"]} if question.get("types") else {})}                  # the class label too (smoke test 3: the Langfuse trace had an empty question class); D62: and the types, so the sheet shows the question type
    qfile.write_text(json.dumps(qrow, ensure_ascii=False) + "\n", encoding="utf-8")
    system_text = Path(args.system_file).read_text(encoding="utf-8") if args.system_file else ""
    stops: dict[str, str] = {}
    groups = [("all", [s for s, c in pairs if family_of(c) in families])] if args.mode == "together" else \
        [(fam, [s for s, c in pairs if family_of(c) == fam]) for fam in families]
    for fam, fam_specs in groups:
        argv_f = ["--run-id", args.run_id, "--cells", ",".join(fam_specs), "--questions", str(qfile), "--out", str(out_dir),
                  "--max-answers", str(len(fam_specs)), "--oracle-env", args.oracle_env, "--lanes", "auto", "--retry-cooldown", "5"]
        argv_f += ["--split-oracle"] if args.split_oracle else []
        argv_f += ["--system-file", args.system_file] if args.system_file else []
        argv_f += ["--live", "--confirm-spend"] if args.live else []
        argv_f += [] if args.langfuse else ["--no-langfuse"]
        argv_f += ["--deny-file", args.deny_file] if args.deny_file else []
        argv_f += ["--sheet", args.sheet]
        rc, out, err = run_family(argv_f)
        (out_dir / ("smoke_%s.log" % fam)).write_text(out + (("\n--- stderr ---\n" + err) if err else ""), encoding="utf-8")
        print("  %-9s exit %d · %d cell(s)" % (fam, rc, len(fam_specs)))
        if rc != 0:
            why = (err.strip().splitlines() or out.strip().splitlines() or ["the runner stopped with exit %d" % rc])[-1]
            for f in (families if fam == "all" else [fam]):
                stops[f] = why

    records = read_records(out_dir / "answers.jsonl", args.run_id, qid)
    reports = build_cell_reports([(s, c) for s, c in pairs if family_of(c) in families], records, stops)
    stages: dict[str, tuple[list[Check], dict[str, Any]]] = {}
    with contextlib.ExitStack() as stack:
        if "judge" in only:
            stages["judge"] = judge_stage(args.live, out_dir, stack)
        if args.score:
            stages["recipes"] = score_stage(args.live, out_dir, stack, pick_answer(records), question=str(question["text"]), qtype=qtype,
                                            persona=system_text, run_id=args.run_id)
    if families and (out_dir / answer_store.ANSWERS_FILE).is_file():
        stages["store"] = store_stage(out_dir, args.run_id, qid, chosen, args.split_oracle)
    projection = project_cost(reports, estimates, args.full_questions, args.full_repetitions)
    projection["time"] = project_time(reports, [c for _, c in pairs], args.full_questions, args.full_repetitions, split_oracle=args.split_oracle,
                                      limit_min=args.time_limit_min)
    if "recipes" in stages and stages["recipes"][1].get("judge_calls"):
        projection["judge"] = project_judge_cost(stages["recipes"][1], projection["full_run_answers"])
    overall = verdict_of([c for r in reports for c in r.checks] + [c for ch, _ in stages.values() for c in ch])
    print_report(reports, stages, projection, dry=not args.live)
    (out_dir / "smoke_report.json").write_text(json.dumps({
        "run_id": args.run_id, "mode": "live" if args.live else "dry", "question_id": qid, "question_type_for_scoring": qtype,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "verdict": overall,
        "cells": [r.to_json() for r in reports],
        "stages": {k: {"verdict": verdict_of(ch), "checks": [{"name": n, "level": lv, "detail": d} for n, lv, d in ch], "data": data}
                   for k, (ch, data) in stages.items()},
        "projection": projection}, indent=1, default=str), encoding="utf-8")
    n_fail = sum(1 for r in reports for _, lv, _ in r.checks if lv == FAIL) + sum(1 for ch, _ in stages.values() for _, lv, _ in ch if lv == FAIL)
    n_warn = sum(1 for r in reports for _, lv, _ in r.checks if lv == WARN) + sum(1 for ch, _ in stages.values() for _, lv, _ in ch if lv == WARN)
    print("\nSMOKE RESULT: %s · %d FAIL, %d warn · report %s" % (overall, n_fail, n_warn, out_dir / "smoke_report.json"))
    return 1 if overall == FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
