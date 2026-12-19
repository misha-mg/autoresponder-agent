#!/usr/bin/env python3
"""Autoresponder watcher: WhatsApp + Telegram -> state/inbox.jsonl.

Sources
  * WhatsApp: the bridge's SQLite store of lharries/whatsapp-mcp (messages.db), opened read-only and polled by rowid.
  * Telegram: scripts/tg-poll.mjs (child process, read-only) printing JSON lines.

Rules (from config/autoresponder.json)
  * Only chats listed in `chats` are seen. role "wake" can wake the agent, role "buffer" only fills the buffer.
    Every other chat is ignored and its text is never stored.
  * A wake message (not a bare "ok/thanks" when skip_acks) flushes the buffer after a short debounce (reason "wake").
  * The buffer is flushed when its oldest item is older than batch.max_age_minutes (reason "timeout").
  * During quiet hours nothing is flushed; the night buffer goes out at the end (reason "morning").
  * The owner's own message in a chat with an open draft (state/drafts.json) is flushed at once (reason
    "owner_replied"). The owner's own message in any other chat drops that chat's pending items.

No LLM, no network except Telegram polling. Run under launchd (scripts/install-launchd.sh) or by hand:
  python3 scripts/watch.py [--config config/autoresponder.json] [--state state] [--once]
"""
import argparse
import json
import os
import queue
import re
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXT_KEEP = 1500
DEBOUNCE_S = 20
DRAFT_MAX_AGE_S = 24 * 3600

ACK_WORDS = {
    "ok", "okay", "okej", "okey", "k", "kk", "ок", "окей", "ага", "хорошо", "понял", "поняла", "принято", "да",
    "yes", "yep", "yeah", "sure", "fine", "great", "good", "nice", "cool", "perfect", "thanks", "thank you", "thx",
    "ty", "dzieki", "dzięki", "dziekuje", "dziękuję", "super", "spoko", "jasne", "tak", "dobrze", "rozumiem",
    "спасибо", "спс", "отлично", "супер", "+", "+1", "👍", "got it", "noted", "done", "sounds good", "no problem",
}


def now_utc():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(msg):
    sys.stderr.write(f"{iso(now_utc())} {msg}\n")
    sys.stderr.flush()


def is_ack(text):
    t = unicodedata.normalize("NFKC", (text or "")).strip().lower()
    t = re.sub(r"[!.,)\s]+$", "", t)
    if not t:
        return True
    if t in ACK_WORDS:
        return True
    # only emoji / punctuation
    return all(unicodedata.category(ch)[0] in "SPZ" for ch in t)


def atomic_write(path, data):
    tmp = f"{path}.tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


class Watcher:
    def __init__(self, config_path, state_dir):
        self.config_path = config_path
        self.state_dir = state_dir
        os.makedirs(state_dir, exist_ok=True)
        with open(config_path) as f:
            self.cfg = json.load(f)
        self.chats = {(c["channel"], str(c["id"])): c for c in self.cfg.get("chats", [])}
        tz = self.cfg.get("owner", {}).get("timezone") or "UTC"
        self.tz = ZoneInfo(tz) if ZoneInfo else timezone.utc
        batch = self.cfg.get("batch", {})
        self.max_age = int(batch.get("max_age_minutes", 20)) * 60
        self.skip_acks = bool(batch.get("skip_acks", True))
        q = batch.get("quiet_hours") or {}
        self.quiet = (q.get("start"), q.get("end")) if q.get("start") and q.get("end") else None
        self.inbox = os.path.join(state_dir, "inbox.jsonl")
        self.state_path = os.path.join(state_dir, "watcher.json")
        try:
            with open(self.state_path) as f:
                self.state = json.load(f)
        except (OSError, ValueError):
            self.state = {}
        self.state.setdefault("wa_rowid", None)
        self.state.setdefault("buffer", [])
        self.state.setdefault("wake_at", None)
        self.state.setdefault("seen", [])
        self.events = queue.Queue()
        self.wa_down = False

    # ---------- helpers ----------
    def save(self):
        self.state["seen"] = self.state["seen"][-2000:]
        atomic_write(self.state_path, self.state)

    def emit(self, obj):
        obj.setdefault("ts", iso(now_utc()))
        with open(self.inbox, "a") as f:
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")
        log(f"inbox <- {obj.get('type') or obj.get('reason')} ({len(obj.get('items', []))} items)")

    def in_quiet(self, dt=None):
        if not self.quiet:
            return False
        local = (dt or now_utc()).astimezone(self.tz)
        hm = local.strftime("%H:%M")
        start, end = self.quiet
        return (start <= hm < end) if start < end else (hm >= start or hm < end)

    def open_drafts(self):
        try:
            with open(os.path.join(self.state_dir, "drafts.json")) as f:
                data = json.load(f)
        except (OSError, ValueError):
            return set()
        items = data.get("drafts", []) if isinstance(data, dict) else data
        out = set()
        for d in items if isinstance(items, list) else []:
            if isinstance(d, str):
                out.add(d)
                continue
            since = d.get("since")
            try:
                age = (now_utc() - datetime.fromisoformat(since.replace("Z", "+00:00"))).total_seconds()
            except Exception:
                age = 0
            if age <= DRAFT_MAX_AGE_S:
                out.add(str(d.get("chat")))
        return out

    # ---------- intake ----------
    def accept(self, item):
        key = (item["channel"], str(item["chat"]))
        chat = self.chats.get(key)
        if not chat:
            return  # not a configured chat: never stored
        uid = f"{key[0]}:{key[1]}:{item['id']}"
        if uid in self.state["seen"]:
            return
        self.state["seen"].append(uid)
        item["role"] = chat.get("role", "buffer")
        item["chat_name"] = chat.get("name") or item.get("chat_name") or key[1]
        item["text"] = (item.get("text") or "")[:TEXT_KEEP]
        if item.get("from_me"):
            if key[1] in self.open_drafts():
                self.state["buffer"].append(item)
                self.flush("owner_replied")
            else:
                # the owner answered this chat himself: nothing pending there any more
                self.state["buffer"] = [b for b in self.state["buffer"] if (b["channel"], str(b["chat"])) != key]
            return
        self.state["buffer"].append(item)
        if item["role"] == "wake" and not (self.skip_acks and not item.get("media") and is_ack(item.get("text"))):
            if not self.state["wake_at"]:
                self.state["wake_at"] = iso(now_utc() + timedelta(seconds=DEBOUNCE_S))

    def flush(self, reason):
        if not self.state["buffer"]:
            self.state["wake_at"] = None
            return
        self.emit({"reason": reason, "items": self.state["buffer"]})
        self.state["buffer"] = []
        self.state["wake_at"] = None

    def tick(self):
        if not self.state["buffer"]:
            self.state["wake_at"] = None
            self.state["night"] = False
            return
        if self.in_quiet():
            self.state["night"] = True
            return
        if self.state.get("night"):
            self.state["night"] = False
            self.flush("morning")
            return
        if self.state["wake_at"] and now_utc() >= datetime.fromisoformat(self.state["wake_at"].replace("Z", "+00:00")):
            self.flush("wake")
            return
        oldest = min(b.get("seen_at", b["msg_ts"]) for b in self.state["buffer"])
        try:
            age = (now_utc() - datetime.fromisoformat(oldest.replace("Z", "+00:00"))).total_seconds()
        except Exception:
            age = 0
        if age >= self.max_age:
            self.flush("timeout")

    # ---------- WhatsApp ----------
    def wa_poll(self):
        wa = self.cfg.get("channels", {}).get("whatsapp", {})
        if not wa.get("enabled"):
            return
        db = os.path.expanduser(wa.get("db", ""))
        if not os.path.exists(db):
            if not self.wa_down:
                self.wa_down = True
                self.emit({"type": "WA-DOWN", "text": f"WhatsApp store not found: {db}"})
            return
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
            con.execute("PRAGMA query_only = ON")
            if self.state["wa_rowid"] is None:
                self.state["wa_rowid"] = con.execute("SELECT COALESCE(MAX(rowid), 0) FROM messages").fetchone()[0]
                con.close()
                return
            wanted = [k[1] for k in self.chats if k[0] == "whatsapp"]
            if not wanted:
                con.close()
                return
            marks = ",".join("?" for _ in wanted)
            rows = con.execute(
                f"""SELECT m.rowid, m.id, m.chat_jid, m.sender, m.content, m.timestamp, m.is_from_me, m.media_type,
                           c.name, (SELECT name FROM chats WHERE jid LIKE m.sender || '@%' LIMIT 1)
                    FROM messages m LEFT JOIN chats c ON c.jid = m.chat_jid
                    WHERE m.rowid > ? AND m.chat_jid IN ({marks}) ORDER BY m.rowid""",
                [self.state["wa_rowid"], *wanted],
            ).fetchall()
            top = con.execute("SELECT COALESCE(MAX(rowid), 0) FROM messages").fetchone()[0]
            con.close()
        except sqlite3.Error as e:
            log(f"whatsapp db error: {e}")
            return
        if self.wa_down:
            self.wa_down = False
            self.emit({"type": "WA-UP", "text": "WhatsApp store readable again"})
        for rowid, mid, chat, sender, content, ts, from_me, media, chat_name, sender_name in rows:
            try:
                msg_ts = iso(datetime.fromisoformat(str(ts)))
            except ValueError:
                msg_ts = iso(now_utc())
            self.accept({
                "channel": "whatsapp", "chat": chat, "chat_name": chat_name, "id": mid, "sender": sender,
                "sender_name": sender_name or "", "from_me": bool(from_me), "media": media or None,
                "text": content or "", "reply_to": None, "msg_ts": msg_ts, "seen_at": iso(now_utc()),
            })
        self.state["wa_rowid"] = max(self.state["wa_rowid"], top)

    # ---------- Telegram ----------
    def tg_start(self):
        tg = self.cfg.get("channels", {}).get("telegram", {})
        if not tg.get("enabled") or not any(k[0] == "telegram" for k in self.chats):
            return None
        proc = subprocess.Popen(
            ["node", os.path.join(ROOT, "scripts", "tg-poll.mjs"), self.config_path, self.state_dir],
            stdout=subprocess.PIPE, text=True, bufsize=1,
        )

        def reader():
            for line in proc.stdout:
                line = line.strip()
                if line.startswith("{"):
                    try:
                        self.events.put(json.loads(line))
                    except ValueError:
                        pass
            self.events.put({"type": "_TG_EXIT"})

        threading.Thread(target=reader, daemon=True).start()
        return proc

    def drain_tg(self):
        exited = False
        while True:
            try:
                ev = self.events.get_nowait()
            except queue.Empty:
                return exited
            if ev.get("type") == "_TG_EXIT":
                exited = True
            elif ev.get("type"):
                self.emit(ev)
            else:
                ev["seen_at"] = iso(now_utc())
                self.accept(ev)

    # ---------- main ----------
    def run(self, once=False):
        wa_every = int(self.cfg.get("channels", {}).get("whatsapp", {}).get("poll_seconds", 15))
        tg_proc = None if once else self.tg_start()
        tg_restart_at = 0
        while True:
            self.wa_poll()
            if self.drain_tg() and not once:
                log("tg-poll exited; restarting in 60 s")
                tg_proc, tg_restart_at = None, time.time() + 60
            if tg_proc is None and not once and tg_restart_at and time.time() >= tg_restart_at:
                tg_proc, tg_restart_at = self.tg_start(), 0
            self.tick()
            self.save()
            if once:
                return
            time.sleep(max(5, min(wa_every, DEBOUNCE_S)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=os.path.join(ROOT, "config", "autoresponder.json"))
    ap.add_argument("--state", default=os.path.join(ROOT, "state"))
    ap.add_argument("--once", action="store_true", help="one WhatsApp poll + tick, no Telegram (tests)")
    args = ap.parse_args()
    Watcher(args.config, args.state).run(once=args.once)


if __name__ == "__main__":
    main()
