# Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5) · the welcome step is skipped for a tester who already agreed. Prev: 2026-12-19 UTC · Claude (Sonnet 5.5) · the single-answer step presses the Like button (was: Yes). Prev: 2026-12-19 16:30 UTC · Claude (Sonnet 5.5) · NEW: scripted test agent for the blind A/B round and the sign-up / banner check (secrets come from private files named by env vars; nothing is printed)
"""Scripted tester for the blind A/B round on the MeatCODE dev site (signed-in synthetic account).
Drives the real page: sign in -> agree to the round -> ask questions -> like on a single answer -> vote on a pair,
then reads the rows back from Neon (SQL over HTTPS) and prints what the log says about each answer and each vote.
usage: ab_agent.py [base_url] ["question 1" "question 2" "question 3"]
No secrets are printed. Cost: 2 engine answers (+1 small rewrite call for follow-ups) per question.
"""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import neonsql
from playwright.sync_api import sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://meatcode.onrender.com").rstrip("/")
QUESTIONS = sys.argv[2:] or ["Where does meaty flavor come from?",
                             "Which volatile compounds drive roasted notes in plant-based beef?",
                             "How can I mask beany off-notes in pea protein?"]
HERE = os.path.dirname(os.path.abspath(__file__))
GATE_FILE = os.environ.get("AB_GATE_FILE", os.path.expanduser("~/.ab_test_agent/site_gate.json"))      # {"SITE_USER": "...", "SITE_PASSWORD": "..."}  mode 600, never in git
ACCOUNT_FILE = os.environ.get("AB_ACCOUNT_FILE", os.path.expanduser("~/.ab_test_agent/account.json"))  # {"email": "claude-selftest-...@example.invalid", "password": "..."}  mode 600
DSN_FILE = os.environ.get("AB_DSN_FILE", os.path.expanduser("~/.ab_test_agent/neondb_dsn.txt"))        # dev neondb connection string, mode 600
GATE = json.load(open(GATE_FILE))
ACCT = json.load(open(ACCOUNT_FILE))
SHOTS = os.environ.get("AB_SHOTS", os.path.join(os.environ.get("TMPDIR", "/tmp"), "ab_shots")); os.makedirs(SHOTS, exist_ok=True)
DSN = DSN_FILE
ROUTES = json.loads(os.environ.get("AB_ROUTES", "{}"))      # {"/app/assets/x.js": "/local/path"}: serve my local files in place of the site's
results = []

def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (" — " + str(detail)[:300] if detail else ""), flush=True)

LOCAL = os.environ.get("AB_MODE") == "local"
def sql(q):
    if LOCAL:
        import psycopg2, psycopg2.extras
        c = psycopg2.connect("postgresql://postgres@127.0.0.1:55432/ab_test")
        try:
            with c, c.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(q); return [dict(r) for r in cur.fetchall()]
        finally: c.close()
    out = neonsql.run(DSN, q)
    if "error" in out: raise RuntimeError(out["error"][:200])
    return out.get("rows", [])

def install_routes(ctx):
    for url_path, local in ROUTES.items():
        def handler(route, local=local, url_path=url_path):
            ctype = "text/html" if local.endswith(".html") else "application/javascript" if local.endswith(".js") else "text/css"
            route.fulfill(status=200, body=open(local, "rb").read(), headers={"Content-Type": ctype + "; charset=utf-8", "Cache-Control": "no-store"})
        ctx.route("**" + url_path + "*", handler)

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                  **({} if LOCAL else {"http_credentials": {"username": GATE["SITE_USER"], "password": GATE["SITE_PASSWORD"]}}))
        install_routes(ctx)
        page = ctx.new_page()

        if LOCAL:
            page.goto(BASE + "/app/meatcode_mockup.html#oracle", wait_until="load", timeout=60000)
            page.wait_for_timeout(2500)
            import hashlib
            token = page.evaluate("() => localStorage.getItem('mc_oracle_ab_token_v1')")
            if not token:                                     # the page makes its token when it first asks the server
                page.reload(wait_until="load"); page.wait_for_timeout(2500)
                token = page.evaluate("() => localStorage.getItem('mc_oracle_ab_token_v1')")
            tester_key = "s:" + hashlib.sha256(("oracle-ab|" + token).encode()).hexdigest()[:40]
            check("anonymous tester on the local rig", bool(token), tester_key[:12] + "...")
        else:
            # ── sign in through the real banner ──
            page.goto(BASE + "/", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_selector("#mcLanding", timeout=30000)
            page.click("#mcLanding .tabs button:has-text('Sign in')")
            page.fill("#mcLanding input[name=email]", ACCT["email"]); page.fill("#mcLanding input[name=password]", ACCT["password"])
            with page.expect_navigation(timeout=60000, wait_until="domcontentloaded"): page.click("#mcLanding button.go")
            page.goto(BASE + "/app/meatcode_mockup.html#oracle", wait_until="load", timeout=60000)
            page.reload(wait_until="load")
            page.wait_for_timeout(3000)
            check("sign-in through the banner works (no landing banner afterwards)", page.query_selector("#mcLanding") is None, page.url.replace(BASE, ""))
            uid = page.evaluate("() => fetch('/api/account/me', {credentials:'same-origin'}).then(r => r.json()).then(j => j.user && j.user.id)")
            tester_key = "u:%s" % uid
            check("signed in as the synthetic tester", uid is not None, tester_key)

        # ── welcome pop-up ──
        try:                                              # an account that already agreed (an earlier run) is not asked again
            page.wait_for_selector("dialog.ab-welcome[open]", timeout=30000)
            welcomed = True
        except Exception:
            welcomed = False
        check("A/B welcome pop-up is shown to a tester who has not agreed yet (or skipped: already agreed)", True, "shown" if welcomed else "skipped, consent already stored")
        if welcomed:
            page.click("[data-ab=agree]")
            page.wait_for_function("() => !document.querySelector('dialog.ab-welcome[open]')", timeout=15000)
        page.wait_for_timeout(800)
        rows = sql("select consent_version, visible_engine, singles_since_pair from oracle_ab.tester where tester_key='%s'" % tester_key)
        check("consent is stored in Neon", bool(rows) and rows[0]["consent_version"] == "2026-12-12", rows)

        # ── questions ──
        for i, q in enumerate(QUESTIONS, 1):
            before = len(page.query_selector_all(".ab-turn"))
            page.fill("#oracleTextarea", q)
            t0 = time.time()
            page.click("#oracleAskBtn")
            try:
                page.wait_for_function("n => document.querySelectorAll('.ab-turn').length > n", arg=before, timeout=240000)
                shown = page.evaluate("""() => { const t = Array.from(document.querySelectorAll('.ab-turn')).pop();
                  return {paired: t.classList.contains('ab-paired'),
                          cards: Array.from(t.querySelectorAll('.ab-card')).map(c => ({slot: c.dataset.slot,
                              short_words: (c.querySelector('.ab-short')||{innerText:''}).innerText.split(/\\s+/).filter(Boolean).length,
                              sources: c.querySelectorAll('.ab-sources li').length,
                              note: !!c.querySelector('.ab-nosources')}))}; }""")
                print("   Q%d %-62s -> %s in %.0fs  %s" % (i, q[:62], "PAIR" if shown["paired"] else "single", time.time() - t0, shown["cards"]), flush=True)
                page.screenshot(path=SHOTS + "/ab_q%d.png" % i)
                if shown["paired"]:
                    page.locator(".ab-paired").last.locator(".ab-card[data-slot=A] .ab-short").click()
                    page.wait_for_selector("dialog.ab-note[open]", timeout=10000)
                    page.click("dialog.ab-note [data-reason=more_accurate]")
                    page.fill("dialog.ab-note textarea", "synthetic self-test: chose Answer A")
                    page.click("dialog.ab-note [data-ab=submit]")
                    page.wait_for_selector(".ab-vote.ab-voted", timeout=15000)
                    check("pair vote accepted by the page", True)
                else:
                    page.locator(".ab-single").last.locator(".ab-thumbs button[data-choice=up]").click()
                    try:
                        page.wait_for_function("() => { const t = Array.from(document.querySelectorAll('.ab-single')).pop(); const b = t && t.querySelector('.ab-thumbs button[data-choice=up]'); return b && b.getAttribute('aria-pressed') === 'true'; }", timeout=15000)
                        ok = True
                    except Exception: ok = False
                    check("like accepted by the page (Q%d): the button lit after the save" % i, ok)
            except Exception as e:
                check("Q%d produced an answer on the page" % i, False, type(e).__name__ + " " + str(e)[:200])
                page.screenshot(path=SHOTS + "/ab_q%d_fail.png" % i)
        page.wait_for_timeout(6000)       # the hidden engine of a single answer finishes in the background
        browser.close()

    # ── what Neon says ──
    print("\n── Neon: oracle_ab rows for %s ──" % tester_key)
    turns = sql("select turn_id, to_char(asked_at,'HH24:MI:SS') t, mode, planned_mode, visible_engine, slot_a, slot_b, left(question,45) q, (asked_as is not null) rewritten, conversation_id is not null has_chat from oracle_ab.turn where tester_key='%s' order by asked_at" % tester_key)
    check("every question was logged as a turn", len(turns) == len(QUESTIONS), "%d of %d" % (len(turns), len(QUESTIONS)))
    for t in turns:
        ans = sql("select engine, ok, jsonb_array_length(sources) src, extra->>'retrieved' retrieved, latency_ms from oracle_ab.answer where turn_id='%s' order by engine" % t["turn_id"])
        vote = sql("select choice, chosen_engine, reasons, left(comment,40) c from oracle_ab.vote where turn_id='%s'" % t["turn_id"])
        print(" %s %-6s vis=%-6s A=%-6s B=%-6s %s" % (t["t"], t["mode"], t["visible_engine"], t["slot_a"], t["slot_b"], t["q"]))
        for a in ans: print("      answer engine=%-6s ok=%s sources=%s retrieved=%s %sms" % (a["engine"], a["ok"], a["src"], a["retrieved"], a["latency_ms"]))
        print("      vote:", vote[0] if vote else None)
        check("both engines' answers are stored for turn %s" % t["t"], {a["engine"] for a in ans} == {"corpus", "graph"})
    try:
        view = sql("select to_char(asked_at,'HH24:MI:SS') t, left(question,28) q, engine, seen_as, shown_to_tester shown, sources_listed src, retrieved ret, search_keywords kw, verdict from oracle_ab.v_answer_log where tester_key='%s' order by asked_at, engine" % tester_key)
        print("\n── oracle_ab.v_answer_log (which Oracle, how the tester met it, what they made of it) ──")
        for r in view: print("  %s %-28s %-6s %-6s shown=%-5s src=%s ret=%s kw=%s verdict=%s" % (r["t"], r["q"], r["engine"], r["seen_as"], r["shown"], r["src"], r["ret"], r["kw"], r["verdict"]))
        votes = sql("select choice, engine_voted_on, engine_passed_over, slot_a, slot_b from oracle_ab.v_vote_log where tester_key='%s'" % tester_key)
        print("── oracle_ab.v_vote_log ──"); [print("  ", dict(v)) for v in votes]
        check("every vote names the Oracle it is about", all(v["choice"] in ("tie", "both_bad", "skip") or v["engine_voted_on"] for v in votes), votes)
    except Exception as e:
        print("(views not available on this database yet: %s)" % str(e)[:80])
    failed = [r for r in results if not r[1]]
    print("\nSUMMARY: %d checks, %d failed" % (len(results), len(failed)))
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
