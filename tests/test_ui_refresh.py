# Last updated: 2026-12-03 UTC · Claude (Fable 5.2, UI agent) · the new look stays behind the ui_refresh switch (rollback = switch off)
"""UI refresh: every rule in app/assets/ui-refresh.css must be scoped to the switch, so switching
`ui_refresh` off in the Release Center gives the previous UI back. No browser needed.

Run: python3 -m unittest tests/test_ui_refresh.py   (also collected by pytest)
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "app" / "assets" / "ui-refresh.css"
JS = ROOT / "app" / "assets" / "ui-refresh.js"
PAGES = [
    ROOT / "app" / "meatcode_mockup.html",
    ROOT / "app" / "modules" / "graph-oracle.html",
    ROOT / "app" / "modules" / "science.html",
    ROOT / "app" / "modules" / "ecosystem.html",
]
SCOPES = ("body.ff-ui_refresh", "html.mc-ui-refresh")
WRAPPERS = ("@media", "@supports")           # hold ordinary rules, which are checked themselves
OPAQUE = ("@keyframes", "@font-face")        # hold no selectors


def _blocks(css):
    """Yield (prelude, body) for each top-level block, comments removed."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    depth, start, prelude = 0, 0, None
    for i, ch in enumerate(css):
        if ch == "{":
            if depth == 0:
                prelude, body_start = css[start:i].strip(), i + 1
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                yield prelude, css[body_start:i]
                start = i + 1
    assert depth == 0, "unbalanced braces in ui-refresh.css"
    assert not css[start:].strip(), "stray text outside any rule: %r" % css[start:].strip()[:80]


def _selectors(css):
    for prelude, body in _blocks(css):
        if prelude.startswith(OPAQUE):
            continue
        if prelude.startswith(WRAPPERS):
            yield from _selectors(body)
            continue
        assert not prelude.startswith("@"), "unexpected at-rule: " + prelude
        for sel in prelude.split(","):
            yield sel.strip()


class UiRefreshScope(unittest.TestCase):
    def test_files_exist(self):
        self.assertTrue(CSS.is_file())
        self.assertTrue(JS.is_file())

    def test_every_rule_is_behind_the_switch(self):
        sels = list(_selectors(CSS.read_text(encoding="utf-8")))
        self.assertGreater(len(sels), 50)
        loose = [s for s in sels if not s.startswith(SCOPES)]
        self.assertEqual(loose, [], "rules that would change the UI with the switch off")

    def test_no_imports_or_root_rules(self):
        css = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)
        self.assertNotIn("@import", css)
        self.assertNotRegex(css, r"(^|[},])\s*:root\b")

    def test_each_page_links_the_sheet_and_script_once(self):
        for page in PAGES:
            html = page.read_text(encoding="utf-8")
            self.assertEqual(html.count("ui-refresh.css"), 1, page.name)
            self.assertEqual(html.count("ui-refresh.js"), 1, page.name)
            self.assertLess(html.index("ui-refresh.css"), html.index("</head>"), page.name)

    def test_script_follows_the_release_center_switch(self):
        js = JS.read_text(encoding="utf-8")
        self.assertIn("/api/flags", js)
        self.assertIn("ui_refresh", js)
        self.assertIn("ff-ui_refresh", js)


if __name__ == "__main__":
    unittest.main()
