#!/usr/bin/env python3
# Last updated: 2026-12-03 UTC · Claude (Fable 5.2, graph audit session) · rule checks of the knowledge graph: duplicate names, non-entities, per-paper quality. Same rules as data/kg-cleanup/kg_cleanup.py (tested there on the live graph), returned as proposals for the audit service.
"""Deterministic checks. No network, no model. Input: nodes {name: {entity_type, description, file_path, source_id}}
and edges [(source, target)]. Output: proposal dicts {kind, a, b, confidence, apply, reason} and per-paper numbers.

Isomers ((E)/(Z), cis/trans, D/L, R/S) are never merged; an abbreviation used for two different full names is
left for a person; people, cited works, organisations and places are not merged at all.
"""
import re
from collections import Counter, defaultdict

SEP = " | "
BIBLIO = {"person", "content", "organization", "location", "event"}
STEREO = re.compile(r"^(?:[EZRSDLezrsdl+\-±]|[EZ],[EZ]|cis|trans|dl|rs|\d+[EZRS]?(?:,\d+[EZRS]?)*)$", re.I)
QUALIFIER = {"concept", "book", "method", "journal", "software", "database", "company", "study"}


# ---------------------------------------------------------------- name rules
def split_paren(name):
    """'Soy Protein Isolate (SPI)' -> ('Soy Protein Isolate', 'SPI'); None when there is no trailing bracket."""
    m = re.match(r"^(.*\S)\s*\(([^()]{1,80})\)$", name)
    if not m or not m.group(1).strip():
        return None
    return m.group(1).strip(), m.group(2).strip()


def has_stereo(name):
    return any(STEREO.match(p.strip()) for p in re.findall(r"\(([^()]*)\)", name))


def fold(name):
    """Same thing written differently: case, hyphen/slash/space, final lowercase plural 's'."""
    text = name.casefold().replace("’", "'")
    text = re.sub(r"[\-‐‑–—/_]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    words = text.split(" ")
    last = words[-1]
    if (name.rstrip(" .").endswith("s") and len(last) > 3 and last.isalpha()
            and not last.endswith(("ss", "us", "is", "ous", "ies"))):
        words[-1] = last[:-1]
    return " ".join(words)


def loose(name):
    """Looser key, used only to decide whether two FULL names are the same wording."""
    words = re.findall(r"[a-z]+", fold(name).replace("isation", "ization").replace("ised", "ized"))
    words = [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")) else w for w in words]
    return " ".join(w for w in words if w not in {"the", "of", "in", "a", "an", "and", "for"})


def is_abbreviation(short, long):
    """True when `short` plausibly abbreviates `long` (letters appear in order, same first letter)."""
    s = re.sub(r"[^a-z]", "", short.casefold())
    if s.endswith("s") and len(s) > 2 and short.rstrip().endswith("s"):
        s = s[:-1]
    l = re.sub(r"[^a-z]", "", long.casefold())
    if not (2 <= len(s) <= 12) or len(s) >= len(l) or s[0] != l[0]:
        return False
    pos = 0
    for ch in s:
        pos = l.find(ch, pos)
        if pos < 0:
            return False
        pos += 1
    return True


def words_in(long, description):
    """Share of the long name's significant words that the description mentions."""
    words = [w for w in re.findall(r"[a-z]{4,}", long.casefold())]
    if not words:
        return 0.0
    desc = description.casefold()
    return sum(1 for w in words if w[:6] in desc) / len(words)


TABLE_LABEL = re.compile(r"^(?:supplementary\s+)?(?:table|figure|fig|scheme|equation|eq|appendix)\.?\s*s?[\- ]?\d+[a-z]?$", re.I)
EMBEDDED_LABEL = re.compile(r"\((?:table|figure|fig)\.?\s*s?[\- ]?\d+[a-z]?\)$", re.I)
SAMPLE_CODE = re.compile(r"^[A-Z]{1,3}[ \-]?\d{1,2}$")
BARE_VALUE = re.compile(r"^[<>~≤≥]?\s*\d+(?:[.,]\d+)?\s*(?:°\s?c|%|min|h|hours?|days?|weeks?|months?|mm|µm|nm|kda|mpa|rpm|g|mg|ml|l)$", re.I)
PIPELINE_TOOLS = {"grobid"}
BIOLOGY_PREFIXES = {"CD", "FGF", "IGF", "SOX", "PAX", "OCT", "IL", "TGF", "BMP", "MYF", "HSP", "P", "RPL", "CDK"}


def code_prefix(name):
    m = re.match(r"^([A-Z]{1,3})[ \-]?\d{1,2}$", name.strip())
    return m.group(1) if m else None


def build_plans(nodes, edges):
    degree = Counter()
    for s, t in edges:
        degree[s] += 1
        degree[t] += 1
    kind = lambda n: (nodes[n].get("entity_type") or "").lower()
    desc = lambda n: nodes[n].get("description") or ""

    # ---- removals
    removals = []
    series = Counter(code_prefix(n) for n in nodes if code_prefix(n))
    for n in nodes:
        low = n.strip().casefold()
        if TABLE_LABEL.match(n.strip()) or EMBEDDED_LABEL.search(n.strip()):
            removals.append(("yes", n, "table / figure label, not a scientific entity"))
        elif low in PIPELINE_TOOLS:
            removals.append(("yes", n, "software used to prepare the text, not part of the science"))
        elif BARE_VALUE.match(n.strip()):
            removals.append(("", n, "bare value; meaning depends on the paper"))
        elif (kind(n) not in BIBLIO and SAMPLE_CODE.match(n.strip()) and series[code_prefix(n)] >= 3
              and code_prefix(n) not in BIOLOGY_PREFIXES):
            removals.append(("", n, "looks like a sample / factor code from one paper"))
        elif kind(n) not in BIBLIO and len(n.strip()) <= 2 and low not in {"ph", "aw"}:
            removals.append(("", n, "one- or two-letter name; meaning depends on the paper"))
    removed = {n for a, n, _ in removals if a == "yes"}

    # ---- merges: only scientific entities, never isomer-specific names across spellings
    pool = [n for n in nodes if kind(n) not in BIBLIO and n not in removed]
    parent = {n: n for n in pool}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    reasons = defaultdict(set)

    def link(a, b, why):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
        reasons[frozenset((a, b))].add(why)

    review = []          # (name_a, name_b, why)
    by_fold = defaultdict(list)
    for n in pool:
        by_fold[fold(n)].append(n)
    for key, group in by_fold.items():
        if len(group) < 2:
            continue
        if len(key.replace(" ", "")) <= 3:
            for other in group[1:]:
                review.append((group[0], other, "same letters, very short name: could be different things"))
            continue
        for other in group[1:]:
            link(group[0], other, "same name (case / hyphen / plural)")

    def long_short(name):
        parts = split_paren(name)
        if not parts or has_stereo(name) or parts[1].casefold() in QUALIFIER:
            return None
        base, inner = parts
        if is_abbreviation(inner, base):
            return base, inner
        if is_abbreviation(base, inner):
            return inner, base
        return None

    meanings = defaultdict(set)      # abbreviation -> the different full names it is used for
    for n in pool:
        pair = long_short(n)
        if pair:
            meanings[fold(pair[1])].add(loose(pair[0]))

    for n in pool:
        parts = split_paren(n)
        if not parts or has_stereo(n):
            continue
        base, inner = parts
        if inner.casefold() in QUALIFIER:
            for other in by_fold.get(fold(base), []):
                if other != n:
                    link(n, other, f"'{inner}' is only a label")
            continue
        if is_abbreviation(inner, base):
            long, short = base, inner
        elif is_abbreviation(base, inner):
            long, short = inner, base
        else:
            for other in by_fold.get(fold(base), []):
                if other != n:
                    review.append((n, other, "same name with an extra note in brackets"))
            continue
        for other in by_fold.get(fold(long), []):
            if other != n:
                link(n, other, "full name with and without its abbreviation")
        for other in by_fold.get(fold(short), []):
            if other == n:
                continue
            other_pair = long_short(other)
            if other_pair:
                if loose(other_pair[0]) == loose(long):
                    link(n, other, "same full name and abbreviation")
                else:
                    review.append((n, other, f"'{short}' is used for two different full names"))
            elif split_paren(other):
                continue
            elif len(meanings[fold(short)]) > 1:
                review.append((n, other, f"'{short}' is used for more than one full name in the graph"))
            elif words_in(long, desc(other)) >= 0.6:
                link(n, other, f"abbreviation; its description says '{long}'")
            else:
                review.append((n, other, f"'{other}' may be the abbreviation, but its description does not say '{long}'"))

    groups = defaultdict(list)
    for n in pool:
        groups[find(n)].append(n)
    merges = []
    for members in groups.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda n: (-degree[n], len(n), n))
        keep, rest = members[0], members[1:]
        why = sorted({w for a in members for b in members if a < b for w in reasons.get(frozenset((a, b)), ())})
        merges.append({"apply": "yes", "keep_name": keep, "merge_names": SEP.join(rest),
                       "links_kept_name": degree[keep], "links_merged_names": sum(degree[r] for r in rest),
                       "types": ", ".join(sorted({kind(m) for m in members})), "reason": "; ".join(why)})
    seen = set()
    for a, b, why in review:
        if find(a) == find(b) or frozenset((a, b)) in seen:
            continue
        seen.add(frozenset((a, b)))
        keep, other = sorted((a, b), key=lambda n: (-degree[n], len(n), n))
        merges.append({"apply": "", "keep_name": keep, "merge_names": other,
                       "links_kept_name": degree[keep], "links_merged_names": degree[other],
                       "types": ", ".join(sorted({kind(a), kind(b)})), "reason": "CHECK: " + why})
    merges.sort(key=lambda r: (r["apply"] != "yes", -(r["links_kept_name"] + r["links_merged_names"])))
    removal_rows = [{"apply": a, "name": n, "type": kind(n), "links": degree[n], "reason": why,
                     "description": desc(n).split("<SEP>")[0][:160]} for a, n, why in removals]
    removal_rows.sort(key=lambda r: (r["apply"] != "yes", r["name"]))

    # ---- papers whose reference list ended up in the graph
    per_file = defaultdict(Counter)
    for n, props in nodes.items():
        for f in set((props.get("file_path") or "unknown").split("<SEP>")):
            per_file[f]["entities"] += 1
            if kind(n) == "person":
                per_file[f]["people"] += 1
    reingest = [{"file": f, "entities": c["entities"], "people": c["people"],
                 "share_people": f"{100 * c['people'] / c['entities']:.0f}%"}
                for f, c in per_file.items() if c["people"] >= 50 and c["people"] / c["entities"] >= 0.25]
    reingest.sort(key=lambda r: -r["people"])
    return merges, removal_rows, reingest




def proposal_key(kind, a, b=""):
    """Stable identity of a proposal across nightly runs (so a person's edits and dismissals survive)."""
    names = sorted(x.strip() for x in ([a] + (b.split(SEP) if b else [])) if x.strip())
    return kind + "::" + "||".join(names)


def proposals(nodes, edges):
    """Merge and removal proposals in the audit service's row shape."""
    merges, removals, _ = build_plans(nodes, edges)
    rows = []
    for m in merges:
        sure = m["apply"] == "yes"
        rows.append({"kind": "merge", "a": m["keep_name"], "b": m["merge_names"], "keywords": "", "description": "",
                     "confidence": "high" if sure else "review", "apply": 1 if sure else 0, "source": "rule",
                     "reason": m["reason"].replace("CHECK: ", ""), "paper": "",
                     "weight": m["links_kept_name"] + m["links_merged_names"]})
    for r in removals:
        sure = r["apply"] == "yes"
        rows.append({"kind": "remove", "a": r["name"], "b": "", "keywords": "", "description": r["description"],
                     "confidence": "high" if sure else "review", "apply": 1 if sure else 0, "source": "rule",
                     "reason": r["reason"], "paper": "", "weight": r["links"]})
    for row in rows:
        row["key"] = proposal_key(row["kind"], row["a"], row["b"])
    return rows


def paper_quality(nodes, edges, doc_status=None):
    """One row per ingested paper: size, reference clutter, unlinked entities, and a plain-language flag."""
    degree = Counter()
    for s, t in edges:
        degree[s] += 1
        degree[t] += 1
    per = defaultdict(Counter)
    for name, props in nodes.items():
        kind = (props.get("entity_type") or "").lower()
        for f in set((props.get("file_path") or "unknown_source").split("<SEP>")):
            c = per[f]
            c["entities"] += 1
            c["people"] += kind == "person"
            c["clutter"] += kind in BIBLIO
            c["unlinked"] += degree[name] == 0
            c["labels"] += bool(TABLE_LABEL.match(name.strip()))
    status = {}
    for doc in (doc_status or {}).values():
        if isinstance(doc, dict) and doc.get("file_path"):
            status[doc["file_path"]] = {"status": doc.get("status") or "", "chunks": doc.get("chunks_count") or 0,
                                        "error": (doc.get("error_msg") or "")[:200]}
    rows = []
    for f in sorted(set(per) | set(status)):
        c, st = per.get(f, Counter()), status.get(f, {})
        n = c["entities"]
        clutter = c["clutter"] / n if n else 0.0
        flags = []
        if st.get("status") and st["status"] != "processed":
            flags.append(f"not finished in LightRAG ({st['status']})")
        if st.get("status") == "processed" and n == 0:
            flags.append("processed but produced no entities")
        if c["people"] >= 50 and c["people"] / max(n, 1) >= 0.25:
            flags.append("reference list was read into the graph: re-ingest body text only")
        elif n >= 40 and clutter >= 0.35:
            flags.append("many authors / citations / places")
        if n >= 40 and c["unlinked"] / n >= 0.20:
            flags.append("many entities without any link")
        if st.get("chunks") and n / st["chunks"] < 3:
            flags.append("few entities for its length")
        rows.append({"file": f, "status": st.get("status", "unknown"), "chunks": st.get("chunks", 0), "entities": n,
                     "people": c["people"], "clutter_share": round(clutter, 3), "unlinked": c["unlinked"],
                     "labels": c["labels"], "flag": "; ".join(flags), "error": st.get("error", "")})
    rows.sort(key=lambda r: (not r["flag"], -r["entities"]))
    return rows
