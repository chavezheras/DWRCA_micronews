# DWRCA Micronews — Home Assistant Supervisor app
#
# Two runtimes, one container:
#   * the Node/Baileys sender  — holds the linked WhatsApp session,
#     drains ../outbox into the building's WhatsApp group
#   * the Python council-data watcher — stdlib only, runs at :00/:30
#
# Code and pinned dependencies are baked into the image at
# /opt/micronews (immutable). Persistent state — the WhatsApp session
# (sender/auth), outbox/sent/failed, send-state, logs — lives in /data,
# which the Supervisor bind-mounts read-write from the host's
# /data/apps/data/<slug>. The entrypoint copies the image code into
# /data/micronews on every start, so code updates ship with the image
# while state survives them.
#
# Supply chain: exact pins + committed lockfile, `npm ci`, no dev deps,
# no lifecycle scripts in the tree (audited; see SPEC.md).
FROM node:20-bookworm-slim

# The RA is in Wandsworth; deterministic regardless of host settings.
ENV TZ=Europe/London

# python3: the watcher (stdlib only — no pip, no venv).
# tzdata:  honour TZ.
# ca-certificates: Python's TLS trusts the OS store, which
# --no-install-recommends strips (Node bundles its own CAs, so only
# the watcher needed this — found by smoke test).
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 tzdata ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Runtime user: the image already ships `node` (uid 1000, gid 1000) —
# the documented unprivileged user for this base. The entrypoint drops
# from root via runuser after fixing ownership of the bind-mounted /data.

WORKDIR /opt/micronews

# Pinned dependencies first, for layer caching.
COPY sender/package.json sender/package-lock.json ./sender/
RUN cd sender && npm ci --omit=dev --no-audit --no-fund \
 && npm cache clean --force

# The code itself.
COPY sender/index.js ./sender/
COPY watch.py ./watch.py
COPY service/ ./service/
COPY config.json ./config.json

COPY dwrca_micronews/entrypoint.sh dwrca_micronews/loop-sender.sh dwrca_micronews/loop-watch.sh ./
RUN chmod +x entrypoint.sh loop-sender.sh loop-watch.sh

# Pairing/status page (also the health surface while the session is up).
EXPOSE 18765

ENTRYPOINT ["/opt/micronews/entrypoint.sh"]
