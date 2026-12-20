_Last updated: 2026-12-20 10:51 UTC · Claude (Sonnet 5.5, advisory) · score_run.py (a whole run through the recipes to the Test 1 / Test 2 report: worker pool, resume, spend cap) and the smoke test's citation-form check; earlier: 2026-12-20 10:38 UTC · Claude (Sonnet 5.5, advisory) · smoke.py (one question on every adapter, then the judge and, with --score, the recipes), recipes.py (22 scoring recipes), the Oracle's corpus check for the partial cell (M3); earlier: 2026-12-19 23:54 UTC · Claude (Sonnet 5.5, advisory) · scoring.py can score a run without answer keys (`--references`); earlier: the index, judge default V4.1 Flash 1214, OpenAI and Google adapters, `--check-env`, Oracle cap 16,000_

# Benchmark runner scaffold (WP3 / WP8, started 19 Dec 2026)

> **19 Dec 2026, later (Lior):** this folder now holds all the original benchmark files and its public part (code, tests, this README, research notes) is committed to GitHub `dev` automatically. That replaces "this folder stays local and untracked" below. Private material lives under `private/` and is never committed. See `START_HERE.md`.

Local scaffold for the model arm of the benchmark (`platform_docs/BENCHMARK_DEV_BRIEF.md`: D21, D22, D23, 6C). Nothing here has called a live API yet: tests and `--dry-run` use a fake client. **No question text, persona text, answers or results belong in this folder or in git** (they live under `data/`, which is git-ignored).

## Files

| File | What it does |
|---|---|
| `answer_record.py` | The one record per answer, the same shape for every vendor: queries, sources, citations, the vendor's billed search count next to the logged one, usage, cost, settings, notes, raw-file hashes. Trace id from run + cell + question + repetition (same algorithm as `Langfuse.create_trace_id(seed=...)`). Schema 2 adds `repetition` (1-based), so a scorer can group the three repetitions of one question in one cell. |
| `anthropic_adapter.py` | Sonnet 5.5 / Opus 5.5 with Anthropic's own `web_search` tool. `build_request` pins every setting; raw JSON is saved before parsing; `pause_turn` is resumed (capped); transient errors retried with attempts counted; truncation and refusal recorded as results (no fallback model). |
| `fakes.py` | Fake client and response builders (synthetic text, `example.org`), plus loopback fake servers for the MeatCODE Oracle, DeepInfra, OpenAI and Google APIs. |
| `vendor_http.py` | A small stdlib HTTPS client shared by the OpenAI and Google adapters: the key goes in a header, only to the vendor's own host over https (or to loopback in the tests); reads plain JSON or a server-sent-events stream; never puts a key in an error text. |
| `openai_adapter.py` | GPT-6.2 Sol with OpenAI's own `web_search` tool (Responses API, streamed, `store` off). `build_request` pins every setting (same cap of 5 tool calls and US location as the Anthropic cells, D23; effort `low` or `high`; no temperature); the answer's cited spans are kept (`claim_text`, start and end); cost counts the search actions. **Written from the docs, never run against the real API.** |
| `google_adapter.py` | Gemini 4 Carbon / Hydrogen with Grounding with Google Search (Interactions API, `Api-Revision` header). No search cap and no location setting exist for Google (recorded in every record's settings); the logged query count is not the billed count (noted on every record). Thinking tokens are billed as output. **Written from the docs, never run against the real API.** |
| `leak_check.py` | After each answer, compares every returned URL with a deny list (our repo and site, plus `--deny-file`). Flags are stored on the record. |
| `tracing.py` | `JsonlSink` (always) and `LangfuseTracer` (optional, Langfuse Python SDK v5): one trace per answer, a generation spanning the real API call, one `tool` child per search, usage and cost attached. Default text policy `hashes` sends no question, answer or query text. |
| `run_pilot.py` | Pilot runner. Dry run by default; live needs `--live --confirm-spend` and a private questions file. `--repetitions N` (default 1, at most 10; D33 uses 3) runs N complete rounds of every question x cell, round 2 only after round 1, each answer in its own blank chat; a re-run with the same run id skips exactly the answers already recorded as ok. |
| `oracle_adapter.py` | Runner side of the three MeatCODE cells (`oracle:classic-full`, `oracle:classic-partial`, `oracle:graph`): sends the question and the shared persona to the local Oracle's token-gated benchmark path (a blank session every time, one request at a time, the token only to 127.0.0.1), reads the server's own `benchmark` report, checks it against what was sent (persona hash, no history or memory, the answer model) and fills the same `AnswerRecord`. A missing or contradicting report makes the answer `failed`. Also `preflight` (version, health, graph). |
| `tools/run_oracle_local.command` | Double-click on Lior's Mac (decision D31): clean checkout of the dev code, network check for the dev database, a private run file with a fresh token, the server on 127.0.0.1 only, then a preflight. It needs the dev branch to hold the benchmark path (`server/oracle_benchmark.py`) and stops with a message until it does. Nothing is set on Render. |
| `tools/oracle_local.py` | Its helper (stdlib only; never prints a key, token or address): `check-neon`, `env`, `serve` (loopback only), `preflight`. |
| `tests/test_oracle_local.py` | 16 tests for the helper, with local stub servers: `python3 benchmark/tests/test_oracle_local.py` |
| `tests/test_oracle_adapter.py` | 37 tests for the adapter and the pilot's Oracle cells (including three repetitions and resume) against `fakes.FakeOracleServer` (synthetic, loopback, no cost): `python3 benchmark/tests/test_oracle_adapter.py` |
| `judge.py` | The judge: DeepSeek (open weights) through DeepInfra's OpenAI-compatible API (decisions D18, D20, and Lior's 19 Dec choice of DeepInfra as the provider). `JudgeConfig` pins the model id, reasoning effort, temperature and token cap (its sha256 is in every record); the key goes only to api.deepinfra.com (or loopback in tests) and never into a record or file; 429 and 5xx are retried; a reply from another model than the pinned one fails the call. Code checks what comes back: the JSON shape, that every quoted sentence is really in the answer, and the agreement of two passes (pass 2 shows the items in reversed order). Model DECIDED 20 Dec 2026 (D35): checkpoint `deepseek-ai/DeepSeek-V4.1-Flash-1214` (0.20 / 0.60 USD per million tokens); effort high and temperature 0 are PROPOSED defaults (a thinking-mode model may ignore temperature; `smoke --compare-effort` is the first live call to make). Has one EXAMPLE recipe to prove the harness; the real recipes of the judged parameters are not written. `python3 -m benchmark.judge smoke` (dry against a fake server; `--live --confirm-spend` calls DeepInfra once). |
| `tests/test_judge.py` | 36 tests for the judge against `fakes.FakeDeepInfraServer` (synthetic, loopback, no cost): `python3 benchmark/tests/test_judge.py` |
| `tests/test_vendor_adapters.py` | 30 tests for the OpenAI and Google adapters and their cells in `run_pilot` (every setting pinned, every failure mode of the fake servers, key never in a record or raw file, host allow-list, `--check-env` prints names only, three repetitions across all vendors): `python3 benchmark/tests/test_vendor_adapters.py` |
| `scoring.py` | From per-parameter scores to the benchmark's numbers (code only, no model, no key): a weights table loaded from a private JSON file (no weight is in this code; its sha256 goes into every result), the weight of each parameter per question (primary type, or 2 x primary + secondary over 3; a parameter that needs a prompt rule counts only when that rule was in the prompt that was run, and one that needs a reference (a key, a flag, a list) only when that kind of reference exists for the run, so a run without answer keys is scored on what needs none), the per-answer index, Test 1 (equal weights) and Test 2 (the table) from the same scores, the mean of the repetitions then of the questions (each question weighs the same), a seeded bootstrap interval (D33), a per-parameter table (mean, spread, scored, N/A) and the two rankings. **No pass/fail gate (D35):** the judge's self-check numbers are carried beside the scores and never change them. `python3 -m benchmark.scoring check --weights <file> --types AP,TRAP [--rules ...] [--references ...]` shows what a table does (weight per tab, heaviest parameters, how far Test 2 is from Test 1). The recipes that turn verdicts into scores are not written yet. |
| `tests/test_scoring.py` | 29 tests with synthetic weights (every rule of the index, the no-gate guarantee, the seeded bootstrap, the check command; one test of the private table is skipped when that file is absent): `python3 benchmark/tests/test_scoring.py` |
| `recipes.py` | The scoring recipes of the judged parameters that need no answer key (WP4): 22 recipes (21 per answer, ST-S6 per question and cell). The judge returns closed verdicts (yes / partly / no) each with a sentence quoted from the answer; CODE does the arithmetic (count and divide, checklist, start at 100 and subtract, pass/fail); two passes in opposite order; a short free-text `note` per answer that is stored and shown, never scored. Code-only parameters (reading line, quotes, citation links) never call the judge. 18 of the 22 run without source text; QN-S2a, QN-S2b, QN-S5 and QL-B3 are reported as unscorable until the page fetcher and passage filter exist. The prompts are DRAFT and have not met the real judge. No gate (D35): checks are numbers beside the scores. `python3 -m benchmark.recipes list` |
| `tests/test_recipes.py` | 39 tests (every recipe's arithmetic, the empty and not-applicable rules, a stub judge and the real judge client against the scripted fake): `python3 benchmark/tests/test_recipes.py` |
| `smoke.py` | The smoke test before the full run: ONE question on EVERY adapter (Anthropic, OpenAI, Google, the three Oracle cells), one family at a time so a stop in one never hides the others, then the judge (listed, JSON form, does reasoning effort change anything) and, with `--score`, the recipes on one real answer. Checks plumbing (answer, text, raw-file hash, model, usage, search count, sources, citations, our own site, the Oracle's corpus), never quality; the report projects the full run's cost from the one question. Dry by default; `--live --confirm-spend` and a private questions file for real. A re-run with the same `--run-id` asks only the cells that did not finish. `python3 -m benchmark.smoke` |
| `tests/test_smoke.py` | 28 tests (every check, a crashing family, refusals, missing keys stop before any call, redaction of key-like text, no question text in the report): `python3 benchmark/tests/test_smoke.py` |
| `score_run.py` | The score-run: one command from a run's `answers.jsonl` through the recipes to the report of `scoring.summarise`. A pool of worker threads scores the answers (only status `ok`; truncated and failed are listed, not scored), ST-S6 is scored per (question, cell) over the repetitions, a spend cap (`--max-cost`, live default 12 USD) stops new work, and a re-run in the same folder does only what is not done (an answer with a failed recipe is tried again). Writes `judge.jsonl` (every judge call), `scores.jsonl`, `consistency.jsonl`, `results.json` and the judge's raw files into `<run>/scoring/`. Prompt rules default to the two of the shared prompt (D38), references to none (a keyless run). Dry by default with a fake judge (the numbers mean nothing); `--live --confirm-spend` for real. `python3 -m benchmark.score_run` |
| `tests/test_score_run.py` | 17 tests (the pool, the cap, resume, the ST-S6 groups, status filtering, source ids, the stops and refusals, no question text in the results): `python3 benchmark/tests/test_score_run.py` |
| `../tests/test_benchmark_scaffold.py` | 28 tests, no network: `python3 tests/test_benchmark_scaffold.py` |

```
python3 -m benchmark.run_pilot                      # dry run, fake client, no cost
python3 -m benchmark.run_pilot --repetitions 3      # three complete rounds (D33), dry run
python3 -m benchmark.run_pilot --cells gpt-6.2-sol:low,gemini-4-carbon:high,sonnet-5-5:low,oracle:graph   # any mix of vendors, dry run
python3 -m benchmark.run_pilot --cells gpt-6.2-sol:low,gemini-4-hydrogen:high --check-env              # which key names are set (names only; exit 2 if one is missing)
python3 -m benchmark.scoring check --weights <private weights.json> --types AP,TRAP    # what do the weights do for these question types?
python3 -m benchmark.smoke                                                                                # the smoke test, dry: all 13 cells, the judge, no key, no cost
python3 -m benchmark.smoke --live --confirm-spend --questions <private questions file> --question-id <id> \\
    --system-file <private persona file> --score                                                          # the smoke test for real (after the keys are set; --only anthropic,judge tests a part)
python3 -m benchmark.score_run --answers data/benchmark/runs/<run> --questions <private questions file> --weights <private weights json>   # score a whole run (dry; add --live --confirm-spend, --max-cost)
python3 -m benchmark.recipes list                                                                         # the 22 scoring recipes and which wait for source text
python3 -m benchmark.judge smoke --compare-effort                                                       # judge: does the effort change the reasoning tokens? (dry; --live --confirm-spend for real)
python3 -m benchmark.run_pilot --live --confirm-spend \
    --questions data/benchmark/questions.jsonl --system-file data/benchmark/persona.txt --max-answers 5
```
Live runs read the keys from the environment by name: `ANTHROPIC_API_KEY`; `BENCHMARK_OPENAI_API_KEY` (else `OPENAI_API_KEY`); `BENCHMARK_GEMINI_API_KEY` (else `GEMINI_API_KEY`, `GOOGLE_API_KEY`); `BENCHMARK_DEEPINFRA_API_KEY` (else `DEEPINFRA_API_KEY`) for the judge (use dedicated benchmark keys so the spend is separate). A live run stops before the first answer and lists the names that are missing; `--check-env` lists them without running and cap at 2 answers unless `--max-answers` says otherwise. Langfuse needs `pip install langfuse`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL`.

## Settings (D23, 19 Dec 2026)

DECIDED by Lior: vendor defaults; the same search cap (5) and the same `user_location` country on every vendor; an answer where the model did not search is kept, scored, and flagged in its notes; one repetition (**changed by D33 on 19 Dec: three repetitions, 5 questions**).
DECIDED later the same day: country `US` (OpenAI falls back to it when omitted; Google has no setting); this folder stays local and untracked.
PROPOSED: tool version `web_search_20260318`.
Left at the default on purpose: no domain lists, no `search_context_size` change, `tool_choice` auto, live web (no cached mode), no temperature/top_p/top_k (rejected on the two Claude models), thinking not configured, effort set explicitly, **no fallback model**.

## What each vendor lets you control (official pages read 17-19 Dec 2026)

| | Anthropic | OpenAI (GPT-6.2 Sol) | Google (Gemini 4) |
|---|---|---|---|
| Cap searches | `max_uses` per turn | `max_tool_calls` (shared with other tools) | none; project quota 1,500 requests/day |
| Domain lists | allowed or blocked, not both | up to 100 | none documented |
| Location | `user_location` | `user_location` (US if omitted) | none documented |
| Depth | none | `search_context_size` low/medium/high | none |
| Force a search | not stated | `tool_choice: required` | no ("the model determines") |
| Queries visible | yes (`server_tool_use`) | usually, not always | partly; extra queries are billed but may not appear |
| Sources visible | url, title, page age, cited text of at most 150 characters | full consulted list via `include: web_search_call.action.sources` | chunk URI + title (redirect links in the docs' example) |
| Page text | no | not confirmed | no |

## What the research says to do (applied here)

- Report the search service, access date and search budget; never pool live-web with fixed-corpus results (taxonomy paper, arXiv 2610.29189).
- One short window, round-robin order, raw responses kept so scoring can be re-run (DiscoBench, arXiv 2606.27669). `run_pilot` shuffles pairs with the run id as seed.
- Log every source and audit for leakage; URL filtering alone is not enough (arXiv 2508.13180). No vendor blocklist here: Google cannot filter and a list would send project names out.
- Judge whether a source supports the claim, not how many citations there are (Liu et al. 2023; Search Arena; arXiv 2605.28565). The vendors return little or no page text, so the scorer must fetch cited pages itself (not built).
- One run hides retrieval variance (NeurIPS 2026, "multi-run evaluation"). D33 (19 Dec) set the first run to three repetitions of 5 questions to lower that noise; repetitions do not add independent questions, so read the intervals with the 5 questions as the sample.

## To verify in the 5-answer pilot (not stated on the vendor pages)

1. Anthropic search together with adaptive thinking and an explicit effort on both models.
2. `web_search_20260318` (dynamic filtering through code execution is the default) versus `web_search_20250305` or `--direct-only`: searches per answer, cost, and which results are listed.
3. What happens when `max_uses` is hit; how `answer_text` (text after the last search result) compares with the full response.
4. Langfuse shows the custom `web_search` key of `cost_details`.
5. Later vendors: GPT-6.2 Sol's allowed effort values and default; Gemini's billed versus logged queries and how to resolve chunk URIs; whether retrieved context is billed as input tokens.

## Not built yet

a live run of any cell (the OpenAI and Google adapters are built and tested on fake servers only; their request shapes, the exact behaviour of `max_tool_calls`, the streamed events, the Google status values and a safety block are not yet seen live), a live run of the three MeatCODE Oracle cells (the adapter, the launcher and the server side, a token-gated path, are built; the server patch waits to be published and nothing has been run against the real server yet), a live test of the scoring recipes (`recipes.py` is built and tested against the fake judge; its prompts are DRAFT and `smoke.py --score` is the first time they meet the real judge), the frozen lists of question parts and gaps (the judge finds them inside each call for now), a live run of `score_run.py` (built and tested with the fake judge only), the pooled key points and the persona flags (the references of the keyless design), the one-score-per-question parameter ST-S6 in the index, the Langfuse wiring of judge calls, a live judge call (needs a DeepInfra key and Lior's yes; DeepInfra's legal data terms are not read and the rights check, open item 2, still applies), the page fetcher for citation checks, the frozen persona and question files (private drafts exist; not frozen), the Langfuse project (host, region, retention still open: keep `hashes` until decided), prompt management links. Langfuse's legacy REST endpoints were removed on Cloud on 16 Nov 2026: read data back with the v2 observations and v3 scores endpoints or `npx @langfuse/cli api`.

## Ownership

New folder with no assigned role in `ROLES.md`; it was started by the Advisory chat at Lior's request on 19 Dec 2026. The dev agent that takes WP3/WP8 should take it over.
