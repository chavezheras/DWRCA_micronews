#!/usr/bin/env node
/**
 * DWRCA Micronews — WhatsApp sender daemon (Baileys: pure Node, no browser).
 *
 * Holds the bot number's WhatsApp Web session and delivers queued events
 * from ../outbox/ to their groups (or a personal number, for testing).
 * The Python watcher (watch.py) is the only thing that writes into outbox/.
 *
 * Setup (once, on the host):
 *   cd sender && npm ci
 *   npm start            # first run prints a QR (ASCII)
 *   -> scan it from the bot phone (WhatsApp > Settings > Linked devices > Link a device)
 *
 * QR_HTTP_PORT=18765 npm start
 *   Additionally serves a self-refreshing pairing page at
 *   http://<host>:18765 — the QR on screen is always the live one, so a
 *   pre-pointed camera scans without racing the code's expiry. The page
 *   also lists the groups the number is in once linked.
 *
 * List the groups this number is in (to fill config.json "groups"):
 *   npm run groups
 *
 * Production: runs inside the HA Supervisor app (see app/). The systemd
 * units in ../ops/ and sender/ are kept as reference for non-HA hosts.
 */
"use strict";

const fs = require("fs");
const http = require("http");
const path = require("path");
const pino = require("pino");
const QRCode = require("qrcode");
const {
  default: makeWASocket,
  useMultiFileAuthState,
  fetchLatestBaileysVersion,
  DisconnectReason,
} = require("@whiskeysockets/baileys");

const ROOT = path.join(__dirname, "..");
const OUTBOX = path.join(ROOT, "outbox");
const SENT = path.join(ROOT, "sent");
const FAILED = path.join(ROOT, "failed");
const STALE = path.join(ROOT, "stale");
const AUTH = path.join(__dirname, "auth");
const LOG = path.join(ROOT, "logs", "runs.log");
const POLL_MS = 5000;
// Queue items older than this are skipped, never sent: a message saying
// "collected today at 12.54pm" is useless (and confusing) a day later.
const MAX_AGE_MS = 24 * 60 * 60 * 1000;

for (const dir of [OUTBOX, SENT, FAILED, STALE, path.dirname(LOG), AUTH]) {
  fs.mkdirSync(dir, { recursive: true });
}
fs.chmodSync(AUTH, 0o700);

function log(line) {
  const ts = new Date().toISOString().slice(0, 16).replace("T", " ");
  console.log(`${ts} | whatsapp | ${line}`);
  fs.appendFileSync(LOG, `${ts} | whatsapp | ${line}\n`);
}

/**
 * Build a Baileys socket wired to the persistent session in AUTH/.
 * onEvent(update) is called for every connection.update; the caller
 * decides what ready means. Returns the socket (already initialising).
 */
async function buildSocket(onEvent) {
  // Track the current WhatsApp protocol version; if we can't reach it
  // (offline), fall back to the library default.
  let version;
  try {
    ({ version } = await fetchLatestBaileysVersion());
  } catch {
    /* offline: use the library default */
  }
  const { state, saveCreds } = await useMultiFileAuthState(AUTH);
  const sock = makeWASocket({
    version,
    logger: pino({ level: "silent" }),
    auth: state,
    // How the linked device appears on the bot phone.
    browser: ["DWRCA RA Info Bot", "Chrome", "131.0.0.0"],
    syncFullHistory: false,
  });
  sock.ev.on("creds.update", saveCreds);
  // Every creds.update is a step in the handshake; the count shows how far
  // a failed pairing got (diagnostics on the QR page and in /logs).
  sock.ev.on("creds.update", () => {
    DIAG.credsUpdates++;
    log(`handshake: creds updated (#${DIAG.credsUpdates})`);
  });
  sock.ev.on("connection.update", (update) => {
    const { connection, lastDisconnect, qr } = update;
    if (qr) {
      DIAG.qrPresented++;
      log(`QR presented (#${DIAG.qrPresented}) — waiting for scan (bot phone: WhatsApp > Linked devices > Link a device)`);
      QRCode.toString(qr, { width: 80, small: true })
        .then((t) => console.log(t))
        .catch(() => {});
    }
    if (connection === "open") {
      log("session ready");
    }
    if (connection === "close") {
      const code = lastDisconnect?.error?.output?.statusCode;
      DIAG.lastClose = code;
      if (code === DisconnectReason.loggedOut) {
        // Device was explicitly removed (phone > Linked devices > log out).
        // The saved session is dead: wipe it so the next start shows a fresh QR.
        log("logged out from the phone — wiping session, will show a new QR");
        fs.rmSync(AUTH, { recursive: true, force: true });
        process.exit(2);
      }
      if (code === DisconnectReason.connectionReplaced) {
        // Another client is running this exact session (an old linked device
        // that was never logged out). One clean device at a time: wipe the
        // session and show a fresh QR.
        log("connection replaced — another device holds this session; wiping, will show a new QR");
        fs.rmSync(AUTH, { recursive: true, force: true });
        process.exit(2);
      }
      // v7 sockets are one-shot: this close destroys the socket and the
      // library reconnects nothing. The daemon's connection loop (below)
      // builds the replacement.
      log(`connection closed (code=${code}); daemon will rebuild the socket`);
    }
    if (connection) DIAG.conn = connection;
    onEvent?.(update);
  });
  return sock;
}

function waitOpen(sock) {
  return new Promise((resolve, reject) => {
    sock.ev.on("connection.update", ({ connection, lastDisconnect }) => {
      if (connection === "open") resolve();
      const code = lastDisconnect?.error?.output?.statusCode;
      if (connection === "close" && code === DisconnectReason.loggedOut)
        reject(new Error("logged out"));
    });
  });
}

// ---------------------------------------------------------------------------
// --list-groups: print "groupID  subject" lines, then exit
// ---------------------------------------------------------------------------
if (process.argv.includes("--list-groups")) {
  (async () => {
    const sock = await buildSocket(() => {});
    await waitOpen(sock);
    const groups = await sock.groupFetchAllParticipating();
    for (const [jid, g] of Object.entries(groups)) {
      console.log(`${jid}  ${g.subject}`);
    }
    process.exit(0);
  })().catch((err) => {
    log("list-groups failed: " + String(err.message).slice(0, 200));
    process.exit(1);
  });
}

// ---------------------------------------------------------------------------
// Daemon: keep the session alive, drain the outbox
// ---------------------------------------------------------------------------
let sock = null;
let ready = false;
let lastQr = null; // latest raw QR payload while pairing (null once linked)
let groupsSeen = [];

// Diagnostics surfaced on the QR page (/state) and as a log tail (/logs) so
// a failed pairing can be read without a shell on the box.
const DIAG = { conn: "starting", lastClose: null, qrPresented: 0, credsUpdates: 0 };

// Options live in the (entrypoint-merged) config.json; read once at start —
// options apply on app restart, same as the Python side.
function loadConfig() {
  try {
    return JSON.parse(fs.readFileSync(path.join(ROOT, "config.json"), "utf8"));
  } catch {
    return {};
  }
}
const CFG = loadConfig();

// Exposure control. The full surface (QR page, /logs tail, /wipe-auth) is
// served only while the box is UNLINKED — that is exactly when a QR needs
// to be reachable (pairing, or a killed/evicted session resurfacing a QR)
// — or when the operator explicitly sets the app option `diagnostics`
// to "on" (applies on restart). Steady state (linked, diagnostics off):
// only the PII-free /state is reachable, so nothing sensitive — the QR,
// the log tail with phone numbers, the session-wipe endpoint — is ever
// exposed to the public internet.
function diagnosticsOn() {
  if (!fs.existsSync(path.join(AUTH, "creds.json"))) return true;
  return CFG.diagnostics === "on";
}

// Ready ping: when the session first becomes ready in this process run
// (after pairing, after a reboot, after any restart) send one short
// confirmation to the operator number, if configured. Network
// reconnects within a run do NOT re-ping; a failed ping retries on the
// next ready transition. This is also the operator's one-off test hook:
// set ping_text in the app options to send any test message on restart.
let pingSent = false;
async function sendReadyPing(s) {
  if (pingSent) return;
  const raw = String(CFG.ping_number || "").replace(/[^0-9]/g, "");
  if (!raw) return;
  pingSent = true;
  const jid = `${raw}@s.whatsapp.net`;
  const text =
    String(CFG.ping_text || "").trim() ||
    `🧪 DWRCA app — session ready\n\nThe RA info bot is linked and the app\nis ready to send. One-off confirmation ping.\n\n${CFG.signature || "— Automated message from DWRCA Bot"}`;
  try {
    await s.sendMessage(jid, { text });
    log(`ready-ping sent | ${jid}`);
  } catch (err) {
    pingSent = false; // allow a retry on the next ready transition
    log(`ready-ping FAILED | ${String(err.message).slice(0, 200)}`);
  }
}

// Optional self-refreshing pairing page (set QR_HTTP_PORT, e.g. in the
// Supervisor app). Solves the QR-expiry race: the image on screen is always
// the code the server is currently waiting for, so a pre-pointed camera
// scans a fresh one automatically. No other routes; safe on a home LAN.
const QR_PAGE = `<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DWRCA RA Info Bot - Pairing</title>
<style>
  body{font-family:system-ui,sans-serif;background:#111;color:#eee;display:flex;flex-direction:column;align-items:center;gap:14px;padding:24px}
  h1{font-size:18px;font-weight:600;margin:0}
  #status{font-size:15px;color:#9ad;min-height:1.2em}
  img{width:380px;height:380px;background:#fff;padding:10px;border-radius:8px}
  #groups{font-size:13px;color:#8b8;max-width:520px;text-align:center}
  #log{font-family:ui-monospace,Menlo,monospace;font-size:12px;color:#99a;max-width:640px;text-align:left;white-space:pre-wrap;margin:0}
</style>
</head>
<body>
  <h1>DWRCA RA Info Bot</h1>
  <div id="status">waiting for QR&hellip;</div>
  <img id="q" alt="QR" style="display:none">
  <div id="groups"></div>
  <pre id="log"></pre>
  <script>
    const img=document.getElementById('q'), st=document.getElementById('status'), gr=document.getElementById('groups'), lg=document.getElementById('log');
    function tick(){
      img.src='/qr.png?t='+Date.now();
      fetch('/state').then(r=>r.json()).then(s=>{
        st.textContent=s.status;
        img.style.display=s.qr?'block':'none';
        gr.textContent=(s.groups||[]).join('\\n');
      }).catch(()=>{});
      fetch('/logs').then(r=>r.text()).then(t=>{
        lg.textContent=t.trim().split('\\n').slice(-6).join('\\n');
      }).catch(()=>{});
    }
    tick(); setInterval(tick,1500);
  </script>
</body>
</html>`;

function startQrServer() {
  const port = parseInt(process.env.QR_HTTP_PORT || "", 10);
  if (!Number.isInteger(port) || port <= 0) return;
  http.createServer((req, res) => {
    const url = (req.url || "").split("?")[0];
    if (url === "/state") {
      // Always reachable: the health surface. No PII — status, counters,
      // group JIDs only.
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({
        qr: Boolean(lastQr),
        status: ready
          ? "Session ready — you can close this page."
          : lastQr
            ? "Scan now. QR refreshes every ~1.5s."
            : "Waiting for QR…",
        groups: groupsSeen,
        // Diagnostics: where the pairing attempt stands / went wrong.
        conn: DIAG.conn,
        lastClose: DIAG.lastClose,
        qrPresented: DIAG.qrPresented,
        credsUpdates: DIAG.credsUpdates,
      }));
      return;
    }
    // Everything below carries the QR, phone numbers in the log, or can
    // wipe the session: served only while unlinked or with diagnostics on.
    if (!diagnosticsOn()) {
      res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
      res.end("not found");
      return;
    }
    if (url === "/qr.png") {
      if (!lastQr) { res.writeHead(404); res.end(); return; }
      QRCode.toBuffer(lastQr, { width: 420, margin: 2 }, (err, buf) => {
        if (err) { res.writeHead(500); res.end(); return; }
        res.writeHead(200, { "Content-Type": "image/png", "Cache-Control": "no-store" });
        res.end(buf);
      });
    } else if (url === "/logs") {
      // Tail of the sender's own log (this box has no shell; the QR page
      // shows the last few lines so a failed pairing can be read in the
      // browser).
      let lines = [];
      try {
        lines = fs.readFileSync(LOG, "utf8").trimEnd().split("\n").slice(-40);
      } catch { /* no log yet */ }
      res.writeHead(200, {
        "Content-Type": "text/plain; charset=utf-8",
        "Cache-Control": "no-store",
      });
      res.end(lines.join("\n") + "\n");
    } else if (url === "/wipe-auth" && req.method === "POST") {
      // Forced re-pairing: clear the saved session; the process restarts
      // (exit 2 -> loop-sender relaunches) and presents a fresh QR.
      log("operator wipe-auth — session cleared, restarting for a fresh QR");
      try {
        fs.rmSync(AUTH, { recursive: true, force: true });
      } catch { /* already empty */ }
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ ok: true, note: "session wiped; fresh QR in a few seconds" }));
      setTimeout(() => process.exit(2), 250);
    } else {
      res.writeHead(200, { "Content-Type": "text/html" });
      res.end(QR_PAGE);
    }
  }).listen(port, "0.0.0.0", () => {
    log(`QR page listening on port ${port} (pairing setup; shows a live QR until linked)`);
  });
}

// Connection loop.
//
// v7 sockets are ONE-SHOT: autoConnect:true only means "connect at
// construction", and on ANY close the library destroys the socket — its
// default reconnect policy even refuses pre-login reconnects, "so a QR
// loop does not run forever". Pairing therefore looks like: QR presented
// (refs are limited per connection), phone scans, the server closes the
// connection (restart after pair-success), and the daemon MUST build the
// replacement socket or the phone times out with "couldn't log in".
// The loop owns that: on every close that isn't a hard session death
// (loggedOut / connectionReplaced — buildSocket wipes the session and
// exits 2 for those), wait, then build a fresh socket. A fresh socket
// means a fresh pairing QR if not linked yet, or a clean re-login with
// the saved session. One process, one socket at a time — no racing.
const RECONNECT_MS = 5000;

async function waitClose(s) {
  return new Promise((resolve) => {
    s.ev.on("connection.update", (u) => {
      if (u.connection === "close") {
        resolve(u.lastDisconnect?.error?.output?.statusCode ?? null);
      }
    });
  });
}

async function run() {
  for (;;) {
    const s = await buildSocket((update) => {
      if (update.qr) lastQr = update.qr;
      if (update.connection === "close") lastQr = null;
    });
    sock = s; // set before any "open" event can arrive, so drain() is safe
    s.ev.on("connection.update", ({ connection }) => {
      const was = ready;
      ready = connection === "open";
      // Log the visible groups once we're (re)linked — the operator needs
      // the group JIDs to fill the app options, and this box has no shell.
      if (ready && !was) {
        // Brief pause: the initial sync may still be settling at "open".
        setTimeout(async () => {
          try {
            const gs = await s.groupFetchAllParticipating();
            groupsSeen = Object.entries(gs).map(([jid, g]) => `${jid}  ${g.subject}`);
            for (const line of groupsSeen) log(`group visible | ${line}`);
            if (!groupsSeen.length) log("no groups visible (the bot number is not in any group yet)");
          } catch (e) {
            log("group listing failed: " + String(e.message).slice(0, 120));
          }
          await sendReadyPing(s);
        }, 5000);
      }
    });
    const code = await waitClose(s);
    if (
      code === DisconnectReason.loggedOut ||
      code === DisconnectReason.connectionReplaced
    ) {
      return; // buildSocket already wiped the session and exited
    }
    ready = false;
    lastQr = null;
    log(
      `connection lost (code=${code}); new socket in ${RECONNECT_MS / 1000}s (fresh QR if not yet linked)`
    );
    await new Promise((r) => setTimeout(r, RECONNECT_MS));
  }
}

void run().catch((e) => {
  log("fatal: " + String(e).slice(0, 200));
  process.exit(1);
});
startQrServer();

async function deliverOne(file) {
  const msg = JSON.parse(fs.readFileSync(file, "utf8"));
  const age = Date.now() - new Date(msg.created).getTime();
  if (age > MAX_AGE_MS) {
    fs.renameSync(file, path.join(STALE, path.basename(file)));
    log(`stale (skipped): ${msg.id} — queued ${Math.round(age / 3600000)}h ago`);
    return;
  }
  try {
    // group_id doubles as the destination JID: a group (…@g.us) or a
    // personal number (…@s.whatsapp.net, used for the first test).
    await sock.sendMessage(msg.group_id, { text: msg.text });
    fs.renameSync(file, path.join(SENT, path.basename(file)));
    log(`sent | ${msg.id} | ${msg.target} | ${msg.group_id}`);
  } catch (err) {
    fs.renameSync(file, path.join(FAILED, path.basename(file)));
    log(`FAILED | ${msg.id} | ${String(err.message).slice(0, 200)}`);
  }
}

async function drain() {
  if (!ready) return;
  let files;
  try {
    files = fs.readdirSync(OUTBOX).filter((f) => f.endsWith(".json")).sort();
  } catch {
    return;
  }
  for (const f of files) await deliverOne(path.join(OUTBOX, f));
}

setInterval(drain, POLL_MS);
