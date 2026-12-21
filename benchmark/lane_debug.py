# Last updated: 2026-12-21 23:41 UTC · Claude (Sonnet 5.5, advisory 2) · D94: graph-improved is read like graph-curated · earlier 2026-12-21 22:52 UTC · Claude (Sonnet 5.5, advisory) · NEW (D91, Lior 21 Dec: "debug the meatcode runways and understand exactly where they fail in the process"): a free, read-only stage-by-stage diagnosis of every MeatCODE answer in a run folder
"""Where does a MeatCODE answer fail in the process? (D91)

A MeatCODE answer is made in steps. This module reads the answer records of a run folder (answers.jsonl, nothing else is opened, nothing is asked, nothing is spent) and
says for every answer which step is the FIRST that failed or looks wrong, with the evidence the record holds:

    classic-full, classic-partial (the product's classic route, on the local Oracle)
        condense   the keyword terms the search used (D68), and the draft they were frozen from (D73)
        ask        did the server call succeed (status, errors, tries)
        retrieval  how many sources came back; whether the strict match found nothing and the looser fallback supplied them (`used_fallback`)
        corpus     the pool the server says it searched (the partial manifest applied?)
        passages   did every source carry the text the model saw (the judge and QN-S3 read it)
        answer     the length of the answer (a very short one is the "short form")
        citations  which sources the answer cites, markers that point at no retrieved source
        time       the total seconds, and the first chunk (retrieval plus the first words) when the server reports it
    graph (the Oracle's graph route): ask, retrieval (are the "sources" papers or only graph concepts?), passages, answer, citations, time
    graph-curated (the local benchmark graph cell, D87): condense, ask, retrieval (the retrieval block: entities, relations, kept passages, papers), passages, answer, citations, time

A step after a failed `ask` is "skip" (not reached), so the first failure is never blamed on a step that could not have run. Levels: pass, warn (suspicious, the run
goes on), FAIL (the answer is not what the cell promises), skip. A trap or gap question that legitimately retrieves nothing is a pass when the record carries its class.

    python3 -m benchmark.lane_debug data/benchmark/runs/<run id> [more run folders] [--cells classic,graph] [--questions inv-02,inv-17] [--json out.json]

Only ids, numbers and the words the checks write are printed: no question, answer or persona text.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from . import answer_store
from .oracle_adapter import _cited_ids
from .redact import redact

PASS, WARN, FAIL, SKIP = "pass", "warn", "FAIL", "skip"
Stage = tuple[str, str, str]                      # (step, level, detail)
SHORT_ANSWER, EMPTY_ANSWER = 800, 200             # characters: a classic answer is 1,800 to 5,000; the Oracle graph's short form was 469
SLOW_ANSWER_S, SLOW_FIRST_CHUNK_S = 180.0, 60.0
NO_RETRIEVAL_EXPECTED = ("trap", "gap")           # a question the corpus does not cover: nothing retrieved is the right behaviour


LOCAL_KINDS = ("graph-curated", "graph-improved")       # D87, D94: the local graph cells read the same retrieval block


def kind_of(cell_id: Any) -> Optional[str]:
    """`classic-full`, `classic-partial`, `graph`, `graph-curated`, `graph-other` (a harness variant such as graph-v3) or None for a cell that is not a MeatCODE cell."""
    parts = str(cell_id).split(":")
    if len(parts) < 3 or parts[0] != "meatcode":
        return None
    kind = parts[2]
    return kind if kind in ("classic-full", "classic-partial", "graph") + LOCAL_KINDS else ("graph-other" if kind.startswith("graph") else "classic-other" if kind.startswith("classic") else None)


def _short(text: Any, n: int = 150) -> str:
    text = " ".join(redact(str(text)).split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _int_ids(values: Any) -> list[int]:
    out = []
    for v in values or []:
        if isinstance(v, int) and not isinstance(v, bool):
            out.append(v)
        else:
            return []                              # the ids of the Oracle's graph are concept names: the dangling-marker check does not apply
    return out


# ------------------------------------------------------------------------------------------------------------------------------- the steps
def _condense(rec: dict[str, Any]) -> Stage:
    s = rec.get("settings") or {}
    terms = rec.get("retrieval_terms") or []
    n = len(terms) if terms else int(s.get("retrieval_terms_n") or 0)
    if s.get("keyword_condensing") is not True:
        return ("condense", WARN, "no keyword condensing: the whole question was the search text (a record from before D68)")
    if not n:
        return ("condense", FAIL, "the condenser gave no keyword term, so nothing sensible could be searched")
    frozen = str(s.get("condenser_frozen_from") or "")
    return ("condense", PASS, "%d term(s), %s" % (n, ("frozen from %s" % frozen) if frozen else "condensed live by %s" % (s.get("condenser_model") or "the condenser")))


def _ask(rec: dict[str, Any]) -> Stage:
    status, tries = rec.get("status"), int(rec.get("attempts") or 1)
    if status == "ok":
        return ("ask", WARN if tries > 1 else PASS, "asked %d times before it worked" % tries if tries > 1 else "ok")
    if status == "truncated":
        return ("ask", WARN, "cut off (stop reason %s): the answer stops short" % (rec.get("stop_reason") or "?"))
    errs = "; ".join(str(e) for e in rec.get("errors") or [])
    return ("ask", FAIL, "status %s: %s" % (status, _short(errs) or "no error text"))


def _sources(rec: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for s in rec.get("sources") or [] if isinstance(s, dict)]


def _is_paper(src: dict[str, Any]) -> bool:
    url = str(src.get("url") or "")
    return bool(src.get("doi")) or url.startswith("http") or (url.startswith("meatcode://source/") and url[len("meatcode://source/"):].isdigit())


def _retrieval(rec: dict[str, Any], kind: str) -> Stage:
    s, srcs = rec.get("settings") or {}, _sources(rec)
    if kind in LOCAL_KINDS:
        r = s.get("retrieval")
        if not isinstance(r, dict):
            return ("retrieval", FAIL, "the record has no retrieval block: what the model was given is unverified")
        head = "%s entities, %s relations, %s of %s pooled passages kept, %s paper(s)" % (r.get("entities"), r.get("relations"), r.get("chunks_kept"), r.get("pool_size"), r.get("papers"))
        if not r.get("chunks_kept"):
            return ("retrieval", FAIL, "no passage was kept after the rerank (%s)" % head)
        if not r.get("papers"):
            return ("retrieval", FAIL, "passages were kept but they name no paper (%s)" % head)
        synth = int(r.get("papers_not_in_corpus_table") or 0)
        return ("retrieval", WARN if synth else PASS, head + ("; %d paper(s) have no corpus row (synthetic ids)" % synth if synth else ""))
    if not srcs:
        if str(rec.get("question_class") or "") in NO_RETRIEVAL_EXPECTED:
            return ("retrieval", PASS, "nothing retrieved, as expected for a %s question" % rec.get("question_class"))
        fb = " (the strict match and the looser fallback both found nothing)" if s.get("used_fallback") else ""
        return ("retrieval", FAIL, "nothing was retrieved%s: the answer is the model's own, with no corpus evidence" % fb)
    if kind == "graph":
        papers = sum(1 for x in srcs if _is_paper(x))
        if not papers:
            return ("retrieval", FAIL, "%d source(s), but all are graph concepts (names), not papers: the answer cannot cite a paper" % len(srcs))
        return ("retrieval", PASS if papers == len(srcs) else WARN, "%d source(s), %d of them papers" % (len(srcs), papers))
    if kind.startswith("classic") and s.get("used_fallback"):
        return ("retrieval", WARN, "%d source(s), but only the looser fallback found them: the strict match found nothing" % len(srcs))
    return ("retrieval", PASS, "%d source(s)" % len(srcs))


def _corpus(rec: dict[str, Any], kind: str) -> Optional[Stage]:
    if not kind.startswith("classic"):
        return None
    corpus = (rec.get("settings") or {}).get("corpus")
    if not isinstance(corpus, dict):
        return ("corpus", FAIL if kind == "classic-partial" else WARN, "the server report shows no corpus: the pool of this answer is unverified")
    if kind == "classic-partial":
        ok = corpus.get("papers") and corpus.get("excluded_papers") and corpus.get("manifest_sha256")
        return ("corpus", PASS if ok else FAIL, "%s papers listed, %s excluded, manifest %s" % (corpus.get("papers"), corpus.get("excluded_papers"), str(corpus.get("manifest_sha256"))[:12])
                if ok else "the partial-corpus manifest was not applied (papers %s, excluded %s)" % (corpus.get("papers"), corpus.get("excluded_papers")))
    return ("corpus", PASS if corpus.get("corpus_id") else WARN, str(corpus.get("corpus_id") or "no corpus id"))


def _passages(rec: dict[str, Any]) -> Stage:
    srcs = _sources(rec)
    if not srcs:
        return ("passages", SKIP, "no source")
    with_text = sum(1 for x in srcs if x.get("passages"))
    if not with_text:
        return ("passages", FAIL, "none of the %d source(s) carries the text the model saw: the judge and QN-S3 cannot check a claim against it" % len(srcs))
    if with_text == len(srcs):
        return ("passages", PASS, "%d of %d source(s) carry their passages" % (with_text, len(srcs)))
    why = Counter(str(x.get("pdf_access") or "unknown") for x in srcs if not x.get("passages"))               # what the sources without a passage are (their stored-PDF state)
    return ("passages", WARN, "%d of %d source(s) carry their passages; without: %s" % (with_text, len(srcs), ", ".join("%s x%d" % kv for kv in sorted(why.items()))))


def _answer(rec: dict[str, Any]) -> Stage:
    n = len((rec.get("answer_text") or "").strip())
    if n < EMPTY_ANSWER:
        return ("answer", FAIL, "%d characters: no answer" % n)
    return ("answer", WARN if n < SHORT_ANSWER else PASS, "%d characters%s" % (n, " (the short form)" if n < SHORT_ANSWER else ""))


def _citations(rec: dict[str, Any]) -> Stage:
    srcs, text = _sources(rec), rec.get("answer_text") or ""
    cited = _cited_ids(text)
    allowed = set(_int_ids((rec.get("settings") or {}).get("source_ids_in_order")))
    dangling = sorted(cited - allowed) if allowed else []
    if dangling:
        return ("citations", FAIL, "marker(s) %s point at no retrieved source (%d retrieved)" % (", ".join("[%d]" % d for d in dangling[:5]), len(srcs)))
    flagged = sum(1 for x in srcs if x.get("cited"))
    if srcs and not cited and not flagged:
        return ("citations", WARN, "%d source(s) retrieved, the answer cites none" % len(srcs))
    if not srcs:
        return ("citations", SKIP, "no source")
    return ("citations", PASS, "%d of %d source(s) cited, %d marker(s)" % (flagged or len(cited & allowed) or len(cited), len(srcs), len(cited)))


def _time(rec: dict[str, Any]) -> Stage:
    secs = float(rec.get("latency_s") or 0.0)
    t = (rec.get("settings") or {}).get("timings") or {}
    first = t.get("first_chunk_s")
    head = "%.1f s" % secs + (", first chunk after %.1f s" % first if isinstance(first, (int, float)) else "")
    if secs > SLOW_ANSWER_S:
        return ("time", WARN, head + ": slow")
    if isinstance(first, (int, float)) and first > SLOW_FIRST_CHUNK_S:
        return ("time", WARN, head + ": the retrieval or the first words were slow")
    return ("time", PASS, head)


def stages_of(rec: dict[str, Any]) -> list[Stage]:
    """The steps of one answer record, in the order the process runs them. [] for an answer that is not a MeatCODE cell's. Pure: nothing is read or changed."""
    kind = kind_of(rec.get("cell_id"))
    if kind is None:
        return []
    out: list[Stage] = []
    if kind in ("classic-full", "classic-partial", "classic-other") + LOCAL_KINDS:
        out.append(_condense(rec))
    ask = _ask(rec)
    out.append(ask)
    rest: list[Stage] = [_retrieval(rec, kind)]
    corpus = _corpus(rec, kind)
    if corpus:
        rest.append(corpus)
    rest += [_passages(rec), _answer(rec), _citations(rec), _time(rec)]
    if ask[1] == FAIL:                                           # a call that failed never reached the later steps: they are not blamed
        rest = [(name, SKIP, "not reached: the ask failed") for name, _, _ in rest]
    return out + rest


def first_problem(stages: list[Stage]) -> tuple[str, str]:
    """(level, step) of the first FAIL, else of the first warn; ("pass", "") when there is none."""
    for level in (FAIL, WARN):
        for name, lv, _ in stages:
            if lv == level:
                return level, name
    return PASS, ""


# ------------------------------------------------------------------------------------------------------------------------------- a run folder
def read_classes(path: Path) -> dict[str, str]:
    """{question id: class} from a questions file (`question.jsonl` of a smoke run, or the questions file): ONLY the id and the class are read, never the text."""
    out: dict[str, str] = {}
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                if d.get("id") and d.get("class"):
                    out[str(d["id"])] = str(d["class"])
    except (OSError, ValueError):
        return {}
    return out


def diagnose(run_dir: Path, *, cells: Optional[list[str]] = None, questions: Optional[list[str]] = None, classes: Optional[dict[str, str]] = None) -> list[dict[str, Any]]:
    """One entry per MeatCODE answer of the run folder (the latest line of each answer): cell, question id, repetition, the steps, the first problem. `classes` ({question id: class})
    tells a trap or gap question, for which nothing retrieved is right; without it, a smoke run's own `question.jsonl` is read."""
    rows = answer_store.latest_rows(answer_store.read_jsonl(answer_store.answers_path(Path(run_dir))))
    classes = dict(classes) if classes is not None else read_classes(Path(run_dir) / "question.jsonl")
    out = []
    for rec in sorted(rows, key=lambda r: (str(r.get("cell_id")), str(r.get("question_id")), int(r.get("repetition") or 1))):
        if kind_of(rec.get("cell_id")) is None:
            continue
        if cells and not any(c in str(rec.get("cell_id")) for c in cells):
            continue
        if questions and str(rec.get("question_id")) not in questions:
            continue
        if not rec.get("question_class") and classes.get(str(rec.get("question_id"))):
            rec = dict(rec, question_class=classes[str(rec.get("question_id"))])
        stages = stages_of(rec)
        level, step = first_problem(stages)
        out.append({"run": Path(run_dir).name, "cell": str(rec.get("cell_id")), "question": str(rec.get("question_id")), "repetition": int(rec.get("repetition") or 1),
                    "status": rec.get("status"), "stages": [{"step": a, "level": b, "detail": c} for a, b, c in stages], "first_problem": {"level": level, "step": step}})
    return out


def summarise(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per cell: the answers, how many are clean, and the steps where the first FAIL / the first warning sat."""
    by: dict[str, dict[str, Any]] = {}
    for e in entries:
        c = by.setdefault(e["cell"], {"answers": 0, "clean": 0, "failed_at": Counter(), "warned_at": Counter()})
        c["answers"] += 1
        level, step = e["first_problem"]["level"], e["first_problem"]["step"]
        if level == PASS:
            c["clean"] += 1
        elif level == FAIL:
            c["failed_at"][step] += 1
        else:
            c["warned_at"][step] += 1
    return by


MARK = {PASS: "ok", WARN: "warn", FAIL: "FAIL", SKIP: "-"}


def render(entries: list[dict[str, Any]], *, details: bool = True, say: Any = print) -> None:
    if not entries:
        say("No MeatCODE answer in this run folder.")
        return
    for e in entries:
        strip = " ".join("%s:%s" % (s["step"], MARK[s["level"]]) for s in e["stages"])
        lv, step = e["first_problem"]["level"], e["first_problem"]["step"]
        verdict = "clean" if lv == PASS else "%s at %s" % ("FAILS" if lv == FAIL else "warns", step)
        say("%-28s %-8s r%d  %s  |  %s" % (e["cell"].split(":", 2)[-1], e["question"], e["repetition"], verdict, strip))
        if details:
            for s in e["stages"]:
                if s["level"] in (WARN, FAIL):
                    say("      %-9s %-4s %s" % (s["step"], MARK[s["level"]], s["detail"]))
    say("")
    say("Per cell (the first problem of each answer):")
    for cell, c in summarise(entries).items():
        bits = ["%d answer(s), %d clean" % (c["answers"], c["clean"])]
        if c["failed_at"]:
            bits.append("fails at " + ", ".join("%s x%d" % kv for kv in c["failed_at"].most_common()))
        if c["warned_at"]:
            bits.append("warns at " + ", ".join("%s x%d" % kv for kv in c["warned_at"].most_common()))
        say("  %-34s %s" % (cell, " · ".join(bits)))


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+", help="run folder(s) holding answers.jsonl")
    ap.add_argument("--cells", help="comma list: only cells whose id contains one of these (e.g. classic,graph-curated)")
    ap.add_argument("--questions", help="comma list of question ids")
    ap.add_argument("--questions-file", help="a questions file: only each question's id and class are read (a trap or gap question may retrieve nothing)")
    ap.add_argument("--json", help="also write the entries to this file (ids, numbers and the check words only)")
    ap.add_argument("--brief", action="store_true", help="one line per answer, no detail lines")
    args = ap.parse_args(argv)
    cells = [c.strip() for c in args.cells.split(",") if c.strip()] if args.cells else None
    qs = [q.strip() for q in args.questions.split(",") if q.strip()] if args.questions else None
    entries: list[dict[str, Any]] = []
    for run in args.runs:
        if not (Path(run) / "answers.jsonl").exists():
            sys.stderr.write("No answers.jsonl in %s\n" % run)
            return 2
        entries += diagnose(Path(run), cells=cells, questions=qs, classes=read_classes(Path(args.questions_file)) if args.questions_file else None)
    render(entries, details=not args.brief)
    if args.json:
        Path(args.json).write_text(json.dumps(entries, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
