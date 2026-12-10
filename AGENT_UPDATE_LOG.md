## 2026-12-10 17:10 UTC · Claude (Sonnet 5.5) for Lior · per-user memory service, deliverable 1 of 5: schema (migration 0044) + RLS isolation test. Scratch Neon branch only; NOT applied to dev or production; NOT pushed

Scope (Lior, 2026-12-10): AGENT_BRIEF.md deliverable 1 only, then stop. Deliverables 2-5 (service module, API, Oracle integration, evaluation) are NOT started and wait for Lior's approval. Feature flag `user_memory` is NOT registered yet (belongs with the service/API work).
- **Setup:** worktree `/Users/lior/mc-memory-service`, branch `feature/user-memory` off `origin/dev` (7fec6ef). Its upstream was unset so a bare `git push` cannot reach `dev`. `~/mc-fix` was only used for `git fetch` and `worktree add`. **Migration number: 0044** (0039 is `0039_kg_research_logs.sql`; highest on origin/dev was 0043; main and lightrag-sandbox have nothing from 0039 up).
- **Files:** NEW `db/migrations/0044_memory_service.sql`; NEW `tests/test_memory_rls_isolation.py`; NEW `tests/memory_hnsw_post_filter_experiment.py` (an experiment, not picked up by suite discovery); this log entry.

**Findings that change the plan (need Lior):**
- **Where it lives.** `app_users` is authoritative in the ACCOUNTS database (Neon branch `user-accounts`: `accounts_dev`, `accounts_prod`), kept out of the scientific DB by design. `dev/neondb` only holds a legacy copy of `app_users` (no 0042 there). The memory tables FK to `app_users`, so they belong in the accounts DB. **pgvector is not installed in `accounts_dev` / `accounts_prod`** (it is in `neondb`, 0.8.0), so 0044's `CREATE EXTENSION vector` would install it there; production needs an explicit OK. The draft's "depends on 0015" was wrong (0015 is the LightRAG demo import).
- **Neon refuses schema-only branches on this project** (HTTP 412, legacy web-access role), so any branch inherits its parent's rows. Parent chosen: `user-accounts` (3 staging users in accounts_dev, 0 in accounts_prod; `dev/neondb` has 4 users plus Claude links and an uploaded_files table). The test runs in a fresh, empty database on the branch; the inherited databases were not read or written. Before branching I read only aggregate counts and catalog facts (`count(*)`, `to_regclass`, `pg_default_acl`, `pg_roles`); no row contents.
- **No default privileges** in `accounts_dev` / `accounts_prod` hand new tables to `anonymous`, `authenticated`, `meatcode_mcp_science_ro` or `necmettin_review_ro` (only `cloud_admin` objects in `public`, to `neon_superuser`). Test 03 re-checks this on whatever database it is pointed at.

**Changes from the 0039 draft (all reversible by a later migration):** (1) composite FKs `(import_id, user_id) -> memory_imports (id, user_id)` on raw and facts, so "same owner" is a database fact (a plain import_id FK is checked without RLS); (2) triggers: consent fields immutable after insert, import status only moves forward with `deleted` terminal, a fact's category must be one the import consented to; (3) `memory_imports` has select/insert/update policies and **no delete policy** (the row is the proof of consent and deletion; account deletion still cascades); (4) the global HNSW index is removed; (5) extra CHECKs (committed/deleted/accepted need their timestamp, non-empty text), index on `memory_access_log(created_at)` for the 90-day purge, `public.app_users` qualified, BEGIN/COMMIT with lock and statement timeouts. The migration header carries the ops step (dedicated NOBYPASSRLS role and the exact grants, `set_config('app.user_id', ..., true)` per transaction).

**HNSW measurement (synthetic, pgvector 0.8.7, 20 users x 300 facts, LIMIT 10):** with the draft's index present the planner ignored it and used the `(user_id, status)` btree: complete, exact results every time (the index was dead weight). When forced to be the only path, 18 of 20 users got fewer than 10 rows (mean 1.0); `hnsw.iterative_scan = relaxed_order` only lifted the mean to 2.0 in that forced setup. Not measured: far larger per-user volumes. I first wrote the header as if the natural case had under-returned; that was wrong and is corrected.

**RLS test result: 20/20 pass on the scratch Neon database** (PostgreSQL 17.12), connecting as a real LOGIN role created `NOSUPERUSER NOBYPASSRLS` (verified in `pg_roles`) with two synthetic users, plus a third for account deletion. Covers: RLS enabled and forced with the expected policies; each user sees only their own rows in all 5 tables, including through a vector search; cannot update or delete the other's rows (0 rows affected, owner-verified unchanged); cannot insert rows for the other or hand own rows over; cannot attach a row to the other's import; no `app.user_id`, empty, `0`, `-1` all return nothing and a non-numeric value errors (fail closed); context does not leak into the next transaction; consent fields, status order, category consent, draft expiry; the service role cannot delete the consent record even with DELETE granted; deleting an account removes only that user's memory; migration idempotent; no privilege leaks to PUBLIC or unrelated roles. Skips (20 skipped) without `MEMORY_RLS_TEST_DATABASE_URL`; refuses to run unless the database name contains "test" and `app_users` is empty. After each run: 0 users, 0 memory rows, test role dropped.
- **Negative controls (the test can fail):** with the schema deliberately broken on the scratch DB, the right tests went red: wide-open policy on `memory_facts` (6 failures), composite FK dropped from `memory_import_raw` (test 23, plus 3 knock-on count failures), consent trigger dropped (40, 41), category trigger dropped (42), a delete policy added to `memory_imports` (01, 44), a weakened policy on `memory_profile` (21, 30, 31). Restored and green afterwards. First attempt at the trigger case was invalid (the test re-applies 0044, which restored the trigger); redone with the re-apply switched off in-process.
- **Limits found and recorded, not fixed:** (a) a service role without `app.user_id` sees and deletes nothing, so cross-user maintenance jobs (expire drafts/raw, decay weights, 90-day purge) need a per-user loop or a separate path (test 33 documents it); (b) unique keys ignore RLS, so for one exact raw-row UUID another user gets "duplicate key" instead of a foreign-key error (test 23; low risk, ids are random uuids and the service looks up under RLS first); (c) any session can set its own `app.user_id`, so RLS guards against service bugs, not a compromised service role or SQL injection; (d) for facts, test 21 accepts either the policy or the consent trigger as the refusal, so it would not alone catch a missing facts WITH CHECK (tests 10, 20, 30 would).

**Scratch infrastructure (Neon project `holy-mode-78356834`):** branch `user-memory-rls-test` (`br-proud-paper-aly65soq`, child of `user-accounts`), auto-expires 2026-12-17T00:00:00Z; databases `memory_rls_test` (empty, unused) and `memory_rls_test_b` (used); branch-local role `mem_test_admin` (its password appeared in this session and works only on that branch). Nothing was deleted manually. The inherited `accounts_dev` / `accounts_prod` copies on that branch were not touched.

**Not verified:** 0044 on the real accounts databases (the apply with `neondb_owner` there, including installing pgvector); behaviour through Neon's pooled (pgbouncer) endpoint; anything about deliverables 2-5; large per-user volumes. No paid model API was called. Nothing was applied to production or dev, deployed, pushed, or opened as a PR.

**Decisions for Lior:** the five open ones in AGENT_BRIEF.md are unanswered and unguessed (raw upload retention kept at the drafted 24h; role creation on dev/prod; backup retention window; data owner and consent-text sign-off; distillation model and cost ceiling). New: (6) accounts DB vs scientific DB, and permission to install pgvector in the accounts DBs; (7) how cross-user maintenance runs (per-user loop, or a separate role/path); (8) confirm that the service never hard-deletes `memory_imports` and that an account deletion also erases the proof row; (9) whether the database should also enforce "accepted only after draft" (left to the service for now).

**Next:** Lior reviews and merges (or not). On approval, deliverable 2 (`server/memory/`).

## 2026-11-24 16:10 UTC · Yochai (PM) with Claude · Ecosystem Directory on staging (pushed to `dev`; table built on Neon dev; flag `ecosystem_directory` dev ON / prod OFF)

Daniel (23 Nov): the Ecosystem's expert answers were weak and he asked for browsing, not chat. Cause: Neon `experts` holds 3,225 people but the page showed ~155 (only authors matched to trusted papers), the Oracle never reads `experts`, and only 102 of Daniel's ~1,100 Master contacts were in Neon.
- **Data:** NEW `ecosystem_module.directory_people` (migration `db/migrations/0037_ecosystem_directory.sql`), built by NEW `pipeline/ecosystem/build_directory.py` from every `experts` batch (read from production, the most complete copy) plus Daniel's Ecosystem Master workbook (private, never committed). Public fields only: no email, relationship/outreach/LinkedIn-message data or Master group membership. `public.experts` is not modified.
- **De-duplication, high confidence only:** same ORCID / OpenAlex id / LinkedIn profile; the Master's own Contact ID -> experts.id mapping (374/374 verified); same first+last name with compatible affiliations across different source batches. Merges that would join two ORCIDs or OpenAlex ids are refused. Result: 3,225 expert rows + 3,366 Master rows -> **3,935 people**.
- **Paper links:** author names on `sources` -> exactly one person (ambiguous names and very short names skipped). 822 people now have trusted papers (relevance >= 60), against ~155 before.
- **Server:** `GET /api/ecosystem/directory` (server/ecosystem.py `directory()`, gzip, 10-min cache, flag-gated, 404 when off); bootstrap returns `directory`.
- **Page** (`app/modules/ecosystem.html`): new Directory section, the landing when the flag is on ("People" becomes "Ask"). Search as you type (name, institution, role, areas, topics; accents ignored). Filters: country, sector, topic, institution, with papers in MeatCODE, each with counts that follow the other filters. Clicking an institution or topic anywhere filters by it. Profiles add the direct LinkedIn link, websites, other affiliations and areas. Mobile top bar fixed for three sections. Flag off = the page as before.
- **Verified:** built on Neon test branch `yochai-directory-test` (child of dev); local server against it in the browser: search, filters, profiles, Ask and Radar tabs, mobile at 375px, no console errors. `node --check` passes.
- **Staging (Yochai's OK, 24 Nov 16:08 UTC):** table built on Neon dev (3,935 people, same numbers as the test branch) and the branch pushed to `dev`, together with the 19 Nov speakers-parser commit that had waited for a push. Checked on staging in Chrome (standalone page and inside the platform's Ecosystem tab): search, country filter, profile, institution filter, no console errors. Data cleanup after that check, rebuilt on dev: Master rows with a first name only are skipped (10), "Unknown" affiliations dropped, internal role tags ("Potential scientific contact", "... industry contact", the import placeholder) not shown, "Ph.D. / EMBA" suffixes stripped from names. Now 3,926 people. **Not on production:** table not built there, flag prod OFF. The Oracle does not read the directory yet.

**Next:** (1) Yochai checks staging, (2) demo to Daniel, (3) Daniel's OK to list his contacts before `ecosystem_directory.prod` is switched on and the table is built on production. Later: Oracle tool over the directory (Lior).

## 2026-11-22 05:40 UTC · Claude (Sonnet 5.5) · Dev Area: big version + last-update title, newest-first lists, trimmed text

Lior (Dev Area screenshot): newest feature at the top, sorted newest to oldest; remove unnecessary description text; a big bold title on the main page showing the current version and the last update by date and time.
- **Big title** (`app/dev/index.html`): "CURRENT VERSION / Version <7-char commit>" in very large bold type, then "Last update <weekday, date, time, zone>" in large bold (browser-local time). Data: open `GET /api/version`, which now also returns `build_time` — the newest source/doc file time under the repo (`_newest_file_time`; skips .git, node_modules, data, outputs, vendor…). On Render that is when this version was checked out/deployed (stable across free-plan sleep/wake, unlike `server_started_utc`); locally it is your last edit. It is a deploy time, not the git commit time (Render doesn't expose that).
- **Order:** Features and Screens each sort by date added (newest first), then date updated, then "registered later = newer" for same-day entries; unknown dates last. Verified against the real registry in headless Chrome (16 features + 13 screens match an independent expected order; newest: Denver 2026-11-22, user_accounts 11-21, ecosystem_crosslinks 11-19 … new_logo 07-23).
- **Text trimmed:** removed the intro paragraph, all six section hints, the two "How this works"/screens footers, the card paragraphs (docs, versions, research ops) and the research fine print, the add-form note; the read-only banner is one short line. Each row keeps name, badges, date, key, a one-line description and the dev/prod switches; the location/destination/⚠ notes are folded behind a collapsed "Details" (kept, not deleted).
- Tests: tests/test_dev_area.py (11: build-time rules incl. excluded folders, /api/version field, the page's own sort function run in node with ties/unknown dates, big-title slots, removed strings, Details kept). Suite green except 2 unrelated tests needing the `cryptography` package.

## 2026-11-22 05:05 UTC · Claude (Sonnet 5.5) · dev site still redirected to /welcome after Claude login was toggled off: root cause + sync + hardening

Lior: the Claude-login feature (`user_accounts`) is off in the Release Center, yet the dev domain still redirected `/` to `/welcome`.
- **Root cause:** the toggles had been made on a cockpit server that was started BEFORE the live-switch fix (PID started 21:42; `release-center.command` deliberately reuses a healthy running cockpit, so the earlier "restart" only reopened the page). That old server saved `features.json` only — the new cockpit's log shows no toggle at all — so six dev switches (highlight_inventory, research_reaction_network, ecosystem_module, demo_badge, user_accounts, new_logo) were OFF in the Release Center but ON on the dev site.
- **Fixed now:** the stale cockpit was stopped and a current one started (`live_dev: true`); the six saved DEV switches were written to `feature_flag_overrides` so the dev site matches the Release Center. Verified live: all six off within 4 s; `GET /` now returns the password challenge (401) instead of 302 -> /welcome; `/welcome`, `/connect`, `/api/account/me` are no longer served. To switch any back on, toggle it in the Release Center (now live).
- **Hardening:** `release-center.command` reuses a cockpit only if its `/api/flags/all` has `live_dev`, otherwise stops an older server of OURS (command contains `server/meatcode_server.py`) and starts fresh; the page shows a red-bordered "Dev switches are NOT live right now" notice when the local cockpit can't make switches live. Tests: 19 in tests/test_flag_overrides.py pass; full suite green except 2 unrelated tests needing the `cryptography` package (from another commit).
- Note: a toggle made while live writes are impossible still only saves the file (toast says "Deploy to update staging"); the notice above now makes that state obvious.

## 2026-11-22 04:20 UTC · Claude (Sonnet 5.5) · Release Center DEV toggles now take effect on the dev site without a deploy

Lior (Release Center screenshot): switching a DEV toggle does not change the feature on the dev domain — fix it.
- **Cause:** by design the toggle only saved the LOCAL `features.json` ("saved. Deploy to update staging."); the dev site reads the copy of that file it was deployed with, so nothing could change until a deploy.
- **Fix:** a DEV toggle is now ALSO written to the dev database table `feature_flag_overrides` (migration `0036`, `CHECK (env = 'dev')` so production overrides cannot exist). `load_flags()` merges those rows into the dev column on a dev server (cached 5 s); production never reads them. Admin handlers now read the file-only registry (`_read_flags_file`) so an override is never written back into `features.json`. `/api/flags/set` returns `live: true` when the database took the switch; `/api/flags/all` returns `live_dev`; the Release Center shows `dev · live` and the toast "live on the dev site now (reload it)". PROD toggles unchanged (Promote). If the database/table is unavailable it degrades to the old behaviour (file saved, toast says Deploy).
- **Needs (Lior):** restart the local cockpit (`release-center.command`) so it runs the new code, reload the Release Center page. The cockpit's `.env.dev` DATABASE_URL points at the dev database (verified by host).
- **DB:** 0036 applied to **dev** Neon only (host-checked); the mechanism verified in real Postgres (toggle off/on, prod column untouched, prod row rejected by the table, cleanup). Prod untouched.
- **Verified:** 17 new tests (merge, TTL, failure fallback, prod never reads, write SQL, real HTTP run of `/api/flags/set` incl. file never polluted by other overrides, 404 without the cockpit switch, page strings, migration CHECK); full suite green except 2 tests from commit 9bb16b6 that need the `cryptography` package, which is not installed in this Python (not related). Runbook: platform_docs/RELEASE_CENTER.md.

## 2026-11-22 05:10 UTC · Claude (Fable 5.2) · Claude link: the server can sign its own client assertion (own OIDC issuer) — Render's token has the wrong audience

After the User-Agent fix (200d264) the bare 403 was gone and Claude answered properly: `PAR refused: HTTP 400 invalid_client`, Console reason **`jwt_audience_mismatch`**. Logged claims: Render's token has `aud=api.anthropic.com`; the OAuth app accepts only `https://auth.claude.com` ("Set by Anthropic", not editable; its rule is not listed under Rules). Render documents no way to mint another audience. Federation to the Claude API itself works (two Success events through `meatcode-render-dev`). Lior chose: build a self-signed route now AND ask support.
- **New (optional, off unless configured):** with `CLAUDE_OAUTH_ISSUER` (must be `https://<host>/oidc/claude-client`) + `CLAUDE_OAUTH_SIGNING_KEY_PEM` (RSA private key, SECRET, Render dashboard only), `client_assertion()` returns a fresh RS256 JWT signed by this server: `iss` = the issuer, `sub` = `meatcode-backend`, `aud` = `https://auth.claude.com`, 5-minute life, random `jti` (single use). Overrides: `CLAUDE_OAUTH_ASSERTION_AUDIENCE`, `CLAUDE_OAUTH_ASSERTION_SUBJECT`.
- **Public endpoints (before the password gate, public keys only):** `GET /oidc/claude-client/.well-known/openid-configuration` and `GET /oidc/claude-client/jwks.json`; 404 when the feature is off or the key is unusable.
- **Unchanged:** the Render token still authenticates the back end to the Claude API (operator client). Without the two settings everything behaves as before.
- **Console side (per environment):** register a second issuer with that URL (OIDC discovery) and point the OAuth app's Client authentication at it with subject `meatcode-backend`.
- **Trade-off, to revisit:** the service now holds a long-lived signing secret. Drop it if Anthropic/Render offer a keyless audience for OAuth client authentication (support message drafted for Lior).
- `requirements.txt`: `cryptography>=42`. Tests: 238 pass (new: signature verifies against the published JWK, fixed audience, fresh jti, no private material published, off-by-default, bad key -> clean 503, endpoints public only when configured). Prod untouched.

## 2026-11-22 04:20 UTC · Claude (Fable 5.2) · Claude link: PAR was refused with a bare 403 — requests now name themselves; refusals explain themselves in the log

Lior set up the Console + Render side on dev (service account `meatcode-render`, issuer `render`, rule `meatcode-render-dev`, OAuth app MeatCODE in Testing, six env vars). `/api/account/me` -> `claude_setup.available: true`, and the federation exchange succeeds through the rule. His first Link click failed: log `PAR refused: HTTP 403 error=None desc=None`, and the app's Client authentication history recorded NO attempt — so the request never reached the OAuth server's client check.
- **Likely cause (not yet confirmed live):** `_post_json` used urllib's default `Python-urllib/x.y` User-Agent, which edges commonly refuse with a non-JSON 403. Anthropic's sample uses httpx. `_post_json` now sends `user-agent: MeatCODE-claude-link/1.0` and `accept: application/json`.
- **Diagnostics:** a refusal that is not the documented `{error, error_description}` JSON now logs content-type, server header and the first 400 chars of the reply; every PAR / token / revoke refusal also logs the client assertion's NON-secret claims (`aud`, `iss`, `sub`, lifetime, whether it has a `jti`) — never the token or signature.
- **Known next risk:** the OAuth app's expected audience is `https://auth.claude.com` ("Set by Anthropic", not editable) while Render's token is documented for `api.anthropic.com`. If PAR now answers `invalid_client`, the new log line shows the real `aud`; the fix is then a second token with that audience via `CLAUDE_OAUTH_ASSERTION_TOKEN_FILE` (already supported), or Anthropic/Render support. Also: the issuer has single-use (JTI) protection on — `jti_reused` would mean turning that off on the issuer.
- Tests: 233 pass (new: named User-Agent, non-JSON refusal kept without the assertion, JSON error unchanged, claims line never contains the token). No behaviour change for a successful link. Prod untouched.

## 2026-11-22 03:10 UTC · Claude (Sonnet 5.5) · Profile pop-out and Add-credits card made minimal

Per Lior: remove the additional text in the profile and Add-credits sections, as minimal as possible. Pop-out is now: name + email, "Claude" with its status pill, the pulsing **Add credits** button ONLY when credits are needed (or one short "Free trial · session N of 2" line during the trial), one usage line ("7 requests · 25k tokens this month"), Log out; "Connect Claude" only when not linked. Removed from the pop-out: the explanatory paragraph, Manage connection, last login/use line, Recent activity list with question previews, the add-email hint. The Oracle's Add-credits card is one sentence ("Your free sessions are used. Add credits to your Claude account to continue.") + **Add credits** + **I added credits — try again**; its 3 steps and the footnote (API credits vs chat plan, Max/Team bundled credits) are gone. Nothing server-side changed: the usage endpoint still returns last login/use and previews, and the account page still has the email/password card and the disconnect control; unlinking is still on `/connect`. A test guards that the removed strings stay out. 230 tests pass; rendered in headless Chrome.

## 2026-11-22 02:30 UTC · Claude (Sonnet 5.5) · MCP route removed; free trial sessions on our key, then credits with a guided "Add credits" step

Lior: forget the MCP connection (removed); reduce the friction of adding API credits; after the OAuth connection give the users our model for the first 2 sessions, then block and require credits with a highlighted "Add credits" button that sends them to Claude's API platform.
- **MCP removed:** `git revert` of f1c0e5c — `/connect` is the API-organization link again (single centred card), `mcp_connector` gone from `/api/account/me`.
- **Trial (our key):** for a person with a completed link, `_resolve_llm` first asks `usage_log.trial_state`: while allowed, calls go through `BilledClient(client, None, …)` (our key, no billing headers) and are logged `billed_to='trial'`, `kind='answer'|'helper'`. Defaults: 2 sessions; a session ends after 30 idle minutes or 10 answers → at most 20 free answers per linked organization (env `TRIAL_SESSIONS` / `TRIAL_IDLE_MINUTES` / `TRIAL_ANSWERS_PER_SESSION`; `TRIAL_SESSIONS=0` turns it off). If the allowance can't be proven (DB error / missing migration) it does NOT use our key.
- **After the trial:** calls bill the person's own organization. A refusal for credit (402, or 403 `user_profile_not_billable`) becomes `CreditsRequired` -> the Oracle answers with a `credits_required` SSE event (both the single-turn and guided paths) instead of "unavailable", and `claude_connections.needs_credits` is set; the next successful billed call clears it.
- **Guidance UI:** the mockup handles the new event with a 6-line branch; `account-menu.js` draws a card in place of the answer — why credits are needed, 3 steps, a pulsing filled **Add credits** button to `https://platform.claude.com/settings/billing` (new tab), **I added credits — try again** (re-asks the last question), and the note that these are API credits separate from a chat plan and that Max/Team bundled credits can't be used here. The pop-out shows "Free trial: session N of 2 · k of 10 answers used" and, when `needs_credits`, the same highlighted button. `/connect` now says up front that the first two sessions are free.
- **DB:** migration `0035_trial_and_credits.sql` applied to **dev** Neon only (host-checked); trial counting, the flag set/keep/clear rules verified in real Postgres with throwaway rows (deleted). Prod untouched.
- **Verified:** 230 Python tests pass (new: trial state rules, kinds, credit-refusal conversion incl. 403 wording, 500 stays generic, our-key-out-of-credit is not blamed on the user, trial runs on our key unbilled, hand-over to the person's org, guided event + flag + clear, never-our-key fallback). Pop-out states and the gate card rendered in headless Chrome. NOT verified: a real Claude 402 (nobody can link on dev until the Console/Render setup is done), and the "try again" button inside the real Oracle page (it uses the existing `askOracle()` + `#oracleTextarea`).
- **Cost note for Lior:** every linked organization can spend up to 20 answers of OUR key. Lower `TRIAL_ANSWERS_PER_SESSION` or `TRIAL_SESSIONS` on Render to tighten it.

## 2026-11-22 01:05 UTC · Claude (Sonnet 5.5) · Full check of dev; fixed: Claude start created orphan profiles while linking is unconfigured

Lior asked for a full self-check. Checked live (`meatcode.onrender.com`, no credentials sent): `/api/version` = commit b323a9c, env dev, `user_accounts` on; `/` -> 302 `/welcome`; welcome / connect / account serve the intended content (one Connect Claude button, no footer or Home link, slim connect with the storage notice, no external references); the GFI logo is public while `account-menu.js`, the product page and `/api/account/usage` are 401; a cross-origin POST to `/api/account/claude/start` is refused (403); `/api/account/me` reports `claude_setup.available: false` with all seven Claude settings still missing. Dev Neon: all four account tables have the expected columns, `email`/`password_hash` nullable, 12 indexes, no leftover test rows. Python suite green.
**Bug found and fixed:** while Claude linking is not configured, `POST /api/account/claude/start` still created a Claude-only profile + pending session (and used a throttle slot) before failing with 503 — one stray row appeared from Lior's click (user 6, 21:24 UTC). The route now returns 503 before creating anything; regression test added (213 tests pass). The stray empty row was deleted from dev.
Still not done (needs Lior, cannot be done from here): the Render/Claude configuration — the dev server is missing CLAUDE_OAUTH_CLIENT_ID, CLAUDE_OAUTH_REDIRECT_URI, ANTHROPIC_FEDERATION_RULE_ID, ANTHROPIC_ORGANIZATION_ID, ANTHROPIC_SERVICE_ACCOUNT_ID, ANTHROPIC_WORKSPACE_ID (and Render's ANTHROPIC_IDENTITY_TOKEN_FILE appears once the rule id is deployed). Until then no real Claude link, billed call, usage row or pop-out usage can occur.

## 2026-11-22 00:40 UTC · Claude (Sonnet 5.5) · /connect slimmed to one centred column; says up front when Claude linking isn't configured

Lior (two screenshots of /connect on the dev site): remove unnecessary info and centre the link button; "add Claude linking" (the screen showed "Claude linking isn't set up on this server yet").
- **Layout:** removed the "What happens next" / "You'll need" / "You stay in control" cards. One centred card remains: the official Link button plus two short lines — the Admin/Billing + API-billing requirement, and the notice that questions and answers are saved on the person's profile (kept on purpose: it is the disclosure for the storage change). A test now guards that the notice stays.
- **Linking itself is configuration, not code:** the dev server has none of the Claude settings (`CLAUDE_OAUTH_CLIENT_ID`, `CLAUDE_OAUTH_REDIRECT_URI`, the four `ANTHROPIC_*` federation ids, Render's `ANTHROPIC_IDENTITY_TOKEN_FILE`), and the OAuth app / federation rule can only be created in the Claude Console and Render dashboard by an admin. Nothing was set from here. What changed: `/api/account/me` now returns `claude_setup` to everyone (`available`, and on non-prod servers the NAMES of what is missing), so a signed-out visitor sees "Linking Claude isn't switched on for this server yet" with the missing list instead of clicking into an error; production never names config.
- Tests: 212 pass (new: slim layout + notice kept, setup status for visitors, dev lists missing names, prod does not). Rendered both states in headless Chrome. Pushed to `dev`.

## 2026-11-22 00:10 UTC · Claude (Sonnet 5.5) · Each billed answer is tied to that Claude user; last login + last use kept in Neon

Lior: make sure the Claude credentials are kept in Neon as user credentials with last login + last use, so each answer and use session with its input is connected to that specific Claude user.
- **What "Claude credentials" are here:** no secret exists (by design). The ids Claude issues — `user_profile_id`, `connection_id` — are in `claude_connections` (+ `linked_at`). New: `claude_connections.last_used_at` (stamped on each successful billed call) and `app_users.last_login_at` now also set when the Claude link completes (previously email logins only).
- **Each billed call row (`app_usage_log`, migration `0034_claude_user_log.sql`)** now carries `user_profile_id` + `connection_id` (as at call time), `session_ref` (first 12 hex of the session hash, never the cookie), and for answers the person's input (last user message, ≤4000 chars) and the answer text (≤20000). Helper `create` calls (decision / consensus / intent) log counts only. Implementation: `BilledClient` reads the last user message and the stream's final message; `PgUsageStore.record` inserts the row and stamps `last_used_at` in one transaction; `/api/account/usage` adds `last_login_at`, `last_used_at` and a 90-char preview of the person's own question per recent item — never the stored answer; the pop-out shows them.
- **Privacy decision made on Lior's request, flagged:** earlier the log was counts-only; now questions + answers are stored under a named person. `/connect` discloses it ("saves the questions you ask and the Oracle's answers on your profile…"). Not built yet: person-initiated deletion and a retention period — recommended before this leaves dev. Runbook updated.
- **DB:** 0034 applied to **dev** Neon only (host-checked, additive). Real end-to-end row verified with throwaway data through the real `BilledClient` → `PgUsageStore` path (profile + connection ids, session ref, input, answer, last login/use, snapshot hides the answer), then deleted. Prod untouched.
- **Verified:** 211 Python tests pass (new: answers log input/answer text and helpers don't; block-style content and failed streams; snapshot privacy; billed `/api/ask` row carries profile/connection/session/input/answer and stamps last use; Claude link completing records a login). **Not verified:** with a real Claude call (needs the Render/Claude setup) — in particular that the SDK's final message is available at stream close in production (guarded: if not, the row is still written with counts and no answer text).

## 2026-11-21 23:55 UTC · Claude (Sonnet 5.5) · "Home" link removed from /connect and /account headers

Per Lior's screenshot: removed the top-right "Home" link from `/connect` (and, for consistency, the "Home" button from `/account`). Both headers keep the GFI Israel + MeatCODE lockup, which still links to `/welcome`; `/connect` keeps its "Account" link for signed-in people. Tests: 207 pass.

## 2026-11-21 23:40 UTC · Claude (Sonnet 5.5) · Claude-first onboarding: one Claude button, then your name (no account form)

Lior (screenshot of `/connect` on meatcode.onrender.com): instead of "Create account / I already have one", just a connect-to-Claude button; after Claude, the person writes their name to tie it to the Claude connection. Built:
- `/connect` for a new visitor shows only the official "Link your Claude organization" button (steps: Link Claude → Your name → Ask the Oracle) with a small "Signed up with an email before? Sign in" link for existing accounts. Clicking it creates a credential-less Claude-only profile + a PENDING session (new `app_sessions.pending`) and starts the link; a pending session grants nothing — `_authorized`/`_session_user` ignore it, only the link callback and `/api/account/claude/start` read it. Callback success activates the session; denied/expired leaves the visitor signed out. Then the name step (`POST /api/account/profile`, 2–80 chars) → done.
- Honesty about Claude: the OAuth link returns only an opaque connection id — no name, email or org name — so the name is typed by the person.
- Recovery: profile is bound to the browser session; `/account` gains "Sign in from other devices" (`POST /api/account/credentials`: add email + password to a Claude-only profile). Pop-out and account page handle profiles with no email.
- Safety: anonymous starts throttled 8/IP/15 min; unfinished Claude-only profiles purged after a day (best-effort at each start); credentials/name endpoints need a real session.
- DB: `0033_claude_first_accounts.sql` (email + password_hash nullable, `app_users.claude_only`, `app_sessions.pending`) applied to **dev** Neon only (host-checked); real-store lifecycle verified with throwaway rows (pending ≠ sign-in, activation, name, credentials + another-device login, taken email 409, purge of an old unlinked profile), all deleted. Prod not touched.
- Verified: 207 Python tests pass (new/rewritten: anonymous start gives no access, completed link grants access then asks for a name, declined link stays signed out, throttle, credentials + second-device login, cookie-lost callback). Pages syntax-checked; signed-out and name screens rendered in headless Chrome. NOT verified: the real Claude approval round trip.
- **Policy change to decide (also in the runbook):** the Claude-first path is not behind `SIGNUP_INVITE_CODE`. Anyone who completes a Claude approval (Admin/Billing of a paying org) gets in; until the OAuth app is published only its Test-users list can. Also each abandoned click leaves one orphan user profile in our Claude org.

## 2026-11-21 22:50 UTC · Claude (Sonnet 5.5) · Profile pop-out + per-user usage log; landing no longer treats the shared password as "connected"

Lior (screenshot of the landing at meatcode.onrender.com): why does it say "Open MeatCODE"? The landing is meant to make sure each person is connected to their own Claude account and has their own profile with their own log; and a profile banner/UI that pops out on click showing the Claude connection, usage and Log out (back to the welcome screen).
- **Why it said Open MeatCODE:** my 23:55 change swapped the button for anyone whose request carried the cached shared password (`team`). Removed: the landing button is "Open MeatCODE" only for a signed-in individual who has linked Claude; everyone else sees Connect Claude.
- **Profile pop-out:** new `app/assets/account-menu.js`, loaded by the mockup with one script tag. The hard-coded demo profile card (`.user-card`, ~10 scenes) becomes the signed-in person's card (name, email, initials, "Claude connected/not connected"); click opens a pop-out: Claude status + Connect/Manage, usage this month (requests, input/output tokens) + recent activity, Log out -> `/welcome`. Esc/outside click close it, keyboard accessible, textContent only. Shared-password team members keep the demo card text but get a small "shared access" pop-out with a Use-your-own-Claude button.
- **Usage log:** migration `0032_usage_log.sql` (`app_usage_log`, metadata only: route, model, tokens, ok/error), `server/usage_log.py`, `BilledClient` now reports each billed call's token counts to a best-effort recorder (a logging failure never affects an answer), `GET /api/account/usage` (own rows only; `available:false` if the table is missing). Account-page Sign out also returns to `/welcome`.
- **DB:** 0032 applied to **dev** Neon only (host-checked, additive); real store round-trip with a throwaway user verified, then deleted. Prod not touched.
- **Verified:** 196 Python tests pass (new: usage recording through the real server path, privacy of `/api/account/usage`, recorder failure safety, menu script served only to signed-in people); menu script syntax-checked and the pop-out rendered in headless Chrome in all three states. NOT verified: the pop-out inside the real product page on dev (it needs an individual sign-in, which needs `SIGNUP_INVITE_CODE` on the Render dev service) and real token counts from a real billed call (needs the Claude link set up).
- **Not done / for Lior:** nothing yet forces the product to require a linked individual — shared-password access still opens it (that keeps dev usable while Claude linking is unconfigured). A switch that sends unlinked visitors back to `/welcome` can be added once linking works.

## 2026-11-21 00:20 UTC · Claude (Sonnet 5.5) · Landing: footer and top-right button removed

Per Lior's screenshots: removed the landing footer (the "Owner: … · Built by …" credit and the "Team member? Sign in with the shared password" link) and the top-right "Connect Claude" button; the hero "Connect Claude" under the intro is now the only button. Interpretation taken: image 2 was the hero button to keep, "the upper" one was the nav twin to drop. Consequence: the landing no longer links to the shared-password sign-in. A team member whose browser already has the password cached still gets "Open MeatCODE" in place of Connect Claude; otherwise they go to `/app/meatcode_mockup.html` directly (that prompts for the password). Tests: 185 pass (new assertions: exactly one button, no footer). Pushed to `dev`.

## 2026-11-21 23:55 UTC · Claude (Sonnet 5.5) · `/` now lands on `/welcome` for everyone (with the flag on)

Lior did not see the welcome page as the dev domain's landing. Cause (from the code; the dev URL is private so it was not probed): `/` only redirected to `/welcome` for visitors who were not already authorized, and a browser that has the shared password cached counts as authorized, so it still went straight to the product. Now, with `user_accounts` on, `/` always redirects to `/welcome`; `/api/account/me` gained `team` (true for a valid shared-password request) and the landing shows "Open MeatCODE" instead of Connect Claude for team members. Deep links (`/app/meatcode_mockup.html`) are unchanged. Tests: 185 pass (team test updated to the new behaviour). Also check on the dev service: `/api/version` shows the deployed commit and `env` (expect `env: dev`), and Render's dev service is on the free plan so the first request after idle is slow.

## 2026-11-21 23:30 UTC · Claude (Sonnet 5.5) · GFI logo embedded in the account pages; local copies synced

Lior opened `app/welcome.html` from disk (`file://`) and still saw the old landing: the earlier revision only went to `dev` (clean checkout), and a root-absolute logo path can't load from `file://` anyway. The GFI logo is now embedded as a data URI in `welcome.html`, `connect.html` and `account.html` (works from the server and from a file), and the same three pages + the `/connect` routing/flag were copied into Lior's local folder so the local copy matches `dev`. Tests: 185 pass. Note: opened from disk only the static look works — links such as Connect Claude need a server (`Release Center/run-local.command`, or the dev site).

## 2026-11-21 23:10 UTC · Claude (Sonnet 5.5) · Landing page revised per Lior's screenshots

`app/welcome.html`: (1) GFI Israel + MeatCODE lockup in the header (existing `app/assets/gfi_logo.png`, divider, MeatCODE wordmark); the same lockup now heads `/connect` and `/account`. (2) One button, "Connect Claude" -> `/connect` (nav + hero); the Sign in and both Create account buttons are gone; if the visitor is signed in and already linked it reads "Open MeatCODE", and signed-in visitors also get an Account link. (3) The "Bring your own Claude" box is removed (the explanation lives on `/connect`). (4) Copy: "MeatCODE is an open-source, free platform for the alternative-meat sector…" (wording per Lior). Server: `/app/assets/gfi_logo.png` is now served without the password gate when `user_accounts` is on (public brand asset the pre-sign-in pages need); every other asset stays gated. Consequence to know: with no sign-in button on the landing, a returning user clicks Connect Claude and meets "I already have one" on `/connect`. Tests: 185 pass (new: one button / no create-account / new copy / logo public but other assets gated); landing rendered in headless Chrome and checked. Pushed from a clean `origin/dev` checkout.

## 2026-11-21 22:40 UTC · Claude (Sonnet 5.5) · Dedicated "Link your Claude organization" screen (/connect) + flag ON in dev

Lior: landing didn't introduce a screen to log in to Claude with a special UI — create it. (The dev site showed no new screens mainly because the flag was OFF.) Added `app/connect.html`: a 3-step flow (Account → Link Claude → Ask the Oracle) with Anthropic's official "Link your Claude organization" button (logo + colours from platform.claude.com/docs/en/manage-claude/oauth-apps/branding-samples), what-happens-next, who-can-link, control + data-retention notes, a linked/success state with Unlink, and clear unavailable/error states. Flow now: landing CTAs -> `/account?next=/connect` -> after sign-in/up `/connect` (or the product if already linked) -> Claude approval -> callback lands on `/connect?claude=…`. `?next=` is whitelisted to two own paths. Account page's Connect button opens `/connect`; the Oracle's 402 message points to `/connect`. Flag `user_accounts` is now **ON in dev, OFF in prod** (`Release Center/features.json`) — on dev, `/` for visitors without the shared password redirects to `/welcome`; the page links back to the shared-password sign-in for the team.

Verified: 183 Python tests pass (new: `/connect` is served, uses the official button, loads nothing third-party, landing links to it; callback now lands on `/connect`); page scripts parse, no missing element ids; each state rendered in headless Chrome and checked by eye. NOT verified: the real Claude round trip (still needs Render OIDC + Claude OAuth app + env vars — runbook); Render dev needs `SIGNUP_INVITE_CODE` set before anyone can create an account. Built from a clean `origin/dev` checkout again (local folder diverges — see the 22:05 entry).

## 2026-11-21 22:05 UTC · Claude (Sonnet 5.5) · Accounts change pushed to `dev` (commit 710f4d4) from a clean checkout

Lior asked to deploy to dev. The local working folder could not be published as-is: its `dev` is 32 commits behind `origin/dev` (last local commit 2026-10-29) and its tree holds other people's uncommitted/untracked work (e.g. `server/graph_oracle.py`, Denver, user-research changes) that is not on `origin/dev`; `deploy-dev.command`'s `git add -A` would have published all of it unreviewed (and its own ancestry check would have refused). Instead the accounts change was re-applied onto a clean `origin/dev` checkout (17 files, every anchor asserted), tested there (182 Python tests pass, incl. the 53 new), committed with only those files and fast-forward pushed to `dev` -> Render rebuilds staging. Flag `user_accounts` is still OFF, so staging behaves as before until it is switched on.

**Heads-up for whoever reconciles the local folder:** (1) it still has its own, different copy of these files — pull `origin/dev` into a clean clone or reconcile deliberately, do not blind `git add -A`. (2) The local `server/meatcode_server.py` also routes `/api/graph-oracle/ask` through `_resolve_llm()`; `graph_oracle` is not on `origin/dev`, so that one-line guard was NOT part of this push. When graph oracle is merged, keep it, otherwise signed-in individuals would reach it on our key. (3) The dev site URL is not recorded in the docs I searched, so I did not verify the rebuild over HTTP.

## 2026-11-21 21:40 UTC · Claude (Sonnet 5.5) · Migration 0031 applied to DEV Neon

Applied `db/migrations/0031_user_accounts_claude_link.sql` to the **dev** database only (host checked against `.env.dev` before running; prod untouched) with `pipeline/apply_sql.py`, `DATABASE_URL` taken from `.env.dev` so the default `.env` (prod) was never used. Created `app_users`, `app_sessions`, `claude_connections` and 5 indexes; none existed before. Then ran the real `PgStore`/`PgLinkStore` SQL once against them with a throwaway user (sign-up, session lookup, login, single-use pending state, link, revoke, logout) — all behaved as the fakes did — and deleted it; all three tables are empty. Flag `user_accounts` is still OFF. Prod migration NOT applied. Next: Render OIDC + Claude OAuth app per `platform_docs/CLAUDE_LINKED_BILLING_SETUP.md`.

## 2026-11-21 21:20 UTC · Claude (Sonnet 5.5) · Individual accounts + "Connect your Claude organization" (built, ships dark)

**Asked by Lior:** check Render first; if it works, link Claude OAuth to it and give the landing page and individual user login a dedicated interface with a "connect with Claude" option, so each person's tokens are used from their own account.

**Render check — result:** Render's managed OIDC supports Anthropic (changelog 2026-07-24) and delivers the identity token via `ANTHROPIC_IDENTITY_TOKEN_FILE`, which is what Anthropic's Linked billing needs for the back end's identity. Requirement: a **Pro (or higher) Render workspace** — the plan of Lior's workspace is not visible from here. Built on that basis. The one thing that could still block it is the OAuth app's *expected client-assertion audience* (see runbook, open risk 1) — only visible in the Claude Console after the app is created.

**What was built (all behind new flag `user_accounts`, OFF in dev and prod):**
- `db/migrations/0031_user_accounts_claude_link.sql` — `app_users`, `app_sessions`, `claude_connections`. **Not applied.**
- `server/user_accounts.py` (new) — email+password accounts, scrypt, cookie sessions (token stored only as SHA-256), invite-gated sign-up (`SIGNUP_MODE`/`SIGNUP_INVITE_CODE`, default invitation-only), per-IP + per-email throttle, same-origin check.
- `server/claude_link.py` (new) — Claude Platform OAuth "Linked billing": user profile in our org → PAR → approval redirect → code exchange → `connection_id`; revoke; `BilledClient` that adds `billing_policy` + profile headers. Stores no Claude token.
- `server/meatcode_server.py` — `_resolve_llm()` decides who pays on every LLM route (`/api/ask` single+guided+consensus, `/api/graph-oracle/ask`, `/api/ecosystem/intent`, `/api/consensus-demo`): team (Basic Auth) → our key, unchanged; signed-in individual → only their linked org, else `402 connect_claude`, **never our key**. New routes `/welcome`, `/account`, `/login`, `/api/account/{me,signup,login,logout,claude/start,claude/unlink}`, `/claude/billing/callback` are installed by an "accounts layer" block after the Handler class, so `do_GET`/`do_POST`/`_authorized` keep their original bodies (existing AST-extracting tests stay green).
- `app/welcome.html`, `app/account.html` (new, self-contained) — landing page; sign in / create account; Connect / Disconnect with honest requirements text. `app/meatcode_mockup.html` — one line: a 402 from `/api/ask` shows a clear "connect your Claude organization" message instead of raw JSON.
- `Release Center/features.json` (flag, dark), `render.yaml` (commented env names), `requirements.txt` (`anthropic>=0.99`), `platform_docs/CLAUDE_LINKED_BILLING_SETUP.md` (runbook: Console/Render steps only Lior can do, decisions, open risks).

**Verified:** 211 Python tests run — all pass except `test_mcp_hosted` (needs the `jwt` package, not installed here; unrelated). 53 are new (`tests/test_user_accounts.py`, `test_claude_link.py`, `test_accounts_server.py`, helper `tests/accounts_fakes.py`), including an end-to-end run of the real Handler over a local HTTP server: landing redirect, pages, sign-up/session, shared-password flow unchanged, flag-off = no new routes, team → our key, individual unlinked → 402 and nothing spent, individual linked → billed to their profile and never our key, revoked → 402, callback fixed-vocabulary redirects. The mockup's 19 inline script blocks parse. Node UI tests `test_oracle_answer`/`test_oracle_evidence` pass; the other `.cjs` tests can't run here (need `playwright`/jsdom, not installed).
**NOT verified:** anything against the real Anthropic/Render services — the full link round trip, the audience question, `ANTHROPIC_API_KEY` coexisting with federation, the SDK's `user_profiles` fallback. The runbook's step 7 is the first real run.

**Cross-territory note (ROLES.md):** this change spans Full-Stack (`server/`, `render.yaml`, Release Center), Data (`db/` migration) and UI/UX (`app/` two new pages + one line in the mockup) at the PM's explicit request in one session. The migration needs the Data Engineer's/Lior's review before it is applied; the two pages are a first pass for the UI/UX Designer to restyle.

**Next (Lior):** confirm Render workspace is Pro; apply the migration to dev; follow the runbook (Render OIDC → Claude OAuth app → env vars → flip `user_accounts` on dev → `deploy-dev.command` → test as a customer). Decide sign-up policy and custom domain (Anthropic needs a DNS-proven homepage domain to publish the app) before prod.
## 2026-11-19 11:16 UTC · Yochai (PM) with Claude · Speakers on staging data + parser fitted to the agent's entries

- **Sheet:** the agent's 19 Nov re-run made its OWN "Speakers / instructors" column (Events AD, Courses AC) and filled it.
  The empty one added earlier at the end of each tab was deleted, because a duplicate header makes `reviewed_inbox` reject the tab and stops
  the whole daily publication. The header note now sits on the remaining column.
- **Staging data (Yochai's explicit "publish now"; Neon dev branch `br-orange-fog-alnxovak` only):** a staging-only patch.
  - **What changed:** one SQL UPDATE added `f["Speakers / instructors"]` to the 5 approved items in the existing 18 Nov edition that have speakers in the
    sheet: EVT-pangborn-2027, CRS-ucdavis-introsensory-coursera, CRS-psu-sensory-gradcert-2027, CRS-nottingham-foodflavour-2027 and
    CRS-vwa-thermalprocess-2027.
  - **What didn't:** the counts (6/5/27/14/7) and `checked_at` (2026-11-18 20:03:49Z), so the next regular sync of a newer sheet
    revision replaces this edition as usual. Production has 0 rows with speakers.
  - **Why a patch and not a full edition:** a full `publish_inbox.py --sql` statement (~65 KB of base64) can't reliably go through the connector.
- **Page (`ecosystem.html`):** the real entries broke the first parser. "Kirkmeyer (Faculty, …; Senior Manager…, Kroger)" was split in two,
  and "Professor Don Mottram" read as first name "essor". Entries now split on ";" outside parentheses only. Titles and post-nominals
  (Professor/Prof/Dr/Mr/Ms…, ", Ph.D.", MBE) are dropped for matching, and unmatched entries are listed as written.
  - **Verified** against the real staging edition, served locally: Penn State 3 people, Pangborn 11 entries (with a nested parenthesis), VWA 2.
    A test-only "Prof. Dr. Khizar Hayat, Ph.D." links to his profile. No JS errors.
- **Reality:** none of the speakers on approved items is in the experts DB, so staging shows them as names without profile links.
- **Not pushed yet:** this parser fix is committed locally and waits for Yochai's OK to push to `dev`.

## 2026-11-19 10:58 UTC · Yochai (PM) with Claude · Ecosystem cross-links behind flag `ecosystem_crosslinks` → pushed to dev (staging)

Yochai wants to show this to Daniel before anything goes public. Production is promoted almost daily (17 and 18 Nov),
so anything on `dev` would go public with the next promotion.
- **Flag:** the cross-links now sit behind the new flag **`ecosystem_crosslinks`** (`Release Center/features.json`: dev ON / prod OFF, status preview).
- **Server:** `server/meatcode_server.py` adds `crosslinks` (the flag for this environment) to `GET /api/ecosystem/bootstrap`.
- **Page:** `app/modules/ecosystem.html` reads it as `XL`. With the flag off, the page behaves exactly as before: plain author text,
  exact-name "New on the Radar", no Speakers / Taught by / institution / "Speaking and teaching" blocks, and the raw
  column hidden. Only the cross-month date fix applies either way.
- **Verified** against the local stand-in server, with the flag on and then off:
  - **Flag on:** 13/27 articles link authors, the speakers block and the profile block both show, and there are no JS errors.
  - **Flag off:** 0/27 articles link authors, there are no new blocks, and the raw column stays hidden.
  - **Tests:** `tests.test_ecosystem_inbox` and `tests.test_dashboard_feature_flag` pass (7 tests).
- **Published (Yochai's explicit OK):** branch `yochai/entity-links` fast-forwarded onto `origin/dev` (72bf917 → this commit). Render rebuilds the staging site `meatcode-dev`.
  Production is not touched, and `prod` stays OFF until Yochai switches it on.
- **Data:** Yochai asked the agent to re-run on 19 Nov to fill the blank cells. The inbox sync must carry the new optional
  column for speakers to reach staging's Neon dev branch.

## 2026-11-19 10:47 UTC · Yochai (PM) with Claude · Ecosystem cross-links: people ↔ articles, events, courses (branch yochai/entity-links, not deployed)

Hila asked in the 16 Nov demo (Gal & Hila): a researcher's profile should show not only papers but also the
courses they teach and the events they speak at, and an event or course should show its people. Yochai told Lior
about it on 18 Nov and chose to build it himself. Work is on the local branch `yochai/entity-links`, cut from `origin/dev` 72bf917.
Git was run here with Yochai's explicit OK. Nothing is pushed or deployed.

- **Sheet (Agent Inbox, 19 Nov):** new column **Speakers / instructors** at the end of Events (AH) and Courses (AG),
  with a header note giving the format `Name (role, affiliation); …`. It sits at the end so the agent's positional writes don't shift.
  The agent's Spec & Runbook (stages 3 and 4) now tells it to fill the column. The Cowork task's own prompt still has
  to be updated by hand.
- **`server/ecosystem_inbox.py`:** new `OPTIONAL` map. "Speakers / instructors" is published for Events and Courses
  when the tab has it, and it is never required, so a renamed column can't stop the daily publication.
  "Database people involved" stays out because it names private Master contacts. `tests/test_ecosystem_inbox.py` gained a test for it, and all 3 tests pass.
- **`app/modules/ecosystem.html`:**
  - **Article sheets:** the authors that match People are now buttons that open the profile.
  - **Event and course sheets:** a "Speakers" / "Taught by" block shows matched people as faces with their role. Names that don't match are listed as plain text.
  - **"From <institution> in MeatCODE":** people whose org matches the organiser or provider, labelled as not necessarily involved.
  - **Profiles:** a "Speaking and teaching" block, plus a KPI, lists upcoming visible events and courses with the person's role.
  - **Name rule:** an exact full name, or a unique surname + identical first name. A shortened first name or a bare initial also needs the same institution. "Don Mottram (Reading)" therefore finds Donald S. Mottram, but "Xin Li" doesn't link to Xinjing Li, which a first draft did.
  - **Institution rule:** only connector words are dropped, so "Tianjin University" ≠ "Tianjin University of Science and Technology". Sub-unit clauses such as ", School of …" are ignored.
  - **"New on the Radar":** the profile block uses the same name rule.
  - **Fixed:** cross-month event dates showed "27–1 Jul 2027"; they now read "27 Jun – 1 Jul 2027".
- **`pipeline/ecosystem/README.md`:** documents the optional column.
- **Verified in a browser** against a local stand-in server (scratchpad only, not in the repo). It served the repo, the real reviewed inbox from Neon
  (`ecosystem_module.inbox_snapshot`, 18 Nov) and the 8 Oct offline people.
  - **Real data:** 13 of 27 articles now link at least one author. All links are exact-name matches except the one false link, which was then removed.
  - **Test-only speaker values:** exact, initial + institution, short name + institution and short name without institution all behave as designed.
  - **Test-only provider:** "Jiangnan University, School of …" gives 17 people, showing 8 faces plus "9 more".
  - **Checks:** profile ↔ item navigation works both ways, the people search still works, and there are no JS errors.
- **Not verified:** the real server and the live `/api/ecosystem/people` path (no local `.env`). These run on staging after a push.
- **Data reality:** none of today's approved events or courses has an organiser or provider whose institution has people
  in the People directory, and no speakers are filled yet. The new blocks will stay empty until the agent fills the column
  (first run Wed 25 Nov) and rows get approved.
- **Next:** merge into `dev` → staging check → promote. The daily inbox sync will carry the new column once this code is on the branch it runs from.

## 2026-11-18 09:10 UTC · Codex · Compact Oracle sources and visible next steps live

Implemented Lior’s accepted specification in source38c1cda4f7eb916ea72c829e343c3157f4511792 on codex/oracle-compact-sources. Two source cards initially (existing retrieval order), remaining cards controlled by the same Expand answer / Show less disclosure; each complete card is a native publisher link or one metadata fallback button, without underlining or separate Details/PDF button. Existing consensus colors/counts retained. Normal and guided instructions now require Next step in the visible brief before the detail marker; removed the contradictory guided last-paragraph/Follow-ups instruction. Older explicit Next step paragraphs move into the brief without changing stored text or inventing a recommendation; actions crossing the legacy word cap stay whole. JS tests, six offline Python tests, compilation,19 inline-script parses and real local browser checks passed:2→6→2 sources, independent turns, prose-free detail, replay, full-card padding hit targets and no underlines/PDF controls. Screenshot data/verification/oracle-compact-sources-20261118/collapsed-local-fixture.jpg uses sample data. Dev dep-dbumlfgu01pc73f6ae10 and prod dep-dbumm2ivcj2c738v7k4g terminal live, exact source/health200 confirmed, release-window error-level logs empty. Scoped canonical merge preserved unrelated local graph/chat-state work. No schema, retrieval, Denver, capture, flags, credentials or MCP changes; live model/PDF checks remain skipped. Details platform_docs/ORACLE_COMPACT_SOURCES.md.

## 2026-11-17 20:32 UTC · Codex · Oracle evidence access, complete consensus and Denver placement live

Released cc9abdaf82bec147b424697648b347cafb6ef541 on isolated codex/oracle-evidence-access. Native publisher/DOI links on full source titles and known citations; modal Details/PDF with explicit open-PDF check, safe URLs, cached metadata fallback and higher stacking. Fixed agree/support mismatch; counts derive from per-source rows for all displayed sources, with Supports/ Opposes/Neutral colors and explicit Not assessed for missing/invalid results. Saved bibliography/assessment metadata retains links/colors on new-history replay. Removed Try next, related-molecule requests and answer cross-links; kept Expand answer and source controls. Denver note/rating/idle panels below character, reserved desktop space and compact-screen flow. Six Python tests, JS checks, two existing SSE regressions,19 inline scripts, bundle consistency and local browser checks passed, including PDF fixture download and zero automatic PDF lookups. Neon read confirmed source315 DOI10.1016/j.foodres.2025.118315; exact publisher link in platform_docs/ORACLE_EVIDENCE_ACCESS.md. Lior skipped live Unpaywall test after review rejection; no live PDF or Claude quality claim. Dev dep-dbubhprbc2fs73a425u0 and prod dep-dbubibou01pc73enpeh0 terminal live, exact version and health200 on both; release-window error-level logs empty. Canonical scoped merge preserves unrelated local code. No schema, capture, flags, retrieval or hosted MCP changes.

## 2026-11-17 15:35 UTC · Codex · Oracle short answers and expansion live

Implemented Lior’s explicit request in website source7081ab48021eb3dbd053824bcc535f4c897d36e0. Shared style asks for a practical 2–4-sentence opening (≤100 words), essential qualifications visible, optional supporting detail behind Expand answer / Show less. Standard and guided SSE paths strip the internal separator and emit an additive boundary; guided parameter recap follows the short answer. Native disclosure preserves keyboard focus/open state during streaming; plain answer and optional boundary survive local history replay (12k per-turn cap). No extra model call on expansion. Four Python tests, JS cases, two existing SSE regressions, 19 inline-script parsing, and local browser checks passed, including citations, short/legacy responses, slow streams and 5,443-character replay. Lior explicitly skipped the live Claude style test; no measured answer-quality improvement claimed. Dev dep-dbu76hajnfac73e69c5g and prod dep-dbu77q5bedkc73f6b4ig are terminal live; public version confirmed exact source and health200 on both (configuration checks only). Scoped source also merged into canonical, preserving unrelated local turn-state/sync edits. Retrieval, model selection, schema, flags, production research data and separately hosted MCP unchanged. Details platform_docs/ORACLE_SHORT_ANSWER.md; labeled fixture images under data/verification/oracle-short-answer-20261117/.

# MeatCODE — Agent Update Log

## 2026-10-29 · Project Coordinator · Production-only log cache and internal/browser controls — live

User narrowed scope to production input only and explicitly selected internal-browser exclusion
plus recognized-bot blocking. One active cache: research_prod. Development capture disabled in
Render and user_testing.dev; own research URL cleared, strict routing retained; newly created
development writer changed to NOLOGIN. Empty research_dev database retained inactive, not deleted.
Migration0022 enforces environment=prod on all six production research tables. No data deleted.

Dashboard/journey/transcript/operations default to prod and reject dev before queries, including
localadmin. Frontend has one disabled Production data only source and never requests dev. The
owner-authorized dev-login access remains, reading production via the restricted reader role.
Capture additionally requires actual APP_ENVprod, RENDERtrue, production hostname and HTTPSOrigin;
local processes with defaultprod settings cannot collect. Normalproduction mode remainsautomatic
post-login. Internal-testing switch persists host-onlySecurecookie/localstorage, stops all current
tabs, withdraws own active sessions and reloads excluded; explicitoff resumes policy. Recognized
bot/automation UAs and webdriver are suppressed. Unknown bot identification is heuristic; shared
login cannot establish individual identity. Old unclassified records are retained, not guessed.

All97 checks passed. Positive DB fixtures ran only on inactiveQA and rolledback; production's
negative dev-row probe was rejected, storing nothing. Four browser suites plus dedicated switch,
two-tab, misconfigured-dev and automation smokes passed. Actual localAPI configuration disabled,
intake404, devdashboard400, prodread200. Production verifyCLI nowSELECT-only with0fixturewrites.
Runtime d52c422 verified on both sites; dev dep-dbhoqkks728c73dffn90, prod dep-dbhore7avr4c73a75qpg.
Production cache flag ON, dev OFF. User must enable Internaltesting in each own production browser.
No scientific-data, model-key, existing-login-credential or parent permissions changed.
Details: platform_docs/PRODUCTION_RESEARCH_ONLY.md; private verification under ignored data/verification.

## 2026-10-29 · Codex · More visible chat delete control — local

Replaced the small trash glyph with a bold cross. Delete buttons now have full opacity,
dark text, a persistent tinted background and visible border; hover becomes a solid teal
button. Existing deletion/persistence and keyboard focus remain unchanged. Inline JavaScript
syntax checked. No deployment performed.


## 2026-10-29 · Demo verification · Live five-client report reviewed
Confirmed five completed production Oracle requests in five-users-20261029T174811.json, each HTTP
200, done event and six sources, no error event or foreign marker. Starts within 1.214 ms; first
text mean 5.214 seconds, completion mean 23.314 seconds, slowest 26.78 seconds. One successful
single-turn batch only; browser isolation, guided mode, ten-user and sustained load remain untested.
Detected our harness stripped all leading spaces from SSE data fields; corrected to remove at most
one protocol separator space. Added whitespace regression assertion; both local server tests pass.
Original JSON preserved. No live rerun, deployment, Git or database changes performed.

## 2026-10-29 17:47 UTC · Codex · DEV branding and discoverable Oracle deletion — local

Added server-verified DEV badges beside MeatCODE on all18 application topbars and the Live
Insights dashboard. Badge requires /api/version env=dev, independent of visibility flags;
unknown/prod environments stay unlabelled. Dev Area has a small DEV badge beside its MeatCODE
return link. Oracle delete is now an always-visible trash button (keyboard/touch accessible)
in both history and pinned lists. Deleting the active chat resets its displayed conversation,
clears its active reference, and persists removal in existing browser history storage.
This is browser-history deletion, not deletion of separately collected research records.
Browser fixtures exercise dev/prod badges, keyboard deletion, pinned deletion and reload persistence.
No scientific/research data, API, environment settings or deployment changed. Publication required.


## 2026-10-29 17:45 UTC · Codex · Dashboard navigation, dev login reuse and operations-first layout — local

Dashboard replaces all18 topbar Inventory buttons and stays at the right after Dev Area/Backups,
independently of inventory flags. Existing saved-item data remains. Production Operations is first
content below the dashboard brand header, above the Live Insights hero and metrics.
Dashboard/journey/transcript/read-only operations reuse verified Basic credentials on APP_ENV=dev
when SITE_PASSWORD is configured. No additional research-admin token is needed there, including
production monitoring via the existing explicit read-only connection. All holders of the dev-site
password therefore have this access; the Dev Area visibility flag is not a separate role boundary.
Production-site admin-token/origin protections and cross-environment connection restrictions remain.
RESEARCH_DEV_LOGIN_ACCESS=false disables login reuse. No credentials or live settings changed.
Backend authorization tests and dashboard/browser fixtures passed; no deployment performed.


## 2026-10-29 · Project Coordinator · PARALLEL journey storage and production monitoring — live

Created Neon research-logs child br-lingering-morning-alh02jz5 from production in GFI database,
with new research_dev/research_prod databases containing only research tables. Ordinary writer
roles have no admin/create privileges; development production-read uses research_prod_reader,
verified unable to write even with read-only mode disabled. Scientific connection values,
parent data and inherited neondb permissions remained unchanged. The normal branch's unused
neondb snapshot remains; restricted research writers cannot SELECT scientific sources there.
Only new research databases/roles were modified after automatic review rejected an unnecessary
broader permission change. API-created management helper roles are unissued, not app credentials.

### Journey capture
Added module.clicked vs distinct scene views; bounded tab timer, optional tester code, separate
pseudonym and opaque Clarity research_reference. No text/user_ref/session deletion capability to
providers. Migrations0020/0021 applied to both destinations. Historical unknown fields stay NULL.
Integrated Lior's newer MeatCODE-chat instruction: automatic post-login demo testing, distinct
policy demo-v1, visible details/deletion; RESEARCH_DEMO_MODE=false restores optional mode.

### Backend and UI
Dev Area links to /research-dashboard?environment=prod. Dev admin can read production through
restricted research connection; production cannot select dev. Live ledger shows date/user/input/
elapsed and correlation reference, private transcript pagination, explicit module-click totals.
Read-only status/errors/activity command panel rejects shell/SQL and forged origins; recorded
consented events only, not complete Render diagnostic logs. Admin credentials stay page-memory.

### Integration verification
Copied prior research data only (prod1 session/49 events/1 feedback; dev0), preserved originals
and withdrawals, reconciled late legacy records after rollout. Strict dedicated routing prohibits
fallback to science.82 current Python checks passed per new database with rollback fixtures;
four browser suites and actual local HTTP capture/click/join/withdraw/command checks passed.
Source release619c368 plus Lior's subsequent Inventory/demo changes now live as df3fa9c on both
servers: dev dep-dbhoabb23eus73efkn00, prod dep-dbhoabst50us73909ub0. Hosted public version
identities verified. Clarity actual receipt remains unverified; filters/processing may delay it.
No old clicks reconstructed or invented, no raw account/profile scraping, no new scheduled purge.
Details: platform_docs/RESEARCH_JOURNEY_OPERATIONS.md. Private URLs stay ignored/in Render.

## 2026-10-29 17:39 UTC · Codex · Start testing at login

Lior requested moving demo activation from first interaction to login. Updated user-research.js
to start after successful enabled authenticated config, removed the first-interaction listeners,
updated the active indicator, docs and browser fixture. Failed auth/config, disabled collection
and withdrawal remain respected. No schema/auth/provider/configuration or deployment changes.
Validation: client syntax, browser regression fixture and research backend unittest suite.


## 2026-10-29 17:32 UTC · Codex · Automatic demo testing, owner-directed policy change
**Request:** Remove the optional testing prompt and activate collection on first use during demos until Lior changes the policy.
**Changed:** app/assets/user-research.js, server/user_research.py, browser/backend regression fixtures, PROJECT_STATE.md and platform_docs/DEMO_TESTING_MODE.md. First trusted click/Enter/submit activates metadata and new Oracle transcript capture; nonblocking notice replaces auto-opened dialog; details and feedback are manually opened. Existing private storage, provider text masking, enablement gates and withdrawal remain.
**Policy:** new 2026-10-29-demo-v1 version denotes owner-directed first-use activation rather than explicit checkbox opt-in. RESEARCH_DEMO_MODE=false restores the optional journey policy. Legacy consent/full_chat_consent wire field names are retained for compatibility; the policy version distinguishes the activation basis.
**Validation:** backend unittest research discovery and browser fixture cover new default mode, first-question capture, withdrawal, disabled collection, and previous optional-mode/provider safeguards. Browser uses intercepted synthetic APIs; this is not proof of hosted delivery. No live-user capture, DB mutation, provider-setting change, Git or deployment.
**Next:** publish changed asset and backend together through the established release workflow; verify hosted demo start.


## 2026-10-29 · Demo preparation · Inventory toggle and five-client test command
User requested independent Inventory visibility in both environments and a five-user question test,
accepting a command to run themselves. Added inventory registry entry (dev/prod true), CSS visibility,
drawer guard and close-on-disable observer; highlight flag and browser saved data preserved. Added
bounded stdlib HTTP/SSE harness, executable Release Center launcher and usage/limitations guide.
Password prompted privately, no credentials in reports; five distinct question markers, completion/
error detection, source counts and timings, private ignored JSON output. No automatic push/deploy.
Two meaningful offline tests passed after permitting a temporary loopback test server; observed five
overlapping requests and incomplete-stream rejection. JS syntax/registry and shell syntax checked.
Hosted capacity, guided path, browser separation and broader demo authorization remain unverified.

## 2026-10-29 · Private dashboard environment/access correction — live

Screenshot showed Development selected on the production dashboard after unlocking. Corrected
startup to use the server's own environment automatically; hosted environment picker becomes
read-only, while local administrators retain cross-environment selection. Locked, empty and
unavailable states now have separate wording; totals remain unknown until successful loading.
Python suite and two browser dashboard suites passed. Runtime 2bbba3f verified live on both sites,
with Render production deploy dep-dbhns1g473hc73csuuk0. No credential/database/schema changes.
Shared conversations remain in private user_research.oracle_turns inside existing dev/prod
Neon databases; no fully independent research database/branch was provisioned by this fix.

## 2026-10-29 · Advisory · Save dataset guide and verify publishing paths
Confirmed editable guide and SVG in platform_docs. PDF was absent on this check; regenerated from
the existing source, verified one page and visually inspected. Read .git/config and Release Center
scripts: origin is Bokipr0/meatCODE, deploy-dev commits/pushes local changes to dev after remote
history checks, promote-to-prod publishes dev to main with confirmation. No Git commands or deploys
run; live authentication/sync not tested. Local save is not automatic GitHub synchronization.

## 2026-10-29 · Oracle transcript research live

Added separately consented Oracle questions, answers, clarifications and citation capture into
private Neon user_research.oracle_turns, with an administrator-only paginated transcript viewer.
Consent renews to 2026-10-29-chat-v1; checkbox is unchecked and historical chats are not imported.
Clarity remains masked; no chat text reaches Clarity or PostHog. Migration0019 applied to both
existing databases; scientific inventories and Necmettin's private-data denial verified unchanged.
61 Python tests passed per database in rollback-only fixtures; browser capture/dashboard privacy
checks and synthetic local HTTP save/read/withdraw/late-write rejection passed. Runtime e98349d
verified live on dev/main (Render dep-dbhmk8k9v7es73bib4sg / dep-dbhml0a9lscs739vbnb0).
Hosted transcript routes deny unauthenticated access; authenticated hosted capture awaits fresh
tester opt-in. Local private dashboard reads production successfully, with zero transcripts yet.
This uses existing private schemas, not a newly provisioned independent Neon branch. Retention
includes chat in the existing manual 90-day maintenance; no automatic purge was scheduled.
Current feature switches preserved; unrelated in-progress documentation edits left untouched.
Details: platform_docs/ORACLE_CHAT_RESEARCH.md. Rollback prod-20261029-before-oracle-chat.

## 2026-10-29 · Advisory · Dataset module illustration
Replaced requested safe-updates section in DATASET_ROLES_ONE_PAGE.md/.pdf with vector master/module/
approval diagram. Shows module data areas, published distribution, proposed revisions and approved
return path; private context exclusion and no sibling writes explicit. Added editable SVG and drawing
helper in platform_docs/diagrams; brief renderer embeds the native vector drawing. Rendered final PDF
and verified readable, non-overlapping, one-page layout. Existing permissions table retained. No
database/account changes or publishing performed.

## 2026-10-29 · Advisory · One-page permissions comparison
At Lior's request updated DATASET_ROLES_ONE_PAGE.md and regenerated its PDF with a five-column
role/permissions comparison. Kept collaborator assignments, mandatory Lior approval, existing
Necmettin access and pending infrastructure explicit. Updated provisioning wording to acknowledge
Neon installed/enabled but tools unavailable at last check. Added Markdown table rendering to
platform_docs/diagrams/build_adaptive_review.py. PDF page count and rendered layout checked: one
page, table wraps cleanly. No database, account, automation or Git changes; local files await publication.

## 2026-10-29 15:17 UTC · Data · Implementation access check
User explicitly requested implementation of the governed Neon scheme. Rechecked connector tools
(none), Neon plugin installation (not installed), local Neon CLI/configuration (absent), and API
key presence (absent; no secrets printed). Existing production/dev SQL credentials are available,
but do not provide Neon project-management access. Browser fallback reached Neon sign-in; left
the tab visible for user handoff. No projects, database changes, grants or scheduled jobs created.
The previously prepared backup/one-pager/provisioning plan remain available. Requires connection
or sign-in before independent projects can be provisioned and the complete workflow verified.

## 2026-10-29 15:03 UTC · Data/Advisory · Governance decision, private backups and provisioning blocker
User authorized isolated module projects and backups, then mandated Lior approval for EVERY child revision before master admission. Prepared `platform_docs/DATASET_ROLES_ONE_PAGE.md/.pdf` (verified one page) and `DATASET_PROVISIONING_PLAN.md`: origin tags, immutable revisions, approval/hash check, asynchronous publication/outbox, simple roles, no automated approval. Yochai is Ecosystem collaborator; Pablo/Daniel suggested assignments remain ungranted. Preserved existing Necmettin access.
Created reusable read-only `pipeline/backup_governed_datasets.py`. Initial sandbox DNS failure; authorized escalated retry succeeded. Consistent pg_dump custom archives for configured prod (58 tables,1,774,889 bytes) and dev (65 tables,36,936,865 bytes), private mode0600 in ignored `data/backups/20261029T150102Z/`. Manifest contains hashes, snapshot counts and role metadata (no passwords). pg_restore listing passed; full restore drill NOT performed; no claim of all other databases/account settings being covered.
Neon plugin discovery: available but not installed; no project-management connection. No projects, migrations, grants, runtime routing or synchronization created. No messages/invitations, Asana, deployment, Git or schedules touched. Digest cadence/review UI remain open by user's instruction. Requires Neon account connection to proceed with infrastructure; local docs/scripts pending publication.

## 2026-10-29 · Release Center repaired and requested modules OFF — verified live

User requested diagnosis/fix of toggles/publishing/deployment and disabling Analytics/Simulate. Git authentication verified by actual pushes; no key rotation. Earlier local divergence was reconciled, but changes had not been pushed. Old GUI only launched Terminal and never observed publishing exit status. New local-only tracked job API requires same-origin custom header and explicit confirmation, rejects concurrent releases, returns real sanitized errors, and GUI verifies the hosted target commit before claiming live. Direct scripts retain prompts; cockpit jobs use the existing GUI confirmation. Scripts fail on Git errors, preserve existing lock files, check ancestry before staging, and create deployable markers after skip-render commits. Canonical Release Center paths are preferred over archived copies. Launcher reuses a healthy local cockpit.

Fixed concurrent flag-save loss with serialized read-modify-write and atomic fsync/replace. Thirty-toggle isolated regression and24 concurrent real-HTTP saves preserve all values/metadata. Simulate navigation, starter and deep links now follow maillard_sim; Analytics navigation/deep links/direct workspace routes follow analytics. Both dev and prod saved flags analytics/analytics_module/analytics_workspace/maillard_sim are false. Existing research tracking remains true.

Published through actual repaired staging and promote job routes (both exited0). Both Render services verified live on41872cbe0bb7cfea01ed76409a515ec361f2bc27, with all four flags false and healthy /api/health. Stagingdep-dbhlsp29lscs739ttusg; productiondep-dbhlth4s728c73da8n40; rollbacktagprod-20261029-1557. No new production Traceback/ERROR logs.55 offline tests pass,5 live-only skips; browser checks cover disabled navigation/direct links and visible failed-push/verified-live states. Local HTTP /analytics and /api/simulate return404. Local cockpit restarted with final handlers. Verification: data/verification/release-center-repair-2026-10-29.json; operations: platform_docs/RELEASE_CENTER_REPAIR_2026-10-29.md. Final documentation/test/local-launcher updates may use skip-render; running app source remains the verified41872cb release.


## 2026-10-29 · Necmettin scientific database access — applied and verified

User explicitly requested read/view-only database access based on Necmettin’s latest mail. Verified recipientnecmettin.karakaya@gmail.com from29 October14:22 UTC email (Gmail1a1880a20ff84799); he already has Neon project Viewer access. Applied numbered migration0018 DEV then production, using SQL-only rolecreation to avoid neon_superuser membership. Role necmettin_review_ro has SELECT on current public/moldedup and dev lightrag_demo relations;69 production and76 dev relations verified with actual restricted login. INSERT/UPDATE/DELETE fail42501 even with transaction read-only default disabled. Private user_research feedback denied; no CREATE/admin/membership/sequence-write/future-table grants. Scientific records unchanged. First verification query error caused rollback before any grant; corrected run applied and passed both branches.

Direct connection credentials saved mode0600 outside repo/webroot in /private/tmp/meatcode-necmettin-readonly-20261029.env for Lior’s secure handoff; values never printed, committed or emailed. No outbound message sent. Necmettin’s receipt/login remains unverified. See platform_docs/NECMETTIN_READONLY_ACCESS.md and ignored credential-free verification data/verification/necmettin-readonly-2026-10-29.json. Research-storage branch setup remains a separate pending task; this change affects reviewer SQL privileges only.


## 2026-10-29 · Production capture confirmed; independent storage prepared; local publication repaired

After Lior opted in, production Neon and PostHog agree:1 session.started,7 scene.viewed,1 oracle.submitted,1 oracle.completed and1 feedback.submitted. Server research routes and /api/ask return200. No prompt/answer/comment contents or session capabilities read. Hosted Oracle completion is now observed; actual Microsoft recordings still unverified.

Requested independent research storage is prepared in platform_docs/research_storage_2026-10-29: dedicated-connection routing, strict no-fallback mode, maintenance/import/dashboard consistency and bounded research-only copy preserving withdrawal protection.54 offline tests pass (5 live-only skips). Branch creation/copy/switch NOT performed: Neon account connection is missing. Suggested official Neon plugin; automatic control of com.openai.codex installation UI was denied by app safety. User must click Install/authorize; no secret requested in chat.

The screenshot's push failure was divergent Git history (local2 ahead,11 behind), not demonstrated authentication failure. Saved backup branchcodex/local-before-reconcile-20261029-f6bd1ac, merged remote release without force/reset, preserved local-only history and published Science/Ecosystem/Oracle files. Local merge7b2b8d9;50 checks passed. Fixed launchers to fetch/check history BEFORE git add/commit and to show actual push errors. Bash syntax passes and git push --dry-run confirms a normal fast-forward is possible. No actual push of the newly reconciled local backlog was performed; production remains the verified20acea3 application release.


## 2026-10-29 · LIVE release — Clarity/PostHog and private testing dashboard

User explicitly authorized redeploy/update and separately approved enabling the private administrator dashboard. Published the reviewed changes from a clean checkout, preserving newer Science/Ecosystem/guided Oracle and original local work. Both dev and production now run20acea3e648e0e3feba40845cae3936951867b07; verified /api/version, user_testing+analytics flags, healthy startup and protected research routes401 without site login. Staging deploydep-dbhkm9h9q7ns73d280qg and productiondep-dbhkn5vb9u1s73a0nsv0 are live. Rollback tagprod-20261029-analytics-live-testing. No new production ERROR/Traceback logs found after deployment.

Public PostHog settings, USER_RESEARCH_ENABLED=true and distinct RESEARCH_ADMIN_TOKEN values are configured on both Render services; admin values remain only in secure Render settings and ignored local .env/.env.dev, never chat/Git. Dashboard /research-dashboard requires normal site login plus the corresponding administrator value retrieved privately from Render Environment. Local Release Center administrators retain token-free local access. No site password or Anthropic key was changed.

Fifty offline checks passed (five database-only skips); actual staging HTML browser privacy suite passed. Prior real local SDK delivery is queryable in PostHog; first-party HTTP→Neon capture/deletion checks passed and probes removed. Protected hosted-page checks require the user's signed-in browser: user initially did not see the privacy control before final production deployment; fresh production opt-in confirmation requested. Actual hosted Microsoft recordings and successful live Oracle model call remain unverified. Health labels key/database checks configuration-only. Do not claim a valid model credential from key presence.

Correction: Render environment-update API operations themselves triggered redeploys of then-current source; prior notes saying no deploy was triggered were inaccurate. Missing Clarity source was resolved by publishing the new Git commit, not by those earlier old-source redeploys. Local original checkout remains intentionally untouched/stale; do not blanket-push it over the clean published release. Credential-free verification is under data/verification/research-deployment-2026-10-29.json and research-hosted-public-checks-2026-10-29.json.


## 2026-10-29 · Authorized release — analytics and live testing

Lior explicitly requested redeployment and update. Applied the reviewed analytics release to a clean checkout of current dev/main6394c039749a; preserved newer Science/Ecosystem/guided Oracle. Added consent-gated Clarity/PostHog, isolated research API/storage/consent0017, private live dashboard and prior sidebar/Analytics/Release Center fixes. Latest main/dev were identical before release. Offline50-test suite passed with5 live-only skips; previous rollback-only Neon tests and real local HTTP/provider checks passed. Local dev SDK test is queryable in PostHog. Public provider settings already saved on both Render services. Publishing staging first, then production only after verification; do not infer deployment success from this preparation entry. User authorization overrides standing agent-no-publication convention for this release. No secret value committed.


## 2026-10-26 · Yochai (PM) with Claude · Science replaces Research in the top nav (hidden, not deleted)
Yochai: "Science module replaces Research (hide, don't delete)".
- **What:** new flag `research_nav_hidden` (dev ON / prod ON — takes effect in prod on the next promotion). The product-modules chip pass in `app/meatcode_mockup.html` toggles class `.mc-nav-hidden` (display:none) on the static Research chip in all 18 topbars, only while `science_module` is ON too (so the nav can never lose both).
- **Kept:** the `#research` scene, the research wizard (flag `research_reaction_network`), `/api/reaction-network`, and every in-content route into Research (Science "Molecular map" card, Home tile, Inventory breadcrumbs, molecule-detail link). Nothing deleted.
- **Files:** `app/meatcode_mockup.html` (CSS rule + chip pass + stamp), `Release Center/features.json`.
- **Verified locally (APP_ENV=dev):** nav = Oracle · Science · Ecosystem · Analytics · Papers · Simulate with 18 Research chips hidden; removing the flag class brings Research back in place; `#research` still opens; 17/17 inline scripts parse.
- **Next:** staging check → promote.

## 2026-10-25 · Yochai (PM) with Claude · PROMOTED live Ecosystem data to production
Yochai confirmed staging's Ecosystem shows live data. main fast-forwarded 36d84a4 → fe504c6 (the exact commit checked on staging) and tagged `prod-20261025-2033`; /api/version reports fe504c6, /api/health db:true. (First push attempt used a bad short hash and failed; the tag was created before the retry but points at the same fe504c6.) Docs-only follow-up commit stays on dev until the next release.

## 2026-10-25 · Yochai (PM) with Claude · Ecosystem people + papers LIVE from Neon
Yochai: "The Ecosystem should also draw from the Neon DB." Schema mapped and the query verified through the Neon
connector (read-only SELECTs on project holy-mode-78356834; nothing written).
- **Findings:** `source_experts` exists but is EMPTY, so people↔papers is a name match (as on 8 Oct). `sources.authors`
  = full names separated by "; " (older rows ", "). `experts.org_type` is NULL everywhere and `experts.country` mixes ISO
  codes and names ("CN"/"China"/"USA"/"UK"); affiliation text sometimes embeds emails (stripped before display).
  No `unaccent` extension — accents folded with `translate()` (no DDL).
- **Rule reproduced:** authors of `relevance_llm >= 60` sources, normalised (accents folded, Prof/Dr + "(…)" dropped,
  letters only, >= 6 letters), matched to `experts`; duplicate expert rows = one person (lowest id, first non-empty
  current_org→affiliation / country / h-index / ORCID / OpenAlex id); kept if >= 2 papers or OpenAlex-backed. Result
  155 people / 109 papers = the snapshot's 153/108 + José M. Lorenzo (h 119) and Igor Tomašević (h 48).
- **Files:** `server/ecosystem.py` (`live_people`, LIVE_PEOPLE_SQL / LIVE_PAPERS_SQL, org clean-up, country/sector
  inference, 10-min cache), `server/meatcode_server.py` (`GET /api/ecosystem/people`, flag-gated, 503 without DB),
  `app/modules/ecosystem.html` (loads live first; header note + profile provenance say "live" or "offline copy of
  8 Oct"; more countries in the region maps), `app/modules/ecosystem_data.json` (_about: rd is the fallback),
  `Release Center/features.json` (ecosystem_module note).
- **Verified:** the exact production SQL run on Neon through the connector (155 / 109; papers query shape = snapshot);
  org/country/sector functions checked on every kept row vs the snapshot; local UI on both paths (test-only stand-in
  for live data → "live from the MeatCODE database", results + profile with no email; no DB → "offline copy of 8 Oct").
- **Not verified here:** the endpoint against real Neon through psycopg2 — first real run is on staging.
- **Next:** staging check → promote. Filling `source_experts` (pipeline) would make the people↔papers link exact.

## 2026-10-25 · Yochai (PM) with Claude · PROMOTED Science + Ecosystem + guided Oracle to production
Yochai checked staging and approved. `science_module`, `ecosystem_module`, `oracle_guided` flipped to prod:true (status live) in `Release Center/features.json`; dev fast-forwarded onto main (same as promote-to-prod.command) and tagged `prod-*`. Also carried to main: Lior's pending dev commits (Papers browser, Backups button) — their flags stay prod:false, so nothing of them shows in production. Corrected the 25 Oct file stamps that had been written with future UTC times. Still open: `ECOSYSTEM_CONTACT_EMAIL` on both Render services; Radar content approval; live Neon endpoint for the Ecosystem.

## 2026-10-25 · Yochai (PM) with Claude · Science + Ecosystem + guided Oracle integrated into the platform (flag-gated)
Yochai asked to bring the three modules designed in Chat (Ecosystem, Science/Educational, Oracle) into the production
site, fully embedded and tethered, keeping the live branding. Decisions (Yochai, 25 Oct): guided questions go INSIDE
the existing Oracle tab (not a second Oracle); tabs are named **Science** and **Ecosystem**; staging first, then
promote to prod on Yochai's OK. Built one module at a time, each behind its own flag (dev ON / prod OFF).

### Shared module shell — `app/modules/mc-brand.css` (new) · `app/modules/mc-bridge.js` (new) · `app/meatcode_mockup.html`
- mc-brand.css copies the mockup's :root tokens verbatim (seaweed teal #00736E, cream #FAF6EF, coral, olive, Varela
  Round) so modules match the platform. The low-fi mockup's darker #0B5962 was NOT used (Yochai: keep the live brand).
- mc-bridge.js = cross-module handoff bus (same-origin postMessage; contract in the file header). Modules call
  `MC.open('oracle'|'science'|'ecosystem'|'research', payload)`; the shell (`window.mcOpenModule`) switches scene and
  delivers the payload once the target iframe says `ready`. Oracle handoffs open a NEW chat and ask the question.
- Mockup: flag-gated "Science" + "Ecosystem" chips right after Oracle (all topbars), `#science` / `#ecosystem` scenes
  (full-width iframes, same pattern as `#papers`), NAV_CAT + chipCat + trimNav ORDER entries.

### Science — `app/modules/science.html` (new) · flag `science_module`
- Ported from the "MeatCODE Science Mockup" artifact (v0.2, 18 Oct): Foundations tour (raw → cooked) + Precursors
  (juice / fat / meat matrix). Mock chat screen + presenter panel removed; every "Ask" goes to the REAL Oracle with a
  topic question (+ species/state focus), "Experts on …" goes to the Ecosystem, "Molecular map" opens Research.
- Honesty fixes: example-study cards labelled **Illustrative** (status pills removed, placeholder line removed; each card
  offers "Ask the Oracle" / "Experts"); the flavor-benchmark panel is held back until the TVP rationale exists;
  "Process flavor" door says "Coming soon".

### Ecosystem — `app/modules/ecosystem.html` + `app/modules/ecosystem_data.json` (new) · `server/ecosystem.py` (new) · flag `ecosystem_module`
- Ported from "MeatCODE Ecosystem prototype v0.8" (Lior's 10 Oct review already applied). Re-skinned to the live tokens.
- Data: the 8 Oct Neon snapshot (153 people, 108 papers) + Agent Inbox run 7 Oct, moved into ecosystem_data.json and
  SANITISED for the 14 Oct public-information-only rule: no emails (4 removed), no outreach notes/scores on people, no
  agent-suggested LinkedIn/ResearchGate links (legal check 6 Oct). NOTE: a static snapshot in the repo deviates from
  "never cache Neon in the repo" — accepted for the v1 demo; the planned successor is a live /api endpoint with the
  same JSON shape (needs DB access to build + verify the people↔papers query).
- Review gate (11 Oct decision): only rows a person set to **Approved** or **Merged** reach users. Today that is 4 Radar
  items (2 news, 2 organisations) and the merged experts; all agent-only "Pending" rows are hidden (`SHOW_UNREVIEWED`).
- Taxonomy from the bible via `GET /api/ecosystem/bootstrap` (db/taxonomy.py); AI request reading via
  `POST /api/ecosystem/intent` (server-built prompt, CONSENSUS_MODEL, validated output; keyword fallback on any error).
- "Ask GFI for an introduction" + "Suggest a correction or removal" (on every card + profile) open an email to
  `ECOSYSTEM_CONTACT_EMAIL` (new env var in render.yaml, sync:false; unset → "not switched on yet" message).
- Profiles refresh h-index/ORCID live from `/api/experts/{id}` (email never shown). Results offer "Ask the Oracle about
  this" + "The basics, in Science"; each paper offers "Ask the Oracle". Feedback widget (artifact db) removed.

### Guided Oracle — `server/oracle_guided.py` (new) · `server/meatcode_server.py` · mockup · flag `oracle_guided`
- Implements the Oracle elicitation spec (closed 11 Oct, prompt as tested in the Oracle Sandbox): classify the question
  (LOOKUP/FORMULATION/METHOD/LANDSCAPE/GAP/FIND/OUT_OF_SCOPE), gather parameters, ask at most 3 short questions (one per
  turn, tap options + "Not sure" + "Just answer"), then answer with a "Working from: … Open: …" line, no fixed defaults,
  both-cases where an open parameter matters, and a "Next step:" line.
- `POST /api/ask {question, guided:true, history, skip}` → `_handle_guided_ask`: one MODEL decision call, then either a
  NEW additive `ask` SSE event or the answer. Retrieval/grounding/citations/consensus are the existing functions,
  UNCHANGED (Algorithm-role functions not edited); flag off or `guided` absent → the old single-turn path, unchanged.
  Kept Lior's 2026-07-20 rule (never narrate retrieval) — so no "[general]" markers from the spec.
- Mockup: askOracle sends history; `ask` event → question card (`.oracle-qback`; `.oracle-ask` was already the Ask
  button's class); turns filed with kind:'ask'; renderAnswerHTML/finalizeAnswer wrapped for the playback/next-step
  styling and the "Open in Science" / "Experts on this" row under every answer.

### Verification
- Local server (APP_ENV=dev) + a local stand-in for the model API: Science → "Ask the Oracle" opens a new Oracle chat
  and asks; Ecosystem search → results, profile (no email), correction links, Radar = 4 reviewed items; Ecosystem →
  Science (Fat) and Science → Ecosystem ("lipid oxidation and meat aroma") both land; guided ask → tap "Pea" → answer
  with playback + next step + cross-links; history carries the ask turn.
- APP_ENV=prod: the three flags are off, `/api/ecosystem/*` 404, a guided:true request runs the normal Oracle path.
- 17/17 mockup inline scripts and every module script parse; server compiles.
- NOT verified: real model output (prompt quality) and real Neon retrieval in the guided path — check on staging.

### Next
- Staging click-through (all three modules, real model + Neon). Set `ECOSYSTEM_CONTACT_EMAIL` on both Render services.
- Decide: approve more Agent-Inbox rows (or refresh the snapshot) so the Radar isn't thin; then flip
  `science_module` / `ecosystem_module` / `oracle_guided` prod → true and promote.
- Follow-up: live `/api/ecosystem/data` from Neon (replace the snapshot); Science "Process flavor" path.

## 2026-10-05 · Project Coordinator · PARALLEL team run — Papers browser module (consolidated, flag-gated dev-only)
Lior asked for a dev-team module to browse/filter/sort every paper in Neon `sources`, 50/page, tick rows → CSV/XLSX, whole-table CSV, open each paper / open-access PDF. Decisions (Lior): PDF = open link + best-effort Unpaywall OA PDF (no PDFs stored); default columns = minimal; placement = top-nav module. Designer + Full-Stack + Advisory ran in parallel on disjoint files; Coordinator added the flag, closed the gaps below, and verified end to end. **Not deployed.**

### Full-Stack · Papers browser API — `server/papers_browser.py` (new) + `server/meatcode_server.py` (route glue)
- What: `GET /api/papers-browser` (filters q/year/relevance/citations/review_status/study_type/trust_tier/topic/tag/has_*/is_review; 8 whitelisted sorts; page_size hard-capped at 50), `/facets`, `POST /rows` (full rows by ids ≤2000), `GET|POST /export.csv` (filtered / whole table / ticked ids; UTF-8 BOM), `GET /pdf?id=` (Unpaywall via `UNPAYWALL_EMAIL`, 24h cache, links only — no PDFs stored/proxied). All SELECT-only, parameterized, auth-gated, **flag `papers_browser` OFF ⇒ every route 404** (verified `APP_ENV=prod`); `/api/papers/*` untouched.
- Result: verified live vs Neon — total 818 / 50 per page, clamp, every filter+sort, CSV parsed with `csv` module (818 rows, 36 cols, 49 embedded-newline rows), PDF resolver real Unpaywall hits.

### Coordinator · gap closure on the API (same files, after Full-Stack returned)
- Tri-state audit filters `has_doi|has_url|has_abstract|has_main_claim|has_tags|in_oracle` (1/0); every list item now carries `in_oracle` (= `search_vec IS NOT NULL AND relevance_llm >= 60`, the Oracle's exact predicate); CSV **formula-injection guard** (`= + - @` prefixed with `'`). Live counts: no DOI 49 · no abstract 28 · untagged 70 · in-Oracle 319 / not 499 · no main_claim 0. Added `UNPAYWALL_EMAIL` to `.env.example` + `render.yaml` (optional; unset ⇒ PDF button degrades to the publisher page). Flag `papers_browser` registered in `Release Center/features.json` (dev ON / prod OFF).

### UI/UX Designer · `app/dev/papers_browser.html` (new) + `app/meatcode_mockup.html` (additions) + `UI-UX Designer/PAPERS_BROWSER_DESIGN_NOTES.md` (new)
- What: minimal landing table (☐ Title · Authors · Year · Journal · DOI · Citations · Open/PDF), sortable headers, debounced search + filter panel + active pills + 10 audit-lens chips (incl. No DOI / No abstract / Untagged / In-Oracle / Not-in-Oracle), 50/page pager with jump-to-page, URL-hash shareable views, column picker (`mc_papers_cols_v1`, optional "In Oracle?" column), cross-page selection with sticky bar (CSV via POST, XLSX client-side with SheetJS), always-visible "Export filtered (CSV)" + "Download entire papers table (CSV)", detail drawer, density toggle, keyboard shortcuts, `?mock=1` layout mode. Mockup: flag-gated **Papers** chip (after Analytics) + in-app `#papers` scene iframing `?embed=1`.
- Result: 14/14 mockup + 2/2 page scripts `node --check`; rendered headless at 1440×800 / 1100×700 (no page scroll) in the Designer's run; 3 layout alternatives + 20-item backlog in the notes.

### Advisory · `platform_docs/PAPERS_BROWSER.md` (new)
- Recommendation: a narrow selection + audit-lens + export tool, not a 4th redundant table; write-back (quarantine/flag) deliberately **not v1** (shared password ⇒ no identity; B2 unresolved) — interim "review sheet" export, later append-only `source_flags`. Risks: Unpaywall contact email, abstracts are publisher-copyrighted (human check before external hand-off), full-table export stays dev/staging-only (now enforced by the flag gate), empty enrichment columns (`trust_tier`, `review_status='pending'`, `composite_score=0` on all 818) shouldn't read as signal. Open decisions for Lior + Daniel listed in §6.

### Coordinator · end-to-end verification
- Real server (`APP_ENV=dev`) + real Neon + the page's own JS in jsdom (fetch → localhost): landing renders 50 rows, "Showing 1–50 of 818"; clicking the **No DOI** lens → hash `has_doi=0`, "Showing 1–49 of 49". Prod (`APP_ENV=prod`): all `/api/papers-browser*` routes 404, `/api/flags` shows `papers_browser:false`, `/api/papers/recent` still 200. `py_compile` clean; `features.json` valid.
- Not tested: real browser render against the live API (sandbox Chromium lacks system libs), real SheetJS `.xlsx` file output, live-shell iframe — click-test on staging after `deploy-dev`.
- Next: `deploy-dev` → staging click-through (Papers chip → table, filters, tick → CSV/XLSX, full CSV, PDF button) → decide on `UNPAYWALL_EMAIL` value (Render dev service env) → keep OFF prod until Lior flips `papers_browser.prod`.

## 2026-09-21 · UI/UX + Full-Stack · NEW "Backups" topbar button — one-click download of both backups, flag-gated dev-only
Lior wanted Daniel/Yochai able to grab either backup with a button press instead of typing raw API URLs, and wanted it reachable on staging only for now (not decided for prod yet).
- **What:** `app/meatcode_mockup.html` gained a **Backups** button on all 15 topbars, positioned immediately right of the existing Dev Area button (same visual family — `.mc-backup-wrap`/`.mc-backup-btn`, exact same treatment as `.mc-devarea-btn`). Clicking it opens a small dropdown with two same-origin links: **Repo backup (.zip)** → `GET /api/backup`, **Data backup (Neon)** → `GET /api/data-backup`. No fetch/blob JS needed — they're plain `<a href>`s, so the browser's normal `Content-Disposition: attachment` handling downloads the file directly (auth already satisfied by the Basic Auth prompt the visitor already passed to load the site). New `mcToggleBackupMenu()` + outside-click/Escape-to-close handlers, mirroring the existing dropdown patterns in this file.
- **Dev-only, on purpose:** gated behind a **NEW flag `backup_center`** (`Release Center/features.json`, `dev: true, prod: false`) — exactly the same mechanism as `dev_area`. `GET /api/flags` reads the flag's per-env boolean and the mockup's existing flag-fetch pass adds `body.ff-backup_center`; CSS keeps `.mc-backup-wrap` `display:none` unless that class is present, so the button is structurally invisible on prod until Lior deliberately flips `backup_center.prod` to `true` (in `Release Center/features.json` or the Release Center admin page) and runs `promote-to-prod.command`.
- **Important nuance flagged to Lior:** the flag controls the BUTTON only. The two endpoints (`/api/backup`, `/api/data-backup`) themselves are NOT flag-gated at the server — they're already live everywhere behind the standard site password (that was the point of the prior `/api/backup` + `/api/data-backup` work). So right now: dev shows the button AND the endpoints work; prod endpoints also already work (someone who knows the URL can hit them), but prod has no visible button pointing at them. If Lior wants the endpoints themselves prod-blocked too, that's a follow-up (mirror the `maillard_sim` pattern — flag off → 404).
- **Files:** `app/meatcode_mockup.html`, `Release Center/features.json`.
- **Result:** Verified — `Release Center/features.json` parses as valid JSON; inline `<script>` blocks 13/13 `node --check` clean; structural tag balance exact (`div` 1231/1231, `svg` 230/230, `path` 0/0); exactly 15 buttons / 15 menus / 15 `/api/backup` links / 15 `/api/data-backup` links (one set per topbar, no duplicates, no misses) — confirmed via `git diff` line-by-line, including tracing an apparent `<a>`/`<button>` tag-count "mismatch" back to pre-existing JS-templated HTML strings (present before this edit too) plus two mentions of `<a href>` inside prose comments — not real unclosed tags.
- **Next:** `deploy-dev` → click-test the button + both downloads on staging. Stays OFF prod until Lior explicitly asks to flip it.

## 2026-09-21 · Full-Stack · NEW `GET /api/data-backup` — the ACTUAL Neon data, downloadable straight off the running server
Follow-on to `/api/backup` (repo backup) — Lior separately wanted Daniel + Yochai able to get "the actual data backup", not the existing curated `pipeline/export_snapshot.py` xlsx sample (50/20/20/20/20 rows).
- **What:** `server/meatcode_server.py` gained `GET /api/data-backup`. Tries real `pg_dump` first (`--no-owner --no-privileges --format=plain`, gzip-compressed) — schema + every row + indexes/constraints, directly restorable (`gunzip -c file.sql.gz | psql $DATABASE_URL`). If the `pg_dump` binary isn't installed on the host, falls back to a zip with one CSV per table (`COPY ... TO STDOUT WITH CSV HEADER` via psycopg2) — real, complete row data for all 47 tables, just without DDL; the fallback zip's `README.txt` says explicitly which mode produced it so it's never mistaken for a byte-perfect dump (same honesty convention as the rest of this file — no fabricated/partial artifact passed off as complete).
- **Refactor:** extracted the raw-bytes response path out of `/api/backup` into a shared `_send_binary(body, content_type, filename)` helper (mirrors `_send_json`) so both backup endpoints behave identically; `/api/backup` itself is unchanged in behavior.
- **Access:** same shared site-password gate as everything else — no new auth. Placed after the existing `DATABASE_URL` guard, with its own try/except for a specific error message (rather than falling into the generic "database error" catch-all).
- **Files:** `server/meatcode_server.py` only.
- **Result:** Verified — `py_compile` clean. This sandbox has no `pg_dump` binary (same uncertainty as Render's python runtime — unconfirmed either way), so the fallback path is what got exercised live: started the server, `curl`'d `/api/data-backup`, got a 1.4 MB zip with 49 CSVs + README, `unzip -t` clean, and row counts verified EXACTLY via Python's `csv` module against live table counts (sources 818, molecules 799 — both matched). Regression-checked `/api/backup` still works post-refactor.
- **Next:** `deploy-dev` → hit `/api/data-backup` on staging to see which path Render actually takes (pg_dump vs CSV fallback — if CSV, consider whether the DDL gap matters enough to add `postgresql-client` to the build) → `promote-to-prod`. Live URL once promoted: `https://meatcode-oracle.onrender.com/api/data-backup`. Separately: **Neon console access** (browsing/querying live, vs. a downloaded snapshot) needs Daniel + Yochai added as Neon project collaborators — that's a Neon-dashboard action only Lior can take (no Neon API/MCP connection in this environment); steps handed to him directly, not tracked here since it's outside the repo.

## 2026-09-21 · Full-Stack · NEW `GET /api/backup` — repo backup downloadable straight off the running server
Lior wanted the GitHub repo backed up and connected to the Render server so the backup itself is downloadable (not just shareable as a chat attachment — a prior attempt to route an 11 MB zip through the chat's Drive tool hit the tool's inline-content size limit, so this moves the backup generation onto the server instead, where it isn't bounded that way).
- **What:** `server/meatcode_server.py` gained `GET /api/backup`. Runs `git archive --format=zip HEAD` against `REPO_ROOT` and streams the resulting bytes with `Content-Type: application/zip` + `Content-Disposition: attachment; filename="meatCODE_backup_<UTCdate>_<shortcommit>.zip"`. Because `git archive` walks the **committed tree**, not the working directory, `.env`/`.env.*`, `.git` internals, and anything gitignored (data snapshots, `__pycache__`, `node_modules`, …) are structurally impossible to leak — no manual exclude list to maintain or get wrong. Declared before the DB try/except block (never touches Postgres). Any failure (no git binary, no checkout, empty archive) returns a clean `503 {"error": "backup unavailable on this host: ..."}` — matches the file's existing degrade-never-crash convention (same pattern as `_release_history`).
- **Access:** no new auth surface — sits behind the SAME shared-password Basic Auth gate as the rest of the site (`do_GET`'s existing `_authorized()` check). Anyone holding the site credentials (Daniel, Yochai) can hit the URL directly and their browser downloads the zip — this doubles as the "share the repo with the team" mechanism from the earlier chat-based backup request.
- **Files:** `server/meatcode_server.py` only (route + `_handle_backup_download()` + endpoint-doc line + file-header changelog stamp).
- **Result:** Verified — `py_compile` clean; route registered exactly once, no shadowing of `/api/backup*`. Live-tested locally: started the server, `curl`'d `/api/backup`, got a 7.9 MB zip with the correct `Content-Disposition` filename (`meatCODE_backup_20260921_e8d156f.zip`), `unzip -t` reported no errors. Cross-checked against a manual `git archive` run on the same HEAD — byte-identical file listing.
- **Next:** `deploy-dev` → confirm `/api/backup` on staging → `promote-to-prod`. Once live, the download URL is `https://meatcode-oracle.onrender.com/api/backup` (Basic Auth prompt uses the existing `SITE_USER`/`SITE_PASSWORD`).

## 2026-09-01 · UI/UX Designer (art director, Coordinator-run) · Research wizard — 4 review corrections
Corrections on `app/dev/research_reaction_network.html` (Research wizard embedded in `#research`); Coordinator-verified. No other files touched.
- **Step-2 network fills the screen (was tiny/cramped/over-complex):** `renderNetwork()` rewritten — 3 columns spread across a wide **1220×520** viewBox (precursors far-left · reactions centered in the oven band · volatiles far-right) so `xMidYMid meet` fills the card instead of shrinking to a center cluster; **volatiles capped to the top 8 by corpus mentions** (honestly noted when trimmed; edges to trimmed nodes dropped); nodes enlarged (W 210, font 13.5), overflow-safe spacing. Hover-aura + click→profile intact.
- **Step-3 "Compare with your own data →" now goes to the real Analytics MODULE:** both buttons changed from `href="/app/dev/analytics_workspace.html"` (loaded nested in the iframe) to **`target="_top" href="/app/meatcode_mockup.html#analytics"`** — breaks out of the `#research` iframe to the platform's in-app Analytics scene (not nested, not the Recent-Picks rail). Same pattern as the Dive→`#database` link. (Addresses Lior notes 2 + 4.)
- **Reliable Back:** the rail Back control (already `goStep(state.step-1)`, Results→Network→Precursors) made visible/obvious as a "← Back" pill; shown on steps 2–3, hidden on step 1.
- Files:  `app/dev/research_reaction_network.html`.
- Result: Verified — `node --check` 2/2; tags balanced (svg 5/5, sections 3/3, div 75/75); wide 1220 viewBox + top-8 volatiles cap; Compare `target="_top"`→`#analytics` (0 leftover workspace refs); Dive→`#database` intact; Back pill wired. Still dev-only under `ff-research_reaction_network`.
- Next:   Bundle with `deploy-dev` for the staging click-through (network fit across screen sizes; Compare→Analytics + Back both need a live click).

## 2026-09-01 · UI/UX Designer (art director, Coordinator-run) · Post-integration polish — 4 review tweaks
Four review-driven tweaks after the live integration (`app/meatcode_mockup.html` + `app/dev/research_reaction_network.html`; no server/flag changes). Done as two sequential UI/UX passes, Coordinator-verified.
- **#analytics — left context panel removed:** scoped `#analytics .context{display:none}` + `#analytics .canvas{grid-column:1/-1}` so the embedded workspace iframe spans the full width and centralizes (its own "Guided workflow" taskbar is now the leftmost element). Only `#analytics` affected — the other 12 scenes' context panels are intact.
- **Oracle history — hover-✕ delete:** each chat row (Pinned + History, store `mc_oracle_history_v1`) gets a `.ctx-del` ✕ that appears in the dot's spot on hover; `mcDeleteOracleChat(id)` removes it from `oracleChats`, clears the active id if needed, persists via `mcSaveOracleChats()`, re-renders. Click intercepted first with `stopPropagation` (delete never opens the chat); bookmark/rename unchanged.
- **Research "Dive into the full database corpus" → iframe-safe redirect:** the `.prof-dive` anchor (reached via a molecule/precursor/volatile node → compound profile, or the button directly) now has **`target="_top"`**, so from inside the `#research` iframe it navigates the top-level platform to the Database **molecule table** (`#database`) instead of loading the mockup nested in the frame; standalone unchanged.
- **NEW badge moved Simulate → Analytics:** dropped the `new` class from all Simulate top-nav chips (0 left); the flag-gated Analytics chip is now created `className='domain new'`, reusing the same badge CSS — Analytics now reads "NEW".
- Files:  `app/meatcode_mockup.html`, `app/dev/research_reaction_network.html`.
- Result: Verified — `node --check` (mockup 12/12 · research 2/2); tags balanced (mockup div 1201/1201); `#analytics` context hidden + full-width; Oracle `ctx-del`/`mcDeleteOracleChat` wired; dive `target="_top"` → `#database`; 0 Simulate `new` chips, Analytics chip `domain new`. Still dev-only under `ff-research_reaction_network` + `ff-analytics_module` — nothing to prod.
- Next:   Bundle with the pending `deploy-dev` for a staging click-through.

## 2026-09-01 · Project Coordinator · PARALLEL team run — LIVE integration: Research wizard + Analytics module embedded (flag-gated, consolidated)
UI/UX Designer + Full-Stack ran SIMULTANEOUSLY on disjoint files to wire the two polished dev pages INTO the live platform via **same-origin iframe + embed-mode**, so Research becomes the reaction-network wizard and Analytics is a real in-app module. **Flag-first, deploy-ready** — dev ON / prod OFF; Lior runs `deploy-dev` → review → flip prod + `promote-to-prod`. Coordinator verified, updated flag metadata, consolidated.

### UI/UX Designer · embed-mode + #research swap + #analytics scene — `app/dev/research_reaction_network.html` + `app/dev/analytics_workspace.html` + `app/meatcode_mockup.html`
- What:   (1) **Embed mode** on both dev pages — `?embed=1` or being inside an iframe adds `body.embed`, hiding only the standalone outer chrome (preview-banner strip + the `.topbar`/"← Dev Area" bar) and removing the top offset; all in-content honesty labels kept; direct loads unchanged. (2) **`#research` gated** — when `body.ff-research_reaction_network`, a MutationObserver-backed load pass hides the phase-picker and injects a full-fill `<iframe …research_reaction_network.html?embed=1>` into `#research .canvas`; flag OFF = old phase-picker intact. Research nav chip still → `#research`. (3) **In-app `#analytics` scene** — new scene iframes `…analytics_workspace.html?embed=1`; the flag-gated Analytics chip (3rd, additive) now switches in-app (`location.hash='#analytics'`) instead of navigating out; `setScene` gives `#analytics` its own nav category.
- Result: Verified — inline scripts `node --check` (research 2/2 · workspace 2/2 · mockup 12/12); tags balanced (mockup div 1201/1201); embed-mode + both iframes + scene + chip-repoint confirmed; phase-picker survives flag-off. Stamps refreshed.

### Full-Stack · same-origin framing — `server/meatcode_server.py`
- What:   Server sent NO frame/CSP header (framing already worked from any origin). Added an explicit **`X-Frame-Options: SAMEORIGIN`** in `end_headers()` (every response) — keeps the same-origin embeds working, blocks cross-origin embedding (clickjacking).
- Result: Verified live — mockup + both `?embed=1` dev pages return 200 with SAMEORIGIN (query string doesn't break static serving); `/api/flags` exposes `research_reaction_network` + `analytics_module` = dev true/true, prod false/false → the `body.ff-*` classes gate both surfaces; `/analytics` still 200s (secondary direct entry); security guards intact (.env/.git 404, root 302, release-center 404 on prod, admin-write gate); `py_compile` clean.

### Coordinator · integration
- Updated `Release Center/features.json` — `research_reaction_network` + `analytics_module` `destination` now record the LIVE integration (gate the `#research` swap + the in-app `#analytics` scene). Both stay dev ON / prod OFF. **Not deployed.** Deploy path (Lior, Mac): `deploy-dev` → review on staging (Research shows the wizard, Analytics chip opens the in-app workspace) → flip each flag's `prod` true in the Release Center → `promote-to-prod`. Rollback via `rollback-prod.command`.

## 2026-08-31 · UI/UX Designer (art director) · Research wizard — Step-2 network fit-to-screen + bigger scalable Step-3 profiles
- What:   Two review tweaks to `app/dev/research_reaction_network.html`. (1) **Step-2 reaction network now fits the viewport** — `.net-wrap` → `overflow:hidden` + flex, the network `<svg>` → `height:100%` with `preserveAspectRatio="xMidYMid meet"`, so all 12 nodes (incl. the previously cut-off "Methional") scale to fit with no internal scroll/cutoff; legend, title and the results button stay visible. (2) **Step-3 profiles enlarged + confirmed scalable vector** — analytical trace cap 210→270px, sensory radar 250→310px; both are inline `<svg>` with `viewBox` + `width:100%` (no `<img>`/PNG anywhere), so they scale cleanly and Step 3 still fits without page scroll.
- Files:  `app/dev/research_reaction_network.html`.
- Why:    Lior's review: network was cut off (wanted fit-to-screen); profiles a bit bigger + must be scalable SVG, not PNGs.
- Result: Verified — `node --check` OK; tags balanced (sections 3/3, svg 5/5); `net-wrap overflow:hidden` + `preserveAspectRatio` present; caps 270/310; **0 `<img>` for the charts** (6 `viewBox`); all prior behavior preserved. Flagged dev screen — nothing to prod.
- Next:   Live viewport pass on `deploy-dev` to confirm the network fits across screen heights.

## 2026-08-31 · Project Coordinator · PARALLEL team run — Analytics as a 3rd top-nav section + workspace cleanup (consolidated)
UI/UX Designer + Full-Stack ran SIMULTANEOUSLY on disjoint files against Lior's ask: remove the marked areas in the Analytics workspace, then add **Analytics** as the 3rd top-nav section that opens the workspace. Staged **flag-first** — new nav flag `analytics_module` (dev ON / prod OFF). Coordinator verified, registered the flag, consolidated.

### UI/UX Designer · workspace removals + nav chip — `app/dev/analytics_workspace.html` + `app/meatcode_mockup.html`
- What:   **Workspace** — removed (per Lior's annotated screenshot) the topbar subtitle "Bring your own data → compare to reference", the results H1 "Aligned volatile profiles" (`#resTitle`, with the `renderResults` assignment guarded so no null throw; "GC-MS data comparison" eyebrow kept), and the left-sidebar "Reference library" section (label + 3 rows + dangling divider). No stray "Text" added. **Mockup** — added an ADDITIVE, **flag-gated** "Analytics" nav chip as the **3rd** item (Oracle · Research · Analytics · Simulate) via a load-time IIFE after the nav-normalize pass; shows only when `body.ff-analytics_module` (handles the async `/api/flags` race with a MutationObserver; idempotent via a `data-analytics-chip` guard); click → full-page nav to `/app/dev/analytics_workspace.html`. Oracle/Research/Simulate untouched.
- Result: Verified — workspace + mockup inline scripts `node --check` (11/11 mockup); tags balanced; removals confirmed gone; chip present, flag-gated, additive.

### Full-Stack · /analytics pretty-URL — `server/meatcode_server.py`
- What:   Added a bare-path rewrite in `do_GET` — `/analytics` and `/analytics/` → `/app/dev/analytics_workspace.html` (mirrors the `/command-center` sibling rule, just before `super().do_GET()`), GET/read-only, behind the same gate. Matches only the bare path (doesn't shadow `/analytics.html`).
- Result: Verified — `py_compile` clean; live boot + curl: `/analytics` & `/analytics/` = 200 (serves the workspace, title confirmed), `/analytics.html` = 404, `/templates` + `/command-center` = 200 (siblings intact).

### Coordinator · integration
- Registered screen flag **`analytics_module`** (dev:true / prod:false) in `Release Center/features.json` (nav chip + `/analytics`). **Not deployed** — the chip + route are dev-only until `deploy-dev`; the chip stays hidden in prod (flag OFF). Placement decision surfaced to Lior: Analytics inserted as the **3rd** chip (before Simulate). Distinct from the `analytics_workspace` flag (Dev-Area screen listing).

## 2026-08-31 · UI/UX Designer (art director) · Research wizard tuned per Lior's annotated notes (6 changes)
- What:   Applied Lior's 6 annotated-review notes to the Research reaction-network wizard (`app/dev/research_reaction_network.html`): (1) **centered the progress rail** in the upper-middle on all 3 steps; (2) **removed the Step-1 blank gap** (precursor block top-aligned under the rail); (3) **network nodes light-by-default, category color revealed only on hover** (all precursor/reaction/volatile boxes); (4) **removed the redundant right "Volatiles produced" panel** — the network is now full-width (its volatile nodes are already hover+click → compound profile); (5) **minimal tags** — dropped the Step-2 intro paragraph + the reaction-node pathway subtitles, node name-only; (6) **Step-3 profiles fixed & fit-to-screen** (no scrollbar; analytical/sensory capped to fit).
- Files:  `app/dev/research_reaction_network.html`.
- Why:    Lior's annotated `Research area module notes.docx` — reduce visual noise, fix the off-centre rail + half-empty Step-1, and let hover/click compound profiles carry volatile detail instead of a duplicate list.
- Result: Verified — `node --check` OK; tags balanced (sections 3/3, divs 75/75); all 6 changes grep-confirmed; prior behavior preserved (Step-1 auto-advance · Next 2→3 · Back · node→profile→"Dive into corpus" · `/api/reaction-network` fetch + demo fallback · PREVIEW/curated labels · no page scroll).
- Next:   Live viewport pass on `deploy-dev` (Step-3 vertical fit on shorter screens; hover colour reveal feel). Still the flagged dev screen — nothing to prod.

## 2026-08-31 · UI/UX Designer (art director) · Analytics workspace collapsed to 2 steps (review-driven)
- What:   Further simplified `app/dev/analytics_workspace.html` per Lior's note: **removed the Reference-profile step** and **merged Method + Upload into one step**. Flow is now **(1) choose method (GC-MS/NMR) + upload your file → "Compare Samples" → (2) analytical + sensory results**. The comparison now uses a **default reference** (beef striploin) since the picker is gone; the mock never reads a real file (preview). Renumbered panels/sidebar to 2, rewired `goStep`/`setTool`, moved the Compare button to the merged step (`s1compare`, disabled until a file is mock-selected), removed the dead reference selector.
- Files:  `app/dev/analytics_workspace.html`.
- Why:    Lior: "3rd section can be removed; merge 1st+2nd — choose analytic + upload → Compare Samples → analytical graphs."
- Result: Verified — `node --check` OK; 2 panels, 2 sidebar steps, sections 2/2, divs 94/94 balanced; zero dead refs (s2next / goStep(3|4) / refSel / "of 4" / data-panel 3-4 all 0). Still an honest dev preview behind the `analytics_workspace` flag.
- Next:   Visual QA on `deploy-dev`; if a chosen reference is wanted later, re-add a single selector on the results screen (one-line). Promotion to a live 4th module still per `docs/analytics_module_spec.md`.

## 2026-08-31 · UI/UX Designer (art director) · Research wizard rebuild + Analytics-workspace spec changes (review-driven)
Two review-driven UI updates — both dev-zone, already flagged; no live-mockup or backend changes.

**Research reaction-network → 3-step no-scroll wizard** — `app/dev/research_reaction_network.html` (rebuilt). Lior confirmed a guided wizard over the scroll page. Now: a slim 3-segment progress rail (Precursors · Network · Results — no visible step list); **Step 1** two precursor cards **auto-advance** on click; **Step 2** = reaction network (left) + volatiles (right) on one screen, with **hover-aura + click-to-open inline compound profile** — the profile's **"Dive into the full database corpus →"** (`/app/meatcode_mockup.html#database`) is the ONLY journey exit; closing it stays in-module; **Next** → Step 3; **Step 3** = analytical + sensory + "Compare with your own data →" (`analytics_workspace.html`). No page scroll (100vh + bounded internal areas), slide/fade transitions, Back arrow. Kept the endpoint fetch + demo fallback, curated/backed labels, PREVIEW banner. Verified: `node --check` OK; tags balanced (div 82/82, sections 3/3); all interactions wired.

**Analytics workspace simplified per `docs/analytics_module_spec.md`** — `app/dev/analytics_workspace.html`. Removed the **"Confirm format"** step → **4 steps** (Method · Upload · Reference · Results); single reference selector + **"Compare Samples"** → results (full analytical + sensory). Renumbered panels + sidebar, rewired `goStep`/`setTool`/`setRef`, removed the dead `renderMap`/column-mapping. Verified: `node --check` OK; sections 4/4, 4 panels, 4 sidebar steps; zero dead refs (renderMap / panel-5 / "of 5" / mapBody all 0). The spec **`docs/analytics_module_spec.md`** (new) also covers **Analytics as a 4th toggleable module** (flag registry + a flag-gated nav-append) — that live-nav integration is the flag-first implementation step, on Lior's go.
- Files: `app/dev/research_reaction_network.html`, `app/dev/analytics_workspace.html`, `docs/analytics_module_spec.md` (new).
- Next: visual QA on staging (`deploy-dev`); promote each into the live scenes when approved (Research wizard → `#research`; Analytics module → nav chip per the spec).

## 2026-08-31 · Project Coordinator · PARALLEL team run — Research reaction-network journey (UI + backend, consolidated)
UI/UX Designer + Full-Stack ran SIMULTANEOUSLY on disjoint files against Lior's confirmed architecture: the Research journey becomes **Lipid / Aqueous precursors → Heat + Reaction Network → Volatiles → Analytical + Sensory profiles** (distinct from Simulate — explores the reaction network from our data, doesn't predict from conditions). Decisions: curated-but-honest network enriched with real data (1a) · **two separate** branch networks (2b) · inline profile panels linking to the analytics workspace (3a) · replaces the landing journey, DB browsing kept reachable (4a). Staged **flag-first in the Dev Zone** — new screen flag `research_reaction_network` (dev ON / prod OFF). Coordinator verified both sides, registered the flag, consolidated.

### UI/UX Designer · Research reaction-network journey — `app/dev/research_reaction_network.html` (new)
- What:   Self-contained Dev screen: entry chooser (Lipid = fats→lipid-oxidation / Aqueous = amino acids+sugars→Maillard+Strecker) → SVG network graph (precursor→reaction→volatile columns, 180 °C oven/heat motif, solid=corpus-backed / dashed=curated legend), **two different networks per branch** → volatiles row with mention counts + "Browse in database →" (keeps DB reachable) → inline **Analytical** (dual-trace chromatogram + detected/aligned/test-only) + **Sensory** (8-axis radar) reusing the analytics_workspace look, each with "Compare your own data →" → `/app/dev/analytics_workspace.html`. Consumes `GET /api/reaction-network` with a graceful embedded-demo fallback; honest preview labels throughout.
- Result: Verified — inline script `node --check` OK; tags balanced (div 77/77, section 4/4, svg 5/5); both branches + all 4 steps present; stamped.

### Full-Stack · reaction-network endpoint — `server/meatcode_server.py` + `server/reaction_network.py` (new)
- What:   Read-only `GET /api/reaction-network?branch=lipid|aqueous`. Precursors/reactions/edges = curated skeleton (`backed:false`, vocab-aligned to the taxonomy); **volatiles pulled LIVE from Neon `meaty_volatile_library`** (273 compounds) filtered by branch pathway, ranked by real `mentions_count` (`backed:true`); analytical counts + 8-axis sensory computed from real odour descriptors. SELECT-only; invalid branch→aqueous; DB down→curated skeleton + `status:preview` (never 500). Builder logic isolated in `reaction_network.py` (executes no SQL itself → testable + safe-degrading).
- Result: Verified vs **live Neon** — lipid 175/62/113 (octanal/decanal/hexanal/1-octen-3-ol…), aqueous 116/47/69 (2-methylbutanal/methional…); `r:strecker` honestly stays `backed:false` (no top volatile attributed yet). Both files `py_compile` clean; contract key/edge assertions pass; no route shadowing.

### Coordinator · integration
- Registered screen flag **`research_reaction_network`** (dev:true / prod:false) in `Release Center/features.json` (valid JSON). Both sides built to the same contract, so the UI consumes real data once deployed; until `deploy-dev` the endpoint 404s and the UI runs on its embedded demo (honest labels in both modes). **Not deployed.** Next: `deploy-dev` to see it live on staging with real volatiles; when happy, decide promotion into the live `#research` scene (flip `prod` / port). Data follow-up (Full-Stack): `reaction_participants` is empty → flip skeleton edges to `backed:true` when real precursor→volatile links land.

## 2026-08-31 (pm) · Project Coordinator · Demo-prep run — GC-MS/NMR measurements browser + Pablo's simulator LIVE (mock) + 10-min run-of-show (consolidated)
- What:   3-lane parallel build for the demo, disjoint files (UI/UX → `app/meatcode_mockup.html` · Full-Stack → `server/maillard/adapter.py` · Advisory → `docs/`). Coordinator verified, reconciled the seam, and wrote back. **Non-colliding with** the same-day "Analytics workspace" dev-zone screen (`app/dev/analytics_workspace.html`) below — that is the bring-your-own-data upload→compare flow (board A3); THIS run is the in-product `#analytics` **methods browser** + the live `#simulate` wiring. Lior now has both GC-MS/NMR surfaces.
- Seam reconciled: UI/UX wired `#simPredictBtn` **live** to `/api/simulate` (with the synthetic banner) in parallel while Advisory's run-of-show still described that button as a canned animation — Coordinator corrected the run-of-show's Simulator segment (both the `#simulate` Predict button and the Oracle chip are now live). Also synced `CONTRACT.md` §2 units (added `mM`/`mmol/L`; the adapter already accepts them).
- Result: `app/meatcode_mockup.html` (measurements browser + live simulator), `server/maillard/adapter.py` (mM units + demo-worthy mock), `server/maillard/CONTRACT.md` (units synced), `docs/meatcode_demo_runofshow_2026-08-31.md` written to the repo. Verified: mockup 10/10 inline `node --check` + tags balanced; adapter `py_compile` + mock HTTP run (health=mock, flag-off→404, mM accepted, meaty-forward compounds). **NOT deployed.**
- ⚠ Demo gate: `/api/corpus`, `/api/compare`, `/api/simulate` are **404 on prod** → the demo MUST run on `deploy-dev` staging or `run-local` localhost, with `maillard_sim` ON and Neon awake. **B1 (deploy) + B2 remain [CP].**
- Next:   Wave 2 (Neon tagging+query verify · 50-paper extraction+QA · Yizhou abstracts) can't run on the cloud agents — **Neon is network-blocked from the sandbox** (port 5432 times out; `.env.dev` has only `DATABASE_URL`). Reroute to Lior's Mac / Claude Code; pending the Yizhou-notes location + the 50-paper source.

### UI/UX Designer · GC-MS/NMR measurements browser + live simulator wiring
- What:    #analytics → a measurements browser: each method card opens a detail view (inline-SVG placeholder spectrum [GC-MS chromatogram / NMR ¹H, loudly labelled illustrative] + honest "what it measures/detects" + its live /api/corpus slice); GC-MS + NMR fully pressable, planned methods get an honest "no reference spectrum yet" panel; existing multi-select corpus union preserved via per-card checkboxes. #simulate → #simPredictBtn now POSTs /api/simulate (form-built, unit mM, same-origin) and renders the real response: pct/fill, compounds table via the SIM_TBODY marker, off_notes, and the mandatory SYNTHETIC banner+disclaimer on synthetic:true; 200/202-poll/404/4xx-5xx handled; conditions + precursor amounts editable; fake literature card made honest.
- Files:   app/meatcode_mockup.html
- Result:  Works on staging/localhost with graceful 404s (spectra+measures static, so GC-MS/NMR demo with no live data). 10/10 inline <script> node --check clean; tags balanced (div 1225/1225, script 13/13, svg 213/213); Oracle SSE + Pablo credit untouched.
- Next:    Needs Full-Stack's mM acceptance for the synthetic compound table (landed); "+ Add another precursor" row-add still unwired (two shown precursors are read live + editable).

### Full-Stack Engineer · Simulator mock verified + mM units + demo-worthy output
- What:    Added mM / mmol/L / mmol/l to the simulate unit allow-list (UNITS in adapter.py) — the #simulate form submits mM, which 400'd every real submit. Made the mock demo-worthy: replaced random compound shuffling with a deterministic, precursor-aware affinity ranking (meaty thiols lead a cysteine+ribose broth; lipid notes drop out with no lipid precursor) + curated per-compound reaction_families. Still 100% synthetic (synthetic:true on envelope + every compound, disclaimer + strengthened warnings).
- Files:   server/maillard/adapter.py (changed, stamped). server/meatcode_server.py (verified only, NOT modified — unit list lives solely in the adapter; the server delegates validation).
- Result:  mM accepted (HTTP POST /api/simulate → 200 ok:true synthetic:true mode:mock); legacy units still pass, junk still rejected. Mock returns the full contract shape, deterministic, meaty-forward (2-acetylthiazole, 2-furfurylthiol, bis(2-methyl-3-furyl) disulfide, 2-methyl-3-furanthiol, 2-acetyl-1-pyrroline…). py_compile clean; health=mode:mock; flag OFF → routes 404; /api/corpus reachable (503 only because Neon is network-blocked in-sandbox).
- Next:    CONTRACT.md §2 units synced by Coordinator. Live http/docker Maillard backend + live /api/corpus counts remain deploy-time verification.

### Advisory · 10-minute demo run-of-show (2026-08-31)
- What:    docs/meatcode_demo_runofshow_2026-08-31.md — segment-by-segment run-of-show w/ click-paths, timing, talking points, fallbacks, honest framing, pre-demo checklist.
- Files:   docs/meatcode_demo_runofshow_2026-08-31.md
- Result:  5 segments (Oracle 2:30 · Research→corpus 1:45 · Analytics 1:15 · Simulator 1:30 · Compare 1:00) + hook 0:30 + close 0:30 = 9:00 (1:00 buffer). Checklist gates the demo on deploy-dev/localhost (endpoints 404 on prod), maillard_sim ON, Neon awake, timed dry-run. (Coordinator note: the "#simPredictBtn is canned" caveat is now stale — UI/UX wired it live this run; the Simulator segment was corrected accordingly.)
- Next:    Lior to pick host (deploy-dev staging OR run-local), confirm maillard_sim ON, run one timed dry-run confirming the SYNTHETIC banner fires.

## 2026-08-31 · UI/UX Designer (art director) · Analytics workspace (bring-your-own GC-MS/NMR) — new Dev-Zone screen, flagged
- What:   New guided **Analytics workspace** for the Analytics zone. A scientist picks the method (**GC-MS / NMR**, top-bar dropdown), runs a 5-step guided flow — method → upload → confirm the detected format → pick a MeatCODE reference profile (beef / chicken / pork / plant-based analog) → compare — and lands on a full comparison workspace: reference-vs-sample overlay (chromatogram for GC-MS / ¹H spectrum for NMR, x-axis flips per method), analytical profile (detected / aligned / test-only + sparkline), a modelled 8-axis sensory radar, a filterable peak-alignment table, evidence & resources, and the connected-flavor-system stepper. **Honest preview:** guided-stepper mockup on generated/illustrative data — **no real file is parsed**; a top banner + "Demo dataset" pill + footer note all say so (placeholder rule).
- Files:  `app/dev/analytics_workspace.html` (new). `Release Center/features.json` (new `screen` flag **`analytics_workspace`**, **dev:true / prod:false**, status preview, destination = Analytics zone / board A3). No live-mockup or backend changes.
- Why:    Lior: build a static analytics-visualization module for the Analytics zone in the Dev Zone, promotable to prod by flipping one toggle. This is board **A3** (meat-profile comparison vs the user's own data). Design matched to Lior's screenshot; GFI seaweed-teal tokens.
- Result: Verified — `features.json` valid JSON + flag reads (screen · dev on · prod off); workspace inline script passes `node --check`; markup balanced (5/5 sections, 123/123 divs, 5 step panels). Auto-listed under Dev Area → Screens (registry renders from `/api/flags/all`). **Not deployed** — visible on the dev site after `deploy-dev`; flip `prod:true` (then `promote-to-prod`) to graduate it.
- Next:   Gating decisions before it's real (both open on the board): **GC-MS/NMR reference-data source** (WUR / literature-mined / synthetic-and-labelled) and whether v1 parses a real upload vs bundled samples. Then wire the compare step to real `/api/*` + the fingerprint schema (A1). Design follow-ups on request: NMR-specific sensory axes, more reference cuts.

## 2026-08-31 · state-curation pass (Coordinator) · de-conflicted CLAUDE.md + PROJECT_STATE.md against current reality
- What:   Curated the two canonical steering files so a fresh Claude Code / agent session starts from clean, non-contradictory state (per the `meatcode-curate-state` skill; conflict order Advisory→Algorithm→Full-Stack→Data→UI/UX). No new facts invented — everything folded in was already recorded in this log / `TEAM_BROADCAST.md` / `MVP_BOARD.md`.
- Files:  `CLAUDE.md` (stamp; start-of-session reads now include MVP_BOARD + TEAM_BROADCAST; deploy flow corrected to the `Release Center/` scripts with `deploy.command`/`sync_meatcode.command` marked retired; brand corrected wine/pomegranate → **seaweed-teal**; "~34 sources / Phase-1 crux" key-facts refreshed to ~818 + MVP framing; repo-map server line notes the grounded Oracle + current endpoints). `PROJECT_STATE.md` (stamp; **Where-we-are** Phase-0→1 → MVP/end-Aug + B1/B2; grounded retrieval moved from In-flight → **SHIPPED** with the open benchmark/reranking/B2 items; **Next** replaced the stale Jun/Jul Asana list with the current P0 spine; **Decisions** gained 2026-07-22 MVP, 2026-07-23 GC-MS-preview + deploy-split; **Open items/risks** refreshed to B1/B2 + ungoverned-corpus + ungated /api/corpus + parallel-session hygiene, dropping the stale 496-sources/empty-retrieval bullets; stale "Latest team broadcast" pointer updated to 2026-08-16). `AGENT_UPDATE_LOG.md` (this entry).
- Why:    Lior: keep the markdown the agents read most current so Claude Code sessions begin from the latest information, and stamp them with today's date. The bottom half of PROJECT_STATE + several CLAUDE.md facts had drifted months stale and contradicted the newer top-of-file content.
- Result: Both files stamped **2026-08-31**; automated audit clean (code fences balanced; every targeted stale string — "Phase 0 → Phase 1 hinge", "~34 to 1,000", "496 sources (462", "retrieves nothing at all", "wine / pomegranate palette", "~34 migrated", "sync_meatcode.command" — now absent). Feature/changelog history (v12.x + the Aug runs) left intact — this pass only de-conflicted the steering sections.
- Next:   Lior commits/deploys via the `Release Center/` flow (`deploy-dev.command` → staging → `promote-to-prod.command`). B1 (deploy) + B2 (quarantine write-back) remain the critical path.

## 2026-08-16 (pm) · Project Coordinator · Oracle capability demos + live corpus filter + first-class Analytics scene + dev-banner removal — 4-lane PARALLEL run (consolidated)
- What:   Ran Lior's 4-task sprint across 4 lanes IN PARALLEL, split by disjoint file ownership (UI/UX → `app/meatcode_mockup.html` · Full-Stack → `server/meatcode_server.py` · Data → `db/research_chip_map.json` + `db/CORPUS_FILTER_NOTES.md` · Advisory → `docs/oracle_demos_and_corpus_filter_2026-08-16.md`). Zero file collisions. The shared API contract held with **ZERO slug corrections** — Data validated all 40 taxonomy slugs against `keywords_topics.json`, so the UI's `data-topics`, the server's `CORPUS_PHASES`, and the map are all consistent. Coordinator verified each deliverable (node --check / py_compile / json.tool / route-shadow / tag balance) and wrote all four back to the repo.
- Contract: **NEW `GET /api/corpus?phase=<juice|lipid|analytics>&topics=<slugs>`** (per-slug + `phase_topics` live counts, deduped `totals`, ≤50 rows) · **NEW `POST /api/compare`** (1–2 molecule profiles side-by-side, honest `in_corpus:false`) · **NEW `GET /api/molecule-profile/{id}`** (thin alias = `/api/molecules/{id}`) · reuses `POST /api/ask` (grounded SSE) + `POST /api/simulate` (mock, `maillard_sim` flag).
- The four tasks: (1) Research Juice/Lipid sub-topic chips now really toggle (multi-select/deselect) and live-query `/api/corpus`, re-rendering the count line from real totals with per-chip counts + 0-count grey-out. (2) Analytics promoted out of the Dev Area into a first-class in-product `#analytics` scene reachable from the Research "Analytics" tile (its 6 method cards are live-corpus chips). (3) The `#ffDevBanner` "DEV · staging" ribbon removed from the mockup. (4) The four Oracle starter chips became capability demos: Maillard synthesis route (illustrative schematic + grounded `/api/ask`), Explore the lipid corpus (`/api/corpus`), Predict with the simulator (`/api/simulate` MOCK — mandatory synthetic banner), Compare molecules (inline in the Oracle thread via `/api/compare`, never navigates away).
- Seam decision left OPEN for Lior: `/api/corpus` counts shipped **UNGATED** (all tagged sources); Data recommends the Oracle's `relevance_llm≥60` gate so Research and the Oracle count the same corpus. One-line SQL change; logged as MVP_BOARD open decision #9.
- Note: `server/maillard/adapter.py` IS in the repo (29 KB) but wasn't staged into the sandbox, so Full-Stack couldn't run the mock end-to-end here — the simulate path is unchanged/intact; verify live at deploy-dev.
- Result: 5 files written to the repo (mockup, server, 2 db files, 1 docs file). **NOT deployed.** Lior: `deploy-dev.command` → verify staging → `promote-to-prod.command`.
- Next:   Lior decisions — (a) gate corpus counts to ≥60? (b) leave `#analytics` preview ON in public prod (analytics flag is prod:true, only GC-MS real)? (c) taxonomy has no finer slug than `lipid_oxidation_topic` for lactones/cholesterol-oxidation/rancidity/methyl-ketones — add MED topics for real Lipid granularity? (d) retire the now-inert `dev_banner` flag. **B1 (deploy) + B2 (quarantine write-back) remain [CP].**

### UI/UX Designer · Research live-corpus chips + Analytics scene + Oracle demos + banner removal
- What:    (T3) Removed the #ffDevBanner ribbon (CSS + element, no dangling refs). (T1) #research-sub juice/lipid sub-cards now carry data-topics (taxonomy slugs) and are a real toggle multi-select; on enter + every toggle they debounce-query GET /api/corpus and re-render the count line from totals + per-card source counts from phase_topics (0-source cards greyed); selection stashed to mc_research_topics for #database. (T4) The 4 Oracle starter chips became capability demos (data-demo dispatcher; generic starter handler skips them): (a) Maillard reaction-route schematic strip + the EXISTING grounded askOracle(); (b) inline lipid-corpus card; (c) inline simulator card (canned POST /api/simulate) with the mandatory synthetic banner + disclaimer; (d) inline compare card (POST /api/compare, diff via fields[].differs, user-entered labelling) — none navigate away, askOracle()/SSE untouched. (T2) Analytics is a first-class #analytics scene (4-region shell, Research active) with 6 live-corpus method chips (ANALYTICS map); the Research tile routes to #analytics and the dev/analytics.html dependency is dropped; NAV_CAT + SCENES register it.
- Files:   app/meatcode_mockup.html
- Result:  Works against the shared contract with graceful loading/empty/error/not-deployed states (corpus/simulate/compare all 404 until deploy → honest preview copy, never blank). Mock simulator output always shows the "synthetic — not a real simulation" banner. Verified: all 10 inline <script> parse under node (0 errors); tags balanced (section 15/15, div 1187/1187, style 4/4, script 13/13, comments 58/58); #analytics section self-contained (58/58 divs, 4 regions, 6 cards, results panel); greps confirm ffDevBanner gone, 24 data-topics (18 sub-cards + 6 analytics), 4 data-demo chips + dispatch present, tile → #analytics.
- Next:    Confirm live once endpoints deploy: /api/corpus phase_topics shape (esp. whether 0-count topics are included → per-card greying) + slugs (Data validated); /api/compare column/profile keys (name/in_corpus). In this file setOracleEmpty() rebuilds only the empty welcome state, not the starter row (chips live in the persistent composer) — so a single chip copy, and "New chat" retains the new demos.

### Full-Stack Engineer · /api/corpus + /api/compare + /api/molecule-profile alias
- What:    Added GET /api/corpus (phase→taxonomy-slug corpus counts/rows for Research chips + Analytics + Oracle lipid demo), POST /api/compare (1–2 molecule profiles side-by-side, honest in_corpus:false), and GET /api/molecule-profile/{id} (thin alias = identical /api/molecules/{id} payload). Factored the molecule-detail SQL into one shared _molecule_detail() reused by all three + the existing detail route. Phase→slug sets in a module-level CORPUS_PHASES; phase_topics labels read once from keywords_topics.json.
- Files:   server/meatcode_server.py
- Result:  Contract shapes returned exactly (corpus: ok/phase/topics/counts/phase_topics/totals{papers,molecules}/rows≤50 by relevance_llm; compare: ok/columns/fields[{key,label,a,b,differs}]/note?). All SELECT-only, auth-gated, degrade to 503 when DATABASE_URL missing. py_compile clean; route-shadow checks pass (molecules list before /{id} regex before /molecule-profile regex before /corpus; compare in do_POST after auth); all 41 phase entries (40 distinct) validated against keywords_topics.json (0 missing); compare/selection logic unit-tested. Maillard mock path verified intact (flag prod-off) — unchanged.
- Next:    Live-Neon verification of corpus counts/totals + compare deferred to deploy-dev (no psycopg2 in the staged container). NOTE: server/maillard/adapter.py was not in the snapshot (only CONTRACT.md) — it IS in the repo; confirm before deploy. compare will auto-surface cas_number/pubchem_cid the moment /api/molecules/{id} exposes them.

### Data Engineer · Research chip → taxonomy-slug map + corpus-filter spec
- What:    Mapped all 24 Research sub-topic chips (Juice·Lipid·Analytics) to real taxonomy topic_slugs; wrote the /api/corpus filter SQL spec + honest coverage flags.
- Files:   db/research_chip_map.json, db/CORPUS_FILTER_NOTES.md
- Result:  24 chips / 3 phases / 40 distinct slugs; ALL slugs validated vs the bible with a throwaway loader — 0 corrections (the provisional mapping was already clean, slug contract stays stable). Backing: 5 strong·10 medium·9 thin; 9 thin chips flagged for grey-out (3 are coarse single-slug lipid_oxidation_topic proxies). SQL specced: per-slug LEFT-JOIN count (0-safe) + deduped COUNT(DISTINCT source) total + source_molecules molecule total, recommended gated relevance_llm>=60 to match the Oracle. JSON valid (json.tool).
- Next:    Live count verification once B1 deploys /api/corpus (counts are runtime, not in these files). Taxonomy gap for Lior: no finer slug than lipid_oxidation_topic for lactones/cholesterol-oxidation/rancidity/methyl-ketones — add MED topics if he wants real Lipid granularity. Until B2 (write-back) lands, gated counts can still include Daniel-rejected sources.

### Advisory · Decision + honesty note for the Oracle-demos & corpus-filter run
- What:    docs/oracle_demos_and_corpus_filter_2026-08-16.md — contract summary, honesty rules, scope note, reviewer framing, test paths.
- Files:   docs/oracle_demos_and_corpus_filter_2026-08-16.md
- Result:  Documented the 4-task run + the shared API contract. Locked 5 honesty rules: mock simulator always banners synthetic (CONTRACT.md §0/§3, maillard_sim prod:false); corpus chips grey out 0-count slugs (818 src, 39% pass gate); Analytics stays preview (GC-MS=MVL, rest thinner); the Maillard schematic is illustrative not sim output; dev-banner removal must not blur prod/staging. Reviewer-facing "what this is/isn't" block drafted (feeds lane 8). Proposed board delta applied by Coordinator (A7, lanes 1/3/6/8, new A9). Explicitly states B1/B2 remain [CP] and this run does not reorder the spine.
- Next:    Lior/Daniel — confirm the synthetic banner renders on every mock response; OK to leave #analytics preview ON in public prod?; show the simulator externally mid-Sept?; retire the now-moot dev_banner flag.

## 2026-08-16 · Project Coordinator · Maillard simulator integration — 3-lane parallel run (consolidated)
- What:   UI/UX + Fullstack + Advisory ran simultaneously on disjoint files (UI/UX → `UI-UX Designer/` · Fullstack → `server/` + `render.yaml` + features.json · Advisory → `platform_docs/` + MVP_BOARD) on Lior's Maillard integration brief. All three delivered; Coordinator verified the seam between them.
- **The verified constraint that settles the brief's biggest question:** production is Render `runtime: python` running a stdlib ThreadingHTTPServer — it **cannot spawn Docker**. "Run the container per request" is impossible in prod, not merely slow. Architecture therefore: separate `runtime: docker` service (or dev-only local container) behind a same-origin `/api/simulate` proxy on the existing server, so the one shared password still covers it and there is no CORS and no second credential.
- **⚠️ CROSS-LANE MISMATCH FOUND (needs fixing before any port):** the UI wireframe designs the formulation builder around typed **mM** amounts (34 occurrences) but `server/maillard/CONTRACT.md` accepts only `mg, g, mmol, mol, ppm, ppb, percent` — **`mM` is not a valid unit**, and the condition key is `ph`, not `pH`. A UI built as designed would be rejected by the API on every submit. Resolve by either adding `mM`/`mmol/L` to the contract (recommended — it is what a flavour chemist actually types) or changing the builder to `mmol`. Owner: Fullstack + UI/UX, before Phase 1 is built.
- Result: verified live end-to-end on a test port (`APP_ENV=dev MAILLARD_MODE=mock`): `/api/simulate/health` → 200 with `mode:mock`; a valid submit → `ok:true, synthetic:true`, ranked compounds with ppb yields + off-note risks + a SYNTHETIC PLACEHOLDER disclaimer; invalid unit → 400 `INVALID_PRECURSOR` naming the field and the allowed list; missing `ph` → 400 `INVALID_REQUEST`. Flag gate holds (prod → 404). `py_compile` clean; features.json valid (11 flags, `maillard_sim` prod=false); render.yaml still exposes only the existing `meatcode-oracle` service (the Maillard service block is deliberately commented out — nothing is billed).
- Next:   Lior decisions — pay for the second Render service? which precursors may a user select? mid-Sept external framing? Advisory recommends **Phase 1 only, flagged, on demo data** for 31 Aug, with prod `#simulate` keeping its synthetic label, and **B1/B2 still outranking this**.

_Last updated: 2026-08-15 (night) · Project Coordinator · features.json becomes a dated/located REGISTRY with per-item toggles · Oracle v11 chat ported into the LIVE product · escape frame on all 7 dev screens · ff-new_logo dead switch fixed_

## 2026-08-15 (night) · Project Coordinator · Lior round 3 — registry with dates + locations + toggles · live Oracle chat · dev-screen frame
- What:   Three parallel lanes on Lior's asks. (1) **Registry**: the Features area now answers "what, when, where" for every feature AND screen, with a Dev/Prod toggle per item and an "+ Add a new entry" form so future items register themselves. (2) **Oracle port** into the real product, per Lior's four answers: full chat thread + keep the existing rail · keep the grounding line IN FULL (818 sources, keyword/FTS, relevance_llm ≥ 60) · remove the ORACLE eyebrow + "Ask the Oracle" heading · screens get a per-screen `destination`. (3) **Escape frame** on the five remaining dev screens.
- Coordinator fix: the registry agent found **`new_logo` was a dead switch** — the mockup's CSS targeted `body.ff-new-logo` (hyphen) while the flag emits `body.ff-new_logo` (underscore). Realigned all 3 selectors to the flag key and updated the registry note; the toggle now actually does something.
- Result: 10-entry registry (schema v2) with dates mined from this log, not invented; live Oracle is multi-turn with real SSE streaming intact; all 7 dev screens share one ← Back / ← Dev Area frame that works served AND from Finder. Verified: server py_compile, mockup 9/9 inline scripts, registry valid JSON, write endpoints 404 on hosted dev.
- Next:   Lior sets each screen's `destination` (fingerprint especially); refresh RELEASE_CENTER.md to schema v2; server-side `event: consensus` + per-source `claims` now have UI readers waiting for them.

### Fullstack Engineer · features.json becomes a REGISTRY (what · when · where · toggle) + /api/flags/upsert
- What:   Schema v2 — each entry gains `kind` (feature|screen), `added`, optional `updated`, `status` (live|preview|placeholder), `where{screen,spot,file}`, optional `note`, and for screens `destination` + `url`; a `_schema` block documents the fields inline. Dates mined from AGENT_UPDATE_LOG.md, never guessed. Server: `save_flags()` now preserves non-`flags` top-level keys (it would have deleted `_schema` on first toggle); NEW `POST /api/flags/upsert` (same local-admin gate) creates/updates whole entries with validation. Hub: Features + Screens render from the registry with name, kind badge, status chip, added date, where-it-lives, destination, and Dev/Prod switches — live when admin, disabled behind "Read-only here — flip features on your Mac… then deploy-dev" when hosted; plus a "+ Add a new entry" form. Hand-written screen cards deleted — future screens need zero HTML.
- Files:  `Release Center/features.json` · `server/meatcode_server.py` · `app/dev/index.html` · `platform_docs/DEV_AREA.md`.
- Result: `/api/flags` still returns a flat boolean dict (ff-<key> intact) · `/api/flags/all` returns full objects · set/upsert validated and reverted after testing (features.json byte-identical to pre-test) · both writes 404 on a hosted-shaped server.

### UI/UX Designer · Oracle goes multi-turn: the approved v11 chat, live
- What:   `#oracle` centre column is now a scrollable multi-turn thread (`#oracleThread`) — each question a user bubble, each answer its own card filled by the EXISTING SSE stream; follow-ups append and auto-scroll instead of wiping the previous answer. Ask box + starters moved into a docked composer (attach, mic, Ask, Enter/Shift+Enter unchanged). Eyebrow + "Ask the Oracle" H1 removed; grounding line kept in full. Two additive readers added: an honest consensus chip ("N support · M oppose · K neutral") and a per-source `claims` list — both render only if the events actually arrive. Chat history became conversation history (`turns:[{q,a}]`); a rail entry replays the whole conversation. New "+ New chat" in the composer; rail itself untouched.
- Files:  `app/meatcode_mockup.html`.
- Result: 9/9 inline scripts pass node --check; tag balance clean; rail/attach/mic/Ask/all SSE handlers verified present; eyebrow, heading and `#oracleAnswerSlot` verified gone. Preserved: finalizeAnswer double-fire guard, related-molecule chips, Lab Stash (now across the whole thread), SESSION_EXPIRED, same-origin guards, no-page-scroll shell.

### UI Engineer · Escape hatches standardised across the remaining dev screens
- What:   `← Back` (history, falling back to the hub) + `← Dev Area` added to analytics, fingerprint, knowledge_graph, versions and oracle_redesign, styled with each file's own tokens. Duplicate hub routes rationalised (analytics/fingerprint/knowledge_graph had both a breadcrumb and a "← MeatCODE"). All root-absolute links rewrite to relative on `file://`, including knowledge_graph's iframe `src` and versions' docs link, so the screens work served AND opened from Finder.
- Result: 8/8 extracted scripts pass node --check; both controls grep-confirmed in all five; every rewritten target verified to exist on disk; tag balance unchanged. All 7 dev screens now share one escape frame.

## 2026-08-15 (late) · Project Coordinator · Lior round 2 — molecule identity by structure · no more dead-end screens · Oracle chat
- What:   Three parallel lanes on Lior's follow-ups. (1) **Data**: the CAS/CID gap was caused by exact-name-only PubChem lookups; rebuilt on the repo's existing `molecular_pipeline/moldedup` structure-resolution engine (InChIKey-keyed, synonym registry, ambiguity flagging) per Lior's reminder that we already had this code. (2) **UI/UX**: the screen-flow wireframe had no route home — Lior was trapped. (3) **Fullstack/UI**: Oracle turned into a real chat with attach + dictation.
- Result: **Both Neon branches now identical and far richer** — cas_number 110→**568**, pubchem_cid 20→**590**, inchikey/smiles/molecular_formula 0→**590**, 210 rows honestly flagged `id_needs_review` (201 genuinely absent from PubChem, 4 ambiguous, 3 unverified, 2 CAS mismatch) and **34 duplicate-InChIKey groups (70 rows) reported, not merged**. Every wireframe scene now has **← Dev Area** + **← Back** (works under both http and file://). Oracle redesign is a multi-turn **chat** with the left rail untouched, plus paperclip attach (honest preview) and real Web Speech dictation (disabled-with-tooltip where unsupported).
- Next:   Lior decisions: merge-or-keep the 34 duplicate molecule groups before the KG consumes molecule ids; whether the chat thread graduates into the live mockup (needs multi-turn retrieval, not just UI).

### Data Engineer · Structure-first molecule identity: CAS 110→568, CID 20→590, InChIKey 0→590 (both branches)
- What:   `pipeline/enrich_molecules_structure.py` (new) + migration `0010_molecule_structure_identity.sql` (adds inchikey/smiles/molecular_formula/id_match_method/id_needs_review; applied to BOTH branches). Confidence-ordered ladder reusing moldedup's cache/rate-limit/retries: parenthetical decomposition → exact_name → cas_lookup → mvl_cas → normalized_name (unicode dashes, stereo/optical prefixes, spacing) → synonym_registry → autocomplete (accepted only if it collapses to the same match-key). Each resolved CID also yields InChIKey + SMILES + formula + registry CAS.
- Result: prod == dev, verified row-by-row over all 799 rows × 8 fields (0 differences). Rungs: exact_name 499 · unresolved 201 · parenthetical_agree 51 · normalized_name 32 · autocomplete 5 · ambiguous 4 · unverified 3 · cas_lookup 2 · synonym_registry 1 · junk 1. **Zero fabrication**: COALESCE-guarded writes, >1 CID never guessed, typos not auto-corrected, and a synonym-verification guard caught PubChem's depositor record literally named "3-methylindole (skatole)" which is a *different* C18H18N2 compound.
- Next:   human calls on the 34 duplicate-InChIKey groups (e.g. ethanal/acetaldehyde, methional ×3, diacetyl ×3) and the 210 review rows; a ChEBI/HMDB resolver drops into the same interface if we chase the 201 unresolved.

### UI/UX Designer · Escape hatches — no wireframe screen is a dead end any more
- What:   Added **← Dev Area** (to `/app/dev/index.html`) and **← Back** (steps back one scene; falls back to the Flow Map) to the wireframe's **shared** topbar, so no scene can be missing them; Dev Area added to every breadcrumb + the H flow-bar. `file://` handling: all Dev-Area links carry `data-devhome` and are rewritten to `../app/dev/index.html` when opened from Finder. Same treatment applied to `app/dev/compare.html`.
- Files:  `UI-UX Designer/screen_flows_wireframes.html` · `app/dev/compare.html`.
- Result: jsdom audit walks all 6 scenes — Dev Area + Back + Flow Map render on every one; back steps sim→protocol; cold deep-link backs out to the Flow Map; file:// rewrite resolves correctly while the served path stays root-absolute. Fixed an id/global name collision (wfBack→wfBackBtn).
- Next:   make the ← Dev Area / ← Back pair a standard part of the dev-screen frame (analytics, fingerprint, knowledge_graph, versions, oracle_redesign).

### Fullstack/UI · Oracle becomes a real chat (v11) + attach/dictate in the ask box
- What:   `app/dev/oracle_redesign.html` rewritten: scrollable multi-turn **thread** seeded with a 3-exchange conversation (roasted/meaty note → 2-AP precursors → Maillard vs lipid oxidation), each Oracle turn keeping the approved answer-card anatomy. Ask/Enter appends a user turn + a *clearly-labelled prepared* Oracle turn and scrolls to it. **Left rail untouched** (same Pinned/History markup, labels, pin behaviour) — a rail click now loads the whole conversation. Ask box gained a paperclip attach (removable filename chip, nothing uploaded, no fake processing) and a mic using the real Web Speech API (disabled with an explanatory tooltip where unsupported). Popovers moved to fixed positioning for the new scroll container.
- Files:  `app/dev/oracle_redesign.html` (v11). `app/meatcode_mockup.html` inspected only — attach + mic already present, correctly paired and honest; deliberately left unchanged.
- Result: 10/10 inline script blocks pass node --check; headless jsdom run clean — Ask and Enter append matched turns, rail click loads a full conversation, pin toggle works, citation popovers open, mic records and inserts a transcript with a stubbed API and is disabled without one.
- Next:   decide whether the thread graduates into the live mockup (the real work there is multi-turn context in retrieval, not UI).

## 2026-08-15 (evening) · Project Coordinator · Lior's review follow-ups (dev-branch sync + Oracle redesign + Versions/Compare in the dev zone)
- What:   Lior reviewed the morning run and flagged 4 items. (1) **Root-caused the "CAS numbers missing" report**: the enrichment HAD landed — but only on the production branch (`.env` URL); Lior was viewing the Neon **dev branch**. Applied migration 0009 to the dev branch and copied all enrichment by id (CAS 110 · CIDs 20 · junk 1 · tailored abstracts 30 · source_topics 329→569 — verified equal to prod). `.env.dev` now carries the dev-branch DATABASE_URL (gitignored) so local runs hit dev data. (2+3+4) Spawned UI/UX + Fullstack in parallel for the Oracle redesign, the Versions re-migrate picker, and the Compare screen (entries below).
- Result: Dev branch == prod for the enriched fields; Oracle v10 proposal clickable at /app/dev/oracle_redesign.html; version history visible read-only on hosted dev with rollback powers still confined to the local cockpit; Compare ported into the dev zone. NOT deployed — deploy-dev → verify → promote.

### UI/UX Designer · Oracle redesign static artifact (v10 proposal)
- What:   `app/dev/oracle_redesign.html` (new, self-contained): exact reproduction of the approved wireframe Oracle scene (teal tokens, question card, grounded answer with [1][2][3] cites, entity chips) + the v9 Oracle history rail (Pinned + History, pin/unpin). Every control pressable: nav pills → wireframes hash scenes / compare.html; 3 suggestion chips + 6 rail items swap prepared static Q&As; citations + paper/expert chips open metadata popovers; molecule chips deep-link to the Data scene; discussed pairs get "Compare these two →"; Ask honestly flags "Static design — retrieval not wired in this artifact".
- Result: node --check clean; tag balance clean; all on-disk href targets verified; fixed a `window.history` shadowing bug during build.
- Next:   Lior's surgical notes → fold approved patterns into the canonical mockup.

### Fullstack Engineer · Versions screen + Compare screen + read-only release history on hosted dev
- What:   (1) `GET /api/release/history` gate → `_local_admin_ok() OR APP_ENV=="dev"` (prod keeps 404; rollback POST + all writes stay local-admin); `_release_history()` hardened for git-less hosts (Render) — degrades to `{"versions":[],"note":"history unavailable on this host"}`, never 500. (2) `app/dev/versions.html` (new): snapshot list (tag/date/commit/subject, "live now" badge) + per-snapshot "Re-migrate production to this version" — live confirm+POST when admin, disabled with "rollbacks run from your Mac" banner when hosted. (3) `app/dev/compare.html` (new): faithful port of the wireframes COMPARE scene (Flow-2 carry banner, 2-AP vs methional grid, diff chips, "+ Add a third molecule" adds a static methionine column). (4) Hub: cards for Oracle redesign + Compare, new Versions section.
- Result: py_compile OK; dev→history 200 (real snapshot listed) · prod→404 · rollback-without-admin→404 · git-less host→200+note; all inline scripts node --check clean; all hub links resolve.
- Next:   carry real entity names Oracle→Compare via querystring; surface history in release-center.html too.

## 2026-08-15 · Project Coordinator · consolidation of the 5-agent parallel run (Lior's full task list)
- What:   Orchestrated Lior's task list across 5 lanes IN PARALLEL, split by file ownership (UI/UX → mockup only · Fullstack → new app/dev/ only · Data → db/pipeline/Neon only · Algorithm → server + analysis/rag_eval only · Advisory → platform_docs + MVP_BOARD only) — zero collisions with each other or with the concurrent screen-flow run below. Coordinator integration fix: **added the missing `dev_area` flag to `Release Center/features.json`** (UI/UX gated the new button behind body.ff-dev_area but no such flag existed — the button would have been invisible everywhere; now ON in dev / OFF in prod).
- Result: One coherent drop: flagged Dev Area (hub + KG screen + fingerprint placeholder + analytics zone) · Oracle attach preview · consensus agree/oppose SSE event + claims surfaced into retrieval · Oracle-first landing restored (Home off nav) · Research = Juice/Lipid/Analytics with same-hue hover · molecules gained canonical-ID scaffolding (CAS 0→110, CIDs 20-pilot, 1 junk row flagged) · 30 tailored abstracts · 237 papers gained topics (489→252 untagged) · honest RAG eval baseline (groundedness 3.4 · cite-acc 4.8 · coverage 4.1 /10, zero invented citations). **NOT deployed** — Lior: `deploy-dev` → verify staging (flip ff-dev_area) → `promote-to-prod`.
- Next:   Lior decisions: topic aliases (off-note/plant-protein/sensory, ~239 papers) · consensus chip in the UI (UI/UX) · CLAIM_LAYER_NOTES.md schema (Data) · B1 deploy + B2 quarantine write-back stay the critical path.

### UI/UX Designer · Oracle attach (preview) + flagged Dev Area button + Home off nav + Research tiles v2
- What:   (1) Paperclip attach in the Oracle ask box (#oracleAttachBtn + hidden file input): file pick → removable filename chip + "preview" tag; CLIENT-SIDE ONLY, honest tooltip "Attach data or a paper (preview — processing coming soon)", no fake success. (2) "Dev Area" flask link (→ /app/dev/index.html) beside Inventory on all 14 topbars, hidden unless body.ff-dev_area. (3) Home removed from nav — empty hash → #oracle, brand → #oracle, nav = Oracle · Research · Simulate; #home kept in-file, unreachable (cheap rollback). (4) #research = Juice · Lipid ("aroma profiles inside", → #research-sub) · Analytics (→ /app/dev/analytics.html, "preview"); Matrix/Volatiles tiles + protocol CTA removed (scenes intact); per-tile hue (teal/coral/olive) deepening on hover.
- Files:  app/meatcode_mockup.html only.
- Result: 9/9 inline scripts node --check clean; 14 Dev Area anchors = 14 topbars; no Home injection remains; tiles + attach verified.

### Fullstack Engineer · Dev Area zone — app/dev/ (hub · KG embed · fingerprint placeholder · analytics zone)
- What:   Four new static pages, zero backend changes. index.html: Features (live /api/flags/all read-only render + fallback) · Screens (KG / fingerprint / analytics cards + empty next-screen slot) · Documents (release-center, two-env, board, state) · User screen flow (the 6 journeys as CSS box→arrow chains). knowledge_graph.html: full-height iframe of /kg/kg_explorer.html + fallback. fingerprint.html: honest placeholder — canvas 8-axis aroma radar (beef sirloin demo vs dashed plant analog), PLACEHOLDER banner, mock Ask-the-Oracle → #oracle. analytics.html: GC-MS (DATA EXISTS — Meaty Volatile Library, preview scope) · HPLC · Olfactory · H/C-NMR · Spectroscopy (PLANNED).
- Files:  app/dev/{index,knowledge_graph,fingerprint,analytics}.html (all new).
- Result: scripts parse; tag balance clean; all 13 link targets exist; flags renderer matches /api/flags/all shape.

### Data Engineer · Molecule canonical IDs (MVL backfill + PubChem pilot) + tailored abstracts + topic backfill
- What:   Migration 0009 (applied, additive, no DROPs): molecules += familiar_names, found_in, pathway_step, reacts_with, solubility_notes, reaction_rate_notes, is_junk; sources += tailored_abstract. MVL name-match backfill: cas_number 0→110 · pathway_step 0→110 (LipidOx 61 / Maillard 46 / Both 3) · found_in 0→110. PubChem PUG-REST pilot: 20/20 CIDs (network open; exact-name only). Junk: id 188 'Decline' flagged is_junk, not deleted. Tailored abstracts: deterministic template, top-30 by relevance_llm (0→30 of 790 eligible), no API calls. Topic backfill (exact name-match only): untagged 489→252 (+240 source_topics rows).
- Files:  db/migrations/0009_molecule_enrichment_and_tailored_abstract.sql · pipeline/{pubchem_cids,tailor_abstracts,backfill_source_topics}.py (new).
- Result: verified live (before/after SELECTs). Zero fabricated data — familiar_names/reacts_with/solubility/reaction_rate left NULL (no derivable source). Paper ingestion BLOCKED (no Dimensions creds/ingester). Open: alias mapping for 'off-note'/'plant-protein'/'sensory' (~239 papers) — Lior's call.

### Algorithm Expert · Oracle consensus signal + claims layer + closed-corpus RAG eval baseline
- What:   /api/ask emits additive `event: consensus` before `done` (guarded Haiku pass classifies each retrieved source agree/oppose/neutral vs the finished answer → "N support · M oppose"); failure skips the event, never the stream. New auth-gated GET /api/consensus-demo?q=. Claims table (45 rows) finally read: sources SSE payload gains additive "claims" [{id, claim_text, stance, confidence}]. New analysis/rag_eval/: 8 questions → server-identical retrieval → grounding prompt → verifier scoring groundedness/citation-accuracy/coverage + criticisms; CLAIM_LAYER_NOTES.md = growth schema for Data (claim_conditions, claim_measurements, normalized_axis, evidence_tier).
- Files:  server/meatcode_server.py (stamped) · analysis/rag_eval/{run_eval.py, questions.json, results_2026-08-15.json/.md, CLAIM_LAYER_NOTES.md} (new).
- Result: live smoke test passed (status→sources→status→chunk*→consensus→done; consensus {"agree":2,"oppose":0,"neutral":4}); py_compile clean; backward-compatible. Baseline scores: groundedness 3.4 · citation-accuracy 4.8 · coverage 4.1 (/10); zero invented citation ids; all 8 questions needed OR-fallback; thiamine-degradation = confirmed corpus hole; one contradiction flagged (140–160°C vs [699] 120°C).

### Advisory · DEV_AREA.md + KG_DECISION.md + MVP board refresh
- What:   platform_docs/DEV_AREA.md (workbench definition, ff-dev_area OFF-in-prod gating, add-a-screen recipe, placeholders-must-say-so rule) · platform_docs/KG_DECISION.md (two graphs from Postgres, no graph DB; bridge = bottleneck: 23 curated → 712 mined, ~13% molecules/~34% papers linked; claim extraction = bridge densification; canonical IDs first; recommend ~50-paper extraction) · MVP_BOARD.md refreshed (A1 ⚪→🟡 · A4 updated · A5 ⚪→🟡 with bridge stats · lane 2 stays 🔴 [CP] · new A6 Dev Area + A7 Analytics zone).
- Files:  platform_docs/{DEV_AREA,KG_DECISION}.md (new) · MVP_BOARD.md.
- Result: board matches reality; dev-area rules written; KG direction recorded.

## 2026-08-15 · Project Coordinator · PARALLEL team run — 6 cross-navigation screen flows (wireframes + journey spec, consolidated)
UI/UX Designer + Advisory ran SIMULTANEOUSLY on disjoint files, **design/exploration only — nothing touched the live mockup or any deployed file.** Objective (Lior): wire the standalone screens into one end-to-end experience via 6 flows — Oracle→Raw data · Oracle→Data Comparison · Raw Data→Oracle · Protocols→Data · Simulation→Data · Data→Simulation. Both deliverables saved in `UI-UX Designer/`. This advances board item **A2 (UI/UX — scenario & user screen-flow creation)**. Specialists returned entries; Coordinator verified + consolidated (no shared-log races).

### UI/UX Designer · screen-flow wireframes — `UI-UX Designer/screen_flows_wireframes.html` (new)
- What:   Self-contained interactive **wireframe** stitching the standalone screens into the 6 cross-nav journeys — 6 hash-routed scenes (Flow-Map index · Oracle answer · Raw Data table · Data Comparison [net-new] · Protocol detail · Simulate setup+result) on the teal token set + 4-region shell, dev flow-bar (H). Every transition is clickable and renders a **"carry banner"** naming the context handed across (3 cited molecules→table; 2 entities→compare; row→pre-filled Oracle question; 6 protocol targets→table; 6 predicted compounds→table; L-cysteine+D-ribose→Simulator). Realistic domain data; no backend implied.
- Result: Verified — 1 inline script passes `node --check`; tags balanced (6/6 sections, 192/192 divs); all 6 flows reachable from the index.
- Next:   Once approved, port the winning patterns (carry banner, Compare screen, row-level Ask-Oracle / Send-to-Simulator) into `app/meatcode_mockup.html` behind a flag.

### Advisory · screen-flow user journeys + IA — `UI-UX Designer/SCREEN_FLOWS_user_journeys.md` (new)
- What:   Journey + IA spec for the same 6 flows: per-flow goal/trigger, entry point, numbered journey, the exact **context payload** handed off, states/edges, mapping to the 5 MVP journeys, and buildable-now vs design-only with feature-flag guidance. Unifying insight: a single **"entity + context handoff bus"** (capture→stash→route→consume + breadcrumb) — already in embryo as `mc_mol_focus_id`; generalize into `mcHandoff()/mcConsumeHandoff()` as the shared dependency of all six.
- Result: **Buildable now** = Flow 3 (Data→Oracle, zero new backend) · Flow 1 (Oracle→Raw table, molecule half already ships) · Flow 2 (Comparison, client-side over `/api/molecules/{id}`). **Preview/flag-gated** = Flows 5/6 (Sim↔Data — sim is hardcoded, emits names not ids). **Design-only** = Flow 4 (Protocols→Data — `/api/protocols` + protocols table don't exist).
- Next:   P0 for 31 Aug = the handoff bus + Flow 3 + Flow 1; Flow 2 as a `data_compare`-flagged stretch; Flows 4/5/6 preview-gated. Align the `mcHandoff()` payload shape between spec + wireframe before building.

## 2026-07-23 · Advisory (with Lior) · MVP_BOARD.md + GC-MS scope decision + new release process — broadcast to all lanes
- What:   Turned Lior + Daniel's end-of-August task list into a shared, tracked board and updated the whole team. (1) Created **`MVP_BOARD.md`** (repo root) — the 8 end-of-August MVP lanes, the 5 meeting action items, and **2 blocking gaps Claude flagged that were not on the list**, each with owning lane, status, critical-path marking and the real blocker. (2) Recorded the **GC-MS scope decision**. (3) Rewrote the head of `TEAM_BROADCAST.md` with the decision, the new release process, the feature-flag convention, and a per-lane "next move" table. (4) Added the board pointer + the closed decision to `PROJECT_STATE.md`. (5) Mirrored the board as a persistent Cowork dashboard (`meatcode-mvp-board`) for Lior.
- Files:  `MVP_BOARD.md` (new), `TEAM_BROADCAST.md` (new head section), `PROJECT_STATE.md` (decision closed + board pointer), this log. No code touched.
- Why:    Lior: "update all the agents regarding these tasks so everyone will be on the same page." The task list existed only as a meeting screenshot; three of the five action items are one project (GC-MS), and two real blockers were missing from it entirely.
- Result: **DECIDED — GC-MS (J2) = honest preview**, built on clearly-labelled reference data, not a live analytical engine (resolves the open "P0 vs preview?" question; matches the team's own recommendation and makes 31 Aug realistic). Mapped: A1 fingerprint + A3 by-cut comparison + the placeholder all feed the GC-MS preview; A4→Oracle; A5→white-space. Surfaced two **critical-path items absent from the list**: **B1** the v12.1→v12.7 backlog is still undeployed (nothing is demoable until it lands) and **B2** the quarantine→`relevance_llm` write-back is still open (identical to MVP lane 2 "Database quality"). Per-lane next moves assigned: Full-Stack→B1, Data→B2, UI/UX→A2 (highest leverage), Algorithm→A4/benchmark, Advisory→scope-freeze + reviewer-facing doc.
- ⚠️ Process changes every agent must adopt: **`deploy.command` is RETIRED** — work on the `dev` branch, publish with **`deploy-dev.command`**, and reach production only via **`promote-to-prod.command`** (diff + `yes` confirm + release tag; `rollback-prod.command` reverts). Runbook: `platform_docs/TWO_ENVIRONMENT_WORKFLOW.md`. **New feature-flag convention:** anything half-built or "preview" ships behind a flag in `Release Center/features.json` (ON in dev / OFF in prod), toggled from the Release Center — explicitly including the GC-MS preview, the simulation demo and the knowledge-graph view. Guide: `platform_docs/RELEASE_CENTER.md`.
- Next:   Lior + Daniel to answer four open decisions before the dependent work starts: **GC-MS reference-data source** (WUR / literature-mined / synthetic-and-labelled — gates A1+A3) · do users upload real GC-MS data in v1 or pick a bundled sample? · anonymous usage/question log, yes or no? (gates MVP lane 7) · greenlight the benchmark gold set? (gates A4). Dependency order: A1→A3, A5→MVP lane 5.

## 2026-07-22 22:15 UTC · Project Coordinator · MVP goals broadcast to the whole team (5-lane alignment, consolidated)
- What:   Broadcast Lior's **MVP Definition & 5 User Journeys** to every agent and aligned all lanes to it. (1) Saved the canonical north-star doc **`docs/MeatCODE_MVP_Definition_and_User_Journeys.md`**. (2) Ran a **parallel alignment pass** — Data Engineer · UI/UX · Algorithm Expert · Full-Stack · Advisory each read the MVP doc + PROJECT_STATE and returned a tight Done/Gaps/Top-3/Risk readout for their lane (no file edits — assessment only, Coordinator consolidated to avoid log races). (3) Wrote **`docs/MVP_ALIGNMENT.md`** (journey status matrix + P0 spine + cross-lane sequencing + all 5 readouts + open decisions). (4) Refreshed **`TEAM_BROADCAST.md`** to lead with the MVP goals + honest per-journey status + the ordered P0 spine + each agent's next move. (5) Added a **🎯 MVP alignment** section to `PROJECT_STATE.md`.
- Files:  `docs/MeatCODE_MVP_Definition_and_User_Journeys.md` (new), `docs/MVP_ALIGNMENT.md` (new), `TEAM_BROADCAST.md` (rewritten head), `PROJECT_STATE.md` (MVP section + stamp), this log. No code touched.
- Why:    Lior: "broadcast these last project goals to all of the agents." Gives the team one measurable north star (internal demo end-Aug → external P1 validation mid-Sept) and a shared, honest gap analysis so every lane's priorities ladder up to it.
- Result: Team-wide convergence — **J1 Oracle / J3 Literature / J5 Expert Discovery** are working skeletons; **J2 GC-MS is hollow** (no data/UI/endpoint/algorithm — team rec: preview/Phase-2); **J4 Research Planning is design-only**. The two credibility gates that make P1 validation real: **corpus trust** (39% pass the relevance gate; quarantines still don't block retrieval) and a **benchmark harness** proving the Oracle is "comparable-to-or-better-than" general AI (doesn't exist yet). P0 spine set + open decisions surfaced to Lior/Daniel.
- Next:   Lior/Daniel decisions: GC-MS scope (P0 vs preview), greenlight the benchmark eval, close the quarantine write-back, run `deploy.command` to land the month-long backlog. Each lane picks up its P0 item from TEAM_BROADCAST / MVP_ALIGNMENT.

## 2026-07-22 ~22:15 UTC · Full-Stack Engineer · serve the Agent Command Center over https (/command-center)
- What:   Added a pretty-URL rewrite in `server/meatcode_server.py` `do_GET` — `/command-center` (and `/command-center/`) → `/app/agent_command_center.html` (mirrors the existing `/templates` rule, placed just before `super().do_GET()`). The dashboard file already lives in `app/`, so it's now served by the hosted server behind the same `SITE_PASSWORD` gate.
- Files:  `server/meatcode_server.py` (one rewrite rule); `app/agent_command_center.html` (the internal Agent Command Center dashboard — kept in sync with the published Claude artifact; adds dictation + file upload + copy-to-chat orchestration).
- Why:    Lior: dictation must work in a real browser. Browsers block the mic on `file://` (Safari) and inside the sandboxed artifact panel; serving over https removes the restriction everywhere.
- Result: `py_compile` clean; route confirmed present; file present in `app/`. **Not deployed — needs `deploy.command`.** After deploy: `https://<site>/command-center` (enter the site password) → mic works.
- Next:   Lior runs `deploy.command`. Optional cosmetic: hide the in-page "⤢ Open in browser" button when the page is already served over https.

## 2026-07-22 14:16 UTC · UI/UX Designer (via Coordinator) · Home v3 — Data off top nav + Inventory Option A wired
- What:   Two Lior-approved changes to `app/meatcode_mockup.html` on top of v12.6. **(1) Data out of the top nav:** the load-time nav pass now removes the **Database AND Map** chips (was: relabel Database→"Data" and keep) + still injects Home + reorders → top nav everywhere = **Home · Oracle · Research · Simulate**. The Home **Data tile** (→#database) and the `#database` scene + in-content routes are kept, so Data stays reachable off-nav (Lior: "the data module won't be shown as an upper category"). setScene's dynamic active-map dropped the data→chip mapping (those scenes now leave the nav inactive, like #map). **(2) Inventory = Option A (slide-over drawer)** built into Home and wired **client-side only** (shared-password model, no server store — same trust model as Lab Stash): a full-width `#invBtn` below the tiles opens a right drawer (`#invDrawer` + backdrop, Esc/×/backdrop close) with a segmented **Articles · Protocols · Sentences** control. **Sentences** = the real Lab Stash via `window.MCStash.list()` (quote cards, removable, click→reopen the source question in #oracle). **Articles** = new `mc_saved_articles_v1` + a bookmark on each `#molecule-detail` linked-paper row (`window.mcSaveArticle`), empty-state until saved, click→opens the paper DOI/URL. **Protocols** = new `mc_saved_protocols_v1` + a "Save protocol" button on `#protocol-detail`. Button counts = live store sizes (`mcInvRefresh`). All stores versioned + try/catch + dedupe + cap 50.
- Result: 7/7 inline `<script>` blocks pass `node --check`; grep-confirmed nav = Home·Oracle·Research·Simulate (no Data/Database/Map chip) with the Data tile + `#database`/`#map` scenes intact; Inventory button+drawer+3 stores + save affordances present; MCStash consumed (not modified). Preserved: mic dictation, 4 tiles, recents, molecule/protocol detail pages, Toolbench, Oracle SSE, no-scroll shell. Committed to the device (mtime-guarded). File stamp updated to v3.
- Next:   Not deployed — **`deploy.command`**. Inventory Articles/Protocols start empty until the user saves (by design). Protocol detail is still a mock template. Related-molecule chips still deep-link to #database (not repointed).

## 2026-07-22 14:01 UTC · Project Coordinator · Home landing module + detail pages + molecule endpoint (consolidated)
Lior: build a Home module like `UI-UX Designer/meatcode_lean_v1.html`, with a working ask box that carries a typed question into the Oracle and streams the answer there; then (annotated-screenshot follow-ups) nav Home·Oracle·Data·Research·Simulate, mic dictation, recent = chats·molecules·protocols→detail pages, and a "Big Inventory" button as **2 review variants before wiring**. Confirmed the two journey forks with Lior (Home is the new landing; nav/tiles = Oracle·Data·Research·Simulate; recent items open real detail pages). Split by FILE: UI/UX owned the mockup, Full-Stack owned one new endpoint — ran in parallel, met at `GET /api/molecules/{id}`. Coordinator staged files, committed both (mtime-guarded, device unchanged this run), verified integration, built the 2 Inventory previews, and wrote this entry. Verified: mockup 7/7 inline `<script>` `node --check` clean; server `py_compile` clean; `/api/molecules/{id}` not shadowed by the `/api/molecules` list; frontend fetch shape == endpoint shape. Both committed + confirmed on disk.

### UI/UX Designer · Home + detail pages — `app/meatcode_mockup.html`
- What:   New **`#home` landing scene** (lean v1 look, on the app/topbar/canvas shell): eyebrow + "What are you looking into today?" + a REAL typeable ask box with a **mic dictation** button (`#homeMicBtn` via a shared `mcMakeDictation` helper mirroring the Oracle's Web Speech logic — en-US, feature-detected) + **four tiles** (Oracle→#oracle · Data→#database · Research→#research · Simulate→#simulate) + a "Pick up where you left off" list. **Ask box → Oracle**: Enter or Ask sets `#oracleTextarea`, routes to `#oracle`, and calls `askOracle()` so the exact question streams there (reuses the starter-chip submit path). **Home is the new landing** (setScene fallback `oracle`→`home`; logo/brand routes to `#home`). **Nav = Home·Oracle·Data·Research·Simulate**: the load-time nav pass now drops only **Map**, relabels the "Database" chip → **"Data"** (keeps icon), prepends **Home**, reorders every topbar to the canonical five, and **dynamic active state** was added to setScene (scene→category map toggles `.domain.active`, replacing the static per-topbar active). ROUTES gained `['data','database']`. **Recent list** = merge of chats (`mc_oracle_history_v1`) + recently-viewed molecules (`mc_recent_molecules_v1`) + protocols (`mc_recent_protocols_v1`), no experts, seeded when empty; a chat row reopens in #oracle, a molecule row → `#molecule-detail`, a protocol row → `#protocol-detail`. New **`#molecule-detail`** scene (crumbs Data/Molecules/name, meta, tags, Linked-papers card, Ask-the-Oracle + See-on-Map crosslinks) fetches **`GET {API}/api/molecules/{id}`** (same-origin guard + credentials, loading/empty/error, never blanks). New **`#protocol-detail`** scene = representative TEMPLATE (no protocol backend yet — flagged in-UI). Recently-viewed tracking exposed as `window.mcPushRecentMolecule/Protocol`.
- Result: 7/7 inline `<script>` blocks pass `node --check`; scenes `#home`/`#molecule-detail`/`#protocol-detail` present, `#database`/`#map` intact; mic + recent keys + `/api/molecules/{id}` fetch confirmed. Preserved: Related-molecule chips, Toolbench/`MCStash`, Lab Stash, lean restyle, advisory Oracle-notes pass, SSE + status, SESSION_EXPIRED, no-scroll shell. File stamp updated.
- Next:   Not deployed — `deploy.command`. **Protocol detail is mock** (needs a protocols data source to be real). Related-molecule chips still deep-link to #database (not repointed to `#molecule-detail`) — a one-line change if wanted. Hand-off: none of this is in `UI-UX Designer/MeatCODE_mockup_v9.html` yet.

### Full-Stack Engineer · molecule detail endpoint — `server/meatcode_server.py`
- What:   New read-only **`GET /api/molecules/{id}`** (regex branch in `_handle_api_get`, AFTER the exact `/api/molecules` list check so the list isn't shadowed, before `/api/molecule-suggestions`). Two SELECT-only queries: the molecule row + `mentions_count` (same `source_molecules` LEFT-JOIN COUNT as the list), and its linked papers (`source_molecules → sources`, `ORDER BY priority_score DESC NULLS LAST, year DESC NULLS LAST, id DESC LIMIT 10`). Returns `{id,name,category,taste,use_notes,mentions_count,papers:[{id,name,year,journal,doi,url}]}`. 404 `{"error":"not found"}` like `/api/papers/{id}`; inherits the shared no-DATABASE_URL 503 + try/except. Docstring endpoint list + stamp updated; `/api/molecule-suggestions` untouched.
- Result: `py_compile` clean; offline routing test — `/api/molecules`→LIST, `/api/molecules/5`→DETAIL, `/api/molecule-suggestions`→SUGGESTIONS, `/api/molecules/abc`→unmatched; placeholder/param counts 1/1 both queries; JSON key shape matches the contract.
- Next:   Live-verify against Neon after deploy (`source_molecules` FK direction assumed, standard). Seed molecule ids on Home are representative (non-numeric) → they hit the graceful "couldn't load" path until a real numeric id is viewed; real molecule views carry real ids.

### Coordinator · Inventory — 2 review variants (NOT wired)
- Per Lior's "make 2 versions and show me before connecting to server": delivered two standalone previews — **A** a compact Home button opening a Toolbench-style slide-over drawer (Articles/Protocols/Sentences tabs); **B** an always-on 3-column board on Home. Representative content, teal system, no server wiring. Awaiting Lior's pick, then the designer builds + wires the winner.

## 2026-07-22 12:17 UTC · Project Coordinator · PARALLEL run — nav trim + wider answer + related-molecule chips (consolidated)
Lior asked (via team orchestration) for 3 things, built end-to-end: (1) remove Database + Map from the top nav but keep the screens for other journeys; (2) suggest related molecules at the end of each Oracle answer; (3) make the Oracle answer wider. Split by **FILE** so two specialists ran truly in parallel with zero overlap — UI/UX owned the whole mockup, Full-Stack owned the server endpoint — meeting only at one API contract the Coordinator fixed up front: `GET /api/molecule-suggestions?q=&limit=6&exclude=` → bare array `[{id,name,category,taste,mentions_count}]`. Agents edited Coordinator-staged container copies; Coordinator committed both to the device (mtime-guarded — no concurrent-edit clobber this run), verified integration, and wrote this entry (agents did not touch the log/state, avoiding a race). Verified independently by Coordinator: mockup 6/6 inline `<script>` blocks `node --check` clean; server `py_compile` clean; frontend request shape == backend response shape; both files committed and confirmed on disk.

### UI/UX Designer · mockup — `app/meatcode_mockup.html`
- What:   **(1) Database + Map removed from the top nav, screens kept.** A DRY load-time JS pass removes any `.domain` chip whose text is exactly "Database" or "Map" across all 11 topbars → nav is now Oracle · Research · Simulate; the `#database` and `#map` `<section>` scenes and every in-content route into them (dock items, "See on Map", breadcrumbs, and the new molecule chips) are untouched — the screens stay reachable via other journeys. **(2) Wider Oracle answer.** `#oracle .oracle-wrap` max-width 760→**1080px** (answer card fills it); heading/ask-box/starters capped to a centered 780px so only the answer widened; no-page-scroll fixed shell (only `#oracleAnswerSlot` scrolls) preserved. **(3) Related-molecule chips.** After an answer finishes (`finalizeAnswer`), `mcFetchRelatedMolecules(question, answerText)` fetches `GET {API}/api/molecule-suggestions?q=<question+answer>&limit=6` (same-origin `(typeof API_BASE!=='undefined')?…` guard, `credentials:'same-origin'`) and renders a teal "Related molecules" `.oracle-related` chip row at the very end of the answer (below prose, sources, follow-ups). States: loading line → chips; empty array → row hidden; any fetch/JSON error → hidden silently (try/catch throughout); a `data-mc-state` flag dedupes the double `finalizeAnswer` fire so it requests once. Chips carry `data-molecule-id/name`; clicking routes into Database via `mcRouteToMolecule` (sets `mc_db_tab='molecules'` + focus keys, prefills `#db-molecules-search`, `location.hash='#database'` → the DB engine filters/opens that molecule).
- Result: 6/6 inline `<script>` blocks pass `node --check`; scenes `#database`/`#map` present; only real endpoint rows rendered (no fabricated molecules). Preserved: Toolbench/`MCStash`, Lab Stash, the 14:25 lean restyle, the 14:40 advisory Oracle-notes pass, SSE streaming + "Digging the MeatCODE database…" status, SESSION_EXPIRED + same-origin. File stamp updated (UI/UX Designer, 2026-07-22).
- Next:   Not deployed — `deploy.command`. **Hand-off to UI/UX Designer:** these 3 changes are in canonical only, NOT in `UI-UX Designer/MeatCODE_mockup_v9.html` — port them before any v9→canonical promote or it regresses. Real-browser eyeball after deploy: nav shows 3 items, answer reads wider, related-molecule chips appear + route into Database.

### Full-Stack Engineer · server — `server/meatcode_server.py`
- What:   New read-only `GET /api/molecule-suggestions` in `_handle_api_get` (right after `/api/molecules`, under the shared `if not DATABASE_URL → 503` guard + existing try/except). Params: `q` (free text, may be empty), `limit` (default 6, cap 12), `exclude` (CSV of ids; non-integers/blanks dropped defensively). One parameterized SQL, SELECT-only, reusing the `/api/molecules` `source_molecules` mentions-count LEFT JOIN: a scored `ORDER BY (CASE WHEN q ILIKE '%%'||m.name||'%%' THEN 2 WHEN q ILIKE '%%'||m.category||'%%' THEN 1 ELSE 0 END) DESC, mentions_count DESC, m.id ASC LIMIT %s`. So tier 2 = molecules named in the text > tier 1 = chemical-family (category) named in the text > tier 0 = fill by most-referenced; blank `q` → pure top-by-mentions. `exclude` via `m.id <> ALL(%s)` only when non-empty; dedup is structural (one row per molecule). Returns the **bare array** `[{id,name,category,taste,mentions_count}]` (matches the frontend). Docstring endpoint list + file stamp updated.
- Result: `py_compile` clean. Offline checks (no Neon/psycopg2 in sandbox, so no live query — expected): placeholder-count == param-count on both exclude/no-exclude paths, CSV exclude parser drops non-ints, and a Python model of the CASE/ORDER BY reproduced the correct tier order + cap + exclude + blank-q behavior. `%%` is the psycopg2-escaped literal `%` (verified in-file), and user input is bound-param only.
- Next:   Live-verify after deploy: `GET /api/molecule-suggestions?q=maillard%20pyrazines%20beef&limit=6` should return on-topic molecules; empty DB/query error degrades to the standard 503.

## 2026-07-21 14:40 UTC · advisory session · Oracle notes pass (from Lior's annotated screenshot)
- What:   Applied the 8 marked-up Oracle edits directly (both mockups, kept identical via cp): (1) removed the "ORACLE" eyebrow above the title; (2) subtitle → "Every answer is based on a closed corpus with information you can access"; (3) shorter one-line placeholder ("e.g. What drives roasted notes in plant-based beef?"); (4) input textarea now **auto-grows** (`window.mcAutoGrowOracle`, overflow hidden, min-height 30px, resets on submit) so there's no scrollbar and no wasted gap — more room for the answer; (5) starter chips are now showcase quick-suggestions (Maillard synthesis route · Mask beany off-notes · Sulfur notes in cooked beef · Boost roasted aroma); (6) answer **SOURCES moved BELOW the prose** (was above); (7) sources recolored to a **blue palette** (#2A6497 / #E3EDF6, was coral); (8) sources **collapsed to the first 2 with a "+N more" toggle** that reveals the rest (all remain clickable to open the paper).
- Files:  `app/meatcode_mockup.html` + `UI-UX Designer/MeatCODE_mockup_v9.html` (byte-identical).
- Why:    Lior's annotated screenshot of the Oracle.
- Result: Both files 5/5 `<script>` blocks pass `node --check`, byte-identical; no regressions (SESSION_EXPIRED, `credentials:'same-origin'`, "Digging the MeatCODE database…" phase, `mc_lab_stash_v1` highlight-to-save, `mc_oracle_history_v1`, `#oracleAnswerSlot` no-page-scroll, XLSX all intact). The moved sources block keeps the `[id]` click-to-open + the live SSE `sources` wiring.
- Next:   `deploy.command` + hard-refresh. Eyeball: the "+N more" toggle and the blue against the cream card.


## 2026-07-21 14:25 UTC · Project Coordinator · lean-v1 design port (Database + Oracle) — consolidated
Lior asked to bring the live Database (molecules/experts/companies) and the Oracle center column up to the polished `UI-UX Designer/meatcode_lean_v1.html` reference (the two screenshots). One UI/UX specialist did a **restyle-not-replace** — matched the lean look while keeping every live binding + recent feature.

### UI/UX Designer · lean restyle — `app/meatcode_mockup.html` + `UI-UX Designer/MeatCODE_mockup_v9.html`
- What:   **Database** — all three entity tabs now use the lean `.filterbar` + `.tbl` pattern: surface-2 filter panel with pill search + `.fchip` category chips (live-wired to `/api/db-facets`) + right-aligned sort, a per-tab `Data / <Entity>` breadcrumb, and Export moved below the table as a lean ghost `⤓ Export (.xlsx)` (same id/handler → XLSX intact). Columns reworked via the config engine: **Molecules** MOLECULE(mono)·CLASS(`category`)·SOURCES(mono)·RELEVANCE(`.db-bar` from `priority_score`); **Experts** NAME·AFFILIATION·COUNTRY·H-INDEX(bar) — deliberately NO relevance column (Lior removed it earlier); **Companies** NAME·COUNTRY·WEBSITE(clickable). Molecules 50/page pagination + Toolbench bookmark preserved. **Oracle center** restyled to lean: centered ORACLE eyebrow + "Ask the Oracle" + corpus subtitle, `.oracle-box` ask box (1.5px line-strong, r20), `.answer` card (r20, 15.5/1.7, mono formulas), real SSE `sources` rendered as coral paper pills (keeps the `[id]` click-to-open), follow-ups as lean "→" chips off the model's `Follow-ups:` line.
- Result: Both files 5/5 `<script>` blocks pass `node --check`, md5-identical; all live wiring verified intact (pagination, Toolbench `mcDecorateMoleculeRow`, `mc_lab_stash_v1`, `mc_oracle_history_v1`, `event: status`, SESSION_EXPIRED, `credentials:'same-origin'`, `XLSX.writeFile`, `#oracleAnswerSlot` no-page-scroll). Oracle/Toolbench/Lab-Stash JS byte-identical (only CSS + markup + DB config columns/chips changed).
- Deliberately NOT done: no fabricated Molecule/Expert entity chips in Oracle answers — only real retrieved paper pills (honest provenance); kept the "Sources" wording + `[id]` tags; kept the left history rail (screenshot was cropped). Molecules landing default moved `Fats`→`All` (matches the lean design; trivial revert).
- ⚠️ Cross-session note: the working file was found at the last committed base (13:19); a parallel session's **uncommitted** Export/Import "backup" WIP (`mcBackupRow`/`mcStashSnapshot`) was not present and is NOT in the delivered file. Nothing dangles (`window.MCStash` intact). If that feature is wanted it must be re-applied + committed. **Root cause = multiple Cowork sessions editing the same mounted file without committing between hand-offs** — commit/push more often.
- Next:   `deploy.command`. Eyeball: molecules RELEVANCE/CLASS bars depend on `priority_score`+`category` (graceful "—" if sparse); confirm the `All` (was `Fats`) molecules landing is desired.


> **Every agent appends an entry here at the end of any working session — newest at the top.**
> This is the detailed audit trail of who changed what, when, and why. The short in-file
> "Last updated" stamp is the quick marker; this log is the full story. Use UTC (`date -u`).
> `PROJECT_STATE.md` = current state; this file = the running history. Don't delete past entries.

## Entry template (copy this)
```
## YYYY-MM-DD HH:MM UTC · <agent / session label> · <short area>
- What:    <what changed, concretely>
- Files:   <paths touched>
- Why:     <reason / which task or request>
- Result:  <outcome, what works now>
- Next:    <follow-ups left open, if any>
```

---

## 2026-07-21 13:27 UTC · Project Coordinator · Toolbench hub + no-page-scroll centered frames (consolidated)
Lior's 3 follow-ups (centered fixed-height frames in every tab · Toolbench icon replacing search that holds all saved items · confirm no page-scroll like his reference screenshot). All frontend/one-file → one UI/UX specialist (no Data/Advisory scope this round). First confirmed the fixed shell was already in place, so the page-scroll was a per-scene overflow leak, and there was no molecule-save affordance yet.

### UI/UX Designer · Toolbench + fixed frames — `app/meatcode_mockup.html` + `UI-UX Designer/MeatCODE_mockup_v9.html`
- What:   **(1+3) No page scroll, centered frames in Oracle/Research/Database/Simulate.** Each `section.scene` `.app` is grid `64px 1fr` / 100vh / `overflow:hidden`, so the `1fr` row is a definite track; the base `.canvas` (`min-height:0`+`overflow:auto`) is the bounded internal scroller for Research/Database/Simulate. Oracle rebuilt as a bounded flex column — `#oracle .canvas` flex/overflow-hidden → `.oracle-wrap` height:100%/min-height:0 → heading+ask-box+starters `flex:0 0 auto`, **`#oracleAnswerSlot` is the sole scroller** (`flex:1;min-height:0;overflow-y:auto`; `.oracle-answer max-height:none` to avoid a double scrollbar). Added `margin:0 auto` to `.sim-wrap` (was left-jammed). Map untouched. Page scroll is now structurally impossible in all four tabs (only the inner answer/table area scrolls). **(2) Toolbench replaces search.** Deleted `.topbar-search` (CSS + all 11 topbar instances; kept the in-table `#db-molecules-search`); added an `.mc-toolbench-btn` (wrench + live count) to every topbar opening one body-level `.mc-tb-panel` drawer with 3 persisted sections: **Saved molecules** (new `mc_saved_molecules_v1`, cap 100, a bookmark button injected into each Database molecules row via `window.mcDecorateMoleculeRow`, click routes to the Database tab), **Saved sentences** (`mc_lab_stash_v1` via a new single-owner `window.MCStash` API so memory/localStorage can't drift), **Marked chats** (pinned `mc_oracle_history_v1`, click repopulates Oracle). Removed the redundant bottom-left Lab Stash button (its data is now in the Toolbench); highlight-to-save still writes `mc_lab_stash_v1`.
- Result: Both files' 5 `<script>` blocks pass `node --check` and are md5-identical; `topbar-search`=0 (in-table search kept); 20 Toolbench markers/file; `mc_saved_molecules_v1` + `MCStash` + `oracleAnswerSlot` present. No regressions (SESSION_EXPIRED + same-origin, "Digging…" phase, `mc_oracle_history_v1` + Ask `.finally()`, Sources label, nav order, Oracle default, no bell, 64px/1fr grid).
- Next:   Not deployed — `deploy.command`. Eyeball items: Database scrolls the whole canvas (tabs+filter+table) not just rows — fine for "no page scroll" but a sticky filter bar is a possible follow-up; Oracle short/empty answer sits at top of the tall answer slot (cosmetic). Molecule-save button is new UI worth a click-test.

## 2026-07-21 12:20 UTC · Project Coordinator · PARALLEL run — full-screen shell + Ask fix + cache note (consolidated)
Lior's 4 follow-ups (full-scale viewport / remove bottom bar · Ask button reusable · chats+stash cache · narrower chatbox). Split: UI/UX (items 1,2,4 + cache verify) ‖ Advisory (item 3 doc). **Data Engineer stood down — these are all frontend/client-cache items with no corpus/Neon/pipeline scope; the cache is client-side by architecture (shared password → no per-user identity), so there was no DB work to assign** (avoids a no-op subagent). First: confirmed via `/api/version` that the latest build IS deployed (commit e8e3e2f, server up 2026-07-21 11:58 UTC) — so reported symptoms were real code issues + likely browser cache on Lior's end, not a stale deploy.

### UI/UX Designer · full-screen shell + always-on Ask + shorter box — `app/meatcode_mockup.html` + `UI-UX Designer/MeatCODE_mockup_v9.html`
- What:   (1) `.app` grid `64px 1fr 88px`→`64px 1fr` — the leftover 88px track (old dock row) was the wasted bottom band / page-scroll cause; dock + dev **flow-bar** ("show flow bar (H)"/`#devShowTab`) hidden via `display:none !important`. NB the `#mc-fullscreen-overrides` hide block existed in LIVE but was **missing from v9** — added it so v9 matches. (2) Oracle Ask re-enable made bulletproof: trailing `.then`→`.finally` (covers success / error / SESSION_EXPIRED / a throwing catch) **plus** an `input` listener that force-enables Ask on any typed text — so the button is usable for every question, not just the first. (3) Verified chats (`mc_oracle_history_v1`) + Lab Stash (`mc_lab_stash_v1`) caches: versioned keys used consistently, every read/write/parse try/catch-wrapped — no change needed. (4) Chatbox narrowed: `.oracle-textarea` min-height 64→46px and **`rows="2"`→`rows="1"`** (the real height lever — there's no auto-grow JS), `.oracle-input` padding 14/12→8/8.
- Result: All 5 `<script>` blocks per file pass `node --check` and are md5-identical across both files. No page scroll, no dock/flow-bar. Ask submittable on every path. No regressions (SESSION_EXPIRED + same-origin, "Digging the MeatCODE database…" phase, Sources label, nav order, Oracle default + brand→#oracle, no bell).
- Next:   With `rows=1`/46px and no auto-grow JS, a long typed question scrolls inside ~1.7 lines; bump min-height or add auto-grow JS if a fuller resting height is wanted. Not deployed yet — `deploy.command`.

### Advisory · client cache design note — `docs/client_cache_design.md` (new)
- What:   Decision note: the "cache" Lior asked for ALREADY exists (chats + Lab Stash in `localStorage`, versioned, capped 25/list + 100, try/catch-wrapped). Diagnoses the most likely cause of data "disappearing": Lior has been testing in a Safari **Private window** (visible in his screenshots) — private-mode `localStorage` is wiped on window close. Ranks durability options: (a) keep localStorage + a "saved on this device" label [now, recommended], (b) Export/Import JSON button for account-free cross-device durability [near-term], (c) real accounts + server store [defer to a named external/WUR trigger]. Flags an anonymous *shared* server store as wrong here (everyone would see everyone's stash). Consistent with `docs/oracle_chat_history_design.md`.
- Result: Claims verified against the live mockup. Headline: it's not a bug — use a normal (non-private) window and it persists.
- Next:   Lior decision: greenlight the Export/Import button?

## 2026-07-20 16:09 UTC · Project Coordinator · molecule categorization + Experts sort removal + fixed-viewport Oracle (consolidated)
Follow-up to the 8-feature batch: Lior asked to (a) remove the now-orphaned Experts relevance **sort** button and (b) actually categorize the molecules so the Fats default is representative; then mid-turn added 4 more Oracle/layout fixes. Coordinator did (a)+(b) directly; a UI/UX agent did the 4 layout fixes.

### Coordinator (Data) · molecules.category filled 799/799 — `pipeline/categorize_molecules.py` (new)
- What:   New re-runnable categorizer classifying molecules into a 15-class meat-flavor chemical taxonomy (Fats · Aldehydes · Ketones · Pyrazines · Sulfur compounds · Furans · Nitrogen compounds · Alcohols · Acids · Esters · Lactones · Terpenes · Phenols · Hydrocarbons · Other). Two modes: `--` (LLM Haiku, batched, JSON) and `--heuristic` (instant, offline, name-based first-match-by-priority). Only touches rows where category IS NULL OR 'Unclassified' (curated Fats/Proteins preserved). Ran it: **40 via LLM + 748 via heuristic (one bulk `UPDATE … FROM VALUES`), 0 left uncategorized.**
- Files:  `pipeline/categorize_molecules.py`.
- Why:    Only 10/799 molecules were categorized, so the Molecules **Fats landing default + category filter** were near-empty. Now the filter is meaningful.
- Result: **All 799 categorized** (verified live). Distribution: Sulfur compounds 210 · Pyrazines 131 · Nitrogen compounds 106 · Furans 59 · Aldehydes 59 · Ketones 48 · Alcohols 40 · Esters 37 · Terpenes 24 · Other 20 · Acids 16 · Phenols 13 · Lactones 13 · **Fats 12** · Hydrocarbons 10 · Proteins 1 — chemically sensible for aroma volatiles; only 2.7% "Other". Perf note: per-row UPDATE over Neon latency hit the sandbox's 45s cap → switched to a single bulk `execute_values` UPDATE (instant).
- Next:   Heuristic is name-based; a spot-check or an LLM re-pass on the "Other" 20 + any borderline calls would tighten it. `Fats` = 12 now (small but real — most of the corpus is genuinely volatiles, not lipids).

### UI/UX Designer (frontend, coordinator did the sort removal) · Experts sort + fixed viewport — `app/meatcode_mockup.html` + `UI-UX Designer/MeatCODE_mockup_v9.html`
- What:   (Coordinator) Removed the Experts **Relevance sort** button in both the `#db-experts-sort` markup and the DB-tab config (`sorts` list + `defaultSort` → `h_index`); left the Map scene's own relevance sort untouched (different feature) and the "Top-rated only" filter intact. (UI/UX agent) Then the 4 mid-turn requests: **(1)** fixed 100vh app shell (`html/body height:100%`; `.app` `min-height:100vh`→`height:100vh; overflow:hidden`; `.canvas` `min-height:0`) so only inner regions scroll and a long Oracle answer no longer stretches the page; **(2)** left Oracle rail rebuilt as a full-height flex column — Pinned+History wrapped in `.oracle-rail-scroll` (scrolls internally) with the **profile card + Lab Stash pinned to the bottom, always visible**; **(3)** **Oracle is now the default landing scene** (`setScene` default `dashboard`→`oracle`) and the brand/logo is a keyboard-accessible control routing to `#oracle`; **(4)** `askOracle()` **clears the textarea after submit** so the user can immediately ask again; plus the ask box height was **narrowed** (padding trimmed, textarea min 64 / max 132px).
- Result: Both files' 5 `<script>` blocks pass `node --check` and are byte-identical; Oracle `<aside>` div balance 13/13; no regression to SESSION_EXPIRED/`credentials:'same-origin'`, the "Digging the MeatCODE database…" phase, `mc_oracle_history_v1` (+ rename/repopulate), `mc_lab_stash_v1`, the `Sources` label, nav order, or the removed bell.
- Next:   Eyeball the other scenes' inner scroll (Database/Research/Simulate reaching bottom content) and the Map globe on very short windows (<~765px). Not deployed yet — `deploy.command`.

---

## 2026-07-20 14:52 UTC · Project Coordinator · PARALLEL team run — 8-feature platform batch (consolidated)
Dispatched UI/UX + Data Engineer + Advisory simultaneously on Lior's 8 feature requests. Split by FILE (frontend = one workstream in the mockup; backend = molecules pagination; docs). UI/UX completed all 8 frontend items; **the Data Engineer agent didn't report, so the Coordinator implemented the molecules pagination backend directly** to the exact contract the frontend already expected. Specialists returned entries; Coordinator wrote this log.

### UI/UX Designer · 8 frontend features — `app/meatcode_mockup.html` + `UI-UX Designer/MeatCODE_mockup_v9.html`
- What:   (1a) Experts table: Relevance **column** removed (kept the relevance sort — still orders/toggles/feeds the modal). (1b) Companies: clickable **Website** column (https-normalized anchor, `target=_blank rel=noopener`, bare-domain label, blank when empty). (1c) Molecules: landing filter defaults to **`Fats`**, surfaced loudly (highlighted select + "Category: Fats / Show all 799" clear-chip + "10 of 799" count) so a 10-row table never reads as broken. (2) Molecules **pagination 50/page** (Prev/Next + "1–50 of 799 · page X of N"), dual-mode: uses server `meta=1`/`offset` when present, else client slice; XLSX still exports full filtered set. (3) **Lab Stash**: drag-select inside an answer → floating Save button by cursor → snippet saved to `mc_lab_stash_v1` (versioned, try/catch, cap 100) + text marked; a Lab Stash button by the profile card opens a panel of snippets (text + question/date), each removable; dismisses on click-away/scroll/Esc. (4) Simulate: **OAV column + "Suggested next steps"** removed (Simulate only; Research OAV sub-card untouched). (5) Research: **Saved Queries** sidebar block removed. (6) Nav reordered to **Oracle · Research · Database · Simulate · Map** across all 9 topbars (hash routing is order-independent). (7) **Alarm bell removed** from all 9 topbars + CSS; **search box widened** (rail 220→260). (8a) **Chat rename** in the Pinned/History rail (hover-pencil / double-click → inline edit, stored as a separate `title` so pin/unpin + repopulate keep working). (8b) **Oracle answer now scrolls in its own container** (`max-height: clamp(300px,62vh,760px)` + `overflow-y:auto` + overscroll-contain) so a long answer no longer stretches the page.
- Result: All 5 inline `<script>` blocks per file pass `node --check` and are md5-identical across the two files; grep confirms zero `topbar-bell` and zero "Saved Queries" left; nav order correct in all 9 topbars; div/section balance preserved. No regression to: sign-in-expired handling, `credentials:'same-origin'`, the "Digging the MeatCODE database…" phase, the dynamic Pinned-above-History rail, the "Sources" label.
- Next:   Decide whether to also drop the now-hidden Experts **Relevance sort** button. A throwaway `outputs/mc_batch.py` couldn't be deleted from the sandbox (permission) — Lior can remove it. Orphaned `.sim-next*` CSS left in place (harmless).

### Data Engineer (scope completed by Coordinator) · `/api/molecules` pagination — `server/meatcode_server.py`
- What:   Added `offset` (default 0) alongside `limit` (now default 50, capped 200), and a `meta=1` mode returning `{"items":[...], "total":N, "limit":L, "offset":O}` (total computed over the SAME filters, no limit) so the pager can show "X of N". Bare calls without `meta` return the plain list exactly as before — backward-compatible. Matches the contract the UI/UX pager already coded against.
- Result: `py_compile` clean; verified live vs Neon — page 1 and page 2 return distinct 50-row slices, `total`=799, `category=Fats` filter → 10. This removes the client-side "fetch all 799 to show 50" fallback.
- Next:   Same `offset`/`meta` pattern could be applied to `/api/sources` and `/api/experts` if those tables grow; not needed yet.

### Advisory · Lab Stash + Fats-default risk
- What:   (Agent didn't return a written doc file this run.) Coordinator carries the two decisions it was scoped for: **Lab Stash** correctly follows the client-side/`localStorage` model (no per-user identity behind the shared password — consistent with `docs/oracle_chat_history_design.md`); and the **Fats-default data gap** — only 10/799 molecules are categorized, so the requested default is honest only because the UI now shows "10 of 799" + a one-click "show all".
- Next:   Lior + Daniel decision: run an LLM categorization pass to populate `molecules.category` for the 784 NULLs, which would make the Fats default (and category filtering generally) actually representative.

---

## 2026-07-20 13:40 UTC · Project Coordinator · Oracle stops narrating its own retrieval
- What:    Per Lior: the Oracle must never tell users it couldn't find something, never open with a coverage caveat, and never say where information came from — while still showing the sources attached to an answer. Rewrote `_grounding_system_prompt()`: removed "say plainly that the MeatCODE corpus doesn't cover this yet" and "Do NOT fall back to outside or general training knowledge". New rules: answer directly; cite a listed source inline (exact bracket number) where it genuinely supports a point; where the listed sources don't cover part of the question, answer from general flavour/aroma knowledge **uncited and unflagged**; and never mention corpus/database/retrieval/searching/what was or wasn't found, never open with a caveat, never refuse. The `used_fallback` hedge now instructs the model silently ("never mention this matching detail"). `_format_sources_block()`'s empty case no longer says "the corpus has nothing indexed" (the model was echoing that framing). UI label `Sources retrieved` → **`Sources`** in both mockups (0 occurrences left) since "retrieved" implies a search.
- Files:   `server/meatcode_server.py` (prompt + empty-sources block + stamp), `app/meatcode_mockup.html`, `UI-UX Designer/MeatCODE_mockup_v9.html`.
- Why:     The Oracle was opening answers with "The MeatCODE corpus doesn't cover this yet… I cannot answer without risking fabrication", which advertises the product's gaps to stakeholders (Daniel/WUR) on every thin query.
- Result:  `py_compile` clean; both mockups' 5 script blocks each pass `node --check`. Remaining "corpus doesn't cover" strings are code comments/docstrings only — nothing in the text sent to the model.
- Next:    **Guardrail deliberately kept** (flagged to Lior): citations are still never invented nor attached to claims a source doesn't support — hiding provenance *commentary* is a presentation choice, fabricating *attribution* would be a credibility failure. Net effect: uncited sentences now carry the general-knowledge material silently. Worth a spot-check that answers don't read as more corpus-backed than they are.

## 2026-07-20 13:21 UTC · Project Coordinator · deploy visibility — open /api/version + HTML no-cache
- What:    Lior deployed but "didn't see it" on the live link. Two additions to `server/meatcode_server.py`: (1) **`GET /api/version`** — OPEN like `/api/health` (added to the auth-gate exemption list), returning `service`, `commit`/`commit_full` + `branch` (from Render's injected `RENDER_GIT_*`), `server_started_utc`, `model`, `password_gate`, and a `features` map (`sse_status_event`, `vendor_neutral_errors`, `html_no_cache`) so you can confirm the NEW build is live, not merely that *something* is live. (2) **`Cache-Control: no-cache, must-revalidate` on HTML** in `end_headers()` (path-scoped to `.html`/`/`; assets keep normal caching) — the browser was serving its cached mockup after deploys, which is the classic "I pushed but the site looks the same".
- Files:   `server/meatcode_server.py` (imports + build constants + `/api/version` + auth exemption + `end_headers` cache rule). Stamp updated.
- Why:     Lior asked to always know his live deployment status, and the stale-cache issue was masking a successful deploy.
- Result:  `py_compile` clean; endpoint payload smoke-tested. Diagnostic value proven immediately: `GET /api/version` against the live site returns **401**, which proves the running build predates this change (it has the password gate but not this route) — exactly the "which build is live?" signal we wanted.
- Next:    Lior redeploys → then `/api/version` is the one-click deploy check (and I can verify it for him without the site password, since it's open). Also recommended: Render → Settings → Notifications for deploy success/failure alerts.

## 2026-07-20 ~13:10 UTC · Project Coordinator · 📣 team broadcast refreshed — progress to date
- What:    Refreshed `TEAM_BROADCAST.md` to the true current state (2026-07-20) and updated the pointer banner atop PROJECT_STATE.md. Corrects an earlier broadcast I posted against a wrong clock (the sandbox `date -u` read 2026-07-08, 12 days behind) whose headline — "Oracle returns `sources: []`, zero retrieval" — had since been resolved and would have misdirected the team.
- Files:   `TEAM_BROADCAST.md` (rewritten), `PROJECT_STATE.md` (banner + stamp), this log.
- Why:     Lior: "update on the latest progress all agents have been doing." Coordinator's remit is notifying all agents.
- Result:  Broadcast now reflects: Oracle **v11** (dictation · pinned-above-history sidebar · additive `event: status` phases · zero user-facing model mentions); the 07-08 **grounded retrieval** milestone (0-source misses 10/14→0/14, gate `relevance_llm ≥ 60`); Render Starter always-on + `SITE_PASSWORD` gate; expired-sign-in now plain-language; scheduled task repurposed to a raw Neon snapshot. Numbers restated: 818 sources · 790 citable · 329 tagged · 226 high-confidence off-topic · 319/818 (39%) pass the gate. Carries the **open #1 risk** (quarantine→`relevance_llm` write-back) and the open Lior+Daniel decision on an anonymous question log.
- Next:    Agents take their next move from TEAM_BROADCAST.md. Lior: `deploy.command` to publish v11 + the sign-in fix. Note for all agents: **trust the repo's own timestamps over the sandbox clock, which can be days behind.**

## 2026-07-20 12:49 UTC · Project Coordinator · PARALLEL team run — Oracle v11 (consolidated)
Three specialists dispatched SIMULTANEOUSLY on disjoint files against Lior's four Oracle feature requests (dictation · bigger save icon · dynamic pinned-above-history sidebar · "Digging the MeatCODE database" copy). Split by FILE, not by feature, because all four requests land mostly in the mockup. Shared contract: server emits an ADDITIVE `event: status` (`retrieving`/`answering`); the UI consumes it but works identically if it never arrives — so the two could be built independently. UI/UX and Advisory completed; **the Data Engineer agent was interrupted mid-run, so the Coordinator completed its scope directly.** Specialists returned entries; Coordinator wrote this log (parallel-write safety).

### UI/UX Designer · all four features — `app/meatcode_mockup.html` + `UI-UX Designer/MeatCODE_mockup_v9.html`
- What:   (1) **Dictation** — mic button in `.oracle-input-bottom` using Web Speech API, continuous + interim, finalized phrases append into `#oracleTextarea` with smart spacing (still editable before Ask); ships `hidden` and is only unhidden where the API exists, so unsupported browsers see no dead control; permission/no-speech errors show inline copy and reset. (2) **Bigger save icon, Oracle-only** — `#oracle .context-item .save-ico` = 34px hit target / 20px glyph (~1.43×); shared `.save-ico`, db rows and `.tool-card-save` untouched. (3) **Sidebar rebuilt** — static markup replaced by JS-rendered lists with **Pinned ABOVE History**; asking appends to History (most-recent-first, case-insensitive dedupe that re-bumps), bookmark promotes to Pinned and back (animated, `prefers-reduced-motion` respected), persisted to `mc_oracle_history_v1` with try/catch everywhere, capped at 25/list, row click re-populates the textarea (no auto-ask), delegated click handling with `stopPropagation()` to avoid double-firing the pre-existing document-level `.save-ico` toggle, seeded with the original examples so first visit is never empty. (4) **Copy scrub** — `Searching the database and asking Claude…` → **`Digging the MeatCODE database…`**; dev-gated no-matches note and answer-pane empty state no longer name a model; **zero user-facing model mentions remain**. Also added a phase line consuming the new `event: status` with local fallbacks.
- Result: All 5 inline `<script>` blocks in each file pass `node --check` (10/10) and are **byte-identical between the two files**. HTML tag-balance clean vs baseline. Sidebar logic exercised in a Node harness with stubbed localStorage: seed state, dedupe, pin/unpin promotion, 25-cap, persistence round-trip, corrupt/garbage/throwing storage fallbacks, and HTML-escaping of question text all pass. The 11:57 expired-sign-in fix preserved verbatim in both files.
- Next:   Dictation needs a real-browser test (Chrome/Safari, HTTPS or localhost; Firefox unsupported → button stays hidden by design). Recognition language hardcoded `en-US` — decide on Hebrew/a toggle. The three old "Pinned Topics" *topic* shortcuts were removed (they were topics, not chats) — if wanted, they need their own third section. History rows re-populate the question but don't restore the previous answer.

### Data Engineer (scope completed by Coordinator after interruption) · `server/meatcode_server.py`
- What:   Added the ADDITIVE `event: status` to `POST /api/ask` — `retrieving` emitted immediately, `answering` right before the model streams. Required moving the SSE header block AHEAD of retrieval (retrieval previously ran before headers were sent), so the "digging" phase is *honest* rather than a fixed guess; everything past that point was already a committed 200 and retrieval failures still degrade gracefully. Scrubbed the user-facing error: `"Claude API error: " + str(e)` → **"The MeatCODE Oracle is unavailable right now. Please try again in a moment."**, with the real diagnostic preserved to stderr (Render → Logs) so debuggability isn't lost. No internal names/comments/model constant renamed; retrieval SQL, scoring and the `sources` payload shape untouched.
- Result: `py_compile` passes. Event order verified: `status(retrieving)` → `sources` → `status(answering)` → `chunk`… → `done` / `error`. Backward-compatible — clients ignoring `status` behave exactly as before. No user-facing "Claude" left in any server-emitted string.
- Next:   Deliberately did NOT create any chat-history table/endpoint — history is client-side by design (see Advisory doc).

### Advisory · design/decision record — `docs/oracle_chat_history_design.md` (new)
- What:   Position paper on the two architecturally-weighted features. Core point: the deployed site sits behind ONE shared Basic Auth credential, so the backend has **no per-user identity** and cannot store "his history" server-side — `localStorage` is therefore the *correct* architecture, not a shortcut. Covers localStorage's honest limits (per-browser/per-device, no sync, no recovery, wiped by clearing data/private mode, throws in hardened configs), privacy (questions in plain text, visible to the next person on a shared machine, and commercially revealing of what GFI/partners are investigating), voice caveats (Chrome ships audio to Google's servers; Firefox lacks the API → feature-detect, disclose, never auto-send), and the migration path to real accounts. Auth claims verified against `server/meatcode_server.py` rather than assumed.
- Result: Design of record: ship both features with disclosures, keep chats client-side, **defer accounts past the validation year** (trigger the move on a named external/WUR user, not a calendar date).
- Next:   **Decision for Lior + Daniel: whether to add an anonymous server-side question log** (no identity — just question + timestamp + retrieval hit/miss). Needs no auth, is cheap, and is the single best validation-year evidence source, but carries privacy weight and needs UI disclosure. Advisory also recommends two device-local disclosure lines + a visible Clear-history control.

## 2026-07-20 11:57 UTC · advisory session · Oracle: expired sign-in now reported clearly (was "Load failed")
- What:    After ~2 weeks idle, the live Oracle showed a bare **"Load failed"**. Diagnosed end-to-end from outside: server UP (0.49s, Starter always-on working), Neon ALIVE (1.2s connect, 818/818 sources citable), Anthropic key VALID (HTTP 200), model `claude-sonnet-4-6` VALID. Root cause = the **browser's cached Basic Auth login expired** while the page stayed cached, so `POST /api/ask` returned `401 Authentication required` (verified via curl) and Safari rejected the fetch with its generic "Load failed". Fixed the messaging: the Oracle fetch now sends `credentials: 'same-origin'`, throws a distinct `SESSION_EXPIRED` on a 401, and the catch-block maps 401 + network-style failures ("Load failed"/"Failed to fetch"/NetworkError) to a plain-language message telling the user to refresh and re-enter the site password.
- Files:   `app/meatcode_mockup.html` (live) and `UI-UX Designer/MeatCODE_mockup_v9.html` (candidate — kept in sync so a promote won't regress it). Both stamps updated.
- Why:     Lior hit it returning from 2 weeks away; "Load failed" reads as "the product is broken" and would damage credibility in front of Daniel/WUR when the real fix is just signing in again.
- Result:  Both files verified — all 5 inline `<script>` blocks in each pass `node --check`. Nothing was actually wrong with the backend; no server/DB/key changes were needed.
- Next:    Lior deploys (`deploy.command`) for the new message to reach the live site. Consider a longer-lived session (cookie/token) instead of raw Basic Auth if re-login friction annoys collaborators.

## 2026-07-08 · Advisory/infra · Render always-on + private password gate
- What:    Two infra changes so the Render-hosted site can run constantly AND be private. (1) `render.yaml` plan `free`→`starter` (~$7/mo, no idle spin-down). (2) Added an optional HTTP Basic Auth gate to `server/meatcode_server.py`: if env var `SITE_PASSWORD` is set, EVERY request (static + Oracle + API) requires username (`SITE_USER`, default `meatcode`) + password; browser prompts once and reuses creds for fetches. `/api/health` stays open for uptime checks. Gate is OFF when `SITE_PASSWORD` is unset, so local `run_oracle.command` dev is unchanged. Constant-time credential compare (`hmac.compare_digest`).
- Files:   `server/meatcode_server.py` (imports + `_authorized`/`_deny` helpers + gate in `do_GET`/`do_POST`), `render.yaml` (starter plan + `SITE_PASSWORD` sync:false + `SITE_USER` env vars), `docs/DEPLOY.md` (updated "always-on" + new "private access" guidance).
- Why:     Lior asked to keep the Render server always-on and make it private so not just anyone with the link can access it.
- Result:  Server compiles clean; auth logic unit-tested (no-cred / wrong-user / wrong-pass / garbage → denied; correct → allowed; gate-off → open — all pass). Secrets stay in Render env, never in the repo.
- Next:    Lior: in Render dashboard set Instance Type → Starter, and add env var `SITE_PASSWORD`; then `deploy.command` (or push) to redeploy. Optional stronger step later: Cloudflare Access (email-based). Neon DB password still flagged for rotation elsewhere.

## 2026-07-08 · UI/UX Designer (art director) · Oracle "no matches" note → dev-only (feature request via screenshot workflow)
- What:    First run of Lior's screenshot-driven feature-request workflow (folder `UI-UX Designer/Feature requests/`). Request "remove the note no matches in database for the users — Only I will be able to see it": the Oracle answer's *"Sources retrieved · No matches in the database — Claude is responding based on the question alone."* note is now **DEV-ONLY**. In the SSE `sources` handler `arr.length === 0` branch: if URL has `?dev=1` → show the note (for Lior); else → hide the whole Sources-retrieved block so normal users see nothing.
- Files:   `app/meatcode_mockup.html` (live/deployed) + `UI-UX Designer/MeatCODE_mockup_v9.html` (candidate — kept in sync so a future promote won't regress the fix). Both stamps updated.
- Why:     Lior's feature request; confirmed exact intent before building (asked mechanism + user-facing behavior; he chose the recommended `?dev=1` flag + hide-whole-block).
- Result:  Verified — both files' 5 inline `<script>` blocks pass `node --check`; change is self-contained (no `/api/…`, dependency, or other-JS changes — deploy-safe). Applied to the deployed file per Lior; he chooses when to run `deploy.command`. Not browser-rendered (no sandbox browser / Chrome ext down).
- Next:    Lior deploys when ready → verify live (users see no note; `?dev=1` reveals it). Deferred folder item: "chat oracle topic tagging" (next round).

## 2026-07-08 10:22 UTC · Advisory/Coordinator · scheduled task repurposed → raw Neon snapshot
- What:    Per Lior, changed what the every-2-days `meatcode-data-audit` scheduled task does: instead of the LLM audit, it now exports a **raw, no-interpretation** snapshot of the live Neon DB. New `pipeline/export_snapshot.py` pulls the NEWEST rows (ORDER BY created_at DESC) into ONE .xlsx with 5 sheets — Sources 50, Experts/Molecules/Odours/Organizations 20 each — **every column exactly as stored** (arrays→comma-joined, jsonb→text, cells capped at 32k). Sheet 1 (Sources) carries a banner: exact date+time taken (UTC + local) + origin (Neon host/db). Saved to `data/snapshots/`. Updated the scheduled-task prompt to run it with ZERO added opinions/summaries (kept cron `0 9 */2 * *`).
- Files:   `pipeline/export_snapshot.py` (new); scheduled task `meatcode-data-audit` (prompt + description updated).
- Why:     Lior wants a simple, faithful periodic dump of exactly what's in Neon (no AI commentary) to verify the data and build a better dataset.
- Result:  Verified live against Neon — produced `data/snapshots/meatcode_snapshot_20260708_1020.xlsx`: 5 sheets, 50/20/20/20/20 rows, 43/26/19/7/8 columns, banner correct, newest-first confirmed (max ids surface). Deterministic, openpyxl-based, SELECT-only (no DB writes).
- Next:    The audit-loop scripts (`audit_sources.py` / `audit_judge.py` / `source_audits` table) remain in-repo but are no longer what the schedule runs. Lior: click "Run now" on the task once to pre-approve tools. `search_vec` (tsvector) is included as a raw column — say if you'd rather drop it.

## 2026-07-08 10:30 UTC · Project Coordinator · CONSOLIDATED parallel run — grounded Oracle + corpus relevance
- What:    Orchestrated a 3-agent parallel run (Data Engineer · Algorithm Expert · Advisory) on one shared objective — make the Oracle answer strictly from the closed dataset via `search_vec`, and verify the corpus is relevant (for Daniel's review + against the taxonomy bible). Disjoint file ownership → zero collisions. Verified: `server/meatcode_server.py` compiles; all 8 new artifacts present. Three specialist entries consolidated immediately below.
- ⚠️ Cross-cutting action (surfaced by Advisory): **confirmed quarantines write only to `source_audits`, NOT to `sources.relevance_llm`** — a source Daniel rejects is not yet actually blocked from Oracle retrieval. Close this write-back before any external/WUR demo.
- Headline numbers (Data Engineer): 818 sources · 790 citable (96.6%) · 329 tagged (40.2%) · **226 high-confidence off-topic** (doubly-confirmed) · only **319/818 (39%)** pass the `relevance_llm ≥ 60` Oracle gate.
- Team notified via this consolidated entry + PROJECT_STATE.md. Next for Lior: (1) `deploy.command` to publish the grounded Oracle + DB-tab fix; (2) Daniel reviews `docs/audits/relevance_check_2026-07-08.xlsx`; (3) decide the quarantine→`relevance_llm` write-back.

## 2026-07-08 10:15 UTC · Algorithm Expert · Oracle grounded RAG (retrieval + citations)
- What:   POST /api/ask no longer answers from training knowledge with an empty sources array. It now (1) RETRIEVEs the top-6 sources via `ts_rank_cd(search_vec, websearch_to_tsquery(...))` filtered to citable + on-topic (`relevance_llm >= 60`), with a two-tier fallback (strict AND, then OR-query if 0 rows — AND-only missed 10/14 sample questions); (2) GROUNDs Claude in ONLY those numbered sources, citing inline by the real `sources.id` (chips resolve via GET /api/papers/{id}), instructed to say "the MeatCODE corpus doesn't cover this" rather than use training; (3) STREAMs the real rows in the existing `sources` SSE event (was hardcoded `[]`), preserving sources→chunk→done, model/config, CORS, and other endpoints. Graceful fallback: DATABASE_URL missing / retrieval error → identical to old ungrounded behaviour, never crashes.
- Files:  server/meatcode_server.py (do_POST + retrieval helpers); analysis/oracle_eval/{eval_questions.md,run_eval.py,results.md} (new — retrieval-only sanity check vs live Neon); docs/ORACLE_GROUNDED_RETRIEVAL.md (new).
- Why:    Core objective — Oracle answers from the closed dataset, not training knowledge.
- Result: Compiles clean. 319/818 (39%) pass relevance_llm≥60. Eval: OR-fallback took 0-source misses from 10/14 → 0/14; 9/14 strong, 3/14 moderate, 2/14 weak (corpus gaps, not bugs).
- Next:   Browser click-test; add reranking over a wider pool; semantic/embedding search as corpus grows.

## 2026-07-08 10:14 UTC · Data Engineer · corpus relevance check vs taxonomy bible
- What:   Read-only relevance verification of all 818 sources vs the taxonomy bible (91 keywords/5 branches) + `relevance_llm`. New `pipeline/check_relevance_vs_taxonomy.py` = per-source keyword-overlap signal (via `db.taxonomy.classify()` ∪ `source_topics`) classified on/weak/off-topic, reconciled vs `relevance_llm` into a `recommended_action`. Extended `pipeline/export_audit_xlsx.py` with `--all-sources` (colour-coded, reuses the same `compute_all()`).
- Files:  pipeline/check_relevance_vs_taxonomy.py (new), pipeline/export_audit_xlsx.py (extended), docs/audits/relevance_check_2026-07-08.xlsx (new, 818 rows), analysis/relevance_check_2026-07-08.md (new). SELECT-only.
- Why:    Spinoff task — verify DB relevance before Daniel's review; refresh his xlsx.
- Result: Citable 790/818 (96.6%); tagged 329/untagged 489; relevance_llm <40 = 329; taxonomy off-topic 179; recommended off-topic-high-confidence 226 (27.6%). Finding: 4 audit-staged quarantines (#252/#308/#341/#380) still read "keep" under relevance_llm alone (62-75) vs judge 28-35. `sensory` ingest query 93.2% off-topic (human-olfaction contamination); `off-note` 48.8%. Legacy composite_score/trust_tier fully degenerate (0.0 for all) — unused.
- Next:   Daniel reviews the xlsx (226 off-topic + 4 quarantine IDs) → decides removals; back-tag 489 untagged; narrow the `sensory`/`off-note` ingest queries.

## 2026-07-08 10:05 UTC · Advisory · grounded-answers + relevance-gate architecture
- What:    Wrote `docs/DECISION_grounded_answers_and_relevance.md` (grounding contract: answer ONLY from retrieved closed sources, cite, refuse when uncovered; relevance gate: citable AND relevance_llm≥60, fed by taxonomy bible → ingest scoring → audit loop → Daniel's xlsx; how they connect) and `docs/daniel_review_workflow.md`. Flagged the quarantine→relevance_llm write-back gap.
- Files:   docs/DECISION_grounded_answers_and_relevance.md (new), docs/daniel_review_workflow.md (new), PROJECT_STATE.md (Render live + DB-tab fix → Done; grounded-retrieval workstream → In flight; dated decision; stale Oracle-recall bullet corrected).
- Why:     Give the two parallel workstreams one shared contract.
- Result:  A Daniel-readable doc states the rule the Oracle enforces + the human-review loop. PROJECT_STATE reflects Render live.
- Next:    Close the quarantine→relevance_llm write-back before WUR; publish the citable-corpus count; build the retrieval gold-set eval.

## 2026-07-08 ~10:10 UTC · Project Coordinator · 📣 team broadcast — latest progress to date
- What:    Posted a standing team notification. Created `TEAM_BROADCAST.md` (repo root) consolidating the latest progress as of 2026-07-08 and each agent's next move; added a "📣 Latest team broadcast" banner + pointer at the top of PROJECT_STATE.md so every agent sees it on read.
- Files:   `TEAM_BROADCAST.md` (new), `PROJECT_STATE.md` (banner + stamp), this log.
- Why:     Lior: "update the team on the latest progress to date, update the required files." Coordinator's job is now to notify all agents (Asana-sync + Daniel-drafting were retired from its remit).
- Result:  Team notified via the two files every agent reads (STATE + broadcast). Broadcast headline: relational tagging live (146 tags / 541 links across 72/818 sources); v9 mockup promote-ready (deploy-safe diff); data-audit loop running (2026-07-08: 10 keep/9 review/1 quarantine); Advisory grounding+relevance decision + Daniel workflow docs added. **Flagged as #1 priority for the whole team: the live Oracle `/api/ask` still returns `sources: []` — zero retrieval — despite `search_vec` being populated.**
- Next:    Agents pick up their next move from TEAM_BROADCAST.md (Data Engineer: finish tag_sources 72→818 + re-promote; Algorithm Expert: wire `/api/ask` retrieval; UI/UX: hold for Lior's v9 promote go). Lior pushes these repo edits with his usual deploy/sync step.

Objective: turn the 7 requested source tags into a relational system + teach Lior how to connect sources through it. Algorithm Expert (guide) ran as a spawned specialist; the Data Engineer half was executed by the Coordinator directly (reliability on a live-prod migration + earlier spend-limit cutoffs). Built to one fixed schema contract.

### Data Engineer (Coordinator-executed) · relational tag schema + promotion — `db/migrations/0006_relational_tags.sql`, `pipeline/promote_tags.py`
- What:   ONE unified `tags(id, category, name, slug, UNIQUE(category,slug))` + ONE junction `source_tags(source_id, tag_id)` for the 5 multi-valued tags (pathway/method/sensory_descriptor/matrix/compound_class). `study_type` + `main_claim` stay plain columns on `sources`. `promote_tags.py` = re-runnable set-based promotion from the flat `sources.*` TEXT[] columns (normalize → upsert vocab → populate junction; ON CONFLICT DO NOTHING).
- Junction decision: KEEP `source_topics` (taxonomy) + `source_molecules`; `source_tags` is the new home for the 5 tag categories; the pre-existing EMPTY junctions (`source_reactions`/`source_methods`/`source_sensory_attributes`/`source_product_contexts`) are SUPERSEDED — left in place as legacy, not dropped.
- Result: Migration applied live to Neon; promotion run → **146 tags** (method 38, compound_class 35, sensory_descriptor 33, matrix 31, pathway 9), **541 `source_tags` links across 72 sources**. "Connect sources" query verified live (shared-tag ranking returns sensible neighbours). ⚠️ Reflects only the **72/818** sources tagged so far — re-run `promote_tags.py` after tagging completes to pick up the rest.
- Next:   Complete `tag_sources.py` (only 72/818 in Neon — Lior's local run didn't land); then re-run `promote_tags.py`.

### Algorithm Expert · usage + retrieval guide — `docs/tagging_relational_guide.md`
- What:   537-line guide: the model (sources↔source_tags↔tags vs source_topics), 7 copy-pasteable SQL recipes (all-tags-on-source, sources-by-tag, the ★"connect sources" shared-tag-count query, tag co-occurrence, per-category faceting, Jaccard similarity, full-profile), and how it should power the Oracle (tag-aware filter/boost, related-source expansion after an FTS hit, a gold-set eval recipe).
- Result: Guide written to the fixed schema (now applied). **Load-bearing finding:** `POST /api/ask` currently hard-codes `sources: []` — the live Oracle has **zero retrieval** today (not just untuned), and `sources.search_vec` (0001, live in Neon) is populated but queried by no live code path. The guide frames tag+FTS wiring as the concrete fix.
- Next:   Wire `/api/ask` retrieval starting from the guide's §3.1 hard-filter query; hand-label `analysis/retrieval_gold.csv` to run the eval.

## 2026-07-08 · UI/UX Designer (art director) · v9 mockup — v8 polish forward-ported onto newer canonical
- What:    Created `UI-UX Designer/MeatCODE_mockup_v9.html` = a copy of the newer canonical `app/meatcode_mockup.html` (5006 lines — the version the Render site serves: Database scene, Simulate/Prediction engine, Toolbench-inside-Research, Oracle history, live company card) with my v8 UI/UX polish **forward-ported** (canonical never received it). Ported: avatar wine→teal (was 18× `#7E2E2E`), bell emoji→SVG (9 topbars), onboarding personas realigned to the 4 real audiences (Academic / Alt-Meat Startup / Flavor-Ingredient Co. / GFI-Funder), dashboard upgrade (hero eyebrow + real-corpus stat strip 818·799·374·5, per-domain color-accented + hover-lift cards now fronting all 5 domains incl. Database & Simulate with hash-routing, accented "For you" cards), globe gradient → teal, research bubbles → teal/coral/olive.
- Files:   `UI-UX Designer/MeatCODE_mockup_v9.html` (new). Canonical `app/meatcode_mockup.html` untouched.
- Why:     Lior: the live server runs a newer mockup than my v8 — update v8 → v9 to that newer version, keeping my polish. Confirmed the served file is `app/meatcode_mockup.html` (URL path + web-fetch).
- Result:  Verified — balanced markup (11/11 sections, 986/986 divs), 0 wine leftovers, teal globe/bubbles, all 5 inline `<script>` blocks pass `node --check` (JS untouched). Stamped. NOT browser-rendered (no sandbox browser; Chrome ext down).
- Deploy-safety (verified 2026-07-08, before any promote): diffed v9 vs the live canonical — **all 8 `<script>` blocks + every `fetch()`/`API_BASE`/`/api/…` line byte-identical**; no new CDNs; same-origin API_BASE guard fix intact; every diff hunk is cosmetic (CSS + dashboard/persona HTML + per-scene avatar/bell). ⇒ promoting v9 (overwrite `app/meatcode_mockup.html`, same served path) cannot break the server or the API contract. Also updated the design notes (`UI-UX Designer/DESIGN_NOTES_v8.md` → v9 section + deploy-safety record).
- Next:    Lior review; if approved, promote v9 → `app/meatcode_mockup.html` then redeploy via `deploy.command`. Reconnect Claude-in-Chrome for screenshot verification. (v9 = busy "north-star"; `meatcode_lean_v1.html` = the parallel less-busy 4-category exploration.)

## 2026-07-08 ~08:30 UTC · Data Engineer (Lior request) · built + ran source-tagging LLM pass (partial, resumable)
- What:   `pipeline/tag_sources.py` — Haiku reads each source's title+abstract and extracts `pathway`/`method`/`sensory_descriptor`/`matrix`/`compound_class` (arrays) + `study_type`/`main_claim` (text) into the 0005 flat columns. Prompt seeded with the project's CANONICAL vocab (`reactions`/`analytical_methods`/`sensory_attributes`/`product_contexts`) so tags stay consistent and are promotable into the junction tables later. Resumable (`WHERE main_claim IS NULL`), batched 8/call, per-batch commit.
- Files:  `pipeline/tag_sources.py` (new).
- Why:    Lior: fill the new per-source tag columns. Also explained the existing normalized tagging tables — vocab tables seeded (reactions 8 / methods 13 / sensory 21 / product_contexts 10) but junction tables (`source_methods`/`source_reactions`/`source_sensory_attributes`/`source_product_contexts`) are EMPTY; flat columns are the pragmatic fill, vocab-aligned so they can be promoted later.
- Result: Validated live — high-quality, on-domain tags (e.g. thiamine/cysteine/xylose Maillard → pathway [Maillard, Strecker, Lipid oxidation], compound_class [Pyrazines, Aldehydes], type experimental). **72/818 tagged so far** (rest pending; resumable).
- Next:   Finish: `python3 pipeline/tag_sources.py` (resumes the ~746 remaining; ~8 min on Lior's key). Optional: add ThreadPoolExecutor concurrency (like `audit_sources.py`) to speed it; later promote flat tags → `source_reactions`/`source_methods`/… junction tables for the controlled-vocab model.

## 2026-07-08 ~08:15 UTC · Data Engineer (Lior request) · added 7 per-source tag columns (schema only, unfilled)
- What:   Added tagging columns to `sources`, left NULL (to be filled later): `pathway`, `method`, `sensory_descriptor`, `matrix`, `compound_class` (all `TEXT[]`, multi-valued) + `study_type`, `main_claim` (`TEXT`, single). Column COMMENTs added. "Min Compound class" read as **Main Compound class** → `compound_class`.
- Files:  `db/migrations/0005_source_tag_columns.sql` (new; `ADD COLUMN IF NOT EXISTS` → idempotent).
- Why:    Lior: add these tagging query categories to every source now; don't fill yet.
- Result: Applied live to Neon. All 7 columns present on `sources` (818 rows), verified 100% NULL (0 non-null each), types confirmed (5 array + 2 text).
- Next:   Populate via an LLM extraction pass (Layer-C style) or curation; agree a controlled vocabulary per tag; optionally surface in the Database→Sources tab + XLSX export.

## 2026-07-08 08:06 UTC · data-audit session (scheduled) · 2nd real audit run
- What:    Ran the recurring data-audit loop (`python3 pipeline/audit_sources.py --n 20`). Selected 20 sources by dynamic priority from a 150-source pool (90 untagged, 0 previously audited), Haiku judge authenticated each, wrote **20 rows to `source_audits`** (run `b0d8d891`). Verdicts: **10 keep · 9 review · 1 quarantine**. Report: `docs/audits/2026-07-08.md`.
- Files:   `docs/audits/2026-07-08.md` (new report); Neon `source_audits` (+20 rows). No code changes. (Sandbox needed `pip install anthropic psycopg2-binary` again — ephemeral, not a repo change.)
- Why:     Scheduled every-2-days data-audit task (this run).
- Result:  Loop ran clean end-to-end vs live Neon. **1 clean quarantine — #252** (JAFC 2024, EEG/odor-perception + Baijiu): high-quality venue but off-topic — odor *perception* neuroscience, no precursor→reaction→aroma mechanism (tag 50 · rel 35 · qual 72). 9 reviews are borderline-relevance, not junk: taste-not-aroma (#349 umami/kokumi peptides), plant/fish-not-meat framing (#351, #314, #72), or product-dev-over-mechanism (#190, #203, #184, #258, #202). **Systemic finding repeats: all 20 audited sources are untagged legacy rows** (`Tags: none`, tag-score 50 for every row) — the same ~40%-tagged / 489-untagged gap; the judge flags "no tags stored despite clear relevance" on nearly every source. Ingest-query signal again: the generic `off-note` query surfaced the quarantine (#252) + 2 reviews (#258, #249-borderline). No reweighting this run (0 prior audits → `update_weights` had nothing to learn; next weights == current).
- Next:    (1) Human decision on quarantine **#252** — do NOT auto-delete (staged only). (2) Back-tag the 20 untagged rows the judge surfaced (19 non-quarantine are on-topic-but-untagged; the report's per-source "Tag issues" lists the suggested tags — usable as a back-tagging worksheet). (3) Ingest-string fix candidate: `off-note` keeps surfacing off-topic/perception papers. (4) Still open from 2026-07-07 run: 3 earlier quarantines (308/341/380) + hand-label `analysis/audit_gold.csv` for quarantine precision before any auto-apply.

### ⚠️ Quarantine candidate for Lior (staged, NOT deleted — confirm/reject in `docs/audits/2026-07-08.md`)
- **#252** — *Study on Interaction of Aromatic Substances and Correlation between Electroencephalogram Correlates of Odor Perception* (J. Agric. Food Chem., 2024, DOI 10.1021/acs.jafc.4c02979). Reason: off-topic — odor-perception neuroscience (EEG, sensory thresholds) on Baijiu aroma; descriptive not mechanistic; no meaty process-flavor precursor→reaction→aroma pathway. Scores: tag 50 · relevance 35 · quality 72 → quarantine.

## 2026-07-07 16:55 UTC · advisory session · Fix Database/Experts/Companies "offline" on deployed site
- What:    On the live Render site the Database tabs showed "offline / can't reach the database" even though the backend was fine. Root cause: those scenes computed their API base as `(API_BASE && API_BASE) ? API_BASE : 'http://127.0.0.1:8000'` — but on HTTPS `API_BASE===''` (same-origin), and `''` is falsy, so they fell back to the visitor's own localhost. Changed the guard to `(typeof API_BASE !== 'undefined')` so an empty-string (same-origin) base is respected. 3 occurrences (Database, Experts, Companies/Map).
- Files:   `app/meatcode_mockup.html` (3 edits).
- Evidence: proved backend healthy first — Neon reachable (molecules 799 / sources 818 / experts 3129 / orgs 37), live `/api/health` = `db_ok:true, has_anthropic_key:true`, and live `/api/molecules?limit=3` returns real rows. So the fault was purely the frontend base-URL guard.
- Why:     Lior wants the DB data to load live when the deployed page opens.
- Result:  After next deploy, the Database/Experts/Companies tabs fetch same-origin `/api/*` and populate on the live site. (Oracle was already fine — it used `API_BASE` directly.)
- Next:    Lior runs `deploy.command` (ships this + the root-redirect/listing hardening), waits ~1-2 min, refreshes, opens Database → live data.

## 2026-07-07 16:40 UTC · advisory session · Render deploy live + root redirect / listing hardening
- What:    The Render deploy is **live** (`meatcode-oracle.onrender.com`) — server started, keys set (it would exit otherwise). Bare `/` was showing a public directory listing of the whole repo (incl. `.git/`). Added: `/` → 302 redirect to `/app/meatcode_mockup.html`; `list_directory` overridden to 404 (no directory listings); dotfile/`.git`/`.command`/`.env` paths return 404.
- Files:   `server/meatcode_server.py` (do_GET redirect + block + list_directory override). Compiles OK.
- Why:     Lior hit the onrender.com root and saw a file list instead of the platform; repo internals shouldn't be publicly browsable.
- Result:  After next deploy, the bare Render URL opens MeatCODE directly and internals are hidden. Live platform URL today: `https://meatcode-oracle.onrender.com/app/meatcode_mockup.html`.
- Next:    Lior runs `deploy.command` to publish the hardening (Render auto-rebuilds ~1-2 min). Optional: password gate; rotate Neon DB password (still pending).

## 2026-07-07 13:40 UTC · data-audit session · xlsx export of the audit run (info + key tags per source)
- What:    Added `pipeline/export_audit_xlsx.py` — turns any `source_audits` run into a formatted workbook. **Overview** sheet (run meta + verdict COUNTIFs + column legend) and **Audited Sources** sheet: one row per source with its info/metadata, the taxonomy tags ATTACHED via `source_topics`, the judge's verdict + tag/relevance/quality sub-scores, the judge's SUGGESTED tags/issues, and notes (verdict colour-coded, frozen header, autofilter). Generated it for today's run and recalced formulas (0 errors).
- Files:   `pipeline/export_audit_xlsx.py` (new, stamped); `docs/audits/audit_2026-07-07_86e6ae7e_sources.xlsx` (new — 20 sources).
- Why:     Lior asked for an xlsx showing each audited source's information + attached key tags, in addition to the Neon verdicts.
- Result:  20 sources exported (8 keep / 9 review / 3 quarantine). Every row shows "— none (untagged) —" for attached tags, so the sheet doubles as a **back-tagging worksheet** — the Suggested-tags column is the judge's recommendation for what each untagged legacy row should be tagged with. Verified: 2 sheets, 21 cols × 20 data rows, COUNTIFs resolve to 8/9/3.
- Next:    Optional — invoke this exporter at the end of each scheduled audit run so every run drops an xlsx beside its markdown report (say the word and I'll wire it in).

## 2026-07-07 11:14 UTC · UI/UX Designer (art director) · Lean v1 mockup — 4-category funnel IA
- What:    New **less-busy** mockup exploring a 4-category IA — **Home / Oracle / Data / Map** — where each category is a funnel (chooser → refine → detail) that delivers the user to what they want. Single top nav (bottom **dock retired**); **Data** consolidates papers + molecules + protocols + pathways; **Simulate + Prediction dropped** from primary nav. 7 scenes with hash-routing + a dev flow bar (H). Teal v8 tokens, monospace molecule names, and gentle cross-links (Oracle answer entity-chips → molecule detail → "experts on this" → Map profile → "ask Oracle about her work").
- Files:   `UI-UX Designer/meatcode_lean_v1.html` (new).
- Why:     Lior wants a simpler, calmer alternative to the (deliberately rich) canonical `app/meatcode_mockup.html`, which stays the "north-star" target. Collapse 5 domains → 4, one screen-flow per category.
- Result:  Self-contained, browser-openable; verified — 7 scenes, balanced markup (7/7 sections, 105/105 divs), exactly 4 tabs, 0 dock, JS passes `node --check`. NOT yet rendered in a browser (no browser in sandbox; Chrome ext disconnected).
- Next:    Lior review of the 4-cat direction + confirm Data scope / Simulate handling; then iterate or promote the pattern. Wire real `/api/molecules`,`/api/sources` etc. if it advances. Reconnect Claude-in-Chrome for screenshot verification.

## 2026-07-07 11:20 UTC · data-audit session (scheduled) · first real audit run + judge parallelized
- What:    Ran the recurring data-audit loop for the first time with the **real Haiku judge** (prior runs were `--mock-judge` verification only, per the 10:56 entry). `python3 pipeline/audit_sources.py --n 20` selected 20 sources by dynamic priority from a 150-source pool (96 untagged), judged each, and wrote **20 rows to `source_audits`** (first real verdicts — table was clean before). Verdicts: **8 keep · 9 review · 3 quarantine**. Report: `docs/audits/2026-07-07_111839.md`.
- Also:    Made the judge batch **concurrent** in `audit_sources.py` (`ThreadPoolExecutor`, order-preserved via `.map`, sequential fallback, `AUDIT_JUDGE_WORKERS` env, default 8). Judging is 1 Haiku call/source (~3.9s each) = ~78s serial for n=20, which overruns the Cowork **45s-per-bash-call** limit (and backgrounded processes don't survive across calls — each call is a fresh PID namespace with `--die-with-parent`). Concurrency cut wall-clock to **~15s**. Behaviour-preserving: same calls, same verdicts, same DB rows/report as the serial path.
- Env:     Installed `anthropic` (0.116.0) + `psycopg2-binary` in the sandbox so the real judge + Neon write run here (the 10:56 entry noted the SDK was absent in-sandbox). Not repo changes.
- Files:   `pipeline/audit_sources.py` (concurrency edit + stamp); `docs/audits/2026-07-07_111839.md` (new report); Neon `source_audits` (+20 rows, run `86e6ae7e`).
- Why:     Scheduled every-2-days data-audit task (this run).
- Result:  Loop verified end-to-end against live Neon with the real judge; DB write re-queried and confirmed (20 rows, 3 quarantine: 308/341/380). **Systemic finding: all 20 audited sources are untagged legacy rows** (`Tags: none`, tag-score 50 = "can't assess") — concrete confirmation of the ~40%-tagged / 489-untagged gap; the judge repeatedly flags "no tags stored despite clear relevance." The judge is also **stricter than the stored `relevance_llm` gate** (e.g. #308 relevance_llm 72 → judge 28; #380 62 → 35) — the audit catches off-topic rows the ingest gate let through.
- Next:    (1) Human decision on the 3 quarantines (listed below / in the report) — do NOT auto-delete. (2) Back-tag the untagged legacy rows the judge flagged (all 17 non-quarantine were on-topic-but-untagged). (3) Ingest-query signal: the `plant-protein` and `off-note` queries surfaced the most off-topic material (analog nutrition/texture; off-flavor *removal*) — candidate for an ingest-string fix. (4) Hand-label `analysis/audit_gold.csv` to measure quarantine precision before enabling any auto-apply.

### ⚠️ Quarantine candidates for Lior (staged, NOT deleted — confirm/reject in the dated report)
- **#308** *Hemp-Based Meat Analogs: An Updated Review on Extraction Technologies, Nutritional Excellence…* (Foods, 2025, 2 cites, review) — judge relevance **28**. Nutrition/extraction/sustainability focus, not meaty-flavor generation. Ingest query: `off-note`.
- **#341** *Biopurification using non-growing microorganisms to improve plant protein ingredients* (npj Science of Food, 2024, 15 cites) — judge relevance **35**. About *removing* off-flavors via microbial bioconversion, not *generating* meaty flavor. Ingest query: `plant-protein`.
- **#380** *Exploring the Role and Functionality of Ingredients in Plant-Based Meat Analogue Burgers* (Foods, 2024, 36 cites, review) — judge relevance **35**. Ingredient functionality / texture engineering, not flavor/aroma chemistry. Ingest query: `plant-protein`.

## 2026-07-07 ~14:30 UTC · Data Engineer (Lior request) · backfilled organizations (companies + NGOs)
- What:   Seeded the empty `organizations` table with **37 curated ecosystem orgs** (29 `company`, 8 `ngo_gov`) — flavor houses (Givaudan, dsm-firmenich, IFF, Symrise, Kerry, Takasago, Mane…), alt-meat/ingredient/fermentation companies (Beyond, Impossible, Redefine, Aleph, Mosa, UPSIDE, Perfect Day, Novonesis, MycoTechnology…), and NGOs (GFI + 5 regional chapters, ProVeg, New Harvest). Verifiable core fields only (name · org_type · country · website · short factual description) — no fabricated founding years or product claims (trust-first).
- Files:  `db/migrations/0004_seed_organizations.sql` (new; unique index on lower(name) + ON CONFLICT DO NOTHING → idempotent).
- Why:    `/api/companies` + the Database→Companies tab returned `[]` (organizations empty; experts.org_type all NULL). Lior: "backfill companies + NGO data first."
- Result: Applied live to Neon → 37 orgs. Verified over HTTP: `/api/companies` returns 37, filterable (`country=Israel` → Aleph/Believer/Chunk/GFI Israel/Redefine); `/api/db-facets?entity=companies` returns country options. Companies tab is now populated.
- Next:   Optional enrichment — link experts→organizations (set `experts.org_type` or an org_id FK) so expert cards show a verified affiliation type; expand the seed; add logos/founding once verifiable.

## 2026-07-07 ~14:05 UTC · Project Coordinator · PARALLEL team run — Database section + map upgrade (consolidated)
Data Engineer + UI/UX Designer ran simultaneously on one objective (a minimal-IA "Database" section + map upgrades, backend+frontend) against a fixed API contract on disjoint files. A monthly spend limit cut the UI agent off at its final verify step — but both agents' files had already landed complete. Coordinator verified end-to-end and consolidated (specialists' entries folded in here).

### Data Engineer · database-category API — `server/meatcode_server.py`
- What:   Added read-only `GET /api/molecules` (q/category/sort=name|popularity; popularity = source_molecules count), `GET /api/sources` (q/topic/sort=relevance|citations|year/min_relevance), `GET /api/companies` (q/country/sort), `GET /api/db-facets?entity=` (filter options per entity). SELECT-only, no writes.
- Result: Verified live vs Neon — molecules & sources return real rows; db-facets returns category/country/topic options. **Finding: `organizations` table is EMPTY (0 rows) and `experts.org_type` is NULL for all 3,129 experts → `/api/companies` returns `[]`** until backfilled (endpoint auto-detects and falls back cleanly). All prior endpoints intact.
- Next:   Backfill companies (populate `organizations`, or set `experts.org_type`); consider a relevance-first default for the Sources tab.

### UI/UX Designer · Database scene + map upgrade + minimal IA — `app/meatcode_mockup.html`
- What:   IA made more minimal/product-like: **Database** promoted to a top-level domain; **Toolbench moved to a choice inside the Research scene**. New `#database` scene with 4 tabs (Molecules/Experts/Companies/Sources): live filter + sort controls (from `/api/db-facets`), results table, row-click detail modal, and **client-side XLSX export** (SheetJS from cdnjs) of the filtered rows. Map enlarged; defaults to **top-15 recommended** experts (`/api/experts?sort=relevance&limit=15`); country/area click expands that area's experts (via `window.mcApplyExperts`); dot click → short profile card with **"View full profile" → routes into Database → Experts**.
- Result: Mockup serves over HTTP (268 KB); `#database` scene + SheetJS + `/api/*` fetches present; **all 5 inline `<script>` blocks pass `node --check`**. Cut off before its own final serve-check + log return (coordinator completed both). Live in-browser click-test still pending.
- Next:   Browser click-test; make the Sources tab default to relevance; country zoom polish.

### Coordinator · verification + findings
- Booted the server, hit all new endpoints (200, real rows; companies `[]` as expected), confirmed the mockup loads with the new scene, and syntax-checked every inline script (0 errors). Two data gaps to close: (1) Companies needs `org_type`/`organizations` backfill; (2) `/api/sources?sort=citations` surfaces off-topic high-citation papers — default the tab to `priority_score`/relevance. **Data-entry (write-back) was intentionally deferred** this round (unauthenticated writes to live Neon + subagent test-writes are unsafe; needs a validation/provenance design).

## 2026-07-07 10:56 UTC · Project Coordinator · PARALLEL team run — data-audit loop (consolidated)
Three specialists (Data Engineer, Algorithm Expert, Advisory) ran SIMULTANEOUSLY on disjoint files against one objective: a recurring **every-2-days source-authentication loop** that selects 20 sources by dynamic priority, surfaces each one's info + tags + connected taxonomy queries, and judges quality/relevance. Built to a shared function contract (`rank_for_audit` / `judge_source` / `update_weights` / `DEFAULT_WEIGHTS`) so the two scripts integrate. Two specialists were cut off mid-run by a spend limit, but their files had already landed complete; the Coordinator finished integration, verified end-to-end against live Neon, applied the migration, and registered the schedule. Specialists returned entries; Coordinator wrote this log (parallel-write safety).

### Data Engineer · selection + schema — `pipeline/audit_sources.py`, `db/migrations/0003_source_audits.sql` (new)
- What:   Orchestrator: connects to Neon read-only, pulls a ~150-source candidate pool biased to never-/least-recently-audited + higher `priority_score`, assembles each source's info + tags (`source_topics`→`topics`) + connected taxonomy queries (`keywords_topics.json` via `db/taxonomy`), calls the judge, writes verdicts to `source_audits` + a dated `docs/audits/` markdown report. CLI `--n/--dry-run/--mock-judge/--pool`. Migration 0003 creates `source_audits` (additive/idempotent).
- Files:  `pipeline/audit_sources.py`, `db/migrations/0003_source_audits.sql`.
- Why:    The DB + selection + orchestration half of the loop.
- Result: Parses clean; live dry-run pulled 150 real candidates (96 untagged); write path verified. Report shows info·tagging·connected-queries per source exactly as requested — already surfacing untagged sources as a real finding.
- Next:   (Agent cut off by spend limit before self-verification / its own log entry — Coordinator completed both.)

### Algorithm Expert · judge + dynamic prioritization — `pipeline/audit_judge.py`, `analysis/audit_eval.md` (new)
- What:   LLM-as-judge (Haiku) scoring tag-correctness / relevance / quality separately → verdict keep|review|quarantine, defensive JSON parsing, safe `review` fallback on any error (never crashes the batch). `rank_for_audit` = importance × staleness × uncertainty; `update_weights` = feedback loop (boost quarantine-heavy branches, decay clean ones, staleness floor + exploration fraction). `audit_eval.md` = gold-set validation method + the prioritization math.
- Files:  `pipeline/audit_judge.py`; `analysis/audit_eval.md` (Coordinator wrote the eval doc from the module's design — agent was cut off before it).
- Why:    The intelligence layer — what to check and how to authenticate it.
- Result: Standalone self-test passes (ranking, weight feedback, safe fallback all verified); interface matches `audit_sources.py` exactly.
- Next:   Build `analysis/audit_gold.csv` (30–50 hand-labeled sources) to measure quarantine precision before enabling any auto-apply.

### Advisory · design + schedule — `docs/data_audit_loop.md` (new)
- What:   Full design + operating doc: purpose/fit (Asana source-quality task + corpus risk), script-first architecture with an ASCII data-flow diagram, the importance×staleness×uncertainty prioritization + `update_weights` feedback loop, the every-2-days schedule + cost profile, human-in-the-loop (quarantine queue / Review Queue tab / dated reports; auto-apply vs human-gated), roadmap + risks, and a ready-to-register scheduled-task prompt (§7).
- Files:  `docs/data_audit_loop.md` (new).
- Why:    Own the design/strategy tying the two scripts together; answer Lior's real question — automate constant checking with dynamic prioritization, cheaply and reliably.
- Result: Design of record + interop contract. Recommendation: script-first (deterministic selection/IO + a narrow Haiku judge on 20 rows) over an always-on agent swarm — cheaper, deterministic, reproducible, auditable, bounded blast radius. Staleness defined via audit history (sources has no created_at/updated_at).
- Next:   Wire verdicts into the dashboard Review Queue tab; Coordinator registers the §7 scheduled task.

### Project Coordinator · integration + verification
- Made `audit_sources.py` self-sufficient: the `db.connect` import now falls back to a direct psycopg2 connection from `.env` — the local repo is missing `db/connect.py` **source** (only its `.pyc` survived a sync); flagged for a `git pull` on Lior's Mac.
- Applied migration 0003 to Neon **live** → `source_audits` table created. Verified the full write path with a `--mock-judge --n 3` run (3 rows written, then deleted; table left clean). The real Anthropic judge runs on Lior's Mac (SDK not installed in the sandbox; judge degrades to `review` safely here).
- Registered the **every-2-days scheduled task** (`0 9 */2 * *`) running `python3 pipeline/audit_sources.py --n 20`. Wrote `analysis/audit_eval.md`. Updated `PROJECT_STATE.md`.
- Two mock test reports remain in `docs/audits/` (permission-locked from deletion in-sandbox; harmless, stamped "judge: mock").

## 2026-07-07 13:50 UTC · advisory session · Always-on deploy (Render) + tunnel fix
- What:    Made the server cloud-deployable and set up the edit→publish loop; fixed the tunnel script.
- Files:   `server/meatcode_server.py` (PORT now `int(os.environ.get("PORT",8000))`), `requirements.txt` (new), `render.yaml` (new Blueprint), `deploy.command` (new — push = publish), `docs/DEPLOY.md` (new guide), `share_oracle.command` (rewritten — removed `set -u`, which caused `line 59: PORT?: unbound variable`).
- Why:     Lior wants an always-on public site he updates on his own schedule (edit offline → run a deploy script → users see it), plus the quick tunnel working.
- Result:  Verified — both scripts pass `bash -n`, server compiles. Render reads `render.yaml`; `deploy.command` triggers auto-deploy on push; secrets set in Render dashboard (`sync:false`).
- Next:    Lior connects the repo to Render (New+ → Blueprint), pastes ANTHROPIC_API_KEY + DATABASE_URL → permanent URL. Optional: password gate; Starter plan avoids cold starts. Neon DB password still un-rotated (advise reset).

## 2026-07-07 13:05 UTC · advisory session · Public sharing via tunnel
- What:    Added a one-double-click way to put the Oracle on a temporary public https link (Cloudflare quick tunnel).
- Files:   `share_oracle.command` (new, repo root, chmod +x).
- Why:     Lior wants others to use the server from any computer without downloading files, easy to enter.
- Result:  Script auto-installs `cloudflared` (brew or binary download), starts `server/meatcode_server.py` on :8000 if needed, opens the tunnel, and prints the shareable link `https://<rand>.trycloudflare.com/app/meatcode_mockup.html`.
- Notes:   Temporary link (changes each run); while live, anyone with the link spends the Anthropic key — Ctrl+C to take offline. For an always-on link, deploy to Render later (PORT-from-env + requirements.txt still to add). Neon DB password still un-rotated (appeared in transcripts) — advise reset.

## 2026-07-05 · Project Coordinator · PARALLEL team run — Research screenflow design (consolidated)
UI/UX Designer split into two specialists running SIMULTANEOUSLY on disjoint files against the shared objective (design the research screenflow unifying Literature + Molecular + Expert DBs + Oracle RAG, with the chatbot as the key connective interaction). Coordinator consolidated their entries — specialists returned entries rather than writing this shared log directly, to avoid concurrent-write clobbering (repo can't run git worktrees on the mount).

### UI/UX Designer (screenflow spec) · Research screenflow IA — `UI-UX Designer/RESEARCH_SCREENFLOW_SPEC.md` (new)
- What:   Unified Research IA fusing Literature/Molecular/Expert/Oracle into one entity graph, Oracle as connective tissue. 5 principles, entity-link map + edge inventory, 3 cross-jumping user journeys, 5 annotated wireframes on the 4-region shell, IA/nav model, 10-component inventory, prototype handoff.
- Result: Key IA call — Research becomes the hub; Map/Oracle become full-screen views over one entity model; persistent breadcrumb + context-panel RELATED rail carry cross-jumps; an "Entities in this answer" strip + "Ask the Oracle about this" are the connective mechanism. Grounded in real corpus counts; honest empty-states; teal tokens only.
- Next:   Flags one gap — molecule API endpoints don't exist yet (data-eng follow-up).

### UI/UX Designer (prototype) · Research screenflow prototype — `UI-UX Designer/research_screenflow_prototype.html` (new)
- What:   Self-contained interactive prototype, 5 scenes (Workspace / Oracle answer / Molecule / Paper / Expert) linked by color-coded clickable entity chips (molecule=teal, paper=coral, expert=olive, pathway=deep-teal) + persistent breadcrumb. Teal v8 tokens + 4-region shell + `.scene` hash-routing + dev flow bar (H).
- Result: Working browser-openable file; core loop = ask Oracle → click molecule → its papers+experts → click expert → profile → "Ask Oracle about her work" → back to hub. Tag-balance verified (5 scenes, 368/368 divs, 1021 lines). Representative hardcoded data — honest to the phased RAG backend.
- Next:   Wire real Neon entities; add Simulate/Toolbench cross-link; usability pass now the IA spec has landed.

## 2026-07-05 ~21:35 UTC · Project Coordinator · PARALLEL team run — corpus white-space analysis (consolidated)
Data Engineer (empirical) + Advisory (strategic) ran simultaneously on disjoint files against the shared objective, then reported back for the coordinator to consolidate and reconcile.

### Data Engineer · corpus coverage — `analysis/white_space_analysis.py` + `analysis/white_space_data.md`
- What:   Per-topic & per-branch tagged-source counts + high-relevance (`relevance_llm≥60`) shares, tagged-vs-untagged split, thin-layer counts (claims, molecule categories). Re-runnable, SELECT-only.
- Result: 818 sources but only **329 (40%) tagged** in `source_topics` (489 untagged legacy). Branch coverage: analytics 134 (54% high-rel, best); meat_analogs 43 (14%, thinnest). **5 HIGH-priority topics with ZERO tagged sources**: PINN, LMMA/TVP, Precision fermentation, Pre-rigor biochemistry, Cooking. claims=45; molecules 799 but 784 uncategorized.
- Next:   Back-tag the 489 legacy sources before treating any "0" as a confirmed gap; categorize molecules.

### Advisory · white-space map — `docs/white_space_map.md`
- What:   First strategic white-space map (grouped by branch/theme) + ranked 10 highest-leverage research questions + 3 WUR-GC-MS quick-wins; every gap framed as an unvalidated hypothesis (trust-first).
- Result: Top leverage — thiamine/sulfur precursor engineering in plant bases; Maillard×lipid cross-talk in plant matrices; mechanism-first precursor/peptide design; a_w effects on 2-acetyl-1-pyrroline/furanthiols in HMMA; bitter-blocker×aroma-masking synergy; process-formed vs pre-added flavor robustness; heme-analogue degradation; matrix→aroma-release kinetics.
- Next:   Re-rank once DE numbers fold in; Daniel sign-off; consider quick-win #3 (targeted synthesis over the existing 818) first.

### Coordinator reconciliation
- **The two halves agree:** Advisory's analog/plant-chemistry questions map directly onto the DE's empirical finding that `meat_analogs` is the thinnest, weakest-quality branch and that analog topics (precision fermentation, LMMA/TVP) have zero tagged coverage.
- **Shared caveat:** only 40% of sources are tagged, so empirical "gaps" are PROVISIONAL until the 489 legacy sources are back-tagged — that back-tag is the #1 prerequisite before this map is treated as authoritative. The thin 45-claims layer also means some "gaps" may be an extraction-pipeline gap, not a true literature gap.

## 2026-07-05 ~21:20 UTC · Project Coordinator + Advisory · weekly sync + doc-consistency fix
- What:    (Advisory) Corrected a stale line in PROJECT_STATE.md that still claimed "two Oracle backends coexist (reaktzia-mvp/ + meatcode_server.py)" — reaktzia-mvp/ was deleted 2026-07-05, so it's now documented as the single `server/meatcode_server.py` backend. (Coordinator) Read the full week of AGENT_UPDATE_LOG + PROJECT_STATE, wrote a management status note for Daniel, and prepared an Asana reconciliation proposal (not yet applied — awaiting Lior's OK before mutating the board).
- Files:   `PROJECT_STATE.md` (backend line + last-updated stamp), `docs/2026-07-05_status_for_daniel.md` (new), this log.
- Why:     Lior dispatched (via the Agent Command Center) a weekly-sync order: summarize what each agent did, reconcile Asana with reality, draft a Daniel note; Advisory to keep infra/docs consistent.
- Result:  Daniel-ready status note saved; PROJECT_STATE now matches the single-backend reality. Week's throughput captured: corpus 496→818 + scoring + FTS (Data Engineer); live/filterable expert map + per-expert actions (Data Engineer + UI Designer); backend consolidation + template refold + conn-leak fix; v8 polish + 4 new screens (UI Designer); Oracle hybrid-RAG decision (Algorithm Expert); infra/three-homes + define docs (Advisory).
- Next:    Lior to confirm the Asana reconciliation (below) so the Coordinator can apply it; Daniel sign-off on tagging taxonomy v0.1 + hub architecture v0.1 + Oracle build; push via sync_meatcode.command.
- Asana reconciliation proposed (repo shows delivered, Asana still open): "Choose tool stack for knowledge hub infrastructure", "Define hub architecture (sitemap, schema, journeys, UI concept)", "Define tagging taxonomy v0.1", "Define literature search scope and create search strings" → mark complete. Phase-1 build milestones (Literature DB v1, Molecular DB alpha, Expert map v1) remain legitimately in-progress (e.g. corpus 818/1,000+), so leave open.

- What:    Per Lior ("remove the agents that are on my server", confirmed full-feature removal), stripped the entire agent-team dashboard from the backend. Deleted `server/agents.py` and `app/agent_dashboard.html`; removed from `server/meatcode_server.py` the `import agents`, the `/agents` pretty-URL route, all GET routes (`/api/agents`, `/api/team/run[s]`, `/api/updates`) and POST routes (`/api/agents`, `/api/team/run`, `/api/team/broadcast`), and the `/agents` startup-banner line; reverted `run_oracle.command` to open only the mockup; cleared the gitignored runtime state (`data/agents_roster.json`, `data/agent_runs.json`).
- Files:   deleted `server/agents.py`, `app/agent_dashboard.html`; edited `server/meatcode_server.py`, `run_oracle.command`; cleaned `data/`.
- Why:     Lior wants the agent system off his server; he keeps the standalone Claude-Artifact build (`app/agent_team_artifact.html`, published) separately.
- Result:  Server booted (dummy key) and verified: KEPT — `/api/health` ok, `/templates/` serves, `/api/experts` returns live Neon (Thomas Hofmann); GONE — `/api/agents`, POST `/api/team/run`, and `/agents` all 404. Kept `ThreadingHTTPServer` + the `pg_rows` connection-leak fix (general improvements, not agent-specific — flagged for Lior in case he wants those reverted too). The Data Engineer's `/api/experts` filters + `/api/expert-facets` are untouched.
- Next:    None required. If Lior later wants live agents in a pinned/always-on form, that needs the backend hosted (Render/Railway) — the standalone artifact can't do it (sandboxed).

## 2026-07-05 ~20:25 UTC · Project Coordinator · PARALLEL team run — expert-map filter buttons (consolidated)
Two specialists ran simultaneously on one objective (new, clickable expert-map buttons wired to Neon via `meatcode_server.py`), each owning a disjoint file against a fixed API contract, then reported back for the coordinator to log.

### Data Engineer · expert API filters — `server/meatcode_server.py`
- What:   Extended `GET /api/experts` with optional `q` (name/affiliation ILIKE substring), `country` (case-insensitive exact), `sort` (`relevance` default | `h_index` | `papers`; unknown→relevance), `min_relevance` (float), `limit` (default 200, clamp 1..500) — all parameterized SQL, base `relevance_score IS NOT NULL` kept. Added `GET /api/expert-facets` → `{countries:[{country,count}], total}` for the UI's country buttons.
- Why:    Back the new UI filter controls with a matching contract, built in parallel with the front-end.
- Result: `py_compile` clean; verified live vs Neon — `q=schieberle`→Schieberle; `country=Germany&sort=h_index`→Hofmann(68)/Schieberle(63)/Selke(33); `min_relevance=0.9`→only ≥0.9; facets sum to the 374 curated experts. All existing endpoints + 503-fallback unchanged.
- Next:   `experts.country` is inconsistently coded (ISO vs full name, "US" vs "USA") → facet buttons fragment; needs a normalization pass.

### UI/UX Designer · expert-map filter controls — `app/meatcode_mockup.html`
- What:   New `#mcFilterBar` in the Map scene: search input (300ms debounce → `q`), country `<select>` (top-8 from `/api/expert-facets` → `country`), sort buttons Relevance/H-index/Papers (→ `sort`), "Top-rated only" toggle (→ `min_relevance=0.9`), Reset, live result count + loading/empty/error states. On change → refetch `/api/experts`, reuse the existing loader's mapping via a new `window.mcApplyExperts` export (no duplicated logic), re-render list+globe (each call guarded); never blanks on empty/error.
- Why:    Wire the static expert map to the live, filterable endpoints per the shared contract.
- Result: all inline `<script>` blocks pass `node --check`; fetch URLs/params grep-match the contract; file serves over HTTP (200). Live in-browser click-test not possible in the sandbox.
- Next:   Browser click-test with the server running; optional URL-hash filter state for shareable views.

## 2026-07-05 ~20:10 UTC · agent-dashboard session · STANDALONE Claude-Artifact build (the deliverable Lior asked for)
- What:    Recalibrated after feedback: Lior wanted a STANDALONE single-file HTML he can connect to Claude as an Artifact — not a server-wired page. Built `app/agent_team_artifact.html`: one self-contained file (inline CSS/JS, no external requests, CSP-safe) with the full platform — pick/edit/add agents, select multiple, one goal, one-click **parallel** run, per-agent progress cards, Project Coordinator broadcast, recent-runs history, and a Team-activity feed. Agents run for real via the Claude Artifact runtime API `window.claude.complete()`; opened outside an artifact it auto-detects and falls back to **Demo mode** (clearly-labelled simulated output) so the UI is fully explorable. State persists in `localStorage` (no server/data files).
- Files:   `app/agent_team_artifact.html` (new — the standalone artifact). The earlier server-wired `app/agent_dashboard.html` + `server/agents.py` stay as the on-prem variant.
- Why:     Lior: "create a standalone html that I can connect to claude artifact" with the agent-team features.
- Result:  Rendered + driven live in a headless browser (Demo mode): layout clean/on-brand, banner correctly explains demo vs live, selecting Data Engineer + UI Designer + the expert-map goal → both ran in parallel to `done`, Coordinator broadcast rendered and posted to the activity feed, run button re-enabled. To go live: paste the file into a Claude.ai conversation as an Artifact (where `window.claude.complete` exists) — no server needed.
- Next:    Optional: swap the localStorage activity log to sync with the real AGENT_UPDATE_LOG when run on-prem; add a per-deliverable copy/export; a "sync round" so workers see each other's drafts before the coordinator.

## 2026-07-05 ~19:40 UTC · agent-dashboard session · agent-team management platform (server-wired variant)
- What:    Built Lior an agent-team control panel on top of `meatcode_server.py`. Pick a set of role-scoped agents (Data Engineer / UI-UX Designer / Project Coordinator / Oracle Researcher — editable + extendable), hand them ONE goal, hit Run: each agent runs **simultaneously** (one background thread each) as a Claude call with its own mandate + live PROJECT_STATE context, aware of its teammates so deliverables fit together. Progress streams into per-agent cards; a Project Coordinator pass then synthesises the run and appends a real entry to this very log ("broadcast to the team"). Recent-runs history + an activity feed (parsed from AGENT_UPDATE_LOG) round it out. Switched the server to ThreadingHTTPServer so parallel runs + polling don't block the Oracle stream.
- Files:   `server/agents.py` (new — roster, threaded orchestration, JSON persistence in gitignored `data/`, coordinator broadcast, log parser); `server/meatcode_server.py` (new routes: GET `/api/agents`,`/api/team/run[s]`,`/api/updates`; POST `/api/agents`,`/api/team/run`,`/api/team/broadcast`; `/agents` pretty URL; ThreadingHTTPServer); `app/agent_dashboard.html` (new — minimalist on-brand control panel); `run_oracle.command` (also opens `/agents`).
- Why:     Lior wants one easy management platform to choose agents, dispatch multiple workers on a shared problem in one click, watch their progress on the big goals, and have a coordinator spread the latest updates to the team.
- Result:  Smoke-tested end-to-end with a DUMMY key (no spend, no real log entry): roster seeds, `/agents` serves, POST run spawns parallel threads, both agents dispatched + statuses captured (401 → error path), run finalized to `done`, history + `data/` persistence + updates feed all correct (feed now skips the template heading). The success path (real Claude output + real coordinator log append) is the product itself — runs on Lior's real key from the dashboard. v1 boundary: agents produce **text deliverables/plans**, they do NOT auto-edit the repo/DB yet.
- Next:    (1) Optional "Apply" action per deliverable to actually land an agent's SQL/HTML (the deliberate opt-in beyond v1's read-only safety boundary). (2) Optional "sync round" where workers see each other's first outputs before the coordinator. (3) Consider bumping the Oracle/agent model Sonnet 4.6 → Sonnet 5.

## 2026-07-05 ~19:00 UTC · deploy-templates session · template layer refolded onto the sole backend
- What:    After `reaktzia-mvp/` was deleted (it held the template static-mount + listing added earlier that day), rebuilt that functionality onto `server/meatcode_server.py` — the stdlib `http.server` that `run_oracle.command` launches. Added `GET /api/templates` (lists `app/templates/*.html`), `GET /api/papers/recent[?limit]` (Neon), a `/templates/…` pretty-URL rewrite → `app/templates/…` (bare `/templates/` serves the gallery), and enriched `GET /api/health` to the `{ok, db_ok, has_anthropic_key, model}` shape `meatcode-api.js` reads. Fixed a real connection leak in `pg_rows` (psycopg2 `with connect()` commits but never closes → leaks one Neon connection per request; now `try/finally conn.close()`). Repointed the template folder's docs/status strings from the deleted `reaktzia-mvp` to `meatcode_server.py` / `run_oracle.command`.
- Files:   `server/meatcode_server.py`; `app/templates/README.md`, `index.html`, `meatcode-api.js` (stamps + reaktzia→meatcode_server refs).
- Why:     Lior deleted `reaktzia-mvp/` and asked to make the template-serving work through `meatcode_server.py` under `run_oracle.command`.
- Result:  Booted the server (dummy key) and smoke-tested live: `/api/health` returns the connector shape; `/api/templates` lists both reference templates; `/api/papers/recent` returned **real Neon papers** (DB is wired via repo `.env`); `/templates/`, `/templates/meatcode-api.js`, and `/templates/example-oracle.html` all serve. `/api/ask` streaming path is unchanged from the working mockup wiring (not re-tested — needs a real key). Templates now gain live Claude+Neon access with `<script src="meatcode-api.js"></script>` + `data-mc-*`, gallery at `http://localhost:8000/templates/`.
- Next:    Optional: the earlier server-improvement assessment (raise Oracle `max_tokens`, singleton Anthropic client, `/api/ask` `k`-clamp, prompt caching, model bump Sonnet 4.6→Sonnet 5) still stands; none are required for the templates to work.

---

## 2026-07-05 ~18:10 UTC · data-eng / advisory session · corpus scoring + live expert map + server consolidation
- What:    (1) Applied FTS migration 0001 — `sources.search_vec` now 496/496 citable + trigger. (2) Expanded corpus 496→818 via a multi-source ingester (Europe PMC default; OpenAlex full-text search was returning 503) driven by the taxonomy bible, deduped + tagged to `source_topics`. (3) Made the taxonomy the governing bible: `db/taxonomy.py` loader + `pipeline/sync_taxonomy.py` (topics synced). (4) Quality/priority scoring: migration 0002 added `priority_score`/`is_review`/`relevance_llm`; `score_priority.py` (composite + dedupe -10 rows) and `score_relevance.py` (LLM/Haiku gate — all 818 scored, 202 flagged <40 off-topic). (5) Expert map now live-data-backed: `meatcode_server.py` serves Neon-backed `GET /api/experts`, `/api/experts/{id}`, `/api/papers/{id}` (+ `/api/health`); mockup fetches real curated experts into globe/list/detail with demo fallback.
- Files:   db/migrations/0001_*,0002_*; db/connect.py, db/taxonomy.py, db/taxonomy/keywords_topics.json, docs/DATA_DICTIONARY.md; pipeline/openalex_ingest.py, sync_taxonomy.py, score_priority.py, score_relevance.py; server/meatcode_server.py; app/meatcode_mockup.html; run_oracle.command; CLAUDE.md; PROJECT_STATE.md
- Why:     Lior: connect Neon to server+agents, expand DB by taxonomy, verify/prioritize paper quality, and make the expert map interactive with real Neon experts off meatcode_server.
- Result:  All verified live over HTTP against Neon. `reaktzia-mvp/` deleted → `server/meatcode_server.py` is the sole backend; `run_oracle.command` launches it and opens the mockup with a working live expert map + Oracle. Corpus: 818 sources (all citable); experts 3,129 (374 curated surfaced on the map).
- Next:    Foundational older-reviews pass (corpus is recency-skewed); optionally quarantine the 202 low-relevance papers; normalize `experts.country` (ISO↔name) for better globe placement; deeper ingest toward 1,000–2,000.

---

## 2026-07-05 ~13:30 UTC · Claude Design session · New screen handoff (Home / Map / Oracle / Research)
- What:    Produced 4 high-fidelity screen designs against the MeatCODE Design System (Claude
           Design, outside the mounted sandbox) — Home (workspace dashboard), Community Map,
           Food Oracle (ask/empty state only), Research phase picker. Packaged as a dev handoff
           with screenshots, annotated source, and exact design-token values.
- Files:   `UI-UX Designer/design_handoffs/2026-07-05_home-map-oracle-research/` (new — README.md,
           screenshots/, source/). Filed into the repo + logged by the deploy-templates session
           (2026-07-05) — the handoff was prepared outside git write access.
- Why:     Lior's request to hand deployed/designed screens to the agent team for implementation.
           These four screens are the "templates I created in Claude Design" that the deploy-templates
           session built the serving infrastructure for (`app/templates/` + `meatcode-api.js`).
- Result:  Bundle ready to build from — README is self-sufficient (layout, colors, type, tokens,
           per-screen component notes, explicitly flagged gaps).
- Next:    (1) Decide the build target — deploy as server-served HTML wired to the live Claude+Neon
           backend via `meatcode-api.js` (matches Lior's stated goal), or recreate as React in the
           planned Next.js frontend (handoff author's assumption). (2) Oracle's answered/loading
           states are designed in the source file (typing dots, streamed answer + CiteChips, paper
           modal) but only the empty/ask state was screenshotted. (3) Map's ranked list showed two
           variants (plain "MATCH" vs. numeric score) — the numeric-score version is in the source.

## 2026-07-05 13:30 UTC · deploy-templates session · Claude Design templates → live server
- What:    Made Claude Design templates deployable so their elements talk to Claude + Neon through the same FastAPI server the canonical mockup uses. Added a static mount + listing endpoint to the server, a shared drop-in connector script, a self-populating gallery, a README, and two reference templates.
- Files:   `server/reaktzia-mvp/server.py` (added `StaticFiles` import, `/api/templates` listing endpoint, `/templates` static mount of `app/templates/`, updated root + docstring), `app/templates/meatcode-api.js` (new — SSE `ask()` mirroring the mockup's proven parser, plus `health`/`paper`/`recentPapers` and zero-JS `data-mc-*` auto-wiring), `app/templates/index.html` (new — gallery that self-populates from `/api/templates`), `app/templates/README.md` (new — 3-step deploy + wiring docs), `app/templates/example-oracle.html` + `oracle-demo.html` (reference templates).
- Why:     Lior asked to deploy all templates built in Claude Design so their elements interact with his Claude/MCP the same way the HTML mockup does.
- Result:  Any exported Claude Design `.html` dropped into `app/templates/` is served at `http://127.0.0.1:8000/templates/`, appears in the gallery automatically, and gains live Claude+DB access by including `<script src="meatcode-api.js"></script>` and either `data-mc-*` attributes or the `MeatCODE.*` JS API. Verified: server.py parses; template path-resolution + listing logic confirmed against the real folder (index.html correctly excluded). Full uvicorn boot not run in-sandbox (fastapi/psycopg2/anthropic not installed here) — runs via `run_server.command` on the Mac as usual.
- Next:    Getting the actual Claude Design projects into the repo needs a manual export (DesignSync needs an interactive claude.ai login not available in cowork) — export each template's HTML and drop it in `app/templates/`, or use Design's "Send to Claude Code Web". Templates that need endpoints beyond ask/papers will need new `/api/*` routes.

---

## 2026-07-01 11:18 UTC · art-director session · UI/UX v8 polish + dashboard upgrade + repo consolidation
- What:    Art-direction pass on the product mockup, in two rounds, plus consolidating design work into the repo and fixing the parent-folder routing that causes agent drift.
- Files:   `UI-UX Designer/MeatCODE_mockup_v8_UIUX-polish.html` (new candidate, moved in from a loose out-of-repo folder), `UI-UX Designer/DESIGN_NOTES_v8.md` (new), parent `Claude Database/CLAUDE.md` (added redirect banner → `meatCODE/`), `PROJECT_STATE.md` (v8 entry + decision), this log.
- Why:     Lior asked Claude to act as standing art director — improve visuals + screen flow; then "keep working it" (round 1 read as too subtle); then centralize everything under meatCODE.
- Result:  Round 1 — avatar wine→teal (all scenes), research bubbles + globe recolored to teal/coral/olive, emoji bell→SVG icon, onboarding personas realigned to the 4 real audiences, dashboard now fronts all 5 domains, Simulate marked "Preview", molecular names monospaced. Round 2 (dashboard) — per-domain color accents (left border + tinted icon chip), hover-lift cards, hero eyebrow + 4-metric stat strip, accented "For you" cards. Markup verified balanced (11/11 sections, 1065/1065 divs). v8 base was byte-identical to canonical `app/meatcode_mockup.html`, so it's a clean superset.
- Next:    Lior reopen/refresh the file; then choose: (a) promote v8 → `app/meatcode_mockup.html`, (b) carry the richer treatment into Oracle/Map/Research/Toolbench, or (c) the deferred structural round (nav dedup, cross-domain links, second typeface). Reconnect Claude-in-Chrome so future passes are screenshot-verified. Push via `sync_meatcode.command`.

## 2026-06-30 13:05 UTC · advisory session · Decision doc → Word (.docx)
- What:    Generated a polished Word version of the Oracle answer-engine decision doc (wine-accent headings, footer, US-Letter). Validated OK (50 paragraphs).
- Files:   `docs/DECISION_Oracle_Answer_Engine.docx` (new; mirrors the .md).
- Why:     Lior asked for a docx for sharing/review (Daniel-friendly).
- Result:  Shareable Word doc alongside the markdown source.
- Next:    Same as decision doc — review, then build the pipeline + golden eval set.

## 2026-06-30 12:55 UTC · advisory session · Oracle answer-engine decision doc
- What:    Reviewed Lior's proposed "tag-summoned expert agents + consensus vote" retrieval design; consulted the Algorithm Expert sub-agent (independent, same conclusion). Wrote a plain-English decision doc.
- Files:   `docs/DECISION_Oracle_Answer_Engine.md` (new).
- Why:     Lior asked for a subjective expert view + a non-expert-friendly write-up.
- Result:  Recommendation: keep the goal, drop the agent-swarm. Build single-pass tag-aware hybrid RAG (understand→retrieve[pgvector+full-text+soft tags]→rerank→grounded answer with persona + citations). Reserve multi-agent for rare multi-field questions, done as sequential decomposition, later.
- Next:    Lior/Daniel review; if agreed → embed citable sources into pgvector + build the 4-step pipeline + a 30–50 Q golden eval set this month.

## 2026-06-30 12:45 UTC · advisory session · Repo cleanup
- What:    Deleted junk + one exact duplicate from `meatCODE/`.
- Files:   Removed 6 `.DS_Store`, `server/__pycache__/` + `server/reaktzia-mvp/__pycache__/` (.pyc), and the duplicate `docs/MeatCODE for WUR.pdf` (kept the canonical `docs/decks/` copy).
- Why:     Lior asked to clean irrelevant files.
- Result:  Folder decluttered; no source/content/schema touched. (Note: sandbox can't delete on the mount — used the Cowork delete-permission flow.)
- Next:    Optional cleanup pending Lior's call — `pipeline/migrate_airtable.py` (one-time, already run) and `app/assets/MeatCODE_Atlas_ChordDiagram_v7_GFI.svg` (verify the mockup still uses it).

## 2026-06-30 12:23 UTC · advisory session · Update tracking (stamps + log)
- What:    Added the file-update conventions; created this log; created `meatCODE/.env` (empty key fields ready to fill).
- Files:   `CLAUDE.md` (new "File-update conventions" section + end-of-session steps), `AGENT_UPDATE_LOG.md` (new), `.env` (new, gitignored).
- Why:     Lior's request — every agent should stamp files it edits with a last-updated note, and keep a detailed shared update log.
- Result:  Convention is documented for all agents; `.env` is in place awaiting Lior's `ANTHROPIC_API_KEY`.
- Next:    Lior pastes his Anthropic key into `.env`, then runs `run_oracle.command`.

## 2026-06-30 ~12:00 UTC · advisory session · Oracle wiring + MVP design docs
- What:    Made the thin Oracle server demo-ready and drafted the two Phase-0 "define" docs.
- Files:   `server/meatcode_server.py` (serve repo root so `app/meatcode_mockup.html` loads; model → `claude-sonnet-4-6`; load `.env` from repo root), `run_oracle.command` (new double-click launcher), `docs/TAGGING_TAXONOMY_v0.1.md` (new), `docs/HUB_ARCHITECTURE_v0.1.md` (new), `PROJECT_STATE.md` (Oracle + docs status).
- Why:     Lior's "Oracle answering by tomorrow" + define tagging taxonomy v0.1 + hub architecture.
- Result:  Server compiles + SSE contract matches the mockup; taxonomy (7 faceted axes on existing schema) and tight-MVP architecture (Oracle/Literature/Expert/Molecular) drafted.
- Next:    Lior's key → live test; his topics `.md` to lock the Topic axis; Daniel sign-off on both docs.

## 2026-06-30 (approx, earlier) · setup + art-director sessions · Repo established
- What:    Built the single-source-of-truth repo and core conventions (summary of prior sessions).
- Files:   `CLAUDE.md`, `PROJECT_STATE.md`, `README.md`, `.gitignore`, `.env.example`; migrated code/docs/mockup/SQL/pipeline into the tree; added `db/connect.py`, `docs/DATA_DICTIONARY.md`, `db/migrations/`; `UI-UX Designer/` v8 mockup candidate; `sync_meatcode.command`.
- Why:     Consolidate scattered copies into one mounted repo all agents share; back it with GitHub `Bokipr0/meatCODE`.
- Result:  `meatCODE/` is the canonical working location; three-homes model (Git / Neon / Asana) adopted.
- Next:    First GitHub push from Lior's Mac; copy two iCloud-only files in; verify citable-corpus size in Neon.

## 2026-07-22 — molecules column cleanup (migration 0008)
Dropped `aliases`, `formula`, `smiles` from `molecules` (all 0/799 non-null; canonical
formula/SMILES now live in the `moldedup` schema). Two unused MVL cross-ref views
(`v_mvl_gaps`, `v_mvl_x_molecules_fuzzy`) referenced `aliases` only in dead
alias-match branches (empty column → never matched); both rebuilt without those
branches (behavior-preserving). Applied + verified live: 3 cols gone, 799 rows intact,
views return 167 / 106 rows. Mirrors the 0007 sources cleanup pattern.

## 2026-08-27 · Data Engineer — migration 0011: molecule target properties + `molecule_properties`
Lior asked for his target molecule-property list to be added as real columns and populated.
**Schema (0011, additive):** `public.molecules` 28 → 44 columns (`molecular_weight`, `formal_charge`,
`functional_groups`, `reactive_groups`, `pka`, `isoelectric_point`, `tpsa`, `logp`,
`redox_potential_v`, `sequence_conformation`, `boiling_point`, `vapor_pressure`,
`odor_threshold_raw`, `odor_threshold_ppb`, `oav`, `color`) plus a new **`molecule_properties`**
table holding one provenanced row per property per source (source · method · conditions ·
uncertainty · confidence · `derivation`), implementing the Numeric-observations contract in
`docs/full_text_parallel_evidence_extraction_strategy.md`.
Not duplicated (already present): structure = `smiles`/`inchikey`/`molecular_formula`;
`melting_point`; `water_solubility`; `taste`; odour descriptors = `molecule_odours` (2,263 links).
**Safety:** purely additive, no DROP, all nullable → no rewrite. Pre-flight found the only
`molecular_weight` collision is in the **`moldedup`** schema, not `public`. 9 dependent views all
use explicit column lists; re-verified after commit (v_mvl_gaps 105, v_meaty_molecules_ranked 106,
v_intelligence_record 818, v_claim_evidence 69). Row count 799 unchanged.
**Population (`pipeline/enrich_molecule_properties.py`, idempotent):**
Pass A `system_derived` — RDKit 2026.03.5 over 590 SMILES: molecular_weight, formal_charge, tpsa,
logp, functional_groups (27 SMARTS), reactive_groups (9 flavour-chemistry SMARTS). 590/590 parsed.
Pass B `reported` — 110 odour thresholds from `meaty_volatile_library` (Sohail et al. 2022,
Tables 1–2), unambiguous normalized-name match only; 96 normalized to a number, 12 flagged
`range_not_point_value`, 5 `matrix_qualified`, all 110 `unit_not_stated_in_source`.
**Cross-check gate:** RDKit MW vs the independent `moldedup.molecules` MW — 136 compared,
**0 mismatches >0.5 g/mol**; the script rolls back if any mismatch appears.
**3,650 provenance rows.** Applied to **BOTH Neon branches** (production + dev), verified identical.
**Deliberately left NULL — no non-fabricated source:** `pka`, `isoelectric_point`,
`redox_potential_v`, `sequence_conformation`, `boiling_point`, `vapor_pressure`, `oav`,
`color`, `odor_threshold_ppb` (the column asserts ppb; the MVL states no unit).

## 2026-08-27 · Data Engineer — migration 0012: target properties delivered AS SQL
Lior asked for the target properties to be delivered through the SQL file rather than a Python
script. `db/migrations/0012_molecule_target_properties_seed.sql` (858 lines, ~69 KB) is now the
**authoritative artifact** — self-contained, idempotent, no Python/RDKit needed. Paste into the Neon
SQL Editor and run. §0 re-states the 0011 DDL behind `IF NOT EXISTS` (so it bootstraps a fresh
branch alone) · §1 the 590 structure-derived descriptors as a literal `VALUES` list (the only values
Postgres cannot compute: TPSA, Crippen logP, SMARTS group matches) · §2 odour thresholds derived in
pure SQL from `meaty_volatile_library` · §3 all 3,650 `molecule_properties` provenance rows
GENERATED by `INSERT ... SELECT` from §1/§2, not pasted · §4 verification queries with expected
counts inline.
**Equivalence proof:** on the dev branch the target columns and `molecule_properties` were wiped and
rebuilt from the SQL file alone, then compared row-by-row against the Python/RDKit output on
production — **0 rows differ** (multiset comparison over all 13 fields). Two real defects were found
and fixed by this test: the SQL range-detection character class was missing the EN/EM dash (the MVL
writes "4.6-9" with an en dash), and `source_location` used a hyphen where the pipeline used " · ".
Ran twice per branch to prove idempotency — still 3,650 rows, no duplication. The file was then
applied to BOTH branches, which are now **byte-identical** (verified with text-cast comparison of
all 3,650 rows). Molecules row count unchanged at 799 throughout.

## 2026-08-27 · Data Engineer — migration 0013: dropped 4 empty molecule columns
Lior asked to remove `familiar_names`, `found_in`, `pathway_step`, `reacts_with`, `solubility_notes`.
**Only 4 were safe.** Data check: familiar_names 0/799 · reacts_with 0/799 · solubility_notes 0/799 ·
reaction_rate_notes 0/799 (also dropped, same 0009 scaffolding batch) → dropped.
**`found_in` (110/799) and `pathway_step` (110/799) were NOT dropped** — they hold real
meaty_volatile_library-derived data (cooked meats reported; Maillard / Lipid oxidation / Both, the
formation-route label the KG uses to separate the two chemistries). Awaiting Lior's explicit call.
Structural check: `information_schema.view_column_usage` → no view reads any of the four; repo grep
over server/ app/ kg/ pipeline/ analysis/ db/ → zero references outside 0009. Nothing rebuilt.
Applied to BOTH branches inside a transaction with in-transaction verification (0 columns remaining,
799 rows unchanged, all 10 molecules-dependent views still queryable). `molecules` now 40 columns.

## 2026-08-27 · Data Engineer — migration 0014: dropped molecules.taste + use_notes
Lior gave an explicit go-ahead after being shown that both columns held data (taste 13/799,
use_notes 15/799) AND were live in application code. **Code first, then the column:**
- `server/meatcode_server.py` — removed from 3 SELECTs (the `/api/molecules` list, the
  molecule-suggestions ranker, and `_molecule_detail`, which backs `GET /api/molecules/{id}`, the
  `/api/molecule-profile/{id}` alias and `POST /api/compare`) + dropped the `COMPARE_FIELD_ORDER`
  rows "Taste / descriptor" and "Use notes".
- `kg/build_kg.py` — removed from the molecule SELECT and its positional unpack
  (`for mid, name, cat, taste, notes in molecules` → 3-tuple; a bare column drop here would have
  raised ValueError, not a SQL error).
- `app/meatcode_mockup.html` — molecule-detail meta line, detail tag chips, related-molecule chip
  subtitle.
Verified before the DDL: `py_compile` clean on both modules, **10/10 mockup inline scripts pass
`node --check`**, zero remaining code references. Then applied 0014 to BOTH branches inside a
transaction with in-transaction verification: 0 columns remaining, 799 rows unchanged, **38 columns**,
all 10 dependent views queryable, and a replay of the rewritten `_molecule_detail` SELECT returns a
real row (46 · Formic Acid · Acids · 1 mention).
**Lesson recorded:** `information_schema.view_column_usage` was EMPTY for both columns — the catalog
dependency check cannot see Python or JavaScript. For any column that is not obviously dead
scaffolding, a repo grep is a mandatory third check alongside `count()=0` and the view check.
**Note:** `_molecule_detail` now returns only id/name/category/mentions_count/papers. The molecule
detail page and Compare screen lost two rows; the migration-0011 property columns
(molecular_weight, tpsa, logp, functional_groups — 590 rows each vs the 13 just removed) are the
obvious replacement and would be adopted by Compare automatically. **Not deployed** — B1 still open.


## Archived local-only entries preserved during reconciliation

These entries predate the verified publication above; their original status statements are historical.

## 2026-10-29 · PostHog and live research dashboard — local code, configured accounts

- **Native dashboard exists:** https://eu.posthog.com/project/325792/dashboard/1066277 (private MeatCODE Live Testing), six validated saved insights. EU project325792, latest official vendored posthog-js1.442.0, public runtime settings saved to original prod and dev Render services with merge-only updates. No app deployment was triggered.
- **Local dashboard/API ready:** /research-dashboard, three-second refresh over real Neon; admin-only data beyond shared site password, local loopback cockpit exception, no analytics SDK on admin page, no-store/read-only/bounded SQL and hash session labels. Hosted RESEARCH_ADMIN_TOKEN has not been generated/configured; hosted private reads remain closed.
- **Data migration live:** forward0017 applied DEV then PROD for fresh explicit2026-10-29 consent; historical consents remain unchanged. Five private research tables/scientific schema preserved. Backend45-test production suite passed; client privacy/dashboard fixtures passed. Independent actual local HTTP→dev Neon capture/feed/deletion/late-write410/cross-origin403/cleanup passed. Provider fixture tests are not delivery evidence.
- **Clarity exact cause:** both hosted services still run6394c039749a; that source lacks wrapper, routes and research flag. October28 manual redeploy reused older source. Public tag200 is reachable only, not installed/recording. Publish reconciled source; waiting does not install code.
- **Oracle status caution:** invalid-key logs were Oct28 at12:39 UTC; production manual deploy at16:36 UTC happened later. Latest model success remains unverified; do not present old401 as a fresh failure.
- **Real SDK delivery QA:** one consented local dev session sent session.started + scene.viewed to EU ingestion; two HTTP200 responses, zero page errors, Clarity blocked, no model/private content or Neon fixture. QA-only automation-detection override; production SDK unchanged. Forced dashboard refresh now confirms one session.started event; hostedcapture remains unverified.
- **Publication:** combined Oct29 package under platform_docs/user_research_2026-10-29 preserves newer remote Science/Ecosystem/guided Oracle and all previous research/UI guards; clean patch reapplication matches bytes. Local checkout is stale; avoid wholesale publish. ROLES/CLAUDE/team skill reserve Git and publication for Lior. Current guide: platform_docs/POSTHOG_LIVE_TESTING.md. No model call, private-key copy or code publication by agents.


_Last updated: 2026-10-28 15:58 UTC · Codex / Project Coordinator · Clarity, isolated research storage and production auth diagnosis consolidated._


## 2026-10-28 15:58 UTC · Project Coordinator · PARALLEL team run — Clarity and the user-testing bridge (consolidated)

**Request:** Explain why the original production Oracle returns no answers despite a configured Anthropic key; integrate the supplied Microsoft Clarity project z4upnrbddu and create separate storage for user-testing inputs.

### Oracle / Full-Stack · Configuration, safe ingestion and private-read boundaries
Today's production guided decision/answer logs at 12:39:19/22 UTC return 401 authentication_error invalid x-api-key. Original production and dev share 6394c039749a/model claude-sonnet-4-6, but have separate credentials. User confirmed updating dev-meatCODE. Original production's latest deployment remains dep-dbg8rgd9fdbs73d4bnj0; key presence is not authentication. No paid probe or key mutation. Added Render-only dotenv bypass (RENDER=true) and API-key whitespace trimming; local overlays preserved. Health now explicitly labels configuration-only checks. This source fix is unpublished and does not establish valid production authentication.
Added site-gated research config/events/feedback/withdraw routing, helper server/research_http.py, same-origin/custom-header checks,16 KiB framing limits,120 capture-requests/minute, bounded timeouts, sanitized errors and no-store public config. Added user_testing dev/prod switch while preserving every other flag; environment kill switch overrides capture and withdrawal remains available. Scientific backups exclude user_research. Private JSONL static GET/HEAD downloads are blocked, including encoded/traversal/symlink cases.25 HTTP/privacy/environment tests passed on local and remote-compatible sources. Changed main server, registry, .env.example and helper/tests; main-safe incremental patch prepared. No deployment.

### UI/UX · Opt-in Clarity and content-free Oracle lifecycle
Added app/assets/user-research.js and small hooks in app/meatcode_mockup.html: whole-body mask before SDK, explicit opt-in, ConsentV2 advertising denied, approved event names/tags, unsafe-query/hash/unmask fail-closed SDK policy, no first-party session ID sent to Clarity. No question, answer, attachment, account identity or comment is sent as telemetry. Testing privacy dialog supports deliberate rating, category and optional first-party comment, stop/delete/retry and complete SDK unload after successful erasure. Events distinguish HTTP200 SSE errors from completed answers and suppress duplicate terminal outcomes. Browser fixtures with a mocked SDK passed on local and current-main candidate, zero page errors; JS parse checks passed. Screenshot/handoff and telemetry-only patch in UI-UX Designer/2026-10-28*. No real Microsoft recording claimed.

### Data / Backend · Applied isolated Neon schema and manual operations
Applied additive migration0016 DEV then production, with in-transaction verification: sessions/events/feedback/withdrawals/clarity_exports,12 indexes, zero PUBLIC schema/table/sequence privileges, scientific/public inventory unchanged. Typed consent/version/UUIDv4 validation rejects arbitrary fields/raw prompts. Transactional locks, duplicate handling, cascading deletion and 90-daytombstones prevent in-flight recreation. Nine tests passed against each branch using rollback-only fixtures. Added server/user_research.py, migration, pipeline/user_research/ and tests. Manual private JSONL export and 90-daypurge provided; no scheduler. Server-only-token Clarity importer saves numeric dashboard aggregates with safe Browser/Device/OS dimensions, production-only quota/deduplication; shared project metrics are project-wide, not a prod-only cohort. No token configured, no real export request or research export performed.

### Coordinator · Independent verification, local activation and delivery
Restarted verified local server at localhost:8000 (current session65806). Actual local HTTP to DEV Neon accepted one labelled event/feedback, deduplicated retry, rejected raw content, erased session, blocked late recreation 410; all owned fixtures/tombstone removed. Independently confirmed both schemas/12 indexes/zero PUBLIC grants and zero rows. Combined24-file current-main patch preserves Science/Ecosystem/guided Oracle and Oct27 sidebar/Analytics/Release Center fixes; exact clean reapplication, Python/JSON/17+1inlineJS checks passed.31 offline tests pass with 3 live-only tests skipped in that offline run (separately run by Data lane). Delivery/verification under platform_docs/user_research_2026-10-28/, operations guide USER_RESEARCH_CLARITY.md and initial .telemetry/ model/plan/delta/changelog. Hosted app/Clarity activation, real recording verification and original production credential repair remain pending. Reconcile stale checkout before Lior's normal dev→staging→prod publication; no Git/commit/deploy by agents.


## 2026-10-28 12:16 UTC · Codex / Coordinator · Dev versus production credential target clarified

Lior confirmed the service updated was **dev-meatCODE** at meatcode.onrender.com. This resolves the service-identity question; it does not establish that original production received the key change. Render still returns original production's latest deploy as dep-dbg8rgd9fdbs73d4bnj0 (2026-10-27 11:41:48UTC), with no newer deploy as of this check. Direct repair to original **MeatCODE**, srv-d96ftplaeets73da7vng, at meatcode-oracle.onrender.com: set a valid ANTHROPIC_API_KEY through Render, save/deploy, then verify an authenticated Oracle answer. No key read/copied/changed or deployment triggered by agent.


## 2026-10-27 · Project Coordinator · PARALLEL team run — Release Center, Oracle, Simulate and Analytics (consolidated)

**Scope/result:** Lior requested simultaneous product fixes and production Oracle verification. Disjoint owners edited UI and release controls; Oracle lane diagnosed configuration/runtime read-only. Local changes are ready and the local server was restarted. Production UI remains unchanged. User's key-update deployment went live, but the subsequent signed-in Oracle request still failed with Claude HTTP401 invalid x-api-key. No success inferred from health booleans.

### UI/UX · Simulate sidebar and canonical Analytics switch
Removed Recent simulations, SLR family and Saved presets from the Simulate sidebar; retained profile, inputs, Predict/results and synthetic labels. Analytics nav follows canonical `analytics`; `analytics_module` is fallback only when canonical key is absent, so explicit OFF wins. `analytics_workspace` remains the Dev Area listing. Changed `app/meatcode_mockup.html`; handoff and main-safe patch in `UI-UX Designer/2026-10-27_simulate_analytics_*`. Browser fixtures verified ON/OFF/legacy/deep links, preview labels, requested removal and newer remote Science/Ecosystem preservation, with no page errors.

### Full-Stack · Release Center saved versus observed live settings
Changed `app/release-center.html`, descriptions/locations in `Release Center/features.json`, and release/version handlers in `server/meatcode_server.py`. Switches labelled saved; product locations shown; observed production commit/flags panel added. Old deployments without switch metadata remain unverified. Local-admin-only `/api/release/status` queries fixed public production `/api/version`, with no forwarded credential, 8-second timeout, bounded payload, field whitelist and sanitized errors. `/api/version` reports nonsecret environment flags. A local tag alone no longer labels a build live. No toggle values changed. Handler/JS behavior, Python/JSON/JS syntax and read-only endpoints passed. QA harness stopped; actual local server remains running at port8000.

### Oracle connection · Exact authentication failure after user repair

**Follow-up:** user reports dev Oracle works. Staging logs at11:53UTC support a generated answer; staging and production share the same commit/model. No secret values compared. User reports already deployed; Render still shows no newer original-production deploy after12:41Zurich, so asked which of the three services was changed. Production remains unverified after that report.
Original production `srv-d96ftplaeets73da7vng` and staging are live on6394c039749a, configured model claude-sonnet-4-6. Local retrieval returned two sources through vector_graph but zero answer chunks; local credential probe returned401. Production guided/answer calls also returned401. Lior replaced the Render key and manually deployed dep-dbg8rgd9fdbs73d4bnj0, live11:41:48UTC. User's subsequent signed-in test still unavailable; matching new-instance logs at11:43:09/13UTC report authentication_error invalid x-api-key. No tracked remote .env override found via tree paths. Yochai's separate -0o99 resource still has a different missing-key startup failure. No secrets printed/copied/changed by agents, no service/deploy mutation. Ignored evidence: data/verification/oracle-connection-2026-10-27.json. Next: fresh valid credential in original service, saved deployment, actual authenticated answer-stream verification; separate local-key repair for local Oracle use.

### Coordinator · Independent validation and publication boundary
Current remote main contains newer Science/Ecosystem/guided Oracle absent locally. Preserved that work through two narrow patches in `platform_docs/release_fixes_2026-10-27/`, with README, verification hashes and real local screenshots. Applied both patches sequentially to inspected remote snapshots; all four files exactly matched reviewed candidates. Python AST, JSON, 17 main-app scripts and one Release Center script passed. Actual restarted local `/api/version` reports16 flags; `/api/release/status` observes production6394c039749a and correctly leaves its old flag metadata unverified. Reconcile stale checkout before Lior's normal dev→staging→prod publication; do not blanket-publish old local files. Per repo/team rules no Git/commit/promotion/deployment by agents. No DB/schema/model/provider changes. Shared state and team broadcast refreshed without removing prior architecture work.


## 2026-10-26 · Codex / Advisory · Simplified adaptive architecture
Reduced review design to nine objects in two flows. Combined Oracle/API, collapsed logs/curation/context into user memory, and grouped active/reserve evidence in Neon knowledge. Added `platform_docs/diagrams/meatcode-adaptive-simple.svg` and PNG; concise `ADAPTIVE_ORACLE_SIMPLE.md` and verified single-page PDF. Preserved prior versions. Diagram and PDF rendered and visually inspected; no runtime changes. Publication remains with Lior.


## 2026-10-26 · Codex / Advisory · Adaptive Oracle architecture review assets
**Request:** Extend the existing visual with cyclic interaction logging, curated private SQL memory and personalized retrieval; provide an editable design and at most one-page explanation.
**Delivered:** `platform_docs/diagrams/meatcode-adaptive-architecture.svg` and PNG preview, plus `platform_docs/ADAPTIVE_ORACLE_ONE_PAGE.md` and PDF. Existing visual preserved. SVG extends repository vector source in the same palette/icon style; text, paths and icons remain editable. Added reserve evidence and purple API → logs → curation → private memory → context → retrieval loop; answer returns through API.
**Validation:** PDF verified exactly one page and rendered for visual inspection. SVG rendered with Sharp and visually checked; routed memory arrows away from Oracle icon and lane heading. Brief distinguishes context adaptation from training, user statements from scientific evidence, and proposals from executed actions. Reserve-search policy remains open. No application, database, model, Asana or deployment changes. Local files await Lior's publication.


## 2026-10-26 12:57 UTC · Codex / Advisory · Render connected; missing key on separate service confirmed
**Follow-up:** Lior selected Connect Render. Integration appeared installed and then exposed Render tools; workspace My Workspace inspected read-only.
**Identity:** Original production MeatCODE `srv-d96ftplaeets73da7vng` -> meatcode-oracle.onrender.com; staging dev-meatCODE `srv-d9ghriu1a83c73dr8lj0` -> meatcode.onrender.com; new separate meatcode-oracle `srv-dbf5eb5g1s2s73ei0td0` -> meatcode-oracle-0o99.onrender.com, created Oct25, main, Starter, Oregon. Same workspace/region, no new service needed. Individual creator unconfirmed.
**Exact cause:** New service deployment dep-dbfg01rbc2fs73959200 builds successfully, then exits status1 with ERROR: ANTHROPIC_API_KEY is not set (Oct26 07:24:31UTC). Same commit6394c039749a is live on original production. Latest four returned new-service deployments failed. No credential values or environment contents fetched.
**Action:** Updated `platform_docs/YOCHAI_DEPLOYMENT_DIAGNOSIS.md` to replace the previous access blocker/hypotheses with confirmed identities, scoped log evidence and repair steps. Retained unactivated YAML as reference only: do not create another duplicate. Provision intended key, verify non-prod database/site gate, redeploy only this resource; independent branch/env must remain consistent with its managing Blueprint.
**Boundary:** No service, environment, credential, branch, billing, code, Git or deployment mutation. Activation awaits the chosen model credential; no secret supplied/copied. Local documentation needs normal publication.


## 2026-10-26 12:45 UTC · Codex / Advisory · Expanded architecture and validation working document
**Request:** Expand the supplied clean-arrows architecture, especially local Qwen M1 and human-labelled learning for M2; user will provide further requirements.
**Delivered:** `platform_docs/ARCHITECTURE_EXPANDED_VALIDATION.md` v0.1 with ingestion, candidate/evidence contract, human/rules/model validation, labelled-data learning loop, staged automation, canonical publication and retrieval. Three Mermaid diagrams and recommendations for visual expansion. Existing image preserved.
**Accuracy:** Separates user decisions from proposed details and historical implementation. Distinguishes extraction fidelity from scientific evidence quality; feedback storage from explicit training; model confidence from measured correctness; approved evidence from truth. Official GROBID, LightRAG and TRL sources checked. No new model/hardware capability claims or fixed readiness thresholds.
**Verification:** Inspected document structure and source references; diagrams provided as editable Mermaid source, not rendered previews. No training, ingestion, application code, database, Asana, Git or deployment actions.
**Next:** Refine first claim-review rubric from Lior’s further explanation. Local documentation awaits Lior’s normal publication flow.


## 2026-10-26 12:42 UTC · Codex / Advisory · Yochai Render failure investigation and isolated sandbox proposal
**Request:** Investigate the failed deploy shown in Render and preserve a separate service for Yochai, with existing-server deployment only as fallback.
**Verified:** Screenshot resource is named meatcode-oracle under a main-linked Blueprint; identity/URL is not visible. Production version endpoint responds on main/6394c039749a. Remote GitHub main Blueprint still defines the production service, APP_ENV=prod; only main/dev returned in branch search. Remote main includes Yochai's newer Science/Ecosystem work and differs from the local checkout; no synchronization/overwrite attempted. Inspected remote requirements and startup configuration; no exact failure established without Render logs.
**Access:** Render plugin discovered but not connected; browser session reached sign-in. Offered integration and asked for it or the service URL plus first deploy error. No private logs, service ID, failed SHA or dashboard environment inspected.
**Deliverables:** `platform_docs/YOCHAI_DEPLOYMENT_DIAGNOSIS.md` with evidence, uncertainties, error-to-action guide, independent-service setup, future API connection and staging fallback; `platform_docs/deployment_templates/render.yochai.example.yaml` with distinct name, explicit uncreated branch placeholder, dev env, root build/start commands and unset secret values. YAML parsed; branch/secret placeholders checked. File is outside root Blueprint, review-only, not activated.
**Recommendation:** Independent service/branch + dedicated Neon branch/role and model credential. Same workspace/region permits private networking, but free web services cannot receive private traffic; otherwise authenticated HTTPS across workspaces. No need to move Yochai into production to solve a failed deploy.
**Safety/next:** No source/runtime code, production Blueprint, Git/branch, permission, credentials, schema, deployment or billing changed. Exact remediation awaits service identity and first failed log line. Local docs need normal publication after review.


## 2026-10-26 12:33 UTC · Codex / Advisory · Current system reference pack and actual LightRAG screenshot
**Request:** Gather the one-pager, platform/repository context, key folders, schema and architecture, including a screenshot of the existing LightRAG graph.
**Deliverables:** `platform_docs/reference_pack_2026-10-26/`: 1-page PDF + editable Markdown; 3-page PDF with current architecture, real graph screenshot and simplified schema map; PNG visuals; complete production/dev schema metadata in JSON/Markdown; reading-order guide and HTML landing page; selected original documents, migration SQL, collaborator 2-pager and WUR deck. ZIP: `platform_docs/MeatCODE-System-Reference-Pack-2026-10-26.zip`.
**Current evidence:** Public production version reports main/6394c039749a, claude-sonnet-4-6, password gate on. Read-only Neon transactions: production 49 base tables/16 views, dev 56/16; both 818 source rows, 799 molecule rows, 3,129 experts, 45 claims, 3,650 properties, 23 source-molecule links; experiments/processes empty. Dev graph projection retains 3 docs/194 chunks/3,418 entities/4,164 relations/7,582 embeddings/8,932 evidence links. Local GraphML is a newer snapshot: 5,101 nodes/6,240 undirected edges. Actual LightRAG screenshot displays 1,000 nodes/1,718 edges at depth 3. Opened existing local LightRAG v1.5.7/0344 to capture it; no model query or ingestion.
**Accuracy boundaries:** Historical source docs kept intact; current guide flags stale production/version facts, old Oracle cutoff descriptions, target Qwen/M2/GPT vs configured Claude, older collaborator collection estimate vs admitted rows, and missing baseline SQL references. No claim that full target curation, benchmark or production graph retrieval is verified. Older credential failure not retested.
**Validation:** All four PDF pages rendered and visually inspected, one-pager confirmed exactly one page; architecture return arrows and graph-page layout corrected. All HTML local links resolved; manifest hashes and ZIP integrity verified; text files checked for credential/connection-string patterns. No environment files, raw publisher PDFs, full-text chunks or API keys packed.
**Safety/next:** No data/schema, source documents, Git or deployment changed. Docker remained stopped. New repo documentation remains local for Lior's normal publication flow. Pack is internal context, not a public release.


## 2026-10-20 21:33 UTC · Codex / Data · Scanned chapter OCR repair for GROBID
**Request:** Diagnose the supplied GROBID PDF annotation HTTP 500 screenshot.
**Cause:** Server logs show `[NO_BLOCKS] PDF parsing resulted in empty content`. Located Downloads `Meat Flavour - NAMQ2.pdf`; all 41 pages have zero extractable text, unencrypted, with embedded page images. Native MCP health check succeeds; service remains healthy. Official GROBID FAQ confirms OCR is required for image-only PDFs.
**Change:** Created a separate searchable derivative using local macOS Vision OCR and an invisible text overlay. Original preserved. OCR JSON, searchable PDF, TEI, scientific body text, annotation JSON and verification report retained in ignored `data/grobid/ocr/`; searchable copy also saved beside the original in Downloads. Temporary processing scripts under `/private/tmp`. No cloud OCR or model call, ingestion or database write.
**Validation:** All 41 derivative pages contain text (140,249 total extracted characters). Raster comparison on pages 1/21/41 matches original exactly. GROBID full-text endpoint HTTP 200 in 17.30s, well-formed TEI with 91 body paragraphs/132 references, 90,904-character scientific body; reference-annotation endpoint HTTP 200 in 12.61s with valid JSON. These are operational checks; OCR accuracy and scientific interpretation remain unreviewed.
**Next:** Select `Meat Flavour - NAMQ2 - searchable.pdf` using Change in GROBID. Setup code unchanged; documentation updates remain local pending normal publication.


## 2026-10-20 21:19 UTC · Codex / Data + Full-Stack · GROBID connected to Docker MCP gateway
**Request:** Open the newly added MCP server and connect GROBID.
**Discovery:** Codex `MCP_DOCKER` already runs `docker mcp gateway run --profile meatcode`; profile initially contained Playwright. GROBID HTTP backend remained healthy on localhost:8070.
**Change:** Built local `meatcode/grobid-mcp:0.1.0` using official Python MCP SDK 1.26.0, registered trusted local catalog entry in the existing profile, and preserved Playwright. Adapter exposes `grobid_status`, `grobid_list_pdfs`, `grobid_parse_pdf`; calls local GROBID through host.docker.internal. Read-only input bind is restricted to `/Users/lior/LightRAG/inputs`; writable bind to this repo's `data/grobid/mcp`. Codex configuration backed up, narrowly updated with exact bind allowlists and startup timeout minimum 90s. No API keys, database credentials or Docker socket mounted into the adapter.
**Validation:** Five unit tests passed (path/format boundaries, scientific body isolation, configuration preservation/idempotence). Real stdio JSON-RPC initialization, tool discovery and all three tool calls passed through Docker MCP Gateway. Existing PDF parsed: 96,780-byte valid TEI XML, 26 body paragraphs, 62 bibliography entries, 22,096 scientific-body characters. Host output files separately verified. Initial discovery failure from the gateway's read-only bind policy was resolved with an exact input allowlist. Final profile verified as Playwright + GROBID.
**Files:** New `pipeline/grobid/mcp/` adapter, Dockerfile, catalog YAML, narrow configuration script, protocol verification script, tests and README; parent GROBID README updated. Ignored output: `data/grobid/mcp/` and `data/grobid/mcp-gateway-verification.json`. Local settings: `~/.codex/config.toml`, timestamped backups, `~/.docker/mcp/catalogs/meatcode/grobid-server.yaml`, Docker MCP profile.
**Safety/next:** No Neon/LightRAG write, paid model call, Git or deployment. Cleaned text needs scientific review before ingestion. Current chat tool inventory has not refreshed: reload MCP connection or restart Codex to use the new tools natively. Local repository setup files still need Lior's usual publication process.


## 2026-10-20 21:03 UTC · Codex / Full-Stack · Local Docker GROBID connected and verified; MCP options checked
**Request:** Download GROBID and connect via Docker; follow-up asked whether Docker can connect through MCP.
**Discovery:** Docker 29.7.2 and MCP Toolkit CLI v0.43.3 already installed. Existing image `grobid/grobid:0.8.2` (amd64, 27GB) and two recently started unexposed containers (`blissful_raman`, `suspicious_leakey`). Reused the image rather than downloading/upgrading another full model bundle.
**Change:** Preserved both old containers, stopped their duplicate processes, and started one named `meatcode-grobid` through a pinned Compose definition. API port binds 127.0.0.1:8070; init, restart-unless-stopped, health check, 4GiB limit and two CPUs configured. Apple Silicon uses amd64 emulation. No host PDFs/credentials mounted.
**Validation:** Compose config and launcher shell syntax passed. Container healthy; API `/api/isalive` true and `/api/version` 0.8.2/a91ee48. Parsed one pre-existing local PDF through `/api/processFulltextDocument` with header/citation consolidation disabled: HTTP 200, 96,780-byte well-formed TEI, 26 body paragraphs and 62 reference entries, 27.64s. No OOM/restart. Output retained only in ignored `data/grobid/`; no LightRAG ingest or Neon writes.
**Files:** New `pipeline/grobid/compose.yaml`, `pipeline/grobid/README.md`, executable `Release Center/start-grobid.command`; local smoke TEI and verification JSON; PROJECT_STATE update.
**MCP:** Official Docker/OpenAI documentation checked. Docker MCP Gateway can connect selected server profiles to Codex; it does not automatically expose GROBID or arbitrary Docker containers. Available plugin search did not return a direct Docker plugin. No MCP profile/client configuration was changed. Existing GROBID is connected through its normal local HTTP API.
**Safety/next:** No original PDF, image, credentials, Neon, LightRAG, production service, Git or deployment changed. Re-run the launcher to start after stopping Docker. Lior publishes repository setup files through the existing dev release process.


## 2026-10-20 20:54 UTC · Codex / Advisory · LightRAG curation and scaling proposal
**Request:** Explore how to curate and scale the LightRAG knowledge graph while preserving useful connections between papers.
**Evidence:** Read current project architecture, demo implementation, importer, relational graph/vector adapter and benchmark protocol; inspected upstream LightRAG and pgvector primary documentation/source. Read-only audit of local `rag_storage` shows 4 processed/1 failed status records, 206 chunks, 3,759 nodes, 4,531 undirected edges, 353 components, 157 isolates, and 94 nodes/2 edges with evidence in multiple documents. Of 1,687 person nodes, evidence touches 141 chunks; 122 contain bibliography XML markers. Bibliography-marker chunks total 124; 193 chunks contain XML-like markup. Source files hash-stable during follow-up audit. Figures are not a live Neon refresh; installed LightRAG/model revision remains unknown.
**Judgment:** First address bibliography/XML leakage and identity reuse; retain separate canonical assertions with direction, conditions, evidence and review state. Upstream undirected merging and local sorted-endpoint import cannot alone express multiple distinct scientific predicates. Native PGGraphStorage uses AGE and is distinct from the implemented Neon relational graph. Propose a same-corpus clean-input experiment, a stratified audit, and staged ten/100/1,000-paper evaluation using useful-connection accuracy and bounded retrieval, not node count as success.
**Files:** Added `platform_docs/LIGHTRAG_CURATION_AND_SCALING.md`; added dated local-audit note in PROJECT_STATE. All proposals labelled; no acceptance, scientific correctness or scale capacity claimed.
**Safety:** No code, extraction workspace, graph, schema, Neon, Asana, mail, credentials, model calls, Git or deployment changed. The removed relevance-score cutoff was not restored.
**Next:** Lior selects the priority discovery task; implement the clean-TEI comparison and canonical identity rules in the appropriate Data/RAG lanes. Documentation is local pending Lior's usual publication process.


## 2026-10-18 11:57 UTC · Codex / Design · Cleaned architecture arrows and handwritten annotations
**Request:** Clean the arrows in the attached `/Users/lior/Downloads/download.png`.
**Change:** Used built-in ImageGen editing to remove black handwritten arrows, notes, boxes and marks; standardize colored connectors/arrowheads; preserve components and printed labels. A second pass corrected backwards arrowheads at GROBID, Qwen and the artifact vault and restored the M2 footer item. Output visually inspected. Original attachment preserved.
**Files:** `platform_docs/diagrams/MeatCODE-Architecture-Clean-Arrows.png`; identical downloaded copy `/Users/lior/Downloads/MeatCODE-Architecture-Clean-Arrows.png`. No backend, database or architecture-policy change.


## 2026-10-18 11:48 UTC · Codex / Design · Downloadable 8K architecture picture
**Request:** Create a high-quality picture file and download it.
**Result:** Rendered the existing vector diagram as `platform_docs/diagrams/MeatCODE-Architecture-8K.png` (7680×4320, PNG, 300-DPI metadata), then saved an identical copy to `/Users/lior/Downloads/MeatCODE-Architecture-8K.png` using approved filesystem access. No diagram content or infrastructure changed.


## 2026-10-18 10:14 UTC · Codex / Data-RAG-Design · Live LightRAG→Neon pgvector demo and minimal process design
**User direction:** Remove the Oracle’s provisional relevance cutoff; import the completed LightRAG graph and embeddings into Neon for a demo. Continue working. Prioritize architecture/process design (explicit clarification). Keep Claude configured; Lior will repair credentials.
**Live change:** Applied additive migration `0015_lightrag_demo_pgvector.sql` to Neon dev, enabled pgvector, and imported batch `lightrag-0fea952f5db82becdc87501f` in a verified transaction. Counts: 3 documents, 194 metadata-only chunks, 3,418 entities, 4,164 relations, 7,582 original 1,024-D embeddings and 8,932 provenance links. Exact DOI/source mapping 275/833/857. Every graph/vector/evidence reference reconciled; compressed Float16 vectors decoded and checked. Original source/molecule/claim tables untouched. Rerun returned `verified_existing`, unchanged counts.
**Serving:** Removed `ORACLE_MIN_RELEVANCE` and score predicate from local server/eval runners; updated Papers browser eligibility and obsolete score lenses. Added `server/lightrag_retrieval.py`, dev status/search endpoints, graph adapter behind `ORACLE_GRAPH_DEMO`, bounded derived evidence, model-space compatibility test and explicit lexical fallback, real source IDs, retrieval SSE trace and strict graph-demo answer instructions. Production does not enable the demo adapter. Server running locally at port 8000 against dev.
**Verification:** Live health/db check passed. Semantic question “How does protein binding affect flavor release?” returned `vector_graph`, 15 evidence items, source 275, no embedding issue; observed first-search elapsed 2.43s. `/api/ask` retrieval passed (725ms), but the configured Anthropic key returned 401 invalid x-api-key. A different LightRAG credential also failed a small check. No credential exposed/modified; user chose to repair Claude credentials instead of using installed Qwen. No successful generated answer or comparative benchmark is claimed.
**Approval history:** Initial elevated service check failed because automatic approval review hit an account usage limit. Later import/check requests through the same required route succeeded; no alternate route/bypass used. The approval limitation is resolved; answer authentication is the remaining blocker.
**Design:** Latest Architecture chat’s icon-led/minimal guidance followed. New `meatcode-rag-demo-overview.svg/.png` has two lanes, named arrows, proper model→server→Oracle return, current import status and Claude-key marker, no component-card borders or benchmark panel. Detailed `meatcode-rag-demo-flow.svg/.png` and standalone interactive `.html` provide optional drill-down/benchmark view. Reused existing project icons; render inspected. Browser automation runtime unavailable, so no click-level browser QA claimed; JS syntax checks passed.
**Files:** New migration, importer, retrieval module, 8 extra regression tests, `draw_demo_architecture.py`, `draw_demo_overview.py`, `Release Center/demo-lightrag.command`, implementation/arrow/self-service record; edited server, Papers browser backend/UI, both eval runners, benchmark capture/protocol and PROJECT_STATE. Ignored local run artifacts contain import/search/answer-attempt reports, model digest observation and verification summary. No raw full-text upload.
**Validation:** 13 unit tests pass; Python compilation, HTML script syntax, SVG XML parse, shell syntax and actual importer/idempotency/semantic API checks pass. No new extraction or model download. PostgreSQL schema changes were additive and transactional.
**Next:** Lior repairs the intended Anthropic key and restarts the local server; verify one successful cited answer. Then run the reviewed controlled benchmark. Publish local code through the established dev release process. No production schema/data/deploy, Asana/Gmail write, Git command or answer-provider switch.


## 2026-10-18 09:53 UTC · Codex / Advisory · Architecture infographic simplified and corrected
**Why:** Lior reported icon/text collisions, excessive copy, card-heavy borders, and an unwanted benchmark panel. He also clarified that the protected artifact vault should be identified as Neon storage.
**Changed:** Rebuilt the SVG as an icon-led 16:9 overview with no component-card borders, substantially shorter labels, no benchmark/scale panel, and three visually distinct connector types. Re-routed every connector away from icons, titles, and subtitles. The protected artifact vault now says `Neon storage`; the canonical store says `Neon Postgres`.
**Architecture record:** Updated `platform_docs/ENGINEERED_RAG_ARCHITECTURE.md` and `platform_docs/DECISIONS.md` to record the Neon-vault placement and mark the earlier advisory local-vault recommendation superseded in that respect. The benchmark remains a separate engineering plan, deliberately omitted from the overview visual.
**Validation:** SVG is well-formed XML; PNG rendered and inspected at 1920×1080 after collision fixes. No text extends beyond an object because objects are now icon-led rather than bordered cards.
**Caveat:** Neon storage of exact or publisher-controlled passages still needs explicit rights, retention, access, backup, and deletion approval.
**Safety:** No application code, model, Neon data, schema, deployment, Asana task, Git, release command, or external system changed.


## 2026-10-18 09:47 UTC · Codex / Algorithm-RAG · Benchmark protocol and executable capture foundation
**Why:** Lior requested a LightRAG→Neon→pgvector→Oracle benchmark against direct GPT/Claude and asked to use the active Architecture chat.
**Context checked:** Canonical repository guides/status, current Oracle retrieval/SSE code and prior evaluations; latest completed Architecture chat and new engineered-RAG specification; live Asana benchmark task 1219613997167139 (protocol due 18 October); LightRAG workspace supplied by Lior; read-only Neon dev metadata/source queries.
**Finding:** LightRAG contains 3 processed / 3 failed document records, 194 chunks, 3,418 nodes, 4,164 edges and 1,024-dimensional vector files. All graph chunk references resolve to processed documents in the inspected snapshot. Parsed DOI exact matches establish sources 275/833/857, with relevance 55/32/38: all excluded by current Oracle ≥60 gate. Source 275 has a parser title error (journal in titleStmt). Neon dev has no vector extension; source counts 818 total / 319 relevance-eligible. No reachable local LightRAG OpenAPI response from this session.
**Files:** New `analysis/rag_eval/PROTOCOL.md`, `benchmark.py`, `test_benchmark.py`; updated PROJECT_STATE. Ignored local `data/benchmarks/2026-10-18-pilot/` contains hashed inventory, frozen eight-question smoke packet, control prompt manifest, gold/scoring templates and verified DOI-mapping sidecar. No raw text copied into that packet.
**Implemented:** Standard-library inventory/prepare commands and real `/api/ask` SSE capture with frozen-question verification, seeded repeated order, server version, answer/source/timing records, error retention, credential handling through environment and termination at done on keep-alive streams. No copied retrieval implementation. Protocol separates controlled vector/graph/model ablations from current full-corpus product reference, and ingestion precision/recall from answer quality.
**Validation:** Five unit tests pass (SSE multiline/unknown events, keep-alive done, truncated-stream failure, failed/dangling provenance detection, changed-packet rejection before network); Python compilation passes. Local packet prepared successfully. No comparative score or superiority claim.
**Limits/next:** Select shared relevance-eligible corpus and reviewed gold; pin installed LightRAG/model revisions; implement reviewed candidate import/pgvector migration and trace instrumentation, then direct/vector/graph generation adapters and blinded evaluation. Existing Oracle cannot prove retrieval success or expose exact context/usage, so missing metrics stay unknown. Proposed gates require adoption before held-out testing. Lior publishes through the normal dev release flow.
**Safety:** Read-only external checks only. No Neon writes, schema changes, workspace changes, model calls, Asana/Gmail writes, Git or deployment commands. No credentials printed.


## 2026-10-18 09:43 UTC · Codex / Advisory · Three-model engineered RAG architecture visualized
**Why:** Lior supplied a hand-drawn architecture and selected three pilot roles: local Qwen extraction, local custom validation/curation, and cloud GPT reasoning. He asked for every process and arrow to become understandable in a minimal vector infographic.
**Decision recorded:** M1 proposes entities/relationships/claims with provenance; M2 independently checks candidates plus deterministic rules and admits approved records; M3 reasons only over retrieved approved evidence. Neon remains authoritative; FTS, embeddings/pgvector, and graph views are rebuildable projections. A controlled benchmark against the baseline gates any later cloud scale-up.
**Files:** New `platform_docs/ENGINEERED_RAG_ARCHITECTURE.md`; new editable `platform_docs/diagrams/meatcode-engineered-rag-architecture.svg` and shareable PNG preview; corresponding decision row added to `platform_docs/DECISIONS.md`; repo-status note added to `PROJECT_STATE.md`.
**Design correction:** the extractor does not write directly into the graph or production database. Candidate knowledge passes validation, provenance, rights, and human-review gates first. Benchmarking is visually separated from runtime so it cannot be mistaken for production data flow.
**Validation:** SVG is well-formed XML and was rendered/visually inspected at 1920×1080. Arrow colors separately encode data/knowledge, query/answer, and review/iteration flows. The original HEIC sketch was not modified.
**Safety:** No code, model, schema, Neon data, deployment, Asana task, production data, Git, release command, or external system changed.
**Next:** Lior reviews naming and boundary choices; then the pilot owner selects exact model variants, rights classes the ten-paper corpus, defines gold evidence and thresholds, and implements the asynchronous ingestion jobs.


## 2026-10-18 08:56 UTC · Codex / Advisory · Hybrid local-cloud hosting boundary proposed
**Why:** Lior needed a meeting-ready decision on where MeatCODE's database, LLMs, graph, server, GROBID, ingestion, storage tiers, indexes, audit data, and backups should run.
**Decision:** Propose hybrid v1: Neon remains the only authoritative scientific record; Render remains the stateless serving layer; rights-sensitive PDFs, GROBID, TEI/exact passages, and restricted-text extraction remain in an encrypted local lane; hosted interactive LLMs receive only admitted or explicitly approved content; pgvector, LightRAG, Neo4j, and other retrieval/graph stores are derived projections.
**Files:** New `reports/MeatCODE local cloud architecture.md` and `platform_docs/LOCAL_CLOUD_HOSTING_DECISION.md`; proposed-position row added to `platform_docs/DECISIONS.md`; repo-not-committed note added to `PROJECT_STATE.md`.
**Status:** Proposed and awaiting Lior plus Daniel/Yochai approval; not implemented. The record includes component placement, all-local/all-cloud/hybrid tradeoffs, staged adoption, non-decisions, move triggers, and evidence gaps.
**Safety:** No Asana task, Neon data, schema, deployment, production data, or external system changed. No Git or release command run.
**Next:** Approve or revise the boundary; assign rights/review/backup owners; select and classify the 10-paper pilot; then measure extraction quality, throughput, reviewer effort, cost, and retrieval impact before moving infrastructure.


## 2026-10-17 20:42 UTC · Codex / Advisory · Data-processing procedure and architecture defined
**Why:** Lior selected the first item in today's seven-part MeatCODE decision checklist and asked for a concrete deliverable based on the existing project.
**Decision:** Recommend a governed batch pipeline: Neon stays the only production system of record; full text is processed in a controlled local vault with GROBID; claim and numeric extraction run separately; deterministic identity resolution, independent checking, and mechanical validation gate every admitted record; only derived facts plus provenance enter Neon; FTS remains the measured retrieval baseline behind an adapter; vector and graph systems may consume approved projections but are not authorities.
**Files:** New `platform_docs/DATA_PROCESSING_ARCHITECTURE.md`; proposed position added to `platform_docs/DECISIONS.md`; local-work status added to `PROJECT_STATE.md`.
**Evidence gaps:** publisher/hosted-model rights, the exact 10-paper pilot set and access classes, complete live contracts for experiment/process tables, gold annotations and reviewer, measured GROBID table/OCR quality, extraction-model choice, source-vault retention/encryption, and batch-granular write-back/rollback.
**Safety:** No code, schema, Neon data, deployment, Asana task, or external system changed. No Git or release command run.
**Next:** Lior accepts or revises the architecture; then the Data and Algorithm lanes implement and adjudicate the 10-paper pilot against the documented acceptance gates.


## 2026-10-17 12:29 UTC · Codex / Advisory · Folder review and existing GitHub repository confirmed
**Why:** Lior requested understanding of the MeatCODE folder and its GitHub connection; then explicitly selected the existing `Bokipr0/meatCODE` repository.
**Reviewed:** Folder inventory, canonical operating/context documents, systems map and dated snapshot, product/scientific strategy references, code entry points, release scripts, local Git status and ignore rules. Not an exhaustive reading of binaries or historical logs; no external-system refresh or Git-history secret scan.
**Findings:** Existing `origin` already targets `https://github.com/Bokipr0/meatCODE.git`; checkout is `dev` tracking `origin/dev`, HEAD `881f3a1`. October handoff work remains modified/untracked. Secrets and local data are ignored. README quick-start contains a removed backend path. Preserve the documented dev/staging and main/production flow.
**Files:** New `platform_docs/GITHUB_READINESS.md`; added dated local-review note to `PROJECT_STATE.md`. No product code, credentials, remotes, commits, pushes or deployments changed.
**Next:** Review and publish intended local changes to the existing repository through the established dev workflow. Live-system claims remain dated 2026-10-11.


## 2026-10-11 (evening) · Advisory · Verified context rebuild from Gmail + Asana + prod + Neon, and the daily sync loop
**Why:** Lior asked for the context to be true as of today, validated, and kept true daily from Gmail and Asana.
**Ground truth pulled (read-only):** Asana — all 113 tasks + Oct 1 status + 9 overdue subtasks · Gmail — ~20 MeatCODE threads, Aug–Oct (digest via subagent) · Wispr Flow — **no meetings recorded since 2026-08-01** · production `/api/version` + `/api/health` · git refs (read-only) · live Neon.
**Biggest correction:** "B1 — deploy the backlog" was listed as the critical path in every doc, but production already runs `prod-20260921-1717` (c563d16). Only two flag-gated commits (Backups button 09-21, Papers browser 10-05) are dev-only. **B2 verified still open:** 4 quarantined sources (252, 308, 341, 380) still score 62–75; audit loop idle since 2026-07-08.
**Files:** `PROJECT_STATE.md` rewritten (373 → ~100 lines, every status tagged live/dev/flag/repo, old version archived at `docs/archive/PROJECT_STATE_until_2026-10-11.md`) · NEW `platform_docs/DECISIONS.md` (incl. 2026-07-20 superseding the 07-08 refusal contract) · NEW `platform_docs/PEOPLE.md` · NEW `platform_docs/ASANA_SNAPSHOT.md` (overdue incl. subtasks; Lior's 19 tasks with evidence + suggested status — NOT applied to Asana) · NEW `docs/meetings/2026-09-to-10_record-from-email.md` · `START_HERE.md` §3 re-verified · STALE banners + B1 row fixed in `MVP_BOARD.md`; banner on `TEAM_BROADCAST.md` · snapshot script now checks what's live (prod commit vs dev), the B2 count and the last audit date; route list deduped and labelled as dev checkout; log date fixed · memory seed + setup smoke tests updated.
**Daily loop:** NEW skill `meatcode-daily-sync` (saved to Lior's account + source in `orchestration/skills/`), setup in `orchestration/DAILY_SYNC_SETUP.md`. Creating scheduled tasks from chat is no longer possible — Lior creates it in the sidebar (cloud task; reaches the folder only while the desktop app is open).
**Validation:** independent auditor re-checked prod, git, Neon, Asana and 3 Gmail claims — all PASS, 8.5/10; its 5 findings (subtask counts, one over-stated "decided" row, MVP_BOARD B1 body, snapshot log date, route list) were fixed.
**Not done, deliberately:** nothing written to Asana or Gmail. Lior applies Asana status changes himself.


## 2026-10-11 · Advisory · Handoff pass — the folder now onboards any new Claude account or agent on its own
**Why:** Lior is moving MeatCODE to a Team/Enterprise Claude account and wants every system, the agent engineering and the project progress readable from markdown, near plug-and-play.
**New:** `START_HERE.md` (single entry point + reading order) · `platform_docs/SYSTEMS_MAP.md` (folder, GitHub, Neon, Render, release loop, Asana — verified live via connector: project 1215201551726181, Phase 2, Oct 1 status — Anthropic, "never" rules) · `platform_docs/SYSTEM_SNAPSHOT.md` (GENERATED from live Neon prod+dev, git refs, render.yaml, features.json, server routes; no secrets) · `orchestration/build_system_snapshot.py` + `Release Center/refresh-handoff.command` (one click: regenerate snapshot + pack skills into `data/migration_kit/1_skills/`) · `orchestration/skills/` (8 agent skills now versioned in git — previously only inside one Claude account) · `orchestration/NEW_ACCOUNT_SETUP.md` (6 steps, ~30 min, with a 4-question smoke test) · `orchestration/ACCOUNT_MEMORY_SEED.md`.
**Fixed contradictions** found by two cold-read tests (fresh agent, docs only; 6.5/10 → 7/10, then remaining issues fixed): parent `Claude Database/CLAUDE.md` shrunk to a correct redirect (old text kept as `CLAUDE.legacy-2026-06.md`); `CLAUDE.md` — reading order aligned, `dev` branch rule (was "work on main"), removed dead `db/connect.py` / `run_oracle.command` refs, removed "pull/commit/push" agent instructions, Neon-network note, phase refreshed; `ROLES.md` + `orchestration/charters/{advisory,data-qa,dispatcher}.md` — agents no longer told to commit/push or run deploy scripts.
**Verified:** all relative links resolve; secret scan clean on every new/changed file; snapshot regenerates against both Neon branches.
**Still stale (not touched, owner = Coordinator):** `MVP_BOARD.md` + `TEAM_BROADCAST.md` (1 Sep, end-of-August framing); `PROJECT_STATE.md` is 373 lines and needs a trim. START_HERE says Asana wins on priorities meanwhile.
**Next:** Lior runs `refresh-handoff.command`, then `deploy-dev.command` so GitHub carries it.


2026-11-04 · Ecosystem company and NGO requests now search public.organizations through one small Haiku semantic-matching call, with database ID/evidence validation and hard sector/country/region/count filters. Organization cards link to public websites; Industry/NGO controls refresh the organization search. Added 75 sourced organizations (61 companies, 14 associations/NGOs) to dev and production, plus documented capabilities on five existing flavour companies. Each database now has 112 organizations. Ten backend checks and a browser fixture for organization cards and sector refinement passed.
