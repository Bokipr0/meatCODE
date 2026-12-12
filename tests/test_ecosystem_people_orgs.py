"""Which organisations a people request means (server/ecosystem_people_orgs.py) — Lior, 1 Dec 2026:
"GFI" must also bring GFI Israel / Europe, a keyword or a misspelling must still find the organisation, a country must
filter, and the small model chooses from the database's own names. The page side was checked in a browser against all
1,157 organisation names of the dev directory when this was built."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))
import ecosystem_organizations as eo  # noqa: E402
import ecosystem_people_orgs as po  # noqa: E402

NAMES = [("GFI", 1), ("The Good Food Institute", 38), ("The Good Food Institute Israel", 11), ("The Good Food Institute Europe", 7),
         ("Good Food Institute Europe", 1), ("The Good Food Institute Brasil", 4), ("Labs by GFI Israel", 1),
         ("Givaudan", 9), ("Givaudan / MISTA", 1), ("Givaudan Sense Colour", 1), ("IFF", 4), ("International Flavors & Fragrances", 2),
         ("Tianjin University", 4), ("Tianjin University of Science and Technology", 33), ("Nestlé", 1), ("Societe des Produits Nestle SA", 6),
         ("Wageningen University & Research", 17), ("Laboratory of Food Chemistry - Wageningen University and Research", 1),
         ("State Key Laboratory of Biological Fermentation Engineering of Beer", 3), ("Korea University", 1), ("Jiangnan University", 88),
         ("Chinese Academy of Sciences", 1), ("Redefine Meat", 73)]


def rows(sql, args):
    return [{"name": name, "n": n} for name, n in NAMES]


class RulesTests(unittest.TestCase):
    def setUp(self):
        self.ix = po.Index(rows("", ()))
        self.ix.topic_words = {"fermentation", "maillard", "aroma"}

    def names(self, text):
        return [self.ix.by_id[i]["name"] for i in po.confident(text, self.ix)]

    def test_an_acronym_brings_the_whole_family(self):
        got = set(self.names("Show me people who work for GFI"))
        self.assertEqual(got, {n for n, _ in NAMES if "Good Food Institute" in n or "GFI" in n})

    def test_a_keyword_of_the_name_is_enough(self):
        self.assertEqual(set(self.names("who works at good food?")), {n for n, _ in NAMES if "Good Food Institute" in n})

    def test_misspellings_still_find_it(self):
        self.assertEqual(set(self.names("people who work for Givudan")), {"Givaudan", "Givaudan / MISTA", "Givaudan Sense Colour"})
        self.assertIn("Wageningen University & Research", self.names("who works at Wagenigen"))

    def test_full_name_includes_regional_offices_but_not_look_alikes(self):
        self.assertEqual(set(self.names("who works at the Good Food Institute")), {n for n, _ in NAMES if "Good Food Institute" in n})
        self.assertEqual(self.names("people at Tianjin University"), ["Tianjin University"])
        self.assertEqual(self.names("people at Chinese Academy of Sciences"), ["Chinese Academy of Sciences"])
        self.assertEqual(self.names("people at Korea University"), ["Korea University"])

    def test_iff_is_also_its_full_name_and_nestle_ignores_the_accent(self):
        self.assertEqual(set(self.names("IFF people")), {"IFF", "International Flavors & Fragrances"})
        self.assertEqual(set(self.names("who works at Nestle")), {"Nestlé", "Societe des Produits Nestle SA"})

    def test_a_place_next_to_a_name_does_not_narrow_the_choice(self):
        self.assertEqual(set(self.names("people at gfi in Israel")), set(self.names("Show me people who work for GFI")))
        self.assertEqual(set(self.names("GFI Israel people")), set(self.names("Show me people who work for GFI")))

    def test_topic_and_everyday_requests_name_no_organisation(self):
        for text in ("people working in fermentation", "Our pea-protein patty tastes beany after grilling",
                     "who works on meat aroma", "who works at universities in Spain", "people from China working on Maillard"):
            self.assertEqual(self.names(text), [], text)

    def test_every_name_finds_itself(self):
        for name, _ in NAMES:
            for phrasing in ("Show me people who work for %s", "who works at %s?", "%s employees", "people at %s"):
                self.assertIn(name, self.names(phrasing % name), phrasing % name)


class RequestTests(unittest.TestCase):
    def setUp(self):
        po._CACHE.update(at=0.0, ix=None)

    def read(self, text, model):
        return eo.read_request({"text": text}, rows, model)

    def test_model_sees_database_names_and_only_listed_ids_count(self):
        seen = {}

        def model(prompt):
            seen["prompt"] = prompt
            return json.dumps({"intent": "collaborate", "topics": [], "sector": "all", "region": "any", "org_ids": [999999, "x", True]})
        reading = self.read("Show me people who work for GFI", model)
        self.assertIn("ORGANISATIONS (id | name | people listed)", seen["prompt"])
        self.assertIn("The Good Food Institute Israel", seen["prompt"])
        self.assertNotIn("Redefine Meat", seen["prompt"])                       # only names that could be meant are sent
        self.assertEqual(set(reading["orgs"]), {n for n, _ in NAMES if "Good Food Institute" in n or "GFI" in n})
        self.assertEqual(reading["org"], "The Good Food Institute")
        self.assertEqual(reading["intent"], "explore")

    def test_model_can_add_a_listed_name_the_rules_left_out(self):
        def model(prompt):
            line = next(l for l in prompt.splitlines() if l[:1].isdigit() and "Tianjin University of Science" in l)
            return json.dumps({"intent": "explore", "topics": [], "org_ids": [int(line.split(" | ")[0])]})
        reading = self.read("people at Tianjin University", model)
        self.assertEqual(set(reading["orgs"]), {"Tianjin University", "Tianjin University of Science and Technology"})

    def test_country_in_the_request_is_returned_as_a_filter(self):
        reading = self.read("people at gfi in Israel", lambda p: json.dumps({"intent": "explore", "topics": []}))
        self.assertEqual(reading["country"], "IL")
        self.assertIn("The Good Food Institute Europe", reading["orgs"])        # the page applies the country

    def test_still_answers_when_the_model_is_down(self):
        def down(prompt):
            raise RuntimeError("model unavailable")
        reading = self.read("Show me people who work for Givudan", down)
        self.assertEqual(set(reading["orgs"]), {"Givaudan", "Givaudan / MISTA", "Givaudan Sense Colour"})
        with self.assertRaises(RuntimeError):                                   # nothing the rules know: fail as before
            self.read("Our pea-protein patty tastes beany after grilling", down)

    def test_no_directory_table_changes_nothing(self):
        def broken(sql, args):
            raise RuntimeError("relation does not exist")
        reading = eo.read_request({"text": "Show me people who work for GFI"}, broken,
                                  lambda p: json.dumps({"intent": "explore", "topics": [], "org": "GFI"}))
        self.assertNotIn("orgs", reading)
        self.assertEqual(reading["org"], "GFI")

    def test_other_requests_carry_no_organisations(self):
        reading = self.read("Our pea-protein patty tastes beany after grilling", lambda p: json.dumps({"intent": "collaborate", "topics": []}))
        self.assertEqual(reading["orgs"], [])


if __name__ == "__main__":
    unittest.main()


class OtherPhrasingsTests(unittest.TestCase):
    """Lior's dev test, 1 Dec: "give me more info on gfi" returned 3 people instead of the GFI family."""

    def setUp(self):
        po._CACHE.update(at=0.0, ix=None)
        self.ix = po.Index(rows("", ()))
        self.ix.topic_words = {"fermentation", "maillard", "aroma"}
        self.family = {n for n, _ in NAMES if "Good Food Institute" in n or "GFI" in n}

    def names(self, text):
        return {self.ix.by_id[i]["name"] for i in po.confident(text, self.ix)}

    def test_asking_about_an_organisation_or_just_naming_it(self):
        for text in ("give me more info on gfi", "gfi", "tell me about GFI", "what do we know about gfi?"):
            self.assertEqual(self.names(text), self.family, text)
        self.assertEqual(self.names("good food"), {n for n, _ in NAMES if "Good Food Institute" in n})
        self.assertEqual(self.names("Givudan"), {"Givaudan", "Givaudan / MISTA", "Givaudan Sense Colour"})

    def test_asking_about_a_topic_still_names_no_organisation(self):
        for text in ("give me more info on maillard", "tell me about fermentation", "meat aroma",
                     "A course to get the team up to speed on sensory science", "Active since 2023"):
            self.assertEqual(self.names(text), set(), text)

    def test_an_organisation_called_company_or_ngo_is_not_a_request_for_a_list(self):
        extra = [{"name": "New Food Company GmbH", "n": 1}]
        reading = eo.read_request({"text": "give me more info on New Food Company GmbH", "prev": {"entity": "organizations"}},
                                  lambda sql, args: rows(sql, args) + extra if "directory_people" in sql else [],
                                  lambda p: json.dumps({"intent": "partner", "topics": [], "sector": "industry"}))
        self.assertEqual(reading["entity"], "people")
        self.assertEqual(reading["orgs"], ["New Food Company GmbH"])
