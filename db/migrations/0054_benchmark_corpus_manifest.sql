-- 0054 · Last updated: 2026-12-20 00:00 UTC · Claude (Sonnet 5.5, advisory 2 fork) · the frozen list of papers behind the benchmark cell "classic-partial"
-- (decisions D29, D35, 20 Dec 2026). The cell answers from the papers the knowledge graph shares with the classic database, picked by
-- THIS LIST and not by the relevance gate. Lior, 20 Dec: the 61 graph papers that are not in `sources` (intake uploads whose open-access
-- status is unchecked) stay out; they are recorded here as excluded so a run can check afterwards that no answer used them.
--   * benchmark.corpus_manifest         : one row per graph paper: its DOI, its `sources` id (NULL when it is not in `sources`),
--                                         the graph's file hash (the graph names a document "doi-" + the first 20 hex characters of
--                                         SHA-256(DOI)), whether it is excluded and why, and the hashes of the stored PDF and text.
--   * benchmark.corpus_manifest_summary : per corpus_id, the number included and excluded and manifest_sha256, a hash over the
--                                         included rows (source id : pdf sha256 : text sha256, ordered by source id). The server puts
--                                         it in every benchmark report; the loader pipeline/benchmark_corpus.py computes the same value.
-- The DATA (which papers) lives only in the database; no list of DOIs or ids is in the repository.
-- Additive and idempotent: a new schema, nothing existing is read or changed. Apply to the STAGING database only (Neon branch dev,
-- database neondb); never to production. Until it is applied and loaded, the benchmark cell classic-partial answers 503.
CREATE SCHEMA IF NOT EXISTS benchmark;

CREATE TABLE IF NOT EXISTS benchmark.corpus_manifest (
    corpus_id        TEXT        NOT NULL,                       -- 'classic-partial'
    doi              TEXT        NOT NULL,                       -- lower case, no resolver prefix
    source_id        INTEGER,                                    -- sources.id; NULL for a paper that is not in the classic database
    graph_file_hash  TEXT        NOT NULL,                       -- first 20 hex characters of SHA-256(doi): the graph file is doi-<hash>
    in_graph         BOOLEAN     NOT NULL DEFAULT TRUE,
    excluded         BOOLEAN     NOT NULL DEFAULT FALSE,
    exclusion_reason TEXT,
    pdf_sha256       TEXT,                                       -- source_pdfs.sha256 of the stored PDF, when there is one
    text_sha256      TEXT,                                       -- SHA-256 of the stored full text, when there is one
    frozen_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (corpus_id, doi),
    CONSTRAINT corpus_manifest_included_has_source CHECK (excluded OR source_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS corpus_manifest_source_idx ON benchmark.corpus_manifest (corpus_id, source_id);
CREATE INDEX IF NOT EXISTS corpus_manifest_hash_idx   ON benchmark.corpus_manifest (graph_file_hash);

CREATE OR REPLACE VIEW benchmark.corpus_manifest_summary AS
SELECT corpus_id,
       count(*) FILTER (WHERE NOT excluded)                         AS included,
       count(*) FILTER (WHERE excluded)                             AS excluded,
       encode(sha256(convert_to(string_agg(source_id::text || ':' || coalesce(pdf_sha256, '') || ':' || coalesce(text_sha256, ''), ',' ORDER BY source_id)
                                FILTER (WHERE NOT excluded), 'UTF8')), 'hex') AS manifest_sha256,
       min(frozen_at)                                               AS frozen_at
FROM benchmark.corpus_manifest
GROUP BY corpus_id;
