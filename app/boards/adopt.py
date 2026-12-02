"""Citations written into a document as plain text, found and matched to the
library, so a citation add-in's Refresh can turn them into managed ones.

Two ways a document gets them:

  pasted from elsewhere   "(Smith et al., 2020)", "(Lee, 2021a; Kim, 2018)",
                          "[3]", "[1-3]", a superscript 2 -- typed, or copied
                          out of a PDF or another document;
  a managed citation      copied into another document (or another text box)
  that lost its marker    without the content control, named range or shape
                          tag that made it managed. What is left is its text.

The add-in sends the document's text, paragraph by paragraph, with the text of
its managed citations blanked out (spaces of the same length, so offsets hold
and nothing is found twice), plus its managed citations as clusters. This
module finds the citation-shaped spans and says, for each, which papers it
names:

  sure     every paper it cites matched exactly one library paper; the add-in
           wraps it as a managed citation on its own;
  unsure   some paper matched several; the add-in asks;
  none     some paper matched nothing; the add-in asks, with a search box.

A numbered citation means nothing without a list to look the number up in, so
numbers are resolved against a reference list pasted into the same document
(entries matched to the library by DOI or title, as the staging shelf does),
else against the document's own managed numbering. An author-date citation is
matched by its first author's surname and year (with the second author, or
"et al.", narrowing it), first against the document's own managed citations
(which settles 2020a / 2020b), then a pasted reference list, then the library.

A citation written into the sentence -- "Smith (2020) showed" -- is left
alone: a managed citation renders in the style's parenthetical form, which
would change the sentence.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from app.boards import cite, refparse
from app.search import query as q

# How many papers an unsure citation offers to pick from.
MAX_CANDIDATES = 5
# How many spans one call reports.
MAX_FOUND = 400
# A range "[1-40]" names at most this many papers.
MAX_RANGE = 50

_PARTICLE = r"(?:(?:van|von|de|der|den|da|del|della|di|du|le|la|dos|das|des|ten|ter|st\.)\s+)"
_NAME = _PARTICLE + r"*[A-ZÀ-ÞĀ-ſ][\w'’\-]+"
_YEAR = r"(?:1[6-9]\d\d|20\d\d)[a-z]?|n\.\s?d\."
_ITEM_RE = re.compile(
    r"^\s*(?:(?:see\s+also|see|e\.\s?g\.|i\.\s?e\.|cf\.|for\s+review\s+see)\s*,?\s+)?"
    r"(?P<authors>" + _NAME + r"(?:\s*,\s*" + _NAME + r")*(?:\s*,?\s*(?:&|and)\s+" + _NAME + r")?)"
    r"(?P<etal>\s+et\s+al\.?)?"
    r"\s*,?\s+(?P<years>(?:" + _YEAR + r")(?:\s*,\s*(?:" + _YEAR + r"))*)"
    r"(?:\s*,\s*(?:p|pp|ch|chap|sec|fig|table)\.?\s*[\w–\-]+)?\s*$"
)
_PAREN_RE = re.compile(r"\(([^()]{4,600})\)")
_BRACKET_RE = re.compile(r"\[(\s*\d{1,4}(?:\s*[-–—,]\s*\d{1,4})*\s*)\]")
_PAREN_NUM_RE = re.compile(r"\((\s*\d{1,3}(?:\s*[-–—,]\s*\d{1,3})*\s*)\)")
_SUP_NUM_RE = re.compile(r"^\s*\d{1,4}(?:\s*[-–—,]\s*\d{1,4})*\s*$")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_HEADING_RE = re.compile(
    r"^\s*(?:\d+\.?\s*)?(references|reference\s+list|bibliography|works\s+cited|literature\s+cited|literature|sources|cited\s+works)\s*:?\s*$",
    re.IGNORECASE,
)
_YEAR_SUFFIX_RE = re.compile(r"^(\d{4})([a-z]?)$")
# A number and a unit just before a superscript: "10 m" + "2" is m squared.
_UNIT_BEFORE_RE = re.compile(r"\d\s*[A-Za-z\u00B5]{1,3}$")
# Capitalised words that open a "(Word, 2020)" which is not a citation.
_NOT_SURNAMES = frozenset(q.fold(w) for w in (
    "January February March April May June July August September October November December "
    "Jan Feb Mar Apr Jun Jul Aug Sep Sept Oct Nov Dec Spring Summer Autumn Fall Winter "
    "Figure Fig Table Tables Figures Appendix Section Chapter Equation Eq See In Since From Until Before After "
    "Version Update Updated Accessed Retrieved Published Received Revised Copyright Est Founded Born Died Circa"
).split())


@dataclass
class Item:
    """One paper a citation names: what was written, and what it may be."""

    text: str
    names: list[str] = field(default_factory=list)
    loose: bool = False
    hint: str = ""


# -- reading a citation ---------------------------------------------------------


def _surnames(authors: str) -> list[str]:
    parts = re.split(r"\s*,\s*(?:&|and)\s+|\s*,\s*|\s+(?:&|and)\s+", authors.strip())
    return [q.fold(p) for p in parts if q.fold(p)]


def read_author_date(part: str) -> list[dict[str, Any]] | None:
    """'Smith & Doe, 2019, 2020a' -> one item per year:
    {surnames, etal, year (None for n.d.), suffix}. None if it is not one."""
    m = _ITEM_RE.match(part)
    if not m:
        return None
    surnames = _surnames(m.group("authors"))
    if not surnames or surnames[0] in _NOT_SURNAMES:
        return None
    out = []
    for raw in re.split(r"\s*,\s*", m.group("years")):
        ym = _YEAR_SUFFIX_RE.match(raw.strip())
        year, suffix = (int(ym.group(1)), ym.group(2)) if ym else (None, "")
        out.append({"surnames": surnames, "etal": bool(m.group("etal")), "year": year, "suffix": suffix})
    return out


def read_parenthetical(inner: str) -> list[dict[str, Any]] | None:
    """'Lee, 2021a; Kim et al., 2018' -> its items, or None if any part is not one."""
    items: list[dict[str, Any]] = []
    for part in inner.split(";"):
        found = read_author_date(part)
        if found is None:
            return None
        items.extend(found)
    return items or None


def read_numbers(inner: str, top: int) -> list[int] | None:
    """'1, 4-6' -> [1, 4, 5, 6]. None if it does not look like citation numbers
    (a year, a zero, a range running backwards, a number past `top`)."""
    out: list[int] = []
    for chunk in inner.split(","):
        bounds = [b for b in re.split(r"\s*[-–—]\s*", chunk.strip()) if b]
        if not bounds or len(bounds) > 2 or not all(b.isdigit() for b in bounds):
            return None
        lo, hi = int(bounds[0]), int(bounds[-1])
        if lo < 1 or hi < lo or hi > top or hi - lo >= MAX_RANGE:
            return None
        out.extend(range(lo, hi + 1))
    return out[:MAX_RANGE] or None


# -- what the document already says ---------------------------------------------


def probe(style_id: str) -> str:
    """How the style writes an in-text citation: "bracket" [1], "paren" (1),
    "sup" (superscript 1), "author" (Name, 2000) or "note"."""
    record = {"type": "journalArticle", "title": "Probe", "creators": [{"type": "author", "first": "A", "last": "Probeson"}], "year": 2000}
    out = cite.render_document(style_id, [["PROBE"]], {"PROBE": record})
    if out["note"]:
        return "note"
    html = out["clusters"][0]["html"] if out["clusters"] else ""
    text = out["clusters"][0]["text"] if out["clusters"] else ""
    if "Probeson" in text:
        return "author"
    if "<sup>" in html:
        return "sup"
    if text.startswith("["):
        return "bracket"
    if text.startswith("("):
        return "paren"
    return "author"


def paper_name(record: dict[str, Any]) -> str:
    """What the add-ins name a paper by: its Zotero key, else its PRMA key."""
    return str(record.get("zkey") or record.get("key") or "")


def _first_authors(record: dict[str, Any]) -> list[str]:
    creators = record.get("creators") or []
    for kind in ("author", "editor"):
        names = [q.fold(c.get("last") or cite._split_name(c.get("first") or "")[0]) for c in creators if c.get("type") == kind]
        names = [n for n in names if n]
        if names:
            return names
    return [q.fold(cite._split_name(a)[0]) for a in (record.get("authors") or []) if q.fold(a)]


def _year(record: dict[str, Any]) -> int | None:
    m = re.search(r"\d{4}", str(record.get("year") or record.get("date") or ""))
    return int(m.group(0)) if m else None


class AuthorIndex:
    """Library papers by (first author's folded surname, year)."""

    def __init__(self, records: Iterable[dict[str, Any]]) -> None:
        self.by: dict[tuple[str, int | None], list[tuple[dict[str, Any], list[str]]]] = {}
        for record in records:
            names = _first_authors(record)
            if names:
                self.by.setdefault((names[0], _year(record)), []).append((record, names))
                if " " in names[0]:
                    # "van der Berg" is also cited as "Berg".
                    self.by.setdefault((names[0].split()[-1], _year(record)), []).append((record, names))

    def find(self, item: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
        """The papers an author-date item may be, and whether only loosely
        (the author count or second author did not fit)."""
        first = item["surnames"][0]
        found = self.by.get((first, item["year"]), [])
        if not found and " " in first:
            # "van der Berg" written as "Berg".
            found = self.by.get((first.split()[-1], item["year"]), [])
        def fits(names: list[str]) -> bool:
            if len(item["surnames"]) > 1:
                return names[1:len(item["surnames"])] == item["surnames"][1:]
            if item["etal"]:
                return len(names) >= 2
            return len(names) == 1
        strict = [record for record, names in found if fits(names)]
        if strict:
            return strict, False
        return [record for record, _ in found], True


_index_lock = threading.Lock()
_index_cache: dict[Any, AuthorIndex] = {}


def author_index(token: Any, records: Callable[[], Iterable[dict[str, Any]]]) -> AuthorIndex:
    """The index for a library, rebuilt when `token` (its version) changes."""
    with _index_lock:
        index = _index_cache.get(token)
    if index is None:
        index = AuthorIndex(records())
        with _index_lock:
            if len(_index_cache) > 8:
                _index_cache.clear()
            _index_cache[token] = index
    return index


def document_names(style_id: str, clusters: list[list[str]], records: dict[str, dict[str, Any] | None]) -> tuple[dict[int, str], dict[tuple[str, int | None, str], str]]:
    """What the document's own managed citations call each paper: its number
    (numeric styles), and its (surname, year, suffix) (author-date styles), each
    mapped to the paper's name. Each cited paper is rendered once more on its
    own after the document's clusters, which changes neither numbers nor
    suffixes, so its text is what a copy of its citation reads."""
    keys: list[str] = []
    for cluster in clusters:
        for key in cluster:
            if key not in keys and records.get(key):
                keys.append(key)
    numbers: dict[int, str] = {}
    authors: dict[tuple[str, int | None, str], str] = {}
    if not keys:
        return numbers, authors
    out = cite.render_document(style_id, clusters + [[k] for k in keys], records)
    for key, rendered in zip(keys, out["clusters"][len(clusters):]):
        text = rendered["text"].strip()
        name = paper_name(records[key] or {}) or key
        digits = re.fullmatch(r"[\[(]?\s*(\d{1,4})\s*[\])]?", text)
        if digits:
            numbers[int(digits.group(1))] = name
            continue
        inner = text[1:-1] if text.startswith("(") and text.endswith(")") else text
        for item in read_parenthetical(inner) or []:
            authors[(item["surnames"][0], item["year"], item["suffix"])] = name
    return numbers, authors


# -- a pasted reference list ------------------------------------------------------


def find_reference_list(paragraphs: list[dict[str, Any]]) -> tuple[int, int] | None:
    """The [from, to) paragraph indexes of a reference list written as text:
    the paragraphs after a "References" heading, or a run of three or more
    paragraphs numbered 1., 2., 3. counting up."""
    for i, para in enumerate(paragraphs):
        if _HEADING_RE.match(para["text"]):
            end = i + 1
            while end < len(paragraphs):
                text = paragraphs[end]["text"].strip()
                if text and len(text) < 30 and not re.search(r"\d", text):
                    break
                end += 1
            if any(p["text"].strip() for p in paragraphs[i + 1:end]):
                return i + 1, end
    run_start, last = None, 0
    for i, para in enumerate(paragraphs):
        text = para["text"]
        if not text.strip():
            continue
        _, n = refparse._mark(text)
        if n is not None and n == last + 1:
            run_start = i if n == 1 else run_start
            last = n
            if n >= 3 and run_start is not None:
                end = i + 1
                while end < len(paragraphs):
                    _, more = refparse._mark(paragraphs[end]["text"])
                    if paragraphs[end]["text"].strip() and more is None:
                        break
                    end += 1
                return run_start, end
        elif n is not None and n == 1:
            run_start, last = i, 1
        else:
            run_start, last = None, 0
    return None


def read_reference_list(paragraphs: list[dict[str, Any]], match: Callable[[str, str], dict[str, Any] | None]) -> list[dict[str, Any]]:
    """Each entry: {n, raw, authors (folded), year, name (its library paper's,
    or "")}. An entry without its own number gets its place in the list, as
    Word's automatic numbering would show it."""
    out = []
    for para in paragraphs:
        text = para["text"].strip()
        if not text:
            continue
        rest, n = refparse._mark(text)
        ref = refparse.parse_entry(rest if n is not None else text, n)
        if not ref:
            continue
        record = match(ref.get("doi") or "", ref.get("title") or "")
        out.append({
            "n": n if n is not None else len(out) + 1,
            "raw": ref["raw"],
            "authors": q.fold(ref.get("authors") or ref["raw"][:120]),
            "year": ref.get("year"),
            "name": paper_name(record) if record else "",
            "record": record,
        })
    return out


# -- the whole document -------------------------------------------------------------


def _candidate(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": paper_name(record),
        "key": record.get("key", ""),
        "zkey": record.get("zkey", ""),
        "title": record.get("title", ""),
        "authors": list(record.get("authors") or [])[:6],
        "year": record.get("year"),
    }


def adopt(
    paragraphs: list[dict[str, Any]],
    *,
    style_id: str,
    doc_clusters: list[list[str]],
    doc_records: dict[str, dict[str, Any] | None],
    index: AuthorIndex,
    match: Callable[[str, str], dict[str, Any] | None],
    ignore: Iterable[str] = (),
) -> dict[str, Any]:
    """Every citation written as text in `paragraphs` ([{id, text, sup}]), and
    what it names. See the module docstring."""
    kind = probe(style_id)
    numbers, doc_authors = document_names(style_id, doc_clusters, doc_records)
    span = find_reference_list(paragraphs)
    entries = read_reference_list(paragraphs[span[0]:span[1]], match) if span else []
    by_n = {e["n"]: e for e in entries}
    skip = {re.sub(r"\s+", " ", t).strip() for t in ignore if t}
    records_by_name: dict[str, dict[str, Any]] = {paper_name(r): r for r in doc_records.values() if r}

    def remember(record: dict[str, Any]) -> str:
        name = paper_name(record)
        records_by_name[name] = record
        return name

    def numeric(n: int) -> Item:
        item = Item(text=str(n))
        entry = by_n.get(n)
        if entry and entry["name"]:
            remember(entry["record"])
            item.names = [entry["name"]]
        elif n in numbers:
            item.names = [numbers[n]]
        elif entry:
            item.hint = entry["raw"]
        return item

    def author_date(found: dict[str, Any], text: str) -> Item:
        item = Item(text=text)
        first, year, suffix = found["surnames"][0], found["year"], found["suffix"]
        if (first, year, suffix) in doc_authors:
            item.names = [doc_authors[(first, year, suffix)]]
            return item
        listed = [e for e in entries if e["year"] == year and f" {first} " in f" {e['authors'][:80]} "]
        if suffix and len(listed) > 1:
            # 2020a, 2020b: the reference list orders same-author-year entries by suffix.
            at = ord(suffix) - ord("a")
            listed = listed[at:at + 1] if 0 <= at < len(listed) else []
        named = [e for e in listed if e["name"]]
        if len(named) == 1 and len(listed) == 1:
            remember(named[0]["record"])
            item.names = [named[0]["name"]]
            return item
        records, loose = index.find(found)
        item.names = [remember(r) for r in sorted(records, key=lambda r: str(r.get("title") or ""))]
        item.loose = loose or bool(suffix and len(records) > 1)
        if not item.names and listed:
            item.hint = listed[0]["raw"]
        return item

    def grade(items: list[Item]) -> str:
        if any(not i.names for i in items):
            return "none"
        if any(len(i.names) > 1 or i.loose for i in items):
            return "unsure"
        return "sure"

    numbered_ok = bool(entries) or bool(numbers) or kind in ("bracket", "paren", "sup")
    top = max([999] + list(by_n))
    found: list[dict[str, Any]] = []
    more = False
    for index_at, para in enumerate(paragraphs):
        if span and span[0] <= index_at < span[1]:
            continue
        text = para["text"]
        if not text.strip():
            continue
        urls = [(m.start(), m.end()) for m in _URL_RE.finditer(text)]
        taken: list[tuple[int, int]] = []

        def free(start: int, end: int) -> bool:
            return not any(s < end and start < e for s, e in urls + taken)

        spans: list[tuple[int, int, list[Item]]] = []
        for m in _PAREN_RE.finditer(text):
            items = read_parenthetical(m.group(1))
            if items and free(m.start(), m.end()):
                parts = [p.strip() for p in m.group(1).split(";")]
                labels = []
                for part in parts:
                    labels.extend([part] * len(read_author_date(part) or []))
                spans.append((m.start(), m.end(), [author_date(it, label) for it, label in zip(items, labels)]))
                taken.append((m.start(), m.end()))
        if numbered_ok:
            patterns = [_BRACKET_RE] + ([_PAREN_NUM_RE] if kind == "paren" else [])
            for pattern in patterns:
                for m in pattern.finditer(text):
                    nums = read_numbers(m.group(1), top)
                    if nums and free(m.start(), m.end()):
                        spans.append((m.start(), m.end(), [numeric(n) for n in nums]))
                        taken.append((m.start(), m.end()))
            for start, end in para.get("sup") or []:
                start, end = max(0, int(start)), min(len(text), int(end))
                chunk = text[start:end]
                if _SUP_NUM_RE.match(chunk) and free(start, end) and not _UNIT_BEFORE_RE.search(text[:start]):
                    nums = read_numbers(chunk, top)
                    if nums:
                        lead = len(chunk) - len(chunk.lstrip())
                        spans.append((start + lead, start + len(chunk.rstrip()), [numeric(n) for n in nums]))
                        taken.append((start, end))
        for start, end, items in sorted(spans, key=lambda s: s[0]):
            written = text[start:end]
            status = grade(items)
            if status != "sure" and re.sub(r"\s+", " ", written).strip() in skip:
                continue
            if len(found) >= MAX_FOUND:
                more = True
                break
            entry: dict[str, Any] = {"paragraph": para.get("id", index_at), "start": start, "end": end, "text": written, "status": status}
            if status == "sure":
                keys: list[str] = []
                for item in items:
                    if item.names[0] not in keys:
                        keys.append(item.names[0])
                entry["keys"] = keys
            entry["items"] = [
                {
                    "text": item.text,
                    "candidates": [_candidate(records_by_name[n]) if n in records_by_name else {"name": n} for n in item.names[:MAX_CANDIDATES]],
                    "more": max(0, len(item.names) - MAX_CANDIDATES),
                    "hint": item.hint,
                }
                for item in items
            ]
            found.append(entry)
        if more:
            break
    reply: dict[str, Any] = {"found": found, "more": more, "format": kind, "reflist": None}
    if span:
        ids = [p.get("id", i) for i, p in enumerate(paragraphs[span[0]:span[1]], start=span[0])]
        reply["reflist"] = {"paragraphs": ids, "total": len(entries), "matched": sum(1 for e in entries if e["name"])}
    return reply
