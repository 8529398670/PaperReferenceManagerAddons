"""What a PDF says about itself: a DOI, an arXiv id, a title. Enough to look
the paper up (resolve.py) when someone drops the file on the Import screen.

Read with pypdfium2, the worker's PDF library: the document's Info title and
the text of its first pages, where publishers print the DOI. Only those
pages are read, so a 600-page thesis costs what a letter does.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.extras.logcheck import doi_in

PAGES = 2
MAX_TEXT = 40_000
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>{}]+)", re.IGNORECASE)
ARXIV_RE = re.compile(r"arXiv:\s*(\d{4}\.\d{4,5}|[a-z][a-z.\-]+/\d{7})(?:v\d+)?", re.IGNORECASE)
# Info titles that are a file name or a tool's, not the paper's.
JUNK_TITLE = re.compile(r"(?i)^(untitled|microsoft word|title|document\d*|\S+\.(?:docx?|pdf|tex|dvi))\b|^[\w\-. ]{0,6}$")


class PdfError(Exception):
    """Not a PDF that can be read."""


def _clean_doi(raw: str) -> str:
    raw = raw.rstrip(".,;:)]}")
    return doi_in(raw) or ""


def from_text(text: str) -> dict[str, str]:
    """The first DOI and arXiv id in text."""
    doi = ""
    for match in DOI_RE.finditer(text):
        doi = _clean_doi(match.group(1))
        if doi:
            break
    arxiv = ARXIV_RE.search(text)
    return {"doi": doi, "arxiv": arxiv.group(1) if arxiv else ""}


def read(path: Path) -> dict[str, Any]:
    """{doi, arxiv, title, pages}. PdfError when it will not open."""
    try:
        import pypdfium2 as pdfium
    except ImportError as error:  # pragma: no cover - a server without it
        raise PdfError("this server cannot read PDFs: pypdfium2 is not installed") from error
    try:
        document = pdfium.PdfDocument(str(path))
    except Exception as error:  # noqa: BLE001 - pdfium says little that helps
        raise PdfError("that file is not a PDF that can be read") from error
    try:
        try:
            info = document.get_metadata_dict(skip_empty=True)
        except Exception:  # noqa: BLE001
            info = {}
        title = " ".join(str(info.get("Title") or "").split())
        if JUNK_TITLE.search(title):
            title = ""
        parts: list[str] = [str(info.get("Subject") or ""), str(info.get("Keywords") or "")]
        for index in range(min(PAGES, len(document))):
            page = document[index]
            try:
                textpage = page.get_textpage()
                parts.append(textpage.get_text_bounded())
                textpage.close()
            except Exception:  # noqa: BLE001 - an image-only page has no text
                pass
            finally:
                page.close()
        text = "\n".join(parts)[:MAX_TEXT]
        found = from_text(text)
        return {"doi": found["doi"], "arxiv": found["arxiv"], "title": title[:500], "pages": len(document)}
    finally:
        document.close()
