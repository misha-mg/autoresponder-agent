---
name: build-voice
description: Build or refresh the owner's talk-like-me skill from the owner's own WhatsApp and Telegram messages. Use on "build my voice", "set up talk like me", "refresh my style", or when skill talk-like-me still has {{OWNER}} placeholders.
---

# Build the owner's voice

Goal: fill `.agents/skills/talk-like-me/SKILL.md` and `references/voice-examples.md` so that drafts sound like the
owner. Work with the owner in the session; it takes 15-30 minutes.

## 1. Pick the sample (ask the owner)

- 5 to 10 conversations that show how the owner really writes: clients, partners, colleagues, one or two friendly
  chats, in every language the owner uses with contacts. Use `list_chats` (WhatsApp) and `telegram_list_dialogs`.
- Ask which chats are off limits. Never read those.
- Ask for explicit preferences: punctuation the owner never uses (dashes, semicolons, emoji, "!"), greetings,
  sign-offs, formal or informal address per contact.

## 2. Read

- Last 100-200 messages per chosen chat (`list_messages` with `chat_jid`; `telegram_read_messages`).
- Only messages **from the owner** (`is_from_me` / outgoing) are voice evidence. Others are context.
- Skip pasted logs, links-only messages, forwarded texts, credentials, and anything personal that is not style.
- Read-only: never send, react or mark read here.

## 3. Extract

Write down, with counts where it helps:

- languages and when each is used; form of address per relationship;
- typical length: share of one-liners vs multi-paragraph messages; greetings and when they appear;
- punctuation habits: full stops at the end, capital letters, `)` vs emoji, `!`, dashes, colons, line breaks;
- frequent verbs and connectors ("I'll check", "sure", "btw"), work vocabulary;
- how the owner handles coordination, progress, estimates, requests, delays, disagreement (one adapted example each).

## 4. Fill the skill

- Replace every `{{...}}` in `talk-like-me/SKILL.md`. Bullets are rules a writer can follow ("A quick reply is often
  one line without a final full stop"), not observations ("The owner sometimes...").
- In `references/voice-examples.md`: evidence scope (which chats by relationship type, date range, message counts,
  no names of private people), then 10-20 **adapted** examples per language grouped by situation. Change names,
  amounts and details so no example leaks real private data.
- Grep both files for `{{`: none may remain.

## 5. Calibrate with the owner

Draft three test replies to real recent messages (short ack, a substantive update, a "no"/scope message). Show them,
ask "sounds like you? what would you change?", apply the corrections as rules in the skill, repeat until the owner is
happy. Record the date of the build at the top of `voice-examples.md`.

## Refresh

On "refresh my style": repeat 2-5 on messages newer than the recorded date and merge; the owner's explicit
preferences always stay.
