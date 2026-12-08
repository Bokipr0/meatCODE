# Last updated: 2026-12-08 22:25 UTC · Claude (Opus 5.5) · first version: tests for pipeline/nightly_sources_backup.py
import hashlib
import importlib.util
import io
import json
import sqlite3
import sys
import tarfile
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


def ledger_bytes(rows=(("a", "processed"), ("b", "failed"))) -> bytes:
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "p.sqlite"
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE papers (pdf_sha256 TEXT PRIMARY KEY, status TEXT)")
        con.executemany("INSERT INTO papers VALUES (?, ?)", rows)
        con.commit(); con.close()
        return path.read_bytes()


def archive(path: Path, files: dict, *, manifest_files=None, with_manifest=True, cut=False) -> None:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name); info.size = len(data); tar.addfile(info, io.BytesIO(data))
        if with_manifest:
            listed = manifest_files if manifest_files is not None else [
                {"name": n, "bytes": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in files.items()]
            body = json.dumps({"format_version": 1, "files": listed, "skipped": []}).encode()
            info = tarfile.TarInfo("manifest.json"); info.size = len(body); tar.addfile(info, io.BytesIO(body))
    data = buffer.getvalue()
    path.write_bytes(data[: len(data) // 2] if cut else data)


GOOD = {"batch/x.tei.xml": b"<TEI/>", "batch/x.body.txt": b"text", "batch/x.anthropic.claims.json": b"{}",
        "provenance/x.json": b"{}", "audit.jsonl": b"{}\n", "batch/papers.sqlite": ledger_bytes()}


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

    def test_parsed_export_sits_beside_the_graph_export(self):
        self.assertEqual(src.parsed_export_url({"KG_EXPORT_URL": "https://intake.example/api/kg-export"}),
                         "https://intake.example/api/parsed-export")
        self.assertEqual(src.parsed_export_url({"KG_EXPORT_URL": "https://a/api/kg-export",
                                                "KG_PARSED_EXPORT_URL": "https://b/x"}), "https://b/x")
        for env in ({"KG_EXPORT_URL": "http://a/api/kg-export"}, {"KG_EXPORT_URL": "https://a/other"}, {}):
            with self.assertRaises(src.BackupError):
                src.parsed_export_url(env)

    def test_good_archive_is_counted(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "a.tgz"; archive(path, GOOD)
            result = src.inspect_parsed_archive(path, Path(temp))
        self.assertEqual((result["files"], result["tei_xml"], result["body_text"], result["claim_files"],
                          result["upload_records"], result["ledger_papers"]), (6, 1, 1, 1, 1, 2))
        self.assertEqual(result["ledger_by_status"], {"processed": 1, "failed": 1})

    def test_cut_off_missing_manifest_changed_file_or_no_ledger_is_refused(self):
        cases = {
            "incomplete": dict(cut=True),
            "no manifest": dict(with_manifest=False),
        }
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "a.tgz"
            for words, kwargs in cases.items():
                archive(path, GOOD, **kwargs)
                with self.assertRaisesRegex(src.BackupError, words):
                    src.inspect_parsed_archive(path, Path(temp))
            listed = [{"name": n, "bytes": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in GOOD.items()]
            listed[0]["sha256"] = "0" * 64
            archive(path, GOOD, manifest_files=listed)
            with self.assertRaisesRegex(src.BackupError, "1 changed"):
                src.inspect_parsed_archive(path, Path(temp))
            archive(path, GOOD, manifest_files=listed[1:])
            with self.assertRaisesRegex(src.BackupError, "1 unlisted"):
                src.inspect_parsed_archive(path, Path(temp))
            no_ledger = {k: v for k, v in GOOD.items() if k != "batch/papers.sqlite"}
            archive(path, no_ledger)
            with self.assertRaisesRegex(src.BackupError, "no ledger"):
                src.inspect_parsed_archive(path, Path(temp))
            archive(path, {**GOOD, "batch/papers.sqlite": b"not a database"})
            with self.assertRaisesRegex(src.BackupError, "does not open"):
                src.inspect_parsed_archive(path, Path(temp))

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
                                "parsed_papers": {"files": 500, "tei_xml": 120, "body_text": 120, "claim_files": 100,
                                                  "ledger_papers": 119}})
        self.assertIn("PDFs 279 (879 MB): 3 uploaded tonight", line); self.assertIn("ledger 119 papers", line)
        self.assertIn("FAILED", src.run_summary({"pdfs": {"error": "x"}, "parsed_papers": {"error": "y"}}))


if __name__ == "__main__":
    unittest.main()
