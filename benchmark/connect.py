# Last updated: 2026-12-22 16:29 UTC · Claude (Sonnet 5.5, advisory) · D103: check_judge_sheet (the separate judge sheet, free, words only) · earlier 2026-12-21 23:42 UTC · Claude (Sonnet 5.5, advisory 2) · D94: check_cards_table for the improved local graph lane · earlier 2026-12-21 22:49 UTC · Claude (Sonnet 5.5, advisory) · D91: the retrieval models are also looked up on DeepInfra's public model page (a reranker is not in the list) · earlier 2026-12-21 22:25 UTC · Claude (Sonnet 5.5, advisory) · D87: lane check for the local graph cell (read-only selects, names only, retrieval models) · earlier 2026-12-21 21:26 UTC · Claude (Sonnet 5.5, advisory) · D82: lane check for the calibration cell (deepinfra:<model>: the public model list, like the judge) · earlier 2026-12-21 18:24 UTC · Claude (Sonnet 5.5, advisory 2) · D81 check_scores_sheet: the separate scores sheet checked like the main one (free; names no id) · earlier 2026-12-20 16:39 UTC · Claude (Sonnet 5.5, advisory 2) · D50: a model cut into several lanes by thinking level (Gemini Carbon) is checked once, per provider and model · earlier 2026-12-20 15:11 UTC · Claude (Sonnet 5.5, advisory 2) · free live-sheet check and free Langfuse auth check (D46) · earlier 2026-12-20 14:34 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D44, Lior: "create all the lanes for connecting + running the api models"): a free connect check for every lane
"""The connect step: before any answer is asked, every lane proves its connection WITHOUT spending anything (D44).

For each lane of benchmark/lanes.py (the Oracle lane has its own preflight in full_run) and for the judge:
    anthropic:<model>   client.models.retrieve(<model>)          the key is accepted, the model id exists; the rate limits it reports are printed
    openai:<model>      GET /v1/models/<model>                   same
    google:<model>      GET /v1beta/models/<model>               same
    judge:deepinfra     the public model list                    the pinned judge model is still offered (no key is sent: the first call with the
                                                                 key is the smoke test's judge stage)
    deepinfra:<model>   the public model list                    D82: the calibration cell; its pinned model is still offered (the key itself is the judge's)
    local:graph-curated Anthropic models.retrieve for the answer model, then (D87) the environment NAMES the cell needs, the curated graph store and the sources
                        table opened READ-ONLY (a `select`), and the embedding and reranker models in DeepInfra's public list (a model missing from it is a warn:
                        the list may not carry inference-only models; the first answer settles it)
These are listing calls: no tokens are generated and nothing is billed. A refused key is a FAIL. An id that the listing does not know is a WARN only:
a vendor's listing and its answer endpoint do not always share every alias, and the smoke test settles it with one real answer.
What is printed: the lane, pass/warn/FAIL, and the numbers of the rate-limit headers (requests and tokens per minute): never a key.
"""
from __future__ import annotations

import contextlib
import json
from dataclasses import dataclass, field
from typing import Any, Optional

from . import deepinfra_adapter, judge as judge_mod, sheet_sync
from .fakes import FakeDeepInfraServer
from .lanes import is_oracle_lane, lane_layout, provider_of_lane
from .redact import redact
from .vendor_http import VendorError

PASS, WARN, FAIL = "pass", "warn", "FAIL"
Check = tuple[str, str, str]                     # (name, level, detail)


@dataclass
class LaneCheck:
    lane: str
    checks: list[Check] = field(default_factory=list)
    limits: dict[str, str] = field(default_factory=dict)

    @property
    def level(self) -> str:
        levels = {lv for _, lv, _ in self.checks}
        return FAIL if FAIL in levels else WARN if WARN in levels else PASS

    def to_json(self) -> dict[str, Any]:
        return {"lane": self.lane, "level": self.level, "limits": self.limits,
                "checks": [{"name": n, "level": lv, "detail": d} for n, lv, d in self.checks]}


def rate_limit_facts(headers: dict[str, str]) -> dict[str, str]:
    """Only the headers that state a limit or what is left of it (numbers and reset times), whatever the vendor calls them."""
    out: dict[str, str] = {}
    for k, v in (headers or {}).items():
        kl = str(k).lower()
        if ("ratelimit" in kl or "rate-limit" in kl) and ("limit" in kl or "remaining" in kl or "reset" in kl):
            out[kl] = str(v)[:40]
    return dict(sorted(out.items()))


def _status_check(status: Optional[int], who: str, model: str) -> Check:
    if status in (401, 403):
        return ("key", FAIL, "%s refused the key (HTTP %s)." % (who, status))
    if status == 404:
        return ("model", WARN, "%s does not list the id %r (HTTP 404): check the spelling; the smoke test settles it with one answer." % (who, model))
    if status == 429:
        return ("rate limit", WARN, "%s answered HTTP 429 to a listing call: the key is already at its limit." % who)
    return ("reachable", FAIL, "%s answered HTTP %s." % (who, status))


def check_anthropic(client: Any, model: str) -> tuple[list[Check], dict[str, str]]:
    headers: dict[str, str] = {}
    try:
        try:
            raw = client.models.with_raw_response.retrieve(model)
            headers = {str(k).lower(): str(v) for k, v in raw.headers.items()}
            raw.parse()
        except AttributeError:                                           # an SDK without raw responses: the call itself still proves key and id
            client.models.retrieve(model)
    except Exception as exc:                                             # the SDK's typed errors are matched by status code, as the adapter does
        status = getattr(exc, "status_code", None)
        if status is not None:
            return [_status_check(status, "Anthropic", model)], {}
        return [("reachable", FAIL, "Anthropic did not answer (%s): %s" % (type(exc).__name__, redact(str(exc))[:120]))], {}
    return [("key", PASS, "Anthropic accepted the key"), ("model", PASS, "model %s is listed" % model)], rate_limit_facts(headers)


def check_http(client: Any, who: str, path: str, model: str) -> tuple[list[Check], dict[str, str]]:
    try:
        status, headers, _text = client.get(path, timeout=30.0)
    except (ConnectionError, TimeoutError) as exc:
        return [("reachable", FAIL, "%s did not answer: %s" % (who, redact(str(exc) or type(exc).__name__)))], {}
    if status == 200:
        return [("key", PASS, "%s accepted the key" % who), ("model", PASS, "model %s is listed" % model)], rate_limit_facts(headers)
    return [_status_check(status, who, model)], rate_limit_facts(headers)


def check_judge(live: bool, config: Optional[judge_mod.JudgeConfig] = None, stack: Optional[contextlib.ExitStack] = None) -> LaneCheck:
    cfg = config or judge_mod.JudgeConfig()
    lane = LaneCheck("judge:deepinfra")
    try:
        if live:
            client = judge_mod.DeepInfraClient(judge_mod.api_key_from_env())
        else:
            fake = (stack or contextlib.ExitStack()).enter_context(FakeDeepInfraServer())
            client = judge_mod.DeepInfraClient(fake.key, fake.url)
        entry = judge_mod.catalog_entry(client, cfg.model)
    except (judge_mod.JudgeError, ConnectionError, TimeoutError) as exc:
        lane.checks.append(("reachable", FAIL, redact(str(exc) or "DeepInfra did not answer")[:160]))
        return lane
    lane.checks.append(("model", PASS if entry else FAIL, ("judge model %s is offered" % cfg.model) if entry
                        else "judge model %s is not in DeepInfra's model list any more" % cfg.model))
    lane.checks.append(("key", WARN, "not tested here (the public list needs no key): the smoke test's judge stage makes the first call with it"))
    return lane


def check_calibration_lane(model: str, live: bool, stack: Optional[contextlib.ExitStack] = None) -> list[Check]:
    """D82: the calibration cell (DeepSeek on DeepInfra) checked like the judge: the public model list still offers its pinned model. The key is the judge's, so the
    first call with it is the smoke test's; a missing key was already a FAIL when the client was built (`run_pilot.build_vendor_clients`)."""
    api_model = deepinfra_adapter.MODELS.get(model, model)
    try:
        if live:
            client = judge_mod.DeepInfraClient(judge_mod.api_key_from_env())
        else:
            fake = (stack or contextlib.ExitStack()).enter_context(FakeDeepInfraServer())
            client = judge_mod.DeepInfraClient(fake.key, fake.url)
        entry = judge_mod.catalog_entry(client, api_model)
    except (judge_mod.JudgeError, ConnectionError, TimeoutError) as exc:
        return [("reachable", FAIL, redact(str(exc) or "DeepInfra did not answer")[:160])]
    return [("model", PASS if entry else FAIL, ("calibration model %s is offered" % api_model) if entry
             else "calibration model %s is not in DeepInfra's model list any more" % api_model),
            ("key", WARN, "not tested here (the public list needs no key): the calibration run's first answer makes the first call with it")]


def _deepinfra_model_known(model: str) -> Optional[dict[str, Any]]:
    """Is `model` offered by DeepInfra? First the public OpenAI-style list (chat and embedding models), then the model's own public page (a reranker is inference-only and is
    not in that list, but its page `/models/<name>` answers 200 with its name). No key is sent for either; free."""
    entry = judge_mod.catalog_entry(judge_mod.DeepInfraClient(judge_mod.api_key_from_env()), model)
    if entry:
        return entry
    status, _, text = judge_mod.DeepInfraClient(judge_mod.api_key_from_env(), "https://api.deepinfra.com").request("GET", "/models/" + model, timeout=60.0, auth=False)
    try:
        page = json.loads(text) if status == 200 else None
    except ValueError:
        page = None
    return {"id": model, "page": True} if isinstance(page, dict) and page.get("model_name") == model else None


def check_cards_table(live: bool, *, environ: Optional[dict[str, str]] = None) -> list[Check]:
    """D94: the card table of the improved local graph cell. Dry run: the fake table stands in. Live: the file is read (a path, never a key): missing or unreadable = FAIL; a table
    built without the sample/replicate extraction = warn (the cards then carry no sample line); otherwise pass with the counts and the hash that every answer will record."""
    from . import graph_improved
    if not live:
        return [("card table", PASS, "dry run: a synthetic card table stands in")]
    try:
        book = graph_improved.load_book(environ)
    except Exception as exc:
        return [("card table", FAIL, str(exc)[:240])]
    recorded = sum(1 for c in book.cards.values() if c.recorded)
    detail = "%d cards, %d with study details, hash %s" % (len(book.cards), recorded, book.sha256[:12])
    if not book.extraction_done:
        return [("card table", WARN, detail + "; built without the sample/replicate extraction")]
    return [("card table", PASS, detail + "; sample/replicate extraction included")]


def check_graph_local(live: bool, *, environ: Optional[dict[str, str]] = None, connect: Optional[Any] = None, catalog: Optional[Any] = None) -> list[Check]:
    """D87: the free checks of the local graph cell besides its Anthropic answer model. Names only for the environment; a read-only `select` on the graph store and on the
    sources table (nothing is written, nothing is billed); the embedding and reranker models in DeepInfra's public list. Dry run: nothing is opened (the fakes are used).
    `connect(dsn, what)`, `catalog(model)` (tests): replace the real connection and the real model list."""
    import os
    from . import graph_local
    if not live:
        return [("graph store", PASS, "dry run: the fakes stand in for the curated store, the sources table and the retrieval models")]
    env = os.environ if environ is None else environ
    out: list[Check] = []
    missing = [n for n in (graph_local.ENV_GRAPH_DSN, graph_local.ENV_SOURCES_DSN) + (graph_local.ENV_DEEPINFRA_KEYS[0],) if not (env.get(n) or "").strip()
               and not (n == graph_local.ENV_DEEPINFRA_KEYS[0] and any((env.get(k) or "").strip() for k in graph_local.ENV_DEEPINFRA_KEYS))]
    if missing:
        return [("environment", FAIL, "not set: %s (names only; the values are never printed)" % ", ".join(missing))]
    out.append(("environment", PASS, "the graph store, sources and DeepInfra names are set"))
    from .run_pilot import _read_only_connection
    open_conn = connect or _read_only_connection
    for name, what, sql in ((graph_local.ENV_GRAPH_DSN, "graph store", "select count(*) from (select 1 from lightrag_vdb_chunks_baai_bge_m3_1024d where workspace='default' limit 1000) t"),
                            (graph_local.ENV_SOURCES_DSN, "sources database", "select count(*) from sources")):
        try:
            conn = open_conn(env[name], what)
            try:
                cur = conn.cursor()
                cur.execute(sql)
                n = cur.fetchone()[0]
            finally:
                conn.close()
            out.append((what, PASS if n else WARN, "opened read-only, rows present" if n else "opened read-only but the table is empty"))
        except VendorError as exc:
            out.append((what, FAIL, redact(str(exc))[:200]))
        except Exception as exc:                                         # a driver error: its type only, never its text (it may hold the address)
            out.append((what, FAIL, "the read-only select failed (%s)" % type(exc).__name__))
    try:
        look = catalog or _deepinfra_model_known
        for label, model in (("embedding model", graph_local.EMBED_MODEL), ("reranker model", graph_local.RERANK_MODEL)):
            listed = look(model)
            out.append((label, PASS if listed else WARN, ("%s is listed" % model) if listed
                        else "%s is not in the public model list (inference-only models may not be listed): the first answer settles it" % model))
    except (judge_mod.JudgeError, ConnectionError, TimeoutError, VendorError) as exc:
        out.append(("models", WARN, "the public model list could not be read: %s" % redact(str(exc))[:120]))
    return out


def _langfuse_client() -> Any:
    from langfuse import get_client                                       # the package is only needed when Langfuse is on
    return get_client()


def check_langfuse(live: bool, *, names_set: Optional[bool] = None, factory: Any = None) -> Optional[LaneCheck]:
    """Langfuse (on by default for a live run): the SDK's own free `auth_check()`: nothing is billed and no text is sent. Only pass or FAIL is
    printed. None in a dry run (a dry run never sends a trace). `names_set` (tests): whether the three LANGFUSE_* names are set."""
    if not live:
        return None
    import os
    lc = LaneCheck("langfuse")
    if names_set is None:
        names_set = all(os.environ.get(n) for n in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL"))
    if not names_set:
        lc.checks.append(("keys", WARN, "the LANGFUSE_* names are not all set (listed above), so the check is skipped; pass --no-langfuse to run without Langfuse"))
        return lc
    try:
        accepted = bool((factory or _langfuse_client)().auth_check())
    except ImportError:
        lc.checks.append(("package", FAIL, "the langfuse package is not installed for this python (pip install langfuse), or pass --no-langfuse"))
        return lc
    except Exception as exc:                                              # whatever the SDK raises: its type only, never its text
        lc.checks.append(("auth", FAIL, "the Langfuse check failed (%s)" % type(exc).__name__))
        return lc
    lc.checks.append(("auth", PASS if accepted else FAIL, "Langfuse accepted the keys (free check, nothing sent)" if accepted
                      else "Langfuse refused the keys or could not be reached"))
    return lc


def check_sheet(live: bool, env: Optional[dict[str, str]] = None) -> Optional[LaneCheck]:
    """The live Google Sheet (D46): free (one token, one metadata read, no row written). None in a dry run with no sheet configured.
    A sheet that is configured but cannot work is a FAIL when live, so it is fixed before any money is spent (`--sheet off` skips it)."""
    lc = LaneCheck("sheet:google")
    if not live:
        try:
            cfg = sheet_sync.config_from_env(env)
        except sheet_sync.SheetError as exc:
            lc.checks.append(("sheet", WARN, exc.message))
            return lc
        if cfg is None:
            return None
        lc.checks.append(("sheet", PASS, "configured; not tested in a dry run (a dry run never writes to the real sheet unless --sheet on)"))
        return lc
    level, name, detail = sheet_sync.check(env)
    lc.checks.append((name, {"pass": PASS, "warn": WARN}.get(level, FAIL), detail))
    return lc


def check_scores_sheet(live: bool, env: Optional[dict[str, str]] = None) -> Optional[LaneCheck]:
    """D81: the SEPARATE scores sheet (BENCHMARK_SCORES_SHEET_ID), checked like the main one: free, no row written. None when the scores go to the same sheet as the answers
    (`check_sheet` covers it) or when no sheet is configured. A separate sheet that cannot work is a FAIL when live (the scores are safe in scoring/scores.jsonl either way,
    but a sheet that is not shared with the service account is better found before the run than at its end). Names no id."""
    if sheet_sync.scores_sheet_state(env) != "separate":
        return None
    lc = LaneCheck("sheet:google-scores")
    if not live:
        lc.checks.append(("scores sheet", PASS, "a separate scores sheet is configured; not tested in a dry run (a dry run never writes to the real sheet unless --sheet on)"))
        return lc
    found = sheet_sync.check_scores(env)
    if found is None:
        return None
    level, name, detail = found
    lc.checks.append((name, {"pass": PASS, "warn": WARN}.get(level, FAIL), detail))
    return lc


def check_judge_sheet(live: bool, env: Optional[dict[str, str]] = None) -> Optional[LaneCheck]:
    """D103: the SEPARATE judge sheet (BENCHMARK_JUDGE_SHEET_ID), checked like the others: free, no row written. None when the judge tabs go to the answers sheet (`check_sheet` covers it) or when
    no sheet is configured. A separate judge sheet that cannot work is a FAIL when live: the scores are safe in scoring/scores.jsonl either way, but a sheet that is not shared with the
    service account is better found before the run than at its end. The check says "judge sheet" in words and names no id."""
    if sheet_sync.judge_sheet_state(env) != "separate":
        return None
    lc = LaneCheck("sheet:google-judge")
    if not live:
        lc.checks.append(("judge sheet", PASS, "a separate judge sheet is configured; not tested in a dry run (a dry run never writes to the real sheet unless --sheet on)"))
        return lc
    found = sheet_sync.check_judge(env)
    if found is None:
        return None
    level, name, detail = found
    lc.checks.append((name, {"pass": PASS, "warn": WARN}.get(level, FAIL), detail))
    return lc


def check_lanes(cells: list[Any], *, live: bool, stack: contextlib.ExitStack, judge: bool = True,
                clients: Optional[dict[str, Any]] = None) -> list[LaneCheck]:
    """One LaneCheck per non-Oracle lane (and the judge). `clients` (tests): {"anthropic": client, "openai": client, "google": client} instead of
    the real or fake ones. A lane whose key is missing is a FAIL of that lane only; the others are still checked."""
    from . import run_pilot                                              # late: run_pilot imports lanes, not this module
    out: list[LaneCheck] = []
    by_provider: dict[str, list[Any]] = {}
    for lane, lane_cells in lane_layout(cells).items():                  # D50: a provider cut into lanes by level (Gemini Carbon) is one key, one check
        if not is_oracle_lane(lane):
            by_provider.setdefault(provider_of_lane(lane), []).extend(lane_cells)
    for lane, lane_cells in by_provider.items():
        lc = LaneCheck(lane)
        family, model = lane.split(":", 1)
        try:
            if clients is not None:
                client = clients[family]
            else:
                anth, http = run_pilot.build_vendor_clients(lane_cells, live, stack)
                client = anth if family in ("anthropic", "local") else http[family]
            if family == "anthropic":
                lc.checks, lc.limits = check_anthropic(client, model)
            elif family == "local":                                      # D87: the local graph cell: its answer model, then its database and retrieval checks
                lc.checks, lc.limits = check_anthropic(client, lane_cells[0].model)
                lc.checks = lc.checks + check_graph_local(live)
                if any(getattr(c, "kind", "") == "graph-improved" for c in lane_cells):          # D94: the improved cell also needs its card table
                    lc.checks = lc.checks + check_cards_table(live)
            elif family == "deepinfra":
                lc.checks = check_calibration_lane(model, live, stack) if clients is None else [("model", PASS, "calibration model checked by the caller's client")]
            elif family == "openai":
                lc.checks, lc.limits = check_http(client, "OpenAI", "/v1/models/" + model, model)
            else:
                lc.checks, lc.limits = check_http(client, "Google", "/v1beta/models/" + model, model)
        except VendorError as exc:
            lc.checks = [("key", FAIL, redact(str(exc)))]
        except Exception as exc:                                         # a bug here is a finding for this lane, never a crash of the preflight
            lc.checks = [("connect", FAIL, "%s: %s" % (type(exc).__name__, redact(str(exc))[:120]))]
        out.append(lc)
    if judge:
        out.append(check_judge(live, stack=stack))
    return out

