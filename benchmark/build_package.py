# Last updated: 2026-12-28 12:27 UTC · Claude (Opus 5.6) for Lior · the scheme PDFs are now the (28 Dec) versions for 5 questions; the run-1 freeze record joins the package · earlier 2026-12-28 11:53 UTC · Claude (Opus 5.6) for Lior · D113: run 1 has 5 questions (195 answers) · earlier 2026-12-24 13:34 UTC · Claude (Sonnet 5.5, advisory 2) · the five scheme PDFs are now the (24 Dec) versions: new file names and descriptions · earlier 2026-12-23 00:12 UTC · Claude (Sonnet 5.5, advisory 2) · rows for run_state.py, tests/test_run_state.py and tests/test_run_full_launcher.py (D111) · earlier 2026-12-22 23:45 UTC · Claude (Sonnet 5.5, advisory 2) · rows for screen.py, tests/test_screen.py and tools/run_screen.command (D99) · earlier 2026-12-22 23:05 UTC · Claude (Sonnet 5.5, advisory 2) · row for the one-page mock results PDF · earlier 2026-12-22 22:55 UTC · Claude (Sonnet 5.5, advisory) · rows for tests/test_source_trace.py (D104), focus.py and tests/test_focus.py (D106) · earlier 2026-12-22 16:34 UTC · Claude (Sonnet 5.5, advisory 2) · rows for test3.py and test_test3.py (D104; asked by the memory-service session) · earlier 2026-12-22 16:16 UTC · Claude (Sonnet 5.5, advisory) · row for the new test_persona_prompt.py (D101; the guard test asks every test file to be listed) · earlier 2026-12-22 16:09 UTC · Claude (Sonnet 5.5, advisory 2) · prompt row text for D101 (edited prompt) · earlier 2026-12-22 15:33 UTC · Claude (Sonnet 5.5, advisory 2) · rows for the mock launch 2-pager and its two companion pages · earlier 2026-12-22 15:27 UTC · Claude (Sonnet 5.5, advisory 2) · .command files go into the zip with the execute bit (double-click works after unzipping); rows for run_full.command, run_mock.command and the mock question file · earlier 2026-12-22 12:22 UTC · Claude (Sonnet 5.5, BM folder decision meaning) · the three scheme PDFs renamed (22 Dec); the standalone judge-route PDF row removed (the route is page 2 of the BM doc) · earlier 2026-12-22 11:12 UTC · Claude (Sonnet 5.5, advisory 2) · row for the final evidence-card table · earlier 2026-12-21 23:53 UTC · Claude (Sonnet 5.5, advisory 2) · scheme PDF rows refreshed for 13 cells, the launch brief PDF added · earlier 2026-12-21 23:33 UTC · Claude (Sonnet 5.5, advisory 2) · rows for evidence_cards, graph_improved, cards_build and their tests (D94) · earlier 2026-12-21 23:15 UTC · Claude (Sonnet 5.5, advisory 2) · row for pipeline/benchmark_corpus.py (graph_local imports it) · earlier 2026-12-21 22:49 UTC · Claude (Sonnet 5.5, advisory 2) · rows for lane_debug.py and tests/test_lane_debug.py (advisory, D91) · earlier 2026-12-21 22:45 UTC · Claude (Sonnet 5.5, advisory 2) · rows for test_graph_wiring.py and test_build_package.py; question row says 7 questions · earlier 2026-12-21 22:23 UTC · Claude (Sonnet 5.5, advisory 2) · six rows added: calibration.py, deepinfra_adapter.py, graph_local.py and their tests (the package lacked them, so its score_run and run_pilot could not import) · earlier 2026-12-21 13:44 UTC · Claude (Sonnet 5.5, advisory) · D69: rows for condenser.py, tools/rig_condense.py and tests/test_condenser.py · earlier 2026-12-21 09:24 UTC · Claude (Sonnet 5.5, advisory) · D62: a row for the new sheet tests · earlier 2026-12-21 08:39 UTC · Claude (Sonnet 5.5, advisory) · D61: two rows for the provenance check · earlier 2026-12-20 20:21 UTC · Claude (Sonnet 5.5, advisory 2) · D51: judge.py description says three passes with one re-ask · earlier 2026-12-20 16:34 UTC · Claude (Sonnet 5.5, advisory) · D50: cite_view.py and its tests are listed in the package · earlier 2026-12-20 15:38 UTC · Claude (Sonnet 5.5, advisory) · cleanup (Lior, 20 Dec): the pilot history, persona_only, the trap text, the keyless note and pages.py are no longer listed; the trap JSON is; PDF descriptions updated · earlier 2026-12-20 15:11 UTC · Claude (Sonnet 5.5, advisory 2) · lists sheet_sync.py and its tests (D46) · earlier 2026-12-20 14:35 UTC · Claude (Sonnet 5.5, advisory 2) · lists the lanes, answer store, connect and redact modules and the run modules the list was missing (smoke, full_run, run_check, score_run, recipes, references, probes, report, pages) with their tests (D44) · earlier 2026-12-20 14:22 UTC · Claude (Sonnet 5.5) · lists model_note.py, its tests, the judge-route PDF and the 640-word prompt (D43) · earlier 2026-12-20 11:17 UTC · Claude (Sonnet 5.5, advisory 2) · lists oracle-benchmark-passages.patch · earlier: 2026-12-20 10:34 UTC · Claude (Sonnet 5.5, advisory 2) · package also lists oracle-benchmark-path.patch (partial-corpus cell) · earlier: 2026-12-19 23:58 UTC · Claude (Sonnet 5.5, advisory 2) · package lists the 20 Dec scheme PDFs, the judge/adapter/scoring code, the private audit and design notes, both prompt drafts and the run-1 questions (no keys file) · earlier: 2026-12-19 19:00 UTC · package lists the 19 Dec scheme PDFs and the type-tags workbook v0.1 · earlier: 2026-12-19 19:00 UTC · Claude (Fable 5.2) for Lior · paths follow the move of the originals into benchmark/; the package is now a snapshot of the folder
"""Build the benchmark package: one zip holding every file of the Oracle benchmark, with 00_START_HERE.md on top.

    python3 -m benchmark.build_package            # from the meatCODE folder

The package is a COPY. The files it lists as "canonical" are the ones to edit; run this again after any change so the
package agrees with them. It contains private material (question texts, names, the working parameter sheet), so it is
written only to git-ignored `benchmark/private/package/` and to ~/Downloads. Never commit it and never upload it.
"""
import datetime
import hashlib
import os
import re
import sys
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = os.path.expanduser("~")
DOWNLOADS = os.path.join(HOME, "Downloads")
NAME = "MeatCODE_Benchmark_Package"
import glob
_MEMORY = glob.glob(os.path.join(HOME, "Library/Application Support/orca/claude-profiles/*/home/projects/*/memory/"
                                       "meatcode-benchmark-ab-project.md"))
MEMORY_FILE = _MEMORY[0] if _MEMORY else os.path.join(HOME, "meatcode-benchmark-ab-project.md")

# (folder in the package, canonical path, role, private?)   repo paths are relative to the meatCODE folder
FILES = [
    ("01_instructions", "benchmark/private/briefs/BENCHMARK_DEV_BRIEF.md",
     "THE instructions: decisions D1-D38, run design 6C, pipeline plan 6D, open items (section 13)", False),
    ("01_instructions", "benchmark/private/briefs/AB_TEST_DEV_BRIEF.md",
     "Design of the later blind tester A/B; refers to the benchmark brief", False),
    ("02_parameters", "benchmark/private/parameters/BENCHMARK_PARAMETERS_DRAFT.xlsx",
     "Parameter workbook, repo copy: 40 candidates, six recipes, Scoring method tab, Recipe debug (19 Dec) tab", False),
    ("02_parameters", "benchmark/private/parameters/BENCHMARK_PARAMETERS_DRAFT_with_calculation.xlsx",
     "Lior's working copy of the workbook (source of the repo copy; the Include? marks live in the Google Sheet)", True),
    ("02_parameters", "benchmark/private/parameters/benchmark_type_tags_and_weights_DRAFT.xlsx",
     "Question type tags and draft weights v0.1 (19 Dec, regenerated; applies D24 and D27); holds question texts", True),
    ("03_scheme_for_readers", "benchmark/private/scheme/BM doc (28 Dec).pdf",
     "3 pages, 28 Dec, run 1 = 5 questions x 13 cells x 3 repetitions in two phases (D111, D113): pipeline route, the judge route and the parameter matrix (41 parameters, 24 can count in the index, 3 left out)", True),
    ("03_scheme_for_readers", "benchmark/private/scheme/BM dev doc (28 Dec).pdf",
     "3 pages, 28 Dec, 5 questions x 13 cells (D94 to D114): pipeline cards with status; two tests plus Test 3, value index, free lane, question types, weights; judge, self-checks and open items (the workbook's Types sheet still shows an older set of five first-run questions)", True),
    ("03_scheme_for_readers", "benchmark/private/scheme/Mock launch 2 pager (24 Dec).pdf",
     "2 pages, 24 Dec: the mock rehearsal (7 cells x 2 questions x 2 repetitions): rules, scheme, judging, alerts, checklist; written before the mock ran, now with a box of plan against what happened (history)", True),
    ("03_scheme_for_readers", "benchmark/private/scheme/Mock results 1 pager (28 Dec).pdf",
     "1 page, 28 Dec: what the mock rehearsal showed (run bm-mock1-20261222): your pass criteria checked, scores per cell with their limits, what it taught (judge speed, quote check), what was fixed since (D104 to D114) and what is next", True),
    ("01_instructions", "benchmark/private/launch/ANSWER_DATA_AND_LABELS_22Dec.md",
     "Every label and data field kept from the model answers in the mock (no scoring)", True),
    ("01_instructions", "benchmark/private/launch/MOCK_CHECKS_AND_ALERTS_22Dec.md",
     "The mock checked against Lior's criteria, and what he may have missed (22 Dec)", True),
    ("03_scheme_for_readers", "benchmark/private/scheme/BM launch brief (28 Dec).pdf",
     "2 pages, 28 Dec, 5 questions x 13 cells in two phases (D94 to D114): what we run, how, and what must be true first (gates, plan of $46.2, caps)", True),
    ("01_instructions", "benchmark/private/briefs/FREEZE_RECORD_22DEC.md",
     "The freeze record of run 1: which files are frozen, with their hashes and the dated change notes. PRIVATE", True),
    ("08_background", "benchmark/private/graph/cards/evidence_cards_v1.json",
     "The evidence-card table of the improved graph cell (D94): 840 corpus rows, study type, year, journal, matrix, method, and the sample and replicate quotes from the one-off extraction (22 Dec); its sha256 goes into every improved-cell answer", True),
    ("01_instructions", "benchmark/private/briefs/RUN_PARAMETERS_AUDIT_20Dec.md",
     "Every run parameter of the first run, checked against code and brief, with ranked findings (20 Dec)", False),
    ("01_instructions", "benchmark/private/briefs/WEIGHTS_CHECK_20Dec.md", "Check of the Test 2 weights, weights v0.2 PROPOSED (20 Dec)", False),
    ("01_instructions", "benchmark/private/briefs/ORACLE_CELLS_DESIGN.md", "How the runner reaches the three MeatCODE cells (D28 to D31)", False),
    ("02_parameters", "benchmark/private/parameters/weights_v0.2_PROPOSED.json", "Weights v0.2 PROPOSED as a table the scorer reads", False),
    ("06_questions_PRIVATE", "benchmark/private/questions/oracle_mock_questions_DRAFT.jsonl", "The 2 questions of the mock rehearsal (22 Dec). PRIVATE: question texts", True),
    ("06_questions_PRIVATE", "benchmark/private/questions/oracle_run1_questions_DRAFT.jsonl", "The 5 questions of run 1 (D113, 28 Dec). PRIVATE: question texts", True),
    ("06_questions_PRIVATE", "benchmark/private/questions/trap_must_not_include_DRAFT.json", "Must-not-include lists for the two traps (DRAFT, 20 Dec; the scorer reads this file). PRIVATE", True),
    ("06_questions_PRIVATE", "benchmark/private/prompts/shared_prompt_DRAFT.txt", "The CHOSEN shared prompt (persona, answer rules and the closing MODEL NOTE section; edited by Lior on 22 Dec, D101, one sentence put back, D110: 508 words; frozen for run 1). PRIVATE", True),
    ("04_runner_scaffold", "benchmark/README.md",
     "Runner design, D23 search settings, vendor control table, what the 5-answer pilot must verify", False),
    ("04_runner_scaffold", "benchmark/__init__.py", "Package marker", False),
    ("04_runner_scaffold", "benchmark/answer_record.py", "One record per answer, same shape for every vendor", False),
    ("04_runner_scaffold", "benchmark/anthropic_adapter.py", "Sonnet 5.5 / Opus 5.5 with Anthropic web search", False),
    ("04_runner_scaffold", "benchmark/tracing.py", "JSONL sink and Langfuse tracer: one chat session per run and model setting, the whole chat in each trace (integration, 6B)", False),
    ("04_runner_scaffold", "benchmark/judge.py", "The judge: DeepSeek V4.1-Flash-1214 through DeepInfra (client, checks, three passes with one re-ask, smoke test)", False),
    ("04_runner_scaffold", "benchmark/test3.py", "D104: Test 3, the evidence profile: a third weighting of the same verdicts, offline", False),
    ("04_runner_scaffold", "benchmark/sensitivity.py", "D112: the ranking without each parameter, from the saved verdicts, offline", False),
    ("04_runner_scaffold", "benchmark/tests/test_sensitivity.py", "Tests of the ranking without each parameter", False),
    ("04_runner_scaffold", "benchmark/run_state.py", "D111: one free line saying how many answers a run folder already holds (API cells / local Oracle cells); the run launchers print it before the plan", False),
    ("04_runner_scaffold", "benchmark/screen.py", "D99: the screening test of the answerable run-1 questions: keyword terms, the pass rule, the improved-cell retrieval look, focused judge, report", False),
    ("04_runner_scaffold", "benchmark/focus.py", "D106: focused scoring: the groups of source-related parameters and the checks behind score_run --params", False),
    ("04_runner_scaffold", "benchmark/value_index.py", "D96: cost, speed and source economy scored by code, and the value index beside the quality index", False),
    ("04_runner_scaffold", "benchmark/scoring.py", "Scorer: index, Test 1 and Test 2 from the same scores, judge self-checks carried beside them, no gate", False),
    ("04_runner_scaffold", "benchmark/oracle_adapter.py", "Runner side of the three MeatCODE cells", False),
    ("04_runner_scaffold", "benchmark/condenser.py", "Keyword condenser of the classic MeatCODE cells (D68, D69): one cached model call per question, benchmark-only", False),
    ("04_runner_scaffold", "benchmark/openai_adapter.py", "GPT-6.2 Sol with OpenAI web search (fakes only)", False),
    ("04_runner_scaffold", "benchmark/google_adapter.py", "Gemini 4 with Grounding with Google Search (fakes only)", False),
    ("04_runner_scaffold", "benchmark/vendor_http.py", "Shared HTTPS helper of the vendor adapters", False),
    ("04_runner_scaffold", "benchmark/leak_check.py", "Flags returned URLs that point at our own repo or site", False),
    ("04_runner_scaffold", "benchmark/fakes.py", "Fake client for tests and dry runs", False),
    ("04_runner_scaffold", "benchmark/run_pilot.py", "Pilot runner; dry run by default", False),
    ("04_runner_scaffold", "benchmark/build_package.py", "Builds this package", False),
    ("04_runner_scaffold", "benchmark/START_HERE.md", "Map of the benchmark folder and the rules for agents", False),
    ("04_runner_scaffold", "benchmark/tools/autocommit.py", "Commits the public part of the folder to GitHub dev", False),
    ("04_runner_scaffold", "benchmark/tests/test_benchmark_scaffold.py", "Tests of the scaffold, no network", False),
    ("04_runner_scaffold", "benchmark/model_note.py", "The answering model's own note (D43): cut off the answer before scoring; notes.md beside the judge's notes", False),
    ("04_runner_scaffold", "benchmark/tests/test_model_note.py", "Tests of the model note", False),
    ("04_runner_scaffold", "benchmark/cite_view.py", "The citation view (D50): turns each vendor's structured citations into [n] markers in the text the judge and the code recipes read; the stored answer is never changed", False),
    ("04_runner_scaffold", "benchmark/tests/test_cite_view.py", "Tests of the citation view", False),
    ("04_runner_scaffold", "benchmark/answer_store.py", "The shared answer store (D44): answers.jsonl canonical, lanes.jsonl, run.json, derived answers.sqlite index; one read_jsonl and one last-line-wins for every stage", False),
    ("04_runner_scaffold", "benchmark/lanes.py", "The answer lanes (D42/D44): one sequential lane per provider and model, one Oracle lane, circuit breaker, spend cap, one writer, time projection", False),
    ("04_runner_scaffold", "benchmark/sheet_sync.py", "The live Google Sheet (D46): service-account sign-in, Sheets client, background pusher, lane board, rebuild command; the key and the sheet id live in the private keys file, never here", False),
    ("04_runner_scaffold", "benchmark/tests/test_sheet_sync.py", "Tests of the live sheet against a loopback fake Google (no network)", False),
    ("04_runner_scaffold", "benchmark/tests/test_sheet_judge_view.py", "Tests of the judge columns, sorted answers and the judge-setup, cells and references tabs of the live sheet (D62; no network)", False),
    ("04_runner_scaffold", "benchmark/connect.py", "The free connect check per lane (model listing calls, rate-limit facts)", False),
    ("04_runner_scaffold", "benchmark/redact.py", "Key scrubber shared by the smoke test, the lanes and the connect step", False),
    ("04_runner_scaffold", "benchmark/smoke.py", "The smoke test: one question on every cell and the judge, now with the store stage and the time projection", False),
    ("04_runner_scaffold", "benchmark/full_run.py", "The one-command run: plan, preflight, references, answers (lanes), check, pool, score, probes, report", False),
    ("04_runner_scaffold", "benchmark/run_check.py", "The post-run check before any judge money is spent", False),
    ("04_runner_scaffold", "benchmark/score_run.py", "The score-run: answers through the recipes to the report numbers", False),
    ("04_runner_scaffold", "benchmark/recipes.py", "The 22 scoring recipes that need no answer key", False),
    ("04_runner_scaffold", "benchmark/references.py", "The frozen references (question lists, persona flags, key-point pool) built with no human and no answer key", False),
    ("04_runner_scaffold", "benchmark/probes.py", "The judge probes (planted defects, padding, order), numbers only", False),
    ("04_runner_scaffold", "benchmark/report.py", "One report.md per run, caveats first", False),
    ("04_runner_scaffold", "benchmark/tests/test_answer_store.py", "Tests of the answer store", False),
    ("04_runner_scaffold", "benchmark/tests/test_lanes.py", "Tests of the lanes (dry runs through run_pilot included)", False),
    ("04_runner_scaffold", "benchmark/tests/test_connect.py", "Tests of the connect check, the plan's lane lines and the answers cap", False),
    ("04_runner_scaffold", "benchmark/tests/test_smoke.py", "Tests of the smoke test (store stage included)", False),
    ("04_runner_scaffold", "benchmark/tests/test_full_run.py", "Tests of the one-command run", False),
    ("04_runner_scaffold", "benchmark/tests/test_run_check.py", "Tests of the post-run check", False),
    ("04_runner_scaffold", "benchmark/tests/test_score_run.py", "Tests of the score-run", False),
    ("04_runner_scaffold", "benchmark/tests/test_persona_prompt.py", "Tests that read the real shared prompt (skipped where the private file is absent): the rules the scorer derives, the launchers' prompt file, a dry run on it", False),
    ("04_runner_scaffold", "benchmark/tests/test_source_trace.py", "Tests of the retrieved-sources trace (D104): the Google redirect resolver (one request to Google's own host, nothing fetched from a publisher), the OpenAI merge of searches, the sheet column", False),
    ("04_runner_scaffold", "benchmark/tests/test_recipes.py", "Tests of the recipes", False),
    ("04_runner_scaffold", "benchmark/tests/test_references.py", "Tests of the references", False),
    ("04_runner_scaffold", "benchmark/tests/test_probes.py", "Tests of the judge probes", False),
    ("04_runner_scaffold", "benchmark/tests/test_report.py", "Tests of the report", False),
    ("04_runner_scaffold", "benchmark/tests/test_judge.py", "Tests of the judge", False),
    ("04_runner_scaffold", "benchmark/tests/test_value_index.py", "Tests of the value index", False),
    ("04_runner_scaffold", "benchmark/tests/test_test3.py", "Tests of Test 3", False),
    ("04_runner_scaffold", "benchmark/tests/test_run_full_launcher.py", "Tests of the real run launcher with stub programs (D111): the two parts and their words, the checks each part needs, the remembered run id, the Google reminder; synthetic values only", False),
    ("04_runner_scaffold", "benchmark/tests/test_run_state.py", "Tests of run_state (the one-line state of a run folder): counts only, no text", False),
    ("04_runner_scaffold", "benchmark/tests/test_screen.py", "Tests of the screening module (D99): terms, every rule of the pass rule, retrieval rows, report, commands; synthetic ids only", False),
    ("04_runner_scaffold", "benchmark/tests/test_focus.py", "Tests of focused scoring (D106): groups, folder guard, dry runs with the fake judge", False),
    ("04_runner_scaffold", "benchmark/tests/test_scoring.py", "Tests of the scorer", False),
    ("04_runner_scaffold", "benchmark/tests/test_oracle_adapter.py", "Tests of the Oracle-cell adapter", False),
    ("04_runner_scaffold", "benchmark/tests/test_oracle_local.py", "Tests of the local Oracle launcher helper", False),
    ("04_runner_scaffold", "benchmark/calibration.py", "The calibration cell(s) (D82): scored, shown beside the ranked cells, never ranked", False),
    ("04_runner_scaffold", "benchmark/tests/test_calibration.py", "Tests of the calibration cell rules", False),
    ("04_runner_scaffold", "benchmark/deepinfra_adapter.py", "DeepSeek V4.1 Flash 1214 through DeepInfra as an answerer, the calibration cell (D82; fakes only until the calibration run)", False),
    ("04_runner_scaffold", "benchmark/tests/test_deepinfra_adapter.py", "Tests of the DeepInfra answerer against a fake server", False),
    ("04_runner_scaffold", "pipeline/benchmark_corpus.py", "Helper the graph cell and the partial-corpus cell import (lazily): the frozen paper list, DOI normalising and the DOI-to-graph-file-name rule (repo file outside benchmark/, published to dev)", False),
    ("04_runner_scaffold", "benchmark/graph_local.py", "The new graph cell (D87): local retrieval on the curated graph, reranker, passages under corpus source ids; benchmark-only, read-only", False),
    ("04_runner_scaffold", "benchmark/tests/test_graph_local.py", "Tests of the new graph cell on fakes (no network, no database)", False),
    ("04_runner_scaffold", "benchmark/evidence_cards.py", "Evidence cards (D94): one card per paper from the corpus table's typed columns, the agreement label set and the evidence-tier rule; pure functions", False),
    ("04_runner_scaffold", "benchmark/tests/test_evidence_cards.py", "Tests of the evidence cards, the quote string check, the tier rule and the card table (synthetic rows)", False),
    ("04_runner_scaffold", "benchmark/graph_improved.py", "The improved local graph cell (D94): answer-step changes only (layout, cards, agreement label, tier); the 13th cell of run 1", False),
    ("04_runner_scaffold", "benchmark/tests/test_graph_improved.py", "Tests of the improved graph cell on fakes (no network, no database)", False),
    ("04_runner_scaffold", "benchmark/cards_build.py", "Builds the evidence-card table and runs the one-off sample/replicates extraction under a hard cost cap (D94); reads the databases read-only", False),
    ("04_runner_scaffold", "benchmark/tests/test_cards_build.py", "Tests of the card builder and the capped extraction on fakes (no network, no database)", False),
    ("04_runner_scaffold", "benchmark/tests/test_graph_wiring.py", "Tests of the new graph cell wired into the runner (run_pilot, lanes, connect, smoke, sheet_sync, report) on fakes", False),
    ("04_runner_scaffold", "benchmark/lane_debug.py", "Read-only stage-by-stage diagnosis of MeatCODE answers (D91): where in the chain an answer went wrong", False),
    ("04_runner_scaffold", "benchmark/tests/test_lane_debug.py", "Tests of the lane diagnosis (no network, no database)", False),
    ("04_runner_scaffold", "benchmark/tests/test_build_package.py", "Guard: every module and every test file of benchmark/ is in this package list", False),
    ("04_runner_scaffold", "benchmark/tests/test_condenser.py", "Tests of the keyword condenser, the rig patch and the adapter hooks (D69)", False),
    ("04_runner_scaffold", "benchmark/tests/test_vendor_adapters.py", "Tests of the OpenAI and Google adapters", False),
    ("04_runner_scaffold", "benchmark/tools/oracle_local.py", "Helper of the local Oracle launcher", False),
    ("04_runner_scaffold", "benchmark/tools/rig_condense.py", "Keyword patch of the local Oracle rig, installed in its own process only (D69)", False),
    ("04_runner_scaffold", "benchmark/tools/provenance_check.py", "Read-only proof that the MeatCODE cells use the Render dev service's code, corpus and graph (D61)", False),
    ("04_runner_scaffold", "benchmark/tests/test_provenance_check.py", "Tests of the provenance check", False),
    ("04_runner_scaffold", "benchmark/tools/run_oracle_local.command", "Double-click launcher of the local Oracle (D31)", False),
    ("04_runner_scaffold", "benchmark/tools/run_full.command", "Double-click launcher of the real run (run 1); types the word before anything is spent", False),
    ("04_runner_scaffold", "benchmark/tools/run_screen.command", "Double-click launcher of the D99 screening test (typed word SCREEN; caps 4 + 1 USD)", False),
    ("04_runner_scaffold", "benchmark/tools/run_mock.command", "Double-click launcher of the mock, the last rehearsal before run 1 (7 cells x 2 questions x 2 repetitions)", False),
    ("05_oracle_integration_D26", "server/oracle_answer_settings.py",
     "Env switches ORACLE_ANSWER_MODEL / _MAX_TOKENS / _TIMEOUT / _EFFORT for both Oracles (queued, not published)", False),
    ("05_oracle_integration_D26", "tests/test_oracle_answer_settings.py", "Tests of the switches", False),
    ("05_oracle_integration_D26", "oracle-benchmark-path.patch",
     "The server change published to dev as f903f98 on 20 Dec (benchmark mode, both Oracles, partial-corpus cell with migration 0054 and pipeline/benchmark_corpus.py, 41 tests); kept for reference", False),
    ("05_oracle_integration_D26", "oracle-benchmark-passages.patch",
     "Second queued server change: the benchmark report carries the passage text the model saw (sources[].passages); one commit on dev, not published until Lior runs push-kg", False),
    ("06_questions_PRIVATE", "benchmark/private/questions/MeatCODE Oracle Benchmark - User Question Inventory.xlsx",
     "Daniel's question inventory (export of 12 Dec). PRIVATE: question texts and asker names", True),
    ("07_blind_ab_test", "platform_docs/ORACLE_AB_TEST.md", "The blind A/B round as built and verified on staging", False),
    ("07_blind_ab_test", "analysis/ab_test_agent/README.md", "Scripted agents that test the A/B round on staging", False),
    ("08_background", "benchmark/docs/research/Scientific benchmarks for MeatCODE.md", "Research report of 3 Nov on published benchmarks", False),
    ("08_background", "benchmark/docs/research/notes/text_retrieval_reasoning.md", "Research note", False),
    ("08_background", "benchmark/docs/research/notes/graph_food_science.md", "Research note", False),
    ("08_background", "benchmark/docs/research/notes/multimodal_numbers_sensory.md", "Research note", False),
    ("08_background", "benchmark/docs/research/notes/evidence.csv", "Sources of the research report", False),
    ("09_superseded_history", "analysis/rag_eval/benchmark.py",
     "OLDER retrieval evaluation (Oct). Not the Dec benchmark; kept so nobody mistakes it for the runner", False),
    ("10_state_and_memory", MEMORY_FILE,
     "Claude memory of this work: decisions by date, what is built, what is queued. PRIVATE (names)", True),
]

LOG_FILES = [("AGENT_UPDATE_LOG.md", "AGENT_UPDATE_LOG_benchmark_entries.md"),
             ("PROJECT_STATE.md", "PROJECT_STATE_benchmark_entries.md")]
LOG_WORDS = re.compile(r"benchmark|BM doc|judge|ORACLE_ANSWER_|oracle_answer_settings|Langfuse", re.I)


def _abs(path):
    return path if os.path.isabs(path) else os.path.join(REPO, path)


def _shown(path):
    return path.replace(HOME, "~") if os.path.isabs(path) else path


def _log_entries(path):
    """The dated entries (## 20..) of a log that mention the benchmark, newest first as in the file."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    parts = re.split(r"(?m)^(?=## 20\d\d-)", text)
    return [p.rstrip() + "\n" for p in parts if p.startswith("## 20") and LOG_WORDS.search(p)]


def _queue_lines():
    """The lines still waiting in the publish queue (not the done list)."""
    path = os.path.join(REPO, "Release Center", "kg-queue.txt")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [l.rstrip() for l in fh if l.strip() and not l.startswith("#")]


def build(stamp=None):
    now = datetime.datetime.now(datetime.timezone.utc)
    stamp = stamp or now.strftime("%Y-%m-%d %H:%M UTC")
    rows, members, missing = [], [], []
    for folder, path, role, private in FILES:
        full = _abs(path)
        if not os.path.exists(full):
            missing.append(_shown(path))
            continue
        with open(full, "rb") as fh:
            data = fh.read()
        arc = "%s/%s" % (folder, os.path.basename(full))
        changed = datetime.datetime.fromtimestamp(os.path.getmtime(full)).strftime("%d %b %H:%M")
        rows.append((arc, _shown(path), role, "yes" if private else "", changed, hashlib.sha256(data).hexdigest()[:12]))
        members.append((arc, data))
    for src, out in LOG_FILES:
        full = os.path.join(REPO, src)
        if not os.path.exists(full):
            missing.append(src)
            continue
        entries = _log_entries(full)
        text = ("# Entries of `%s` that mention the benchmark (%d), copied %s\n\nThe full file is in the repo; "
                "this is an extract, newest first.\n\n" % (src, len(entries), stamp)) + "\n".join(entries)
        arc = "10_state_and_memory/" + out
        rows.append((arc, src + " (extract)", "State and audit trail, benchmark entries only", "",
                     datetime.datetime.fromtimestamp(os.path.getmtime(full)).strftime("%d %b %H:%M"),
                     hashlib.sha256(text.encode()).hexdigest()[:12]))
        members.append((arc, text.encode("utf-8")))
    queue = _queue_lines()
    start = _template().format(stamp=stamp,
                              table="\n".join("| `%s` | `%s` | %s | %s | %s | `%s` |" % r for r in rows),
                              missing=("\n".join("- `%s`" % m for m in missing) or "- none"),
                              queue=("\n".join("- `%s`" % q for q in queue) or "- nothing waiting"))
    targets = [os.path.join(REPO, "benchmark", "private", "package", NAME + ".zip"),
               os.path.join(DOWNLOADS, NAME + ".zip")]
    for target in targets:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
            _add(zf, NAME + "/00_START_HERE.md", start)
            for arc, data in members:
                _add(zf, NAME + "/" + arc, data)
    with open(os.path.join(REPO, "benchmark", "private", "package", "00_START_HERE.md"), "w", encoding="utf-8") as fh:
        fh.write(start)
    return targets, len(members) + 1, missing


def _add(zf: zipfile.ZipFile, name: str, data) -> None:
    """Write one member. A `.command` launcher gets the execute bit (rwxr-xr-x): without it Finder says "you do not have the appropriate access privileges" after unzipping."""
    info = zipfile.ZipInfo(name, date_time=datetime.datetime.now().timetuple()[:6])
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3                                              # Unix: the mode below is read from external_attr
    info.external_attr = ((0o755 if name.endswith(".command") else 0o644) << 16)
    zf.writestr(info, data)


# The text of the package's start file summarises the private brief, so it lives in private/ and is not in this file.
TEMPLATE = os.path.join(REPO, "benchmark", "private", "package", "START_HERE_TEMPLATE.md")


def _template():
    with open(TEMPLATE, encoding="utf-8") as fh:
        return fh.read()


if __name__ == "__main__":
    targets, count, missing = build()
    for t in targets:
        print("wrote %s (%d files, %.0f KB)" % (t, count, os.path.getsize(t) / 1024))
    if missing:
        print("NOT FOUND: " + ", ".join(missing))
        sys.exit(1)
