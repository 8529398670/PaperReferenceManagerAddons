"""Scratch lists (app/library/scratch.py, app/routes/scratch.py): papers sent
to one are imported into the scratch store, worked out by the content
queue, and kept out of every library until someone imports them."""
from __future__ import annotations

import time
import unittest
from types import SimpleNamespace
from typing import Any
from unittest import mock

from app.imports import fetch
from app.models import api_keys, users
from app.routes import imports as import_routes
from app.tests.test_imports import PDF, Web, oa_work, openalex_client, pdf_response
from app.tests.test_user_library import UserLibraryCase

DOI_A = "10.1000/scratch.a"
DOI_B = "10.1000/scratch.b"
OA_A = "https://oa.example/a.pdf"
OA_B = "https://oa.example/b.pdf"


class ScratchCase(UserLibraryCase):
    def setUp(self) -> None:
        super().setUp()
        self.mine, _ = api_keys.issue_api_key(self.store, self.user.id, "gpt", users.ROLE_USER, 3600)
        status, state = self.call("POST", "/api/account/library/native", cookie=self.user_cookie,
                                  body={"csrf_token": self.csrf(self.user_cookie)})
        self.assertEqual(status, 200, state)
        self.scratch = self.app.state.scratch
        # LibraryCase gives the app a BoardService of its own.
        self.app.state.boards.scratch = self.scratch
        self.content = self.app.state.content
        web = Web({OA_A: pdf_response(), OA_B: pdf_response(PDF + b"\n% b")})
        works = {DOI_A: oa_work(doi=DOI_A, oa_pdf=OA_A, title="Paper A about scratch"),
                 DOI_B: oa_work(doi=DOI_B, oa_pdf=OA_B, title="Paper B about scratch")}
        client = openalex_client(works)
        real = fetch.Fetcher
        patches = [
            mock.patch.object(import_routes, "Fetcher", lambda **kw: real(host_ok=lambda url: True, open=web.open, **kw)),
            mock.patch.object(import_routes, "openalex", SimpleNamespace(Client=lambda *a, **k: client)),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.slug = self.post("/api/lists", {"name": "Pad", "kind": "scratch"})["list"]["slug"]

    def post(self, path: str, body: dict | None = None, status: int = 200, key: str = "") -> dict:
        code, answer = self.call("POST", path, key=key or self.mine, body=body or {})
        self.assertEqual(code, status, answer)
        return answer

    def send(self, *dois: str, slug: str = "") -> dict:
        self.post(f"/api/lists/{slug or self.slug}/scratch", {"urls": list(dois)}, status=202)
        deadline = time.time() + 20
        while self.app.state.scratch_imports.running() and time.time() < deadline:
            time.sleep(0.02)
        code, body = self.call("GET", f"/api/lists/{slug or self.slug}/scratch", key=self.mine)
        self.assertEqual(code, 200, body)
        return body

    def view(self, slug: str = "") -> dict:
        code, body = self.call("GET", f"/api/lists/{slug or self.slug}", key=self.mine)
        self.assertEqual(code, 200, body)
        return body["list"]

    def keys(self, slug: str = "") -> list[str]:
        return [row["key"] for row in self.view(slug)["doc"]["items"]]

    def mine_catalogue(self) -> Any:
        service = self.libraries.for_user(users.get_user(self.store, self.user.id), start=False)
        service._load_and_sync()
        return service.catalogue


class ScratchTest(ScratchCase):
    def test_sent_papers_land_on_the_list_and_nowhere_else(self) -> None:
        status = self.send(DOI_A, DOI_B)
        self.assertEqual(sorted(r["state"] for r in status["rows"]), ["added", "added"], status)
        self.assertEqual(sorted(self.keys()), [DOI_A, DOI_B])
        listed = self.view()
        self.assertEqual(listed["kind"], "scratch")
        self.assertEqual(listed["papers"][DOI_A], {**listed["papers"][DOI_A], "in_library": False, "scratch": True, "has_pdf": True})
        # In the scratch store and the content queue's view of every library...
        self.assertIsNotNone(self.scratch.catalogue.get(DOI_A))
        self.assertIsNotNone(self.libraries.union.get(DOI_A))
        # ...but in nobody's library: search, exists, the Library list.
        self.assertIsNone(self.mine_catalogue().get(DOI_A))
        code, body = self.call("POST", "/api/exists", key=self.mine, body={"queries": [{"id": "a", "doi": DOI_A}]})
        self.assertEqual((code, body["results"][0]["exists"]), (200, False), body)
        self.assertNotIn(DOI_A, self.keys("library"))
        # And never a review candidate.
        from app.content.screens import memberships

        self.assertNotIn(DOI_A, memberships(self.store))

    def test_promote_by_key_and_range_keeps_the_key_and_results(self) -> None:
        self.send(DOI_A, DOI_B)
        results = self.content.files.dir(DOI_A)
        results.mkdir(parents=True, exist_ok=True)
        (results / "openalex.json").write_text("{}")
        answer = self.post(f"/api/lists/{self.slug}/scratch/promote", {"keys": [DOI_A]})
        self.assertEqual((answer["imported"], answer["results"][0]["state"]), (1, "imported"), answer)
        paper = self.mine_catalogue().get(DOI_A)
        self.assertIsNotNone(paper)
        self.assertEqual(len(paper.record["pdfs"]), 1)
        self.assertTrue((results / "openalex.json").is_file())
        # Already had: skipped.
        again = self.post(f"/api/lists/{self.slug}/scratch/promote", {"keys": [DOI_A]})
        self.assertEqual((again["imported"], again["results"][0]["state"]), (0, "exists"))
        # By position: the other one.
        position = self.keys().index(DOI_B) + 1
        by_range = self.post(f"/api/lists/{self.slug}/scratch/promote", {"range": str(position)})
        self.assertEqual([r["key"] for r in by_range["results"]], [DOI_B])
        self.assertIsNotNone(self.mine_catalogue().get(DOI_B))
        # The rows stay, now in the library.
        self.assertTrue(self.view()["papers"][DOI_A]["in_library"])

    def test_removing_a_row_discards_the_paper(self) -> None:
        self.send(DOI_A)
        results = self.content.files.dir(DOI_A)
        results.mkdir(parents=True, exist_ok=True)
        (results / "openalex.json").write_text("{}")
        pdf = self.scratch.catalogue.get(DOI_A).record["pdfs"][0]
        self.post(f"/api/lists/{self.slug}/ops", {"ops": [{"op": "remove", "rows": [DOI_A]}]})
        self.scratch.sweep()
        self.assertIsNone(self.scratch.catalogue.get(DOI_A))
        self.assertFalse(results.exists())
        import os

        self.assertFalse(os.path.exists(pdf))

    def test_a_second_scratch_list_keeps_it(self) -> None:
        self.send(DOI_A)
        other = self.post("/api/lists", {"name": "Pad two", "kind": "scratch"})["list"]["slug"]
        self.send(DOI_A, slug=other)
        self.assertEqual(self.keys(other), [DOI_A])
        self.post(f"/api/lists/{self.slug}/ops", {"ops": [{"op": "remove", "rows": [DOI_A]}]})
        self.scratch.sweep()
        self.assertIsNotNone(self.scratch.catalogue.get(DOI_A))

    def test_removing_an_imported_row_keeps_it(self) -> None:
        self.send(DOI_A)
        results = self.content.files.dir(DOI_A)
        results.mkdir(parents=True, exist_ok=True)
        (results / "openalex.json").write_text("{}")
        self.post(f"/api/lists/{self.slug}/scratch/promote", {"keys": [DOI_A]})
        self.post(f"/api/lists/{self.slug}/ops", {"ops": [{"op": "remove", "rows": [DOI_A]}]})
        self.scratch.sweep()
        self.assertIsNone(self.scratch.catalogue.get(DOI_A))
        self.assertIsNotNone(self.mine_catalogue().get(DOI_A))
        self.assertTrue((results / "openalex.json").is_file())

    def test_a_paper_already_had_gets_a_row_only(self) -> None:
        self.send(DOI_A)
        self.post(f"/api/lists/{self.slug}/scratch/promote", {"keys": [DOI_A]})
        other = self.post("/api/lists", {"name": "Pad three", "kind": "scratch"})["list"]["slug"]
        status = self.send(DOI_A, slug=other)
        self.assertEqual(status["rows"][0]["state"], "exists", status)
        self.assertEqual(self.keys(other), [DOI_A])
        self.assertTrue(self.view(other)["papers"][DOI_A]["in_library"])

    def test_refusals(self) -> None:
        plain = self.post("/api/lists", {"name": "Plain"})["list"]["slug"]
        self.post(f"/api/lists/{plain}/scratch", {"urls": [DOI_A]}, status=409)
        self.post(f"/api/lists/{plain}/scratch/promote", {"keys": [DOI_A]}, status=409)
        self.post(f"/api/lists/{self.slug}/scratch/promote", {}, status=400)
        self.post("/api/lists", {"name": "Bad", "kind": "scratch", "from": plain}, status=400)


if __name__ == "__main__":
    unittest.main()
