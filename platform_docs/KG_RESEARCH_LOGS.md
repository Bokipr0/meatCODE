# Knowledge Graph Oracle research logs

_Last updated: 2026-12-03 16:30 UTC · Claude (Fable 5.2) · + staging log (dev database) · prev: 2026-12-01 21:50 UTC · Claude (Fable 5.2) · first version (migration 0039, built; live only where research capture is live)_

**Where:** Neon branch `research-logs`, database `research_prod`, schema `kg_research` (beside `user_research`). Migration `db/migrations/0039_kg_research_logs.sql`, applied 2026-12-01. Additive only.

| Table | Mirrors | Holds |
| --- | --- | --- |
| `kg_research.oracle_turns` | `user_research.oracle_turns` | One row per Graph Oracle turn: question, answer, answer detail, status, clarification question and options, what the Oracle understood (`topic`), the graph search phrase, question type, parameters, retrieval mode, whether knowledge beyond the graph was used, evidence entity IDs and count, the map (id, title, stages), graph version, duration, error code |
| `kg_research.events` | `user_research.events` | `kg.submitted`, `kg.completed`, `kg.clarified`, `kg.failed`, `kg.interrupted`, `kg.feedback`, linked to the turn |
| `kg_research.feedback` | `user_research.feedback` | Map marked useful, or a written correction, with the map and turn it refers to |

**Same rules as the classic Oracle capture.** Rows belong to the same research sessions (`user_research.sessions`, foreign key with cascade): one consent, one "Stop testing & delete session data" that erases graph logs too, the same 90-day purge command (`pipeline/user_research/manage.py purge`). Production only: `/api/research/kg-chat` and `/api/research/kg-feedback` pass the same gate as `/api/research/chat` (production host, not an excluded browser, research flag on) and every table has the `research_production_only` check. Staging and local use are never logged.

**How a turn is captured.** The Graph Oracle module (an iframe) reports to the platform page's research module (`MCResearch.startGraph / finishGraph / graphFeedback` in `app/assets/user-research.js`), which posts to the server (`server/kg_research.py`). Browser-observed, like the classic transcript: a closed tab can leave a `submitted` row.

**Not done yet:** the research dashboard does not show graph conversations; the JSONL export command does not include them; no Denver-style rating prompt for graph answers.

**Tests:** `tests/test_kg_research.py` (validation; storage checks are opt-in and rollback-only via `USER_RESEARCH_TEST_DB_URL`, run 2026-12-01 against a local PostgreSQL copy of the schema, never against production) and the graph section of `tests/test_user_research_client.cjs`.

## Staging questions (separate, dev database)

Lior, 2026-12-02: questions asked on the staging site should be saved too. They are, but **not here**: the tables above stay production-only and consented. On the staging server (`APP_ENV=dev` on Render) the Graph Oracle itself notes every question and map correction (`server/kg_dev_log.py`, called from `graph_oracle.handle`) in the **dev** database: Neon branch `dev`, database `neondb`, schema `kg_research`, tables `oracle_turns`, `events`, `feedback` (migration `db/migrations/0040_kg_staging_logs.sql`, applied 2026-12-03; it refuses to run in `research_prod`).

- One row per question in `oracle_turns` (question, answer or the question asked back or the failure message, status, `error_code`, topic, search phrase, retrieval, evidence entity IDs, map, duration, code version) and one in `events` (`kg.completed`, `kg.clarified`, `kg.failed`, `kg.feedback`); a map correction also adds a row to `feedback`.
- Server-side, so it also records failures the browser never reports. No consent flow, no research session: this is the team's own testing. The page says so in its status line ("staging: questions asked here are saved for the team").
- The browser's graph session token is not stored, only an ID derived from it. Rows older than 90 days are removed now and then. `KG_STAGING_LOG=0` switches it off. It never runs in production or on a local machine, and a database fault never delays or changes an answer.

Tests: `tests/test_kg_dev_log.py`; tables and writes were also run on a local PostgreSQL 16 on 2026-12-03.
