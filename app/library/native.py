"""A library kept by this server: Zotero's JSON in the database, the files on
its own disk. Nothing else is asked.

library.source: native in config.yaml for the server's library, or "Keep my
library here" for a user's own (app/models/user_library.py). Papers arrive
through the Zotero plugin and the browser connector (app/library/ingest.py),
or all at once from a ZoteroWebDAV server (import_remote, `manage
import-library`).

What is stored (app/core/db.py has the buckets):

    libraries            <id>               {rev, created}
    library_items        <id>/<item key>    {rev, updated, data}
    library_collections  <id>/<key>         {rev, updated, data}
    library_files        <id>/<attach key>  {md5, size, mtime, name, ok, updated}

<id> is "server" or "u<user id>", the same as the library's cache folder.
Every write bumps the library's rev, so a reader in another process (the
server, while `manage import-library` writes) sees that something moved with
one small read, and reloads.

Each file is <cache folder>/remote-files/<attachment key>/<md5>/<name>: the
very path a ZoteroWebDAV library's copy had (app/library/remote.py), so a
library moved here keeps every path the content queue recorded, and nothing
already worked out for its papers is done again. A file arrives in pieces in
<cache folder>/incoming/ and is moved into place whole.

The database is backed up with everything else; the files are not (they are
far too large for the daily backup): `manage verify-library` checks them, and
copying remote-files/ elsewhere is a backup.

A file can also be known before it is here: a library_files row with a
fetch field ("<scheme>:<what>", ok false) names where it comes from, and its
path is <attachment key>/<dir>/<name>, dir chosen when the row was written.
The first ensure_pdf downloads it through FETCHERS[scheme] (a Mendeley
account's files, app/mendeley/) and keeps it at that same path, so what the
content queue recorded for the paper stays true.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import threading
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from app.core.db import (
    BUCKET_LIBRARIES,
    BUCKET_LIBRARY_COLLECTIONS,
    BUCKET_LIBRARY_FILES,
    BUCKET_LIBRARY_ITEMS,
    Store,
)
from app.library.remote import (
    JsonLibrary,
    RemoteError,
    RemoteLibrary,
    attachment_of,
    fetch_file,
    file_path,
    safe_name,
)

INCOMING_DIR = "incoming"
HASH_CHUNK = 1024 * 1024

# Who downloads a file that is known but not here yet, by the instance (the
# store's scope) and the scheme of its row's fetch field: fetcher(fetch, dest)
# writes the whole file to dest or raises. Registered by each instance's
# MendeleyService (app/mendeley/service.py, app/worlds.py).
FETCHERS: dict[tuple[str, str], Callable[[str, Path], None]] = {}


class NativeError(Exception):
    """A refusal, with the HTTP status the ingest route answers."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def md5_of(path: Path) -> str:
    digest = hashlib.md5()  # noqa: S324 -- Zotero's own file checksum, not security
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(HASH_CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def exists(store: Store, library_id: str) -> bool:
    """Whether this server keeps a library by that id."""
    return store.get(BUCKET_LIBRARIES, library_id) is not None


def create(store: Store, library_id: str) -> None:
    """Makes the library (empty) if it is not there yet."""
    with store.transaction() as tx:
        if tx.get(BUCKET_LIBRARIES, library_id) is None:
            tx.put(BUCKET_LIBRARIES, library_id, {"rev": 0, "created": _now()})


class NativeLibrary(JsonLibrary):
    """Same face as zotero.Library and RemoteLibrary, plus the writes the
    ingest routes make."""

    def __init__(self, store: Store, library_id: str, cache_dir: Path) -> None:
        super().__init__(cache_dir)
        self.store = store
        self.library_id = library_id
        self.incoming_dir = cache_dir / INCOMING_DIR
        self._prefix = f"{library_id}/"
        self._piece_locks: dict[str, threading.Lock] = {}
        self._collection_data: dict[str, dict[str, Any]] = {}

    @property
    def sqlite_path(self) -> str:
        return "this server's library"

    # -- reading -------------------------------------------------------------

    def _stored_rev(self) -> int:
        record = self.store.get(BUCKET_LIBRARIES, self.library_id)
        return int(record.get("rev") or 0) if record else 0

    def _strip(self, key: Any) -> str:
        return str(key)[len(self._prefix):]

    def _load_mirror(self) -> None:
        """Everything from the database. Under the lock."""
        self._loaded = True
        self._rev = self._stored_rev()
        self._items = {
            self._strip(key): {"rev": int(rec.get("rev") or 0), "updated": str(rec.get("updated") or ""), "data": rec.get("data") or {}}
            for key, rec in self.store.all_prefixed(BUCKET_LIBRARY_ITEMS, self._prefix)
        }
        self._collection_data = {
            self._strip(key): dict(rec.get("data") or {})
            for key, rec in self.store.all_prefixed(BUCKET_LIBRARY_COLLECTIONS, self._prefix)
            if not (rec.get("data") or {}).get("deleted")
        }
        self._collections = {key: str(data.get("name") or "") for key, data in self._collection_data.items()}
        self._attachments = {self._strip(key): rec for key, rec in self.store.all_prefixed(BUCKET_LIBRARY_FILES, self._prefix)}

    def _collection_records(self) -> dict[str, dict[str, Any]]:
        return self._collection_data

    def _file_of(self, attach_key: str, data: dict[str, Any]) -> str | None:
        """Any attachment whose file was stored here, linked ones too: the
        plugin sends a linked file's bytes like an imported one's."""
        held = self._attachments.get(attach_key)
        if not held or not (held.get("ok") or held.get("fetch")):
            return None
        name = str(held.get("name") or "") or str(data.get("filename") or "") or "file.pdf"
        return str(file_path(self.files_dir, attach_key, str(held.get("dir") or held.get("md5") or ""), name))

    def ensure_pdf(self, path: str | Path) -> Path | None:
        """The file at path when it is one of this library's: on disk, or
        downloaded now when its row says where from (FETCHERS). None when
        it is neither, or the download failed."""
        path = Path(path)
        attach_key = attachment_of(path)
        if attach_key is None or self.files_dir not in path.parents:
            return None
        if path.is_file():
            return path
        with self._lock:
            if not self._loaded:
                self._load_mirror()
            held = dict(self._attachments.get(attach_key) or {})
            lock = self._piece_locks.setdefault("fetch:" + attach_key, threading.Lock())
        fetch = str(held.get("fetch") or "")
        fetcher = FETCHERS.get((self.store.scope, fetch.partition(":")[0]))
        if held.get("ok") or not fetch or fetcher is None:
            return None
        with lock:
            if path.is_file():
                return path
            self.incoming_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            part = self.incoming_dir / f"fetch-{attach_key}.part"
            try:
                fetcher(fetch, part)
                self.place(attach_key, part, str(held.get("name") or "file.pdf"), int(held.get("mtime") or 0),
                           folder=str(held.get("dir") or ""))
            except Exception as error:  # noqa: BLE001 -- any failure means "no file yet"; the next open tries again
                print(f"[library] could not fetch {attach_key} ({fetch.partition(':')[0]}): {error}", flush=True)
                return None
            finally:
                part.unlink(missing_ok=True)
        return path if path.is_file() else None

    def stamp(self) -> tuple[Any, ...]:
        """Changes whenever the library does, in this process or another.
        Never None: an empty library is still a library."""
        with self._lock:
            if not self._loaded or self._stored_rev() != self._rev:
                self._load_mirror()
            self.error = ""
            return (self._rev, len(self._items), len(self._attachments))

    def poll_now(self) -> None:
        """Nothing to ask: stamp() always reads the database."""

    def counts(self) -> dict[str, int]:
        with self._lock:
            if not self._loaded:
                self._load_mirror()
            return {
                "items": len(self._items),
                "collections": len(self._collections),
                "files": sum(1 for row in self._attachments.values() if row.get("ok")),
                "rev": self._rev,
            }

    def records_of(self, zkey: str) -> list[tuple[str, dict[str, Any]]]:
        """An item and its live children, parent first, as stored: what
        moving the paper to another library writes there."""
        with self._lock:
            if not self._loaded:
                self._load_mirror()
            held = self._items.get(zkey)
            if held is None or (held.get("data") or {}).get("deleted"):
                return []
            out = [(zkey, dict(held.get("data") or {}))]
            for key, entry in sorted(self._items.items()):
                data = entry.get("data") or {}
                if data.get("parentItem") == zkey and not data.get("deleted"):
                    out.append((key, dict(data)))
            return out

    def stored_file(self, attach_key: str) -> tuple[Path, dict[str, Any]] | None:
        """An attachment's file on disk and its record ({md5, size, mtime,
        name}), or None when no whole file is stored for it."""
        with self._lock:
            if not self._loaded:
                self._load_mirror()
            held = self._attachments.get(attach_key)
            data = (self._items.get(attach_key) or {}).get("data") or {}
            path = self._file_of(attach_key, data)
            if held is None or path is None or not Path(path).is_file():
                return None
            return Path(path), dict(held)

    def drop_files(self, attach_keys: list[str]) -> None:
        """Removes attachments' files from disk and forgets them."""
        rows = {}
        for key in attach_keys:
            shutil.rmtree(self.files_dir / key, ignore_errors=True)
            rows[key] = {"md5": "", "size": 0, "mtime": 0, "name": "", "ok": False, "updated": _now()}
        self.put_files(rows)

    # -- writing -------------------------------------------------------------

    def mark_deleted(self, zkeys: list[str]) -> int:
        """Deletes items for good (the trash emptied, app/library/trash.py):
        each is written back with Zotero's deleted flag, which every read
        skips. Returns how many were marked."""
        with self._lock:
            if not self._loaded:
                self._load_mirror()
            items = []
            for zkey in zkeys:
                held = self._items.get(zkey)
                if held is None or (held.get("data") or {}).get("deleted"):
                    continue
                data = dict(held.get("data") or {})
                data["deleted"] = 1
                items.append((zkey, data))
        if not items:
            return 0
        results = self.put_records([], items)
        return sum(1 for row in results if row.get("ok"))

    def put_records(self, collections: list[tuple[str, dict[str, Any]]], items: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
        """Stores collections, then items, each as given (Zotero's JSON, no
        version). One that is already exactly so is left alone (changed
        false) and keeps its rev. [{kind, key, ok, changed, error}]."""
        results: list[dict[str, Any]] = []
        with self._lock:
            if not self._loaded:
                self._load_mirror()
            behind = False
            written_items: dict[str, dict[str, Any]] = {}
            written_collections: dict[str, dict[str, Any]] = {}
            with self.store.transaction() as tx:
                meta = tx.get(BUCKET_LIBRARIES, self.library_id) or {"rev": 0, "created": _now()}
                rev = int(meta.get("rev") or 0)
                behind = rev != self._rev
                now = _now()
                for kind, bucket, records, written in (
                    ("collection", BUCKET_LIBRARY_COLLECTIONS, collections, written_collections),
                    ("item", BUCKET_LIBRARY_ITEMS, items, written_items),
                ):
                    for key, data in records:
                        current = tx.get(bucket, self._prefix + key)
                        if current is not None and current.get("data") == data:
                            results.append({"kind": kind, "key": key, "ok": True, "changed": False, "error": ""})
                            continue
                        rev += 1
                        record = {"rev": rev, "updated": now, "data": data}
                        tx.put(bucket, self._prefix + key, record)
                        written[key] = record
                        results.append({"kind": kind, "key": key, "ok": True, "changed": True, "error": ""})
                meta["rev"] = rev
                tx.put(BUCKET_LIBRARIES, self.library_id, meta)
            if behind:
                self._load_mirror()
            else:
                for key, record in written_items.items():
                    self._items[key] = record
                for key, record in written_collections.items():
                    if record["data"].get("deleted"):
                        self._collections.pop(key, None)
                        self._collection_data.pop(key, None)
                    else:
                        self._collections[key] = str(record["data"].get("name") or "")
                        self._collection_data[key] = dict(record["data"])
                self._rev = rev
        return results

    def put_piece(self, key: str, filename: str, size: int, offset: int, mtime: int, data: bytes) -> dict[str, Any]:
        """One piece of an attachment's file, in order; offset 0 starts the
        file over. The whole file is moved into place, and the attachment
        points at it, only when the last piece arrives. Pieces are checked
        for length by the caller (app/library/ingest.py)."""
        with self._lock:
            if not self._loaded:
                self._load_mirror()
            entry = self._items.get(key)
            lock = self._piece_locks.setdefault(key, threading.Lock())
        if entry is None or (entry.get("data") or {}).get("itemType") != "attachment":
            raise NativeError(404, f"the library has no attachment {key}: send its item first")
        with lock:
            self.incoming_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            part = self.incoming_dir / f"{key}.part"
            if offset == 0:
                mode = "wb"
            else:
                have = part.stat().st_size if part.exists() else -1
                if have != offset:
                    raise NativeError(409, "the library refused this piece: start the file again from offset 0")
                mode = "ab"
            with open(part, mode) as handle:
                handle.write(data)
            received = offset + len(data)
            if received < size:
                return {"received": received, "done": False}
            if received > size:
                part.unlink(missing_ok=True)
                raise NativeError(409, "the file came out longer than its size: start it again from offset 0")
            self.place(key, part, filename, mtime)
            return {"received": size, "done": True}

    def place(self, key: str, source: Path, filename: str, mtime: int, md5: str = "", move: bool = True,
              folder: str = "") -> dict[str, Any]:
        """Puts a whole file in place as the attachment's, and records it.
        The file is moved (or copied, move false) to its path first, so the
        record never points at a file that is not there. Any older file of
        the same attachment is removed afterwards. folder: the directory it
        goes in, when not its md5 (a file whose path was given out before it
        arrived, see ensure_pdf)."""
        md5 = md5 or md5_of(source)
        folder = folder or md5
        name = safe_name(unicodedata.normalize("NFC", filename or "file.pdf"))
        dest = file_path(self.files_dir, key, folder, name)
        if source.resolve() != dest.resolve():
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp = dest.with_name(f".{dest.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            try:
                if move:
                    shutil.move(str(source), tmp)
                else:
                    shutil.copyfile(source, tmp)
                os.replace(tmp, dest)
            finally:
                tmp.unlink(missing_ok=True)
        if mtime:
            os.utime(dest, (mtime / 1000, mtime / 1000))
        record = {"md5": md5, "size": dest.stat().st_size, "mtime": int(mtime or dest.stat().st_mtime * 1000), "name": name,
                  "ok": True, "updated": _now()}
        if folder != md5:
            record["dir"] = folder
        self.put_files({key: record})
        # A replaced file's old copy: nothing points at it any more.
        for older in (self.files_dir / key).iterdir():
            if older.is_dir() and older.name != folder:
                shutil.rmtree(older, ignore_errors=True)
        return record

    def put_files(self, rows: dict[str, dict[str, Any]]) -> None:
        """Records attachments' files (already on disk) in one write."""
        if not rows:
            return
        with self._lock:
            if not self._loaded:
                self._load_mirror()
            with self.store.transaction() as tx:
                meta = tx.get(BUCKET_LIBRARIES, self.library_id) or {"rev": 0, "created": _now()}
                rev = int(meta.get("rev") or 0)
                behind = rev != self._rev
                for key, record in rows.items():
                    tx.put(BUCKET_LIBRARY_FILES, self._prefix + key, record)
                meta["rev"] = rev + 1
                tx.put(BUCKET_LIBRARIES, self.library_id, meta)
            if behind:
                self._load_mirror()
            else:
                self._attachments.update(rows)
                self._rev = rev + 1

    # -- checking ------------------------------------------------------------

    def verify(self, progress: Callable[[int, int], None] | None = None) -> dict[str, Any]:
        """Re-reads every stored file: there, and its md5 still what was
        recorded. {checked, ok, missing: [keys], damaged: [keys], bytes}."""
        with self._lock:
            if not self._loaded:
                self._load_mirror()
            rows = {key: dict(row) for key, row in self._attachments.items() if row.get("ok")}
            items = {key: dict(entry.get("data") or {}) for key, entry in self._items.items()}
        report: dict[str, Any] = {"checked": 0, "ok": 0, "missing": [], "damaged": [], "bytes": 0}
        for index, (key, row) in enumerate(sorted(rows.items()), 1):
            path = self._file_of(key, items.get(key, {}))
            report["checked"] += 1
            if path is None or not Path(path).is_file():
                report["missing"].append(key)
            elif md5_of(Path(path)) != row.get("md5"):
                report["damaged"].append(key)
            else:
                report["ok"] += 1
                report["bytes"] += Path(path).stat().st_size
            if progress is not None:
                progress(index, len(rows))
        return report


# -- moving a ZoteroWebDAV library here ---------------------------------------


def import_remote(
    remote: RemoteLibrary,
    native: NativeLibrary,
    apply: bool,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Copies a ZoteroWebDAV library into a native one: every item and
    collection as the server has it, and every attachment's file, checked
    against the md5 the server recorded. Only GET requests reach the server.

    Files already fetched into the remote library's folder are used where
    they are when the two libraries share a folder (the same id), else
    copied; the rest are downloaded. Without apply, nothing is downloaded
    or written: the report says what would be.

    Safe to run again: records the native library already holds as they are
    stay unchanged, and files already in place are only checked."""
    pulled = remote._pull(0, False, None, True, "")  # noqa: SLF001 -- the whole library, as a first look takes it
    items: dict[str, dict[str, Any]] = {}
    collections: dict[str, dict[str, Any]] = {}
    for record in pulled.get("records") or []:
        key = str(record.get("key") or "")
        if not key:
            continue
        target = collections if record.get("kind") == "collection" else items
        if record.get("deleted"):
            target.pop(key, None)
            continue
        data = dict(record.get("data") or {})
        data.pop("version", None)
        data["key"] = key
        target[key] = data
    held: dict[str, dict[str, Any]] = {key: row for key, row in (pulled.get("attachments") or {}).items() if row.get("ok")}

    report: dict[str, Any] = {
        "applied": apply,
        "items": sum(1 for d in items.values() if d.get("itemType") not in ("attachment", "note", "annotation")),
        "attachments": sum(1 for d in items.values() if d.get("itemType") == "attachment"),
        "notes": sum(1 for d in items.values() if d.get("itemType") == "note"),
        "collections": len(collections),
        "files": 0,
        "files_in_place": 0,
        "files_to_copy": 0,
        "files_to_download": 0,
        "files_without_item": 0,
        "bytes_in_place": 0,
        "downloaded": 0,
        "md5_mismatch": [],
        "failed": [],
        "missing_on_server": [],
        "records_changed": 0,
    }
    plan: list[tuple[str, dict[str, Any], Path, Path, str]] = []  # key, row, source path, dest path, how
    for key, row in sorted(held.items()):
        data = items.get(key)
        if data is None or data.get("itemType") != "attachment":
            report["files_without_item"] += 1
            continue
        report["files"] += 1
        filename = str(data.get("filename") or "") or "file.pdf"
        source = file_path(remote.files_dir, key, str(row.get("md5") or ""), filename)
        dest = file_path(native.files_dir, key, str(row.get("md5") or ""), filename)
        if dest.is_file():
            report["files_in_place"] += 1
            report["bytes_in_place"] += dest.stat().st_size
            plan.append((key, row, dest, dest, "check"))
        elif source.is_file():
            report["files_to_copy"] += 1
            plan.append((key, row, source, dest, "copy"))
        else:
            report["files_to_download"] += 1
            plan.append((key, row, dest, dest, "download"))
    if not apply:
        return report

    changed = native.put_records(sorted(collections.items()), _parents_first(items))
    report["records_changed"] = sum(1 for r in changed if r["changed"])
    log(f"records: {len(changed)} written ({report['records_changed']} changed)")

    rows: dict[str, dict[str, Any]] = {}
    for index, (key, row, source, dest, how) in enumerate(plan, 1):
        expected = str(row.get("md5") or "")
        try:
            if how == "download":
                _fetch_patiently(remote.remote, key, dest)
                report["downloaded"] += 1
            elif how == "copy":
                dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                tmp = dest.with_name(f".{dest.name}.{os.getpid()}.tmp")
                shutil.copyfile(source, tmp)
                os.replace(tmp, dest)
            actual = md5_of(dest)
            if expected and actual != expected and how != "download":
                # A cached copy that is not the server's file: fetch it again.
                _fetch_patiently(remote.remote, key, dest)
                report["downloaded"] += 1
                actual = md5_of(dest)
            if expected and actual != expected:
                report["md5_mismatch"].append(key)
        except RemoteError as error:
            if getattr(error, "status", 0) == 404:
                # The server lists the attachment but holds no file for it:
                # there is nothing to copy, so nothing is lost.
                report["missing_on_server"].append(key)
            else:
                report["failed"].append({"key": key, "error": str(error)})
            continue
        except OSError as error:
            report["failed"].append({"key": key, "error": str(error) if isinstance(error, RemoteError) else type(error).__name__})
            continue
        stat = dest.stat()
        rows[key] = {"md5": expected or actual, "size": stat.st_size, "mtime": int(row.get("mtime") or stat.st_mtime * 1000),
                     "name": dest.name, "ok": True, "updated": _now()}
        if index % 100 == 0 or index == len(plan):
            log(f"files: {index} of {len(plan)} checked ({report['downloaded']} downloaded, {len(report['failed'])} failed)")
        if len(rows) >= 500:
            native.put_files(rows)
            rows = {}
    native.put_files(rows)
    return report


def _fetch_patiently(remote: Any, key: str, dest: Path, waits: tuple[int, ...] = (5, 15, 30, 60, 120)) -> None:
    """fetch_file, waiting and trying again while the server rate limits
    (HTTP 429) or passes on a proxy failure."""
    for wait in (*waits, None):
        try:
            fetch_file(remote, key, dest)
            return
        except RemoteError as error:
            if wait is None or getattr(error, "status", 0) not in (429, 502, 503, 504):
                raise
        time.sleep(wait)


def _parents_first(items: dict[str, dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """Papers before their attachments and notes, so a reader never meets a
    child whose parent is not there yet."""
    tops = [(k, d) for k, d in sorted(items.items()) if not d.get("parentItem")]
    children = [(k, d) for k, d in sorted(items.items()) if d.get("parentItem")]
    return tops + children
