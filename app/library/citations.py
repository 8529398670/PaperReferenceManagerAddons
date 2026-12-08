"""A library's papers as CSL JSON, BibTeX or RIS, for tools other than
Zotero (Mendeley imports BibTeX and RIS).

Details only, and no files (the Zotero RDF .zip carries those, see
app/library/transfer.py); RIS also carries each paper's notes, as N1 lines. CSL JSON follows Zotero's own mapping from its
schema (zotero_schema.json "csl"): the CSL type for each item type, the CSL
variable for each base field, and the CSL role for each creator type. BibTeX
covers the entry types and fields reference managers and LaTeX use.

Each entry's id is the paper's PRMA key (its DOI, else nodoi-zotero-<key>),
the key lists and citations use; BibTeX keys are author + year + first title
word, as Zotero makes them.
"""
from __future__ import annotations

import html
import re
import unicodedata
from typing import Any

from app.library.zotero import normalize_doi, synthetic_key
from app.library.zotero_rdf import fields_of, schema

_DATE_RE = re.compile(r"^(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?")
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def prma_key(zkey: str, data: dict[str, Any]) -> str:
    """The paper's key in PRMA: the same rule as the catalogue."""
    return normalize_doi(data.get("DOI")) or synthetic_key(zkey)


def papers(items: dict[str, dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """The papers among a library's items: no attachments, notes or
    children, in a stable order."""
    return sorted(((k, d) for k, d in items.items()
                   if not d.get("parentItem") and d.get("itemType") not in ("attachment", "note", "annotation")
                   and not d.get("deleted")), key=lambda pair: (str(pair[1].get("title") or "").lower(), pair[0]))


def _base_fields(data: dict[str, Any]) -> dict[str, str]:
    """{base field: value}: "repository" on a preprint is "publisher"."""
    kind = str(data.get("itemType") or "")
    fields = fields_of(kind)
    out: dict[str, str] = {}
    for name, value in data.items():
        if name not in fields or not isinstance(value, (str, int, float)) or isinstance(value, bool) or not str(value).strip():
            continue
        out[fields[name] or name] = str(value).strip()
    return out


def _date_parts(text: str) -> dict[str, Any]:
    match = _DATE_RE.match(text.strip())
    if not match:
        return {"raw": text}
    parts = [int(p) for p in match.groups() if p]
    return {"date-parts": [parts]}


def to_csl(items: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    csl = schema()["csl"]
    type_of = {zt: ct for ct, zts in csl["types"].items() for zt in zts}
    text_var: dict[str, str] = {}
    for var, bases in csl["fields"]["text"].items():
        for base in bases:
            text_var.setdefault(base, var)
    date_var = {base: var for var, base in csl["fields"]["date"].items()}
    roles = csl["names"]
    out: list[dict[str, Any]] = []
    for zkey, data in items:
        entry: dict[str, Any] = {"id": prma_key(zkey, data), "type": type_of.get(str(data.get("itemType") or ""), "document")}
        for base, value in _base_fields(data).items():
            if base in date_var:
                entry[date_var[base]] = _date_parts(value)
            elif base in text_var and text_var[base] not in entry:
                entry[text_var[base]] = value
        for creator in data.get("creators") or []:
            if not isinstance(creator, dict):
                continue
            role = roles.get(str(creator.get("creatorType") or "author"))
            if not role:
                continue
            if creator.get("lastName") or creator.get("firstName"):
                name = {"family": str(creator.get("lastName") or ""), "given": str(creator.get("firstName") or "")}
            else:
                name = {"literal": str(creator.get("name") or "")}
            entry.setdefault(role, []).append({k: v for k, v in name.items() if v})
        if data.get("tags"):
            entry["keyword"] = ", ".join(str(t.get("tag")) for t in data["tags"] if isinstance(t, dict) and t.get("tag"))
        out.append(entry)
    return out


# -- BibTeX -------------------------------------------------------------------

_BIB_TYPES = {
    "journalArticle": "article", "magazineArticle": "article", "newspaperArticle": "article",
    "book": "book", "bookSection": "incollection", "conferencePaper": "inproceedings",
    "report": "techreport", "manuscript": "unpublished", "encyclopediaArticle": "incollection",
    "dictionaryEntry": "incollection", "computerProgram": "software", "dataset": "dataset",
}
_SPECIAL = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
            "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
_STOP = {"a", "an", "the", "of", "on", "in", "for", "and", "to", "with", "from", "at", "by"}


def _escape(text: str) -> str:
    return "".join(_SPECIAL.get(ch, ch) for ch in text.replace("\r", "").replace("\n", " "))


def _ascii(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower())


def _names(data: dict[str, Any], kinds: tuple[str, ...]) -> str:
    names = []
    for creator in data.get("creators") or []:
        if not isinstance(creator, dict) or creator.get("creatorType") not in kinds:
            continue
        if creator.get("lastName") or creator.get("firstName"):
            names.append(", ".join(_escape(p) for p in (str(creator.get("lastName") or ""), str(creator.get("firstName") or "")) if p))
        elif creator.get("name"):
            names.append("{" + _escape(str(creator["name"])) + "}")
    return " and ".join(names)


def _cite_key(data: dict[str, Any], taken: set[str]) -> str:
    creators = [c for c in data.get("creators") or [] if isinstance(c, dict)]
    author = _ascii(str((creators[0].get("lastName") or creators[0].get("name") or "")) if creators else "") or "anon"
    match = _DATE_RE.match(str(data.get("date") or data.get("issueDate") or ""))
    year = match.group(1) if match else ""
    words = [_ascii(w) for w in str(data.get("title") or "").split()]
    word = next((w for w in words if w and w not in _STOP), "")
    base = f"{author}{year}{word}"[:60] or "item"
    key, n = base, 0
    while key in taken:
        n += 1
        key = base + (chr(ord("a") + n - 1) if n <= 26 else str(n))
    taken.add(key)
    return key


def to_bibtex(items: list[tuple[str, dict[str, Any]]]) -> str:
    taken: set[str] = set()
    entries: list[str] = []
    for zkey, data in items:
        kind = str(data.get("itemType") or "")
        base = _base_fields(data)
        entry_type = _BIB_TYPES.get(kind, "misc")
        if kind == "thesis":
            entry_type = "mastersthesis" if "master" in str(data.get("thesisType") or "").lower() else "phdthesis"
        fields: list[tuple[str, str]] = []

        def add(name: str, value: str, raw: bool = False) -> None:
            if value:
                fields.append((name, value if raw else _escape(value)))

        add("title", "{" + _escape(base.get("title", "")) + "}" if base.get("title") else "", raw=True)
        add("author", _names(data, ("author", "inventor", "programmer", "artist", "director", "podcaster", "presenter")), raw=True)
        add("editor", _names(data, ("editor", "seriesEditor")), raw=True)
        container = base.get("publicationTitle", "")
        if entry_type == "article":
            add("journal", container)
        elif container:
            add("booktitle", container)
        add("shortjournal", base.get("journalAbbreviation", ""))
        match = _DATE_RE.match(base.get("date", ""))
        if match:
            add("year", match.group(1))
            if match.group(2) and 1 <= int(match.group(2)) <= 12:
                fields.append(("month", _MONTHS[int(match.group(2)) - 1]))
        add("volume", base.get("volume", ""))
        archive_id = str(data.get("archiveID") or "")
        if not archive_id.lower().startswith("arxiv:"):
            add("number", base.get("issue", "") or base.get("number", ""))
        add("pages", re.sub(r"\s*[-–—]+\s*", "--", base.get("pages", "")))
        publisher = base.get("publisher", "")
        if entry_type in ("phdthesis", "mastersthesis"):
            add("school", publisher)
        elif entry_type == "techreport":
            add("institution", publisher)
        else:
            add("publisher", publisher)
        add("address", base.get("place", ""))
        add("edition", base.get("edition", ""))
        add("series", base.get("series", ""))
        add("doi", normalize_doi(data.get("DOI")) or "", raw=True)
        add("isbn", base.get("ISBN", ""))
        add("issn", base.get("ISSN", ""))
        if archive_id.lower().startswith("arxiv:"):
            add("eprint", archive_id[6:])
            fields.append(("archiveprefix", "arXiv"))
        add("url", base.get("url", "").replace("{", "%7B").replace("}", "%7D"), raw=True)
        if base.get("accessDate"):
            add("urldate", base["accessDate"][:10])
        add("abstract", base.get("abstractNote", ""))
        add("keywords", ", ".join(str(t.get("tag")) for t in data.get("tags") or [] if isinstance(t, dict) and t.get("tag")))
        add("language", base.get("language", ""))
        key = _cite_key(data, taken)
        body = ",\n".join(f"  {name} = {{{value}}}" for name, value in fields)
        entries.append(f"@{entry_type}{{{key},\n{body}\n}}" if body else f"@{entry_type}{{{key}}}")
    return "\n\n".join(entries) + ("\n" if entries else "")


# -- RIS ----------------------------------------------------------------------

_RIS_TYPES = {
    "journalArticle": "JOUR", "preprint": "JOUR", "magazineArticle": "MGZN", "newspaperArticle": "NEWS",
    "book": "BOOK", "bookSection": "CHAP", "conferencePaper": "CONF", "thesis": "THES", "report": "RPRT",
    "webpage": "ELEC", "blogPost": "BLOG", "forumPost": "ELEC", "patent": "PAT", "computerProgram": "COMP",
    "dataset": "DATA", "manuscript": "UNPB", "encyclopediaArticle": "ENCYC", "dictionaryEntry": "DICT",
    "case": "CASE", "statute": "STAT", "bill": "BILL", "hearing": "HEAR", "map": "MAP",
    "audioRecording": "SOUND", "podcast": "SOUND", "videoRecording": "VIDEO", "film": "MPCT", "artwork": "ART",
    "letter": "PCOMM", "email": "ICOMM", "presentation": "SLIDE", "standard": "STAND",
}
_EDITORS = ("editor", "seriesEditor")


def note_text(note_html: str) -> str:
    """A note's HTML as plain text, its paragraphs on their own lines."""
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", note_html)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def _ris_date(text: str) -> str:
    match = _DATE_RE.match(text.strip())
    if not match:
        return ""
    year, month, day = match.groups()
    return f"{year}/{int(month):02d}/{int(day):02d}/" if day else (f"{year}/{int(month):02d}//" if month else f"{year}///")


def to_ris(items: list[tuple[str, dict[str, Any]]], notes: dict[str, list[str]] | None = None) -> str:
    """RIS, which Mendeley, EndNote and most reference managers import.
    notes: paper key -> its notes' HTML, written as N1 lines."""
    records: list[str] = []
    for zkey, data in items:
        kind = str(data.get("itemType") or "")
        base = _base_fields(data)
        lines: list[tuple[str, str]] = [("TY", _RIS_TYPES.get(kind, "GEN"))]

        def add(tag: str, value: str) -> None:
            value = re.sub(r"\s+", " ", value).strip()
            if value:
                lines.append((tag, value))

        add("TI", base.get("title", ""))
        for creator in data.get("creators") or []:
            if not isinstance(creator, dict):
                continue
            if creator.get("lastName") or creator.get("firstName"):
                name = ", ".join(p for p in (str(creator.get("lastName") or ""), str(creator.get("firstName") or "")) if p)
            else:
                name = str(creator.get("name") or "")
            add("A2" if creator.get("creatorType") in _EDITORS else "AU", name)
        container, series = base.get("publicationTitle", ""), base.get("series", "")
        if kind == "book" and not container:
            container, series = series, ""
        add("T2", container)
        if kind in ("journalArticle", "magazineArticle", "newspaperArticle"):
            add("JO", container)
        add("J2", base.get("journalAbbreviation", ""))
        add("T3", series)
        match = _DATE_RE.match(base.get("date", ""))
        if match:
            add("PY", match.group(1))
            add("DA", _ris_date(base["date"]))
        add("VL", base.get("volume", ""))
        add("IS", base.get("issue", "") or base.get("number", ""))
        pages = re.split(r"\s*[-–—]+\s*", base.get("pages", ""), maxsplit=1)
        add("SP", pages[0])
        if len(pages) > 1:
            add("EP", pages[1])
        add("PB", base.get("publisher", ""))
        add("CY", base.get("place", ""))
        add("ET", base.get("edition", ""))
        add("SN", base.get("ISBN", "") or base.get("ISSN", ""))
        add("DO", normalize_doi(data.get("DOI")) or "")
        add("UR", base.get("url", ""))
        if base.get("accessDate"):
            add("Y2", _ris_date(base["accessDate"]))
        add("AB", base.get("abstractNote", ""))
        for tag in data.get("tags") or []:
            if isinstance(tag, dict):
                add("KW", str(tag.get("tag") or ""))
        add("LA", base.get("language", ""))
        if kind == "thesis":
            add("M3", base.get("type", ""))
        for note in (notes or {}).get(zkey, []):
            add("N1", note_text(note))
        lines.append(("ER", ""))
        records.append("\r\n".join(f"{tag}  - {value}".rstrip() if tag == "ER" else f"{tag}  - {value}" for tag, value in lines))
    return "\r\n\r\n".join(records) + ("\r\n" if records else "")
