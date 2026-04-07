#!/usr/bin/env bash
# Installs a LaunchAgent so Fiboflow FastAPI stays up (login + auto-restart on crash).
# No --reload — restarts only happen when the process exits.
#
# Usage:
#   chmod +x scripts/install-macos-api-launchagent.sh
#   ./scripts/install-macos-api-launchagent.sh
#
# Stop / disable:
#   launchctl bootout "gui/$(id -u)" ~/Library/LaunchAgents/com.fiboflow.api.plist 2>/dev/null
#   rm -f ~/Library/LaunchAgents/com.fiboflow.api.plist

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SERVER="$ROOT/server"
PY="$SERVER/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
  PY="$(command -v python3)"
fi

if [[ ! -x "$PY" ]]; then
  echo "No Python: create server/.venv (see README) or install python3" >&2
  exit 1
fi

if [[ ! -f "$SERVER/main.py" ]]; then
  echo "Expected server at $SERVER" >&2
  exit 1
fi

AGENTS="$HOME/Library/LaunchAgents"
PLIST="$AGENTS/com.fiboflow.api.plist"
LOG_DIR="$HOME/Library/Logs"
mkdir -p "$AGENTS" "$LOG_DIR"

cat >"$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.fiboflow.api</string>
  <key>WorkingDirectory</key>
  <string>$SERVER</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>-m</string>
    <string>uvicorn</string>
    <string>main:app</string>
    <string>--host</string>
    <string>0.0.0.0</string>
    <string>--port</string>
    <string>8000</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ThrottleInterval</key>
  <integer>10</integer>
  <key>StandardOutPath</key>
  <string>$LOG_DIR/fiboflow-api.log</string>
  <key>StandardErrorPath</key>
  <string>$LOG_DIR/fiboflow-api.err.log</string>
</dict>
</plist>
EOF

# Replace running agent if present
DOMAIN="gui/$(id -u)"
launchctl bootout "$DOMAIN" "$PLIST" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$PLIST"

echo "Installed $PLIST and started com.fiboflow.api"
echo "Logs: $LOG_DIR/fiboflow-api.log (stderr: fiboflow-api.err.log)"
echo "Stop:  launchctl bootout \"$DOMAIN\" \"$PLIST\""
