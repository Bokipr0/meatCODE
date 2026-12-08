# Last updated: 2026-12-08 22:25 UTC · Claude (Opus 5.5) · first version: disk_mirror.py and pdf_store.restore_inbox against a real Postgres
"""Needs a throwaway Postgres with neon_pdf_source.sql-like tables and neon_service_files.sql applied:
DISK_MIRROR_TEST_DSN (connects as the restricted writer, like the services) and DISK_MIRROR_TEST_OWNER_DSN.
Skipped when they are not set."""
import hashlib, os, sqlite3, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import disk_mirror

DSN, OWNER = os.environ.get("DISK_MIRROR_TEST_DSN"), os.environ.get("DISK_MIRROR_TEST_OWNER_DSN")


@unittest.skipUnless(DSN and OWNER, "DISK_MIRROR_TEST_DSN / DISK_MIRROR_TEST_OWNER_DSN not set")
class DiskMirrorTests(unittest.TestCase):
    def setUp(self):
        import psycopg2
        self.pg = psycopg2
        with psycopg2.connect(OWNER) as con, con.cursor() as cur:
            cur.execute("DELETE FROM knowledge_graph.service_file; DELETE FROM knowledge_graph.pdf_source")
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name) / "data"
        (self.root / "batch").mkdir(parents=True); (self.root / "inbox").mkdir(); (self.root / "provenance").mkdir()
        (self.root / "batch/a.tei.xml").write_text("<TEI/>"); (self.root / "batch/a.body.txt").write_text("body")
        (self.root / "batch/pause.json").write_text('{"paused": true}'); (self.root / "batch/c.tmp").write_text("half")
        (self.root / "provenance/a.json").write_text("{}"); (self.root / "inbox/a.pdf").write_bytes(b"%PDF-a")
        con = sqlite3.connect(self.root / "batch/papers.sqlite"); con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE papers (pdf_sha256 TEXT PRIMARY KEY, status TEXT)"); con.execute("INSERT INTO papers VALUES ('a','processed')")
        con.commit(); self.ledger = con                     # left open, as the worker keeps it
    def tearDown(self):
        self.ledger.close(); self.tmp.cleanup()
    def mirror(self, root=None, **kw):
        return disk_mirror.Mirror("kg-intake", root or self.root, lambda: self.pg.connect(DSN), exclude=("inbox",),
                                  sqlite=("batch/papers.sqlite",), **kw)
    def rows(self):
        with self.pg.connect(OWNER) as con, con.cursor() as cur:
            cur.execute("SELECT path, deleted_at IS NOT NULL FROM knowledge_graph.service_file ORDER BY path")
            return dict(cur.fetchall())

    def test_first_start_on_a_full_disk_uploads_everything_but_the_inbox_and_temporary_files(self):
        m = self.mirror(); self.assertFalse(m.ready_event.is_set())
        m.step()
        self.assertTrue(m.ready_event.is_set()); self.assertIsNone(m.state["last_error"])
        self.assertEqual(self.rows(), {"batch/a.body.txt": False, "batch/a.tei.xml": False, "batch/papers.sqlite": False,
                                       "batch/pause.json": False, "provenance/a.json": False})
        self.assertEqual(m.sync()["uploaded"], 0)                       # nothing changed: nothing sent
        (self.root / "batch/a.body.txt").write_text("body v2"); self.ledger.execute("INSERT INTO papers VALUES ('b','waiting')"); self.ledger.commit()
        self.assertEqual(m.sync()["uploaded"], 2)                       # the edited file and the ledger (through its WAL)
        (self.root / "batch/pause.json").unlink()
        self.assertEqual(m.sync()["deleted"], 1); self.assertTrue(self.rows()["batch/pause.json"])

    def test_an_empty_disk_is_rebuilt_exactly_without_deleted_files_and_the_service_step_runs_last(self):
        self.mirror().step()
        (self.root / "batch/pause.json").unlink(); self.mirror().sync()
        new = Path(self.tmp.name) / "fresh"; calls = []
        m = self.mirror(new, extra_restore=lambda con: calls.append((new / "batch/a.tei.xml").exists()) or "extra done")
        m.step()
        self.assertEqual(calls, [True]); self.assertTrue((new / disk_mirror.MARKER).is_file()); self.assertTrue(m.ready_event.is_set())
        for rel in ("batch/a.tei.xml", "batch/a.body.txt", "provenance/a.json"):
            self.assertEqual((new / rel).read_bytes(), (self.root / rel).read_bytes())
        self.assertFalse((new / "batch/pause.json").exists()); self.assertFalse((new / "inbox").exists())
        rows = sqlite3.connect(new / "batch/papers.sqlite").execute("SELECT pdf_sha256, status FROM papers").fetchall()
        self.assertEqual(rows, [("a", "processed")])
        self.assertAlmostEqual((new / "batch/a.tei.xml").stat().st_mtime, (self.root / "batch/a.tei.xml").stat().st_mtime, delta=1)
        self.assertEqual(m.state["restored"]["extra"], "extra done")

    def test_a_rebuild_never_overwrites_a_file_already_on_the_disk(self):
        self.mirror().step()
        new = Path(self.tmp.name) / "fresh"; (new / "batch").mkdir(parents=True)
        (new / "batch/a.body.txt").write_text("newer, written before the rebuild")
        m = self.mirror(new); m.restore()
        self.assertEqual((new / "batch/a.body.txt").read_text(), "newer, written before the rebuild")
        self.assertEqual(m.state["restored"]["already_on_disk"], 1)

    def test_neon_away_leaves_the_disk_unmarked_and_the_worker_waiting(self):
        new = Path(self.tmp.name) / "fresh"
        def down():
            raise OSError("no route")
        m = disk_mirror.Mirror("kg-intake", new, down); m.step()
        self.assertFalse(m.ready_event.is_set()); self.assertFalse((new / disk_mirror.MARKER).exists())
        self.assertEqual(m.state["last_error"], "OSError")
        with self.assertRaises(RuntimeError):
            m.sync()                                                    # never mistakes a half-rebuilt disk for deletions

    def test_a_damaged_copy_in_neon_stops_the_rebuild(self):
        self.mirror().step()
        with self.pg.connect(OWNER) as con, con.cursor() as cur:
            cur.execute("UPDATE knowledge_graph.service_file SET content = 'XX', size_bytes = 2 WHERE path = 'batch/a.tei.xml'")
        new = Path(self.tmp.name) / "fresh"; m = self.mirror(new); m.step()
        self.assertEqual(m.state["last_error"], "ValueError"); self.assertFalse(m.ready_event.is_set())

    def test_files_over_the_limit_are_listed_not_sent(self):
        (self.root / "batch/big.bin").write_bytes(b"x" * 300_000)
        m = self.mirror(max_file=100_000); m.step()
        self.assertEqual(m.state["too_large"], ["batch/big.bin"]); self.assertNotIn("batch/big.bin", self.rows())

    def test_unfinished_pdfs_come_back_into_the_inbox(self):
        import pdf_store
        pdfs = {"waiting": b"%PDF-w", "failed": b"%PDF-f", "in_graph": b"%PDF-g", "held_for_review": b"%PDF-h"}
        with self.pg.connect(OWNER) as con, con.cursor() as cur:
            for status, body in pdfs.items():
                cur.execute("INSERT INTO knowledge_graph.pdf_source (sha256, file_name, size_bytes, pdf, graph_status) VALUES (%s,%s,%s,%s,%s)",
                            (hashlib.sha256(body).hexdigest(), f"{status}.pdf", len(body), body, status))
        inbox = Path(self.tmp.name) / "inbox2"; (inbox).mkdir(); (inbox / "failed.pdf").write_bytes(b"%PDF-f")
        con = self.pg.connect(DSN)
        try:
            note = pdf_store.restore_inbox(con, inbox)
        finally:
            con.close()
        self.assertEqual(sorted(p.name for p in inbox.iterdir()), ["failed.pdf", "held_for_review.pdf", "waiting.pdf"])
        self.assertEqual((inbox / "waiting.pdf").read_bytes(), b"%PDF-w"); self.assertIn("2 unfinished PDF(s) put back", note)
        os.environ["KG_PDF_DATABASE_URL"] = DSN
        try:
            self.assertEqual(pdf_store.fetch_pdf(hashlib.sha256(b"%PDF-g").hexdigest()), b"%PDF-g")
            self.assertIsNone(pdf_store.fetch_pdf("0" * 64))
        finally:
            del os.environ["KG_PDF_DATABASE_URL"]


if __name__ == "__main__":
    unittest.main()
