#!/bin/bash
# Last updated: 2026-12-19 UTC · Claude (Fable 5.2) for Lior · starts the benchmark auto-commit loop from a Terminal window (which may read Documents)
# Double-click after a restart of the Mac. One loop at a time; it runs until logout. Stop: pkill -f benchmark/tools/autocommit_loop
HERE="$(cd "$(dirname "$0")" && pwd)"
if pgrep -f "autocommit_loop.sh" >/dev/null; then echo "Already running."; exit 0; fi
nohup /bin/bash "$HERE/autocommit_loop.sh" >/dev/null 2>&1 &
disown
echo "Benchmark auto-commit started. Log: benchmark/private/autocommit.log"
