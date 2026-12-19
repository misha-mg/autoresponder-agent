# Setup (about 30 minutes)

Works on macOS (tested) and Linux. You need Node 20+, Python 3.10+, Go 1.22+, `uv`, and Claude Code and/or Codex CLI.

## 1. This project

```bash
git clone <this repo> ~/autoresponder-agent
cd ~/autoresponder-agent
scripts/setup.sh            # creates config/autoresponder.json from the example and lists what is missing
```

## 2. WhatsApp MCP (lharries/whatsapp-mcp)

The bridge logs in as a linked device of your WhatsApp (like WhatsApp Web) and stores messages in a local SQLite
database; the MCP server reads that database and can send.

```bash
git clone https://github.com/lharries/whatsapp-mcp ~/whatsapp-mcp
cd ~/whatsapp-mcp/whatsapp-bridge
go run main.go              # shows a QR: WhatsApp > Settings > Linked devices > Link a device
```

Keep the bridge running (a terminal, `tmux`, or a LaunchAgent). The message store is
`~/whatsapp-mcp/whatsapp-bridge/store/messages.db`: put that path into `channels.whatsapp.db` in the config.

Security notes:
- A linked device has full account power. Revoke it any time in WhatsApp > Linked devices.
- Messages from other people go into the model's context. The kit treats them as data (`AGENTS.md`), limits sending
  to configured chats, and in Claude Code a hook enforces that (`scripts/hooks/guard-send.py`).

## 3. Telegram MCP (misha-mg/telegram-mcp)

```bash
git clone https://github.com/misha-mg/telegram-mcp ~/telegram-mcp
cd ~/telegram-mcp && npm install && npm run build
cp .env.example .env        # TELEGRAM_API_ID / TELEGRAM_API_HASH from https://my.telegram.org/apps
npm run login               # or: npm run login:qr
```

In `~/telegram-mcp/.env`:
- `TELEGRAM_MCP_ENABLE_DRAFTS=true`: the agent may put a draft into a chat's input box (never sends).
- `TELEGRAM_MCP_ENABLE_SEND=true`: only if the agent may ever send on Telegram (autopilot or approved drafts).

Put the checkout path into `channels.telegram.mcp_dir`. The watcher's poller reuses this session read-only.

## 4. Register the MCP servers

```bash
scripts/setup.sh --apply
```

It runs, for whichever of the two CLIs you have:

```bash
claude mcp add --scope user whatsapp -- uv --directory ~/whatsapp-mcp/whatsapp-mcp-server run main.py
claude mcp add --scope user telegram -- node ~/telegram-mcp/dist/server.js
codex mcp add whatsapp -- uv --directory ~/whatsapp-mcp/whatsapp-mcp-server run main.py
codex mcp add telegram -- node ~/telegram-mcp/dist/server.js
```

The server names `whatsapp` and `telegram` matter: the skills, the send hook and the dispatcher refer to
`mcp__whatsapp__*` and `mcp__telegram__*`.

Check: `claude mcp list`, `codex mcp list`.

## 5. Config

Edit `config/autoresponder.json`:

| Key | Meaning |
|---|---|
| `owner.name`, `owner.language`, `owner.timezone` | who you are, language for reports to you, your time zone |
| `mode` | `drafts` (default: agent drafts, you approve) or `autopilot` (agent may send in `autopilot_scope`) |
| `autopilot_scope` | chat ids where autopilot may ever send; empty = never |
| `autopilot_mark` | prefix for autopilot messages, e.g. `[A] `; empty = none |
| `chats[]` | `channel` (`whatsapp`/`telegram`), `id`, `name`, `role`: `wake` (agent reacts) or `buffer` (context only) |
| `batch.max_age_minutes` | buffered messages are handed over at the latest after this |
| `batch.quiet_hours` | nothing is handed over in this window; one "morning" batch at the end |
| `reply_delay_seconds` | random wait before an autopilot reply |
| `notify` | macOS notification and/or an ntfy.sh topic URL for your phone |
| `dispatch.engine` | `claude` or `codex` for headless runs |

Chat ids:
- WhatsApp: ask the agent "list my WhatsApp chats with their JIDs" (`list_chats`). Groups end with `@g.us`,
  people with `@s.whatsapp.net` (phone) or `@lid`.
- Telegram: ask "list my Telegram dialogs" (`telegram_list_dialogs`); use the `peer` value.

Chats that are not in `chats` are invisible to the watcher.

## 6. Your voice

Open the agent in this folder (`claude` or `codex`) and say **"build my voice"**. Skill `build-voice` reads your own
messages in the chats you pick and fills `.agents/skills/talk-like-me`. Review the three test drafts it shows you.

## 7. Start

See `docs/02-running.md`.
