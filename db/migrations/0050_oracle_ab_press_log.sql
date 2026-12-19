-- 0050 · 2026-12-19 UTC · Claude (Sonnet 5.5) · blind test of the two Oracles: every press on the like / dislike buttons under a
-- single answer is logged on its own, tied to the signed-in tester, the question and the Oracle that wrote the answer.
-- oracle_ab.vote keeps ONE row per question (the current state: up or down). A tester can now change their mind or take a
-- like back (press the lit button again), and then that single row is overwritten or deleted and the history is gone.
--   * oracle_ab.press        : append-only, one row per press: who (tester_key), which question (turn_id), which Oracle
--                              (engine), what (up | down | clear), whether a note went with it, when.
--   * oracle_ab.v_press_log  : the same, with the question, the chat and the tester code, and `latest` = the press that
--                              stands now for that question.
-- Additive and idempotent. Apply to the database the STAGING server uses (Neon branch dev, database neondb), BEFORE or after
-- the code: the server stores the vote without the press row (and says so in its log) while this table is missing.
-- Not for production (the switch oracle_ab is off there).
CREATE TABLE IF NOT EXISTS oracle_ab.press (
    press_id   BIGSERIAL PRIMARY KEY,
    turn_id    UUID NOT NULL REFERENCES oracle_ab.turn(turn_id) ON DELETE CASCADE,
    tester_key TEXT NOT NULL,
    engine     TEXT CHECK (engine IN ('corpus', 'graph')),      -- the Oracle whose answer was rated (the one shown)
    action     TEXT NOT NULL CHECK (action IN ('up', 'down', 'clear')),
    has_note   BOOLEAN NOT NULL DEFAULT false,                   -- reasons or a comment were sent with this press
    pressed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS oracle_ab_press_turn_idx   ON oracle_ab.press (turn_id, pressed_at);
CREATE INDEX IF NOT EXISTS oracle_ab_press_tester_idx ON oracle_ab.press (tester_key, pressed_at DESC);

-- Thumbs given before this table existed: one press each, at the time of the vote.
INSERT INTO oracle_ab.press (turn_id, tester_key, engine, action, has_note, pressed_at)
SELECT v.turn_id, v.tester_key, v.engine, v.choice,
       (jsonb_array_length(v.reasons) > 0 OR v.comment IS NOT NULL), v.voted_at
  FROM oracle_ab.vote v
 WHERE v.choice IN ('up', 'down')
   AND NOT EXISTS (SELECT 1 FROM oracle_ab.press p WHERE p.turn_id = v.turn_id);

CREATE OR REPLACE VIEW oracle_ab.v_press_log AS
SELECT p.press_id,
       p.pressed_at,
       t.environment,
       p.tester_key,
       t.tester_code,
       t.conversation_id,
       p.turn_id,
       t.question,
       p.engine,                                      -- corpus (classic Oracle) | graph (Knowledge Graph Oracle)
       p.action,                                      -- up (like) | down (dislike) | clear (the like or dislike was taken back)
       p.has_note,
       (p.press_id = max(p.press_id) OVER (PARTITION BY p.turn_id)) AS latest   -- the press that stands now for this question
  FROM oracle_ab.press p
  JOIN oracle_ab.turn t ON t.turn_id = p.turn_id;
