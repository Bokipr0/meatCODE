#!/bin/bash
# Last updated: 2026-12-21 21:21 UTC · Claude (Sonnet 5.5, advisory 2) · D82 no pool stage (a pool needs two cells), stage loop instead of `all` · earlier 2026-12-21 21:18 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D82): double-click launcher of the CALIBRATION run (the judge model answers the 5 run questions x 3 repetitions, then the full score stage): shows the plan, needs a typed word before any spend; contains no secret
# ============================================================================
# run_calibration.command: the calibration run (D82, Lior 21 Dec). The judge model itself (DeepSeek V4.1 Flash 1214 through DeepInfra, reasoning on, no web search) answers the 5
# run-1 questions three times each (15 answers); the same judge then scores them in the full score stage (so its scores include SELF-JUDGING). It is a CALIBRATION cell: it is shown
# beside the ranked cells and never ranked; run 1 stays 12 cells / 180 answers. The cost is about 0.7 USD (answers about 0.05, judge about 0.6; the plan below prints its own
# estimate) and it takes minutes. NOTHING is spent until you type the word it asks for.
#
# Before you start: nothing else is needed (no Oracle, no Render, no dev database). It uses the DeepInfra key of benchmark/private/benchmark_keys.env (the judge's own key).
#
# What you get: data/benchmark/runs/<run id>/report.md with a section "The calibration cell (not ranked)": its index, its self-judged scores and, per parameter, the gap against the
# ranked cells. A calibration run on its own has no ranked cell in the same folder: to read it beside run 1 (or the smoke run) afterwards, run
#     python3 -m benchmark.report --run data/benchmark/runs/<calibration run id> --compare-to data/benchmark/runs/<other run id>
# (or set COMPARE_TO=<that folder> before starting this launcher and it does it at the end).
#
# NO key-point pool here: the pool of key points (QN-S1, QN-B5) is built from the answers of at least two cells, and this run has one. So this launcher skips the pool stage and
# those two parameters are left out of the calibration cell's index (a missing reference is never a zero; the report says so). To score them against the SAME pool as the 12 cells,
# the calibration answers are scored again with run 1's frozen pool after run 1 (about 0.6 USD): not part of this launcher.
#
# Resume: the same launcher on the same day (same run id) only does what is missing or failed. Run id: bm-calib-<UTC date of the first start>, or RUN_ID=... ./run_calibration.command
# Options (environment): SHEET=off keeps this run out of the live Google Sheets (default auto: on for a live run, as in the full run); MAX_JUDGE_USD=2.0 is the cap on the judge spend.
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
KEYS="$REPO/benchmark/private/benchmark_keys.env"
CELL="deepseek-v4.1-flash-1214:high"                  # the calibration cell (its record id is calibration:deepinfra:deepseek-v4.1-flash-1214:high)
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found (the python with the anthropic package)."; exit 1; }
[ -f "$KEYS" ] || { echo "STOPPED: $KEYS is missing."; exit 1; }
"$PY" -c 'import langfuse' 2>/dev/null || { echo "STOPPED: the langfuse package is not installed for $PY. Run:  $PY -m pip install --user langfuse"; exit 1; }

RUN_ID="${RUN_ID:-bm-calib-$(date -u +%Y%m%d)}"
SHEET="${SHEET:-auto}"
MAX_JUDGE_USD="${MAX_JUDGE_USD:-2.0}"
echo "Run id: $RUN_ID   (data/benchmark/runs/$RUN_ID)"
echo
echo "=== the plan (free; nothing is spent by this) ==="
"$PY" -B -m benchmark.full_run plan --live --confirm-spend --run-id "$RUN_ID" --cells "$CELL" --sheet "$SHEET" --max-cost "$MAX_JUDGE_USD" || { echo "STOPPED: the plan failed (see above)."; exit 1; }
echo
echo "This is a CALIBRATION run: the judge model answers and is judged by itself; its cell is never ranked."
echo
echo "What to run (type the word, then Enter; anything else stops here and nothing is spent):"
echo "  CALIBRATE = preflight, references, the answers, the run check, the score stage and the report (no pool stage, see above; cost and time in the plan above)"
read -r -p "Word: " WORD
case "$WORD" in
  CALIBRATE) ;;
  *) echo "Nothing was started and nothing was spent."; exit 0 ;;
esac

CAFFEINATE=""
command -v caffeinate >/dev/null 2>&1 && CAFFEINATE="caffeinate -is"      # no idle sleep while the run goes; ends with it
rc=0
for STAGE in preflight references answers check score report; do
  echo; echo "##### $STAGE #####"
  $CAFFEINATE "$PY" -B -m benchmark.full_run "$STAGE" --live --confirm-spend --run-id "$RUN_ID" --cells "$CELL" --sheet "$SHEET" --max-cost "$MAX_JUDGE_USD"
  rc=$?
  if [ $rc -ne 0 ]; then echo "STOPPED at $STAGE (exit code $rc). Read the lines above; the same launcher resumes what is missing."; break; fi
done
if [ $rc -eq 0 ] && [ -n "${COMPARE_TO:-}" ]; then
  if [ -f "$COMPARE_TO/scoring/results.json" ]; then
    echo; echo "##### the report read beside another run (COMPARE_TO) #####"
    "$PY" -B -m benchmark.report --run "data/benchmark/runs/$RUN_ID" --compare-to "$COMPARE_TO"
  else
    echo "COMPARE_TO has no scoring/results.json: the report was not read beside another run."
  fi
fi
echo; echo "Calibration run finished with exit code $rc (0 = clean). The run folder: data/benchmark/runs/$RUN_ID  (report.md inside)"
read -r -p "Press Enter to close this window. " _
exit $rc
