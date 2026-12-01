# Last updated: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · nightly graph -> Neon tables: target guard, unpacking, ledger fetch, result handling
import importlib.util, io, sys, tarfile, tempfile, types, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
spec = importlib.util.spec_from_file_location("kg_neon_sync", Path(__file__).resolve().parents[1] / "pipeline" / "kg_neon_sync.py")
k = importlib.util.module_from_spec(spec); spec.loader.exec_module(k)
GOOD = "postgresql://owner:pw@ep-lucky-base-almg2v17.c-3.eu-central-1.aws.neon.tech/neondb"


def archive(folder):
    path = Path(folder) / "kg.tar.gz"
    with tarfile.open(path, "w:gz") as out:
        for name, body in {"graph_chunk_entity_relation.graphml": b"<g/>", "sub/kv_store_doc_status.json": b"{}", "../evil.txt": b"x"}.items():
            info = tarfile.TarInfo(name); info.size = len(body); out.addfile(info, io.BytesIO(body))
    return path


class KgNeonSyncTests(unittest.TestCase):
    def test_off_without_the_secret_and_refuses_any_other_database(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertIsNone(k.sync(archive(temp), {}, Path(temp)))
            for url, words in (("postgresql://u:p@ep-blue-moon-alcne3z0.c-3.eu-central-1.aws.neon.tech/neondb", "not the kg-lightrag branch"),
                               (GOOD.replace("almg2v17.", "almg2v17-pooler."), "direct address")):
                with self.assertRaisesRegex(k.SyncProblem, words) as caught:
                    k.sync(archive(temp), {"KG_NEON_DATABASE_URL": url}, Path(temp))
                self.assertNotIn("pw", str(caught.exception)); self.assertNotIn("neon.tech", str(caught.exception))

    def test_unpack_keeps_only_plain_files_and_writes_the_embedding_note(self):
        with tempfile.TemporaryDirectory() as temp:
            storage = k.unpack(archive(temp), Path(temp) / "ws")
            self.assertEqual(sorted(p.name for p in storage.iterdir()), ["graph_chunk_entity_relation.graphml", "kv_store_doc_status.json"])
            self.assertFalse((Path(temp) / "evil.txt").exists()); self.assertIn("EMBEDDING_DIM=1024", (Path(temp) / "ws" / ".env").read_text())

    def _run(self, loader_result):
        seen = {}
        def fake_run(workspace, env_file, ledger, apply=False, keep=3):
            seen.update(env=Path(env_file).read_text(), apply=apply, ledger=Path(ledger).read_bytes()[:6], guard=loader.DEV_ENDPOINT,
                        files=sorted(p.name for p in (Path(workspace) / "rag_storage").iterdir()))
            return loader_result
        loader = types.ModuleType("sync_lightrag_to_neon"); loader.run = fake_run; loader.DEV_ENDPOINT = "ep-morning-sound"; loader.connect = None
        def fake_fetch(url, key, target):
            seen.update(url=url, key=key); Path(target).write_bytes(b"SQLite format 3\x00")
        with tempfile.TemporaryDirectory() as temp, mock.patch.dict(sys.modules, {"sync_lightrag_to_neon": loader}), \
             mock.patch.object(k, "fetch_ledger", side_effect=fake_fetch):
            env = {"KG_NEON_DATABASE_URL": GOOD, "KG_EXPORT_KEY": "machine", "KG_EXPORT_URL": "https://intake.example/api/kg-export"}
            try:
                out = k.sync(archive(temp), env, Path(temp))
            except k.SyncProblem as exc:
                out = exc
            seen["env_file_left"] = (Path(temp) / "kg-neon.env").exists()
        return out, seen

    def test_loader_gets_the_workspace_the_ledger_and_the_branch_guard(self):
        out, seen = self._run({"status": "synced", "batch_id": "b1", "counts": {"entities": 5}, "skipped": {"doc-1": "no_neon_source", "doc-2": "no_neon_source"}, "pruned_batches": 0})
        self.assertEqual((out["status"], out["counts"], out["skipped"]), ("synced", {"entities": 5}, {"no_neon_source": 2}))
        self.assertTrue(seen["apply"]); self.assertEqual(seen["guard"], "ep-lucky-base-almg2v17"); self.assertIs(sys.modules.get("sync_lightrag_to_neon", None), None)
        self.assertEqual((seen["url"], seen["key"]), ("https://intake.example/api/ledger-export", "machine"))
        self.assertIn("DATABASE_URL=" + GOOD, seen["env"]); self.assertFalse(seen["env_file_left"]); self.assertNotIn("pw", str(out))

    def test_statements_are_addressed_to_the_renamed_schema_only(self):
        self.assertEqual(k.to_branch_schema("INSERT INTO lightrag_demo.entities VALUES %s"), "INSERT INTO knowledge_graph.entities VALUES %s")
        self.assertEqual(k.to_branch_schema(b"DELETE FROM lightrag_demo.chunks WHERE batch_id = ANY(%s)"), b"DELETE FROM knowledge_graph.chunks WHERE batch_id = ANY(%s)")
        self.assertEqual(k.to_branch_schema("CREATE SCHEMA IF NOT EXISTS lightrag_demo; CREATE INDEX IF NOT EXISTS lightrag_demo_embeddings_idx ON lightrag_demo.embeddings(batch_id)"),
                         "CREATE SCHEMA IF NOT EXISTS knowledge_graph; CREATE INDEX IF NOT EXISTS lightrag_demo_embeddings_idx ON knowledge_graph.embeddings(batch_id)")
        self.assertEqual(k.to_branch_schema("SELECT pg_advisory_xact_lock(hashtext('meatcode_lightrag_demo_import'))"), "SELECT pg_advisory_xact_lock(hashtext('meatcode_lightrag_demo_import'))")
        with tempfile.TemporaryDirectory() as temp:
            env = Path(temp) / "e"; env.write_text("DATABASE_URL=postgresql://u:p@ep-morning-sound-x.neon.tech/neondb\n")
            with mock.patch.dict(sys.modules, {"psycopg2": types.ModuleType("psycopg2"), "psycopg2.extensions": types.ModuleType("psycopg2.extensions")}):
                with self.assertRaisesRegex(ValueError, "not the kg-lightrag branch"):
                    k.branch_connect(env)

    def test_a_refused_or_failed_load_is_a_problem_without_secrets(self):
        out, _ = self._run({"status": "error", "error": "OperationalError"})
        self.assertIsInstance(out, k.SyncProblem); self.assertIn("OperationalError", str(out)); self.assertNotIn("pw", str(out))


if __name__ == "__main__":
    unittest.main()
