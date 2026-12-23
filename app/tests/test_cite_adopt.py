"""Citations written as text, found and matched so the add-ins' Refresh can
make them managed: author-date by first author and year, numbers by a pasted
reference list or the document's own numbering, and nothing changed that the
resolver is not sure of. Then the route."""
from __future__ import annotations

import unittest
from typing import Any

from app.boards import adopt
from app.tests.test_cite_document import WOOLRICH
from app.tests.test_lists_routes import LibraryCase


def paper(key: str, title: str, lasts: list[str], year: int, doi: str = "") -> dict[str, Any]:
    return {
        "key": key, "zkey": "Z" + key, "type": "journalArticle", "title": title, "year": year, "doi": doi,
        "creators": [{"type": "author", "first": "Jo", "last": last} for last in lasts],
        "authors": [f"Jo {last}" for last in lasts],
    }


LIBRARY = [
    paper("SMITH20", "Alpha study", ["Smith"], 2020),
    paper("SMITHDOE19", "Joint work", ["Smith", "Doe"], 2019),
    paper("SMITHETAL18", "Big team", ["Smith", "Kim", "Lee"], 2018),
    paper("LEE21A", "Lee one", ["Lee"], 2021),
    paper("LEE21B", "Lee two", ["Lee"], 2021),
    paper("BERG17", "Dutch", ["van der Berg"], 2017),
    paper("DOIPAPER", "Prewhitening revisited", ["Woolrich"], 2001, doi="10.1016/nimg.2001.0931"),
]
BY_KEY = {r["key"]: r for r in LIBRARY}


def match(doi: str, title: str) -> dict[str, Any] | None:
    for record in LIBRARY:
        if (doi and record["doi"] == doi) or (title and record["title"].lower() == title.lower()):
            return record
    return None


def run(texts: list[str], style: str = "apa", clusters: list[list[str]] | None = None, sup: dict[int, list[list[int]]] | None = None, ignore: list[str] = ()) -> dict[str, Any]:
    paragraphs = [{"id": i, "text": t, "sup": (sup or {}).get(i, [])} for i, t in enumerate(texts)]
    clusters = clusters or []
    records = {k: BY_KEY.get(k) for c in clusters for k in c}
    return adopt.adopt(paragraphs, style_id=style, doc_clusters=clusters, doc_records=records, index=adopt.AuthorIndex(LIBRARY), match=match, ignore=ignore)


def by_text(out: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f["text"]: f for f in out["found"]}


class ReadTest(unittest.TestCase):
    def test_author_date_shapes(self) -> None:
        self.assertEqual(adopt.read_author_date("Smith et al., 2020")[0], {"surnames": ["smith"], "etal": True, "year": 2020, "suffix": ""})
        self.assertEqual(adopt.read_author_date("Smith & Doe, 2019")[0]["surnames"], ["smith", "doe"])
        self.assertEqual(adopt.read_author_date("Kim, Lee, and Park 2019")[0]["surnames"], ["kim", "lee", "park"])
        self.assertEqual([i["suffix"] for i in adopt.read_author_date("Lee, 2021a, 2021b")], ["a", "b"])
        self.assertIsNone(adopt.read_author_date("Smith, n.d.")[0]["year"])
        self.assertEqual(adopt.read_author_date("see van der Berg, 2017, p. 4")[0]["surnames"], ["van der berg"])
        for not_one in ("January, 2020", "Figure 2, 2020", "2020", "n = 2020", "Smith", "shown in 2020"):
            self.assertIsNone(adopt.read_author_date(not_one), not_one)

    def test_numbers(self) -> None:
        self.assertEqual(adopt.read_numbers("1, 4-6", 999), [1, 4, 5, 6])
        self.assertEqual(adopt.read_numbers("2–3", 999), [2, 3])
        for not_one in ("0", "2020", "5-3", "1-200"):
            self.assertIsNone(adopt.read_numbers(not_one, 999), not_one)


class AdoptTest(unittest.TestCase):
    def test_author_date_sure_unsure_and_none(self) -> None:
        out = by_text(run(["As shown (Smith, 2020; Smith & Doe, 2019) and (Smith et al., 2018).", "Twice (Lee, 2021). Unknown (Nobody, 1999)."]))
        sure = out["(Smith, 2020; Smith & Doe, 2019)"]
        self.assertEqual((sure["status"], sure["keys"], sure["paragraph"]), ("sure", ["ZSMITH20", "ZSMITHDOE19"], 0))
        self.assertEqual(out["(Smith et al., 2018)"]["keys"], ["ZSMITHETAL18"])
        lee = out["(Lee, 2021)"]
        self.assertEqual(lee["status"], "unsure")
        self.assertEqual([c["name"] for c in lee["items"][0]["candidates"]], ["ZLEE21A", "ZLEE21B"])
        self.assertNotIn("keys", lee)
        self.assertEqual(out["(Nobody, 1999)"]["status"], "none")
        text = "As shown (Smith, 2020; Smith & Doe, 2019) and (Smith et al., 2018)."
        self.assertEqual(text[sure["start"]:sure["end"]], sure["text"])

    def test_wrong_author_count_is_only_a_guess(self) -> None:
        # Smith 2019 has two authors: "(Smith, 2019)" may be it, but ask.
        found = by_text(run(["(Smith, 2019)"]))["(Smith, 2019)"]
        self.assertEqual((found["status"], found["items"][0]["candidates"][0]["name"]), ("unsure", "ZSMITHDOE19"))
        self.assertEqual(by_text(run(["(Berg, 2017)"]))["(Berg, 2017)"]["keys"], ["ZBERG17"])

    def test_the_documents_own_citations_settle_suffixes_and_numbers(self) -> None:
        # Managed in the document: LEE21B cited first, so it is 2020a in APA.
        out = by_text(run(["Managed: " + " " * 14, "Copied (Lee, 2021a) and (Lee, 2021b)."], clusters=[["LEE21B"], ["LEE21A"]]))
        self.assertEqual(out["(Lee, 2021a)"]["keys"], ["ZLEE21B"])
        self.assertEqual(out["(Lee, 2021b)"]["keys"], ["ZLEE21A"])
        out = by_text(run(["Copied [2] and [1, 2] and [9]."], style="ieee", clusters=[["SMITH20"], ["BERG17"]]))
        self.assertEqual(out["[2]"]["keys"], ["ZBERG17"])
        self.assertEqual(out["[1, 2]"]["keys"], ["ZSMITH20", "ZBERG17"])
        self.assertEqual(out["[9]"]["status"], "none")

    def test_numbers_resolve_against_a_pasted_reference_list(self) -> None:
        texts = [
            "Prior work [2] and [1-2] and [3].",
            "References",
            "1. Smith J. Alpha study. Nature. 2020;1:2.",
            "2. Woolrich M. Something else. NeuroImage. 2001;14:1370. doi:10.1016/nimg.2001.0931",
            "3. Stranger A. Not in the library. J X. 2010;1:1.",
        ]
        out = run(texts, style="apa")
        found = by_text(out)
        self.assertEqual(found["[2]"]["keys"], ["ZDOIPAPER"])
        self.assertEqual(found["[1-2]"]["keys"], ["ZSMITH20", "ZDOIPAPER"])
        self.assertEqual(found["[3]"]["status"], "none")
        self.assertIn("Stranger", found["[3]"]["items"][0]["hint"])
        self.assertEqual(out["reflist"], {"paragraphs": [2, 3, 4], "total": 3, "matched": 2})
        # The reference list's own "(2020)"s are not citations.
        self.assertEqual(set(found), {"[2]", "[1-2]", "[3]"})

    def test_superscripts_and_false_positives(self) -> None:
        text = "Brain¹ area 10 m2 and https://x.org/a[1] and [2020] and (January, 2020)."
        sup = {0: [[5, 6], [16, 17]]}
        out = run([text.replace("¹", "1")], style="nature", clusters=[["SMITH20"]], sup=sup)
        found = by_text(out)
        self.assertEqual(list(found), ["1"])
        self.assertEqual((found["1"]["start"], found["1"]["keys"]), (5, ["ZSMITH20"]))
        # Without a numeric style, list or numbering, a bare number is not a citation.
        self.assertEqual(run(["Item [2] here."])["found"], [])

    def test_masked_managed_text_and_ignored_text(self) -> None:
        self.assertEqual(run(["Already managed " + " " * 13 + "."])["found"], [])
        out = run(["(Lee, 2021) and (Smith, 2020)"], ignore=["(Lee, 2021)", "(Smith, 2020)"])
        # Ignoring only hides what would be asked about; a sure match is still adopted.
        self.assertEqual([f["text"] for f in out["found"]], ["(Smith, 2020)"])

    def test_narrative_citations_are_left_alone(self) -> None:
        self.assertEqual(run(["Smith (2020) showed it."])["found"], [])

    def test_probe(self) -> None:
        self.assertEqual(adopt.probe("apa"), "author")
        self.assertEqual(adopt.probe("ieee"), "bracket")
        self.assertEqual(adopt.probe("vancouver"), "paren")
        self.assertEqual(adopt.probe("nature"), "sup")
        self.assertEqual(adopt.probe("chicago-fullnote-bibliography"), "note")


class CiteAdoptRouteTest(LibraryCase):
    def setUp(self) -> None:
        super().setUp()
        self.read_server()

    def test_route(self) -> None:
        self.assertEqual(self.call("POST", "/api/cite/adopt", body={"paragraphs": []})[0], 401)
        status, recent = self.call("GET", "/api/papers/recent", key=self.user_key)
        woolrich = next(p for p in recent["papers"] if p["key"] == WOOLRICH)
        last = woolrich["authors"][0].split()[-1]
        text = f"Seen ({last}, {woolrich['year']}) and [1]."
        status, out = self.call("POST", "/api/cite/adopt", key=self.user_key, body={"style": "apa", "paragraphs": [{"id": "p1", "text": text}], "clusters": [[woolrich["zkey"]]]})
        self.assertEqual(status, 200, out)
        found = by_text(out)
        cite = found[f"({last}, {woolrich['year']})"]
        self.assertEqual((cite["paragraph"], cite["status"], cite["keys"]), ("p1", "sure", [woolrich["zkey"]]))
        self.assertEqual(out["format"], "author")
        self.assertIsNone(out["reflist"])

    def test_utf16_offsets(self) -> None:
        text = "\U0001F600 x [1] (Smith, 2099)"
        body = {"style": "ieee", "paragraphs": [{"id": 0, "text": text, "sup": []}], "clusters": [], "offsets": "utf16"}
        status, recent = self.call("GET", "/api/papers/recent", key=self.user_key)
        body["clusters"] = [[recent["papers"][0]["zkey"]]]
        status, out = self.call("POST", "/api/cite/adopt", key=self.user_key, body=body)
        self.assertEqual(status, 200, out)
        found = by_text(out)["[1]"]
        # JavaScript's "\ud83d\ude00 x [1]": the bracket starts at unit 5.
        self.assertEqual((found["start"], found["end"]), (5, 8))
        status, out = self.call("POST", "/api/cite/adopt", key=self.user_key, body={**body, "offsets": ""})
        self.assertEqual(by_text(out)["[1]"]["start"], 4)
        self.assertEqual(self.call("POST", "/api/cite/adopt", key=self.user_key, body={**body, "offsets": "utf8"})[0], 400)

    def test_bad_bodies(self) -> None:
        for body in ({"paragraphs": [{"text": 5}]}, {"paragraphs": ["x"]}, {"paragraphs": [{"text": "a", "sup": [[1]]}]},
                     {"paragraphs": [{"text": "a", "id": {"x": 1}}]}, {"paragraphs": [{"text": "a"}] * 20001},
                     {"paragraphs": [{"text": "a" * 1_000_001}, {"text": "a" * 1_000_000}]}):
            self.assertEqual(self.call("POST", "/api/cite/adopt", key=self.user_key, body=body)[0], 400)

    def test_cors_for_the_add_ins(self) -> None:
        ok = self.client.options("/api/cite/adopt", headers={"origin": "https://n-abc-script.googleusercontent.com", "access-control-request-method": "POST", "access-control-request-headers": "authorization, content-type"})
        self.assertEqual(ok.status_code, 204)


if __name__ == "__main__":
    unittest.main()
