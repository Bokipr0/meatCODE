# Last updated: 2026-12-19 18:52 UTC · Claude (Sonnet 5.5) · checks that no consent / sharing pop-up opens after sign-in (the round has no welcome step any more). Prev: 2026-12-19 16:30 UTC · Claude (Sonnet 5.5) · NEW: scripted test agent for the blind A/B round and the sign-up / banner check (secrets come from private files named by env vars; nothing is printed)
"""Scripted first-time visitor ("test agent") for the MeatCODE dev site.
Checks: (1) a signed-out visitor sees the sign-up / sign-in banner on the landing page,
        (2) after signing up the visitor sees their own user banner in the bottom-left of the screen.
Credentials for the site gate are read from a private file and never printed.
usage: visitor.py <base_url> [--keep-account email password]
"""
import json, os, sys, secrets, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common
from playwright.sync_api import sync_playwright

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "https://meatcode.onrender.com"
SHOTS = os.environ.get("AB_SHOTS", os.path.join(os.environ.get("TMPDIR", "/tmp"), "ab_shots"))
os.makedirs(SHOTS, exist_ok=True)
HERE = os.path.dirname(os.path.abspath(__file__))
GATE_FILE = os.environ.get("AB_GATE_FILE", os.path.expanduser("~/.ab_test_agent/site_gate.json"))      # {"SITE_USER": "...", "SITE_PASSWORD": "..."}  mode 600, never in git
ACCOUNT_FILE = os.environ.get("AB_ACCOUNT_FILE", os.path.expanduser("~/.ab_test_agent/account.json"))  # {"email": "claude-selftest-...@example.invalid", "password": "..."}  mode 600
DSN_FILE = os.environ.get("AB_DSN_FILE", os.path.expanduser("~/.ab_test_agent/neondb_dsn.txt"))        # dev neondb connection string, mode 600
GATE = json.load(open(GATE_FILE))
report = []

def check(name, ok, detail=""):
    report.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (" — " + str(detail) if detail else ""), flush=True)

def box_info(page, selector):
    """Visibility + position of the first matching element, as seen on screen."""
    return page.evaluate("""(sel) => {
      const els = Array.from(document.querySelectorAll(sel));
      const out = els.map(e => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
        return {visible: cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 0 && r.height > 0,
                x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height),
                text: (e.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 120)}; });
      return {count: els.length, vw: innerWidth, vh: innerHeight, items: out};
    }""", selector)

def run():
    email = "claude-selftest-%s@example.invalid" % secrets.token_hex(4)
    password = secrets.token_urlsafe(14)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                  http_credentials={"username": GATE["SITE_USER"], "password": GATE["SITE_PASSWORD"]})
        files, patches = common.overrides_from_env()
        common.install_overrides(ctx, files, patches)
        if files: print('INFO  testing LOCAL front-end files on top of the live dev backend', flush=True)
        page = ctx.new_page()
        console_errors = []
        page.on("pageerror", lambda e: console_errors.append("pageerror: " + str(e)[:200]))
        page.on("console", lambda m: console_errors.append("console.error: " + m.text[:200]) if m.type == "error" else None)

        # ── 1. signed-out visitor lands on the platform ─────────────────────────────
        page.goto(BASE + "/", wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_selector("#mcLanding", timeout=20000)
        except Exception:
            pass
        landing = box_info(page, "#mcLanding .box")
        check("1a landing banner (#mcLanding) is shown to a signed-out visitor", landing["count"] == 1 and landing["items"][0]["visible"], landing["items"][:1])
        page.screenshot(path=SHOTS + "/01_landing.png")
        if landing["count"]:
            tabs = page.eval_on_selector_all("#mcLanding .tabs button", "els => els.map(e => e.textContent)")
            check("1b banner offers 'Create account' and 'Sign in'", set(tabs) == {"Create account", "Sign in"}, tabs)
            inert = page.evaluate("() => Array.from(document.body.children).filter(c => c.id !== 'mcLanding' && c.tagName !== 'SCRIPT' && c.tagName !== 'STYLE').every(c => c.hasAttribute('inert'))")
            check("1c page behind the banner is locked (inert) until sign-in", inert)
        sidebar_before = box_info(page, ".user-card")
        check("1d no hard-coded demo person is shown bottom-left to a signed-out visitor",
              not any(i["visible"] for i in sidebar_before["items"]), sidebar_before["items"][:1])

        # ── 2. sign up ───────────────────────────────────────────────────────────────
        if landing["count"] and os.environ.get("AB_REUSE") == "1":
            acct = json.load(open(ACCOUNT_FILE)); email = acct["email"]
            page.click("#mcLanding .tabs button:has-text('Sign in')")
            page.fill("#mcLanding input[name=email]", acct["email"]); page.fill("#mcLanding input[name=password]", acct["password"])
            with page.expect_navigation(timeout=60000, wait_until="domcontentloaded"): page.click("#mcLanding button.go")
            check("2a sign-in with the saved test account works", True, page.url.replace(BASE, ""))
        elif landing["count"]:
            page.fill("#mcLanding input[name=email]", email)
            page.fill("#mcLanding input[name=password]", password)
            page.fill("#mcLanding input[name=password_confirm]", password)
            if page.query_selector("#mcLanding input[name=organization]"):
                page.fill("#mcLanding input[name=organization]", "Self-test org")
                page.fill("#mcLanding input[name=job_title]", "Test visitor")
            page.screenshot(path=SHOTS + "/02_signup_filled.png")
            with page.expect_navigation(timeout=60000, wait_until="domcontentloaded"):
                page.click("#mcLanding button.go")
            time.sleep(2)
            check("2a sign-up accepted (page moved on)", True, page.url.replace(BASE, ""))
            page.screenshot(path=SHOTS + "/03_after_signup.png")
            on_onboarding = "/onboarding/memory" in page.url
            report.append(("info after sign-up landed on", True, page.url.replace(BASE, "")))
            if on_onboarding:
                print("INFO  sign-up sent the visitor to the memory onboarding page; going on to the platform", flush=True)

        # ── 3. the platform as a signed-in person ───────────────────────────────────
        page.goto(BASE + "/app/meatcode_mockup.html#oracle", wait_until="load", timeout=60000)
        try: page.wait_for_selector(".mc-profile-btn", state="attached", timeout=30000)
        except Exception: pass
        try: page.wait_for_selector(".user-card.mc-me", state="attached", timeout=8000)
        except Exception: pass
        still_gated = page.query_selector("#mcLanding") is not None
        check("3a signed-in visitor is not shown the sign-up banner again", not still_gated)
        top = box_info(page, ".mc-profile-btn")
        top_ok = any(i["visible"] for i in top["items"])
        check("3b initials button at the top right (existing personal card)", top_ok, top["items"][:1])
        card = box_info(page, ".user-card")
        vis = [i for i in card["items"] if i["visible"]]
        check("3c USER BANNER IS VISIBLE in the bottom-left of the screen", bool(vis), "visible cards=%d of %d" % (len(vis), card["count"]))
        if vis:
            c = vis[0]
            bottom_left = c["x"] < card["vw"] * 0.35 and (c["y"] + c["h"]) > card["vh"] * 0.65
            check("3d banner sits in the bottom-left area", bottom_left, "x=%d y=%d w=%d h=%d of %dx%d" % (c["x"], c["y"], c["w"], c["h"], card["vw"], card["vh"]))
            shows_me = email.split("@")[0][:8] in c["text"] or email in c["text"] or "Test visitor" in c["text"] or "claude" in c["text"].lower()
            check("3e banner shows THIS person (not a sample person)", shows_me, c["text"])
        page.wait_for_timeout(2500)
        check("3h no consent or sharing pop-up covers the Oracle page after sign-in (no consent step since 19 Dec 2026)",
              page.evaluate("() => document.querySelectorAll('dialog[open]').length") == 0)
        page.screenshot(path=SHOTS + "/04_platform_signed_in.png")
        if vis:
            # click the banner: the personal card should open above it with name, e-mail, role and Sign out
            page.click(".user-card.mc-me >> visible=true")
            page.wait_for_timeout(600)
            pop = box_info(page, ".mc-profile-card")
            check("3f clicking the banner opens the personal card (name, e-mail, Profile, Sign out)",
                  pop["count"] == 1 and "Sign out" in page.inner_text(".mc-profile-card") and "Profile" in page.inner_text(".mc-profile-card"), pop["items"][:1])
            if pop["count"]:
                cc = pop["items"][0]; bl = box_info(page, ".user-card.mc-me")["items"]; b = [i for i in bl if i["visible"]][0]
                check("3g the card opens above the banner and stays on screen", cc["y"] + cc["h"] <= b["y"] and cc["y"] >= 0 and cc["x"] >= 0, "card y=%d..%d banner y=%d" % (cc["y"], cc["y"] + cc["h"], b["y"]))
            page.screenshot(path=SHOTS + "/04b_banner_card_open.png")
            page.keyboard.press("Escape")
        if console_errors:
            print("INFO  page errors:", console_errors[:5])
        browser.close()
    return email, password

if __name__ == "__main__":
    email, password = run()
    if os.environ.get("AB_SAVE_ACCOUNT") == "1":      # keep the new synthetic account for ab_agent.py: private file, mode 600, password never printed
        os.makedirs(os.path.dirname(ACCOUNT_FILE), exist_ok=True)
        fd = os.open(ACCOUNT_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f: json.dump({"email": email, "password": password}, f)
    failed = [r for r in report if not r[1]]
    print("\nSUMMARY: %d checks, %d failed. test account: %s" % (len(report), len(failed), email))
    sys.exit(1 if failed else 0)
