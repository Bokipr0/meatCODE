-- 0041 · 2026-12-03 · Claude (Fable 5.2) · profile fields for the personal card + profile (switch `user_profile`).
-- Idempotent and additive. Apply to the ACCOUNTS database (Neon branch `user-accounts`: accounts_dev / accounts_prod),
-- after 0031, 0032, 0033, 0034 and 0035 on a fresh database. The server tolerates its absence (the card then shows
-- name and email only). No credential is touched: passwords stay scrypt hashes, session tokens SHA-256 hashes.
ALTER TABLE app_users ADD COLUMN IF NOT EXISTS organization TEXT;
ALTER TABLE app_users ADD COLUMN IF NOT EXISTS job_title    TEXT;
ALTER TABLE app_users DROP CONSTRAINT IF EXISTS app_users_profile_lengths;
ALTER TABLE app_users ADD CONSTRAINT app_users_profile_lengths
    CHECK (char_length(coalesce(organization, '')) <= 120 AND char_length(coalesce(job_title, '')) <= 80);
