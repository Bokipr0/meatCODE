-- 0048 · 2026-12-17 UTC · Claude (Fable 5.2) · blind test of the two Oracles: the chat a question belongs to, and the
-- standalone question both engines were given when the tester wrote a follow-up ("please elaborate"). Without these the
-- engines answered follow-ups with no context and the corpus engine found no paper (staging log, 15 to 17 Dec 2026).
-- See server/oracle_ab.py (standalone) and platform_docs/ORACLE_AB_TEST.md. Idempotent and additive.
-- Apply to the database the STAGING server uses (Neon branch dev, database neondb), BEFORE the code that writes them.
ALTER TABLE oracle_ab.turn ADD COLUMN IF NOT EXISTS conversation_id TEXT;   -- the page's chat ID (not a person)
ALTER TABLE oracle_ab.turn ADD COLUMN IF NOT EXISTS asked_as TEXT;          -- NULL = the engines got the tester's own words
CREATE INDEX IF NOT EXISTS oracle_ab_turn_conversation_idx ON oracle_ab.turn (tester_key, conversation_id, asked_at DESC);
