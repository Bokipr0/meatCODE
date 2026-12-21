# Last updated: 2026-12-21 08:45 UTC · Claude (Sonnet 5.5, advisory) · NEW: read-only proof that the MeatCODE cells' Oracle runs the code, corpus and graph of the Render dev service (Lior, 21 Dec 2026); prints no secret
"""Where will the MeatCODE cells' answers come from? A read-only proof, before the run.

The three MeatCODE cells run on a local Oracle on Lior's Mac (D31). This check compares it with the Render dev service
(`dev-meatCODE`) and the Neon dev branch, and prints PASS / WARN / FAIL per question:

  render service    the dev site answers `/api/version` as env "dev" and names its commit
  server code       the Oracle's commit against the commit Render dev is live on: identical, or only files under benchmark/ differ
                    (GitHub's compare of the two commits; a changed file outside benchmark/ is a FAIL, its path is printed)
  database          the Oracle's database endpoint and name equal the ones the Render dev service uses; both equal the Neon
                    `dev` branch (neonctl, when installed); neither equals the production branch
  graph             the hosted graph (url and key) the Oracle uses equals the one Render dev uses
  answer settings   every setting copied from Render dev (graph query mode, top k, funnel, coverage ...) is the same value
  environment       APP_ENV is dev, never production
  answer model      INFO only: Render dev answers testers with one model, the benchmark cells with another on purpose (D26, D31)

Nothing is changed anywhere. No value of a key, token, address or password is ever printed or written: values are only compared,
and only the words same / different, commit ids, setting NAMES and file paths of the public repository leave this file.

Usage:  python3 benchmark/tools/provenance_check.py [--commit SHA] [--run-env FILE] [--dev-env FILE] [--out FILE.json]
                                                    [--no-neon] [--no-github]
  --commit    the Oracle's commit (default: RENDER_GIT_COMMIT of the run file, else HEAD of ~/meatcode-benchmark-run/checkout, else the dev tip)
  --run-env   the Oracle's private run file (default benchmark/private/run.env); when it does not exist yet, the file `env` WOULD write is
              built in memory from .env.dev and the Render settings, and compared the same way
Exit code 0 when there is no FAIL, 1 otherwise, 2 when the check itself could not run.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oracle_local as ol  # noqa: E402  (the helper of run_oracle_local.command: same Render reader, same copy rules)

REPO_API = "https://api.github.com/repos/Bokipr0/meatCODE"
DEV_SITE = "https://meatcode.onrender.com"
PROJECT_ID = "holy-mode-78356834"
PASS, WARN, FAIL, INFO = "pass", "warn", "FAIL", "info"


# ---- pure part (unit-tested): facts in, verdicts out -------------------------------------------------------------------
def db_ident(dsn: str) -> tuple[str, str]:
    """(endpoint host without the pooler suffix, database name) of a connection string; ('', '') when it has none."""
    try:
        parts = urlsplit((dsn or "").strip().strip("\"'"))
    except ValueError:
        return "", ""
    host = (parts.hostname or "").replace("-pooler", "")
    return (host, (parts.path or "").lstrip("/")) if host else ("", "")


def url_ident(url: str) -> tuple[str, str]:
    try:
        parts = urlsplit((url or "").strip().strip("\"'"))
    except ValueError:
        return "", ""
    return (parts.hostname or "").lower(), (parts.path or "").rstrip("/")


def same(a: Any, b: Any) -> bool:
    return bool(a) and a == b


def evaluate(facts: dict[str, Any]) -> list[dict[str, str]]:
    """facts keys: render_version {commit_full, env, answer_model} | None, oracle_commit, oracle_commit_source, compare {status, ahead_by,
    behind_by, files_outside, files_total, complete} | None, run_env {...}, run_env_source, render_env {name: value},
    neon_dev (host, db) | None, neon_prod (host, db) | None. Returns [{level, name, detail}], never any secret."""
    out: list[dict[str, str]] = []

    def add(level: str, name: str, detail: str) -> None:
        out.append({"level": level, "name": name, "detail": detail})

    rv = facts.get("render_version") or {}
    run = facts.get("run_env") or {}
    ren = facts.get("render_env") or {}

    # 1. the service
    if not rv.get("commit_full"):
        add(FAIL, "render service", "the dev site did not answer /api/version with a commit: its code cannot be compared")
    elif rv.get("env") != "dev":
        add(FAIL, "render service", "the service at the dev address reports env %r, not dev" % rv.get("env"))
    else:
        add(PASS, "render service", "dev site is live on commit %s" % str(rv["commit_full"])[:12])

    # 2. the code
    oc = str(facts.get("oracle_commit") or "")
    cmp_ = facts.get("compare")
    src = facts.get("oracle_commit_source") or "?"
    if not oc:
        add(FAIL, "server code", "the Oracle's commit is unknown")
    elif not rv.get("commit_full"):
        add(WARN, "server code", "no Render commit to compare with")
    elif oc == rv["commit_full"] or (len(oc) < 40 and str(rv["commit_full"]).startswith(oc)):
        add(PASS, "server code", "the Oracle's commit %s is the one Render dev is live on (%s)" % (oc[:12], src))
    elif cmp_ is None:
        add(WARN, "server code", "could not ask GitHub to compare %s with the Render commit %s: unverified" % (oc[:12], str(rv["commit_full"])[:12]))
    elif cmp_.get("status") not in ("ahead", "identical"):
        add(FAIL, "server code", "the Oracle's commit %s is %s the Render commit %s (GitHub: %s ahead, %s behind)"
            % (oc[:12], "not a descendant of" if cmp_.get("status") == "diverged" else "older than", str(rv["commit_full"])[:12],
               cmp_.get("ahead_by"), cmp_.get("behind_by")))
    elif cmp_.get("files_outside"):
        names = ", ".join(cmp_["files_outside"][:8]) + (" ..." if len(cmp_["files_outside"]) > 8 else "")
        add(FAIL, "server code", "%s commit(s) after the Render commit change files outside benchmark/: %s" % (cmp_.get("ahead_by"), names))
    elif not cmp_.get("complete", True):
        add(WARN, "server code", "GitHub listed only part of the %s changed files: unverified" % cmp_.get("files_total"))
    else:
        add(PASS, "server code", "%s commit(s) after the Render commit, %s file(s) changed, none outside benchmark/: the server is byte-identical (%s)"
            % (cmp_.get("ahead_by"), cmp_.get("files_total"), src))

    # 3. the database
    d_run = db_ident(run.get("DATABASE_URL", ""))
    d_ren = db_ident(ren.get("DATABASE_URL", ""))
    if not d_run[0]:
        add(FAIL, "database", "the Oracle's run file has no database address")
    elif not d_ren[0]:
        add(WARN, "database", "could not read DATABASE_URL of the Render dev service: unverified")
    elif d_run == d_ren:
        add(PASS, "database", "the Oracle and the Render dev service use the same Neon endpoint and the same database name (%s)" % d_run[1])
    else:
        add(FAIL, "database", "the Oracle's database endpoint or name differs from the Render dev service's (%s)"
            % ("endpoint differs" if d_run[0] != d_ren[0] else "database name differs"))
    nd, npr = facts.get("neon_dev"), facts.get("neon_prod")
    if nd is None:
        add(WARN, "neon dev branch", "neonctl could not give the dev branch: the endpoint is not checked against Neon itself")
    elif d_ren[0] and nd[0] == d_ren[0] and nd[1] == d_ren[1]:
        add(PASS, "neon dev branch", "the Render dev service's database is the Neon dev branch (database %s)" % nd[1])
    elif d_ren[0]:
        add(FAIL, "neon dev branch", "the Render dev service's database is NOT the Neon dev branch")
    if npr and d_run[0] and npr[0] == d_run[0]:
        add(FAIL, "not production", "the Oracle's database endpoint is the PRODUCTION branch")
    elif npr and d_run[0]:
        add(PASS, "not production", "the Oracle's database endpoint is not the production branch")
    if run.get("APP_ENV") == "dev":
        add(PASS, "environment", "the Oracle runs as APP_ENV=dev")
    else:
        add(FAIL, "environment", "the Oracle's APP_ENV is %r, not dev" % run.get("APP_ENV"))

    # 4. the graph
    g_run, g_ren = url_ident(run.get("KG_ORACLE_REMOTE_URL", "")), url_ident(ren.get("KG_ORACLE_REMOTE_URL", ""))
    if not g_ren[0]:
        add(WARN, "graph", "the Render dev service has no KG_ORACLE_REMOTE_URL: the hosted graph cannot be compared")
    elif not g_run[0]:
        add(FAIL, "graph", "the Oracle has no hosted graph address while Render dev has one")
    elif g_run != g_ren:
        add(FAIL, "graph", "the Oracle's hosted graph address differs from the Render dev service's")
    elif run.get("KG_ORACLE_REMOTE_API_KEY") != ren.get("KG_ORACLE_REMOTE_API_KEY"):
        add(FAIL, "graph", "same hosted graph address, but a different graph key")
    else:
        add(PASS, "graph", "same hosted graph (address and key) as the Render dev service")

    # 5. the settings that shape the answers
    copied, _ = ol.pick_render_vars(list(ren.items()))
    diff = sorted(k for k, v in copied.items() if str(run.get(k, "")) != str(v))
    if not ren:
        add(WARN, "answer settings", "no Render settings were read: unverified")
    elif diff:
        add(FAIL, "answer settings", "these copied settings differ from Render dev (names only): " + ", ".join(diff))
    else:
        add(PASS, "answer settings", "all %d settings copied from Render dev are the same (%s)" % (len(copied), ", ".join(sorted(copied))))

    # 6. the answer model, on purpose different
    add(INFO, "answer model", "Render dev answers testers with %s; the benchmark's MeatCODE cells answer with %s at %s effort "
        "(D26, D31: the same model family as the model cells; retrieval is identical)"
        % (rv.get("answer_model") or "?", run.get("ORACLE_ANSWER_MODEL") or "?", run.get("ORACLE_ANSWER_EFFORT") or "?"))
    return out


def verdict(results: list[dict[str, str]]) -> str:
    return FAIL if any(r["level"] == FAIL for r in results) else (WARN if any(r["level"] == WARN for r in results) else PASS)


# ---- gathering (network and files; never printed) ----------------------------------------------------------------------
def _json_get(url: str, timeout: int = 60, headers: Optional[dict] = None) -> Any:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "provenance-check", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def github_compare(base: str, head: str) -> Optional[dict[str, Any]]:
    """GitHub's compare of two commits of the public repository: status, commits ahead, and the files outside benchmark/."""
    try:
        files: list[str] = []
        first: dict[str, Any] = {}
        for page in range(1, 31):
            d = _json_get("%s/compare/%s...%s?per_page=100&page=%d" % (REPO_API, base, head, page), timeout=60)
            if page == 1:
                first = d
            batch = [str(f.get("filename", "")) for f in d.get("files", [])]
            files += batch
            if len(batch) < 100:
                break
        total = len(files)
        return {"status": first.get("status"), "ahead_by": first.get("ahead_by"), "behind_by": first.get("behind_by"),
                "files_total": total, "files_outside": [f for f in files if not f.startswith("benchmark/")], "complete": total < 3000}
    except (urllib.error.URLError, OSError, ValueError, KeyError):
        return None


def neon_ident(branch: str) -> Optional[tuple[str, str]]:
    exe = shutil.which("neonctl")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "connection-string", branch, "--project-id", PROJECT_ID, "--database-name", "neondb", "--pooled=false"],
                             capture_output=True, text=True, timeout=90).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return None
    ident = db_ident(out) if out.startswith("postgres") else ("", "")
    return ident if ident[0] else None


def oracle_commit(args: argparse.Namespace, run_env: dict[str, str]) -> tuple[str, str]:
    if args.commit:
        return args.commit.strip(), "given with --commit"
    if run_env.get("RENDER_GIT_COMMIT"):
        return run_env["RENDER_GIT_COMMIT"].strip(), "the run file"
    work = Path(os.environ.get("BENCHMARK_WORK_DIR") or Path.home() / "meatcode-benchmark-run") / "checkout"
    if (work / ".git").exists():
        try:
            sha = subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=20).stdout.strip()
            if len(sha) == 40:
                return sha, "the checkout in %s" % work.parent.name
        except (subprocess.SubprocessError, OSError):
            pass
    try:
        return str(_json_get("%s/commits/dev" % REPO_API, timeout=30)["sha"]), "the current dev tip (the Oracle is not started yet)"
    except (urllib.error.URLError, OSError, ValueError, KeyError):
        return "", "unknown"


def gather(args: argparse.Namespace) -> dict[str, Any]:
    repo = Path(args.repo)
    facts: dict[str, Any] = {}
    try:
        v = _json_get(DEV_SITE + "/api/version", timeout=90)
        facts["render_version"] = {"commit_full": v.get("commit_full") or v.get("commit"), "env": v.get("env"), "answer_model": v.get("answer_model")}
    except (urllib.error.URLError, OSError, ValueError):
        facts["render_version"] = None
    items = ol.render_env_items(ol.DEV_SERVICE_ID, ol.render_token(Path(os.path.expanduser("~/.render/cli.yaml"))))
    facts["render_env"] = {k: (v if v is not None else "") for k, v in items}
    run_path = Path(args.run_env or repo / "benchmark" / "private" / "run.env")
    if run_path.is_file():
        run_env = ol.parse_env_text(run_path.read_text(encoding="utf-8"))
        facts["run_env_source"] = "the Oracle's run file"
    else:
        dev_env = ol.parse_env_text(Path(args.dev_env or repo / ".env.dev").read_text(encoding="utf-8"))
        copied, _ = ol.pick_render_vars(items)
        run_env = ol.build_run_env(dev_env, copied, "x" * 40, ol.DEFAULT_PORT, "", anthropic_key="placeholder")
        run_env.pop("RENDER_GIT_COMMIT", None)
        facts["run_env_source"] = "the run file `env` would write (the Oracle is not started yet)"
    facts["run_env"] = run_env
    facts["oracle_commit"], facts["oracle_commit_source"] = oracle_commit(args, run_env)
    rc = (facts.get("render_version") or {}).get("commit_full")
    facts["compare"] = None
    if facts["oracle_commit"] and rc and not args.no_github and facts["oracle_commit"] != rc:
        facts["compare"] = github_compare(rc, facts["oracle_commit"])
    facts["neon_dev"] = facts["neon_prod"] = None
    if not args.no_neon:
        facts["neon_dev"], facts["neon_prod"] = neon_ident("dev"), neon_ident("production")
    return facts


def report_lines(results: list[dict[str, str]], facts: dict[str, Any]) -> list[str]:
    lines = ["MeatCODE cells: where do the answers come from? (read-only; compared with the Render dev service and the Neon dev branch)",
             "  Oracle side: %s; commit %s from %s" % (facts.get("run_env_source", "?"), str(facts.get("oracle_commit") or "?")[:12], facts.get("oracle_commit_source"))]
    for r in results:
        lines.append("  %-4s %-16s %s" % (r["level"].upper() if r["level"] != PASS else "PASS", r["name"], r["detail"]))
    lines.append("  VERDICT: %s" % verdict(results).upper())
    return lines


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("--commit")
    ap.add_argument("--run-env")
    ap.add_argument("--dev-env")
    ap.add_argument("--out")
    ap.add_argument("--no-neon", action="store_true")
    ap.add_argument("--no-github", action="store_true")
    args = ap.parse_args(argv)
    try:
        facts = gather(args)
    except (ol.Stop, OSError) as e:
        print("The provenance check could not run: %s" % (e if isinstance(e, ol.Stop) else "a file it needs is missing (%s)" % type(e).__name__))
        return 2
    results = evaluate(facts)
    print("\n".join(report_lines(results, facts)))
    if args.out:
        Path(args.out).write_text(json.dumps({"verdict": verdict(results), "oracle_commit": facts.get("oracle_commit"),
                                              "render_commit": (facts.get("render_version") or {}).get("commit_full"),
                                              "checks": results}, indent=1), encoding="utf-8")
    return 1 if verdict(results) == FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
