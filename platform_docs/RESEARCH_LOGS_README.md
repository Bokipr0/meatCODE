# Research logs: where they are and three starter queries

_Last updated: 2026-12-12 · Claude (Opus 5.5) · first version (dev list F1/F2: tester codes, per-answer duration and variant, feedback linked to its answer)._

## Where the logs are

| What | Where |
| --- | --- |
| Neon project | GFI database |
| Branch | `research-logs` (Neon may show it as archived; it wakes on the first query) |
| Database | `research_prod`, **not** the app's `neondb` |
| Schema | `user_research` (classic Oracle) and `kg_research` (Graph Oracle) |

Only the **production** site records research data; staging and local runs record nothing. Open the Neon console,
choose the project, the `research-logs` branch and the `research_prod` database, then paste a query into the SQL editor.

Tables in `user_research`:

- `sessions`: one row per browser tab that joined testing. `tester_code` = the code from the tester's link (empty = anonymous).
- `oracle_turns`: one row per question. `duration_ms` = answer time, `variant` = which pipeline answered
  (`B-abstracts` today; `A-plain` and `C-graph` arrive with the variant switch), `tester_code`.
- `feedback`: ratings and notes. `turn_id` = the answer it is about.
- `events`: page events (`oracle.submitted`, `oracle.completed`, ...). Oracle events are tagged scene `oracle`.
- `testers`: one row per tester code: `persona`, `organization_type`, `internal` (team members: excluded below).

## Inviting a tester

1. Pick a code: lowercase letters, digits and dashes, 2 to 32 characters, for example `noga-01`. No names or emails.
2. Add the tester (Neon SQL editor, `research_prod`):

   ```sql
   INSERT INTO user_research.testers (code, persona, organization_type, internal)
   VALUES ('noga-01', 'Product developer', 'Start-up', false);
   ```

   Team members get `internal = true`, so their sessions drop out of the queries below.
3. Send the link `https://meatcode-oracle.onrender.com/?t=noga-01`. The code is kept in that browser for later
   visits, removed from the address bar, stored on every session and sent to Clarity as the tag `tester_code`
   (in Clarity: Filters → Custom tags → tester_code).

## Starter query 1: every answer with its rating and comments

```sql
SELECT t.created_at,
       COALESCE(t.tester_code, 'anonymous')                   AS tester,
       t.variant,
       round(t.duration_ms / 1000.0, 1)                       AS seconds,
       left(t.question, 120)                                  AS question,
       (SELECT string_agg(f.rating, ', ') FROM user_research.feedback f
         WHERE f.turn_id = t.turn_id AND f.environment = t.environment AND f.rating IS NOT NULL) AS ratings,
       (SELECT string_agg(f.comment, ' | ') FROM user_research.feedback f
         WHERE f.turn_id = t.turn_id AND f.environment = t.environment AND f.comment <> '')     AS comments
FROM user_research.oracle_turns t
WHERE t.environment = 'prod' AND t.status IN ('complete', 'clarification')
ORDER BY t.created_at DESC
LIMIT 200;
```

## Starter query 2: questions per tester and persona, team traffic excluded

```sql
SELECT COALESCE(s.tester_code, 'anonymous')                  AS tester,
       COALESCE(x.persona, '(not in testers)')                AS persona,
       count(*)                                               AS questions,
       count(*) FILTER (WHERE t.status = 'complete')          AS answers,
       round(avg(t.duration_ms) / 1000.0, 1)                  AS avg_seconds
FROM user_research.oracle_turns t
JOIN user_research.sessions s USING (session_id, environment)
LEFT JOIN user_research.testers x ON x.code = s.tester_code
WHERE t.environment = 'prod' AND NOT COALESCE(x.internal, false)
GROUP BY 1, 2
ORDER BY questions DESC;
```

## Starter query 3: answer time and ratings per variant and day

```sql
SELECT t.created_at::date                                     AS day,
       t.variant,
       count(*)                                               AS answers,
       round(avg(t.duration_ms) / 1000.0, 1)                  AS avg_seconds,
       round(max(t.duration_ms) / 1000.0, 1)                  AS max_seconds,
       count(f.turn_id) FILTER (WHERE f.rating = 'helpful')   AS helpful,
       count(f.turn_id) FILTER (WHERE f.rating = 'neutral')   AS neutral,
       count(f.turn_id) FILTER (WHERE f.rating = 'unhelpful') AS unhelpful
FROM user_research.oracle_turns t
LEFT JOIN user_research.feedback f ON f.turn_id = t.turn_id AND f.environment = t.environment AND f.rating IS NOT NULL
WHERE t.environment = 'prod' AND t.status = 'complete'
GROUP BY 1, 2
ORDER BY 1 DESC, 2;
```

Rows recorded before 2026-12-12 have no `tester_code`, `duration_ms` or `variant` (they show as anonymous / empty);
their ratings were linked to answers afterwards from the stored context.
