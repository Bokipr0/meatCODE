#!/bin/bash
# Last updated: 2026-12-20 15:44 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: double-click launcher of the free check of the live Google Sheet (D46)
# ============================================================================
# check_sheet.command: is the Google Sheet set up right? FREE: one sign-in and one read of the sheet's tab list. Nothing is written, nothing
# is spent. It reads only the sheet lines (BENCHMARK_SHEET_ID, BENCHMARK_SHEET_KEY_FILE) of benchmark/private/benchmark_keys.env; the vendor
# keys in that file are not read. The sheet id, the key path and the key text are never printed.
#
# Setup steps (about ten minutes): benchmark/README.md, section "The live sheet".
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
KEYS="$REPO/benchmark/private/benchmark_keys.env"
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found (the python the benchmark launchers use)."; read -r -p "Press Enter to close this window. " _; exit 1; }
[ -f "$KEYS" ] || { echo "STOPPED: $KEYS is missing."; read -r -p "Press Enter to close this window. " _; exit 1; }
"$PY" -m benchmark.sheet_sync check --keys-file "$KEYS"
rc=$?
echo
if [ $rc -eq 0 ]; then
  echo "Done. 'pass' = the key is accepted and the sheet is reachable. 'warn ... not configured' = BENCHMARK_SHEET_ID is still empty."
else
  echo "The check FAILED. The line above says what to fix (setup steps: benchmark/README.md, section 'The live sheet'). Nothing was written anywhere."
fi
read -r -p "Press Enter to close this window. " _
exit $rc
