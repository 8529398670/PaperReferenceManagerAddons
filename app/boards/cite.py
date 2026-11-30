"""Citations for a list's rows: the in-text one, "(Cunningham et al., 2021)",
and the full reference, rendered through a real CSL style file. Ported from
the old prma src/db/cite.py; the rules are its rules:

- Styles are the .csl files in config/citation-styles/, named by file name
  without the extension (what zotero.org/styles calls them).
- A DEPENDENT style (only a link to its "independent-parent") has no rules of
  its own, so citeproc-py cannot render it. With its parent also on disk it
  renders through the parent, as Zotero does; without one it is listed,
  greyed out, naming the parent to download. A style with no <citation> is
  unusable too.
- A style id comes from browsers and list documents and names a file, so it
  is never joined onto a path: it must match an id the listing produced.
- Each paper is rendered ALONE, in its own bibliography, so two 2021 papers
  never come out 2021a / 2021b.
- No author and no editor -> no citation, never "(Anon, n.d.)".

Authors come from Zotero's creators (already split into first / last); the
row's own authors string is used, as a CSL literal, only for a paper that
is not in the library. Rendering costs a few ms a paper, so results are
memoised per (style, key, the paper's Zotero dateModified).
"""
from __future__ import annotations

import logging
import re
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from app.core.config import CODE_ROOT

log = logging.getLogger(__name__)

STYLES_DIR = CODE_ROOT / "config" / "citation-styles"
DEFAULT_STYLE = "the-journal-of-neuroscience"
EMPTY = {"intext": "", "full": ""}
_NS = "{http://purl.org/net/xbiblio/csl}"
_PARTICLES = {"van", "von", "de", "del", "della", "der", "den", "da", "di", "du", "la", "le", "los", "dos", "bin", "ibn", "al", "ter", "ten", "op", "st"}
# Zotero item type -> CSL type, where it changes the rendering.
_CSL_TYPE = {
    "journalArticle": "article-journal",
    "preprint": "article",
    "bookSection": "chapter",
    "book": "book",
    "thesis": "thesis",
    "report": "report",
    "conferencePaper": "paper-conference",
    "dataset": "dataset",
    "encyclopediaArticle": "entry-encyclopedia",
}

_lock = threading.Lock()
_listing: tuple[float, list[dict[str, Any]]] | None = None
_styles: dict[str, tuple[float, Any]] = {}
_memo: dict[tuple[str, str, str], dict[str, str]] = {}
_MEMO_MAX = 20000


def _text(el: ET.Element | None) -> str:
    return (el.text or "").strip() if el is not None else ""


def _probe(path: Path) -> dict[str, Any]:
    """One .csl file -> what the picker shows, without parsing it as a style."""
    out = {"id": path.stem, "title": path.stem, "ok": False, "why": ""}
    try:
        root = ET.parse(path).getroot()
    except Exception as e:  # noqa: BLE001 - any unreadable file is just unusable
        out["why"] = f"not readable as XML ({e})"
        return out
    info = root.find(f"{_NS}info")
    if info is not None:
        out["title"] = _text(info.find(f"{_NS}title")) or path.stem
        for link in info.findall(f"{_NS}link"):
            if link.get("rel") == "independent-parent":
                parent = (link.get("href") or "").rstrip("/").rsplit("/", 1)[-1]
                out["parent"] = parent
                if re.fullmatch(r"[A-Za-z0-9._-]+", parent) and ".." not in parent and (STYLES_DIR / f"{parent}.csl").is_file():
                    out["ok"] = True
                    return out
                out["why"] = f"a dependent style: it only points to '{parent}'. Download that one from zotero.org/styles and pick it instead."
                return out
    if root.find(f"{_NS}citation") is None:
        out["why"] = "the file has no <citation> rules"
        return out
    out["ok"] = True
    return out


def list_styles() -> list[dict[str, Any]]:
    """Every style on disk, by title, usable or not (with the reason)."""
    global _listing
    try:
        token = STYLES_DIR.stat().st_mtime
    except OSError:
        return []
    with _lock:
        if _listing and _listing[0] == token:
            return _listing[1]
    found = sorted((_probe(p) for p in STYLES_DIR.glob("*.csl")), key=lambda s: s["title"].lower())
    # A dependent style is usable only through a parent that has rules of its own.
    plain = {s["id"] for s in found if s["ok"] and "parent" not in s}
    for style in found:
        if style.get("parent") and style["ok"] and style["parent"] not in plain:
            style["ok"] = False
            style["why"] = f"a dependent style: its parent '{style['parent']}' is not a usable style here. Download a working copy from zotero.org/styles."
    with _lock:
        _listing = (token, found)
    return found


def usable() -> list[str]:
    return [s["id"] for s in list_styles() if s["ok"]]


def resolve_style(*wanted: str) -> str:
    """The first usable style among `wanted` (a list's own, then config's),
    else the bundled default, else the first usable one, else ""."""
    ok = usable()
    for name in wanted:
        name = str(name or "").strip()
        if name and "/" not in name and "\\" not in name and ".." not in name and name in ok:
            return name
    if DEFAULT_STYLE in ok:
        return DEFAULT_STYLE
    return ok[0] if ok else ""


def _load(style_id: str) -> Any:
    path = STYLES_DIR / f"{style_id}.csl"
    # A dependent style renders through its parent (see _probe), which the
    # listing has already checked is a plain file name on disk.
    # Only one step: a parent that is itself dependent is not followed.
    listing = {s["id"]: s for s in list_styles()}
    parent = (listing.get(style_id) or {}).get("parent")
    if parent:
        if not (listing.get(style_id) or {}).get("ok") or "parent" in (listing.get(parent) or {"parent": ""}):
            return None
        return _load(parent)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    with _lock:
        hit = _styles.get(style_id)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        from citeproc import CitationStylesStyle

        style = CitationStylesStyle(str(path), validate=False)
    except Exception as e:  # noqa: BLE001
        log.warning("could not parse citation style %s: %s", style_id, e)
        return None
    with _lock:
        _styles[style_id] = (mtime, style)
    return style


def _split_name(display: str) -> tuple[str, str]:
    """'Jan van der Berg' -> ('van der Berg', 'Jan'). Only for a display name."""
    parts = str(display or "").split()
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    cut = len(parts) - 1
    while cut > 1 and parts[cut - 1].lower().strip(".") in _PARTICLES:
        cut -= 1
    return " ".join(parts[cut:]), " ".join(parts[:cut])


def _name(first: str, last: str) -> dict[str, str] | None:
    first, last = (first or "").strip(), (last or "").strip()
    if last and not first:
        last, first = _split_name(last)
    if not (first or last):
        return None
    return {"family": last, "given": first} if first else {"family": last}


def csl_json(key: str, record: dict[str, Any] | None, row: dict[str, Any] | None = None) -> dict[str, Any]:
    """One paper -> the CSL-JSON reference. `record` is the Zotero record
    (None for a paper not in the library); `row` is the list row."""
    record = record or {}
    row = row or {}
    first = lambda *values: next((str(v).strip() for v in values if str(v or "").strip()), "")  # noqa: E731
    ref: dict[str, Any] = {"id": key, "type": _CSL_TYPE.get(record.get("type", ""), "article-journal")}
    title = first(record.get("title"), row.get("title"))
    if title:
        ref["title"] = title
    creators = record.get("creators") or []
    authors = [n for c in creators if c.get("type") == "author" for n in [_name(c.get("first", ""), c.get("last", ""))] if n]
    editors = [n for c in creators if c.get("type") == "editor" for n in [_name(c.get("first", ""), c.get("last", ""))] if n]
    if authors:
        ref["author"] = authors
    elif editors:
        ref["editor"] = editors
    elif not record:
        raw = str(row.get("authors") or "").strip()
        if raw:
            ref["author"] = [{"literal": raw[:600]}]
    journal = first(record.get("journal"), row.get("journal"))
    if journal:
        ref["container-title"] = journal
    for field in ("volume", "issue", "page"):
        value = first(record.get(field))
        if value:
            ref[field] = value
    try:
        year = int(record.get("year") or row.get("year") or 0)
    except (TypeError, ValueError):
        year = 0
    if year:
        ref["issued"] = {"date-parts": [[year]]}
    doi = first(record.get("doi"), row.get("doi"))
    if doi:
        ref["DOI"] = doi
    return ref


def _flat(value: Any) -> str:
    if isinstance(value, str):
        return value
    try:
        return "".join(str(x) for x in value)
    except TypeError:
        return str(value)


def _render(style_id: str, ref: dict[str, Any]) -> dict[str, str]:
    if not (ref.get("author") or ref.get("editor")):
        return dict(EMPTY)
    style = _load(style_id)
    if style is None:
        return dict(EMPTY)
    try:
        from citeproc import Citation, CitationItem, CitationStylesBibliography, formatter
        from citeproc.source.json import CiteProcJSON

        bib = CitationStylesBibliography(style, CiteProcJSON([ref]), formatter.plain)
        citation = Citation([CitationItem(ref["id"])])
        bib.register(citation)
        intext = _flat(bib.cite(citation, lambda item: None)).strip()
        out = bib.bibliography()
        full = _flat(out[0]).strip() if out else ""
    except Exception as e:  # noqa: BLE001 - a broken render costs one row its citation
        log.warning("could not cite %s in %s: %s", ref.get("id"), style_id, e)
        return dict(EMPTY)
    return {"intext": re.sub(r"\s+", " ", intext), "full": re.sub(r"\s+", " ", full)}


def render(style_id: str, key: str, record: dict[str, Any] | None, row: dict[str, Any] | None = None) -> dict[str, str]:
    """{intext, full} for one paper in an already-resolved style. Never raises."""
    if not style_id:
        return dict(EMPTY)
    stamp = (record or {}).get("date_modified") or "row:" + "|".join(str((row or {}).get(k) or "") for k in ("title", "authors", "year", "journal", "doi"))
    memo_key = (style_id, key, stamp)
    with _lock:
        hit = _memo.get(memo_key)
    if hit is not None:
        return hit
    out = _render(style_id, csl_json(key, record, row))
    with _lock:
        if len(_memo) >= _MEMO_MAX:
            _memo.clear()
        _memo[memo_key] = out
    return out


# -- a whole document: the Word add-in (static/word/) ---------------------------
#
# A document's citations are rendered TOGETHER, unlike a list's rows: numeric
# styles number papers by first appearance and reuse the number, a cluster of
# several papers is one citation, and the bibliography holds every cited paper
# once, in the style's order. citeproc-py does not add year suffixes itself, so
# for a style that asks for them (disambiguate-add-year-suffix) papers whose
# lone in-text citation would read the same get 2020a, 2020b, ... in the order
# they are first cited.


def _year_suffixes(style: Any, refs: dict[str, dict[str, Any]]) -> None:
    citation = style.root.find(f"{_NS}citation")
    if citation is None or citation.get("disambiguate-add-year-suffix") != "true":
        return
    from citeproc import Citation, CitationItem, CitationStylesBibliography, formatter
    from citeproc.source.json import CiteProcJSON

    alike: dict[str, list[str]] = {}
    for key, ref in refs.items():
        if not ref.get("issued"):
            continue
        try:
            bib = CitationStylesBibliography(style, CiteProcJSON([ref]), formatter.plain)
            one = Citation([CitationItem(key)])
            bib.register(one)
            text = _flat(bib.cite(one, lambda item: None)).strip()
        except Exception:  # noqa: BLE001 - such a paper is simply not suffixed
            continue
        alike.setdefault(text, []).append(key)
    for keys in alike.values():
        if len(keys) < 2:
            continue
        # In order of first citation: the style's bibliography sort keeps that
        # order for papers it ranks equal, so 2020a is listed before 2020b.
        for n, key in enumerate(keys):
            year = refs[key]["issued"]["date-parts"][0][0]
            refs[key]["issued"] = {"literal": f"{year}{_suffix(n)}"}


def _suffix(n: int) -> str:
    """0 -> a, 25 -> z, 26 -> aa, as CSL counts them."""
    out = ""
    n += 1
    while n:
        n, rest = divmod(n - 1, 26)
        out = chr(97 + rest) + out
    return out


def _html_to_text(html: str) -> str:
    import html as html_lib

    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", "", html))).strip()


_RUN_FLAGS = ("italic", "bold", "superscript", "subscript", "smallCaps")


def html_runs(html: str) -> list[dict[str, Any]]:
    """citeproc's HTML as runs of plain text with flags: [{text, italic, bold,
    superscript, subscript, smallCaps}], for a client that writes formatted
    text and cannot parse HTML (the Google Docs add-on). The same reading as
    the Word add-in's Prma.runs: <i>/<em> toggle italics (italics inside
    italics come out upright), <b>/<strong> bold, <sup>, <sub>, and a span
    styled small-caps. Other tags only pass their text through."""
    from html.parser import HTMLParser

    out: list[dict[str, Any]] = []
    blank = {flag: False for flag in _RUN_FLAGS}

    class Reader(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=True)
            self.stack: list[tuple[str, dict[str, bool]]] = [("", blank)]

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            flags = dict(self.stack[-1][1])
            if tag in ("i", "em"):
                flags["italic"] = not flags["italic"]
            elif tag in ("b", "strong"):
                flags["bold"] = True
            elif tag == "sup":
                flags["superscript"] = True
            elif tag == "sub":
                flags["subscript"] = True
            elif tag == "span" and "small-caps" in (dict(attrs).get("style") or ""):
                flags["smallCaps"] = True
            if tag not in ("br", "img", "hr", "wbr"):
                self.stack.append((tag, flags))

        def handle_endtag(self, tag: str) -> None:
            for depth in range(len(self.stack) - 1, 0, -1):
                if self.stack[depth][0] == tag:
                    del self.stack[depth:]
                    return

        def handle_data(self, data: str) -> None:
            if not data:
                return
            flags = self.stack[-1][1]
            if out and all(out[-1][flag] == flags[flag] for flag in _RUN_FLAGS):
                out[-1]["text"] += data
            else:
                out.append({"text": data, **flags})

    reader = Reader()
    reader.feed(str(html or ""))
    reader.close()
    return out


def render_document(style_id: str, clusters: list[list[str]], records: dict[str, dict[str, Any] | None]) -> dict[str, Any]:
    """A document's citation clusters, in document order, and its bibliography.

    `records` maps each cited key to its Zotero record (None: not in the
    library). A paper that cannot be cited (not in the library, or no author
    and no editor) is left out of its cluster and listed in `missing`.

    Returns {note, hanging, clusters: [{html, text, missing}], bibliography:
    [{key, html, text}], missing}: hanging is whether the style indents its
    bibliography entries' later lines. Never raises: a style that fails gives empty texts.
    """
    out: dict[str, Any] = {"note": False, "hanging": False, "clusters": [], "bibliography": [], "missing": []}
    style = _load(style_id) if style_id else None
    refs: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for cluster in clusters:
        for key in cluster:
            if key in refs or key in missing:
                continue
            record = records.get(key)
            ref = csl_json(key, record) if record else None
            if ref and (ref.get("author") or ref.get("editor")):
                refs[key] = ref
            else:
                missing.append(key)
    out["missing"] = missing
    blank = [{"html": "", "text": "", "missing": [k for k in c if k in missing]} for c in clusters]
    if style is None:
        out["clusters"] = blank
        return out
    out["note"] = style.root.get("class") == "note"
    layout = style.root.find(f"{_NS}bibliography")
    out["hanging"] = layout is not None and layout.get("hanging-indent") == "true"
    try:
        from citeproc import Citation, CitationItem, CitationStylesBibliography, formatter
        from citeproc.source.json import CiteProcJSON

        refs = {k: dict(v) for k, v in refs.items()}
        _year_suffixes(style, refs)
        # citeproc-py lowercases ids; map back to the paper keys.
        by_id = {k.lower(): k for k in refs}
        bib = CitationStylesBibliography(style, CiteProcJSON(list(refs.values())), formatter.html)
        citations: list[Any] = []
        for cluster in clusters:
            seen: list[str] = []
            for key in cluster:
                if key in refs and key not in seen:
                    seen.append(key)
            citation = Citation([CitationItem(k) for k in seen]) if seen else None
            if citation is not None:
                bib.register(citation)
            citations.append(citation)
        # Order the bibliography by the style's <sort> before citing, as
        # Zotero does: numeric styles number papers in that order.
        bib.sort()
        for cluster, citation in zip(clusters, citations):
            html = _flat(bib.cite(citation, lambda item: None)).strip() if citation is not None else ""
            html = re.sub(r"\s+", " ", html)
            out["clusters"].append({"html": html, "text": _html_to_text(html), "missing": [k for k in cluster if k in missing]})
        if refs:
            entries = bib.bibliography()
            order = [by_id.get(str(k).lower(), str(k)) for k in bib.keys]
            for key, entry in zip(order, entries):
                html = re.sub(r"\s+", " ", _flat(entry)).strip()
                # citeproc-py runs a numbered entry's number into its text: "1.Adams", "(1)Adams".
                html = re.sub(r"^(\[\d+\]|\(\d+\)|\d+\.)(?=\S)", r"\1 ", html)
                out["bibliography"].append({"key": key, "html": html, "text": _html_to_text(html)})
    except Exception as e:  # noqa: BLE001 - a broken style must not break the document
        log.warning("could not render a document in %s: %s", style_id, e)
        out["clusters"] = blank
        out["bibliography"] = []
    return out
