# Nightly backups to S3: databases and code

_Last updated: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · runs at 03:00 Israel time; code bundle added. Built and tested locally; NOT live until published to `main` and activated (see "Remaining GitHub activation")._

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

Each run has an immutable timestamped path:

`s3://BUCKET/meatcode/nightly/YYYY/MM/DD/RUN_TIMESTAMP/`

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
