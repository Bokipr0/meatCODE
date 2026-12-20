#!/bin/bash
# Last updated: 2026-12-20 14:55 UTC · Claude (Sonnet 5.5, advisory) · --mode together (all lanes at once, about 15 minutes) · earlier 2026-12-20 14:47 UTC · Claude (Sonnet 5.5, advisory) · NEW: double-click launcher of the live smoke test (D39: Lior starts it himself); contains no secret
# ============================================================================
# run_smoke.command: the live smoke test, ONE question on EVERY adapter, then the judge, then the scoring recipes on one real answer.
# Costs about 2 USD and takes about 15 minutes (all six lanes at once, exactly like the full run, then the judge stage; `--mode together`: one lane that fails
# never stops the others). Loads the keys from benchmark/private/benchmark_keys.env (names and values are never printed).
#
# Before: start the local Oracle in another Terminal window (benchmark/tools/run_oracle_local.command) and leave it open. Without it the
# three MeatCODE cells fail (the other families still run and are reported).
# After: read the report it prints (smoke_report.json, numbers and flags only), then, if it is clean:
#   cd to the meatCODE folder, then:  /usr/local/bin/python3 -m benchmark.full_run plan   and then   all --live --confirm-spend
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
KEYS="$REPO/benchmark/private/benchmark_keys.env"
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found (the python with the anthropic package)."; exit 1; }
[ -f "$KEYS" ] || { echo "STOPPED: $KEYS is missing."; exit 1; }
[ -f benchmark/private/run.env ] || echo "NOTE: benchmark/private/run.env is missing, so the local Oracle is not running: the three MeatCODE cells will fail in this test."
echo "This is the LIVE smoke test (about 2 USD: one question on every model, the Oracle cells, the judge)."
read -r -p "Press Enter to start, or Ctrl+C to stop. " _
set -a; source "$KEYS"; set +a
"$PY" -m benchmark.smoke --live --confirm-spend \
  --questions benchmark/private/questions/oracle_run1_questions_DRAFT.jsonl --question-id inv-02 \
  --system-file benchmark/private/prompts/shared_prompt_DRAFT.txt --score --mode together
rc=$?
echo; echo "Smoke test finished with exit code $rc."
read -r -p "Press Enter to close this window. " _
exit $rc
