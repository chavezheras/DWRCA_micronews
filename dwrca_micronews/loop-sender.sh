#!/bin/sh
# The Baileys sender, restarted on any exit.
#
# Baileys v7 reconnects on its own for connection drops (autoConnect
# default); this loop only covers process-level exits (OOM, unhandled
# exceptions). A loggedOut exit (code 2) restarts too, so the pairing
# page at :18765 shows a fresh QR instead of a dead daemon.
cd /data/micronews/sender
export QR_HTTP_PORT=18765
mkdir -p /data/micronews/logs
LOG=/data/micronews/logs/sender.log

while true; do
  node index.js >> "$LOG" 2>&1
  code=$?
  echo "$(date -Is) | whatsapp | sender exited (code $code); restarting in 5s" >> "$LOG"
  sleep 5
done
