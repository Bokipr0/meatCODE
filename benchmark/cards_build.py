# Last updated: 2026-12-22 11:04 UTC · Claude (Sonnet 5.5, advisory 2) · the reply parser reads the first JSON object with the answer keys and ignores text after it (the first live run lost 38 of 184 replies to 'Extra data'); an unreadable reply keeps its first 300 characters in the progress record · earlier 2026-12-21 23:31 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D94): builds the evidence-card table (typed columns) and runs the one-off sample/replicates extraction under a hard cost cap
"""D94 (Lior, 21 Dec): the card table for the improved local graph cell, and the ONE-OFF extraction of sample size and replicates.

Three modes (`python3 -B -m benchmark.cards_build --mode plan|table|extract ...`):
  plan     counts what the extraction would do and estimates its cost from the real passage sizes. Reads the two databases READ-ONLY. Nothing is spent.
  table    writes the card table from the corpus table's typed columns (no model call, no cost). Read-only.
  extract  asks the model, for each graph paper that has a corpus row, for the sample size and the replicates as VERBATIM quotes from the passages it is
           shown. A quote that is not found in those passages (the string check) is dropped, never kept. Needs --confirm-spend and a cap (D94: 5 USD, a hard
           stop: before each call the worst case of that call is reserved, and the run stops when the next call could pass the cap). Progress is written paper
           by paper, so a stopped run resumes without paying twice.
Only the passages that look like they state a sample or replicates (a text filter) are sent, a few per paper, not the whole paper: the whole graph holds about
3.6 million tokens, which would cost more than the cap.

The keys and database addresses come from the environment of the run (names in graph_local and below), never from a file here. The table and the progress file
are written under `benchmark/private/graph/cards/` (never committed). This module is public: no key, no connection string, no question, no answer.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

from . import evidence_cards as EC
from .anthropic_adapter import PRICES_USD_PER_MTOK, RETRYABLE_STATUS

DEFAULT_MODEL = "claude-sonnet-5-5"
CAP_USD = 5.0
TOP_K = 3                                       # passages sent per paper
PASSAGE_CHARS = 3500                            # one passage is cut here
MAX_TOKENS = 900
CHARS_PER_TOKEN = 3.6                           # a deliberately low figure, so the estimate and the reservation lean high
SYSTEM_TOKENS = 330
SPOT_N = 25
ENV_ANTHROPIC_KEY = "ANTHROPIC_API_KEY"
CUES = re.compile(r"(\bn\s*=\s*\d+|\b\d+\s+(?:trained\s+|untrained\s+|expert\s+)?(?:panel+ists?|participants?|subjects?|assessors?|volunteers?|consumers?|judges?|"
                  r"replicates?|batches|samples?|patties|burgers|animals|cattle|pigs|birds|runs|trials)\b|\b(?:in\s+)?(?:duplicate|triplicate|quadruplicate)\b|"
                  r"\breplicat\w+|\bpanel+ists?\b|\bparticipants\b|\bassessors\b|\bindependent\s+(?:batches|experiments|trials|runs)\b)", re.I)

EXTRACT_SYSTEM = ("You read passages from one scientific paper and report two facts about its study design, only if the passages state them. "
                  'Reply with one JSON object and nothing else: {"sample": {"quote": <string or null>}, "replicates": {"quote": <string or null>}}. '
                  '"sample" is the number of people (panellists, participants, assessors), animals or samples the study used. "replicates" is how often the '
                  "experiment, extraction or measurement was repeated (replicates, duplicate, triplicate, independent batches). A quote must be copied EXACTLY, "
                  "character for character, from the passages, as short as it can be while keeping the number and what it counts (at most 200 characters). "
                  "Never compute, infer or paraphrase. If the passages do not state a fact, use null for that quote.")


class CardsError(Exception):
    pass


# ---- rows and texts (read-only database access, replaced by fakes in the tests) --------------------------------------------------
def fetch_rows(conn: Any) -> dict[int, dict]:
    """The card columns of every corpus source (read-only): study_type, year, journal, main_claim, matrix, method, and the title for the spot-check."""
    cur = conn.cursor()
    cur.execute("select id, study_type, year, journal, main_claim, matrix, method, name from sources")
    return {int(r[0]): {"study_type": r[1], "year": r[2], "journal": r[3], "main_claim": r[4], "matrix": r[5], "method": r[6], "title": r[7]} for r in cur.fetchall()}


def fetch_doc_texts(conn: Any) -> dict[str, list[str]]:
    """Every graph document's chunks in reading order (read-only): file name -> chunk texts."""
    cur = conn.cursor()
    cur.execute("select file_path, content from lightrag_vdb_chunks_baai_bge_m3_1024d where workspace='default' order by file_path, chunk_order_index")
    out: dict[str, list[str]] = {}
    for fp, content in cur.fetchall():
        out.setdefault(fp, []).append(str(content or ""))
    return out


def papers_with_text(doc_texts: dict[str, list[str]], resolver: Any) -> dict[int, list[str]]:
    """corpus source id -> the chunks of its graph document(s). A document with no corpus row (a synthetic id) is left out: its card is "not recorded" by design."""
    out: dict[int, list[str]] = {}
    for fp, chunks in doc_texts.items():
        for pap in resolver.resolve(fp)[:1]:
            if not pap.get("synthetic"):
                out.setdefault(int(pap["id"]), []).extend(chunks)
    return out


# ---- the passages and the request -------------------------------------------------------------------------------------------------
def select_passages(chunks: Sequence[str], k: int = TOP_K, clip: int = PASSAGE_CHARS) -> list[str]:
    """The chunks that most look like they state a sample or replicates (most distinct cue matches first, ties by reading order), kept in reading order,
    each cut to `clip` characters around its first cue. None when no chunk has a cue."""
    scored = []
    for i, c in enumerate(chunks):
        found = {m.group(0).lower() for m in CUES.finditer(c)}
        if found:
            scored.append((-len(found), i, c))
    best = sorted(scored)[:k]
    out = []
    for _, _, c in sorted(best, key=lambda x: x[1]):
        m = CUES.search(c)
        start = max(0, (m.start() if m else 0) - clip // 2)
        out.append(c[start:start + clip].strip())
    return out


def extraction_request(passages: Sequence[str], model: str = DEFAULT_MODEL) -> dict[str, Any]:
    body = "\n\n".join("PASSAGE %d\n%s" % (i + 1, p) for i, p in enumerate(passages))
    return {"model": model, "max_tokens": MAX_TOKENS, "system": EXTRACT_SYSTEM, "output_config": {"effort": "low"}, "messages": [{"role": "user", "content": body}]}


def worst_case_usd(req: dict[str, Any]) -> float:
    p_in, p_out = PRICES_USD_PER_MTOK[req["model"]]
    chars = len(req["messages"][0]["content"])
    return (SYSTEM_TOKENS + chars / CHARS_PER_TOKEN) * p_in / 1e6 + req["max_tokens"] * p_out / 1e6


def expected_usd(req: dict[str, Any], out_tokens: int = 160) -> float:
    p_in, p_out = PRICES_USD_PER_MTOK[req["model"]]
    return (SYSTEM_TOKENS + len(req["messages"][0]["content"]) / CHARS_PER_TOKEN) * p_in / 1e6 + out_tokens * p_out / 1e6


def _answer_object(text: str) -> dict:
    """The first JSON object in the reply that holds the answer keys. The model may add words (or another brace) after the object: read the object
    where it starts and ignore what follows. An inner or unrelated object without the answer keys is never taken."""
    decoder, first_error = json.JSONDecoder(), None
    for m in re.finditer(r"\{", text or ""):
        try:
            obj, _end = decoder.raw_decode(text, m.start())
        except ValueError as exc:
            first_error = first_error or exc
            continue
        if isinstance(obj, dict) and ("sample" in obj or "replicates" in obj):
            return obj
    if first_error is not None:
        raise CardsError("the reply is not valid JSON: %s" % first_error)
    raise CardsError("the reply holds no JSON object")


def parse_extraction(text: str) -> dict[str, Optional[str]]:
    obj = _answer_object(text)
    out: dict[str, Optional[str]] = {}
    for key in ("sample", "replicates"):
        v = obj.get(key)
        q = v.get("quote") if isinstance(v, dict) else v
        out[key] = EC._clean(q) if isinstance(q, str) and EC._clean(q) else None
    return out


def validate_quotes(parsed: dict[str, Optional[str]], passages: Sequence[str]) -> tuple[dict[str, Optional[str]], dict[str, bool]]:
    """The string check: a quote that does not occur in the passages shown is dropped. Returns (kept quotes, which quotes failed the check)."""
    text = "\n".join(passages)
    kept: dict[str, Optional[str]] = {}
    failed: dict[str, bool] = {}
    for key, q in parsed.items():
        ok = bool(q) and EC.quote_in_text(q, text) and len(q) <= 2 * EC.QUOTE_CHARS
        kept[key] = q if ok else None
        failed[key] = bool(q) and not ok
    return kept, failed


def context_around(quote: Optional[str], passages: Sequence[str], width: int = 160) -> str:
    """For the spot-check: the text around the quote in the passages (found on the normalised text, shown as it is)."""
    if not quote:
        return ""
    for p in passages:
        i = p.lower().find(quote.lower())
        if i >= 0:
            return re.sub(r"\s+", " ", p[max(0, i - width): i + len(quote) + width]).strip()
    return ""


# ---- the cap ----------------------------------------------------------------------------------------------------------------------
class CostGuard:
    """A hard cap. `reserve` takes the worst case of a call before it is made (False = stop, not enough room); `settle` replaces the reservation by the real cost."""

    def __init__(self, cap: float):
        self.cap, self.spent, self.reserved, self._lock = float(cap), 0.0, 0.0, threading.Lock()

    def reserve(self, worst: float) -> bool:
        with self._lock:
            if self.spent + self.reserved + worst > self.cap:
                return False
            self.reserved += worst
            return True

    def settle(self, worst: float, actual: float) -> None:
        with self._lock:
            self.reserved -= worst
            self.spent += actual


def cost_of(model: str, usage: dict[str, Any]) -> float:
    p_in, p_out = PRICES_USD_PER_MTOK[model]
    return int(usage.get("input_tokens") or 0) * p_in / 1e6 + int(usage.get("output_tokens") or 0) * p_out / 1e6


@dataclass
class Report:
    papers_total: int = 0
    skipped_resume: int = 0
    no_passage: int = 0
    asked: int = 0
    done: int = 0
    errors: int = 0
    stopped_by_cap: bool = False
    spent_usd: float = 0.0
    sample_found: int = 0
    replicates_found: int = 0
    failed_string_check: int = 0
    not_reached: list[int] = field(default_factory=list)


def _ask(client: Any, req: dict[str, Any], sleep: Callable[[float], None], attempts: int = 2) -> dict[str, Any]:
    for attempt in range(1, attempts + 1):
        try:
            with client.messages.stream(**req) as stream:
                return stream.get_final_message().model_dump(mode="json")
        except Exception as exc:
            transient = getattr(exc, "status_code", None) in RETRYABLE_STATUS or type(exc).__name__ in ("APIConnectionError", "APITimeoutError")
            if not transient or attempt == attempts:
                raise
            sleep(2.0 * 2 ** (attempt - 1))
    raise CardsError("unreachable")                                                                           # pragma: no cover


def load_progress(path: Path) -> dict[int, dict]:
    out: dict[int, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                out[int(rec["id"])] = rec
    return out


def extract_all(papers: dict[int, list[str]], client: Any, progress_path: Path, *, model: str = DEFAULT_MODEL, cap: float = CAP_USD, workers: int = 4,
                sleep: Callable[[float], None] = time.sleep, log: Callable[[str], None] = lambda s: None) -> Report:
    """Ask for every paper not yet in the progress file. A paper with no passage that has a cue is recorded as "looked at, nothing stated" without a call."""
    if model not in PRICES_USD_PER_MTOK:
        raise ValueError("unknown model %r" % model)
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    done = load_progress(progress_path)
    done_ok = {i for i, r in done.items() if "error" not in r}                                          # a paper that failed last time is asked again
    rep = Report(papers_total=len(papers), skipped_resume=len([i for i in papers if i in done_ok]))
    rep.spent_usd = round(sum(float(r.get("cost") or 0.0) for r in done.values()), 6)
    guard = CostGuard(cap)
    guard.spent = rep.spent_usd                                                                         # money already spent by an earlier, stopped run counts
    lock = threading.Lock()
    stop = threading.Event()

    def write(rec: dict) -> None:
        with lock:
            with progress_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def one(pid: int) -> None:
        if stop.is_set():
            with lock:
                rep.not_reached.append(pid)
            return
        passages = select_passages(papers[pid])
        if not passages:
            write({"id": pid, "sample": None, "replicates": None, "cost": 0.0, "calls": 0, "no_passage": True})
            with lock:
                rep.no_passage += 1
                rep.done += 1
            return
        req = extraction_request(passages, model)
        worst = worst_case_usd(req)
        if not guard.reserve(worst):
            stop.set()
            with lock:
                rep.stopped_by_cap = True
                rep.not_reached.append(pid)
            return
        settled, actual, text = False, 0.0, ""
        try:
            dump = _ask(client, req, sleep)
            actual = cost_of(model, dump.get("usage") or {})
            guard.settle(worst, actual)
            settled = True
            text = "".join(b.get("text", "") for b in dump.get("content", []) if b.get("type") == "text")
            kept, failed = validate_quotes(parse_extraction(text), passages)
        except Exception as exc:
            if not settled:
                actual = expected_usd(req)                                                              # the real cost of a failed call is unknown: charge the expected one
                guard.settle(worst, actual)
            write({"id": pid, "error": "%s: %s" % (type(exc).__name__, str(exc)[:200]), "reply_head": text[:300], "cost": round(actual, 6), "calls": 1})
            with lock:
                rep.errors += 1
                rep.asked += 1
            return
        rec = {"id": pid, "sample": {"quote": kept["sample"]} if kept["sample"] else None, "replicates": {"quote": kept["replicates"]} if kept["replicates"] else None,
               "cost": round(actual, 6), "calls": 1, "failed_string_check": failed,
               "context": {k: context_around(kept[k], passages) for k in ("sample", "replicates") if kept[k]}}
        write(rec)
        with lock:
            rep.asked += 1
            rep.done += 1
            rep.sample_found += bool(kept["sample"])
            rep.replicates_found += bool(kept["replicates"])
            rep.failed_string_check += sum(failed.values())
            if rep.asked % 25 == 0:
                log("  %d papers asked, %.3f USD so far" % (rep.asked, guard.spent))

    todo = [pid for pid in sorted(papers) if pid not in done_ok]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        list(ex.map(one, todo))
    rep.spent_usd = round(guard.spent, 6)
    return rep


def build_table_text(rows: dict[int, dict], progress: dict[int, dict]) -> str:
    extracted = {pid: r for pid, r in progress.items() if "error" not in r}
    return EC.book_to_json(rows, extracted, built_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           note="typed columns of the corpus table; sample and replicates are verbatim quotes that passed the string check")


def spot_check_text(rows: dict[int, dict], progress: dict[int, dict], n: int = SPOT_N, seed: int = 21) -> str:
    """A reading list of `n` extracted papers (seeded draw): the quote and the text around it, for a person to say whether each is right."""
    ids = sorted(i for i, r in progress.items() if "error" not in r and (r.get("sample") or r.get("replicates")))
    picked = sorted(random.Random(seed).sample(ids, min(n, len(ids))))
    lines = ["# Spot-check of the extracted cards (private file)", "", "%d papers drawn with seed %d from the %d that have at least one quote." % (len(picked), seed, len(ids)), ""]
    for pid in picked:
        r = progress[pid]
        lines.append("## [%d] %s" % (pid, EC._clean(rows.get(pid, {}).get("title"))[:120]))
        for key in ("sample", "replicates"):
            q = (r.get(key) or {}).get("quote")
            lines.append("- %s: %s" % (key, ('"%s"' % q) if q else "none"))
            if q and (r.get("context") or {}).get(key):
                lines.append("  - context: ..." + r["context"][key] + "...")
        lines.append("")
    return "\n".join(lines)


# ---- command line -----------------------------------------------------------------------------------------------------------------
def _connect(env_name: str) -> Any:
    import psycopg2
    dsn = os.environ.get(env_name)
    if not dsn:
        raise CardsError("%s is not set in the environment of this run" % env_name)
    conn = psycopg2.connect(dsn, connect_timeout=30)
    conn.set_session(readonly=True, autocommit=True)
    return conn


def plan_text(papers: dict[int, list[str]], model: str, cap: float) -> tuple[str, float, float]:
    reqs = {pid: extraction_request(p, model) for pid, c in papers.items() if (p := select_passages(c))}
    exp = sum(expected_usd(r) for r in reqs.values())
    worst = sum(worst_case_usd(r) for r in reqs.values())
    text = ("Papers with graph text and a corpus row: %d. With a passage that looks like it states a sample or replicates: %d (the other %d need no call).\n"
            "Expected cost %.2f USD, worst case %.2f USD, cap %.2f USD, model %s." % (len(papers), len(reqs), len(papers) - len(reqs), exp, worst, cap, model))
    return text, exp, worst


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--mode", choices=("plan", "table", "extract"), required=True)
    ap.add_argument("--out-dir", default="benchmark/private/graph/cards")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--max-cost", type=float, default=CAP_USD, help="hard cap in USD (D94: 5)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--confirm-spend", action="store_true", help="required for --mode extract")
    args = ap.parse_args(argv)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    from .graph_local import ENV_GRAPH_DSN, ENV_SOURCES_DSN, PaperResolver, source_maps
    src = _connect(ENV_SOURCES_DSN)
    rows = fetch_rows(src)
    table_path, progress_path = out / "evidence_cards_v1.json", out / "extraction_progress.jsonl"
    if args.mode == "table":
        table_path.write_text(build_table_text(rows, load_progress(progress_path)), encoding="utf-8")
        print("Card table written: %d corpus rows (%d with a study type); extraction quotes included: %d." %
              (len(rows), sum(1 for r in rows.values() if EC._clean(r.get("study_type"))), len([r for r in load_progress(progress_path).values() if "error" not in r])))
        return 0
    graph = _connect(ENV_GRAPH_DSN)
    by_hash, by_id = source_maps(src)
    papers = papers_with_text(fetch_doc_texts(graph), PaperResolver(by_hash, by_id))
    done = load_progress(progress_path)
    todo = {pid: c for pid, c in papers.items() if pid not in done or "error" in done[pid]}
    text, exp, worst = plan_text(todo, args.model, args.max_cost)
    print(text + "\nAlready done in an earlier run: %d papers (%.3f USD)." % (len(papers) - len(todo), sum(float(r.get("cost") or 0) for r in done.values())))
    if args.mode == "plan":
        return 0
    if not args.confirm_spend:
        print("STOPPED: --mode extract needs --confirm-spend. Nothing was asked.", file=sys.stderr)
        return 2
    key = os.environ.get(ENV_ANTHROPIC_KEY)
    if not key:
        print("STOPPED: %s is not set in the environment of this run." % ENV_ANTHROPIC_KEY, file=sys.stderr)
        return 2
    import anthropic
    client = anthropic.Anthropic(api_key=key, max_retries=0, timeout=300.0)
    rep = extract_all(papers, client, progress_path, model=args.model, cap=args.max_cost, workers=args.workers, log=print)
    table_path.write_text(build_table_text(rows, load_progress(progress_path)), encoding="utf-8")
    (out / "spot_check_sample.md").write_text(spot_check_text(rows, load_progress(progress_path)), encoding="utf-8")
    print("\nEXTRACTION RESULT: papers %d | asked %d | no passage (no call) %d | errors %d | sample quotes %d | replicate quotes %d | quotes dropped by the string check %d | "
          "spent %.3f USD of the %.2f cap | stopped by the cap: %s | not reached: %d" %
          (rep.papers_total, rep.asked, rep.no_passage, rep.errors, rep.sample_found, rep.replicates_found, rep.failed_string_check, rep.spent_usd, args.max_cost,
           rep.stopped_by_cap, len(rep.not_reached)))
    print("Card table: %s\nSpot-check reading list: %s" % (table_path, out / "spot_check_sample.md"))
    return 0 if not rep.stopped_by_cap and not rep.errors else 1


if __name__ == "__main__":
    sys.exit(main())
