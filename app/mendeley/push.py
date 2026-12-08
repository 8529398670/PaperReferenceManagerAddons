"""Two-way sync's second half (Mendeley 3): what changed here goes to
Mendeley, after a sync's pull, on the same run (app/mendeley/importer.py
_Run), so it sees the library as the pull left it.

    papers       a linked paper whose shared fields changed since the two
                 sides last agreed (its link's base_here) is PATCHed with those
                 fields only, with If-Unmodified-Since; a 412 reads the
                 document again and lets the pull's rules (the conflicts
                 setting) decide, then tries once more. A paper not linked is
                 created there when the push scope takes it.
    notes        a linked note changed here is sent (the document's notes
                 field, or its annotation); a new note becomes a note
                 annotation
    PDFs         an attachment with its file here and none in Mendeley is
                 uploaded to the paper's document
    highlights   a highlight or sticky note on a PDF Mendeley has becomes an
                 annotation there; a changed comment is sent
    collections  one holding a paper that is in Mendeley becomes a folder
                 (inside its parent's); a rename is sent; a paper filed here is
                 added to the folder
    trash        by the deletions setting: a linked paper put in the trash
                 here goes to Mendeley's trash, and back out when restored

Without apply nothing is sent: each paper's row says what would be (the
push preview). Nothing is ever deleted for good in Mendeley.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from app.mendeley import account
from app.mendeley.client import Conflict, MendeleyError
from app.mendeley.importer import (
    SIMPLE_FIELDS, SOURCE_FIELD, _now, _Run, _iso, _norm, _short_authors, _text, changed, from_zotero, shared,
    take_fields, to_zotero,
)

PAPER_KINDS_SKIPPED = frozenset({"note", "attachment", "annotation"})


@dataclass(frozen=True)
class TrashBridge:
    """The library's trash, by item key (app/library/trash.py keeps it by
    catalogue key; the service translates)."""

    trashed: Callable[[], set[str]]
    put: Callable[[list[str]], None]
    restore: Callable[[list[str]], None]


# Which of Mendeley's fields hold each shared() field.
_FIELD_KEYS: dict[str, tuple[str, ...]] = {
    "itemType": ("type",), "title": ("title",), "date": ("year", "month", "day"),
    "creators": ("authors", "editors"), "abstractNote": ("abstract",),
    "DOI": ("identifiers",), "ISBN": ("identifiers",), "ISSN": ("identifiers",), "extra": ("identifiers",),
    "url": ("websites",), "accessDate": ("accessed",), "tags": ("tags", "keywords", "starred"),
    **{zotero: (mendeley,) for mendeley, zotero in SIMPLE_FIELDS},
    **{name: ("source",) for name in set(SOURCE_FIELD.values()) | {"publicationTitle"}},
}
_EMPTY: dict[str, Any] = {"authors": [], "editors": [], "tags": [], "keywords": [], "websites": [],
                          "identifiers": {}, "starred": False, "year": None, "month": None, "day": None}


def patch_of(data: dict[str, Any], names: set[str]) -> dict[str, Any]:
    """The Mendeley fields to send for the named shared() fields of a paper:
    each with the paper's value, or emptied when it has none."""
    doc = from_zotero(data)
    keys = {key for name in names for key in _FIELD_KEYS.get(name, ())}
    return {key: doc.get(key, _EMPTY.get(key, "")) for key in sorted(keys)}


def _positions(position: str, page_label: str) -> list[dict[str, Any]]:
    """Zotero's annotationPosition as Mendeley's boxes (the inverse of the
    pull's _position)."""
    try:
        held = json.loads(position or "{}")
        page = int(held.get("pageIndex", int(page_label or 1) - 1)) + 1
        rects = held.get("rects") or []
    except (TypeError, ValueError, AttributeError):
        return []
    return [{"top_left": {"x": r[0], "y": r[1]}, "bottom_right": {"x": r[2], "y": r[3]}, "page": page}
            for r in rects if isinstance(r, list) and len(r) == 4]


def _rgb(color: str) -> dict[str, int] | None:
    text = (color or "").lstrip("#")
    if len(text) != 6:
        return None
    try:
        return {"r": int(text[0:2], 16), "g": int(text[2:4], 16), "b": int(text[4:6], 16)}
    except ValueError:
        return None


class Push:
    def __init__(self, run: _Run, trash: TrashBridge | None, full: bool, last_push: str) -> None:
        self.run = run
        self.trash = trash
        self.full = full
        # When the push before this one began: an incremental run with the
        # "all" scope creates only papers added since (the rest were weighed
        # by an earlier full run, and left out or created then).
        self.last_push = last_push
        self.apply = run.apply
        self.client = run.client
        self.rows: dict[str, dict[str, Any]] = {}
        self.preview_ids = 0
        for name in ("pushed_new", "pushed_updated", "pushed_notes", "pushed_files", "pushed_highlights",
                     "pushed_folders", "pushed_filed", "trashed_there", "restored_there", "push_skipped_by_you",
                     "push_held", "push_failed"):
            run.report.setdefault(name, 0)
        self.report = run.report
        self.errors: list[str] = []

    # -- bookkeeping ---------------------------------------------------------

    def docs_of(self) -> dict[str, list[str]]:
        """Each paper's linked Mendeley documents, the lowest id (its owner) first."""
        out: dict[str, list[str]] = {}
        for mendeley_id, row in self.run.links.items():
            if row.get("kind") == "document" and row.get("key"):
                out.setdefault(str(row["key"]), []).append(mendeley_id)
        return {key: sorted(ids) for key, ids in out.items()}

    def row(self, key: str, data: dict[str, Any], doc_id: str = "") -> dict[str, Any]:
        if key not in self.rows:
            self.rows[key] = {"key": key, "title": str(data.get("title") or ""),
                              "authors": _short_authors(list(data.get("creators") or [])),
                              "year": str(data.get("date") or "")[:4], "doc_id": doc_id, "action": "",
                              "fields": [], "notes": 0, "pdfs": 0, "highlights": 0, "folders": 0, "trash": ""}
        return self.rows[key]

    def failed(self, what: str, error: MendeleyError) -> None:
        self.report["push_failed"] += 1
        if len(self.errors) < 20:
            self.errors.append(f"{what}: {error}")

    def fake_id(self) -> str:
        self.preview_ids += 1
        return f"preview-{self.preview_ids}"

    # -- papers --------------------------------------------------------------

    def in_scope(self, key: str, data: dict[str, Any]) -> bool:
        two_way = self.run.two_way
        if two_way.scope == "linked":
            return False
        added = _iso(data.get("dateAdded")) or str(data.get("dateAdded") or "")
        if two_way.scope == "linked_new":
            since = _iso(two_way.since) or two_way.since
            return bool(since) and added >= since
        return self.full or not self.last_push or added >= self.last_push

    def papers(self, trashed: set[str]) -> None:
        run = self.run
        docs = self.docs_of()
        for key, data in list(run.lib.items.items()):
            if data.get("itemType") in PAPER_KINDS_SKIPPED or data.get("deleted") or data.get("parentItem"):
                continue
            if key in run.untouched or key in trashed:
                continue
            owned = docs.get(key) or []
            if owned:
                self.update(key, data, owned[0])
            elif self.in_scope(key, data):
                if key in run.two_way.unticked:
                    self.report["push_skipped_by_you"] += 1
                    self.row(key, data)["action"] = "skipped"
                    continue
                self.create(key, data)

    def update(self, key: str, data: dict[str, Any], doc_id: str, retried: bool = False) -> None:
        run = self.run
        if doc_id in run.held:
            self.report["push_held"] += 1
            self.row(key, data, doc_id)["action"] = "held"
            return
        link = run.links.get(doc_id) or {}
        mine = shared(data)
        if "base_here" not in link:
            # Linked before two-way sync: as it is now is where the two agree.
            run.link(doc_id, "document", key, str(link.get("modified") or ""), base_here=mine)
            return
        fields = changed(mine, dict(link.get("base_here") or {}))
        if not fields:
            return
        row = self.row(key, data, doc_id)
        row.update(action="update", fields=sorted(fields))
        if not self.apply:
            self.report["pushed_updated"] += 1
            return
        try:
            answer = self.client.patch_document(doc_id, patch_of(data, fields), str(link.get("modified") or ""))
        except Conflict:
            if retried:
                self.report["push_held"] += 1
                row["action"] = "conflict"
                return
            # Changed in Mendeley meanwhile: the pull's rules decide, then once more.
            try:
                run.document(self.client.document(doc_id))
            except MendeleyError as error:
                self.failed(row["title"], error)
                return
            self.rows.pop(key, None)
            self.update(key, run.lib.items.get(key, data), doc_id, retried=True)
            return
        except MendeleyError as error:
            self.failed(row["title"], error)
            row["action"] = "failed"
            return
        theirs = shared(to_zotero(answer)) if answer.get("id") else dict(link.get("base_there") or {})
        if not answer.get("id"):
            for name in fields:
                theirs[name] = mine.get(name)
                if mine.get(name) is None:
                    theirs.pop(name, None)
        run.link(doc_id, "document", key, _text(answer.get("last_modified")) or str(link.get("modified") or ""),
                 base_here=mine, base_there={k: v for k, v in theirs.items() if v is not None})
        self.report["pushed_updated"] += 1

    def create(self, key: str, data: dict[str, Any]) -> None:
        run = self.run
        if not _text(data.get("title")):
            return
        row = self.row(key, data)
        row["action"] = "create"
        self.report["pushed_new"] += 1
        if not self.apply:
            doc_id = self.fake_id()
            run.links[doc_id] = {"kind": "document", "key": key, "modified": "", "pushed": True,
                                 "base_here": shared(data), "base_there": shared(data)}
            row["doc_id"] = doc_id
            return
        try:
            answer = self.client.create_document(from_zotero(data))
        except MendeleyError as error:
            self.report["pushed_new"] -= 1
            self.failed(row["title"], error)
            row["action"] = "failed"
            return
        doc_id = _text(answer.get("id"))
        if not doc_id:
            self.report["pushed_new"] -= 1
            row["action"] = "failed"
            return
        row["doc_id"] = doc_id
        run.owners[key] = doc_id
        run.link(doc_id, "document", key, _text(answer.get("last_modified")), added=False, pushed=True,
                 base_here=shared(data), base_there=shared(to_zotero(answer)))

    # -- notes ---------------------------------------------------------------

    def notes(self) -> None:
        run = self.run
        by_note = {str(r.get("key") or ""): (mendeley_id, r) for mendeley_id, r in run.links.items()
                   if r.get("kind") == "note"}
        for key, owned in self.docs_of().items():
            paper = run.lib.items.get(key)
            if paper is None or paper.get("deleted") or owned[0] in run.held:
                continue
            for child, data in run.children(key, "note"):
                html = str(data.get("note") or "")
                norm = _norm(html)
                if not norm:
                    continue
                linked = by_note.get(child)
                if linked is not None:
                    mendeley_id, link = linked
                    if "base" not in link:
                        run.link(mendeley_id, "note", child, str(link.get("modified") or ""), base=norm)
                        continue
                    if link.get("base") == norm:
                        continue
                    self.row(key, paper, owned[0])["notes"] += 1
                    self.report["pushed_notes"] += 1
                    if not self.apply:
                        continue
                    try:
                        if mendeley_id.startswith("notes:"):
                            doc_id = mendeley_id[len("notes:"):]
                            doc_link = run.links.get(doc_id) or {}
                            answer = self.client.patch_document(doc_id, {"notes": html})
                            if answer.get("last_modified") and doc_link:
                                run.link(doc_id, "document", key, _text(answer["last_modified"]))
                        else:
                            self.client.patch_annotation(mendeley_id[len("ann:"):], {"text": html})
                    except MendeleyError as error:
                        self.report["pushed_notes"] -= 1
                        self.failed(f"a note of {paper.get('title')}", error)
                        continue
                    run.link(mendeley_id, "note", child, str(link.get("modified") or ""), base=norm)
                    continue
                self.row(key, paper, owned[0])["notes"] += 1
                self.report["pushed_notes"] += 1
                if not self.apply:
                    continue
                try:
                    answer = self.client.create_annotation({"type": "note", "document_id": owned[0], "text": html,
                                                            "privacy_level": "private"})
                except MendeleyError as error:
                    self.report["pushed_notes"] -= 1
                    self.failed(f"a note of {paper.get('title')}", error)
                    continue
                if _text(answer.get("id")):
                    run.link("ann:" + _text(answer["id"]), "note", child, _text(answer.get("last_modified")), base=norm)

    # -- files and highlights ------------------------------------------------

    def files(self) -> None:
        run = self.run
        by_attachment = {str(r.get("key") or ""): mendeley_id for mendeley_id, r in run.links.items() if r.get("kind") == "file"}
        for key, owned in self.docs_of().items():
            paper = run.lib.items.get(key)
            if paper is None or paper.get("deleted"):
                continue
            attachments = run.children(key, "attachment")
            if any(child in by_attachment for child, _ in attachments):
                continue  # Mendeley has a file of this paper already
            for child, data in attachments:
                if data.get("contentType") != "application/pdf":
                    continue
                stored = run.native.stored_file(child)
                if stored is None:
                    continue  # not here yet (listed from Mendeley, or still arriving)
                self.row(key, paper, owned[0])["pdfs"] += 1
                self.report["pushed_files"] += 1
                if self.apply:
                    path, held = stored
                    try:
                        answer = self.client.upload_file(owned[0], str(held.get("name") or path.name),
                                                         "application/pdf", path.read_bytes())
                    except (MendeleyError, OSError) as error:
                        self.report["pushed_files"] -= 1
                        self.failed(f"the PDF of {paper.get('title')}", MendeleyError(str(error)))
                        break
                    if _text(answer.get("id")):
                        run.link("file:" + _text(answer["id"]), "file", child, _text(answer.get("created")),
                                 filehash=_text(answer.get("filehash")), pushed=True)
                        by_attachment[child] = "file:" + _text(answer["id"])
                else:
                    by_attachment[child] = "file:preview"
                break  # one PDF a paper, as the pull keeps it

    def highlights(self) -> None:
        run = self.run
        files = {str(r.get("key") or ""): (mendeley_id, r) for mendeley_id, r in run.links.items() if r.get("kind") == "file"}
        by_annotation = {str(r.get("key") or ""): (mendeley_id, r) for mendeley_id, r in run.links.items()
                         if r.get("kind") == "annotation"}
        for key, owned in self.docs_of().items():
            paper = run.lib.items.get(key)
            if paper is None or paper.get("deleted"):
                continue
            for attachment, _ in run.children(key, "attachment"):
                if attachment not in files:
                    continue
                file_id, file_link = files[attachment]
                filehash = _text(file_link.get("filehash")) or run.file_hashes.get(file_id[len("file:"):], "")
                for child, data in run.children(attachment, "annotation"):
                    comment = str(data.get("annotationComment") or "")
                    linked = by_annotation.get(child)
                    if linked is not None:
                        ann_id, link = linked
                        if "base" not in link:
                            run.link(ann_id, "annotation", child, str(link.get("modified") or ""), base=comment)
                        elif link.get("base") != comment:
                            self.row(key, paper, owned[0])["highlights"] += 1
                            self.report["pushed_highlights"] += 1
                            if self.apply:
                                try:
                                    self.client.patch_annotation(ann_id[len("ann:"):], {"text": comment})
                                except MendeleyError as error:
                                    self.report["pushed_highlights"] -= 1
                                    self.failed(f"a highlight of {paper.get('title')}", error)
                                    continue
                                run.link(ann_id, "annotation", child, str(link.get("modified") or ""), base=comment)
                        continue
                    kind = str(data.get("annotationType") or "")
                    if kind not in ("highlight", "note"):
                        continue  # ink and images have no place in Mendeley
                    positions = _positions(str(data.get("annotationPosition") or ""), str(data.get("annotationPageLabel") or ""))
                    if not positions or (self.apply and not filehash):
                        continue
                    self.row(key, paper, owned[0])["highlights"] += 1
                    self.report["pushed_highlights"] += 1
                    if not self.apply:
                        continue
                    fields: dict[str, Any] = {"type": "highlight" if kind == "highlight" else "sticky_note",
                                              "document_id": owned[0], "filehash": filehash, "positions": positions,
                                              "privacy_level": "private"}
                    if comment:
                        fields["text"] = comment
                    rgb = _rgb(str(data.get("annotationColor") or ""))
                    if rgb:
                        fields["color"] = rgb
                    try:
                        answer = self.client.create_annotation(fields)
                    except MendeleyError as error:
                        self.report["pushed_highlights"] -= 1
                        self.failed(f"a highlight of {paper.get('title')}", error)
                        continue
                    if _text(answer.get("id")):
                        run.link("ann:" + _text(answer["id"]), "annotation", child, _text(answer.get("last_modified")),
                                 base=comment, pushed=True)

    # -- collections ---------------------------------------------------------

    def folders(self) -> None:
        run = self.run
        folder_of: dict[str, list[str]] = {}
        for mendeley_id, r in run.links.items():
            if r.get("kind") == "folder" and mendeley_id.startswith("folder:") and r.get("key"):
                folder_of.setdefault(str(r["key"]), []).append(mendeley_id[len("folder:"):])

        def ensure(collection: str, seen: frozenset[str] = frozenset()) -> str:
            if collection in folder_of:
                return folder_of[collection][0]
            data = run.lib.collections.get(collection)
            if data is None or data.get("deleted") or collection in seen:
                return ""
            parent = str(data.get("parentCollection") or "")
            parent_id = ensure(parent, seen | {collection}) if parent else ""
            name = _text(data.get("name")) or "Untitled"
            self.report["pushed_folders"] += 1
            if not self.apply:
                folder_id = self.fake_id()
            else:
                try:
                    answer = self.client.create_folder(name, parent_id if not parent_id.startswith("preview-") else "")
                except MendeleyError as error:
                    self.report["pushed_folders"] -= 1
                    self.failed(f"the collection {name}", error)
                    return ""
                folder_id = _text(answer.get("id"))
                if not folder_id:
                    return ""
                run.link("folder:" + folder_id, "folder", collection, _text(answer.get("modified")), made=True,
                         pushed=True, base_name=name)
                run.members[folder_id] = set()
            folder_of[collection] = [folder_id]
            return folder_id

        # Renames of folders this sync made or shares.
        for collection, ids in folder_of.items():
            data = run.lib.collections.get(collection) or {}
            for folder_id in ids:
                link = run.links.get("folder:" + folder_id) or {}
                name = _text(data.get("name"))
                if not name or data.get("deleted") or "base_name" not in link or link.get("base_name") == name:
                    if name and "base_name" not in link and link:
                        run.link("folder:" + folder_id, "folder", collection, str(link.get("modified") or ""), base_name=name)
                    continue
                self.report["pushed_folders"] += 1
                if self.apply:
                    try:
                        self.client.patch_folder(folder_id, {"name": name})
                    except MendeleyError as error:
                        self.report["pushed_folders"] -= 1
                        self.failed(f"the collection {name}", error)
                        continue
                    run.link("folder:" + folder_id, "folder", collection, str(link.get("modified") or ""), base_name=name)

        for key, owned in self.docs_of().items():
            paper = run.lib.items.get(key)
            if paper is None or paper.get("deleted") or owned[0] in run.held:
                continue
            for collection in paper.get("collections") or []:
                folder_id = ensure(str(collection))
                if not folder_id:
                    continue
                ids = folder_of.get(str(collection)) or [folder_id]
                if any(owned[0] in run.members.get(f, set()) for f in ids):
                    continue
                self.row(key, paper, owned[0])["folders"] += 1
                self.report["pushed_filed"] += 1
                if self.apply and not owned[0].startswith("preview-"):
                    try:
                        self.client.add_to_folder(folder_id, owned[0])
                    except MendeleyError as error:
                        self.report["pushed_filed"] -= 1
                        self.failed(f"filing {paper.get('title')}", error)
                        continue
                run.members.setdefault(folder_id, set()).add(owned[0])

    # -- trash ---------------------------------------------------------------

    def deletions(self, trashed: set[str]) -> None:
        run = self.run
        if run.two_way.deletions not in ("both", "to_mendeley"):
            return
        for key, owned in self.docs_of().items():
            paper = run.lib.items.get(key) or {}
            for doc_id in owned:
                if doc_id.startswith("preview-"):
                    continue
                link = run.links.get(doc_id) or {}
                if key in trashed and not link.get("trashed"):
                    action, count = "trash", "trashed_there"
                elif key not in trashed and link.get("trashed") in ("here", "mendeley"):
                    # Put back here: back out of Mendeley's trash too,
                    # whichever side trashed it.
                    action, count = "restore", "restored_there"
                else:
                    continue
                self.row(key, paper, doc_id)["trash"] = action
                self.report[count] += 1
                if not self.apply:
                    continue
                try:
                    if action == "trash":
                        self.client.trash_document(doc_id)
                    else:
                        self.client.restore_document(doc_id)
                except MendeleyError as error:
                    self.report[count] -= 1
                    self.failed(f"{action} {paper.get('title')}", error)
                    continue
                run.link(doc_id, "document", key, str(link.get("modified") or ""),
                         trashed="here" if action == "trash" else False)

    # -- the pass ------------------------------------------------------------

    def go(self) -> dict[str, Any]:
        run = self.run
        trashed = self.trash.trashed() if self.trash is not None else set()
        run.log("push: papers")
        self.papers(trashed)
        run.flush()
        run.log("push: notes")
        self.notes()
        run.log("push: files")
        self.files()
        run.log("push: highlights")
        self.highlights()
        run.log("push: collections")
        self.folders()
        run.log("push: trash")
        self.deletions(trashed)
        run.flush()
        self.report["push_errors"] = self.errors
        return self.report


def deletions_in(run: _Run, trash: TrashBridge | None) -> None:
    """Mendeley's trash to here (the deletions setting "both"): a linked
    paper whose documents are all in Mendeley's trash goes to the trash
    here, and comes back out when one is restored there."""
    if trash is None or run.two_way.deletions != "both":
        return
    in_trash = {str(d.get("id") or "") for d in run.client.trashed_documents()}
    owned: dict[str, list[str]] = {}
    for mendeley_id, r in run.links.items():
        if r.get("kind") == "document" and r.get("key"):
            owned.setdefault(str(r["key"]), []).append(mendeley_id)
    here = trash.trashed()
    put, back = [], []
    for key, docs in owned.items():
        if key not in run.lib.items:
            continue
        gone = all(d in in_trash for d in docs)
        for doc_id in docs:
            link = run.links.get(doc_id) or {}
            if gone and key not in here and not link.get("trashed"):
                if doc_id == docs[0]:
                    put.append(key)
                run.link(doc_id, "document", key, str(link.get("modified") or ""), trashed="mendeley")
            elif not gone and key in here and link.get("trashed") == "mendeley":
                if key not in back:
                    back.append(key)
                run.link(doc_id, "document", key, str(link.get("modified") or ""), trashed=False)
    run.report["trashed_here"] += len(put)
    run.report["restored_here"] += len(back)
    if run.apply:
        if put:
            trash.put(put)
        if back:
            trash.restore(back)


def resolve(native: Any, store: Any, user_id: int, client: Any, doc_id: str, choice: dict[str, str]) -> dict[str, Any]:
    """A held paper settled: choice says, field by field, which side's
    value stays ("here" or "there"; a field not named keeps here's).
    Mendeley gets the fields here won (and anything else changed here
    meanwhile), with If-Unmodified-Since; the library gets the ones
    Mendeley won. Returns {ok, error, written}; when Mendeley changed
    again, the conflict is read again and kept for another choice."""
    held = account.conflicts(store, user_id).get(doc_id)
    if held is None:
        return {"ok": False, "error": "that paper is not waiting for a choice"}
    api = client
    links = account.links(store, user_id)
    link = links.get(doc_id) or {}
    key = str(held.get("key") or link.get("key") or "")
    items = native.snapshot()[0]
    existing = items.get(key)
    if existing is None:
        account.drop_conflicts(store, user_id, [doc_id])
        return {"ok": False, "error": "the paper is no longer here"}
    doc = api.document(doc_id)
    if _modified(doc) != str(held.get("modified") or ""):
        # Changed in Mendeley again: show the newest copy.
        fresh = dict(held, doc=doc, modified=_modified(doc))
        data = to_zotero(doc)
        fresh["fields"] = {name: {"here": shared(existing).get(name), "there": shared(data).get(name)}
                           for name in held.get("fields") or {}}
        account.put_conflicts(store, user_id, {doc_id: fresh})
        return {"ok": False, "error": "it changed in Mendeley again: look once more"}
    data = to_zotero(doc)
    fields = set(held.get("fields") or {})
    theirs = {name for name in fields if choice.get(name) == "there"}
    # What changed only in Mendeley while the paper was held comes too.
    only_there = changed(shared(data), dict(link.get("base_there") or {})) - fields
    only_there -= changed(shared(existing), dict(link.get("base_here") or {}))
    theirs |= only_there
    updated = take_fields(existing, data, theirs)
    base_here = dict(link.get("base_here") or {})
    mine = shared(updated)
    send = (changed(mine, base_here) | (fields - theirs)) - theirs
    modified = _modified(doc)
    answer: dict[str, Any] = {}
    if send:
        try:
            answer = api.patch_document(doc_id, patch_of(updated, send), modified)
        except Conflict:
            return {"ok": False, "error": "it changed in Mendeley again: sync, then look once more"}
    written = False
    if updated != existing:
        updated["dateModified"] = _now()
        native.put_records([], [(key, updated)])
        written = True
    there = shared(to_zotero(answer)) if answer.get("id") else shared(data)
    if send and not answer.get("id"):
        there.update({name: mine[name] for name in send if name in mine})
    row = dict(link, kind="document", key=key, modified=_modified(answer) or modified, base_here=mine, base_there=there)
    account.put_links(store, user_id, {doc_id: row})
    account.drop_conflicts(store, user_id, [doc_id])
    return {"ok": True, "error": "", "written": written}


def _modified(doc: dict[str, Any]) -> str:
    return str(doc.get("last_modified") or "")
