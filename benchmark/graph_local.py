# Last updated: 2026-12-22 23:55 UTC · Claude (Fable 5.2) for Lior · mock finding: an optional private lookup file names the graph documents that have no corpus row (load_unlisted, PaperResolver unlisted=); without the file nothing changes · earlier 2026-12-21 23:29 UTC · Claude (Sonnet 5.5, advisory 2) · D94: behaviour-preserving hooks for the improved variant (group_by_paper, Prepared, _prepare, add_costs; the cell id and settings read the cell's kind) · earlier 2026-12-21 22:20 UTC · Claude (Sonnet 5.5, advisory 2) · source_maps (three routes to a corpus source) and PgGraphStore.title_of added · earlier 2026-12-21 22:18 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D87): the "new graph" cell, a benchmark-only local retrieval on the curated graph, built from the harness recipe V3
"""D87 (Lior, 21 Dec, dialog): the NEW GRAPH cell of smoke v4 is built from the harness recipe V3, as a benchmark-only local cell. No server change and nothing pushed.

What the cell does for one question, with the keyword terms the classic cells use (D68, frozen D73) as the search text:
  1. embed the terms once (BAAI/bge-m3, the store's own model) and search the curated LightRAG store, READ-ONLY: 30 entities, 30 relations, the chunk
     vector search, and the chunks linked to those entities and relations; merge them round-robin into a pool of 50;
  2. rerank the pool with a Qwen3 reranker, which sees the QUESTION, and keep 8 chunks (the Oracle's chunk_top_k);
  3. give Sonnet 5.5 (high effort, the shared persona) the 8 chunks grouped by paper, each paper under its corpus source id, plus the entity and
     relation leads; the answer cites a paper by its number [id], like the classic cells;
  4. write the same answer record as the other MeatCODE cells: the retrieved papers are `sources`, those the answer cites are `cited` (QN-S4 reads
     the share), and the passages the model saw are stored on each source.
Graph documents that have no corpus source row get a SYNTHETIC id (900001 and up, never a corpus id), a title that says so, and a flag in the settings.

This module is public: it holds no key, no connection string, no question and no answer. Database and HTTP access sit behind small classes that a test
replaces (`GraphStore`, `RetrievalTools`); the real ones take their addresses and keys from the environment of the run (names below), never from a file here.
Approximation: this imitates LightRAG's "mix" retrieval on its Postgres tables, it is not the library.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional, Protocol, Sequence

from .answer_record import AnswerRecord, Citation, Source, cell_id, domain_of, sha256_text, trace_id_for, trace_seed
from .anthropic_adapter import LEVELS, PRICES_USD_PER_MTOK, RETRYABLE_STATUS
from .condenser import CondenserError
from .oracle_adapter import _cited_ids

ARM = "meatcode"
VENDOR = "meatcode"
VARIANT = "graph-curated"                       # the cell id is meatcode:meatcode:graph-curated:<level>
DEFAULT_MODEL = "claude-sonnet-5-5"
EMBED_MODEL = "BAAI/bge-m3"
RERANK_MODEL = "Qwen/Qwen3-Reranker-4B"
ENT_K, REL_K, CHUNK_K, POOL_K, POOL_EXTRA = 30, 30, 8, 30, 20
NOTE_CHARS = 300
SYNTHETIC_ID_START = 900001
# 22 Dec 2026 (mock finding, asked for by Lior): a graph document that no corpus source row resolves used to reach the answer, the judge and the sheet as
# "(document not in the corpus table)" plus the first words of its text, with no DOI and no link. An optional PRIVATE lookup file now names them:
# {"papers": {document name: {"id": int, "title": str, "doi": str or null, "year": int or null}}}. Its ids are fixed (UNLISTED_ID_START upward), so such a
# paper keeps its number in every answer. Without the file nothing changes. The file is never committed and never part of the package.
ENV_UNLISTED_FILE = "BENCHMARK_UNLISTED_FILE"      # optional: another lookup file (a path, not a secret)
DEFAULT_UNLISTED_FILE = "benchmark/private/graph/unlisted_papers_v1.json"
UNLISTED_ID_START = 910001
ESTIMATE_USD = 0.09                            # per answer, from the harness comparison (about 24k tokens in, 3k out); the runner's plan uses it
ENV_DEEPINFRA_KEYS = ("BENCHMARK_DEEPINFRA_API_KEY", "DEEPINFRA_API_KEY")
ENV_GRAPH_DSN = "BENCHMARK_GRAPH_DATABASE_URL"  # the curated LightRAG store (read-only role); set in the environment of the run, never in a file
ENV_SOURCES_DSN = "BENCHMARK_SOURCES_DATABASE_URL"   # the science database that holds `sources` (read-only)


class GraphError(Exception):
    """The retrieval or the answer step could not run; the answer is marked failed (never a silent fallback to a plainer retrieval)."""


@dataclass(frozen=True)
class GraphLocalCell:
    model: str = DEFAULT_MODEL
    level: str = "high"
    max_tokens: int = 16000                      # thinking counts against it, as in the other Anthropic cells
    max_attempts: int = 2
    kind: str = VARIANT

    @property
    def cell(self) -> str:
        return cell_id(ARM, VENDOR, self.kind, self.level)

    def validate(self) -> None:
        if self.model not in PRICES_USD_PER_MTOK:
            raise ValueError(f"unknown model {self.model!r}; known: {sorted(PRICES_USD_PER_MTOK)}")
        if self.level not in LEVELS:
            raise ValueError(f"unknown effort level {self.level!r}; known: {LEVELS}")


# ---- pure helpers ----------------------------------------------------------------------------------------------------------
def merge_round_robin(*lists: Sequence[dict], limit: int) -> list[dict]:
    """The library's merge: one from each list in turn, skipping chunks already taken, until `limit`."""
    out: list[dict] = []
    seen: set[str] = set()
    idx = [0] * len(lists)
    while len(out) < limit and any(idx[i] < len(lists[i]) for i in range(len(lists))):
        for i, lst in enumerate(lists):
            while idx[i] < len(lst) and lst[idx[i]]["id"] in seen:
                idx[i] += 1
            if idx[i] < len(lst) and len(out) < limit:
                out.append(dict(lst[idx[i]]))
                seen.add(lst[idx[i]]["id"])
                idx[i] += 1
    return out


def _clip(text: str, n: int = NOTE_CHARS) -> str:
    return re.sub(r"\s+", " ", text or "").strip()[:n]


def unlisted_path(environ: Optional[dict[str, str]] = None) -> Path:
    env = os.environ if environ is None else environ
    named = (env.get(ENV_UNLISTED_FILE) or "").strip()
    return Path(named) if named else Path(__file__).resolve().parents[1] / DEFAULT_UNLISTED_FILE


def load_unlisted(environ: Optional[dict[str, str]] = None) -> dict[str, dict]:
    """document name -> {id, title, year, doi} from the private lookup file. A missing file gives {} (the old behaviour). A file that is there but cannot be
    used raises GraphError naming the file and the reason: an id below UNLISTED_ID_START or used twice, or an entry without a title, would mislabel a source."""
    path = unlisted_path(environ)
    if not path.is_file():
        return {}
    try:
        papers = json.loads(path.read_text(encoding="utf-8"))["papers"]
        out: dict[str, dict] = {}
        for name, row in papers.items():
            pid, title = int(row["id"]), _clip(str(row.get("title") or ""), 300)
            if pid < UNLISTED_ID_START or not title:
                raise ValueError("entry %r needs an id of %d or more and a title" % (name, UNLISTED_ID_START))
            out[str(name)] = {"id": pid, "title": title, "year": row.get("year"), "doi": (str(row["doi"]).strip() or None) if row.get("doi") else None}
        if len({r["id"] for r in out.values()}) != len(out):
            raise ValueError("an id is used twice")
        return out
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise GraphError("the lookup file of unlisted graph documents %s cannot be used: %s" % (path, exc)) from None


class PaperResolver:
    """graph document name -> the corpus source it is. `by_hash` maps the 20-hex DOI hash of `doi-<hash>.txt`, `by_id` maps `<id>.tei.xml` file names.
    A document in neither is looked up in `unlisted` (the private lookup file: its real title, DOI and a fixed id); one that is not there either gets a
    synthetic id (first come, first served), titled by `title_of(file_name)` (the first words of its text). Both kinds carry `synthetic: True`: no corpus row."""

    def __init__(self, by_hash: dict[str, dict], by_id: Optional[dict[int, dict]] = None, title_of: Optional[Callable[[str], str]] = None,
                 unlisted: Optional[dict[str, dict]] = None):
        self.by_hash, self.by_id, self.title_of, self.unlisted = by_hash, by_id or {}, title_of, unlisted or {}
        self._synthetic: dict[str, dict] = {}

    def resolve(self, file_path: Optional[str]) -> list[dict]:
        found = []
        for part in str(file_path or "").split("<SEP>"):
            part = part.strip()
            m, t = re.match(r"doi-([0-9a-f]{20})\.txt$", part), re.match(r"(\d+)\.tei\.xml$", part)
            if m and m.group(1) in self.by_hash:
                found.append(self.by_hash[m.group(1)])
            elif t and int(t.group(1)) in self.by_id:
                found.append(self.by_id[int(t.group(1))])
            elif part in self.unlisted:
                found.append(dict(self.unlisted[part], synthetic=True, unlisted=True))
            elif part:
                if part not in self._synthetic:
                    title = (self.title_of(part) if self.title_of else "") or part
                    self._synthetic[part] = {"id": SYNTHETIC_ID_START + len(self._synthetic), "title": "(document not in the corpus table) " + _clip(title, 90),
                                             "year": None, "doi": None, "synthetic": True}
                found.append(self._synthetic[part])
        return found


def group_by_paper(chunks: Sequence[dict], resolver: PaperResolver) -> dict[int, dict]:
    """The kept chunks grouped under the paper each comes from (first paper of a chunk), papers in order of first appearance, passages in chunk order."""
    papers: dict[int, dict] = {}
    for c in chunks:
        for p in resolver.resolve(c.get("file_path"))[:1]:
            papers.setdefault(p["id"], dict(p, passages=[]))["passages"].append(str(c["text"]).strip())
    return papers


def build_context(entities: Sequence[dict], relations: Sequence[dict], chunks: Sequence[dict], resolver: PaperResolver) -> tuple[str, list[dict]]:
    """The evidence block. Passages are grouped under the paper they come from and numbered with the corpus source id; entities and relations are leads that
    carry no paper id. Returns (text, papers) with the papers in order of first appearance and the passages each one shows."""
    papers = group_by_paper(chunks, resolver)
    lines = ["RETRIEVED EVIDENCE. The numbered papers below are the only sources you may cite. Cite a paper by its number in square brackets,",
             "for example [195] or [195, 874]. Entities and relations are leads from the knowledge graph, not sources.", "", "PAPERS (passages)"]
    for pid, p in papers.items():
        lines.append("[%d] %s%s" % (pid, p["title"], (" (%s)" % p["year"]) if p.get("year") else ""))
        lines += ["  - " + re.sub(r"\n{2,}", "\n", t) for t in p["passages"]]
        lines.append("")
    lines.append("GRAPH LEADS: entities")
    lines += ["  - " + _clip(e["text"]) for e in entities]
    lines += ["", "GRAPH LEADS: relations"]
    lines += ["  - %s -> %s: %s" % (r["source"], r["target"], _clip(r["text"])) for r in relations]
    return "\n".join(lines), list(papers.values())


def user_text(context: str, question: str) -> str:
    return context + "\n\nQUESTION\n" + question


def cost_usd(model: str, usage: dict[str, Any]) -> dict[str, float]:
    p_in, p_out = PRICES_USD_PER_MTOK[model]
    cin, cout = int(usage.get("input_tokens") or 0) * p_in / 1e6, int(usage.get("output_tokens") or 0) * p_out / 1e6
    return {"input": round(cin, 6), "output": round(cout, 6), "web_search": 0.0, "total": round(cin + cout, 6)}


def add_costs(*costs: dict[str, float]) -> dict[str, float]:
    """Sum cost dicts of the shape `cost_usd` returns (an answer that needed more than one model call)."""
    out = {"input": 0.0, "output": 0.0, "web_search": 0.0, "total": 0.0}
    for c in costs:
        for k in out:
            out[k] = round(out[k] + float(c.get(k) or 0.0), 6)
    return out


@dataclass
class Prepared:
    """What the answer step sends: the user turn, the papers it shows, and anything the preparation itself cost or wants recorded. The plain cell has none."""
    user_content: str
    papers: list[dict]
    costs: list[dict[str, float]] = field(default_factory=list)
    settings: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


# ---- what the retriever needs from the outside (replaced by fakes in a test) --------------------------------------------------
class GraphStore(Protocol):
    def entities(self, vector: list[float], k: int) -> list[dict]: ...        # {name, text, chunk_ids, file_path}
    def relations(self, vector: list[float], k: int) -> list[dict]: ...       # {source, target, text, chunk_ids, file_path}
    def chunks(self, vector: list[float], k: int) -> list[dict]: ...          # {id, text, file_path}, nearest first
    def chunks_by_id(self, ids: Sequence[str]) -> dict[str, dict]: ...


class RetrievalTools(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...
    def rerank(self, query: str, docs: list[str]) -> list[float]: ...         # one score per document, higher = more relevant


@dataclass
class Retrieval:
    entities: list[dict]
    relations: list[dict]
    chunks: list[dict]                          # the 8 kept chunks, best first, each with `how` and `rerank`
    search_text: str
    pool_size: int


class GraphRetriever:
    def __init__(self, store: GraphStore, tools: RetrievalTools, *, ent_k: int = ENT_K, rel_k: int = REL_K, chunk_k: int = CHUNK_K, pool_k: int = POOL_K):
        self.store, self.tools, self.ent_k, self.rel_k, self.chunk_k, self.pool_k = store, tools, ent_k, rel_k, chunk_k, pool_k

    def retrieve(self, question: str, terms: Sequence[str]) -> Retrieval:
        search_text = ", ".join(terms) if terms else question          # no terms: the question as it is, as the Oracle does
        vector = self.tools.embed([search_text])[0]
        ents, rels = self.store.entities(vector, self.ent_k), self.store.relations(vector, self.rel_k)
        vec_chunks = [dict(c, how="vector") for c in self.store.chunks(vector, self.pool_k)]
        have = {c["id"] for c in vec_chunks}

        def linked(items: list[dict]) -> list[str]:
            ids: list[str] = []
            for it in items:
                ids += [i for i in it.get("chunk_ids", []) if i not in ids]
            return ids
        ent_ids, rel_ids = linked(ents), linked(rels)
        extra = self.store.chunks_by_id([i for i in ent_ids + rel_ids if i not in have])
        pool = merge_round_robin(vec_chunks, [dict(extra[i], how="entity") for i in ent_ids if i in extra],
                                 [dict(extra[i], how="relation") for i in rel_ids if i in extra], limit=self.pool_k + POOL_EXTRA)
        if not pool:
            return Retrieval(ents, rels, [], search_text, 0)
        scores = self.tools.rerank(question, [c["text"] for c in pool])
        if len(scores) != len(pool):
            raise GraphError("the reranker returned %d scores for %d chunks" % (len(scores), len(pool)))
        order = sorted(range(len(pool)), key=lambda i: -scores[i])[: self.chunk_k]
        return Retrieval(ents, rels, [dict(pool[i], rerank=float(scores[i])) for i in order], search_text, len(pool))


# ---- the adapter -------------------------------------------------------------------------------------------------------------
class GraphLocalAdapter:
    """Same interface as the other adapters: `trace_id(...)` and `answer(...)` -> AnswerRecord. `condenser` is the run's keyword condenser (frozen terms)."""

    def __init__(self, retriever: GraphRetriever, resolver: PaperResolver, client: Any, cell: GraphLocalCell, raw_dir: Path, *, condenser: Optional[Any] = None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        cell.validate()
        self.retriever, self.resolver, self.client, self.cell, self.raw_dir = retriever, resolver, client, cell, Path(raw_dir)
        self.condenser, self._sleep, self._clock = condenser, sleep, clock

    def trace_id(self, run_id: str, question_id: str, repetition: int = 1) -> str:
        return trace_id_for(trace_seed(run_id, self.cell.cell, question_id, repetition))

    def _save(self, name: str, text: str) -> tuple[str, str]:
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        path = self.raw_dir / name
        path.write_text(text, encoding="utf-8")
        return str(path), sha256_text(text)

    def _ask(self, req: dict[str, Any]) -> tuple[dict[str, Any], int]:
        last: Optional[Exception] = None
        for attempt in range(1, self.cell.max_attempts + 1):
            try:
                with self.client.messages.stream(**req) as stream:
                    return stream.get_final_message().model_dump(mode="json"), attempt
            except Exception as exc:                                  # the SDK's typed errors are matched by status code, not by class
                last = exc
                transient = getattr(exc, "status_code", None) in RETRYABLE_STATUS or type(exc).__name__ in ("APIConnectionError", "APITimeoutError")
                if not transient or attempt == self.cell.max_attempts:
                    exc.attempts = attempt                            # type: ignore[attr-defined]
                    raise
                self._sleep(2.0 * 2 ** (attempt - 1))
        raise last                                                     # pragma: no cover

    def _prepare(self, got: Retrieval, question_text: str, system: str) -> Prepared:
        """The plain cell: the evidence block of `build_context`, then the question. A variant overrides this (it may raise; the answer is then marked failed)."""
        ctx, papers = build_context(got.entities, got.relations, got.chunks, self.resolver)
        return Prepared(user_text(ctx, question_text), papers)

    def answer(self, *, run_id: str, question_id: str, question_text: str, system_text: Optional[str] = None, repetition: int = 1) -> AnswerRecord:
        cell = self.cell
        trace_id = self.trace_id(run_id, question_id, repetition)
        started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        rec = AnswerRecord(run_id=run_id, cell_id=cell.cell, arm=ARM, vendor=VENDOR, model_requested=cell.model, level=cell.level, question_id=question_id,
                           trace_id=trace_id, started_at=started, repetition=repetition, asks=1)
        terms: tuple[str, ...] = ()
        if self.condenser is not None:                                 # the same frozen terms as the classic cells; never a silent fallback to the long question
            try:
                cond = self.condenser.terms_for(question_id, question_text)
            except CondenserError as exc:
                rec.status = "failed"
                rec.errors.append(f"Keyword condensing failed, so this question was not searched: {exc}")
                return rec
            terms = tuple(cond.terms)
            rec.settings.update(cond.record_fields())
            rec.retrieval_terms = list(terms)
        t0 = self._clock()
        try:
            got = self.retriever.retrieve(question_text, terms)
        except Exception as exc:                                       # a store, embedding or reranker failure: the answer is failed, not degraded
            rec.status = "failed"
            rec.errors.append(f"Graph retrieval failed: {type(exc).__name__}: {str(exc)[:300]}")
            rec.latency_s = round(self._clock() - t0, 3)
            return rec
        system = (system_text or "").strip()
        try:
            prep = self._prepare(got, question_text, system)
        except Exception as exc:                                       # a failed preparation step is a failed answer, never a plainer prompt
            rec.status = "failed"
            rec.errors.append(f"Evidence preparation failed: {type(exc).__name__}: {str(exc)[:300]}")
            rec.latency_s = round(self._clock() - t0, 3)
            return rec
        papers = prep.papers
        req: dict[str, Any] = {"model": cell.model, "max_tokens": cell.max_tokens, "messages": [{"role": "user", "content": prep.user_content}],
                               "output_config": {"effort": cell.level}}
        if system:
            req["system"] = system
        p, h = self._save(f"{trace_id}.request.json", json.dumps(req, ensure_ascii=False, indent=1))
        rec.raw_paths, rec.raw_sha256 = [p], [h]
        try:
            dump, attempts = self._ask(req)
        except Exception as exc:
            rec.attempts = int(getattr(exc, "attempts", 1))
            rec.status = "failed"
            rec.errors.append(f"{type(exc).__name__}: {str(exc)[:300]}")
            rec.latency_s = round(self._clock() - t0, 3)
            return rec
        p, h = self._save(f"{trace_id}.reply.json", json.dumps(dump, ensure_ascii=False, indent=1, default=str))
        rec.raw_paths.append(p)
        rec.raw_sha256.append(h)
        text = "".join(b.get("text", "") for b in dump.get("content", []) if b.get("type") == "text").strip()
        stop = dump.get("stop_reason") or ""
        usage = dump.get("usage") or {}
        cited = _cited_ids(text)
        for pap in papers:
            url = ("https://doi.org/" + pap["doi"]) if pap.get("doi") else "meatcode://source/%d" % pap["id"]
            is_cited = pap["id"] in cited
            texts = list(pap["passages"])
            rec.sources.append(Source(url=url, title=pap["title"], domain=domain_of(url) or ("doi.org" if pap.get("doi") else "source"), doi=pap.get("doi"),
                                      cited=is_cited, passages=texts, passage_sha256=[sha256_text(t) for t in texts]))
            if is_cited:
                rec.citations.append(Citation(url=url, title=pap["title"]))
        rec.answer_text, rec.stop_reason, rec.model_returned = text, stop, str(dump.get("model") or cell.model)
        rec.status = "ok" if stop in ("end_turn", "stop_sequence") else ("truncated" if stop == "max_tokens" else "failed")
        if rec.status == "truncated":
            rec.notes.append("Stopped at max_tokens: an infrastructure failure, not a quality result (6C.7).")
        rec.segments, rec.attempts = 1, attempts
        rec.usage = {k: usage[k] for k in ("input_tokens", "output_tokens") if k in usage}
        rec.cost_usd = add_costs(cost_usd(cell.model, usage), *prep.costs) if prep.costs else cost_usd(cell.model, usage)
        rec.latency_s = round(self._clock() - t0, 3)
        rec.settings.update({
            "graph_source": "curated_graph_local", "model": cell.model, "max_tokens": cell.max_tokens, "effort": cell.level, "cell": cell.kind,
            "source_ids_in_order": [pap["id"] for pap in papers],
            "retrieval": {"recipe": "terms+reranker", "embedding_model": EMBED_MODEL, "reranker": RERANK_MODEL, "entities": len(got.entities),
                          "relations": len(got.relations), "pool_size": got.pool_size, "chunks_kept": len(got.chunks),
                          "papers": len(papers), "papers_not_in_corpus_table": sum(1 for pap in papers if pap.get("synthetic")),
                          "search_text_sha256": sha256_text(got.search_text)}})
        rec.settings.update(prep.settings)
        rec.notes += prep.notes
        rec.notes.append("Local benchmark retrieval on the curated graph (read-only): an approximation of LightRAG's mix, not the production Oracle.")
        if any(pap.get("synthetic") for pap in papers):
            rec.notes.append("Some retrieved graph documents have no corpus source row; they carry synthetic ids from 900001 and cannot be resolved to a corpus paper.")
        return rec


# ---- the real tools (not used by the tests: they touch the network and the database) -----------------------------------------------
class DeepInfraTools:
    """Embeddings and reranker over DeepInfra's HTTP API. The key comes from the environment of the run; it is only ever sent as a header."""

    def __init__(self, api_key: str, base: str = "https://api.deepinfra.com", timeout: float = 120.0):
        self._key, self._base, self._timeout = api_key, base, timeout

    def _post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(self._base + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + self._key})
        with urllib.request.urlopen(req, timeout=self._timeout) as r:
            return json.loads(r.read().decode())

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = self._post("/v1/openai/embeddings", {"model": EMBED_MODEL, "input": texts, "encoding_format": "float"})
        return [d["embedding"] for d in sorted(out["data"], key=lambda d: d["index"])]

    def rerank(self, query: str, docs: list[str]) -> list[float]:
        out = self._post("/v1/inference/" + RERANK_MODEL, {"queries": [query] * len(docs), "documents": docs})
        return [float(s) for s in out["scores"]]


def source_maps(conn: Any) -> tuple[dict[str, dict], dict[int, dict]]:
    """Read-only, from the science database: graph file name hash -> corpus source, and source id -> source. A graph document is named `doi-<first 20 hex of
    sha256(normalised DOI)>.txt`. Three routes to the same source, strongest first: the DOI in `sources.doi`; the DOI of a stored PDF whose source has none
    (`source_pdfs.doi`); a doi.org address in `sources.url`. (Checked 21 Dec: the second route resolves 18 more graph documents than the first alone.)"""
    from pipeline.benchmark_corpus import graph_file_hash, normalise_doi
    cur = conn.cursor()
    by_hash: dict[str, dict] = {}
    by_id: dict[int, dict] = {}
    cur.execute("select id, name, year, doi from sources")
    for sid, name, year, doi in cur.fetchall():
        row = {"id": sid, "title": name, "year": year, "doi": normalise_doi(doi)}
        by_id[int(sid)] = row
        if row["doi"]:
            by_hash[graph_file_hash(row["doi"])] = row
    cur.execute("select sp.doi, s.id from source_pdfs sp join sources s on s.id = sp.source_id where sp.doi is not null")
    for doi, sid in cur.fetchall():
        d = normalise_doi(doi)
        if d:
            by_hash.setdefault(graph_file_hash(d), dict(by_id[int(sid)], doi=by_id[int(sid)]["doi"] or d))
    cur.execute("select id, url from sources where url ilike '%doi.org/%'")
    for sid, url in cur.fetchall():
        d = normalise_doi(url)
        if d:
            by_hash.setdefault(graph_file_hash(d), dict(by_id[int(sid)], doi=by_id[int(sid)]["doi"] or d))
    return by_hash, by_id


class PgGraphStore:
    """Read-only access to the curated LightRAG store (the vector tables the harness used). `connect` returns a psycopg2 connection that is already read-only."""

    def __init__(self, connect: Callable[[], Any]):
        self._conn = connect()

    @staticmethod
    def _vec(v: list[float]) -> str:
        return "[" + ",".join("%.7f" % x for x in v) + "]"

    def _rows(self, sql: str, args: tuple) -> list[tuple]:
        cur = self._conn.cursor()
        cur.execute("set hnsw.ef_search = 400")        # the index filters by workspace after the search; a wide search keeps the full top k
        cur.execute(sql, args)
        return cur.fetchall()

    def entities(self, vector: list[float], k: int) -> list[dict]:
        rows = self._rows("select entity_name, content, chunk_ids, file_path from lightrag_vdb_entity_baai_bge_m3_1024d where workspace='default' "
                          "order by content_vector <=> %s::vector limit %s", (self._vec(vector), k))
        return [{"name": r[0], "text": r[1], "chunk_ids": list(r[2] or []), "file_path": r[3]} for r in rows]

    def relations(self, vector: list[float], k: int) -> list[dict]:
        rows = self._rows("select source_id, target_id, content, chunk_ids, file_path from lightrag_vdb_relation_baai_bge_m3_1024d where workspace='default' "
                          "order by content_vector <=> %s::vector limit %s", (self._vec(vector), k))
        return [{"source": r[0], "target": r[1], "text": r[2], "chunk_ids": list(r[3] or []), "file_path": r[4]} for r in rows]

    def chunks(self, vector: list[float], k: int) -> list[dict]:
        rows = self._rows("select id, content, file_path from lightrag_vdb_chunks_baai_bge_m3_1024d where workspace='default' "
                          "order by content_vector <=> %s::vector limit %s", (self._vec(vector), k))
        return [{"id": r[0], "text": r[1], "file_path": r[2]} for r in rows]

    def title_of(self, file_name: str) -> str:
        """The first words of a graph document (used to name a document that has no corpus source row)."""
        rows = self._rows("select content from lightrag_vdb_chunks_baai_bge_m3_1024d where workspace='default' and file_path = %s order by chunk_order_index limit 1",
                          (file_name,))
        return _clip(rows[0][0], 90) if rows else ""

    def chunks_by_id(self, ids: Sequence[str]) -> dict[str, dict]:
        if not ids:
            return {}
        rows = self._rows("select id, content, file_path from lightrag_vdb_chunks_baai_bge_m3_1024d where workspace='default' and id = any(%s)", (list(ids),))
        return {r[0]: {"id": r[0], "text": r[1], "file_path": r[2]} for r in rows}
