# Personal memory onboarding (dev)

`user_memory` stays OFF until this checklist is complete on the dev service. Production remains OFF.

## Data path

The import belongs in the Neon `user-accounts` branch, database `accounts_dev`, because `public.app_users` there is the authoritative account table. It does not belong in the scientific `neondb` database. Apply `db/migrations/0047_memory_service.sql` to `accounts_dev` only.

The Render service must receive `MEMORY_DATABASE_URL` for a dedicated LOGIN role with `NOSUPERUSER NOBYPASSRLS`. The migration header lists the exact grants, including column-only `SELECT (id)` on `public.app_users` for the expiry/decay/purge loop. Do not point this variable at the accounts owner URL: the service rejects a role that bypasses RLS. The service runs expiry maintenance every five minutes; abandoned, minimized uploads are deleted at their 24-hour expiry.

## User flow

New registrations on dev go to `/onboarding/memory` when the switch is ON. The person chooses a UTF-8 `.txt`, `.md`, or `.json` export (12,000-character maximum), selects allowed memory categories, and confirms a per-import consent. On submit, the identifier-minimized file is sent to the bounded extraction model; category, fact-type, minimisation, and verbatim-source checks run before facts can be saved. Validated facts in the selected categories are committed automatically in that same submit action, and the page confirms what was added and offers a direct link to start a session. The minimized raw upload is deleted on successful commit; abandoned or failed imports expire within 24 hours. The Oracle uses an approved answer-context slice and shows “Personalized from your profile”; it never changes retrieval or removes papers. A person may skip onboarding.

Current MVP has no semantic snippet embeddings, profile editing screen, or production rollout. Sensitive data is opt-in and is only eligible for answer wording. The onboarding text explains that unselected details can still be present in the minimized file sent for extraction.

## Enable after configuration

1. Apply migration 0047 to `accounts_dev`.
2. Create the restricted service role and add its connection string as `MEMORY_DATABASE_URL` on `dev-meatCODE`.
3. Verify the role is non-BYPASSRLS, the service can read its own test account, the migration tables exist, and a synthetic upload can be committed and read back under RLS.
4. Turn on `user_memory` for dev only. Keep `prod` false.
5. Test sign-up → upload → selected categories → consent → submit → saved confirmation → first Oracle question and confirm the profile badge.

The environment available to this checkout has no accounts database credential or Render credential, so steps 1–3 and the live end-to-end check are not complete yet.
