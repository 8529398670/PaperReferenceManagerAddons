"""One sync of a Mendeley account into a library kept here (Mendeley 2: one
way, Mendeley to PRMA).

Each run asks only for what changed since the last one (modified_since),
and writes the library a batch of records at a time: there is no reindex,
and the papers' worked-out content stays as it is.

    folders      -> collections, nested as in Mendeley; one already here by
                    the same path is used rather than made again
    documents    -> papers: one already linked is updated in place; else one
                    already in the library is found the way the Zotero import
                    finds it (its PRMA key, its DOI, else title + year + first
                    author, app/library/transfer.py) and updated by the same
                    rule; else a new paper
    notes field  -> a child note, kept up to date
    files        -> attachments whose file is downloaded only when first
                    wanted (app/library/native.py ensure_pdf); a PDF is not
                    added to a paper that already has one
    annotations  -> notes (Mendeley's text notes), or Zotero annotations on
                    the paper's PDF (highlights and sticky notes)
    deletions    -> counted, never applied: a paper deleted in Mendeley stays

Every record made is linked to its Mendeley id (app/mendeley/account.py).
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any, Callable

from app.core.db import Store
from app.library import zotero_rdf
from app.library.native import NativeLibrary
from app.library.remote import safe_name
from app.library.transfer import (  # noqa: PLC2701 -- the Zotero import's own matching
    _Library, _new_key, _norm, _tag_set, _title_key, merge_paper, same_paper,
)
from app.library.zotero import normalize_doi
from app.mendeley import account
from app.mendeley.client import Client, stamp

FETCH_SCHEME = "mendeley"
BATCH = 100
# A poll asks for what changed since a little before the last one started,
# so nothing modified while a sync ran is missed. Updates are idempotent.
OVERLAP_SECONDS = 600

TYPES = {
    "journal": "journalArticle", "book": "book", "generic": "document", "book_section": "bookSection",
    "conference_proceedings": "conferencePaper", "working_paper": "report", "report": "report",
    "web_page": "webpage", "thesis": "thesis", "magazine_article": "magazineArticle", "statute": "statute",
    "patent": "patent", "newspaper_article": "newspaperArticle", "computer_program": "computerProgram",
    "hearing": "hearing", "television_broadcast": "tvBroadcast", "encyclopedia_article": "encyclopediaArticle",
    "case": "case", "film": "film", "bill": "bill",
}
SOURCE_FIELD = {
    "journalArticle": "publicationTitle", "magazineArticle": "publicationTitle",
    "newspaperArticle": "publicationTitle", "bookSection": "bookTitle", "conferencePaper": "proceedingsTitle",
    "webpage": "websiteTitle", "encyclopediaArticle": "encyclopediaTitle",
}
DEFAULT_COLOR = "#ffd400"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso(value: Any) -> str:
    """Mendeley's 2026-07-10T10:13:42.370Z as Zotero's 2026-07-10T10:13:42Z."""
    text = str(value or "")
    return text[:19] + "Z" if len(text) >= 19 and text[4] == "-" else ""


def _text(value: Any) -> str:
    return str(value or "").strip()


def _creators(people: Any, kind: str) -> list[dict[str, str]]:
    out = []
    for person in people or []:
        if not isinstance(person, dict):
            continue
        first, last = _text(person.get("first_name")), _text(person.get("last_name"))
        if last or first:
            out.append({"creatorType": kind, "firstName": first, "lastName": last or first})
    return out


def to_zotero(doc: dict[str, Any]) -> dict[str, Any]:
    """A Mendeley document as Zotero item JSON (no key, collections or
    children)."""
    kind = TYPES.get(str(doc.get("type") or ""), "document")
    data: dict[str, Any] = {"itemType": kind, "title": _text(doc.get("title"))}
    year, month, day = doc.get("year"), doc.get("month"), doc.get("day")
    if isinstance(year, int) and year > 0:
        date = f"{year:04d}"
        if isinstance(month, int) and 1 <= month <= 12:
            date += f"-{month:02d}"
            if isinstance(day, int) and 1 <= day <= 31:
                date += f"-{day:02d}"
        data["date"] = date
    data["creators"] = _creators(doc.get("authors"), "author") + _creators(doc.get("editors"), "editor")
    if _text(doc.get("abstract")):
        data["abstractNote"] = _text(doc.get("abstract"))
    if _text(doc.get("source")):
        data[SOURCE_FIELD.get(kind, "publicationTitle")] = _text(doc.get("source"))
    for name, field_name in (("volume", "volume"), ("issue", "issue"), ("pages", "pages"), ("publisher", "publisher"),
                             ("city", "place"), ("edition", "edition"), ("series", "series"), ("language", "language"),
                             ("short_title", "shortTitle"), ("institution", "institution"), ("department", "department")):
        value = _text(doc.get(name))
        if value and value.lower() != "n/a":
            data[field_name] = value
    ids = doc.get("identifiers") if isinstance(doc.get("identifiers"), dict) else {}
    extra: list[str] = []
    doi = normalize_doi(ids.get("doi"))
    if doi:
        data["DOI"] = doi
    if _text(ids.get("isbn")):
        data["ISBN"] = _text(ids.get("isbn"))
    if _text(ids.get("issn")):
        data["ISSN"] = _text(ids.get("issn"))
    for name, label in (("pmid", "PMID"), ("arxiv", "arXiv"), ("pui", "PUI"), ("scopus", "Scopus")):
        if _text(ids.get(name)):
            extra.append(f"{label}: {_text(ids.get(name))}")
    if extra:
        data["extra"] = "\n".join(extra)
    for site in doc.get("websites") or []:
        if isinstance(site, str) and site.startswith(("http://", "https://")):
            data["url"] = site
            break
    if _text(doc.get("accessed")):
        data["accessDate"] = _text(doc.get("accessed"))
    tags = {t: 0 for t in (doc.get("tags") or []) if isinstance(t, str) and t.strip()}
    for keyword in doc.get("keywords") or []:
        if isinstance(keyword, str) and keyword.strip():
            tags.setdefault(keyword, 1)
    if doc.get("starred"):
        tags.setdefault("starred", 0)
    data["tags"] = [{"tag": t.strip(), "type": kind_} for t, kind_ in tags.items()] if tags else []
    if _iso(doc.get("created")):
        data["dateAdded"] = _iso(doc.get("created"))
    return data


MENDELEY_TYPES = {zotero: mendeley for mendeley, zotero in TYPES.items()} | {"report": "report", "document": "generic"}
# Mendeley's plain text fields and the Zotero field each one is.
SIMPLE_FIELDS = (("volume", "volume"), ("issue", "issue"), ("pages", "pages"), ("publisher", "publisher"),
                 ("city", "place"), ("edition", "edition"), ("series", "series"), ("language", "language"),
                 ("short_title", "shortTitle"), ("institution", "institution"), ("department", "department"))
EXTRA_IDS = (("pmid", "PMID"), ("arxiv", "arXiv"), ("pui", "PUI"), ("scopus", "Scopus"))


def _people(creators: Any, kind: str) -> list[dict[str, str]]:
    out = []
    for person in creators or []:
        if not isinstance(person, dict) or person.get("creatorType", "author") != kind:
            continue
        last = _text(person.get("lastName")) or _text(person.get("name"))
        first = _text(person.get("firstName"))
        if last or first:
            out.append({"first_name": first, "last_name": last or first})
    return out


def from_zotero(data: dict[str, Any]) -> dict[str, Any]:
    """A paper's Zotero item JSON as a Mendeley document's fields: the
    inverse of to_zotero, for what Mendeley has a place for. Fields with no
    place there (and any Extra line other than its identifiers) are left
    out."""
    import re

    kind = str(data.get("itemType") or "")
    doc: dict[str, Any] = {"type": MENDELEY_TYPES.get(kind, "generic"), "title": _text(data.get("title"))}
    date = _text(data.get("date"))
    iso = re.match(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", date)
    found = iso or re.search(r"\b(\d{4})\b", date)
    if found and int(found.group(1)) > 0:
        doc["year"] = int(found.group(1))
        if iso and iso.group(2) and 1 <= int(iso.group(2)) <= 12:
            doc["month"] = int(iso.group(2))
            if iso.group(3) and 1 <= int(iso.group(3)) <= 31:
                doc["day"] = int(iso.group(3))
    doc["authors"] = _people(data.get("creators"), "author")
    editors = _people(data.get("creators"), "editor")
    if editors:
        doc["editors"] = editors
    if _text(data.get("abstractNote")):
        doc["abstract"] = _text(data.get("abstractNote"))
    source = _text(data.get(SOURCE_FIELD.get(kind, "publicationTitle")))
    if source:
        doc["source"] = source
    for name, field_name in SIMPLE_FIELDS:
        if _text(data.get(field_name)):
            doc[name] = _text(data.get(field_name))
    ids: dict[str, str] = {}
    doi = normalize_doi(data.get("DOI"))
    if doi:
        ids["doi"] = doi
    for name, field_name in (("isbn", "ISBN"), ("issn", "ISSN")):
        if _text(data.get(field_name)):
            ids[name] = _text(data.get(field_name))
    labels = {label.lower(): name for name, label in EXTRA_IDS}
    for line in str(data.get("extra") or "").splitlines():
        label, _, value = line.partition(":")
        name = labels.get(label.strip().lower())
        if name and value.strip():
            ids.setdefault(name, value.strip())
    if ids:
        doc["identifiers"] = ids
    if _text(data.get("url")).startswith(("http://", "https://")):
        doc["websites"] = [_text(data.get("url"))]
    if _text(data.get("accessDate")):
        doc["accessed"] = _text(data.get("accessDate"))[:10]
    tags, keywords = [], []
    for tag in data.get("tags") or []:
        name = _text(tag.get("tag")) if isinstance(tag, dict) else ""
        if not name:
            continue
        if name == "starred" and not tag.get("type"):
            doc["starred"] = True
        elif tag.get("type") == 1:
            keywords.append(name)
        else:
            tags.append(name)
    if tags:
        doc["tags"] = tags
    if keywords:
        doc["keywords"] = keywords
    return doc


def shared(data: dict[str, Any]) -> dict[str, Any]:
    """The part of a paper both sides hold, in one comparable form: what
    Mendeley would give back for it. Two papers with equal shared() agree
    as far as a sync can tell. Tags compare by name, in any order."""
    out = to_zotero(from_zotero(data))
    out.pop("dateAdded", None)
    out["tags"] = sorted({str(t["tag"]) for t in out.get("tags") or []})
    out["creators"] = [[c["creatorType"], c["firstName"], c["lastName"]] for c in out.get("creators") or []]
    return {name: value for name, value in out.items() if value not in ("", None, [])}


def changed(now: dict[str, Any], base: dict[str, Any]) -> set[str]:
    """The fields of two shared() forms that differ."""
    return {name for name in set(now) | set(base) if now.get(name) != base.get(name)}


def _note_html(text: str) -> str:
    """Mendeley notes are HTML already; plain text is kept as paragraphs."""
    text = text.strip()
    if text.startswith("<"):
        return text
    from html import escape

    return "".join(f"<p>{escape(line)}</p>" for line in text.splitlines() if line.strip())


def _position(positions: Any) -> tuple[int, str]:
    """(page, Zotero annotationPosition) from Mendeley's boxes."""
    rects, page = [], 0
    for box in positions or []:
        if not isinstance(box, dict):
            continue
        try:
            top, bottom = box["top_left"], box["bottom_right"]
            xs, ys = (float(top["x"]), float(bottom["x"])), (float(top["y"]), float(bottom["y"]))
        except (KeyError, TypeError, ValueError):
            continue
        page = page or int(box.get("page") or 1)
        rects.append([min(xs), min(ys), max(xs), max(ys)])
    page = max(page, 1)
    return page, json.dumps({"pageIndex": page - 1, "rects": rects}, separators=(",", ":"))


# Fields an import never fills on a paper that was here before it: what the
# paper is, when it came, where it is filed, and its DOI (the key a paper's
# worked-out content is kept under).
NOT_FILLED = frozenset({"itemType", "title", "key", "tags", "creators", "collections", "dateAdded",
                        "dateModified", "relations", "DOI"})


def fill_paper(existing: dict[str, Any], data: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """A paper that was here before, with only what it lacks taken from
    Mendeley's copy: empty fields (in the paper's own item type's field, so
    a source goes in a book section's bookTitle), authors when it has none,
    and tags it does not have. Returns the paper and the fields filled."""
    filled = dict(existing)
    changed: list[str] = []
    kind = str(existing.get("itemType") or "")
    known = zotero_rdf.fields_of(kind)
    for name, value in data.items():
        if name in NOT_FILLED or value in ("", None, [], {}):
            continue
        target = zotero_rdf.field_for(kind, name) if known else name
        if not target or str(filled.get(target) or "").strip():
            continue
        filled[target] = value
        changed.append(target)
    if data.get("creators") and not existing.get("creators"):
        filled["creators"] = data["creators"]
        changed.append("creators")
    have = [t for t in existing.get("tags") or [] if isinstance(t, dict)]
    seen = {str(t.get("tag") or "") for t in have}
    more = [t for t in data.get("tags") or [] if t["tag"] not in seen]
    if more:
        filled["tags"] = have + more
        changed.append("tags")
    return filled, changed


def take_fields(existing: dict[str, Any], data: dict[str, Any], names: set[str]) -> dict[str, Any]:
    """A paper with the named shared() fields taken from Mendeley's copy
    (to_zotero's data), each in the paper's own item type's field. A field
    Mendeley no longer has is emptied here. The DOI of a paper that has one
    never changes (its worked-out content is kept under it), nor does its
    item type."""
    out = dict(existing)
    kind = str(existing.get("itemType") or "")
    known = zotero_rdf.fields_of(kind)
    for name in names:
        if name == "itemType" or (name == "DOI" and existing.get("DOI")):
            continue
        if name == "tags":
            have = {str(t.get("tag") or ""): t for t in existing.get("tags") or [] if isinstance(t, dict)}
            out["tags"] = [have.get(t["tag"], t) for t in data.get("tags") or []]
            continue
        if name == "creators":
            out["creators"] = list(data.get("creators") or [])
            continue
        target = (zotero_rdf.field_for(kind, name) if known else name) or name
        value = data.get(name)
        if value in (None, ""):
            out.pop(target, None)
        else:
            out[target] = value
    return out


def _short_authors(creators: list[dict[str, str]]) -> str:
    names = [c.get("lastName") or c.get("firstName") or "" for c in creators if c.get("creatorType") == "author"]
    names = [n for n in names if n]
    if len(names) > 2:
        return f"{names[0]} et al."
    return " & ".join(names)


class _Run:
    """One pass over a Mendeley account. With apply False nothing is
    written, to the library or the links: the run keeps what it would do,
    paper by paper and folder by folder (the preview)."""

    def __init__(self, native: NativeLibrary, store: Store, user_id: int, client: Client,
                 log: Callable[[str], None], cancelled: Callable[[], bool],
                 apply: bool = True, choices: account.Choices | None = None,
                 two_way: account.TwoWay | None = None) -> None:
        self.native, self.store, self.user_id, self.client = native, store, user_id, client
        self.log, self.cancelled = log, cancelled
        self.apply = apply
        self.choices = choices or account.Choices()
        # Two-way sync's rules apply only once its first push was approved
        # (a push preview acts as if it were).
        self.two_way = two_way or account.TwoWay()
        # Papers edited on both sides that wait for their user, by document id.
        self.held = account.conflicts(store, user_id)
        self.new_conflicts: dict[str, dict[str, Any]] = {}
        self.resolved_conflicts: list[str] = []
        # Which documents each folder holds (file_papers), and each file's hash.
        self.members: dict[str, set[str]] = {}
        self.file_hashes: dict[str, str] = {}
        self.lib = _Library(native)
        self.links = account.links(store, user_id)
        self.dois = {doi.lower(): key for doi, key in self.lib.by_doi.items()}
        # The collections there were before this run, for the preview's choices.
        self.collection_list = sorted(
            ({"key": key, "path": " / ".join(self.lib._path(key))}  # noqa: SLF001
             for key, data in self.lib.collections.items() if not data.get("deleted")),
            key=lambda c: c["path"].lower())
        # Two Mendeley documents can be one paper here (a duplicate in
        # Mendeley): the same one of them, the lowest id, gives the paper its
        # fields every time, or the two would overwrite each other at every
        # sync. The other still brings its notes, files and folders.
        self.owners: dict[str, str] = {}
        for mendeley_id, row in self.links.items():
            if row.get("kind") == "document":
                key = str(row.get("key") or "")
                self.owners[key] = min(self.owners.get(key, mendeley_id), mendeley_id)
        # What each paper is to this account: "new" (added by this run),
        # "mendeley" (added by an earlier one), "existing" (here before).
        self.kinds: dict[str, str] = {}
        # Papers this run leaves exactly as they are (the choices say so).
        self.untouched: set[str] = set()
        # When each document of this run was created in Mendeley (for future).
        self.created: dict[str, str] = {}
        self.now = _now()
        self.records: list[tuple[str, dict[str, Any]]] = []
        self.new_links: dict[str, dict[str, Any]] = {}
        self.files: dict[str, dict[str, Any]] = {}
        self.rows: dict[str, dict[str, Any]] = {}
        self.folder_rows: list[dict[str, Any]] = []
        self.report: dict[str, Any] = {
            "papers": 0, "new": 0, "updated": 0, "unchanged": 0,
            "matched_by": {"link": 0, "prma_key": 0, "doi": 0, "title": 0},
            "notes_new": 0, "notes_updated": 0, "annotations_new": 0, "files_new": 0, "files_linked": 0,
            "collections_new": 0, "filed": 0, "deleted_upstream": 0, "skipped": 0, "duplicates": 0,
            "not_added": 0, "left_alone": 0, "skipped_by_you": 0,
            "conflicts": 0, "conflicts_resolved": 0, "here_newer": 0, "trashed_here": 0, "restored_here": 0,
            "unfiled_here": 0,
        }

    # -- bookkeeping ---------------------------------------------------------

    def link(self, mendeley_id: str, kind: str, key: str, modified: str = "", **more: Any) -> None:
        # What the link knew before (two-way sync's bases, trashed) stays
        # unless it is given again.
        before = self.links.get(mendeley_id) or {}
        kept = before if before.get("key") == key else {}
        row = {**kept, "kind": kind, "key": key, "modified": modified, **more}
        self.links[mendeley_id] = row
        self.new_links[mendeley_id] = row

    def linked(self, mendeley_id: str) -> str:
        """The live record a Mendeley id became, or ""."""
        key = str((self.links.get(mendeley_id) or {}).get("key") or "")
        return key if key in self.lib.items or key in self.lib.collections else ""

    def paper_of(self, doc_id: str) -> str:
        """The paper a document's notes, files and folders go to, or ""."""
        key = self.linked(doc_id)
        return "" if key in self.untouched else key

    def row(self, doc_id: str) -> dict[str, Any] | None:
        return self.rows.get(doc_id)

    def write(self, key: str, data: dict[str, Any]) -> None:
        self.lib.items[key] = data
        parent = str(data.get("parentItem") or "")
        if parent and key not in self.lib.children.get(parent, []):
            self.lib.children.setdefault(parent, []).append(key)
        if not self.apply:
            return
        self.records.append((key, data))
        if len(self.records) >= BATCH:
            self.flush()

    def flush(self) -> None:
        if not self.apply:
            self.records, self.files, self.new_links = [], {}, {}
            self.resolved_conflicts = []
            for doc_id, record in self.new_conflicts.items():
                self.held[doc_id] = record
            self.new_conflicts = {}
            return
        if self.records:
            parents = [r for r in self.records if not r[1].get("parentItem")]
            children = [r for r in self.records if r[1].get("parentItem")]
            self.native.put_records([], parents + children)
            self.records = []
        if self.files:
            self.native.put_files(self.files)
            self.files = {}
        account.put_links(self.store, self.user_id, self.new_links)
        self.new_links = {}
        account.put_conflicts(self.store, self.user_id, self.new_conflicts)
        self.new_conflicts = {}
        account.drop_conflicts(self.store, self.user_id, self.resolved_conflicts)
        self.resolved_conflicts = []

    def children(self, key: str, kind: str) -> list[tuple[str, dict[str, Any]]]:
        return [(c, self.lib.items[c]) for c in self.lib.children.get(key, [])
                if c in self.lib.items and self.lib.items[c].get("itemType") == kind and not self.lib.items[c].get("deleted")]

    def left_out(self, doc_id: str, kind: str) -> str:
        """Why the choices leave a document out ("" when they do not): the
        report's count for it."""
        if doc_id in self.choices.unticked:
            return "skipped_by_you"
        papers = self.choices.papers
        if papers == "none" or (papers == "future" and doc_id in self.created
                                and self.created[doc_id] < _iso(self.choices.since)):
            # A document not in this run (a copy's owner from an earlier
            # one) was let in then.
            return "not_added" if kind == "new" else "left_alone"
        if self.choices.papers == "have" and kind == "new":
            return "not_added"
        if self.choices.papers == "missing" and kind == "existing":
            return "left_alone"
        return ""

    # -- folders -------------------------------------------------------------

    def folders(self) -> dict[str, str]:
        """Each Mendeley folder's collection key, "" for one left out.

        A folder goes where its choice says: an existing collection, a new
        one (made once, then kept: its link says it was made here), or
        nowhere. With no choice: where it went before, else the collection
        at the same path, else a new one. A new collection sits under its
        parent folder's collection."""
        listed = {str(f.get("id") or ""): f for f in self.client.folders() if f.get("id")}
        keys: dict[str, str] = {}
        made: list[tuple[str, dict[str, Any]]] = []
        rows: dict[str, dict[str, Any]] = {}

        def live(key: str) -> bool:
            return bool(key) and key in self.lib.collections and not self.lib.collections[key].get("deleted")

        def place(folder_id: str, seen: frozenset[str] = frozenset()) -> str:
            if folder_id in keys:
                return keys[folder_id]
            folder = listed[folder_id]
            name = _text(folder.get("name")) or "Untitled"
            parent_id = str(folder.get("parent_id") or "")
            parent = place(parent_id, seen | {folder_id}) if parent_id in listed and parent_id not in seen else ""
            link_id = "folder:" + folder_id
            link = self.links.get(link_id) or {}
            before = self.linked(link_id)
            ours = before if before and link.get("made", True) else ""
            path = (self.lib._path(parent) if parent else ()) + (name,)  # noqa: SLF001
            same = self.lib.collection_paths.get(path, "")
            same = same if live(same) else ""
            choice = self.choices.folders.get(folder_id, "")
            if self.choices.papers == "none":
                choice = account.FOLDER_SKIP  # no papers come, so no collections for them
            if choice and choice not in (account.FOLDER_NEW, account.FOLDER_SKIP) and not live(choice):
                choice = ""  # a collection since deleted: as if no choice was made
            suggested = before if live(before) else (same or account.FOLDER_NEW)
            key = ""
            if choice == account.FOLDER_SKIP:
                pass
            elif choice and choice != account.FOLDER_NEW:
                key = choice
                if before != key:
                    self.link(link_id, "folder", key, _text(folder.get("modified")), made=False)
            elif ours or (not choice and before):
                key = ours or before
                if ours:
                    data = dict(self.lib.collections[key])
                    want = dict(data, name=name, parentCollection=parent or False)
                    if want != data:
                        self.lib.collections[key] = want
                        made.append((key, want))
            elif not choice and same:
                key = same
                self.link(link_id, "folder", key, _text(folder.get("modified")), made=False)
            else:
                key = _new_key(self.lib.taken)
                data = {"key": key, "name": name, "parentCollection": parent or False}
                self.lib.collections[key] = data
                self.lib.collection_paths[path] = key
                made.append((key, data))
                self.report["collections_new"] += 1
                self.link(link_id, "folder", key, _text(folder.get("modified")), made=True)
            keys[folder_id] = key
            rows[folder_id] = {"id": folder_id, "name": name, "parent": parent_id if parent_id in listed else "",
                               "choice": choice, "suggested": suggested, "papers": 0}
            return key

        for folder_id in listed:
            place(folder_id)
        if made and self.apply:
            self.native.put_records(made, [])
        self.folder_keys = keys
        self.folder_rows = [rows[f] for f in listed]
        self.folder_index = rows
        return keys

    def file_papers(self, keys: dict[str, str]) -> None:
        """Folder membership: a paper is added to its folders' collections,
        never taken out of one."""
        for folder_id, collection in keys.items():
            for doc_id in self.client.folder_documents(folder_id):
                self.members.setdefault(folder_id, set()).add(doc_id)
                self.folder_index[folder_id]["papers"] += 1
                row = self.row(doc_id)
                if row is not None:
                    row["folders"].append(folder_id)
                key = self.paper_of(doc_id)
                if not key or not collection:
                    continue
                data = self.lib.items[key]
                have = list(data.get("collections") or [])
                if collection in have:
                    continue
                self.write(key, dict(data, collections=have + [collection], dateModified=self.now))
                self.report["filed"] += 1
                if row is not None:
                    row["filed"] += 1

    # -- documents -----------------------------------------------------------

    def document(self, doc: dict[str, Any]) -> None:
        doc_id = str(doc.get("id") or "")
        if not doc_id:
            return
        data = to_zotero(doc)
        if not data["title"] and not data.get("DOI"):
            self.report["skipped"] += 1
            return
        self.report["papers"] += 1
        modified = _text(doc.get("last_modified"))
        # A document with no date counts as old: future never takes it.
        self.created[doc_id] = _iso(doc.get("created")) or "0"
        row = self.rows[doc_id] = {
            "id": doc_id, "title": data["title"], "authors": _short_authors(data["creators"]),
            "year": str(data.get("date") or "")[:4], "created": self.created[doc_id], "kind": "", "action": "", "key": "", "matched": "",
            "fields": [], "notes": 0, "pdfs": 0, "highlights": 0, "folders": [], "filed": 0,
        }
        key, how = self.linked(doc_id), "link"
        if not key and doc_id in self.links:
            # Linked once, but the paper was deleted here for good: leave it.
            self.report["skipped"] += 1
            row.update(kind="deleted", action="none")
            return
        if not key:
            key, how = self.lib.match(zotero_rdf.ParsedItem(resource=doc_id, data=data))
        if not key and data.get("DOI"):
            # DOIs are the same whatever their case.
            key, how = self.dois.get(str(data["DOI"]).lower(), ""), "doi"
        existing = self.lib.items.get(key) if key else None
        if existing is None:
            kind = "new"
        else:
            added = how == "link" and bool((self.links.get(doc_id) or {}).get("added"))
            kind = self.kinds.get(key) or ("mendeley" if added else "existing")
            row.update(key=key, matched=str(existing.get("title") or ""))
        row["kind"] = kind

        if existing is not None:
            owner = min(self.owners.get(key, doc_id), doc_id)
            self.owners[key] = owner
            if owner != doc_id:
                # Another copy in Mendeley: it follows its paper's owner.
                row["kind"] = "duplicate"
                if key in self.untouched or self.left_out(owner, kind):
                    row["action"] = "none"
                    return
                self.report["duplicates"] += 1
                row["action"] = "duplicate"
                self.link(doc_id, "document", key, modified, added=kind != "existing")
                self._notes_field(doc, doc_id, key, modified)
                return

        why = self.left_out(doc_id, kind)
        if why:
            self.report[why] += 1
            row["action"] = "none"
            if existing is not None:
                self.untouched.add(key)
            return

        if existing is not None:
            self.report["matched_by"][how] += 1
            self.kinds[key] = kind
            if self.two_way.on and how == "link" and "base_there" in (self.links.get(doc_id) or {}):
                self.two_way_document(doc, doc_id, key, existing, data, row, modified)
                self._notes_field(doc, doc_id, key, modified)
                return
            if kind == "mendeley":
                # A paper this import added: Mendeley's changes to it come too.
                merged, fields = self._mendeley_wins(existing, data, key)
            else:
                merged, fields = fill_paper(existing, data)
            row["fields"] = fields
            if not fields or same_paper(merged, existing):
                self.report["unchanged"] += 1
                row["action"] = "same"
            else:
                merged["dateModified"] = self.now
                self.write(key, merged)
                self.report["updated"] += 1
                row["action"] = "fill"
            self.link(doc_id, "document", key, modified, added=kind == "mendeley", **self.bases(merged, data))
        else:
            key = _new_key(self.lib.taken)
            merged = dict(data, key=key, collections=[], dateModified=self.now)
            merged.setdefault("dateAdded", self.now)
            self.write(key, merged)
            self.owners[key] = doc_id
            self.kinds[key] = "new"
            self.report["new"] += 1
            row.update(action="add", key=key)
            title = _title_key(merged)
            if title:
                self.lib.by_title.setdefault(title, key)
            if merged.get("DOI"):
                self.lib.by_doi.setdefault(str(merged["DOI"]), key)
                self.dois.setdefault(str(merged["DOI"]).lower(), key)
            self.link(doc_id, "document", key, modified, added=True, **self.bases(merged, data))
        self._notes_field(doc, doc_id, key, modified)

    # -- two-way sync (Mendeley 3) -------------------------------------------

    def bases(self, here: dict[str, Any], there: dict[str, Any]) -> dict[str, Any]:
        """A document link's record of the two sides agreeing now (only
        kept once two-way sync is on)."""
        if not self.two_way.on:
            return {}
        return {"base_here": shared(here), "base_there": shared(there)}

    def two_way_document(self, doc: dict[str, Any], doc_id: str, key: str, existing: dict[str, Any],
                         data: dict[str, Any], row: dict[str, Any], modified: str) -> None:
        """A linked document while two-way sync is on: only what changed in
        Mendeley since the two sides last agreed comes here, and a field
        changed on both sides goes by the conflicts setting."""
        link = self.links.get(doc_id) or {}
        base_here, base_there = dict(link.get("base_here") or {}), dict(link.get("base_there") or {})
        mine, theirs = shared(existing), shared(data)
        here, there = changed(mine, base_here), changed(theirs, base_there)
        if doc_id in self.held:
            # Waiting for its user: keep Mendeley's newest copy for the choice.
            if there and str(self.held[doc_id].get("modified") or "") != modified:
                self.hold(doc, doc_id, key, existing, data, set(self.held[doc_id].get("fields") or {}) | (here & there), modified)
            row["action"] = "held"
            return
        if not there:
            self.report["here_newer" if here else "unchanged"] += 1
            row["action"] = "here" if here else "same"
            self.link(doc_id, "document", key, modified)
            return
        overlap = {name for name in here & there if mine.get(name) != theirs.get(name)}
        policy = self.two_way.conflicts
        if overlap and policy == "hold":
            self.hold(doc, doc_id, key, existing, data, overlap, modified)
            row.update(action="held", fields=sorted(overlap))
            return
        held = overlap if policy == "merge" else set()
        take = (there - overlap) | (overlap if policy == "mendeley" else set())
        updated = take_fields(existing, data, take)
        new_here = shared(updated)
        for name in (here - take) | held:
            # Still to go up (or still held): the agreed value stays as it was.
            if name in base_here:
                new_here[name] = base_here[name]
            else:
                new_here.pop(name, None)
        new_there = dict(theirs)
        for name in held:
            if name in base_there:
                new_there[name] = base_there[name]
            else:
                new_there.pop(name, None)
        row["fields"] = sorted(take)
        if same_paper(updated, existing):
            self.report["unchanged"] += 1
            row["action"] = "same"
        else:
            updated["dateModified"] = self.now
            self.write(key, updated)
            self.report["updated"] += 1
            row["action"] = "update"
        if overlap:
            self.report["conflicts_resolved"] += 1
        self.link(doc_id, "document", key, modified, base_here=new_here, base_there=new_there)
        if held:
            self.hold(doc, doc_id, key, updated, data, held, modified)
            row["action"] = "held"

    def hold(self, doc: dict[str, Any], doc_id: str, key: str, existing: dict[str, Any], data: dict[str, Any],
             fields: set[str], modified: str) -> None:
        """Keeps a paper edited on both sides for its user to choose."""
        mine, theirs = shared(existing), shared(data)
        record = {"doc_id": doc_id, "key": key, "title": str(existing.get("title") or data.get("title") or ""),
                  "fields": {name: {"here": mine.get(name), "there": theirs.get(name)} for name in sorted(fields)},
                  "doc": doc, "modified": modified, "at": time.time()}
        if doc_id not in self.held:
            self.report["conflicts"] += 1
        self.held[doc_id] = record
        self.new_conflicts[doc_id] = record

    def _mendeley_wins(self, existing: dict[str, Any], data: dict[str, Any], key: str) -> tuple[dict[str, Any], list[str]]:
        data = dict(data)
        if existing.get("DOI"):
            # A paper's DOI is its key here: an import never changes it.
            data.pop("DOI", None)
        if data["tags"]:
            # Tags added here stay: Mendeley's are added to them.
            have = [t for t in existing.get("tags") or [] if isinstance(t, dict)]
            seen = {str(t.get("tag") or "") for t in have}
            data["tags"] = have + [t for t in data["tags"] if t["tag"] not in seen]
            if _tag_set(data["tags"]) == _tag_set(existing.get("tags")):
                data["tags"] = existing.get("tags")
        merged = merge_paper(existing, data, set(), key)
        fields = sorted(n for n in set(merged) | set(existing)
                        if n not in ("dateModified", "collections") and merged.get(n) != existing.get(n))
        return merged, fields

    def _notes_field(self, doc: dict[str, Any], doc_id: str, key: str, modified: str) -> None:
        notes = _text(doc.get("notes"))
        if notes:
            self.note("notes:" + doc_id, key, notes, modified, doc_id)

    def note(self, link_id: str, paper: str, text: str, modified: str, doc_id: str = "") -> None:
        html = _note_html(text)
        norm = _norm(html)
        if not norm:
            return
        key = self.linked(link_id)
        if key:
            data = self.lib.items[key]
            current = _norm(str(data.get("note") or ""))
            base = (self.links.get(link_id) or {}).get("base")
            if self.two_way.on and base is not None and current != norm:
                if norm == base:
                    return  # changed here only: the push sends it
                if current != base and self.two_way.conflicts != "mendeley":
                    if self.two_way.conflicts == "prma":
                        # Here wins: Mendeley's text is the agreed one now, so the push sends ours.
                        self.link(link_id, "note", key, modified, base=norm)
                        return
                    # Changed on both sides: both are kept. This note goes up
                    # as a new one, and Mendeley's comes here as another.
                    key = ""
            if key:
                if current != norm:
                    self.write(key, dict(data, note=html, dateModified=self.now))
                    self.report["notes_updated"] += 1
                if base != norm:
                    self.link(link_id, "note", key, modified, base=norm)
                return
        for child, data in self.children(paper, "note"):
            if _norm(str(data.get("note") or "")) == norm:
                self.link(link_id, "note", child, modified, base=norm)
                return
        key = _new_key(self.lib.taken)
        self.write(key, {"key": key, "itemType": "note", "note": html, "parentItem": paper, "tags": [],
                         "dateAdded": self.now, "dateModified": self.now})
        self.link(link_id, "note", key, modified, base=norm)
        self.report["notes_new"] += 1
        row = self.row(doc_id)
        if row is not None:
            row["notes"] += 1

    # -- files ---------------------------------------------------------------

    def file(self, entry: dict[str, Any]) -> None:
        file_id, doc_id = str(entry.get("id") or ""), str(entry.get("document_id") or "")
        if file_id and _text(entry.get("filehash")):
            self.file_hashes[file_id] = _text(entry.get("filehash"))
        if not file_id or ("file:" + file_id) in self.links:
            return
        paper = self.paper_of(doc_id)
        if not paper:
            return
        mime = _text(entry.get("mime_type")) or "application/octet-stream"
        name = safe_name(_text(entry.get("file_name")) or ("file.pdf" if mime == "application/pdf" else "file"))
        if mime == "application/pdf":
            for child, data in self.children(paper, "attachment"):
                held = self.native._attachments.get(child) or {}  # noqa: SLF001
                if data.get("contentType") == "application/pdf" and (held.get("ok") or held.get("fetch")):
                    self.link("file:" + file_id, "file", child, _text(entry.get("created")))
                    self.report["files_linked"] += 1
                    return
        key = _new_key(self.lib.taken)
        self.write(key, {"key": key, "itemType": "attachment", "linkMode": "imported_file", "parentItem": paper,
                         "title": name, "filename": name, "contentType": mime, "tags": [],
                         "dateAdded": _iso(entry.get("created")) or self.now, "dateModified": self.now})
        filehash = "".join(c for c in _text(entry.get("filehash")).lower() if c in "0123456789abcdef")[:40]
        created = _iso(entry.get("created"))
        mtime = int(datetime.strptime(created, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() * 1000) if created else 0
        self.files[key] = {"md5": "", "dir": "mendeley-" + (filehash or file_id.replace("-", "")[:32]),
                           "size": int(entry.get("size") or 0), "mtime": mtime, "name": name, "ok": False,
                           "fetch": f"{FETCH_SCHEME}:{self.user_id}:{file_id}", "updated": self.now}
        self.link("file:" + file_id, "file", key, _text(entry.get("created")), filehash=_text(entry.get("filehash")))
        self.report["files_new"] += 1
        row = self.row(doc_id)
        if row is not None:
            row["pdfs"] += 1

    # -- annotations ---------------------------------------------------------

    def annotation(self, entry: dict[str, Any]) -> None:
        ann_id, doc_id = str(entry.get("id") or ""), str(entry.get("document_id") or "")
        paper = self.paper_of(doc_id)
        if not ann_id or not paper:
            return
        kind, text = _text(entry.get("type")), _text(entry.get("text"))
        modified = _text(entry.get("last_modified"))
        if kind == "note" or not entry.get("positions"):
            if text:
                self.note("ann:" + ann_id, paper, text, modified, doc_id)
            return
        pdf = ""
        file_id = _text(entry.get("file_id")) or _text(entry.get("filehash"))
        for mendeley_id, row in self.links.items():
            if row.get("kind") == "file" and (not file_id or mendeley_id == "file:" + file_id):
                key = str(row.get("key") or "")
                if self.lib.items.get(key, {}).get("parentItem") == paper:
                    pdf = key
                    break
        if not pdf:
            if text:
                self.note("ann:" + ann_id, paper, text, modified, doc_id)
            return
        page, position = _position(entry.get("positions"))
        color, rgb = DEFAULT_COLOR, entry.get("color")
        if isinstance(rgb, dict):
            try:
                color = "#{:02x}{:02x}{:02x}".format(*(max(0, min(255, int(rgb[c]))) for c in "rgb"))
            except (KeyError, TypeError, ValueError):
                pass
        data = {"itemType": "annotation", "parentItem": pdf,
                "annotationType": "highlight" if kind == "highlight" else "note",
                "annotationText": "", "annotationComment": text, "annotationColor": color,
                "annotationPageLabel": str(page), "annotationSortIndex": f"{page - 1:05d}|000000|00000",
                "annotationPosition": position, "tags": []}
        key = self.linked("ann:" + ann_id)
        if key:
            current = self.lib.items[key]
            base = (self.links.get("ann:" + ann_id) or {}).get("base")
            mine = str(current.get("annotationComment") or "")
            if self.two_way.on and base is not None and mine != base and (
                    text == base or self.two_way.conflicts != "mendeley"):
                # The comment changed here (and Mendeley's did not, or here
                # wins a tie): the push sends it.
                data["annotationComment"] = mine
            want = dict(current, **data)
            if want != current:
                self.write(key, dict(want, dateModified=self.now))
            if base is None or (base != text and data["annotationComment"] == text):
                self.link("ann:" + ann_id, "annotation", key, modified, base=text)
            return
        key = _new_key(self.lib.taken)
        self.write(key, dict(data, key=key, dateAdded=self.now, dateModified=self.now))
        self.link("ann:" + ann_id, "annotation", key, modified, base=text)
        self.report["annotations_new"] += 1
        row = self.row(doc_id)
        if row is not None:
            row["highlights"] += 1


def sync(native: NativeLibrary, store: Store, user_id: int, client: Client,
         log: Callable[[str], None] = lambda _: None, cancelled: Callable[[], bool] = lambda: False,
         apply: bool = True, choices: account.Choices | None = None, full: bool = False,
         two_way: account.TwoWay | None = None, trash: Any = None, pull: bool = True,
         push: bool = True) -> dict[str, Any]:
    """One sync of the user's Mendeley account into native, by the choices
    given (else the account's own). full asks Mendeley for everything rather
    than what changed since the last sync. The report:
    {papers, new, updated, unchanged, matched_by, notes_new, notes_updated,
    annotations_new, files_new, files_linked, collections_new, filed,
    deleted_upstream, skipped, duplicates, not_added, left_alone,
    skipped_by_you, first, stopped}, and once two-way sync is on (two_way,
    else the account's own settings) the push's counts too
    (app/mendeley/push.py). pull False reads only what the push needs
    (Push now); push False sends nothing (Pull now). trash is the library's
    trash (push.TrashBridge), for the deletions setting.

    Without apply nothing is written, the cursors included, and the report
    also holds the preview: rows (one per document: what it is here and
    what the run would do to it), folders (the tree, each folder's choice
    and suggestion) and collections (the library's, to choose from)."""
    started = time.time()
    # The library as it is now, written by this process or another (a
    # two-way sync must not push or overwrite from an old copy).
    native.stamp()
    record = store.get(account.BUCKET_MENDELEY_ACCOUNTS, user_id) or {}
    if choices is None:
        choices = account.choices_of(record)
    if two_way is None:
        two_way = account.two_way_of(record)
    run = _Run(native, store, user_id, client, log, cancelled, apply, choices, two_way)
    if two_way.on and any(r.get("kind") == "document" and "base_there" not in r for r in run.links.values()):
        # Papers linked before two-way sync: one full read sets where the two agree.
        full = True
    since = "" if full else str(record.get("documents_since") or "")
    ann_since = "" if full else str(record.get("annotations_since") or "")
    deleted_since = str(record.get("deleted_since") or "")
    run.report["first"] = not since
    run.report["stopped"] = False

    if not pull:
        return _push_only(run, record, trash, full, push, started)
    log("folders")
    keys = run.folders()
    log("documents")
    docs: list[dict[str, Any]] = []
    for index, doc in enumerate(client.documents(since), 1):
        docs.append(doc)
        if index % 100 == 0:
            log(f"documents: {index}")
            if cancelled():
                run.report["stopped"] = True
                break
    # The lowest id first: of two copies of one paper, that one gives it its fields.
    docs.sort(key=lambda d: str(d.get("id") or ""))
    for doc in docs:
        run.document(doc)
    if not run.report["stopped"]:
        log("files")
        for entry in client.files():
            run.file(entry)
        run.flush()
        log("annotations")
        for entry in client.annotations(ann_since):
            run.annotation(entry)
        log("folder membership")
        run.file_papers(keys)
        if deleted_since and apply:
            run.report["deleted_upstream"] = sum(1 for d in client.deleted_documents(deleted_since)
                                                 if run.linked(str(d.get("id") or "")))
        if two_way.on:
            from app.mendeley.push import deletions_in

            log("trash")
            deletions_in(run, trash)
    run.flush()
    if apply and not run.report["stopped"]:
        cursor = stamp(started - OVERLAP_SECONDS)
        account.set_cursors(store, user_id, documents_since=cursor, annotations_since=cursor, deleted_since=cursor)
    if push and two_way.on and not run.report["stopped"]:
        _push(run, record, trash, full, started)
    if not apply:
        run.report["rows"] = list(run.rows.values())
        run.report["folders"] = run.folder_rows
        run.report["collections"] = run.collection_list
    return run.report


def _push(run: _Run, record: dict[str, Any], trash: Any, full: bool, started: float) -> None:
    from app.mendeley.push import Push

    pusher = Push(run, trash, full, str(record.get("push_last") or ""))
    pusher.go()
    run.report["pushed"] = True
    if run.apply:
        account.set_cursors(run.store, run.user_id,
                            push_last=datetime.fromtimestamp(started - OVERLAP_SECONDS, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    else:
        run.report["push_rows"] = list(pusher.rows.values())


def _push_only(run: _Run, record: dict[str, Any], trash: Any, full: bool, push: bool, started: float) -> dict[str, Any]:
    """Push now: what the push needs to know of Mendeley (which folder holds
    which document, the files' hashes), then the push; nothing pulled."""
    run.report["stopped"] = False
    run.report["first"] = False
    if push and run.two_way.on:
        run.log("folder membership")
        for mendeley_id, row in list(run.links.items()):
            if row.get("kind") == "folder" and mendeley_id.startswith("folder:"):
                folder_id = mendeley_id[len("folder:"):]
                run.members[folder_id] = set(run.client.folder_documents(folder_id))
        for entry in run.client.files():
            if _text(entry.get("id")) and _text(entry.get("filehash")):
                run.file_hashes[_text(entry["id"])] = _text(entry["filehash"])
        _push(run, record, trash, full, started)
    run.flush()
    return run.report
