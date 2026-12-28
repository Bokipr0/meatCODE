_Last updated: 2026-12-28 11:53 UTC · Claude (Opus 5.6) for Lior · D113: run 1 has 5 questions (195 answers) · earlier 2026-12-22 23:22 UTC · Claude (Sonnet 5.5, advisory) · D107: the judge time is 6 to 12 hours on the measured 55 s a call, with the ladder · earlier 2026-12-21 23:44 UTC · Claude (Sonnet 5.5, advisory 2) · D94: run 1 is 13 cells / 273 answers · earlier 2026-12-21 22:51 UTC · Claude (Sonnet 5.5, advisory) · D91: a section for smoke test 4 · earlier 2026-12-21 22:45 UTC · Claude (Sonnet 5.5, advisory 2) · run 1's plan figures for 7 questions and 252 answers (about 69 to 98 USD, judge cap 22, Google quota) · earlier 2026-12-21 09:06 UTC · Claude (Sonnet 5.5, advisory 2) · D60: cost range from smoke tests 2 and 3 · earlier 2026-12-21 08:43 UTC · Claude (Sonnet 5.5, advisory 2) · D60: the real run's cost and time refreshed for 12 cells and 180 answers · earlier 2026-12-20 20:21 UTC · Claude (Sonnet 5.5, advisory 2) · D51/D53: the real run's cost and time refreshed (about 91 USD on three judge passes, about 87 on two) · earlier 2026-12-20 16:42 UTC · Claude (Sonnet 5.5, advisory) · D50: seven lanes (Carbon split in two) · earlier 2026-12-20 15:21 UTC · Claude (Sonnet 5.5, advisory) · one line on the live sheet (D46) · earlier 2026-12-20 15:02 UTC · Claude (Sonnet 5.5, advisory) · NEW: one-page guide to launching the smoke test_

# Smoke test: one page

**What it does.** Asks ONE question to every model at the same time (the seven lanes the real run will use: Gemini Carbon runs low and high on two lanes), runs the judge, and scores one answer. It checks that the wiring works, not that the answers are good. **About 15 minutes, about 2 USD.** Langfuse tracing is on. If `BENCHMARK_SHEET_ID` is set in the keys file, the smoke test also writes its answers to two tabs of the live Google Sheet, named after the smoke run (D46); if it is empty, nothing goes to the sheet.

**Already done and tested (nothing to do):** the four vendor keys and the Langfuse keys are in `benchmark/private/benchmark_keys.env`; the judge key answered a real call; the Langfuse project accepted a test trace; Anthropic, OpenAI and Google accepted their keys.

## Steps

1. **Open the folder** in Finder: `Documents/Claude/Projects/Claude Database/meatCODE/benchmark/tools/`
2. **Only if you want the 3 MeatCODE cells tested too:** double-click `run_oracle_local.command` and **leave its window open**. It checks the network first.
   - If it prints *"the dev database does not answer on port 5432"*, this network blocks the database. Close it and go to step 3 (the 9 model cells and the judge are still tested). Tell Claude; the MeatCODE cells are solved separately.
3. **Double-click `run_smoke.command`.** (First time only, macOS may block it: right-click it, choose Open, then Open again.) It says whether the Oracle is running, then waits: **press Enter** to start.
4. **Wait about 15 minutes** and do not close the window. Lines print as each model answers.
5. **Read the last result line:** `SMOKE RESULT: pass` or `warn` is fine (warnings are things to look at, not failures). `FAIL` means something is wrong: copy the lines marked FAIL to Claude.
6. **Check Langfuse:** open https://cloud.langfuse.com, project *My Project*, *Tracing*. You should see one trace per answer.
7. Press Enter to close the window.

## Smoke test 4 (after the new graph cell; D82, D87, D91)

One practical question (inv-17 of the official run-1 file, type PRAC) on the three MeatCODE cells (classic full, classic partial, the new local graph cell), DeepSeek and GPT-6.2 Sol at low and high, one repetition; the judge and the scoring recipes on one answer (so the practical-only parameters QL-S5 and ST-B7 run on a real answer for the first time); then the free diagnosis of where each MeatCODE answer fails in the process.

1. Start the local Oracle: double-click `run_oracle_local.command` and leave its window open (the two classic cells need it; this network must let the dev database through on port 5432, because the graph cell reads two databases too).
2. Double-click `run_smoke_v4.command`. It checks every lane for free, prints a dry plan, then waits for the word `SMOKE4`. Anything else stops with nothing spent.
3. When it finishes, read `SMOKE RESULT` and the table under "where the MeatCODE answers fail in the process" (condense, ask, retrieval, corpus, passages, answer, citations, time; a step marked FAIL is where that answer stopped being what the cell promises).
4. Optional second word `PROBES` runs the judge probes on these answers (cap 3 USD).

## If something goes wrong

- **Stop at any time:** Ctrl+C in the window. Nothing is lost; answers already made are kept.
- **A key problem:** the line names the vendor; send it to Claude (never paste a key into a chat or a file outside `benchmark_keys.env`).
- **"langfuse package not installed":** in a Terminal run `/usr/local/bin/python3 -m pip install --user langfuse`.

## After a clean smoke test

Next are the plan and the real run. Run 1 is 13 cells and 195 answers since D113 (28 Dec: 5 questions; about 46 USD and 4 h 12 min to 8 h 24 min of judging). The figures in the rest of this paragraph are for the earlier plan of 273 answers (7 questions; D60: Gemini Carbon high is cut from it; D94: the 13th cell is the improved local graph cell): about 67 to 72 USD with the judge's three passes (the plan on the newest smoke measurements and on smoke test 3's; each smoke test has one answer per cell, and the improved cell is on an assumed 0.12 USD per answer until one measures it), about 42 min to 1 h 56 min of answers (the server MeatCODE lane is the longest; the range is the measured and the assumed latencies), then about 6 to 12 hours of judging: 5 h 53 min if the judge host never pushes back (32 answers at once) and 11 h 46 min if it stays at 16, on the 55 s a call the mock rehearsal measured (the smoke test's 19 s was too low; D107: the pool steps down 32 -> 24 -> 16 on a burst of HTTP 429 and climbs back after a quiet spell, so a guess is 6 to 8 hours, to be read again from run 1's record). The next smoke test re-measures the rest. The judge cap needs `--max-cost 22` (12,285 requests) and the Google search quota must be at least about 2,500 queries a day for 7 questions. Claude will give you the two commands; the real run only starts when you start it.
