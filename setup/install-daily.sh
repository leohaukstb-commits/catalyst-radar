#!/bin/zsh
# Sets up the daily run (7:30 am) as a macOS background job (launchd).
# Turn off: launchctl bootout gui/$(id -u)/local.catalyst-radar.daily
set -e
PROJECT="$(cd "$(dirname "$0")/.." && pwd)"
PL="$HOME/Library/LaunchAgents/local.catalyst-radar.daily.plist"
mkdir -p "$PROJECT/data" "$HOME/Library/LaunchAgents"
cat > "$PL" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.catalyst-radar.daily</string>
  <key>ProgramArguments</key><array><string>$PROJECT/daily.sh</string></array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>7</integer><key>Minute</key><integer>30</integer></dict>
  <key>StandardErrorPath</key><string>$PROJECT/data/launchd-error.log</string>
</dict>
</plist>
PLIST
launchctl bootout "gui/$(id -u)/local.catalyst-radar.daily" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PL"
echo "Installed: daily at 7:30 am → $PROJECT/daily.sh (log: data/run.log)"
