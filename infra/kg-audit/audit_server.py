#!/usr/bin/env python3
# Last updated: 2026-12-08 22:30 UTC · Claude (Opus 5.5) · audit.sqlite (proposals, edits, change log) is mirrored to Neon (knowledge_graph.service_file, KG_FILES_DATABASE_URL) and an empty disk is rebuilt from Neon before the service opens it; the graph snapshot folder stays a cache · prior: 2026-12-08 UTC · Claude (Fable 5.2) · the whole-graph download from LightRAG's API (GET /graphs label=*) is removed as a fallback: the same request from the intake page took LightRAG down on 8 Dec. The graph is read from LightRAG's Postgres tables (preferred) or the private file export; with neither, the run fails and says so · prev 2026-12-03 UTC · Claude (Fable 5.2, graph audit session) · reads the graph from LightRAG's Postgres tables when KG_DATABASE_URL is set (read-only session), file export and endpoint remain as fallbacks · prev 2026-12-03 UTC · Claude (Fable 5.2, graph audit session) · first version: nightly audit of the hosted knowledge graph, an editable table of proposed changes, and a guarded Apply that changes LightRAG only for the rows a signed-in person ticked.
"""MeatCODE knowledge-graph audit (Render web service).

Every night (AUDIT_HOUR_UTC) and on request:
  1. read the graph from LightRAG's own Postgres tables (KG_DATABASE_URL, read-only); fallback: the private workspace
     export. The graph is never downloaded through LightRAG's API (that request took LightRAG down on 8 Dec 2026)
  2. rule checks (kg_rules.py): duplicate names, non-entities, per-paper quality
  3. agent checks (audit_agent.py, Claude): uncertain merges, relations spot-checked against their source
     passage, links the passage states but the graph lacks
  4. store everything as PROPOSALS in a table. Nothing in the graph changes.
A signed-in person edits any cell, ticks rows and presses Apply; only then are the ticked rows sent to LightRAG
(merge entities, remove entity, remove relation, create relation), one at a time, each one logged.

Edits and dismissals survive the next night's run. Never logs or returns secrets.
"""
from __future__ import annotations

import base64
import csv
import hmac
import io
import json
import os
import random
import sqlite3
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_agent as agent  # noqa: E402
import kg_rules as rules  # noqa: E402
sys.path.insert(1, str(Path(__file__).resolve().parents[1] / "kg-intake"))   # repo layout; in the image it sits beside this file
import disk_mirror  # noqa: E402

DATA = Path(os.environ.get("AUDIT_DATA", "/data"))
SNAP = DATA / "snapshot"
DB_PATH = DATA / "audit.sqlite"
HERE = Path(__file__).resolve().parent
LIGHTRAG_URL = os.environ.get("LIGHTRAG_URL", "").rstrip("/")
EXPORT_URL = os.environ.get("KG_EXPORT_UPSTREAM", "")
KG_DB = os.environ.get("KG_DATABASE_URL", "")              # LightRAG's own Postgres tables (Neon); read-only use
KG_WORKSPACE = os.environ.get("KG_WORKSPACE", "default")
FILES_DB = os.environ.get("KG_FILES_DATABASE_URL", "")     # Neon writer (kg-lightrag, neondb): the disk's mirror
HOUR = int(os.environ.get("AUDIT_HOUR_UTC", "1"))
N_SPOT = int(os.environ.get("AUDIT_SPOTCHECKS", "30"))
N_LINK = int(os.environ.get("AUDIT_LINK_PASSAGES", "12"))
N_MERGE = int(os.environ.get("AUDIT_MERGE_REVIEWS", "60"))
WANTED = {"graph_chunk_entity_relation.graphml", "kv_store_text_chunks.json", "kv_store_doc_status.json"}
KINDS = {"merge", "remove", "remove_relation", "connect"}
EDITABLE = {"apply", "a", "b", "keywords", "description"}
SEP = rules.SEP

_db_lock = threading.RLock()
_job_lock = threading.Lock()
_job = {"running": None, "note": "", "since": None}      # audit | apply | None
_fails: dict[str, list[float]] = {}


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ---------------------------------------------------------------- storage
def _files_connect():
    import psycopg2
    return psycopg2.connect(FILES_DB, connect_timeout=20, application_name="meatcode-kg-audit")


# audit.sqlite is the only thing here that is not rebuilt by the next audit run; it lives in Neon as well.
MIRROR = disk_mirror.Mirror("kg-audit", DATA, _files_connect, exclude=("snapshot",), sqlite=("audit.sqlite",))


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    with _db_lock, db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY, started TEXT, finished TEXT, status TEXT,
            trigger TEXT, note TEXT, stats TEXT);
        CREATE TABLE IF NOT EXISTS proposals (id INTEGER PRIMARY KEY, key TEXT UNIQUE, origin TEXT, run_id INTEGER, kind TEXT,
            source TEXT, confidence TEXT, apply INTEGER DEFAULT 0, a TEXT, b TEXT DEFAULT '', keywords TEXT DEFAULT '',
            description TEXT DEFAULT '', reason TEXT DEFAULT '', agent_note TEXT DEFAULT '', paper TEXT DEFAULT '',
            weight INTEGER DEFAULT 0, status TEXT DEFAULT 'open', result TEXT DEFAULT '', edited INTEGER DEFAULT 0,
            updated TEXT);
        CREATE TABLE IF NOT EXISTS papers (run_id INTEGER, file TEXT, status TEXT, chunks INTEGER, entities INTEGER,
            people INTEGER, clutter_share REAL, unlinked INTEGER, labels INTEGER, flag TEXT, error TEXT);
        CREATE TABLE IF NOT EXISTS spotchecks (key TEXT PRIMARY KEY, run_id INTEGER, source TEXT, target TEXT,
            description TEXT, verdict TEXT, reason TEXT, quote TEXT, paper TEXT, at TEXT);
        CREATE TABLE IF NOT EXISTS linked_passages (chunk_id TEXT PRIMARY KEY, run_id INTEGER, found INTEGER);
        CREATE TABLE IF NOT EXISTS changes (id INTEGER PRIMARY KEY, at TEXT, who TEXT, proposal_id INTEGER,
            kind TEXT, a TEXT, b TEXT, ok INTEGER, detail TEXT);
        """)
        # A run that was in progress when the service restarted can never finish.
        con.execute("UPDATE runs SET status='interrupted', finished=? WHERE status='running'", (now(),))


# ---------------------------------------------------------------- LightRAG
def lightrag(method: str, path: str, body: dict | None = None, query: dict | None = None, timeout: int = 600):
    """(status, json-or-text). Never raises on an HTTP error status; status 0 = not reachable."""
    url = LIGHTRAG_URL + path + ("?" + urllib.parse.urlencode(query) if query else "")
    headers = {"X-API-Key": os.environ.get("LIGHTRAG_API_KEY", ""), "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=headers),
                                    timeout=timeout) as r:
            text = r.read().decode()
            return r.status, (json.loads(text) if text else {})
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:300]
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return 0, type(e).__name__


def graph_busy() -> bool | None:
    status, health = lightrag("GET", "/health", timeout=30)
    if status != 200 or not isinstance(health, dict):
        return None
    return bool(health.get("pipeline_busy"))


# ---------------------------------------------------------------- reading the graph
def fetch_export() -> dict:
    """Stream the private workspace export and keep only the three files the audit reads. Low memory."""
    SNAP.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(EXPORT_URL, headers={"X-Export-Token": os.environ.get("LIGHTRAG_API_KEY", "")})
    found = {}
    with urllib.request.urlopen(request, timeout=1800) as response, tarfile.open(fileobj=response, mode="r|gz") as tar:
        for member in tar:
            name = os.path.basename(member.name)
            if not member.isfile() or name not in WANTED or name in found:
                continue
            source = tar.extractfile(member)
            part = SNAP / (name + ".part")
            with part.open("wb") as out:
                while True:
                    block = source.read(1 << 20)
                    if not block:
                        break
                    out.write(block)
            part.replace(SNAP / name)
            found[name] = SNAP / name
    if "graph_chunk_entity_relation.graphml" not in found:
        raise ValueError("the export did not contain the graph file")
    return found


def chunk_ids(value: str, limit: int) -> list[str]:
    return [c for c in (value or "").split("<SEP>") if c][:limit]


def read_graphml(path: Path):
    """nodes {name: props}, edges [dict]. Streamed; long descriptions are cut to keep memory small."""
    ns = "{http://graphml.graphdrawing.org/xmlns}"
    keys, nodes, edges = {}, {}, []
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag == ns + "key":
            keys[el.get("id")] = el.get("attr.name")
        elif el.tag == ns + "node":
            d = {keys.get(x.get("key"), ""): (x.text or "") for x in el.findall(ns + "data")}
            nodes[el.get("id")] = {"entity_type": d.get("entity_type", ""), "description": d.get("description", "")[:700],
                                   "file_path": d.get("file_path", ""), "chunks": chunk_ids(d.get("source_id", ""), 8)}
            el.clear()
        elif el.tag == ns + "edge":
            d = {keys.get(x.get("key"), ""): (x.text or "") for x in el.findall(ns + "data")}
            edges.append({"s": el.get("source"), "t": el.get("target"), "description": d.get("description", "")[:700],
                          "keywords": d.get("keywords", "")[:200], "file_path": d.get("file_path", ""),
                          "chunks": chunk_ids(d.get("source_id", ""), 4)})
            el.clear()
    return nodes, edges


# There is deliberately no reader for LightRAG's graph endpoint (GET /graphs label=*). It makes LightRAG build the
# whole graph in memory for one reply; on 8 Dec 2026 that request, sent by the intake page, took the service down and
# kept it down across restarts. Read the Postgres tables or the file export instead.
NO_SOURCE = ("no graph source could be read: set KG_DATABASE_URL (LightRAG's Postgres tables) on this service; "
             "the graph is not downloaded through LightRAG's API")


def pg_connect():
    import psycopg2                                         # only needed when KG_DATABASE_URL is set
    con = psycopg2.connect(KG_DB, connect_timeout=30, application_name="kg-audit")
    con.set_session(readonly=True)                         # the audit never writes to the graph database
    return con


def read_postgres():
    """The graph as LightRAG stores it in Postgres: nodes, edges and document statuses, streamed row by row."""
    nodes, edges, statuses = {}, [], {}
    with pg_connect() as con:
        with con.cursor(name="audit_nodes") as cur:
            cur.itersize = 2000
            cur.execute("SELECT id, properties FROM lightrag_graph_nodes WHERE workspace = %s", (KG_WORKSPACE,))
            for name, p in cur:
                p = p if isinstance(p, dict) else json.loads(p or "{}")
                nodes[name] = {"entity_type": p.get("entity_type") or "", "description": (p.get("description") or "")[:700],
                               "file_path": p.get("file_path") or "", "chunks": chunk_ids(p.get("source_id") or "", 8)}
        with con.cursor(name="audit_edges") as cur:
            cur.itersize = 2000
            cur.execute("SELECT src_id, tgt_id, properties FROM lightrag_graph_edges WHERE workspace = %s", (KG_WORKSPACE,))
            for s, t, p in cur:
                p = p if isinstance(p, dict) else json.loads(p or "{}")
                edges.append({"s": s, "t": t, "description": (p.get("description") or "")[:700],
                              "keywords": (p.get("keywords") or "")[:200], "file_path": p.get("file_path") or "",
                              "chunks": chunk_ids(p.get("source_id") or "", 4)})
        with con.cursor() as cur:
            cur.execute("SELECT id, status, file_path, chunks_count, error_msg FROM lightrag_doc_status WHERE workspace = %s",
                        (KG_WORKSPACE,))
            for doc, status, file_path, chunks, error in cur:
                statuses[doc] = {"status": status, "file_path": file_path, "chunks_count": chunks, "error_msg": error}
    if not nodes:
        raise ValueError("the graph tables in Postgres are empty")
    return nodes, edges, statuses


def load_passages_postgres(wanted: set[str]) -> dict:
    if not wanted:
        return {}
    with pg_connect() as con, con.cursor() as cur:
        cur.execute("SELECT id, content, file_path FROM lightrag_doc_chunks WHERE workspace = %s AND id = ANY(%s)",
                    (KG_WORKSPACE, sorted(wanted)))
        return {key: {"content": content or "", "file_path": file_path or ""} for key, content, file_path in cur}


def load_passages(path: Path | None, wanted: set[str]) -> dict:
    """Only the passages the agent asked for. Streamed with ijson when installed."""
    if not path or not path.exists() or not wanted:
        return {}
    out = {}
    try:
        import ijson
        with path.open("rb") as f:
            for key, value in ijson.kvitems(f, ""):
                if key in wanted and isinstance(value, dict):
                    out[key] = {"content": value.get("content") or "", "file_path": value.get("file_path") or ""}
                    if len(out) == len(wanted):
                        break
    except ImportError:
        with path.open(encoding="utf-8") as f:
            for key, value in json.load(f).items():
                if key in wanted and isinstance(value, dict):
                    out[key] = {"content": value.get("content") or "", "file_path": value.get("file_path") or ""}
    return out


# ---------------------------------------------------------------- the nightly audit
def science(nodes, name) -> bool:
    return name in nodes and (nodes[name]["entity_type"] or "").lower() not in rules.BIBLIO


def store_proposals(con, run_id: int, fresh: list[dict], nodes: dict, pairs: set) -> None:
    """Merge tonight's proposals into the table without losing a person's edits, ticks or dismissals."""
    # `origin` is the proposal as the audit first made it; `key` follows a person's edits. Matching tonight's
    # findings on `origin` is what lets an edited row stay edited instead of being proposed again.
    existing = {r["origin"]: r for r in con.execute("SELECT * FROM proposals")}
    seen = set()
    for p in fresh:
        if p["key"] in seen:
            continue
        seen.add(p["key"])
        old = existing.get(p["key"])
        if old is None or old["status"] in ("applied", "resolved", "failed"):
            # new, or the same problem came back after it was fixed (new papers re-introduced it)
            con.execute("DELETE FROM proposals WHERE origin=? OR (key=? AND status<>'open')", (p["key"], p["key"]))
            con.execute("INSERT OR IGNORE INTO proposals (key, origin, run_id, kind, source, confidence, apply, a, b,"
                        " keywords, description, reason, paper, weight, status, updated)"
                        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'open',?)",
                        (p["key"], p["key"], run_id, p["kind"], p["source"], p["confidence"], p["apply"], p["a"], p["b"],
                         p["keywords"], p["description"], p["reason"], p["paper"], p["weight"], now()))
        elif old["status"] == "open":
            if old["edited"]:
                con.execute("UPDATE proposals SET run_id=? WHERE id=?", (run_id, old["id"]))
            else:
                con.execute("UPDATE proposals SET run_id=?, reason=?, weight=?, confidence=? WHERE id=?",
                            (run_id, p["reason"], p["weight"], p["confidence"], old["id"]))
        # dismissed: stays dismissed, the person already said no
    # Close open rows that no longer apply to the graph as it is tonight.
    for old in existing.values():
        if old["status"] != "open" or old["origin"] in seen or old["source"] == "person":
            continue
        gone = False
        if old["source"] == "rule":
            gone = True                                        # the rules no longer find it
        elif old["kind"] == "connect":
            gone = old["a"] not in nodes or old["b"] not in nodes or frozenset((old["a"], old["b"])) in pairs
        elif old["kind"] == "remove_relation":
            gone = frozenset((old["a"], old["b"])) not in pairs
        if gone:
            con.execute("UPDATE proposals SET status='resolved', result='no longer applies to the graph', updated=?"
                        " WHERE id=?", (now(), old["id"]))


def agent_stage(run_id: int, nodes: dict, edges: list, passages, note: list) -> dict:
    """The three model checks. Any failure of the model service stops this stage only; the audit still finishes."""
    summary = {"merge_reviews": 0, "spot_checked": 0, "unsupported": 0, "partly": 0, "links_proposed": 0}
    if not agent.available():
        note.append("agent checks skipped: no model key set")
        return summary
    rng = random.Random(time.strftime("%Y%m%d"))
    degree = Counter()
    for e in edges:
        degree[e["s"]] += 1
        degree[e["t"]] += 1
    pairs = {frozenset((e["s"], e["t"])) for e in edges}
    try:
        # 1. uncertain merges: a second opinion written into the row, never a tick
        with _db_lock, db() as con:
            waiting = [dict(r) for r in con.execute(
                "SELECT id, a, b FROM proposals WHERE status='open' AND kind='merge' AND confidence='review'"
                " AND agent_note='' AND instr(b, ?)=0 ORDER BY weight DESC LIMIT ?", (SEP, N_MERGE))]
        waiting = [w for w in waiting if w["a"] in nodes and w["b"] in nodes]
        for start in range(0, len(waiting), 20):
            batch = waiting[start:start + 20]
            verdicts = agent.review_merges([{"id": w["id"], "name_a": w["a"], "about_a": nodes[w["a"]]["description"][:400],
                                             "name_b": w["b"], "about_b": nodes[w["b"]]["description"][:400]} for w in batch])
            with _db_lock, db() as con:
                for pid, (verdict, reason) in verdicts.items():
                    con.execute("UPDATE proposals SET agent_note=? WHERE id=?", (f"Agent: {verdict}. {reason}", pid))
            summary["merge_reviews"] += len(verdicts)

        # 2. spot-check relations against the passage they came from
        with _db_lock, db() as con:
            checked = {r[0] for r in con.execute("SELECT key FROM spotchecks")}
            done_passages = {r[0] for r in con.execute("SELECT chunk_id FROM linked_passages")}
        candidates = [e for e in edges if e["chunks"] and science(nodes, e["s"]) and science(nodes, e["t"])
                      and rules.proposal_key("remove_relation", e["s"], e["t"]) not in checked]
        sample = rng.sample(candidates, min(N_SPOT, len(candidates)))

        # 3. passages for missing links: where poorly connected entities sit together
        by_passage = defaultdict(list)
        for name, props in nodes.items():
            if science(nodes, name):
                for c in props["chunks"]:
                    by_passage[c].append(name)
        ranked = sorted(((sum(1 for n in names if degree[n] <= 1), c) for c, names in by_passage.items()
                         if c not in done_passages and len(names) >= 3), reverse=True)
        link_passages = [c for score, c in ranked[:N_LINK] if score >= 2]

        texts = passages({e["chunks"][0] for e in sample} | set(link_passages))     # a function: ids -> passages
        if not texts:
            note.append("relation spot-check and missing-link search skipped: source passages not available")
            return summary

        for e in sample:
            passage = texts.get(e["chunks"][0])
            if not passage or len(passage["content"]) < 80:
                continue
            result = agent.spot_check(e["s"], e["t"], e["description"], passage["content"][:9000])
            key = rules.proposal_key("remove_relation", e["s"], e["t"])
            with _db_lock, db() as con:
                con.execute("INSERT OR REPLACE INTO spotchecks VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (key, run_id, e["s"], e["t"], e["description"][:400], result["verdict"], result["reason"],
                             result["quote"], passage["file_path"], now()))
                if result["verdict"] == "unsupported":
                    con.execute("INSERT OR IGNORE INTO proposals (key, origin, run_id, kind, source, confidence, apply,"
                                " a, b, keywords, description, reason, paper, weight, status, updated)"
                                " VALUES (?,?,?,'remove_relation','agent','review',0,?,?,?,?,?,?,0,'open',?)",
                                (key, key, run_id, e["s"], e["t"], e["keywords"], e["description"][:400],
                                 "Spot-check: the source passage does not state this. " + result["reason"],
                                 passage["file_path"], now()))
            summary["spot_checked"] += 1
            summary["unsupported"] += result["verdict"] == "unsupported"
            summary["partly"] += result["verdict"] == "partly"

        for c in link_passages:
            passage = texts.get(c)
            if not passage or len(passage["content"]) < 200:
                continue
            names = sorted(by_passage[c], key=lambda n: degree[n])[:25]
            existing = [[a, b] for i, a in enumerate(names) for b in names[i + 1:] if frozenset((a, b)) in pairs]
            found = agent.propose_links(passage["content"][:9000],
                                        [{"name": n, "type": nodes[n]["entity_type"]} for n in names], existing)
            with _db_lock, db() as con:
                con.execute("INSERT OR REPLACE INTO linked_passages VALUES (?,?,?)", (c, run_id, len(found)))
                for r in found:
                    con.execute("INSERT OR IGNORE INTO proposals (key, origin, run_id, kind, source, confidence, apply,"
                                " a, b, keywords, description, reason, paper, weight, status, updated)"
                                " VALUES (?,?,?,'connect','agent','review',0,?,?,?,?,?,?,0,'open',?)",
                                (rules.proposal_key("connect", r["source"], r["target"]),
                                 rules.proposal_key("connect", r["source"], r["target"]), run_id, r["source"],
                                 r["target"], r["keywords"], r["description"],
                                 "Agent: the passage states it: “" + r["quote"] + "”", passage["file_path"], now()))
            summary["links_proposed"] += len(found)
    except agent.AgentUnavailable as error:
        note.append(f"agent checks stopped early: {error}")
    except (ValueError, KeyError) as error:
        note.append(f"agent checks stopped early: {type(error).__name__}: {error}")
    return summary


def run_audit(trigger: str) -> None:
    with _db_lock, db() as con:
        run_id = con.execute("INSERT INTO runs (started, status, trigger, note, stats) VALUES (?,?,?,?,?)",
                             (now(), "running", trigger, "", "{}")).lastrowid
    note, stats, status = [], {}, "finished"
    try:
        files, from_db, doc_status = {}, False, {}
        if KG_DB:
            try:
                nodes, edges, doc_status = read_postgres()
                from_db = True
            except Exception as error:      # noqa: BLE001 - any database fault falls back to the other sources
                note.append(f"graph database not readable ({type(error).__name__})")
        if not from_db and EXPORT_URL:
            try:
                files = fetch_export()
            except (urllib.error.URLError, TimeoutError, OSError, ValueError, tarfile.TarError) as error:
                note.append(f"private export not available ({type(error).__name__})")
        if from_db:
            pass
        elif files:
            nodes, edges = read_graphml(files["graph_chunk_entity_relation.graphml"])
        else:
            raise ValueError(NO_SOURCE)
        pairs_list = [(e["s"], e["t"]) for e in edges]
        fresh = rules.proposals(nodes, pairs_list)
        if files.get("kv_store_doc_status.json"):
            doc_status = json.loads(files["kv_store_doc_status.json"].read_text(encoding="utf-8"))
        papers = rules.paper_quality(nodes, pairs_list, doc_status)
        degree = Counter(x for pair in pairs_list for x in pair)
        with _db_lock, db() as con:
            store_proposals(con, run_id, fresh, nodes, {frozenset(p) for p in pairs_list})
            con.execute("DELETE FROM papers")
            con.executemany("INSERT INTO papers VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            [(run_id, p["file"], p["status"], p["chunks"], p["entities"], p["people"], p["clutter_share"],
                              p["unlinked"], p["labels"], p["flag"], p["error"]) for p in papers])
        types = Counter((n["entity_type"] or "unknown").lower() for n in nodes.values())
        stats = {"entities": len(nodes), "relations": len(edges), "papers": len(papers),
                 "papers_flagged": sum(1 for p in papers if p["flag"]),
                 "clutter_share": round(sum(v for k, v in types.items() if k in rules.BIBLIO) / max(len(nodes), 1), 3),
                 "unlinked": sum(1 for n in nodes if degree[n] == 0),
                 "duplicate_groups": sum(1 for p in fresh if p["kind"] == "merge" and p["confidence"] == "high"),
                 "types": types.most_common(14)}
        stats["source"] = "graph database" if from_db else "file export"
        passages = load_passages_postgres if from_db else (lambda wanted: load_passages(files.get("kv_store_text_chunks.json"), wanted))
        stats["agent"] = agent_stage(run_id, nodes, edges, passages, note)
    except Exception as error:      # noqa: BLE001 - the service must survive any failed run and say why
        status = "failed"
        note.append(f"{type(error).__name__}: {error}"[:300])
    with _db_lock, db() as con:
        con.execute("UPDATE runs SET finished=?, status=?, note=?, stats=? WHERE id=?",
                    (now(), status, "; ".join(note), json.dumps(stats), run_id))


def start_job(kind: str, target, *args) -> bool:
    with _job_lock:
        if _job["running"]:
            return False
        _job.update(running=kind, note="", since=now())

    def work():
        try:
            target(*args)
        finally:
            with _job_lock:
                _job.update(running=None, since=None)

    threading.Thread(target=work, daemon=True).start()
    return True


def nightly_loop() -> None:
    while True:
        time.sleep(300)
        today = time.strftime("%Y-%m-%d", time.gmtime())
        if time.gmtime().tm_hour != HOUR:
            continue
        with _db_lock, db() as con:
            ran = con.execute("SELECT 1 FROM runs WHERE trigger='nightly' AND substr(started,1,10)=?", (today,)).fetchone()
        if not ran:
            start_job("audit", run_audit, "nightly")


# ---------------------------------------------------------------- applying ticked rows
def entity_exists(name: str) -> bool | None:
    status, body = lightrag("GET", "/graph/entity/exists", query={"name": name}, timeout=60)
    if status != 200 or not isinstance(body, dict):
        return None
    return bool(body.get("exists"))


def perform(row) -> tuple[bool | None, str]:
    """One change in LightRAG. (True, what happened) | (False, why not) | (None, service refused: stop everything)."""
    kind, a, b = row["kind"], row["a"].strip(), row["b"].strip()
    if not a or (kind != "remove" and not b):
        return False, "a required cell is empty"
    if kind == "merge":
        sources = []
        for s in [x.strip() for x in b.split(SEP) if x.strip() and x.strip() != a]:
            found = entity_exists(s)
            if found is None:
                return None, "LightRAG did not answer"
            if found:
                sources.append(s)
        if not sources:
            return False, "none of the names to merge is in the graph any more"
        status, body = lightrag("POST", "/graph/entities/merge", {"entities_to_change": sources, "entity_to_change_into": a})
        done = f"merged {len(sources)} name(s) into '{a}'"
    elif kind == "remove":
        status, body = lightrag("DELETE", "/graph/entity/delete", {"entity_name": a})
        done = f"removed entity '{a}'"
    elif kind == "remove_relation":
        status, body = lightrag("DELETE", "/graph/relation/delete", {"source_entity": a, "target_entity": b})
        done = f"removed the relation between '{a}' and '{b}'"
    elif kind == "connect":
        if not row["description"].strip():
            return False, "a new connection needs a description"
        for name in (a, b):
            found = entity_exists(name)
            if found is None:
                return None, "LightRAG did not answer"
            if not found:
                return False, f"'{name}' is not an entity in the graph"
        status, body = lightrag("POST", "/graph/relation/create", {"source_entity": a, "target_entity": b, "relation_data": {
            "description": row["description"].strip(), "keywords": row["keywords"].strip() or "related", "weight": 1.0}})
        done = f"connected '{a}' and '{b}'"
    else:
        return False, "unknown kind of change"
    if status == 200:
        return True, done
    if status in (0, 401, 403) or "busy" in str(body).lower():
        return None, f"LightRAG refused or is busy (status {status})"
    return False, f"LightRAG answered {status}: {str(body)[:160]}"


def apply_rows(ids: list[int], who: str) -> None:
    busy = graph_busy()
    if busy is not False:
        _job["note"] = ("LightRAG is reading a paper right now; nothing was changed. Try again when the queue is idle."
                        if busy else "LightRAG did not answer; nothing was changed.")
        return
    done = failed = 0
    for n, pid in enumerate(ids, 1):
        with _db_lock, db() as con:
            row = con.execute("SELECT * FROM proposals WHERE id=? AND status='open'", (pid,)).fetchone()
        if row is None:
            continue
        ok, detail = perform(row)
        if ok is None:
            _job["note"] = f"Stopped after {done} change(s): {detail}. The remaining rows are untouched."
            return
        with _db_lock, db() as con:
            con.execute("UPDATE proposals SET status=?, result=?, apply=0, updated=? WHERE id=?",
                        ("applied" if ok else "failed", detail, now(), pid))
            con.execute("INSERT INTO changes (at, who, proposal_id, kind, a, b, ok, detail) VALUES (?,?,?,?,?,?,?,?)",
                        (now(), who, pid, row["kind"], row["a"], row["b"], int(ok), detail))
        done += ok
        failed += not ok
        _job["note"] = f"Applying: {n} of {len(ids)} done"
    _job["note"] = f"Applied {done} change(s); {failed} could not be applied (see the row's result)."


# ---------------------------------------------------------------- web
PAGE = (HERE / "audit.html").read_bytes() if (HERE / "audit.html").exists() else b"<h1>MeatCODE KG audit</h1>"
CSV_COLUMNS = ["id", "apply", "kind", "a", "b", "keywords", "description", "confidence", "source", "reason",
               "agent_note", "paper", "status", "result"]


def signed_in(handler) -> str | None:
    user, password = os.environ.get("AUDIT_USER", ""), os.environ.get("AUDIT_PASSWORD", "")
    header = handler.headers.get("Authorization") or ""
    ip = (handler.headers.get("X-Forwarded-For") or handler.client_address[0]).split(",")[0].strip()
    recent = [t for t in _fails.get(ip, []) if time.time() - t < 900]
    if not user or len(password) < 6 or not header.startswith("Basic ") or len(recent) >= 10:
        return None
    try:
        given_user, _, given_password = base64.b64decode(header[6:]).decode().partition(":")
    except (ValueError, UnicodeDecodeError):
        return None
    ok = hmac.compare_digest(given_user.encode(), user.encode()) & hmac.compare_digest(given_password.encode(), password.encode())
    if not ok:
        _fails[ip] = recent + [time.time()]
        return None
    return given_user


def proposal_rows(status: str = "open") -> list[dict]:
    with _db_lock, db() as con:
        rows = con.execute("SELECT * FROM proposals WHERE status=? ORDER BY (confidence='high') DESC, weight DESC, id"
                           if status != "all" else "SELECT * FROM proposals ORDER BY updated DESC",
                           (status,) if status != "all" else ()).fetchall()
    return [dict(r) for r in rows]


def state() -> dict:
    with _db_lock, db() as con:
        last = con.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        good = con.execute("SELECT * FROM runs WHERE status='finished' ORDER BY id DESC LIMIT 14").fetchall()
        counts = {f"{r[0]}:{r[1]}": r[2] for r in con.execute(
            "SELECT kind, status, count(*) FROM proposals GROUP BY kind, status")}
        ticked = con.execute("SELECT count(*) FROM proposals WHERE status='open' AND apply=1").fetchone()[0]
        spot = {r[0]: r[1] for r in con.execute("SELECT verdict, count(*) FROM spotchecks GROUP BY verdict")}

    def run(r):
        return {"id": r["id"], "started": r["started"], "finished": r["finished"], "status": r["status"],
                "trigger": r["trigger"], "note": r["note"], "stats": json.loads(r["stats"] or "{}")} if r else None
    return {"last_run": run(last), "history": [run(r) for r in good], "counts": counts, "ticked": ticked,
            "spotchecks": spot, "job": dict(_job), "agent": agent.available(), "nightly_hour_utc": HOUR,
            "source": "graph database" if KG_DB else "private export" if EXPORT_URL else "not configured"}


class Handler(BaseHTTPRequestHandler):
    server_version = "kg-audit"

    def log_message(self, fmt, *args):      # path only; never headers or bodies
        sys.stderr.write("[kg-audit] %s %s\n" % (self.command, self.path.split("?")[0]))

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, body) -> None:
        self._send(code, json.dumps(body, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 20 * 1024 * 1024:
            raise ValueError("too large")
        return self.rfile.read(length) if length else b""

    def _user(self) -> str | None:
        user = signed_in(self)
        if user is None:
            self._send(401, b"Sign in required.", "text/plain; charset=utf-8",
                       {"WWW-Authenticate": 'Basic realm="MeatCODE knowledge-graph audit", charset="UTF-8"'})
        return user

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(url.query)
        if url.path == "/health":
            return self._json(200, {"status": "ok"})
        if self._user() is None:
            return
        if url.path == "/":
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if url.path == "/api/state":
            return self._json(200, state())
        if url.path == "/api/proposals":
            return self._json(200, {"rows": proposal_rows(query.get("status", ["open"])[0])})
        if url.path == "/api/proposals.csv":
            out = io.StringIO()
            writer = csv.DictWriter(out, fieldnames=CSV_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            for r in proposal_rows("open"):
                r["apply"] = "yes" if r["apply"] else ""
                writer.writerow(r)
            return self._send(200, out.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8",
                              {"Content-Disposition": 'attachment; filename="kg-audit-proposals.csv"'})
        with _db_lock, db() as con:
            if url.path == "/api/papers":
                return self._json(200, {"rows": [dict(r) for r in con.execute(
                    "SELECT * FROM papers ORDER BY (flag='') ASC, entities DESC")]})
            if url.path == "/api/spotchecks":
                return self._json(200, {"rows": [dict(r) for r in con.execute(
                    "SELECT * FROM spotchecks ORDER BY (verdict='supported') ASC, at DESC LIMIT 500")]})
            if url.path == "/api/changes":
                return self._json(200, {"rows": [dict(r) for r in con.execute(
                    "SELECT * FROM changes ORDER BY id DESC LIMIT 500")]})
        self._json(404, {"error": "not found"})

    def do_POST(self):
        user = self._user()
        if user is None:
            return
        url = urllib.parse.urlparse(self.path)
        try:
            raw = self._body()
            body = json.loads(raw or b"{}") if url.path != "/api/proposals.csv" else {}
        except ValueError:
            return self._json(400, {"error": "unreadable request"})
        if url.path == "/api/run":
            started = start_job("audit", run_audit, f"by {user}")
            return self._json(200 if started else 409, {"started": started, "busy_with": _job["running"]})
        if url.path == "/api/proposal":
            return self._edit(body)
        if url.path == "/api/proposal/new":
            return self._new(body)
        if url.path == "/api/tick":
            return self._tick(body)
        if url.path == "/api/dismiss":
            ids = [int(i) for i in body.get("ids", [])][:5000]
            with _db_lock, db() as con:
                con.executemany("UPDATE proposals SET status='dismissed', apply=0, result=?, updated=? WHERE id=? AND status='open'",
                                [(f"dismissed by {user}", now(), i) for i in ids])
            return self._json(200, {"dismissed": len(ids)})
        if url.path == "/api/apply":
            with _db_lock, db() as con:
                ids = [r[0] for r in con.execute(
                    "SELECT id FROM proposals WHERE status='open' AND apply=1 ORDER BY (kind='merge') DESC, id")]
            if body.get("confirm") != "apply" or not ids:
                return self._json(400, {"error": "nothing ticked, or the confirmation is missing"})
            started = start_job("apply", apply_rows, ids, user)
            return self._json(200 if started else 409, {"started": started, "rows": len(ids), "busy_with": _job["running"]})
        if url.path == "/api/proposals.csv":
            return self._upload(raw)
        self._json(404, {"error": "not found"})

    def _edit(self, body: dict) -> None:
        field, value = body.get("field"), body.get("value")
        if field not in EDITABLE:
            return self._json(400, {"error": "that cell cannot be edited"})
        value = (1 if value in (1, True, "yes", "1") else 0) if field == "apply" else str(value or "").strip()[:2000]
        with _db_lock, db() as con:
            row = con.execute("SELECT * FROM proposals WHERE id=? AND status='open'", (int(body.get("id", 0)),)).fetchone()
            if row is None:
                return self._json(404, {"error": "row not found or already closed"})
            if field == "apply":
                con.execute("UPDATE proposals SET apply=?, updated=? WHERE id=?", (value, now(), row["id"]))
            else:
                changed = dict(row, **{field: value})
                key = rules.proposal_key(row["kind"], changed["a"], changed["b"])
                if con.execute("SELECT 1 FROM proposals WHERE key=? AND id<>?", (key, row["id"])).fetchone():
                    return self._json(409, {"error": "another row already proposes exactly this"})
                con.execute(f"UPDATE proposals SET {field}=?, key=?, edited=1, updated=? WHERE id=?",
                            (value, key, now(), row["id"]))
        self._json(200, {"ok": True})

    def _new(self, body: dict) -> None:
        kind = body.get("kind")
        a, b = str(body.get("a") or "").strip(), str(body.get("b") or "").strip()
        if kind not in KINDS or not a or (kind != "remove" and not b):
            return self._json(400, {"error": "choose a kind and fill the name cells"})
        key = rules.proposal_key(kind, a, b)
        with _db_lock, db() as con:
            if con.execute("SELECT 1 FROM proposals WHERE key=? AND status='open'", (key,)).fetchone():
                return self._json(409, {"error": "an open row already proposes exactly this"})
            con.execute("DELETE FROM proposals WHERE key=?", (key,))
            con.execute("INSERT INTO proposals (key, origin, run_id, kind, source, confidence, apply, a, b, keywords,"
                        " description, reason, status, edited, updated) VALUES (?,?,0,?,'person','review',0,?,?,?,?,?,'open',1,?)",
                        (key, key, kind, a, b, str(body.get("keywords") or "")[:200], str(body.get("description") or "")[:2000],
                         "added by hand", now()))
        self._json(200, {"ok": True})

    def _tick(self, body: dict) -> None:
        value = 1 if body.get("value") else 0
        ids = [int(i) for i in body.get("ids", [])][:20000]
        with _db_lock, db() as con:
            con.executemany("UPDATE proposals SET apply=?, updated=? WHERE id=? AND status='open'",
                            [(value, now(), i) for i in ids])
        self._json(200, {"ok": True, "rows": len(ids)})

    def _upload(self, raw: bytes) -> None:
        """An edited copy of the downloaded table. Rows are matched by id; only editable cells are taken."""
        try:
            rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        except (UnicodeDecodeError, csv.Error):
            return self._json(400, {"error": "the file is not a readable CSV"})
        changed = 0
        with _db_lock, db() as con:
            for r in rows:
                try:
                    old = con.execute("SELECT * FROM proposals WHERE id=? AND status='open'", (int(r.get("id") or 0),)).fetchone()
                except ValueError:
                    continue
                if old is None:
                    continue
                new = {f: (r.get(f) if r.get(f) is not None else old[f]) for f in ("a", "b", "keywords", "description")}
                new = {f: str(v).strip()[:2000] for f, v in new.items()}
                tick = 1 if str(r.get("apply") or "").strip().lower() in ("yes", "1", "true", "x") else 0
                edited = any(new[f] != (old[f] or "").strip() for f in new)
                if not edited and tick == old["apply"]:
                    continue
                key = rules.proposal_key(old["kind"], new["a"], new["b"])
                if edited and con.execute("SELECT 1 FROM proposals WHERE key=? AND id<>?", (key, old["id"])).fetchone():
                    continue
                con.execute("UPDATE proposals SET apply=?, a=?, b=?, keywords=?, description=?, key=?, edited=?, updated=?"
                            " WHERE id=?", (tick, new["a"], new["b"], new["keywords"], new["description"], key,
                                            1 if edited else old["edited"], now(), old["id"]))
                changed += 1
        self._json(200, {"rows_changed": changed})


def main() -> None:
    for name in ("AUDIT_USER", "AUDIT_PASSWORD", "LIGHTRAG_URL", "LIGHTRAG_API_KEY"):
        if not os.environ.get(name):
            sys.exit(f"FATAL: {name} is required")
    if len(os.environ["AUDIT_PASSWORD"]) < 6 or len(os.environ["LIGHTRAG_API_KEY"]) < 32:
        sys.exit("FATAL: AUDIT_PASSWORD needs 6+ characters and LIGHTRAG_API_KEY 32+")
    if FILES_DB:
        # A new or empty disk gets audit.sqlite back from Neon BEFORE anything opens it (a fresh empty database
        # created first would never be replaced, and would then be copied over the real one).
        while not MIRROR.ready_event.is_set():
            MIRROR.step()
            if not MIRROR.ready_event.is_set():
                print("[kg-audit] waiting for Neon to rebuild the disk; retrying in 30 s", flush=True)
                time.sleep(30)
        threading.Thread(target=MIRROR.run_forever, kwargs={"interval": 60}, name="disk-mirror", daemon=True).start()
    else:
        print("[kg-audit] WARNING: KG_FILES_DATABASE_URL is not set: proposals and the change log exist only on this disk", flush=True)
    init_db()
    threading.Thread(target=nightly_loop, daemon=True).start()
    port = int(os.environ.get("PORT", "10000"))
    print(f"[kg-audit] listening on {port}; nightly audit at {HOUR:02d}:00 UTC; agent {'on' if agent.available() else 'off'}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
