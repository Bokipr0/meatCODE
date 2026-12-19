-- 0049 · 2026-12-19 UTC · Claude (Sonnet 5.5) · blind test of the two Oracles: make it explicit which Oracle every answer,
-- every vote and every preference belongs to. Until now a thumb on a single answer carried no engine of its own (only the
-- turn's slot_a said which engine had been shown), and reading a pair vote meant joining three tables and decoding A/B slots.
--   * oracle_ab.vote.engine : the Oracle this vote is ABOUT (A/B choice -> the preferred one; thumb -> the one shown;
--                             tie / both_bad / skip -> NULL). Written by the server from 19 Dec 2026; backfilled below.
--   * oracle_ab.v_answer_log   : one row per Oracle answer (two per question): engine, how the tester met it (A, B, shown,
--                             hidden), size and sources of the answer, and the verdict it got.
--   * oracle_ab.v_vote_log     : one row per vote: the Oracle voted on and the Oracle passed over, with reasons and comment.
--   * oracle_ab.v_session_log  : one row per tester x chat x Oracle: that Oracle's session, with its own tallies.
-- Additive and idempotent: no existing column or row is changed except the nullable backfill. Read-only views.
-- Apply to the database the STAGING server uses (Neon branch dev, database neondb), BEFORE the code that writes vote.engine
-- (the server also copes without it). Not for production (the switch oracle_ab is off there).
ALTER TABLE oracle_ab.vote ADD COLUMN IF NOT EXISTS engine TEXT;
DO $$ BEGIN
    ALTER TABLE oracle_ab.vote ADD CONSTRAINT vote_engine_check CHECK (engine IN ('corpus', 'graph'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

UPDATE oracle_ab.vote v
   SET engine = COALESCE(v.chosen_engine, CASE WHEN t.mode = 'single' THEN t.slot_a END)
  FROM oracle_ab.turn t
 WHERE t.turn_id = v.turn_id AND v.engine IS NULL;

-- Which Oracle wrote what, how it reached the tester, and what the tester made of it.
CREATE OR REPLACE VIEW oracle_ab.v_answer_log AS
SELECT t.turn_id,
       t.asked_at,
       t.environment,
       t.tester_key,
       t.tester_code,
       t.conversation_id,
       t.question,
       t.asked_as,                                    -- the standalone question BOTH Oracles were given (NULL = the tester's words)
       t.mode,                                        -- single | paired | NULL (no answer reached the tester)
       a.engine,                                      -- corpus (classic Oracle) | graph (Knowledge Graph Oracle)
       CASE WHEN t.mode = 'paired' AND a.engine = t.slot_a THEN 'A'
            WHEN t.mode = 'paired' AND a.engine = t.slot_b THEN 'B'
            WHEN t.mode = 'single' AND a.engine = t.slot_a THEN 'shown'
            ELSE 'hidden' END                         AS seen_as,
       (t.mode = 'paired' OR (t.mode = 'single' AND a.engine = t.slot_a)) AS shown_to_tester,
       a.ok,
       a.error,
       a.latency_ms,
       COALESCE((a.extra->>'retrieved')::int, 0)      AS retrieved,         -- papers (corpus) or records (graph) found
       jsonb_array_length(a.sources)                  AS sources_listed,    -- sources the tester sees under this answer
       a.extra->>'sources_from'                       AS sources_from,      -- 'map' = listed from the graph's own map
       a.extra->>'keywords'                           AS search_keywords,   -- corpus: set when a keyword search helped
       v.choice                                       AS vote_choice,
       v.engine                                       AS vote_engine,       -- the Oracle the vote is about
       CASE WHEN v.turn_id IS NULL                                  THEN 'no_vote'
            WHEN t.mode = 'paired' AND v.choice IN ('A', 'B')       THEN CASE WHEN v.engine = a.engine THEN 'preferred' ELSE 'not_preferred' END
            WHEN t.mode = 'paired'                                  THEN v.choice                     -- tie | both_bad | skip
            WHEN v.engine = a.engine                                THEN CASE v.choice WHEN 'up' THEN 'thumb_up' WHEN 'down' THEN 'thumb_down' ELSE v.choice END
            ELSE 'not_rated' END                      AS verdict
  FROM oracle_ab.turn t
  JOIN oracle_ab.answer a ON a.turn_id = t.turn_id
  LEFT JOIN oracle_ab.vote v ON v.turn_id = t.turn_id;

-- One row per vote: the Oracle voted on and the one passed over.
CREATE OR REPLACE VIEW oracle_ab.v_vote_log AS
SELECT v.turn_id,
       v.voted_at,
       t.tester_key,
       t.tester_code,
       t.conversation_id,
       t.question,
       t.mode,
       v.choice,
       COALESCE(v.engine, v.chosen_engine, CASE WHEN t.mode = 'single' THEN t.slot_a END) AS engine_voted_on,
       CASE WHEN t.mode = 'paired' AND v.choice IN ('A', 'B')
            THEN CASE WHEN v.chosen_engine = t.slot_a THEN t.slot_b ELSE t.slot_a END END AS engine_passed_over,
       t.slot_a,                                      -- the Oracle behind "Answer A" (paired) or the one shown (single)
       t.slot_b,
       v.reasons,
       v.comment,
       v.decision_ms
  FROM oracle_ab.vote v
  JOIN oracle_ab.turn t ON t.turn_id = v.turn_id;

-- One row per tester x chat x Oracle: each Oracle's own session, side by side.
CREATE OR REPLACE VIEW oracle_ab.v_session_log AS
SELECT tester_key,
       conversation_id,
       engine,
       count(*)                                          AS questions_answered,
       count(*) FILTER (WHERE ok)                        AS answers_ok,
       count(*) FILTER (WHERE shown_to_tester)           AS shown,
       count(*) FILTER (WHERE sources_listed > 0)        AS with_sources,
       round(avg(latency_ms))                            AS avg_latency_ms,
       count(*) FILTER (WHERE verdict = 'preferred')     AS preferred,
       count(*) FILTER (WHERE verdict = 'not_preferred') AS passed_over,
       count(*) FILTER (WHERE verdict = 'thumb_up')      AS thumbs_up,
       count(*) FILTER (WHERE verdict = 'thumb_down')    AS thumbs_down,
       min(asked_at)                                     AS first_question_at,
       max(asked_at)                                     AS last_question_at
  FROM oracle_ab.v_answer_log
 GROUP BY tester_key, conversation_id, engine;
