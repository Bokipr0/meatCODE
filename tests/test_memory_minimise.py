# Last updated: 2026-12-12 15:58 UTC · Claude (Sonnet 5.5) · review fixes: ORCID/profile links/'Name, PhD', pronoun-less sensitive lines. Prev: 2026-12-12 15:10 UTC NEW — unit tests for the memory service's minimiser
"""Run from the repo root:  python3 -m unittest tests.test_memory_minimise -v

The minimiser is best-effort BY DESIGN (names in free text cannot be found perfectly); the user's review step is the real
backstop. These tests pin what it must remove, what it must leave alone (scientific text), that it is idempotent, and that it
cannot be made to run for long on hostile input.
"""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from memory.minimise import contains_sensitive, minimise, minimise_report  # noqa: E402

MUST_GO = [
    ("email", "Reach me at jane.doe@example-lab.org for details.", "jane.doe@example-lab.org"),
    # Bracketed obfuscation only. Bare words ("jane at example dot org") are NOT matched on purpose: "at" and "dot" are ordinary words
    # and the false-positive rate on scientific prose would be high. A known gap, listed in the report; the review step is the backstop.
    ("email obfuscated", "write to jane [at] example [dot] org please", "jane [at] example [dot] org"),
    ("email obfuscated parens", "write to jane (at) example (dot) org please", "jane (at) example (dot) org"),
    ("phone intl", "Call +1 (415) 555-0132 tomorrow.", "555-0132"),
    ("phone local", "My mobile is 054-123-4567.", "054-123-4567"),
    ("street address", "I live at 221B Baker Street, London.", "221B Baker Street"),
    ("postcode", "Send it to SW1A 1AA.", "SW1A 1AA"),
    ("openai key", "my key is sk-proj-AbCdEf1234567890AbCdEf1234567890", "AbCdEf1234567890"),
    ("github token", "token ghp_abcdefghijklmnopqrstuvwxyz0123456789", "ghp_abcdefghijklmnopqrstuvwxyz0123456789"),
    ("aws key", "AKIAIOSFODNN7EXAMPLE is the id", "AKIAIOSFODNN7EXAMPLE"),
    ("bearer", "Authorization: Bearer abcdefghijklmnop1234567890", "abcdefghijklmnop1234567890"),
    ("password", "password = hunter2hunter2", "hunter2hunter2"),
    ("url with credentials", "postgresql://user:s3cretpw@db.example.com/x", "s3cretpw"),
    ("private key", "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkq\n-----END PRIVATE KEY-----", "MIIEvQIBADANBgkq"),
    ("card", "card 4111 1111 1111 1111 expires soon", "4111 1111 1111 1111"),
    ("iban", "IBAN GB82 WEST 1234 5698 7654 32", "WEST 1234 5698"),
    ("linkedin", "see https://www.linkedin.com/in/jane-doe-12345/", "jane-doe"),
    ("ip", "server at 192.168.12.34 is mine", "192.168.12.34"),
    ("handle", "ping @janedoe_lab on the channel", "@janedoe_lab"),
    ("name after cue", "My colleague Maria Gonzalez-Peña runs the assay.", "Gonzalez"),
    ("name sign-off", "Thanks,\nDavid Cohen", "David Cohen"),
    ("name greeting", "Hi Rachel, here is the summary.", "Rachel"),
    ("name before address", "Daniel Levi <daniel@levi-labs.example>", "daniel@levi-labs.example"),
    # found by the independent review: personal profile links, ORCID iDs and "Name, degree" signatures
    ("orcid", "ORCID: 0000-0002-1825-0097", "0000-0002-1825-0097"),
    ("orcid url", "https://orcid.org/0000-0002-1825-0097", "0000-0002-1825-0097"),
    ("orcid url without scheme", "orcid.org/0000-0002-1825-0097 is mine", "0000-0002-1825-0097"),
    ("github profile", "code at https://github.com/janedoe-lab/pipeline", "janedoe-lab"),
    ("github profile without scheme", "see github.com/janedoe-lab", "janedoe-lab"),
    ("google scholar", "https://scholar.google.com/citations?user=AbC123xYz", "AbC123xYz"),
    ("researchgate", "https://www.researchgate.net/profile/Jane_Doe3", "Jane_Doe3"),
    ("name with degree", "Signed, Lior Teper, PhD", "Lior Teper"),
    # found by fuzzing: a neighbouring number used to hide a card number (the regex took "130012 4111 1111" as one failed Luhn match)
    ("card after a lone digit", "order 2 4111 1111 1111 1111 shipped", "4111 1111"),
    ("card after a long number", "ref 130012 4111 1111 1111 1111", "4111 1111"),
    ("card before a number", "4111 1111 1111 1111 130012 paid", "4111 1111"),
    ("card with hyphens", "card 4111-1111-1111-1111.", "4111-1111"),
    ("amex grouping", "amex 3782 822463 10005", "822463"),
    ("card without separators", "card 4111111111111111 expires soon", "4111111111111111"),
]

MUST_STAY = [
    "Maillard reaction products in beef broth were analysed by GC-MS at 60 °C.",
    "doi:10.1016/j.foodchem.2021.130012 reports 2-methyl-3-furanthiol at 0.02 ppb.",
    "See https://doi.org/10.1038/s41538-021-00098-7 for the cultivated meat review.",
    "Samples were stored for 14 days from 2024-03-05 to 2024-03-19.",
    "We use version 1.2.3.4 of the pipeline and a 3:1 ratio of cysteine to ribose.",
    "I work on heme-protein analogues for plant-based burgers.",
    "See doi.org/10.1016/j.foodchem.2021.130012 and the review by Smith et al. (2021).",
    "GC-MS, MS and HPLC were used; batch 2021-03 and lot 18-25 were compared.",
    "github is a platform that hosts code, and so is gitlab.",
    "Heterocyclic amines are linked to cancer risk in well-done meat.",         # a scientific statement about a disease, no personal cue: stays
]


class MustRemove(unittest.TestCase):
    def test_identifiers_are_removed(self):
        for label, text, secret in MUST_GO:
            with self.subTest(label):
                clean = minimise(text)
                self.assertNotIn(secret, clean)
                self.assertTrue(clean.strip(), "something must remain or be replaced by a placeholder")

    def test_counts_say_how_many_never_what(self):
        clean, counts = minimise_report("mail a@b.example and c@d.example, key sk-proj-AbCdEf1234567890AbCdEf1234567890")
        self.assertEqual(counts.get("email"), 2)
        self.assertEqual(counts.get("secret"), 1)
        self.assertNotIn("a@b.example", repr(counts))

    def test_a_sensitive_line_goes_even_without_a_pronoun(self):
        """CV-style fragments ("Diagnosed with ADHD.") carry no I/my, which the first version of the rule required."""
        text = "Diagnosed with ADHD. Treated for depression since 2019. History of cancer in the family. I study cultivated fat."
        clean = minimise(text)
        for word in ("ADHD", "depression", "cancer"):
            self.assertNotIn(word, clean)
        self.assertEqual(clean.strip(), "I study cultivated fat.")
        self.assertIn("ADHD", minimise(text, allow_sensitive=True))

    def test_contains_sensitive_is_the_check_used_on_short_fact_texts(self):
        for text in ("Has ADHD", "Depression treatment", "Takes antidepressants", "Votes for the green party", "Has a mortgage"):
            with self.subTest(text):
                self.assertTrue(contains_sensitive(text))
        for text in ("GC-MS", "Flavour chemist working on plant-based beef analogues", "Maillard reaction models", "Heme protein stability in burgers",
                     "insulin-transferrin-selenium medium for cultivated meat"):
            with self.subTest(text):
                self.assertFalse(contains_sensitive(text))

    def test_sensitive_sentences_go_unless_the_category_was_consented_to(self):
        text = "I study flavour chemistry. I was diagnosed with diabetes last year. I vote for the green party."
        stripped = minimise(text)
        self.assertIn("flavour chemistry", stripped)
        self.assertNotIn("diabetes", stripped)
        self.assertNotIn("green party", stripped)
        kept = minimise(text, allow_sensitive=True)
        self.assertIn("diabetes", kept)


class MustSurvive(unittest.TestCase):
    def test_scientific_text_is_untouched(self):
        for text in MUST_STAY:
            with self.subTest(text[:40]):
                self.assertEqual(minimise(text), text)


class Properties(unittest.TestCase):
    def test_idempotent(self):
        samples = [t for _, t, _ in MUST_GO] + MUST_STAY + ["@bob@bob", "a@b@c.example", "[email] [email]", "sk-sk-sk-sk"]
        for text in samples:
            with self.subTest(text[:40]):
                once = minimise(text)
                self.assertEqual(minimise(once), once)

    def test_rejects_non_text(self):
        with self.assertRaises(TypeError):
            minimise(None)

    def test_hostile_input_is_linear_time(self):
        nasty = ["1." * 4000, "a" * 20000, "a@" * 5000, " " * 20000 + "x", "(" * 5000, "@" * 5000, "-" * 20000, "<" * 3000 + "@" * 3000,
                 "http://" + "a." * 3000, "ab " * 6000,
                 "1 " * 6000, "1-" * 6000, "12 " * 4000, "4111 " * 2400, "9" * 12000, "1 2-" * 3000]       # long runs of digit groups: the card scan stays linear
        for text in nasty:
            with self.subTest(text[:12] + "…"):
                started = time.monotonic()
                minimise(text)
                self.assertLess(time.monotonic() - started, 2.0)

    def test_unparseable_url_does_not_raise(self):
        self.assertNotIn("[::1", minimise("see http://[::1/path for it"))


if __name__ == "__main__":
    unittest.main()
