# DWRCA Microinfo

A surgical micro-info service for the Doddington & Rollo Residents'
Association (Wandsworth): pulls published info from
`wandsworth.gov.uk` (bin collections per building, mega skip days) and
pushes plain-language messages to per-building WhatsApp groups.

Design pattern: **sources → rules → targeted messages → channels**,
extensible to further council pages and delivery channels.

- **[SPEC.md](SPEC.md)** — the full design document: verified data
  sources, decisions, message house style, Raspberry Pi isolation,
  go-live checklist. Read this first.
- **watch.py** — entry point for the pipeline (stdlib-only Python).
- **service/** — sources, rules, messages, channels, CLI.
- **sender/** — WhatsApp sender daemon (linked device, `whatsapp-web.js`);
  drains the `outbox/` queue the watcher writes into.
- **ops/** — systemd units for the Raspberry Pi deployment.

## Quick start

```sh
python3 watch.py                # one run, channel from config.json (default dry_run)
python3 watch.py --no-save      # preview: show messages, never deliver
python3 watch.py --verbose      # dump every parsed Fact
python3 watch.py --source=megaskip   # one source only
python3 watch.py --channel=whatsapp  # override channel
```

Go-live (hardware, QR linking, group IDs, systemd) is the 9-step
checklist in **SPEC.md §12**.
