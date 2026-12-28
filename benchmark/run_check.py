# Last updated: 2026-12-28 13:50 UTC · Claude (Opus 5.6) for Lior · D115: keyword terms frozen on purpose from two drafts (freeze --allow-mixed) are a WARN, not a settings FAIL, when every answer matches its question's frozen file · earlier 2026-12-22 23:58 UTC · Claude (Sonnet 5.5, advisory) · NEW check 'prompt and question (one for every answer)': FAIL on more than one prompt hash or one question id with more than one text hash; WARN on sessions that recorded different prompt or question-file hashes (the two-phase run 1) · earlier 2026-12-22 23:55 UTC · Claude (Sonnet 5.5, advisory 2) · the server graph cell's per-question reference counts are not settings drift (found by the D99 screen) · earlier 2026-12-22 12:39 UTC · Claude (Sonnet 5.5, advisory 2) · mock rehearsal: per-question parts of the nested retrieval and improved settings no longer count as drift · earlier 2026-12-21 23:40 UTC · Claude (Sonnet 5.5, advisory 2) · D94: the oracle checks leave the local graph cells out; new check for the improved cell (one card table, no retry step) · earlier 2026-12-21 22:24 UTC · Claude (Sonnet 5.5, advisory 2) · the searches line says n/a when the run has no model cell with a web search (names the calibration cell), advisory 21 Dec · earlier 2026-12-21 18:20 UTC · Claude (Sonnet 5.5, advisory 2) · D73 the retrieval check names the draft the keyword terms were frozen from (and flags a run that is only partly frozen or frozen from two drafts) · earlier 2026-12-21 14:01 UTC · Claude (Sonnet 5.5, advisory 2) · D69: retrieval_terms_dropped_words_n (words the condenser filter dropped, per question) is a volatile setting, not a settings drift · earlier 2026-12-21 13:52 UTC · Claude (Sonnet 5.5, advisory 2) · D68 retrieval check: keyword_condensing and per-question counts, condensed wording; per-question condenser keys are volatile settings · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · D60 cells-cut note; D61 provenance check; oracle: retrieval check; used_fallback and graph_source are per-answer keys, not settings · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: a cut-off answer after its re-ask is not a hole; cut off line and per-cell count · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · reads through answer_store (one read_jsonl, one last-line-wins) (D44) · earlier 2026-12-20 11:28 UTC · Claude (Sonnet 5.5, advisory) · D40: the held-back line is a note, never a warning or gate · earlier 2026-12-20 11:18 UTC · Claude (Sonnet 5.5, advisory) · NEW: the post-run check: is the run complete and comparable before it is scored (grid, settings, models, corpus pin and manifest, Oracle commit and persona, leaks, answers citing a held-back paper), plus the raw readings per cell
"""Post-run check: is this run a valid, complete, comparable set of answers BEFORE any judge money is spent on it?

    python3 -m benchmark.run_check --answers data/benchmark/runs/<run> --questions <private questions file> [--cells <list>] [--repetitions 3]
                                   [--manifest <private manifest json>] [--out DIR]

What it answers (each line is pass, warn or FAIL; exit 1 if any FAIL; nothing here ever touches a score, D35 is about scores):
  grid        every (question x cell x repetition) of the plan has exactly one answer with status ok (the last line of a re-run wins);
              a missing or failed answer is a hole, and so is a truncated answer that has not had its re-ask yet. D56 (Lior, 20 Dec): a cut-off answer is
              asked ONCE more at the same cap; if it is cut off again it counts as the answer (scored on its partial text, marked truncated, counted per
              cell): not a hole, and listed in the `cut off` line
  extras      answers for a cell, question or repetition that is not in the plan
  settings    the answers of one cell were all made with the same settings (effort, caps, tool version ...), and the cells agree where
              D23 says they must (search cap, country)
  model       one cell was answered by one model name (an alias that moved during the run shows up here)
  oracle      the three MeatCODE cells: one server commit, one persona hash, the same one in every cell; the partial cell shows one manifest
              hash, 172 listed and 61 excluded, equal to the pin written at the start of the run and (with --manifest) to the manifest file
  held back   (a NOTE since D40, never a warning or gate) how many answers cite one of the held-back papers, by NORMALISED DOI against the manifest, for the
              results text only; the licence and rights question is closed
  leaks       answers whose web search reached our own material (leak_flags): listed, not dropped
  searches    model answers with no web search, and very short answers: listed
Plus the RAW READINGS per cell (no verdict): answers, median and 90th percentile latency, cost per answer and in total, searches, answer length,
retries. The report writer takes the speed and cost parameters from them.
The output holds ids and numbers only: no question text, no answer text.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable, Optional

from . import answer_store, model_note, run_pilot
from .answer_store import latest_rows, read_jsonl      # the one reader of the answers (D44)
from .answer_record import doi_from_url, is_calibration
from .oracle_adapter import CORPUS_PIN_FILE, PARTIAL_EXCLUDED, PARTIAL_PAPERS

PASS, WARN, FAIL = "pass", "warn", "FAIL"
DEFAULT_CELLS = run_pilot.RUN1_CELLS         # D60, D94: the 13 cells of run 1 (Gemini Carbon high is cut; it stays defined and runnable with --cells)
VOLATILE_SETTINGS = frozenset({"timings", "source_ids_in_event", "source_ids_in_report", "source_ids_in_order",       # differ per answer by nature
                               "used_fallback", "graph_source",
                               "retrieval_query_sha256", "retrieval_terms_n", "retrieval_query_words", "retrieval_terms_dropped_words_n", "condenser_cost_usd_shared", "retrieval_terms_echo_ok",
                               "references_n", "references_cited_n", "references_synthetic_n", "references_not_retrieved_n"})   # D95: the server graph cell's reference counts are per QUESTION (found by the D99 screen, 22 Dec)      # D68: the condensed query is per QUESTION        # 21 Dec trial: what retrieval did (strict match or the looser fallback) and whether the graph added model knowledge are per ANSWER, not settings
MIN_ANSWER_CHARS = 200
# 22 Dec (dry mock): two settings blocks are nested dicts that hold PER-QUESTION facts next to constants (the local graph cells: what retrieval found; the improved cell:
# agreement label, evidence tier, overview). Only the constant parts are compared inside a cell; the rest is per answer by nature, like the volatile keys above.
NESTED_CONSTANT_PARTS = {"retrieval": ("recipe", "embedding_model", "reranker"),
                         "improved": ("version", "card_table_version", "card_table_sha256", "sample_extraction_done", "retry_step")}


def comparable_setting(key: str, value: Any) -> Any:
    """The part of one setting that must be the same in every answer of a cell (nested per-question blocks are cut down to their constants)."""
    keep = NESTED_CONSTANT_PARTS.get(key)
    if keep and isinstance(value, dict):
        return {k: value[k] for k in keep if k in value}
    return value


Check = dict[str, Any]


def normalise_doi(value: Any) -> str:
    """Lower-case DOI without a resolver prefix or trailing punctuation (the rule of pipeline/benchmark_corpus.py normalise_doi)."""
    s = str(value or "").strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/", "doi.org/", "doi:"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    return s.strip().rstrip(".,;)]}>\"'")


def load_manifest(path: Optional[Path]) -> Optional[dict[str, Any]]:
    """The private manifest of the partial cell: its hash and the held-back DOIs. Nothing else is read out of it."""
    if path is None:
        return None
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    papers = [p for p in data.get("papers", []) if isinstance(p, dict)]
    held = {normalise_doi(p.get("doi")) for p in papers if p.get("excluded") is True and p.get("doi")}
    return {"manifest_sha256": str(data.get("manifest_sha256") or ""), "held_back": held,
            "included_n": sum(1 for p in papers if p.get("excluded") is False), "excluded_n": sum(1 for p in papers if p.get("excluded") is True)}


def check(name: str, level: str, detail: str, data: Optional[dict[str, Any]] = None) -> Check:
    return {"name": name, "level": level, "detail": detail, **({"data": data} if data else {})}


def plan_keys(cell_ids: Iterable[str], question_ids: Iterable[str], repetitions: int) -> list[tuple[str, str, int]]:
    return [(c, q, r) for c in cell_ids for q in question_ids for r in range(1, repetitions + 1)]


def latest_by_key(rows: list[dict[str, Any]]) -> dict[tuple[str, str, int], dict[str, Any]]:
    def key(rec: dict[str, Any]) -> tuple[str, str, int]:
        return (str(rec.get("cell_id")), str(rec.get("question_id")), int(rec.get("repetition") or 1))
    return {key(rec): rec for rec in latest_rows(rows, key=key)}        # a re-run: the last line wins


def _fmt_keys(keys: list[tuple[str, str, int]], limit: int = 6) -> str:
    shown = ["%s/%s/r%d" % (c.split(":", 2)[-1], q, r) for c, q, r in keys[:limit]]
    return ", ".join(shown) + (" ... (+%d)" % (len(keys) - limit) if len(keys) > limit else "")


# ------------------------------------------------------------------------------------------------------------------------- checks
def check_grid(by_key: dict, plan: list[tuple[str, str, int]], cut_off: frozenset = frozenset()) -> list[Check]:
    """`cut_off`: trace ids of answers cut off even after their one re-ask (`answer_store.cut_off_for_good`): they count as the answer (D56)."""
    status: dict[tuple[str, str, int], str] = {k: str(by_key[k].get("status")) if k in by_key else "missing" for k in plan}
    counted = [k for k, s in status.items() if s == "truncated" and str(by_key[k].get("trace_id")) in cut_off]
    bad = [k for k, s in status.items() if s != "ok" and k not in counted]
    counts = Counter(status.values())
    kept = ", of which %d cut off after their re-ask (counted as the answer)" % len(counted) if counted else ""
    out = [check("grid", FAIL if bad else PASS,
                 ("%d of %d planned answers are not ok (%s): %s" % (len(bad), len(plan), ", ".join("%d %s" % (n - sum(1 for k in counted if status[k] == s), s)
                                                                                                    for s, n in sorted(counts.items()) if s != "ok" and n - sum(1 for k in counted if status[k] == s)), _fmt_keys(bad)))
                 if bad else "all %d planned answers are there (status ok%s)" % (len(plan), kept),
                 {"planned": len(plan), "ok": counts.get("ok", 0), "by_status": dict(counts), "not_ok": [list(k) for k in bad],
                  "cut_off_after_re_ask": [list(k) for k in counted]})]
    if counted:
        per_cell = Counter(k[0] for k in counted)
        out.append(check("cut off", WARN, "%d answer(s) cut off at the output cap even after their one re-ask: they count as the answer, are scored on the partial text and "
                         "marked truncated (per cell: %s); a cell's scores may be lower than a complete answer would earn" % (
                             len(counted), ", ".join("%s %d" % (c.split(":", 2)[-1], n) for c, n in sorted(per_cell.items()))),
                         {"by_cell": dict(per_cell)}))
    planned = set(plan)
    extra = [k for k in by_key if k not in planned]
    out.append(check("extras", WARN if extra else PASS, ("%d answer(s) outside the plan: %s" % (len(extra), _fmt_keys(extra))) if extra else "none",
                     {"extra": [list(k) for k in extra]} if extra else None))
    return out


MIXED_TERMS_KEY = "condenser_prompt_sha256"


def planned_mixed_terms(run_dir: Optional[Path]) -> dict[str, str]:
    """D115 (Lior, 28 Dec): {question id: hash of the keyword prompt its frozen terms were made with}, only for a run whose keyword terms were frozen ON PURPOSE from more
    than one draft (`condenser freeze --allow-mixed` writes `mixed: true` and the list of hashes into `<run>/condenser/_frozen.json`). {} in every other case, a file that
    cannot be read or a hash outside the manifest's list included: then a difference stays a FAIL."""
    if run_dir is None:
        return {}
    try:
        folder = Path(run_dir) / "condenser"
        manifest = json.loads((folder / "_frozen.json").read_text(encoding="utf-8"))
        allowed = manifest.get("source_prompt_sha256_all")
        if manifest.get("frozen") is not True or manifest.get("mixed") is not True or not isinstance(allowed, list) or len(set(allowed)) < 2:
            return {}
        planned: dict[str, str] = {}
        for f in sorted(folder.glob("*.json")):
            if f.name.startswith("_"):
                continue
            row = json.loads(f.read_text(encoding="utf-8"))
            if row.get("frozen") is not True or row.get("source_prompt_sha256") not in allowed:
                return {}
            planned[str(row["question_id"])] = str(row["source_prompt_sha256"])
        return planned
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return {}


def check_settings(by_cell: dict[str, list[dict[str, Any]]], run_dir: Optional[Path] = None) -> list[Check]:
    out: list[Check] = []
    planned = planned_mixed_terms(run_dir)
    mixed_cells: list[str] = []
    drift: dict[str, list[str]] = {}
    for cell, recs in sorted(by_cell.items()):
        seen: dict[str, set[str]] = defaultdict(set)
        for rec in recs:
            for k, v in (rec.get("settings") or {}).items():
                if k not in VOLATILE_SETTINGS:
                    seen[k].add(json.dumps(comparable_setting(k, v), sort_keys=True, default=str))
        keys = sorted(k for k, vals in seen.items() if len(vals) > 1)
        if MIXED_TERMS_KEY in keys and planned and all((rec.get("settings") or {}).get(MIXED_TERMS_KEY) == planned.get(str(rec.get("question_id")), "") for rec in recs):
            keys.remove(MIXED_TERMS_KEY)                       # D115: every answer of this cell used exactly the terms frozen for its question; any other answer keeps the FAIL
            mixed_cells.append(cell)
        if keys:
            drift[cell] = keys
    out.append(check("settings (within a cell)", FAIL if drift else PASS,
                     ("settings differ between answers of the same cell: %s" % "; ".join("%s: %s" % (c.split(":", 2)[-1], ", ".join(k)) for c, k in drift.items()))
                     if drift else "every cell was run with one set of settings", {"drift": drift} if drift else None))
    if mixed_cells:
        groups: dict[str, list[str]] = defaultdict(list)
        for q, h in sorted(planned.items()):
            groups[h].append(q)
        out.append(check("keyword terms (two drafts)", WARN, "the frozen keyword terms come from %d versions of the keyword prompt, on purpose (freeze --allow-mixed): %s. Each question used one "
                         "version in every cell and repetition that searches with keywords (%s)" % (len(groups), "; ".join("%s for %s" % (h[:12], ", ".join(qs)) for h, qs in sorted(groups.items())),
                                                                                                      ", ".join(c.split(":", 2)[-1] for c in mixed_cells)),
                         {"by_prompt": dict(groups), "cells": mixed_cells}))
    models = {cell: sorted({str(r.get("model_returned") or "") for r in recs}) for cell, recs in by_cell.items()}
    moved = {c: m for c, m in models.items() if len(m) > 1}
    out.append(check("model (within a cell)", WARN if moved else PASS,
                     ("more than one model name came back for: %s" % "; ".join("%s: %s" % (c.split(":", 2)[-1], " | ".join(m)) for c, m in sorted(moved.items())))
                     if moved else "one model name per cell", {"moved": moved} if moved else None))
    across: dict[str, set[str]] = defaultdict(set)
    for cell, recs in by_cell.items():
        if cell.startswith("models:"):
            for rec in recs:
                s = rec.get("settings") or {}
                for label, keys in (("search cap", ("max_uses", "max_tool_calls")), ("country", ("user_location_country",))):
                    for k in keys:
                        if k in s:
                            across[label].add(json.dumps(s[k], default=str))
    differ = sorted(label for label, vals in across.items() if len(vals) > 1)
    out.append(check("settings (across model cells)", WARN if differ else PASS,
                     ("D23 says the same %s for every vendor; found several values" % " and ".join(differ)) if differ else "search cap and country are the same in every model cell"))
    return out


def check_prompt_and_questions(by_key: dict[tuple[str, str, int], dict[str, Any]], run_dir: Path) -> list[Check]:
    """22 Dec (advisory, for the two-phase run 1: the API cells first, the MeatCODE cells later, ONE run id): every answer of a run must have been asked with the same
    shared prompt, and every question id with one question text. Nothing else compared them: a prompt edited between two phases (or between a stage and its resume)
    would have gone through. FAIL when the answers carry more than one prompt hash (the hash of the exact text sent, D59) or when one question id carries more than one
    question hash. WARN when the sessions in run.json recorded different prompt hashes or question-file hashes but the answers agree (a session that changed something
    and made no answer that stayed). Records without a hash (older runs, a cell sent no prompt) are not counted; nothing recorded at all is a note, never a FAIL."""
    out: list[Check] = []
    by_prompt: dict[str, set[str]] = defaultdict(set)
    n_prompt = 0
    for (cell, _qid, _rep), rec in by_key.items():
        h = str(rec.get("prompt_sha256") or "")
        if h:
            by_prompt[h].add(cell.split(":", 2)[-1])
            n_prompt += 1
    if len(by_prompt) > 1:
        out.append(check("prompt (one for every answer)", FAIL, "the answers were asked with %d different prompts: %s. The shared prompt changed during the run; ask the answers of the "
                         "older prompt again (or start a new run id)" % (len(by_prompt), "; ".join("%s… in %s" % (h[:12], ", ".join(sorted(c)[:4]) + (" ..." if len(c) > 4 else ""))
                                                                                                          for h, c in sorted(by_prompt.items()))), {"prompts": sorted(by_prompt)}))
    elif by_prompt:
        out.append(check("prompt (one for every answer)", PASS, "one prompt hash (%s…) in all %d answers that record one" % (next(iter(by_prompt))[:12], n_prompt)))
    else:
        out.append(check("prompt (one for every answer)", PASS, "note: no answer records a prompt hash (an older run, or no prompt was sent)"))
    by_question: dict[str, set[str]] = defaultdict(set)
    for (_cell, qid, _rep), rec in by_key.items():
        h = str(rec.get("question_sha256") or "")
        if h:
            by_question[qid].add(h)
    moved = sorted(q for q, hs in by_question.items() if len(hs) > 1)
    out.append(check("questions (one text for every question id)", FAIL if moved else PASS,
                     ("the text of %d question(s) changed during the run: %s" % (len(moved), ", ".join(moved[:6]) + (" ..." if len(moved) > 6 else ""))) if moved
                     else "every question id carries one question text hash" if by_question else "note: no answer records a question hash (an older run)",
                     {"questions": moved} if moved else None))
    try:
        sessions = json.loads((Path(run_dir) / "run.json").read_text(encoding="utf-8")).get("sessions") or []
    except (OSError, ValueError, AttributeError):
        sessions = []
    drift = []
    for field, label in (("system_prompt_sha256", "shared prompt"), ("questions_file_sha256", "question file")):
        seen = {str(s.get(field)) for s in sessions if isinstance(s, dict) and s.get(field)}
        if len(seen) > 1:
            drift.append("%s (%d versions)" % (label, len(seen)))
    if sessions:
        out.append(check("sessions (same prompt and question file)", WARN if drift else PASS,
                         ("the sessions of this run recorded different %s; the answers above say which one stayed" % " and ".join(drift)) if drift
                         else "%d session(s) recorded the same prompt and question file" % len(sessions)))
    return out


PROVENANCE_FILES = (("start", "oracle_provenance.json"), ("end", "oracle_provenance_end.json"))


def check_provenance(run_dir: Path, live: bool, commits: list[str]) -> list[Check]:
    """D61: the verdict of the read-only proof that the MeatCODE cells run the Render dev code and the Neon dev corpus (tools/provenance_check.py), written by the full run in
    its preflight (start) and after the answers stage (end). A FAIL here stops the run before the judge's money is spent; a warning is shown. The Oracle commit the proof
    checked must be the commit that answered. A LIVE run (one with an oracle_preflight.json) that has no proof is a warning; a dry or trial folder has none and says nothing."""
    out: list[Check] = []
    found: dict[str, dict[str, Any]] = {}
    for when, fname in PROVENANCE_FILES:
        path = run_dir / fname
        if not path.exists():
            continue
        label = "oracle: provenance (%s)" % when
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            verdict = str(data["verdict"])
            if verdict not in (PASS, WARN, FAIL):
                raise ValueError(verdict)
        except (OSError, ValueError, KeyError, TypeError):
            out.append(check(label, WARN, "%s cannot be read, so the proof is not counted" % fname))
            continue
        found[when] = data
        oracle_c, render_c = str(data.get("oracle_commit") or ""), str(data.get("render_commit") or "")
        level = verdict
        detail = "read-only proof: verdict %s · Oracle commit %s · Render dev live on %s" % (verdict, oracle_c[:12] or "?", render_c[:12] or "?")
        needs_look = [str(c.get("name")) for c in data.get("checks") or [] if isinstance(c, dict) and c.get("level") in (WARN, FAIL)]
        if needs_look:
            detail += " · needs a look: " + ", ".join(needs_look)
        if oracle_c and commits and not any(c.startswith(oracle_c) or oracle_c.startswith(c) for c in commits):
            level, detail = FAIL, "the proof was made for Oracle commit %s but the answers report %s" % (oracle_c[:12], ", ".join(c[:12] for c in commits))
        out.append(check(label, level, detail))
    if len(found) == 2:
        a, b = (str(found[w].get("render_commit") or "") for w in ("start", "end"))
        if a and b and a != b:
            out.append(check("oracle: provenance (change)", WARN, "the Render dev service's commit changed during the run (start %s, end %s): the end proof says whether that matters" % (a[:12], b[:12])))
    if not found and live:
        out.append(check("oracle: provenance", WARN, "no oracle_provenance.json in the run folder: the live preflight of full_run writes it (the MeatCODE answers are not proven to come from Render dev)"))
    return out


def check_retrieval(mine: dict[str, list[dict[str, Any]]]) -> list[Check]:
    """Trial of 21 Dec: on the first question both classic cells retrieved NO source (the strict match and the looser fallback were both empty; the server calls an empty result
    'the corpus does not cover this', not an error), so those answers were the model's own. That is legitimate behaviour of the Classic Oracle, so it is a WARNING with the counts,
    never a failure: how many answers of each classic cell have no retrieved source (and how many of those the server marked used_fallback). The graph cell is not counted.
    A retrieval ERROR is different: the server says `grounded: false` when retrieval raised (the database was not reachable), and that answer is not a Classic Oracle answer at all: FAIL."""
    rows: list[str] = []
    failed: list[str] = []
    data: dict[str, dict[str, Any]] = {}
    for cell, recs in sorted(mine.items()):
        if ":classic-" not in cell:
            continue
        ok = [r for r in recs if r.get("status") == "ok"]
        empty = [r for r in ok if not (r.get("sources") or [])]
        fell = [r for r in empty if (r.get("settings") or {}).get("used_fallback") is True]
        broken = [r for r in ok if (r.get("settings") or {}).get("grounded") is False]
        cond = [r for r in ok if (r.get("settings") or {}).get("keyword_condensing") is True]            # D68: the benchmark adapter condensed the question to keywords first
        by_q: dict[str, int] = {}
        for r in empty:
            by_q[str(r.get("question_id"))] = by_q.get(str(r.get("question_id")), 0) + 1
        frozen_labels = sorted({str((r.get("settings") or {}).get("condenser_frozen_from") or "") for r in cond} - {""})            # D73: keyword terms frozen from an earlier draft (one label per run)
        data[cell] = {"answers": len(ok), "no_sources": len(empty), "used_fallback": len(fell), "retrieval_failed": len(broken),
                      "keyword_condensing": len(cond), "no_sources_by_question": by_q, "frozen_from": frozen_labels,
                      "frozen_answers": len([r for r in cond if (r.get("settings") or {}).get("condenser_frozen_from")])}
        if broken:
            failed.append("%s: %d of %d answers report grounded=false (retrieval raised an error, the database was not reachable): they are ungrounded model answers" % (cell.split(":")[2], len(broken), len(ok)))
        if empty:
            rows.append("%s: %d of %d answers have no retrieved source (%d marked used_fallback; by question: %s)" % (
                cell.split(":")[2], len(empty), len(ok), len(fell), ", ".join("%s %d" % (q, n) for q, n in sorted(by_q.items()))))
    if not data:
        return []
    if failed:
        return [check("oracle: retrieval", FAIL, "; ".join(failed + rows), {"by_cell": data})]
    labels = sorted({x for d in data.values() for x in d["frozen_from"]})
    froz = ""
    if labels:
        every = all(d["answers"] and d["frozen_answers"] == d["answers"] for d in data.values())
        froz = " (keyword terms frozen from %s, no model call in the run%s)" % (" and ".join(labels), "" if every and len(labels) == 1 else "; NOT on every classic answer or from more than one source: read the counts")
    if not rows:
        return [check("oracle: retrieval", PASS, "every classic answer has at least one retrieved source" + froz, {"by_cell": data})]
    condensed = all(d["answers"] and d["keyword_condensing"] == d["answers"] for d in data.values())
    tail = (": those answers are the model's own, with no corpus evidence EVEN AFTER keyword condensing (the gate stays 0.40, so an answerable question listed here is a retrieval miss of "
            "the product's gate; say so per question in the results)") if condensed else ": those answers are the model's own, with no corpus evidence (legitimate for the Classic Oracle, but say so in the results)"
    return [check("oracle: retrieval", WARN, "; ".join(rows) + tail + froz, {"by_cell": data})]


LOCAL_GRAPH_MARKS = (":graph-curated:", ":graph-improved:")        # D87, D94: MeatCODE cells that run here, not on the server: no server commit, no server persona hash


def is_local_graph(cell: str) -> bool:
    return any(m in str(cell) for m in LOCAL_GRAPH_MARKS)


def check_improved(by_cell: dict[str, list[dict[str, Any]]]) -> list[Check]:
    """D94: the improved local graph cell. One card table in every answer (the hash the cell recorded), no retry step, the label call made where two or more papers
    were retrieved, and the count of answers whose card table has no extracted sample quotes (a warning: the table was built without the extraction). Nothing is checked
    when the run has no improved cell."""
    recs = [r for c, rs in by_cell.items() if ":graph-improved:" in c for r in rs if r.get("status") == "ok"]
    if not recs:
        return []
    imp = [((r.get("settings") or {}).get("improved") or {}) for r in recs]
    missing = sum(1 for i in imp if not i)
    hashes = sorted({str(i.get("card_table_sha256")) for i in imp if i})
    retry = sum(1 for i in imp if i.get("retry_step"))
    no_extraction = sum(1 for i in imp if i and not i.get("sample_extraction_done"))
    problems = []
    if missing:
        problems.append("%d answer(s) carry no improved-cell record" % missing)
    if len(hashes) > 1:
        problems.append("%d different card tables across the answers" % len(hashes))
    if retry:
        problems.append("%d answer(s) report a retry step (D94 left it out)" % retry)
    out = [check("improved cell: card table and steps", FAIL if problems else PASS,
                 "; ".join(problems) if problems else "one card table (hash %s) in all %d answers, no retry step" % (hashes[0][:12], len(recs)))]
    if no_extraction:
        out.append(check("improved cell: sample quotes", WARN, "%d of %d answers used a card table without the sample/replicate extraction (cards then carry no sample line)" % (no_extraction, len(recs))))
    return out


def check_oracle(by_cell: dict[str, list[dict[str, Any]]], run_dir: Path, manifest: Optional[dict[str, Any]]) -> list[Check]:
    mine = {c: r for c, r in by_cell.items() if c.startswith("meatcode:") and not is_local_graph(c)}
    if not mine:
        return []
    recs = [r for rs in mine.values() for r in rs]
    out: list[Check] = []
    commits = sorted({str((r.get("settings") or {}).get("server_commit")) for r in recs})
    pre = run_dir / "oracle_preflight.json"
    pre_commit = ""
    if pre.exists():
        try:
            pre_commit = str(json.loads(pre.read_text(encoding="utf-8")).get("commit") or "")
        except ValueError:
            pre_commit = ""
    level = FAIL if len(commits) > 1 else PASS
    detail = "one server commit in every MeatCODE answer: %s" % commits[0][:12] if len(commits) == 1 else "answers came from several server commits: %s" % ", ".join(c[:12] for c in commits)
    if len(commits) == 1 and pre_commit and not (pre_commit.startswith(commits[0]) or commits[0].startswith(pre_commit)):
        level, detail = FAIL, "the preflight saw commit %s but the answers report %s" % (pre_commit[:12], commits[0][:12])
    out.append(check("oracle: server commit", level, detail))
    out.extend(check_provenance(run_dir, pre.exists(), commits))             # D61
    personas = sorted({str((r.get("settings") or {}).get("persona_sha256")) for r in recs})
    out.append(check("oracle: persona", PASS if len(personas) == 1 else FAIL,
                     "the same persona text (hash %s) in every MeatCODE answer" % personas[0][:12] if len(personas) == 1 else "%d different persona hashes across the MeatCODE answers" % len(personas)))
    partial = [r for c, rs in mine.items() if ":classic-partial:" in c for r in rs]
    if partial:
        corp = [(r.get("settings") or {}).get("corpus") or {} for r in partial]
        hashes = sorted({str(c["manifest_sha256"]) for c in corp if c.get("manifest_sha256")})
        no_hash = sum(1 for c in corp if not c.get("manifest_sha256"))
        counts = sorted({(c.get("corpus_id"), c.get("papers"), c.get("excluded_papers")) for c in corp}, key=str)
        problems: list[str] = []
        if no_hash:
            problems.append("%d partial answer(s) carry no manifest hash" % no_hash)
        if len(hashes) > 1:
            problems.append("%d different manifest hashes among the partial answers (the list changed during the run)" % len(hashes))
        if counts != [("classic-partial", PARTIAL_PAPERS, PARTIAL_EXCLUDED)]:
            problems.append("corpus counts %s, expected one of classic-partial/%d/%d" % (counts, PARTIAL_PAPERS, PARTIAL_EXCLUDED))
        pin = run_dir / CORPUS_PIN_FILE
        if pin.exists():
            try:
                pinned = str(json.loads(pin.read_text(encoding="utf-8")).get("manifest_sha256"))
                if hashes and pinned not in hashes:
                    problems.append("the pin written at the start of the run (%s) differs from the answers (%s)" % (pinned[:16], ", ".join(h[:16] for h in hashes)))
            except ValueError:
                problems.append("the pin file is not readable")
        else:
            problems.append("no %s in the run folder (the adapter writes it at the first partial answer)" % CORPUS_PIN_FILE)
        if manifest and manifest["manifest_sha256"] and hashes and manifest["manifest_sha256"] not in hashes:
            problems.append("the manifest file's hash (%s) is not the one the server used (%s)" % (manifest["manifest_sha256"][:16], ", ".join(h[:16] for h in hashes)))
        out.append(check("oracle: partial corpus", FAIL if problems else PASS,
                         "; ".join(problems) if problems else "one manifest hash (%s), %d listed, %d excluded, equal to the pin%s" % (
                             hashes[0][:16], PARTIAL_PAPERS, PARTIAL_EXCLUDED, " and to the manifest file" if manifest else "")))
    out.extend(check_retrieval(mine))
    full = [(r.get("settings") or {}).get("corpus") or {} for c, rs in mine.items() if ":classic-full:" in c for r in rs]
    if full:
        wrong = [c for c in full if c.get("corpus_id") != "classic-full"]
        out.append(check("oracle: full corpus", FAIL if wrong else PASS, ("%d answer(s) did not report the full pool" % len(wrong)) if wrong else "every classic-full answer reports its own pool"))
    return out


def held_back_hits(rows: Iterable[dict[str, Any]], held: set[str]) -> dict[str, list[str]]:
    """cell -> trace ids of the answers that cite a held-back paper (normalised DOI of the source, or a DOI inside its url)."""
    hits: dict[str, list[str]] = defaultdict(list)
    for rec in rows:
        for s in rec.get("sources") or []:
            doi = normalise_doi(s.get("doi") or doi_from_url(str(s.get("url") or "")) or "")
            if doi and doi in held:
                hits[str(rec.get("cell_id"))].append(str(rec.get("trace_id")))
                break
    return dict(hits)


def check_held_back(by_key: dict, manifest: Optional[dict[str, Any]]) -> list[Check]:
    """D40: licences and rights are closed, so this is a NOTE for the results text only (never a warning, never a gate, never part of the verdict).
    It exists because the classic partial cell cannot see the 61 held-back papers and the graph cell can: the results say how many answers cite one."""
    if manifest is None:
        return []
    hits = held_back_hits(by_key.values(), manifest["held_back"])
    n = sum(len(v) for v in hits.values())
    return [check("held back (note)", PASS,
                  ("note: %d answer(s) cite one of the %d held-back papers by DOI (%s)" % (n, len(manifest["held_back"]), "; ".join("%s: %d" % (c.split(":", 2)[-1], len(v)) for c, v in sorted(hits.items()))))
                  if n else "note: no answer cites one of the %d held-back papers by DOI" % len(manifest["held_back"]),
                  {"by_cell": hits} if hits else None)]


def check_cells_cut(plan: list[tuple[str, str, int]]) -> list[Check]:
    """D60: when the plan IS the 13 cells of run 1, say once that Gemini Carbon high is not part of it (a note, never a hole, never a warning: it is not in the plan, so
    the grid check never looks for it). A plan of any other cells (a smoke test, a one-cell trial, a run that adds the cut cell back) gets no such line."""
    notes = run_pilot.not_in_run_1({c for c, _, _ in plan})
    return [check("cells cut from run 1 (note)", PASS, "note: " + "; ".join(notes) + " (the cell stays defined: add it with --cells)")] if notes else []


def check_content(by_key: dict) -> list[Check]:
    leaks = sorted((str(r.get("cell_id")), str(r.get("trace_id"))) for r in by_key.values() if r.get("leak_flags"))
    searching = [r for r in by_key.values() if str(r.get("cell_id")).startswith("models:") and r.get("status") == "ok"]       # only the model cells that have a web search
    no_search = [str(r.get("cell_id")) for r in searching if not r.get("search_count_logged")]
    calibration_here = any(is_calibration(r) for r in by_key.values())
    short = [str(r.get("cell_id")) for r in by_key.values() if r.get("status") == "ok" and len(str(r.get("answer_text") or "").strip()) < MIN_ANSWER_CHARS]
    per = lambda cells: "; ".join("%s: %d" % (c.split(":", 2)[-1], n) for c, n in sorted(Counter(cells).items()))   # noqa: E731
    return [check("leaks", WARN if leaks else PASS, ("%d answer(s) whose web search reached our own material (%s); listed, not dropped" % (len(leaks), per([c for c, _ in leaks]))) if leaks else "none",
                  {"trace_ids": [t for _, t in leaks]} if leaks else None),
            check("searches", WARN if no_search else PASS, ("%d model answer(s) ran no web search (%s)" % (len(no_search), per(no_search))) if no_search else (
                      "every model answer ran at least one search" if searching else "n/a: no model cell with a web search in this run" + (" (the calibration cell has no search by design, D82)" if calibration_here else ""))),
            check("short answers", WARN if short else PASS, ("%d answer(s) under %d characters (%s)" % (len(short), MIN_ANSWER_CHARS, per(short))) if short else "none"),
            check_model_notes(by_key)]


def check_model_notes(by_key: dict) -> Check:
    """D43: how many answers carry the model's own note (the `MODEL NOTE` section the shared prompt asks for). A note, never a warning or a FAIL:
    a missing note is listed by cell and the answer is scored as usual."""
    ok = [r for r in by_key.values() if r.get("status") == "ok"]
    have = [r for r in ok if model_note.note_of(str(r.get("answer_text") or ""))]
    missing = Counter(str(r.get("cell_id")).split(":", 2)[-1] for r in ok if r not in have)
    detail = "%d of %d answers carry a model note" % (len(have), len(ok))
    if missing:
        detail += "; none in: " + "; ".join("%s %d" % (c, n) for c, n in sorted(missing.items()))
    return check("model notes", PASS, detail + " (a note, not a gate; the judge never sees it)", {"with_note": len(have), "answers_ok": len(ok)})


def readings(by_cell: dict[str, list[dict[str, Any]]], cut_off: frozenset = frozenset()) -> dict[str, dict[str, Any]]:
    """The raw speed and cost readings per cell (no verdict). `cut_off`: see check_grid (D56)."""
    def q(values: list[float], p: float) -> Optional[float]:
        if not values:
            return None
        v = sorted(values)
        return round(v[min(len(v) - 1, int(round(p * (len(v) - 1))))], 3)
    out: dict[str, dict[str, Any]] = {}
    for cell, recs in sorted(by_cell.items()):
        ok = [r for r in recs if r.get("status") == "ok"]
        lat = [float(r["latency_s"]) for r in ok if isinstance(r.get("latency_s"), (int, float))]
        cost = [float((r.get("cost_usd") or {}).get("total")) for r in ok if isinstance((r.get("cost_usd") or {}).get("total"), (int, float))]
        out[cell] = {"answers_ok": len(ok), "answers_all": len(recs), "latency_median_s": round(statistics.median(lat), 3) if lat else None,
                     "latency_p90_s": q(lat, 0.9), "cost_per_answer_usd": round(statistics.mean(cost), 5) if cost else None,
                     "cost_total_usd": round(sum(cost), 4) if cost else 0.0,
                     "searches_median": statistics.median([r.get("search_count_logged") or 0 for r in ok]) if ok and cell.startswith("models:") else None,
                     "answer_chars_median": statistics.median([len(str(r.get("answer_text") or "")) for r in ok]) if ok else None,
                     "answers_with_retries": sum(1 for r in ok if int(r.get("attempts") or 1) > 1),
                     "answers_cut_off": sum(1 for r in recs if r.get("status") == "truncated" and str(r.get("trace_id")) in cut_off)}
    return out


# ---------------------------------------------------------------------------------------------------------------------------- main
def run_checks(rows: list[dict[str, Any]], plan: list[tuple[str, str, int]], run_dir: Path, manifest: Optional[dict[str, Any]]) -> dict[str, Any]:
    by_key = latest_by_key(rows)
    by_cell: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in by_key.values():
        by_cell[str(rec.get("cell_id"))].append(rec)
    cut = frozenset(answer_store.cut_off_for_good(rows))
    checks = (check_grid(by_key, plan, cut) + check_settings(by_cell, run_dir) + check_prompt_and_questions(by_key, run_dir) + check_oracle(by_cell, run_dir, manifest) + check_improved(by_cell) + check_held_back(by_key, manifest) + check_cells_cut(plan) + check_content(by_key))
    levels = {c["level"] for c in checks}
    return {"verdict": FAIL if FAIL in levels else WARN if WARN in levels else PASS, "checks": checks, "readings": readings(by_cell, cut),
            "answers_in_file": len(rows), "superseded_lines": len(rows) - len(by_key)}


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--answers", required=True, help="a run folder (with answers.jsonl) or an answers.jsonl file")
    ap.add_argument("--questions", required=True, help="private JSONL of {id, ...}: the questions of the plan")
    ap.add_argument("--question-ids", help="comma list: only these questions are in the plan (default: every question in the file)")
    ap.add_argument("--cells", default=DEFAULT_CELLS, help="the cells of the plan, as for run_pilot (default: the 13 cells of run 1, D60 and D94)")
    ap.add_argument("--repetitions", type=int, default=3)
    ap.add_argument("--manifest", help="private manifest JSON of the partial corpus (for its hash and the held-back DOIs)")
    ap.add_argument("--out", help="where to write run_check.json (default: next to the answers)")
    args = ap.parse_args(argv)
    src = Path(args.answers)
    answers_path = answer_store.answers_path(src)
    run_dir = answers_path.parent
    try:
        qids = [str(r["id"]) for r in read_jsonl(Path(args.questions))]
        if args.question_ids:
            wanted = [s.strip() for s in args.question_ids.split(",") if s.strip()]
            missing = [q for q in wanted if q not in qids]
            if missing:
                raise ValueError("question id(s) not in the file: %s" % ", ".join(missing))
            qids = wanted
        if not qids:
            raise ValueError("the questions file has no questions")
        cell_ids = [c.cell for c in run_pilot.parse_cells(args.cells)]
        manifest = load_manifest(Path(args.manifest)) if args.manifest else None
        rows = read_jsonl(answers_path)
        if not rows:
            raise ValueError("no answers found in %s" % answers_path)
        if not 1 <= args.repetitions <= run_pilot.MAX_REPETITIONS:
            raise ValueError("--repetitions must be 1 to %d" % run_pilot.MAX_REPETITIONS)
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2
    result = run_checks(rows, plan_keys(cell_ids, qids, args.repetitions), run_dir, manifest)
    out = Path(args.out) if args.out else run_dir / "run_check.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"plan": {"cells": cell_ids, "questions": qids, "repetitions": args.repetitions}, **result}, indent=1, default=str), encoding="utf-8")
    print("RUN CHECK: %d cell(s) x %d question(s) x %d repetition(s) = %d planned answers" % (len(cell_ids), len(qids), args.repetitions, len(cell_ids) * len(qids) * args.repetitions))
    for c in result["checks"]:
        print("  %-5s %-34s %s" % (c["level"], c["name"], c["detail"]))
    print("\n%-40s %6s %9s %8s %11s %9s %6s %5s" % ("raw readings per cell", "ok", "median s", "p90 s", "$/answer", "$ total", "retry", "cut"))
    for cell, r in result["readings"].items():
        f = lambda v, fmt: (fmt % v) if v is not None else "-"   # noqa: E731
        print("%-40s %6d %9s %8s %11s %9s %6d %5d" % (cell, r["answers_ok"], f(r["latency_median_s"], "%.1f"), f(r["latency_p90_s"], "%.1f"), f(r["cost_per_answer_usd"], "%.4f"),
                                                      f(r["cost_total_usd"], "%.2f"), r["answers_with_retries"], r["answers_cut_off"]))
    print("\nRUN CHECK RESULT: %s · %s" % (result["verdict"], out))
    return 1 if result["verdict"] == FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
