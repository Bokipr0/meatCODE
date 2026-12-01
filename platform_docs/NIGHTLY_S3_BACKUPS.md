# Nightly backups to S3: databases and code

_Last updated: 2026-12-01 18:25 UTC · Lior with Claude (Fable 5.2) · hourly graph-to-Neon sync (in-place update); whole-graph load verified live · prev: 2026-12-01 14:35 UTC · Claude (Opus 5.5) · one dated folder per night (nightly/YYYY-MM-DD/)._

## What is automated

GitHub Actions runs `.github/workflows/nightly-neon-s3-backup.yml` every night at
**03:00 Israel time**, summer and winter. GitHub schedules only in UTC, so the workflow has two
entries (00:00 UTC for summer time, 01:00 UTC for winter time) and a first job, "gate", that lets
through only the one matching Israel's UTC offset on that date. GitHub may start a scheduled run
some minutes late; the gate decides by date, not by the clock, so a late start still runs.

The run creates separate custom-format Postgres archives for the scientific and private research
databases, validates each archive with `pg_restore --list`, uploads both with server-side
encryption, verifies the uploaded size/checksum metadata, and then uploads a shared manifest.

It also backs up the **code**: every branch and tag of this repository with full history, packed
into one file, `code.bundle`, verified with `git bundle verify` and uploaded beside the database
archives. The manifest lists its size, checksum and branch names under `code`. If the code step
fails, the database archives and the manifest are still stored and the run is marked failed.

The code backup contains only what is on GitHub. Files that exist only on a computer are not in it.

Each night has one folder, named by its date (UTC; the 03:00 Israel run falls on the same date):

`s3://BUCKET/meatcode/nightly/YYYY-MM-DD/` (e.g. `nightly/2026-12-01/`), so a month shows about 30 folders.

A second run on the same date (a manual re-run) writes into that night's folder; the files it replaces stay
available as older versions (S3 "Show versions") until the 31-day lifecycle removes them. S3 shows no date
next to a folder, only next to the files inside it; the folder name carries the date. The first run
(1 Dec 2026) used the older layout `nightly/2026/12/01/20261201T…Z/`.

The stable recovery pointer is:

`s3://BUCKET/meatcode/latest/manifest.json`

S3 versioning preserves earlier values of the stable manifest. The initial lifecycle keeps
nightly archives for 31 days. Longer weekly/monthly retention should use separate prefixes so
private research data never outlives its approved retention period.

## One-time activation

### Live AWS resources (created 2026-10-31)

- Bucket: `meatcode-neon-backups-eu-c8f4a219` in `eu-central-1` (Frankfurt).
- Bucket controls: private/public-access-blocked, SSE-S3 encrypted, and versioned.
- Lifecycle: current nightly archives and their older versions expire after 31 days; older
  versions of the stable `latest/manifest.json` pointer expire after 31 days.
- GitHub OIDC provider: `https://token.actions.githubusercontent.com` with audience
  `sts.amazonaws.com`.
- IAM role: `meatcode-nightly-neon-backup`, restricted to `Bokipr0/meatCODE` on `main`.
- Inline policy: `WriteAndVerifyMeatCODEBackups`, limited to reading the bucket safety settings
  and reading/writing `meatcode/*`; it cannot delete objects.

The reusable CloudFormation definition in `infra/nightly-backup-s3.yaml` mirrors this setup for
future accounts. Do not deploy it into this account with the same names because the live resources
already exist.

### Remaining GitHub activation

1. Sync this repository's backup implementation to GitHub, including the workflow, backup runner,
   tests, documentation, and infrastructure template.
2. In GitHub repository settings, add these **Actions secrets**:
   - `SCIENCE_DATABASE_URL_UNPOOLED`: direct Neon URL for the production scientific database.
   - `RESEARCH_DATABASE_URL_UNPOOLED`: direct Neon URL for `research_prod`.
   - `BACKUP_AWS_ROLE_ARN`: the ARN of `meatcode-nightly-neon-backup` from AWS IAM (repository variable; it is an identifier, not a credential).
3. Add these **Actions variables**:
   - `BACKUP_S3_BUCKET`: `meatcode-neon-backups-eu-c8f4a219`.
   - `BACKUP_AWS_REGION`: `eu-central-1`.
4. Open GitHub → Actions → **Nightly backups to S3 (databases and code)** → **Run workflow**. Confirm that
   both database uploads and the manifest verification complete before relying on the schedule.

The database URLs must be Neon **direct/unpooled** URLs: their hostnames must not contain
`-pooler`. Secrets never appear in command arguments, manifests, or logs. AWS access uses
GitHub OIDC short-lived credentials; no permanent AWS access key is stored in GitHub.

## Knowledge graph (LightRAG)

The graph lives on the LightRAG service's disk on Render, which only that service can read. The nightly
job fetches the whole workspace (graph file, text chunks, vectors, document status) as one `kg.tar.gz`:

1. `infra/lightrag-cloud/kg_export.py` runs inside the LightRAG container and serves the workspace on port
   9700. Render routes only LightRAG's own port publicly, so 9700 is reachable from the private network alone.
   It requires the LightRAG API key.
2. The intake service exposes `GET /api/kg-export`, which streams that export. It accepts the machine key
   (`X-Intake-Key`) only; a person's sign-in is refused, because the archive holds the papers' text.
3. The job downloads it, reads the whole archive back (every JSON file parses, the graph has nodes),
   uploads it beside the database archives and records nodes, edges and documents in the manifest.

Settings in GitHub: variable `KG_EXPORT_URL` = `https://meatcode-kg-intake.onrender.com/api/kg-export`,
secret `KG_EXPORT_KEY` = the intake machine key (`INTAKE_API_KEY`). While the variable is unset the step is skipped.

**Copy in Neon.** When these exist, the same archive is also written to the Neon project's object storage,
seven rolling copies at `nightly/weekday-<1..7>/rag_storage.tar.gz`: variables `NEON_KG_S3_ENDPOINT` =
`https://br-crimson-fog-alm2s63w.storage.c-3.eu-central-1.aws.neon.tech`, `NEON_KG_BUCKET` = `lightrag-seed`;
secrets `NEON_KG_ACCESS_KEY_ID` and `NEON_KG_SECRET_ACCESS_KEY` (a Neon storage credential with write scope on
branch `kg-lightrag`).

**Tables in Neon.** With secret `KG_NEON_DATABASE_URL` (the direct address of branch `kg-lightrag`; any other
database is refused), `pipeline/kg_neon_sync.py` loads the same archive into schema `knowledge_graph` of that
branch each night: batches, documents, chunks, entities, relations, evidence, embeddings. It drives the existing
loader `pipeline/sync_lightrag_to_neon.py` (whose statements say `lightrag_demo`; the schema name is swapped on
the way out) with these rules for this branch (changed 2026-12-01):

- every paper LightRAG has finished is loaded, with or without a row in `sources`. `documents.doi` comes from the
  intake ledger (`GET /api/ledger-export`, machine key only) or, for papers older than the cloud intake, from a
  short list in `kg_neon_sync.py`; `documents.source_id` is filled when the DOI matches exactly one `sources`
  row. Both may be empty.
- a paper still being processed does not stop the load; it is left for the next night, and a node or link is
  written only when all its evidence chunks belong to finished papers.
- vectors are copied as stored (BGE-M3, 1024-d); no raw chunk text is uploaded.
- one snapshot is kept, so the row counts in the Neon console are the graph's own numbers. The tables follow the
  graph down as well as up (merged entities and removed papers leave the tables). A snapshot with under half of
  the previous one's entities is refused as a damaged export; after a deliberate large clean-up set the repository
  variable `KG_NEON_ALLOW_SHRINK` = `1` for one run, then remove it.

The manifest records the result under `knowledge_graph.neon_tables` (counts, papers loaded, papers matched to a
source, items left out and why). The same counts appear as one "Backup result" line on the run's summary page.
Verified live 2026-12-01 (run 46709068276, 6 min 20 s): 14,525 of 14,525 entities, 24,341 of 24,341 relations,
1,036 chunks, 38,866 embeddings, 55,402 evidence links, 82 papers (67 with a DOI, 31 matched to a source); the
same node and link counts the intake page showed at that moment. The branch grew from 1,056 MB to 1,585 MB.

**Hourly, on its own.** Workflow "Knowledge graph to Neon (hourly, only when the graph changed)"
(`.github/workflows/kg-neon-sync.yml`, at :37 every hour, also startable by hand) keeps the tables in step with
the graph between the nightly runs, with no AWS access and the same three settings (`KG_EXPORT_URL`,
`KG_EXPORT_KEY`, `KG_NEON_DATABASE_URL`):

1. It asks the intake service (`GET /api/status`, machine key) for the number of finished papers, nodes and
   links, and reads the same three numbers from the snapshot's record in Neon. Equal: it stops ("No change").
2. Different: it downloads the graph through the intake, checks it, and updates the one snapshot **in place**:
   only rows that are new, changed or gone are written (a new paper is a few hundred to a thousand rows).
3. The result is one line on the run page ("Neon tables updated: ... rows added or changed, ... removed").

If LightRAG cannot report its size at that moment (restart, deploy) the run ends with a warning and the next
hour tries again. A failed download or write fails the run. The nightly job uses the same in-place update but
compares the full content, so a change that leaves the graph's size unchanged is caught the same night.
Each changed hour downloads the whole graph archive from Render (a few hundred MB), which counts towards
Render's outbound bandwidth; lengthen the schedule (the `cron` line) if that matters.

Verified 2026-12-01 against a local Postgres 16 + pgvector with the 21 Nov graph archive: growing by one paper
and shrinking by one paper in place both leave all six tables equal, vectors included, to a from-scratch full
load of the same archive; "no change" is detected without a download. The in-place path and the hourly
workflow have not yet run against Neon itself.

To restore: unpack the archive into an empty LightRAG working folder (`/app/data/rag_storage`) and start the service.

## Restore drill

`.github/workflows/backup-restore-drill.yml` runs on the 2nd of each month and on demand. It takes the newest
manifest, checks every file's SHA-256, restores both database dumps into a throwaway Postgres 17 inside the job,
confirms every table in each archive exists and counts its rows, clones the code bundle, and reads the graph
archive. Neon-only objects (the `pg_session_jwt` extension and what depends on it or on Neon roles) cannot exist
in plain Postgres and are reported, not failed. The report is stored at `meatcode/restore-drills/<time>.json`
and a one-line result appears on the run summary. Nothing in Neon is touched.

## Restoring the code

Download `code.bundle` from the run's folder and clone it like a repository:

```
git clone code.bundle meatCODE
```

Every branch is then available as `origin/<name>`, with tags and full history.

## Recovery status

The nightly job proves that each dump is structurally readable and that the uploaded object
matches its local size and SHA-256 metadata. It does not claim a complete recovery test.
A separate monthly drill must restore the archives into disposable databases and validate
critical table counts before these backups are considered fully recovery-tested.
