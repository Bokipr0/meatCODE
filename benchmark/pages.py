# Last updated: 2026-12-20 11:37 UTC · Claude (Sonnet 5.5, advisory) · PARKED by D40: unfinished, untested, not used by the run · earlier 2026-12-20 11:25 UTC · Claude (Sonnet 5.5, pages agent) · NEW: page fetcher and passage filter that give the four source-text recipes (QN-S2a, QN-S2b, QN-S5, QL-B3) their SourceView.text; held-back list keyed on normalised DOI; private full-text provider; web route for the graph cell OFF by default
"""PARKED (D40, 20 Dec 2026): not used by any stage of the run, and not tested. Lior dropped the licence and full-PDF work, no source text goes to the judge, and
nothing imports this module. Read it as an unfinished start, not as a working fetcher.

Source text for the recipes that ask "does the cited source really support the claim?".

The vendors return titles and (for Anthropic) 150 characters of the source, never the page. This module gets the page text, keeps it in a
private cache, and cuts it down to the few passages around the claim, so the judge sees something it can check a claim against.

    python3 -m benchmark.pages fetch --answers <run folder or answers.jsonl> [--cache <folder>] [--workers 4]
        [--exclude-file F] [--exclude-manifest M] [--cited-only] [--allow-web-fetch] [--live]

Without --live nothing touches the network (not even DNS): it prints how many URLs per host it WOULD fetch. Only counts are ever printed.

Public API (the lead wires these)
  PageCache(folder)                     one JSON file per URL (key = sha256 of the normalised URL); get / put; an entry is never fetched twice
  UrlPolicy(...)                        the rules for fetching an untrusted URL (see below); `allow_loopback`, `resolver`, `ssl_context`, `sleep`
                                        and `clock` exist for the tests
  fetch_page(url, policy, workdir)      one URL -> one cache entry (never raises)
  fetch_all(urls, cache, policy, workers=4, exclude=None) -> stats     cache first, threads, never raises
  pick_passages(page_text, claim_text, cited_text, max_words=400, k=3) the passage filter (deterministic)
  build_source_views(rec, cache, exclude=, provider=, allow_web_fetch=, max_words=) -> (tuple[recipes.SourceView], stats)
  ExcludeSet, load_exclude(path), load_manifest_exclude(path)          the held-back list (text file form and private manifest form)
  fulltext_file_provider(path, exclude=)                               a provider: normalised DOI -> full text from a private local jsonl file
  collect_fetch_urls(rows, ...)         which URLs the fetch command would fetch
  normalise_doi, normalise_url, cell_kind, extract_text, ip_refusal

Which cell gets its text from where
  model cells (arm "models")       the cache only (filled by `fetch --live` from the URLs the vendor returned)
  MeatCODE graph cell              the `provider` (the private full-text file); with allow_web_fetch=True also the cache entry of
                                   https://doi.org/<doi> (OFF by default; the fetch command needs --allow-web-fetch)
  MeatCODE classic cells           the `provider` only. Their URLs are NEVER fetched and the cache is never read for them.

Held back (decision D36): a source whose NORMALISED DOI is in the held-back set (its doi field, or the DOI in its url), or whose graph file hash
(sha256 of the DOI, first 20 hex characters) appears in its url or title, or whose url / host is listed, gets an EMPTY text. The check runs
before the cache or the provider is touched, so the withheld text is never even read. Nothing in this module puts page text in a statistic,
a log line or an exception message.

UrlPolicy (the URLs come from vendor search results, so they are untrusted)
  http and https only; no credentials in the URL; every address the host resolves to must be public (loopback, private, link-local, multicast,
  reserved, shared, unspecified and cloud-metadata addresses are refused, also when hidden in an IPv6 form or written as a number); the check
  and the connection use the SAME resolved address (no second lookup to rebind); redirects are followed here, at most 4, and every hop goes
  through all the checks again; robots.txt is honoured (a robots fetch that fails blocks the host unless the host answered 404);
  at most 3 MB; 20 s; one fixed User-Agent; no cookies, no credentials, no proxy, no header from the environment; at least 1.5 s between two
  requests to one host (a longer Crawl-delay is honoured up to 10 s).
"""
from __future__ import annotations

import argparse
import codecs
import concurrent.futures
import hashlib
import html.parser
import http.client
import ipaddress
import json
import math
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Sequence
from urllib import robotparser
from urllib.parse import quote, unquote, urljoin, urlsplit

from . import recipes
from .answer_record import doi_from_url, sha256_text

USER_AGENT = "benchmark-pagecheck/1 (evaluation research)"
MAX_BYTES = 3 * 1024 * 1024
ROBOTS_MAX_BYTES = 512 * 1024
TIMEOUT_S = 20.0
MAX_REDIRECTS = 4
MIN_HOST_INTERVAL_S = 1.5
MAX_CRAWL_DELAY_S = 10.0
PDFTOTEXT_TIMEOUT_S = 30.0
MAX_TEXT_CHARS = 4_000_000
STATUSES = ("ok", "http_error", "blocked", "too_large", "unsupported", "pdf_not_extracted", "error")
REDIRECT_CODES = (301, 302, 303, 307, 308)
WINDOW_WORDS = 120
WINDOW_OVERLAP = 30
MAX_WORDS = 400
TOP_K = 3
PASSAGE_GAP = "[…]"
MIN_TEXT_WORDS = 40

_DOI_PREFIX = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.I)


# ============================================================================================================== identifiers
def normalise_url(url: Any) -> str:
    """The form used for the cache key: lower-case scheme and host, no fragment, no default port, an empty path is "/"."""
    raw = str(url or "").strip()
    try:
        p = urlsplit(raw)
    except ValueError:
        return raw
    if not p.scheme or not p.netloc:
        return raw
    scheme = p.scheme.lower()
    host = p.hostname or ""
    try:
        port = p.port
    except ValueError:
        port = None
    if ":" in host:
        host = "[%s]" % host
    else:
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            pass
    netloc = host + (":%d" % port if port and port != {"http": 80, "https": 443}.get(scheme) else "")
    if p.username:
        netloc = "%s@%s" % (p.username, netloc)
    return "%s://%s%s%s" % (scheme, netloc, p.path or "/", "?" + p.query if p.query else "")


def normalise_doi(value: Any) -> Optional[str]:
    """Lower case, trimmed, without a resolver prefix (https://doi.org/, http://dx.doi.org/, doi:), without trailing punctuation.
    The same rule as pipeline/benchmark_corpus.py (which is not imported from here), plus the trailing punctuation."""
    if not value:
        return None
    d = _DOI_PREFIX.sub("", str(value).strip()).strip()
    if "%" in d:
        d = unquote(d)
    d = d.lower().rstrip(".,;")
    while d.endswith(")") and d.count(")") > d.count("("):
        d = d[:-1].rstrip(".,;")
    return d or None


def graph_file_hash(doi: str) -> str:
    """The knowledge graph names a document "doi-" + the first 20 hex characters of SHA-256 of the normalised DOI."""
    return hashlib.sha256(doi.encode("utf-8")).hexdigest()[:20]


def doi_url(doi: str) -> str:
    return "https://doi.org/" + quote(doi, safe="/():;,@")


def _url_key(url: str) -> str:
    """For comparing urls: normalised, no query, no trailing slash, lower case."""
    return normalise_url(url).split("?", 1)[0].rstrip("/").lower()


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ============================================================================================================== the held-back list
_DOI_AFTER = r"(?![a-z0-9_\-()<>:;])"


class ManifestError(ValueError):
    """The private manifest cannot be used. The message never holds any of its contents."""


class ExcludeSet:
    """What is held back from the judge: DOIs (normalised), urls, hosts; the graph file hash of every DOI is derived from it.

    `matches(url, doi, title)` is True for a source when
      * its normalised `doi`, or the DOI in its url, is in the set (or a listed DOI stands in the url, bounded so 10.1/ab does not match 10.1/abc), or
      * the graph file hash of a listed DOI appears in its url or title, or
      * its url (query and fragment ignored) is listed, or its host is, or is a subdomain of, a listed host.
    Everything errs on the side of holding back."""

    def __init__(self, entries: Iterable[str] = ()):
        self.dois: set[str] = set()
        self.urls: set[str] = set()
        self.hosts: set[str] = set()
        self._rx: Optional[re.Pattern[str]] = None
        self._hash_rx: Optional[re.Pattern[str]] = None
        for e in entries:
            self.add(e)

    def add(self, raw: Any) -> None:
        s = str(raw or "").strip()
        if not s or s.startswith("#"):
            return
        low = s.lower()
        if _DOI_PREFIX.match(low) or low.startswith("10."):
            d = normalise_doi(low)
            if d:
                self.dois.add(d)
        elif "://" in low:
            self.urls.add(_url_key(s))
            d = normalise_doi(doi_from_url(s))
            if d:
                self.dois.add(d)
        else:
            host = low.strip("/. ").removeprefix("www.")
            if host:
                self.hosts.add(host)
        self._rx = self._hash_rx = None

    def add_doi(self, doi: Any) -> None:
        d = normalise_doi(doi)
        if d:
            self.dois.add(d)
            self._rx = self._hash_rx = None

    def __len__(self) -> int:
        return len(self.dois) + len(self.urls) + len(self.hosts)

    def __or__(self, other: "ExcludeSet") -> "ExcludeSet":
        merged = ExcludeSet()
        for part in (self, other):
            merged.dois |= part.dois
            merged.urls |= part.urls
            merged.hosts |= part.hosts
        return merged

    def has_doi(self, doi: Any) -> bool:
        d = normalise_doi(doi)
        return bool(d) and d in self.dois

    def _compiled(self) -> tuple[Optional[re.Pattern[str]], Optional[re.Pattern[str]]]:
        if self._rx is None and self.dois:
            body = "|".join(re.escape(d) for d in sorted(self.dois, key=lambda x: (-len(x), x)))
            self._rx = re.compile(r"(?<![a-z0-9])(?:%s)%s" % (body, _DOI_AFTER))
            self._hash_rx = re.compile("|".join(sorted(graph_file_hash(d) for d in self.dois)))
        return self._rx, self._hash_rx

    def matches(self, url: Any = "", doi: Any = "", title: Any = "") -> bool:
        url, title = str(url or ""), str(title or "")
        if self.dois:
            rx, hash_rx = self._compiled()
            seen = unquote(url).lower()
            for cand in (normalise_doi(doi), normalise_doi(doi_from_url(url)), normalise_doi(doi_from_url(seen))):
                if cand and cand in self.dois:
                    return True
            if rx is not None and rx.search(seen):
                return True
            if hash_rx is not None and hash_rx.search(seen + " " + unquote(title).lower()):
                return True
        if url:
            if self.urls and _url_key(url) in self.urls:
                return True
            if self.hosts:
                try:
                    host = (urlsplit(url).hostname or "").lower().rstrip(".").removeprefix("www.")
                except ValueError:
                    host = ""
                if host and any(host == h or host.endswith("." + h) for h in self.hosts):
                    return True
        return False


def as_exclude(exclude: Any) -> ExcludeSet:
    if exclude is None:
        return ExcludeSet()
    return exclude if isinstance(exclude, ExcludeSet) else ExcludeSet(exclude)


def load_exclude(path: Any) -> ExcludeSet:
    """The held-back list from a PRIVATE text file: one DOI, url or host per line, `#` comments, DOIs lower-cased and normalised."""
    text = Path(path).read_text(encoding="utf-8-sig")
    return ExcludeSet(re.split(r"\s+#", line.strip(), maxsplit=1)[0] for line in text.splitlines())


def load_manifest_exclude(path: Any) -> ExcludeSet:
    """The held-back set from the private corpus manifest {papers: [{doi, excluded, ...}]}: every paper with excluded == true, by normalised DOI.
    Fails closed (ManifestError, a message without any content of the file) when the shape is not as expected, so a bad file cannot silently
    hold nothing back."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except ValueError:
        raise ManifestError("the manifest is not valid JSON") from None
    papers = data.get("papers") if isinstance(data, dict) else None
    if not isinstance(papers, list):
        raise ManifestError("the manifest has no papers list")
    out = ExcludeSet()
    for p in papers:
        flag = p.get("excluded") if isinstance(p, dict) else "?"
        if flag is True:
            if not normalise_doi(p.get("doi")):
                raise ManifestError("a held-back paper has no DOI, so it cannot be matched")
            out.add_doi(p["doi"])
        elif flag is not False and flag is not None:
            raise ManifestError("a paper has an `excluded` flag that is not true or false")
    return out


# ============================================================================================================== the cache
def _unlink_quietly(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


class PageCache:
    """One JSON file per URL in `folder` (private: data/ is git-ignored). Key = sha256 of the normalised URL. An entry is never fetched again.

    Fields: url, final_url, status (one of STATUSES), http_status, content_type, fetched_at, bytes, text_sha256, text, error."""

    def __init__(self, folder: Any):
        self.folder = Path(folder)
        self._lock = threading.Lock()

    @staticmethod
    def key(url: str) -> str:
        return hashlib.sha256(normalise_url(url).encode("utf-8")).hexdigest()

    def path_for(self, url: str) -> Path:
        return self.folder / (self.key(url) + ".json")

    def workdir(self) -> Path:
        """A scratch folder INSIDE the cache (a PDF is written here for pdftotext and removed again)."""
        return self.folder / ".work"

    def get(self, url: str) -> Optional[dict[str, Any]]:
        try:
            entry = json.loads(self.path_for(url).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return entry if isinstance(entry, dict) and entry.get("status") in STATUSES else None

    def has(self, url: str) -> bool:
        return self.get(url) is not None

    def put(self, entry: dict[str, Any]) -> None:
        if entry.get("status") not in STATUSES:
            raise ValueError("unknown status %r" % (entry.get("status"),))
        path = self.path_for(str(entry.get("url") or ""))
        data = json.dumps(entry, ensure_ascii=True, sort_keys=True).encode("ascii")
        with self._lock:
            self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = path.with_name("%s.%d.tmp" % (path.name, threading.get_ident()))
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                os.replace(tmp, path)
            finally:
                _unlink_quietly(tmp)


# ============================================================================================================== the URL policy
class FetchFailure(Exception):
    """A short, controlled reason (never page text) and the url where it happened."""

    def __init__(self, reason: str, url: str = ""):
        super().__init__(reason)
        self.reason, self.url = reason, url


class Refused(FetchFailure):
    """The policy says no: the entry's status is `blocked`."""


class FetchError(FetchFailure):
    """The fetch failed: the entry's status is `error`."""


METADATA_ADDRESSES = frozenset({"169.254.169.254", "169.254.170.2", "100.100.100.200", "192.0.0.192", "fd00:ec2::254"})
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_LOCAL_SUFFIXES = (".localhost", ".local", ".localdomain", ".internal", ".lan", ".home.arpa", ".intranet", ".corp")
_NUMERIC_LAST_LABEL = re.compile(r"^(?:0x[0-9a-f]*|\d+)$")


def ip_refusal(address: Any, allow_loopback: bool = False) -> Optional[str]:
    """None if the address is a public one, else the reason it is refused. IPv4 hidden in IPv6 (mapped, 6to4, NAT64, Teredo) is unwrapped."""
    try:
        ip: Any = ipaddress.ip_address(str(address).split("%", 1)[0])
    except ValueError:
        return "not an IP address"
    if ip.version == 6:
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip.sixtofour is not None:
            ip = ip.sixtofour
        elif ip in _NAT64:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        elif ip.teredo is not None:
            for part in ip.teredo:
                why = ip_refusal(part, allow_loopback)
                if why:
                    return why
    if str(ip) in METADATA_ADDRESSES:
        return "cloud metadata address"
    if ip.is_loopback:
        return None if allow_loopback else "loopback address"
    if ip.is_unspecified:
        return "unspecified address"
    if ip.is_multicast:
        return "multicast address"
    if ip.is_link_local:
        return "link-local address"
    if ip.is_private:
        return "private address"
    if ip.is_reserved:
        return "reserved address"
    if not ip.is_global:
        return "not a public address"
    return None


def _system_resolver(host: str, port: int) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


@dataclass(frozen=True)
class Target:
    scheme: str
    host: str
    port: int
    ips: tuple[str, ...]
    path: str


class _PinnedHTTP(http.client.HTTPConnection):
    """Connects to the address that was checked, whatever the name resolves to now (no second lookup)."""

    def __init__(self, host: str, port: int, ip: str, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self._ip = ip

    def connect(self) -> None:
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, ip: str, timeout: float, context: ssl.SSLContext):
        super().__init__(host, port, timeout=timeout, context=context)
        self._ip, self._tls = ip, context

    def connect(self) -> None:
        raw = socket.create_connection((self._ip, self.port), self.timeout)
        try:
            self.sock = self._tls.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


@dataclass
class Response:
    url: str
    status: int
    headers: dict[str, str]
    body: bytes = b""
    too_large: bool = False


@dataclass
class _Robots:
    parser: Optional[robotparser.RobotFileParser] = None
    allow_all: bool = False
    reason: str = ""
    crawl_delay: Optional[float] = None


class UrlPolicy:
    """Fetches an untrusted URL under the rules in the module docstring. Thread-safe. `get(url)` returns a Response or raises Refused / FetchError.

    Test hooks (the defaults are the real thing): allow_loopback opens ONLY the loopback addresses (for a fake server on 127.0.0.1); resolver
    maps (host, port) to a list of addresses; ssl_context replaces the default context (which verifies certificates); sleep and clock make the
    1.5 s spacing testable."""

    def __init__(self, *, allow_loopback: bool = False, max_bytes: int = MAX_BYTES, timeout: float = TIMEOUT_S, max_redirects: int = MAX_REDIRECTS,
                 min_interval: float = MIN_HOST_INTERVAL_S, user_agent: str = USER_AGENT, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, resolver: Optional[Callable[[str, int], Sequence[str]]] = None,
                 ssl_context: Optional[ssl.SSLContext] = None):
        self.allow_loopback = allow_loopback
        self.max_bytes, self.timeout, self.max_redirects = max_bytes, timeout, max_redirects
        self.min_interval, self.user_agent = min_interval, user_agent
        self.sleep, self.clock = sleep, clock
        self.resolver = resolver or _system_resolver
        self._ssl_context = ssl_context
        self._lock = threading.Lock()
        self._next_at: dict[str, float] = {}
        self._gaps: dict[str, float] = {}
        self._robots: dict[tuple[str, str, int], _Robots] = {}
        self._robots_locks: dict[tuple[str, str, int], threading.Lock] = {}

    # ---- which urls and addresses ------------------------------------------------------------------------------------
    def check_url(self, url: str) -> Target:
        """Raises Refused (not allowed) or FetchError (could not resolve). Returns the checked target with the addresses to connect to."""
        raw = str(url or "").strip().replace(" ", "%20")
        if not raw:
            raise Refused("empty url", raw)
        if any(ord(c) < 33 or ord(c) == 127 for c in raw):
            raise Refused("control characters in the url", raw)
        try:
            p = urlsplit(raw)
            port = p.port
        except ValueError:
            raise Refused("malformed url", raw) from None
        if p.scheme.lower() not in ("http", "https"):
            raise Refused("scheme is not http or https", raw)
        if p.username is not None or p.password is not None:
            raise Refused("credentials in the url", raw)
        host = (p.hostname or "").rstrip(".")
        if not host:
            raise Refused("no host", raw)
        scheme = p.scheme.lower()
        port = port if port is not None else (443 if scheme == "https" else 80)
        if not 0 < port < 65536:
            raise Refused("bad port", raw)
        try:
            ipaddress.ip_address(host)
            literal = True
        except ValueError:
            literal = False
        if literal:
            ips = [host]
        else:
            try:
                host = host.encode("idna").decode("ascii")
            except UnicodeError:
                raise Refused("bad host name", raw) from None
            labels = host.split(".")
            if "." not in host or host == "localhost" or host.endswith(_LOCAL_SUFFIXES):
                raise Refused("local host name", raw)
            if _NUMERIC_LAST_LABEL.match(labels[-1]):
                raise Refused("host written as a number", raw)
            try:
                ips = list(dict.fromkeys(self.resolver(host, port)))
            except OSError:
                raise FetchError("host name did not resolve", raw) from None
            if not ips:
                raise FetchError("host name did not resolve", raw)
        for ip in ips:
            why = ip_refusal(ip, self.allow_loopback)
            if why:
                raise Refused("refused: %s" % why, raw)
        path = quote(p.path or "/", safe="/%:@!$&'()*+,;=~-._")
        if p.query:
            path += "?" + quote(p.query, safe="/%:@!$&'()*+,;=~-._?")
        return Target(scheme, host, port, tuple(ips), path)

    # ---- spacing -----------------------------------------------------------------------------------------------------
    def _wait_turn(self, host: str) -> None:
        with self._lock:
            now = self.clock()
            start = max(now, self._next_at.get(host, now))
            self._next_at[host] = start + self._gaps.get(host, self.min_interval)
        if start > now:
            self.sleep(start - now)

    # ---- robots.txt --------------------------------------------------------------------------------------------------
    def _robots_for(self, target: Target, url: str) -> _Robots:
        key = (target.scheme, target.host, target.port)
        with self._lock:
            lock = self._robots_locks.setdefault(key, threading.Lock())
        with lock:
            got = self._robots.get(key)
            if got is None:
                got = self._load_robots(url)
                with self._lock:
                    self._robots[key] = got
                    if got.crawl_delay:
                        self._gaps[target.host] = max(self.min_interval, min(got.crawl_delay, MAX_CRAWL_DELAY_S))
            return got

    def _load_robots(self, url: str) -> _Robots:
        p = urlsplit(url.strip().replace(" ", "%20"))
        robots_url = p._replace(path="/robots.txt", query="", fragment="").geturl()
        try:
            resp = self.get(robots_url, max_bytes=ROBOTS_MAX_BYTES, robots=False)
        except FetchFailure:
            return _Robots(reason="robots.txt could not be fetched")
        if resp.too_large:
            return _Robots(reason="robots.txt is too large")
        if resp.status == 404:
            return _Robots(allow_all=True)
        if 200 <= resp.status < 300:
            parser = robotparser.RobotFileParser()
            parser.parse(resp.body.decode("utf-8", "replace").splitlines())
            return _Robots(parser=parser, crawl_delay=_crawl_delay(parser, self.user_agent))
        return _Robots(reason="robots.txt answered with status %d" % resp.status)

    def robots_allow(self, target: Target, url: str) -> tuple[bool, str]:
        entry = self._robots_for(target, url)
        if entry.allow_all:
            return True, ""
        if entry.parser is None:
            return False, entry.reason
        return (True, "") if entry.parser.can_fetch(self.user_agent, url) else (False, "disallowed by robots.txt")

    # ---- one request, then the redirect loop -------------------------------------------------------------------------
    def _context(self) -> ssl.SSLContext:
        if self._ssl_context is None:
            self._ssl_context = ssl.create_default_context()
        return self._ssl_context

    def _headers(self) -> dict[str, str]:
        return {"User-Agent": self.user_agent, "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,application/pdf;q=0.8,*/*;q=0.1",
                "Accept-Encoding": "gzip, deflate", "Connection": "close"}

    def _request(self, target: Target, url: str, max_bytes: int) -> Response:
        deadline = time.monotonic() + self.timeout
        conn: Optional[http.client.HTTPConnection] = None
        try:
            for ip in target.ips:
                conn = (_PinnedHTTPS(target.host, target.port, ip, self.timeout, self._context()) if target.scheme == "https"
                        else _PinnedHTTP(target.host, target.port, ip, self.timeout))
                try:
                    conn.connect()
                    break
                except ssl.SSLError:
                    raise FetchError("TLS handshake failed", url) from None
                except OSError:
                    conn.close()
                    conn = None
            if conn is None:
                raise FetchError("could not connect", url)
            conn.request("GET", target.path, headers=self._headers())
            resp = conn.getresponse()
            headers: dict[str, str] = {}
            for k, v in resp.getheaders():
                headers.setdefault(k.lower(), v)
            if resp.status >= 300:                                   # redirects and errors: the body is of no use
                return Response(url, resp.status, headers)
            length = headers.get("content-length", "")
            if length.strip().isdigit() and int(length) > max_bytes:
                return Response(url, resp.status, headers, too_large=True)
            chunks, total = [], 0
            while True:
                if time.monotonic() > deadline:
                    raise FetchError("timed out", url)
                chunk = resp.read(min(65536, max_bytes + 1 - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
                if total > max_bytes:
                    return Response(url, resp.status, headers, too_large=True)
            body = b"".join(chunks)
        except FetchFailure:
            raise
        except TimeoutError:
            raise FetchError("timed out", url) from None
        except ssl.SSLError:
            raise FetchError("TLS error", url) from None
        except (OSError, http.client.HTTPException):
            raise FetchError("network error", url) from None
        finally:
            if conn is not None:
                conn.close()
        try:
            body = _decompress(body, headers.get("content-encoding", ""), max_bytes)
        except _TooLarge:
            return Response(url, resp.status, headers, too_large=True)
        except (zlib.error, ValueError):
            raise FetchError("body could not be decoded", url) from None
        return Response(url, resp.status, headers, body)

    def get(self, url: str, *, max_bytes: Optional[int] = None, robots: bool = True) -> Response:
        """GET with redirects followed here: every hop passes the url checks, the address checks, robots.txt and the spacing again."""
        limit = max_bytes or self.max_bytes
        current = url
        for hop in range(self.max_redirects + 1):
            target = self.check_url(current)
            if robots:
                allowed, why = self.robots_allow(target, current)
                if not allowed:
                    raise Refused(why, current)
            self._wait_turn(target.host)
            resp = self._request(target, current, limit)
            if resp.status not in REDIRECT_CODES:
                return resp
            location = resp.headers.get("location", "").strip()
            if not location:
                raise FetchError("redirect without a location", current)
            if hop == self.max_redirects:
                raise FetchError("too many redirects", current)
            current = urljoin(current, location)
        raise FetchError("too many redirects", current)          # not reached


def _crawl_delay(parser: robotparser.RobotFileParser, agent: str) -> Optional[float]:
    try:
        value = parser.crawl_delay(agent)
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


class _TooLarge(Exception):
    pass


def _decompress(body: bytes, encoding: str, limit: int) -> bytes:
    enc = encoding.strip().lower()
    if enc in ("", "identity"):
        return body
    if enc in ("gzip", "x-gzip"):
        wbits = 16 + zlib.MAX_WBITS
    elif enc == "deflate":
        wbits = zlib.MAX_WBITS if body[:1] and (body[0] & 0x0F) == 8 else -zlib.MAX_WBITS
    else:
        raise ValueError("unsupported content encoding")
    d = zlib.decompressobj(wbits)
    out = d.decompress(body, limit + 1)
    if len(out) > limit or d.unconsumed_tail:
        raise _TooLarge()
    return out


# ============================================================================================================== text extraction
_SKIP_TAGS = frozenset({"script", "style", "nav", "header", "footer", "aside", "form", "noscript", "template", "svg", "iframe"})
_RESCUE_SKIP = frozenset({"script", "style", "noscript", "template", "svg", "iframe"})
_BLOCK_TAGS = frozenset({"p", "div", "section", "article", "main", "li", "ul", "ol", "dl", "dt", "dd", "table", "tr", "td", "th", "caption", "h1", "h2",
                         "h3", "h4", "h5", "h6", "blockquote", "pre", "figure", "figcaption", "hr", "address", "details", "summary", "body", "html"})
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class _TextExtractor(html.parser.HTMLParser):
    def __init__(self, skip: frozenset[str]):
        super().__init__(convert_charrefs=True)
        self.skip = skip
        self.paras: list[str] = []
        self.cur: list[str] = []
        self.stack: list[str] = []
        self.title: list[str] = []
        self.in_title = False

    def flush(self) -> None:
        text = " ".join("".join(self.cur).split())
        self.cur = []
        if text:
            self.paras.append(text)

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if self.stack:
            if tag in self.skip:
                self.stack.append(tag)
            return
        if tag in self.skip:
            self.flush()
            self.stack.append(tag)
        elif tag == "title":
            self.in_title = True
        elif tag == "br":
            self.cur.append(" ")
        elif tag in _BLOCK_TAGS:
            self.flush()

    def handle_endtag(self, tag: str) -> None:
        if self.stack:
            if tag in self.stack:
                while self.stack and self.stack.pop() != tag:
                    pass
            return
        if tag == "title":
            self.in_title = False
        elif tag in _BLOCK_TAGS:
            self.flush()

    def handle_data(self, data: str) -> None:
        if self.stack:
            return
        (self.title if self.in_title else self.cur).append(data)


def _html_pass(markup: str, skip: frozenset[str]) -> tuple[str, int]:
    parser = _TextExtractor(skip)
    try:
        parser.feed(markup)
        parser.close()
    except Exception:                                                  # malformed markup: keep what was read
        pass
    parser.flush()
    paras = parser.paras
    title = " ".join("".join(parser.title).split())
    if title and (not paras or paras[0] != title):
        paras = [title] + paras
    text = "\n\n".join(paras)
    return text, len(text.split())


def html_to_text(markup: str) -> str:
    """Visible text of a page: script, style, nav, header, footer, aside, form and noscript dropped, the title kept, paragraph breaks kept,
    whitespace collapsed. A page that is almost empty after that while those parts hold much more text (the whole page sits inside a form,
    say) is read again keeping them."""
    markup = _CONTROL.sub("", markup)
    text, words = _html_pass(markup, _SKIP_TAGS)
    if words < MIN_TEXT_WORDS:
        again, more = _html_pass(markup, _RESCUE_SKIP)
        if more > 4 * words + 60:                                      # only when the dropped parts hold most of the page
            return again
    return text


def _plain_to_text(text: str, join_lines: bool = False) -> str:
    text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n\n"))
    if join_lines:
        text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


_META_CHARSET = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([\w.\-:]+)""", re.I)
_CT_CHARSET = re.compile(r"""charset\s*=\s*["']?\s*([\w.\-:]+)""", re.I)


def decode_body(body: bytes, content_type: str = "", sniff_meta: bool = False) -> str:
    """Bytes to text: a byte-order mark wins, then the declared charset, then a <meta> tag (HTML), then utf-8; undecodable bytes become U+FFFD."""
    if body.startswith(codecs.BOM_UTF8):
        return body[3:].decode("utf-8", "replace")
    if body.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return body.decode("utf-16", "replace")
    names = []
    m = _CT_CHARSET.search(content_type or "")
    if m:
        names.append(m.group(1))
    if sniff_meta:
        m2 = _META_CHARSET.search(body[:4096])
        if m2:
            names.append(m2.group(1).decode("ascii", "replace"))
    for name in names:
        try:
            return body.decode(codecs.lookup(name).name, "replace")
        except (LookupError, ValueError):
            continue
    return body.decode("utf-8", "replace")


def _kind_of(content_type: str, body: bytes) -> Optional[str]:
    main = (content_type or "").split(";")[0].strip().lower()
    if main in ("text/html", "application/xhtml+xml"):
        return "html"
    if main == "text/plain":
        return "text"
    if main in ("application/pdf", "application/x-pdf"):
        return "pdf"
    if main in ("", "application/octet-stream", "binary/octet-stream"):
        if body[:5] == b"%PDF-":
            return "pdf"
        head = body[:2048].lstrip().lower()
        if head.startswith(b"<!doctype html") or b"<html" in head:
            return "html"
    return None


def pdf_to_text(data: bytes, workdir: Any, timeout: Optional[float] = None) -> tuple[Optional[str], str]:
    """-> (text, "") or (None, reason). Uses `pdftotext` (poppler) when it is installed: an argument list, no shell, stdout only. The PDF is
    written to a scratch folder inside the cache and removed again."""
    exe = shutil.which("pdftotext")
    if not exe:
        return None, "pdftotext is not installed"
    if workdir is None:
        return None, "no work folder for the PDF"
    work = Path(workdir)
    work.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=str(work)) as tmp:
        src = Path(tmp) / "in.pdf"
        src.write_bytes(data)
        try:
            proc = subprocess.run([exe, "-q", "-enc", "UTF-8", "-nopgbrk", str(src), "-"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, timeout=timeout if timeout is not None else PDFTOTEXT_TIMEOUT_S, shell=False, check=False,
                                  env={"LC_ALL": "C"})
        except subprocess.TimeoutExpired:
            return None, "pdftotext timed out"
        except OSError:
            return None, "pdftotext could not run"
    if proc.returncode != 0:
        return None, "pdftotext failed"
    return _plain_to_text(proc.stdout[: MAX_TEXT_CHARS * 4].decode("utf-8", "replace")[:MAX_TEXT_CHARS], join_lines=True), ""


def extract_text(body: bytes, content_type: str, workdir: Any = None) -> tuple[str, str, str]:
    """-> (status, text, error). status is ok, unsupported or pdf_not_extracted."""
    kind = _kind_of(content_type, body)
    if kind == "html":
        text = html_to_text(decode_body(body, content_type, sniff_meta=True))
    elif kind == "text":
        text = _plain_to_text(decode_body(body, content_type))
    elif kind == "pdf":
        got, why = pdf_to_text(body, workdir)
        if got is None:
            return "pdf_not_extracted", "", why
        text = got
    else:
        return "unsupported", "", "content type is not html, plain text or pdf"
    text = text[:MAX_TEXT_CHARS]
    if not text.strip():
        return "unsupported", "", "no text could be extracted"
    return "ok", text, ""


# ============================================================================================================== one page, many pages
def _entry(url: str, status: str, *, final_url: str = "", http_status: Optional[int] = None, content_type: str = "", nbytes: int = 0,
           text: str = "", error: str = "") -> dict[str, Any]:
    return {"url": url, "final_url": final_url, "status": status, "http_status": http_status, "content_type": content_type,
            "fetched_at": _utc_now(), "bytes": nbytes, "text_sha256": sha256_text(text) if text else "", "text": text, "error": error}


def fetch_page(url: str, policy: UrlPolicy, workdir: Any = None) -> dict[str, Any]:
    """One URL to one cache entry. Never raises: every failure is an entry with a status and a short reason (no page text)."""
    url = str(url or "").strip()
    try:
        resp = policy.get(url)
    except Refused as exc:
        return _entry(url, "blocked", final_url=exc.url, error=exc.reason)
    except FetchFailure as exc:
        return _entry(url, "error", final_url=exc.url, error=exc.reason)
    except Exception as exc:                                           # a bug must not stop a whole run
        return _entry(url, "error", error="unexpected %s" % type(exc).__name__)
    ctype = resp.headers.get("content-type", "")
    base = dict(final_url=resp.url, http_status=resp.status, content_type=ctype)
    try:
        if resp.too_large:
            return _entry(url, "too_large", **base, error="more than %d bytes" % policy.max_bytes)
        if not 200 <= resp.status < 300:
            return _entry(url, "http_error", **base, error="HTTP status %d" % resp.status)
        status, text, why = extract_text(resp.body, ctype, workdir)
        return _entry(url, status, **base, nbytes=len(resp.body), text=text, error=why)
    except Exception as exc:
        return _entry(url, "error", **base, error="unexpected %s" % type(exc).__name__)


def fetch_all(urls: Iterable[str], cache: PageCache, policy: UrlPolicy, workers: int = 4, *, exclude: Any = None) -> dict[str, Any]:
    """Fetch every URL not yet in the cache (cache first, threads). Never raises. Returns counts only."""
    stats: dict[str, Any] = {"urls": 0, "cached": 0, "fetched": 0, "withheld": 0, "invalid": 0, "cache_write_failed": 0, "by_status": {}}
    try:
        held = as_exclude(exclude)
        todo: list[str] = []
        seen: set[str] = set()
        for u in urls:
            if not isinstance(u, str) or not u.strip():
                stats["invalid"] += 1
                continue
            key = PageCache.key(u)
            if key in seen:
                continue
            seen.add(key)
            stats["urls"] += 1
            if held and held.matches(url=u):
                stats["withheld"] += 1
            elif cache.has(u):
                stats["cached"] += 1
            else:
                todo.append(u)
        lock = threading.Lock()

        def one(u: str) -> None:
            entry = fetch_page(u, policy, cache.workdir())
            try:
                cache.put(entry)
            except Exception:
                with lock:
                    stats["cache_write_failed"] += 1
            with lock:
                stats["fetched"] += 1
                stats["by_status"][entry["status"]] = stats["by_status"].get(entry["status"], 0) + 1

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(int(workers), 16))) as pool:
            for fut in [pool.submit(one, u) for u in todo]:
                try:
                    fut.result()
                except Exception:
                    stats["by_status"]["error"] = stats["by_status"].get("error", 0) + 1
    except Exception:
        stats["internal_error"] = True
    stats["by_status"] = dict(sorted(stats["by_status"].items()))
    return stats


# ============================================================================================================== the passage filter
_TOKEN = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+")
STOPWORDS = frozenset("""a about after all also an and any are as at be been both but by can could did do does each for from had has have how i if in into is it its
may might more most no not of on only or other our over per she so some such than that the their them then there these they this those to up via vs was
we were what when which while who will with would you your""".split())


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall((text or "").lower()) if t not in STOPWORDS and (len(t) > 1 or t.isdigit())]


def _windows(n: int, size: int, overlap: int) -> list[tuple[int, int]]:
    if n <= size:
        return [(0, n)] if n else []
    step = max(1, size - overlap)
    out, start = [], 0
    while True:
        end = min(start + size, n)
        out.append((start, end))
        if end >= n:
            return out
        start += step


def _merged(chosen: Sequence[int], spans: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    groups: list[list[int]] = []
    for i in sorted(chosen):
        a, b = spans[i]
        if groups and a <= groups[-1][1]:
            groups[-1][1] = max(groups[-1][1], b)
        else:
            groups.append([a, b])
    return [(a, b) for a, b in groups]


def pick_passages(page_text: str, claim_text: str = "", cited_text: str = "", max_words: int = MAX_WORDS, k: int = TOP_K, *,
                  window: int = WINDOW_WORDS, overlap: int = WINDOW_OVERLAP) -> str:
    """The few passages of a page that matter for a claim. The page is cut into windows of ~120 words (30 overlap); each window is scored by the
    words it shares with the claim span and the cited text (lower case, stopwords dropped, a word counts the more the fewer windows hold it,
    and twice as much when the SOURCE's own cited text has it); the best `k` windows come back in page order, touching ones merged, joined with
    " […] ", at most `max_words` words in all. With no claim and no cited text, or no overlap at all, the first `max_words` words of the page."""
    words = (page_text or "").split()
    if not words or max_words < 1:
        return ""
    cited = set(_tokens(cited_text))
    query = set(_tokens(claim_text)) | cited
    if not query:
        return " ".join(words[:max_words])
    size = max(1, min(window, max_words))
    spans = _windows(len(words), size, min(overlap, size // 4))
    present = [set(_tokens(" ".join(words[a:b]))) & query for a, b in spans]
    df: dict[str, int] = {}
    for ts in present:
        for t in ts:
            df[t] = df.get(t, 0) + 1
    weight = {t: math.log(1 + len(spans) / n) * (2.0 if t in cited else 1.0) for t, n in df.items()}
    score = [sum(weight[t] for t in sorted(ts)) for ts in present]
    ranked = [i for i in sorted(range(len(spans)), key=lambda i: (-score[i], i)) if score[i] > 0]
    if not ranked:
        return " ".join(words[:max_words])
    chosen: list[int] = []
    for i in ranked:
        if len(chosen) >= max(1, k):
            break
        groups = _merged(chosen + [i], spans)
        if sum(b - a for a, b in groups) + len(groups) - 1 <= max_words:
            chosen.append(i)
    return (" %s " % PASSAGE_GAP).join(" ".join(words[a:b]) for a, b in _merged(chosen, spans))


# ============================================================================================================== the source views
def is_meatcode(rec: dict[str, Any]) -> bool:
    return (str(rec.get("arm") or "") == "meatcode" or str(rec.get("vendor") or "") == "meatcode"
            or str(rec.get("cell_id") or "").startswith("meatcode:") or str(rec.get("cell_id") or "").startswith("oracle:"))


def cell_kind(rec: dict[str, Any]) -> str:
    """"model" (a vendor's own web search), "graph" (the MeatCODE graph cell) or "classic" (every other MeatCODE cell, also an unknown one)."""
    if not is_meatcode(rec):
        return "model"
    cid = str(rec.get("cell_id") or "")
    return "graph" if (rec.get("settings") or {}).get("cell") == "graph" or "graph" in cid.split(":") else "classic"


def source_ids(rec: dict[str, Any]) -> list[str]:
    """The ids the answer cites, by the rule of score_run.source_views: a MeatCODE answer's own ids when the list fits, else 1.. in order."""
    ids = (rec.get("settings") or {}).get("source_ids_in_order")
    rows = rec.get("sources") or []
    use = ids if isinstance(ids, list) and len(ids) == len(rows) else [i + 1 for i in range(len(rows))]
    return [str(u) for u in use]


def _source_doi(s: dict[str, Any]) -> Optional[str]:
    return normalise_doi(s.get("doi")) or normalise_doi(doi_from_url(str(s.get("url") or "")))


def _claim_anchors(rec: dict[str, Any], url: str) -> tuple[str, str]:
    """(claim text, cited text) of every citation that points at this source: the span of the ANSWER the citation is attached to (OpenAI,
    Google) and the up-to-150-characters of the SOURCE (Anthropic)."""
    want = _url_key(url) if url else ""
    claims: list[str] = []
    cites: list[str] = []
    for c in rec.get("citations") or []:
        if not want or not isinstance(c, dict) or _url_key(str(c.get("url") or "")) != want:
            continue
        for field_name, bucket in (("claim_text", claims), ("cited_text", cites)):
            v = str(c.get(field_name) or "").strip()
            if v and v not in bucket:
                bucket.append(v)
    return " ".join(claims), " ".join(cites)


_NUM_CITE = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")


def _marker_sentences(answer: str, sid: str) -> str:
    """The sentences of a MeatCODE answer that carry the marker [sid]: the claim a numbered source is cited for."""
    hits = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", answer or ""):
        if any(sid in re.split(r"\s*[,;]\s*", m.group(1)) for m in _NUM_CITE.finditer(sentence)):
            hits.append(sentence.strip())
    return " ".join(hits)


def build_source_views(rec: dict[str, Any], cache: Optional[PageCache], *, exclude: Any = None,
                       provider: Optional[Callable[[dict[str, Any], int], Optional[str]]] = None, allow_web_fetch: bool = False,
                       max_words: int = MAX_WORDS) -> tuple[tuple[recipes.SourceView, ...], dict[str, int]]:
    """The sources of one answers.jsonl row as the recipes see them, with the text the passage filter picked. NEVER fetches anything.

    Ids, urls and titles follow score_run.source_views. Where the text comes from depends on the cell (see the module docstring). `provider(rec,
    i)` gets the 0-based position of the source in rec["sources"] and returns its text or None. A held-back source gets an EMPTY text and neither
    the cache nor the provider is read for it. -> (views, counts); the counts never hold text."""
    held = as_exclude(exclude)
    kind = cell_kind(rec)
    rows = [s if isinstance(s, dict) else {} for s in (rec.get("sources") or [])]
    ids = source_ids(rec)
    stats = {"sources": 0, "with_text": 0, "no_text": 0, "withheld": 0, "cache_miss": 0, "not_fetchable": 0, "no_claim_anchor": 0, "provider_failed": 0}
    views: list[recipes.SourceView] = []
    for i, s in enumerate(rows):
        sid, url, title = ids[i], str(s.get("url") or ""), str(s.get("title") or "")
        stats["sources"] += 1
        if held.matches(url=url, doi=s.get("doi"), title=title):
            stats["withheld"] += 1
            views.append(recipes.SourceView(sid, url, title))
            continue
        claim, cited = _claim_anchors(rec, url)
        if kind != "model" and not claim and not cited:
            claim = _marker_sentences(str(rec.get("answer_text") or ""), sid)
        if not claim and not cited:
            stats["no_claim_anchor"] += 1
        raw: Optional[str] = None
        if kind != "model" and provider is not None:
            try:
                raw = provider(rec, i)
            except Exception:
                stats["provider_failed"] += 1
        if (raw is None or not str(raw).strip()) and cache is not None and (kind == "model" or (kind == "graph" and allow_web_fetch)):
            raw = None
            doi = _source_doi(s)
            where = url if kind == "model" else (doi_url(doi) if doi else "")
            if where and not (kind == "graph" and held.matches(url=where, doi=doi)):
                entry = cache.get(where)
                if entry is None:
                    stats["cache_miss"] += 1
                elif entry.get("status") != "ok":
                    stats["not_fetchable"] += 1
                elif held.matches(url=entry.get("final_url") or ""):
                    stats["withheld"] += 1
                    views.append(recipes.SourceView(sid, url, title))
                    continue
                else:
                    raw = str(entry.get("text") or "")
        text = pick_passages(str(raw), claim, cited, max_words) if raw and str(raw).strip() else ""
        stats["with_text" if text.strip() else "no_text"] += 1
        views.append(recipes.SourceView(sid, url, title, text))
    return tuple(views), stats


# ============================================================================================================== the private full-text provider
class FulltextProvider:
    """A `provider` for build_source_views: normalised DOI -> full text, from a PRIVATE local jsonl file (one object per line with at least `doi`
    and `full_text`). A DOI the file does not hold gives None (the source has no text, the recipe reads it as unscorable). A DOI that is also in
    `exclude` is dropped when the file is read: held back wins."""

    def __init__(self, path: Any, exclude: Any = None):
        held = as_exclude(exclude)
        self.texts: dict[str, str] = {}
        self.stats = {"papers": 0, "dropped_held_back": 0, "skipped": 0}
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except ValueError:
                    self.stats["skipped"] += 1
                    continue
                doi = normalise_doi(obj.get("doi")) if isinstance(obj, dict) else None
                text = obj.get("full_text") if isinstance(obj, dict) else None
                if not doi or not isinstance(text, str) or not text.strip():
                    self.stats["skipped"] += 1
                elif held.has_doi(doi):
                    self.stats["dropped_held_back"] += 1
                elif doi not in self.texts:
                    self.texts[doi] = text
                    self.stats["papers"] += 1

    def __len__(self) -> int:
        return len(self.texts)

    def __call__(self, rec: dict[str, Any], index: int) -> Optional[str]:
        rows = rec.get("sources") or []
        if not isinstance(index, int) or not 0 <= index < len(rows) or not isinstance(rows[index], dict):
            return None
        doi = _source_doi(rows[index])
        return self.texts.get(doi) if doi else None


def fulltext_file_provider(path: Any, exclude: Any = None) -> FulltextProvider:
    return FulltextProvider(path, exclude)


# ============================================================================================================== the fetch command
def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def collect_fetch_urls(rows: Iterable[dict[str, Any]], *, exclude: Any = None, cited_only: bool = False,
                       allow_web_fetch: bool = False) -> tuple[list[str], dict[str, int]]:
    """The unique URLs the fetch command would fetch. Model cells: the source urls of answers with status ok (the sources the vendor returned, or
    only the cited ones with cited_only). The MeatCODE graph cell: https://doi.org/<doi> of its sources, ONLY with allow_web_fetch. The MeatCODE
    classic cells: never. Held-back sources are left out."""
    held = as_exclude(exclude)
    latest: dict[str, dict[str, Any]] = {}
    for i, rec in enumerate(rows):
        latest[str(rec.get("trace_id") or "row%d" % i)] = rec
    stats = {"answers": 0, "urls": 0, "withheld": 0, "not_http": 0, "classic_skipped": 0, "graph_skipped": 0}
    urls: dict[str, str] = {}
    for rec in latest.values():
        if rec.get("status") != "ok" or not str(rec.get("answer_text") or "").strip():
            continue
        kind = cell_kind(rec)
        if kind == "classic":
            stats["classic_skipped"] += 1
            continue
        if kind == "graph" and not allow_web_fetch:
            stats["graph_skipped"] += 1
            continue
        stats["answers"] += 1
        cited = {_url_key(str(c.get("url") or "")) for c in rec.get("citations") or [] if isinstance(c, dict)}
        for s in rec.get("sources") or []:
            if not isinstance(s, dict):
                continue
            url = str(s.get("url") or "").strip()
            if held.matches(url=url, doi=s.get("doi"), title=s.get("title")):
                stats["withheld"] += 1
                continue
            if kind == "graph":
                doi = _source_doi(s)
                url = doi_url(doi) if doi else ""
                if not url:
                    continue
                if held.matches(url=url, doi=doi):
                    stats["withheld"] += 1
                    continue
            elif cited_only and _url_key(url) not in cited:
                continue
            if urlsplit(url).scheme.lower() not in ("http", "https"):
                stats["not_http"] += 1
                continue
            urls.setdefault(PageCache.key(url), url)
    stats["urls"] = len(urls)
    return list(urls.values()), stats


def _hosts(urls: Iterable[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for u in urls:
        try:
            host = (urlsplit(u).hostname or "").lower()
        except ValueError:
            host = ""
        counts[host or "(no host)"] = counts.get(host or "(no host)", 0) + 1
    return counts


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m benchmark.pages", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="fetch the pages of the model cells' sources into the private cache")
    f.add_argument("--answers", required=True, help="a run folder (with answers.jsonl) or an answers.jsonl file")
    f.add_argument("--cache", help="cache folder (default <run>/pages)")
    f.add_argument("--workers", type=int, default=4)
    f.add_argument("--exclude-file", help="private text file: one held-back DOI, url or host per line")
    f.add_argument("--exclude-manifest", help="private corpus manifest (JSON): the papers marked excluded are held back")
    f.add_argument("--cited-only", action="store_true", help="model cells: fetch only the sources that the answer cites")
    f.add_argument("--allow-web-fetch", action="store_true", help="also fetch the graph cell's papers by DOI from the web (off by default)")
    f.add_argument("--live", action="store_true", help="really fetch (without it: only count, no network)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    if not 1 <= args.workers <= 16:
        sys.stderr.write("--workers must be 1 to 16.\n")
        return 2
    src = Path(args.answers)
    answers_path = src / "answers.jsonl" if src.is_dir() else src
    try:
        rows = _read_jsonl(answers_path)
        if not rows:
            raise ValueError("no answers found in %s" % answers_path)
        held = ExcludeSet()
        if args.exclude_file:
            held = held | load_exclude(args.exclude_file)
        if args.exclude_manifest:
            held = held | load_manifest_exclude(args.exclude_manifest)
    except (OSError, ValueError) as exc:
        sys.stderr.write("STOPPED: %s\n" % (str(exc) if isinstance(exc, ValueError) and not isinstance(exc, UnicodeError)
                                             else "%s %s" % (type(exc).__name__, getattr(exc, "filename", "") or "")))
        return 2
    cache = PageCache(args.cache) if args.cache else PageCache(answers_path.parent / "pages")
    urls, st = collect_fetch_urls(rows, exclude=held, cited_only=args.cited_only, allow_web_fetch=args.allow_web_fetch)
    todo = [u for u in urls if not cache.has(u)]
    hosts = _hosts(todo)
    print("%s · %d unique URL(s) from %d answer(s) · %d already in the cache · %d held back · %d not http(s) · MeatCODE classic answers skipped: %d%s · cache %s" % (
        "LIVE" if args.live else "DRY RUN (no network)", st["urls"], st["answers"], len(urls) - len(todo), st["withheld"], st["not_http"],
        st["classic_skipped"], "" if args.allow_web_fetch else " · graph answers skipped: %d" % st["graph_skipped"], cache.folder))
    if not args.live:
        print("would fetch %d URL(s) on %d host(s):" % (len(todo), len(hosts)))
        ranked = sorted(hosts.items(), key=lambda kv: (-kv[1], kv[0]))
        for host, n in ranked[:25]:
            print("  %-50s %5d" % (host, n))
        if len(ranked) > 25:
            print("  ... and %d more host(s)" % (len(ranked) - 25))
        if ranked:
            print("the slowest host needs about %d s at the %.1f s spacing. Add --live to fetch." % (math.ceil(ranked[0][1] * MIN_HOST_INTERVAL_S), MIN_HOST_INTERVAL_S))
        return 0
    stats = fetch_all(urls, cache, UrlPolicy(), workers=args.workers, exclude=held)
    print("fetched %d, from the cache %d, held back %d, invalid %d, cache write failures %d · by status: %s" % (
        stats["fetched"], stats["cached"], stats["withheld"], stats["invalid"], stats["cache_write_failed"], json.dumps(stats["by_status"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
