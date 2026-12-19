## 2026-12-17 UTC · Claude (Sonnet 5.5, advisory 2) · Benchmark pipeline plan added to the brief (section 6D, D20)

Decided by Lior: DeepSeek (open weights) is the single judge for every parameter, no human in the loop (extends D18); Test 2 weights follow Daniel's stated reasons and the question types. In the brief: which of the 39 parameters is computed by code (7), judge plus code (10) or judge only (22) and what each needs (Langfuse data, corpus text, answer key, persona prompt, run grouping); draft weights by 7 question types (PROPOSED, Daniel to confirm); judge rules and acceptance checks (thresholds PROPOSED); build list mapped to WP1–WP8. Nothing built; no queue entry. Open: DeepSeek version, mode and host; Daniel's confirmation of tags and weights; whether an app comparison (ChatGPT, Gemini app, NotebookLM, Perplexity) is run separately; the reason MCP was dropped. See the brief's section 6D.6.

## 2026-12-17 UTC · Claude (Sonnet 5.5, advisory) · Benchmark run design settled; brief updated (`platform_docs/BENCHMARK_DEV_BRIEF.md`, section 6C, D13–D22)

First benchmark run: 3 MeatCODE cells (Classic Oracle on the full and on the partial corpus, Graph Oracle; Sonnet 5.5 at high effort) + 10 model cells (5 models x 2 levels run WITHOUT the Oracles and without any curated data, on their own web search) = 13 cells x 10 questions x 1 repetition = 130 answers, one static persona prompt, one open-weight judge with two passes and no human, two tests (equal weights, Daniel's weights), about 45 USD. The aim is to show that MeatCODE beats existing models. Memory (M1) is parked. Nothing built; no queue entry. Open: the 10 questions, persona prompt facts, Daniel's weights and keys, judge model, vendor keys with search tools, the win rule and the claim wording, how parameters that need corpus text apply to the model cells. See the brief's section 13 items 13–23.

First benchmark run is 10 questions × 30 cells (5 models × 2 levels × 3 evidence sources; the Sonnet 5.5 high cells are the three Oracle engines) × 1 repetition = 300 answers, one static persona prompt, one open-weight judge with two passes and no human, two tests (equal weights, Daniel's weights), about 64 USD. Both Oracles move to `claude-sonnet-5-5` at high effort in benchmark mode only. Memory (M1) is parked. Nothing built; no queue entry. Open: the 10 questions, persona prompt facts, Daniel's weights and keys, judge model, vendor keys, frozen-evidence choice for the Oracle cells. See the brief's section 13 items 13–20.

## 2026-12-15 · Agent release approval path

Current rule (Lior): every agent's build/development instruction routes publication through Lior's approval using `Release Center/push-kg.command`. Agents prepare and verify locally, queue only requested files/patches plus required dependencies in `Release Center/kg-queue.txt`, and do not run git, publishers, deploy commands or direct pushes. The publisher displays the queue and waits for Lior's approval. Production promotion is separate and explicit. Durable instructions updated in `CLAUDE.md`, `README.md`, `START_HERE.md`, `ROLES.md`, the MeatCODE agent-team and state-curation skills, and the dispatcher, advisory and data-QA charters.

## 2026-12-12 UTC · Claude (Sonnet 5.5) · A/B context brief for the dev agent written: `platform_docs/AB_TEST_DEV_BRIEF.md` (no code)

Lior asked for the blind A/B design to be written down and a memory pointer saved. The brief covers: Lior's idea (both Oracles in one environment, tester blind to the engine, votes on the preferred answer), decisions so far (no MCP; Oracle tab and Graph Oracle tab merge into one module; dev scope never chosen), the current state (Graph Oracle on staging only; no tester code, turn-level variant/duration or feedback-to-turn link in the logs, VERIFY), the proposed design (one entry, paired about 30% and single about 70%, deterministic assignment, blinding rules, vote record fields, frozen shared corpus for the first round), the analysis plan (win rate with intervals, about 85 decisive votes for 65/35 and about 195 for 60/40, position and style checks, preference versus the benchmark scorecard on a sample, no peeking, no percentage labels), evidence from other products with sources, links to the benchmark brief, pitfalls, eight open items, the later fit-percentage idea, and work packages AB1-AB7. Saved a memory pointer outside the repo (`meatcode-benchmark-ab-project.md` plus a line in MEMORY.md) so a new session finds both briefs, the parameter workbook and the queued gate patch. No code written.

## 2026-12-12 UTC · Claude (Sonnet 5.5) · Benchmark parameter menu: `platform_docs/BENCHMARK_PARAMETERS_DRAFT.xlsx` (binary file, logged only)

Lior asked for an Excel document of the benchmark parameters in three sheets (Quantitative, Qualitative, Style), each with two tables (pass/fail and 1-100 scoring), with a column to mark which parameters to check and the way each is checked, because the exact parameters are not decided. 39 candidate parameters (13 per sheet; 31 suggested Core, 8 Optional), each with: what it checks, how we check it, checked by (code / LLM judge / human sample), inputs, applies to, pass rule or 1-100 rubric with 20/60/100 anchors, origin (brief T1-T9, rules B1-B13, decks A/B, or Claude suggestion), effort, suggestion, a Yes/No/Maybe dropdown and a notes column; a counter row per sheet. The nine tests of the brief map to QN-B1, QN-B2, QN-B3, QL-B1, QN-B5, QL-B2, QL-B3, QL-B5, QL-B6. Pointer added in section 7 of `BENCHMARK_DEV_BRIEF.md`. Built with openpyxl; checked for structure, dropdowns and counters, not rendered visually (no LibreOffice here). Next: Lior marks the sheet, then sections 7 and 9 of the brief are rewritten from the selection. No code written.

## 2026-12-12 UTC · Claude (Sonnet 5.5) · Benchmark brief: single persona/memory and rules from Yochai's decks (D11, D12, 6A.1, Appendix A)

Interview with Lior. Persona: one — the plant-based formulation scientist (chosen because ~12 of the 31 real questions come from three internal formulators, so memory is relevant to many questions). Memory: large and structured (persona, answer preferences, communication semantics, the user's own word ontology, big project context, earlier user questions only) with one deliberate boundary-test element (a fictitious commercial ingredient), drafted by Claude from the inventory and anonymised. Rules, decided by Lior and derived from the two Yochai decks: when the corpus does not cover a question say so + next steps, flagged background only for general science and never about named products/companies/patents/compounds; one-line 'We read this as...' naming any remembered context; paraphrase only; memory may shape tone, emphasis, ranking and query wording but never the corpus or the facts. `platform_docs/BENCHMARK_DEV_BRIEF.md`: D11, D12, new subsection 6A.1 (13 rules with deck sources and status), Appendix A (draft P1/M1), updated open items 9-10. The UX-answers Google Doc linked in the deck was not among the links sent and was not read. No code written.

## 2026-12-12 17:55 UTC · Claude (Opus 5.5) · Production research branch KEPT, renamed `agent-log-testing` (was `production-research-only`); deletion dropped

- Lior asked for it ("capture is off, delete it"), but the queued F1/F2 tester-code release (migration 0045 already on `research_prod`) writes production research logs there. Backup taken and restore-tested (`~/Documents/MeatCODE-research-prod-backup-2026-12-12/`); branch kept, protected. Decision (Lior, 12 Dec): keep it; only the name changed (still protected, same branch id `br-lingering-morning-alh02jz5`, same connection strings). Only if it is ever retired: publish an optional-research backup script to `main` and remove the GitHub secret first (the 4-day job runs from `main`).

## 2026-12-12 18:10 UTC · Claude (Opus 5.5) · Staging logs table family built inside `accounts_dev` (empty, linked per person); `research_logs` database superseded

- Staging accounts DB confirmed = `accounts_dev`. Schemas `user_research` + `kg_research` + link migration 0046 + views are in it; existing data copies at switch time via `07_copy_research_into_accounts.py`. Needs a server patch (`kg_dev_log`, uploads → `ACCOUNTS_DATABASE_URL`, fill `user_id`). `research-logs` branch renamed `production-research-only` and protected (18:35 UTC); superseded `research_logs` database dropped. See `platform_docs/RESEARCH_LOGS_DB.md`.

## 2026-12-12 UTC · Claude (Sonnet 5.5) · Benchmark brief updated: Langfuse manages prompts, audit and reasoning logs (D10)

Lior asked that the brief state that the Langfuse prompt-management tool is connected and manages the audit and the logs of the reasoning process for each answer in the benchmark matrix. `platform_docs/BENCHMARK_DEV_BRIEF.md`: decision D10 and a new section 6B (prompts as versioned managed prompts pinned to one label; one trace per answer with the run record as metadata; reasoning shown as ordered observations: retrieval steps, model calls, reasoning summary where produced, final answer; judge calls traced and T1-T9 attached as scores; sessions per run; rules: tracing must not change behaviour, every answer traced, completeness check, private export so the benchmark does not depend on Langfuse alone, data-handling and anonymisation). Marked VERIFY: the repo has no Langfuse code or env as of 12 Dec, the 8 Dec log says no Langfuse keys were on the Mac and the 9 Dec entry removed the earlier skills import, so the connection, host, keys and access must be confirmed by the dev agent. Also added to preflight, system-level checks, run record, open item 11 and work package WP6. No code written.

## 2026-12-12 UTC · Claude (Sonnet 5.5) · Benchmark brief updated: agent brief + memory/persona condition (D9)

Lior asked that the scheme state that the agent retrieval model is given a prompt with rules, context and boundaries, and that every engine is tested without memory/user persona (C0) and with memory + persona (C1). `platform_docs/BENCHMARK_DEV_BRIEF.md` (now 215 lines): new decision D9; section 3 lists where a model is called in each pipeline and which memory/persona mechanisms already exist (VERIFY); new section 6A (the shared agent brief: role, allowed evidence, citation, coverage, own-knowledge, reporting, scope/boundary, format and context-use rules; the C0/C1 context block; proposed fixtures; the run matrix of 12 answers per question; why traps run under C1); new tests T8 (context used appropriately) and T9 (boundaries hold under context); run record, stats (paired C1-vs-C0 effect), pitfalls (real statelessness, identical injection, context leaking into facts), open items 9-10 and a new work package WP6. No code written.

## 2026-12-12 UTC · Claude (Sonnet 5.5) · Benchmark context brief for the dev agent written (no code): `platform_docs/BENCHMARK_DEV_BRIEF.md`

Lior's instruction: the job is to reason and create context for the dev agent, not to develop. The brief records: the decisions of 12 Dec (no MCP/Neco; one-module merge later; corpus = the papers the KG Oracle used, added to the classic corpus and both Oracles tested only on them; questions = the inventory's answerable ones plus 8-10 traps; benchmark-only prompt; production model Sonnet 4.6 for both; full text where open-access else abstract), the two systems as they stand, measured corpus facts (graph 271 documents / 266 processed; 233 map to a DOI; 172 in `sources`, 61 not; 77 in the classic citable pool, 74 with open-access full text; classic pool 341 of 840), what the corpus decision implies (map the graph's real document set to DOIs, add the 61 missing papers to a benchmark copy, bypass the relevance filter, rights check of the 61, same files but different parsed text, freeze the corpus and pause audit/intake/PDF fetching), the 42-row question inventory (31 High, 9 Medium, 2 Low; 8 trap candidates; the KG-answerable selection was never marked), the 7-step scheme, the seven binary tests T1-T7 with system-level checks, the run record, proposed scoring/statistics/decision rules, pitfalls (always-six-sources defect and its queued patch, July prompt rule vs T4/T7, guided/funnel layers, LightRAG LLM cache, graph supplements, temperature, latency), access notes, a later blind-A/B note, nine open items for Lior and six candidate work packages (not decided). Marked PROPOSED where Lior has not approved, VERIFY where the current dev code was not read. Nothing else changed in this step. Still queued and unpublished from earlier in the day: `oracle-source-gate.patch` (regenerated on dev a6cb0f2, applies cleanly).

## 2026-12-12 16:40 UTC · Claude (Opus 5.5) · Dev list audit: stage 1 (F1 logging, F2 tester codes) built + queued; research_prod migrated (0045)

- Dev list (Google Doc) audited: no item was complete. F1+F2 now built (research-tester-codes.patch, queued after the two other Oracle patches), gate passed locally, migration 0045 live on research_prod.
- Decision (Lior, 12 Dec): the 20 Jul grounding rule stays — F7's prompt work and F12's "not covered" lines are out of scope.
- Next: F3 variant switch + F5 inline feedback (stage 2), then F4 benchmark runner (needs Yochai/Daniel's questions + rubric). F6 is with the Sonnet session (source gate queued).

## 2026-12-12 17:15 UTC · Claude (Opus 5.5) · `research_logs` database built on the dev branch (staging accounts + research logs, linked per person)

- Verified copy of `accounts_dev` + dev research schemas; link migration 0046; views `v_user_activity` / `v_user_summary`. **Nothing points at it yet.** Switching needs `ACCOUNTS_DATABASE_URL` (Lior, Render) **and** a code change so `kg_dev_log` / uploads write to it and fill `user_id`. Details: `platform_docs/RESEARCH_LOGS_DB.md`. Staging's accounts database = `accounts_dev` (confirmed).

## 2026-12-12 17:45 UTC · Claude (Opus 5.5) · `app_denver_notes` (migration 0044) now exists on dev `neondb`

- Applied at Lior's request; empty. Still to apply if staging uses a separate accounts database (`ACCOUNTS_DATABASE_URL`). Production untouched.

## 2026-12-12 UTC · Claude (Sonnet 5.5) · "Always exactly 6 sources" defect: cause found, reproduced, fixed and audited — BUILT + queued (oracle-source-gate.patch), not published

Lior's request after the benchmark review (decks of 22 and 29 Nov: "39 of 41 answers carried exactly 6 sources"). **Cause** (read in `server/meatcode_server.py` on dev 6ebe17c, reproduced with read-only SQL on the dev corpus, 341 citable sources): `_retrieve_sources()` tries the strict AND query (matches nothing for a natural question), then an OR fallback that matches any paper containing ONE question word; in a meat-flavour corpus "meat", "flavor", "aroma", "compound", "food" are in most papers, and the only guard was `rank > 0` with `LIMIT 6`. Probe: 8 of 9 questions got six sources (pizza-dough hydration: six papers on one generic word at identical rank 0.4; a made-up compound; plant-based market in Brazil; patents); only "capital of France" got none. Measured on the 48-question calibration set the old fallback returned six for 11 of 12 off-topic questions and for 25 of 32 on-topic ones. **Fix:** new `server/retrieval_gate.py` (GATED_SQL): in the fallback only, keep a paper if it holds at least 40% of the question's idf-weighted specific terms (8 most specific terms, hyphenated compounds skipped, absent terms weigh most); survivors keep the old ranking; 0..6 sources. `ORACLE_MIN_COVERAGE=0` switches it off; a gate error falls back to the old query. **Result** (calibration SQL, same formula): off-topic questions with sources 11 -> 6 of 12 (avg 5.5 -> 1.2), on-topic with sources 32 -> 31 of 32 (avg 5.1 -> 4.7). **Audit:** the server's own GATED_SQL, run on dev for six questions, equals the calibration counts exactly (made-up compound 1, Brazil 3, thiamine levels 1, pH+thiamine 2, fat+aroma 6, pizza 0). The audit also caught a flaw in my first draft (judging only the top 60 by the old rank lost papers that match the rare terms) and it was replaced. Files: server/retrieval_gate.py (new), server/meatcode_server.py (`_retrieve_sources`), tests/test_retrieval_gate.py (14 tests), analysis/oracle_eval/gate_audit.py (calibration + check tool), platform_docs/ORACLE_GROUNDED_RETRIEVAL.md. **Not solved (documented):** keyword matching cannot tell an invented compound from a spelling variant (N11 still keeps 1 source; "a juicier TVP burger" loses all) — next step is a short model relevance check; idf depends on corpus size, re-run the calibration after big ingestions. **Product decision needed:** the grounding prompt (20 Jul 2026) tells the model never to refuse and never to flag own-knowledge answers, so even with 0 sources an answer is generated; the benchmark's "refuses correctly (80%)" and "general knowledge flagged as background" checks cannot pass until that rule changes (at least for the benchmark). Pre-existing, unrelated: analysis/rag_eval/test_lightrag_demo.py::test_no_score_cutoff_in_all_three_retrieval_queries already fails on dev (it expects no relevance_llm in the classic SQL). Not pushed, not deployed.

## 2026-12-12 17:20 UTC · Claude (Opus 5.5) · Denver note box: Oracle button removed, loud "Note sent ✓" confirmation (not yet published)

- Product note box has no "Use as an Oracle question" button; success/error/saving show a highlighted banner and the Send button confirms "Note sent ✓". Bundle rebuilt, version `20261212-notefeedback`, 17 Denver tests pass. Waiting on Lior: `deploy-dev.command`.
- Per-user storage proven in a rolled-back transaction on dev Neon (own notes only, length limits, cascade on user delete). **Open:** `app_denver_notes` (migration 0044_app_denver_notes) is not applied to dev/accounts yet, so staging notes would fail to save until it is; migration number 0044 is used twice (also uploaded_files_format_columns).

## 2026-12-11 15:58 UTC · Claude (Opus 5.5) · Account migration package ready (`agent migration/meatcode-migration-2026-12-11.zip`)

- One zip carries the project to a new Claude account: Project instructions, refreshed memory seed, the 4 claude.ai Project docs, 10 skills, Docs exports, scheduled-task prompts, ontology, history and the working folder (no secrets, no data/). Steps: 00_START_HERE.md inside it.
- Live production counts (11 Dec, Neon): 840 sources, 319 pass the >=60 gate, 799 molecules, 3,225 experts, 23 source-molecule links, 120 topics.
- Open: SYSTEM_SNAPSHOT.md dates from 11 Oct (run `Release Center/refresh-handoff.command`); 41 iCloud cloud-only files were unreadable to agents until downloaded.

## 2026-12-10 15:30 UTC · Claude (Fable 5.2) · Oracle + Graph Oracle file uploads LIVE on staging (dev b835a16); Graph Oracle narrowing + cut-off recovery LIVE on staging (01f39ae)

- **File uploads (staging only):** a person can attach xlsx / pdf / docx / png / jpg in either Oracle. The whole file is stored in `user_research.uploaded_files` (migration 0043) with session, conversation, question and identity, and the Oracle reads it with the answer. Module `server/oracle_uploads.py`; switch: on where APP_ENV=dev, `ORACLE_UPLOADS` overrides. Table exists in the staging database (branch dev / neondb) and, empty, in production's research database (research-logs / research_prod). **Decision (Lior, 2026-12-10):** keep everyone's files, not only consented research sessions; production stays off.
- **Verified:** tests + a full run of this code against the staging database and the real model (all five formats, both Oracles). **Not verified:** a click-through on the staging site itself (needs the site password).
- **Open:** production switch-on, a retention rule for stored files, linking classic uploads to the research session id.
- **Graph Oracle:** broad requests are narrowed per subject, answers have a word limit, a cut-off reply is repaired or asked again (kg-oracle-narrow-and-recover.patch).

## 2026-12-10 11:27 UTC · Claude (Opus 5.5) · New UI shows from the first paint (queued: ui-first-paint.patch)

- The previous UI no longer shows while a page loads: the server sends the platform and module pages with the switch state (and the new look's fonts) already in them. Waiting on Lior: push-kg.command. Open: d3/topojson/xlsx block the first paint on a first visit (speed, not looks).

## 2026-12-08 22:40 UTC · Claude (Opus 5.5) · Render disks become scratch: everything mirrored to Neon (queued)

- Intake and audit disks mirror every file to Neon `knowledge_graph.service_file` (table live in Neon) and rebuild an empty disk from it; intake's unfinished PDFs come back from `pdf_source`. LightRAG starts from Postgres only. The S3 sources job dumps the mirror table. Details: `platform_docs/NIGHTLY_S3_BACKUPS.md` § "Render disks hold nothing of their own".
- Waiting on Lior: publish (push-kg.command), set `KG_FILES_DATABASE_URL` on meatcode-kg-audit. Then verify, then decide on removing the three disks.

## 2026-12-08 22:40 UTC · Claude (Opus 5.5) · Backups: PDFs and parsed papers get their own nightly S3 job (queued); hourly graph-to-Neon sync disabled

- **Schedule (22:55, Lior):** both S3 backup jobs run every 4th day (9, 13, 17 Dec…, same days for both), not nightly; queued with the rest.
- **Disabled** GitHub workflow "Knowledge graph to Neon" (obsolete since LightRAG serves from Postgres; nothing read its mirror tables).
- **Gap found:** the original PDFs (`neondb`.knowledge_graph.pdf_source on kg-lightrag) and the intake worker's output on its Render disk (GROBID TEI/body text, claim files, ledger, upload records) were in no backup. Chunks, vectors and the graph were already covered (database `lightrag` → `knowledge_graph.dump`).
- **New (in kg-queue, awaiting push-kg.command):** `.github/workflows/nightly-sources-s3-backup.yml` + `pipeline/nightly_sources_backup.py`, and intake endpoint `GET /api/parsed-export`. PDFs stored once each under `meatcode/pdfs/` (kept), parsed papers nightly under `nightly/YYYY-MM-DD/`. No new secrets. See `platform_docs/NIGHTLY_S3_BACKUPS.md`.
- **Next:** publish (sandbox + backup lines, y for main), then a manual first run to verify. Open: the audit service's proposals are not backed up; the restore drill doesn't check the new files.

## 2026-12-01 14:05 UTC · Claude (Opus 5.5) · Intake stores every original PDF in Neon (kg-lightrag) before parsing — code LIVE on lightrag-sandbox (5854a55); Render env var pending

Lior's request. Neon branch `kg-lightrag` (br-crimson-fog-alm2s63w): new schema `kg_intake`, table `pdf_source` (sha256 PK, file_name, uploader, rights, size_bytes, pdf bytea, received_at, stored_at; size/hash checks) and login role `kg_intake_writer` (INSERT + SELECT of sha256/size/stored_at only; cannot read PDF bytes, update or delete — verified with a rolled-back insert). Applied by `infra/kg-intake/setup_pdf_store.py` (SQL in `neon_pdf_source.sql`); the writer's connection string is in git-ignored `infra/lightrag-cloud/.env.pdfstore` (0600, never printed; check_private.sh now scans it). Code: `infra/kg-intake/pdf_store.py` — the upload handler stores the PDF in Neon BEFORE moving it into the inbox (so before the worker can parse it); a Neon failure never refuses an upload; a background sync (start + every 5 min, sooner after a failure) stores anything missing, which also backfills the 63 PDFs already received; `/api/status` reports `pdf_store` and the page summary shows "originals in Neon N of M". Dockerfile installs psycopg2-binary; render.yaml declares KG_PDF_DATABASE_URL (sync:false). Tests: test_pdf_store.py 5/5; test_intake_server.py 12/13 (only the existing BrokenPipe error).
Push history: Lior's push-sandbox.command run at 14:44 CET (06dab40) carried this work but mirrored a local intake_server.py/upload.html older than another session's c1e01e1 (review list, /api/papers/<sha>/pdf|text), dropping it; 5854a55 restores c1e01e1 with the Neon copy on top (pushed from a temp worktree, privacy check OK, no paper in flight). Lesson: push-sandbox.command rsyncs the whole local folder — the local copy must hold the branch tip first.
NOT yet active: Render has no KG_PDF_DATABASE_URL, so storage is off (configured=false). Lior: run data/tmp-push/copy-pdfstore-url.command, add the variable on meatcode-kg-intake, save and deploy; then the sync fills the table. Storage: branch limit 5 GB (180 MB used before this); 528 more papers will need watching.

## 2026-11-30 · Claude (Sonnet 5.5) · KG intake page: name mandatory, Rights section removed, "last activity" in hours (built + tested, push pending)

Lior's request on the meatcode-kg-intake page. `infra/kg-intake/upload.html`: "Last activity" now reads "N min ago" under an hour and "N.N hours ago" after (was "2293 min ago"); Your name is required (marked, focused and refused client-side before any file is sent); Rights dropdown removed. `intake_server.py`: PUT /api/upload now returns 400 "Enter your name before uploading." when the uploader name is empty (no fallback to the login name; refusal audited as `no_name`); the Rights header is optional — absent is stored as empty, a script that sends one must still use a known value. Tests: `test_name_is_mandatory`, `test_rights_choice_is_optional` added; 11 of 12 pass; `test_not_pdf_and_too_big` errors with a client-side BrokenPipe when the server rejects a 1 MB body early — the same error occurs on the unmodified deployed copy (branch lightrag-sandbox), so it is not from this change. Trade-off recorded: uploads no longer carry an open-access / rights-cleared declaration; only the page's note ("Only open-access or rights-cleared papers") remains. Not deployed: needs `data/tmp-push/push-sandbox.command` (a push restarts the intake service; the worker resumes from its ledger).

## 2026-11-22 02:40 UTC · Claude (Fable 5.2) · Cloud KG stack live; one-off scripts removed

Four Render services live (LightRAG with page login, bge-m3, GROBID, intake); Graph Oracle code + UI fix on dev (bb23a56), staging reads the hosted graph via env vars. Current reference: `infra/lightrag-cloud/README.md`. Open: first governed upload, verify_replica against live, Graph Oracle check on staging, embeddings decision, production (needs approval).

## 2026-11-22 00:30 UTC · Claude (Fable 5.2) · Cloud KG stack live on Render (4 services); first governed upload pending

Live: meatcode-lightrag (seeded), meatcode-lightrag-ollama, meatcode-grobid (private), meatcode-kg-intake (keyed upload page, rights gate, guarded worker). Auth checked on both public services. Pending: first open-access test upload end to end, verify_replica log, Graph Oracle code to dev + staging env vars + flag.

## 2026-11-22 00:10 UTC · Claude (Opus 5.5) · Cloud GROBID + intake built, awaiting push

LightRAG sandbox live on Render (seed loaded). Cloud intake (private GROBID 4 GB + keyed upload service with rights gate and the existing guarded worker) built and unit-tested; deploy = Lior's push (Blueprint auto-creates 2 paid services, ≈ $92/mo) + secrets via copy-intake-secrets.command. Graph Oracle hosted-source code still only local (not on dev).

## 2026-11-21 22:55 UTC · Claude (Opus 5.5) · LightRAG sandbox deployed but crashlooping on seed 403 (fix ready, push pending); Graph Oracle hosted-source support built

Render services exist (meatcode-lightrag + private ollama, Standard). First deploy failed on the seed download (403); entrypoint hardened; Lior double-clicks `data/lightrag-cloud/push-lightrag-sandbox.command`. Graph Oracle reads the hosted graph when KG_ORACLE_REMOTE_URL/KEY are set (21 tests pass; not live-verified). Open decision: embeddings (Claude has none; Voyage = re-ingest).

## 2026-11-21 21:58 UTC · Claude (Opus 5.5) · LightRAG cloud sandbox — Neon KG branch live, Render pending

Neon branch `kg-lightrag` (`br-crimson-fog-alm2s63w`, child of dev) created with pgvector + NOLOGIN least-privilege role/schema `lightrag_kg`; private bucket `lightrag-seed` on it (seed upload pending). Push+upload script `data/lightrag-cloud/publish-lightrag-sandbox.command` awaits Lior. Render services not created. Repo is PUBLIC on GitHub. Detail: AGENT_UPDATE_LOG top entry, `infra/lightrag-cloud/HANDOFF.md`.

## 2026-11-21 23:40 UTC · Claude (Sonnet 5.5) · Knowledge Graph Oracle is now a module with the full platform banner + GFI logo

Lior's request (the Graph Oracle page had a bare header, no GFI logo and no module buttons). (1) `app/meatcode_mockup.html`: new `#graphoracle` scene (same topbar as Science/Ecosystem — GFI co-brand logo, module chips, Dev Area, backup, Dashboard — iframing `/app/modules/graph-oracle.html?embed=1`), nav-category mapping so its chip lights up, and the scene added to the full-width canvas rule. (2) `app/assets/graph-oracle-nav.js`: now inserts a proper "Graph Oracle" chip (icon, after Ecosystem) that opens `#graphoracle`; still appears only when `/api/graph-oracle/status` is ready. (3) `app/modules/graph-oracle.html/.css`: standalone page now carries the same banner (GFI logo, MeatCODE mark, Oracle · Science · Ecosystem · Graph Oracle chips, Dev Area, Dashboard); `?embed=1` hides it inside the platform (loads `mc-bridge.js`). (4) `Release Center/features.json` `graph_oracle` entry lists the new files. Checked with headless Chrome against the local server (standalone page and `#graphoracle` scene, chip active). Not tested: phone widths beyond the CSS rules, or Render. No Neon/data/flag-behaviour changes.

## 2026-11-21 21:34 UTC · Claude (Sonnet 5.5) · LightRAG cloud sandbox — built locally, NOT provisioned

In flight: hosting the local LightRAG graph (separate from the Neon-backed production Oracle) as an authenticated two-service Render sandbox (`standard` plans: LightRAG + private bge-m3 Ollama, disk-backed), with a later Neon-backed re-ingested workspace (new branch `kg-lightrag`, Phase 4). Baseline frozen at `data/backups/lightrag-baseline-20261121/` (7,579 nodes / 10,284 edges); `kgctl` and `verify_replica.py` verified against a real LightRAG 1.5.7 replica; hosted GROBID worker wiring has tests. Blocked on: Render + Neon API keys (`infra/lightrag-cloud/.env.cloud`), Lior pushing the infra paths to GitHub, the rights decision for the publisher-derived seed archive, and the Neon project ID/dev branch name. Decision: Neon cannot host LightRAG (stores state only); Render container first, Neon by re-ingestion, never in-place conversion. Detail: `infra/lightrag-cloud/README.md`, `HANDOFF.md`, `reports/LightRAG cloud deployment.md`.

## 2026-11-21 23:10 UTC · Claude (Sonnet 5.5) · Knowledge Graph Oracle restored to the Release Center registry

Lior's request (the module was not visible in the Release Center). The implementation already existed (`app/modules/graph-oracle.{html,js,css}`, `server/graph_oracle.py`, `/api/graph-oracle/*`) but had no `Release Center/features.json` entry. Added `graph_oracle` (kind screen, status preview, dev false, prod false) with all four files in `where.file`; verified through the running local `/api/flags/all`. Note recorded on the card: the switches do not gate this module — it is available only where `KG_ORACLE_GRAPH_PATH` points to a local LightRAG export (local demo; staging/production not ready). Registry entries only; no code, Neon, Render or flag-behaviour changes. The older `knowledge_graph` (KG explorer), `dev_area`, `new_logo` and `backup_center` entries were already absent before this change and were left as they are.

## 2026-11-21 21:08 UTC · Codex · Expert–organization links backfilled in production and development Neon

Added and ran the guarded, idempotent `scripts/imports/link_experts_to_organizations.py` against both scientific Neon environments. Production now links 2,896/3,225 experts to 703 organizations; development links 2,804/3,129 to 663. The run inserted 591 production and 551 development organization records without overwriting existing metadata or populated expert fields. It held 329 production / 325 development experts whose affiliation data is missing, noisy, long, multi-organization or not safely classifiable; CSV review queues are under ignored `data/verification/expert-org-backfill-20261121/`. Verification found zero dangling links and repeat previews plan zero changes. New organization metadata is explicitly marked as requiring verification. No schema, application, Render or deployment change; the script still needs Lior publication.

## 2026-11-21 21:20 UTC · Claude (Sonnet 5.5) · Individual accounts + Connect Claude built, flag `user_accounts` OFF
Landing (`/welcome`), account page (`/account`) and per-person Claude billing (Claude Platform OAuth "Linked billing", Beta) are in the repo but **dark**: migration `0031` applied to dev Neon only (21 Nov; prod not applied), no Render/Claude config yet, flag off in dev and prod. When on: team (shared password) still uses our key; a signed-in individual is billed to their own linked Claude org or gets `402 connect_claude` — never our key. Tested against fakes (53 new tests incl. an end-to-end local-server run); **nothing verified against real Anthropic/Render**. Blockers/decisions are in `platform_docs/CLAUDE_LINKED_BILLING_SETUP.md`: Render Pro workspace (managed OIDC), the OAuth app's client-assertion audience vs Render's token, `ANTHROPIC_API_KEY` alongside federation, custom domain for publishing the app, sign-up policy (default invitation-only), privacy wording (linked requests run under our org's retention terms).

## 2026-11-21 21:20 UTC · Claude (Sonnet 5.5) · Individual accounts + Connect Claude built; `/connect` screen added; flag `user_accounts` ON in dev, OFF in prod
Landing (`/welcome`), account page (`/account`) and per-person Claude billing (Claude Platform OAuth "Linked billing", Beta) are in the repo but **dark**: migration `0031` applied to dev Neon only (21 Nov; prod not applied), no Render/Claude config yet, flag off in dev and prod. When on: team (shared password) still uses our key; a signed-in individual is billed to their own linked Claude org or gets `402 connect_claude` — never our key. Tested against fakes (53 new tests incl. an end-to-end local-server run); **nothing verified against real Anthropic/Render**. Blockers/decisions are in `platform_docs/CLAUDE_LINKED_BILLING_SETUP.md`: Render Pro workspace (managed OIDC), the OAuth app's client-assertion audience vs Render's token, `ANTHROPIC_API_KEY` alongside federation, custom domain for publishing the app, sign-up policy (default invitation-only), privacy wording (linked requests run under our org's retention terms).

## 2026-11-19 10:58 UTC · Yochai (PM) with Claude · Ecosystem cross-links on staging behind flag `ecosystem_crosslinks` (dev ON / prod OFF)

**In flight:** waiting on Yochai's staging check and a demo to Daniel. Production stays off until Yochai flips
`ecosystem_crosslinks.prod`, so Lior's routine promotions publish the code without showing it.

## 2026-11-19 10:47 UTC · Yochai (PM) with Claude · Ecosystem cross-links built, on branch yochai/entity-links (not deployed)

**In flight:** people ↔ Radar links in `app/modules/ecosystem.html` (Hila's ask, 16 Nov).
- Article authors link to profiles.
- Event and course sheets show their speakers and instructors from the new Agent Inbox column "Speakers / instructors", plus people from the organiser's or provider's institution.
- Profiles show "Speaking and teaching".

`server/ecosystem_inbox.py` publishes that column as optional. Tests pass, and the page was browser-checked against a local stand-in server. Waiting on merge to `dev` → staging → promote.

**Decision (19 Nov, Yochai):** links are computed in the page from public fields only. "Database people involved" (Master contacts) is never published. There is no links table until reviewers need to confirm or override matches.

**Data gap:** no speakers are filled yet; the agent's first fill run is 25 Nov. Today no approved event or course is hosted by an institution that has People. Details in AGENT_UPDATE_LOG.

## 2026-11-18 09:10 UTC · Codex · Compact Oracle sources and visible next steps live

Implemented Lior’s accepted specification in source38c1cda4f7eb916ea72c829e343c3157f4511792 on codex/oracle-compact-sources. Two source cards initially (existing retrieval order), remaining cards controlled by the same Expand answer / Show less disclosure; each complete card is a native publisher link or one metadata fallback button, without underlining or separate Details/PDF button. Existing consensus colors/counts retained. Normal and guided instructions now require Next step in the visible brief before the detail marker; removed the contradictory guided last-paragraph/Follow-ups instruction. Older explicit Next step paragraphs move into the brief without changing stored text or inventing a recommendation; actions crossing the legacy word cap stay whole. JS tests, six offline Python tests, compilation,19 inline-script parses and real local browser checks passed:2→6→2 sources, independent turns, prose-free detail, replay, full-card padding hit targets and no underlines/PDF controls. Screenshot data/verification/oracle-compact-sources-20261118/collapsed-local-fixture.jpg uses sample data. Dev dep-dbumlfgu01pc73f6ae10 and prod dep-dbumm2ivcj2c738v7k4g terminal live, exact source/health200 confirmed, release-window error-level logs empty. Scoped canonical merge preserved unrelated local graph/chat-state work. No schema, retrieval, Denver, capture, flags, credentials or MCP changes; live model/PDF checks remain skipped. Details platform_docs/ORACLE_COMPACT_SOURCES.md.

## 2026-11-18 · Codex · Graph Oracle feedback now synchronizes to native LightRAG

Resumed the graph demo at Lior’s request. Added server/graph_feedback_sync.py and eight sync regressions, integrated its durable background outbox with graph_oracle, and exposed native sync status in the module UI. Each contribution is an unverified, uniquely identified MEATCODE_FEEDBACK node with low-weight annotation connections to its actual entity IDs. Writes use the running LightRAG 1.5.7 graph API, which persists graph and vector updates. The writer verifies the graph directory and pipeline idle state, retries offline/busy/partial failures, and materializes private Markdown provenance pages for Wiki use. Original scientific nodes stay out of its edit targets. Feedback nodes/edges are excluded from scientific process-stage selection and internal sync metadata is excluded from model context. Configured loopback writer in .env.dev and launcher.

Sixteen graph tests plus six existing presentation tests pass. Separate temporary LightRAG instance verified actual graph/vector writes and retry idempotency with synthetic records, then stopped. No synthetic records added to the scientific graph. Browser regression passed. Real local preview restarted on port18806 and reports native index sync enabled. No code publication, deployment or Neon changes. A distinct LLM Wiki application was not present in the supplied local folder; compatible Markdown feedback pages are stored under the graph's private state directory.

## 2026-11-17 20:32 UTC · Codex · Oracle evidence access, complete consensus and Denver placement live

Released cc9abdaf82bec147b424697648b347cafb6ef541 on isolated codex/oracle-evidence-access. Native publisher/DOI links on full source titles and known citations; modal Details/PDF with explicit open-PDF check, safe URLs, cached metadata fallback and higher stacking. Fixed agree/support mismatch; counts derive from per-source rows for all displayed sources, with Supports/ Opposes/Neutral colors and explicit Not assessed for missing/invalid results. Saved bibliography/assessment metadata retains links/colors on new-history replay. Removed Try next, related-molecule requests and answer cross-links; kept Expand answer and source controls. Denver note/rating/idle panels below character, reserved desktop space and compact-screen flow. Six Python tests, JS checks, two existing SSE regressions,19 inline scripts, bundle consistency and local browser checks passed, including PDF fixture download and zero automatic PDF lookups. Neon read confirmed source315 DOI10.1016/j.foodres.2025.118315; exact publisher link in platform_docs/ORACLE_EVIDENCE_ACCESS.md. Lior skipped live Unpaywall test after review rejection; no live PDF or Claude quality claim. Dev dep-dbubhprbc2fs73a425u0 and prod dep-dbubibou01pc73enpeh0 terminal live, exact version and health200 on both; release-window error-level logs empty. Canonical scoped merge preserves unrelated local code. No schema, capture, flags, retrieval or hosted MCP changes.

## 2026-11-17 · Codex · Separate graph Oracle local demo built and real reasoning verified

Added authenticated /api/graph-oracle/status, ask and feedback routes, separate app/modules/graph-oracle page, connected-graph product navigation and Dev Area experiment cards. The module reads the explicitly authorized local /Users/lior/LightRAG GraphML export (5,101 entities / 6,240 edges), with no Neon retrieval. Ingredient answers produce five stages with up to three validated entity IDs per stage, evidence-linked expansions, previous-map snapshots and contextual new-chat forks. Versioned feedback nodes/annotation edges in a private graph overlay inform subsequent retrieval and map regeneration; original LightRAG/Wiki index ingestion remains an integration gap. Browser data is tab-session scoped, server maps use session capabilities and durable external JSON state. This is a demo, not production research-log attribution.

Eight graph backend tests, six existing answer-presentation tests and synthetic browser flows passed. Actual graph loading/search passed. Initial model call returned 401. Lior explicitly approved selected extracted graph evidence to Anthropic and supplied a replacement key, then authorized updating both local MeatCODE .env.dev and LightRAG .env. Updated the primary model credential in each (0600), restarted the local demo, and verified a real Sonnet answer with an 11-entity / 10-connection map. Scientific answer quality still needs expert scoring. No publish/deploy. Local launcher Release Center/demo-graph-oracle.command and implementation limits in platform_docs/GRAPH_ORACLE_DEMO.md.

## 2026-11-17 15:35 UTC · Codex · Oracle short answers and expansion live

Implemented Lior’s explicit request in website source7081ab48021eb3dbd053824bcc535f4c897d36e0. Shared style asks for a practical 2–4-sentence opening (≤100 words), essential qualifications visible, optional supporting detail behind Expand answer / Show less. Standard and guided SSE paths strip the internal separator and emit an additive boundary; guided parameter recap follows the short answer. Native disclosure preserves keyboard focus/open state during streaming; plain answer and optional boundary survive local history replay (12k per-turn cap). No extra model call on expansion. Four Python tests, JS cases, two existing SSE regressions, 19 inline-script parsing, and local browser checks passed, including citations, short/legacy responses, slow streams and 5,443-character replay. Lior explicitly skipped the live Claude style test; no measured answer-quality improvement claimed. Dev dep-dbu76hajnfac73e69c5g and prod dep-dbu77q5bedkc73f6b4ig are terminal live; public version confirmed exact source and health200 on both (configuration checks only). Scoped source also merged into canonical, preserving unrelated local turn-state/sync edits. Retrieval, model selection, schema, flags, production research data and separately hosted MCP unchanged. Details platform_docs/ORACLE_SHORT_ANSWER.md; labeled fixture images under data/verification/oracle-short-answer-20261117/.

## 2026-11-17 14:45 UTC · Codex · Development-priority PDF retained as reference only

Lior shared the 11-page “MeatCODE dev list for Lior: features, priorities, DoD” for memory/evidence, with specific tasks to follow. Preserved exact PDF, page-delimited extraction, SHA-256 manifest and a page-indexed reference under platform_docs/intake/2026-11-17_dev_priorities/. Main direction: measurement and expert blind baseline before a frozen tester-fix build; later use-case choice. Captured evidence as source-reported, not live-audited facts. Flagged overview/body ID drift, undefined F17, graph 20-paper claim vs dated three-paper MCP snapshot, and reconciliation with production-only logging, existing identity and prior relevance-threshold direction. No implementation, priorities approval, tasks, schema/data changes, deployment, publication or messages. Await specific user tasks. Source hash f9019bc3e1986156abfbf8db69c68231195dd5774e798bbd44a9e23c4909c9b0.

## 2026-11-16 21:47 UTC · Codex · Hosted invited MCP verified; collaborator emails sent

User completed emailed-code sign-in and explicitly approved the ChatGPT conversation/memory disclosure after automatic review paused the Connect action. Observed MeatCODE research plugin plugin_asdk_app_6afb78301cd881919eeef93bbb884dc7 with owner OAuth account connected to the exact Render MCP URL. Fresh ChatGPT smoke passed search (880/144), fetch (missing summary 880 disclosed), graph (3 seeds/2 neighbors, source275, extracted_demo/indirect relevance stated). Sent authorized setup invitations through Gmail to Yochai contractor+Gmail and Daniel GFI; both confirmed SENT. No collaborator acceptance claimed. Runtime remains eb8e50f on separate Starter/Frankfurt service; scientific readers restricted, website deployments/research logs unchanged. Twelve focused tests passed. Updated MCP_HOSTED_ACCESS.md and private invitation audit. Next: collaborator acceptance and controlled same-model answer-quality evaluation.

## 2026-11-16 21:40 UTC · Codex · Hosted invited MCP deployed; authentication handoff pending

Created Render meatcode-mcp on Starter in Frankfurt from isolated codex/private-mcp-pilot branch eb8e50f; deploy dep-dbtfk049v7es73agd9gg verified live and HTTPS health exact revision. Enabled managed Neon Auth on production neondb; configured hosted login/consent/resource, trusted origin, email verification and localhost off. Added separate column-scoped scientific roles on prod/dev, with read-only defaults and independent secrets; live retrieval passed and forbidden raw abstracts/writes denied. Auth checks reject wrong issuer/audience/expiry/signature/scope and uninvited/unverified identity. Eleven tests passed. User approved Yochai gmail and Daniel GFI address, then added Yochai contractor GFI address; all three configured plus owner. Browser owner OTP request succeeded; user must complete code entry. Authenticated hosted ChatGPT smoke and collaborator invitation emails pending. Source copied to canonical folder; website main/dev and research-log cache unchanged. Details platform_docs/MCP_HOSTED_ACCESS.md.

## 2026-11-16 12:17 UTC · Codex · Private MeatCODE MCP connected in ChatGPT

User entered the one-day runtime key through the hidden launcher prompt. Verified loopback health/ready HTTP 200, created and connected the private personal-workspace plugin, and completed a ChatGPT literature/source-summary/demo-graph smoke test. Response returned paper IDs 880/867/137 with DOI links, disclosed missing summary 880 and labeled extracted_demo graph relationships with source/chunk references and limited relevance. UI work duration 29 seconds is not a benchmark. Details: platform_docs/MCP_PRIVATE_PILOT.md. Existing Render website unchanged; keep local tunnel Terminal open.

## 2026-11-03 · Bei Wang paper curation

Imported Bei Wang/WUR paper list from paper for MeatCODE.docx: 26 citations / 24 unique DOI works, 22 new and 2 existing on both Neon branches. Collection bei-wang-wur-2026-11-03 and owner-priority-important tags, pending-validation provenance, metadata-based source_topics. Eight additive focus nodes added to local canonical JSON and both DB taxonomies. Delivered collapsible 120-node taxonomy tree, keyword JSON, review queue and ZIP with two verified PDFs and an explicit 22-item access-problems report. Existing relevance scores/decisions preserved. Canonical JSON and sync script changes remain local; no platform deployment performed.

## 2026-11-01 · Denver visibility

Oracle includes Denver’s pixel portrait directly in its initial HTML. A native note editor remains usable when the animation asset fails. The ordered kit is compiled with pipeline/build_denver_companion.py. A wider desktop peek and the first-frame handoff passed screenshot-pixel checks in WebKit during a guided turn and Chromium on mobile. A simulated missing bundle retained visible Denver and saved a session-linked note. Release 1750a38 verified healthy on staging and production.

## 2026-11-01 · Denver answer ratings

Denver now asks “How good is this answer?” on each even-numbered, nonempty completed answer in the named research session. Migration 0030 stores the ordinal on the Oracle turn in research_prod. Ratings use the feedback log with exact session, turn, conversation, timestamp and answer number. Retried writes are idempotent. Skip stores no rating. Browser and isolated PostgreSQL tests covered second/fourth cadence, new sessions, invalid owners, failed and clarification turns, retries and withdrawal. Production and staging verified at 4f697f2 with health 200.

## 2026-11-01 · Reviewed Ecosystem sheet

The private MeatCODE DB Agent Inbox supplies 14 experts to People and 6 events, 5 courses, 27 news/articles and 7 ecosystem items to Radar. The 2026-11-01 Google edition matched the Excel export on all 59 reviewed IDs (50 Approved plus 9 Merged). Migration 0029 creates a private snapshot on the dev and production neondb branches. Render serves it through its password- and flag-gated inbox API. Both branches verified the same digest. Daily 08:00 Codex Google Drive sync is active (sync-reviewed-meatcode-ecosystem-sheet). Private source data is not copied into Git. Published revision 9bca1bd was verified live with Ecosystem enabled.

## 2026-11-01 · Denver attention and introduction

Denver’s welcome types “I’m Denver, your meaty companion. What’s your name?” Both the card and the Oracle edge companion track the pointer. On the visible Oracle page, 20 seconds away from Denver closes his eyes and 90 seconds offers a dismissible shortcut to his note. An open note or welcome suspends the edge idle behavior. Isolated Chromium fixtures checked rendered eye movement, timer boundaries, draft retention, dismissal, name binding and mobile. Revision 79d4a41 verified healthy on staging and production.

## 2026-11-01 · Denver welcome

Denver now greets each new Oracle demo session from the top edge of its name card. The supplied sprite kit's portrait peek faces the name input. The greeting types progressively and appears immediately for reduced motion. Named tabs skip the introduction on reload. Staging and production both served 4b51bcd with healthy responses. Browser fixtures verified typing, accessible description, mobile fit, failed saves, session isolation and the note handoff.

## 2026-10-31 · Denver research storage

Denver uses four active research tables: sessions, events, oracle_turns and feedback. Migration 0028 on the dedicated production research database keeps a withdrawn session anonymous and rejects late writes. Neither withdrawals nor clarity_exports is required for intake or clean installs. Existing archives were not dropped. The name is the tester’s self-reported label for this particular tab session.

Isolated PostgreSQL tests covered a clean four-table install, repeated migration, preservation of older withdrawal markers across a rolling upgrade, named-note/event linkage, repeat delivery, late requests and the 90-day deletion-marker boundary. No synthetic production records were submitted. Release 4cdb2ae is live on staging and production; both public version/health checks passed.

## 2026-10-31 · Codex · Persistent Denver edge companion and research notes

Implemented actual Denver viewport companion on Oracle, not just the welcome image. It remains
visible for previously named sessions; uses supplied pixel rig/motions, a transparent host and
pointer pass-through, with hover/tap/keyboard note opening and reduced-motion support.
`/api/research/note` stores unrated first-party feedback linked to the immutable named session,
server submission time, opening/submission elapsed times and server-validated available
conversation/turn/event anchors. Missing context is explicit; foreign-session anchors rejected.
Failed saves retain drafts and retry IDs; success only after server ACK. Notes show in the private
dashboard with name/session and exact available anchors. Separate Oracle action prepares a draft
without overwriting another draft or automatically sending it. Real request lifecycle drives states.

Migrations0026 (feedback source/context and nullable rating constrained to notes) and0027
(production-only checks) applied. During this task withdrawals/clarity_exports were missing AGAIN
after the earlier verified repair; restored idempotently using0025, then verified six production
checks. User was asked whether concurrent cleanup is running; no answer required for UI progress.
No synthetic production research rows were written. Superseded by migration 0028: neither archive is required by current intake.

Validation:86 backend tests with7 live-only skips; full existing Oracle capture browser suite;
focused local and scoped-release Denver tests (visible existing session, mobile, keyboard,
reduced motion, draft handoff, note failures/retry/context); dashboard note display/escaping.
Live sourceca9a5dc52d5a0c8d8a9b55bb1ef6d0b94d946d1e on both dev and main.
Staging dep-dbj01le417fc73acm9ng and production dep-dbj02mrbc2fs73ctrasg live; production
/api/version exact revision and /api/health200 verified. Seven actual dashboard queries passed
through the production reader in a read-only transaction. Authenticated production note submission
was not seeded; browser submission flows used intercepted fixtures.
Unrelated local browser/history changes remain unpublished. See DENVER_CHARACTER_KIT.md.

## 2026-10-31 · Codex · Denver kit received and naming corrected

Received /Users/lior/Downloads/denver-character-kit.zip; preserved all 13 files in
UI-UX Designer/character-kit/2026-10-31-denver/denver-kit/. Reviewed the full guide,
manifest, HTML guide/example, JS rig/motions/component and visual references.
Denver is the canonical name; “01 / Soft” was an earlier variation label, not his name.
Kit supplies a 96×96 original rig, 16 motions, 128 sampled poses, transparent front/edge
art, GIF, personality/voice and a reusable component. It has no storage/network integration.

Welcome now uses supplied Denver front art, visible “Hi… I’m Denver.” and only the required
name input. Session binding/ACK behavior retained; isolated browser fixture passed including
retry, reload, duplicate tabs, same names, chat linkage and mobile. Scoped source17663cc8;
production verified live:17663cc8d24f40eee9c7e42788cbd5e6fc327984,
Render dep-dbivo4bncjis73d20170; /api/version and /api/health 200. No research schema/capture-policy changes in this correction.

See platform_docs/DENVER_CHARACTER_KIT.md for the review and remaining integration contract:
transparent actual-edge host, pointer pass-through, reduced motion, note ACK lifecycle,
separate research-note vs Oracle handoff, exact event/turn anchors. The preview component
is NOT yet mounted or wired in production; the supplied final kit is no longer pending receipt.

## 2026-10-31 · Codex · Oracle names bound to individual research sessions

Implemented name-only Soft welcome for production demo Oracle, durable server acknowledgement,
retry on failure, reload persistence and Web Lock isolation for duplicated tabs. The existing
sessions.tester_label is immutable per session; identical names stay separate. Dashboard joins
show the same safe session reference beside names across journeys, events and feedback. Names
remain first-party. Release is scoped to remote ca8709b; unrelated local Oracle-history/browser
identity work remains unpublished. Source a50feceb plus repair record 7307cea.

Live schema preflight found feedback/withdrawals/clarity_exports missing in research-logs /
research_prod. Migration 0025 restored those legacy dependencies additively after a rolled-back
dry run. Existing 3 sessions, 147 events and 4 Oracle turns preserved; writer/reader privileges
and joins verified. No synthetic production rows. The previously documented research_dev DB
is now absent; production-only intake remains enforced. Missing historical records cannot be
reconstructed. Scientific data untouched.

Validation: 81 backend tests (7 live-only skips), full local and scoped-release Oracle Chromium
fixtures, focused name/retry/reload/duplicate-tab/mobile fixture, dashboard escaping and session
reference browser fixture. Full designer animation/hover-note kit and exact note-to-turn anchors
are still pending. See platform_docs/SESSION_NAMES.md. Production live: 7307cea63695e221476f2d7844125d6bd73c9683; Render dep-dbiugctg1s2s73fd0efg.
Production /api/version and /api/health returned 200; Dashboard OFF prod / ON dev.
Authenticated hosted form submission was not seeded; browser submission flow was tested with
intercepted fixtures and live database schema/role checks verified separately.

## 2026-10-29 22:51 UTC · Codex · Red patty character kit — concept assets

Created UI-UX Designer/character-kit/2026-10-29-patty with a transparent hero,
character artboard (four views, five expressions, hide/peek/anticipate/jump/settle),
animation handoff, full built-in image-generation prompts, and a ZIP package.
User reference: Cut the Rope Magic appeal and supplied screen-edge peeking image.
Hero RGBA transparency checked; board visually reviewed. This is flattened concept
art, not a rig or production animation. No platform integration or deployment.
Future motion work can use the documented state transitions and layer hierarchy.

# PROJECT_STATE — MeatCODE

## 2026-10-29 · Codex · Two additional icon styles — design alternatives only

Generated geometric-emblem and organic-ink variants in the same light ivory/teal meat-and-molecule
scope. Saved app/assets/meatcode-icon-geometric.png and app/assets/meatcode-icon-organic.png.
Prompts in platform_docs/ORACLE_V2_NOTES.md; built-in image generator used. Inspected both outputs.
No code, production asset reference, Release Center flag, commit or deployment changed.


## 2026-10-29 · Codex · Light line-art avatar revision

User requested a light-themed, minimal line-art meat icon. Generated an ivory/seaweed-teal steak
outline joining molecular nodes with the built-in image tool; master app/assets/meatcode-avatar-line-art.png,
optimized default app/assets/meatcode-avatar.jpg. Image-only sourcec36810226c50fc2902c1e61233d9378f531be58f;
blob428894b0ca89b6cd18c7dab5ed575caa4a61e54a verified. Existing avatar chooser/reset browser fixture
passed; no new code/settings/capture changes. Staging dep-dbhskk7avr4c73d3dfb0 verified live, then main
fast-forwarded to the same revision. Production dep-dbhsl9nf3r2c7383cr2g is live; /api/version verified c36810226c50. Personal browser
uploads are preserved. Prompt and asset details in platform_docs/ORACLE_V2_NOTES.md.


## 2026-10-29 · Codex · Word v2 notes implemented and live on production

Applied Sweet Memories/v2 notes.docx: shorter Oracle welcome, Curated/Responsive/Human Validated
cards with single-line qualified subtext, new generated seaweed-teal/meat molecular avatar,
click-to-change browser-local PNG/JPEG/WebP image with reset, passive Demo testing footer, separate
Testing settings preserving privacy/exclusion controls, DEMO brand label controlled by demo_badge,
avatar controlled by meatcode_avatar, circular delete revealing cross on hover/focus/touch.
Capture policy and database unchanged. Original generated icon is not an official GFI logo.
Built-in image generation; optimized asset app/assets/meatcode-avatar.jpg, checksum verified.
Source2c833239 tested on dev then fast-forwarded main. Render dev dep-dbhrj9h42hec73btr8f0,
prod dep-dbhrk1h42hec73btsi80. Both live endpoints now2c8332398501; demo/avatar ON on both,
Dashboard OFF prod/ON dev. V2 Chromium fixture passed;4 dashboard flag tests;55 backend tests
(3 live-only skips). No model invocation/research query. Authenticated hosted UI not exercised.
Details/prompt: platform_docs/ORACLE_V2_NOTES.md; private audit data/verification/oracle-v2-2026-10-29.json.


## 2026-10-29 21:03 UTC · Codex · Dashboard / Release Center synchronization — live

User confirmed My Workspace for Render. Narrow fix18c83412 was deployed to dev, then fast-forwarded
to main after staging verification. Render dev dep-dbhr7g29lscs738s1cmg and prod
 dep-dbhr8mfb9u1s73cmp480 are live. Both /api/version endpoints report18c83412ae8c; production
live_testing_dashboard=false, development=true. Navigation/card visibility and dashboard
page/HEAD/read-only APIs now honor that flag. Capture policy, retained research data and credentials
are unchanged. Routing/backend/browser fixtures passed; no authenticated hosted dashboard request
was performed because local site credentials were unavailable. Runtime revision and flags verified.
Details: platform_docs/DASHBOARD_FLAG_SYNC.md; ignored data/verification/dashboard-flag-sync-2026-10-29.json.


## 2026-10-29 · Codex · Dashboard flag enforcement — staged, not yet live

Fixed unconditional topbar Dashboard links and unguarded dashboard routes. Current environment's
live_testing_dashboard now gates the button, Dev Area card, HTML/HEAD and dashboard/read-only APIs.
Registry remains dev ON / prod OFF; production collection and retention are unaffected.
Four routing tests, research backend tests and browser ON/OFF fixture passed. Scoped source commit
18c83412ae8c6d354127850040af754f36d50e39 pushed to dev using lease-protected GitHub API; no unrelated
files published. Staging runtime remains old d52c422; production promotion pending staging deploy.
Render workspace confirmation requested per connector requirement. See platform_docs/DASHBOARD_FLAG_SYNC.md.


## 2026-10-29 · Project Coordinator · Production-only log cache and internal/browser controls — live

User narrowed scope to production input only and explicitly selected internal-browser exclusion
plus recognized-bot blocking. One active cache: research_prod. Development capture disabled in
Render and user_testing.dev; own research URL cleared, strict routing retained; newly created
development writer changed to NOLOGIN. Empty research_dev database retained inactive, not deleted.
Migration0022 enforces environment=prod on all six production research tables. No data deleted.

Dashboard/journey/transcript/operations default to prod and reject dev before queries, including
localadmin. Frontend has one disabled Production data only source and never requests dev. The
owner-authorized dev-login access remains, reading production via the restricted reader role.
Capture additionally requires actual APP_ENVprod, RENDERtrue, production hostname and HTTPSOrigin;
local processes with defaultprod settings cannot collect. Normalproduction mode remainsautomatic
post-login. Internal-testing switch persists host-onlySecurecookie/localstorage, stops all current
tabs, withdraws own active sessions and reloads excluded; explicitoff resumes policy. Recognized
bot/automation UAs and webdriver are suppressed. Unknown bot identification is heuristic; shared
login cannot establish individual identity. Old unclassified records are retained, not guessed.

All97 checks passed. Positive DB fixtures ran only on inactiveQA and rolledback; production's
negative dev-row probe was rejected, storing nothing. Four browser suites plus dedicated switch,
two-tab, misconfigured-dev and automation smokes passed. Actual localAPI configuration disabled,
intake404, devdashboard400, prodread200. Production verifyCLI nowSELECT-only with0fixturewrites.
Runtime d52c422 verified on both sites; dev dep-dbhoqkks728c73dffn90, prod dep-dbhore7avr4c73a75qpg.
Production cache flag ON, dev OFF. User must enable Internaltesting in each own production browser.
No scientific-data, model-key, existing-login-credential or parent permissions changed.
Details: platform_docs/PRODUCTION_RESEARCH_ONLY.md; private verification under ignored data/verification.

## 2026-10-29 · Codex · More visible chat delete control — local

Replaced the small trash glyph with a bold cross. Delete buttons now have full opacity,
dark text, a persistent tinted background and visible border; hover becomes a solid teal
button. Existing deletion/persistence and keyboard focus remain unchanged. Inline JavaScript
syntax checked. No deployment performed.


## 2026-10-29 · Production five-client Oracle test passed once

Reviewed data/demo_checks/five-users-20261029T174811.json: production site, five independent
single-turn requests started within 1.214 ms, all page/answer HTTP 200, all completed with done,
zero error events, six sources each. First text 4.94–5.40 s; total 22.07–26.78 s (mean 23.314 s).
All own markers present and no foreign markers; this is not proof of browser/tenant isolation,
ten-user capacity or sustained reliability. Fixed test-reader SSE whitespace stripping for future
reports; original evidence unchanged. Two offline regression tests passed including whitespace.

## 2026-10-29 17:47 UTC · Codex · DEV branding and discoverable Oracle deletion — local

Added server-verified DEV badges beside MeatCODE on all18 application topbars and the Live
Insights dashboard. Badge requires /api/version env=dev, independent of visibility flags;
unknown/prod environments stay unlabelled. Dev Area has a small DEV badge beside its MeatCODE
return link. Oracle delete is now an always-visible trash button (keyboard/touch accessible)
in both history and pinned lists. Deleting the active chat resets its displayed conversation,
clears its active reference, and persists removal in existing browser history storage.
This is browser-history deletion, not deletion of separately collected research records.
Browser fixtures exercise dev/prod badges, keyboard deletion, pinned deletion and reload persistence.
No scientific/research data, API, environment settings or deployment changed. Publication required.


## 2026-10-29 17:45 UTC · Codex · Dashboard navigation, dev login reuse and operations-first layout — local

Dashboard replaces all18 topbar Inventory buttons and stays at the right after Dev Area/Backups,
independently of inventory flags. Existing saved-item data remains. Production Operations is first
content below the dashboard brand header, above the Live Insights hero and metrics.
Dashboard/journey/transcript/read-only operations reuse verified Basic credentials on APP_ENV=dev
when SITE_PASSWORD is configured. No additional research-admin token is needed there, including
production monitoring via the existing explicit read-only connection. All holders of the dev-site
password therefore have this access; the Dev Area visibility flag is not a separate role boundary.
Production-site admin-token/origin protections and cross-environment connection restrictions remain.
RESEARCH_DEV_LOGIN_ACCESS=false disables login reuse. No credentials or live settings changed.
Backend authorization tests and dashboard/browser fixtures passed; no deployment performed.


## 2026-10-29 · Project Coordinator · PARALLEL journey storage and production monitoring — live

Created Neon research-logs child br-lingering-morning-alh02jz5 from production in GFI database,
with new research_dev/research_prod databases containing only research tables. Ordinary writer
roles have no admin/create privileges; development production-read uses research_prod_reader,
verified unable to write even with read-only mode disabled. Scientific connection values,
parent data and inherited neondb permissions remained unchanged. The normal branch's unused
neondb snapshot remains; restricted research writers cannot SELECT scientific sources there.
Only new research databases/roles were modified after automatic review rejected an unnecessary
broader permission change. API-created management helper roles are unissued, not app credentials.

### Journey capture
Added module.clicked vs distinct scene views; bounded tab timer, optional tester code, separate
pseudonym and opaque Clarity research_reference. No text/user_ref/session deletion capability to
providers. Migrations0020/0021 applied to both destinations. Historical unknown fields stay NULL.
Integrated Lior's newer MeatCODE-chat instruction: automatic post-login demo testing, distinct
policy demo-v1, visible details/deletion; RESEARCH_DEMO_MODE=false restores optional mode.

### Backend and UI
Dev Area links to /research-dashboard?environment=prod. Dev admin can read production through
restricted research connection; production cannot select dev. Live ledger shows date/user/input/
elapsed and correlation reference, private transcript pagination, explicit module-click totals.
Read-only status/errors/activity command panel rejects shell/SQL and forged origins; recorded
consented events only, not complete Render diagnostic logs. Admin credentials stay page-memory.

### Integration verification
Copied prior research data only (prod1 session/49 events/1 feedback; dev0), preserved originals
and withdrawals, reconciled late legacy records after rollout. Strict dedicated routing prohibits
fallback to science.82 current Python checks passed per new database with rollback fixtures;
four browser suites and actual local HTTP capture/click/join/withdraw/command checks passed.
Source release619c368 plus Lior's subsequent Inventory/demo changes now live as df3fa9c on both
servers: dev dep-dbhoabb23eus73efkn00, prod dep-dbhoabst50us73909ub0. Hosted public version
identities verified. Clarity actual receipt remains unverified; filters/processing may delay it.
No old clicks reconstructed or invented, no raw account/profile scraping, no new scheduled purge.
Details: platform_docs/RESEARCH_JOURNEY_OPERATIONS.md. Private URLs stay ignored/in Render.

## 2026-10-29 17:39 UTC · Codex · Demo testing starts after login — local

Supersedes the first-interaction trigger below. Successful enabled research configuration behind
the existing shared-password gate now starts testing immediately; no click is required. Failed
auth/config, disabled research and previous withdrawal still prevent activation. Browser regression
covers automatic session start before interaction, first chat capture, and rejected authentication.
No auth implementation, policy version, schema, provider settings or deployment changed.


## 2026-10-29 17:32 UTC · Codex · First-interaction demo testing — local

Lior explicitly replaced optional demo opt-in with automatic activation on first use.
`app/assets/user-research.js` now shows a nonblocking notice, opens details/feedback only
on request, and starts usage plus new Oracle transcript capture on the first trusted click,
Enter or submit. Masking, bounded provider events and deletion remain. Backend config defaults
RESEARCH_DEMO_MODE to true when research is enabled; false restores optional mode.
New demo policy version distinguishes automatic activation from explicit checkbox opt-ins.
No database/schema, provider configuration or deployment changed. Publication required.
See `platform_docs/DEMO_TESTING_MODE.md` for validation and deployment details.


## 2026-10-29 · Inventory visibility and five-client demo check prepared locally

Added inventory flag with independent dev/prod switches, both ON; hides all Inventory buttons,
blocks drawer opening and closes it when disabled without clearing saved items. Separate highlight
flag retained. Added Release Center/test-five-users.command and pipeline/oracle_five_user_check.py:
five simultaneous single-turn HTTP/SSE Oracle requests, hidden password prompt, private JSON answers/
timings report. Two offline synthetic-server tests passed including five-way overlap and interrupted
stream failure detection; inline JS syntax checked. No hosted load test or deployment performed.
See platform_docs/FIVE_USER_DEMO_CHECK.md. UI toggle does not restrict export endpoint permissions.

## 2026-10-29 · Private dashboard environment/access correction — live

Screenshot showed Development selected on the production dashboard after unlocking. Corrected
startup to use the server's own environment automatically; hosted environment picker becomes
read-only, while local administrators retain cross-environment selection. Locked, empty and
unavailable states now have separate wording; totals remain unknown until successful loading.
Python suite and two browser dashboard suites passed. Runtime 2bbba3f verified live on both sites,
with Render production deploy dep-dbhns1g473hc73csuuk0. No credential/database/schema changes.
Shared conversations remain in private user_research.oracle_turns inside existing dev/prod
Neon databases; no fully independent research database/branch was provisioned by this fix.

## 2026-10-29 · Dataset guide saved locally; publication remains manual

One-page dataset PDF regenerated in platform_docs alongside Markdown and editable SVG.
Local Git configuration points to Bokipr0/meatCODE; Release Center deploy-dev and promote-to-prod
scripts remain present. No push/deployment performed for this document; remote sync not verified.

## 2026-10-29 · Oracle transcript research live

Added separately consented Oracle questions, answers, clarifications and citation capture into
private Neon user_research.oracle_turns, with an administrator-only paginated transcript viewer.
Consent renews to 2026-10-29-chat-v1; checkbox is unchecked and historical chats are not imported.
Clarity remains masked; no chat text reaches Clarity or PostHog. Migration0019 applied to both
existing databases; scientific inventories and Necmettin's private-data denial verified unchanged.
61 Python tests passed per database in rollback-only fixtures; browser capture/dashboard privacy
checks and synthetic local HTTP save/read/withdraw/late-write rejection passed. Runtime e98349d
verified live on dev/main (Render dep-dbhmk8k9v7es73bib4sg / dep-dbhml0a9lscs739vbnb0).
Hosted transcript routes deny unauthenticated access; authenticated hosted capture awaits fresh
tester opt-in. Local private dashboard reads production successfully, with zero transcripts yet.
This uses existing private schemas, not a newly provisioned independent Neon branch. Retention
includes chat in the existing manual 90-day maintenance; no automatic purge was scheduled.
Current feature switches preserved; unrelated in-progress documentation edits left untouched.
Details: platform_docs/ORACLE_CHAT_RESEARCH.md. Rollback prod-20261029-before-oracle-chat.

## 2026-10-29 · Dataset guide architecture illustration

Replaced the safe-updates text section with a compact vector diagram in the same one-page PDF:
master publishes to Oracle/Ecosystem/Simulation, each shows its data areas, proposed revisions
return via Lior-only approval. Editable SVG saved in platform_docs/diagrams/meatcode-dataset-modules.svg.
Permission table retained; final PDF visually checked, one page. No infrastructure changes.

## 2026-10-29 · Dataset guide permission comparison added

Updated `platform_docs/DATASET_ROLES_ONE_PAGE.md/.pdf` with owner, contributor, viewer and
publisher comparison across read/edit/approval/publication/access-management permissions.
Preserved Lior-only revision approval and distinction between proposed and existing grants.
PDF verified visually and remains one page. Documentation only; no database/access changes.

## 2026-10-29 15:17 UTC · Neon implementation access check

Implementation explicitly requested. No Neon connector tools, CLI login, or configured
NEON_API_KEY/NEON_API_TOKEN available; existing SQL connections are present but cannot create
the planned independent Neon projects. In-app Neon console opens at sign-in; left ready for
Lior. No database/project/permission changes made in this check. Existing backup and provisioning
plan above remain the prepared handoff; account connection is required to continue.

## 2026-10-29 15:03 UTC · Governed datasets: backup complete, provisioning pending

User requires explicit Lior approval of each child contribution revision before master publication;
retain baseline vs later provenance and component/project/contributor tags. Accepted master changes
may propagate asynchronously to other modules. New roles/project design documented in
`platform_docs/DATASET_ROLES_ONE_PAGE.pdf` and `DATASET_PROVISIONING_PLAN.md`.
Configured production/dev database snapshots saved privately in `data/backups/20261029T150102Z/`:
58/65 tables, custom archives and hashes verified readable, full restore not yet tested.
Neon control-plane plugin remains not installed/connected: no module projects, grants, migrations,
runtime switches or sync workers provisioned. Mandatory-approval digest is undecided, not scheduled.

## 2026-10-29 · Release Center repaired and requested modules OFF — verified live

User requested diagnosis/fix of toggles/publishing/deployment and disabling Analytics/Simulate. Git authentication verified by actual pushes; no key rotation. Earlier local divergence was reconciled, but changes had not been pushed. Old GUI only launched Terminal and never observed publishing exit status. New local-only tracked job API requires same-origin custom header and explicit confirmation, rejects concurrent releases, returns real sanitized errors, and GUI verifies the hosted target commit before claiming live. Direct scripts retain prompts; cockpit jobs use the existing GUI confirmation. Scripts fail on Git errors, preserve existing lock files, check ancestry before staging, and create deployable markers after skip-render commits. Canonical Release Center paths are preferred over archived copies. Launcher reuses a healthy local cockpit.

Fixed concurrent flag-save loss with serialized read-modify-write and atomic fsync/replace. Thirty-toggle isolated regression and24 concurrent real-HTTP saves preserve all values/metadata. Simulate navigation, starter and deep links now follow maillard_sim; Analytics navigation/deep links/direct workspace routes follow analytics. Both dev and prod saved flags analytics/analytics_module/analytics_workspace/maillard_sim are false. Existing research tracking remains true.

Published through actual repaired staging and promote job routes (both exited0). Both Render services verified live on41872cbe0bb7cfea01ed76409a515ec361f2bc27, with all four flags false and healthy /api/health. Stagingdep-dbhlsp29lscs739ttusg; productiondep-dbhlth4s728c73da8n40; rollbacktagprod-20261029-1557. No new production Traceback/ERROR logs.55 offline tests pass,5 live-only skips; browser checks cover disabled navigation/direct links and visible failed-push/verified-live states. Local HTTP /analytics and /api/simulate return404. Local cockpit restarted with final handlers. Verification: data/verification/release-center-repair-2026-10-29.json; operations: platform_docs/RELEASE_CENTER_REPAIR_2026-10-29.md. Final documentation/test/local-launcher updates may use skip-render; running app source remains the verified41872cb release.


## 2026-10-29 · Necmettin scientific database access — applied and verified

User explicitly requested read/view-only database access based on Necmettin’s latest mail. Verified recipientnecmettin.karakaya@gmail.com from29 October14:22 UTC email (Gmail1a1880a20ff84799); he already has Neon project Viewer access. Applied numbered migration0018 DEV then production, using SQL-only rolecreation to avoid neon_superuser membership. Role necmettin_review_ro has SELECT on current public/moldedup and dev lightrag_demo relations;69 production and76 dev relations verified with actual restricted login. INSERT/UPDATE/DELETE fail42501 even with transaction read-only default disabled. Private user_research feedback denied; no CREATE/admin/membership/sequence-write/future-table grants. Scientific records unchanged. First verification query error caused rollback before any grant; corrected run applied and passed both branches.

Direct connection credentials saved mode0600 outside repo/webroot in /private/tmp/meatcode-necmettin-readonly-20261029.env for Lior’s secure handoff; values never printed, committed or emailed. No outbound message sent. Necmettin’s receipt/login remains unverified. See platform_docs/NECMETTIN_READONLY_ACCESS.md and ignored credential-free verification data/verification/necmettin-readonly-2026-10-29.json. Research-storage branch setup remains a separate pending task; this change affects reviewer SQL privileges only.


## 2026-10-29 · Production capture confirmed; independent storage prepared; local publication repaired

After Lior opted in, production Neon and PostHog agree:1 session.started,7 scene.viewed,1 oracle.submitted,1 oracle.completed and1 feedback.submitted. Server research routes and /api/ask return200. No prompt/answer/comment contents or session capabilities read. Hosted Oracle completion is now observed; actual Microsoft recordings still unverified.

Requested independent research storage is prepared in platform_docs/research_storage_2026-10-29: dedicated-connection routing, strict no-fallback mode, maintenance/import/dashboard consistency and bounded research-only copy preserving withdrawal protection.54 offline tests pass (5 live-only skips). Branch creation/copy/switch NOT performed: Neon account connection is missing. Suggested official Neon plugin; automatic control of com.openai.codex installation UI was denied by app safety. User must click Install/authorize; no secret requested in chat.

The screenshot's push failure was divergent Git history (local2 ahead,11 behind), not demonstrated authentication failure. Saved backup branchcodex/local-before-reconcile-20261029-f6bd1ac, merged remote release without force/reset, preserved local-only history and published Science/Ecosystem/Oracle files. Local merge7b2b8d9;50 checks passed. Fixed launchers to fetch/check history BEFORE git add/commit and to show actual push errors. Bash syntax passes and git push --dry-run confirms a normal fast-forward is possible. No actual push of the newly reconciled local backlog was performed; production remains the verified20acea3 application release.


## 2026-10-29 · LIVE release — Clarity/PostHog and private testing dashboard

User explicitly authorized redeploy/update and separately approved enabling the private administrator dashboard. Published the reviewed changes from a clean checkout, preserving newer Science/Ecosystem/guided Oracle and original local work. Both dev and production now run20acea3e648e0e3feba40845cae3936951867b07; verified /api/version, user_testing+analytics flags, healthy startup and protected research routes401 without site login. Staging deploydep-dbhkm9h9q7ns73d280qg and productiondep-dbhkn5vb9u1s73a0nsv0 are live. Rollback tagprod-20261029-analytics-live-testing. No new production ERROR/Traceback logs found after deployment.

Public PostHog settings, USER_RESEARCH_ENABLED=true and distinct RESEARCH_ADMIN_TOKEN values are configured on both Render services; admin values remain only in secure Render settings and ignored local .env/.env.dev, never chat/Git. Dashboard /research-dashboard requires normal site login plus the corresponding administrator value retrieved privately from Render Environment. Local Release Center administrators retain token-free local access. No site password or Anthropic key was changed.

Fifty offline checks passed (five database-only skips); actual staging HTML browser privacy suite passed. Prior real local SDK delivery is queryable in PostHog; first-party HTTP→Neon capture/deletion checks passed and probes removed. Protected hosted-page checks require the user's signed-in browser: user initially did not see the privacy control before final production deployment; fresh production opt-in confirmation requested. Actual hosted Microsoft recordings and successful live Oracle model call remain unverified. Health labels key/database checks configuration-only. Do not claim a valid model credential from key presence.

Correction: Render environment-update API operations themselves triggered redeploys of then-current source; prior notes saying no deploy was triggered were inaccurate. Missing Clarity source was resolved by publishing the new Git commit, not by those earlier old-source redeploys. Local original checkout remains intentionally untouched/stale; do not blanket-push it over the clean published release. Credential-free verification is under data/verification/research-deployment-2026-10-29.json and research-hosted-public-checks-2026-10-29.json.


## 2026-10-29 · Authorized release — analytics and live testing

Lior explicitly requested redeployment and update. Applied the reviewed analytics release to a clean checkout of current dev/main6394c039749a; preserved newer Science/Ecosystem/guided Oracle. Added consent-gated Clarity/PostHog, isolated research API/storage/consent0017, private live dashboard and prior sidebar/Analytics/Release Center fixes. Latest main/dev were identical before release. Offline50-test suite passed with5 live-only skips; previous rollback-only Neon tests and real local HTTP/provider checks passed. Local dev SDK test is queryable in PostHog. Public provider settings already saved on both Render services. Publishing staging first, then production only after verification; do not infer deployment success from this preparation entry. User authorization overrides standing agent-no-publication convention for this release. No secret value committed.


> Living technical status. **Every agent reads this after CLAUDE.md and updates it before pushing.**
> Asana owns *tasks & priorities*; this file owns *technical reality* — what's built, what's broken,
> what's in flight. Keep it short and current, not a changelog.

_Last updated: 2026-10-26 · Yochai (PM) with Claude — Science replaces Research in the top nav (flag research_nav_hidden: Research chip hidden, not deleted), on dev for staging. Prior: 2026-10-25 20:40 UTC — Ecosystem people + papers LIVE from Neon (GET /api/ecosystem/people), checked on staging by Yochai and PROMOTED to production (main fe504c6, tag prod-20261025-2033). Prior: 2026-10-25 19:25 UTC — Science + Ecosystem + guided Oracle PROMOTED to production (flags science_module / ecosystem_module / oracle_guided now dev ON / prod ON) after Yochai's staging check. Prior: 2026-10-05 · Project Coordinator — NEW dev-only **Papers browser** module (flag `papers_browser`, dev ON / prod OFF): top-nav chip + `#papers` scene + `/api/papers-browser/*`. Awaiting deploy-dev. See AGENT_UPDATE_LOG.md._

## Science + Ecosystem + guided Oracle — LIVE in production 2026-10-25 (flags dev ON / prod ON)
**Nav (26 Oct, on dev):** Science replaces Research — flag `research_nav_hidden` hides the Research chip in every topbar while `science_module` is on (Hidden, not deleted: `#research`, its wizard and in-content links such as Science's "Molecular map" card still work). Prod nav after promotion: Oracle · Science · Ecosystem · Simulate.
Three Chat-designed modules are now part of the platform, re-skinned onto the live tokens and tethered by a handoff bus
(`app/modules/mc-bridge.js` ↔ `window.mcOpenModule` in the mockup). **Science** (`science_module`): top-nav chip →
`#science` iframes `app/modules/science.html` (Foundations tour + Precursors; every Ask → the real Oracle, Experts →
Ecosystem). **Ecosystem** (`ecosystem_module`): chip → `#ecosystem` iframes `app/modules/ecosystem.html` (People
directory + Radar on the sanitised 8 Oct snapshot `ecosystem_data.json`; only Approved/Merged inbox rows shown — 4 Radar
items today; intro + correction/removal by email to `ECOSYSTEM_CONTACT_EMAIL`; `/api/ecosystem/bootstrap` + `/intent`,
404 when off). **Guided Oracle** (`oracle_guided`): `POST /api/ask` with `guided:true` may answer with a new `ask` SSE
event (≤3 questions, tap options, Just answer); answers open with "Working from:" and end with Open in Science / Experts
on this. Verified locally (stand-in model) + flag-off in prod mode; staging checked by Yochai 25 Oct, then promoted.
**Live data (25 Oct, in production since fe504c6):** People + papers now come LIVE from Neon via `GET /api/ecosystem/people` (server/ecosystem.py `live_people`, SELECT-only, 10-min cache) — 155 people / 109 papers vs the snapshot's 153/108 (+ José M. Lorenzo, Igor Tomašević, whose accents the 8 Oct match missed). The 8 Oct copy stays only as a labelled fallback. `source_experts` is EMPTY in Neon, so the link is a normalised author-name match (rule in the module docstring); filling `source_experts` would make it exact.
**Open:** `ECOSYSTEM_CONTACT_EMAIL` on both Render services; Radar content approval (4 reviewed items today);
fill `source_experts` in the pipeline so the people↔papers link is exact. See
AGENT_UPDATE_LOG.md 2026-10-25.

## Papers browser — dev module for the whole `sources` table — shipped to the repo 2026-10-05 (awaiting deploy-dev)
Top-nav **Papers** chip (flag `papers_browser`, dev:true / prod:false) → in-app `#papers` scene iframing `app/dev/papers_browser.html`. Browse all 818 papers 50/page, sort/filter (search, year, relevance, review status, study type, topic, tag, audit lenses No DOI / No abstract / Untagged / In-Oracle-corpus), shareable URL state, column picker (default minimal), tick rows across pages → CSV (server) / XLSX (client SheetJS), "Export filtered" + "Download entire table" CSV (UTF-8 BOM, formula-injection-safe), per-paper Open link + best-effort Unpaywall open-access PDF (links only; needs `UNPAYWALL_EMAIL`, optional). Backend `server/papers_browser.py` + routes in `meatcode_server.py`; **all routes 404 when the flag is off** (so prod exposes nothing until `papers_browser.prod` is flipped). Read-only by design — write-back (quarantine/flag) deliberately deferred (see `platform_docs/PAPERS_BROWSER.md`). Design notes: `UI-UX Designer/PAPERS_BROWSER_DESIGN_NOTES.md`. Verified live vs Neon (818 / 50 per page, filters, CSV parse, flag-off 404, jsdom end-to-end); real-browser render + `.xlsx` output still need a staging click-test. **Not deployed — `deploy-dev.command`.** Open: set `UNPAYWALL_EMAIL` on the Render dev service; Daniel/Lior decisions in the advisory doc §6.

## "Backups" button — one-click download, dev-only for now — shipped to the repo 2026-09-21 (awaiting deploy-dev)
All 15 topbars in `app/meatcode_mockup.html` gained a **Backups** button (next to Dev Area) opening a small menu with **Repo backup** (`/api/backup`) and **Data backup** (`/api/data-backup`) links — plain downloads, no extra auth beyond the site password already in effect. Gated by new flag **`backup_center`** (`Release Center/features.json`, `dev:true, prod:false`) — same mechanism as `dev_area`, so the button is invisible on prod until Lior flips that flag's `prod` to `true` and runs `promote-to-prod.command`. ⚠️ Note the flag only hides the *button* — the two API endpoints themselves are already live on prod behind the site password (by design, from the prior work); this doesn't currently lock the endpoints to dev-only too. Verified: JSON valid, 13/13 inline scripts `node --check` clean, exact div/svg/path tag balance, 15/15/15/15 button/menu/link counts confirmed. **Not deployed — `deploy-dev.command`** → click-test on staging → stays off prod unless Lior asks to flip it.

## Actual Neon data downloadable via the server — shipped to the repo 2026-09-21 (awaiting deploy-dev)
`server/meatcode_server.py` gained `GET /api/data-backup`: a real `pg_dump` (schema+every row, gzip'd, directly restorable) if the binary is on the host, else a zip of one CSV per table (all 47 tables, every row — data only, honestly labelled as such in the zip's README). Same shared site-password gate as the rest of the site — no new auth. This is distinct from the existing `pipeline/export_snapshot.py` xlsx (a curated 50/20/20/20/20-row sample) — this endpoint is the full data. Verified locally (fallback path exercised since this sandbox lacks `pg_dump`; row counts cross-checked exactly against live Neon — sources 818, molecules 799). **Not deployed.** Live URL once promoted: `https://meatcode-oracle.onrender.com/api/data-backup`. Open: confirm which path (pg_dump vs CSV fallback) Render's python runtime actually takes once deployed.

## Repo backup downloadable via the server — shipped to the repo 2026-09-21 (awaiting deploy-dev)
`server/meatcode_server.py` gained `GET /api/backup`: streams a zip of the repo's git-tracked files at HEAD (`git archive --format=zip HEAD`) straight from the running Render instance. Secrets/gitignored data can't leak (archive walks the commit tree, not disk); same shared-password gate as the rest of the site, so Daniel/Yochai can pull a clean backup themselves once they have the site credentials — no per-user auth added. Degrades to a `503` if git isn't available on the host; never a 500. Verified locally (`py_compile` + live `curl` round-trip, valid zip, correct filename). **Not deployed — `deploy-dev.command` → confirm on staging → `promote-to-prod.command`.** Live URL once promoted: `https://meatcode-oracle.onrender.com/api/backup`.

## Research wizard + Analytics module — built → LIVE-integrated → polished (2026-08-31 → 09-01, flag-gated, awaiting deploy-dev)
Multi-run arc (Coordinator-orchestrated; per-run detail in `AGENT_UPDATE_LOG.md`). Both surfaces are now wired into the live platform as **same-origin iframes gated by flags**, plus a new read-only endpoint. Dev pages carry an **`?embed=1` embed-mode** (hides their standalone chrome, keeps in-content honesty labels).

**Research — reaction-network journey replaces the phase-picker** (flag `ff-research_reaction_network`, dev ON / prod OFF)
- New dev page `app/dev/research_reaction_network.html`: a no-page-scroll **3-step wizard** — Step 1 pick **Lipid / Aqueous precursors** (auto-advances) → Step 2 **Heat + Reaction Network** (curated precursor→reaction→volatile graph, "oven·180 °C"; nodes light-by-default→color on hover; click → inline compound profile → **"Dive into the full database corpus →"** `target="_top"` → `#database` molecule table) → Step 3 **Analytical + Sensory** profiles (scalable inline SVG) with **"Compare with your own data →"** `target="_top"` → `#analytics`. Network fills the width; volatiles capped to top-8 by corpus mentions; "← Back" pill on steps 2–3. Distinct from Simulate (explores our data, not a predictor).
- Backend: NEW read-only **`GET /api/reaction-network?branch=lipid|aqueous`** (`server/reaction_network.py`) — curated precursor/reaction skeleton **enriched with real Neon volatiles from `meaty_volatile_library`** (honest `backed` flags), SELECT-only, degrades gracefully. Verified vs live Neon.
- Integration: the mockup's **`#research` scene iframes the wizard** (`?embed=1`) when the flag is ON; OFF keeps the old phase-picker. Research nav chip unchanged.

**Analytics — a real 4th top-nav module** (flag `ff-analytics_module`, dev ON / prod OFF)
- New dev page `app/dev/analytics_workspace.html`: guided **bring-your-own GC-MS/NMR → compare to reference** preview, simplified to **2 steps** — (1) choose method (GC-MS/NMR) + upload → **Compare Samples** → (2) analytical + sensory results (default reference). Honest illustrative preview (no real parsing).
- Integration: **"Analytics" added as the 3rd nav chip** (Oracle · Research · **Analytics** · Simulate — additive, flag-gated, and the **"NEW" badge moved here from Simulate**) → an in-app **`#analytics` scene that iframes the workspace**. ⚠️ **This REPLACES the 2026-08-31 measurements-browser `#analytics`** — that markup was swapped for the workspace iframe. Full-Stack added a `/analytics` pretty-URL + **`X-Frame-Options: SAMEORIGIN`**. The `#analytics` left context panel was removed (full-width); Oracle history gained hover-✕ delete.

**Deploy path (flag-first):** `deploy-dev` → staging review (Research shows the wizard, Analytics chip opens the workspace scene) → flip each flag's `prod` in the Release Center → `promote-to-prod`. **NOT deployed.** This delivers board **A2 (screen-flow) + A3 (bring-your-own-data compare) + A7 (Analytics scene)**.

## Demo-prep — GC-MS/NMR measurements browser + Pablo's simulator LIVE (mock) — shipped to the repo 2026-08-31 (awaiting deploy-dev)

## Demo-prep — GC-MS/NMR measurements browser + Pablo's simulator LIVE (mock) — shipped to the repo 2026-08-31 (awaiting deploy-dev)
3-lane parallel build for the demo (UI/UX → mockup · Full-Stack → maillard/adapter · Advisory → docs). Disjoint from the same-day dev-zone **Analytics workspace** (`app/dev/analytics_workspace.html`, board A3, upload→compare) — this run is the in-product surfaces.
- **Mockup** (`app/meatcode_mockup.html`): the `#analytics` scene is now a **measurements browser** — GC-MS + NMR cards open a detail view with an inline-SVG placeholder spectrum (GC-MS chromatogram / NMR ¹H, loudly "illustrative"), an honest "what it measures/detects" block, and the method's live `/api/corpus` slice; planned methods get an honest "no reference spectrum yet". The **`#simulate` scene is now live**: "Predict outcomes" (`#simPredictBtn`) POSTs `/api/simulate` (mock) and renders ranked synthetic compounds + off-notes + the mandatory **SYNTHETIC** banner + disclaimer (editable precursors/conditions; 200/202-poll/404/error handled). 10/10 inline `node --check`.
- **Simulator backend** (`server/maillard/adapter.py`): accepts `mM`/`mmol/L` units (the form's units — was 400ing every submit) and the mock is now demo-worthy (precursor-aware, meaty-forward ranking for Cys×Ribose; deterministic; 100% synthetic-labelled). `CONTRACT.md` §2 synced. Verified over HTTP (health=mock; flag-off→404; mM accepted). `server/meatcode_server.py` unchanged (validation delegates to the adapter).
- **Docs**: `docs/meatcode_demo_runofshow_2026-08-31.md` — a balanced 10-min live run-of-show (Oracle → Research/corpus → GC-MS/NMR → Simulator → Compare) with click-paths, timing, honest framing, fallbacks, and a **deploy-first pre-demo checklist**.
- **Demo gate:** `/api/corpus`, `/api/compare`, `/api/simulate` are 404 on prod — run the demo on **deploy-dev staging** or **run-local localhost**, `maillard_sim` ON, Neon awake. **NOT deployed.**

## Oracle capability demos + live corpus filter + first-class Analytics scene — shipped to the repo 2026-08-16 (awaiting deploy-dev)
4-lane parallel run (UI/UX → mockup · Full-Stack → server · Data → db/ chip-map · Advisory → docs/). Disjoint files, zero collisions; the API contract held with zero slug corrections.
- **Server** (`server/meatcode_server.py`): NEW `GET /api/corpus?phase=<juice|lipid|analytics>&topics=<slugs>` (per-slug + `phase_topics` live counts, deduped `totals{papers,molecules}`, ≤50 rows; module-level `CORPUS_PHASES` slug sets; `phase_topics` labels read from the taxonomy bible) · NEW `POST /api/compare` (1–2 molecules → side-by-side `fields[].differs`; corpus misses return `in_corpus:false`, no invented chemistry) · NEW `GET /api/molecule-profile/{id}` (thin alias of `/api/molecules/{id}` via a shared `_molecule_detail()`). SELECT-only, auth-gated, `py_compile` clean, route-shadow verified. **⚠ corpus counts currently UNGATED** — Data recommends the Oracle's `relevance_llm≥60` gate so Research and the Oracle count the same corpus (open decision).
- **Mockup** (`app/meatcode_mockup.html`): `#research-sub` juice/lipid sub-cards are now a real toggle multi-select carrying `data-topics`, debounce-querying `/api/corpus` to re-render the live count + per-card counts (0-count greyed); Analytics promoted to a first-class **`#analytics` scene** (6 live-corpus method chips) reachable from the Research tile (the `dev/analytics.html` link is dropped); the four Oracle starters became capability demos (Maillard route schematic + grounded `/api/ask` · Explore the lipid corpus · Predict with the simulator [MOCK — synthetic banner required] · Compare molecules inline — never navigates away); `#ffDevBanner` removed. 10/10 inline scripts pass `node --check`, tags balanced.
- **Data** (`db/research_chip_map.json` + `db/CORPUS_FILTER_NOTES.md`): 24 chips → 40 real taxonomy slugs, all validated against `keywords_topics.json` (0 corrections); 9 thin chips flagged for grey-out; `/api/corpus` SQL specced. Note: no taxonomy slug finer than `lipid_oxidation_topic` for lactones/cholesterol-oxidation/rancidity/methyl-ketones.
- **Docs** (`docs/oracle_demos_and_corpus_filter_2026-08-16.md`, Advisory): contract summary + 5 honesty rules (mock simulator banner, 0-count grey-out, preview Analytics, illustrative schematic, keep the prod/staging distinction) + reviewer-facing framing + test paths. **B1/B2 remain the critical path — this run does not reorder the spine.**
- **NOT deployed.** `deploy-dev.command` → verify staging → `promote-to-prod.command`. (`server/maillard/adapter.py` is in the repo but wasn't staged in-sandbox; the mock simulate path is intact — verify live at deploy.)

## Lior review follow-ups — 2026-08-15 evening (awaiting deploy-dev)
- **Neon DEV branch synced with prod enrichment** (migration 0009 + values copied by id: CAS 110 · CIDs 20 · junk 1 · abstracts 30 · source_topics 569). Root cause of "CAS missing": enrichment had only reached the production branch; Lior was viewing dev. `.env.dev` now points local runs at the dev branch.
- **Oracle v10 static redesign** — `app/dev/oracle_redesign.html`: the approved wireframe Oracle look + v9 history rail, fully clickable (chips/citations/entities/rail all forward), honestly labelled static.
- **Dev zone gained Versions + Compare** — `app/dev/versions.html` (prod snapshot list + "re-migrate to this version"; live rollback only on the local cockpit, read-only banner on hosted dev) and `app/dev/compare.html` (Flow-2 side-by-side port). Server: `GET /api/release/history` now readable when `APP_ENV=dev` (prod 404; writes stay local-admin; git-less hosts degrade gracefully).

## 5-agent run — Lior's task list — shipped to the repo 2026-08-15 (awaiting deploy-dev)
- **Mockup** (`app/meatcode_mockup.html`): Oracle **attach button (client-side preview**, honest tooltip, no fake upload) · **Dev Area button** on all 14 topbars gated behind **`ff-dev_area`** (flag added to `Release Center/features.json`, ON dev / OFF prod) · **Home removed from nav — Oracle is the landing again** (#home kept in-file, unreachable) · **Research = Juice · Lipid · Analytics** tiles with same-hue darkening hover (Matrix/Volatiles tiles removed, scenes intact).
- **Dev Area** (`app/dev/`, new, static): hub (Features = live flags read-only · Screens · Documents · the 6 user screen flows as diagrams) + **knowledge-graph screen** (embeds `/kg/kg_explorer.html`) + **Meat Fingerprint placeholder** (canvas radar, loudly labelled demo) + **Analytics zone** (GC-MS/HPLC/Olfactory/NMR/Spectroscopy cards, honest status chips).
- **Server** (`server/meatcode_server.py`): `/api/ask` emits additive **`event: consensus`** (agree/oppose/neutral per retrieved source, guarded — failure can never break the stream) · retrieved sources now carry their **`claims`** records · new auth-gated `GET /api/consensus-demo?q=`. Backward-compatible; py_compile + live SSE smoke test clean.
- **Data (Neon, migration 0009 applied):** molecules += 7 columns (canonical-ID + chemistry scaffolding + `is_junk`); **CAS 0→110** (MVL backfill), **PubChem CIDs 20-pilot** (network open — scale next), `Decline` flagged junk; `sources.tailored_abstract` **0→30**; topic backfill **untagged 489→252** (+240 source_topics). Nothing fabricated; 4 chemistry fields left NULL awaiting a curation source. Paper ingestion **blocked** (no Dimensions creds/ingester).
- **RAG eval baseline** (`analysis/rag_eval/`): 8 questions, closed-corpus, verifier-scored — **groundedness 3.4 · citation-accuracy 4.8 · coverage 4.1 (/10)**; zero invented citation ids; all questions needed the OR-fallback; thiamine degradation = confirmed corpus hole. This is the pre-improvement baseline on record.
- **Docs/board:** `platform_docs/DEV_AREA.md` + `platform_docs/KG_DECISION.md` (new) · MVP_BOARD refreshed (A1/A4/A5 🟡, new A6/A7; **B1 deploy + B2 quarantine write-back remain the critical path**).
- **NOT deployed.** Lior: `deploy-dev.command` → check staging (flip ff-dev_area if needed) → `promote-to-prod.command`.

## 🎯 MVP alignment — north star through mid-September (set 2026-07-22)
Lior's **MVP Definition & 5 User Journeys** (`docs/MeatCODE_MVP_Definition_and_User_Journeys.md`) is now the bar: a credible source-backed prototype, **internal demo end of August**, **external P1 expert validation mid-September**. All 5 lanes assessed their status against it — full gap analysis in **`docs/MVP_ALIGNMENT.md`**, broadcast in `TEAM_BROADCAST.md`.

**Journey status (honest):** 🟢 J1 Oracle (working skeleton) · 🔴 J2 GC-MS (hollow — no data/UI/endpoint/algorithm; team rec: **preview/Phase-2**) · 🟡 J3 Literature (Database + molecule-detail; no knowledge-graph) · 🟠 J4 Research Planning (design-only, no protocols backend) · 🟢 J5 Expert Discovery (Map + filters; experts under-enriched).

**P0 spine (ordered, cross-lane):** (1) **Data** — close corpus trust: quarantine→`relevance_llm` write-back + back-tag 489 (39% gate →) + retrievability count; (2) **Algorithm** — build the benchmark harness (gold set vs GPT/Claude/Perplexity) proving criterion 1; (3) **Full-Stack** — deploy the month-long committed backlog + verify live, then scaffold GC-MS upload (preview) + `/api/protocols`; (4) **UI/UX** — lock one design system + J3 knowledge-graph + J4 planning flow + honest previews; (5) **Advisory** — P1 validation protocol + mid-Aug scope-freeze gate.

**Open decisions (Lior + Daniel):** ~~GC-MS scope (P0 vs preview)?~~ → **DECIDED 2026-07-23: preview** (honest, clearly-labelled reference data — not a live analytical engine) · greenlight the benchmark eval? · close the quarantine write-back now? · deploy the backlog (`deploy-dev` → `promote-to-prod`)?

> 📋 **Open deliverables for the 31 Aug demo now live in `MVP_BOARD.md`** (8 MVP lanes · 5 action items · 2 blocking gaps, with owners + critical path). Agents: read it after this file and update your rows as you finish.

## Screen-flow design pass — 6 cross-nav flows (wireframes + journey spec) — 2026-08-15 · design only, in `UI-UX Designer/`
Parallel UI/UX + Advisory run (Coordinator-orchestrated) on Lior's ask to wire the standalone screens into one end-to-end experience. **Design/exploration only — no live-mockup or deployed-file changes.** Advances board item **A2 (scenario & user screen-flow creation)**.
- `UI-UX Designer/screen_flows_wireframes.html` — interactive wireframe, 6 hash-routed scenes (Flow-Map · Oracle answer · Raw Data table · **Data Comparison** [net-new] · Protocol detail · Simulate), every transition clickable with a **"carry banner"** naming the context handed across. Verified (6/6 sections, 192/192 divs, inline script `node --check` clean).
- `UI-UX Designer/SCREEN_FLOWS_user_journeys.md` — journey + IA spec; unifying **"entity + context handoff bus"** (`mcHandoff()/mcConsumeHandoff()`, generalizing the existing `mc_mol_focus_id`). **Buildable-now:** Flow 3 (Data→Oracle, zero backend), Flow 1 (Oracle→Raw table), Flow 2 (Comparison, client-side over `/api/molecules/{id}`). **Preview/flag:** Flows 5/6 (Sim↔Data). **Design-only:** Flow 4 (Protocols→Data — no `/api/protocols` / protocols table).
- Recommended P0 for 31 Aug: handoff bus + Flow 3 + Flow 1; Flow 2 as a `data_compare`-flagged stretch. Review candidates — awaiting Lior's go before any port into the live mockup.

## Follow-up v12.7 — Data off top nav + Inventory Option A — shipped to the repo 2026-07-22 (awaiting deploy)
- **Data removed from the top nav** (Lior: not an upper-category button). Top nav across all topbars is now **Home · Oracle · Research · Simulate**; the load-time pass removes Database + Map chips + injects Home. The Home **Data tile** (→#database) and the `#database` scene + in-content routes are kept — Data is reachable off-nav. setScene's dynamic active state updated to match.
- **Inventory = Option A (slide-over drawer)** built into Home + wired **client-side only** (shared-password → no per-user identity, same as Lab Stash — no server store): `#invBtn` → drawer with Articles · Protocols · Sentences. **Sentences** = real Lab Stash (`window.MCStash.list()`). **Articles** = new `mc_saved_articles_v1` + a bookmark on `#molecule-detail` linked papers (`window.mcSaveArticle`). **Protocols** = new `mc_saved_protocols_v1` + a save button on `#protocol-detail`. Live counts; versioned/try-catch/dedupe/cap. Articles+Protocols start empty until saved (by design).
- Files: `app/meatcode_mockup.html` only (no backend). Verified: 7/7 `node --check`; nav + tile + Inventory + stores confirmed. **Not deployed — run `deploy.command`.**

## Follow-up v12.6 — Home landing module + detail pages + molecule endpoint — shipped to the repo 2026-07-22 (awaiting deploy)
Parallel UI/UX + Full-Stack run on Lior's Home-module request (modelled on `UI-UX Designer/meatcode_lean_v1.html`) + his annotated-screenshot follow-ups.
- **`#home` is the new landing** (loads first; logo → Home). Nav across all topbars is now **Home · Oracle · Data · Research · Simulate** (the pass drops only Map, relabels Database→"Data", prepends Home, reorders; `setScene` now sets `.domain.active` dynamically). Map + the DB detail stay reachable via in-content journeys.
- **Working ask box**: type + Enter (or Ask) → routes to `#oracle` and streams the answer there (reuses `askOracle`); plus a **mic dictation** button reusing the Oracle's Web Speech (en-US, feature-detected). Four tiles → Oracle/Data/Research/Simulate.
- **"Pick up where you left off"** = recently-used **chats · molecules · protocols** (no experts; new `mc_recent_molecules_v1` / `mc_recent_protocols_v1` tracking + seeds), each routing into a detail page.
- **New detail pages**: `#molecule-detail` (live via new **`GET /api/molecules/{id}`** → `{…,mentions_count,papers[]}`, breadcrumb + linked papers + Ask-Oracle/See-on-Map crosslinks) and `#protocol-detail` (**representative template — no protocol backend yet**).
- **Inventory**: delivered as **2 review variants** (A slide-over drawer · B inline board), NOT wired — awaiting Lior's pick, then build + connect.
- Files: `app/meatcode_mockup.html` (UI/UX) + `server/meatcode_server.py` (Full-Stack, new `/api/molecules/{id}`, list endpoint not shadowed). Verified: mockup 7/7 `node --check`; server `py_compile`; contract matches. **Not deployed — run `deploy.command`.** Open: protocol data source; repoint Related-molecule chips to `#molecule-detail`?; port to `MeatCODE_mockup_v9.html`.

## Follow-up v12.5 — nav trim + wider Oracle answer + related-molecule chips — shipped to the repo 2026-07-22 (awaiting deploy)
Parallel UI/UX + Full-Stack run (Coordinator-orchestrated) on Lior's 3 asks; frontend and backend split by file so they ran with zero overlap.
- **Database + Map removed from the top nav, screens kept.** A load-time JS pass drops the "Database"/"Map" `.domain` chips across all 11 topbars (nav → **Oracle · Research · Simulate**); the `#database`/`#map` scenes and every in-content route into them (dock, "See on Map", breadcrumbs, the new molecule chips) are intact — reachable via other journeys, just not the top bar.
- **Wider Oracle answer:** `#oracle .oracle-wrap` max-width 760→**1080px** (the answer card fills it); heading/ask-box/starters kept to a centered 780px; the no-page-scroll fixed shell (only `#oracleAnswerSlot` scrolls) preserved.
- **Related-molecule chips at the end of each answer:** new **`GET /api/molecule-suggestions?q=&limit=6&exclude=`** (`server/meatcode_server.py`, SELECT-only) ranks name-in-`q` > category(family)-in-`q` > top-by-`mentions_count` and returns a bare array `[{id,name,category,taste,mentions_count}]`; the mockup fetches it when an answer completes and renders a teal "Related molecules" chip row (loading/empty/error states, same-origin guard, no fabrication), each chip routing into `#database` molecules for that molecule.
- Files: `app/meatcode_mockup.html` (UI/UX) + `server/meatcode_server.py` (Full-Stack). Verified: mockup 6/6 inline `<script>` `node --check`; server `py_compile` clean; frontend request == backend response shape; both committed to disk. **Not deployed — run `deploy.command`** (publishes the endpoint + frontend together; the endpoint is 404 until then, and the chip row simply stays hidden). Hand-off: not yet ported into `UI-UX Designer/MeatCODE_mockup_v9.html`.

## Data audit — honest "AI Review" layer added 2026-07-22
- `pipeline/ai_review.py` (new) appends a 6th **"AI Review"** sheet to each `data/snapshots/*.xlsx`: an AI model's straightforward, fully honest opinion on the data's filtration & tagging — per-table validity / what's missing / how to tag it better, plus cross-cutting issues and ranked fixes. A deterministic profiler (fill rates, fully-empty/constant/partial columns, value distributions) grounds every number; the narrative is AI-authored. Modes: `--review-json` (inject a pre-written opinion — fast, primary path), API auto-mode (`python3 pipeline/ai_review.py FILE` — self-contained, ~60s), `--profile` (print facts only), `--all`/`--force` (bulk). The five raw sheets stay raw — opinion lives only in the new sheet.
- Applied retroactively to **all 8 existing snapshots** (0708 = pre-tagging variant; 0710–0722 = mature-tagging variant). `export_snapshot.py` gained opt-in `--with-ai-review` (default still raw-only). Scheduled task `meatcode-data-audit` updated to author + inject the review every run.
- What the review flags (unchanged data reality, now written down): ingestion is clean but **enrichment/scoring is largely unwritten** — Sources `composite_score=0` & `review_status=pending` for every row, `trust_tier`/`evidence_strength`/`actionability` empty, domain tags only 26–74% filled; Experts are name+affiliation only (no email/country/h-index, `dimensions_topics` stubbed to 'fermentation'); Molecules carry no structure (SMILES/CAS/formula/CID empty); Odours ~45% 'Other'; Organizations clean. Consistent with the known quarantine/write-back gap.

## Follow-up v12.4 — lean-v1 design port — shipped to the repo 2026-07-21 (awaiting deploy)
Restyled (not replaced) the live Database + Oracle to match `UI-UX Designer/meatcode_lean_v1.html`:
- **Database (molecules/experts/companies):** lean `.filterbar` (pill search + live `.fchip` category chips + right sort) + `Data / <Entity>` breadcrumb + `.tbl` card + ghost `⤓ Export (.xlsx)`. Columns: Molecules MOLECULE·CLASS·SOURCES·RELEVANCE(bar from `priority_score`); Experts NAME·AFFILIATION·COUNTRY·H-INDEX(bar, no relevance col); Companies NAME·COUNTRY·WEBSITE. Pagination + Toolbench bookmark kept. Molecules default `Fats`→`All`.
- **Oracle center:** lean centered header + `.oracle-box` + `.answer` card; real SSE sources as coral paper pills (`[id]` kept); follow-ups as "→" chips. Left rail/streaming/Lab Stash/no-scroll all preserved. **No fabricated molecule/expert chips** (honest provenance).
- Verified: 10/10 script blocks parse, both mockups byte-identical, all live wiring intact. **Not deployed — `deploy.command`.**
- ⚠️ Parallel-session hygiene: a concurrent session's *uncommitted* Export/Import WIP was absent (working file was at the 13:19 commit). Multiple Cowork sessions are editing the same mounted files — commit/push between hand-offs to avoid losing WIP.

## Follow-up v12.3 — shipped to the repo 2026-07-21 (awaiting deploy)
- **No page-scroll, centered frames in every tab** (Oracle/Research/Database/Simulate): each scene's `.canvas` is the bounded internal scroller (`min-height:0`+`overflow:auto`) inside the fixed `64px 1fr`/100vh shell; Oracle rebuilt so `#oracleAnswerSlot` is the sole scroller. Page scroll is now structurally impossible — only inner answer/table areas scroll. `.sim-wrap` centered (was left-jammed).
- **Toolbench replaces the search bar:** `.topbar-search` deleted everywhere (in-table molecule search kept); a wrench "Toolbench" button on every topbar opens one drawer with 3 persisted sections — **Saved molecules** (new `mc_saved_molecules_v1` + a bookmark button on each molecules row), **Saved sentences** (`mc_lab_stash_v1`, now via a single-owner `window.MCStash`), **Marked chats** (pinned `mc_oracle_history_v1`). Redundant bottom-left Lab Stash button removed; highlight-to-save unchanged.
- Verified: 10/10 script blocks parse, both mockups byte-identical. **Not deployed — run `deploy.command`.**

## Follow-up v12.2 — shipped to the repo 2026-07-21 (awaiting deploy)
- **Full-screen shell:** app grid `64px 1fr 88px`→`64px 1fr`; the bottom **dock + dev flow-bar removed** (`display:none`), so the platform uses the whole viewport with no page scroll. (Fixed a sync gap: the hide block was in LIVE but missing from v9 — now matched.)
- **Ask button now works for every question** (was stuck-disabled after the first): re-enable moved to `.finally()` + an `input` listener that enables Ask on typed text.
- **Chatbox narrowed** (`rows=2→1`, min-height 64→46px — `rows` was the real lever; no auto-grow JS).
- **Chats + Lab Stash cache**: already exists in `localStorage` (verified solid). `docs/client_cache_design.md` (new) documents it + the key finding — data "disappearing" is the **Safari Private window** (ephemeral localStorage), not a bug; recommends an Export/Import JSON button for durability, accounts deferred.
- Verified: 10/10 script blocks parse, both mockups byte-identical. Deployment confirmed current (commit e8e3e2f). **Not deployed yet — run `deploy.command`.**

## Follow-up v12.1 — shipped to the repo 2026-07-20 (awaiting deploy)
- **Molecules fully categorized (799/799):** `pipeline/categorize_molecules.py` (new) filled every `molecules.category` into a 15-class meat-flavor chemical taxonomy (LLM Haiku for 40 + offline name-heuristic bulk-UPDATE for 748). Distribution is aroma-sensible (Sulfur 210 · Pyrazines 131 · Nitrogen 106 · Furans/Aldehydes 59 … Fats 12), only 2.7% "Other". The Molecules category filter + Fats default are now meaningful. (`Fats` is legitimately small — the corpus is mostly volatiles.)
- **Experts Relevance sort removed** (button + config `defaultSort`→`h_index`); Map's relevance sort + "Top-rated only" filter kept.
- **Fixed-viewport Oracle UX:** app is now a static 100vh shell (only inner regions scroll — long answers no longer stretch the page); left rail is a full-height column with **profile + Lab Stash always visible**; **Oracle is the default landing scene** and the logo routes to it; the ask box is shorter and **clears after each question**. Both mockups verified (10/10 script blocks parse, byte-identical). **Not deployed — run `deploy.command`.**

## Platform batch v12 — shipped to the repo 2026-07-20 (awaiting deploy)
8 UI features (parallel run) in `app/meatcode_mockup.html` + v9: Experts relevance **column** removed; Companies **Website** link column; Molecules table defaults to **Fats** (⚠️ only 10/799 categorized — UI shows "10 of 799" + one-click "show all") and is **paginated 50/page**; Oracle **Lab Stash** (highlight→save snippets, `localStorage` `mc_lab_stash_v1`, panel by profile); Simulate **OAV row + Suggested-next-steps deleted**; Research **Saved Queries deleted**; nav reordered **Oracle·Research·Database·Simulate·Map**; **alarm bell removed** + search widened; Oracle **chat rename** + **answer scrolls in its own pane** (no more whole-page stretch). Backend: `GET /api/molecules` gained `offset` + `meta=1` ({items,total}) — verified live (50/page, total 799, Fats=10). All script blocks parse + byte-identical across both mockups; server `py_compile` clean. **Not deployed yet — run `deploy.command`.** Open decision: LLM-categorize the 784 NULL `molecules.category` so the Fats default is representative.

## Oracle v11 — shipped to the repo 2026-07-20 (awaiting deploy)
Four user-requested Oracle features, built by a 3-agent parallel run:
- **Voice dictation** in the ask box (Web Speech API; button hidden where unsupported) — needs a real-browser test.
- **Save/bookmark icon enlarged** to a 34px target, scoped to the Oracle sidebar only.
- **Sidebar rebuilt as dynamic Pinned-above-History** — asking appends to History, the bookmark promotes a chat to Pinned; persisted in `localStorage` (`mc_oracle_history_v1`, 25/list cap, try/catch throughout). Deliberately client-side: the site is behind ONE shared password, so there is **no per-user identity** to key server-side history to — see `docs/oracle_chat_history_design.md`.
- **No model name shown to users**: "Searching the database and asking Claude…" → **"Digging the MeatCODE database…"**; server error text is now vendor-neutral (real diagnostic kept in Render logs). `POST /api/ask` gained an **additive** `event: status` (`retrieving`/`answering`) so the phase label is honest; fully backward-compatible.
Verified: 10/10 inline script blocks parse in both mockups (byte-identical), server `py_compile` clean, SSE order `status→sources→status→chunk→done`. **Not yet deployed — run `deploy.command`.**
Open decision for Lior + Daniel: whether to add an anonymous server-side question log (no identity) as validation-year evidence.

---

## 📣 Latest team broadcast — see `TEAM_BROADCAST.md` (current as of 2026-08-16)
**Every agent: read [`TEAM_BROADCAST.md`](TEAM_BROADCAST.md)** for the current "what you must know now" plus the
MVP north-star goals. Recent headlines: the 2026-08-16 Oracle capability demos + live `GET /api/corpus` filter
+ first-class `#analytics` scene, and the Maillard-simulator architecture (mock mode, flag-gated). **The #1
risks remain B1 (deploy the backlog) + B2 (quarantine write-back).**

---

## Where we are
**MVP push (set 2026-07-22):** a credible, source-backed prototype — **internal demo end of August 2026**,
external **P1 expert validation mid-September**. The bar is `docs/MeatCODE_MVP_Definition_and_User_Journeys.md`;
open deliverables (8 lanes · action items · 2 blocking gaps, with owners) live in `MVP_BOARD.md`. Journey
status and the P0 spine are in the "🎯 MVP alignment" section above.
**The two critical-path blockers (unchanged):** **B1 — deploy the built backlog** (a month of verified work,
v12.1 → the 2026-08-16 demos, is committed but NOT live) and **B2 — close the quarantine → `relevance_llm`
write-back** (Daniel-rejected sources are still retrievable). Nothing else is demoable to reviewers until B1
lands. (The underlying GFI roadmap still runs in phases to Mar 2027; the MVP is the near-term focus.)

## Done
- **Data-audit loop — BUILT + VERIFIED (2026-07-07, parallel team):** recurring every-2-days source
  authentication. `pipeline/audit_sources.py` (Data Engineer) selects 20 sources by dynamic priority
  (importance × staleness × uncertainty), pulls each one's info + tags + connected taxonomy queries, and
  writes verdicts to the new `source_audits` table (migration `0003`, **applied live to Neon**) + a dated
  `docs/audits/` report. `pipeline/audit_judge.py` (Algorithm Expert) = Haiku judge (tag/relevance/quality
  → keep|review|quarantine, safe fallback, never crashes the batch) + `update_weights` self-reweighting.
  `docs/data_audit_loop.md` (Advisory) = design of record; `analysis/audit_eval.md` = gold-set validation
  method. Verified end-to-end vs live Neon (150-candidate pull, DB write path OK, table left clean).
  Registered as a scheduled task (`0 9 */2 * *`) running `--n 20`. Cost ≈20 Haiku judgements/run (cents/mo).
  Directly targets the corpus-quality risk (40% tagged, 202 flagged <40) + the Asana "validate source
  quality" task. NOTE: `audit_sources.py` was made self-sufficient (direct psycopg2 fallback) because the
  local `db/connect.py` **source** is missing (only `.pyc` survived a sync) — do a `git pull` on the Mac.
  Next: hand-label `analysis/audit_gold.csv` (30–50) to measure quarantine precision before enabling
  auto-apply; wire quarantines into the dashboard Review Queue tab.
- **Database section + map upgrade shipped (2026-07-07, parallel team — Data Eng + UI):** Backend
  (`server/meatcode_server.py`) added read-only `GET /api/molecules`, `/api/sources`, `/api/companies`,
  `/api/db-facets` (SELECT-only). Frontend (`app/meatcode_mockup.html`): IA made more minimal — **Database**
  promoted to a top-level domain, **Toolbench moved inside Research**; new `#database` scene with 4 tabs
  (Molecules/Experts/Companies/Sources), live filter/sort, row-detail modal, and **client-side XLSX export**
  (SheetJS). Map enlarged, defaults to **top-15-by-relevance** experts, country-click expands that area,
  dot→short profile with "View full profile" → routes into the Database. Verified end-to-end (endpoints
  return live Neon rows; mockup serves 268 KB; all 5 inline scripts pass `node --check`). ⚠️ TWO DATA GAPS:
  (1) **Companies tab — SEEDED (2026-07-07)** — `organizations` was empty; now backfilled with 37 curated
  orgs (29 companies + 8 NGOs) via `db/migrations/0004_seed_organizations.sql` (applied live); `/api/companies`
  returns them, filterable by country. (`experts.org_type` still NULL — expert↔org linkage is a separate optional enrichment.)
- **Per-source tag columns added (2026-07-07, `0005`):** `sources` gained `pathway`, `method`, `sensory_descriptor`, `matrix`, `compound_class` (`TEXT[]`) + `study_type`, `main_claim` (`TEXT`) — all NULL, to be filled later by an LLM extraction/curation pass. ("Min Compound class" read as Main Compound class.)
- **Relational tagging system live (2026-07-08, `0006`):** unified `tags(category, name, slug)` + `source_tags(source_id, tag_id)` junction for the 5 multi-valued tags (pathway/method/sensory_descriptor/matrix/compound_class); `study_type`+`main_claim` stay columns. `pipeline/promote_tags.py` (re-runnable) promotes the flat `sources.*` arrays → **571 tags / 3,457 links across 748 sources** (all 818 tagged 2026-07-08). Junctions kept: `source_topics` + `source_molecules` + new `source_tags`; empty legacy junctions (source_reactions/methods/sensory/product_contexts) superseded (left as legacy). How-to-query + retrieval guide: `docs/tagging_relational_guide.md`. **Tagging complete: 818/818** (`tag_sources.py` gained `--workers` concurrency and was run from the sandbox — Lior's local PyCharm run failed on Python-3.9 `psycopg2` missing). ⚠️ **Oracle `/api/ask` still sends `sources: []`** (no live retrieval); `search_vec` populated but unwired — wiring tag+FTS retrieval is the concrete next step. (2) **Sources `sort=citations` surfaces off-topic
  papers** (raw citations favor off-domain reviews) — default the Sources tab to `priority_score`/relevance.
  Data-entry (write-back) intentionally deferred (unsafe unauthenticated writes); browser click-test pending.
- **Render deploy LIVE + Database-tab same-origin fix (2026-07-07):** `meatcode-oracle.onrender.com` is
  running the real server (keys set, `/api/health` OK) — first live public URL for the platform:
  `https://meatcode-oracle.onrender.com/app/meatcode_mockup.html`. Hardened the bare root (`/` no longer
  directory-lists the repo — 302s to the mockup; dotfiles/`.git`/`.command`/`.env` blocked). Same day, fixed
  a same-origin bug that showed Database/Experts/Companies as "offline" on the deployed site: an
  `API_BASE === ''` (same-origin) guard was falsy and silently fell back to the visitor's own `localhost`;
  fixed in 3 places in `app/meatcode_mockup.html`. Verified: those tabs now load live Neon data on the
  deployed URL, not just on localhost.
- **Repo established** (`Bokipr0/meatCODE`) as the single source of truth; three-homes model adopted
  (Git = code/docs, Neon = data, Asana = tasks). iCloud retired as shared memory.
- **Pipeline ↔ Layer C+E wired**: typed extraction (Layer C) + SQLite store (Layer E), `--mock` flag,
  cache check before Claude calls, run logging. Toggle via `USE_LAYER_C` / `USE_LAYER_E`.
- **3-tier relevance filtration**: Very (≥80%) / Mid (60–80%) / Little (<60%).
- **Streamlit dashboard** (6 tabs: Overview, Sources & Relevance, Molecules, Review Queue, Run History,
  Pipeline Controls).
- **Expert network map v3**: co-authorship lines, connection badges, network stats.
- **Single backend** (`server/meatcode_server.py`): `reaktzia-mvp/` was deleted 2026-07-05 — one stdlib
  server now serves the mockup + assets, the Oracle (`POST /api/ask`, SSE), and the Neon-backed
  expert/paper endpoints. _(Corrected 2026-07-05, advisory: this file previously listed "two backends".)_
- **Oracle live-demo wired**: `meatcode_server.py` serves the repo root so `app/meatcode_mockup.html` +
  assets load; model → `claude-sonnet-4-6`; `.env` read from repo root. `run_oracle.command` (double-click)
  starts the server and opens the mockup. Verified: compiles cleanly + SSE contract matches the mockup
  (`POST /api/ask` → `sources/chunk/done`, payload `{question}`). Pending only Lior adding
  `ANTHROPIC_API_KEY` to `meatCODE/.env` and running it.
- **Postgres schema** migrated (literature, molecules, experts, protocols, outputs — one schema).
- **Dimensions.ai ingester** added to the pipeline.
- **`docs/DATA_DICTIONARY.md`** (column-level schema map) and **`db/migrations/`** (forward-only migration convention) added.
- **Neon wiring:** `db/connect.py` shared accessor for all agents; `reaktzia-mvp/server.py` now also reads `.env` from the repo root, so a single `meatCODE/.env` powers both the server and agents. Live connection verified 2026-06-30.
- **FTS applied live:** `db/migrations/0001_sources_fts_search_vec.sql` run against Neon — `sources.search_vec` was missing (Oracle retrieval would have errored); now populated 496/496 + GIN index + auto-refresh trigger. Ranked retrieval confirmed working.
- **Taxonomy = governing bible:** `db/taxonomy/keywords_topics.json` (91 keywords, 5 branches) is the single source of truth. `db/taxonomy.py` is the one loader every script imports (no hardcoded topic lists); `pipeline/sync_taxonomy.py` upserts it into the `topics` table (synced live — 91 updated, 112 rows). `pipeline/openalex_ingest.py` now defaults its queries from the taxonomy and tags each new source to canonical topics via `source_topics`. Rule documented in CLAUDE.md.
- **Corpus expanded 496 → 828 sources (+332)** via `openalex_ingest.py` (now multi-source; **Europe PMC** default since OpenAlex full-text search was returning 503, OpenAlex selectable when healthy). All from 75 HIGH-priority taxonomy queries, deduped by DOI/provider-id, all citable (`search_vec`), all tagged to canonical branches (analytics 136, flavor_ingredients 67, meat_science 52, meat_analogs 43, flavor_chemistry 34). Next options: deeper pass (`--per-topic 15`) + MED topics toward 1,000; back-tag the original 496 to the taxonomy for uniform sorting.
- **Quality + priority scoring live (2026-07-01):** migration `0002_source_scoring.sql` added `priority_score`, `is_review`, `relevance_llm`. `pipeline/score_priority.py` = deterministic composite (relevance proxy · venue tier · review-type · citations/year · recency · taxonomy-tagged) + dedupe (removed 10 dupes → 818). `pipeline/score_relevance.py` = LLM gate (Haiku) scoring all 818 for meaty-process-flavor relevance 0-100; `priority_score` blends 60% LLM + 40% deterministic. Result: 45 sources ≥80, and **202 flagged <40 (keyword-matched but off-topic — nutrition/contaminants/health) = review/quarantine shortlist.** Use: rank hub/Oracle by `priority_score DESC`; Oracle should filter `relevance_llm >= 60` so it never cites off-topic papers. Tunable weights at top of score_priority.py.
- **Expert map now live-data-backed (2026-07-01):** `reaktzia-mvp` gained `GET /api/experts` (ranked, curated) + `GET /api/experts/{id}`; verified over HTTP. `app/meatcode_mockup.html` fetches them on load, replaces the demo `RESEARCHERS` in place (globe + list + detail), ranks by real `relevance_score`, falls back to demo data if the server is offline. Surfaces the **374 curated experts** (relevance-scored), not all 3,129 raw authors. Caveats: co-authorship edges cleared (`expert_relations` empty — no fake links); globe uses country→centroid coords w/ jitter (country data sparse).
- **`reaktzia-mvp/` deleted; `server/meatcode_server.py` is now the SOLE backend (2026-07-05).** It serves the repo (mockup + assets), the Oracle (`POST /api/ask`, SSE), and reads Neon for `GET /api/experts`, `/api/experts/{id}`, `/api/papers/{id}` (psycopg2 + `DATABASE_URL` from `.env`; degrades to 503→demo data if DB missing). `run_oracle.command` double-click starts it on :8000 and opens `app/meatcode_mockup.html` → interactive live expert map + Oracle. Verified end-to-end over HTTP.
- **Expert-map FILTERS shipped (2026-07-05, parallel team run — Data Eng + UI Designer):** `GET /api/experts` now accepts `q` / `country` / `sort`(relevance|h_index|papers) / `min_relevance` / `limit`; new `GET /api/expert-facets` returns country counts. The mockup's Map scene gained a `#mcFilterBar` (search, country select, sort buttons, "Top-rated only" toggle, reset, live count + loading/empty/error states) wired to those endpoints, reusing `window.mcApplyExperts` to re-render list+globe. Both sides verified (server live vs Neon; mockup `node --check` + HTTP load); **browser click-test still pending**. Known data issue: `experts.country` mixes ISO codes and full names → fragmented country facets; normalization pass recommended.
- **First white-space map (2026-07-05, parallel team run — Data Eng + Advisory):** `analysis/white_space_analysis.py` + `analysis/white_space_data.md` (empirical: 329/818 sources tagged; meat_analogs thinnest at 14% high-rel; **5 HIGH-priority topics with 0 tagged sources**) and `docs/white_space_map.md` (strategic map + ranked 10 research questions + 3 WUR quick-wins; gaps framed as hypotheses). The two AGREE — analog/plant-chemistry is the biggest gap (thiamine/sulfur route in plant bases, Maillard×lipid cross-talk, a_w effects on 2-AP/furanthiols, mechanism-first precursor design). ⚠️ **Provisional**: only ~40% of sources are tagged in `source_topics` — back-tag the 489 legacy sources before treating gaps as confirmed; molecules 784/799 uncategorized; claims only 45. Next: back-tag + re-rank, then Daniel sign-off.
- **New mockup** (`app/meatcode_mockup.html`, Jun 30) adds a Protocol Library and an aroma Prediction
  surface on top of Map / Oracle / Research.
- **Art-direction pass v8** (`UI-UX Designer/MeatCODE_mockup_v8_UIUX-polish.html`): teal-consistency
  fixes (avatar / bubbles / globe), emoji→SVG icons, personas realigned to the 4 real audiences,
  dashboard now fronts all 5 domains, Simulate marked *Preview*, molecular names monospaced.
  Candidate — awaiting Lior's approval to promote to `app/meatcode_mockup.html`. See `UI-UX Designer/DESIGN_NOTES_v8.md`.
- **Agent-team platform — STANDALONE Claude-Artifact build (2026-07-05):** `app/agent_team_artifact.html`
  is a single self-contained file (inline CSS/JS, no external requests, `localStorage` state) with the whole
  platform — pick/edit/add agents, multi-select, one goal, one-click **parallel** run, per-agent progress,
  Project Coordinator broadcast, runs history, activity feed. Agents run via the Claude Artifact runtime
  `window.claude.complete()`; outside an artifact it falls back to a clearly-labelled **Demo mode**. To use:
  paste into a Claude.ai conversation as an Artifact — no server. Verified live in a headless browser (demo).
  This is the standalone deliverable Lior asked for (the pinned artifact runs sandboxed = **Demo mode only**;
  it cannot reach Claude or Neon — live runs would need a hosted backend).
  **Published to claude.ai artifacts (2026-07-05):** https://claude.ai/code/artifact/39bb2bad-9d15-4655-8c12-097e261401b0
  (default-private, in Lior's pinned area; source of truth stays `app/agent_team_artifact.html` — re-publish from there on changes).
- **Server-wired agent dashboard REMOVED (2026-07-05):** the on-prem control panel (`app/agent_dashboard.html`
  + `server/agents.py` + the `/agents` page and `/api/agents`, `/api/team/*`, `/api/updates` routes) was
  deleted from `meatcode_server.py` at Lior's request. The server is back to Oracle + expert map + templates.
  Verified after removal: `/api/health`, `/templates/`, and `/api/experts` (live Neon) all still work; every
  agent route now 404s. `ThreadingHTTPServer` and the `pg_rows` connection-leak fix were kept (both are
  general server improvements, not agent-specific). The standalone artifact above is untouched.
- **Claude Design templates deployable (2026-07-05):** `app/templates/` is served by the sole backend
  `server/meatcode_server.py` — `/templates/…` pretty-URL rewrite (bare `/templates/` = gallery) plus
  `GET /api/templates` (self-populating listing) and `GET /api/papers/recent`. Any exported Design `.html`
  dropped in gains the same live Claude+Neon access as the mockup by including
  `<script src="meatcode-api.js"></script>` — the connector wraps `/api/ask` (SSE) + `health/paper/recentPapers`
  and adds zero-JS `data-mc-*` auto-wiring. Launch via `run_oracle.command`; gallery at
  `http://localhost:8000/templates/`. Smoke-tested live (health/templates/recent/gallery all serve; recent
  returned real Neon papers). See `app/templates/README.md` + `example-oracle.html`/`oracle-demo.html`.
  (The earlier `reaktzia-mvp` static-mount version of this was lost when that folder was deleted; refolded here.)
- **New screen designs handed off (2026-07-05, Claude Design session):** Home, Community Map,
  Food Oracle (empty/ask state screenshotted; answered + loading + modal states present in source),
  and Research phase picker — high-fidelity, on the MeatCODE Design System tokens. Packaged at
  `UI-UX Designer/design_handoffs/2026-07-05_home-map-oracle-research/` (README + screenshots +
  annotated source). These are the Claude Design templates the `app/templates/` serving work targets.
  Awaiting Lior's go on build target (deploy-as-served-HTML wired to Claude/Neon vs. Next.js rebuild),
  same review gate as the v8 polish pass.
- **Research screenflow design (2026-07-05, parallel UI/UX team run):** two specialists on disjoint files —
  `UI-UX Designer/RESEARCH_SCREENFLOW_SPEC.md` (IA/wireframe spec: Oracle as connective tissue unifying
  Literature + Molecular + Expert + RAG into ONE entity graph; Research becomes the hub, Map/Oracle become
  full-screen views over one entity model; 3 cross-jumping journeys; 5 annotated wireframes on the 4-region
  shell; component inventory; grounded in real corpus counts + honest empty-states) and
  `UI-UX Designer/research_screenflow_prototype.html` (self-contained interactive prototype, 5 scenes —
  Workspace / Oracle answer / Molecule / Paper / Expert — linked by color-coded clickable entity chips +
  breadcrumb; teal v8 tokens + 4-region shell; representative hardcoded data). Both are review candidates in
  `UI-UX Designer/`. Spec flags one gap: molecule API endpoints (`/api/molecules…`) don't exist yet — data-eng follow-up.

## In flight
- **Grounded retrieval — SHIPPED (2026-07-08 → 2026-08-15).** `POST /api/ask` now retrieves from the corpus
  (`sources.search_vec` FTS, gated to `relevance_llm >= 60`, with an AND→OR fallback for the
  `websearch_to_tsquery` 0-result problem), grounds the answer in only those sources, cites real
  `sources.id`, and refuses ("the corpus doesn't cover this") rather than fall back to open/training
  knowledge. It also gained the additive `event: status` (retrieving/answering) and `event: consensus`
  (agree/oppose/neutral per source). A closed-corpus RAG eval **baseline** is on record
  (`analysis/rag_eval/`: groundedness 3.4 · cite-acc 4.8 · coverage 4.1 /10 — zero invented citations, but
  depth still largely uncited general knowledge). **Still open (Algorithm/Data):** the gold-set benchmark vs
  GPT/Claude/Perplexity (the only proof of "benchmark-competitive"), reranking / pgvector-hybrid, and closing
  the quarantine write-back (B2). Design of record: `docs/DECISION_grounded_answers_and_relevance.md`,
  `docs/daniel_review_workflow.md`.
- **v9 mockup — v8 polish on the newer canonical (2026-07-08, art-director):** `UI-UX Designer/MeatCODE_mockup_v9.html`
  = the deployed `app/meatcode_mockup.html` (Database scene + Simulate engine + Toolbench-in-Research + Oracle
  history) with the v8 polish forward-ported (teal avatar, SVG bell, 4-audience personas, dashboard
  accents/stat-strip fronting all 5 domains, teal globe/bubbles). Verified (balanced markup, 5 scripts
  `node --check` OK), not browser-rendered. Review candidate — promote → `app/meatcode_mockup.html` + redeploy if approved.
- **Lean v1 mockup — 4-category funnel IA (2026-07-07, art-director):** `UI-UX Designer/meatcode_lean_v1.html`
  — a less-busy alternative collapsing the 5 domains into **Home / Oracle / Data / Map**, each a
  chooser→refine→detail funnel; single top nav (dock retired); Data consolidates papers/molecules/protocols/
  pathways; Simulate + Prediction out of primary nav. 7 scenes, verified (balanced markup, JS `node --check`
  OK), not yet browser-rendered. The rich canonical `app/meatcode_mockup.html` stays the north-star. Review
  candidate — awaiting Lior's call on Data scope + Simulate handling.
- Repo scaffold first push (this session). Pending local copy of two iCloud-only files
  (`analysis/streamlit_dashboard.py`, `app/expert_network_map.html`) — see Open items.
- Phase 0 closeout items: **tagging taxonomy v0.1** → drafted `docs/TAGGING_TAXONOMY_v0.1.md` (7 faceted
  axes anchored on existing topics + schema ENUMs; awaiting Lior's topics `.md` + sensory-list confirm).
  **Hub architecture** → drafted `docs/HUB_ARCHITECTURE_v0.1.md` (tight 4-surface MVP: Oracle/Literature/
  Expert/Molecular; sitemap, data model, journeys, tool stack). Both awaiting Daniel sign-off. First
  mini-demo asset = the live Oracle (`run_oracle.command`), pending Lior's `.env` key.

## Next (highest leverage first) — the P0 spine for the 31 Aug MVP
Full board with owners/status in `MVP_BOARD.md`. In order:
1. **B1 · Deploy the backlog** (Lior) — `deploy-dev.command` → verify staging → `promote-to-prod.command`.
   A month of committed, verified work is invisible to reviewers until this lands. **[critical path]**
2. **B2 · Close the quarantine → `relevance_llm` write-back** (Data) — Daniel-rejected sources must actually
   drop out of Oracle retrieval, not just sit in `source_audits`. **[critical path]**
3. **Benchmark harness** (Algorithm) — 30–50 expert-authored gold questions, MeatCODE vs GPT/Claude/Perplexity,
   blind-rated. The only proof of criterion 1 ("benchmark-competitive"). Then reranking → pgvector hybrid.
4. **Corpus trust** (Data) — back-tag the remaining untagged sources (~252 left) + run the retrievability
   count, so Research and the Oracle count the same governed corpus.
5. **GC-MS preview + `/api/protocols`** (Full-Stack + Data) — scaffold the fingerprint / by-cut preview on
   clearly-labelled reference data (decision 2026-07-23: preview, not a live engine), pending the
   reference-data-source decision.
6. **UI/UX** — lock ONE design system, add the J3 knowledge-graph view, reframe Research into a J4 planning
   flow, and label J2 / J4 / Simulate as honest previews.

## Decisions (most recent first)
- **2026-07-23** — **GC-MS / molecular tool ships as an honest PREVIEW** for the MVP — fingerprint + by-cut
  comparison on clearly-labelled reference data, not a live analytical engine. Resolves the long-open
  "GC-MS: P0 vs preview?" question. Open sub-decision: reference-profile source (WUR / literature-mined /
  synthetic-and-labelled). See `MVP_BOARD.md`.
- **2026-07-23** — **Deploy is a split dev→prod flow.** `deploy.command` and `sync_meatcode.command` are
  retired; use the `Release Center/` scripts: `deploy-dev.command` (→ private staging) then
  `promote-to-prod.command` (→ public site), with `rollback-prod.command` to undo.
- **2026-07-22** — **MVP definition + 5 user journeys adopted** as the bar (internal demo end-Aug, P1
  validation mid-Sept). Open deliverables tracked in `MVP_BOARD.md`; the P0 spine leads with B1 (deploy) +
  B2 (quarantine write-back). See `docs/MeatCODE_MVP_Definition_and_User_Journeys.md` + `docs/MVP_ALIGNMENT.md`.
- **2026-07-08** — Grounding contract adopted for the Oracle: it may answer ONLY from retrieved sources
  that are both citable (`search_vec` populated) and score `relevance_llm >= 60`; it must cite what it
  uses and refuse ("the corpus doesn't cover this") rather than fall back to open/training knowledge. This
  is the project's front-line mitigation for the AI-reliability/hallucination risk. The recurring audit
  loop + Daniel's xlsx sign-off is the relevance gate that keeps that contract trustworthy — an
  ungoverned corpus would just mean confidently-cited garbage. See
  `docs/DECISION_grounded_answers_and_relevance.md` + `docs/daniel_review_workflow.md`.
- **2026-06-30** — Design deliverables live in `meatCODE/UI-UX Designer/`. Product brand is unified on
  GFI seaweed-teal (wine/pomegranate retired). v8 polish is a review candidate; promoting it to the
  canonical `app/meatcode_mockup.html` needs Lior's go.
- **2026-06-30** — Canonical repo is a fresh `Bokipr0/meatCODE` (not the old `Airtable-rag`), to shed
  Airtable-migration baggage. Architecture = three homes: Git (code/docs) · Neon (data) · Asana (tasks).
  A single `PROJECT_STATE.md` is the cross-agent technical-status handoff.
- **2026-06-30** — Canonical local working tree for ALL agents is
  `/Users/lior/Documents/Claude/Projects/Claude Database/meatCODE` (already mounted into every cowork
  session). All agents read/edit/commit/push here; never edit MeatCODE files in the parent folder or iCloud.

## Open items / risks
- **B1 — the built backlog is not deployed.** A month of verified work (v12.1 → the 2026-08-16 Oracle demos)
  is committed but not live; reviewers see none of it until `deploy-dev` → `promote-to-prod`. **[critical path]**
- **B2 — quarantine write-back gap.** Confirmed quarantines write only to `source_audits`, NOT to
  `sources.relevance_llm`, so a source Daniel rejects is still retrievable and citable by the Oracle. Close
  before any external / WUR demo. **[critical path]**
- **Corpus governance undercuts "benchmark-competitive":** ~818 sources (790 citable), but only **~39% pass
  the `relevance_llm >= 60` gate**, ~252 still untagged, and molecules / experts are thinly enriched
  (chemistry fields NULL until a curation source is chosen — don't invent values). The Simulate / Prediction
  and GC-MS surfaces imply models the data can't yet back — keep them **labelled synthetic / preview**, framed
  as hypothesis-generation, never as authority or chemistry.
- **`/api/corpus` counts are currently UNGATED** (open decision #9 in `MVP_BOARD.md`): Data recommends applying
  the Oracle's `relevance_llm >= 60` gate so Research and the Oracle count the same corpus; Full-Stack shipped
  it ungated. One-line SQL change — awaiting Lior's call.
- **Data reality (per the AI-Review snapshots):** ingestion is clean but enrichment / scoring is largely
  unwritten (Sources `composite_score = 0`, tags 26–74% filled; Experts name + affiliation only; Molecules no
  structure yet). Paper ingestion is blocked (no Dimensions creds / ingester).
- **Neon auto-sleep** bites concurrent multi-agent access; keep warm or front with `meatcode_server.py`.
- **Parallel-session hygiene:** multiple Cowork sessions edit the same mounted files — commit / push (or hand
  off through the Coordinator) between sessions to avoid losing uncommitted WIP.


## Archived local-only entries preserved during reconciliation

These entries predate the verified publication above; their original status statements are historical.

## 2026-10-29 · PostHog and live research dashboard — local code, configured accounts

- **Native dashboard exists:** https://eu.posthog.com/project/325792/dashboard/1066277 (private MeatCODE Live Testing), six validated saved insights. EU project325792, latest official vendored posthog-js1.442.0, public runtime settings saved to original prod and dev Render services with merge-only updates. No app deployment was triggered.
- **Local dashboard/API ready:** /research-dashboard, three-second refresh over real Neon; admin-only data beyond shared site password, local loopback cockpit exception, no analytics SDK on admin page, no-store/read-only/bounded SQL and hash session labels. Hosted RESEARCH_ADMIN_TOKEN has not been generated/configured; hosted private reads remain closed.
- **Data migration live:** forward0017 applied DEV then PROD for fresh explicit2026-10-29 consent; historical consents remain unchanged. Five private research tables/scientific schema preserved. Backend45-test production suite passed; client privacy/dashboard fixtures passed. Independent actual local HTTP→dev Neon capture/feed/deletion/late-write410/cross-origin403/cleanup passed. Provider fixture tests are not delivery evidence.
- **Clarity exact cause:** both hosted services still run6394c039749a; that source lacks wrapper, routes and research flag. October28 manual redeploy reused older source. Public tag200 is reachable only, not installed/recording. Publish reconciled source; waiting does not install code.
- **Oracle status caution:** invalid-key logs were Oct28 at12:39 UTC; production manual deploy at16:36 UTC happened later. Latest model success remains unverified; do not present old401 as a fresh failure.
- **Real SDK delivery QA:** one consented local dev session sent session.started + scene.viewed to EU ingestion; two HTTP200 responses, zero page errors, Clarity blocked, no model/private content or Neon fixture. QA-only automation-detection override; production SDK unchanged. Forced dashboard refresh now confirms one session.started event; hostedcapture remains unverified.
- **Publication:** combined Oct29 package under platform_docs/user_research_2026-10-29 preserves newer remote Science/Ecosystem/guided Oracle and all previous research/UI guards; clean patch reapplication matches bytes. Local checkout is stale; avoid wholesale publish. ROLES/CLAUDE/team skill reserve Git and publication for Lior. Current guide: platform_docs/POSTHOG_LIVE_TESTING.md. No model call, private-key copy or code publication by agents.


_Last updated: 2026-10-28 15:58 UTC · Codex / Coordinator · isolated user research schema live; Clarity code local; production credential rejected._

> Living technical status: **what's built, what's live, what's broken.** Short on purpose.
> Tasks and priorities → Asana (mirrored in `platform_docs/ASANA_SNAPSHOT.md`). History → `AGENT_UPDATE_LOG.md`.
> Decisions and why → `platform_docs/DECISIONS.md`. People → `platform_docs/PEOPLE.md`.


## How this file stays true

| Claim type | Verified against | Re-verified by |
|---|---|---|
| What's live on production | `https://meatcode-oracle.onrender.com/api/version` (commit) vs git tags | `SYSTEM_SNAPSHOT.md` → "What is live right now" |
| What's on dev only | `origin/main..dev` commit list | same |
| Data numbers | live Neon, both branches | `SYSTEM_SNAPSHOT.md` |
| Task status | Asana project 1215201551726181 | `ASANA_SNAPSHOT.md` (daily sync) |

Status key: ✅ **live on prod** · 🟡 **on dev only** (committed, not promoted) · 🚩 **on prod but flag OFF** · 📄 **in repo, not committed** · ❌ **open/broken**

---


## Current verification — 2026-10-28

- **Original production Oracle still rejects its configured key.** Fresh28 October12:39 UTC guided-decision/answer logs return 401 invalid x-api-key. Production/dev use the same 6394c039749a and model, with separate environment credentials. User confirmed changing dev only. A valid key must be saved/deployed on original MeatCODE srv-d96ftplaeets73da7vng and tested with a real signed-in answer. Presence in health is not model access. Source now makes Render environment authoritative over dotenv and labels health configuration-only; unpublished, no credential changed.
- **Research storage is live:** additive migration0016 created isolated user_research schema on both Neon branches (five tables, 12 indexes, no PUBLIC grants), preserving scientific tables. Rollback tests and independent schema verification passed; all research/test rows are zero after cleanup.
- **Clarity integration is local, not hosted:** supplied project z4upnrbddu; explicit opt-in, whole-body masking, advertising denied, metadata-only events, submitted first-party feedback and deletion controls. No prompts/answers/attachments/account identities in events. Existing scientific download excludes research data; static private exports blocked. Actual local HTTP→dev Neon persistence, deduplication, deletion and late-write rejection verified. Local server restarted.
- **Operations and limits:** private JSONL export, manual90-day cleanup and server-token dashboard aggregate import provided. No scheduler or real Microsoft export/recording test; no token configured. Shared Clarity project aggregates cover both domains; they are not production-filtered records or raw replay copies. Feedback is separate from scientific evidence/model training.
- **Publication package:** platform_docs/user_research_2026-10-28/README.md and USER_RESEARCH_CLARITY.md. Combined current-main patch preserves newer Science/Ecosystem/guided Oracle and prior Oct27 fixes. Reconcile stale checkout; Lior publishes through Release Center. No Git/commit/deploy or key mutation by agents.


## Current verification — 2026-10-27

**2026-10-28 clarification:** Lior confirmed the service updated was **dev-meatCODE** at meatcode.onrender.com. This resolves the service-identity question; it does not establish that original production received the key change. Render still returns original production's latest deploy as dep-dbg8rgd9fdbs73d4bnj0 (2026-10-27 11:41:48UTC), with no newer deploy as of this check. Direct repair to original **MeatCODE**, srv-d96ftplaeets73da7vng, at meatcode-oracle.onrender.com: set a valid ANTHROPIC_API_KEY through Render, save/deploy, then verify an authenticated Oracle answer. No key read/copied/changed or deployment triggered by agent.

**Dev follow-up:** user-observed staging answer is supported by11:53UTC request/generated-answer follow-up logs; same commit/model as production. Credential/config difference is the current lead. User says already deployed; no newer original-production deployment returned after12:41Zurich, so service identity is being clarified.

- **Production build is live; Oracle answers are broken.** Original MeatCODE `srv-d96ftplaeets73da7vng` at meatcode-oracle.onrender.com runs main/`6394c039749a`, model `claude-sonnet-4-6`. User's updated-key manual deployment `dep-dbg8rgd9fdbs73d4bnj0` went live11:41:48UTC. Signed-in test then failed; matching guided-decision/answer logs at11:43:09/13UTC show **401 authentication_error invalid x-api-key** on the new instance. Fresh valid key + deployed environment + successful actual request still needed. Health only checks configured strings, not model authentication or DB connectivity.
- **Local changes ready, not published:** Simulate's three requested sidebar sections removed; Analytics nav follows the canonical Analytics zone switch (explicit OFF overrides legacy ON); Release Center distinguishes saved settings from observed production build/switch state. Local server restarted with the changes at localhost:8000. Analytics remains a labelled demo/illustrative workspace.
- **Publication requires reconciliation:** remote main has newer Science/Ecosystem/guided Oracle code absent from this checkout. Main-safe narrow patches, visual proof and verification: `platform_docs/release_fixes_2026-10-27/README.md`. Both patches applied together and syntax checks passed against inspected remote snapshots. Do not publish the stale local checkout wholesale. Lior owns normal dev→staging→production publication.
- **Separate Yochai resource:** `meatcode-oracle-0o99.onrender.com` remains a distinct missing-ANTHROPIC_API_KEY startup failure; do not confuse it with original production's rejected key. Local Oracle key also returned401; local retrieval itself returned sources.

The following older deployment/feature tables are historical snapshots; they do not establish today's live commit, key validity or feature visibility. Asana remains authoritative for task priorities.


## 1. Historical production baseline — verified 2026-10-11

At that historical check, production ran **`prod-20260921-1717`** (commit `c563d16`), started **2026-09-21**, model `claude-sonnet-4-6`, password gate on. `/api/health` → db ok, key present.

| Capability | Status | Note |
|---|---|---|
| Grounded Oracle chat (multi-turn, SSE, real citations, consensus event, attach + dictation) | ✅ | Retrieval: Postgres FTS, `relevance_llm ≥ 60` gate. Prompt answers uncited gaps from general knowledge (decision 2026-07-20). |
| Research, Database (molecules · experts · companies), Map, molecule/protocol detail pages | ✅ | |
| Analytics scene, Oracle v11 design | ✅ | the only two flags ON in prod |
| `/api/corpus`, `/api/compare`, `/api/molecules/{id}`, `/api/reaction-network` | ✅ | code on prod |
| `/api/backup` (repo zip), `/api/data-backup` (full Neon data) | ✅ | behind the site password; **no button on prod** (flag `backup_center` OFF) |
| Maillard simulator (`/api/simulate`) | 🚩 | mock mode, flag `maillard_sim` OFF → 404 on prod. Real simulator needs a `runtime: docker` Render service (not created). |
| Research reaction-network wizard · Analytics bring-your-own-data workspace · Compare · KG explorer · Fingerprint · Dev Area · Versions | 🚩 | built and on prod, hidden behind flags (dev ON / prod OFF) |
| Migrations 0011–0014 (molecule properties, drops) | ✅ | applied to both Neon branches; code on prod |

**Correction to every older doc:** "B1 — deploy the backlog" (the critical path through August) is **done**. Promotions on 2026-08-31 and 2026-09-21 shipped it. Entries in the archive marked "awaiting deploy-dev" up to 2026-09-21 are live.


## 2. Historical dev-only snapshot — recheck before promotion 🟡

| Commit | Date | What |
|---|---|---|
| `4635fa9` | 2026-09-21 | **Backups** topbar button (flag `backup_center`) |
| `881f3a1` | 2026-10-05 | **Papers browser** — browse/filter/export all 818 papers, Unpaywall open-access links (flag `papers_browser`) · `platform_docs/RAG_BUILD_VS_BUY.md` |

Both are flag-gated, so promoting changes nothing visible on prod until a flag's `prod` is flipped.


## 3. In the repo, not yet committed 📄

_2026-10-26 · Advisory: simplified adaptive architecture to nine objects/two flows in
`platform_docs/diagrams/meatcode-adaptive-simple.svg` (PNG preview), with matching one-page
`platform_docs/ADAPTIVE_ORACLE_SIMPLE.pdf` and editable Markdown. Supersedes the expanded visual
for review; earlier files preserved. Design only._

_2026-10-26 · Codex / Advisory: added editable adaptive-memory architecture SVG/PNG under
`platform_docs/diagrams/meatcode-adaptive-architecture.*` and verified one-page
`platform_docs/ADAPTIVE_ORACLE_ONE_PAGE.pdf` with editable Markdown source. Proposed user-scoped
SQL memory/optional vector lookup remains separate from scientific evidence. Documentation only._

_2026-10-26 12:57 UTC · Codex / Advisory: Render now connected. Failed resource is separate
`meatcode-oracle` / srv-dbf5eb5g1s2s73ei0td0 at meatcode-oracle-0o99.onrender.com (main,
Starter, Oregon). Original production is MeatCODE at meatcode-oracle.onrender.com and is live
on 6394c039749a. New resource build passes; startup exits1 because ANTHROPIC_API_KEY is not set.
Reuse this resource for Yochai after key/database/site-gate provisioning; no new server needed.
It still follows main, so an independent branch/env track remains to configure consistently with
its Blueprint. Diagnosis doc updated; no deployment/settings/secret changes made._

_2026-10-26 12:45 UTC · Codex / Advisory: added `platform_docs/ARCHITECTURE_EXPANDED_VALIDATION.md`,
working design v0.1 expanding Lior’s clean-arrows map. Records user-described local-PC Qwen M1,
separates M2 model from human review and deterministic checks, and specifies proposed candidate
contracts, supervised-learning loop, selective automation and publication/retrieval boundaries.
Includes three Mermaid diagrams. Design only; exact M2 variant, thresholds and training schedule
remain open pending Lior’s further requirements. No runtime, data, schema or deployment change._

_2026-10-26 12:42 UTC · Codex / Advisory: investigated screenshot of failed main-linked Render Blueprint.
Public production still responds on main/6394c039749a. Remote main includes newer Yochai
Science/Ecosystem changes absent from this local checkout; no Git sync performed. Screenshot
service identity and exact error remain unconfirmed: Render connection/sign-in needed for logs.
Prepared `platform_docs/YOCHAI_DEPLOYMENT_DIAGNOSIS.md` and inactive sandbox YAML under
`platform_docs/deployment_templates/`, recommending independent service/branch/database credentials.
No deployment, production settings, permissions, credentials or code changed._

_2026-10-26 12:33 UTC · Codex / Advisory: current internal reference pack at
`platform_docs/reference_pack_2026-10-26/` (entry: READ_ME_FIRST.md), plus ZIP in platform_docs.
Live production now reports main/6394c039749a, Claude Sonnet 4.6, password gate on; older release
statements below remain historical. Read-only Neon: production 49 base tables/16 views, dev 56/16;
818 sources, 799 molecule rows, 3,129 experts, 45 claims, 3,650 properties. Dev demo remains the
3-document frozen import (3,418 entities/4,164 relations/7,582 vectors), while local LightRAG now
has 5,101 nodes/6,240 edges. Added one-pager, actual UI screenshot, current architecture/schema
visuals and full inspected schema metadata with curated source docs. No model/benchmark run,
production retrieval audit, Git/deployment or data changes. Docker not restarted._

_2026-10-20 21:33 UTC · Codex / Data: GROBID annotation failure for `Meat Flavour - NAMQ2.pdf`
was caused by an image-only scan (41 pages, no text), not MCP health. Local OCR derivative
`Meat Flavour - NAMQ2 - searchable.pdf` saved in Downloads and ignored `data/grobid/ocr/`.
Full-text extraction and reference annotation both now return HTTP 200; TEI: 91 body paragraphs,
132 references. Original preserved; OCR accuracy not adjudicated; no LightRAG/Neon writes._

_2026-10-20 21:19 UTC · Codex / Data + Full-Stack: connected GROBID to the existing
Codex `MCP_DOCKER` gateway/profile `meatcode`, preserving Playwright. Local adapter:
`pipeline/grobid/mcp/`; three tools: status, PDF listing, PDF parsing. Exact read-only input bind:
`/Users/lior/LightRAG/inputs`; writable output: ignored `data/grobid/mcp/`. Config backed up;
startup timeout and scoped bind allowlists set. Actual gateway tool calls passed: healthy 0.8.2,
PDF listing and parsing to valid TEI (26 paragraphs, 62 refs) plus 22,096-character cleaned body.
Five unit tests passed. No Neon/LightRAG/production writes. Reload MCP or restart Codex to load
these tools into the current chat; setup instructions in `pipeline/grobid/mcp/README.md`._

_2026-10-20 21:03 UTC · Codex / Full-Stack: configured existing GROBID 0.8.2 Docker image as
`meatcode-grobid` at **http://localhost:8070** with loopback port binding and health check.
Two duplicate unexposed processes stopped; their containers preserved. Compose file:
`pipeline/grobid/compose.yaml`; launcher: `Release Center/start-grobid.command`; usage:
`pipeline/grobid/README.md`. Health/version passed; one local PDF parsed to valid 96,780-byte
TEI XML in 27.64s. Smoke files under ignored `data/grobid/`. No Neon/LightRAG/production changes.
Docker MCP Toolkit v0.43.3 confirmed installed; no MCP connection/configuration was changed._

_2026-10-20 20:54 UTC · Codex / Advisory: added `platform_docs/LIGHTRAG_CURATION_AND_SCALING.md`.
Current local files show 4 processed / 1 failed document status records, 206 chunks, 3,759 nodes
and 4,531 undirected edges (not a Neon refresh). Of the nodes, 1,687 are typed person; 122 of
141 person-linked chunks contain bibliography XML markers. Only 94 nodes and 2 edges have
evidence from multiple documents; this is a reuse diagnostic, not a complete connection-quality
metric. Recommend clean TEI section extraction, a separate bibliography network, canonical IDs,
individual condition-specific claims, measured M2 review, and bounded graph retrieval. Proposal
only; no graph, code, schema, deployment, score-cutoff policy or external system changed._

_2026-10-18 11:57 UTC · Codex / Design: cleaned the attached architecture picture’s connectors and handwritten annotations; saved `platform_docs/diagrams/MeatCODE-Architecture-Clean-Arrows.png` and a Downloads copy. Visual-only edit; system status unchanged._

_2026-10-18 11:48 UTC · Codex / Design: exported the current architecture overview as `platform_docs/diagrams/MeatCODE-Architecture-8K.png` (7680×4320); copy saved to Lior’s Downloads. Diagram content and system status unchanged._

_2026-10-18 10:14 UTC · Codex / Data-RAG-Design: at Lior’s explicit request, removed the
provisional relevance-score gate from local Oracle FTS, both eval runners, and Papers browser’s
Oracle-eligibility labels/filters. Applied additive migration **0015** to **Neon dev only** and
imported the existing LightRAG graph into `lightrag_demo`: **3 documents, 194 chunk metadata rows,
3,418 entities, 4,164 relations, 7,582 vector(1024) embeddings, 8,932 evidence links**. Original
BGE-M3 embeddings reused; raw chunk text and scientific source/property tables unchanged. Exact
DOI→source IDs 275/833/857; immutable batch `lightrag-0fea952f5db82becdc87501f`. Second import
returned `verified_existing`, with no duplicates. Local Oracle on `localhost:8000` now uses dev
vector/graph retrieval; authenticated dev `/api/kg-demo/status` and `/search` added. A semantic
query returned 15 evidence items from source 275 in `vector_graph` mode; `/api/ask` retrieved the
same evidence but Claude returned **401 invalid x-api-key**. Lior chose to keep Claude configured
and repair credentials; no Qwen/provider switch. Thirteen tests, compilation and JS syntax checks
pass. Live evidence saved under ignored `data/benchmarks/2026-10-18-pilot/`. Added minimal icon-led
overview SVG/PNG, detailed flow and interactive viewer under `platform_docs/diagrams/meatcode-rag-demo-*`.
Implementation, arrow contract and self-service instructions: `platform_docs/LIGHTRAG_DEMO_IMPLEMENTATION.md`;
import/start script: `Release Center/demo-lightrag.command`. Production, credentials, Asana and
Git/release state unchanged. Local code still needs publication through the normal dev workflow._

_2026-10-18 09:53 UTC · Codex / Advisory: revised the architecture visual into an icon-led,
low-text overview with no component-card borders and no benchmark panel. Connector routes were
moved away from icons and labels. Per Lior's correction, the protected artifact vault is labelled
as Neon storage; the earlier advisory local-vault recommendation is superseded in that respect.
Cloud storage of exact or publisher-controlled passages still requires explicit rights, retention,
access, backup, and deletion approval. No implementation or external system changed._

_2026-10-18 09:47 UTC · Codex / RAG: added `analysis/rag_eval/PROTOCOL.md`,
`benchmark.py` and `test_benchmark.py`: controlled direct/vector/graph and cross-model protocol,
ingestion/retrieval/answer metrics, proposed thresholds, results template, local inventory, frozen
smoke packet preparation and real Oracle SSE capture. Five tests pass; comparative runs, model
adapters, reviewed gold, import/schema and serving integration are not implemented. Local ignored
packet: `data/benchmarks/2026-10-18-pilot/`. LightRAG inspected read-only: 3 processed / 3 failed
documents, 194 chunks, 3,418 nodes, 4,164 edges, 1,024-dimensional vectors, no dangling graph chunk
references detected. Exact DOI matches to Neon dev sources **275/833/857** verified; relevance
**55/32/38**, so all three fail the existing Oracle ≥60 gate. A shared approved corpus is needed
before a fair controlled comparison. Neon dev inspected read-only: pgvector absent; 818 sources,
319 pass relevance. Latest Architecture chat and live benchmark task inspected. No schema, data,
deployment, extraction workspace or Asana changes; no paid model run._

_2026-10-18 09:43 UTC · Codex / Advisory: Lior selected the pilot model split: local Qwen
extraction (M1), local custom validation/curation plus deterministic checks (M2), and cloud-hosted
GPT reasoning over approved evidence (M3), with Neon authoritative and graph/vector layers derived.
Added `platform_docs/ENGINEERED_RAG_ARCHITECTURE.md` plus editable SVG and PNG under
`platform_docs/diagrams/`. The diagram separates controlled ingestion, governed knowledge,
interactive serving, and the apples-to-apples benchmark/scale gate. This is an architecture artifact,
not an implementation. No Asana, Neon, schema, deployment, production data, or external system changed._

_2026-10-18 08:56 UTC · Codex / Advisory: added
`platform_docs/LOCAL_CLOUD_HOSTING_DECISION.md` and the supporting
`reports/MeatCODE local cloud architecture.md`. The proposed hybrid v1 keeps Neon authoritative and
Render stateless, while rights-sensitive PDFs, GROBID, exact passages, and restricted extraction
remain local; retrieval and graph systems stay rebuildable projections. This is awaiting Lior and
Daniel/Yochai approval and is not implemented. No Asana task, Neon data, schema, deployment, or
external system changed._

_2026-10-17 20:42 UTC · Codex / Advisory: added
`platform_docs/DATA_PROCESSING_ARCHITECTURE.md`, a concrete governed batch design for local parsing,
parallel evidence extraction, identity resolution, checking, deterministic validation, dev-first
Neon admission, retrieval, audit and failure handling. The architecture recommendation is complete;
implementation still requires the 10-paper pilot and the evidence listed in that record. No schema,
database, deployment, production data, Asana task, or external system was changed._

_2026-10-17 12:29 UTC · Codex / Advisory: Lior confirmed continued use of `Bokipr0/meatCODE`.
Local checkout already points to that remote on `dev`. Folder/connection review recorded in
`platform_docs/GITHUB_READINESS.md`; no remote configuration, publication, or live-system changes.
The external-system status elsewhere in this file remains verified as of 2026-10-11._

The 2026-10-11 handoff + context-sync work: `START_HERE.md`, `platform_docs/{SYSTEMS_MAP,SYSTEM_SNAPSHOT,DECISIONS,PEOPLE,ASANA_SNAPSHOT}.md`, `orchestration/` (snapshot script, skills, setup guide, memory seed), meeting notes, this file. → Lior: `deploy-dev.command`.


## 4. Data layer (numbers: `SYSTEM_SNAPSHOT.md`)

- **Literature:** 818 sources, all tagged (pathway/method/matrix/compound class/sensory/study type), one `main_claim` each; **319** pass the Oracle gate. Tailored abstracts: 30.
- **Molecules:** 798 non-junk · 590 with InChIKey (PubChem) · 568 CAS · 3,650 provenanced property values (RDKit-derived + 110 literature odour thresholds) · 2,263 molecule↔odour links. **Precursor view (`v_precursors`) is empty.**
- **Experts:** 3,129 records; enrichment thin (`research_field` ~17).
- **The gap:** **23** paper↔molecule links; `experiments`, `processes`, `reaction_participants` = 0; no property value cites a paper yet.


## 5. Open problems ❌ (verified 2026-10-11)

1. **B2 — quarantine write-back.** 4 sources quarantined on 2026-07-07/08 (ids 252, 308, 341, 380) still have `relevance_llm` 62–75, so the Oracle can still cite them. And the data-quality audit loop **hasn't run since 2026-07-08** (40 sources audited of 818).
2. **Paper↔molecule bridge** (23 links) — blocks the knowledge graph, white-space map and condition-aware answers. Plan: 10-paper GROBID extraction pilot into the existing tables (`RAG_BUILD_VS_BUY.md`).
3. **RAG quality** — baseline groundedness **3.4** · citation accuracy **4.8** · coverage **4.1** /10 (8 questions, zero invented citations). No comparison vs generic AI tools yet (Asana task due 2026-11-06).
4. **Publisher rights unresolved** (Asana, Daniel, overdue 2026-10-08). Written position (Daniel, 2026-09-07): extract facts with provenance, never store/reproduce/share full text. Don't open external access to publisher-derived content until resolved.
5. **Single point of failure** — Neon, Render, GitHub and the Anthropic key all sit on Lior's logins (Yochai flagged 2026-09-20; Asana continuity task closed 2026-09-21 — confirm what access Daniel/Yochai actually have).
6. **Stale docs** — `MVP_BOARD.md` and `TEAM_BROADCAST.md` (1 Sep) still frame the end-of-August demo; superseded by this file + Asana.


## 6. What's next (from Asana + this audit)

Lior's 19 open Asana tasks and the evidence for each are in `ASANA_SNAPSHOT.md` §3. The highest-leverage items now:

1. **Close B2** — write quarantine verdicts to `relevance_llm` and re-run the audit loop (Data Engineer).
2. **Promote dev** (Papers browser + Backups button) once reviewed on staging.
3. **Choose tool stack** (overdue 2026-09-30) — the recommendation exists (`RAG_BUILD_VS_BUY.md`); needs Daniel/Yochai sign-off.
4. **10-paper extraction pilot** → re-run the RAG eval against 3.4 / 4.8 / 4.1.
5. **Prepare the 10–15 min architecture overview for Rebecca** (asked by Daniel, 2026-10-11).


## 7. Upcoming (from Gmail/Calendar, 2026-10-11)

- **2026-10-12 13:00** — Yochai meets Prof. Yoav Ram (TAU, Sherman 328); Lior invited. Ram hasn't replied to Lior's 2026-10-05 email.
- **Next 2 weeks** — Daniel scheduling: WUR simulator-validation meeting (Pablo, Prof. Fogliano, Bei Wang) and an AKA Foods Atlas pilot call.
- **Weekly Core Sync** — Sundays 12:30 (Yochai, Daniel; Lior optional).


## 2026-10-29 · Codex · Three pixel mascot concepts

User steered from detailed 3D kit to simple 8/16-bit Meat Boy-inspired exploration.
Created UI-UX Designer/character-kit/2026-10-29-pixel/three-directions.png with
Block, Round, Wild; prompt and status in sibling README.md. Recommended Round;
await user selection for iterative refinement. Concept art only; no deployment.


## 2026-10-29 · Codex · Round mascot widened

User chose Round. Created three wider/plumper proportion variants in
UI-UX Designer/character-kit/2026-10-29-pixel/round-wide-variants.png; prompt in
ROUND-ITERATION.md. Await preference for refinement; no production changes.


## 2026-10-30 · Codex · Extra Chonky patty treatments

User selected C / Extra Chonky. Generated Seared, Marbled, Grilled surface
treatments in UI-UX Designer/character-kit/2026-10-29-pixel/chonky-patty-treatments.png.
Prompt in PATTY-TREATMENTS.md. Original preserved; no production changes.


## 2026-10-30 · Codex · Grilled mascot refinement

User chose C3 / Grilled. Saved stronger sear and intersecting grill-mark concept at
UI-UX Designer/character-kit/2026-10-29-pixel/grilled-patty-v2.png, with prompt in
GRILLED-V2.md. Visually reviewed; earlier versions retained. No production changes.


## 2026-10-30 · Codex · C3 overall design refinements

User preferred original C3 over heavier grilling. Created Soft, Curious, Bold
variants in UI-UX Designer/character-kit/2026-10-29-pixel/c3-character-refinements.png.
Prompt/status in C3-REFINEMENTS.md. Await selection; no production changes.


## 2026-10-30 · Codex · Soft pixel character kit

User selected 01 / Soft and requested its kit. Created
UI-UX Designer/character-kit/2026-10-30-soft with artboard (four views, five
expressions, six edge states), transparent neutral PNG, motion/design handoff,
full prompts and verified ZIP. PNG alpha verified. Concept artwork, not a rig
or aligned animation atlas. Selected Soft supersedes prior 3D/heavy-sear
directions. No platform integration or deployment; prior designs preserved.


## 2026-10-30 · Codex · Soft working motion kit and peeking prototype

Created UI-UX Designer/character-kit/2026-10-30-soft-motion: deterministic
96x64 pixel rig, ten motion clips, real viewport-edge peek/hop/wave/retreat,
left/right controls, scrubbing and speed controls. Exports: ten transparent
atlases with timing/edge-placement manifests, ten GIFs, full peeking GIF,
self-contained offline preview and ZIP. Local Chromium checks passed for hover,
sustained entry, retreat, cancellation, Escape, disabled state, left mirroring,
reduced motion and responsive layout; every frame checked for border clipping.
Sprite is an editable redraw of selected Soft, not exact generated-raster extraction.
No production integration, flags, analytics, GitHub or deployment changed.


## 2026-10-30 · Codex · Three screen-edge handhold peeks

Extended Soft motion kit with grip_lean, grip_pull and grip_shy. Fingers anchor
to the viewport while the body translates/tilts; body retreats before fingers
release. Added peek-style selector and made one-hand lean the default live
interaction. Original hop remains selectable. Rebuilt self-contained preview,
13 transparent atlases/manifests and GIFs, and current ZIP; prior ZIP preserved
as v1. Local Chromium verified all original behaviors plus new grips, hover
hold/release and reduced-motion still pose. Three pose previews inspected.
Files: UI-UX Designer/character-kit/2026-10-30-soft-motion/. No production changes.


## 2026-10-30 · Codex · Cute mitten hand refinement

Replaced segmented fingers on all three edge-holding poses with single rounded
pixel mitten hands, preserving anchored contact and existing motion timing.
Updated preview copy and motion notes; refreshed atlases, GIFs and kit package.
Files: UI-UX Designer/character-kit/2026-10-30-soft-motion/. No production changes.


## 2026-10-30 · Codex · Three full-body peeking mechanisms

Added A sideways lean (~69-degree turn), B full-body swing with visible feet,
and C low crouch/rise. Mitten handholds remain viewport anchored. Added a
synchronized comparison with individual live-edge launch buttons, and exported
three-peeking-tests.gif. Expanded kit to 16 atlases/manifests/GIFs. Local Chromium
checks passed, including all six grip variants and frame-boundary checks; three
new silhouettes visually inspected. Refreshed offline preview and ZIP.
Location: UI-UX Designer/character-kit/2026-10-30-soft-motion/. No production change.

## 2026-10-30 · Oracle history persistence

Oracle product history now has a canonical server layer separate from research telemetry:
`product_history.browser_clients`, `oracle_conversations`, and `oracle_turns` on both scientific
Neon environments. A private browser UUID is hashed before storage; the raw token never enters
Neon. New questions, full completed answers, source IDs, titles and pin state sync while the
existing localStorage history remains a bounded offline/UI mirror. Removing a sidebar entry
archives the canonical conversation instead of erasing its turns. `user_research` behavior is
unchanged and receives full chat text only under its existing explicit/demo research policy.


## 2026-10-30 · Codex · Corrected edge-parallel peeking composition

User rejected rotation/swing variants. Rebuilt default A/B/C with a dedicated
side-peeking drawing: vertical patty slice partly occluded by the viewport,
stacked eyes beside the edge and a mitten below. No rotation or visible feet.
Existing IDs retained, labels changed to Reference peek / Closer look / Shy
double-take. Updated comparison, source, exports, README and offline preview.
Chromium suite and canvas boundary checks passed; corrected A pose visually
reviewed. Source: UI-UX Designer/character-kit/2026-10-30-soft-motion/.
No production change.

## 2026-10-30 · Browser-level research identity

The workspace now uses one consented random browser pseudonym for canonical Oracle history,
`user_research.sessions.user_ref`, and Microsoft Clarity custom user identity. Multiple same-origin
tabs share that browser pseudonym but retain independent `session_id` values for ordering, withdrawal
and concurrency. This does not claim that an IP address, another browser/device, private browsing, or
cleared site storage is the same human; individual accounts are still required for cross-device person
identity. Code and browser regressions pass. Deployment and the additive production research index in
`0024_browser_user_identity.sql` remain pending; the application writer cannot run DDL.


### 2026-11-02 — DD expert-directory import
Production neondb.public.experts now has 3,225 experts: 96 new records plus 6 matched records enriched, covering all 102 approved directory entries. Six unresolved identities held out. Existing category enums retained; classification rationale, source URLs and verification caveats stored in notes/keywords. No fabricated relevance scores; current API hides unscored experts, so database import does not guarantee immediate platform-list visibility. Dry-run replay verified all 102 unchanged. Details: AGENT_UPDATE_LOG.md and scripts/imports/import_expert_directory_dd.py.


### 2026-11-03 — Oracle new-chat controls live
New chat banner sits at the top of the Oracle sidebar; clicking any MeatCODE header wordmark returns to Oracle home with a fresh chat. Saved history is preserved. Drafts/attachment preview are cleared and the previous browser request cancelled. UI and research-client browser regressions passed; development/production both verified 4f7e2f31e43e.


### 2026-11-03 — Denver idle check-in live
Denver asks “Still there?” after 30 seconds without page interaction on Oracle. I’m here resets, Leave a note opens the existing editor, dismissal avoids repeat until activity. Quiet during pending answers, notes/ratings/dialogs and hidden tabs; no new telemetry or model requests. Tested with accelerated Chromium clock; dev/prod both verified9741b78cf661. Editable delay: app/assets/denver/denver-widget.js, DENVER_IDLE_PROMPT_MS. Walkthrough: platform_docs/DENVER_IDLE_REMINDER.md.

## 2026-11-04 · Live organization discovery
Ecosystem now queries public.organizations for company and NGO discovery using Haiku semantic matching and database-grounded result cards. Production 33cc8b8 is live. Dev and production contain 112 organizations, including 75 new sourced records. Public source collections and the insert-only importer are in pipeline/ecosystem. Release details and verification are in AGENT_UPDATE_LOG.md.

## 2026-11-17 15:57 UTC · Local GROBID inbox duplicate guard prepared

Added `pipeline/grobid/batch_worker.py` for a local PDF inbox and pre-LightRAG paper identity gate. It checks PDF SHA-256, the paper DOI in the TEI header, normalized scientific body and substantial body overlap against its ledger and the existing five-document local LightRAG snapshot. Known repeats are skipped; missing DOI/uncertain identity is held for review; a timed-out submission is never blindly retried. Five focused tests pass, including same DOI in differently encoded PDFs and uncertainty after timeout. The ignored `data/grobid/inbox/` currently contains 10 existing PDFs; the first local check could not access GROBID from this session, so all 10 remain `retry_wait` and none were submitted to LightRAG or Neon. The live batch and background startup remain unverified. The current LightRAG config points its extraction LLM at a remote endpoint with a Claude-named model, rather than local Qwen; decide that model path before starting the batch. LightRAG native relation weight is not a distinct-paper support count; canonical projections must count validated unique paper IDs.

## 2026-11-17 16:07 UTC · First local GROBID-to-LightRAG batch attempted

With Lior's approval to use the configured remote extraction model, the ten PDFs in `data/grobid/inbox/` were processed through the duplicate guard. Three existing paper DOIs (275, 833, 857) were skipped without LightRAG submission; two papers (739, 806) were held because GROBID did not yield a reliable DOI in the paper header; five new papers (321, 381, 717, 790, 797) were parsed and accepted into LightRAG's background queue. All five then failed during entity/relation extraction with HTTP 401 (`Invalid Anthropic API Key`). A separate read-only validity check of the repo's other Anthropic credential also returned 401. LightRAG now has five pre-existing processed documents and five failed document records; graph, entity/relation vector and chunk files are byte-identical to the pre-batch backup at `data/backups/lightrag-before-grobid-batch-20261117/`. No Neon write or canonical promotion. The worker now stops new submissions after a failed extraction and submits at most one paper at a time in future runs. Next: repair the local LightRAG Anthropic key securely, restart that server, reprocess the five failed records, and verify the graph before resuming the inbox watcher.

## 2026-11-17 21:02 UTC · Local GROBID-to-LightRAG pilot recovered and watcher active

The local LightRAG environment now uses remote `claude-sonnet-4-6` extraction through Anthropic's endpoint, with local Ollama `bge-m3:latest` embeddings; `.env` is mode 0600 and the service binds to `127.0.0.1:9621`. The cloud credential was validated without printing it. The five failed extraction jobs were reprocessed under their original LightRAG track IDs. IDs 739 and 806 were held until publisher PDFs with matching title/header DOI replaced the problematic inputs; original files remain in ignored quarantine. Final pilot: seven new papers processed, three existing-paper DOI duplicates skipped, 12 LightRAG documents processed total, zero failed. Candidate graph: 6,089 nodes / 7,644 edges, up from 5,101 / 6,240. Graph size is not a quality or validation claim. Verified post-batch graph and ledger backup is under `data/backups/lightrag-after-grobid-batch-20261117/`; DOI-to-source mapping is `data/grobid/batch/source_map.csv`. GROBID and LightRAG health checks pass, and macOS LaunchAgent `com.meatcode.grobid-batch` is running the inbox watcher. Seven focused regression tests pass. The Mac and GROBID, LightRAG and Ollama services must be running for new PDFs to process. No Neon, canonical, or production graph write occurred. Direct LightRAG UI uploads still bypass the dedup gate; use `data/grobid/inbox/` for future PDFs. This setup was live-tested on ten PDFs, not on a hundred-paper load or scientific correctness.

## 2026-11-19 15:50 UTC · Codex · Rebecca's PDFs staged for guarded overnight LightRAG ingestion

Lior chose every PDF in Rebecca's shared Drive tree, including books and manuals. All 528 distinct PDFs (1,651,295,853 bytes) are in ignored `data/grobid/inbox/00_rebecca/`, ahead of ordinary inbox files; Drive provenance is in `data/grobid/batch/rebecca_drive_manifest.json`. Every file matched its expected byte size and PDF header. The worker's existing user pause remains in force until the scheduled overnight window; the always-on login watcher is not restored. Ledger currently has one Rebecca PDF submitted to LightRAG awaiting reconciliation, one executive summary held for missing reliable DOI, and 526 staged only. An earlier failed non-Rebecca LightRAG job recovered under its original track ID. None of the staged or held files is claimed as canonical knowledge. GROBID stopped unexpectedly during service checks; evening processing needs a healthy service. Automatic approval review rejected service restart/check calls because its usage limit was reached, so no further system change was made. See `pipeline/grobid/README.md`. Non-PDF spreadsheets require a separate parser. No Neon writes or Git publishing.

