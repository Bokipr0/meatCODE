# Last updated: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · nightly graph -> Neon tables: target guard, unpacking, ledger fetch, result handling; every finished paper is loaded; tables follow the graph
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

    def _run(self, loader_result, extra_env=None, problem=None):
        seen = {}
        def fake_run(workspace, env_file, ledger, apply=False, keep=3):
            seen.update(env=Path(env_file).read_text(), apply=apply, keep=keep, ledger=Path(ledger).read_bytes()[:6], guard=loader.DEV_ENDPOINT,
                        files=sorted(p.name for p in (Path(workspace) / "rag_storage").iterdir()),
                        every_paper=loader.document_dois is k.all_documents and loader.resolve_sources is k.resolve_all,
                        mirror_write=getattr(loader.write, "full_load", False), any_shrink=k.ALLOW_ANY_SHRINK[0])
            if problem:
                k.LAST_PROBLEM.append(problem)        # what the write step records when it refuses
            return loader_result
        loader = types.ModuleType("sync_lightrag_to_neon"); loader.run = fake_run; loader.DEV_ENDPOINT = "ep-morning-sound"; loader.connect = None
        loader.write = lambda cur, payload, keep, allow_shrink: ("synced", []); loader.base = types.SimpleNamespace(migration_body=lambda: "")
        def fake_fetch(url, key, target):
            seen.update(url=url, key=key); Path(target).write_bytes(b"SQLite format 3\x00")
        with tempfile.TemporaryDirectory() as temp, mock.patch.dict(sys.modules, {"sync_lightrag_to_neon": loader}), \
             mock.patch.object(k, "fetch_ledger", side_effect=fake_fetch):
            env = {"KG_NEON_DATABASE_URL": GOOD, "KG_EXPORT_KEY": "machine", "KG_EXPORT_URL": "https://intake.example/api/kg-export", **(extra_env or {})}
            try:
                out = k.sync(archive(temp), env, Path(temp))
            except k.SyncProblem as exc:
                out = exc
            seen["env_file_left"] = (Path(temp) / "kg-neon.env").exists()
        return out, seen

    def test_loader_gets_the_workspace_the_ledger_and_the_branch_guard(self):
        skipped = {"documents": {"not_finished_in_lightrag": 2}, "items": {}, "graph_totals": {"entities": 5, "relations": 4}}
        out, seen = self._run({"status": "synced", "batch_id": "b1", "counts": {"entities": 5}, "skipped": skipped, "pruned_batches": ["old"]})
        self.assertEqual((out["status"], out["counts"], out["skipped"], out["pruned_batches"]), ("synced", {"entities": 5}, skipped, ["old"]))
        self.assertTrue(seen["apply"]); self.assertEqual(seen["guard"], "ep-lucky-base-almg2v17"); self.assertIs(sys.modules.get("sync_lightrag_to_neon", None), None)
        self.assertEqual((seen["url"], seen["key"]), ("https://intake.example/api/ledger-export", "machine"))
        self.assertIn("DATABASE_URL=" + GOOD, seen["env"]); self.assertFalse(seen["env_file_left"]); self.assertNotIn("pw", str(out))
        # the whole graph, one snapshot, tables that follow the graph; a large drop only on request
        self.assertEqual((seen["keep"], seen["every_paper"], seen["mirror_write"], seen["any_shrink"]), (1, True, True, False))
        self.assertTrue(self._run({"status": "unchanged"}, {"KG_NEON_ALLOW_SHRINK": "1"})[1]["any_shrink"])

    def test_every_finished_paper_is_loaded_with_or_without_a_source(self):
        import json, sqlite3
        with tempfile.TemporaryDirectory() as temp:
            storage = Path(temp) / "rag_storage"; storage.mkdir()
            (storage / "kv_store_doc_status.json").write_text(json.dumps({
                "doc-cloud": {"status": "processed", "file_path": "doi-aaa.txt"}, "doc-early": {"status": "processed", "file_path": "/x/275.tei.xml"},
                "doc-plain": {"status": "processed", "file_path": "kfo-profile-1.txt"}, "doc-twice": {"status": "processed", "file_path": "doi-bbb.txt"},
                "doc-busy": {"status": "processing", "file_path": "doi-ccc.txt"}, "doc-bad": {"status": "failed", "file_path": "doi-ddd.txt"}}))
            ledger = Path(temp) / "papers.sqlite"
            con = sqlite3.connect(ledger); con.execute("CREATE TABLE papers(source_id, paper_doi, status)")
            con.executemany("INSERT INTO papers VALUES(?,?,?)", [("doi-aaa.txt", "https://doi.org/10.1/AAA", "processed"), ("doi-bbb.txt", "10.1/bbb", "processed"),
                                                                 ("doi-ccc.txt", "10.1/ccc", "submitted")]); con.commit(); con.close()
            docs, skipped = k.all_documents(Path(temp), ledger)
            self.assertEqual(docs, {"doc-cloud": {"doi": "10.1/aaa", "via": "worker_ledger"}, "doc-early": {"doi": "10.1111/1541-4337.70318", "via": "earlier_record"},
                                    "doc-plain": {"doi": None, "via": "doi_unknown"}, "doc-twice": {"doi": "10.1/bbb", "via": "worker_ledger"}})
            self.assertEqual(skipped, {"doc-busy": "not_finished_in_lightrag", "doc-bad": "not_finished_in_lightrag"})   # a paper in flight no longer stops the load
            self.assertEqual(k.all_documents(Path(temp), Path(temp) / "missing.sqlite")[0]["doc-cloud"], {"doi": None, "via": "doi_unknown"})

            class Cursor:
                rows = {"10.1/aaa": [(7,)], "10.1/bbb": [(8,), (9,)]}
                def execute(self, query, values=None): self.asked = values[0]
                def fetchall(self): return self.rows.get(self.asked, [])
            mapped, left_out = k.resolve_all(Cursor(), docs)
            self.assertEqual(left_out, {}); self.assertEqual(len(mapped), 4)
            self.assertEqual({key: m["source_id"] for key, m in mapped.items()}, {"doc-cloud": 7, "doc-early": None, "doc-plain": None, "doc-twice": None})
            self.assertEqual(k.LAST_DOCUMENTS, {"loaded": 4, "with_doi": 3, "matched_to_a_source": 1})

    def test_the_write_step_follows_the_graph_but_refuses_a_collapse(self):
        calls = []
        class Cursor:
            def __init__(self, entities_before): self.statements, self.before = [], entities_before
            def execute(self, query, values=None): self.statements.append(query)
            def fetchone(self): return None if self.before is None else ({"expected_counts": {"entities": self.before}},)
        def original(cur, payload, keep, allow_shrink):
            calls.append((keep, allow_shrink)); return "synced", []
        write = k.full_load_write(original, lambda: "CREATE SCHEMA IF NOT EXISTS lightrag_demo;")
        payload = lambda n: {"manifest": {"expected_counts": {"entities": n}}}
        k.LAST_PROBLEM.clear(); k.ALLOW_ANY_SHRINK[0] = False
        first = Cursor(None); self.assertEqual(write(first, payload(10), 1, False), ("synced", []))
        self.assertIn("DROP NOT NULL", first.statements[1]); self.assertIn("lightrag_demo.documents", first.statements[1])   # papers without a source row fit
        self.assertEqual(write(Cursor(100), payload(90), 1, False), ("synced", []))            # an entity merged, a paper removed: fine
        self.assertEqual(calls, [(1, True), (1, True)])
        with self.assertRaises(ValueError):
            write(Cursor(100), payload(40), 1, False)                                          # most of the graph gone: refused
        self.assertEqual(len(calls), 2); self.assertIn("40 loadable entities and the tables hold 100", k.LAST_PROBLEM[0])
        k.ALLOW_ANY_SHRINK[0] = True
        self.assertEqual(write(Cursor(100), payload(40), 1, False), ("synced", [])); k.ALLOW_ANY_SHRINK[0] = False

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
        out, _ = self._run({"status": "error", "error": "ValueError"}, problem="this export has 40 loadable entities and the tables hold 100")
        k.LAST_PROBLEM.clear()                                                                # the reason recorded by the write step is the one shown
        self.assertIn("left as they were: this export has 40", str(out)); self.assertNotIn("pw", str(out))


if __name__ == "__main__":
    unittest.main()
