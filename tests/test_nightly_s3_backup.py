# Last updated: 2026-12-08 22:55 UTC · Claude (Opus 5.5) · + both backup workflows run every 4th day (gate scripts executed)
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


MODULE_PATH = Path(__file__).resolve().parents[1] / "pipeline" / "nightly_s3_backup.py"
SPEC = importlib.util.spec_from_file_location("nightly_s3_backup", MODULE_PATH)
backup = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = backup
SPEC.loader.exec_module(backup)


class NightlyS3BackupTests(unittest.TestCase):
    def test_connection_url_becomes_libpq_environment_without_leaking_url(self):
        connection, identity = backup.postgres_connection(
            "postgresql://backup%40role:s%2Fcret@ep-example.eu-central-1.aws.neon.tech/research_prod?sslmode=require"
        )
        self.assertEqual(connection["PGUSER"], "backup@role")
        self.assertEqual(connection["PGPASSWORD"], "s/cret")
        self.assertEqual(connection["PGDATABASE"], "research_prod")
        self.assertEqual(identity, ("ep-example.eu-central-1.aws.neon.tech", 5432, "research_prod"))

    def test_pooled_neon_url_is_rejected(self):
        with self.assertRaisesRegex(backup.BackupError, "direct/unpooled"):
            backup.postgres_connection(
                "postgresql://user:pass@ep-example-pooler.eu-central-1.aws.neon.tech/neondb"
            )

    def test_both_database_secrets_are_required(self):
        with self.assertRaisesRegex(backup.BackupError, "RESEARCH_DATABASE_URL_UNPOOLED"):
            backup.load_targets({
                "SCIENCE_DATABASE_URL_UNPOOLED": "postgresql://u:p@science.example/neondb"
            })

    def test_science_and_research_must_not_point_to_same_database(self):
        same = "postgresql://u:p@same.example/neondb"
        with self.assertRaisesRegex(backup.BackupError, "same database"):
            backup.load_targets({
                "SCIENCE_DATABASE_URL_UNPOOLED": same,
                "RESEARCH_DATABASE_URL_UNPOOLED": same,
            })

    def test_knowledge_graph_database_is_backed_up_only_when_its_secret_is_set(self):
        env = {"SCIENCE_DATABASE_URL_UNPOOLED": "postgresql://u:p@science.example/neondb",
               "RESEARCH_DATABASE_URL_UNPOOLED": "postgresql://u:p@research.example/research_prod"}
        self.assertEqual([t.label for t in backup.load_targets(env)], ["science", "research"])
        env["KG_LIGHTRAG_DATABASE_URL_UNPOOLED"] = "  "
        self.assertEqual(len(backup.load_targets(env)), 2)
        env["KG_LIGHTRAG_DATABASE_URL_UNPOOLED"] = "postgresql://u:p@kg.example/lightrag"
        targets = backup.load_targets(env)
        self.assertEqual([t.label for t in targets], ["science", "research", "knowledge_graph"])
        self.assertEqual(targets[2].identity[2], "lightrag")
        env["KG_LIGHTRAG_DATABASE_URL_UNPOOLED"] = env["SCIENCE_DATABASE_URL_UNPOOLED"]
        with self.assertRaisesRegex(backup.BackupError, "same database"):
            backup.load_targets(env)

    def test_knowledge_graph_database_url_never_reaches_child_processes(self):
        original = backup.os.environ.copy()
        try:
            backup.os.environ["KG_LIGHTRAG_DATABASE_URL_UNPOOLED"] = "kg-secret"
            connection, _ = backup.postgres_connection("postgresql://u:p@kg.example/lightrag")
            for child in (backup._database_process_env(connection), backup._aws_process_env(), backup._plain_process_env()):
                self.assertNotIn("KG_LIGHTRAG_DATABASE_URL_UNPOOLED", child)
        finally:
            backup.os.environ.clear()
            backup.os.environ.update(original)

    def test_retired_file_export_is_not_a_failure_when_the_graph_database_is_dumped(self):
        import urllib.error
        refuse = urllib.error.HTTPError("https://x", 409, "Conflict", None, None)
        with mock.patch.object(backup.urllib.request, "urlopen", side_effect=refuse):
            with self.assertRaises(backup.GraphInDatabase):
                backup.download_graph_archive("https://intake.example/api/kg-export", "k" * 40, Path(tempfile.mkdtemp()) / "kg.tar.gz")
        self.assertIn("in the knowledge_graph database archive", backup.run_summary({"knowledge_graph": {"in_database_backup": True}}))

    def test_child_processes_receive_only_the_credentials_they_need(self):
        original = backup.os.environ.copy()
        try:
            backup.os.environ.update({
                "SCIENCE_DATABASE_URL_UNPOOLED": "science-secret",
                "RESEARCH_DATABASE_URL_UNPOOLED": "research-secret",
                "AWS_ACCESS_KEY_ID": "aws-id",
                "AWS_SECRET_ACCESS_KEY": "aws-secret",
                "AWS_SESSION_TOKEN": "aws-token",
                "PGPASSWORD": "old-postgres-secret",
            })
            pg_env = backup._database_process_env({"PGPASSWORD": "selected-db-secret"})
            self.assertNotIn("SCIENCE_DATABASE_URL_UNPOOLED", pg_env)
            self.assertNotIn("AWS_SECRET_ACCESS_KEY", pg_env)
            self.assertEqual(pg_env["PGPASSWORD"], "selected-db-secret")

            aws_env = backup._aws_process_env()
            self.assertNotIn("SCIENCE_DATABASE_URL_UNPOOLED", aws_env)
            self.assertNotIn("PGPASSWORD", aws_env)
            self.assertEqual(aws_env["AWS_ACCESS_KEY_ID"], "aws-id")
        finally:
            backup.os.environ.clear()
            backup.os.environ.update(original)

    def test_main_uploads_both_archives_run_manifest_and_latest_pointer(self):
        uploads = []

        def fake_archive(target, output):
            output.write_bytes(target.label.encode())
            return {
                "database": target.label,
                "bytes": output.stat().st_size,
                "sha256": backup._sha256(output),
                "archive_entries": 1,
                "archive_list_verified": True,
            }

        def fake_upload(path, **kwargs):
            uploads.append((path.name, kwargs["key"]))

        env = {
            "SCIENCE_DATABASE_URL_UNPOOLED": "postgresql://u:p@science.example/neondb",
            "RESEARCH_DATABASE_URL_UNPOOLED": "postgresql://u:p@research.example/research_prod",
            "BACKUP_S3_BUCKET": "private-backups",
        }
        with mock.patch.object(backup, "verify_bucket"), \
             mock.patch.object(backup, "create_archive", side_effect=fake_archive), \
             mock.patch.object(backup, "upload_verified", side_effect=fake_upload):
            self.assertEqual(backup.main(env), 0)

        keys = [key for _, key in uploads]
        self.assertEqual(len(keys), 4)
        self.assertTrue(any(key.endswith("/science.dump") for key in keys))
        self.assertTrue(any(key.endswith("/research.dump") for key in keys))
        self.assertEqual(sum(key.endswith("/manifest.json") for key in keys), 2)
        self.assertIn("meatcode/latest/manifest.json", keys)

    # ---- code backup (2026-12-01) ----

    ENV = {
        "SCIENCE_DATABASE_URL_UNPOOLED": "postgresql://u:p@science.example/neondb",
        "RESEARCH_DATABASE_URL_UNPOOLED": "postgresql://u:p@research.example/research_prod",
        "BACKUP_S3_BUCKET": "private-backups",
    }

    @staticmethod
    def _fake_archive(target, output):
        output.write_bytes(target.label.encode())
        return {"database": target.label, "bytes": 1, "sha256": "x", "archive_entries": 1, "archive_list_verified": True}

    def _run_main(self, bundle):
        uploads, manifests = [], []

        def fake_upload(path, **kwargs):
            uploads.append(kwargs["key"])
            if path.name == "manifest.json":
                manifests.append(backup.json.loads(path.read_text()))

        with mock.patch.object(backup, "verify_bucket"), \
             mock.patch.object(backup, "create_archive", side_effect=self._fake_archive), \
             mock.patch.object(backup, "create_code_bundle", side_effect=bundle), \
             mock.patch.object(backup, "upload_verified", side_effect=fake_upload):
            try:
                outcome = backup.main({**self.ENV, "BACKUP_CODE_DIR": "/checkout"})
            except backup.BackupError as exc:
                outcome = exc
        return uploads, manifests[-1], outcome

    def test_code_bundle_is_uploaded_beside_the_databases_and_listed_in_the_manifest(self):
        def bundle(repo_dir, output):
            output.write_bytes(b"bundle")
            return {"bytes": 6, "sha256": "abc", "branches": ["dev", "main"], "tags": 0, "bundle_verified": True}

        uploads, manifest, outcome = self._run_main(bundle)
        self.assertEqual(outcome, 0)
        self.assertEqual(sum(key.endswith("/code.bundle") for key in uploads), 1)
        self.assertEqual(len(uploads), 5)
        self.assertEqual(manifest["code"]["branches"], ["dev", "main"])
        self.assertTrue(manifest["code"]["s3_key"].endswith("/code.bundle"))
        dated = [key for key in uploads if not key.startswith("meatcode/latest/")]
        self.assertTrue(dated)
        for key in dated:  # one folder per night, named by date: meatcode/nightly/YYYY-MM-DD/<file>
            self.assertRegex(key, r"^meatcode/nightly/\d{4}-\d{2}-\d{2}/[^/]+$")

    def test_a_code_failure_keeps_the_database_backup_and_fails_the_run(self):
        def bundle(repo_dir, output):
            raise backup.BackupError("no history")

        uploads, manifest, outcome = self._run_main(bundle)
        self.assertIsInstance(outcome, backup.BackupError)
        self.assertIn("code backup failed", str(outcome))
        self.assertTrue(any(key.endswith("/science.dump") for key in uploads))
        self.assertIn("meatcode/latest/manifest.json", uploads)
        self.assertEqual(manifest["code"], {"error": "no history"})

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_real_bundle_restores_every_branch_and_tag_with_a_plain_clone(self):
        def git(cwd, *args):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "init.defaultBranch=main",
                            *args], cwd=cwd, check=True, capture_output=True)

        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            origin, checkout, out = temp / "origin", temp / "checkout", temp / "out"
            origin.mkdir(); out.mkdir()
            git(origin, "init", "--quiet")
            (origin / "a.txt").write_text("one")
            git(origin, "add", "a.txt"); git(origin, "commit", "--quiet", "-m", "one"); git(origin, "tag", "v1")
            git(origin, "checkout", "--quiet", "-b", "dev")
            (origin / "a.txt").write_text("two")
            git(origin, "commit", "--quiet", "-am", "two"); git(origin, "checkout", "--quiet", "main")
            # like the CI checkout: one local branch, the others only as origin/<name>
            git(temp, "clone", "--quiet", str(origin), str(checkout))
            before = subprocess.run(["git", "for-each-ref"], cwd=checkout, capture_output=True, text=True).stdout

            result = backup.create_code_bundle(checkout, out / "code.bundle")
            self.assertEqual(result["branches"], ["dev", "main"])
            self.assertEqual(result["tags"], 1)
            self.assertTrue(result["bundle_verified"])
            after = subprocess.run(["git", "for-each-ref"], cwd=checkout, capture_output=True, text=True).stdout
            self.assertEqual(before, after)                       # the checkout itself is untouched

            git(temp, "clone", "--quiet", str(out / "code.bundle"), str(temp / "restored"))
            restored = subprocess.run(["git", "show", "origin/dev:a.txt"], cwd=temp / "restored", capture_output=True, text=True)
            self.assertEqual(restored.stdout, "two")
            self.assertEqual((temp / "restored" / "a.txt").read_text(), "one")   # default branch is checked out

    def test_shallow_checkout_is_refused(self):
        with mock.patch.object(backup, "_run", return_value=mock.Mock(stdout="true\n")):
            with self.assertRaisesRegex(backup.BackupError, "full history"):
                backup.create_code_bundle(Path("/checkout"), Path("/tmp/code.bundle"))

    def test_run_summary_names_the_cause_but_never_repeats_program_output(self):
        plain = backup.BackupError("Required environment variable BACKUP_S3_BUCKET is not set")
        self.assertEqual(backup.public_summary(plain), "Required environment variable BACKUP_S3_BUCKET is not set")
        failure = backup.subprocess.CalledProcessError(1, ["pg_dump"], stderr='connection to "ep-secret.neon.tech" failed for user "bob"')
        with mock.patch.object(backup.subprocess, "run", side_effect=failure):
            with self.assertRaises(backup.CommandError) as caught:
                backup._run(["pg_dump"])
        self.assertIn("ep-secret", str(caught.exception))                 # full text for the step log
        self.assertNotIn("ep-secret", backup.public_summary(caught.exception))
        self.assertNotIn("bob", backup.public_summary(caught.exception))
        self.assertIn("pg_dump failed", backup.public_summary(caught.exception))

    # ---- knowledge graph (2026-12-01) ----

    @staticmethod
    def _graph_archive(folder, *, cut=False, bad_json=False):
        import io, tarfile
        path = Path(folder) / "kg.tar.gz"
        graph = b"<graphml xmlns='http://graphml.graphdrawing.org/xmlns'><graph><node id='a'/><node id='b'/><edge source='a' target='b'/></graph></graphml>"
        files = {"graph_chunk_entity_relation.graphml": graph, "kv_store_doc_status.json": b'{"d1": {}, "d2": {}}',
                 "vdb_entities.json": b'{"data": [' if bad_json else b'{"data": []}'}
        with tarfile.open(path, "w:gz") as archive:
            for name, body in files.items():
                info = tarfile.TarInfo(name); info.size = len(body); archive.addfile(info, io.BytesIO(body))
        if cut:
            path.write_bytes(path.read_bytes()[:-20])
        return path

    def test_the_run_page_line_gives_counts_only(self):
        manifest = {"databases": [{"database": "science", "bytes": 4096000, "sha256": "x"}], "code": {"branches": ["dev", "main"], "bytes": 9},
                    "knowledge_graph": {"nodes": 9000, "edges": 12000, "documents": 80, "s3_key": "meatcode/nightly/2026-12-02/kg.tar.gz", "neon_copy": None,
                                        "neon_tables": {"status": "synced", "batch_id": "lightrag-sync-abc", "counts": {"documents": 78, "entities": 8990, "relations": 11950},
                                                        "documents": {"loaded": 78, "with_doi": 60, "matched_to_a_source": 24},
                                                        "skipped": {"graph_totals": {"entities": 9000, "relations": 12000}}}}}
        line = backup.run_summary(manifest)
        for words in ("science database 4000 KB", "code 2 branches", "knowledge graph 9000 nodes, 12000 edges, 80 documents", "Neon file copy: not set up",
                      "Neon tables synced: 8990 of 9000 entities, 11950 of 12000 relations, 78 papers (24 matched to a source)"):
            self.assertIn(words, line)
        self.assertNotIn("s3_key", line); self.assertNotIn("meatcode/nightly", line); self.assertNotIn("\n", line)
        self.assertIn("knowledge graph NOT included", backup.run_summary({"databases": [], "knowledge_graph": None}))
        self.assertIn("knowledge graph FAILED", backup.run_summary({"knowledge_graph": {"error": "x"}}))
        self.assertIn("Neon tables: failed", backup.run_summary({"knowledge_graph": {"nodes": 1, "edges": 1, "documents": 1, "neon_tables_error": "x"}}))

    def test_graph_archive_is_read_back_and_counted(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(backup.inspect_graph_archive(self._graph_archive(temp)),
                             {"files": 3, "nodes": 2, "edges": 1, "documents": 2})
            for broken in ({"cut": True}, {"bad_json": True}):
                with self.assertRaisesRegex(backup.BackupError, "incomplete or unreadable"):
                    backup.inspect_graph_archive(self._graph_archive(temp, **broken))

    def test_graph_is_stored_in_s3_and_copied_to_neon_without_leaking_keys(self):
        uploads, manifests, commands = [], [], []
        with tempfile.TemporaryDirectory() as temp:
            source = self._graph_archive(temp)

            def fake_download(url, key, output):
                self.assertEqual((url, key), ("https://intake.example/api/kg-export", "machine-key"))
                output.write_bytes(source.read_bytes())
                return dict(backup.inspect_graph_archive(output), bytes=output.stat().st_size, sha256="s", archive_verified=True)

            def fake_run(args, env=None):
                commands.append((args, env))
                return mock.Mock(stdout=backup.json.dumps({"ContentLength": source.stat().st_size}))

            def fake_upload(path, **kwargs):
                uploads.append(kwargs["key"])
                if path.name == "manifest.json":
                    manifests.append(backup.json.loads(path.read_text()))

            env = {**self.ENV, "KG_EXPORT_URL": "https://intake.example/api/kg-export", "KG_EXPORT_KEY": "machine-key",
                   "NEON_KG_S3_ENDPOINT": "https://storage.example", "NEON_KG_BUCKET": "lightrag-seed",
                   "NEON_KG_ACCESS_KEY_ID": "neon-id", "NEON_KG_SECRET_ACCESS_KEY": "neon-secret"}
            with mock.patch.object(backup, "verify_bucket"), mock.patch.object(backup, "create_archive", side_effect=self._fake_archive), \
                 mock.patch.object(backup, "download_graph_archive", side_effect=fake_download), \
                 mock.patch.object(backup, "_run", side_effect=fake_run), mock.patch.object(backup, "upload_verified", side_effect=fake_upload):
                self.assertEqual(backup.main(env), 0)
        graph = manifests[-1]["knowledge_graph"]
        self.assertEqual((graph["nodes"], graph["edges"], graph["documents"]), (2, 1, 2))
        self.assertTrue(graph["s3_key"].endswith("/kg.tar.gz")); self.assertIn("kg.tar.gz", " ".join(uploads))
        self.assertRegex(graph["neon_copy"], r"^lightrag-seed/nightly/weekday-[1-7]/rag_storage.tar.gz$")
        self.assertNotIn("neon-secret", backup.json.dumps(manifests[-1])); self.assertNotIn("machine-key", backup.json.dumps(manifests[-1]))
        for args, child_env in commands:                                  # secrets travel in the environment, never in arguments
            self.assertNotIn("neon-secret", " ".join(args)); self.assertEqual(child_env["AWS_SECRET_ACCESS_KEY"], "neon-secret")
            self.assertIn("https://storage.example", args)

    def test_a_graph_failure_keeps_everything_else_and_fails_the_run(self):
        uploads, manifests = [], []

        def fake_upload(path, **kwargs):
            uploads.append(kwargs["key"])
            if path.name == "manifest.json":
                manifests.append(backup.json.loads(path.read_text()))

        env = {**self.ENV, "KG_EXPORT_URL": "https://intake.example/api/kg-export", "KG_EXPORT_KEY": "k"}
        with mock.patch.object(backup, "verify_bucket"), mock.patch.object(backup, "create_archive", side_effect=self._fake_archive), \
             mock.patch.object(backup, "download_graph_archive", side_effect=backup.BackupError("The knowledge-graph export answered HTTP 502")), \
             mock.patch.object(backup, "upload_verified", side_effect=fake_upload):
            with self.assertRaisesRegex(backup.BackupError, "knowledge-graph backup"):
                backup.main(env)
        self.assertIn("meatcode/latest/manifest.json", uploads)
        self.assertEqual(manifests[-1]["knowledge_graph"], {"error": "The knowledge-graph export answered HTTP 502"})

    def test_children_never_receive_the_graph_or_neon_secrets(self):
        with mock.patch.dict(backup.os.environ, {"KG_EXPORT_KEY": "a", "NEON_KG_SECRET_ACCESS_KEY": "b", "NEON_KG_ACCESS_KEY_ID": "c"}):
            for child in (backup._database_process_env({}), backup._aws_process_env(), backup._plain_process_env()):
                for name in ("KG_EXPORT_KEY", "NEON_KG_SECRET_ACCESS_KEY", "NEON_KG_ACCESS_KEY_ID"):
                    self.assertNotIn(name, child)

    def test_workflow_runs_at_three_in_israel_all_year_with_full_history(self):
        workflow = (MODULE_PATH.parents[1] / ".github" / "workflows" / "nightly-neon-s3-backup.yml").read_text()
        self.assertIn('cron: "0 0 * * *"', workflow)             # 03:00 Israel summer time
        self.assertIn('cron: "0 1 * * *"', workflow)             # 03:00 Israel winter time
        self.assertIn("TZ=Asia/Jerusalem", workflow)
        self.assertIn("needs.gate.outputs.run == 'true'", workflow)
        self.assertIn("fetch-depth: 0", workflow)
        self.assertIn("BACKUP_CODE_DIR", workflow)

    def test_both_backup_workflows_run_every_fourth_day_and_on_the_same_days(self):
        """Runs each workflow's real gate script (2026-12-08, Lior: every 4 days instead of every night)."""
        import os, re
        folder = MODULE_PATH.parents[1] / ".github" / "workflows"

        def gate(name, event, day, cron="", offset="+0200"):
            text = (folder / name).read_text()
            script = re.search(r"run: \|\n((?:          .*\n|\n)+?)          echo \"run=", text).group(1)
            with tempfile.NamedTemporaryFile("r") as out:
                env = dict(os.environ, EVENT=event, CRON=cron, GATE_DAY=str(day), GATE_OFFSET=offset, GITHUB_OUTPUT=out.name)
                result = subprocess.run(["bash", "-c", script + 'echo "run=$run" >> "$GITHUB_OUTPUT"'], env=env,
                                        capture_output=True, text=True, check=True)
                return out.read().strip() == "run=true", result.stdout

        main, sources = "nightly-neon-s3-backup.yml", "nightly-sources-s3-backup.yml"
        backup_days = [d for d in range(20794, 20814) if gate(sources, "schedule", d)[0]]
        self.assertEqual(backup_days, [d for d in range(20794, 20814) if d % 4 == 0])
        self.assertEqual(backup_days[0], 20796)                                   # 2026-12-09 UTC
        for day in range(20794, 20814):
            self.assertEqual(gate(main, "schedule", day, "0 1 * * *", "+0200")[0], day % 4 == 0)   # winter entry
            self.assertFalse(gate(main, "schedule", day, "0 0 * * *", "+0200")[0])                # summer entry in winter
            self.assertEqual(gate(main, "schedule", day, "0 0 * * *", "+0300")[0], day % 4 == 0)   # summer
            self.assertTrue(gate(main, "workflow_dispatch", day)[0])              # a manual start always runs
            self.assertTrue(gate(sources, "workflow_dispatch", day)[0])
        for name in (main, sources):
            self.assertIn("needs.gate.outputs.run == 'true'", (folder / name).read_text())


if __name__ == "__main__":
    unittest.main()
