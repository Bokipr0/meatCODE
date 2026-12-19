# Last updated: 2026-11-17 21:02 UTC · Codex · activated background watcher after service preflight.
"""Prepare a macOS LaunchAgent for the local GROBID -> LightRAG inbox worker.

The generated plist contains no credentials. Activation is deliberately gated
on a working remote extraction credential and a clean ingestion ledger.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import plistlib
import shutil
import sqlite3
import subprocess
import sys
import urllib.request

import batch_worker

LABEL = "com.meatcode.grobid-batch"
PLIST_NAME = LABEL + ".plist"
OUTPUT = batch_worker.DEFAULT_OUTPUT
PREPARED = OUTPUT / PLIST_NAME
INSTALLED = Path.home() / "Library/LaunchAgents" / PLIST_NAME


def agent_definition() -> dict:
    return {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, str(batch_worker.HERE / "batch_worker.py"), "--watch"],
        "WorkingDirectory": str(batch_worker.ROOT),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ProcessType": "Background",
        "EnvironmentVariables": {"PYTHONUNBUFFERED": "1"},
        "StandardOutPath": str(OUTPUT / "worker.stdout.log"),
        "StandardErrorPath": str(OUTPUT / "worker.stderr.log"),
    }


def prepare() -> Path:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with PREPARED.open("wb") as stream:
        plistlib.dump(agent_definition(), stream)
    return PREPARED


def activation_preflight() -> None:
    if not PREPARED.is_file():
        raise RuntimeError("Prepare the background worker first")
    with PREPARED.open("rb") as stream:
        prepared = plistlib.load(stream)
    if prepared != agent_definition():
        raise RuntimeError("Prepared launcher does not match this Python installation")
    ledger = OUTPUT / "papers.sqlite"
    if ledger.is_file():
        with sqlite3.connect(ledger) as connection:
            blocked = connection.execute(
                "SELECT count(*) FROM papers WHERE status IN ('failed','submission_unknown')"
            ).fetchone()[0]
        if blocked:
            raise RuntimeError(f"{blocked} ingestion jobs need recovery before background activation")
    batch_worker.check_remote_extraction_key(Path.home() / "LightRAG/.env")
    for url in ("http://127.0.0.1:8070/api/isalive", "http://127.0.0.1:9621/health"):
        with urllib.request.urlopen(url, timeout=8) as response:
            if response.status != 200:
                raise RuntimeError("A local ingestion service is unhealthy")


def activate() -> None:
    activation_preflight()
    INSTALLED.parent.mkdir(parents=True, exist_ok=True)
    if INSTALLED.exists():
        if INSTALLED.read_bytes() != PREPARED.read_bytes():
            raise RuntimeError("An existing LaunchAgent differs; inspect it before replacing")
    else:
        shutil.copy2(PREPARED, INSTALLED)
    result = subprocess.run(
        ["launchctl", "bootstrap", f"gui/{os.getuid()}", str(INSTALLED)],
        check=False, capture_output=True, text=True,
    )
    if result.returncode and "already" not in result.stderr.lower():
        raise RuntimeError("LaunchAgent activation failed: " + result.stderr.strip())
    print("Background PDF ingestion is active")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "activate"))
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            print("Prepared:", prepare())
        else:
            activate()
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
