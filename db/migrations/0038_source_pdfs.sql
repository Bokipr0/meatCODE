-- Last updated: 2026-11-30 UTC · Claude (Fable 5.2) · NEW — full-text PDF of each source, one row per source
--
-- Filled by pipeline/fetch_source_pdfs.py. Each row hangs off exactly one `sources` row (PRIMARY KEY = FOREIGN KEY), so a
-- paper's PDF is "its own data point": joined by source_id, removed with its source.
--
-- access_basis says WHY we may hold the file, and decides who may be shown it:
--   open_access    a free copy with a licence (Unpaywall / Europe PMC / an open publisher) — may be served to users
--   institutional  obtained through Lior's university subscription — a personal licence: keep PRIVATE. Never serve the
--                  file or long verbatim passages to other people; use `source_pdfs_shareable` for anything user-facing.
--
-- Idempotent and additive. Not applied automatically: the script creates these objects on the branch it writes to.
CREATE TABLE IF NOT EXISTS source_pdfs (
    source_id       BIGINT      PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,
    doi             TEXT,
    pdf             BYTEA       NOT NULL,
    sha256          TEXT        NOT NULL,
    byte_size       INTEGER     NOT NULL,
    page_count      INTEGER,
    full_text       TEXT,
    access_basis    TEXT        NOT NULL CHECK (access_basis IN ('open_access', 'institutional')),
    license         TEXT,
    oa_status       TEXT,
    origin          TEXT        NOT NULL,
    pdf_url         TEXT,
    fetched_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    fetcher_version TEXT,
    CONSTRAINT source_pdfs_size_matches CHECK (byte_size = octet_length(pdf))
);

-- PDFs are already compressed: store the bytes out of line without a second compression pass.
ALTER TABLE source_pdfs ALTER COLUMN pdf SET STORAGE EXTERNAL;

CREATE INDEX IF NOT EXISTS source_pdfs_access_basis_idx ON source_pdfs (access_basis);
CREATE INDEX IF NOT EXISTS source_pdfs_sha256_idx ON source_pdfs (sha256);

-- One row per source for the LAST attempt that did not produce a PDF, so a re-run can skip what is known to be closed.
CREATE TABLE IF NOT EXISTS source_pdf_attempts (
    source_id    BIGINT      PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,
    status       TEXT        NOT NULL,
    detail       TEXT,
    attempted_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- What user-facing code should read: open-access copies only, without the heavy bytes column.
CREATE OR REPLACE VIEW source_pdfs_shareable AS
    SELECT source_id, doi, sha256, byte_size, page_count, full_text, license, oa_status, origin, pdf_url, fetched_at
      FROM source_pdfs
     WHERE access_basis = 'open_access';
