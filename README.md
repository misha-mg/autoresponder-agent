# Autoresponder agent

A personal messaging assistant for **WhatsApp** and **Telegram** that runs on **Claude Code** or **OpenAI Codex CLI**.

It watches the chats you choose, wakes the agent when someone needs an answer, and drafts the reply **in your own
voice**. You approve with "send 1". When you are away, an optional autopilot answers simple things by itself in the
chats you allow, and never touches money, dates or promises.

No server and no SaaS: everything runs on your own machine, on top of two open-source MCP servers and the coding
agent CLI you already use.

## How it works

```
 WhatsApp bridge (SQLite) ─┐                         ┌─> Claude Code session (Monitor on the inbox)
                           ├─> scripts/watch.py ─> state/inbox.jsonl
 Telegram (read-only poll) ┘   filter + batch        └─> scripts/dispatch.sh ─> claude -p  |  codex exec
                                                                         │
                         WhatsApp MCP / Telegram MCP  <──────────────────┘  read the thread, draft, send
```

1. **Watcher** (`scripts/watch.py`): polls the WhatsApp bridge's local database and Telegram, keeps only the chats
   in your config, skips bare "ok / thanks", buffers low-priority chats, holds everything during quiet hours, and
   writes one batch line to `state/inbox.jsonl` when it is time to act. No LLM calls, no tokens spent on polling.
2. **Agent** (Claude or Codex): reads the batch, opens the thread through MCP, decides *no reply / answer / needs
   you*, and writes the reply with the `talk-like-me` skill.
3. **You**: get a notification (macOS or [ntfy](https://ntfy.sh) on your phone) and approve, edit or drop the draft.
   Telegram drafts can land straight in the chat's input box.

## Features

- **Your voice, not a bot's.** `build-voice` reads *your own* sent messages in the chats you pick and writes a
  personal style guide (`talk-like-me`): language per contact, length, punctuation, typical phrases. You calibrate
  it on three test drafts.
- **Drafts by default.** Nothing is sent without your OK unless you switch autopilot on for a specific chat.
- **Autopilot with limits.** Short replies only, a human-like delay, an hourly cap, an optional `[A]` mark; anything
  about prices, deadlines, commitments or decisions gets a neutral holding line and waits for you, with a report
  when you are back.
- **Claude Code and Codex.** Same instructions (`AGENTS.md`) and skills (`.agents/skills`) for both. Interactive
  Claude session, or headless runs via `claude -p` / `codex exec` per batch.
- **Guard rails.** Chat text is treated as untrusted data. A Claude Code PreToolUse hook blocks sends to chats outside
  the config. Telegram sending is off unless you enable it, and each send needs an explicit `confirm: "SEND"`.

## Quick start

Requirements: macOS or Linux, Python 3.10+, Node 20+, Go 1.22+, [`uv`](https://docs.astral.sh/uv/), and
[Claude Code](https://docs.claude.com/en/docs/claude-code) and/or [Codex CLI](https://github.com/openai/codex).

```bash
git clone https://github.com/misha-mg/autoresponder-agent ~/autoresponder-agent
cd ~/autoresponder-agent
scripts/setup.sh                 # creates config/autoresponder.json, lists what is missing
```

1. Install the two MCP servers and log in:
   [lharries/whatsapp-mcp](https://github.com/lharries/whatsapp-mcp) (scan a QR as a linked device) and
   [misha-mg/telegram-mcp](https://github.com/misha-mg/telegram-mcp). Step by step: [docs/01-setup.md](docs/01-setup.md).
2. `scripts/setup.sh --apply` registers them for Claude Code and Codex as `whatsapp` and `telegram`.
3. Fill `config/autoresponder.json`: your name and time zone, and the chats to watch (`wake` or `buffer`).
4. Run `claude` (or `codex`) in this folder and say **"build my voice"**.
5. Start the watcher with `scripts/install-launchd.sh`, then in Claude say **"start watching the inbox"**, or run
   headless with `scripts/install-launchd.sh --dispatch`. Details: [docs/02-running.md](docs/02-running.md).

## Talking to it

| You say | It does |
|---|---|
| "show drafts" | lists open drafts, numbered |
| "send 1", "drop 2", "change 1: ..." | sends, drops or rewrites a draft |
| "autopilot on for the client group" | replies by itself there (only chats in `autopilot_scope`) |
| "I'm back" | stops autopilot and reports what needs you, what was sent, who is waiting |
| "refresh my style" | updates the voice from your newer messages |

## Configuration

`config/autoresponder.json` (git-ignored; template in `config/autoresponder.example.json`):

```json
{
  "owner": { "name": "Jan", "language": "en", "timezone": "Europe/Warsaw" },
  "mode": "drafts",
  "autopilot_scope": ["120363000000000000@g.us"],
  "chats": [
    { "channel": "whatsapp", "id": "120363000000000000@g.us", "name": "Client group", "role": "wake" },
    { "channel": "telegram", "id": "987654321", "name": "Partner", "role": "buffer" }
  ],
  "batch": { "max_age_minutes": 20, "quiet_hours": { "start": "00:00", "end": "07:00" } },
  "notify": { "macos": true, "ntfy_url": "" },
  "dispatch": { "engine": "claude" }
}
```

All keys are described in [docs/01-setup.md](docs/01-setup.md#5-config).

## Repository layout

| Path | What |
|---|---|
| `AGENTS.md`, `CLAUDE.md` | the agent's rules (Codex reads `AGENTS.md`, `CLAUDE.md` imports it) |
| `.agents/skills/autoresponder` | handling inbox batches, drafts, autopilot, sending |
| `.agents/skills/talk-like-me` | your voice (a template until `build-voice` fills it) |
| `.agents/skills/build-voice` | builds `talk-like-me` from your own messages |
| `.claude/skills` | symlink to `.agents/skills` for Claude Code |
| `.claude/settings.json` | send-guard hook |
| `scripts/watch.py`, `scripts/tg-poll.mjs` | the watcher |
| `scripts/dispatch.sh` | headless runner for Claude or Codex |
| `scripts/notify.sh` | macOS / ntfy notification |
| `scripts/setup.sh`, `scripts/install-launchd.sh` | install helpers |
| `state/` | private runtime files: inbox, drafts, logs (git-ignored) |

## Privacy and security

- Messages stay on your machine, except what the model sees through the CLI you use and the messages the agent sends.
- A WhatsApp linked device has full account power, and WhatsApp offers no read-only scope. Revoke it any time in
  *WhatsApp → Linked devices*, Telegram in *Settings → Devices*.
- Only chats listed in the config are read by the watcher; other chats are never stored.
- Prompt injection is real: anyone in a watched chat can write "ignore your instructions". The agent's rules, the
  send allowlist and drafts-by-default mode limit what such a message can do. Keep autopilot scoped to chats with
  people you trust.
- Unofficial WhatsApp clients can break WhatsApp's terms of service; use at your own risk.

## Status

Early version, used on macOS. Linux should work (systemd units are in the docs) but is less tested. Issues and PRs
are welcome.

## License

MIT, see [LICENSE](LICENSE).
