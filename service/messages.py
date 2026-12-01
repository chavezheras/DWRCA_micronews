"""Message composition.

House style (see SPEC.md section 6): one fact per message, short lines,
plain words, emoji as visual anchors, dates written out in full, no
links, always signed by the RA with a route for problems.
"""

from __future__ import annotations

from datetime import date


def skip_message(d: date, location: str, signature: str) -> str:
    return (
        "\U0001F4E2 MEGA SKIP DAY\n"
        f"\U0001F4C5 {d.strftime('%A %d %B')}\n"
        f"\U0001F4CD {location}\n"
        "\u23F0 9am until 12pm (or until the skip is full)\n"
        "\u2705 Free: up to 6 large items\n"
        "Bring proof of address.\n"
        f"{signature}"
    )


def completed_message(block: str, waste: str, completed: str, signature: str) -> str:
    return (
        f"\u2705 {waste.title()} collected — {block}\n"
        f"Today at {completed.strip()}.\n"
        "If your bin was NOT emptied, tell the RA — we can report it.\n"
        f"{signature}"
    )


def reminder_message(block: str, waste: str, d: date, signature: str) -> str:
    return (
        f"\U0001F5D3\ufe0f Reminder — {block}\n"
        f"Tomorrow ({d.strftime('%A %d %B')}) is {waste} collection.\n"
        f"Please put your {waste} bin out.\n"
        f"{signature}"
    )
