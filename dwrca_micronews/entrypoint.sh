#!/bin/sh
# DWRCA Micronews — Supervisor app entrypoint.
#
# Runs as root (Supervisor default) to do two housekeeping steps on the
# bind-mounted /data, then drops to the unprivileged `node` user.
#
#   1. image code -> /data/micronews  (fresh copy, state untouched —
#      including sender/auth, which the code-refresh never deletes)
#   2. /data/options.json merged into config.json (channel forced to
#      whatsapp; the Arthur Court group JID comes from app options)
#
# Then: the sender runs in a background restart-loop, the watcher loop
# runs in the foreground (its lifetime is the container's).
set -eu

APP=/data/micronews

# --- 1. Image code into the persistent data dir -------------------------
# Delete EXACTLY the code, copy the image's code in. Everything else in
# /data (sender/auth/, outbox/, sent/, failed/, state.json, logs/) is
# state and survives image updates by construction — the WhatsApp
# session lives at $APP/sender/auth and this refresh must never touch
# it (a `rm -rf $APP/sender` here would nuke the session on every start).
mkdir -p "$APP" "$APP/sender"
rm -rf "$APP/service"
rm -f  "$APP/watch.py" "$APP/config.json" \
      "$APP/sender/index.js" "$APP/sender/package.json" \
      "$APP/sender/package-lock.json"
rm -rf "$APP/sender/node_modules"
cp -a /opt/micronews/watch.py /opt/micronews/config.json "$APP"/
cp -a /opt/micronews/service "$APP"/service
cp -a /opt/micronews/sender/index.js \
      /opt/micronews/sender/package.json \
      /opt/micronews/sender/package-lock.json "$APP/sender/"
cp -a /opt/micronews/sender/node_modules "$APP/sender/"node_modules

# --- 2. Options -> config.json -------------------------------------------
# /data/options.json is written by the Supervisor from the app's options
# (see config.yaml `schema`). Options only take effect on a restart,
# which is the intended flow: set the group JID, restart the app.
python3 - "$APP/config.json" <<'PY'
import json, re, sys
from pathlib import Path

cfg_path = Path(sys.argv[1])
cfg = json.loads(cfg_path.read_text())

try:
    opts = json.loads(Path("/data/options.json").read_text())
except Exception:
    opts = {}

def dests(raw):
    """Split an option value into destination JIDs.

    Commas / whitespace separate several destinations (shadow test on
    personal numbers, or several groups per audience later). A value
    without a JID suffix is a phone number: it is normalized to the
    personal-number form, so `447XXXXXXXXX` and
    `447XXXXXXXXX@s.whatsapp.net` are equivalent.
    """
    out = []
    for part in re.split(r"[,\s]+", str(raw).strip()):
        if not part:
            continue
        if re.fullmatch(r"\+?[0-9]+", part):
            part = part.lstrip("+") + "@s.whatsapp.net"
        out.append(part)
    return out

# Audience routing, options as source of truth, synced both ways: a
# cleared option removes the (persisted) destination list.
groups = cfg.setdefault("groups", {})
for opt, target in (
    ("arthur_court_group", "building:Arthur Court"),
    ("doddington_group", "community:doddington"),
):
    ids = dests(opts.get(opt, ""))
    if ids:
        groups[target] = ids
    else:
        groups.pop(target, None)

# ping_number / ping_text: the sender's one-shot "session ready"
# confirmation (also the one-off test hook); empty = disabled. Options are
# the source of truth, so sync both ways: a cleared option must REMOVE the
# value (the config.json persists on /data across restarts — an add-only
# merge would keep a stale ping_text firing on every reboot).
for key in ("ping_number", "ping_text"):
    val = str(opts.get(key, "")).strip()
    if val:
        cfg[key] = val
    else:
        cfg.pop(key, None)

# diagnostics: "on" keeps the sender's full surface (QR page, /logs,
# /wipe-auth) available while the session is linked; empty (the default)
# serves only the PII-free /state once linked.
diag = str(opts.get("diagnostics", "")).strip().lower()
if diag == "on":
    cfg["diagnostics"] = "on"
else:
    cfg.pop("diagnostics", None)

# This app exists to deliver; never fall back to dry-run in production.
cfg["channel"] = "whatsapp"
cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")
PY

# --- 3. Ownership ---------------------------------------------------------
# `node` is the image's own unprivileged user (uid 1000).
chown -R node:node /data

# --- 4. The two loops ------------------------------------------------------
runuser -u node -- /opt/micronews/loop-sender.sh &
exec runuser -u node -- /opt/micronews/loop-watch.sh
