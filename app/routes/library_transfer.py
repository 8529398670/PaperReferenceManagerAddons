"""Moving your library to and from Zotero, on the Library screen
(app/library/transfer.py has the .zip; app/library/zotero_rdf.py the RDF).

Export streams a .zip of Zotero RDF and the files of the library you read;
Zotero's File -> Import reads it once unzipped. Import takes the same kind of
.zip in pieces into the library you write to (your own kept here, else the
server's for admins: the rule papers you send follow), then checks it (a dry
run), then applies it, both in the background: a whole library's files take
minutes. Only libraries kept on this server (library.source native, or
"Kept on this server" on the Account screen) can be exported or filled.
"""
from __future__ import annotations

import json
import threading
import time
from urllib.parse import quote
from dataclasses import dataclass, field
from typing import Annotated, Any, ClassVar

from msgspec import Meta
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse

from app.apidocs import QUERY, Reply, route
from app.apidocs import Request as RequestType
from app.core.logs import KIND_ADMIN
from app.core.security import actor_from
from app.library import citations, ingest, transfer
from app.library.native import NativeLibrary
from app.library.remote import safe_name
from app.routes.helpers import Refused, get_config, get_store
from app.routes.library import library_for
from app.routes.logs import audit
from app import worlds

TAG = "Library"
PIECE = ingest.UPLOAD_PIECE
MAX_UPLOAD_BYTES = 200 * 1024 * 1024 * 1024
UPLOAD_NAME = "import.zip"
WHY_NO_TOOL = "A .zip of a whole library to download or upload in pieces; an agent has no use for one."


# -- export -------------------------------------------------------------------


class ExportQuery(RequestType):
    collection: Annotated[str, QUERY, Meta(description="Only this collection (its key), its subcollections and the papers in them.", max_length=8)] = ""
    list: Annotated[str, QUERY, Meta(description="Only the papers on this list (its slug).", max_length=200)] = ""


def _chosen(request: Request, body: ExportQuery) -> tuple[NativeLibrary, str, set[str] | None]:
    """The library to export, a name for the file, and the papers a list
    names (None: the whole library or the collection)."""
    library = getattr(library_for(request), "library", None)
    if not isinstance(library, NativeLibrary):
        raise Refused(409, "only a library kept on this server can be exported")
    if body.collection and body.list:
        raise Refused(400, "name a collection or a list, not both")
    items, collections, _ = library.snapshot()
    if body.collection:
        if body.collection not in collections:
            raise Refused(404, "the library has no such collection")
        return library, str(collections[body.collection].get("name") or "Collection"), None
    if body.list:
        from app.boards.store import BoardError
        from app.routes.boards import get_service
        from app.routes.library import get_catalogue

        try:
            record = get_service(request).find(body.list, get_catalogue(request))
        except BoardError as refusal:
            raise Refused(404, str(refusal)) from None
        wanted = {str(row.get("key") or "") for row in record["doc"].get("items") or []}
        by_prma = {citations.prma_key(k, d): k for k, d in items.items() if not d.get("parentItem")}
        return library, str(record.get("name") or body.list), {by_prma[k] for k in wanted if k in by_prma}
    return library, "PRMA Library", None


@route(
    "GET /api/library/export.zip", summary="Your library for Zotero",
    tag=TAG, reply_type="application/zip", mcp_http=WHY_NO_TOOL, errors=(400, 404, 409),
    description="The library you read, one collection of it, or the papers on one list, as a .zip of Zotero RDF "
    "and the papers' files: every field, creators, tags, notes, collections, related links and attachments. Unzip "
    "it and use Zotero's File > Import. Each paper's Extra gets a line PRMA-Key: <key>, so importing it back here "
    "updates the same papers. Only a library kept on this server can be exported.",
)
def export_library(request: Request, body: ExportQuery) -> StreamingResponse:
    library, name, keys = _chosen(request, body)
    pipe = transfer.Pipe()

    def write() -> None:
        try:
            transfer.export_zip(library, pipe, body.collection, keys, name=name)
        except BaseException as error:  # noqa: BLE001 -- handed to the reader, which raises it
            pipe.close(error)
        else:
            pipe.close()

    threading.Thread(target=write, name="library-export", daemon=True).start()

    def chunks() -> Any:
        try:
            yield from pipe.chunks()
        finally:
            pipe.cancelled.set()

    audit(request, KIND_ADMIN, "library exported", {"collection": body.collection, "list": body.list})
    return StreamingResponse(chunks(), media_type="application/zip", headers=_attachment(name, "zip"))


def _attachment(name: str, extension: str) -> dict[str, str]:
    filename = safe_name(name).replace('"', "").replace(";", "") + "." + extension
    ascii_name = filename.encode("ascii", "replace").decode().replace("?", "_")
    return {"Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"}


def _papers(request: Request, body: ExportQuery) -> tuple[str, list[tuple[str, dict[str, Any]]]]:
    library, name, keys = _chosen(request, body)
    items, collections, _ = library.snapshot()
    items, _ = transfer.select(items, collections, body.collection, keys)
    return name, citations.papers(items)


@route(
    "GET /api/library/export.json", summary="Your library as CSL JSON",
    tag=TAG, reply_type="application/vnd.citationstyles.csl+json", errors=(400, 404, 409),
    mcp_http="A file to download.",
    description="The papers of the library you read (or one collection, or one list) as CSL JSON, Zotero's "
    "mapping, for citation tools. Details only: no notes or files. Each entry's id is the paper's PRMA key.",
)
def export_csl(request: Request, body: ExportQuery) -> Response:
    name, chosen = _papers(request, body)
    text = json.dumps(citations.to_csl(chosen), ensure_ascii=False, indent=1)
    return Response(text.encode("utf-8"), media_type="application/json; charset=utf-8", headers=_attachment(name, "json"))


@route(
    "GET /api/library/export.bib", summary="Your library as BibTeX",
    tag=TAG, reply_type="application/x-bibtex", errors=(400, 404, 409),
    mcp_http="A file to download.",
    description="The papers of the library you read (or one collection, or one list) as BibTeX, for LaTeX and "
    "other reference managers. Details only: no notes or files.",
)
def export_bibtex(request: Request, body: ExportQuery) -> Response:
    name, chosen = _papers(request, body)
    return Response(citations.to_bibtex(chosen).encode("utf-8"), media_type="application/x-bibtex; charset=utf-8",
                    headers=_attachment(name, "bib"))


@route(
    "GET /api/library/export.ris", summary="Your library as RIS",
    tag=TAG, reply_type="application/x-research-info-systems", errors=(400, 404, 409),
    mcp_http="A file to download.",
    description="The papers of the library you read (or one collection, or one list) as RIS, with their notes, "
    "for Mendeley (File > Import > RIS), EndNote and other reference managers. No files; collections do not travel.",
)
def export_ris(request: Request, body: ExportQuery) -> Response:
    library, name, keys = _chosen(request, body)
    items, collections, _ = library.snapshot()
    items, _ = transfer.select(items, collections, body.collection, keys)
    notes: dict[str, list[str]] = {}
    for data in items.values():
        if data.get("itemType") == "note" and data.get("parentItem") and not data.get("deleted"):
            notes.setdefault(str(data["parentItem"]), []).append(str(data.get("note") or ""))
    text = citations.to_ris(citations.papers(items), notes)
    return Response(text.encode("utf-8"), media_type="application/x-research-info-systems; charset=utf-8",
                    headers=_attachment(name, "ris"))


class TransferCollection(Reply, kw_only=True):
    api_name: ClassVar[str] = "LibraryCollection"
    key: str
    name: str
    parent: Annotated[str, Meta(description="The parent collection's key. Empty at the top.")]


class TransferInfo(Reply, kw_only=True):
    """What can be moved to and from Zotero here."""

    api_name: ClassVar[str] = "LibraryTransfer"
    exportable: Annotated[bool, Meta(description="Whether the library you read can be exported (it is kept on this server).")]
    importable: Annotated[bool, Meta(description="Whether you can import into the library you write to.")]
    reason: Annotated[str, Meta(description="Why importing cannot be done. Empty when it can.")]
    collections: Annotated[list[TransferCollection], Meta(description="The collections of the library you read, parents first.")]


@route(
    "GET /api/library/transfer", summary="Moving your library to and from Zotero",
    tag=TAG, mcp_http=WHY_NO_TOOL,
    description="Whether the library you read can be exported and whether you can import into the library you "
    "write to, and the collections an export can be limited to.",
)
def transfer_info(request: Request) -> TransferInfo:
    library = getattr(library_for(request), "library", None)
    exportable = isinstance(library, NativeLibrary)
    collections: list[TransferCollection] = []
    if exportable:
        _, records, _ = library.snapshot()
        depth: dict[str, int] = {}

        def level(key: str, seen: frozenset[str] = frozenset()) -> int:
            parent = str(records.get(key, {}).get("parentCollection") or "")
            if not parent or parent not in records or parent in seen:
                return 0
            return 1 + level(parent, seen | {key})

        for key in records:
            depth[key] = level(key)
        collections = [TransferCollection(key=k, name=str(d.get("name") or ""), parent=str(d.get("parentCollection") or "") if d.get("parentCollection") in records else "")
                       for k, d in sorted(records.items(), key=lambda pair: (depth[pair[0]], str(pair[1].get("name") or "").lower()))]
    try:
        _native(request)
        importable, reason = True, ""
    except Refused as refused:
        importable, reason = False, refused.message
    return TransferInfo(exportable=exportable, importable=importable, reason=reason, collections=collections)


# -- import -------------------------------------------------------------------


@dataclass
class ImportJob:
    """One library's import: the upload, then a check or an apply."""

    state: str = "idle"  # idle, uploading, uploaded, checking, checked, importing, done, failed
    size: int = 0
    received: int = 0
    report: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    progress: str = ""
    started: float = 0.0
    finished: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock)
    stop: threading.Event = field(default_factory=threading.Event)

    def reset(self) -> None:
        """Back to idle, keeping the lock (held by the caller)."""
        self.state, self.size, self.received, self.report = "idle", 0, 0, {}
        self.error, self.progress, self.started, self.finished = "", "", 0.0, 0.0
        self.stop.clear()


def _jobs(request: Request) -> dict[str, ImportJob]:
    # This instance's own jobs: another instance's are never listed here.
    return worlds.of(request).library_imports


def _native(request: Request) -> NativeLibrary:
    cfg, actor = get_config(request), actor_from(request)
    libraries = worlds.of(request).libraries
    if libraries is None:
        raise Refused(409, "this server has no library registry")
    try:
        target = ingest.target_for(libraries, actor.user, actor.is_admin, get_store(request).root, cfg.library.source)
    except ingest.IngestError as refused:
        raise Refused(refused.status, str(refused)) from None
    if target.native is None:
        raise Refused(409, "only a library kept on this server can be imported into: choose \"Kept on this server\" on the Account screen")
    return target.native


def _job(request: Request, library: NativeLibrary) -> ImportJob:
    jobs = _jobs(request)
    return jobs.setdefault(library.library_id, ImportJob())


class ImportStatus(Reply, kw_only=True):
    """Where an import into your library stands."""

    api_name: ClassVar[str] = "LibraryImportStatus"
    state: Annotated[str, Meta(description="idle, uploading, uploaded, checking, checked, importing, done or failed.")]
    size: Annotated[int, Meta(description="The .zip's size in bytes, once its upload started.")]
    received: Annotated[int, Meta(description="Bytes of it uploaded so far.")]
    chunk_bytes: Annotated[int, Meta(description="How long each piece sent to POST /api/library/import/file must be, all but the last.")]
    progress: Annotated[str, Meta(description="What the check or import is doing now.")]
    error: Annotated[str, Meta(description="Why it failed. Empty when it did not.")]
    report: Annotated[dict[str, Any], Meta(description=(
        "The check's or the import's counts: format (rdf, bib or ris), papers, new, updated, unchanged, matched_by {prma_key, doi, title}, "
        "notes_new, attachments_new, files_new, bytes_new, links_new, collections_new, missing_files, skipped, applied."
    ))]


def _status(job: ImportJob) -> ImportStatus:
    return ImportStatus(state=job.state, size=job.size, received=job.received, chunk_bytes=PIECE,
                        progress=job.progress, error=job.error, report=dict(job.report))


@route(
    "GET /api/library/import", summary="Your library import's progress",
    tag=TAG, mcp_http=WHY_NO_TOOL, errors=(409,),
    description="Where an import into the library you write to stands: the upload, the check and the import.",
)
def import_status(request: Request) -> ImportStatus:
    return _status(_job(request, _native(request)))


class ImportFile(RequestType):
    size: Annotated[int, QUERY, Meta(ge=1, le=MAX_UPLOAD_BYTES, description="The whole .zip's size in bytes.")] = 1
    offset: Annotated[int, QUERY, Meta(ge=0, description="Where this piece starts: a multiple of chunk_bytes. 0 starts the upload over.")] = 0


@route(
    "POST /api/library/import/file", summary="Upload a piece of a Zotero or Mendeley export",
    tag=TAG, mcp_http=WHY_NO_TOOL, body_type="application/octet-stream", errors=(400, 409, 413),
    description="One piece of the .zip, in order: chunk_bytes long, but the last. Zotero makes the folder with "
    "File > Export Library... > Zotero RDF, Export Files ticked; zip that folder. A lone .rdf (no files) works too. "
    "From Mendeley (or another reference manager), send a BibTeX .bib or a .ris, alone or zipped with the PDFs it "
    "names: each file is found in the .zip by its name.",
)
async def import_file(request: Request, body: ImportFile) -> ImportStatus:
    length = request.headers.get("content-length") or ""
    if length.isdigit() and int(length) > PIECE:
        raise Refused(413, f"a piece is at most {PIECE} bytes")
    data = await request.body()
    library = await run_in_threadpool(_native, request)
    job = _job(request, library)

    def save() -> ImportStatus:
        with job.lock:
            if job.state in ("checking", "importing"):
                raise Refused(409, "an import is running: wait for it to finish")
            if body.offset % PIECE or body.offset >= body.size:
                raise Refused(400, f"offset must be a multiple of {PIECE} below size")
            expected = min(PIECE, body.size - body.offset)
            if len(data) != expected:
                raise Refused(400, f"this piece must be {expected} bytes, not {len(data)}")
            library.incoming_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            path = library.incoming_dir / UPLOAD_NAME
            if body.offset == 0:
                job.reset()  # a new upload starts everything over
                mode = "wb"
            else:
                if job.state != "uploading" or job.size != body.size or job.received != body.offset:
                    raise Refused(409, "this piece does not follow the last one: start the upload again from offset 0")
                mode = "ab"
            with open(path, mode) as handle:
                handle.write(data)
            job.size = body.size
            job.received = body.offset + len(data)
            job.state = "uploaded" if job.received >= body.size else "uploading"
            return _status(job)

    return await run_in_threadpool(save)


class ImportRun(RequestType):
    apply: Annotated[bool, Meta(description="false: only check, and report what would change. true: import.")] = False


def _run(library: NativeLibrary, job: ImportJob, apply: bool) -> None:
    path = library.incoming_dir / UPLOAD_NAME
    try:
        report = transfer.import_zip(path, library, apply=apply,
                                     log=lambda line: setattr(job, "progress", line),
                                     cancelled=job.stop.is_set)
    except (transfer.TransferError, OSError) as error:
        job.error = str(error) if isinstance(error, transfer.TransferError) else f"the upload could not be read ({type(error).__name__})"
        job.state = "failed"
    except Exception as error:  # noqa: BLE001 -- shown on the page; the log has the rest
        job.error = f"the import failed ({type(error).__name__})"
        job.state = "failed"
    else:
        job.report = report
        job.state = "done" if apply else "checked"
        if apply:
            path.unlink(missing_ok=True)
    job.progress = ""
    job.finished = time.time()


@route(
    "POST /api/library/import/run", summary="Check or import an uploaded Zotero or Mendeley export",
    tag=TAG, mcp_http=WHY_NO_TOOL, status=202, errors=(409,),
    description="Starts in the background; GET /api/library/import says how it goes. A check (apply false) "
    "writes nothing and reports what would be added and updated. A paper already in the library (its PRMA-Key "
    "line, else its DOI, else its title, year and first author) is updated, not added again; notes and files it "
    "already has are not added again.",
)
def import_run(request: Request, body: ImportRun) -> ImportStatus:
    library = _native(request)
    job = _job(request, library)
    with job.lock:
        if job.state in ("checking", "importing"):
            raise Refused(409, "an import is running: wait for it to finish")
        if not (library.incoming_dir / UPLOAD_NAME).is_file() or job.state in ("idle", "uploading", "done"):
            raise Refused(409, "upload a Zotero or Mendeley export first")
        job.state = "importing" if body.apply else "checking"
        job.error, job.progress, job.started = "", "reading the export", time.time()
        job.stop.clear()
    audit(request, KIND_ADMIN, "library import " + ("applied" if body.apply else "checked"), {"library": library.library_id})
    threading.Thread(target=_run, args=(library, job, body.apply), name="library-import", daemon=True).start()
    return _status(job)


@route(
    "POST /api/library/import/cancel", summary="Stop or discard a library import",
    tag=TAG, mcp_http=WHY_NO_TOOL, errors=(409,),
    description="Stops a running import after the file it is on (what is in stays in), or discards the upload.",
)
def import_cancel(request: Request) -> ImportStatus:
    library = _native(request)
    job = _job(request, library)
    with job.lock:
        if job.state in ("checking", "importing"):
            job.stop.set()
            job.progress = "stopping"
            return _status(job)
        (library.incoming_dir / UPLOAD_NAME).unlink(missing_ok=True)
        job.reset()
        return _status(job)

