#!/usr/bin/env python3
"""Doddington microinfo service — entry point.

Pulls council info (rubbish collections per building, mega skip days),
detects changes, and pushes plain-language messages to the right
audiences. See SPEC.md for the design.

    python3 watch.py               # run and deliver (channel from config.json)
    python3 watch.py --no-save     # preview only: show, never deliver
    python3 watch.py --verbose     # dump every parsed fact
"""

import sys

from service.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
