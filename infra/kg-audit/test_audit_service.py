# Last updated: 2026-12-08 22:32 UTC · Claude (Opus 5.5) · + audit.sqlite is rebuilt from Neon before the service opens it · prev 2026-12-08 UTC · Claude (Fable 5.2) · + the audit never downloads the whole graph through LightRAG's API · prev 2026-12-03 UTC · Claude (Fable 5.2, graph audit session) · rules (isomers, abbreviations, labels), quotation check, carry-over of edits and dismissals between nights, sign-in, cell whitelist, Apply against a stand-in LightRAG
import base64, http.client, json, os, sys, tempfile, threading, unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
TMP = tempfile.mkdtemp()
os.environ.update(AUDIT_DATA=TMP, AUDIT_USER="team", AUDIT_PASSWORD="correct-horse", LIGHTRAG_URL="http://lightrag.invalid",
                  LIGHTRAG_API_KEY="k" * 40, KG_EXPORT_UPSTREAM="", ANTHROPIC_API_KEY="")
sys.path.insert(0, str(Path(__file__).parent))
import audit_agent as agent, audit_server as s, kg_rules as rules


def node(kind="compound", about="", file="p1.txt"):
    return {"entity_type": kind, "description": about, "file_path": file, "chunks": []}


def basic(u="team", p="correct-horse"):
    return "Basic " + base64.b64encode(f"{u}:{p}".encode()).decode()


class RuleTests(unittest.TestCase):
    def plan(self, names, edges=()):
        nodes = {n: (v if isinstance(v, dict) else node()) for n, v in (names.items() if isinstance(names, dict) else {n: None for n in names}.items())}
        return {(p["kind"], p["a"], p["b"]): p for p in rules.proposals(nodes, list(edges))}

    def test_case_plural_and_hyphen_variants_merge(self):
        got = self.plan(["Maillard Reaction", "Maillard Reactions", "Dry Aging", "Dry-Aging"], [("Maillard Reaction", "Dry Aging")] * 2)
        self.assertEqual(got[("merge", "Maillard Reaction", "Maillard Reactions")]["apply"], 1)
        self.assertEqual(got[("merge", "Dry Aging", "Dry-Aging")]["confidence"], "high")

    def test_isomers_are_never_merged(self):
        got = self.plan(["(E)-2-Nonenal", "(Z)-2-Nonenal", "2-Nonenal, (E)", "2-Nonenal"])
        self.assertEqual([k for k in got if k[0] == "merge"], [])

    def test_abbreviation_needs_its_description_to_agree(self):
        nodes = {"Soy Protein Isolate (SPI)": node(), "SPI": node(about="Soy protein isolate used as the base material."),
                 "Scanning Electron Microscopy (SEM)": node("method"), "SEM": node("data", about="Standard error of the mean.")}
        got = {(p["a"], p["b"]): p for p in rules.proposals(nodes, [])}
        spi = next(p for k, p in got.items() if "SPI" in k[0] + k[1])
        sem = next(p for k, p in got.items() if "SEM" in k[0] + k[1])
        self.assertEqual((spi["apply"], sem["apply"]), (1, 0))

    def test_abbreviation_with_two_meanings_is_left_for_a_person(self):
        got = self.plan({"Hybrid Meat-Mimicking Analog (HMMA)": node(), "High Moisture Meat Analogue (HMMA)": node(),
                         "HMMA": node(about="hybrid meat-mimicking analog and high moisture meat analogue")})
        self.assertTrue(all(p["apply"] == 0 for p in got.values()))

    def test_people_and_cited_works_are_not_merged(self):
        got = self.plan({"J Wang": node("person"), "J. Wang": node("person"), "Meat Sci": node("content"), "Meat Sci.": node("content")})
        self.assertEqual(got, {})

    def test_labels_removed_codes_left_to_a_person_genes_untouched(self):
        got = self.plan(["Table 1", "Fig. S3", "PB 1", "PB 2", "PB 3", "CD29", "CD34", "CD44", "Hexanal"])
        self.assertEqual(got[("remove", "Table 1", "")]["apply"], 1)
        self.assertEqual(got[("remove", "Fig. S3", "")]["apply"], 1)
        self.assertEqual(got[("remove", "PB 2", "")]["apply"], 0)
        self.assertFalse(any("CD" in k[1] or k[1] == "Hexanal" for k in got))

    def test_paper_quality_flags_reference_lists_and_unfinished_papers(self):
        nodes = {f"Author {i}": node("person", file="old.xml") for i in range(60)}
        nodes.update({f"Compound {i}": node(file="old.xml") for i in range(40)})
        nodes.update({f"Thing {i}": node(file="new.txt") for i in range(50)})
        rows = {r["file"]: r for r in rules.paper_quality(nodes, [(f"Thing {i}", f"Thing {i+1}") for i in range(49)],
                {"d1": {"file_path": "stuck.txt", "status": "failed", "error_msg": "boom"}})}
        self.assertIn("re-ingest", rows["old.xml"]["flag"])
        self.assertEqual(rows["new.txt"]["flag"], "")
        self.assertIn("not finished", rows["stuck.txt"]["flag"])


class AgentTests(unittest.TestCase):
    def test_quotation_must_really_be_in_the_passage(self):
        passage = "Hexanal increased during storage  of pea protein\nisolate at 40 C for 12 weeks."
        self.assertTrue(agent.quote_in("hexanal increased during storage of pea protein isolate", passage))
        self.assertFalse(agent.quote_in("hexanal decreased during storage of pea protein isolate", passage))
        self.assertFalse(agent.quote_in("Hexanal", passage))

    def test_supported_verdict_without_a_real_quotation_is_not_trusted(self):
        agent._post, keep = (lambda payload, timeout=180: {"stop_reason": "tool_use", "content": [{"type": "tool_use",
                             "name": "report_relation_check", "input": {"verdict": "supported", "reason": "r", "quote": "invented words not in text"}}]}), agent._post
        try:
            self.assertEqual(agent.spot_check("A", "B", "A raises B", "A long passage about something else entirely.")["verdict"], "unclear")
        finally:
            agent._post = keep

    def test_proposed_links_are_filtered(self):
        passage = "Cysteine reacts with ribose on heating to give 2-methyl-3-furanthiol, a meaty odorant."
        answer = {"relations": [
            {"source": "Cysteine", "target": "Ribose", "keywords": "reacts", "description": "d", "quote": "Cysteine reacts with ribose on heating"},
            {"source": "Cysteine", "target": "Invented", "keywords": "k", "description": "d", "quote": "Cysteine reacts with ribose on heating"},
            {"source": "Ribose", "target": "2-Methyl-3-Furanthiol", "keywords": "k", "description": "d", "quote": "this is not in the passage at all"},
            {"source": "Cysteine", "target": "2-Methyl-3-Furanthiol", "keywords": "k", "description": "d", "quote": "to give 2-methyl-3-furanthiol, a meaty odorant"}]}
        agent._post, keep = (lambda payload, timeout=180: {"stop_reason": "tool_use", "content": [{"type": "tool_use",
                             "name": "report_missing_relations", "input": answer}]}), agent._post
        try:
            found = agent.propose_links(passage, [{"name": n, "type": "compound"} for n in ("Cysteine", "Ribose", "2-Methyl-3-Furanthiol")],
                                        [["Cysteine", "2-Methyl-3-Furanthiol"]])
        finally:
            agent._post = keep
        self.assertEqual([(f["source"], f["target"]) for f in found], [("Cysteine", "Ribose")])


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        s.init_db()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), s.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        s._fails.clear()
        with s.db() as con:
            for t in ("proposals", "changes", "runs"):
                con.execute(f"DELETE FROM {t}")

    def req(self, method, path, body=None, auth=basic()):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port)
        headers = {"Authorization": auth} if auth else {}
        c.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers=headers)
        r = c.getresponse()
        raw = r.read()
        return r.status, (json.loads(raw) if (r.getheader("Content-Type") or "").startswith("application/json") else raw)

    def night(self, names, edges=()):
        nodes = {n: node() for n in names}
        with s.db() as con:
            run = con.execute("INSERT INTO runs (started, status) VALUES ('x','finished')").lastrowid
            s.store_proposals(con, run, rules.proposals(nodes, list(edges)), nodes, {frozenset(e) for e in edges})

    def test_the_graph_is_never_downloaded_through_lightrags_api(self):
        # That request (GET /graphs label=*) took LightRAG down on 8 Dec 2026.
        self.assertNotIn('"/graphs"', Path(s.__file__).read_text())
        self.assertFalse(hasattr(s, "read_api_graph"))
        calls = []
        keep = s.lightrag, s.KG_DB, s.EXPORT_URL, s.read_postgres
        s.lightrag = lambda *a, **k: calls.append(a) or (200, {})
        try:
            s.KG_DB, s.EXPORT_URL = "", ""                       # nothing configured: the run fails and says why
            s.run_audit("test")
            with s.db() as con:
                status, note = con.execute("SELECT status, note FROM runs ORDER BY id DESC LIMIT 1").fetchone()
            self.assertEqual(status, "failed"); self.assertIn("KG_DATABASE_URL", note)
            self.assertEqual(self.req("GET", "/api/state")[1]["source"], "not configured")
            s.KG_DB = "postgresql://x"                           # database down and no export: also fails, also no API read
            def broken(): raise OSError("down")
            s.read_postgres = broken
            s.run_audit("test")
            with s.db() as con:
                status, note = con.execute("SELECT status, note FROM runs ORDER BY id DESC LIMIT 1").fetchone()
            self.assertEqual(status, "failed"); self.assertIn("graph database not readable", note)
        finally:
            s.lightrag, s.KG_DB, s.EXPORT_URL, s.read_postgres = keep
        self.assertEqual(calls, [])

    def rows(self, status="open"):
        return self.req("GET", f"/api/proposals?status={status}")[1]["rows"]

    def test_everything_but_health_needs_sign_in(self):
        self.assertEqual(self.req("GET", "/health", auth=None)[0], 200)
        for path in ("/", "/api/state", "/api/proposals", "/api/proposals.csv", "/api/papers", "/api/changes"):
            self.assertEqual(self.req("GET", path, auth=None)[0], 401, path)
            self.assertEqual(self.req("GET", path, auth=basic(p="wrong-password"))[0], 401, path)
        for path in ("/api/run", "/api/apply", "/api/proposal", "/api/tick", "/api/dismiss"):
            self.assertEqual(self.req("POST", path, {}, auth=None)[0], 401, path)

    def test_repeated_wrong_passwords_lock_the_address(self):
        for _ in range(10):
            self.req("GET", "/api/state", auth=basic(p="wrong-password"))
        self.assertEqual(self.req("GET", "/api/state")[0], 401)

    def test_edits_ticks_and_dismissals_survive_the_next_night(self):
        names = ["Pea Protein", "Pea Proteins", "Table 1", "Table 2", "Lipid", "Lipids"]
        self.night(names)
        by = {r["a"]: r for r in self.rows()}
        self.assertEqual(self.req("POST", "/api/proposal", {"id": by["Pea Protein"]["id"], "field": "apply", "value": 0})[0], 200)
        self.assertEqual(self.req("POST", "/api/proposal", {"id": by["Lipid"]["id"], "field": "a", "value": "Lipid (class)"})[0], 200)
        self.req("POST", "/api/dismiss", {"ids": [by["Table 1"]["id"]]})
        self.night(names)
        by = {r["a"]: r for r in self.rows()}
        self.assertEqual(by["Pea Protein"]["apply"], 0)                 # the untick was kept
        self.assertEqual(by["Lipid (class)"]["edited"], 1)             # the edited name was kept
        self.assertNotIn("Table 1", by)                                 # dismissed rows are not proposed again
        self.assertIn("Table 2", by)

    def test_a_fixed_problem_is_closed_and_a_returning_one_reopens(self):
        self.night(["Pea Protein", "Pea Proteins"])
        self.night(["Pea Protein"])
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.rows("all")[0]["status"], "resolved")
        self.night(["Pea Protein", "Pea Proteins"])
        self.assertEqual(len(self.rows()), 1)

    def test_only_listed_cells_can_be_edited(self):
        self.night(["Pea Protein", "Pea Proteins"])
        pid = self.rows()[0]["id"]
        for field in ("status", "kind", "result", "key", "id", "source"):
            self.assertEqual(self.req("POST", "/api/proposal", {"id": pid, "field": field, "value": "applied"})[0], 400, field)

    def test_apply_needs_ticked_rows_and_the_confirmation(self):
        self.night(["Pea Protein", "Pea Proteins"])
        self.assertEqual(self.req("POST", "/api/apply", {})[0], 400)
        self.req("POST", "/api/tick", {"ids": [self.rows()[0]["id"]], "value": 0})
        self.assertEqual(self.req("POST", "/api/apply", {"confirm": "apply"})[0], 400)

    def test_apply_changes_only_ticked_rows_and_logs_each_one(self):
        self.night(["Pea Protein", "Pea Proteins", "Table 1", "Lipid", "Lipids"])
        by = {r["a"]: r for r in self.rows()}
        self.req("POST", "/api/proposal", {"id": by["Lipid"]["id"], "field": "apply", "value": 0})
        self.req("POST", "/api/proposal/new", {"kind": "connect", "a": "Pea Protein", "b": "Missing Thing", "description": "x"})
        hand = next(r for r in self.rows() if r["source"] == "person")
        self.req("POST", "/api/proposal", {"id": hand["id"], "field": "apply", "value": 1})
        present, calls = {"Pea Protein", "Pea Proteins", "Table 1", "Lipid", "Lipids"}, []

        def fake(method, path, body=None, query=None, timeout=600):
            if path == "/health":
                return 200, {"pipeline_busy": False}
            if path == "/graph/entity/exists":
                return 200, {"exists": query["name"] in present}
            calls.append((method, path, body))
            return 200, {"status": "success"}
        s.lightrag, keep = fake, s.lightrag
        try:
            ids = [r["id"] for r in self.rows() if r["apply"]]
            s.apply_rows(ids, "tester")
        finally:
            s.lightrag = keep
        self.assertEqual(sorted(c[1] for c in calls), ["/graph/entities/merge", "/graph/entity/delete"])
        status = {r["a"]: r["status"] for r in self.rows("all")}
        self.assertEqual((status["Pea Protein"] if "Pea Protein" in status else None, status["Table 1"], status["Lipid"]), ("failed", "applied", "open"))
        changes = self.req("GET", "/api/changes")[1]["rows"]
        self.assertEqual(len(changes), 3)
        self.assertTrue(all(c["who"] == "tester" for c in changes))

    def test_nothing_is_changed_while_lightrag_is_busy_or_silent(self):
        self.night(["Pea Protein", "Pea Proteins"])
        calls = []
        for answer in ((200, {"pipeline_busy": True}), (0, "URLError")):
            s.lightrag, keep = (lambda m, p, body=None, query=None, timeout=600, a=answer: (calls.append(p) or a)), s.lightrag
            try:
                s.apply_rows([self.rows()[0]["id"]], "tester")
            finally:
                s.lightrag = keep
        self.assertEqual(set(calls), {"/health"})
        self.assertEqual(self.rows()[0]["status"], "open")

    def test_a_refusal_stops_the_run_and_leaves_the_rest_untouched(self):
        self.night(["Pea Protein", "Pea Proteins", "Lipid", "Lipids"])

        def fake(method, path, body=None, query=None, timeout=600):
            if path == "/health":
                return 200, {"pipeline_busy": False}
            if path == "/graph/entity/exists":
                return 200, {"exists": True}
            return 401, "no"
        s.lightrag, keep = fake, s.lightrag
        try:
            s.apply_rows([r["id"] for r in self.rows()], "tester")
        finally:
            s.lightrag = keep
        self.assertEqual({r["status"] for r in self.rows("all")}, {"open"})
        self.assertIn("Stopped", s._job["note"])


class DiskMirrorStartTests(unittest.TestCase):
    def test_the_disk_is_rebuilt_from_neon_before_the_database_is_opened(self):
        from unittest import mock
        order = []
        def step():
            order.append("rebuild"); s.MIRROR.ready_event.set()
        with mock.patch.object(s, "FILES_DB", "postgresql://set"), mock.patch.object(s.MIRROR, "step", side_effect=step), \
             mock.patch.object(s.MIRROR.ready_event, "is_set", side_effect=lambda: "rebuild" in order), \
             mock.patch.object(s.MIRROR, "run_forever"), mock.patch.object(s, "init_db", side_effect=lambda: order.append("open")), \
             mock.patch.object(s, "nightly_loop"), mock.patch.object(s, "ThreadingHTTPServer", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                s.main()
        self.assertEqual(order, ["rebuild", "open"])

    def test_the_mirror_leaves_out_the_graph_snapshot_cache(self):
        self.assertEqual((s.MIRROR.service, s.MIRROR.exclude, s.MIRROR.sqlite), ("kg-audit", {"snapshot"}, {"audit.sqlite"}))

if __name__ == "__main__":
    unittest.main()
