# Last updated: 2026-12-19 UTC · Claude (Fable 5.2) for Lior · NEW: commits every change of the public part of benchmark/ to GitHub dev
"""Auto-commit for the benchmark folder (Lior's decision, 19 Dec 2026).

Run by a background job on Lior's Mac about once a minute (see tools/install_autocommit.command). Each run:

  1. repairs the links left at the old paths (an app that saves "through" a link can replace it with a real file);
  2. collects the PUBLIC files of benchmark/ (everything that benchmark/.gitignore does not exclude);
  3. refuses to go on if any of them looks private (file type, size, secret-like value, forbidden word, a link);
  4. if they differ from GitHub `dev`, makes one commit on top of `origin/dev` and pushes it.

It never touches the working files, the checked-out branch or other people's changes: the commit is built in a
temporary index. Commit messages start with "[skip render]" so staging is not redeployed (benchmark/ is not part of
the site). `private/` and `linked/` are never committed. Python 3.9+, standard library only.

    python3 benchmark/tools/autocommit.py            # one run
    python3 benchmark/tools/autocommit.py --check    # show what would be committed, change nothing
"""
import datetime
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

BENCH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(BENCH)
PRIVATE = os.path.join(BENCH, "private")
LOG = os.path.join(PRIVATE, "autocommit.log")
BRANCH = "dev"
ALLOWED = {".py", ".c", ".md", ".csv", ".txt", ".json", ".yaml", ".yml", ".command", ".sh", ".plist", ".gitignore", ".toml"}
MAX_BYTES = 500 * 1024
SECRET = re.compile(rb"sk-ant-[A-Za-z0-9_-]{20,}|sk-lf-[A-Za-z0-9-]{8,}|pk-lf-[A-Za-z0-9-]{8,}|sk-[A-Za-z0-9]{32,}|"
                    rb"AIza[0-9A-Za-z_-]{30,}|rnd_[A-Za-z0-9]{20,}|napi_[A-Za-z0-9]{20,}|npg_[A-Za-z0-9]{8,}|"
                    rb"AKIA[0-9A-Z]{16}|X-Amz-Signature=[0-9a-f]{16,}|postgres(?:ql)?://[^\s:'\"]+:[^\s@'\"]{6,}@|"
                    rb"-----BEGIN [A-Z ]*PRIVATE KEY")


def log(msg):
    line = "%s  %s" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line)
    try:
        os.makedirs(PRIVATE, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def git(*args, env=None, check=True, data=None):
    full = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    full.update(env or {})
    r = subprocess.run(["git", "-C", REPO] + list(args), env=full, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check and r.returncode != 0:
        raise RuntimeError("git %s: %s" % (args[0], r.stderr.decode("utf-8", "replace").strip()[:300]))
    return r


def repair_links():
    """Put back a link that an application replaced by a real file; the newer file becomes the original."""
    path = os.path.join(PRIVATE, "links.json")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        entries = json.load(fh)
    for e in entries:
        if e.get("kind") != "moved":
            continue
        link, original = e["link"], e["original"]
        if os.path.islink(link):
            continue
        if not os.path.isdir(os.path.dirname(link)):
            continue
        if os.path.isfile(link):                      # a save replaced the link: keep the old original, take the new file
            keep = os.path.join(PRIVATE, "replaced")
            os.makedirs(keep, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            if os.path.isfile(original):
                shutil.move(original, os.path.join(keep, stamp + "_" + os.path.basename(original)))
            shutil.move(link, original)
            log("link repaired (a real file had replaced it; previous version kept in private/replaced): %s" % os.path.basename(link))
        elif os.path.exists(link):
            log("NOT repaired, a folder sits where a link should be: %s" % link)
            continue
        target = os.path.relpath(original, os.path.dirname(link)) if link.startswith(REPO + os.sep) else original
        os.symlink(target, link)


def forbidden_words():
    path = os.path.join(PRIVATE, "forbidden_words.txt")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [w.strip().lower() for w in fh if w.strip() and not w.startswith("#")]


def problems(changed):
    """Why these files must not be published ([] = fine). `changed` = repo-relative paths added or modified."""
    bad, words = [], forbidden_words()
    for rel in changed:
        full = os.path.join(REPO, rel)
        name = os.path.basename(rel)
        ext = name if name.startswith(".") and name.count(".") == 1 else os.path.splitext(name)[1].lower()
        if os.path.islink(full):
            bad.append("%s: is a link" % rel)
            continue
        if ext not in ALLOWED:
            bad.append("%s: file type %s is not on the public list" % (rel, ext or "(none)"))
            continue
        if os.path.getsize(full) > MAX_BYTES:
            bad.append("%s: larger than %d KB" % (rel, MAX_BYTES // 1024))
            continue
        with open(full, "rb") as fh:
            data = fh.read()
        if SECRET.search(data):
            bad.append("%s: holds a secret-like value" % rel)
        low = data.decode("utf-8", "replace").lower()
        hit = [w for w in words if w in low]
        if hit:
            bad.append("%s: holds a forbidden word (%d of the list in private/forbidden_words.txt)" % (rel, len(hit)))
    return bad


def run(check_only=False):
    repair_links()
    git("fetch", "-q", "origin", BRANCH)
    base = git("rev-parse", "origin/" + BRANCH).stdout.decode().strip()
    with tempfile.TemporaryDirectory() as tmp:
        env = {"GIT_INDEX_FILE": os.path.join(tmp, "index")}
        git("read-tree", base, env=env)
        git("add", "-A", "--", "benchmark", env=env)
        out = git("diff", "--cached", "--name-status", "-z", base, env=env).stdout.decode("utf-8", "replace").split("\0")
        pairs = list(zip(out[0::2], out[1::2]))
        if not pairs:
            return 0
        if any(not p.startswith("benchmark/") for _, p in pairs):
            log("STOPPED: a path outside benchmark/ appeared in the change list")
            return 2
        changed = [p for s, p in pairs if not s.startswith("D")]
        bad = problems(changed)
        if bad:
            log("NOT COMMITTED, %d file(s) look private or unsuitable: %s" % (len(bad), "; ".join(bad)))
            return 2
        names = ", ".join(os.path.relpath(p, "benchmark") for _, p in pairs[:6]) + (" and %d more" % (len(pairs) - 6) if len(pairs) > 6 else "")
        if check_only:
            log("would commit %d file(s): %s" % (len(pairs), names))
            return 0
        tree = git("write-tree", env=env).stdout.decode().strip()
        message = "[skip render] benchmark: %s\n\nAuto-commit of the benchmark folder (%d file(s)):\n%s\n" % (
            names, len(pairs), "\n".join("  %s %s" % (s, p) for s, p in pairs))
        commit = git("commit-tree", tree, "-p", base, "-m", message).stdout.decode().strip()
    push = git("push", "-q", "origin", "%s:refs/heads/%s" % (commit, BRANCH), check=False)
    if push.returncode != 0:
        log("push refused (someone else pushed first, or no network); will retry on the next run: %s"
            % push.stderr.decode("utf-8", "replace").strip().splitlines()[-1][:160])
        return 1
    git("fetch", "-q", "origin", BRANCH, check=False)
    # Mark the same files as known in the folder's own index, so a later pull does not stop on "untracked files".
    git("add", "-A", "--", "benchmark", check=False)
    log("committed %s to %s: %s" % (commit[:7], BRANCH, names))
    return 0


def main():
    os.makedirs(PRIVATE, exist_ok=True)
    lock = open(os.path.join(PRIVATE, ".autocommit.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0                                       # another run is in progress
    try:
        return run(check_only="--check" in sys.argv)
    except Exception as e:                             # never crash the background job
        log("ERROR: %s" % str(e)[:300])
        return 1


if __name__ == "__main__":
    sys.exit(main())
