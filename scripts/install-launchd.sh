#!/usr/bin/env bash
# macOS: installs the watcher (and optionally the headless dispatcher) as user LaunchAgents.
#   scripts/install-launchd.sh                 # watcher only (interactive Claude session reads the inbox)
#   scripts/install-launchd.sh --dispatch      # watcher + headless dispatcher (claude -p / codex exec)
#   scripts/install-launchd.sh --uninstall
# Linux: see docs/02-running.md for systemd user units.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LA="$HOME/Library/LaunchAgents"
UID_N="$(id -u)"
PATH_VAL="$(dirname "$(command -v node)"):/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

plist() { # label, program args...
  local label="$1"; shift
  local args=""; for a in "$@"; do args+="    <string>$a</string>
"; done
  cat >"$LA/$label.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array>
$args  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATH_VAL</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$ROOT/state/$label.out.log</string>
  <key>StandardErrorPath</key><string>$ROOT/state/$label.err.log</string>
</dict></plist>
EOF
  launchctl bootout "gui/$UID_N/$label" 2>/dev/null || true
  launchctl bootstrap "gui/$UID_N" "$LA/$label.plist"
  echo "loaded $label"
}

if [ "${1:-}" = "--uninstall" ]; then
  for l in local.autoresponder.watch local.autoresponder.dispatch; do
    launchctl bootout "gui/$UID_N/$l" 2>/dev/null || true; rm -f "$LA/$l.plist"; echo "removed $l"
  done
  exit 0
fi
[ -f "$ROOT/config/autoresponder.json" ] || { echo "run scripts/setup.sh first" >&2; exit 1; }
mkdir -p "$LA" "$ROOT/state"
plist local.autoresponder.watch "$(command -v python3)" "$ROOT/scripts/watch.py"
[ "${1:-}" = "--dispatch" ] && plist local.autoresponder.dispatch /bin/bash "$ROOT/scripts/dispatch.sh"
echo "logs: $ROOT/state/*.log"
