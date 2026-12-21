#!/bin/bash
# Last updated: 2026-12-21 22:50 UTC · Claude (Sonnet 5.5, advisory) · NEW (D82 smoke v4, D87 graph cell, D91 lane debug): double-click launcher of SMOKE V4: the practical question inv-17 on the three MeatCODE cells (classic full, classic partial, the new local graph), DeepSeek and GPT-6.2 Sol; a typed word before any spend; ends with the stage-by-stage diagnosis of where each MeatCODE answer fails; contains no secret
# ============================================================================
# run_smoke_v4.command: smoke test 4 (decided by Lior, D82 21 Dec; the new graph cell is D87). ONE question, ONE repetition, on:
#     oracle:classic-full, oracle:classic-partial      the product's classic route (the local Oracle must be running: run_oracle_local.command, left open)
#     local:graph-curated:high                         the new graph cell (benchmark-only, reads the curated graph store and the dev corpus READ-ONLY)
#     deepseek-v4.1-flash-1214:high                    the calibration cell (the judge model answering, no tools)
#     gpt-6.2-sol:low and :high                        OpenAI, both levels
# The question is inv-17 of the OFFICIAL run-1 questions file (a practical question, type PRAC, asks for a ranking): so --score runs the practical-only parameters (QL-S5, ST-B7) that never ran on a real answer.
# Then: the checks of the smoke test, the judge, the scoring recipes on one answer, and (your second typed word) the judge probes on these answers.
# At the end it prints WHERE each MeatCODE answer fails in the process (benchmark/lane_debug.py: condense, ask, retrieval, corpus, passages, answer, citations, time): free, reads the run folder only.
# Cost: the plan below prints its own estimate (the answers about 0.6 to 1 USD; the probes cap is 3 USD). NOTHING is spent until you type the word it asks for.
#
# Needs: the local Oracle running (benchmark/tools/run_oracle_local.command in another window) for the two classic cells; this network must let the dev database through on port 5432
# (the graph cell reads two databases); neonctl signed in (the graph store's address is fetched with it and kept in this window only, never printed or saved); .env.dev in the meatCODE folder.
# Without the Oracle it offers the other three cells only. Langfuse tracing is ON (the text of the question, the answer and the shared prompt goes to YOUR Langfuse project: BENCHMARK_LANGFUSE_TEXT=full, Lior 21 Dec).
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
KEYS="$REPO/benchmark/private/benchmark_keys.env"
QFILE="$REPO/benchmark/private/questions/oracle_run1_questions_DRAFT.jsonl"
SYSTEM="$REPO/benchmark/private/prompts/shared_prompt_DRAFT.txt"
QID="${QID:-inv-17}"
RUN_ID="${RUN_ID:-bm-smoke4-$(date -u +%Y%m%d-%H%M)}"
cd "$REPO" || exit 1
die() { printf '\nSTOPPED: %s\n' "$*" >&2; read -r -p "Press Enter to close this window. " _; exit 1; }
[ -x "$PY" ] || die "$PY not found (the python with the anthropic package)."
[ -f "$KEYS" ] || die "$KEYS is missing."
[ -f "$QFILE" ] || die "$QFILE is missing."
[ -f "$SYSTEM" ] || die "$SYSTEM is missing."
"$PY" -c 'import langfuse' 2>/dev/null || die "the langfuse package is not installed for $PY. Run:  $PY -m pip install --user langfuse"
"$PY" -c 'import psycopg2' 2>/dev/null || die "psycopg2 is not installed for $PY (the graph cell reads two databases with it)."
grep -q "\"id\": \"$QID\"" "$QFILE" || die "question $QID is not in the official questions file."

OTHER="local:graph-curated:high,deepseek-v4.1-flash-1214:high,gpt-6.2-sol:low,gpt-6.2-sol:high"
CELLS="oracle:classic-full,oracle:classic-partial,$OTHER"
if [ ! -f benchmark/private/run.env ]; then
  echo "The local Oracle is NOT running (benchmark/private/run.env is missing): the two classic cells cannot be asked."
  echo "Enter = test the other four cells now (graph, DeepSeek, GPT low and high). Ctrl+C = stop, start run_oracle_local.command first, then run this again."
  read -r -p "" _
  CELLS="$OTHER"
fi

export SMOKE4_CELLS="$CELLS"
set -a; source "$KEYS"; set +a
# The two database addresses of the graph cell: fetched here, exported for this window only, never printed or written.
if [ -z "${BENCHMARK_GRAPH_DATABASE_URL:-}" ]; then
  command -v neonctl >/dev/null 2>&1 || die "neonctl is not installed or not on the path (it fetches the graph store's address)."
  BENCHMARK_GRAPH_DATABASE_URL="$(neonctl connection-string br-crimson-fog-alm2s63w --project-id holy-mode-78356834 --database-name lightrag --role-name neondb_owner 2>/dev/null)"
  case "$BENCHMARK_GRAPH_DATABASE_URL" in postgres*) ;; *) die "neonctl did not give the graph store's address (sign in: neonctl auth).";; esac
  export BENCHMARK_GRAPH_DATABASE_URL
fi
if [ -z "${BENCHMARK_SOURCES_DATABASE_URL:-}" ]; then
  BENCHMARK_SOURCES_DATABASE_URL="$("$PY" -I -c 'import sys
for l in open(sys.argv[1], encoding="utf-8"):
    if l.startswith("DATABASE_URL="):
        print(l.split("=", 1)[1].strip().strip(chr(34)).strip(chr(39))); break' "$REPO/.env.dev")"
  case "$BENCHMARK_SOURCES_DATABASE_URL" in postgres*) ;; *) die ".env.dev has no DATABASE_URL (the dev corpus).";; esac
  export BENCHMARK_SOURCES_DATABASE_URL
fi

echo "Run id: $RUN_ID   (data/benchmark/runs/$RUN_ID)"
echo "Question: $QID of the official run-1 file (its text is never printed here)"
echo
echo "=== free checks of every lane (nothing is spent by this) ==="
"$PY" -B - <<'PYEOF'
import contextlib, sys
sys.path.insert(0, ".")
from benchmark import connect, run_pilot
import os
cells = run_pilot.parse_cells(os.environ.get("SMOKE4_CELLS", ""))
with contextlib.ExitStack() as st:
    worst = "pass"
    for lc in connect.check_lanes(cells, live=True, stack=st, judge=False):
        print("  " + lc.lane)
        for name, level, detail in lc.checks:
            print("     %-5s %-18s %s" % (level, name, str(detail)[:130]))
            if level == "FAIL":
                worst = "FAIL"
    sys.exit(1 if worst == "FAIL" else 0)
PYEOF
[ $? -eq 0 ] || die "a lane check FAILED (see above): nothing was asked, nothing was spent."
echo
echo "=== the plan (dry run on the same cells: fake servers, no cost) ==="
"$PY" -B -m benchmark.smoke --mode together --cells "$CELLS" --questions "$QFILE" --question-id "$QID" --system-file "$SYSTEM" --score --run-id "$RUN_ID-plan" --out "/tmp/$RUN_ID-plan" 2>&1 | grep -v "^ *$" | head -12
rm -rf "/tmp/$RUN_ID-plan"
echo
echo "This is the LIVE smoke test 4: about 0.6 to 1 USD for the answers, about 5 to 20 minutes. Langfuse is on (the text goes to your project)."
echo "Keep the lid OPEN and the Mac on POWER until this window says finished."
while command -v pmset >/dev/null 2>&1 && pmset -g batt | head -1 | grep -q "Battery Power"; do
  echo "WARNING: this Mac is running on BATTERY."
  read -r -p "Plug in the charger and press Enter (Enter with the charger still out goes on anyway; Ctrl+C = stop). " _
  pmset -g batt | head -1 | grep -q "Battery Power" && { echo "Still on battery: going on because you pressed Enter."; break; }
done
echo
echo "Cells: $CELLS"
echo "What to run (type the word, then Enter; anything else stops here and nothing is spent):"
echo "  SMOKE4 = the live smoke test with the judge and the scoring recipes on one answer, then the diagnosis of the MeatCODE answers"
read -r -p "Word: " WORD
case "$WORD" in
  SMOKE4) ;;
  *) echo "Nothing was started and nothing was spent."; read -r -p "Press Enter to close this window. " _; exit 0 ;;
esac

CAFFEINATE=""
command -v caffeinate >/dev/null 2>&1 && CAFFEINATE="caffeinate -is"
$CAFFEINATE "$PY" -B -m benchmark.smoke --live --confirm-spend --langfuse --mode together --cells "$CELLS" \
  --questions "$QFILE" --question-id "$QID" --system-file "$SYSTEM" --score --run-id "$RUN_ID"
rc=$?
echo; echo "Smoke test finished with exit code $rc. Read the last line 'SMOKE RESULT' (pass or warn is fine; FAIL means tell Claude)."
echo
echo "=== where the MeatCODE answers fail in the process (free; reads the run folder only) ==="
"$PY" -B -m benchmark.lane_debug "data/benchmark/runs/$RUN_ID" --questions-file "$QFILE"
echo
echo "A longer read of the same: python3 -m benchmark.lane_debug data/benchmark/runs/$RUN_ID --questions-file <questions file>"
echo "Langfuse: open https://cloud.langfuse.com, project 'My Project', Tracing: one trace per answer, with the text."
echo
echo "Optional second word: the judge probes on these answers (planted defects, padding, order swap; cap 3 USD; the numbers are not a gate, D35)."
read -r -p "Word (PROBES, or just Enter to skip): " WORD2
if [ "$WORD2" = "PROBES" ]; then
  $CAFFEINATE "$PY" -B -m benchmark.probes --answers "data/benchmark/runs/$RUN_ID" --questions "$QFILE" --n 6 --seed 21 --max-cost 3.0 \
    --out "data/benchmark/runs/$RUN_ID/probes" --run-id "$RUN_ID-probes" --live --confirm-spend
  echo "Probes finished with exit code $?. The report is in data/benchmark/runs/$RUN_ID/probes."
else
  echo "Probes skipped; nothing more was spent."
fi
read -r -p "Press Enter to close this window. " _
exit $rc
