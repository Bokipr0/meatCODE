#!/bin/bash
# Last updated: 2026-12-21 22:22 UTC · Claude (Sonnet 5.5, advisory) · note on D86 (this one-off sends every tab to the ONE sheet you paste; the Judge sheet / results sheet routing is `python3 -m benchmark.sheet_sync sync <run folder> --only scores` with the keys file) · earlier 2026-12-21 13:25 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: double-click launcher that pushes the score-stage REHEARSAL's results to a SEPARATE new Google Sheet (Lior's decision, 21 Dec); free, contains no secret
# ============================================================================
# NOTE (D86, 21 Dec): this one-off was made before the benchmark had a Judge sheet and a results sheet. It sets only BENCHMARK_SHEET_ID to the sheet you paste, so EVERY tab goes to
# that one sheet. For the real routing (the results sheet gets only the parameters and cells tabs) use: python3 -m benchmark.sheet_sync sync <run folder> --only scores --keys-file benchmark/private/benchmark_keys.env
# ============================================================================
# push_rehearsal_to_new_sheet.command: sends the answers, scores, judge-setup, cells and references tabs of the score-stage rehearsal
# (data/benchmark/runs/bm-rehearsal-score-20261221) to a NEW Google Sheet that is NOT the benchmark's main sheet. FREE: only Google Sheets calls.
#
# One-time, by hand (two minutes):
#   1. In Google Sheets make a new empty spreadsheet (any name, for example "MeatCODE benchmark rehearsal").
#   2. Click Share and add the same service-account address you added to the main benchmark sheet, as Editor. (This window prints the address
#      below, in this window only, so you can copy it; it is never written to a file or a log.)
#   3. Copy the spreadsheet's address from the browser (or just the long id in it).
# Then double-click this file and paste the address when it asks. The address is typed into this window only: it is NOT saved in a file and
# NOT sent to Claude; the main sheet's address in benchmark/private/benchmark_keys.env is not touched or used here.
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
KEYS="$REPO/benchmark/private/benchmark_keys.env"
RUN="$REPO/data/benchmark/runs/bm-rehearsal-score-20261221"
QUESTIONS="$REPO/benchmark/private/rehearsal/q_inv-02.jsonl"
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found."; read -r -p "Press Enter to close this window. " _; exit 1; }
[ -f "$KEYS" ] || { echo "STOPPED: $KEYS is missing."; read -r -p "Press Enter to close this window. " _; exit 1; }
[ -f "$RUN/scoring/scores.jsonl" ] || { echo "STOPPED: the rehearsal has no scores yet ($RUN/scoring/scores.jsonl). Ask Claude to finish the rehearsal first."; read -r -p "Press Enter to close this window. " _; exit 1; }

# The key file's path comes from the keys file; the main sheet's id is NOT read.
KEYFILE="$(grep -m1 '^BENCHMARK_SHEET_KEY_FILE=' "$KEYS" | cut -d= -f2- | tr -d "'\"")"
export BENCHMARK_SHEET_KEY_FILE="$KEYFILE"
"$PY" - <<'PYEOF'
import json, os
from pathlib import Path
p = Path(os.environ.get("BENCHMARK_SHEET_KEY_FILE") or "benchmark/private/google_sheets_key.json").expanduser()
try:
    who = json.loads(p.read_text(encoding="utf-8")).get("client_email", "")
    print("Share the new spreadsheet, as Editor, with this address (shown only here):\n    %s\n" % who if who else "Could not read the service-account address from the key file.\n")
except (OSError, ValueError):
    print("Could not read the key file to show the service-account address; use the same one you gave the main sheet.\n")
PYEOF
read -r -p "Paste the address (or the id) of the NEW spreadsheet and press Enter (empty = stop): " NEW
[ -n "$NEW" ] || { echo "Stopped; nothing was sent."; read -r -p "Press Enter to close this window. " _; exit 0; }
export BENCHMARK_SHEET_ID="$NEW"
echo
echo "=== free check: is the key accepted and the new sheet reachable? ==="
"$PY" -B -m benchmark.sheet_sync check || { echo "The check failed: is the new spreadsheet shared with the service account as Editor? Nothing was sent."; read -r -p "Press Enter to close this window. " _; exit 1; }
echo
echo "=== sending the rehearsal's tabs to the new sheet ==="
"$PY" -B -m benchmark.sheet_sync sync "$RUN" --questions "$QUESTIONS"
rc=$?
echo
[ $rc -eq 0 ] && echo "Done: open the new spreadsheet; the tabs start with bm-rehearsal-score-20261221 (answers, scores, judge-setup, cells, references)." || echo "The send stopped with exit code $rc (read the lines above)."
read -r -p "Press Enter to close this window. " _
exit $rc
