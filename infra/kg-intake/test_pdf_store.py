# Last updated: 2026-12-01 UTC · Claude (Opus 5.5) · original intake PDFs to Neon: stored before the inbox, never blocks an upload, sync backfills
import base64, hashlib, http.client, json, os, sys, tempfile, threading, unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
TMP = tempfile.mkdtemp()
os.environ.update(INTAKE_DATA=TMP, INTAKE_API_KEY="k" * 40, INTAKE_USER="team", INTAKE_PASSWORD="correct-horse",
                  INTAKE_MAX_MB="1", INTAKE_MAX_UPLOADS_PER_HOUR="100")
os.environ.pop("KG_PDF_DATABASE_URL", None)
sys.path.insert(0, str(Path(__file__).parent))
import intake_server as s  # noqa: E402
import pdf_store  # noqa: E402


class FakeDB:
    """Stands in for a psycopg2 connection to knowledge_graph.pdf_source."""
    def __init__(self, fail=False): self.rows, self.fail, self.opened = {}, fail, 0
    def connect(self):
        if self.fail: raise ConnectionError("neon down")
        self.opened += 1; return self
    def cursor(self): return self
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, params=None):
        if sql.startswith("SELECT sha256, graph_status"): self._result = [(k, v.get("status", "waiting"), v.get("doi"), v.get("detail")) for k, v in self.rows.items()]
        elif sql.startswith("UPDATE knowledge_graph.pdf_source SET graph_status"): self.rows[params[3]].update(status=params[0], doi=params[1], detail=params[2])
        elif sql.startswith("SELECT sha256"): self._result = [(k,) for k in self.rows]
        else:
            sha, name, uploader, rights, size, pdf, received = params
            self.rows.setdefault(sha, {"file": name, "uploader": uploader, "rights": rights, "size": size, "pdf": bytes(getattr(pdf, "adapted", pdf)), "received": received})
    def __iter__(self): return iter(self._result)
    def commit(self): pass
    def close(self): pass


def basic(): return "Basic " + base64.b64encode(b"team:correct-horse").decode()


class PdfStoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for p in (s.INBOX, s.BATCH, s.PROV): p.mkdir(parents=True, exist_ok=True)
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), s.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()
    def setUp(self):
        s._fails.clear(); os.environ["KG_PDF_DATABASE_URL"] = "postgresql://fake"; self.db = FakeDB()
        self._orig = pdf_store._connect; pdf_store._connect = lambda: self.db.connect()
    def tearDown(self):
        pdf_store._connect = self._orig; os.environ.pop("KG_PDF_DATABASE_URL", None); pdf_store._state["last_error"] = None
    def upload(self, body, who="Tester"):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port)
        c.request("PUT", "/api/upload", body=body, headers={"Authorization": basic(), "X-Uploader": who, "X-Filename": "paper.pdf",
                                                             "Content-Length": str(len(body))})
        r = c.getresponse(); return r.status, json.loads(r.read() or b"{}")

    def test_pdf_is_in_neon_before_it_enters_the_inbox(self):
        body = b"%PDF-1.7\n first \n%%EOF"; sha = hashlib.sha256(body).hexdigest(); seen = {}
        real = pdf_store.store_now
        def spy(meta, data):
            seen["in_inbox_when_stored"] = (s.INBOX / meta["file"]).exists(); return real(meta, data)
        s.pdf_store.store_now = spy
        try: code, j = self.upload(body)
        finally: s.pdf_store.store_now = real
        self.assertEqual((code, j["stored_in_neon"]), (202, True)); self.assertFalse(seen["in_inbox_when_stored"])
        row = self.db.rows[sha]; self.assertEqual((row["pdf"], row["uploader"], row["size"]), (body, "Tester", len(body)))
        self.assertTrue((s.INBOX / row["file"]).exists())

    def test_neon_down_never_refuses_an_upload_and_sync_backfills_later(self):
        body = b"%PDF-1.7\n second \n%%EOF"; sha = hashlib.sha256(body).hexdigest()
        self.db.fail = True
        code, j = self.upload(body); self.assertEqual((code, j["stored_in_neon"]), (202, False))
        self.assertIn("ConnectionError", pdf_store.status()["last_error"])
        self.db.fail = False
        self.assertGreaterEqual(pdf_store.sync_once(s.PROV, s.INBOX), 1); self.assertIn(sha, self.db.rows)
        self.assertEqual(pdf_store.sync_once(s.PROV, s.INBOX), 0)   # idempotent
        self.assertEqual(pdf_store.status()["stored"], len(self.db.rows))

    def test_sync_skips_missing_files_and_wrong_content(self):
        body = b"%PDF-1.7\n gone \n%%EOF"; sha = hashlib.sha256(body).hexdigest()
        (s.PROV / f"{sha}.json").write_text(json.dumps({"sha256": sha, "file": f"{sha[:12]}-gone.pdf"}))
        pdf_store.sync_once(s.PROV, s.INBOX); self.assertNotIn(sha, self.db.rows); self.assertGreaterEqual(pdf_store.status()["missing_files"], 1)
        (s.INBOX / f"{sha[:12]}-gone.pdf").write_bytes(b"%PDF-tampered")
        with self.assertRaises(ValueError): pdf_store.sync_once(s.PROV, s.INBOX)
        (s.INBOX / f"{sha[:12]}-gone.pdf").write_bytes(body); pdf_store.sync_once(s.PROV, s.INBOX); self.assertIn(sha, self.db.rows)

    def test_each_row_follows_the_ledger_status_doi_and_reason(self):
        import sqlite3
        shas = {}
        for name in ("done", "held", "bad", "busy", "new"):
            body = b"%PDF-1.7\n " + name.encode() + b" \n%%EOF"; shas[name] = hashlib.sha256(body).hexdigest(); self.upload(body)
        ledger = Path(tempfile.mkdtemp()) / "papers.sqlite"; con = sqlite3.connect(ledger)
        con.execute("CREATE TABLE papers (pdf_sha256 TEXT PRIMARY KEY, pdf_path TEXT, paper_doi TEXT, status TEXT, reason TEXT)")
        con.executemany("INSERT INTO papers VALUES (?,?,?,?,?)", [
            (shas["done"], "p", "10.1/done", "processed", None), (shas["held"], "p", "10.1/held", "review_required", "possible duplicate text"),
            (shas["bad"], "p", None, "failed", "GROBID HTTP 500"), (shas["busy"], "p", "10.1/busy", "submitted", None)]); con.commit(); con.close()
        pdf_store.sync_once(s.PROV, s.INBOX, ledger)
        got = {name: (self.db.rows[sha].get("status", "waiting"), self.db.rows[sha].get("doi"), self.db.rows[sha].get("detail")) for name, sha in shas.items()}
        self.assertEqual(got, {"done": ("in_graph", "10.1/done", None), "held": ("held_for_review", "10.1/held", "possible duplicate text"),
                               "bad": ("failed", None, "GROBID HTTP 500"), "busy": ("in_progress", "10.1/busy", None), "new": ("waiting", None, None)})
        self.assertEqual(pdf_store.status()["statuses"]["in_graph"], 1)
        con = sqlite3.connect(ledger); con.execute("UPDATE papers SET status='processed' WHERE pdf_sha256=?", (shas["busy"],)); con.commit(); con.close()
        pdf_store.sync_once(s.PROV, s.INBOX, ledger); self.assertEqual(self.db.rows[shas["busy"]]["status"], "in_graph")   # follows later changes
        pdf_store.sync_once(s.PROV, s.INBOX)                                       # no ledger: PDFs still sync, nothing breaks
        self.assertIsNone(pdf_store.status()["last_error"])

    def test_off_without_url_and_status_reports_it(self):
        os.environ.pop("KG_PDF_DATABASE_URL")
        self.assertFalse(pdf_store.store_now({"sha256": "x"}, b"")); self.assertEqual(self.db.opened, 0)
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port); c.request("GET", "/api/status", headers={"Authorization": basic()})
        j = json.loads(c.getresponse().read()); self.assertFalse(j["pdf_store"]["configured"]); self.assertIn("received", j)

    def test_log_and_status_never_contain_the_url(self):
        os.environ["KG_PDF_DATABASE_URL"] = "postgresql://kg_intake_writer:s3cret-value@host/db"; self.db.fail = True
        pdf_store.store_now({"sha256": "0" * 64, "file": "a.pdf"}, b"%PDF-x")
        self.assertNotIn("s3cret", json.dumps(pdf_store.status()))


if __name__ == "__main__": unittest.main()
