"""Entry point: sources -> rules -> channel, with state + audit.

Usage:
    python3 watch.py                 # run all enabled sources, deliver, save state
    python3 watch.py --no-save       # preview only: show, never deliver
    python3 watch.py --verbose       # also dump every parsed Fact
    python3 watch.py --source=property   # run one source only
    python3 watch.py --source=megaskip
    python3 watch.py --channel=whatsapp  # override the channel from config.json
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from service import sources  # noqa: E402
from service.channels import make_channel, resolve_label  # noqa: E402
from service.rules import events_from_facts  # noqa: E402

STATE_PATH = BASE / "state.json"
LOGS = BASE / "logs"


def load_state() -> dict:
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text())
    return {"sent": {}}


def save_state(state: dict) -> None:
    STATE_PATH.write_text(json.dumps(state, indent=2) + "\n")


def main(argv: list[str]) -> int:
    no_save = "--no-save" in argv
    verbose = "--verbose" in argv
    only = next((a.split("=", 1)[1] for a in argv if a.startswith("--source=")), None)
    channel_override = next(
        (a.split("=", 1)[1] for a in argv if a.startswith("--channel=")), None
    )

    config = json.loads((BASE / "config.json").read_text())
    state = load_state()

    names = [only] if only else config.get("sources", list(sources.SOURCES))
    for name in names:
        if name not in sources.SOURCES:
            print(f"unknown source {name!r}; available: {sorted(sources.SOURCES)}",
                  file=sys.stderr)
            return 2

    facts = []
    for name in names:
        facts += sources.SOURCES[name](config)

    if verbose:
        for fact in facts:
            print(f"[fact] {fact.subject} -> {json.dumps(fact.payload, default=str)}")

    events = [
        e for e in events_from_facts(facts, config, date.today())
        if e.key not in state["sent"]
    ]

    delivered: set[str] = set()
    if no_save:
        # Side-effect-free preview: show, never deliver.
        for e in events:
            print(f"--> would send to: {resolve_label(e.target, config)}\n\n{e.body}\n\n"
                  + "-" * 60)
    elif events:
        channel = make_channel(channel_override or config.get("channel", "dry_run"))
        delivered = channel.deliver(events, config) or set()

    if delivered and not no_save:
        state["sent"].update(
            {k: datetime.now().isoformat(timespec="minutes") for k in delivered}
        )
        save_state(state)

    when = datetime.now().isoformat(timespec="minutes")
    if events:
        if no_save:
            where = "preview"
        else:
            name = channel_override or config.get("channel", "dry_run")
            where = f"via {name} ({len(delivered)}/{len(events)} delivered)"
        print(f"{when} | {len(facts)} facts | {len(events)} event(s) {where}")
    else:
        print(f"{when} | {len(facts)} facts | no changes, nothing to send")

    LOGS.mkdir(exist_ok=True)
    with (LOGS / "runs.log").open("a", encoding="utf-8") as f:
        f.write(f"{when} | run | sources={','.join(names)} | "
                f"{len(facts)} facts | {len(events)} event(s)\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except sources.SiteChanged as e:
        print(f"CANARY FAILED: {e}", file=sys.stderr)
        print("Nothing was sent and no state was saved.", file=sys.stderr)
        print("An operator should inspect the source page.", file=sys.stderr)
        sys.exit(1)
