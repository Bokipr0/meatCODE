# Last updated: 2026-12-19 18:52 UTC · Claude (Sonnet 5.5) · no welcome pop-up to click any more (no consent step since 19 Dec 2026). Prev: 2026-12-19 17:40 UTC · Claude (Sonnet 5.5) · NEW: scripted check of the like / dislike buttons under a single answer and of the press log they write
"""Scripted tester for the Like / Dislike buttons of the blind A/B round (signed-in synthetic account on staging, or a local rig).
Asks ONE question (the first question of a tester is always a single answer), then presses the buttons through the real page
and, after every press, reads the stored rows back: oracle_ab.vote (the state that stands), oracle_ab.press (every press, with
its tester and Oracle) and the views. Also checks that a failed save leaves the page honest (nothing lights up that is not stored).
usage: like_dislike_agent.py [base_url] ["question"]      env: AB_MODE=local  (log in a local throw-away Postgres, no sign-in)
No secrets are printed. Cost: the two engine answers of one question."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import neonsql
from playwright.sync_api import sync_playwright

LOCAL = os.environ.get("AB_MODE") == "local"
BASE = (sys.argv[1] if len(sys.argv) > 1 else ("http://127.0.0.1:8765" if LOCAL else "https://meatcode.onrender.com")).rstrip("/")
QUESTION = sys.argv[2] if len(sys.argv) > 2 else "Where does meaty flavor come from?"
GATE_FILE = os.environ.get("AB_GATE_FILE", os.path.expanduser("~/.ab_test_agent/site_gate.json"))
ACCOUNT_FILE = os.environ.get("AB_ACCOUNT_FILE", os.path.expanduser("~/.ab_test_agent/account.json"))
DSN_FILE = os.environ.get("AB_DSN_FILE", os.path.expanduser("~/.ab_test_agent/neondb_dsn.txt"))
SHOTS = os.environ.get("AB_SHOTS", os.path.join(os.environ.get("TMPDIR", "/tmp"), "ab_shots")); os.makedirs(SHOTS, exist_ok=True)
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (" — " + str(detail)[:300] if detail else ""), flush=True)


def sql(q):
    if LOCAL:
        import psycopg2, psycopg2.extras
        c = psycopg2.connect("postgresql://postgres@127.0.0.1:55432/ab_test")
        try:
            with c, c.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(q); return [dict(r) for r in cur.fetchall()]
        finally: c.close()
    out = neonsql.run(DSN_FILE, q)
    if "error" in out: raise RuntimeError(out["error"][:200])
    return out.get("rows", [])


def settled(read, want, timeout=20):
    """Poll the log until `want(rows)` holds (a press is stored a moment after the click); returns the last rows."""
    end, rows = time.time() + timeout, None
    while time.time() < end:
        rows = read()
        if want(rows): return rows
        time.sleep(0.7)
    return rows


def shot(page, turn, name):
    """Screenshot of the answer and its buttons, taken once the page is idle (no save in flight) and with a little margin."""
    page.wait_for_function("() => !document.querySelector('.ab-turn:last-child .ab-thumbs[aria-busy=\"true\"]')", timeout=15000)
    page.wait_for_timeout(500)                      # the buttons fade between states (.15 s); a shot taken inside the fade looks washed out
    b = turn.bounding_box()
    page.screenshot(path=SHOTS + "/" + name, clip=dict(x=max(0, b["x"] - 12), y=max(0, b["y"] - 12), width=b["width"] + 24, height=b["height"] + 24))


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        opts = {} if LOCAL else {"http_credentials": {"username": json.load(open(GATE_FILE))["SITE_USER"], "password": json.load(open(GATE_FILE))["SITE_PASSWORD"]}}
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, **opts)
        page = ctx.new_page()
        if LOCAL:
            import hashlib
            page.goto(BASE + "/app/meatcode_mockup.html#oracle", wait_until="load", timeout=60000); page.wait_for_timeout(2500)
            token = page.evaluate("() => localStorage.getItem('mc_oracle_ab_token_v1')")
            if not token:
                page.reload(wait_until="load"); page.wait_for_timeout(2500)
                token = page.evaluate("() => localStorage.getItem('mc_oracle_ab_token_v1')")
            key = "s:" + hashlib.sha256(("oracle-ab|" + token).encode()).hexdigest()[:40]
        else:
            acct = json.load(open(ACCOUNT_FILE))
            page.goto(BASE + "/", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_selector("#mcLanding", timeout=30000)
            page.click("#mcLanding .tabs button:has-text('Sign in')")
            page.fill("#mcLanding input[name=email]", acct["email"]); page.fill("#mcLanding input[name=password]", acct["password"])
            with page.expect_navigation(timeout=60000, wait_until="domcontentloaded"): page.click("#mcLanding button.go")
            page.goto(BASE + "/app/meatcode_mockup.html#oracle", wait_until="load", timeout=60000); page.reload(wait_until="load"); page.wait_for_timeout(3000)
            uid = page.evaluate("() => fetch('/api/account/me', {credentials:'same-origin'}).then(r => r.json()).then(j => j.user && j.user.id)")
            key = "u:%s" % uid
        check("tester identified", key not in ("u:None", "s:"), key[:12] + "...")

        page.wait_for_timeout(3000)                      # no consent step since 19 Dec 2026: nothing to agree to
        check("no pop-up covers the Oracle page on landing", page.evaluate("() => document.querySelectorAll('dialog[open]').length") == 0)

        # ── one question; a tester's first question is always a single answer ──
        before = len(page.query_selector_all(".ab-turn"))
        page.fill("#oracleTextarea", QUESTION); page.click("#oracleAskBtn")
        page.wait_for_function("n => document.querySelectorAll('.ab-turn').length > n", arg=before, timeout=240000)
        turn = page.locator(".ab-turn").last
        check("a single answer is shown (no pair yet)", "ab-single" in (turn.get_attribute("class") or ""))
        tid = settled(lambda: sql("select turn_id from oracle_ab.turn where tester_key='%s' order by asked_at desc limit 1" % key), bool)[0]["turn_id"]
        shown_engine = settled(lambda: sql("select slot_a from oracle_ab.turn where turn_id='%s'" % tid), lambda r: r and r[0]["slot_a"])[0]["slot_a"]
        row = turn.locator(".ab-thumbs")

        # ── what the tester sees ──
        names = [b.get_attribute("aria-label") for b in row.locator("button[data-choice]").all()]
        check("two buttons named Like and Dislike, no 'useful?' question", names == ["Like this answer", "Dislike this answer"] and "useful" not in row.inner_text().lower(), names)
        check("neither button is lit before a press", [b.get_attribute("aria-pressed") for b in row.locator("button[data-choice]").all()] == ["false", "false"])
        up, down = row.locator("button[data-choice=up]"), row.locator("button[data-choice=down]")

        def pressed(): return (up.get_attribute("aria-pressed"), down.get_attribute("aria-pressed"))
        def vote_rows(): return sql("select choice, engine, chosen_engine, reasons::text reasons, comment, tester_key from oracle_ab.vote where turn_id='%s'" % tid)
        def press_rows(): return sql("select action, has_note, engine, tester_key from oracle_ab.press where turn_id='%s' order by press_id" % tid)
        def actions(rows): return [r["action"] for r in rows]

        # ── 1. Like ──
        up.click()
        page.wait_for_function("() => document.querySelector('.ab-turn:last-child .ab-like[data-choice=up]') && document.querySelector('.ab-turn:last-child .ab-like[data-choice=up]').getAttribute('aria-pressed') === 'true'", timeout=15000)
        check("Like lights only after it is saved", pressed() == ("true", "false"), pressed())
        v = settled(vote_rows, lambda r: r and r[0]["choice"] == "up")
        check("the like is in the user's log: vote row for this tester and the Oracle shown", bool(v) and v[0]["choice"] == "up" and v[0]["tester_key"] == key and v[0]["engine"] == shown_engine, v)
        pr = settled(press_rows, lambda r: len(r) >= 1)
        check("a press row was appended (action up, this tester, this Oracle)", actions(pr) == ["up"] and pr[0]["tester_key"] == key and pr[0]["engine"] == shown_engine, pr)
        shot(page, turn, "like_01_liked.png")

        # ── 2. Switch to Dislike (reasons are offered after it is stored) ──
        down.click()
        page.wait_for_selector(".ab-turn:last-child .ab-why", timeout=15000)
        check("Dislike replaces Like and offers the optional reasons", pressed() == ("false", "true") and page.locator(".ab-turn:last-child .ab-why").count() == 1, pressed())
        v = settled(vote_rows, lambda r: r and r[0]["choice"] == "down")
        check("the log holds ONE vote, now 'down'", len(v) == 1 and v[0]["choice"] == "down", v)
        check("both presses are in the press log, in order", actions(settled(press_rows, lambda r: len(r) >= 2)) == ["up", "down"])

        shot(page, turn, "like_03_disliked_reasons.png")

        # ── 3. The note that goes with a dislike ──
        page.click(".ab-turn:last-child .ab-why [data-reason=wrong]")
        page.fill(".ab-turn:last-child .ab-why textarea", "synthetic self-test: note with a dislike")
        page.click(".ab-turn:last-child .ab-why [data-ab=send]")
        page.wait_for_function("() => !document.querySelector('.ab-turn:last-child .ab-why')", timeout=15000)
        v = settled(vote_rows, lambda r: r and "wrong" in (r[0]["reasons"] or ""))
        check("reasons and comment are stored on the same vote", bool(v) and "wrong" in v[0]["reasons"] and (v[0]["comment"] or "").startswith("synthetic"), v)
        pr = settled(press_rows, lambda r: len(r) >= 3)
        check("the note is flagged on its press", [r["has_note"] for r in pr] == [False, False, True], pr)

        # ── 4. Press the lit button again: taken back ──
        down.click()
        page.wait_for_function("() => Array.from(document.querySelectorAll('.ab-turn:last-child .ab-like')).every(b => b.getAttribute('aria-pressed') === 'false')", timeout=15000)
        check("pressing the lit Dislike takes it back (nothing lit, reasons gone)", pressed() == ("false", "false") and page.locator(".ab-turn:last-child .ab-why").count() == 0)
        check("the vote is gone from the state table", settled(vote_rows, lambda r: not r) == [])
        pr = settled(press_rows, lambda r: len(r) >= 4)
        check("the take-back stays in the press log", actions(pr) == ["up", "down", "down", "clear"], actions(pr))

        # ── 5. A failed save must not light anything ──
        page.route("**/api/oracle-ab/vote", lambda route, request=None: route.abort())
        up.click()
        page.wait_for_function("() => /Not saved/.test(document.querySelector('.ab-turn:last-child .ab-vote-status').innerText)", timeout=15000)
        check("when the save fails the page says so and lights nothing", pressed() == ("false", "false"), pressed())
        check("and nothing was written", len(press_rows()) == 4 and not vote_rows())
        page.unroute("**/api/oracle-ab/vote")
        up.click()
        page.wait_for_function("() => document.querySelector('.ab-turn:last-child .ab-like[data-choice=up]').getAttribute('aria-pressed') === 'true'", timeout=15000)
        check("pressing again after the failure works", pressed() == ("true", "false"))
        check("final state: one 'up' vote and five presses", [r["choice"] for r in settled(vote_rows, bool)] == ["up"] and actions(settled(press_rows, lambda r: len(r) >= 5)) == ["up", "down", "down", "clear", "up"])
        shot(page, turn, "like_02_final.png")

        # ── keyboard ──
        down.focus(); page.keyboard.press("Enter")
        page.wait_for_function("() => document.querySelector('.ab-turn:last-child .ab-like[data-choice=down]').getAttribute('aria-pressed') === 'true'", timeout=15000)
        check("the buttons work from the keyboard", pressed() == ("false", "true"))
        page.wait_for_timeout(1500)

        # ── the views ──
        try:
            log = sql("select action, latest, engine, tester_code is not null has_code from oracle_ab.v_press_log where turn_id='%s' order by press_id" % tid)
            print("\n── oracle_ab.v_press_log for this question ──"); [print("  ", dict(r)) for r in log]
            check("v_press_log shows every press and marks the latest", [r["latest"] for r in log][-1] is True and sum(1 for r in log if r["latest"]) == 1 and all(r["engine"] == shown_engine for r in log))
            both = lambda: sql("select engine, verdict from oracle_ab.v_answer_log where turn_id='%s'" % tid)
            verdict = {r["engine"]: r["verdict"] for r in settled(both, lambda r: len(r) == 2, timeout=240)}      # the hidden Oracle finishes in the background (up to a few minutes)
            check("v_answer_log: the disliked answer is the one shown; the hidden Oracle is not rated", verdict.get(shown_engine) == "thumb_down" and list(verdict.values()).count("not_rated") == 1, verdict)
        except Exception as e:
            check("log views readable", False, str(e)[:150])
        browser.close()
    failed = [r for r in results if not r[1]]
    print("\nSUMMARY: %d checks, %d failed" % (len(results), len(failed)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
