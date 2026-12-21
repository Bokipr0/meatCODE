# Last updated: 2026-12-21 14:55 UTC · Claude (Sonnet 5.5, advisory) · NEW (D75 trial, for Lior's D68/D72): the check of the small live classic-cell trial; counts and yes/no only
"""The check of the small live trial of the two classic MeatCODE cells with FROZEN keywords (D72/D73): one run folder in, counts and yes/no out. It reads the
run's answers.jsonl, its raw request files, its condenser folder and run.json; it makes no call and prints NO question text, NO keyword and NO answer text.

Per answer it checks that: the status is ok; the question asked is a question of the trial (its hash); the sources are present where the trial expects them and
absent where it expects none; the keywords were recorded, were sent in the request (`benchmark.retrieval_terms`) and equal the recorded ones; the original question
(not the keywords) is the request's `question`; the settings carry `condenser_frozen_from`, a zero condenser cost, the rig's echo of the query hash (`retrieval_terms_echo_ok`)
and none of the keywords. For the run: the condenser folder is frozen (manifest), run.json's condenser block says frozen with cost 0 and no claim of the current prompt
hash. It then prints the cost of every answer and the mean cost of an answer WITH sources and one WITHOUT (the plan's classic cost is a floor).

What it cannot see: the prompt the answering model finally received is built inside the local Oracle and is not recorded; this check covers what the benchmark
SENT (the original question, the keywords as a separate field) and the rig's echo; that the rig hands the original question to the answer prompt is a unit test
(tests/test_condenser.py, RigPatchTests).

usage: python3 -I benchmark/tools/classic_trial_check.py <run folder> --questions <questions jsonl> --expect-sources inv-02 --expect-no-sources inv-42 [--cap 0.30]
exit code 0 = no problem, 1 = a problem, 2 = the folder cannot be read."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", help="the run folder")
    ap.add_argument("--questions", required=True, help="the questions file of the trial (JSONL of {id, text}); only hashes of it are used")
    ap.add_argument("--expect-sources", action="append", default=[], help="a question id whose answers must have sources (repeatable)")
    ap.add_argument("--expect-no-sources", action="append", default=[], help="a question id whose answers must have NO source (repeatable)")
    ap.add_argument("--cap", type=float, default=None, help="the spend cap of the trial, USD")
    a = ap.parse_args(argv)
    run = Path(a.run)
    answers = read_jsonl(run / "answers.jsonl")
    questions = {str(q["id"]): str(q.get("text") or "") for q in read_jsonl(Path(a.questions))}
    if not answers or not questions:
        print("STOPPED: no answers or no questions to check in %s" % run)
        return 2
    problems: list[str] = []
    notes: list[str] = []

    def bad(who: str, msg: str) -> None:
        problems.append("%s: %s" % (who, msg))

    costs_with, costs_without = [], []
    print("---- per answer (counts and yes/no only) ----")
    for r in sorted(answers, key=lambda r: (str(r.get("question_id")), str(r.get("cell_id")))):
        who = "%s on %s" % (r.get("question_id"), str(r.get("cell_id")).split("meatcode:")[-1])
        qid = str(r.get("question_id"))
        settings = r.get("settings") or {}
        terms = [str(t) for t in (r.get("retrieval_terms") or [])]
        n_src = len(r.get("sources") or [])
        cost = float((r.get("cost_usd") or {}).get("total") or 0.0)
        if r.get("status") != "ok":
            bad(who, "status %s" % r.get("status"))
        if qid not in questions:
            bad(who, "not a question of the trial")
        elif r.get("question_sha256") != sha(questions[qid].strip()) and r.get("question_sha256") != sha(questions[qid]):
            bad(who, "the question hash of the record is not the trial question's")
        if qid in a.expect_sources and n_src < 1:
            bad(who, "expected sources, got none")
        if qid in a.expect_no_sources and n_src != 0:
            bad(who, "expected no source, got %d" % n_src)
        (costs_with if n_src else costs_without).append(cost)
        if len(terms) < 3:
            bad(who, "fewer than 3 keywords recorded (%d)" % len(terms))
        if settings.get("keyword_condensing") is not True:
            bad(who, "keyword_condensing is not true")
        if settings.get("condenser_frozen_from") in (None, ""):
            bad(who, "condenser_frozen_from is not set")
        if float(settings.get("condenser_cost_usd_shared") if settings.get("condenser_cost_usd_shared") is not None else -1) != 0.0:
            bad(who, "the condenser cost is not 0")
        if settings.get("retrieval_terms_echo_ok") is not True:
            bad(who, "the rig did not echo the query hash")
        if terms and any(t in json.dumps(settings, ensure_ascii=False) for t in terms):
            bad(who, "a keyword appears in the settings")
        sent_terms, sent_question_ok = None, None
        for path in (r.get("raw_paths") or []):
            p = run / str(path) if not Path(str(path)).is_absolute() else Path(str(path))
            if p.name.endswith(".request.json") and p.is_file():
                try:
                    body = json.loads(p.read_text(encoding="utf-8"))
                except ValueError:
                    continue
                sent_terms = (body.get("benchmark") or {}).get("retrieval_terms")
                sent_question_ok = qid in questions and str(body.get("question") or "").strip() == questions[qid].strip()
        if sent_terms is None:                                                 # raw_paths may be missing: look for the file by trace id
            p = run / "raw" / ("%s.request.json" % r.get("trace_id"))
            if p.is_file():
                try:
                    body = json.loads(p.read_text(encoding="utf-8"))
                    sent_terms = (body.get("benchmark") or {}).get("retrieval_terms")
                    sent_question_ok = qid in questions and str(body.get("question") or "").strip() == questions[qid].strip()
                except ValueError:
                    pass
        if sent_terms is None:
            bad(who, "no request file with the keywords found")
        else:
            if list(sent_terms) != terms:
                bad(who, "the keywords sent are not the recorded ones")
            if not sent_question_ok:
                bad(who, "the request's question is not the original trial question")
        print("%-34s status %-9s sources %2d  keywords %d (dropped words %s)  cost $%.4f  frozen_from %r  echo_ok %s  request question is the original %s" % (
            who, r.get("status"), n_src, len(terms), settings.get("retrieval_terms_dropped_words_n", "?"), cost, settings.get("condenser_frozen_from"),
            settings.get("retrieval_terms_echo_ok"), sent_question_ok))
    print("\n---- the run ----")
    manifest = run / "condenser" / "_frozen.json"
    if not manifest.is_file():
        bad("run", "no frozen manifest in the condenser folder")
    else:
        m = json.loads(manifest.read_text(encoding="utf-8"))
        print("condenser folder frozen from %r, %d source file hashes, filter sha256 %s, selection history steps %d" % (
            m.get("frozen_from"), len(m.get("source_files_sha256") or {}), str(m.get("filter_sha256"))[:12], len((m.get("selection_history") or {}).get("steps") or [])))
    for qid, q in questions.items():
        f = run / "condenser" / ("%s.json" % qid)
        if not f.is_file():
            bad("run", "no condenser file for %s" % qid)
        else:
            d = json.loads(f.read_text(encoding="utf-8"))
            if d.get("frozen") is not True or float(d.get("cost_usd") or 0.0) != 0.0 or d.get("prompt_sha256") is not None or d.get("attempts") != 0:
                bad("run", "the condenser file of %s is not a frozen, free one that claims no prompt hash" % qid)
    rj = {}
    try:
        rj = json.loads((run / "run.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        notes.append("no run.json to read (the run may have stopped before it was written)")
    block = rj.get("condenser") or {}
    if rj:
        if block.get("frozen") is not True or float(block.get("cost_usd") or 0.0) != 0.0 or block.get("prompt_sha256") is not None:
            bad("run.json", "the condenser block does not say frozen, cost 0 and no prompt hash claimed")
        else:
            print("run.json condenser block: frozen, cost 0, no current prompt hash claimed, selection history %s" % ("present" if block.get("selection_history") else "MISSING"))
            if not block.get("selection_history"):
                bad("run.json", "the selection history is missing from the condenser block")
    total = sum(float((r.get("cost_usd") or {}).get("total") or 0.0) for r in answers)
    mean = lambda xs: (sum(xs) / len(xs)) if xs else None      # noqa: E731
    print("\n---- cost ----")
    print("answers %d, total $%.4f%s" % (len(answers), total, "" if a.cap is None else " (cap $%.2f: %s)" % (a.cap, "within" if total <= a.cap else "OVER")))
    if a.cap is not None and total > a.cap:
        bad("cost", "the total is over the cap")
    for label, xs in (("answers WITH sources", costs_with), ("answers WITHOUT sources", costs_without)):
        print("mean cost per classic answer, %s: %s (n=%d)" % (label, "n/a" if not xs else "$%.4f" % mean(xs), len(xs)))
    for n in notes:
        print("note:", n)
    print("\nTRIAL RESULT: %d answer(s) checked, %d problem(s)" % (len(answers), len(problems)))
    for p in problems:
        print("  PROBLEM:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
