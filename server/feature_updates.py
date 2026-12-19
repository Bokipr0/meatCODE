# Last updated: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · NEW — "last updated" for the Release Center.
"""When was each registered feature's code last changed, and has that change reached production?

For the local Release Center only (GET /api/flags/updates, same local-admin gate as the switches). Everything is READ
from Git: `git fetch` of origin/dev and origin/main at most every FETCH_EVERY seconds, then `git log`. Nothing is
committed, checked out or written to the registry, so the page is always as fresh as GitHub without anyone updating it.

How a feature's latest commit is found (features.json -> flags.<key>.where.file lists its files):
  * files that belong to few features: the newest commit that touched any of them;
  * files shared by many features (app/meatcode_mockup.html, server/meatcode_server.py …): only commits whose changed
    lines mention the feature's key (`denver`, `ecosystem_directory` / `ecosystem-directory`), because "the page changed"
    says nothing about one feature;
  * the newer of the two wins. A feature with only shared files and no commit naming it falls back to the file's
    newest commit and is marked `shared`, so the page can say so instead of pretending.
Also listed: *.patch files in the repo root whose commits are not on dev yet (waiting to be pushed).
"""
from __future__ import annotations

import email.header
import os
import re
import subprocess
import threading
import time

FETCH_EVERY = 300          # seconds between `git fetch` calls
SHARED_FROM = 4            # a file named by this many features is "shared"
FILE_RE = re.compile(r"[\w./-]+\.(?:html|py|js|css|json|sql|md|yaml|yml|command)\b")
_LOCK = threading.Lock()
_STATE = {"fetched": 0.0, "fetch_error": "", "key": None, "data": None}


def _git(repo, *args, timeout=40):
    out = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True, timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError((out.stderr or out.stdout).strip()[:200] or "git failed")
    return out.stdout


def files_of(entry):
    where = entry.get("where") if isinstance(entry, dict) else None
    text = str((where or {}).get("file") or "")
    seen = []
    for path in FILE_RE.findall(text):
        if path not in seen and not path.startswith("/") and ".." not in path:
            seen.append(path)
    return seen


def _commit(repo, ref, paths, grep=None):
    """Newest commit on `ref` touching `paths` (and, with `grep`, changing a line that matches it), or None."""
    if not paths:
        return None
    args = ["log", "-1", "--format=%H%x1f%cI%x1f%an%x1f%s"]
    if grep:
        args += ["-i", "-G", grep]
    try:
        line = _git(repo, *args, ref, "--", *paths).strip()
    except Exception:
        return None
    if not line:
        return None
    sha, when, author, subject = (line.split("\x1f") + ["", "", "", ""])[:4]
    return {"sha": sha, "short": sha[:7], "date": when, "author": author, "subject": subject[:160]}


def _newer(a, b):
    if not a or not b:
        return a or b
    return a if a["date"] >= b["date"] else b


def latest_for(repo, ref, key, files, shared):
    own = [f for f in files if f not in shared]
    common = [f for f in files if f in shared]
    pattern = re.escape(key).replace("_", "[_-]").replace("\\[_-]", "[_-]")
    found = _newer(_commit(repo, ref, own), _commit(repo, ref, common, grep=pattern))
    if found:
        return dict(found, shared=False)
    fallback = _commit(repo, ref, common)
    return dict(fallback, shared=True) if fallback else None


def _fetch(repo):
    """Refresh origin/dev and origin/main, at most every FETCH_EVERY seconds. Failure is recorded, never raised."""
    if time.time() - _STATE["fetched"] < FETCH_EVERY:
        return
    _STATE["fetched"] = time.time()
    if os.path.exists(os.path.join(repo, ".git", "index.lock")):
        _STATE["fetch_error"] = "another Git operation is running; using the last known GitHub state"
        return
    try:
        _git(repo, "fetch", "--quiet", "origin", "+refs/heads/dev:refs/remotes/origin/dev",
             "+refs/heads/main:refs/remotes/origin/main", timeout=30)
        _STATE["fetch_error"] = ""
        _STATE["checked_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    except Exception as error:
        _STATE["fetch_error"] = "could not reach GitHub (%s); showing the last known state" % str(error)[:120]


def _titles(text):
    out = []
    for match in re.finditer(r"^Subject: (.*(?:\n[ \t].*)*)", text, re.M):
        raw = re.sub(r"\n[ \t]+", " ", match.group(1))
        try:
            raw = str(email.header.make_header(email.header.decode_header(raw)))
        except Exception:
            pass
        out.append(re.sub(r"^\[PATCH[^\]]*\]\s*", "", raw).strip())
    return out


def pending_patches(repo, dev_ref="origin/dev"):
    """[{file, title, commits}] for *.patch files in the repo root with at least one commit title not on dev."""
    try:
        on_dev = set(_git(repo, "log", dev_ref, "-800", "--format=%s").splitlines())
        names = sorted(f for f in os.listdir(repo) if f.endswith(".patch"))
    except Exception:
        return []
    waiting = []
    for name in names:
        try:
            with open(os.path.join(repo, name), encoding="utf-8", errors="replace") as handle:
                titles = _titles(handle.read())
        except OSError:
            continue
        missing = [t for t in titles if t not in on_dev]
        if titles and missing:
            waiting.append({"file": name, "title": missing[0][:160], "commits": len(missing)})
    return waiting


def snapshot(repo, flags, fetch=True):
    """The whole answer for GET /api/flags/updates. Recomputed only when dev, main, the registry's file lists or the
    patch files change; otherwise served from memory."""
    with _LOCK:
        if fetch:
            _fetch(repo)
        try:
            heads = {name: _git(repo, "rev-parse", "origin/" + name).strip() for name in ("dev", "main")}
        except Exception as error:
            return {"ok": False, "error": "This folder has no origin/dev and origin/main yet (%s)." % str(error)[:120]}
        file_map = {key: files_of(entry) for key, entry in (flags or {}).items()}
        try:
            patches_key = sorted((f, os.path.getmtime(os.path.join(repo, f))) for f in os.listdir(repo) if f.endswith(".patch"))
        except OSError:
            patches_key = []
        cache_key = (heads["dev"], heads["main"], repr(sorted(file_map.items())), repr(patches_key))
        if _STATE["key"] != cache_key:
            counts = {}
            for files in file_map.values():
                for path in files:
                    counts[path] = counts.get(path, 0) + 1
            shared = {path for path, n in counts.items() if n >= SHARED_FROM}
            features = {}
            for key, files in file_map.items():
                dev = latest_for(repo, "origin/dev", key, files, shared)
                prod = latest_for(repo, "origin/main", key, files, shared)
                released = None
                if dev:
                    try:
                        released = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", dev["sha"], "origin/main"],
                                                  capture_output=True, timeout=20).returncode == 0
                    except Exception:
                        released = None
                    if not released and prod and _same_change(repo, dev, prod):
                        released = True
                features[key] = {"dev": dev, "prod": prod, "released": released, "files": files}
            _STATE.update(key=cache_key, data={"features": features, "patches": pending_patches(repo)})
        return {"ok": True, "dev_head": heads["dev"][:7], "prod_head": heads["main"][:7],
                "checked_at": _STATE.get("checked_at", ""), "fetch_error": _STATE["fetch_error"],
                "fetch_every": FETCH_EVERY, **_STATE["data"]}


def _same_change(repo, dev, prod):
    """The same change published under a different commit (a commit pushed separately to dev and to main)."""
    return bool(dev and prod and dev["subject"] == prod["subject"] and dev["author"] == prod["author"])
