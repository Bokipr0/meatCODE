-- Last updated: 2026-12-01 UTC · Claude (Opus 5.5) · original intake PDFs stored in Neon (Lior's request)
-- Run on the kg-lightrag branch ONLY (br-crimson-fog-alm2s63w, endpoint ep-lucky-base-almg2v17). Idempotent.
-- Applied by infra/kg-intake/setup_pdf_store.py, which also gives the writer role its login password locally
-- (the password never appears in chat, logs or git).
CREATE SCHEMA IF NOT EXISTS knowledge_graph;   -- was kg_intake until 2026-12-01 (Lior: one schema for the graph and its source PDFs)

-- One row per uploaded PDF, written by the intake BEFORE the file enters the parsing queue.
CREATE TABLE IF NOT EXISTS knowledge_graph.pdf_source (
  sha256      text PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  file_name   text        NOT NULL,                 -- name in the intake inbox: <sha256[:12]>-<sanitised upload name>
  uploader    text,                                 -- name typed on the intake page
  rights      text,                                 -- rights basis if one was declared (optional since 2026-12-01)
  size_bytes  integer     NOT NULL CHECK (size_bytes > 0),
  pdf         bytea       NOT NULL,
  received_at timestamptz,                          -- when the intake accepted the upload
  stored_at   timestamptz NOT NULL DEFAULT now(),
  CHECK (octet_length(pdf) = size_bytes)
);
COMMENT ON TABLE knowledge_graph.pdf_source IS 'Original PDFs received by meatcode-kg-intake, stored before GROBID parsing. Candidate material, not canonical knowledge.';

-- Writer used by the Render intake service: may add PDFs and see which hashes exist; cannot read PDF bytes,
-- update, delete, or touch any other schema.
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'kg_intake_writer') THEN
    CREATE ROLE kg_intake_writer NOLOGIN;
  END IF;
END $$;
REVOKE ALL ON SCHEMA public FROM kg_intake_writer;
GRANT USAGE ON SCHEMA knowledge_graph TO kg_intake_writer;
GRANT INSERT ON knowledge_graph.pdf_source TO kg_intake_writer;
GRANT SELECT (sha256, size_bytes, stored_at) ON knowledge_graph.pdf_source TO kg_intake_writer;
ALTER ROLE kg_intake_writer SET search_path = knowledge_graph;

-- 2026-12-01 (Lior): each row also says where the paper stands, copied from the worker ledger by pdf_store.py.
ALTER TABLE knowledge_graph.pdf_source ADD COLUMN IF NOT EXISTS graph_status text NOT NULL DEFAULT 'waiting'
  CHECK (graph_status IN ('waiting','in_progress','in_graph','duplicate','held_for_review','failed'));
ALTER TABLE knowledge_graph.pdf_source ADD COLUMN IF NOT EXISTS status_detail text;       -- reason for a hold or failure
ALTER TABLE knowledge_graph.pdf_source ADD COLUMN IF NOT EXISTS doi text;                 -- DOI found by GROBID
ALTER TABLE knowledge_graph.pdf_source ADD COLUMN IF NOT EXISTS status_updated_at timestamptz;
GRANT SELECT (sha256, size_bytes, stored_at, graph_status, status_detail, doi, status_updated_at) ON knowledge_graph.pdf_source TO kg_intake_writer;
GRANT UPDATE (graph_status, status_detail, doi, status_updated_at) ON knowledge_graph.pdf_source TO kg_intake_writer;
