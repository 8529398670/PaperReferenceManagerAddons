"""Each person's import, run in the background: the Import screen sends URLs
or PDFs and polls for how each is getting on, like the crawl
(app/extras/crawl.py).

One job a person. What they send while it runs joins its queue, so pasting a
second list does not start a second set of fetches against the same sites.
Rows are kept in memory only: a finished job is forgotten after a day, or
when the server restarts, and the papers it added are in the library anyway.

PDFs arrive in pieces (routes/imports.py) into the person's own staging
folder, and each is removed once it has been stored or refused.
"""
from __future__ import annotations

import re
import secrets
import shutil
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from app.imports import resolve

KEEP_SECONDS = 24 * 3600
MAX_ROWS = 2000
MAX_QUEUE = 500
UPLOAD_ID_RE = re.compile(r"^[a-f0-9]{16,32}$")
MAX_PDF_UPLOAD = 200 * 1024 * 1024


class ImportRefused(Exception):
    """A refusal the route answers with status."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class Job:
    id: str
    user_id: Any  # the person's id; a scratch list's job is keyed (id, slug)
    importer: resolve.Importer
    rows: list[dict[str, Any]] = field(default_factory=list)
    queue: deque = field(default_factory=deque)
    started_at: float = field(default_factory=time.time)
    finished_at: float = 0.0
    stop: bool = False
    thread: threading.Thread | None = None
    # Told each row once it is done, from the job's thread (a scratch list
    # puts the paper on the list).
    on_row: Callable[[dict[str, Any]], None] | None = None

    @property
    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def status(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for row in self.rows:
            counts[row["state"]] = counts.get(row["state"], 0) + 1
        return {"id": self.id, "running": self.running, "started_at": self.started_at, "finished_at": self.finished_at,
                "counts": counts, "rows": [dict(r) for r in self.rows]}


class Imports:
    """Every person's import. staging is where PDFs are put together."""

    def __init__(self, staging: Path) -> None:
        self.staging = staging
        self._lock = threading.Lock()
        self._jobs: dict[Any, Job] = {}

    # -- jobs --

    def running(self) -> bool:
        """Whether any job is running."""
        with self._lock:
            return any(job.running for job in self._jobs.values())

    def job(self, user_id: Any) -> Job | None:
        with self._lock:
            self._forget_old()
            return self._jobs.get(user_id)

    def _forget_old(self) -> None:
        now = time.time()
        for user_id, job in list(self._jobs.items()):
            if not job.running and job.finished_at and now - job.finished_at > KEEP_SECONDS:
                del self._jobs[user_id]

    def add(self, user_id: Any, make_importer: Callable[[], resolve.Importer], entries: list[tuple[str, Any]],
            on_row: Callable[[dict[str, Any]], None] | None = None) -> Job:
        """Queues ("url", text) and ("pdf", (path, filename)) entries on the
        person's job, starting one when none is running. An entry may carry a
        third item: the slugs of the lists its paper joins (row["lists"])."""
        with self._lock:
            self._forget_old()
            job = self._jobs.get(user_id)
            if job is not None and job.running:
                if len(job.queue) + len(entries) > MAX_QUEUE:
                    raise ImportRefused(429, f"at most {MAX_QUEUE} waiting at once: let these finish first")
            else:
                kept = job.rows[-MAX_ROWS // 2:] if job is not None else []
                job = Job(secrets.token_hex(8), user_id, make_importer(), rows=kept)
                self._jobs[user_id] = job
            if on_row is not None:
                job.on_row = on_row
            for entry in entries:
                kind, value = entry[0], entry[1]
                row = {"id": secrets.token_hex(6), "kind": kind, "input": value if kind == "url" else value[1],
                       "title": "", "doi": "", "key": "", "via": "", "state": "queued", "message": "",
                       "lists": list(entry[2]) if len(entry) > 2 else []}
                job.rows.append(row)
                job.queue.append((row, kind, value))
            del job.rows[:-MAX_ROWS]
            job.stop = False
            job.finished_at = 0.0
            if not job.running:
                job.thread = threading.Thread(target=self._run, args=(job,), name=f"import-{user_id}", daemon=True)
                job.thread.start()
            return job

    def retry(self, user_id: Any, make_importer: Callable[[], resolve.Importer], states: tuple[str, ...],
              on_row: Callable[[dict[str, Any]], None] | None = None) -> Job | None:
        """Sends the URLs that ended in one of states again, with a fresh
        importer (a new proxy cookie, say)."""
        with self._lock:
            job = self._jobs.get(user_id)
            if job is None:
                return None
            again = [r for r in job.rows if r["kind"] == "url" and r["state"] in states]
            job.rows = [r for r in job.rows if r not in again]
        return self.add(user_id, make_importer, [("url", r["input"], r.get("lists") or []) for r in again], on_row) if again else job

    def resume(self, user_id: Any, make_importer: Callable[[], resolve.Importer], entries: list[tuple[str, Any, list[str]]],
               on_row: Callable[[dict[str, Any]], None] | None = None) -> int:
        """Sends papers that waited for a proxy sign-in again, in place of
        their old rows. A job still running goes on with the new session.
        -> how many were queued."""
        with self._lock:
            job = self._jobs.get(user_id)
            busy: set[str] = set()
            if job is not None:
                busy = {r["input"] for r in job.rows if r["state"] in ("queued", "working")}
                wanted = {value for _, value, _ in entries}
                job.rows = [r for r in job.rows if r["state"] != resolve.LOGIN or r["input"] not in wanted]
                if job.running:
                    job.importer.fetcher = make_importer().fetcher
        entries = [e for e in entries if e[1] not in busy]
        if entries:
            self.add(user_id, make_importer, entries, on_row)
        return len(entries)

    def cancel(self, user_id: Any) -> Job | None:
        with self._lock:
            job = self._jobs.get(user_id)
            if job is None:
                return None
            job.stop = True
            while job.queue:
                row, kind, value = job.queue.popleft()
                row.update(state="cancelled", message="")
                if kind == "pdf":
                    Path(value[0]).unlink(missing_ok=True)
            return job

    def clear(self, user_id: Any) -> None:
        """Forgets a finished job's rows."""
        with self._lock:
            job = self._jobs.get(user_id)
            if job is not None and not job.running:
                del self._jobs[user_id]

    def _run(self, job: Job) -> None:
        try:
            self._rows(job)
        finally:
            # Releases the browser a PDF fetch may have opened (resolve.Importer.close).
            try:
                job.importer.close()
            except Exception:  # noqa: BLE001 - shutting down is best effort
                pass

    def _rows(self, job: Job) -> None:
        while True:
            with self._lock:
                if job.stop or not job.queue:
                    job.finished_at = time.time()
                    return
                row, kind, value = job.queue.popleft()
                row["state"] = "working"
            try:
                if kind == "url":
                    result = job.importer.url(value)
                else:
                    path, filename = value
                    try:
                        result = job.importer.pdf(Path(path), filename)
                    finally:
                        Path(path).unlink(missing_ok=True)
            except Exception as error:  # noqa: BLE001 - one bad row must not end the rest
                result = {"state": resolve.FAILED, "message": f"could not import it: {type(error).__name__}"}
            with self._lock:
                result.pop("input", None)
                row.update(result)
            if job.on_row is not None:
                try:
                    job.on_row(row)
                except Exception as error:  # noqa: BLE001 - the paper is stored; the rest go on
                    with self._lock:
                        row["message"] = (row.get("message") or "") + f" (not put on the list: {error})"
            job.importer.pause()

    # -- PDFs arriving in pieces --

    def _upload_dir(self, user_id: int) -> Path:
        path = self.staging / f"u{int(user_id)}"
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        return path

    def piece(self, user_id: int, upload: str, size: int, offset: int, data: bytes, piece_bytes: int) -> tuple[int, Path | None]:
        """One piece of a dropped PDF. -> (received, the whole file once the
        last piece is in)."""
        if not UPLOAD_ID_RE.match(upload or ""):
            raise ImportRefused(400, "upload must be 16 to 32 hex digits")
        if size < 1 or size > MAX_PDF_UPLOAD:
            raise ImportRefused(413, f"a PDF may be at most {MAX_PDF_UPLOAD // (1024 * 1024)} MB")
        if offset < 0 or offset % piece_bytes or offset >= size:
            raise ImportRefused(400, f"offset must be a multiple of {piece_bytes} below size")
        if len(data) != min(piece_bytes, size - offset):
            raise ImportRefused(400, f"this piece must be {min(piece_bytes, size - offset)} bytes, not {len(data)}")
        if offset == 0 and not data.lstrip()[:5] == b"%PDF-":
            raise ImportRefused(400, "that file is not a PDF")
        part = self._upload_dir(user_id) / f"{upload}.part"
        if offset:
            have = part.stat().st_size if part.exists() else -1
            if have != offset:
                raise ImportRefused(409, "this piece does not follow the last one: send the file again from offset 0")
        with open(part, "ab" if offset else "wb") as handle:
            handle.write(data)
        received = offset + len(data)
        if received < size:
            return received, None
        whole = part.with_suffix(".pdf")
        part.replace(whole)
        return received, whole

    def sweep(self, older_than: float = 6 * 3600) -> None:
        """Removes staged pieces nobody finished."""
        if not self.staging.exists():
            return
        cutoff = time.time() - older_than
        for path in self.staging.glob("u*/*"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)
            except OSError:
                pass

    def close(self) -> None:
        for job in list(self._jobs.values()):
            job.stop = True
        shutil.rmtree(self.staging, ignore_errors=True)
