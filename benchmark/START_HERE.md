_Last updated: 2026-12-20 11:38 UTC · Claude (Sonnet 5.5, advisory) · reading order points at the one-command run (full_run.py) · earlier 2026-12-19 19:00 UTC · Claude (Fable 5.2) for Lior · NEW: map of the benchmark folder, what is committed and how_

# Benchmark folder: start here

This folder holds **the original files** of the offline benchmark (MeatCODE Oracles against existing models). Agents developing the benchmark work here, directly on these files. Decided by Lior on 19 Dec 2026.

## Reading order

1. `private/briefs/BENCHMARK_DEV_BRIEF.md`: the instructions. Read section 6C first, then the decision table (section 2), 6D and the open items (section 13).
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
| `private/history/` | Older, superseded material (October pilot questions, the MCP pilot note) | **never** |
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
