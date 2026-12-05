"""GET /api/paper/text: Markdown as plain text by default, and format=html as a
reading view. The paper is the Zotero fixture's first; its sections are
written the way the methods stage does."""
from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from app.tests.zotero_fixture import sample

try:
    from app.tests.route_support import RoutesTestCase
except unittest.SkipTest:  # pragma: no cover -- no httpx2
    RoutesTestCase = None  # type: ignore[assignment,misc]

if RoutesTestCase is not None:

    class PaperReaderTest(RoutesTestCase):
        def setUp(self) -> None:
            directory = tempfile.TemporaryDirectory()
            self.addCleanup(directory.cleanup)
            self.root = Path(directory.name)
            self.zotero = sample(self.root / "Zotero")
            super().setUp()
            self.set_config(library=replace(self.cfg.library, source="local", zotero_dir=self.root / "Zotero", index_path=self.root / "cache" / "search.db"))
            from app.library.service import LibraryService

            self.app.state.library.close()
            library = LibraryService(self.holder.get())
            self.addCleanup(library.close)
            library.catalogue.sync()
            self.app.state.library = library
            paper = library.catalogue.all()[0]
            self.key, self.title = paper.key, paper.record["title"]
            self.headers = {"Authorization": f"Bearer {self.user_key}"}
            self.app.state.content.files.write(self.key, "sections.json", {"sections": [
                {"key": "intro", "heading": "Introduction", "text": "First line\nsame paragraph.\n\nSecond paragraph."},
                {"key": "methods", "heading": "", "text": "We did <script>alert(1)</script> things."},
                {"key": "results", "heading": "Results", "text": "   "},
            ]})

        def get(self, query: str):
            return self.client.get(f"/api/paper/text?key={self.key}{query}", headers=self.headers)

        def test_markdown_stays_plain_text(self) -> None:
            for query in ("", "&format=md", "&part=md&format=md"):
                response = self.get(query)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertTrue(response.headers["content-type"].startswith("text/plain"))
                self.assertEqual(
                    response.text,
                    f"# {self.title}\n\n## Introduction\n\nFirst line\nsame paragraph.\n\nSecond paragraph.\n\nWe did <script>alert(1)</script> things.\n",
                )
                self.assertIn("inline", response.headers["content-disposition"])

        def test_html_reading_view(self) -> None:
            response = self.get("&format=html")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertTrue(response.headers["content-type"].startswith("text/html"))
            self.assertNotIn("content-disposition", response.headers)
            page = response.text
            self.assertIn("<h2>Introduction</h2>", page)
            self.assertIn("<h2>Methods</h2>", page)  # no heading: labelled from its key
            self.assertNotIn("Results", page.split("<article")[1])  # an empty section is left out
            self.assertIn('href="#s-1"', page)
            self.assertIn("<p>First line same paragraph.</p>", page)
            self.assertIn("<p>Second paragraph.</p>", page)
            self.assertIn("/css/reader.css", page)
            self.assertIn("Methods only", page)
            self.assertIn("format=md", page)

        def test_html_escapes_the_paper(self) -> None:
            page = self.get("&format=html").text
            self.assertNotIn("<script>alert(1)</script>", page)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)

        def test_html_methods_only(self) -> None:
            response = self.get("&part=methods&format=html")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertIn("Whole text", response.text)
            self.assertNotIn("Introduction", response.text)
            self.assertIn("<h2>Methods</h2>", response.text)

        def test_errors(self) -> None:
            self.assertEqual(self.get("&format=pdf").status_code, 400)
            self.assertEqual(self.client.get("/api/paper/text?key=nope&format=html", headers=self.headers).status_code, 404)
            self.app.state.content.files.write(self.key, "sections.json", {"sections": []})
            self.assertEqual(self.get("&format=html").status_code, 404)


if __name__ == "__main__":
    unittest.main()
