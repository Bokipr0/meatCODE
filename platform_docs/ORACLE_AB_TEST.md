_Last updated: 2026-12-19 18:10 UTC · Claude (Sonnet 5.5) · a single answer carries Like / Dislike buttons instead of "Was this answer useful?"; every press is logged per tester and per Oracle (table `oracle_ab.press`, view `v_press_log`, migration 0050). Prev 2026-12-19 16:20 UTC · the log says which Oracle every answer and vote belongs to (migration 0049); retrieval for chatty questions; graph source titles · 2026-12-17 · follow-ups in context · 2026-12-12 · NEW_

# Blind test of the two Oracles in one Ask box

Design background and the evidence behind it: `platform_docs/AB_TEST_DEV_BRIEF.md`. This page describes what is built.

## What the tester sees

1. **Welcome pop-up** on entering the Oracle: what the round is, three points, and the wording they agree to. "Not now" closes it and the Oracle works as before for that browser tab.
2. **Ask as usual.** One answer appears, from the engine that is currently visible for this tester. Every tester starts on the corpus engine (the classic Oracle).
3. **After every two answers, the next question shows two answers side by side**, "Answer A" and "Answer B", in random order. The tester clicks the answer they prefer (the answer itself is the button); a small note pop-up opens with optional reasons and a comment, and Submit stores the choice. Cancel takes the choice back. A banner under the pair asks "Which answer do you prefer?" and explains that the next answers follow the choice; it has no buttons, so there is no tie, both-poor or skip control (Lior, 12 Dec): a tester who prefers neither simply asks the next question, and that pair is stored without a vote.
4. **The preferred engine becomes the visible one** until the next vote. A pair left without a vote leaves it unchanged.
5. **A single answer carries a Like and a Dislike button** (thumb icons; since 19 Dec 2026 instead of "Was this answer useful? Yes / No"). A press is sent at once and the button lights only after the server has stored it; if the save fails the page says "Not saved. Press again to retry." and lights nothing. Pressing the other button switches; pressing the lit button again takes it back. A dislike then offers the optional reasons and a comment (the dislike is already stored by then). The buttons work from the keyboard and carry the names "Like this answer" and "Dislike this answer". A pair has no buttons: the click on the preferred answer is its vote.

The page is never told which engine wrote an answer. The Graph Oracle tab is hidden while the switch is on.

## What happens behind it (Lior's decisions, 12 Dec 2026)

- **Both engines answer every question**, shown or not, and both answers are stored. Cost: two answers per question.
- A single question replies as soon as the visible engine is ready; the other finishes in the background. A paired question waits for both, so speed does not name the engine.
- Both answers pass through one format: short answer, supporting detail, numbered sources. Each engine's own citation marks become [1], [2]...
- The guided questions, the graph's narrowing questions and the process map are not used in this mode.
- If one engine fails, the other answers alone; a paired question that could not be paired stays due for the next question.
- **A follow-up is answered in context (17 Dec 2026).** The page names the chat with every question. When the tester has earlier answered questions in that chat (the last three, within six hours), one small model call rewrites the new message as a single standalone question, or leaves it as it is when it already stands alone. Both engines get that same question, so neither has more context than the other. Example from the test run: "please ellaborate" after "How to cook a burger?" was asked as "How to cook a burger in more detail?".
- **Papers behind each answer (17 Dec 2026).** The corpus engine is told, in this mode only, to build on the papers it found and cite them (its citation rules are unchanged: nothing is cited that a paper does not support). When a rewritten follow-up finds no paper with its own wording, the papers of the chat's latest earlier question are used. When the graph engine's text carries no citation mark, the papers of the records it put on its own process map are listed as its sources.
- `ORACLE_AB_PAIR_AFTER` on the server sets how many single answers come between two votes (default 2).

## Where it lives

| Part | File |
|---|---|
| Rules, storage, the two engine adapters, HTTP | `server/oracle_ab.py` |
| Route `POST /api/oracle-ab/{state,consent,ask,vote}` behind the switch | `server/meatcode_server.py` |
| Welcome pop-up, answer cards, vote banner | `app/assets/oracle-ab.js`, `app/assets/oracle-ab.css` |
| Hook in the Ask box | `askOracle()` in `app/meatcode_mockup.html` |
| Tables | `db/migrations/0046_oracle_ab.sql` (schema `oracle_ab`) |
| Chat id and standalone question | `db/migrations/0048_oracle_ab_conversation.sql` |
| Which Oracle each vote is about, and the three log views | `db/migrations/0049_oracle_ab_clear_log.sql` |
| Press log (every like / dislike / take-back) and `v_press_log` | `db/migrations/0050_oracle_ab_press_log.sql` |
| Like / Dislike buttons | `thumbRow()` in `app/assets/oracle-ab.js`, `.ab-like` in `app/assets/oracle-ab.css`; the rules in `vote()` of `server/oracle_ab.py` |
| Retrieval for chatty questions | `server/retrieval_gate.py` (`search_text`), `server/meatcode_server.py` (`_retrieve_sources`, `_papers_by_doi_hash`), `server/oracle_ab.py` (`add_found_by_keywords`, `graph_resolver`) |
| Tests | `tests/test_oracle_ab.py`; `tests/test_oracle_ab_pg.py` (needs a throw-away Postgres: set `ORACLE_AB_TEST_DATABASE_URL`, the database name must contain "test"; skipped otherwise) |

## What is stored (schema `oracle_ab`, staging database)

- `tester`: one row per tester (the signed-in person, or an ID derived from a random browser token; the token itself is not stored), the link code when there is one, the agreed wording version, the visible engine.
- `turn`: the question, planned and shown mode, which engine was Answer A and Answer B, total time, server commit, switch settings; from 17 Dec 2026 also the chat (`conversation_id`) and, for a follow-up, the standalone question both engines were given (`asked_as`; empty = the tester's own words).
- `answer`: both engines' answers for every question, with time taken, sources, and engine details (papers retrieved, fallback used, graph version, whether the graph answer went beyond the graph; `retrieved_with` = the earlier question whose papers a follow-up used; `sources_from: map` = the sources were taken from the graph engine's map because the text cited none).
- `press` (from 19 Dec 2026): append-only, one row per press on Like / Dislike: the tester (`tester_key`), the question (`turn_id`), the Oracle whose answer was rated (`engine`), `action` (`up` = like, `down` = dislike, `clear` = taken back), `has_note` (reasons or a comment came with it), `pressed_at`. `vote` keeps only what stands now; `press` keeps the history.
- `vote`: the choice, `chosen_engine` (set only for an A/B choice), `engine` (from 19 Dec 2026: the Oracle the vote is **about**: the preferred one in a pair, the one shown for a thumb, empty for tie / both poor / skip), reasons, comment, time to decide.

The repository is public: questions, answers and votes stay in the database, never in git.

## Switching it on

1. Apply migrations 0046, 0048, 0049 and 0050 to the staging database (0046 done on 12 Dec 2026, 0048 on 17 Dec 2026, 0049 and 0050 on 19 Dec 2026, Neon branch `dev`). Apply 0049 before the code that writes `vote.engine`; the server copes without it (it logs "vote.engine column missing: apply migration 0049" and stores the vote the old way); in the same way a missing `press` table (0050) is logged as "oracle_ab.press table missing: apply migration 0050" and the like / dislike is still stored.
2. Publish the code, then turn on **Blind test of the two Oracles** for staging in the Release Center.
3. Production: keep it off. Production has no Knowledge Graph Oracle.

## Tried with real answers (12 Dec 2026)

Twelve real questions were asked through a local copy of the server connected to the staging database and the hosted graph (rows of tester code `claude-selftest` in schema `oracle_ab`). Both engines answered every time; a single answer took about 17 to 40 s, a pair about 25 s. What that run changed:

- A graph term used as a word ("driven by [Hexanal]") keeps its name; a term used as a citation becomes a number; relation labels and hashed file codes are removed.
- Graph sources named by their corpus number ("275.tei.xml") are shown with the paper's real title, journal and year.
- In this mode the graph engine is told not to write "the graph", "records" or file names, so its wording does not name it (`BLIND_WORDING`).
- Hovering an answer of a pair lifts it, lights its frame with a soft pulse and passes one band of light across it.

## Checked on 17 Dec 2026

**The staging log is being written.** Schema `oracle_ab` on Neon branch `dev` held 7 questions, 14 answers (both engines every time) and 2 votes from the staging site itself, 15 to 17 Dec.

**What that log showed.** Both paired questions were follow-ups ("lets proceed with ellaboration", "please ellaborate"). Each engine got those words alone, answered that there was no earlier question, and the corpus engine found no paper. Fixed as described above.

**After the fix, local copy of the server on the staging corpus (graph: the local graph file, not the hosted one).** Over 18 questions in three chats, 10 of them follow-ups: both engines found papers or records on every question (corpus 1 to 6 papers, graph 25 to 32 records). Five of the six pairs showed sources under both answers. In the sixth the corpus answer showed none: one paper was found, it did not support the point, and the citation rule kept it uncited.

**On the staging site itself, commit `ec82413` (17 Dec 2026, synthetic account `claude-selftest-...@example.invalid`).** Three questions in one chat, the second and third follow-ups. All three were logged with their chat and, for the follow-ups, the standalone question. Both engines found papers each time (corpus 4 to 6 papers, hosted graph 35 to 40 records) and the pair showed sources under both answers (3 and 6). The initials button and personal card (`user_profile`, turned on for dev the same day) showed on the landing page and through the round.

## Reading the log (from 19 Dec 2026)

Read-only views in schema `oracle_ab` answer "which Oracle, and what did the tester make of it" without joining tables or decoding A/B slots.

| View | One row per | Use it for |
|---|---|---|
| `v_answer_log` | Oracle answer (two per question) | `engine` (`corpus` = classic Oracle, `graph` = Knowledge Graph Oracle); `seen_as` (`A`, `B`, `shown`, `hidden`); `shown_to_tester`; `retrieved`, `sources_listed`, `sources_from`, `search_keywords`; `verdict` = `preferred`, `not_preferred`, `thumb_up`, `thumb_down`, `not_rated`, `no_vote`, `tie`, `both_bad`, `skip` |
| `v_vote_log` | vote | `engine_voted_on` and `engine_passed_over` (pairs), the slots, reasons, comment, time to decide |
| `v_session_log` | tester x chat x Oracle | each Oracle's own session: questions answered, shown, with sources, average time, times preferred / passed over, thumbs |
| `v_press_log` | press on Like / Dislike | every press in order, with the tester, the chat, the question and the Oracle rated; `latest` marks the press that stands now |

The graph engine keeps no memory between questions (it gets no map id; a follow-up reaches it as one standalone question), so "an Oracle's session" is the set of answers that Oracle gave in one chat, which is what `v_session_log` groups.

**Likes and dislikes.** The tester is the signed-in person (`u:<account id>`; a visitor without an account is a key made from a random browser token), taken from the sign-in on the server and never from the request, so a press cannot be filed under someone else, and a question that belongs to someone else is refused ("Unknown question", nothing written). "What did this person like or dislike, and which Oracle wrote it?":

```sql
SELECT pressed_at, action, engine, question
  FROM oracle_ab.v_press_log
 WHERE tester_key = 'u:123' AND latest AND action IN ('up', 'down')
 ORDER BY pressed_at;
```

Example: how often was each Oracle preferred in a pair, and how often did it list a source?

```sql
SELECT engine,
       count(*) FILTER (WHERE verdict = 'preferred')     AS preferred,
       count(*) FILTER (WHERE verdict = 'not_preferred') AS passed_over,
       round(100.0 * count(*) FILTER (WHERE sources_listed > 0) / count(*)) AS pct_with_sources
  FROM oracle_ab.v_answer_log
 WHERE environment = 'dev' AND ok
 GROUP BY engine;
```

Checks used on the live rows (all passed on 19 Dec 2026, 0 violations): every question has exactly two answers; slot A differs from slot B; a vote's engine equals the engine in the slot it points to (thumb: the shown engine); no vote belongs to another tester; in a pair both answers were seen as A and B; in a single exactly one answer was shown.

## Why a question could come back with no papers, and what changed (19 Dec 2026)

Lior asked whether both Oracles retrieve sources whenever they answer. In the staging log the classic Oracle listed a source on only 5 of 11 answers (4 of the 6 empty ones had retrieved 0 papers); the graph engine on 9 of 11.

**Cause.** The relevance gate (`server/retrieval_gate.py`) weights question words by how rare they are and keeps a paper only if it covers 40% of the eight most specific words. Phrasing words ("walk me through", "come", "tell") are rare in papers, so they got the highest weight; every content-rich paper then failed the 40% cutoff and the question got no paper. A question like "Where does meaty flavor come from..." found nothing.

**Changes.**
1. `retrieval_gate.search_text()` removes phrasing words (walk, come, tell, talk, give, show, help, know, need, want, explain, describe, list, overview, summary, ...) before the search, the OR fallback and the gate. The passages shown to the model still use the tester's own words. A question that is only phrasing is left alone. Off switch: `ORACLE_PHRASING_FILTER=0`. **This is in `_retrieve_sources`, which the classic Oracle outside the test also uses** (`/api/ask`, the guided flow and the file-upload answer), so on staging it changes the classic Oracle's retrieval too, not only the test's corpus engine. It only removes words from the search; the gate, the citation rule and the answer prompt are untouched. Decision for Lior before this reaches production: keep it for everyone, or set `ORACLE_PHRASING_FILTER=0` on production when promoting.
2. `oracle_ab.search_keywords()`: when the plain search finds fewer than 3 papers, one small model call (`claude-haiku-4-5-20251001`, `ORACLE_AB_KEYWORD_MODEL`) turns the question into a few search terms; its papers are added after the plain ones (never more than 6 in total). It answers `NONE` for questions with no searchable subject, and it never raises. What it did is stored in `answer.extra.keywords`. This applies to the A/B corpus engine only; the classic Oracle outside the test is unchanged.
3. Graph sources named by a hashed file code (`doi-<20 hex>`) are resolved to the paper's real title, journal and year, by matching the first 20 hex digits of SHA-256(DOI) against `sources.doi` (`_papers_by_doi_hash`). 26 of the 35 distinct refs in the staging log resolve; the rest keep "Paper without a stored title (ref ...)".

**Result on a 74-question panel** (48 from the gate calibration set in `analysis/oracle_eval/gate_audit.py`, plus 22 chatty on-topic questions and 4 meta questions), real retrieval code against the staging corpus:

| | Before | Phrasing filter only | + keyword help |
|---|---|---|---|
| on-topic questions with at least one paper (of 54) | 43 | 51 | **52** |
| mixed questions (of 4) | 3 | 4 | 4 |
| off-topic questions that still got papers (of 16) | 8 | 7 | 7 |

The keyword step helped 16 of the 21 questions where it ran. Still empty: "textured vegetable protein juiciness" and "seared steak" (thin corpus coverage, not a search problem).

End-to-end with real models on a local copy of the server (staging corpus, hosted graph): 11 of 11 checks passed in two runs. The question that retrieved 0 papers live ("Walk me through..."): 6 papers retrieved, 5 sources listed, keywords logged.

## Checked on 19 Dec 2026

- **Logs reach Neon.** Schema `oracle_ab` (branch `dev`, database `neondb`) held 11 turns, 22 answers (both engines every time, all ok) and 2 votes; the newest row was minutes old. A synthetic tester drove the real page on the staging site: consent, 3 turns, 6 answers, 2 thumbs and one pair vote with reasons and comment were all stored.
- **Votes carry their Oracle.** Before 0049 a thumb row had no engine of its own (only the turn's `slot_a` said which Oracle was shown). Now it does; the 5 existing votes were backfilled.
- **Network note.** Port 5432 to Neon was blocked on the eduroam network used for the session; the checks used Neon's SQL-over-HTTPS endpoint (port 443).

## Like / Dislike under a single answer (19 Dec 2026)

Lior asked for buttons instead of the "Was this answer useful?" question, with every press pushed to that user's log. Built and checked in a browser (local copy of the server on a throw-away Postgres, one real question; the buttons were pressed, switched, taken back, and a save was made to fail on purpose): 22 of 22 checks passed. In the log a press shows up within a second; the vote row holds the state that stands (one row per question) and `press` holds every press.

- **Scope.** The buttons exist only where the "useful?" question existed: under a **single answer inside the blind test** (switch `oracle_ab`). Outside the test the Oracle has no like / dislike and no per-person answer log; see "Still open".
- **Not yet checked on the staging site itself** (needs the publish; then run `analysis/ab_test_agent/like_dislike_agent.py` with the synthetic signed-in account, which proves the press lands under that account's `u:<id>`).

## Re-running the checks (test agent)

Two scripted agents drove the real page in a headless browser: a first-time visitor (landing banner, sign-up, bottom-left banner; see `USER_LANDING_AND_PROFILE.md`) and an A/B tester (consent, questions, thumb, pair vote, then a read-back of the stored rows and the views). They are in `analysis/ab_test_agent/` with a README. They use a synthetic account (`claude-selftest-...@example.invalid`), keep the site password and the database string out of the output, and write no real user data.

## Still open

- **A corpus answer can still show no source** when the papers found do not support what it says. That is the citation rule working, not a retrieval failure. Decision for Lior: leave it, or hold a pair back (show one answer, keep the pair due) whenever one side has no source.
- **The rewrite adds one model call** (about one to two seconds) to every question after the first in a chat.

- **Short answers run over 100 words** in both engines (up to about 145).
- **Sources can still look different.** Most hashed graph references now resolve to a real title (19 Dec). About 9 of 35 distinct references in the staging log point at papers that are not in the staging corpus and keep "Paper without a stored title (ref ...)"; a careful tester can tell. One graph source, "Meat Flavour - NAMQ2", is an internal document, not a paper, and has no journal or year.
- **Different papers behind each engine** (brief section 4): a vote still measures corpus as well as engine until the shared frozen corpus exists.
- **Background knowledge is not flagged.** When the graph engine answers beyond the graph it is recorded (`answer.extra.supplemented`) but not shown, because showing it would name the engine.
- Conversation memory: a follow-up is rewritten into one standalone question (17 Dec); the graph engine keeps no other memory of earlier questions.
- **Made-up terms.** With the phrasing filter, a question about an invented compound ("blorvenol") now gets 5 papers instead of 2 (a second invented one improved from 1 paper to 0). The cause is the same loosened search. The next step, recorded in the gate's docstring, is a model relevance check over the candidates.
- **Meta questions** ("how do you work", "share some knowledge") still get 6 unrelated papers through the plain path (as before). Same next step.
- **The follow-up rewrite sees the answer of the visible engine**, so the rewritten question can carry words from that engine.
- **`PgStore` opens one database connection per query.** Fine for a few testers; pool it before a larger round.
- **Like / Dislike outside the blind test.** In an ordinary Oracle session (switch `oracle_ab` off, e.g. production) there is no such button, and there is nowhere that answers are stored per person: chats live in the person's browser, and the research log is anonymous by design. Giving every answer buttons would need a new table keyed to the account, and a decision about storing answer text next to a person (privacy and retention). Not built.
- **A like or dislike sits on one answer in one browser view.** Reloading the page does not bring the lit button back (the stored state is in the log, not read back into old answers).
- A results view in the page is not built; use the four views above.
