"""Mendeley 3, two-way sync (app/mendeley/push.py and the two-way half of
app/mendeley/importer.py) against a fake Mendeley that also takes writes:
pushing edits, new papers, notes, PDFs and collections; conflicts by each
setting; the push scope; trash both ways; the preview writing nothing."""
from __future__ import annotations

import calendar
import dataclasses
import email.utils
import hashlib
import json
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path
from typing import Any

from app.core import db
from app.library import native
from app.mendeley import account, importer, push
from app.mendeley.client import Answer, Client, Tokens, http_date
from app.tests.test_mendeley import APP, FakeMendeley, KEY_HEX, document, open_store

SINCE = "2026-08-01T00:00:00Z"


def _seconds(stamp: str) -> int:
    return calendar.timegm(time.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S"))


class WritableMendeley(FakeMendeley):
    """FakeMendeley that also creates, edits and trashes, like the real API:
    a write with If-Unmodified-Since before the record's last change is
    refused with 412. Its clock moves a minute a write."""

    def __init__(self) -> None:
        super().__init__()
        self.trash: list[dict[str, Any]] = []
        self.writes: list[tuple[str, str, Any, dict[str, str]]] = []
        self.clock = _seconds("2099-01-01T00:00:00")  # after any real sync cursor
        self.made = 0

    def tick(self) -> str:
        self.clock += 60
        return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(self.clock))

    def edit_there(self, doc_id: str, **fields: Any) -> None:
        """An edit made in Mendeley by its user."""
        doc = self.doc(doc_id)
        doc.update(fields, last_modified=self.tick())

    def doc(self, doc_id: str) -> dict[str, Any]:
        return next(d for d in self.documents if d["id"] == doc_id)

    def new_id(self, kind: str) -> str:
        self.made += 1
        return f"{kind}{self.made}"

    def __call__(self, method: str, url: str, params: dict[str, Any] | None, headers: dict[str, str],
                 data: Any, follow: bool, timeout: float) -> Answer:
        parsed = urllib.parse.urlparse(url)
        path = parsed.path
        if method == "GET" and path.startswith("/documents/"):
            self.requests.append((method, path, {}))
            return self.json(self.doc(path.split("/")[2]))
        if method == "GET" and path == "/trash":
            self.requests.append((method, path, {}))
            return self.page(self.trash, dict(urllib.parse.parse_qsl(parsed.query)), path)
        if method == "GET" or path == "/oauth/token":
            return super().__call__(method, url, params, headers, data, follow, timeout)
        if headers.get("Authorization") != f"Bearer {self.access}":
            return Answer(401, {}, b"{}")
        body = json.loads(data) if isinstance(data, bytes) and headers.get("Content-Type", "").startswith("application/vnd") else data
        self.writes.append((method, path, body, dict(headers)))
        parts = path.strip("/").split("/")

        def stale(record: dict[str, Any]) -> bool:
            since = headers.get("If-Unmodified-Since")
            if not since:
                return False
            limit = calendar.timegm(email.utils.parsedate(since))
            return _seconds(record.get("last_modified") or "1970-01-01T00:00:00") >= limit

        if method == "POST" and path == "/documents":
            doc = dict(body, id=self.new_id("m"), created=self.tick())
            doc["last_modified"] = doc["created"]
            self.documents.append(doc)
            return Answer(201, {}, json.dumps(doc).encode())
        if method == "PATCH" and parts[0] == "documents":
            doc = self.doc(parts[1])
            if stale(doc):
                return Answer(412, {}, b'{"message":"Precondition failed"}')
            doc.update(body, last_modified=self.tick())
            return self.json(doc)
        if method == "POST" and parts[0] == "documents" and parts[-1] == "trash":
            doc = self.doc(parts[1])
            self.documents.remove(doc)
            self.trash.append(doc)
            return Answer(204, {}, b"")
        if method == "POST" and parts[0] == "trash" and parts[-1] == "restore":
            doc = next(d for d in self.trash if d["id"] == parts[1])
            self.trash.remove(doc)
            doc["last_modified"] = self.tick()
            self.documents.append(doc)
            return Answer(204, {}, b"")
        if method == "POST" and path == "/folders":
            folder = dict(body, id=self.new_id("f"), modified=self.tick())
            self.folders.append(folder)
            return Answer(201, {}, json.dumps(folder).encode())
        if method == "PATCH" and parts[0] == "folders":
            folder = next(f for f in self.folders if f["id"] == parts[1])
            folder.update(body)
            return self.json(folder)
        if method == "POST" and parts[0] == "folders" and parts[-1] == "documents":
            self.members.setdefault(parts[1], []).append(body["id"])
            return Answer(201, {}, b"")
        if method == "POST" and path == "/files":
            doc_id = headers["Link"].split("/documents/")[1].split(">")[0]
            entry = {"id": self.new_id("file"), "document_id": doc_id, "mime_type": headers["Content-Type"],
                     "file_name": headers["Content-Disposition"].split('filename="')[1].rstrip('"'),
                     "filehash": hashlib.sha1(data).hexdigest(), "size": len(data), "created": self.tick()}
            self.files.append(entry)
            return Answer(201, {}, json.dumps(entry).encode())
        if method == "POST" and path == "/annotations":
            entry = dict(body, id=self.new_id("ann"), last_modified=self.tick())
            self.annotations.append(entry)
            return Answer(201, {}, json.dumps(entry).encode())
        if method == "PATCH" and parts[0] == "annotations":
            entry = next(a for a in self.annotations if a["id"] == parts[1])
            entry.update(body, last_modified=self.tick())
            return self.json(entry)
        return Answer(404, {}, b"{}")

    def sent(self, method: str = "", prefix: str = "") -> list[tuple[str, str, Any, dict[str, str]]]:
        return [w for w in self.writes if (not method or w[0] == method) and w[1].startswith(prefix)]


class Trash:
    def __init__(self) -> None:
        self.keys: set[str] = set()

    def bridge(self) -> push.TrashBridge:
        return push.TrashBridge(lambda: set(self.keys), self.keys.update, self.keys.difference_update)


class TwoWayTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = open_store(self.root)
        native.create(self.store, "u7")
        self.lib = native.NativeLibrary(self.store, "u7", self.root / "cache")
        self.fake = WritableMendeley()
        self.trash = Trash()
        account.connect(self.store, 7, Tokens("access-1", "refresh-1", time.time() + 3600), {"id": "profile-1"}, KEY_HEX)
        self.addCleanup(native.FETCHERS.pop, (self.store.scope, importer.FETCH_SCHEME), None)

    def sync(self, **options: Any) -> dict[str, Any]:
        api = Client(APP, Tokens("access-1", "refresh-1", time.time() + 3600), opener=self.fake, sleep=lambda _: None)
        options.setdefault("trash", self.trash.bridge())
        return importer.sync(self.lib, self.store, 7, api, **options)

    def two_way(self, **settings: Any) -> None:
        values = {"push": True, "approved": True, "since": SINCE, **settings}
        account.set_two_way(self.store, 7, **values)

    def start(self, **settings: Any) -> str:
        """One paper imported from Mendeley, then two-way sync on: the paper's key."""
        self.fake.documents = [document("d1", "Inner speech", pages="1-9", identifiers={"doi": "10.1000/inner"},
                                        last_modified="2026-08-10T10:00:00.000Z")]
        self.sync()
        self.two_way(**settings)
        self.sync()
        return self.paper_key("Inner speech")

    def items(self) -> dict[str, dict[str, Any]]:
        return self.lib.snapshot()[0]

    def paper_key(self, title: str) -> str:
        return next(k for k, d in self.items().items() if d.get("title") == title)

    def edit_here(self, key: str, **fields: Any) -> None:
        data = dict(self.items()[key], **fields)
        self.lib.put_records([], [(key, data)])

    # -- mapping -------------------------------------------------------------

    def test_a_paper_goes_there_and_back_unchanged(self) -> None:
        doc = document("d1", "Inner speech", identifiers={"doi": "10.1111/ejn.16470", "issn": "1460", "pmid": "42"},
                       editors=[{"first_name": "E", "last_name": "Ditor"}], tags=["mine"], starred=True,
                       abstract="A", pages="1-9", city="Paris")
        data = importer.to_zotero(doc)
        back = importer.from_zotero(data)
        for name in ("title", "type", "year", "month", "day", "authors", "editors", "source", "abstract", "pages",
                     "city", "identifiers", "tags", "keywords", "starred"):
            self.assertEqual(back.get(name), doc.get(name), name)
        self.assertEqual(importer.shared(importer.to_zotero(back)), importer.shared(data))

    def test_if_unmodified_since_is_the_second_after_the_last_read(self) -> None:
        self.assertEqual(http_date("2026-07-10T10:13:42.370Z"), "Fri, 10 Jul 2026 10:13:43 GMT")
        self.assertEqual(http_date("nonsense"), "")

    # -- the push and its gate ----------------------------------------------

    def test_nothing_goes_up_until_the_first_push_is_approved(self) -> None:
        self.fake.documents = [document("d1", "Inner speech")]
        self.sync()
        key = self.paper_key("Inner speech")
        self.edit_here(key, pages="5-6")
        account.set_two_way(self.store, 7, push=True)  # asked for, not yet approved
        self.sync()
        self.assertEqual(self.fake.writes, [])

    def test_an_edit_here_goes_up_with_only_its_fields_and_comes_back_as_nothing(self) -> None:
        key = self.start()
        self.assertEqual(self.fake.writes, [], "turning it on sends nothing by itself")
        self.edit_here(key, pages="5-6", abstractNote="New abstract")
        report = self.sync()
        self.assertEqual(report["pushed_updated"], 1)
        (method, path, body, headers), = self.fake.sent("PATCH")
        self.assertEqual((method, path), ("PATCH", "/documents/d1"))
        self.assertEqual(body, {"abstract": "New abstract", "pages": "5-6"})
        self.assertEqual(headers["If-Unmodified-Since"], "Mon, 10 Aug 2026 10:00:01 GMT")
        self.assertEqual(self.fake.doc("d1")["pages"], "5-6")
        again = self.sync()
        self.assertEqual((again["pushed_updated"], again["updated"]), (0, 0), "no echo either way")
        self.assertEqual(len(self.fake.sent("PATCH")), 1)

    def test_an_edit_there_comes_here_and_is_not_sent_back(self) -> None:
        key = self.start()
        self.fake.edit_there("d1", pages="7-8")
        report = self.sync()
        self.assertEqual(report["updated"], 1)
        self.assertEqual(self.items()[key]["pages"], "7-8")
        self.assertEqual(self.fake.sent("PATCH"), [])

    # -- conflicts -----------------------------------------------------------

    def both_edit(self, key: str) -> None:
        self.edit_here(key, pages="here", abstractNote="Only here")
        self.fake.edit_there("d1", pages="there", volume="12")

    def test_hold_keeps_both_sides_until_a_choice(self) -> None:
        key = self.start()
        self.both_edit(key)
        report = self.sync()
        self.assertEqual((report["conflicts"], report["push_held"]), (1, 1))
        self.assertEqual(self.items()[key]["pages"], "here")
        self.assertEqual(self.fake.doc("d1")["pages"], "there")
        self.assertEqual(self.fake.sent("PATCH"), [])
        held = account.conflicts(self.store, 7)["d1"]
        self.assertEqual(held["fields"], {"pages": {"here": "here", "there": "there"}})
        self.assertEqual(self.sync()["conflicts"], 0, "counted once")

    def resolve(self, choice: dict[str, str]) -> dict[str, Any]:
        api = Client(APP, Tokens("access-1", "refresh-1", time.time() + 3600), opener=self.fake, sleep=lambda _: None)
        return push.resolve(self.lib, self.store, 7, api, "d1", choice)

    def test_a_held_paper_settled_for_here(self) -> None:
        key = self.start()
        self.both_edit(key)
        self.sync()
        self.assertTrue(self.resolve({"pages": "here"})["ok"])
        self.assertEqual(self.fake.doc("d1")["pages"], "here")
        self.assertEqual(self.fake.doc("d1")["abstract"], "Only here", "the rest changed here goes too")
        self.assertEqual(account.conflicts(self.store, 7), {})
        self.assertEqual(self.items()[key]["volume"], "12", "what changed only there while held comes too")
        quiet = self.sync()
        self.assertEqual((quiet["pushed_updated"], quiet["updated"], quiet["conflicts"]), (0, 0, 0))

    def test_a_held_paper_settled_for_mendeley(self) -> None:
        key = self.start()
        self.both_edit(key)
        self.sync()
        self.assertTrue(self.resolve({"pages": "there"})["ok"])
        self.assertEqual(self.items()[key]["pages"], "there")
        self.assertEqual(self.fake.doc("d1")["abstract"], "Only here")
        self.assertEqual(self.sync()["pushed_updated"], 0)

    def test_a_held_paper_changed_there_again_asks_once_more(self) -> None:
        key = self.start()
        self.both_edit(key)
        self.sync()
        self.fake.edit_there("d1", pages="there again")
        result = self.resolve({"pages": "here"})
        self.assertFalse(result["ok"])
        self.assertEqual(account.conflicts(self.store, 7)["d1"]["fields"]["pages"]["there"], "there again")
        self.assertEqual(self.fake.sent("PATCH", "/documents/d1")[1:], [], "nothing sent over it")
        self.assertTrue(self.resolve({"pages": "here"})["ok"])
        self.assertEqual(self.fake.doc("d1")["pages"], "here")

    def test_prma_wins_sends_ours_and_takes_their_other_fields(self) -> None:
        key = self.start(conflicts="prma")
        self.both_edit(key)
        self.sync()
        self.assertEqual(self.fake.doc("d1")["pages"], "here")
        self.assertEqual(self.fake.doc("d1")["abstract"], "Only here")
        self.assertEqual(self.items()[key]["volume"], "12")
        self.assertEqual(account.conflicts(self.store, 7), {})

    def test_mendeley_wins_takes_theirs_and_still_sends_our_other_fields(self) -> None:
        key = self.start(conflicts="mendeley")
        self.both_edit(key)
        self.sync()
        self.assertEqual(self.items()[key]["pages"], "there")
        self.assertEqual(self.fake.doc("d1")["pages"], "there")
        self.assertEqual(self.fake.doc("d1")["abstract"], "Only here")
        _, _, body, _ = self.fake.sent("PATCH")[0]
        self.assertNotIn("pages", body)

    def test_merge_holds_only_the_field_changed_on_both_sides(self) -> None:
        key = self.start(conflicts="merge")
        self.both_edit(key)
        self.sync()
        self.assertEqual(self.items()[key]["volume"], "12", "their other field came")
        self.assertEqual(self.items()[key]["pages"], "here")
        self.assertEqual(list(account.conflicts(self.store, 7)["d1"]["fields"]), ["pages"])

    def test_an_edit_there_during_the_push_is_caught_by_412(self) -> None:
        key = self.start(conflicts="hold")
        self.edit_here(key, pages="here")
        # Mendeley changes after this sync's pull read it: the link's time is old.
        original = self.fake.__call__

        def edit_on_patch(method: str, url: str, *rest: Any) -> Answer:
            if method == "PATCH" and not self.fake.sent("PATCH"):
                self.fake.edit_there("d1", pages="there")
            return original(method, url, *rest)

        self.fake.__call__ = edit_on_patch  # type: ignore[method-assign]
        api = Client(APP, Tokens("access-1", "refresh-1", time.time() + 3600), opener=edit_on_patch, sleep=lambda _: None)
        importer.sync(self.lib, self.store, 7, api, trash=self.trash.bridge())
        self.assertEqual(self.fake.doc("d1")["pages"], "there", "Mendeley's edit is not overwritten")
        self.assertIn("d1", account.conflicts(self.store, 7))

    # -- what goes up --------------------------------------------------------

    def add_here(self, key: str, title: str, added: str) -> None:
        self.lib.put_records([], [(key, {"key": key, "itemType": "journalArticle", "title": title, "date": "2025",
                                         "creators": [], "tags": [], "collections": [], "dateAdded": added})])

    def test_linked_new_sends_only_papers_added_after_push_was_turned_on(self) -> None:
        self.start()
        self.add_here("OLD00001", "Old paper here", "2020-01-01T00:00:00Z")
        self.add_here("NEW00001", "New paper here", "2026-09-02T00:00:00Z")
        report = self.sync()
        self.assertEqual(report["pushed_new"], 1)
        (_, path, body, _), = self.fake.sent("POST", "/documents")
        self.assertEqual(body["title"], "New paper here")
        self.assertEqual(self.sync()["pushed_new"], 0, "linked now: not made twice")

    def test_linked_sends_no_new_papers_and_all_sends_every_one_except_unticked(self) -> None:
        self.start(scope="linked")
        self.add_here("NEW00001", "New paper here", "2026-09-02T00:00:00Z")
        self.assertEqual(self.sync()["pushed_new"], 0)
        self.add_here("OLD00001", "Old paper here", "2020-01-01T00:00:00Z")
        account.set_two_way(self.store, 7, scope="all", unticked=["OLD00001"])
        report = self.sync(full=True)
        self.assertEqual((report["pushed_new"], report["push_skipped_by_you"]), (1, 1))

    def test_notes_pdfs_and_collections_go_up(self) -> None:
        key = self.start()
        pdf = self.root / "paper.pdf"
        pdf.write_bytes(b"%PDF-1.4 ours")
        self.lib.put_records([("COLL0001", {"key": "COLL0001", "name": "Speech", "parentCollection": False})], [
            ("NOTE0001", {"key": "NOTE0001", "itemType": "note", "note": "<p>A note here</p>", "parentItem": key,
                          "tags": [], "dateAdded": SINCE}),
            ("ATTA0001", {"key": "ATTA0001", "itemType": "attachment", "linkMode": "imported_file", "parentItem": key,
                          "title": "paper.pdf", "filename": "paper.pdf", "contentType": "application/pdf", "tags": []}),
        ])
        self.lib.place("ATTA0001", pdf, "paper.pdf", 0, move=False)
        self.edit_here(key, collections=["COLL0001"])
        report = self.sync()
        self.assertEqual((report["pushed_notes"], report["pushed_files"], report["pushed_folders"], report["pushed_filed"]),
                         (1, 1, 1, 1))
        self.assertEqual(self.fake.annotations[-1]["text"], "<p>A note here</p>")
        self.assertEqual(self.fake.files[-1]["document_id"], "d1")
        self.assertEqual(self.fake.folders[-1]["name"], "Speech")
        self.assertIn("d1", self.fake.members[self.fake.folders[-1]["id"]])
        quiet = self.sync()
        self.assertEqual((quiet["pushed_notes"], quiet["pushed_files"], quiet["pushed_folders"], quiet["pushed_filed"],
                          quiet["notes_new"]), (0, 0, 0, 0, 0), "nothing twice, nothing echoed")
        self.edit_here("NOTE0001", note="<p>Changed here</p>")
        self.assertEqual(self.sync()["pushed_notes"], 1)
        self.assertEqual(self.fake.annotations[-1]["text"], "<p>Changed here</p>")

    # -- trash ---------------------------------------------------------------

    def test_trash_goes_both_ways_and_back(self) -> None:
        key = self.start()
        self.trash.keys.add(key)
        self.assertEqual(self.sync()["trashed_there"], 1)
        self.assertEqual([d["id"] for d in self.fake.trash], ["d1"])
        self.trash.keys.discard(key)
        self.assertEqual(self.sync()["restored_there"], 1)
        self.assertEqual(self.fake.trash, [])
        # And from Mendeley.
        doc = self.fake.doc("d1")
        self.fake.documents.remove(doc)
        self.fake.trash.append(doc)
        self.assertEqual(self.sync()["trashed_here"], 1)
        self.assertIn(key, self.trash.keys)
        # Put back here: back out of Mendeley's trash as well.
        self.trash.keys.discard(key)
        self.assertEqual(self.sync()["restored_there"], 1)
        self.assertEqual([d["id"] for d in self.fake.documents], ["d1"])
        self.assertEqual(self.sync()["trashed_here"], 0, "not trashed again")

    def test_never_leaves_trash_alone_and_to_mendeley_goes_one_way(self) -> None:
        key = self.start(deletions="never")
        self.trash.keys.add(key)
        self.assertEqual(self.sync()["trashed_there"], 0)
        account.set_two_way(self.store, 7, deletions="to_mendeley")
        self.sync()
        self.assertEqual(len(self.fake.trash), 1)
        self.trash.keys.discard(key)
        self.fake.documents.append(self.fake.trash.pop())
        self.fake.trash.append(self.fake.documents[-1])
        self.fake.documents.pop()
        self.sync()
        self.assertNotIn(key, self.trash.keys, "Mendeley's trash does not come here")

    # -- the preview ---------------------------------------------------------

    def test_the_push_preview_sends_and_writes_nothing(self) -> None:
        self.fake.documents = [document("d1", "Inner speech", last_modified="2026-08-10T10:00:00.000Z")]
        self.sync()
        key = self.paper_key("Inner speech")
        self.add_here("NEW00001", "New paper here", "2026-09-02T00:00:00Z")
        self.edit_here(key, pages="5-6")
        before = (self.lib.snapshot(), account.links(self.store, 7), self.store.get(db.BUCKET_MENDELEY_ACCOUNTS, 7))
        settings = dataclasses.replace(account.TwoWay(), push=True, approved=True, since=SINCE)
        report = self.sync(apply=False, full=True, two_way=settings)
        self.assertEqual(self.fake.writes, [])
        self.assertEqual((self.lib.snapshot(), account.links(self.store, 7),
                          self.store.get(db.BUCKET_MENDELEY_ACCOUNTS, 7)), before)
        actions = {r["title"]: r["action"] for r in report["push_rows"]}
        self.assertEqual(actions, {"New paper here": "create"},
                         "an edit made before two-way sync is where the two agree, not a change")


if __name__ == "__main__":
    unittest.main()
