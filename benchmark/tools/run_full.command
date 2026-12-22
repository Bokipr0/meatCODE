#!/bin/bash
# Last updated: 2026-12-22 23:07 UTC · Claude (Sonnet 5.5, advisory 2) · D105: passes the frozen Test 3 factors hash (read from a private file, never written here) to the plan and every stage · earlier 2026-12-21 23:44 UTC · Claude (Sonnet 5.5, advisory 2) · D94: 13 cells x 7 questions = 273 answers; fetches the graph store's and the sources database's addresses and checks the card table for the improved graph cell · earlier 2026-12-21 18:18 UTC · Claude (Sonnet 5.5, advisory 2) · D73 first step freezes the classic cells' keyword terms from draft 3 before the plan · earlier 2026-12-21 09:36 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: double-click launcher of the REAL run (about 49 USD): shows the plan, power and lid notes, needs a typed word before any spend; contains no secret
# ============================================================================
# run_full.command: the real benchmark run (run 1: 13 cells x 7 questions x 3 repetitions = 273 answers, then the judge). It spends real money (the plan below
# prints the estimate: about 67 to 72 USD on the smoke measurements of 21 Dec) and takes a few hours with the judge (the answers alone about
# 40 minutes to 2 hours). NOTHING is spent until you type the word it asks for.
#
# Before you start:
#   1. The local Oracle must be running in its own window (benchmark/tools/run_oracle_local.command, left open). The first step of the run is the read-only
#      provenance proof; a FAIL there stops the run before any spend.
#   2. Plug in the charger and keep the lid OPEN until this window says finished (a sleep cuts the connections and the answers in flight are lost).
#   3. Use a network that lets the dev database through on port 5432 (not eduroam).
#   4. No push-kg and no push to dev or lightrag-sandbox while the run is going (Release Center rule for the benchmark).
#   5. The improved local graph cell (the 13th cell, D94) reads the curated graph store and the dev corpus READ-ONLY: neonctl must be signed in (this launcher fetches the
#      graph store's address with it and keeps it in this window only), and the card table must exist (benchmark/private/graph/cards/evidence_cards_v1.json; build it with
#      tools/run_cards_extract.command, which also does the one-off sample extraction).
#
# Keyword terms: the first step freezes the classic cells' keyword terms from draft 3 (free, no model call); the plan then says FROZEN and prices the condenser at 0.
# Resume: the same launcher on the same day (same run id) only does what is missing or failed. Run id: bm-run1-<UTC date of the first start>, or RUN_ID=... ./run_full.command
# The inputs are the defaults of full_run.py (the question file, the shared prompt, the weights); the plan prints their names. Keys come from
# benchmark/private/benchmark_keys.env (full_run loads it; names and values are never printed).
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

RUN_ID="${RUN_ID:-bm-run1-$(date -u +%Y%m%d)}"
echo "Run id: $RUN_ID   (data/benchmark/runs/$RUN_ID)"
echo
# D72/D73: the classic MeatCODE cells search with keyword terms frozen from the earlier draft 3 (chosen by retrieval counts and titles before the run, no answer read).
# Freezing makes no model call and costs nothing; it copies the draft's keyword files into the run folder, applies the current question-words filter, and records the
# selection history as counts. The same run id freezes the same files again without change; another draft or label in an already frozen folder is refused.
DRAFT_DIR="$REPO/benchmark/private/probes/condensed_terms_draft3_21dec"
DRAFT_HISTORY="$REPO/benchmark/private/probes/condenser_selection_history_21dec.json"
QUESTIONS="$REPO/benchmark/private/questions/oracle_run1_questions_DRAFT.jsonl"
# D105: Test 3 (the evidence profile: offline, free, a third weighting of the same verdicts) checks the frozen sha256 of its factors file. The hash is NOT written in this
# public file: it is read from the private file benchmark/private/parameters/test3_factors_v0.1.sha256 (written at the freeze of 22 Dec). No such file = not frozen:
# Test 3 still runs and the plan says "hash not frozen yet". A file that does not hold a 64-character hash stops the launcher (a half-written freeze must not pass).
T3_HASH_FILE="$REPO/benchmark/private/parameters/test3_factors_v0.1.sha256"
T3=()
if [ -f "$T3_HASH_FILE" ]; then
  T3_HASH="$(awk 'NR==1 {print $1}' "$T3_HASH_FILE")"
  [[ "$T3_HASH" =~ ^[0-9a-f]{64}$ ]] || { echo "STOPPED: $T3_HASH_FILE does not start with a 64-character sha256 (the Test 3 freeze record)."; exit 1; }
  T3=(--test3-expect-sha256 "$T3_HASH")
fi
[ -d "$DRAFT_DIR" ] && [ -f "$DRAFT_HISTORY" ] && [ -f "$QUESTIONS" ] || { echo "STOPPED: the draft 3 keyword files, their selection history or the question file are missing under benchmark/private/."; exit 1; }
echo "=== freezing the keyword terms of the classic cells (free; no model call) ==="
"$PY" -B -m benchmark.condenser freeze --from "$DRAFT_DIR" --questions "$QUESTIONS" --run-dir "data/benchmark/runs/$RUN_ID" --label "draft 3" --history "$DRAFT_HISTORY" || { echo "STOPPED: the keyword terms could not be frozen (see above); nothing was spent."; exit 1; }
echo
echo "=== the plan (free; nothing is spent by this) ==="
"$PY" -B -m benchmark.full_run plan --live --confirm-spend --run-id "$RUN_ID" ${T3[@]+"${T3[@]}"} || { echo "STOPPED: the plan failed (see above)."; exit 1; }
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
echo "  ALL     = everything: those, then the judge (cost and time in the plan above), the scores and the report"
read -r -p "Word: " WORD
case "$WORD" in
  ANSWERS|ALL) ;;
  *) echo "Nothing was started and nothing was spent."; exit 0 ;;
esac

CAFFEINATE=""
command -v caffeinate >/dev/null 2>&1 && CAFFEINATE="caffeinate -is"      # -i: no idle sleep, -s: no system sleep while on power; both end with the run
COMMON=(--live --confirm-spend --run-id "$RUN_ID" ${T3[@]+"${T3[@]}"})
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
