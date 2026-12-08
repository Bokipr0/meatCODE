-- Last updated: 2026-12-08 22:15 UTC · Claude (Opus 5.5) · first version: every file the intake and audit services keep on their Render disks, mirrored in Neon (Lior: "make sure no data is being kept in the Render service storage")
-- Run on the kg-lightrag branch ONLY (br-crimson-fog-alm2s63w), database neondb, as the owner. Idempotent; adds, never removes.
-- Written by infra/kg-intake/disk_mirror.py (in the intake and audit images). A Render disk is then scratch space:
-- a service that starts on an empty disk rebuilds it from these rows (and the intake its unfinished PDFs from pdf_source).
CREATE TABLE IF NOT EXISTS knowledge_graph.service_file (
  service     text        NOT NULL CHECK (service IN ('kg-intake', 'kg-audit')),
  path        text        NOT NULL CHECK (path <> '' AND path !~ '(^/|(^|/)\.\.(/|$)|\\)'),   -- relative to the service's /data
  content     bytea       NOT NULL,                  -- kept after a deletion, so a removed file can still be recovered
  size_bytes  bigint      NOT NULL CHECK (size_bytes >= 0),
  sha256      text        NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  modified_at timestamptz,                           -- the file's time on the disk
  synced_at   timestamptz NOT NULL DEFAULT now(),
  deleted_at  timestamptz,                           -- set when the service removed the file; a rebuild skips it
  PRIMARY KEY (service, path),
  CHECK (octet_length(content) = size_bytes)
);
COMMENT ON TABLE knowledge_graph.service_file IS
  'Mirror of the files the KG intake (GROBID TEI/body text, claim files, paper ledger, upload records, audit log, pause state, overlap inventory) and the KG audit service (audit.sqlite) keep on their Render disks. The disk is rebuilt from here when empty.';

-- The services log in as kg_intake_writer (intake: KG_PDF_DATABASE_URL; audit: the same value as KG_FILES_DATABASE_URL).
GRANT SELECT, INSERT, UPDATE ON knowledge_graph.service_file TO kg_intake_writer;
-- Rebuilding an empty intake disk puts the unfinished papers' PDFs back in its inbox, and a reviewer can still open a
-- finished paper's PDF once the disk no longer holds it. (The intake disk held every PDF already; same exposure.)
GRANT SELECT (pdf, file_name) ON knowledge_graph.pdf_source TO kg_intake_writer;
