"""Message composition.

House style (see SPEC.md section 6): one fact per message, short lines,
plain words, emoji as visual anchors, dates and times in bold (WhatsApp
markdown *…* is bold). Every message is signed with the bot signature,
followed by the source line — the council page the fact came from
(the only link we ever send; it is attribution, not a call to action).
"""

from datetime import date


def _source_line(source: str) -> str:
    """Attribution after the signature: where the fact came from."""
    return f"\nsource: {source}" if source else ""


def skip_message(d: date, location: str, signature: str, source: str = "") -> str:
    # Announced as soon as the day appears on the council page.
    return (
        "\U0001F4E2 MEGA SKIP DAY\n"
        f"\U0001F4C5 *{d.strftime('%A %d %B')}*\n"
        f"\U0001F4CD {location}\n"
        "\u23F0 *9am until 12pm* (or until the skip is full)\n"
        "Arrive early \u2014 they fill up quickly.\n"
        "\u2705 Free: up to 6 large items\n"
        "Proof of address may be asked.\n"
        f"{signature}"
        + _source_line(source)
    )


def skip_reminder_message(d: date, location: str, signature: str, source: str = "") -> str:
    # The day-before repeat of the skip announcement.
    return (
        "\U0001F4E2 MEGA SKIP DAY \u2014 TOMORROW\n"
        f"\U0001F4C5 *{d.strftime('%A %d %B')}*\n"
        f"\U0001F4CD {location}\n"
        "\u23F0 *9am until 12pm* (or until the skip is full)\n"
        "Arrive early \u2014 they fill up quickly.\n"
        "\u2705 Free: up to 6 large items\n"
        "Proof of address may be asked.\n"
        f"{signature}"
        + _source_line(source)
    )


def completed_message(block: str, waste: str, completed: str, signature: str, source: str = "") -> str:
    return (
        f"\u2705 {waste.title()} collected \u2014 {block}\n"
        f"Today at *{completed.strip()}*.\n"
        "If your bin was NOT emptied, tell the RA \u2014 we can report it.\n"
        f"{signature}"
        + _source_line(source)
    )


def reminder_message(block: str, waste: str, d: date, signature: str, source: str = "") -> str:
    return (
        f"\U0001F5D3\ufe0f Reminder \u2014 {block}\n"
        f"Tomorrow (*{d.strftime('%A %d %B')}*) is {waste} collection.\n"
        f"Please put your {waste} bin out.\n"
        f"{signature}"
        + _source_line(source)
    )


def reminder_combined_message(
    block: str, wastes: list[str], d: date, signature: str, source: str = ""
) -> str:
    # One message when two streams (rubbish + recycling) fall on the same
    # day, instead of two near-identical ones.
    what = " and ".join(wastes)  # "rubbish and recycling"
    return (
        f"\U0001F5D3\ufe0f Reminder \u2014 {block}\n"
        f"Tomorrow (*{d.strftime('%A %d %B')}*) is {what} collection.\n"
        f"Please put your {what} bins out.\n"
        f"{signature}"
        + _source_line(source)
    )
