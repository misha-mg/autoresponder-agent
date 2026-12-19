#!/usr/bin/env bash
# Tell the owner something needs attention: macOS notification and/or ntfy push (config "notify").
#   scripts/notify.sh "Client group: draft ready"
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MSG="${1:-autoresponder}"
CONFIG="$ROOT/config/autoresponder.json"
read -r MACOS NTFY < <(python3 -c "import json;n=json.load(open('$CONFIG')).get('notify',{});print('1' if n.get('macos',True) else '0', n.get('ntfy_url') or '-')" 2>/dev/null || echo "1 -")
if [ "$MACOS" = 1 ] && command -v osascript >/dev/null; then
  osascript -e "display notification $(printf '%s' "$MSG" | python3 -c 'import json,sys;print(json.dumps(sys.stdin.read()))') with title \"Autoresponder\"" || true
fi
if [ "$NTFY" != "-" ]; then
  curl -fsS -m 10 -H "Title: Autoresponder" --data-binary "$MSG" "$NTFY" >/dev/null || true
fi
echo "$(date -u +%FT%TZ) $MSG" >>"$ROOT/state/notify.log"
