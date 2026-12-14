"""Zotero RDF both ways (app/library/zotero_rdf.py), the .zip around it
(app/library/transfer.py), CSL JSON and BibTeX (app/library/citations.py),
and the Library screen's routes (app/routes/library_transfer.py)."""
from __future__ import annotations

import io
import json
import tempfile
import threading
import unittest
import urllib.parse
import zipfile
from pathlib import Path
from typing import Any

from app.library import citations, native, transfer, zotero_rdf
from app.tests.test_ingest import IngestCase
from app.tests.test_native_library import open_store

PDF = b"%PDF-1.4\n" + bytes(range(256)) * 40


def library_items() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    collections = {
        "COLLTOP1": {"key": "COLLTOP1", "name": "Inner speech", "parentCollection": False},
        "COLLSUB1": {"key": "COLLSUB1", "name": "EEG & fMRI", "parentCollection": "COLLTOP1"},
        "COLLELS1": {"key": "COLLELS1", "name": "Other", "parentCollection": False},
    }
    items = {
        "ITEMART1": {
            "key": "ITEMART1", "itemType": "journalArticle", "title": "Decoding <inner> speech & more",
            "creators": [{"creatorType": "author", "firstName": "Ada", "lastName": "Lovelace"},
                         {"creatorType": "author", "name": "The BCI Consortium"},
                         {"creatorType": "editor", "firstName": "Ed", "lastName": "Itor"}],
            "publicationTitle": "Journal of Neural Engineering", "journalAbbreviation": "J. Neural Eng.",
            "volume": "21", "issue": "4", "pages": "045001", "date": "2024-08-27", "DOI": "10.1088/1741-2552/ad0001",
            "ISSN": "1741-2552", "PMID": "39000001", "abstractNote": "We decode.\nTwo lines.", "url": "https://example.org/a",
            "accessDate": "2024-09-01T10:00:00Z", "language": "en", "extra": "Citation Key: love2024",
            "tags": [{"tag": "eeg"}, {"tag": "auto tag", "type": 1}], "collections": ["COLLSUB1"],
            "relations": {"dc:relation": ["http://zotero.org/users/local/abc/items/ITEMPRE1"]},
            "dateAdded": "2023-05-06T07:08:09Z", "dateModified": "2024-09-01T10:00:00Z",
        },
        "ITEMPRE1": {
            "key": "ITEMPRE1", "itemType": "preprint", "title": "A preprint with no DOI at all",
            "creators": [{"creatorType": "author", "firstName": "Grace", "lastName": "Hopper"}],
            "repository": "arXiv", "archiveID": "arXiv:2401.00001", "genre": "Preprint", "date": "2024",
            "tags": [], "collections": ["COLLTOP1", "COLLELS1"],
            "relations": {"dc:relation": "http://zotero.org/users/local/abc/items/ITEMART1"},
            "dateAdded": "2024-01-02T00:00:00Z",
        },
        "ITEMTHE1": {"key": "ITEMTHE1", "itemType": "thesis", "title": "A thesis on decoding", "university": "WSU",
                     "thesisType": "PhD", "place": "Pullman", "date": "2022", "creators": [], "tags": [], "collections": []},
        "ITEMSEC1": {"key": "ITEMSEC1", "itemType": "bookSection", "title": "A chapter", "bookTitle": "The Book",
                     "publisher": "MIT Press", "place": "Cambridge", "edition": "2", "pages": "1-20", "series": "Neuro",
                     "creators": [], "tags": [], "collections": []},
        "ITEMCON1": {"key": "ITEMCON1", "itemType": "conferencePaper", "title": "A conference paper",
                     "proceedingsTitle": "Proceedings of NER", "conferenceName": "IEEE NER", "creators": [], "tags": [], "collections": []},
        "NOTECHL1": {"key": "NOTECHL1", "itemType": "note", "parentItem": "ITEMART1",
                     "note": "<p>Read this &amp; that</p>", "tags": [{"tag": "todo"}], "collections": [], "relations": {}},
        "NOTEALN1": {"key": "NOTEALN1", "itemType": "note", "note": "<p>A standalone note</p>", "tags": [],
                     "collections": ["COLLTOP1"], "relations": {}},
        "ATTAPDF1": {"key": "ATTAPDF1", "itemType": "attachment", "parentItem": "ITEMART1", "linkMode": "imported_file",
                     "title": "Full Text PDF", "contentType": "application/pdf", "filename": "Lovelace 2024.pdf",
                     "url": "https://example.org/a.pdf", "accessDate": "2024-09-01T10:00:00Z", "tags": [], "relations": {}},
        "ATTALNK1": {"key": "ATTALNK1", "itemType": "attachment", "parentItem": "ITEMPRE1", "linkMode": "linked_url",
                     "title": "arXiv page", "url": "https://arxiv.org/abs/2401.00001", "tags": [], "relations": {}},
    }
    return items, collections


class RdfTest(unittest.TestCase):
    def test_every_field_comes_back(self) -> None:
        items, collections = library_items()
        parsed = zotero_rdf.parse(zotero_rdf.to_rdf(items, collections, {"ATTAPDF1": "files/ATTAPDF1/Lovelace 2024.pdf"}))
        by_key = {p.prma_key: p for p in parsed.items if p.prma_key}
        self.assertEqual(sorted(by_key), ["ITEMART1", "ITEMCON1", "ITEMPRE1", "ITEMSEC1", "ITEMTHE1"])
        for key, item in by_key.items():
            original = items[key]
            for name, value in original.items():
                if name in ("key", "collections", "relations", "dateModified"):
                    continue
                self.assertEqual(item.data.get(name), value, f"{key}.{name}")
        article = by_key["ITEMART1"]
        self.assertNotIn("PRMA-Key", article.data.get("extra", ""))
        self.assertEqual([n[1]["note"] for n in article.notes], ["<p>Read this &amp; that</p>"])
        self.assertEqual(article.notes[0][1]["tags"], [{"tag": "todo"}])
        self.assertEqual([(a.path, a.data["title"]) for a in article.attachments], [("files/ATTAPDF1/Lovelace 2024.pdf", "Full Text PDF")])
        self.assertEqual(article.attachments[0].data["contentType"], "application/pdf")
        self.assertEqual(by_key["ITEMPRE1"].attachments[0].data["url"], "https://arxiv.org/abs/2401.00001")
        self.assertEqual(article.related, ["#item_ITEMPRE1"])
        notes = [p for p in parsed.items if p.data["itemType"] == "note"]
        self.assertEqual([n.data["note"] for n in notes], ["<p>A standalone note</p>"])
        tree = {c.name: (c.parent, sorted(c.items)) for c in parsed.collections}
        self.assertEqual(tree["EEG & fMRI"], ("#collection_COLLTOP1", ["#item_ITEMART1"]))
        self.assertEqual(tree["Inner speech"], ("", ["#item_ITEMPRE1", "#item_NOTEALN1"]))

    def test_a_field_the_type_lacks_goes_to_extra(self) -> None:
        items = {"ITEMX001": {"key": "ITEMX001", "itemType": "thesis", "title": "T", "volume": "3", "creators": []}}
        parsed = zotero_rdf.parse(zotero_rdf.to_rdf(items, {}, prma_keys=False))
        self.assertEqual(parsed.items[0].data["extra"], "volume: 3")

    def test_reads_what_zotero_itself_exports(self) -> None:
        # Zotero 10's own "Zotero RDF" export (with files) of this module's sample,
        # after an edit and a new note and paper in Zotero.
        data = (Path(__file__).parent / "fixtures" / "zotero10_export.rdf").read_bytes()
        parsed = zotero_rdf.parse(data)
        items, _ = library_items()
        by_key = {p.prma_key: p for p in parsed.items if p.prma_key}
        self.assertEqual(sorted(by_key), ["ITEMART1", "ITEMCON1", "ITEMPRE1", "ITEMSEC1", "ITEMTHE1"])
        skip = {"key", "collections", "relations", "dateModified", "dateAdded", "tags", "extra", "citationKey", "title"}
        for key, item in by_key.items():
            for name, value in items[key].items():
                if name not in skip:
                    self.assertEqual(item.data.get(name), value, f"{key}.{name}")
        self.assertEqual(by_key["ITEMTHE1"].data["title"], "A thesis on decoding, revised in Zotero")
        article = by_key["ITEMART1"]
        self.assertEqual(sorted(n[1]["note"] for n in article.notes), ["<p>A note written in Zotero</p>", "<p>Read this &amp; that</p>"])
        self.assertEqual([a.path for a in article.attachments if a.path], ["files/3/Lovelace 2024.pdf"])
        self.assertEqual(article.data["accessDate"], "2024-09-01T10:00:00Z")
        fresh = [p for p in parsed.items if p.data.get("title") == "A paper added in Zotero only"]
        self.assertEqual(fresh[0].data["DOI"], "10.5555/zotero.only.1")
        tree = {c.name: c.parent for c in parsed.collections}
        self.assertEqual(set(tree), {"Inner speech", "EEG & fMRI", "Other"})

    def test_refuses_doctypes_and_non_rdf(self) -> None:
        with self.assertRaises(zotero_rdf.RdfError):
            zotero_rdf.parse(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"/>')
        with self.assertRaises(zotero_rdf.RdfError):
            zotero_rdf.parse(b"<html/>")


class ZipCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = open_store(self.root)

    def library(self, name: str, fill: bool = False) -> native.NativeLibrary:
        native.create(self.store, name)
        lib = native.NativeLibrary(self.store, name, self.root / name)
        if fill:
            items, collections = library_items()
            parents = [(k, d) for k, d in items.items() if not d.get("parentItem")]
            lib.put_records(list(collections.items()), parents + [(k, d) for k, d in items.items() if d.get("parentItem")])
            source = self.root / "src.pdf"
            source.write_bytes(PDF)
            lib.place("ATTAPDF1", source, "Lovelace 2024.pdf", 1_700_000_000_000)
        return lib

    def export(self, lib: native.NativeLibrary, **kwargs: Any) -> Path:
        pipe, out = transfer.Pipe(), io.BytesIO()

        def run() -> None:
            try:
                transfer.export_zip(lib, pipe, **kwargs)
            except BaseException as error:  # noqa: BLE001
                pipe.close(error)
            else:
                pipe.close()

        thread = threading.Thread(target=run)
        thread.start()
        for chunk in pipe.chunks(timeout=30):
            out.write(chunk)
        thread.join()
        path = self.root / f"export-{len(list(self.root.glob('export-*')))}.zip"
        path.write_bytes(out.getvalue())
        return path


class ZipTest(ZipCase):
    def test_round_trip_into_an_empty_library_is_the_same_library(self) -> None:
        source = self.library("u1", fill=True)
        path = self.export(source)
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            self.assertIn("PRMA Library/PRMA Library.rdf", names)
            self.assertEqual(archive.read("PRMA Library/files/ATTAPDF1/Lovelace 2024.pdf"), PDF)
        target = self.library("u2")
        plan = transfer.import_zip(path, target, apply=False)
        self.assertEqual((plan["papers"], plan["new"], plan["notes_new"], plan["files_new"], plan["links_new"], plan["collections_new"]),
                         (5, 5, 2, 1, 1, 3))
        self.assertEqual(target.counts()["items"], 0)  # a check writes nothing
        report = transfer.import_zip(path, target, apply=True)
        self.assertEqual((report["new"], report["skipped"], report["missing_files"]), (5, [], []))
        before, _, files_before = source.snapshot()
        after, collections, files_after = target.snapshot()
        # Papers keep their keys (PRMA-Key), and every field.
        for key in ("ITEMART1", "ITEMPRE1", "ITEMTHE1", "ITEMSEC1", "ITEMCON1"):
            for name, value in before[key].items():
                if name in ("dateModified", "relations", "collections"):
                    continue
                self.assertEqual(after[key].get(name), value, f"{key}.{name}")
        self.assertEqual(zotero_rdf.relation_keys(after["ITEMART1"]), ["ITEMPRE1"])
        names = {collections[c]["name"] for c in after["ITEMPRE1"]["collections"]}
        self.assertEqual(names, {"Inner speech", "Other"})
        pdfs = [Path(p).read_bytes() for p in files_after.values()]
        self.assertEqual(pdfs, [PDF])
        # Done again: nothing changes.
        again = transfer.import_zip(path, target, apply=True)
        self.assertEqual((again["new"], again["updated"], again["unchanged"], again["notes_new"], again["files_new"], again["links_new"]),
                         (0, 0, 5, 0, 0, 0))
        del files_before

    def test_back_from_zotero_updates_the_same_papers(self) -> None:
        lib = self.library("u1", fill=True)
        path = self.export(lib)
        # What Zotero gives back: its own keys, an edited title, a new note.
        rdf = zipfile.ZipFile(path).read("PRMA Library/PRMA Library.rdf").decode()
        rdf = rdf.replace("#item_", "#zotero_").replace("A thesis on decoding", "A thesis on decoding, revised")
        rdf = rdf.replace("Read this &amp;amp; that&lt;/p&gt;", "Read this &amp;amp; that&lt;/p&gt;&lt;p&gt;and more&lt;/p&gt;")
        edited = self.root / "edited.zip"
        with zipfile.ZipFile(path) as old, zipfile.ZipFile(edited, "w") as new:
            for info in old.infolist():
                new.writestr(info, rdf if info.filename.endswith(".rdf") else old.read(info))
        report = transfer.import_zip(edited, lib, apply=True)
        self.assertEqual((report["new"], report["updated"], report["matched_by"]["prma_key"]), (0, 1, 5), report)
        self.assertEqual((report["notes_new"], report["files_new"]), (1, 0))
        items, _, _ = lib.snapshot()
        self.assertEqual(items["ITEMTHE1"]["title"], "A thesis on decoding, revised")
        self.assertEqual(items["ITEMART1"]["dateAdded"], "2023-05-06T07:08:09Z")
        self.assertEqual(sum(1 for d in items.values() if d.get("parentItem") == "ITEMART1" and d["itemType"] == "note"), 2)

    def test_a_foreign_export_matches_by_doi_and_title(self) -> None:
        lib = self.library("u1", fill=True)
        items, _ = library_items()
        foreign = {"FORE0001": dict(items["ITEMART1"], key="FORE0001", volume="22"),
                   "FORE0002": dict(items["ITEMPRE1"], key="FORE0002")}
        rdf = zotero_rdf.to_rdf(foreign, {}, prma_keys=False)
        path = self.root / "foreign.rdf"
        path.write_bytes(rdf)
        report = transfer.import_zip(path, lib, apply=True)
        self.assertEqual((report["new"], report["matched_by"]["doi"], report["matched_by"]["title"]), (0, 1, 1), report)
        self.assertEqual(lib.snapshot()[0]["ITEMART1"]["volume"], "22")

    def test_one_collection_or_some_papers(self) -> None:
        lib = self.library("u1", fill=True)
        path = self.export(lib, collection="COLLTOP1")
        parsed = transfer.Archive(path).parsed
        self.assertEqual(sorted(p.prma_key or p.data["itemType"] for p in parsed.items), ["ITEMART1", "ITEMPRE1", "note"])
        self.assertEqual(sorted(c.name for c in parsed.collections), ["EEG & fMRI", "Inner speech"])
        path = self.export(lib, keys={"ITEMTHE1"})
        self.assertEqual([p.prma_key for p in transfer.Archive(path).parsed.items], ["ITEMTHE1"])

    def test_paths_outside_the_folder_are_never_read(self) -> None:
        lib = self.library("u1")
        items = {"ITEMZIP1": {"key": "ITEMZIP1", "itemType": "book", "title": "Zip slip book title", "creators": []},
                 "ATTAZIP1": {"key": "ATTAZIP1", "itemType": "attachment", "parentItem": "ITEMZIP1", "title": "x",
                              "contentType": "application/pdf", "linkMode": "imported_file"}}
        rdf = zotero_rdf.to_rdf(items, {}, {"ATTAZIP1": "../secret.pdf"})
        path = self.root / "slip.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("export/export.rdf", rdf)
            archive.writestr("secret.pdf", PDF)
        report = transfer.import_zip(path, lib, apply=True)
        self.assertEqual((report["files_new"], report["missing_files"]), (0, ["../secret.pdf"]))


class CitationsTest(unittest.TestCase):
    def test_csl_and_bibtex(self) -> None:
        items, _ = library_items()
        chosen = citations.papers(items)
        csl = {e["id"]: e for e in citations.to_csl(chosen)}
        article = csl["10.1088/1741-2552/ad0001"]
        self.assertEqual((article["type"], article["container-title"], article["issued"]), ("article-journal", "Journal of Neural Engineering", {"date-parts": [[2024, 8, 27]]}))
        self.assertEqual(article["author"], [{"family": "Lovelace", "given": "Ada"}, {"literal": "The BCI Consortium"}])
        self.assertEqual(csl["nodoi-zotero-ITEMPRE1"]["publisher"], "arXiv")
        bib = citations.to_bibtex(chosen)
        self.assertIn("@article{lovelace2024decoding,", bib)
        self.assertIn("title = {{Decoding <inner> speech \\& more}}", bib)
        self.assertIn("author = {Lovelace, Ada and {The BCI Consortium}}", bib)
        self.assertIn("eprint = {2401.00001}", bib)
        self.assertIn("@phdthesis{", bib)
        self.assertIn("school = {WSU}", bib)


class RoutesTest(IngestCase):
    def keep_here(self) -> native.NativeLibrary:
        self.assertEqual(self.connect(self.user_cookie)[0], 200)
        status, _ = self.call("POST", "/api/account/library/native", cookie=self.user_cookie,
                              body={"csrf_token": self.csrf(self.user_cookie)})
        self.assertEqual(status, 200)
        from app.models import users

        service = self.libraries.for_user(users.get_user(self.store, self.user.id), start=False)
        assert isinstance(service.library, native.NativeLibrary)
        return service.library

    def test_export_and_import_over_http(self) -> None:
        lib = self.keep_here()
        items, collections = library_items()
        lib.put_records(list(collections.items()), [(k, d) for k, d in items.items() if not d.get("parentItem")]
                        + [(k, d) for k, d in items.items() if d.get("parentItem")])
        response = self.client.get("/api/library/export.zip", headers={"authorization": "Bearer " + self.mine})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("attachment;", response.headers["content-disposition"])
        archive = response.content
        self.assertIn("PRMA Library/PRMA Library.rdf", zipfile.ZipFile(io.BytesIO(archive)).namelist())
        response = self.client.get("/api/library/export.bib?collection=COLLTOP1", headers={"authorization": "Bearer " + self.mine})
        self.assertEqual(response.status_code, 200)
        self.assertIn("@article{", response.text)
        self.assertNotIn("@phdthesis", response.text)
        csl = self.client.get("/api/library/export.json", headers={"authorization": "Bearer " + self.mine}).json()
        self.assertEqual(len(csl), 5)

        # Upload it back in pieces, check, import.
        piece = 1024
        with unittest.mock.patch("app.routes.library_transfer.PIECE", piece):
            for offset in range(0, len(archive), piece):
                query = urllib.parse.urlencode({"size": len(archive), "offset": offset})
                response = self.client.post("/api/library/import/file?" + query, content=archive[offset:offset + piece],
                                            headers={"authorization": "Bearer " + self.mine, "content-type": "application/octet-stream"})
                self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["state"], "uploaded")
        status, body = self.call("POST", "/api/library/import/run", key=self.mine, body={"apply": False})
        self.assertEqual(status, 202, body)
        body = self.wait_import()
        self.assertEqual((body["state"], body["report"]["unchanged"], body["report"]["new"]), ("checked", 5, 0), body)
        status, body = self.call("POST", "/api/library/import/run", key=self.mine, body={"apply": True})
        body = self.wait_import()
        self.assertEqual(body["state"], "done", body)
        self.assertEqual(self.call("POST", "/api/library/import/run", key=self.mine, body={"apply": True})[0], 409)

    def wait_import(self) -> dict[str, Any]:
        import time

        for _ in range(200):
            status, body = self.call("GET", "/api/library/import", key=self.mine)
            if body["state"] not in ("checking", "importing"):
                return body
            time.sleep(0.05)
        self.fail("the import never finished")

    def test_a_library_not_kept_here_is_refused(self) -> None:
        self.choose_server(self.user, self.owner)
        status, body = self.call("GET", "/api/library/import", key=self.mine)
        self.assertEqual(status, 403, body)
        response = self.client.get("/api/library/export.zip", headers={"authorization": "Bearer " + self.admin_key})
        self.assertEqual(response.status_code, 409)
        self.assertIn("kept on this server", json.loads(response.text)["error"])


import unittest.mock  # noqa: E402  (used in RoutesTest)
