#!/usr/bin/env python3
# Last updated: 2026-12-20 00:08 UTC · Claude (Sonnet 5.5, advisory 2 fork) · NEW: builds and checks the frozen paper list of the benchmark cell "classic-partial" (decisions D29, D35)
"""The frozen paper list behind the benchmark cell `classic-partial`.

WHAT IT BUILDS. The knowledge graph holds 233 papers that the intake ledger maps to a DOI (Neon branch kg-lightrag, table
knowledge_graph.pdf_source, graph_status = 'in_graph'). The classic database (`sources`, branch dev) holds 172 of them. The cell
answers from those 172, picked by this list and not by the relevance gate. The other 61 (intake uploads whose open-access status
is unchecked, open item 2) are recorded as `excluded` so that a run can check, afterwards, that no answer used them.

WHAT IT STORES. One row per graph paper in benchmark.corpus_manifest (migration 0054) on the DEV database, plus a hash over the
included rows (benchmark.corpus_manifest_summary.manifest_sha256) that every benchmark report carries. The data lives only in
the database: this file is code, it holds no DOI and no id, and it never prints one.

COMMANDS (all read-only unless apply --apply):
  plan            counts of what the manifest would hold; no write                     python3 pipeline/benchmark_corpus.py plan
  apply           apply migration 0054 if needed, then write the manifest (once)       ... apply --apply
  verify          compare the stored manifest with a fresh computation (counts + hash)
  flag-excluded   read a run's answers.jsonl and list, per answer, the sources that belong to the excluded papers
                  (counts and trace ids only):  ... flag-excluded --answers data/benchmark/runs/<run>/answers.jsonl

SAFETY. Dev only: the database address comes from .env.dev (DATABASE_URL), never from .env. The graph database address comes
from the environment variable KG_NEON_DATABASE_URL, or, when that is unset, from `neonctl connection-string` (this Mac is signed
in). Neither address is printed. A frozen corpus is never rewritten: `apply` stops if the corpus already has rows, unless
--refreeze is given.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS_ID = "classic-partial"
NEON_PROJECT = "holy-mode-78356834"          # the "GFI database" project (an id, not a secret)
EXCLUSION_REASON = "not in the classic database; open-access status unchecked (open item 2)"
MIGRATION = ROOT / "db" / "migrations" / "0054_benchmark_corpus_manifest.sql"
_DOI_PREFIX = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.I)


# ---- pure functions (tested without a database) ------------------------------------------------------------------------
def normalise_doi(doi):
    """Lower case, trimmed, without a resolver prefix; None for an empty value."""
    if not doi:
        return None
    d = _DOI_PREFIX.sub("", str(doi).strip()).strip().lower()
    return d or None


def graph_file_hash(doi):
    """The knowledge graph names a document "doi-" + the first 20 hex characters of SHA-256 of the DOI."""
    return hashlib.sha256(doi.encode("utf-8")).hexdigest()[:20]


def sha256_text(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def build_rows(graph_dois, sources, pdfs, corpus_id=CORPUS_ID):
    """graph_dois: DOIs in the graph. sources: [(id, doi)]. pdfs: {source_id: (pdf_sha256, full_text)}.
    Returns the manifest rows (dicts), the included ones first. A DOI that matches more than one `sources` row is an error
    (the choice of row would not be reproducible)."""
    by_doi = {}
    for sid, doi in sources:
        d = normalise_doi(doi)
        if d:
            by_doi.setdefault(d, []).append(sid)
    rows, seen = [], set()
    for raw in graph_dois:
        d = normalise_doi(raw)
        if not d or d in seen:
            continue
        seen.add(d)
        ids = by_doi.get(d, [])
        if len(ids) > 1:
            raise ValueError("one graph paper matches %d rows of `sources`; resolve it before freezing" % len(ids))
        if ids:
            pdf_sha, text = pdfs.get(ids[0], (None, None))
            rows.append(dict(corpus_id=corpus_id, doi=d, source_id=ids[0], graph_file_hash=graph_file_hash(d), in_graph=True,
                             excluded=False, exclusion_reason=None, pdf_sha256=pdf_sha or None,
                             text_sha256=sha256_text(text) if text else None))
        else:
            rows.append(dict(corpus_id=corpus_id, doi=d, source_id=None, graph_file_hash=graph_file_hash(d), in_graph=True,
                             excluded=True, exclusion_reason=EXCLUSION_REASON, pdf_sha256=None, text_sha256=None))
    return sorted(rows, key=lambda r: (r["excluded"], r["source_id"] if r["source_id"] is not None else 0, r["doi"]))


def manifest_sha256(rows):
    """Same value as benchmark.corpus_manifest_summary.manifest_sha256: SHA-256 of 'id:pdf:text' joined with commas over the
    included rows ordered by source id; None when nothing is included."""
    inc = sorted((r for r in rows if not r["excluded"]), key=lambda r: r["source_id"])
    if not inc:
        return None
    text = ",".join("%s:%s:%s" % (r["source_id"], r.get("pdf_sha256") or "", r.get("text_sha256") or "") for r in inc)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def summary(rows):
    return dict(included=sum(1 for r in rows if not r["excluded"]), excluded=sum(1 for r in rows if r["excluded"]),
                with_pdf=sum(1 for r in rows if not r["excluded"] and r["pdf_sha256"]),
                manifest_sha256=manifest_sha256(rows))


def flag_excluded(answers, excluded_dois, excluded_hashes):
    """answers: parsed answers.jsonl rows. For each answer, how many of its sources are an excluded paper (matched by DOI or by the
    graph's file hash inside a url or title). Returns [(trace_id, cell, repetition, n)] for the answers with n > 0."""
    out = []
    for a in answers:
        n = 0
        for s in a.get("sources") or []:
            doi = normalise_doi(s.get("doi")) or ""
            blob = ((s.get("url") or "") + " " + (s.get("title") or "")).lower()
            if doi in excluded_dois or any(h in blob for h in excluded_hashes):
                n += 1
        if n:
            out.append((a.get("trace_id"), a.get("cell_id") or a.get("cell"), a.get("repetition", 1), n))
    return out


# ---- database access ---------------------------------------------------------------------------------------------------
def _env_file(name):
    values = {}
    p = ROOT / name
    if not p.is_file():
        raise SystemExit("%s is missing: this tool reads the dev database address from it." % name)
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip().strip("\"'")
    return values


def dev_dsn():
    dsn = _env_file(".env.dev").get("DATABASE_URL")
    if not dsn:
        raise SystemExit(".env.dev has no DATABASE_URL.")
    return dsn


def kg_dsn(project=NEON_PROJECT):
    dsn = os.environ.get("KG_NEON_DATABASE_URL")
    if dsn:
        return dsn
    try:
        out = subprocess.run(["neonctl", "connection-string", "kg-lightrag", "--project-id", project, "--database-name", "neondb"],
                             capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        raise SystemExit("No graph database address: set KG_NEON_DATABASE_URL, or sign in with neonctl on this Mac.")
    lines = out.stdout.strip().splitlines()
    if out.returncode != 0 or not lines:
        raise SystemExit("neonctl could not give the graph database address (is it signed in?).")
    return lines[-1].strip()


def read_inputs():
    """-> (graph_dois, sources [(id, doi)], pdfs {id: (sha256, full_text)}). Read-only sessions."""
    import psycopg2
    kg = psycopg2.connect(kg_dsn(), connect_timeout=30)
    kg.set_session(readonly=True, autocommit=True)
    dv = psycopg2.connect(dev_dsn(), connect_timeout=30)
    dv.set_session(readonly=True, autocommit=True)
    try:
        c = kg.cursor()
        c.execute("SELECT doi FROM knowledge_graph.pdf_source WHERE graph_status = 'in_graph' AND doi IS NOT NULL")
        graph = [r[0] for r in c.fetchall()]
        d = dv.cursor()
        d.execute("SELECT id, doi FROM sources WHERE doi IS NOT NULL")
        sources = d.fetchall()
        wanted = {normalise_doi(g) for g in graph}
        ids = [i for i, doi in sources if normalise_doi(doi) in wanted]
        d.execute("SELECT source_id, sha256, full_text FROM source_pdfs WHERE source_id = ANY(%s)", (ids,))
        pdfs = {sid: (sha, text) for sid, sha, text in d.fetchall()}
        return graph, sources, pdfs
    finally:
        kg.close()
        dv.close()


def stored_rows(cur, corpus_id=CORPUS_ID):
    cur.execute("SELECT doi, source_id, excluded, pdf_sha256, text_sha256 FROM benchmark.corpus_manifest WHERE corpus_id = %s", (corpus_id,))
    return cur.fetchall()


def apply_manifest(rows, refreeze=False):
    import psycopg2
    conn = psycopg2.connect(dev_dsn(), connect_timeout=30)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(MIGRATION.read_text(encoding="utf-8"))                 # idempotent
            have = stored_rows(cur)
            if have and not refreeze:
                raise SystemExit("The corpus %s already has %d rows: it is frozen. Use --refreeze to replace it." % (CORPUS_ID, len(have)))
            if have:
                cur.execute("DELETE FROM benchmark.corpus_manifest WHERE corpus_id = %s", (CORPUS_ID,))
            for r in rows:
                cur.execute("""INSERT INTO benchmark.corpus_manifest (corpus_id, doi, source_id, graph_file_hash, in_graph, excluded,
                               exclusion_reason, pdf_sha256, text_sha256) VALUES (%(corpus_id)s, %(doi)s, %(source_id)s,
                               %(graph_file_hash)s, %(in_graph)s, %(excluded)s, %(exclusion_reason)s, %(pdf_sha256)s, %(text_sha256)s)""", r)
            cur.execute("SELECT included, excluded, manifest_sha256 FROM benchmark.corpus_manifest_summary WHERE corpus_id = %s", (CORPUS_ID,))
            got = cur.fetchone()
            want = summary(rows)
            if got != (want["included"], want["excluded"], want["manifest_sha256"]):
                raise SystemExit("The stored summary does not match the computed one; nothing was written.")      # the with-block rolls back
        return got
    finally:
        conn.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["plan", "apply", "verify", "flag-excluded"])
    ap.add_argument("--apply", action="store_true", help="needed for apply: without it nothing is written")
    ap.add_argument("--refreeze", action="store_true", help="replace an existing frozen manifest")
    ap.add_argument("--answers", help="answers.jsonl of a run (flag-excluded)")
    args = ap.parse_args(argv)

    if args.command == "flag-excluded":
        import psycopg2
        if not args.answers:
            raise SystemExit("--answers is required")
        conn = psycopg2.connect(dev_dsn(), connect_timeout=30)
        conn.set_session(readonly=True, autocommit=True)
        cur = conn.cursor()
        cur.execute("SELECT doi, graph_file_hash FROM benchmark.corpus_manifest WHERE corpus_id = %s AND excluded", (CORPUS_ID,))
        ex = cur.fetchall()
        conn.close()
        answers = [json.loads(l) for l in Path(args.answers).read_text(encoding="utf-8").splitlines() if l.strip()]
        hits = flag_excluded(answers, {d for d, _ in ex}, {h for _, h in ex})
        print("%d of %d answers have a source that belongs to the %d excluded papers" % (len(hits), len(answers), len(ex)))
        for trace, cell, rep, n in hits:
            print("  %s  %s  repetition %s  %d source(s)" % (trace, cell, rep, n))
        return 0

    graph, sources, pdfs = read_inputs()
    rows = build_rows(graph, sources, pdfs)
    s = summary(rows)
    print("graph papers %d · included %d (with a stored PDF %d) · excluded %d · manifest sha256 %s" % (
        len(rows), s["included"], s["with_pdf"], s["excluded"], (s["manifest_sha256"] or "-")[:16]))
    if args.command == "plan":
        return 0
    if args.command == "verify":
        import psycopg2
        conn = psycopg2.connect(dev_dsn(), connect_timeout=30)
        conn.set_session(readonly=True, autocommit=True)
        cur = conn.cursor()
        cur.execute("SELECT included, excluded, manifest_sha256 FROM benchmark.corpus_manifest_summary WHERE corpus_id = %s", (CORPUS_ID,))
        got = cur.fetchone()
        conn.close()
        same = got == (s["included"], s["excluded"], s["manifest_sha256"])
        print("stored: %s · %s" % (("%d included, %d excluded, %s" % (got[0], got[1], (got[2] or "-")[:16])) if got else "nothing",
                                   "MATCHES a fresh computation" if same else "DIFFERS from a fresh computation"))
        return 0 if same else 1
    if not args.apply:
        print("Dry run: nothing written. Add --apply to write the manifest to the DEV database.")
        return 0
    got = apply_manifest(rows, refreeze=args.refreeze)
    print("written to the dev database: %d included, %d excluded, manifest sha256 %s" % (got[0], got[1], got[2][:16]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
