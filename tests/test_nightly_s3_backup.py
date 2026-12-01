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

    def test_workflow_runs_at_three_in_israel_all_year_with_full_history(self):
        workflow = (MODULE_PATH.parents[1] / ".github" / "workflows" / "nightly-neon-s3-backup.yml").read_text()
        self.assertIn('cron: "0 0 * * *"', workflow)             # 03:00 Israel summer time
        self.assertIn('cron: "0 1 * * *"', workflow)             # 03:00 Israel winter time
        self.assertIn("TZ=Asia/Jerusalem", workflow)
        self.assertIn("needs.gate.outputs.run == 'true'", workflow)
        self.assertIn("fetch-depth: 0", workflow)
        self.assertIn("BACKUP_CODE_DIR", workflow)


if __name__ == "__main__":
    unittest.main()
