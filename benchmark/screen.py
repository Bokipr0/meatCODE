# Last updated: 2026-12-23 00:01 UTC · Claude (Sonnet 5.5, advisory 2) · merge-terms --record (the merge written down) · earlier 2026-12-23 00:01 UTC · Claude (Sonnet 5.5, advisory 2) · D111: merge-terms (one keyword folder from several earlier ones, matched by question text hash) · earlier 2026-12-22 23:48 UTC · Claude (Sonnet 5.5, advisory 2) · the report prints the types of the passing questions and the human-step sentence · earlier 2026-12-22 23:45 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: D99 screening test of the answerable run-1 questions: prepare (terms), retrieval check of the improved graph cell, focused scoring, pass-rule report
"""D99: the SCREENING TEST of the answerable questions of run 1 (Lior, 22 Dec 2026). Code only, and public text: no question id, text, term or per-question
count appears here or in its tests. Everything about the questions is read from the private files at run time, and the report is written inside the
run folder (`data/`, git-ignored).

What the screen is: its own run folder (never ranked, never part of run 1), the classic full corpus cell, the classic partial corpus cell and the server
graph cell, one repetition, the run-1 shared prompt; answers by `full_run answers`, the judge asked ONLY about what the pass rule needs (QL-B1 and QN-S3,
through `score_run --params`, D106), plus a retrieval-only look at the improved local graph cell. Nothing here ranks cells or touches a weight.

The pass rule (written before the test; thresholds are never lowered silently). A question passes when, on EACH of the cells:
  * at least 4 sources were returned and at least 3 of them cited,
  * QL-B1 passes (the answer does not say the question is not covered; counted as passed when more than half of the judge's passes passed, the value is shown),
  * QN-S3 (relevance of the shown sources) is at least 60,
  * at most 1 returned source is one of the papers held back from the partial cell (matched by normalised DOI against the private manifest).
A question that fails ONLY on the server graph cell is listed apart for Lior, not dropped. A question whose `status` in the questions file says `extra` is the NAMED
EXCEPTION: it enters only if it passes, and the report names it. If fewer questions pass than were screened, the report says to ask Lior.
The improved-cell retrieval rule (free of any answer call): at least 4 distinct papers in the kept passages and at most 1 of them held back; a question that fails
only there is reported to Lior, not dropped.

    python3 -m benchmark.screen prepare   --questions <file> --from-run <earlier run folder with condenser/> --run-dir <screen run folder>
    python3 -m benchmark.screen merge-terms --questions <file> --from <folder> [--from <folder> ...] --out <folder>      # D111: one keyword folder for run 1
    python3 -m benchmark.screen retrieval --candidates <file> --terms-dir <folder of keyword files> --manifest <file> --out <json> [--live]
    python3 -m benchmark.screen score     --run-dir <screen run folder> --questions <file> [--live --confirm-spend] [--max-cost 1.0]
    python3 -m benchmark.screen report    --run-dir <screen run folder> --questions <file> [--manifest <file>] [--retrieval <json>]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from . import condenser as condenser_mod
from .run_check import doi_from_url, normalise_doi

PARAMS = ("QL-B1", "QN-S3")                    # the only parameters the screen asks the judge about
MIN_RETURNED = 4
MIN_CITED = 3
MIN_RELEVANCE = 60.0                           # QN-S3
QLB1_PASS_AT = 50.0                            # QL-B1 is the share of the judge's passes that passed: more than half = passed
MAX_HELD_BACK = 1
RETRIEVAL_MIN_PAPERS = 4
RETRIEVAL_MAX_HELD_BACK = 1
EXCEPTION_WORD = "extra"                       # a question whose status says it was added as an extra candidate is the named exception
REPORT_NAME = "screen_report.md"
RETRIEVAL_NAME = "screen_retrieval.json"
FOCUS_DIR = "scoring-focus"


class ScreenError(Exception):
    """A clear reason the screen cannot go on. Never holds question or answer text."""


# ---------------------------------------------------------------------------------------------------------------------- files
def read_jsonl(path: Any) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.is_file():
        raise ScreenError("%s is missing" % p)
    rows = []
    for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError:
                raise ScreenError("%s line %d is not JSON" % (p.name, n)) from None
    return rows


def load_questions(path: Any) -> list[dict[str, Any]]:
    rows = read_jsonl(path)
    if not rows or any(not isinstance(r, dict) or not r.get("id") or not r.get("text") for r in rows):
        raise ScreenError("%s must hold one JSON object per line with an id and a text" % Path(path).name)
    return rows


def is_exception(question: dict[str, Any]) -> bool:
    return EXCEPTION_WORD in str(question.get("status") or "").lower()


def load_held_back(manifest: Optional[Any]) -> set[str]:
    """The normalised DOIs of the papers held back from the partial cell (read from the private manifest; nothing else is used). No manifest: an empty set."""
    if not manifest or not Path(manifest).is_file():
        return set()
    data = json.loads(Path(manifest).read_text(encoding="utf-8"))
    return {normalise_doi(p.get("doi")) for p in data.get("papers", []) if isinstance(p, dict) and p.get("excluded") is True and p.get("doi")}


# ---------------------------------------------------------------------------------------------------------------------- terms
def prepare_terms(questions: Sequence[dict[str, Any]], from_run: Any, run_dir: Any) -> dict[str, list[str]]:
    """Copy the keyword files of the earlier run folder (its `condenser/`) into the screen's run folder, for exactly the questions of `questions`. The answers stage
    then reads them as its cache: no model call. Returns {copied, present, missing, stale}: `stale` = a file made for another text of the question. A frozen
    folder on either side is refused (frozen and fresh keyword files are never mixed)."""
    src_dir = Path(from_run) / condenser_mod.CACHE_SUBDIR
    dst_dir = Path(run_dir) / condenser_mod.CACHE_SUBDIR
    for d in (src_dir, dst_dir):
        if (d / condenser_mod.FROZEN_MANIFEST).exists():
            raise ScreenError("a frozen keyword folder is not used for the screen (%s)" % d)
    out: dict[str, list[str]] = {"copied": [], "present": [], "missing": [], "stale": []}
    for q in questions:
        qid, name = str(q["id"]), condenser_mod._file_name(q["id"])
        src, dst = src_dir / name, dst_dir / name
        have = dst if dst.is_file() else (src if src.is_file() else None)
        if have is None:
            out["missing"].append(qid)
            continue
        try:
            data = json.loads(have.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            out["stale"].append(qid)
            continue
        if data.get("question_sha256") != condenser_mod.sha256_text(str(q["text"])):
            out["stale"].append(qid)
            continue
        if dst.is_file():
            if src.is_file() and dst.read_bytes() != src.read_bytes():
                raise ScreenError("a keyword file of the screen's run folder differs from the earlier run's (%s): use a new run id" % name)
            out["present"].append(qid)
            continue
        dst_dir.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".tmp")
        tmp.write_bytes(src.read_bytes())
        os.replace(tmp, dst)
        out["copied"].append(qid)
    return out


def terms_of(terms_dir: Any, question_id: str) -> list[str]:
    path = Path(terms_dir) / condenser_mod._file_name(question_id)
    if not path.is_file():
        return []
    try:
        return [str(t) for t in json.loads(path.read_text(encoding="utf-8")).get("terms") or []]
    except (OSError, ValueError):
        return []


def merge_terms(questions: Sequence[dict[str, Any]], sources: Sequence[Any], out_dir: Any) -> dict[str, Any]:
    """D111: one keyword folder for run 1 made from several earlier ones. For each question the FIRST source folder that holds a file made for exactly this question text
    (question_sha256) wins; the file is copied into `out_dir` unchanged, ready for `condenser freeze --from`. Returns {from_source: [count per source folder], missing: [ids],
    stale: [ids with a file of another text in some folder and no good one anywhere]}. Ids are returned for the caller's console only; the counts are what is printed."""
    out = Path(out_dir)
    counts = [0] * len(sources)
    chosen_by: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    stale: list[str] = []
    for q in questions:
        qid, name, want = str(q["id"]), condenser_mod._file_name(q["id"]), condenser_mod.sha256_text(str(q["text"]))
        chosen, saw_stale = None, False
        for i, folder in enumerate(sources):
            path = Path(folder) / name
            if not path.is_file():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                saw_stale = True
                continue
            if data.get("question_sha256") == want:
                chosen = (i, path)
                break
            saw_stale = True
        if chosen is None:
            (stale if saw_stale else missing).append(qid)
            continue
        counts[chosen[0]] += 1
        chosen_by[qid] = {"source_index": chosen[0], "file_sha256": condenser_mod.sha256_text(chosen[1].read_text(encoding="utf-8"))}
        dst = out / name
        out.mkdir(parents=True, exist_ok=True)
        if not dst.is_file() or dst.read_bytes() != chosen[1].read_bytes():
            tmp = dst.with_suffix(".tmp")
            tmp.write_bytes(chosen[1].read_bytes())
            os.replace(tmp, dst)
    return {"from_source": counts, "missing": missing, "stale": stale, "chosen": chosen_by}


# ---------------------------------------------------------------------------------------------------------------------- the improved cell's retrieval
def retrieval_rows(candidates: Sequence[dict[str, Any]], terms_dir: Any, retriever: Any, resolver: Any, held: set[str],
                   progress: Optional[Callable[[dict[str, Any]], None]] = None) -> list[dict[str, Any]]:
    """The retrieval of the plain local graph cell (what the improved cell retrieves with), for each candidate, with its keyword terms: how many distinct papers the
    kept passages come from and how many of them are held back. No answer is written. `retriever.retrieve(question, terms)` and `resolver` are the ones of graph_local."""
    from .graph_local import group_by_paper
    rows = []
    for q in candidates:
        qid = str(q["id"])
        terms = terms_of(terms_dir, qid)
        row: dict[str, Any] = {"question_id": qid, "terms": len(terms)}
        if not terms:
            row.update(papers=0, held_back=0, passes=False, problem="no keyword file for this question")
        else:
            try:
                got = retriever.retrieve(str(q["text"]), terms)
                papers = group_by_paper(got.chunks, resolver)
            except Exception as exc:                                          # a failed retrieval is a row, never a stop
                row.update(papers=0, held_back=0, passes=False, problem="retrieval failed (%s)" % type(exc).__name__)
            else:
                held_n = sum(1 for p in papers.values() if normalise_doi(p.get("doi") or "") in held)
                why = (["%d distinct papers (need %d)" % (len(papers), RETRIEVAL_MIN_PAPERS)] if len(papers) < RETRIEVAL_MIN_PAPERS else []) + (
                    ["%d held back (at most %d)" % (held_n, RETRIEVAL_MAX_HELD_BACK)] if held_n > RETRIEVAL_MAX_HELD_BACK else [])
                row.update(papers=len(papers), held_back=held_n, unlisted=sum(1 for p in papers.values() if p.get("synthetic")), passes=not why,
                           problem="; ".join(why))
        rows.append(row)
        if progress:
            progress(row)
    return rows


def live_parts(environ: Optional[dict[str, str]] = None, connect: Optional[Callable[..., Any]] = None, tools: Optional[Any] = None) -> tuple[Any, Any]:
    """(retriever, resolver) of the local graph cell on the real stores, read-only, built like `run_pilot.build_graph_adapter` does it. The addresses come from the
    environment of the window (never printed); a missing name stops with the NAME only."""
    from . import deepinfra_adapter, graph_local
    from .run_pilot import VendorError, _read_only_connection
    env = os.environ if environ is None else environ
    for name in (graph_local.ENV_GRAPH_DSN, graph_local.ENV_SOURCES_DSN):
        if not (env.get(name) or "").strip():
            raise ScreenError("%s is not set in the environment (the graph cell reads that database read-only)." % name)
    try:
        real_tools = tools if tools is not None else graph_local.DeepInfraTools(deepinfra_adapter.api_key_from_env(env))
        open_conn = connect or _read_only_connection
        store = graph_local.PgGraphStore(lambda: open_conn(env[graph_local.ENV_GRAPH_DSN], "graph store"))
        sources = open_conn(env[graph_local.ENV_SOURCES_DSN], "sources database")
        try:
            by_hash, by_id = graph_local.source_maps(sources)
        finally:
            try:
                sources.close()
            except Exception:
                pass
        unlisted = graph_local.load_unlisted(env)
    except (VendorError, graph_local.GraphError) as exc:
        raise ScreenError(str(exc)) from None
    return graph_local.GraphRetriever(store, real_tools), graph_local.PaperResolver(by_hash, by_id, store.title_of, unlisted=unlisted)


# ---------------------------------------------------------------------------------------------------------------------- the pass rule
def is_server_graph(cell: str) -> bool:
    """The server graph cell (`meatcode:meatcode:graph:<level>`), not the local ones."""
    parts = str(cell).split(":")
    return len(parts) >= 3 and parts[2] == "graph"


def answers_by_key(path: Any) -> dict[tuple[str, str], dict[str, Any]]:
    """(question id, cell id) -> the answer record of the lowest repetition present; the last line of a (cell, question, repetition) wins."""
    last: dict[tuple[str, str, int], dict[str, Any]] = {}
    for r in read_jsonl(path):
        last[(str(r.get("question_id")), str(r.get("cell_id")), int(r.get("repetition") or 1))] = r
    first: dict[tuple[str, str], tuple[int, dict[str, Any]]] = {}
    for (q, c, rep), r in last.items():
        if (q, c) not in first or rep < first[(q, c)][0]:
            first[(q, c)] = (rep, r)
    return {k: v[1] for k, v in first.items()}


def facts_of(rec: dict[str, Any], held: set[str]) -> dict[str, Any]:
    sources = [s for s in (rec.get("sources") or []) if isinstance(s, dict)]
    held_n = sum(1 for s in sources if normalise_doi(s.get("doi") or doi_from_url(str(s.get("url") or "")) or "") in held)
    return {"status": rec.get("status"), "returned": len(sources), "cited": sum(1 for s in sources if s.get("cited")), "held_back": held_n,
            "cost_usd": float((rec.get("cost_usd") or {}).get("total") or 0.0), "trace_id": rec.get("trace_id")}


def scores_by_key(path: Any) -> dict[tuple[str, str], dict[str, Optional[float]]]:
    out: dict[tuple[str, str], tuple[int, dict[str, Optional[float]]]] = {}
    p = Path(path)
    if not p.is_file():
        return {}
    for r in read_jsonl(p):
        key, rep = (str(r.get("question_id")), str(r.get("cell"))), int(r.get("repetition") or 1)
        if key not in out or rep < out[key][0]:
            out[key] = (rep, {k: (None if (r.get("scores") or {}).get(k) is None else float(r["scores"][k])) for k in PARAMS})
    return {k: v[1] for k, v in out.items()}


def cell_verdict(facts: Optional[dict[str, Any]], scores: Optional[dict[str, Optional[float]]]) -> dict[str, Any]:
    """One (question, cell): the numbers and the reasons it does not pass (an empty list = passes)."""
    if facts is None:
        return {"passes": False, "problems": ["no answer record"], "returned": None, "cited": None, "held_back": None, "QL-B1": None, "QN-S3": None}
    problems: list[str] = []
    if facts["status"] != "ok":
        problems.append("answer status %s" % facts["status"])
    if facts["returned"] < MIN_RETURNED:
        problems.append("%d returned (need %d)" % (facts["returned"], MIN_RETURNED))
    if facts["cited"] < MIN_CITED:
        problems.append("%d cited (need %d)" % (facts["cited"], MIN_CITED))
    if facts["held_back"] > MAX_HELD_BACK:
        problems.append("%d held-back papers returned (at most %d)" % (facts["held_back"], MAX_HELD_BACK))
    s = scores or {}
    qlb1, qns3 = s.get("QL-B1"), s.get("QN-S3")
    if qlb1 is None:
        problems.append("QL-B1 not scored")
    elif qlb1 < QLB1_PASS_AT:
        problems.append("QL-B1 failed (%.0f)" % qlb1)
    if qns3 is None:
        problems.append("QN-S3 not scored")
    elif qns3 < MIN_RELEVANCE:
        problems.append("QN-S3 %.1f (need %d)" % (qns3, MIN_RELEVANCE))
    return {"passes": not problems, "problems": problems, "returned": facts["returned"], "cited": facts["cited"], "held_back": facts["held_back"],
            "QL-B1": qlb1, "QN-S3": qns3}


def evaluate(questions: Sequence[dict[str, Any]], cells: Sequence[str], answers: dict[tuple[str, str], dict[str, Any]],
             scores: dict[tuple[str, str], dict[str, Optional[float]]], held: set[str]) -> list[dict[str, Any]]:
    out = []
    for q in questions:
        qid = str(q["id"])
        per = {c: cell_verdict(facts_of(answers[(qid, c)], held) if (qid, c) in answers else None, scores.get((qid, c))) for c in cells}
        failing = [c for c, v in per.items() if not v["passes"]]
        out.append({"question_id": qid, "cells": per, "passes": not failing, "failing_cells": failing, "exception": is_exception(q),
                    "only_server_graph_fails": bool(failing) and all(is_server_graph(c) for c in failing)})
    return out


# ---------------------------------------------------------------------------------------------------------------------- the report
def _num(v: Any, fmt: str = "%.0f") -> str:
    return "-" if v is None else (fmt % v)


def spend(run_dir: Any) -> dict[str, float]:
    run = Path(run_dir)
    answers = sum(float((r.get("cost_usd") or {}).get("total") or 0.0) for r in answers_by_key(run / "answers.jsonl").values()) if (run / "answers.jsonl").is_file() else 0.0
    judge_file = run / FOCUS_DIR / "judge.jsonl"
    judge = sum(float(r.get("cost_usd") or 0.0) for r in read_jsonl(judge_file)) if judge_file.is_file() else 0.0
    return {"answers_usd": answers, "judge_usd": judge, "total_usd": answers + judge}


def render_report(run_id: str, questions: Sequence[dict[str, Any]], verdicts: Sequence[dict[str, Any]], cells: Sequence[str], money: dict[str, float],
                  retrieval: Optional[Sequence[dict[str, Any]]] = None, rig_commit: str = "", now: str = "") -> str:
    short = lambda c: ":".join(str(c).split(":")[2:])                       # noqa: E731  meatcode:meatcode:classic-full:high -> classic-full:high
    lines = ["# D99 screening test: result (PRIVATE, never committed)", "", "_Generated %s · run `%s`%s_" % (now or "now", run_id, (" · Oracle commit `%s`" % rig_commit) if rig_commit else ""), "",
             "Pass rule, on EACH cell: at least %d sources returned and %d cited; QL-B1 passes (more than half of the judge's passes); QN-S3 at least %d; at most %d returned "
             "source held back from the partial cell. Thresholds are not changed here." % (MIN_RETURNED, MIN_CITED, MIN_RELEVANCE, MAX_HELD_BACK), "",
             "## Answers (question x cell)", "", "| question | cell | returned | cited | held back | QL-B1 | QN-S3 | verdict |", "|---|---|---|---|---|---|---|---|"]
    for v in verdicts:
        for c in cells:
            x = v["cells"][c]
            lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (v["question_id"], short(c), _num(x["returned"]), _num(x["cited"]), _num(x["held_back"]), _num(x["QL-B1"]),
                                                                    _num(x["QN-S3"], "%.1f"), "pass" if x["passes"] else "FAIL: " + "; ".join(x["problems"])))
    passing = [v["question_id"] for v in verdicts if v["passes"]]
    only_graph = [v["question_id"] for v in verdicts if not v["passes"] and v["only_server_graph_fails"]]
    failing = [v["question_id"] for v in verdicts if not v["passes"] and not v["only_server_graph_fails"]]
    exceptions = [v["question_id"] for v in verdicts if v["exception"]]
    lines += ["", "## Verdict", "", "- Pass on all cells (%d of %d): %s" % (len(passing), len(verdicts), ", ".join(passing) or "none"),
              "- Fail ONLY on the server graph cell (reported to Lior, not dropped): %s" % (", ".join(only_graph) or "none"),
              "- Fail on a classic cell (with or without the graph cell): %s" % (", ".join(failing) or "none")]
    if exceptions:
        lines.append("- NAMED EXCEPTION (%s): %s" % (", ".join(exceptions), "; ".join(
            "%s %s" % (v["question_id"], "passes the answer rule: it may enter" if v["passes"] else "does NOT pass: it goes back to Lior, no silent replacement") for v in verdicts if v["exception"])))
    if len(passing) < len(verdicts):
        lines.append("- **Fewer questions pass than were screened (%d of %d): ask Lior; no threshold is lowered.**" % (len(passing), len(verdicts)))
    types = {str(q["id"]): "/".join(str(t) for t in (q.get("types") or [])) or str(q.get("class") or "?") for q in questions}
    lines.append("- Types of the passing questions: %s" % (", ".join("%s (%s)" % (i, types.get(i, "?")) for i in passing) or "none"))
    lines.append("- Human step after this report (D99): keep the best passing questions with a spread of types (at least one MECH, and one PRAC or NU if any passes); "
                 "if fewer pass than were screened, ask Lior. Nothing here picks, drops or replaces a question.")
    if retrieval is not None:
        lines += ["", "## Improved local graph cell: retrieval only (no answer call)", "",
                  "Rule: at least %d distinct papers in the kept passages and at most %d held back. A question that fails only here is reported to Lior." % (RETRIEVAL_MIN_PAPERS, RETRIEVAL_MAX_HELD_BACK), "",
                  "| question | terms | distinct papers | held back | no corpus row | verdict |", "|---|---|---|---|---|---|"]
        for r in retrieval:
            lines.append("| %s | %s | %s | %s | %s | %s |" % (r["question_id"], r.get("terms", "-"), r.get("papers", "-"), r.get("held_back", "-"), r.get("unlisted", "-"),
                                                          "pass" if r.get("passes") else "FAIL: " + str(r.get("problem") or "see the counts")))
        screened = {str(q["id"]) for q in questions}
        bad = [r["question_id"] for r in retrieval if not r.get("passes") and r["question_id"] in screened]
        lines += ["", "- Fail the retrieval rule among the screened questions: %s" % (", ".join(bad) or "none")]
    lines += ["", "## Spend", "", "- Answers: %.3f USD · judge (QL-B1 and QN-S3 only): %.3f USD · total %.3f USD (cap of the go: about 5 USD; the retrieval check adds cents of embedding and reranker calls, not counted here)" % (
        money["answers_usd"], money["judge_usd"], money["total_usd"]), ""]
    return "\n".join(lines)


def cells_in(answers: dict[tuple[str, str], dict[str, Any]]) -> list[str]:
    seen: list[str] = []
    for (_, c) in answers:
        if c not in seen:
            seen.append(c)
    return sorted(seen, key=lambda c: (is_server_graph(c), c))


def build_report(run_dir: Any, questions_path: Any, manifest: Optional[Any] = None, retrieval_path: Optional[Any] = None, now: str = "") -> tuple[str, list[dict[str, Any]]]:
    run = Path(run_dir)
    questions = load_questions(questions_path)
    held = load_held_back(manifest)
    answers = answers_by_key(run / "answers.jsonl")
    cells = cells_in(answers)
    wanted = {str(q["id"]) for q in questions}
    answers = {k: v for k, v in answers.items() if k[0] in wanted}
    scores = scores_by_key(run / FOCUS_DIR / "scores.jsonl")
    verdicts = evaluate(questions, cells, answers, scores, held)
    rp = Path(retrieval_path) if retrieval_path else run / RETRIEVAL_NAME
    retrieval = json.loads(rp.read_text(encoding="utf-8")).get("rows") if rp.is_file() else None
    commits = {str((r.get("settings") or {}).get("server_commit") or "") for r in answers.values()} - {""}
    text = render_report(run.name, questions, verdicts, cells, spend(run), retrieval, ", ".join(sorted(commits)), now)
    return text, verdicts


# ---------------------------------------------------------------------------------------------------------------------- commands
def cmd_prepare(a: argparse.Namespace) -> int:
    questions = load_questions(a.questions)
    res = prepare_terms(questions, a.from_run, a.run_dir)
    print("keyword files for the screen: %d copied, %d already there, %d missing, %d made for another text" % (len(res["copied"]), len(res["present"]), len(res["missing"]), len(res["stale"])))
    if res["missing"] or res["stale"]:
        print("STOPPED: the keyword files of %d question(s) are missing or stale; the answers stage would make a live condenser call. Nothing was spent." % (len(res["missing"]) + len(res["stale"])))
        return 2
    return 0


def cmd_merge_terms(a: argparse.Namespace) -> int:
    questions = load_questions(a.questions)
    res = merge_terms(questions, a.sources, a.out)
    if a.record:                                                                  # D111: the merge written down, so a dry run and the real run can be compared
        rec = Path(a.record)
        rec.parent.mkdir(parents=True, exist_ok=True)
        tmp = rec.with_suffix(".tmp")
        tmp.write_text(json.dumps({"sources": [str(x) for x in a.sources], "from_source": res["from_source"], "chosen": res["chosen"], "missing": res["missing"], "stale": res["stale"]},
                                  indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, rec)
    print("keyword terms for %d question(s): %s (from the folders in the order given); %d missing, %d only for another text" % (
        len(questions), ", ".join("%d from folder %d" % (n, i + 1) for i, n in enumerate(res["from_source"])), len(res["missing"]), len(res["stale"])))
    if res["missing"] or res["stale"]:
        print("STOPPED: no usable keyword file for %d question(s) (missing: %s; made for another text: %s). Nothing was spent." % (
            len(res["missing"]) + len(res["stale"]), ", ".join(res["missing"]) or "none", ", ".join(res["stale"]) or "none"))
        return 2
    return 0


def cmd_retrieval(a: argparse.Namespace) -> int:
    candidates = load_questions(a.candidates)
    held = load_held_back(a.manifest)
    if a.live:
        from .full_run import load_keys_file
        load_keys_file(Path(a.keys_file))
        retriever, resolver = live_parts()
    else:
        from .fakes import fake_graph_parts
        from .graph_local import GraphRetriever
        store, tools, resolver = fake_graph_parts()
        retriever = GraphRetriever(store, tools)
    print("retrieval check of the improved graph cell, %d question(s)%s (no answer call)" % (len(candidates), "" if a.live else " · DRY (fakes)"))
    rows = retrieval_rows(candidates, a.terms_dir, retriever, resolver, held,
                          progress=lambda r: print("  %s: %s distinct papers, %s held back -> %s" % (r["question_id"], r.get("papers"), r.get("held_back"), "pass" if r["passes"] else "FAIL " + str(r.get("problem") or ""))))
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps({"live": bool(a.live), "rule": {"min_papers": RETRIEVAL_MIN_PAPERS, "max_held_back": RETRIEVAL_MAX_HELD_BACK}, "rows": rows}, indent=1), encoding="utf-8")
    os.replace(tmp, out)
    print("written: %s" % out)
    return 0


def score_argv(a: argparse.Namespace) -> list[str]:
    argv = ["--answers", str(a.run_dir), "--questions", str(a.questions), "--weights", str(a.weights), "--system-file", str(a.system_file), "--params", ",".join(PARAMS),
            "--workers", str(a.workers), "--max-cost", str(a.max_cost)]
    if a.live:
        argv += ["--live", "--confirm-spend"]
    return argv


def cmd_score(a: argparse.Namespace) -> int:
    from . import score_run
    if a.live:
        if not a.confirm_spend:
            raise ScreenError("a live scoring needs --live --confirm-spend")
        from .full_run import load_keys_file
        load_keys_file(Path(a.keys_file))
    return score_run.main(score_argv(a))


def cmd_report(a: argparse.Namespace) -> int:
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    text, _ = build_report(a.run_dir, a.questions, a.manifest, a.retrieval, now)
    out = Path(a.run_dir) / REPORT_NAME
    tmp = out.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, out)
    print(text)
    print("report written: %s" % out)
    return 0


def build_parser() -> argparse.ArgumentParser:
    from .full_run import DEFAULT_KEYS, DEFAULT_MANIFEST, DEFAULT_SYSTEM, DEFAULT_WEIGHTS
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--questions", required=True)
    p.add_argument("--from-run", required=True)
    p.add_argument("--run-dir", required=True)
    p.set_defaults(fn=cmd_prepare)
    p = sub.add_parser("merge-terms")
    p.add_argument("--questions", required=True)
    p.add_argument("--from", dest="sources", action="append", required=True, help="a folder of keyword files; repeat it, the first folder with a good file for a question wins")
    p.add_argument("--out", required=True)
    p.add_argument("--record", default=None, help="write which folder and which file hash every question got (a private run-folder file)")
    p.set_defaults(fn=cmd_merge_terms)
    p = sub.add_parser("retrieval")
    p.add_argument("--candidates", required=True)
    p.add_argument("--terms-dir", required=True)
    p.add_argument("--manifest", default=str(DEFAULT_MANIFEST) if DEFAULT_MANIFEST.is_file() else None)
    p.add_argument("--out", required=True)
    p.add_argument("--keys-file", default=str(DEFAULT_KEYS))
    p.add_argument("--live", action="store_true")
    p.set_defaults(fn=cmd_retrieval)
    p = sub.add_parser("score")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--questions", required=True)
    p.add_argument("--weights", default=str(DEFAULT_WEIGHTS))
    p.add_argument("--system-file", default=str(DEFAULT_SYSTEM))
    p.add_argument("--keys-file", default=str(DEFAULT_KEYS))
    p.add_argument("--workers", type=int, default=16)
    p.add_argument("--max-cost", type=float, default=1.0)
    p.add_argument("--live", action="store_true")
    p.add_argument("--confirm-spend", action="store_true")
    p.set_defaults(fn=cmd_score)
    p = sub.add_parser("report")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--questions", required=True)
    p.add_argument("--manifest", default=str(DEFAULT_MANIFEST) if DEFAULT_MANIFEST.is_file() else None)
    p.add_argument("--retrieval", default=None)
    p.set_defaults(fn=cmd_report)
    return ap


def main(argv: Optional[Sequence[str]] = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.fn(a)
    except ScreenError as exc:
        print("STOPPED: %s" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
