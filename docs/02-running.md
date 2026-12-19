# Running

## The watcher (always)

```bash
scripts/install-launchd.sh          # macOS, starts at login, restarts on crash
python3 scripts/watch.py            # or by hand, in a terminal
```

It writes batches to `state/inbox.jsonl`. Logs: `state/local.autoresponder.watch.err.log`.
Quick test: write in a wake chat from another phone; within ~40 s a line with `"reason":"wake"` appears.

## Option A: Claude Code, interactive (recommended to start)

```bash
cd ~/autoresponder-agent && claude
```

Say: **"start watching the inbox"**. The agent arms a Monitor on `state/inbox.jsonl` and wakes up on every batch.
You see drafts in the session and answer "send 1", "drop 2", or edit them. "autopilot on for the client group" lets
it reply by itself in that chat (only chats also listed in `autopilot_scope`); "I'm back" stops it with a report.

The session must stay open. Claude Code desktop or a `tmux` window both work.

## Option B: headless (Codex, or Claude without an open session)

```bash
scripts/install-launchd.sh --dispatch          # watcher + dispatcher as LaunchAgents
scripts/dispatch.sh --engine codex             # or by hand
scripts/dispatch.sh --test                     # hand the last inbox line to the agent once
```

`dispatch.sh` runs one agent per inbox line: `claude -p --continue ...` or `codex exec` / `codex exec resume --last`
(set `dispatch.resume: false` for a fresh context every time). Drafts go to `state/drafts.md` and you get a
notification (macOS and/or ntfy). To approve, open the agent in this folder and say "show drafts", then "send 1".

Codex notes:
- Codex reads `AGENTS.md` and the skills in `.agents/skills`.
- There is no send hook in Codex; the limits come from the instructions and from the Telegram MCP's own
  `confirm: "SEND"` + `TELEGRAM_MCP_ENABLE_SEND`. Keep `mode: drafts` until you trust the setup.
- Check `state/dispatch.log` after the first `--test` run: if your Codex version asks for approval of MCP tool calls
  in `exec` mode, allow the `whatsapp` and `telegram` servers in `~/.codex/config.toml`.

## Linux (systemd user units)

```ini
# ~/.config/systemd/user/autoresponder-watch.service
[Service]
WorkingDirectory=%h/autoresponder-agent
ExecStart=/usr/bin/python3 %h/autoresponder-agent/scripts/watch.py
Restart=always
[Install]
WantedBy=default.target
```

Same for `dispatch.sh`. Then `systemctl --user enable --now autoresponder-watch`. Notifications: use `ntfy_url`.

## Day to day

| You say | Agent does |
|---|---|
| "show drafts" | lists open drafts, numbered |
| "send 1" / "drop 2" / "change 1: ..." | sends / drops / rewrites |
| "autopilot on [for <chat>]" | replies itself within the scope; holds money, dates, promises |
| "I'm back" / "autopilot off" | stops and reports: needs you, sent, waiting |
| "refresh my style" | updates talk-like-me from your newer messages |

## Stop / uninstall

`scripts/install-launchd.sh --uninstall`. Revoke WhatsApp in Linked devices, Telegram in Settings > Devices.
