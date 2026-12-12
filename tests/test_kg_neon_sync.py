# Last updated: 2026-12-12 UTC · Claude (Fable 5.2) · the stand-in-loader check no longer fails in a full test run (it compared with None; another test file imports the real loader first). Prior: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · nightly graph -> Neon tables: target guard, unpacking, ledger fetch, result handling; every finished paper is loaded; tables follow the graph; in-place update; hourly check
import contextlib, importlib.util, io, json, sys, tarfile, tempfile, types, unittest, urllib.error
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
        seen["loader_before"] = sys.modules.get("sync_lightrag_to_neon")   # the real one, when another test file imported it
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
        self.assertTrue(seen["apply"]); self.assertEqual(seen["guard"], "ep-lucky-base-almg2v17")
        # The stand-in loader must not stay behind. Alone, nothing was loaded before; in a full run test_sync_lightrag.py
        # has already imported the real module, and it must be that one again (this line used to demand None and so
        # failed only in the full run).
        self.assertIs(sys.modules.get("sync_lightrag_to_neon"), seen["loader_before"])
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
        calls, updates = [], []
        class Cursor:
            def __init__(self, snapshots, tables=7, not_null=0):
                self.statements, self.snapshots, self.tables, self.not_null, self.one = [], snapshots, tables, not_null, None
            def execute(self, query, values=None):
                self.statements.append(query)
                if "column_name='batch_id'" in query: self.one = (self.tables,)
                elif "is_nullable='NO'" in query: self.one = (self.not_null,)
            def fetchone(self): return self.one
            def fetchall(self): return self.snapshots
        def original(cur, payload, keep, allow_shrink):
            calls.append((keep, allow_shrink)); return "synced", ["old"]
        write = k.mirror_write(original, lambda: "CREATE SCHEMA IF NOT EXISTS lightrag_demo;")
        payload = lambda n, batch="new": {"batch": batch, "manifest": {"expected_counts": {"entities": n}}}
        snap = lambda n, label="live", content=None: [(label, {"expected_counts": {"entities": n}, "content_id": content})]
        k.LAST_PROBLEM.clear(); k.LAST_CHANGES.clear(); k.ALLOW_ANY_SHRINK[0] = False
        with mock.patch.object(k, "live_update", side_effect=lambda cur, p, label: updates.append(label) or {"written": 3, "removed": 1}):
            empty = Cursor([], tables=5, not_null=2)                                           # empty or damaged tables: rebuilt, then the loader's full write
            self.assertEqual(write(empty, payload(10), 1, False), ("synced", ["old"])); self.assertEqual(calls, [(1, True)])
            self.assertTrue(any("CREATE SCHEMA" in q for q in empty.statements))
            self.assertTrue(any("DROP NOT NULL" in q and "lightrag_demo.documents" in q for q in empty.statements))   # papers without a source row fit
            one = Cursor(snap(100))                                                            # one snapshot: updated in place, even when a little smaller
            self.assertEqual(write(one, payload(90), 1, False), ("synced", [])); self.assertEqual((updates, len(calls)), (["live"], 1))
            self.assertFalse(any("CREATE SCHEMA" in q or "ALTER TABLE" in q for q in one.statements))                 # nothing missing: no table changes
            self.assertTrue(any("pg_advisory_xact_lock" in q for q in one.statements)); self.assertEqual(k.LAST_CHANGES, {"written": 3, "removed": 1})
            self.assertEqual(write(Cursor(snap(100, content="new")), payload(100), 1, False), ("unchanged", []))      # same content: nothing written
            self.assertEqual(write(Cursor(snap(100, label="new")), payload(100), 1, False), ("unchanged", []))
            write(Cursor(snap(100) + snap(50, "older")), payload(100), 1, False)               # several snapshots: full write, newest kept
            self.assertEqual((updates, calls), (["live"], [(1, True), (1, True)]))
            with self.assertRaises(ValueError):
                write(Cursor(snap(100)), payload(40), 1, False)                                # most of the graph gone: refused
            self.assertEqual(updates, ["live"]); self.assertIn("40 loadable entities and the tables hold 100", k.LAST_PROBLEM[0])
            k.ALLOW_ANY_SHRINK[0] = True
            self.assertEqual(write(Cursor(snap(100)), payload(40), 1, False), ("synced", [])); k.ALLOW_ANY_SHRINK[0] = False
        k.LAST_PROBLEM.clear(); k.LAST_CHANGES.clear()

    def test_only_rows_that_differ_are_written(self):
        self.assertEqual(k.diff_rows({"a": (1, "x"), "b": (2, None), "c": (3, "z")}, {"a": (1, "x"), "b": (2, "y"), "d": (None, None)}), (["b", "d"], ["c"]))
        self.assertEqual(k.diff_rows({}, {"n": None}), (["n"], [])); self.assertEqual(k.diff_rows({"n": None}, {"n": None}), ([], []))

    # ---- hourly, on its own ----

    def test_the_hourly_check_reads_the_graph_size_from_the_intake(self):
        URL, seen = "https://intake.example/api/kg-export", {}
        class Reply:
            def __init__(self, body): self.body = body
            def read(self, n=-1): return self.body
            def __enter__(self): return self
            def __exit__(self, *a): return False
        def answers(graph):
            def urlopen(request, timeout=0):
                seen.update(url=request.full_url, key=request.get_header("X-intake-key")); return Reply(json.dumps({"graph": graph, "recent": []}).encode())
            return mock.patch.object(k.urllib.request, "urlopen", urlopen)
        def fails(error):
            return mock.patch.object(k.urllib.request, "urlopen", mock.Mock(side_effect=error))
        with answers({"ok": True, "processed": 82, "documents": 83, "nodes": 14525, "edges": 24341}):
            self.assertEqual(k.graph_state(URL, "machine"), {"papers": 82, "entities": 14525, "relations": 24341})
        self.assertEqual(seen, {"url": "https://intake.example/api/status", "key": "machine"})
        with answers({"ok": True, "processed": 82, "nodes": 1000, "edges": 900, "truncated": True}):
            self.assertEqual(k.graph_state(URL, "machine"), {"papers": 82, "entities": None, "relations": None})     # a capped count is not trusted
        with answers({"ok": False, "error": "URLError", "processed": 82, "nodes": 5}):
            self.assertIsNone(k.graph_state(URL, "machine"))                                                       # LightRAG restarting
        with fails(urllib.error.HTTPError(URL, 502, "bad gateway", {}, None)):
            self.assertIsNone(k.graph_state(URL, "machine"))
        with fails(urllib.error.URLError("no route")):
            self.assertIsNone(k.graph_state(URL, "machine"))
        with fails(urllib.error.HTTPError(URL, 403, "forbidden", {}, None)), self.assertRaisesRegex(k.SyncProblem, "refused the machine key"):
            k.graph_state(URL, "machine")
        with self.assertRaisesRegex(k.SyncProblem, "https address"):
            k.graph_state("http://intake.example/api/kg-export", "machine")
        stored = {"papers": 82, "entities": 14525, "relations": 24341}
        self.assertTrue(k.same_state({"papers": 82, "entities": 14525, "relations": 24341}, stored))
        self.assertFalse(k.same_state({"papers": 83, "entities": 14525, "relations": 24341}, stored))              # a paper was added
        self.assertFalse(k.same_state({"papers": 82, "entities": 14400, "relations": 24341}, stored))              # entities were merged or removed
        self.assertTrue(k.same_state({"papers": 82, "entities": None, "relations": None}, stored))

    def _main(self, live, stored, result=None, download_fails=False, **env_extra):
        calls = []
        backup = types.ModuleType("nightly_s3_backup")
        class BackupError(RuntimeError): pass
        backup.BackupError, backup.public_summary = BackupError, (lambda exc: "The knowledge-graph export answered HTTP 502")
        def download(url, key, output):
            calls.append("download")
            if download_fails:
                raise BackupError("secret-host.example said no")
            Path(output).write_bytes(b"x"); return {}
        backup.download_graph_archive = download
        def fake_sync(archive, env, temp):
            calls.append("sync"); return result
        env = {"GITHUB_ACTIONS": "true", "KG_NEON_DATABASE_URL": GOOD, "KG_EXPORT_KEY": "machine", "KG_EXPORT_URL": "https://intake.example/api/kg-export", **env_extra}
        out = io.StringIO()
        with mock.patch.dict(sys.modules, {"nightly_s3_backup": backup}), mock.patch.object(k, "graph_state", return_value=live), \
             mock.patch.object(k, "stored_state", return_value=stored), mock.patch.object(k, "sync", side_effect=fake_sync), contextlib.redirect_stdout(out):
            code = k.main(env)
        text = out.getvalue()
        self.assertNotIn("pw", text); self.assertNotIn("neon.tech", text); self.assertNotIn("secret-host", text)
        return code, text, calls

    def test_the_hourly_run_downloads_and_writes_only_when_the_graph_changed(self):
        same = {"papers": 82, "entities": 14525, "relations": 24341}
        code, text, calls = self._main(dict(same), dict(same))
        self.assertEqual((code, calls), (0, [])); self.assertIn("::notice title=No change::Neon already holds the graph: 82 papers, 14525 entities, 24341 relations.", text)
        result = {"status": "synced", "counts": {"documents": 83, "entities": 14700, "relations": 24650}, "skipped": {"graph_totals": {"entities": 14700, "relations": 24650}},
                  "changes": {"written": 412, "removed": 0}}
        code, text, calls = self._main({"papers": 83, "entities": 14700, "relations": 24650}, dict(same), result)            # a paper was added
        self.assertEqual((code, calls), (0, ["download", "sync"]))
        self.assertIn("::notice title=Neon tables updated::83 papers, 14700 of 14700 entities, 24650 of 24650 relations; 412 rows added or changed, 0 removed", text)
        self.assertEqual(self._main(dict(same), None, dict(result, status="unchanged"))[2], ["download", "sync"])        # tables unreadable or empty: try a sync
        self.assertEqual(self._main(dict(same), dict(same), result, KG_NEON_FORCE="1")[2], ["download", "sync"])
        code, text, calls = self._main(None, dict(same))                                                                    # LightRAG restarting: wait for the next run
        self.assertEqual((code, calls), (0, [])); self.assertIn("::warning title=Graph not readable just now::", text)
        code, text, calls = self._main({"papers": 83, "entities": 1, "relations": 1}, dict(same), download_fails=True)
        self.assertEqual((code, calls), (1, ["download"])); self.assertIn("::error title=Graph to Neon failed::The knowledge-graph export answered HTTP 502", text)
        code, text, calls = self._main(dict(same), dict(same), KG_EXPORT_KEY="")
        self.assertEqual((code, calls), (1, [])); self.assertIn("Not set up: KG_EXPORT_KEY missing", text)
        code, text, calls = self._main(dict(same), dict(same), KG_NEON_DATABASE_URL=GOOD.replace("ep-lucky-base-almg2v17", "ep-blue-moon-alcne3z0"))
        self.assertEqual((code, calls), (1, [])); self.assertIn("not the kg-lightrag branch", text)

    def test_the_hourly_workflow_needs_no_cloud_storage_access(self):
        text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "kg-neon-sync.yml").read_text()
        for words in ('cron: "37 * * * *"', "workflow_dispatch:", "python3 pipeline/kg_neon_sync.py", "secrets.KG_NEON_DATABASE_URL", "secrets.KG_EXPORT_KEY",
                      "vars.KG_EXPORT_URL", "cancel-in-progress: false", "psycopg2-binary==2.9.12"):
            self.assertIn(words, text)
        self.assertNotIn("id-token", text); self.assertNotIn("aws", text.lower().replace("no aws access", "")); self.assertNotIn("SCIENCE_DATABASE_URL", text)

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
