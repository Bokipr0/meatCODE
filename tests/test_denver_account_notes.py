# Last updated: 2026-12-12 UTC · Claude (Opus 5.5) · + note box tests (no 'Use as an Oracle question' button, highlighted send confirmation); prev 2026-12-10 · Claude (Fable 5.2) · Denver notes for signed-in people on staging (POST /api/account/denver-note)
"""Over the real Handler with fake stores, like test_accounts_server: who may save a note, where, and what is stored."""
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_accounts_server as base            # its harness (real server, fake stores); only this file's tests run here
import user_accounts

server = base.server
ROOT = Path(__file__).resolve().parents[1]


class DenverAccountNoteTests(unittest.TestCase):
    setUp = base.AccountsServerTests.setUp
    call = base.AccountsServerTests.call
    sign_up = base.AccountsServerTests.sign_up

    def origin(self):
        return {"Origin": "http://127.0.0.1:%d" % self.port}

    def note(self, body, headers=None):
        return self.call("POST", "/api/account/denver-note", body, {**self.origin(), **(headers or {})})[:2]

    def test_each_signed_in_person_gets_their_own_notes(self):
        with patch.object(server, "APP_ENV", "dev"):
            a, b = self.sign_up("a@example.com"), self.sign_up("b@example.com")
            self.assertEqual(self.note({"text": "  The sources list is long.  ", "chat_id": "oq-1"}, a), (200, {"ok": True}))
            self.assertEqual(self.note({"text": "Second note from A"}, a)[0], 200)
            self.assertEqual(self.note({"text": "B liked the process map"}, b)[0], 200)
        ids = {u["email"]: u["id"] for u in self.users.by_id.values()}
        mine = [(n["user_id"], n["note"], n["chat_id"]) for n in self.users.notes]
        self.assertEqual(mine, [(ids["a@example.com"], "The sources list is long.", "oq-1"),
                                (ids["a@example.com"], "Second note from A", None),
                                (ids["b@example.com"], "B liked the process map", None)])
        self.assertTrue(all(n["session_ref"] and len(n["session_ref"]) == 12 for n in self.users.notes))
        self.assertEqual(len({n["session_ref"] for n in self.users.notes}), 2)          # one session per person

    def test_without_a_session_nothing_is_saved(self):
        with patch.object(server, "APP_ENV", "dev"):
            self.assertEqual(self.note({"text": "anonymous"})[0], 401)
            self.assertEqual(self.note({"text": "team password only"}, base.BASIC)[0], 401)   # the shared password is not a person
        self.assertFalse(getattr(self.users, "notes", []))

    def test_production_does_not_have_this_address(self):
        with patch.object(server, "APP_ENV", "dev"):
            a = self.sign_up()
        with patch.object(server, "APP_ENV", "prod"):
            self.assertEqual(self.note({"text": "should not be stored"}, a)[0], 404)
        self.assertFalse(getattr(self.users, "notes", []))

    def test_bad_notes_and_foreign_origins_are_refused(self):
        with patch.object(server, "APP_ENV", "dev"):
            a = self.sign_up()
            for body in ({}, {"text": ""}, {"text": "   "}, {"text": 5}, {"text": "x" * 2001}, {"text": "bad\x00char"}):
                self.assertEqual(self.note(body, a)[0], 400, body)
            status, _, _ = self.call("POST", "/api/account/denver-note", {"text": "hi"}, {**a, "Origin": "https://evil.example"})
            self.assertEqual(status, 403)
            self.assertEqual(self.note({"text": "x" * 2000}, a)[0], 200)                  # the limit itself is fine
        self.assertEqual(len(self.users.notes), 1)

    def test_the_page_falls_back_to_the_account_and_the_table_exists(self):
        js = (ROOT / "app/assets/denver/denver-oracle.js").read_text(encoding="utf-8")
        self.assertIn("fetch('/api/account/denver-note'", js)
        self.assertIn("Your note was saved to your account.", js)
        self.assertIn("MCResearch.submitNote(e.detail.text,context)", js)                 # the production research path is untouched
        self.assertEqual(subprocess.run([sys.executable, str(ROOT / "pipeline/build_denver_companion.py"), "--check"]).returncode, 0)
        sql = (ROOT / "db/migrations/0044_app_denver_notes.sql").read_text(encoding="utf-8")
        self.assertIn("REFERENCES app_users(id) ON DELETE CASCADE", sql)
        self.assertIn("INSERT INTO app_denver_notes (user_id, note, session_ref, chat_id, user_agent)",
                      (ROOT / "server/user_accounts.py").read_text(encoding="utf-8"))


class DenverNoteBoxTests(unittest.TestCase):
    """The note box people see (Lior, 12 Dec 2026): no 'Use as an Oracle question' button, and a clearly highlighted result."""

    def setUp(self):
        self.src = (ROOT / "app/assets/denver/denver-widget.js").read_text(encoding="utf-8")
        self.bundle = (ROOT / "app/assets/denver/oracle-companion.js").read_text(encoding="utf-8")

    def test_the_oracle_question_button_is_gone_from_the_product_box(self):
        for js in (self.src, self.bundle):
            self.assertNotIn("textContent='Use as an Oracle question", js)               # the label is never put on a button any more
            self.assertIn("this.shadowRoot.querySelector('.oracle').remove();", js)      # the product (viewport) box removes the button
            self.assertIn("if(oracleBtn)oracleBtn.onclick=", js)                         # and nothing breaks without it

    def test_a_sent_note_is_confirmed_loudly(self):
        for js in (self.src, self.bundle):
            self.assertIn("output[data-state=success]{background:#e3f6e8", js)           # green banner
            self.assertIn("output[data-state=error]{background:#fdecec", js)             # red banner
            self.assertIn("sb.textContent='Note sent ✓'", js)                            # the Send button itself confirms
            self.assertIn("this.output.dataset.state=state", js)
            self.assertIn("prefers-reduced-motion:reduce){output[data-state]{animation:none!important}", js)

    def test_the_page_loads_the_rebuilt_bundle(self):
        page = (ROOT / "app/meatcode_mockup.html").read_text(encoding="utf-8")
        self.assertIn("oracle-companion.js?v=20261212-notefeedback", page)               # a new version, so browsers do not keep the old script
        self.assertEqual(subprocess.run([sys.executable, str(ROOT / "pipeline/build_denver_companion.py"), "--check"]).returncode, 0)


class NotesWithoutANameTests(unittest.TestCase):
    """Production (Lior, 10 Dec 2026): a consenting visitor can send a note without entering a name."""

    def test_the_server_no_longer_asks_for_a_name(self):
        py = (ROOT / "server/user_research.py").read_text(encoding="utf-8")
        body = py.split("def _write_note(")[1].split("\ndef ")[0]
        self.assertNotIn("Name this session first", py)
        self.assertNotIn("tester_label", body)
        self.assertIn("_session(cur,environment,sid,identity,version)", body)          # consent and withdrawal are still enforced

    def test_the_page_no_longer_asks_for_a_name(self):
        js = (ROOT / "app/assets/user-research.js").read_text(encoding="utf-8")
        note = js.split("function noteContext(")[1].split("function current(")[0] if "function current(" in js.split("function noteContext(")[1] else js.split("function noteContext(")[1][:2500]
        self.assertNotIn("journey.tester_label ||", note); self.assertNotIn("!journey.tester_label", note)
        self.assertIn("if(!permitted() || !journey)return null;", note)                 # still only in a consenting production session
        self.assertNotIn("entering your name", (ROOT / "app/assets/denver/denver-oracle.js").read_text(encoding="utf-8"))


class ReleaseCenterShortcutTests(unittest.TestCase):
    def test_pressing_h_does_not_open_the_release_center(self):
        page = (ROOT / "app/meatcode_mockup.html").read_text(encoding="utf-8")
        block = page.split('<div id="rcOverlay"')[1].split("</script>")[0]
        self.assertNotIn("e.key==='h'", block); self.assertNotIn("toggle();", block)
        self.assertIn("if(e.key==='Escape'){ close(); return; }", block)                # Esc still closes it
        self.assertIn("Close (Esc)", block)

    def test_pressing_h_does_nothing_anywhere_on_the_platform_page(self):
        page = (ROOT / "app/meatcode_mockup.html").read_text(encoding="utf-8")
        self.assertNotRegex(page, r"e\.key\s*===?\s*['\"][hH]['\"]")              # no H key handler left (flow bar or Release Center)
        self.assertNotIn("press H", page)
        self.assertIn("document.getElementById('devClose').addEventListener('click'", page)   # the flow bar's own controls remain


if __name__ == "__main__":
    unittest.main()
