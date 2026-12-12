-- 0046 · 2026-12-12 UTC · Claude (Fable 5.2) · blind test of the two Oracles behind one Ask box (switch oracle_ab).
-- Lior, 12 Dec 2026: every question is answered by both engines (corpus = classic Oracle, graph = Knowledge Graph
-- Oracle); the tester sees one answer, and after every two answers both side by side with a vote. See
-- server/oracle_ab.py and platform_docs/ORACLE_AB_TEST.md. Idempotent and additive.
-- Apply to the database the STAGING server uses (Neon branch dev, database neondb). Not for production.
CREATE SCHEMA IF NOT EXISTS oracle_ab;

-- One row per tester: the signed-in person (u:<id>) or an ID derived from a random browser token (s:<hash>).
CREATE TABLE IF NOT EXISTS oracle_ab.tester (
    tester_key         TEXT PRIMARY KEY,
    tester_code        TEXT,                                   -- the personal link code (?t=<code>), when there is one
    consent_version    TEXT,
    consented_at       TIMESTAMPTZ,
    visible_engine     TEXT NOT NULL DEFAULT 'corpus' CHECK (visible_engine IN ('corpus', 'graph')),
    singles_since_pair INTEGER NOT NULL DEFAULT 0 CHECK (singles_since_pair >= 0),
    first_seen_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per question. slot_a / slot_b say which engine was shown as Answer A and Answer B (never sent to the page).
CREATE TABLE IF NOT EXISTS oracle_ab.turn (
    turn_id        UUID PRIMARY KEY,
    tester_key     TEXT NOT NULL REFERENCES oracle_ab.tester(tester_key) ON DELETE CASCADE,
    tester_code    TEXT,
    environment    TEXT NOT NULL,
    question       TEXT NOT NULL CHECK (char_length(question) BETWEEN 1 AND 2000),
    planned_mode   TEXT NOT NULL CHECK (planned_mode IN ('single', 'paired')),
    mode           TEXT CHECK (mode IN ('single', 'paired')),  -- what was shown; NULL = no answer
    visible_engine TEXT NOT NULL CHECK (visible_engine IN ('corpus', 'graph')),
    shown          JSONB NOT NULL DEFAULT '[]'::jsonb,
    slot_a         TEXT CHECK (slot_a IN ('corpus', 'graph')),
    slot_b         TEXT CHECK (slot_b IN ('corpus', 'graph')),
    pair_after     INTEGER,
    error          TEXT,
    total_ms       INTEGER,
    server_commit  TEXT,
    flags          JSONB NOT NULL DEFAULT '{}'::jsonb,
    asked_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    answered_at    TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS oracle_ab_turn_tester_time_idx ON oracle_ab.turn (tester_key, asked_at DESC);

-- Both engines' answers for every question, shown or not.
CREATE TABLE IF NOT EXISTS oracle_ab.answer (
    turn_id    UUID NOT NULL REFERENCES oracle_ab.turn(turn_id) ON DELETE CASCADE,
    engine     TEXT NOT NULL CHECK (engine IN ('corpus', 'graph')),
    ok         BOOLEAN NOT NULL,
    short      TEXT,
    detail     TEXT,
    sources    JSONB NOT NULL DEFAULT '[]'::jsonb,
    error      TEXT,
    latency_ms INTEGER,
    extra      JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (turn_id, engine)
);

-- One vote per question: a preference on a paired question, a thumb on a single answer.
CREATE TABLE IF NOT EXISTS oracle_ab.vote (
    turn_id       UUID PRIMARY KEY REFERENCES oracle_ab.turn(turn_id) ON DELETE CASCADE,
    tester_key    TEXT NOT NULL,
    choice        TEXT NOT NULL CHECK (choice IN ('A', 'B', 'tie', 'both_bad', 'skip', 'up', 'down')),
    chosen_engine TEXT CHECK (chosen_engine IN ('corpus', 'graph')),
    reasons       JSONB NOT NULL DEFAULT '[]'::jsonb,
    comment       TEXT CHECK (comment IS NULL OR char_length(comment) <= 1000),
    decision_ms   INTEGER,
    voted_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    changed_at    TIMESTAMPTZ
);
