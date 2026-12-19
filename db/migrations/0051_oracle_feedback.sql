-- 0051 · 2026-12-19 UTC · Claude (Sonnet 5.5) · Like / Dislike under the answers of the ORDINARY Oracle (switch oracle_feedback),
-- kept per person. Lior, 19 Dec 2026: "build it, per account" (after the same buttons existed only inside the blind test).
--   * oracle_feedback.item  : one row per answer a person rated: who (tester_key = u:<account id>, or s:<hash of the browser token>
--                             when nobody is signed in; the same key the blind test uses), which Oracle wrote it, the question
--                             and the answer TEXT as shown, the sources, and the rating that stands now (up | down | NULL = taken back).
--   * oracle_feedback.press : append-only, one row per press (up | down | clear), so a change of mind is not lost.
--   * oracle_feedback.v_feedback_log : the two joined, one row per rated answer.
-- RETENTION: answer text sits next to a person, so every item expires: expires_at = last press + 90 days (the server sets it,
-- ORACLE_FEEDBACK_RETENTION_DAYS changes the number) and the server deletes expired items (their presses go with them) as it writes.
-- To erase one person on request:  DELETE FROM oracle_feedback.item WHERE tester_key = 'u:123';   (presses cascade)
-- Additive and idempotent. Apply to the database the STAGING server uses (Neon branch dev, database neondb). NOT applied to production.
-- Until it is applied the server answers 503 to a press and the page says "Not saved"; nothing else is affected.
CREATE SCHEMA IF NOT EXISTS oracle_feedback;

CREATE TABLE IF NOT EXISTS oracle_feedback.item (
    item_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tester_key      TEXT NOT NULL,
    oracle          TEXT NOT NULL CHECK (oracle IN ('classic', 'graph')),      -- classic = the corpus Oracle of the Ask box
    conversation_id TEXT CHECK (conversation_id IS NULL OR char_length(conversation_id) <= 80),
    question        TEXT NOT NULL CHECK (char_length(question) <= 2000),
    answer          TEXT NOT NULL CHECK (char_length(answer) <= 20000),
    sources         JSONB NOT NULL DEFAULT '[]'::jsonb,                          -- [{id, title}], as listed under the answer
    rating          TEXT CHECK (rating IN ('up', 'down')),                       -- NULL = the like / dislike was taken back
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    rated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at      TIMESTAMPTZ NOT NULL DEFAULT now() + interval '90 days'
);
CREATE INDEX IF NOT EXISTS oracle_feedback_item_tester_idx  ON oracle_feedback.item (tester_key, rated_at DESC);
CREATE INDEX IF NOT EXISTS oracle_feedback_item_expires_idx ON oracle_feedback.item (expires_at);

CREATE TABLE IF NOT EXISTS oracle_feedback.press (
    press_id   BIGSERIAL PRIMARY KEY,
    item_id    UUID NOT NULL REFERENCES oracle_feedback.item(item_id) ON DELETE CASCADE,
    tester_key TEXT NOT NULL,
    oracle     TEXT NOT NULL CHECK (oracle IN ('classic', 'graph')),
    action     TEXT NOT NULL CHECK (action IN ('up', 'down', 'clear')),
    pressed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS oracle_feedback_press_item_idx   ON oracle_feedback.press (item_id, pressed_at);
CREATE INDEX IF NOT EXISTS oracle_feedback_press_tester_idx ON oracle_feedback.press (tester_key, pressed_at DESC);

CREATE OR REPLACE VIEW oracle_feedback.v_feedback_log AS
SELECT i.item_id,
       i.tester_key,                                   -- u:<account id> (signed in) | s:<hash> (nobody signed in)
       i.oracle,
       i.conversation_id,
       i.question,
       i.answer,
       i.sources,
       i.rating,                                       -- up (like) | down (dislike) | NULL (taken back)
       i.created_at,
       i.rated_at,
       i.expires_at,
       (SELECT count(*) FROM oracle_feedback.press p WHERE p.item_id = i.item_id) AS presses
  FROM oracle_feedback.item i;
