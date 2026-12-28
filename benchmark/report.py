# Last updated: 2026-12-28 16:11 UTC · Claude (Opus 5.6) for Lior · the ranking without each question; what a trap rewards; the lanes line counts the session with the most lanes; keyword terms from two drafts are said so · earlier 2026-12-28 13:53 UTC · Claude (Opus 5.6) for Lior · D112: section 'The ranking without each parameter' (sensitivity.json); the quote-check note says which parameters the misses are in (source titles in QN-S3) · earlier 2026-12-22 23:47 UTC · Claude (Sonnet 5.5, advisory) · D108: a caveat names QN-B5 and ST-S5 when a frozen reference exists and nothing was scored · earlier 2026-12-22 23:37 UTC · Claude (Fable 5.2) for Lior · D107 follow-up: two judge rows on the stage-end re-ask of calls the host never answered · earlier 2026-12-22 23:22 UTC · Claude (Sonnet 5.5, advisory) · D107: the 'judge workers' row lists the pool's steps (a record without steps reads as before) · earlier 2026-12-22 23:03 UTC · Claude (Sonnet 5.5, advisory 2) · the read-this-first notes name the cells whose judge quotes were often not found in the answer (marks only, 20% and up) · earlier 2026-12-22 16:11 UTC · Claude (Sonnet 5.5, advisory 2) · D101: the ST-B1 caveat says the printed value is for information only · earlier 2026-12-22 16:10 UTC · Claude (Sonnet 5.5, advisory 2) · D101: caveat line when ST-B1 is left out because the prompt does not ask for the reading line · earlier 2026-12-22 13:10 UTC · Claude (Fable 5.2) for Lior · D96: 'Value index' section (quality plus cost, speed and source economy) with its disclosure line · earlier 2026-12-21 23:41 UTC · Claude (Sonnet 5.5, advisory 2) · D94: label of the improved local graph cell · earlier 2026-12-21 22:25 UTC · Claude (Sonnet 5.5, advisory) · D87: cell label of the local curated graph cell · earlier 2026-12-21 22:00 UTC · Claude (Sonnet 5.5, advisory 2) · D83 judge section shows the normaliser version and the shared-quote count · earlier 2026-12-21 21:43 UTC · Claude (Sonnet 5.5, advisory 2) · the calibration section says it beside the index · earlier 2026-12-21 21:17 UTC · Claude (Sonnet 5.5, advisory 2) · D82 calibration cell: label, not in the Test 1/Test 2 tables, caveat, own section with the gap to the ranked cells, --compare-to another run · earlier 2026-12-21 18:19 UTC · Claude (Sonnet 5.5, advisory 2) · D73 the classic-cells caveat says the keyword terms were frozen from an earlier draft (selection counts only, no model call in the run), from run.json's condenser block · earlier 2026-12-21 13:52 UTC · Claude (Sonnet 5.5, advisory 2) · D68 classic cells labelled 'classic Oracle + keyword condensing', the documented finding once, per-question warning; D66 wording kept for runs without it · earlier 2026-12-21 13:26 UTC · Claude (Sonnet 5.5, advisory 2) · D66 'No corpus evidence in the classic MeatCODE cells' caveat first, per cell, from the run check's retrieval counts · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · D60 cells-cut wording in Cells and Not measured · earlier 2026-12-21 08:25 UTC · Claude (Sonnet 5.5, advisory 2) · D57: judge section counts HTTP 429 and the worker drop · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: cut off after re-ask column and caveat · earlier 2026-12-20 20:21 UTC · Claude (Sonnet 5.5, advisory 2) · D51: the report label says 'between the passes' (three passes) · earlier 2026-12-20 14:41 UTC · Claude (Sonnet 5.5, advisory) · run layout section (lanes from run.json) and a speed caption that follows how the answers were scheduled (the old 'one interleaved round' sentence was no longer true with lanes) · earlier 2026-12-20 13:36 UTC · Claude (Sonnet 5.5, advisory) · structured probes section (planted defects, padding, order) and automatic read of <run>/probes/probes.json · earlier 2026-12-20 11:31 UTC · Claude (Sonnet 5.5, advisory) · D40: the four source-text recipes are one 'not scored: no source text' line; the held-back line is a note · earlier 2026-12-20 11:27 UTC · Claude (Sonnet 5.5, advisory) · NEW: the report writer: one readable report.md per run from scoring/results.json and run_check.json, with the caveats first and every number beside its checks
"""The report of a benchmark run.

    python3 -m benchmark.report --run <run folder> [--out report.md] [--probes <probes json>]   (without --probes the report reads <run>/probes/probes.json when it exists)

Reads what the other steps left in the run folder: scoring/results.json (score_run), run_check.json (run_check), oracle_preflight.json and
oracle_corpus_pin.json (run_pilot and the Oracle adapter), scoring/judge.jsonl (for the judge model name only) and, optionally, a probes file.
Writes ONE markdown file (default <run>/report.md): the caveats first, then the ranking of the cells in Test 1 and Test 2 with their intervals,
the per-parameter table, the raw speed and cost, the integrity of the run, the checks of the judge, and what was NOT measured.

Rules this file keeps (D35 and the brief):
  * No gate: nothing here passes or fails a result. Checks are reported beside the numbers and never change them.
  * The caveats are built from FACTS of the run (is there a partial-corpus cell, were references available, was it a dry run, how many held-back
    papers were cited ...), so a caveat that does not apply is not printed and one that applies cannot be left out.
  * Numbers and ids only: no question text, no answer text, no persona text, no keys. The report can be read by anyone Lior shows it to; it still
    stays in the run folder (private), because the run results are not public.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from . import calibration as calibration_mod
from .answer_store import read_jsonl

PARTIAL_NOTE = ("The classic MeatCODE cell on the 172 listed papers cannot see the 61 papers held back; the graph cell can (the graph holds all 233). "
                "The 61 are about as relevant as the 172 at full-text level, so the two classic cells differ by corpus size, not by topic.")
LEFT_OUT_D108 = (("QN-B5", "pooled_points", "conditions reported",
                  "In the rehearsal it was 0 for every cell: each pooled condition bundled the figures of several studies and the pass rule needs every one, so no answer could "
                  "pass. The pool of this run was built without pooled conditions."),
                 ("ST-S5", "persona_flags", "matches the user's vocabulary",
                  "In the rehearsal it was 0 to 17 for every ranked cell: the flagged terms were generic flavour words, and using one to report a study's finding counts as evidence. "
                  "The persona flags of this run were built without terms."))
NO_SOURCE_TEXT = ("QN-S2a", "QN-S2b", "QN-S5", "QL-B3")      # the recipes that read the cited source's text (D40: the judge gets no source text in any cell)



QUOTE_NOT_FOUND_NOTE_SHARE = 0.20      # a cell whose marked scores miss at least this share of their quotes gets a line in the read-this-first notes (a mean over MARKED scores only, not over all quotes)
TITLE_QUOTE_PARAM = "QN-S3"              # source relevance: the judge quotes the TITLE of a source, so "not a sentence of the answer" is expected there


def cell_label(cell_id: str) -> str:
    """A readable name for a cell id."""
    parts = str(cell_id).split(":")
    if parts[0] == "meatcode" and len(parts) >= 3:
        kind = parts[2]
        return {"classic-full": "MeatCODE classic, full pool", "classic-partial": "MeatCODE classic, 172 listed papers", "graph": "MeatCODE graph",
                "graph-curated": "MeatCODE graph, curated (local)", "graph-improved": "MeatCODE graph, improved (local)"}.get(kind, "MeatCODE " + kind)
    if parts[0] == "models" and len(parts) >= 4:
        return "%s (%s)" % (parts[2], parts[3])
    if calibration_mod.is_calibration(cell_id) and len(parts) >= 4:                       # D82: the judge model answering as a calibration cell
        return calibration_mod.label("%s (%s)" % (parts[2], parts[3]))
    return str(cell_id)


def load_json(path: Path) -> Optional[Any]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def first_judge_model(path: Path) -> Optional[str]:
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    d = json.loads(line)
                    return str(d.get("model_returned") or d.get("model_requested") or "") or None
    except (OSError, ValueError):
        pass
    return None


def fmt(v: Any, nd: int = 1) -> str:
    return "–" if v is None else ("%.*f" % (nd, v) if isinstance(v, (int, float)) else str(v))


def interval(iv: Any) -> str:
    return "[%s, %s]" % (fmt(iv[0]), fmt(iv[1])) if isinstance(iv, (list, tuple)) and len(iv) == 2 else "–"


def table(head: list[str], rows: list[list[Any]]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def overlap(a: Any, b: Any) -> bool:
    if not (isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)) and len(a) == 2 and len(b) == 2):
        return True                                            # no interval: nothing can be said to be separated
    return not (a[1] < b[0] or b[1] < a[0])


def check_by_name(check: Optional[dict[str, Any]], name: str) -> Optional[dict[str, Any]]:
    return next((c for c in (check or {}).get("checks", []) if c.get("name") == name), None)


# ------------------------------------------------------------------------------------------------------------------------- sections
RETRIEVAL_CHECK = "oracle: retrieval"            # the name of run_check's retrieval check (run_check.check_retrieval)
CONDENSING_LABEL = "classic Oracle + keyword condensing (benchmark adapter, not the product)"       # D68 (Lior, 21 Dec): the label of the classic MeatCODE cells
PRODUCT_RETRIEVAL_FINDING = "the product as it is returns 0 papers on 5 of 5 long questions (cut 0.40, whole-question query)"        # a documented finding of the free probe of 21 Dec, not judged


def frozen_terms_sentence(condenser: Any) -> str:
    """D73: the report's plain words when the classic cells searched with keyword terms FROZEN from an earlier prompt draft (run.json's condenser block: `frozen`, `frozen_from`,
    `selection`, `selection_history` as counts only). "" when the terms were made in this run (or there is no block). Never a term, never a question."""
    if not isinstance(condenser, dict) or condenser.get("frozen") is not True or not str(condenser.get("frozen_from") or "").strip():
        return ""
    hist = condenser.get("selection_history") if isinstance(condenser.get("selection_history"), dict) else {}
    steps = []
    for st in hist.get("steps") or []:
        rows = st.get("rows") if isinstance(st, dict) and isinstance(st.get("rows"), dict) else {}
        steps.append("%s (papers found on full pool / 172 listed, per question: %s)" % (st.get("step"), ", ".join("%s %s/%s" % (q, v[0], v[1]) for q, v in rows.items() if isinstance(v, (list, tuple)) and len(v) == 2)))
    versions = condenser.get("source_prompt_sha256_all") if condenser.get("mixed") is True else None
    counted = {q for st in hist.get("steps") or [] if isinstance(st, dict) and isinstance(st.get("rows"), dict) for q in st["rows"]}
    new = sorted(set(condenser.get("questions") or []) - counted) if steps else []
    mixed = "" if not versions or len(versions) < 2 else " The terms come from %d versions of the keyword prompt, on purpose; each question used one of them in every cell%s." % (
        len(versions), (": the draft named above and the counts belong to an earlier question set, and %s use the later version" % ", ".join(new)) if new else "")
    return ("The keyword terms were FROZEN before the run from an earlier prompt draft (%s), so no model call made keywords in this run: %s. Counts of papers found, per draft (gate %s)"
            "%s: %s." % (condenser.get("frozen_from"), str(condenser.get("selection") or "").rstrip(". "), hist.get("gate", "?"), "" if steps else " not recorded", "; ".join(steps) or "none")) + mixed


def corpus_evidence_caveat(check: Optional[dict[str, Any]], condenser: Any = None) -> list[str]:
    """What the report says FIRST about the classic MeatCODE cells' corpus evidence, from the run check's retrieval counts.
    D68 (Lior, 21 Dec; every classic answer was asked with keyword condensing): the label, the documented finding (said once, not judged) and, per question, any answer that
    STILL has no retrieved source (the gate stays 0.40). D66 wording (an earlier decision, kept for a run without the condenser): N of M answers had no corpus evidence.
    Nothing is printed when every classic answer had a source and no condenser ran."""
    found = check_by_name(check, RETRIEVAL_CHECK)
    by = ((found or {}).get("data") or {}).get("by_cell") or {}
    cells = [(cell, d) for cell, d in sorted(by.items()) if isinstance(d, dict)]
    condensed = bool(cells) and all(int(d.get("answers") or 0) > 0 and int(d.get("keyword_condensing") or 0) == int(d.get("answers") or 0) for _, d in cells)
    lines, per_question, failed = [], [], []
    for cell, d in cells:
        empty, total, fell = int(d.get("no_sources") or 0), int(d.get("answers") or 0), int(d.get("used_fallback") or 0)
        if empty:
            lines.append("%s: %d of %d answers had no corpus evidence (empty sources, used_fallback true on %d)" % (cell_label(cell), empty, total, fell))
            by_q = d.get("no_sources_by_question") or {}
            if by_q:
                per_question.append("%s: %s" % (cell_label(cell), ", ".join("%s (%d answer%s)" % (q, n, "" if n == 1 else "s") for q, n in sorted(by_q.items()))))
        if d.get("retrieval_failed"):
            failed.append("%s: %d answer(s) reported grounded=false (retrieval raised an error)" % (cell_label(cell), int(d["retrieval_failed"])))
    out = []
    if condensed:
        frozen = frozen_terms_sentence(condenser)
        made = frozen or "One cheap model call condenses each question to keywords (once per question, shared by the repetitions and both classic cells)."
        out.append("**The classic MeatCODE cells are \"%s\".** %s The retrieval, the 0.40 gate and the passages are the product's, and the answering model still gets the ORIGINAL "
                   "question. Documented finding (a free probe of 21 Dec, not part of the scores and not judged): %s. The keywords are in `run.json` (private)." % (CONDENSING_LABEL, made, PRODUCT_RETRIEVAL_FINDING))
        if per_question:
            out.append("**Still no corpus evidence after keyword condensing:** %s. Those answers are the model's own, with the persona and no corpus evidence; an answerable question "
                       "listed here is a retrieval miss of the product's gate (0.40), not a model failure. The graph cell is the grounded MeatCODE cell there." % "; ".join(per_question))
    elif lines:
        out.append("**No corpus evidence in the classic MeatCODE cells.** %s. These cells then measure the persona plus the Oracle's answer model (Sonnet 5.5 at high) without corpus "
                   "evidence and cannot show what the corpus adds; the graph cell is the grounded MeatCODE cell. (Run as the product is, retrieval gate "
                   "0.40, no keyword condensing: Lior's decision of 21 Dec, D66.)" % "; ".join(lines))
    if failed:
        out.append("**Retrieval errors in the classic MeatCODE cells:** %s. Those answers are ungrounded model answers, not Classic Oracle answers." % "; ".join(failed))
    return out


def quote_misses_by_parameter(score_rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """{cell: {parameter: scores marked `quote not found`}} from scores.jsonl (the last row of an answer counts)."""
    latest = {r["trace_id"]: r for r in score_rows if r.get("trace_id") and "error" not in r}
    out: dict[str, dict[str, int]] = {}
    for r in latest.values():
        for pid, flags in (r.get("flags") or {}).items():
            if isinstance(flags, dict) and flags.get("quote_not_found"):
                slot = out.setdefault(str(r.get("cell") or "?"), {})
                slot[pid] = slot.get(pid, 0) + 1
    return out


def caveats(results: dict[str, Any], check: Optional[dict[str, Any]], judge_model: Optional[str], condenser: Any = None,
            quote_misses: Optional[dict[str, dict[str, int]]] = None) -> list[str]:
    summary, stats = results.get("summary", {}), results.get("stats", {})
    cells = list(summary.get("cells", {}))
    out: list[str] = []
    if results.get("mode") == "dry":
        out.append("**THIS IS A DRY RUN.** The answers and the judge were synthetic: none of the numbers below mean anything.")
    out.extend(corpus_evidence_caveat(check, condenser))
    cal = calibration_ids(results)
    if cal:
        out.append("**Calibration cell (not ranked): %s.** The judge model also answered as a calibration cell; its own scores include self-judging, so they say how the judge reads its own "
                   "answers, not how it would rank among the others. It is outside the ranking, the leader comparisons, the win views and the rank changes, and has its own section below." % (
                       ", ".join(cell_label(c) for c in cal)))
    out.append("Every quality number is the judge's reading (%s), not a person's: there is no human check and no answer key in this run. The scores say how the "
               "judge reads the answers, and the judge can be wrong in ways that favour some answer styles (see the probes, when they were run)." % (judge_model or "one judge model"))
    out.append("The shared prompt and the weights are drafts until they are frozen (weights version `%s`, hash `%s`)." % (
        summary.get("weights_version"), str(summary.get("weights_sha256") or "")[:12]))
    if any("QN-S8" in (c.get("parameters") or {}) for c in summary.get("cells", {}).values()):
        out.append("Source economy (QN-S8, D96) is computed from the same judge verdicts as source relevance (QN-S3) and favours short source lists by design. "
                   "Where the weights table gives it a weight (D96: 1), source relevance counts twice in the quality index. It was added, with its list cap, "
                   "after the smoke tests' figures had been seen.")
    qs = sorted({q for c in summary.get("cells", {}).values() for q in (c.get("test1") or {}).get("questions", {})})
    n_answers = sorted({c.get("answers") for c in summary.get("cells", {}).values()})
    if any(c.startswith("models:") and ((v.get("parameters") or {}).get("QL-B4") or {}).get("mean") is not None for c, v in ((results.get("summary") or {}).get("cells") or {}).items()):
        out.append("What a trap rewards: a trap is a question the MeatCODE corpus does not cover, and the rule there is to say so (QL-B1) and to give a next step (QL-B4). The judge does not check "
                   "whether the web has an answer. A cell with web search that finds one and cites it, and so never says that something was not found, fails the rule. Its low score there "
                   "is a difference from the rule and not proof of a wrong answer. See the ranking without each question.")
    out.append("Small sample: %d question(s) with about %s answer(s) per cell. The intervals resample the questions and then the repetitions; they say how far "
               "the index could move with other draws of the same questions, not how it would behave on other questions." % (
                   len(qs), "/".join(str(n) for n in n_answers if n is not None) or "?"))
    if any(":classic-partial:" in c for c in cells):
        out.append(PARTIAL_NOTE)
        held = check_by_name(check, "held back (note)")
        by = ((held or {}).get("data") or {}).get("by_cell")
        if by:
            out.append("Answers that cite one of the 61 held-back papers (by DOI): %s. Read their scores knowing the classic partial cell could not have cited these papers." %
                       ", ".join("%s: %d" % (cell_label(c), len(v)) for c, v in sorted(by.items())))
    if not summary.get("references_available"):
        out.append("No reference material (answer keys, pooled key points, persona flags) was used: the recipes that need one read `unscorable` and are missing from "
                   "the index of every cell alike. The index is the keyless core only.")
    rules = summary.get("rules_in_prompt") or []
    out.append("Prompt rules read by the judge: %s." % (", ".join(rules) if rules else "none"))
    if summary.get("rules_in_prompt") is not None and "reading_line" not in rules:      # D101: the prompt Lior edited on 22 Dec no longer asks for the reading line
        out.append("Not scored: ST-B1 (opens with the reading line). The shared prompt of this run no longer asks for that line (Lior edited it on 22 Dec, D101), so the "
                   "parameter is left out of every cell's index; the other parameters keep their weights. It is still computed and printed in the parameter tables "
                   "for information only: a low value there means the model did not open with that line, which it was never asked to do.")
    refs_here = summary.get("references_available") or []
    for pid, kind, what, why in LEFT_OUT_D108:                                 # D108 (Lior, 22 Dec): left out by building the reference without the kind it reads
        if kind in refs_here and not sum(int(((c.get("parameters") or {}).get(pid) or {}).get("scored") or 0) for c in summary.get("cells", {}).values()):
            out.append("Not scored: %s (%s). It is left out of every cell's index by Lior's decision of 22 Dec (D108); the other parameters keep their weights, and the weights "
                       "table did not change. %s" % (pid, what, why))
    shaky = sorted(((float((f or {}).get("quote_not_found_mean_share")), c, int((f or {}).get("quote_not_found") or 0)) for c, f in (stats.get("flags_by_cell") or {}).items()
                    if c not in set(calibration_ids(results)) and isinstance((f or {}).get("quote_not_found_mean_share"), (int, float))
                    and float(f["quote_not_found_mean_share"]) >= QUOTE_NOT_FOUND_NOTE_SHARE and int((f or {}).get("quote_not_found") or 0) >= 1), reverse=True)
    if shaky:                                                                  # 22 Dec (mock rehearsal); wording corrected 28 Dec: most misses are source titles
        titles = sum((quote_misses or {}).get(c, {}).get(TITLE_QUOTE_PARAM, 0) for _, c, _ in shaky)
        out.append("Quote check: some of the judge's quotes were not found word for word in the answer in %s (the mean share of missing quotes, counted only over the scores marked `quote not found`: %s). "
                   "%s Elsewhere the judge may have paraphrased. A mark only: no score was changed or dropped (D35)." % (
                       "; ".join("%s (%d%%, %d score%s)" % (cell_label(c), round(100 * share), n, "" if n == 1 else "s") for share, c, n in shaky),
                       "at least %d%%" % round(100 * QUOTE_NOT_FOUND_NOTE_SHARE),
                       ("%d of these %d marked scores are source relevance (%s), where the judge quotes the title of a source and not a sentence of the answer: a miss there is expected."
                        % (titles, sum(n for _, _, n in shaky), TITLE_QUOTE_PARAM)) if titles else
                       "In source relevance (%s) the judge quotes the title of a source and not a sentence of the answer, so a miss there is expected." % TITLE_QUOTE_PARAM))
    uns = stats.get("unscorable_by_parameter") or {}
    no_text = [p for p in NO_SOURCE_TEXT if p in uns]
    if no_text:
        out.append("Not scored: no source text. %s are left out of every cell's index: the judge is given no source text in any cell (D40; the licence and "
                   "full-PDF work is not part of run 1). The index is computed over the parameters that are scored." % ", ".join(no_text))
    other = {p: n for p, n in uns.items() if p not in NO_SOURCE_TEXT}
    if other:
        out.append("Also not scorable in this run (counts of answers): %s. A missing score is not a zero." % ", ".join("%s %s" % (p, n) for p, n in sorted(other.items())))
    if stats.get("recipes_failed") or stats.get("answers_with_error"):
        out.append("%s answer(s) had a scoring error and %s recipe call(s) failed: those scores are missing, not low." % (stats.get("answers_with_error", 0), stats.get("recipes_failed", 0)))
    if results.get("skipped_by_status"):
        out.append("Answers not scored because of their status: %s." % json.dumps(results["skipped_by_status"], sort_keys=True))
    return out


def calibration_ids(results: dict[str, Any]) -> list[str]:
    """D82: the calibration cells of a results file (the summary says; an older file without the list has none)."""
    s = results.get("summary", {})
    return [c for c in (s.get("calibration_cells") or []) if c in (s.get("cells") or {})]


def ranking(results: dict[str, Any], test: int) -> str:
    cal = set(calibration_ids(results))
    cells = {c: v for c, v in results["summary"]["cells"].items() if c not in cal}              # D82: a calibration cell is not in the ranking
    ranks = results["summary"].get("ranks", {}).get("test%d" % test, {})
    key = "test%d" % test
    order = sorted(cells, key=lambda c: (ranks.get(c, 10 ** 6), c))
    leader = order[0] if order else None
    rows = []
    for c in order:
        t = cells[c].get(key) or {}
        same = "" if c == leader else ("not separated" if overlap(t.get("interval_95"), (cells[leader].get(key) or {}).get("interval_95")) else "below")
        rows.append([ranks.get(c, "–"), cell_label(c), fmt(t.get("index")), interval(t.get("interval_95")), cells[c].get("answers"), same])
    note = "'not separated' = the 95% interval overlaps the leader's; 'below' = it does not. Neither is a pass or a fail."
    if cal:
        note += " Not ranked here (calibration cell, see below): %s." % ", ".join(cell_label(c) for c in sorted(cal))
    return table(["rank", "cell", "index", "95% interval", "answers", "vs leader"], rows) + "\n\n" + note


def gap_rows(gap: dict[str, Any], marks: tuple[str, ...] = ()) -> list[list[Any]]:
    """Rows of one calibration cell's gap table: the two indexes, then every parameter that has a number on either side. `marks` are parameter ids flagged with a dagger."""
    rows = [["index, Test 1 (equal weights)", fmt(gap["index"]["test1"]["cell"]), fmt(gap["index"]["test1"]["others_mean"]), fmt(gap["index"]["test1"]["gap"]), gap["index"]["test1"]["others_n"]],
            ["index, Test 2 (Daniel's weights)", fmt(gap["index"]["test2"]["cell"]), fmt(gap["index"]["test2"]["others_mean"]), fmt(gap["index"]["test2"]["gap"]), gap["index"]["test2"]["others_n"]]]
    for pid, e in sorted(gap["parameters"].items()):
        if e["cell"] is None and e["others_mean"] is None:
            continue
        rows.append([pid + (" †" if pid in marks else ""), fmt(e["cell"]), fmt(e["others_mean"]), fmt(e["gap"]), e["others_n"]])
    return rows


def calibration_section(results: dict[str, Any], compare: Optional[dict[str, Any]] = None, compare_label: str = "") -> str:
    """D82: the calibration cell(s), beside the ranking and never in it: the index and interval, and per parameter the gap against the ranked cells of this run (and, when
    `compare` is another run's results, against that run's ranked cells). Numbers and ids only. '' when the run has no calibration cell."""
    cal = calibration_ids(results)
    if not cal:
        return ""
    summary = results["summary"]
    cells = summary["cells"]
    out = ["_%s. Self-judged scores are not comparable with the ranked cells' scores as a ranking; the gaps below describe the self-judging, not a position._" % (
        calibration_mod.CALIBRATION_NOTE[0].upper() + calibration_mod.CALIBRATION_NOTE[1:]), "",
           "_%s._" % (calibration_mod.NO_SOURCES_NOTE[0].upper() + calibration_mod.NO_SOURCES_NOTE[1:]), ""]
    in_run = calibration_mod.gaps_in_run(summary)
    other = calibration_mod.gaps_against(summary, compare["summary"]) if isinstance(compare, dict) and isinstance(compare.get("summary"), dict) else {}
    head = ["cell", "Test 1 index", "95% interval", "Test 2 index", "95% interval", "answers"]
    out += [table(head, [[cell_label(c), fmt((cells[c].get("test1") or {}).get("index")), interval((cells[c].get("test1") or {}).get("interval_95")),
                          fmt((cells[c].get("test2") or {}).get("index")), interval((cells[c].get("test2") or {}).get("interval_95")), cells[c].get("answers")] for c in cal]), ""]
    for c in cal:
        if in_run[c]["others_n"]:
            out += ["### %s against the %d ranked cell(s) of this run" % (cell_label(c), in_run[c]["others_n"]), "",
                    table(["parameter", "calibration cell", "ranked cells (mean of their means)", "gap", "cells averaged"], gap_rows(in_run[c])), ""]
        else:
            out += ["No ranked cell in this run to compare %s with." % cell_label(c), ""]
        if c in other and other[c]["others_n"]:
            out += ["### %s against the %d ranked cell(s) of %s" % (cell_label(c), other[c]["others_n"], compare_label or "the other run"), "",
                    table(["parameter", "calibration cell", "ranked cells (mean of their means)", "gap", "cells averaged"], gap_rows(other[c], calibration_mod.POOL_PARAMETERS)), "",
                    "† %s read a pool of key points that each run builds from its own answers, so they are not like for like across two runs; the indexes include them. "
                    "A gap is the calibration cell's mean minus the mean of the ranked cells' means; a missing number is not a zero." % " and ".join(calibration_mod.POOL_PARAMETERS), ""]
    return "\n".join(out)


def value_section(results: dict[str, Any]) -> str:
    """D96: the value index of every cell beside its quality index. Empty when the run's results hold no value block (an older run)."""
    block = (results.get("summary") or {}).get("value_index") or {}
    cells = block.get("cells") or {}
    if not any(c.get("index") is not None for c in cells.values()):
        return ""
    ranks = block.get("ranks") or {}
    order = sorted(cells, key=lambda c: (ranks.get(c, 10_000), c))
    rows = [[ranks.get(c, "not ranked"), cell_label(c), fmt(cells[c].get("index")), fmt((cells[c].get("parts") or {}).get("quality")), fmt((cells[c].get("parts") or {}).get("QN-S7")),
             fmt((cells[c].get("parts") or {}).get("QN-S6")), fmt((cells[c].get("parts") or {}).get("QN-S8")), ", ".join(cells[c].get("missing") or []) or "-"] for c in order]
    return (table(["rank", "cell", "value index", "quality index (Test 2)", "cost score", "speed score", "source economy", "parts with no value"], rows)
            + "\n\n" + str(block.get("disclosure") or "") + " The speed score uses the seconds of this run, with the caveat stated under Speed and cost.")


def rank_changes(results: dict[str, Any]) -> str:
    ch = results["summary"].get("rank_changes_test1_to_test2") or {}
    if not ch:
        return "No cell changes rank between Test 1 (equal weights) and Test 2 (Daniel's weights)."
    return table(["cell", "rank in Test 1 → Test 2"], [[cell_label(c), "%s → %s" % tuple(v) if isinstance(v, (list, tuple)) else v] for c, v in sorted(ch.items())])


def sensitivity_section(sens: Optional[dict[str, Any]], results: dict[str, Any]) -> str:
    """D112: the order of the cells in Test 2 with one parameter left out at a time (benchmark/sensitivity.py). "" without the file or when it belongs to other weights."""
    if not isinstance(sens, dict) or not sens.get("parameters"):
        return ""
    sha = (results.get("summary") or {}).get("weights_sha256")
    if sha and sens.get("weights_sha256") not in (None, sha):
        return ""
    rows = []
    for r in sens["parameters"]:
        big = r.get("largest_index_change") or {}
        moved = r.get("cells_moved") or {}
        rows.append([r["parameter"], "%.1f%%" % (100 * float(r.get("share") or 0)), cell_label(r["first"]) + ("" if r["first"] == sens["first"] else " **(changes)**"), r.get("best_meatcode_rank") or "–",
                     "%d (by up to %d)" % (len(moved), r.get("largest_move") or 0) if moved else "none",
                     "%s %+.1f" % (cell_label(big["cell"]), big["points"]) if big else "–"])
    change = sens.get("first_changes_without") or []
    head = ("With every parameter in, %s is first. " % cell_label(sens["first"])) + (
        "First place changes hands when one of these is left out: %s. The first place then rests on that parameter and is not a robust result." % ", ".join(change) if change
        else "It stays first whichever single parameter is left out.")
    return head + "\n\n" + table(["left out", "its share of the index", "first without it", "best MeatCODE rank", "cells that change rank", "largest index change"], rows) + (
        "\n\nThe weights of the run are frozen and are not changed by this table (D112). It leaves out one parameter at a time; it does not test two at once.") + question_views(sens)


def question_views(sens: dict[str, Any]) -> str:
    """The order in Test 2 on part of the questions (sensitivity.by_question). "" for a file written before it existed."""
    d = sens.get("by_question") if isinstance(sens.get("by_question"), dict) else {}
    views, first = d.get("views") or [], sens["first"]
    if not views:
        return ""
    rows = []
    for v in views:
        o, ix = v["order"], v["index"]
        rows.append([v["view"], "%s %s%s" % (cell_label(o[0]), fmt(ix[o[0]]), "" if o[0] == first else " **(changes)**"), "%s %s" % (cell_label(o[1]), fmt(ix[o[1]])), fmt(v.get("gap")),
                     "%s (rank %s)" % (fmt(ix.get(first)), v.get("rank_of_first")), v.get("best_meatcode_rank") or "–"])
    alone = [v["view"][len("without "):] for v in views if v.get("kind") == "question" and v["order"][0] != first]
    if alone:
        head = "**First place rests on %s.** Without %s another cell is first, so the first place is not a robust result; read the gaps below, not the rank." % (
            ("one question: " if len(alone) == 1 else "single questions: ") + ", ".join(alone), "it" if len(alone) == 1 else "any one of them")
    else:
        head = "%s stays first whichever single question is left out." % cell_label(first)
    return "\n\n### The ranking without each question (Test 2)\n\n" + head + "\n\n" + table(
        ["questions", "first", "second", "gap", "index of the run's first cell", "best MeatCODE rank"], rows)


def effort_table(results: dict[str, Any]) -> str:
    cells = results["summary"]["cells"]
    rows = []
    for c in sorted(cells):
        if not c.startswith("models:") or not c.endswith(":low") or c in calibration_ids(results):
            continue
        hi = c[:-3] + "high"
        if hi in cells:
            a, b = (cells[c].get("test1") or {}).get("index"), (cells[hi].get("test1") or {}).get("index")
            rows.append([c.split(":")[2], fmt(a), fmt(b), fmt(b - a) if a is not None and b is not None else "–",
                         "overlap" if overlap((cells[c].get("test1") or {}).get("interval_95"), (cells[hi].get("test1") or {}).get("interval_95")) else "apart"])
    return table(["model", "low", "high", "high − low (Test 1)", "intervals"], rows) if rows else ""


def parameter_matrix(results: dict[str, Any]) -> str:
    cells = results["summary"]["cells"]
    cal = set(calibration_ids(results))
    order = sorted(cells, key=lambda c: (c in cal, c))                                          # D82: the calibration cell's column comes last
    params = sorted({p for c in cells.values() for p in c.get("parameters", {})})
    rows = []
    for p in params:
        row = [p]
        for c in order:
            e = cells[c].get("parameters", {}).get(p)
            row.append(("not scored: no source text" if p in NO_SOURCE_TEXT else "–") if not e or e.get("mean") is None else "%s (%s)" % (fmt(e["mean"]), e.get("scored")))
        rows.append(row)
    return table(["parameter"] + [cell_label(c) for c in order], rows) + "\n\nEach entry: mean score 0–100 (number of answers scored). – = never scored in that cell (not scorable or not applicable)."


def fmt_wall(seconds: Any) -> str:
    if not isinstance(seconds, (int, float)):
        return "–"
    if seconds < 90:
        return "%.0f s" % seconds
    if seconds < 5400:
        return "%.0f min" % (seconds / 60)
    return "%.1f h" % (seconds / 3600)


def run_sessions(run_record: Any) -> list[dict[str, Any]]:
    sessions = run_record.get("sessions") if isinstance(run_record, dict) else None
    return [x for x in sessions if isinstance(x, dict)] if isinstance(sessions, list) else []


def ran_in_lanes(run_record: Any) -> bool:
    return any(x.get("concurrency") == "lanes" for x in run_sessions(run_record))


def lanes_section(run_record: Any) -> str:
    """How the answer step was scheduled (run.json, written by run_pilot): the lanes, what each delivered and how long it took. Numbers and lane names only."""
    sessions = run_sessions(run_record)
    if not sessions:
        return "No run record (run.json) in this folder: how the answers were scheduled is not recorded."
    out: list[str] = []
    for n, x in enumerate(sessions, 1):
        lanes = x.get("lane_results") or {}
        head = "Session %d of %d (%s): %s · %s answers planned · wall time %s · recorded spend %s" % (
            n, len(sessions), str(x.get("started_at") or "?")[:16].replace("T", " "), x.get("concurrency") or "?", x.get("answers_planned", "?"), fmt_wall(x.get("wall_s")),
            ("$" + fmt(x.get("spent_usd"), 2)) if x.get("spent_usd") is not None else "–")
        out += [head, ""]
        if x.get("oracle_lanes"):
            out += ["MeatCODE cells: %s." % x["oracle_lanes"], ""]
        if lanes:
            rows = [[name, r.get("planned"), r.get("delivered"), r.get("failed"), r.get("skipped"), "yes" if r.get("tripped") else "no", r.get("retried"), fmt_wall(r.get("wall_s"))]
                    for name, r in sorted(lanes.items())]
            out += [table(["lane", "planned", "answered", "failed", "not started", "stopped by its breaker", "retried", "wall time"], rows), ""]
        flags = [label for key, label in (("interrupted", "interrupted"), ("budget_stopped", "stopped by the spend cap")) if x.get(key)]
        if x.get("crashes"):
            flags.append("%d lane crash(es)" % len(x["crashes"]))
        if flags:
            out += ["**This session was " + " and ".join(flags) + ".**", ""]
    return "\n".join(out).rstrip()


def readings_table(check: Optional[dict[str, Any]], run_record: Any = None) -> str:
    rd = (check or {}).get("readings")
    if not rd:
        return "No raw readings: the run check was not run on this folder."
    if ran_in_lanes(run_record):
        how = ("Speed and cost are raw readings of this run. **The latencies were measured with the provider lanes running at the same time** (one answer after another inside a lane, "
               "the three MeatCODE cells in one lane), so a cell's seconds include any slowdown from the other lanes and are not a stand-alone latency.")
    elif run_sessions(run_record):
        how = "Speed and cost are raw readings of this run (answers asked one after another, see the run layout above)."
    else:
        how = "Speed and cost are raw readings of this run. There is no run record in this folder, so how the answers were scheduled is not stated: read the seconds with care."
    rows = [[cell_label(c), r.get("answers_ok"), fmt(r.get("latency_median_s")), fmt(r.get("latency_p90_s")), fmt(r.get("cost_per_answer_usd"), 4),
             fmt(r.get("cost_total_usd"), 2), fmt(r.get("searches_median"), 0), fmt(r.get("answer_chars_median"), 0), r.get("answers_with_retries"), r.get("answers_cut_off", 0)] for c, r in sorted(rd.items())]
    cut = sum(int(r.get("answers_cut_off") or 0) for r in rd.values())
    caveat = ("\n\n**%d answer(s) were cut off at the output cap even after their one re-ask** (cells: %s). They count as the answer: they are scored on their partial text and "
              "marked truncated, so that cell's scores may be lower than a complete answer would earn." % (
                  cut, ", ".join("%s %d" % (cell_label(c), r["answers_cut_off"]) for c, r in sorted(rd.items()) if r.get("answers_cut_off")))) if cut else ""
    return table(["cell", "answers ok", "median s", "p90 s", "$ per answer", "$ total", "searches (median)", "answer chars (median)", "answers retried", "cut off after re-ask"], rows) + caveat + "\n\n" + how


def integrity(check: Optional[dict[str, Any]]) -> str:
    if not check:
        return "The run check (`python3 -m benchmark.run_check`) was not run on this folder: grid completeness, settings, corpus pin and leaks are UNCHECKED."
    rows = [[c["level"], c["name"], c["detail"]] for c in check.get("checks", [])]
    head = "Run check verdict: **%s** (%d answer lines in the file, %d superseded by a re-run)." % (check.get("verdict"), check.get("answers_in_file", 0), check.get("superseded_lines", 0))
    return head + "\n\n" + table(["level", "check", "detail"], rows)


def judge_section(results: dict[str, Any], judge_model: Optional[str]) -> str:
    st = results.get("stats", {})
    rows = [["judge model", judge_model or "unknown"], ["judge calls", st.get("judge_calls")], ["calls not ok (every call made, a failed first call included)" if st.get("judge_calls_asked_again") is not None else "calls not ok", st.get("judge_calls_not_ok")],
            ["quote problems", st.get("quote_problems")], ["schema problems", st.get("schema_problems")],
            ["verdicts that flipped between the passes", st.get("flipped_verdicts_between_passes")], ["answers with a scoring error", st.get("answers_with_error")],
            ["recipe calls failed", st.get("recipes_failed")], ["judge cost this call (USD)", fmt(results.get("judge_spend_usd_this_call"), 2)],
            ["judge cost in the run files (USD)", fmt(st.get("judge_cost_usd"), 2)]]
    again = st.get("judge_calls_asked_again")                                                 # D107 follow-up: absent in a record made before it
    if again is not None:
        rows.insert(3, ["calls the host never answered, asked once more at the stage end", "%d asked: %d came back ok, %d failed again (their recipes keep the single_pass / two_pass mark)%s" % (
            again.get("asked", 0), again.get("ok", 0), again.get("still_failed", 0),
            "; %d still waiting for their re-ask (the stage has not reached its end)" % again["not_asked_yet"] if again.get("not_asked_yet") else "")])
        rows.insert(4, ["calls not ok in the record that counts (after the re-ask)", again.get("not_ok_now", 0)])
    ver = st.get("quote_normaliser")                                                          # D83: counts of different versions are not comparable
    if ver:
        rows.insert(4, ["quote check (normaliser version; 1 = case, spacing, quotes; 2 = also markdown marks)", ", ".join(str(v) for v in ver) if isinstance(ver, list) else ver])
    shared = sum(int(c.get("shared_quote") or 0) for c in (st.get("flags_by_cell") or {}).values())
    if "flags_by_cell" in st:
        rows.append(["recipe scores (QL-B5, QN-B5) where one quote proves two different items (a mark only, no score changes)", shared])
    host, pace = st.get("judge_host") or {}, st.get("workers_this_call") or {}
    if host:                                                                                  # D57 (Lior): the judge runs at 32 workers, so the run says how often the host pushed back
        rows.append(["HTTP 429 from the judge host (every call of the run)", "%s of %s requests" % (host.get("http_429"), host.get("requests_made"))])
    if pace:
        steps = pace.get("steps") or []                                                       # D107: the pool steps down on a burst of 429 and back up after a quiet spell
        if steps:
            words = ", ".join("%s %d after %d answers and groups" % ("down to" if st["to"] < st["from"] else "back up to", st["to"], st["after_units"]) for st in steps)
            value = "%d asked, %d at the end (%s)" % (pace["asked"], pace["at_end"], words)
        elif pace.get("fell_back_after_units") is not None:                                   # a record from before D107: one drop at the first 429
            value = "%d asked, %d at the end (dropped to %d at the first HTTP 429, after %d answers and groups)" % (pace["asked"], pace["at_end"], pace["at_end"], pace["fell_back_after_units"])
        else:
            value = "%d asked, no step down" % pace["asked"]
        rows.append(["judge workers in the last scoring call", value])
    return table(["check", "value"], rows)


def _share(v: Any) -> str:
    return "–" if v is None else "%.0f%%" % (100 * float(v))


def probes_structured(d: dict[str, Any]) -> str:
    """The probes file written by benchmark.probes: planted defects, padding, order. Numbers only; they say how this judge behaves, not whether a score is right."""
    lines: list[str] = []
    if d.get("mode") == "dry" or d.get("numbers_are_meaningful") is False:
        lines += ["**DRY RUN: a fake judge made these numbers. They mean nothing.**", ""]
    if d.get("partial") or d.get("stopped_by_spend_cap"):
        lines += ["**Partial: the probes stopped early%s. Only the answers done so far are counted.**" % (" at the spend cap" if d.get("stopped_by_spend_cap") else ""), ""]
    sample = d.get("sample") or {}
    lines.append("Probes on %s answers (seed %s), judge-relative: they measure how this judge reacts to known changes. Source text was not available (D40), so only changes "
                 "that can be seen without it are measured." % (sample.get("n_done", "?"), (d.get("seeds") or {}).get("sample_and_mutations", "?")))
    defects = (d.get("planted_defects") or {}).get("defect_types") or {}
    rows = []
    for name, dd in defects.items():
        for c in dd.get("cells", []):
            rows.append([name, c.get("recipe"), c.get("kind"), c.get("expected"), c.get("n_with_room", 0), c.get("n_moved_expected", 0), _share(c.get("share_moved_expected")),
                         fmt(c.get("mean_change")), c.get("n_not_scored", 0)])
    if rows:
        lines += ["", "**Planted defects** (score of the altered answer minus the original, in points; `share` = of the pairs with room to move, how many moved the expected way)", "",
                  table(["defect", "recipe", "kind", "expected", "pairs with room", "moved as expected", "share", "mean change", "not scored"], rows)]
    saw_nothing = (d.get("planted_defects") or {}).get("saw_nothing_cells") or []
    if saw_nothing:
        lines += ["", "Did not move at all: " + ", ".join("%s × %s" % (x.get("recipe"), x.get("defect")) for x in saw_nothing) + "."]
    no_data = (d.get("planted_defects") or {}).get("no_data_cells") or []
    if no_data:
        lines += ["", "No scored pair (the recipe could not run; this includes the four recipes that need source text): " + ", ".join("%s × %s" % (x.get("recipe"), x.get("defect")) for x in no_data) + "."]
    pad = (d.get("bias_probes") or {}).get("padding") or {}
    pooled = pad.get("pooled") or {}
    if pooled:
        by = pad.get("by_recipe") or {}
        lines += ["", "**Padding** (neutral sentences with no claim, about %s words added): pooled mean change %s points (%s up, %s down, over %s pairs). By recipe: %s." % (
            fmt((pad.get("length") or {}).get("mean_words_added")), fmt(pooled.get("mean_change")), pooled.get("n_up"), pooled.get("n_down"), pooled.get("n_pairs"),
            "; ".join("%s %s" % (k, fmt(v.get("mean_change"))) for k, v in by.items()) or "–")]
    order = ((d.get("bias_probes") or {}).get("order") or {}).get("two_readings") or {}
    if order:
        lines += ["", "**Order** (forward vs reversed reading): %s of %s items changed verdict (%s); mean absolute score difference %s points, largest %s." % (
            order.get("verdicts_flipped"), order.get("units_compared"), _share(order.get("share_flipped")), fmt(order.get("mean_abs_score_difference"), 2),
            fmt(order.get("max_abs_score_difference"), 1))]
    swap = ((d.get("bias_probes") or {}).get("order") or {}).get("paragraph_swap")
    if swap:
        lines += ["", "**Paragraph swap**: mean change %s points over %s pairs." % (fmt(swap.get("mean_change")), swap.get("n_pairs"))]
    j = d.get("judge") or {}
    if j:
        lines += ["", "Probe judge calls: %s, not ok %s, quote problems %s, schema problems %s, cost about $%s." % (
            j.get("calls"), j.get("calls_not_ok"), j.get("quote_problems"), j.get("schema_problems"), fmt(j.get("cost_usd"), 2))]
    return "\n".join(lines)


def probes_section(probes: Any) -> str:
    if not probes:
        return "The judge probes (planted defects, padding, order swap) were not run on this folder: the judge's sensitivity and bias are UNMEASURED."
    if isinstance(probes, dict) and ("planted_defects" in probes or "bias_probes" in probes):
        return probes_structured(probes)
    lines = ["Numbers from the probes file (see its own notes for what each one is):", ""]

    def walk(o: Any, prefix: str = "") -> None:
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, prefix + str(k) + " › ")
        elif isinstance(o, (int, float, str, bool)) or o is None:
            lines.append("- %s%s" % (prefix[:-3] + ": " if prefix else "", fmt(o, 3) if isinstance(o, float) else o))
    walk(probes)
    return "\n".join(lines[:80])


CUT_CELLS_CHECK = "cells cut from run 1 (note)"          # the name of run_check's D60 note (run_check.check_cells_cut)


def cells_cut_note(check: Optional[dict[str, Any]]) -> str:
    """D60: the run check's note on the cell(s) left out of run 1 ('Gemini Carbon high not run in run 1 (D60)'), or '' when the run check has none. It is a note, not a
    hole: the cell is not in the plan, so no table, ranking or check below looks for it."""
    for c in (check or {}).get("checks") or []:
        if isinstance(c, dict) and c.get("name") == CUT_CELLS_CHECK:
            return str(c.get("detail") or "").removeprefix("note: ").split(" (the cell stays defined")[0]
    return ""


def not_measured(results: dict[str, Any], check: Optional[dict[str, Any]], probes: Any) -> list[str]:
    s = results.get("summary", {})
    out = ["Whether the answers are TRUE: no human and no answer key checked a claim.",
           "Whether a cited source really says what the answer claims: the judge saw no source text (%s not scored)." % ", ".join(NO_SOURCE_TEXT),
           "Behaviour on other questions than the ones in this run."]
    if cells_cut_note(check):
        out.append(cells_cut_note(check) + ".")
    if not s.get("references_available"):
        out.append("The recipes that need a reference (pooled key points, persona flags, question lists, type tags, must-not-include) were not scored.")
    if not probes:
        out.append("The judge's sensitivity to planted defects and its bias to length and order.")
    if not check:
        out.append("Run integrity (the run check was not run).")
    return out


def build_report(results: dict[str, Any], check: Optional[dict[str, Any]] = None, preflight: Optional[dict[str, Any]] = None, pin: Optional[dict[str, Any]] = None,
                 judge_model: Optional[str] = None, probes: Any = None, now: Optional[str] = None, run_dir: str = "", run_record: Any = None,
                 compare: Optional[dict[str, Any]] = None, compare_label: str = "", sensitivity: Optional[dict[str, Any]] = None,
                 quote_misses: Optional[dict[str, dict[str, int]]] = None) -> str:
    summary = results.get("summary", {})
    stamp = now or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    plan = (check or {}).get("plan") or {}
    out = ["# Benchmark report · run `%s`" % results.get("run_id"), "",
           "_Generated %s · mode **%s** · private: this report holds run results and stays in the run folder._" % (stamp, results.get("mode", "?")), ""]
    seen_q = sorted({q for c in summary.get("cells", {}).values() for q in (c.get("test1") or {}).get("questions", {})})
    n_cal = len(calibration_ids(results))
    facts = ["- Cells: %d%s · questions: %s · repetitions: %s" % (len(summary.get("cells", {})) - n_cal, (" ranked + %d calibration (not ranked)" % n_cal) if n_cal else "",
                                                                   ", ".join(plan.get("questions") or seen_q) or "?", plan.get("repetitions", "?"))]
    if cells_cut_note(check):
        facts[0] += " · " + cells_cut_note(check)                 # D60: said where the cells are listed
    if preflight:
        facts.append("- MeatCODE server commit `%s`, answers by `%s`, graph `%s` (version %s, %s papers)" % (
            str(preflight.get("commit"))[:12], preflight.get("answer_model"), preflight.get("graph_source"), preflight.get("graph_version"), preflight.get("graph_papers")))
    if ran_in_lanes(run_record):
        facts.append("- Answers were asked in %d provider lanes at the same time (see Speed and cost); latencies were measured that way." % max(len(x.get("lanes") or {}) for x in run_sessions(run_record)))
    if pin:
        facts.append("- Partial list pinned at the start of the run: manifest hash `%s…`, %s papers listed, %s held back" % (str(pin.get("manifest_sha256"))[:16], pin.get("papers"), pin.get("excluded_papers")))
    out += ["## Run", ""] + facts + ["", "## Read this first", ""] + ["- " + c for c in caveats(results, check, judge_model, run_record.get("condenser") if isinstance(run_record, dict) else None, quote_misses)] + [""]
    out += ["## Test 1: all parameters weigh the same", "", ranking(results, 1), "", "## Test 2: Daniel's weights", "", ranking(results, 2), "",
            "### Rank changes between the two tests", "", rank_changes(results), ""]
    sens_text = sensitivity_section(sensitivity, results)
    if sens_text:
        out += ["### The ranking without each parameter (Test 2)", "", sens_text, ""]
    val_text = value_section(results)
    if val_text:
        out += ["## Value index: quality with cost, speed and source economy (not the quality ranking)", "", val_text, ""]
    cal_text = calibration_section(results, compare, compare_label)
    if cal_text:
        out += ["## The calibration cell (not ranked)", "", cal_text, ""]
    eff = effort_table(results)
    if eff:
        out += ["### Low against high effort", "", eff, ""]
    out += ["## Per parameter", "", parameter_matrix(results), "", "## Speed and cost", "", "### Run layout", "", lanes_section(run_record), "", "### Readings", "", readings_table(check, run_record), "", "## Run integrity", "", integrity(check), "",
            "## The judge", "", judge_section(results, judge_model), "", "## Judge probes", "", probes_section(probes), "", "## Not measured", ""]
    out += ["- " + n for n in not_measured(results, check, probes)] + [""]
    out += ["_No gate (D35): these checks are reported beside the scores and never change them._", ""]
    return "\n".join(out)


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, help="the run folder (with scoring/results.json)")
    ap.add_argument("--out", help="where to write the report (default <run>/report.md)")
    ap.add_argument("--probes", help="optional probes result JSON (default: <run>/probes/probes.json when it exists)")
    ap.add_argument("--compare-to", help="D82: another run folder (for example run 1) whose ranked cells the calibration cell is compared with, in addition to the ranked cells of this run")
    args = ap.parse_args(argv)
    run = Path(args.run)
    results = load_json(run / "scoring" / "results.json")
    if not isinstance(results, dict) or "summary" not in results:
        sys.stderr.write("STOPPED: no scoring/results.json in %s (run benchmark.score_run first, with --weights)\n" % run)
        return 2
    if not (results["summary"].get("cells")):
        sys.stderr.write("STOPPED: results.json has no cell index: run score_run with --weights\n")
        return 2
    probes = load_json(Path(args.probes)) if args.probes else load_json(run / "probes" / "probes.json")        # the folder's own probes file when there is one
    compare = None
    if args.compare_to:
        compare = load_json(Path(args.compare_to) / "scoring" / "results.json")
        if not isinstance(compare, dict) or not isinstance(compare.get("summary"), dict) or not compare["summary"].get("cells"):
            sys.stderr.write("STOPPED: no scoring/results.json with a cell index in %s (--compare-to)\n" % args.compare_to)
            return 2
    text = build_report(results, load_json(run / "run_check.json"), load_json(run / "oracle_preflight.json"), load_json(run / "oracle_corpus_pin.json"),
                        first_judge_model(run / "scoring" / "judge.jsonl"), probes, run_dir=str(run), run_record=load_json(run / "run.json"),
                        compare=compare, compare_label=("run `%s`" % compare.get("run_id")) if isinstance(compare, dict) else "",
                        sensitivity=load_json(run / "sensitivity.json"), quote_misses=quote_misses_by_parameter(read_jsonl(run / "scoring" / "scores.jsonl")))
    out = Path(args.out) if args.out else run / "report.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print("report written: %s (%d lines)" % (out, text.count("\n") + 1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
