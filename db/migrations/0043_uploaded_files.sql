-- 0043 · 2026-12-10 · Claude (Fable 5.2) · Files people attach to an Oracle or Graph Oracle question, stored whole.
-- Lior, 2026-12-09: every file a person uploads in the Oracle or the Graph Oracle (xlsx, pdf, docx, png, jpg) is kept
-- as the full original file in the research-logs database, with the session, the question and the person's identity.
-- Applies to BOTH research-log databases: production (branch research-logs, database research_prod; the table stays
-- empty until uploads are switched on there) and staging (the dev site's own database: branch dev, neondb, beside
-- its kg_research staging logs). Additive only.
-- Identity columns hold who the person is (account id, email, name, a short login-session reference). Passwords,
-- cookies and tokens are never stored. Unlike the consented transcript tables, a row does NOT require a research
-- session: Lior chose to keep everyone's files; research_session_id is filled when the browser has one.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='15s';

CREATE SCHEMA IF NOT EXISTS user_research;

CREATE TABLE IF NOT EXISTS user_research.uploaded_files (
 file_id uuid PRIMARY KEY,
 environment text NOT NULL CHECK (environment IN ('prod','dev')),
 oracle text NOT NULL CHECK (oracle IN ('classic','graph')),      -- which chat the file was attached in
 -- the file itself
 file_name text NOT NULL,
 file_format text NOT NULL CHECK (file_format IN ('xlsx','pdf','docx','png','jpg')),  -- read from the file's bytes, not its name
 media_type text NOT NULL,
 size_bytes integer NOT NULL CHECK (size_bytes > 0),
 sha256 text NOT NULL,
 content bytea NOT NULL,                    -- the complete original file
 extracted_text text,                       -- docx / xlsx: the text given to the model. NULL for pdf and images (read directly)
 -- session and log context
 session_id uuid NOT NULL,                  -- graph: equals kg_research.oracle_turns.session_id of the same browser session
 session_key_hash text NOT NULL,            -- sha256 of the browser's session value (the value itself is never stored)
 conversation_id text,                      -- the chat it was attached in, as the page names it
 research_session_id uuid,                  -- user_research.sessions.session_id when the browser has a consented research session
 question text,                             -- the first question asked with this file
 first_used_at timestamptz,
 last_used_at timestamptz,
 use_count integer NOT NULL DEFAULT 0,      -- questions asked with this file
 -- who
 auth_kind text NOT NULL CHECK (auth_kind IN ('account','shared_password','open')),
 user_id bigint,                            -- app_users.id (accounts database) when signed in
 user_email text,
 user_display_name text,
 login_session_ref text,                    -- first 12 hex of the login session's stored hash, as in the usage log
 user_agent text,
 site_commit text,                          -- the code version that received the file
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS uploaded_files_session ON user_research.uploaded_files (session_id, created_at);
CREATE INDEX IF NOT EXISTS uploaded_files_owner ON user_research.uploaded_files (session_key_hash);
CREATE INDEX IF NOT EXISTS uploaded_files_user ON user_research.uploaded_files (user_id, created_at) WHERE user_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS uploaded_files_created ON user_research.uploaded_files (created_at);
CREATE INDEX IF NOT EXISTS uploaded_files_sha ON user_research.uploaded_files (sha256);
-- Each database holds only its own environment's files: production rows in research_prod, staging rows elsewhere.
DO $home$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uploaded_files_environment_home') THEN
  IF current_database() = 'research_prod' THEN
   ALTER TABLE user_research.uploaded_files ADD CONSTRAINT uploaded_files_environment_home CHECK (environment = 'prod');
  ELSE
   ALTER TABLE user_research.uploaded_files ADD CONSTRAINT uploaded_files_environment_home CHECK (environment = 'dev');
  END IF;
 END IF;
END $home$;
COMMENT ON TABLE user_research.uploaded_files IS 'Files attached to Oracle / Graph Oracle questions: the whole original file, the session and question it belongs to, and who uploaded it (identity only, never a password or token). Written by server/oracle_uploads.py.';
COMMIT;
