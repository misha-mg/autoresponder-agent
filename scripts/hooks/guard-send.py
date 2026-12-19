#!/usr/bin/env python3
"""Claude Code PreToolUse hook: blocks message sends to chats outside config/autoresponder.json.

A send is let through only when the target chat is listed in `chats` (any role except "buffer").
In autopilot (state/autopilot.json active) the target must also be in the autopilot scope, unless the owner approved
the draft in this session; the hook cannot see approvals, so in autopilot it is strict and in drafts mode it only
checks the chat list. Exit code 2 = blocked, the reason goes back to the model.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def deny(reason):
    sys.stderr.write(f"guard-send: {reason}. Do not retry through another tool or chat; tell the owner.\n")
    sys.exit(2)


def norm(x):
    x = str(x or "").strip().lstrip("+")
    return x


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    tool = event.get("tool_name", "")
    args = event.get("tool_input", {}) or {}
    if tool.startswith("mcp__whatsapp__send"):
        channel, target = "whatsapp", args.get("recipient") or args.get("chat_jid")
    elif tool == "mcp__telegram__telegram_send_message":
        channel, target = "telegram", args.get("chat") or args.get("peer") or args.get("chatId") or args.get("chat_id")
    else:
        return
    try:
        with open(os.path.join(ROOT, "config", "autoresponder.json")) as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        deny("config/autoresponder.json missing or broken")
    t = norm(target)
    allowed = {}
    for c in cfg.get("chats", []):
        if c.get("channel") != channel or c.get("role") == "buffer":
            continue
        cid = norm(c.get("id"))
        allowed[cid] = c
        allowed[cid.split("@")[0]] = c  # phone or id without the @domain part
    if t not in allowed and t.split("@")[0] not in allowed:
        deny(f"{channel} chat {target!r} is not a wake chat in the config")
    try:
        with open(os.path.join(ROOT, "state", "autopilot.json")) as f:
            ap = json.load(f)
    except (OSError, ValueError):
        ap = {}
    if ap.get("active"):
        scope = {norm(s) for s in ap.get("scope", [])} | {norm(s).split("@")[0] for s in ap.get("scope", [])}
        if t not in scope and t.split("@")[0] not in scope:
            deny(f"autopilot is on and {target!r} is not in its scope")


if __name__ == "__main__":
    main()
