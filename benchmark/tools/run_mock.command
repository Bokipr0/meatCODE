#!/bin/bash
# Last updated: 2026-12-22 12:40 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: the mock run, the last rehearsal before run 1 (7 cells x 2 questions x 2 repetitions = 28 answers, then the judge)
# ============================================================================
# run_mock.command: the MOCK of the first real test (decided by Lior, 22 Dec 2026). It is run 1 in miniature, with the same code, the same shared prompt, the same weights
# file, the same judge and the same three passes, on a small question file and a short list of cells. It spends real money (the plan below prints the estimate:
# about 6 USD) and takes about 40 minutes with the judge. NOTHING is spent until you type the word it asks for.
#
# What the mock is (and is not):
#   * 7 cells at HIGH reasoning, each in its own parallel lane: Claude Sonnet 5.5, GPT 6.2 Sol, Gemini 4 Hydrogen, DeepSeek V4.1 Flash 1214 (the open-weights calibration
#     cell: judge model, answers too, never ranked), MeatCODE classic full corpus, MeatCODE classic partial corpus, and the IMPROVED local graph cell (latest knowledge graph).
#   * 2 questions (one answerable, one trap; the file name is below) x 2 repetitions = 28 answers. A blank chat for every answer, the shared persona prompt only,
#     and every model writes its own MODEL NOTE at the end of the same reply (the judge never sees it).
#   * The judge scores every answer in its own unit through a pool of 32 workers, three passes (forward, reversed, shuffled) with the weights frozen in the file.
#   * It is NOT run 1: the numbers it prints are a rehearsal and are never the result. It measures what is still assumed (cost of the improved cell, real times, the
#     32-worker judge pool, the sheet) and shows whether every stage works on live services.
#
# Before you start (the same as run 1):
#   1. The local Oracle must be running in its own window (benchmark/tools/run_oracle_local.command, left open). The first step of the run is the read-only
#      provenance proof; a FAIL there stops the run before any spend.
#   2. Plug in the charger and keep the lid OPEN until this window says finished (a sleep cuts the connections and the answers in flight are lost).
#   3. Use a network that lets the dev database through on port 5432 (not eduroam).
#   4. No push-kg and no push to dev or lightrag-sandbox while the run is going (Release Center rule for the benchmark).
#   5. The improved local graph cell reads the curated graph store and the dev corpus READ-ONLY: neonctl must be signed in (this launcher fetches the graph store's
#      address with it and keeps it in this window only), and the card table must exist (benchmark/private/graph/cards/evidence_cards_v1.json).
#
# Keyword terms: the first step freezes the classic cells' keyword terms from draft 3 for the two mock questions (free, no model call).
# Resume: the same launcher on the same day (same run id) only does what is missing or failed. Run id: bm-mock1-<UTC date of the first start>, or RUN_ID=... ./run_mock.command
# Keys come from benchmark/private/benchmark_keys.env (full_run loads it; names and values are never printed).
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
KEYS="$REPO/benchmark/private/benchmark_keys.env"
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found (the python with the anthropic package)."; exit 1; }
[ -f "$KEYS" ] || { echo "STOPPED: $KEYS is missing."; exit 1; }
[ -f benchmark/private/run.env ] || { echo "STOPPED: the local Oracle is not running (benchmark/private/run.env is missing). Start benchmark/tools/run_oracle_local.command first and leave it open."; exit 1; }
"$PY" -c 'import langfuse' 2>/dev/null || { echo "STOPPED: the langfuse package is not installed for $PY. Run:  $PY -m pip install --user langfuse"; exit 1; }
"$PY" -c 'import psycopg2' 2>/dev/null || { echo "STOPPED: psycopg2 is not installed for $PY (the improved graph cell reads two databases with it)."; exit 1; }
[ -f benchmark/private/graph/cards/evidence_cards_v1.json ] || { echo "STOPPED: the card table of the improved graph cell is missing (benchmark/private/graph/cards/evidence_cards_v1.json). Run benchmark/tools/run_cards_extract.command first."; exit 1; }
# The two database addresses of the improved graph cell (D94): fetched here, exported for this window only, never printed or written.
if [ -z "${BENCHMARK_GRAPH_DATABASE_URL:-}" ]; then
  command -v neonctl >/dev/null 2>&1 || { echo "STOPPED: neonctl is not installed or not on the path (it fetches the graph store's address)."; exit 1; }
  BENCHMARK_GRAPH_DATABASE_URL="$(neonctl connection-string br-crimson-fog-alm2s63w --project-id holy-mode-78356834 --database-name lightrag --role-name neondb_owner 2>/dev/null)"
  case "$BENCHMARK_GRAPH_DATABASE_URL" in postgres*) ;; *) echo "STOPPED: neonctl did not give the graph store's address (sign in: neonctl auth)."; exit 1;; esac
  export BENCHMARK_GRAPH_DATABASE_URL
fi
if [ -z "${BENCHMARK_SOURCES_DATABASE_URL:-}" ]; then
  BENCHMARK_SOURCES_DATABASE_URL="$("$PY" -I -c 'import sys
for l in open(sys.argv[1], encoding="utf-8"):
    if l.startswith("DATABASE_URL="):
        print(l.split("=", 1)[1].strip().strip(chr(34)).strip(chr(39))); break' "$REPO/.env.dev")"
  case "$BENCHMARK_SOURCES_DATABASE_URL" in postgres*) ;; *) echo "STOPPED: .env.dev has no DATABASE_URL (the dev corpus)."; exit 1;; esac
  export BENCHMARK_SOURCES_DATABASE_URL
fi

RUN_ID="${RUN_ID:-bm-mock1-$(date -u +%Y%m%d)}"
echo "Run id: $RUN_ID   (data/benchmark/runs/$RUN_ID)"
echo
# D72/D73: the classic MeatCODE cells search with keyword terms frozen from the earlier draft 3 (chosen by retrieval counts and titles before the run, no answer read).
# Freezing makes no model call and costs nothing; it copies the draft's keyword files into the run folder, applies the current question-words filter, and records the
# selection history as counts. The same run id freezes the same files again without change; another draft or label in an already frozen folder is refused.
DRAFT_DIR="$REPO/benchmark/private/probes/condensed_terms_draft3_21dec"
DRAFT_HISTORY="$REPO/benchmark/private/probes/condenser_selection_history_21dec.json"
QUESTIONS="$REPO/benchmark/private/questions/oracle_mock_questions_DRAFT.jsonl"
CELLS="sonnet-5-5:high,gpt-6.2-sol:high,gemini-4-hydrogen:high,oracle:classic-full,oracle:classic-partial,local:graph-improved:high,deepseek-v4.1-flash-1214:high"
REPS=2
MOCK=(--cells "$CELLS" --repetitions "$REPS" --questions "$QUESTIONS")        # the mock grid: every stage gets the same one
[ -d "$DRAFT_DIR" ] && [ -f "$DRAFT_HISTORY" ] && [ -f "$QUESTIONS" ] || { echo "STOPPED: the draft 3 keyword files, their selection history or the mock question file are missing under benchmark/private/."; exit 1; }
echo "=== freezing the keyword terms of the classic cells (free; no model call) ==="
"$PY" -B -m benchmark.condenser freeze --from "$DRAFT_DIR" --questions "$QUESTIONS" --run-dir "data/benchmark/runs/$RUN_ID" --label "draft 3" --history "$DRAFT_HISTORY" || { echo "STOPPED: the keyword terms could not be frozen (see above); nothing was spent."; exit 1; }
echo
echo "=== the plan (free; nothing is spent by this) ==="
"$PY" -B -m benchmark.full_run plan --live --confirm-spend --run-id "$RUN_ID" "${MOCK[@]}" || { echo "STOPPED: the plan failed (see above)."; exit 1; }
echo
echo "Keep the lid OPEN and the Mac on POWER until this window says finished."
# The battery check: on battery the warning waits for your Enter (plug in first, or press Enter again to go on anyway). Free, reads only the power state.
while command -v pmset >/dev/null 2>&1 && pmset -g batt | head -1 | grep -q "Battery Power"; do
  echo "WARNING: this Mac is running on BATTERY."
  read -r -p "Plug in the charger and press Enter (Enter with the charger still out goes on anyway; Ctrl+C = stop). " _
  pmset -g batt | head -1 | grep -q "Battery Power" && { echo "Still on battery: going on because you pressed Enter."; break; }
done
echo
echo "What to run (type the word, then Enter; anything else stops here and nothing is spent):"
echo "  ANSWERS = preflight, references, the answers and the run check (the plan above gives cost and time); stops BEFORE the judge"
echo "  ALL     = everything: those, then the judge (cost and time in the plan above), the scores and the report (this is the full mock)"
read -r -p "Word: " WORD
case "$WORD" in
  ANSWERS|ALL) ;;
  *) echo "Nothing was started and nothing was spent."; exit 0 ;;
esac

CAFFEINATE=""
command -v caffeinate >/dev/null 2>&1 && CAFFEINATE="caffeinate -is"      # -i: no idle sleep, -s: no system sleep while on power; both end with the run
COMMON=(--live --confirm-spend --run-id "$RUN_ID" "${MOCK[@]}")
rc=0
if [ "$WORD" = "ALL" ]; then
  $CAFFEINATE "$PY" -B -m benchmark.full_run all "${COMMON[@]}"
  rc=$?
else
  for STAGE in preflight references answers check; do
    echo; echo "##### $STAGE #####"
    $CAFFEINATE "$PY" -B -m benchmark.full_run "$STAGE" "${COMMON[@]}"
    rc=$?
    if [ $rc -ne 0 ]; then echo "STOPPED at $STAGE (exit code $rc). Read the lines above; the same launcher resumes what is missing."; break; fi
  done
fi
echo; echo "Run finished with exit code $rc (0 = clean). The run folder: data/benchmark/runs/$RUN_ID"
[ "$WORD" = "ANSWERS" ] && [ $rc -eq 0 ] && echo "The judge has NOT run. Start this launcher again and type ALL (or run: python3 -m benchmark.full_run score --live --confirm-spend --run-id $RUN_ID) when you decide to."
read -r -p "Press Enter to close this window. " _
exit $rc
