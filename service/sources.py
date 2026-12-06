"""Source adapters: fetch a data source, normalise it into Facts.

A Fact is the *current state* of one monitored subject, e.g.

    Fact(subject="property:Arthur Court:recycling",
         payload={"next": date(2026, 12, 1), "prev": date(2026, 11, 24),
                  "completed": "3.36pm"})

To add a new source (planning applications, water stoppages, street
cleaning, ...):
    1. write `def fetch_<name>(config) -> list[Fact]`
    2. register it in the SOURCES dict at the bottom

Everything downstream (rules, targeting, state, channels) is
source-agnostic.
"""

from __future__ import annotations

import re
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta

MY_PROPERTY_URL = (
    "https://www.wandsworth.gov.uk/my-property/?UPRN={uprn}&propertyidentified=Select"
)
MEGASKIP_URL = "https://www.wandsworth.gov.uk/mega-skip-days"

HEADERS = {
    # Identify ourselves honestly; keep request volume low (~1 req per
    # monitored subject per poll, ~30-min polling => well under 200/day).
    "User-Agent": "Mozilla/5.0 (Doddington RA community info service; pilot)",
}


class SiteChanged(Exception):
    """Expected page structure is missing — canary failed, operator should look."""


@dataclass(frozen=True)
class Fact:
    subject: str  # e.g. "property:Arthur Court:recycling", "megaskip"
    payload: dict


def _fetch(url: str) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace")


# ---------------------------------------------------------------------------
# Source: My Property page (per building UPRN) — rubbish & recycling
# ---------------------------------------------------------------------------

def _parse_property_page(html: str) -> dict:
    """Return {waste_type: {next: date|None, prev: date|None, completed: str|None}}."""
    heads = [
        (m.start(), m.group(1).strip().lower())
        for m in re.finditer(r'collection-heading">([^<]+)</h4>', html)
    ]
    if not heads:
        raise SiteChanged(
            "my-property: no collection headings found (site layout changed?)"
        )

    out = {}
    for i, (pos, name) in enumerate(heads):
        end = heads[i + 1][0] if i + 1 < len(heads) else pos + 4000
        seg = html[pos:end]

        def grab(pattern, seg=seg):
            m = re.search(pattern, seg)
            return m.group(1) if m else None

        nxt = grab(r"Next:</strong>\s*([A-Za-z]+ \d{1,2} [A-Za-z]+ \d{4})")
        prv = grab(r"Previous:</strong>\s*([A-Za-z]+ \d{1,2} [A-Za-z]+ \d{4})")
        done = grab(r"Completed\s+([0-9]{1,2}\.[0-9]{2}\s?[ap]m)")
        out[name] = {
            "next": datetime.strptime(nxt, "%A %d %B %Y").date() if nxt else None,
            "prev": datetime.strptime(prv, "%A %d %B %Y").date() if prv else None,
            "completed": done,
        }
    return out


def fetch_property(config: dict) -> list[Fact]:
    """One my-property page per configured block; one Fact per waste stream."""
    facts = []
    for block in config["blocks"]:
        page = _fetch(MY_PROPERTY_URL.format(uprn=block["uprn"]))
        for waste, info in _parse_property_page(page).items():
            facts.append(
                Fact(
                    subject=f"property:{block['name']}:{waste}",
                    payload={
                        "block": block["name"],
                        **info,
                    },
                )
            )
    return facts


# ---------------------------------------------------------------------------
# Source: Mega Skip Days page (borough-wide)
# ---------------------------------------------------------------------------

def _parse_megaskip_page(html: str) -> list[dict]:
    """Return [{date: date, locations: [str, ...]}] for currently listed skip days."""
    start = html.find("<h2>Dates and locations")
    end = html.find("<h2>Who can use the skips", start)
    if start < 0 or end < 0:
        raise SiteChanged(
            "mega skip: 'Dates and locations' section not found (site layout changed?)"
        )
    seg = html[start:end]

    today = date.today()
    out = []
    for hm in re.finditer(r"<h3>\s*([^<]+?)\s*</h3>", seg):
        raw = hm.group(1).strip()
        d = None
        for year in (today.year, today.year + 1):
            try:
                candidate = datetime.strptime(f"{raw} {year}", "%d %B %Y").date()
            except ValueError:
                continue
            # council only lists upcoming dates; if the current-year reading
            # lands in the past, the date must belong to next year
            if candidate >= today - timedelta(days=10):
                d = candidate
                break
        if d is None:
            continue
        # Only this day's segment (up to the next heading), so a broken
        # day can never swallow the next day's list.
        nxt = re.search(r"<h3", seg[hm.end():])
        day_seg = seg[hm.end(): hm.end() + nxt.start()] if nxt else seg[hm.end():]
        # The council has changed this markup before (ul -> ol, Dec 2026);
        # accept any list, but fail loudly if a date heading lost its
        # list — a silently dropped skip day is the one outcome this
        # pilot must never have.
        lst = re.search(r"<(ul|ol)\b[^>]*>(.*?)</\1>", day_seg, re.S)
        if not lst:
            raise SiteChanged(
                f"mega skip: '{raw}' heading has no location list "
                "(site layout changed?)"
            )
        locations = []
        for li in re.findall(r"<li>(.*?)</li>", lst.group(2), re.S):
            text = re.sub(r"<[^>]+>", " ", li)
            text = re.sub(r"&nbsp;|\s+", " ", text).strip()
            text = re.sub(r"^\d+\.\s*", "", text)  # list ordinal, not part of the location
            if text:
                locations.append(text)
        if locations:
            out.append({"date": d, "locations": locations})
    return out


def fetch_megaskip(config: dict) -> list[Fact]:
    days = _parse_megaskip_page(_fetch(MEGASKIP_URL))
    return [Fact(subject="megaskip", payload={"days": days})]


# ---------------------------------------------------------------------------
# Registry: one entry per source
# ---------------------------------------------------------------------------

SOURCES = {
    "property": fetch_property,
    "megaskip": fetch_megaskip,
}
