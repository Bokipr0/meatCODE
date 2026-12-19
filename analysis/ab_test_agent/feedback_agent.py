# Last updated: 2026-12-19 18:52 UTC · Claude (Sonnet 5.5) · no decline step (the round has no pop-up now): where oracle_ab is on, the agent says so and stops. Prev: 2026-12-19 UTC · Claude (Sonnet 5.5) · NEW: scripted check of the per-person Like / Dislike under the answers of the ORDINARY Oracle and of the log it writes
"""Scripted check of the Like / Dislike buttons under an answer of the ordinary Oracle (switch oracle_feedback; the blind test
is off) and of what they write to schema oracle_feedback.
Asks ONE question through the real page, then presses the buttons and, after every press, reads the stored rows back:
oracle_feedback.item (the question, the answer text, the sources and the rating that stands), oracle_feedback.press (every press)
and the view v_feedback_log. Also: a failed save lights nothing, the keyboard works, a reopened chat shows the lit button.
usage: feedback_agent.py [base_url] ["question"]      env: AB_MODE=local  (local throw-away Postgres, no sign-in)
Where oracle_ab is on (the staging site since 15 Dec) it stops with a SKIP: use AB_MODE=local. Signed in, the rows carry the account's key (u:<id>).
No secrets are printed. Cost: one ordinary Oracle answer."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import neonsql
from playwright.sync_api import sync_playwright

LOCAL = os.environ.get("AB_MODE") == "local"
BASE = (sys.argv[1] if len(sys.argv) > 1 else ("http://127.0.0.1:8765" if LOCAL else "https://meatcode.onrender.com")).rstrip("/")
QUESTION = sys.argv[2] if len(sys.argv) > 2 else "Which compounds give a roasted, meaty aroma when cysteine and ribose are heated?"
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
    """Poll the log until `want(rows)` holds; returns the last rows."""
    end, rows = time.time() + timeout, None
    while time.time() < end:
        rows = read()
        if want(rows): return rows
        time.sleep(0.7)
    return rows


def shot(page, row_locator, name):
    """The answer's end with its buttons, once the page is idle and the fade between states is over."""
    page.wait_for_function("() => !document.querySelector('.ofb-row[aria-busy=\"true\"]')", timeout=15000)
    page.wait_for_timeout(500)
    b = row_locator.bounding_box()
    page.screenshot(path=SHOTS + "/" + name, clip=dict(x=max(0, b["x"] - 20), y=max(0, b["y"] - 150), width=min(900, b["width"] + 400), height=210))


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        opts = {} if LOCAL else {"http_credentials": {"username": json.load(open(GATE_FILE))["SITE_USER"], "password": json.load(open(GATE_FILE))["SITE_PASSWORD"]}}
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, **opts)
        page = ctx.new_page()
        if LOCAL:
            page.goto(BASE + "/app/meatcode_mockup.html#oracle", wait_until="load", timeout=60000); page.wait_for_timeout(2500)
        else:
            acct = json.load(open(ACCOUNT_FILE))
            page.goto(BASE + "/", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_selector("#mcLanding", timeout=30000)
            page.click("#mcLanding .tabs button:has-text('Sign in')")
            page.fill("#mcLanding input[name=email]", acct["email"]); page.fill("#mcLanding input[name=password]", acct["password"])
            with page.expect_navigation(timeout=60000, wait_until="domcontentloaded"): page.click("#mcLanding button.go")
            page.goto(BASE + "/app/meatcode_mockup.html#oracle", wait_until="load", timeout=60000); page.reload(wait_until="load"); page.wait_for_timeout(3000)
        # Since 19 Dec 2026 the blind round has no consent step and answers EVERY question wherever the switch oracle_ab is on, so the
        # ordinary Oracle (and its Like / Dislike) is not reachable there. Run this agent against a server with oracle_ab off (AB_MODE=local).
        page.wait_for_timeout(3000)
        if page.evaluate("() => document.body.classList.contains('ff-oracle_ab')"):
            print("SKIP  the blind round is on here and answers every question: the ordinary Oracle's buttons are not reachable. Use AB_MODE=local (oracle_ab off).")
            browser.close(); sys.exit(0)
        check("ordinary Oracle session (the blind round is off)", True)

        # ── who is pressing ──
        import hashlib
        if LOCAL:
            token = page.evaluate("() => localStorage.getItem('mc_oracle_ab_token_v1')")
            key = None                                     # known after the first press: the page makes its token then
        else:
            uid = page.evaluate("() => fetch('/api/account/me', {credentials:'same-origin'}).then(r => r.json()).then(j => j.user && j.user.id)")
            key = "u:%s" % uid
            check("signed in as the synthetic account", uid is not None, key)

        # ── one ordinary question ──
        page.fill("#oracleTextarea", QUESTION); page.click("#oracleAskBtn")
        page.wait_for_selector(".oracle-turn.answer .ofb-row", state="attached", timeout=240000)
        answer = page.locator(".oracle-turn.answer").last
        row = answer.locator(".ofb-row")
        page.wait_for_timeout(600)
        check("the answer is finished and carries Like / Dislike buttons at its end", row.is_visible() and len(answer.locator(".oracle-answer").inner_text().strip()) > 100)
        names = [b.get_attribute("aria-label") for b in row.locator("button[data-choice]").all()]
        check("two buttons named Like and Dislike", names == ["Like this answer", "Dislike this answer"], names)
        check("neither is lit before a press", [b.get_attribute("aria-pressed") for b in row.locator("button[data-choice]").all()] == ["false", "false"])
        up, down = row.locator("button[data-choice=up]"), row.locator("button[data-choice=down]")
        def pressed(): return (up.get_attribute("aria-pressed"), down.get_attribute("aria-pressed"))
        shown_text = " ".join(answer.locator(".oracle-answer").inner_text().split())

        # ── 1. Like ──
        up.click()
        page.wait_for_function("() => { const b = document.querySelector('.oracle-turn.answer:last-child .ofb-btn[data-choice=up]'); return b && b.getAttribute('aria-pressed') === 'true'; }", timeout=15000)
        check("Like lights only after it is saved", pressed() == ("true", "false"), pressed())
        if LOCAL:
            token = page.evaluate("() => localStorage.getItem('mc_oracle_ab_token_v1')")
            key = "s:" + hashlib.sha256(("oracle-ab|" + token).encode()).hexdigest()[:40]
        items = lambda: sql("select item_id, tester_key, oracle, rating, question, answer, sources, conversation_id from oracle_feedback.item where tester_key='%s' order by created_at desc" % key)
        it = settled(items, lambda r: r and r[0]["rating"] == "up")
        item_id = it[0]["item_id"] if it else None
        check("the like is in this person's log (item under their key, rating up, Oracle 'classic')", bool(it) and it[0]["tester_key"] == key and it[0]["oracle"] == "classic" and it[0]["rating"] == "up", [{k: v for k, v in it[0].items() if k in ("tester_key", "oracle", "rating")}] if it else it)
        check("the question and the answer text are stored as shown", bool(it) and it[0]["question"][:60] == QUESTION[:60] and len(it[0]["answer"]) > 50 and " ".join(it[0]["answer"][:40].split()) in shown_text, (it[0]["question"][:50], len(it[0]["answer"])) if it else None)
        srcs = it[0]["sources"] if it else []
        srcs = json.loads(srcs) if isinstance(srcs, str) else srcs
        check("the sources listed under the answer are stored (id and title)", len(srcs) >= 1 and all(s.get("title") for s in srcs), len(srcs))
        press_rows = lambda: sql("select action, tester_key, oracle from oracle_feedback.press where item_id='%s' order by press_id" % item_id)
        check("a press row was appended", [r["action"] for r in settled(press_rows, lambda r: len(r) >= 1)] == ["up"])
        shot(page, row, "fb_01_liked.png")

        # ── 2. Switch to Dislike ──
        down.click()
        page.wait_for_function("() => { const b = document.querySelector('.oracle-turn.answer:last-child .ofb-btn[data-choice=down]'); return b && b.getAttribute('aria-pressed') === 'true'; }", timeout=15000)
        check("Dislike replaces Like", pressed() == ("false", "true"), pressed())
        it = settled(items, lambda r: r and r[0]["rating"] == "down")
        check("ONE item, rating now 'down' (same item, not a new one)", len(it) == 1 and it[0]["rating"] == "down" and it[0]["item_id"] == item_id, [r["rating"] for r in it])
        shot(page, row, "fb_02_disliked.png")

        # ── 3. Take it back ──
        down.click()
        page.wait_for_function("() => Array.from(document.querySelectorAll('.oracle-turn.answer:last-child .ofb-btn')).every(b => b.getAttribute('aria-pressed') === 'false')", timeout=15000)
        it = settled(items, lambda r: r and r[0]["rating"] is None)
        check("pressing the lit button again takes it back: nothing lit, rating empty", pressed() == ("false", "false") and it and it[0]["rating"] is None, [r["rating"] for r in it])
        check("the history keeps up, down, clear", [r["action"] for r in settled(press_rows, lambda r: len(r) >= 3)] == ["up", "down", "clear"])

        # ── 4. A failed save lights nothing ──
        page.route("**/api/oracle-feedback/press", lambda route, request=None: route.abort())
        up.click()
        page.wait_for_function("() => /Not saved/.test(document.querySelector('.oracle-turn.answer:last-child .ofb-status').innerText)", timeout=15000)
        check("a failed save says so and lights nothing", pressed() == ("false", "false"), pressed())
        check("and nothing was written", len(press_rows()) == 3)
        page.unroute("**/api/oracle-feedback/press")
        up.click()
        page.wait_for_function("() => { const b = document.querySelector('.oracle-turn.answer:last-child .ofb-btn[data-choice=up]'); return b && b.getAttribute('aria-pressed') === 'true'; }", timeout=15000)
        check("pressing again after the failure works", pressed() == ("true", "false"))
        check("final state: 4 presses, rating up, one item", [r["action"] for r in settled(press_rows, lambda r: len(r) >= 4)] == ["up", "down", "clear", "up"] and len(items()) == 1 and items()[0]["rating"] == "up")

        # ── 5. Keyboard ──
        down.focus(); page.keyboard.press("Enter")
        page.wait_for_function("() => { const b = document.querySelector('.oracle-turn.answer:last-child .ofb-btn[data-choice=down]'); return b && b.getAttribute('aria-pressed') === 'true'; }", timeout=15000)
        check("the buttons work from the keyboard", pressed() == ("false", "true"))
        page.wait_for_timeout(1500)

        # ── 6. A reopened chat shows what was pressed ──
        page.reload(wait_until="load"); page.wait_for_timeout(3500)
        try:
            page.evaluate("() => { const r = document.querySelector('#oracleHistoryList .context-item[data-chat-id], #oraclePinnedList .context-item[data-chat-id]'); if (r) r.click(); }")
            page.wait_for_selector(".oracle-turn.answer .ofb-row", state="attached", timeout=15000)
            lit = page.evaluate("() => Array.from(document.querySelectorAll('.oracle-turn.answer:last-child .ofb-btn')).map(b => b.dataset.choice + ':' + b.getAttribute('aria-pressed'))")
            check("after a reload the reopened chat shows the Dislike still lit", lit == ["up:false", "down:true"], lit)
            page.locator(".oracle-turn.answer").last.locator(".ofb-btn[data-choice=down]").click()      # take it back from the reopened chat: same item
            it = settled(items, lambda r: r and r[0]["rating"] is None)
            check("a press from the reopened chat changes the SAME item", len(it) == 1 and it[0]["rating"] is None and it[0]["item_id"] == item_id, [r["rating"] for r in it])
        except Exception as e:
            check("reopened chat shows the lit button", False, type(e).__name__ + " " + str(e)[:160])

        # ── the view ──
        try:
            v = sql("select rating, presses, oracle, left(question,30) q from oracle_feedback.v_feedback_log where item_id='%s'" % item_id)
            print("\n── oracle_feedback.v_feedback_log ──"); [print("  ", dict(r)) for r in v]
            check("v_feedback_log shows the item with its press count", bool(v) and int(v[0]["presses"]) >= 6, v)
        except Exception as e:
            check("log view readable", False, str(e)[:150])
        browser.close()
    failed = [r for r in results if not r[1]]
    print("\nSUMMARY: %d checks, %d failed" % (len(results), len(failed)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
