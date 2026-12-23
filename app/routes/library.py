"""The library's routes: the papers in Zotero, searched and paged; one paper;
its PDF; the userscripts' "do I have this" check; and the live stream that
says when the library moved.

Everything reads the in-memory catalogue (app/library/catalogue.py), so none
of it waits on Zotero. The handlers are plain functions, so they run in a
worker thread: a full-text query reads the index file.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Any, Literal

from msgspec import Meta
from starlette.requests import Request
from starlette.responses import FileResponse, Response

from app.apidocs import QUERY, Reply, route
from app.apidocs import Request as RequestType
from app.core import sse
from app.boards import store as boards
from app.library.catalogue import Catalogue, Paper, SearchResult, public, sort_papers
from app.library.scratch import is_scratch
from app.routes.helpers import PAGE_LIMIT_MESSAGE, PAGE_MAX, PAGE_OFFSET_MESSAGE, Paged, Refused, error, get_config, get_store
from app import worlds

MAX_EXISTS_QUERIES = 5000
PAGE_DEFAULT = 50
TAG = "Library"


def library_for(request: Request) -> Any:
    """The library this request reads: its user's own (the Account screen),
    else the server's. See app/library/registry.py."""
    libraries = worlds.of(request).libraries
    if libraries is None:
        return worlds.of(request).library
    actor = getattr(request.state, "actor", None)
    service = libraries.for_user(actor.user if actor is not None else None)
    # app.state.library is the server's library (tests point it elsewhere).
    return worlds.of(request).library if service is libraries.server else service


def get_catalogue(request: Request) -> Catalogue:
    return library_for(request).catalogue


def find_paper(request: Request, spec: str) -> tuple[Paper | None, Any]:
    """A paper by key (or DOI, see Catalogue.find), and the library it was
    found in: the user's own first, then the server's -- a shared list can
    hold a paper the user's library does not -- if they may read the server's
    (library.users_read_server). Never another user's library."""
    own = library_for(request)
    paper = own.catalogue.find(spec)
    if paper is not None:
        return paper, own
    server = worlds.of(request).library
    libraries = worlds.of(request).libraries
    actor = getattr(request.state, "actor", None)
    allowed = libraries is None or libraries.may_read_server(actor.user if actor is not None else None)
    if server is not own and allowed:
        paper = server.catalogue.find(spec)
        if paper is not None:
            return paper, server
    return None, None


def scratch_catalogue(request: Request) -> Catalogue | None:
    """The scratch lists' papers (app/library/scratch.py), if the server has a store of them."""
    scratch = worlds.of(request).scratch
    return scratch.catalogue if scratch is not None else None


def _by_name(catalogue: Catalogue) -> dict[str, str]:
    """Each paper's key by its key and its DOI, in lowercase: a list's row may
    write either in another case."""
    out: dict[str, str] = {}
    for paper in catalogue.all():
        doi = str(paper.record.get("doi") or "").lower()
        if doi:
            out.setdefault(doi, paper.key)
        out[paper.key.lower()] = paper.key
    return out


@dataclass
class OnList:
    """A list's papers that can be read: mine, in the reader's library; pad,
    only on the scratch pad (a scratch list's). Its staging shelf is left out."""

    mine: set[str] = field(default_factory=set)
    pad: set[str] = field(default_factory=set)


def _on_list(record: dict[str, Any], mine: dict[str, str], pad: dict[str, str]) -> OnList:
    out = OnList()
    for row in (record.get("doc") or {}).get("items") or []:
        names = [name for name in (str(row.get("key") or "").lower(), str(row.get("doi") or "").lower()) if name]
        found = next((mine[name] for name in names if name in mine), None)
        if found is not None:
            out.mine.add(found)
        elif is_scratch(record):
            found = next((pad[name] for name in names if name in pad), None)
            if found is not None:
                out.pad.add(found)
    return out


def papers_on(request: Request, slug: str) -> OnList | None:
    """The papers of the list `on` names, or None for the whole library.
    Refused: 404 for no such list, 410 for a deleted one."""
    if slug in ("", "library"):
        return None
    try:
        record = boards.find_board(get_store(request), slug)
    except boards.BoardError as refusal:
        raise Refused(refusal.status, str(refusal), **refusal.extra) from None
    pad = scratch_catalogue(request) if is_scratch(record) else None
    return _on_list(record, _by_name(get_catalogue(request)), _by_name(pad) if pad is not None else {})


def _search(request: Request, text: str, mode: str, on: OnList | None) -> SearchResult:
    """The library, or one list's papers, searched. A scratch list's come from
    two catalogues: near matches from one are dropped when the other has
    exact ones, as they would be in one."""
    result = get_catalogue(request).search(text, mode=mode, within=on.mine if on is not None else None)
    pad = scratch_catalogue(request) if on is not None and on.pad else None
    if on is None or pad is None:
        return result
    other = pad.search(text, mode=mode, within=on.pad)
    if not other.rows or (result.rows and other.fuzzy and not result.fuzzy):
        return result
    if not result.rows or (result.fuzzy and not other.fuzzy):
        return other
    return SearchResult(rows=result.rows + other.rows, fuzzy=result.fuzzy, scores={**other.scores, **result.scores})


def _marked(paper: Paper, on: OnList | None) -> dict[str, Any]:
    return {**public(paper), **({"scratch": True} if on is not None and paper.key in on.pad else {})}


On = Annotated[str, QUERY, Meta(description=(
    "A list's slug: only the papers on it (not its staging shelf). A scratch list's papers are found too, marked "
    "scratch, though they are not in your library. Empty: the whole library."
))]
Limit = Annotated[int, QUERY, Meta(ge=1, le=PAGE_MAX, description="Papers to return. Default 50.", extra={"error": PAGE_LIMIT_MESSAGE})]
Offset = Annotated[int, QUERY, Meta(ge=0, description="Papers to skip: the next value of the previous page.", extra={"error": PAGE_OFFSET_MESSAGE})]


class LibraryStatus(Reply):
    """How far the catalogue has got reading Zotero."""

    ready: bool
    papers: int
    with_text: int
    text_pending: int
    error: str
    rev: int


def status_body(catalogue: Catalogue) -> LibraryStatus:
    status = catalogue.status
    return LibraryStatus(
        ready=status.ready,
        papers=status.papers,
        with_text=status.with_text,
        text_pending=status.text_pending,
        error=status.error,
        rev=catalogue.rev,
    )


class SearchPapers(RequestType):
    q: Annotated[str, QUERY, Meta(description="The search. Empty lists every paper. Read up to 500 characters.")] = ""
    mode: Annotated[Literal["text", "title"], QUERY, Meta(
        description='"text" (default): boolean full-text search. "title": a half-remembered title, typos and all, or a DOI.',
        extra={"error": "mode must be text or title"},
    )] = "text"
    sort: Annotated[Literal["relevance", "added", "year", "title", "journal", "authors"], QUERY, Meta(
        description="Default relevance. authors orders by the first author.",
        extra={"error": "sort must be one of: relevance, added, year, title, journal, authors"},
    )] = "relevance"
    dir: Annotated[Literal["asc", "desc"], QUERY, Meta(description="Default desc.", extra={"error": "dir must be asc or desc"})] = "desc"
    has: Annotated[str, QUERY, Meta(description=(
        'Only papers with: "code" (code links found), "data" (dataset links or names), "no_text" (no PDF text), '
        '"no_openalex" (OpenAlex has no record, or the lookup failed). Several, comma-separated, must all hold.'
    ))] = ""
    on: On = ""
    limit: Limit = PAGE_DEFAULT
    offset: Offset = 0


HAS = ("code", "data", "no_text", "no_openalex")


class SearchReply(Paged):
    papers: Annotated[list[dict[str, Any]], Meta(description=(
        "Each paper as the library has it, with score (its relevance, or null) and content (what is ready of it, as "
        "content_badges gives it; null before its first stage is queued)."
    ))]
    fuzzy: Annotated[bool, Meta(description="Whether the matches are near ones, not exact.")]
    status: LibraryStatus


@route(
    "GET /api/papers", summary="Search the library",
    tag=TAG, errors=(404, 410),
    description=(
        "Search the papers in the Zotero library, a page at a time. mode \"text\" (default) is boolean full-text "
        "search over title, authors, abstract and the PDF's text: words are ANDed, OR between alternatives, -word or "
        "NOT word excludes, \"a phrase\" is literal. mode \"title\" finds a half-remembered title, typos and all, or a "
        "pasted DOI. on searches one list instead."
    ),
    mcp_note="Each paper's key is what list_ops' add takes.",
    mcp="search_library", read_only=True,
)
def list_papers(request: Request, body: SearchPapers) -> SearchReply:
    catalogue = get_catalogue(request)
    on = papers_on(request, body.on)
    result = _search(request, body.q[:500], body.mode, on)
    rows = result.rows
    content = worlds.of(request).content
    for want in [w.strip() for w in body.has.split(",") if w.strip()]:
        if want not in HAS:
            raise Refused(400, "has must name: " + ", ".join(HAS))
        if want == "no_text":
            rows = [p for p in rows if not p.has_text]
        else:
            keys = content.keys_with(want)
            rows = [p for p in rows if p.key in keys]
    rows = sort_papers(rows, body.sort, body.dir == "desc", result.scores)
    total = len(rows)
    page = rows[body.offset : body.offset + body.limit]
    end = body.offset + len(page)
    found = content.badges([paper.key for paper in page])
    return SearchReply(
        papers=[{**_marked(paper, on), "score": result.scores.get(paper.key), "content": found.get(paper.key)} for paper in page],
        next=end if end < total else None,
        total=total,
        fuzzy=result.fuzzy,
        status=status_body(catalogue),
    )


class RecentPapers(RequestType):
    days: Annotated[int, QUERY, Meta(ge=0, le=3650, description="How far back, in days. 0 (default): every paper, newest first.", extra={"error": "days must be 0-3650"})] = 0
    not_on: Annotated[str, QUERY, Meta(description="A list's slug: leave out the papers already on it.")] = ""
    on: On = ""
    limit: Limit = PAGE_DEFAULT
    offset: Offset = 0


class PapersReply(Paged):
    papers: Annotated[list[dict[str, Any]], Meta(description=(
        "Each paper as the library has it, with content (what is ready of it, as content_badges gives it; null "
        "before its first stage is queued)."
    ))]
    on_list: Annotated[int, Meta(description="How many papers not_on's list already holds (0 without not_on).")] = 0


@route(
    "GET /api/papers/recent", summary="Papers added lately",
    tag=TAG, errors=(404, 410),
    description=(
        "Papers in order of when they were added to Zotero, newest first (only the last days, if days is set), leaving "
        "out those already on the list not_on names: \"what did I save lately that isn't on this list yet?\". Page "
        "through with offset and next. Read from the live catalogue, so a paper saved seconds ago is there."
    ),
    mcp="recent_papers", read_only=True,
)
def recent_papers(request: Request, body: RecentPapers) -> PapersReply:
    have: set[str] = set()
    if body.not_on:
        record = boards.get_board(get_store(request), body.not_on)
        if record is None:
            raise Refused(404, "no such list")
        have = {row["key"] for row in (record["doc"].get("items") or [])}
    since = (datetime.now(timezone.utc) - timedelta(days=body.days)).strftime("%Y-%m-%d %H:%M:%S") if body.days else ""
    on = papers_on(request, body.on)
    papers = _search(request, "", "text", on).rows
    rows = [p for p in papers if (p.record.get("date_added") or "") >= since and p.key not in have]
    rows.sort(key=lambda p: p.record.get("date_added") or "", reverse=True)
    page = rows[body.offset : body.offset + body.limit]
    end = body.offset + len(page)
    found = worlds.of(request).content.badges([p.key for p in page])
    return PapersReply(
        papers=[{**_marked(p, on), "content": found.get(p.key)} for p in page],
        next=end if end < len(rows) else None, total=len(rows), on_list=len(have),
    )


class SearchLists(RequestType):
    pass


class SearchListsReply(Reply):
    lists: Annotated[list[dict[str, Any]], Meta(description=(
        'Each list as {slug, name, kind, count}: kind is "list" or "scratch", count the papers a search of it covers. '
        "The main list first, the scratch lists last."
    ))]


@route(
    "GET /api/papers/lists", summary="The lists a search can cover",
    tag=TAG,
    description=(
        "Every list GET /api/papers and GET /api/papers/recent take as on, with how many of its papers you can find "
        "and cite there. The citation add-ins fill their \"Search in\" menu from it."
    ),
    mcp_http="For the add-ins' menu; list_lists has the lists.",
)
def search_lists(request: Request, body: SearchLists) -> SearchListsReply:
    pad = scratch_catalogue(request)
    mine_by, pad_by = _by_name(get_catalogue(request)), _by_name(pad) if pad is not None else {}
    out = []
    store = get_store(request)
    for row in boards.list_boards(store):
        record = boards.get_board(store, row["slug"])
        if record is None:
            continue
        on = _on_list(record, mine_by, pad_by)
        out.append({"slug": row["slug"], "name": row["name"], "kind": row["kind"], "count": len(on.mine) + len(on.pad)})
    out.sort(key=lambda row: row["kind"] == "scratch")
    return SearchListsReply(lists=out)


@route(
    "GET /api/library/status", summary="How the library is doing",
    tag=TAG,
    description="Whether the catalogue has read Zotero yet, how many papers it holds, how many have their text indexed, and any error.",
    mcp="library_status", read_only=True,
)
def library_status(request: Request) -> LibraryStatus:
    return status_body(get_catalogue(request))


class PaperKey(RequestType):
    key: Annotated[str, QUERY, Meta(description="The paper's Zotero key, from search_library.")] = ""


class PaperReply(Reply):
    paper: dict[str, Any]


@route(
    "GET /api/paper", summary="One paper",
    tag=TAG, errors=(404,),
    description="One paper in full: everything the library knows of it. A paper only on a scratch list is found too.",
    mcp="get_paper", read_only=True,
)
def get_paper(request: Request, body: PaperKey) -> PaperReply:
    paper, _ = find_paper(request, body.key)
    if paper is None:
        # A paper cited from a scratch list, when its citation is edited.
        pad = scratch_catalogue(request)
        paper = pad.find(body.key) if pad is not None else None
    if paper is None:
        raise Refused(404, "no such paper in the library")
    return PaperReply(paper=public(paper, full=True))


@route(
    "GET /api/paper/pdf", summary="A paper's PDF",
    tag=TAG, errors=(404,), reply_type="application/pdf",
    description="The paper's first PDF that is on disk, to open in the browser.",
    mcp_http="The file itself, for a browser to show.",
)
def get_pdf(request: Request, body: PaperKey) -> Response:
    """Only a path Zotero recorded for that paper is ever served, never one
    the request names."""
    paper, found_in = find_paper(request, body.key)
    if paper is None:
        raise Refused(404, "no such paper in the library")
    library = found_in.catalogue.library
    for name in paper.record.get("pdfs") or []:
        # A remote library's file is fetched the first time it is opened.
        path = library.ensure_pdf(name)
        if path is not None:
            # inline, so the browser's own viewer opens it.
            return FileResponse(path, media_type="application/pdf", content_disposition_type="inline", filename=path.name)
    raise Refused(404, "this paper has no PDF on disk")


class ExistsRequest(RequestType):
    queries: Annotated[list[dict[str, Any]], Meta(
        description='The papers to look for: {"id", "title", "doi"} each. At most 5000.',
        extra={"error": 'send {"queries": [{"id": ..., "title": ..., "doi": ...}]}'},
    )]


class ExistsReply(Reply):
    results: Annotated[list[dict[str, Any]], Meta(description='{"id", "exists", "title", "doi"} for each query, in order.')]


@route(
    "POST /api/exists", summary="Which of these papers are in the library",
    tag=TAG,
    description=(
        "The userscripts' question: which of these papers is in the library. A DOI settles it; a title is matched "
        "only without one. Called with an API key (Authorization: Bearer), so it needs no csrf_token; a browser "
        "session sends one like any other POST."
    ),
    mcp="papers_exist", read_only=True,
)
def post_exists(request: Request, body: ExistsRequest) -> ExistsReply:
    if len(body.queries) > MAX_EXISTS_QUERIES:
        raise Refused(400, f"at most {MAX_EXISTS_QUERIES} queries at once")
    catalogue = get_catalogue(request)
    rows = []
    for query in body.queries:
        doi = str(query.get("doi") or "")[:400]
        title = str(query.get("title") or "")[:1000]
        rows.append({"id": query.get("id"), "exists": catalogue.exists(doi, title), "title": query.get("title"), "doi": query.get("doi")})
    return ExistsReply(results=rows)


class VersionReply(Reply):
    version: Annotated[str, Meta(description="Changes whenever the library does.")]
    papers: int


@route(
    "GET /api/version", summary="The library's version token",
    tag=TAG,
    description="A token that changes whenever the library does, so a userscript can poll cheaply and re-ask only then.",
    mcp="library_version", read_only=True,
)
def get_version(request: Request) -> VersionReply:
    catalogue = get_catalogue(request)
    return VersionReply(version=catalogue.version(), papers=catalogue.status.papers)


class LinksReply(Reply):
    proxy_url: Annotated[str, Meta(description="library.proxy_url: the prefix a paper's publisher link goes through. Empty for none.")]


@route(
    "GET /api/library/links", summary="What a paper's links need",
    tag=TAG,
    description="What the page needs to build a paper's links.",
    mcp_http="Settings for drawing the page's links, not something an agent acts on.",
)
def get_config_links(request: Request) -> LinksReply:
    return LinksReply(proxy_url=get_config(request).library.proxy_url)


@route(
    "GET /api/library/stream", summary="When the library moves",
    tag=TAG, reply_type="text/event-stream",
    description=(
        "Server-sent events: \"changed\" when papers were added, changed or removed, \"progress\" while full text "
        "is being indexed. The page fetches what it shows again."
    ),
    mcp_http="A live event stream for the page; library_version is the polling equivalent.",
)
async def stream_library(request: Request) -> Response:
    if request.method == "HEAD":
        return Response(headers=sse.HEADERS)
    from app.routes.streams import still_signed_in, stream_owner, stream_refused

    refused = stream_refused(request)
    if refused is not None:
        return refused
    from starlette.concurrency import run_in_threadpool

    hub: sse.Hub = (await run_in_threadpool(library_for, request)).hub
    client = hub.join(stream_owner(request))
    if client is None:
        return error(503, "too many live streams")
    allowed = still_signed_in(request)
    return sse.EventStream(hub, client, allowed, opening=(sse.retry(sse.RETRY_MS),))


# -- the trash ---------------------------------------------------------------

MAX_TRASH_KEYS = 5000


def _trash_service(request: Request, write: bool = False) -> Any:
    """The library whose trash this request reads, and may change: a user
    changes their own library's, only an admin the server's."""
    from app.core.security import actor_from

    service = library_for(request)
    if write:
        actor = actor_from(request)
        own = service is not worlds.of(request).library
        if not own and (actor is None or not actor.is_admin):
            raise Refused(403, "only admins delete papers from the server's library")
        if getattr(service, "store", None) is None or getattr(service, "source_id", "") == "none":
            raise Refused(409, "this library has no trash")
    return service


def _trash_moved(request: Request) -> None:
    boards = worlds.of(request).boards
    if boards is not None:
        boards.library_stale()


class TrashItem(Reply, kw_only=True):
    key: str
    title: str
    year: Any = None
    journal: str = ""
    doi: str = ""
    authors: list[str] = []
    deleted_at: Annotated[str, Meta(description="When it went into the trash (ISO 8601, UTC).")] = ""
    deleted_by: str = ""


class TrashReply(Reply):
    papers: Annotated[list[TrashItem], Meta(description="What the trash holds, newest deleted first.")]
    total: int


@route(
    "GET /api/library/trash", summary="Papers in the trash",
    tag=TAG,
    description=(
        "The papers deleted from the library and not yet emptied out of the trash. They are hidden from the "
        "library, search and the add-ins until put back."
    ),
    mcp="library_trash", read_only=True,
)
def list_trash(request: Request) -> TrashReply:
    service = _trash_service(request)
    rows = service.trash_list() if hasattr(service, "trash_list") else []
    fields = TrashItem.__struct_fields__
    return TrashReply(papers=[TrashItem(**{k: v for k, v in row.items() if k in fields}) for row in rows], total=len(rows))


class TrashKeys(RequestType):
    keys: Annotated[list[str], Meta(description="The papers' keys, as search_library gives them.", max_length=MAX_TRASH_KEYS)] = []


class TrashEmpty(RequestType):
    keys: Annotated[list[str], Meta(description="The papers to empty out. Empty: the whole trash.", max_length=MAX_TRASH_KEYS)] = []


class TrashChanged(Reply):
    keys: Annotated[list[str], Meta(description="The papers that moved: the others were already where asked.")]
    total: Annotated[int, Meta(description="How many papers the trash holds now.")]


def _trash_reply(service: Any, keys: list[str]) -> TrashChanged:
    return TrashChanged(keys=keys, total=len(service.trash_list()))


@route(
    "POST /api/library/trash", summary="Delete papers to the trash",
    tag=TAG, errors=(403, 409),
    description=(
        "Into the trash: hidden from the library, search and the add-ins, and put back with "
        "/api/library/trash/restore until the trash is emptied. Nothing is written to Zotero or a ZoteroWebDAV server."
    ),
    mcp_http="Which papers a library keeps is a person's decision.",
)
def trash_papers(request: Request, body: TrashKeys) -> TrashChanged:
    from app.routes.boards import actor_name

    service = _trash_service(request, write=True)
    done = service.trash_papers([str(key) for key in body.keys], actor_name(request))
    _trash_moved(request)
    return _trash_reply(service, done)


@route(
    "POST /api/library/trash/restore", summary="Put papers back from the trash",
    tag=TAG, errors=(403, 409),
    description="Out of the trash and back in the library, as they were.",
    mcp_http="Which papers a library keeps is a person's decision.",
)
def restore_papers(request: Request, body: TrashKeys) -> TrashChanged:
    service = _trash_service(request, write=True)
    done = service.restore_papers([str(key) for key in body.keys])
    _trash_moved(request)
    return _trash_reply(service, done)


@route(
    "POST /api/library/trash/empty", summary="Empty the trash",
    tag=TAG, errors=(403, 409),
    description=(
        "Out of the trash for good: the papers named, or every paper in it. They stay hidden and cannot be put "
        "back (saving one to the library again brings it back). Only a library this server keeps deletes them "
        "for real; Zotero and ZoteroWebDAV libraries are left as they are."
    ),
    mcp_http="Deleting papers for good is a person's decision.",
)
def empty_trash(request: Request, body: TrashEmpty) -> TrashChanged:
    service = _trash_service(request, write=True)
    done = service.empty_trash([str(key) for key in body.keys] if body.keys else None)
    _trash_moved(request)
    return _trash_reply(service, done)


# -- merging papers saved twice ----------------------------------------------

MAX_MERGE_KEYS = 50


class MergeKeys(RequestType):
    keys: Annotated[list[str], Meta(description="The papers to merge into one, as search_library gives their keys: at least two.",
                                    max_length=MAX_MERGE_KEYS)] = []
    keep: Annotated[str, Meta(description="The paper to keep. Empty: the one with a DOI, a PDF and authors, else the first added.")] = ""


class MergeReply(Reply):
    kept: Annotated[str, Meta(description="The paper kept.")]
    merged: Annotated[list[str], Meta(description="The papers merged into it, now in the trash.")]
    moved: Annotated[int, Meta(description="How many attachments and notes moved to the kept paper.")]
    lists: Annotated[int, Meta(description="How many lists had a merged paper's row turned into the kept paper's.")]


@route(
    "POST /api/library/merge", summary="Merge papers saved twice",
    tag=TAG, errors=(400, 403, 404, 409, 424),
    description=(
        "One paper out of several copies: the others' attachments (their PDFs too) and notes move under the one "
        "kept, its empty fields are filled from them, their tags and collections are added to it, and their rows "
        "on every list become its row. The others go to the trash, where they can be put back; their attachments "
        "stay with the kept paper."
    ),
    mcp_http="Which papers a library keeps is a person's decision.",
)
def merge_papers(request: Request, body: MergeKeys) -> MergeReply:
    from app.core.security import actor_from
    from app.library import ingest, merge
    from app.routes.boards import actor_name

    service = _trash_service(request, write=True)
    cfg, actor = get_config(request), actor_from(request)
    libraries = worlds.of(request).libraries
    if libraries is None or actor is None:
        raise Refused(409, "this server has no library registry")
    try:
        target = ingest.target_for(libraries, actor.user, actor.is_admin, get_store(request).root, cfg.library.source)
    except ingest.IngestError as refused:
        raise Refused(refused.status, str(refused)) from None
    if target.kind == "own" and target.service is not service:
        raise Refused(409, "papers are merged in the library you are reading: your own, else the server's")
    try:
        done = merge.merge(service, target, [str(key) for key in body.keys], str(body.keep or ""),
                           worlds.of(request).boards, actor_name(request))
    except merge.MergeError as refused:
        raise Refused(refused.status, str(refused)) from None
    except ingest.IngestError as refused:
        raise Refused(refused.status, str(refused)) from None
    _trash_moved(request)
    return MergeReply(**done)
