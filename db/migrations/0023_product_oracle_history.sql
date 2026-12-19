-- 0023 — Canonical product Oracle history, separate from consent-based research (2026-10-30).
-- Additive only: no scientific or user_research rows/columns are changed.
-- Browser clients are represented by a one-way SHA-256 reference; raw browser tokens are never stored.
-- Conversations are archived, not content-deleted, when removed from the sidebar.
-- Applied and verified on Neon development and production: 2026-10-30.
BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '15s';

CREATE SCHEMA IF NOT EXISTS product_history;
REVOKE ALL ON SCHEMA product_history FROM PUBLIC;

CREATE TABLE IF NOT EXISTS product_history.browser_clients (
    client_ref text PRIMARY KEY CHECK (client_ref ~ '^[0-9a-f]{64}$'),
    created_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS product_history.oracle_conversations (
    client_ref text NOT NULL REFERENCES product_history.browser_clients(client_ref) ON DELETE CASCADE,
    conversation_id text NOT NULL CHECK (char_length(conversation_id) BETWEEN 1 AND 96),
    first_question text NOT NULL CHECK (char_length(first_question) BETWEEN 1 AND 12000),
    title text CHECK (title IS NULL OR char_length(title) BETWEEN 1 AND 120),
    pinned boolean NOT NULL DEFAULT false,
    archived_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (client_ref, conversation_id)
);

CREATE TABLE IF NOT EXISTS product_history.oracle_turns (
    client_ref text NOT NULL,
    conversation_id text NOT NULL,
    turn_id text NOT NULL CHECK (char_length(turn_id) BETWEEN 1 AND 96),
    turn_index integer NOT NULL CHECK (turn_index BETWEEN 1 AND 1000000),
    question text NOT NULL CHECK (char_length(question) BETWEEN 1 AND 12000),
    answer text NOT NULL DEFAULT '' CHECK (char_length(answer) <= 64000),
    source_ids bigint[] NOT NULL DEFAULT '{}' CHECK (cardinality(source_ids) <= 100),
    status text NOT NULL CHECK (status IN ('submitted','complete','failed','clarification','interrupted')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (client_ref, conversation_id, turn_id),
    UNIQUE (client_ref, conversation_id, turn_index),
    FOREIGN KEY (client_ref, conversation_id)
      REFERENCES product_history.oracle_conversations(client_ref, conversation_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ph_oracle_recent
    ON product_history.oracle_conversations(client_ref, updated_at DESC)
    WHERE archived_at IS NULL;
CREATE INDEX IF NOT EXISTS ph_oracle_turn_order
    ON product_history.oracle_turns(client_ref, conversation_id, turn_index);

REVOKE ALL ON ALL TABLES IN SCHEMA product_history FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA product_history FROM PUBLIC;

COMMENT ON SCHEMA product_history IS
  'Core product persistence for browser-scoped Oracle history; independent of optional user_research consent and retention.';
COMMENT ON TABLE product_history.oracle_conversations IS
  'Canonical browser-scoped Oracle conversations. Sidebar removal archives a conversation without erasing its turns.';
COMMENT ON TABLE product_history.oracle_turns IS
  'Canonical Oracle questions, answers and source IDs. Research copies, when consented, remain independent.';
COMMIT;
