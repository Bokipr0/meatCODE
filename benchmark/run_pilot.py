# Last updated: 2026-12-19 22:52 UTC · Claude (Sonnet 5.5, advisory) · --repetitions N (D33: one complete round of all cells per repetition, each answer in a blank chat; the repetition is in every record and trace id) · earlier 22:34 UTC: the three MeatCODE Oracle cells can be run too (--cells oracle:classic-full,oracle:classic-partial,oracle:graph; --oracle-env; dry run uses a fake local Oracle) · earlier 2026-12-19: pilot runner for the Anthropic cells (dry-run by default; live needs --live --confirm-spend)
"""Run the Anthropic model cells on a few questions and write one AnswerRecord per answer.

    python3 -m benchmark.run_pilot                       # dry run: fake client, no network, no cost
    python3 -m benchmark.run_pilot --live --confirm-spend --questions data/benchmark/questions.jsonl \
        --system-file data/benchmark/persona.txt --max-answers 5
    python3 -m benchmark.run_pilot --cells oracle:classic-full,oracle:graph          # MeatCODE cells, dry run (fake Oracle)

A cell named `oracle:<kind>` (kind = classic-full | classic-partial | graph) is answered by the MeatCODE Oracle running on this
Mac (benchmark/tools/run_oracle_local.command writes benchmark/private/run.env with its address and token). A live run checks
the server first (version, health, graph) and writes the result to oracle_preflight.json.

Questions are read from a PRIVATE file outside git (one JSON object per line: {"id": "...", "text": "..."}).
Output goes to data/benchmark/runs/<run_id>/ (answers.jsonl, raw/). `data/` is git-ignored.
--repetitions N (default 1) runs N complete rounds: a round is every (question x cell) pair once, so round 2 starts only when
round 1 is done; every answer is its own request in a blank chat (D25). Within a round the order of pairs is shuffled with
the run id and the round number as seed so that vendor drift hits every cell alike. The repetition number is stored in every
record and is part of the trace id, so a re-run with the same run id skips exactly the answers already recorded as ok
(idempotent) and the repetitions of one question in one cell never collide.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .anthropic_adapter import ARM, VENDOR, AnthropicCell, AnthropicSearchAdapter, cost_usd, settings_for
from .fakes import FakeAnthropicClient, FakeOracleServer, sample_message
from .leak_check import check_record, load_deny
from .oracle_adapter import ARM as ORACLE_ARM, DEFAULT_ENV_FILE, KINDS as ORACLE_KINDS, VENDOR as ORACLE_VENDOR
from .oracle_adapter import OracleAdapter, OracleCell, OracleClient, OracleError, load_run_env
from .oracle_adapter import preflight as oracle_preflight
from .tracing import AnswerContext, build_tracer

REPO = Path(__file__).resolve().parent.parent
ALIASES = {"sonnet-5-5": "claude-sonnet-5-5", "opus-5-5": "claude-opus-5-5"}
# Assumed size of one web-search answer, from the 17 Dec cost model (an estimate to be replaced by pilot numbers).
ASSUMED = {"input_tokens": 25000, "output_low": 2000, "output_high": 8000, "searches": 5}
ASSUMED_ORACLE = {"input_tokens": 12000, "output_tokens": 6000}     # a MeatCODE answer: 6 papers' passages in, a long answer out


def parse_cells(spec: str, **kw: Any) -> list[Any]:
    """`sonnet-5-5:high` is a model cell (own web search); `oracle:graph` is a MeatCODE cell (the local Oracle)."""
    cells: list[Any] = []
    for item in spec.split(","):
        item = item.strip()
        if item.startswith("oracle:"):
            cells.append(OracleCell(kind=item[len("oracle:"):]))
            continue
        name, _, level = item.partition(":")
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


MAX_REPETITIONS = 10


def plan_run(questions: list[dict[str, str]], cells: list[Any], run_id: str,
             done: set[str], trace_of: Any, repetitions: int = 1) -> list[tuple[dict[str, str], Any, int]]:
    """(question, cell, repetition) triples: round 1 complete, then round 2, ...; `trace_of(cell, question_id, repetition)`."""
    if not 1 <= repetitions <= MAX_REPETITIONS:
        raise ValueError(f"repetitions must be 1 to {MAX_REPETITIONS}")
    plan: list[tuple[dict[str, str], Any, int]] = []
    for rep in range(1, repetitions + 1):
        pairs = [(q, c) for q in questions for c in cells]
        random.Random(f"{run_id}|rep{rep}").shuffle(pairs)
        plan += [(q, c, rep) for q, c in pairs if trace_of(c, q["id"], rep) not in done]
    return plan


def estimate(cell: Any) -> float:
    if isinstance(cell, OracleCell):
        return cost_usd(cell.model, ASSUMED_ORACLE, 0)["total"]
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
    ap.add_argument("--repetitions", type=int, default=1,
                    help=f"complete rounds of every question x cell (default 1, at most {MAX_REPETITIONS}); the first run of D33 uses 3")
    ap.add_argument("--tool-version", default="web_search_20260318")
    ap.add_argument("--direct-only", action="store_true", help="allowed_callers=['direct'] (no dynamic filtering)")
    ap.add_argument("--country", default="US")
    ap.add_argument("--max-uses", type=int, default=5)
    ap.add_argument("--no-langfuse", action="store_true")
    ap.add_argument("--text-policy", choices=["hashes", "full"], default=None)
    ap.add_argument("--deny-file", help="extra leak-check patterns, one per line")
    ap.add_argument("--oracle-env", default=str(DEFAULT_ENV_FILE),
                    help="run file of the local Oracle (address and token), written by tools/run_oracle_local.command")
    args = ap.parse_args(argv)

    if args.live and not args.confirm_spend:
        sys.stderr.write("Refusing to call the live API without --confirm-spend.\n")
        return 2
    if not 1 <= args.repetitions <= MAX_REPETITIONS:
        sys.stderr.write(f"--repetitions must be 1 to {MAX_REPETITIONS}.\n")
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

    stack = contextlib.ExitStack()
    model_cells = [c for c in cells if isinstance(c, AnthropicCell)]
    oracle_cells = [c for c in cells if isinstance(c, OracleCell)]
    client: Any = None
    if model_cells:
        if args.live:
            key = os.environ.get("ANTHROPIC_API_KEY")
            if not key:
                sys.stderr.write("ANTHROPIC_API_KEY is not set in the environment (use a dedicated benchmark key).\n")
                return 2
            import anthropic  # imported only for live runs
            client = anthropic.Anthropic(api_key=key, max_retries=0, timeout=900.0)
        else:
            client = FakeAnthropicClient(factory=sample_message)
    oracle_client: Optional[OracleClient] = None
    if oracle_cells:
        try:
            if args.live:
                env = load_run_env(Path(args.oracle_env))
                oracle_client = OracleClient(env["BENCHMARK_ORACLE_URL"], env["BENCHMARK_TOKEN"])
                summary = oracle_preflight(oracle_client, expect_model=oracle_cells[0].model,
                                           need_graph=any(c.kind == "graph" for c in oracle_cells))
                out_dir.mkdir(parents=True, exist_ok=True)
                (out_dir / "oracle_preflight.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
                print(f"Oracle preflight ok · commit {str(summary['commit'])[:12]} · answers {summary['answer_model']} · graph {summary['graph_source']}")
            else:
                fake = stack.enter_context(FakeOracleServer())
                oracle_client = OracleClient(fake.url, fake.token)
        except OracleError as exc:
            sys.stderr.write(f"STOPPED: {exc}\n")
            return 2

    adapters: dict[str, Any] = {}
    for c in cells:
        adapters[c.cell] = (OracleAdapter(oracle_client, c, out_dir / "raw") if isinstance(c, OracleCell)
                            else AnthropicSearchAdapter(client, c, out_dir / "raw"))
    trace_of = lambda c, qid, rep: adapters[c.cell].trace_id(args.run_id, qid, rep)  # noqa: E731
    plan = plan_run(questions, cells, args.run_id, tracer.done_trace_ids(), trace_of, args.repetitions)
    cap = args.max_answers if args.max_answers is not None else (2 if args.live else len(plan))
    plan = plan[:cap]
    est = sum(estimate(c) for _, c, _rep in plan)
    mode = "LIVE" if args.live else "DRY RUN (fake client)"
    full = len(questions) * len(cells) * args.repetitions
    print(f"{mode} · run {args.run_id} · {len(plan)} answers to run (a full run is {len(questions)} questions x {len(cells)} cells x "
          f"{args.repetitions} repetitions = {full}) · estimate about ${est:.2f} · out {out_dir}")

    deny = load_deny(args.deny_file)
    spent = 0.0
    for q, c, rep in plan:
        ad = adapters[c.cell]
        mine = isinstance(c, OracleCell)
        ctx = AnswerContext(run_id=args.run_id, cell=c.cell, arm=ORACLE_ARM if mine else ARM, vendor=ORACLE_VENDOR if mine else VENDOR,
                            model=c.model, level=c.level, question_id=q["id"], trace_id=ad.trace_id(args.run_id, q["id"], rep), repetition=rep,
                            settings=({"cell": c.kind, "level": c.level, "answer_model_requested": c.model} if mine else settings_for(c)),
                            question_text=q["text"], system_text=system_text or "")
        with tracer.answer(ctx) as handle:
            rec = ad.answer(run_id=args.run_id, question_id=q["id"], question_text=q["text"], system_text=system_text, repetition=rep)
            if not mine:                                    # the leak check asks whether a model's web search reached our own site
                rec.leak_flags = check_record(rec, deny)
            handle.finish(rec)
        spent += rec.cost_usd.get("total", 0.0)
        found = (f"sources {len(rec.sources)}" if mine else
                 f"searches {rec.search_count_logged}/{rec.search_count_billed if rec.search_count_billed is not None else '?'}")
        print(f"  {c.cell:<38} {q['id']:<12} r{rep} {rec.status:<9} {found} · "
              f"${rec.cost_usd.get('total', 0.0):.3f} · {rec.latency_s:.1f}s"
              f"{' · LEAK ' + str(len(rec.leak_flags)) if rec.leak_flags else ''}"
              f"{' · ' + '; '.join(rec.notes) if rec.notes else ''}"
              f"{' · ERRORS: ' + '; '.join(rec.errors) if rec.errors else ''}")
    tracer.close()
    stack.close()
    print(f"done · recorded cost ${spent:.2f} · {out_dir / 'answers.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
