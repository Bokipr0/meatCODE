#!/bin/bash
# Last updated: 2026-12-21 08:51 UTC · Claude (Sonnet 5.5, advisory) · D61: Langfuse ON and sheet ON (BM-folder request, for the smoke-v3 verifier); keys sourced from benchmark_keys.env · earlier 2026-12-21 08:44 UTC · Claude (Sonnet 5.5, advisory) · NEW (D61): proof + first live trial of the three MeatCODE cells; double-click launcher; contains no secret
# ============================================================================
# run_oracle_smoke.command: proves where the MeatCODE cells' answers come from, then tries them live. Start the Oracle FIRST in its own window
# (benchmark/tools/run_oracle_local.command, left open). This launcher then:
#   1. waits for that Oracle and asks it for its version, health and graph (free);
#   2. runs the read-only provenance proof (benchmark/tools/provenance_check.py): the Oracle's server code, database and hosted graph against the Render
#      dev service and the Neon dev branch; a FAIL stops here, nothing is spent;
#   3. asks for your Enter, then runs ONE question on the THREE MeatCODE cells (classic full, classic partial, graph): 3 answers, about 3 to 4 USD
#      (Sonnet 5.5 at high effort, billed to the benchmark Anthropic key), about 5 to 10 minutes; Langfuse is ON (one trace per Oracle lane) and the Google Sheet
#      is ON (two tabs named after the run id), as in smoke test 3;
#   4. runs the proof again at the end (a Render redeploy during the run would show) and prints counts only (no answer text, no question text).
# The answers go to data/benchmark/runs/bm-oracle-smoke-<time>/ (git-ignored; its own run id, not part of the 180). The three cells share ONE lane (as the full run
# does by default); SPLIT_ORACLE=1 gives the graph cell its own lane. Keep the lid OPEN and the Mac on power.
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
ENVF="$REPO/benchmark/private/run.env"
QUESTIONS="$REPO/benchmark/private/questions/oracle_run1_questions_DRAFT.jsonl"
PROMPT="$REPO/benchmark/private/prompts/shared_prompt_DRAFT.txt"
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found."; exit 1; }
KEYS="$REPO/benchmark/private/benchmark_keys.env"
[ -f "$QUESTIONS" ] && [ -f "$PROMPT" ] || { echo "STOPPED: the questions file or the shared prompt is missing."; exit 1; }
[ -f "$KEYS" ] || { echo "STOPPED: $KEYS is missing (it holds the Langfuse and sheet settings)."; exit 1; }
"$PY" -c 'import langfuse' 2>/dev/null || { echo "STOPPED: the langfuse package is not installed for $PY. Run:  $PY -m pip install --user langfuse"; exit 1; }
RUN="bm-oracle-smoke-$(date -u +%Y%m%d-%H%M)"
OUT="$REPO/data/benchmark/runs/$RUN"
TMP="$(mktemp -d)"
if pmset -g batt 2>/dev/null | grep -q "Battery Power"; then
  echo "WARNING: the Mac is on BATTERY. Plug it in and keep the lid open until this says Done (a closed lid cuts the connection)."
fi
echo "1/4  Waiting for the local Oracle (start benchmark/tools/run_oracle_local.command in another window and leave it open)..."
n=0
while [ ! -f "$ENVF" ]; do
  n=$((n+1)); [ $n -gt 120 ] && { echo "STOPPED: no Oracle after 10 minutes."; exit 1; }
  [ $((n % 6)) -eq 0 ] && echo "   still waiting ($((n*5)) s)..."
  sleep 5
done
"$PY" benchmark/tools/oracle_local.py preflight --env "$ENVF" --wait 120 || { echo "STOPPED: the Oracle did not answer its preflight. Look at its window."; exit 1; }
echo
echo "2/4  Proof: do the MeatCODE cells come from the Render service's code and the Neon corpus? (read-only)"
"$PY" benchmark/tools/provenance_check.py --out "$TMP/oracle_provenance_start.json"
prc=$?
if [ $prc -ne 0 ]; then echo "STOPPED: the proof did not pass (exit code $prc). Nothing was spent. Tell Claude the lines above."; read -r -p "Press Enter to close this window. " _; exit $prc; fi
echo
echo "3/4  LIVE trial: 1 question on the 3 MeatCODE cells = 3 answers, about 3 to 4 USD, about 5 to 10 minutes. Langfuse is on; the sheet is on (two tabs named $RUN)."
read -r -p "Press Enter to start, or Ctrl+C to stop. " _
mkdir -p "$OUT" || exit 1
set -a; source "$KEYS"; set +a
SPLIT=""; [ "${SPLIT_ORACLE:-}" = "1" ] && SPLIT="--split-oracle"
caffeinate -i "$PY" -m benchmark.smoke --live --confirm-spend --only oracle --langfuse --sheet on $SPLIT --run-id "$RUN" --out "$OUT" \
  --questions "$QUESTIONS" --question-id inv-02 --system-file "$PROMPT" 2>&1 | grep -v "ydantic\|__pydantic"
src=${PIPESTATUS[0]}
echo
echo "4/4  The proof again, at the end of the run"
cp "$TMP/oracle_provenance_start.json" "$OUT/" 2>/dev/null
"$PY" benchmark/tools/provenance_check.py --out "$OUT/oracle_provenance_end.json"
echo
echo "---- the three answers (counts only, no text) ----"
"$PY" -I - "$OUT/answers.jsonl" <<'PYEOF'
import json, sys
try:
    rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
except OSError:
    rows = []
if not rows:
    print("no answers were written")
for r in rows:
    c = r.get("cost_usd") or {}; s = r.get("settings") or {}; corp = s.get("corpus") or {}
    print("%-40s %-9s %5.0f s $%.3f | sources %d citations %d | server commit %s | pool %s papers %s manifest %s | errors %d" % (
        r.get("cell_id", "?").split("meatcode:")[-1], r.get("status"), r.get("latency_s") or 0, c.get("total", 0) or 0,
        len(r.get("sources") or []), len(r.get("citations") or []), str(s.get("server_commit") or "?")[:12],
        corp.get("corpus_id", "?"), corp.get("papers", "?"), str(corp.get("manifest_sha256") or "-")[:12], len(r.get("errors") or [])))
    for e in (r.get("errors") or [])[:2]:
        print("    error:", str(e)[:200])
PYEOF
echo
echo "Done (smoke exit code $src, proof exit code $prc). Tell Claude: the lines above plus the line 'SMOKE RESULT' are all that is needed."
echo "Langfuse: one trace per Oracle answer (open https://cloud.langfuse.com, Tracing). Sheet: two tabs named $RUN (delete them later if you do not want them)."
echo "The Oracle window is still open: Ctrl+C there stops it and deletes its run file."
read -r -p "Press Enter to close this window. " _
exit $src
