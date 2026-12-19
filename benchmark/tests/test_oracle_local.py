# Last updated: 2026-12-19 23:18 UTC · Claude (Sonnet 5.5, advisory) · 16000 cap · earlier 2026-12-19 22:34 UTC: NEW: tests for benchmark/tools/oracle_local.py (the helper that runs the MeatCODE Oracle cells on Lior's Mac, D31); local stub servers only, no network, no secret
"""Run:  /usr/local/bin/python3 benchmark/tests/test_oracle_local.py   (from anywhere)"""
import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import oracle_local as ol

# Obviously fake values, so a leak into any printout is detectable by a plain substring check.
FAKE = dict(render_token="FAKE-render-token-0001", anthropic="FAKE-anthropic-key-0002", dsn="postgresql://" + "fakeuser" + ":" + "FAKE-db-pass-0003" + "@db.invalid:5432/fakedb",   # built from parts: no literal that looks like a real DSN
            graph_url="https://fake-graph-0004.invalid", graph_key="FAKE-graph-key-0005")
SERVICE = "srv-fake"


def stop(httpd):
    httpd.shutdown()
    httpd.server_close()


def stub_server(routes):
    """routes: {path: (status, body)}. Records each request's path and headers."""
    seen = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, dict(self.headers)))
            status, body = routes.get(self.path.split("?")[0]) or routes.get(self.path) or (404, {})
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, "http://127.0.0.1:%d" % httpd.server_address[1], seen


class PureHelperTests(unittest.TestCase):
    def test_env_text_is_parsed_not_executed(self):
        text = '# comment\nA=1\nB = "two" \n\nC=\nD=x=y\nnot a line\nE=$(touch /tmp/never)\n'
        self.assertEqual(ol.parse_env_text(text), {"A": "1", "B": "two", "C": "", "D": "x=y", "E": "$(touch /tmp/never)"})

    def test_render_variables_are_filtered(self):
        items = [("KG_ORACLE_REMOTE_URL", FAKE["graph_url"]), ("KG_ORACLE_REMOTE_API_KEY", FAKE["graph_key"]),
                 ("KG_ORACLE_REMOTE_TOP_K", "12"), ("KG_ORACLE_GRAPH_FUNNEL", "1"), ("ORACLE_MIN_COVERAGE", "0.3"),
                 ("KG_ORACLE_REMOTE_TTL", ""),                                   # empty: not copied
                 ("KG_ORACLE_MODEL", "claude-old"), ("KG_ORACLE_MAX_TOKENS", "900"),   # would override the switches
                 ("KG_ORACLE_LIGHTRAG_URL", "http://127.0.0.1:9621"), ("ORACLE_AB_KEYWORD_MODEL", "m"),
                 ("ORACLE_ANSWER_MODEL", "claude-old"),                          # the run file sets its own
                 ("DATABASE_URL", FAKE["dsn"]), ("ANTHROPIC_API_KEY", FAKE["anthropic"]), ("SITE_PASSWORD", "FAKE-pw"),
                 ("MEMORY_DATABASE_URL", "FAKE-mem"), ("ACCOUNTS_DATABASE_URL", "FAKE-acct")]
        copied, other = ol.pick_render_vars(items)
        self.assertEqual(sorted(copied), ["KG_ORACLE_GRAPH_FUNNEL", "KG_ORACLE_REMOTE_API_KEY", "KG_ORACLE_REMOTE_TOP_K",
                                          "KG_ORACLE_REMOTE_URL", "ORACLE_MIN_COVERAGE"])
        for never in ("KG_ORACLE_MODEL", "KG_ORACLE_MAX_TOKENS", "DATABASE_URL", "ANTHROPIC_API_KEY", "SITE_PASSWORD",
                      "MEMORY_DATABASE_URL", "ACCOUNTS_DATABASE_URL", "ORACLE_ANSWER_MODEL"):
            self.assertNotIn(never, copied)
        joined = " ".join(other)
        self.assertIn("KG_ORACLE_MODEL (not copied: would override", joined)      # said by name, so Lior sees the difference
        self.assertIn("ORACLE_AB_KEYWORD_MODEL", joined)
        for value in ("claude-old", "900", FAKE["dsn"], FAKE["anthropic"], "FAKE-pw"):
            self.assertNotIn(value, joined)                                         # names only, never a value

    def test_the_run_file_content(self):
        env = ol.build_run_env({"ANTHROPIC_API_KEY": FAKE["anthropic"], "DATABASE_URL": FAKE["dsn"], "SITE_PASSWORD": "FAKE-pw",
                                "ACCOUNTS_DATABASE_URL": "x"}, {"KG_ORACLE_REMOTE_URL": FAKE["graph_url"]}, "T" * 43, 8765, "c0ffee" * 6)
        self.assertEqual(env["APP_ENV"], "dev")
        self.assertEqual((env["ORACLE_ANSWER_MODEL"], env["ORACLE_ANSWER_EFFORT"], env["ORACLE_ANSWER_MAX_TOKENS"],
                          env["ORACLE_ANSWER_TIMEOUT"]), ("claude-sonnet-5-5", "high", "16000", "300"))
        self.assertEqual(env["BENCHMARK_ORACLE_URL"], "http://127.0.0.1:8765")
        self.assertEqual((env["BENCHMARK_TOKEN"], env["RENDER_GIT_COMMIT"]), ("T" * 43, "c0ffee" * 6))
        self.assertEqual(env["KG_ORACLE_REMOTE_URL"], FAKE["graph_url"])
        for absent in ("SITE_PASSWORD", "ACCOUNTS_DATABASE_URL", "MEMORY_DATABASE_URL", "KG_ORACLE_MODEL", "RENDER"):
            self.assertNotIn(absent, env)
        self.assertEqual(ol.build_run_env({"ANTHROPIC_API_KEY": "a", "DATABASE_URL": "d"}, {}, "T" * 43, 1, "c", "BENCH-KEY")["ANTHROPIC_API_KEY"],
                         "BENCH-KEY")                                               # a dedicated benchmark key wins
        with self.assertRaises(ol.Stop):
            ol.build_run_env({"DATABASE_URL": "d"}, {}, "T" * 43, 1, "c")
        with self.assertRaises(ol.Stop):
            ol.build_run_env({"ANTHROPIC_API_KEY": "a"}, {}, "T" * 43, 1, "c")

    def test_tokens_are_long_and_different_every_time(self):
        a, b = ol.new_token(), ol.new_token()
        self.assertGreaterEqual(len(a), 24)
        self.assertNotEqual(a, b)

    def test_the_private_file_is_mode_600_and_leaves_no_temp_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "run.env"
            ol.write_private(path, {"A": "1", "B": "two"})
            self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")
            self.assertEqual(path.read_text(), "A=1\nB=two\n")
            ol.write_private(path, {"A": "2"})                                       # replaced, still 600
            self.assertEqual((oct(path.stat().st_mode & 0o777), path.read_text()), ("0o600", "A=2\n"))
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["run.env"])
            with self.assertRaises(ol.Stop):
                ol.write_private(path, {"A": "x\nB=injected"})
            self.assertEqual(path.read_text(), "A=2\n")                              # the refused write changed nothing

    def test_the_render_token_is_read_from_the_cli_file(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "cli.yaml"
            f.write_text("version: 1\nworkspace: tea-fake\napi:\n    key: %s\n    expires_at: 2027-01-01\n    host: x\nrefreshtoken: no\n" % FAKE["render_token"])
            self.assertEqual(ol.render_token(f), FAKE["render_token"])
            f.write_text("version: 1\napi:\n    expires_at: 2027-01-01\n")
            with self.assertRaises(ol.Stop):
                ol.render_token(f)
            with self.assertRaises(ol.Stop):
                ol.render_token(Path(d) / "missing.yaml")

    def test_reachability(self):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        self.addCleanup(listener.close)
        port = listener.getsockname()[1]
        self.assertEqual(ol.host_port("postgresql://u:p@host.example:%d/db" % port), ("host.example", port))
        self.assertEqual(ol.host_port("postgresql://u:p@host.example/db"), ("host.example", 5432))
        self.assertTrue(ol.reachable("127.0.0.1", port))
        free = socket.socket()
        free.bind(("127.0.0.1", 0))
        closed = free.getsockname()[1]
        free.close()
        self.assertFalse(ol.reachable("127.0.0.1", closed, timeout=1))
        with self.assertRaises(ol.Stop):
            ol.host_port("not a url")

    def test_only_public_looking_fields_are_printed(self):
        fields = ol.safe_fields({"ok": True, "env": "dev", "commit": "abc", "answer_model": "claude-sonnet-5-5", "explorer_url": "https://x",
                                 "api_key": "K", "source": "hosted_lightrag_graph", "long": "x" * 200, "nested": {"a": 1}, "n": 3})
        self.assertEqual(fields, {"ok": True, "env": "dev", "commit": "abc", "answer_model": "claude-sonnet-5-5",
                                  "source": "hosted_lightrag_graph", "n": 3})


class RenderFetchTests(unittest.TestCase):
    def test_pages_and_credentials(self):
        page1 = [{"envVar": {"key": "A", "value": "1"}, "cursor": "c1"}, {"envVar": {"key": "B", "value": "2"}, "cursor": "c2"}]
        httpd, base, seen = stub_server({"/services/%s/env-vars" % SERVICE: (200, page1)})
        self.addCleanup(stop, httpd)
        items = ol.render_env_items(SERVICE, FAKE["render_token"], base=base)
        self.assertEqual(items, [("A", "1"), ("B", "2")])
        self.assertEqual(seen[0][1].get("Authorization"), "Bearer " + FAKE["render_token"])

    def test_a_refusal_or_an_outage_stops_without_the_token_in_the_message(self):
        httpd, base, _ = stub_server({"/services/%s/env-vars" % SERVICE: (401, {})})
        self.addCleanup(stop, httpd)
        with self.assertRaises(ol.Stop) as ctx:
            ol.render_env_items(SERVICE, FAKE["render_token"], base=base)
        self.assertIn("401", str(ctx.exception))
        self.assertNotIn(FAKE["render_token"], str(ctx.exception))
        free = socket.socket()
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
        free.close()
        with self.assertRaises(ol.Stop) as ctx:
            ol.render_env_items(SERVICE, FAKE["render_token"], base="http://127.0.0.1:%d" % port, timeout=2)
        self.assertNotIn(FAKE["render_token"], str(ctx.exception))


class CommandTests(unittest.TestCase):
    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ol.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_env_command_end_to_end_prints_names_only(self):
        rows = [("KG_ORACLE_REMOTE_URL", FAKE["graph_url"]), ("KG_ORACLE_REMOTE_API_KEY", FAKE["graph_key"]), ("KG_ORACLE_MODEL", "claude-old"),
                ("DATABASE_URL", "FAKE-render-db")]
        page = [{"envVar": {"key": k, "value": v}, "cursor": "c%d" % i} for i, (k, v) in enumerate(rows)]
        httpd, base, _ = stub_server({"/services/%s/env-vars" % SERVICE: (200, page)})
        self.addCleanup(stop, httpd)
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as repo:
            (Path(home) / ".render").mkdir()
            (Path(home) / ".render" / "cli.yaml").write_text("api:\n    key: %s\n" % FAKE["render_token"])
            (Path(repo) / ".env.dev").write_text("ANTHROPIC_API_KEY=%s\nDATABASE_URL=%s\nSITE_PASSWORD=FAKE-pw\n" % (FAKE["anthropic"], FAKE["dsn"]))
            out_file = Path(repo) / "run.env"
            with patch.dict(os.environ, {"HOME": home}), patch.object(ol, "RENDER_API", base):
                os.environ.pop("BENCHMARK_ANTHROPIC_API_KEY", None)
                code, out, err = self.run_main(["env", "--repo", repo, "--out", str(out_file), "--commit", "a" * 40, "--service", SERVICE])
            self.assertEqual(code, 0, err)
            for secret in FAKE.values():
                self.assertNotIn(secret, out + err)
            self.assertNotIn("FAKE-render-db", out + err)
            for name in ("KG_ORACLE_REMOTE_URL", "KG_ORACLE_REMOTE_API_KEY", "KG_ORACLE_MODEL"):
                self.assertIn(name, out)
            self.assertEqual(oct(out_file.stat().st_mode & 0o777), "0o600")
            written = ol.parse_env_text(out_file.read_text())
            self.assertEqual((written["KG_ORACLE_REMOTE_URL"], written["KG_ORACLE_REMOTE_API_KEY"]), (FAKE["graph_url"], FAKE["graph_key"]))
            self.assertEqual((written["ANTHROPIC_API_KEY"], written["DATABASE_URL"]), (FAKE["anthropic"], FAKE["dsn"]))
            self.assertNotIn("DATABASE_URL", {k for k in written if written[k] == "FAKE-render-db"})   # Render's own DB value is not used
            self.assertNotIn("KG_ORACLE_MODEL", written)
            self.assertNotIn("SITE_PASSWORD", written)
            self.assertGreaterEqual(len(written["BENCHMARK_TOKEN"]), 24)
            self.assertEqual(written["RENDER_GIT_COMMIT"], "a" * 40)

    def test_env_command_stops_cleanly_without_the_dev_file_or_the_render_sign_in(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as repo:
            with patch.dict(os.environ, {"HOME": home}):
                code, _, err = self.run_main(["env", "--repo", repo, "--out", str(Path(repo) / "run.env"), "--commit", "c"])
                self.assertEqual(code, 1)
                self.assertIn(".env.dev is missing", err)
                (Path(repo) / ".env.dev").write_text("ANTHROPIC_API_KEY=a\nDATABASE_URL=d\n")
                code, _, err = self.run_main(["env", "--repo", repo, "--out", str(Path(repo) / "run.env"), "--commit", "c"])
                self.assertEqual(code, 1)
                self.assertIn("render login", err)
                self.assertFalse((Path(repo) / "run.env").exists())

    def test_serve_refuses_a_file_that_is_not_a_dev_run_file(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "run.env"
            for content, needle in (("APP_ENV=prod\nBENCHMARK_TOKEN=%s\n" % ("t" * 40), "not a dev run file"),
                                    ("APP_ENV=dev\nBENCHMARK_TOKEN=short\n", "no usable BENCHMARK_TOKEN")):
                f.write_text(content)
                code, _, err = self.run_main(["serve", "--checkout", d, "--env", str(f), "--commit", "c"])
                self.assertEqual(code, 1)
                self.assertIn(needle, err)

    def test_preflight_reads_the_three_routes_with_the_token(self):
        token = "t" * 40
        httpd, base, seen = stub_server({"/api/version": (200, {"env": "dev", "commit": "abc123", "answer_model": "claude-sonnet-5-5"}),
                                         "/api/health": (200, {"ok": True, "db": True, "answer_model": "claude-sonnet-5-5", "has_anthropic_key": True}),
                                         "/api/graph-oracle/status": (200, {"source": "hosted_lightrag_graph", "explorer_url": "https://secret.invalid"})})
        self.addCleanup(stop, httpd)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "run.env"
            f.write_text("BENCHMARK_ORACLE_URL=%s\nBENCHMARK_TOKEN=%s\n" % (base, token))
            code, out, err = self.run_main(["preflight", "--env", str(f), "--wait", "2"])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("claude-sonnet-5-5", out)
        self.assertIn("hosted_lightrag_graph", out)
        self.assertNotIn("secret.invalid", out)
        self.assertNotIn(token, out)
        self.assertEqual({p for p, _ in seen}, {"/api/version", "/api/health", "/api/graph-oracle/status"})
        self.assertTrue(all(h.get("X-Benchmark-Token") == token for _, h in seen))

    def test_preflight_fails_when_the_graph_is_not_connected(self):
        token = "t" * 40
        httpd, base, _ = stub_server({"/api/version": (200, {"env": "dev"}), "/api/health": (200, {"ok": True}),
                                      "/api/graph-oracle/status": (200, {"ready": False, "message": "Choose a graph export."})})
        self.addCleanup(stop, httpd)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "run.env"
            f.write_text("BENCHMARK_ORACLE_URL=%s\nBENCHMARK_TOKEN=%s\n" % (base, token))
            code, out, _ = self.run_main(["preflight", "--env", str(f), "--wait", "1"])
        self.assertEqual(code, 1)
        self.assertIn("NOT READY", out)

    def test_preflight_names_a_refused_token_and_a_non_dev_server(self):
        token = "t" * 40
        for routes, needle in (({"/api/version": (200, {"env": "dev"}), "/api/health": (401, {}), "/api/graph-oracle/status": (401, {})},
                                "not live on this commit"),
                               ({"/api/version": (200, {"env": "prod"}), "/api/health": (200, {}), "/api/graph-oracle/status": (200, {})},
                                "not a dev server")):
            httpd, base, _ = stub_server(routes)
            self.addCleanup(stop, httpd)
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / "run.env"
                f.write_text("BENCHMARK_ORACLE_URL=%s\nBENCHMARK_TOKEN=%s\n" % (base, token))
                code, _, err = self.run_main(["preflight", "--env", str(f), "--wait", "1"])
            self.assertEqual(code, 1)
            self.assertIn(needle, err)


if __name__ == "__main__":
    unittest.main(verbosity=1)
