-- 0040 · 2026-12-02 · Claude (Fable 5.2) · STAGING log of Knowledge Graph Oracle questions (dev database only).
-- Lior, 2026-12-02: questions asked on the staging site should be saved too. The consented production research logs
-- (migration 0039, database research_prod) stay production-only and untouched; staging questions are written by the
-- server itself (server/kg_dev_log.py) into the DEV database, in a schema of the same name and table names so the two
-- read alike. No consent flow, no outside users, no link to research sessions. Additive only.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='15s';
DO $guard$ BEGIN
 IF current_database()='research_prod' THEN RAISE EXCEPTION 'Staging logs must not be created in the production research database'; END IF;
END $guard$;

CREATE SCHEMA IF NOT EXISTS kg_research;
REVOKE ALL ON SCHEMA kg_research FROM PUBLIC;
COMMENT ON SCHEMA kg_research IS 'STAGING ONLY: server-side log of Knowledge Graph Oracle questions asked on the dev/staging site by the team. No consent flow and no outside users. The consented production research logs are in database research_prod (migration 0039).';

CREATE TABLE IF NOT EXISTS kg_research.oracle_turns (
 turn_id uuid PRIMARY KEY,
 environment text NOT NULL DEFAULT 'dev' CHECK (environment = 'dev'),
 session_id uuid NOT NULL,                 -- derived from the browser's graph session; the session token itself is never stored
 conversation_id uuid NOT NULL,
 turn_index integer NOT NULL,
 question text NOT NULL,
 answer text NOT NULL DEFAULT '',          -- the answer, the question the Oracle asked back, or the message shown on failure
 status text NOT NULL CHECK (status IN ('complete','clarification','failed')),
 entity_ids text[] NOT NULL DEFAULT '{}'::text[],
 error_code text,                          -- model_account, model_busy, model_timeout, graph_unavailable, invalid, internal ...
 created_at timestamptz NOT NULL DEFAULT now(),
 answer_detail text NOT NULL DEFAULT '',
 topic text,                               -- "Understood as"
 search_phrase text,                       -- what the graph was searched for
 question_type text,
 parameters jsonb NOT NULL DEFAULT '[]'::jsonb,
 ask_action text,                          -- kind of question the Oracle asked back
 ask_options text[] NOT NULL DEFAULT '{}'::text[],
 skipped boolean NOT NULL DEFAULT false,   -- user pressed "Just answer"
 retrieval text,                           -- lightrag_query (search by meaning) or keyword (entity names)
 supplemented boolean,                     -- answer includes knowledge beyond the graph
 supplement_note text,
 evidence_count integer,
 map_id uuid,
 map_title text,
 map_stages jsonb,
 graph_version text,
 duration_ms integer,
 site_commit text                          -- the code version that answered
);
CREATE INDEX IF NOT EXISTS kg_staging_turns_created ON kg_research.oracle_turns (created_at);
CREATE INDEX IF NOT EXISTS kg_staging_turns_session ON kg_research.oracle_turns (session_id, created_at);

CREATE TABLE IF NOT EXISTS kg_research.events (
 event_id uuid PRIMARY KEY,
 environment text NOT NULL DEFAULT 'dev' CHECK (environment = 'dev'),
 session_id uuid NOT NULL,
 name text NOT NULL CHECK (name IN ('kg.completed','kg.clarified','kg.failed','kg.feedback')),
 scene text NOT NULL DEFAULT 'graphoracle',
 duration_ms integer,
 error_code text,
 evidence_count integer,
 created_at timestamptz NOT NULL DEFAULT now(),
 turn_id uuid
);
CREATE INDEX IF NOT EXISTS kg_staging_events_created ON kg_research.events (created_at);

CREATE TABLE IF NOT EXISTS kg_research.feedback (
 event_id uuid PRIMARY KEY,
 environment text NOT NULL DEFAULT 'dev' CHECK (environment = 'dev'),
 session_id uuid NOT NULL,
 rating text,
 category text NOT NULL DEFAULT 'map',
 comment text NOT NULL DEFAULT '',
 created_at timestamptz NOT NULL DEFAULT now(),
 source text NOT NULL DEFAULT 'graph_oracle',
 context jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS kg_staging_feedback_created ON kg_research.feedback (created_at);

REVOKE ALL ON ALL TABLES IN SCHEMA kg_research FROM PUBLIC;
COMMIT;
