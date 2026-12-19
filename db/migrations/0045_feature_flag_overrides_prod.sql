-- Last updated: 2026-12-10 UTC · Claude (Fable 5.2) · NEW: live PROD feature switches (apply to the PRODUCTION database only)
--
-- Lior's decision (10 Dec 2026): flipping a PROD switch in the Release Center changes the production site within
-- seconds, like DEV switches have since 0036. The production server merges the rows below into its flags; the local
-- Release Center writes them. This table lives in the PRODUCTION database and accepts only env = 'prod'; the dev
-- database keeps its own table from 0036, which accepts only env = 'dev'. So neither database can hold the other's
-- switches. Idempotent, additive. A switch only shows a feature whose code is already released to production.
CREATE TABLE IF NOT EXISTS feature_flag_overrides (
    env         TEXT        NOT NULL CHECK (env = 'prod'),
    key         TEXT        NOT NULL,
    value       BOOLEAN     NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (env, key)
);
