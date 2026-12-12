-- Last updated: 2026-12-12 · Claude (Opus 5.5) · dev list F1 (logging gaps) + F2 (tester codes): research_prod only, additive.
-- Applied by pipeline/user_research/migrate.py (after 0028 and 0030). Idempotent.
BEGIN;

-- F2: a tester is known by a short code from a personal link (?t=<code>), never by name or email.
CREATE TABLE IF NOT EXISTS user_research.testers (
  code              text PRIMARY KEY CHECK (code ~ '^[a-z0-9][a-z0-9-]{1,31}$'),
  persona           text CHECK (persona IS NULL OR char_length(persona) BETWEEN 1 AND 80),
  organization_type text CHECK (organization_type IS NULL OR char_length(organization_type) BETWEEN 1 AND 80),
  internal          boolean NOT NULL DEFAULT false,      -- team traffic: excluded by the starter queries
  created_at        timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON user_research.testers FROM PUBLIC;

ALTER TABLE user_research.sessions ADD COLUMN IF NOT EXISTS tester_code text
  CHECK (tester_code IS NULL OR tester_code ~ '^[a-z0-9][a-z0-9-]{1,31}$');   -- NULL = anonymous
CREATE INDEX IF NOT EXISTS ur_sessions_tester_code ON user_research.sessions(tester_code);

-- F1: per-answer duration, the variant that produced it, and the tester, on the turn itself.
ALTER TABLE user_research.oracle_turns ADD COLUMN IF NOT EXISTS duration_ms integer
  CHECK (duration_ms IS NULL OR duration_ms BETWEEN 0 AND 3600000);
ALTER TABLE user_research.oracle_turns ADD COLUMN IF NOT EXISTS variant text
  CHECK (variant IS NULL OR variant IN ('A-plain','B-abstracts','C-graph'));
ALTER TABLE user_research.oracle_turns ADD COLUMN IF NOT EXISTS tester_code text
  CHECK (tester_code IS NULL OR tester_code ~ '^[a-z0-9][a-z0-9-]{1,31}$');

-- F1: every rating and note names the answer it is about (was only inside context JSON).
ALTER TABLE user_research.feedback ADD COLUMN IF NOT EXISTS turn_id uuid;
UPDATE user_research.feedback SET turn_id = (context->>'turn_id')::uuid
 WHERE turn_id IS NULL AND context ? 'turn_id'
   AND context->>'turn_id' ~ '^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$';
CREATE INDEX IF NOT EXISTS ur_feedback_turn ON user_research.feedback(turn_id);

COMMIT;
