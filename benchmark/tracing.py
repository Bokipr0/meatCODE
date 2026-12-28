# Last updated: 2026-12-28 12:19 UTC · Claude (Opus 5.6) for Lior · D114: one Langfuse session per model setting, the generation shows the chat (shared prompt + question), the run id is a tag · earlier 2026-12-21 22:39 UTC · Claude (Sonnet 5.5, advisory) · docstring: Lior's decision of 21 Dec, the keys file sets BENCHMARK_LANGFUSE_TEXT=full (code default unchanged) · earlier 2026-12-21 08:35 UTC · Claude (Sonnet 5.5, advisory 2) · D59: usage_details, model returned, hashes and counts in the metadata · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · JsonlSink now writes through the shared AnswerStore (D44) · earlier 2026-12-19 22:52 UTC · Claude (Sonnet 5.5, advisory) · repetition in the answer context, trace name, tags and metadata · earlier 2026-12-19: local JSONL sink + optional Langfuse tracing (SDK v5) for benchmark answers
"""Where an AnswerRecord goes.

1. JsonlSink  - always on: one line per answer in <out>/answers.jsonl (the record, not the question text).
2. LangfuseTracer - optional: one trace per answer, deterministic trace id, a generation observation that spans the
   real API call, one `tool` child per web search, usage and cost attached. It never breaks a run: any Langfuse
   problem is printed as a warning and tracing for the rest of the run is switched off.

Text policy: the code default stays text_policy="hashes" (NO question, answer or query text, only domains of sources, lengths and hashes) so a run that
is not told otherwise sends no text. Lior decided on 21 Dec 2026 (free text, in the chat with the advisory session: "update langfuse not to be hashed") that
his runs send the TEXT to his Langfuse Cloud project: `BENCHMARK_LANGFUSE_TEXT=full` is set in his private keys file, which every launcher loads, and
`--text-policy hashes` (or the value `hashes`) switches back. With "full" the question, the shared prompt, the answer, the search queries and the titles and
DOIs of the sources are in Langfuse (a dry run never sends anything: Langfuse is live runs only).

Langfuse Python SDK v5 (checked on 5.3.0): get_client, start_as_current_observation(trace_context=..., as_type=...),
propagate_attributes, create_trace_id(seed=...), create_score. Legacy REST endpoints were removed on Langfuse Cloud on
16 Nov 2026; read data back with the v2 observations and v3 scores endpoints or `npx @langfuse/cli api`.
"""
from __future__ import annotations

import json
import os
import sys
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional

from .answer_record import AnswerRecord, sent_system_text, sha256_text, usage_extras
from .answer_store import AnswerStore


@dataclass
class AnswerContext:
    run_id: str
    cell: str
    arm: str
    vendor: str
    model: str
    level: str
    question_id: str
    trace_id: str
    settings: dict[str, Any] = field(default_factory=dict)
    question_text: str = ""
    system_text: str = ""
    repetition: int = 1
    question_class: str = ""        # D59: the question's class (answerable / trap), a label, never text


def usage_details(usage: dict[str, Any]) -> dict[str, int]:
    """Input and output as before; reasoning / thought tokens, cached tokens and the total under their own keys, only for what the vendor reported. Nothing is
    folded into output (how Langfuse prices them is not confirmed); the cost stays the record's own `cost_usd`."""
    out = {"input": int((usage or {}).get("input_tokens", 0)), "output": int((usage or {}).get("output_tokens", 0))}
    out.update(usage_extras(usage or {}))
    return out


def chat_session_id(run_id: str, cell: str) -> str:
    """D114 (Lior, 28 Dec): one Langfuse session per model setting of a run, so its chats can be read one after another. Every answer is still its own request in a
    blank chat (D25): one trace of the session is one chat. Langfuse drops a session id that is not ASCII or has 200 characters or more, so it is made to fit."""
    return f"{run_id}|{cell}".encode("ascii", "replace").decode("ascii")[:199]


def trace_metadata(ctx: "AnswerContext") -> dict[str, Any]:
    """Trace-level metadata: ids, hashes and labels only (text policy `hashes`, D10, D45)."""
    sent = sent_system_text(ctx.vendor, ctx.system_text)
    meta: dict[str, Any] = {"run_id": ctx.run_id, "cell": ctx.cell, "question_id": ctx.question_id, "model": ctx.model, "repetition": ctx.repetition,
                            "question_sha256": sha256_text(ctx.question_text), "prompt_sha256": sha256_text(sent) if sent else ""}
    if ctx.question_class:
        meta["question_class"] = ctx.question_class
    return meta


class AnswerHandle:
    def __init__(self) -> None:
        self.record: Optional[AnswerRecord] = None

    def finish(self, record: AnswerRecord) -> None:
        self.record = record


class _FanoutHandle(AnswerHandle):
    def __init__(self, handles: list[AnswerHandle]):
        super().__init__()
        self._handles = handles

    def finish(self, record: AnswerRecord) -> None:
        self.record = record
        for h in self._handles:
            h.finish(record)


def _warn(msg: str) -> None:
    sys.stderr.write(f"[benchmark.tracing] {msg}\n")


class JsonlSink:
    """The always-on sink: one line per answer in <out>/answers.jsonl, written through the answer store (D44) so that every lane,
    stage and test writes and reads the same way. Safe to call from any thread."""

    def __init__(self, out_dir: Path):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.store = AnswerStore(self.out_dir)
        self.path = self.store.path

    def done_trace_ids(self) -> set[str]:
        return self.store.done_trace_ids()       # failed/truncated/paused answers may be re-run

    @contextmanager
    def answer(self, ctx: AnswerContext) -> Iterator[AnswerHandle]:
        handle = AnswerHandle()
        yield handle
        if handle.record is not None:
            self.store.append(handle.record.to_json())

    def close(self) -> None:
        pass


class LangfuseTracer:
    def __init__(self, text_policy: str = "hashes", environment: Optional[str] = None):
        self.text_policy = text_policy
        self.enabled = False
        self._lf: Any = None
        self._propagate: Any = None
        try:
            from langfuse import get_client, propagate_attributes
        except ImportError:
            _warn("langfuse package not installed: Langfuse tracing is off (pip install langfuse).")
            return
        if not (os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")):
            _warn("LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY not set: Langfuse tracing is off.")
            return
        try:
            self._lf = get_client()
            self._propagate = propagate_attributes
            self.enabled = True
        except Exception as exc:
            _warn(f"Langfuse client could not start ({type(exc).__name__}): tracing is off.")

    # ---- text policy -------------------------------------------------
    def _text(self, s: str) -> str:
        if self.text_policy == "full":
            return s
        return f"[withheld sha256={sha256_text(s)[:12]} len={len(s)}]"

    def _chat(self, ctx: AnswerContext) -> list[dict[str, str]]:
        """The chat as it was opened: the shared prompt, then the question (D114). What a MeatCODE cell adds itself (retrieved passages) is not here."""
        sent = sent_system_text(ctx.vendor, ctx.system_text)
        system = [{"role": "system", "content": self._text(sent)}] if sent else []
        return system + [{"role": "user", "content": self._text(ctx.question_text)}]

    def _sources_out(self, rec: AnswerRecord, query_index: int) -> Any:
        rows = [s for s in rec.sources if s.query_index == query_index]
        if self.text_policy == "full":
            return [{"url": s.url, "title": s.title, "doi": s.doi, "cited": s.cited} for s in rows]
        return [{"domain": s.domain, "cited": s.cited} for s in rows]

    # ---- the answer span ---------------------------------------------
    @contextmanager
    def answer(self, ctx: AnswerContext) -> Iterator[AnswerHandle]:
        handle = AnswerHandle()
        if not self.enabled:
            yield handle
            return
        stack = ExitStack()
        gen = root = None
        try:
            stack.enter_context(self._propagate(
                session_id=chat_session_id(ctx.run_id, ctx.cell),
                tags=[f"run:{ctx.run_id}", ctx.arm, ctx.vendor, f"level:{ctx.level}", f"rep:{ctx.repetition}"],
                trace_name=f"{ctx.cell}|{ctx.question_id}|rep{ctx.repetition}",
                metadata=trace_metadata(ctx),
            ))
            root = stack.enter_context(self._lf.start_as_current_observation(
                trace_context={"trace_id": ctx.trace_id}, name="answer", as_type="span",
                input=self._text(ctx.question_text), metadata={"settings": ctx.settings}))
            gen = stack.enter_context(self._lf.start_as_current_observation(
                name=f"{ctx.vendor}:{ctx.model}", as_type="generation", model=ctx.model,
                model_parameters={k: v for k, v in ctx.settings.items() if isinstance(v, (str, int, float, bool))},
                input=self._chat(ctx)))
        except Exception as exc:
            _warn(f"could not open Langfuse observations ({type(exc).__name__}): skipping this trace.")
            gen = None
        try:
            yield handle
        finally:
            try:
                if gen is not None and handle.record is not None:
                    self._fill(gen, root, handle.record)
            except Exception as exc:
                _warn(f"could not fill Langfuse observations ({type(exc).__name__}).")
            try:
                stack.close()
            except Exception as exc:
                _warn(f"could not close Langfuse observations ({type(exc).__name__}).")

    def _fill(self, gen: Any, root: Any, rec: AnswerRecord) -> None:
        for q in rec.queries:  # children of the generation: the context is still open here
            with self._lf.start_as_current_observation(
                    name="web_search", as_type="tool", input=self._text(q.query),
                    metadata={"query_index": q.index, "n_results": q.n_results, "error_code": q.error_code,
                              "caller": q.caller}) as tool:
                tool.update(output=self._sources_out(rec, q.index))
        gen.update(
            output=self._text(rec.answer_text),
            usage_details=usage_details(rec.usage),
            cost_details=dict(rec.cost_usd) or None,
            metadata={"status": rec.status, "stop_reason": rec.stop_reason, "segments": rec.segments,
                      "attempts": rec.attempts, "latency_s": rec.latency_s,
                      "search_count_logged": rec.search_count_logged, "search_count_billed": rec.search_count_billed,
                      "zero_search": rec.zero_search, "leak_flags": len(rec.leak_flags), "notes": rec.notes,
                      "model_returned": rec.model_returned, "raw_sha256": rec.raw_sha256,
                      # D59: what the answer was asked and with which tool, as hashes, versions and counts (never text)
                      "prompt_sha256": rec.prompt_sha256, "question_sha256": rec.question_sha256, "tool_version": rec.tool_version,
                      "citation_count": rec.citation_count, "source_count": rec.source_count, "asks": rec.asks, "schema_version": rec.schema_version},
            **({"model": rec.model_returned} if rec.model_returned else {}),                  # the generation says which model ANSWERED, not only which was asked for
            level="ERROR" if rec.status in ("failed", "truncated") else None,
            status_message="; ".join(rec.errors)[:300] or None)
        if root is not None:
            root.update(output=self._text(rec.answer_text))

    # ---- scores (used by the judge stage later) ------------------------
    def score(self, trace_id: str, name: str, value: Any, comment: Optional[str] = None,
              data_type: Optional[str] = None) -> None:
        """Idempotent per (trace, name): re-sending overwrites. The comment may quote answer text, so the
        caller must honour the text policy."""
        if not self.enabled:
            return
        try:
            self._lf.create_score(name=name, value=value, trace_id=trace_id, comment=comment,
                                  data_type=data_type, score_id=f"{trace_id}:{name}")
        except Exception as exc:
            _warn(f"could not send score {name} ({type(exc).__name__}).")

    def close(self) -> None:
        if not self.enabled:
            return
        try:
            self._lf.flush()
            self._lf.shutdown()
        except Exception as exc:
            _warn(f"Langfuse flush failed ({type(exc).__name__}).")


class MultiTracer:
    def __init__(self, sink: JsonlSink, langfuse: Optional[LangfuseTracer] = None):
        self.sink, self.langfuse = sink, langfuse

    def done_trace_ids(self) -> set[str]:
        return self.sink.done_trace_ids()

    @contextmanager
    def answer(self, ctx: AnswerContext) -> Iterator[AnswerHandle]:
        with ExitStack() as stack:
            handles = [stack.enter_context(self.sink.answer(ctx))]
            if self.langfuse is not None:
                handles.append(stack.enter_context(self.langfuse.answer(ctx)))
            yield _FanoutHandle(handles)

    def close(self) -> None:
        self.sink.close()
        if self.langfuse is not None:
            self.langfuse.close()


def build_tracer(out_dir: Path, *, use_langfuse: bool = True, text_policy: Optional[str] = None) -> MultiTracer:
    policy = text_policy or os.environ.get("BENCHMARK_LANGFUSE_TEXT", "hashes")
    if policy not in ("hashes", "full"):
        raise ValueError("text policy must be 'hashes' or 'full'")
    return MultiTracer(JsonlSink(out_dir), LangfuseTracer(policy) if use_langfuse else None)
