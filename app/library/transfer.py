"""Moving a library to and from Zotero, as a .zip of Zotero RDF and files.

export_zip writes what Zotero's File -> Import reads, once unzipped: one
.rdf (app/library/zotero_rdf.py) and files/<attachment key>/<name> beside
it. It streams: a 12 GB library never sits in memory or in a temporary file.

import_zip reads the same kind of .zip -- this module's, or the folder
Zotero writes for Export Library... -> Zotero RDF with Export Files, zipped --
into a library kept here (app/library/native.py). Nothing is written without
apply; the report says what would be. It reads BibTeX and RIS the same way
(app/library/bibris.py), as Mendeley and most other reference managers
export them: a lone .bib or .ris, or one zipped with the PDFs it names, which
are found in the .zip by their file names.

A paper that is already in the library is updated, not added again. It is
found by its PRMA-Key line (a paper exported from here), else its DOI, else
its title, year and first author. An update keeps the paper's key, date
added and anything the file does not carry; fields in the file win, tags and
creators in the file replace the old ones when the file has any, and
collections and related links are added to, never taken away. A note
already there (the same text) or a file already there (the same md5) is
not added again.
"""
from __future__ import annotations

import hashlib
import html
import mimetypes
import posixpath
import re
import secrets
import shutil
import threading
import time
import unicodedata
import urllib.parse
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, Any, Callable

from app.library import bibris, zotero_rdf
from app.library.native import NativeLibrary
from app.library.remote import JsonLibrary, safe_name
from app.library.zotero import normalize_doi, year_of

MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024
KEY_ALPHABET = "23456789ABCDEFGHIJKLMNPQRSTUVWXYZ"
RELATION_PREFIX = "http://zotero.org/users/local/prma/items/"
README = """This is a library from Paper Reference Manager, as Zotero RDF with its files.

To open it in Zotero:
  1. Unzip this file. Keep the .rdf and the files folder together.
  2. In Zotero: File > Import..., choose "A file", and pick the .rdf.
  3. Leave "Place imported collections and items into new collection" as you like.

Each paper's Extra field has a line "PRMA-Key: ...". Leave it there: when the
library comes back to PRMA (Library > Import), that line is how each paper finds
its own record again, with its lists, columns and review.
"""


class TransferError(Exception):
    """A refusal, said plainly."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# -- export -------------------------------------------------------------------


def _descendants(collections: dict[str, dict[str, Any]], top: str) -> set[str]:
    found = {top}
    grew = True
    while grew:
        grew = False
        for key, data in collections.items():
            if key not in found and str(data.get("parentCollection") or "") in found:
                found.add(key)
                grew = True
    return found


def select(items: dict[str, dict[str, Any]], collections: dict[str, dict[str, Any]], collection: str = "",
           keys: set[str] | None = None) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """The items and collections an export carries: everything; or one
    collection, its subcollections and the papers in them; or the papers
    with these keys. A paper always brings its attachments and notes."""
    if collection:
        if collection not in collections:
            raise TransferError("the library has no such collection")
        wanted = _descendants(collections, collection)
        collections = {k: (dict(d, parentCollection="") if k == collection else d)
                       for k, d in collections.items() if k in wanted}
        tops = {k for k, d in items.items() if not d.get("parentItem") and set(d.get("collections") or []) & wanted}
    elif keys is not None:
        tops = {k for k in keys if k in items and not items[k].get("parentItem")}
        collections = {}
    else:
        return items, collections
    chosen = {k: d for k, d in items.items() if k in tops or str(d.get("parentItem") or "") in tops}
    if collection:
        chosen = {k: (dict(d, collections=[c for c in d.get("collections") or [] if c in collections]) if k in tops else d)
                  for k, d in chosen.items()}
    return chosen, collections


def export_zip(library: JsonLibrary, out: IO[bytes], collection: str = "", keys: set[str] | None = None,
               name: str = "PRMA Library") -> dict[str, int]:
    """Writes the .zip to out (which need not seek). {papers, notes,
    attachments, files, bytes}."""
    items, collections, files = library.snapshot()
    items, collections = select(items, collections, collection, keys)
    paths: dict[str, str] = {}
    sources: dict[str, Path] = {}
    for key, data in items.items():
        source = files.get(key)
        if data.get("itemType") != "attachment" or not source or not Path(source).is_file():
            continue
        filename = safe_name(str(data.get("filename") or "") or Path(source).name)
        paths[key] = f"files/{key}/{filename}"
        sources[key] = Path(source)
    rdf = zotero_rdf.to_rdf(items, collections, paths)
    base = safe_name(name).removesuffix(".rdf") or "PRMA Library"
    report = {"papers": sum(1 for d in items.values() if d.get("itemType") not in ("attachment", "note") and not d.get("parentItem")),
              "notes": sum(1 for d in items.values() if d.get("itemType") == "note"),
              "attachments": sum(1 for d in items.values() if d.get("itemType") == "attachment"),
              "files": 0, "bytes": 0}
    with zipfile.ZipFile(out, "w", allowZip64=True) as archive:
        archive.writestr(f"{base}/{base}.rdf", rdf, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr(f"{base}/README.txt", README, compress_type=zipfile.ZIP_DEFLATED)
        for key, relative in paths.items():
            source = sources[key]
            try:
                info = zipfile.ZipInfo.from_file(source, f"{base}/{relative}", strict_timestamps=False)
            except OSError:
                continue
            info.compress_type = zipfile.ZIP_STORED  # PDFs are compressed already
            with open(source, "rb") as handle, archive.open(info, "w", force_zip64=info.file_size > 0x7FFFFFFF) as dest:
                shutil.copyfileobj(handle, dest, 1024 * 1024)
            report["files"] += 1
            report["bytes"] += info.file_size
    return report


class Pipe:
    """A write-only file that hands what is written to a reader in another
    thread, so a .zip can be streamed as it is made. Not seekable, which
    zipfile handles by writing data descriptors."""

    def __init__(self, depth: int = 16) -> None:
        import queue

        self._queue: Any = queue.Queue(maxsize=depth)
        self._buffer = bytearray()
        self.closed = False
        self.cancelled = threading.Event()

    def write(self, data: bytes) -> int:
        if self.cancelled.is_set():
            raise BrokenPipeError("the download was stopped")
        self._buffer += data
        if len(self._buffer) >= 1024 * 1024:
            self._send(bytes(self._buffer))
            self._buffer.clear()
        return len(data)

    def _send(self, chunk: bytes | None) -> None:
        import queue

        while not self.cancelled.is_set():
            try:
                self._queue.put(chunk, timeout=1)
                return
            except queue.Full:
                continue
        raise BrokenPipeError("the download was stopped")

    def flush(self) -> None:
        pass

    def close(self, error: BaseException | None = None) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            if self._buffer and error is None:
                self._send(bytes(self._buffer))
            self._send(error if error is not None else None)  # type: ignore[arg-type]
        except BrokenPipeError:
            pass

    def chunks(self, timeout: float = 600) -> Any:
        """What was written, in order; raises what the writer failed with."""
        while True:
            chunk = self._queue.get(timeout=timeout)
            if chunk is None:
                return
            if isinstance(chunk, BaseException):
                raise chunk
            yield chunk


# -- import -------------------------------------------------------------------


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", html.unescape(re.sub(r"<[^>]+>", " ", text or "")))
    return re.sub(r"[\W_]+", " ", text.lower()).strip()


def _first_author(data: dict[str, Any]) -> str:
    for creator in data.get("creators") or []:
        if isinstance(creator, dict):
            return _norm(str(creator.get("lastName") or creator.get("name") or ""))
    return ""


def _title_key(data: dict[str, Any]) -> tuple[str, str, str] | None:
    title = _norm(str(data.get("title") or ""))
    if len(title) < 8:
        return None
    return (title, str(year_of(data.get("date")) or ""), _first_author(data))


def _new_key(taken: set[str]) -> str:
    while True:
        key = "".join(secrets.choice(KEY_ALPHABET) for _ in range(8))
        if key not in taken:
            taken.add(key)
            return key


def _utf8_name(info: zipfile.ZipInfo) -> None:
    """macOS's zip and Finder's Compress write UTF-8 names without the flag
    that says so, and zipfile then reads them as cp437 ("M\u251c\u255dller"):
    read such a name as UTF-8 when it is valid UTF-8. orig_filename stays,
    so the entry still opens."""
    if info.flag_bits & 0x800:
        return
    try:
        fixed = info.filename.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return
    info.filename = unicodedata.normalize("NFC", fixed)


EXPORT_EXTENSIONS = {".rdf": bibris.RDF, ".bib": bibris.BIB, ".bibtex": bibris.BIB, ".ris": bibris.RIS}


class Archive:
    """The uploaded .zip (or a lone .rdf, .bib or .ris): the parsed export
    and the files beside it. In a .zip, a Zotero RDF comes first, then
    BibTeX, then RIS."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.zip: zipfile.ZipFile | None = None
        self.rdf_dir = ""
        self.names: dict[str, zipfile.ZipInfo] = {}
        self.by_name: dict[str, list[zipfile.ZipInfo]] = {}
        if zipfile.is_zipfile(path):
            self.zip = zipfile.ZipFile(path)
            for info in self.zip.infolist():
                _utf8_name(info)
            self.names = {info.filename: info for info in self.zip.infolist() if not info.is_dir()}
            order = list(dict.fromkeys(EXPORT_EXTENSIONS.values()))
            exports = sorted(((n, EXPORT_EXTENSIONS[posixpath.splitext(n)[1].lower()]) for n in self.names
                              if posixpath.splitext(n)[1].lower() in EXPORT_EXTENSIONS and "__MACOSX" not in n),
                             key=lambda pair: (order.index(pair[1]), pair[0].count("/"), pair[0]))
            if not exports:
                raise TransferError("the .zip has no .rdf, .bib or .ris file: export from Zotero as Zotero RDF, "
                                    "or from Mendeley as BibTeX or RIS")
            name, self.format = exports[0]
            info = self.names[name]
            if info.file_size > zotero_rdf.MAX_RDF_BYTES:
                raise TransferError(f"the {posixpath.splitext(name)[1]} file is too large")
            with self.zip.open(info) as handle:
                data = handle.read(zotero_rdf.MAX_RDF_BYTES + 1)
            self.rdf_dir = posixpath.dirname(name)
            for entry in self.names.values():
                if "__MACOSX" not in entry.filename:
                    own = unicodedata.normalize("NFC", posixpath.basename(entry.filename))
                    self.by_name.setdefault(own, []).append(entry)
        else:
            if path.stat().st_size > zotero_rdf.MAX_RDF_BYTES:
                raise TransferError("the file is too large to be a lone .rdf, .bib or .ris")
            data = path.read_bytes()
            self.format = bibris.sniff(data)
            if not self.format:
                raise TransferError("this is not a .zip, Zotero RDF, BibTeX or RIS file")
        try:
            if self.format == bibris.RDF:
                self.parsed = zotero_rdf.parse(data)
            else:
                self.parsed = bibris.parse(data, self.format)
        except (zotero_rdf.RdfError, bibris.BibError) as error:
            raise TransferError(str(error)) from None

    def member(self, relative: str) -> zipfile.ZipInfo | None:
        """The zip entry an attachment's path names, or None. Never a
        path outside the folder the export is in, and only a file inside
        the .zip."""
        if not self.zip or not relative:
            return None
        candidates = [relative, urllib.parse.unquote(relative)]
        if relative.startswith("file://"):
            candidates = []
        for candidate in candidates:
            if candidate.startswith("/") or "\\" in candidate:
                continue
            name = posixpath.normpath(posixpath.join(self.rdf_dir, candidate))
            if name.startswith("../") or name == ".." or (self.rdf_dir and not name.startswith(self.rdf_dir + "/")):
                continue
            info = self.names.get(name)
            if info is not None:
                return info
        if self.format != bibris.RDF:
            # BibTeX and RIS name files where they were on someone's own
            # computer: take the one file in the .zip with that name.
            found = self.by_name.get(bibris.file_name(relative), [])
            if len(found) == 1:
                return found[0]
        return None

    def md5(self, info: zipfile.ZipInfo) -> str:
        assert self.zip is not None
        digest = hashlib.md5()
        with self.zip.open(info) as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def extract(self, info: zipfile.ZipInfo, dest: Path) -> None:
        assert self.zip is not None
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        written = 0
        with self.zip.open(info) as handle, open(dest, "wb") as out:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                written += len(block)
                if written > MAX_FILE_BYTES:
                    raise TransferError(f"{posixpath.basename(info.filename)} is larger than 2 GB")
                out.write(block)

    def close(self) -> None:
        if self.zip is not None:
            self.zip.close()


class _Library:
    """What the library already holds, indexed for matching."""

    def __init__(self, native: NativeLibrary) -> None:
        self.items, self.collections, files = native.snapshot()
        self.taken = set(self.items) | set(self.collections)
        with native._lock:  # noqa: SLF001 -- md5s of the files held
            self.md5 = {k: str(r.get("md5") or "") for k, r in native._attachments.items() if r.get("ok")}  # noqa: SLF001
        self.by_doi: dict[str, str] = {}
        self.by_title: dict[tuple[str, str, str], str] = {}
        self.children: dict[str, list[str]] = {}
        self.standalone_notes: dict[str, str] = {}
        for key, data in sorted(self.items.items()):
            parent = str(data.get("parentItem") or "")
            kind = data.get("itemType")
            if parent:
                self.children.setdefault(parent, []).append(key)
                continue
            if kind == "note":
                self.standalone_notes.setdefault(_norm(str(data.get("note") or "")), key)
                continue
            if kind == "attachment":
                continue
            doi = normalize_doi(data.get("DOI"))
            if doi:
                self.by_doi.setdefault(doi, key)
            title = _title_key(data)
            if title:
                self.by_title.setdefault(title, key)
        self.collection_paths: dict[tuple[str, ...], str] = {}
        for key in self.collections:
            self.collection_paths.setdefault(self._path(key), key)

    def _path(self, key: str) -> tuple[str, ...]:
        names: list[str] = []
        seen: set[str] = set()
        while key and key in self.collections and key not in seen:
            seen.add(key)
            names.append(str(self.collections[key].get("name") or ""))
            key = str(self.collections[key].get("parentCollection") or "")
        return tuple(reversed(names))

    def match(self, item: zotero_rdf.ParsedItem) -> tuple[str, str]:
        data = item.data
        if item.prma_key and item.prma_key in self.items and not self.items[item.prma_key].get("parentItem"):
            return item.prma_key, "prma_key"
        doi = normalize_doi(data.get("DOI"))
        if doi and doi in self.by_doi:
            return self.by_doi[doi], "doi"
        title = _title_key(data)
        if title and title in self.by_title:
            return self.by_title[title], "title"
        return "", ""


def _tag_set(tags: Any) -> set[tuple[str, int]]:
    return {(str(t.get("tag") or ""), int(t.get("type") or 0)) for t in tags or [] if isinstance(t, dict)}


def _without(data: dict[str, Any], *names: str) -> dict[str, Any]:
    return {k: v for k, v in data.items() if k not in names}


def merge_paper(existing: dict[str, Any], data: dict[str, Any], collections: set[str], key: str) -> dict[str, Any]:
    """A paper already in the library, updated from an import's copy of it
    (this module's and the Mendeley import's rule): the import's fields win
    where it has a value, its tags and creators replace the old ones when it
    has any, the date added stays, and collections are only added to."""
    merged = dict(existing)
    for name, value in data.items():
        if name == "tags":
            if value and _tag_set(value) != _tag_set(existing.get("tags")):
                merged[name] = value
        elif name == "creators":
            if value:
                merged[name] = value
        elif name in ("dateAdded", "collections", "key"):
            continue
        elif value not in ("", None):
            merged[name] = value
    had = list(existing.get("collections") or [])
    merged["collections"] = had + sorted(collections - set(had))
    merged["key"] = key
    return merged


def same_paper(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Whether two copies of a paper differ in more than dateModified."""
    return _without(a, "dateModified") == _without(b, "dateModified")


def import_zip(path: Path, native: NativeLibrary, apply: bool, log: Callable[[str], None] = lambda _: None,
               cancelled: Callable[[], bool] = lambda: False) -> dict[str, Any]:
    """Reads the .zip at path into native. Without apply, only the report.

    {papers, new, updated, unchanged, matched_by: {prma_key, doi, title},
     notes_new, attachments_new, files_new, bytes_new, links_new,
     collections_new, missing_files: [paths], skipped: [why], applied}."""
    archive = Archive(path)
    try:
        return _import(archive, native, apply, log, cancelled)
    finally:
        archive.close()


def _import(archive: Archive, native: NativeLibrary, apply: bool, log: Callable[[str], None],
            cancelled: Callable[[], bool]) -> dict[str, Any]:
    parsed = archive.parsed
    lib = _Library(native)
    now = _now()
    report: dict[str, Any] = {
        "format": archive.format, "applied": apply, "papers": 0, "new": 0, "updated": 0, "unchanged": 0,
        "matched_by": {"prma_key": 0, "doi": 0, "title": 0},
        "notes_new": 0, "attachments_new": 0, "files_new": 0, "bytes_new": 0, "links_new": 0,
        "collections_new": 0, "missing_files": [], "skipped": [],
    }

    # Collections first: items name them.
    collection_key: dict[str, str] = {}
    new_collections: list[tuple[str, dict[str, Any]]] = []
    by_resource = {c.resource: c for c in parsed.collections}

    def place_collection(resource: str, seen: frozenset[str] = frozenset()) -> str:
        if resource in collection_key:
            return collection_key[resource]
        collection = by_resource[resource]
        parent = ""
        if collection.parent in by_resource and collection.parent not in seen:
            parent = place_collection(collection.parent, seen | {resource})
        path = (lib._path(parent) if parent else ()) + (collection.name or "Untitled",)  # noqa: SLF001
        key = lib.collection_paths.get(path, "")
        if not key:
            key = _new_key(lib.taken)
            data = {"key": key, "name": collection.name or "Untitled", "parentCollection": parent or False}
            lib.collections[key] = data
            lib.collection_paths[path] = key
            new_collections.append((key, data))
            report["collections_new"] += 1
        collection_key[resource] = key
        return key

    for collection in parsed.collections:
        place_collection(collection.resource)
    filed: dict[str, set[str]] = {}
    for collection in parsed.collections:
        for member in collection.items:
            filed.setdefault(member, set()).add(collection_key[collection.resource])

    held_md5 = set(lib.md5.values())
    item_key: dict[str, str] = {}
    records: list[tuple[str, dict[str, Any]]] = []
    files: list[tuple[str, dict[str, Any], zipfile.ZipInfo]] = []
    related: list[tuple[str, list[str]]] = []

    for item in parsed.items:
        data = dict(item.data)
        kind = str(data.get("itemType") or "")
        if kind == "attachment":
            info = archive.member(item.path)
            if info is None:
                if item.path:
                    report["missing_files"].append(item.path)
                elif data.get("url"):
                    key = _new_key(lib.taken)
                    records.append((key, dict(data, key=key, linkMode="linked_url", dateAdded=now, dateModified=now)))
                    report["links_new"] += 1
                continue
            md5 = archive.md5(info)
            if md5 in held_md5:
                continue
            held_md5.add(md5)
            key = _new_key(lib.taken)
            files.append((key, _attachment_data(data, info, key, "", now), info))
            item_key[item.resource] = key
            report["attachments_new"] += 1
            report["files_new"] += 1
            report["bytes_new"] += info.file_size
            continue
        if kind == "note":
            text = _norm(str(data.get("note") or ""))
            key = lib.standalone_notes.get(text, "")
            if not key:
                key = _new_key(lib.taken)
                note = dict(data, key=key, dateAdded=now, dateModified=now,
                            collections=sorted(filed.get(item.resource, set())))
                records.append((key, note))
                lib.standalone_notes[text] = key
                report["notes_new"] += 1
            item_key[item.resource] = key
            continue

        report["papers"] += 1
        key, how = lib.match(item)
        existing = lib.items.get(key) if key else None
        imported_collections = filed.get(item.resource, set())
        if existing is not None:
            report["matched_by"][how] += 1
            merged = merge_paper(existing, data, imported_collections, key)
            if _without(merged, "dateModified") == _without(existing, "dateModified"):
                report["unchanged"] += 1
            else:
                merged["dateModified"] = now
                records.append((key, merged))
                report["updated"] += 1
        else:
            if item.prma_key and item.prma_key not in lib.taken:
                key = item.prma_key  # a fresh library: the paper keeps its key
                lib.taken.add(key)
            else:
                key = _new_key(lib.taken)
            merged = dict(data, key=key, collections=sorted(imported_collections), dateModified=now)
            merged.setdefault("dateAdded", now)
            records.append((key, merged))
            report["new"] += 1
            title = _title_key(merged)
            if title:
                lib.by_title.setdefault(title, key)
            doi = normalize_doi(merged.get("DOI"))
            if doi:
                lib.by_doi.setdefault(doi, key)
        lib.items[key] = merged
        item_key[item.resource] = key
        if item.related:
            related.append((key, item.related))

        children = [lib.items[c] | {"key": c} for c in lib.children.get(key, []) if c in lib.items]
        have_notes = {_norm(str(c.get("note") or "")) for c in children if c.get("itemType") == "note"}
        have_md5 = {lib.md5.get(str(c["key"]), "") for c in children if c.get("itemType") == "attachment"}
        have_urls = {str(c.get("url") or "") for c in children if c.get("itemType") == "attachment" and c.get("url")}
        for resource, note in item.notes:
            text = _norm(str(note.get("note") or ""))
            if not text or text in have_notes:
                continue
            note_key = _new_key(lib.taken)
            records.append((note_key, dict(note, key=note_key, parentItem=key, dateAdded=now, dateModified=now)))
            have_notes.add(text)
            item_key[resource] = note_key
            report["notes_new"] += 1
        for attachment in item.attachments:
            info = archive.member(attachment.path)
            if info is None:
                if attachment.path:
                    report["missing_files"].append(attachment.path)
                    continue
                url = str(attachment.data.get("url") or "")
                if not url or url in have_urls:
                    continue
                link_key = _new_key(lib.taken)
                records.append((link_key, dict(attachment.data, key=link_key, parentItem=key, linkMode="linked_url",
                                               dateAdded=now, dateModified=now)))
                have_urls.add(url)
                report["links_new"] += 1
                continue
            if info.file_size > MAX_FILE_BYTES:
                report["skipped"].append(f"{posixpath.basename(info.filename)}: larger than 2 GB")
                continue
            md5 = archive.md5(info)
            if md5 in have_md5:
                continue
            att_key = _new_key(lib.taken)
            files.append((att_key, _attachment_data(attachment.data, info, att_key, key, now), info))
            have_md5.add(md5)
            report["attachments_new"] += 1
            report["files_new"] += 1
            report["bytes_new"] += info.file_size

    # Related links, now that every paper has its key.
    by_key = dict(records)
    for key, resources in related:
        targets = [item_key[r] for r in resources if r in item_key and item_key[r] != key]
        if not targets:
            continue
        data = by_key.get(key) or dict(lib.items[key])
        have = set(zotero_rdf.relation_keys(data))
        extra = [t for t in targets if t not in have]
        if not extra:
            continue
        relations = dict(data.get("relations") or {})
        current = relations.get("dc:relation") or []
        current = [current] if isinstance(current, str) else list(current)
        relations["dc:relation"] = current + [RELATION_PREFIX + t for t in extra]
        data = dict(data, relations=relations)
        if key not in by_key:
            data["dateModified"] = now
            records.append((key, data))
            if report["unchanged"]:
                report["unchanged"] -= 1
                report["updated"] += 1
        else:
            records = [(k, data if k == key else d) for k, d in records]
        by_key[key] = data

    if not apply:
        return report
    free = shutil.disk_usage(native.cache_dir if native.cache_dir.exists() else native.cache_dir.parent).free
    if report["bytes_new"] + 1024 * 1024 * 1024 > free:
        raise TransferError("not enough disk space for the files in this import")

    papers_first = [r for r in records if not r[1].get("parentItem")] + [r for r in records if r[1].get("parentItem")]
    native.put_records(new_collections, papers_first)
    log(f"records: {len(new_collections)} collections, {len(records)} items written")
    native.incoming_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    for index, (key, data, info) in enumerate(files, 1):
        if cancelled():
            report["skipped"].append(f"stopped after {index - 1} of {len(files)} files")
            break
        part = native.incoming_dir / f"import-{key}.part"
        try:
            archive.extract(info, part)
            native.place(key, part, str(data.get("filename") or "file.pdf"), int(time.time() * 1000))
            native.put_records([], [(key, data)])
        except (OSError, TransferError, zipfile.BadZipFile) as error:
            report["skipped"].append(f"{posixpath.basename(info.filename)}: {error}")
        finally:
            part.unlink(missing_ok=True)
        if index % 50 == 0 or index == len(files):
            log(f"files: {index} of {len(files)}")
    return report


def _attachment_data(data: dict[str, Any], info: zipfile.ZipInfo, key: str, parent: str, now: str) -> dict[str, Any]:
    filename = safe_name(unicodedata.normalize("NFC", posixpath.basename(info.filename)))
    content_type = str(data.get("contentType") or "") or (mimetypes.guess_type(filename)[0] or "application/octet-stream")
    out = {k: v for k, v in data.items() if k not in ("path", "linkMode", "filename")}
    out.update({"key": key, "itemType": "attachment", "linkMode": "imported_file", "filename": filename,
                "contentType": content_type, "dateAdded": now, "dateModified": now})
    out.setdefault("title", filename)
    if parent:
        out["parentItem"] = parent
    else:
        out.pop("parentItem", None)
    return out

