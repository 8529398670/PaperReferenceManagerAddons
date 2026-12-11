"""Each instance's own services and files (app/worlds.py,
app/instance_files.py), the figures / OCR worker's queues
(app/worker/run.py), and the move of papers/ and cache/ from before
instances."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from typing import Any

from app import instance_files
from app.content import store as st
from app.library import native
from app.mendeley import importer
from app.worker import run as worker_run


class FakeManager:
    def __init__(self, iid: str) -> None:
        self.iid = iid

    def legacy(self) -> tuple[str, bool]:
        return self.iid, True


class FakeConfig:
    def __init__(self, app_dir: Path) -> None:
        self.app_dir = app_dir


class LegacyMoveTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app_dir = Path(directory.name) / "data"
        self.iid = "abcdefghijkl"
        self.instance = self.app_dir / "instances" / self.iid
        self.instance.mkdir(parents=True)

    def test_papers_and_cache_move_in_with_their_paths(self) -> None:
        pdf = str(self.app_dir / "cache" / "remote" / "ABCD1234" / "paper.pdf")
        files = st.ContentStore(self.app_dir / "papers")
        files.want([("K1", st.FIGURES, "pdf:" + pdf + "|1|2", "", 0, {"pdf": pdf})])
        files.close()
        (self.app_dir / "cache").mkdir()
        index = sqlite3.connect(self.app_dir / "cache" / "search.db")
        index.execute("CREATE TABLE docs (id INTEGER PRIMARY KEY, key TEXT, data TEXT)")
        index.execute("INSERT INTO docs (key, data) VALUES (?, ?)", ("K1", json.dumps({"pdfs": [pdf]})))
        index.execute("CREATE VIRTUAL TABLE body_fts USING fts5(body)")
        index.execute("INSERT INTO body_fts (body) VALUES (?)", (pdf,))
        index.commit()
        index.close()

        done = instance_files.move_legacy_files(FakeConfig(self.app_dir), FakeManager(self.iid))
        self.assertTrue(done)
        self.assertFalse((self.app_dir / "papers").exists())
        self.assertFalse((self.app_dir / "cache").exists())
        moved = str(self.instance / "cache" / "remote" / "ABCD1234" / "paper.pdf")
        files = st.ContentStore(self.instance / "papers")
        self.addCleanup(files.close)
        task = files.claim((st.FIGURES,), "w1")
        self.assertEqual(task["input"]["pdf"], moved)
        self.assertEqual(task["sig"], "pdf:" + moved + "|1|2")
        index = sqlite3.connect(self.instance / "cache" / "search.db")
        self.addCleanup(index.close)
        self.assertEqual(json.loads(index.execute("SELECT data FROM docs").fetchone()[0])["pdfs"], [moved])
        # The full-text index holds the papers' text, and is left alone.
        self.assertEqual(index.execute("SELECT body FROM body_fts").fetchone()[0], pdf)
        # Once only.
        self.assertTrue((self.instance / instance_files.MOVED_MARKER).is_file())
        self.assertEqual(instance_files.move_legacy_files(FakeConfig(self.app_dir), FakeManager(self.iid)), [])

    def test_no_legacy_instance_moves_nothing(self) -> None:
        (self.app_dir / "papers").mkdir()
        self.assertEqual(instance_files.move_legacy_files(FakeConfig(self.app_dir), FakeManager("")), [])
        self.assertTrue((self.app_dir / "papers").is_dir())

    def test_both_places_refuses(self) -> None:
        (self.app_dir / "papers").mkdir()
        (self.instance / "papers").mkdir()
        with self.assertRaises(RuntimeError):
            instance_files.move_legacy_files(FakeConfig(self.app_dir), FakeManager(self.iid))


class WorkerQueuesTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app_dir = Path(directory.name)
        self.a = self.app_dir / "instances" / "aaaaaaaaaaaa"
        self.b = self.app_dir / "instances" / "bbbbbbbbbbbb"
        for instance in (self.a, self.b):
            st.ContentStore(instance_files.papers_dir(instance)).close()
        # An instance whose server never opened its queue: left alone.
        (self.app_dir / "instances" / "cccccccccccc").mkdir()

    def queues(self) -> dict[str, Any]:
        found = {}
        for papers in instance_files.content_dirs(self.app_dir):
            found[papers.parent.name] = worker_run.Queue(papers.parent.name, st.ContentStore(papers))
        return found

    def test_each_task_comes_from_and_goes_back_to_its_instance(self) -> None:
        self.assertEqual([p.parent.name for p in instance_files.content_dirs(self.app_dir)], ["aaaaaaaaaaaa", "bbbbbbbbbbbb"])
        b_files = st.ContentStore(instance_files.papers_dir(self.b))
        self.addCleanup(b_files.close)
        b_files.want([("KB", st.OCR, "sig-b", "", 0, {"pdf": str(self.b / "missing.pdf")})])
        worker = worker_run.Worker(self.queues, (st.OCR,), None)
        self.addCleanup(worker.close)
        worker.rescan(force=True)
        queue, task = worker.claim()
        self.assertEqual((queue.name, task["key"]), ("bbbbbbbbbbbb", "KB"))
        worker.run_task(queue, task)
        # It failed (no PDF) in B's queue, and A's queue never heard of it.
        self.assertEqual(b_files.rows()[("KB", st.OCR)][0], st.FAILED)
        a_files = st.ContentStore(instance_files.papers_dir(self.a))
        self.addCleanup(a_files.close)
        self.assertEqual(a_files.rows(), {})
        self.assertFalse((self.app_dir / "instances" / "cccccccccccc" / "papers").exists())


class FetchersTest(unittest.TestCase):
    def test_fetchers_are_kept_per_instance(self) -> None:
        class Store:
            def __init__(self, scope: str) -> None:
                self.scope = scope

        from app.mendeley.service import MendeleyService

        a = MendeleyService(Store("aaaaaaaaaaaa"), None, None, "k")  # type: ignore[arg-type]
        b = MendeleyService(Store("bbbbbbbbbbbb"), None, None, "k")  # type: ignore[arg-type]
        a.register()
        b.register()
        self.addCleanup(a.unregister)
        self.addCleanup(b.unregister)
        self.assertEqual(native.FETCHERS[("aaaaaaaaaaaa", importer.FETCH_SCHEME)], a.fetch)
        self.assertEqual(native.FETCHERS[("bbbbbbbbbbbb", importer.FETCH_SCHEME)], b.fetch)
        b.unregister()
        self.assertNotIn(("bbbbbbbbbbbb", importer.FETCH_SCHEME), native.FETCHERS)
        self.assertIn(("aaaaaaaaaaaa", importer.FETCH_SCHEME), native.FETCHERS)


try:
    from app.tests.route_support import RoutesTestCase
except unittest.SkipTest:  # no httpx2
    RoutesTestCase = None  # type: ignore[assignment,misc]

if RoutesTestCase is not None:

    class WorldsRoutesTest(RoutesTestCase):
        def test_each_instance_has_its_own_world_and_files(self) -> None:
            other, other_store, _canary = self.second_instance()
            mine, theirs = self.world, self.app.state.worlds.get(other_store)
            self.assertIsNot(mine, theirs)
            self.assertIs(mine.store.scope, self.iid)
            self.assertEqual(mine.cfg.library.content_dir, self.store.dir / "papers")
            self.assertEqual(theirs.cfg.library.content_dir, other_store.dir / "papers")
            self.assertEqual(theirs.cfg.library.index_path, other_store.dir / "cache" / "search.db")
            self.assertNotEqual(mine.content.files.root, theirs.content.files.root)

        def test_control_has_no_world(self) -> None:
            with self.assertRaises(ValueError):
                self.app.state.worlds.get(self.control)
            status, _ = self.call("GET", "/api/lists", cookie=self.control_cookie)
            self.assertEqual(status, 404)
            # /api/me still answers in control, with no library.
            status, me = self.call("GET", "/api/me", cookie=self.control_cookie)
            self.assertEqual(status, 200, me)
            self.assertFalse(me["library"]["server_allowed"])


if __name__ == "__main__":
    unittest.main()
