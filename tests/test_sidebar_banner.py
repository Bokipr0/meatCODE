# Last updated: 2026-12-19 16:50 UTC · Claude (Sonnet 5.5) · NEW: wiring tests for the signed-in person's banner at the bottom left of the sidebar (kept apart from test_user_landing_profile.py, whose stale SwitchesOffTests failure would stop the publisher from running this file)
"""Static checks on app/assets/user-profile.js and app/meatcode_mockup.html. Run from the repo root."""
import unittest
from pathlib import Path


class SidebarBannerTests(unittest.TestCase):
    """2026-12-19: the card at the bottom-left of the sidebar is the signed-in person's own banner (user-profile.js),
    shown without the Claude-account layer. Behaviour was checked in a real browser (visitor test agent); these keep the wiring."""
    js = Path("app/assets/user-profile.js").read_text()
    page = Path("app/meatcode_mockup.html").read_text()

    def test_the_banner_is_made_for_the_signed_in_person_only(self):
        self.assertIn("function personalizeCards()", self.js)
        self.assertIn("if (!ME || !ME.signed_in", self.js)                      # not for the team / signed-out visitor
        self.assertIn("ME.features.accounts", self.js)                           # Individual accounts: account-menu.js owns the card then
        self.assertIn("side.classList.contains('mc-acct')", self.js)
        for field in ("u.job_title", "u.organization", "u.display_name"):
            self.assertIn(field, self.js)
        self.assertIn("personalizeCards();\n    document.querySelectorAll('.mc-profile-btn')", self.js)   # runs on every mount, so a profile edit refreshes it

    def test_the_banner_opens_the_personal_card_above_itself(self):
        self.assertIn("r.top > window.innerHeight / 2", self.js)
        self.assertIn("card.offsetHeight", self.js)
        self.assertIn("role', 'button'", self.js)                                # keyboard: Enter / Space open it
        self.assertIn("e.key === 'Enter' || e.key === ' '", self.js)

    def test_the_sidebar_card_stays_hidden_for_everyone_else(self):
        self.assertIn("body:not(.ff-sidebar_profile_card) .user-card:not(.mc-acct):not(.mc-me) { display: none; }", self.page)
        self.assertEqual(self.page.count(".user-card:not(.mc-acct)"), 1)         # one rule, no stale copy hiding the banner

    def test_the_script_parses(self):
        import shutil, subprocess
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        result = subprocess.run(["node", "--check", "app/assets/user-profile.js"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
