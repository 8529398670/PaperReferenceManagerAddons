"""Mendeley 2, the one-way import (app/mendeley/): the API client against a
fake Mendeley, the sync into a library kept here, files downloaded when
first opened, the sealed tokens, and the Account screen's routes."""
from __future__ import annotations

import json
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path
from typing import Any

from app.core import db, encryption
from app.library import native
from app.mendeley import account, client, importer
from app.mendeley.client import Answer, App, Client, Tokens
from app.models import sealed

KEY_HEX = "ab" * 32
APP = App("123", "app-secret", "https://prma.example.com/mendeley/callback")
PDF_BYTES = b"%PDF-1.4\n% a Mendeley file\n%%EOF\n"


def document(doc_id: str, title: str, **fields: Any) -> dict[str, Any]:
    doc = {"id": doc_id, "title": title, "type": "journal", "year": 2024, "month": 8, "day": 10,
           "authors": [{"first_name": "Julia", "last_name": "Stark"}], "source": "Brain",
           "created": "2026-07-10T10:13:42.370Z", "last_modified": "2026-07-10T10:13:42.370Z",
           "identifiers": {}, "keywords": ["speech"], "websites": ["https://example.org/a", "files/5/a.pdf"]}
    doc.update(fields)
    return doc


class FakeMendeley:
    """Answers the paths the client asks, like api.mendeley.com, and records
    every request. A token is good until expire() is called."""

    def __init__(self) -> None:
        self.documents: list[dict[str, Any]] = []
        self.deleted: list[str] = []
        self.folders: list[dict[str, Any]] = []
        self.members: dict[str, list[str]] = {}
        self.files: list[dict[str, Any]] = []
        self.annotations: list[dict[str, Any]] = []
        self.requests: list[tuple[str, str, dict[str, Any]]] = []
        self.access = "access-1"
        self.issued = 1
        self.refresh = "refresh-1"
        self.throttle = 0

    def expire(self) -> None:
        self.access = "expired"

    def __call__(self, method: str, url: str, params: dict[str, Any] | None, headers: dict[str, str],
                 data: dict[str, str] | None, follow: bool, timeout: float) -> Answer:
        parsed = urllib.parse.urlparse(url)
        query = dict(urllib.parse.parse_qsl(parsed.query))
        query.update({k: str(v) for k, v in (params or {}).items()})
        self.requests.append((method, parsed.path, query))
        if parsed.netloc == "files.example.org":
            return Answer(200, {}, PDF_BYTES)
        if parsed.path == "/oauth/token":
            assert data is not None and data["client_secret"] == APP.client_secret
            if data["grant_type"] == "authorization_code" and data["code"] != "good-code":
                return Answer(400, {}, b'{"error":"invalid_grant"}')
            if data["grant_type"] == "refresh_token" and data["refresh_token"] != self.refresh:
                return Answer(400, {}, b'{"error":"invalid_grant"}')
            self.issued += 1
            self.access = f"access-{self.issued}"
            return Answer(200, {}, json.dumps({"access_token": self.access, "refresh_token": self.refresh,
                                               "expires_in": 3600}).encode())
        if headers.get("Authorization") != f"Bearer {self.access}":
            return Answer(401, {}, b"{}")
        if self.throttle:
            self.throttle -= 1
            return Answer(429, {"retry-after": "1"}, b"{}")
        path = parsed.path
        if path == "/profiles/me":
            return self.json({"id": "profile-1", "display_name": "Claire M"})
        if path == "/documents" and "deleted_since" in query:
            return self.page([{"id": d} for d in self.deleted], query, path)
        if path == "/documents":
            since = query.get("modified_since", "")
            return self.page([d for d in self.documents if d["last_modified"] > since], query, path)
        if path == "/folders":
            return self.page(self.folders, query, path)
        if path.startswith("/folders/") and path.endswith("/documents"):
            return self.page([{"id": d} for d in self.members.get(path.split("/")[2], [])], query, path)
        if path == "/annotations":
            if int(query.get("limit") or 0) > 200:
                return Answer(400, {}, b'{"message":"Requested page size is too large."}')
            since = query.get("modified_since", "")
            return self.page([a for a in self.annotations if a["last_modified"] > since], query, path)
        if path == "/files":
            return self.page(self.files, query, path)
        if path.startswith("/files/"):
            return Answer(303, {"location": "https://files.example.org/" + path.split("/")[2]}, b"")
        return Answer(404, {}, b'{"message":"No service found for your request"}')

    @staticmethod
    def json(body: Any, headers: dict[str, str] | None = None) -> Answer:
        return Answer(200, headers or {}, json.dumps(body).encode())

    def page(self, rows: list[dict[str, Any]], query: dict[str, str], path: str) -> Answer:
        """Two rows a page, so paging is always exercised."""
        start = int(query.get("marker") or 0)
        headers = {}
        if start + 2 < len(rows):
            headers["link"] = f'<https://api.mendeley.com{path}?marker={start + 2}>; rel="next", <https://x>; rel="last"'
        return self.json(rows[start:start + 2], headers)


def open_store(root: Path) -> db.Store:
    store = db.Store(root / "app.db", KEY_HEX, encrypt_at_rest=True)
    store.initialise()
    return store


class ClientTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = FakeMendeley()

    def client(self, tokens: Tokens | None = None) -> tuple[Client, list[Tokens]]:
        kept: list[Tokens] = []
        tokens = tokens or Tokens("access-1", "refresh-1", time.time() + 3600)
        return Client(APP, tokens, kept.append, self.fake, sleep=lambda _: None), kept

    def test_authorize_url_asks_for_the_registered_callback(self) -> None:
        url = urllib.parse.urlparse(client.authorize_url(APP, "s1"))
        query = dict(urllib.parse.parse_qsl(url.query))
        self.assertEqual((url.netloc, url.path), ("api.mendeley.com", "/oauth/authorize"))
        self.assertEqual(query, {"client_id": "123", "redirect_uri": APP.redirect_uri, "response_type": "code",
                                 "scope": "all", "state": "s1"})

    def test_code_exchange(self) -> None:
        tokens = client.exchange_code(APP, "good-code", self.fake)
        self.assertEqual(tokens.access, self.fake.access)
        with self.assertRaises(client.AuthError):
            client.exchange_code(APP, "forged", self.fake)

    def test_pages_follow_the_link_header(self) -> None:
        self.fake.documents = [document(f"d{i}", f"A long enough title {i}") for i in range(5)]
        api, _ = self.client()
        self.assertEqual([d["id"] for d in api.documents()], ["d0", "d1", "d2", "d3", "d4"])

    def test_a_refused_token_is_renewed_once_and_kept(self) -> None:
        self.fake.expire()
        api, kept = self.client()
        self.assertEqual(api.profile()["display_name"], "Claire M")
        self.assertEqual([t.access for t in kept], [self.fake.access])

    def test_a_token_near_its_end_is_renewed_before_use(self) -> None:
        api, kept = self.client(Tokens("access-1", "refresh-1", time.time() + 10))
        api.profile()
        self.assertEqual(len(kept), 1)

    def test_a_revoked_refresh_token_asks_to_connect_again(self) -> None:
        self.fake.expire()
        self.fake.refresh = "rotated"
        api, _ = self.client()
        with self.assertRaises(client.AuthError):
            api.profile()

    def test_one_429_is_waited_out_two_end_the_run(self) -> None:
        self.fake.throttle = 1
        api, _ = self.client()
        self.assertEqual(api.profile()["id"], "profile-1")
        self.fake.throttle = 2
        with self.assertRaises(client.MendeleyError) as raised:
            api.profile()
        self.assertEqual(raised.exception.status, 429)

    def test_download_follows_the_redirect_without_the_token(self) -> None:
        api, _ = self.client()
        self.assertEqual(api.download("f1"), PDF_BYTES)


class MappingTest(unittest.TestCase):
    def test_document_to_zotero(self) -> None:
        data = importer.to_zotero(document(
            "d1", "Inner speech", identifiers={"doi": "https://doi.org/10.1111/EJN.16470", "issn": "1460-9568", "pmid": "42"},
            volume="n/a", pages="1-9", editors=[{"first_name": "E", "last_name": "Ditor"}], tags=["mine"], starred=True))
        self.assertEqual(data["itemType"], "journalArticle")
        self.assertEqual(data["date"], "2024-08-10")
        self.assertEqual(data["DOI"], "10.1111/EJN.16470")
        self.assertEqual(data["publicationTitle"], "Brain")
        self.assertEqual(data["extra"], "PMID: 42")
        self.assertNotIn("volume", data)
        self.assertEqual(data["url"], "https://example.org/a")
        self.assertEqual([c["creatorType"] for c in data["creators"]], ["author", "editor"])
        self.assertEqual({t["tag"] for t in data["tags"]}, {"mine", "speech", "starred"})
        self.assertEqual(data["dateAdded"], "2026-07-10T10:13:42Z")
        self.assertEqual(importer.to_zotero(document("d2", "A chapter", type="book_section"))["bookTitle"], "Brain")


class SyncTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = open_store(self.root)
        native.create(self.store, "u7")
        self.lib = native.NativeLibrary(self.store, "u7", self.root / "cache")
        self.fake = FakeMendeley()
        account.connect(self.store, 7, Tokens("access-1", "refresh-1", time.time() + 3600), {"id": "profile-1"}, KEY_HEX)
        self.addCleanup(native.FETCHERS.pop, importer.FETCH_SCHEME, None)

    def sync(self, **options: Any) -> dict[str, Any]:
        api = Client(APP, Tokens("access-1", "refresh-1", time.time() + 3600), opener=self.fake, sleep=lambda _: None)
        return importer.sync(self.lib, self.store, 7, api, **options)

    def have(self, **fields: Any) -> None:
        data = {"key": "HAVE0001", "itemType": "journalArticle", "title": "Inner speech and aphasia", "date": "2024",
                "pages": "", "publicationTitle": "My journal", "abstractNote": "",
                "creators": [{"creatorType": "author", "firstName": "J", "lastName": "Stark"}],
                "tags": [{"tag": "mine"}], "collections": [], "dateAdded": "2020-01-01T00:00:00Z"}
        data.update(fields)
        self.lib.put_records([], [("HAVE0001", data)])

    def items(self) -> dict[str, dict[str, Any]]:
        return self.lib.snapshot()[0]

    def papers(self) -> dict[str, dict[str, Any]]:
        return {k: d for k, d in self.items().items() if d["itemType"] not in ("note", "attachment", "annotation")}

    def test_first_sync_brings_everything_and_matches_what_is_here(self) -> None:
        self.lib.put_records([], [
            ("HAVE0001", {"key": "HAVE0001", "itemType": "journalArticle", "title": "Already here by DOI",
                          "DOI": "10.1000/abc", "tags": [{"tag": "prma"}], "collections": [], "dateAdded": "2020-01-01T00:00:00Z"}),
            ("HAVE0002", {"key": "HAVE0002", "itemType": "journalArticle", "title": "Inner speech and aphasia",
                          "date": "2024", "creators": [{"creatorType": "author", "firstName": "J", "lastName": "Stark"}]}),
        ])
        self.fake.documents = [
            document("d1", "Already here by DOI", identifiers={"doi": "10.1000/ABC"}),
            document("d2", "Inner Speech and Aphasia"),
            document("d3", "Something new entirely", notes="<p>My <b>note</b></p>", file_attached=True),
        ]
        self.fake.folders = [{"id": "f1", "name": "Speech"}, {"id": "f2", "name": "Inner", "parent_id": "f1"}]
        self.fake.members = {"f2": ["d3", "d1"]}
        self.fake.files = [{"id": "file1", "document_id": "d3", "mime_type": "application/pdf",
                            "file_name": "new.pdf", "size": len(PDF_BYTES), "created": "2026-07-10T10:17:56.217Z",
                            "filehash": "f281d67d4e2aed8982b40e3a36fea96c0aa1002d"}]
        self.fake.annotations = [
            {"id": "d3", "type": "note", "document_id": "d3", "text": "<p>My <b>note</b></p>", "last_modified": "2026-07-10T10:13:42.370Z"},
            {"id": "a2", "type": "sticky_note", "document_id": "d3", "text": "look here", "last_modified": "2026-07-10T10:13:42.370Z",
             "positions": [{"top_left": {"x": 10, "y": 20}, "bottom_right": {"x": 50, "y": 30}, "page": 3}],
             "color": {"r": 255, "g": 0, "b": 0}},
        ]
        report = self.sync()
        self.assertEqual((report["papers"], report["new"], report["updated"]), (3, 1, 2))
        self.assertEqual(report["matched_by"], {"link": 0, "prma_key": 0, "doi": 1, "title": 1})
        papers = self.papers()
        self.assertEqual(len(papers), 3)
        # A matched paper keeps its key, date added and its own tags.
        self.assertEqual(papers["HAVE0001"]["dateAdded"], "2020-01-01T00:00:00Z")
        self.assertEqual({t["tag"] for t in papers["HAVE0001"]["tags"]}, {"prma", "speech"})
        new = next(k for k in papers if k not in ("HAVE0001", "HAVE0002"))
        collections = self.lib.snapshot()[1]
        inner = next(k for k, c in collections.items() if c["name"] == "Inner")
        self.assertEqual(collections[collections[inner]["parentCollection"]]["name"], "Speech")
        self.assertEqual(papers[new]["collections"], [inner])
        self.assertIn(inner, papers["HAVE0001"]["collections"])
        children = {k: d for k, d in self.items().items() if d.get("parentItem") == new}
        notes = [d for d in children.values() if d["itemType"] == "note"]
        self.assertEqual(len(notes), 1, "the notes field and its note annotation are one note")
        attachment = next(k for k, d in children.items() if d["itemType"] == "attachment")
        annotation = next(d for d in self.items().values() if d["itemType"] == "annotation")
        self.assertEqual(annotation["parentItem"], attachment)
        self.assertEqual(annotation["annotationColor"], "#ff0000")
        self.assertEqual(json.loads(annotation["annotationPosition"]), {"pageIndex": 2, "rects": [[10.0, 20.0, 50.0, 30.0]]})
        self.assertEqual(report["files_new"], 1)
        self.assertEqual(report["annotations_new"], 1)

        # The file is not downloaded yet, but the paper already has its path.
        pdf = next(i for i in self.lib.read().values() if i.zkey == new).pdfs[0]
        self.assertFalse(Path(pdf).exists())
        self.assertEqual([r for r in self.fake.requests if r[1].startswith("/files/")], [])
        self.assertEqual(self.lib.counts()["files"], 0)

    def test_a_second_sync_asks_only_for_changes_and_updates_in_place(self) -> None:
        self.fake.documents = [document("d1", "A paper about speech")]
        self.sync()
        first = self.papers()
        key = next(iter(first))
        self.fake.requests.clear()
        report = self.sync()
        asked = [r for r in self.fake.requests if r[1] == "/documents"]
        self.assertTrue(asked[0][2].get("modified_since"))
        self.assertEqual(report["papers"], 0)
        self.fake.documents = [document("d1", "A paper about speech, retitled", last_modified="2099-01-01T00:00:00.000Z")]
        report = self.sync()
        self.assertEqual((report["updated"], report["matched_by"]["link"]), (1, 1))
        self.assertEqual(list(self.papers()), [key])
        self.assertEqual(self.papers()[key]["title"], "A paper about speech, retitled")

    def test_duplicates_in_mendeley_do_not_overwrite_each_other(self) -> None:
        self.fake.documents = [
            document("d2", "A paper about speech", identifiers={"doi": "10.1000/dup"}, pages="2-3", notes="second"),
            document("d1", "A paper about speech", identifiers={"doi": "10.1000/dup"}, pages="1-9"),
        ]
        first = self.sync()
        self.assertEqual((first["new"], first["duplicates"]), (1, 1))
        self.assertEqual(len(self.papers()), 1)
        # Both changed in Mendeley: d1, the lower id, gives the fields; again and again.
        for doc in self.fake.documents:
            doc["last_modified"] = "2099-01-01T00:00:00.000Z"
        again = self.sync()
        self.assertEqual(again["duplicates"], 1)
        paper = next(iter(self.papers().values()))
        self.assertEqual(paper["pages"], "1-9")
        self.assertEqual(self.sync()["updated"], 0)
        self.assertEqual(len([d for d in self.items().values() if d["itemType"] == "note"]), 1, "the duplicate's notes still come")

    def test_a_preview_writes_nothing_and_says_what_an_import_would_do(self) -> None:
        self.have()
        self.lib.put_records([("COLL0001", {"key": "COLL0001", "name": "Speech", "parentCollection": False})], [])
        before = (self.lib.snapshot(), self.store.get(db.BUCKET_MENDELEY_ACCOUNTS, 7))
        self.fake.documents = [
            document("d1", "Inner Speech and Aphasia", abstract="An abstract", pages="1-9", notes="a note"),
            document("d2", "A new paper"),
        ]
        self.fake.folders = [{"id": "f1", "name": "Speech"}, {"id": "f2", "name": "Fresh", "parent_id": "f1"}]
        self.fake.members = {"f2": ["d2"]}
        self.fake.files = [{"id": "file1", "document_id": "d2", "mime_type": "application/pdf", "file_name": "p.pdf"}]
        report = self.sync(apply=False, full=True)
        self.assertEqual((self.lib.snapshot(), self.store.get(db.BUCKET_MENDELEY_ACCOUNTS, 7)), before)
        self.assertEqual(account.links(self.store, 7), {})
        rows = {r["id"]: r for r in report["rows"]}
        self.assertEqual((rows["d1"]["kind"], rows["d1"]["action"], rows["d1"]["key"]), ("existing", "fill", "HAVE0001"))
        self.assertEqual(set(rows["d1"]["fields"]), {"abstractNote", "pages", "tags", "url"})
        self.assertEqual(rows["d1"]["notes"], 1)
        self.assertEqual((rows["d2"]["kind"], rows["d2"]["action"], rows["d2"]["pdfs"], rows["d2"]["folders"]),
                         ("new", "add", 1, ["f2"]))
        folders = {f["id"]: f for f in report["folders"]}
        self.assertEqual(folders["f1"]["suggested"], "COLL0001", "a collection at the same path is suggested")
        self.assertEqual((folders["f2"]["suggested"], folders["f2"]["parent"], folders["f2"]["papers"]), ("new", "f1", 1))
        self.assertEqual(report["collections"], [{"key": "COLL0001", "path": "Speech"}])

    def test_a_paper_already_here_only_gets_its_empty_fields_filled(self) -> None:
        self.have()
        self.fake.documents = [document("d1", "Inner Speech and Aphasia", source="Brain", abstract="From Mendeley",
                                        pages="1-9", identifiers={"doi": "10.1000/new"},
                                        authors=[{"first_name": "Julia Maria", "last_name": "Stark"}])]
        self.sync()
        paper = self.papers()["HAVE0001"]
        self.assertEqual((paper["title"], paper["publicationTitle"]), ("Inner speech and aphasia", "My journal"))
        self.assertEqual(paper["creators"][0]["firstName"], "J", "authors are kept when the paper has some")
        self.assertEqual((paper["abstractNote"], paper["pages"]), ("From Mendeley", "1-9"))
        self.assertNotIn("DOI", paper, "a DOI is never given to a paper that was here")
        self.assertEqual([t["tag"] for t in paper["tags"]], ["mine", "speech"])

    def test_only_papers_i_have(self) -> None:
        self.have()
        self.fake.documents = [document("d1", "Inner Speech and Aphasia", abstract="From Mendeley"), document("d2", "A new paper")]
        report = self.sync(choices=account.Choices(papers="have"))
        self.assertEqual((report["new"], report["updated"], report["not_added"]), (0, 1, 1))
        self.assertEqual(list(self.papers()), ["HAVE0001"])
        self.assertNotIn("d2", account.links(self.store, 7), "left out unlinked, so a later choice can still add it")

    def test_only_papers_i_do_not_have(self) -> None:
        self.have()
        before = self.papers()["HAVE0001"]
        self.fake.documents = [document("d1", "Inner Speech and Aphasia", abstract="From Mendeley", notes="note"),
                               document("d2", "A new paper")]
        self.fake.folders = [{"id": "f1", "name": "Speech"}]
        self.fake.members = {"f1": ["d1", "d2"]}
        self.fake.files = [{"id": "file1", "document_id": "d1", "mime_type": "application/pdf", "file_name": "p.pdf"}]
        report = self.sync(choices=account.Choices(papers="missing"))
        self.assertEqual((report["new"], report["left_alone"], report["files_new"], report["notes_new"]), (1, 1, 0, 0))
        self.assertEqual(self.papers()["HAVE0001"], before)
        self.assertEqual([d for d in self.items().values() if d.get("parentItem") == "HAVE0001"], [])

    def test_none_brings_nothing(self) -> None:
        self.have()
        before = self.papers()["HAVE0001"]
        self.fake.documents = [document("d1", "Inner Speech and Aphasia", abstract="From Mendeley", notes="note"),
                               document("d2", "A new paper")]
        self.fake.folders = [{"id": "f1", "name": "Speech"}]
        self.fake.members = {"f1": ["d1", "d2"]}
        report = self.sync(choices=account.Choices(papers="none"))
        self.assertEqual((report["new"], report["updated"], report["not_added"], report["left_alone"],
                          report["collections_new"], report["notes_new"]), (0, 0, 1, 1, 0, 0))
        self.assertEqual(self.papers(), {"HAVE0001": before})
        self.assertEqual(self.lib.snapshot()[1], {}, "no collections for papers that do not come")

    def test_future_brings_only_papers_added_after_the_choice(self) -> None:
        self.have()
        before = self.papers()["HAVE0001"]
        since = "2026-08-01T00:00:00Z"
        self.fake.documents = [document("d1", "Inner Speech and Aphasia", abstract="From Mendeley"),
                               document("d2", "An old paper"),
                               document("d3", "A paper added later", created="2026-08-02T09:00:00.000Z")]
        report = self.sync(choices=account.Choices(papers="future", since=since))
        self.assertEqual((report["new"], report["updated"], report["not_added"], report["left_alone"]), (1, 0, 1, 1))
        self.assertEqual(self.papers()["HAVE0001"], before)
        self.assertEqual(sorted(p["title"] for p in self.papers().values()), ["A paper added later", "Inner speech and aphasia"])

    def test_unticked_papers_stay_out(self) -> None:
        self.fake.documents = [document("d1", "One paper"), document("d2", "Another paper")]
        report = self.sync(choices=account.Choices(unticked=frozenset({"d2"})))
        self.assertEqual((report["new"], report["skipped_by_you"]), (1, 1))
        self.assertEqual([p["title"] for p in self.papers().values()], ["One paper"])

    def test_folders_go_where_they_are_told(self) -> None:
        self.lib.put_records([("COLL0001", {"key": "COLL0001", "name": "Mine", "parentCollection": False})], [])
        self.fake.documents = [document("d1", "One paper"), document("d2", "Another paper"), document("d3", "Third")]
        self.fake.folders = [{"id": "f1", "name": "Top"}, {"id": "f2", "name": "Child", "parent_id": "f1"},
                             {"id": "f3", "name": "Out"}]
        self.fake.members = {"f1": ["d1"], "f2": ["d2"], "f3": ["d3"]}
        self.sync(choices=account.Choices(folders={"f1": "COLL0001", "f2": "new", "f3": "skip"}))
        collections = self.lib.snapshot()[1]
        child = next(k for k, c in collections.items() if c["name"] == "Child")
        self.assertEqual(collections[child]["parentCollection"], "COLL0001", "a new one sits in its parent's collection")
        self.assertEqual({c["name"] for c in collections.values()}, {"Mine", "Child"})
        by_title = {p["title"]: p for p in self.papers().values()}
        self.assertEqual((by_title["One paper"]["collections"], by_title["Another paper"]["collections"],
                          by_title["Third"]["collections"]), (["COLL0001"], [child], []))
        # Again: the collection made is kept, not made twice.
        self.sync(choices=account.Choices(folders={"f1": "COLL0001", "f2": "new", "f3": "skip"}), full=True)
        self.assertEqual(len(self.lib.snapshot()[1]), 2)

    def test_a_document_deleted_in_mendeley_stays(self) -> None:
        self.fake.documents = [document("d1", "A paper about speech")]
        self.sync()
        self.fake.documents = []
        self.fake.deleted = ["d1"]
        report = self.sync()
        self.assertEqual(report["deleted_upstream"], 1)
        self.assertEqual(len(self.papers()), 1)

    def test_a_paper_with_a_pdf_gets_no_second_one(self) -> None:
        self.lib.put_records([], [
            ("HAVE0001", {"key": "HAVE0001", "itemType": "journalArticle", "title": "Already here by DOI", "DOI": "10.1000/abc"}),
            ("ATTA0001", {"key": "ATTA0001", "itemType": "attachment", "parentItem": "HAVE0001", "linkMode": "imported_file",
                          "filename": "a.pdf", "contentType": "application/pdf"}),
        ])
        part = self.root / "a.pdf"
        part.write_bytes(PDF_BYTES)
        self.lib.place("ATTA0001", part, "a.pdf", 0)
        self.fake.documents = [document("d1", "Already here by DOI", identifiers={"doi": "10.1000/abc"})]
        self.fake.files = [{"id": "file1", "document_id": "d1", "mime_type": "application/pdf", "file_name": "b.pdf"}]
        report = self.sync()
        self.assertEqual((report["files_new"], report["files_linked"]), (0, 1))

    def test_a_listed_file_downloads_when_first_opened(self) -> None:
        self.fake.documents = [document("d1", "A paper about speech")]
        self.fake.files = [{"id": "file1", "document_id": "d1", "mime_type": "application/pdf", "file_name": "p.pdf",
                            "filehash": "abc123"}]
        self.sync()
        pdf = next(iter(self.lib.read().values())).pdfs[0]
        self.assertIsNone(self.lib.ensure_pdf(pdf), "no fetcher registered yet")

        def fetch(what: str, dest: Path) -> None:
            self.assertEqual(what, "mendeley:7:file1")
            api = Client(APP, Tokens("access-1", "refresh-1", time.time() + 3600), opener=self.fake)
            dest.write_bytes(api.download("file1"))

        native.FETCHERS[importer.FETCH_SCHEME] = fetch
        got = self.lib.ensure_pdf(pdf)
        self.assertEqual(got, Path(pdf), "the path given out before the download stays true")
        self.assertEqual(got.read_bytes(), PDF_BYTES)
        self.assertEqual(self.lib.counts()["files"], 1)
        self.assertEqual(self.lib.verify()["ok"], 1)
        self.assertEqual(next(iter(self.lib.read().values())).pdfs[0], pdf)


class AccountTest(unittest.TestCase):
    def test_tokens_are_sealed_and_survive_a_key_rotation(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = open_store(Path(folder))
            account.connect(store, 3, Tokens("the-access", "the-refresh", 99.0), {"id": "p", "display_name": "Me"}, KEY_HEX)
            raw = store.get(db.BUCKET_MENDELEY_ACCOUNTS, 3)
            self.assertNotIn("the-access", json.dumps(raw))
            self.assertNotIn("the-refresh", json.dumps(raw))
            new_key = "cd" * 32
            sealed.rekey_record(KEY_HEX, new_key)(db.BUCKET_MENDELEY_ACCOUNTS, raw)
            store.put(db.BUCKET_MENDELEY_ACCOUNTS, 3, raw)
            held = account.get(store, 3, new_key)
            self.assertEqual((held.tokens.access, held.tokens.refresh, held.name), ("the-access", "the-refresh", "Me"))
            self.assertIsNone(account.get(store, 3, KEY_HEX).tokens)

    def test_reconnecting_another_account_starts_over(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = open_store(Path(folder))
            tokens = Tokens("a", "r", 1.0)
            account.connect(store, 3, tokens, {"id": "p1"}, KEY_HEX)
            account.set_cursors(store, 3, documents_since="2026-01-01T00:00:00.000Z")
            account.connect(store, 3, tokens, {"id": "p1"}, KEY_HEX)
            self.assertTrue(account.get(store, 3, KEY_HEX).documents_since)
            account.connect(store, 3, tokens, {"id": "p2"}, KEY_HEX)
            self.assertFalse(account.get(store, 3, KEY_HEX).documents_since)

    def test_an_account_synced_before_previews_counts_as_approved(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = open_store(Path(folder))
            account.connect(store, 3, Tokens("a", "r", 1.0), {"id": "p1"}, KEY_HEX)
            held = account.get(store, 3, KEY_HEX)
            self.assertEqual((held.approved, held.auto, held.choices.papers), (False, False, "all"))
            account.set_cursors(store, 3, documents_since="2026-01-01T00:00:00.000Z")
            held = account.get(store, 3, KEY_HEX)
            self.assertEqual((held.approved, held.auto), (True, True))
            account.set_choices(store, 3, account.Choices(papers="have", unticked=frozenset({"x"})), auto=False)
            held = account.get(store, 3, KEY_HEX)
            self.assertEqual((held.approved, held.auto, held.choices.papers, held.choices.unticked),
                             (True, False, "have", frozenset({"x"})))


try:
    from app.tests.route_support import RoutesTestCase
except unittest.SkipTest:  # no httpx2: the route tests skip, the rest still run
    RoutesTestCase = None  # type: ignore[assignment,misc]

if RoutesTestCase is not None:
    from dataclasses import replace

    from app.core.config import MendeleySection
    from app.models import user_library

    class RoutesTest(RoutesTestCase):
        def setUp(self) -> None:
            super().setUp()
            self.set_config(mendeley=MendeleySection(APP.client_id, APP.client_secret, APP.redirect_uri))
            self.fake = FakeMendeley()
            self.app.state.mendeley.opener = self.fake
            # The tests run a sync or preview themselves; these say what was started.
            self.started: list[tuple[str, bool]] = []
            self.app.state.mendeley.start = lambda user_id, full=False: self.started.append(("sync", full)) or True
            self.app.state.mendeley.start_preview = lambda user_id: self.started.append(("preview", True)) or True
            user_library.set_native(self.store, self.user.id, True)

        def post(self, path: str, cookie: str) -> tuple[int, Any]:
            return self.call("POST", path, cookie=cookie, body={"csrf_token": self.csrf(cookie)})

        def test_not_configured(self) -> None:
            self.set_config(mendeley=MendeleySection("", "", ""))
            status, body = self.call("GET", "/api/account/mendeley", cookie=self.user_cookie)
            self.assertEqual((status, body["configured"], body["connected"]), (200, False, False))
            self.assertEqual(self.post("/api/account/mendeley/connect", self.user_cookie)[0], 409)

        def test_session_only(self) -> None:
            self.assertEqual(self.call("GET", "/api/account/mendeley", key=self.user_key)[0], 403)
            self.assertEqual(self.call("POST", "/api/account/mendeley/connect", cookie=self.user_cookie, body={})[0], 403)

        def connect(self) -> str:
            status, body = self.post("/api/account/mendeley/connect", self.user_cookie)
            self.assertEqual(status, 200)
            state = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(body["url"]).query))["state"]
            response = self.client.get(f"/mendeley/callback?code=good-code&state={state}",
                                       headers={"cookie": self.user_cookie}, follow_redirects=False)
            self.assertEqual(response.status_code, 303)
            return response.headers["location"]

        def test_connect_sync_and_disconnect(self) -> None:
            self.assertEqual(self.connect(), "/account/mendeley?mendeley=connected")
            self.assertEqual(self.started, [("preview", True)], "connecting imports nothing: it makes a preview")
            self.fake.documents = [document("d1", "A paper about speech")]
            last = self.app.state.mendeley.run(self.user.id)
            self.assertTrue(last["ok"], last)
            status, body = self.call("GET", "/api/account/mendeley", cookie=self.user_cookie)
            self.assertEqual((body["connected"], body["name"], body["last_ok"], body["last_report"]["new"]),
                             (True, "Claire M", True, 1))
            text = json.dumps(body)
            for secret in (self.fake.access, self.fake.refresh, APP.client_secret):
                self.assertNotIn(secret, text)
            status, body = self.post("/api/account/mendeley/disconnect", self.user_cookie)
            self.assertEqual((status, body["connected"]), (200, False))

        def test_preview_then_import(self) -> None:
            self.connect()
            self.assertEqual(self.call("GET", "/api/account/mendeley/preview", cookie=self.user_cookie)[0], 404)
            self.assertEqual(self.post("/api/account/mendeley/sync", self.user_cookie)[0], 409, "no sync before an import")
            self.fake.documents = [document("d1", "A paper about speech"), document("d2", "Another")]
            self.fake.folders = [{"id": "f1", "name": "Speech"}]
            result = self.app.state.mendeley.preview(self.user.id)
            self.assertTrue(result["ok"], result)
            status, body = self.call("GET", "/api/account/mendeley", cookie=self.user_cookie)
            self.assertEqual((body["approved"], body["preview_ok"], body["preview_counts"]), (False, True, {"new": 2}))
            status, preview = self.call("GET", "/api/account/mendeley/preview", cookie=self.user_cookie)
            self.assertEqual(status, 200)
            self.assertEqual(({r["id"] for r in preview["rows"]}, preview["auto"]), ({"d1", "d2"}, True))
            self.assertEqual(preview["folders"][0]["suggested"], "new")
            text = json.dumps(preview)
            for secret in (self.fake.access, self.fake.refresh, APP.client_secret):
                self.assertNotIn(secret, text)
            self.assertEqual(self.store.get(db.BUCKET_MENDELEY_LINKS, f"{self.user.id}/d1"), None, "a preview links nothing")

            bad = self.call("POST", "/api/account/mendeley/import", cookie=self.user_cookie,
                            body={"csrf_token": self.csrf(self.user_cookie), "papers": "some"})
            self.assertEqual(bad[0], 400)
            status, body = self.call("POST", "/api/account/mendeley/import", cookie=self.user_cookie, body={
                "csrf_token": self.csrf(self.user_cookie), "papers": "missing", "auto": False,
                "folders": {"f1": "skip"}, "unticked": ["d2"]})
            self.assertEqual((status, body["approved"], body["auto"], body["papers"]), (200, True, False, "missing"))
            self.assertEqual(self.started[-1], ("sync", True), "the import asks Mendeley for everything")
            held = account.get(self.store, self.user.id, self.cfg.secret_key)
            self.assertEqual((held.choices.folders, held.choices.unticked, held.choices.since),
                             ({"f1": "skip"}, frozenset({"d2"}), ""))
            last = self.app.state.mendeley.run(self.user.id, full=True)
            self.assertEqual((last["report"]["new"], last["report"]["skipped_by_you"]), (1, 1))
            self.assertIsNone(account.preview(self.store, self.user.id), "an import done, its preview goes")
            status, body = self.call("POST", "/api/account/mendeley/auto", cookie=self.user_cookie,
                                     body={"csrf_token": self.csrf(self.user_cookie), "auto": True})
            self.assertEqual((status, body["auto"]), (200, True))

        def test_future_counts_from_the_first_import_that_chose_it(self) -> None:
            self.connect()
            choose = {"csrf_token": self.csrf(self.user_cookie), "papers": "future"}
            status, body = self.call("POST", "/api/account/mendeley/import", cookie=self.user_cookie, body=choose)
            self.assertEqual((status, body["papers"]), (200, "future"))
            since = body["future_since"]
            self.assertRegex(since, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            time.sleep(1.1)
            body = self.call("POST", "/api/account/mendeley/import", cookie=self.user_cookie, body=choose)[1]
            self.assertEqual(body["future_since"], since, "choosing it again keeps the time")
            self.call("POST", "/api/account/mendeley/import", cookie=self.user_cookie,
                      body={"csrf_token": self.csrf(self.user_cookie), "papers": "none"})
            body = self.call("POST", "/api/account/mendeley/import", cookie=self.user_cookie, body=choose)[1]
            self.assertGreater(body["future_since"], since, "after another choice it counts from now")

        def test_the_hourly_job_waits_for_an_import(self) -> None:
            self.connect()
            ran: list[int] = []
            service = self.app.state.mendeley
            service.run = lambda user_id, full=False: ran.append(user_id) or {"ok": True, "report": {}}
            service.job()
            self.assertEqual(ran, [])
            account.set_choices(self.store, self.user.id, account.Choices(), auto=False, approved=True)
            service.job()
            self.assertEqual(ran, [], "approved, but not hourly")
            account.set_auto(self.store, self.user.id, True)
            service.job()
            self.assertEqual(ran, [self.user.id])

        def test_callback_without_the_cookie_asks_again_from_here(self) -> None:
            # Coming back from Mendeley, the SameSite=Strict cookie is left off.
            response = self.client.get("/mendeley/callback?code=c&state=s", follow_redirects=False)
            self.assertEqual(response.status_code, 200)
            self.assertIn('http-equiv="refresh" content="0;url=/mendeley/callback?code=c&amp;state=s&amp;hop=1"', response.text)
            self.assertEqual(response.headers["cache-control"], "no-store")
            again = self.client.get("/mendeley/callback?code=c&state=s&hop=1", follow_redirects=False)
            self.assertIn("sign+in+to+this+server+first", again.headers["location"])

        def test_the_same_callback_twice_ends_connected_both_times(self) -> None:
            status, body = self.post("/api/account/mendeley/connect", self.user_cookie)
            state = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(body["url"]).query))["state"]
            url = f"/mendeley/callback?code=good-code&state={state}&hop=1"
            first = self.client.get(url, headers={"cookie": self.user_cookie}, follow_redirects=False)
            again = self.client.get(url, headers={"cookie": self.user_cookie}, follow_redirects=False)
            self.assertEqual(first.headers["location"], "/account/mendeley?mendeley=connected")
            self.assertEqual(again.headers["location"], "/account/mendeley?mendeley=connected")
            other = self.client.get(url, headers={"cookie": self.admin_cookie}, follow_redirects=False)
            self.assertIn("mendeley=error", other.headers["location"])

        def test_callback_refuses_a_state_it_did_not_give(self) -> None:
            response = self.client.get("/mendeley/callback?code=good-code&state=forged",
                                       headers={"cookie": self.user_cookie}, follow_redirects=False)
            self.assertIn("mendeley=error", response.headers["location"])
            self.assertIsNone(account.get(self.store, self.user.id, self.cfg.secret_key))

        def test_callback_refuses_another_account(self) -> None:
            status, body = self.post("/api/account/mendeley/connect", self.user_cookie)
            state = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(body["url"]).query))["state"]
            response = self.client.get(f"/mendeley/callback?code=good-code&state={state}",
                                       headers={"cookie": self.admin_cookie}, follow_redirects=False)
            self.assertIn("mendeley=error", response.headers["location"])

        def test_a_library_not_kept_here_is_refused_with_a_reason(self) -> None:
            user_library.set_native(self.store, self.user.id, False)
            user_library.clear_source(self.store, self.user.id)
            self.connect()
            last = self.app.state.mendeley.run(self.user.id)
            self.assertFalse(last["ok"])
            self.assertTrue(last["error"])


if __name__ == "__main__":
    unittest.main()
