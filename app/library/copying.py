"""What of a person's data a copy takes to another account, and what a mirror
keeps in step (app/models/user_data.py, app/models/mirrors.py).

A person's tag colour setting is copied like the template's themes. Of
their data, only their own library is theirs here (app/models/user_library.py): the
one this server keeps for them, "u<user id>" in app/library/native.py, with
its collections, its items, the files stored for its attachments and the
trash of its papers. Everything else people work on in an instance is
shared by everyone in it, so it is registered as not copied, with the
reason.

A library is copied and mirrored as it is: every collection and item keeps
its Zotero key, so an item still points at its collections and its parent
without a map, and a paper keeps what was worked out for it (methods, OCR,
OpenAlex), which is kept once per paper key for everyone. A key the other
library already holds is the same Zotero record arriving twice: it is left
as the other library has it, and counted as skipped.

A file is linked into the other library's folder (copied when the two are on
different disks), at the same path a file stored there would have. A file
that is only known, not stored (a Mendeley file not downloaded yet), is not
copied: its row names the source person's Mendeley account, which the copy
must not use. The attachment arrives without its file.

Never copied, because they hold credentials: the address and key of a
person's ZoteroWebDAV server, their Mendeley connection (and what it
recorded about their Mendeley documents), and their EZproxy login.

Imported at startup by app/worlds.py.
"""
from __future__ import annotations

import base64
import binascii
import copy as copy_module
import os
import re
import secrets
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from app.core.db import (
    BUCKET_LIBRARIES,
    BUCKET_LIBRARY_COLLECTIONS,
    BUCKET_LIBRARY_FILES,
    BUCKET_LIBRARY_ITEMS,
    BUCKET_PAPER_TRASH,
    BUCKET_USERS,
    Record,
    Transaction,
)
from app.instance_files import cache_dir
from app.library.registry import LIBRARIES_DIR
from app.library.remote import REMOTE_FILES_DIR, file_path
from app.library.zotero import normalize_doi, synthetic_key
from app.models.mirrors import MirrorFields, MirrorSkip, MirrorSync
from app.models.transfer import BadBundleError
from app.models.user_data import (
    CopyOptions,
    IDMap,
    PartReport,
    SETTINGS_NOT_MIRRORED,
    register_user_data,
    register_user_data_not_copied,
)
from app.models.users import User

PART_LIBRARY = "library"
# Mirror record ids: a collection's and an item's keys share one id space.
COLLECTION = "c:"
ITEM = "i:"

SHARED_REASON = "shared by everyone in this instance, not one person's: {what}"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def library_id(user_id: int) -> str:
    return f"u{int(user_id)}"


def files_dir(tx: Transaction, user_id: int) -> Path:
    """Where a person's library keeps its files: the folder
    app/library/registry.py gives it, in this instance's cache."""
    return cache_dir(tx.store.dir) / LIBRARIES_DIR / library_id(user_id) / REMOTE_FILES_DIR


def trash_key(key: str, data: dict[str, Any]) -> str:
    """The key an item's trash record is kept under: the paper's key (its
    DOI, else nodoi-zotero-<item key>), not the item's own. An attachment or
    a note has none of its own: "" (app/library/trash.py)."""
    if data.get("parentItem"):
        return ""
    return normalize_doi(data.get("DOI")) or synthetic_key(key)


def has_library(tx: Transaction, user_id: int) -> bool:
    return tx.get(BUCKET_LIBRARIES, library_id(user_id)) is not None


class _Writer:
    """Writes into one person's library inside tx: makes it when it is not
    there yet, and bumps its rev once per record, so every reader (this
    process's NativeLibrary, or another's) sees it moved and reloads."""

    def __init__(self, tx: Transaction, user_id: int) -> None:
        self.tx = tx
        self.library = library_id(user_id)
        self.prefix = self.library + "/"
        meta = tx.get(BUCKET_LIBRARIES, self.library)
        self.meta: Record = meta if meta is not None else {"rev": 0, "created": _now()}
        self.rev = int(self.meta.get("rev") or 0)

    def _bump(self) -> int:
        self.rev += 1
        self.meta["rev"] = self.rev
        self.tx.put(BUCKET_LIBRARIES, self.library, self.meta)
        return self.rev

    def has(self, bucket: str, key: str) -> bool:
        return self.tx.get(bucket, self.prefix + key) is not None

    def put(self, bucket: str, key: str, data: dict[str, Any]) -> None:
        self.tx.put(bucket, self.prefix + key, {"rev": self._bump(), "updated": _now(), "data": data})

    def put_file(self, key: str, row: Record | None) -> None:
        if row is None:
            self.tx.delete(BUCKET_LIBRARY_FILES, self.prefix + key)
        else:
            self.tx.put(BUCKET_LIBRARY_FILES, self.prefix + key, row)
        self._bump()

    def put_trash(self, key: str, trash: Record | None) -> None:
        stored = self.prefix + key
        if trash is None:
            self.tx.delete(BUCKET_PAPER_TRASH, stored)
        else:
            self.tx.put(BUCKET_PAPER_TRASH, stored, {**trash, "key": key, "library": self.library})


def _stored_file(folder: Path, key: str, row: Record) -> Path:
    return file_path(folder, key, str(row.get("dir") or row.get("md5") or ""), str(row.get("name") or "file.pdf"))


def _place_file(source: Path, dest: Path, undo: Callable[[Callable[[], None]], None]) -> bool:
    """Links source at dest (a copy across disks). False when source is not
    there. undo takes back what this made."""
    if not source.is_file():
        return False
    if dest.is_file():
        return True
    made = [parent for parent in reversed(dest.parents) if not parent.exists()]
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.link(source, dest)
    except OSError:
        shutil.copy2(source, dest)

    def take_back() -> None:
        dest.unlink(missing_ok=True)
        for folder in reversed(made):
            try:
                folder.rmdir()
            except OSError:
                pass

    undo(take_back)
    return True


def _mark_native(tx: Transaction, from_user: User, to_user: User) -> None:
    """A person who reads the library kept for them makes the other account
    read its own too, unless that account already has a library of its own
    (kept here, or a ZoteroWebDAV server it set)."""
    from app.models import user_library

    if not user_library.reads_native(from_user):
        return
    _mark_native_user(tx, to_user)


def _mark_native_user(tx: Transaction, to_user: User) -> None:
    """The account reads the library kept for it, unless it already has a
    library of its own (kept here, or a ZoteroWebDAV server it set)."""
    record = tx.get(BUCKET_USERS, to_user.id)
    if record is None or record.get("library_native") or record.get("library_url") or record.get("library_server"):
        return
    record["library_native"] = True
    record["library_set_at"] = _now()
    tx.put(BUCKET_USERS, to_user.id, record)


def _mark_native_for_mirror(tx: Transaction, sync: MirrorSync, user: User) -> None:
    """_mark_native, for the account a mirror writes into."""
    mirror = sync.mirror
    other_id = mirror.from_user_id if user.id == mirror.to_user_id else mirror.to_user_id
    other = tx.get(BUCKET_USERS, other_id)
    if other is not None:
        _mark_native(tx, User.from_record(other), user)


# ---------------------------------------------------------------------------
# copy
# ---------------------------------------------------------------------------


def copy_library(tx: Transaction, from_user: User, to_user: User, ids: IDMap, options: CopyOptions) -> PartReport:
    """from_user's library into to_user's: collections, items (deleted ones
    left out), stored files and trash records. copied counts papers (items
    with no parent); a key to_user's library already holds is skipped."""
    report = PartReport()
    if not has_library(tx, from_user.id):
        return report
    source_prefix = library_id(from_user.id) + "/"
    writer = _Writer(tx, to_user.id)
    collections = tx.all_prefixed(BUCKET_LIBRARY_COLLECTIONS, source_prefix)
    items = tx.all_prefixed(BUCKET_LIBRARY_ITEMS, source_prefix)
    file_rows = {str(key)[len(source_prefix):]: row for key, row in tx.all_prefixed(BUCKET_LIBRARY_FILES, source_prefix)}
    trash = {str(key)[len(source_prefix):]: row for key, row in tx.all_prefixed(BUCKET_PAPER_TRASH, source_prefix)}
    source_dir, target_dir = files_dir(tx, from_user.id), files_dir(tx, to_user.id)

    for stored_key, record in collections:
        key = str(stored_key)[len(source_prefix):]
        data = record.get("data") or {}
        if data.get("deleted") or writer.has(BUCKET_LIBRARY_COLLECTIONS, key):
            continue
        writer.put(BUCKET_LIBRARY_COLLECTIONS, key, copy_module.deepcopy(data))
        ids.set(PART_LIBRARY, COLLECTION + key, COLLECTION + key)

    for stored_key, record in items:
        key = str(stored_key)[len(source_prefix):]
        data = record.get("data") or {}
        if data.get("deleted"):
            continue
        paper = not data.get("parentItem")
        if writer.has(BUCKET_LIBRARY_ITEMS, key):
            if paper:
                report.clash(str(data.get("title") or key))
                report.skipped += 1
            continue
        writer.put(BUCKET_LIBRARY_ITEMS, key, copy_module.deepcopy(data))
        ids.set(PART_LIBRARY, ITEM + key, ITEM + key)
        row = file_rows.get(key)
        if row is not None and row.get("ok"):
            source = _stored_file(source_dir, key, row)
            if options.dry_run:
                present = source.is_file()
            else:
                present = _place_file(source, _stored_file(target_dir, key, row), options.undo)
            if present:
                writer.put_file(key, {k: v for k, v in row.items() if k != "fetch"})
        held = trash_key(key, data)
        if held and held in trash and not trash[held].get("emptied"):
            writer.put_trash(held, copy_module.deepcopy(trash[held]))
        if paper:
            report.copied += 1
    if report.copied:
        _mark_native(tx, from_user, to_user)
    return report


# ---------------------------------------------------------------------------
# mirror
# ---------------------------------------------------------------------------


class LibraryMirror:
    """Keeps two people's libraries in step, a collection or an item at a
    time. An item's record carries its stored file's row and its trash
    record, so a new file or a paper put in the trash follows too. An item
    Zotero marks deleted (the trash emptied) is a change like any other; one
    the source never had is not copied deleted."""

    def fields(self) -> MirrorFields:
        return MirrorFields(user_field="user_id", name_field="-")

    def list(self, tx: Transaction, user: User) -> dict[str, Record]:
        if not has_library(tx, user.id):
            return {}
        prefix = library_id(user.id) + "/"
        files = {str(key)[len(prefix):]: row for key, row in tx.all_prefixed(BUCKET_LIBRARY_FILES, prefix)}
        trash = {str(key)[len(prefix):]: row for key, row in tx.all_prefixed(BUCKET_PAPER_TRASH, prefix)}
        out: dict[str, Record] = {}
        for stored_key, record in tx.all_prefixed(BUCKET_LIBRARY_COLLECTIONS, prefix):
            key = str(stored_key)[len(prefix):]
            out[COLLECTION + key] = self._record(COLLECTION + key, user, record.get("data") or {}, None, None)
        for stored_key, record in tx.all_prefixed(BUCKET_LIBRARY_ITEMS, prefix):
            key = str(stored_key)[len(prefix):]
            row = files.get(key)
            kept = {k: v for k, v in row.items() if k not in ("fetch", "updated")} if row is not None and row.get("ok") else None
            data = record.get("data") or {}
            held = trash.get(trash_key(key, data)) if trash_key(key, data) else None
            in_trash = {k: v for k, v in held.items() if k not in ("key", "library")} if held is not None else None
            out[ITEM + key] = self._record(ITEM + key, user, data, kept, in_trash)
        return out

    @staticmethod
    def _record(record_id: str, user: User, data: dict[str, Any], file_row: Record | None, trash: Record | None) -> Record:
        record: Record = {"id": record_id, "user_id": user.id, "data": data}
        if record_id.startswith(ITEM):
            record["file"] = file_row
            record["trash"] = trash
        if data.get("deleted"):
            record["deleted_at"] = "deleted"
        return record

    def write(self, tx: Transaction, user: User, record_id: str, record: Record, sync: MirrorSync) -> tuple[str, Record]:
        """Keys are kept, so a copy's id is its original's. A new copy whose
        key this library already holds as its own is skipped."""
        new = not record_id
        record_id = record_id or str(record["id"])
        kind, key = record_id[:2], record_id[2:]
        bucket = BUCKET_LIBRARY_COLLECTIONS if kind == COLLECTION else BUCKET_LIBRARY_ITEMS
        writer = _Writer(tx, user.id)
        current = tx.get(bucket, writer.prefix + key)
        if new and current is not None:
            raise MirrorSkip()
        data = copy_module.deepcopy(record.get("data") or {})
        if current is None or (current.get("data") or {}) != data:
            writer.put(bucket, key, data)
        file_row, trash = None, None
        if kind == ITEM:
            file_row = self._write_file(tx, user, key, record.get("file"), writer, sync)
            trash = copy_module.deepcopy(record.get("trash"))
            paper = trash_key(key, data)
            if paper:
                held = tx.get(BUCKET_PAPER_TRASH, writer.prefix + paper)
                held_view = {k: v for k, v in held.items() if k not in ("key", "library")} if held is not None else None
                if held_view != trash:
                    writer.put_trash(paper, trash)
        _mark_native_for_mirror(tx, sync, user)
        return record_id, self._record(record_id, user, data, file_row, trash)

    @staticmethod
    def _write_file(tx: Transaction, user: User, key: str, row: Record | None, writer: _Writer, sync: MirrorSync) -> Record | None:
        """The item's stored file on the written side, made like the other
        side's; answers the row as list() shows it."""
        mirror = sync.mirror
        other = mirror.from_user_id if user.id == mirror.to_user_id else mirror.to_user_id
        held = tx.get(BUCKET_LIBRARY_FILES, writer.prefix + key)
        held_view = {k: v for k, v in held.items() if k not in ("fetch", "updated")} if held is not None and held.get("ok") else None
        if row is None:
            # The other side has no stored file for it: leave this side's be.
            return held_view
        if held_view == row:
            return held_view
        target_dir = files_dir(tx, user.id)
        dest = _stored_file(target_dir, key, row)
        if not _place_file(_stored_file(files_dir(tx, other), key, row), dest, sync.undo):
            return held_view
        writer.put_file(key, {**row, "updated": _now()})
        keep = dest.parent.name

        def drop_older() -> None:
            folder = target_dir / key
            if not folder.is_dir():
                return
            for older in folder.iterdir():
                if older.is_dir() and older.name != keep:
                    shutil.rmtree(older, ignore_errors=True)

        sync.after(drop_older)
        return dict(row)

    def delete(self, tx: Transaction, user: User, record: Record, sync: MirrorSync) -> None:
        """Gone on the other side: deleted here the way this library deletes,
        with Zotero's deleted flag, so every read skips it."""
        record_id = str(record["id"])
        kind, key = record_id[:2], record_id[2:]
        bucket = BUCKET_LIBRARY_COLLECTIONS if kind == COLLECTION else BUCKET_LIBRARY_ITEMS
        writer = _Writer(tx, user.id)
        current = tx.get(bucket, writer.prefix + key)
        if current is None or (current.get("data") or {}).get("deleted"):
            return
        data = dict(current.get("data") or {})
        data["deleted"] = 1
        writer.put(bucket, key, data)


DEFAULT_TAG_COLORS = "wsu"


def copy_tag_colors(tx: Transaction, from_user: User, to_user: User, ids: IDMap, options: CopyOptions) -> PartReport:
    """Where tag colours come from (a setting, like themes): given to to_user
    only while to_user keeps the default."""
    report = PartReport()
    if from_user.tag_colors == DEFAULT_TAG_COLORS:
        return report
    if to_user.tag_colors != DEFAULT_TAG_COLORS:
        report.skipped = 1
        return report
    record = tx.get(BUCKET_USERS, to_user.id)
    record["tag_colors"] = from_user.tag_colors
    tx.put(BUCKET_USERS, to_user.id, record)
    report.copied = 1
    return report


def copy_sidebar_folds(tx: Transaction, from_user: User, to_user: User, ids: IDMap, options: CopyOptions) -> PartReport:
    """The screens that fold the sidebar away: given to to_user only while
    they have picked none. Counted by screen."""
    report = PartReport()
    if not from_user.sidebar_folds:
        return report
    if to_user.sidebar_folds:
        report.skipped = len(from_user.sidebar_folds)
        return report
    record = tx.get(BUCKET_USERS, to_user.id)
    record["sidebar_folds"] = list(from_user.sidebar_folds)
    tx.put(BUCKET_USERS, to_user.id, record)
    report.copied = len(from_user.sidebar_folds)
    return report


# ---------------------------------------------------------------------------
# moving an account to another instance (app/models/transfer.py)
# ---------------------------------------------------------------------------
#
# The tag colour setting moves like the template's themes. A person's library
# is theirs alone (one per account, "u<user id>"), so all of it moves with
# them: collections, papers with their notes and attachments, the stored
# files and the trash records. The source's copy goes in left_library, once
# the move has committed. Nothing is shared with other people, so there is
# nothing to copy instead; the instance's lists, review setups, figure picks,
# saved searches and summaries stay behind (registered as not copied).
#
# The library part's lines, in order: one {"kind": "library"} header, every
# collection ({"kind": "collection", key, data}), then each item ({"kind":
# "item", key, data, file?, trash?}). An item whose file is stored here is
# followed by that file's bytes, as {"kind": "chunk", key, seq, data} lines of
# TRANSFER_CHUNK bytes each, base64 (this app has no files/<id> entries: it
# keeps no files part). A file only known, not stored (a Mendeley file not
# downloaded yet), is left out with its row, as a copy leaves it.

TRANSFER_CHUNK = 3 * 1024 * 1024
KEY_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
FOLDER_RE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,63}")
NAME_MAX = 1024


def _pieces(size: int) -> int:
    return -(-size // TRANSFER_CHUNK)


def _encoded_length(size: int) -> int:
    return 4 * (-(-size // 3))


def export_tag_colors(tx: Transaction, user: User, out: Any) -> None:
    """One line, {tag_colors}, when the person picked something other than
    the default."""
    if user.tag_colors != DEFAULT_TAG_COLORS:
        out.write({"tag_colors": user.tag_colors})


def import_tag_colors(tx: Transaction, user: User, reader: Any, ids: IDMap, options: CopyOptions) -> PartReport:
    """The line given to user only while they keep the default, as
    copy_tag_colors does."""
    from app.models import themes

    report = PartReport()
    for line in reader:
        mode = line.get("tag_colors")
        if not isinstance(mode, str) or mode not in themes.TAG_COLOR_MODES:
            raise BadBundleError("tag_colors: the line needs tag_colors to be one of: " + ", ".join(themes.TAG_COLOR_MODES))
        if report.copied or report.skipped:
            raise BadBundleError("tag_colors: more than one line")
        if user.tag_colors != DEFAULT_TAG_COLORS:
            report.skipped = 1
            continue
        record = tx.get(BUCKET_USERS, user.id)
        if mode != DEFAULT_TAG_COLORS:
            record["tag_colors"] = mode
            tx.put(BUCKET_USERS, user.id, record)
        report.copied = 1
    return report


def export_sidebar_folds(tx: Transaction, user: User, out: Any) -> None:
    """One line, {sidebar_folds}, when the person picked any screens."""
    if user.sidebar_folds:
        out.write({"sidebar_folds": list(user.sidebar_folds)})


def import_sidebar_folds(tx: Transaction, user: User, reader: Any, ids: IDMap, options: CopyOptions) -> PartReport:
    """The line given to user only while they have picked none, as
    copy_sidebar_folds does."""
    from app.models import sidebar

    report = PartReport()
    for line in reader:
        try:
            screens = sidebar.check(line.get("sidebar_folds"))
        except sidebar.SidebarError as fault:
            raise BadBundleError(f"sidebar_folds: {fault}") from None
        if report.copied or report.skipped:
            raise BadBundleError("sidebar_folds: more than one line")
        if not screens:
            continue
        if user.sidebar_folds:
            report.skipped = len(screens)
            continue
        record = tx.get(BUCKET_USERS, user.id)
        record["sidebar_folds"] = screens
        tx.put(BUCKET_USERS, user.id, record)
        report.copied = len(screens)
    return report


def _clean_dict(value: Any, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise BadBundleError(f"library: {what} must be an object")
    return value


def _clean_key(value: Any, what: str) -> str:
    if not isinstance(value, str) or KEY_RE.fullmatch(value) is None:
        raise BadBundleError(f"library: {what} needs a key of letters, digits, dash and underscore")
    return value


def _clean_file_row(value: Any, key: str) -> Record:
    """The file row a bundle gives, cut to the fields the library keeps and
    held to what makes a path of it (_stored_file)."""
    row = _clean_dict(value, f"the file of {key}")
    size, name, md5, folder, mtime = row.get("size"), row.get("name"), row.get("md5", ""), row.get("dir"), row.get("mtime", 0)
    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        raise BadBundleError(f"library: the file of {key} needs a size")
    if not isinstance(name, str) or not name or len(name) > NAME_MAX:
        raise BadBundleError(f"library: the file of {key} needs a name")
    if not isinstance(md5, str) or (md5 and FOLDER_RE.fullmatch(md5) is None):
        raise BadBundleError(f"library: the file of {key} has a bad md5")
    if folder is not None and (not isinstance(folder, str) or FOLDER_RE.fullmatch(folder) is None):
        raise BadBundleError(f"library: the file of {key} has a bad dir")
    if isinstance(mtime, bool) or not isinstance(mtime, int) or mtime < 0:
        raise BadBundleError(f"library: the file of {key} has a bad mtime")
    clean: Record = {"md5": md5, "size": size, "mtime": mtime, "name": name, "ok": True}
    if folder:
        clean["dir"] = folder
    return clean


def _write_pieces(out: Any, key: str, path: Path, size: int) -> None:
    """The file's bytes as chunk lines. The counting pass gives lines of the
    right length without reading the file."""
    if getattr(out, "counting", False):
        for seq in range(_pieces(size)):
            length = min(TRANSFER_CHUNK, size - seq * TRANSFER_CHUNK)
            out.write({"kind": "chunk", "key": key, "seq": seq, "data": "A" * _encoded_length(length)})
        return
    sent = 0
    with path.open("rb") as handle:
        for seq in range(_pieces(size)):
            length = min(TRANSFER_CHUNK, size - sent)
            piece = handle.read(length)
            if len(piece) != length:
                raise RuntimeError(f"the file of {key} changed while it was exported")
            sent += length
            out.write({"kind": "chunk", "key": key, "seq": seq, "data": base64.b64encode(piece).decode("ascii")})
        if handle.read(1):
            raise RuntimeError(f"the file of {key} changed while it was exported")


def export_library(tx: Transaction, user: User, out: Any) -> None:
    """The person's library: collections, items (deleted ones left out), each
    stored file's bytes and each paper's trash record. Nothing when they keep
    no library here."""
    from app.models import user_library

    if not has_library(tx, user.id):
        return
    prefix = library_id(user.id) + "/"
    out.write({"kind": "library", "native": user_library.reads_native(user)})
    for stored_key, record in tx.all_prefixed(BUCKET_LIBRARY_COLLECTIONS, prefix):
        data = record.get("data") or {}
        if not data.get("deleted"):
            out.write({"kind": "collection", "key": str(stored_key)[len(prefix):], "data": data})
    file_rows = {str(key)[len(prefix):]: row for key, row in tx.all_prefixed(BUCKET_LIBRARY_FILES, prefix)}
    trash = {str(key)[len(prefix):]: row for key, row in tx.all_prefixed(BUCKET_PAPER_TRASH, prefix)}
    folder = files_dir(tx, user.id)
    for stored_key, record in tx.all_prefixed(BUCKET_LIBRARY_ITEMS, prefix):
        key = str(stored_key)[len(prefix):]
        data = record.get("data") or {}
        if data.get("deleted"):
            continue
        line: dict[str, Any] = {"kind": "item", "key": key, "data": data}
        held = trash_key(key, data)
        if held and held in trash and not trash[held].get("emptied"):
            line["trash"] = {k: v for k, v in trash[held].items() if k not in ("key", "library")}
        path: Path | None = None
        row = file_rows.get(key)
        if row is not None and row.get("ok"):
            found = _stored_file(folder, key, row)
            if found.is_file():
                path = found
                line["file"] = {**{k: v for k, v in row.items() if k not in ("fetch", "updated")}, "size": found.stat().st_size}
        out.write(line)
        if path is not None:
            _write_pieces(out, key, path, line["file"]["size"])


class _Incoming:
    """One item's file arriving as chunk lines. With a dest it is written
    beside it and moved into place when whole; without (a dry run, or an item
    the library already holds) the pieces are only checked."""

    def __init__(self, key: str, size: int, dest: Path | None, undo: Callable[[Callable[[], None]], None], mtime: int = 0) -> None:
        self.key, self.size, self.dest, self.got, self.seq, self.mtime = key, size, dest, 0, 0, mtime
        self.part: Path | None = None
        self._handle: Any = None
        if dest is not None:
            made = [parent for parent in reversed(dest.parents) if not parent.exists()]
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.part = dest.with_name(f".{secrets.token_hex(6)}.part")

            def take_back() -> None:
                if self._handle is not None:
                    self._handle.close()
                    self._handle = None
                self.part.unlink(missing_ok=True)  # type: ignore[union-attr]
                dest.unlink(missing_ok=True)
                for each in reversed(made):
                    try:
                        each.rmdir()
                    except OSError:
                        pass

            undo(take_back)
            self._handle = open(self.part, "wb")
        if size == 0:
            self._finish()

    @property
    def done(self) -> bool:
        return self.got == self.size

    def add(self, line: dict[str, Any]) -> None:
        length = min(TRANSFER_CHUNK, self.size - self.got)
        encoded = line.get("data")
        if line.get("seq") != self.seq or isinstance(line.get("seq"), bool):
            raise BadBundleError(f"library: the file of {self.key} has its pieces out of order")
        if not isinstance(encoded, str) or len(encoded) != _encoded_length(length):
            raise BadBundleError(f"library: a piece of the file of {self.key} is not {length} bytes")
        try:
            piece = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise BadBundleError(f"library: a piece of the file of {self.key} is not base64") from None
        if len(piece) != length:
            raise BadBundleError(f"library: a piece of the file of {self.key} is not {length} bytes")
        if self._handle is not None:
            self._handle.write(piece)
        self.got += length
        self.seq += 1
        if self.done:
            self._finish()

    def _finish(self) -> None:
        if self._handle is not None:
            self._handle.flush()
            os.fsync(self._handle.fileno())
            self._handle.close()
            self._handle = None
            os.replace(self.part, self.dest)  # type: ignore[arg-type]
            if self.mtime:
                os.utime(self.dest, (self.mtime / 1000, self.mtime / 1000))  # type: ignore[arg-type]


def import_library(tx: Transaction, user: User, reader: Any, ids: IDMap, options: CopyOptions) -> PartReport:
    """The lines export_library wrote, made the person's library as copy_library
    makes it: every key kept, a key the library already holds left as it is
    (counted as skipped), stored files written under the library's folder at
    the path a stored file has there, trash records kept under the paper's key.
    copied counts papers. Files written are taken back by options.undo when
    the import is not kept."""
    report = PartReport()
    writer = _Writer(tx, user.id)
    folder = files_dir(tx, user.id)
    source_native, header = False, False
    incoming: _Incoming | None = None
    for line in reader:
        kind = line.get("kind")
        if incoming is not None:
            if kind != "chunk" or line.get("key") != incoming.key:
                raise BadBundleError(f"library: the file of {incoming.key} ends early")
            incoming.add(line)
            if incoming.done:
                incoming = None
            continue
        if kind == "library":
            if header:
                raise BadBundleError("library: a second header")
            header = True
            if not isinstance(line.get("native"), bool):
                raise BadBundleError("library: the header needs native true or false")
            source_native = line["native"]
        elif kind == "collection":
            key = _clean_key(line.get("key"), "a collection")
            data = _clean_dict(line.get("data"), f"collection {key}")
            if not writer.has(BUCKET_LIBRARY_COLLECTIONS, key):
                writer.put(BUCKET_LIBRARY_COLLECTIONS, key, copy_module.deepcopy(data))
                ids.set(PART_LIBRARY, COLLECTION + key, COLLECTION + key)
        elif kind == "item":
            key = _clean_key(line.get("key"), "an item")
            data = _clean_dict(line.get("data"), f"item {key}")
            row = _clean_file_row(line["file"], key) if line.get("file") is not None else None
            trash = _clean_dict(line["trash"], f"the trash record of {key}") if line.get("trash") is not None else None
            paper = not data.get("parentItem")
            fresh = not writer.has(BUCKET_LIBRARY_ITEMS, key)
            if fresh:
                writer.put(BUCKET_LIBRARY_ITEMS, key, copy_module.deepcopy(data))
                ids.set(PART_LIBRARY, ITEM + key, ITEM + key)
                held = trash_key(key, data)
                if held and trash is not None:
                    writer.put_trash(held, copy_module.deepcopy(trash))
                if paper:
                    report.copied += 1
            elif paper:
                report.clash(str(data.get("title") or key))
                report.skipped += 1
            if row is not None:
                dest = _stored_file(folder, key, row) if fresh and not options.dry_run else None
                incoming = _Incoming(key, row["size"], dest, options.undo, row["mtime"])
                if fresh:
                    row["updated"] = _now()
                    writer.put_file(key, row)
                if incoming.done:
                    incoming = None
        else:
            raise BadBundleError(f"library: a line of kind {kind!r}, not library, collection, item or chunk")
    if incoming is not None:
        raise BadBundleError(f"library: the file of {incoming.key} ends early")
    if report.copied and source_native:
        _mark_native_user(tx, user)
    return report


def left_library(tx: Transaction, user: User) -> None:
    """The person's library goes with them once they have moved away (AUTH-89):
    every record of it, the deleted ones too, and its folder (stored files,
    index) once the delete has committed. Without this a native library
    outlives its account (registry.py keeps it on purpose when only a person
    leaves a library)."""
    prefix = library_id(user.id) + "/"
    for bucket in (BUCKET_LIBRARY_ITEMS, BUCKET_LIBRARY_COLLECTIONS, BUCKET_LIBRARY_FILES, BUCKET_PAPER_TRASH):
        for stored_key, _ in tx.all_prefixed(bucket, prefix):
            tx.delete(bucket, stored_key)
    tx.delete(BUCKET_LIBRARIES, library_id(user.id))
    folder = files_dir(tx, user.id).parent
    tx.after_commit(lambda: shutil.rmtree(folder, ignore_errors=True))


register_user_data(
    "tag_colors", copy_tag_colors, not_mirrored=SETTINGS_NOT_MIRRORED, export=export_tag_colors, import_=import_tag_colors,
)
register_user_data(
    "sidebar_folds", copy_sidebar_folds, not_mirrored=SETTINGS_NOT_MIRRORED, export=export_sidebar_folds, import_=import_sidebar_folds,
)
register_user_data(
    PART_LIBRARY, copy_library, mirror=LibraryMirror(), export=export_library, import_=import_library, left=left_library,
)
register_user_data_not_copied(
    "lists", SHARED_REASON.format(what="lists, their versions and their Google Sheets links belong to the instance")
)
register_user_data_not_copied(
    "review", SHARED_REASON.format(what="review rule setups and hand-checked values apply to every paper for everyone")
)
register_user_data_not_copied(
    "figures_and_missing", SHARED_REASON.format(what="figure picks and the works hidden from Missing are kept once for the instance")
)
register_user_data_not_copied(
    "saved_searches", SHARED_REASON.format(what="saved searches are listed for everyone")
)
register_user_data_not_copied(
    "summaries", SHARED_REASON.format(what="a paper's summaries are kept once per paper for everyone")
)
