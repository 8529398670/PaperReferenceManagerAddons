"""BibTeX and RIS in (app/library/bibris.py), as Mendeley exports them, through
the library import (app/library/transfer.py), and RIS out
(app/library/citations.py, GET /api/library/export.ris)."""
from __future__ import annotations

import io
import unittest
import urllib.parse
import zipfile
from pathlib import Path
from typing import Any

from app.library import bibris, citations, transfer
from app.tests.test_ingest import IngestCase
from app.tests import test_library_transfer as transfer_tests
from app.tests.test_library_transfer import PDF, ZipCase, library_items

FIXTURES = Path(__file__).parent / "fixtures"
BIB = (FIXTURES / "mendeley_export.bib").read_bytes()
RIS = (FIXTURES / "mendeley_export.ris").read_bytes()


class BibTexTest(unittest.TestCase):
    def setUp(self) -> None:
        self.parsed = bibris.parse(BIB, bibris.BIB)
        self.by_key = {i.data.get("citationKey"): i for i in self.parsed.items}

    def test_sniffs_each_format(self) -> None:
        self.assertEqual(bibris.sniff(BIB), bibris.BIB)
        self.assertEqual(bibris.sniff(RIS), bibris.RIS)
        self.assertEqual(bibris.sniff(b'<?xml version="1.0"?><rdf:RDF/>'), bibris.RDF)
        self.assertEqual(bibris.sniff(b"just some text"), "")

    def test_a_mendeley_article_keeps_every_field(self) -> None:
        article = self.by_key["Muller2020"]
        data = article.data
        self.assertEqual(data["itemType"], "journalArticle")
        self.assertEqual(data["title"], "Optical response of α-particles & friends")
        self.assertEqual(data["creators"], [
            {"creatorType": "author", "firstName": "Jörg", "lastName": "Müller"},
            {"creatorType": "author", "firstName": "Ana", "lastName": "García"},
            {"creatorType": "author", "name": "World Health Organization"},
        ])
        self.assertEqual((data["publicationTitle"], data["date"], data["volume"], data["issue"], data["pages"]),
                         ("Nature", "2020-03", "579", "7801", "123-130"))
        self.assertEqual(data["DOI"], "10.1038/s41586-020-1234-5")
        self.assertEqual(data["ISSN"], "0028-0836")
        self.assertEqual(data["abstractNote"], "We study the öptical response of \\alpha-particles.")
        self.assertEqual(data["extra"], "arXiv: 2001.01234\nPMID: 32123456")
        self.assertEqual([t["tag"] for t in data["tags"]], ["optics", "particles", "to-read"])
        self.assertEqual([n[1]["note"] for n in article.notes],
                         ["<p>Read for the methods chapter.</p><p>Second paragraph of the note.</p>"])
        self.assertEqual([bibris.file_name(a.path) for a in article.attachments], ["Müller et al. - 2020 - Optical response.pdf"])
        self.assertEqual(article.attachments[0].data["contentType"], "application/pdf")

    def test_windows_paths_and_two_files(self) -> None:
        paper = self.by_key["Smith2019"]
        self.assertEqual([bibris.file_name(a.path) for a in paper.attachments], ["Smith2019.pdf", "supp_material.pdf"])
        self.assertEqual(paper.data["itemType"], "conferencePaper")
        self.assertEqual(paper.data["proceedingsTitle"], "Proceedings of the 36th International Conference on Machine Learning")
        self.assertEqual(paper.data["creators"][1], {"creatorType": "author", "firstName": "Piet", "lastName": "van der Berg"})

    def test_preprint_and_thesis(self) -> None:
        preprint = self.by_key["Lee2021"].data
        self.assertEqual((preprint["itemType"], preprint["archiveID"]), ("preprint", "arXiv:2105.00001"))
        self.assertEqual(preprint["extra"], "primaryclass: cs.LG")
        thesis = self.by_key["Doe2018"].data
        self.assertEqual((thesis["itemType"], thesis["university"], thesis["thesisType"]),
                         ("thesis", "University of Somewhere", "PhD thesis"))

    def test_mendeley_folders_become_collections(self) -> None:
        folders = {c.name: c.items for c in self.parsed.collections}
        self.assertEqual(folders, {"Thesis": ["bib:0", "bib:1"], "Thesis Methods": ["bib:0"]})

    def test_latex(self) -> None:
        self.assertEqual(bibris.latex_to_text(r"{\'\i}t \v{s} \c c \ss{} 50\% {\&} \emph{x} a~b"), "ít š ç ß 50% & x a b")
        self.assertEqual(bibris.latex_to_text(r"a\~{}b", path=True), "a~b")

    def test_a_broken_entry_does_not_stop_the_rest(self) -> None:
        parsed = bibris.parse_bibtex("@article{a, title = {One}\n@article{b, title = {Two}}\n")
        self.assertEqual([i.data["title"] for i in parsed.items], ["Two"])
        with self.assertRaises(bibris.BibError):
            bibris.parse(b"@comment{nothing here}", bibris.BIB)


class RisTest(unittest.TestCase):
    def test_reads_mendeley_ris(self) -> None:
        parsed = bibris.parse(RIS, bibris.RIS)
        article, book = parsed.items
        self.assertEqual(article.data["creators"][0], {"creatorType": "author", "firstName": "Jörg", "lastName": "Müller"})
        self.assertEqual((article.data["date"], article.data["pages"], article.data["publicationTitle"]), ("2020-03-05", "123-130", "Nature"))
        self.assertEqual(article.data["abstractNote"], "An abstract\nthat spans two lines.")
        self.assertEqual([n[1]["note"] for n in article.notes], ["<p>Read for the methods chapter.</p>"])
        self.assertEqual([bibris.file_name(a.path) for a in article.attachments], ["Optical response.pdf"])
        self.assertEqual((book.data["itemType"], book.data["ISBN"], book.data["series"], book.data["place"]),
                         ("book", "978-3-16-148410-0", "Lecture Notes in Things", "Berlin"))

    def test_ris_round_trip(self) -> None:
        items, _ = library_items()
        notes = {"ITEMART1": ["<p>Read this &amp; that</p>"]}
        text = citations.to_ris(citations.papers(items), notes)
        self.assertIn("TY  - JOUR\r\n", text)
        self.assertIn("N1  - Read this & that", text)
        back = {i.data["title"]: i for i in bibris.parse_ris(text).items}
        article = back["Decoding <inner> speech & more"]
        original = items["ITEMART1"]
        for name in ("publicationTitle", "journalAbbreviation", "volume", "issue", "pages", "date", "DOI", "ISSN", "url", "language"):
            self.assertEqual(article.data.get(name), original[name], name)
        self.assertEqual([c.get("lastName") or c.get("name") for c in article.data["creators"]], ["Lovelace", "The BCI Consortium", "Itor"])
        self.assertEqual(article.data["creators"][2]["creatorType"], "editor")
        self.assertEqual({t["tag"] for t in article.data["tags"]}, {"eeg", "auto tag"})
        self.assertEqual([n[1]["note"] for n in article.notes], ["<p>Read this &amp; that</p>"])


class MendeleyZipTest(ZipCase):
    def bib_zip(self) -> Path:
        path = self.root / "mendeley.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("Mendeley export/library.bib", BIB)
            archive.writestr("Mendeley export/PDFs/Müller et al. - 2020 - Optical response.pdf", PDF)
            archive.writestr("Mendeley export/PDFs/Smith2019.pdf", PDF + b"smith")
        return path

    def test_zip_with_pdfs_checks_applies_and_repeats_as_nothing(self) -> None:
        lib = self.library("u1")
        path = self.bib_zip()
        plan = transfer.import_zip(path, lib, apply=False)
        self.assertEqual((plan["format"], plan["papers"], plan["new"], plan["files_new"], plan["notes_new"], plan["collections_new"]),
                         ("bib", 4, 4, 2, 1, 2))
        self.assertEqual(plan["missing_files"], ["C:/Users/claire/supp_material.pdf"])
        self.assertEqual(lib.counts()["items"], 0)
        report = transfer.import_zip(path, lib, apply=True)
        self.assertEqual((report["new"], report["skipped"]), (4, []))
        items, collections, files = lib.snapshot()
        muller = next(d for d in items.values() if d.get("citationKey") == "Muller2020")
        self.assertEqual({collections[c]["name"] for c in muller["collections"]}, {"Thesis", "Thesis Methods"})
        pdfs = sorted(d["filename"] for d in items.values() if d.get("itemType") == "attachment")
        self.assertEqual(pdfs, ["Müller et al. - 2020 - Optical response.pdf", "Smith2019.pdf"])
        self.assertEqual(sorted(Path(p).read_bytes() for p in files.values()), sorted([PDF, PDF + b"smith"]))
        again = transfer.import_zip(path, lib, apply=True)
        self.assertEqual((again["new"], again["unchanged"], again["files_new"], again["notes_new"], again["collections_new"]),
                         (0, 4, 0, 0, 0))

    def test_a_lone_bib_and_a_paper_already_there(self) -> None:
        lib = self.library("u1", fill=True)
        path = self.root / "one.bib"
        path.write_text("@article{x, title = {Something else}, author = {Lovelace, Ada}, "
                        "doi = {10.1088/1741-2552/ad0001}, mendeley-tags = {from-mendeley}}\n", encoding="utf-8")
        report = transfer.import_zip(path, lib, apply=True)
        self.assertEqual((report["format"], report["new"], report["updated"], report["matched_by"]["doi"]), ("bib", 0, 1, 1))
        items, _, _ = lib.snapshot()
        self.assertEqual(items["ITEMART1"]["title"], "Something else")
        self.assertEqual(items["ITEMART1"]["tags"], [{"tag": "from-mendeley"}])

    def test_a_zip_made_on_a_mac(self) -> None:
        # macOS zip (and Finder's Compress) store UTF-8 names without the UTF-8
        # flag: "Müller ….pdf" must still be found. The fixture is a real one.
        path = FIXTURES / "mendeley_mac.zip"
        with zipfile.ZipFile(path) as archive:
            self.assertTrue(all(not i.flag_bits & 0x800 for i in archive.infolist()))
        lib = self.library("u1")
        report = transfer.import_zip(path, lib, apply=True)
        self.assertEqual((report["new"], report["files_new"], report["missing_files"]),
                         (4, 2, ["C:/Users/claire/supp_material.pdf"]))
        items, _, _ = lib.snapshot()
        self.assertIn("M\u00fcller et al. - 2020 - Optical response.pdf",
                      [d.get("filename") for d in items.values() if d.get("itemType") == "attachment"])

    def test_a_file_named_twice_in_the_zip_is_not_guessed(self) -> None:
        lib = self.library("u1")
        path = self.root / "twice.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("x.ris", "TY  - JOUR\nTI  - T\nL1  - /home/me/a.pdf\nER  - \n")
            archive.writestr("one/a.pdf", PDF)
            archive.writestr("two/a.pdf", PDF + b"2")
        report = transfer.import_zip(path, lib, apply=False)
        self.assertEqual((report["format"], report["files_new"], report["missing_files"]), ("ris", 0, ["/home/me/a.pdf"]))

    def test_not_an_export(self) -> None:
        lib = self.library("u1")
        path = self.root / "notes.txt"
        path.write_text("hello", encoding="utf-8")
        with self.assertRaises(transfer.TransferError):
            transfer.import_zip(path, lib, apply=False)


class MendeleyRoutesTest(IngestCase):
    keep_here = transfer_tests.RoutesTest.keep_here
    wait_import = transfer_tests.RoutesTest.wait_import

    def test_ris_export_and_bib_upload(self) -> None:
        lib = self.keep_here()
        items, collections = library_items()
        lib.put_records(list(collections.items()), [(k, d) for k, d in items.items() if not d.get("parentItem")]
                        + [(k, d) for k, d in items.items() if d.get("parentItem")])
        auth = {"authorization": "Bearer " + self.mine}
        response = self.client.get("/api/library/export.ris?collection=COLLTOP1", headers=auth)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.headers["content-type"].startswith("application/x-research-info-systems"))
        self.assertIn(".ris", response.headers["content-disposition"])
        self.assertIn("TY  - JOUR", response.text)
        self.assertIn("N1  - Read this & that", response.text)
        self.assertNotIn("TY  - THES", response.text)

        query = urllib.parse.urlencode({"size": len(BIB), "offset": 0})
        response = self.client.post("/api/library/import/file?" + query, content=BIB,
                                    headers=auth | {"content-type": "application/octet-stream"})
        self.assertEqual(response.json()["state"], "uploaded", response.text)
        status, body = self.call("POST", "/api/library/import/run", key=self.mine, body={"apply": False})
        self.assertEqual(status, 202, body)
        body: dict[str, Any] = self.wait_import()
        self.assertEqual((body["state"], body["report"]["format"], body["report"]["new"]), ("checked", "bib", 4), body)
