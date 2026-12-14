"""A library kept on this server (app/library/native.py): records in the
database, files on disk at the paths a ZoteroWebDAV library's copies had,
written by the ingest routes, filled from a ZoteroWebDAV server by
import_remote, and chosen per user on the Account screen."""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
import urllib.parse
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest import mock

from app.core import db
from app.library import ingest, native
from app.library import remote as rl
from app.library.service import LibraryService
from app.models import users
from app.tests.test_ingest import IngestCase, paper, pdf
from app.tests.test_remote_library import KEY, PDF, FakeServer, item

PDF_MD5 = hashlib.md5(PDF).hexdigest()  # noqa: S324 -- Zotero's checksum


def open_store(root: Path) -> db.Store:
    store = db.Store(root / "app.db", "ab" * 32, encrypt_at_rest=True)
    store.initialise()
    return store


class StoreTest(unittest.TestCase):
    def test_prefixed_reads_one_library_only(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = open_store(Path(folder))
            store.put(db.BUCKET_LIBRARY_ITEMS, "u1/AAAA0001", {"n": 1})
            store.put(db.BUCKET_LIBRARY_ITEMS, "u10/AAAA0001", {"n": 2})
            store.put(db.BUCKET_LIBRARY_ITEMS, "server/AAAA0001", {"n": 3})
            self.assertEqual([k for k, _ in store.all_prefixed(db.BUCKET_LIBRARY_ITEMS, "u1/")], ["u1/AAAA0001"])
            self.assertEqual([r["n"] for _, r in store.all_prefixed(db.BUCKET_LIBRARY_ITEMS, "server/")], [3])


class NativeTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = open_store(self.root)
        native.create(self.store, "server")
        self.lib = native.NativeLibrary(self.store, "server", self.root / "cache")

    def fill(self) -> None:
        self.lib.put_records(
            [("COLL0001", {"key": "COLL0001", "name": "EEG"})],
            [("ITEM0001", {"key": "ITEM0001", "itemType": "journalArticle", "title": "Decoding", "DOI": "10.1000/x.1",
                           "collections": ["COLL0001"], "tags": [{"tag": "eeg"}]}),
             ("ATTA0001", {"key": "ATTA0001", "itemType": "attachment", "parentItem": "ITEM0001", "linkMode": "linked_file",
                           "contentType": "application/pdf", "filename": "paper.pdf"})],
        )

    def test_records_read_back_as_items_and_unchanged_ones_are_left(self) -> None:
        before = self.lib.stamp()
        self.fill()
        after = self.lib.stamp()
        self.assertNotEqual(before, after)
        items = self.lib.read()
        self.assertEqual(sorted(items), ["10.1000/x.1"])
        self.assertEqual((items["10.1000/x.1"].collections, items["10.1000/x.1"].tags), (["EEG"], ["eeg"]))
        self.assertEqual(items["10.1000/x.1"].pdfs, [])  # no file yet
        again = self.lib.put_records([], [("ITEM0001", self.lib._items["ITEM0001"]["data"])])
        self.assertEqual([r["changed"] for r in again], [False])
        self.assertEqual(self.lib.stamp(), after)

    def test_another_process_sees_the_writes(self) -> None:
        other = native.NativeLibrary(self.store, "server", self.root / "cache")
        self.assertEqual(other.read(), {})
        self.fill()
        other.stamp()
        self.assertEqual(sorted(other.read()), ["10.1000/x.1"])
        # A library of another id shares nothing.
        native.create(self.store, "u2")
        self.assertEqual(native.NativeLibrary(self.store, "u2", self.root / "u2").read(), {})

    def test_file_arrives_in_pieces_at_the_remote_layout(self) -> None:
        self.fill()
        body = b"x" * 10 + PDF
        self.assertEqual(self.lib.put_piece("ATTA0001", "paper.pdf", len(body), 0, 5000, body[:10]), {"received": 10, "done": False})
        with self.assertRaises(native.NativeError) as caught:
            self.lib.put_piece("ATTA0001", "paper.pdf", len(body), 4, 5000, b"zz")
        self.assertEqual(caught.exception.status, 409)
        self.assertTrue(self.lib.put_piece("ATTA0001", "paper.pdf", len(body), 10, 5000, body[10:])["done"])
        md5 = hashlib.md5(body).hexdigest()  # noqa: S324
        path = Path(self.lib.read()["10.1000/x.1"].pdfs[0])
        self.assertEqual(path, rl.file_path(self.lib.files_dir, "ATTA0001", md5, "paper.pdf"))
        self.assertEqual(path.read_bytes(), body)
        self.assertEqual(rl.attachment_of(path), "ATTA0001")
        self.assertEqual(self.lib.ensure_pdf(path), path)
        self.assertEqual(list(self.lib.incoming_dir.iterdir()), [])
        # A new version replaces the old file.
        self.lib.put_piece("ATTA0001", "paper.pdf", len(PDF), 0, 6000, PDF)
        self.assertEqual([p.name for p in (self.lib.files_dir / "ATTA0001").iterdir()], [PDF_MD5])
        report = self.lib.verify()
        self.assertEqual((report["checked"], report["ok"]), (1, 1))

    def test_unknown_attachment_is_refused(self) -> None:
        with self.assertRaises(native.NativeError) as caught:
            self.lib.put_piece("NOPE0001", "a.pdf", 3, 0, 0, b"abc")
        self.assertEqual(caught.exception.status, 404)

    def test_verify_finds_missing_and_damaged_files(self) -> None:
        self.fill()
        self.lib.put_piece("ATTA0001", "paper.pdf", len(PDF), 0, 0, PDF)
        path = Path(self.lib.read()["10.1000/x.1"].pdfs[0])
        path.write_bytes(b"changed")
        self.assertEqual(self.lib.verify()["damaged"], ["ATTA0001"])
        path.unlink()
        self.assertEqual(self.lib.verify()["missing"], ["ATTA0001"])


class ImportTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = open_store(self.root)
        self.folder = self.root / "cache"
        self.server = FakeServer()
        self.server.add({"kind": "collection", "key": "COLL0001", "data": {"key": "COLL0001", "name": "EEG", "version": 3}})
        self.server.add(item("ITEM0001", "Decoding", DOI="10.1000/x.1", collections=["COLL0001"], version=4))
        for key in ("ATTA0001", "ATTA0002"):
            self.server.add({"kind": "item", "key": key, "updated_at": "", "data": {
                "key": key, "itemType": "attachment", "parentItem": "ITEM0001", "linkMode": "imported_file",
                "contentType": "application/pdf", "filename": f"{key}.pdf"}})
        self.server.add(item("GONE0001", "Deleted later"))
        self.server.add({"kind": "item", "key": "GONE0001", "deleted": True})
        self.server.attachments = [
            {"key": "ATTA0001", "md5": PDF_MD5, "mtime": 7000, "has_zip": True, "has_prop": True},
            {"key": "ATTA0002", "md5": PDF_MD5, "mtime": 7000, "has_zip": True, "has_prop": True},
            {"key": "ORPHAN01", "md5": "abc", "mtime": 1, "has_zip": True, "has_prop": True},
        ]
        self.remote = rl.RemoteLibrary(rl.Remote("https://zotero.example.com", KEY, opener=self.server), self.folder)
        # One file was already fetched by the remote library.
        cached = rl.file_path(self.remote.files_dir, "ATTA0001", PDF_MD5, "ATTA0001.pdf")
        cached.parent.mkdir(parents=True)
        cached.write_bytes(PDF)

    def target(self) -> native.NativeLibrary:
        native.create(self.store, "server")
        return native.NativeLibrary(self.store, "server", self.folder)

    def test_plan_writes_and_downloads_nothing(self) -> None:
        report = native.import_remote(self.remote, native.NativeLibrary(self.store, "server", self.folder), apply=False, log=lambda _: None)
        self.assertEqual((report["items"], report["attachments"], report["collections"]), (1, 2, 1))
        self.assertEqual((report["files"], report["files_in_place"], report["files_to_download"], report["files_without_item"]), (2, 1, 1, 1))
        self.assertFalse(native.exists(self.store, "server"))
        self.assertFalse(any(u.endswith("/file?inline=true") for u in self.server.requests))
        self.assertTrue(all(urllib.parse.urlsplit(u).path.startswith("/api/library/") for u in self.server.requests))

    def test_apply_copies_everything_at_the_same_paths(self) -> None:
        before = self.remote
        before.stamp()
        remote_paths = sorted(p for i in before.read().values() for p in i.pdfs)
        lib = self.target()
        report = native.import_remote(self.remote, lib, apply=True, log=lambda _: None)
        self.assertEqual((report["downloaded"], report["failed"], report["md5_mismatch"]), (1, [], []))
        items = lib.read()
        self.assertEqual(sorted(items), ["10.1000/x.1"])
        self.assertEqual(items["10.1000/x.1"].collections, ["EEG"])
        # The same paths as the remote library's: nothing worked out is redone.
        self.assertEqual(sorted(items["10.1000/x.1"].pdfs), remote_paths)
        self.assertNotIn("version", lib._items["ITEM0001"]["data"])
        self.assertEqual(lib.verify()["ok"], 2)
        # A second run changes nothing and downloads nothing.
        again = native.import_remote(self.remote, lib, apply=True, log=lambda _: None)
        self.assertEqual((again["records_changed"], again["downloaded"], again["files_in_place"]), (0, 0, 2))

    def test_a_cached_copy_that_is_not_the_servers_is_fetched_again(self) -> None:
        cached = rl.file_path(self.remote.files_dir, "ATTA0001", PDF_MD5, "ATTA0001.pdf")
        cached.write_bytes(b"not the file")
        report = native.import_remote(self.remote, self.target(), apply=True, log=lambda _: None)
        self.assertEqual((report["downloaded"], report["md5_mismatch"]), (2, []))
        self.assertEqual(cached.read_bytes(), PDF)

    def test_rate_limits_are_waited_out_and_files_the_server_lacks_do_not_fail(self) -> None:
        shutil.rmtree(self.remote.files_dir / "ATTA0001")  # so both files are downloaded
        server, limited = self.server, {"ATTA0001": 2}

        def opener(request: Any, timeout: int) -> tuple[int, dict[str, str], bytes]:
            path = urllib.parse.urlsplit(request.full_url).path
            for key in ("ATTA0001", "ATTA0002"):
                if key in path and path.endswith("/file"):
                    if key == "ATTA0002":
                        return 404, {}, b""
                    if limited[key]:
                        limited[key] -= 1
                        return 429, {}, b""
            return server(request, timeout)

        self.remote.remote.opener = opener
        with mock.patch.object(native.time, "sleep") as slept:
            report = native.import_remote(self.remote, self.target(), apply=True, log=lambda _: None)
        self.assertEqual(slept.call_count, 2)
        self.assertEqual((report["downloaded"], report["failed"], report["missing_on_server"]), (1, [], ["ATTA0002"]))


class NativeIngestTest(IngestCase):
    def use_native_server_library(self) -> native.NativeLibrary:
        self.set_config(library=replace(self.holder.get().library, source="native"))
        folder = self.root / "server-native"
        native.create(self.store, "server")
        library = native.NativeLibrary(self.store, "server", folder)
        service = LibraryService(self.holder.get(), library=library, index_path=folder / "search.db")
        self.addCleanup(service.close)
        self.libraries.server = service
        return library

    def test_admin_writes_the_server_library_kept_here(self) -> None:
        self.choose_server(self.owner, self.user)
        library = self.use_native_server_library()
        status, body = self.call("GET", "/api/ingest/target", key=self.admin_key)
        self.assertEqual((body["writable"], body["kind"]), (True, "server"), body)
        status, body = self.send(self.admin_key, [paper(), pdf()])
        self.assertEqual((status, body["stored"]), (200, 2), body)
        response = self.piece(self.admin_key, PDF, len(PDF))
        self.assertEqual((response.status_code, response.json()["done"]), (200, True), response.text)
        items = library.read()
        self.assertEqual(len(items["10.1000/new.1"].pdfs), 1)
        self.assertEqual(Path(items["10.1000/new.1"].pdfs[0]).read_bytes(), PDF)
        # Nothing went to a ZoteroWebDAV server.
        self.assertEqual(self.remote.posts, [])
        # The same paper again: nothing changes.
        status, body = self.send(self.admin_key, [paper(), pdf()])
        self.assertEqual([r["changed"] for r in body["results"]], [False, False])
        # A plain user still may not fill the server's library.
        self.assertEqual(self.send(self.mine, [paper()])[0], 403)

    def test_import_puts_papers_on_a_list(self) -> None:
        import time

        from app.imports import resolve

        self.choose_server(self.owner)
        self.use_native_server_library()
        self.assertEqual(self.send(self.admin_key, [paper()])[0], 200)
        self.libraries.server.catalogue.sync()
        self.assertEqual(self.call("POST", "/api/lists", key=self.admin_key, body={"name": "Batch"})[0], 200)
        body = {"urls": ["10.1000/new.1"], "lists": ["batch"]}
        with mock.patch.object(resolve.Importer, "_work", lambda self, doi, arxiv, title: None):
            # Twice: a paper already on the list is not put on it again.
            for _ in range(2):
                status, reply = self.call("POST", "/api/import/urls", key=self.admin_key, body=body)
                self.assertEqual(status, 202, reply)
                job = self.world.imports.job(self.owner.id)
                deadline = time.time() + 10
                while job.running and time.time() < deadline:
                    time.sleep(0.02)
                self.assertEqual(job.status()["rows"][-1]["state"], resolve.EXISTS)
        status, reply = self.call("GET", "/api/lists/batch/rows", key=self.admin_key)
        self.assertEqual(status, 200, reply)
        self.assertEqual([row["key"] for row in reply["rows"]], ["10.1000/new.1"])
        # A slug that names no list is refused before anything is queued.
        status, _ = self.call("POST", "/api/import/urls", key=self.admin_key, body={"urls": ["10.1000/new.1"], "lists": ["nope"]})
        self.assertEqual(status, 404)

    def test_a_user_keeps_their_library_here(self) -> None:
        self.assertEqual(self.connect(self.user_cookie)[0], 200)
        folder = self.libraries.folder(self.user.id)
        status, state = self.call("POST", "/api/account/library/native", cookie=self.user_cookie,
                                  body={"csrf_token": self.csrf(self.user_cookie)})
        self.assertEqual(status, 200, state)
        self.assertEqual((state["own"], state["native"], state["url"], state["key_set"]), (True, True, "", False))
        status, body = self.call("GET", "/api/ingest/target", key=self.mine)
        self.assertEqual((body["writable"], body["kind"]), (True, "own"), body)
        self.assertEqual(self.send(self.mine, [paper(), pdf()])[0], 200)
        self.assertEqual(self.piece(self.mine, PDF, len(PDF)).status_code, 200)
        user = users.get_user(self.store, self.user.id)
        service = self.libraries.for_user(user, start=False)
        self.assertIsInstance(service.library, native.NativeLibrary)
        service._load_and_sync()
        self.assertIsNotNone(service.catalogue.get("10.1000/new.1"))
        stored = sorted((folder / rl.REMOTE_FILES_DIR).rglob("*.pdf"))
        self.assertEqual(len(stored), 1)
        # Back to the server's library: what is kept here stays, files and all.
        status, state = self.call("POST", "/api/account/library/clear", cookie=self.user_cookie,
                                  body={"csrf_token": self.csrf(self.user_cookie)})
        self.assertEqual((status, state["own"], state["native"]), (200, False, False))
        self.assertTrue(stored[0].is_file())
        self.assertTrue(native.exists(self.store, f"u{self.user.id}"))
        # And it is all there again when they keep it here once more.
        self.call("POST", "/api/account/library/native", cookie=self.user_cookie, body={"csrf_token": self.csrf(self.user_cookie)})
        service = self.libraries.for_user(users.get_user(self.store, self.user.id), start=False)
        service._load_and_sync()
        self.assertIsNotNone(service.catalogue.get("10.1000/new.1"))
        self.assertNotIn(KEY, json.dumps(self.store.all_prefixed(db.BUCKET_LIBRARY_ITEMS, f"u{self.user.id}/")))

    def test_moving_from_a_server_to_here_keeps_the_fetched_files(self) -> None:
        self.assertEqual(self.connect(self.user_cookie)[0], 200)
        self.sync_user()
        folder = self.libraries.folder(self.user.id)
        fetched = folder / rl.REMOTE_FILES_DIR / "ATTA0001" / "x" / "a.pdf"
        fetched.parent.mkdir(parents=True)
        fetched.write_bytes(PDF)
        native.create(self.store, f"u{self.user.id}")
        self.call("POST", "/api/account/library/native", cookie=self.user_cookie, body={"csrf_token": self.csrf(self.user_cookie)})
        self.libraries.for_user(users.get_user(self.store, self.user.id), start=False)
        self.assertTrue(fetched.is_file())


if __name__ == "__main__":
    unittest.main()
