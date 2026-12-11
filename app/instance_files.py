"""Where each instance's own derived files are, and the one-time move of the
ones from before instances. See app/worlds.py for the services that use them.

    <app dir>/instances/<iid>/papers   the content queue (content.db, which the
                                       figures / OCR worker shares), each
                                       paper's results, crawl, enrich, imports
    <app dir>/instances/<iid>/cache    the search indexes, users' libraries,
                                       the PDFs fetched from a remote library

Light on imports on purpose: the worker (app/worker/run.py), whose venv has
none of the web stack, reads content_dirs from here.
"""
from __future__ import annotations

import os
import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Any

# app/core/instances.py DIR_NAME, not imported: see above.
INSTANCES_DIR = "instances"

PAPERS_DIR = "papers"
CACHE_DIR = "cache"
INDEX_FILE = "search.db"
# Written into the instance's directory once the old <app dir>/papers and
# <app dir>/cache are moved in and their stored paths rewritten.
MOVED_MARKER = ".app-files-moved"


def papers_dir(instance_dir: Path) -> Path:
    return instance_dir / PAPERS_DIR


def cache_dir(instance_dir: Path) -> Path:
    return instance_dir / CACHE_DIR


def instance_config(cfg: Any, instance_dir: Path) -> Any:
    """cfg with the library's derived files under one instance's directory.
    Everything that reads cfg.library.content_dir or cfg.library.index_path
    (the services here, manage's library commands) then works in it."""
    return replace(cfg, library=replace(
        cfg.library,
        content_dir=papers_dir(instance_dir),
        index_path=cache_dir(instance_dir) / INDEX_FILE,
    ))


def content_dirs(app_dir: Path) -> list[Path]:
    """Every instance's papers/ that holds a content queue, for the worker.
    An instance with no queue yet (its server has not opened it) is left out,
    so the worker never makes one."""
    root = Path(app_dir) / INSTANCES_DIR
    try:
        candidates = sorted(root.iterdir())
    except OSError:
        return []
    return [papers_dir(path) for path in candidates if (papers_dir(path) / "content.db").is_file()]


def _rewrite_paths(database: Path, old: str, new: str) -> int:
    """Replace the path prefix old with new in every text column of every
    ordinary table of one SQLite file: the content queue's task inputs and
    signatures, and the indexes' records, hold the PDFs' absolute paths. The
    signatures then still match, so no figure or OCR result is made again.
    -> rows changed."""
    changed = 0
    connection = sqlite3.connect(database, timeout=30, isolation_level=None)
    try:
        rows = connection.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall()
        virtual = [name for name, sql in rows if str(sql or "").upper().startswith("CREATE VIRTUAL")]
        # A virtual table (the full-text index) and its shadow tables hold
        # the papers' text, never a path, and must only change through it.
        tables = [name for name, _sql in rows if name not in virtual and not any(name.startswith(v + "_") for v in virtual)]
        connection.execute("BEGIN IMMEDIATE")
        try:
            for table in tables:
                quoted = table.replace('"', '""')
                for column in connection.execute(f'PRAGMA table_info("{quoted}")').fetchall():
                    name, kind = str(column[1]), str(column[2]).upper()
                    if kind not in ("", "TEXT") and "CHAR" not in kind and "CLOB" not in kind:
                        continue
                    col = name.replace('"', '""')
                    try:
                        cursor = connection.execute(
                            f'UPDATE "{quoted}" SET "{col}" = replace("{col}", ?, ?) WHERE instr("{col}", ?) > 0',
                            (old, new, old))
                    except sqlite3.DatabaseError:
                        # A shadow table of a virtual one, or a column that is
                        # not text after all: it holds no paths.
                        continue
                    changed += max(cursor.rowcount, 0)
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        connection.execute("COMMIT")
    finally:
        connection.close()
    return changed


def move_legacy_files(cfg: Any, manager: Any) -> list[str]:
    """Move <app dir>/papers and <app dir>/cache, from before instances, into
    the instance the old database became (spec INST-40), and rewrite the PDF
    paths stored in them. Runs before serving; a move cut short resumes at
    the next start. -> what it did, one line each."""
    from app.core import instances

    iid, _on = manager.legacy()
    if not iid:
        return []
    target = instances.instance_dir(cfg.app_dir, iid)
    marker = target / MOVED_MARKER
    if marker.exists() or not target.is_dir():
        return []
    done: list[str] = []
    for name in (PAPERS_DIR, CACHE_DIR):
        source, dest = cfg.app_dir / name, target / name
        if source.exists() and not dest.exists():
            os.rename(source, dest)
            done.append(f"moved {source} to {dest}")
        elif source.exists():
            raise RuntimeError(f"both {source} and {dest} exist: move what {source} holds by hand, or delete it, then start again")
    # The queue in papers/ holds paths into cache/ (a remote library's PDFs),
    # so every file is rewritten for both.
    prefixes = [(str(cfg.app_dir / name) + os.sep, str(target / name) + os.sep) for name in (PAPERS_DIR, CACHE_DIR)]
    for name in (PAPERS_DIR, CACHE_DIR):
        root = target / name
        if not root.is_dir():
            continue
        for database in sorted(root.rglob("*.db")):
            if not database.is_file():
                continue
            rows = sum(_rewrite_paths(database, old, new) for old, new in prefixes)
            if rows:
                done.append(f"rewrote {rows} stored path(s) in {database}")
    marker.write_text("papers/ and cache/ moved in from the app directory\n", encoding="utf-8")
    return done
