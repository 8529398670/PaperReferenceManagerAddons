"""The library's trash: papers deleted from the app, kept until the trash is
emptied by hand.

A paper in the trash is hidden from everything that reads the catalogue (the
Library list, search, the add-ins), but its record, its indexed text and its
content results stay, so putting it back is instant. Emptying the trash hides
a paper for good. Nothing here writes to Zotero or a ZoteroWebDAV server: the
library itself is left as it is. Only a library this server keeps
(app/library/native.py) has its emptied papers deleted for real.

Each record is keyed "<library id>/<paper key>" in BUCKET_PAPER_TRASH:
{key, library, title, year, journal, doi, authors, deleted_at, deleted_by,
emptied}. A record with emptied set is no longer listed and never comes back.
"""
from __future__ import annotations

from typing import Any, Iterable

from app.core import db
from app.models import to_iso, utc_now


def _key(library_id: str, paper_key: str) -> str:
    return f"{library_id}/{paper_key}"


def _prefix(library_id: str) -> str:
    return library_id + "/"


def records(store: db.Store, library_id: str) -> list[dict[str, Any]]:
    """Every trash record of one library, emptied ones too."""
    return [record for _, record in store.all_prefixed(db.BUCKET_PAPER_TRASH, _prefix(library_id))]


def split(store: db.Store, library_id: str) -> tuple[set[str], set[str]]:
    """The keys in the trash, and the keys emptied out of it."""
    listed: set[str] = set()
    emptied: set[str] = set()
    for record in records(store, library_id):
        (emptied if record.get("emptied") else listed).add(record["key"])
    return listed, emptied


def listed(store: db.Store, library_id: str) -> list[dict[str, Any]]:
    """What the Trash view shows, newest deleted first."""
    rows = [record for record in records(store, library_id) if not record.get("emptied")]
    rows.sort(key=lambda record: record.get("deleted_at") or "", reverse=True)
    return rows


def put(store: db.Store, library_id: str, papers: Iterable[dict[str, Any]], user_name: str) -> list[str]:
    """Into the trash. papers are catalogue records (catalogue.public's
    fields). Returns the keys newly trashed; one already there stays as it
    was."""
    now = to_iso(utc_now())
    done: list[str] = []
    with store.transaction() as tx:
        for paper in papers:
            key = paper["key"]
            existing = tx.get(db.BUCKET_PAPER_TRASH, _key(library_id, key))
            if existing is not None and not existing.get("emptied"):
                continue
            tx.put(db.BUCKET_PAPER_TRASH, _key(library_id, key), {
                "key": key,
                "library": library_id,
                "title": paper.get("title", ""),
                "year": paper.get("year"),
                "journal": paper.get("journal", ""),
                "doi": paper.get("doi", ""),
                "authors": list(paper.get("authors") or [])[:20],
                "deleted_at": now,
                "deleted_by": user_name,
                "emptied": False,
            })
            done.append(key)
    return done


def restore(store: db.Store, library_id: str, keys: Iterable[str], forgotten: bool = False) -> list[str]:
    """Out of the trash. An emptied paper comes back only with forgotten
    (a paper saved to the library again). Returns the keys restored."""
    done: list[str] = []
    with store.transaction() as tx:
        for key in keys:
            existing = tx.get(db.BUCKET_PAPER_TRASH, _key(library_id, key))
            if existing is None or (existing.get("emptied") and not forgotten):
                continue
            tx.delete(db.BUCKET_PAPER_TRASH, _key(library_id, key))
            done.append(key)
    return done


def empty(store: db.Store, library_id: str, keys: Iterable[str] | None = None) -> list[str]:
    """Emptied out of the trash for good: every listed paper, or just keys.
    Returns the keys emptied."""
    wanted = set(keys) if keys is not None else None
    done: list[str] = []
    with store.transaction() as tx:
        for stored_key, record in tx.all_prefixed(db.BUCKET_PAPER_TRASH, _prefix(library_id)):
            if record.get("emptied") or (wanted is not None and record["key"] not in wanted):
                continue
            record["emptied"] = True
            record["emptied_at"] = to_iso(utc_now())
            tx.put(db.BUCKET_PAPER_TRASH, stored_key, record)
            done.append(record["key"])
    return done
