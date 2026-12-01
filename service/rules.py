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

from . import messages


@dataclass(frozen=True)
class Event:
    key: str      # stable, unique per occurrence
    target: str   # audience tag
    body: str     # message text
    note: str = ""  # human-readable reason, for the audit log


def _property_events(subject: str, payload: dict, config: dict, today: date) -> list[Event]:
    block, waste = subject.split(":", 2)[1], subject.rsplit(":", 1)[1]
    signature = config.get("signature", "")
    events = []

    # Council stamped a completion time for TODAY's collection ->
    # accountability message (proof a crew did its round, with the time).
    if (
        config.get("send_completed", True)
        and payload["prev"] == today
        and payload["completed"]
    ):
        events.append(Event(
            key=f"completed:{block}:{waste}:{today.isoformat()}",
            target=f"building:{block}",
            body=messages.completed_message(block, waste, payload["completed"], signature),
            note=f"{waste} completed stamp appeared for {today}",
        ))

    # Tomorrow is a collection day for this building -> heads-up.
    if (
        config.get("send_reminders", True)
        and payload["next"] == today + timedelta(days=1)
    ):
        events.append(Event(
            key=f"remind:{block}:{waste}:{payload['next'].isoformat()}",
            target=f"building:{block}",
            body=messages.reminder_message(block, waste, payload["next"], signature),
            note=f"reminder for {waste} collection on {payload['next']}",
        ))

    return events


def _megaskip_events(payload: dict, config: dict) -> list[Event]:
    signature = config.get("signature", "")
    keywords = [k.lower() for k in config.get("skip_keywords", [])]
    events = []
    for day in payload["days"]:
        for location in day["locations"]:
            if any(k in location.lower() for k in keywords):
                events.append(Event(
                    key=f"skip:{day['date'].isoformat()}:{location}",
                    target="community:doddington",
                    body=messages.skip_message(day["date"], location, signature),
                    note=f"new skip day {day['date']} at {location}",
                ))
    return events


def events_from_facts(facts: list, config: dict, today: date) -> list[Event]:
    events = []
    for fact in facts:
        if fact.subject.startswith("property:"):
            events += _property_events(fact.subject, fact.payload, config, today)
        elif fact.subject == "megaskip":
            events += _megaskip_events(fact.payload, config)
    return events
