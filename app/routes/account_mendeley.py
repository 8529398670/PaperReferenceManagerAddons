"""Your Mendeley account, on the Account screen: connect it (OAuth), look at
a preview of what an import would do and choose what it brings, import, sync
it now, see how the last sync went, disconnect it. See app/mendeley/.

Connecting brings nothing: it makes a preview. Papers come only once their
user has asked for the import, by the choices made on the preview.

Session only: connecting an account is done by a person at the page, never
by an API key or an agent. The tokens are never sent back.

Connecting goes Account screen -> Mendeley's consent page -> GET
/mendeley/callback (the app's registered Redirect URL) -> back to the Account
screen. The state Mendeley carries through is a one-time random value bound
to the account and the session that asked, good for ten minutes.
"""
from __future__ import annotations

import calendar
import html
import secrets
import threading
import time
import urllib.parse
from typing import Annotated, Any, ClassVar, Literal

from msgspec import Meta
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from app.apidocs import SESSION_ONLY, Reply, route
from app.apidocs import Request as RequestType
from app.core.logs import KIND_AUTH
from app.core.security import actor_from
from app.mendeley import account, client
from app.mendeley.service import MendeleyService
from app.routes.helpers import Refused, get_config, get_store
from app.routes.logs import audit
from app import worlds

TAG = "Account"
STATE_SECONDS = 600
RETURN_PATH = "/account/mendeley"

_states: dict[str, tuple[int, str, float]] = {}  # state -> (user id, session id, expires)


class _Used:
    """A state already taken by a callback: a browser can send the same
    callback twice at once (the page that asks again, above, has been seen
    to), and the second should end where the first does, not in an error."""

    def __init__(self, user_id: int, session_id: str) -> None:
        self.user_id, self.session_id, self.at = user_id, session_id, time.time()
        self.done = threading.Event()
        self.error = ""


_used: dict[str, _Used] = {}
USED_SECONDS = 120
_states_lock = threading.Lock()


class Empty(RequestType):
    pass


class MyMendeley(Reply, kw_only=True):
    """Your Mendeley account, as far as this server knows it. The tokens are never sent."""

    api_name: ClassVar[str] = "MyMendeley"
    configured: Annotated[bool, Meta(description="Whether this server has a Mendeley app set up (config.yaml mendeley:). false: nothing can be connected.")]
    connected: bool
    name: Annotated[str, Meta(description="The connected Mendeley account's display name. Empty when none is.")]
    needs_connect: Annotated[bool, Meta(description="true when Mendeley no longer accepts the stored sign-in: connect again.")] = False
    running: Annotated[str, Meta(description="What a sync running now is doing. Empty when none runs.")] = ""
    last_at: Annotated[float, Meta(description="When the last sync started, in Unix seconds. 0: none yet.")] = 0.0
    last_ok: bool = False
    last_error: str = ""
    last_report: Annotated[dict[str, Any], Meta(description="The last sync's counts: papers, new, updated, unchanged, notes_new, files_new, annotations_new, collections_new, deleted_upstream, not_added, left_alone, skipped_by_you ...")] = {}
    running_kind: Annotated[str, Meta(description='"preview" or "sync" while one runs, else empty.')] = ""
    approved: Annotated[bool, Meta(description="Whether an import was asked for after a preview. Until then nothing is imported.")] = False
    auto: Annotated[bool, Meta(description="Whether the account syncs by itself every hour (once approved).")] = False
    papers: Annotated[str, Meta(description='Which papers a sync brings: "all", "have" (only papers already in your library), "missing" (only papers not in it yet), "future" (only papers added to Mendeley since future_since) or "none".')] = "all"
    future_since: Annotated[str, Meta(description='For "future": the time (UTC, ISO 8601) from which papers added to Mendeley come.')] = ""
    preview_at: Annotated[float, Meta(description="When the last preview started, in Unix seconds. 0: none kept.")] = 0.0
    preview_ok: bool = False
    preview_error: str = ""
    preview_counts: Annotated[dict[str, int], Meta(description="The kept preview's papers by kind: new, existing, mendeley, duplicate, deleted.")] = {}
    push: Annotated[bool, Meta(description="Whether two-way sync is switched on: changes made here go to Mendeley too. It only pushes once push_approved is true as well.")] = False
    push_approved: Annotated[bool, Meta(description="Whether the first push was looked at and approved.")] = False
    push_scope: Annotated[str, Meta(description='Which papers are pushed: "linked_new" (papers linked to Mendeley, plus papers added here from push_since), "linked" (only papers linked to Mendeley) or "all".')] = "linked_new"
    push_conflicts: Annotated[str, Meta(description='A paper edited on both sides: "hold" (wait for your choice), "prma" (this server wins), "mendeley" (Mendeley wins) or "merge" (hold only the fields changed on both).')] = "hold"
    push_deletions: Annotated[str, Meta(description='A paper trashed on one side: "both" (trash it on the other too), "never" or "to_mendeley" (a trash here goes to Mendeley\'s trash; nothing comes back).')] = "both"
    push_since: Annotated[str, Meta(description="The time (UTC, ISO 8601) the first push was approved; papers added here from then on count as new. Empty before that.")] = ""
    conflict_count: Annotated[int, Meta(description="How many papers wait for a choice (edited on both sides).")] = 0
    push_preview_at: Annotated[float, Meta(description="When the last push preview started, in Unix seconds. 0: none kept.")] = 0.0
    push_preview_ok: bool = False
    push_preview_error: str = ""
    push_preview_counts: Annotated[dict[str, int], Meta(description="The kept push preview's counts: pushed_new, pushed_updated, conflicts, push_held, push_failed ...")] = {}


class MendeleyPreview(Reply, kw_only=True):
    """What an import would do, kept from the last preview. Nothing was written."""

    api_name: ClassVar[str] = "MendeleyPreview"
    at: Annotated[float, Meta(description="When the preview started, in Unix seconds.")]
    ok: bool
    error: str = ""
    papers: Annotated[str, Meta(description="The account's saved choice of papers: all, have, missing, future or none.")] = "all"
    future_since: Annotated[str, Meta(description='For "future": the time (UTC, ISO 8601) from which papers added to Mendeley come; empty until that choice is imported.')] = ""
    auto: bool = False
    approved: bool = False
    unticked: Annotated[list[str], Meta(description="Mendeley document ids left out by hand, saved with the last import.")] = []
    rows: Annotated[list[dict[str, Any]], Meta(description=(
        "One per Mendeley document: id, title, authors, year; kind (new: not in your library; existing: "
        "already in it; mendeley: brought by an earlier import; duplicate: another copy of a paper in "
        "Mendeley; deleted: imported once, since deleted here); action (add, fill, same, duplicate, none); "
        "key and matched (the paper here); fields (those an import fills); notes, pdfs, highlights (how many "
        "it brings); folders (Mendeley folder ids)."))] = []
    folders: Annotated[list[dict[str, Any]], Meta(description=(
        'Mendeley\'s folders, parents before children: id, name, parent (a folder id or empty), papers, choice '
        '(the saved one: a collection key, "new", "skip", or empty) and suggested (what an empty choice does: a '
        'collection key or "new").'))] = []
    collections: Annotated[list[dict[str, str]], Meta(description="Your library's collections to choose from: key, path.")] = []
    report: Annotated[dict[str, Any], Meta(description="The preview's counts, as if every paper were wanted.")] = {}


class ImportChoices(RequestType, kw_only=True):
    papers: Annotated[Literal["all", "have", "missing", "future", "none"], Meta(
        description='"all": add papers and fill the ones you have; "have": only fill the ones you have; "missing": only add '
        'the ones you do not have; "future": only papers added to Mendeley from now on (the first import with this choice '
        'sets "now"); "none": nothing.',
        extra={"error": "papers must be all, have, missing, future or none"})]
    auto: Annotated[bool, Meta(description="Sync by itself every hour after this, by these choices.")] = True
    folders: Annotated[dict[str, str], Meta(description='Mendeley folder id -> a collection key, "new" or "skip". A folder not named: where it went before, else the collection at the same path, else a new one.')] = {}
    unticked: Annotated[list[str], Meta(description="Mendeley document ids to leave out, now and in later syncs. At most 20000.")] = []


class AutoChoice(RequestType, kw_only=True):
    auto: Annotated[bool, Meta(description="Whether the account syncs by itself every hour.")]


class TwoWayChoices(RequestType, kw_only=True):
    scope: Annotated[Literal["linked_new", "linked", "all"], Meta(
        description='Which papers are pushed: "linked_new" (papers linked to Mendeley, plus papers added here from the first push on), "linked" (only papers linked to Mendeley) or "all" (every paper here).',
        extra={"error": "scope must be linked_new, linked or all"})]
    conflicts: Annotated[Literal["hold", "prma", "mendeley", "merge"], Meta(
        description='A paper edited on both sides: "hold" (wait for your choice), "prma" (this server wins), "mendeley" (Mendeley wins) or "merge" (hold only the fields changed on both).',
        extra={"error": "conflicts must be hold, prma, mendeley or merge"})]
    deletions: Annotated[Literal["both", "never", "to_mendeley"], Meta(
        description='A paper trashed on one side: "both" (trash it on the other too), "never", or "to_mendeley" (a trash here goes to Mendeley\'s trash; nothing comes back).',
        extra={"error": "deletions must be both, never or to_mendeley"})]


class PushApproval(RequestType, kw_only=True):
    unticked: Annotated[list[str], Meta(description="Keys of the papers to leave out of the first push (those the preview listed as create). At most 20000.")] = []


class PushPreview(Reply, kw_only=True):
    """What the first push would do, kept from the last push preview. Nothing was sent."""

    api_name: ClassVar[str] = "MendeleyPushPreview"
    at: Annotated[float, Meta(description="When the push preview started, in Unix seconds.")]
    ok: bool
    error: str = ""
    seconds: Annotated[float, Meta(description="How long it took.")] = 0.0
    approved: bool = False
    unticked: Annotated[list[str], Meta(description="Paper keys left out of the push by hand, saved with the approval.")] = []
    rows: Annotated[list[dict[str, Any]], Meta(description=(
        "One per paper: key, title, authors, year, doc_id (Mendeley document id, empty if none yet); action "
        "(create, update, held, skipped, failed, conflict or empty); fields (those pushed); notes, pdfs, "
        "highlights, folders (how many); trash (trash, restore or empty)."))] = []
    report: Annotated[dict[str, Any], Meta(description="The counts: pushed_new, pushed_updated, pushed_notes, pushed_files, pushed_highlights, pushed_folders, pushed_filed, trashed_there, restored_there, trashed_here, restored_here, conflicts, push_held, push_failed, push_skipped_by_you, push_errors.")] = {}


class ConflictRow(Reply, kw_only=True):
    api_name: ClassVar[str] = "MendeleyConflict"
    doc_id: Annotated[str, Meta(description="The Mendeley document id.")]
    key: Annotated[str, Meta(description="The paper's key here.")] = ""
    title: str = ""
    fields: Annotated[dict[str, dict[str, Any]], Meta(description="By field name: {here, there}, the two values. A value is a string, a list of strings (tags) or a list of [type, first, last] (creators).")] = {}
    at: Annotated[float, Meta(description="When the conflict was found, in Unix seconds.")] = 0.0


class MendeleyConflicts(Reply, kw_only=True):
    api_name: ClassVar[str] = "MendeleyConflicts"
    conflicts: list[ConflictRow] = []


class ResolveChoice(RequestType, kw_only=True):
    doc_id: Annotated[str, Meta(description="The Mendeley document id of the held paper.")]
    choice: Annotated[dict[str, Literal["here", "there"]], Meta(
        description='By field name: "here" keeps the value here (and sends it to Mendeley), "there" takes Mendeley\'s. A field not named keeps the value here.',
        extra={"error": 'each choice must be "here" or "there"'})] = {}


class ResolveReply(Reply, kw_only=True):
    api_name: ClassVar[str] = "MendeleyResolve"
    ok: bool
    error: Annotated[str, Meta(description="Why it was not settled. Empty when ok.")] = ""
    conflict_count: Annotated[int, Meta(description="How many papers still wait for a choice.")] = 0


class ConnectReply(Reply, kw_only=True):
    api_name: ClassVar[str] = "MendeleyConnect"
    url: Annotated[str, Meta(description="Mendeley's consent page: open it in this browser tab.")]


def _service(request: Request) -> MendeleyService:
    service = worlds.of(request).mendeley
    if service is None:
        raise Refused(409, "Mendeley is not available on this server")
    return service


def my_mendeley(request: Request, user_id: int) -> MyMendeley:
    service = _service(request)
    store = get_store(request)
    held = account.get(store, user_id, get_store(request).root)
    last = held.last if held is not None else {}
    kept = account.preview(store, user_id) if held is not None else None
    counts: dict[str, int] = {}
    for row in (kept or {}).get("report", {}).get("rows") or []:
        counts[str(row.get("kind") or "")] = counts.get(str(row.get("kind") or ""), 0) + 1
    two = account.two_way_of(store.get(account.BUCKET_MENDELEY_ACCOUNTS, user_id) or {}) if held is not None else account.TwoWay()
    pushed = (kept or {}).get("push") or {}
    needs = held is not None and (held.tokens is None or bool(last.get("needs_connect")) or bool((kept or {}).get("needs_connect")))
    return MyMendeley(
        configured=service.app().configured, connected=held is not None, name=held.name if held else "",
        needs_connect=needs, running=service.running(user_id) or "", running_kind=service.running_kind(user_id),
        last_at=float(last.get("at") or 0), last_ok=bool(last.get("ok")),
        last_error=str(last.get("error") or ""), last_report=dict(last.get("report") or {}),
        approved=bool(held and held.approved), auto=bool(held and held.auto),
        papers=held.choices.papers if held else "all",
        future_since=held.choices.since if held else "",
        preview_at=float((kept or {}).get("at") or 0), preview_ok=bool((kept or {}).get("ok")),
        preview_error=str((kept or {}).get("error") or ""), preview_counts=counts,
        push=two.push, push_approved=two.approved, push_scope=two.scope, push_conflicts=two.conflicts,
        push_deletions=two.deletions, push_since=two.since,
        conflict_count=len(account.conflicts(store, user_id)) if held is not None else 0,
        push_preview_at=float(pushed.get("at") or 0), push_preview_ok=bool(pushed.get("ok")),
        push_preview_error=str(pushed.get("error") or ""),
        push_preview_counts={k: v for k, v in (pushed.get("report") or {}).items() if isinstance(v, int) and not isinstance(v, bool)},
    )


def _connected(request: Request) -> Any:
    held = account.get(get_store(request), actor_from(request).user.id, get_store(request).root)
    if held is None:
        raise Refused(409, "connect a Mendeley account first")
    return held


@route(
    "GET /api/account/mendeley", summary="Your Mendeley account",
    tag=TAG, access=SESSION_ONLY,
    description="Whether a Mendeley account is connected, and how its last sync went.",
)
def get_my_mendeley(request: Request) -> MyMendeley:
    return my_mendeley(request, actor_from(request).user.id)


@route(
    "POST /api/account/mendeley/connect", summary="Connect your Mendeley account",
    tag=TAG, access=SESSION_ONLY, errors=(409,),
    description="Starts connecting: answers with Mendeley's consent page, which sends the browser back to this "
    "server's /mendeley/callback once you allow it.",
)
def connect_mendeley(request: Request, body: Empty) -> ConnectReply:
    service, actor = _service(request), actor_from(request)
    app = service.app()
    if not app.configured:
        raise Refused(409, "Mendeley is not set up on this server (config.yaml mendeley:)")
    state = secrets.token_urlsafe(32)
    now = time.time()
    with _states_lock:
        for old in [s for s, (_, _, expires) in _states.items() if expires < now]:
            _states.pop(old, None)
        _states[state] = (actor.user.id, _session_id(request), now + STATE_SECONDS)
    return ConnectReply(url=client.authorize_url(app, state))


@route(
    "POST /api/account/mendeley/sync", summary="Sync your Mendeley account now",
    tag=TAG, access=SESSION_ONLY, errors=(409,),
    description="Starts a sync in the background by your saved choices, once an import was asked for after a "
    "preview. GET /api/account/mendeley says how it goes.",
)
def sync_mendeley(request: Request, body: Empty) -> MyMendeley:
    service, actor = _service(request), actor_from(request)
    if not _connected(request).approved:
        raise Refused(409, "look at the preview and import first")
    service.start(actor.user.id)
    return my_mendeley(request, actor.user.id)


@route(
    "POST /api/account/mendeley/preview", summary="Preview a Mendeley import",
    tag=TAG, access=SESSION_ONLY, errors=(409,),
    description="Starts working out, in the background, what an import would do: every Mendeley document and "
    "folder, and what each would become here. Nothing is written. GET /api/account/mendeley says how it goes; "
    "GET /api/account/mendeley/preview has the result.",
)
def preview_mendeley(request: Request, body: Empty) -> MyMendeley:
    service, actor = _service(request), actor_from(request)
    _connected(request)
    service.start_preview(actor.user.id)
    return my_mendeley(request, actor.user.id)


@route(
    "GET /api/account/mendeley/preview", summary="The kept Mendeley preview",
    tag=TAG, access=SESSION_ONLY, errors=(404, 409),
    description="The last preview: each document and folder and what an import would do with it, your saved "
    "choices, and your collections to choose from.",
)
def get_mendeley_preview(request: Request) -> MendeleyPreview:
    held = _connected(request)
    kept = account.preview(get_store(request), held.user_id)
    if kept is None:
        raise Refused(404, "no preview yet")
    report = dict(kept.get("report") or {})
    rows, folders, collections = report.pop("rows", []), report.pop("folders", []), report.pop("collections", [])
    return MendeleyPreview(
        at=float(kept.get("at") or 0), ok=bool(kept.get("ok")), error=str(kept.get("error") or ""),
        papers=held.choices.papers, auto=held.auto if held.approved else True, approved=held.approved,
        future_since=held.choices.since, unticked=sorted(held.choices.unticked), rows=rows, folders=folders, collections=collections, report=report,
    )


@route(
    "POST /api/account/mendeley/import", summary="Import from Mendeley",
    tag=TAG, access=SESSION_ONLY, errors=(400, 409),
    description="Saves your choices (which papers, the folders, the papers left out, hourly or not) and starts "
    "an import of everything they allow, in the background. Later syncs keep to the same choices.",
)
def import_mendeley(request: Request, body: ImportChoices) -> MyMendeley:
    service, actor = _service(request), actor_from(request)
    held = _connected(request)
    if len(body.unticked) > 20000 or len(body.folders) > 5000:
        raise Refused(400, "too many ids")
    folders: dict[str, str] = {}
    for folder_id, choice in body.folders.items():
        choice = str(choice or "").strip()
        if not folder_id or len(folder_id) > 64 or len(choice) > 64:
            raise Refused(400, "a folder id or choice is not one")
        if choice:
            folders[folder_id] = choice
    unticked = frozenset(i for i in body.unticked if i and len(i) <= 64)
    if service.running(actor.user.id) is not None:
        raise Refused(409, "a preview or sync is running: wait for it to finish")
    # future counts from the first import that chose it; choosing it again keeps that time.
    since = ""
    if body.papers == "future":
        kept = held.choices
        since = kept.since if kept.papers == "future" and kept.since else time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    account.set_choices(get_store(request), actor.user.id,
                        account.Choices(papers=body.papers, folders=folders, unticked=unticked, since=since),
                        auto=body.auto, approved=True)
    service.start(actor.user.id, full=True)
    audit(request, KIND_AUTH, "mendeley import", {"user_id": actor.user.id, "papers": body.papers})
    return my_mendeley(request, actor.user.id)


@route(
    "POST /api/account/mendeley/auto", summary="Hourly Mendeley sync on or off",
    tag=TAG, access=SESSION_ONLY, errors=(409,),
    description="Whether your Mendeley account syncs by itself every hour, by the choices of your last import.",
)
def auto_mendeley(request: Request, body: AutoChoice) -> MyMendeley:
    actor = actor_from(request)
    _connected(request)
    account.set_auto(get_store(request), actor.user.id, body.auto)
    return my_mendeley(request, actor.user.id)


def _two_way(request: Request) -> account.TwoWay:
    held = _connected(request)
    return account.two_way_of(get_store(request).get(account.BUCKET_MENDELEY_ACCOUNTS, held.user_id) or {})


def _seconds(value: Any) -> float:
    """A kept time as Unix seconds: a number, or an ISO 8601 UTC time."""
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return calendar.timegm(time.strptime(str(value)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return 0.0


def _kept_push(request: Request, user_id: int) -> dict[str, Any] | None:
    kept = account.preview(get_store(request), user_id)
    return (kept or {}).get("push") or None


@route(
    "POST /api/account/mendeley/two-way", summary="Save the two-way sync settings",
    tag=TAG, access=SESSION_ONLY, errors=(400, 409),
    description="Saves which papers are pushed to Mendeley, what happens to a paper edited on both sides and "
    "what happens to a trashed paper. Allowed at any time; it does not switch pushing on.",
)
def save_two_way(request: Request, body: TwoWayChoices) -> MyMendeley:
    actor = actor_from(request)
    _connected(request)
    try:
        account.set_two_way(get_store(request), actor.user.id, scope=body.scope, conflicts=body.conflicts, deletions=body.deletions)
    except ValueError as error:
        raise Refused(400, str(error))
    audit(request, KIND_AUTH, "mendeley two-way settings", {"user_id": actor.user.id, "scope": body.scope,
                                                             "conflicts": body.conflicts, "deletions": body.deletions})
    return my_mendeley(request, actor.user.id)


@route(
    "POST /api/account/mendeley/pull", summary="Pull from Mendeley now",
    tag=TAG, access=SESSION_ONLY, errors=(409,),
    description="Starts a sync in the background that only brings Mendeley's changes here; nothing is pushed.",
)
def pull_mendeley(request: Request, body: Empty) -> MyMendeley:
    service, actor = _service(request), actor_from(request)
    if not _connected(request).approved:
        raise Refused(409, "look at the preview and import first")
    service.start(actor.user.id, push=False)
    return my_mendeley(request, actor.user.id)


@route(
    "POST /api/account/mendeley/push", summary="Push to Mendeley now",
    tag=TAG, access=SESSION_ONLY, errors=(409,),
    description="Starts a sync in the background that only sends this library's changes to Mendeley. Needs "
    "two-way sync switched on and approved.",
)
def push_mendeley(request: Request, body: Empty) -> MyMendeley:
    service, actor = _service(request), actor_from(request)
    if not _connected(request).approved:
        raise Refused(409, "look at the preview and import first")
    if not _two_way(request).on:
        raise Refused(409, "two-way sync is not on: preview the first push and approve it")
    service.start(actor.user.id, pull=False)
    return my_mendeley(request, actor.user.id)


@route(
    "POST /api/account/mendeley/push-preview", summary="Preview the first push to Mendeley",
    tag=TAG, access=SESSION_ONLY, errors=(409,),
    description="Starts working out, in the background, what a push would do: nothing is sent and nothing is "
    "written. GET /api/account/mendeley says how it goes; GET /api/account/mendeley/push-preview has the result.",
)
def start_push_preview(request: Request, body: Empty) -> MyMendeley:
    service, actor = _service(request), actor_from(request)
    if not _connected(request).approved:
        raise Refused(409, "look at the preview and import first")
    service.start_push_preview(actor.user.id)
    return my_mendeley(request, actor.user.id)


@route(
    "GET /api/account/mendeley/push-preview", summary="The kept push preview",
    tag=TAG, access=SESSION_ONLY, errors=(404, 409),
    description="The last push preview: each paper and what a push would do with it.",
)
def get_push_preview(request: Request) -> PushPreview:
    held = _connected(request)
    kept = _kept_push(request, held.user_id)
    if kept is None:
        raise Refused(404, "no push preview yet")
    two = _two_way(request)
    report = dict(kept.get("report") or {})
    rows = report.pop("push_rows", [])
    return PushPreview(
        at=float(kept.get("at") or 0), ok=bool(kept.get("ok")), error=str(kept.get("error") or ""),
        seconds=float(kept.get("seconds") or 0), approved=two.approved, unticked=sorted(two.unticked),
        rows=rows, report=report,
    )


@route(
    "POST /api/account/mendeley/push-approve", summary="Approve the first push",
    tag=TAG, access=SESSION_ONLY, errors=(400, 409),
    description="After looking at the push preview: switches two-way sync on, remembers the papers left out, "
    "and starts a sync that pushes. Later syncs push too.",
)
def approve_push(request: Request, body: PushApproval) -> MyMendeley:
    service, actor = _service(request), actor_from(request)
    held = _connected(request)
    if not held.approved:
        raise Refused(409, "look at the preview and import first")
    if len(body.unticked) > 20000:
        raise Refused(400, "too many ids")
    kept = _kept_push(request, actor.user.id)
    if kept is None or not kept.get("ok"):
        raise Refused(409, "preview the first push before approving it")
    if service.running(actor.user.id) is not None:
        raise Refused(409, "a preview or sync is running: wait for it to finish")
    two = _two_way(request)
    since = two.since or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    account.set_two_way(get_store(request), actor.user.id, push=True, approved=True, since=since,
                        unticked=[k for k in body.unticked if k and len(k) <= 64])
    service.start(actor.user.id)
    audit(request, KIND_AUTH, "mendeley push approved", {"user_id": actor.user.id})
    return my_mendeley(request, actor.user.id)


@route(
    "POST /api/account/mendeley/push-off", summary="Turn pushing to Mendeley off",
    tag=TAG, access=SESSION_ONLY, errors=(409,),
    description="Stops sending changes to Mendeley. The approval is kept: turning it on again needs no new preview.",
)
def push_off(request: Request, body: Empty) -> MyMendeley:
    actor = actor_from(request)
    _connected(request)
    account.set_two_way(get_store(request), actor.user.id, push=False)
    audit(request, KIND_AUTH, "mendeley push off", {"user_id": actor.user.id})
    return my_mendeley(request, actor.user.id)


@route(
    "POST /api/account/mendeley/push-on", summary="Turn pushing to Mendeley back on",
    tag=TAG, access=SESSION_ONLY, errors=(409,),
    description="Switches pushing on again after it was approved once.",
)
def push_on(request: Request, body: Empty) -> MyMendeley:
    actor = actor_from(request)
    _connected(request)
    if not _two_way(request).approved:
        raise Refused(409, "preview the first push and approve it first")
    account.set_two_way(get_store(request), actor.user.id, push=True)
    audit(request, KIND_AUTH, "mendeley push on", {"user_id": actor.user.id})
    return my_mendeley(request, actor.user.id)


@route(
    "GET /api/account/mendeley/conflicts", summary="Papers waiting for your choice",
    tag=TAG, access=SESSION_ONLY, errors=(409,),
    description="Papers edited both here and in Mendeley, with the two values of each field in question.",
)
def get_conflicts(request: Request) -> MendeleyConflicts:
    held = _connected(request)
    rows = [ConflictRow(doc_id=str(doc_id), key=str(row.get("key") or ""), title=str(row.get("title") or ""),
                        fields=dict(row.get("fields") or {}), at=_seconds(row.get("at")))
            for doc_id, row in account.conflicts(get_store(request), held.user_id).items()]
    rows.sort(key=lambda row: (row.title.lower(), row.doc_id))
    return MendeleyConflicts(conflicts=rows)


@route(
    "POST /api/account/mendeley/resolve", summary="Settle a paper edited on both sides",
    tag=TAG, access=SESSION_ONLY, errors=(409, 424),
    description="Says, field by field, whose value stays. Mendeley gets the fields won here; this library gets "
    "the ones Mendeley won. ok is false with an error when it was not settled (for example Mendeley changed the "
    "paper again: the conflict is kept, read it once more).",
)
def resolve_conflict(request: Request, body: ResolveChoice) -> ResolveReply:
    service, actor = _service(request), actor_from(request)
    _connected(request)
    try:
        answer = service.resolve(actor.user.id, body.doc_id, dict(body.choice))
    except client.MendeleyError as error:
        raise Refused(424, str(error))
    audit(request, KIND_AUTH, "mendeley conflict resolved", {"user_id": actor.user.id, "ok": bool(answer.get("ok"))})
    return ResolveReply(ok=bool(answer.get("ok")), error=str(answer.get("error") or ""),
                        conflict_count=len(account.conflicts(get_store(request), actor.user.id)))


@route(
    "POST /api/account/mendeley/disconnect", summary="Disconnect your Mendeley account",
    tag=TAG, access=SESSION_ONLY,
    description="Forgets the account's sign-in. The papers it brought stay in your library. To withdraw this "
    "server's access on Mendeley's side too, remove it under Mendeley's Settings > Connections.",
)
def disconnect_mendeley(request: Request, body: Empty) -> MyMendeley:
    actor = actor_from(request)
    if account.disconnect(get_store(request), actor.user.id):
        audit(request, KIND_AUTH, "mendeley disconnected", {"user_id": actor.user.id})
    return my_mendeley(request, actor.user.id)


def _session_id(request: Request) -> str:
    """The session, named with its instance: a connect started in one
    instance never finishes in another, whatever ids the two share."""
    actor = actor_from(request)
    session = getattr(actor, "session", None) if actor is not None else None
    secret_hash = str(getattr(session, "secret_hash", "") or "")
    return f"{get_store(request).scope}:{secret_hash}" if secret_hash else ""


def _back(error: str = "") -> Response:
    query = "?" + urllib.parse.urlencode({"mendeley": "error", "reason": error[:200]}) if error else "?mendeley=connected"
    return RedirectResponse(RETURN_PATH + query, status_code=303)


def _hop(request: Request) -> Response:
    """The session cookie is SameSite=Strict, so the browser leaves it off
    the redirect from Mendeley (a navigation that began on another site).
    This page asks for the same address again at once; that request begins
    here, so the cookie goes with it. The page holds no script (the
    Content-Security-Policy allows none inline) and is never cached."""
    query = [(k, v) for k, v in request.query_params.multi_items() if k != "hop"] + [("hop", "1")]
    again = html.escape("/mendeley/callback?" + urllib.parse.urlencode(query), quote=True)
    body = (f'<!DOCTYPE html><html><head><meta charset="utf-8"><meta http-equiv="refresh" content="0;url={again}">'
            f'<title>Connecting Mendeley</title></head><body><p><a href="{again}">Continue</a></p></body></html>')
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


async def callback(request: Request) -> Response:
    """Where Mendeley sends the browser back: ?code=&state=, or ?error=."""
    from starlette.concurrency import run_in_threadpool

    actor = actor_from(request)
    if actor is None or actor.session is None:
        if request.query_params.get("hop"):
            return _back("sign in to this server first, then connect again")
        return _hop(request)
    state = request.query_params.get("state", "")
    session_id = _session_id(request)
    with _states_lock:
        now = time.time()
        for old in [s for s, u in _used.items() if u.at + USED_SECONDS < now]:
            _used.pop(old, None)
        held = _states.pop(state, None) if state else None
        repeat = _used.get(state) if state and held is None else None
        used = None
        if held is not None:
            used = _used[state] = _Used(held[0], held[1])
    if repeat is not None and repeat.user_id == actor.user.id and repeat.session_id == session_id:
        if not await run_in_threadpool(repeat.done.wait, 30):
            return _back("still connecting: reload this page in a moment")
        return _back(repeat.error)
    if held is None or held[2] < time.time() or held[0] != actor.user.id or held[1] != session_id:
        if used is not None:
            used.error = "that sign-in did not start here or took too long: connect again"
            used.done.set()
        return _back("that sign-in did not start here or took too long: connect again")
    assert used is not None
    try:
        return await _finish(request, actor, used)
    finally:
        used.done.set()


async def _finish(request: Request, actor: Any, used: _Used) -> Response:
    from starlette.concurrency import run_in_threadpool

    def refuse(error: str) -> Response:
        used.error = error
        return _back(error)

    if request.query_params.get("error"):
        return refuse("Mendeley was not allowed to connect")
    code = request.query_params.get("code", "")
    if not code:
        return refuse("Mendeley sent no sign-in code")
    service = worlds.of(request).mendeley
    if service is None:
        return refuse("Mendeley is not available on this server")

    def finish() -> str:
        app = service.app()
        try:
            tokens = client.exchange_code(app, code, service.opener)
            profile = client.Client(app, tokens, opener=service.opener).profile()
        except client.MendeleyError as error:
            return str(error)
        account.connect(get_store(request), actor.user.id, tokens, profile, get_store(request).root)
        held = account.get(get_store(request), actor.user.id, get_store(request).root)
        if held is not None and held.approved:
            service.start(actor.user.id)  # connected again: it carries on by its choices
        else:
            service.start_preview(actor.user.id)  # nothing comes before its user says so
        return ""

    error = await run_in_threadpool(finish)
    if error:
        return refuse(error)
    audit(request, KIND_AUTH, "mendeley connected", {"user_id": actor.user.id})
    return _back()
