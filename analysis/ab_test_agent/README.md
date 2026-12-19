_Last updated: 2026-12-19 18:59 UTC · Claude (Sonnet 5.5) · no welcome / consent step any more: agents assert that no pop-up opens; feedback_agent stops where oracle_ab is on. Prev: 2026-12-19 17:45 UTC · Claude (Sonnet 5.5) · added feedback_agent.py (ordinary Oracle). Prev 18:00 UTC · added like_dislike_agent.py. Prev 16:35 UTC · NEW: how to run the scripted test agents against the staging site_

# Scripted test agents for the staging site

Two small agents drive the **real page** in a headless browser (Playwright) with a **synthetic** account. They exist so that "does the blind A/B round log to Neon, does it keep the two Oracles apart, does a new person see the sign-up banner and then their own banner at the bottom left" can be re-checked after every publish instead of by hand.

| Script | What it checks |
|---|---|
| `visitor.py <base_url>` | A first-time visitor: (1) the landing page shows the sign-up / sign-in banner (tabs "Create account" and "Sign in", the page behind it locked, no sample person); (2) sign-up works; (3) after sign-up the top-right initials button and the **banner at the bottom left of the sidebar** show the person's name, role and organisation, and a click opens the personal card above it, on screen. Prints PASS/FAIL per check (1a-3g) and saves screenshots. |
| `ab_agent.py [base_url] ["question" ...]` | A signed-in tester in the blind round (no consent step since 19 Dec 2026: it checks that no pop-up opens): three questions (the last two are follow-ups in one chat), a thumb on a single answer, a pair vote with reasons and a comment. Then reads the stored rows back from Neon and checks: both engines logged for every question, sources listed under each answer, each vote tied to the Oracle it is about (`oracle_ab.v_answer_log`, `v_vote_log`, `v_session_log`). |
| `like_dislike_agent.py [base_url] ["question"]` | The Like / Dislike buttons under a single answer, with one question: Like, switch to Dislike (with reasons and a comment), take it back by pressing the lit button again, a save that fails (the route is cut) must light nothing, keyboard use. After every press it reads `oracle_ab.vote` (the state that stands), `oracle_ab.press` (every press, with tester and Oracle) and the views `v_press_log`, `v_answer_log`. `AB_MODE=local` runs it on a local rig. |
| `feedback_agent.py [base_url] ["question"]` | The Like / Dislike buttons under an answer of the ORDINARY Oracle (blind test OFF; `oracle_feedback`; where `oracle_ab` is on, as on the staging site, the agent stops with a SKIP because the round answers every question there), with one question: Like, switch, take back, history, a failed save, keyboard, a reloaded chat. Reads `oracle_feedback.item` / `press` / `v_feedback_log` back after every press. `AB_MODE=local` runs it against a local server and a throw-away Postgres (no sign-in); on staging it signs in with the synthetic account and declines the blind-test welcome. One real Oracle answer. |
| `neonsql.py` | Runs SQL on Neon over HTTPS (port 443). Needed when the network blocks port 5432 (eduroam did). |
| `common.py` | Route overrides: with `AB_LOCAL=1` it serves the repo's own `user-profile.js` and the CSS fix in place of the site's copies, to test a change before it is published. |

## Setup (once)

```
python3 -m venv ~/.ab_test_agent/venv && ~/.ab_test_agent/venv/bin/pip install playwright psycopg2-binary
~/.ab_test_agent/venv/bin/playwright install chromium
```

Three private files, mode 600, **never in git, never printed** (paths can be changed with `AB_GATE_FILE`, `AB_ACCOUNT_FILE`, `AB_DSN_FILE`):

- `~/.ab_test_agent/site_gate.json`: `{"SITE_USER": "...", "SITE_PASSWORD": "..."}`, the staging site's shared password (Render env of `dev-meatCODE`).
- `~/.ab_test_agent/account.json`: `{"email": "claude-selftest-<hex>@example.invalid", "password": "..."}`. `visitor.py` creates a fresh account on every run and prints its address (never the password); run it with `AB_SAVE_ACCOUNT=1` to write that account into this file for `ab_agent.py` (and `AB_REUSE=1` to sign in with the saved account instead of signing up).
- `~/.ab_test_agent/neondb_dsn.txt`: the connection string of Neon branch `dev`, database `neondb`.

## Run

```
~/.ab_test_agent/venv/bin/python analysis/ab_test_agent/visitor.py https://meatcode.onrender.com
~/.ab_test_agent/venv/bin/python analysis/ab_test_agent/ab_agent.py https://meatcode.onrender.com
```

## Rules

- **Staging only.** Never point these at production: sign-up and the A/B round write rows.
- Accounts are `@example.invalid` and rows carry the tester code of the synthetic account; they are test data, not user data. Delete them from `accounts_dev` and schema `oracle_ab` when a round is over, with Lior's go.
- `ab_agent.py` costs two engine answers per question (plus one small rewrite call for each follow-up). Three questions is a few cents; do not loop it.
- A wait of about 15 seconds after a thumb or a vote is needed before reading the row back; a shorter wait gives a false FAIL.
- `AB_MODE=local` reads the rows from a local throw-away Postgres on port 55432 (database `ab_test`, migrations 0046, 0048, 0049 applied) instead of Neon; use it with a local copy of the server.
