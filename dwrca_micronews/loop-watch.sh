#!/bin/sh
# Council-data watcher: run watch.py at every :00 and :30 inside the
# 07:30-18:30 window.
#
# The window matches how the council pages change (daytime publishing);
# off-hours runs would only re-scrape wandsworth.gov.uk for nothing.
# Each run is self-contained (sources -> rules -> outbox -> audit log),
# so a failed run simply costs itself; the next tick retries.
cd /data/micronews
mkdir -p /data/micronews/logs
LOG=/data/micronews/logs/watch.log

while true; do
  # Sleep to the next :00/:30 boundary (30s-aligned wall-clock).
  sleep $(( 30 - $(date +%s) % 30 ))
  hm=$(date +%H%M)
  if [ "$hm" -ge 730 ] && [ "$hm" -le 1830 ]; then
    echo "$(date -Is) | watch | run starting" >> "$LOG"
    python3 watch.py >> "$LOG" 2>&1
    echo "$(date -Is) | watch | run exited (code $?)" >> "$LOG"
  fi
done
