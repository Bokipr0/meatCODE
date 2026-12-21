# Last updated: 2026-12-21 13:44 UTC · Claude (Sonnet 5.5, advisory) · D69: serve installs the keyword patch (tools/rig_condense.py) in the rig's own process · earlier 2026-12-19 23:18 UTC · Claude (Sonnet 5.5, advisory) · answer cap 16000 like the model cells · earlier 2026-12-19 22:34 UTC: NEW: helper of run_oracle_local.command (decision D31: the three MeatCODE Oracle cells run on Lior's Mac); stdlib only, never prints a secret value
"""Helper for run_oracle_local.command. Subcommands:

  check-neon   can this network reach the dev database (port 5432)? Exit 0 or 1.
  env          write the private run file (mode 0600): keys from the dev .env.dev, the graph settings copied from the
               dev Render service, a fresh BENCHMARK_TOKEN, the four ORACLE_ANSWER_* switches. Prints NAMES only.
  serve        start the checked-out dev server on 127.0.0.1 ONLY (the server's own main() binds every interface and
               starts the memory maintenance thread; neither is wanted here).
  preflight    ask the running server for /api/version, /api/health and /api/graph-oracle/status with the token.

No value of a key, token, URL or password is ever printed or logged by this file.
"""
import argparse
import json
import os
import re
import secrets
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

RENDER_API = "https://api.render.com/v1"
DEV_SERVICE_ID = "srv-d9ghriu1a83c73dr8lj0"          # dev-meatCODE (an id, not a secret)
DEFAULT_PORT = 8765

# What the dev service sets that shapes the Oracles' answers, copied so the local run matches dev.
COPY_PREFIXES = ("KG_ORACLE_REMOTE_",)               # the hosted graph: url, key, query mode, top k, timeouts ...
COPY_EXACT = ("KG_ORACLE_GRAPH_FUNNEL", "KG_ORACLE_SUPPLEMENT", "ORACLE_MIN_COVERAGE", "ORACLE_PHRASING_FILTER")
# Never copied: they would override the answer-model switches below (decision D26), or are local-only paths.
NEVER_COPY = ("KG_ORACLE_MODEL", "KG_ORACLE_MAX_TOKENS", "KG_ORACLE_GRAPH_PATH", "KG_ORACLE_STATE_DIR",
              "KG_ORACLE_LIGHTRAG_URL", "KG_ORACLE_LIGHTRAG_API_KEY", "KG_ORACLE_EXPLORER_URL")
ANSWER_SWITCHES = {"ORACLE_ANSWER_MODEL": "claude-sonnet-5-5", "ORACLE_ANSWER_EFFORT": "high",
                   "ORACLE_ANSWER_MAX_TOKENS": "16000", "ORACLE_ANSWER_TIMEOUT": "300"}
_SECRETISH = re.compile(r"key|secret|token|url|password|dsn|credential", re.I)


class Stop(Exception):
    """A clear, secret-free reason to stop; the launcher prints it."""


# ---- pure helpers (unit-tested) ---------------------------------------------------------------------------------------
def parse_env_text(text):
    """KEY=VALUE lines (quotes stripped, comments and blanks ignored). Never executed, never sourced by a shell."""
    out = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip()] = value.strip().strip('"').strip("'")
    return out


def pick_render_vars(items):
    """items: [(name, value)] from the dev service -> (copied {name: value}, other_oracle_names [names only])."""
    copied, other = {}, []
    for name, value in items:
        if name in NEVER_COPY:
            other.append(name + " (not copied: would override the answer-model switches)" if name in ("KG_ORACLE_MODEL", "KG_ORACLE_MAX_TOKENS")
                         else name + " (not copied: local-only)")
        elif name in COPY_EXACT or name.startswith(COPY_PREFIXES):
            if value not in (None, ""):
                copied[name] = str(value)
        elif name.startswith(("KG_ORACLE_", "ORACLE_")) and not name.startswith("ORACLE_ANSWER_"):
            other.append(name + " (not copied)")
    return copied, sorted(other)


def new_token():
    return secrets.token_urlsafe(32)                  # 43 characters; the server needs 24 or more


def build_run_env(dev_env, render_vars, token, port, commit, anthropic_key=None):
    """The whole private run file as an ordered dict. APP_ENV is always dev; no site password, no accounts or memory
    database, no production value is ever included."""
    key = (anthropic_key or dev_env.get("ANTHROPIC_API_KEY") or "").strip()
    dsn = (dev_env.get("DATABASE_URL") or "").strip()
    if not key:
        raise Stop("No Anthropic key: put ANTHROPIC_API_KEY in .env.dev, or set BENCHMARK_ANTHROPIC_API_KEY.")
    if not dsn:
        raise Stop("No DATABASE_URL in .env.dev (the dev database). The classic cells need it for retrieval.")
    env = {"APP_ENV": "dev", "PORT": str(port), "ANTHROPIC_API_KEY": key, "DATABASE_URL": dsn,
           "BENCHMARK_TOKEN": token, "BENCHMARK_ORACLE_URL": "http://127.0.0.1:%d" % port,
           "RENDER_GIT_COMMIT": commit}
    env.update(ANSWER_SWITCHES)
    env.update(render_vars)
    return env


def write_private(path, mapping):
    """KEY=VALUE lines to `path`, mode 0600 from the first byte (temp file, then rename)."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        for k, v in mapping.items():
            if "\n" in str(v) or "\r" in str(v):
                raise Stop("A value for %s holds a line break; refusing to write it." % k)
            f.write("%s=%s\n" % (k, v))
    os.chmod(str(tmp), 0o600)
    os.replace(str(tmp), str(path))


def render_token(cli_yaml):
    """The Render CLI's API token from ~/.render/cli.yaml (the `key:` under `api:`). Never printed."""
    try:
        text = Path(cli_yaml).read_text(encoding="utf-8")
    except OSError:
        raise Stop("Render is not signed in on this Mac (no ~/.render/cli.yaml). Run: render login")
    m = re.search(r"^api:\s*\n(?:[ \t]+.*\n)*?[ \t]+key:[ \t]*(\S+)", text, re.M)
    if not m:
        raise Stop("No API key found in the Render CLI file. Run: render login")
    return m.group(1).strip("\"'")


def render_env_items(service_id, token, base=None, timeout=30):
    """All environment variables of a Render service as [(name, value)] (paged)."""
    base = base or RENDER_API                         # looked up at call time, so a test can point it at a local stub
    items, cursor = [], None
    for _ in range(20):
        url = "%s/services/%s/env-vars?limit=100%s" % (base, service_id, "&cursor=" + cursor if cursor else "")
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                page = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            e.close()
            raise Stop("Render answered HTTP %d for the dev service's settings (is the CLI still signed in? run: render login)." % e.code)
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise Stop("Could not read the dev service's settings from Render (%s)." % type(e).__name__)
        if not isinstance(page, list) or not page:
            break
        for row in page:
            env = row.get("envVar") if isinstance(row, dict) else None
            if env and env.get("key"):
                items.append((env["key"], env.get("value")))
        cursor = page[-1].get("cursor") if isinstance(page[-1], dict) else None
        if len(page) < 100 or not cursor:
            break
    return items


def host_port(dsn):
    parts = urlsplit(dsn)
    if not parts.hostname:
        raise Stop("DATABASE_URL has no host.")
    return parts.hostname, parts.port or 5432


def reachable(host, port, timeout=6):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def safe_fields(obj):
    """Short, public-looking scalar fields of a reply, for the launcher's printout (no url / key / token fields)."""
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            if _SECRETISH.search(str(k)):
                continue
            if isinstance(v, (bool, int, float)) or (isinstance(v, str) and len(v) <= 80):
                out[k] = v
    return out


# ---- subcommands ------------------------------------------------------------------------------------------------------
def cmd_check_neon(a):
    dsn = parse_env_text(Path(a.dev_env).read_text(encoding="utf-8") if Path(a.dev_env).is_file() else "").get("DATABASE_URL", "")
    if not dsn:
        raise Stop("No DATABASE_URL in %s." % a.dev_env)
    host, port = host_port(dsn)
    if reachable(host, port):
        print("   the dev database answers on port %d from this network" % port)
        return 0
    raise Stop("The dev database does not answer on port %d from this network (eduroam blocks it). Use another network, "
               "for example a phone hotspot, and run this again." % port)


def cmd_env(a):
    dev_path = Path(a.repo) / ".env.dev"
    if not dev_path.is_file():
        raise Stop("%s is missing: it holds the dev database address and the Anthropic key." % dev_path)
    dev_env = parse_env_text(dev_path.read_text(encoding="utf-8"))
    token = render_token(Path(os.path.expanduser("~/.render/cli.yaml")))
    copied, other = pick_render_vars(render_env_items(a.service, token))
    env = build_run_env(dev_env, copied, new_token(), a.port, a.commit, os.environ.get("BENCHMARK_ANTHROPIC_API_KEY"))
    write_private(a.out, env)
    print("   wrote %s (mode 600; values are never printed)" % a.out)
    print("   from the dev service (names): " + (", ".join(sorted(copied)) or "NOTHING"))
    for name in other:
        print("   dev has " + name)
    if not any(k.startswith("KG_ORACLE_REMOTE_URL") for k in copied):
        print("   WARNING: the dev service has no hosted-graph address, so the graph cell has no graph here.")
    print("   answer settings: " + ", ".join("%s=%s" % kv for kv in ANSWER_SWITCHES.items()))
    return 0


def cmd_serve(a):
    env = parse_env_text(Path(a.env).read_text(encoding="utf-8"))
    if env.get("APP_ENV") != "dev":
        raise Stop("The run file is not a dev run file; refusing to start.")
    if len(env.get("BENCHMARK_TOKEN", "")) < 24:
        raise Stop("The run file has no usable BENCHMARK_TOKEN; refusing to start.")
    os.environ.update(env)
    os.environ.pop("SITE_PASSWORD", None)
    os.chdir(a.checkout)
    sys.path.insert(0, str(Path(a.checkout) / "server"))
    import meatcode_server as s                      # the checked-out dev code, not this folder's copy
    if s.APP_ENV != "dev":
        raise Stop("The server did not start as dev (APP_ENV=%s)." % s.APP_ENV)
    try:                                              # D68: the keyword-condensing patch of the classic cells, in THIS process only (nothing in server/ changes)
        import importlib.util
        spec = importlib.util.spec_from_file_location("rig_condense", Path(__file__).with_name("rig_condense.py"))
        rig_condense = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rig_condense)
        rig_condense.install(s)
    except (RuntimeError, OSError, ImportError) as e:
        raise Stop("The keyword patch could not be installed: %s" % e)
    print("keyword patch for the classic cells installed (this rig only; the dev service and the product are unchanged)", flush=True)
    try:
        s.pg_rows("SELECT 1 AS ok", ())
    except Exception as e:
        raise Stop("The dev database is not reachable from here (%s)." % type(e).__name__)
    httpd = s.ThreadingHTTPServer(("127.0.0.1", a.port), s.Handler)
    if httpd.server_address[0] != "127.0.0.1":
        raise Stop("Refusing to listen on anything but 127.0.0.1.")
    print("serving the dev code at commit %s on 127.0.0.1:%d (answers: %s)" % (a.commit[:12], a.port, s.ORACLE_ANSWER_MODEL), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def _get(base, path, token, timeout=20):
    req = urllib.request.Request(base + path, headers={"X-Benchmark-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        e.close()
        return e.code, {}
    except (urllib.error.URLError, OSError, ValueError):
        return 0, {}


def cmd_preflight(a):
    env = parse_env_text(Path(a.env).read_text(encoding="utf-8"))
    base, token = env["BENCHMARK_ORACLE_URL"], env["BENCHMARK_TOKEN"]
    deadline = time.time() + a.wait
    while True:
        status, version = _get(base, "/api/version", token)
        if status == 200 or time.time() > deadline:
            break
        time.sleep(1)
    if status != 200:
        raise Stop("The server did not answer at %s (see the log)." % base)
    ok = True
    print("   version : %s" % json.dumps(safe_fields(version)))
    for path in ("/api/health", "/api/graph-oracle/status"):
        status, body = _get(base, path, token)
        print("   %-24s HTTP %s %s" % (path, status, json.dumps(safe_fields(body)) if status == 200 else ""))
        if status == 401:
            raise Stop("The server refused the benchmark token on %s: the benchmark path is not live on this commit." % path)
        ok = ok and status == 200
        if status == 200 and path.endswith("/status") and body.get("ready") is False:
            print("   NOT READY: the graph is not connected on this server (check the dev service's hosted-graph settings).")
            ok = False
    if (version or {}).get("env") != "dev":
        raise Stop("The server says it is not a dev server; stopping.")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check-neon"); p.add_argument("--dev-env", required=True); p.set_defaults(fn=cmd_check_neon)
    p = sub.add_parser("env")
    p.add_argument("--repo", required=True); p.add_argument("--out", required=True); p.add_argument("--commit", required=True)
    p.add_argument("--port", type=int, default=DEFAULT_PORT); p.add_argument("--service", default=DEV_SERVICE_ID)
    p.set_defaults(fn=cmd_env)
    p = sub.add_parser("serve")
    p.add_argument("--checkout", required=True); p.add_argument("--env", required=True); p.add_argument("--commit", required=True)
    p.add_argument("--port", type=int, default=DEFAULT_PORT); p.set_defaults(fn=cmd_serve)
    p = sub.add_parser("preflight"); p.add_argument("--env", required=True); p.add_argument("--wait", type=int, default=60)
    p.set_defaults(fn=cmd_preflight)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except Stop as e:
        sys.stderr.write("STOPPED: %s\n" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
