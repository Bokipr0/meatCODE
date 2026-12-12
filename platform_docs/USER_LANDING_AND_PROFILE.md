# Sign-up pop-up, personal card + profile, and the new UI

_Last updated: 2026-12-03 22:20 UTC · Claude (Fable 5.2) · organisation and role mandatory at sign-up; per-person audit; demo profile card switch; process map starts hidden (built and tested locally, not verified on staging)_

Three independent switches in the Release Center. Each can be turned on or off without the others.

| Switch | What it does when ON | When OFF |
| --- | --- | --- |
| `user_landing` | On entering MeatCODE a pop-up asks the person to create an account (email, password, password again) or sign in. Until then the platform's API answers `401 sign_in_required`. | No pop-up, no gate. |
| `user_profile` | An initials button at the right of the top bar opens a personal card (name, email, role, organisation, member since, sign out). "Profile" opens a dialog to edit name, organisation and role and to change the password. Signed-out people see a "Sign in" button. | No button, no card. |
| `ui_refresh` | The new look from the design prototype on every screen and in the Science, Ecosystem and Graph Oracle modules. | **Rollback:** the previous UI, at once. The old styles are never removed; the new look is one extra stylesheet scoped under `body.ff-ui_refresh`. |

The older `user_accounts` switch (the `/welcome` page and Claude linking) is unchanged and separate.

## Where credentials are stored

Neon project `holy-mode-78356834`, branch **`user-accounts`** (`br-dawn-wind-alpwsurl`), created from `dev` on 2026-12-03. Two databases, schema applied, both empty:

- `accounts_dev` for staging
- `accounts_prod` for production (not connected to anything)

Tables: `app_users`, `app_sessions`, `claude_connections`, `app_usage_log` (migrations 0031 to 0035, plus `0041_user_profile_fields.sql` for organisation and role). Passwords are stored only as scrypt hashes and session tokens only as SHA-256 hashes; no password is ever stored or logged in readable form.

The server uses this database when the environment variable `ACCOUNTS_DATABASE_URL` is set. Without it, accounts fall back to the main `DATABASE_URL`, as before.

## Turning it on (staging)

1. In the Neon console, open branch `user-accounts`, database `accounts_dev`, copy the connection string.
2. In Render, service `dev-meatCODE`, Environment: add `ACCOUNTS_DATABASE_URL` with that string and save (Render redeploys). Lior does this himself; an agent never handles the string.
3. In the Release Center switch on `user_profile` first, check the initials button, then `user_landing`.
4. `ui_refresh` can be switched on or off at any time, independently.

Do step 2 before step 3. If `user_landing` is switched on first, accounts are created in the main dev database instead of the dedicated branch.

## Who can register

- **Staging:** anyone who has already passed the shared site password can create an account, no invitation needed. The browser is asked for the site password once more on the first sign-up request if it has not sent it.
- **Production:** open sign-up never applies. Sign-up stays by invitation (`SIGNUP_MODE` / `SIGNUP_INVITE_CODE`), and the switch is OFF.

Rules: a valid email, a password of at least 10 characters, typed twice and matching, plus **organisation and role (both mandatory** when `user_landing` is on; the server refuses a registration without them). Changing the password needs the current one and signs out the person's other devices.

## Auditing one person

Everything a registered person does under their account is kept in the accounts database and can be read per person:

- **Sessions:** `app_sessions` (open sign-ins: started, expires, browser).
- **Account events:** `app_audit_log` (migration `0042_app_audit_log.sql`, applied to `accounts_dev` and `accounts_prod` on 2026-12-03): registered, signed in, signed out, profile updated, password changed, audit opened. No password, token or IP address is stored; `session_ref` is a short id that ties events and questions to the same sign-in.
- **Questions and answers:** `app_usage_log`. From this version a signed-in person's Oracle questions are logged even when the answer runs on the team key (`billed_to = shared`), and each Graph Oracle question is logged with its text (`kind = graph_turn`). People who use the site with the shared password only, without an account, are not logged here.

**Where to look:** `/app/internal/user-audit.html` (also linked as "User audit" in the personal card). It lists everyone registered; choosing a person shows their details, open sessions, account events and questions grouped by session. Opening it is itself recorded.

**Who can open it:** only signed-in people whose email is listed in the environment variable `AUDIT_ADMIN_EMAILS` (comma separated) on that service. Unset means nobody; everyone else gets "not found". Set it in Render (`dev-meatCODE`), then sign in with that email.

The sign-up pop-up tells people that their sessions, questions and answers are saved with their account and can be reviewed by the MeatCODE team.

## Other switches and behaviour added with this

- `sidebar_profile_card` (dev OFF, prod ON): the hard-coded sample person at the bottom of the left sidebar. Off hides it, with no flash while the page loads.
- The process map (Oracle side panel and the Graph Oracle rail) starts hidden on every landing. A "Process map" tab at the right edge opens it; Hide / × closes it. The choice is not remembered between visits.
- Claude linking: a refusal now reads "Claude linking isn't working on this site yet…" instead of suggesting a request was sent to the team. Nothing on the MeatCODE side approves or holds a link request; see `CLAUDE_LINKED_BILLING_SETUP.md`, Open risk 1.

## Chats belong to each person

Oracle chats (pinned and history) live only in the person's own browser, never on the server. From 2026-12-03 the store is per signed-in person (`mc_oracle_history_v1:u<id>`), there are no sample chats, and a new person starts on a blank rail. Two people sharing one browser do not see each other's chats. A browser that already held chats hands them once to the first person who signs in there. Graph Oracle conversations follow the same rule (per tab, per person). Because chats live in the browser, they do not follow a person to another device.

## Known limits

- No email verification and no "forgot password" email yet. A person who forgets the password needs an admin to reset it.
- Switching `user_landing` on locks everyone on that site until they register, the team included.
- Test accounts that already exist in the main dev database are not copied to the new branch.
- With `ui_refresh` on, the DEV and DEMO badges in the top bar can occasionally swap order (an older timing issue between two scripts); the new look has no BETA pill; the Papers screen and smaller scenes get the new colours and top bar only.

## Files

Server: `server/meatcode_server.py` (gate, `/api/account/me|signup|login|logout|profile|password`), `server/user_accounts.py`. Browser: `app/assets/user-landing.js`, `app/assets/user-profile.js`, `app/assets/ui-refresh.css`, `app/assets/ui-refresh.js`. Audit: `app/internal/user-audit.html`, `GET /api/admin/audit/users`, `GET /api/admin/audit/user?id=`. Tests: `tests/test_user_landing_profile.py`, `tests/test_accounts_server.py`, `tests/test_user_accounts.py`, `tests/test_ui_refresh.py`.
