# Local GROBID through Docker

_Last updated: 2026-11-19 15:50 UTC · Codex · documented Rebecca's priority PDF queue and overnight hold._

GROBID is available at **http://localhost:8070**. The container is named `meatcode-grobid`.
It parses PDFs into TEI XML. It is a separate ingestion service, not an LLM or vector database.

This setup reuses the already downloaded `grobid/grobid:0.8.2` image, pinned by digest. It runs
the amd64 image through Docker's emulation on this Apple Silicon Mac, with a 4 GiB memory limit,
two CPUs and a Docker health check. The HTTP port binds only to the local machine. No PDFs or
credentials are mounted into the container by default; a parsing request uploads its selected PDF
to this local service. Neither Neon nor LightRAG is modified by starting GROBID.

Start using `Release Center/start-grobid.command`, or run from the repository:

```sh
docker compose -f pipeline/grobid/compose.yaml up -d --wait --wait-timeout 240
curl --fail http://localhost:8070/api/isalive
docker compose -f pipeline/grobid/compose.yaml logs --tail 30
docker compose -f pipeline/grobid/compose.yaml stop
```

To parse one local PDF and retain TEI locally:

```sh
mkdir -p data/grobid
curl --fail --max-time 180 \
  -F 'input=@/absolute/path/paper.pdf' \
  -F consolidateHeader=0 -F consolidateCitations=0 \
  http://localhost:8070/api/processFulltextDocument \
  -o data/grobid/paper.tei.xml
```

Consolidation is disabled in this example, so external bibliographic consolidation is not
requested. Inspect parsing quality before extraction. Feed cleaned scientific sections into
LightRAG rather than blindly ingesting the entire TEI XML including its bibliography.

The Docker MCP `meatcode` profile now also contains a local GROBID adapter. It exposes health,
PDF listing and PDF parsing tools through the existing Codex `MCP_DOCKER` connection.
See [MCP setup and tools](mcp/README.md). Reload the MCP connection or restart Codex after setup.

Primary documentation:
[GROBID Docker](https://grobid.readthedocs.io/en/latest/Grobid-docker/),
[GROBID API](https://grobid.readthedocs.io/en/latest/Grobid-service/),
[Docker MCP Toolkit](https://docs.docker.com/ai/mcp-catalog-and-toolkit/get-started/).

## Verification

Verified 2026-10-20 21:03 UTC: health API returned `true`, version API returned `0.8.2` / revision
`a91ee48`, and one existing local PDF returned HTTP 200 with well-formed TEI XML
(26 body paragraphs, 62 bibliography entries, 96,780 bytes) in 27.64 seconds.
Smoke output and machine-readable check: ignored `data/grobid/`. This checks service operation,
not scientific extraction accuracy. Container remained healthy with no OOM kill/restart.

## Local PDF inbox and duplicate-safe batch worker

Place PDFs in the ignored local folder
`data/grobid/inbox/`. Start GROBID, the local LightRAG server and its model first. Then run:

```sh
python3 pipeline/grobid/batch_worker.py --once
python3 pipeline/grobid/batch_worker.py --watch
python3 pipeline/grobid/batch_worker.py --status
```

`--once` makes one pass; `--watch` checks for new PDFs every 60 seconds. The active macOS
LaunchAgent runs it in the background; no browser or terminal window is needed. The worker needs
GROBID at `127.0.0.1:8070`, LightRAG at `127.0.0.1:9621`, and the existing local LightRAG graph
snapshot at `~/LightRAG/rag_storage/kv_store_full_docs.json`. The Mac must stay awake.
It now submits at most one paper at a time and waits for a final LightRAG result; an extraction
failure or uncertain submission pauses further ingestion until the issue is resolved.
For the current Anthropic endpoint, the worker validates the configured cloud key before a new
paper is submitted. Its health check does not assume a healthy LightRAG server implies working
model authentication.

For background operation on this Mac, `python3 pipeline/grobid/background_worker.py prepare`
generates an ignored, credential-free LaunchAgent file under `data/grobid/batch/`.
`python3 pipeline/grobid/background_worker.py activate` installs and starts it at login, but only
after the extraction credential works, GROBID and LightRAG are reachable, and the ledger has no
failed or uncertain submissions. It was active on 2026-11-17, but the current user pause disables
the always-on watcher; do not reactivate it for the one-time overnight window. Docker Desktop,
Ollama and LightRAG must be running for
processing; the worker can wait for them without a browser window.

Before any LightRAG submission, the worker compares the PDF SHA-256, the **paper's own DOI from
the TEI header**, cleaned-text digest and substantial body-text overlap against both its SQLite
ledger and the current local LightRAG documents. Citation DOIs from the bibliography are never
used as the paper's identity. Identical files or the same DOI are marked duplicate and never
submitted; text overlap or a missing DOI is held for manual review. A timed-out/uncertain
submission is never retried automatically. `--status` lists these holds.

The ledger and outputs live under ignored `data/grobid/batch/`. A one-process lock prevents two
workers in this folder from racing. A LightRAG acceptance response is only `submitted`; the worker
uses `/documents/track_status/{track_id}` on later passes to mark `processed` or `failed`.
No Neon or canonical-data writes occur here. This gate protects submissions made through this
worker; direct uploads to the LightRAG web UI bypass it. Keep one controlled ingestion path for
the graph. Semantic identity can remain uncertain when metadata or OCR is wrong, so review held
papers before manually allowing them into a graph.

### Anthropic evidence-linked scientific claims (2026-11-19)

The watcher now extracts separate claim records **after GROBID parsing and duplicate checks,
before LightRAG submission**, using `claude-sonnet-4-6` through the existing Anthropic API
credential in the private LightRAG configuration. No local reasoning fallback is allowed.
GROBID itself identifies
document structure; it does not recognize scientific claims. The claim stage scans the
TEI body's paragraphs, table text and captions in bounded batches, selecting up to eight
important claims per batch. It is not an exhaustive claim-recall guarantee.

Each candidate retains a stable claim ID, DOI, local source ID, section, paragraph locator,
exact evidence quotation, subject/predicate/object, claim type and stated conditions (or NULL).
Quotations and condition phrases must occur in the referenced input paragraph or the candidate
is rejected. This proves textual grounding only, not scientific validity or correctness of a
paraphrase. All records remain `candidate` with `scientific_validity_verified=false`.

Structured records are retained locally at `data/grobid/batch/<PDF-SHA256>.anthropic.claims.json`, with
per-batch checkpoints beside them. They preserve assertions outside LightRAG's merged entity
descriptions. No automatic promotion to canonical Neon claims or validated graph assertions is
performed. LightRAG continues receiving the cleaned scientific body. A model/extraction error
holds the PDF for retry before graph submission; completed batches resume after interruption.
Existing papers are not silently re-uploaded to add claims. Earlier Qwen sidecars remain in
their original files for history; the new provider/version/model cache identity and separate
filenames prevent treating them as Claude output. Tonight's task will backfill missing Claude
claim records from retained TEI. Quote validation still does not establish scientific validity.

The base LightRAG LLM and extract/keyword/query/vision roles use the same existing Anthropic
Sonnet endpoint. The installed client uses its `openai` compatibility binding with
`https://api.anthropic.com/v1/`; the provider is Anthropic, not OpenAI. Before submission the
worker checks both the environment configuration and the server's loaded role configuration,
so an old Qwen keyword role or missing runtime configuration blocks ingestion. A paused server
is not restarted just to apply settings; tonight's task must restart it and verify all roles
before any new submission or failed-document retry. Ollama is retained only for `bge-m3`
embeddings, not claim extraction or semantic reasoning.

### User pause and evening-only run (2026-11-19)

The user paused daytime ingestion. The macOS LaunchAgent is disabled/unloaded, the current
LightRAG pipeline was gracefully cancelled, local models were unloaded and GROBID was stopped.
Files, tracked document identities and extraction checkpoints remain intact. A cancelled job
can be resumed through LightRAG's failed-document recovery rather than uploaded again.

`data/grobid/batch/pause.json` persists this instruction. The worker checks it before processing
and claim extraction checks it before each local model call. `paused=true` blocks work; a
scheduled resume can set `paused=false` with timezone-aware `resume_not_before` / `resume_until`
bounds. Missing/invalid policy contents fail closed. Tonight's one-time scheduled task starts
at 22:00 Europe/Zurich and is instructed to stop by 06:00, retaining unfinished checkpoints.
Do not restore an always-on login worker when resuming this scheduled window.

The one-time run uses `pipeline/grobid/overnight.py --supervise`, with checkpoints and private
status files under `data/grobid/scheduled-20261119/`. Its supervisor holds a separate run lock,
and the ingestion child holds the ordinary `worker.lock`; the login LaunchAgent stays disabled.
At the cutoff it persists the pause, terminates its worker/download processes, gracefully cancels
LightRAG ingestion, unloads only currently loaded Ollama models and stops GROBID. Caffeinate is
scoped to the supervisor's lifetime. No recurring monitor or daytime auto-start is installed.

The original 60-paper manifest is checksum-verified and explicitly selected rather than silently
expanding this run to every unrelated PDF subsequently staged in the inbox. The known interrupted
Rebecca track is reconciled under its original identity. The two KFO workbooks are preserved as
typed row JSONL with exact headers, values and source locators; 2,282 food-profile documents and
28 bounded odorant groups are a rebuildable LightRAG input projection. One profile and one odorant
group must finish ingestion before bulk table submission proceeds. This tests operational ingestion,
not scientific approval. Citation acquisition has its own resumable manifest, DOI/title checks,
duplicate hashes, bounded request attempts and access-error outcomes. Uncertain submissions stay
held; failed owned documents receive at most one explicit same-track retry during this run.

### Rebecca's priority Drive PDFs (2026-11-19)

All **528** PDFs in Rebecca's shared Drive tree, including books and manuals, are staged in the
ignored local `data/grobid/inbox/00_rebecca/` folder. The Drive provenance manifest is
`data/grobid/batch/rebecca_drive_manifest.json`. All 528 distinct Drive IDs have a local PDF with
the expected byte size and PDF header (total 1,651,295,853 bytes); no file was missing or invalid
at verification. The worker's sorted recursive scan encounters this folder before the ordinary
inbox. Staging alone does **not** mean the files have entered LightRAG or the canonical database.

The existing pause policy still controls ingestion. At the time of this check, one Rebecca PDF was
submitted to LightRAG and awaited final reconciliation; one executive summary was held for manual
identity review because GROBID found no reliable paper DOI. The remaining PDFs were staged only.
The worker checks exact PDF hash, paper DOI, cleaned body hash and text overlap before submission;
multiple copies of the same paper must not become separate graph evidence. A document without a
reliable identity is held instead of silently treated as a new paper. Cloud extraction may incur
provider charges once the overnight run starts. Confirm service and job status with
`python3 pipeline/grobid/batch_worker.py --status` before claiming graph completion.

GROBID handles PDFs, not `.xlsx`, `.csv`, or other spreadsheet formats. Those need a separate,
typed table parser and their own provenance and duplicate rules before any graph ingestion.

On 18 November, 60 additional source-matched PDFs (60 unique DOIs/hashes, about 243 MB) were
queued in `data/grobid/inbox`. Their database relevance scores are 75–95 and priority scores
66.2–88.6; these are ranking signals, not calibrated scientific confidence or approval. The
ignored acquisition manifest and access-problem report are under
`data/grobid/acquisition-20261118/`. The first new paper began processing before this claim stage
was enabled and its claims are being backfilled from retained TEI, without re-uploading it.

For a scientific graph's support count, use **distinct validated paper IDs** per claim or edge,
not the number of PDF uploads, chunks, mentions or LightRAG's native `weight` value. The existing
demo importer currently copies LightRAG's native edge weight; this worker does not change that
historical data or its meaning. A canonical projection must calculate support separately.

### First batch result (2026-11-17)

Ten inbox PDFs finished: three existing papers were skipped by DOI, and seven new papers were
processed. The five initially failed jobs were recovered under their original LightRAG track IDs
after the remote model credential was repaired. The two held files were replaced with
publisher-verified PDFs whose GROBID headers matched the intended DOI and title; originals are
preserved in `data/grobid/quarantine/`. The original `806.pdf` was a different document than its
manifest entry. There are now 12 processed LightRAG documents and no failures. The local candidate
graph grew from 5,101 nodes / 6,240 edges to 6,089 nodes / 7,644 edges. This measures graph size,
not scientific correctness. Neon and canonical knowledge were not updated.

The ignored ledger is `data/grobid/batch/papers.sqlite`; a paper-to-LightRAG-source lookup is
`data/grobid/batch/source_map.csv`. Verified pre- and post-batch snapshots are in
`data/backups/lightrag-before-grobid-batch-20261117/` and
`data/backups/lightrag-after-grobid-batch-20261117/` (the latter includes a SQLite ledger backup).
