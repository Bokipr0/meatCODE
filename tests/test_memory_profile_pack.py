# Last updated: 2026-12-12 15:16 UTC · Claude (Sonnet 5.5) · NEW — unit tests for profile building and per-agent context packs (pure functions). No database, no network.
"""Run from the repo root:  python3 -m unittest tests.test_memory_profile_pack -v"""
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from memory import constants as C  # noqa: E402
from memory.profile import build_profile, make_summary, slice_pack  # noqa: E402

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
_next = iter(range(1, 10_000))


def fact(kind, category, text, weight=0.5, **extra):
    return dict({"id": next(_next), "import_id": "11111111-1111-1111-1111-111111111111", "kind": kind, "category": category, "text": text,
                 "weight": weight, "confidence": 0.9, "accepted_at": NOW, "graph_entity_ids": []}, **extra)


PERSONA = fact("persona", "persona", "Flavour chemist")
PERSONA2 = fact("persona", "persona", "Works on cultivated fat", 0.4)
INTEREST = fact("interest", "interests", "Maillard models", 0.9)
INTEREST2 = fact("interest", "interests", "Heme proteins", 0.3)
SETTLED = fact("avoid", "interests", "Basics of Maillard")
TERM = fact("term", "vocabulary", "GC-MS", 0.8, graph_entity_ids=["GC-MS", "Gas chromatography"])
STYLE = fact("style", "style", "Short answers")
NOSTYLE = fact("avoid", "style", "No analogies")
SNIP = fact("snippet", "interests", "Tracks heme stability")
SENS = fact("persona", "sensitive", "Has diabetes")
ALL = [PERSONA, PERSONA2, INTEREST, INTEREST2, SETTLED, TERM, STYLE, NOSTYLE, SNIP, SENS]


class Profile(unittest.TestCase):
    def test_profile_groups_ranks_and_counts(self):
        summary, profile = build_profile(ALL)
        self.assertEqual(summary, "Flavour chemist. Works on cultivated fat.")
        self.assertEqual([i["text"] for i in profile["interests"]], ["Maillard models", "Heme proteins"])         # by weight, highest first
        self.assertEqual([i["text"] for i in profile["settled"]], ["Basics of Maillard"])
        self.assertEqual([(i["text"], i["avoid"]) for i in profile["style"]], [("Short answers", False), ("No analogies", True)])
        self.assertEqual(profile["vocabulary"][0]["entities"], ["GC-MS", "Gas chromatography"])
        self.assertEqual(profile["counts"], {"facts": 10, "snippets": 1, "sensitive": 1})

    def test_sensitive_facts_are_not_in_the_stored_profile_or_summary(self):
        summary, profile = build_profile(ALL)
        self.assertNotIn("diabetes", (summary + json.dumps(profile)).lower())

    def test_json_safe_and_empty_input(self):
        json.dumps(build_profile(ALL))
        self.assertEqual(build_profile([])[0], None)
        self.assertEqual(build_profile([])[1]["counts"], {"facts": 0, "snippets": 0, "sensitive": 0})

    def test_summary_is_short_and_cut_at_a_word(self):
        out = make_summary(["word " * 200], limit=50)
        self.assertLessEqual(len(out), 51)
        self.assertTrue(out.endswith("…"))
        self.assertIsNone(make_summary(["", "  "]))


class Packs(unittest.TestCase):
    def pack(self, agent, facts=ALL, **kw):
        return slice_pack(agent, facts, profile_version=3, summary=kw.pop("summary", "Flavour chemist."), **kw)

    def test_each_agent_sees_only_its_own_slice(self):
        qr = self.pack("query_rewriter")
        self.assertEqual(set(qr), {"origin", "agent", "profile_version", "terms", "fact_ids"})
        self.assertEqual([t["text"] for t in qr["terms"]], ["GC-MS"])
        rt = self.pack("retriever")
        self.assertEqual(set(rt), {"origin", "agent", "profile_version", "interests", "settled", "fact_ids"})
        self.assertEqual([t["text"] for t in rt["interests"]], ["Maillard models", "Heme proteins"])
        self.assertTrue(all("weight" in t for t in rt["interests"] + rt["settled"]))                                # weights are for RE-RANKING only
        aw = self.pack("answer_writer", snippets=[dict(SNIP, similarity=0.8)])
        self.assertEqual(set(aw), {"origin", "agent", "profile_version", "summary", "style", "snippets", "sensitive", "fact_ids"})
        self.assertEqual((aw["origin"], aw["profile_version"]), ("user_memory", 3))

    def test_sensitive_only_reaches_the_answer_writer(self):
        for agent in ("query_rewriter", "retriever"):
            self.assertNotIn("diabetes", json.dumps(self.pack(agent)).lower())
        aw = self.pack("answer_writer")
        self.assertEqual([t["text"] for t in aw["sensitive"]], ["Has diabetes"])
        self.assertIn(SENS["id"], aw["fact_ids"])
        self.assertNotIn(SENS["id"], self.pack("retriever")["fact_ids"] + self.pack("query_rewriter")["fact_ids"])

    def test_snippets_need_the_similarity_floor_and_never_come_from_the_sensitive_category(self):
        low, ok = dict(SNIP, id=900, similarity=C.MIN_SNIPPET_SIMILARITY - 0.01), dict(SNIP, id=901, similarity=C.MIN_SNIPPET_SIMILARITY)
        sens = dict(SNIP, id=902, category="sensitive", similarity=0.99)
        got = self.pack("answer_writer", snippets=[sens, ok, low])["snippets"]
        self.assertEqual([s["id"] for s in got], [901])
        self.assertEqual(self.pack("answer_writer", snippets=[ok], min_similarity=0.95)["snippets"], [])
        many = [dict(SNIP, id=1000 + i, similarity=0.9) for i in range(10)]
        self.assertEqual(len(self.pack("answer_writer", snippets=many)["snippets"]), C.PACK_MAX_SNIPPETS)

    def test_nothing_to_personalise_with_means_no_pack(self):
        self.assertIsNone(self.pack("query_rewriter", [INTEREST]))
        self.assertIsNone(self.pack("retriever", [TERM]))
        self.assertIsNone(self.pack("answer_writer", [TERM], summary=None))
        self.assertIsNone(self.pack("retriever", []))

    def test_limits_and_fact_ids(self):
        terms = [fact("term", "vocabulary", f"term {i}", i / 100) for i in range(C.PACK_MAX_TERMS + 5)]
        pack = self.pack("query_rewriter", terms)
        self.assertEqual(len(pack["terms"]), C.PACK_MAX_TERMS)
        self.assertEqual(pack["terms"][0]["text"], f"term {C.PACK_MAX_TERMS + 4}")                                 # highest weight first
        self.assertEqual(pack["fact_ids"], sorted(set(pack["fact_ids"])))

    def test_unknown_agent_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            slice_pack("admin", ALL, profile_version=1)

    def test_packs_are_json_safe(self):
        for agent in C.AGENTS:
            json.dumps(self.pack(agent, snippets=[dict(SNIP, similarity=0.7)]))


if __name__ == "__main__":
    unittest.main()
