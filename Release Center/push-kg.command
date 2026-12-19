#!/bin/bash
# Last updated: 2026-12-01 UTC · Claude (Opus 5.5) · THE one button for the knowledge-graph environment: publishes everything listed in Release Center/kg-queue.txt (KG services, Graph Oracle changes for staging, the nightly backup job). Shows the list and asks before pushing. Never touches production except the backup files on main, and only if you answer y.
cd "$(dirname "$0")/.." || exit 1
python3 "Release Center/kg_publish.py"
echo; read -n1 -rp "Press any key to close."
