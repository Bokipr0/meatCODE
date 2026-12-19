# Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5, advisory) · new: pilot runner for the Anthropic cells (dry-run by default; live needs --live --confirm-spend)
"""Run the Anthropic model cells on a few questions and write one AnswerRecord per answer.

    python3 -m benchmark.run_pilot                       # dry run: fake client, no network, no cost
    python3 -m benchmark.run_pilot --live --confirm-spend --questions data/benchmark/questions.jsonl \
        --system-file data/benchmark/persona.txt --max-answers 5

Questions are read from a PRIVATE file outside git (one JSON object per line: {"id": "...", "text": "..."}).
Output goes to data/benchmark/runs/<run_id>/ (answers.jsonl, raw/). `data/` is git-ignored.
Order of (question x cell) pairs is shuffled with the run id as seed so that vendor drift hits every cell alike;
a re-run with the same run id skips answers already recorded as ok (idempotent).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .anthropic_adapter import ARM, VENDOR, AnthropicCell, AnthropicSearchAdapter, cost_usd, settings_for
from .fakes import FakeAnthropicClient, sample_message
from .leak_check import check_record, load_deny
from .tracing import AnswerContext, build_tracer

REPO = Path(__file__).resolve().parent.parent
ALIASES = {"sonnet-5-5": "claude-sonnet-5-5", "opus-5-5": "claude-opus-5-5"}
# Assumed size of one web-search answer, from the 17 Dec cost model (an estimate to be replaced by pilot numbers).
ASSUMED = {"input_tokens": 25000, "output_low": 2000, "output_high": 8000, "searches": 5}


def parse_cells(spec: str, **kw: Any) -> list[AnthropicCell]:
    cells = []
    for item in spec.split(","):
        name, _, level = item.strip().partition(":")
        model = ALIASES.get(name, name)
        cells.append(AnthropicCell(model=model, level=level or "high", **kw))
    for c in cells:
        c.validate()
    return cells


def load_questions(path: Path) -> list[dict[str, str]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            d = json.loads(line)
            rows.append({"id": str(d["id"]), "text": str(d["text"])})
    return rows


def plan_run(questions: list[dict[str, str]], cells: list[AnthropicCell], run_id: str,
             done: set[str], trace_of: Any) -> list[tuple[dict[str, str], AnthropicCell]]:
    pairs = [(q, c) for q in questions for c in cells]
    random.Random(run_id).shuffle(pairs)
    return [(q, c) for q, c in pairs if trace_of(c, q["id"]) not in done]


def estimate(cell: AnthropicCell) -> float:
    usage = {"input_tokens": ASSUMED["input_tokens"],
             "output_tokens": ASSUMED["output_low"] if cell.level == "low" else ASSUMED["output_high"]}
    return cost_usd(cell.model, usage, ASSUMED["searches"])["total"]


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-id", default=datetime.now(timezone.utc).strftime("bm-pilot-%Y%m%d-%H%M"))
    ap.add_argument("--cells", default="sonnet-5-5:low,sonnet-5-5:high,opus-5-5:low,opus-5-5:high")
    ap.add_argument("--questions", help="private JSONL file of {id, text}")
    ap.add_argument("--system-file", help="persona prompt text file (private)")
    ap.add_argument("--out", help="output directory (default data/benchmark/runs/<run-id>)")
    ap.add_argument("--live", action="store_true", help="call the real API (costs money)")
    ap.add_argument("--confirm-spend", action="store_true", help="required together with --live")
    ap.add_argument("--max-answers", type=int, default=None, help="safety cap (live default: 2)")
    ap.add_argument("--tool-version", default="web_search_20260318")
    ap.add_argument("--direct-only", action="store_true", help="allowed_callers=['direct'] (no dynamic filtering)")
    ap.add_argument("--country", default="US")
    ap.add_argument("--max-uses", type=int, default=5)
    ap.add_argument("--no-langfuse", action="store_true")
    ap.add_argument("--text-policy", choices=["hashes", "full"], default=None)
    ap.add_argument("--deny-file", help="extra leak-check patterns, one per line")
    args = ap.parse_args(argv)

    if args.live and not args.confirm_spend:
        sys.stderr.write("Refusing to call the live API without --confirm-spend.\n")
        return 2
    kw: dict[str, Any] = {"tool_version": args.tool_version, "max_uses": args.max_uses, "country": args.country}
    if args.direct_only:
        kw["allowed_callers"] = ("direct",)
    cells = parse_cells(args.cells, **kw)

    if args.questions:
        questions = load_questions(Path(args.questions))
    elif args.live:
        sys.stderr.write("--live needs --questions (a private JSONL file).\n")
        return 2
    else:
        questions = [{"id": "sample-q1", "text": "Synthetic sample question 1."},
                     {"id": "sample-q2", "text": "Synthetic sample question 2."}]
    system_text = Path(args.system_file).read_text(encoding="utf-8") if args.system_file else None

    out_dir = Path(args.out) if args.out else REPO / "data" / "benchmark" / "runs" / args.run_id
    tracer = build_tracer(out_dir, use_langfuse=not args.no_langfuse and args.live, text_policy=args.text_policy)

    if args.live:
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            sys.stderr.write("ANTHROPIC_API_KEY is not set in the environment (use a dedicated benchmark key).\n")
            return 2
        import anthropic  # imported only for live runs
        client: Any = anthropic.Anthropic(api_key=key, max_retries=0, timeout=900.0)
    else:
        client = FakeAnthropicClient(factory=sample_message)

    adapters = {c.cell: AnthropicSearchAdapter(client, c, out_dir / "raw") for c in cells}
    trace_of = lambda c, qid: adapters[c.cell].trace_id(args.run_id, qid)  # noqa: E731
    plan = plan_run(questions, cells, args.run_id, tracer.done_trace_ids(), trace_of)
    cap = args.max_answers if args.max_answers is not None else (2 if args.live else len(plan))
    plan = plan[:cap]
    est = sum(estimate(c) for _, c in plan)
    mode = "LIVE" if args.live else "DRY RUN (fake client)"
    print(f"{mode} · run {args.run_id} · {len(plan)} answers · estimate about ${est:.2f} · out {out_dir}")

    deny = load_deny(args.deny_file)
    spent = 0.0
    for q, c in plan:
        ad = adapters[c.cell]
        ctx = AnswerContext(run_id=args.run_id, cell=c.cell, arm=ARM, vendor=VENDOR, model=c.model, level=c.level,
                            question_id=q["id"], trace_id=ad.trace_id(args.run_id, q["id"]),
                            settings=settings_for(c),
                            question_text=q["text"], system_text=system_text or "")
        with tracer.answer(ctx) as handle:
            rec = ad.answer(run_id=args.run_id, question_id=q["id"], question_text=q["text"], system_text=system_text)
            rec.leak_flags = check_record(rec, deny)
            handle.finish(rec)
        spent += rec.cost_usd.get("total", 0.0)
        print(f"  {c.cell:<38} {q['id']:<12} {rec.status:<9} searches {rec.search_count_logged}/"
              f"{rec.search_count_billed if rec.search_count_billed is not None else '?'} · "
              f"${rec.cost_usd.get('total', 0.0):.3f} · {rec.latency_s:.1f}s"
              f"{' · LEAK ' + str(len(rec.leak_flags)) if rec.leak_flags else ''}"
              f"{' · ' + '; '.join(rec.notes) if rec.notes else ''}")
    tracer.close()
    print(f"done · recorded cost ${spent:.2f} · {out_dir / 'answers.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
