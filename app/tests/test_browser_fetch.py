"""The real-browser PDF fetch (app/imports/browser_fetch.py) and the way
Importer falls back to it. No browser is started: a stand-in stands for one,
so these run anywhere, with or without Playwright installed."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any

from app.imports import browser_fetch, fetch, resolve

SUFFIX = "ezproxy.example.edu"
DOI = "10.1234/abc.5678"
PDF = b"%PDF-1.4\nstub\n%%EOF\n"


class StubBrowser:
    """Stands in for BrowserFetcher: records what it was asked for."""

    def __init__(self, found: browser_fetch.Found, usable: bool = True) -> None:
        self.found = found
        self._usable = usable
        self.notes: list[str] = []
        self.calls: list[tuple[str, str]] = []
        self.closed = False

    @property
    def usable(self) -> bool:
        return self._usable

    def pdf(self, *, doi: str = "", page_url: str = "") -> browser_fetch.Found:
        self.calls.append((doi, page_url))
        return self.found

    def close(self) -> None:
        self.closed = True


class FetcherTest(unittest.TestCase):
    def test_cookie_header_becomes_proxy_domain_cookies(self) -> None:
        """Every rewritten publisher host sits under the proxy's domain, so the
        cookie goes on the domain, not on one host."""
        made = browser_fetch.BrowserFetcher(cookie="ezproxy=a; ezproxyl=b", suffix=SUFFIX)._cookies()
        self.assertEqual([c["name"] for c in made], ["ezproxy", "ezproxyl"])
        self.assertEqual({c["domain"] for c in made}, {"." + SUFFIX})
        self.assertTrue(all(c["secure"] and c["path"] == "/" for c in made))

    def test_ignores_rubbish_in_the_cookie(self) -> None:
        made = browser_fetch.BrowserFetcher(cookie="ezproxy=a;; nonsense ;x=1", suffix=SUFFIX)._cookies()
        self.assertEqual([c["name"] for c in made], ["ezproxy", "x"])

    def test_not_usable_without_a_cookie_to_present(self) -> None:
        """With no proxy cookie a browser would only meet the paywall."""
        self.assertFalse(browser_fetch.BrowserFetcher(cookie="", suffix=SUFFIX).usable)
        self.assertFalse(browser_fetch.BrowserFetcher(cookie="ezproxy=a", suffix="").usable)

    def test_signed_and_stamped_links_are_tried_first(self) -> None:
        links = [
            ("https://host/article/full.pdf", "page link"),
            ("https://host/science/article/pii/S1/pdfft?md5=x", "sciencedirect signed"),
            ("https://host/document/1/", "page link"),
            ("https://host/stampPDF/getPDF.jsp?arnumber=1", "ieee stampPDF"),
        ]
        order = [via for _, via in sorted(links, key=browser_fetch._rank)]
        self.assertEqual(order[:2], ["sciencedirect signed", "ieee stampPDF"])
        self.assertEqual(order[-1], "page link")

    def test_only_a_real_pdf_counts(self) -> None:
        self.assertTrue(browser_fetch._is_pdf(b"%PDF-1.7\n..."))
        self.assertTrue(browser_fetch._is_pdf(b"\n  %PDF-1.4"))
        self.assertFalse(browser_fetch._is_pdf(b"<!doctype html><title>Just a moment"))

    def test_a_browser_check_is_recognised(self) -> None:
        self.assertEqual(browser_fetch._says("IEEE Xplore - Unable to Load Page", browser_fetch.REFUSAL_TEXT),
                         "unable to load page")
        self.assertEqual(browser_fetch._says("There was a problem providing the content you requested",
                                             browser_fetch.REFUSAL_TEXT), "problem providing the content")
        self.assertEqual(browser_fetch._says("MusicalBSI - ScienceDirect", browser_fetch.REFUSAL_TEXT), "")

    def test_available_says_whether_playwright_is_there(self) -> None:
        self.assertIsInstance(browser_fetch.available(), bool)

    def test_close_is_safe_before_anything_started(self) -> None:
        browser_fetch.BrowserFetcher(cookie="ezproxy=a", suffix=SUFFIX).close()


class FallbackTest(unittest.TestCase):
    """Importer._find_pdf reaching for the browser once the plain fetch has
    nothing. host_ok refuses every address, so no request leaves the test."""

    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.scratch = Path(self._dir.name)
        self.addCleanup(self._dir.cleanup)

    def importer(self, browser: Any) -> resolve.Importer:
        fetcher = fetch.Fetcher(cookie="ezproxy=a", suffix=SUFFIX, host_ok=lambda url: False)
        return resolve.Importer(fetcher, None, None, None, self.scratch, pause=lambda: None, browser=browser)

    def test_browser_supplies_the_pdf_the_fetcher_could_not_get(self) -> None:
        stub = StubBrowser(browser_fetch.Found(pdf=PDF, via="browser (ieee stampPDF)"))
        pdf, via, login = self.importer(stub)._find_pdf(arxiv="", oa_pdf="", page_url="", doi=DOI)
        self.assertEqual(pdf, PDF)
        self.assertEqual(via, "browser (ieee stampPDF)")
        self.assertFalse(login)
        self.assertEqual(stub.calls, [(DOI, "")])

    def test_refusal_is_reported_and_not_worked_around(self) -> None:
        """A publisher that refuses an automated browser must come back as a
        note to save it with the connector, not as an attempt to get past it."""
        stub = StubBrowser(browser_fetch.Found(reason="host refuses its PDF to an automated browser", refused=True))
        importer = self.importer(stub)
        pdf, via, login = importer._find_pdf(arxiv="", oa_pdf="", page_url="", doi=DOI)
        self.assertIsNone(pdf)
        self.assertEqual(via, "")
        self.assertFalse(login)
        self.assertTrue(any("refuses its PDF" in note for note in importer.notes))

    def test_a_spent_proxy_session_is_passed_on(self) -> None:
        stub = StubBrowser(browser_fetch.Found(reason="the proxy asked to sign in again", login=True))
        pdf, _, login = self.importer(stub)._find_pdf(arxiv="", oa_pdf="", page_url="", doi=DOI)
        self.assertIsNone(pdf)
        self.assertTrue(login, "a spent session must reach the row as login, so a retry can work")

    def test_an_unusable_browser_is_left_alone(self) -> None:
        stub = StubBrowser(browser_fetch.Found(pdf=PDF), usable=False)
        pdf, _, _ = self.importer(stub)._find_pdf(arxiv="", oa_pdf="", page_url="", doi=DOI)
        self.assertIsNone(pdf)
        self.assertEqual(stub.calls, [])

    def test_no_browser_configured_changes_nothing(self) -> None:
        pdf, via, _ = self.importer(None)._find_pdf(arxiv="", oa_pdf="", page_url="", doi=DOI)
        self.assertIsNone(pdf)
        self.assertEqual(via, "")

    def test_the_page_url_is_preferred_over_the_doi(self) -> None:
        stub = StubBrowser(browser_fetch.Found(pdf=PDF, via="browser (citation_pdf_url)"))
        page = "https://www.publisher.test/doi/10.1234/abc.5678"
        self.importer(stub)._find_pdf(arxiv="", oa_pdf="", page_url=page, doi=DOI)
        self.assertEqual(stub.calls, [(DOI, page)])

    def test_closing_the_importer_releases_the_browser(self) -> None:
        stub = StubBrowser(browser_fetch.Found())
        importer = self.importer(stub)
        importer.close()
        self.assertTrue(stub.closed, "a job must not leave a browser running")


if __name__ == "__main__":
    unittest.main()
