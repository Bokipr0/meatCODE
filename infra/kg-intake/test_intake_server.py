# Last updated: 2026-12-08 22:06 UTC · Claude (Opus 5.5) · + parsed-papers export (machine key only, manifest checks, no inbox PDFs, ledger copied) · prior: 2026-12-08 · Claude (Fable 5.2) · live indicator must never request /graphs; node count from /graph/label/list; back-off · prior: 2026-12-02 · Claude (Fable 5.2) · + pause / resume · prior: 2026-12-01 · Claude (Opus 5.5) · + uploader on recent rows · prior: 2026-12-01 · Claude (Opus 5.5) · + every failed/held paper listed and its PDF/text viewable by signed-in users only · prior: 2026-11-22 04:20 UTC · Claude (Fable 5.2) · intake: username/password sign-in, lockout, optional key, rights gate, PDF check, dedupe, audit, status
import base64, http.client, json, os, sqlite3, sys, tempfile, threading, unittest, unittest.mock
from http.server import ThreadingHTTPServer
from pathlib import Path
TMP = tempfile.mkdtemp()
os.environ.update(INTAKE_DATA=TMP, INTAKE_API_KEY="k" * 40, INTAKE_USER="team", INTAKE_PASSWORD="correct-horse", INTAKE_MAX_MB="1", INTAKE_MAX_UPLOADS_PER_HOUR="100")
sys.path.insert(0, str(Path(__file__).parent))
import intake_server as s
PDF = b"%PDF-1.7\n fixture \n%%EOF"
def basic(u="team", p="correct-horse"): return "Basic " + base64.b64encode(f"{u}:{p}".encode()).decode()
class IntakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for p in (s.INBOX, s.BATCH, s.PROV): p.mkdir(parents=True, exist_ok=True)
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), s.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()
    def setUp(self): s._fails.clear()
    def req(self, method, path, body=b"", **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port); c.request(method, path, body=body, headers=headers)
        r = c.getresponse(); raw = r.read()
        return r.status, (json.loads(raw or b"{}") if (r.getheader("Content-Type") or "").startswith("application/json") else {}), r
    def up(self, body=PDF, auth=None, rights="open_access", ev="CC-BY 4.0 https://doi.org/x", name="a.pdf", who="Tester", **extra):
        h = {"Authorization": auth or basic(), "X-Uploader": who, "X-Rights": rights, "X-Rights-Evidence": ev, "X-Filename": name, "Content-Length": str(len(body))}; h.update(extra)
        return self.req("PUT", "/api/upload", body, **h)[:2]
    def audit(self): return [json.loads(l) for l in s.AUDIT.read_text().splitlines()] if s.AUDIT.exists() else []
    def test_health_public_everything_else_needs_sign_in(self):
        self.assertEqual(self.req("GET", "/health")[0], 200)
        for path in ("/", "/api/status"):
            code, _, r = self.req("GET", path); self.assertEqual(code, 401); self.assertIn("Basic", r.getheader("WWW-Authenticate"))
            self.assertEqual(self.req("GET", path, Authorization=basic())[0], 200)
        self.assertEqual(self.req("PUT", "/api/upload", PDF)[0], 401)
    def test_wrong_password_refused_logged_and_locked_out(self):
        for _ in range(s.LOCK_AFTER): self.assertIn(self.req("GET", "/api/status", Authorization=basic(p="nope"))[0], (401, 429))
        self.assertEqual(self.audit()[-1]["reason"], "bad_password")
        self.assertEqual(self.req("GET", "/api/status", Authorization=basic())[0], 429)   # even the right password, while locked
        self.assertNotIn("nope", s.AUDIT.read_text()); self.assertNotIn("correct-horse", s.AUDIT.read_text())
    def test_wrong_user_and_malformed_header(self):
        self.assertEqual(self.req("GET", "/api/status", Authorization=basic(u="other"))[0], 401)
        self.assertEqual(self.req("GET", "/api/status", Authorization="Basic !!!")[0], 401)
    def test_machine_key_still_works(self):
        self.assertEqual(self.req("GET", "/api/status", **{"X-Intake-Key": "k" * 40})[0], 200)
        self.assertEqual(self.req("GET", "/api/status", **{"X-Intake-Key": "x" * 40})[0], 401)
    def test_rights_gate(self):
        before = len(list(s.INBOX.glob("*.pdf")))
        for r, ev in (("publisher", "x" * 10), ("open_access", "x" * 501)):
            self.assertEqual(self.up(rights=r, ev=ev)[0], 400)
        self.assertEqual(self.audit()[-1]["reason"], "rights"); self.assertEqual(len(list(s.INBOX.glob("*.pdf"))), before)
    def test_rights_choice_is_optional(self):
        code, j = self.up(body=PDF + b"no-rights", rights="", ev="")
        self.assertEqual(code, 202); self.assertEqual(json.loads((s.PROV / f"{j['sha256']}.json").read_text())["rights"], "")
    def test_name_is_mandatory(self):
        before = len(list(s.INBOX.glob("*.pdf")))
        for who in ("", "   "):
            code, j = self.up(body=PDF + b"anon", who=who); self.assertEqual(code, 400); self.assertIn("name", j["error"].lower())
        self.assertEqual(self.audit()[-1]["reason"], "no_name"); self.assertEqual(len(list(s.INBOX.glob("*.pdf"))), before)
    def test_licence_note_is_optional(self):
        self.assertEqual(self.up(body=PDF + b"no-note", ev="")[0], 202)
    def test_not_pdf_and_too_big(self):
        self.assertEqual(self.up(body=b"hello world")[0], 400)
        self.assertEqual(self.up(body=b"%PDF-" + b"0" * (1024 * 1024 + 10))[0], 413)
    def test_accept_then_dedupe_with_provenance_and_uploader(self):
        before = set(s.INBOX.glob("*.pdf"))
        code, j = self.up(body=PDF + b"1", name="..%2F..%2Fevil%20name.pdf"); self.assertEqual(code, 202)
        files = list(set(s.INBOX.glob("*.pdf")) - before); self.assertEqual(len(files), 1); self.assertNotIn("..", files[0].name); self.assertIn("evil_name", files[0].name)
        prov = json.loads((s.PROV / f"{j['sha256']}.json").read_text()); self.assertEqual(prov["rights"], "open_access"); self.assertEqual(prov["uploader"], "Tester")
        self.assertEqual(self.up(body=PDF + b"1")[1]["status"], "already_received"); self.assertEqual(len(set(s.INBOX.glob("*.pdf")) - before), 1)
    def test_pause_and_resume_need_sign_in_write_the_worker_file_and_are_audited(self):
        s.PAUSE.unlink(missing_ok=True)
        for path in ("/api/pause", "/api/resume"):
            self.assertEqual(self.req("POST", path)[0], 401)
        self.assertFalse(self.req("GET", "/api/status", Authorization=basic())[1]["paused"])
        code, j, _ = self.req("POST", "/api/pause", Authorization=basic(), **{"X-Uploader": "Lior"})
        self.assertEqual(code, 200); self.assertTrue(j["paused"]); self.assertEqual(j["by"], "Lior"); self.assertIn("in_flight", j)
        policy = json.loads(s.PAUSE.read_text()); self.assertIs(policy["paused"], True)          # the file the worker reads
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline/grobid")); import ingestion_control
        self.assertTrue(ingestion_control.paused(s.BATCH))
        first = policy["at"]; self.req("POST", "/api/pause", Authorization=basic(), **{"X-Uploader": "Someone else"})
        self.assertEqual(json.loads(s.PAUSE.read_text())["by"], "Lior")                          # a second pause changes nothing
        st = self.req("GET", "/api/status", Authorization=basic())[1]
        self.assertTrue(st["paused"]); self.assertEqual(st["pause"]["by"], "Lior"); self.assertEqual(st["pause"]["at"], first)
        self.assertEqual(self.up(body=PDF + b"while-paused")[0], 202)                             # uploads still accepted
        code, j, _ = self.req("POST", "/api/resume", Authorization=basic())
        self.assertEqual(code, 200); self.assertFalse(j["paused"]); self.assertFalse(s.PAUSE.exists())
        self.assertFalse(ingestion_control.paused(s.BATCH))
        self.assertEqual(self.req("POST", "/api/resume", Authorization=basic())[1]["paused"], False)   # resume twice is harmless
        acts = [(e.get("action"), e.get("by")) for e in self.audit() if e.get("action") in ("paused", "resumed")]
        self.assertEqual(acts[-2:], [("paused", "Lior"), ("resumed", "team")])
    def test_unreadable_pause_file_counts_as_paused_and_in_flight_is_counted(self):
        s.PAUSE.write_text("{not json"); self.assertTrue(s.pause_state()["paused"]); s.PAUSE.unlink()
        con = sqlite3.connect(s.BATCH / "papers.sqlite")
        con.execute("CREATE TABLE IF NOT EXISTS papers(pdf_sha256 TEXT PRIMARY KEY, pdf_path TEXT, status TEXT, paper_doi TEXT, reason TEXT, updated_at TEXT, track_id TEXT, body_path TEXT)")
        con.execute("INSERT OR REPLACE INTO papers(pdf_sha256,pdf_path,status,updated_at) VALUES('f'||hex(randomblob(8)),'/x/inflight.pdf','submitted','2026-12-02 10:00:00')"); con.commit(); con.close()
        self.assertGreaterEqual(self.req("GET", "/api/status", Authorization=basic())[1]["in_flight"], 1)
        con = sqlite3.connect(s.BATCH / "papers.sqlite"); con.execute("DELETE FROM papers WHERE pdf_path='/x/inflight.pdf'"); con.commit(); con.close()
    def test_status_lists_recent_papers(self):
        con = sqlite3.connect(s.BATCH / "papers.sqlite"); con.execute("CREATE TABLE IF NOT EXISTS papers (pdf_sha256 TEXT, pdf_path TEXT, paper_doi TEXT, status TEXT, reason TEXT, updated_at TEXT)")
        con.execute("INSERT INTO papers (pdf_sha256,pdf_path,paper_doi,status,reason,updated_at) VALUES ('h','/data/inbox/x.pdf','10.1/x','review_required','No DOI','t')"); con.commit(); con.close()
        _, j, _ = self.req("GET", "/api/status", Authorization=basic())
        self.assertTrue(any(r["status"] == "waiting" for r in j["recent"]) or not list(s.INBOX.glob("*.pdf")))
        self.assertEqual(j["ledger"]["review_required"], 1); self.assertEqual(j["attention"][0]["file"], "x.pdf"); self.assertIn("10.1/x", [r["doi"] for r in j["recent"]])
    def test_retry_failed_requeues_only_never_submitted_failures(self):
        con = sqlite3.connect(s.BATCH / "papers.sqlite"); con.execute("CREATE TABLE IF NOT EXISTS papers (pdf_sha256 TEXT, pdf_path TEXT, paper_doi TEXT, status TEXT, reason TEXT, updated_at TEXT, track_id TEXT)")
        try: con.execute("ALTER TABLE papers ADD COLUMN track_id TEXT")
        except sqlite3.OperationalError: pass
        con.execute("DELETE FROM papers")
        con.executemany("INSERT INTO papers (pdf_sha256,pdf_path,status,track_id) VALUES (?,?,?,?)",
                        [("a", "/d/a.pdf", "failed", None), ("b", "/d/b.pdf", "failed", "insert_1"), ("c", "/d/c.pdf", "processed", "insert_2")]); con.commit(); con.close()
        self.assertEqual(self.req("POST", "/api/retry-failed")[0], 401)
        code, j, _ = self.req("POST", "/api/retry-failed", Authorization=basic()); self.assertEqual((code, j["requeued"]), (200, 1))
        con = sqlite3.connect(s.BATCH / "papers.sqlite"); left = sorted(r[0] for r in con.execute("SELECT pdf_sha256 FROM papers")); con.close()
        self.assertEqual(left, ["b", "c"])
    def test_every_failed_and_held_paper_is_listed_and_viewable(self):
        con = sqlite3.connect(s.BATCH / "papers.sqlite")
        con.execute("CREATE TABLE IF NOT EXISTS papers (pdf_sha256 TEXT, pdf_path TEXT, paper_doi TEXT, status TEXT, reason TEXT, updated_at TEXT)")
        for col in ("track_id", "body_path"):
            try: con.execute(f"ALTER TABLE papers ADD COLUMN {col} TEXT")
            except sqlite3.OperationalError: pass
        pdf, body = s.INBOX / "held.pdf", s.BATCH / "held.body.txt"
        pdf.write_bytes(PDF + b"held"); body.write_text("Extracted body text", encoding="utf-8")
        held = "a" * 64
        (s.PROV / f"{held}.json").write_text(json.dumps({"uploader": "Dana"}))
        rows = [(f"{i:064x}", f"/nowhere/f{i}.pdf", "failed", f"GROBID error {i}", f"2026-11-{10 + i % 9:02d}", None) for i in range(60)]
        rows += [(held, str(pdf), "review_required", "No DOI in the TEI header", "2026-12-01", str(body)),
                 ("b" * 64, "/etc/hosts", "quarantined", "Overlap", "2026-11-30", "/etc/hosts"),
                 ("c" * 64, "/d/ok.pdf", "processed", None, "2026-11-30", None)]
        con.executemany("INSERT INTO papers (pdf_sha256,pdf_path,status,reason,updated_at,body_path) VALUES (?,?,?,?,?,?)", rows); con.commit(); con.close()
        def cleanup():
            c = sqlite3.connect(s.BATCH / "papers.sqlite"); c.executemany("DELETE FROM papers WHERE pdf_sha256=?", [(r[0],) for r in rows]); c.commit(); c.close()
        self.addCleanup(cleanup)
        _, j, _ = self.req("GET", "/api/status", Authorization=basic())
        review = {r["id"]: r for r in j["review"]}
        self.assertEqual(len(review), 62)                                   # all 60 failed + review + quarantine, no cap; processed excluded
        h = review[held]
        self.assertEqual((h["group"], h["uploader"], h["has_pdf"], h["has_text"]), ("review", "Dana", True, True))
        self.assertEqual((review["b" * 64]["group"], review["b" * 64]["has_pdf"]), ("review", False))   # outside the data folder
        self.assertEqual(review[f"{0:064x}"]["group"], "failed")
        self.assertEqual({r["file"]: r["uploader"] for r in j["recent"]}.get("held.pdf"), "Dana")          # All table names the uploader too
        code, _, r = self.req("GET", f"/api/papers/{held}/pdf"); self.assertEqual(code, 401)
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port); c.request("GET", f"/api/papers/{held}/pdf", headers={"Authorization": basic()})
        r = c.getresponse(); data = r.read()
        self.assertEqual((r.status, r.getheader("Content-Type"), data), (200, "application/pdf", PDF + b"held"))
        self.assertIn("inline", r.getheader("Content-Disposition")); self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port); c.request("GET", f"/api/papers/{held}/text", headers={"Authorization": basic()})
        r = c.getresponse(); self.assertEqual((r.status, r.read()), (200, b"Extracted body text"))
        self.assertTrue(r.getheader("Content-Type").startswith("text/plain"))
        for path in (f"/api/papers/{'b' * 64}/pdf", f"/api/papers/{'b' * 64}/text", f"/api/papers/{'d' * 64}/pdf",
                     "/api/papers/../../etc/hosts/pdf", f"/api/papers/{held}/tei"):
            self.assertEqual(self.req("GET", path, Authorization=basic())[0], 404, path)
        self.assertEqual(self.audit()[-1]["action"], "viewed")
    def test_kg_export_streams_the_real_workspace_to_the_machine_key_only(self):
        import importlib.util, io, tarfile
        spec = importlib.util.spec_from_file_location("kg_export", Path(__file__).parents[1] / "lightrag-cloud" / "kg_export.py")
        work = Path(tempfile.mkdtemp()); (work / "sub").mkdir()
        (work / "graph_chunk_entity_relation.graphml").write_text("<graphml/>"); (work / "sub" / "kv_store_full_docs.json").write_text('{"d": 1}')
        (work / ".hidden").write_text("x"); (work / "half.tmp").write_text("x")
        token = "t" * 40
        with unittest.mock.patch.dict(os.environ, {"WORKING_DIR": str(work), "LIGHTRAG_API_KEY": token}):
            k = importlib.util.module_from_spec(spec); spec.loader.exec_module(k)
        upstream = ThreadingHTTPServer(("127.0.0.1", 0), k.Handler); threading.Thread(target=upstream.serve_forever, daemon=True).start()
        try:
            url = "http://127.0.0.1:%d/export" % upstream.server_port
            c = http.client.HTTPConnection("127.0.0.1", upstream.server_port); c.request("GET", "/export", headers={"X-Export-Token": "wrong" * 8})
            self.assertEqual(c.getresponse().status, 404)                                   # LightRAG side refuses a wrong token
            with unittest.mock.patch.dict(os.environ, {"KG_EXPORT_UPSTREAM": url, "LIGHTRAG_API_KEY": token}):
                self.assertEqual(self.req("GET", "/api/kg-export")[0], 401)
                self.assertEqual(self.req("GET", "/api/kg-export", Authorization=basic())[0], 403)   # a person's sign-in is not enough
                c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port); c.request("GET", "/api/kg-export", headers={"X-Intake-Key": "k" * 40})
                r = c.getresponse(); raw = r.read()
            self.assertEqual(r.status, 200)
            names = sorted(tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz").getnames())
            self.assertEqual(names, ["graph_chunk_entity_relation.graphml", "sub/kv_store_full_docs.json"])
            self.assertEqual(self.audit()[-1]["event"], "kg_export"); self.assertNotIn(token, s.AUDIT.read_text())
            with unittest.mock.patch.dict(os.environ, {"KG_EXPORT_UPSTREAM": "http://127.0.0.1:9/export", "LIGHTRAG_API_KEY": token}):
                self.assertEqual(self.req("GET", "/api/kg-export", **{"X-Intake-Key": "k" * 40})[0], 502)
            with unittest.mock.patch.dict(os.environ, {"KG_EXPORT_UPSTREAM": ""}):
                self.assertEqual(self.req("GET", "/api/kg-export", **{"X-Intake-Key": "k" * 40})[0], 503)
        finally:
            upstream.shutdown()
    def test_live_lightrag_indicator(self):
        from http.server import BaseHTTPRequestHandler
        seen, busy = [], [False]
        class Fake(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def reply(self, body):
                data = json.dumps(body).encode(); self.send_response(200); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
            def do_POST(self):
                seen.append((self.path, self.headers.get("X-API-Key"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.reply({"documents": [{"updated_at": "2026-12-01T12:00:00+00:00"}],
                            "status_counts": {"PROCESSED": 70, "FAILED": 2, "PENDING": 1, "all": 73}})
            def do_GET(self):
                seen.append((self.path, self.headers.get("X-API-Key"), None))
                if self.path.startswith("/graph/label/list"):
                    return self.reply(["A", "B", "C", "D", "E"])
                self.reply({"busy": busy[0], "job_start": "2026-12-01T12:05:00"})
        fake = ThreadingHTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=fake.serve_forever, daemon=True).start()
        self.addCleanup(fake.shutdown)
        old = {k: os.environ.get(k) for k in ("LIGHTRAG_URL", "LIGHTRAG_API_KEY")}
        def restore():
            for k, v in old.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v
            s.GRAPH_LIVE.clear(); s.GRAPH_LIVE["ok"] = None
        self.addCleanup(restore)
        os.environ.update(LIGHTRAG_URL=f"http://127.0.0.1:{fake.server_port}", LIGHTRAG_API_KEY="secret-key-" + "x" * 30)
        g = s.refresh_graph_live(True)
        self.assertEqual((g["ok"], g["documents"], g["processed"], g["failed"], g["in_progress"], g.get("nodes"), g["busy"]),
                         (True, 73, 70, 2, 1, 5, False))
        self.assertNotIn("edges", g)
        self.assertEqual(g["last_document_update"], "2026-12-01T12:00:00+00:00")
        self.assertTrue(all(k == os.environ["LIGHTRAG_API_KEY"] for _, k, _ in seen))
        self.assertEqual(seen[0][2]["sort_field"], "updated_at")
        _, j, _ = self.req("GET", "/api/status", Authorization=basic())
        self.assertEqual((j["graph"]["nodes"], j["graph"]["documents"]), (5, 73))
        n = len(seen); s.refresh_graph_live(False)
        self.assertFalse(any(p.startswith("/graph/") for p, _, _ in seen[n:]))   # names not re-read; count kept
        self.assertEqual(s.GRAPH_LIVE["nodes"], 5)
        busy[0] = True; n = len(seen); g = s.refresh_graph_live(True)
        self.assertTrue(g["busy"]); self.assertFalse(any(p.startswith("/graph/") for p, _, _ in seen[n:]))   # not while LightRAG is building
        # The whole-graph download took LightRAG down on 8 Dec 2026: it must never be requested from here.
        self.assertFalse(any(p.startswith("/graphs") for p, _, _ in seen))
        self.assertNotIn('"/graphs"', Path(s.__file__).read_text())
        self.assertEqual([s.next_wait(f) for f in (0, 1, 2, 3, 5, 50)], [30, 60, 120, 240, 600, 600])
        fake.shutdown(); fake.server_close()
        g = s.refresh_graph_live(False)
        self.assertEqual((g["ok"], g["nodes"]), (False, 5)); self.assertNotIn("secret", json.dumps(g))
    def test_ledger_export_is_a_database_copy_for_the_machine_key_only(self):
        con = sqlite3.connect(s.BATCH / "papers.sqlite"); con.execute("CREATE TABLE IF NOT EXISTS papers (pdf_sha256 TEXT PRIMARY KEY, pdf_path TEXT, status TEXT)"); con.commit(); con.close()
        self.assertEqual(self.req("GET", "/api/ledger-export", Authorization=basic())[0], 403)
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port); c.request("GET", "/api/ledger-export", headers={"X-Intake-Key": "k" * 40})
        r = c.getresponse(); raw = r.read()
        self.assertEqual(r.status, 200); self.assertEqual(raw[:16], b"SQLite format 3\x00"); self.assertEqual(self.audit()[-1]["event"], "ledger_export")
    def test_parsed_export_holds_grobid_output_ledger_and_records_but_no_pdfs(self):
        import hashlib, io, tarfile
        (s.BATCH / "abc.tei.xml").write_text("<TEI/>"); (s.BATCH / "abc.body.txt").write_text("body text")
        (s.BATCH / "abc.anthropic.claims.json").write_text("{}"); (s.BATCH / "half.tmp").write_text("x")
        (s.PROV / "abc.json").write_text('{"uploader": "Tester"}'); (s.INBOX / "abc-paper.pdf").write_bytes(PDF)
        con = sqlite3.connect(s.BATCH / "papers.sqlite"); con.execute("CREATE TABLE IF NOT EXISTS papers (pdf_sha256 TEXT PRIMARY KEY, pdf_path TEXT, status TEXT)")
        con.execute("INSERT OR REPLACE INTO papers (pdf_sha256, pdf_path, status) VALUES ('abc', 'x.pdf', 'processed')"); con.commit(); con.close()
        self.assertEqual(self.req("GET", "/api/parsed-export", Authorization=basic())[0], 403)
        self.assertEqual(self.req("GET", "/api/parsed-export")[0], 401)
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port); c.request("GET", "/api/parsed-export", headers={"X-Intake-Key": "k" * 40})
        r = c.getresponse(); raw = r.read(); self.assertEqual(r.status, 200)
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
            members = {m.name: tar.extractfile(m).read() for m in tar if m.isfile()}
        names = list(members)
        self.assertEqual(names[-1], "manifest.json")
        manifest = json.loads(members["manifest.json"])
        for name in ("batch/abc.tei.xml", "batch/abc.body.txt", "batch/abc.anthropic.claims.json", "provenance/abc.json", "batch/papers.sqlite", "audit.jsonl"):
            self.assertIn(name, members)
        self.assertNotIn("batch/half.tmp", members); self.assertFalse(any(n.startswith("inbox/") or n.endswith(".pdf") for n in names))
        self.assertEqual(len([n for n in names if n == "batch/papers.sqlite"]), 1)      # the copy, never the live file as well
        self.assertEqual(members["batch/papers.sqlite"][:16], b"SQLite format 3\x00")
        listed = {f["name"]: f for f in manifest["files"]}
        self.assertEqual(set(listed), set(names) - {"manifest.json"})
        for name, f in listed.items():
            self.assertEqual((f["bytes"], f["sha256"]), (len(members[name]), hashlib.sha256(members[name]).hexdigest()))
        self.assertEqual(self.audit()[-1]["event"], "parsed_export")
if __name__ == "__main__": unittest.main()
