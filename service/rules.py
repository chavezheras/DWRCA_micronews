"""Rules: turn current Facts into Events (things worth announcing once).

An Event has a stable, time-bound key, so "send once" reduces to
"have I already sent this key?" — state holds the set of sent keys.

Audience tags (targeting):
    "building:<name>"      -> that building's WhatsApp group
    "community:doddington" -> all Doddington/Rollo groups

Add a rule = add a function and call it from events_from_facts().
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from . import messages, sources


@dataclass(frozen=True)
class Event:
    key: str      # stable, unique per occurrence
    target: str   # audience tag
    body: str     # message text
    note: str = ""  # human-readable reason, for the audit log


def _property_events_for_block(
    block: str, streams: dict, config: dict, today: date
) -> list[Event]:
    """All events for one building. streams = {waste: payload}.

    Looking at the whole block (not one waste at a time) is what lets
    the reminder combine rubbish + recycling when they share a day.
    """
    signature = config.get("signature", "")
    uprn = next(
        (b["uprn"] for b in config.get("blocks", []) if b["name"] == block), None
    )
    source_url = (
        sources.MY_PROPERTY_URL.format(uprn=uprn) if uprn else ""
    )
    events = []

    # Council stamped a completion time for TODAY's collection ->
    # accountability message (proof a crew did its round, with the time).
    # One per waste stream, independent.
    if config.get("send_completed", True):
        for waste, payload in streams.items():
            if payload["prev"] == today and payload["completed"]:
                events.append(Event(
                    key=f"completed:{block}:{waste}:{today.isoformat()}",
                    target=f"building:{block}",
                    body=messages.completed_message(
                        block, waste, payload["completed"], signature, source_url
                    ),
                    note=f"{waste} completed stamp appeared for {today}",
                ))

    # Tomorrow is a collection day -> heads-up. Reminders are grouped
    # across streams: when rubbish and recycling fall on the same day,
    # they get ONE combined message; any other stream (e.g. food waste)
    # gets its own.
    if config.get("send_reminders", True):
        tomorrow = today + timedelta(days=1)
        due = {w: p for w, p in streams.items() if p["next"] == tomorrow}
        if "rubbish" in due and "recycling" in due:
            events.append(Event(
                key=f"remind:{block}:rubbish+recycling:{tomorrow.isoformat()}",
                target=f"building:{block}",
                body=messages.reminder_combined_message(
                    block, ["rubbish", "recycling"], tomorrow, signature, source_url
                ),
                note=f"combined reminder for rubbish & recycling on {tomorrow}",
            ))
            for w in ("rubbish", "recycling"):
                due.pop(w)
        for waste, payload in due.items():
            events.append(Event(
                key=f"remind:{block}:{waste}:{payload['next'].isoformat()}",
                target=f"building:{block}",
                body=messages.reminder_message(
                    block, waste, payload["next"], signature, source_url
                ),
                note=f"reminder for {waste} collection on {payload['next']}",
            ))

    return events


def _megaskip_events(payload: dict, config: dict, today: date) -> list[Event]:
    signature = config.get("signature", "")
    keywords = [k.lower() for k in config.get("skip_keywords", [])]
    tomorrow = today + timedelta(days=1)
    events = []
    for day in payload["days"]:
        for location in day["locations"]:
            if not any(k in location.lower() for k in keywords):
                continue
            d = day["date"]
            # 1. Announce as soon as the day appears on the council page
            #    (they publish ~2 weeks ahead).
            events.append(Event(
                key=f"skip:{d.isoformat()}:{location}",
                target="community:doddington",
                body=messages.skip_message(d, location, signature, sources.MEGASKIP_URL),
                note=f"new skip day {d} at {location}",
            ))
            # 2. Repeat the day before, while it is still actionable.
            if d == tomorrow:
                events.append(Event(
                    key=f"skip:remind:{d.isoformat()}:{location}",
                    target="community:doddington",
                    body=messages.skip_reminder_message(
                        d, location, signature, sources.MEGASKIP_URL
                    ),
                    note=f"day-before reminder for skip day {d} at {location}",
                ))
    return events


def events_from_facts(facts: list, config: dict, today: date) -> list[Event]:
    events = []
    blocks: dict = {}  # block name -> {waste: payload}
    for fact in facts:
        if fact.subject.startswith("property:"):
            _, block, waste = fact.subject.split(":", 2)
            blocks.setdefault(block, {})[waste] = fact.payload
        elif fact.subject == "megaskip":
            events += _megaskip_events(fact.payload, config, today)
    for block, streams in blocks.items():
        events += _property_events_for_block(block, streams, config, today)
    return events
