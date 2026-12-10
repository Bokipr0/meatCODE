# Last updated: 2026-12-10 14:50 UTC · Claude (Opus 5.5) · + DEV / DEMO labels sent with the page; DEMO in the new style; top bar never lets the brand slide under the navigation · prev 2026-12-10 11:05 UTC · Claude (Opus 5.5) · first version: the interface pages are sent in their final look (Lior: "the new UI must not be an overlay on the original UI; when entering the site the previous UI is noticeable")
"""The platform page and the Science, Ecosystem and Graph Oracle pages are sent with the switch state already in them,
so the browser's first paint is the final look. Before this, the old look showed until GET /api/flags answered
(measured locally: 368 ms on the platform page on an 80 ms / 20 Mbps link, longer on staging)."""
import gzip
import http.client
import json
import os
import re
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "local-fixture-not-a-key", "DATABASE_URL": "", "APP_ENV": "dev"}):
    import meatcode_server as server

PAGE = (b'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        b'<link rel="preconnect" href="https://fonts.googleapis.com">\n'
        b'<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
        b'<link href="https://fonts.googleapis.com/css2?family=Varela+Round&display=swap" rel="stylesheet">\n'
        b'<script>var s = "<body class=fake>";</script>\n</head>\n<body data-clarity-mask="true" class="keep">\n<p>x</p>\n</body></html>\n')


def tag(html, name):
    start = html.lower().index(b"</head>") if name == "body" else 0       # the real body, not one inside a script
    return re.compile(rb"<" + name.encode() + rb"(\s[^>]*)?>", re.I).search(html, start).group(0).decode()


class FirstPaintHtml(unittest.TestCase):
    def test_new_look_is_in_the_page_before_any_script_runs(self):
        out = server.first_paint_html(PAGE, {"ui_refresh": True, "user_profile": True, "beta": False, "denver": False}, "platform")
        self.assertEqual(tag(out, "html"), '<html lang="en" class="mc-ui-refresh" data-mc-flags="server">')
        body = tag(out, "body")
        self.assertIn('class="keep ff-ui_refresh ff-user_profile mc-denver-off"', body)   # existing class kept, ON switches added
        self.assertIn('data-clarity-mask="true"', body)
        self.assertIn('data-ur-page="platform"', body)
        self.assertNotIn("ff-beta", body)
        self.assertIn(b'<link id="mcUiRefreshFonts" rel="stylesheet" href="/app/assets/fonts/ibm-plex/ibm-plex.css">', out)
        self.assertEqual(out.count(b'rel="preload" as="font"'), 3)
        self.assertLess(out.index(b"mcUiRefreshFonts"), out.index(b"</head>"))
        self.assertNotIn(b"Varela+Round", out)                       # the old look's font is not downloaded under the new look
        self.assertNotIn(b"fonts.googleapis.com", out)
        self.assertIn(b'var s = "<body class=fake>";', out)          # only the real tags change
        unquoted = server.first_paint_html(PAGE.replace(b'class="keep"', b"class=keep"), {"ui_refresh": True}, "platform")
        self.assertEqual(tag(unquoted, "body").count("class="), 1)      # an unquoted class is merged, not doubled

    def test_switch_off_is_the_previous_ui_untouched(self):
        out = server.first_paint_html(PAGE, {"ui_refresh": False, "user_profile": True}, "platform")
        self.assertEqual(tag(out, "html"), '<html lang="en" data-mc-flags="server">')   # no empty class attribute
        self.assertNotIn("data-ur-page", tag(out, "body"))
        self.assertIn('class="keep ff-user_profile"', tag(out, "body"))
        self.assertIn(b"Varela+Round", out)
        self.assertNotIn(b"ibm-plex", out)

    def test_same_classes_as_the_platform_flag_pass(self):
        out = server.first_paint_html(PAGE, {"analytics_module": True, "denver": True, "bad key<": True}, "platform")
        body = tag(out, "body")
        self.assertIn("ff-analytics_module", body); self.assertIn("ff-analytics", body)   # legacy registry without `analytics`
        self.assertNotIn("mc-denver-off", body); self.assertNotIn("bad key", body)
        explicit = server.first_paint_html(PAGE, {"analytics_module": True, "analytics": False}, "platform")
        self.assertNotIn(" ff-analytics ", " " + tag(explicit, "body").replace('"', " ") + " ")   # an explicit OFF wins

    def test_avatar_image_is_requested_early_when_its_switch_is_on(self):
        on = server.first_paint_html(PAGE, {"meatcode_avatar": True}, "platform")
        self.assertIn(b'<link rel="preload" as="image" href="/app/assets/meatcode-avatar.jpg">', on)
        self.assertNotIn(b"meatcode-avatar", server.first_paint_html(PAGE, {"meatcode_avatar": True}, "science"))

    def test_a_page_without_html_or_body_is_returned_unchanged(self):
        self.assertEqual(server.first_paint_html(b"<p>fragment</p>", {"ui_refresh": True}, "platform"), b"<p>fragment</p>")

    def test_the_real_pages(self):
        for path, page in server.FIRST_PAINT_PAGES.items():
            raw = (ROOT / path.lstrip("/")).read_bytes()
            out = server.first_paint_html(raw, {"ui_refresh": True, "denver": False}, page)
            self.assertIn("mc-ui-refresh", tag(out, "html"), path)
            self.assertIn("ff-ui_refresh", tag(out, "body"), path)
            self.assertIn(f'data-ur-page="{page}"', tag(out, "body"), path)
            self.assertEqual(out.count(b'data-mc-flags="server"'), 1, path)
            self.assertIn(b"/app/assets/ui-refresh.js", out, path)
            self.assertIn(b"ibm-plex.css", out.split(b"</head>")[0], path)


class BrandLabels(unittest.TestCase):
    NAME = b'<a class="brand-name mc-home-newchat" href="#oracle" title="Oracle home">MeatCODE</a>'
    PAGE2 = PAGE.replace(b"<p>x</p>", NAME + NAME)

    def test_dev_and_demo_labels_are_in_every_brand_name_on_staging(self):
        out = server.first_paint_html(self.PAGE2, {"ui_refresh": True, "demo_badge": True}, "platform", dev=True)
        self.assertEqual(out.count(b'>MeatCODE<span class="mc-dev-label"'), 2)
        self.assertEqual(out.count(b'class="mc-demo-label"'), 2)
        self.assertLess(out.index(b"mc-dev-label"), out.index(b"mc-demo-label"))        # DEV, then DEMO
        self.assertIn("mc-development-site", tag(out, "body"))
        self.assertIn("Development site \u00b7 developer".encode("utf-8"), out)
        again = server.first_paint_html(out, {"demo_badge": True}, "platform", dev=True)
        self.assertEqual(again.count(b'class="mc-dev-label"'), 2)                       # never doubled

    def test_production_and_other_pages_get_no_dev_label(self):
        prod = server.first_paint_html(self.PAGE2, {"demo_badge": False}, "platform", dev=False)
        self.assertNotIn(b"mc-dev-label", prod); self.assertNotIn(b"mc-demo-label", prod)
        self.assertNotIn("mc-development-site", tag(prod, "body"))
        self.assertNotIn(b"mc-dev-label", server.first_paint_html(self.PAGE2, {}, "science", dev=True))

    def test_the_real_platform_page_has_one_label_pair_per_top_bar(self):
        raw = (ROOT / "app" / "meatcode_mockup.html").read_bytes()
        bars = raw.count(b'<a class="brand-name')
        out = server.first_paint_html(raw, {"ui_refresh": True, "demo_badge": True}, "platform", dev=True)
        self.assertGreater(bars, 0)
        self.assertEqual(out.count(b'class="mc-dev-label"'), bars)
        self.assertEqual(out.count(b'class="mc-demo-label"'), bars)

    def test_scripts_and_styles_follow_the_server_sent_labels(self):
        js = (ROOT / "app" / "assets" / "oracle-appearance.js").read_text()
        branch = js[js.index("getAttribute('data-mc-flags')==='server'"):]
        self.assertLess(branch.index("apply();"), branch.index("fetch('/api/flags'"))  # no wait for the request
        self.assertIn("if(brand.querySelector('.mc-dev-label'))return;", (ROOT / "app" / "assets" / "environment-badge.js").read_text())
        css = (ROOT / "app" / "assets" / "ui-refresh.css").read_text()
        self.assertIn("body.ff-ui_refresh .mc-demo-label", css)                              # DEMO in the new style
        self.assertIn("body.ff-ui_refresh .topbar .brand { justify-self: start; margin-right: 0; width: auto;", css)
        self.assertIn("grid-template-columns: minmax(max-content, 1fr) minmax(0, auto) minmax(max-content, 1fr)", css)


class FirstPaintHttp(unittest.TestCase):
    def setUp(self):
        self.flags = {"ui_refresh": {"dev": True, "prod": False}, "denver": {"dev": False, "prod": True}}
        for p in (patch.object(server, "APP_ENV", "dev"), patch.object(server, "SITE_PASSWORD", ""),
                  patch.object(server, "load_flags", lambda: json.loads(json.dumps(self.flags)))):
            p.start(); self.addCleanup(p.stop)
        server._first_paint_cache.clear()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close); self.addCleanup(self.httpd.shutdown)

    def get(self, path, method="GET", **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=20)
        try:
            c.request(method, path, headers=headers)
            r = c.getresponse()
            return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
        finally:
            c.close()

    def test_served_in_the_final_look_with_a_switch_aware_etag(self):
        status, h, body = self.get("/app/meatcode_mockup.html")
        self.assertEqual(status, 200)
        self.assertIn("mc-ui-refresh", tag(body, "html")); self.assertIn("mc-denver-off", tag(body, "body"))
        self.assertEqual(h["content-type"], "text/html; charset=utf-8")
        self.assertIn("no-cache", h["cache-control"]); self.assertNotIn("last-modified", h)
        etag = h["etag"]
        self.assertEqual(self.get("/app/meatcode_mockup.html", **{"If-None-Match": etag})[0], 304)
        self.flags["ui_refresh"]["dev"] = False                       # switched off in the Release Center
        status, h2, body2 = self.get("/app/meatcode_mockup.html", **{"If-None-Match": etag})
        self.assertEqual(status, 200)                                  # a cached copy in the old switch state is never reused
        self.assertNotEqual(h2["etag"], etag); self.assertNotIn("mc-ui-refresh", tag(body2, "html"))

    def test_gzip_head_and_embedded_module_pages(self):
        status, h, body = self.get("/app/modules/science.html?embed=1", **{"Accept-Encoding": "gzip"})
        self.assertEqual((status, h["content-encoding"]), (200, "gzip"))
        self.assertIn('data-ur-page="science"', tag(gzip.decompress(body), "body"))
        status, h, body = self.get("/app/modules/graph-oracle.html", method="HEAD")
        self.assertEqual((status, body), (200, b"")); self.assertGreater(int(h["content-length"]), 0)

    def test_other_files_are_served_as_before(self):
        status, h, body = self.get("/app/assets/ui-refresh.js")
        self.assertEqual(status, 200)
        self.assertIn("last-modified", h)


class Fonts(unittest.TestCase):
    def test_every_font_the_sheet_names_is_shipped_with_its_licence(self):
        folder = ROOT / "app" / "assets" / "fonts" / "ibm-plex"
        css = (folder / "ibm-plex.css").read_text()
        files = re.findall(r"url\(([^)]+)\)", css)
        self.assertEqual(len(files), 6)
        for name in files:
            self.assertEqual((folder / name).read_bytes()[:4], b"wOF2", name)
        for path in server.UI_REFRESH_FONT_PRELOAD:
            self.assertTrue((ROOT / path.lstrip("/")).is_file(), path)
        self.assertIn("SIL Open Font License", (folder / "OFL.txt").read_text())
        self.assertNotIn("googleapis", (ROOT / "app" / "assets" / "ui-refresh.js").read_text())


class Scripts(unittest.TestCase):
    def test_ui_refresh_follows_a_server_sent_page_without_asking_again(self):
        js = (ROOT / "app" / "assets" / "ui-refresh.js").read_text()
        branch = js[js.index("getAttribute('data-mc-flags') === 'server'"):]
        self.assertLess(branch.index("return;"), branch.index("ask();"))   # a failed request can no longer switch the look off

    def test_avatar_first_paint_rule(self):
        html = (ROOT / "app" / "meatcode_mockup.html").read_text()
        self.assertIn("body.ff-meatcode_avatar #oracle .oracle-empty-state .icon:not(:has(.mc-avatar-change))", html)


if __name__ == "__main__":
    unittest.main()
