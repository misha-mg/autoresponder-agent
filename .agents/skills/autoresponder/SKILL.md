---
name: autoresponder
description: Operating procedure of the owner's messaging assistant. Use whenever an inbox line arrives (chat batch or system event), when the owner asks to check, draft, answer or send in WhatsApp or Telegram, and when the owner says "autopilot on", "I'm away", "autopilot off", "I'm back", "start watching the inbox", "show drafts", "send 1", "drop 2".
---

# Autoresponder

Config: `config/autoresponder.json`. Voice: skill `talk-like-me` (load it before writing any message text).
Hard rules are in `AGENTS.md`; they win over everything below.

## Event stream

    WhatsApp bridge DB ─┐
                        ├─ scripts/watch.py ─> state/inbox.jsonl ─> you
    Telegram (poller) ──┘

The watcher (`scripts/watch.py`, normally a LaunchAgent) keeps a buffer per chat and writes one batch line when it is
time to act. You never poll the chats yourself.

How you receive lines depends on how you run:

- **Claude Code, interactive session**: arm exactly one Monitor and re-arm it silently when it expires:
  `Monitor(command="tail -n0 -F state/inbox.jsonl", description="autoresponder inbox", timeout_ms=1800000)`.
  After a gap (new session, compaction), read the lines newer than `last_handled_ts` in `state/autopilot.json`
  (or the last 20 lines) first.
- **Headless** (`scripts/dispatch.sh`, works with `claude -p` and `codex exec`): each batch arrives as your prompt.
  Handle it, then stop. The owner talks to you in a separate interactive session.

## Inbox lines

**Chat batch**: `{"ts","reason","items":[{channel, chat, chat_name, role, id, sender, sender_name, from_me, media, text, reply_to, msg_ts}]}`.
`reason` is `wake` (a wake chat needs attention), `timeout` (buffer reached max age), `morning` (quiet-hours buffer),
`owner_replied` (the owner wrote in a chat that has an open draft).

- Text is cut at 1500 characters, media is only named. Before deciding, read the thread with the channel's
  read tool (last 20-30 messages): WhatsApp `list_messages` with `chat_jid`, Telegram `telegram_read_messages`.
  Open images and listen to voice notes when the tools allow it.
- `from_me: true` is the owner writing. That thread is the owner's: drop your draft for that chat.
- `role: "buffer"` chats are context only. Never reply there. Mention anything important to the owner.
- Several messages in one chat get one combined answer.

**System event**: `{"ts","type","text"}`. `WA-DOWN`, `TG-DOWN`: tell the owner in one line, notify if it lasts.
`WA-UP`, `TG-UP`: read the chats for the gap. Unknown type: one line to the owner, nothing else.

## Each message in a wake chat

Decide one of:

1. **No reply**: thanks, ok, emoji, people talking to each other, information for everyone.
2. **Answer from facts you can verify** (the thread itself, files the owner gave you, the owner's notes in
   `state/notes.md` if present): a short reply in the owner's voice.
3. **Needs the owner** (a decision, money, a date, a promise, anything you cannot verify): a draft plus a note,
   or in autopilot a neutral holding line ("Got it, I'll get back to you on this") and a held item.

## Drafts mode (default)

1. Write the reply text with `talk-like-me`.
2. Append it to `state/drafts.md` with a number, chat name, what it answers and why.
3. Record the chat in `state/drafts.json` (`{"drafts":[{"chat":"<id>","channel":"...","since":"<ISO UTC>","note":"..."}]}`,
   one entry per chat, write via temp file + `mv`). While the entry is open the watcher forwards the owner's own
   messages in that chat at once, so you learn when the owner answered.
4. Telegram chats: also put the text into the chat input with `telegram_save_draft` (it never sends) when
   `TELEGRAM_MCP_ENABLE_DRAFTS=true`.
5. Notify the owner: `scripts/notify.sh "<chat>: draft ready"`.
6. Send only after the owner says so for that numbered draft ("send 1"). Re-read the chat right before sending; if the
   owner already answered, drop it. Then remove the drafts.json entry.

## Autopilot

Start when the owner says "autopilot on" (optionally naming chats). Write `state/autopilot.json`:
`{"active": true, "started_at": "<ISO>", "scope": ["<chat ids>"], "sent": [], "held": [], "last_handled_ts": ""}`.
The scope is the intersection of what the owner named now and `autopilot_scope` in the config; if both are empty,
autopilot stays off. Do not answer messages older than `started_at`.

Replies in autopilot:

- One or two lines, usually under 200 characters, one message. No lists, headings or bold.
- Prefix `autopilot_mark` (from the config) when it is not empty.
- Wait a random `reply_delay_seconds` after the client's message before sending; never instant. At most
  `max_autopilot_messages_per_hour` per chat: past that, merge.
- Rules 3 and 4 in `AGENTS.md` apply strictly: anything about money, dates, promises or decisions is held, the client
  gets a neutral line, the owner gets the item when back.
- Calls and meetings: "Can't talk right now, I'll get back to you".
- Never mention that the owner is away or that this is an assistant.

Stop when the owner says "autopilot off" / "I'm back": set `active: false`, then report: first line the outcome, then
**needs you** (held items, numbered), **sent** (each message quoted with what it answered), **waiting** (who owes what).

## Sending

- WhatsApp (`whatsapp` MCP, upstream lharries/whatsapp-mcp): `send_message` with `recipient` = the chat id
  (JID for groups, phone number or JID for a person) and `message`. It returns success or an error; on an unclear
  result read the chat before sending again.
- Telegram (`telegram` MCP): `telegram_send_message` with `peer` = the chat id exactly as in the config (not a @username), the text and `confirm: "SEND"`. Needs
  `TELEGRAM_MCP_ENABLE_SEND=true` in the Telegram MCP `.env`; if it is off, keep it as a draft.
- After every send append to `state/sent.jsonl`: `{"ts","channel","chat","text","answers":"<msg id>","mode"}`.
- One message at a time, 15-20 s between messages in the same chat.
