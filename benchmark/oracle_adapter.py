# Last updated: 2026-12-21 23:32 UTC · Claude (Sonnet 5.5, advisory) · D95: records answer_contract in the settings when the server says its output contract was in the prompt · earlier 2026-12-21 23:14 UTC · Claude (Sonnet 5.5, advisory) · D92: a graph reply with numbered paper references (server paper citations) is read as papers: sources = the references, citations = the [numbers] in the answer, passages checked against their hashes · earlier 2026-12-21 13:44 UTC · Claude (Sonnet 5.5, advisory) · D69: sends the condenser's terms to the classic cells, checks the rig's echo of their hash · earlier 2026-12-21 13:26 UTC · Claude (Sonnet 5.5, advisory 2) · graph answer text = answer + answer_detail (Lior, 21 Dec), with a note · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · note when retrieval found no sources and used the fallback · earlier 2026-12-20 11:24 UTC · Claude (Sonnet 5.5, advisory) · stores each source's passage text, hashes and licence facts from the report and checks every text against its hash · earlier 2026-12-20 10:44 UTC · Claude (Sonnet 5.5, advisory) · the real source ids are kept in order (settings.source_ids_in_order) so the scorer can resolve citation markers like [101] · earlier 2026-12-20 10:33 UTC · Claude (Sonnet 5.5, advisory) · M3: the partial cell is live: report.corpus is stored in settings and checked (pool, 172 papers, 61 excluded, one manifest hash for the whole run, pinned in oracle_corpus_pin.json); the 501 note is gone · earlier 2026-12-19 23:18 UTC · Claude (Sonnet 5.5, advisory) · OracleCell.max_tokens 16000; the report's effort and max_tokens are checked against the cell (mismatch fails the answer) · earlier 2026-12-19 22:34 UTC: NEW: runner-side adapter for the three MeatCODE Oracle cells (classic-full, classic-partial, graph) over the token-gated benchmark path (decisions D28 to D31); stdlib only
"""Calls the MeatCODE Oracle running on the runner's own Mac and returns one AnswerRecord per answer.

The server side is `server/oracle_benchmark.py` (patch `oracle-benchmark-path.patch`, started by
`benchmark/tools/run_oracle_local.command`, which writes `benchmark/private/run.env` with the address and a fresh token).

What this adapter promises (ORACLE_CELLS_DESIGN.md):
  * every answer is a blank session (D25): no history, no memory, no files, no guided turn; the graph cell gets a fresh
    session id per answer;
  * the shared persona text travels as `benchmark.system_extra` (answer prompt only, never retrieval);
  * the server's own `benchmark` report is the evidence of what was used: it is checked against what was sent (persona
    hash, no history/memory/files/guided), and a missing or contradicting report makes the answer `failed`, not `ok`;
  * one request in flight at a time (a process-wide lock): the server only enforces a daily cap;
  * the token goes only to a loopback address, and never into a record, a raw file or a message.
"""
from __future__ import annotations

import http.client
import json
import re
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

from .answer_record import (AnswerRecord, Citation, Source, cell_id, doi_from_url, domain_of, sha256_text, trace_id_for,
                            trace_seed)
from .anthropic_adapter import PRICES_USD_PER_MTOK, cost_usd
from .condenser import CondenserError

ARM = "meatcode"
VENDOR = "meatcode"
# D36 (20 Dec): the frozen list of run 1. The graph holds 233 papers; 172 are listed in the partial cell, 61 are held back until the rights check.
# Change these two numbers only together with that decision.
PARTIAL_PAPERS, PARTIAL_EXCLUDED = 172, 61
CORPUS_PIN_FILE = "oracle_corpus_pin.json"
KINDS = {"classic-full": "/api/ask", "classic-partial": "/api/ask", "graph": "/api/graph-oracle/ask"}
DEFAULT_ENV_FILE = Path(__file__).resolve().parent / "private" / "run.env"
LOOPBACK = ("127.0.0.1", "localhost", "::1")
_ONE_AT_A_TIME = threading.Lock()
_CITE = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")


class OracleError(Exception):
    """A clear, secret-free reason that the Oracle path cannot be used (preflight and setup)."""


@dataclass(frozen=True)
class OracleCell:
    kind: str
    level: str = "high"                  # the effort the launcher sets on the server (recorded, verified by the report)
    model: str = "claude-sonnet-5-5"     # the answer model the launcher asks the server for (D26)
    max_tokens: int = 16000              # the output cap the launcher sets on the server; the same as the model cells (advisory 2, 20 Dec)
    timeout_s: float = 420.0
    max_attempts: int = 2                # only when the connection is refused or cut before any reply byte

    @property
    def cell(self) -> str:
        return cell_id(ARM, VENDOR, self.kind, self.level)

    def validate(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown MeatCODE cell {self.kind!r}; known: {sorted(KINDS)}")


def parse_env_text(text: str) -> dict[str, str]:
    out = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip("\"'")
    return out


def load_run_env(path: Optional[Path] = None) -> dict[str, str]:
    """The address and token the launcher wrote. Raises OracleError (no value in the message)."""
    p = Path(path) if path else DEFAULT_ENV_FILE
    if not p.is_file():
        raise OracleError(f"{p} is missing: start the Oracle with benchmark/tools/run_oracle_local.command first.")
    env = parse_env_text(p.read_text(encoding="utf-8"))
    for key in ("BENCHMARK_ORACLE_URL", "BENCHMARK_TOKEN"):
        if not env.get(key):
            raise OracleError(f"{p} has no {key}.")
    return env


class OracleClient:
    """Plain HTTP to the local server. The token is sent only to a loopback host."""

    def __init__(self, base_url: str, token: str, timeout: float = 420.0):
        parts = urlsplit(base_url)
        if parts.scheme != "http" or (parts.hostname or "") not in LOOPBACK:
            raise OracleError("The benchmark token is only sent to http://127.0.0.1 or localhost.")
        self.host, self.port, self.timeout = parts.hostname, parts.port or 80, timeout
        self._token = token

    def request(self, method: str, path: str, body: Optional[dict] = None, headers: Optional[dict] = None,
                timeout: Optional[float] = None, on_event: Optional[Callable[[str, str], None]] = None):
        """-> (status, content_type, raw_text, events). Events are filled for a server-sent stream, which is read up to
        its `done` or `error` event (the server keeps the connection open afterwards). Raises ConnectionError or
        TimeoutError; never leaves the token in an exception text."""
        hdrs = {"X-Benchmark-Token": self._token}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        hdrs.update(headers or {})
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout or self.timeout)
        try:
            try:
                conn.request(method, path, payload, hdrs)
                resp = conn.getresponse()
            except (http.client.HTTPException, OSError) as exc:      # reset, refused, closed early, timeout
                if isinstance(exc, TimeoutError):
                    raise TimeoutError("The Oracle did not answer in time.") from None
                raise ConnectionError(type(exc).__name__) from None
            ctype = resp.getheader("Content-Type", "")
            if "text/event-stream" not in ctype:
                try:
                    return resp.status, ctype, resp.read().decode("utf-8", "replace"), []
                except (http.client.HTTPException, OSError):
                    raise ConnectionError("reply cut off") from None
            events, raw, name, data = [], [], None, []
            try:
                while True:
                    line = resp.readline()
                    if not line:
                        break
                    text = line.decode("utf-8", "replace").rstrip("\n")
                    raw.append(text)
                    if text.startswith("event: "):
                        name = text[7:]
                    elif text.startswith("data:"):
                        data.append(text[6:] if text.startswith("data: ") else "")
                    elif text == "" and name:
                        events.append((name, "\n".join(data)))
                        if on_event:
                            on_event(name, "\n".join(data))
                        if name in ("done", "error", "credits_required"):
                            break
                        name, data = None, []
            except TimeoutError:
                raise TimeoutError("The Oracle stopped sending before its answer was complete.") from None
            except (http.client.HTTPException, OSError):
                raise ConnectionError("stream cut off") from None
            return resp.status, ctype, "\n".join(raw), events
        finally:
            conn.close()


def preflight(client: OracleClient, *, expect_model: str = "claude-sonnet-5-5", need_graph: bool = True) -> dict[str, Any]:
    """Version, health and graph status with the token. Raises OracleError with the reason; returns what to record."""
    out: dict[str, Any] = {}
    for key, path in (("version", "/api/version"), ("health", "/api/health"), ("graph", "/api/graph-oracle/status")):
        try:
            status, _, raw, _ = client.request("GET", path, timeout=30)
        except (ConnectionError, TimeoutError) as exc:
            raise OracleError(f"The Oracle does not answer at {path} ({exc}). Is run_oracle_local.command running?")
        if status == 401:
            raise OracleError(f"The server refused the benchmark token at {path}: the benchmark path is not live on it.")
        if status != 200:
            raise OracleError(f"{path} answered HTTP {status}.")
        try:
            out[key] = json.loads(raw)
        except ValueError:
            raise OracleError(f"{path} did not answer with JSON.")
    if out["version"].get("env") != "dev":
        raise OracleError("The server does not say it is a dev server; refusing to run.")
    if out["health"].get("answer_model") != expect_model:
        raise OracleError(f"The server answers with {out['health'].get('answer_model')!r}, not {expect_model!r}.")
    if not out["health"].get("db"):
        raise OracleError("The server has no database address.")
    if need_graph and out["graph"].get("ready") is not True:
        raise OracleError("The graph is not connected on this server (graph status is not ready).")
    return {"commit": out["version"].get("commit_full") or out["version"].get("commit"), "answer_model": out["health"]["answer_model"],
            "graph_source": out["graph"].get("source"), "graph_retrieval": out["graph"].get("retrieval"),
            "graph_version": out["graph"].get("graph_version"), "graph_papers": out["graph"].get("papers")}


def _safe_run_id(run_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._:-]", "-", run_id)[:64] or "run"


def _cited_ids(text: str) -> set[int]:
    ids: set[int] = set()
    for m in _CITE.finditer(text or ""):
        ids.update(int(n) for n in re.findall(r"\d+", m.group(1)))
    return ids


class OracleAdapter:
    def __init__(self, client: OracleClient, cell: OracleCell, raw_dir: Path,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic, condenser: Optional[Any] = None):
        cell.validate()
        self.condenser = condenser      # D68: a benchmark.condenser.Condenser for the two classic cells (None: the question is searched as it is)
        self.client, self.cell, self.raw_dir = client, cell, Path(raw_dir)
        self._sleep, self._clock = sleep, clock
        self.pin_path = self.raw_dir.parent / CORPUS_PIN_FILE    # beside the run's answers: a resumed run is checked against its own start

    def trace_id(self, run_id: str, question_id: str, repetition: int = 1) -> str:
        return trace_id_for(trace_seed(run_id, self.cell.cell, question_id, repetition))

    def _save(self, name: str, text: str) -> tuple[str, str]:
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        path = self.raw_dir / name
        path.write_text(text, encoding="utf-8")
        return str(path), sha256_text(text)

    # ---- one answer -------------------------------------------------------------------------------------------------
    def answer(self, *, run_id: str, question_id: str, question_text: str, system_text: Optional[str] = None,
               repetition: int = 1) -> AnswerRecord:
        cell, trace_id = self.cell, self.trace_id(run_id, question_id, repetition)
        started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        t0 = self._clock()
        persona = (system_text or "").strip()
        body = {"question": question_text, "benchmark": {"cell": cell.kind, "run_id": _safe_run_id(run_id),
                                                         "system_extra": persona, "consensus": False}}
        headers = {"X-KG-Session": secrets.token_urlsafe(32)} if cell.kind == "graph" else {}   # blank session every time
        rec = AnswerRecord(run_id=run_id, cell_id=cell.cell, arm=ARM, vendor=VENDOR, model_requested=cell.model, level=cell.level,
                           question_id=question_id, trace_id=trace_id, started_at=started, repetition=repetition)
        if self.condenser is not None and cell.kind in ("classic-full", "classic-partial"):
            try:                      # D68: one cached call per question; the terms replace the question only as the SEARCH text, the model still gets the question
                cond = self.condenser.terms_for(question_id, question_text)
            except CondenserError as exc:      # never a silent fallback to the long question: the answer is marked failed and nothing is sent
                rec.status = "failed"
                rec.errors.append(f"Keyword condensing failed, so this question was not sent to the Oracle: {exc}")
                return rec
            body["benchmark"]["retrieval_terms"] = list(cond.terms)
            rec.settings.update(cond.record_fields())            # hashes and counts only: the settings reach Langfuse
            rec.retrieval_terms = list(cond.terms)               # the terms go to answers.jsonl only
            t0 = self._clock()                                   # the one-off condenser call is not part of the answer's latency
        paths: list[str] = []
        hashes: list[str] = []
        p, h = self._save(f"{trace_id}.request.json", json.dumps(body, ensure_ascii=False, indent=1))   # no token, no header
        paths.append(p); hashes.append(h)

        status = ctype = raw = None
        events: list = []
        with _ONE_AT_A_TIME:
            for attempt in range(1, cell.max_attempts + 1):
                rec.attempts = attempt
                try:
                    status, ctype, raw, events = self.client.request("POST", KINDS[cell.kind], body, headers, timeout=cell.timeout_s)
                    break
                except ConnectionError as exc:       # refused or cut: a wrong token looks like this too (the gate does not read the body)
                    rec.errors.append(f"connection: {exc} (attempt {attempt})")
                    if attempt < cell.max_attempts:
                        self._sleep(3.0)
                except TimeoutError as exc:          # the server may still be working: do not send the question again
                    rec.errors.append(f"timeout: {exc}")
                    break
        rec.latency_s = round(self._clock() - t0, 3)
        if raw is not None:
            p, h = self._save(f"{trace_id}.reply.txt", raw)
            paths.append(p); hashes.append(h)
        rec.raw_paths, rec.raw_sha256 = paths, hashes

        if status is None:
            rec.status = "failed"
            rec.errors.append("No reply from the Oracle (refused or cut connection, or a timeout). If it repeats, the token or the server is wrong.")
            return rec
        if status != 200:
            rec.status = "failed"
            rec.errors.append(f"HTTP {status}: {self._error_text(raw)}")
            return rec
        if cell.kind == "graph":
            self._read_graph(rec, raw, persona)
        else:
            self._read_classic(rec, events, persona)
        self._finish(rec, persona)
        return rec

    @staticmethod
    def _error_text(raw: Optional[str]) -> str:
        try:
            return str(json.loads(raw or "{}").get("error", ""))[:200]
        except (ValueError, AttributeError):
            return (raw or "")[:120]

    # ---- classic: server-sent events ---------------------------------------------------------------------------------
    def _read_classic(self, rec: AnswerRecord, events: list, persona: str) -> None:
        names = [n for n, _ in events]
        text, sources, report = [], [], None
        for name, data in events:
            if name == "chunk":
                text.append(data)
            elif name == "answer_section":
                text.append("\n\n")
            elif name == "sources":
                try:
                    sources = json.loads(data)
                except ValueError:
                    rec.errors.append("The sources event was not JSON.")
            elif name == "benchmark":
                try:
                    report = json.loads(data)
                except ValueError:
                    rec.errors.append("The benchmark report was not JSON.")
            elif name in ("error", "credits_required"):
                rec.errors.append(f"The Oracle reported {name}: {data[:160]}")
        if "done" not in names and "error" not in names and "credits_required" not in names:
            rec.errors.append("The stream ended before the Oracle said it was done.")
        rec.answer_text = "".join(text).strip()
        rec.segments = 1
        rec.block_types = {"chunk": names.count("chunk")}
        rows = sources if isinstance(sources, list) else []
        rec.settings["source_ids_in_event"] = sorted(r["id"] for r in rows if isinstance(r, dict) and isinstance(r.get("id"), int))
        self._sources(rec, rows)
        self._report(rec, report, persona, expect_calls=1)

    # ---- graph: one JSON reply ---------------------------------------------------------------------------------------
    def _read_graph(self, rec: AnswerRecord, raw: str, persona: str) -> None:
        try:
            result = json.loads(raw)
        except ValueError:
            rec.errors.append("The graph reply was not JSON.")
            return
        def text_of(value: Any) -> str:
            if isinstance(value, list):
                value = "\n".join(str(x) for x in value)
            elif isinstance(value, dict):
                value = "\n\n".join(str(v) for v in value.values())
            return str(value or "").strip()
        short, detail = text_of(result.get("answer")), text_of(result.get("answer_detail"))
        rec.answer_text = (short + "\n\n" + detail).strip() if detail else short       # Lior, 21 Dec: the judge reads what the Graph Oracle page shows, the short answer AND its detail
        if detail:
            rec.notes.append("The graph reply has a short answer (%d chars) and an answer_detail (%d chars); the answer text joins them with a blank line, as the Graph Oracle page shows them "
                             "(Lior's decision of 21 Dec; before that only the short answer was read)." % (len(short), len(detail)))
        if result.get("ask") and not rec.answer_text:
            rec.errors.append("The graph asked a question instead of answering.")
        rec.segments = 1
        evidence = result.get("evidence") if isinstance(result.get("evidence"), list) else []
        rows = []
        for i, item in enumerate(evidence):
            if isinstance(item, dict):
                doi = item.get("doi")
                rows.append({"id": item.get("id", i), "title": item.get("title") or item.get("name") or item.get("label") or "",
                             "doi": doi, "url": item.get("url") or (f"https://doi.org/{doi}" if doi else None)})
        refs = result.get("references") if isinstance(result.get("references"), list) else []
        papers = [r for r in refs if isinstance(r, dict) and isinstance(r.get("id"), int)]
        if papers:        # D92: the server's numbered paper citations: the sources are the papers, the citations are the [numbers] the answer carries
            self._sources(rec, [{"id": r["id"], "title": r.get("title") or "", "doi": r.get("doi"), "url": r.get("url")} for r in papers])
            check = result.get("references_check") if isinstance(result.get("references_check"), dict) else {}
            unseen = [n for n in (check.get("not_retrieved") or []) if isinstance(n, int)]
            rec.settings.update(citation_style="papers", references_n=len(papers), references_synthetic_n=sum(1 for r in papers if r.get("synthetic")),
                                references_cited_n=len(rec.citations), references_not_retrieved_n=len(unseen))
            rec.notes.append("The graph reply lists numbered papers (D92): the sources are those papers and a citation is a [number] in the answer text; "
                             "%d of %d listed papers are cited, %d of them are documents the corpus table does not hold (synthetic numbers)."
                             % (len(rec.citations), len(papers), rec.settings["references_synthetic_n"]))
            if unseen:
                rec.notes.append("The answer cites %d paper number(s) the model was never shown (not in the references): %s." % (len(unseen), ", ".join(str(n) for n in unseen[:8])))
        else:
            self._sources(rec, rows, cite_markers=False)
            rec.settings["citation_style"] = "entities"
            rec.notes.append("The graph reply lists graph concepts, not papers (no references): nothing counts as cited. A server without the paper-citations patch (D92), "
                             "or with KG_ORACLE_PAPER_CITATIONS=0, answers like this.")
        if result.get("answer_contract") is True:        # D95: the server's output contract (the system message's rules win over the product's style notes) was in this answer prompt
            rec.settings["answer_contract"] = True
            rec.notes.append("The server put its output contract after the data (D95): the system message's output rules win over the product's style notes. "
                             "It is added for benchmark requests that carry the shared persona, and is disclosed in the report.")
        if result.get("supplemented"):
            rec.notes.append("The graph answer includes model knowledge beyond the graph (flagged by the Oracle as supplemented).")
        if not papers:
            rec.notes.append("Graph evidence fields are read best-effort; VERIFY against the first live reply (raw file).")
        rec.settings["graph_source"] = result.get("source")
        self._report(rec, result.get("benchmark"), persona, expect_calls=None)

    # ---- shared ------------------------------------------------------------------------------------------------------
    def _sources(self, rec: AnswerRecord, rows: list, cite_markers: bool = True) -> None:
        cited = _cited_ids(rec.answer_text) if cite_markers else set()
        rec.settings["source_ids_in_order"] = [r.get("id") for r in rows if isinstance(r, dict)]   # Source has no id field: the scorer needs them to resolve [101]
        for r in rows:
            if not isinstance(r, dict):
                continue
            doi = (r.get("doi") or "").lower() or None
            url = r.get("url") or (f"https://doi.org/{doi}" if doi else f"meatcode://source/{r.get('id')}")
            is_cited = cite_markers and isinstance(r.get("id"), int) and r["id"] in cited
            rec.sources.append(Source(url=url, title=str(r.get("title") or ""), domain=domain_of(url), doi=doi or doi_from_url(url),
                                      cited=bool(is_cited)))
            if is_cited:
                rec.citations.append(Citation(url=url, title=str(r.get("title") or "")))

    def _report(self, rec: AnswerRecord, report: Any, persona: str, expect_calls: Optional[int]) -> None:
        """Verify the server's report against what was sent; fill usage, cost and settings from it."""
        if not isinstance(report, dict):
            rec.errors.append("No benchmark report from the server: the model, tokens and settings of this answer are unverified.")
            return
        calls = [c for c in report.get("calls", []) if isinstance(c, dict)]
        rec.settings.update(report.get("settings") or {})
        rec.settings.update(cell=self.cell.kind, server_commit=report.get("commit"), consensus=report.get("consensus"),
                            grounded=report.get("grounded"), used_fallback=report.get("used_fallback"),
                            persona_sha256=sha256_text(persona), report_schema=report.get("schema"))
        if report.get("used_fallback") is True and not rec.sources:      # trial of 21 Dec: the classic path found no source for a question (strict match and the looser fallback both empty)
            rec.notes.append("Retrieval returned no sources for this question (the strict match and the looser fallback both found nothing%s): the answer is the model's own, "
                             "with the persona and no corpus evidence." % (", searching with the condensed keywords" if rec.settings.get("keyword_condensing") else ""))
        usage = {"input_tokens": sum(c.get("input_tokens") or 0 for c in calls), "output_tokens": sum(c.get("output_tokens") or 0 for c in calls)}
        rec.usage = usage
        rec.settings["timings"] = report.get("timings")          # the record has no timing field: they go with the settings
        models = {c.get("model") for c in calls if c.get("model")}
        rec.model_returned = ",".join(sorted(models))
        rec.stop_reason = str((calls[0].get("stop_reason") if calls else "") or "")
        used = next(iter(models)) if len(models) == 1 else rec.model_requested
        if used in PRICES_USD_PER_MTOK and calls:
            rec.cost_usd = cost_usd(used, usage, 0)
        if any(c.get("input_tokens") is None for c in calls) or not calls:
            rec.notes.append("The server did not report token counts for every call; cost is understated.")
        if models and models != {rec.model_requested}:
            rec.errors.append(f"The server answered with {sorted(models)}, but {rec.model_requested!r} was requested.")
        if expect_calls is not None and len(calls) != expect_calls:
            rec.errors.append(f"Expected {expect_calls} model call(s) for this answer, the server reports {len(calls)}.")
        shown = report.get("settings") or {}
        for name, want in (("effort", self.cell.level), ("max_tokens", self.cell.max_tokens)):
            got = shown.get(name)
            if got is None:
                rec.notes.append(f"The server report does not show its {name}: it is unverified.")
            elif got != want:
                rec.errors.append(f"The server ran with {name}={got!r}, but this cell needs {want!r}.")
        capped = {c.get("max_tokens") for c in calls if c.get("max_tokens") is not None}
        if capped and capped != {self.cell.max_tokens}:
            rec.errors.append(f"The server's calls used max_tokens {sorted(capped)}, but this cell needs {self.cell.max_tokens}.")
        if report.get("cell") != self.cell.kind:
            rec.errors.append("The report names a different cell than the one asked.")
        self._check_corpus(rec, report)
        self._check_retrieval(rec, report)
        echo = report.get("echo") or {}
        if (echo.get("history_turns"), echo.get("memory"), echo.get("files"), echo.get("guided")) != (0, False, 0, False):
            rec.errors.append("The server's echo shows history, memory, files or a guided turn: this is not a blank session.")
        if echo.get("system_extra_sha256") != sha256_text(persona.strip()):
            rec.errors.append("The persona text the server used is not the text that was sent (hash differs).")
        if report.get("consensus"):
            rec.notes.append("The consensus call was on for this answer (it should be off in the benchmark).")
        if rec.stop_reason == "max_tokens":
            rec.status = "truncated"
        in_report = sorted(i for i in (s.get("id") for s in report.get("sources", []) if isinstance(s, dict)) if isinstance(i, int))
        rec.settings["source_ids_in_report"] = in_report
        in_event = rec.settings.get("source_ids_in_event")
        if in_event is not None and in_event != in_report:
            rec.notes.append("The sources event and the benchmark report list different source ids.")
        self._attach_passages(rec, report)

    def _attach_passages(self, rec: AnswerRecord, report: dict[str, Any]) -> None:
        """The report lists, per source, the excerpts the model saw. Store them on the matching Source and CHECK each text against its hash:
        text that does not match its hash is never used by a recipe (the answer fails, so it cannot be scored on text nobody can vouch for).
        A server without the passages patch sends no `passages`: the text is then simply absent (the source-text recipes read unscorable)."""
        ids = rec.settings.get("source_ids_in_order")
        by_id = {s["id"]: s for s in report.get("sources", []) if isinstance(s, dict) and isinstance(s.get("id"), int)}
        if not isinstance(ids, list) or len(ids) != len(rec.sources) or not by_id:
            return
        bad: list[int] = []
        have_text = 0
        for src, sid in zip(rec.sources, ids):
            row = by_id.get(sid)
            if row is None:
                continue
            hashes = [str(h) for h in (row.get("passage_sha256") or [])]
            passages = row.get("passages")
            src.pdf_access = row.get("pdf_access") if isinstance(row.get("pdf_access"), str) else None
            src.pdf_license = row.get("pdf_license") if isinstance(row.get("pdf_license"), str) else None
            if not isinstance(passages, list):
                continue                                           # an older server: hashes only, no text
            texts = [p for p in passages if isinstance(p, str)]
            if len(texts) != len(passages) or len(texts) != len(hashes) or any(sha256_text(t) != h for t, h in zip(texts, hashes)):
                bad.append(sid)
                continue                                           # nothing of a source that does not check out is stored
            src.passages, src.passage_sha256 = texts, hashes
            have_text += 1 if texts else 0
        if bad:
            rec.errors.append("The passage text of source(s) %s does not match the hashes in the same report; the report cannot be trusted." % ", ".join(str(b) for b in bad))
        elif by_id and have_text == 0 and any(s.get("passage_sha256") for s in by_id.values()):
            rec.notes.append("The server report has passage hashes but no passage text (a server without the passages patch): the source-text recipes cannot run.")

    def _check_retrieval(self, rec: AnswerRecord, report: dict[str, Any]) -> None:
        """D68: the rig's report must echo the hash of the keyword query this runner sent, so an answer is never taken for a keyword search when the
        server searched with something else (or with the question as it is). Without condensing, the report must not claim keywords either."""
        shown = report.get("retrieval") if isinstance(report.get("retrieval"), dict) else None
        want = rec.settings.get("retrieval_query_sha256")
        if want is None:
            if shown and shown.get("keyword_condensing"):
                rec.errors.append("The server's report says it searched with keywords, but this runner sent none.")
            return
        ok = bool(shown) and shown.get("keyword_condensing") is True and shown.get("query_sha256") == want
        rec.settings["retrieval_terms_echo_ok"] = ok
        if not ok:
            rec.errors.append("The server's report does not show the keyword query that was sent (missing or a different hash): the retrieval may have searched with something else.")

    def _check_corpus(self, rec: AnswerRecord, report: dict[str, Any]) -> None:
        """M3: the classic cells say which pool they answered from. A wrong pool, other counts, or a manifest that changed during the run fails
        the answer: the comparison between the two classic cells is only worth something if each one used exactly its own list."""
        kind = self.cell.kind
        if kind == "graph":
            return
        corpus = report.get("corpus")
        if not isinstance(corpus, dict):
            (rec.errors if kind == "classic-partial" else rec.notes).append(
                "The server report does not show its corpus: the pool of this answer is unverified.")
            return
        rec.settings["corpus"] = corpus
        if corpus.get("corpus_id") != kind:
            rec.errors.append(f"The server answered from the pool {corpus.get('corpus_id')!r}, but this cell is {kind!r}.")
            return
        if kind != "classic-partial":
            return
        if (corpus.get("papers"), corpus.get("excluded_papers")) != (PARTIAL_PAPERS, PARTIAL_EXCLUDED):
            rec.errors.append(f"The partial list has {corpus.get('papers')} papers and {corpus.get('excluded_papers')} excluded, "
                              f"not {PARTIAL_PAPERS} and {PARTIAL_EXCLUDED}.")
            return                                                 # a wrong list never becomes the pinned one
        sha = str(corpus.get("manifest_sha256") or "")
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            rec.errors.append("The partial list's manifest hash is missing or not a sha256.")
            return
        try:
            pinned = json.loads(self.pin_path.read_text(encoding="utf-8")) if self.pin_path.exists() else None
        except (OSError, ValueError):
            pinned = None
        if pinned is None:
            self.pin_path.parent.mkdir(parents=True, exist_ok=True)
            self.pin_path.write_text(json.dumps({"cell": kind, "manifest_sha256": sha, "papers": corpus.get("papers"),
                                                 "excluded_papers": corpus.get("excluded_papers"), "first_trace_id": rec.trace_id}, indent=1),
                                     encoding="utf-8")
        elif pinned.get("manifest_sha256") != sha:
            rec.errors.append(f"The partial list's manifest hash ({sha[:16]}) differs from the one this run started with "
                              f"({str(pinned.get('manifest_sha256'))[:16]}): the list changed during the run.")

    def _finish(self, rec: AnswerRecord, persona: str) -> None:
        if rec.errors:
            rec.status = "failed"
        elif not rec.answer_text:
            rec.status = "failed"
            rec.errors.append("The Oracle returned no answer text.")
        elif rec.status not in ("truncated",):
            rec.status = "ok"
        if rec.status == "truncated":
            rec.notes.append("Stopped at max_tokens: an infrastructure failure, not a quality result (6C.7).")
        rec.zero_search = False
        rec.search_count_logged = 0
