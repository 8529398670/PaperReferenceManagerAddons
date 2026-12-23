"""The lists' routes. A list changes only through POST .../ops, a batch of
named operations applied atomically (app/boards/ops.py has every op and its
parameters; GET /api/lists/schema lists them). The page, a script and an MCP
agent all speak the same ops, so there is one set of rules.

Creating, restoring and locking whole lists has no MCP tool: an agent edits
lists, it does not decide which exist or which may change.
"""
from __future__ import annotations

import base64
import binascii
import io
import re
import zipfile
from typing import Annotated, Any, Callable, ClassVar, Literal

import msgspec
from msgspec import Meta
from starlette.requests import Request
from starlette.responses import Response

from app.apidocs import PATH, QUERY, Reply, route
from app.apidocs import Request as RequestType
from app.boards import adopt, board, cite, gsheet, ops, refparse
from app.boards import store as boards
from app.boards.service import LIBRARY, BoardService
from app.routes.library import get_catalogue, scratch_catalogue
from app.core import sse
from app.core.logs import KIND_ADMIN
from app.core.security import actor_from
from app.mcp.registry import Call
from app.models import to_iso, utc_now
from app.routes.helpers import Page, Paged, Refused, cut_page, error, get_config, get_store
from app.routes.logs import audit
from app import worlds

TAG = "Lists"


def get_service(request: Request) -> BoardService:
    return worlds.of(request).boards


def actor_name(request: Request) -> str:
    actor = actor_from(request)
    if actor is None:
        return ""
    return actor.user.display_name + (" (API key)" if actor.via_api_key else "")


def board_refused(refusal: boards.BoardError) -> Refused:
    return Refused(refusal.status, str(refusal), **refusal.extra)


Slug = Annotated[str, PATH, Meta(description='The list\'s slug, from GET /api/lists (the main list is "main"; "library" is every paper in Zotero, read-only).')]


class SlugPath(RequestType):
    slug: Slug


class ListsReply(Paged):
    lists: list[dict[str, Any]]
    new_list: Annotated[dict[str, Any], Meta(description="What a new list starts with: its columns ({id, label}), so an import can be planned against it.")] = {}


@route(
    "GET /api/lists", summary="List the lists",
    tag=TAG,
    description="Every curated list, the main one first: slug, name, rev (its version number), how many papers it holds, and whether it is view-only.",
    mcp="list_lists", read_only=True,
)
def list_lists(request: Request, body: Page) -> ListsReply:
    page = cut_page(boards.list_boards(get_store(request)), body)
    blank = board.default_doc()
    return ListsReply(lists=page.pop("rows"), new_list={"columns": blank["columns"]}, **page)


class CreateList(RequestType):
    name: Annotated[str, Meta(description="The new list's name.", extra={"error": "name must be text"})]
    from_: Annotated[str, Meta(description="Copy this list (its slug) instead of starting empty.")] = msgspec.field(default="", name="from")
    keys: Annotated[list[str] | None, Meta(description="With from: copy only these rows (keys), and only the tags they use.", extra={"error": "keys must be a list of row keys"})] = None
    ops: Annotated[list[dict[str, Any]] | None, Meta(description="Start the new list with these ops (as POST /api/lists/<slug>/ops takes them), e.g. a CSV import. Checked first: when one fails nothing is made and the answer names it. Not with from.", extra={"error": "ops must be a list of ops"})] = None
    kind: Annotated[Literal["list", "scratch"], Meta(description='"scratch" makes a scratch pad: papers sent to it (POST /api/lists/<slug>/scratch) are imported and worked out in full, but join nobody\'s library until imported (POST /api/lists/<slug>/scratch/promote). Not with from or ops.', extra={"error": "kind must be \"list\" or \"scratch\""})] = "list"


class ListReply(Reply):
    list: dict[str, Any]


@route(
    "POST /api/lists", summary="Make a new list",
    tag=TAG, errors=(404, 410),
    description="A new list: empty, a full copy of the list `from` names, a copy of only the rows `keys` names, or one started with `ops` (an import).",
    mcp_http="An agent edits lists; which lists exist is a person's decision.",
)
def create_list(request: Request, body: CreateList) -> ListReply:
    name = actor_name(request)
    store = get_store(request)
    try:
        doc = None
        source = ""
        if body.from_:
            original = get_service(request).find(body.from_, get_catalogue(request))
            source = original["slug"]
            doc = boards.copy_doc(original["doc"], body.keys)
            if body.ops is not None:
                raise boards.BoardError("ops can't be used with from: copy the list, then change it")
        elif body.keys is not None:
            raise boards.BoardError("keys needs from: the list to copy them from")
        if body.kind == "scratch" and (body.from_ or body.ops):
            raise boards.BoardError("a scratch list starts empty: send papers to it instead")
        if body.ops:
            # Tried on an empty list first, so a bad op makes nothing.
            try:
                ops.apply_ops(board.default_doc(), get_service(request).ctx(), body.ops)
            except ops.OpFailure as failure:
                raise boards.BoardError(failure.msg, 400, index=failure.index, op=failure.op) from None
        record = boards.create_board(store, body.name, name, doc=doc, copied_from=source, kind="scratch" if body.kind == "scratch" else "")
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    audit(request, KIND_ADMIN, "list created", {"slug": record["slug"], "name": record["name"], "from": source, "kind": body.kind})
    get_service(request).changed(record["slug"], record["rev"], name)
    if body.ops:
        # Run as a change of its own, so the list's history shows the import.
        try:
            run_ops(get_service(request), record["slug"], body.ops, name, None, False, get_catalogue(request))
        except boards.BoardError as refusal:
            boards.delete_board(store, record["slug"], name)
            get_service(request).changed(record["slug"], record["rev"], name, deleted=True)
            raise board_refused(refusal) from None
        record = boards.get_board(store, record["slug"]) or record
    return ListReply(list=boards.summary(record))


class DeletedReply(Reply):
    lists: list[dict[str, Any]]
    days: Annotated[int, Meta(description="How long a deleted list can be put back.")]


@route(
    "GET /api/lists/deleted", summary="Deleted lists",
    tag=TAG,
    description="The lists in the trash, most recently deleted first. Each can be put back for 30 days.",
    mcp_http="Which lists exist is a person's decision.",
)
def deleted_lists(request: Request) -> DeletedReply:
    return DeletedReply(lists=boards.deleted_boards(get_store(request)), days=boards.PURGE_DAYS)


# -- every list at once: a .zip of CSVs out, and read back in ---------------------

MAX_ZIP = 20 * 1024 * 1024
MAX_ZIP_FILES = 200
_UNSAFE_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def zip_name(name: str, taken: set[str]) -> str:
    """A list's name as a file name in the .zip: what the import names it
    after. Two lists of one name get (2), (3)."""
    base = _UNSAFE_NAME.sub(" ", name).strip(" .") or "list"
    candidate, n = base, 1
    while candidate.lower() in taken:
        n += 1
        candidate = f"{base} ({n})"
    taken.add(candidate.lower())
    return candidate + ".csv"


@route(
    "GET /api/lists/export.zip", summary="Every list as CSVs",
    tag=TAG, reply_type="application/zip",
    description="Every list (not the Library, not the trash) as one CSV each, as Export CSV makes them, in a .zip. Each file is named after its list, so the import names the new lists the same.",
    mcp_http="A file to download; list_rows gives the same rows as data.",
)
def export_zip(request: Request) -> Response:
    service = get_service(request)
    style = get_config(request).library.cite_style
    buffer = io.BytesIO()
    taken: set[str] = set()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for row in boards.list_boards(get_store(request)):
            record = boards.get_board(service.store, row["slug"])
            if record is None:
                continue
            archive.writestr(zip_name(record["name"], taken), export_csv(service, record, style, None, get_catalogue(request)))
    stamp = to_iso(utc_now())[:10]
    return Response(buffer.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="lists-{stamp}.zip"'})


class UnzipBody(RequestType):
    file: Annotated[str, Meta(description="A .zip of CSVs (Export all makes one), base64. At most 20 MB.", extra={"error": "file must be text"})]


class UnzipReply(Reply):
    files: Annotated[list[dict[str, str]], Meta(description="Each .csv in it, in order: {name, text}. Folders and other files are skipped.")]


@route(
    "POST /api/lists/unzip", summary="Read a .zip of list CSVs",
    tag=TAG,
    description="The CSVs in a .zip, as text, for the page's import: it plans each one as a new list, as it does a single CSV. Nothing is changed.",
    mcp_http="It reads a file for the page's import dialog; POST /api/lists makes the lists.",
)
def unzip_lists(request: Request, body: UnzipBody) -> UnzipReply:
    try:
        data = base64.b64decode(body.file, validate=True)
    except (binascii.Error, ValueError):
        raise Refused(400, "file must be base64") from None
    if len(data) > MAX_ZIP:
        raise Refused(400, "that .zip is over 20 MB")
    files: list[dict[str, str]] = []
    total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in archive.infolist():
                leaf = info.filename.rsplit("/", 1)[-1]
                if info.is_dir() or not leaf.lower().endswith(".csv") or leaf.startswith(("._", ".")):
                    continue
                total += info.file_size
                if total > 5 * MAX_ZIP or len(files) >= MAX_ZIP_FILES:
                    raise Refused(400, f"that .zip holds too much: at most {MAX_ZIP_FILES} CSVs and 100 MB")
                text = archive.read(info).decode("utf-8-sig", errors="replace")
                files.append({"name": leaf, "text": text})
    except zipfile.BadZipFile:
        raise Refused(400, "that file is not a .zip") from None
    if not files:
        raise Refused(400, "there are no .csv files in that .zip")
    return UnzipReply(files=files)


class RenameBody(RequestType):
    slug: Slug
    name: Annotated[str, Meta(description="The new name. The slug follows it; the old one keeps working as a link.", extra={"error": "name must be text"})]


@route(
    "POST /api/lists/{slug}/rename", summary="Rename a list",
    tag=TAG, errors=(404, 410),
    description="A new name, and the slug it makes (the old slug still answers, for links sent before). The main list keeps its slug.",
    mcp_http="Which lists exist, and what they are called, is a person's decision.",
)
def rename_list(request: Request, body: RenameBody) -> ListReply:
    service = get_service(request)
    name = actor_name(request)
    try:
        slug = boards.find_board(service.store, body.slug)["slug"]
        record = boards.rename_board(service.store, slug, body.name, name)
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    audit(request, KIND_ADMIN, "list renamed", {"slug": slug, "to": record["slug"], "name": record["name"]})
    service.changed(record["slug"], record["rev"], name, renamed_from=slug if slug != record["slug"] else None)
    return ListReply(list=boards.summary(record))


@route(
    "POST /api/lists/{slug}/delete", summary="Delete a list",
    tag=TAG, errors=(404, 410),
    description="Into the trash: off the picker and its link, its versions kept. It can be put back for 30 days. The main list cannot be deleted.",
    mcp_http="Which lists exist is a person's decision.",
)
def delete_list(request: Request, body: SlugPath) -> ListReply:
    service = get_service(request)
    name = actor_name(request)
    try:
        record = boards.delete_board(service.store, body.slug, name)
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    audit(request, KIND_ADMIN, "list deleted", {"slug": record["slug"], "name": record.get("name")})
    service.changed(record["slug"], record["rev"], name, deleted=True)
    return ListReply(list=boards.summary(record))


@route(
    "POST /api/lists/{slug}/undelete", summary="Put a deleted list back",
    tag=TAG, errors=(404,),
    description="Out of the trash, at the slug it had.",
    mcp_http="Which lists exist is a person's decision.",
)
def undelete_list(request: Request, body: SlugPath) -> ListReply:
    service = get_service(request)
    name = actor_name(request)
    try:
        record = boards.undelete_board(service.store, body.slug, name)
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    audit(request, KIND_ADMIN, "list put back", {"slug": record["slug"], "name": record.get("name")})
    service.changed(record["slug"], record["rev"], name)
    return ListReply(list=boards.summary(record))


@route(
    "GET /api/lists/{slug}", summary="Read a list",
    tag=TAG, errors=(404, 410),
    description=(
        "One list in full (a slug it was renamed away from answers the list as it is now): its document (rows in order, each with key, title, year, tags and cells; columns; the "
        "tag vocabulary with colours), its rev, and what the library knows of each row."
    ),
    mcp="get_list", read_only=True,
)
def get_list(request: Request, body: SlugPath) -> ListReply:
    service = get_service(request)
    try:
        record = service.find(body.slug, get_catalogue(request))
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    return ListReply(list=service.view(record, get_catalogue(request)))


def run_ops(service: BoardService, slug: str, batch: Any, user_name: str, if_rev: int | None, dry_run: bool, catalogue: Any = None) -> dict[str, Any]:
    """Raises BoardError."""
    if slug == LIBRARY:
        raise boards.BoardError("the Library is read-only: add its papers to a list instead", 403)
    slug = boards.find_board(service.store, slug)["slug"]
    ctx = service.ctx()
    if catalogue is not None:
        # What ops ask about papers (meta: date imported, modalities, links)
        # comes from the reader's own library first, then the server's -- as
        # the page they are looking at has it.
        server_meta = ctx.meta
        ctx.meta = lambda keys, mods=False, links=False, titles=None: {  # noqa: E731
            **server_meta(keys, mods, links, titles), **service.meta(keys, mods, links, titles, catalogue)}
    applied = boards.apply_ops(service.store, slug, batch, ctx, user_name, if_rev=if_rev, dry_run=dry_run)
    mirrored: list[dict[str, Any]] = []
    if applied.changed:
        service.changed(slug, applied.rev, user_name)
        mirrored = service.mirror(slug, applied.before or {}, applied.doc, user_name)
    body: dict[str, Any] = {"ok": True, "rev": applied.rev, "changed": applied.changed, "results": applied.results, "mirrored": mirrored}
    if any(entry["slug"] == slug and entry.get("filled") for entry in mirrored):
        # The papers it took in were filled from the other lists: one more rev.
        record = boards.get_board(service.store, slug)
        body["rev"] = record.get("rev", applied.rev) if record else applied.rev
    record = boards.get_board(service.store, slug)
    if record is not None:
        view = service.view(record, catalogue) if not dry_run else {**boards.summary(record), "doc": applied.doc, "papers": service.papers_for(applied.doc, catalogue, record.get("kind") == "scratch")}
        body["list"] = view
    return body


class RunOps(RequestType):
    slug: Slug
    ops: Annotated[list[dict[str, Any]], Meta(description="The ops, in order: {op, ...} each. GET /api/lists/schema names them all.")]
    if_rev: Annotated[int | None, Meta(description="Refuse the batch when the list has moved past this rev since you read it.", extra={"error": "if_rev must be a whole number"})] = None
    dry_run: Annotated[bool, Meta(description="Preview: run the ops and answer, but save nothing.", extra={"error": "dry_run must be true or false"})] = False


Results = list[Any]
Mirrored = list[dict[str, Any]]


class OpsReply(Reply):
    ok: bool
    rev: int
    changed: bool
    results: Results
    mirrored: Annotated[Mirrored, Meta(description="The other lists the tag and cell edits were made on too: {slug, name, papers} (or skipped: \"locked\"); and {filled, from} when papers arriving here were given what other lists say about them.")] = []
    list: Annotated[dict[str, Any] | None, Meta(description="The list afterwards. Left out of the MCP tool's answer: get_list has it.")] = None


def without_list(call: Call, body: Any, serve: Callable[[Any, Any], Any]) -> dict[str, Any]:
    """The MCP list_ops tool's answer stays small: the whole document is in
    get_list."""
    reply = serve(call.request, body)
    return {"ok": reply.ok, "rev": reply.rev, "changed": reply.changed, "results": reply.results, "mirrored": reply.mirrored}


@route(
    "POST /api/lists/{slug}/ops", summary="Change a list",
    tag=TAG, errors=(403, 404, 409),
    description=(
        "Run a batch of ops against a list, atomically: every op succeeds and the list is saved once, or nothing is "
        "saved and the answer names the op that failed. Rows are named by key, DOI or \"#N\" (position). "
        "Examples: {\"op\":\"add\",\"paper\":\"<key or DOI or title>\",\"at\":\"top\"}, {\"op\":\"move\",\"row\":\"#12\",\"to\":1}, "
        "{\"op\":\"tag\",\"rows\":[\"#1\",\"#2\"],\"add\":[\"premier\"]}, {\"op\":\"set_cell\",\"row\":\"#1\",\"col\":\"Notes\",\"value\":\"key paper\",\"mode\":\"append\"}. "
        "dry_run previews; if_rev refuses the batch when the list moved since you read it. Every change keeps the "
        "previous version, so a removal can be put back."
    ),
    mcp="list_ops", destructive=True, call=without_list,
)
def post_ops(request: Request, body: RunOps) -> OpsReply:
    try:
        answer = run_ops(get_service(request), body.slug, body.ops, actor_name(request), body.if_rev, body.dry_run, get_catalogue(request))
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    return OpsReply(**answer)


def schema_body() -> dict[str, Any]:
    """The ported ops schema, with this app's routes in place of the old
    app's."""
    body = ops.schema()
    body["about"] = (
        "Edit a list one named operation at a time. POST /api/lists/<slug>/ops runs a batch atomically: "
        "every op succeeds and the list is saved once, as one new rev, or nothing is saved."
    )
    body["auth"] = "A signed-in browser session (with csrf_token in the body), or Authorization: Bearer <API key>."
    body["endpoints"] = {
        "GET /api/lists": "every list: {slug, name, rev, count, shelf, locked}, the main list first",
        "POST /api/lists": "{name, from?, keys?, ops?} -- a new list: empty, a copy of list `from`, or of only its rows `keys`; or started with `ops` (an import: checked first, nothing made if one fails)",
        "POST /api/lists/<slug>/rename": "{name} -- the slug follows the name; the old slug keeps answering",
        "POST /api/lists/<slug>/delete": "into the trash for 30 days (ops then answer 410); not the main list",
        "POST /api/lists/<slug>/undelete": "out of the trash",
        "GET /api/lists/deleted": "the lists in the trash",
        "GET /api/lists/export.zip": "every list as a CSV each (as export.csv makes them), in a .zip named after the lists",
        "POST /api/lists/unzip": "{file: base64 of a .zip} -> {files: [{name, text}]}: the CSVs in it, for an import",
        "GET /api/lists/<slug>": "the list: its document (doc), rev, and what the library knows of each row (papers)",
        "POST /api/lists/<slug>/ops": "{ops: [{op, ...}], if_rev?: rev, dry_run?: bool}",
        "GET /api/lists/<slug>/rows": "the list as flat rows: ?q= text filter, ?tags=a,b&match=any|all|none, ?shelf=1 for the staging shelf, ?limit= (max 500) &offset=",
        "GET /api/lists/<slug>/export.csv": "the list as CSV in its order: #, DOI_or_Key, Cite, Title, Year, Tags, <columns>, MD_File. ?keys=k1,k2 (or POST {keys}) exports only those rows",
        "GET /api/lists/<slug>/history": "kept versions, newest first: {rev, at, by, rows, shelf} (the last 40)",
        "GET /api/lists/<slug>/history/<rev>": "one kept version, with its doc",
        "POST /api/lists/<slug>/restore": "{rev} -- put a kept version back as a new version (so it can be undone too)",
        "POST /api/lists/<slug>/lock": "{locked: bool} -- view-only for everyone; ops then answer 403 (dry runs still work)",
        "POST /api/cite": "{keys: [...], style?} -> {style, cites: {key: {intext, full}}}",
        "POST /api/sheet/csv": "{url} -- a public Google Sheet's rows and the links behind its cells (docs.google.com only, 20 MB)",
        "GET /api/lists/<slug>/remaining": "library papers not on the list, newest first (what import_remaining counts)",
        "GET /api/cite/styles": "the CSL styles on this server, usable or not (with why)",
        "POST /api/cite/document": "{clusters: [[key, ...], ...], style?} -> a document's citations rendered together, and its bibliography (the Word add-in)",
        "POST /api/cite/adopt": "{paragraphs: [{id, text, sup?}], clusters?, style?, ignore?} -> citations written as text and the papers they name (the add-ins' Refresh)",
        "POST /api/refs/parse": "{text} or {file: base64 of a .docx/.txt} -> the references read and matched to the library (what the stage op would put on the shelf)",
        "GET /api/lists/schema": "this document",
        "GET /api/lists/stream": "server-sent events: list {slug, rev, by, locked?, deleted?, renamed_from?} on every change",
    }
    return body


class SchemaReply(Reply):
    about: str
    auth: str
    endpoints: dict[str, str]
    responses: Any = None
    row_selector: Any = None
    position: Any = None
    ops: Any = None
    examples: Any = None


@route(
    "GET /api/lists/schema", summary="List ops reference",
    tag=TAG,
    description="Every op POST /api/lists/{slug}/ops takes, with its parameters, plus how rows and positions are named.",
    mcp_note="Read it before a first list_ops call.",
    mcp="list_schema", read_only=True,
)
def get_schema(request: Request) -> SchemaReply:
    body = schema_body()
    known = set(SchemaReply.__struct_fields__)
    return SchemaReply(**{key: value for key, value in body.items() if key in known})


@route(
    "GET /api/lists/stream", summary="When a list changes",
    tag=TAG, reply_type="text/event-stream",
    description="Server-sent events: \"list\" {slug, rev, by} whenever any list changes.",
    mcp_http="A live event stream for the page; get_list's rev says the same when asked.",
)
async def stream_lists(request: Request) -> Response:
    if request.method == "HEAD":
        return Response(headers=sse.HEADERS)
    from app.routes.streams import still_signed_in, stream_owner, stream_refused

    refused = stream_refused(request)
    if refused is not None:
        return refused
    hub = get_service(request).hub
    client = hub.join(stream_owner(request))
    if client is None:
        return error(503, "too many live streams")
    return sse.EventStream(hub, client, still_signed_in(request), opening=(sse.retry(sse.RETRY_MS),))


class RemainingReply(Reply):
    papers: Annotated[list[dict[str, Any]], Meta(description="{key, title, doi, year, journal, mods}, newest added first.")]
    total: int


@route(
    "GET /api/lists/{slug}/remaining", summary="Library papers not on a list",
    tag=TAG, errors=(404, 410),
    description="Every library paper not on the list (or its shelf), newest added first: what import_remaining picks from, in the order its range counts.",
    mcp="list_remaining", read_only=True,
)
def get_remaining(request: Request, body: SlugPath) -> RemainingReply:
    service = get_service(request)
    try:
        record = boards.find_board(service.store, body.slug)
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    rows = service.remaining(record["doc"])
    papers = [{key: row[key] for key in ("key", "title", "doi", "year", "journal", "mods")} for row in rows]
    return RemainingReply(papers=papers, total=len(papers))


# -- reading a list as rows, or as CSV -----------------------------------------

ROWS_MAX = 500


class GetRows(RequestType):
    slug: Slug
    q: Annotated[str, QUERY, Meta(description="A text filter. Read up to 500 characters.")] = ""
    tags: Annotated[str, QUERY, Meta(description="Tags to filter by, comma-separated.")] = ""
    match: Annotated[Literal["any", "all", "none"], QUERY, Meta(description="How the tags combine. Default any.", extra={"error": "match must be any, all or none"})] = "any"
    shelf: Annotated[str, QUERY, Meta(description="1 or true: the staging shelf instead of the list.")] = ""
    limit: Annotated[int, QUERY, Meta(ge=1, le=ROWS_MAX, description="Rows to return. Default 500.", extra={"error": f"limit must be 1-{ROWS_MAX}"})] = ROWS_MAX
    offset: Annotated[int, QUERY, Meta(ge=0, description="Rows to skip.", extra={"error": "offset must be 0 or more"})] = 0


Rows = list[dict[str, Any]]


class RowsReply(Reply):
    slug: str
    rev: int
    total: int
    offset: int
    rows: Rows
    columns: Rows
    tags: Rows
    options: dict[str, Any]
    list: Annotated[int, Meta(description="How many rows the list holds.")]
    shelf: Annotated[int, Meta(description="How many rows are on its staging shelf.")]


@route(
    "GET /api/lists/{slug}/rows", summary="A list as flat rows",
    tag=TAG, errors=(404,),
    description="The list as flat rows, each with its position and its cells under their column labels, filtered like the page's filter and tag bar.",
    mcp="list_rows", read_only=True,
)
def get_rows(request: Request, body: GetRows) -> RowsReply:
    tags = [t.strip() for t in body.tags.split(",") if t.strip()]
    service = get_service(request)
    try:
        record = service.find(body.slug, get_catalogue(request))
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    doc = record["doc"]
    meta = service.meta([row["key"] for row in (doc.get("items") or []) + (doc.get("staging") or [])])
    view = ops.rows_view(doc, meta=meta, q=body.q[:500], tags=tags, match=body.match, shelf=body.shelf in ("1", "true"), limit=body.limit, offset=body.offset)
    known = set(RowsReply.__struct_fields__)
    return RowsReply(**{key: value for key, value in view.items() if key in known}, slug=record["slug"], rev=record.get("rev", 0))


def export_csv(service: BoardService, record: dict[str, Any], default_style: str, keep: set[str] | None, catalogue: Any = None) -> str:
    doc = record["doc"]
    items = doc.get("items") or []
    style = service.cite_style(doc, default_style)
    cites = service.cites(style, [row for row in items if keep is None or row["key"] in keep], catalogue)
    return ops.to_csv(doc, meta=service.meta([row["key"] for row in items]), cites=cites, keep=keep)


def csv_response(request: Request, slug: str, keep: set[str] | None) -> Response:
    service = get_service(request)
    try:
        record = service.find(slug, get_catalogue(request))
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    text = export_csv(service, record, get_config(request).library.cite_style, keep, get_catalogue(request))
    filename = f"{record['slug']}.csv"
    return Response(text.encode("utf-8"), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


EXPORT_DESCRIPTION = "The list as CSV in its order: #, DOI_or_Key, Cite, Title, Year, Tags, <columns>, MD_File."


class ExportQuery(RequestType):
    slug: Slug
    keys: Annotated[str, QUERY, Meta(description="Only these rows: their keys, comma-separated. Leave out for every row.")] = ""


@route(
    "GET /api/lists/{slug}/export.csv", summary="A list as CSV",
    tag=TAG, errors=(404,), reply_type="text/csv",
    description=EXPORT_DESCRIPTION,
    mcp_http="A file to download; list_rows gives the same rows as data.",
)
def get_export_csv(request: Request, body: ExportQuery) -> Response:
    keep = {k for k in body.keys.split(",") if k} if "keys" in request.query_params else None
    return csv_response(request, body.slug, keep)


class ExportBody(RequestType):
    slug: Slug
    keys: Annotated[list[str] | None, Meta(description="Only these rows, by key: the page's filter can be thousands, too long for a URL.", extra={"error": "keys must be a list of row keys"})] = None


@route(
    "POST /api/lists/{slug}/export.csv", summary="Some of a list as CSV",
    tag=TAG, errors=(404,), reply_type="text/csv",
    description=EXPORT_DESCRIPTION + " The rows to export are in the body.",
    mcp_http="A file to download; list_rows gives the same rows as data.",
)
def post_export_csv(request: Request, body: ExportBody) -> Response:
    return csv_response(request, body.slug, None if body.keys is None else set(body.keys))


# -- versions and the view-only switch ------------------------------------------

class HistoryReply(Paged):
    versions: list[dict[str, Any]]


class GetHistory(RequestType):
    slug: Slug
    limit: Annotated[int, QUERY, Meta(ge=1, le=1000, description="Versions to return. Default 200.", extra={"error": "limit must be 1-1000"})] = 200
    offset: Annotated[int, QUERY, Meta(ge=0, description="Versions to skip.", extra={"error": "offset must be 0 or more"})] = 0


@route(
    "GET /api/lists/{slug}/history", summary="A list's past versions",
    tag=TAG, errors=(404,),
    description=(
        "The kept versions of a list (the last 40), newest first: rev, when, by whom, row and shelf counts. "
        "Version N is the list as it stood before the change that made rev N+1."
    ),
    mcp_note="list_version reads one in full. Restoring is done from the page.",
    mcp="list_history", read_only=True,
)
def get_history(request: Request, body: GetHistory) -> HistoryReply:
    try:
        rows = boards.history(get_store(request), body.slug)
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    page = cut_page(rows, Page(limit=body.limit, offset=body.offset))
    return HistoryReply(versions=page.pop("rows"), **page)


class VersionPath(RequestType):
    slug: Slug
    rev: Annotated[int, PATH, Meta(ge=1, description="The version's rev, from list_history.", extra={"error": "no such version"})]


class VersionReply(Reply):
    version: dict[str, Any]


@route(
    "GET /api/lists/{slug}/history/{rev}", summary="One past version of a list",
    tag=TAG, errors=(404,),
    description="One kept version of a list, with its whole document.",
    mcp="list_version", read_only=True,
)
def get_version(request: Request, body: VersionPath) -> VersionReply:
    try:
        found = boards.version(get_store(request), body.slug, body.rev)
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    return VersionReply(version=found)


class RestoreBody(RequestType):
    slug: Slug
    rev: Annotated[int, Meta(description="The kept version to put back.", extra={"error": "rev must be a whole number"})]


class RestoreReply(Reply):
    ok: bool
    rev: int
    list: dict[str, Any] | None


@route(
    "POST /api/lists/{slug}/restore", summary="Put a past version back",
    tag=TAG, errors=(403, 404),
    description="Put a kept version back as a new version, so it can be undone too. Refused while the list is view-only.",
    mcp_http="Restoring is done from the page, by a person.",
)
def post_restore(request: Request, body: RestoreBody) -> RestoreReply:
    service = get_service(request)
    name = actor_name(request)
    try:
        slug = boards.find_board(service.store, body.slug)["slug"]
        new_rev, before, after = boards.restore_full(service.store, slug, body.rev, name)
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    audit(request, KIND_ADMIN, "list version restored", {"slug": slug, "rev": body.rev, "new_rev": new_rev})
    service.changed(slug, new_rev, name)
    # A restore is how the page undoes its wide changes, so it travels like them.
    service.mirror(slug, before, after, name)
    record = boards.get_board(service.store, slug)
    return RestoreReply(ok=True, rev=new_rev, list=service.view(record, get_catalogue(request)) if record else None)


class LockBody(RequestType):
    slug: Slug
    locked: Annotated[bool, Meta(description="true: view-only for everyone; ops then answer 403.", extra={"error": "locked must be true or false"})]


class LockReply(Reply):
    ok: bool
    list: dict[str, Any]


@route(
    "POST /api/lists/{slug}/lock", summary="Make a list view-only, or editable",
    tag=TAG, errors=(404,),
    description="View-only for everyone: ops then answer 403 (dry runs still work). Not a change to its document, so its rev stays put.",
    mcp_http="Which lists may change is a person's decision.",
)
def post_lock(request: Request, body: LockBody) -> LockReply:
    service = get_service(request)
    name = actor_name(request)
    try:
        record = boards.set_locked(service.store, boards.find_board(service.store, body.slug)["slug"], body.locked, name)
    except boards.BoardError as refusal:
        raise board_refused(refusal) from None
    audit(request, KIND_ADMIN, "list locked" if body.locked else "list unlocked", {"slug": body.slug})
    service.changed(record["slug"], record.get("rev", 0), name, locked=body.locked)
    return LockReply(ok=True, list=boards.summary(record))


# -- citations and reference lists -------------------------------------------

MAX_CITE_KEYS = 5000
Keys = list[str]


class CiteBody(RequestType):
    keys: Annotated[Keys, Meta(description="The papers' keys. At most 5000.", extra={"error": "keys must be a list of paper keys"})]
    list: Annotated[str, Meta(description="A list's slug: papers not in the library are cited from their row on it.")] = ""
    style: Annotated[str, Meta(description="A CSL style from GET /api/cite/styles. Default: the list's, else library.cite_style.")] = ""


class CiteReply(Reply):
    style: str
    cites: Annotated[dict[str, Any], Meta(description="{key: {intext, full}}.")]


@route(
    "POST /api/cite", summary="Cite papers",
    tag=TAG,
    description="Each paper's in-text and full citation in a CSL style. A paper with no citation (not in your "
    "library or on the list, or with no author) gets empty ones; 404 when no paper sent is in your library or on the list.",
    errors=(404,),
    mcp="cite_papers", read_only=True,
)
def post_cite(request: Request, body: CiteBody) -> CiteReply:
    if len(body.keys) > MAX_CITE_KEYS:
        raise Refused(400, f"at most {MAX_CITE_KEYS} keys at once")
    service = get_service(request)
    doc = None
    if body.list:
        record = boards.get_board(service.store, body.list)
        doc = record["doc"] if record else None
    resolved = cite.resolve_style(body.style, ((doc or {}).get("options") or {}).get("cite_style") or "", get_config(request).library.cite_style)
    rows_by_key = {row["key"]: row for row in ((doc or {}).get("items") or []) + ((doc or {}).get("staging") or [])}
    rows = [rows_by_key.get(k) or {"key": k} for k in body.keys]
    catalogue = get_catalogue(request)
    # Keys none of which is in the reader's library or on the list name
    # nothing here (another instance's, or none at all): 404, not a reply of
    # empty citations. A mix still cites what it can, the rest empty.
    if body.keys and not any(k in rows_by_key or catalogue.get(k) is not None for k in body.keys):
        raise Refused(404, "none of these papers is in your library or on the list")
    return CiteReply(style=resolved, cites=service.cites(resolved, rows, catalogue))


class StylesReply(Reply):
    styles: list[Any]
    default: str


@route(
    "GET /api/cite/styles", summary="The citation styles",
    tag=TAG,
    description="The CSL styles on this server, usable or not (with why), and the default.",
    mcp="cite_styles", read_only=True,
)
def get_cite_styles(request: Request) -> StylesReply:
    return StylesReply(styles=cite.list_styles(), default=cite.resolve_style(get_config(request).library.cite_style))


MAX_DOC_CLUSTERS = 2000
MAX_CLUSTER_KEYS = 50


class CiteDocumentBody(RequestType):
    clusters: Annotated[list[list[str]], Meta(description=(
        "The document's citations in the order they appear, each a list of the papers cited together, named by "
        'key, Zotero key (zkey) or DOI, e.g. [["ABCD1234"], ["EFGH5678", "ABCD1234"]]. Replies name them the same '
        "way. At most 2000, of at most 50 papers each."
    ), extra={"error": "clusters must be a list of lists of paper keys"})]
    style: Annotated[str, Meta(description="A CSL style from GET /api/cite/styles. Default: library.cite_style.")] = ""
    format: Annotated[str, Meta(description=(
        '"runs" also gives each citation and bibliography entry as runs, [{text, italic, bold, superscript, '
        'subscript, smallCaps}], for a client that cannot parse HTML (the Google Docs add-on). Default: html only.'
    ))] = ""


class CiteDocumentReply(Reply):
    style: Annotated[str, Meta(description="The style used: the one asked for when usable, else the default.")]
    note: Annotated[bool, Meta(description="A note style (e.g. Chicago full note): each citation belongs in a footnote.")]
    hanging: Annotated[bool, Meta(description="The style indents each bibliography entry's later lines (a hanging indent).")]
    clusters: Annotated[list[dict[str, Any]], Meta(description=(
        "One per cluster sent, in order: {html, text, missing}, plus runs when format is \"runs\". html keeps the "
        "style's italics and superscripts; missing lists the cluster's keys that could not be cited."
    ))]
    bibliography: Annotated[list[dict[str, Any]], Meta(description="Every cited paper once, in the style's order: {key, html, text}, plus runs when format is \"runs\".")]
    missing: Annotated[list[str], Meta(description="Keys that could not be cited: not in your library or on a scratch list, or no author and no editor.")]


def _name_papers(catalogue: Any, clusters: list[list[str]], pad: Any = None) -> tuple[dict[str, str], dict[str, str], dict[str, Any]]:
    """Each name a document used for a paper (key, Zotero key or DOI) -> the
    paper's own key, so one paper named two ways is still one reference; back,
    for the reply; and each key's record (None: not in the library). pad: the
    scratch lists' papers, for names the library lacks; one the library has
    a copy of is cited from that copy, so it is one reference."""
    by_zkey: dict[str, Any] | None = None
    canonical: dict[str, str] = {}
    named_as: dict[str, str] = {}
    records: dict[str, Any] = {}
    for cluster in clusters:
        for name in cluster:
            if name in canonical:
                continue
            paper = catalogue.get(name)
            if paper is None:
                # The add-in names papers by their Zotero item key (zkey):
                # short, and the same key the paper has in Zotero.
                if by_zkey is None:
                    by_zkey = {p.record.get("zkey"): p for p in catalogue.all() if p.record.get("zkey")}
                paper = by_zkey.get(name) or (catalogue.find(name) if "/" in name else None)
            if paper is None and pad is not None:
                paper = pad.find(name)
                if paper is not None:
                    doi = str(paper.record.get("doi") or "")
                    paper = catalogue.match(doi, "" if doi else str(paper.record.get("title") or ""))[0] or paper
            key = paper.key if paper is not None else name
            canonical[name] = key
            named_as.setdefault(key, name)
            records[key] = paper.record if paper is not None else None
    return canonical, named_as, records


@route(
    "POST /api/cite/document", summary="Cite a whole document",
    tag=TAG,
    description=(
        "A document's citations rendered together, as a word processor needs them: numeric styles number papers by "
        "first appearance and reuse the number, several papers cited at one place make one citation, papers that "
        "would read alike get 2020a / 2020b, and the bibliography holds each cited paper once in the style's order. "
        "Papers come from your library (the same one GET /api/papers searches), or from a scratch list. The Word add-in (/word/) and the "
        "Google Docs add-on call this."
    ),
    mcp="cite_document", read_only=True,
)
def post_cite_document(request: Request, body: CiteDocumentBody) -> CiteDocumentReply:
    if len(body.clusters) > MAX_DOC_CLUSTERS:
        raise Refused(400, f"at most {MAX_DOC_CLUSTERS} clusters")
    if any(len(cluster) > MAX_CLUSTER_KEYS for cluster in body.clusters):
        raise Refused(400, f"at most {MAX_CLUSTER_KEYS} keys in a cluster")
    if body.format not in ("", "html", "runs"):
        raise Refused(400, 'format must be "html" or "runs"')
    clusters = [[str(k).strip() for k in cluster if str(k).strip()] for cluster in body.clusters]
    canonical, named_as, records = _name_papers(get_catalogue(request), clusters, scratch_catalogue(request))
    resolved = cite.resolve_style(body.style, get_config(request).library.cite_style)
    out = cite.render_document(resolved, [[canonical[name] for name in cluster] for cluster in clusters], records)
    back = lambda keys: [named_as.get(key, key) for key in keys]  # noqa: E731
    for cluster in out["clusters"]:
        cluster["missing"] = back(cluster["missing"])
    for entry in out["bibliography"]:
        entry["key"] = named_as.get(entry["key"], entry["key"])
    out["missing"] = back(out["missing"])
    if body.format == "runs":
        for item in out["clusters"] + out["bibliography"]:
            item["runs"] = cite.html_runs(item["html"])
    return CiteDocumentReply(style=resolved, **out)


MAX_ADOPT_PARAGRAPHS = 20000
MAX_ADOPT_TEXT = 2_000_000


class CiteAdoptBody(RequestType):
    paragraphs: Annotated[list[dict[str, Any]], Meta(description=(
        "The document's text, one entry per paragraph (or cell, or text box): {id, text, sup?}. id is any value "
        "the add-in uses to find the paragraph again; the reply echoes it. The text of managed citations and of "
        "the managed bibliography is replaced by spaces of the same length. sup lists the [start, end) offsets "
        "of superscript runs. At most 20000 paragraphs and 2,000,000 characters."
    ), extra={"error": "paragraphs must be a list of {id, text, sup}"})]
    clusters: Annotated[list[list[str]], Meta(description=(
        "The document's managed citations in order, named as in POST /api/cite/document. Their numbers and "
        "2020a / 2020b settle what a copied citation names."
    ))] = []
    style: Annotated[str, Meta(description="A CSL style from GET /api/cite/styles. Default: library.cite_style.")] = ""
    ignore: Annotated[list[str], Meta(description="Citation texts the person chose to leave as text: not reported unless sure.")] = []
    offsets: Annotated[str, Meta(description=(
        '"utf16": sup and the reply\'s start / end count UTF-16 code units, as JavaScript strings do (a character '
        "outside the Basic Multilingual Plane, such as an emoji, counts 2). Default: Unicode code points."
    ))] = ""


class CiteAdoptReply(Reply):
    style: str
    format: Annotated[str, Meta(description='How the style writes a citation: "author", "bracket", "paren", "sup" or "note".')]
    found: Annotated[list[dict[str, Any]], Meta(description=(
        "Each citation written as text, in document order: {paragraph (its id), start, end, text, status, keys?, "
        "items}. status is \"sure\" (keys names the papers, in order: wrap it), \"unsure\" (some item matched "
        "several papers) or \"none\" (some item matched none). items has one entry per paper cited: {text, "
        "candidates: [{name, key, zkey, title, authors, year}], more, hint}; name is what a citation names the "
        "paper by, hint the reference-list entry when it is not in the library."
    ))]
    more: Annotated[bool, Meta(description="More citations than one reply reports (400); refresh again after adopting these.")]
    reflist: Annotated[Any, Meta(description="A reference list written as text: {paragraphs (their ids), total, matched}, or null.")]


def _adopt_paragraph(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or not isinstance(raw.get("text", ""), str):
        raise Refused(400, "each paragraph must be {id, text, sup}")
    sup = []
    for run in raw.get("sup") or []:
        if not (isinstance(run, list) and len(run) == 2 and all(isinstance(n, int) and not isinstance(n, bool) for n in run)):
            raise Refused(400, "sup must be a list of [start, end] offsets")
        sup.append(run)
    pid = raw.get("id")
    if not (pid is None or isinstance(pid, (str, int))):
        raise Refused(400, "a paragraph id must be a string or a number")
    return {"id": pid, "text": raw.get("text") or "", "sup": sup[:2000]}


@route(
    "POST /api/cite/adopt", summary="Find citations written as text",
    tag=TAG,
    description=(
        "Citations written into a document as plain text -- pasted from elsewhere, or managed citations copied "
        "without their marker -- found and matched to your library, so a citation add-in's Refresh can make them "
        "managed. Author-date citations match by first author and year; numbers match against a reference list "
        "written in the document, else the document's own managed numbering. A citation written into the "
        "sentence (\"Smith (2020) showed\") is left alone. Nothing is changed: the add-in wraps what it is sure of "
        "and asks about the rest."
    ),
    mcp="cite_adopt", read_only=True,
)
def post_cite_adopt(request: Request, body: CiteAdoptBody) -> CiteAdoptReply:
    if len(body.paragraphs) > MAX_ADOPT_PARAGRAPHS:
        raise Refused(400, f"at most {MAX_ADOPT_PARAGRAPHS} paragraphs")
    if body.offsets not in ("", "utf16"):
        raise Refused(400, 'offsets must be "utf16" or left out')
    paragraphs = [_adopt_paragraph(p) for p in body.paragraphs]
    utf16 = body.offsets == "utf16"
    if utf16:
        for p in paragraphs:
            p["sup"] = [[_cp_offset(p["text"], a), _cp_offset(p["text"], b)] for a, b in p["sup"]]
    if sum(len(p["text"]) for p in paragraphs) > MAX_ADOPT_TEXT:
        raise Refused(400, f"at most {MAX_ADOPT_TEXT} characters")
    if len(body.clusters) > MAX_DOC_CLUSTERS or any(len(c) > MAX_CLUSTER_KEYS for c in body.clusters):
        raise Refused(400, f"at most {MAX_DOC_CLUSTERS} clusters of {MAX_CLUSTER_KEYS} keys")
    catalogue = get_catalogue(request)
    clusters = [[str(k).strip() for k in cluster if str(k).strip()] for cluster in body.clusters]
    canonical, _, records = _name_papers(catalogue, clusters, scratch_catalogue(request))

    def match(doi: str, title: str) -> dict[str, Any] | None:
        paper, _ = catalogue.match(doi, title)
        return paper.record if paper is not None else None

    resolved = cite.resolve_style(body.style, get_config(request).library.cite_style)
    out = adopt.adopt(
        paragraphs,
        style_id=resolved,
        doc_clusters=[[canonical[name] for name in cluster] for cluster in clusters],
        doc_records=records,
        index=adopt.author_index((id(catalogue), catalogue.version()), lambda: [p.record for p in catalogue.all()]),
        match=match,
        ignore=body.ignore[:2000],
    )
    if utf16:
        texts = {id(p): p["text"] for p in paragraphs}
        by_id: dict[Any, str] = {}
        for i, p in enumerate(paragraphs):
            by_id.setdefault(p["id"] if p["id"] is not None else i, texts[id(p)])
        for span in out["found"]:
            text = by_id.get(span["paragraph"], "")
            span["start"], span["end"] = _u16_offset(text, span["start"]), _u16_offset(text, span["end"])
    return CiteAdoptReply(style=resolved, **out)


def _u16_offset(text: str, at: int) -> int:
    """A code-point offset in text, counted in UTF-16 code units."""
    return at + sum(1 for ch in text[:at] if ord(ch) > 0xFFFF)


def _cp_offset(text: str, at: int) -> int:
    """A UTF-16 offset in text, counted in code points."""
    units = 0
    for i, ch in enumerate(text):
        if units >= at:
            return i
        units += 2 if ord(ch) > 0xFFFF else 1
    return len(text)


MAX_UPLOAD = 10 * 1024 * 1024


class ParseRefs(RequestType):
    text: Annotated[str, Meta(description="A pasted reference list.")] = ""
    file: Annotated[str, Meta(description="Or a .docx or .txt file, base64. At most 10 MB.")] = ""


class ParseRefsReply(Reply):
    refs: list[Any]
    max: int
    text: Annotated[str, Meta(description="What was read, so a dropped file can go on to the stage op.")]


@route(
    "POST /api/refs/parse", summary="Read a reference list",
    tag=TAG,
    description="A pasted or dropped reference list, read and matched to the library: a preview of what the stage op puts on the shelf.",
    mcp="parse_refs", read_only=True,
)
def post_refs_parse(request: Request, body: ParseRefs) -> ParseRefsReply:
    text = body.text
    if body.file:
        try:
            data = base64.b64decode(body.file, validate=True)
        except (binascii.Error, ValueError):
            raise Refused(400, "file must be base64") from None
        if len(data) > MAX_UPLOAD:
            raise Refused(400, "that file is over 10 MB")
        try:
            text = refparse.text_from_upload(data)
        except ValueError as wrong:
            raise Refused(400, str(wrong)) from None
    if not text.strip():
        raise Refused(400, "send {text} or {file}")
    return ParseRefsReply(refs=get_service(request).parse_refs(text), max=refparse.MAX_REFS, text=text)


# -- a Google Sheet, read for an import ------------------------------------------

class SheetBody(RequestType):
    url: Annotated[str, Meta(description="A Google Sheets link, shared as Anyone with the link. Only its sheet ID (and gid) are used.", extra={"error": "url must be text"})]


class SheetReply(Reply):
    rows: Annotated[list[list[str]], Meta(description="The sheet's tab as rows of cells, the header first.")]
    links: Annotated[list[Any] | None, Meta(description="Per row: null, or {column index: [[text, url or null], ...]} for each cell with links behind its text.")] = None
    links_error: Annotated[str, Meta(description="Why the links could not be read, when they could not (the rows still came).")] = ""


@route(
    "POST /api/sheet/csv", summary="Read a Google Sheet",
    tag=TAG, errors=(400,),
    description=(
        "A public Google Sheet's rows, and the links behind its cells, for an import. The request always goes to "
        "docs.google.com's own export, built from the sheet ID alone, so nothing else can be fetched. At most 20 MB."
    ),
    mcp_http="It reads a sheet for the page's import dialog; list_ops imports rows.",
)
def post_sheet_csv(request: Request, body: SheetBody) -> SheetReply:
    try:
        rows = gsheet.rows(gsheet.fetch_csv(body.url))
    except ValueError as wrong:
        raise Refused(400, str(wrong)) from None
    links, why = None, ""
    try:
        links = gsheet.fetch_links(body.url, rows)
    except ValueError as wrong:
        why = str(wrong)
    return SheetReply(rows=rows, links=links, links_error=why)
