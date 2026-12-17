_Last updated: 2026-12-17 UTC · Claude (Fable 5.2) · follow-ups are answered in context and both engines now come back with papers: a follow-up becomes one standalone question for both engines, the corpus engine is told to use the papers it found, the graph engine's own map supplies its sources when its text cites none (migration 0048). Prev 2026-12-12 · NEW: how the blind test works_

# Blind test of the two Oracles in one Ask box

Design background and the evidence behind it: `platform_docs/AB_TEST_DEV_BRIEF.md`. This page describes what is built.

## What the tester sees

1. **Welcome pop-up** on entering the Oracle: what the round is, three points, and the wording they agree to. "Not now" closes it and the Oracle works as before for that browser tab.
2. **Ask as usual.** One answer appears, from the engine that is currently visible for this tester. Every tester starts on the corpus engine (the classic Oracle).
3. **After every two answers, the next question shows two answers side by side**, "Answer A" and "Answer B", in random order. The tester clicks the answer they prefer (the answer itself is the button); a small note pop-up opens with optional reasons and a comment, and Submit stores the choice. Cancel takes the choice back. A banner under the pair asks "Which answer do you prefer?" and explains that the next answers follow the choice; it has no buttons, so there is no tie, both-poor or skip control (Lior, 12 Dec): a tester who prefers neither simply asks the next question, and that pair is stored without a vote.
4. **The preferred engine becomes the visible one** until the next vote. A pair left without a vote leaves it unchanged.
5. A single answer carries a small "Was this answer useful?" Yes / No.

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
| Tests | `tests/test_oracle_ab.py` |

## What is stored (schema `oracle_ab`, staging database)

- `tester`: one row per tester (the signed-in person, or an ID derived from a random browser token; the token itself is not stored), the link code when there is one, the agreed wording version, the visible engine.
- `turn`: the question, planned and shown mode, which engine was Answer A and Answer B, total time, server commit, switch settings; from 17 Dec 2026 also the chat (`conversation_id`) and, for a follow-up, the standalone question both engines were given (`asked_as`; empty = the tester's own words).
- `answer`: both engines' answers for every question, with time taken, sources, and engine details (papers retrieved, fallback used, graph version, whether the graph answer went beyond the graph; `retrieved_with` = the earlier question whose papers a follow-up used; `sources_from: map` = the sources were taken from the graph engine's map because the text cited none).
- `vote`: the choice, the engine it stood for, reasons, comment, time to decide.

The repository is public: questions, answers and votes stay in the database, never in git.

## Switching it on

1. Apply migrations 0046 and 0048 to the staging database (0046 done on 12 Dec 2026, 0048 on 17 Dec 2026, Neon branch `dev`).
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

## Still open

- **A corpus answer can still show no source** when the papers found do not support what it says. That is the citation rule working, not a retrieval failure. Decision for Lior: leave it, or hold a pair back (show one answer, keep the pair due) whenever one side has no source.
- **The rewrite adds one model call** (about one to two seconds) to every question after the first in a chat.

- **Short answers run over 100 words** in both engines (up to about 145).
- **Sources still look different.** Graph papers stored under a hashed file name have no title on staging and are listed as "Paper without a stored title (ref ...)"; a careful tester can tell. The titles are in the intake ledger (Neon branch `kg-lightrag`), which the staging server does not read.
- **Different papers behind each engine** (brief section 4): a vote still measures corpus as well as engine until the shared frozen corpus exists.
- **Background knowledge is not flagged.** When the graph engine answers beyond the graph it is recorded (`answer.extra.supplemented`) but not shown, because showing it would name the engine.
- Conversation memory: each question is answered on its own, without the earlier turns.
- Analysis queries and a results view are not built.
