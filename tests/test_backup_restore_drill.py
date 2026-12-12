# Last updated: 2026-12-10 UTC · Claude (Opus 5.5) · PDFs and services' files drill · prev: 2026-12-04 UTC · Claude (Fable 5.2, graph audit session) · the drill database password survives, real credentials do not · prev: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · restore drill: TOC reading, error triage, pass/fail decision (no database needed)
import importlib.util, sys, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
spec = importlib.util.spec_from_file_location("backup_restore_drill", Path(__file__).resolve().parents[1] / "pipeline" / "backup_restore_drill.py")
drill = importlib.util.module_from_spec(spec); spec.loader.exec_module(drill)
TOC = """;
; Archive created at 2026-12-01
2; 3079 16388 EXTENSION - pg_session_jwt 
4500; 0 0 COMMENT - EXTENSION pg_session_jwt 
8; 2615 16400 SCHEMA - moldedup neondb_owner
215; 1259 16527 TABLE public sources neondb_owner
216; 1259 16530 TABLE moldedup synonyms neondb_owner
3712; 0 16527 TABLE DATA public sources neondb_owner
3713; 0 16530 TABLE DATA moldedup synonyms neondb_owner
3900; 2606 17000 FK CONSTRAINT public sources sources_fk neondb_owner
"""


class DrillTests(unittest.TestCase):

    def test_drill_database_password_is_kept_and_real_credentials_are_not(self):
        source = {"PGPASSWORD": "drill-only-local", "PGHOST": "localhost"}
        with mock.patch.dict("os.environ", {"PGPASSWORD": "drill-only-local", "AWS_SECRET_ACCESS_KEY": "x",
                                            "SCIENCE_DATABASE_URL_UNPOOLED": "postgresql://real"}):
            env = drill.drill_pg_env()
        self.assertEqual(env.get("PGPASSWORD"), "drill-only-local")
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", env)
        self.assertNotIn("SCIENCE_DATABASE_URL_UNPOOLED", env)
        self.assertEqual(drill.drill_pg_env(source).get("PGPASSWORD"), "drill-only-local")

    def test_toc_lists_tables_and_drops_only_the_neon_extension(self):
        tables, with_data, keep = drill.toc_tables(TOC)
        self.assertEqual(tables, {"public.sources", "moldedup.synonyms"}); self.assertEqual(with_data, tables)
        self.assertFalse(any("pg_session_jwt" in line for line in keep)); self.assertTrue(any("FK CONSTRAINT" in line for line in keep))

    def test_only_table_and_data_errors_are_critical(self):
        stderr = ("pg_restore: from TOC entry 4100; 3256 17100 POLICY public sources p1 neondb_owner\n"
                  "pg_restore: error: could not execute query: ERROR:  role \"authenticated\" does not exist\n"
                  "pg_restore: from TOC entry 3712; 0 16527 TABLE DATA public sources neondb_owner\n"
                  "pg_restore: error: COPY failed\n")
        kinds, critical = drill.classify_errors(stderr)
        self.assertEqual(kinds, {"POLICY": 1, "TABLE DATA": 1}); self.assertEqual(critical, ["TABLE DATA public.sources"])

    def _database(self, restored_tables, stderr=""):
        def fake_run(args, env=None, check=True):
            out = ""
            if "--section=pre-data" in args: Path(args[args.index("--file") + 1]).write_text("CREATE TABLE x ();\n")
            if args[:2] == ["pg_restore", "--list"]: out = TOC
            elif args[0] == "psql" and "pg_tables" in args[-1]: out = "\n".join(restored_tables)
            elif args[0] == "psql": out = "7\n"
            return mock.Mock(stdout=out, stderr=stderr if args[0] == "pg_restore" and "--dbname" in args else "", returncode=0)
        import tempfile
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(drill, "run", side_effect=fake_run), mock.patch.object(drill, "fetch"):
            return drill.drill_database({"database": "science", "s3_key": "k", "sha256": "s"}, "bucket", Path(temp))

    def test_database_passes_when_every_table_is_back_and_reports_rows(self):
        result = self._database(["public.sources", "moldedup.synonyms"],
                                "pg_restore: from TOC entry 9; 3256 1 POLICY public sources p neondb_owner\npg_restore: error: x\n")
        self.assertEqual(result["problems"], []); self.assertEqual((result["tables_restored"], result["rows_restored"]), (2, 14))
        self.assertEqual(result["skipped_neon_only_errors"], {"POLICY": 1})

    def test_database_fails_when_a_table_is_missing(self):
        self.assertEqual(self._database(["public.sources"])["problems"], ["missing table moldedup.synonyms"])


    def test_neon_column_option_is_removed_and_nothing_else(self):
        sql = ("CREATE TABLE public.lightrag_graph_nodes (\n    id text NOT NULL\n);\n"
               "ALTER TABLE ONLY public.lightrag_graph_nodes ALTER COLUMN id SET (pg_attver=5486085016);\n"
               "ALTER TABLE ONLY public.t ALTER COLUMN c SET (n_distinct=5, pg_attver=7);\n"
               "ALTER TABLE ONLY public.t ALTER COLUMN c SET STATISTICS 100;\n")
        cleaned = drill.NEON_ATTVER_OPTION.sub("", drill.NEON_ATTVER.sub("", sql))
        self.assertNotIn("pg_attver", cleaned)
        self.assertIn("CREATE TABLE public.lightrag_graph_nodes", cleaned)
        self.assertIn("SET (n_distinct=5);", cleaned)
        self.assertIn("SET STATISTICS 100;", cleaned)

    # ── PDFs and the services' files (the PDFs-and-parsed-papers backup) ─────────────
    def _pdfs(self, bodies, listed=None):
        import hashlib, json, tempfile
        rows = [{"sha256": hashlib.sha256(b).hexdigest(), "size_bytes": len(b), "s3_key": f"meatcode/pdfs/{i}.pdf",
                 "graph_status": "in_graph"} for i, b in enumerate(bodies)]
        store = {r["s3_key"]: b for r, b in zip(rows, bodies)}
        if listed is not None:
            store = {r["s3_key"]: listed.get(i, store[r["s3_key"]]) for i, r in enumerate(rows)}
        def fake_run(args, env=None, check=True):
            src, dst = args[3], Path(args[4])
            if src.endswith("pdf_index.json"):
                dst.write_text(json.dumps({"pdfs": rows}))
            else:
                dst.write_bytes(store[src.split("/", 3)[3]])
            return mock.Mock(stdout="", stderr="", returncode=0)
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(drill, "run", side_effect=fake_run):
            return drill.drill_pdfs({"list_key": "meatcode/nightly/2026-12-09/pdf_index.json", "pdfs": len(rows)}, "b", Path(temp))

    def test_every_listed_pdf_is_downloaded_and_checked(self):
        result = self._pdfs([b"%PDF-1.7 one", b"%PDF-1.4 two"])
        self.assertEqual((result["pdfs_listed"], result["pdfs_checked"], result["problems"]), (2, 2, []))
        self.assertEqual(result["by_status"], {"in_graph": 2})

    def test_a_changed_or_non_pdf_file_is_a_problem(self):
        result = self._pdfs([b"%PDF-1.7 one", b"%PDF-1.4 two"], listed={1: b"%PDF-1.4 tw0"})
        self.assertEqual(result["pdfs_checked"], 1)
        self.assertEqual(len(result["problems"]), 1)
        self.assertIn("does not match", result["problems"][0])

    def _files(self, psql_rows, expected, stderr=""):
        import tempfile
        def fake_run(args, env=None, check=True):
            if "--section=pre-data" in args: Path(args[args.index("--file") + 1]).write_text("CREATE TABLE x ();\n")
            out = psql_rows if args[0] == "psql" and "GROUP BY service" in args[-1] else ""
            return mock.Mock(stdout=out, stderr=stderr if args[0] == "pg_restore" else "", returncode=0)
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(drill, "run", side_effect=fake_run), \
                mock.patch.object(drill, "fetch"):
            return drill.drill_service_files({"s3_key": "k", "sha256": "s", "services": expected}, "b", Path(temp))

    def test_service_files_pass_when_counts_match_and_every_hash_holds(self):
        expected = {"kg-intake": {"files": 1558, "deleted": 0, "bytes": 65785586}}
        result = self._files("kg-intake|1558|0|65785586|0\n", expected)
        self.assertEqual((result["services"], result["problems"]), (expected, []))

    def test_service_files_fail_on_a_bad_hash_or_a_missing_file(self):
        expected = {"kg-intake": {"files": 1558, "deleted": 0, "bytes": 65785586}}
        bad_hash = self._files("kg-intake|1558|0|65785586|2\n", expected)["problems"]
        self.assertEqual(bad_hash, ["kg-intake: 2 files whose content does not match their sha256"])
        missing = self._files("kg-intake|1557|0|65785000|0\n", expected)["problems"]
        self.assertTrue(missing and "differ" in missing[0])


if __name__ == "__main__":
    unittest.main()
