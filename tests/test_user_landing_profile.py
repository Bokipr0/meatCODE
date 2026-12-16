# Last updated: 2026-12-03 UTC · Claude (Fable 5.2) · organisation and role mandatory at sign-up; per-person audit (events, shared-key activity, admin-only views). Prior: sign-up / sign-in pop-up (switch user_landing) and personal card + profile (switch user_profile)
"""Drives the real Handler over HTTP with in-memory stores (as tests/test_accounts_server.py does). The two switches
are independent of each other and of the original user_accounts layer; with both off nothing changes."""
import base64
import http.client
import json
import os
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "local-fixture-not-a-key", "DATABASE_URL": "", "APP_ENV": "dev"}):
    import meatcode_server as server
import user_accounts
from accounts_fakes import MemoryLinkStore, MemoryStore, MemoryUsageStore

BASIC = {"Authorization": "Basic " + base64.b64encode(b"meatcode:team-pw").decode()}
PW = "correct horse battery"


class LandingProfileTests(unittest.TestCase):
    flags = ("user_landing", "user_profile")
    app_env = "dev"

    def setUp(self):
        user_accounts.THROTTLE.reset(*list(user_accounts.THROTTLE._hits))
        self.users, self.links = MemoryStore(), MemoryLinkStore()
        env = {**os.environ, "SIGNUP_MODE": "invite", "SIGNUP_INVITE_CODE": "seaweed", "APP_ENV": self.app_env}
        for p in (patch.object(server, "ACCOUNTS_DATABASE_URL", "memory"),
                  patch.object(server, "_flag_on", lambda key: key in self.flags),
                  patch.object(server, "_acct_store", lambda: (self.users, self.links)),
                  patch.object(server, "_usage_store", lambda: MemoryUsageStore(self.users, self.links)),
                  patch.object(server, "SITE_PASSWORD", "team-pw"),
                  patch.object(server, "APP_ENV", self.app_env),
                  patch.object(server, "DATABASE_URL", ""),
                  patch.object(os, "environ", env)):
            p.start()
            self.addCleanup(p.stop)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.port = self.httpd.server_address[1]
        self.origin = {"Origin": "http://127.0.0.1:%d" % self.port}

    def call(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            h = dict(headers or {})
            data = None
            if body is not None:
                data, h = json.dumps(body), {"Content-Type": "application/json", **h}
            conn.request(method, path, body=data, headers=h)
            r = conn.getresponse()
            raw = r.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(raw)
            except ValueError:
                parsed = raw
            return r.status, parsed, {k.lower(): v for k, v in r.getheaders()}
        finally:
            conn.close()

    def register(self, email="lior@example.com", headers=BASIC, **extra):
        body = {"email": email, "password": PW, "password_confirm": PW, "organization": "GFI Israel",
                "job_title": "Food scientist", **extra}
        return self.call("POST", "/api/account/signup", body, {**self.origin, **(headers or {})})

    def session(self, email="lior@example.com"):
        status, body, hdr = self.register(email)
        self.assertEqual(status, 201, body)
        return {**BASIC, "Cookie": hdr["set-cookie"].split(";")[0]}

    # ── the pop-up's sign-up ──────────────────────────────────────────────────
    def test_me_tells_the_page_which_features_are_on_and_that_sign_up_is_open_on_staging(self):
        status, me, _ = self.call("GET", "/api/account/me", headers=BASIC)
        self.assertEqual(status, 200)
        self.assertEqual(me["features"], {"landing": True, "profile": True, "accounts": False, "memory": False})
        self.assertTrue(me["open_signup"])
        self.assertFalse(me["signed_in"])
        self.assertEqual(me["min_password"], user_accounts.MIN_PASSWORD)

    def test_someone_past_the_site_password_registers_without_an_invitation(self):
        status, body, hdr = self.register()
        self.assertEqual(status, 201, body)
        self.assertIn("mc_session=", hdr["set-cookie"])
        self.assertIn("HttpOnly", hdr["set-cookie"])
        stored = self.users.users["lior@example.com"]["password_hash"]
        self.assertTrue(stored.startswith("scrypt$"))                     # never the password itself
        self.assertNotIn(PW, json.dumps(self.users.users, default=str))

    def test_the_repeated_password_must_match(self):
        status, body, _ = self.register(password_confirm="correct horse batterx")
        self.assertEqual((status, body["error"]), (400, "The two passwords do not match."))
        self.assertEqual(self.users.users, {})

    def test_short_password_bad_email_and_duplicates_are_refused(self):
        self.assertEqual(self.register(email="a@example.com", password="short", password_confirm="short")[0], 400)
        self.assertEqual(self.register(email="not-an-email")[0], 400)
        self.assertEqual(self.register()[0], 201)
        self.assertEqual(self.register()[0], 409)

    def test_without_the_site_password_sign_up_still_needs_an_invitation(self):
        status, _, hdr = self.register(headers=None)                      # no site password, no invitation:
        self.assertEqual(status, 401)                                     # the browser is asked for the site password
        self.assertIn("Basic", hdr.get("www-authenticate", ""))
        self.assertEqual(self.users.users, {})
        self.assertEqual(self.register(headers=None, invite_code="seaweed")[0], 201)   # an invitation still works

    def test_sign_in_with_the_registered_email_and_password(self):
        self.register()
        bad = self.call("POST", "/api/account/login", {"email": "lior@example.com", "password": "wrong password!"}, {**self.origin, **BASIC})
        self.assertEqual(bad[0], 401)
        good = self.call("POST", "/api/account/login", {"email": "LIOR@example.com", "password": PW}, {**self.origin, **BASIC})
        self.assertEqual(good[0], 200)
        self.assertIn("mc_session=", good[2]["set-cookie"])

    # ── the gate ──────────────────────────────────────────────────────────────
    def test_the_platform_api_refuses_until_the_person_has_signed_in(self):
        for method, path in (("GET", "/api/experts"), ("GET", "/api/corpus"), ("POST", "/api/ask"), ("GET", "/api/graph-oracle/status")):
            status, body, _ = self.call(method, path, {} if method == "POST" else None, {**BASIC, **self.origin})
            self.assertEqual((status, body.get("error")), (401, "sign_in_required"), path)
        cookie = self.session()
        for method, path in (("GET", "/api/experts"), ("GET", "/api/graph-oracle/status")):
            status, body, _ = self.call(method, path, headers=cookie)
            self.assertFalse(status == 401 and isinstance(body, dict) and body.get("error") == "sign_in_required", path)

    def test_the_gate_leaves_its_own_door_the_switches_and_health_open(self):
        for path in ("/api/account/me", "/api/flags", "/api/version"):
            status, body, _ = self.call("GET", path, headers=BASIC)
            self.assertEqual(status, 200, path)

    def test_the_site_password_is_still_asked_first(self):
        status, _, hdr = self.call("GET", "/api/experts")
        self.assertEqual(status, 401)
        self.assertIn("Basic", hdr.get("www-authenticate", ""))

    def test_signing_out_closes_the_gate_again(self):
        cookie = self.session()
        self.assertEqual(self.call("POST", "/api/account/logout", {}, {**cookie, **self.origin})[0], 200)
        status, body, _ = self.call("GET", "/api/experts", headers=cookie)
        self.assertEqual((status, body.get("error")), (401, "sign_in_required"))

    def test_no_welcome_redirect_from_these_switches(self):
        status, _, hdr = self.call("GET", "/", headers=BASIC)
        self.assertFalse(status == 302 and hdr.get("location") == "/welcome")

    # ── the profile ───────────────────────────────────────────────────────────
    def test_profile_shows_and_saves_name_organisation_and_role(self):
        cookie = self.session()
        status, body, _ = self.call("POST", "/api/account/profile",
                                    {"display_name": " Lior  Teper ", "organization": "GFI Israel", "job_title": "Researcher"}, {**cookie, **self.origin})
        self.assertEqual((status, body["display_name"]), (200, "Lior Teper"))
        user = self.call("GET", "/api/account/me", headers=cookie)[1]["user"]
        self.assertEqual((user["display_name"], user["organization"], user["job_title"], user["email"]),
                         ("Lior Teper", "GFI Israel", "Researcher", "lior@example.com"))
        self.assertNotIn("password_hash", user)
        self.assertEqual(self.call("POST", "/api/account/profile", {"display_name": "L", "organization": ""}, {**cookie, **self.origin})[0], 400)
        self.assertEqual(self.call("POST", "/api/account/profile", {"display_name": "Lior", "organization": "x" * 121}, {**cookie, **self.origin})[0], 400)

    def test_profile_and_password_need_a_sign_in(self):
        for path in ("/api/account/profile", "/api/account/password"):
            self.assertEqual(self.call("POST", path, {"display_name": "Someone"}, {**BASIC, **self.origin})[0], 401)

    def test_changing_the_password_needs_the_current_one_and_signs_other_devices_out(self):
        here = self.session()
        other = self.call("POST", "/api/account/login", {"email": "lior@example.com", "password": PW}, {**self.origin, **BASIC})
        other_cookie = {**BASIC, "Cookie": other[2]["set-cookie"].split(";")[0]}
        new = "a brand new passphrase"
        post = lambda body: self.call("POST", "/api/account/password", body, {**here, **self.origin})
        self.assertEqual(post({"current_password": "nope nope nope", "new_password": new, "new_password_confirm": new})[0], 401)
        self.assertEqual(post({"current_password": PW, "new_password": new, "new_password_confirm": new + "x"})[0], 400)
        self.assertEqual(post({"current_password": PW, "new_password": "short", "new_password_confirm": "short"})[0], 400)
        self.assertEqual(post({"current_password": PW, "new_password": PW, "new_password_confirm": PW})[0], 400)
        self.assertEqual(post({"current_password": PW, "new_password": new, "new_password_confirm": new})[0], 200)
        self.assertTrue(self.call("GET", "/api/account/me", headers=here)[1]["signed_in"])          # this device stays in
        self.assertFalse(self.call("GET", "/api/account/me", headers=other_cookie)[1]["signed_in"])  # the other is out
        self.assertEqual(self.call("POST", "/api/account/login", {"email": "lior@example.com", "password": PW}, {**self.origin, **BASIC})[0], 401)
        self.assertEqual(self.call("POST", "/api/account/login", {"email": "lior@example.com", "password": new}, {**self.origin, **BASIC})[0], 200)

    def test_account_posts_refuse_other_origins(self):
        status, _, _ = self.call("POST", "/api/account/signup", {"email": "x@example.com", "password": PW, "password_confirm": PW},
                                 {**BASIC, "Origin": "https://evil.example"})
        self.assertEqual(status, 403)


class RegistrationFieldsAndAuditTests(LandingProfileTests):
    """Organisation and role are mandatory in the pop-up's sign-up; every person leaves an audit trail that only the
    people named in AUDIT_ADMIN_EMAILS can open."""

    def test_sign_up_needs_an_organisation_and_a_role(self):
        self.assertEqual(self.register(organization="")[1]["error"], "Enter your organisation.")
        self.assertEqual(self.register(job_title=" ")[1]["error"], "Enter your role.")
        self.assertEqual(self.register(organization="x" * 121)[0], 400)
        self.assertEqual(self.users.users, {})                                   # nothing was created by the refusals
        status, body, _ = self.register()
        self.assertEqual((status, body["user"]["organization"], body["user"]["job_title"]),
                         (201, "GFI Israel", "Food scientist"))
        self.assertTrue(self.call("GET", "/api/account/me", headers=BASIC)[1]["require_profile"])

    def test_sign_up_sign_out_and_sign_in_are_written_to_the_persons_trail(self):
        cookie = self.session()
        self.call("POST", "/api/account/logout", {}, {**self.origin, **cookie})
        self.call("POST", "/api/account/login", {"email": "lior@example.com", "password": PW}, {**self.origin, **BASIC})
        rows = self.users.audit_rows
        self.assertEqual([r["event"] for r in rows], ["signup", "logout", "login"])
        self.assertEqual(rows[0]["session_ref"], rows[1]["session_ref"])         # sign-out closes the session sign-up opened
        self.assertEqual(len(rows[0]["session_ref"]), 12)
        self.assertNotIn(PW, json.dumps(rows))

    def test_a_missing_audit_table_never_breaks_sign_up(self):
        def boom(*a, **k):
            raise RuntimeError("relation app_audit_log does not exist")
        self.users.add_audit = boom
        self.assertEqual(self.register()[0], 201)

    def test_the_audit_is_hidden_from_everyone_but_the_named_admins(self):
        admin, other = self.session("lior@example.com"), self.session("guest@example.com")
        for path in ("/api/admin/audit/users", "/api/admin/audit/user?id=1"):
            self.assertEqual(self.call("GET", path, headers=other)[0], 404, path)          # no admin list configured
            self.assertEqual(self.call("GET", path, headers=BASIC)[0], 404, path)          # not signed in
        with patch.dict(os.environ, {"AUDIT_ADMIN_EMAILS": " Lior@Example.com , boss@example.com"}):
            self.assertEqual(self.call("GET", "/api/admin/audit/users", headers=other)[0], 404)
            self.assertFalse(self.call("GET", "/api/account/me", headers=other)[1]["audit_admin"])
            self.assertTrue(self.call("GET", "/api/account/me", headers=admin)[1]["audit_admin"])
            status, body, hdr = self.call("GET", "/api/admin/audit/users", headers=admin)
            self.assertEqual((status, sorted(u["email"] for u in body["users"])), (200, ["guest@example.com", "lior@example.com"]))
            self.assertEqual(hdr["cache-control"], "no-store")
            status, body, _ = self.call("GET", "/api/admin/audit/user?id=2", headers=admin)
            self.assertEqual((status, body["user"]["email"], body["events"][0]["event"]), (200, "guest@example.com", "signup"))
            self.assertNotIn("password_hash", json.dumps(body))
            self.assertEqual(self.call("GET", "/api/admin/audit/user?id=999", headers=admin)[0], 404)
            self.assertEqual(self.call("GET", "/api/admin/audit/user?id=abc", headers=admin)[0], 404)
        self.assertEqual(self.users.audit_rows[-1]["event"], "audit_viewed")       # looking is itself recorded

    def test_questions_on_the_team_key_are_logged_to_the_signed_in_person(self):
        cookie, usage = self.session(), MemoryUsageStore(self.users, self.links)

        class FakeMessages:
            def create(self, **kw):
                return type("R", (), {"usage": type("U", (), {"input_tokens": 7, "output_tokens": 3})(),
                                      "content": [type("B", (), {"type": "text", "text": "an answer"})()]})()
        fake = type("C", (), {"messages": FakeMessages()})()
        seen = {}

        class Probe(server.Handler):
            def do_GET(inner):
                if inner.path == "/probe":
                    llm = inner._resolve_llm()
                    seen["wrapped"] = llm is not fake
                    llm.messages.create(model="m", max_tokens=5, messages=[{"role": "user", "content": "why is beef meaty?"}])
                    return inner._send_json({"ok": True})
                return server.Handler.do_GET(inner)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Probe)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        with patch.object(server, "client", fake), patch.object(server, "_usage_store", lambda: usage):
            for headers, expect in ((cookie, True), (BASIC, False)):               # signed in: logged; team only: untouched
                conn = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
                conn.request("GET", "/probe", headers=headers)
                self.assertEqual(conn.getresponse().status, 200)
                conn.close()
                self.assertEqual(seen["wrapped"], expect)
        self.assertEqual(len(usage.rows), 1)
        row = usage.rows[0]
        self.assertEqual((row["user_id"], row["billed_to"], row["route"], row["input_tokens"], len(row["session_ref"])),
                         (1, "shared", "/probe", 7, 12))
        self.assertEqual(row["kind"], "helper")                                   # a plain model call: tokens, no text

    def test_signed_in_without_the_site_password_still_uses_the_team_key_while_billing_is_off(self):
        # A browser that kept the session cookie but no longer sends Basic credentials (2026-12-09: the staging
        # Graph Oracle answered 402 connect_claude). With user_accounts off nobody is asked to connect Claude.
        cookie_only = {"Cookie": self.session()["Cookie"]}
        usage, seen = MemoryUsageStore(self.users, self.links), {}

        class Probe(server.Handler):
            def do_GET(inner):
                if inner.path == "/probe":
                    seen["llm"] = inner._resolve_llm()
                    if seen["llm"] is None:
                        return None
                    return inner._send_json({"ok": True})
                return server.Handler.do_GET(inner)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Probe)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        with patch.object(server, "_usage_store", lambda: usage):
            conn = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
            conn.request("GET", "/probe", headers=cookie_only)
            status = conn.getresponse().status
            conn.close()
        self.assertEqual(status, 200)
        self.assertIsNotNone(seen["llm"])                                          # shared key, wrapped for the log

    def test_a_graph_oracle_question_is_logged_with_its_text(self):
        cookie, usage = self.session(), MemoryUsageStore(self.users, self.links)

        class Probe(server.Handler):
            def do_GET(inner):
                if inner.path == "/probe":
                    inner._audit_graph_turn({"question": "what links cysteine to meaty aroma?"}, {"answer": "Thiols."})
                    return inner._send_json({"ok": True})
                return server.Handler.do_GET(inner)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Probe)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        with patch.object(server, "_usage_store", lambda: usage):
            for headers in (cookie, BASIC):                                        # the team without an account: nothing logged
                conn = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
                conn.request("GET", "/probe", headers=headers)
                self.assertEqual(conn.getresponse().status, 200)
                conn.close()
        self.assertEqual([(r["user_id"], r["kind"], r["input_text"], r["output_text"], r["billed_to"]) for r in usage.rows],
                         [(1, "graph_turn", "what links cysteine to meaty aroma?", "Thiols.", "shared")])


class ProfileOnlyTests(LandingProfileTests):
    """Profile switch on, pop-up off: nobody is locked out, and sign-up is not opened."""
    flags = ("user_profile",)

    def test_me_tells_the_page_which_features_are_on_and_that_sign_up_is_open_on_staging(self):
        me = self.call("GET", "/api/account/me", headers=BASIC)[1]
        self.assertEqual(me["features"], {"landing": False, "profile": True, "accounts": False, "memory": False})
        self.assertFalse(me["open_signup"])

    def register(self, email="lior@example.com", headers=BASIC, **extra):
        extra.setdefault("invite_code", "seaweed")                        # without the pop-up, sign-up keeps its invitation
        return super().register(email, headers, **extra)

    def test_someone_past_the_site_password_registers_without_an_invitation(self):
        status, _, _ = self.call("POST", "/api/account/signup", {"email": "n@example.com", "password": PW, "password_confirm": PW}, {**self.origin, **BASIC})
        self.assertEqual(status, 403)

    def test_without_the_site_password_sign_up_still_needs_an_invitation(self):
        self.assertEqual(self.call("POST", "/api/account/signup", {"email": "n@example.com", "password": PW}, self.origin)[0], 403)

    def test_the_platform_api_refuses_until_the_person_has_signed_in(self):
        status, body, _ = self.call("GET", "/api/experts", headers=BASIC)      # team password alone still works
        self.assertFalse(status == 401 and isinstance(body, dict) and body.get("error") == "sign_in_required")

    def test_signing_out_closes_the_gate_again(self):
        pass                                                              # there is no gate in this mode


class ProductionSignUpTests(LandingProfileTests):
    """In production the pop-up never opens registration by itself: the invitation rule stays."""
    app_env = "prod"

    def register(self, email="lior@example.com", headers=BASIC, **extra):
        extra.setdefault("invite_code", "seaweed")
        return super().register(email, headers, **extra)

    def test_me_tells_the_page_which_features_are_on_and_that_sign_up_is_open_on_staging(self):
        self.assertFalse(self.call("GET", "/api/account/me", headers=BASIC)[1]["open_signup"])

    def test_someone_past_the_site_password_registers_without_an_invitation(self):
        status, _, _ = self.call("POST", "/api/account/signup", {"email": "n@example.com", "password": PW, "password_confirm": PW}, {**self.origin, **BASIC})
        self.assertEqual(status, 403)

    def test_without_the_site_password_sign_up_still_needs_an_invitation(self):
        self.assertEqual(self.call("POST", "/api/account/signup", {"email": "n@example.com", "password": PW}, self.origin)[0], 403)


class SwitchesOffTests(unittest.TestCase):
    def test_all_three_new_switches_ship_off_and_the_ui_rollback_is_described(self):
        flags = json.loads(Path("Release Center/features.json").read_text())["flags"]
        for key in ("user_landing", "user_profile", "ui_refresh"):
            self.assertEqual((flags[key]["dev"], flags[key]["prod"]), (False, False), key)
        self.assertIn("ROLLBACK", flags["ui_refresh"]["note"])

    def test_accounts_stay_off_when_no_account_switch_is_on(self):
        with patch.object(server, "ACCOUNTS_DATABASE_URL", "memory"), patch.object(server, "_flag_on", lambda key: False):
            self.assertFalse(server._accounts_on())
            self.assertFalse(server._landing_on())

    def test_the_accounts_database_can_be_separate_from_the_scientific_one(self):
        self.assertTrue(hasattr(server, "ACCOUNTS_DATABASE_URL"))
        src = Path("server/meatcode_server.py").read_text()
        self.assertIn("user_accounts.PgStore(ACCOUNTS_DATABASE_URL)", src)
        self.assertIn("claude_link.PgLinkStore(ACCOUNTS_DATABASE_URL)", src)
        self.assertIn("usage_log.PgUsageStore(ACCOUNTS_DATABASE_URL)", src)

    def test_the_platform_page_loads_both_scripts(self):
        page = Path("app/meatcode_mockup.html").read_text()
        self.assertEqual(page.count("/app/assets/user-landing.js"), 1)
        self.assertEqual(page.count("/app/assets/user-profile.js"), 1)


if __name__ == "__main__":
    unittest.main()
