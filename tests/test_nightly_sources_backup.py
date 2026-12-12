# Last updated: 2026-12-08 22:37 UTC · Claude (Opus 5.5) · parsed-archive tests replaced by the Neon service-files dump (real pg_dump when SOURCES_BACKUP_TEST_URL is set) · prev: 2026-12-08 22:25 UTC · first version
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PIPELINE = Path(__file__).resolve().parents[1] / "pipeline"
sys.path.insert(0, str(PIPELINE))
SPEC = importlib.util.spec_from_file_location("nightly_sources_backup", PIPELINE / "nightly_sources_backup.py")
src = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = src
SPEC.loader.exec_module(src)

LIGHTRAG = "postgresql://owner:pw@ep-lucky-base-almg2v17.c-3.eu-central-1.aws.neon.tech/lightrag?sslmode=require&channel_binding=require"


class FakeCursor:
    def __init__(self, db):
        self.db, self.result, self.description = db, [], None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        if sql.startswith("SELECT sha256"):
            cols = ["sha256", "file_name", "uploader", "rights", "size_bytes", "received_at", "stored_at",
                    "graph_status", "doi", "status_detail", "status_updated_at"]
            self.description = [(c,) for c in cols]
            self.result = [tuple({"sha256": sha, "size_bytes": meta["size"], "graph_status": "waiting"}.get(c) for c in cols)
                           for sha, meta in self.db.items()]
        else:
            meta = self.db.get(params[0])
            self.result = [(meta["body"],)] if meta else []

    def fetchall(self):
        return self.result

    def fetchone(self):
        return self.result[0] if self.result else None


class FakeConnection:
    def __init__(self, bodies):
        self.db = {hashlib.sha256(b).hexdigest(): {"size": len(b), "body": b} for b in bodies}

    def cursor(self):
        return FakeCursor(self.db)


class SourcesBackupTests(unittest.TestCase):
    def test_pdf_database_is_the_neondb_database_beside_lightrag(self):
        url = src.sources_database_url({"KG_LIGHTRAG_DATABASE_URL_UNPOOLED": LIGHTRAG})
        self.assertTrue(url.split("?")[0].endswith("aws.neon.tech/neondb"))
        self.assertIn("channel_binding=require", url)
        self.assertTrue(src.sources_database_url({"KG_LIGHTRAG_DATABASE_URL_UNPOOLED": LIGHTRAG,
                                                  "KG_SOURCES_DATABASE": "other"}).split("?")[0].endswith("/other"))
        explicit = LIGHTRAG.replace("/lightrag", "/given")
        self.assertEqual(src.sources_database_url({"KG_SOURCES_DATABASE_URL_UNPOOLED": explicit,
                                                   "KG_LIGHTRAG_DATABASE_URL_UNPOOLED": LIGHTRAG}), explicit)

    def test_bad_database_settings_name_the_setting_never_the_value(self):
        with self.assertRaisesRegex(src.BackupError, "KG_LIGHTRAG_DATABASE_URL_UNPOOLED"):
            src.sources_database_url({})
        pooled = LIGHTRAG.replace("ep-lucky-base-almg2v17", "ep-lucky-base-almg2v17-pooler")
        with self.assertRaises(src.BackupError) as caught:
            src.sources_database_url({"KG_LIGHTRAG_DATABASE_URL_UNPOOLED": pooled})
        self.assertIn("KG_LIGHTRAG_DATABASE_URL_UNPOOLED", str(caught.exception)); self.assertNotIn("pw", str(caught.exception))
        with self.assertRaises(src.BackupError):
            src.sources_database_url({"KG_LIGHTRAG_DATABASE_URL_UNPOOLED": LIGHTRAG, "KG_SOURCES_DATABASE": "x/y"})

    def _run_pdfs(self, bodies, stored, note=None):
        uploads = []
        def fake_upload(path, *, bucket, key, sha256, content_type):
            data = Path(path).read_bytes()
            uploads.append((key, content_type, data))
        with tempfile.TemporaryDirectory() as temp, \
                mock.patch.object(src, "upload_verified", side_effect=fake_upload), \
                mock.patch.object(src, "read_pdf_index", return_value=(dict(stored), note)):
            result = src.backup_pdfs(FakeConnection(bodies), bucket="b", prefix="meatcode",
                                     base_key="meatcode/nightly/2026-12-08", temp_dir=Path(temp))
        return result, uploads

    def test_only_new_pdfs_are_uploaded_then_index_and_dated_list(self):
        old, new = b"%PDF-old", b"%PDF-new"
        old_sha, new_sha = hashlib.sha256(old).hexdigest(), hashlib.sha256(new).hexdigest()
        result, uploads = self._run_pdfs([old, new], {old_sha: len(old)})
        keys = [u[0] for u in uploads]
        self.assertEqual(keys, [f"meatcode/pdfs/{new_sha}.pdf", "meatcode/pdfs/index.json",
                                "meatcode/nightly/2026-12-08/pdf_index.json"])
        self.assertEqual(uploads[0][1:], ("application/pdf", new))
        self.assertEqual(json.loads(uploads[1][2])["pdfs"], {old_sha: len(old), new_sha: len(new)})
        listing = json.loads(uploads[2][2])["pdfs"]
        self.assertEqual({r["sha256"]: r["s3_key"] for r in listing},
                         {old_sha: f"meatcode/pdfs/{old_sha}.pdf", new_sha: f"meatcode/pdfs/{new_sha}.pdf"})
        self.assertNotIn(b"%PDF", uploads[2][2])                      # the dated list carries no PDF bytes
        self.assertEqual((result["pdfs"], result["uploaded_tonight"], result["already_stored"]), (2, 1, 1))

    def test_nothing_new_writes_only_the_dated_list(self):
        body = b"%PDF-same"
        _, uploads = self._run_pdfs([body], {hashlib.sha256(body).hexdigest(): len(body)})
        self.assertEqual([u[0] for u in uploads], ["meatcode/nightly/2026-12-08/pdf_index.json"])

    def test_without_an_index_everything_is_uploaded_and_said_so(self):
        result, uploads = self._run_pdfs([b"%PDF-1", b"%PDF-2"], {}, note="no readable index")
        self.assertEqual(result["uploaded_tonight"], 2); self.assertIn("note", result)
        self.assertEqual(sum(u[1] == "application/pdf" for u in uploads), 2)

    def test_a_pdf_that_does_not_match_its_hash_stops_the_upload(self):
        conn = FakeConnection([b"%PDF-1"])
        sha = next(iter(conn.db)); conn.db[sha]["body"] = b"%PDF-X"
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(src, "upload_verified") as up, \
                mock.patch.object(src, "read_pdf_index", return_value=({}, None)):
            with self.assertRaisesRegex(src.BackupError, "does not match"):
                src.backup_pdfs(conn, bucket="b", prefix="meatcode", base_key="k", temp_dir=Path(temp))
        up.assert_not_called()

    def test_empty_table_is_a_failure(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(src, "read_pdf_index", return_value=({}, None)):
            with self.assertRaisesRegex(src.BackupError, "holds no PDFs"):
                src.backup_pdfs(FakeConnection([]), bucket="b", prefix="meatcode", base_key="k", temp_dir=Path(temp))

    def test_summary_line_has_counts_only(self):
        line = src.run_summary({"pdfs": {"pdfs": 279, "bytes": 879 << 20, "uploaded_tonight": 3, "already_stored": 276},
                                "service_files": {"services": {"kg-audit": {"files": 1, "bytes": 2 << 20},
                                                               "kg-intake": {"files": 512, "bytes": 140 << 20}}}})
        self.assertIn("PDFs 279 (879 MB): 3 uploaded tonight", line); self.assertIn("kg-intake 512 (140 MB)", line)
        self.assertIn("service files FAILED", src.run_summary({"pdfs": {"error": "x"}, "service_files": {"error": "y"}}))

    def test_service_file_counts_per_service(self):
        class Cur(FakeCursor):
            def execute(self, sql, params=None):
                self.result = [("kg-audit", 1, 0, 2048), ("kg-intake", 500, 3, 9000)]
        class Con:
            def cursor(self):
                return Cur({})
        self.assertEqual(src.service_file_counts(Con()), {"kg-audit": {"files": 1, "deleted": 0, "bytes": 2048},
                                                          "kg-intake": {"files": 500, "deleted": 3, "bytes": 9000}})

    def test_dump_refuses_an_archive_without_the_table_data(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(src, "_run") as run:
            out = Path(temp) / "f.dump"
            def fake(args, env=None):
                if args[0] == "pg_dump":
                    out.write_bytes(b"x")
                return mock.Mock(stdout="; nothing\n")
            run.side_effect = fake
            with self.assertRaisesRegex(src.BackupError, "no table data"):
                src.dump_service_files(LIGHTRAG, out)
            command = " ".join(run.call_args_list[0].args[0])
            self.assertNotIn("owner:pw@", command); self.assertNotIn("neon.tech", command)   # the address never on the command line

    @unittest.skipUnless(os.environ.get("SOURCES_BACKUP_TEST_URL") and shutil.which("pg_dump"),
                         "SOURCES_BACKUP_TEST_URL (a throwaway Postgres with knowledge_graph.service_file) and pg_dump needed")
    def test_real_dump_of_the_service_files_table(self):
        with tempfile.TemporaryDirectory() as temp:
            result = src.dump_service_files(os.environ["SOURCES_BACKUP_TEST_URL"], Path(temp) / "f.dump")
        self.assertTrue(result["archive_list_verified"]); self.assertGreater(result["bytes"], 0)


if __name__ == "__main__":
    unittest.main()
