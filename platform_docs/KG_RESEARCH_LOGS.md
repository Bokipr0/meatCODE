# Knowledge Graph Oracle research logs

_Last updated: 2026-12-01 21:50 UTC · Claude (Fable 5.2) · first version (migration 0039, built; live only where research capture is live)_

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
