_Last updated: 2026-12-19 17:45 UTC · Claude (Sonnet 5.5) · NEW: Like / Dislike under the answers of the ordinary Oracle, kept per person (switch `oracle_feedback`)_

# Like / Dislike under the ordinary Oracle's answers

Lior, 19 Dec 2026: "build it, per account" (the same buttons already existed inside the blind A/B round; see `ORACLE_AB_TEST.md`).
Retention was left to the builder: **90 days, adjustable** (see "What is stored and for how long").

## What a person sees

Under every finished answer of the Ask box (the corpus Oracle, blind test off) there are two round buttons, **Like this answer** and **Dislike this answer**.

- A press is sent at once. **The button lights only after the server has stored it**, so what is lit is what is in the person's log.
- The lit button again **takes it back** (nothing lit, status "Removed."). The other button **switches** (same row, new rating).
- A failed save lights nothing and says "Not saved. Press again to retry."
- Keyboard: both buttons are real buttons (Tab, Enter, Space), `aria-pressed` and `aria-label` set.
- A reopened or reloaded chat shows the button that stands (the page keeps `fb` and `fb_id` with the saved turn), and a new press changes the **same** log row.
- Turns of the blind test carry no ordinary-Oracle buttons (they have their own, in `oracle-ab.js`), and their engine is not "classic".

The buttons are hidden by CSS unless the switch is on (`body.ff-oracle_feedback`), so they need no timing with the switch list.

## What is stored and for how long

Schema `oracle_feedback` (migration `db/migrations/0051_oracle_feedback.sql`, additive and idempotent):

| Object | What |
|---|---|
| `item` | one row per answer a person rated: `tester_key`, `oracle` (`classic`), `conversation_id`, `question` (as asked, up to 2000 chars), `answer` (the **text as shown**, up to 20000 chars), `sources` (`[{id, title}]` as listed under the answer, up to 12), `rating` (`up`, `down`, or NULL = taken back), `created_at`, `rated_at`, `expires_at` |
| `press` | append-only, one row per press (`up`, `down`, `clear`), so a change of mind is not lost |
| `v_feedback_log` | the two joined: one row per rated answer with its press count |

- **Who:** `tester_key` is `u:<account id>` when the person is signed in (taken from the sign-in, never from the request), otherwise `s:` plus a hash of the browser token (the same key and the same token, `mc_oracle_ab_token_v1`, as the blind test). One person, one key across both features.
- **Answer text sits next to a person.** Lior accepted this for the build. Every item therefore expires: `expires_at` = last press + **90 days** (`ORACLE_FEEDBACK_RETENTION_DAYS` changes the number). The server deletes expired items (their presses cascade) as it writes, at most once an hour; a clean-up failure never blocks a press.
- **Erase one person on request:** `DELETE FROM oracle_feedback.item WHERE tester_key = 'u:123';` (presses cascade).
- **Read the log:** `SELECT rated_at, tester_key, rating, presses, question, left(answer, 120) FROM oracle_feedback.v_feedback_log ORDER BY rated_at DESC;`
- **Atomic:** one transaction per press (rating on the item and the press row together); a refused press leaves nothing behind. A press can only change an item of the same `tester_key`; a foreign `item_id` starts a new item and never touches the other person's.

## How it is wired

- `server/oracle_feedback.py`: the rules and the store (`PgStore`, `MemoryStore` for tests). One action, `press`. Body limit 64 KB (413 above). No session token and nobody signed in is a 400. A broken or missing store is a 503 "Rating is not available right now." and, for a missing schema, a log line "schema oracle_feedback missing: apply migration 0051".
- `server/meatcode_server.py`: `POST /api/oracle-feedback/press`, behind the site password (`_authorized()` runs first), answers 404 unless the switch is on, never cached.
- `app/assets/oracle-feedback.js` / `.css`: `MCOracleFeedback.attach(answerEl, turnRecord, {conversationId, save})`, called from `finalizeAnswer()` (a new answer) and `mcRenderConversation()` (a reopened chat) in `app/meatcode_mockup.html`.
- `mcLoadOracleChats()` in the page keeps `fb` (`up`/`down`), `fb_id` (a UUID) and `ab` when it rebuilds the saved turns. Without that a reopened chat shows nothing lit and the next press files a second item (found and fixed 19 Dec; covered by `tests/test_oracle_feedback.py`).
- Switch `oracle_feedback` in `Release Center/features.json`: **dev on, production off**.

## Applying it

1. Migration 0051 to the database the **staging** server uses (Neon branch `dev`, database `neondb`). Until then a press answers 503 and the page says "Not saved"; nothing else is affected.
2. Publish the patch (Release Center queue). Production gets nothing until the switch is promoted **and** 0051 is applied to the production database, which needs its own go.

## Checks that were run (19 Dec 2026)

- `tests/test_oracle_feedback.py` (23): rules, key derivation equal to `oracle_ab.tester_key`, clipping, expiry and throttled clean-up, the route behind the switch and behind the site password, the page hooks, and the page's own loader run in node (rating and `fb_id` survive a reload). Over the real `Handler`: 404 off, visitor key, signed-in `u:<id>`, 400s, 503 on a broken store.
- `tests/test_oracle_feedback_pg.py` (8, needs `ORACLE_AB_TEST_DATABASE_URL`, a throw-away Postgres): log row with text and sources, switch and take-back with history, two people kept apart, atomic write, expiry and purge with cascade, fresh retention on a new press, missing schema then migration reapplied, per-person erase.
- `analysis/ab_test_agent/feedback_agent.py` (real page, headless browser, `AB_MODE=local` against a throw-away Postgres): 21 of 21, with one real Oracle answer. Sources stored under the answer (6 of 6 with titles), Like, switch, take-back, history (up, down, clear), failed save lights nothing and writes nothing, keyboard, a reloaded chat shows the lit button and its next press changes the same item.
- On the staging site: **not yet run** (needs the publish and migration 0051 there). Then: `visitor.py` with `AB_SAVE_ACCOUNT=1` for a synthetic account and `feedback_agent.py https://meatcode.onrender.com`, which proves the presses land under `u:<id>`. On staging the blind test is on, so the agent declines its welcome ("Not now") to reach the ordinary path.

## Limits (as built)

- **Ordinary Oracle only.** The Graph Oracle tab has no buttons; the blind test keeps its own.
- **Text comes from the page.** The server stores the question and answer the page sends (it cannot recompute them), so a person can only misreport their own log. The key comes from the sign-in, not from the body.
- **Guided flow:** where the Oracle asks guiding questions, the question stored may be only the last message of the exchange.
- **Old chats:** turns of the blind test saved **before** the `ab` mark existed (earlier today) may show the ordinary buttons when reopened; their rows would say `classic`. New turns carry the mark.
- **After expiry** a lit button in an old browser chat is still lit (the page does not ask the server). Pressing the lit button unlights it (the server has nothing left to take back); pressing the other one files a fresh item.
- **Chats live in the browser.** A person on a second device sees no lit buttons there, but their log is complete.
