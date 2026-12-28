_Last updated: 2026-12-28 11:53 UTC · Claude (Opus 5.6) for Lior · D113: run 1 has 5 questions (195 answers) · earlier 2026-12-22 15:35 UTC · Claude (Sonnet 5.5, advisory 2) · mock rehearsal bullet (D100) · earlier 2026-12-22 13:25 UTC · Claude (Fable 5.2) for Lior · value index line (D96) in 'Where run 1 stands' · earlier 2026-12-22 10:27 UTC · Claude (Sonnet 5.5, advisory 2) · NEW block 'Where run 1 stands': 13 cells, the improved local graph cell is the 13th (D94, D95) · earlier 2026-12-20 15:38 UTC · Claude (Sonnet 5.5, advisory) · private/history removed at Lior's request · earlier 2026-12-20 11:38 UTC · Claude (Sonnet 5.5, advisory) · reading order points at the one-command run (full_run.py) · earlier 2026-12-19 19:00 UTC · Claude (Fable 5.2) for Lior · NEW: map of the benchmark folder, what is committed and how_

# Benchmark folder: start here

This folder holds **the original files** of the offline benchmark (MeatCODE Oracles against existing models). Agents developing the benchmark work here, directly on these files. Decided by Lior on 19 Dec 2026.

## Where run 1 stands (2026-12-22 10:27 UTC)

**Run 1 is 13 cells, 5 questions, 3 repetitions: 195 answers (D113, 28 Dec; it was 7 questions and 273 answers before), and the 13th cell is the improved local graph set.** It is on hold until Lior says start. Every agent should work from this state:

- The MeatCODE side has four cells: classic Oracle on the full corpus, classic Oracle on the partial corpus, the server Graph Oracle (`oracle:graph`) and **the improved local graph cell (`local:graph-improved:high`, decision D94)**. The plain local graph cell (`local:graph-curated`) is not in run 1. The model side has nine cells (Gemini Carbon high was cut, D60). A DeepSeek calibration cell is separate and never ranked.
- The improved graph cell changes only the answer step: evidence first with one study card per paper, passages grouped by paper, an agreement label, an evidence tier with a verb per tier, the persona's own words restated, the question last. Same retrieval, model, effort and shared prompt as the plain local cell; no retry step. Code: `graph_improved.py`, `evidence_cards.py`, `cards_build.py`; launcher `tools/run_cards_extract.command` (the one-off card extraction, a hard spend cap, runs only on Lior's typed word).
- The server graph cell is changed by a queued dev-only patch (paper citations and an answer contract, D92 and D95) once Lior publishes it and restarts the local Oracle. Card wording is not mirrored there.
- **Value index (D96, 22 Dec):** cost (QN-S7), speed (QN-S6) and source economy (QN-S8, new) are scored 0 to 100 by code in `value_index.py` and feed a second headline number, the value index. Cost and speed carry weight 0 in the quality index. Source economy also counts in the quality index at weight 1 (Lior's decision), so source relevance counts twice there. The report states that their thresholds were set after the smoke tests' cost and time figures were seen.
- Nothing live has run for run 1. Spending and live runs need Lior's typed word (D35). The full agenda before run 1 and the decision rows are in `private/briefs/BENCHMARK_DEV_BRIEF.md` (the CURRENT STATE block at the top; D94 and D95).
- **Mock before run 1 (D100, 22 Dec):** `tools/run_mock.command` is run 1 in miniature (7 cells at high reasoning, 2 questions, 2 repetitions, the same judge, three passes and weights file). It is built and passed dry; it needs Lior's typed word. It is the improved cell's first live run, comes before the question swap (D99) and before the freeze, and its numbers are a rehearsal, never a result.
- The report must say that the improved arm was developed on the run's own questions.
- The launch brief and the two scheme PDFs in `private/scheme/` and the zip in `private/package/` were refreshed for this state on 22 Dec 2026.

## Reading order

1. `private/briefs/BENCHMARK_DEV_BRIEF.md`: the instructions. Read the CURRENT STATE block at the top first, then section 6C, then the decision table (section 2), 6D and the open items (section 13).
2. `private/parameters/BENCHMARK_PARAMETERS_DRAFT.xlsx`: the parameters and recipes.
3. `README.md`: the run order in five lines ("Run order", one command: `python3 -m benchmark.full_run plan`, then `all`), the runner scaffold, the search settings and what the pilot must verify.
4. `linked/AGENT_UPDATE_LOG.md`, `linked/PROJECT_STATE.md`, `linked/claude-memory-benchmark.md`: what each session did and decided.

## Map

| Path | What | Reaches GitHub |
|---|---|---|
| `*.py`, `README.md`, `START_HERE.md` | Runner scaffold: answer record, vendor adapters, tracing, leak check, pilot runner, package builder | yes |
| `tests/` | Tests of the scaffold (no network) | yes |
| `tools/` | The auto-commit job and its installer | yes |
| `docs/research/` | Research on published benchmarks (3 Nov 2026) | yes |
| `private/briefs/` | The benchmark brief and the blind A/B design brief | **never** |
| `private/parameters/` | The parameter workbook (repo copy, working copy, older copies) | **never** |
| `private/questions/` | The question inventory; later the final questions, answer keys and persona text | **never** |
| `private/scheme/` | The two scheme PDFs and their sources | **never** |
| `private/package/` | A zip snapshot of this folder, built by `python3 -m benchmark.build_package` | **never** |
| `linked/` | Links to files that must stay where they are: the Oracle answer switches in `server/`, the A/B docs, the log, the state, the publish queue, the Claude memory file | **never** (the targets follow their own rules) |

Links are left at the old paths (`platform_docs/BENCHMARK_DEV_BRIEF.md`, `tests/test_benchmark_scaffold.py`, the files in Downloads and so on), so older references still open the same file.

## How changes are committed

- A background job on Lior's Mac (`tools/autocommit.py`, about once a minute) commits every change of the public part of this folder to GitHub `dev` and pushes it. Agents do not run git.
- The commit message starts with `[skip render]`, so the staging site is not redeployed.
- `private/` and `linked/` are excluded by `.gitignore` in this folder. Before each commit the job also refuses files of an unexpected type, files over 500 KB, secret-like values and the words listed in `private/forbidden_words.txt`. A refusal is written to `private/autocommit.log` and nothing is committed until it is fixed.
- The private files have **no** version history. Keep a dated copy in `private/` before a risky edit of the brief or the workbook.

## Rules for agents

- The GitHub repo is public. Question texts, asker names, answer keys, persona text, run results, the briefs, the workbook and the PDFs go under `private/` and nowhere else.
- Anything written outside `private/` and `linked/` is published within a minute. Write it as public text.
- Code outside this folder (for example `server/`) still goes through `Release Center/kg-queue.txt`; Lior publishes it.
- Decisions that are Lior's are asked in the question dialog with options; record the result as DECIDED and label the rest PROPOSED.
- Stamp changed files and add an entry to `AGENT_UPDATE_LOG.md` and `PROJECT_STATE.md` (prepend; never overwrite another session's entry).
- The system is frozen for the benchmark (Lior, 19 Dec 2026): do not change what testers see on dev, and never touch production, without asking him.

- The background job is installed by `tools/install_autocommit.command` and starts by itself at login.
