# Last updated: 2026-12-04 UTC · Claude (Fable 5.2, graph audit session) · the drill database password survives, real credentials do not · prev: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · restore drill: TOC reading, error triage, pass/fail decision (no database needed)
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


if __name__ == "__main__":
    unittest.main()
