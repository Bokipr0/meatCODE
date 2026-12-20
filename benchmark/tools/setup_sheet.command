#!/bin/bash
# Last updated: 2026-12-20 15:55 UTC · Claude (Sonnet 5.5, advisory 2) · NEW: double-click, guided one-time setup of the live Google Sheet (D46)
# ============================================================================
# setup_sheet.command: the whole Google setup in one window. It opens the Google pages in order, waits for the service-account key you
# download, moves it into benchmark/private/ (mode 600), copies the address to share the sheet with onto your clipboard, reads the sheet's
# address from your clipboard, saves it in benchmark/private/benchmark_keys.env, and runs the free check (nothing is written, nothing is spent).
# The key text and the sheet's address are never printed. Safe to run again: it continues where the files are.
# Afterwards, to re-check at any time: benchmark/tools/check_sheet.command
# ============================================================================
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
PY=/usr/local/bin/python3
cd "$REPO" || exit 1
[ -x "$PY" ] || { echo "STOPPED: $PY not found (the python the benchmark launchers use)."; read -r -p "Press Enter to close this window. " _; exit 1; }
"$PY" -m benchmark.sheet_sync setup
rc=$?
echo
read -r -p "Press Enter to close this window. " _
exit $rc
