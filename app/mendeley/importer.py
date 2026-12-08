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


class _Run:
    def __init__(self, native: NativeLibrary, store: Store, user_id: int, client: Client,
                 log: Callable[[str], None], cancelled: Callable[[], bool]) -> None:
        self.native, self.store, self.user_id, self.client = native, store, user_id, client
        self.log, self.cancelled = log, cancelled
        self.lib = _Library(native)
        self.links = account.links(store, user_id)
        self.dois = {doi.lower(): key for doi, key in self.lib.by_doi.items()}
        # Two Mendeley documents can be one paper here (a duplicate in
        # Mendeley): the same one of them, the lowest id, gives the paper its
        # fields every time, or the two would overwrite each other at every
        # sync. The other still brings its notes, files and folders.
        self.owners: dict[str, str] = {}
        for mendeley_id, row in self.links.items():
            if row.get("kind") == "document":
                key = str(row.get("key") or "")
                self.owners[key] = min(self.owners.get(key, mendeley_id), mendeley_id)
        self.now = _now()
        self.records: list[tuple[str, dict[str, Any]]] = []
        self.new_links: dict[str, dict[str, Any]] = {}
        self.files: dict[str, dict[str, Any]] = {}
        self.report: dict[str, Any] = {
            "papers": 0, "new": 0, "updated": 0, "unchanged": 0,
            "matched_by": {"link": 0, "prma_key": 0, "doi": 0, "title": 0},
            "notes_new": 0, "notes_updated": 0, "annotations_new": 0, "files_new": 0, "files_linked": 0,
            "collections_new": 0, "filed": 0, "deleted_upstream": 0, "skipped": 0, "duplicates": 0,
        }

    # -- bookkeeping ---------------------------------------------------------

    def link(self, mendeley_id: str, kind: str, key: str, modified: str = "") -> None:
        row = {"kind": kind, "key": key, "modified": modified}
        self.links[mendeley_id] = row
        self.new_links[mendeley_id] = row

    def linked(self, mendeley_id: str) -> str:
        """The live record a Mendeley id became, or ""."""
        key = str((self.links.get(mendeley_id) or {}).get("key") or "")
        return key if key in self.lib.items or key in self.lib.collections else ""

    def write(self, key: str, data: dict[str, Any]) -> None:
        self.lib.items[key] = data
        parent = str(data.get("parentItem") or "")
        if parent and key not in self.lib.children.get(parent, []):
            self.lib.children.setdefault(parent, []).append(key)
        self.records.append((key, data))
        if len(self.records) >= BATCH:
            self.flush()

    def flush(self) -> None:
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

    def children(self, key: str, kind: str) -> list[tuple[str, dict[str, Any]]]:
        return [(c, self.lib.items[c]) for c in self.lib.children.get(key, [])
                if c in self.lib.items and self.lib.items[c].get("itemType") == kind and not self.lib.items[c].get("deleted")]

    # -- folders -------------------------------------------------------------

    def folders(self) -> dict[str, str]:
        """Each Mendeley folder's collection key."""
        folders = {str(f.get("id") or ""): f for f in self.client.folders() if f.get("id")}
        keys: dict[str, str] = {}
        made: list[tuple[str, dict[str, Any]]] = []

        def place(folder_id: str, seen: frozenset[str] = frozenset()) -> str:
            if folder_id in keys:
                return keys[folder_id]
            folder = folders[folder_id]
            name = _text(folder.get("name")) or "Untitled"
            parent_id = str(folder.get("parent_id") or "")
            parent = place(parent_id, seen | {folder_id}) if parent_id in folders and parent_id not in seen else ""
            key = self.linked("folder:" + folder_id)
            if key:
                data = dict(self.lib.collections[key])
                want = dict(data, name=name, parentCollection=parent or False)
                if want != data:
                    self.lib.collections[key] = want
                    made.append((key, want))
            else:
                path = (self.lib._path(parent) if parent else ()) + (name,)  # noqa: SLF001
                key = self.lib.collection_paths.get(path, "")
                if not key:
                    key = _new_key(self.lib.taken)
                    data = {"key": key, "name": name, "parentCollection": parent or False}
                    self.lib.collections[key] = data
                    self.lib.collection_paths[path] = key
                    made.append((key, data))
                    self.report["collections_new"] += 1
                self.link("folder:" + folder_id, "folder", key, _text(folder.get("modified")))
            keys[folder_id] = key
            return key

        for folder_id in folders:
            place(folder_id)
        if made:
            self.native.put_records(made, [])
        self.folder_keys = keys
        return keys

    def file_papers(self, keys: dict[str, str]) -> None:
        """Folder membership: a paper is added to its folders' collections,
        never taken out of one."""
        for folder_id, collection in keys.items():
            for doc_id in self.client.folder_documents(folder_id):
                key = self.linked(doc_id)
                if not key:
                    continue
                data = self.lib.items[key]
                have = list(data.get("collections") or [])
                if collection in have:
                    continue
                self.write(key, dict(data, collections=have + [collection], dateModified=self.now))
                self.report["filed"] += 1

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
        key, how = self.linked(doc_id), "link"
        if not key and doc_id in self.links:
            # Linked once, but the paper was deleted here for good: leave it.
            self.report["skipped"] += 1
            return
        if not key:
            key, how = self.lib.match(zotero_rdf.ParsedItem(resource=doc_id, data=data))
        if not key and data.get("DOI"):
            # DOIs are the same whatever their case.
            key, how = self.dois.get(str(data["DOI"]).lower(), ""), "doi"
        existing = self.lib.items.get(key) if key else None
        if existing is not None:
            self.report["matched_by"][how] += 1
            owner = min(self.owners.get(key, doc_id), doc_id)
            self.owners[key] = owner
        if existing is not None and owner != doc_id:
            self.report["duplicates"] += 1
        elif existing is not None:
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
            if same_paper(merged, existing):
                self.report["unchanged"] += 1
            else:
                merged["dateModified"] = self.now
                self.write(key, merged)
                self.report["updated"] += 1
        else:
            key = _new_key(self.lib.taken)
            merged = dict(data, key=key, collections=[], dateModified=self.now)
            merged.setdefault("dateAdded", self.now)
            self.write(key, merged)
            self.owners[key] = doc_id
            self.report["new"] += 1
            title = _title_key(merged)
            if title:
                self.lib.by_title.setdefault(title, key)
            if merged.get("DOI"):
                self.lib.by_doi.setdefault(str(merged["DOI"]), key)
                self.dois.setdefault(str(merged["DOI"]).lower(), key)
        self.link(doc_id, "document", key, modified)
        notes = _text(doc.get("notes"))
        if notes:
            self.note("notes:" + doc_id, key, notes, modified)

    def note(self, link_id: str, paper: str, text: str, modified: str) -> None:
        html = _note_html(text)
        norm = _norm(html)
        if not norm:
            return
        key = self.linked(link_id)
        if key:
            data = self.lib.items[key]
            if _norm(str(data.get("note") or "")) != norm:
                self.write(key, dict(data, note=html, dateModified=self.now))
                self.report["notes_updated"] += 1
            return
        for child, data in self.children(paper, "note"):
            if _norm(str(data.get("note") or "")) == norm:
                self.link(link_id, "note", child, modified)
                return
        key = _new_key(self.lib.taken)
        self.write(key, {"key": key, "itemType": "note", "note": html, "parentItem": paper, "tags": [],
                         "dateAdded": self.now, "dateModified": self.now})
        self.link(link_id, "note", key, modified)
        self.report["notes_new"] += 1

    # -- files ---------------------------------------------------------------

    def file(self, entry: dict[str, Any]) -> None:
        file_id, doc_id = str(entry.get("id") or ""), str(entry.get("document_id") or "")
        if not file_id or ("file:" + file_id) in self.links:
            return
        paper = self.linked(doc_id)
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
        self.link("file:" + file_id, "file", key, _text(entry.get("created")))
        self.report["files_new"] += 1

    # -- annotations ---------------------------------------------------------

    def annotation(self, entry: dict[str, Any]) -> None:
        ann_id, doc_id = str(entry.get("id") or ""), str(entry.get("document_id") or "")
        paper = self.linked(doc_id)
        if not ann_id or not paper:
            return
        kind, text = _text(entry.get("type")), _text(entry.get("text"))
        modified = _text(entry.get("last_modified"))
        if kind == "note" or not entry.get("positions"):
            if text:
                self.note("ann:" + ann_id, paper, text, modified)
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
                self.note("ann:" + ann_id, paper, text, modified)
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
            want = dict(current, **data)
            if want != current:
                self.write(key, dict(want, dateModified=self.now))
            return
        key = _new_key(self.lib.taken)
        self.write(key, dict(data, key=key, dateAdded=self.now, dateModified=self.now))
        self.link("ann:" + ann_id, "annotation", key, modified)
        self.report["annotations_new"] += 1


def sync(native: NativeLibrary, store: Store, user_id: int, client: Client,
         log: Callable[[str], None] = lambda _: None, cancelled: Callable[[], bool] = lambda: False) -> dict[str, Any]:
    """One sync of the user's Mendeley account into native. The report:
    {papers, new, updated, unchanged, matched_by, notes_new, notes_updated,
    annotations_new, files_new, files_linked, collections_new, filed,
    deleted_upstream, skipped, first, stopped}."""
    started = time.time()
    run = _Run(native, store, user_id, client, log, cancelled)
    record = store.get(account.BUCKET_MENDELEY_ACCOUNTS, user_id) or {}
    since = str(record.get("documents_since") or "")
    ann_since = str(record.get("annotations_since") or "")
    deleted_since = str(record.get("deleted_since") or "")
    run.report["first"] = not since
    run.report["stopped"] = False

    log("folders")
    keys = run.folders()
    log("documents")
    for index, doc in enumerate(client.documents(since), 1):
        run.document(doc)
        if index % 100 == 0:
            log(f"documents: {index}")
            if cancelled():
                run.report["stopped"] = True
                break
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
        if deleted_since:
            run.report["deleted_upstream"] = sum(1 for d in client.deleted_documents(deleted_since)
                                                 if run.linked(str(d.get("id") or "")))
    run.flush()
    if not run.report["stopped"]:
        cursor = stamp(started - OVERLAP_SECONDS)
        account.set_cursors(store, user_id, documents_since=cursor, annotations_since=cursor, deleted_since=cursor)
    return run.report
