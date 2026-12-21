# Last updated: 2026-12-21 08:50 UTC · Claude (Sonnet 5.5, advisory) · NEW: tests for benchmark/tools/provenance_check.py (read-only proof of where the MeatCODE cells' answers come from)
"""Run:  /usr/local/bin/python3 benchmark/tests/test_provenance_check.py   (from anywhere)"""
import contextlib
import io
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import oracle_local as ol
import provenance_check as pc

# Obviously fake values, so a leak into any printout is detectable by a plain substring check.
SECRETS = dict(db_pass="FAKE-db-pass-7001", graph_key="FAKE-graph-key-7002", other_key="FAKE-other-graph-key-7003", token="FAKE-render-token-7004")
RENDER = "b6ae1e3c3a0d7fc063eb77460c82488ea7aca9e5"
ORACLE = "5aa513463591a0b1c2d3e4f5061728394a5b6c7d"
DSN = "postgresql://" + "u" + ":" + SECRETS["db_pass"] + "@ep-fake-1234-pooler.eu-central-1.aws.neon.tech/neondb"
DSN_RENDER = "postgresql://" + "u" + ":" + SECRETS["db_pass"] + "@ep-fake-1234.eu-central-1.aws.neon.tech/neondb"
PROD = ("ep-fake-prod-9999.eu-central-1.aws.neon.tech", "neondb")
DEVDB = ("ep-fake-1234.eu-central-1.aws.neon.tech", "neondb")


def good():
    return {
        "render_version": {"commit_full": RENDER, "env": "dev", "answer_model": "model-A"},
        "oracle_commit": ORACLE, "oracle_commit_source": "the run file",
        "compare": {"status": "ahead", "ahead_by": 246, "behind_by": 0, "files_total": 57, "files_outside": [], "complete": True},
        "run_env": {"APP_ENV": "dev", "DATABASE_URL": DSN, "KG_ORACLE_REMOTE_URL": "https://graph.example.invalid/api",
                    "KG_ORACLE_REMOTE_API_KEY": SECRETS["graph_key"], "KG_ORACLE_REMOTE_TOP_K": "40", "ORACLE_MIN_COVERAGE": "0.3",
                    "ORACLE_ANSWER_MODEL": "model-B", "ORACLE_ANSWER_EFFORT": "high"},
        "run_env_source": "the Oracle's run file",
        "render_env": {"DATABASE_URL": DSN_RENDER, "KG_ORACLE_REMOTE_URL": "https://graph.example.invalid/api",
                       "KG_ORACLE_REMOTE_API_KEY": SECRETS["graph_key"], "KG_ORACLE_REMOTE_TOP_K": "40", "ORACLE_MIN_COVERAGE": "0.3",
                       "ORACLE_ANSWER_MODEL": "model-A"},
        "neon_dev": DEVDB, "neon_prod": PROD,
    }


def levels(results):
    return {r["name"]: r["level"] for r in results}


def with_(**changes):
    f = good()
    for k, v in changes.items():
        if isinstance(v, dict) and isinstance(f.get(k), dict):
            f[k] = {**f[k], **v}
        else:
            f[k] = v
    return f


class Helpers(unittest.TestCase):
    def test_db_ident_ignores_the_pooler_and_the_password(self):
        self.assertEqual(pc.db_ident(DSN), DEVDB)
        self.assertEqual(pc.db_ident(DSN_RENDER), DEVDB)
        self.assertEqual(pc.db_ident(""), ("", ""))
        self.assertEqual(pc.db_ident("not a dsn"), ("", ""))

    def test_url_ident(self):
        self.assertEqual(pc.url_ident("https://Graph.Example.invalid/api/"), ("graph.example.invalid", "/api"))
        self.assertEqual(pc.url_ident(""), ("", ""))


class Evaluate(unittest.TestCase):
    def test_everything_matching_passes_and_the_model_difference_is_only_info(self):
        r = pc.evaluate(good())
        self.assertEqual(pc.verdict(r), "pass")
        lv = levels(r)
        for name in ("render service", "server code", "database", "neon dev branch", "not production", "environment", "graph", "answer settings"):
            self.assertEqual(lv[name], "pass", name)
        self.assertEqual(lv["answer model"], "info")
        self.assertIn("model-A", [x for x in r if x["name"] == "answer model"][0]["detail"])
        self.assertIn("model-B", [x for x in r if x["name"] == "answer model"][0]["detail"])

    def test_same_commit_passes_without_a_compare(self):
        r = pc.evaluate(with_(oracle_commit=RENDER, compare=None))
        self.assertEqual(levels(r)["server code"], "pass")
        r = pc.evaluate(with_(oracle_commit=RENDER[:12], compare=None))
        self.assertEqual(levels(r)["server code"], "pass")

    def test_a_changed_server_file_fails_and_names_the_path(self):
        c = {"status": "ahead", "ahead_by": 3, "behind_by": 0, "files_total": 5, "files_outside": ["server/oracle.py", "db/x.sql"], "complete": True}
        r = pc.evaluate(with_(compare=c))
        self.assertEqual(levels(r)["server code"], "FAIL")
        d = [x for x in r if x["name"] == "server code"][0]["detail"]
        self.assertIn("server/oracle.py", d)
        self.assertEqual(pc.verdict(r), "FAIL")

    def test_diverged_and_behind_fail(self):
        for status in ("diverged", "behind"):
            c = {"status": status, "ahead_by": 2, "behind_by": 5, "files_total": 1, "files_outside": [], "complete": True}
            self.assertEqual(levels(pc.evaluate(with_(compare=c)))["server code"], "FAIL", status)

    def test_an_unreachable_github_is_a_warning_not_a_pass(self):
        r = pc.evaluate(with_(compare=None))
        self.assertEqual(levels(r)["server code"], "warn")
        self.assertEqual(pc.verdict(r), "warn")

    def test_an_incomplete_file_list_is_a_warning(self):
        c = {"status": "ahead", "ahead_by": 9, "behind_by": 0, "files_total": 3000, "files_outside": [], "complete": False}
        self.assertEqual(levels(pc.evaluate(with_(compare=c)))["server code"], "warn")

    def test_unknown_oracle_commit_fails(self):
        self.assertEqual(levels(pc.evaluate(with_(oracle_commit="")))["server code"], "FAIL")

    def test_the_service_must_answer_as_dev(self):
        self.assertEqual(levels(pc.evaluate(with_(render_version={"commit_full": RENDER, "env": "prod", "answer_model": "m"})))["render service"], "FAIL")
        self.assertEqual(levels(pc.evaluate(with_(render_version=None)))["render service"], "FAIL")

    def test_database_endpoint_or_name_difference_fails(self):
        other = "postgresql://u:p@ep-other-5555.eu-central-1.aws.neon.tech/neondb"
        self.assertEqual(levels(pc.evaluate(with_(run_env={"DATABASE_URL": other})))["database"], "FAIL")
        wrongname = "postgresql://u:p@ep-fake-1234.eu-central-1.aws.neon.tech/otherdb"
        r = pc.evaluate(with_(run_env={"DATABASE_URL": wrongname}))
        self.assertEqual(levels(r)["database"], "FAIL")
        self.assertIn("name differs", [x for x in r if x["name"] == "database"][0]["detail"])

    def test_missing_database_addresses(self):
        self.assertEqual(levels(pc.evaluate(with_(run_env={"DATABASE_URL": ""})))["database"], "FAIL")
        f = good(); f["render_env"] = {k: v for k, v in f["render_env"].items() if k != "DATABASE_URL"}
        self.assertEqual(levels(pc.evaluate(f))["database"], "warn")

    def test_neon_checks(self):
        self.assertEqual(levels(pc.evaluate(with_(neon_dev=None)))["neon dev branch"], "warn")
        self.assertEqual(levels(pc.evaluate(with_(neon_dev=("ep-else.neon.tech", "neondb"))))["neon dev branch"], "FAIL")
        self.assertEqual(levels(pc.evaluate(with_(neon_prod=DEVDB)))["not production"], "FAIL")
        self.assertNotIn("not production", levels(pc.evaluate(with_(neon_prod=None))))

    def test_the_graph_must_be_the_same_address_and_key(self):
        self.assertEqual(levels(pc.evaluate(with_(run_env={"KG_ORACLE_REMOTE_URL": "https://else.example.invalid/api"})))["graph"], "FAIL")
        self.assertEqual(levels(pc.evaluate(with_(run_env={"KG_ORACLE_REMOTE_API_KEY": SECRETS["other_key"]})))["graph"], "FAIL")
        self.assertEqual(levels(pc.evaluate(with_(run_env={"KG_ORACLE_REMOTE_URL": ""})))["graph"], "FAIL")
        f = good(); f["render_env"] = {k: v for k, v in f["render_env"].items() if not k.startswith("KG_ORACLE_REMOTE_")}
        self.assertEqual(levels(pc.evaluate(f))["graph"], "warn")

    def test_a_copied_setting_that_differs_fails_by_name_only(self):
        r = pc.evaluate(with_(run_env={"KG_ORACLE_REMOTE_TOP_K": "12", "ORACLE_MIN_COVERAGE": "0.9"}))
        self.assertEqual(levels(r)["answer settings"], "FAIL")
        d = [x for x in r if x["name"] == "answer settings"][0]["detail"]
        self.assertIn("KG_ORACLE_REMOTE_TOP_K", d)
        self.assertIn("ORACLE_MIN_COVERAGE", d)
        self.assertNotIn("0.9", d)
        self.assertNotIn("12", d)

    def test_no_render_settings_is_a_warning(self):
        f = good(); f["render_env"] = {}
        self.assertEqual(levels(pc.evaluate(f))["answer settings"], "warn")

    def test_production_environment_fails(self):
        self.assertEqual(levels(pc.evaluate(with_(run_env={"APP_ENV": "prod"})))["environment"], "FAIL")
        self.assertEqual(levels(pc.evaluate(with_(run_env={"APP_ENV": ""})))["environment"], "FAIL")

    def test_the_answer_model_difference_never_changes_the_verdict(self):
        r = pc.evaluate(with_(run_env={"ORACLE_ANSWER_MODEL": "something-else"}))
        self.assertEqual(pc.verdict(r), "pass")

    def test_no_secret_value_reaches_any_output(self):
        for facts in (good(), with_(run_env={"KG_ORACLE_REMOTE_API_KEY": SECRETS["other_key"]}),
                      with_(run_env={"DATABASE_URL": "postgresql://u:" + SECRETS["other_key"] + "@ep-else.neon.tech/neondb"})):
            r = pc.evaluate(facts)
            blob = json.dumps(r) + "\n".join(pc.report_lines(r, facts))
            for name, value in SECRETS.items():
                self.assertNotIn(value, blob, name)
            self.assertNotIn("ep-fake-1234", blob)
            self.assertNotIn("graph.example.invalid", blob)


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        page = int(parse_qs(urlsplit(self.path).query).get("page", ["1"])[0])
        files = ["benchmark/f%03d.py" % i for i in range(120)] + ["server/changed.py"]
        batch = files[(page - 1) * 100: page * 100]
        body = json.dumps({"status": "ahead", "ahead_by": 7, "behind_by": 0, "files": [{"filename": f} for f in batch]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)


class Network(unittest.TestCase):
    def test_github_compare_pages_through_the_files_and_finds_the_outside_one(self):
        httpd = HTTPServer(("127.0.0.1", 0), Stub)
        t = threading.Thread(target=httpd.serve_forever, daemon=True); t.start()
        try:
            with patch.object(pc, "REPO_API", "http://127.0.0.1:%d/repos/x/y" % httpd.server_port):
                c = pc.github_compare("a" * 40, "b" * 40)
        finally:
            httpd.shutdown(); httpd.server_close()
        self.assertEqual((c["status"], c["ahead_by"], c["files_total"]), ("ahead", 7, 121))
        self.assertEqual(c["files_outside"], ["server/changed.py"])
        self.assertTrue(c["complete"])

    def test_github_compare_unreachable_returns_none(self):
        with patch.object(pc, "REPO_API", "http://127.0.0.1:9/none"):
            self.assertIsNone(pc.github_compare("a" * 40, "b" * 40))


class Commit(unittest.TestCase):
    def test_precedence(self):
        ns = type("A", (), {"commit": None})()
        self.assertEqual(pc.oracle_commit(type("A", (), {"commit": "abc123 "})(), {"RENDER_GIT_COMMIT": "zzz"}), ("abc123", "given with --commit"))
        self.assertEqual(pc.oracle_commit(ns, {"RENDER_GIT_COMMIT": " " + ORACLE + " "}), (ORACLE, "the run file"))


class Main(unittest.TestCase):
    def run_main(self, facts, extra=()):
        out = io.StringIO()
        with patch.object(pc, "gather", return_value=facts), contextlib.redirect_stdout(out):
            rc = pc.main(list(extra))
        return rc, out.getvalue()

    def test_exit_codes_and_report(self):
        rc, text = self.run_main(good())
        self.assertEqual(rc, 0)
        self.assertIn("VERDICT: PASS", text)
        rc, text = self.run_main(with_(run_env={"APP_ENV": "prod"}))
        self.assertEqual(rc, 1)
        self.assertIn("VERDICT: FAIL", text)
        rc, _ = self.run_main(with_(compare=None))
        self.assertEqual(rc, 0)          # a warning is not a failure

    def test_out_file_has_the_verdict_and_no_secret(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "p.json"
            self.run_main(good(), ("--out", str(path)))
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["verdict"], "pass")
            self.assertEqual(data["oracle_commit"], ORACLE)
            for value in SECRETS.values():
                self.assertNotIn(value, path.read_text(encoding="utf-8"))

    def test_a_stop_in_gathering_is_exit_2_and_says_why(self):
        out = io.StringIO()
        with patch.object(pc, "gather", side_effect=ol.Stop("Render is not signed in")), contextlib.redirect_stdout(out):
            rc = pc.main([])
        self.assertEqual(rc, 2)
        self.assertIn("Render is not signed in", out.getvalue())
        out = io.StringIO()
        with patch.object(pc, "gather", side_effect=FileNotFoundError("/x/.env.dev")), contextlib.redirect_stdout(out):
            rc = pc.main([])
        self.assertEqual(rc, 2)
        self.assertNotIn("/x/.env.dev", out.getvalue())


if __name__ == "__main__":
    unittest.main()
