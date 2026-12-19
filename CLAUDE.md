@AGENTS.md

## Claude Code specifics

- Skills live in `.agents/skills` (`.claude/skills` is a symlink to it).
- Interactive mode: arm one Monitor on the inbox (see skill `autoresponder`, "Event stream").
- `scripts/hooks/guard-send.py` is a PreToolUse hook (see `.claude/settings.json`) that blocks sends to chats
  outside the config. If it blocks you, do not try another tool or chat to get around it: tell the owner.
