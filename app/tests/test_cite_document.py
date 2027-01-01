"""A whole document's citations (the Word add-in): rendered together, so
numeric styles number by first appearance, clusters are one citation, papers
that read alike get 2020a / 2020b, and the bibliography follows the style.
Then the route, the add-in's manifest and the /word/ headers."""
from __future__ import annotations

import unittest
from typing import Any
import xml.etree.ElementTree as ET

from app.boards import cite
from app.tests.test_lists_routes import LibraryCase

WOOLRICH = "10.1006/nimg.2001.0931"
MINDALIGN = "10.48550/arXiv.2606.20696"


def paper(title: str, last: str, year: int, journal: str = "") -> dict:
    return {"type": "journalArticle", "title": title, "creators": [{"type": "author", "first": "Jo", "last": last}], "year": year, "journal": journal}


RECORDS = {
    "SMITHB": paper("Beta", "Smith", 2020, "Nature"),
    "SMITHA": paper("Alpha", "Smith", 2020),
    "ADAMS": paper("Gamma", "Adams", 2019),
    "BROWN": paper("Zed", "Brown", 2018),
    "NOBODY": {"type": "journalArticle", "title": "No authors", "creators": [], "year": 2020},
    "ABSENT": None,
}


def texts(out: dict) -> list[str]:
    return [cluster["text"] for cluster in out["clusters"]]


class RenderDocumentTest(unittest.TestCase):
    def test_numeric_styles_number_by_first_appearance(self) -> None:
        out = cite.render_document("vancouver", [["SMITHB"], ["BROWN", "ADAMS"], ["SMITHB"], ["SMITHA"]], RECORDS)
        self.assertEqual(texts(out), ["(1)", "(2,3)", "(1)", "(4)"])
        self.assertEqual([entry["key"] for entry in out["bibliography"]], ["SMITHB", "BROWN", "ADAMS", "SMITHA"])
        self.assertTrue(out["bibliography"][0]["text"].startswith("1. Smith"))
        self.assertFalse(out["note"])

    def test_author_date_sorts_clusters_and_bibliography(self) -> None:
        out = cite.render_document("apa", [["SMITHB"], ["BROWN", "ADAMS"]], RECORDS)
        self.assertEqual(texts(out), ["(Smith, 2020)", "(Adams, 2019; Brown, 2018)"])
        self.assertEqual([entry["key"] for entry in out["bibliography"]], ["ADAMS", "BROWN", "SMITHB"])
        self.assertIn("<i>Nature</i>", out["bibliography"][2]["html"])
        self.assertTrue(out["hanging"])

    def test_alike_papers_get_year_suffixes_in_citing_order(self) -> None:
        out = cite.render_document("apa", [["SMITHB"], ["SMITHA"]], RECORDS)
        self.assertEqual(texts(out), ["(Smith, 2020a)", "(Smith, 2020b)"])
        self.assertEqual([entry["key"] for entry in out["bibliography"]], ["SMITHB", "SMITHA"])
        # A style that does not ask for suffixes gets none.
        self.assertEqual(texts(cite.render_document("vancouver", [["SMITHB"], ["SMITHA"]], RECORDS)), ["(1)", "(2)"])

    def test_uncitable_papers_are_reported_not_invented(self) -> None:
        out = cite.render_document("apa", [["ABSENT"], ["ADAMS", "NOBODY"]], RECORDS)
        self.assertEqual(out["missing"], ["ABSENT", "NOBODY"])
        self.assertEqual(out["clusters"][0], {"html": "", "text": "", "missing": ["ABSENT"]})
        self.assertEqual(out["clusters"][1]["text"], "(Adams, 2019)")
        self.assertEqual(out["clusters"][1]["missing"], ["NOBODY"])
        self.assertNotIn("Anon", str(out))
        self.assertEqual([entry["key"] for entry in out["bibliography"]], ["ADAMS"])

    def test_note_styles_and_superscripts(self) -> None:
        self.assertTrue(cite.render_document("chicago-fullnote-bibliography", [["ADAMS"]], RECORDS)["note"])
        self.assertEqual(cite.render_document("nature", [["ADAMS"]], RECORDS)["clusters"][0]["html"], "<sup>1</sup>")

    def test_html_runs_keep_the_formatting(self) -> None:
        plain = {"italic": False, "bold": False, "superscript": False, "subscript": False, "smallCaps": False}
        self.assertEqual(cite.html_runs("<sup>1</sup>"), [{**plain, "text": "1", "superscript": True}])
        runs = cite.html_runs('Adams J. <i>Gamma &amp; <i>Delta</i></i>. <span style="font-variant:small-caps;">Ed</span>')
        # Italics inside italics come out upright, and join the plain text after them.
        self.assertEqual([r["text"] for r in runs], ["Adams J. ", "Gamma & ", "Delta. ", "Ed"])
        self.assertEqual([r["italic"] for r in runs], [False, True, False, False])
        self.assertTrue(runs[3]["smallCaps"])
        self.assertEqual(cite.html_runs(""), [])
        # Unclosed or stray tags never lose text.
        self.assertEqual("".join(r["text"] for r in cite.html_runs("a <b>b</i> c")), "a b c")

    def test_no_style_or_no_citations(self) -> None:
        out = cite.render_document("", [["ADAMS"]], RECORDS)
        self.assertEqual((texts(out), out["bibliography"]), ([""], []))
        out = cite.render_document("apa", [], RECORDS)
        self.assertEqual((out["clusters"], out["bibliography"], out["missing"]), ([], [], []))


class CiteDocumentRouteTest(LibraryCase):
    def setUp(self) -> None:
        super().setUp()
        self.read_server()

    def test_cites_by_key_zkey_or_doi(self) -> None:
        self.assertEqual(self.call("POST", "/api/cite/document", body={"clusters": []})[0], 401)
        status, recent = self.call("GET", "/api/papers/recent", key=self.user_key)
        self.assertEqual(status, 200)
        zkeys = {p["key"]: p["zkey"] for p in recent["papers"]}
        woolrich, mindalign = zkeys[WOOLRICH], zkeys[MINDALIGN]
        nodoi = next(p for p in recent["papers"] if p["key"] not in (WOOLRICH, MINDALIGN))
        body = {"style": "vancouver", "clusters": [[mindalign], [woolrich, MINDALIGN], [nodoi["zkey"]], ["NOSUCHKEY"]]}
        status, out = self.call("POST", "/api/cite/document", key=self.user_key, body=body)
        self.assertEqual(status, 200)
        self.assertEqual(out["style"], "vancouver")
        self.assertEqual([c["text"] for c in out["clusters"]][:2], ["(1)", "(1,2)"])
        self.assertEqual([e["key"] for e in out["bibliography"]], [mindalign, woolrich])
        self.assertEqual(out["missing"], [nodoi["zkey"], "NOSUCHKEY"])
        self.assertNotIn("runs", out["clusters"][0])
        status, out = self.call("POST", "/api/cite/document", key=self.user_key, body={**body, "format": "runs"})
        self.assertEqual(status, 200)
        self.assertEqual("".join(r["text"] for r in out["clusters"][1]["runs"]), "(1,2)")
        self.assertEqual(out["clusters"][3]["runs"], [])
        self.assertTrue(all("runs" in e and e["runs"] for e in out["bibliography"]))
        self.assertEqual(self.call("POST", "/api/cite/document", key=self.user_key, body={**body, "format": "rtf"})[0], 400)

    def test_unknown_style_falls_back_and_limits_hold(self) -> None:
        status, out = self.call("POST", "/api/cite/document", key=self.user_key, body={"style": "../etc/passwd", "clusters": [[WOOLRICH]]})
        self.assertEqual(status, 200)
        self.assertEqual(out["style"], cite.resolve_style(self.cfg.library.cite_style))
        self.assertEqual(self.call("POST", "/api/cite/document", key=self.user_key, body={"clusters": [["x"] * 51]})[0], 400)
        self.assertEqual(self.call("POST", "/api/cite/document", key=self.user_key, body={"clusters": [[]] * 2001})[0], 400)


class WordAddinTest(LibraryCase):
    def test_manifest_names_the_https_address(self) -> None:
        response = self.client.get("/word/manifest.xml", headers={"host": "localhost:25643"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("application/xml"))
        root = ET.fromstring(response.content)
        ns = {"o": "http://schemas.microsoft.com/office/appforoffice/1.1"}
        self.assertEqual(root.find("o:DefaultSettings/o:SourceLocation", ns).get("DefaultValue"), "https://localhost:25643/word/pane.html")
        self.assertIn(b'FunctionName>addCitation<', response.content)
        self.assertIn(b'DefaultValue="Add/Edit Reference"', response.content)
        # One add-in for Word, PowerPoint and Excel, with the same ribbon in
        # each, and no Word-only requirement that would hide it elsewhere.
        hosts = [host.get("Name") for host in root.findall("o:Hosts/o:Host", ns)]
        self.assertEqual(hosts, ["Document", "Presentation", "Workbook"])
        self.assertIn(b'<Host xsi:type="Presentation">', response.content)
        self.assertIn(b'<Host xsi:type="Workbook">', response.content)
        self.assertEqual(response.content.count(b"<FunctionName>addCitation</FunctionName>"), 3)
        self.assertNotIn(b"WordApi", response.content)
        # A Host that is not a host name is not echoed into the manifest.
        response = self.client.get("/word/manifest.xml", headers={"host": 'evil"><x'})
        self.assertNotIn(b"evil", response.content)

    def test_word_pages_may_be_framed_by_office_only(self) -> None:
        word = self.client.get("/word/pane.html")
        self.assertEqual(word.status_code, 200)
        csp = word.headers["content-security-policy"]
        self.assertIn("https://officeapis.public.onecdn.static.microsoft", csp)
        self.assertIn('src="https://officeapis.public.onecdn.static.microsoft/1/office.js"', word.text)
        self.assertIn("frame-ancestors 'self' https://*.officeapps.live.com", csp)
        self.assertNotIn("x-frame-options", word.headers)
        self.assertEqual(word.headers["cross-origin-opener-policy"], "unsafe-none")
        # require-corp would block office.js, which has no CORP header.
        self.assertEqual(word.headers["cross-origin-embedder-policy"], "unsafe-none")
        # Everywhere else keeps the tight policy.
        page = self.client.get("/")
        self.assertIn("frame-ancestors 'none'", page.headers["content-security-policy"])
        self.assertNotIn("officeapis", page.headers["content-security-policy"])
        self.assertEqual(page.headers["x-frame-options"], "DENY")
        self.assertEqual(page.headers["cross-origin-embedder-policy"], "require-corp")


GDOCS = "https://n-abc123def-0lu-script.googleusercontent.com"


class AddinCorsTest(LibraryCase):
    """The add-ins call the citation routes from any https page (Google's
    sandbox, another PRMA serving the Word pages), with an API key; nothing
    else gets CORS."""

    def preflight(self, path: str, origin: str = GDOCS, method: str = "POST", headers: str = "authorization, content-type") -> Any:
        return self.client.options(path, headers={"origin": origin, "access-control-request-method": method, "access-control-request-headers": headers})

    def test_preflight_for_the_add_on_only(self) -> None:
        ok = self.preflight("/api/cite/document")
        self.assertEqual(ok.status_code, 204)
        self.assertEqual(ok.headers["access-control-allow-origin"], GDOCS)
        self.assertNotIn("access-control-allow-credentials", ok.headers)
        self.assertEqual(self.preflight("/api/cite/document", headers="authorization, x-other").status_code, 403)
        self.assertEqual(self.preflight("/api/cite/document", method="DELETE").status_code, 403)
        word = self.preflight("/api/cite/styles", origin="https://prma.example.org:8443", method="GET", headers="authorization")
        self.assertEqual(word.headers["access-control-allow-origin"], "https://prma.example.org:8443")
        for origin in ("http://n-abc-script.googleusercontent.com", "null", "https://x.example/path", "file://"):
            self.assertNotIn("access-control-allow-origin", self.preflight("/api/cite/document", origin=origin).headers)
        self.assertNotIn("access-control-allow-origin", self.preflight("/api/account").headers)
        # The add-ins' "Search in" menu; the lists themselves stay closed.
        self.assertEqual(self.preflight("/api/papers/lists", method="GET").headers["access-control-allow-origin"], GDOCS)
        self.assertNotIn("access-control-allow-origin", self.preflight("/api/lists").headers)

    def test_replies_readable_only_with_a_key(self) -> None:
        with_key = self.client.get("/api/cite/styles", headers={"origin": GDOCS, "authorization": f"Bearer {self.user_key}"})
        self.assertEqual(with_key.status_code, 200)
        self.assertEqual(with_key.headers["access-control-allow-origin"], GDOCS)
        self.assertIn("Origin", with_key.headers["vary"])
        without = self.client.get("/api/cite/styles", headers={"origin": GDOCS})
        self.assertNotIn("access-control-allow-origin", without.headers)
        plain = self.client.get("/api/cite/styles", headers={"origin": "http://prma.example.org", "authorization": f"Bearer {self.user_key}"})
        self.assertNotIn("access-control-allow-origin", plain.headers)
        cookie_only = self.client.get("/api/account", headers={"origin": GDOCS, "authorization": f"Bearer {self.user_key}"})
        self.assertNotIn("access-control-allow-origin", cookie_only.headers)


if __name__ == "__main__":
    unittest.main()
