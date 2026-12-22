# Last updated: 2026-12-22 23:22 UTC · Claude (Sonnet 5.5, advisory) · D107: the judge-setup tab's 'answers judged at once' note describes the ladder · earlier 2026-12-22 21:27 UTC · Claude (Sonnet 5.5, advisory) · D104: answers-tab column "sources retrieved (name | link)" (retrieved_sources_text: one line per distinct source, real link, searches, cited or not); D105 (written 2026-12-22 21:18 UTC): tab kind test3 in RESULTS_TABS, results_tabs_words, the test3 job in sync_judge_tabs · earlier 2026-12-22 16:29 UTC · Claude (Sonnet 5.5, advisory) · D103: three sheets (answers+lanes, judge tabs, results); route() by kind with LIVE_TABS and RESULTS_TABS; BENCHMARK_JUDGE_SHEET_ID; judge_config_from_env, judge_sheet_state, check_judge, use_judge_sheet; push_scores and push_judge_comparison send the judge tabs to the judge sheet · earlier 2026-12-22 13:10 UTC · Claude (Fable 5.2) for Lior · D96: QN-S8 (source economy) in the parameter order · earlier 2026-12-21 23:41 UTC · Claude (Sonnet 5.5, advisory 2) · D94: the improved local graph cell is a condensed cell · earlier 2026-12-21 22:39 UTC · Claude (Sonnet 5.5, advisory) · D91: tab `<run id>-models` (model_rows, MODELS_HEADER): one row per model, its levels averaged, the total averaged score and a rank; sent to the results sheet (RESULTS_TABS) · earlier 2026-12-21 22:27 UTC · Claude (Sonnet 5.5, advisory) · D87: cells tab keyword columns also for the local graph cell (`:graph-curated:`; used_fallback stays classic only) · earlier 2026-12-21 22:11 UTC · Claude (Sonnet 5.5, advisory) · D86: the results sheet gets only the parameters and cells tabs (RESULTS_TABS, route()); every other tab goes to the Judge sheet · earlier 2026-12-21 21:20 UTC · Claude (Sonnet 5.5, advisory) · D82: cells tab columns `keyword terms frozen from` and `calibration`; the calibration cell shows n/a for searches · earlier 2026-12-21 18:20 UTC · Claude (Sonnet 5.5, advisory) · D81: a second sheet for the score stage (BENCHMARK_SCORES_SHEET_ID): scores_config_from_env, scores_sheet_state, check_scores, use-scores-sheet · earlier 2026-12-21 18:13 UTC · Claude (Sonnet 5.5, advisory) · D80: NO_RECIPE_YET is empty, QN-S4 has a recipe · earlier 2026-12-21 14:48 UTC · Claude (Sonnet 5.5, advisory) · D74: parameters and by-cell tabs (every parameter score per answer and per cell) with the judge tabs · earlier 2026-12-21 13:52 UTC · Claude (Sonnet 5.5, advisory 2) · D68 cells tab: keyword condensing (answers) column · earlier 2026-12-21 13:26 UTC · Claude (Sonnet 5.5, advisory 2) · D66 cells tab: answers with no corpus evidence and used_fallback (classic cells) · earlier 2026-12-21 09:29 UTC · Claude (Sonnet 5.5, advisory 2) · D60 lane-tab notes rows (LaneBoard notes) · earlier 2026-12-21 09:23 UTC · Claude (Sonnet 5.5, advisory) · D62: judge columns on the answers tab, answers sorted, grid widening, references / judge-setup / cells tabs, per-pass score columns · earlier 2026-12-21 08:35 UTC · Claude (Sonnet 5.5, advisory 2) · D59: five columns appended, widen_header, lanes total state · earlier 2026-12-20 22:52 UTC · Claude (Sonnet 5.5, advisory 2) · D56: CUT OFF flag in the answers tab; lane board counts it as done after the re-ask · earlier 2026-12-20 20:20 UTC · Claude (Sonnet 5.5, advisory 2) · D51: tab <run id>-judge-comparison (sync_judge_comparison, push_judge_comparison) · earlier 2026-12-20 16:22 UTC · Claude (Sonnet 5.5, advisory 2) · the guided setup also finds a key downloaded up to 30 minutes before the window opened (run it again after downloading) · earlier 2026-12-20 15:58 UTC · Claude (Sonnet 5.5, advisory 2) · guided one-time setup (`sheet_sync setup`, setup_sheet.command): installs the downloaded service-account key, saves the sheet address from the clipboard, checks · earlier 2026-12-20 15:49 UTC · Claude (Sonnet 5.5, advisory 2) · the lanes tab is cleared when a session starts, so a later session of the same run (split run) leaves no stale lane rows · earlier 2026-12-20 15:45 UTC · Claude (Sonnet 5.5, advisory 2) · an OAuth-client file given as the key is named as the wrong credential (D47b follow-up) · earlier 2026-12-20 15:40 UTC · Claude (Sonnet 5.5, advisory 2) · D47(b): a third tab `<run id>-scores`, filled once the score stage has finished (score_rows, sync_scores, push_scores; sync rebuilds it) · earlier 2026-12-20 15:11 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D46, Lior's choice in the dialog: a live Google Sheet that fills while the models answer): stdlib client for the Sheets API with a service-account key, a background pusher that can never block or fail an answer, a lane board, a rebuild command
"""The live Google Sheet (D46): every answer appears as a row within seconds of being delivered, a second tab shows each lane's progress.
D47(b): a third tab shows the scores once the score stage has finished.

The answers file of the run (`answers.jsonl`, see answer_store.py) stays the ONE record. The sheet is a view of it: it can be thrown away and
rebuilt at any time with `python3 -m benchmark.sheet_sync sync <run folder>`. Whatever happens to the sheet (no network, a revoked key, a full
quota) is reported once and never touches an answer: the lanes only put a row on a queue; one background thread sends it.

What goes where (three tabs per run, named `<run id>-answers`, `<run id>-lanes` and `<run id>-scores`):
    answers   one row per delivered answer line: time, lane, cell, question id, repetition, status, the question text, the answer (without the
              model's own note), the model's note, the sources (title and address, cited ones marked *), the search queries, searches logged /
              billed, seconds, cost, tokens, flags, trace id. Cells are cut at 49,000 characters (the sheet's limit is 50,000); the full text
              is always in answers.jsonl. Everything is sent as RAW values, so an answer that starts with "=" stays text.
    lanes     one row per lane: planned, answered, failed, left, average seconds, cost, last answer, state; a total row; run id and mode.
              It shows the CURRENT session: a later session of the same run (for example the three MeatCODE cells, run on another network
              than the ten model cells) replaces it, while the answers tab keeps every answer of every session, without doubles.
    scores    (D47b) one row per answer and parameter: cell, question id, repetition, parameter, score, verdict (scored / N/A / not scorable /
              judge failed), why there is no score, the judge's note, trace id; then one ST-S6 row per question and cell. It is written ONCE, as
              the last step of `full_run score` (or by `sync`), from scoring/scores.jsonl and consistency.jsonl, so it is complete or absent:
              nothing is scored live per answer. The tab is cleared and refilled each time, so a second push never doubles a row.
D62 (Lior, 21 Dec: the sheet should show what the JUDGE saw and decided): the answers tab has eleven more columns at the right end (question type, the
answer as the judge reads it with its [n] markers, how many markers and which sources they cite, the model name the vendor returned, the stop reason, a
zero-search flag, the re-asks, the settings, the word counts) and its source list is numbered with the same [n]; the tab is rewritten SORTED when the
answers stage ends (question, cell, repetition) and by `sync`. The scores tab has the per-pass scores, the graded value, the units judged, the marks and the
agreement of the passes. Three more tabs, written with the scores (the end of the score stage) or by `sync`: `<run id>-judge-setup` (one row per setting
of the judge: model, effort, passes, token limits, recipes, weights version, prompt, question and file hashes), `<run id>-cells` (one row per cell), `<run id>-models` (D91: one row per model, its levels averaged, with the total averaged score), `<run id>-test3` (D105: the third test, benchmark/test3.py, numbers only; written only when `<run>/test3/test3.json` exists; NOT part of the models tab's total averaged score) and
`<run id>-references` (one row per frozen reference item: the pooled key points and conditions, the persona flags, the question parts, the must-not-include
entries; D64: with the full text, a note row says who may see the sheet; BENCHMARK_SHEET_REFERENCE_TEXT=0 leaves the text out).
D104 (Lior, 22 Dec: "make sure we can trace the exact sources the models retrieved, by link or name"): ONE more answers-tab column at the right end, "sources retrieved
(name | link)": one line per DISTINCT source, `[n] name | real link | found by search q<k> | cited` (or `retrieved only`). [n] is the judge's number (a page the vendor listed
twice is one line with both numbers), q<k> is the line of the "search queries" column (q1 = the first), the name is the title, else the domain, else the DOI. A Google
redirect link the adapter followed shows the real page address; one it could not follow says "redirect not resolved (recorded: ...)". A Google answer says "Google lists
cited pages only", a calibration answer "no retrieval tool (answered from the model alone)". An older answers tab only gains the header cell (widen_header); rows already
there are rebuilt by `sync`.
What is NOT sent: the shared prompt (persona), raw vendor JSON, keys, the Oracle's token or address.

THREE SHEETS (D81, D86, D103; Lior 22 Dec 2026). The ANSWERS sheet (BENCHMARK_SHEET_ID, "BM") receives the LIVE tabs: `<run id>-answers` and `<run id>-lanes`
(`LIVE_TABS`), written while the lanes answer and by `sync_run`. The JUDGE sheet (BENCHMARK_JUDGE_SHEET_ID, "Judge - BM") receives every other tab: scores, by-cell,
judge-setup, references, judge-comparison and any kind added later. The RESULTS sheet (BENCHMARK_SCORES_SHEET_ID, "BM - Scores") receives ONLY `<run id>-parameters`,
`<run id>-cells`, (D91) `<run id>-models` (the total averaged score per model) and (D105) `<run id>-test3` (the third test, benchmark/test3.py; it is NOT part of the models
tab's total averaged score) (`RESULTS_TABS`). All three use the same key file, so each must be shared with the
service account. The routing is in ONE place, `route()`: a tab goes to the results sheet only if its kind is named in RESULTS_TABS, to the answers sheet only if its
kind is named in LIVE_TABS, and everything else goes to the judge sheet, so a tab kind added later can never slip into the answers or the results sheet.
Settings left unset fall back, so nothing breaks: no BENCHMARK_JUDGE_SHEET_ID: the judge tabs go to the answers sheet (as before D103); no BENCHMARK_SCORES_SHEET_ID (or the
same sheet as the judge tabs go to): the results tabs go with the judge tabs. `check`, the connect step and the preflight check every sheet that is set and name the
failing one in words ("answers sheet", "judge sheet", "scores sheet"), never an id.
`python3 -m benchmark.sheet_sync use-scores-sheet <address or id>` and `use-judge-sheet <address or id>` save the results and the judge sheet in the keys file (the id is never printed).

Where the secrets are: the sheet id (BENCHMARK_SHEET_ID, a long id or the whole sheet address) and the path of the service-account key file
(BENCHMARK_SHEET_KEY_FILE, default benchmark/private/google_sheets_key.json) are read from the environment; the key file lives under private/,
which is never published. The key signs a short-lived request (RS256, with the system's `openssl`, so no package is needed); Google answers with a
token that is kept in memory for about an hour. The token goes only to sheets.googleapis.com, the signed request only to oauth2.googleapis.com,
both over https (or to a loopback address in the tests). No sheet id, key path, key text or row content is printed, logged, stored in run.json
or written to any file that is committed: terminal messages say what failed in words; run.json gets counts and a reason code only; the small
state file `sheet_state.json` (in the run folder under data/, git-ignored) holds a hash of the sheet id and the keys of the rows already sent.

Setup (Lior, once, about ten minutes): see the README section "The live sheet".
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import quote, urlencode, urlsplit

from . import answer_record, answer_store, cite_view, model_note
from .redact import redact
from .vendor_http import LOOPBACK, VendorError, VendorHTTP, error_text

REPO = Path(__file__).resolve().parent.parent
SHEETS_HOST = "sheets.googleapis.com"
TOKEN_HOST = "oauth2.googleapis.com"
DEFAULT_API_BASE = "https://" + SHEETS_HOST
DEFAULT_TOKEN_URL = "https://" + TOKEN_HOST + "/token"
SCOPE = "https://www.googleapis.com/auth/spreadsheets"
ENV_ID, ENV_KEY_FILE = "BENCHMARK_SHEET_ID", "BENCHMARK_SHEET_KEY_FILE"
ENV_SCORES_ID = "BENCHMARK_SCORES_SHEET_ID"          # D81/D86: the RESULTS sheet: it receives only RESULTS_TABS (parameters, cells, models); unset: those tabs go with the judge tabs
ENV_JUDGE_ID = "BENCHMARK_JUDGE_SHEET_ID"            # D103: the JUDGE sheet: scores, by-cell, judge-setup, references, judge-comparison and any other non-live, non-results tab; unset: they go to the answers sheet
ENV_API_BASE, ENV_TOKEN_URL = "BENCHMARK_SHEET_API_BASE", "BENCHMARK_SHEET_TOKEN_URL"      # tests only: both must be loopback or the real hosts
DEFAULT_KEY_FILE = "benchmark/private/google_sheets_key.json"
CELL_LIMIT = 49_000
CUT_MARK = " ... [cut here, the full text is in answers.jsonl]"
REQUEST_BYTES = 2_000_000
STATE_FILE = "sheet_state.json"
RESORT_WAIT_S = 240.0                                    # D62: how long close() waits for the sorted rewrite of the answers tab
FATAL = {"config", "bad_key", "forbidden", "not_found"}          # retrying cannot help; stop pushing and say why
RESULTS_TABS = ("parameters", "cells", "models", "test3")       # D86 (Lior, 21 Dec): the ONLY tab kinds the results sheet (BENCHMARK_SCORES_SHEET_ID) receives; every other tab goes to the Judge sheet. D91: + the models table (the total averaged score per model), a results view. D105 (Lior, 22 Dec): + test3, the third test (benchmark/test3.py), its own tab; it is NOT part of the models tab's total averaged score


LIVE_TABS = ("answers", "lanes")                       # D103 (Lior, 22 Dec): the ONLY tab kinds the answers sheet (BENCHMARK_SHEET_ID) receives once there is a judge sheet; written while the lanes answer


def results_tabs_words() -> str:
    """The results tab kinds in words for a plan or a message: 'parameters, cells, models and test3' (always read from RESULTS_TABS, never typed twice)."""
    return ", ".join(RESULTS_TABS[:-1]) + (" and " if len(RESULTS_TABS) > 1 else "") + RESULTS_TABS[-1]


def route(kind: str, live_client: Any, judge_client: Any = None, results_client: Any = None) -> Any:
    """D103: THE place that decides which sheet a tab goes to. The kinds in RESULTS_TABS go to the results client (when there is one), the kinds in LIVE_TABS to the live
    (answers) client, and EVERY OTHER kind to the judge client (when there is one). A missing judge client falls back to the live client (the setting is unset: as before D103) and a missing
    results client to the judge destination. A tab kind that is not listed can therefore never reach the live or the results sheet while a judge sheet is set."""
    if kind in RESULTS_TABS:
        return results_client if results_client is not None else (judge_client if judge_client is not None else live_client)
    if kind in LIVE_TABS:
        return live_client
    return judge_client if judge_client is not None else live_client

ANSWER_HEADER = ["delivered (UTC)", "lane", "cell", "question id", "rep", "status", "question", "answer", "model's note", "sources",
                 "source list (* = cited)", "search queries", "searches logged / billed", "seconds", "cost USD", "tokens in", "tokens out",
                 "flags", "trace id",
                 # D59: appended at the RIGHT end, so a tab written before keeps its columns where they were (ensure_tab adds the new header cells)
                 "thinking tokens", "cached tokens read", "tool version", "citations", "prompt hash (first 12)",
                 # D62: what the judge reads and what the vendor reported, appended again at the right end. The "answer" column above is the raw text; the
                 # judge reads the next one (the [n] markers put in, the model's own note cut off), and the source list above carries the same numbers.
                 "question type", "answer as the judge reads it ([n] markers)", "markers", "sources cited ([n])", "model returned", "stop reason",
                 "zero searches", "re-asks", "settings", "answer words", "note words",
                 # D104 (Lior, 22 Dec): the exact sources each cell retrieved, by name and link, one line per distinct source; at the right end so older tabs only gain a header cell
                 "sources retrieved (name | link)"]
LANE_HEADER = ["lane", "planned", "answered", "failed", "left", "avg seconds", "cost USD", "last answer (UTC)", "state"]
SCORE_HEADER = ["cell", "question id", "rep", "parameter", "score", "verdict", "why there is no score", "judge's note", "trace id",
                # D62: appended at the right end: what each of the judge's passes said, and how far they agreed
                "question type", "recipe shape", "pass 1 (forward)", "pass 2 (reversed)", "pass 3 (shuffled)", "graded %", "units judged", "flags",
                "agreement of the passes"]
REFERENCE_HEADER = ["question id", "kind", "item id", "used by", "text", "words", "weight", "cells behind it", "stable", "file hash (first 12)"]
SETUP_HEADER = ["setting", "value", "note"]
CELLS_HEADER = ["cell", "answers", "scored answers", "cut off", "re-asked", "answers with zero searches", "zero-search rate %", "mean seconds", "cost USD", "Test 1 index",
                "Test 2 index", "graded view (Test 2)", "without pass/fail (Test 2)", "rank Test 1", "rank Test 2", "parameters with a score",
                "parameters N/A", "parameters not scorable", "judge marks (answer-parameters)", "answers with no corpus evidence", "of which used_fallback", "keyword condensing (answers)",
                "keyword terms frozen from", "calibration"]    # D66/D68: the three before the last two are MeatCODE classic cells only; D82: the frozen label (classic cells) and the calibration flag
MODELS_HEADER = ["model", "levels (cells)", "answers", "scored answers", "Test 1 index", "Test 2 index", "graded view (Test 2)", "without pass/fail (Test 2)",
                 "total averaged score", "rank (total averaged score)", "best level (Test 2)", "cost USD", "mean seconds", "note"]      # D91: one row per MODEL, its levels averaged
DEFAULT_GRID_COLUMNS = 26                                # a new tab of Google Sheets has columns A to Z; D62: the answers tab is wider, so a tab is made wide enough
CLASS_TYPES = {"answerable": "AP", "trap": "TRAP"}       # the same map as score_run.CLASS_TYPES (a test keeps them equal; score_run is not imported here)
VENDOR_ORDER = ("meatcode", "anthropic", "openai", "google")                       # D62: the order of the cells in a sorted tab: MeatCODE first, then the models
MODEL_ORDER = ("classic-full", "classic-partial", "graph", "sonnet", "opus", "gpt", "carbon", "hydrogen", "helium")
LEVEL_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
SETTINGS_SKIP = {"persona_sha256", "report_schema"}
SETTINGS_TEXTY = ("persona", "system", "prompt", "instruction")     # a setting with one of these in its name could hold prompt text: never shown
SETTINGS_MAX_CHARS = 60
REFERENCE_TEXT_ENV = "BENCHMARK_SHEET_REFERENCE_TEXT"     # D62: "1" puts the frozen reference TEXT into the references tab (off until Lior decides)
KIND_RECIPE = {"claim": "QN-S1", "condition": "QN-B5", "detail": "QL-B5", "term": "ST-S5", "part": "QL-S2", "must_not_include": "QN-B3"}
JUDGE_COMPARISON_HEADER = ["measure", "judge A", "judge B"]      # D53: the Flash-versus-Pro table of smoke test 2 (numbers only), a display copy
VERDICT_WORDS = {"scored": "scored", "na": "N/A (nothing to score)", "unscorable": "not scorable", "failed": "judge failed", "error": "error"}
GROUP_REP = "all reps"                                   # the ST-S6 row of a question and cell covers every repetition


class SheetError(Exception):
    """`kind` is a short code (config, bad_key, forbidden, not_found, rate_limited, server, network, other); `message` is plain words, no secret."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind, self.message = kind, message


# ================================================================================================================ configuration
@dataclass(frozen=True)
class SheetConfig:
    sheet_id: str
    key_file: Path
    api_base: str = DEFAULT_API_BASE
    token_url: str = DEFAULT_TOKEN_URL

    def __repr__(self) -> str:                               # never show the id or the path by accident
        return "SheetConfig(<hidden>)"


def parse_sheet_id(text: str, name: str = ENV_ID) -> str:
    """The id, or the whole address of the sheet (https://docs.google.com/spreadsheets/d/<id>/edit...). `name` is the setting the message names."""
    text = (text or "").strip()
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", text)
    sid = m.group(1) if m else text
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,120}", sid):
        raise SheetError("config", "%s does not look like a sheet id: use the long part of the sheet's address between /d/ and /edit." % name)
    return sid


def _config_for(env: dict[str, str], repo: Path, id_name: str) -> Optional[SheetConfig]:
    raw = (env.get(id_name) or "").strip()
    if not raw:
        return None
    sid = parse_sheet_id(raw, id_name)
    key = Path((env.get(ENV_KEY_FILE) or "").strip() or DEFAULT_KEY_FILE).expanduser()
    key = key if key.is_absolute() else repo / key
    if not key.is_file():
        raise SheetError("config", "the service-account key file is missing: put it where %s points (default %s), or unset %s." % (
            ENV_KEY_FILE, DEFAULT_KEY_FILE, id_name))
    return SheetConfig(sid, key, (env.get(ENV_API_BASE) or DEFAULT_API_BASE).rstrip("/"), env.get(ENV_TOKEN_URL) or DEFAULT_TOKEN_URL)


def config_from_env(env: Optional[dict[str, str]] = None, repo: Optional[Path] = None) -> Optional[SheetConfig]:
    """None when no sheet is configured (the run simply has no live sheet). Raises SheetError when it is configured but cannot work."""
    return _config_for(os.environ if env is None else env, repo or REPO, ENV_ID)


def scores_config_from_env(env: Optional[dict[str, str]] = None, repo: Optional[Path] = None) -> Optional[SheetConfig]:
    """D81/D86: the RESULTS sheet: BENCHMARK_SCORES_SHEET_ID when it is set, else the same sheet as the answers (`config_from_env`). It receives only the tabs named in
    RESULTS_TABS (see `route`); every other tab goes to the sheet of `config_from_env`. The key file and the API settings are the same for both."""
    env = os.environ if env is None else env
    if (env.get(ENV_SCORES_ID) or "").strip():
        return _config_for(env, repo or REPO, ENV_SCORES_ID)
    return judge_config_from_env(env, repo)


def judge_config_from_env(env: Optional[dict[str, str]] = None, repo: Optional[Path] = None) -> Optional[SheetConfig]:
    """D103: the JUDGE sheet: BENCHMARK_JUDGE_SHEET_ID when it is set, else the answers sheet (`config_from_env`), so a keys file with no judge line behaves as before D103. It receives every
    tab that is neither a live tab nor a results tab (see `route`). The key file and the API settings are the same for all three sheets."""
    env = os.environ if env is None else env
    if (env.get(ENV_JUDGE_ID) or "").strip():
        return _config_for(env, repo or REPO, ENV_JUDGE_ID)
    return config_from_env(env, repo)


def _same_sheet(a: str, b: str, name_a: str, name_b: str) -> bool:
    try:
        return bool(a) and bool(b) and parse_sheet_id(a, name_a) == parse_sheet_id(b, name_b)
    except SheetError:
        return False


def judge_sheet_state(env: Optional[dict[str, str]] = None) -> str:
    """D103: `separate` (a judge sheet other than the answers sheet is set), `same` (the judge tabs go to the answers sheet) or `none` (no sheet at all). Names no id."""
    env = os.environ if env is None else env
    live, judge = (env.get(ENV_ID) or "").strip(), (env.get(ENV_JUDGE_ID) or "").strip()
    if judge:
        return "same" if _same_sheet(judge, live, ENV_JUDGE_ID, ENV_ID) else "separate"
    return "same" if live else "none"


def scores_sheet_state(env: Optional[dict[str, str]] = None) -> str:
    """D81/D103: `separate` (a results sheet other than the one the judge tabs go to is set), `same` (the results tabs go with the judge tabs) or `none` (no sheet at all). The sheet the
    judge tabs go to is the judge sheet when one is set, else the answers sheet. Names no id."""
    env = os.environ if env is None else env
    dest = (env.get(ENV_JUDGE_ID) or "").strip() or (env.get(ENV_ID) or "").strip()
    scores = (env.get(ENV_SCORES_ID) or "").strip()
    if scores:
        return "same" if _same_sheet(scores, dest, ENV_SCORES_ID, ENV_JUDGE_ID) else "separate"
    return "same" if dest else "none"


def _check_url(url: str, host: str) -> tuple[str, str, int, str]:
    parts = urlsplit(url)
    h = parts.hostname or ""
    if not ((parts.scheme == "https" and h == host) or (parts.scheme == "http" and h in LOOPBACK)):
        raise SheetError("config", "a Google credential is only sent to https://%s (or a loopback address in tests)." % host)
    return parts.scheme, h, parts.port or (443 if parts.scheme == "https" else 80), parts.path or "/"


# ======================================================================================================== the service-account key
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def sign_rs256(pem: str, data: bytes) -> bytes:
    """RS256 with the system's openssl. The key is written to a private temporary file (mode 600, its own folder) for the one call and removed."""
    with tempfile.TemporaryDirectory(prefix="sheetkey-") as tmp:
        path = os.path.join(tmp, "k")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(pem)
        try:
            proc = subprocess.run(["openssl", "dgst", "-sha256", "-sign", path], input=data, capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            raise SheetError("config", "openssl could not be run to sign the request.") from None
    if proc.returncode != 0 or not proc.stdout:
        raise SheetError("bad_key", "the key file could not sign a request: is it the service-account key (JSON) downloaded from Google?")
    return proc.stdout


class ServiceAccountAuth:
    """Turns the key file into a bearer token (cached in memory, refreshed shortly before it ends). The key text never leaves this object."""

    def __init__(self, cfg: SheetConfig, *, now: Callable[[], float] = time.time):
        self._now = now
        self._token_url = cfg.token_url
        _check_url(self._token_url, TOKEN_HOST)
        oauth_client = False
        try:
            if cfg.key_file.stat().st_size > 20_000:
                raise ValueError
            data = json.loads(cfg.key_file.read_text(encoding="utf-8"))
            oauth_client = isinstance(data, dict) and ("web" in data or "installed" in data)   # the file of an OAuth client ID, a different credential
            self.email = str(data["client_email"])
            self._pem = str(data["private_key"])
            if data.get("type", "service_account") != "service_account" or "@" not in self.email or not self._pem.strip():
                raise ValueError
        except (OSError, ValueError, KeyError, TypeError):
            if oauth_client:
                raise SheetError("config", "the key file is an OAuth client file (it starts with \"web\" or \"installed\"), which is a different credential. "
                                           "Create a SERVICE ACCOUNT and download its JSON key instead (README, \"The live sheet\", step 3).") from None
            raise SheetError("config", "the key file is not a Google service-account key (a JSON file with client_email and private_key).") from None
        self._token: Optional[str] = None
        self._expires = 0.0

    def __repr__(self) -> str:
        return "ServiceAccountAuth(<hidden>)"

    def invalidate(self) -> None:
        self._token, self._expires = None, 0.0

    def token(self) -> str:
        if self._token and self._now() < self._expires - 120:
            return self._token
        iat = int(self._now())
        head = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        claims = _b64url(json.dumps({"iss": self.email, "scope": SCOPE, "aud": self._token_url, "iat": iat, "exp": iat + 3600}).encode())
        signing_input = "%s.%s" % (head, claims)
        assertion = "%s.%s" % (signing_input, _b64url(sign_rs256(self._pem, signing_input.encode("ascii"))))
        status, text = self._post_form({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion})
        try:
            body = json.loads(text)
        except ValueError:
            body = {}
        if status != 200 or not body.get("access_token"):
            why = redact(str(body.get("error_description") or body.get("error") or "")[:160])
            raise SheetError("bad_key", "Google did not accept the service-account key (HTTP %s%s)." % (status, ": " + why if why else ""))
        self._token = str(body["access_token"])
        self._expires = self._now() + float(body.get("expires_in") or 3600)
        return self._token

    def _post_form(self, fields: dict[str, str]) -> tuple[int, str]:
        scheme, host, port, path = _check_url(self._token_url, TOKEN_HOST)
        conn: http.client.HTTPConnection = (http.client.HTTPSConnection(host, port, timeout=30) if scheme == "https"
                                            else http.client.HTTPConnection(host, port, timeout=30))
        try:
            try:
                conn.request("POST", path, urlencode(fields), {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json",
                                                                "User-Agent": "benchmark-runner/1"})
                resp = conn.getresponse()
                return resp.status, resp.read().decode("utf-8", "replace")
            except TimeoutError:
                raise SheetError("network", "Google's sign-in did not answer in time.") from None
            except (http.client.HTTPException, OSError) as exc:
                raise SheetError("network", "Google's sign-in could not be reached (%s)." % type(exc).__name__) from None
        finally:
            conn.close()


# ============================================================================================================== the Sheets client
def a1(tab: str, cell: str = "A1") -> str:
    return "'%s'!%s" % (tab.replace("'", "''"), cell)


def col_letter(n: int) -> str:
    """1 -> A, 26 -> Z, 27 -> AA, 35 -> AI."""
    out = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def tab_name(run_id: str, kind: str) -> str:
    return (re.sub(r"[\[\]*?:/\\]", "-", run_id)[:90] or "run") + "-" + kind


class SheetClient:
    def __init__(self, cfg: SheetConfig, auth: ServiceAccountAuth, *, sleep: Callable[[float], None] = time.sleep, attempts: int = 5):
        self.cfg, self.auth, self._sleep, self._attempts = cfg, auth, sleep, attempts
        try:
            VendorHTTP(cfg.api_base, SHEETS_HOST, {})             # refuses a wrong host before any token is made
        except VendorError:
            raise SheetError("config", "the token is only sent to https://%s (or a loopback address in tests)." % SHEETS_HOST) from None

    def _scrub(self, text: str) -> str:
        return redact(str(text).replace(self.cfg.sheet_id, "<sheet>").replace(str(self.cfg.key_file), "<key file>"))

    def _call(self, method: str, path: str, body: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        last = ("network", "no answer")
        refreshed = False
        for attempt in range(self._attempts):
            try:
                http = VendorHTTP(self.cfg.api_base, SHEETS_HOST, {"Authorization": "Bearer " + self.auth.token()})
                if method == "GET":
                    status, headers, text = http.get(path, timeout=60)
                else:
                    status, headers, text, _ = http.post(path, body or {}, timeout=120)
            except SheetError as exc:
                if exc.kind != "network":
                    raise
                last = (exc.kind, exc.message)
                self._sleep(min(2.0 ** attempt, 20.0))
                continue
            except (ConnectionError, TimeoutError, VendorError) as exc:
                last = ("network", "Google Sheets could not be reached (%s)." % type(exc).__name__)
                self._sleep(min(2.0 ** attempt, 20.0))
                continue
            if status == 401 and not refreshed:
                self.auth.invalidate()
                refreshed = True
                continue
            if status == 429 or status >= 500:
                try:
                    wait = float(headers.get("retry-after", "") or 0)
                except ValueError:
                    wait = 0.0
                last = ("rate_limited" if status == 429 else "server", "Google Sheets answered HTTP %d." % status)
                self._sleep(min(max(wait, 2.0 ** attempt), 30.0))
                continue
            if status in (401, 403):
                raise SheetError("forbidden", "Google Sheets refused access (HTTP %d): share the sheet with %s as Editor, and check that the "
                                              "Sheets API is switched on for the key's project." % (status, self.auth.email))
            if status == 404:
                raise SheetError("not_found", "Google Sheets found no sheet with that id (HTTP 404): check %s." % ENV_ID)
            if status >= 400:
                raise SheetError("other", "Google Sheets refused the request (HTTP %d: %s)." % (status, self._scrub(error_text(text))))
            try:
                return json.loads(text) if text.strip() else {}
            except ValueError:
                raise SheetError("other", "Google Sheets sent a reply that is not JSON.") from None
        raise SheetError(last[0], "%s Gave up after %d tries." % (last[1], self._attempts))

    @property
    def _base(self) -> str:
        return "/v4/spreadsheets/" + self.cfg.sheet_id

    def tabs(self) -> dict[str, int]:
        meta = self._call("GET", self._base + "?fields=sheets.properties(sheetId,title)")
        return {str(s["properties"]["title"]): int(s["properties"]["sheetId"]) for s in meta.get("sheets", [])}

    def grid(self, title: str) -> tuple[int, int]:
        """-> (the tab's sheet id, its number of columns); (-1, 0) when the tab does not exist."""
        meta = self._call("GET", self._base + "?fields=sheets.properties(sheetId,title,gridProperties(columnCount))")
        for sh in meta.get("sheets", []):
            if str(sh["properties"]["title"]) == title:
                return int(sh["properties"]["sheetId"]), int((sh["properties"].get("gridProperties") or {}).get("columnCount") or DEFAULT_GRID_COLUMNS)
        return -1, 0

    def ensure_columns(self, title: str, needed: int) -> None:
        """D62: widen a tab's grid to `needed` columns (an answers tab made before the columns were added has 26)."""
        sid, have = self.grid(title)
        if sid >= 0 and have < needed:
            self._call("POST", self._base + ":batchUpdate", {"requests": [{"appendDimension": {"sheetId": sid, "dimension": "COLUMNS", "length": needed - have}}]})

    def check(self) -> str:
        """Free: proves the key is accepted and the sheet is reachable. Returns the number of tabs as text (never the title)."""
        return "%d tab(s)" % len(self.tabs())

    def ensure_tab(self, title: str, header: list[str]) -> bool:
        """Create the tab with a bold, frozen header row if it does not exist. True if it was created."""
        if title in self.tabs():
            self.widen_header(title, header)
            return False
        reply = self._call("POST", self._base + ":batchUpdate", {"requests": [
            {"addSheet": {"properties": {"title": title, "gridProperties": {"frozenRowCount": 1, "columnCount": max(DEFAULT_GRID_COLUMNS, len(header))}}}}]})
        sid = reply["replies"][0]["addSheet"]["properties"]["sheetId"]
        self._call("POST", self._base + ":batchUpdate", {"requests": [
            {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 0, "endRowIndex": 1},
                            "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}}, "fields": "userEnteredFormat.textFormat.bold"}},
            {"repeatCell": {"range": {"sheetId": sid}, "cell": {"userEnteredFormat": {"wrapStrategy": "CLIP"}},
                            "fields": "userEnteredFormat.wrapStrategy"}}]})
        self.write(title, [header])
        return True

    def widen_header(self, title: str, header: list[str]) -> bool:
        """D59: a tab made before columns were appended at the right end has a shorter header. When its header cells are exactly the first ones of the new
        header, write the whole new header row (the rows below are never touched); a tab whose header differs in any other way is left as it is."""
        reply = self._call("GET", self._base + "/values/%s" % quote(a1(title, "A1:AZ1"), safe=""))
        have = (reply.get("values") or [[]])[0]
        if have and len(have) < len(header) and list(have) == list(header[:len(have)]):
            self.ensure_columns(title, len(header))                  # D62: the new header may be wider than the tab's grid
            self.write(title, [header])
            return True
        return False

    def write(self, tab: str, rows: list[list[Any]], cell: str = "A1") -> None:
        self._call("POST", self._base + "/values:batchUpdate",
                   {"valueInputOption": "RAW", "data": [{"range": a1(tab, cell), "values": rows}]})

    def append(self, tab: str, rows: list[list[Any]]) -> None:
        self._call("POST", self._base + "/values/%s:append?valueInputOption=RAW&insertDataOption=INSERT_ROWS" % quote(a1(tab), safe=""),
                   {"values": rows})

    def clear_below_header(self, tab: str) -> None:
        _, cols = self.grid(tab)                                      # D62: clear to the tab's real width, so a column beyond Z is cleared too
        self._call("POST", self._base + "/values/%s:clear" % quote(a1(tab, "A2:%s" % col_letter(max(cols, DEFAULT_GRID_COLUMNS))), safe=""), {})


# ==================================================================================================================== the rows
def _cell(value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return "" if value is None else str(value)
    if isinstance(value, (int, float)):
        return value
    text = str(value).replace("\x00", "")
    return text if len(text) <= CELL_LIMIT else text[:CELL_LIMIT - len(CUT_MARK)] + CUT_MARK


def judge_view(rec: dict[str, Any]) -> str:
    """D62: the answer exactly as the judge reads it (score_run.inputs_for): the [n] markers put in at the cited spans, the model's own note cut off.
    A record the view cannot be made for falls back to the answer without its note: a row is never lost for it."""
    try:
        return model_note.body(cite_view.marked_text(rec))
    except Exception:
        return model_note.body(str(rec.get("answer_text") or ""))


def settings_text(settings: Any) -> str:
    """D62: the settings an answer was asked with as one short line: every setting that is a short word or number, as `name=value`."""
    if not isinstance(settings, dict):
        return ""
    parts = []
    for name, value in settings.items():
        if name in SETTINGS_SKIP or any(w in str(name).lower() for w in SETTINGS_TEXTY) or value is None or isinstance(value, (dict, list, tuple)):
            continue
        text = str(value)
        if len(text) <= SETTINGS_MAX_CHARS:
            parts.append("%s=%s" % (str(name).replace("_", " "), text))
    return "; ".join(parts)


def zero_search_text(rec: dict[str, Any]) -> str:
    """D62: YES when a search-capable cell answered without one search (the answer then rests on the model alone); n/a for the MeatCODE cells."""
    if rec.get("arm") in ("meatcode", answer_record.CALIBRATION_ARM):          # D82: the calibration cell has no search tool by design
        return "n/a"
    return "YES" if rec.get("zero_search") else "no"


REDIRECT_HOST = "vertexaisearch.cloud.google.com"             # D104: Google's grounding redirect host (google_adapter.REDIRECT_HOST; not imported, so this file stays adapter-free)


def _is_redirect(url: str) -> bool:
    try:
        return (urlsplit(url or "").hostname or "").lower() == REDIRECT_HOST
    except ValueError:
        return False


def source_name(src: dict[str, Any]) -> str:
    """D104: the name of a source: its title, else its domain, else its DOI, else 'untitled'."""
    for key in ("title", "domain", "doi"):
        text = str(src.get(key) or "").strip()
        if text:
            return text
    return "untitled"


def source_searches(src: dict[str, Any]) -> list[int]:
    """D104: every search (0-based) that returned the source: `query_indices` when the adapter set it, else the single `query_index` (older records)."""
    found = {i for i in (src.get("query_indices") or []) if isinstance(i, int)}
    if not found and isinstance(src.get("query_index"), int):
        found = {src["query_index"]}
    return sorted(found)


def retrieved_sources_text(rec: dict[str, Any]) -> str:
    """D104 (Lior, 22 Dec: "make sure we can trace the exact sources the models retrieved, by link or name"): the sources of one answer as text, one line per DISTINCT
    source (a page that several searches returned, or that the vendor listed twice, is one line): `[n] name | link | found by search q<k> | cited` or `retrieved only`.
    [n] is the number the judge's view carries (cite_view.source_numbers; one line may carry two numbers); q<k> is the line of the "search queries" column (q1 =
    the first). The link is the real page address; a Google redirect that could not be followed says so. Words, never an id. A cell with no retrieval tool says
    so; a Google answer says Google lists cited pages only."""
    arm, vendor = rec.get("arm"), rec.get("vendor")
    if arm == answer_record.CALIBRATION_ARM:                       # D82: the calibration cell has no search tool by design
        return "no retrieval tool (answered from the model alone)"
    sources = [s for s in (rec.get("sources") or []) if isinstance(s, dict)]
    google_note = "Google lists cited pages only"
    if not sources:
        return "none retrieved%s" % (" (the model ran no search)" if rec.get("zero_search") else "") + ("; %s" % google_note if vendor == "google" else "")
    numbers = cite_view.source_numbers(rec)
    merged: dict[str, dict[str, Any]] = {}                          # one entry per distinct real link, in the vendor's order
    for i, src in enumerate(rec.get("sources") or []):
        if not isinstance(src, dict):
            continue
        url = str(src.get("url") or "")
        real = str(src.get("resolved_url") or "") or url
        key = real or "no link:%d" % i
        entry = merged.setdefault(key, {"nums": [], "src": src, "searches": set(), "cited": False, "redirect": False})
        entry["nums"].append(numbers[i] if i < len(numbers) else str(i + 1))
        entry["searches"].update(source_searches(src))
        entry["cited"] = entry["cited"] or bool(src.get("cited"))
        entry["redirect"] = entry["redirect"] or (_is_redirect(real))
        if not str(entry["src"].get("title") or "").strip() and str(src.get("title") or "").strip():
            entry["src"] = src
    lines = ["(%s)" % google_note] if vendor == "google" else []
    for real, e in merged.items():
        if e["redirect"]:
            link = "redirect not resolved (recorded: %s)" % real
        else:
            link = real if not real.startswith("no link:") else "no link recorded"
        found = ("found by search %s" % ", ".join("q%d" % (k + 1) for k in sorted(e["searches"]))) if e["searches"] else "search not recorded"
        lines.append("[%s] %s | %s | %s | %s" % (", ".join(e["nums"]), source_name(e["src"]), link, found, "cited" if e["cited"] else "retrieved only"))
    return "\n".join(lines)


def answer_row(rec: dict[str, Any], *, lane: str = "", question: str = "", at: str = "", qtype: str = "") -> list[Any]:
    text = rec.get("answer_text") or ""
    sources = rec.get("sources") or []
    numbers = cite_view.source_numbers(rec)                 # D62: the number each source carries in the judge's view: [n] before the title
    listing = "\n".join("[%s] %s%s: %s" % (numbers[i], "* " if s.get("cited") else "", s.get("title") or s.get("domain") or "", s.get("url") or "")
                        for i, s in enumerate(sources) if isinstance(s, dict))
    queries = "\n".join(str(q.get("query") if isinstance(q, dict) else q) for q in (rec.get("queries") or []))
    usage, cost = rec.get("usage") or {}, rec.get("cost_usd") or {}
    flags = ["LEAK %s" % (f if isinstance(f, str) else json.dumps(f, sort_keys=True)) for f in (rec.get("leak_flags") or [])]
    flags += [str(n) for n in (rec.get("notes") or [])] + ["ERROR %s" % e for e in (rec.get("errors") or [])]
    if rec.get("status") == "truncated":                 # D56: a cut-off answer is asked once more; if it is cut off again it counts, scored on its partial text
        flags.append("CUT OFF at the output cap (asked %s time(s))" % (rec.get("asks") or 1))
    billed = rec.get("search_count_billed")
    row = [at, lane, rec.get("cell_id", ""), rec.get("question_id", ""), rec.get("repetition", ""), rec.get("status", ""), question,
           model_note.body(text), model_note.note_of(text) or "", len(sources), listing, queries,
           "%s / %s" % (rec.get("search_count_logged", 0), "?" if billed is None else billed),
           round(float(rec.get("latency_s") or 0.0), 1), round(float(cost.get("total") or 0.0), 4),
           int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0), "; ".join(flags), rec.get("trace_id", "")]
    extras = answer_record.usage_extras(usage)         # D59: what the vendor reported besides input and output; blank where it reported nothing
    row += [extras.get("reasoning", ""), extras.get("cache_read_input", ""), rec.get("tool_version") or "",
            rec["citation_count"] if "citation_count" in rec else len(rec.get("citations") or []),
            (rec.get("prompt_sha256") or "")[:12]]
    judged = judge_view(rec)                                # D62
    cited_n = ", ".join(cite_view.cited_numbers(judged, numbers))
    if not cited_n and cite_view.link_count(judged):                      # cited by the links the model wrote (OpenAI): no [n] marker for the judge
        cited_n = "none: %d link(s) in the text, no [n]" % cite_view.link_count(judged)
    row += [qtype, judged, cite_view.marker_count(judged), cited_n, rec.get("model_returned") or "",
            rec.get("stop_reason") or "", zero_search_text(rec), max(0, int(rec.get("asks") or 1) - 1), settings_text(rec.get("settings")),
            model_note.words(model_note.body(text)), model_note.words(model_note.note_of(text)),
            retrieved_sources_text(rec)]                                                  # D104
    return [_cell(v) for v in row]


# ======================================================================================================== D62: sorted answers, question types
def _natural(text: Any) -> tuple[Any, ...]:
    return tuple((0, int(part)) if part.isdigit() else (1, part) for part in re.split(r"(\d+)", str(text)) if part != "")


def cell_rank(cell_id: str) -> tuple[Any, ...]:
    """The place of a cell in a sorted tab: the MeatCODE cells first (classic full, classic partial, graph), then the models in the order of the plan
    (Sonnet, Opus, GPT, Gemini Carbon, Hydrogen), low before high. A cell the lists do not know goes after the known ones, in name order."""
    parts = str(cell_id).split(":")
    vendor, model, level = (parts[1] if len(parts) > 1 else ""), (parts[2] if len(parts) > 2 else str(cell_id)), (parts[3] if len(parts) > 3 else "")
    return (VENDOR_ORDER.index(vendor) if vendor in VENDOR_ORDER else len(VENDOR_ORDER),
            next((i for i, name in enumerate(MODEL_ORDER) if name in model), len(MODEL_ORDER)), model,
            LEVEL_ORDER.index(level) if level in LEVEL_ORDER else len(LEVEL_ORDER), str(cell_id))


def answer_sort_key(rec: dict[str, Any], order: Optional[list[str]] = None) -> tuple[Any, ...]:
    """question (the questions file's order when given, else the ids in natural order), then cell, then repetition, then the time it was asked."""
    qid = str(rec.get("question_id"))
    known = list(order or [])
    q = (known.index(qid), ()) if qid in known else (len(known), _natural(qid))
    return (q, cell_rank(str(rec.get("cell_id"))), _rep_order(rec.get("repetition")), str(rec.get("started_at")))


def question_types(rows: dict[str, dict[str, Any]]) -> dict[str, str]:
    """{question id: "AP" or "AP / MECH"} from the questions file's rows (`types` [primary, secondary], else `class`: answerable -> AP, trap -> TRAP; the
    same rule as score_run.load_types). A row with neither has no type here: the cell stays blank rather than guess."""
    out: dict[str, str] = {}
    for qid, row in rows.items():
        given = row.get("types")
        if given:
            out[str(qid)] = " / ".join(str(t) for t in list(given)[:2] if t)
        elif row.get("class"):
            out[str(qid)] = CLASS_TYPES.get(str(row["class"]).lower(), "AP")
    return out


def answer_items(rows: list[dict[str, Any]], *, lane_of: Optional[dict[str, str]] = None, questions: Optional[dict[str, str]] = None,
                 qtypes: Optional[dict[str, str]] = None, order: Optional[list[str]] = None, at_of: Optional[dict[str, str]] = None
                 ) -> list[tuple[str, list[Any]]]:
    """[(row key, row)] for the answers tab, SORTED (D62): question, cell, repetition. `at_of` holds the time each row was delivered, when the live sheet
    knew it (the state file); a row it does not know gets the time the answer was asked."""
    lane_of, questions, qtypes, at_of = lane_of or {}, questions or {}, qtypes or {}, at_of or {}
    out = []
    for r in sorted(rows, key=lambda r: answer_sort_key(r, order)):
        key = row_key(r)
        qid = str(r.get("question_id"))
        out.append((key, answer_row(r, lane=lane_of.get(str(r.get("trace_id")), ""), question=questions.get(qid, ""),
                                    at=at_of.get(key) or str(r.get("started_at") or ""), qtype=qtypes.get(qid, ""))))
    return out


def row_key(rec: dict[str, Any]) -> str:
    return "%s|%s" % (rec.get("trace_id", ""), rec.get("started_at", ""))


def chunks_by_size(items: list[tuple[str, list[Any]]], limit: int = REQUEST_BYTES) -> list[list[tuple[str, list[Any]]]]:
    out: list[list[tuple[str, list[Any]]]] = []
    cur: list[tuple[str, list[Any]]] = []
    size = 0
    for item in items:
        n = len(json.dumps(item[1]))
        if cur and size + n > limit:
            out.append(cur)
            cur, size = [], 0
        cur.append(item)
        size += n
    if cur:
        out.append(cur)
    return out


def _number(value: Any) -> Any:
    """A score as a number rounded for reading, or "" (N/A, not scorable, failed)."""
    return round(float(value), 2) if isinstance(value, (int, float)) and not isinstance(value, bool) else ""


def _rep_order(rep: Any) -> int:
    try:
        return int(rep)
    except (TypeError, ValueError):
        return 0


PASS_COLUMNS = 3                                           # D51: three judge passes (forward, reversed, shuffled)


def recipe_shape(param: str) -> str:
    try:
        from . import recipes
        return str(recipes.RECIPES[param].shape)
    except Exception:
        return ""


def pass_cells(passes: Any) -> list[Any]:
    """D62: the score of each judge pass (a pass that gave no usable reply, or no score, is blank)."""
    got = list(passes) if isinstance(passes, list) else []
    return [_number(got[i]) if i < len(got) else "" for i in range(PASS_COLUMNS)]


def flags_text(flags: Any) -> str:
    """D62: the marks on one score (`single_pass`, `retried 2`, `quote_not_found 12%`, ...) as one line. They never change the score (D35)."""
    if not isinstance(flags, dict):
        return ""
    out = []
    for name, value in flags.items():
        if value is True:
            out.append(str(name))
        elif name == "quote_not_found" and isinstance(value, (int, float)) and not isinstance(value, bool):
            out.append("quote_not_found %d%%" % round(100 * value))
        elif value not in (None, False, 0):
            out.append("%s %s" % (name, value))
    return "; ".join(out)


def agreement_text(agreement: Any) -> str:
    """D62: how far the passes of one recipe agreed, in words. Numbers only: no unit text is shown (a found unit is named by a quote of the answer)."""
    if not isinstance(agreement, dict) or not agreement:
        return ""
    bits = []
    if agreement.get("passes") is not None:
        bits.append("%s pass(es)" % agreement["passes"])
    if agreement.get("units_in_all") is not None:
        bits.append("%s unit(s) in every pass: %s agree, %s two of three, %s no majority" % (
            agreement["units_in_all"], agreement.get("all_agree", 0), agreement.get("majority", 0), agreement.get("no_majority", 0)))
    if agreement.get("unit_counts"):
        bits.append("units found per pass %s" % "/".join(str(x) for x in agreement["unit_counts"]))
    if agreement.get("share_found_in_all") is not None:
        bits.append("%d%% found in all passes" % round(100 * float(agreement["share_found_in_all"])))
    if agreement.get("mean_abs_diff") is not None:
        bits.append("mean verdict gap %s" % agreement["mean_abs_diff"])
    if agreement.get("score_spread") is not None:
        bits.append("score spread %s" % agreement["score_spread"])
    if agreement.get("flipped"):
        bits.append("%d flipped" % len(agreement["flipped"]))
    if not bits:                                              # an agreement of another shape (the references, ST-S6): its plain numbers
        bits = ["%s %s" % (k, v) for k, v in agreement.items() if isinstance(v, (int, float, str)) and not isinstance(v, bool)]
    return "; ".join(bits)


def score_rows(score_lines: list[dict[str, Any]], consistency_lines: list[dict[str, Any]]) -> list[tuple[str, list[Any]]]:
    """-> [(row key, row)] for the scores tab (D47b), sorted by question, cell, repetition and the recipe order, the ST-S6 row of a question and
    cell after its answers. One row per answer and parameter from scores.jsonl (the LAST line of an answer wins, as everywhere: a re-scored
    answer replaces its older line), keyed `trace id|parameter`; one row per question and cell from consistency.jsonl, keyed `ST-S6|cell|question`.
    Free text (the reason and the judge's note) is passed through the key scrubber like every other text that leaves the Mac."""
    latest: dict[str, dict[str, Any]] = {}
    for r in score_lines:
        if r.get("trace_id"):
            latest[str(r["trace_id"])] = r
    keyed: dict[str, tuple[tuple[str, str, int, int], list[Any]]] = {}
    for trace, r in latest.items():
        cell, qid, rep = str(r.get("cell") or ""), str(r.get("question_id") or ""), r.get("repetition", "")
        at = (qid, cell, _rep_order(rep))
        if "error" in r:                                   # a recipe raised: the whole answer has one row that says so
            keyed["%s|(all)" % trace] = (at + (0,), [cell, qid, rep, "(all)", "", VERDICT_WORDS["error"], redact(str(r["error"])), "", trace,
                                                     r.get("qtype") or ""])
            continue
        scores, unscorable, notes = r.get("scores") or {}, r.get("unscorable") or {}, r.get("notes") or {}
        status = r.get("recipe_status") or {}
        passes, agree, marks = r.get("pass_scores") or {}, (r.get("checks") or {}).get("pass_agreement") or {}, r.get("flags") or {}
        graded, units = r.get("graded_scores") or {}, r.get("units") or {}
        for n, param in enumerate(dict.fromkeys([*status, *scores, *unscorable])):
            state = status.get(param) or ("unscorable" if param in unscorable else "scored" if scores.get(param) is not None else "na")
            keyed["%s|%s" % (trace, param)] = (at + (n,), [cell, qid, rep, param, _number(scores.get(param)), VERDICT_WORDS.get(state, state),
                                                          redact(str(unscorable.get(param) or "")), redact(str(notes.get(param) or "")), trace,
                                                          r.get("qtype") or "", recipe_shape(param), *pass_cells(passes.get(param)),
                                                          _number(graded.get(param)), units.get(param, ""), flags_text(marks.get(param)),
                                                          agreement_text(agree.get(param))])
    qtype_of = {str(r.get("question_id")): str(r.get("qtype") or "") for r in latest.values()}
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for r in consistency_lines:
        if r.get("cell") is not None and r.get("question_id") is not None:
            groups[(str(r["cell"]), str(r["question_id"]))] = r     # the last line of a group wins
    for (cell, qid), r in groups.items():
        state = str(r.get("status") or "")
        keyed["ST-S6|%s|%s" % (cell, qid)] = ((qid, cell, 10_000, 0), [cell, qid, GROUP_REP, "ST-S6", _number(r.get("score")), VERDICT_WORDS.get(state, state),
                                                                       redact(str(r.get("reason") or "")), redact(str(r.get("note") or "")), "",
                                                                       qtype_of.get(qid, ""), "per question and cell", *pass_cells(None), "", "",
                                                                       flags_text(r.get("flags")), agreement_text(r.get("agreement"))])
    return [(key, [_cell(v) for v in row]) for key, (_, row) in sorted(keyed.items(), key=lambda kv: kv[1][0])]


def read_state(run_dir: Path, id_hash: str) -> tuple[set[str], dict[str, str]]:
    """The small state file of the live sheet: the keys of the rows already sent and (D62) the time each was delivered. A file written for another sheet
    (another id hash) counts as empty."""
    try:
        st = json.loads((Path(run_dir) / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set(), {}
    if not isinstance(st, dict) or st.get("sheet") != id_hash or not isinstance(st.get("pushed"), list):
        return set(), {}
    at = st.get("at")
    return {str(k) for k in st["pushed"]}, ({str(k): str(v) for k, v in at.items()} if isinstance(at, dict) else {})


def write_state(run_dir: Path, id_hash: str, pushed: Any, at_of: dict[str, str]) -> None:
    try:
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        tmp = run_dir / (STATE_FILE + ".tmp")
        keys = sorted(pushed)
        tmp.write_text(json.dumps({"sheet": id_hash, "updated_at": answer_store.now_iso(), "pushed": keys,
                                   "at": {k: at_of[k] for k in keys if k in at_of}}), encoding="utf-8")
        os.replace(tmp, run_dir / STATE_FILE)
    except OSError:
        pass


class LaneBoard:
    """The `lanes` tab: what each lane has done so far. Fed by the pusher thread only."""

    def __init__(self, run_id: str, mode: str, lane_plan: dict[str, list[Any]], notes: Optional[list[str]] = None):
        self.run_id, self.mode = run_id, mode
        self.notes = [str(n) for n in (notes or []) if str(n).strip()]           # D60: run-level wording, e.g. "Gemini Carbon high not run in run 1 (D60)"
        self.lanes: dict[str, dict[str, Any]] = {lane: {"planned": len(tasks), "ok": 0, "failed": 0, "secs": 0.0, "cost": 0.0, "last": "",
                                                         "state": "waiting"} for lane, tasks in lane_plan.items()}
        self.dirty = True

    def note(self, lane: str, status: str, wall_s: float, cost: float, at: str, pass_no: int = 1) -> None:
        d = self.lanes.setdefault(lane, {"planned": 0, "ok": 0, "failed": 0, "secs": 0.0, "cost": 0.0, "last": "", "state": "waiting"})
        if pass_no > 1:
            d["failed"] = max(0, d["failed"] - 1)                  # the second try replaces the first failure
        d["ok" if status in ("ok", "refusal") or (status == "truncated" and pass_no > 1) else "failed"] += 1      # D56: cut off after its re-ask counts as the answer
        d["secs"] += float(wall_s or 0.0)
        d["cost"] += float(cost or 0.0)
        d["last"], d["state"], self.dirty = at, "running", True

    def finish(self, summary: Optional[dict[str, Any]]) -> None:
        if not summary:
            return
        for lane, st in (summary.get("lanes") or {}).items():
            d = self.lanes.get(lane)
            if d is not None:
                d["state"] = ("stopped (breaker)" if st.get("tripped") else "interrupted" if summary.get("interrupted") else
                              "stopped (spend cap)" if summary.get("budget_stopped") and st.get("skipped") else "done")
        self.dirty = True

    def rows(self, now: str) -> list[list[Any]]:
        self.dirty = False
        out: list[list[Any]] = [LANE_HEADER]
        tot = {"planned": 0, "ok": 0, "failed": 0, "secs": 0.0, "cost": 0.0, "last": ""}
        for lane, d in self.lanes.items():
            n = d["ok"] + d["failed"]
            out.append([lane, d["planned"], d["ok"], d["failed"], max(0, d["planned"] - d["ok"] - d["failed"]),
                        round(d["secs"] / n, 1) if n else "", round(d["cost"], 4), d["last"], d["state"]])
            for k in ("planned", "ok", "failed"):
                tot[k] += d[k]
            tot["secs"] += d["secs"]
            tot["cost"] += d["cost"]
            tot["last"] = max(tot["last"], d["last"])
        n = tot["ok"] + tot["failed"]
        states = {d["state"] for d in self.lanes.values()}
        total_state = "" if not states else "done" if states == {"done"} else "running" if "running" in states else "waiting" if states == {"waiting"} else "stopped or mixed"
        out.append(["total", tot["planned"], tot["ok"], tot["failed"], max(0, tot["planned"] - n), round(tot["secs"] / n, 1) if n else "",
                    round(tot["cost"], 4), tot["last"], total_state])
        out.append([])
        out.append(["run", self.run_id, "mode", self.mode, "updated (UTC)", now])
        out.extend(["note", n] for n in self.notes)                                # D60: run-level wording under the footer
        return [[_cell(v) for v in r] for r in out]


# ================================================================================================================== the pusher
class SheetPusher:
    """Receives delivered answers from the one writer thread (a queue put, never blocking, never raising) and sends them in batches."""

    def __init__(self, client: SheetClient, run_id: str, run_dir: Path, *, mode: str, questions: Optional[dict[str, str]],
                 lane_plan: dict[str, list[Any]], interval: float = 5.0, max_failures: int = 5, say: Callable[[str], None] = print,
                 notes: Optional[list[str]] = None, qtypes: Optional[dict[str, str]] = None, order: Optional[list[str]] = None):
        self.client, self.run_id, self.run_dir = client, run_id, Path(run_dir)
        self.answers_tab, self.lanes_tab = tab_name(run_id, "answers"), tab_name(run_id, "lanes")
        self.questions = dict(questions or {})
        self.qtypes, self.order = dict(qtypes or {}), list(order or [])       # D62: the question types, and the questions' own order for the sorted tab
        self.at_of: dict[str, str] = {}                                        # D62: when each row was delivered (kept in the state file, so a sort keeps it)
        self.resorted = False
        self._resorting = False
        self.interval, self.max_failures, self._say = interval, max_failures, say
        self.board = LaneBoard(run_id, mode, lane_plan, notes)
        self._q: "queue.Queue[tuple[str, Any]]" = queue.Queue()
        self._pending: list[tuple[str, list[Any]]] = []
        self.pushed: set[str] = set()
        self.rows_pushed = self.failed_calls = self.build_errors = self.dropped = 0
        self.failures = 0
        self._last_exc: Optional[SheetError] = None
        self.stopped = ""                    # reason code once pushing has stopped for good
        self.stopped_text = ""
        self._thread: Optional[threading.Thread] = None
        self._summary_done = False
        self._id_hash = hashlib.sha256(client.cfg.sheet_id.encode()).hexdigest()[:12]

    # ---------------------------------------------------------------- called by the run (one thread): cheap and safe
    def add_answer(self, rec: dict[str, Any], *, lane: str, wall_s: float = 0.0, pass_no: int = 1) -> None:
        try:
            if self.stopped:
                self.dropped += 1
                return
            self._q.put_nowait(("answer", (dict(rec), lane, float(wall_s or 0.0), int(pass_no), answer_store.now_iso())))
        except Exception:                                     # nothing here may ever reach the answer that was just paid for
            self.build_errors += 1

    def add_failure(self, lane: str, wall_s: float = 0.0, pass_no: int = 1) -> None:
        try:
            if not self.stopped:
                self._q.put_nowait(("failure", (lane, float(wall_s or 0.0), int(pass_no), answer_store.now_iso())))
        except Exception:
            self.build_errors += 1

    # ---------------------------------------------------------------- start and stop
    def start(self) -> bool:
        try:
            self._load_state()
            self.client.ensure_tab(self.answers_tab, ANSWER_HEADER)
            self.client.ensure_tab(self.lanes_tab, LANE_HEADER)
            self.client.clear_below_header(self.lanes_tab)            # a later session of the same run (the Oracle cells on another network) must not
            self.client.write(self.lanes_tab, self.board.rows(answer_store.now_iso()))   # leave the earlier session's lane rows underneath
        except SheetError as exc:
            self._stop(exc)
            return False
        self._thread = threading.Thread(target=self._loop, name="sheet-pusher", daemon=True)
        self._thread.start()
        return True

    def close(self, summary: Optional[dict[str, Any]] = None, timeout: float = 60.0) -> dict[str, Any]:
        if self._thread is not None and not self._summary_done:
            self._q.put(("finish", summary))                       # the board is changed by the pusher thread only
            self._q.put(("stop", None))
            self._thread.join(timeout)
            if self._thread.is_alive() and self._resorting:         # D62: the sorted rewrite of the answers tab is under way: let it finish
                self._thread.join(RESORT_WAIT_S)
        self._summary_done = True
        return self.summary()

    def summary(self) -> dict[str, Any]:
        return {"enabled": True, "answers_tab": self.answers_tab, "lanes_tab": self.lanes_tab, "rows_pushed": self.rows_pushed,
                "rows_pending": len(self._pending) + self._q.qsize(), "failed_calls": self.failed_calls, "build_errors": self.build_errors,
                "dropped_after_stop": self.dropped, "stopped": self.stopped, "sorted": self.resorted}

    # ---------------------------------------------------------------- the thread
    def _loop(self) -> None:
        closing = False
        while True:
            deadline = time.monotonic() + self.interval            # rows that arrive within one interval go out together
            while not closing:
                try:
                    kind, payload = self._q.get(timeout=max(0.0, deadline - time.monotonic()))
                except queue.Empty:
                    break
                if kind == "stop":
                    closing = True
                    break
                self._take(kind, payload)
            while True:                                            # whatever is still queued goes into this flush
                try:
                    kind, payload = self._q.get_nowait()
                except queue.Empty:
                    break
                if kind == "stop":
                    closing = True
                else:
                    self._take(kind, payload)
            self._flush()
            if closing and not self.stopped and (self._pending or self.board.dirty) and self._last_exc is not None:
                self._stop(self._last_exc)                         # rows are left behind: say so, with the way to send them later
            if closing and not self.stopped:
                self._resort()                                     # D62: the end of the answers stage: the tab is rewritten SORTED
            if self.stopped or closing:
                return                                             # the rows are in answers.jsonl either way

    def _take(self, kind: str, payload: Any) -> None:
        try:
            if kind == "finish":
                self.board.finish(payload)
                return
            if kind == "failure":
                lane, wall_s, pass_no, at = payload
                self.board.note(lane, "failed", wall_s, 0.0, at, pass_no)
                return
            rec, lane, wall_s, pass_no, at = payload
            key = row_key(rec)
            self.board.note(lane, str(rec.get("status")), wall_s, float((rec.get("cost_usd") or {}).get("total") or 0.0), at, pass_no)
            if key not in self.pushed:
                qid = str(rec.get("question_id"))
                self._pending.append((key, answer_row(rec, lane=lane, question=self.questions.get(qid, ""), at=at, qtype=self.qtypes.get(qid, ""))))
                self.at_of[key] = at
        except Exception:
            self.build_errors += 1

    def _flush(self) -> None:
        if self.stopped:
            return
        try:
            for chunk in chunks_by_size(self._pending):
                self.client.append(self.answers_tab, [row for _, row in chunk])
                self.pushed.update(k for k, _ in chunk)
                self.rows_pushed += len(chunk)
                self._pending = self._pending[len(chunk):]
                self._save_state()
            if self.board.dirty:
                self.client.write(self.lanes_tab, self.board.rows(answer_store.now_iso()))
            self.failures = 0
        except SheetError as exc:
            self.failed_calls += 1
            self.failures += 1
            self._last_exc = exc
            if exc.kind in FATAL or self.failures >= self.max_failures:
                self._stop(exc)

    def _resort(self) -> None:
        """D62 (Lior, 21 Dec: the answers tab was in delivery order, not sorted): when the answers stage ends, the tab is rewritten from answers.jsonl in the
        order question, cell (MeatCODE cells first, then the models, low before high), repetition. During the run it stays in delivery order (that is what
        a live view is for). The same rewrite also runs after a resumed or split session, so the tab is sorted whatever the last session was. A failure
        leaves the tab as it was (every row is in it, in delivery order) and is said once; it never touches an answer."""
        self._resorting = True
        try:
            have = {str(r.get("trace_id")) for r in answer_store.latest_rows(answer_store.read_jsonl(answer_store.answers_path(self.run_dir)))}
            if not have or not {k.split("|", 1)[0] for k in self.pushed} <= have:
                return                                             # answers.jsonl cannot rebuild what the sheet holds: the tab stays as it is
            sync_run(self.client, self.run_dir, self.questions, self.qtypes, self.order)
            self.resorted = True
        except SheetError as exc:
            self._say("  live sheet: the answers tab could not be sorted (%s: %s) It stays in delivery order; sort it later with: "
                      "python3 -m benchmark.sheet_sync sync <run folder>" % (exc.kind, exc.message))
        except Exception:
            self.build_errors += 1
        finally:
            self._resorting = False

    def _stop(self, exc: SheetError) -> None:
        self.stopped, self.stopped_text = exc.kind, exc.message
        self._say("  LIVE SHEET STOPPED (%s): %s The answers are safe in answers.jsonl; once it works again, send what is missing with: "
                  "python3 -m benchmark.sheet_sync sync <run folder>" % (exc.kind, exc.message))

    # ---------------------------------------------------------------- the small state file (in the run folder, never published)
    def _load_state(self) -> None:
        self.pushed, self.at_of = read_state(self.run_dir, self._id_hash)

    def _save_state(self) -> None:
        write_state(self.run_dir, self._id_hash, self.pushed, self.at_of)


def open_for_run(mode: str, *, live: bool, run_id: str, run_dir: Path, questions: Optional[dict[str, str]], lane_plan: dict[str, list[Any]],
                 say: Callable[[str], None] = print, env: Optional[dict[str, str]] = None, sleep: Callable[[float], None] = time.sleep,
                 interval: float = 5.0, notes: Optional[list[str]] = None, qtypes: Optional[dict[str, str]] = None,
                 order: Optional[list[str]] = None) -> Optional[SheetPusher]:
    """`off` -> None. `auto` -> a pusher only for a live run with a sheet configured (a dry run never writes to the real sheet).
    `on` -> a pusher whatever the run is; raises SheetError when it cannot start. In `auto` a sheet that cannot start is reported and the run goes on."""
    if mode == "off" or (mode == "auto" and not live):
        return None
    try:
        cfg = config_from_env(env)
        if cfg is None:
            if mode == "on":
                raise SheetError("config", "--sheet on needs %s (the sheet's id or address) in the environment." % ENV_ID)
            return None
        pusher = SheetPusher(SheetClient(cfg, ServiceAccountAuth(cfg), sleep=sleep), run_id, run_dir, mode="live" if live else "dry",
                             questions=questions, lane_plan=lane_plan, interval=interval, say=say, notes=notes, qtypes=qtypes, order=order)
    except SheetError as exc:
        if mode == "on":
            raise
        say("  live sheet not used: %s" % exc.message)
        return None
    if not pusher.start() and mode == "on":
        raise SheetError(pusher.stopped, pusher.stopped_text)
    return pusher


# ========================================================================================================= connect check, sync
def check(env: Optional[dict[str, str]] = None, sleep: Callable[[float], None] = time.sleep) -> tuple[str, str, str]:
    """-> (level, name, detail) for the connect step: pass / warn / FAIL. Free: one token and one metadata read, no row is written."""
    try:
        cfg = config_from_env(env)
        if cfg is None:
            return "warn", "sheet", "not configured: %s is empty, so this run has no live sheet (the answers file is still the record)." % ENV_ID
        auth = ServiceAccountAuth(cfg)
        word = "answers sheet" if "separate" in (judge_sheet_state(env), scores_sheet_state(env)) else "sheet"       # D103: with more than one sheet, say which one
        found = SheetClient(cfg, auth, sleep=sleep).check()
        return "pass", word, "the key is accepted and the %s is reachable (%s); sharing it with %s as Editor is what allows the writes." % (
            word, found, auth.email)
    except SheetError as exc:
        return "FAIL", "answers sheet" if "separate" in (judge_sheet_state(env), scores_sheet_state(env)) else "sheet", exc.message


def check_judge(env: Optional[dict[str, str]] = None, sleep: Callable[[float], None] = time.sleep) -> Optional[tuple[str, str, str]]:
    """D103: the same free check for the separate JUDGE sheet -> (level, "judge sheet", detail); None when there is no separate one (the check above covers it). Names no id."""
    if judge_sheet_state(env) != "separate":
        return None
    try:
        cfg = judge_config_from_env(env)
        auth = ServiceAccountAuth(cfg)
        found = SheetClient(cfg, auth, sleep=sleep).check()
        return "pass", "judge sheet", "the key is accepted and the judge sheet is reachable (%s); sharing it with %s as Editor is what allows the writes." % (found, auth.email)
    except SheetError as exc:
        return "FAIL", "judge sheet", exc.message


def check_scores(env: Optional[dict[str, str]] = None, sleep: Callable[[float], None] = time.sleep) -> Optional[tuple[str, str, str]]:
    """D81: the same free check for the separate scores sheet -> (level, "scores sheet", detail); None when there is no separate one (the check above covers it)."""
    if scores_sheet_state(env) != "separate":
        return None
    try:
        cfg = scores_config_from_env(env)
        auth = ServiceAccountAuth(cfg)
        found = SheetClient(cfg, auth, sleep=sleep).check()
        return "pass", "scores sheet", "the key is accepted and the scores sheet is reachable (%s); sharing it with %s as Editor is what allows the writes." % (found, auth.email)
    except SheetError as exc:
        return "FAIL", "scores sheet", exc.message


def _run_id(rows: list[dict[str, Any]], run_dir: Path) -> str:
    """The run id the tabs are named after: the one in the answers, else the folder's name (all three tabs of a run use the same)."""
    return str(rows[0].get("run_id")) if rows else Path(run_dir).name


def sync_run(client: SheetClient, run_dir: Path, questions: Optional[dict[str, str]] = None, qtypes: Optional[dict[str, str]] = None,
             order: Optional[list[str]] = None) -> dict[str, int]:
    """Rebuild the answers tab of a run from answers.jsonl (the latest line of every answer), SORTED (D62: question, cell, repetition), then record what
    was sent. Safe to run any time. The delivery time of a row is the one the live sheet noted (state file), else the time the answer was asked."""
    run_dir = Path(run_dir)
    rows = answer_store.latest_rows(answer_store.read_jsonl(answer_store.answers_path(run_dir)))
    run_id = _run_id(rows, run_dir)
    lane_of: dict[str, str] = {}
    try:
        for ev in answer_store.AnswerStore(run_dir).lane_events():
            if ev.get("trace_id"):
                lane_of[str(ev["trace_id"])] = str(ev.get("lane") or "")
    except Exception:
        pass
    tab = tab_name(run_id, "answers")
    id_hash = hashlib.sha256(client.cfg.sheet_id.encode()).hexdigest()[:12]
    _, at_of = read_state(run_dir, id_hash)
    client.ensure_tab(tab, ANSWER_HEADER)
    client.clear_below_header(tab)
    items = answer_items(rows, lane_of=lane_of, questions=questions, qtypes=qtypes, order=order, at_of=at_of)
    for chunk in chunks_by_size(items):
        client.append(tab, [row for _, row in chunk])
    write_state(run_dir, id_hash, [k for k, _ in items], at_of)
    return {"rows": len(items)}


def sync_scores(client: SheetClient, run_dir: Path, scoring_dir: Optional[Path] = None, results_client: Optional[SheetClient] = None) -> dict[str, Any]:
    """D47b: (re)fill the `<run id>-scores` tab from the run's scoring/scores.jsonl and consistency.jsonl: the tab is created if needed, cleared below
    its header and refilled, so a second call never doubles a row. Nothing scored yet: no tab is created and `rows` is 0. Safe to run any time.
    D86: `client` is the Judge sheet (the scores tab and every other tab but the results ones); `results_client` (the results sheet, if there is a separate one) gets only RESULTS_TABS."""
    run_dir = Path(run_dir)
    src = Path(scoring_dir) if scoring_dir else run_dir / "scoring"
    items = score_rows(answer_store.read_jsonl(src / "scores.jsonl"), answer_store.read_jsonl(src / "consistency.jsonl"))
    if not items:
        return {"rows": 0, "tab": ""}
    tab = tab_name(_run_id(answer_store.latest_rows(answer_store.read_jsonl(answer_store.answers_path(run_dir))), run_dir), "scores")
    client.ensure_tab(tab, SCORE_HEADER)
    client.clear_below_header(tab)
    for chunk in chunks_by_size(items):
        client.append(tab, [row for _, row in chunk])
    run_id = tab[:-len("-scores")]
    return {"rows": len(items), "tab": tab, "judge_tabs": sync_judge_tabs(client, run_dir, src, run_id, results_client=results_client)}      # D62: setup, cells, references


def sync_judge_comparison(client: SheetClient, run_dir: Path, rows: list[list[Any]]) -> dict[str, Any]:
    """D53: (re)fill the `<run id>-judge-comparison` tab with the table of two judge models (rows of [measure, judge A, judge B]: numbers and model names
    only). A display copy: the comparison is read from the stored answers and the probes files, never from here. Created if needed, cleared below its
    header and refilled, so a second call never doubles a row. No rows: no tab."""
    run_dir = Path(run_dir)
    if not rows:
        return {"rows": 0, "tab": ""}
    tab = tab_name(_run_id(answer_store.latest_rows(answer_store.read_jsonl(answer_store.answers_path(run_dir))), run_dir), "judge-comparison")
    client.ensure_tab(tab, JUDGE_COMPARISON_HEADER)
    client.clear_below_header(tab)
    items = [(str(i), [redact(str(_cell(v))) if isinstance(v, str) else _cell(v) for v in row]) for i, row in enumerate(rows)]
    for chunk in chunks_by_size(items):
        client.append(tab, [row for _, row in chunk])
    return {"rows": len(rows), "tab": tab}


def push_judge_comparison(mode: str, *, live: bool, run_dir: Path, rows: list[list[Any]], say: Callable[[str], None] = print,
                          env: Optional[dict[str, str]] = None, sleep: Callable[[float], None] = time.sleep) -> Optional[dict[str, Any]]:
    """D53: the last step of the judge comparison. The same rules as push_scores: `off` -> None; `auto` -> only for a live run with a sheet configured;
    `on` -> also for a dry run and a missing sheet id is reported. Never raises and never changes the comparison (a sheet failure costs nothing, as in
    D46): the table is already printed and in probes_compare.json. The run record gets the counts and a reason code, never the id or a number."""
    if mode == "off" or (mode == "auto" and not live):
        return None
    run_dir = Path(run_dir)
    info: dict[str, Any] = {"comparison_tab": "", "rows_sent": 0, "stopped": ""}
    try:
        cfg = judge_config_from_env(env)                            # D86/D103: the judge-comparison tab is a JUDGE sheet tab, never a results or an answers sheet tab
        if cfg is None:
            if mode == "on":
                raise SheetError("config", "--sheet on needs %s (the sheet's id or address) in the environment." % ENV_ID)
            return None
        done = sync_judge_comparison(SheetClient(cfg, ServiceAccountAuth(cfg), sleep=sleep), run_dir, rows)
        info.update(comparison_tab=done["tab"], rows_sent=done["rows"])
        say("  judge comparison tab: %d row(s) sent to the %s" % (done["rows"], "judge sheet" if judge_sheet_state(env) == "separate" else "live sheet") if done["rows"] else "  judge comparison tab: nothing to send")
    except SheetError as exc:
        info["stopped"] = exc.kind
        say("  JUDGE COMPARISON TAB NOT FILLED (%s): %s The table is printed above and saved in probes_compare.json; nothing else is affected." % (exc.kind, exc.message))
    info["at"] = answer_store.now_iso()
    try:
        answer_store.AnswerStore(run_dir).update_run_record(sheet_judge_comparison=info)
    except Exception:
        pass
    return info


def push_scores(mode: str, *, live: bool, run_dir: Path, complete: bool = True, say: Callable[[str], None] = print,
                env: Optional[dict[str, str]] = None, sleep: Callable[[float], None] = time.sleep) -> Optional[dict[str, Any]]:
    """The last step of the score stage (D47b). `off` -> None. `auto` -> only for a live run with a sheet configured (a dry run never writes to the
    real sheet). `on` -> also for a dry run, and a missing sheet id is reported. Never raises and never changes the result of the stage: the
    scores are already in scoring/*.jsonl, so a sheet that does not work is said once, in words, with the command that sends them later.
    `complete=False` (scoring stopped at its spend cap) fills nothing: a half-scored tab would show pooled and consistency parameters that are
    still missing. -> the counts and a reason code (also written to run.json as `sheet_scores`; never the id, the key path or a score), or None."""
    if mode == "off" or (mode == "auto" and not live):
        return None
    run_dir = Path(run_dir)
    info: dict[str, Any] = {"scores_tab": "", "rows_sent": 0, "stopped": ""}
    try:
        cfg = judge_config_from_env(env)                            # D86/D103: the judge sheet (the answers sheet when none is set): the scores tab and every tab but the results and live ones
        if cfg is None:
            if mode == "on":
                raise SheetError("config", "--sheet on needs %s (the sheet's id or address) in the environment." % ENV_ID)
            return None
        separate_judge = judge_sheet_state(env) == "separate"
        where = "judge sheet" if separate_judge else "live sheet"                                   # D103: words only, never an id
        if separate_judge:
            info["judge_sheet"] = "separate"
        rcfg = scores_config_from_env(env) if scores_sheet_state(env) == "separate" else None        # D86: the results sheet gets RESULTS_TABS only
        if not complete:
            info["stopped"] = "incomplete"
            say("  scores tab not filled: scoring stopped before it was complete. Run the score stage again, then it is filled "
                "(or send what exists with: python3 -m benchmark.sheet_sync sync <run folder> --only scores).")
        else:
            results_client = SheetClient(rcfg, ServiceAccountAuth(rcfg), sleep=sleep) if rcfg is not None else None
            done = sync_scores(SheetClient(cfg, ServiceAccountAuth(cfg), sleep=sleep), run_dir, results_client=results_client)
            info.update(scores_tab=done["tab"], rows_sent=done["rows"])
            if results_client is not None:
                info["scores_sheet"] = "separate"                                              # D81: only the word, never the id
                info["results_tabs"] = list(RESULTS_TABS)                                       # D86: the tab kinds that went to the results sheet (words only)
            say("  scores tab: %d row(s) sent to the %s" % (done["rows"], where) if done["rows"] else "  scores tab: nothing to send (no scored answer yet)")
            if done.get("judge_tabs"):                                                          # D62: the counts only, never a row
                info["judge_tabs"] = done["judge_tabs"]
                say("  judge tabs: " + ", ".join("%s %s" % (k, v) for k, v in done["judge_tabs"].items()))
                if results_client is not None:
                    say("  results sheet (separate): %s" % ", ".join("%s %s" % (k, done["judge_tabs"][k]) for k in RESULTS_TABS if k in done["judge_tabs"]))
                    bad = [k for k in RESULTS_TABS if str(done["judge_tabs"].get(k, "")).startswith("not filled")]
                    if bad:
                        info["stopped"] = "results_sheet"
                        say("  RESULTS SHEET TABS NOT FILLED (%s): the other tabs are in the %s; once the results sheet works, send them with: "
                            "python3 -m benchmark.sheet_sync sync <run folder> --only scores" % (", ".join(bad), where))
    except SheetError as exc:
        info["stopped"] = exc.kind
        say("  SCORES TAB NOT FILLED (%s): %s The scores are safe in scoring/scores.jsonl; once the sheet works, send them with: "
            "python3 -m benchmark.sheet_sync sync <run folder> --only scores" % (exc.kind, exc.message))
    info["at"] = answer_store.now_iso()
    try:
        answer_store.AnswerStore(run_dir).update_run_record(sheet_scores=info)
    except Exception:                                      # the record is a courtesy; the tab and the scores files are what matter
        pass
    return info


# =============================================================================================================== guided setup (one double-click)
CONSOLE_CREATE_SA = "https://console.cloud.google.com/iam-admin/serviceaccounts/create"
NEW_SHEET_URL = "https://sheets.new"
RECENT_KEY_S = 1800                                       # a key downloaded up to 30 minutes before the window was opened is still found


def read_service_account_key(path: Path) -> Optional[str]:
    """The client_email of a service-account key file, or None when the file is not one (an OAuth client file, other JSON, unreadable).
    The key itself is never returned."""
    try:
        if path.stat().st_size > 20_000:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        email = str(data["client_email"])
        if data.get("type") != "service_account" or "@" not in email or not str(data["private_key"]).strip():
            return None
        return email
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def find_new_key(downloads: Path, since: float) -> Optional[tuple[Path, str]]:
    """The newest *.json in `downloads` changed at or after `since` that is a service-account key -> (path, its e-mail). An OAuth client file
    and older files are ignored."""
    best: Optional[tuple[float, Path, str]] = None
    try:
        files = list(Path(downloads).glob("*.json"))
    except OSError:
        return None
    for f in files:
        try:
            mtime = f.stat().st_mtime
        except OSError:
            continue
        email = read_service_account_key(f) if mtime >= since else None
        if email and (best is None or mtime > best[0]):
            best = (mtime, f, email)
    return (best[1], best[2]) if best else None


def install_key(src: Path, dest: Path) -> None:
    """MOVE the downloaded key to `dest` (mode 600), so no second copy stays in Downloads. An older file at `dest` is kept beside it."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.rename(dest.with_name(dest.name + ".before-" + time.strftime("%Y%m%d-%H%M%S", time.gmtime())))
    shutil.move(str(src), str(dest))
    os.chmod(dest, 0o600)


def set_env_line(path: Path, name: str, value: str) -> None:
    """Set `NAME=value` in a keys file: that one line is replaced (or added at the end), every other line and the file's mode stay as they were."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    for i, line in enumerate(lines):
        if re.match(r"\s*%s\s*=" % re.escape(name), line):
            lines[i] = "%s=%s" % (name, value)
            break
    else:
        lines.append("%s=%s" % (name, value))
    mode = (path.stat().st_mode & 0o777) if path.exists() else 0o600
    tmp = path.with_name(path.name + ".tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def sheet_id_from_clipboard(text: str) -> str:
    """The id from a copied sheet address (or a bare id of the usual length); "" when the text is something else."""
    text = (text or "").strip()
    m = re.search(r"docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]{20,})", text)
    if m:
        return m.group(1)
    return text if re.fullmatch(r"[A-Za-z0-9_-]{40,60}", text) else ""


def _open_url(url: str) -> bool:
    try:
        return subprocess.run(["open", url], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _pbcopy(text: str) -> bool:
    try:
        return subprocess.run(["pbcopy"], input=text, text=True, capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _pbpaste() -> str:
    try:
        return subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _to_trash(path: Path) -> bool:
    script = 'tell application "Finder" to delete POSIX file "%s"' % str(path).replace("\\", "\\\\").replace('"', '\\"')
    try:
        return subprocess.run(["osascript", "-e", script], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def setup(*, downloads: Path, keys_file: Path, key_dest: Path, ask: Callable[[str], str] = input, say: Callable[[str], None] = print,
          opener: Callable[[str], Any] = _open_url, copy: Callable[[str], Any] = _pbcopy, paste: Callable[[], str] = _pbpaste,
          trash: Callable[[Path], Any] = _to_trash, sleep: Callable[[float], None] = time.sleep, now: Callable[[], float] = time.time,
          wait_s: float = 900.0, tries: int = 3) -> int:
    """The one-double-click setup of the live sheet (`check_sheet`'s bigger sibling, `setup_sheet.command`): opens the Google pages in order, waits for
    the downloaded service-account key and moves it into place, puts the address to share on the clipboard, reads the sheet's address from the
    clipboard, writes it into the keys file, and runs the free check. Nothing is shown of the key or the sheet id; only the service account's
    e-mail (the address to share with) is printed. -> 0 when the check passes, 1 otherwise."""
    if not Path(keys_file).is_file():
        say("STOPPED: the keys file is missing (%s)." % keys_file)
        return 1
    started = now()
    email = read_service_account_key(key_dest) if Path(key_dest).is_file() else None
    if email:
        say("Step 1 of 2: a service-account key is already in place, nothing to download.")
    else:
        say("Step 1 of 2: the service account. A Google page opens: choose your project, give the account a name (for example meatcode-benchmark), "
            "Create and continue, Done. Then click the account, tab Keys, Add key, Create new key, JSON, Create. The file downloads by itself; "
            "this window finds it and moves it into place. (An OAuth client file is not what is needed: it is ignored.)")
        found = find_new_key(downloads, started - RECENT_KEY_S)
        if found is not None:
            say("Found the service-account key you downloaded a few minutes ago.")
        else:
            opener(CONSOLE_CREATE_SA)
        while found is None:
            found = find_new_key(downloads, started - 5)
            if found is None:
                if now() - started > wait_s:
                    say("STOPPED: no service-account key was downloaded within %d minutes. Run this again when the key file is downloaded." % int(wait_s // 60))
                    return 1
                sleep(2.0)
        install_key(found[0], Path(key_dest))
        email = found[1]
        say("Got the key and moved it to its place (mode 600; its text was not shown or copied anywhere).")
    copy(email)
    say("\nStep 2 of 2: the sheet. The address to share it with is COPIED to your clipboard:\n\n    %s\n" % email)
    say("A new empty sheet opens: click Share, paste that address, choose Editor, untick Notify people, Send. Then copy the sheet's address from the "
        "browser's address bar (it is long and starts with https://docs.google.com/spreadsheets/d/).")
    opener(NEW_SHEET_URL)
    sid = ""
    for _ in range(max(1, tries)):
        ask("Press Enter when the sheet is shared AND its address is copied. ")
        sid = sheet_id_from_clipboard(paste())
        if sid:
            break
        say("The clipboard does not hold a sheet address (https://docs.google.com/spreadsheets/d/...). Copy it from the address bar and try again.")
    if not sid:
        say("STOPPED: no sheet address. Run this again; the key is already in place, so it only asks for the sheet.")
        return 1
    set_env_line(Path(keys_file), ENV_ID, sid)
    say("Saved the sheet's address in the keys file (not shown here).")
    level = "FAIL"
    for _ in range(max(1, tries)):
        level, name, detail = check(_env_from_keys_file(str(keys_file)))
        say("%-5s %s: %s" % (level, name, detail))
        if level == "pass":
            break
        ask("Fix what the line above says (usually: share the sheet with the address above as Editor), then press Enter to check again. ")
    if level != "pass":
        say("STOPPED: the check did not pass. Run this again after fixing it; nothing else is lost.")
        return 1
    leftovers = sorted(Path(downloads).glob("client_secret_*.json"))
    if leftovers:
        say("\nThe OAuth client file(s) below hold a client secret and are not used by the benchmark:")
        for f in leftovers:
            say("    %s" % f.name)
        if ask("Move them to the Trash? [y/N] ").strip().lower() in ("y", "yes"):
            for f in leftovers:
                say("    %s: %s" % (f.name, "moved to the Trash" if trash(f) else "could not be moved, delete it by hand"))
    say("\nDONE. The live sheet is set up; the first rows appear in the live smoke test.")
    return 0


# ======================================================================================================== D62: the judge's tabs
REFERENCE_NOTE = "contains answer-key-like reference text: share this sheet only with people who may see it"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def references_text_on(env: Optional[dict[str, str]] = None) -> bool:
    """D64 (Lior, 21 Dec): the references tab carries the full reference text. BENCHMARK_SHEET_REFERENCE_TEXT=0 (or off, no, false) leaves it out."""
    env = os.environ if env is None else env
    return str(env.get(REFERENCE_TEXT_ENV, "1")).strip().lower() not in ("0", "off", "no", "false")


def setup_rows(setup: dict[str, Any]) -> list[list[Any]]:
    """The judge-setup tab: one row per setting of the judge, from scoring/judge_setup.json (written by score_run: names and hashes only, no question,
    persona or answer text). [setting, value, note]."""
    j, passes = setup.get("judge") or {}, setup.get("passes") or {}
    weights, persona, qfile, banned = setup.get("weights") or {}, setup.get("persona") or {}, setup.get("questions_file") or {}, setup.get("banned_labels") or {}
    short = lambda h: str(h or "")[:12]          # noqa: E731
    rows: list[list[Any]] = [
        ["run id", setup.get("run_id", ""), ""],
        ["written (UTC)", setup.get("written_at", ""), "the setup file is written at the start of every scoring call"],
        ["judge model", j.get("model", ""), "pinned: a dated checkpoint, so it stays fixed (D35)"],
        ["judge host", j.get("host", ""), ""],
        ["reasoning effort", j.get("reasoning_effort", ""), ""],
        ["temperature", j.get("temperature", ""), "as sent; a reasoning model may ignore it"],
        ["structured output", j.get("structured", ""), ""],
        ["max tokens per call", j.get("max_tokens", ""), "the reasoning and the JSON reply together"],
        ["re-ask an invalid or cut-off reply", "yes, once, with a larger budget" if j.get("reask") else "no", "D51; the discarded first attempt is paid for and counted"],
        ["attempts per call", j.get("max_attempts", ""), "network failures only"],
        ["timeout per call (s)", j.get("timeout_s", ""), ""],
        ["judge settings hash (first 12)", short(j.get("config_sha256")), "what the judge IS, without how it is called"],
        ["passes per recipe", passes.get("count", ""), ", ".join(str(o) for o in passes.get("orders") or [])],
        ["answers judged at once", setup.get("workers", ""), "steps down 32 -> 24 -> 16 on a burst of HTTP 429 and back up after a quiet spell (D57, D107)"],
        ["weights version", weights.get("version", "") if weights else "no weights file given: no index", ""],
        ["weights hash (first 12)", short(weights.get("sha256")) if weights else "", ""],
        ["persona prompt file", persona.get("file", ""), "the shared prompt; some recipes grade the answer against it"],
        ["persona prompt hash (first 12)", short(persona.get("sha256")), "the same hash as `prompt hash` in the answers tab for the model cells"],
        ["questions file", qfile.get("name", ""), ""],
        ["questions file hash (first 12)", short(qfile.get("sha256")), ""],
        ["banned labels", banned.get("count", ""), "hash %s" % short(banned.get("sha256")) if banned.get("sha256") else ""],
        ["source text to the judge", setup.get("source_text_to_judge", ""), "the judge sees the source titles and the [n] markers, not the pages"],
        ["answer form the judge reads", setup.get("answer_form", ""), ""],
        ["prompt rules in the prompt", ", ".join(setup.get("rules_in_prompt") or []), ""],
        ["references used", ", ".join(setup.get("references") or []) or "none", ""],
    ]
    for kind, sha in sorted((setup.get("reference_hashes") or {}).items()) if isinstance(setup.get("reference_hashes"), dict) else []:
        if isinstance(sha, str):
            rows.append(["reference hash (first 12) %s" % kind, short(sha), ""])
    types, hashes = setup.get("question_types") or {}, setup.get("question_sha256") or {}
    for qid in sorted(hashes, key=_natural):
        rows.append(["question %s" % qid, " / ".join(str(t) for t in types.get(qid) or [] if t), "hash %s" % short(hashes[qid])])
    for r in setup.get("recipes") or []:
        rows.append(["recipe %s" % r.get("param", ""), "%s%s" % (r.get("shape", ""), "" if r.get("judge") else " (code, no judge call)"),
                     "unit: %s; reference: %s" % (r.get("unit", ""), r.get("reference") or "none")])
    for name, sha in sorted((setup.get("code_sha256") or {}).items()):
        rows.append(["code hash %s" % name, short(sha), "the prompts and the arithmetic live in recipes.py and judge.py" if name == "recipes.py" else ""])
    return [[_cell(v) for v in row] for row in rows]


def _is_classic(cell: Any) -> bool:
    return ":classic-" in str(cell)


def _is_condensed(cell: Any) -> bool:
    """D87: the cells asked with the benchmark adapter's keyword condensing: the classic MeatCODE cells and the local graph cell (`:graph-curated:`)."""
    return _is_classic(cell) or ":graph-curated:" in str(cell) or ":graph-improved:" in str(cell)       # D94: the improved local graph cell searches with the same terms


def cell_rows(answers: list[dict[str, Any]], score_lines: list[dict[str, Any]], results: Optional[dict[str, Any]]) -> list[list[Any]]:
    """The cells tab: one row per cell. From the latest line of every answer (counts, seconds, cost, cut-off, re-asked, zero-search), the latest line of
    every score (what was scored and not scorable, the judge's marks) and results.json (the indices, the two comparison views, the ranks)."""
    summary = (results or {}).get("summary") or {}
    scells, ranks = summary.get("cells") or {}, summary.get("ranks") or {}
    stats: dict[str, dict[str, Any]] = {}
    calib = set(str(c) for c in (summary.get("calibration_cells") or []))                  # D82: results.json names the calibration cells; the cell id and the answers' own flag say it too
    frozen: dict[str, set[str]] = {}
    for a in answers:
        cid = str(a.get("cell_id"))
        if answer_record.is_calibration(a):
            calib.add(cid)
        label = str((a.get("settings") or {}).get("condenser_frozen_from") or "").strip()      # D73: the label of the earlier draft the keyword terms were frozen from (label only)
        if label:                                                                              # shown for the classic cells only (below)
            frozen.setdefault(cid, set()).add(label)
        d = stats.setdefault(str(a.get("cell_id")), {"n": 0, "cut": 0, "re": 0, "search": 0, "zero": 0, "secs": 0.0, "cost": 0.0, "nosrc": 0, "fell": 0, "cond": 0})
        d["n"] += 1
        if _is_condensed(a.get("cell_id")) and (a.get("settings") or {}).get("keyword_condensing") is True:                 # D68: asked with the benchmark adapter's keyword condensing
            d["cond"] += 1
        if _is_condensed(a.get("cell_id")) and a.get("status") == "ok" and not (a.get("sources") or []):        # D66: an answer with nothing retrieved is the model's own
            d["nosrc"] += 1
            d["fell"] += 1 if (a.get("settings") or {}).get("used_fallback") is True else 0
        d["cut"] += 1 if a.get("status") == "truncated" else 0
        d["re"] += 1 if int(a.get("asks") or 1) > 1 else 0
        if a.get("arm") not in ("meatcode", answer_record.CALIBRATION_ARM):
            d["search"] += 1
            d["zero"] += 1 if a.get("zero_search") else 0
        d["secs"] += float(a.get("latency_s") or 0.0)
        d["cost"] += float((a.get("cost_usd") or {}).get("total") or 0.0)
    latest = {str(r["trace_id"]): r for r in score_lines if r.get("trace_id")}
    scored: dict[str, int] = {}
    unscorable: dict[str, set[str]] = {}
    marks: dict[str, dict[str, int]] = {}
    for r in latest.values():
        cell = str(r.get("cell"))
        if "error" in r:
            continue
        scored[cell] = scored.get(cell, 0) + 1
        unscorable.setdefault(cell, set()).update(str(p) for p in (r.get("unscorable") or {}))
        for per_param in (r.get("flags") or {}).values():
            for name, value in (per_param or {}).items():
                if value not in (None, False, 0):
                    marks.setdefault(cell, {})[name] = marks.setdefault(cell, {}).get(name, 0) + 1
    calib |= {c for c, e in scells.items() if isinstance(e, dict) and e.get("calibration") is True}
    rows = []
    for cell in sorted(set(stats) | set(scells) | set(scored), key=cell_rank):
        d = stats.get(cell) or {}
        sc = scells.get(cell) or {}
        params = sc.get("parameters") or {}
        view = lambda name: (((sc.get("views") or {}).get(name) or {}).get("test2") or {}).get("index")      # noqa: E731
        rows.append([cell, d.get("n", ""), scored.get(cell, ""), d.get("cut", ""), d.get("re", ""),
                     d.get("zero", "") if d.get("search") else "n/a", round(100.0 * d["zero"] / d["search"], 1) if d.get("search") else "n/a",
                     round(d["secs"] / d["n"], 1) if d.get("n") else "", round(d.get("cost", 0.0), 4) if d else "",
                     _number((sc.get("test1") or {}).get("index")), _number((sc.get("test2") or {}).get("index")),
                     _number(view("graded")), _number(view("without_pass_fail")),
                     (ranks.get("test1") or {}).get(cell, ""), (ranks.get("test2") or {}).get(cell, ""),
                     sum(1 for v in params.values() if v.get("scored")) if params else "",
                     sum(1 for v in params.values() if not v.get("scored") and v.get("na")) if params else "",
                     len(unscorable.get(cell, ())) if cell in scored else "",
                     "; ".join("%s %d" % (k, v) for k, v in sorted((marks.get(cell) or {}).items())),
                     d.get("nosrc", 0) if _is_condensed(cell) and d else "n/a", d.get("fell", 0) if _is_classic(cell) and d else "n/a",
                     d.get("cond", 0) if _is_condensed(cell) and d else "n/a",
                     ("; ".join(sorted(frozen.get(cell) or ())) or "not frozen") if _is_condensed(cell) and d else "n/a",
                     "yes" if cell in calib or answer_record.is_calibration(cell) else "no"])
    return [[_cell(v) for v in row] for row in rows]


def model_of(cell_id: Any) -> tuple[str, str]:
    """(the model, the level) of a cell id: `models:anthropic:claude-sonnet-5-5:low` -> (`models:anthropic:claude-sonnet-5-5`, `low`). The level is the last part of a
    four-part id; an id of another shape is its own model with no level."""
    parts = str(cell_id).split(":")
    return (":".join(parts[:-1]), parts[-1]) if len(parts) >= 4 else (str(cell_id), "")


def _mean(values: list[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def model_rows(answers: list[dict[str, Any]], score_lines: list[dict[str, Any]], results: Optional[dict[str, Any]]) -> list[list[Any]]:
    """D91 (Lior, 21 Dec: "a total averaged score for models, a separate table"): one row per MODEL, its levels (cells) averaged. Each score is the plain mean of the model's
    cells' indexes (every cell counts once, whatever its number of answers): Test 1, Test 2 (the official ones) and the two comparison views of Test 2 (graded, without
    pass/fail). `total averaged score` is the plain mean of those four. The rank is by the total, calibration models are shown last and never ranked; a model with no
    index is shown without a rank. Numbers and the words in `note` only; nothing here reads or shows an answer text."""
    summary = (results or {}).get("summary") or {}
    scells = summary.get("cells") or {}
    calib = set(str(c) for c in (summary.get("calibration_cells") or []))
    stats: dict[str, dict[str, Any]] = {}
    for a in answers:
        cid = str(a.get("cell_id"))
        if answer_record.is_calibration(a):
            calib.add(cid)
        d = stats.setdefault(cid, {"n": 0, "secs": 0.0, "cost": 0.0})
        d["n"] += 1
        d["secs"] += float(a.get("latency_s") or 0.0)
        d["cost"] += float((a.get("cost_usd") or {}).get("total") or 0.0)
    calib |= {c for c, e in scells.items() if isinstance(e, dict) and e.get("calibration") is True}
    scored: dict[str, int] = {}
    for r in {str(r["trace_id"]): r for r in score_lines if r.get("trace_id")}.values():
        if "error" not in r:
            scored[str(r.get("cell"))] = scored.get(str(r.get("cell")), 0) + 1
    groups: dict[str, list[str]] = {}
    for cid in sorted(set(stats) | set(scells), key=cell_rank):
        groups.setdefault(model_of(cid)[0], []).append(cid)
    views = ("test1", "test2", "graded", "without_pass_fail")
    out: list[dict[str, Any]] = []
    for model, cids in groups.items():
        per: dict[str, list[float]] = {v: [] for v in views}
        best: Optional[tuple[float, str]] = None
        for cid in cids:
            sc = scells.get(cid) or {}
            vals = {"test1": (sc.get("test1") or {}).get("index"), "test2": (sc.get("test2") or {}).get("index"),
                    "graded": (((sc.get("views") or {}).get("graded") or {}).get("test2") or {}).get("index"),
                    "without_pass_fail": (((sc.get("views") or {}).get("without_pass_fail") or {}).get("test2") or {}).get("index")}
            for v, x in vals.items():
                if isinstance(x, (int, float)) and not isinstance(x, bool):
                    per[v].append(float(x))
            t2 = vals["test2"]
            if isinstance(t2, (int, float)) and not isinstance(t2, bool) and (best is None or t2 > best[0]):
                best = (float(t2), model_of(cid)[1])
        means = {v: _mean(per[v]) for v in views}
        present = [m for m in means.values() if m is not None]
        total = _mean(present)
        is_calib = any(c in calib or answer_record.is_calibration(c) for c in cids)
        notes = []
        if is_calib:
            notes.append("calibration: not ranked")
        if present and any(len(per[v]) != len(cids) for v in views if per[v]):
            notes.append("some cells have no index: the means are over the cells that have one")
        if present and len(present) < len(views):
            notes.append("the total is over %d of 4 views" % len(present))
        out.append({"model": model, "cids": cids, "means": means, "total": total, "calib": is_calib, "best": best[1] if best else "",
                    "n": sum((stats.get(c) or {}).get("n", 0) for c in cids), "scored": sum(scored.get(c, 0) for c in cids),
                    "cost": sum((stats.get(c) or {}).get("cost", 0.0) for c in cids), "secs": sum((stats.get(c) or {}).get("secs", 0.0) for c in cids),
                    "note": "; ".join(notes)})
    if not any(o["total"] is not None for o in out):
        return []
    ranked = sorted((o for o in out if o["total"] is not None and not o["calib"]), key=lambda o: -o["total"])
    for i, o in enumerate(ranked):                                               # standard competition ranking on the rounded total: equal totals share a rank
        o["rank"] = 1 + next(j for j, q in enumerate(ranked) if round(q["total"], 2) == round(o["total"], 2))
    order = ranked + [o for o in out if o["calib"] and o["total"] is not None] + [o for o in out if o["total"] is None]
    rows = []
    for o in order:
        m = o["means"]
        levels = [model_of(c)[1] for c in o["cids"]]
        rows.append([o["model"], ", ".join(l for l in levels if l) or "-", o["n"] or "", o["scored"] or "", _number(m["test1"]), _number(m["test2"]), _number(m["graded"]),
                     _number(m["without_pass_fail"]), _number(o["total"]), o.get("rank", "not ranked" if o["calib"] else ""), o["best"],
                     round(o["cost"], 4) if o["n"] else "", round(o["secs"] / o["n"], 1) if o["n"] else "", o["note"]])
    return [[_cell(v) for v in row] for row in rows]


# ----------------------------------------------------------------------------------------------------------- the parameters tabs (D74)
# Lior, 21 Dec: "make sure all the parameter scores for the smoke test will appear in a new google sheet, also in the real test". The scores tab has one row
# per answer AND parameter (with the judge's note and the three passes); these two tabs show the same numbers side by side: one row per answer with one column
# per parameter, and one row per cell with the mean of each parameter. Only ids, numbers and the words N/A / not scorable / judge failed / no recipe are shown.
PARAM_ORDER = ("QN-B1", "QN-B2", "QN-B3", "QN-B4", "QN-B5", "QN-B6", "QN-S1", "QN-S2a", "QN-S2b", "QN-S3", "QN-S4", "QN-S5", "QN-S6", "QN-S7", "QN-S8",
               "QL-B1", "QL-B2", "QL-B3", "QL-B4", "QL-B5", "QL-B6", "QL-B7", "QL-S1", "QL-S2", "QL-S3", "QL-S4", "QL-S5", "QL-S6",
               "ST-B1", "ST-B2", "ST-B3", "ST-B4", "ST-B5", "ST-B6", "ST-B7", "ST-S1", "ST-S2", "ST-S3", "ST-S4", "ST-S5", "ST-S6")      # the workbook's order
NO_RECIPE_YET: tuple[str, ...] = ()        # parameters that are weighted but have no recipe: their column stays and says "no recipe", so the gap is visible. Empty since D80 (QN-S4 has one)
PARAM_WORDS = {"na": "N/A", "unscorable": "not scorable", "failed": "judge failed", "error": "error"}
PARAM_FIRST = ["cell", "question id", "rep", "question type", "trace id"]
PARAM_LAST = ["parameters scored", "parameters N/A", "parameters not scorable", "judge failed"]


def _latest_by_trace(score_lines: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for r in score_lines:
        if r.get("trace_id"):
            latest[str(r["trace_id"])] = r                      # the last line of an answer wins, as in the scores tab
    return latest


def _latest_groups(consistency_lines: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for r in consistency_lines:
        if r.get("cell") is not None and r.get("question_id") is not None:
            groups[(str(r["cell"]), str(r["question_id"]))] = r
    return groups


def _param_state(r: dict[str, Any], param: str) -> Optional[str]:
    """scored / na / unscorable / failed for one parameter of one score line; None when the line has nothing on it."""
    scores, unscorable, status = r.get("scores") or {}, r.get("unscorable") or {}, r.get("recipe_status") or {}
    if param not in status and param not in scores and param not in unscorable:
        return None
    return status.get(param) or ("unscorable" if param in unscorable else "scored" if scores.get(param) is not None else "na")


def parameter_columns(score_lines: list[dict[str, Any]], consistency_lines: list[dict[str, Any]]) -> list[str]:
    """The parameter ids a run's tabs show: the workbook's order, those with something on them in any answer, plus ST-S6 when a consistency line exists and
    NO_RECIPE_YET; an id the workbook list does not know comes last."""
    seen: set[str] = set()
    for r in _latest_by_trace(score_lines).values():
        if "error" not in r:
            seen |= set(r.get("recipe_status") or {}) | set(r.get("scores") or {}) | set(r.get("unscorable") or {})
    if _latest_groups(consistency_lines):
        seen.add("ST-S6")
    return [p for p in PARAM_ORDER if p in seen or p in NO_RECIPE_YET] + sorted(seen - set(PARAM_ORDER))


def _param_value(state: Optional[str], score: Any, param: str) -> Any:
    if state is None:
        return "no recipe" if param in NO_RECIPE_YET else ""
    return _number(score) if state == "scored" else PARAM_WORDS.get(state, state)


def parameter_rows(score_lines: list[dict[str, Any]], consistency_lines: list[dict[str, Any]]) -> tuple[list[str], list[list[Any]]]:
    """-> (header, rows) of the parameters tab: one row per scored answer (cell, question, repetition, type, trace id, one column per parameter, the counts)
    and, after a question's answers, one `all reps` row of a cell with its ST-S6. A parameter column is a number (0 to 100), `N/A`, `not scorable`,
    `judge failed`, `no recipe`, or blank (the recipe did not run for this answer). Sorted by question, cell, repetition."""
    cols = parameter_columns(score_lines, consistency_lines)
    header = PARAM_FIRST + cols + PARAM_LAST
    keyed: list[tuple[tuple[Any, ...], list[Any]]] = []
    qtype_of: dict[str, str] = {}
    for r in _latest_by_trace(score_lines).values():
        cell, qid, rep = str(r.get("cell") or ""), str(r.get("question_id") or ""), r.get("repetition", "")
        qtype_of.setdefault(qid, str(r.get("qtype") or ""))
        if "error" in r:
            row = [cell, qid, rep, r.get("qtype") or "", str(r.get("trace_id"))] + [VERDICT_WORDS["error"]] * len(cols) + ["", "", "", ""]
        else:
            states = {p: _param_state(r, p) for p in cols}
            counts = [sum(1 for s in states.values() if s == k) for k in ("scored", "na", "unscorable", "failed")]
            row = ([cell, qid, rep, r.get("qtype") or "", str(r.get("trace_id"))]
                   + [_param_value(states[p], (r.get("scores") or {}).get(p), p) for p in cols] + counts)
        keyed.append(((_natural(qid), cell_rank(cell), _rep_order(rep), 0), row))
    for (cell, qid), g in _latest_groups(consistency_lines).items():
        row = [cell, qid, GROUP_REP, qtype_of.get(qid, ""), ""] + ["" for _ in cols] + ["", "", "", ""]
        if "ST-S6" in cols:
            state = str(g.get("status") or "")
            row[len(PARAM_FIRST) + cols.index("ST-S6")] = _param_value(state or None, g.get("score"), "ST-S6")
        keyed.append(((_natural(qid), cell_rank(cell), 10_000, 0), row))
    keyed.sort(key=lambda kv: kv[0])
    return header, [[_cell(v) for v in row] for _, row in keyed]


def by_cell_rows(score_lines: list[dict[str, Any]], consistency_lines: list[dict[str, Any]]) -> tuple[list[str], list[list[Any]]]:
    """-> (header, rows) of the by-cell tab: one row per cell, the number of its scored answers and the mean of every parameter over them (ST-S6: over the
    cell's questions). The mean is of the 0 to 100 scores the scores tab shows, with no weights and no rounding before the mean. A parameter with no number
    says why: `N/A` (an answer of the cell was N/A), `not scorable`, `judge failed`, `no recipe`, or stays blank."""
    cols = parameter_columns(score_lines, consistency_lines)
    header = ["cell", "scored answers"] + cols
    latest = {t: r for t, r in _latest_by_trace(score_lines).items() if "error" not in r}
    groups = _latest_groups(consistency_lines)
    out: list[list[Any]] = []
    for cell in sorted({str(r.get("cell") or "") for r in latest.values()} | {c for c, _ in groups}, key=cell_rank):
        mine = [r for r in latest.values() if str(r.get("cell") or "") == cell]
        row: list[Any] = [cell, len(mine)]
        for p in cols:
            if p == "ST-S6":
                nums = [float(g["score"]) for (c, _), g in groups.items() if c == cell and isinstance(g.get("score"), (int, float)) and not isinstance(g.get("score"), bool)]
                states = {str(g.get("status") or "") for (c, _), g in groups.items() if c == cell and not isinstance(g.get("score"), (int, float))}
            else:
                nums = [float(r["scores"][p]) for r in mine if _param_state(r, p) == "scored" and isinstance((r.get("scores") or {}).get(p), (int, float))]
                states = {s for s in (_param_state(r, p) for r in mine) if s and s != "scored"}
            if nums:
                row.append(round(sum(nums) / len(nums), 2))
            else:                                                  # no number: every answer is N/A, or not scorable, or the judge failed, or the recipe did not run
                word = next((PARAM_WORDS[k] for k in ("na", "unscorable", "failed") if k in states), "")
                row.append(word or ("no recipe" if p in NO_RECIPE_YET else ""))
        out.append(row)
    return header, [[_cell(v) for v in row] for row in out]


def reference_rows(refs_dir: Path, question_ids: list[str], *, with_text: bool, must_not_path: Optional[Path] = None) -> list[list[Any]]:
    """The references tab: one row per frozen reference item of the run's questions (benchmark/references.py): the pooled key points and conditions, the
    persona details and terms, the question parts and, when the private list is given, the must-not-include entries. Each file is verified (its stored
    hash) before it is shown; one that was changed after it was frozen is named and its items are NOT shown. With `with_text` False the text cell says
    (hidden). [question id, kind, item id, used by, text, words, weight, cells behind it, stable, file hash]."""
    from . import references as refs
    wanted = set(question_ids)
    rows: list[list[Any]] = []
    for qid in sorted(wanted, key=_natural):
        for kind, key in ((refs.KIND_POOL, "points"), (refs.KIND_PERSONA, "items"), (refs.KIND_LISTS, "parts")):
            path = refs.default_path(refs_dir, kind, qid)
            if not path.is_file():
                continue
            try:
                doc = refs.load_frozen(path, kind=kind)
            except refs.ReferenceFileError:
                rows.append([qid, kind, "", "", "(this file was changed after it was frozen: its items are not shown)", "", "", "", "", ""])
                continue
            for it in doc.get(key) or []:
                text = str(it.get("text") or "")
                item_kind = str(it.get("kind") or ("part" if kind == refs.KIND_LISTS else ""))
                cells = it.get("cells") if isinstance(it.get("cells"), list) else None
                rows.append([qid, item_kind, it.get("id", ""), KIND_RECIPE.get(item_kind, ""), redact(text) if with_text else "(hidden)", len(text.split()),
                             it.get("weight", ""), it.get("n_cells", len(cells) if cells is not None else ""),
                             "" if it.get("stable") is None else ("yes" if it.get("stable") else "no"), str(doc.get("sha256") or "")[:12]])
    if must_not_path:
        try:
            lists, sha = refs.load_must_not_include(must_not_path)
        except refs.ReferenceFileError:
            lists, sha = {}, ""
        for qid in sorted((q for q in lists if q in wanted), key=_natural):
            for it in lists[qid]:
                rows.append([qid, "must_not_include", it.id, "QN-B3", redact(it.text) if with_text else "(hidden)", len(it.text.split()), it.weight, "", "", sha[:12]])
    return [[_cell(v) for v in row] for row in rows]


def fill_tab(client: SheetClient, tab: str, header: list[str], rows: list[list[Any]]) -> None:
    """Create the tab if needed, clear it below its header and refill it, so a second call never doubles a row."""
    client.ensure_tab(tab, header)
    client.clear_below_header(tab)
    for chunk in chunks_by_size([(str(i), row) for i, row in enumerate(rows)]):
        client.append(tab, [row for _, row in chunk])


def sync_judge_tabs(client: SheetClient, run_dir: Path, src: Path, run_id: str, *, references_text: Optional[bool] = None,
                    env: Optional[dict[str, str]] = None, results_client: Optional[SheetClient] = None) -> dict[str, Any]:
    """D62: (re)fill the judge-setup, cells and references tabs from the scoring folder `src` (judge_setup.json, scores.jsonl, results.json and the frozen
    references folder the setup names). A tab with nothing to show is not made. -> {tab kind: rows, or "not filled (reason)"}. A sheet error here is
    reported in the result and never touches the scores tab. D86: each tab goes where `route` says (the parameters and cells tabs to `results_client` when there is one,
    every other tab to `client`, which is the judge sheet, or the answers sheet when no judge sheet is set, D103); a fatal error on one sheet stops the tabs of that sheet only."""
    run_dir, src = Path(run_dir), Path(src)
    setup = _read_json(src / "judge_setup.json")
    answers = answer_store.latest_rows(answer_store.read_jsonl(answer_store.answers_path(run_dir)))
    jobs: list[tuple[str, list[str], list[list[Any]]]] = []
    if setup:
        jobs.append(("judge-setup", SETUP_HEADER, setup_rows(setup)))
    score_lines = answer_store.read_jsonl(src / "scores.jsonl")
    cells = cell_rows(answers, score_lines, _read_json(src / "results.json"))
    if cells:
        jobs.append(("cells", CELLS_HEADER, cells))
    models = model_rows(answers, score_lines, _read_json(src / "results.json"))                   # D91: the total averaged score per model, a separate table
    if models:
        jobs.append(("models", MODELS_HEADER, models))
    from . import test3 as test3_mod
    third = test3_mod.tab_rows(run_dir)                                                    # D105: the third test, when its file exists (computed offline from the same verdicts); numbers and ids only
    if third is not None and third[1]:
        jobs.append(("test3", third[0], third[1]))
    if any(r.get("trace_id") for r in score_lines):                                       # D74: every parameter score side by side, per answer and per cell
        consistency = answer_store.read_jsonl(src / "consistency.jsonl")
        for kind, (head, rows) in (("parameters", parameter_rows(score_lines, consistency)), ("by-cell", by_cell_rows(score_lines, consistency))):
            if rows:
                jobs.append((kind, head, rows))
    refs_dir = str(setup.get("references_dir") or "")
    if refs_dir and Path(refs_dir).is_dir():
        with_text = references_text_on(env) if references_text is None else references_text
        must_not = Path(str(setup["must_not_include_file"])) if setup.get("must_not_include_file") and Path(str(setup["must_not_include_file"])).is_file() else None
        rows = reference_rows(Path(refs_dir), list((setup.get("question_sha256") or {})), with_text=with_text, must_not_path=must_not)
        if rows:
            jobs.append(("references", REFERENCE_HEADER, rows + ([["note", REFERENCE_NOTE]] if with_text else [])))
    out: dict[str, Any] = {}
    dead: dict[int, str] = {}                                  # a sheet that gave a fatal error (id of its client -> the reason): its later tabs are not tried
    for kind, header, rows in jobs:
        if kind in LIVE_TABS:                                  # D103: a live tab is never a judge tab; written by the live sheet and sync_run only
            raise ValueError("tab kind %r belongs to the answers sheet, not to the judge tabs" % kind)
        target = route(kind, client, client, results_client)   # `client` is where the judge tabs go (the judge sheet, or the answers sheet when none is set)
        if id(target) in dead:
            out[kind] = "not filled (%s)" % dead[id(target)]
            continue
        try:
            fill_tab(target, tab_name(run_id, kind), header, rows)
            out[kind] = len(rows)
        except SheetError as exc:
            out[kind] = "not filled (%s)" % exc.kind
            if exc.kind in FATAL:
                dead[id(target)] = exc.kind
    return out


def sync_references(client: SheetClient, run_dir: Path, references_dir: Path, question_ids: list[str], *, with_text: Optional[bool] = None,
                    must_not_path: Optional[Path] = None, env: Optional[dict[str, str]] = None) -> dict[str, Any]:
    """D62: (re)fill just the `<run id>-references` tab from a frozen references folder (the end of the references stage, or `sync --only references`)."""
    run_dir = Path(run_dir)
    on = references_text_on(env) if with_text is None else with_text
    rows = reference_rows(Path(references_dir), question_ids, with_text=on, must_not_path=must_not_path)
    if not rows:
        return {"rows": 0, "tab": ""}
    tab = tab_name(_run_id(answer_store.latest_rows(answer_store.read_jsonl(answer_store.answers_path(run_dir))), run_dir), "references")
    fill_tab(client, tab, REFERENCE_HEADER, rows + ([["note", REFERENCE_NOTE]] if on else []))
    return {"rows": len(rows), "tab": tab}


def _read_question_meta(path: Optional[str]) -> tuple[dict[str, str], dict[str, str], list[str]]:
    """The questions file -> ({id: text}, {id: type}, the ids in the file's order)."""
    if not path:
        return {}, {}, []
    rows: dict[str, dict[str, Any]] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            q = json.loads(line)
            rows[str(q.get("id"))] = q
    return {qid: str(q.get("text") or "") for qid, q in rows.items()}, question_types(rows), list(rows)


def _read_questions(path: Optional[str]) -> dict[str, str]:
    if not path:
        return {}
    out: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            q = json.loads(line)
            out[str(q.get("id"))] = str(q.get("text") or "")
    return out


def _env_from_keys_file(path: str) -> dict[str, str]:
    """Only the sheet lines of a keys file (the vendor keys in it are never read into the result)."""
    env = dict(os.environ)
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        name, _, value = line.partition("=")
        if name.strip() in (ENV_ID, ENV_JUDGE_ID, ENV_SCORES_ID, ENV_KEY_FILE, ENV_API_BASE, ENV_TOKEN_URL) and value.strip():
            env[name.strip()] = value.strip().strip("'\"")
    return env


def use_scores_sheet(text: str, keys_file: Path, say: Callable[[str], None] = print, sleep: Callable[[float], None] = time.sleep) -> int:
    """D81: save the scores sheet in the keys file (that one line; the id is never printed) and run the free check on it. `same` empties the line, so the
    score stage goes to the one sheet again. D86: that sheet is the RESULTS sheet: it receives only the tabs named in RESULTS_TABS (parameters, cells, models, test3)."""
    try:
        if text.strip().lower() == "same":
            set_env_line(keys_file, ENV_SCORES_ID, "")
            say("Everything goes to the one sheet again (no separate results sheet).")
            return 0
        sid = parse_sheet_id(text, "the sheet address")
    except SheetError as exc:
        say("STOPPED: %s" % exc.message)
        return 1
    set_env_line(keys_file, ENV_SCORES_ID, sid)
    say("Saved: that is now the results sheet; it receives only the %s tabs of a run (its id is in the keys file, not shown here); everything else goes to the main sheet." % results_tabs_words())
    result = check_scores(_env_from_keys_file(str(keys_file)), sleep=sleep)
    if result is None:
        say("It is the same sheet as the answers, so everything stays in one sheet.")
        return 0
    say("%-5s %s: %s" % result)
    return 1 if result[0] == "FAIL" else 0


def use_judge_sheet(text: str, keys_file: Path, say: Callable[[str], None] = print, sleep: Callable[[float], None] = time.sleep) -> int:
    """D103: save the JUDGE sheet in the keys file (that one line; the id is never printed) and run the free check on it. `same` empties the line, so the judge tabs go to the
    answers sheet again. The judge sheet receives every tab that is neither a live tab (answers, lanes) nor a results tab (RESULTS_TABS)."""
    try:
        if text.strip().lower() == "same":
            set_env_line(keys_file, ENV_JUDGE_ID, "")
            say("The judge tabs go to the answers sheet again (no separate judge sheet).")
            return 0
        sid = parse_sheet_id(text, "the sheet address")
    except SheetError as exc:
        say("STOPPED: %s" % exc.message)
        return 1
    set_env_line(keys_file, ENV_JUDGE_ID, sid)
    say("Saved: that is now the judge sheet; it receives every tab of a run except the %s tabs (answers sheet) and the %s tabs (results sheet) (its id is in the keys file, not shown here)." % (
        " and ".join(LIVE_TABS), ", ".join(RESULTS_TABS)))
    result = check_judge(_env_from_keys_file(str(keys_file)), sleep=sleep)
    if result is None:
        say("It is the same sheet as the answers, so the judge tabs stay in the answers sheet.")
        return 0
    say("%-5s %s: %s" % result)
    return 1 if result[0] == "FAIL" else 0


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="The live Google Sheet of the benchmark (D46). Nothing here prints a sheet id, a key or a row.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_check = sub.add_parser("check", help="free: is the key accepted and the sheet reachable?")
    p_check.add_argument("--keys-file", help="read %s and %s from this file (default: the environment)" % (ENV_ID, ENV_KEY_FILE))
    p_sync = sub.add_parser("sync", help="rebuild the answers tab of a run from its answers.jsonl, and its scores tab from scoring/ when there are scores")
    p_sync.add_argument("run", help="the run folder (data/benchmark/runs/<run id>) or its answers.jsonl")
    p_sync.add_argument("--questions", help="the private questions file: adds the question text column")
    p_sync.add_argument("--only", choices=("answers", "scores", "references"),
                        help="rebuild just that tab (default: the answers tab, and the scores tab with the judge-setup, cells and references tabs if the run has scores)")
    p_sync.add_argument("--references-dir", help="with --only references: the frozen references folder (default: the one the judge setup names)")
    p_sync.add_argument("--must-not-include", help="with --only references: the private must-not-include list (adds its entries)")
    p_sync.add_argument("--references-text", choices=("on", "off"), help="the full reference text in the references tab (default on, D64; %s=0 switches it off)" % REFERENCE_TEXT_ENV)
    p_sync.add_argument("--keys-file")
    p_scores = sub.add_parser("use-scores-sheet", help="D81: send the score stage to another sheet: saves its address in the keys file (never printed) and checks it")
    p_scores.add_argument("sheet", help="the other sheet's address or id, or the word 'same' to send everything to the one sheet again")
    p_scores.add_argument("--keys-file", default=str(REPO / "benchmark" / "private" / "benchmark_keys.env"))
    p_judge = sub.add_parser("use-judge-sheet", help="D103: send the judge tabs (scores, by-cell, judge-setup, references, judge-comparison) to another sheet: saves its address in the keys file (never printed) and checks it")
    p_judge.add_argument("sheet", help="the judge sheet's address or id, or the word 'same' to send the judge tabs to the answers sheet again")
    p_judge.add_argument("--keys-file", default=str(REPO / "benchmark" / "private" / "benchmark_keys.env"))
    p_setup = sub.add_parser("setup", help="guided one-time setup: opens the Google pages, installs the downloaded key, saves the sheet address, checks")
    p_setup.add_argument("--downloads", default=str(Path.home() / "Downloads"), help="where the browser saves the key file")
    p_setup.add_argument("--keys-file", default=str(REPO / "benchmark" / "private" / "benchmark_keys.env"))
    args = ap.parse_args(argv)
    if args.cmd == "setup":
        env0 = _env_from_keys_file(args.keys_file) if Path(args.keys_file).is_file() else dict(os.environ)
        dest = Path((env0.get(ENV_KEY_FILE) or "").strip() or DEFAULT_KEY_FILE).expanduser()
        try:
            return setup(downloads=Path(args.downloads), keys_file=Path(args.keys_file), key_dest=dest if dest.is_absolute() else REPO / dest)
        except (KeyboardInterrupt, EOFError):
            print("\nStopped. Nothing is lost: run it again and it continues where the files are.")
            return 1
    if args.cmd == "use-scores-sheet":
        return use_scores_sheet(args.sheet, Path(args.keys_file))
    if args.cmd == "use-judge-sheet":
        return use_judge_sheet(args.sheet, Path(args.keys_file))
    env = _env_from_keys_file(args.keys_file) if args.keys_file else None
    if args.cmd == "check":
        level, name, detail = check(env)
        print("%-5s %s: %s" % (level, name, detail))
        others = [x for x in (check_judge(env), check_scores(env)) if x]                       # D103: the judge sheet and the results sheet, when they are separate; each says which one
        for other in others:
            print("%-5s %s: %s" % other)
        return 1 if "FAIL" in [level] + [o[0] for o in others] else 0
    try:
        cfg = config_from_env(env)                                      # D103: the answers sheet: the answers tab (and the lanes tab, written live)
        if cfg is None:
            print("STOPPED: %s is not set." % ENV_ID)
            return 2
        jcfg = judge_config_from_env(env) if judge_sheet_state(env) == "separate" else None        # D103: the judge sheet: scores, judge-setup, references and every tab but the live and results ones
        scfg = scores_config_from_env(env) if scores_sheet_state(env) == "separate" else None      # D86: the results sheet, only for RESULTS_TABS
        run = Path(args.run)
        folder = run.parent if run.is_file() else run
        client = SheetClient(cfg, ServiceAccountAuth(cfg))
        jclient = SheetClient(jcfg, ServiceAccountAuth(jcfg)) if jcfg is not None else client     # no separate judge sheet: the judge tabs go to the answers sheet, as before D103
        sclient = SheetClient(scfg, ServiceAccountAuth(scfg)) if scfg is not None else None
        texts, qtypes, order = _read_question_meta(args.questions)
        text_switch = None if not args.references_text else args.references_text == "on"
        if args.only in (None, "answers"):
            print("sent %d row(s) to the answers tab" % sync_run(client, folder, texts, qtypes, order)["rows"])
        if args.only in (None, "scores"):
            done = sync_scores(jclient, folder, results_client=sclient)
            if done["rows"]:
                print("sent %d row(s) to the scores tab" % done["rows"])
                for kind, n in (done.get("judge_tabs") or {}).items():
                    print("%s tab: %s" % (kind, n))
            elif args.only == "scores":
                print("STOPPED: no scores found (scoring/scores.jsonl in the run folder is missing or empty).")
                return 1
        if args.only == "references":
            judge_setup = _read_json(folder / "scoring" / "judge_setup.json")
            refs_dir = args.references_dir or str(judge_setup.get("references_dir") or "")
            if not refs_dir or not Path(refs_dir).is_dir():
                print("STOPPED: no frozen references folder (give --references-dir, or score the run first so its judge setup names one).")
                return 1
            qids = list(texts) or list(judge_setup.get("question_sha256") or {})
            done = sync_references(jclient, folder, Path(refs_dir), qids, with_text=text_switch,
                                   must_not_path=Path(args.must_not_include) if args.must_not_include else None)
            print("sent %d row(s) to the references tab" % done["rows"] if done["rows"] else "STOPPED: no frozen reference found for those questions.")
    except SheetError as exc:
        print("STOPPED (%s): %s" % (exc.kind, exc.message))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
