# Last updated: 2026-12-20 14:52 UTC · Claude (Sonnet 5.5, advisory 2) · NEW (D43): the key scrubber, moved out of smoke.py so the lanes and the connect check use the same one
"""Nothing key-like is ever printed or written to a log: a vendor's error message may echo (part of) a key."""
from __future__ import annotations

import re

_KEYLIKE = re.compile(r"\b(?:sk|pk)-[-_A-Za-z0-9*.]{6,}|AIza[-_A-Za-z0-9*.]{6,}|Bearer\s+[-_A-Za-z0-9*.=]{6,}|\b(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{28,}\b")


def redact(text: str) -> str:
    return _KEYLIKE.sub("[hidden]", text or "")
