"""The Import screen's URLs and PDFs (app/imports/), and the library proxy
they fetch through (app/models/user_proxy.py). No network: every fetch goes
to a stand-in opener, and OpenAlex to a stand-in client."""
from __future__ import annotations

import email.message
import json
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.content import openalex
from app.core import db
from app.imports import fetch, jobs, keepalive, pdfmeta, proxy, resolve
from app.library import ingest, native
from app.models import user_proxy, users
from app.routes import account_proxy, import_resume
from app.routes import imports as imports_routes

SUFFIX = "ezproxy.example.edu"
LOGIN = f"https://login.{SUFFIX}/login?url="
DOI = "10.1234/abc.5678"


def make_pdf(text: str) -> bytes:
    """A one-page PDF whose text is text, with a correct xref."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


PDF = make_pdf(f"A study of things. doi:{DOI}")


class Response:
    def __init__(self, status: int, body: bytes = b"", headers: dict[str, str] | None = None) -> None:
        self.status = status
        self._body = body
        self.headers = email.message.Message()
        for name, value in (headers or {}).items():
            self.headers[name] = value

    def getcode(self) -> int:
        return self.status

    def read(self, n: int = -1) -> bytes:
        return self._body if n < 0 else self._body[:n]

    def info(self) -> email.message.Message:
        return self.headers

    def close(self) -> None:
        pass


class Web:
    """A stand-in internet: url -> Response, recording what was asked."""

    def __init__(self, pages: dict[str, Response]) -> None:
        self.pages = pages
        self.asked: list[tuple[str, str]] = []

    def open(self, request: Any, timeout: float = 0) -> Response:
        url = request.full_url
        cookie = request.get_header("Cookie") or request.unredirected_hdrs.get("Cookie") or ""
        self.asked.append((url, cookie))
        return self.pages.get(url) or Response(404, b"not here", {"Content-Type": "text/html"})


def html(**meta: str) -> Response:
    tags = "".join(f'<meta name="{k}" content="{v}">' for k, v in meta.items())
    return Response(200, f"<!doctype html><html><head>{tags}</head><body>x</body></html>".encode(), {"Content-Type": "text/html"})


def pdf_response(body: bytes = PDF) -> Response:
    return Response(200, body, {"Content-Type": "application/pdf"})


def oa_work(doi: str = DOI, oa_pdf: str = "", title: str = "A study of things", kind: str = "article") -> dict[str, Any]:
    return {"id": "https://openalex.org/W1", "doi": f"https://doi.org/{doi}", "title": title, "publication_year": 2024,
            "publication_date": "2024-03-01", "type": kind,
            "authorships": [{"author": {"id": "A1", "display_name": "Ada Lovelace"}}],
            "primary_location": {"source": {"display_name": "Journal of Things"}},
            "biblio": {"volume": "3", "issue": "2", "first_page": "10", "last_page": "20"},
            "best_oa_location": {"pdf_url": oa_pdf} if oa_pdf else None, "open_access": {}}


def openalex_client(works: dict[str, dict[str, Any]]) -> openalex.Client:
    def opener(url: str) -> tuple[int, dict[str, str], bytes]:
        for key, work in works.items():
            if key in url:
                return 200, {}, json.dumps(work).encode()
        return 404, {}, b""

    client = openalex.Client(opener=opener)
    client.sleep = lambda _: None
    return client


class ProxyTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        self.assertEqual(proxy.suffix_of(LOGIN), SUFFIX)
        proxied = proxy.to_proxy("https://www.my-site.com/doi/10.1/x?y=1", SUFFIX)
        self.assertEqual(proxied, f"https://www-my--site-com.{SUFFIX}/doi/10.1/x?y=1")
        self.assertEqual(proxy.to_proper(proxied, SUFFIX), "https://www.my-site.com/doi/10.1/x?y=1")
        self.assertEqual(proxy.to_proxy(proxied, SUFFIX), proxied)

    def test_wrapped_and_foreign(self) -> None:
        self.assertEqual(proxy.to_proper(f"{LOGIN}https://www.nature.com/articles/x"), "https://www.nature.com/articles/x")
        self.assertEqual(proxy.to_proper(f"https://login.{SUFFIX}/login?qurl=https%3A%2F%2Fdoi.org%2F10.1%2Fy"), "https://doi.org/10.1/y")
        self.assertEqual(proxy.to_proper("https://www-sciencedirect-com.ezproxy.other.edu/science/a"), "https://www.sciencedirect.com/science/a")
        self.assertEqual(proxy.to_proper("https://example.org/a"), "https://example.org/a")

    def test_server_link_and_login_page(self) -> None:
        self.assertEqual(proxy.suffix_from_link(f"https://doi-org.{SUFFIX}/{{doi}}"), SUFFIX)
        self.assertEqual(user_proxy.default_login(f"https://doi-org.{SUFFIX}/{{doi}}"), LOGIN)
        self.assertTrue(proxy.login_page(f"https://login.{SUFFIX}/login?qurl=x", SUFFIX))
        self.assertFalse(proxy.login_page(f"https://www-nature-com.{SUFFIX}/articles/x", SUFFIX))

    def test_ids(self) -> None:
        self.assertEqual(resolve.arxiv_of("https://arxiv.org/abs/2101.00001v2"), "2101.00001")
        self.assertEqual(resolve.arxiv_of("arXiv:2101.00001"), "2101.00001")
        self.assertEqual(resolve.bare_doi(f"doi:{DOI}"), DOI)
        self.assertEqual(pdfmeta.from_text(f"see https://doi.org/{DOI}.")["doi"], DOI)


class FetchTest(unittest.TestCase):
    def test_refuses_private_hops(self) -> None:
        web = Web({"https://pub.example/a": Response(302, b"", {"Location": "http://127.0.0.1/admin"})})
        fetcher = fetch.Fetcher(host_ok=lambda url: urlparse(url).hostname != "127.0.0.1", open=web.open)
        with self.assertRaises(fetch.FetchError):
            fetcher.get("https://pub.example/a")
        self.assertEqual([u for u, _ in web.asked], ["https://pub.example/a"])
        with self.assertRaises(fetch.FetchError):
            fetcher.get("file:///etc/passwd")

    def test_cookie_only_to_the_proxy(self) -> None:
        proxied = f"https://doi-org.{SUFFIX}/{DOI}"
        web = Web({proxied: Response(302, b"", {"Location": "https://elsewhere.example/x"}),
                   "https://elsewhere.example/x": pdf_response()})
        fetcher = fetch.Fetcher(cookie="ezproxy=s3cret", suffix=SUFFIX, host_ok=lambda url: True, open=web.open)
        page = fetcher.get(proxied)
        self.assertTrue(page.is_pdf)
        self.assertEqual(web.asked, [(proxied, "ezproxy=s3cret"), ("https://elsewhere.example/x", "")])

    def test_login_redirect(self) -> None:
        proxied = f"https://doi-org.{SUFFIX}/{DOI}"
        web = Web({proxied: Response(302, b"", {"Location": f"https://login.{SUFFIX}/login?qurl=x"})})
        page = fetch.Fetcher(cookie="old=1", suffix=SUFFIX, host_ok=lambda url: True, open=web.open).get(proxied)
        self.assertTrue(page.login)

    def test_bot_check_is_told_apart(self) -> None:
        challenge = b'<!DOCTYPE html><html><head><title>Just a moment...</title></head><body></body></html>'
        self.assertTrue(fetch.Page("https://x.example/", 403, "text/html", challenge).bot_check)
        self.assertFalse(fetch.Page("https://x.example/", 403, "text/html", b"<html>Forbidden</html>").bot_check)
        self.assertFalse(fetch.Page("https://x.example/", 200, "text/html", challenge).bot_check)

    def test_bot_check_named_in_a_header(self) -> None:
        # IEEE Xplore's: a 202 with an empty page.
        web = Web({"https://ieee.example/1": Response(202, b"", {"Content-Type": "text/html", "x-amzn-waf-action": "challenge"}),
                   "https://plain.example/1": Response(202, b"", {"Content-Type": "text/html"})})
        fetcher = fetch.Fetcher(host_ok=lambda url: True, open=web.open)
        self.assertTrue(fetcher.get("https://ieee.example/1").bot_check)
        self.assertFalse(fetcher.get("https://plain.example/1").bot_check)


class ImportCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = db.Store(self.root / "app.db", "ab" * 32, encrypt_at_rest=True)
        self.store.initialise()
        native.create(self.store, "u1")
        self.lib = native.NativeLibrary(self.store, "u1", self.root / "cache")
        self.target = ingest.Target(None, "own", None, native=self.lib)
        self.have: dict[str, str] = {}

    def match(self, doi: str, title: str) -> tuple[Any, str]:
        key = self.have.get(doi.lower()) if doi else self.have.get(title.lower())
        return (type("Paper", (), {"key": key})(), "doi") if key else (None, "")

    def importer(self, web: Web, works: dict[str, dict[str, Any]], cookie: str = "") -> resolve.Importer:
        fetcher = fetch.Fetcher(cookie=cookie, suffix=SUFFIX if cookie else "", host_ok=lambda url: True, open=web.open)
        return resolve.Importer(fetcher, self.target, self.match, openalex_client(works), self.root / "scratch", pause=lambda: None)

    def items(self) -> list[dict[str, Any]]:
        self.lib._load_mirror()
        return [record["data"] for record in self.lib._items.values()]


class ResolveTest(ImportCase):
    def test_open_access_copy(self) -> None:
        web = Web({"https://oa.example/paper.pdf": pdf_response()})
        row = self.importer(web, {DOI: oa_work(oa_pdf="https://oa.example/paper.pdf")}).url(f"https://doi.org/{DOI}")
        self.assertEqual((row["state"], row["via"], row["doi"]), (resolve.ADDED, "open access", DOI))
        kinds = sorted(item["itemType"] for item in self.items())
        self.assertEqual(kinds, ["attachment", "journalArticle"])
        paper = next(i for i in self.items() if i["itemType"] == "journalArticle")
        self.assertEqual((paper["DOI"], paper["publicationTitle"], paper["pages"]), (DOI, "Journal of Things", "10-20"))
        self.assertEqual(paper["creators"][0], {"creatorType": "author", "firstName": "Ada", "lastName": "Lovelace"})

    def test_through_the_proxy(self) -> None:
        landing = f"https://doi-org.{SUFFIX}/{DOI}"
        web = Web({landing: html(citation_pdf_url=f"https://www-pub-com.{SUFFIX}/pdf/1"),
                   f"https://www-pub-com.{SUFFIX}/pdf/1": pdf_response()})
        row = self.importer(web, {DOI: oa_work()}, cookie="ezproxy=abc").url(DOI)
        self.assertEqual((row["state"], row["via"]), (resolve.ADDED, "proxy"))
        self.assertTrue(all(cookie == "ezproxy=abc" for url, cookie in web.asked if SUFFIX in url))

    def test_expired_proxy_is_stored_without_its_pdf(self) -> None:
        landing = f"https://doi-org.{SUFFIX}/{DOI}"
        web = Web({landing: Response(302, b"", {"Location": f"https://login.{SUFFIX}/login?qurl=x"})})
        row = self.importer(web, {DOI: oa_work()}, cookie="ezproxy=old").url(DOI)
        self.assertEqual(row["state"], resolve.LOGIN)
        self.assertTrue(row["key"])
        self.assertEqual([i["itemType"] for i in self.items()], ["journalArticle"])

    def test_a_paper_without_a_pdf_is_given_it(self) -> None:
        first = self.importer(Web({}), {DOI: oa_work()}).url(DOI)
        self.have[DOI] = "PAPER1"
        web = Web({"https://oa.example/paper.pdf": pdf_response()})
        importer = self.importer(web, {DOI: oa_work(oa_pdf="https://oa.example/paper.pdf")})
        importer.attach_to = lambda paper: first["key"]
        row = importer.url(DOI)
        self.assertEqual((row["state"], row["key"], row["had"]), (resolve.ADDED, "PAPER1", True))
        self.assertEqual(sorted(i["itemType"] for i in self.items()), ["attachment", "journalArticle"])
        attachment = next(i for i in self.items() if i["itemType"] == "attachment")
        self.assertEqual(attachment["parentItem"], first["key"])
        # One that has its PDF is left alone, and the sites are not asked.
        web.asked.clear()
        importer.attach_to = lambda paper: ""
        self.assertEqual(importer.url(DOI)["state"], resolve.EXISTS)
        self.assertEqual(web.asked, [])

    def test_a_title_match_is_never_given_a_pdf(self) -> None:
        self.have["a study of things"] = "PAPER1"
        importer = self.importer(Web({"https://oa.example/paper.pdf": pdf_response()}), {DOI: oa_work(oa_pdf="https://oa.example/paper.pdf")})
        importer.attach_to = lambda paper: "ABCD2345"
        self.assertEqual(importer.url(DOI)["state"], resolve.EXISTS)
        self.assertEqual(self.items(), [])

    def test_a_page_that_sends_the_browser_on(self) -> None:
        """Elsevier's DOI links: a page whose meta refresh goes to the article."""
        landing = f"https://doi-org.{SUFFIX}/{DOI}"
        onward = Response(200, b"<html><head><meta HTTP-EQUIV='REFRESH' content=\"2; url='/go?to=a&amp;key=1'\"></head></html>",
                          {"Content-Type": "text/html"})
        web = Web({landing: onward,
                   f"https://doi-org.{SUFFIX}/go?to=a&key=1": html(citation_pdf_url=f"https://www-pub-com.{SUFFIX}/pdf/1"),
                   f"https://www-pub-com.{SUFFIX}/pdf/1": pdf_response()})
        row = self.importer(web, {DOI: oa_work()}, cookie="ezproxy=abc").url(DOI)
        self.assertEqual((row["state"], row["via"]), (resolve.ADDED, "proxy"))

    def test_a_refresh_is_followed_once(self) -> None:
        landing = f"https://doi.org/{DOI}"
        again = Response(200, b"<html><head><meta http-equiv='refresh' content='0;url=/again'></head></html>", {"Content-Type": "text/html"})
        web = Web({landing: again, "https://doi.org/again": again})
        row = self.importer(web, {DOI: oa_work()}).url(DOI)
        self.assertEqual(row["state"], resolve.METADATA)
        self.assertEqual([u for u, _ in web.asked], [landing, "https://doi.org/again"])

    def test_a_bot_check_says_so(self) -> None:
        web = Web({f"https://doi.org/{DOI}": Response(202, b"", {"Content-Type": "text/html", "x-amzn-waf-action": "challenge"})})
        row = self.importer(web, {DOI: oa_work()}).url(DOI)
        self.assertEqual(row["state"], resolve.METADATA)
        self.assertIn("only a web browser", row["message"])

    def test_no_pdf_is_metadata_only(self) -> None:
        row = self.importer(Web({}), {DOI: oa_work()}).url(DOI)
        self.assertEqual(row["state"], resolve.METADATA)
        self.assertEqual([i["itemType"] for i in self.items()], ["journalArticle"])

    def test_already_there(self) -> None:
        self.have[DOI] = "PAPER1"
        row = self.importer(Web({}), {DOI: oa_work()}).url(f"https://doi.org/{DOI}")
        self.assertEqual((row["state"], row["key"]), (resolve.EXISTS, "PAPER1"))
        self.assertEqual(self.items(), [])

    def test_page_without_ids(self) -> None:
        web = Web({"https://pub.example/article/7": html(citation_doi=DOI, citation_title="A study of things",
                                                         citation_pdf_url="https://pub.example/article/7.pdf"),
                   "https://pub.example/article/7.pdf": pdf_response()})
        row = self.importer(web, {DOI: oa_work()}).url("https://pub.example/article/7")
        self.assertEqual((row["state"], row["doi"]), (resolve.ADDED, DOI))

    def test_arxiv(self) -> None:
        arxiv_doi = "10.48550/arXiv.2101.00001"
        web = Web({"https://arxiv.org/pdf/2101.00001": pdf_response()})
        row = self.importer(web, {arxiv_doi: oa_work(doi=arxiv_doi, kind="preprint")}).url("https://arxiv.org/abs/2101.00001v3")
        self.assertEqual((row["state"], row["via"]), (resolve.ADDED, "arXiv"))
        paper = next(i for i in self.items() if i["itemType"] != "attachment")
        self.assertEqual((paper["itemType"], paper["archiveID"]), ("preprint", "arXiv:2101.00001"))

    def test_dropped_pdf(self) -> None:
        path = self.root / "drop.pdf"
        path.write_bytes(PDF)
        info = pdfmeta.read(path)
        self.assertEqual(info["doi"], DOI)
        row = self.importer(Web({}), {DOI: oa_work()}).pdf(path, "drop.pdf")
        self.assertEqual((row["state"], row["doi"]), (resolve.ADDED, DOI))
        attachment = next(i for i in self.items() if i["itemType"] == "attachment")
        self.assertEqual(attachment["filename"], "drop.pdf")


class AttachPointTest(unittest.TestCase):
    """Where a PDF goes for a paper already there."""

    @staticmethod
    def paper(zkey: str, pdfs: list[str]) -> Any:
        return type("Paper", (), {"key": DOI, "record": {"zkey": zkey, "pdfs": pdfs}})()

    def test_the_copy_in_the_library_written_to(self) -> None:
        mine, scratch = self.paper("MINE2345", []), self.paper("SCRA2345", [])
        attach_to = imports_routes.attach_point({DOI: scratch}, None)
        self.assertEqual(attach_to(mine), "SCRA2345")
        self.assertEqual(imports_routes.attach_point({}, None)(mine), "")
        self.assertEqual(imports_routes.attach_point(None, None)(mine), "")

    def test_one_with_a_pdf_is_left_alone(self) -> None:
        self.assertEqual(imports_routes.attach_point({DOI: self.paper("SCRA2345", ["a.pdf"])}, None)(self.paper("MINE2345", [])), "")
        coming = type("Native", (), {"records_of": lambda self, zkey: [(zkey, {}), ("CHLD2345", {"contentType": "application/pdf"})]})()
        self.assertEqual(imports_routes.attach_point({DOI: self.paper("SCRA2345", [])}, coming)(self.paper("SCRA2345", [])), "")


class JobsTest(ImportCase):
    def test_job_runs_and_pieces_arrive(self) -> None:
        imports = jobs.Imports(self.root / "staging")
        web = Web({"https://oa.example/paper.pdf": pdf_response()})
        make = lambda: self.importer(web, {DOI: oa_work(oa_pdf="https://oa.example/paper.pdf")})  # noqa: E731
        received, whole = imports.piece(1, "ab" * 8, len(PDF), 0, PDF, 1 << 20)
        self.assertEqual(received, len(PDF))
        assert whole is not None
        job = imports.add(1, make, [("url", DOI), ("url", "not a thing")])
        deadline = time.time() + 10
        while job.running and time.time() < deadline:
            time.sleep(0.02)
        states = [row["state"] for row in job.status()["rows"]]
        self.assertEqual(states, [resolve.ADDED, resolve.FAILED])
        with self.assertRaises(jobs.ImportRefused):
            imports.piece(1, "ab" * 8, 10, 0, b"not a pdf!", 1 << 20)


    def test_waiting_papers_get_their_pdf_after_a_sign_in(self) -> None:
        imports = jobs.Imports(self.root / "staging")
        landing = f"https://doi-org.{SUFFIX}/{DOI}"
        signed_out = Web({landing: Response(302, b"", {"Location": f"https://login.{SUFFIX}/login?qurl=x"})})
        signed_in = Web({landing: pdf_response()})
        stored: dict[str, str] = {}

        def make(web: Web, cookie: str) -> resolve.Importer:
            importer = self.importer(web, {DOI: oa_work()}, cookie=cookie)
            importer.attach_to = lambda paper: stored["key"]
            return importer

        def finish() -> list[dict[str, Any]]:
            job = imports.job(1)
            assert job is not None and job.thread is not None
            job.thread.join(10)
            return job.status()["rows"]

        imports.add(1, lambda: make(signed_out, "ezproxy=old"), [("url", DOI)])
        rows = finish()
        self.assertEqual([r["state"] for r in rows], [resolve.LOGIN])
        stored["key"] = self.have[DOI] = rows[0]["key"]
        self.assertEqual(imports.resume(1, lambda: make(signed_in, "ezproxy=new"), [("url", DOI, [])]), 1)
        self.assertEqual([(r["state"], r["via"]) for r in finish()], [(resolve.ADDED, "proxy")])
        self.assertEqual(sorted(i["itemType"] for i in self.items()), ["attachment", "journalArticle"])


class UserProxyTest(unittest.TestCase):
    def test_cookie_checks(self) -> None:
        self.assertEqual(user_proxy.check_cookie("Cookie: ezproxy=abc; other=1"), "ezproxy=abc; other=1")
        with self.assertRaises(user_proxy.ProxyError):
            user_proxy.check_cookie("not a cookie")
        cookies = [{"name": "ezproxy", "value": "abc", "domain": f".{SUFFIX}"},
                   {"name": "sid", "value": "zzz", "domain": "bank.example"}]
        self.assertEqual(user_proxy.from_browser(cookies, SUFFIX), "ezproxy=abc")
        with self.assertRaises(user_proxy.ProxyError):
            user_proxy.from_browser(cookies[1:], SUFFIX)

    def test_sealed_and_read_back(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = db.Store(Path(folder) / "app.db", "ab" * 32, encrypt_at_rest=True)
            store.initialise()
            user = users.create_user(store, "Ada", "user")
            secret = "cd" * 32
            user_proxy.set_login(store, user.id, LOGIN)
            user_proxy.set_cookie(store, user.id, "ezproxy=abc", secret)
            stored = users.get_user(store, user.id)
            assert stored is not None
            self.assertNotIn("abc", stored.proxy_cookie)
            found = user_proxy.of(stored, secret)
            self.assertEqual((found.suffix, found.cookie), (SUFFIX, "ezproxy=abc"))
            self.assertEqual(user_proxy.of(stored, "ef" * 32).cookie, "")


class KeepAliveTest(unittest.TestCase):
    """The proxy-keepalive job: each stored cookie, used once a run."""

    HOME = f"https://doi-org.{SUFFIX}/"

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = db.Store(Path(folder.name) / "app.db", "ab" * 32, encrypt_at_rest=True)
        self.store.initialise()
        self.user = users.create_user(self.store, "Ada", "user")
        users.create_user(self.store, "No proxy", "user")
        user_proxy.set_login(self.store, self.user.id, LOGIN)
        self.save("ezproxy=s3cret")

    def save(self, cookie: str) -> None:
        user_proxy.set_cookie(self.store, self.user.id, cookie, self.store.root)

    def keeper(self, web: Web) -> keepalive.KeepAlive:
        def fetcher(cookie: str, suffix: str) -> fetch.Fetcher:
            return fetch.Fetcher(cookie=cookie, suffix=suffix, host_ok=lambda url: True, open=web.open)

        return keepalive.KeepAlive(self.store, lambda: "", fetcher)

    def test_keeps_awake(self) -> None:
        web = Web({self.HOME: Response(200, b"<html></html>", {"Content-Type": "text/html"})})
        note, error = self.keeper(web).job()
        self.assertEqual((note, error), ("1 library proxy session(s) kept awake", ""))
        self.assertEqual(web.asked, [(self.HOME, "ezproxy=s3cret")])

    def test_an_ended_session_is_left_alone_until_a_new_cookie(self) -> None:
        web = Web({self.HOME: Response(302, b"", {"Location": f"https://login.{SUFFIX}/login?qurl=x"})})
        keeper = self.keeper(web)
        for _ in range(2):
            note, error = keeper.job()
            self.assertIn("1 ended", note)
            self.assertNotIn("s3cret", note + error)
            self.assertEqual(error, "")
        self.assertEqual(len(web.asked), 1)
        self.save("ezproxy=newer")
        keeper.job()
        self.assertEqual(web.asked[-1], (self.HOME, "ezproxy=newer"))
        self.assertEqual(len(web.asked), 2)

    def test_a_failure_is_tried_again(self) -> None:
        web = Web({self.HOME: Response(503)})
        keeper = self.keeper(web)
        for _ in range(2):
            self.assertIn("could not be checked", keeper.job()[1])
        self.assertEqual(len(web.asked), 2)


class ProxyRoutesTest(__import__("app.tests.route_support", fromlist=["RoutesTestCase"]).RoutesTestCase):
    HOME = f"https://doi-org.{SUFFIX}/"

    def setUp(self) -> None:
        super().setUp()
        self.good = {"ezproxy=first", "ezproxy=second"}
        self.asked: list[str] = []
        self.world.proxy_keepalive.fetcher = self.fetcher
        user_proxy.set_login(self.store, self.owner.id, LOGIN)

    def fetcher(self, cookie: str, suffix: str) -> fetch.Fetcher:
        """A proxy that lets in the cookies in self.good, and signs out the rest."""
        self.asked.append(cookie)
        page = Response(200, b"<html></html>", {"Content-Type": "text/html"})
        if cookie not in self.good:
            page = Response(302, b"", {"Location": f"https://login.{SUFFIX}/login?qurl=x"})
        return fetch.Fetcher(cookie=cookie, suffix=suffix, host_ok=lambda url: True, open=Web({self.HOME: page}).open)

    def sync(self, **cookies: str) -> dict[str, Any]:
        account_proxy._last_sync.clear()
        status, reply = self.call("POST", "/api/account/proxy/cookie", key=self.admin_key, body={
            "cookies": [{"name": name, "value": value, "domain": f".{SUFFIX}"} for name, value in cookies.items()], "login": LOGIN})
        self.assertEqual(status, 200, reply)
        return reply

    def stored(self) -> str:
        user = users.get_user(self.store, self.owner.id)
        assert user is not None
        return user_proxy.of(user, self.store.root, LOGIN).cookie

    def test_leftover_cookies_do_not_replace_a_session(self) -> None:
        self.assertTrue(self.sync(ezproxy="first")["changed"])
        self.assertFalse(self.sync(nim_wp="leftover")["changed"])
        self.assertEqual(self.stored(), "ezproxy=first")
        # Sent again and again, it is not tried again each time.
        before = len(self.asked)
        self.sync(nim_wp="leftover")
        self.assertEqual(len(self.asked), before)
        # A new sign-in is taken.
        self.assertTrue(self.sync(ezproxy="second")["changed"])
        self.assertEqual(self.stored(), "ezproxy=second")

    def test_an_unreachable_proxy_keeps_a_fuller_cookie(self) -> None:
        self.sync(ezproxy="first")
        self.world.proxy_keepalive.fetcher = lambda cookie, suffix: fetch.Fetcher(
            cookie=cookie, suffix=suffix, host_ok=lambda url: True, open=Web({self.HOME: Response(503)}).open)
        self.assertFalse(self.sync(nim_wp="leftover")["changed"])
        self.assertTrue(self.sync(ezproxy="unseen", nim_wp="x")["changed"])

    def test_status_says_when_it_ended(self) -> None:
        self.sync(ezproxy="first")
        status, reply = self.call("GET", "/api/account/proxy/status", key=self.admin_key)
        self.assertEqual((status, reply["state"], reply["message"]), (200, "ok", ""))
        self.good.clear()
        user = users.get_user(self.store, self.owner.id)
        self.world.proxy_keepalive.look(user)
        status, reply = self.call("GET", "/api/account/proxy/status", key=self.admin_key)
        self.assertEqual((reply["state"], reply["sign_in_url"]), ("ended", f"https://login.{SUFFIX}/login"))
        self.assertIn(reply["sign_in_url"], reply["message"])
        self.assertNotIn("first", json.dumps(reply))
        _, imports = self.call("GET", "/api/import", key=self.admin_key)
        self.assertEqual((imports["proxy"], imports["proxy_state"]), (True, "ended"))
        self.assertEqual(self.call("GET", "/api/me", cookie=self.owner_cookie)[1]["proxy"]["state"], "ended")

    def test_signing_in_again_sends_the_waiting_papers(self) -> None:
        self.sync(ezproxy="first")
        user_proxy.wait_for(self.store, self.owner.id, DOI, [])
        user_proxy.wait_for(self.store, self.owner.id, DOI, [])
        user_proxy.wait_for(self.store, self.owner.id, "10.1/on-a-gone-list", [], "gone")
        sent: list[Any] = []
        self.world.imports.resume = lambda user_id, make, entries, on_row: sent.extend(entries) or len(entries)
        with unittest.mock.patch.object(imports_routes, "importer_factory", lambda request: None), \
                unittest.mock.patch.object(import_resume, "importer_factory", lambda request: None), \
                unittest.mock.patch.object(import_resume, "lists_on_row", lambda request: lambda row: None):
            self.sync(nim_wp="leftover")
            self.assertEqual(sent, [])
            self.sync(ezproxy="second")
        self.assertEqual(sent, [("url", DOI, [])])

    def test_set_sync_and_never_echo(self) -> None:
        csrf = self.csrf(self.owner_cookie)
        status, reply = self.call("POST", "/api/account/proxy", cookie=self.owner_cookie,
                                  body={"login": LOGIN, "cookie": "ezproxy=first", "csrf_token": csrf})
        self.assertEqual(status, 200, reply)
        self.assertEqual((reply["suffix"], reply["cookie_set"]), (SUFFIX, True))
        # The connector, with the owner's key: only the proxy's own cookies.
        status, reply = self.call("POST", "/api/account/proxy/cookie", key=self.admin_key,
                                  body={"cookies": [{"name": "sid", "value": "x", "domain": "bank.example"}]})
        self.assertEqual(status, 400)
        status, reply = self.call("POST", "/api/account/proxy/cookie", key=self.admin_key,
                                  body={"cookies": [{"name": "ezproxy", "value": "second", "domain": f".{SUFFIX}"}]})
        self.assertEqual((status, reply["changed"]), (200, True))
        stored = users.get_user(self.store, self.owner.id)
        assert stored is not None
        self.assertEqual(user_proxy.of(stored, self.store.root).cookie, "ezproxy=second")
        status, me = self.call("GET", "/api/me", cookie=self.owner_cookie)
        self.assertTrue(me["proxy"]["cookie_set"])
        self.assertNotIn("second", json.dumps(me))
        # Setting it from a key is refused: that is for a person at the page.
        status, _ = self.call("POST", "/api/account/proxy", key=self.admin_key, body={"login": LOGIN})
        self.assertIn(status, (401, 403))

    def test_import_status_starts_empty(self) -> None:
        status, reply = self.call("GET", "/api/import", key=self.user_key)
        self.assertEqual((status, reply["rows"], reply["running"]), (200, [], False))


if __name__ == "__main__":
    unittest.main()
