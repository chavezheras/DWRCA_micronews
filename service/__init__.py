"""Doddington microinfo service — pilot (rubbish collections + mega skips).

Architecture (see SPEC.md):
    sources -> rules -> channels
    (Facts)  (Events)  (delivered to audience tags, once per event)
"""

__version__ = "0.1.0"
