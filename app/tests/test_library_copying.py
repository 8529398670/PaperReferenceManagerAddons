"""A person's own library, copied (POST /api/admin/users/{id}/copy-from) and
mirrored into another account: app/library/copying.py."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.core import db, encryption
from app.core.db import BUCKET_LIBRARY_ITEMS, BUCKET_PAPER_TRASH, BUCKET_USERS
from app.instance_files import cache_dir
from app.library import copying, native, trash
from app.library.registry import LIBRARIES_DIR
from app.models import mirrors, user_data, users

# PAPER002's key as a paper: its DOI. Its trash record is kept under this.
SECOND = "10.5555/second"


class LibraryCopyCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.store = db.open_store(self.root / "app.db", encryption.generate_key_hex(), True)
        self.alice = users.create_user(self.store, "Alice", users.ROLE_USER)
        self.bob = users.create_user(self.store, "Bob", users.ROLE_USER)
        self.set_native(self.alice.id)
        self.alice_library = self.library(self.alice.id)
        self.alice_library.put_records(
            [("COLL0001", {"key": "COLL0001", "name": "Reading"})],
            [
                ("PAPER001", {"key": "PAPER001", "itemType": "journalArticle", "title": "First", "collections": ["COLL0001"]}),
                ("ATTACH01", {"key": "ATTACH01", "itemType": "attachment", "parentItem": "PAPER001", "contentType": "application/pdf", "filename": "first.pdf"}),
                ("PAPER002", {"key": "PAPER002", "itemType": "journalArticle", "title": "Second", "DOI": "10.5555/second"}),
                ("PAPER003", {"key": "PAPER003", "itemType": "journalArticle", "title": "Gone", "deleted": 1}),
            ],
        )
        pdf = self.root / "upload.pdf"
        pdf.write_bytes(b"%PDF-1.4 first")
        self.alice_library.place("ATTACH01", pdf, "first.pdf", 0)
        trash.put(self.store, "u%d" % self.alice.id, [{"key": SECOND, "title": "Second"}], "Alice")

    def set_native(self, user_id: int) -> None:
        with self.store.transaction() as tx:
            record = tx.get(BUCKET_USERS, user_id)
            record["library_native"] = True
            tx.put(BUCKET_USERS, user_id, record)

    def library(self, user_id: int) -> native.NativeLibrary:
        native.create(self.store, f"u{user_id}")
        return native.NativeLibrary(self.store, f"u{user_id}", cache_dir(self.store.dir) / LIBRARIES_DIR / f"u{user_id}")

    def items_of(self, user_id: int) -> dict[str, dict]:
        prefix = f"u{user_id}/"
        return {str(key)[len(prefix):]: record["data"] for key, record in self.store.all_prefixed(BUCKET_LIBRARY_ITEMS, prefix)}

    def bob_file(self) -> Path:
        stored = self.library(self.bob.id).stored_file("ATTACH01")
        self.assertIsNotNone(stored)
        return stored[0]

    def copy(self, dry_run: bool = False) -> user_data.CopyReport:
        return user_data.copy_user_data(self.store, self.bob.id, self.alice.id, None, user_data.CopyOptions(dry_run=dry_run))

    def part(self, report: user_data.CopyReport, name: str) -> user_data.PartReport:
        return next(each for each in report.parts if each.name == name)


class Copying(LibraryCopyCase):
    def test_a_dry_run_counts_the_papers_and_writes_nothing(self) -> None:
        report = self.copy(dry_run=True)
        self.assertEqual(self.part(report, "library").copied, 2)
        self.assertEqual(self.items_of(self.bob.id), {})
        self.assertFalse((cache_dir(self.store.dir) / LIBRARIES_DIR / f"u{self.bob.id}" / "remote-files").exists())
        self.assertFalse(users.get_user(self.store, self.bob.id).library_native)
        names = [each.name for each in report.not_copied]
        self.assertIn("lists", names)
        self.assertIn("summaries", names)

    def test_the_library_arrives_with_its_keys_files_and_trash(self) -> None:
        report = self.copy()
        self.assertEqual(self.part(report, "library").copied, 2)
        items = self.items_of(self.bob.id)
        self.assertEqual(set(items), {"PAPER001", "ATTACH01", "PAPER002"}, "a deleted item is left out")
        self.assertEqual(items["PAPER001"]["collections"], ["COLL0001"])
        self.assertEqual(self.bob_file().read_bytes(), b"%PDF-1.4 first")
        listed, _ = trash.split(self.store, f"u{self.bob.id}")
        self.assertEqual(listed, {SECOND}, "kept under the paper's key, not the item's")
        self.assertTrue(users.get_user(self.store, self.bob.id).library_native, "Bob now reads the library kept for him")
        bob = self.library(self.bob.id)
        self.assertEqual(bob.counts()["items"], 3)

    def test_a_key_the_target_already_holds_is_skipped(self) -> None:
        self.library(self.bob.id).put_records([], [("PAPER001", {"key": "PAPER001", "itemType": "book", "title": "Bob's own"})])
        report = self.copy()
        part = self.part(report, "library")
        self.assertEqual((part.copied, part.skipped), (1, 1))
        self.assertEqual(part.clashes, ["First"])
        self.assertEqual(self.items_of(self.bob.id)["PAPER001"]["title"], "Bob's own")

    def test_a_file_only_known_through_mendeley_is_not_copied(self) -> None:
        self.alice_library.put_records([], [("ATTACH02", {"key": "ATTACH02", "itemType": "attachment", "parentItem": "PAPER002", "filename": "m.pdf"})])
        self.alice_library.put_files({"ATTACH02": {"md5": "", "size": 0, "mtime": 0, "name": "m.pdf", "ok": False,
                                                    "fetch": f"mendeley:{self.alice.id}:abc", "updated": ""}})
        self.copy()
        self.assertIsNone(self.store.get(db.BUCKET_LIBRARY_FILES, f"u{self.bob.id}/ATTACH02"))
        self.assertIn("ATTACH02", self.items_of(self.bob.id))

    def test_someone_with_no_library_kept_here_copies_nothing(self) -> None:
        report = user_data.copy_user_data(self.store, self.alice.id, self.bob.id, None, user_data.CopyOptions())
        self.assertEqual(self.part(report, "library").copied, 0)


class Mirroring(LibraryCopyCase):
    def test_a_one_way_mirror_follows_new_papers_files_trash_and_deletes(self) -> None:
        mirror = mirrors.create_mirror(self.store, self.alice.id, self.bob.id, False, user_data.CLASH_SUFFIX, None)
        self.assertEqual(set(self.items_of(self.bob.id)), {"PAPER001", "ATTACH01", "PAPER002"})
        self.assertEqual(self.bob_file().read_bytes(), b"%PDF-1.4 first")
        self.assertTrue(users.get_user(self.store, self.bob.id).library_native)
        self.assertIsNotNone(self.store.get(BUCKET_PAPER_TRASH, f"u{self.bob.id}/{SECOND}"), "the trash follows")

        # A new paper, a changed title, the second out of the trash.
        self.alice_library.put_records([], [
            ("PAPER004", {"key": "PAPER004", "itemType": "journalArticle", "title": "Fourth"}),
            ("PAPER001", {"key": "PAPER001", "itemType": "journalArticle", "title": "First, again", "collections": ["COLL0001"]}),
        ])
        trash.restore(self.store, f"u{self.alice.id}", [SECOND])
        mirrors.sync_mirror(self.store, mirror.id)
        items = self.items_of(self.bob.id)
        self.assertEqual(items["PAPER004"]["title"], "Fourth")
        self.assertEqual(items["PAPER001"]["title"], "First, again")
        self.assertIsNone(self.store.get(BUCKET_PAPER_TRASH, f"u{self.bob.id}/{SECOND}"))

        # A new file for the attachment replaces the old one.
        pdf = self.root / "second.pdf"
        pdf.write_bytes(b"%PDF-1.4 newer")
        self.alice_library.place("ATTACH01", pdf, "first.pdf", 0)
        mirrors.sync_mirror(self.store, mirror.id)
        self.assertEqual(self.bob_file().read_bytes(), b"%PDF-1.4 newer")

        # Emptied from the trash: deleted on both sides.
        self.alice_library.mark_deleted(["PAPER004"])
        mirrors.sync_mirror(self.store, mirror.id)
        self.assertEqual(self.items_of(self.bob.id)["PAPER004"].get("deleted"), 1)

        # A quiet sync changes nothing.
        before = self.store.get(db.BUCKET_LIBRARIES, f"u{self.bob.id}")["rev"]
        done = mirrors.sync_mirror(self.store, mirror.id)
        self.assertEqual(self.store.get(db.BUCKET_LIBRARIES, f"u{self.bob.id}")["rev"], before)
        library = next(each for each in done.last_report if each["name"] == "library")
        self.assertEqual((library["copied"], library["updated"]), (0, 0), library)

    def test_a_two_way_mirror_brings_the_targets_papers_back(self) -> None:
        mirror = mirrors.create_mirror(self.store, self.alice.id, self.bob.id, True, user_data.CLASH_SUFFIX, None)
        self.library(self.bob.id).put_records([], [("BOBPAPER", {"key": "BOBPAPER", "itemType": "book", "title": "Bob's"})])
        mirrors.sync_mirror(self.store, mirror.id)
        self.assertEqual(self.items_of(self.alice.id)["BOBPAPER"]["title"], "Bob's")


if __name__ == "__main__":
    unittest.main()
