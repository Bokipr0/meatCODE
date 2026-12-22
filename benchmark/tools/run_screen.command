#!/bin/bash
# Last updated: 2026-12-22 23:45 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: D99 screening test launcher (answers of three MeatCODE cells on the screened questions, focused judge on two parameters, retrieval-only look at the improved graph cell, pass-rule report)
# ============================================================================
# run_screen.command: the SCREENING TEST of the answerable questions of run 1 (D99, decided by Lior, 22 Dec 2026: "screen now, fixes in parallel"). It is NOT run 1 and its
# numbers are never ranked: its own run folder, its answers are never used for the references or the key-point pool of run 1. It spends real money (the plan below prints
# the estimate; the hard caps are 4 USD for the answers and 1 USD for the judge, 5 USD in all). NOTHING is spent until you type the word it asks for.
#
# What it does (the questions are read from a PRIVATE file; this public script holds no question, id or term):
#   1. copies the keyword terms the earlier screening run already made for these questions into the new run folder (free, no model call; the answers stage reads them as cache),
#   2. prints the plan (free), then waits for your word,
#   3. SCREEN: the read-only provenance proof, the answers of the three cells (classic full corpus, classic partial corpus, the SERVER graph cell) at one repetition on the
#      shared prompt as the file stands now, the run check, the retrieval-only look at the improved local graph cell on all the candidates (no answer call: embedding and
#      reranker calls, cents), the judge on two parameters only (QL-B1 and QN-S3), and the report with the pass rule. The report is <run folder>/screen_report.md
#      (private: the run folder is git-ignored and nothing here is committed).
#
# Before you start (the same as the mock and run 1):
#   1. The local Oracle must be running in its own window (benchmark/tools/run_oracle_local.command, left open). The first step is the read-only provenance proof; a FAIL
#      stops the run before any spend.
#   2. Plug in the charger and keep the lid OPEN until this window says finished.
#   3. Use a network that lets the dev database through on port 5432 (not eduroam). This launcher tests the port before it asks for your word.
#   4. No push-kg and no push to dev or lightrag-sandbox while it runs.
#   5. neonctl must be signed in (it fetches the graph store's address for the retrieval look; kept in this window only, never printed).
#
# Look at the plan only (nothing is started, nothing is spent):  ./run_screen.command plan
# Resume: the same launcher on the same day (same run id) only does what is missing or failed. Run id: bm-qscreen2-<UTC date>, or RUN_ID=... ./run_screen.command
# Keys come from benchmark/private/benchmark_keys.env (read by the python code; names and values are never printed).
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
"$PY" -c 'import psycopg2' 2>/dev/null || { echo "STOPPED: psycopg2 is not installed for $PY (the retrieval look reads two databases with it)."; exit 1; }
# The two database addresses of the retrieval look: fetched here, exported for this window only, never printed or written.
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

RUN_ID="${RUN_ID:-bm-qscreen2-$(date -u +%Y%m%d)}"
RUN_DIR="data/benchmark/runs/$RUN_ID"
echo "Run id: $RUN_ID   ($RUN_DIR)"
echo
# The private inputs: the screened questions, the wider candidate list for the retrieval look, and the earlier screening run that already holds the keyword terms.
SCREEN_FROM="${SCREEN_FROM:-$REPO/data/benchmark/runs/bm-qscreen-20261222-1530}"
QUESTIONS="${QUESTIONS:-$SCREEN_FROM/screen_five.jsonl}"
CANDIDATES="${CANDIDATES:-$SCREEN_FROM/screen_questions.jsonl}"
CELLS="oracle:classic-full,oracle:classic-partial,oracle:graph"
[ -f "$QUESTIONS" ] && [ -f "$CANDIDATES" ] && [ -d "$SCREEN_FROM/condenser" ] || { echo "STOPPED: the screened questions, the candidate list or the keyword files of the earlier screening run are missing ($SCREEN_FROM)."; exit 1; }
# One answers and one answers-cost cap for every stage: the plan, the answers and the run check all see the same grid (one repetition, no references, no sheet).
STAGEARGS=(--run-id "$RUN_ID" --cells "$CELLS" --repetitions 1 --questions "$QUESTIONS" --no-references --sheet off --answers-max-cost 4 --max-cost 1)
COMMON=(--live --confirm-spend "${STAGEARGS[@]}")

echo "=== the keyword terms (free; no model call) ==="
"$PY" -B -m benchmark.screen prepare --questions "$QUESTIONS" --from-run "$SCREEN_FROM" --run-dir "$RUN_DIR" || { echo "STOPPED: the keyword terms are not ready (see above); nothing was spent."; exit 1; }
echo
echo "=== the plan (free; nothing is spent by this) ==="
"$PY" -B -m benchmark.full_run plan "${COMMON[@]}" || { echo "STOPPED: the plan failed (see above)."; exit 1; }
NQ="$(grep -c . "$QUESTIONS")"; NC="$(echo "$CELLS" | awk -F, '{print NF}')"
echo
echo "=== what the screen really spends (read this instead of the judge lines of the plan above) ==="
echo "  The plan above prices the FULL three-pass judge of run 1; the screen does not use it. The judge here is asked about two parameters only:"
"$PY" -B -m benchmark.focus plan --params QL-B1,QN-S3 --answers "$((NQ * NC))" --groups "$NQ" || true
echo "  Hard caps: answers 4.00 USD, judge 1.00 USD, 5.00 USD in all. The keyword terms are copied, not made again (no model call): ignore the NOT FROZEN line of the plan, the"
echo "  answers stage reads the copied files as its cache. The retrieval look adds cents."
echo "  The pass rule and the report are in benchmark/screen.py; the report is written to $RUN_DIR/screen_report.md."
if [ "${1:-}" = "plan" ]; then echo; echo "Plan only: nothing was started and nothing was spent."; exit 0; fi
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
echo "  SCREEN = the provenance proof, the answers of three cells, the run check, the retrieval look, the focused judge and the report (the caps above)"
read -r -p "Word: " WORD
[ "$WORD" = "SCREEN" ] || { echo "Nothing was started and nothing was spent."; exit 0; }

CAFFEINATE=""
command -v caffeinate >/dev/null 2>&1 && CAFFEINATE="caffeinate -is"      # -i: no idle sleep, -s: no system sleep while on power; both end with the run
rc=0
for STAGE in preflight answers check; do
  echo; echo "##### $STAGE #####"
  $CAFFEINATE "$PY" -B -m benchmark.full_run "$STAGE" "${COMMON[@]}"
  rc=$?
  if [ $rc -ne 0 ]; then echo "STOPPED at $STAGE (exit code $rc). Read the lines above; the same launcher resumes what is missing."; break; fi
done
if [ $rc -eq 0 ]; then
  echo; echo "##### retrieval look at the improved graph cell (no answer call) #####"
  $CAFFEINATE "$PY" -B -m benchmark.screen retrieval --live --candidates "$CANDIDATES" --terms-dir "$SCREEN_FROM/condenser" --out "$RUN_DIR/screen_retrieval.json" \
    || echo "NOTE: the retrieval look did not finish (see above); the answers and their report go on without it."
  echo; echo "##### focused judge (QL-B1 and QN-S3 only) #####"
  $CAFFEINATE "$PY" -B -m benchmark.screen score --live --confirm-spend --run-dir "$RUN_DIR" --questions "$QUESTIONS" --max-cost 1.0 --workers 16
  rc=$?
  if [ $rc -ne 0 ]; then echo "The judge stage ended with exit code $rc (1 = some recipe calls failed, listed above). The same launcher asks again only for what is missing."; fi
  echo; echo "##### report #####"
  "$PY" -B -m benchmark.screen report --run-dir "$RUN_DIR" --questions "$QUESTIONS" --retrieval "$RUN_DIR/screen_retrieval.json" || echo "NOTE: the report could not be written (see above)."
fi
echo; echo "Screen finished with exit code $rc (0 = clean). The run folder: $RUN_DIR  ·  the report: $RUN_DIR/screen_report.md  ·  tell the session that owns the questions."
read -r -p "Press Enter to close this window. " _
exit $rc
