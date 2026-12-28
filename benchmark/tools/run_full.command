#!/bin/bash
# Last updated: 2026-12-28 11:53 UTC · Claude (Opus 5.6) for Lior · D113: run 1 has 5 questions (195 answers) · earlier 2026-12-27 11:02 UTC · Claude (Opus 5.6, advisory 2) · the terms freeze passes --allow-mixed (two drafts in one folder, 24 Dec) · earlier 2026-12-23 00:09 UTC · Claude (Sonnet 5.5, advisory 2) · the Google reminder quotes the plan's own search count line · earlier 2026-12-23 00:09 UTC · Claude (Sonnet 5.5, advisory 2) · a different RUN_ID than the remembered one is refused (NEW_RUN=1 to begin another run); prints what the run id already holds · earlier 2026-12-23 00:07 UTC · Claude (Sonnet 5.5, advisory 2) · the run id is remembered in a pointer file (a resume after midnight UTC must not open a new folder) · earlier 2026-12-23 00:02 UTC · Claude (Sonnet 5.5, advisory 2) · D111: two parts (api, local, all) with their own words ANSWERS-API and ANSWERS-LOCAL, only the checks each part needs, merged keyword terms, the Google reminder · earlier 2026-12-22 23:07 UTC · Claude (Sonnet 5.5, advisory 2) · D105: passes the frozen Test 3 factors hash (read from a private file, never written here) to the plan and every stage · earlier 2026-12-21 23:44 UTC · Claude (Sonnet 5.5, advisory 2) · D94: 13 cells x 7 questions = 273 answers; fetches the graph store's and the sources database's addresses and checks the card table for the improved graph cell · earlier 2026-12-21 18:18 UTC · Claude (Sonnet 5.5, advisory 2) · D73 first step freezes the classic cells' keyword terms from draft 3 before the plan · earlier 2026-12-21 09:36 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: double-click launcher of the REAL run (about 49 USD): shows the plan, power and lid notes, needs a typed word before any spend; contains no secret
# ============================================================================
# run_full.command: the real benchmark run (run 1: 13 cells x 5 questions x 3 repetitions = 195 answers, then the judge). It spends real money (the plan below
# prints the estimate for the part you choose) and takes a few hours with the judge. NOTHING is spent until you type the word it asks for.
#
# TWO PARTS (D111, Lior, 23 Dec 2026: "first the api models and then my local oracles; later we run the judge + scoring"), ONE run id, answers only:
#   part api   = the 9 API model cells (Claude Sonnet and Opus, GPT, Gemini). Needs NO rig, no run.env, no neonctl, no port 5432. Word: ANSWERS-API.
#   part local = the 4 local Oracle cells (classic full, classic partial, the server graph cell, the improved local graph cell). Needs the rig, the network and
#                neonctl, exactly as before. Word: ANSWERS-LOCAL. The run check that ends this part covers ALL 13 cells: it passes only when the first part is in too.
#   part all   = all 13 cells in one go (the old way). Words: ANSWERS (stops before the judge) or ALL (then the judge, the scores and the report).
# The same run id is used by every start (bm-run1-<UTC date of the first start>, remembered in data/benchmark/runs/.run1_id so a start on another day continues it; or RUN_ID=... ./run_full.command): a second start only does what is missing.
# The shared prompt and the question file must NOT change between the parts (the run check fails if they do). Choose the part by typing it when asked, or give it
# in the environment:  PART=api ./run_full.command
#
# Before you start (what each part needs is marked):
#   1. [local, all] The local Oracle must be running in its own window (benchmark/tools/run_oracle_local.command, left open). The first step of the run is the read-only
#      provenance proof; a FAIL there stops the run before any spend.
#   2. Plug in the charger and keep the lid OPEN until this window says finished (a sleep cuts the connections and the answers in flight are lost).
#   3. [local, all] Use a network that lets the dev database through on port 5432 (not eduroam); this launcher tests the port before it asks for your word.
#   4. No push-kg and no push to dev or lightrag-sandbox while the run is going (Release Center rule for the benchmark).
#   5. [local, all] The improved local graph cell (D94) reads the curated graph store and the dev corpus READ-ONLY: neonctl must be signed in (this launcher fetches the
#      graph store's address with it and keeps it in this window only), and the card table must exist (benchmark/private/graph/cards/evidence_cards_v1.json; build it with
#      tools/run_cards_extract.command, which also does the one-off sample extraction).
#   6. [api, all] The Gemini cells search with Google: raise the Google project's daily search limit above the count the plan prints BEFORE you type the word.
#
# Keyword terms (every part, free, no model call): the question file may hold questions whose keyword terms are in two earlier places (draft 3's folder and the screening
# run's folder). They are merged (the first folder with a file made for exactly that question text wins; the merge is written to <run folder>/condenser_merge.json so a dry
# run and the real run can be compared), then frozen into the run folder; the plan then says FROZEN and prices the condenser at 0. A question with no usable file stops the launcher.
# The inputs are the defaults of full_run.py (the question file, the shared prompt, the weights); the plan prints their names. Keys come from
# benchmark/private/benchmark_keys.env (full_run loads it; names and values are never printed).
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY="${PY:-/usr/local/bin/python3}"
KEYS="$REPO/benchmark/private/benchmark_keys.env"
cd "$REPO" || exit 1

# The two parts of run 1 (D111). A test pins that these two lists together are exactly the 13 cells of run_pilot.RUN1_CELLS.
API_CELLS="sonnet-5-5:low,sonnet-5-5:high,opus-5-5:low,opus-5-5:high,gpt-6.2-sol:low,gpt-6.2-sol:high,gemini-4-carbon:low,gemini-4-hydrogen:low,gemini-4-hydrogen:high"
LOCAL_CELLS="oracle:classic-full,oracle:classic-partial,oracle:graph,local:graph-improved:high"

PART="${PART:-}"
if [ -z "$PART" ]; then
  echo "Which part of run 1? (choosing spends nothing)"
  echo "  api   = the 9 API model cells (no local Oracle, no neonctl, no database port needed)"
  echo "  local = the 4 local Oracle cells (needs the rig window, port 5432 and neonctl); its run check covers all 13 cells"
  echo "  all   = all 13 cells in one go (needs everything)"
  read -r -p "Part (api / local / all): " PART
fi
case "$PART" in
  api)   CELLS="$API_CELLS";   NEED_LOCAL=0; WORDS="ANSWERS-API" ;;
  local) CELLS="$LOCAL_CELLS"; NEED_LOCAL=1; WORDS="ANSWERS-LOCAL" ;;
  all)   CELLS="";             NEED_LOCAL=1; WORDS="ANSWERS ALL" ;;
  *) echo "Nothing was started and nothing was spent."; exit 0 ;;
esac
CELLARG=(); [ -n "$CELLS" ] && CELLARG=(--cells "$CELLS")               # the cells of the part: for the plan, preflight, references and answers
CHECKARG=(); [ "$PART" = "api" ] && CHECKARG=(--cells "$API_CELLS")      # the run check: this part's cells after the first part, ALL 13 after the second (the one that counts)
echo "Part: $PART"
echo

[ -x "$PY" ] || { echo "STOPPED: $PY not found (the python with the anthropic package)."; exit 1; }
[ -f "$KEYS" ] || { echo "STOPPED: $KEYS is missing."; exit 1; }
"$PY" -c 'import langfuse' 2>/dev/null || { echo "STOPPED: the langfuse package is not installed for $PY. Run:  $PY -m pip install --user langfuse"; exit 1; }
if [ "$NEED_LOCAL" = "1" ]; then
  [ -f benchmark/private/run.env ] || { echo "STOPPED: the local Oracle is not running (benchmark/private/run.env is missing). Start benchmark/tools/run_oracle_local.command first and leave it open."; exit 1; }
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
  # Port 5432 of the dev database: reachable? (a plain connection test; the host is read from the address and never printed)
  "$PY" -I -c 'import os, socket, sys
from urllib.parse import urlparse
u = urlparse(os.environ["BENCHMARK_SOURCES_DATABASE_URL"])
try:
    socket.create_connection((u.hostname, u.port or 5432), timeout=8).close()
except OSError:
    sys.exit(1)' || { echo "STOPPED: this network does not reach the dev database on port 5432 (try a hotspot, as run_oracle_local.command says). Nothing was spent."; exit 1; }
fi

# The run id must NOT change when a later part starts on another UTC day (a date in the id opened a NEW folder when the screen launcher was resumed after midnight, 23 Dec 2026).
# First start: bm-run1-<UTC date>, written to the pointer file once your word is accepted; every later start reads it back (so phase 2 continues phase 1 whatever the day).
# RUN_ID=... must equal the remembered id (a different one is refused: both parts share one run); to begin another run, NEW_RUN=1 RUN_ID=... or delete the pointer file.
RUN_ID_FILE="${RUN_ID_FILE:-$REPO/data/benchmark/runs/.run1_id}"
if [ -n "${RUN_ID:-}" ]; then
  RUN_ID_NOTE="the run id you gave"
  # Both parts of run 1 must share ONE id. A different id than the one remembered would open a second run folder: refused unless you say so (NEW_RUN=1).
  if [ -s "$RUN_ID_FILE" ] && [ "$(head -1 "$RUN_ID_FILE" | tr -d '[:space:]')" != "$RUN_ID" ] && [ "${NEW_RUN:-}" != "1" ]; then
    echo "STOPPED: the run in progress is $(head -1 "$RUN_ID_FILE" | tr -d '[:space:]') (data/benchmark/runs/.run1_id) but RUN_ID says $RUN_ID."
    echo "         Both parts of run 1 must use one run id. To really begin another run: NEW_RUN=1 RUN_ID=$RUN_ID ./run_full.command (or delete that file)."
    exit 1
  fi
elif [ -s "$RUN_ID_FILE" ]; then RUN_ID="$(head -1 "$RUN_ID_FILE" | tr -d '[:space:]')"; RUN_ID_NOTE="continuing the run recorded in data/benchmark/runs/.run1_id"
else RUN_ID="bm-run1-$(date -u +%Y%m%d)"; RUN_ID_NOTE="a new run"; fi
[[ "$RUN_ID" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "STOPPED: the run id is not a plain name (letters, digits, dot, dash, underscore)."; exit 1; }
RUN_DIR="data/benchmark/runs/$RUN_ID"
echo "Run id: $RUN_ID   ($RUN_DIR)   [$RUN_ID_NOTE]"
"$PY" -B -m benchmark.run_state --run-dir "$RUN_DIR" || true                  # free: how many answers this run id already holds (api / local)
echo
# D72/D73, D111: the classic MeatCODE cells search with keyword terms frozen from earlier drafts (chosen before the run, no answer read). The question file may hold questions
# whose terms are in two earlier folders; they are merged first (first folder with a file made for exactly this question text wins), then frozen. Free, no model call.
# The same run id freezes the same files again without change; another draft or label in an already frozen folder is refused.
DRAFT_DIR="$REPO/benchmark/private/probes/condensed_terms_draft3_21dec"
DRAFT_HISTORY="$REPO/benchmark/private/probes/condenser_selection_history_21dec.json"
NEW_TERMS_DIR="${NEW_TERMS_DIR:-$REPO/data/benchmark/runs/bm-qscreen-20261222-1530/condenser}"
QUESTIONS="${QUESTIONS:-$REPO/benchmark/private/questions/oracle_run1_questions_DRAFT.jsonl}"
QARG=(--questions "$QUESTIONS")                                          # the stages read the same file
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
echo "=== the keyword terms of the classic cells (free; no model call) ==="
MERGED="$RUN_DIR/condenser_source"
"$PY" -B -m benchmark.screen merge-terms --questions "$QUESTIONS" --from "$DRAFT_DIR" --from "$NEW_TERMS_DIR" --out "$MERGED" --record "$RUN_DIR/condenser_merge.json" || { echo "STOPPED: not every question has usable keyword terms (see above); nothing was spent."; exit 1; }
"$PY" -B -m benchmark.condenser freeze --from "$MERGED" --questions "$QUESTIONS" --run-dir "$RUN_DIR" --label "draft 3" --history "$DRAFT_HISTORY" --allow-mixed || { echo "STOPPED: the keyword terms could not be frozen (see above); nothing was spent."; exit 1; }
echo
echo "=== the plan for part $PART (free; nothing is spent by this) ==="
PLAN_OUT="$(mktemp)"
"$PY" -B -m benchmark.full_run plan --live --confirm-spend --run-id "$RUN_ID" "${QARG[@]}" ${CELLARG[@]+"${CELLARG[@]}"} ${T3[@]+"${T3[@]}"} 2>&1 | tee "$PLAN_OUT"
[ "${PIPESTATUS[0]}" -eq 0 ] || { rm -f "$PLAN_OUT"; echo "STOPPED: the plan failed (see above)."; exit 1; }
echo
if [ "$PART" = "api" ] || [ "$PART" = "all" ]; then
  echo "GOOGLE: the Gemini cells search with Google; the project's DAILY limit must be above the number of searches the plan counts:"
  grep -m1 "Google Search grounding" "$PLAN_OUT" | cut -c1-400 | sed 's/^ */  /' || true
  grep -q "Google Search grounding" "$PLAN_OUT" || echo "  (the plan above has no Google line: read its totals before you go on)"
  echo "        Lior raised the limit to about 2,500 a day on 23 Dec (his own action, not verified by this launcher). The answers stage does not check it and a cut-off day loses answers."
  echo
fi
rm -f "$PLAN_OUT"
echo "Keep the lid OPEN and the Mac on POWER until this window says finished."
# The battery check: on battery the warning waits for your Enter (plug in first, or press Enter again to go on anyway). Free, reads only the power state.
while command -v pmset >/dev/null 2>&1 && pmset -g batt | head -1 | grep -q "Battery Power"; do
  echo "WARNING: this Mac is running on BATTERY."
  read -r -p "Plug in the charger and press Enter (Enter with the charger still out goes on anyway; Ctrl+C = stop). " _
  pmset -g batt | head -1 | grep -q "Battery Power" && { echo "Still on battery: going on because you pressed Enter."; break; }
done
echo
echo "What to run (type the word, then Enter; anything else stops here and nothing is spent):"
case "$PART" in
  api)   echo "  ANSWERS-API   = preflight, references, the answers of the 9 API cells and the run check of those cells; no judge (cost and time in the plan above)" ;;
  local) echo "  ANSWERS-LOCAL = preflight, references, the answers of the 4 local Oracle cells, then the run check of ALL 13 cells; no judge (cost and time in the plan above)" ;;
  all)   echo "  ANSWERS = preflight, references, the answers and the run check (the plan above gives cost and time); stops BEFORE the judge"
         echo "  ALL     = everything: those, then the judge (cost and time in the plan above), the scores and the report" ;;
esac
read -r -p "Word: " WORD
case " $WORDS " in
  *" $WORD "*) [ -n "$WORD" ] || { echo "Nothing was started and nothing was spent."; exit 0; } ;;
  *) echo "Nothing was started and nothing was spent."; exit 0 ;;
esac

mkdir -p "$(dirname "$RUN_ID_FILE")" && printf '%s\n' "$RUN_ID" > "$RUN_ID_FILE"      # your word is accepted: this run id is now the run in progress
CAFFEINATE=""
command -v caffeinate >/dev/null 2>&1 && CAFFEINATE="caffeinate -is"      # -i: no idle sleep, -s: no system sleep while on power; both end with the run
BASE=(--live --confirm-spend --run-id "$RUN_ID" "${QARG[@]}" ${T3[@]+"${T3[@]}"})
rc=0
if [ "$WORD" = "ALL" ]; then
  $CAFFEINATE "$PY" -B -m benchmark.full_run all "${BASE[@]}"
  rc=$?
else
  for STAGE in preflight references answers check; do
    echo; echo "##### $STAGE #####"
    if [ "$STAGE" = "check" ]; then
      $CAFFEINATE "$PY" -B -m benchmark.full_run "$STAGE" "${BASE[@]}" ${CHECKARG[@]+"${CHECKARG[@]}"}
    else
      $CAFFEINATE "$PY" -B -m benchmark.full_run "$STAGE" "${BASE[@]}" ${CELLARG[@]+"${CELLARG[@]}"}
    fi
    rc=$?
    if [ $rc -ne 0 ]; then echo "STOPPED at $STAGE (exit code $rc). Read the lines above; the same launcher resumes what is missing."; break; fi
  done
fi
echo; echo "Run finished with exit code $rc (0 = clean). The run folder: $RUN_DIR"
if [ $rc -eq 0 ]; then
  case "$WORD" in
    ANSWERS-API)   echo "Part api is done. Next: start this launcher again, choose local (the rig window, port 5432 and neonctl are needed), type ANSWERS-LOCAL. The judge has NOT run." ;;
    ANSWERS-LOCAL) echo "Part local is done and the run check of all 13 cells passed. The judge has NOT run. Later: start this launcher, choose all and type ALL (it skips the finished answers)." ;;
    ANSWERS)       echo "The judge has NOT run. Start this launcher again, choose all and type ALL (or run: python3 -m benchmark.full_run score --live --confirm-spend --run-id $RUN_ID) when you decide to." ;;
  esac
fi
read -r -p "Press Enter to close this window. " _
exit $rc
