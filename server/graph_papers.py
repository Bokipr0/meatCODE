# Last updated: 2026-12-21 23:16 UTC · Claude (Sonnet 5.5, advisory) · NEW (D92): graph document names -> corpus papers, so the Graph Oracle can cite a paper by its corpus number
"""Graph document names -> corpus papers.

The knowledge graph names every document it was built from: "doi-" + the first 20 hex characters of SHA-256 of the
DOI + ".txt" (the DOI itself is not stored), "<corpus number>.tei.xml" for a few papers read through GROBID, or a plain
file name (a book, a loose PDF). This module turns such a name into the corpus row it is, so that an answer can cite a
paper by its corpus number instead of a graph label.

Three routes to the same source, strongest first (the same as the benchmark's source maps, pipeline/benchmark_corpus.py):
the DOI of the source row; the DOI of a stored PDF whose source row has none (source_pdfs); a doi.org address in the
source's url. A document with no corpus row gets a synthetic number from 900001, labelled, numbered per reply.

The database reader is passed in (the server's pg_rows): `run(sql, params) -> list of dict rows`. Read-only, one small
read of the sources table (about 800 rows), remembered for ten minutes.
"""
import hashlib
import re
import threading
import time
from pathlib import PurePosixPath

SYNTHETIC_START = 900001
TTL_SECONDS = 600
_DOI_PREFIX = re.compile(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', re.I)
_HASHED = re.compile(r'^doi-([0-9a-f]{20})\.txt$')
_NUMBERED = re.compile(r'^(\d+)\.tei\.xml$')
_LOCK = threading.Lock()
_CACHE = {}


def normalise_doi(value):
    """Lower case, trimmed, without a resolver prefix; None for an empty value (same rule as the corpus manifest)."""
    if not value:
        return None
    doi = _DOI_PREFIX.sub('', str(value).strip()).strip().lower()
    return doi or None


def doi_hash(doi):
    """The knowledge graph names a document "doi-" + the first 20 hex characters of SHA-256 of the DOI."""
    return hashlib.sha256(doi.encode('utf-8')).hexdigest()[:20]


def file_name(path):
    """The name of a graph document from the path LightRAG stored with it ("<SEP>" parts are split by the caller)."""
    return PurePosixPath(str(path or '').strip()).name


def _paper(row, doi=None):
    doi = normalise_doi(row.get('doi')) or doi
    return dict(id=int(row['id']), title=str(row.get('title') or ''), year=row.get('year'), journal=row.get('journal') or None,
                doi=doi, url=('https://doi.org/' + doi) if doi else (row.get('url') or None))


def build_index(run):
    """-> dict(by_id={number: paper}, by_hash={20 hex: paper}). Raises when the sources table cannot be read."""
    rows = run('SELECT id, name AS title, year, COALESCE(journal, venue) AS journal, doi, url FROM sources', ())
    by_id, by_hash = {}, {}
    for row in rows:
        paper = _paper(row)
        by_id[paper['id']] = paper
        if paper['doi']:
            by_hash.setdefault(doi_hash(paper['doi']), paper)
    try:                                              # a stored PDF names the DOI of a source row that has none
        for row in run('SELECT doi, source_id FROM source_pdfs WHERE doi IS NOT NULL', ()):
            doi, source = normalise_doi(row.get('doi')), by_id.get(int(row.get('source_id') or 0))
            if doi and source:
                by_hash.setdefault(doi_hash(doi), dict(source, doi=source['doi'] or doi, url=source['url'] or 'https://doi.org/' + doi))
    except Exception:                                 # the table is optional (migration 0038): the other routes still work
        pass
    for row in rows:                                  # a doi.org address in the source's own url
        url = str(row.get('url') or '')
        doi = normalise_doi(url) if 'doi.org/' in url.lower() else None
        if doi and int(row['id']) in by_id:
            source = by_id[int(row['id'])]
            by_hash.setdefault(doi_hash(doi), dict(source, doi=source['doi'] or doi))
    return dict(by_id=by_id, by_hash=by_hash)


def get_index(run, now=None):
    """The index, read at most once per TTL_SECONDS (a slow read never blocks other requests)."""
    now = time.time() if now is None else now
    with _LOCK:
        hit = _CACHE.get('index')
        if hit and now - hit[0] < TTL_SECONDS:
            return hit[1]
    index = build_index(run)
    with _LOCK:
        _CACHE['index'] = (now, index)
    return index


def forget():
    with _LOCK:
        _CACHE.clear()


class Resolver:
    """One per reply: graph file name(s) -> papers. A document the corpus does not hold gets a synthetic number
    (900001 and up, first come first served in this reply) and `synthetic=True`."""

    def __init__(self, index):
        self.by_id, self.by_hash = index['by_id'], index['by_hash']
        self._synthetic = {}

    def one(self, name):
        name = file_name(name)
        if not name or name == 'unknown_source':
            return None
        hashed, numbered = _HASHED.match(name), _NUMBERED.match(name)
        if hashed and hashed.group(1) in self.by_hash:
            return self.by_hash[hashed.group(1)]
        if numbered and int(numbered.group(1)) in self.by_id:
            return self.by_id[int(numbered.group(1))]
        if name not in self._synthetic:
            label = 'doi-' + hashed.group(1)[:8] if hashed else name[:80]
            self._synthetic[name] = dict(id=SYNTHETIC_START + len(self._synthetic), title='(document not in the corpus table) ' + label,
                                         year=None, journal=None, doi=None, url=None, synthetic=True)
        return self._synthetic[name]

    def resolve(self, file_path):
        """All papers named by a LightRAG file_path ("<SEP>" separates several), without repeats, in order."""
        found = []
        for part in str(file_path or '').split('<SEP>'):
            paper = self.one(part)
            if paper and all(paper['id'] != p['id'] for p in found):
                found.append(paper)
        return found
