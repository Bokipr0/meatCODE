# Personal memory onboarding (dev)

`user_memory` is ON for dev since 17 Dec 2026 (see below). Production remains OFF.

## Data path

The import belongs in the Neon `user-accounts` branch, database `accounts_dev`, because `public.app_users` there is the authoritative account table. It does not belong in the scientific `neondb` database. Apply `db/migrations/0047_memory_service.sql` to `accounts_dev` only.

The Render service must receive `MEMORY_DATABASE_URL` for a dedicated LOGIN role with `NOSUPERUSER NOBYPASSRLS`. The migration header lists the exact grants, including column-only `SELECT (id)` on `public.app_users` for the expiry/decay/purge loop. Do not point this variable at the accounts owner URL: the service rejects a role that bypasses RLS. The service runs expiry maintenance every five minutes; abandoned, minimized uploads are deleted at their 24-hour expiry.

## User flow

New registrations on dev go to `/onboarding/memory` when the switch is ON. The person chooses a UTF-8 `.txt`, `.md`, or `.json` export (12,000-character maximum), selects allowed memory categories, and confirms a per-import consent. On submit, the identifier-minimized file is sent to the bounded extraction model; category, fact-type, minimisation, and verbatim-source checks run before facts can be saved. Validated facts in the selected categories are committed automatically in that same submit action, and the page confirms what was added and offers a direct link to start a session. The minimized raw upload is deleted on successful commit; abandoned or failed imports expire within 24 hours. The Oracle uses an approved answer-context slice and shows “Personalized from your profile”; it never changes retrieval or removes papers. A person may skip onboarding.

Current MVP has no semantic snippet embeddings, profile editing screen, or production rollout. Sensitive data is opt-in and is only eligible for answer wording. The onboarding text explains that unselected details can still be present in the minimized file sent for extraction.

## Live on dev since 17 Dec 2026

`user_memory` is ON for dev (live switch in the dev database; the registry file still says false, and `prod` stays false).

What was done, in order:

1. **Database.** `db/migrations/0047_memory_service.sql` applied to Neon branch `user-accounts`, database `accounts_dev` (the database `ACCOUNTS_DATABASE_URL` of `dev-meatCODE` points at; checked before applying). Role `memory_service` created with SQL as `LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE`, member of no other role, with exactly the grants listed in the 0047 header. Checked as that role: no fact visible without a user set, account emails refused, deleting consent records refused.
2. **Render.** `MEMORY_DATABASE_URL` added to `dev-meatCODE` (same host and database as the accounts URL, user `memory_service`) and the service redeployed.
3. **Switch.** `user_memory` turned on for dev.
4. **Checked on the dev site** with a synthetic account (`claude-selftest-...@example.invalid`): sign-up pop-up, redirect to `/onboarding/memory`, upload of a 9-line synthetic export with four categories, "Your profile is ready" with 7 facts listed, "Start your use session" opened the Oracle signed in. In `accounts_dev` afterwards: one committed import, 7 facts, no raw upload left, no email, phone number or health wording stored.

To switch it off again: turn `user_memory` off in the Release Center on the dev site. To remove it completely: also delete `MEMORY_DATABASE_URL` on `dev-meatCODE`, and drop schema `memory_module` and role `memory_service` in `accounts_dev`.

**While the blind test of the two Oracles (`oracle_ab`) is on, answers do not use the profile.** That mode asks both engines through its own route, which does not read the profile, so "Personalized from your profile" does not appear on dev today. It appears when `oracle_ab` is off (verified locally, below).

## Verified locally on 2026-12-17 (not yet on dev)

Run against a throw-away local Postgres 17 with pgvector, holding the accounts migrations (0031 to 0035, 0041, 0042), 0047 and a `memory_service` role with exactly the grants above; synthetic `@example.invalid` accounts only.

- The 78 database and row-level-security tests that were skipped on 2026-12-16 pass (`tests.test_memory_service_pg`, `tests.test_memory_rls_isolation`).
- Browser run with the site password on, as on dev: sign-up pop-up, redirect to `/onboarding/memory`, the three form checks (no file, no category, no consent), submit, "Your profile is ready" with the saved facts listed, "Start your use session" opens the Oracle with no sign-up pop-up.
- A real extraction call saved 7 to 9 facts from a 9-line synthetic export in about 6 seconds; the email address, phone number and health line were removed and never stored; the raw upload row was gone after commit; the restricted role saw 0 facts without a user set and was refused on `app_users`.
- The first Oracle question of a person with a profile carried the `personalization` event (profile version 1); a person who skipped got none.

Known behaviour to decide on: the categories overlap in meaning. With "Terms I use" unticked, the model still saved "Uses GC-MS and GC-O daily" under "My role and goals". Every saved fact is in a ticked category and is shown on the confirmation screen, but a person cannot yet remove a single fact there.
