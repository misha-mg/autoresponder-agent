#!/usr/bin/env bash
# Headless runner: follows state/inbox.jsonl and hands every new line to Claude Code (`claude -p`) or Codex
# (`codex exec`) running in this project. Use it when no interactive session is open (Codex always, Claude optionally).
#
#   scripts/dispatch.sh                 # engine from config (dispatch.engine), follows new lines
#   scripts/dispatch.sh --engine codex
#   scripts/dispatch.sh --test          # hands the last inbox line once and exits
#
# The agent runs with the project instructions (AGENTS.md / CLAUDE.md) and the skills in .agents/skills.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CONFIG="$ROOT/config/autoresponder.json"
INBOX="$ROOT/state/inbox.jsonl"
LOG="$ROOT/state/dispatch.log"
ENGINE=""
TEST=0
while [ $# -gt 0 ]; do
  case "$1" in
    --engine) ENGINE="$2"; shift 2 ;;
    --test) TEST=1; shift ;;
    *) echo "unknown arg $1" >&2; exit 64 ;;
  esac
done
cfg() { python3 -c "import json,sys;d=json.load(open('$CONFIG'));v=d.get('dispatch',{}).get('$1','$2');print(str(v).lower() if isinstance(v,bool) else v)"; }
[ -n "$ENGINE" ] || ENGINE="$(cfg engine claude)"
RESUME="$(cfg resume true)"
CLAUDE_MODEL="$(cfg claude_model '')"
CODEX_MODEL="$(cfg codex_model '')"
mkdir -p "$ROOT/state"; touch "$INBOX"
cd "$ROOT"

PROMPT_HEAD='You are the autoresponder (read AGENTS.md, skill autoresponder, skill talk-like-me). Headless run: handle this inbox line per skill autoresponder, then stop. You cannot ask the owner anything now: anything that needs the owner becomes a draft in state/drafts.md plus scripts/notify.sh. Inbox line:'

run_agent() {
  local line="$1" prompt
  prompt="$PROMPT_HEAD
$line"
  echo "$(date -u +%FT%TZ) -> $ENGINE" >>"$LOG"
  case "$ENGINE" in
    claude)
      local args=(-p --permission-mode acceptEdits
        --allowedTools "Read,Write,Edit,Bash(scripts/notify.sh:*),Bash(date:*),Bash(sleep:*),mcp__whatsapp__*,mcp__telegram__*")
      [ "$RESUME" = "true" ] && args+=(--continue)
      [ -n "$CLAUDE_MODEL" ] && args+=(--model "$CLAUDE_MODEL")
      claude "${args[@]}" "$prompt" >>"$LOG" 2>&1 || echo "claude exit $?" >>"$LOG"
      ;;
    codex)
      local args=(--sandbox workspace-write -C "$ROOT")
      [ -n "$CODEX_MODEL" ] && args+=(-m "$CODEX_MODEL")
      if [ "$RESUME" = "true" ] && [ -f "$ROOT/state/.codex-started" ]; then
        codex exec resume --last "$prompt" >>"$LOG" 2>&1 || echo "codex exit $?" >>"$LOG"
      else
        codex exec "${args[@]}" "$prompt" >>"$LOG" 2>&1 && touch "$ROOT/state/.codex-started" || echo "codex exit $?" >>"$LOG"
      fi
      ;;
    *) echo "unknown engine $ENGINE" >&2; exit 64 ;;
  esac
}

if [ "$TEST" = 1 ]; then
  line="$(tail -n 1 "$INBOX")"
  [ -n "$line" ] || { echo "inbox is empty" >&2; exit 1; }
  run_agent "$line"
  exit 0
fi

# One agent run at a time; lines that arrive meanwhile queue up in the pipe.
tail -n0 -F "$INBOX" | while IFS= read -r line; do
  [ -n "$line" ] && run_agent "$line"
done
