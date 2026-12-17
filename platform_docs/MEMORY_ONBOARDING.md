# Personal memory onboarding (dev)

`user_memory` stays OFF until this checklist is complete on the dev service. Production remains OFF.

## Data path

The import belongs in the Neon `user-accounts` branch, database `accounts_dev`, because `public.app_users` there is the authoritative account table. It does not belong in the scientific `neondb` database. Apply `db/migrations/0047_memory_service.sql` to `accounts_dev` only.

The Render service must receive `MEMORY_DATABASE_URL` for a dedicated LOGIN role with `NOSUPERUSER NOBYPASSRLS`. The migration header lists the exact grants, including column-only `SELECT (id)` on `public.app_users` for the expiry/decay/purge loop. Do not point this variable at the accounts owner URL: the service rejects a role that bypasses RLS. The service runs expiry maintenance every five minutes; abandoned, minimized uploads are deleted at their 24-hour expiry.

## User flow

New registrations on dev go to `/onboarding/memory` when the switch is ON. The person chooses a UTF-8 `.txt`, `.md`, or `.json` export (12,000-character maximum), selects allowed memory categories, and confirms a per-import consent. On submit, the identifier-minimized file is sent to the bounded extraction model; category, fact-type, minimisation, and verbatim-source checks run before facts can be saved. Validated facts in the selected categories are committed automatically in that same submit action, and the page confirms what was added and offers a direct link to start a session. The minimized raw upload is deleted on successful commit; abandoned or failed imports expire within 24 hours. The Oracle uses an approved answer-context slice and shows “Personalized from your profile”; it never changes retrieval or removes papers. A person may skip onboarding.

Current MVP has no semantic snippet embeddings, profile editing screen, or production rollout. Sensitive data is opt-in and is only eligible for answer wording. The onboarding text explains that unselected details can still be present in the minimized file sent for extraction.

## Enable after configuration

Three steps remain, all on the dev side. Steps 1 and 2 need access an agent session does not have by default (the accounts database and the Render environment).

**1. Database (Neon console, SQL Editor, branch `user-accounts`, database `accounts_dev`).** Run the whole of `db/migrations/0047_memory_service.sql`, then create the restricted role. Create it with SQL, not with the console's "New role" button: console roles join `neon_superuser`, bypass row-level security, and the service refuses them.

```sql
CREATE ROLE memory_service LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD '<a long random password>';
GRANT USAGE ON SCHEMA memory_module TO memory_service;
GRANT SELECT, INSERT, UPDATE ON memory_module.memory_imports TO memory_service;
GRANT SELECT, INSERT, UPDATE, DELETE ON memory_module.memory_import_raw, memory_module.memory_facts,
      memory_module.memory_profile, memory_module.memory_access_log TO memory_service;
GRANT USAGE ON SEQUENCE memory_module.memory_facts_id_seq, memory_module.memory_access_log_id_seq TO memory_service;
GRANT SELECT (id) ON public.app_users TO memory_service;
SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'memory_service';   -- expect: f, f
```

**2. Render (`dev-meatCODE`, Environment).** Add `MEMORY_DATABASE_URL`: the same host and database as `ACCOUNTS_DATABASE_URL`, with user `memory_service` and the password from step 1 (`postgresql://memory_service:<password>@<accounts host>/accounts_dev?sslmode=require`). The pooled host is fine: the service sets the user per transaction. Save; Render redeploys.

**3. Switch.** In the Release Center on the dev site turn on `user_memory` (dev only; `prod` stays false). `/onboarding/memory` then answers instead of 404.

**4. Check on dev.** Register a new test account, upload a small export, select categories, confirm, submit, read the saved confirmation, press "Start your use session", ask one Oracle question and look for the "Personalized from your profile" badge.

## Verified locally on 2026-12-17 (not yet on dev)

Run against a throw-away local Postgres 17 with pgvector, holding the accounts migrations (0031 to 0035, 0041, 0042), 0047 and a `memory_service` role with exactly the grants above; synthetic `@example.invalid` accounts only.

- The 78 database and row-level-security tests that were skipped on 2026-12-16 pass (`tests.test_memory_service_pg`, `tests.test_memory_rls_isolation`).
- Browser run with the site password on, as on dev: sign-up pop-up, redirect to `/onboarding/memory`, the three form checks (no file, no category, no consent), submit, "Your profile is ready" with the saved facts listed, "Start your use session" opens the Oracle with no sign-up pop-up.
- A real extraction call saved 7 to 9 facts from a 9-line synthetic export in about 6 seconds; the email address, phone number and health line were removed and never stored; the raw upload row was gone after commit; the restricted role saw 0 facts without a user set and was refused on `app_users`.
- The first Oracle question of a person with a profile carried the `personalization` event (profile version 1); a person who skipped got none.

Known behaviour to decide on: the categories overlap in meaning. With "Terms I use" unticked, the model still saved "Uses GC-MS and GC-O daily" under "My role and goals". Every saved fact is in a ticked category and is shown on the confirmation screen, but a person cannot yet remove a single fact there.

Not verified: anything on Neon `accounts_dev` or on the dev site, which wait on steps 1 to 3.
