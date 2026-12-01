# DWRCA Micronews

**Scope & design — pilot: rubbish collections + mega skip days**
Status: data pipeline working (dry-run), tested live 1 Dec 2026. WhatsApp delivery pending.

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
- Emoji as visual anchors (📢 📅 📍 ⏰ ✅ 🗓️); no links at all in the pilot.
- Dates written out in full ("Saturday 12 December"), never "12/12".
- Always signed by the RA, always with a route for raising a problem.
- Low frequency: at most ~1–2 messages per building per week.

Three message types in the pilot:

```
✅ Rubbish collected — Arthur Court
Today at 12.54pm.
If your bin was NOT emptied, tell the RA — we can report it.
— Doddington & Rollo Residents' Association
```

```
🗓️ Reminder — Arthur Court
Tomorrow (Thursday 3 December) is Food waste collection.
Please put your Food waste bin out.
— Doddington & Rollo Residents' Association
```

```
📢 MEGA SKIP DAY
📅 Saturday 12 December
📍 <location exactly as the council lists it>
⏰ 9am until 12pm (or until the skip is full)
✅ Free: up to 6 large items
Bring proof of address.
— Doddington & Rollo Residents' Association
```

## 7. Delivery: WhatsApp

The official API (Meta/Twilio) cannot post into the RA's existing groups
without templates, business verification and — for groups — features it
doesn't really support, so the pilot uses a **linked device**: a small Node
daemon (`sender/index.js`, whatsapp-web.js) that acts as a WhatsApp Web
device of the RA's **own dedicated bot number** (cheap SIM in a cheap
Android phone — see the decision below).

**How it works, concretely:**

1. **Link (one time, and whenever re-linking is needed):** start the sender
   on the Raspberry Pi → it prints a QR → on the **bot phone**: *WhatsApp →
   Settings → Linked devices → Link a device* → scan. The session is saved
   under `sender/auth/`; restarts need no re-scan. If the session ever
   drops (weeks–months, or a phone reinstall), the sender prints a new QR —
   a 30-second job, done by the owner, with no one else's phone involved.
2. **Groups:** the number must be in a group to post in it (true by
   construction). Run `npm run groups` once; it prints
   `groupID  name` lines; paste the IDs into `config.json → groups`.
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

## 8. Operations (Raspberry Pi at home, always on)

**Units** (in `ops/` and `sender/`; adjust paths/user to the actual install):

- `dwrca-micronews-watch.timer` — runs `watch.py` every 30 min, 07:30–18:30
  (`Persistent=true`: a missed tick while the Pi was off runs on boot —
  **outages delay messages, never lose them**, because the pipeline is
  stateful pull).
- `dwrca-micronews-wa-sender.service` — the Node daemon, `Restart=always`.

**Isolation checklist for a bot living on a home network:**

- **Fresh OS install, dedicated user `bot`** (no sudo), nothing personal on
  the same Pi.
- **The session file is the crown jewel:** `sender/auth/` *is* the bot
  number's session — anyone with it can impersonate the RA. Keep it
  `chmod 700`, owned by `bot`, never copied/backed up anywhere (re-scanning
  the QR is 30 seconds). Ideally the Pi's SD/eMMC is **full-disk encrypted**
  so the card can't be pulled and read offline.
- **Network:** the bot only ever makes *outbound* connections to WhatsApp.
  `ufw` default-deny inbound; SSH for maintenance from the LAN only (or
  better, Tailscale, and nothing exposed on the LAN). Optional extra
  isolation: put the Pi on a guest SSID/VLAN so it can't reach personal
  devices on the home network at all.
- **Updates:** OS unattended security upgrades on; Node and npm deps pinned
  (the sender only restarts when we deploy).
- **Kill switch:** bot phone → Linked devices → log out the Pi
  (one tap, works even if the Pi is compromised).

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

**Done (this week):** sources, tolerant parsing, rules, targeting, send-once
state, dry-run channel, audit log, config, canary — tested live
(correctly detected the 12.54pm rubbish completion at Arthur Court,
parsed the 12 Dec skip list, correctly ignored non-Doddington skips).
WhatsApp queue path built and tested: events → `outbox/` JSON, group
resolution, loud warning + retry when no group is configured, stale
protection, audit lines.

**Remaining (go-live checklist, ~1 h of hands-on time):**
1. Buy the bot hardware (§7): cheap Android 12+ phone + giffgaff classic
   PAYG SIM, one ~£10 top-up; register the SIM (photo ID, online, few
   minutes). Note the bot phone must stay on mobile data, not Wi-Fi.
2. Set the bot phone's WhatsApp profile name to e.g. "DWRCA RA Info Bot"
   and a neutral profile picture.
3. Add the bot number to each Doddington/Rollo group (one-time admin task
   per group — the group admins do it).
4. On the Pi: install Node 18+, `apt install chromium`, copy the repo to
   `/home/bot/DWRCA_micronews`, `cd sender && npm install`.
5. `npm start` → scan the QR from the bot phone.
6. `npm run groups` → fill `config.json → groups` with the real group IDs
   (cross-check the names — a group ID in the wrong slot is the only real
   misconfiguration risk in this system).
7. Set `"channel": "whatsapp"` in `config.json`.
8. Install the systemd units (`ops/`, `sender/`), `systemctl enable
   dwrca-micronews-watch.timer dwrca-micronews-wa-sender`.
9. One test message into Arthur Court's group; then it's live.

**Ongoing:** ~10 min/week.

## File layout

```
DWRCA_micronews/
  watch.py          entry point: python3 watch.py [--no-save|--verbose|--source=…|--channel=…]
  config.json       blocks (UPRN + group label), groups (target → group ID(s)),
                    skip keywords, toggles, channel
  state.json        sent event keys (generated; safe to delete)
  outbox/           pending queue for the WhatsApp sender (generated)
  sent/ failed/ stale/   outbox outcomes (generated)
  logs/runs.log     audit trail (generated)
  service/
    sources.py      source adapters + registry (property, megaskip)
    rules.py        Facts → Events (audience tags, send-once keys)
    messages.py     the wording (house style)
    channels.py     dry_run channel; whatsapp channel (queues into outbox/)
    cli.py          orchestration: sources → rules → channel → state
  sender/
    index.js        WhatsApp sender daemon (linked device, drains outbox/)
    package.json    one dependency tree (whatsapp-web.js + qrcode)
    auth/           the session — crown jewel, chmod 700, never back up
    dwrca-micronews-wa-sender.service
  ops/
    dwrca-micronews-watch.service / dwrca-micronews-watch.timer
  SPEC.md           this document
```
