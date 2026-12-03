# Sign-up pop-up, personal card + profile, and the new UI

_Last updated: 2026-12-03 17:30 UTC · Claude (Fable 5.2) · first version (built and tested locally; all three switches ship OFF; not verified on staging)_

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

Rules: a valid email, a password of at least 10 characters, typed twice and matching. Changing the password needs the current one and signs out the person's other devices.

## Known limits

- No email verification and no "forgot password" email yet. A person who forgets the password needs an admin to reset it.
- Switching `user_landing` on locks everyone on that site until they register, the team included.
- Test accounts that already exist in the main dev database are not copied to the new branch.
- With `ui_refresh` on, the DEV and DEMO badges in the top bar can occasionally swap order (an older timing issue between two scripts); the new look has no BETA pill; the Papers screen and smaller scenes get the new colours and top bar only.

## Files

Server: `server/meatcode_server.py` (gate, `/api/account/me|signup|login|logout|profile|password`), `server/user_accounts.py`. Browser: `app/assets/user-landing.js`, `app/assets/user-profile.js`, `app/assets/ui-refresh.css`, `app/assets/ui-refresh.js`. Tests: `tests/test_user_landing_profile.py`, `tests/test_accounts_server.py`, `tests/test_user_accounts.py`, `tests/test_ui_refresh.py`.
