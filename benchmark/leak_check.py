# Last updated: 2026-12-19 UTC · Claude (Sonnet 5.5, advisory) · new: post-run source-leak check (first cut of WP1's check)
"""Flag retrieved sources that point at our own material.

Why a check and not a vendor blocklist (D23): Google's search has no domain filter, and a blocklist
would send project names to the vendors. So nothing is blocked; every returned URL is compared with a
deny list afterwards, and a hit is recorded on the answer (leak_flags) for review.
Substring match on the lower-cased URL, the method the search-time-contamination paper used.
Extend the list privately with --deny-file (one pattern per line); never commit question or answer text.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .answer_record import AnswerRecord

DEFAULT_DENY = (
    "github.com/bokipr0",   # the public repository
    "meatcode",             # our own site and documents
)


def load_deny(path: str | None) -> tuple[str, ...]:
    patterns = list(DEFAULT_DENY)
    if path:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip().lower()
            if line and not line.startswith("#"):
                patterns.append(line)
    return tuple(dict.fromkeys(patterns))


def flags_for(urls: Iterable[str], deny: Iterable[str]) -> list[str]:
    hits: list[str] = []
    for url in urls:
        low = (url or "").lower()
        for pat in deny:
            if pat in low:
                hits.append(f"{pat} :: {url}")
                break
    return list(dict.fromkeys(hits))


def check_record(record: AnswerRecord, deny: Iterable[str]) -> list[str]:
    urls = [s.url for s in record.sources] + [c.url for c in record.citations]
    return flags_for(urls, tuple(deny))
