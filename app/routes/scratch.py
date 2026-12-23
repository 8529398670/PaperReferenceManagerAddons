"""Scratch lists: papers sent for a look, imported and worked out in full, in
nobody's library until someone imports them into theirs. See
app/library/scratch.py.

A person makes a scratch list (POST /api/lists with kind "scratch"); anyone,
an agent too, sends papers to it; whoever likes some imports them into their
own library. A row removed from the list without being imported is
discarded, file and results, once no scratch list holds it.
"""
from __future__ import annotations

from typing import Annotated, Any, ClassVar

from msgspec import Meta
from starlette.requests import Request

from app.apidocs import Reply, route
from app.apidocs import Request as RequestType
from app.boards import ops
from app.boards import store as boards
from app.boards.service import LIBRARY
from app.core.logs import KIND_ADMIN
from app.core.security import actor_from
from app.imports import jobs, resolve
from app.library.scratch import Scratch, is_scratch
from app.library.zotero import normalize_doi, synthetic_key
from app.routes.boards import Slug, SlugPath, actor_name, board_refused, get_service
from app.routes.helpers import Refused, get_store
from app.routes.imports import (
    MAX_URL_LENGTH,
    MAX_URLS,
    RETRY_STATES,
    ImportStatus,
    importer_factory,
    refused,
    remembering,
    split_urls,
    status_of,
)
from app.routes.ingest import _target
from app.routes.library import get_catalogue
from app.routes.logs import audit
from app import worlds

TAG = "Lists"
# A row in these states has a paper to put on the list.
LANDED = (resolve.ADDED, resolve.METADATA, resolve.EXISTS, resolve.LOGIN)


class ScratchAdd(RequestType):
    slug: Slug
    text: Annotated[str, Meta(max_length=MAX_URLS * MAX_URL_LENGTH, description="URLs, DOIs or arXiv ids, one a line (or separated by spaces).")] = ""
    urls: Annotated[list[str], Meta(max_length=MAX_URLS, description="The same, as a list.")] = []


class Promote(SlugPath):
    keys: Annotated[list[str], Meta(max_length=2000, description="The papers to import: their row keys.")] = []
    range: Annotated[str, Meta(max_length=2000, description='Or by position on the list: "1-40, 55". With keys, a paper must be in both.')] = ""


class PromoteResult(Reply, kw_only=True):
    api_name: ClassVar[str] = "PromoteResult"
    key: str
    title: str
    state: Annotated[str, Meta(description='"imported", "exists" (already in your library) or "failed".')]
    message: str


class PromoteReply(Reply, kw_only=True):
    api_name: ClassVar[str] = "PromoteReply"
    results: list[PromoteResult]
    imported: int


def get_scratch(request: Request) -> Scratch:
    scratch = worlds.of(request).scratch
    if scratch is None:
        raise Refused(409, "this server has no scratch store")
    return scratch


def get_scratch_imports(request: Request) -> jobs.Imports:
    return worlds.of(request).scratch_imports


def scratch_list(request: Request, slug: str) -> dict[str, Any]:
    """The scratch list slug names (following a rename), or Refused."""
    if slug == LIBRARY:
        raise Refused(409, "the Library is not a scratch list")
    try:
        record = boards.find_board(get_store(request), slug)
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    if not is_scratch(record):
        raise Refused(409, f"{record.get('name') or slug!r} is not a scratch list: make one with kind \"scratch\"")
    return record


def job_key(request: Request, slug: str) -> tuple[int, str]:
    return (actor_from(request).user.id, slug)


def _match(request: Request, scratch: Scratch) -> Any:
    """A paper already had: in the sender's library first, then the scratch store."""
    mine = get_catalogue(request)

    def match(doi: str, title: str) -> tuple[Any, str]:
        found, how = mine.match(doi, title)
        if found is not None:
            return found, how
        return scratch.catalogue.match(doi, title)

    return match


def _on_row(request: Request, scratch: Scratch, slug: str) -> Any:
    """Puts each paper the job stored (or found already had) on the list."""
    service = get_service(request)
    store = get_store(request)
    mine = get_catalogue(request)
    by = actor_name(request)

    def on_row(row: dict[str, Any]) -> None:
        if row.get("state") not in LANDED or not (row.get("key") or row.get("doi")):
            return
        if row.get("had"):  # its key is a library paper's already
            key = str(row.get("key") or "")
            if mine.get(key) is None and scratch.catalogue.get(key) is not None:
                # The importer speaks of a library; what it was given to look in is the scratch pad.
                row["message"] = str(row.get("message") or "").replace("in your library", "on the scratch pad")
        else:
            scratch.sync()
            paper = scratch.paper_for_zkey(str(row.get("key") or ""))
            key = paper.key if paper is not None else (normalize_doi(row.get("doi") or "") or synthetic_key(row.get("key")))
            row["key"] = key
        if not key:
            return
        paper = mine.get(key) or scratch.catalogue.get(key)
        record = paper.record if paper is not None else {}
        hit = {"key": key, "title": record.get("title") or row.get("title") or "", "doi": record.get("doi") or row.get("doi") or "",
               "year": record.get("year"), "journal": record.get("journal") or "", "in_library": mine.get(key) is not None}
        batch = [{"op": "add", "paper": hit, "if_absent": True}]
        applied = boards.apply_ops(store, slug, batch, service.ctx(), by)
        if applied.changed:
            service.changed(slug, applied.rev, by)
            service.mirror(slug, applied.before or {}, applied.doc, by)

    return on_row


def scratch_job(request: Request, slug: str) -> tuple[jobs.Imports, Any, Any]:
    """What a job onto this scratch list runs with: (imports, make, on_row)."""
    scratch = get_scratch(request)
    imports = get_scratch_imports(request)
    make = importer_factory(request, target=scratch.target(), match=_match(request, scratch), imports=imports, catalogue=scratch.catalogue)
    return imports, make, remembering(request, _on_row(request, scratch, slug), slug)


@route(
    "POST /api/lists/{slug}/scratch", summary="Send papers to a scratch list",
    tag=TAG, status=202, errors=(400, 403, 404, 409, 410, 429),
    description="Imports each paper a URL, DOI or arXiv id names onto a scratch list: its details, its PDF where one "
    "can be had, and everything worked out from it (methods, code, datasets, figures, text), but into nobody's library. "
    "Papers you already have, or already on the scratch pad, are put on the list as they are. Whoever likes some "
    "imports them into their own library with POST /api/lists/<slug>/scratch/promote. "
    f"At most {MAX_URLS} at once. Runs in the background: GET /api/lists/<slug>/scratch says how it goes.",
    mcp="scratch_add",
)
def scratch_add(request: Request, body: ScratchAdd) -> ImportStatus:
    record = scratch_list(request, body.slug)
    if record.get("locked"):
        raise Refused(403, "this list is view-only: unlock it first")
    wanted = split_urls(body.text, body.urls)
    if not wanted:
        raise Refused(400, "send at least one URL, DOI or arXiv id")
    if len(wanted) > MAX_URLS:
        raise Refused(400, f"at most {MAX_URLS} at once")
    if any(len(u) > MAX_URL_LENGTH for u in wanted):
        raise Refused(400, f"a URL may be at most {MAX_URL_LENGTH} characters")
    slug = record["slug"]
    imports, make, on_row = scratch_job(request, slug)
    try:
        job = imports.add(job_key(request, slug), make, [("url", u) for u in wanted], on_row)
    except jobs.ImportRefused as error:
        raise refused(error) from None
    return status_of(request, job)


@route(
    "GET /api/lists/{slug}/scratch", summary="How sending papers to a scratch list is going",
    tag=TAG, errors=(404, 409, 410),
    description="Your import onto this scratch list: a row per URL, DOI or arXiv id sent, with its state. Rows are "
    "kept a day after the import ends.",
    mcp="scratch_status", read_only=True,
)
def scratch_status(request: Request, body: SlugPath) -> ImportStatus:
    record = scratch_list(request, body.slug)
    return status_of(request, get_scratch_imports(request).job(job_key(request, record["slug"])))


@route(
    "POST /api/lists/{slug}/scratch/retry", summary="Retry the papers that did not reach a scratch list",
    tag=TAG, status=202, errors=(404, 409, 410),
    description="Sends again the URLs whose rows ended as login (behind your library proxy's sign-in) or failed.",
    mcp_http="The scratch list's Retry button; an agent sends the papers again with scratch_add.",
)
def scratch_retry(request: Request, body: SlugPath) -> ImportStatus:
    record = scratch_list(request, body.slug)
    slug = record["slug"]
    imports, make, on_row = scratch_job(request, slug)
    job = imports.retry(job_key(request, slug), make, RETRY_STATES, on_row)
    return status_of(request, job)


def bare_dois(record: dict[str, Any], mine: Any, pad: Any) -> list[str]:
    """The DOIs of the list's papers that nobody holds here: not in the
    reader's library, and with no copy on the scratch pad. Such a row was put
    on the list by reference (ops add, an agent's edit), not sent to it. Only
    rows known by their DOI: a copy goes by its DOI, so it is the row's."""
    out: dict[str, str] = {}
    for row in (record.get("doc") or {}).get("items") or []:
        key = str(row.get("key") or "")
        doi = normalize_doi(row.get("doi") or "") or ""
        if not doi or doi.lower() != key.lower():
            continue
        if mine.match(doi, "")[0] is None and pad.match(doi, "")[0] is None:
            out.setdefault(doi.lower(), doi)
    return list(out.values())


@route(
    "POST /api/lists/{slug}/scratch/fill", summary="Fetch a scratch list's papers that have no copy here",
    tag=TAG, status=202, errors=(403, 404, 409, 410, 429),
    description="A paper put on a scratch list by reference (an edit, not POST /api/lists/<slug>/scratch) has no copy "
    "on the scratch pad, so no PDF and nothing worked out. This imports each such paper by its DOI, with its PDF where "
    "one can be had, onto the scratch pad. The rows stay as they are. Nothing happens when every paper has a copy. "
    f"At most {MAX_URLS} at once: call it again for the rest. GET /api/lists/<slug>/scratch says how it goes.",
    mcp="scratch_fill",
)
def scratch_fill(request: Request, body: SlugPath) -> ImportStatus:
    record = scratch_list(request, body.slug)
    if record.get("locked"):
        raise Refused(403, "this list is view-only: unlock it first")
    slug = record["slug"]
    scratch = get_scratch(request)
    imports = get_scratch_imports(request)
    running = imports.job(job_key(request, slug))
    if running is not None and running.running:
        raise Refused(409, "papers are still being fetched for this list: try again when that ends")
    scratch.sync()
    mine = get_catalogue(request)
    wanted = bare_dois(record, mine, scratch.catalogue)[:MAX_URLS]
    if not wanted:
        return status_of(request, running)
    service = get_service(request)
    by = actor_name(request)

    def match(doi: str, title: str) -> tuple[Any, str]:
        # By DOI only: a paper of the same title under another DOI (a
        # preprint) is not the one on the list.
        if not doi:
            return None, ""
        found, how = mine.match(doi, "")
        return (found, how) if found is not None else scratch.catalogue.match(doi, "")

    def on_row(row: dict[str, Any]) -> None:
        if row.get("state") not in LANDED:
            return
        scratch.sync()
        service.changed(slug, int(record.get("rev") or 0), by)

    make = importer_factory(request, target=scratch.target(), match=match, imports=imports, catalogue=scratch.catalogue)
    try:
        job = imports.add(job_key(request, slug), make, [("url", doi) for doi in wanted], remembering(request, on_row, slug))
    except jobs.ImportRefused as error:
        raise refused(error) from None
    return status_of(request, job)


@route(
    "POST /api/lists/{slug}/scratch/cancel", summary="Stop sending papers to a scratch list",
    tag=TAG, errors=(404, 409, 410),
    description="Stops after the paper under way; the ones still waiting are marked cancelled. What arrived stays.",
    mcp_http="The scratch list's Stop button.",
)
def scratch_cancel(request: Request, body: SlugPath) -> ImportStatus:
    record = scratch_list(request, body.slug)
    return status_of(request, get_scratch_imports(request).cancel(job_key(request, record["slug"])))


@route(
    "POST /api/lists/{slug}/scratch/promote", summary="Import papers from a scratch list into your library",
    tag=TAG, errors=(400, 403, 404, 409, 410),
    description="Imports the papers named (keys, or range by position) from a scratch list into your own library, "
    "with their PDFs and everything already worked out for them. Papers you already have are skipped. The rows stay "
    "on the scratch list, now in your library; removing a row afterwards no longer deletes anything of yours.",
    mcp="scratch_promote", destructive=True,
)
def scratch_promote(request: Request, body: Promote) -> PromoteReply:
    record = scratch_list(request, body.slug)
    if not body.keys and not body.range.strip():
        raise Refused(400, "name the papers to import: keys or range")
    items = (record.get("doc") or {}).get("items") or []
    pick: dict[str, Any] = {}
    if body.keys:
        pick["keys"] = body.keys
    if body.range.strip():
        pick["range"] = body.range
    try:
        chosen = [row["key"] for _, row in ops.pick_rows(list(enumerate(items, 1)), pick)]
    except ops.OpError as error:
        raise Refused(400, str(error)) from None
    if not chosen:
        raise Refused(400, "none of those papers are on this list")
    target = _target(request)
    results = get_scratch(request).promote(chosen, target, get_catalogue(request))
    imported = sum(1 for r in results if r["state"] == "imported")
    if imported:
        audit(request, KIND_ADMIN, "scratch papers imported", {"slug": record["slug"], "count": imported})
        get_service(request).changed(record["slug"], int(record.get("rev") or 0), actor_name(request))
    return PromoteReply(results=[PromoteResult(**r) for r in results], imported=imported)
