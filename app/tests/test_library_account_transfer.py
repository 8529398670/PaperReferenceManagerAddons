"""The app's own user-data parts when an account moves to another instance
(app/models/transfer.py, app/models/account_move.py): the tag colour setting
and a person's library, with its stored files, as app/library/copying.py
exports, imports and leaves them."""
from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from typing import Any

from app.core import db, encryption
from app.core.db import BUCKET_LIBRARIES, BUCKET_LIBRARY_COLLECTIONS, BUCKET_LIBRARY_FILES, BUCKET_LIBRARY_ITEMS, BUCKET_PAPER_TRASH, BUCKET_USERS
from app.instance_files import cache_dir
from app.library import copying, native, trash
from app.library.registry import LIBRARIES_DIR
from app.models import credentials, transfer, user_data, users
from app.tests.test_account_move import MoveCase
from app.tests.test_transfer import manifest, pack, unpack

SECOND = "10.5555/second"
# Two pieces: the second is short.
BIG = b"%PDF-1.7 " + bytes(range(256)) * (copying.TRANSFER_CHUNK // 256) + b"tail"


def open_store(root: Path, name: str) -> db.Store:
    return db.open_store(root / name, encryption.generate_key_hex(), True)


def folder_of(store: db.Store, user_id: int) -> Path:
    return cache_dir(store.dir) / LIBRARIES_DIR / f"u{user_id}"


def library_of(store: db.Store, user_id: int) -> native.NativeLibrary:
    native.create(store, f"u{user_id}")
    return native.NativeLibrary(store, f"u{user_id}", folder_of(store, user_id))


def keep_here(store: db.Store, user_id: int) -> None:
    with store.transaction() as tx:
        record = tx.get(BUCKET_USERS, user_id)
        record["library_native"] = True
        tx.put(BUCKET_USERS, user_id, record)


def fill(store: db.Store, root: Path, user: users.User) -> None:
    """A library kept here: a collection, two papers (one in the trash), an
    attachment with a two-piece file, a deleted paper and a file only known."""
    keep_here(store, user.id)
    library = library_of(store, user.id)
    library.put_records(
        [("COLL0001", {"key": "COLL0001", "name": "Reading"})],
        [
            ("PAPER001", {"key": "PAPER001", "itemType": "journalArticle", "title": "First", "collections": ["COLL0001"]}),
            ("ATTACH01", {"key": "ATTACH01", "itemType": "attachment", "parentItem": "PAPER001", "contentType": "application/pdf", "filename": "first.pdf"}),
            ("PAPER002", {"key": "PAPER002", "itemType": "journalArticle", "title": "Second", "DOI": "10.5555/second"}),
            ("PAPER003", {"key": "PAPER003", "itemType": "journalArticle", "title": "Gone", "deleted": 1}),
            ("ATTACH02", {"key": "ATTACH02", "itemType": "attachment", "parentItem": "PAPER002", "filename": "m.pdf"}),
        ],
    )
    pdf = root / "upload.pdf"
    pdf.write_bytes(BIG)
    library.place("ATTACH01", pdf, "first.pdf", 1_700_000_000_000)
    library.put_files({"ATTACH02": {"md5": "", "size": 0, "mtime": 0, "name": "m.pdf", "ok": False, "fetch": f"mendeley:{user.id}:abc", "updated": ""}})
    trash.put(store, f"u{user.id}", [{"key": SECOND, "title": "Second"}], "Alice")
    with store.transaction() as tx:
        record = tx.get(BUCKET_USERS, user.id)
        record["tag_colors"] = "theme"
        tx.put(BUCKET_USERS, user.id, record)


def items_of(store: db.Store, user_id: int) -> dict[str, dict]:
    prefix = f"u{user_id}/"
    return {str(key)[len(prefix):]: record["data"] for key, record in store.all_prefixed(BUCKET_LIBRARY_ITEMS, prefix)}


def stored(store: db.Store, user_id: int, key: str) -> Path | None:
    found = library_of(store, user_id).stored_file(key)
    return found[0] if found else None


def export_bytes(store: db.Store, user_id: int) -> bytes:
    pieces: list[bytes] = []
    transfer.export_user_data(store, user_id, None, pieces.append)
    return b"".join(pieces)


def import_bytes(store: db.Store, user_id: int, bundle: bytes, dry_run: bool = False) -> transfer.ImportReport:
    options = transfer.ImportOptions(dry_run=dry_run)
    return transfer.import_user_data(store, user_id, None, io.BytesIO(bundle), options, 1 << 40)


def part(report: transfer.ImportReport, name: str) -> user_data.PartReport:
    return next(each for each in report.parts if each.name == name)


def files_under(folder: Path) -> list[Path]:
    return [path for path in folder.rglob("*") if path.is_file()] if folder.exists() else []


class TransferCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "a").mkdir()
        (self.root / "b").mkdir()
        self.source = open_store(self.root / "a", "app.db")
        self.target = open_store(self.root / "b", "app.db")
        self.alice = users.create_user(self.source, "Alice", users.ROLE_USER)
        self.bob = users.create_user(self.target, "Bob", users.ROLE_USER)
        fill(self.source, self.root, self.alice)


class Moving(TransferCase):
    def test_the_export_lists_the_library_and_the_tag_colors(self) -> None:
        entries = unpack(export_bytes(self.source, self.alice.id))
        lines = entries["parts/library.jsonl"].decode().splitlines()
        # header, one collection, four items (the deleted one left out), two pieces
        self.assertEqual(len(lines), 1 + 1 + 4 + 2, lines)
        self.assertIn(b'"tag_colors":"theme"', entries["parts/tag_colors.jsonl"])
        self.assertNotIn(b"PAPER003", entries["parts/library.jsonl"])
        self.assertNotIn(b"mendeley", entries["parts/library.jsonl"], "a file only known never leaves, nor its source")

    def test_the_library_arrives_with_its_files_and_trash(self) -> None:
        report = import_bytes(self.target, self.bob.id, export_bytes(self.source, self.alice.id))
        self.assertEqual(part(report, "library").copied, 2)
        self.assertEqual(part(report, "tag_colors").copied, 1)
        items = items_of(self.target, self.bob.id)
        self.assertEqual(set(items), {"PAPER001", "ATTACH01", "PAPER002", "ATTACH02"})
        self.assertEqual(items["PAPER001"]["collections"], ["COLL0001"])
        self.assertEqual(stored(self.target, self.bob.id, "ATTACH01").read_bytes(), BIG)
        self.assertIsNone(self.target.get(BUCKET_LIBRARY_FILES, f"u{self.bob.id}/ATTACH02"))
        listed, _ = trash.split(self.target, f"u{self.bob.id}")
        self.assertEqual(listed, {SECOND})
        bob = users.get_user(self.target, self.bob.id)
        self.assertTrue(bob.library_native)
        self.assertEqual(bob.tag_colors, "theme")
        self.assertEqual(library_of(self.target, self.bob.id).counts()["items"], 4)
        # The source is untouched until it is deleted as moved.
        self.assertEqual(stored(self.source, self.alice.id, "ATTACH01").read_bytes(), BIG)

    def test_a_key_the_target_holds_is_skipped_and_its_file_not_written(self) -> None:
        keep_here(self.target, self.bob.id)
        library_of(self.target, self.bob.id).put_records([], [("ATTACH01", {"key": "ATTACH01", "itemType": "attachment", "filename": "own.pdf"}), ("PAPER001", {"key": "PAPER001", "itemType": "book", "title": "Bob's own"})])
        report = import_bytes(self.target, self.bob.id, export_bytes(self.source, self.alice.id))
        library = part(report, "library")
        self.assertEqual((library.copied, library.skipped, library.clashes), (1, 1, ["First"]))
        self.assertEqual(items_of(self.target, self.bob.id)["PAPER001"]["title"], "Bob's own")
        self.assertEqual(files_under(folder_of(self.target, self.bob.id)), [])

    def test_tag_colors_a_person_chose_are_not_replaced(self) -> None:
        with self.target.transaction() as tx:
            record = tx.get(BUCKET_USERS, self.bob.id)
            record["tag_colors"] = "theme"
            tx.put(BUCKET_USERS, self.bob.id, record)
        report = import_bytes(self.target, self.bob.id, export_bytes(self.source, self.alice.id))
        self.assertEqual((part(report, "tag_colors").copied, part(report, "tag_colors").skipped), (0, 1))

    def test_a_dry_run_counts_and_keeps_nothing(self) -> None:
        report = import_bytes(self.target, self.bob.id, export_bytes(self.source, self.alice.id), dry_run=True)
        self.assertEqual(part(report, "library").copied, 2)
        self.assertEqual(items_of(self.target, self.bob.id), {})
        self.assertEqual(files_under(cache_dir(self.target.dir)), [])
        self.assertFalse(users.get_user(self.target, self.bob.id).library_native)
        self.assertEqual(users.get_user(self.target, self.bob.id).tag_colors, "wsu")

    def test_a_later_part_failing_takes_the_written_files_back(self) -> None:
        def broken(*_: Any) -> user_data.PartReport:
            raise RuntimeError("broken on purpose")

        def write_one(tx: Any, user: users.User, out: Any) -> None:
            out.write({"x": 1})

        self.addCleanup(user_data.register_user_data("zz_broken", lambda *_: user_data.PartReport(), export=write_one, import_=broken))
        bundle = export_bytes(self.source, self.alice.id)
        with self.assertRaises(RuntimeError):
            import_bytes(self.target, self.bob.id, bundle)
        self.assertEqual(items_of(self.target, self.bob.id), {})
        self.assertEqual(files_under(cache_dir(self.target.dir)), [])
        self.assertEqual([path for path in cache_dir(self.target.dir).rglob("*") if path.is_dir()], [], "folders it made are gone too")

    def test_leaving_removes_the_library_records_and_its_folder_only_for_a_move(self) -> None:
        folder = folder_of(self.source, self.alice.id)
        self.assertTrue(folder.exists())
        other = users.create_user(self.source, "Other", users.ROLE_USER)
        fill(self.source, self.root, other)
        credentials.delete_user(self.source, self.alice.id, None, moved=True)
        for bucket in (BUCKET_LIBRARY_ITEMS, BUCKET_LIBRARY_COLLECTIONS, BUCKET_LIBRARY_FILES, BUCKET_PAPER_TRASH):
            self.assertEqual([key for key, _ in self.source.all_prefixed(bucket, f"u{self.alice.id}/")], [], bucket)
        self.assertIsNone(self.source.get(BUCKET_LIBRARIES, f"u{self.alice.id}"))
        self.assertFalse(folder.exists())
        # Someone else's library is not touched.
        self.assertEqual(stored(self.source, other.id, "ATTACH01").read_bytes(), BIG)
        self.assertEqual(set(items_of(self.source, other.id)), {"PAPER001", "ATTACH01", "PAPER002", "ATTACH02", "PAPER003"})

    def test_a_plain_delete_still_leaves_the_library(self) -> None:
        credentials.delete_user(self.source, self.alice.id, None)
        self.assertIn("PAPER001", items_of(self.source, self.alice.id))


class BadBundles(TransferCase):
    def refused(self, lines: list[dict[str, Any]], why: str) -> None:
        bundle = pack([
            {"path": "manifest.json", "json": manifest([{"name": "library", "records": len(lines)}])},
            {"path": "parts/library.jsonl", "jsonl": lines},
        ])
        with self.assertRaises(transfer.BadBundleError, msg=why):
            import_bytes(self.target, self.bob.id, bundle)
        self.assertEqual(items_of(self.target, self.bob.id), {}, why)
        self.assertEqual(files_under(cache_dir(self.target.dir)), [], why)

    def test_malformed_lines_are_a_bad_bundle(self) -> None:
        self.refused([{"kind": "wat"}], "unknown kind")
        self.refused([{"kind": "item", "key": "../x", "data": {}}], "a key that is a path")
        self.refused([{"kind": "item", "key": "A", "data": []}], "data not an object")
        self.refused([{"kind": "collection", "key": "A"}], "a collection with no data")
        self.refused([{"kind": "chunk", "key": "A", "seq": 0, "data": ""}], "a piece with no file")
        self.refused([{"kind": "library", "native": "yes"}], "a header that is not a bool")

    def test_a_file_row_cannot_name_another_path(self) -> None:
        row = {"md5": "abc", "size": 3, "mtime": 0, "name": "a.pdf"}
        self.refused([{"kind": "item", "key": "A", "data": {}, "file": {**row, "dir": "../../x"}}], "dir")
        self.refused([{"kind": "item", "key": "A", "data": {}, "file": {**row, "md5": "a/b"}}], "md5")
        self.refused([{"kind": "item", "key": "A", "data": {}, "file": {**row, "size": -1}}], "size")

    def test_a_file_that_ends_early_or_lies_about_its_size_is_refused(self) -> None:
        row = {"md5": "abc", "size": 3, "mtime": 0, "name": "a.pdf"}
        item = {"kind": "item", "key": "A", "data": {}, "file": row}
        self.refused([item], "no pieces at all")
        self.refused([item, {"kind": "chunk", "key": "A", "seq": 0, "data": "AAA="}], "a piece of two bytes for three")
        self.refused([item, {"kind": "chunk", "key": "A", "seq": 1, "data": "AAAA"}], "out of order")
        self.refused([item, {"kind": "chunk", "key": "B", "seq": 0, "data": "AAAA"}], "another file's piece")
        self.refused([item, {"kind": "chunk", "key": "A", "seq": 0, "data": "A!AA"}], "not base64")

    def test_a_short_exact_file_is_taken(self) -> None:
        row = {"md5": "abc", "size": 3, "mtime": 0, "name": "a.pdf"}
        lines = [{"kind": "item", "key": "AAAAAAAA", "data": {"itemType": "attachment", "parentItem": "BBBBBBBB"}, "file": row}, {"kind": "chunk", "key": "AAAAAAAA", "seq": 0, "data": "YWJj"}]
        bundle = pack([
            {"path": "manifest.json", "json": manifest([{"name": "library", "records": len(lines)}])},
            {"path": "parts/library.jsonl", "jsonl": lines},
        ])
        import_bytes(self.target, self.bob.id, bundle)
        self.assertEqual(stored(self.target, self.bob.id, "AAAAAAAA").read_bytes(), b"abc")


class MovingInOneContainer(MoveCase):
    def test_a_move_carries_the_library_and_deletes_the_source_one(self) -> None:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        fill(self.store, root, self.alice)
        source_folder = folder_of(self.store, self.alice.id)
        self.assertTrue(source_folder.exists())
        status, reply = self.move(self.alice.id)
        self.assertEqual(status, 200, reply)
        self.assertEqual(self.part(reply, "library")["imported"], 2)
        [made] = self.named(self.target, "Alice")
        self.assertEqual(stored(self.target, made.id, "ATTACH01").read_bytes(), BIG)
        self.assertEqual(set(items_of(self.target, made.id)), {"PAPER001", "ATTACH01", "PAPER002", "ATTACH02"})
        self.assertEqual(users.get_user(self.target, made.id).tag_colors, "theme")
        self.assertIsNone(users.get_user(self.store, self.alice.id))
        self.assertEqual(items_of(self.store, self.alice.id), {})
        self.assertFalse(source_folder.exists())

    def test_a_dry_run_move_leaves_both_libraries_as_they_were(self) -> None:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        fill(self.store, root, self.alice)
        status, reply = self.move(self.alice.id, dry_run=True)
        self.assertEqual(status, 200, reply)
        self.assertEqual(self.part(reply, "library")["imported"], 2)
        self.assertEqual(files_under(cache_dir(self.target.dir)), [])
        self.assertEqual(stored(self.store, self.alice.id, "ATTACH01").read_bytes(), BIG)


if __name__ == "__main__":
    unittest.main()
