-- 0044 · 2026-12-10 UTC · Claude (Fable 5.2) · notes signed-in people send from Denver's box on STAGING.
-- Lior's decision (10 Dec 2026): save Denver notes for signed-in users, on dev only. Production is unchanged: there a
-- note goes to user_research.feedback for a named, consenting demo session. Idempotent and additive.
-- Apply to the ACCOUNTS database used by staging (Neon branch `user-accounts`, database accounts_dev), or to the dev
-- database while accounts still live there. Deleting a person deletes their notes.
CREATE TABLE IF NOT EXISTS app_denver_notes (
    id          BIGSERIAL PRIMARY KEY,
    user_id     BIGINT      NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    note        TEXT        NOT NULL CHECK (char_length(note) BETWEEN 1 AND 2000),
    session_ref TEXT,
    chat_id     TEXT,
    user_agent  TEXT
);
CREATE INDEX IF NOT EXISTS app_denver_notes_user_time_idx ON app_denver_notes (user_id, created_at DESC);
