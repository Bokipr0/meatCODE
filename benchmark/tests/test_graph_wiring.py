# Last updated: 2026-12-22 23:58 UTC · Claude (Fable 5.2) for Lior · 1 test: the live graph cells read the lookup file of unlisted graph documents · earlier 2026-12-21 23:38 UTC · Claude (Sonnet 5.5, advisory 2) · D94: run 1 has the improved local cell · earlier 2026-12-21 22:47 UTC · Claude (Sonnet 5.5, advisory 2) · the two synthetic database passwords are 5 characters so the auto-commit job no longer refuses the file as secret-like (it refused it from 22:28 UTC) · earlier 2026-12-21 22:31 UTC · Claude (Sonnet 5.5, advisory) · NEW (D87 wiring): tests for how the local graph cell (`local:graph-curated`, benchmark/graph_local.py) is wired into run_pilot, lanes, report, connect, smoke, sheet_sync and fakes; fakes only, no network, no database, no cost
"""Run:  /usr/local/bin/python3 benchmark/tests/test_graph_wiring.py   (from anywhere)

The CORE of the cell (retrieval, context, adapter) is tested in test_graph_local.py. This file tests the WIRING: that the runner reads the spec string, plans the
cost, names the environment (names only), opens the databases read-only and never prints an address, puts the cell on its own lane, labels it, checks it before
the run (connect) and after one answer (smoke), and shows it in the cells tab of the sheet."""
import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmark import answer_record, connect, graph_local, lanes, report, run_pilot, sheet_sync, smoke
from benchmark.answer_record import cell_id
from benchmark.fakes import GRAPH_HASH_ONE, FakeGraphTools, fake_graph_parts
from benchmark.graph_local import GraphLocalAdapter, GraphLocalCell
from benchmark.run_pilot import RUN1_CELLS, arm_vendor, build_graph_adapter, env_report, estimate, main as pilot_main, parse_cells, settings_of
from benchmark.vendor_http import VendorError

CELL = "meatcode:meatcode:graph-curated:high"
GRAPH_ADDRESS = "postgresql://graphuser:G9x4k@graph-host.invalid/graphdb"
SOURCES_ADDRESS = "postgresql://srcuser:S7q2m@sources-host.invalid/sourcedb"
ENV = {"ANTHROPIC_API_KEY": "sk-ant-synthetic", "DEEPINFRA_API_KEY": "di-synthetic", graph_local.ENV_GRAPH_DSN: GRAPH_ADDRESS, graph_local.ENV_SOURCES_DSN: SOURCES_ADDRESS}
SECRETS = ("G9x4k", "S7q2m", "graph-host.invalid", "sources-host.invalid", "sk-ant-synthetic", "di-synthetic")


class FakeCursor:
    def __init__(self, conn):
        self.conn, self._rows = conn, []

    def execute(self, sql, args=None):
        self.conn.sql.append(sql)
        if self.conn.fail_with:
            raise self.conn.fail_with
        low = " ".join(sql.split()).lower()
        if low.startswith("select count(*)"):
            self._rows = [(self.conn.count,)]
        elif "from sources where url ilike" in low:
            self._rows = []
        elif low.startswith("select id, name, year, doi from sources"):
            self._rows = [(195, "Synthetic paper one", 2024, "10.0000/synthetic.one")]
        elif "from source_pdfs" in low:
            self._rows = []
        else:
            self._rows = []

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None


class FakeConn:
    """A stand-in for a psycopg2 connection: records the sql, answers the few queries the cell and the check make."""

    def __init__(self, count=5, fail_with=None):
        self.sql, self.count, self.fail_with, self.closed, self.session = [], count, fail_with, False, None

    def cursor(self):
        return FakeCursor(self)

    def close(self):
        self.closed = True

    def set_session(self, **kw):
        self.session = kw


class Base(unittest.TestCase):
    def tmp(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
        return d

    def pilot(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = pilot_main(argv)
        return code, out.getvalue(), err.getvalue()

    def dry_rows(self, cells="local:graph-curated:high", extra=()):
        d = self.tmp()
        code, out, err = self.pilot(["--cells", cells, "--no-langfuse", "--out", str(d), "--run-id", "tg", *extra])
        self.assertEqual((code, err), (0, ""), out)
        return [json.loads(line) for line in (d / "answers.jsonl").read_text(encoding="utf-8").splitlines()], d


# ---------------------------------------------------------------------------------------------------------------------------
class PilotTests(Base):
    def test_the_cell_is_parsed_with_its_level(self):
        (c,) = parse_cells("local:graph-curated:high")
        self.assertIsInstance(c, GraphLocalCell)
        self.assertEqual((c.cell, c.level, c.model), (CELL, "high", "claude-sonnet-5-5"))
        self.assertEqual(parse_cells("local:graph-curated")[0].level, "high")
        self.assertEqual(parse_cells("local:graph-curated:low")[0].cell, "meatcode:meatcode:graph-curated:low")

    def test_an_unknown_local_cell_or_level_stops_at_parsing(self):
        with self.assertRaises(ValueError):
            parse_cells("local:graph-nothing:high")
        with self.assertRaises(ValueError):
            parse_cells("local:graph-curated:none")

    def test_run_1_has_one_local_cell_the_improved_one_and_not_the_plain_curated_cell(self):
        self.assertEqual([c.cell for c in parse_cells(RUN1_CELLS) if isinstance(c, GraphLocalCell)], ["meatcode:meatcode:graph-improved:high"])   # D94

    def test_the_estimate_is_the_cells_own_figure(self):
        (c,) = parse_cells("local:graph-curated:high")
        self.assertEqual(estimate(c), graph_local.ESTIMATE_USD)
        self.assertEqual(graph_local.ESTIMATE_USD, 0.09)

    def test_arm_vendor_and_settings_are_the_meatcode_ones(self):
        (c,) = parse_cells("local:graph-curated:high")
        self.assertEqual(arm_vendor(c), ("meatcode", "meatcode"))
        self.assertIsInstance(settings_of(c), dict)

    def test_the_environment_check_names_every_name_it_needs_and_no_value(self):
        (c,) = parse_cells("local:graph-curated:high")
        report_ = env_report([c], langfuse=False, judge=False, oracle_env=Path("/nonexistent"), environ=dict(ENV))
        names = [n for n, _ in report_]
        self.assertEqual(sorted(names), sorted(["ANTHROPIC_API_KEY", " or ".join(graph_local.ENV_DEEPINFRA_KEYS), graph_local.ENV_GRAPH_DSN, graph_local.ENV_SOURCES_DSN]))
        self.assertTrue(all(ok for _, ok in report_))
        self.assertFalse(any(sec in json.dumps(report_) for sec in SECRETS))

    def test_a_missing_name_is_reported_and_an_empty_one_counts_as_missing(self):
        (c,) = parse_cells("local:graph-curated:high")
        env = {k: v for k, v in ENV.items() if k != graph_local.ENV_SOURCES_DSN}
        env[graph_local.ENV_GRAPH_DSN] = ""
        got = dict(env_report([c], langfuse=False, judge=False, oracle_env=Path("/nonexistent"), environ=env))
        self.assertFalse(got[graph_local.ENV_GRAPH_DSN])
        self.assertFalse(got[graph_local.ENV_SOURCES_DSN])
        self.assertTrue(got["ANTHROPIC_API_KEY"])

    def test_the_judges_key_is_named_once_when_the_judge_is_in_the_check(self):
        (c,) = parse_cells("local:graph-curated:high")
        names = [n for n, _ in env_report([c], langfuse=False, judge=True, oracle_env=Path("/nonexistent"), environ=dict(ENV))]
        self.assertEqual(sum(1 for n in names if "DEEPINFRA" in n), 1)

    def test_the_lane_and_the_label(self):
        (c,) = parse_cells("local:graph-curated:high")
        self.assertEqual(lanes.provider_lane(c), "local:graph-curated")
        self.assertEqual(lanes.lane_of(c), "local:graph-curated")
        self.assertEqual(report.cell_label(CELL), "MeatCODE graph, curated (local)")

    def test_a_dry_run_beside_other_cells_gives_meatcode_answers_with_the_retrieval_block(self):
        rows, d = self.dry_rows("local:graph-curated:high,sonnet-5-5:low,oracle:graph", extra=("--repetitions", "2"))
        mine = [r for r in rows if r["cell_id"] == CELL]
        self.assertEqual(len(rows), 2 * 3 * 2)
        self.assertEqual(len(mine), 4)
        self.assertEqual({r["status"] for r in rows}, {"ok"})
        self.assertEqual({(r["arm"], r["vendor"], r["model_requested"]) for r in mine}, {("meatcode", "meatcode", "claude-sonnet-5-5")})
        for r in mine:
            self.assertEqual(r["settings"]["graph_source"], "curated_graph_local")
            self.assertTrue(r["settings"]["keyword_condensing"])
            self.assertGreater(r["settings"]["retrieval"]["chunks_kept"], 0)
            self.assertEqual(len(r["sources"]), 2)
            self.assertEqual(r["search_count_logged"], 0)
        self.assertEqual(len({r["trace_id"] for r in rows}), len(rows))

    def test_the_screen_line_counts_sources_not_searches_and_no_leak_check_runs(self):
        d = self.tmp()
        code, out, err = self.pilot(["--cells", "local:graph-curated:high,sonnet-5-5:low", "--no-langfuse", "--out", str(d), "--run-id", "tl"])
        self.assertEqual((code, err), (0, ""))
        mine = [line for line in out.splitlines() if line.strip().startswith(CELL)]
        theirs = [line for line in out.splitlines() if line.strip().startswith("models:anthropic")]
        self.assertTrue(mine and theirs)
        self.assertTrue(all("sources 2" in line and "searches" not in line for line in mine), mine)
        self.assertTrue(all("searches" in line for line in theirs), theirs)
        rows = [json.loads(x) for x in (d / "answers.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertTrue(all(r["leak_flags"] == [] for r in rows if r["cell_id"] == CELL))

    def test_with_lanes_the_cell_runs_on_a_lane_of_its_own(self):
        rows, d = self.dry_rows("local:graph-curated:high,sonnet-5-5:low", extra=("--lanes", "auto"))
        events = [json.loads(x) for x in (d / "lanes.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual({e["lane"] for e in events}, {"local:graph-curated", "anthropic:claude-sonnet-5-5"})
        self.assertEqual({e["cell_id"] for e in events if e["lane"] == "local:graph-curated"}, {CELL})

    def test_the_persona_and_the_question_stay_out_of_the_records(self):
        d = self.tmp()
        marker = "PERSONA-TEXT-MARKER-" + "q" * 12
        persona = d / "persona.txt"
        persona.write_text(marker + " synthetic persona.", encoding="utf-8")
        out = d / "run"
        code, _, err = self.pilot(["--cells", "local:graph-curated:high", "--no-langfuse", "--out", str(out), "--run-id", "tp", "--system-file", str(persona)])
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn(marker, (out / "answers.jsonl").read_text(encoding="utf-8"))

    def test_a_live_run_without_the_database_names_stops_naming_them_and_prints_no_value(self):
        env = {"ANTHROPIC_API_KEY": "sk-ant-synthetic", "DEEPINFRA_API_KEY": "di-synthetic"}
        with mock.patch.dict("os.environ", env, clear=True):
            code, out, err = self.pilot(["--live", "--confirm-spend", "--cells", "local:graph-curated:high", "--no-langfuse", "--questions", "/nonexistent.jsonl"])
        self.assertEqual(code, 2)
        self.assertIn("STOPPED", err)
        self.assertIn(graph_local.ENV_GRAPH_DSN, err)
        self.assertIn(graph_local.ENV_SOURCES_DSN, err)
        self.assertFalse(any(sec in out + err for sec in SECRETS))


# ---------------------------------------------------------------------------------------------------------------------------
class BuildAdapterTests(Base):
    def build(self, *, connect=None, environ=None, tools=None):
        (c,) = parse_cells("local:graph-curated:high")
        return build_graph_adapter(c, live=True, client=object(), condenser=None, raw=self.tmp(), environ=ENV if environ is None else environ, connect=connect,
                                   tools=tools or FakeGraphTools())

    def test_dry_builds_from_the_fakes_without_any_environment(self):
        (c,) = parse_cells("local:graph-curated:high")
        with mock.patch.dict("os.environ", {}, clear=True):
            adapter = build_graph_adapter(c, live=False, client=object(), condenser=None, raw=self.tmp())
        self.assertIsInstance(adapter, GraphLocalAdapter)

    def test_live_opens_both_databases_with_their_own_address_and_reads_the_sources_once(self):
        opened = []
        conns = []

        def connect(dsn, what):
            opened.append((dsn, what))
            conns.append(FakeConn())
            return conns[-1]
        adapter = self.build(connect=connect)
        self.assertEqual(sorted(opened), sorted([(GRAPH_ADDRESS, "graph store"), (SOURCES_ADDRESS, "sources database")]))
        sources_conn = conns[[w for _, w in opened].index("sources database")]
        self.assertTrue(sources_conn.closed)                                   # the sources connection is closed once the maps are read
        self.assertTrue(any("from sources" in q for q in sources_conn.sql))
        found = adapter.resolver.resolve("doi-%s.txt" % graph_local_hash("10.0000/synthetic.one"))
        self.assertEqual([p["id"] for p in found], [195])

    def test_live_reads_the_lookup_file_of_unlisted_graph_documents_and_a_broken_one_stops_the_run(self):        # 22 Dec (mock finding)
        d = self.tmp()
        f = Path(d) / "unlisted.json"
        f.write_text(json.dumps({"papers": {"some-document.txt": {"id": 910001, "title": "A named document", "doi": None}}}), encoding="utf-8")
        adapter = self.build(connect=lambda dsn, what: FakeConn(), environ={**ENV, graph_local.ENV_UNLISTED_FILE: str(f)})
        got = adapter.resolver.resolve("some-document.txt")[0]
        self.assertEqual((got["id"], got["title"]), (910001, "A named document"))
        adapter = self.build(connect=lambda dsn, what: FakeConn(), environ={**ENV, graph_local.ENV_UNLISTED_FILE: str(Path(d) / "absent.json")})
        self.assertEqual(adapter.resolver.unlisted, {})
        f.write_text("{broken", encoding="utf-8")
        with self.assertRaises(VendorError) as cm:
            self.build(connect=lambda dsn, what: FakeConn(), environ={**ENV, graph_local.ENV_UNLISTED_FILE: str(f)})
        self.assertIn("unlisted.json", str(cm.exception))
        self.assertFalse(any(sec in str(cm.exception) for sec in SECRETS))

    def test_a_missing_name_stops_with_the_name_and_opens_nothing(self):
        for missing in (graph_local.ENV_GRAPH_DSN, graph_local.ENV_SOURCES_DSN):
            opened = []
            env = {k: v for k, v in ENV.items() if k != missing}
            with self.assertRaises(VendorError) as cm:
                self.build(connect=lambda dsn, what: opened.append(what) or FakeConn(), environ=env)
            self.assertIn(missing, str(cm.exception))
            self.assertEqual(opened, [])
            self.assertFalse(any(sec in str(cm.exception) for sec in SECRETS))

    def test_the_real_connection_is_read_only_and_a_failure_never_prints_the_address(self):
        made = {}

        class Boom(Exception):
            pass

        def ok_connect(dsn, connect_timeout=None):
            made["dsn"], made["conn"] = dsn, FakeConn()
            return made["conn"]

        def bad_connect(dsn, connect_timeout=None):
            raise Boom("could not connect to %s" % dsn)
        with mock.patch.dict(sys.modules, {"psycopg2": types.SimpleNamespace(connect=ok_connect)}):
            conn = run_pilot._read_only_connection(GRAPH_ADDRESS, "graph store")
        self.assertIs(conn, made["conn"])
        self.assertEqual(made["conn"].session, {"readonly": True, "autocommit": True})
        with mock.patch.dict(sys.modules, {"psycopg2": types.SimpleNamespace(connect=bad_connect)}):
            with self.assertRaises(VendorError) as cm:
                run_pilot._read_only_connection(GRAPH_ADDRESS, "graph store")
        text = str(cm.exception)
        self.assertIn("graph store", text)
        self.assertIn(graph_local.ENV_GRAPH_DSN, text)
        self.assertFalse(any(sec in text for sec in SECRETS))
        self.assertIsNone(cm.exception.__cause__)                               # the driver's message (it holds the address) is not chained either
        with mock.patch.dict(sys.modules, {"psycopg2": types.SimpleNamespace(connect=bad_connect)}):
            with self.assertRaises(VendorError) as cm2:
                run_pilot._read_only_connection(SOURCES_ADDRESS, "sources database")
        self.assertIn(graph_local.ENV_SOURCES_DSN, str(cm2.exception))


def graph_local_hash(doi):
    from pipeline.benchmark_corpus import graph_file_hash
    return graph_file_hash(doi)


# ---------------------------------------------------------------------------------------------------------------------------
class ConnectTests(Base):
    def lane(self):
        cells = parse_cells("local:graph-curated:high")
        with contextlib.ExitStack() as stack:
            return [x for x in connect.check_lanes(cells, live=False, stack=stack, judge=False)]

    def test_the_lane_is_checked_as_the_anthropic_answer_model_plus_the_graph_store_and_never_as_google(self):
        (lc,) = self.lane()
        self.assertEqual(lc.lane, "local:graph-curated")
        names = [n for n, _, _ in lc.checks]
        self.assertEqual(names[:2], ["key", "model"])
        self.assertIn("graph store", names)
        self.assertTrue(all(level == connect.PASS for _, level, _ in lc.checks), lc.checks)
        self.assertFalse(any("Google" in d for _, _, d in lc.checks))
        self.assertIn("claude-sonnet-5-5", " ".join(d for _, _, d in lc.checks))

    def checks(self, *, environ=None, conns=None, catalog=None):
        conns = conns if conns is not None else {}

        def open_conn(dsn, what):
            conn = conns.get(what) or FakeConn()
            if isinstance(conn, Exception):
                raise conn
            return conn
        return connect.check_graph_local(True, environ=dict(ENV) if environ is None else environ, connect=open_conn, catalog=catalog or (lambda m: {"id": m}))

    def test_a_good_live_check_passes_everything(self):
        got = self.checks()
        self.assertEqual([n for n, _, _ in got], ["environment", "graph store", "sources database", "embedding model", "reranker model"])
        self.assertTrue(all(level == connect.PASS for _, level, _ in got), got)

    def test_the_selects_are_read_only_and_the_connections_are_closed(self):
        graph_conn, sources_conn = FakeConn(), FakeConn()
        self.checks(conns={"graph store": graph_conn, "sources database": sources_conn})
        for conn in (graph_conn, sources_conn):
            self.assertTrue(conn.closed)
            self.assertEqual(len(conn.sql), 1)
            self.assertTrue(conn.sql[0].lstrip().lower().startswith("select"))
        limit = re.search(r"limit\s+(\d+)", graph_conn.sql[0].lower())
        self.assertTrue(limit and int(limit.group(1)) <= 10000, graph_conn.sql[0])          # a bounded count: never a scan of the whole vector table
        self.assertIn("from sources", sources_conn.sql[0].lower())

    def test_missing_names_fail_with_names_only(self):
        for missing in (graph_local.ENV_GRAPH_DSN, graph_local.ENV_SOURCES_DSN):
            env = {k: v for k, v in ENV.items() if k != missing}
            got = self.checks(environ=env)
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0][:2], ("environment", connect.FAIL))
            self.assertIn(missing, got[0][2])
            self.assertFalse(any(sec in got[0][2] for sec in SECRETS))
        got = self.checks(environ={k: v for k, v in ENV.items() if k != "DEEPINFRA_API_KEY"})
        self.assertEqual(got[0][:2], ("environment", connect.FAIL))
        self.assertIn(graph_local.ENV_DEEPINFRA_KEYS[0], got[0][2])
        got = self.checks(environ={**ENV, "BENCHMARK_DEEPINFRA_API_KEY": "di-dedicated", "DEEPINFRA_API_KEY": ""})
        self.assertEqual(got[0][1], connect.PASS)                              # either of the two key names is enough

    def test_an_empty_table_warns_and_an_unreachable_database_fails_without_the_address(self):
        got = {n: (lv, d) for n, lv, d in self.checks(conns={"graph store": FakeConn(count=0)})}
        self.assertEqual(got["graph store"][0], connect.WARN)
        got = {n: (lv, d) for n, lv, d in self.checks(conns={"sources database": VendorError("Could not open the sources database (OperationalError): check X.")})}
        self.assertEqual(got["sources database"][0], connect.FAIL)
        self.assertEqual(got["graph store"][0], connect.PASS)                   # the other database is still checked
        leaky = RuntimeError("connection to server at %s failed" % SOURCES_ADDRESS)
        got = {n: (lv, d) for n, lv, d in self.checks(conns={"graph store": FakeConn(fail_with=leaky)})}
        self.assertEqual(got["graph store"][0], connect.FAIL)
        self.assertIn("RuntimeError", got["graph store"][1])
        self.assertFalse(any(sec in got["graph store"][1] for sec in SECRETS))

    def test_a_retrieval_model_missing_from_the_public_list_is_a_warning_not_a_failure(self):
        got = {n: (lv, d) for n, lv, d in self.checks(catalog=lambda m: None if m == graph_local.RERANK_MODEL else {"id": m})}
        self.assertEqual(got["embedding model"][0], connect.PASS)
        self.assertEqual(got["reranker model"][0], connect.WARN)
        self.assertIn(graph_local.RERANK_MODEL, got["reranker model"][1])

    def test_an_unreadable_model_list_is_one_warning(self):
        def broken(model):
            raise ConnectionError("the list is down")
        got = {n: (lv, d) for n, lv, d in self.checks(catalog=broken)}
        self.assertEqual(got["models"][0], connect.WARN)

    def test_a_reranker_that_is_not_in_the_list_is_found_on_its_public_model_page(self):
        calls = []

        class Stub:
            pages = {}

            def __init__(self, key, base_url=None):
                self.base = base_url

            def request(self, method, path, body=None, timeout=0, auth=True):
                calls.append((self.base, method, path, auth))
                if path == "/models":
                    return 200, {}, json.dumps({"data": [{"id": "BAAI/bge-m3"}]})
                status, text = Stub.pages.get(path, (404, ""))
                return status, {}, text
        with mock.patch.object(connect.judge_mod, "DeepInfraClient", Stub), mock.patch.object(connect.judge_mod, "api_key_from_env", lambda: "k"):
            self.assertTrue(connect._deepinfra_model_known("BAAI/bge-m3"))                       # in the list: no page lookup
            self.assertEqual([c for c in calls if c[2] != "/models"], [])
            Stub.pages = {"/models/Qwen/R": (200, json.dumps({"model_name": "Qwen/R", "type": "reranker"}))}
            self.assertTrue(connect._deepinfra_model_known("Qwen/R"))
            self.assertIn(("https://api.deepinfra.com", "GET", "/models/Qwen/R", False), calls)      # the page: the root address, no key sent
            Stub.pages = {"/models/Qwen/R": (404, "")}
            self.assertIsNone(connect._deepinfra_model_known("Qwen/R"))
            Stub.pages = {"/models/Qwen/R": (404, json.dumps({"model_name": "Qwen/R"}))}
            self.assertIsNone(connect._deepinfra_model_known("Qwen/R"))                          # an error status is no proof, whatever the body says
            Stub.pages = {"/models/Qwen/R": (200, json.dumps({"model_name": "Other/Model"}))}
            self.assertIsNone(connect._deepinfra_model_known("Qwen/R"))                          # a page for another model is no proof
            Stub.pages = {"/models/Qwen/R": (200, "<html>not json</html>")}
            self.assertIsNone(connect._deepinfra_model_known("Qwen/R"))

    def test_a_dry_check_opens_nothing(self):
        got = connect.check_graph_local(False, environ={}, connect=lambda *a: self.fail("opened a database in a dry run"))
        self.assertEqual([lv for _, lv, _ in got], [connect.PASS])


# ---------------------------------------------------------------------------------------------------------------------------
class SmokeTests(Base):
    def record(self, **changes):
        rows, _ = self.dry_rows()
        d = rows[0]
        d.update(changes)
        return d

    def checks(self, rec):
        return {name: (level, detail) for name, level, detail in smoke.check_record(rec, GraphLocalCell())}

    def test_the_family_is_its_own_and_in_the_default_cells_only_through_the_improved_cell(self):
        (c,) = parse_cells("local:graph-curated:high")
        self.assertEqual(smoke.family_of(c), "local")
        self.assertIn("local", smoke.ALL_FAMILIES)
        self.assertIn("local", smoke.STAGES)
        self.assertIn("local", smoke.FAMILIES)                                  # D94: the improved local graph cell is the 13th cell of run 1
        self.assertNotIn("graph-curated", smoke.DEFAULT_CELLS)                  # the plain curated cell is still not in run 1
        self.assertIn("local:graph-improved:high", smoke.DEFAULT_CELLS)

    def test_a_good_graph_answer_passes_and_has_no_web_search_or_server_corpus_checks(self):
        got = self.checks(self.record())
        for name in ("answered", "raw record", "search", "retrieval", "settings", "sources", "citation form"):
            self.assertEqual(got[name][0], smoke.PASS, (name, got[name]))
        for name in ("own site", "search count", "citations", "corpus"):
            self.assertNotIn(name, got)
        self.assertIn("passages kept", got["retrieval"][1])

    def test_no_retrieval_block_fails(self):
        rec = self.record()
        rec["settings"] = {k: v for k, v in rec["settings"].items() if k != "retrieval"}
        self.assertEqual(self.checks(rec)["retrieval"][0], smoke.FAIL)

    def test_no_kept_passage_fails(self):
        rec = self.record()
        rec["settings"] = dict(rec["settings"], retrieval=dict(rec["settings"]["retrieval"], chunks_kept=0))
        self.assertEqual(self.checks(rec)["retrieval"][0], smoke.FAIL)

    def test_papers_without_a_corpus_row_warn_and_say_how_many(self):
        rec = self.record()
        rec["settings"] = dict(rec["settings"], retrieval=dict(rec["settings"]["retrieval"], papers_not_in_corpus_table=3))
        level, detail = self.checks(rec)["corpus match"]
        self.assertEqual(level, smoke.WARN)
        self.assertIn("3", detail)
        self.assertEqual(self.checks(self.record())["corpus match"][0], smoke.PASS)

    def test_a_record_that_is_not_marked_as_the_local_graph_fails(self):
        rec = self.record()
        rec["settings"] = {k: v for k, v in rec["settings"].items() if k != "graph_source"}
        self.assertEqual(self.checks(rec)["settings"][0], smoke.FAIL)

    def test_a_logged_search_fails(self):
        self.assertEqual(self.checks(self.record(search_count_logged=1))["search"][0], smoke.FAIL)

    def test_the_server_graph_cell_is_not_asked_for_a_retrieval_block_and_the_classic_ones_still_for_a_corpus(self):
        from benchmark.oracle_adapter import OracleCell
        rec = self.record()
        got = {n for n, _, _ in smoke.check_record(rec, OracleCell(kind="classic-full"))}
        self.assertIn("corpus", got)
        got = {n for n, _, _ in smoke.check_record(rec, OracleCell(kind="graph"))}
        self.assertNotIn("corpus", got)
        self.assertNotIn("retrieval", got)

    def test_the_smoke_runner_tests_the_cell_alone_with_no_failure(self):
        d = self.tmp()
        q = d / "q.jsonl"
        q.write_text(json.dumps({"id": "smk-x", "text": "A synthetic question about thiols?", "class": "practical"}) + "\n", encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = smoke.main(["--cells", "local:graph-curated:high", "--only", "local", "--out", str(d / "o"), "--run-id", "bm-smoke-graph", "--questions", str(q),
                             "--question-id", "smk-x"])
        self.assertEqual((rc, err.getvalue()), (0, ""), out.getvalue())
        rep = json.loads((d / "o" / "smoke_report.json").read_text(encoding="utf-8"))
        self.assertNotEqual(rep["verdict"], smoke.FAIL)
        self.assertEqual([(c["cell"], c["family"]) for c in rep["cells"]], [(CELL, "local")])
        self.assertNotIn("A synthetic question about thiols?", json.dumps(rep) + out.getvalue())


# ---------------------------------------------------------------------------------------------------------------------------
class SheetTests(Base):
    def row(self, answers):
        rows = sheet_sync.cell_rows(answers, [], None)
        (r,) = [r for r in rows if r[0] == CELL]
        return dict(zip(sheet_sync.CELLS_HEADER, r))

    def answers(self):
        rows, _ = self.dry_rows(extra=("--repetitions", "2"))
        return rows

    def test_the_keyword_columns_are_filled_for_the_graph_cell_but_used_fallback_stays_classic_only(self):
        row = self.row(self.answers())
        self.assertEqual(row["keyword condensing (answers)"], 4)
        self.assertEqual(row["answers with no corpus evidence"], 0)
        self.assertEqual(row["of which used_fallback"], "n/a")
        self.assertEqual(row["keyword terms frozen from"], "not frozen")
        self.assertEqual(row["calibration"], "no")
        self.assertEqual(row["answers with zero searches"], "n/a")              # no web search: the zero-search rate does not apply to a MeatCODE cell

    def test_a_frozen_label_is_shown(self):
        answers = self.answers()
        for a in answers:
            a["settings"] = dict(a["settings"], condenser_frozen_from="smoke-v3")
        self.assertEqual(self.row(answers)["keyword terms frozen from"], "smoke-v3")

    def test_an_answer_with_nothing_retrieved_is_counted_and_never_as_a_fallback(self):
        answers = self.answers()
        answers[0]["sources"] = []
        answers[0]["settings"] = dict(answers[0]["settings"], used_fallback=True)
        row = self.row(answers)
        self.assertEqual(row["answers with no corpus evidence"], 1)
        self.assertEqual(row["of which used_fallback"], "n/a")

    def test_the_cell_sorts_after_the_server_graph_cell(self):
        ids = ["meatcode:meatcode:graph-curated:high", "meatcode:meatcode:graph:high", "models:anthropic:sonnet-5-5:low", "meatcode:meatcode:classic-full:high"]
        got = sorted(ids, key=sheet_sync.cell_rank)
        self.assertLess(got.index("meatcode:meatcode:graph:high"), got.index(CELL))
        self.assertLess(got.index(CELL), got.index("models:anthropic:sonnet-5-5:low"))

    def test_the_classic_cell_columns_are_unchanged(self):
        rows, _ = self.dry_rows("oracle:classic-full")
        out = sheet_sync.cell_rows(rows, [], None)
        row = dict(zip(sheet_sync.CELLS_HEADER, out[0]))
        self.assertEqual(row["of which used_fallback"], 0)
        self.assertEqual(row["keyword condensing (answers)"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
