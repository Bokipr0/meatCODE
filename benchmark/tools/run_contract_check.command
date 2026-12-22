#!/bin/bash
# Last updated: 2026-12-22 16:35 UTC · Claude (Sonnet 5.5, advisory) · NEW (D102): ONE live answer on the server graph cell, to see how the answer contract (D95) behaves now that the shared prompt no longer asks for an opening line
# ============================================================================
# run_contract_check.command: the live check Lior chose on 22 Dec 2026 (D102). The server Graph Oracle's answer contract says "begin with the opening line the system
# message asks for"; the edited shared prompt (D101) asks for none. This asks ONE question on the server graph cell (oracle:graph) with the CURRENT shared prompt and
# prints COUNTS ONLY about how the answer opens (words in the first line, whether it is a reading line). Claude then reads the answer in the private run folder and
# decides whether the contract needs the small follow-up patch. It is NOT part of run 1 (its own run id; Langfuse and the sheet are off).
#
# Cost: about 0.1 USD (the earlier one-answer sample was 0.099 USD), about 30 seconds. NOTHING is spent until you type the word it asks for.
#
# Before you start:
#   1. Start the local Oracle in its own window (benchmark/tools/run_oracle_local.command) and leave it open; it needs a network that lets the dev database through
#      on port 5432 (not eduroam). This launcher waits for it, asks it for its version and health (free) and runs the read-only provenance proof; a FAIL stops here.
#   2. Plug in the charger and keep the lid open until this window says finished.
# Keys come from benchmark/private/benchmark_keys.env (names and values are never printed).
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
ENVF="$REPO/benchmark/private/run.env"
KEYS="$REPO/benchmark/private/benchmark_keys.env"
QFILE="$REPO/benchmark/private/questions/smoke_question_17_DRAFT.jsonl"
QID="smk-17"
SYSTEM="$REPO/benchmark/private/prompts/shared_prompt_DRAFT.txt"
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found."; exit 1; }
[ -f "$QFILE" ] && [ -f "$SYSTEM" ] && [ -f "$KEYS" ] || { echo "STOPPED: the question file, the shared prompt or the keys file is missing under benchmark/private/."; exit 1; }
[ -f "$ENVF" ] || { echo "STOPPED: the local Oracle is not running (benchmark/private/run.env is missing). Start benchmark/tools/run_oracle_local.command first and leave it open."; read -r -p "Press Enter to close this window. " _; exit 1; }
RUN_ID="${RUN_ID:-bm-contractcheck-$(date -u +%Y%m%d-%H%M)}"
OUT="$REPO/data/benchmark/runs/$RUN_ID"
TMP="$(mktemp -d)"
echo "Run id: $RUN_ID   (data/benchmark/runs/$RUN_ID; outside run 1)"
echo
echo "1/3  The local Oracle: version, health, graph (free)"
"$PY" -B benchmark/tools/oracle_local.py preflight --env "$ENVF" --wait 60 || { echo "STOPPED: the Oracle did not answer its preflight. Look at its window. Nothing was spent."; read -r -p "Press Enter to close this window. " _; exit 1; }
echo
echo "2/3  Proof: do the MeatCODE cells come from the Render service's code and the Neon corpus? (read-only, free)"
"$PY" -B benchmark/tools/provenance_check.py --out "$TMP/provenance_start.json"
prc=$?
if [ $prc -ne 0 ]; then echo "STOPPED: the proof did not pass (exit code $prc). Nothing was spent. Tell Claude the lines above."; read -r -p "Press Enter to close this window. " _; exit $prc; fi
echo
echo "3/3  LIVE: ONE question on the server graph cell, the current shared prompt. About 0.1 USD, about 30 s. Keep the lid OPEN and the Mac on POWER until this says finished."
while command -v pmset >/dev/null 2>&1 && pmset -g batt | head -1 | grep -q "Battery Power"; do
  echo "WARNING: this Mac is running on BATTERY."
  read -r -p "Plug in the charger and press Enter (Enter with the charger still out goes on anyway; Ctrl+C = stop). " _
  pmset -g batt | head -1 | grep -q "Battery Power" && { echo "Still on battery: going on because you pressed Enter."; break; }
done
echo "What to run (type the word, then Enter; anything else stops here and nothing is spent):"
echo "  CHECK = ask the one question on the server graph cell now"
read -r -p "Word: " WORD
case "$WORD" in
  CHECK) ;;
  *) echo "Nothing was started and nothing was spent."; read -r -p "Press Enter to close this window. " _; exit 0 ;;
esac
mkdir -p "$OUT" || exit 1
set -a; source "$KEYS"; set +a
CAFFEINATE=""
command -v caffeinate >/dev/null 2>&1 && CAFFEINATE="caffeinate -is"
$CAFFEINATE "$PY" -B -m benchmark.smoke --live --confirm-spend --mode together --cells oracle:graph --only oracle --sheet off --run-id "$RUN_ID" --out "$OUT" \
  --questions "$QFILE" --question-id "$QID" --system-file "$SYSTEM" 2>&1 | grep -v "ydantic\|__pydantic"
src=${PIPESTATUS[0]}
cp "$TMP/provenance_start.json" "$OUT/" 2>/dev/null
echo
echo "---- how the answer opens (counts only; the text stays in the private run folder) ----"
"$PY" -I - "$OUT/answers.jsonl" <<'PYEOF'
import json, re, sys
try:
    rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
except OSError:
    rows = []
if not rows:
    print("no answer was written")
for r in rows:
    text = str(r.get("answer_text") or "")
    lines = [l for l in text.splitlines() if l.strip()]
    first = lines[0] if lines else ""
    c = r.get("cost_usd") or {}
    s = r.get("settings") or {}
    print("status %s | cost $%.3f | %.0f s | answer %d words | contract flag %s | stop reason %s" % (
        r.get("status"), (c.get("total", 0) or 0), r.get("latency_s") or 0, len(text.split()), s.get("answer_contract"), r.get("stop_reason") or s.get("stop_reason") or "?"))
    print("first line: %d words, %d sentence(s), %d citation mark(s), is a reading line: %s, is a heading: %s" % (
        len(first.split()), len(re.findall(r"[.!?](?:\s|$)", first)), len(re.findall(r"\[\d+\]", first)),
        "yes" if re.match(r"^[\W_]*we read this as\b", first, re.I) else "no", "yes" if re.match(r"^\s*(#|\*\*)", first) else "no"))
    print("lines before the first blank line: %d | model note present: %s" % (len(text.split("\n\n")[0].splitlines()), "yes" if re.search(r"^\W*MODEL NOTE\b", text, re.M | re.I) else "no"))
    for e in (r.get("errors") or [])[:2]:
        print("    error:", str(e)[:200])
PYEOF
echo
echo "Done (smoke exit code $src). Tell Claude: finished. Claude reads the answer in data/benchmark/runs/$RUN_ID and says whether the contract needs the follow-up patch."
echo "The Oracle window is still open: Ctrl+C there stops it and deletes its run file."
read -r -p "Press Enter to close this window. " _
exit $src
