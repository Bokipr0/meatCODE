_Last updated: 2026-12-30 06:25 UTC · Yochai (PM) with Claude (Opus 5.6) · NEW: usage and feedback dashboard (switch `usage_dashboard`)_

# Usage and feedback dashboard

One screen for administrators: questions, people, sentiment, what the feedback is about, and the tasks drawn from it.
Page: `/app/internal/usage-dashboard.html`, linked from the profile card under "User audit".

It replaces neither the user audit (one person at a time) nor the live testing dashboard removed on 19 December (live feed and transcripts).

## Set up (staging only)

1. **Done 30 December:** `db/migrations/0055_usage_insights.sql` applied to Neon branch `dev`, database `neondb` (what `DATABASE_URL` of `dev-meatCODE` points at).
2. **Done 30 December:** the labels, tasks and team marks of 29 December loaded there: 12 tasks, 155 labels, 7 team marks.
3. In Render, service `dev-meatCODE`, check two environment variables:
   - `RESEARCH_PRODUCTION_DATABASE_URL`: database `research_prod`, role `research_prod_reader` (SELECT only). It was set on this service in October; the code that read it was removed on 19 December, so it may still be there.
   - `AUDIT_ADMIN_EMAILS`: the emails the administrators sign in with on staging, comma separated.
4. The switch `usage_dashboard` is on for dev and off for production.

## How it refreshes

There is no timer. The first opening after 24 hours reads the databases again; the "refresh" button does it at once.
Either way, new questions and notes are then classified in the background by `MODEL` on the platform's own key, up to 300 items a run, 30 per call.
Ratings, likes and dislikes are scored by a fixed rule, not by the model.

## What is stored

Schema `usage_insights`: `label` (item id, topic, kind, sentiment, theme, task), `task`, `person` (team or not), `run` (one row per classification).
Ids and labels only. Question and note text is read from where it was logged and never copied, so its retention and deletion keep working.
Anyone's text is still shown on the page to administrators. The page reads organisation and role, not email or name.

## Known limits

- Staging does not log sessions or module visits, so that card covers production only.
- One person has separate keys on staging (account) and production (typed name) and is counted twice when both sites are in range.
- A task's mentions count all time and include the team; the other figures follow the filters.

## Checks

`python3 -m unittest tests.test_usage_dashboard`. The storage class needs `USAGE_TEST_DATABASE_URL`, a throw-away Postgres whose database name contains "test".
The call to the real model has not been run; the tests use a stand-in.
