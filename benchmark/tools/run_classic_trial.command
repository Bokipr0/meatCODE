#!/bin/bash
# Last updated: 2026-12-21 14:58 UTC · Claude (Sonnet 5.5, advisory) · NEW (D75, Lior's approval of the small live trial): double-click launcher of the 4-answer classic-cell trial with FROZEN keywords
# ============================================================================
# run_classic_trial.command: the small live trial of the two classic MeatCODE cells with the frozen keywords (D72/D73). It does, in this order:
#   0. checks (free): the local Oracle is running AND loaded the keyword patch (restart run_oracle_local.command once if not), the keys file, Langfuse;
#   1. the read-only provenance proof (Render dev service / Neon dev branch / hosted graph); a FAIL stops here, nothing is spent;
#   2. makes the trial's own run folder, writes the trial's 2 questions into it and FREEZES the draft-3 keywords for them (no model call, no key, free);
#   3. shows the plan and asks for a TYPED WORD before any spend (anything else stops, nothing is spent);
#   4. runs 2 classic cells (full, partial) x 2 questions x 1 repetition = 4 answers on the local Oracle, spend cap 0.30 USD (no new answer starts once the
#      cap is reached; at most one answer already running finishes), Langfuse ON (hashes only), the Google Sheet OFF;
#   5. runs the trial check (counts and yes/no only, no text) and, when present, the BM session's verifier on the run folder.
# Keep the lid OPEN and the Mac on power. Everything it writes is under data/benchmark/runs/ (git-ignored). The run id is its own, not part of the 180.
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
ENVF="$REPO/benchmark/private/run.env"
KEYS="$REPO/benchmark/private/benchmark_keys.env"
QUESTIONS="$REPO/benchmark/private/questions/oracle_run1_questions_DRAFT.jsonl"
PROMPT="$REPO/benchmark/private/prompts/shared_prompt_DRAFT.txt"
FROZEN_FROM="$REPO/benchmark/private/probes/condensed_terms_draft3_21dec"
HISTORY="$REPO/benchmark/private/probes/condenser_selection_history_21dec.json"
VERIFY="$REPO/benchmark/private/smoke3/verify_smoke3.py"
RIG_LOG="${BENCHMARK_WORK_DIR:-$HOME/meatcode-benchmark-run}/server.log"
CAP="0.30"
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found."; exit 1; }
[ -f "$QUESTIONS" ] && [ -f "$PROMPT" ] && [ -d "$FROZEN_FROM" ] && [ -f "$HISTORY" ] || { echo "STOPPED: the questions file, the shared prompt or the frozen draft-3 keyword files are missing."; exit 1; }
[ -f "$KEYS" ] || { echo "STOPPED: $KEYS is missing (it holds the Anthropic, Langfuse and sheet settings)."; exit 1; }
"$PY" -c 'import langfuse' 2>/dev/null || { echo "STOPPED: the langfuse package is not installed for $PY. Run:  $PY -m pip install --user langfuse"; exit 1; }
if [ ! -f "$ENVF" ]; then
  echo "STOPPED: the local Oracle is not running (benchmark/private/run.env is missing)."
  echo "Double-click benchmark/tools/run_oracle_local.command, leave its window open until it says it is ready, then double-click this file again."
  read -r -p "Press Enter to close this window. " _; exit 1
fi
if ! grep -q "keyword patch for the classic cells installed" "$RIG_LOG" 2>/dev/null; then
  echo "STOPPED: the local Oracle window was started BEFORE the keyword patch existed (or its log cannot be read: $RIG_LOG)."
  echo "Close that window (Ctrl+C in it), double-click benchmark/tools/run_oracle_local.command again, wait until it is ready, then double-click this file again."
  read -r -p "Press Enter to close this window. " _; exit 1
fi
echo "0/5  The local Oracle runs and has loaded the keyword patch."
"$PY" benchmark/tools/oracle_local.py preflight --env "$ENVF" --wait 60 || { echo "STOPPED: the Oracle did not answer its preflight. Look at its window."; read -r -p "Press Enter to close this window. " _; exit 1; }
if pmset -g batt 2>/dev/null | head -1 | grep -q "Battery Power"; then
  echo "WARNING: the Mac is on BATTERY. Plug it in and keep the lid open until this says Done (a closed lid cuts the connection)."
fi
RUN="bm-classic-trial-$(date -u +%Y%m%d-%H%M)"
OUT="$REPO/data/benchmark/runs/$RUN"
TMP="$(mktemp -d)"
echo
echo "1/5  Proof: do the MeatCODE cells come from the Render service's code and the Neon corpus? (read-only, free)"
"$PY" benchmark/tools/provenance_check.py --out "$TMP/oracle_provenance_start.json"
prc=$?
if [ $prc -ne 0 ]; then echo "STOPPED: the proof did not pass (exit code $prc). Nothing was spent. Tell Claude the lines above."; read -r -p "Press Enter to close this window. " _; exit $prc; fi
echo
echo "2/5  The trial's own run folder and the frozen keywords (free: no model call, no key)"
mkdir -p "$OUT" || exit 1
"$PY" -I - "$QUESTIONS" "$OUT/trial_questions.jsonl" <<'PYEOF' || { echo "STOPPED: could not write the trial's questions."; exit 1; }
import json, sys
rows = {}
for line in open(sys.argv[1], encoding="utf-8"):
    if line.strip():
        r = json.loads(line); rows[str(r["id"])] = r
want = ["inv-02", "inv-42"]
missing = [w for w in want if w not in rows]
if missing:
    sys.exit("missing question(s): %s" % missing)
open(sys.argv[2], "w", encoding="utf-8").write("".join(json.dumps({"id": w, "text": rows[w]["text"]}, ensure_ascii=False) + "\n" for w in want))
print("trial questions: %s" % ", ".join(want))
PYEOF
"$PY" -B -m benchmark.condenser freeze --from "$FROZEN_FROM" --questions "$OUT/trial_questions.jsonl" --run-dir "$OUT" --label "draft 3" --history "$HISTORY" \
  || { echo "STOPPED: the keywords could not be frozen. Nothing was spent. Tell Claude the lines above."; read -r -p "Press Enter to close this window. " _; exit 1; }
echo
echo "3/5  THE PLAN (nothing has been spent yet)"
echo "   cells        classic full and classic partial (the two classic MeatCODE cells, on the local Oracle)"
echo "   questions    2 (inv-02 should retrieve papers on both cells; inv-42 names an invented compound and should retrieve none)"
echo "   answers      2 x 2 x 1 repetition = 4"
echo "   keywords     frozen from draft 3, through the question-words filter: NO model call by the condenser, cost 0"
echo "   expected     about 0.15 to 0.35 USD for the 4 answers (earlier classic answers without sources cost 0.03 to 0.04 each; with sources they cost more)"
echo "   spend cap    $CAP USD: no new answer starts once it is reached; the answer already running finishes (at most about 0.1 USD more)"
echo "   Langfuse     on (hashes only, no text)      Google Sheet: off      run folder: data/benchmark/runs/$RUN"
echo
echo "What to do (type the word, then Enter; anything else stops here and nothing is spent):"
echo "  TRIAL = run the 4 answers now"
read -r -p "Word: " WORD
case "$WORD" in
  TRIAL) ;;
  *) echo "Nothing was started and nothing was spent."; read -r -p "Press Enter to close this window. " _; exit 0 ;;
esac
set -a; source "$KEYS"; set +a
echo
echo "4/5  LIVE: 4 answers on the local Oracle (about 2 to 5 minutes)"
caffeinate -i "$PY" -B -m benchmark.run_pilot --live --confirm-spend --cells oracle:classic-full,oracle:classic-partial --questions "$OUT/trial_questions.jsonl" \
  --system-file "$PROMPT" --repetitions 1 --max-answers 4 --max-cost "$CAP" --lanes 1 --sheet off --run-id "$RUN" --out "$OUT" --oracle-env "$ENVF" 2>&1 | grep -v "ydantic\|__pydantic"
src=${PIPESTATUS[0]}
cp "$TMP/oracle_provenance_start.json" "$OUT/" 2>/dev/null
echo
echo "5/5  The trial check (counts and yes/no only, no text)"
"$PY" -I benchmark/tools/classic_trial_check.py "$OUT" --questions "$OUT/trial_questions.jsonl" --expect-sources inv-02 --expect-no-sources inv-42 --cap "$CAP" | tee "$OUT/trial_check.txt"
crc=${PIPESTATUS[0]}
if [ -f "$VERIFY" ]; then
  echo
  echo "---- the BM verifier (Langfuse hashes, prompt, answers; read-only) ----"
  "$PY" "$VERIFY" "$RUN" --cells meatcode:meatcode:classic-full:high,meatcode:meatcode:classic-partial:high --no-sheet 2>&1 | tail -25
fi
echo
echo "Done (run exit code $src, check exit code $crc; 0 = clean). Tell Claude: the lines above, mainly the line 'TRIAL RESULT' and the cost lines."
echo "The Oracle window is still open: Ctrl+C there stops it and deletes its run file."
read -r -p "Press Enter to close this window. " _
exit $src
