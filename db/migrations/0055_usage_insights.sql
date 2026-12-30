-- 0055 · 2026-12-29 UTC · Yochai (PM) with Claude (Opus 5.6) · usage and feedback dashboard: what was classified, the tasks drawn
-- from it, and who counts as team. Idempotent and additive.
-- Apply to the database DATABASE_URL of the STAGING service points at (Neon branch `dev`, database `neondb`).
-- Holds ids and labels only. No question, note, name or email is copied here: the text stays where it was logged, so its own
-- retention and deletion rules keep working.
BEGIN;
CREATE SCHEMA IF NOT EXISTS usage_insights;
REVOKE ALL ON SCHEMA usage_insights FROM PUBLIC;
CREATE TABLE IF NOT EXISTS usage_insights.task (
    id         TEXT PRIMARY KEY CHECK (id ~ '^t[0-9]{2,6}$'),
    title      TEXT NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
    kind       TEXT NOT NULL CHECK (kind IN ('bug','improvement')),
    priority   SMALLINT NOT NULL CHECK (priority BETWEEN 1 AND 3),
    status     TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','asana','done','no')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- item: q-less turn id for a question's topic; f-/n-/v- id for a note; q-<turn id> for feedback written inside a question.
CREATE TABLE IF NOT EXISTS usage_insights.label (
    item       TEXT NOT NULL CHECK (char_length(item) BETWEEN 1 AND 80),
    about      TEXT NOT NULL CHECK (about IN ('question','feedback')),
    topic      TEXT CHECK (topic IN ('chem','formulation','analytics','market','system','other')),
    kind       TEXT CHECK (kind IN ('bug','improvement','praise','other')),
    sentiment  TEXT CHECK (sentiment IN ('positive','neutral','negative')),
    theme      TEXT CHECK (theme IN ('sources','accuracy','fit','speed','depth','value','general')),
    task       TEXT REFERENCES usage_insights.task(id) ON DELETE SET NULL,
    model      TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (item, about),
    CHECK (about = 'question' OR (kind IS NOT NULL AND sentiment IS NOT NULL AND theme IS NOT NULL))
);
CREATE TABLE IF NOT EXISTS usage_insights.person (
    id         TEXT PRIMARY KEY CHECK (char_length(id) BETWEEN 1 AND 120),
    team       BOOLEAN NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS usage_insights.run (
    id          BIGSERIAL PRIMARY KEY,
    started_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    items       INTEGER NOT NULL DEFAULT 0,
    error       TEXT
);
COMMIT;
