# Last updated: 2026-12-12 15:59 UTC · Claude (Sonnet 5.5) · review fixes: ReviewFixes and Concurrency classes. Prev: 2026-12-12 15:16 UTC NEW — DB-backed tests of the per-user memory service
"""Run from the repo root against a SCRATCH database (see tests/memory_pg_harness.py for the guards):

    MEMORY_SVC_TEST_DATABASE_URL='postgresql://<admin>:<pw>@<host>/<db_with_test_in_its_name>' python3 -m unittest tests.test_memory_service_pg -v

Skipped when the variable is unset. No model API is ever called: the distiller is a scripted fake and the embedder a deterministic
hash-based fake (1024 dimensions). The service connects as a role that has EXACTLY the grants documented in the 0047 header.
"""
import json
import sys
import threading
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from memory import (ConsentError, DistillationError, EmbeddingError, InvalidInput, InvalidState, MemoryService, NotConfigured,  # noqa: E402
                    NotFound)
from memory import constants as C  # noqa: E402
from memory.distill import LLMDistiller  # noqa: E402
from memory.minimise import minimise  # noqa: E402
from memory.store import PgStore  # noqa: E402
import memory_pg_harness as H  # noqa: E402

try:
    import psycopg2.errors
except ImportError:  # pragma: no cover
    pass

DB = None
TABLES = ["memory_imports", "memory_import_raw", "memory_facts", "memory_profile", "memory_access_log"]


def setUpModule():
    global DB
    if H.URL and H.psycopg2:
        DB = H.PgScratch()
        DB.setup()


def tearDownModule():
    if DB is not None:
        DB.teardown()


PASTE = ("I am a flavour chemist working on plant-based beef analogues. My colleague Maria Gonzalez said hello. "
         "Email me at lior.test@example.org or call +1 415 555 0132. I use GC-MS and Maillard reaction models daily. "
         "I prefer short answers with bullet points. I already know the basics of the Maillard reaction, do not explain it again. "
         "My key is sk-proj-AbCdEf1234567890AbCdEf1234567890. I have diabetes. I track heme protein stability in burgers.")
LEAKS = ["lior.test@example.org", "415 555 0132", "sk-proj-AbCdEf1234567890", "Maria Gonzalez", "diabetes"]
CATS = ["persona", "interests", "vocabulary", "style"]
HEME_TASK = "How stable is heme protein in burgers during cooking?"


def cand(kind, category, text, snippet, confidence=0.9):
    return {"kind": kind, "category": category, "text": text, "support_snippet": snippet, "confidence": confidence}


PERSONA = "Flavour chemist working on plant-based beef analogues"
INTEREST = "Maillard reaction models"
TERM = "GC-MS"
STYLE = "Prefers short answers with bullet points"
SETTLED = "Basics of the Maillard reaction"
SNIPPET = "Tracks heme protein stability in burgers"
GOOD = [
    cand("persona", "persona", PERSONA, "I am a flavour chemist working on plant-based beef analogues.", 0.95),
    cand("interest", "interests", INTEREST, "I use GC-MS and Maillard reaction models daily.", 0.9),
    cand("term", "vocabulary", TERM, "I use GC-MS and Maillard reaction models daily.", 0.8),
    cand("style", "style", STYLE, "I prefer short answers with bullet points.", 0.85),
    cand("avoid", "interests", SETTLED, "I already know the basics of the Maillard reaction, do not explain it again.", 0.7),
    cand("snippet", "interests", SNIPPET, "I track heme protein stability in burgers.", 0.75),
]
SENSITIVE = cand("persona", "sensitive", "Has diabetes", "I have diabetes.", 0.9)
BAD = [
    cand("interest", "interests", "Invented topic", "This sentence is not in the paste at all.", 0.9),     # snippet_not_in_source
    SENSITIVE,                                                                                            # category_not_consented (default CATS)
    cand("term", "vocabulary", "Contact [email]", "I use GC-MS and Maillard reaction models daily.", 0.9),  # bad_text (placeholder)
]


class Base(unittest.TestCase):
    def setUp(self):
        if DB is None:
            self.skipTest("set MEMORY_SVC_TEST_DATABASE_URL to a scratch database")
        self.db = DB
        self.clock = H.FakeClock()
        self.embedder = H.HashEmbedder()
        self.distiller = H.ScriptedDistiller(GOOD + BAD)
        self.svc = self.make_service()
        self.A, self.B = DB.new_user("a"), DB.new_user("b")

    def make_service(self, store=None, **kw):
        opts = dict(distiller=self.distiller, embedder=self.embedder, policy_versions=["test-v1"], clock=self.clock)
        opts.update(kw)
        return MemoryService(store or PgStore(self.db.service_url), **opts)

    # --- flows
    def start(self, uid, cats=CATS, text=PASTE, svc=None, **kw):
        return (svc or self.svc).start_import(uid, "paste", cats, "test-v1", text=text, **kw)

    def propose(self, uid, cats=CATS, text=PASTE, svc=None):
        svc = svc or self.svc
        imp = self.start(uid, cats, text, svc)
        out = svc.propose_facts(uid, imp["import_id"])
        return imp["import_id"], out, {f["text"]: f["id"] for f in out["facts"]}

    def accept_all(self, uid, cats=CATS, text=PASTE, svc=None, only=None):
        svc = svc or self.svc
        iid, out, ids = self.propose(uid, cats, text, svc)
        keep = [i for t, i in ids.items() if only is None or t in only]
        return iid, ids, svc.commit_facts(uid, iid, keep)

    def count(self, table, where="", params=()):
        return self.db.scalar(f"SELECT count(*) FROM memory_module.{table} t " + (f"WHERE {where}" if where else ""), params)

    def service_sql(self, uid, statement, params=()):
        """Run SQL as the restricted service role acting as `uid` (to check what the grants and triggers allow)."""
        with PgStore(self.db.service_url).tx(uid) as cur:
            cur.execute(statement, params)
            return cur.fetchall() if cur.description else None


class ConsentAndStorage(Base):
    def test_upload_imports_record_the_export_file_source(self):
        out = self.svc.start_import(self.A, "export_file", CATS, "test-v1", text=PASTE, source_label="profile.json")
        row = self.db.rows("SELECT source, source_label FROM memory_module.memory_imports WHERE id = %s", (out["import_id"],))[0]
        self.assertEqual(row, ("export_file", "profile.json"))

    def test_the_consent_record_says_what_was_agreed(self):
        out = self.start(self.A, ["style", "persona", "interests"], source_label="ChatGPT paste, Dec 2026")
        row = self.db.rows("SELECT source, source_label, categories, policy_version, consented_at, status, facts_proposed, facts_accepted, "
                           "committed_at, deleted_at FROM memory_module.memory_imports WHERE id = %s", (out["import_id"],))[0]
        self.assertEqual(row[:2], ("paste", "ChatGPT paste, Dec 2026"))
        self.assertEqual(row[2], ["persona", "interests", "style"])        # canonical order, as ticked
        self.assertEqual((row[3], row[4]), ("test-v1", self.clock.now))
        self.assertEqual(row[5:], ("draft", 0, 0, None, None))
        self.assertEqual(self.db.scalar("SELECT expires_at FROM memory_module.memory_import_raw WHERE import_id = %s", (out["import_id"],)),
                         self.clock.now + timedelta(hours=24))
        self.assertEqual(out["status"], "draft")

    def test_every_refusal_leaves_nothing_behind(self):
        cases = [
            (ConsentError, lambda: self.svc.start_import(self.A, "connected", CATS, "test-v1", text=PASTE)),
            (ConsentError, lambda: self.svc.start_import(self.A, "paste", CATS, "v-unknown", text=PASTE)),
            (ConsentError, lambda: self.svc.start_import(self.A, "paste", [], "test-v1", text=PASTE)),
            (InvalidInput, lambda: self.svc.start_import(self.A, "paste", ["persona", "everything"], "test-v1", text=PASTE)),
            (InvalidInput, lambda: self.svc.start_import(self.A, "paste", "persona", "test-v1", text=PASTE)),
            (ConsentError, lambda: self.svc.start_import(self.A, "paste", CATS, "test-v1", text=PASTE, retention_hours=25)),
            (InvalidInput, lambda: self.svc.start_import(self.A, "paste", CATS, "test-v1", text=PASTE, retention_hours=0)),
            (InvalidInput, lambda: self.svc.start_import(self.A, "paste", CATS, "test-v1", text="x" * (C.MAX_PASTE_CHARS + 1))),
            (InvalidInput, lambda: self.svc.start_import(self.A, "paste", CATS, "test-v1", text="   ")),
            (InvalidInput, lambda: self.svc.start_import(self.A, "paste", CATS, "test-v1", text="a@b.example +1 415 555 0132")),
            (InvalidInput, lambda: self.svc.start_import(0, "paste", CATS, "test-v1", text=PASTE)),
            (InvalidInput, lambda: self.svc.start_import(True, "paste", CATS, "test-v1", text=PASTE)),
            (NotFound, lambda: self.svc.start_import(10 ** 12, "paste", CATS, "test-v1", text=PASTE)),
            (NotConfigured, lambda: self.make_service(policy_versions=None).start_import(self.A, "paste", CATS, "test-v1", text=PASTE)),
        ]
        for expected, call in cases:
            with self.subTest(expected.__name__, call=call.__code__.co_firstlineno):
                with self.assertRaises(expected):
                    call()
        self.assertEqual(self.count("memory_imports", "t.user_id = %s", (self.A,)), 0)
        self.assertEqual(self.count("memory_import_raw", "t.user_id = %s", (self.A,)), 0)

    def test_raw_text_is_minimised_and_originals_are_stored_nowhere(self):
        imp = self.start(self.A, source_label="export from lior.test@example.org")
        self.svc.propose_facts(self.A, imp["import_id"])
        self.assertTrue(imp["removed"].get("email") and imp["removed"].get("secret") and imp["removed"].get("phone"))
        raw = self.db.scalar("SELECT content FROM memory_module.memory_import_raw WHERE import_id = %s", (imp["import_id"],))
        self.assertIn("[email]", raw)
        for table in TABLES:
            for leak in LEAKS:
                with self.subTest(table=table, leak=leak):
                    self.assertEqual(self.count(table, "to_jsonb(t)::text LIKE %s", ("%" + leak + "%",)), 0)
        label = self.db.scalar("SELECT source_label FROM memory_module.memory_imports WHERE id = %s", (imp["import_id"],))
        self.assertEqual(label, "export from [email]")

    def test_nothing_is_accepted_without_the_review_step(self):
        iid, out, ids = self.propose(self.A)
        self.assertEqual(self.count("memory_facts", "t.import_id = %s AND t.status <> 'draft'", (iid,)), 0)
        self.assertEqual(self.count("memory_facts", "t.import_id = %s AND t.embedding IS NOT NULL", (iid,)), 0)
        self.assertEqual(self.embedder.calls, [])              # embedding happens only for accepted facts
        for agent in C.AGENTS:
            self.assertIsNone(self.svc.get_context_pack(self.A, agent, HEME_TASK))

    def test_one_users_ids_are_invisible_to_another(self):
        iid, out, ids = self.propose(self.A)
        fid = next(iter(ids.values()))
        for name, call in [("review", lambda: self.svc.get_review(self.B, iid)), ("propose", lambda: self.svc.propose_facts(self.B, iid)),
                           ("commit", lambda: self.svc.commit_facts(self.B, iid, [fid])), ("delete_import", lambda: self.svc.delete_import(self.B, iid))]:
            with self.subTest(name):
                with self.assertRaises(NotFound):
                    call()
        self.assertEqual(self.db.scalar("SELECT status FROM memory_module.memory_imports WHERE id = %s", (iid,)), "draft")
        self.assertEqual(self.svc.list_imports(self.B), [])
        self.assertEqual(self.svc.list_facts(self.B, include_drafts=True), [])
        # facts of an accepted import, touched by the other user
        _, ids2, _ = self.accept_all(self.A)
        fid2 = ids2[TERM]
        for name, call in [("edit", lambda: self.svc.edit_fact(self.B, fid2, "other text")), ("delete", lambda: self.svc.delete_fact(self.B, fid2)),
                           ("pause", lambda: self.svc.pause(self.B, fid2))]:
            with self.subTest(name):
                with self.assertRaises(NotFound):
                    call()
        self.assertIsNone(self.svc.get_context_pack(self.B, "query_rewriter", HEME_TASK))
        self.assertEqual(self.svc.get_profile(self.B)["version"], 0)


class OwnFiltersWithoutRls(Base):
    """The service filters on user_id itself; row-level security is the SECOND lock. This runs the service on an admin role that
    bypasses RLS (the store's role check is switched off on purpose) and shows the service's own WHERE clauses still isolate users."""

    def test_cross_user_access_fails_even_when_row_level_security_does_not_apply(self):
        iid, ids, _ = self.accept_all(self.A)
        draft_iid, _, draft_ids = self.propose(self.A)
        bypass = self.make_service(store=PgStore(H.URL, check_role=False))
        self.assertTrue(self.db.scalar("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user"))
        fid, draft_fid = ids[TERM], draft_ids[TERM]
        for name, call in [("review", lambda: bypass.get_review(self.B, draft_iid)), ("propose", lambda: bypass.propose_facts(self.B, draft_iid)),
                           ("commit", lambda: bypass.commit_facts(self.B, draft_iid, [draft_fid])),
                           ("delete_import", lambda: bypass.delete_import(self.B, iid)), ("edit", lambda: bypass.edit_fact(self.B, fid, "other text")),
                           ("delete_fact", lambda: bypass.delete_fact(self.B, fid)), ("pause_fact", lambda: bypass.pause(self.B, fid))]:
            with self.subTest(name):
                with self.assertRaises(NotFound):
                    call()
        self.assertEqual((bypass.list_imports(self.B), bypass.list_facts(self.B, include_drafts=True)), ([], []))
        self.assertEqual(bypass.get_profile(self.B)["version"], 0)
        self.assertEqual([bypass.get_context_pack(self.B, a, HEME_TASK) for a in C.AGENTS], [None, None, None])
        self.assertEqual(bypass.delete_all(self.B)["facts_deleted"], 0)                       # B's delete_all must not touch A
        self.assertEqual(self.count("memory_facts", "t.user_id = %s", (self.A,)), 6 + 6)
        self.assertEqual(self.count("memory_imports", "t.user_id = %s AND t.status <> 'deleted'", (self.A,)), 2)
        self.assertEqual(bypass.run_maintenance([self.B])["errors"], [])
        self.assertEqual(self.count("memory_facts", "t.user_id = %s", (self.A,)), 6 + 6)


class Proposals(Base):
    def test_the_model_sees_only_minimised_text_and_drafts_carry_no_embedding(self):
        iid, out, ids = self.propose(self.A)
        text, cats = self.distiller.seen[0]
        for leak in LEAKS:
            self.assertNotIn(leak, text)
        self.assertIn("[person]", text)
        self.assertEqual(cats, CATS)
        self.assertEqual(out["proposed"], 6)
        self.assertEqual(out["dropped"], {"snippet_not_in_source": 1, "category_not_consented": 1, "bad_text": 1})
        for fact in out["facts"]:
            self.assertEqual(fact["status"], "draft")
            self.assertTrue(fact["support_snippet"])
        self.assertEqual(self.count("memory_facts", "t.import_id = %s AND t.expires_at = (SELECT expires_at FROM memory_module.memory_import_raw WHERE import_id = t.import_id)", (iid,)), 6)
        self.assertEqual(self.db.scalar("SELECT facts_proposed FROM memory_module.memory_imports WHERE id = %s", (iid,)), 6)
        review = self.svc.get_review(self.A, iid)
        self.assertEqual(len(review["facts"]), 6)
        self.assertNotIn("embedding", json.dumps(review))

    def test_a_second_proposal_is_refused_so_it_is_not_paid_twice(self):
        iid, out, _ = self.propose(self.A)
        with self.assertRaises(InvalidState):
            self.svc.propose_facts(self.A, iid)
        self.assertEqual(len(self.distiller.seen), 1)

    def test_proposing_after_the_raw_upload_expired_is_refused(self):
        imp = self.start(self.A)
        self.clock.advance(hours=25)
        with self.assertRaises(InvalidState):
            self.svc.propose_facts(self.A, imp["import_id"])
        self.assertEqual(self.distiller.seen, [])

    def test_distiller_failure_stores_nothing_and_can_be_retried(self):
        imp = self.start(self.A)
        self.svc.distiller = H.ScriptedDistiller(error=RuntimeError("a user sentence that must not leak"))
        with self.assertRaises(DistillationError) as cm:
            self.svc.propose_facts(self.A, imp["import_id"])
        self.assertEqual(str(cm.exception), "distiller failed: RuntimeError")
        self.assertEqual(self.count("memory_facts", "t.user_id = %s", (self.A,)), 0)
        self.svc.distiller = self.distiller
        self.assertEqual(self.svc.propose_facts(self.A, imp["import_id"])["proposed"], 6)

    def test_no_distiller_means_no_proposal(self):
        imp = self.start(self.A)
        with self.assertRaises(NotConfigured):
            self.make_service(distiller=None).propose_facts(self.A, imp["import_id"])

    def test_the_real_distiller_wrapper_enforces_its_ceiling_before_any_model_call(self):
        calls = []
        def model(system, user, *, max_output_tokens):
            calls.append((system, user))
            return json.dumps({"facts": GOOD})
        imp = self.start(self.A)
        svc = self.make_service(distiller=LLMDistiller(model, max_input_chars=100))
        with self.assertRaises(DistillationError):
            svc.propose_facts(self.A, imp["import_id"])
        self.assertEqual(calls, [])
        svc = self.make_service(distiller=LLMDistiller(model, max_total_tokens=10))
        with self.assertRaises(DistillationError):
            svc.propose_facts(self.A, imp["import_id"])
        self.assertEqual(calls, [])
        svc = self.make_service(distiller=LLMDistiller(model))
        self.assertEqual(svc.propose_facts(self.A, imp["import_id"])["proposed"], 6)
        self.assertEqual(len(calls), 1)
        for leak in LEAKS:
            self.assertNotIn(leak, calls[0][1])                    # the text a paid model would receive


class Commit(Base):
    def test_accept_edit_reject_and_rebuild_structured_profile_without_vectors(self):
        iid, out, ids = self.propose(self.A)
        keep = [ids[TERM], ids[PERSONA], ids[STYLE]]
        edited = "GC-MS (gas chromatography-mass spectrometry)"
        res = self.svc.commit_facts(self.A, iid, keep, {str(ids[TERM]): edited})       # JSON-style string key
        self.assertEqual((res["status"], res["accepted"], res["rejected"], res["profile_version"], res["raw_deleted"]), ("committed", 3, 3, 1, True))
        rows = self.db.rows("SELECT id, status, user_edited, support_snippet IS NULL, expires_at IS NULL, accepted_at, vector_dims(embedding), "
                            "weight, confidence, text FROM memory_module.memory_facts WHERE import_id = %s ORDER BY id", (iid,))
        self.assertEqual(len(rows), 3)                                                    # rejected drafts are gone, not kept
        for fid, status, was_edited, no_snip, no_exp, accepted_at, dims, weight, conf, text in rows:
            self.assertEqual((status, no_snip, no_exp, accepted_at, dims), ("accepted", True, True, self.clock.now, None))
            self.assertAlmostEqual(weight, conf, places=5)
            self.assertEqual(was_edited, fid == ids[TERM])
        texts = {r[0]: r[9] for r in rows}
        self.assertEqual((texts[ids[TERM]], texts[ids[PERSONA]], texts[ids[STYLE]]), (edited, PERSONA, STYLE))
        self.assertEqual(self.count("memory_import_raw", "t.import_id = %s", (iid,)), 0)
        imp = self.db.rows("SELECT status, facts_accepted, committed_at FROM memory_module.memory_imports WHERE id = %s", (iid,))[0]
        self.assertEqual(imp, ("committed", 3, self.clock.now))
        self.assertEqual(self.embedder.texts, [])                         # structured facts need no semantic vector
        profile = self.svc.get_profile(self.A)
        self.assertEqual((profile["version"], profile["personalization_enabled"]), (1, True))
        self.assertEqual(profile["summary"], PERSONA + ".")
        self.assertEqual([i["text"] for i in profile["profile"]["vocabulary"]], [edited])
        # a second import bumps the version
        self.distiller.candidates = [cand("term", "vocabulary", "HPLC", "I use GC-MS and Maillard reaction models daily.")]
        _, _, res2 = self.accept_all(self.A)
        self.assertEqual(res2["profile_version"], 2)

    def test_an_embedding_failure_accepts_nothing(self):
        iid, out, ids = self.propose(self.A)
        self.embedder.fail = True
        with self.assertRaises(EmbeddingError):
            self.svc.commit_facts(self.A, iid, list(ids.values()))
        self.assertEqual(self.db.scalar("SELECT status FROM memory_module.memory_imports WHERE id = %s", (iid,)), "draft")
        self.assertEqual(self.count("memory_facts", "t.import_id = %s AND t.status = 'draft'", (iid,)), 6)
        self.assertEqual(self.count("memory_profile", "t.user_id = %s", (self.A,)), 0)
        self.embedder.fail = False
        self.assertEqual(self.svc.commit_facts(self.A, iid, list(ids.values()))["accepted"], 6)

    def test_no_embedder_allows_structured_facts_but_not_semantic_snippets(self):
        iid, out, ids = self.propose(self.A)
        result = self.make_service(embedder=None).commit_facts(self.A, iid, [ids[TERM]])
        self.assertEqual(result["accepted"], 1)
        self.assertEqual(self.db.scalar("SELECT embedding IS NULL FROM memory_module.memory_facts WHERE id = %s", (ids[TERM],)), True)
        iid, out, ids = self.propose(self.A)
        with self.assertRaises(NotConfigured):
            self.make_service(embedder=None).commit_facts(self.A, iid, [ids[SNIPPET]])
        self.assertEqual(self.count("memory_facts", "t.import_id = %s AND t.status = 'accepted'", (iid,)), 0)

    def test_bad_commits_are_refused(self):
        iid, out, ids = self.propose(self.A)
        fid, other = ids[TERM], ids[STYLE]
        for exc, call in [
            (NotFound, lambda: self.svc.commit_facts(self.A, iid, [10 ** 12])),
            (InvalidInput, lambda: self.svc.commit_facts(self.A, iid, "1")),
            (InvalidInput, lambda: self.svc.commit_facts(self.A, iid, [True])),
            (InvalidInput, lambda: self.svc.commit_facts(self.A, iid, [fid], {other: "edit of a fact that is not accepted"})),
            (InvalidInput, lambda: self.svc.commit_facts(self.A, iid, [fid], {fid: "Reach me at someone@example.org"})),
            (InvalidInput, lambda: self.svc.commit_facts(self.A, iid, [fid], {fid: "   "})),
            (InvalidInput, lambda: self.svc.commit_facts(self.A, iid, [fid], {fid: "x" * (C.MAX_FACT_CHARS + 1)})),
            (InvalidInput, lambda: self.svc.commit_facts(self.A, iid, [fid], ["not", "a", "mapping"])),
        ]:
            with self.subTest(call=call.__code__.co_firstlineno):
                with self.assertRaises(exc):
                    call()
        self.assertEqual(self.count("memory_facts", "t.import_id = %s AND t.status = 'draft'", (iid,)), 6)       # still all drafts
        # another user's draft id
        iid_b, out_b, ids_b = self.propose(self.B)
        with self.assertRaises(NotFound):
            self.svc.commit_facts(self.A, iid, [ids_b[TERM]])
        self.assertEqual(self.count("memory_facts", "t.import_id = %s AND t.status = 'draft'", (iid_b,)), 6)
        # commit twice
        self.svc.commit_facts(self.A, iid, [fid])
        with self.assertRaises(InvalidState):
            self.svc.commit_facts(self.A, iid, [fid])

    def test_rejecting_everything_discards_the_import(self):
        iid, out, ids = self.propose(self.A)
        res = self.svc.commit_facts(self.A, iid, [])
        self.assertEqual((res["status"], res["accepted"], res["rejected"], res["profile_version"], res["raw_deleted"]), ("discarded", 0, 6, None, True))
        self.assertEqual(self.count("memory_facts", "t.user_id = %s", (self.A,)), 0)
        self.assertEqual(self.count("memory_import_raw", "t.user_id = %s", (self.A,)), 0)
        self.assertEqual(self.count("memory_profile", "t.user_id = %s", (self.A,)), 0)
        self.assertEqual(self.db.scalar("SELECT status FROM memory_module.memory_imports WHERE id = %s", (iid,)), "discarded")

    def test_drafts_that_expired_before_review_cannot_be_accepted_but_can_be_rejected(self):
        iid, out, ids = self.propose(self.A)
        self.clock.advance(hours=25)
        with self.assertRaises(InvalidState):
            self.svc.commit_facts(self.A, iid, [ids[TERM]])
        self.assertEqual(self.svc.commit_facts(self.A, iid, [])["status"], "discarded")

    def test_raw_can_be_kept_until_expiry_when_configured(self):
        svc = self.make_service(delete_raw_on_commit=False)
        iid, ids, res = self.accept_all(self.A, svc=svc)
        self.assertFalse(res["raw_deleted"])
        self.assertEqual(self.count("memory_import_raw", "t.import_id = %s", (iid,)), 1)
        self.clock.advance(hours=25)
        out = svc.expire_drafts_and_raw([self.A])
        self.assertEqual((out["raw_expired"], out["drafts_expired"], out["imports_discarded"]), (1, 0, 0))
        self.assertEqual(self.count("memory_facts", "t.import_id = %s AND t.status = 'accepted'", (iid,)), 6)

    def test_the_database_refuses_a_fact_in_a_category_the_import_did_not_consent_to(self):
        imp = self.start(self.A, ["vocabulary"])
        with self.assertRaises(psycopg2.errors.CheckViolation):
            self.service_sql(self.A, "INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, expires_at) "
                                     "VALUES (%s, %s, 'persona', 'persona', 'sneaked in', 'draft', now() + interval '1 day')", (self.A, imp["import_id"]))


class ContextPacks(Base):
    def setUp(self):
        super().setUp()
        self.iid, self.ids, self.res = self.accept_all(self.A)

    def test_each_agent_gets_only_its_own_slice(self):
        qr = self.svc.get_context_pack(self.A, "query_rewriter", HEME_TASK)
        self.assertEqual([t["text"] for t in qr["terms"]], [TERM])
        self.assertEqual(set(qr) - {"origin", "agent", "profile_version", "fact_ids", "terms"}, set())
        self.assertEqual((qr["origin"], qr["agent"], qr["profile_version"], qr["fact_ids"]), ("user_memory", "query_rewriter", 1, [self.ids[TERM]]))

        rt = self.svc.get_context_pack(self.A, "retriever", HEME_TASK)
        self.assertEqual([t["text"] for t in rt["interests"]], [INTEREST])
        self.assertEqual([t["text"] for t in rt["settled"]], [SETTLED])
        self.assertTrue(all(0 < t["weight"] <= 1 for t in rt["interests"] + rt["settled"]))
        self.assertEqual(set(rt) - {"origin", "agent", "profile_version", "fact_ids", "interests", "settled"}, set())

        aw = self.svc.get_context_pack(self.A, "answer_writer", HEME_TASK)
        self.assertEqual(aw["summary"], PERSONA + ".")
        self.assertEqual([t["text"] for t in aw["style"]], [STYLE])
        self.assertEqual([t["text"] for t in aw["snippets"]], [SNIPPET])
        self.assertGreaterEqual(aw["snippets"][0]["similarity"], C.MIN_SNIPPET_SIMILARITY)
        self.assertEqual(aw["sensitive"], [])
        self.assertEqual(self.embedder.calls[-1], [HEME_TASK])                       # the question was embedded, in memory only
        json.dumps([qr, rt, aw])                                                       # JSON-safe

    def test_snippets_need_a_relevant_task(self):
        unrelated = self.svc.get_context_pack(self.A, "answer_writer", "Quantum chromodynamics lattice gauge")
        self.assertEqual(unrelated["snippets"], [])
        self.assertTrue(unrelated["summary"])                                          # still personalised, just without snippets
        n = len(self.embedder.calls)
        self.assertEqual(self.svc.get_context_pack(self.A, "answer_writer", None)["snippets"], [])
        self.assertEqual(len(self.embedder.calls), n)                                  # no task, no embedding
        strict = self.make_service(min_snippet_similarity=0.99)
        self.assertEqual(strict.get_context_pack(self.A, "answer_writer", HEME_TASK)["snippets"], [])

    def test_an_embedding_outage_never_blocks_an_answer(self):
        self.embedder.fail = True
        pack = self.svc.get_context_pack(self.A, "answer_writer", HEME_TASK)
        self.assertEqual(pack["snippets"], [])
        self.assertTrue(pack["summary"])

    def test_pause_serves_nothing_and_does_not_even_embed_the_question(self):
        before_calls, before_log = len(self.embedder.calls), self.count("memory_access_log", "t.user_id = %s", (self.A,))
        res = self.svc.pause(self.A)
        self.assertEqual((res["personalization_enabled"], res["profile_version"]), (False, 2))
        for agent in C.AGENTS:
            self.assertIsNone(self.svc.get_context_pack(self.A, agent, HEME_TASK))
        self.assertEqual(len(self.embedder.calls), before_calls)
        self.assertEqual(self.count("memory_access_log", "t.user_id = %s", (self.A,)), before_log)
        self.assertEqual(self.svc.pause(self.A)["profile_version"], 2)                 # idempotent: no pointless version bump
        self.assertEqual(self.svc.resume(self.A)["profile_version"], 3)
        self.assertIsNotNone(self.svc.get_context_pack(self.A, "retriever", HEME_TASK))

    def test_pausing_before_any_import_is_remembered(self):
        self.assertEqual(self.svc.pause(self.B)["personalization_enabled"], False)
        self.accept_all(self.B)
        self.assertIsNone(self.svc.get_context_pack(self.B, "query_rewriter", HEME_TASK))      # the first commit did not switch it back on

    def test_pausing_one_fact_removes_it_from_packs_and_profile_but_keeps_it(self):
        res = self.svc.pause(self.A, self.ids[TERM])
        self.assertEqual((res["status"], res["profile_version"]), ("paused", 2))
        self.assertIsNone(self.svc.get_context_pack(self.A, "query_rewriter", HEME_TASK))
        self.assertEqual(self.svc.get_profile(self.A)["profile"]["vocabulary"], [])
        self.assertEqual(self.db.scalar("SELECT status FROM memory_module.memory_facts WHERE id = %s", (self.ids[TERM],)), "paused")
        self.assertIsNone(self.db.scalar("SELECT vector_dims(embedding) FROM memory_module.memory_facts WHERE id = %s", (self.ids[TERM],)))
        self.assertIn(self.ids[TERM], [f["id"] for f in self.svc.list_facts(self.A)])
        self.assertIsNone(self.svc.pause(self.A, self.ids[TERM])["profile_version"])  # already paused: nothing changed
        self.svc.resume(self.A, self.ids[TERM])
        self.assertIsNotNone(self.svc.get_context_pack(self.A, "query_rewriter", HEME_TASK))

    def test_only_consented_categories_are_ever_served(self):
        iid, out, ids = self.propose(self.B, ["vocabulary"])
        self.assertEqual(out["dropped"]["category_not_consented"], 7)
        self.assertEqual([f["text"] for f in out["facts"]], [TERM])
        self.svc.commit_facts(self.B, iid, list(ids.values()))
        self.assertIsNotNone(self.svc.get_context_pack(self.B, "query_rewriter", HEME_TASK))
        self.assertIsNone(self.svc.get_context_pack(self.B, "retriever", HEME_TASK))
        self.assertIsNone(self.svc.get_context_pack(self.B, "answer_writer", HEME_TASK))

    def test_sensitive_facts_reach_only_the_answer_writer(self):
        self.distiller.candidates = GOOD + [SENSITIVE]
        iid, ids, res = self.accept_all(self.B, CATS + ["sensitive"])
        self.assertIn("Has diabetes", ids)
        packs = {a: self.svc.get_context_pack(self.B, a, HEME_TASK) for a in C.AGENTS}
        self.assertEqual([t["text"] for t in packs["answer_writer"]["sensitive"]], ["Has diabetes"])
        for agent in ("query_rewriter", "retriever"):
            self.assertNotIn("diabetes", json.dumps(packs[agent]).lower())
        profile = self.svc.get_profile(self.B)
        self.assertNotIn("diabetes", json.dumps(profile).lower())                      # not in the stored profile or summary either
        self.assertEqual(profile["profile"]["counts"]["sensitive"], 1)

    def test_the_access_log_holds_ids_never_the_question(self):
        marker = "zebra-quokka-4417 heme protein in burgers"
        pack = self.svc.get_context_pack(self.A, "answer_writer", marker, request_id="req-1", task_label="oracle_answer")
        qr = self.svc.get_context_pack(self.A, "query_rewriter", marker)
        rows = self.db.rows("SELECT agent, task, fact_ids, profile_version, request_id FROM memory_module.memory_access_log "
                            "WHERE user_id = %s ORDER BY id", (self.A,))
        self.assertEqual(rows[0], ("answer_writer", "oracle_answer", pack["fact_ids"], 1, "req-1"))
        self.assertEqual(rows[1], ("query_rewriter", None, qr["fact_ids"], 1, None))
        for table in TABLES:
            self.assertEqual(self.count(table, "to_jsonb(t)::text LIKE %s", ("%zebra-quokka-4417%",)), 0)
        used = {r[0] for r in self.db.rows("SELECT id FROM memory_module.memory_facts WHERE user_id = %s AND last_used_at IS NOT NULL", (self.A,))}
        self.assertEqual(used, set(pack["fact_ids"]) | set(qr["fact_ids"]))
        self.assertNotIn(self.ids[INTEREST], used)                                     # never served, never marked used

    def test_bad_arguments(self):
        for kwargs in ({"agent": "admin"}, {"agent": "retriever", "task_label": "what is my salary?"},
                       {"agent": "retriever", "request_id": "has spaces"}):
            with self.subTest(**kwargs):
                with self.assertRaises(InvalidInput):
                    self.svc.get_context_pack(self.A, kwargs.pop("agent"), HEME_TASK, **kwargs)
        with self.assertRaises(InvalidInput):
            self.svc.get_context_pack(self.A, "retriever", 123)


class EditAndDelete(Base):
    def setUp(self):
        super().setUp()
        self.iid, self.ids, self.res = self.accept_all(self.A)

    def test_edit_fact_cleans_structured_text_without_requiring_an_embedding_service(self):
        fid = self.ids[INTEREST]
        v = self.svc.get_profile(self.A)["version"]
        res = self.svc.edit_fact(self.A, fid, "Maillard reaction kinetics")
        self.assertEqual((res["status"], res["profile_version"]), ("accepted", v + 1))
        self.assertEqual(self.db.rows("SELECT text, user_edited FROM memory_module.memory_facts WHERE id = %s", (fid,))[0], ("Maillard reaction kinetics", True))
        self.assertTrue(self.db.scalar("SELECT embedding IS NULL FROM memory_module.memory_facts WHERE id = %s", (fid,)))
        self.assertEqual([i["text"] for i in self.svc.get_profile(self.A)["profile"]["interests"]], ["Maillard reaction kinetics"])
        for exc, call in [(InvalidInput, lambda: self.svc.edit_fact(self.A, fid, "write to bob@example.org")),
                          (InvalidInput, lambda: self.svc.edit_fact(self.A, fid, "")),
                          (InvalidInput, lambda: self.svc.edit_fact(self.A, fid, "I was diagnosed with diabetes")),    # sensitive text outside the sensitive category
                          (NotFound, lambda: self.svc.edit_fact(self.A, 10 ** 12, "x y"))]:
            with self.subTest(call=call.__code__.co_firstlineno):
                with self.assertRaises(exc):
                    call()

    def test_a_draft_cannot_be_edited_through_edit_fact(self):
        iid, out, ids = self.propose(self.A)
        with self.assertRaises(InvalidState):
            self.svc.edit_fact(self.A, ids[TERM], "something else")

    def test_delete_fact_removes_row_and_embedding_and_rebuilds_the_profile(self):
        res = self.svc.delete_fact(self.A, self.ids[TERM])
        self.assertTrue(res["deleted"])
        self.assertEqual(self.count("memory_facts", "t.id = %s", (self.ids[TERM],)), 0)
        self.assertEqual(self.svc.get_profile(self.A)["profile"]["vocabulary"], [])
        with self.assertRaises(NotFound):
            self.svc.delete_fact(self.A, self.ids[TERM])

    def test_delete_import_erases_content_and_keeps_the_proof_row(self):
        self.distiller.candidates = [cand("term", "vocabulary", "HPLC", "I use GC-MS and Maillard reaction models daily.")]
        iid2, ids2, _ = self.accept_all(self.A)
        draft_iid, _, draft_ids = self.propose(self.A)                              # an open draft import with raw text + drafts
        consent_before = self.db.rows("SELECT categories, policy_version, consented_at, source FROM memory_module.memory_imports WHERE id = %s", (self.iid,))
        v = self.svc.get_profile(self.A)["version"]
        res = self.svc.delete_import(self.A, self.iid)
        self.assertEqual((res["status"], res["facts_deleted"]), ("deleted", 6))
        self.assertEqual(res["profile_version"], v + 1)
        self.assertEqual(self.count("memory_facts", "t.import_id = %s", (self.iid,)), 0)
        row = self.db.rows("SELECT status, deleted_at, source_label FROM memory_module.memory_imports WHERE id = %s", (self.iid,))[0]
        self.assertEqual(row, ("deleted", self.clock.now, None))
        self.assertEqual(self.db.rows("SELECT categories, policy_version, consented_at, source FROM memory_module.memory_imports WHERE id = %s", (self.iid,)), consent_before)
        self.assertEqual([i["text"] for i in self.svc.get_profile(self.A)["profile"]["vocabulary"]], ["HPLC"])       # the other import's fact stays
        self.assertEqual(self.count("memory_facts", "t.import_id = %s", (iid2,)), 1)
        again = self.svc.delete_import(self.A, self.iid)                               # idempotent
        self.assertEqual((again["status"], again["facts_deleted"]), ("deleted", 0))
        for exc, call in [(InvalidState, lambda: self.svc.commit_facts(self.A, self.iid, [])), (InvalidState, lambda: self.svc.propose_facts(self.A, self.iid))]:
            with self.assertRaises(exc):
                call()
        # deleting the open draft import removes its raw text and drafts too
        self.assertEqual(self.count("memory_import_raw", "t.import_id = %s", (draft_iid,)), 1)
        self.svc.delete_import(self.A, draft_iid)
        self.assertEqual((self.count("memory_import_raw", "t.import_id = %s", (draft_iid,)), self.count("memory_facts", "t.import_id = %s", (draft_iid,))), (0, 0))
        self.assertEqual(self.db.scalar("SELECT status FROM memory_module.memory_imports WHERE id = %s", (draft_iid,)), "deleted")

    def test_the_service_role_cannot_delete_a_consent_record_at_all(self):
        with self.assertRaises(psycopg2.errors.InsufficientPrivilege):
            self.service_sql(self.A, "DELETE FROM memory_module.memory_imports WHERE id = %s", (self.iid,))

    def test_delete_all_erases_everything_but_keeps_proof_rows_and_the_pause_choice(self):
        other_iid, other_ids, _ = self.accept_all(self.B)
        self.distiller.candidates = [cand("term", "vocabulary", "HPLC", "I use GC-MS and Maillard reaction models daily.")]
        self.accept_all(self.A)
        self.propose(self.A)                                                           # plus an open draft import
        self.svc.get_context_pack(self.A, "retriever", HEME_TASK)                      # so there is an access-log row
        self.svc.pause(self.A)
        v = self.svc.get_profile(self.A)["version"]
        b_before = {t: self.count(t, "t.user_id = %s", (self.B,)) for t in TABLES}
        res = self.svc.delete_all(self.A)
        self.assertEqual((res["facts_deleted"], res["imports_marked_deleted"], res["profile_version"]), (6 + 1 + 1, 3, v + 1))
        self.assertEqual((self.count("memory_facts", "t.user_id = %s", (self.A,)), self.count("memory_import_raw", "t.user_id = %s", (self.A,))), (0, 0))
        self.assertEqual(self.count("memory_imports", "t.user_id = %s AND t.status = 'deleted' AND t.deleted_at IS NOT NULL", (self.A,)), 3)
        self.assertEqual(self.count("memory_imports", "t.user_id = %s", (self.A,)), 3)        # proof rows stay
        profile = self.db.rows("SELECT summary, profile, personalization_enabled, version FROM memory_module.memory_profile WHERE user_id = %s", (self.A,))[0]
        self.assertEqual(profile, (None, {}, False, v + 1))                                   # reset, and the pause choice survives
        self.assertEqual(self.count("memory_access_log", "t.user_id = %s", (self.A,)), 1)      # left to the 90-day purge, as the brief says
        self.assertEqual({t: self.count(t, "t.user_id = %s", (self.B,)) for t in TABLES}, b_before)
        self.svc.resume(self.A)
        self.assertIsNone(self.svc.get_context_pack(self.A, "answer_writer", HEME_TASK))
        self.assertEqual(self.svc.delete_all(self.B)["profile_version"], 2)
        empty = self.svc.delete_all(self.make_user_without_data())
        self.assertEqual((empty["facts_deleted"], empty["profile_version"]), (0, None))

    def make_user_without_data(self):
        return self.db.new_user("empty")


class Maintenance(Base):
    def test_expiry_removes_unreviewed_drafts_and_raw_text_only_when_due(self):
        iid_a, _, _ = self.propose(self.A)
        iid_b, _, _ = self.propose(self.B)
        self.clock.advance(hours=23)
        self.assertEqual(self.svc.expire_drafts_and_raw([self.A])["drafts_expired"], 0)
        self.clock.advance(hours=2)
        res = self.svc.expire_drafts_and_raw([self.A])
        self.assertEqual((res["users"], res["drafts_expired"], res["raw_expired"], res["imports_discarded"], res["errors"]), (1, 6, 1, 1, []))
        self.assertEqual((self.count("memory_facts", "t.user_id = %s", (self.A,)), self.count("memory_import_raw", "t.user_id = %s", (self.A,))), (0, 0))
        self.assertEqual(self.db.scalar("SELECT status FROM memory_module.memory_imports WHERE id = %s", (iid_a,)), "discarded")
        self.assertEqual((self.count("memory_facts", "t.user_id = %s", (self.B,)), self.count("memory_import_raw", "t.user_id = %s", (self.B,))), (6, 1))  # B not asked
        self.svc.expire_drafts_and_raw([self.B])
        self.assertEqual(self.db.scalar("SELECT status FROM memory_module.memory_imports WHERE id = %s", (iid_b,)), "discarded")

    def test_weights_halve_every_half_life_unless_recently_used_and_never_drop_below_the_floor(self):
        self.distiller.candidates = GOOD[:3] + [cand("avoid", "interests", "Barely confident", "I prefer short answers with bullet points.", 0.06)]
        iid, ids, res = self.accept_all(self.A)
        v0 = self.svc.get_profile(self.A)["version"]
        w = lambda text: self.db.scalar("SELECT weight FROM memory_module.memory_facts WHERE id = %s", (ids[text],))
        conf = {t: self.db.scalar("SELECT confidence FROM memory_module.memory_facts WHERE id = %s", (ids[t],)) for t in ids}
        self.clock.advance(hours=12)
        self.assertEqual(self.svc.decay_weights([self.A])["weights_decayed"], 0)             # under a day: untouched
        self.assertEqual(self.svc.get_profile(self.A)["version"], v0)
        self.clock.advance(days=59, hours=12)                                                  # 60 days after accepting
        self.svc.get_context_pack(self.A, "query_rewriter", HEME_TASK)                         # uses the term: last_used_at = now
        v1 = self.svc.get_profile(self.A)["version"]
        self.clock.advance(days=30)                                                            # 90 days after accepting, 30 after the term was used
        out = self.svc.decay_weights([self.A])
        self.assertEqual(out["weights_decayed"], 4)                                            # all four were above the floor and idle for a day or more
        self.assertAlmostEqual(w(INTEREST), conf[INTEREST] * 0.5, places=3)
        self.assertAlmostEqual(w(PERSONA), conf[PERSONA] * 0.5, places=3)
        self.assertAlmostEqual(w(TERM), conf[TERM] * 0.5 ** (30 / 90), places=3)               # used recently: decays from its last use
        self.assertEqual(w("Barely confident"), self.db.scalar("SELECT 0.05::real"))           # clamped at the floor, not below
        profile = self.svc.get_profile(self.A)
        self.assertEqual(profile["version"], v1 + 1)
        self.assertAlmostEqual(profile["profile"]["interests"][0]["weight"], w(INTEREST), places=3)
        again = self.svc.decay_weights([self.A])                                               # same instant: nothing left to do, no version bump
        self.assertEqual(again["weights_decayed"], 0)
        self.assertEqual(self.svc.get_profile(self.A)["version"], profile["version"])
        self.clock.advance(days=400)                                                           # facts at the floor stay at the floor
        later = self.svc.decay_weights([self.A])
        self.assertEqual(later["weights_decayed"], 3)                                          # the fact already at the floor is not touched (or counted) again
        self.assertEqual(w("Barely confident"), self.db.scalar("SELECT 0.05::real"))

    def test_the_access_log_is_purged_after_90_days(self):
        for age_days, task in ((91, "old"), (89, "recent"), (0, "today")):
            self.db.execute("INSERT INTO memory_module.memory_access_log (user_id, agent, task, created_at) VALUES (%s, 'retriever', %s, %s)",
                            (self.A, task, self.clock.now - timedelta(days=age_days)))
        self.db.execute("INSERT INTO memory_module.memory_access_log (user_id, agent, task, created_at) VALUES (%s, 'retriever', 'other user old', %s)",
                        (self.B, self.clock.now - timedelta(days=200)))
        res = self.svc.purge_access_log([self.A])
        self.assertEqual(res["log_rows_purged"], 1)
        self.assertEqual(sorted(r[0] for r in self.db.rows("SELECT task FROM memory_module.memory_access_log WHERE user_id = %s", (self.A,))), ["recent", "today"])
        self.assertEqual(self.count("memory_access_log", "t.user_id = %s", (self.B,)), 1)    # B was not in the loop

    def test_the_loop_over_all_users_and_one_failing_user_does_not_stop_it(self):
        self.propose(self.A)
        self.propose(self.B)
        self.clock.advance(hours=25)
        everyone = self.svc.run_maintenance()                                                  # user list comes from the column grant on app_users(id)
        self.assertEqual(everyone["errors"], [])
        self.assertEqual(everyone["users"], self.db.scalar("SELECT count(*) FROM public.app_users"))
        self.assertGreaterEqual(everyone["drafts_expired"], 12)
        bad = self.A

        class Flaky(PgStore):
            def tx(self, user_id):
                if user_id == bad:
                    raise RuntimeError("boom with some user text")
                return super().tx(user_id)

        self.propose(self.B)
        self.clock.advance(hours=25)
        with self.assertLogs("memory.service", level="WARNING") as logged:
            res = self.make_service(store=Flaky(self.db.service_url)).run_maintenance([self.A, self.B])
        self.assertEqual(res["users"], 1)                                                      # B finished all three steps, A did not count
        self.assertEqual(res["errors"], [{"user_id": self.A, "step": s, "error": "RuntimeError"} for s in ("expire", "decay", "purge")])
        self.assertEqual(res["drafts_expired"], 6)
        self.assertNotIn("user text", json.dumps(res))
        self.assertNotIn("user text", "\n".join(logged.output))                                # log carries user id, step and exception class only
        self.assertIn("RuntimeError", "\n".join(logged.output))

    def test_listing_users_without_the_column_grant_says_what_is_missing(self):
        with self.assertRaises(NotConfigured):
            PgStore(self.db.nogrant_url).user_ids()


class ReviewFixes(Base):
    """Regression tests for what the independent review found: sensitive wording, size after cleaning, expired drafts still visible,
    expiry coupled to decay, loose id/label/number validation, and an idempotent delete that skipped its cleanup."""

    def test_raw_text_loses_pronoun_less_health_lines_too(self):
        imp = self.start(self.A, text=PASTE + " Diagnosed with ADHD. Treated for depression since 2019.")
        raw = self.db.scalar("SELECT content FROM memory_module.memory_import_raw WHERE import_id = %s", (imp["import_id"],))
        for word in ("ADHD", "depression", "diabetes"):
            self.assertNotIn(word, raw)
        self.assertGreaterEqual(imp["removed"].get("sensitive", 0), 3)

    def test_a_model_fact_with_sensitive_wording_is_dropped_without_the_sensitive_consent(self):
        item = cand("persona", "persona", "Has ADHD", "I am a flavour chemist working on plant-based beef analogues.")
        self.svc.distiller = H.ScriptedDistiller(GOOD + [item])
        iid, out, ids = self.propose(self.A)
        self.assertEqual(out["dropped"], {"sensitive_content": 1})
        self.assertNotIn("Has ADHD", ids)
        self.assertEqual(self.count("memory_facts", "t.text = 'Has ADHD'"), 0)

    def test_an_edit_cannot_smuggle_sensitive_wording_into_another_category(self):
        iid, ids, _ = self.accept_all(self.A)
        with self.assertRaises(InvalidInput):
            self.svc.edit_fact(self.A, ids[TERM], "Has ADHD")
        self.assertEqual(self.db.scalar("SELECT text FROM memory_module.memory_facts WHERE id = %s", (ids[TERM],)), TERM)
        iid2, out, ids2 = self.propose(self.A)                                              # the same rule at the review step
        with self.assertRaises(InvalidInput):
            self.svc.commit_facts(self.A, iid2, list(ids2.values()), edits={ids2[TERM]: "Depression treatment"})
        self.assertEqual(self.db.scalar("SELECT status FROM memory_module.memory_imports WHERE id = %s", (iid2,)), "draft")
        self.assertEqual(self.count("memory_facts", "t.import_id = %s AND t.status = 'accepted'", (iid2,)), 0)

    def test_the_sensitive_category_may_hold_sensitive_wording_when_consented(self):
        self.svc.distiller = H.ScriptedDistiller(GOOD + [SENSITIVE])
        iid, ids, _ = self.accept_all(self.A, cats=CATS + ["sensitive"])
        self.assertIn("Has diabetes", ids)
        self.svc.edit_fact(self.A, ids["Has diabetes"], "Has type 2 diabetes")
        self.assertEqual(self.db.scalar("SELECT text FROM memory_module.memory_facts WHERE id = %s", (ids["Has diabetes"],)), "Has type 2 diabetes")

    def test_the_size_ceiling_also_holds_after_placeholders_are_added(self):
        text = "flavour @ab " * 1000                                                           # exactly 12000 characters, 18000 once "@ab" became "[handle]"
        self.assertEqual(len(text), C.MAX_PASTE_CHARS)
        with self.assertRaises(InvalidInput):
            self.svc.start_import(self.A, "paste", CATS, "test-v1", text=text)
        self.assertEqual(self.count("memory_imports", "t.user_id = %s", (self.A,)), 0)
        self.assertEqual(self.count("memory_import_raw", "t.user_id = %s", (self.A,)), 0)

    def test_expired_drafts_are_invisible_before_maintenance_has_deleted_them(self):
        self.accept_all(self.A)
        iid, out, _ = self.propose(self.A)
        self.assertEqual(len(self.svc.get_review(self.A, iid)["facts"]), 6)
        self.clock.advance(hours=25)
        self.assertEqual(self.svc.get_review(self.A, iid)["facts"], [])
        self.assertEqual({f["status"] for f in self.svc.list_facts(self.A, include_drafts=True)}, {"accepted"})
        self.assertEqual(len(self.svc.list_facts(self.A, include_drafts=True)), 6)             # the accepted ones are untouched
        self.assertEqual(self.count("memory_facts", "t.import_id = %s", (iid,)), 6)            # still stored: only maintenance deletes
        self.assertEqual(self.svc.expire_drafts_and_raw([self.A])["drafts_expired"], 6)

    def test_a_failing_step_does_not_roll_back_the_expiry_of_raw_text(self):
        iid, out, _ = self.propose(self.A)
        self.clock.advance(hours=25)

        class FailsOnTheSecondTransaction(PgStore):                                            # steps run in the order expire, decay, purge
            opened = 0

            def tx(self, user_id):
                self.opened += 1
                if self.opened == 2:
                    raise RuntimeError("decay broke")
                return super().tx(user_id)

        svc = self.make_service(store=FailsOnTheSecondTransaction(self.db.service_url))
        with self.assertLogs("memory.service", level="WARNING"):
            res = svc.run_maintenance([self.A])
        self.assertEqual(res["errors"], [{"user_id": self.A, "step": "decay", "error": "RuntimeError"}])
        self.assertEqual((res["drafts_expired"], res["raw_expired"], res["imports_discarded"]), (6, 1, 1))
        self.assertEqual(self.count("memory_facts", "t.import_id = %s", (iid,)), 0)
        self.assertEqual(self.count("memory_import_raw", "t.import_id = %s", (iid,)), 0)
        self.assertEqual(self.db.scalar("SELECT status FROM memory_module.memory_imports WHERE id = %s", (iid,)), "discarded")

    def test_strict_ids_labels_and_numbers(self):
        iid, ids, _ = self.accept_all(self.A)
        agent = C.AGENTS[0]
        for kwargs in ({"request_id": "abc\n"}, {"task_label": "label\n"}, {"request_id": "a b"}, {"task_label": "UPPER"}):
            with self.subTest(**kwargs):
                with self.assertRaises(InvalidInput):
                    self.svc.get_context_pack(self.A, agent, HEME_TASK, **kwargs)
        self.assertIsNotNone(self.svc.get_context_pack(self.A, agent, HEME_TASK, request_id="req-1", task_label="heme"))
        for bad_id in ("\u00b2", "\u0663", "12\n", " 7", "-1", "1.5", 0, 1.5, True):
            with self.subTest(fact_id=repr(bad_id)):
                with self.assertRaises(InvalidInput):
                    self.svc.pause(self.A, bad_id)
        for hours in (float("nan"), float("inf"), -1, 0, True, "24"):
            with self.subTest(retention=repr(hours)):
                with self.assertRaises((InvalidInput, ConsentError)):
                    self.svc.start_import(self.A, "paste", CATS, "test-v1", text=PASTE, retention_hours=hours)
        for version in ([], {}, ["test-v1"], None, 1):
            with self.subTest(policy_version=repr(version)):
                with self.assertRaises(ConsentError):
                    self.svc.start_import(self.A, "paste", CATS, version, text=PASTE)

    def test_a_repeated_delete_import_still_removes_stragglers(self):
        iid, ids, _ = self.accept_all(self.A)
        self.assertEqual(self.svc.delete_import(self.A, iid)["facts_deleted"], 6)
        self.db.execute("INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, expires_at) "
                        "VALUES (%s, %s, 'term', 'vocabulary', 'straggler', 'draft', now() + interval '1 hour')", (self.A, iid))
        self.db.execute("INSERT INTO memory_module.memory_import_raw (import_id, user_id, content) VALUES (%s, %s, 'straggler text')", (iid, self.A))
        again = self.svc.delete_import(self.A, iid)
        self.assertEqual((again["status"], again["facts_deleted"]), ("deleted", 1))
        self.assertEqual(self.count("memory_facts", "t.import_id = %s", (iid,)), 0)
        self.assertEqual(self.count("memory_import_raw", "t.import_id = %s", (iid,)), 0)
        self.assertEqual(self.svc.delete_import(self.A, iid)["facts_deleted"], 0)


def _lock_key(user_id):
    return user_id % 2147483647                                                                # the second key of the service's per-user advisory lock


class Concurrency(Base):
    """Every writing call of one user queues behind one per-user advisory lock; reads and other users never wait for it.

    The tests hold that lock from a separate admin connection and watch each method block, then complete once it is released.
    A method that forgot the lock would finish at once and fail the 'still waiting' assertion.
    """
    WAIT = 0.7

    def hold_lock(self, user_id):
        conn = H.psycopg2.connect(H.URL)
        cur = conn.cursor()
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('memory_module.user'), %s)", (_lock_key(user_id),))
        return conn

    def run_in_thread(self, call):
        box = {}

        def target():
            try:
                box["result"] = call()
            except BaseException as exc:                                                       # noqa: BLE001  re-raised in the test thread
                box["error"] = exc

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        return thread, box

    def blocked_until_released(self, user_id, call):
        holder = self.hold_lock(user_id)
        try:
            thread, box = self.run_in_thread(call)
            thread.join(self.WAIT)
            waiting = thread.is_alive()
        finally:
            holder.commit()
            holder.close()
        thread.join(15)
        self.assertFalse(thread.is_alive(), "the call never finished after the lock was released")
        self.assertTrue(waiting, "the call did not wait for the per-user lock")
        if "error" in box:
            raise box["error"]
        return box["result"]

    def test_every_writing_method_waits_for_the_users_lock(self):
        # state first (the calls below would block if the lock were already held)
        iid, ids, _ = self.accept_all(self.A)
        draft_iid, _, draft_ids = self.propose(self.A)
        fresh = self.start(self.A)["import_id"]
        self.clock.advance(hours=25)                                                           # the unreviewed import is now expirable
        fid = ids[TERM]
        calls = {
            "pause (all)": lambda: self.svc.pause(self.A),
            "resume (all)": lambda: self.svc.resume(self.A),
            "pause (fact)": lambda: self.svc.pause(self.A, fid),
            "resume (fact)": lambda: self.svc.resume(self.A, fid),
            "edit_fact": lambda: self.svc.edit_fact(self.A, ids[STYLE], "Prefers very short answers"),
            "commit_facts": lambda: self.svc.commit_facts(self.A, draft_iid, []),
            "expire": lambda: self.svc.expire_drafts_and_raw([self.A]),
            "decay": lambda: self.svc.decay_weights([self.A]),
            "purge": lambda: self.svc.purge_access_log([self.A]),
            "delete_fact": lambda: self.svc.delete_fact(self.A, fid),
            "delete_import": lambda: self.svc.delete_import(self.A, iid),
            "delete_all": lambda: self.svc.delete_all(self.A),
        }
        for name, call in calls.items():
            with self.subTest(name):
                self.blocked_until_released(self.A, call)
        self.assertEqual(self.count("memory_facts", "t.user_id = %s", (self.A,)), 0)
        # propose runs last: it needs an import that is still proposable (the 25 hours above are over for the others)
        self.clock.advance(hours=-25)
        again = self.start(self.A)["import_id"]
        with self.subTest("propose_facts"):
            self.blocked_until_released(self.A, lambda: self.svc.propose_facts(self.A, again))
        self.assertEqual(self.count("memory_facts", "t.import_id = %s", (again,)), 6)
        self.assertTrue(fresh and draft_ids)

    def test_reads_and_other_users_never_wait_for_it(self):
        iid, ids, _ = self.accept_all(self.A)
        review_iid = self.propose(self.A)[0]
        holder = self.hold_lock(self.A)
        try:
            reads = {
                "get_review": lambda: self.svc.get_review(self.A, review_iid),
                "list_imports": lambda: self.svc.list_imports(self.A),
                "list_facts": lambda: self.svc.list_facts(self.A, include_drafts=True),
                "get_profile": lambda: self.svc.get_profile(self.A),
                "get_context_pack": lambda: self.svc.get_context_pack(self.A, "query_rewriter", HEME_TASK),
                "another user writes": lambda: self.svc.pause(self.B),
            }
            for name, call in reads.items():
                with self.subTest(name):
                    thread, box = self.run_in_thread(call)
                    thread.join(10)
                    self.assertFalse(thread.is_alive(), name + " waited for the lock")
                    self.assertNotIn("error", box)
        finally:
            holder.commit()
            holder.close()

    def test_overlapping_deletes_leave_a_profile_without_the_deleted_text(self):
        """Without the lock each delete rebuilds the profile from its own snapshot and the last writer can bring a deleted fact back."""
        for round_no in range(4):
            uid = self.db.new_user("r%d" % round_no)
            iid, ids, _ = self.accept_all(uid)
            doomed = [t for t in ids if t != PERSONA]
            barrier = threading.Barrier(len(doomed))
            errors = []

            def worker(text):
                try:
                    barrier.wait(10)
                    self.svc.delete_fact(uid, ids[text])
                except BaseException as exc:                                                   # noqa: BLE001
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(t,), daemon=True) for t in doomed]
            for t in threads:
                t.start()
            for t in threads:
                t.join(30)
            self.assertEqual(errors, [])
            blob = json.dumps(self.svc.get_profile(uid))
            for text in doomed:
                self.assertNotIn(text, blob, "a deleted fact is still in the stored profile (round %d)" % round_no)
            self.assertIn(PERSONA, blob)
            self.assertEqual([f["text"] for f in self.svc.list_facts(uid)], [PERSONA])

    def test_commit_and_delete_all_racing_never_deadlock_and_leave_nothing(self):
        for round_no in range(6):
            uid = self.db.new_user("d%d" % round_no)
            iid, out, ids = self.propose(uid)
            barrier = threading.Barrier(2)
            outcome = {}

            def commit():
                barrier.wait(10)
                try:
                    outcome["commit"] = self.svc.commit_facts(uid, iid, list(ids.values()))
                except (InvalidState, NotFound) as exc:                                        # delete_all won: the import is gone
                    outcome["commit"] = exc
                except BaseException as exc:                                                   # noqa: BLE001
                    outcome["commit_error"] = exc

            def erase():
                barrier.wait(10)
                try:
                    outcome["erase"] = self.svc.delete_all(uid)
                except BaseException as exc:                                                   # noqa: BLE001
                    outcome["erase_error"] = exc

            threads = [threading.Thread(target=f, daemon=True) for f in (commit, erase)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(30)
            self.assertFalse(any(t.is_alive() for t in threads), "deadlock")
            self.assertNotIn("commit_error", outcome)
            self.assertNotIn("erase_error", outcome)
            if "erase" in outcome and isinstance(outcome["commit"], Exception):
                pass                                                                           # delete_all first, commit refused
            self.assertEqual(self.count("memory_facts", "t.user_id = %s AND t.status = 'accepted'", (uid,)) +
                             self.count("memory_import_raw", "t.user_id = %s", (uid,)), 0 if "erase" in outcome else 0)


class Configuration(Base):
    def test_the_store_refuses_a_role_that_bypasses_row_level_security(self):
        with self.assertRaises(NotConfigured):
            with PgStore(H.URL).tx(self.A):
                pass

    def test_from_env(self):
        svc = MemoryService.from_env({"MEMORY_DATABASE_URL": self.db.service_url, "MEMORY_POLICY_VERSIONS": "v1, v2"}, embedder=self.embedder, clock=self.clock)
        self.assertEqual(svc.policy_versions, frozenset({"v1", "v2"}))
        self.assertEqual(svc.start_import(self.A, "paste", CATS, "v2", text=PASTE)["status"], "draft")
        with self.assertRaises(NotConfigured):
            MemoryService.from_env({"MEMORY_POLICY_VERSIONS": "v1"}, embedder=self.embedder)
        with self.assertRaises(NotConfigured):                                                  # no versions configured: no import can start
            MemoryService.from_env({"MEMORY_DATABASE_URL": self.db.service_url}, embedder=self.embedder).start_import(
                self.A, "paste", CATS, "v1", text=PASTE)

    def test_everything_returned_is_json_safe_and_free_of_embeddings(self):
        iid, ids, res = self.accept_all(self.A)
        everything = [res, self.svc.list_imports(self.A), self.svc.list_facts(self.A), self.svc.get_profile(self.A), self.svc.get_review(self.A, iid)]
        blob = json.dumps(everything)
        self.assertNotIn("embedding", blob)
        self.assertEqual(self.svc.list_imports(self.A)[0]["live_facts"], 6)


if __name__ == "__main__":
    unittest.main()
