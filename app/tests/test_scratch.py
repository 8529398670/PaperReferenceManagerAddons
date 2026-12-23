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
        self.scratch = self.world.scratch
        # LibraryCase gives the app a BoardService of its own.
        self.world.boards.scratch = self.scratch
        self.content = self.world.content
        web = Web({OA_A: pdf_response(), OA_B: pdf_response(PDF + b"\n% b")})
        works = {DOI_A: oa_work(doi=DOI_A, oa_pdf=OA_A, title="Paper A about scratch"),
                 DOI_B: oa_work(doi=DOI_B, oa_pdf=OA_B, title="Paper B about scratch")}
        # OpenAlex finds a DOI written in any case.
        client = openalex_client({**works, DOI_A.upper(): works[DOI_A]})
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
        self.wait()
        return self.status(slug)

    def wait(self) -> None:
        deadline = time.time() + 20
        while self.world.scratch_imports.running() and time.time() < deadline:
            time.sleep(0.02)

    def status(self, slug: str = "") -> dict:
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

    def search(self, query: str) -> list[dict]:
        code, body = self.call("GET", f"/api/papers{query}", key=self.mine)
        self.assertEqual(code, 200, body)
        return body["papers"]

    def cite(self, *names: str) -> dict:
        return self.post("/api/cite/document", {"style": "apa", "clusters": [[name] for name in names]})

    def test_searched_and_cited_from_its_list(self) -> None:
        self.send(DOI_A, DOI_B)
        self.assertEqual(self.search("?q=scratch"), [])
        on = f"on={self.slug}"
        self.assertEqual(sorted(p["key"] for p in self.search(f"/recent?{on}")), [DOI_A, DOI_B])
        self.assertEqual(sorted(p["key"] for p in self.search(f"?q=about+scratch&{on}")), [DOI_A, DOI_B])
        self.assertEqual(self.search(f"?mode=title&q={DOI_A}&{on}")[0]["key"], DOI_A)
        with mock.patch.object(self.scratch.catalogue.index, "body_match", lambda phrase: [self.scratch.catalogue.get(DOI_A).doc_id]):
            self.assertEqual([p["key"] for p in self.search(f"?q=onlyinthetext&{on}")], [DOI_A])
        paper = next(p for p in self.search(f"/recent?{on}") if p["key"] == DOI_A)
        self.assertTrue(paper["scratch"])
        lists = self.call("GET", "/api/papers/lists", key=self.mine)[1]["lists"]
        self.assertEqual(next(row for row in lists if row["slug"] == self.slug)["count"], 2)
        code, one = self.call("GET", f"/api/paper?key={paper['zkey']}", key=self.mine)
        self.assertEqual((code, one["paper"]["key"]), (200, DOI_A))
        # By Zotero key and by DOI: one paper, one entry.
        out = self.cite(paper["zkey"], DOI_A)
        self.assertEqual((out["missing"], len(out["bibliography"])), ([], 1), out)
        text = out["clusters"][0]["text"]
        self.assertTrue(text)
        # Imported: the same citation, now from the library, and found once.
        self.post(f"/api/lists/{self.slug}/scratch/promote", {"keys": [DOI_A]})
        self.assertEqual(self.cite(paper["zkey"])["clusters"][0]["text"], text)
        found = self.search(f"/recent?{on}")
        self.assertEqual(sorted(p["key"] for p in found), [DOI_A, DOI_B])
        self.assertNotIn("scratch", next(p for p in found if p["key"] == DOI_A))

    def test_cited_then_discarded_is_missing(self) -> None:
        self.send(DOI_A)
        zkey = self.search(f"/recent?on={self.slug}")[0]["zkey"]
        self.assertEqual(self.cite(zkey)["missing"], [])
        self.post(f"/api/lists/{self.slug}/ops", {"ops": [{"op": "remove", "rows": [DOI_A]}]})
        self.scratch.sweep()
        self.assertEqual(self.cite(zkey)["missing"], [zkey])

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

    def bare(self) -> str:
        """Takes DOI_A's PDF away from its scratch copy. -> the copy's Zotero key."""
        self.send(DOI_A, DOI_B)
        zkey = str(self.scratch.catalogue.get(DOI_A).record["zkey"])
        files = [key for key, data in self.scratch.library.records_of(zkey) if data.get("itemType") == "attachment"]
        self.scratch.library.drop_files(files)
        self.scratch.library.mark_deleted(files)
        self.scratch.sync()
        self.assertFalse(self.view()["papers"][DOI_A]["has_pdf"])
        return zkey

    def browser_save(self, doi: str, status: int = 200, slug: str = "") -> dict:
        """What the extension sends first: the paper, under a key of its own."""
        item = {"key": "BRWSPAP1", "data": {"key": "BRWSPAP1", "itemType": "journalArticle", "title": "From the page", "DOI": doi}}
        return self.post("/api/ingest/items", {"items": [item], "scratch": slug or self.slug}, status=status)

    def browser_pdf(self, key: str = "BRWSATT1", slug: str = "") -> tuple[int, dict]:
        answer = self.client.post(f"/api/ingest/file?key={key}&filename=a.pdf&size={len(PDF)}&offset=0&scratch={slug or self.slug}",
                                  content=PDF, headers={"authorization": "Bearer " + self.mine, "content-type": "application/octet-stream"})
        return answer.status_code, answer.json()

    def attachment(self, parent: str = "BRWSPAP1") -> list[dict]:
        return [{"key": "BRWSATT1", "data": {"key": "BRWSATT1", "itemType": "attachment", "parentItem": parent, "linkMode": "imported_url",
                                             "contentType": "application/pdf", "filename": "a.pdf"}}]

    def test_a_pdf_from_the_browser_goes_to_the_scratch_copy(self) -> None:
        zkey = self.bare()
        self.assertTrue(self.browser_save(DOI_A)["results"][0]["ok"])
        self.post("/api/ingest/items", {"items": self.attachment(), "scratch": self.slug})
        code, answer = self.browser_pdf()
        self.assertEqual((code, answer["done"]), (200, True), answer)
        self.assertEqual(self.view()["papers"][DOI_A], {**self.view()["papers"][DOI_A], "has_pdf": True, "scratch": True, "in_library": False})
        self.assertEqual(self.scratch.catalogue.get(DOI_A).record["zkey"], zkey)
        self.assertIsNone(self.mine_catalogue().get(DOI_A))
        self.assertEqual(len(self.scratch.catalogue.all()), 2)

    def test_a_browser_save_for_a_list_adds_no_paper(self) -> None:
        self.bare()
        self.browser_save("10.1000/not.on.it", status=409)
        self.post("/api/ingest/items", {"items": self.attachment("NOSUCHPP"), "scratch": self.slug}, status=409)
        # On the pad, but on another list.
        other = self.post("/api/lists", {"name": "Pad two", "kind": "scratch"})["list"]["slug"]
        self.browser_save(DOI_A, status=409, slug=other)
        plain = self.post("/api/lists", {"name": "Plain"})["list"]["slug"]
        self.browser_save(DOI_A, status=409, slug=plain)
        # An attachment of a paper on one list cannot be written through another.
        self.browser_save(DOI_A)
        self.post("/api/ingest/items", {"items": self.attachment(), "scratch": self.slug})
        self.assertEqual(self.browser_pdf(slug=other)[0], 404)
        self.assertEqual(len(self.scratch.catalogue.all()), 2)
        self.assertEqual(self.mine_catalogue().all(), [])

    def test_a_paper_put_on_the_list_by_reference_gets_a_copy(self) -> None:
        self.send(DOI_B)
        # Written in another case than OpenAlex's, as a pasted DOI can be.
        shouted = DOI_A.upper()
        papers = [{"key": shouted, "doi": shouted, "title": "Paper A about scratch"}, {"key": "ref-nodoi", "title": "No DOI here"}]
        self.post(f"/api/lists/{self.slug}/ops", {"ops": [{"op": "add", "paper": paper} for paper in papers]})
        rows = self.keys()
        self.assertEqual(len(rows), 3)
        self.assertNotIn("has_pdf", self.view()["papers"][shouted])
        self.post(f"/api/lists/{self.slug}/scratch/fill", status=202)
        self.wait()
        listed = self.view()
        self.assertEqual(listed["papers"][shouted], {**listed["papers"][shouted], "in_library": False, "scratch": True, "has_pdf": True})
        self.assertEqual(self.keys(), rows)
        self.assertEqual(self.mine_catalogue().all(), [])
        # Kept while the list holds it, and nothing is left to fetch.
        self.scratch.sweep()
        self.assertEqual(len(self.scratch.catalogue.all()), 2)
        before = len(self.status()["rows"])
        self.post(f"/api/lists/{self.slug}/scratch/fill", status=202)
        self.wait()
        self.assertEqual(len(self.status()["rows"]), before)

    def test_refusals(self) -> None:
        plain = self.post("/api/lists", {"name": "Plain"})["list"]["slug"]
        self.post(f"/api/lists/{plain}/scratch", {"urls": [DOI_A]}, status=409)
        self.post(f"/api/lists/{plain}/scratch/promote", {"keys": [DOI_A]}, status=409)
        self.post(f"/api/lists/{plain}/scratch/fill", status=409)
        self.post(f"/api/lists/{self.slug}/scratch/promote", {}, status=400)
        self.post("/api/lists", {"name": "Bad", "kind": "scratch", "from": plain}, status=400)


if __name__ == "__main__":
    unittest.main()
