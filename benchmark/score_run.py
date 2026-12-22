# Last updated: 2026-12-23 00:05 UTC · Claude (Fable 5.2) for Lior · D107 follow-up (Lior): a judge call the host never answered is asked ONCE more at the stage end (again_plan, ReplayJudge, ask_again, again_writer, again_stats; same pool, pace and pulse) · earlier 2026-12-22 23:22 UTC · Claude (Sonnet 5.5, advisory) · D107 (Lior): the judge pool is a LADDER 32 -> 24 -> 16: steps down on a burst of HTTP 429 and back up after a quiet spell, read from a live tally of the host's answers (HostPulse, WatchedClient); results.json gets workers_this_call.steps · earlier 2026-12-22 21:40 UTC · Claude (Sonnet 5.5) for Lior · D106: --params / --factors: FOCUSED scoring (benchmark/focus.py), own folder scoring-focus, no weights hash in its record · earlier 2026-12-22 16:10 UTC · Claude (Sonnet 5.5, advisory) · D101: the prompt rules are read from the shared prompt text (rules_in_prompt, resolve_rules, describe_rules); --rules defaults to that; the fixed pair is only the fallback · earlier 2026-12-22 13:10 UTC · Claude (Fable 5.2) for Lior · D96: cost, speed and source economy scored by code per answer (value_index.py), the value index block in results.json and in the printed summary; the quality index is unchanged · earlier 2026-12-21 23:47 UTC · Claude (Sonnet 5.5, advisory 2) · --max-cost help says the cap only stops new answers, so workers must be fewer than answers for it to bite (asked for by the BM folder session after the Pro re-score) · earlier 2026-12-21 23:26 UTC · Claude (Sonnet 5.5, A/B-feedback session) for Lior · scoring-code audit (decided by Lior): unknown class or type tag stops the run, source ids that do not fit their sources are warned about and listed in results.json · earlier 2026-12-21 22:08 UTC · Claude (Sonnet 5.5, advisory 2) · D86 --judge-model (another judge for a comparison run: own folder, run-id suffix, setup and results say which judge; live needs an explicit --max-cost) · earlier 2026-12-21 22:00 UTC · Claude (Sonnet 5.5, advisory 2) · D83 shared_quote counted per cell and printed; normaliser version in judge_setup.json and the stats · earlier 2026-12-21 21:21 UTC · Claude (Sonnet 5.5, advisory 2) · D82 a run of calibration cell(s) only says there is no order to compare (no empty 'NOT the same' line) · earlier 2026-12-21 21:17 UTC · Claude (Sonnet 5.5, advisory 2) · D82 passes the calibration set (arm, answer_record set or record flag) to summarise; the printed table marks the cell · earlier 2026-12-21 18:16 UTC · Claude (Sonnet 5.5, advisory) · D80: inputs_for marks a vendor that lists only the cited pages (QN-S4) · earlier 2026-12-21 09:23 UTC · Claude (Sonnet 5.5, advisory) · D62: per-pass scores and units in scores.jsonl; judge_setup.json beside the scores · earlier 2026-12-21 08:25 UTC · Claude (Sonnet 5.5, advisory 2) · D57: 32 workers, fall-back to 16 at the first HTTP 429 (pool_run pace), 429 counts in results and summary · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: cut-off answers scored and counted per cell with a caveat · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: flags and per-cell counts, host stats, comparison views, judge cap 18 USD, first attempts in the cost · earlier 2026-12-20 16:36 UTC · Claude (Sonnet 5.5, advisory 2) · inputs_for reads the answer with the [n] citation markers (cite_view.marked_text, built by advisory, asked for in D50 hand-off) · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · reads through answer_store (D44) · earlier 2026-12-20 13:36 UTC · Claude (Sonnet 5.5, advisory) · references wired: --references-dir and --must-not-include load and verify the frozen files, kinds derived, reference_hashes in results.json · earlier 2026-12-20 11:27 UTC · Claude (Sonnet 5.5, advisory) · D40: no source text goes to the judge by default (--source-texts switches the stored classic excerpts on) · earlier 2026-12-20 11:25 UTC · Claude (Sonnet 5.5, advisory) · source_views uses the stored passages of the classic MeatCODE cells as source text · earlier 2026-12-20 10:50 UTC · Claude (Sonnet 5.5, advisory) · NEW: the score-run, one command from a run's answers.jsonl through the recipes (judge worker pool, judge.jsonl, scores.jsonl, ST-S6 per question and cell) to the Test 1 / Test 2 report of scoring.summarise
"""Score a whole run: every answer through the recipes, every (question, cell) through ST-S6, then the index of every cell.

    python3 -m benchmark.score_run --answers data/benchmark/runs/<run> --questions <private questions file> --weights <private weights json> \\
        [--system-file <persona>] [--banned-labels <file>] [--types-file <json>] [--workers 4] [--max-cost 12] [--live --confirm-spend]

Dry (no --live): a fake judge that returns an empty-but-valid reply for any schema, so the plumbing runs end to end; the numbers mean nothing.
Live: the pinned DeepInfra judge (key from the environment) through a pool of worker threads; the pool stops taking new work when the spend
reaches --max-cost (in-flight answers finish, one per worker, so the cap bites only when workers are fewer than answers). Files in the output folder (default <run>/scoring/, private, git-ignored):
  judge.jsonl        every judge call (status, usage, cost, verdicts, quote and schema problems), appended as answers finish
  scores.jsonl       one line per answer: the scores, what was unscorable and why, the judge's notes (never scored), the checks, the cost
  consistency.jsonl  one line per (question, cell): ST-S6 over the repetitions
  results.json       the report: per cell Test 1 and Test 2 index with a seeded interval, the per-parameter table, ranks, the checks, the cost
  raw/               the judge's request and reply of every call
A re-run in the same folder scores only what is not done (an answer with a failed recipe is tried again). Only answers with status ok are
scored; failed answers, and truncated ones that have not had their re-ask yet, are listed, not scored (6C.7: an infrastructure failure is not a quality
result). D56 (Lior, 20 Dec): a cut-off answer is asked once more at the same cap; if it is cut off again it COUNTS: scored on its partial text, its row carries
`answer_cut_off`, and the summary counts them per cell with a caveat. There is NO gate
(D35): the judge's checks are numbers beside the scores and never change them.

Question types come from the questions file (a `types` list [primary, secondary] per row, else its `class`: answerable -> AP, trap -> TRAP), or
from --types-file {question_id: [primary, secondary]}. Prompt rules are read from the text of the shared prompt (--system-file, D101: a rule the prompt does not state does not count, and the
parameter that needs it leaves the index); without a prompt file they default to the two of D38; references default to none
(a keyless run: only the parameters that need no reference are in the index).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import re
import sys
import threading
import time
from collections import deque
from dataclasses import fields as dataclass_fields
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any, Callable, Iterable, Optional
from urllib.parse import urlsplit

from . import answer_store, calibration as calibration_mod, cite_view, focus as focus_mod, judge as judge_mod, model_note, recipes, references as refs_mod, scoring, value_index
from .answer_store import latest_rows, read_jsonl      # the one reader of the answers (D44)
from .fakes import FakeDeepInfraServer, schema_reply

DEFAULT_RULES = ("reading_line", "paraphrase_only")      # D38: what the shared prompt stated on 21 Dec; since D101 only the fallback when no prompt text is given
# D101 (Lior, 22 Dec 2026): the rules follow the TEXT of the shared prompt, so an edit of the prompt changes what is scored without a code change. A parameter that
# `requires` a rule counts only when the prompt states it (scoring.question_weights); the weights table is never edited for this.
RULE_PATTERNS = {
    "reading_line": re.compile(r"\bwe read this as\b", re.I),                       # the opening line the prompt asks for (ST-B1)
    "paraphrase_only": re.compile(r"paraphras|\bno quotation marks\b|\bno quotes\b|\bdo not quote\b", re.I),             # own wording, no quotes (ST-B3)
    "word_cap": re.compile(r"\b(?:at most|no more than|up to|maximum of|not more than|under|within|fewer than)\s+\d[\d,]*\s+words\b", re.I),   # a word limit on the ANSWER (ST-B6)
}
NOTE_SECTION = re.compile(r"^\s*END WITH YOUR OWN NOTE\b", re.I | re.M)         # the model's own note has its own word limit: not an answer cap


def rules_in_prompt(text: str) -> tuple[str, ...]:
    """The prompt rules the shared prompt text really states (D101). The section that asks for the model's own note is left out first: its "at most 80 words"
    is not a cap on the answer."""
    m = NOTE_SECTION.search(text or "")
    body = (text or "")[:m.start()] if m else (text or "")
    return tuple(rule for rule, pattern in RULE_PATTERNS.items() if pattern.search(body))


def resolve_rules(arg: Optional[str], persona: Optional[str] = None) -> tuple[list[str], str]:
    """(rules, where they came from). `--rules` given: exactly that list. Else the prompt text, when there is one. Else the D38 pair, and the second value says so."""
    if arg is not None:
        return [s.strip() for s in arg.split(",") if s.strip()], "--rules"
    if persona is not None and persona.strip():
        return list(rules_in_prompt(persona)), "the text of the shared prompt"
    return list(DEFAULT_RULES), "the default (no prompt text was given)"


def describe_rules(rules: Iterable[str], table: Optional[scoring.WeightTable] = None) -> str:
    """One line for the plan and the scoring log: which prompt rules count, which do not, and which parameters leave the index because of that."""
    have = set(rules)
    known = set(RULE_PATTERNS) | {r for spec in (table.params.values() if table is not None else ()) for r in spec.requires}
    off = sorted(known - have)
    out = "rules counted: %s" % (", ".join(sorted(have)) or "none")
    if off:
        gated = sorted(pid for pid, spec in (table.params.items() if table is not None else ()) if any(r in off for r in spec.requires))
        out += " / not counted (the prompt does not state them): %s%s" % (", ".join(off), (" -> out of the index: " + ", ".join(gated)) if gated else "")
    return out
PASSFAIL_PARAMS = tuple(sorted(p for p, r in recipes.RECIPES.items() if r.shape == "passfail"))   # D51: the pass/fail recipes: the two comparison views read them
MAX_WORKERS = 32                                         # D57 (Lior): the judge stage runs 32 answers at once (the maximum was 16)
FALLBACK_WORKERS = 16                                    # D57: the lowest level the pool steps down to (D107: it steps 32 -> 24 -> 16 on a burst of HTTP 429 from the judge host and climbs back after a quiet spell)
# D107 (Lior): the adaptive pool. FIRST CALIBRATION from ONE rehearsal (the mock, 22 Dec: 1,293 judge calls, 41 HTTP 429 = 3 %; 7 of them in the first 30 minutes at about
# 30 calls in flight, then 34 in ten minutes in the tail): the numbers below are a starting point, to be re-read from run 1's own record (workers_this_call.steps).
STEP_LEVELS = (24, FALLBACK_WORKERS)                     # the levels below the asked one, in order (a level at or above the asked one is left out)
WINDOW_S = 600.0                                         # a step down looks at the host's answers of the last 10 minutes (or since the last step, if that is shorter)
STEP_DOWN_MIN_429 = 3                                    # ... needs at least this many HTTP 429 in that window ...
STEP_DOWN_SHARE = 0.03                                   # ... and at least this share of the requests in it (the mock's early rate was 0.7 %)
STEP_COOLDOWN_S = 300.0                                  # at least this long after any step before the next one (so a step has time to show its effect)
QUIET_S = 900.0                                          # a step back up needs this long without a single HTTP 429 ...
QUIET_MIN_REQUESTS = 100                                 # ... with at least this many requests in it (a silent host is not a quiet one)
TICK_S = 15.0                                            # the pool looks at the host's answers at least this often, not only when an answer finishes
DEFAULT_MAX_COST = 18.0                                  # USD; D51: three passes on 195 answers (180 since D60) is about 13.3 USD (12.3) at the measured figures, so this is a stop for a runaway
CLASS_TYPES = {"answerable": "AP", "trap": "TRAP"}       # sheet_sync.CLASS_TYPES must stay equal (a test checks); any other class needs a `types` list


# ------------------------------------------------------------------------------------------------------------------------ inputs
def load_types(questions: dict[str, dict[str, Any]], types_file: Optional[Path] = None) -> dict[str, tuple[str, Optional[str]]]:
    """Audit 21 Dec 2026: a class this table does not know, or a type tag the weights table does not have, STOPS the run (ValueError, before any spend).
    Before, an unknown class (for example "practical") became AP without a word, so the practical-only parameters (QL-S5, ST-B7) were never asked."""
    override = json.loads(types_file.read_text(encoding="utf-8")) if types_file else {}
    out: dict[str, tuple[str, Optional[str]]] = {}
    for qid, row in questions.items():
        given = override.get(qid) or row.get("types")
        if given:
            out[qid] = (str(given[0]), str(given[1]) if len(given) > 1 and given[1] else None)
        else:
            cls = str(row.get("class", "answerable")).lower()
            if cls not in CLASS_TYPES:
                raise ValueError("question %r has class %r, which has no type (known: %s); give it a `types` list or add the class" % (qid, cls, ", ".join(sorted(CLASS_TYPES))))
            out[qid] = (CLASS_TYPES[cls], None)
        for tag in out[qid]:
            if tag is not None and tag not in recipes.KNOWN_TYPES:
                raise ValueError("question %r has the type tag %r, which the weights table does not have (known: %s)" % (qid, tag, ", ".join(recipes.KNOWN_TYPES)))
    return out


def source_id_problem(rec: dict[str, Any]) -> str:
    """Audit 21 Dec 2026: "" when the sources of a record can be matched to the [n] markers of its answer, else what is wrong. A MeatCODE answer lists
    its source ids (`settings.source_ids_in_order`); when that list does not fit the sources, `source_views` falls back to the positions 1..n, and every
    [101] then fails ST-B4 and QN-S4. The fallback stays (it is right for a model cell, whose list is absent); the run now says so."""
    ids = (rec.get("settings") or {}).get("source_ids_in_order")
    if ids is None:
        return ""
    rows = rec.get("sources") or []
    if not isinstance(ids, list):
        return "source_ids_in_order is not a list"
    if len(ids) != len(rows):
        return "source_ids_in_order has %d ids for %d sources (positions 1..n are used instead)" % (len(ids), len(rows))
    blank = sum(1 for i in ids if i is None or not str(i).strip())
    return "%d source(s) have no id and cannot be cited" % blank if blank else ""


def source_views(rec: dict[str, Any], source_texts: bool = False) -> tuple[recipes.SourceView, ...]:
    """The sources of an answer as the recipes see them. A MeatCODE answer cites its own source ids ([101]); a model's sources are numbered
    1.. in the order the vendor returned them. D40 (20 Dec): NO source text goes to the judge for any cell, so by default every source has no text
    and the recipes that need it (QN-S2a, QN-S2b, QN-S5, QL-B3) read `unscorable`. `source_texts=True` (the --source-texts switch, off) uses the
    excerpts the classic MeatCODE cells stored from the server's report (each one checked against its hash by the adapter)."""
    ids = (rec.get("settings") or {}).get("source_ids_in_order")
    rows = rec.get("sources") or []
    use = ids if isinstance(ids, list) and len(ids) == len(rows) else [i + 1 for i in range(len(rows))]
    return tuple(recipes.SourceView(str(use[i]), str(s.get("url") or ""), str(s.get("title") or ""), passage_text(s) if source_texts else "")
                 for i, s in enumerate(rows))


def passage_text(source: dict[str, Any]) -> str:
    """The stored excerpts of one source (classic MeatCODE cells), joined in order; "" when there are none."""
    passages = source.get("passages")
    if not isinstance(passages, list):
        return ""
    return "\n\n".join(p.strip() for p in passages if isinstance(p, str) and p.strip())


def inputs_for(rec: dict[str, Any], question: dict[str, Any], qtype: str, persona: str, banned: tuple[str, ...], source_texts: bool = False,
               reference_kwargs: Optional[dict[str, Any]] = None) -> recipes.AnswerInputs:
    """`reference_kwargs`: the frozen references of this question (references.load_references(...).kwargs: pool, persona_flags, parts, must_not_include)."""
    return recipes.AnswerInputs(question=str(question["text"]), answer=model_note.body(cite_view.marked_text(rec)), qtype=qtype, sources=source_views(rec, source_texts),
                                persona=persona, banned_labels=banned, trace_id=str(rec.get("trace_id") or ""),
                                sources_cited_only=str(rec.get("vendor") or "") in recipes.CITED_ONLY_VENDORS, **(reference_kwargs or {}))


def judge_cost(records: Iterable[Any]) -> float:
    """What the records cost, the discarded first attempt of a re-ask included (D51: it was paid for)."""
    return round(sum(r.spent_usd() for r in records), 6)


def load_all_references(ref_dir: Path, questions: dict[str, dict[str, Any]], persona: str, must_not_path: Optional[Path]
                        ) -> tuple[dict[str, refs_mod.Loaded], list[str], dict[str, Any]]:
    """The frozen references of every question (verified: hash, the question and the persona they were made for) -> ({question id: Loaded}, the kinds
    of reference that exist for the run, {question id: hashes} for the results file). `type_tag` needs no file and always exists. Raises
    ReferenceFileError (the caller stops: a reference made for another question or text must never be used quietly)."""
    must_not, mni_sha = refs_mod.load_must_not_include(must_not_path) if must_not_path else (None, "")
    loaded = {qid: refs_mod.load_references(ref_dir, qid, str(q["text"]), persona=persona, must_not_include=must_not, must_not_include_sha256=mni_sha)
              for qid, q in questions.items()}
    kinds = ["type_tag"]
    for kind in (refs_mod.KIND_POOL, refs_mod.KIND_PERSONA, "must_not_include"):
        if any(kind not in l.missing for l in loaded.values()):
            kinds.append(kind)
    return loaded, kinds, {qid: l.hashes for qid, l in loaded.items()}


SETUP_FILE = "judge_setup.json"
CODE_FILES = ("recipes.py", "judge.py", "cite_view.py", "score_run.py", "scoring.py", "references.py", "model_note.py")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def judge_slug(model: str) -> str:
    """D86: a short folder / run-id label for a judge model, e.g. 'deepseek-ai/DeepSeek-V4-Pro-0813' -> 'deepseek-v4-pro-0813'."""
    return re.sub(r"[^a-z0-9.]+", "-", model.split("/")[-1].lower()).strip("-")


def judge_setup(cfg: judge_mod.JudgeConfig, *, run_id: str, workers: int, table: Optional[scoring.WeightTable], questions_path: Path,
                questions: dict[str, dict[str, Any]], persona: str, persona_path: Optional[Path], banned: tuple[str, ...], rules: list[str],
                references: list[str], ref_hashes: dict[str, Any], references_dir: Optional[Path], must_not_path: Optional[Path], source_texts: bool,
                types: dict[str, tuple[str, Optional[str]]]) -> dict[str, Any]:
    """D62: everything that fixes what the judge did, for the sheet's judge-setup tab and for the record: the pinned model and how it was asked, the
    passes, the recipe set (and a hash of the code that holds the prompts), the weights version, the persona prompt, the questions file and each
    question by hash, the banned labels (count and hash), what source text the judge sees, and where the frozen references live. HASHES AND NAMES ONLY:
    no question text, persona text, banned label or answer is in it. Written once at the start of every scoring call (the same inputs give the same
    file apart from the time)."""
    here = Path(__file__).resolve().parent
    return {
        "run_id": run_id, "written_at": answer_store.now_iso(),
        "judge": {**cfg.settings(), "host": urlsplit(cfg.base_url).hostname or "", "config_sha256": cfg.sha256(), "reask": cfg.reask,
                  "max_attempts": cfg.max_attempts, "timeout_s": cfg.timeout_s},
        "judge_is_pinned": cfg.model == judge_mod.DEFAULT_MODEL, "pinned_judge": judge_mod.DEFAULT_MODEL,     # D86: a different judge is a comparison run, not a benchmark score run
        "passes": {"count": len(judge_mod.ORDERS), "orders": list(judge_mod.ORDERS)},
        "quote_normaliser": judge_mod.QUOTE_NORMALISER_VERSION,                       # D83: a quote-problem count is comparable only within one version
        "workers": workers,
        "recipes": recipes.describe(),
        "weights": {"version": table.version, "sha256": table.sha256} if table is not None else None,
        "persona": {"file": persona_path.name if persona_path else "", "sha256": judge_mod.sha256_text(persona) if persona else ""},
        "questions_file": {"name": questions_path.name, "sha256": file_sha256(questions_path) if questions_path.is_file() else ""},
        "question_sha256": {qid: judge_mod.sha256_text(str(q.get("text") or "")) for qid, q in questions.items()},
        "question_types": {qid: list(t) for qid, t in types.items()},
        "banned_labels": {"count": len(banned), "sha256": judge_mod.sha256_text("\n".join(banned)) if banned else ""},
        "source_text_to_judge": "stored excerpts of the classic MeatCODE cells" if source_texts else "none (D40)",
        "answer_form": "cite_view.marked_text, then model_note.body (the [n] markers; the model's own note is cut off)",
        "rules_in_prompt": list(rules), "references": list(references), "reference_hashes": ref_hashes,
        "references_dir": str(references_dir.resolve()) if references_dir else "", "must_not_include_file": str(must_not_path.resolve()) if must_not_path else "",
        "code_sha256": {name: file_sha256(here / name)[:12] for name in CODE_FILES if (here / name).is_file()},
    }


# ------------------------------------------------------------------------------------------------------------------------ one unit
def score_one(judge: judge_mod.Judge, rec: dict[str, Any], inp: recipes.AnswerInputs, qtype: str, run_id: str,
              include_references: bool = False, params: Optional[list[str]] = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """-> (the scores.jsonl row, the judge.jsonl rows). An exception inside a recipe becomes an `error` row, never a crash of the pool."""
    base = {"run_id": run_id, "trace_id": rec.get("trace_id"), "cell": rec.get("cell_id"), "question_id": rec.get("question_id"),
            "repetition": rec.get("repetition", 1), "qtype": qtype, **({"answer_cut_off": True} if rec.get("status") == "truncated" else {}),
            **({focus_mod.MARK: list(params)} if params is not None else {})}                    # D106: a focused score row carries the parameters it was asked for
    try:
        res = recipes.score_answer(judge, inp, run_id=run_id, include_references=include_references,
                                   params=focus_mod.split(params)["recipe"] if params is not None else None)
    except Exception as exc:
        return {**base, "error": "%s: %s" % (type(exc).__name__, str(exc)[:200])}, []
    records = [j for r in res.results for j in r.judge_records]
    status = {r.param: r.status for r in res.results}
    v_scores, v_notes = value_index.answer_scores(rec, res.scores.get("QN-S3"), len(inp.sources))      # D96: code only, weight 0 in the quality index
    if params is not None:                                                                              # D106: only the value parameters that were asked for
        want = set(focus_mod.split(params)["value"])
        v_scores, v_notes = {k: v for k, v in v_scores.items() if k in want}, {k: v for k, v in v_notes.items() if k in want}
    res.scores.update(v_scores)
    res.notes.update(v_notes)
    status.update({p: "scored" if v is not None else "na" for p, v in v_scores.items()})
    return ({**base, "scores": res.scores, "unscorable": res.unscorable, "recipe_status": status,
             "notes": res.notes, "checks": res.checks, "graded_scores": res.graded, "flags": res.flags,
             "pass_scores": pass_scores_of(res.results), "units": {r.param: r.units for r in res.results if r.units},
             "judge_cost_usd": judge_cost(records)}, [j.to_json() for j in records])


def pass_scores_of(results: Iterable[Any]) -> dict[str, list[Optional[float]]]:
    """D62: each judged recipe's score per judge pass, indexed by pass number (pass 1 first); None where a pass gave no usable reply or no score. The
    recipe's own score is the mean of the passes that came back ok, so a None here is a pass that did not count. A recipe the code scored without a judge
    call (a code recipe, or nothing to list) has no entry: its score is the whole story."""
    out: dict[str, list[Optional[float]]] = {}
    for r in results:
        if not r.judge_records:
            continue
        ok_scores = iter(r.pass_scores)
        by_pass: dict[int, Optional[float]] = {}
        for rec in r.judge_records:
            if rec.status == "ok" and rec.verdicts is not None:
                by_pass[rec.pass_no] = next(ok_scores, None)
        out[r.param] = [by_pass.get(n) for n in range(1, max(rec.pass_no for rec in r.judge_records) + 1)]
    return out


def score_group(judge: judge_mod.Judge, qid: str, cell: str, question: str, texts: list[str], run_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    base = {"run_id": run_id, "cell": cell, "question_id": qid, "n_answers": len(texts)}
    try:
        res = recipes.score_consistency(judge, question, texts, run_id=run_id, trace_id="%s|%s" % (cell, qid))
    except Exception as exc:
        return {**base, "status": "error", "reason": "%s: %s" % (type(exc).__name__, str(exc)[:200])}, []
    return ({**base, "status": res.status, "score": res.score, "reason": res.reason, "note": res.note, "agreement": res.agreement, "flags": res.flags,
             "judge_cost_usd": judge_cost(res.judge_records)}, [j.to_json() for j in res.judge_records])


# ------------------------------------------------------------------------------------------------------ the stage-end re-ask of failed judge calls
# D107 follow-up (decided by Lior, 22 Dec 2026, after the mock rehearsal): a judge call that got no usable reply from the host (three attempts met HTTP 429, a
# timeout or a 5xx) used to stay failed for good, so its recipe kept the mean of one or two passes. Such a call is now asked ONCE more when the stage's other
# work is done (the host is quieter then), and also at the end of a later resume if the stage stopped before. Only that call is asked: the answer's other
# calls are read back from judge.jsonl and the answer's row is computed again from the stored verdicts and the new one. A call that fails again stays
# failed, is never asked a third time, and its recipe keeps its single_pass / two_pass mark. No change to the passes, the parameters, the weights or the judge.
NO_REPLY_MARK = "No usable reply"                 # judge.Judge._ask writes this when every attempt met a busy or silent host (a test pins the two together)
AGAIN_SUFFIX = ".again"                           # in the raw file names of a re-asked call, so the failed call's files stay beside it


def call_key(row: dict[str, Any]) -> tuple[str, str, int]:
    return str(row.get("answer_trace_id")), str(row.get("recipe")), int(row.get("pass_no") or 0)


def latest_calls(judge_rows: Iterable[dict[str, Any]]) -> dict[tuple[str, str, int], dict[str, Any]]:
    """The judge record that counts for each (answer or group, recipe, pass): the last line wins, as everywhere."""
    return {call_key(j): j for j in judge_rows}


def wants_again(row: dict[str, Any]) -> bool:
    """A call the host never answered and that has not had its one re-ask yet. A refused key, a wrong model or a bad request is not asked again."""
    return row.get("status") == "failed" and not row.get("asked_again") and any(NO_REPLY_MARK in str(e) for e in (row.get("errors") or []))


def again_plan(judge_rows: Iterable[dict[str, Any]]) -> dict[str, list[tuple[str, str, int]]]:
    """answer trace id (or 'cell|question' of an ST-S6 group) -> its calls that are to be asked once more."""
    plan: dict[str, list[tuple[str, str, int]]] = {}
    for key, row in latest_calls(judge_rows).items():
        if wants_again(row):
            plan.setdefault(key[0], []).append(key)
    return plan


def again_stats(judge_rows: list[dict[str, Any]]) -> dict[str, int]:
    """What the stage-end re-ask did, over every call of the run: asked = calls asked once more, ok = of those, the ones that came back usable,
    still_failed = asked again and failed again (their recipes keep the mark), not_asked_yet = failed calls still waiting for their re-ask (a stage that
    stopped before its end), not_ok_now = calls whose record that counts is not ok, whatever the reason."""
    latest = latest_calls(judge_rows)
    again = [j for j in judge_rows if j.get("asked_again")]
    return {"asked": len(again), "ok": sum(1 for j in again if j.get("status") == "ok"), "still_failed": sum(1 for j in again if j.get("status") != "ok"),
            "not_asked_yet": sum(1 for j in latest.values() if wants_again(j)), "not_ok_now": sum(1 for j in latest.values() if j.get("status") != "ok")}


class ReplayMismatch(Exception):
    """A stored judge record does not belong to the prompt that is being asked now (the inputs changed since it was written)."""


class ReplayJudge:
    """A judge that answers from the stored records of one answer and really asks only the calls that failed (`wants_again`), once. One per task.
    `asked` holds the new records (the only ones that cost anything and the only ones to append to judge.jsonl)."""

    def __init__(self, judge: Any, stored: dict[tuple[str, str, int], dict[str, Any]]):
        self.judge, self.stored, self.asked = judge, stored, []
        self._fields = {f.name for f in dataclass_fields(judge_mod.JudgeRecord)}

    def call(self, **kw: Any) -> judge_mod.JudgeRecord:
        key = (str(kw["answer_trace_id"]), str(kw["recipe"]), int(kw["pass_no"]))
        row = self.stored.get(key)
        if row is None:
            raise ReplayMismatch("no stored judge record for %s %s pass %d" % key)
        if row.get("prompt_sha256") != judge_mod.sha256_text(kw["system"] + "\n\x00\n" + kw["user"]):
            raise ReplayMismatch("the stored judge record of %s %s pass %d was made for another prompt" % key)
        if not wants_again(row):
            return judge_mod.JudgeRecord(**{k: v for k, v in row.items() if k in self._fields})
        rec = self.judge.call(**kw, suffix=AGAIN_SUFFIX)
        rec.asked_again = {"first_status": row.get("status"), "first_started_at": row.get("started_at"), "first_attempts": row.get("attempts"),
                           "first_errors": [str(e)[:120] for e in (row.get("errors") or [])][:6]}
        rec.notes.append("The first call got no usable reply from the host; asked once more at the end of the stage.")
        self.asked.append(rec)
        return rec

    def __getattr__(self, name: str) -> Any:
        return getattr(self.judge, name)


def ask_again(judge: Any, stored: dict[tuple[str, str, int], dict[str, Any]],
              score: Callable[[Any], tuple[dict[str, Any], list[dict[str, Any]]]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """One task of the re-ask pool: `score(replay_judge)` computes the answer's (or group's) row again. -> (row, the NEW judge rows only). The row carries
    `asked_again` {calls, ok}; a row that could not be computed again carries `error` (or status error) and is not written by `again_writer`."""
    rj = ReplayJudge(judge, stored)
    row, _ = score(rj)
    new = [r.to_json() for r in rj.asked]
    return {**row, "asked_again": {"calls": len(new), "ok": sum(1 for r in new if r.get("status") == "ok")}}, new


def rows_cost(judge_rows: Iterable[dict[str, Any]]) -> float:
    return round(sum(float(j.get("reported_cost_usd") or j.get("cost_usd") or 0.0)
                     + float((j.get("first_attempt") or {}).get("reported_cost_usd") or (j.get("first_attempt") or {}).get("cost_usd") or 0.0) for j in judge_rows), 6)


def again_writer(row_path: Path, judge_path: Path, problems: list[str]) -> Callable[[dict[str, Any], list[dict[str, Any]]], float]:
    """The handler of the re-ask pool: the new judge rows always go to judge.jsonl (they were paid for); the recomputed row goes to `row_path` only when it
    could be computed (else the earlier row stays the one that counts and the reason is kept in `problems`). Returns the cost of the NEW calls only."""
    def handle(row: dict[str, Any], new_rows: list[dict[str, Any]]) -> float:
        with judge_path.open("a", encoding="utf-8") as fh:
            for j in new_rows:
                fh.write(json.dumps(j, ensure_ascii=False, default=str) + "\n")
        if "error" in row or row.get("status") == "error":
            problems.append(str(row.get("error") or row.get("reason") or "unknown")[:200])
        elif new_rows:
            with row_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        return rows_cost(new_rows)
    return handle


# ------------------------------------------------------------------------------------------------------------------------ the pool
def count_429(judge_rows: list[dict[str, Any]]) -> int:
    """How often the judge host answered HTTP 429 in these judge records (every retried 429 is an entry in a record's errors)."""
    return sum(1 for j in judge_rows for e in (j.get("errors") or []) if "HTTP 429" in str(e))


class HostPulse:
    """D107: a live tally of what the judge host answered: one entry per request (time, requests, HTTP 429), written from any thread. The pool reads
    it to see a burst of 429 while the answers are still running (an answer takes the better part of an hour; its record shows its 429 only when it ends)."""
    KEEP_S = 3600.0

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock, self._lock, self._events = clock, threading.Lock(), deque()

    def note(self, requests: int = 1, http_429: int = 0) -> None:
        now = self.clock()
        with self._lock:
            self._events.append((now, requests, http_429))
            while self._events and now - self._events[0][0] > self.KEEP_S:
                self._events.popleft()

    def window(self, seconds: float) -> tuple[int, int]:
        """-> (requests, HTTP 429) noted AFTER the moment `seconds` ago (an entry exactly that old is out)."""
        edge = self.clock() - seconds
        with self._lock:
            kept = [e for e in self._events if e[0] > edge]
        return sum(e[1] for e in kept), sum(e[2] for e in kept)


class WatchedClient:
    """D107: the judge's HTTP client, with every request noted in a HostPulse (a refused or timed-out request counts as a request, not as a 429).
    Everything else is passed straight through, so the judge cannot tell the difference."""

    def __init__(self, client: Any, pulse: HostPulse):
        self._client, self.pulse = client, pulse

    def request(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, str], str]:
        try:
            status, headers, text = self._client.request(*args, **kwargs)
        except BaseException:
            self.pulse.note(1, 0)
            raise
        self.pulse.note(1, 1 if status == 429 else 0)
        return status, headers, text

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)


def ladder(asked: int) -> list[int]:
    """D107: the levels the pool can stand on, highest first: the asked one, then STEP_LEVELS below it. At or under FALLBACK_WORKERS there is nothing to step to."""
    return [asked] + [lv for lv in STEP_LEVELS if lv < asked]


def next_level(levels: list[int], now_level: int, since_change_s: float, pulse: HostPulse) -> tuple[int, str]:
    """D107: the level the pool should stand on given what the host answered lately -> (level, why); (now_level, "") when nothing changes.
    DOWN one level: at least STEP_DOWN_MIN_429 HTTP 429 and STEP_DOWN_SHARE of the requests in the last WINDOW_S (or since the last step, if that is shorter: a step is judged
    only by what came after the one before it), and STEP_COOLDOWN_S since the last step. UP one level: QUIET_S since the last step with no HTTP 429 at all in the last QUIET_S
    and at least QUIET_MIN_REQUESTS requests in it. `since_change_s` is infinite until the pool has made its first step."""
    i = next((k for k, lv in enumerate(levels) if lv <= now_level), len(levels) - 1)          # a level the ladder does not have counts as the next one below it
    if since_change_s >= STEP_COOLDOWN_S and i < len(levels) - 1:
        reqs, n = pulse.window(min(WINDOW_S, since_change_s))
        if n >= STEP_DOWN_MIN_429 and n >= STEP_DOWN_SHARE * reqs:
            return levels[i + 1], "%d HTTP 429 in %d requests in the last %d minutes" % (n, reqs, round(min(WINDOW_S, since_change_s) / 60))
    if since_change_s >= QUIET_S and i > 0:
        reqs, n = pulse.window(QUIET_S)
        if n == 0 and reqs >= QUIET_MIN_REQUESTS:
            return levels[i - 1], "no HTTP 429 in %d requests in the last %d minutes" % (reqs, round(QUIET_S / 60))
    return now_level, ""


def pool_run(tasks: Iterable[Callable[[], tuple[dict[str, Any], list[dict[str, Any]]]]], workers: int, max_cost: Optional[float],
             handle: Callable[[dict[str, Any], list[dict[str, Any]]], float], *, pace: Optional[dict[str, Any]] = None,
             notice: Callable[[str], None] = print, pulse: Optional[HostPulse] = None) -> tuple[float, bool]:
    """Run the tasks on up to `workers` threads. `handle(row, judge_rows)` runs on the calling thread (the only writer) and returns the cost of
    that unit. New work is taken only while the spend is under `max_cost`. -> (spend, stopped_by_the_cap).
    D107 (Lior), the adaptive pool (it replaced D57's one-way drop to 16 at the first HTTP 429): above FALLBACK_WORKERS the pool stands on a ladder (`ladder`: 32, 24, 16)
    and moves ONE step at a time, by what the judge host answered lately (`next_level`): down on a burst of HTTP 429, back up after a quiet spell. It looks at least every
    TICK_S seconds, not only when an answer finishes. A step changes how many NEW answers start (what is running is never cut; each 429 is retried with the host's
    Retry-After back-off, so no answer is lost), so a step down shows as running answers finish. `pulse` is the live tally of the host's answers (score_run builds the judge on a
    WatchedClient that fills it); without one, the pool fills its own from each finished answer's records (the calls and the 429 they list). `pace` is a dict the caller keeps:
    it carries the level into the next pool_run of the same stage and says what happened (workers_asked, workers_now, units, http_429, fell_back_after_units = the answers done
    at the first step down, steps = every step as {after_units, at_min, from, to, why})."""
    pace = pace if pace is not None else {}
    pace.setdefault("workers_asked", workers)
    pace.setdefault("workers_now", workers)
    pace.setdefault("units", 0)
    pace.setdefault("http_429", 0)
    pace.setdefault("steps", [])
    own = pulse is None
    pulse = pulse if pulse is not None else HostPulse()
    levels = ladder(workers)
    t_start = pulse.clock()
    last_change: list[Optional[float]] = [None]                          # when the pool last stepped (None: not yet in this pool_run)
    spent, stopped, pending, it = 0.0, False, set(), iter(tasks)

    def adapt() -> None:
        now_level = int(pace["workers_now"])
        level, why = next_level(levels, now_level, math.inf if last_change[0] is None else pulse.clock() - last_change[0], pulse)
        if level == now_level:
            return
        pace["workers_now"] = level
        last_change[0] = pulse.clock()
        pace["steps"].append({"after_units": pace["units"], "at_min": round((last_change[0] - t_start) / 60, 1), "from": now_level, "to": level, "why": why})
        if level < now_level and pace.get("fell_back_after_units") is None:
            pace["fell_back_after_units"] = pace["units"]
        notice("judge host: %s %d answers at a time after %d answers done (%s). What is running finishes; each 429 is retried with a back-off, so nothing is lost." % (
            "stepping down to" if level < now_level else "back up to", level, pace["units"], why))

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        def fill() -> None:
            while len(pending) < max(1, min(workers, int(pace["workers_now"]))) and not stopped:
                try:
                    pending.add(pool.submit(next(it)))
                except StopIteration:
                    return
        fill()
        while pending:
            done, _ = wait(pending, timeout=TICK_S, return_when=FIRST_COMPLETED)
            for fut in done:
                pending.discard(fut)
                row, judge_rows = fut.result()
                spent += handle(row, judge_rows)
                pace["units"] += 1
                n = count_429(judge_rows)
                pace["http_429"] += n
                if own:                                                   # no live tally: the finished answer's records are the evidence
                    pulse.note(len(judge_rows), n)
            adapt()
            if max_cost is not None and spent >= max_cost:
                stopped = True
            fill()
    return round(spent, 6), stopped


# ------------------------------------------------------------------------------------------------------------------------ the summary
def build_rows(score_rows: list[dict[str, Any]], consistency_rows: list[dict[str, Any]], value_params: Iterable[str] = ()) -> list[dict[str, Any]]:
    """The rows scoring.summarise reads: the scored answers (the last line of an answer wins), each with its ST-S6 value when the
    (question, cell) group has one. D96: the code scores of value_index.PARAMS are passed on only for the ids in `value_params` (the ones the
    weights table knows), so a table without them still scores the run."""
    drop = set(value_index.PARAMS) - set(value_params)
    st_s6 = {(r["cell"], r["question_id"]): r["score"] for r in consistency_rows if r.get("status") == "scored" and r.get("score") is not None}
    latest: dict[str, dict[str, Any]] = {}
    for r in score_rows:
        if "error" not in r and r.get("trace_id"):
            latest[r["trace_id"]] = r
    rows = []
    for r in latest.values():
        scores = {k: v for k, v in r["scores"].items() if k not in drop}
        if (r["cell"], r["question_id"]) in st_s6:
            scores["ST-S6"] = st_s6[(r["cell"], r["question_id"])]
        rows.append({"cell": r["cell"], "question_id": r["question_id"], "repetition": r["repetition"], "scores": scores, "checks": r.get("checks"),
                     "graded_scores": r.get("graded_scores") or {}, "flags": r.get("flags") or {}})
    return rows


FLAG_NAMES = ("single_pass", "two_pass", "retried", "quote_not_found", "schema_problem", "flipped_between_passes", "truncated", "passes_far_apart", "shared_quote")


def _percentile(values: list[float], q: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(math.ceil(q * len(ordered))) - 1)], 2)


def flag_counts(score_rows: list[dict[str, Any]], consistency_rows: Optional[list[dict[str, Any]]] = None) -> dict[str, dict[str, Any]]:
    """D51: per cell, how many recipe scores carry each mark (and, for `quote_not_found`, the mean share). Marks only: nothing here changes a score.
    An answer's row stores {recipe: {mark: value}}; an ST-S6 group's row stores {mark: value}."""
    latest = {r["trace_id"]: r for r in score_rows if r.get("trace_id") and "error" not in r}
    units: list[tuple[str, int, list[dict[str, Any]]]] = [(r.get("cell") or "?", len(r.get("recipe_status") or {}), list((r.get("flags") or {}).values()))
                                                            for r in latest.values()]
    units += [(r.get("cell") or "?", 1, [r.get("flags") or {}]) for r in (consistency_rows or []) if r.get("status") == "scored"]
    out: dict[str, dict[str, Any]] = {}
    for cell, n_recipes, per_recipe in units:
        c = out.setdefault(str(cell), {"recipe_scores": 0, "marked": 0, **{k: 0 for k in FLAG_NAMES}, "quote_not_found_mean_share": None, "_shares": []})
        c["recipe_scores"] += n_recipes
        for flags in per_recipe:
            for k in FLAG_NAMES:
                if flags.get(k):
                    c[k] += 1
            if flags.get("quote_not_found"):
                c["_shares"].append(float(flags["quote_not_found"]))
    for cell, c in out.items():
        shares = c.pop("_shares")
        c["quote_not_found_mean_share"] = round(sum(shares) / len(shares), 3) if shares else None
        c["marked"] = sum(c[k] for k in FLAG_NAMES)
    return dict(sorted(out.items()))


def cut_off_counts(score_rows: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """D56: per cell, how many scored answers were cut off at the output cap even after their one re-ask (scored on the partial text) of how many scored."""
    latest = {r["trace_id"]: r for r in score_rows if r.get("trace_id") and "error" not in r}
    out: dict[str, dict[str, int]] = {}
    for r in latest.values():
        c = out.setdefault(str(r.get("cell") or "?"), {"answers_scored": 0, "cut_off": 0})
        c["answers_scored"] += 1
        c["cut_off"] += 1 if r.get("answer_cut_off") else 0
    return {k: v for k, v in sorted(out.items()) if v["cut_off"]}


def host_stats(judge_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """D51 item 7: how the judge host behaved in this run: seconds a call took, how often it answered 429, which model name it sent back, and
    how much of the prompt it read from its cache (None where the usage block did not say)."""
    lat = [float(j.get("latency_s") or 0.0) for j in judge_rows if j.get("latency_s")]
    prompt = sum(int((j.get("usage") or {}).get("prompt_tokens") or 0) for j in judge_rows)
    reported = [j for j in judge_rows if ((j.get("usage") or {}).get("prompt_tokens_details") or {}).get("cached_tokens") is not None]
    cached = sum(int(((j.get("usage") or {}).get("prompt_tokens_details") or {}).get("cached_tokens") or 0) for j in reported)
    models: dict[str, int] = {}
    for j in judge_rows:
        models[str(j.get("model_returned") or "")] = models.get(str(j.get("model_returned") or ""), 0) + 1
    asked = sum(1 for _ in judge_rows) + sum(1 for j in judge_rows if j.get("first_attempt"))
    n429 = count_429(judge_rows)
    return {"requests_made": asked, "latency_s_mean": round(sum(lat) / len(lat), 2) if lat else None, "latency_s_median": _percentile(lat, 0.5),
            "latency_s_p95": _percentile(lat, 0.95), "latency_s_max": round(max(lat), 2) if lat else None, "http_429": n429,
            "share_429": round(n429 / asked, 4) if asked else None, "model_returned": dict(sorted(models.items())),
            "cached_prompt_tokens": cached if reported else None, "prompt_tokens": prompt,
            "cached_share": round(cached / prompt, 3) if reported and prompt else None,
            "usage_blocks_with_cached_count": len(reported)}


def run_stats(score_rows: list[dict[str, Any]], consistency_rows: list[dict[str, Any]], judge_rows: list[dict[str, Any]]) -> dict[str, Any]:
    latest = {r["trace_id"]: r for r in score_rows if r.get("trace_id")}
    unscorable: dict[str, int] = {}
    failed = 0
    for r in latest.values():
        for param, why in (r.get("unscorable") or {}).items():
            unscorable[param] = unscorable.get(param, 0) + 1
        failed += sum(1 for s in (r.get("recipe_status") or {}).values() if s == "failed")
    flips = 0
    for r in latest.values():
        checks = r.get("checks") or {}
        for agr in {**(checks.get("two_pass_agreement") or {}), **(checks.get("pass_agreement") or {})}.values():     # records of the two-pass days too
            flips += len((agr or {}).get("flipped") or [])
    retried = sum(1 for j in judge_rows if j.get("first_attempt"))
    cost = sum(float(j.get("reported_cost_usd") or j.get("cost_usd") or 0.0)
               + float((j.get("first_attempt") or {}).get("reported_cost_usd") or (j.get("first_attempt") or {}).get("cost_usd") or 0.0) for j in judge_rows)
    return {"answers_scored": sum(1 for r in latest.values() if "error" not in r), "answers_with_error": sum(1 for r in latest.values() if "error" in r),
            "recipes_failed": failed, "unscorable_by_parameter": dict(sorted(unscorable.items())),
            "consistency_groups": {s: sum(1 for r in consistency_rows if r.get("status") == s) for s in {r.get("status") for r in consistency_rows}},
            "judge_calls": len(judge_rows), "judge_asks": len(judge_rows) + retried, "judge_calls_re_asked": retried,
            "judge_calls_not_ok": sum(1 for j in judge_rows if j.get("status") != "ok"),
            "judge_calls_asked_again": again_stats(judge_rows),                        # D107 follow-up: the one stage-end re-ask of calls the host never answered
            "quote_problems": sum(len(j.get("quote_problems") or []) for j in judge_rows),
            "quote_normaliser": sorted({int(j.get("quote_normaliser") or 1) for j in judge_rows}) or [judge_mod.QUOTE_NORMALISER_VERSION],   # D83: absent = version 1
            "schema_problems": sum(len(j.get("schema_problems") or []) for j in judge_rows), "flipped_verdicts_between_passes": flips,
            "flags_by_cell": flag_counts(score_rows, consistency_rows), "judge_host": host_stats(judge_rows), "judge_cost_usd": round(cost, 4),
            "answers_cut_off_by_cell": cut_off_counts(score_rows)}


def _fmt_index(block: Optional[dict[str, Any]]) -> str:
    if not block or block.get("index") is None:
        return "-"
    return "%.1f [%.1f, %.1f]" % (block["index"], *block["interval_95"]) if block.get("interval_95") else "%.1f" % block["index"]


def print_views(result: dict[str, Any]) -> None:
    """D51: the four views side by side (Test 1 and Test 2 as defined, and the two comparison views at Test 2's weights) and one line saying
    whether the order of the cells holds. It states no winner (open item 22)."""
    order = result.get("view_order")
    if not order:
        return
    print("\n%-40s %-22s %-22s %-22s %-22s" % ("four views (index, 95% interval)", "Test 1", "Test 2", "graded pass/fail", "without pass/fail"))
    for cell, c in result["cells"].items():
        v = c.get("views") or {}
        print("%-40s %-22s %-22s %-22s %-22s" % (cell + (calibration_mod.LABEL_SUFFIX if c.get("calibration") else ""), _fmt_index(c["test1"]), _fmt_index(c["test2"]), _fmt_index((v.get("graded") or {}).get("test2")),
                                                  _fmt_index((v.get("without_pass_fail") or {}).get("test2"))))
    if not order["cells_compared"]:                      # D82: only calibration cell(s) in this run: no ranked cell, nothing to order
        print("order of the cells: no ranked cell in this run (calibration cell(s) only), so there is no order to compare")
    elif order["same_order_in_all_views"]:
        print("order of the cells: the same in all four views (%d cells compared)" % order["cells_compared"])
    else:
        print("order of the cells: NOT the same in all four views; ranks that differ (cell: test1/test2/graded/without pass-fail): %s" % "; ".join(
            "%s: %s" % (c, "/".join(str(r[k]) for k in order["views"])) for c, r in sorted(order["cells_whose_rank_differs"].items())))


def print_value(block: dict[str, Any]) -> None:
    """D96: the value index of every cell (quality index plus cost, speed and source economy), printed beside the quality index."""
    cells = block.get("cells") or {}
    if not any(c.get("index") is not None for c in cells.values()):
        return
    num = lambda v: "-" if v is None else "%.1f" % v      # noqa: E731
    print("\nvalue index (D96; quality %d%%, cost %d%%, speed %d%%, source economy %d%%; the quality index above is unchanged)" % tuple(
        round(100 * block["shares"][k]) for k in ("quality", "QN-S7", "QN-S6", "QN-S8")))
    print("%-40s %7s %8s %7s %7s %8s %5s" % ("cell", "value", "quality", "cost", "speed", "economy", "rank"))
    for cell, c in cells.items():
        p = c.get("parts") or {}
        print("%-40s %7s %8s %7s %7s %8s %5s" % (cell + (calibration_mod.LABEL_SUFFIX if c.get("calibration") else ""), num(c.get("index")), num(p.get("quality")),
                                                 num(p.get("QN-S7")), num(p.get("QN-S6")), num(p.get("QN-S8")), block.get("ranks", {}).get(cell, "-")))


def print_flags(flags_by_cell: dict[str, dict[str, Any]]) -> None:
    """D51: marks per cell (how many recipe scores were built from fewer than three passes, needed a second ask, quoted a sentence that was not found, ...)."""
    if not flags_by_cell:
        return
    short = {"single_pass": "1 pass", "two_pass": "2 passes", "retried": "retried", "quote_not_found": "quote not found", "schema_problem": "schema",
             "flipped_between_passes": "flipped", "truncated": "cut off", "passes_far_apart": "far apart", "shared_quote": "one quote for two items"}
    print("\nmarks per cell (counts of recipe scores; they never change a score):")
    for cell, c in flags_by_cell.items():
        shown = ["%s %d" % (short[k], c[k]) for k in short if c.get(k)]
        share = c.get("quote_not_found_mean_share")
        print("  %-40s %4d scores · %s%s" % (cell, c["recipe_scores"], ", ".join(shown) or "no marks",
                                              " · quote-not-found share %.1f%%" % (100 * share) if share is not None else ""))


def print_cut_off(by_cell: dict[str, dict[str, int]]) -> None:
    """D56: the answers that were cut off even after their re-ask, per cell, with the caveat that goes with them."""
    if not by_cell:
        return
    print("\nanswers cut off at the output cap even after their one re-ask (scored on the partial text, marked truncated):")
    for cell, c in by_cell.items():
        print("  %-40s %3d of %d scored answers" % (cell, c["cut_off"], c["answers_scored"]))
    print("  caveat: a cut-off answer is scored on the text it has, so that cell's scores may be lower than complete answers would earn.")


def steps_words(steps: list[dict[str, Any]]) -> str:
    """D107: the pool's steps in words: 'down to 24 after 12 answers, down to 16 after 20, back up to 24 after 31'."""
    return ", ".join("%s %d after %d answers" % ("down to" if st["to"] < st["from"] else "back up to", st["to"], st["after_units"]) for st in steps)


def workers_line(pace: dict[str, Any]) -> str:
    """What the judge pool did in one scoring call, in words (D57, D107)."""
    if pace.get("steps"):
        return "asked %d, %s; %d at the end; %d HTTP 429 seen in all" % (pace["asked"], steps_words(pace["steps"]), pace["at_end"], pace["http_429"])
    if pace.get("fell_back_after_units") is not None:                                        # a record from before D107: one drop to 16 at the first HTTP 429
        return "asked %d, dropped to %d after the first HTTP 429 (%d answers and groups done by then); %d HTTP 429 seen in all" % (
            pace["asked"], pace["at_end"], pace["fell_back_after_units"], pace["http_429"])
    if not pace.get("http_429"):
        return "%d, no HTTP 429 seen by the pool" % pace["asked"]
    if pace["asked"] <= FALLBACK_WORKERS:
        return "%d, %d HTTP 429 seen (no lower level to drop to)" % (pace["asked"], pace["http_429"])
    return "%d, %d HTTP 429 seen (not enough of them to step down)" % (pace["asked"], pace["http_429"])


def print_summary(result: dict[str, Any], stats: dict[str, Any], skipped: dict[str, int], *, dry: bool) -> None:
    print("\n%-40s %7s %-26s %-26s %5s %5s %8s" % ("cell", "answers", "Test 1 (equal weights)", "Test 2 (Daniel's weights)", "rank1", "rank2", "missing"))
    fmt = lambda t: ("%.1f [%.1f, %.1f]" % (t["index"], *t["interval_95"]) if t.get("interval_95") else "%.1f" % t["index"]) if t.get("index") is not None else "-"   # noqa: E731
    for cell, c in result["cells"].items():
        print("%-40s %7d %-26s %-26s %5s %5s %8d" % (cell + (calibration_mod.LABEL_SUFFIX if c.get("calibration") else ""), c["answers"], fmt(c["test1"]), fmt(c["test2"]), result["ranks"]["test1"].get(cell, "-"),
                                                      result["ranks"]["test2"].get(cell, "-"), c["answers_with_missing_scores"]))
    if result["rank_changes_test1_to_test2"]:
        print("rank changes Test 1 -> Test 2: %s" % json.dumps(result["rank_changes_test1_to_test2"]))
    print_views(result)
    print_value(result.get("value_index") or {})
    print_flags(stats.get("flags_by_cell") or {})
    print_cut_off(stats.get("answers_cut_off_by_cell") or {})
    print("\njudge: %d calls (%d asks, %d re-asked), %d not ok, %d quote problem(s), %d schema problem(s), %d flipped verdict(s) between passes, $%.2f%s" % (
        stats["judge_calls"], stats.get("judge_asks", stats["judge_calls"]), stats.get("judge_calls_re_asked", 0), stats["judge_calls_not_ok"],
        stats["quote_problems"], stats["schema_problems"], stats["flipped_verdicts_between_passes"], stats["judge_cost_usd"], " (DRY RUN: synthetic)" if dry else ""))
    again = stats.get("judge_calls_asked_again") or {}
    if again.get("asked") or again.get("not_asked_yet"):
        print("failed judge calls asked once more at the stage end: %d (%d came back ok, %d failed again and keep their mark); %d still waiting for their re-ask; "
              "%d call(s) not ok in the record that counts" % (again.get("asked", 0), again.get("ok", 0), again.get("still_failed", 0), again.get("not_asked_yet", 0),
                                                              again.get("not_ok_now", 0)))
    host = stats.get("judge_host") or {}
    if host:
        print("judge host: %s s a call (median %s, p95 %s) · %s HTTP 429 · model returned %s · cached prompt tokens %s" % (
            host.get("latency_s_mean"), host.get("latency_s_median"), host.get("latency_s_p95"), host.get("http_429"),
            json.dumps(host.get("model_returned")), "not reported" if host.get("cached_prompt_tokens") is None else "%d (%s of the prompt)" % (
                host["cached_prompt_tokens"], host.get("cached_share"))))
    if stats.get("workers_this_call"):
        print("judge workers this call: %s" % workers_line(stats["workers_this_call"]))
    print("answers scored %d (error %d, recipe calls failed %d) · skipped by status %s · unscorable now %s" % (
        stats["answers_scored"], stats["answers_with_error"], stats["recipes_failed"], json.dumps(skipped) if skipped else "none",
        json.dumps(stats["unscorable_by_parameter"]) or "none"))
    print(result["gate"])


# ------------------------------------------------------------------------------------------------------------------------ main
def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--answers", required=True, help="a run folder (with answers.jsonl) or an answers.jsonl file")
    ap.add_argument("--questions", required=True, help="private JSONL of {id, text, class or types}")
    ap.add_argument("--weights", help="private weights JSON; without it the answers are scored but no index is computed")
    ap.add_argument("--types-file", help="JSON {question_id: [primary, secondary]}")
    ap.add_argument("--system-file", help="persona prompt text file (private); some recipes grade the answer against it")
    ap.add_argument("--banned-labels", help="private text file, one banned label per line")
    ap.add_argument("--rules", default=None, help="prompt rules that were really in the prompt, comma list (default, D101: read from the text of --system-file; without it the two of D38)")
    ap.add_argument("--references", default="none", help="kinds of reference that exist: none | a comma list (default none: a keyless run; with --references-dir the kinds are read from the frozen files)")
    ap.add_argument("--references-dir", help="folder of frozen references (python3 -m benchmark.references ...): pooled key points, persona flags, question lists")
    ap.add_argument("--must-not-include", help="private JSON {question id: [entries]} for QN-B3")
    ap.add_argument("--source-texts", action="store_true", help="OFF by default (D40): give the judge the stored excerpts of the classic MeatCODE cells as source text")
    ap.add_argument("--out", help="output folder (default <run>/scoring; with --params <run>/scoring-focus)")
    ap.add_argument("--params", help="D106: FOCUSED scoring: judge only these parameters (a comma list of parameter ids and group names: %s; see `python3 -m benchmark.focus list`). "
                                     "Its own folder, never mixed with the full scoring; the index covers those parameters only" % ", ".join(focus_mod.GROUP_NAMES))
    ap.add_argument("--factors", help="the Test 3 factors file; the group `claim` is the parameters it weights above 1")
    ap.add_argument("--run-id", help="default: the run id found in the answers")
    ap.add_argument("--only-cells", help="comma list of cell ids to score")
    ap.add_argument("--limit", type=int, help="score at most this many answers (a trial)")
    ap.add_argument("--workers", type=int, default=4, help="answers judged at once, 1 to %d (D57: %d is the run's setting; D107: above %d the pool steps down %s on a burst of HTTP 429 and back up after a quiet spell)" % (
        MAX_WORKERS, MAX_WORKERS, FALLBACK_WORKERS, " / ".join(str(lv) for lv in STEP_LEVELS)))
    ap.add_argument("--judge-model", help="D86: score with another judge model (owner/Name, e.g. the Pro checkpoint) for a judge COMPARISON. Default: the pinned judge (D35). A live run with another "
                    "judge needs an explicit --max-cost; its output goes to <run>/scoring-<model> and its run id gets a -judge-<model> suffix, so it never mixes with the pinned judge's scores")
    ap.add_argument("--max-cost", type=float, default=None, help="USD; stop taking new answers when the judge spend reaches it (live default %s). The cap only stops NEW answers: answers already in flight (one per worker) still finish, so it bites only when --workers is smaller than the number of answers" % DEFAULT_MAX_COST)
    ap.add_argument("--bootstrap", type=int, default=scoring.BOOTSTRAP_DEFAULT)
    ap.add_argument("--live", action="store_true", help="call DeepInfra for real (costs money)")
    ap.add_argument("--confirm-spend", action="store_true", help="required together with --live")
    args = ap.parse_args(argv)

    if args.live and not args.confirm_spend:
        sys.stderr.write("Refusing to call DeepInfra without --confirm-spend.\n")
        return 2
    if not 1 <= args.workers <= MAX_WORKERS:
        sys.stderr.write("--workers must be 1 to %d.\n" % MAX_WORKERS)
        return 2
    src = Path(args.answers)
    answers_path = answer_store.answers_path(src)
    judge_model = (args.judge_model or judge_mod.DEFAULT_MODEL).strip()
    pinned = judge_model == judge_mod.DEFAULT_MODEL
    try:
        judge_mod.JudgeConfig(model=judge_model).validate()
    except judge_mod.JudgeError as exc:
        sys.stderr.write("STOPPED: --judge-model: %s\n" % exc)
        return 2
    if args.live and not pinned and args.max_cost is None:
        sys.stderr.write("STOPPED: a live run with a judge other than the pinned one needs an explicit --max-cost.\n")
        return 2
    focus_params: Optional[list[str]] = None
    if args.params:
        try:
            focus_params = focus_mod.resolve(args.params, args.factors)
        except focus_mod.FocusError as exc:
            sys.stderr.write("STOPPED: --params: %s\n" % exc)
            return 2
    base_name = focus_mod.FOCUS_DIR if focus_params is not None else "scoring"
    out_dir = Path(args.out) if args.out else answers_path.parent / (base_name if pinned else base_name + "-" + judge_slug(judge_model))
    problem = focus_mod.folder_problem(out_dir, focus_params)          # D106: a folder holds full scores or ONE focused set, never a mix
    if problem:
        sys.stderr.write("STOPPED: %s\n" % problem)
        return 2
    try:
        questions = {str(r["id"]): r for r in read_jsonl(Path(args.questions))}
        types = load_types(questions, Path(args.types_file) if args.types_file else None)
        table = scoring.load_weights(args.weights) if args.weights else None
        persona = Path(args.system_file).read_text(encoding="utf-8") if args.system_file else ""
        banned = tuple(l.strip() for l in Path(args.banned_labels).read_text(encoding="utf-8").splitlines() if l.strip()) if args.banned_labels else ()
        answers = read_jsonl(answers_path)
        if not answers:
            raise ValueError("no answers found in %s" % answers_path)
        run_id = args.run_id or str(answers[0].get("run_id") or "run")
        if not pinned and not args.run_id:
            run_id += "-judge-" + judge_slug(judge_model)                                 # D86: the tab and folder labels say which judge scored
        rules, rules_source = resolve_rules(args.rules, persona if args.system_file else None)
        print("%s (from %s)" % (describe_rules(rules, table), rules_source))                      # D101: said before any judge call
        references = [] if args.references.strip().lower() == "none" else [s.strip() for s in args.references.split(",") if s.strip()]
        ref_loaded: dict[str, refs_mod.Loaded] = {}
        ref_hashes: dict[str, Any] = {}
        if args.references_dir:
            ref_loaded, references, ref_hashes = load_all_references(Path(args.references_dir), questions, persona,
                                                                     Path(args.must_not_include) if args.must_not_include else None)
        elif args.must_not_include:
            raise ValueError("--must-not-include needs --references-dir")
    except (OSError, ValueError, KeyError, scoring.ScoringError, refs_mod.ReferenceFileError) as exc:
        sys.stderr.write("STOPPED: %s\n" % exc)
        return 2

    keep = {c.strip() for c in args.only_cells.split(",")} if args.only_cells else None
    latest = {rec["trace_id"]: rec for rec in latest_rows(answers, keep)}      # a re-run of an answer: the last line wins
    cut_for_good = answer_store.cut_off_for_good(answers)                      # D56: cut off even after the one re-ask: counts as the answer
    skipped: dict[str, int] = {}
    todo_all = []
    for rec in latest.values():
        if (rec.get("status") != "ok" and not (rec.get("status") == "truncated" and rec.get("trace_id") in cut_for_good)) or not str(rec.get("answer_text") or "").strip():
            skipped[str(rec.get("status"))] = skipped.get(str(rec.get("status")), 0) + 1
        elif str(rec.get("question_id")) not in questions:
            sys.stderr.write("STOPPED: an answer is for question %r, which the questions file does not have.\n" % rec.get("question_id"))
            return 2
        else:
            todo_all.append(rec)
    todo_all.sort(key=lambda r: (str(r.get("question_id")), str(r.get("cell_id")), int(r.get("repetition") or 1)))

    scores_path, cons_path, judge_path = out_dir / "scores.jsonl", out_dir / "consistency.jsonl", out_dir / "judge.jsonl"
    out_dir.mkdir(parents=True, exist_ok=True)
    done = {r["trace_id"] for r in read_jsonl(scores_path) if "error" not in r and "failed" not in (r.get("recipe_status") or {}).values()}
    todo = [r for r in todo_all if r["trace_id"] not in done]
    if args.limit is not None:
        todo = todo[: max(0, args.limit)]
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for rec in todo_all:
        groups.setdefault((str(rec["cell_id"]), str(rec["question_id"])), []).append(rec)
    cons_done = {(r["cell"], r["question_id"]) for r in read_jsonl(cons_path) if r.get("status") in ("scored", "unscorable")}
    group_todo = [(k, v) for k, v in sorted(groups.items()) if k not in cons_done and args.limit is None]
    if focus_params is not None and focus_mod.CONSISTENCY_PARAM not in focus_params:
        group_todo = []                                                              # D106: ST-S6 is one extra judge call group per question and cell: only when asked for
    max_cost = args.max_cost if args.max_cost is not None else (DEFAULT_MAX_COST if args.live else None)
    print("%s · run %s · %d answer(s) to score (%d already done), %d consistency group(s), %d skipped by status · %d worker(s) · cap %s · out %s" % (
        "LIVE" if args.live else "DRY RUN (fake judge)", run_id, len(todo), len(todo_all) - len([r for r in todo_all if r["trace_id"] not in done]),
        len(group_todo), sum(skipped.values()), args.workers, "$%.2f" % max_cost if max_cost is not None else "none", out_dir))
    if focus_params is not None:
        pl = focus_mod.plan(focus_params, len(todo), len(group_todo))
        print("FOCUSED scoring (D106) on %d parameter(s): %s. Judged: %s. Code: %s. At most %d judge call(s) an answer (%s of a full pass). The index of this run covers these "
              "parameters only; it is NOT the benchmark's Test 1 or Test 2 and is not for the sheet." % (
                  len(focus_params), ", ".join(focus_params), ", ".join(pl["judged_recipes"]) or "none", ", ".join(pl["code_recipes"] + pl["value_params"]) or "none",
                  pl["calls_per_answer"], "%.0f%%" % (100 * pl["share_of_full_pass"]) if pl["share_of_full_pass"] is not None else "-"))
    id_problems = {str(r.get("trace_id")): problem for r in todo_all for problem in [source_id_problem(r)] if problem}      # audit 21 Dec 2026: said, never silent
    if id_problems:
        first = sorted(id_problems.items())[0]
        print("WARNING: %d answer(s) have source ids that do not fit their sources, so their [n] citations may not resolve (ST-B4, QN-S3, QN-S4 read wrong). "
              "First: %s: %s. All are listed in results.json under source_id_problems." % (len(id_problems), first[0], first[1]))

    if not pinned:
        print("JUDGE COMPARISON: scoring with %s, not the pinned judge %s (D35). Scores go to %s and are not a benchmark result.%s" % (
            judge_model, judge_mod.DEFAULT_MODEL, out_dir, "" if judge_model in judge_mod.PRICES else " No price entry for this model: the cost shown is only what the host reports."))
    with contextlib.ExitStack() as stack:
        cfg = judge_mod.JudgeConfig(model=judge_model).validate()
        try:                                                                         # D62: the judge's setup, for the sheet and the record (hashes and names only)
            setup = judge_setup(
                cfg, run_id=run_id, workers=args.workers, table=table, questions_path=Path(args.questions), questions=questions, persona=persona,
                persona_path=Path(args.system_file) if args.system_file else None, banned=banned, rules=rules, references=references, ref_hashes=ref_hashes,
                references_dir=Path(args.references_dir) if args.references_dir else None,
                must_not_path=Path(args.must_not_include) if args.must_not_include else None, source_texts=args.source_texts, types=types)
            if focus_params is not None:
                setup["focus"] = focus_mod.setup_block(focus_params)                  # D106: names and a hash only; the table's own hash stays out of a focused record
                setup["weights"] = {"version": table.version, "sha256": ""} if table is not None else None
            (out_dir / SETUP_FILE).write_text(json.dumps(setup, indent=1, default=str), encoding="utf-8")
        except (OSError, ValueError, TypeError):                                     # a courtesy file: scoring never stops for it
            pass
        try:
            if args.live:
                client, sleep = judge_mod.DeepInfraClient(judge_mod.api_key_from_env()), time.sleep
                if judge_mod.catalog_entry(client, cfg.model) is None:
                    sys.stderr.write("STOPPED: %s is not in DeepInfra's model list any more.\n" % cfg.model)
                    return 2
            else:
                fake = stack.enter_context(FakeDeepInfraServer(reply=schema_reply))
                client, sleep = judge_mod.DeepInfraClient(fake.key, fake.url), (lambda s: None)
        except judge_mod.JudgeError as exc:
            sys.stderr.write("STOPPED: %s\n" % exc)
            return 2
        pulse = HostPulse()                                                  # D107: the pool reads this live tally of the host's answers
        judge = judge_mod.Judge(WatchedClient(client, pulse), cfg, out_dir / "raw", sleep=sleep)

        def writer(path: Path) -> Callable[[dict[str, Any], list[dict[str, Any]]], float]:
            def handle(row: dict[str, Any], judge_rows: list[dict[str, Any]]) -> float:
                with path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
                with judge_path.open("a", encoding="utf-8") as fh:
                    for j in judge_rows:
                        fh.write(json.dumps(j, ensure_ascii=False, default=str) + "\n")
                return float(row.get("judge_cost_usd") or 0.0)
            return handle

        with_refs = bool(references)
        kw_of = lambda qid: ref_loaded[qid].kwargs if qid in ref_loaded else None   # noqa: E731
        tasks = [(lambda rec=rec: score_one(judge, rec, inputs_for(rec, questions[str(rec["question_id"])], types[str(rec["question_id"])][0], persona, banned,
                                                                   args.source_texts, kw_of(str(rec["question_id"]))),
                                            types[str(rec["question_id"])][0], run_id, with_refs, focus_params)) for rec in todo]
        pace: dict[str, Any] = {}
        spent, stopped = pool_run(tasks, args.workers, max_cost, writer(scores_path), pace=pace, pulse=pulse)
        if not stopped and group_todo:
            gtasks = [(lambda k=k, v=v: score_group(judge, k[1], k[0], str(questions[k[1]]["text"]),
                                                    [model_note.body(str(r["answer_text"])) for r in sorted(v, key=lambda r: int(r.get("repetition") or 1))], run_id))
                      for k, v in group_todo]
            more, stopped = pool_run(gtasks, args.workers, None if max_cost is None else max(0.0, max_cost - spent), writer(cons_path), pace=pace, pulse=pulse)
            spent += more
        again_problems: list[str] = []
        if not stopped and args.limit is None and not (max_cost is not None and spent >= max_cost):       # D107 follow-up: the ONE re-ask of failed calls, when the rest is done
            stored_rows = read_jsonl(judge_path)
            plan, stored = again_plan(stored_rows), latest_calls(stored_rows)
            by_trace = {str(r["trace_id"]): r for r in todo_all}
            by_group = {"%s|%s" % k: (k, v) for k, v in groups.items()}
            a_tasks = [(lambda rec=by_trace[t]: ask_again(judge, stored, lambda rj, rec=rec: score_one(
                            rj, rec, inputs_for(rec, questions[str(rec["question_id"])], types[str(rec["question_id"])][0], persona, banned, args.source_texts,
                                                kw_of(str(rec["question_id"]))), types[str(rec["question_id"])][0], run_id, with_refs, focus_params)))
                       for t in sorted(plan) if t in by_trace]
            g_tasks = [(lambda k=by_group[t][0], v=by_group[t][1]: ask_again(judge, stored, lambda rj, k=k, v=v: score_group(
                            rj, k[1], k[0], str(questions[k[1]]["text"]),
                            [model_note.body(str(r["answer_text"])) for r in sorted(v, key=lambda r: int(r.get("repetition") or 1))], run_id)))
                       for t in sorted(plan) if t in by_group]
            if a_tasks or g_tasks:
                print("asking again, once: %d judge call(s) the host never answered, in %d answer(s) and %d consistency group(s) (D107 follow-up); the other calls are read back from the record." % (
                    sum(len(v) for t, v in plan.items() if t in by_trace or t in by_group), len(a_tasks), len(g_tasks)))
                for path, batch in ((scores_path, a_tasks), (cons_path, g_tasks)):
                    if batch and not stopped:
                        more, stopped = pool_run(batch, args.workers, None if max_cost is None else max(0.0, max_cost - spent), again_writer(path, judge_path, again_problems),
                                                 pace=pace, pulse=pulse)
                        spent += more
            if again_problems:
                print("WARNING: %d answer(s) or group(s) could not be computed again after the re-ask; their earlier rows stay. First reason: %s" % (len(again_problems), again_problems[0]))
    if stopped:
        print("STOPPED at the spend cap ($%.2f): run the same command again to continue with what is left." % spent)

    score_rows, cons_rows, judge_rows = read_jsonl(scores_path), read_jsonl(cons_path), read_jsonl(judge_path)
    stats = run_stats(score_rows, cons_rows, judge_rows)
    if pace.get("units") or pace.get("http_429"):                      # D57: what the pool did in THIS call (the host figures above cover every call of the run)
        stats["workers_this_call"] = {"asked": pace["workers_asked"], "at_end": pace["workers_now"], "answers_judged_this_call": pace["units"],
                                      "http_429": pace["http_429"], "fell_back_after_units": pace.get("fell_back_after_units"), "steps": pace.get("steps") or []}
    result: dict[str, Any] = {}
    rows = build_rows(score_rows, cons_rows, [p for p in value_index.PARAMS if table is not None and p in table.params])
    if table is not None and rows:
        try:
            result = scoring.summarise(rows, table, types, rules=rules, references=references, run_id=run_id, bootstrap=args.bootstrap,
                                       passfail_params=PASSFAIL_PARAMS, calibration=calibration_mod.calibration_set({r["cell"] for r in rows}, answers))     # D82
        except scoring.ScoringError as exc:
            sys.stderr.write("STOPPED before the summary: %s\n" % exc)
            return 2
        result["value_index"] = value_index.summarise(result)                      # D96: beside the quality index, never part of it
        if focus_params is not None:
            result["weights_sha256"] = None                                        # D106: never a hash that could be mistaken for the run's frozen weights file
            result["focus"] = focus_mod.setup_block(focus_params)
            print("\nFOCUSED RUN: %s. The numbers below cover only these parameters (the others are left out on purpose: the 'missing' column counts them)." % ", ".join(focus_params))
        print_summary(result, stats, skipped, dry=not args.live)
    else:
        print("scored %d answer(s)%s; no index computed (give --weights)" % (stats["answers_scored"], "" if table is None else " (no scored answers)"))
    (out_dir / "results.json").write_text(json.dumps({"run_id": run_id, "mode": "live" if args.live else "dry",
                                                      "judge": {"model": judge_model, "pinned": pinned, "pinned_judge": judge_mod.DEFAULT_MODEL},       # D86
                                                      "summary": result, "stats": stats, **({"focus": focus_mod.setup_block(focus_params)} if focus_params is not None else {}),
                                                      "skipped_by_status": skipped, "stopped_by_cap": stopped, "judge_spend_usd_this_call": spent,
                                                      "source_id_problems": id_problems,
                                                      "rules": rules, "rules_source": rules_source, "references": references, "reference_hashes": ref_hashes}, indent=1, default=str), encoding="utf-8")
    return 1 if stopped else 0


if __name__ == "__main__":
    raise SystemExit(main())
