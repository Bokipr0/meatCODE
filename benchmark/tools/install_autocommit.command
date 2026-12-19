#!/bin/bash
# Last updated: 2026-12-19 UTC · Claude (Fable 5.2) for Lior · installs (or reinstalls) the background job that commits benchmark/ to GitHub dev
# Double-click to install. To stop it:  launchctl bootout gui/$(id -u)/org.meatcode.benchmark-autocommit
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BENCH="$(dirname "$HERE")"
LABEL=org.meatcode.benchmark-autocommit
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>/usr/bin/python3</string><string>$HERE/autocommit.py</string></array>
  <key>StartInterval</key><integer>60</integer>
  <key>RunAtLoad</key><true/>
  <key>WatchPaths</key><array><string>$BENCH</string></array>
  <key>ThrottleInterval</key><integer>20</integer>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:/opt/homebrew/bin</string></dict>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/meatcode-benchmark-autocommit.log</string>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/meatcode-benchmark-autocommit.log</string>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Installed. Log: benchmark/private/autocommit.log"
