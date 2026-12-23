"""Scratch lists' papers: imported and worked out in full, but kept out of
every library until someone imports them into theirs.

One store for the server, a library kept here (app/library/native.py) with
the id "scratch", in <cache>/libraries/scratch/. Lists are shared, so their
scratch papers are too. What a person reads -- search, the Library list,
/api/exists -- does not look at it: a request reads its user's library
(app/library/registry.py), and this is nobody's. The exceptions name the
paper or its list: a search of one scratch list (GET /api/papers?on=), GET
/api/paper, and a document's citations, so the citation add-ins can cite a
scratch paper (from the reader's own copy when they have one).

The content queue reads it too (registry.Union, last, so a paper someone
already has is worked out from their copy), so every stage runs and a paper
imported later has its results waiting under the same key.

A paper leaves the store when no scratch list holds it any more (sweep): its
records and files go, and so do its worked-out results, unless a library
has it -- then they are that library's paper's results.

Importing a paper (promote) writes its records and files into the person's
own library under the same Zotero keys, so its paper key (the DOI, else
nodoi-zotero-<zkey>) and everything worked out for it carry over. The
scratch copy stays while a scratch list holds it, for anyone else on that
list.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable

from app.core import db
from app.library import ingest
from app.library.catalogue import Paper
from app.library.native import NativeLibrary
from app.library.service import LibraryService, open_native

LIBRARY_ID = "scratch"
KIND = "scratch"


def is_scratch(record: dict[str, Any] | None) -> bool:
    return bool(record) and record.get("kind") == KIND


def held_keys(store: db.Store) -> set[str]:
    """Every paper key on a scratch list, list or shelf, in lowercase (a row's
    DOI may be written in another case than its paper's), deleted lists too
    (they can be put back until they are purged)."""
    out: set[str] = set()
    for _, record in store.all(db.BUCKET_BOARDS):
        if not is_scratch(record):
            continue
        doc = record.get("doc") or {}
        for row in (doc.get("items") or []) + (doc.get("staging") or []):
            if row.get("key"):
                out.add(str(row["key"]).lower())
    return out


class Scratch:
    def __init__(self, cfg: Any, store: db.Store, folder: Path) -> None:
        self.store = store
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.library: NativeLibrary = open_native(store, LIBRARY_ID, folder)
        self.service = LibraryService(cfg, library=self.library, index_path=folder / "search.db", source_id=LIBRARY_ID, store=store)
        self.service.load()
        # Set by main: the content service, whose results a discarded paper's
        # key loses; and whether a real library holds a key.
        self.content: Any = None
        self.in_a_library: Callable[[str], bool] = lambda key: False
        # Whether a scratch import is running: it stores a paper, then adds
        # its row, so nothing is swept meanwhile (the next sweep catches up).
        self.busy: Callable[[], bool] = lambda: False
        self._lock = threading.Lock()

    @property
    def catalogue(self) -> Any:
        return self.service.catalogue

    def start(self, settings: Any) -> None:
        self.service.start(settings)

    async def stop(self) -> None:
        await self.service.stop()

    def close(self) -> None:
        self.service.close()

    def sync(self) -> None:
        """Reads the store now, rather than at the watcher's next turn."""
        self.service._load_and_sync()

    def target(self) -> ingest.Target:
        return ingest.Target(None, "scratch", self.service, native=self.library)

    def paper_for_zkey(self, zkey: str) -> Paper | None:
        return self.catalogue.find(zkey) if zkey else None

    # -- leaving -------------------------------------------------------------

    def sweep(self) -> list[str]:
        """Discards every paper no scratch list holds. -> their keys."""
        if self.busy():
            return []
        with self._lock:
            self.sync()
            wanted = held_keys(self.store)
            doomed = []
            for paper in self.catalogue.all():
                if paper.key.lower() in wanted:
                    continue
                if self.library.records_of(str(paper.record.get("zkey") or "")):
                    doomed.append(paper)
            if doomed:
                self._discard(doomed)
            return [paper.key for paper in doomed]

    def _discard(self, papers: list[Paper]) -> None:
        zkeys: list[str] = []
        attachments: list[str] = []
        for paper in papers:
            for key, data in self.library.records_of(str(paper.record.get("zkey") or "")):
                zkeys.append(key)
                if data.get("itemType") == "attachment":
                    attachments.append(key)
        if attachments:
            self.library.drop_files(attachments)
        self.library.mark_deleted(zkeys)
        self.sync()
        forget = [paper.key for paper in papers if not self.in_a_library(paper.key)]
        if forget and self.content is not None:
            self.content.files.forget(forget)
            self.content.pool.drop_paper(forget)
            self.content.dirty = True

    # -- into a library --------------------------------------------------------

    def promote(self, keys: list[str], target: ingest.Target, mine: Any) -> list[dict[str, Any]]:
        """Writes each paper into target (the caller's library; mine is its
        catalogue) under the same keys. -> [{key, title, state, message}],
        state "imported", "exists" or "failed"."""
        out: list[dict[str, Any]] = []
        self.sync()
        for key in keys:
            have = mine.get(key) if mine is not None else None
            paper = self.catalogue.get(key)
            title = str((paper.record if paper is not None else {}).get("title") or "")
            if have is not None:
                out.append({"key": key, "title": str(have.record.get("title") or ""), "state": "exists", "message": "already in your library"})
                continue
            if paper is None:
                out.append({"key": key, "title": title, "state": "failed", "message": "not on the scratch pad any more"})
                continue
            if mine is not None:
                found, _ = mine.match(str(paper.record.get("doi") or ""), "" if paper.record.get("doi") else title)
                if found is not None:
                    out.append({"key": key, "title": title, "state": "exists", "message": "already in your library"})
                    continue
            try:
                self._copy(str(paper.record.get("zkey") or ""), target)
            except (ingest.IngestError, OSError) as error:
                out.append({"key": key, "title": title, "state": "failed", "message": str(error)})
                continue
            out.append({"key": key, "title": title, "state": "imported", "message": ""})
        if target.native is not None and target.service is not None and any(r["state"] == "imported" for r in out):
            # A library kept here is read at once, so the paper is there
            # before anything looks for it.
            target.service._load_and_sync()
        return out

    def _copy(self, zkey: str, target: ingest.Target) -> None:
        records = self.library.records_of(zkey)
        if not records:
            raise ingest.IngestError(404, "not on the scratch pad any more")
        result = ingest.store(target, [{"key": key, "data": data} for key, data in records], [])
        failed = [r for r in result["results"] if not r.get("ok")]
        if failed:
            raise ingest.IngestError(424, str(failed[0].get("error") or "the library refused it"))
        service = target.service
        if service is not None and hasattr(service, "restore_saved"):
            service.restore_saved([zkey])
        for key, data in records[1:]:
            if data.get("itemType") != "attachment":
                continue
            found = self.library.stored_file(key)
            if found is None:
                continue
            path, held = found
            name = str(held.get("name") or data.get("filename") or "file.pdf")
            mtime = int(held.get("mtime") or time.time() * 1000)
            if target.native is not None:
                target.native.place(key, path, name, mtime, md5=str(held.get("md5") or ""), move=False)
                continue
            size = path.stat().st_size
            with open(path, "rb") as handle:
                for offset in range(0, size, ingest.UPLOAD_PIECE):
                    ingest.store_piece(target, key, name, size, offset, mtime, handle.read(ingest.UPLOAD_PIECE))

