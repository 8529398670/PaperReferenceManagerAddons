"""A query shaped like an in-text citation finds the paper it cites."""
from __future__ import annotations

import unittest

from app.search import query as q


class CiteQueryTest(unittest.TestCase):
    def test_reads_citations(self) -> None:
        self.assertEqual(q.cite_query("levy 2026"), (["levy"], 2026))
        self.assertEqual(q.cite_query("Levy et al., 2026"), (["levy"], 2026))
        self.assertEqual(q.cite_query("(Levy & Cohen, 2026)"), (["levy", "cohen"], 2026))

    def test_leaves_other_queries(self) -> None:
        for text in ['"levy 2026"', "levy OR 2026", "levy -2026", "2026", "levy 2025 2026", "a b c d 2026"]:
            self.assertIsNone(q.cite_query(text), text)

    def test_prefers_first_author(self) -> None:
        self.assertGreater(q.cite_score(["levy"], ["levy", "cohen"]), q.cite_score(["cohen"], ["levy", "cohen"]))
        self.assertGreater(q.cite_score(["cohen"], ["levy", "cohen"]), 0)
        self.assertEqual(q.cite_score(["levy"], ["cohen"]), 0)
        self.assertEqual(q.cite_score(["levy", "cohen"], ["levy", "smith"]), 0)
        self.assertGreater(q.cite_score(["vander"], ["vanderbilt"]), 0)


if __name__ == "__main__":
    unittest.main()
