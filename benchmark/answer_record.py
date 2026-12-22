# Last updated: 2026-12-22 16:35 UTC · Claude (Sonnet 5.5, advisory 2) · D104: Source.resolved_url, Source.query_indices, searches(), real_url() (additive) · earlier 2026-12-21 18:30 UTC · Claude (Sonnet 5.5, advisory) · D82: CALIBRATION_ARM, CALIBRATION_CELLS, is_calibration (the one place the calibration cell is defined) · earlier 2026-12-21 13:52 UTC · Claude (Sonnet 5.5, advisory 2) · D68 retrieval_terms field (answers.jsonl only) · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · one stripped prompt hash for every vendor · earlier 2026-12-21 08:35 UTC · Claude (Sonnet 5.5, advisory 2) · D59: schema 3, seal, usage_extras · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: additive field asks (number of asks of an answer), set by the runner · earlier 2026-12-20 19:46 UTC · Claude (Sonnet 5.5, advisory) · D50: Citation gets answer_start/answer_end (additive) · earlier 2026-12-20 16:30 UTC · Claude (Sonnet 5.5, advisory) · D50: Citation.claim_text comment only (Anthropic now fills it with the text block) · earlier 2026-12-20 11:24 UTC · Claude (Sonnet 5.5, advisory) · Source gains passages, passage_sha256, pdf_access, pdf_license (additive; schema_version stays 2) · earlier 2026-12-19 23:09 UTC · Claude (Sonnet 5.5, advisory) · Citation gets claim_text, start_index, end_index (OpenAI and Google cite spans of the ANSWER, Anthropic quotes the source) · earlier: repetition in the record and trace seed (schema 2); common answer record for the benchmark runner
"""One record per answer, the same shape for every vendor and for the MeatCODE cells.

Design rules (BENCHMARK_DEV_BRIEF.md, 6C.2, 6C.7, D21, D23):
  * the raw vendor JSON is the real record; this object is the parsed index over it;
  * every search query and every source the vendor reports is kept, plus the vendor's own
    billed search count, so a gap between "logged" and "billed" is visible;
  * the question text is NOT stored here (only its id), so a record can be shared without it;
  * a cell is (arm, vendor, model, level); the trace id is derived from run + cell + question + repetition,
    so a Langfuse trace can always be found again and the three repetitions of one question in one cell
    (D33) keep apart. A scorer groups the repetitions by (question_id, cell_id).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Optional
from urllib.parse import urlparse

SCHEMA_VERSION = 3   # 3 (D59): adds prompt_sha256, question_sha256, tool_version, citation_count, source_count (older records stay readable: every reader uses .get); 2: adds `repetition` (1-based)

_DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>?#]+", re.I)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def trace_id_for(seed: str) -> str:
    """Same algorithm as Langfuse.create_trace_id(seed=...) (sha256, first 16 bytes, hex),
    so ids agree with or without the Langfuse package installed (checked on langfuse 5.3.0)."""
    return hashlib.sha256(seed.encode("utf-8")).digest()[:16].hex()


def cell_id(arm: str, vendor: str, model: str, level: str) -> str:
    return f"{arm}:{vendor}:{model}:{level}"


# D82 (Lior, 21 Dec): the judge model also ANSWERS the run questions as a CALIBRATION cell: shown beside the 12 cells, never ranked, never in a win view. The one place that says
# which cells those are: the arm "calibration" starts the cell id, and every record of such a cell carries `settings.calibration = true`, so a stored run describes itself.
CALIBRATION_ARM = "calibration"
CALIBRATION_CELLS = ("calibration:deepinfra:deepseek-v4.1-flash-1214:high",)


def is_calibration(cell_or_record: Any) -> bool:
    """True for a calibration cell id, an AnswerRecord or a stored answer line (dict) of one. Reads the cell id, then the settings flag."""
    if isinstance(cell_or_record, str):
        return cell_or_record.split(":", 1)[0] == CALIBRATION_ARM
    get = cell_or_record.get if isinstance(cell_or_record, dict) else (lambda k, d=None: getattr(cell_or_record, k, d))
    if str(get("cell_id") or "").split(":", 1)[0] == CALIBRATION_ARM or str(get("arm") or "") == CALIBRATION_ARM:
        return True
    return bool((get("settings") or {}).get("calibration"))


def trace_seed(run_id: str, cell: str, question_id: str, repetition: int = 1) -> str:
    return f"{run_id}|{cell}|{question_id}|rep{int(repetition)}"


def domain_of(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def doi_from_url(url: str) -> Optional[str]:
    m = _DOI_RE.search(url or "")
    return m.group(0).rstrip(".,;)").lower() if m else None


@dataclass
class SearchQuery:
    index: int
    query: str
    tool_use_id: str = ""
    n_results: int = 0
    error_code: Optional[str] = None  # e.g. max_uses_exceeded, unavailable
    caller: str = "direct"            # "direct" or the code-execution caller (dynamic filtering)


@dataclass
class Source:
    url: str
    title: str = ""
    domain: str = ""
    doi: Optional[str] = None
    page_age: Optional[str] = None
    query_index: Optional[int] = None  # which search returned it
    cited: bool = False                # also appears in a citation of the answer
    # MeatCODE classic cells only (the server's benchmark report, 20 Dec): the exact excerpts the model was given for this source, the hash of
    # each one (checked by the adapter), and the licence facts of the stored copy. Empty for every other cell. Additive: schema_version stays 2.
    passages: list[str] = field(default_factory=list)
    passage_sha256: list[str] = field(default_factory=list)
    pdf_access: Optional[str] = None
    pdf_license: Optional[str] = None
    # D104 (Lior, 22 Dec): every answer must show the exact sources the cell retrieved, by link or name. Both fields are optional and ADDITIVE (schema_version stays 3; older
    # records have neither and every reader uses .get). `resolved_url`: the real page address when `url` is a redirect (Google grounding links: the adapter follows the
    # redirect once to read where it points, nothing is fetched from the publisher); None when `url` already is the page, or when the redirect could not be resolved (then
    # the sheet says so: the url is still the redirect). `query_indices`: EVERY search that returned this source (a page that several searches return is one source);
    # `query_index` stays the first of them.
    resolved_url: Optional[str] = None
    query_indices: list[int] = field(default_factory=list)

    def searches(self) -> list[int]:
        """The searches that returned this source, sorted and without repeats: `query_indices` when an adapter set it, else the single `query_index` (older records), else none."""
        found = set(self.query_indices or ([] if self.query_index is None else [self.query_index]))
        return sorted(found)

    def real_url(self) -> str:
        """The address to show a reader: the resolved page when there is one, else the url as recorded."""
        return self.resolved_url or self.url


@dataclass
class Citation:
    url: str
    title: str = ""
    cited_text: str = ""   # Anthropic: the SOURCE passage, 150 characters at most; empty for OpenAI and Google
    block_index: int = -1  # index of the text block (or output item) that carries the citation
    claim_text: str = ""   # the span of the ANSWER the citation is attached to (start_index to end_index): OpenAI and Google give the span, Anthropic the whole text block (D50)
    start_index: int = -1
    end_index: int = -1
    answer_start: int = -1  # D50: where the cited span begins in answer_text, in characters; -1 = unknown (a record written before this field existed)
    answer_end: int = -1    # where it ends; -2 = the span is not in the answer text (narration before the last search). cite_view puts its marker here


@dataclass
class AnswerRecord:
    run_id: str
    cell_id: str
    arm: str                    # "models", "meatcode" or "calibration" (D82)
    vendor: str                 # "anthropic" | "openai" | "google" | "meatcode" | "deepinfra" (the calibration cell)
    model_requested: str
    level: str                  # reasoning/effort level as sent
    question_id: str
    trace_id: str
    started_at: str
    schema_version: int = SCHEMA_VERSION
    repetition: int = 1         # 1-based; each (question, cell) is answered once per repetition, each in a blank chat (D25, D33)
    model_returned: str = ""
    status: str = "ok"          # ok | truncated | failed
    stop_reason: str = ""
    segments: int = 0           # API calls for this answer (more than 1 after pause_turn)
    attempts: int = 0           # HTTP attempts incl. retries
    asks: int = 1               # D56: how many times this answer has been asked so far, this ask included (a cut-off answer is asked once more); set by the runner
    latency_s: float = 0.0
    answer_text: str = ""
    pre_search_text: str = ""   # text the model wrote before its last search result (narration)
    queries: list[SearchQuery] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)
    search_count_logged: int = 0
    search_count_billed: Optional[int] = None  # the vendor's own counter, None if not reported
    zero_search: bool = False
    usage: dict[str, Any] = field(default_factory=dict)
    cost_usd: dict[str, float] = field(default_factory=dict)
    settings: dict[str, Any] = field(default_factory=dict)
    block_types: dict[str, int] = field(default_factory=dict)
    leak_flags: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)   # e.g. "No web search was run for this answer."
    errors: list[str] = field(default_factory=list)
    raw_paths: list[str] = field(default_factory=list)
    raw_sha256: list[str] = field(default_factory=list)
    # D59 (schema 3), set by `seal` once the answer exists. Hashes and counts only: no prompt, question or answer text.
    prompt_sha256: str = ""     # sha256 of the exact system / instruction text SENT to the vendor (not of the prompt file); "" when none was sent
    question_sha256: str = ""   # sha256 of the question text as asked
    tool_version: str = ""      # the search tool as named in the settings (Anthropic: web_search_20250305; OpenAI web_search; Google google_search)
    citation_count: int = 0
    source_count: int = 0
    # D68 (Lior, 21 Dec): the classic MeatCODE cells retrieve with keywords condensed from the question by the benchmark adapter. The terms are derived from the question, so they live in
    # answers.jsonl (data/, private) and never in the Langfuse settings; the hashes and counts are in `settings`. Empty for every other cell.
    retrieval_terms: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def sent_system_text(vendor: str, system_text: Optional[str]) -> str:
    """The text the prompt hash is taken of: the shared system text without leading and trailing whitespace, for EVERY vendor (BM trial of 21 Dec: the MeatCODE adapter sends the
    persona stripped and its echo `system_extra_sha256` is the hash of that text, while the model adapters send the file text as it is, so the two hashes of one prompt differed
    by a trailing newline). One hash per prompt across all cells; the hash of the file's exact bytes is `system_prompt_file_sha256` in run.json. `vendor` is kept for callers."""
    return (system_text or "").strip()


def seal(rec: AnswerRecord, *, question_text: str, system_text: Optional[str]) -> AnswerRecord:
    """D59: write the hashes and counts that make an answer auditable without its text (BM-folder audit of smoke test 2: the shared prompt was in no record).
    Called once by the runner on the record the adapter returned."""
    sent = sent_system_text(rec.vendor, system_text)
    rec.prompt_sha256 = sha256_text(sent) if sent else ""
    rec.question_sha256 = sha256_text(question_text or "")
    rec.tool_version = str((rec.settings or {}).get("tool_version") or (rec.settings or {}).get("tool") or "")
    rec.citation_count = len(rec.citations)
    rec.source_count = len(rec.sources)
    return rec


# Token counts a vendor reports besides input and output, under the names each one uses (checked on the dry-run records of all four vendors, D59).
REASONING_KEYS = ("reasoning_tokens", "thought_tokens")                                   # OpenAI, Gemini
CACHE_READ_KEYS = ("cache_read_input_tokens", "cached_input_tokens", "cached_tokens")     # Anthropic, OpenAI, Gemini
CACHE_CREATION_KEYS = ("cache_creation_input_tokens",)                                    # Anthropic


def usage_extras(usage: dict[str, Any]) -> dict[str, int]:
    """-> {reasoning, cache_read_input, cache_creation_input, total} for the keys the vendor actually reported (0 stays 0: it is a measurement, not a gap).
    Never folded into input or output."""
    def first(keys: tuple[str, ...]) -> Optional[int]:
        for k in keys:
            v = (usage or {}).get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return int(v)
        return None
    out = {"reasoning": first(REASONING_KEYS), "cache_read_input": first(CACHE_READ_KEYS), "cache_creation_input": first(CACHE_CREATION_KEYS), "total": first(("total_tokens",))}
    return {k: v for k, v in out.items() if v is not None}
