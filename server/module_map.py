# Last updated: 2026-12-01 UTC · Lior with Claude (Fable 5.2) · NEW — what each module is made of, read from the code.
"""Tools and connections of each module, for the Release Center's module buttons (GET /api/modules/map, local only).

Nothing here is typed in by hand except WHICH files, API paths and server functions belong to a module — that lives in
features.json -> modules.<id>: {files: [paths, folders or globs], api: [path prefixes], functions: "regex of function
names in server/meatcode_server.py"}. Everything shown is then READ from the code on GitHub's dev branch (origin/dev,
through `git show`, so it works while this folder is behind):

  tools        screens (HTML pages, with their <title>), server code and scripts (with the first line of their
               description), and the API routes the main server answers under the module's prefixes.
  connections  database tables named in its SQL, AI models, outside services (host names of the URLs in its code),
               settings (NAMES of the environment variables it reads — never a value), the API routes its screens
               call, and the other modules its screens open or call.

Every tool also carries `updated`: the newest commit on dev that touched that file ({short, date, author, subject})
and `released` (is that commit on production yet). For the shared server file it is the newest commit that changed
a line naming one of the module's functions. This is what makes the tool rows "live": the answer is recomputed
whenever dev or main moves on GitHub (the Release Center fetches every few minutes).

A regular expression only finds what is written plainly, so this is a map of the code, not a guarantee: a table name
built at run time or a service reached through a setting is not seen. Recomputed when dev or the definitions change.
"""
from __future__ import annotations

import fnmatch
import html
import re
import subprocess
import threading

MONOLITH = "server/meatcode_server.py"
REF = "origin/dev"
PROD_REF = "origin/main"
MAX_BYTES = 1_500_000
TEXT_TYPES = (".py", ".html", ".js", ".css", ".sql", ".command", ".sh", ".md", ".yaml", ".yml")
_LOCK = threading.Lock()
_CACHE = {"key": None, "data": None}

SQL_TABLE = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE(?:\s+IF\s+NOT\s+EXISTS)?)\s+((?:[a-z_][a-z0-9_]*\.)?[a-z_][a-z0-9_]{2,})\b")
NOT_TABLES = {"select", "the", "set", "where", "values", "only", "unnest", "generate_series", "information_schema.columns",
              "information_schema.tables", "lateral", "json_each", "jsonb_each", "regexp_split_to_table", "each", "this",
              "that", "not", "exists", "pg_catalog", "sys", "all", "any", "one", "now", "new", "old", "excluded", "stdin",
              "stdout", "public", "temp", "your", "its", "our", "git", "dev", "main", "here", "there", "added", "inputs",
              "candidates", "recent_events", "recent_feedback", "ranked", "matched", "scored", "picked", "base", "data"}
CTE_NAME = re.compile(r"(?:\bWITH|,)\s+([a-z_][a-z0-9_]*)\s+AS\s*\(")
MODEL_CONSTANT = re.compile(r"^((?:[A-Z][A-Z0-9_]*_)?MODEL(?:_[A-Z0-9_]+)?)[ \t]*=[ \t]*[^\n]*?[\"'](claude-[a-z0-9.-]+)[\"']", re.M)
ENV_NAME = re.compile(r"(?:environ(?:\.get)?\s*[\(\[]|getenv\(|\benv\.get\(|\benv\[)\s*[\"']([A-Z][A-Z0-9_]{3,})[\"']")
URL_HOST = re.compile(r"https?://([a-z0-9][a-z0-9.-]*\.[a-z]{2,})", re.I)
NOT_SERVICES = re.compile(r"(^|\.)(w3\.org|example\.(com|org)|localhost|schema\.org|json-schema\.org|mozilla\.org|"
                          r"fonts\.googleapis\.com|fonts\.gstatic\.com|creativecommons\.org|your-[a-z-]+\.[a-z]+|[a-z0-9.-]+\.invalid|"
                          r"docs\.docker\.com|host\.docker\.internal|[a-z0-9-]+\.readthedocs\.io|tei-c\.org|graphdrawing\.org|"
                          r"cdnjs\.cloudflare\.com|cdn\.jsdelivr\.net|unpkg\.com)$", re.I)
MODEL = re.compile(r"\b(claude-[a-z0-9]+(?:-[a-z0-9.]+)*\d|text-embedding-[a-z0-9-]+|gpt-[a-z0-9.-]+\d)\b")
FETCH = re.compile(r"""fetch\(\s*['"`](/api/[A-Za-z0-9/_.-]*)""")
ROUTE = re.compile(r"""["'](/api/[A-Za-z0-9/_.{}-]+)["']""")
OPENS = re.compile(r"""MC\.open\(\s*['"]([a-z_-]+)['"]""")
TITLE = re.compile(r"<title>(.*?)</title>", re.I | re.S)


def _git(repo, *args):
    out = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, timeout=40)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.decode("utf-8", "replace").strip()[:160] or "git failed")
    return out.stdout


def _read(repo, path):
    try:
        raw = _git(repo, "show", "%s:%s" % (REF, path))
    except Exception:
        return ""
    return raw.decode("utf-8", "replace") if len(raw) <= MAX_BYTES else ""


def _last_commit(repo, path, grep=None):
    """Newest commit on dev touching `path` (with `grep`: changing a line that matches it), plus whether it is on main."""
    args = ["log", "-1", "--format=%H%x1f%cI%x1f%an%x1f%s"]
    if grep:
        args += ["-G", grep]
    try:
        line = _git(repo, *args, REF, "--", path).decode("utf-8", "replace").strip()
    except Exception:
        return None
    if not line:
        return None
    sha, when, author, subject = (line.split("\x1f") + ["", "", "", ""])[:4]
    released = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", sha, PROD_REF],
                              capture_output=True, timeout=20).returncode == 0
    if not released:                 # the same change published to main under another commit
        try:
            twin = _git(repo, "log", "-1", "--format=%an%x1f%s", PROD_REF, "--", path).decode("utf-8", "replace").strip()
            released = twin == "%s\x1f%s" % (author, subject)
        except Exception:
            pass
    return {"short": sha[:7], "date": when, "author": author, "subject": subject[:160], "released": released}


def expand(patterns, tree):
    """Paths in the tree for a module's `files`: an exact path, a folder (everything under it) or a glob."""
    found = []
    for pattern in patterns or []:
        pattern = str(pattern).strip().strip("/")
        if not pattern or ".." in pattern:
            continue
        hits = [p for p in tree if p == pattern or p.startswith(pattern + "/") or fnmatch.fnmatchcase(p, pattern)]
        found.extend(p for p in sorted(hits) if p not in found)
    return found


def _functions(source, name_pattern):
    """Bodies of the functions (top level or methods) of the main server file whose name matches the module's regex."""
    if not name_pattern:
        return ""
    try:
        wanted = re.compile(name_pattern)
    except re.error:
        return ""
    lines, out, keep, indent = source.split("\n"), [], False, 0
    for line in lines:
        start = re.match(r"^(\s*)def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", line)
        if start and keep and len(start.group(1)) > indent:
            pass                                             # a helper defined inside the function: still its body
        elif start:
            keep, indent = bool(wanted.fullmatch(start.group(2))), len(start.group(1))
        elif keep and line.strip() and len(line) - len(line.lstrip()) <= indent and not line.lstrip().startswith(("#", ")")):
            keep = False
        if keep:
            out.append(line)
    return "\n".join(out)


def _short(text, limit=58):
    """One short phrase: no product prefix, the first clause only, no trailing full stop."""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    text = re.sub(r"^MeatCODE\s*[·\-—:]?\s*", "", text)
    text = re.sub(r"\s*[·|]\s*MeatCODE.*$", "", text)
    text = re.sub(r"^(Dev Area\s*·\s*)", "", text)
    clauses = [c.strip().rstrip(".:,;") for c in re.split(r"\s+[—–]\s+|\.\s|:\s|;\s|\s\(", text) if c.strip()]
    text = next((c for c in clauses[:2] if len(c.split()) >= 3), clauses[0] if clauses else "")
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return text[:1].upper() + text[1:] if text else ""


def _describe(path, text):
    if path.endswith(".html"):
        match = TITLE.search(text)
        return _short(html.unescape(match.group(1))) if match else ""
    match = re.search(r'^\s*(?:[ru]?"""|\'\'\')\s*(.+)', text, re.M) if path.endswith(".py") else None
    if match:
        return _short(match.group(1).strip().strip('"').strip("'"))
    match = re.search(r"^\s*(?:#|//|--)\s*([A-Za-z].{12,})", text, re.M)
    return _short(match.group(1)) if match and not match.group(1).lower().startswith("last updated") else ""


def _kind(path):
    if path.endswith(".html"):
        return "screens"
    if path.startswith("server/") and path.endswith(".py"):
        return "server"
    if path.startswith(("pipeline/", "infra/", "Release Center/")) or path.endswith((".command", ".sh", ".sql")):
        return "scripts"
    return "assets"


def build(repo, modules):
    tree = _git(repo, "ls-tree", "-r", "--name-only", REF).decode("utf-8", "replace").split("\n")
    tree = [p for p in tree if p]
    monolith = _read(repo, MONOLITH)
    all_routes = sorted(set(ROUTE.findall(monolith)))
    model_constants = dict(MODEL_CONSTANT.findall(monolith))
    prefixes = {mid: [str(p) for p in (m.get("api") or [])] for mid, m in modules.items()}

    def owner_of_route(route):
        best = ("", None)
        for mid, plist in prefixes.items():
            for prefix in plist:
                if (route == prefix or route.startswith(prefix.rstrip("/") + "/") or route.startswith(prefix)) and len(prefix) > len(best[0]):
                    best = (prefix, mid)
        return best[1]

    result = {}
    for mid, definition in modules.items():
        files = expand(definition.get("files"), tree)
        tools = {"screens": [], "server": [], "scripts": [], "assets": [], "api": []}
        corpus, page_text = [], []
        for path in files:
            text = _read(repo, path) if path.endswith(TEXT_TYPES) else ""
            tools[_kind(path)].append({"file": path, "about": _describe(path, text) if text else "",
                                       "updated": _last_commit(repo, path)})
            if text:
                corpus.append(text)
                if path.endswith((".html", ".js")):
                    page_text.append(text)
        shared_code = _functions(monolith, definition.get("functions"))
        if shared_code:
            corpus.append(shared_code)
            names = sorted(set(re.findall(r"^\s*def\s+([A-Za-z_][A-Za-z0-9_]*)", shared_code, re.M)))
            own = [n for n in names if len(n) > 5][:40]
            tools["server"].append({"file": MONOLITH, "about": "Shared server file", "parts": names[:40],
                                    "updated": _last_commit(repo, MONOLITH, grep="|".join(re.escape(n) for n in own)) if own else None,
                                    "shared": True})
        tools["api"] = [r for r in all_routes if owner_of_route(r) == mid and not r.endswith("/")]
        text = "\n".join(corpus)
        pages = "\n".join(page_text)
        ctes = set(CTE_NAME.findall(text))
        tables = sorted({t for t in SQL_TABLE.findall(text) if t.lower() not in NOT_TABLES and t not in ctes
                         and not t.startswith(("pg_", "information_schema"))})
        models = set(MODEL.findall(text)) | {value for name, value in model_constants.items() if re.search(r"\b%s\b" % name, text)}
        hosts = sorted({h.lower() for h in URL_HOST.findall(text) if not NOT_SERVICES.search(h)})
        calls = sorted(set(FETCH.findall(pages)))
        linked = set(OPENS.findall(pages))
        for route in calls:
            other = owner_of_route(route)
            if other and other != mid:
                linked.add(other)
        aliases = {"graphoracle": "kg-oracle", "graph-oracle": "kg-oracle", "graph_oracle": "kg-oracle"}
        linked = sorted({aliases.get(x, x) for x in linked} & set(modules) - {mid})
        result[mid] = {
            "tools": tools,
            "connections": {"tables": tables, "models": sorted(models), "services": hosts,
                            "settings": sorted(n for n in set(ENV_NAME.findall(text)) if "_" in n or len(n) > 5), "calls": calls, "modules": linked},
            "counts": {"files": len(files)},
        }
    return result


def snapshot(repo, modules):
    """{"ok": True, "ref": "origin/dev", "commit": short sha, "modules": {...}} — cached per dev commit and definitions."""
    modules = {mid: m for mid, m in (modules or {}).items() if isinstance(m, dict)}
    with _LOCK:
        try:
            head = _git(repo, "rev-parse", REF).decode().strip()
            try:
                prod = _git(repo, "rev-parse", PROD_REF).decode().strip()
            except Exception:
                prod = ""
        except Exception as error:
            return {"ok": False, "error": "This folder has no %s yet (%s)." % (REF, str(error)[:100])}
        key = (head, prod, repr(sorted((mid, repr(sorted(m.items(), key=lambda kv: kv[0]))) for mid, m in modules.items())))
        if _CACHE["key"] != key:
            _CACHE.update(key=key, data=build(repo, modules))
        return {"ok": True, "ref": REF, "commit": head[:7], "prod_commit": prod[:7], "modules": _CACHE["data"]}
