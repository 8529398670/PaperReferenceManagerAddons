"""The Import screen's PDFs and URLs: each becomes a paper in your library,
with its PDF where one can be had. See app/imports/.

Papers go where the Zotero plugin's go (GET /api/ingest/target): your own
library, else the server's for admins. The work runs in the background, one
job a person; the page polls GET /api/import for how each row is getting on.
"""
from __future__ import annotations

import re
import time
from typing import Annotated, Any, Callable, ClassVar

from msgspec import Meta
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from app.apidocs import QUERY, Reply, route
from app.apidocs import Request as RequestType
from app.content import openalex
from app.core.security import actor_from
from app.imports import browser_fetch, ieee, jobs, keepalive, resolve
from app.imports.fetch import Fetcher
from app.library import ingest
from app.models import user_proxy, users
from app.routes.account_proxy import proxy_for, proxy_session
from app.routes.helpers import Refused, get_config, get_store
from app.routes.ingest import _target
from app import worlds

TAG = "Import"
MAX_URLS = 200
MAX_URL_LENGTH = 2000
SPLIT_RE = re.compile(r"[\s,]+")
RETRY_STATES = (resolve.LOGIN, resolve.FAILED)
LANDED = (resolve.ADDED, resolve.METADATA, resolve.EXISTS, resolve.LOGIN)
MAX_LISTS = 50
LOOK_SECONDS = 60  # a proxy session checked this recently is not checked again
LISTS_DESCRIPTION = "Lists each paper also joins, by slug, once it is in your library (or found already there). Empty: the library only."


def get_imports(request: Request) -> jobs.Imports:
    return worlds.of(request).imports


def target_lists(request: Request, slugs: list[str]) -> list[str]:
    """The lists an import puts its papers on, by their current slugs, or
    Refused: each must exist and be an ordinary list."""
    from app.boards import store as boards
    from app.boards.service import LIBRARY
    from app.library.scratch import is_scratch

    found: list[str] = []
    for slug in slugs:
        slug = (slug or "").strip()
        if not slug or slug == LIBRARY:
            continue
        try:
            record = boards.find_board(get_store(request), slug)
        except boards.BoardError as refusal:
            raise Refused(refusal.status, str(refusal)) from None
        if is_scratch(record):
            raise Refused(409, f"{record.get('name') or slug!r} is a scratch list: send papers to it from its own page")
        if record["slug"] not in found:
            found.append(record["slug"])
    if len(found) > MAX_LISTS:
        raise Refused(400, f"at most {MAX_LISTS} lists at once")
    return found


def lists_on_row(request: Request) -> Callable[[dict[str, Any]], None]:
    """Puts each paper a row stored (or found already had) on the lists the
    row names. Runs on the job's thread."""
    from app.library.zotero import normalize_doi, synthetic_key
    from app.routes.boards import actor_name, get_service, run_ops
    from app.routes.library import get_catalogue

    service = get_service(request)
    by = actor_name(request)
    target = _target(request)
    catalogue = getattr(target.service, "catalogue", None) or get_catalogue(request)

    def paper_for(row: dict[str, Any]) -> Any:
        key = str(row.get("key") or "")
        paper = catalogue.find(key) if key else None
        # A paper just stored reaches the catalogue at its next sync.
        for _ in range(5):
            if paper is not None or row.get("state") == resolve.EXISTS:
                break
            catalogue.sync()
            paper = catalogue.find(key)
            if paper is None:
                time.sleep(1)
        return paper

    def on_row(row: dict[str, Any]) -> None:
        slugs = row.get("lists") or []
        if not slugs or row.get("state") not in LANDED or not (row.get("key") or row.get("doi")):
            return
        paper = paper_for(row)
        record = paper.record if paper is not None else {}
        key = paper.key if paper is not None else (normalize_doi(row.get("doi") or "") or synthetic_key(row.get("key")))
        if not key:
            return
        hit = {"key": key, "title": record.get("title") or row.get("title") or "", "doi": record.get("doi") or row.get("doi") or "",
               "year": record.get("year"), "journal": record.get("journal") or "", "in_library": paper is not None}
        missed: list[str] = []
        for slug in slugs:
            try:
                run_ops(service, slug, [{"op": "add", "paper": hit, "if_absent": True}], by, None, False, catalogue)
            except Exception as error:  # noqa: BLE001 - the paper is stored; the other lists go on
                missed.append(f"{slug}: {error}")
        if missed:
            row["message"] = ((row.get("message") or "") + " (not put on " + "; ".join(missed) + ")").strip()

    return on_row


def remembering(request: Request, on_row: Callable[[dict[str, Any]], None], slug: str = "") -> Callable[[dict[str, Any]], None]:
    """on_row, and before it: a row that met the proxy's sign-in is
    remembered until the person signs in again (app/routes/import_resume.py),
    and forgotten once it ends any other way. slug: the scratch list it is for."""
    store = get_store(request)
    user_id = actor_from(request).user.id
    keeper = worlds.of(request).proxy_keepalive

    def done(row: dict[str, Any]) -> None:
        if row.get("kind") == "url":
            state, source = row.get("state"), str(row.get("input") or "")
            if state == resolve.LOGIN:
                user_proxy.wait_for(store, user_id, source, row.get("lists") or [], slug)
                user = users.get_user(store, user_id)
                if user is not None:
                    keeper.look(user, max_age=LOOK_SECONDS)
            elif state != resolve.FAILED:
                user_proxy.stop_waiting(store, user_id, source, slug)
        on_row(row)

    return done


def attach_point(catalogue: Any, native: Any) -> Callable[[Any], str]:
    """Where a PDF may go for a paper already there: its Zotero key, when it
    is in this catalogue and has no PDF, else "". The paper may have been
    found in another library (a scratch list looks in the sender's first),
    where the same paper has another Zotero key: only this catalogue's counts."""
    def attach_to(paper: Any) -> str:
        held = catalogue.get(paper.key) if catalogue is not None else None
        if held is None:
            return ""
        zkey = str(held.record.get("zkey") or "")
        if not zkey or held.record.get("pdfs"):
            return ""
        # The library itself is ahead of its catalogue: a file may be on its way.
        children = native.records_of(zkey)[1:] if native is not None else []
        return "" if any(data.get("contentType") == "application/pdf" for _, data in children) else zkey

    return attach_to


def importer_factory(request: Request, target: ingest.Target | None = None, match: Any = None,
                     imports: jobs.Imports | None = None, catalogue: Any = None) -> Callable[[], resolve.Importer]:
    """What a job of this person's runs with: their library, their proxy,
    the server's OpenAlex settings. Refused when they have nowhere to add
    papers, before anything is queued. A scratch list's job passes its own
    target, match, imports and catalogue (app/routes/scratch.py)."""
    target = target if target is not None else _target(request)
    cfg = get_config(request)
    user = users.get_user(get_store(request), actor_from(request).user.id) or actor_from(request).user
    found = proxy_for(request, user)
    library = cfg.library
    if match is None:
        catalogue = getattr(target.service, "catalogue", None)
        match = catalogue.match if catalogue is not None else None
    attach_to = attach_point(catalogue, target.native)
    scratch = (imports or get_imports(request)).staging / f"u{user.id}" / "fetched"

    def make() -> resolve.Importer:
        client = openalex.Client(library.openalex_api_key) if library.openalex_enabled else None
        # A real browser for the publishers that refuse the plain fetcher. Only
        # with a proxy cookie to present: without one it would just meet the
        # paywall (app/imports/browser_fetch.py).
        browser = None
        if library.browser_pdf and found.cookie and found.suffix:
            browser = browser_fetch.BrowserFetcher(
                cookie=found.cookie, suffix=found.suffix,
                channel=library.browser_pdf_channel, headless=library.browser_pdf_headless)
        # IEEE Xplore's metadata API, when a key is set: it decides how an
        # IEEE paper is fetched (app/imports/ieee.py), and needs no proxy of
        # its own, so it is made whether or not there is a proxy session.
        xplore = ieee.Client(library.ieee_api_key) if library.ieee_api_key else None
        return resolve.Importer(Fetcher(cookie=found.cookie, suffix=found.suffix), target, match, client, scratch,
                                browser=browser, ieee=xplore, attach_to=attach_to)

    return make


class ImportRow(Reply, kw_only=True):
    api_name: ClassVar[str] = "ImportRow"
    id: str
    kind: Annotated[str, Meta(description='"url" or "pdf".')]
    input: Annotated[str, Meta(description="The URL, DOI or arXiv id sent, or the PDF's file name.")]
    title: str
    doi: str
    key: Annotated[str, Meta(description="The library paper's key: the one added, or the one already there.")]
    via: Annotated[str, Meta(description='Where the PDF came from: "IEEE", "IEEE (proxy)", "arXiv", "open access", "proxy", "publisher", "browser (...)" or "upload". Empty when none.')]
    state: Annotated[str, Meta(description='"queued", "working", "added" (with its PDF), "metadata" (stored, no PDF found), "exists" (already in the library), "login" (stored, but its PDF is behind your proxy\'s sign-in: it is fetched by itself after you sign in again), "failed" or "cancelled".')]
    message: str


class ImportStatus(Reply, kw_only=True):
    api_name: ClassVar[str] = "ImportStatus"
    id: Annotated[str, Meta(description="The job's id. Empty when you have none.")]
    running: bool
    started_at: float
    finished_at: Annotated[float, Meta(description="Unix seconds. 0 while it runs.")]
    counts: Annotated[dict[str, int], Meta(description="Rows by state.")]
    rows: list[ImportRow]
    chunk_bytes: Annotated[int, Meta(description="How long each piece of a PDF sent to POST /api/import/pdf must be, all but the last.")]
    proxy: Annotated[bool, Meta(description="Whether your library proxy has a cookie to fetch with (POST /api/account/proxy). It may have run out: see proxy_state.")]
    proxy_state: Annotated[str, Meta(description='Your library proxy session: "ok", "ended" (a person must sign in again), "unknown" (not checked yet) or "none" (no cookie saved).')]
    proxy_message: Annotated[str, Meta(description="What to do about the proxy session. Empty when nothing is needed.")]
    waiting: Annotated[int, Meta(description="Papers whose PDF is fetched once you sign in to your proxy again.")]


def status_of(request: Request, job: jobs.Job | None) -> ImportStatus:
    user = users.get_user(get_store(request), actor_from(request).user.id) or actor_from(request).user
    session = proxy_session(request, user)
    about: dict[str, Any] = {"proxy": session.state != keepalive.NONE, "proxy_state": session.state, "proxy_message": session.message,
                             "waiting": session.waiting}
    if job is None:
        return ImportStatus(id="", running=False, started_at=0.0, finished_at=0.0, counts={}, rows=[],
                            chunk_bytes=ingest.UPLOAD_PIECE, **about)
    data = job.status()
    rows = [ImportRow(**{k: str(r.get(k) or "") for k in ("id", "kind", "input", "title", "doi", "key", "via", "state", "message")})
            for r in data["rows"]]
    return ImportStatus(id=data["id"], running=data["running"], started_at=data["started_at"], finished_at=data["finished_at"],
                        counts=data["counts"], rows=rows, chunk_bytes=ingest.UPLOAD_PIECE, **about)


def refused(error: jobs.ImportRefused) -> Refused:
    return Refused(error.status, str(error))


class Empty(RequestType):
    pass


@route(
    "GET /api/import", summary="How your import is going",
    tag=TAG, mcp="import_status", read_only=True,
    description="Your import's rows, newest last: each URL or PDF, what it turned out to be, and whether it was added.",
)
def import_status(request: Request, body: Empty) -> ImportStatus:
    return status_of(request, get_imports(request).job(actor_from(request).user.id))


class ImportUrls(RequestType):
    text: Annotated[str, Meta(max_length=MAX_URLS * MAX_URL_LENGTH, description="URLs, DOIs or arXiv ids, one a line (or separated by spaces).")] = ""
    urls: Annotated[list[str], Meta(max_length=MAX_URLS, description="The same, as a list.")] = []
    lists: Annotated[list[str], Meta(max_length=MAX_LISTS, description=LISTS_DESCRIPTION)] = []


def split_urls(text: str, urls: list[str]) -> list[str]:
    found: list[str] = []
    for value in [*SPLIT_RE.split(text or ""), *(u.strip() for u in urls)]:
        value = value.strip().strip("<>\"'")
        if value and value not in found:
            found.append(value)
    return found


@route(
    "POST /api/import/urls", summary="Import papers by URL or DOI",
    tag=TAG, status=202, errors=(400, 403, 409, 429),
    description="Adds each paper a URL, DOI or arXiv id names to your library, with its PDF where one can be had: "
    "arXiv, an open-access copy, or the publisher through your library proxy when you have set one. A paper you "
    f"already have is left alone, or given its PDF when it has none. One behind your proxy's sign-in is saved without its PDF, which is fetched by itself once you sign in again (proxy_status says whether you are). Pass lists to put each paper on those lists too, including papers already in your "
    f"library (one already on a list is skipped). At most {MAX_URLS} at once. Runs in the background: GET /api/import says how it goes.",
    mcp="import_papers",
)
def import_urls(request: Request, body: ImportUrls) -> ImportStatus:
    wanted = split_urls(body.text, body.urls)
    if not wanted:
        raise Refused(400, "send at least one URL, DOI or arXiv id")
    if len(wanted) > MAX_URLS:
        raise Refused(400, f"at most {MAX_URLS} at once")
    if any(len(u) > MAX_URL_LENGTH for u in wanted):
        raise Refused(400, f"a URL may be at most {MAX_URL_LENGTH} characters")
    slugs = target_lists(request, body.lists)
    make = importer_factory(request)
    try:
        job = get_imports(request).add(actor_from(request).user.id, make, [("url", u, slugs) for u in wanted],
                                       remembering(request, lists_on_row(request)))
    except jobs.ImportRefused as error:
        raise refused(error) from None
    return status_of(request, job)


class ImportPdf(RequestType):
    upload: Annotated[str, QUERY, Meta(description="Your own id for this file, 16 to 32 hex digits, the same for each of its pieces.")] = ""
    filename: Annotated[str, QUERY, Meta(max_length=255, description="The file's name.")] = ""
    size: Annotated[int, QUERY, Meta(ge=1, description="The whole file's size in bytes.")] = 1
    offset: Annotated[int, QUERY, Meta(ge=0, description="Where this piece starts: a multiple of chunk_bytes. 0 starts the file over.")] = 0
    lists: Annotated[str, QUERY, Meta(max_length=4000, description=LISTS_DESCRIPTION + " Comma-separated; read with the last piece.")] = ""


class ImportPdfReply(Reply, kw_only=True):
    api_name: ClassVar[str] = "ImportPdfReply"
    received: int
    done: Annotated[bool, Meta(description="The whole file arrived and is queued.")]


@route(
    "POST /api/import/pdf", summary="Send a PDF to import",
    tag=TAG, body_type="application/octet-stream", errors=(400, 403, 409, 413, 429),
    description="One piece of a PDF, starting at offset: chunk_bytes long (GET /api/import), but the last. When the "
    "last arrives the PDF is read for its DOI or title, looked up, and added to your library with the file.",
    mcp_http="For the Import screen's file drop; an agent has no file to send.",
)
async def import_pdf(request: Request, body: ImportPdf) -> ImportPdfReply:
    length = request.headers.get("content-length") or ""
    if length.isdigit() and int(length) > ingest.UPLOAD_PIECE:
        raise Refused(413, f"a piece is at most {ingest.UPLOAD_PIECE} bytes")
    data = await request.body()
    if len(data) > ingest.UPLOAD_PIECE:
        raise Refused(413, f"a piece is at most {ingest.UPLOAD_PIECE} bytes")
    name = (body.filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip() or "paper.pdf"
    imports = get_imports(request)
    user_id = actor_from(request).user.id
    last = body.offset + len(data) >= body.size
    make = await run_in_threadpool(importer_factory, request) if body.offset == 0 or last else None
    slugs = await run_in_threadpool(target_lists, request, body.lists.split(",")) if last else []
    on_row = await run_in_threadpool(lists_on_row, request) if slugs else None
    try:
        received, whole = await run_in_threadpool(imports.piece, user_id, body.upload, body.size, body.offset, data, ingest.UPLOAD_PIECE)
        if whole is not None:
            assert make is not None
            imports.add(user_id, make, [("pdf", (str(whole), name), slugs)], on_row)
    except jobs.ImportRefused as error:
        raise refused(error) from None
    return ImportPdfReply(received=received, done=whole is not None)


class RetryBody(RequestType):
    states: Annotated[list[str], Meta(max_length=4, description='Which rows to send again: "login", "failed" or "metadata". Empty: login and failed.')] = []


@route(
    "POST /api/import/retry", summary="Retry the URLs that did not make it",
    tag=TAG, status=202, errors=(400, 403, 409),
    description="Sends again the URLs whose rows ended as login (behind the proxy's sign-in) or failed. Papers waiting "
    "for a proxy sign-in are sent by themselves once you sign in; this does it now, those from before a restart too.",
    mcp="retry_import",
)
def retry_import(request: Request, body: RetryBody) -> ImportStatus:
    states = tuple(s for s in (body.states or RETRY_STATES) if s in (resolve.LOGIN, resolve.FAILED, resolve.METADATA))
    if not states:
        raise Refused(400, "states may be login, failed and metadata")
    make = importer_factory(request)
    imports, user_id = get_imports(request), actor_from(request).user.id
    imports.retry(user_id, make, states, remembering(request, lists_on_row(request)))
    if resolve.LOGIN in states:
        from app.routes.import_resume import resume

        resume(request)
    return status_of(request, imports.job(user_id))


@route(
    "POST /api/import/cancel", summary="Stop your import",
    tag=TAG,
    description="Stops after the row under way; the rows still waiting are marked cancelled. What was added stays.",
    mcp="cancel_import",
)
def cancel_import(request: Request, body: Empty) -> ImportStatus:
    return status_of(request, get_imports(request).cancel(actor_from(request).user.id))


@route(
    "POST /api/import/clear", summary="Clear your import's rows",
    tag=TAG,
    description="Forgets a finished import's rows. The papers it added stay in your library.",
    mcp_http="The page's tidy-up; GET /api/import shows the rows until a day after the job ends anyway.",
)
def clear_import(request: Request, body: Empty) -> ImportStatus:
    get_imports(request).clear(actor_from(request).user.id)
    return status_of(request, get_imports(request).job(actor_from(request).user.id))

