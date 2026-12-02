"""The library's trash (app/library/trash.py): deleted papers hidden from the
library and its lookups, put back as they were, and hidden for good once the
trash is emptied -- with nothing written to the library itself."""
from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path

from app.tests.route_support import RoutesTestCase
from app.tests.zotero_fixture import sample

WOOLRICH = "10.1006/nimg.2001.0931"
MINDALIGN = "10.48550/arXiv.2606.20696"


class TrashTest(RoutesTestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        sample(self.root / "Zotero")
        super().setUp()
        self.set_config(library=replace(self.cfg.library, source="local", zotero_dir=self.root / "Zotero", index_path=self.root / "cache" / "search.db"))
        from app.boards.service import BoardService
        from app.library.service import LibraryService

        self.app.state.library.close()
        self.library = LibraryService(self.holder.get(), store=self.store)
        self.addCleanup(self.library.close)
        self.library.catalogue.sync()
        self.app.state.library = self.library
        self.app.state.boards = BoardService(self.store, self.library.catalogue)

    def keys(self) -> list[str]:
        status, body = self.call("GET", "/api/papers", key=self.user_key)
        self.assertEqual(status, 200)
        return sorted(paper["key"] for paper in body["papers"])

    def trash(self) -> list[str]:
        status, body = self.call("GET", "/api/library/trash", key=self.user_key)
        self.assertEqual(status, 200)
        return [paper["key"] for paper in body["papers"]]

    def test_trash_restore_and_empty(self) -> None:
        self.assertIn(WOOLRICH, self.keys())
        status, body = self.call("POST", "/api/library/trash", key=self.admin_key, body={"keys": [WOOLRICH, "10.9/none"]})
        self.assertEqual((status, body["keys"], body["total"]), (200, [WOOLRICH], 1))
        # Hidden from the list, search, one paper and the userscripts' lookup.
        self.assertNotIn(WOOLRICH, self.keys())
        self.assertEqual(self.call("GET", "/api/paper?key=" + WOOLRICH, key=self.user_key)[0], 404)
        status, body = self.call("POST", "/api/exists", key=self.user_key, body={"queries": [{"id": 1, "doi": WOOLRICH}]})
        self.assertFalse(body["results"][0]["exists"])
        self.assertEqual(self.trash(), [WOOLRICH])
        # The built-in Library list follows.
        status, body = self.call("GET", "/api/lists/library", key=self.user_key)
        self.assertNotIn(WOOLRICH, [row["key"] for row in body["list"]["doc"]["items"]])

        # Still hidden after the library is read again.
        self.library.catalogue.sync(force=True)
        self.assertNotIn(WOOLRICH, self.keys())

        status, body = self.call("POST", "/api/library/trash/restore", key=self.admin_key, body={"keys": [WOOLRICH]})
        self.assertEqual((status, body["keys"], body["total"]), (200, [WOOLRICH], 0))
        self.assertIn(WOOLRICH, self.keys())
        self.assertEqual(self.call("GET", "/api/paper?key=" + WOOLRICH, key=self.user_key)[0], 200)

        # Emptied: out of the trash and hidden for good; restore cannot bring it back.
        self.call("POST", "/api/library/trash", key=self.admin_key, body={"keys": [WOOLRICH, MINDALIGN]})
        status, body = self.call("POST", "/api/library/trash/empty", key=self.admin_key, body={"keys": [WOOLRICH]})
        self.assertEqual((status, body["keys"], body["total"]), (200, [WOOLRICH], 1))
        status, body = self.call("POST", "/api/library/trash/empty", key=self.admin_key, body={})
        self.assertEqual((body["keys"], body["total"]), ([MINDALIGN], 0))
        self.assertEqual(self.trash(), [])
        self.assertEqual(self.call("POST", "/api/library/trash/restore", key=self.admin_key, body={"keys": [WOOLRICH]})[1]["keys"], [])
        self.assertNotIn(WOOLRICH, self.keys())
        self.assertNotIn(MINDALIGN, self.keys())

    def test_hidden_survives_a_restart(self) -> None:
        from app.library.service import LibraryService

        self.call("POST", "/api/library/trash", key=self.admin_key, body={"keys": [WOOLRICH]})
        again = LibraryService(self.holder.get(), store=self.store)
        self.addCleanup(again.close)
        again.load()
        again.catalogue.sync(force=True)
        self.assertIsNone(again.catalogue.get(WOOLRICH))
        self.assertIsNotNone(again.catalogue.held(WOOLRICH))
        self.assertIn(WOOLRICH, again.catalogue.vanished())

    def test_only_admins_trash_the_servers_library(self) -> None:
        self.assertEqual(self.call("POST", "/api/library/trash", key=self.user_key, body={"keys": [WOOLRICH]})[0], 403)
        self.assertEqual(self.call("POST", "/api/library/trash/empty", key=self.user_key, body={})[0], 403)
        self.assertIn(WOOLRICH, self.keys())
        self.assertEqual(self.call("GET", "/api/library/trash")[0], 401)
