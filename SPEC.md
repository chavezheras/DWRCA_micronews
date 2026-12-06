# DWRCA Micronews

**Scope & design — pilot: rubbish collections + mega skip days**
Status: end-to-end live-tested 6 Dec 2026 (data pipeline + WhatsApp pairing +
test DM delivered to the owner's own number). Production deployment is a
Home Assistant Supervisor "app" on the Pi 4 (§8).

---

## 1. What this is

A surgical micro-info service for the Doddington/Rollo community. Instead of
expecting residents to find and parse the Wandsworth Council website, the
service finds the few facts that matter to each building and delivers them as
short, plain-language messages to the right WhatsApp group, as soon as they
are published or happen.

It starts with two public council pages (rubbish & recycling collections per
property, and the borough-wide Mega Skip Days list) but is built so further
sources can be added without redesign.

## 2. Why

From the 30 November general meeting:

- **Mega skips are announced too late.** Residents asked for 1–3 weeks' notice
  of skip visits (Action #12: "Push for earlier notice … post dates on
  WhatsApp"). The council actually publishes ~2 weeks ahead — the information
  exists, it just never reaches people in a usable form.
- **Cleaning/collection accountability.** The cleaning working group asked for
  "reliable scheduled cleaning … simpler, transparent reporting … performance
  reported at block level." The council's own My Property page records a
  **"Completed \<time\>"** stamp per property when a collection crew finishes —
  timestamped, verifiable evidence a crew did its round.
- **The communication gap.** Most estate information lives on a confusing
  council website. The estate's residents — older, varying literacy, digital
  divide — do not browse it or find it. The RA already runs per-building
  WhatsApp groups; what is missing is the *content pipeline*.

## 3. Design pattern

```
  ┌────────────┐      ┌────────────┐      ┌────────────┐
  │  SOURCES   │      │   RULES    │      │  CHANNELS  │
  │ adapters:  │ ───► │ Facts +    │ ───► │ Events →   │
  │ fetch and  │      │ "now"      │      │ audience   │
  │ normalise  │      │  → Events  │      │ tags →     │
  └────────────┘      └────────────┘      │ deliver    │
        ▲                    │            └────────────┘
        │                    ▼                   │
  public data         ┌──────────┐              ▼
  (council today;     │  STATE   │         audit log
   more tomorrow)     │ sent     │        (what, when,
                      │ keys     │         to whom, why)
                      └──────────┘
```

- **Fact** — the *current state* of one monitored subject. Today: one per
  building per waste stream (`property:Arthur Court:recycling`), one for the
  skip list (`megaskip`).
- **Event** — "something worth announcing exactly once". Every event has a
  stable, time-bound key (`skip:2026-12-12:<location>`,
  `completed:<building>:<waste>:<date>`), so *send-once* reduces to "is this
  key in STATE?". Deduplication is automatic, no special cases.
- **Targeting** — each event carries an audience tag: `building:<name>` (that
  building's group) or `community:doddington` (all estate groups). This is
  where "my building, my street, my neighbourhood" lives.
- **Channel** — how events get delivered. Pilot: `dry_run` (print + audit
  log, nothing reaches residents). Next: WhatsApp to the existing groups.
  Later: noticeboard print, email, SMS…
- **Canary** — if a page's structure changes, sources fail loudly (exit 1,
  no state change, operator alerted). Never fail silently; never send a
  half-parsed message.

**Extension cost:** new source = one function + one registry line.
New rule = one function. New channel = one class. That is the pattern.

## 4. Data sources (verified 1 Dec 2026)

| Source | URL | Format | Freshness | Lead time |
|---|---|---|---|---|
| My Property (per building) | `wandsworth.gov.uk/my-property/?UPRN=<uprn>` | server-rendered HTML | next day known in advance; "Completed \<time\>" appears when the crew logs the job | immediate (same day) |
| Mega Skip Days | `wandsworth.gov.uk/mega-skip-days` | server-rendered HTML: `<h3>` date + `<ul>` locations | published ~2 weeks before each skip day (16 Nov page listed 28 Nov and 12 Dec) | ~2 weeks |

Verified findings that make this easy:

- **No JSON API, but no need** — both pages are fully server-rendered; a
  plain `GET` + tolerant HTML parse works. No JavaScript, no login, no key.
- **Collection days are banded per building, not per flat.** Tested four
  different UPRNs in Arthur Court plus Lucas Court: identical schedules and
  identical "Completed" stamps. → **one UPRN per building** is enough; one
  message serves the whole building group.
- **The council removes old skip dates** as they pass, so "new section
  appeared" is a clean trigger.
- **No robots.txt exists.** Polling volume is trivial (~2 requests per 30
  minutes for the pilot) with an identifying User-Agent and honest contact
  details — polite by any standard.
- **UPRN per building is obtainable** via
  `GET /my-property/?postcode=SW11 5JA` (server-rendered option list of all
  properties with their UPRNs) — no API key, no third-party service.

## 5. Honest data gap

The communal-area **cleaning contractor's** schedule is *not* published on
the council website (the Street cleaning card only says "Cleaned by the
Housing department"). So this service can verify **bin-collection rounds**
(council data) but cannot automatically verify communal cleaning rounds.

Extension when wanted: the contractor or RA feeds the schedule (a weekly
email, a shared sheet, or "done" confirmations per block) and the same
pipeline posts it — one new source. This directly serves the cleaning working
group's ask for transparent, block-level performance reporting.

## 6. Message design

House style for older residents, varying literacy, and small screens:

- One fact per message; short lines; plain words; no jargon.
- Emoji as visual anchors (📢 📅 📍 ⏰ ✅ 🗓️).
- Dates written out in full ("Saturday 12 December"), never "12/12".
- **Dates and times are bold** (WhatsApp `*…*`) — the one piece of
  formatting, because the date is the fact.
- Signed "**— Automated message from DWRCA Bot**", then the **source
  line** (settled 6 Dec, after go-live testing on the RA's own phones):
  `source: <the council page the fact came from>` — the only link we
  ever send, and it is attribution, not a call to action (property
  facts cite that building's my-property page; skip facts cite the
  mega-skip-days page).
- Low frequency: one reminder per collection day (rubbish + recycling
  share one combined message when they fall on the same day), one
  "collected" per stream per day, skip notices only for estate locations.

Four message types in the pilot:

```
🗓️ Reminder — Arthur Court
Tomorrow (*Tuesday 08 December*) is rubbish and recycling collection.
Please put your rubbish and recycling bins out.
— Automated message from DWRCA Bot
source: https://www.wandsworth.gov.uk/my-property/?UPRN=100022624484&propertyidentified=Select
```
(combined when rubbish + recycling share a day; otherwise one message
per stream, e.g. "is recycling collection / put your recycling bin out")

```
✅ Rubbish collected — Arthur Court
Today at *12.54pm*.
If your bin was NOT emptied, tell the RA — we can report it.
— Automated message from DWRCA Bot
source: https://www.wandsworth.gov.uk/my-property/?UPRN=100022624484&propertyidentified=Select
```

```
📢 MEGA SKIP DAY
📅 *Saturday 12 December*
📍 <location exactly as the council lists it>
⏰ *9am until 12pm* (or until the skip is full)
Arrive early — they fill up quickly.
✅ Free: up to 6 large items
Proof of address may be asked.
— Automated message from DWRCA Bot
source: https://www.wandsworth.gov.uk/mega-skip-days
```
(sent as soon as the day appears on the council page — ~2 weeks ahead)

```
📢 MEGA SKIP DAY — TOMORROW
📅 *Sunday 13 December*
📍 <location>
…same body as the announcement, including the source line…
```
(the day-before repeat, so the notice lands while it is still actionable)

## 7. Delivery: WhatsApp

The official API (Meta/Twilio) cannot post into the RA's existing groups
without templates, business verification and — for groups — features it
doesn't really support, so the pilot uses a **linked device**: a small Node
daemon (`sender/index.js`, Baileys v7.1.0 — pure Node, no browser) that
acts as a WhatsApp linked device of the RA's **own dedicated bot number**
(cheap SIM in a cheap Android phone — see the decision below).

**Library note (settled 6 Dec 2026):** WhatsApp stopped accepting *new
device registrations* from the legacy Baileys 6.x client protocol (server
rejects the registration request with close code 405, from any IP —
6.7.24 is the last legacy release). Baileys **7.1.0** registers cleanly;
its crypto is WASM, so one pinned dependency tree runs unmodified on the
Pi (aarch64) and dev machines. **v7 sockets are one-shot**: `autoConnect`
only means "connect at construction" — on *any* close the library
destroys the socket and reconnects nothing, so the daemon owns the
connection loop (rebuild the socket ~5 s after every non-fatal close;
one socket per process — see §8 for the full close-code table).

**How it works, concretely:**

1. **Link (one time, and whenever re-linking is needed):** start the sender
   with `QR_HTTP_PORT=18765` → the pairing page
   (`http://<host>:18765`) shows a live QR that self-refreshes every 1.5 s
   (a pre-pointed camera therefore always scans an unexpired code — the
   QRs rotate ~20 s). On the **bot phone**: *WhatsApp → Settings → Linked
   devices → Link a device* → scan. The session is saved under
   `sender/auth/`; restarts resume it, no re-scan. After a 515
   ("restart required" — the server's normal post-pairing handshake) the
   session reopens automatically. If the session ever drops (weeks–months,
   or a phone reinstall), a new QR appears on the page — a 30-second job,
   done by the owner, with no one else's phone involved.
2. **Groups:** the number must be in a group to post in it (true by
   construction). The sender auto-logs `groupID  name` for every visible
   group on each session open (and shows them on the pairing page); the
   IDs go into `config.json → groups` (in the Supervisor app, via the
   `arthur_court_group` option).
3. **The queue.** Python never touches WhatsApp: `watch.py` writes one JSON
   file per (event, group) into `outbox/`. The sender daemon (always on,
   systemd) picks files up every 5 s and sends them. `sent/` = delivered,
   `failed/` = needs a look, `stale/` = queued >24 h ago and skipped
   (a "collected today at 12.54pm" message is useless a day later — never
   re-sent, logged instead). Plain directories as a queue: no locks, no
   wedging between the two halves.
4. **Send-only by design.** The bot never replies to residents, never reads
   conversations, never contacts anyone outside the configured groups.
5. **Safety in the queue path:** an event with no configured group is
   skipped with a loud warning and *not* marked sent — it retries every run
   until the group is configured (tested).

**The number decision (settled, 1 Dec 2026):** the bot gets its **own
dedicated number** — a cheap SIM (registered in the owner's name, per UK
SIM rules) in a cheap Android phone, with the WhatsApp profile name set to
something like "DWRCA RA Info Bot". This removes:

- **Dependency on the RA's community phone** (held by the chair): linking,
  re-linking and the kill switch all happen with hardware the owner
  already has — no visits, no dependencies that survive chair turnovers.
- **Ban risk to the RA's official number.** The community number is never
  linked to the bot and stays 100% human-operated. If the bot number is
  ever banned (rare at this volume: ≤3 msgs/day/group, pre-composed
  content, zero auto-reply), the cost is a new ~£5 SIM and re-adding the
  number to each group — ~15 minutes of admin.
- **A transparent presence in the groups:** residents see a clearly
  labelled information bot, rather than a familiar number that suddenly
  starts posting automated messages.

**Cheapest hardware (UK, checked 1 Dec 2026):**

- *Phone* — only needs to run WhatsApp and anchor the account (any Android
  12+; WhatsApp's minimums keep rising). Best options in order: a spare
  Android phone from family/friends (**£0**); new **TCL 501, ~£55**
  (Argos, Android 13 Go, 30-day returns); refurbished **Xiaomi Redmi 9AT
  ~£50** (check it can run Android 12 before buying) or **Samsung XCover
  Pro ~£57** / **Galaxy A32 5G ~£76** (12-month warranty).
- *SIM* — **giffgaff "classic" PAYG** (O2 network, no plan, no monthly
  fee, no credit check): one ~£10 top-up and the credit **stays on the
  account until used — no time expiry**. The number self-maintains:
  giffgaff only recycles after 6 months of zero activity, and the bot
  phone's weekly mobile-data sync *counts* as activity. Ongoing cost is
  single-digit pounds per year (10p/MB from credit), paid only when the
  balance dips. Fallback if that's unavailable: Talkmobile £4.95 or
  Lebara £5, 30-day rolling plans. UK SIM registration (photo ID) is a
  few minutes online.
- **Total: ~£60–75 once, single-digit £/year ongoing.** The phone lives
  plugged in somewhere safe, on for ~10 minutes a week.

**Kill switch, always in the owner's pocket:** bot phone → Linked devices →
log out the Raspberry Pi. One tap disconnects the bot, no matter what.

## 8. Operations (HA Supervisor app on the Pi 4, always on)

**Deployment model (settled 6 Dec 2026):** the Pi runs
**Home Assistant OS** (HAOS 18.5, aarch64, 192.168.1.64), so the service is
packaged as a Supervisor **slim app** ("add-on"): a custom container image
plus a `config.yaml` (verified against the Supervisor source: every app
container gets its data dir bind-mounted read-write at `/data` on the host
at `/data/apps/data/<slug>`, and the Supervisor writes `/data/options.json`
from the app's options). The image tag always equals the app `version`.

**Image** (`dwrca_micronews/Dockerfile`, published to
`ghcr.io/chavezheras/dwrca-micronews`):

- `node:20-bookworm-slim` + distro `python3` (the watcher is **stdlib
  only** — no pip) + `tzdata` (container pinned to `Europe/London`).
- Code + pinned deps baked into `/opt/micronews` (immutable, `npm ci` from
  the committed lockfile). Both loops run as the image's own unprivileged
  `node` user (uid 1000); the entrypoint drops from root via `runuser`
  after fixing ownership of the bind-mounted `/data`.
- Two processes, one container: **`loop-sender.sh`** (the Baileys daemon
  in a restart loop, background; the loop covers process exits, including
  loggedOut / connectionReplaced → wipe + exit(2), which resurfaces the
  QR page) and **`loop-watch.sh`** (foreground — runs `watch.py` at each
  :00/:30 inside 07:30–18:30).

  **Baileys v7 sockets are ONE-SHOT** (proven from the 7.1.0 source,
  `lib/Socket/socket.js` + `lib/Utils/reconnect.js`): `autoConnect: true`
  only means *connect at construction* — on ANY connection end the
  library destroys the socket and reconnects nothing (its default
  reconnect policy even refuses pre-login reconnects, "so a QR loop does
  not run forever"). The daemon therefore owns a connection loop: on
  every non-fatal close it rebuilds the socket ~5 s later — a fresh
  pairing QR if not linked, a clean re-login with the saved session if
  linked. Without it, pairing hangs: the phone scans, the server closes
  the connection (515 restart after pair-success), and the phone times
  out with "couldn't log in". Close codes: 408 = QR-ref exhaustion
  (loop → fresh QR), 515 = restart required (normal post-pairing),
  401 loggedOut / 440 connectionReplaced = wipe session + exit 2.

**Entry flow** (`entrypoint.sh`, every start):

1. Image code → `/data/micronews` (delete-exactly-the-code, then copy;
   everything else in `/data` is state and survives image updates).
2. Merge `/data/options.json` into `config.json`, **both ways** (set and
   clear): `arthur_court_group` → `groups["building:Arthur Court"]`, and
   `channel` forced to `whatsapp`. The merge is a sync, not an
   add-only copy, because `config.json` persists on `/data` across
   restarts: a value cleared in the HA UI must *remove* the stale key
   or it would re-fire on every reboot (e.g. a test `ping_text`).
   Options apply on restart — that is the intended flow: set the group
   JID, restart the app.
3. `chown` `/data`, drop to `micronews`, run the loops.

**Installation** (Supervisor ≥ 2026.2 calls these "Apps"): the repo is an
app repository (`repository.yaml` at root; the Supervisor clones it with
Git). Once: **Settings → Apps → Install app → Repositories → add
`https://github.com/chavezheras/DWRCA_micronews`**, then install
*DWRCA Micronews*. The ghcr package must be **public** (or the Supervisor
needs a pull secret).

**State layout inside the app** (all under `/data/micronews/`, i.e. host
`/data/apps/data/dwrca_micronews/micronews/`):

```
auth/          the WhatsApp session — crown jewel, never in git
outbox/ sent/ failed/ stale/   the queue and its outcomes
state.json     sent event keys
logs/runs.log  audit trail (watcher)
logs/sender.log, logs/watch.log   loop logs
```

**Operator window (proven via mountinfo):** HAOS isolates each app's
data dir from core-ssh — the app's `/data/apps/data/<slug>` is *not*
reachable from a core-ssh shell (that `/data` is the core-ssh app's own
mount). The only window into the running app is the sender's HTTP on
port 18765 (LAN only):

- `GET /` — pairing page: live QR while unlinked (cycled automatically
  after QR-ref exhaustion), "Session ready" + visible groups once
  linked, plus a 6-line live log tail.
- `GET /state` — JSON: `qr`, `status`, `groups`, and pairing
  diagnostics (`conn`, `lastClose`, `qrPresented`, `credsUpdates` —
  the creds count shows how far a failed handshake got).
- `GET /logs` — tail (40 lines) of the sender log.
- `POST /wipe-auth` — clear the saved session; the process restarts
  and presents a fresh QR (forced re-pairing without the phone).

**Exposure control (settled 6 Dec 2026):** the home network is
dual-stack with a global IPv6, so the published port cannot be
assumed LAN-only, and HAOS core-ssh has no firewall tools. The sender
therefore gates its own surface: while the session is **linked**,
only the PII-free `GET /state` is served; the pairing page, `/logs`
(which carries phone numbers) and `/wipe-auth` (which can force a
session wipe, resurfacing a scannable QR) are 404. They come back
automatically whenever the box is **unlinked** (pairing, or a
killed/evicted session) — exactly when the QR must be reachable — and
on demand via the app option `diagnostics: "on"` (applies on
restart). Steady state on the public internet: a health JSON with no
personal data, nothing actionable.

**Isolation checklist for a bot living on a home network:**

- **Container isolation:** the app is its own container with its own
  unprivileged user; the host is HAOS (locked, no shell access by design).
- **The session file is the crown jewel:** `auth/` *is* the bot number's
  session — anyone with it can impersonate the RA. It lives only in the
  app's data dir (host `/data/apps/data/dwrca_micronews/`), never in git,
  never in the image. HAOS has no full-disk encryption yet; the practical
  protections are the LAN-only network and the kill switch below.
  Re-scanning the QR is 30 seconds, so *never* back the session up —
  a backup of it is a liability, not a convenience.
- **Network:** the container only makes *outbound* connections to
  WhatsApp. Port 18765 (pairing page) listens on the LAN only; once
  paired it just reports "Session ready".
- **Supply chain:** exact pins + committed lockfile, `npm ci` at build
  time, tree audited (0 vulns, no lifecycle scripts), image rebuilt only
  by the maintainer, versioned tags only (no mutable `latest` on the
  install path).
- **Updates:** bump `version` in `config.yaml`, build+push the matching
  image tag, push the repo; the App store shows *Update* and the entry
  flow re-runs with state intact.
- **Kill switch:** bot phone → Linked devices → log out the container
  (one tap, works even if the box is compromised). The sender detects
  loggedOut, wipes the dead session, and surfaces a fresh QR.

**One-process-at-a-time rule:** only one daemon may hold the session at a
time (two sockets on one session evict each other — close 440). When
migrating the session to a new box, start the new daemon and verify the
resume *before* stopping the old one, then stop the old.

**Other operations:**

- **The bot phone stays on mobile data, never on Wi-Fi.** giffgaff counts
  only mobile-data connections as the activity that keeps the number
  alive; a phone happily syncing over Wi-Fi burns no credit and
  registers no usage. (Also: the Pi does the sending, so the phone
  barely uses anything either way.)
- **State:** `state.json` — sent event keys. Safe to delete (worst case:
  one duplicate message).
- **Audit:** `logs/runs.log` — every queued/sent/stale/failed item and every
  run. Doubles as the accountability record.
- **Failure modes:** canary (site layout changed) → exit 1, nothing sent or
  saved, visible in the log; WhatsApp auth drop → new QR to scan; a failed
  send lands in `failed/` for inspection.
- **Maintenance:** stdlib-only Python, one pinned Node dependency tree.
  ~10 min/week.

## 9. Risks & mitigations

| Risk | Mitigation |
|---|---|
| Council redesigns the pages | canary fails loudly; parsing isolated per source; ~1 h fix |
| WhatsApp bans the bot number | the RA's community number is never linked; the bot has its own cheap SIM; very low volume; a ban costs a new ~£5 SIM + re-adding the number to groups |
| Messages misread as official council communications | signed "RA"; content only restates published council facts; residents know it's the RA |
| Wrong UPRN → wrong building's days | verify each UPRN against the council page before go-live; re-check if dates look wrong |
| Scrape seen as abusive | ~100 requests/day, identifying UA, contact details included |
| Volunteer dependency | single entry command, no dependencies, this document |

## 10. Roadmap (direction, not commitment)

- **v0 (now):** dry-run pipeline; rubbish + mega skip; Arthur Court pilot.
- **v1 (weeks 1–2):** WhatsApp channel wired; Arthur Court live; skip notices
  to all Doddington groups.
- **v2:** remaining Doddington/Rollo blocks (one UPRN + group ID each —
  UPRNs are cheap to harvest from the council's postcode list).
- **v3 candidates (each = one source + rules):** planning applications near
  a building (the My Property page already shows them), the council's major
  works list, street-care updates, water stoppages, library/community
  events. Other channels: weekly noticeboard digest (PDF), email.

## 11. Pilot plan (4 weeks, Arthur Court)

**Scope:** Arthur Court group for collections; all Doddington/Rollo groups
for mega skip notices (skip locations matching the estate keyword list).

**Success criteria:**
1. Every skip day touching the estate is announced within 24 h of the
   council publishing it, i.e. ≥2 weeks before the day.
2. A visible share of residents confirm they saw the messages (check by
   WhatsApp reaction / at the February meeting).
3. At least one "collected at \<time\>" message is used to support or
   resolve a complaint about a missed round.
4. Zero wrong or duplicate messages; any canary failure fixed the same day.

**Decisions (settled, 1 Dec 2026):**
1. Bot number: the **RA's own dedicated SIM + cheap Android phone**,
   labelled as the RA info bot (§7). The community number is never linked.
2. Hosting: **Raspberry Pi at home, always on** (§8 — isolation checklist).
3. Sign-off on the three message wordings in §6.
4. Skip-location keyword list (currently estate street names; note: the
   currently listed 12 Dec skip at Stormont Road SW11 5EN was checked and is
   in the Lavender ward, correctly *not* targeted).

## 12. Status & effort

**Done (6 Dec 2026):** sources, tolerant parsing, rules, targeting,
send-once state, dry-run channel, audit log, config, canary — tested live
(correctly detected the 12.54pm rubbish completion at Arthur Court,
parsed the 12 Dec skip list, correctly ignored non-Doddington skips).
WhatsApp delivery live-tested on the production box: Baileys 7.1.0
(pinned) freshly paired **on the Pi** to the RA's own dedicated
SIM/phone; the one-shot-socket connection loop (§8) was written,
verified, and exercised by a real scan (test DM delivered, confirmed).
Deployment live as a Home Assistant Supervisor app, version **1.0.4**
(`ghcr.io/chavezheras/dwrca-micronews:1.0.4`); the dev-machine session
was retired (logged out, session wiped, daemon stopped). The store
`boot`-string and options-nesting gotchas are fixed in-repo. The
sender's pairing surface is gated behind session state (§8) because
the home network has a global IPv6. The pilot is in a **two-day
shadow test** (6–8 Dec): both audience tags route to the RA's own
phones (comma-separated personal numbers) instead of a group.

**Remaining (go-live, two phases):**

*Shadow test (~2 days, 6–8 Dec):* messages go to the RA's own phones
only — the bot DMs the RA and their partner; both are told in advance
that test messages will arrive, exactly as the group messages will
later. Set `arthur_court_group` **and** `doddington_group` to the two
personal numbers (comma-separated — the entrypoint normalizes plain
numbers to `…@s.whatsapp.net`), restart, and watch a couple of real
runs land on both phones.

*Then the group:*
1. ~~Hardware~~ done: giffgaff PAYG SIM in a cheap Android phone,
   profile name "DWRCA RA Info Bot". Phone stays on **mobile data**
   (never Wi-Fi in normal operation).
2. ~~Install + pair on the Pi~~ done (6 Dec): app repo added, app
   installed, QR scanned, `session ready`, ready-pings delivered.
3. ~~Retire the dev-machine session~~ done (6 Dec).
4. Add the bot number to the Arthur Court group (group admins do it);
   the group JID appears in the sender log + pairing page
   (`http://192.168.1.64:18765`).
5. Set `arthur_court_group` to the group JID (clear the shadow-test
   numbers), restart — cross-check the JID against the group name in
   the log (a group ID in the wrong slot is the only real
   misconfiguration risk).
6. One test message into the Arthur Court group; then it's live
   (~7 Dec: first real messages are the combined rubbish + recycling
   reminder for the 8 Dec collections).

**Ongoing:** ~10 min/week (canary in the audit log; app health in HA).

## File layout

```
DWRCA_micronews/            (this repo; also the Supervisor app repository)
  repository.yaml     HA app-repo declaration (name, url, maintainer)
  watch.py            entry point: python3 watch.py [--no-save|--verbose|--source=…|--channel=…]
  config.json         blocks (UPRN + group label), groups (target → group ID(s)),
                      skip keywords, toggles, channel (repo default: dry_run)
  state.json          sent event keys (generated; safe to delete)
  outbox/             pending queue for the WhatsApp sender (generated)
  sent/ failed/ stale/   outbox outcomes (generated)
  logs/runs.log       audit trail (generated)
  service/
    sources.py        source adapters + registry (property, megaskip)
    rules.py          Facts → Events (audience tags, send-once keys)
    messages.py       the wording (house style)
    channels.py       dry_run channel; whatsapp channel (queues into outbox/)
    cli.py            orchestration: sources → rules → channel → state
  sender/
    index.js          WhatsApp sender daemon (Baileys v7 linked device,
                      drains outbox/; QR page on QR_HTTP_PORT)
    package.json      pinned tree: @whiskeysockets/baileys 7.1.0 + qrcode
    package-lock.json committed; `npm ci` at build
    auth/             the session — crown jewel, never in git, never back up
    *.service         legacy systemd units — reference only (§8 supersedes)
  dwrca_micronews/    Supervisor app definition (name = app slug)
    config.yaml       slug, version, arch aarch64, image, boot, port, options
    Dockerfile        node:20-bookworm-slim + python3 (stdlib) + tzdata
    entrypoint.sh     code→/data copy, options→config merge, user drop, loops
    loop-sender.sh    restart loop around the sender (background)
    loop-watch.sh     :00/:30 runs of watch.py, 07:30–18:30 (foreground)
  ops/                legacy systemd units — reference only
  .dockerignore       build-context hygiene (context = repo root)
  README.md           quick start + operator runbook
  SPEC.md             this document
```
