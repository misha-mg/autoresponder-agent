#!/usr/bin/env bash
# Checks prerequisites, creates config/state, and registers the two MCP servers for Claude Code and Codex.
#   scripts/setup.sh            # check + print what would be done
#   scripts/setup.sh --apply    # also run the `claude mcp add` / `codex mcp add` commands
# Paths come from config/autoresponder.json (channels.whatsapp.db -> the whatsapp-mcp checkout,
# channels.telegram.mcp_dir -> the telegram-mcp checkout).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APPLY=0; [ "${1:-}" = "--apply" ] && APPLY=1
cd "$ROOT"
ok() { printf '  ok   %s\n' "$1"; }
bad() { printf '  MISS %s\n' "$1"; MISSING=1; }
MISSING=0

echo "1. Tools"
for t in python3 node git; do command -v $t >/dev/null && ok "$t" || bad "$t"; done
command -v uv >/dev/null && ok "uv (WhatsApp MCP server)" || bad "uv: brew install uv"
command -v go >/dev/null && ok "go (WhatsApp bridge)" || bad "go: brew install go"
HAVE_CLAUDE=0; HAVE_CODEX=0
command -v claude >/dev/null && { ok "claude $(claude --version 2>/dev/null | head -1)"; HAVE_CLAUDE=1; } || echo "  --   claude not installed (optional)"
command -v codex >/dev/null && { ok "codex $(codex --version 2>/dev/null | head -1)"; HAVE_CODEX=1; } || echo "  --   codex not installed (optional)"
[ $HAVE_CLAUDE = 1 ] || [ $HAVE_CODEX = 1 ] || bad "need at least one of claude / codex"

echo "2. Config"
mkdir -p state && chmod 700 state
if [ ! -f config/autoresponder.json ]; then
  cp config/autoresponder.example.json config/autoresponder.json
  echo "  new  config/autoresponder.json created from the example: edit owner, chats, paths"
else ok "config/autoresponder.json"; fi
chmod 600 config/autoresponder.json
WA_DB=$(python3 -c "import json,os;print(os.path.expanduser(json.load(open('config/autoresponder.json'))['channels']['whatsapp']['db']))")
TG_DIR=$(python3 -c "import json,os;print(os.path.expanduser(json.load(open('config/autoresponder.json'))['channels']['telegram']['mcp_dir']))")
WA_REPO="$(cd "$(dirname "$WA_DB")/../.." 2>/dev/null && pwd || true)"

echo "3. WhatsApp (lharries/whatsapp-mcp)"
if [ -n "$WA_REPO" ] && [ -d "$WA_REPO/whatsapp-mcp-server" ]; then ok "checkout $WA_REPO"; else bad "checkout: see docs/01-setup.md step 2 (db path in config: $WA_DB)"; fi
[ -f "$WA_DB" ] && ok "bridge store $WA_DB" || bad "bridge store not found (start the bridge and scan the QR)"

echo "4. Telegram (misha-mg/telegram-mcp)"
[ -f "$TG_DIR/dist/server.js" ] && ok "built $TG_DIR" || bad "telegram-mcp not built in $TG_DIR (npm install && npm run build)"
[ -f "$TG_DIR/.env" ] && ok ".env present" || bad "$TG_DIR/.env missing (copy .env.example, fill API id/hash)"
if [ -f "$TG_DIR/.env" ]; then
  grep -q '^TELEGRAM_MCP_ENABLE_DRAFTS=true' "$TG_DIR/.env" && ok "drafts enabled" || echo "  --   TELEGRAM_MCP_ENABLE_DRAFTS is not true (drafts stay local only)"
  grep -q '^TELEGRAM_MCP_ENABLE_SEND=true' "$TG_DIR/.env" && ok "send enabled" || echo "  --   TELEGRAM_MCP_ENABLE_SEND is not true (agent can never send on Telegram)"
fi

echo "5. MCP registration"
WA_CMD=(uv --directory "$WA_REPO/whatsapp-mcp-server" run main.py)
TG_CMD=(node "$TG_DIR/dist/server.js")
CMDS=()
[ $HAVE_CLAUDE = 1 ] && CMDS+=("claude mcp add --scope user whatsapp -- ${WA_CMD[*]}" "claude mcp add --scope user telegram -- ${TG_CMD[*]}")
[ $HAVE_CODEX = 1 ] && CMDS+=("codex mcp add whatsapp -- ${WA_CMD[*]}" "codex mcp add telegram -- ${TG_CMD[*]}")
for c in "${CMDS[@]}"; do
  if [ $APPLY = 1 ]; then echo "  run  $c"; eval "$c" || echo "  (failed or already registered)"; else echo "  todo $c"; fi
done
[ $APPLY = 1 ] || echo "  (re-run with --apply to execute these)"

echo "6. Voice"
if grep -q '{{OWNER}}' .agents/skills/talk-like-me/SKILL.md; then echo "  todo talk-like-me is a template: open claude/codex here and say \"build my voice\""; else ok "talk-like-me built"; fi

echo
[ $MISSING = 0 ] && echo "Ready. Next: scripts/install-launchd.sh (watcher), see docs/02-running.md" || echo "Fix the MISS lines, then run again."
