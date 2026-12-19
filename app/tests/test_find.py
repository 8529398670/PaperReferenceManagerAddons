"""Searching the paper sites (app/extras/find.py, GET /api/find). No test
reaches a site: the opener is replaced."""
from __future__ import annotations

import json
import unittest
import urllib.parse
from typing import Any
from unittest import mock

from app.extras import find
from app.tests.route_support import RoutesTestCase

ARXIV = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/">
<opensearch:totalResults>7</opensearch:totalResults>
<entry><id>http://arxiv.org/abs/2612.03320v2</id><published>2026-12-02T10:00:00Z</published>
<title>Brain
 decoding</title><summary> An  abstract. </summary><author><name>Ada L</name></author></entry></feed>"""

PUBMED = b"""<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>42</PMID><Article><Journal><Title>J Test</Title></Journal>
<ArticleTitle>Decoding <i>inner</i> speech</ArticleTitle><Abstract><AbstractText>One.</AbstractText><AbstractText>Two.</AbstractText></Abstract>
<AuthorList><Author><LastName>Hopper</LastName><ForeName>Grace</ForeName></Author></AuthorList>
<ArticleDate><Year>2026</Year><Month>9</Month><Day>3</Day></ArticleDate></Article></MedlineCitation>
<PubmedData><ArticleIdList><ArticleId IdType="doi">10.1234/ABC</ArticleId></ArticleIdList></PubmedData></PubmedArticle></PubmedArticleSet>"""


def reply(body: Any, status: int = 200, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    return status, headers or {}, body if isinstance(body, bytes) else json.dumps(body).encode()


class FinderTest(unittest.TestCase):
    def finder(self, *replies: Any) -> find.Finder:
        self.urls: list[str] = []
        self.slept: list[float] = []
        waiting = list(replies)

        def opener(url: str) -> Any:
            self.urls.append(url)
            answer = waiting.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        return find.Finder(opener, self.slept.append)

    def params(self, n: int = 0) -> dict[str, str]:
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.urls[n]).query))

    def test_openalex(self) -> None:
        finder = self.finder(reply({"meta": {"count": 120}, "results": [
            {"id": "https://openalex.org/W1", "doi": "https://doi.org/10.1234/x", "title": "T", "publication_year": 2026, "publication_date": "2026-12-01"}]}))
        found = finder.search(find.Query("openalex", "fMRI AND (a,b)", since="2026-11-01", cites=["W2", "W3"], publisher="P9", page=2, limit=25), "secret")
        self.assertEqual((found.total, found.works[0]["id"], found.works[0]["doi"], found.works[0]["year"]), (120, "W1", "10.1234/x", 2026))
        params = self.params()
        self.assertEqual(params["filter"], "title_and_abstract.search:fMRI AND (a b),cites:W2|W3,"
                         "primary_location.source.host_organization_lineage:P9,from_publication_date:2026-11-01")
        self.assertEqual((params["page"], params["per-page"], params["api_key"]), ("2", "25", "secret"))

    def test_arxiv(self) -> None:
        found = self.finder(reply(ARXIV)).search(find.Query("arxiv", "abs:a OR abs:b", since="2026-12-01", until="2026-12-05", page=3, limit=10))
        row = found.works[0]
        self.assertEqual((found.total, row["doi"], row["title"], row["abstract"], row["authors"]), (7, "10.48550/arXiv.2612.03320", "Brain decoding", "An abstract.", ["Ada L"]))
        self.assertEqual(self.params()["search_query"], "(abs:a OR abs:b) AND submittedDate:[202612010000 TO 202612052359]")
        self.assertEqual(self.params()["start"], "20")

    def test_pubmed(self) -> None:
        finder = self.finder(reply({"esearchresult": {"count": "1", "idlist": ["42"]}}), reply(PUBMED))
        row = finder.search(find.Query("pubmed", "x", since="2026-09-01")).works[0]
        self.assertEqual((row["title"], row["doi"].lower(), row["date"], row["authors"], row["abstract"]),
                         ("Decoding inner speech", "10.1234/abc", "2026-09-03", ["Grace Hopper"], "One. Two."))
        self.assertEqual((self.params()["datetype"], self.params()["mindate"]), ("edat", "2026/09/01"))

    def test_pubmed_asks_once_when_nothing_matches(self) -> None:
        self.assertEqual(self.finder(reply({"esearchresult": {"count": "0", "idlist": []}})).search(find.Query("pubmed", "x")).works, [])
        self.assertEqual(len(self.urls), 1)

    def test_crossref_one_doi(self) -> None:
        finder = self.finder(reply({"message": {"DOI": "10.1/x", "title": ["T"], "issued": {"date-parts": [[2026, 2, 5]]}}}))
        self.assertEqual(finder.search(find.Query("crossref", "https://doi.org/10.1234/x?y")).works[0]["date"], "2026-02-05")
        self.assertTrue(self.urls[0].startswith(find.CROSSREF + "/10.1234%2Fx"), self.urls[0])

    def test_crossref_with_no_date(self) -> None:
        finder = self.finder(reply({"message": {"total-results": 1, "items": [{"DOI": "10.1/x", "issued": {"date-parts": [[None]]}}]}}))
        self.assertIsNone(finder.search(find.Query("crossref", "words")).works[0]["year"])

    def test_openreview_applies_the_dates_itself(self) -> None:
        notes = [{"id": n, "forum": n, "cdate": ms, "content": {"title": {"value": n}}} for n, ms in (("old", 1700000000000), ("new", 1796000000000))]
        found = self.finder(reply({"count": 2, "notes": notes})).search(find.Query("openreview", "x", since="2026-01-01"))
        self.assertEqual([w["id"] for w in found.works], ["new"])

    def test_bad_searches_ask_no_site(self) -> None:
        for query in (find.Query("scholar", "x"), find.Query("arxiv"), find.Query("arxiv", "x", since="yesterday"), find.Query("arxiv", "x", since="2026-02-30"),
                      find.Query("arxiv", "x", since="2026-02-02", until="2026-01-01"), find.Query("arxiv", "x", cites=["W1"]),
                      find.Query("openalex", "x", cites=["W1,type:book"]), find.Query("openalex", "x", publisher="P1,x"),
                      find.Query("pubmed", "x", page=200, limit=100)):
            with self.subTest(query=query), self.assertRaises(find.BadSearch):
                self.finder().search(query)
            self.assertEqual(self.urls, [])

    def test_a_busy_site_is_asked_again(self) -> None:
        finder = self.finder(reply(b"", 429, {"retry-after": "7"}), OSError("reset"), reply(ARXIV))
        self.assertEqual(finder.search(find.Query("arxiv", "x")).total, 7)
        self.assertIn(7.0, self.slept)

    def test_a_site_that_stays_down(self) -> None:
        with self.assertRaisesRegex(find.SearchFailed, "arXiv could not be searched"):
            self.finder(*[reply(b"", 503)] * find.MAX_TRIES).search(find.Query("arxiv", "x"))
        with self.assertRaises(find.SearchFailed):
            self.finder(reply(b"", 429, {"retry-after": "3600"})).search(find.Query("arxiv", "x"))
        self.assertEqual(len(self.urls), 1, "a long wait is not waited out")

    def test_a_refusal_and_nonsense(self) -> None:
        for answer in (reply(b"bad", 400), reply(b"<html>"), reply([1])):
            with self.subTest(answer=answer), self.assertRaises(find.SearchFailed):
                self.finder(answer).search(find.Query("openalex", "x"))

    def test_the_pause_between_two_requests(self) -> None:
        finder = self.finder(reply(ARXIV), reply(ARXIV))
        finder.search(find.Query("arxiv", "x"))
        finder.search(find.Query("arxiv", "x"))
        self.assertTrue(any(2 < s <= 3 for s in self.slept), self.slept)


class FindRouteTest(RoutesTestCase):
    def ask(self, path: str, answer: Any) -> tuple[int, Any]:
        with mock.patch.object(find.FINDER, "opener", lambda url: answer), mock.patch.object(find.FINDER, "sleep", lambda s: None):
            return self.call("GET", path, cookie=self.owner_cookie)

    def test_the_route(self) -> None:
        status, body = self.ask("/api/find?source=arxiv&q=abs:x&limit=5&abstracts=false", reply(ARXIV))
        self.assertEqual((status, body["total"], body["next"], body["error"]), (200, 7, 2, ""))
        self.assertIs(body["works"][0]["in_library"], False)
        self.assertNotIn("abstract", body["works"][0])

    def test_a_site_that_is_down_is_said_in_the_reply(self) -> None:
        status, body = self.ask("/api/find?source=arxiv&q=x", reply(b"", 503))
        self.assertEqual((status, body["works"]), (200, []))
        self.assertIn("arXiv", body["error"])

    def test_refusals(self) -> None:
        for path in ("/api/find?source=scholar&q=x", "/api/find?source=arxiv", "/api/find?source=arxiv&q=x&since=soon", "/api/find?source=arxiv&q=x&limit=500"):
            with self.subTest(path=path):
                self.assertEqual(self.ask(path, reply(ARXIV))[0], 400)

    def test_signed_out(self) -> None:
        self.assertEqual(self.call("GET", "/api/find?source=arxiv&q=x")[0], 401)


if __name__ == "__main__":
    unittest.main()
