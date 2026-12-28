# Last updated: 2026-12-28 11:53 UTC · Claude (Opus 5.6) for Lior · D113: run 1 has 5 questions (195 answers) · earlier 2026-12-22 23:36 UTC · Claude (Fable 5.2) for Lior · the live graph cells read the optional private lookup file of unlisted graph documents · earlier 2026-12-21 23:36 UTC · Claude (Sonnet 5.5, advisory 2) · D94: local:graph-improved (parse_cells, RUN1_CELLS = 13 cells, estimate, build_graph_adapter with the card table) · earlier 2026-12-21 22:25 UTC · Claude (Sonnet 5.5, advisory) · D87: the local graph cell (spec local:graph-curated, estimate, env names, adapter factory build_graph_adapter, condenser, MeatCODE-cell printing) · earlier 2026-12-21 14:48 UTC · Claude (Sonnet 5.5, advisory) · D73: a run folder with frozen keywords builds a client-less condenser (no key, no model call) · earlier 2026-12-21 13:52 UTC · Claude (Sonnet 5.5, advisory 2) · D68 run.json carries the condenser block (summary with the keywords) at the end of the answers stage · earlier 2026-12-21 13:44 UTC · Claude (Sonnet 5.5, advisory) · D69: build_condenser, one cached condenser per run for the classic cells · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · D60 RUN1_CELLS and NOT_IN_RUN_1; one stripped prompt hash for every vendor (system_prompt_sha256 in run.json too) · earlier 2026-12-21 09:23 UTC · Claude (Sonnet 5.5, advisory) · D62: load_questions keeps class and types; the sheet gets the question types and order · earlier 2026-12-21 08:35 UTC · Claude (Sonnet 5.5, advisory 2) · D59: seal after each answer, prompt and file hashes in run.json · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: asks recorded, cut-off answers re-asked once · earlier 2026-12-20 22:41 UTC · Claude (Sonnet 5.5, advisory) · D56: older search tool is the default · earlier 2026-12-20 15:11 UTC · Claude (Sonnet 5.5, advisory 2) · --sheet auto|on|off: delivered answers go to the live sheet through a non-blocking queue (D46) · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · answer lanes: --lanes, --split-oracle, --max-cost, --breaker, --retry-cooldown; one writer; run record and lane events (D44) · earlier 2026-12-19 23:12 UTC · Claude (Sonnet 5.5, advisory) · the OpenAI and Google cells (gpt-6.2-sol:<level>, gemini-4-carbon:<level>, gemini-4-hydrogen:<level>) and --check-env (names of missing environment variables, never values) · earlier: 2026-12-19 22:52 UTC · Claude (Sonnet 5.5, advisory) · --repetitions N (D33: one complete round of all cells per repetition, each answer in a blank chat; the repetition is in every record and trace id) · earlier 22:34 UTC: the three MeatCODE Oracle cells can be run too (--cells oracle:classic-full,oracle:classic-partial,oracle:graph; --oracle-env; dry run uses a fake local Oracle) · earlier 2026-12-19: pilot runner for the Anthropic cells (dry-run by default; live needs --live --confirm-spend)
"""Run the Anthropic model cells on a few questions and write one AnswerRecord per answer.

    python3 -m benchmark.run_pilot                       # dry run: fake client, no network, no cost
    python3 -m benchmark.run_pilot --live --confirm-spend --questions data/benchmark/questions.jsonl \
        --system-file data/benchmark/persona.txt --max-answers 5
    python3 -m benchmark.run_pilot --cells oracle:classic-full,oracle:graph          # MeatCODE cells, dry run (fake Oracle)

A cell named `gpt-6.2-sol:<low|high>` runs on OpenAI (Responses API, web_search), `gemini-4-carbon:<level>` and `gemini-4-hydrogen:<level>` on Google
(Interactions API, google_search); live runs read BENCHMARK_OPENAI_API_KEY (or OPENAI_API_KEY) and BENCHMARK_GEMINI_API_KEY (or GEMINI_API_KEY),
and `--check-env` lists the names that are missing without printing any value.
A cell named `oracle:<kind>` (kind = classic-full | classic-partial | graph) is answered by the MeatCODE Oracle running on this
Mac (benchmark/tools/run_oracle_local.command writes benchmark/private/run.env with its address and token). A live run checks
the server first (version, health, graph) and writes the result to oracle_preflight.json.

Questions are read from a PRIVATE file outside git (one JSON object per line: {"id": "...", "text": "..."}).
Output goes to data/benchmark/runs/<run_id>/ (answers.jsonl, raw/). `data/` is git-ignored.
--lanes (D44): `1` (default here) asks one answer after another in the plan's order; `auto` runs one sequential LANE per provider and model at the same
time (Sonnet, Opus, OpenAI, each Gemini model, and ONE lane for all three MeatCODE cells), `N` the same with at most N lanes at once. See benchmark/lanes.py.
Every answer is written by one writer to answers.jsonl (benchmark/answer_store.py); lanes.jsonl and run.json say which lane ran what and when.
--repetitions N (default 1) runs N complete rounds: a round is every (question x cell) pair once, so round 2 starts only when
round 1 is done; every answer is its own request in a blank chat (D25). Within a round the order of pairs is shuffled with
the run id and the round number as seed so that vendor drift hits every cell alike. The repetition number is stored in every
record and is part of the trace id, so a re-run with the same run id skips exactly the answers already recorded as ok
(idempotent) and the repetitions of one question in one cell never collide.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from . import answer_store, deepinfra_adapter, google_adapter, graph_local, judge as judge_mod, lanes as lanes_mod, openai_adapter, sheet_sync
from .answer_record import seal, sha256_text
from .anthropic_adapter import ARM, VENDOR, AnthropicCell, AnthropicSearchAdapter, cost_usd, settings_for
from .condenser import Condenser, CondenserError, frozen_manifest
from .fakes import (FakeAnthropicClient, FakeCondenserClient, FakeDeepInfraAnswerServer, FakeGoogleServer, FakeOpenAIServer, FakeOracleServer,
                    fake_card_book, fake_graph_parts, fake_labeller, sample_message)
from . import graph_improved
from .graph_improved import ImprovedGraphAdapter, ImprovedGraphCell
from .graph_local import GraphLocalAdapter, GraphLocalCell, GraphRetriever, PaperResolver
from .deepinfra_adapter import DeepInfraAdapter, DeepInfraCell
from .google_adapter import GoogleAdapter, GoogleCell
from .openai_adapter import OpenAIAdapter, OpenAICell
from .vendor_http import VendorError
from .leak_check import check_record, load_deny
from .redact import redact
from .oracle_adapter import ARM as ORACLE_ARM, DEFAULT_ENV_FILE, KINDS as ORACLE_KINDS, VENDOR as ORACLE_VENDOR
from .oracle_adapter import OracleAdapter, OracleCell, OracleClient, OracleError, load_run_env
from .oracle_adapter import preflight as oracle_preflight
from .tracing import AnswerContext, build_tracer

_SHEET_SLEEP = time.sleep          # the live sheet's wait between tries; the tests replace it with a no-op


def _sheet_interval() -> float:
    """Seconds between two sends to the live sheet (default 5: well inside Google's 60 writes a minute). BENCHMARK_SHEET_INTERVAL changes it."""
    try:
        return max(0.05, float(os.environ.get("BENCHMARK_SHEET_INTERVAL", "5")))
    except ValueError:
        return 5.0

REPO = Path(__file__).resolve().parent.parent
ALIASES = {"sonnet-5-5": "claude-sonnet-5-5", "opus-5-5": "claude-opus-5-5"}
# Assumed size of one web-search answer, from the 17 Dec cost model (an estimate to be replaced by pilot numbers).
ASSUMED = {"input_tokens": 25000, "output_low": 2000, "output_high": 8000, "searches": 5}
ASSUMED_GOOGLE = {"input_tokens": 6000, "output_tokens": 1200, "thought_low": 800, "thought_high": 5000, "queries": 5}   # grounding results are not billed as input
ASSUMED_ORACLE = {"input_tokens": 12000, "output_tokens": 6000}     # a MeatCODE answer: 6 papers' passages in, a long answer out
ASSUMED_DEEPINFRA = {"input_tokens": 1500, "output_tokens": 5000}   # D82 calibration cell: no search, so a short prompt in; reasoning plus answer out (reasoning tokens are inside the output)


def parse_cells(spec: str, **kw: Any) -> list[Any]:
    """`sonnet-5-5:high` is a model cell (own web search); `oracle:graph` is a MeatCODE cell (the local Oracle); `deepseek-v4.1-flash-1214:high` is the
    CALIBRATION cell (D82: no search, no tools, shown beside the 12 cells and never ranked); `local:graph-curated[:level]` is the benchmark-only local graph cell (D87); `local:graph-improved[:level]` is the improved local graph cell, the 13th cell of run 1 (D94)."""
    cells: list[Any] = []
    for item in spec.split(","):
        item = item.strip()
        if item.startswith("oracle:"):
            cells.append(OracleCell(kind=item[len("oracle:"):]))
            continue
        if item.startswith("local:"):                      # D87: a MeatCODE cell that runs here, not on the Oracle server
            name, _, level = item[len("local:"):].partition(":")
            if name == graph_improved.VARIANT:                      # D94: the improved local graph cell, the 13th cell of run 1
                cells.append(ImprovedGraphCell(level=level or "high"))
                continue
            if name != graph_local.VARIANT:
                raise ValueError(f"unknown local cell {name!r}; known: {graph_local.VARIANT}, {graph_improved.VARIANT}")
            cells.append(GraphLocalCell(level=level or "high"))      # an unknown effort level stops at the validate() below, not at the first answer
            continue
        name, _, level = item.partition(":")
        if name.startswith("gpt-"):                      # D23: the same cap of searches and the same country as the Anthropic cells
            cells.append(OpenAICell(model=name, level=level or "high", max_tool_calls=kw.get("max_uses", 5), country=kw.get("country", "US")))
        elif name.startswith("gemini-"):
            cells.append(GoogleCell(model=name, level=level or "high"))
        elif name.startswith("deepseek-"):
            cells.append(DeepInfraCell(model=name, level=level or "high"))
        else:
            cells.append(AnthropicCell(model=ALIASES.get(name, name), level=level or "high", **kw))
    for c in cells:
        c.validate()
    return cells


def load_questions(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            d = json.loads(line)
            row: dict[str, Any] = {"id": str(d["id"]), "text": str(d["text"])}
            if d.get("class"):                                  # D62: kept (they were dropped here), so the Langfuse question class and the sheet's question type are filled
                row["class"] = str(d["class"])
            if d.get("types"):
                row["types"] = d["types"]
            rows.append(row)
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


# D60 (Lior, 21 Dec): run 1 was 12 cells, 180 answers; D90 made it 7 questions and D94 added the improved local graph cell as the 13th (13 cells x 7 questions x 3 repetitions = 273 answers); D113 (28 Dec) made it 5 questions again (195 answers). Gemini Carbon high is CUT from it (28% of the model-answer cost, and Google has no search cap, D23). The cell stays
# defined and runnable (`--cells ...,gemini-4-carbon:high`); only the run 1 list leaves it out.
RUN1_CELLS = ("sonnet-5-5:low,sonnet-5-5:high,opus-5-5:low,opus-5-5:high,gpt-6.2-sol:low,gpt-6.2-sol:high,"
              "gemini-4-carbon:low,gemini-4-hydrogen:low,gemini-4-hydrogen:high,"
              "oracle:classic-full,oracle:classic-partial,oracle:graph,local:graph-improved:high")
NOT_IN_RUN_1 = {"models:google:gemini-4-carbon:high": "Gemini Carbon high not run in run 1 (D60)"}


def not_in_run_1(cell_ids: Any) -> list[str]:
    """The D60 wording for the cells cut from run 1, said only when `cell_ids` ARE the run 1 cells (a smoke test, a one-cell trial or a run that adds the cut
    cell back is not told it is missing something)."""
    ids = {str(c) for c in cell_ids}
    return list(NOT_IN_RUN_1.values()) if ids == {c.cell for c in parse_cells(RUN1_CELLS)} else []


def file_sha256(path: Optional[str]) -> Optional[str]:
    """sha256 of a file's bytes, or None when there is no such file (a dry run with the built-in sample questions has no file)."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest() if path else None
    except OSError:
        return None


def estimate(cell: Any) -> float:
    if isinstance(cell, OracleCell):
        return cost_usd(cell.model, ASSUMED_ORACLE, 0)["total"]
    if isinstance(cell, ImprovedGraphCell):                  # D94: the plain cell's figure plus the longer evidence block and the label call
        return graph_improved.ESTIMATE_USD
    if isinstance(cell, GraphLocalCell):                     # D87: from the harness comparison (about 24k tokens in, 3k out)
        return graph_local.ESTIMATE_USD
    low = cell.level == "low"
    if isinstance(cell, DeepInfraCell):
        return deepinfra_adapter.cost_usd(cell.api_model, {"input_tokens": ASSUMED_DEEPINFRA["input_tokens"],
                                                           "output_tokens": ASSUMED_DEEPINFRA["output_tokens"]})["total"]
    if isinstance(cell, GoogleCell):
        usage = {"input_tokens": ASSUMED_GOOGLE["input_tokens"], "output_tokens": ASSUMED_GOOGLE["output_tokens"],
                 "thought_tokens": ASSUMED_GOOGLE["thought_low"] if low else ASSUMED_GOOGLE["thought_high"]}
        return google_adapter.cost_usd(cell.model, usage, ASSUMED_GOOGLE["queries"])["total"]
    usage = {"input_tokens": ASSUMED["input_tokens"], "output_tokens": ASSUMED["output_low"] if low else ASSUMED["output_high"]}
    if isinstance(cell, OpenAICell):
        return openai_adapter.cost_usd(cell.model, usage, ASSUMED["searches"])["total"]
    return cost_usd(cell.model, usage, ASSUMED["searches"])["total"]


def arm_vendor(cell: Any) -> tuple[str, str]:
    if isinstance(cell, OracleCell):
        return ORACLE_ARM, ORACLE_VENDOR
    if isinstance(cell, GraphLocalCell):
        return graph_local.ARM, graph_local.VENDOR
    if isinstance(cell, OpenAICell):
        return openai_adapter.ARM, openai_adapter.VENDOR
    if isinstance(cell, GoogleCell):
        return google_adapter.ARM, google_adapter.VENDOR
    if isinstance(cell, DeepInfraCell):
        return deepinfra_adapter.ARM, deepinfra_adapter.VENDOR
    return ARM, VENDOR


def settings_of(cell: Any) -> dict[str, Any]:
    if isinstance(cell, (OracleCell, GraphLocalCell)):
        return {"cell": cell.kind, "level": cell.level, "answer_model_requested": cell.model}
    if isinstance(cell, OpenAICell):
        return openai_adapter.settings_for(cell)
    if isinstance(cell, GoogleCell):
        return google_adapter.settings_for(cell)
    if isinstance(cell, DeepInfraCell):
        return deepinfra_adapter.settings_for(cell)
    return settings_for(cell)


def env_report(cells: list[Any], *, langfuse: bool, judge: bool, oracle_env: Path,
               environ: Optional[dict[str, str]] = None) -> list[tuple[str, bool]]:
    """(name, is_set) for every environment variable a live run with these cells needs, in the order of the D35 list. NAMES ONLY:
    no value is read into the result. An alternative name (`A or B`) counts as set if either is."""
    env = os.environ if environ is None else environ
    out: list[tuple[str, bool]] = []

    def either(*names: str) -> None:
        out.append((" or ".join(names), any(bool(env.get(n)) for n in names)))
    if any(isinstance(c, (AnthropicCell, GraphLocalCell)) for c in cells):      # D87: the graph cell answers with an Anthropic model
        either("ANTHROPIC_API_KEY")
    if any(isinstance(c, OpenAICell) for c in cells):
        either(*openai_adapter.ENV_KEYS)
    if any(isinstance(c, GoogleCell) for c in cells):
        either(*google_adapter.ENV_KEYS)
    if any(isinstance(c, (DeepInfraCell, GraphLocalCell)) for c in cells) and not judge:      # the judge's key is the same one (D82; the graph cell's embeddings and reranker, D87): one entry, not two
        either(*deepinfra_adapter.ENV_KEYS)
    if any(isinstance(c, GraphLocalCell) for c in cells):                      # D87: two read-only database addresses, names only
        either(graph_local.ENV_GRAPH_DSN)
        either(graph_local.ENV_SOURCES_DSN)
    if any(isinstance(c, OracleCell) for c in cells):
        try:
            run_env = load_run_env(oracle_env)
        except OracleError:
            run_env = {}
        for name in ("BENCHMARK_TOKEN", "BENCHMARK_ORACLE_URL"):
            out.append((name + " (in the Oracle run file)", bool(run_env.get(name))))
    if judge:
        either(*judge_mod.ENV_KEYS)
    if langfuse:
        for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL"):
            either(name)
    return out


def parse_lanes(value: Any) -> tuple[bool, Optional[int]]:
    """--lanes -> (serial, max_parallel). `1`: one answer after another in the plan's order (the old behaviour). `auto` or `0`: one lane per
    provider and model, all at once. `N` (2 or more): the lanes, at most N at a time."""
    v = str(value).strip().lower()
    if v in ("auto", "0", ""):
        return False, None
    n = int(v)
    if n < 1:
        raise ValueError("--lanes takes auto, 1 or a number of lanes")
    return (n == 1), (None if n == 1 else n)


def build_vendor_clients(cells: list[Any], live: bool, stack: contextlib.ExitStack) -> tuple[Any, dict[str, Any]]:
    """-> (the Anthropic client or None, {"openai": client, "google": client, "deepinfra": client}) for the cells given: the real ones for a live run (keys read from the
    environment, never printed), the loopback fakes for a dry run. Raises VendorError with the missing name. Used by the answers stage and by connect.py."""
    client: Any = None
    if any(isinstance(c, (AnthropicCell, GraphLocalCell)) for c in cells):          # D87: the graph cell answers with an Anthropic model
        if live:
            key = os.environ.get("ANTHROPIC_API_KEY")
            if not key:
                raise VendorError("ANTHROPIC_API_KEY is not set in the environment (use a dedicated benchmark key).")
            import anthropic  # imported only for live runs
            client = anthropic.Anthropic(api_key=key, max_retries=0, timeout=900.0)
        else:
            client = FakeAnthropicClient(factory=sample_message)
    http_clients: dict[str, Any] = {}
    for kind, adapter_mod, fake_cls, cls in (("openai", openai_adapter, FakeOpenAIServer, OpenAICell),
                                              ("google", google_adapter, FakeGoogleServer, GoogleCell),
                                              ("deepinfra", deepinfra_adapter, FakeDeepInfraAnswerServer, DeepInfraCell)):
        if not any(isinstance(c, cls) for c in cells):
            continue
        if live:
            http_clients[kind] = adapter_mod.make_client(adapter_mod.api_key_from_env())
        else:
            fake = stack.enter_context(fake_cls())
            http_clients[kind] = adapter_mod.make_client(fake.key, fake.url)
    return client, http_clients


def _read_only_connection(dsn: str, what: str) -> Any:
    """A psycopg2 connection that cannot write (read-only session, autocommit). A failure says WHAT could not be reached, never the address."""
    try:
        import psycopg2
        conn = psycopg2.connect(dsn, connect_timeout=30)
        conn.set_session(readonly=True, autocommit=True)
        return conn
    except ImportError:
        raise VendorError("psycopg2 is not installed for this python: the graph cell reads the %s with it." % what) from None
    except Exception as exc:
        raise VendorError("Could not open the %s (%s): check %s." % (what, type(exc).__name__, graph_local.ENV_GRAPH_DSN if what.startswith("graph") else graph_local.ENV_SOURCES_DSN)) from None


def build_graph_adapter(cell: GraphLocalCell, *, live: bool, client: Any, condenser: Any, raw: Path, environ: Optional[dict[str, str]] = None,
                        connect: Optional[Any] = None, tools: Optional[Any] = None) -> GraphLocalAdapter:
    """D87: the adapter of the local graph cell. Live: the curated store and the sources table through read-only connections (addresses from the environment of the run,
    never printed), the embeddings and the reranker over DeepInfra with the judge's key. Dry: the fakes of fakes.py, so a dry run touches no database and no network.
    `connect` and `tools` (tests): replace the real connection function and tools. Raises VendorError with a NAME (never a value) when something is missing."""
    improved = isinstance(cell, ImprovedGraphCell)                 # D94: the same retrieval, a different answer step and the card table
    if not live:
        store, fake_tools, resolver = fake_graph_parts()
        if improved:
            return ImprovedGraphAdapter(GraphRetriever(store, fake_tools), resolver, client, cell, raw, book=fake_card_book(), labeller=fake_labeller, condenser=condenser)
        return GraphLocalAdapter(GraphRetriever(store, fake_tools), resolver, client, cell, raw, condenser=condenser)
    env = os.environ if environ is None else environ
    for name in (graph_local.ENV_GRAPH_DSN, graph_local.ENV_SOURCES_DSN):
        if not (env.get(name) or "").strip():
            raise VendorError(f"{name} is not set in the environment (the graph cell reads that database read-only).")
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
    try:
        unlisted = graph_local.load_unlisted(env)                      # 22 Dec: names for graph documents with no corpus row; no file, no change
    except graph_local.GraphError as exc:
        raise VendorError(str(exc)) from None
    retriever, resolver = GraphRetriever(store, real_tools), PaperResolver(by_hash, by_id, store.title_of, unlisted=unlisted)
    if improved:
        try:
            book = graph_improved.load_book(env)                       # a missing or unreadable card table stops the run before any answer
        except graph_local.GraphError as exc:
            raise VendorError(str(exc)) from None
        return ImprovedGraphAdapter(retriever, resolver, client, cell, raw, book=book, condenser=condenser)
    return GraphLocalAdapter(retriever, resolver, client, cell, raw, condenser=condenser)


def build_condenser(cells: list[Any], out_dir: Path, live: bool, anthropic_client: Any = None) -> Optional[Condenser]:
    """D68: the keyword condenser for the two classic MeatCODE cells (None when the run has neither). One cached call per question, kept in `<run>/condenser/`.
    Live: the run's Anthropic client when there is one, else a client built from ANTHROPIC_API_KEY (VendorError with the name when it is missing); dry: a loopback fake."""
    if not any((isinstance(c, OracleCell) and c.kind in ("classic-full", "classic-partial")) or isinstance(c, GraphLocalCell) for c in cells):          # D87: the graph cell searches with the same terms
        return None
    try:
        frozen = frozen_manifest(out_dir) is not None             # D73: keywords frozen into this run folder: no model call, no key
    except CondenserError as exc:                                  # an unreadable manifest, or one made with another filter version: stop, never fall back to a model call
        raise VendorError(str(exc)) from None
    if frozen:
        return Condenser(None, out_dir)
    if not live:
        return Condenser(FakeCondenserClient(), out_dir)
    if anthropic_client is None:
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise VendorError("ANTHROPIC_API_KEY is not set: the keyword condenser of the classic MeatCODE cells needs it (use the dedicated benchmark key).")
        import anthropic  # imported only for live runs
        anthropic_client = anthropic.Anthropic(api_key=key, max_retries=0, timeout=300.0)
    return Condenser(anthropic_client, out_dir)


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
    ap.add_argument("--tool-version", default="web_search_20250305", help="D56: the older tool by default; web_search_20260318 (dynamic filtering) sends no structured citations")
    ap.add_argument("--direct-only", action="store_true", help="allowed_callers=['direct'] (no dynamic filtering; only with --tool-version web_search_20260318)")
    ap.add_argument("--country", default="US")
    ap.add_argument("--max-uses", type=int, default=5)
    ap.add_argument("--no-langfuse", action="store_true")
    ap.add_argument("--text-policy", choices=["hashes", "full"], default=None)
    ap.add_argument("--deny-file", help="extra leak-check patterns, one per line")
    ap.add_argument("--check-env", action="store_true",
                    help="list the environment variable NAMES this run needs (cells, the judge, Langfuse) and which are missing; no value is printed")
    ap.add_argument("--oracle-env", default=str(DEFAULT_ENV_FILE),
                    help="run file of the local Oracle (address and token), written by tools/run_oracle_local.command")
    ap.add_argument("--lanes", default="1", help="1 = one answer after another (default); auto = one lane per provider and model, all at once; "
                    "N = the lanes, at most N at a time (D44)")
    ap.add_argument("--split-oracle", action="store_true", help="with lanes: the graph cell on a lane of its own beside the two classic cells (default: all "
                    "three MeatCODE cells on ONE lane); only if the smoke test shows that one Oracle lane is too slow")
    ap.add_argument("--max-cost", type=float, default=None, help="USD spend cap of the answers: no lane starts a new answer once it is reached "
                    "(answers in flight finish, at most one per lane)")
    ap.add_argument("--breaker", type=int, default=lanes_mod.DEFAULT_BREAKER, help="a lane stops after this many failed answers in a row")
    ap.add_argument("--retry-cooldown", type=float, default=lanes_mod.DEFAULT_COOLDOWN_S,
                    help="seconds a vendor lane waits before it asks its failed answers once more (never on the Oracle lane)")
    ap.add_argument("--sheet", choices=("auto", "on", "off"), default="auto",
                    help="the live Google Sheet (D46, benchmark/sheet_sync.py): auto = on for a live run when BENCHMARK_SHEET_ID is set (a dry run never "
                    "writes to the real sheet); on = also for a dry run, and stop before the first answer if it cannot start; off = never")
    args = ap.parse_args(argv)
    try:
        serial, max_parallel = parse_lanes(args.lanes)
    except ValueError:
        sys.stderr.write("--lanes takes auto, 1 or a number of lanes (2 or more).\n")
        return 2
    if args.max_cost is not None and args.max_cost <= 0:
        sys.stderr.write("--max-cost must be above zero.\n")
        return 2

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

    if args.check_env or args.live:
        report = env_report(cells, langfuse=not args.no_langfuse and (args.live or args.check_env), judge=args.check_env,
                            oracle_env=Path(args.oracle_env))
        missing = [n for n, ok in report if not ok]
        if args.check_env:
            for name, ok in report:
                print(f"  {'set    ' if ok else 'MISSING'}  {name}")
            print("environment complete" if not missing else f"{len(missing)} name(s) missing: set them before a live run")
            return 0 if not missing else 2
        if missing:
            hint = ""
            if any("Oracle run file" in n for n in missing):
                hint += " The Oracle run file is written by benchmark/tools/run_oracle_local.command (start it first)."
            if any(n.startswith("LANGFUSE") for n in missing):
                hint += " Pass --no-langfuse to run without Langfuse."
            sys.stderr.write("STOPPED: these environment names are not set: " + "; ".join(missing) + "." + hint + "\n")
            return 2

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
    oracle_cells = [c for c in cells if isinstance(c, OracleCell)]
    try:
        client, http_clients = build_vendor_clients(cells, args.live, stack)
    except VendorError as exc:
        sys.stderr.write(f"STOPPED: {exc}\n")
        return 2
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

    try:
        condenser = build_condenser(cells, out_dir, args.live, client)          # D68: shared by both classic cells, cached per question in the run folder
    except VendorError as exc:
        sys.stderr.write(f"STOPPED: {exc}\n")
        return 2
    adapters: dict[str, Any] = {}
    try:
        for c in cells:
            if isinstance(c, GraphLocalCell):                                     # D87: built here, so a missing name or an unreachable database stops the run before any answer
                adapters[c.cell] = build_graph_adapter(c, live=args.live, client=client, condenser=condenser, raw=out_dir / "raw")
    except VendorError as exc:
        sys.stderr.write(f"STOPPED: {exc}\n")
        return 2
    for c in cells:
        raw = out_dir / "raw"
        if c.cell in adapters:
            continue
        adapters[c.cell] = (OracleAdapter(oracle_client, c, raw, condenser=condenser) if isinstance(c, OracleCell)
                            else OpenAIAdapter(http_clients["openai"], c, raw) if isinstance(c, OpenAICell)
                            else GoogleAdapter(http_clients["google"], c, raw) if isinstance(c, GoogleCell)
                            else DeepInfraAdapter(http_clients["deepinfra"], c, raw) if isinstance(c, DeepInfraCell)
                            else AnthropicSearchAdapter(client, c, raw))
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
    sheet: Optional[sheet_sync.SheetPusher] = None          # set just before the lanes start (deliver reads it)
    store: answer_store.AnswerStore = tracer.sink.store
    lane_plan = lanes_mod.split(plan, serial=serial, split_oracle=args.split_oracle)
    budget = lanes_mod.Budget(args.max_cost)
    store.update_run_record(run_id=args.run_id, mode="live" if args.live else "dry", session={
        "started_at": answer_store.now_iso(), "answers_planned": len(plan), "concurrency": "one after another" if serial else "lanes",
        "system_prompt_sha256": sha256_text(system_text.strip()) if system_text and system_text.strip() else None,    # D59: the shared prompt stripped: the same hash as every answer's `prompt_sha256`
        "system_prompt_file_sha256": file_sha256(args.system_file), "questions_file_sha256": file_sha256(args.questions),
        "oracle_lanes": "not used" if serial else ("graph apart from the classic cells" if args.split_oracle else "one lane for all three MeatCODE cells"),
        "lanes": {lane: len(tasks) for lane, tasks in lane_plan.items()}, "max_parallel_lanes": max_parallel, "spend_cap_usd": args.max_cost,
        "note": "" if serial else "latencies were measured with the lanes running at the same time"})
    if plan:
        print("  %s: %s" % ("one lane, one answer after another" if serial else "lanes at the same time" + (f" (at most {max_parallel})" if max_parallel else ""),
                            " · ".join(f"{lane} {len(tasks)}" for lane, tasks in lane_plan.items())))

    ask_log = store.ask_log()                                # D56: how often each answer was asked before this session (a cut-off answer is asked once more, no more)

    def execute(task: lanes_mod.Task) -> Any:                 # runs on a lane thread: only the adapter call, nothing is written here
        q, c, rep = task
        rec = adapters[c.cell].answer(run_id=args.run_id, question_id=q["id"], question_text=q["text"], system_text=system_text, repetition=rep)
        rec.asks = ask_log.record(rec.trace_id, rec.status)   # the number of asks is recorded in the answer line itself
        return seal(rec, question_text=q["text"], system_text=system_text)    # D59: hashes of what was sent, tool version, citation and source counts

    def cut_off_again(rec: Any) -> bool:                      # D56: asked once more at the same cap; after that it counts as the answer
        return getattr(rec, "status", None) == "truncated" and ask_log.may_re_ask(rec.trace_id)

    def deliver(out: lanes_mod.Outcome) -> None:              # runs on this thread only: the one writer of answers.jsonl, lanes.jsonl and the screen
        q, c, rep = out.task
        rec, mine = out.record, isinstance(c, (OracleCell, GraphLocalCell))              # D87: both are MeatCODE cells: no web search, no leak check, sources not searches
        again = " · second try after a cool-down" if out.pass_no > 1 else ""
        if rec is None:
            store.append_lane_event({"lane": out.lane, "cell_id": c.cell, "question_id": q["id"], "repetition": rep, "pass": out.pass_no,
                                     "started_at": out.started_at, "wall_s": out.wall_s, "status": "not run", "error": out.error})
            if sheet:
                sheet.add_failure(out.lane, out.wall_s, out.pass_no)
            print(f"  {c.cell:<38} {q['id']:<12} r{rep} NOT RUN · {out.error}{again}")
            return
        arm, vendor = arm_vendor(c)
        ctx = AnswerContext(run_id=args.run_id, cell=c.cell, arm=arm, vendor=vendor,
                            model=c.model, level=c.level, question_id=q["id"], trace_id=rec.trace_id, repetition=rep,
                            settings=settings_of(c),
                            question_text=q["text"], system_text=system_text or "", question_class=str(q.get("class") or ""))
        with tracer.answer(ctx) as handle:
            if not mine:                                    # the leak check asks whether a model's web search reached our own site
                rec.leak_flags = check_record(rec, deny)
            handle.finish(rec)
        store.append_lane_event({"trace_id": rec.trace_id, "lane": out.lane, "cell_id": c.cell, "question_id": q["id"], "repetition": rep,
                                 "pass": out.pass_no, "started_at": out.started_at, "wall_s": out.wall_s, "status": rec.status})
        if sheet:                                           # a queue put: it cannot slow down or fail this answer
            sheet.add_answer(rec.to_json(), lane=out.lane, wall_s=out.wall_s, pass_no=out.pass_no)
        found = (f"sources {len(rec.sources)}" if mine else
                 f"searches {rec.search_count_logged}/{rec.search_count_billed if rec.search_count_billed is not None else '?'}")
        print(f"  {c.cell:<38} {q['id']:<12} r{rep} {rec.status:<9} {found} · "
              f"${rec.cost_usd.get('total', 0.0):.3f} · {rec.latency_s:.1f}s"
              f"{(' · CUT OFF, asked once more' if ask_log.may_re_ask(rec.trace_id) else ' · CUT OFF again: it counts as the answer, marked truncated') if rec.status == 'truncated' else ''}"
              f"{' · LEAK ' + str(len(rec.leak_flags)) if rec.leak_flags else ''}"
              f"{' · ' + '; '.join(rec.notes) if rec.notes else ''}"
              f"{' · ERRORS: ' + '; '.join(rec.errors) if rec.errors else ''}{again}")

    summary: Optional[dict[str, Any]] = None
    sheet_error: Optional[sheet_sync.SheetError] = None
    try:
        try:
            sheet = sheet_sync.open_for_run(args.sheet, live=args.live, run_id=args.run_id, run_dir=out_dir,
                                            questions={str(q["id"]): str(q["text"]) for q in questions}, lane_plan=lane_plan, say=print,
                                            sleep=_SHEET_SLEEP, interval=_sheet_interval(),
                                            notes=not_in_run_1(c.cell for c in cells),          # D60: the lanes tab says what is not in run 1
                                            qtypes=sheet_sync.question_types({str(q["id"]): q for q in questions}),      # D62: the question type column, the sorted tab
                                            order=[str(q["id"]) for q in questions])
        except sheet_sync.SheetError as exc:
            sheet_error = exc
        if sheet:
            print("  live sheet: on · tabs %s and %s" % (sheet.answers_tab, sheet.lanes_tab))
        if sheet_error is None:
            summary = lanes_mod.run_lanes(lane_plan, execute=execute, deliver=deliver, max_parallel=max_parallel, budget=budget,
                                          breaker=args.breaker, cooldown_s=args.retry_cooldown, scrub=redact, reask=cut_off_again)
    finally:
        sheet_info = sheet.close(summary) if sheet else None
        tracer.close()
        stack.close()
    if sheet_error is not None:
        print("STOPPED before the first answer: --sheet on, but the live sheet does not work: %s" % sheet_error.message)
        store.update_run_record(finish_session={"finished_at": answer_store.now_iso(), "wall_s": 0.0, "spent_usd": 0.0,
                                                "note": "stopped before the first answer: the live sheet (--sheet on) did not start"})
        return 2
    assert summary is not None
    if sheet_info:
        print("  live sheet: %d row(s) sent, %d waiting%s" % (sheet_info["rows_pushed"], sheet_info["rows_pending"],
                                                              " · STOPPED (%s)" % sheet_info["stopped"] if sheet_info["stopped"] else ""))
    stopped = [lane for lane, st in summary["lanes"].items() if st["tripped"]]
    if not serial or stopped or summary["budget_stopped"]:
        print("  lane summary (wall %s):" % lanes_mod.fmt_duration(summary["wall_s"]))
        for lane, st in summary["lanes"].items():
            print("    %-30s planned %3d · answered %3d · failed %d · not started %d · %s%s" % (
                lane, st["planned"], st["delivered"] - st["retried"], st["failed"], st["skipped"], lanes_mod.fmt_duration(st["wall_s"]),
                " · STOPPED after %d failed answers in a row" % args.breaker if st["tripped"] else ""))
    if summary["budget_stopped"]:
        print(f"  STOPPED by the spend cap of ${args.max_cost:.2f} (spent ${budget.spent:.2f}); run the answers stage again to ask the rest.")
    if condenser is not None:                  # D68: run.json (a private file) carries the condenser's model, prompt hash and per question the hashes, counts and keywords; built from its files, so a resumed run is complete
        store.update_run_record(condenser=condenser.summary(with_terms=True))
    store.update_run_record(finish_session={"finished_at": answer_store.now_iso(), "wall_s": summary["wall_s"], "spent_usd": round(budget.spent, 4),
                                            "lane_results": summary["lanes"], "interrupted": summary["interrupted"],
                                            "budget_stopped": summary["budget_stopped"], "crashes": summary["crashes"],
                                            **({"sheet": sheet_info} if sheet_info else {})})
    print(f"done · recorded cost ${budget.spent:.2f} · {out_dir / 'answers.jsonl'}")
    if summary["interrupted"]:
        return 130
    if stopped or summary["budget_stopped"] or summary["crashes"]:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
