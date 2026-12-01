"""'Show me people who work for Givaudan' (Lior, 1 Dec 2026): the Ecosystem must list the people at a named organisation.

Server half: the request reading carries the organisation. Page half: checked in a browser when this was built (the
real page against directory rows from Neon); here we only pin that the page still routes every request through the
organisation reader and lists from EVERY loaded person, so the behaviour cannot be dropped by accident.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))
import ecosystem  # noqa: E402


class IntentOrgTests(unittest.TestCase):
    def test_prompt_asks_for_the_organisation(self):
        prompt = ecosystem.build_prompt("Show me people who work for Givaudan", None)
        self.assertIn('"org"', prompt)
        self.assertIn("Givaudan", prompt)

    def test_reading_returns_the_organisation_as_plain_text(self):
        reading = ecosystem.read_intent({"text": "Show me people who work for Givaudan"},
                                        lambda prompt: '{"intent": "explore", "topics": [], "org": " <b>Givaudan</b> SA. "}')
        self.assertEqual(reading["org"], "b Givaudan /b SA")
        self.assertEqual(reading["intent"], "explore")

    def test_no_organisation_is_an_empty_string_and_junk_is_dropped(self):
        for raw in ('{"intent": "collaborate"}', '{"intent": "collaborate", "org": null}', '{"intent": "explore", "org": 7}'):
            self.assertEqual(ecosystem.read_intent({"text": "beany pea patty"}, lambda prompt, raw=raw: raw)["org"], "")
        self.assertEqual(len(ecosystem.clean_org_name("x" * 500)), 120)

    def test_previous_organisation_is_passed_on_for_refinements(self):
        prompt = ecosystem.build_prompt("only Europe", ecosystem._clean_prev({"intent": "explore", "org": "Givaudan"}))
        self.assertIn('"org": "Givaudan"', prompt)


class PageWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "app", "modules", "ecosystem.html"), encoding="utf-8") as handle:
            cls.page = handle.read()

    def test_every_request_goes_through_the_organisation_reader(self):
        ask = self.page[self.page.index("async function ask(text,force){"):]
        ask = ask[:ask.index("\n}\n")]
        self.assertIn("applyOrg(r,text,prev&&prev.r)", ask)
        self.assertLess(ask.index("applyOrg("), ask.index("rerank(t"))

    def test_organisation_lists_come_from_everyone_not_only_people_with_papers(self):
        rank = self.page[self.page.index("function rank(r){"):]
        rank = rank[:rank.index("\nfunction why(")]
        org_branch = rank[rank.index("if(r.org&&r.entity!=='organizations'){"):rank.index("const rows=LINKED.filter")]
        self.assertIn("orgMember(e,r)", org_branch)
        self.assertIn("EXPERTS.map", org_branch)
        self.assertNotIn("LINKED", org_branch)

    def test_the_ai_reading_passes_the_organisation_through(self):
        self.assertIn("org:typeof r.org==='string'?r.org.slice(0,120):''", self.page)
        self.assertIn("data-orgrows", self.page)
        self.assertIn("orgs:Array.isArray(r.orgs)", self.page)          # the names the server chose from the database
        self.assertIn("data-orgcc", self.page)                          # the country chooser of an organisation list


if __name__ == "__main__":
    unittest.main()
