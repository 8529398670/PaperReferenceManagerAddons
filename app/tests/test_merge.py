"""Papers saved twice (app/library/merge.py): a save of a paper the library
has goes to the paper already there, and papers picked on the Lists screen
merge into one."""
from __future__ import annotations

from typing import Any

from app.library import ingest, merge
from app.tests.test_ingest import IngestCase, paper, pdf

LONG = "Learning Shared BOLD Trajectories for Cross-Subject Visual Brain Decoding"


def webpage(key: str, title: str, url: str = "") -> dict[str, Any]:
    return {"key": key, "data": {"key": key, "itemType": "webpage", "title": title, "url": url}}


class SameAsTest(IngestCase):
    def test_title_variants_cut_site_tails(self) -> None:
        found = merge.title_variants(LONG.replace("-", "‐") + " - Wu - 2026 - Annals of the New York Academy of Sciences - Wiley Online Library")
        self.assertIn("learning shared bold trajectories for cross subject visual brain decoding", found)
        self.assertEqual(merge.title_variants("Short - Nature"), [])

    def test_doi_from_a_proxied_url(self) -> None:
        url = "https://nyaspubs-onlinelibrary-wiley-com.ezproxy.libraries.wright.edu/doi/10.1111/nyas.70454"
        self.assertEqual(merge.doi_of({"url": url}), "10.1111/nyas.70454")
        self.assertEqual(merge.doi_of({"extra": "PMID: 1\nDOI: 10.1234/ABC"}), "10.1234/abc")


class RedirectTest(IngestCase):
    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(self.connect(self.user_cookie)[0], 200)
        self.sync_user()
        status, body = self.send(self.mine, [paper(title=LONG)])
        self.assertEqual((status, body["stored"]), (200, 1), body)
        self.sync_user()
        self.remote.posts.clear()

    def item_posts(self) -> list[dict[str, Any]]:
        return [entry for path, body in self.remote.posts if path == ingest.ITEMS_PATH for entry in body["items"]]

    def test_a_web_page_with_the_doi_in_its_url_goes_to_the_paper(self) -> None:
        page = webpage("WEBPAGE1", "Whatever - Wiley Online Library", "https://onlinelibrary-wiley-com.ezproxy.uni.edu/doi/10.1000/new.1")
        status, body = self.send(self.mine, [page])
        self.assertEqual((status, body["stored"], body["failed"]), (200, 1, 0), body)
        self.assertEqual(self.item_posts(), [])
        # Its attachment, sent in a later request as the extension does.
        status, body = self.send(self.mine, [pdf("WEBATT01", "WEBPAGE1")])
        self.assertEqual(status, 200, body)
        (sent,) = self.item_posts()
        self.assertEqual((sent["item_key"], sent["data"]["parentItem"]), ("WEBATT01", "NEWPAPR1"))

    def test_the_same_title_with_a_site_tail(self) -> None:
        page = webpage("WEBPAGE2", LONG.replace("-", "‐") + " - Wu - 2026 - Annals - Wiley Online Library")
        status, body = self.send(self.mine, [page, pdf("WEBATT02", "WEBPAGE2")])
        self.assertEqual(status, 200, body)
        (sent,) = self.item_posts()
        self.assertEqual((sent["item_key"], sent["data"]["parentItem"]), ("WEBATT02", "NEWPAPR1"))

    def test_the_same_paper_saved_again_brings_its_pdf(self) -> None:
        again = paper("AGAIN001", title=LONG)
        status, body = self.send(self.mine, [again, pdf("AGAINPDF", "AGAIN001")])
        self.assertEqual(status, 200, body)
        self.assertEqual([(e["item_key"], e["data"].get("parentItem")) for e in self.item_posts()], [("AGAINPDF", "NEWPAPR1")])

    def test_a_different_doi_is_a_different_paper(self) -> None:
        other = paper("OTHER001", title=LONG, DOI="10.1000/other.2")
        self.send(self.mine, [other])
        self.assertEqual([e["item_key"] for e in self.item_posts()], ["OTHER001"])


class MergeRouteTest(IngestCase):
    def test_merge_moves_children_and_trashes_the_copy(self) -> None:
        self.assertEqual(self.connect(self.user_cookie)[0], 200)
        self.sync_user()
        # Saved before the real paper existed, so stored as it came.
        page = webpage("WEBPAGE3", LONG + " - Wiley Online Library")
        self.assertEqual(self.send(self.mine, [page, pdf("WEBATT03", "WEBPAGE3")])[0], 200)
        self.assertEqual(self.send(self.mine, [paper(title=LONG, abstractNote="")])[0], 200)
        self.sync_user()
        _, mine = self.call("GET", "/api/papers", cookie=self.user_cookie)
        keys = {p["zkey"]: p["key"] for p in mine["papers"]}
        self.assertIn("WEBPAGE3", keys)
        self.remote.posts.clear()
        status, body = self.call("POST", "/api/library/merge", key=self.mine, body={"keys": [keys["WEBPAGE3"], keys["NEWPAPR1"]]})
        self.assertEqual(status, 200, body)
        self.assertEqual((body["kept"], body["merged"], body["moved"]), (keys["NEWPAPR1"], [keys["WEBPAGE3"]], 1))
        moved = [e for path, b in self.remote.posts if path == ingest.ITEMS_PATH for e in b["items"] if e["item_key"] == "WEBATT03"]
        self.assertEqual(moved[0]["data"]["parentItem"], "NEWPAPR1")
        _, trash = self.call("GET", "/api/library/trash", key=self.mine)
        self.assertEqual([p["key"] for p in trash["papers"]], [keys["WEBPAGE3"]])

    def test_one_paper_is_not_a_merge(self) -> None:
        self.assertEqual(self.connect(self.user_cookie)[0], 200)
        self.sync_user()
        self.send(self.mine, [paper()])
        self.sync_user()
        status, body = self.call("POST", "/api/library/merge", key=self.mine, body={"keys": ["10.1000/new.1"]})
        self.assertEqual(status, 400, body)
