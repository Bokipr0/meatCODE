#!/bin/bash
# Last updated: 2026-12-19 UTC · Claude (Fable 5.2) for Lior · runs autocommit.py once a minute
HERE="$(cd "$(dirname "$0")" && pwd)"
while true; do /usr/bin/python3 "$HERE/autocommit.py" >/dev/null 2>&1; sleep 60; done
