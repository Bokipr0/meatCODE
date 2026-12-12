# Last updated: 2026-12-10 UTC · Claude (Fable 5.2) · Denver's note box and the DEV label in the new look (flag ui_refresh)
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIDGET = (ROOT / "app/assets/denver/denver-widget.js").read_text(encoding="utf-8")
BUNDLE = (ROOT / "app/assets/denver/oracle-companion.js").read_text(encoding="utf-8")


class DenverNewLookTests(unittest.TestCase):
    def test_the_note_box_follows_the_page_only_in_the_new_look(self):
        self.assertIn("this.toggleAttribute('ui-refresh',document.body.classList.contains('ff-ui_refresh'))", WIDGET)
        for rule in (":host([ui-refresh]) .paper{", ":host([ui-refresh]) textarea{", ":host([ui-refresh]) .submit{"):
            self.assertIn(rule, WIDGET)
        paper = WIDGET.split(":host([ui-refresh]) .paper{")[1].split("}")[0]
        self.assertIn("border-radius:14px", paper); self.assertIn("background:#fff", paper)
        self.assertNotIn("#491d20", paper)                                   # no dark wine frame in the new look
        self.assertIn("background:#367b88", WIDGET.split(":host([ui-refresh]) .submit{")[1].split("}")[0])
        self.assertIn(".paper{position:absolute;z-index:2;width:230px", WIDGET)   # the old look keeps its own box

    def test_the_bundle_is_rebuilt_from_the_sources_and_its_version_changed(self):
        self.assertEqual(subprocess.run([sys.executable, str(ROOT / "pipeline/build_denver_companion.py"), "--check"]).returncode, 0)
        self.assertIn(":host([ui-refresh]) .paper{", BUNDLE)
        page = (ROOT / "app/meatcode_mockup.html").read_text(encoding="utf-8")
        self.assertRegex(page, r"oracle-companion\.js\?v=20261210-[a-z]+")

    def test_the_dev_label_is_hidden_in_the_new_look_only(self):
        css = (ROOT / "app/assets/ui-refresh.css").read_text(encoding="utf-8")
        self.assertIn("body.ff-ui_refresh .mc-dev-label { display: none !important; }", css)
        js = (ROOT / "app/assets/environment-badge.js").read_text(encoding="utf-8")
        self.assertIn("badge.textContent='DEV'", js)                         # still labelled in the old look


if __name__ == "__main__":
    unittest.main()
