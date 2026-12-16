"""IEEE Xplore's metadata API (app/imports/ieee.py) and the way Importer
routes an IEEE DOI through it (app/imports/resolve.py:_find_pdf). No network:
the client gets a stand-in opener and the fetcher a stand-in internet."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from app.imports import browser_fetch, fetch, ieee, resolve
from app.tests.test_imports import PDF, SUFFIX, Response, Web, pdf_response

DOI = "10.1109/ACCESS.2023.3262138"
ARNUMBER = "10081336"
STAMPED = f"https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&arnumber={ARNUMBER}"
ADVERTISED = f"https://ieeexplore.ieee.org/stamp/stamp.jsp?tp=&arnumber={ARNUMBER}"


def record(access: str = "Open Access", **extra: Any) -> dict[str, Any]:
    out = {
        "article_number": ARNUMBER,
        "doi": DOI,
        "title": "Machine Learning Operations (MLOps)",
        "access_type": access,
        "pdf_url": ADVERTISED,
        "html_url": f"https://ieeexplore.ieee.org/document/{ARNUMBER}/",
        "abstract": "An overview.",
        "publication_title": "IEEE Access",
        "publication_year": "2023",
        "volume": "11",
        "issue": "",
        "start_page": "31866",
        "end_page": "31879",
        "authors": {"authors": [{"full_name": "D Kreuzberger", "author_order": 1},
                                {"full_name": "N Kuhl", "author_order": 2}]},
    }
    out.update(extra)
    return out


def client(replies: list[tuple[int, bytes]], key: str = "k") -> tuple[ieee.Client, list[str]]:
    """A Client answering with each reply in turn. -> (client, urls asked)."""
    asked: list[str] = []
    queue = list(replies)

    def opener(url: str) -> tuple[int, dict[str, str], bytes]:
        asked.append(url)
        status, body = queue.pop(0) if queue else (500, b"")
        return status, {}, body

    made = ieee.Client(key, opener=opener)
    made.sleep = lambda _: None
    return made, asked


def found(articles: list[dict[str, Any]]) -> tuple[int, bytes]:
    return 200, json.dumps({"total_records": len(articles), "articles": articles}).encode()


def handle(address: str = f"https://ieeexplore.ieee.org/document/{ARNUMBER}/") -> Response:
    """doi.org's answer about where a DOI points."""
    return Response(200, json.dumps({"responseCode": 1, "values": [
        {"index": 1, "type": "URL", "data": {"format": "string", "value": address}}]}).encode(),
        {"Content-Type": "application/json"})


class ClientTest(unittest.TestCase):
    def test_only_ieee_dois_are_looked_up(self) -> None:
        self.assertTrue(ieee.is_ieee("10.1109/ACCESS.2023.3262138"))
        self.assertTrue(ieee.is_ieee("10.23919/DATE.2019.8714875"))
        self.assertFalse(ieee.is_ieee("10.1016/j.ijinfomgt.2023.102642"))
        self.assertFalse(ieee.is_ieee(""))

    def test_no_key_means_not_usable(self) -> None:
        self.assertFalse(ieee.Client("").usable)
        self.assertTrue(ieee.Client("k").usable)

    def test_a_record_becomes_an_article(self) -> None:
        made, asked = client([found([record()])])
        article = made.by_doi(DOI)
        self.assertEqual(article.article_number, ARNUMBER)
        self.assertEqual(article.publication_title, "IEEE Access")
        self.assertEqual(article.authors, ["D Kreuzberger", "N Kuhl"])
        self.assertEqual(article.start_page, "31866")
        self.assertIn("doi=10.1109", asked[0].replace("%2F", "/"))
        self.assertIn("apikey=k", asked[0])
        self.assertIn("format=json", asked[0])

    def test_open_access_is_read_from_the_access_type(self) -> None:
        self.assertTrue(ieee.parse_article(record("Open Access")).open_access)
        self.assertTrue(ieee.parse_article(record("Ephemera")).open_access)
        self.assertFalse(ieee.parse_article(record("Locked")).open_access)
        self.assertFalse(ieee.parse_article(record("")).open_access)

    def test_the_camel_case_spelling_is_read_too(self) -> None:
        """IEEE's own docs call the field accessType; its JSON sends
        access_type. Either is taken, so neither spelling loses the routing."""
        raw = record()
        del raw["access_type"]
        raw["accessType"] = "Open Access"
        self.assertTrue(ieee.parse_article(raw).open_access)

    def test_the_stamped_endpoint_is_tried_before_the_advertised_one(self) -> None:
        """pdf_url is a stamp page; the stamped endpoint is what answers with
        a PDF, so it goes first."""
        self.assertEqual(ieee.parse_article(record()).pdf_candidates(), [STAMPED, ADVERTISED])

    def test_an_article_with_no_number_falls_back_to_its_page(self) -> None:
        article = ieee.parse_article(record(article_number=""))
        self.assertEqual(article.pdf_candidates(), [ADVERTISED])
        self.assertEqual(article.page_url, f"https://ieeexplore.ieee.org/document/{ARNUMBER}/")

    def test_an_unknown_doi_is_not_found(self) -> None:
        made, _ = client([found([])])
        with self.assertRaises(ieee.NotFound):
            made.by_doi(DOI)
        made, _ = client([(404, b"")])
        with self.assertRaises(ieee.NotFound):
            made.by_doi(DOI)

    def test_an_unactivated_key_says_so_and_is_not_retried(self) -> None:
        """IEEE issues a key before activating it, and answers 403 "Developer
        Inactive" meanwhile. Asking again cannot help, so it is asked once."""
        made, asked = client([(403, b"<h1>Developer Inactive</h1>")])
        with self.assertRaises(ieee.Unavailable) as caught:
            made.by_doi(DOI)
        self.assertIn("not activated", str(caught.exception))
        self.assertEqual(len(asked), 1)

    def test_another_refusal_is_reported_plainly(self) -> None:
        made, asked = client([(403, b"nope")])
        with self.assertRaises(ieee.Unavailable) as caught:
            made.by_doi(DOI)
        self.assertIn("refused this key", str(caught.exception))
        self.assertEqual(len(asked), 1)

    def test_rate_limiting_is_waited_out(self) -> None:
        made, asked = client([(429, b""), found([record()])])
        self.assertEqual(made.by_doi(DOI).article_number, ARNUMBER)
        self.assertEqual(len(asked), 2)

    def test_a_server_fault_gives_up_as_unavailable(self) -> None:
        made, _ = client([(500, b""), (500, b""), (500, b"")])
        with self.assertRaises(ieee.Unavailable):
            made.by_doi(DOI)


class StubBrowser:
    """Stands in for BrowserFetcher, recording what it was asked to open."""

    def __init__(self, result: browser_fetch.Found | None = None) -> None:
        self.result = result or browser_fetch.Found(reason="nothing")
        self.notes: list[str] = []
        self.calls: list[tuple[str, str]] = []

    @property
    def usable(self) -> bool:
        return True

    def pdf(self, *, doi: str = "", page_url: str = "") -> browser_fetch.Found:
        self.calls.append((doi, page_url))
        return self.result

    def close(self) -> None:
        pass


class RoutingTest(unittest.TestCase):
    """What _find_pdf does with an IEEE DOI once the API has answered."""

    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.scratch = Path(self._dir.name)
        self.addCleanup(self._dir.cleanup)

    def importer(self, web: Web, replies: list[tuple[int, bytes]], *, cookie: str = "",
                 browser: Any = None) -> resolve.Importer:
        made, _ = client(replies) if replies else (None, [])
        fetcher = fetch.Fetcher(cookie=cookie, suffix=SUFFIX if cookie else "",
                                host_ok=lambda url: True, open=web.open)
        return resolve.Importer(fetcher, None, None, None, self.scratch, pause=lambda: None,
                                browser=browser, ieee=made)

    def test_an_open_access_paper_is_fetched_without_proxy_or_browser(self) -> None:
        """The whole point of the key: Xplore's article page refuses this
        fetcher, but its stamped PDF does not, so an open paper needs neither
        the library session nor a browser."""
        web = Web({STAMPED: pdf_response()})
        browser = StubBrowser()
        importer = self.importer(web, [found([record("Open Access")])], cookie="ezproxy=a", browser=browser)
        pdf, via, login = importer._find_pdf(arxiv="", oa_pdf="", page_url="", doi=DOI)
        self.assertEqual(pdf, PDF)
        self.assertEqual(via, "IEEE")
        self.assertFalse(login)
        self.assertEqual([url for url, _ in web.asked], [STAMPED],
                         "an open-access paper must not be asked for through the proxy")
        self.assertEqual(browser.calls, [], "no browser is needed for an open-access paper")

    def test_a_subscription_paper_is_fetched_through_the_proxy(self) -> None:
        proxied = f"https://ieeexplore-ieee-org.{SUFFIX}/stampPDF/getPDF.jsp?tp=&arnumber={ARNUMBER}"
        web = Web({proxied: pdf_response()})
        importer = self.importer(web, [found([record("Locked")])], cookie="ezproxy=a")
        pdf, via, _ = importer._find_pdf(arxiv="", oa_pdf="", page_url="", doi=DOI)
        self.assertEqual(pdf, PDF)
        self.assertEqual(via, "IEEE (proxy)")
        self.assertEqual([url for url, _ in web.asked], [proxied])

    def test_the_browser_is_sent_to_the_article_page_the_lookup_gave(self) -> None:
        """When the fetch still fails, the browser opens the paper's own Xplore
        page instead of following doi.org for it."""
        browser = StubBrowser(browser_fetch.Found(pdf=PDF, via="browser (ieee stampPDF)"))
        importer = self.importer(Web({}), [found([record("Locked")])], cookie="ezproxy=a", browser=browser)
        pdf, via, _ = importer._find_pdf(arxiv="", oa_pdf="", page_url="", doi=DOI)
        self.assertEqual(pdf, PDF)
        self.assertEqual(via, "browser (ieee stampPDF)")
        self.assertEqual(browser.calls, [(DOI, f"https://ieeexplore.ieee.org/document/{ARNUMBER}/")])

    def test_a_page_url_already_known_is_kept(self) -> None:
        """A page the person sent beats the one the lookup worked out."""
        page = "https://ieeexplore.ieee.org/document/999/"
        browser = StubBrowser()
        importer = self.importer(Web({}), [found([record("Locked")])], cookie="ezproxy=a", browser=browser)
        importer._find_pdf(arxiv="", oa_pdf="", page_url=page, doi=DOI)
        self.assertEqual(browser.calls, [(DOI, page)])

    def test_a_free_copy_elsewhere_is_preferred_to_the_subscription_one(self) -> None:
        """A locked paper with an open copy: the free one is fetched, so the
        proxy and its session are left alone."""
        oa = "https://repository.example.org/paper.pdf"
        web = Web({oa: pdf_response()})
        importer = self.importer(web, [found([record("Locked")])], cookie="ezproxy=a")
        pdf, via, _ = importer._find_pdf(arxiv="", oa_pdf=oa, page_url="", doi=DOI)
        self.assertEqual(pdf, PDF)
        self.assertEqual(via, "open access")
        self.assertEqual([url for url, _ in web.asked], [oa])

    def test_an_unactivated_key_leaves_the_import_working(self) -> None:
        """The key being dead must cost a note, not the paper: the fetch goes
        on exactly as it would with no key at all."""
        page = "https://ieeexplore.ieee.org/document/10081336/"
        browser = StubBrowser(browser_fetch.Found(pdf=PDF, via="browser (ieee stampPDF)"))
        importer = self.importer(Web({}), [(403, b"<h1>Developer Inactive</h1>")],
                                 cookie="ezproxy=a", browser=browser)
        pdf, via, _ = importer._find_pdf(arxiv="", oa_pdf="", page_url=page, doi=DOI)
        self.assertEqual(pdf, PDF)
        self.assertEqual(via, "browser (ieee stampPDF)")
        self.assertTrue(any("not activated" in note for note in importer.notes))

    def test_a_non_ieee_doi_is_never_looked_up(self) -> None:
        made, asked = client([found([record()])])
        fetcher = fetch.Fetcher(host_ok=lambda url: True, open=Web({}).open)
        importer = resolve.Importer(fetcher, None, None, None, self.scratch, pause=lambda: None, ieee=made)
        importer._find_pdf(arxiv="", oa_pdf="", page_url="", doi="10.1016/j.x.2023.1")
        self.assertEqual(asked, [], "only IEEE's own DOIs go to IEEE")

    def test_no_key_reads_the_number_from_where_the_doi_points(self) -> None:
        web = Web({ieee.handle_url(DOI): handle(), STAMPED: pdf_response()})
        importer = self.importer(web, [])
        pdf, via, _ = importer._find_pdf(arxiv="", oa_pdf="", page_url="", doi=DOI)
        self.assertEqual(pdf, PDF)
        self.assertEqual(via, "IEEE")
        self.assertEqual([url for url, _ in web.asked], [ieee.handle_url(DOI), STAMPED])

    def test_an_unactivated_key_falls_back_to_the_doi_through_the_proxy(self) -> None:
        proxied = f"https://ieeexplore-ieee-org.{SUFFIX}/stampPDF/getPDF.jsp?tp=&arnumber={ARNUMBER}"
        web = Web({ieee.handle_url(DOI): handle(), proxied: pdf_response()})
        importer = self.importer(web, [(403, b"<h1>Developer Inactive</h1>")], cookie="ezproxy=a")
        pdf, via, _ = importer._find_pdf(arxiv="", oa_pdf="", page_url="", doi=DOI)
        self.assertEqual(pdf, PDF)
        self.assertEqual(via, "IEEE (proxy)")
        self.assertEqual(web.asked[0], (ieee.handle_url(DOI), ""), "the library session is not for doi.org")

    def test_a_doi_that_points_elsewhere_gives_no_article(self) -> None:
        for reply in (handle("https://example.org/document/5/"), Response(200, b"not json"),
                      Response(200, b"[]"), Response(200, b'{"values": [null]}'), Response(404, b"")):
            importer = self.importer(Web({ieee.handle_url(DOI): reply}), [])
            self.assertIsNone(importer._ieee(DOI))

    def test_the_number_is_read_from_both_address_forms(self) -> None:
        self.assertEqual(ieee.article_number_in("http://ieeexplore.ieee.org/document/7780459/"), "7780459")
        self.assertEqual(ieee.article_number_in(
            "http://ieeexplore.ieee.org/xpl/articleDetails.jsp?arnumber=123"), "123")
        self.assertEqual(ieee.article_number_in("https://ieeexplore.ieee.org/"), "")


if __name__ == "__main__":
    unittest.main()
