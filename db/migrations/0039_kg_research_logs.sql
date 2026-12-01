-- 0039 · 2026-12-01 · Claude (Fable 5.2) · Knowledge Graph Oracle research logs: schema kg_research beside user_research.
-- Mirrors user_research.oracle_turns / events / feedback for the Graph Oracle chat. Rows belong to the SAME research
-- sessions (user_research.sessions): one consent, one withdrawal, one deletion. Additive only; no existing object changes.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='15s';
DO $guard$ BEGIN
 IF current_database()<>'research_prod' THEN RAISE EXCEPTION 'This migration requires the dedicated research_prod database'; END IF;
END $guard$;

CREATE SCHEMA IF NOT EXISTS kg_research;
REVOKE ALL ON SCHEMA kg_research FROM PUBLIC;
COMMENT ON SCHEMA kg_research IS 'Production-only research logs of the Knowledge Graph Oracle chat. Same sessions, consent and withdrawal as user_research. No scientific data dependency.';

CREATE TABLE IF NOT EXISTS kg_research.oracle_turns (
 -- same columns as user_research.oracle_turns (source_ids -> entity_ids: graph records are named, not numbered)
 turn_id uuid NOT NULL,
 environment text NOT NULL CHECK (environment IN ('dev','prod')),
 session_id uuid NOT NULL,
 conversation_id uuid NOT NULL,
 turn_index integer NOT NULL CHECK (turn_index BETWEEN 1 AND 1000000),
 question text NOT NULL CHECK (char_length(question) BETWEEN 1 AND 12000),
 answer text NOT NULL DEFAULT '' CHECK (char_length(answer) <= 64000),
 status text NOT NULL CHECK (status IN ('submitted','complete','failed','clarification','interrupted')),
 revision integer NOT NULL CHECK (revision BETWEEN 0 AND 1000000),
 entity_ids text[] NOT NULL DEFAULT '{}'::text[] CHECK (cardinality(entity_ids) <= 100),
 error_code text CHECK (error_code IN ('network','model_unavailable','session_expired','unknown')),
 truncated boolean NOT NULL DEFAULT false,
 consent_version text NOT NULL CHECK (consent_version IN ('2026-10-29-chat-v1','2026-10-29-journey-v1','2026-10-29-demo-v1')),
 consent_at timestamptz NOT NULL DEFAULT now(),
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(),
 elapsed_ms bigint CHECK (elapsed_ms BETWEEN 0 AND 86400000),
 answer_number integer,
 -- what only the Graph Oracle has
 answer_detail text NOT NULL DEFAULT '' CHECK (char_length(answer_detail) <= 16000),
 topic text CHECK (char_length(topic) <= 300),                       -- "Understood as"
 search_phrase text CHECK (char_length(search_phrase) <= 400),       -- what the graph was searched for
 question_type text CHECK (question_type IN ('LOOKUP','FORMULATION','METHOD','LANDSCAPE','GAP','FIND','OUT_OF_SCOPE','UNCLEAR')),
 parameters jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(parameters) = 'array'),
 ask_action text CHECK (ask_action IN ('ask','clarify')),            -- kind of question the Oracle asked back
 ask_options text[] NOT NULL DEFAULT '{}'::text[] CHECK (cardinality(ask_options) <= 6),
 skipped boolean NOT NULL DEFAULT false,                             -- user pressed "Just answer"
 retrieval text CHECK (retrieval IN ('lightrag_query','keyword')),
 supplemented boolean,                                               -- answer includes knowledge beyond the graph
 supplement_note text CHECK (char_length(supplement_note) <= 200),
 evidence_count integer CHECK (evidence_count BETWEEN 0 AND 1000),
 map_id uuid,
 map_title text CHECK (char_length(map_title) <= 200),
 map_stages jsonb CHECK (map_stages IS NULL OR jsonb_typeof(map_stages) = 'object'),
 graph_version text CHECK (char_length(graph_version) <= 80),
 duration_ms integer CHECK (duration_ms BETWEEN 0 AND 3600000),
 PRIMARY KEY (turn_id, environment),
 UNIQUE (conversation_id, turn_index, environment),
 FOREIGN KEY (session_id, environment) REFERENCES user_research.sessions(session_id, environment) ON DELETE CASCADE,
 CONSTRAINT research_production_only CHECK (environment = 'prod'),
 CHECK (answer_number IS NULL OR (answer_number > 0 AND status = 'complete'))
);
CREATE INDEX IF NOT EXISTS kg_oracle_session ON kg_research.oracle_turns (environment, session_id);
CREATE INDEX IF NOT EXISTS kg_oracle_updated ON kg_research.oracle_turns (environment, updated_at);
CREATE UNIQUE INDEX IF NOT EXISTS kg_completed_answer_number ON kg_research.oracle_turns (environment, session_id, answer_number) WHERE answer_number IS NOT NULL;

CREATE TABLE IF NOT EXISTS kg_research.events (
 event_id uuid NOT NULL,
 environment text NOT NULL CHECK (environment IN ('dev','prod')),
 session_id uuid NOT NULL,
 name text NOT NULL CHECK (name IN ('kg.submitted','kg.completed','kg.clarified','kg.failed','kg.interrupted','kg.feedback')),
 scene text NOT NULL DEFAULT 'graphoracle' CHECK (scene = 'graphoracle'),
 duration_ms integer CHECK (duration_ms BETWEEN 0 AND 3600000),
 error_code text CHECK (error_code IN ('network','model_unavailable','session_expired','unknown')),
 evidence_count integer CHECK (evidence_count BETWEEN 0 AND 1000),
 created_at timestamptz NOT NULL DEFAULT now(),
 elapsed_ms bigint CHECK (elapsed_ms BETWEEN 0 AND 86400000),
 turn_id uuid,
 PRIMARY KEY (event_id, environment),
 FOREIGN KEY (session_id, environment) REFERENCES user_research.sessions(session_id, environment) ON DELETE CASCADE,
 CONSTRAINT research_production_only CHECK (environment = 'prod')
);
CREATE INDEX IF NOT EXISTS kg_events_created ON kg_research.events (created_at);
CREATE INDEX IF NOT EXISTS kg_events_session_time ON kg_research.events (environment, session_id, created_at);

CREATE TABLE IF NOT EXISTS kg_research.feedback (
 event_id uuid NOT NULL,
 environment text NOT NULL CHECK (environment = 'prod'),
 session_id uuid NOT NULL,
 rating text CHECK (rating IN ('helpful','neutral','unhelpful')),
 category text NOT NULL CHECK (category IN ('map','answer','other')),
 comment text NOT NULL DEFAULT '' CHECK (char_length(comment) <= 2000),
 elapsed_ms bigint CHECK (elapsed_ms BETWEEN 0 AND 86400000),
 created_at timestamptz NOT NULL DEFAULT now(),
 source text NOT NULL DEFAULT 'graph_oracle' CHECK (source = 'graph_oracle'),
 context jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(context) = 'object'),
 PRIMARY KEY (event_id, environment),
 FOREIGN KEY (session_id, environment) REFERENCES user_research.sessions(session_id, environment) ON DELETE CASCADE,
 CONSTRAINT research_production_only CHECK (environment = 'prod'),
 CONSTRAINT kg_feedback_rating_or_comment CHECK (rating IS NOT NULL OR comment <> '')
);
CREATE INDEX IF NOT EXISTS kg_feedback_created ON kg_research.feedback (created_at);

REVOKE ALL ON ALL TABLES IN SCHEMA kg_research FROM PUBLIC;
GRANT USAGE ON SCHEMA kg_research TO research_prod_writer, research_prod_reader;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA kg_research TO research_prod_writer;
GRANT SELECT ON ALL TABLES IN SCHEMA kg_research TO research_prod_reader;
COMMIT;
