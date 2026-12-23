"""Adding papers: the routes the Zotero plugin (extensions/zotero/) calls.

A new paper in desktop Zotero is sent as Zotero's JSON (POST
/api/ingest/items), then each attachment's file in pieces (POST
/api/ingest/file). Both pass straight on to the caller's ZoteroWebDAV
library -- their own, else the server's for admins -- see
app/library/ingest.py. Nothing names the library's address or key.
"""
from __future__ import annotations

import threading
from typing import Annotated, Any, ClassVar

from msgspec import Meta
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from app.apidocs import QUERY, Reply, route
from app.apidocs import Request as RequestType
from app.core.security import actor_from
from app.library import ingest, merge
from app.routes.boards import actor_name, get_service
from app.routes.helpers import Refused, get_config, get_store
from app import worlds

TAG = "Ingest"
WHY_NO_TOOL = "For the Zotero plugin, which sends a paper's Zotero JSON and files; an agent has neither."


def _target(request: Request) -> ingest.Target:
    cfg, actor = get_config(request), actor_from(request)
    libraries = worlds.of(request).libraries
    if libraries is None:
        raise Refused(409, "this server has no library registry")
    try:
        return ingest.target_for(libraries, actor.user, actor.is_admin, get_store(request).root, cfg.library.source)
    except ingest.IngestError as refused:
        raise Refused(refused.status, str(refused)) from None


class _Pad:
    """A scratch list papers' files are being sent to, for the browser
    extension's Get missing PDFs: they go to the copies the scratch store
    holds, so nothing joins the sender's library."""

    def __init__(self, request: Request, slug: str) -> None:
        from app.routes.scratch import get_scratch, scratch_list  # it imports this module

        self.request = request
        self.record = scratch_list(request, slug)
        if self.record.get("locked"):
            raise Refused(403, "this list is view-only: unlock it first")
        self.scratch = get_scratch(request)
        self.target = self.scratch.target()
        held = {str(row.get("key") or "").lower() for row in (self.record.get("doc") or {}).get("items") or []}
        # As the store writes them: a row's DOI may be in another case.
        self.keys = {paper.key for paper in self.scratch.catalogue.all() if paper.key.lower() in held}

    def items(self, items: list[Any]) -> IngestItemsReply:
        self.scratch.sync()
        try:
            kept, papers = merge.onto(self.scratch.catalogue, self.scratch.service.source_id,
                                      merge.aliases_on(worlds.of(self.request)), items, self.keys)
            stored = ingest.store(self.target, kept, []) if kept else {"results": [], "stored": 0, "failed": 0}
        except (merge.MergeError, ingest.IngestError) as refused:
            raise Refused(refused.status, str(refused)) from None
        results = [IngestResult(**r) for r in papers + stored["results"]]
        return IngestItemsReply(results=results, stored=stored["stored"] + len(papers), failed=stored["failed"])

    def owns(self, attachment: str) -> None:
        """Refused unless the attachment is one of this list's papers'."""
        data = self.scratch.library.item_data(attachment) or {}
        paper = self.scratch.paper_for_zkey(str(data.get("parentItem") or ""))
        if paper is None or paper.key not in self.keys:
            raise Refused(404, "no paper on this list has that attachment: send its item first")

    def arrived(self) -> None:
        """A whole file is in: read it now, and tell whoever has the list open."""
        self.scratch.sync()
        get_service(self.request).changed(self.record["slug"], int(self.record.get("rev") or 0), actor_name(self.request))


class IngestTarget(Reply, kw_only=True):
    """Where papers you send go."""

    api_name: ClassVar[str] = "IngestTarget"
    writable: Annotated[bool, Meta(description="Whether papers you send can be stored. false: reason says why.")]
    kind: Annotated[str, Meta(description='"own": your own library (the Account screen). "server": the server\'s library. Empty when writable is false.')]
    reason: Annotated[str, Meta(description="Why papers cannot be stored. Empty when they can.")]
    chunk_bytes: Annotated[int, Meta(description="How long each piece of a file sent to POST /api/ingest/file must be, all but the last.")]


@route(
    "GET /api/ingest/target", summary="Where papers you send go",
    tag=TAG, mcp_http=WHY_NO_TOOL,
    description="Your own library if you connected one on the Account screen, else the server's library (admins "
    "only, and only when it is a ZoteroWebDAV server). Never names the library's address. The Zotero plugin's "
    "Test connection button asks this.",
)
def ingest_target(request: Request) -> IngestTarget:
    try:
        target = _target(request)
    except Refused as refused:
        if refused.status >= 500:
            raise
        return IngestTarget(writable=False, kind="", reason=refused.message, chunk_bytes=ingest.UPLOAD_PIECE)
    return IngestTarget(writable=True, kind=target.kind, reason="", chunk_bytes=ingest.UPLOAD_PIECE)


class IngestItems(RequestType):
    items: Annotated[list[dict[str, Any]], Meta(description=(
        "Each {key, data}: data is Zotero's JSON for the item (Zotero.Item.toJSON(), the web API's data object), "
        "key its 8-character Zotero key. The paper, then its attachments and notes (parentItem names the paper)."
    ))] = []
    collections: Annotated[list[dict[str, Any]], Meta(description=(
        "Each {key, data}: Zotero's JSON for a collection the items are filed in, and its parents. Optional."
    ))] = []
    scratch: Annotated[str, Meta(max_length=200, description=(
        "A scratch list's slug: the items go to the copies of its papers on the scratch pad, not to your library. "
        "Every paper sent must be on that list already (409 otherwise); collections are ignored."
    ))] = ""


class IngestResult(Reply, kw_only=True):
    api_name: ClassVar[str] = "IngestResult"
    kind: Annotated[str, Meta(description='"item" or "collection".')]
    key: str
    ok: bool
    changed: Annotated[bool, Meta(description="false when the library already had exactly this.")]
    error: Annotated[str, Meta(description="Why it was not stored. Empty when ok.")]


class IngestItemsReply(Reply, kw_only=True):
    api_name: ClassVar[str] = "IngestItemsReply"
    results: Annotated[list[IngestResult], Meta(description="One per record: collections first, then items, each parent before its children.")]
    stored: int
    failed: int


@route(
    "POST /api/ingest/items", summary="Add papers to your library",
    tag=TAG, mcp_http=WHY_NO_TOOL, errors=(400, 403, 409, 424),
    description="Stores items and collections, as Zotero's JSON and with their Zotero keys, in the library GET "
    "/api/ingest/target names (or, with scratch, on the scratch pad). Collections go first, then each item after its parent. Sending the same again "
    "changes nothing. A paper the library already has (the same DOI, or the same title once a site's name is cut "
    "off it) is not stored again: its attachments and notes, sent now or later, go under the paper already "
    "there, and a web page saved earlier for the paper is merged into it. At most 200 items and 200 collections. Then send each attachment's file to POST "
    "/api/ingest/file. The paper shows up in the library seconds later.",
)
def ingest_items(request: Request, body: IngestItems) -> IngestItemsReply:
    if body.scratch:
        return _Pad(request, body.scratch).items(list(body.items or []))
    target = _target(request)
    items: list[Any] = list(body.items or [])
    folded: list[dict[str, Any]] = []
    into: list[str] = []
    catalogue = getattr(target.service, "catalogue", None)
    if catalogue is not None and items:
        # A paper the library already has: its attachments go to that one.
        library_id = str(getattr(target.service, "source_id", "") or target.kind)
        items, folded, into = merge.redirect(catalogue, library_id, merge.aliases_on(worlds.of(request)), items)
    if items or body.collections or not folded:
        try:
            stored = ingest.store(target, items, body.collections)
        except ingest.IngestError as refused:
            raise Refused(refused.status, str(refused)) from None
    else:
        stored = {"results": [], "stored": 0, "failed": 0}
    saved = [r["key"] for r in stored["results"] if r.get("kind") == "item" and r.get("ok")]
    if (saved or into) and target.service is not None and hasattr(target.service, "restore_saved"):
        target.service.restore_saved(saved + into)
    if saved and catalogue is not None and hasattr(target.service, "trash_papers"):
        # A web-page copy saved earlier is folded into the real paper once it arrives.
        boards, by = worlds.of(request).boards, actor_name(request)
        threading.Thread(target=merge.fold_weak, args=(target.service, target, items, boards, by), daemon=True,
                         name="ingest-fold-weak").start()
    results = [IngestResult(**r) for r in stored["results"]] + [IngestResult(**r) for r in folded]
    return IngestItemsReply(results=results, stored=stored["stored"] + len(folded), failed=stored["failed"])


class IngestFile(RequestType):
    key: Annotated[str, QUERY, Meta(description="The attachment item's Zotero key, stored first with POST /api/ingest/items.")] = ""
    filename: Annotated[str, QUERY, Meta(description="The file's name, without folders.", max_length=255)] = ""
    size: Annotated[int, QUERY, Meta(ge=1, description="The whole file's size in bytes.")] = 1
    offset: Annotated[int, QUERY, Meta(ge=0, description="Where this piece starts: a multiple of chunk_bytes (GET /api/ingest/target). 0 starts the file over.")] = 0
    mtime: Annotated[int, QUERY, Meta(ge=0, description="The file's modification time, in milliseconds since 1970. Default: now.")] = 0
    scratch: Annotated[str, QUERY, Meta(max_length=200, description="The scratch list the attachment's item was sent to, if it was.")] = ""


class IngestFileReply(Reply, kw_only=True):
    api_name: ClassVar[str] = "IngestFileReply"
    received: Annotated[int, Meta(description="Bytes of the file the library holds so far.")]
    done: Annotated[bool, Meta(description="The whole file arrived and is stored.")]


@route(
    "POST /api/ingest/file", summary="Send a piece of an attachment's file",
    tag=TAG, mcp_http=WHY_NO_TOOL, body_type="application/octet-stream", errors=(400, 403, 404, 409, 413, 424),
    description="The body is one piece of the file, starting at offset: chunk_bytes long, but the last, which "
    "ends the file. Send the pieces in order. When the last arrives the library stores the file as Zotero's "
    "WebDAV sync does, and the attachment opens in PRMA.",
)
async def ingest_file(request: Request, body: IngestFile) -> IngestFileReply:
    length = request.headers.get("content-length") or ""
    if length.isdigit() and int(length) > ingest.UPLOAD_PIECE:
        raise Refused(413, f"a piece is at most {ingest.UPLOAD_PIECE} bytes")
    data = await request.body()
    if len(data) > ingest.UPLOAD_PIECE:
        raise Refused(413, f"a piece is at most {ingest.UPLOAD_PIECE} bytes")
    pad = await run_in_threadpool(_Pad, request, body.scratch) if body.scratch else None
    if pad is not None:
        await run_in_threadpool(pad.owns, body.key)
    target = pad.target if pad is not None else await run_in_threadpool(_target, request)
    try:
        reply = await run_in_threadpool(ingest.store_piece, target, body.key, body.filename, body.size, body.offset, body.mtime, data)
    except ingest.IngestError as refused:
        raise Refused(refused.status, str(refused)) from None
    if pad is not None and reply["done"]:
        await run_in_threadpool(pad.arrived)
    return IngestFileReply(received=reply["received"], done=reply["done"])
