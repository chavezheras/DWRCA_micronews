#!/usr/bin/env node
/**
 * DWRCA micronews — WhatsApp sender daemon.
 *
 * Holds the bot number's linked-device session and delivers queued
 * events from ../outbox/ to their groups. The Python watcher (watch.py)
 * is the only thing that writes into outbox/.
 *
 * Setup (once, on the Raspberry Pi):
 *   cd sender
 *   npm install
 *   CHROMIUM_PATH=/usr/bin/chromium npm start     # first run prints a QR
 *   -> scan it from the bot phone (WhatsApp > Linked devices > Link a device)
 *
 * List the groups this number can see (to fill config.json "groups"):
 *   npm run groups
 *
 * Production: run under systemd, see dwrca-micronews-wa-sender.service.
 */
"use strict";

const fs = require("fs");
const path = require("path");
const { Client, LocalAuth } = require("whatsapp-web.js");
const QRCode = require("qrcode");

const ROOT = path.join(__dirname, "..");
const OUTBOX = path.join(ROOT, "outbox");
const SENT = path.join(ROOT, "sent");
const FAILED = path.join(ROOT, "failed");
const STALE = path.join(ROOT, "stale");
const LOG = path.join(ROOT, "logs", "runs.log");
const POLL_MS = 5000;
// Queue items older than this are skipped, never sent: a message saying
// "collected today at 12.54pm" is useless (and confusing) a day later.
const MAX_AGE_MS = 24 * 60 * 60 * 1000;

for (const dir of [OUTBOX, SENT, FAILED, STALE]) fs.mkdirSync(dir, { recursive: true });

function log(line) {
  const ts = new Date().toISOString().slice(0, 16).replace("T", " ");
  console.log(`${ts} | whatsapp | ${line}`);
  fs.appendFileSync(LOG, `${ts} | whatsapp | ${line}\n`);
}

function makeClient() {
  return new Client({
    authStrategy: new LocalAuth({ dataPath: path.join(__dirname, "auth") }),
    puppeteer: {
      headless: true,
      // Raspberry Pi OS: point at the system Chromium (apt install chromium)
      executablePath: process.env.CHROMIUM_PATH || undefined,
      args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
    },
  });
}

async function showQr(qr) {
  log("Waiting for QR scan — scan from the bot phone (Linked devices).");
  console.log(await QRCode.toString(qr, { width: 80, small: true }));
}

// ---------------------------------------------------------------------------
// --list-groups: print "groupID  subject" lines, then exit
// ---------------------------------------------------------------------------
if (process.argv.includes("--list-groups")) {
  const client = makeClient();
  client.on("qr", showQr);
  client.on("ready", async () => {
    const groups = await client.getGroups();
    for (const g of groups) console.log(`${g.id._serialized}  ${g.subject}`);
    process.exit(0);
  });
  client.initialize();
  return; // CommonJS modules allow top-level return
}

// ---------------------------------------------------------------------------
// Daemon: keep the session alive, drain the outbox
// ---------------------------------------------------------------------------
const client = makeClient();
let ready = false;

client.on("qr", showQr);
client.on("ready", () => {
  ready = true;
  log("session ready");
});
client.on("authenticated", () => log("authenticated"));
client.on("auth_failure", (msg) => {
  log("AUTH FAILURE: " + msg);
  process.exit(2); // systemd restarts; operator re-scans the QR
});
client.on("disconnected", (msg) => log("disconnected: " + msg));

async function deliverOne(file) {
  const msg = JSON.parse(fs.readFileSync(file, "utf8"));
  const age = Date.now() - new Date(msg.created).getTime();
  if (age > MAX_AGE_MS) {
    fs.renameSync(file, path.join(STALE, path.basename(file)));
    log(`stale (skipped): ${msg.id} — queued ${Math.round(age / 3600000)}h ago`);
    return;
  }
  try {
    await client.sendMessage(msg.group_id, { text: msg.text });
    fs.renameSync(file, path.join(SENT, path.basename(file)));
    log(`sent | ${msg.id} | ${msg.target} | ${msg.group_id}`);
  } catch (err) {
    fs.renameSync(file, path.join(FAILED, path.basename(file)));
    log(`FAILED | ${msg.id} | ${String(err.message).slice(0, 200)}`);
  }
}

async function drain() {
  if (!ready) return;
  const files = fs
    .readdirSync(OUTBOX)
    .filter((f) => f.endsWith(".json"))
    .sort();
  for (const f of files) await deliverOne(path.join(OUTBOX, f));
}

client.initialize();
setInterval(drain, POLL_MS);
