# DWRCA Micronews

A surgical micro-info service for the Doddington & Rollo Residents'
Association (Wandsworth): pulls published info from
`wandsworth.gov.uk` (bin collections per building, mega skip days) and
pushes plain-language messages to per-building WhatsApp groups.

Design pattern: **sources → rules → targeted messages → channels**,
extensible to further council pages and delivery channels.

Status: live-tested end to end 6 Dec 2026 (data pipeline + WhatsApp
paired + test DM delivered). Production: a [Home Assistant Supervisor
app](SPEC.md#8-operations-ha-supervisor-app-on-the-pi-4-always-on) on
the Pi 4 (`dwrca_micronews/`).

- **[SPEC.md](SPEC.md)** — the full design document: verified data
  sources, decisions, message house style, deployment model, isolation
  checklist. Read this first.
- **watch.py** — entry point for the pipeline (stdlib-only Python).
- **service/** — sources, rules, messages, channels, CLI.
- **sender/** — WhatsApp sender daemon (Baileys 7.1.0 pinned, linked
  device); drains the `outbox/` queue the watcher writes into.
- **dwrca_micronews/** — Supervisor app definition (image + config +
  entry loops); this repo is the app repository (`repository.yaml`).
- **ops/**, **sender/*.service** — legacy systemd units, reference only.

## Quick start (development)

```sh
python3 watch.py                # one run, channel from config.json (default dry_run)
python3 watch.py --no-save      # preview: show messages, never deliver
python3 watch.py --verbose      # dump every parsed Fact
python3 watch.py --source=megaskip   # one source only
python3 watch.py --channel=whatsapp  # override channel
```

The WhatsApp channel writes one JSON file per message into `outbox/`;
the sender daemon (`sender/`) drains it into the building's WhatsApp
group. A plain directory is the queue — no locks, the two halves can
never wedge each other.

## Operator runbook (Supervisor app)

The production box is the RA's Pi 4 running Home Assistant OS
(192.168.1.64). All day-to-day operations live there.

**The bot number** is the RA's own dedicated SIM (giffgaff PAYG) in a
cheap Android phone, profile "DWRCA RA Info Bot". The phone stays on
mobile data; it is never linked to the community number.

**Where state lives:** host `/data/apps/data/3208f30a_dwrca_micronews/micronews/`
(= `/data/micronews/` inside the container). The app's data dir is
isolated from core-ssh (HAOS per-app mounts) — the practical window
into it is the sender's HTTP endpoints below.

- **Pairing page** — `http://192.168.1.64:18765` (QR while unlinked,
  cycled automatically; "Session ready" + visible groups + a live
  6-line log tail once linked).
- **Diagnostics** — `GET http://192.168.1.64:18765/state` (JSON:
  connection state, last close code, QR/handshake counters),
  `GET …/logs` (tail of the sender log).
- **Forced re-pairing** — `curl -X POST http://192.168.1.64:18765/wipe-auth`
  (clears the session, the app resurfaces a fresh QR).
- **Exposure control:** the home network has a global IPv6, so the
  published port is not assumed LAN-only. While the session is
  *linked*, only the PII-free `/state` is served; the page, `/logs`
  and `/wipe-auth` are 404 — they return automatically while the box
  is *unlinked* (a QR must be reachable then), or set the app option
  `diagnostics` to `on` and restart to keep them while linked.
- **Logs** — `logs/sender.log` (WhatsApp), `logs/watch.log` (runs),
  `logs/runs.log` (audit).
- **Health** — HA → Settings → Apps → DWRCA Micronews (running/stopped,
  restart, options).
- **Set the audience** — App options → `arthur_court_group` (building
  messages) and/or `doddington_group` (mega-skip messages) = the
  destination JID(s). Group JIDs appear in `logs/sender.log` as
  `group visible | …`; for the shadow test on personal phones, put
  comma-separated numbers (plain numbers are normalized to
  `…@s.whatsapp.net`). Then restart the app — options apply on
  restart by design. A cleared option removes the destination.
- **Ready ping / one-off test** — App options → `ping_number` = the
  operator's WhatsApp number. Whenever the session first becomes ready
  in a process run (pairing, reboot, restart), the sender sends one
  short confirmation there. `ping_text` overrides the text, so any
  one-off test message can be sent: set it, restart, clear it.
- **Update** — bump `version` in `dwrca_micronews/config.yaml`,
  `docker buildx build --platform linux/arm64 -t
  ghcr.io/chavezheras/dwrca-micronews:<version> -f dwrca_micronews/Dockerfile .`
  with `--push`, push the repo; the App store shows *Update*. State
  (session, outbox, send-once keys, logs) survives by construction —
  only the code is re-copied from the image.

**Session rules**

- `sender/auth/` (dev) / `micronews/sender/auth/` (in the app data dir)
  *is* the bot number: anyone with it can impersonate the RA. Never in
  git, never in the image, never backed up (re-pairing is 30 seconds; a
  backup copy is a liability). The entrypoint's code refresh deletes
  exactly the code and never touches `sender/auth/`.
- **One process at a time:** a second daemon holding the same session
  evicts the first (close 440). When moving the session to a new box,
  start the new one and verify the resume *before* stopping the old.
- **Reconnects are daemon-owned** (Baileys v7 sockets are one-shot —
  see SPEC §8): after any close the sender rebuilds the socket in ~5 s,
  resuming the saved session cleanly. If a restart ever lands you on a
  QR page although the session should be linked, check the close code
  in `/state` (`lastClose`); a failed resume shows up in the log tail
  on the pairing page.
- **Kill switch:** bot phone → WhatsApp → Linked devices → log out the
  box (one tap, works even if the box is compromised). The sender
  detects the logout, wipes the dead session, and the loop resurfaces a
  fresh QR on :18765.

**Queueing a message by hand** (e.g. a one-off test DM): drop a JSON
file into `outbox/` (dev) or the app data dir's `outbox/`:

```json
{
  "id": "20261206T123000-00-test-dm",
  "event_key": "test:dm",
  "target": "test:personal",
  "group_id": "15550100000@s.whatsapp.net",
  "text": "🧪 Test message\n\n…",
  "created": "2026-12-06T12:30:00"
}
```

`group_id` is the destination: a group (`…@g.us`) or a personal number
(`…@s.whatsapp.net`). The sender drains every 5 s while the session is
ready; the file moves to `sent/`, `failed/`, or `stale/` (>24 h old).

## Supply chain

Exact pins + committed `package-lock.json`; the image builds with
`npm ci` (no audit, no lifecycle scripts in the tree — audited). The
image is rebuilt only by the maintainer; versioned tags only. Python
is stdlib-only (no pip).
