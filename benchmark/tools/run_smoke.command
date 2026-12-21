#!/bin/bash
# Last updated: 2026-12-21 09:09 UTC · Claude (Sonnet 5.5, advisory 2) · keeps the Mac awake (caffeinate), says lid open and on power, warns on battery until Enter (advisory's note, D58 clamshell sleep) · earlier 2026-12-20 16:42 UTC · Claude (Sonnet 5.5, advisory) · D50: seven lanes (comment only) · earlier double-click launcher of the live smoke test: Langfuse on, all lanes at once, works with or without the Oracle; contains no secret
# ============================================================================
# run_smoke.command: the live smoke test, ONE question on EVERY adapter at the same time (the seven lanes of the full run), then the judge,
# then the scoring recipes on one real answer. About 15 minutes and about 2 USD. Langfuse tracing is ON (the traces appear in your Langfuse
# project). Loads the keys from benchmark/private/benchmark_keys.env (names and values are never printed).
#
# Guide (one page): benchmark/SMOKE_TEST_GUIDE.md
#
# The three MeatCODE cells need the local Oracle (benchmark/tools/run_oracle_local.command, left open in another window) and a network that lets
# the dev database through on port 5432. If it is not running, this launcher offers to test the ten model cells and the judge first.
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
KEYS="$REPO/benchmark/private/benchmark_keys.env"
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found (the python with the anthropic package)."; exit 1; }
[ -f "$KEYS" ] || { echo "STOPPED: $KEYS is missing."; exit 1; }
"$PY" -c 'import langfuse' 2>/dev/null || { echo "STOPPED: the langfuse package is not installed for $PY. Run:  $PY -m pip install --user langfuse"; exit 1; }
ONLY=""
if [ -f benchmark/private/run.env ]; then
  echo "The local Oracle is running: the test covers the 10 model cells, the 3 MeatCODE cells and the judge."
else
  echo "The local Oracle is NOT running (benchmark/private/run.env is missing)."
  echo "Enter = test the 10 model cells and the judge now (the 3 MeatCODE cells wait until the Oracle runs). Ctrl+C = stop, start the Oracle first."
  ONLY="--only anthropic,openai,google,judge"
fi
echo "This is the LIVE smoke test: about 2 USD and about 15 minutes. Langfuse is on."
echo "Keep the lid OPEN and the Mac on POWER until this window says finished: a sleep cuts the connections and the answers in flight are lost (it cost the Opus high answer once)."
# The battery check: on battery the warning waits for your Enter (plug in first, or press Enter again to go on anyway). Free, reads only the power state.
while command -v pmset >/dev/null 2>&1 && pmset -g batt | head -1 | grep -q "Battery Power"; do
  echo "WARNING: this Mac is running on BATTERY."
  read -r -p "Plug in the charger and press Enter (Enter with the charger still out goes on anyway; Ctrl+C = stop). " _
  pmset -g batt | head -1 | grep -q "Battery Power" && { echo "Still on battery: going on because you pressed Enter."; break; }
done
read -r -p "Press Enter to start, or Ctrl+C to stop. " _
set -a; source "$KEYS"; set +a
CAFFEINATE=""
command -v caffeinate >/dev/null 2>&1 && CAFFEINATE="caffeinate -is"      # -i: no idle sleep, -s: no system sleep while on power; both end with the test
$CAFFEINATE "$PY" -m benchmark.smoke --live --confirm-spend --langfuse --mode together $ONLY \
  --questions benchmark/private/questions/oracle_run1_questions_DRAFT.jsonl --question-id inv-02 \
  --system-file benchmark/private/prompts/shared_prompt_DRAFT.txt --score
rc=$?
echo; echo "Smoke test finished with exit code $rc. Read the last line 'SMOKE RESULT' (pass or warn is fine; FAIL means tell Claude)."
echo "Langfuse: open https://cloud.langfuse.com, project 'My Project', Tracing: one trace per model answer should be there."
read -r -p "Press Enter to close this window. " _
exit $rc
