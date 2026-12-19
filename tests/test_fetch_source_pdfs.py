# Last updated: 2026-12-19 UTC · Claude (Haiku 5.5) · adds OpenAlex lookup, exact title+year match and cache-only (--no-db) run tests · 2026-11-30 UTC · Claude (Fable 5.2) · pipeline/fetch_source_pdfs.py — lookups, download rules, safety (no network, no database)
import email.message
import io
import json
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import fetch_source_pdfs as f

PDF = b"%PDF-1.4\n" + b"/Type /Page\n" * 3 + b"x" * 6000 + b"\n%%EOF\n"
ONE_PAGE = b"%PDF-1.4\n/Type /Pages\n/Type /Page\n" + b"x" * 6000 + b"\n%%EOF\n"


class Raw:
    def __init__(self, url, body, ctype="application/pdf"):
        self._url, self._body, self.status = url, body, 200
        self.headers = email.message.Message()
        self.headers["content-type"] = ctype

    def read(self, n=-1):                                    # a stream: each call hands out the next piece
        piece = self._body[:n] if n and n > 0 else self._body
        self._body = self._body[len(piece):]
        return piece

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Web:
    """A tiny scripted internet: {substring of the (unquoted) URL: bytes | dict (JSON) | str (HTML) | int (HTTP error)}."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def open(self, request, timeout=None):
        url = request.full_url
        self.calls.append((url, {k.lower(): v for k, v in request.header_items()}))
        for key, answer in self.routes.items():
            if key in urllib.parse.unquote(url):
                if isinstance(answer, int):
                    raise urllib.error.HTTPError(url, answer, "x", email.message.Message(), io.BytesIO(b""))
                if isinstance(answer, dict):
                    return Raw(url, json.dumps(answer).encode(), "application/json")
                if isinstance(answer, str):
                    return Raw(url, answer.encode(), "text/html")
                return Raw(url, answer)
        raise urllib.error.HTTPError(url, 404, "x", email.message.Message(), io.BytesIO(b""))


def http(routes):
    web = Web(routes)
    return f.Http(email="me@uni.test", delay=0, opener=web, sleep=lambda s: None), web


class FakeBranch:
    def __init__(self, name, sources, size=100.0):
        self.name, self.rows, self.saved, self.failures, self.size = name, sources, {}, {}, size

    def size_mb(self):
        return self.size

    def save(self, source_id, identity, data, info):
        row = self.rows.get(source_id)
        if not row or f.source_identity(row) != identity:
            return False
        self.saved[source_id] = (data, dict(info))
        return True

    def note_failure(self, source_id, status, detail):
        self.failures[source_id] = (status, detail)


def options(tmp, **over):
    base = dict(apply=True, university=False, email="me@uni.test", cache_dir=Path(tmp), max_pdf_mb=60, max_db_mb=950.0, text=False)
    base.update(over)
    return SimpleNamespace(**base)


OPEN = {"is_oa": True, "oa_status": "gold", "best_oa_location": {"url_for_pdf": "https://open.test/a.pdf", "license": "cc-by"}, "oa_locations": []}
CLOSED = {"is_oa": False, "oa_status": "closed", "best_oa_location": None, "oa_locations": []}
SRC = {"id": 3, "doi": "10.3390/Foods1", "url": "https://doi.org/10.3390/foods1", "name": "n"}


class IdentifierTests(unittest.TestCase):
    def test_doi_from_field_or_doi_link_and_nothing_else(self):
        self.assertEqual(f.normalize_doi(" https://doi.org/10.1016/J.FoodChem.2025.1 "), "10.1016/j.foodchem.2025.1")
        self.assertEqual(f.normalize_doi(None, "http://dx.doi.org/10.3390/foods1."), "10.3390/foods1")
        self.assertEqual(f.normalize_doi("doi: 10.1002/jsfa.7"), "10.1002/jsfa.7")
        self.assertEqual(f.normalize_doi("", "https://europepmc.org/article/MED/123"), "")
        self.assertEqual(f.normalize_doi("not a doi"), "")

    def test_europepmc_links(self):
        self.assertEqual(f.europepmc_ref("https://europepmc.org/article/MED/12345"), ("MED", "12345"))
        self.assertEqual(f.europepmc_ref("https://europepmc.org/articles/PMC777"), ("PMC", "PMC777"))
        self.assertIsNone(f.europepmc_ref("https://doi.org/10.1/x"))


class LookupTests(unittest.TestCase):
    def test_open_access_copy_comes_first_and_carries_its_licence(self):
        client, web = http({"api.unpaywall.org": OPEN, "europepmc/webservices": {"resultList": {"result": []}}})
        found = f.find(client, SRC, {}, "me@uni.test", university=True)
        self.assertEqual([(c.origin, c.access_basis) for c in found.candidates], [("unpaywall", "open_access"), ("publisher", "open_access")])
        self.assertEqual(found.candidates[0].license, "cc-by")
        self.assertIn("mailto:me@uni.test", web.calls[0][1]["user-agent"])                # identifies itself to the services

    def test_closed_paper_has_nothing_without_university_and_is_private_with_it(self):
        routes = {"api.unpaywall.org": CLOSED, "europepmc/webservices": {"resultList": {"result": []}}}
        self.assertEqual(f.find(http(routes)[0], SRC, {}, "me@uni.test", university=False).candidates, [])
        cands = f.find(http(routes)[0], {**SRC, "doi": "10.1016/j.x.1"}, {"ELSEVIER_API_KEY": "K", "WILEY_TDM_TOKEN": "W"}, "me@uni.test", True).candidates
        self.assertEqual([(c.origin, c.access_basis) for c in cands], [("elsevier_api", "institutional"), ("publisher", "institutional")])
        self.assertEqual(cands[0].headers, {"X-ELS-APIKey": "K"})                         # the key travels in a header, never in the URL
        self.assertNotIn("K", cands[0].url.split("doi/")[0])

    def test_europepmc_only_source_gains_its_doi_and_open_pdf(self):
        client, _ = http({"EXT_ID:123": {"resultList": {"result": [{"pmcid": "PMC9", "isOpenAccess": "Y", "doi": "10.5555/X", "license": "cc by"}]}},
                          "api.unpaywall.org": 404})
        found = f.find(client, {"id": 5, "doi": None, "url": "https://europepmc.org/article/MED/123"}, {}, "me@uni.test", False)
        self.assertEqual(found.doi, "10.5555/x")
        self.assertEqual([c.url for c in found.candidates], ["https://europepmc.org/articles/PMC9?pdf=render",
                                                             "https://europepmc.org/api/getPdf?pmcid=PMC9"])

    def test_europepmc_listed_open_pdfs_are_used_and_closed_ones_ignored(self):
        record = {"pmcid": "PMC9", "isOpenAccess": "Y", "license": "cc by", "fullTextUrlList": {"fullTextUrl": [
            {"availabilityCode": "OA", "documentStyle": "pdf", "url": "https://pub.test/open.pdf"},
            {"availabilityCode": "S", "documentStyle": "doi", "url": "https://doi.org/10.1/x"},
            {"availabilityCode": "OA", "documentStyle": "html", "url": "https://europepmc.org/articles/PMC9"}]}}
        client, _ = http({"europepmc/webservices": {"resultList": {"result": [record]}}, "api.unpaywall.org": 404})
        urls = [c.url for c in f.find(client, SRC, {}, "me@uni.test", False).candidates]
        self.assertEqual(urls, ["https://pub.test/open.pdf", "https://europepmc.org/articles/PMC9?pdf=render",
                                "https://europepmc.org/api/getPdf?pmcid=PMC9"])

    def test_a_refused_address_falls_through_to_the_next_open_one(self):
        lookup = f.Lookup(doi="10.1234/x", is_oa=True, candidates=[
            f.Candidate("https://europepmc.org/articles/PMC9?pdf=render", "europepmc", "open_access"),
            f.Candidate("https://europepmc.org/api/getPdf?pmcid=PMC9", "europepmc", "open_access")])
        data, used, status, _ = f.download(http({"pdf=render": 403, "api/getPdf": PDF})[0], lookup, 10**7)
        self.assertEqual((status, used.url), ("ok", "https://europepmc.org/api/getPdf?pmcid=PMC9"))


class DownloadTests(unittest.TestCase):
    def lookup(self, *cands, is_oa=None):
        return f.Lookup(doi="10.1/x", is_oa=is_oa, candidates=list(cands))

    def test_only_a_real_pdf_is_accepted(self):
        cand = f.Candidate("https://pub.test/pdf", "publisher", "institutional")
        for body, expected in (("<html>Sign in</html>", "no_access"), (b"%PDF-tiny", "no_access"), (403, "blocked")):
            data, used, status, detail = f.download(http({"pub.test/pdf": body})[0], self.lookup(cand), 10**7)
            self.assertIsNone(data)
            self.assertEqual(status, expected, body)
        data, used, status, _ = f.download(http({"pub.test/pdf": PDF})[0], self.lookup(cand), 10**7)
        self.assertEqual((data, status, used.origin), (PDF, "ok", "publisher"))

    def test_landing_page_advertises_the_pdf(self):
        page = '<meta content="/doi/pdf/x?a=1&amp;b=2" name="citation_pdf_url">'
        client, web = http({"pub.test/doi/pdf/x?a=1&b=2": PDF, "pub.test/article/x": page})
        data, used, status, _ = f.download(client, self.lookup(f.Candidate("https://pub.test/article/x", "publisher", "institutional", landing=True)), 10**7)
        self.assertEqual(status, "ok")
        self.assertTrue(used.url.endswith("/doi/pdf/x?a=1&b=2"))

    def test_elsevier_one_page_preview_is_not_stored_as_the_paper(self):
        cand = f.Candidate("https://api.elsevier.com/content/article/doi/10.1016/x", "elsevier_api", "institutional")
        data, _, status, detail = f.download(http({"api.elsevier.com": ONE_PAGE})[0], self.lookup(cand), 10**7)
        self.assertEqual((data, status), (None, "preview_only"))

    def test_too_large_file_is_left_alone(self):
        cand = f.Candidate("https://open.test/a.pdf", "unpaywall", "open_access")
        self.assertEqual(f.download(http({"open.test": PDF})[0], self.lookup(cand), 1000)[2], "too_large")

    def test_temporary_failures_are_retried_politely(self):
        answers, sleeps = [503, 503, PDF], []

        class Flaky:
            def open(self, request, timeout=None):
                answer = answers.pop(0)
                if isinstance(answer, int):
                    raise urllib.error.HTTPError(request.full_url, answer, "x", email.message.Message(), io.BytesIO(b""))
                return Raw(request.full_url, answer)
        response = f.Http(delay=0, opener=Flaky(), sleep=sleeps.append).get("https://x.test/a.pdf")
        self.assertTrue(response.is_pdf)
        self.assertEqual(len(sleeps), 2)


class SlowSiteTests(unittest.TestCase):
    def test_a_site_that_trickles_bytes_is_abandoned_instead_of_hanging(self):
        now = [0.0]

        class Drip:
            status, headers = 200, email.message.Message()
            def read1(self, n):
                now[0] += 30                                     # every piece takes half a minute
                return b"%PDF-" + b"x" * 10
            def geturl(self): return "https://slow.test/a.pdf"
            def __enter__(self): return self
            def __exit__(self, *a): return False

        class Opener:
            def open(self, request, timeout=None): return Drip()
        http = f.Http(delay=0, opener=Opener(), sleep=lambda s: None, clock=lambda: now[0])
        self.assertEqual(http.get("https://slow.test/a.pdf").status, 0)
        self.assertLess(now[0], 600)                             # bounded: three tries of about 90 s each

    def test_nothing_more_is_requested_once_the_source_is_out_of_time(self):
        calls = []

        class Opener:
            def open(self, request, timeout=None):
                calls.append(request.full_url)
                raise OSError("down")
        now = [0.0]
        http = f.Http(delay=0, opener=Opener(), sleep=lambda s: None, clock=lambda: now[0])
        http.deadline = -1.0
        self.assertEqual(http.get("https://x.test/a.pdf").status, 0)
        self.assertEqual(calls, [])

    def test_a_connection_left_idle_is_reopened_before_writing(self):
        class Conn:
            closed = False
            def close(self): self.closed = True
        first, opened = Conn(), []
        branch = f.Branch("dev", first, reopen=lambda: opened.append(Conn()) or opened[-1])
        branch.fresh()
        self.assertIs(branch.conn, first)
        branch.used -= 100
        branch.fresh()
        self.assertTrue(first.closed)
        self.assertIs(branch.conn, opened[0])


class ProcessTests(unittest.TestCase):
    ROUTES = {"api.unpaywall.org": OPEN, "europepmc/webservices": {"resultList": {"result": []}}, "open.test/a.pdf": PDF}

    def test_pdf_goes_to_every_branch_whose_row_is_the_same_paper_and_is_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            dev = FakeBranch("dev", {3: SRC})
            prod = FakeBranch("prod", {3: {**SRC, "doi": "10.9999/another-paper"}})
            client, web = http(self.ROUTES)
            row = f.process(SRC, {"dev": dev, "prod": prod}, client, options(tmp), {})
            self.assertEqual((row["status"], row["written_to"], row["access_basis"], row["license"]), ("stored", "dev", "open_access", "cc-by"))
            self.assertEqual(dev.saved[3][0], PDF)
            self.assertEqual(prod.saved, {})                                              # same id, different paper: never attached
            self.assertIn("different DOI", row["detail"])
            self.assertEqual((Path(tmp) / "3.pdf").read_bytes(), PDF)
            calls = len(web.calls)
            again = f.process(SRC, {"dev": FakeBranch("dev", {3: SRC})}, client, options(tmp), {})
            self.assertEqual((again["status"], len(web.calls)), ("stored", calls))        # second time: from the cache, no request

    def test_report_only_downloads_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            dev = FakeBranch("dev", {3: SRC})
            client, web = http(self.ROUTES)
            row = f.process(SRC, {"dev": dev}, client, options(tmp, apply=False), {})
            self.assertEqual(row["status"], "findable")
            self.assertEqual((dev.saved, dev.failures, list(Path(tmp).iterdir())), ({}, {}, []))
            self.assertFalse(any("open.test" in url for url, _ in web.calls))

    def test_failure_is_recorded_with_the_mode_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            dev = FakeBranch("dev", {3: SRC})
            routes = {"api.unpaywall.org": CLOSED, "europepmc/webservices": {"resultList": {"result": []}}, "doi.org": 403}
            self.assertEqual(f.process(SRC, {"dev": dev}, http(routes)[0], options(tmp), {})["status"], "not_open_access")
            self.assertFalse(dev.failures[3][1].startswith(f.UNIVERSITY_TAG))
            self.assertEqual(f.process(SRC, {"dev": dev}, http(routes)[0], options(tmp, university=True), {})["status"], "blocked")
            self.assertTrue(dev.failures[3][1].startswith(f.UNIVERSITY_TAG))

    def test_institutional_copy_in_the_cache_is_not_stored_by_an_open_access_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            f.cache_put(Path(tmp), 3, PDF, {"sha256": __import__("hashlib").sha256(PDF).hexdigest(), "access_basis": "institutional",
                                            "origin": "publisher", "doi": "10.3390/foods1"})
            dev = FakeBranch("dev", {3: SRC})
            row = f.process(SRC, {"dev": dev}, http({})[0], options(tmp), {})
            self.assertEqual((row["status"], dev.saved), ("skipped_private", {}))

    def test_stops_before_the_branch_size_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            dev = FakeBranch("dev", {3: SRC}, size=949.999)
            with self.assertRaises(f.StorageFull):
                f.process(SRC, {"dev": dev}, http(self.ROUTES)[0], options(tmp), {})
            self.assertEqual(dev.saved, {})


class SafetyTests(unittest.TestCase):
    def test_connection_addresses_come_from_the_right_files_and_must_differ(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / ".env").write_text("ANTHROPIC_API_KEY=x\nDATABASE_URL='postgresql://u:p@prod.host/db'\n")
            (repo / ".env.dev").write_text("# DATABASE_URL=commented\nDATABASE_URL=postgresql://u:p@dev.host/db\n")
            self.assertEqual(f.host_of(f.database_url("prod", {}, repo)), "prod.host")
            self.assertEqual(f.host_of(f.database_url("dev", {}, repo)), "dev.host")
            self.assertEqual(f.database_url("dev", {"MEATCODE_DEV_DATABASE_URL": "postgresql://x@other/db"}, repo), "postgresql://x@other/db")
            opened = []
            f.connect(["dev", "prod"], {}, repo, connector=lambda url: opened.append(url) or object())
            self.assertEqual(len(opened), 2)
            (repo / ".env.dev").write_text("DATABASE_URL=postgresql://u:p@prod.host/db\n")
            with self.assertRaises(SystemExit):
                f.connect(["dev", "prod"], {}, repo, connector=lambda url: object())
            with self.assertRaises(SystemExit):
                f.connect(["dev"], {}, Path(tmp) / "missing", connector=lambda url: object())

    def test_production_needs_a_typed_confirmation_before_anything_is_opened(self):
        opened, said = [], []
        code = f.main(["--apply", "--env", "both", "--email", "a@b.c"], environ={}, connector=lambda url: opened.append(url),
                      ask=lambda prompt: "yes", log=said.append)
        self.assertEqual((code, opened), (1, []))
        self.assertIn("Nothing was written", said[-1])

    def test_migration_is_additive_and_keeps_private_copies_out_of_the_shareable_view(self):
        sql = f.MIGRATION.read_text(encoding="utf-8")
        self.assertIn("REFERENCES sources(id) ON DELETE CASCADE", sql)
        self.assertIn("CHECK (access_basis IN ('open_access', 'institutional'))", sql)
        self.assertRegex(sql, r"VIEW source_pdfs_shareable AS[\s\S]+WHERE access_basis = 'open_access'")
        self.assertNotRegex(sql, r"(?im)^\s*(DROP|TRUNCATE|DELETE|UPDATE)\b")              # no statement removes or rewrites data
        self.assertNotIn("%", sql)


class OpenAlexAndCacheOnlyTests(unittest.TestCase):
    DOI = "10.1000/alpha.beta"
    TITLE = "Protein-Flavor Interactions in Plant Protein Food Matrix: Molecular Binding Mechanisms"

    def work(self, **extra):
        base = {"id": "https://openalex.org/W1", "title": self.TITLE, "publication_year": 2025,
                "doi": "https://doi.org/" + self.DOI, "open_access": {"is_oa": True, "oa_status": "green"},
                "best_oa_location": None,
                "locations": [
                    {"is_oa": True, "pdf_url": "https://repo.test/paper.pdf", "landing_page_url": "https://repo.test/paper",
                     "license": "cc-by", "source": {"display_name": "PubMed Central"}},
                    {"is_oa": True, "pdf_url": None, "landing_page_url": "https://pub.test/landing", "license": None,
                     "source": {"display_name": "Journal of Foods"}},
                    {"is_oa": False, "pdf_url": "https://closed.test/x.pdf", "landing_page_url": None,
                     "source": {"display_name": "Closed"}},
                ]}
        base.update(extra)
        return base

    def test_openalex_lists_every_open_location_with_its_licence_and_skips_closed_ones(self):
        h, _ = http({"api.openalex.org/works/https://doi.org/" + self.DOI: self.work()})
        lookup = f.Lookup(doi=self.DOI)
        f.openalex(h, self.DOI, lookup)
        self.assertEqual([(c.url, c.origin, c.license, c.landing) for c in lookup.candidates], [
            ("https://repo.test/paper.pdf", "openalex/pubmed-central", "cc-by", False),
            ("https://repo.test/paper", "openalex/pubmed-central", "cc-by", True),
            ("https://pub.test/landing", "openalex/journal-of-foods", "", True)])
        self.assertTrue(all(c.access_basis == "open_access" for c in lookup.candidates))
        self.assertTrue(lookup.is_oa)
        self.assertEqual((lookup.oa_status, lookup.title), ("green", self.TITLE))

    def test_unknown_doi_in_openalex_is_a_note_not_an_error(self):
        h, _ = http({"api.openalex.org/works/https://doi.org/" + self.DOI: 404})
        lookup = f.Lookup(doi=self.DOI)
        f.openalex(h, self.DOI, lookup)
        self.assertEqual(lookup.candidates, [])
        self.assertIn("openalex: DOI unknown", lookup.notes)

    def test_title_match_needs_the_exact_title_the_same_year_and_exactly_one_work(self):
        source = {"name": self.TITLE, "year": 2025, "doi": "", "url": ""}
        exact = self.work(doi="https://doi.org/10.2000/exact")
        cases = [
            ("exact title and year", [exact], "10.2000/exact"),
            ("same title, other year", [self.work(doi="https://doi.org/10.2000/exact", publication_year=2019)], ""),
            ("title differs by a word", [self.work(title=self.TITLE + " review", doi="https://doi.org/10.2000/exact")], ""),
            ("two exact matches", [exact, self.work(doi="https://doi.org/10.2000/other")], ""),
        ]
        for label, results, expected in cases:
            with self.subTest(label):
                h, _ = http({"api.openalex.org/works?search=": {"results": results}})
                lookup = f.Lookup(title=self.TITLE)
                f.openalex_by_title(h, source, lookup)
                self.assertEqual(lookup.doi, expected)

    def test_a_doi_source_is_looked_up_in_openalex_with_no_email_and_no_unpaywall_call(self):
        source = {"id": 7, "doi": self.DOI, "url": "", "name": self.TITLE, "year": 2025}
        h, web = http({"api.openalex.org/works/https://doi.org/" + self.DOI: self.work(), "europepmc": 404})
        lookup = f.find(h, source, {}, "", False)
        self.assertIn("openalex/pubmed-central", [c.origin for c in lookup.candidates])
        self.assertFalse(any("unpaywall" in url for url, _ in web.calls))

    def test_cache_only_run_saves_pdfs_remembers_failures_and_never_downloads_twice(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            sources_file = tmp / "sources.json"
            sources_file.write_text(json.dumps({"sources": [
                {"id": 1, "doi": self.DOI, "url": "", "name": self.TITLE, "year": 2025, "stored": False},
                {"id": 2, "doi": "10.1234/closed", "url": "", "name": "Closed paper", "year": 2019, "stored": False},
                {"id": 3, "doi": "10.1234/done", "url": "", "name": "Already in Neon", "year": 2020, "stored": True}],
                "attempts": {}}), encoding="utf-8")
            h, web = http({"api.openalex.org/works/https://doi.org/" + self.DOI: self.work(),
                           "repo.test/paper.pdf": PDF,
                           "api.openalex.org/works/https://doi.org/10.1234/closed": 404, "europepmc": 404})
            argv = ["--apply", "--no-db", "--sources-file", str(sources_file), "--cache-dir", str(tmp / "cache"),
                    "--no-text", "--delay", "0"]
            said = []
            with mock.patch.object(f, "OUT_DIR", tmp / "out"):
                self.assertEqual(f.main(argv, environ={}, http=h, log=said.append), 0)
                fetched = sum("repo.test/paper.pdf" in url for url, _ in web.calls)
                self.assertEqual(fetched, 1)
                self.assertEqual((tmp / "cache" / "1.pdf").read_bytes(), PDF)
                info = json.loads((tmp / "cache" / "1.json").read_text(encoding="utf-8"))
                self.assertEqual((info["origin"], info["access_basis"]), ("openalex/pubmed-central", "open_access"))
                failures = json.loads((tmp / "cache" / f.FAILURES_FILE).read_text(encoding="utf-8"))
                self.assertEqual(failures["2"]["status"], "no_access")
                self.assertTrue(any("no database (local cache only)" in line for line in said))
                f.main(argv, environ={}, http=h, log=said.append)                       # a second run
                self.assertEqual(sum("repo.test/paper.pdf" in url for url, _ in web.calls), 1)   # nothing downloaded again


if __name__ == "__main__":
    unittest.main()
