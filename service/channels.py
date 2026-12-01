"""Channels: deliver Events to their audiences.

A channel resolves an Event.target tag to a concrete destination and
sends. The pilot ships DryRunChannel (print + audit log) and
WhatsAppChannel (queues for the Node sender in sender/).

Add a channel = add a class + register in CHANNELS.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
LOGS = BASE / "logs"
OUTBOX = BASE / "outbox"


class Channel:
    name = "channel"

    def deliver(self, events: list, config: dict) -> set[str]:
        """Deliver events; return the set of Event.keys actually delivered
        (only those get marked sent — undelivered ones retry next run)."""
        raise NotImplementedError


class DryRunChannel(Channel):
    """Print messages to stdout and append them to the audit log.

    Safe default: nothing actually reaches residents until a real
    channel is configured in config.json.
    """

    name = "dry_run"

    def deliver(self, events: list, config: dict) -> set[str]:
        if not events:
            return set()
        LOGS.mkdir(exist_ok=True)
        log = LOGS / "runs.log"
        for e in events:
            print(f"--> to: {resolve_label(e.target, config)}\n\n{e.body}\n\n"
                  + "-" * 60)
            with log.open("a", encoding="utf-8") as f:
                f.write(
                    f"{datetime.now().isoformat(timespec='minutes')} | dry_run"
                    f" | {e.key} | {e.target} | {e.note}\n"
                    f"    {e.body.splitlines()[0]}\n"
                )
        return {e.key for e in events}


def resolve_label(target: str, config: dict) -> str:
    """Human-readable audience name for an Event.target tag."""
    if target.startswith("building:"):
        name = target.split(":", 1)[1]
        for block in config["blocks"]:
            if block["name"] == name:
                return block.get("group_label", name)
        return name
    return config.get("community_label", target)


class WhatsAppChannel(Channel):
    """Queue events for the Node WhatsApp sender (sender/index.js).

    Python never talks to WhatsApp directly: it writes one JSON file per
    (event, group) into outbox/. The sender daemon — which holds the
    bot number's linked-device session on the Raspberry Pi — picks
    the files up and sends them, and records the final "sent" lines in
    the same audit log. A plain directory is the queue: no locks, and
    the two halves can never wedge each other.

    Safe by default: if a target has no group configured in
    config.json['groups'], the event is skipped with a loud warning —
    never guessed.
    """

    name = "whatsapp"

    def deliver(self, events: list, config: dict) -> set[str]:
        if not events:
            return set()
        OUTBOX.mkdir(exist_ok=True)
        LOGS.mkdir(exist_ok=True)
        groups = config.get("groups", {})
        stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
        queued = skipped = 0
        delivered: set[str] = set()
        for e in events:
            ids = groups.get(e.target)
            if isinstance(ids, str):
                ids = [ids] if ids else []
            ids = [g for g in (ids or []) if g]
            if not ids:
                print(f"WARNING: no group configured for target {e.target!r}; "
                      f"event {e.key!r} NOT queued (will retry next run)",
                      file=sys.stderr)
                skipped += 1
                continue
            for i, group_id in enumerate(ids):
                payload = {
                    "id": f"{stamp}-{i:02d}-{re.sub(r'[^A-Za-z0-9]+', '-', e.key).strip('-')}",
                    "event_key": e.key,
                    "target": e.target,
                    "group_id": group_id,
                    "text": e.body,
                    "created": datetime.now().isoformat(timespec="minutes"),
                }
                (OUTBOX / f"{stamp}-{i:02d}.json").write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
                )
                with (LOGS / "runs.log").open("a", encoding="utf-8") as f:
                    f.write(
                        f"{payload['created']} | whatsapp | queued"
                        f" | {e.key} | {e.target} | {e.note}\n"
                    )
            delivered.add(e.key)
            queued += 1
        extra = f" ({skipped} skipped: no group configured, will retry)" if skipped else ""
        print(f"queued {queued} message(s) for the WhatsApp sender{extra}")
        return delivered


CHANNELS = {
    "dry_run": DryRunChannel,
    "whatsapp": WhatsAppChannel,
}


def make_channel(name: str) -> Channel:
    try:
        return CHANNELS[name]()
    except KeyError:
        raise SystemExit(f"unknown channel {name!r}; available: {sorted(CHANNELS)}")
