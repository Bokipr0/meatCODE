-- Last updated: 2026-12-12 15:00 UTC · Claude (Sonnet 5.5) · header comment only: documents the column-level SELECT on app_users(id) that the per-user maintenance loop needs (executable SQL unchanged since 2026-12-10). 0047 = the 0039 draft finalised (renumbered; composite tenant FKs; consent guards; no global vector index). Applied ONLY to scratch databases (a Neon branch and a local throw-away cluster); NOT applied to dev or production.
-- 0047 · 2026-12-10 · Claude (Sonnet 5.5) for Lior · per-user memory service tables (flag: user_memory, off in dev and prod until released).
--
-- Principles (AGENT_BRIEF.md): every import is explicit and has its own consent record; distilled facts are stored, not
-- transcripts; raw uploads are short-lived; everything is scoped to one app_users row; nothing here is ever written to,
-- or read by, the shared LightRAG graph or the shared corpus.
--
-- WHERE TO APPLY: the ACCOUNTS database (Neon branch `user-accounts`: accounts_dev, then accounts_prod), because that is
-- where app_users is authoritative and where per-person data is kept out of the scientific database (CLAUDE.md,
-- platform_docs/USER_LANDING_AND_PROFILE.md). NOT the scientific database (neondb), whose app_users is a legacy copy.
-- Depends on: 0031 (public.app_users). pgvector is NOT installed in accounts_dev / accounts_prod today (checked 2026-12-10),
-- so the CREATE EXTENSION below will install it there (Neon ships 0.8.x; vector(1024) = bge-m3). The draft's "depends on
-- 0015" was wrong: 0015 is the LightRAG demo import, unrelated.
-- Apply order: a Neon BRANCH with SYNTHETIC users (tests/test_memory_rls_isolation.py), then accounts_dev. Production only on
-- Lior's go-ahead. Idempotent and additive (safe to re-run).
--
-- CHANGES FROM THE 0039 DRAFT (each is reversible by a later migration):
--   1. Composite foreign keys (import_id, user_id) -> memory_imports (id, user_id) on raw and facts. A plain import_id FK is
--      checked WITHOUT row-level security, so with it user A could attach a row to user B's import (and probe whether a
--      given import id exists). The composite key makes "same owner" a database fact, not just a service rule.
--   2. Consent guards (triggers): consent fields can never be edited after insert; import status only moves forward and
--      'deleted' is terminal; a fact's category must be one the import was consented to.
--   3. memory_imports has NO delete policy: the row is the proof of consent and of deletion and the service never hard-deletes
--      it (deleting an account still cascades, because referential actions are not subject to row-level security).
--   4. The global HNSW index on facts.embedding is dropped from the schema. Retrieval is always one user's own few rows.
--      Measured on synthetic data (tests/memory_hnsw_post_filter_experiment.py, 20 users x 300 facts, pgvector 0.8.7, LIMIT 10):
--      with the draft's index present the planner IGNORED it and used the (user_id, status) btree (complete, exact results), so
--      the index was pure write/storage cost; when it was FORCED to be the only path, pgvector filtered by user AFTER the
--      nearest-neighbour search and 18 of 20 users got fewer than 10 rows (mean 1.0). So the index was either unused or
--      harmful at this scale. Not measured: much larger per-user volumes. Revisit with a per-user strategy only if they appear.
--   5. Extra CHECKs (committed/deleted/accepted need their timestamp, non-empty fact text) and an index on
--      memory_access_log (created_at) for the 90-day purge.
--
-- ROW-LEVEL SECURITY (section 6) is a second lock behind the service's own checks. It protects against a missing WHERE in the
-- service, not against a compromised service role (any session can set its own app.user_id). Ops step, NOT part of this
-- migration (AGENT_BRIEF.md, open decision 2): create a dedicated LOGIN role with NOSUPERUSER NOBYPASSRLS for the service
-- (Neon's owner role and every neon_superuser member bypass RLS, so RLS never applies to them), and grant it ONLY:
--   GRANT USAGE ON SCHEMA memory_module TO <service_role>;
--   GRANT SELECT, INSERT, UPDATE ON memory_module.memory_imports TO <service_role>;        -- no DELETE, no TRUNCATE
--   GRANT SELECT, INSERT, UPDATE, DELETE ON memory_module.memory_import_raw, memory_module.memory_facts,
--         memory_module.memory_profile, memory_module.memory_access_log TO <service_role>;
--   GRANT USAGE ON SEQUENCE memory_module.memory_facts_id_seq, memory_module.memory_access_log_id_seq TO <service_role>;
-- The service sets the user per TRANSACTION with   SELECT set_config('app.user_id', '<id>', true)   (parameterised, local to
-- the transaction; never a plain SET, which would leak across pooled connections).
-- KNOWN LIMIT: with no app.user_id the policy matches nothing, so cross-user maintenance jobs (expire drafts and raw uploads,
-- decay weights, 90-day log purge) run as that role would silently affect 0 rows. server/memory/service.py therefore runs
-- them as a PER-USER LOOP (one transaction per user, app.user_id set each time). To list the users that loop needs ONE more
-- grant, column-level so the service role can never read emails or password hashes:
--   GRANT SELECT (id) ON public.app_users TO <service_role>;                               -- maintenance loop only
-- Whether maintenance should instead run through a separate path is a decision for Lior (see the report), not settled here.

BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '30s';

CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS memory_module;

-- 1. One row per import = one consent event. Consent fields never change after insert (trigger below); only status moves.
CREATE TABLE IF NOT EXISTS memory_module.memory_imports (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         BIGINT      NOT NULL REFERENCES public.app_users(id) ON DELETE CASCADE,
    source          TEXT        NOT NULL CHECK (source IN ('paste', 'export_file', 'connected')),
    source_label    TEXT,                                   -- user-visible, e.g. "ChatGPT export, Dec 2026"
    categories      TEXT[]      NOT NULL
                    CHECK (cardinality(categories) > 0
                           AND categories <@ ARRAY['persona','interests','vocabulary','style','sensitive']),
    policy_version  TEXT        NOT NULL,                   -- the consent text the user actually saw
    consented_at    TIMESTAMPTZ NOT NULL,
    status          TEXT        NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'committed', 'discarded', 'deleted')),
    facts_proposed  INTEGER     NOT NULL DEFAULT 0 CHECK (facts_proposed >= 0),
    facts_accepted  INTEGER     NOT NULL DEFAULT 0 CHECK (facts_accepted >= 0),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    committed_at    TIMESTAMPTZ,
    deleted_at      TIMESTAMPTZ,                            -- row is kept as proof of consent + deletion; its content is gone
    UNIQUE (id, user_id),                                   -- target of the composite tenant keys below
    CHECK (status <> 'committed' OR committed_at IS NOT NULL),
    CHECK (status <> 'deleted'   OR deleted_at   IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS memory_imports_user_idx ON memory_module.memory_imports (user_id, created_at DESC);

-- Consent guard: the record of what the user agreed to can never be rewritten, and an import's life only moves forward
-- (draft -> committed | discarded -> deleted; 'deleted' is terminal). Everything else on the row (counts, label) may change.
CREATE OR REPLACE FUNCTION memory_module.memory_imports_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.id             IS DISTINCT FROM OLD.id
       OR NEW.user_id        IS DISTINCT FROM OLD.user_id
       OR NEW.source         IS DISTINCT FROM OLD.source
       OR NEW.categories     IS DISTINCT FROM OLD.categories
       OR NEW.policy_version IS DISTINCT FROM OLD.policy_version
       OR NEW.consented_at   IS DISTINCT FROM OLD.consented_at
       OR NEW.created_at     IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'memory_imports: consent fields are immutable (import %)', OLD.id
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
           (OLD.status = 'draft'                  AND NEW.status IN ('committed', 'discarded', 'deleted'))
        OR (OLD.status IN ('committed', 'discarded') AND NEW.status = 'deleted')) THEN
        RAISE EXCEPTION 'memory_imports: status may not move from % to % (import %)', OLD.status, NEW.status, OLD.id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER memory_imports_guard
    BEFORE UPDATE ON memory_module.memory_imports
    FOR EACH ROW EXECUTE FUNCTION memory_module.memory_imports_guard();

-- 2. Raw upload, kept only until expires_at (default 24h, user may choose shorter). Own table so it can be purged alone.
CREATE TABLE IF NOT EXISTS memory_module.memory_import_raw (
    import_id   UUID        PRIMARY KEY,
    user_id     BIGINT      NOT NULL REFERENCES public.app_users(id) ON DELETE CASCADE,
    content     TEXT        NOT NULL,                       -- already minimised (identifiers stripped) before insert
    expires_at  TIMESTAMPTZ NOT NULL DEFAULT now() + interval '24 hours',
    FOREIGN KEY (import_id, user_id) REFERENCES memory_module.memory_imports (id, user_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS memory_import_raw_expires_idx ON memory_module.memory_import_raw (expires_at);

-- 3. Facts. 'draft' rows are the short-lived pre-commit state (not used by the Oracle, expire if import is abandoned);
--    'accepted' rows are live; 'paused' rows are kept but ignored. Rejected candidates are DELETED, not kept.
CREATE TABLE IF NOT EXISTS memory_module.memory_facts (
    id               BIGSERIAL   PRIMARY KEY,
    user_id          BIGINT      NOT NULL REFERENCES public.app_users(id) ON DELETE CASCADE,
    import_id        UUID        NOT NULL,
    kind             TEXT        NOT NULL CHECK (kind IN ('persona','interest','term','style','avoid','snippet')),
    category         TEXT        NOT NULL CHECK (category IN ('persona','interests','vocabulary','style','sensitive')),
    text             TEXT        NOT NULL CHECK (length(btrim(text)) > 0),   -- the distilled fact, in the user's own words where possible
    support_snippet  TEXT,                                  -- short source excerpt shown at review; cleared on accept
    weight           REAL        NOT NULL DEFAULT 0.5 CHECK (weight BETWEEN 0 AND 1),       -- decays over time (service job)
    confidence       REAL        CHECK (confidence BETWEEN 0 AND 1),
    status           TEXT        NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'accepted', 'paused')),
    user_edited      BOOLEAN     NOT NULL DEFAULT FALSE,
    graph_entity_ids TEXT[]      NOT NULL DEFAULT '{}',     -- LightRAG entity names this fact links to (read-only link, never a write to the graph)
    embedding        vector(1024),                          -- bge-m3; computed only when accepted. No global ANN index: see header, change 4.
    expires_at       TIMESTAMPTZ,                           -- drafts only
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    accepted_at      TIMESTAMPTZ,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_used_at     TIMESTAMPTZ,
    FOREIGN KEY (import_id, user_id) REFERENCES memory_module.memory_imports (id, user_id) ON DELETE CASCADE,
    CHECK (status <> 'draft'    OR expires_at  IS NOT NULL),
    CHECK (status <> 'accepted' OR accepted_at IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS memory_facts_user_status_idx  ON memory_module.memory_facts (user_id, status);
CREATE INDEX IF NOT EXISTS memory_facts_import_idx       ON memory_module.memory_facts (import_id);
CREATE INDEX IF NOT EXISTS memory_facts_draft_expiry_idx ON memory_module.memory_facts (expires_at) WHERE status = 'draft';

-- Consent guard: a fact may only be in a category its import was consented to (hard rule 4: consent is per import).
CREATE OR REPLACE FUNCTION memory_module.memory_facts_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM memory_module.memory_imports i
                    WHERE i.id = NEW.import_id AND i.user_id = NEW.user_id AND NEW.category = ANY (i.categories)) THEN
        RAISE EXCEPTION 'memory_facts: category "%" was not consented to in import %', NEW.category, NEW.import_id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
CREATE OR REPLACE TRIGGER memory_facts_guard
    BEFORE INSERT OR UPDATE OF category, import_id, user_id ON memory_module.memory_facts
    FOR EACH ROW EXECUTE FUNCTION memory_module.memory_facts_guard();

-- 4. The current profile package. `version` bumps on every change; caches key on (user_id, version).
CREATE TABLE IF NOT EXISTS memory_module.memory_profile (
    user_id                  BIGINT      PRIMARY KEY REFERENCES public.app_users(id) ON DELETE CASCADE,
    version                  INTEGER     NOT NULL DEFAULT 1 CHECK (version >= 1),
    summary                  TEXT,                          -- short persona summary injected into prompts
    profile                  JSONB       NOT NULL DEFAULT '{}'::jsonb,   -- persona / interests / settled / style, derived from accepted facts
    personalization_enabled  BOOLEAN     NOT NULL DEFAULT TRUE,          -- the user's pause switch; FALSE = no pack is ever served
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 5. Who read what. Stores fact ids, never fact text. Purged by the service after 90 days.
CREATE TABLE IF NOT EXISTS memory_module.memory_access_log (
    id               BIGSERIAL   PRIMARY KEY,
    user_id          BIGINT      NOT NULL REFERENCES public.app_users(id) ON DELETE CASCADE,
    agent            TEXT        NOT NULL,                  -- query_rewriter | retriever | answer_writer | ...
    task             TEXT,                                  -- a short label of the task, never the user's question text
    fact_ids         BIGINT[]    NOT NULL DEFAULT '{}',
    profile_version  INTEGER,
    request_id       TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS memory_access_log_user_idx    ON memory_module.memory_access_log (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS memory_access_log_created_idx ON memory_module.memory_access_log (created_at);   -- the 90-day purge

-- 6. Row-level security as a second lock behind the service's own checks (see header for the ops step and its limits).
--    The service sets `app.user_id` per transaction. Unset or empty = no rows (fail closed); a non-numeric value errors.
--    FORCE applies the policies to the table owner too, but NOT to superusers or BYPASSRLS roles.
--    memory_imports gets select / insert / update policies and deliberately NO delete policy (header, change 3).
DO $$
DECLARE
    t    TEXT;
    cond TEXT := 'user_id = NULLIF(current_setting(''app.user_id'', true), '''')::bigint';
BEGIN
    FOREACH t IN ARRAY ARRAY['memory_imports','memory_import_raw','memory_facts','memory_profile','memory_access_log'] LOOP
        EXECUTE format('ALTER TABLE memory_module.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE memory_module.%I FORCE ROW LEVEL SECURITY', t);
    END LOOP;

    FOREACH t IN ARRAY ARRAY['memory_import_raw','memory_facts','memory_profile','memory_access_log'] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'memory_module' AND tablename = t AND policyname = 'own_rows') THEN
            EXECUTE format('CREATE POLICY own_rows ON memory_module.%I USING (%s) WITH CHECK (%s)', t, cond, cond);
        END IF;
    END LOOP;

    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'memory_module' AND tablename = 'memory_imports' AND policyname = 'own_select') THEN
        EXECUTE format('CREATE POLICY own_select ON memory_module.memory_imports FOR SELECT USING (%s)', cond);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'memory_module' AND tablename = 'memory_imports' AND policyname = 'own_insert') THEN
        EXECUTE format('CREATE POLICY own_insert ON memory_module.memory_imports FOR INSERT WITH CHECK (%s)', cond);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'memory_module' AND tablename = 'memory_imports' AND policyname = 'own_update') THEN
        EXECUTE format('CREATE POLICY own_update ON memory_module.memory_imports FOR UPDATE USING (%s) WITH CHECK (%s)', cond, cond);
    END IF;
END $$;

COMMIT;
