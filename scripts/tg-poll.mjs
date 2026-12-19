#!/usr/bin/env node
// Telegram poller for the autoresponder watcher.
// Polls the configured Telegram chats with the session of the Telegram MCP (misha-mg/telegram-mcp) and prints one
// JSON object per line to stdout: messages ({"channel":"telegram",...}) and health events ({"type":"TG-DOWN"|"TG-UP"}).
// Read-only: it never sends, reacts or marks anything read. Started by scripts/watch.py; can be run alone for testing:
//   node scripts/tg-poll.mjs config/autoresponder.json state
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { createRequire } from "node:module";

const [configPath = "config/autoresponder.json", stateDir = "state"] = process.argv.slice(2);
const expand = (p) => (p && p.startsWith("~") ? path.join(os.homedir(), p.slice(1)) : p);
const config = JSON.parse(fs.readFileSync(configPath, "utf8"));
const tg = config.channels?.telegram ?? {};
const mcpDir = path.resolve(expand(tg.mcp_dir ?? "~/telegram-mcp"));
const pollMs = Math.max(20, Number(tg.poll_seconds ?? 60)) * 1000;
const chats = (config.chats ?? []).filter((c) => c.channel === "telegram");
const statePath = path.join(stateDir, "tg-poll.json");

const out = (obj) => process.stdout.write(JSON.stringify(obj) + "\n");
const log = (msg) => process.stderr.write(`[tg-poll] ${msg}\n`);

function loadEnv(file) {
  const env = {};
  if (!fs.existsSync(file)) return env;
  for (const line of fs.readFileSync(file, "utf8").split("\n")) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*)\s*$/);
    if (m) env[m[1]] = m[2].replace(/^["']|["']$/g, "");
  }
  return env;
}

const env = { ...loadEnv(path.join(mcpDir, ".env")), ...process.env };
const apiId = Number(env.TELEGRAM_API_ID);
const apiHash = env.TELEGRAM_API_HASH;
let session = env.TELEGRAM_SESSION;
if (!session) {
  const sp = path.resolve(mcpDir, env.TELEGRAM_SESSION_PATH || ".local/telegram.session");
  if (fs.existsSync(sp)) session = fs.readFileSync(sp, "utf8").trim();
}
if (!apiId || !apiHash || !session) {
  log(`no Telegram credentials or session in ${mcpDir} (.env / session file). Run its login first.`);
  out({ type: "TG-DOWN", text: "Telegram session missing" });
  process.exit(2);
}
if (chats.length === 0) {
  log("no telegram chats in config; nothing to poll");
  process.exit(0);
}

// Use the Telegram MCP's own installed gramjs, so the kit needs no second npm install.
const require = createRequire(path.join(mcpDir, "package.json"));
const { TelegramClient } = require("telegram");
const { StringSession } = require("telegram/sessions");

let state = {};
try { state = JSON.parse(fs.readFileSync(statePath, "utf8")); } catch { state = {}; }
const saveState = () => {
  const tmp = `${statePath}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(state));
  fs.renameSync(tmp, statePath);
};

const client = new TelegramClient(new StringSession(session), apiId, apiHash, { connectionRetries: 5 });
client.setLogLevel("none");

let down = false;
const entities = new Map(); // config id -> { entity, name }

async function resolveChats() {
  const dialogs = await client.getDialogs({ limit: 500 });
  for (const d of dialogs) {
    const ids = [String(d.id), String(d.entity?.id ?? "")];
    for (const c of chats) {
      if (ids.includes(String(c.id))) entities.set(String(c.id), { entity: d.entity, name: c.name || d.name || d.title });
    }
  }
  for (const c of chats) if (!entities.has(String(c.id))) log(`chat ${c.id} (${c.name}) not found in dialogs`);
}

function mediaKind(m) {
  if (!m.media) return null;
  const cls = m.media.className || "media";
  if (cls === "MessageMediaPhoto") return "image";
  if (cls === "MessageMediaDocument") {
    const mime = m.media.document?.mimeType || "";
    if (mime.startsWith("audio/")) return "audio";
    if (mime.startsWith("video/")) return "video";
    return "document";
  }
  return cls.replace(/^MessageMedia/, "").toLowerCase();
}

async function pollOnce() {
  for (const [id, { entity, name }] of entities) {
    const last = state[id];
    if (last === undefined) {
      // First run: start from now, no backlog.
      const top = await client.getMessages(entity, { limit: 1 });
      state[id] = top[0]?.id ?? 0;
      continue;
    }
    const msgs = await client.getMessages(entity, { limit: 50, minId: last });
    msgs.sort((a, b) => a.id - b.id);
    for (const m of msgs) {
      if (m.id <= state[id]) continue;
      let senderName = "";
      try {
        const s = await m.getSender();
        senderName = [s?.firstName, s?.lastName].filter(Boolean).join(" ") || s?.title || s?.username || "";
      } catch { /* sender not resolvable */ }
      out({
        channel: "telegram",
        chat: id,
        chat_name: name,
        id: String(m.id),
        sender: m.senderId ? String(m.senderId) : "",
        sender_name: senderName,
        from_me: Boolean(m.out),
        media: mediaKind(m),
        text: m.message || "",
        reply_to: m.replyTo?.replyToMsgId ? String(m.replyTo.replyToMsgId) : null,
        msg_ts: new Date(m.date * 1000).toISOString(),
      });
      state[id] = m.id;
    }
  }
  saveState();
}

async function main() {
  for (;;) {
    try {
      if (!client.connected) await client.connect();
      if (entities.size === 0) await resolveChats();
      await pollOnce();
      if (down) { down = false; out({ type: "TG-UP", text: "Telegram polling recovered" }); }
    } catch (err) {
      log(`poll failed: ${err?.message || err}`);
      if (!down) { down = true; out({ type: "TG-DOWN", text: `Telegram polling failed: ${err?.errorMessage || err?.message || "error"}` }); }
    }
    await new Promise((r) => setTimeout(r, pollMs));
  }
}

process.on("SIGTERM", async () => { try { await client.disconnect(); } finally { process.exit(0); } });
main();
