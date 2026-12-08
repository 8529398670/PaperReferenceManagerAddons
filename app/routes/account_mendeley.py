"""Your Mendeley account, on the Account screen: connect it (OAuth), sync it
now, see how the last sync went, disconnect it. See app/mendeley/.

Session only: connecting an account is done by a person at the page, never
by an API key or an agent. The tokens are never sent back.

Connecting goes Account screen -> Mendeley's consent page -> GET
/mendeley/callback (the app's registered Redirect URL) -> back to the Account
screen. The state Mendeley carries through is a one-time random value bound
to the account and the session that asked, good for ten minutes.
"""
from __future__ import annotations

import html
import secrets
import threading
import time
import urllib.parse
from typing import Annotated, Any, ClassVar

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

TAG = "Account"
STATE_SECONDS = 600
RETURN_PATH = "/account"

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
    last_report: Annotated[dict[str, Any], Meta(description="The last sync's counts: papers, new, updated, unchanged, notes_new, files_new, annotations_new, collections_new, deleted_upstream ...")] = {}


class ConnectReply(Reply, kw_only=True):
    api_name: ClassVar[str] = "MendeleyConnect"
    url: Annotated[str, Meta(description="Mendeley's consent page: open it in this browser tab.")]


def _service(request: Request) -> MendeleyService:
    service = getattr(request.app.state, "mendeley", None)
    if service is None:
        raise Refused(409, "Mendeley is not available on this server")
    return service


def my_mendeley(request: Request, user_id: int) -> MyMendeley:
    service = _service(request)
    held = account.get(get_store(request), user_id, get_config(request).secret_key)
    last = held.last if held is not None else {}
    return MyMendeley(
        configured=service.app().configured, connected=held is not None, name=held.name if held else "",
        needs_connect=held is not None and (held.tokens is None or bool(last.get("needs_connect"))),
        running=service.running(user_id) or "", last_at=float(last.get("at") or 0), last_ok=bool(last.get("ok")),
        last_error=str(last.get("error") or ""), last_report=dict(last.get("report") or {}),
    )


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
    description="Starts a sync in the background (one runs every hour anyway). GET /api/account/mendeley says how it goes.",
)
def sync_mendeley(request: Request, body: Empty) -> MyMendeley:
    service, actor = _service(request), actor_from(request)
    if account.get(get_store(request), actor.user.id, get_config(request).secret_key) is None:
        raise Refused(409, "connect a Mendeley account first")
    service.start(actor.user.id)
    return my_mendeley(request, actor.user.id)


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
    actor = actor_from(request)
    session = getattr(actor, "session", None) if actor is not None else None
    return str(getattr(session, "secret_hash", "") or "")


def _back(error: str = "") -> Response:
    query = "?" + urllib.parse.urlencode({"mendeley": "error", "reason": error[:200]}) if error else "?mendeley=connected"
    return RedirectResponse(RETURN_PATH + query + "#mendeley", status_code=303)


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
    service = getattr(request.app.state, "mendeley", None)
    if service is None:
        return refuse("Mendeley is not available on this server")

    def finish() -> str:
        app = service.app()
        try:
            tokens = client.exchange_code(app, code, service.opener)
            profile = client.Client(app, tokens, opener=service.opener).profile()
        except client.MendeleyError as error:
            return str(error)
        account.connect(get_store(request), actor.user.id, tokens, profile, get_config(request).secret_key)
        service.start(actor.user.id)
        return ""

    error = await run_in_threadpool(finish)
    if error:
        return refuse(error)
    audit(request, KIND_AUTH, "mendeley connected", {"user_id": actor.user.id})
    return _back()
