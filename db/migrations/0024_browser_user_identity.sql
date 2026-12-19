-- =============================================================================
-- 0024 — Browser-scoped research identity across same-origin tabs (2026-10-30).
-- Additive metadata/index change only: no rows or scientific tables are changed.
-- No dependent views or foreign keys are altered; existing tab sessions remain intact.
-- =============================================================================
BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '15s';

CREATE INDEX IF NOT EXISTS ur_sessions_user_ref
    ON user_research.sessions(environment, user_ref, created_at)
    WHERE user_ref IS NOT NULL;

COMMENT ON COLUMN user_research.sessions.user_ref IS
  'Optional consented browser pseudonym shared across same-origin tabs; not an account identifier, IP address or session deletion capability.';

COMMIT;
