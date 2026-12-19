#!/usr/bin/env python3
# Last updated: 2026-12-19 UTC · Claude (Haiku 5.5) · adds OpenAlex (every open-access location, no email needed), an exact title+year DOI match for DOI-less sources, and --no-db runs that fill the local cache from a sources export · 2026-11-30 UTC · Claude (Fable 5.2) · NEW — fetch the full-text PDF of every source and store it in Neon
"""Fetch the full-text PDF of each row in `sources` and store it in Neon, one row per source.

What it does
  1. Reads every source (id, DOI, URL) from the chosen branch(es): dev, prod or both.
  2. For each one, looks for a PDF you are allowed to hold:
       open access   OpenAlex (every open-access location it knows: publisher, PubMed Central, arXiv, repositories, with
                     each licence), Europe PMC, and Unpaywall when --email is given. A source with no DOI is matched to
                     OpenAlex only on an exact title and year, and only when that gives exactly one work.
       institutional only with --university: the publisher's own PDF, reachable because you run this from your
                     university network / VPN, plus the Elsevier and Wiley text-mining APIs when you supply their keys
  3. Checks the download really is a PDF, extracts its text when a PDF library is installed, and saves it
       - on disk     data/source_pdfs/<source id>.pdf   (cache: a re-run never downloads the same paper twice)
       - in Neon     source_pdfs (bytes + text + licence), keyed by source_id -> sources.id   (migration 0038)
  4. Writes a CSV of what happened to every source to pipeline/out/.

Safe by default
  * Without --apply nothing is downloaded and nothing is written: it only reports what is findable.
  * Production is written only with --env prod|both --apply AND an explicit confirmation.
  * A PDF is attached to a source only if that branch's row has the same id AND the same DOI.
  * It stops before a branch reaches --max-db-mb (default 950; a Neon branch on the Launch plan is capped at 1,024 MB).
  * It never signs in anywhere, never solves a challenge page and never uses unofficial mirrors. A page that is not a
    PDF is recorded as "no access" and left alone.

Institutional copies are licensed to YOU. They are stored with access_basis = 'institutional'; anything that shows
content to other people must read the view `source_pdfs_shareable` (open access only).

Examples
  python3 pipeline/fetch_source_pdfs.py --email you@university.edu                       # report only, dev
  python3 pipeline/fetch_source_pdfs.py --email you@university.edu --apply --limit 20     # first 20 into dev
  python3 pipeline/fetch_source_pdfs.py --email you@university.edu --apply --university   # + your subscriptions
  python3 pipeline/fetch_source_pdfs.py --email you@university.edu --apply --env both     # dev and prod

Connections: dev from `.env.dev`, prod from `.env` (DATABASE_URL in each), or MEATCODE_DEV_DATABASE_URL /
MEATCODE_PROD_DATABASE_URL. Values are never printed. Optional keys, read from the environment only:
UNPAYWALL_EMAIL, ELSEVIER_API_KEY (+ ELSEVIER_INSTTOKEN), WILEY_TDM_TOKEN.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

VERSION = "fetch_source_pdfs/1"
REPO = Path(__file__).resolve().parents[1]
MIGRATION = REPO / "db" / "migrations" / "0038_source_pdfs.sql"
DEFAULT_CACHE = REPO / "data" / "source_pdfs"
OUT_DIR = REPO / "pipeline" / "out"

ELSEVIER_PREFIXES = ("10.1016", "10.1006", "10.1053", "10.1054", "10.1067", "10.1078")
WILEY_PREFIXES = ("10.1002", "10.1111")
RETRY_STATUSES = (429, 502, 503, 504)
UNIVERSITY_TAG = "[with university access] "      # prefix of an attempt's detail when institutional routes were tried too
MAX_TEXT_CHARS = 2_000_000


# ─── identifiers ─────────────────────────────────────────────────────────────
def normalize_doi(doi, url=None):
    """'10.x/abc' in lower case from a DOI field or a doi.org link; '' when there is none."""
    for value in (doi, url):
        text = urllib.parse.unquote(str(value or "").strip())
        text = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", text, flags=re.I).strip()
        match = re.match(r"^(10\.\d{4,9}/\S+)$", text)
        if match:
            return match.group(1).rstrip(".,;)").lower()
    return ""


def source_identity(source):
    """What makes two `sources` rows the same paper: the DOI, or the link when there is no DOI."""
    return normalize_doi(source.get("doi"), source.get("url")) or str(source.get("url") or "").strip().lower()


def europepmc_ref(url):
    """('MED', '123') / ('PMC', 'PMC123') from a europepmc.org link, else None."""
    match = re.search(r"europepmc\.org/(?:article|abstract|articles)/(?:(MED|PMC|PPR)/)?((?:PMC|PPR)?\d+)", str(url or ""), re.I)
    if not match:
        return None
    src, ident = (match.group(1) or "").upper(), match.group(2).upper()
    if ident.startswith("PMC"):
        return ("PMC", ident)
    return (src or "MED", ident)


# ─── HTTP (stdlib): polite, bounded, never authenticates ─────────────────────
@dataclass
class Response:
    status: int
    url: str
    content_type: str
    body: bytes

    @property
    def is_pdf(self):
        return self.body[:1024].lstrip()[:5] == b"%PDF-"


class Http:
    def __init__(self, email="", delay=1.5, timeout=20, opener=None, sleep=time.sleep, clock=time.monotonic):
        self.agent = "MeatCODE-source-pdfs/1 (research corpus; %s)" % ("mailto:" + email if email else "no contact given")
        self.delay, self.timeout, self.sleep, self.clock = delay, timeout, sleep, clock
        # OpenAlex allows about ten requests a second for metadata, so its lookups need far less than the publisher delay
        self.host_delay = {"api.openalex.org": min(delay, 0.2)}
        self.opener = opener or urllib.request.build_opener()
        self.last = {}
        self.deadline = None             # wall-clock limit for the source being handled (set by process)
        self.request_seconds = 90        # wall-clock limit for one download, however slowly the site sends it

    def out_of_time(self):
        return self.deadline is not None and self.clock() > self.deadline

    def _wait(self, host):
        gap = self.host_delay.get(host, self.delay) - (self.clock() - self.last.get(host, -1e9))
        if gap > 0:
            self.sleep(gap)
        self.last[host] = self.clock()

    def get(self, url, accept="*/*", headers=None, max_bytes=80 * 1024 * 1024, tries=3):
        """Response for a GET (redirects followed). Network failure -> status 0. Too large -> status 413."""
        host = urllib.parse.urlsplit(url).hostname or ""
        for attempt in range(tries):
            if self.out_of_time():
                return Response(0, url, "", b"")
            self._wait(host)
            request = urllib.request.Request(url, headers={"User-Agent": self.agent, "Accept": accept, **(headers or {})})
            try:
                with self.opener.open(request, timeout=self.timeout) as raw:
                    # Read in pieces against the clock: a site that trickles bytes can otherwise hold one request for ever
                    # (the socket timeout only limits each single read).
                    stop, parts, size = self.clock() + self.request_seconds, [], 0
                    while size <= max_bytes:
                        if self.clock() > stop or self.out_of_time():
                            return Response(0, url, "", b"")
                        piece = getattr(raw, "read1", raw.read)(min(256 * 1024, max_bytes + 1 - size))   # read1: what has arrived, not 'wait until full'
                        if not piece:
                            break
                        parts.append(piece)
                        size += len(piece)
                    body = b"".join(parts)
                    if len(body) > max_bytes:
                        return Response(413, raw.geturl(), raw.headers.get("content-type", ""), b"")
                    return Response(raw.status, raw.geturl(), raw.headers.get("content-type", ""), body)
            except urllib.error.HTTPError as err:
                if err.code in RETRY_STATUSES and attempt < tries - 1:
                    try:
                        pause = min(20.0, float(err.headers.get("Retry-After", "")))
                    except (TypeError, ValueError):
                        pause = 5.0 * (attempt + 1)
                    self.sleep(pause)
                    continue
                return Response(err.code, url, err.headers.get("content-type", "") if err.headers else "", b"")
            except Exception:                                    # DNS, TLS, timeout, reset …
                if attempt < tries - 1:
                    self.sleep(3.0 * (attempt + 1))
                    continue
                return Response(0, url, "", b"")
        return Response(0, url, "", b"")

    def get_json(self, url, headers=None):
        response = self.get(url, accept="application/json", headers=headers, max_bytes=5 * 1024 * 1024)
        if response.status != 200:
            return response.status, None
        try:
            return 200, json.loads(response.body.decode("utf-8", "replace"))
        except ValueError:
            return 200, None


# ─── where a PDF might be ────────────────────────────────────────────────────
@dataclass
class Candidate:
    url: str
    origin: str                      # unpaywall | europepmc | publisher | elsevier_api | wiley_api
    access_basis: str                # open_access | institutional
    license: str = ""
    oa_status: str = ""
    headers: dict = field(default_factory=dict)
    landing: bool = False            # an HTML page to read the PDF link from, not the PDF itself


@dataclass
class Lookup:
    doi: str = ""
    is_oa: bool | None = None        # None = no service said (OpenAlex and Unpaywall both answer for most DOIs)
    oa_status: str = ""
    candidates: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    title: str = ""                  # the source's title, for matching a DOI-less source to OpenAlex
    year: object = None
    openalex_id: str = ""


def unpaywall(http, doi, email, lookup):
    if not doi:
        return
    if not email:
        lookup.notes.append("unpaywall skipped: no --email")
        return
    status, data = http.get_json("https://api.unpaywall.org/v2/%s?email=%s" % (urllib.parse.quote(doi, safe="/"), urllib.parse.quote(email)))
    if status == 404:
        lookup.notes.append("unpaywall: DOI unknown")
        return
    if not isinstance(data, dict):
        lookup.notes.append("unpaywall: HTTP %s" % status)
        return
    lookup.is_oa, lookup.oa_status = bool(data.get("is_oa")), str(data.get("oa_status") or "")
    best, seen = data.get("best_oa_location") or {}, set()
    for loc in [best] + list(data.get("oa_locations") or []):
        if not isinstance(loc, dict):
            continue
        direct, page = loc.get("url_for_pdf"), loc.get("url_for_landing_page") or loc.get("url")
        for url, landing in ((direct, False), (page, True)):
            if url and url not in seen and str(url).startswith("http"):
                seen.add(url)
                lookup.candidates.append(Candidate(url, "unpaywall", "open_access", str(loc.get("license") or ""),
                                                   lookup.oa_status, landing=landing))


def europepmc(http, doi, url, lookup):
    ref = europepmc_ref(url)
    if ref and ref[0] == "PMC":
        query = "PMCID:%s" % ref[1]
    elif ref:
        query = "EXT_ID:%s AND SRC:%s" % (ref[1], ref[0])
    elif doi:
        query = 'DOI:"%s"' % doi
    else:
        return
    status, data = http.get_json("https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + urllib.parse.urlencode(
        {"query": query, "format": "json", "resultType": "core", "pageSize": 1}))
    results = ((data or {}).get("resultList") or {}).get("result") or []
    if not results:
        lookup.notes.append("europepmc: no record" if status == 200 else "europepmc: HTTP %s" % status)
        return
    record = results[0]
    if not lookup.doi and record.get("doi"):
        lookup.doi = normalize_doi(record["doi"])               # a Europe PMC-only source gains its DOI for Unpaywall
    pmcid, license_, before = str(record.get("pmcid") or ""), str(record.get("license") or ""), len(lookup.candidates)
    known = {c.url for c in lookup.candidates}
    # Europe PMC lists the open PDF addresses it knows for the record (its own copy and, often, the publisher's).
    for link in ((record.get("fullTextUrlList") or {}).get("fullTextUrl") or []):
        if (isinstance(link, dict) and link.get("availabilityCode") == "OA" and link.get("documentStyle") == "pdf"
                and str(link.get("url") or "").startswith("http") and link["url"] not in known):
            known.add(link["url"])
            lookup.candidates.append(Candidate(link["url"], "europepmc", "open_access", license_, lookup.oa_status or "green"))
    if pmcid and record.get("isOpenAccess") == "Y":
        # Second address for the same open file (checked 2026-11-30: the listed "?pdf=render" link can answer 403 to a
        # script while this one serves the PDF).
        for url in ("https://europepmc.org/articles/%s?pdf=render" % pmcid, "https://europepmc.org/api/getPdf?pmcid=%s" % pmcid):
            if url not in known:
                known.add(url)
                lookup.candidates.append(Candidate(url, "europepmc", "open_access", license_, lookup.oa_status or "green"))
    if len(lookup.candidates) == before:
        lookup.notes.append("europepmc: not in the open-access subset")


def norm_title(text):
    """Lower-case letters and digits only: the comparison key for titles."""
    return re.sub(r"[^a-z0-9]+", "", str(text or "").lower())


def openalex(http, doi, lookup):
    """Every open-access location OpenAlex knows for the DOI (no account or email needed). Direct PDF links first;
    OpenAlex lists repository copies (PubMed Central, arXiv, institutional repositories) as well as publisher copies.
    Its licence field is kept with each location. Landing pages are read for their PDF link, as elsewhere."""
    status, work = http.get_json("https://api.openalex.org/works/https://doi.org/%s" % urllib.parse.quote(doi, safe="/"))
    if status != 200 or not isinstance(work, dict):
        lookup.notes.append("openalex: %s" % ("DOI unknown" if status == 404 else "HTTP %s" % status))
        return
    oa = work.get("open_access") or {}
    if lookup.is_oa is None and "is_oa" in oa:
        lookup.is_oa = bool(oa.get("is_oa"))
    lookup.oa_status = lookup.oa_status or str(oa.get("oa_status") or "")
    lookup.openalex_id = str(work.get("id") or "")
    lookup.title = lookup.title or str(work.get("title") or "")
    lookup.year = lookup.year or work.get("publication_year")
    known, before = {c.url for c in lookup.candidates}, len(lookup.candidates)
    for loc in [work.get("best_oa_location")] + list(work.get("locations") or []):
        if not isinstance(loc, dict) or loc.get("is_oa") is False:
            continue
        host = re.sub(r"[^a-z0-9]+", "-", str((loc.get("source") or {}).get("display_name") or "unknown").lower()).strip("-")[:40]
        for url, landing in ((loc.get("pdf_url"), False), (loc.get("landing_page_url"), True)):
            if url and str(url).startswith("http") and url not in known:
                known.add(url)
                lookup.candidates.append(Candidate(url, "openalex/" + host, "open_access", str(loc.get("license") or ""),
                                                   lookup.oa_status, landing=landing))
    if len(lookup.candidates) == before:
        lookup.notes.append("openalex: no open-access location")


def openalex_by_title(http, source, lookup):
    """For a source with no DOI: the OpenAlex work with exactly the same title and year, and its DOI.
    Strict on purpose: a wrong paper attached to a source is worse than no PDF at all."""
    title = str(source.get("name") or "").strip()
    if len(norm_title(title)) < 25:
        lookup.notes.append("title too short to match")
        return
    status, data = http.get_json("https://api.openalex.org/works?" + urllib.parse.urlencode({"search": title, "per-page": 10}))
    if status != 200 or not isinstance(data, dict):
        lookup.notes.append("openalex title search: HTTP %s" % status)
        return
    year = str(source.get("year") or "")
    hits = [w for w in (data.get("results") or []) if isinstance(w, dict) and norm_title(w.get("title")) == norm_title(title)
            and (not year or str(w.get("publication_year") or "") == year)]
    if len(hits) != 1:
        lookup.notes.append("openalex title search: %d exact title+year match(es)" % len(hits))
        return
    doi = normalize_doi(hits[0].get("doi"))
    if doi:
        lookup.doi = doi
        lookup.notes.append("DOI found by exact title and year")


def institutional(doi, source_url, env, lookup):
    """Routes that rely on YOUR subscription. Added only with --university."""
    basis = "open_access" if lookup.is_oa else "institutional"
    if doi.startswith(ELSEVIER_PREFIXES) and env.get("ELSEVIER_API_KEY"):
        headers = {"X-ELS-APIKey": env["ELSEVIER_API_KEY"]}
        if env.get("ELSEVIER_INSTTOKEN"):
            headers["X-ELS-Insttoken"] = env["ELSEVIER_INSTTOKEN"]
        lookup.candidates.append(Candidate("https://api.elsevier.com/content/article/doi/%s?httpAccept=application/pdf"
                                           % urllib.parse.quote(doi, safe="/"), "elsevier_api", basis, headers=headers))
    if doi.startswith(WILEY_PREFIXES) and env.get("WILEY_TDM_TOKEN"):
        lookup.candidates.append(Candidate("https://api.wiley.com/onlinelibrary/tdm/v1/articles/%s" % urllib.parse.quote(doi, safe=""),
                                           "wiley_api", basis, headers={"Wiley-TDM-Client-Token": env["WILEY_TDM_TOKEN"]}))
    page = "https://doi.org/%s" % urllib.parse.quote(doi, safe="/") if doi else (source_url or "")
    if page.startswith("http"):
        lookup.candidates.append(Candidate(page, "publisher", basis, landing=True))


def pdf_link_in(html, base):
    """The PDF address a publisher page advertises (<meta name="citation_pdf_url">), absolute — or ''."""
    text = html.decode("utf-8", "replace")
    match = (re.search(r'<meta[^>]+name=["\']citation_pdf_url["\'][^>]*content=["\']([^"\']+)', text, re.I)
             or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*name=["\']citation_pdf_url["\']', text, re.I))
    return urllib.parse.urljoin(base, match.group(1).replace("&amp;", "&")) if match else ""


def find(http, source, env, email, university):
    """Everything worth trying for one source, best first: open access before anything institutional."""
    lookup = Lookup(doi=normalize_doi(source.get("doi"), source.get("url")), title=str(source.get("name") or ""), year=source.get("year"))
    by_link = europepmc_ref(source.get("url")) is not None
    if by_link:                                               # a Europe PMC-only source: ask Europe PMC first, it may know the DOI
        europepmc(http, lookup.doi, source.get("url"), lookup)
    if not lookup.doi:                                        # no DOI anywhere: an exact title and year match may supply one
        openalex_by_title(http, source, lookup)
    if lookup.doi:
        openalex(http, lookup.doi, lookup)
    unpaywall(http, lookup.doi, email, lookup)
    if not by_link:
        europepmc(http, lookup.doi, None, lookup)
    lookup.candidates.sort(key=lambda c: (c.access_basis != "open_access", c.landing))
    if university:
        institutional(lookup.doi, source.get("url"), env, lookup)
    return lookup


# ─── the PDF itself ──────────────────────────────────────────────────────────
def read_pdf(data):
    """(page_count, text) using whichever PDF library is installed; (rough count, None) when there is none."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        pages = len(reader.pages)
        text = "\n\n".join((page.extract_text() or "") for page in reader.pages)
        return pages, text.replace("\x00", "")[:MAX_TEXT_CHARS] or None
    except ImportError:
        pass
    except Exception:
        return rough_page_count(data), None
    try:
        from pdfminer.high_level import extract_text
        return rough_page_count(data), (extract_text(io.BytesIO(data)) or "").replace("\x00", "")[:MAX_TEXT_CHARS] or None
    except Exception:
        return rough_page_count(data), None


def rough_page_count(data):
    return len(re.findall(rb"/Type\s*/Page(?![a-zA-Z])", data)) or None


def download(http, lookup, max_bytes):
    """(pdf bytes, candidate used, status, detail). status is 'ok' or why nothing usable came back."""
    worst, detail = ("not_open_access" if lookup.is_oa is False else "no_access"), "; ".join(lookup.notes)[:300]
    for cand in lookup.candidates:
        if getattr(http, "out_of_time", lambda: False)():
            return None, None, "timed_out", "gave up after the per-source time limit (--source-seconds); the sites were too slow"
        url, response = cand.url, None
        if cand.landing:
            page = http.get(url, accept="text/html,application/pdf;q=0.9,*/*;q=0.5", headers=cand.headers, max_bytes=8 * 1024 * 1024)
            if page.status in (401, 403):
                worst, detail = "blocked", "%s refused the page (HTTP %s)" % (cand.origin, page.status)
                continue
            if page.is_pdf:
                response = page
            else:
                url = pdf_link_in(page.body, page.url) if page.status == 200 else ""
                if not url:
                    continue
        if response is None:
            response = http.get(url, accept="application/pdf,*/*;q=0.5", headers=cand.headers, max_bytes=max_bytes)
        if response.status == 413:
            worst, detail = "too_large", "over the --max-pdf-mb limit at %s" % cand.origin
            continue
        if response.status in (401, 403):
            worst, detail = "blocked", "%s refused the file (HTTP %s)" % (cand.origin, response.status)
            continue
        if response.status != 200 or not response.is_pdf or len(response.body) < 5000:
            if worst not in ("blocked", "too_large"):
                worst, detail = ("no_access" if cand.access_basis == "institutional" else worst), "%s did not return a PDF (HTTP %s)" % (cand.origin, response.status)
            continue
        if cand.origin == "elsevier_api" and (rough_page_count(response.body) or 2) <= 1:
            worst, detail = "preview_only", "Elsevier returned a one-page preview: this key/network is not entitled to the article"
            continue
        cand.url = response.url or url
        return response.body, cand, "ok", ""
    return None, None, worst, detail


# ─── local cache: the same bytes go to every branch, and a re-run downloads nothing twice ──
def cache_get(cache_dir, source_id):
    pdf, meta = cache_dir / ("%d.pdf" % source_id), cache_dir / ("%d.json" % source_id)
    if pdf.is_file() and meta.is_file():
        try:
            info, data = json.loads(meta.read_text(encoding="utf-8")), pdf.read_bytes()
            if hashlib.sha256(data).hexdigest() == info.get("sha256"):
                return data, info
        except (OSError, ValueError):
            pass
    return None, None


def cache_put(cache_dir, source_id, data, info):
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / ("%d.pdf" % source_id)).write_bytes(data)
    (cache_dir / ("%d.json" % source_id)).write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")


# ─── cache-only runs (--no-db): the same cache, sources read from a JSON export instead of Neon ───────────────────
FAILURES_FILE = "failures.json"


def cache_note_failure(cache_dir, source_id, status, detail):
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / FAILURES_FILE
    book = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    book[str(source_id)] = {"status": status, "detail": (detail or "")[:500], "epoch": time.time()}
    path.write_text(json.dumps(book, indent=1, ensure_ascii=False), encoding="utf-8")


def cache_failures(cache_dir):
    path = cache_dir / FAILURES_FILE
    try:
        book = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except ValueError:
        return {}
    return {int(k): (v.get("status", ""), v.get("detail", ""), float(v.get("epoch", 0))) for k, v in book.items()}


def recent(failures, days):
    """{source id: (status, detail)} for failures newer than `days`. 0 means nothing counts as recent: always retry."""
    if not days:
        return {}
    cutoff = time.time() - days * 86400
    return {sid: (status, detail) for sid, (status, detail, when) in failures.items() if when >= cutoff}


def load_sources_file(path):
    """(sources by id, ids already stored in Neon, failures {id: (status, detail, epoch)}) from a JSON export of `sources`."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    sources = {int(s["id"]): {"id": int(s["id"]), "doi": s.get("doi") or "", "url": s.get("url") or "",
                              "name": s.get("name") or "", "year": s.get("year")} for s in data["sources"]}
    stored = {int(s["id"]) for s in data["sources"] if s.get("stored")}
    failures = {int(k): (v.get("status", ""), v.get("detail", ""), float(v.get("epoch", 0)))
                for k, v in (data.get("attempts") or {}).items()}
    return sources, stored, failures


# ─── Neon ────────────────────────────────────────────────────────────────────
def database_url(name, environ=None, repo=REPO):
    """DATABASE_URL of 'dev' (.env.dev) or 'prod' (.env); '' when not configured. Never printed."""
    environ = os.environ if environ is None else environ
    override = environ.get("MEATCODE_%s_DATABASE_URL" % name.upper(), "").strip()
    if override:
        return override
    path = repo / (".env.dev" if name == "dev" else ".env")
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("DATABASE_URL") and "=" in line and not line.startswith("#"):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def host_of(url):
    return (urllib.parse.urlsplit(url).hostname or "").lower()


class Branch:
    """One Neon branch (dev or prod). All writes are per source and committed one at a time."""

    def __init__(self, name, conn, reopen=None):
        self.name, self.conn, self.reopen, self.used = name, conn, reopen, time.monotonic()

    def fresh(self, idle=45):
        """Call before writing. A connection left idle while a slow site was being tried is often dead by then
        (Neon suspends an idle database; a laptop sleeps) — so after `idle` seconds, open a new one instead of trusting it."""
        if self.reopen and time.monotonic() - self.used > idle:
            try:
                self.conn.close()
            except Exception:
                pass
            for attempt in range(4):
                try:
                    self.conn = self.reopen()
                    break
                except Exception:
                    if attempt == 3:
                        raise
                    time.sleep(5 * (attempt + 1))
        self.used = time.monotonic()

    def run(self, sql, params=(), fetch=None):
        self.used = time.monotonic()
        with self.conn.cursor() as cur:
            if params:
                cur.execute(sql, params)
            else:
                cur.execute(sql)                              # no parameters: a literal % in the SQL is left alone
            if fetch == "all":
                return cur.fetchall()
            if fetch == "one":
                return cur.fetchone()
        return None

    def has_tables(self):
        return bool(self.run("SELECT to_regclass('public.source_pdfs') IS NOT NULL", fetch="one")[0])

    def ensure_schema(self):
        self.run(MIGRATION.read_text(encoding="utf-8"))
        self.conn.commit()

    def sources(self):
        return {row[0]: {"id": row[0], "doi": row[1], "url": row[2], "name": row[3]}
                for row in self.run("SELECT id, doi, url, name FROM sources ORDER BY id", fetch="all")}

    def stored(self):
        if not self.has_tables():
            return {}
        return dict(self.run("SELECT source_id, sha256 FROM source_pdfs", fetch="all"))

    def failed(self, days):
        if not self.has_tables():
            return {}
        return {row[0]: (row[1], row[2] or "") for row in self.run(
            "SELECT source_id, status, detail FROM source_pdf_attempts WHERE attempted_at > now() - %s * interval '1 day'",
            (days,), fetch="all")}

    def size_mb(self):
        return self.run("SELECT pg_database_size(current_database())", fetch="one")[0] / (1024 * 1024)

    def save(self, source_id, identity, data, info):
        """Attach the PDF to its source — only if this branch's row is the same paper as the one the PDF was fetched
        for (`identity` = that source's own DOI, or its link when it has no DOI). Returns True when written."""
        row = self.run("SELECT doi, url FROM sources WHERE id = %s", (source_id,), fetch="one")
        if not row or source_identity({"doi": row[0], "url": row[1]}) != identity:
            self.conn.rollback()
            return False
        doi = info.get("doi") or normalize_doi(row[0], row[1])
        import psycopg2
        self.run(
            "INSERT INTO source_pdfs (source_id, doi, pdf, sha256, byte_size, page_count, full_text, access_basis, license,"
            " oa_status, origin, pdf_url, fetched_at, fetcher_version) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, now(), %s) "
            "ON CONFLICT (source_id) DO UPDATE SET doi=EXCLUDED.doi, pdf=EXCLUDED.pdf, sha256=EXCLUDED.sha256, "
            "byte_size=EXCLUDED.byte_size, page_count=EXCLUDED.page_count, full_text=EXCLUDED.full_text, "
            "access_basis=EXCLUDED.access_basis, license=EXCLUDED.license, oa_status=EXCLUDED.oa_status, origin=EXCLUDED.origin, "
            "pdf_url=EXCLUDED.pdf_url, fetched_at=now(), fetcher_version=EXCLUDED.fetcher_version",
            (source_id, doi or None, psycopg2.Binary(data), info["sha256"], len(data), info.get("page_count"), info.get("full_text"),
             info["access_basis"], info.get("license") or None, info.get("oa_status") or None, info["origin"], info.get("pdf_url"), VERSION))
        self.run("DELETE FROM source_pdf_attempts WHERE source_id = %s", (source_id,))
        self.conn.commit()
        return True

    def note_failure(self, source_id, status, detail):
        self.run("INSERT INTO source_pdf_attempts (source_id, status, detail) VALUES (%s,%s,%s) ON CONFLICT (source_id) DO UPDATE "
                 "SET status=EXCLUDED.status, detail=EXCLUDED.detail, attempted_at=now()", (source_id, status, (detail or "")[:500]))
        self.conn.commit()


def connect(names, environ=None, repo=REPO, connector=None):
    """{name: Branch}. Refuses to run when dev and prod point at the same database."""
    urls = {name: database_url(name, environ, repo) for name in names}
    missing = [name for name, url in urls.items() if not url]
    if missing:
        raise SystemExit("No DATABASE_URL for: %s (expected in %s)" % (", ".join(missing),
                         " / ".join(".env.dev" if n == "dev" else ".env" for n in missing)))
    if len(names) == 2 and urls["dev"] == urls["prod"]:
        raise SystemExit("dev and prod are configured with the SAME database address. Fix .env / .env.dev before running.")
    if connector is None:
        import psycopg2

        def connector(url):                                   # keepalives + a bounded connect, so a dead link fails fast
            return psycopg2.connect(url, connect_timeout=30, keepalives=1, keepalives_idle=20, keepalives_interval=10, keepalives_count=3)
    return {name: Branch(name, connector(urls[name]), reopen=(lambda u=urls[name]: connector(u))) for name in names}


# ─── one run ─────────────────────────────────────────────────────────────────
def process(source, branches, http, options, env, log=print):
    """Handle one source across the chosen branches. Returns the CSV row describing what happened."""
    sid = source["id"]
    row = {"source_id": sid, "doi": normalize_doi(source.get("doi"), source.get("url")), "status": "", "access_basis": "",
           "origin": "", "bytes": "", "pages": "", "license": "", "written_to": "", "detail": ""}
    data, info = cache_get(options.cache_dir, sid)
    if data is None:
        if hasattr(http, "deadline"):
            http.deadline = http.clock() + getattr(options, "source_seconds", 120)
        lookup = find(http, source, env, options.email, options.university)
        row["doi"] = lookup.doi or row["doi"]
        if not lookup.doi and not lookup.candidates:
            row["status"], row["detail"] = "no_identifier", "no DOI and no usable link"
        elif not options.apply:                               # report only: say what exists, download nothing
            first = lookup.candidates[0] if lookup.candidates else None
            row["status"] = ("findable" if first and first.access_basis == "open_access" else
                             "try_with_university" if first else "not_open_access" if lookup.is_oa is False else "no_access")
            row["access_basis"], row["origin"] = (first.access_basis, first.origin) if first else ("", "")
            row["detail"] = "; ".join(lookup.notes)[:300]
            return row
        else:
            data, cand, status, detail = download(http, lookup, options.max_pdf_mb * 1024 * 1024)
            if data is None and getattr(http, "out_of_time", lambda: False)():
                status, detail = "timed_out", "gave up after %d s (--source-seconds); the sites were too slow" % getattr(options, "source_seconds", 120)
            if data is None:
                row["status"], row["detail"] = status, detail
            else:
                pages, text = read_pdf(data) if options.text else (rough_page_count(data), None)
                info = {"sha256": hashlib.sha256(data).hexdigest(), "doi": lookup.doi, "access_basis": cand.access_basis,
                        "license": cand.license, "oa_status": cand.oa_status or lookup.oa_status, "origin": cand.origin,
                        "pdf_url": cand.url, "page_count": pages, "full_text": text, "fetched_at": datetime.now(timezone.utc).isoformat()}
                cache_put(options.cache_dir, sid, data, info)
    elif not options.apply or not branches:
        row.update(status="cached", access_basis=info["access_basis"], origin=info["origin"], bytes=len(data))
        return row
    if data is None:
        if options.apply:
            for branch in branches.values():                   # remembered WITH the mode, so a later --university run still tries
                getattr(branch, "fresh", lambda: None)()
                branch.note_failure(sid, row["status"], (UNIVERSITY_TAG if options.university else "") + (row["detail"] or ""))
            if not branches:                                   # cache-only run: remember the failure in the cache folder instead
                cache_note_failure(options.cache_dir, sid, row["status"], (UNIVERSITY_TAG if options.university else "") + (row["detail"] or ""))
        return row
    if info["access_basis"] == "institutional" and not options.university:
        row.update(status="skipped_private", access_basis="institutional", origin=info["origin"],
                   detail="cached copy came from your subscription; re-run with --university to store it")
        return row
    row.update(status="stored", access_basis=info["access_basis"], origin=info["origin"], bytes=len(data),
               pages=info.get("page_count") or "", license=info.get("license") or "", doi=info.get("doi") or row["doi"])
    if not branches:                                           # cache-only run: saved on disk, not yet written to a database
        row.update(status="downloaded", detail="saved to the local cache; not yet attached in a database")
        return row
    written = []
    for name, branch in branches.items():
        getattr(branch, "fresh", lambda: None)()
        if branch.size_mb() + len(data) / (1024 * 1024) > options.max_db_mb:
            raise StorageFull(name, branch.size_mb())
        if branch.save(sid, source_identity(source), data, info):
            written.append(name)
        else:
            row["detail"] = (row["detail"] + " " if row["detail"] else "") + "%s: source %d is missing or has a different DOI — not attached" % (name, sid)
    row["written_to"] = "+".join(written)
    if not written:
        row["status"] = "source_mismatch"
    return row


class StorageFull(Exception):
    def __init__(self, branch, size_mb):
        super().__init__(branch)
        self.branch, self.size_mb = branch, size_mb


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Fetch the PDF of every source and store it in Neon (see the module docstring).")
    p.add_argument("--env", choices=("dev", "prod", "both"), default="dev", help="which Neon branch(es) to use (default: dev)")
    p.add_argument("--apply", action="store_true", help="download and write. Without it: report only")
    p.add_argument("--university", action="store_true", help="also use your institutional access (run on the campus network/VPN); stored as private")
    p.add_argument("--email", default=os.environ.get("UNPAYWALL_EMAIL", ""), help="your email, required by Unpaywall's API (or UNPAYWALL_EMAIL)")
    p.add_argument("--ids", default="", help="only these source ids, comma-separated")
    p.add_argument("--limit", type=int, default=0, help="stop after this many sources that still need a PDF")
    p.add_argument("--refresh", action="store_true", help="fetch again even when a PDF is already stored or cached")
    p.add_argument("--retry-failed-after-days", type=int, default=30, help="skip sources that failed more recently than this (default 30; 0 = always retry)")
    p.add_argument("--max-db-mb", type=float, default=950, help="stop before a branch reaches this size (default 950; raise it after upgrading Neon)")
    p.add_argument("--max-pdf-mb", type=int, default=60, help="ignore single PDFs larger than this (default 60)")
    p.add_argument("--source-seconds", type=int, default=120, help="give up on one source after this many seconds (default 120)")
    p.add_argument("--delay", type=float, default=1.5, help="seconds between requests to the same site (default 1.5)")
    p.add_argument("--no-text", dest="text", action="store_false", help="do not extract the text of each PDF")
    p.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE, help="where PDFs are kept on disk (default data/source_pdfs)")
    p.add_argument("--yes-prod", action="store_true", help="skip the typed confirmation before writing to production")
    p.add_argument("--no-db", action="store_true", help="no database connection: sources come from --sources-file and PDFs go to --cache-dir only "
                                                       "(attach them later with a normal run, which downloads nothing it already has)")
    p.add_argument("--sources-file", type=Path, default=None, help="JSON export of the sources table, used with --no-db")
    return p.parse_args(argv)


def main(argv=None, environ=None, connector=None, http=None, ask=input, log=print):
    options = parse_args(argv)
    env = dict(os.environ if environ is None else environ)
    names = ["dev", "prod"] if options.env == "both" else [options.env]
    if not options.email:
        log("Note: no --email, so Unpaywall is skipped. OpenAlex and Europe PMC still run; they need no contact address.")
    if options.apply and "prod" in names and not options.yes_prod:
        if ask("This will WRITE PDFs to the PRODUCTION database. Type PROD to continue: ").strip() != "PROD":
            log("Stopped. Nothing was written.")
            return 1
    http = http or Http(email=options.email, delay=options.delay)
    if options.no_db:
        if not options.sources_file:
            raise SystemExit("--no-db needs --sources-file (a JSON export of the sources table)")
        sources, stored_ids, file_failures = load_sources_file(options.sources_file)
        branches, names, stored = {}, [], {}
        failed = {} if options.refresh else recent({**file_failures, **cache_failures(options.cache_dir)}, options.retry_failed_after_days)
    else:
        branches = connect(names, env, connector=connector)
        reference = branches[names[0]]
        sources = reference.sources()
        stored_ids = set()
        if options.apply:
            for branch in branches.values():
                branch.ensure_schema()
        stored = {name: branch.stored() for name, branch in branches.items()}
        failed = {} if options.refresh or not options.retry_failed_after_days else reference.failed(options.retry_failed_after_days)
    wanted = {int(x) for x in options.ids.split(",") if x.strip().isdigit()}
    if wanted:
        sources = {sid: s for sid, s in sources.items() if sid in wanted}

    def is_stored(sid):
        return sid in stored_ids if options.no_db else all(sid in stored[name] for name in names)

    log("%s · %d sources · %s · %s%s" % (VERSION, len(sources), ("branches: " + "+".join(names)) if names else "no database (local cache only)",
        "APPLY (download + write)" if options.apply and names else "APPLY (download to the cache)" if options.apply else "REPORT ONLY (nothing downloaded or written)",
        " · university access ON" if options.university else ""))
    rows, done = [], 0
    have = sum(1 for sid in sources if is_stored(sid))
    skip = sum(1 for sid in sources if sid in failed)
    log("Already stored: %d (skipped) · failed recently: %d · left to try: about %d%s" % (
        have, skip, max(0, len(sources) - have - skip), (" · this run stops after %d" % options.limit) if options.limit else ""))
    try:
        for sid, source in sources.items():
            if not options.refresh and is_stored(sid):
                rows.append({"source_id": sid, "doi": normalize_doi(source.get("doi"), source.get("url")), "status": "already_stored"})
                continue
            if sid in failed and (not options.university or failed[sid][1].startswith(UNIVERSITY_TAG)):
                rows.append({"source_id": sid, "doi": normalize_doi(source.get("doi"), source.get("url")), "status": "skipped_recent_failure",
                             "detail": "%s — tried recently; use --retry-failed-after-days 0 to try again" % failed[sid][0]})
                continue
            if options.refresh:
                for stale in (options.cache_dir / ("%d.pdf" % sid), options.cache_dir / ("%d.json" % sid)):
                    stale.unlink(missing_ok=True)
            if options.apply:
                print("  [%d] looking… (%d of %s)" % (sid, done + 1, options.limit or "all"), end="\r", flush=True)
            row = process(source, branches, http, options, env, log)
            rows.append(row)
            done += 1
            log("  [%d] %-22s %s %s" % (sid, row["status"], row.get("origin") or "", ("(" + row["written_to"] + ")") if row.get("written_to") else ""))
            if options.limit and done >= options.limit:
                break
    except StorageFull as full:
        log("\nSTOPPED: %s is at %.0f MB and the next PDF would pass --max-db-mb=%.0f. Upgrade the Neon plan, then re-run "
            "with a higher --max-db-mb; everything fetched so far is kept and will not be downloaded again."
            % (full.branch, full.size_mb, options.max_db_mb))
    finally:
        report = write_report(rows)
        for branch in branches.values():
            try:
                branch.conn.close()
            except Exception:
                pass
    counts = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    log("\n" + " · ".join("%s: %d" % item for item in sorted(counts.items(), key=lambda kv: -kv[1])))
    log("Report: %s" % report)
    return 0


FIELDS = ["source_id", "doi", "status", "access_basis", "origin", "bytes", "pages", "license", "written_to", "detail"]


def write_report(rows, out_dir=None):
    out_dir = out_dir or OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / ("source_pdfs_%s.csv" % datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


if __name__ == "__main__":
    sys.exit(main())
