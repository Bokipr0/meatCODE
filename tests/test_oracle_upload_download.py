# Last updated: 2026-12-12 UTC · Claude (Fable 5.2) · uploaded files come back exactly as they went in (admin list, download route, local script)
"""A file is uploaded through the real request handler, then downloaded: the bytes, the name and the type must be the
same. Storage is an in-memory stand-in with the same methods as oracle_uploads.PgStore."""
import hashlib
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "local-fixture-not-a-key", "DATABASE_URL": "", "APP_ENV": "dev"}):
    import meatcode_server as server
import oracle_uploads
import download_uploaded_files
from test_oracle_uploads import DOCX, JPG, PDF, PNG, XLSX

SAMPLES = {"pdf": ("trial results.pdf", PDF), "docx": ("מתכון – notes.docx", DOCX), "xlsx": ("volatiles 2026.xlsx", XLSX),
           "png": ("plot.png", PNG + bytes(range(256)) * 40), "jpg": ("photo.jpeg", JPG + os.urandom(5000))}
SESSION = "browser-session-0123456789abcdef"
DEV = {"APP_ENV": "dev", "DATABASE_URL": "postgres://x/dev"}


class MemoryFiles:
    """Same methods as oracle_uploads.PgStore."""
    def __init__(self):
        self.rows, self.clock = {}, 0

    def save(self, row):
        self.clock += 1
        self.rows[row["file_id"]] = dict(row, created_at="2026-12-12T10:%02d:00+00:00" % self.clock, question=None, use_count=0)

    def listing(self, environment, limit=500):
        rows = [r for r in self.rows.values() if r["environment"] == environment]
        return [{k: r.get(k) for k in oracle_uploads.LIST_COLUMNS} for r in sorted(rows, key=lambda r: r["created_at"], reverse=True)][:limit]

    def fetch(self, file_id, environment):
        r = self.rows.get(file_id)
        if not r or r["environment"] != environment:
            return None
        return {k: r[k] for k in ("file_id", "file_name", "file_format", "media_type", "size_bytes", "sha256", "user_id", "content")}


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.files = MemoryFiles()
        env = {**os.environ, **DEV}
        for p in (patch.object(oracle_uploads, "store", lambda environ=None: self.files),
                  patch.object(server, "SITE_PASSWORD", ""), patch.object(server, "_accounts_on", lambda: False),
                  patch.object(os, "environ", env)):
            p.start()
            self.addCleanup(p.stop)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def call(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        try:
            c.request(method, path, body=body, headers=headers or {})
            r = c.getresponse()
            return r.status, r.read(), {k.lower(): v for k, v in r.getheaders()}
        finally:
            c.close()

    def upload(self, name, data, oracle="classic"):
        from urllib.parse import quote
        status, raw, _ = self.call("POST", "/api/oracle/uploads", data, {
            "X-Oracle": oracle, "X-Upload-Session": SESSION, "X-File-Name": quote(name), "Content-Type": "application/octet-stream"})
        self.assertEqual(status, 200, raw)
        return json.loads(raw)["file_id"]

    def admin(self):
        return patch.dict(os.environ, {"RELEASE_CENTER": "1"})          # the local cockpit: loopback + this marker

    def test_every_format_comes_back_byte_for_byte_with_its_name_and_type(self):
        ids = {kind: self.upload(name, data) for kind, (name, data) in SAMPLES.items()}
        with self.admin():
            for kind, (name, data) in SAMPLES.items():
                status, body, h = self.call("GET", "/api/oracle/uploads/%s/download" % ids[kind])
                self.assertEqual(status, 200, kind)
                self.assertEqual(body, data, kind)                                    # the exact bytes
                self.assertEqual(h["x-file-sha256"], hashlib.sha256(data).hexdigest())
                self.assertEqual(h["content-type"], oracle_uploads.FORMATS[kind])
                self.assertEqual(int(h["content-length"]), len(data))
                self.assertTrue(h["content-disposition"].startswith("attachment;"))
                self.assertEqual(h["x-content-type-options"], "nosniff")
        from urllib.parse import quote
        with self.admin():
            h = self.call("GET", "/api/oracle/uploads/%s/download" % ids["docx"])[2]
        self.assertIn("filename*=UTF-8''" + quote(SAMPLES["docx"][0]), h["content-disposition"])   # the original name, any alphabet

    def test_the_admin_list_shows_every_file_without_content(self):
        ids = [self.upload(name, data, "graph") for name, data in SAMPLES.values()]
        with self.admin():
            status, raw, _ = self.call("GET", "/api/admin/uploads")
        listed = json.loads(raw)
        self.assertEqual((status, listed["environment"], len(listed["files"])), (200, "dev", 5))
        self.assertEqual({f["file_id"] for f in listed["files"]}, set(ids))
        self.assertTrue(all("content" not in f and not any(k.endswith("_file") for k in f) for f in listed["files"]))
        self.assertTrue(all(f["download"] == "/api/oracle/uploads/%s/download" % f["file_id"] for f in listed["files"]))

    def test_nobody_else_can_list_or_download(self):
        file_id = self.upload(*SAMPLES["pdf"])
        self.assertEqual(self.call("GET", "/api/admin/uploads")[0], 404)
        self.assertEqual(self.call("GET", "/api/oracle/uploads/%s/download" % file_id)[0], 404)
        with self.admin():
            for bad in ("not-a-file", "00000000-0000-0000-0000-000000000000", "../../etc/passwd"):
                self.assertEqual(self.call("GET", "/api/oracle/uploads/%s/download" % bad)[0], 404, bad)

    def test_a_signed_in_person_gets_their_own_file_only(self):
        mine = dict(user_id=7, file_id="x"); theirs = dict(user_id=8); anonymous = dict(user_id=None)
        person = {"id": 7}
        self.assertTrue(oracle_uploads.may_download(mine, person, False))
        self.assertFalse(oracle_uploads.may_download(theirs, person, False))
        self.assertFalse(oracle_uploads.may_download(anonymous, person, False))
        self.assertFalse(oracle_uploads.may_download(mine, None, False))
        self.assertTrue(oracle_uploads.may_download(anonymous, None, True))

    def test_a_damaged_stored_file_is_never_handed_out_as_if_it_were_whole(self):
        file_id = self.upload(*SAMPLES["png"])
        self.files.rows[file_id]["content"] = self.files.rows[file_id]["content"][:-1]
        with self.admin():
            self.assertEqual(self.call("GET", "/api/oracle/uploads/%s/download" % file_id)[0], 500)

    def test_the_download_name_always_ends_in_the_real_format(self):
        self.assertEqual(oracle_uploads.attachment_name("report", "pdf"), "report.pdf")
        self.assertEqual(oracle_uploads.attachment_name("photo.jpeg", "jpg"), "photo.jpeg")
        self.assertEqual(oracle_uploads.attachment_name('a/b\\\\c"d.xlsx', "xlsx"), "a b c d.xlsx")
        self.assertEqual(oracle_uploads.attachment_name("", "png"), "file.png")

    def test_the_local_script_saves_exact_copies_and_refuses_damaged_ones(self):
        ids = {kind: self.upload(name, data) for kind, (name, data) in SAMPLES.items()}
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(download_uploaded_files.main(["--out", folder], store=self.files), 0)
            saved = sorted(Path(folder).iterdir())
            self.assertEqual(len(saved), 5)
            for kind, (name, data) in SAMPLES.items():
                match = [p for p in saved if ids[kind][:8] in p.name]
                self.assertEqual(len(match), 1); self.assertEqual(match[0].read_bytes(), data)
                self.assertTrue(match[0].name.endswith(name.rsplit(".", 1)[1]))
            self.assertEqual(download_uploaded_files.main(["--out", folder], store=self.files), 0)      # again: nothing rewritten
            self.assertEqual(len(list(Path(folder).iterdir())), 5)
        self.files.rows[ids["pdf"]]["content"] += b"x"
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(download_uploaded_files.main(["--out", folder, "--id", ids["pdf"]], store=self.files), 1)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_a_long_name_keeps_its_extension(self):
        for kind in ("pdf", "docx", "xlsx", "png", "jpg"):
            for length in (140, 146, 147, 150, 196, 200):
                name = oracle_uploads.attachment_name("n" * length, kind)
                self.assertTrue(name.endswith("." + kind), (kind, length)); self.assertLessEqual(len(name), 150)
        self.assertTrue(oracle_uploads.attachment_name("b" * 196 + ".pdf", "pdf").endswith(".pdf"))
        file_id = self.upload("b" * 196 + ".pdf", SAMPLES["pdf"][1])
        with self.admin():
            h = self.call("GET", "/api/oracle/uploads/%s/download" % file_id)[2]
        self.assertIn('.pdf"', h["content-disposition"])

    def test_a_caller_with_no_right_never_makes_the_server_read_the_file(self):
        file_id = self.upload(*SAMPLES["pdf"])
        reads = []
        keep = self.files.fetch
        self.files.fetch = lambda *a: reads.append(a) or keep(*a)
        self.assertEqual(self.call("GET", "/api/oracle/uploads/%s/download" % file_id)[0], 404)
        self.assertEqual(reads, [])

    def test_the_script_says_so_when_an_id_or_the_settings_file_is_missing(self):
        self.upload(*SAMPLES["pdf"])
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(download_uploaded_files.main(["--out", folder, "--id", "00000000-0000-4000-8000-000000000000"], store=self.files), 1)
            self.assertEqual(download_uploaded_files.main(["--env-file", os.path.join(folder, "nope.env")]), 1)

    def test_there_is_no_admin_page(self):
        self.assertFalse((ROOT / "app/internal/uploaded-files.html").exists())       # Lior, 12 Dec: links and the script are enough


if __name__ == "__main__":
    unittest.main()
