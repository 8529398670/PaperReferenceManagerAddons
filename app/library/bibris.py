"""BibTeX and RIS, read into the shape app/library/zotero_rdf.parse gives.

Mendeley (Reference Manager and the old Desktop) exports a library as
BibTeX or RIS; so do EndNote, JabRef, Papers and most other reference
managers. parse_bibtex and parse_ris turn either into zotero_rdf.Parsed --
papers as Zotero's JSON with their notes and attachments, and collections --
so app/library/transfer.py imports them the way it imports Zotero RDF: the
same matching, merging, dry run and files.

What Mendeley's BibTeX carries beyond the usual fields is kept:
mendeley-tags (with keywords) become tags, mendeley-groups (its folders)
become collections, annote becomes a note, and file = {:path:pdf;...} names
the PDFs. Those paths are on the user's own computer, so a file comes in only
when it is in the uploaded .zip beside the .bib; transfer.Archive finds it
there by its name.

A field Zotero's item type has no place for goes into Extra as
"name: value", as Zotero's own BibTeX import does.

Only the standard library. Nothing here reads files or the network.
"""
from __future__ import annotations

import html
import mimetypes
import re
import unicodedata
import urllib.parse
from typing import Any

from app.library.zotero import normalize_doi
from app.library.zotero_rdf import Parsed, ParsedAttachment, ParsedCollection, ParsedItem, field_for, schema

BIB, RIS, RDF = "bib", "ris", "rdf"


class BibError(ValueError):
    """A file that is not BibTeX or RIS this module can read."""


def decode(data: bytes) -> str:
    """The text of an export: UTF-8 (with or without a BOM), else
    Windows-1252, as older Mendeley and EndNote exports on Windows are."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


_RIS_LINE = re.compile(r"^([A-Z][A-Z0-9])  -(?: (.*))?$")
_BIB_START = re.compile(r"@\s*[A-Za-z]+\s*[{(]")


def sniff(data: bytes) -> str:
    """rdf, bib or ris for an export's bytes; empty when it is none."""
    head = decode(data[:65536]).lstrip()
    if head.startswith("<"):
        return RDF
    if any(_RIS_LINE.match(line.rstrip("\r")) and line.startswith("TY") for line in head.splitlines()[:50]):
        return RIS
    if _BIB_START.search(head):
        return BIB
    return ""


def parse(data: bytes, kind: str) -> Parsed:
    """BibTeX (kind bib) or RIS (kind ris) into papers and collections."""
    text = decode(data)
    parsed = parse_bibtex(text) if kind == BIB else parse_ris(text)
    if not parsed.items:
        raise BibError("no references found in the file")
    return parsed


# -- LaTeX to text --------------------------------------------------------------

_ACCENTS = {
    "'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303", "=": "\u0304", ".": "\u0307",
    "u": "\u0306", "v": "\u030c", "H": "\u030b", "c": "\u0327", "k": "\u0328", "r": "\u030a", "d": "\u0323",
    "b": "\u0331", "t": "\u0361",
}
_NAMED = {
    "ss": "ß", "o": "ø", "O": "Ø", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ", "aa": "å", "AA": "Å", "l": "ł",
    "L": "Ł", "i": "ı", "j": "ȷ", "dh": "ð", "DH": "Ð", "th": "þ", "TH": "Þ", "ng": "ŋ", "NG": "Ŋ",
    "textbackslash": "\\", "textasciitilde": "~", "textasciicircum": "^", "textendash": "–", "textemdash": "—",
    "textquoteright": "’", "textquoteleft": "‘", "textquotedblleft": "“", "textquotedblright": "”",
    "textregistered": "®", "texttrademark": "™", "textcopyright": "©", "textdegree": "°", "textbullet": "•",
    "textunderscore": "_", "textbar": "|", "textless": "<", "textgreater": ">", "S": "§", "P": "¶",
    "dag": "†", "ddag": "‡", "pounds": "£", "euro": "€", "copyright": "©", "ldots": "…", "dots": "…",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "kappa": "κ", "lambda": "λ",
    "mu": "μ", "pi": "π", "sigma": "σ", "tau": "τ", "omega": "ω", "Delta": "Δ", "Omega": "Ω",
    "pm": "±", "times": "×", "leq": "≤", "geq": "≥", "sim": "∼", "approx": "≈",
}
_ESCAPED = {"&": "&", "%": "%", "$": "$", "#": "#", "_": "_", "{": "{", "}": "}", " ": " ", ",": " ", ";": " ",
            "-": "", "/": ""}


def _group(text: str, start: int) -> tuple[str, int]:
    """The text inside the braces that open at start, and where it ends."""
    depth, i = 0, start
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:i], i + 1
        i += 1
    return text[start + 1:], len(text)


def _accent_arg(text: str, i: int) -> tuple[str, int]:
    while i < len(text) and text[i] == " ":
        i += 1
    if i >= len(text):
        return "", i
    if text[i] == "{":
        inner, end = _group(text, i)
        return latex_to_text(inner), end
    if text[i] == "\\":
        match = re.match(r"\\([A-Za-z]+)", text[i:])
        if match:
            return _NAMED.get(match.group(1), ""), i + match.end()
    return text[i], i + 1


_SPACING = {"\u0301": "\u00b4", "\u0300": "`", "\u0302": "^", "\u0308": "\u00a8", "\u0303": "~", "\u0304": "\u00af"}


def _accented(arg: str, mark: str) -> str:
    if not arg:
        return _SPACING.get(mark, "")  # \~{} is a tilde
    base = {"ı": "i", "ȷ": "j"}.get(arg[0], arg[0])
    return base + mark + arg[1:]


def latex_to_text(text: str, path: bool = False) -> str:
    """BibTeX's LaTeX as plain Unicode: accents, escapes and named letters,
    with grouping braces and the usual formatting commands dropped. A path
    keeps its ~ and its spacing."""
    text = text.replace("$\\backslash$", "\\textbackslash{}")
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt in _ACCENTS and not nxt.isalpha():
                arg, i = _accent_arg(text, i + 2)
                out.append(_accented(arg, _ACCENTS[nxt]))
                continue
            if nxt in _ESCAPED:
                out.append(_ESCAPED[nxt])
                i += 2
                continue
            match = re.match(r"[A-Za-z]+", text[i + 1:])
            if not match:
                i += 2
                continue
            name = match.group(0)
            i += 1 + len(name)
            if name in _ACCENTS:
                arg, i = _accent_arg(text, i)
                out.append(_accented(arg, _ACCENTS[name]))
                continue
            while i < n and text[i] == " ":
                i += 1
            if text.startswith("{}", i):
                i += 2
            if name in _NAMED:
                out.append(_NAMED[name])
            continue  # \emph, \textit, \url, unknown commands: their argument stays as text
        if ch in "{}$":
            i += 1
            continue
        out.append(" " if ch == "~" and not path else ch)
        i += 1
    joined = unicodedata.normalize("NFC", "".join(out))
    return joined.strip() if path else re.sub(r"\s+", " ", joined).strip()


def _plain(text: str) -> str:
    """A URL, DOI or path: only the escapes are undone; ~ and the like
    stay."""
    text = text.replace("$\\backslash$", "\\")
    text = re.sub(r"\\([&%$#_{}~])", r"\1", text)
    return text.replace("{", "").replace("}", "").strip()


# -- BibTeX -----------------------------------------------------------------------

_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_RAW_FIELDS = {"url", "doi", "file", "eprint", "arxivid", "pmid", "pmcid", "isbn", "issn"}


class _BibReader:
    def __init__(self, text: str) -> None:
        self.text = text
        self.i = 0
        self.macros: dict[str, str] = {m: str(n) for m, n in _MONTHS.items()}

    def entries(self) -> list[tuple[str, str, dict[str, str]]]:
        out: list[tuple[str, str, dict[str, str]]] = []
        text = self.text
        while True:
            at = text.find("@", self.i)
            if at < 0:
                return out
            match = re.match(r"@\s*([A-Za-z]+)\s*([{(])", text[at:])
            if not match:
                self.i = at + 1
                continue
            kind = match.group(1).lower()
            close = "}" if match.group(2) == "{" else ")"
            self.i = at + match.end()
            try:
                if kind in ("comment", "preamble"):
                    self._skip_body(close)
                elif kind == "string":
                    fields = self._fields(close)
                    for name, value in fields.items():
                        self.macros[name] = value
                else:
                    key = self._key(close)
                    out.append((kind, key, self._fields(close) if key is not None else {}))
            except _Malformed:
                nxt = text.find("\n@", at)
                self.i = len(text) if nxt < 0 else nxt + 1

    def _ws(self) -> None:
        text = self.text
        while self.i < len(text):
            if text[self.i].isspace():
                self.i += 1
            elif text[self.i] == "%":  # a comment to the end of the line
                end = text.find("\n", self.i)
                self.i = len(text) if end < 0 else end + 1
            else:
                return

    def _skip_body(self, close: str) -> None:
        depth = 1
        while self.i < len(self.text):
            ch = self.text[self.i]
            self.i += 1
            if ch in "{(":
                depth += 1
            elif ch in "})":
                depth -= 1
                if depth == 0:
                    return

    def _key(self, close: str) -> str | None:
        self._ws()
        match = re.match(r"[^,\s{}()=\"#]*", self.text[self.i:])
        key = match.group(0) if match else ""
        self.i += len(key)
        self._ws()
        if self.text.startswith(close, self.i):
            self.i += 1
            return None
        if not self.text.startswith(",", self.i):
            raise _Malformed
        self.i += 1
        return key

    def _fields(self, close: str) -> dict[str, str]:
        fields: dict[str, str] = {}
        text = self.text
        while True:
            self._ws()
            if self.i >= len(text):
                raise _Malformed
            if text[self.i] == close:
                self.i += 1
                return fields
            if text[self.i] == ",":
                self.i += 1
                continue
            match = re.match(r"([A-Za-z0-9_:\-.+/]+)\s*=", text[self.i:])
            if not match:
                raise _Malformed
            name = match.group(1).lower()
            self.i += match.end()
            fields[name] = self._value(close)

    def _value(self, close: str) -> str:
        parts: list[str] = []
        text = self.text
        while True:
            self._ws()
            if self.i >= len(text):
                raise _Malformed
            ch = text[self.i]
            if ch == "{":
                inner, self.i = _group(text, self.i)
                parts.append(inner)
            elif ch == '"':
                depth, j = 0, self.i + 1
                while j < len(text):
                    c = text[j]
                    if c == "\\":
                        j += 2
                        continue
                    if c == "{":
                        depth += 1
                    elif c == "}":
                        depth -= 1
                    elif c == '"' and depth <= 0:
                        break
                    j += 1
                parts.append(text[self.i + 1:j])
                self.i = j + 1
            else:
                match = re.match(r"[^\s,#{}()\"]+", text[self.i:])
                if not match:
                    raise _Malformed
                token = match.group(0)
                self.i += len(token)
                parts.append(token if token.isdigit() else self.macros.get(token.lower(), token))
            self._ws()
            if text.startswith("#", self.i):
                self.i += 1
                continue
            return "".join(parts)


class _Malformed(Exception):
    pass


_BIB_TYPES = {
    "article": "journalArticle", "book": "book", "booklet": "book", "inbook": "bookSection",
    "incollection": "bookSection", "inproceedings": "conferencePaper", "conference": "conferencePaper",
    "proceedings": "book", "phdthesis": "thesis", "mastersthesis": "thesis", "thesis": "thesis",
    "techreport": "report", "report": "report", "manual": "document", "misc": "document",
    "unpublished": "manuscript", "patent": "patent", "online": "webpage", "electronic": "webpage",
    "www": "webpage", "webpage": "webpage", "software": "computerProgram", "dataset": "dataset",
    "data": "dataset", "preprint": "preprint", "inreference": "encyclopediaArticle",
}
_THESIS_TYPES = {"phdthesis": "PhD thesis", "mastersthesis": "Master's thesis"}
# Fields read below, or that only BibTeX tools use: never copied into Extra.
_BIB_HANDLED = {
    "title", "author", "editor", "journal", "journaltitle", "booktitle", "shortjournal", "year", "month", "day",
    "date", "volume", "number", "issue", "pages", "publisher", "school", "institution", "organization", "address",
    "location", "edition", "series", "isbn", "issn", "doi", "url", "urldate", "abstract", "language", "keywords",
    "mendeley-tags", "mendeley-groups", "annote", "file", "note", "arxivid", "eprint", "archiveprefix",
    "eprinttype", "pmid", "pmcid", "type", "howpublished", "owner", "timestamp", "crossref",
    "__markedentry", "shorttitle", "acmid", "bdsk-url-1", "bdsk-file-1", "mendeley-group",
}


def _split_top(text: str, sep: re.Pattern[str]) -> list[str]:
    """text split where sep matches outside braces."""
    parts: list[str] = []
    depth, start, i = 0, 0, 0
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif depth == 0:
            match = sep.match(text, i)
            if match and match.end() > i:
                parts.append(text[start:i])
                start = i = match.end()
                continue
        i += 1
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


_AND = re.compile(r"\s+and\s+", re.IGNORECASE)
_COMMA = re.compile(r",")
_SPACE = re.compile(r"\s+")


def _bib_name(raw: str, creator_type: str) -> dict[str, str] | None:
    raw = raw.strip()
    if not raw or raw.lower() == "others":
        return None
    if raw.startswith("{") and raw.endswith("}") and _group(raw, 0)[1] == len(raw):
        return {"creatorType": creator_type, "name": latex_to_text(raw[1:-1])}
    parts = _split_top(raw, _COMMA)
    if len(parts) >= 2:
        last, first = parts[0], parts[-1]
        if len(parts) >= 3:
            last = f"{parts[0]}, {parts[1]}"  # Last, Jr., First
    else:
        words = _split_top(raw, _SPACE)
        if len(words) == 1:
            return {"creatorType": creator_type, "name": latex_to_text(words[0])}
        # "First von Last": the last name starts at the first lowercase word.
        cut = next((k for k, w in enumerate(words[:-1]) if k and w[:1].islower()), len(words) - 1)
        first, last = " ".join(words[:cut]), " ".join(words[cut:])
    return {"creatorType": creator_type, "firstName": latex_to_text(first), "lastName": latex_to_text(last)}


def _creator_type(kind: str, wanted: str) -> str:
    allowed = schema()["itemTypes"].get(kind, {}).get("creatorTypes", [])
    if wanted in allowed:
        return wanted
    return "contributor" if "contributor" in allowed else (allowed[0] if allowed else "author")


def _date(year: str, month: str, day: str) -> str:
    year = re.sub(r"\D", "", year)[:4]
    if not year:
        return ""
    month = month.strip().lower()
    number = int(month) if month.isdigit() else _MONTHS.get(month[:3], 0)
    if not 1 <= number <= 12:
        return year
    out = f"{year}-{number:02d}"
    if day.strip().isdigit() and 1 <= int(day) <= 31:
        out += f"-{int(day):02d}"
    return out


def _put(data: dict[str, Any], extra: list[str], name: str, value: str, label: str = "") -> None:
    """value into the field this item type has for name, else Extra."""
    value = value.strip()
    if not value:
        return
    target = field_for(str(data["itemType"]), name)
    if target:
        if not data.get(target):
            data[target] = value
    else:
        extra.append(f"{label or name}: {value}")


def _tags(*lists: str) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for text in lists:
        for tag in re.split(r"[;,]", text):
            tag = tag.strip()
            if tag and tag not in seen:
                seen.add(tag)
                out.append({"tag": tag})
    return out


def _note(text: str) -> dict[str, Any]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    body = "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in paragraphs)
    return {"itemType": "note", "note": body}


def _attachment(resource: str, path: str) -> ParsedAttachment:
    name = file_name(path)
    data: dict[str, Any] = {"itemType": "attachment", "title": name or "File"}
    content_type = mimetypes.guess_type(name)[0]
    if content_type:
        data["contentType"] = content_type
    return ParsedAttachment(resource, data, path)


def file_name(path: str) -> str:
    """The file's own name from a path on any computer, or a file:// URL."""
    if path.lower().startswith("file:"):
        path = urllib.parse.unquote(urllib.parse.urlsplit(path).path)
        return unicodedata.normalize("NFC", path.rstrip("/").split("/")[-1])
    return unicodedata.normalize("NFC", re.split(r"[\\/:]", path.rstrip("/\\"))[-1])


def _bib_files(value: str) -> list[str]:
    """The paths in a file field: Mendeley's and JabRef's
    "description:path:type;..." or a bare path. Only the name at the end
    matters here (transfer.Archive finds the file by it), so a description
    left on the front does no harm."""
    paths: list[str] = []
    for part in re.split(r"(?<!\\);", value):
        part = part.replace("$\\backslash$:", ":").replace("$\\backslash$", "/").replace("\\:", ":")
        part = latex_to_text(part, path=True)
        part = re.sub(r":[A-Za-z][A-Za-z0-9/+.\-]{0,40}$", "", part)  # the type
        part = part[1:] if part.startswith(":") else part  # an empty description
        if part.strip():
            paths.append(part.strip())
    return paths


def parse_bibtex(text: str) -> Parsed:
    items: list[ParsedItem] = []
    folders: dict[str, list[str]] = {}
    for index, (entry_type, cite_key, raw) in enumerate(_BibReader(text).entries()):
        if not raw:
            continue
        fields = {k: (_plain(v) if k in _RAW_FIELDS else latex_to_text(v)) for k, v in raw.items()
                  if k not in ("author", "editor", "file", "annote", "abstract")}
        arxiv = fields.get("arxivid", "")
        if not arxiv and "arxiv" in (fields.get("archiveprefix", "") + fields.get("eprinttype", "")).lower():
            arxiv = fields.get("eprint", "")
        kind = _BIB_TYPES.get(entry_type, "document")
        if kind == "document" and arxiv and not fields.get("journal"):
            kind = "preprint"
        data: dict[str, Any] = {"itemType": kind}
        extra: list[str] = []
        resource = f"bib:{index}"

        _put(data, extra, "title", fields.get("title", ""))
        creators: list[dict[str, str]] = []
        for name, role in (("author", "author"), ("editor", "editor")):
            for person in _split_top(raw.get(name, ""), _AND):
                creator = _bib_name(person, _creator_type(kind, role))
                if creator:
                    creators.append(creator)
        data["creators"] = creators
        container = fields.get("journal") or fields.get("journaltitle") or fields.get("booktitle", "")
        _put(data, extra, "publicationTitle", container, "journal")
        _put(data, extra, "journalAbbreviation", fields.get("shortjournal", ""))
        _put(data, extra, "date", fields.get("date") or _date(fields.get("year", ""), fields.get("month", ""), fields.get("day", "")))
        _put(data, extra, "volume", fields.get("volume", ""))
        number = fields.get("number") or fields.get("issue", "")
        _put(data, extra, "issue" if field_for(kind, "issue") else "number", number)
        _put(data, extra, "pages", re.sub(r"\s*(?:-{1,3}|–|—)\s*", "-", fields.get("pages", "")))
        _put(data, extra, "publisher", fields.get("publisher") or fields.get("school") or fields.get("institution")
             or fields.get("organization", ""))
        _put(data, extra, "place", fields.get("address") or fields.get("location", ""))
        _put(data, extra, "edition", fields.get("edition", ""))
        _put(data, extra, "series", fields.get("series", ""))
        _put(data, extra, "ISBN", fields.get("isbn", ""))
        _put(data, extra, "ISSN", fields.get("issn", ""))
        doi = normalize_doi(fields.get("doi"))
        if doi:
            _put(data, extra, "DOI", doi)
        url = fields.get("url", "").split()
        _put(data, extra, "url", url[0] if url else (fields.get("howpublished", "") if "://" in fields.get("howpublished", "") else ""))
        _put(data, extra, "accessDate", fields.get("urldate", ""))
        _put(data, extra, "abstractNote", latex_to_text(raw.get("abstract", "")))
        _put(data, extra, "language", fields.get("language", ""))
        _put(data, extra, "shortTitle", fields.get("shorttitle", ""))
        if kind == "thesis":
            _put(data, extra, "thesisType", fields.get("type") or _THESIS_TYPES.get(entry_type, ""))
        elif fields.get("type"):
            _put(data, extra, "type", fields["type"])
        if arxiv:
            arxiv = re.sub(r"^arxiv:\s*", "", arxiv, flags=re.IGNORECASE)
            if field_for(kind, "archiveID"):
                data["archiveID"] = f"arXiv:{arxiv}"
            else:
                extra.append(f"arXiv: {arxiv}")
        if fields.get("pmid"):
            extra.append(f"PMID: {fields['pmid']}")
        if fields.get("pmcid"):
            extra.append(f"PMCID: {fields['pmcid']}")
        if cite_key:
            _put(data, extra, "citationKey", cite_key, "Citation Key")
        if fields.get("note"):
            extra.append(fields["note"])
        for name, value in fields.items():
            if name not in _BIB_HANDLED and value:
                extra.append(f"{name}: {value}")
        if extra:
            data["extra"] = "\n".join(extra)
        data["tags"] = _tags(fields.get("keywords", ""), fields.get("mendeley-tags", ""))

        item = ParsedItem(resource, data)
        annote = raw.get("annote", "")
        if annote.strip():
            note_text = latex_to_text(annote.replace("\n\n", "\x00")).replace("\x00", "\n\n")
            item.notes.append((f"{resource}:note", _note(note_text)))
        for n, path in enumerate(_bib_files(raw.get("file", ""))):
            item.attachments.append(_attachment(f"{resource}:file:{n}", path))
        for folder in (fields.get("mendeley-groups") or fields.get("mendeley-group", "")).split(","):
            if folder.strip():
                folders.setdefault(folder.strip(), []).append(resource)
        items.append(item)
    collections = [ParsedCollection(f"folder:{name}", name, "", members) for name, members in folders.items()]
    return Parsed(items, collections)


# -- RIS ----------------------------------------------------------------------------

_RIS_TYPES = {
    "JOUR": "journalArticle", "JFULL": "journalArticle", "EJOUR": "journalArticle", "ABST": "journalArticle",
    "INPR": "journalArticle", "MGZN": "magazineArticle", "NEWS": "newspaperArticle", "BOOK": "book",
    "EBOOK": "book", "EDBOOK": "book", "CHAP": "bookSection", "ECHAP": "bookSection", "CONF": "conferencePaper",
    "CPAPER": "conferencePaper", "THES": "thesis", "RPRT": "report", "GEN": "document", "ELEC": "webpage",
    "WEB": "webpage", "BLOG": "blogPost", "PAT": "patent", "COMP": "computerProgram", "DATA": "dataset",
    "DBASE": "dataset", "UNPB": "manuscript", "MANSCPT": "manuscript", "ENCYC": "encyclopediaArticle",
    "DICT": "dictionaryEntry", "CASE": "case", "STAT": "statute", "BILL": "bill", "HEAR": "hearing",
    "MAP": "map", "SOUND": "audioRecording", "VIDEO": "videoRecording", "MPCT": "film", "ART": "artwork",
    "PCOMM": "letter", "ICOMM": "email", "SLIDE": "presentation", "STAND": "standard",
}


def _ris_records(text: str) -> list[list[tuple[str, str]]]:
    records: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] | None = None
    for line in text.splitlines():
        line = line.rstrip("\r")
        match = _RIS_LINE.match(line)
        if match:
            tag, value = match.group(1), (match.group(2) or "").strip()
            if tag == "TY":
                current = [(tag, value)]
            elif tag == "ER":
                if current:
                    records.append(current)
                current = None
            elif current is not None:
                current.append((tag, value))
        elif current and line.strip():
            tag, value = current[-1]
            current[-1] = (tag, value + ("\n" if tag in ("AB", "N1", "N2") else " ") + line.strip())
    if current:
        records.append(current)
    return records


def _ris_date(value: str) -> str:
    parts = value.split("/")
    year = re.sub(r"\D", "", parts[0])[:4] if parts else ""
    if len(parts) == 1:
        match = re.match(r"^(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", value.strip())
        return _date(match.group(1), match.group(2) or "", match.group(3) or "") if match else value.strip()
    return _date(year, parts[1] if len(parts) > 1 else "", parts[2] if len(parts) > 2 else "")


def _ris_name(value: str, creator_type: str) -> dict[str, str] | None:
    value = value.strip()
    if not value:
        return None
    if "," in value:
        last, first = (p.strip() for p in value.split(",", 1))
        first = first.split(",")[0].strip()  # "Last, First, Suffix"
        return {"creatorType": creator_type, "firstName": first, "lastName": last}
    return {"creatorType": creator_type, "name": value}


def parse_ris(text: str) -> Parsed:
    items: list[ParsedItem] = []
    for index, record in enumerate(_ris_records(text)):
        values: dict[str, list[str]] = {}
        for tag, value in record:
            if value:
                values.setdefault(tag, []).append(value)

        def one(*tags: str) -> str:
            return next((values[t][0] for t in tags if values.get(t)), "")

        ris_type = one("TY").upper()
        kind = _RIS_TYPES.get(ris_type, "document")
        data: dict[str, Any] = {"itemType": kind}
        extra: list[str] = []
        resource = f"ris:{index}"
        _put(data, extra, "title", one("TI", "T1") or (one("BT") if kind == "book" else ""))
        creators: list[dict[str, str]] = []
        for tags, role in ((("AU", "A1"), "author"), (("ED", "A2"), "editor"), (("A3", "A4"), "contributor")):
            for tag in tags:
                for name in values.get(tag, []):
                    creator = _ris_name(name, _creator_type(kind, role))
                    if creator:
                        creators.append(creator)
        data["creators"] = creators
        container = one("T2", "JF", "JO", "BT") if kind != "book" else one("T2")
        if container:
            _put(data, extra, "series" if kind in ("book", "thesis", "report") else "publicationTitle", container)
        _put(data, extra, "journalAbbreviation", one("JA", "J2") if one("JA", "J2") != container else "")
        _put(data, extra, "series", one("T3"))
        year_date, full_date = _ris_date(one("PY", "Y1")), _ris_date(one("DA"))
        better = full_date.startswith(year_date[:4]) and len(full_date) > len(year_date)
        _put(data, extra, "date", full_date if better or not year_date else year_date)
        _put(data, extra, "accessDate", _ris_date(one("Y2")))
        _put(data, extra, "volume", one("VL"))
        _put(data, extra, "issue" if field_for(kind, "issue") else "number", one("IS"))
        start, end = one("SP"), one("EP")
        _put(data, extra, "pages", f"{start}-{end}" if start and end and end != start else start)
        _put(data, extra, "publisher", one("PB"))
        _put(data, extra, "place", one("CY", "PP"))
        _put(data, extra, "edition", one("ET"))
        _put(data, extra, "language", one("LA"))
        doi = normalize_doi(one("DO"))
        if doi:
            _put(data, extra, "DOI", doi)
        for serial in values.get("SN", []):
            digits = re.sub(r"[^0-9Xx]", "", serial)
            _put(data, extra, "ISBN" if len(digits) in (10, 13) and kind in ("book", "bookSection") else "ISSN", serial)
        urls = [u for v in values.get("UR", []) for u in v.split() if "://" in u]
        _put(data, extra, "url", urls[0] if urls else "")
        _put(data, extra, "abstractNote", one("AB", "N2"))
        _put(data, extra, "citationKey", one("ID"), "Citation Key")
        if kind == "thesis":
            _put(data, extra, "thesisType", one("M3"))
        if one("AN"):
            extra.append(f"Accession Number: {one('AN')}")
        if extra:
            data["extra"] = "\n".join(extra)
        data["tags"] = _tags(*[k.replace(";", ",") for k in values.get("KW", [])])
        item = ParsedItem(resource, data)
        for n, note in enumerate(values.get("N1", [])):
            item.notes.append((f"{resource}:note:{n}", _note(note)))
        n = 0
        for tag in ("L1", "L4"):
            for value in values.get(tag, []):
                for path in value.split(";"):
                    if path.strip():
                        item.attachments.append(_attachment(f"{resource}:file:{n}", path.strip()))
                        n += 1
        items.append(item)
    return Parsed(items, [])
