-- 0046 · 2026-12-12 UTC · Claude (Opus 5.5) · staging logs linked to the person who produced them (updated 17:50 UTC: home is accounts_dev).
-- Lior (12 Dec 2026): staging accounts and staging research logs become ONE family of tables. Final home: the staging accounts
-- database `accounts_dev` (Neon branch user-accounts): accounts tables in public (migrations 0031-0035, 0041, 0042, 0044) +
-- schemas user_research and kg_research (same shapes as the dev `neondb` catalog), with a real link between people and their logs.
-- `research_logs` (database on the dev branch) was the first build of the same design and is superseded; the guard still accepts it.
-- Never for production: production research (research_prod) stays pseudonymous and separate. Additive and idempotent.
-- Deleting a person keeps their log rows but removes the link (SET NULL).
DO $guard$ BEGIN
 IF current_database() NOT IN ('accounts_dev', 'research_logs') THEN RAISE EXCEPTION '0046 belongs in the staging accounts database accounts_dev (current: %)', current_database(); END IF;
END $guard$;

-- 1. The link: a nullable user id on every log that can belong to a signed-in person.
ALTER TABLE user_research.sessions   ADD COLUMN IF NOT EXISTS user_id bigint REFERENCES public.app_users(id) ON DELETE SET NULL;
ALTER TABLE kg_research.oracle_turns ADD COLUMN IF NOT EXISTS user_id bigint REFERENCES public.app_users(id) ON DELETE SET NULL;
ALTER TABLE kg_research.events       ADD COLUMN IF NOT EXISTS user_id bigint REFERENCES public.app_users(id) ON DELETE SET NULL;
ALTER TABLE kg_research.feedback     ADD COLUMN IF NOT EXISTS user_id bigint REFERENCES public.app_users(id) ON DELETE SET NULL;
-- uploaded_files.user_id already existed (no key, because accounts lived in another database); now it is a real key.
DO $fk$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uploaded_files_user_fk') THEN
  ALTER TABLE user_research.uploaded_files ADD CONSTRAINT uploaded_files_user_fk
    FOREIGN KEY (user_id) REFERENCES public.app_users(id) ON DELETE SET NULL;
 END IF;
END $fk$;
CREATE INDEX IF NOT EXISTS ur_sessions_user      ON user_research.sessions   (user_id) WHERE user_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS kg_turns_user_time    ON kg_research.oracle_turns (user_id, created_at) WHERE user_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS kg_events_user_time   ON kg_research.events      (user_id, created_at) WHERE user_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS kg_feedback_user_time ON kg_research.feedback     (user_id, created_at) WHERE user_id IS NOT NULL;

-- 2. Linking staging Graph Oracle turns to people until the server writes user_id itself: the account log (app_usage_log,
--    kind 'graph_turn') holds the same question text within about a second. Idempotent; returns how many turns it linked.
CREATE OR REPLACE FUNCTION public.link_kg_turns_to_users(max_gap interval DEFAULT interval '10 seconds') RETURNS integer
LANGUAGE plpgsql AS $fn$
DECLARE linked integer;
BEGIN
  WITH m AS (
    SELECT DISTINCT ON (t.turn_id) t.turn_id, u.user_id
    FROM kg_research.oracle_turns t
    JOIN public.app_usage_log u ON u.kind = 'graph_turn' AND u.input_text = t.question AND abs(extract(epoch FROM (u.created_at - t.created_at))) <= extract(epoch FROM max_gap)
    WHERE t.user_id IS NULL
    ORDER BY t.turn_id, abs(extract(epoch FROM (u.created_at - t.created_at))))
  UPDATE kg_research.oracle_turns t SET user_id = m.user_id FROM m WHERE t.turn_id = m.turn_id;
  GET DIAGNOSTICS linked = ROW_COUNT;
  UPDATE kg_research.events e SET user_id = t.user_id FROM kg_research.oracle_turns t WHERE e.turn_id = t.turn_id AND e.user_id IS NULL AND t.user_id IS NOT NULL;
  UPDATE kg_research.feedback f SET user_id = s.user_id
    FROM (SELECT DISTINCT session_id, user_id FROM kg_research.oracle_turns WHERE user_id IS NOT NULL) s
    WHERE f.session_id = s.session_id AND f.user_id IS NULL;
  RETURN linked;
END $fn$;
SELECT public.link_kg_turns_to_users();

-- 3. One person at a time: everything they did, newest first (filter on user_id or email).
CREATE OR REPLACE VIEW public.v_user_activity AS
  SELECT u.id AS user_id, u.email, l.at, l.source, l.kind, l.text, l.answer
  FROM public.app_users u JOIN (
    SELECT user_id, created_at AS at, 'account_log'::text AS source, kind, input_text AS text, output_text AS answer
      FROM public.app_usage_log WHERE kind IN ('answer', 'graph_turn')
    UNION ALL SELECT user_id, created_at, 'denver_note', 'note', note, NULL FROM public.app_denver_notes
    UNION ALL SELECT user_id, created_at, 'account_event', event, detail, NULL FROM public.app_audit_log
    UNION ALL SELECT user_id, created_at, 'upload', file_format, file_name, NULL FROM user_research.uploaded_files WHERE user_id IS NOT NULL
    UNION ALL SELECT user_id, created_at, 'kg_turn', status, question, answer FROM kg_research.oracle_turns WHERE user_id IS NOT NULL
    UNION ALL SELECT user_id, created_at, 'kg_feedback', coalesce(rating, category), comment, NULL FROM kg_research.feedback WHERE user_id IS NOT NULL
    UNION ALL SELECT user_id, created_at, 'research_session', 'consent', consent_version, NULL FROM user_research.sessions WHERE user_id IS NOT NULL
  ) l ON l.user_id = u.id;

CREATE OR REPLACE VIEW public.v_user_summary AS
  SELECT u.id AS user_id, u.email, u.display_name, u.organization, u.job_title, u.created_at,
         count(*) FILTER (WHERE a.source = 'account_log')       AS questions,
         count(*) FILTER (WHERE a.source = 'kg_turn')           AS kg_turns,
         count(*) FILTER (WHERE a.source = 'denver_note')       AS notes,
         count(*) FILTER (WHERE a.source = 'upload')            AS uploads,
         count(*) FILTER (WHERE a.source = 'account_event')     AS account_events,
         max(a.at)                                              AS last_activity
  FROM public.app_users u LEFT JOIN public.v_user_activity a ON a.user_id = u.id
  GROUP BY u.id;
