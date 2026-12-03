-- 0042 · 2026-12-03 · Claude (Fable 5.2) · per-person audit trail (sign-up, sign-in, sign-out, profile and password
-- changes, audit views). Idempotent and additive. Apply to the ACCOUNTS database (Neon branch `user-accounts`:
-- accounts_dev / accounts_prod) and to any database that still holds accounts. The server tolerates its absence.
-- Holds no password, token or IP address: `session_ref` is the first 12 hex of the session's stored hash, the same
-- short id app_usage_log.session_ref carries, so one person's events and questions line up by session.
CREATE TABLE IF NOT EXISTS app_audit_log (
    id          BIGSERIAL PRIMARY KEY,
    user_id     BIGINT      NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    event       TEXT        NOT NULL,
    session_ref TEXT,
    user_agent  TEXT,
    detail      TEXT
);
CREATE INDEX IF NOT EXISTS app_audit_log_user_time_idx ON app_audit_log (user_id, created_at DESC);
