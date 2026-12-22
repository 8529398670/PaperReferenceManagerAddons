"""Your library proxy (EZproxy), on the Account screen: the login prefix and
the session cookie the Import screen fetches paywalled PDFs with. See
app/models/user_proxy.py.

Setting, clearing and testing are for a person at the page (session only).
The one exception is POST /api/account/proxy/cookie, which the PRMA browser
connector calls with the person's own API key whenever their EZproxy cookie
changes in the browser: it can only replace that person's cookie, and only
with cookies of their own proxy's domain. Nothing here answers with the
cookie, and a refusal never repeats it.

What the connector sends is tried on the proxy before it replaces the stored
cookie. A browser signed out of the library still holds other cookies of the
proxy's domain (publishers served through it set their own), and those sent on
their own would otherwise overwrite a session that works.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Annotated, ClassVar, Literal

from msgspec import Meta
from starlette.requests import Request

from app.apidocs import SESSION_ONLY, Reply, route
from app.apidocs import Request as RequestType
from app.core import instances
from app.core.logs import KIND_AUTH
from app.core.security import actor_from
from app import worlds
from app.imports import keepalive, proxy
from app.imports.fetch import FetchError, Fetcher
from app.models import to_iso, user_proxy, users
from app.models.users import User
from app.routes.helpers import Refused, get_config, get_store
from app.routes.logs import audit

TAG = "Account"
# A paywalled paper every university library subscribes to (Nature, 2015).
TEST_DOI = "10.1038/nature14539"
SYNC_MIN_SECONDS = 5
# A cookie the proxy did not let in is not tried again for this long, however
# often the connector sends it; nor is a stored one that has ended.
SYNC_RETRY_SECONDS = 120
LOOK_SECONDS = 60
# (instance, user id) -> when its cookie last changed: account ids repeat
# from one instance to the next.
_last_sync: dict[tuple[str, int], tuple[float, str]] = {}
# The same, for the last cookie it was sent that did not work.
_turned_away: dict[tuple[str, int], tuple[float, str]] = {}
_sync_lock = threading.Lock()


class MyProxy(Reply, kw_only=True):
    """Your library proxy, for fetching papers on the Import screen."""

    api_name: ClassVar[str] = "MyProxy"
    login: Annotated[str, Meta(description="The login prefix: your own, else one made from the server's proxy link. Empty: none.")]
    own_login: Annotated[bool, Meta(description="Whether login is one you set, rather than the server's.")]
    suffix: Annotated[str, Meta(description="The proxy's domain, from the login prefix.")]
    cookie_set: Annotated[bool, Meta(description="Whether a session cookie is stored. The cookie itself is never sent back.")]
    cookie_set_at: Annotated[str, Meta(description="When the cookie was stored (ISO 8601). Empty when none is.")]
    state: Annotated[str, Meta(description='The session, when last checked: "ok", "ended" (sign in again), "unknown" (not checked yet) or "none" (no cookie).')]
    sign_in_url: Annotated[str, Meta(description="Where to sign in to the proxy. Empty with no proxy.")]
    waiting: Annotated[int, Meta(description="Papers whose PDF is fetched once you sign in again.")]


@dataclass(frozen=True)
class ProxySession:
    """A person's proxy session, as the pages and the agents are told it."""

    state: str
    sign_in_url: str
    waiting: int
    checked_at: float
    message: str


def _keeper(request: Request) -> keepalive.KeepAlive:
    return worlds.of(request).proxy_keepalive


def proxy_session(request: Request, user: User, max_age: float | None = None) -> ProxySession:
    """The person's session: what is known of it, or with max_age (seconds)
    asking the proxy when that is older."""
    found = proxy_for(request, user)
    seen = _keeper(request).seen(user) if max_age is None else _keeper(request).look(user, max_age)
    link, waiting = user_proxy.sign_in_url(found), len(user.proxy_waiting)
    how = (f"sign in at {link} in the browser that has the PRMA References connector, which sends the new session here, "
           "or save the cookie at /account/proxy")
    after = " Papers imported meanwhile are saved, and their PDFs are fetched by themselves after the sign-in."
    message = ""
    if not found.suffix:
        message = "No library proxy is set, so only open-access PDFs are fetched. Set one at /account/proxy."
    elif seen.state == keepalive.NONE:
        message = f"No library proxy session is saved, so only open-access PDFs are fetched. The account's owner must {how}."
    elif seen.state == keepalive.ENDED:
        message = f"The library proxy session has ended. The account's owner must {how}.{after}"
    return ProxySession(seen.state, link, waiting, seen.at, message)


def my_proxy(request: Request, user: User) -> MyProxy:
    cfg = get_config(request)
    found = user_proxy.of(user, get_store(request).root, cfg.library.proxy_url)
    if get_store(request).scope == instances.CONTROL_SCOPE:
        # /api/me answers the container's owner too, who has no library.
        session = ProxySession(keepalive.NONE, user_proxy.sign_in_url(found), 0, 0.0, "")
    else:
        session = proxy_session(request, user)
    return MyProxy(login=found.login, own_login=bool(user.proxy_login), suffix=found.suffix, cookie_set=bool(found.cookie),
                   cookie_set_at=to_iso(found.set_at) or "", state=session.state, sign_in_url=session.sign_in_url, waiting=session.waiting)


def _fresh(request: Request) -> User:
    user = users.get_user(get_store(request), actor_from(request).user.id)
    if user is None:
        raise Refused.internal("proxy: the signed-in account has no record")
    return user


class SetMyProxy(RequestType):
    login: Annotated[str, Meta(max_length=user_proxy.MAX_LOGIN, description="Your library's proxy login prefix, such as https://login.ezproxy.example.edu/login?url=. Empty: the server's.")] = ""
    cookie: Annotated[str, Meta(max_length=user_proxy.MAX_COOKIE + 64, description="The proxy's session cookie as name=value (several joined by ;). Empty keeps the one stored.")] = ""


@route(
    "POST /api/account/proxy", summary="Set your library proxy",
    tag=TAG, access=SESSION_ONLY, errors=(400,),
    description="The login prefix of your library's proxy (EZproxy) and, optionally, its session cookie, which the "
    "Import screen fetches paywalled PDFs with. The cookie is sealed and never sent back.",
)
def set_my_proxy(request: Request, body: SetMyProxy) -> MyProxy:
    store, cfg, actor = get_store(request), get_config(request), actor_from(request)
    try:
        login = user_proxy.check_login(body.login)
        cookie = user_proxy.check_cookie(body.cookie) if body.cookie.strip() else ""
    except user_proxy.ProxyError as invalid:
        raise Refused(400, str(invalid)) from None
    if login != actor.user.proxy_login:
        user_proxy.set_login(store, actor.user.id, login)
    if cookie:
        user_proxy.set_cookie(store, actor.user.id, cookie, get_store(request).root)
        if _keeper(request).look(_fresh(request)).state == keepalive.OK:
            _resume(request)
    audit(request, KIND_AUTH, "library proxy set", {"user_id": actor.user.id, "cookie": bool(cookie)})
    return my_proxy(request, _fresh(request))


class Empty(RequestType):
    pass


@route(
    "POST /api/account/proxy/clear", summary="Forget your library proxy",
    tag=TAG, access=SESSION_ONLY,
    description="Forget your proxy login prefix and its cookie. The Import screen then fetches open-access copies only.",
)
def clear_my_proxy(request: Request, body: Empty) -> MyProxy:
    actor = actor_from(request)
    user_proxy.clear(get_store(request), actor.user.id)
    audit(request, KIND_AUTH, "library proxy cleared", {"user_id": actor.user.id})
    return my_proxy(request, _fresh(request))


class ProxyTestReply(Reply, kw_only=True):
    api_name: ClassVar[str] = "ProxyTest"
    state: Annotated[Literal["ok", "login", "failed"], Meta(description='"ok": a paywalled paper opened through your proxy. "login": the proxy asked you to sign in, so the cookie has run out or is tied to your browser. "failed": see message.')]
    message: str


@route(
    "POST /api/account/proxy/test", summary="Try your library proxy",
    tag=TAG, access=SESSION_ONLY, errors=(400,),
    description=f"Opens a paywalled paper (doi:{TEST_DOI}) through your proxy with your stored cookie, and says "
    "whether the proxy let it through.",
)
def test_my_proxy(request: Request, body: Empty) -> ProxyTestReply:
    cfg = get_config(request)
    found = user_proxy.of(_fresh(request), get_store(request).root, cfg.library.proxy_url)
    if not found.suffix:
        raise Refused(400, "set your library proxy's login prefix first")
    if not found.cookie:
        raise Refused(400, "save your proxy's session cookie first")
    fetcher = Fetcher(cookie=found.cookie, suffix=found.suffix)
    try:
        page = fetcher.get(proxy.to_proxy(f"https://doi.org/{TEST_DOI}", found.suffix))
    except FetchError as error:
        return ProxyTestReply(state="failed", message=str(error))
    if page.login:
        return ProxyTestReply(state="login", message="the proxy asked you to sign in: sign in to your library in your browser, then save the new cookie")
    if page.status >= 400:
        return ProxyTestReply(state="failed", message=f"the proxy answered {page.status}")
    return ProxyTestReply(state="ok", message="your proxy let a paywalled paper through")


class BrowserCookie(RequestType):
    name: Annotated[str, Meta(max_length=128)]
    value: Annotated[str, Meta(max_length=user_proxy.MAX_COOKIE)]
    domain: Annotated[str, Meta(max_length=255, description="The cookie's domain, as the browser holds it.")]


class SyncCookie(RequestType):
    cookies: Annotated[list[BrowserCookie], Meta(max_length=50, description="The browser's cookies for your proxy's domain. Others are refused.")]
    login: Annotated[str, Meta(max_length=user_proxy.MAX_LOGIN, description="The login prefix the connector is set to. Used only when you have none, nor has the server.")] = ""


class SyncCookieReply(Reply, kw_only=True):
    api_name: ClassVar[str] = "ProxyCookieSync"
    ok: bool
    changed: Annotated[bool, Meta(description="false when the stored cookie was already exactly this, or when the proxy did not let this one in, so the stored one was kept.")]


@route(
    "POST /api/account/proxy/cookie", summary="Keep your proxy cookie fresh",
    tag=TAG, errors=(400, 429),
    description="For the PRMA browser connector: the browser's cookies for your library proxy's domain, sent "
    "whenever they change, so the Import screen keeps fetching as you. Replaces only your own stored cookie, and only "
    "when the proxy lets the new one in; cookies of any other domain are refused. A new session also fetches the PDFs "
    "that waited for it.",
    mcp_http="The browser connector's; an agent never holds your proxy cookie.",
)
def sync_my_proxy_cookie(request: Request, body: SyncCookie) -> SyncCookieReply:
    store, cfg, actor = get_store(request), get_config(request), actor_from(request)
    user = _fresh(request)
    if not user.proxy_login and not user_proxy.default_login(cfg.library.proxy_url) and body.login.strip():
        try:
            login = user_proxy.check_login(body.login)
        except user_proxy.ProxyError as invalid:
            raise Refused(400, str(invalid)) from None
        user_proxy.set_login(store, user.id, login)
        user = _fresh(request)
    found = user_proxy.of(user, get_store(request).root, cfg.library.proxy_url)
    try:
        cookie = user_proxy.from_browser([{"name": c.name, "value": c.value, "domain": c.domain} for c in body.cookies], found.suffix)
    except user_proxy.ProxyError as invalid:
        raise Refused(400, str(invalid)) from None
    keeper, who = _keeper(request), (store.scope, user.id)
    if cookie == found.cookie:
        # The same cookie can come back to life: a proxy may keep it across a
        # sign-out and a new sign-in.
        if keeper.seen(user).state == keepalive.ENDED and keeper.look(user, SYNC_RETRY_SECONDS).state == keepalive.OK:
            _resume(request)
        return SyncCookieReply(ok=True, changed=False)
    now, mark = time.monotonic(), keepalive.mark_of(found.suffix, cookie)
    with _sync_lock:
        away = _turned_away.get(who)
        if away is not None and away[1] == mark and now - away[0] < SYNC_RETRY_SECONDS:
            return SyncCookieReply(ok=True, changed=False)
        last = _last_sync.get(who)
        if last is not None and now - last[0] < SYNC_MIN_SECONDS:
            raise Refused(429, f"at most one change every {SYNC_MIN_SECONDS} seconds")
        _last_sync[who] = (now, "")
    state = keeper.try_cookie(cookie, found.suffix)
    # With the proxy out of reach there is only the names to go by: a cookie
    # that lacks one the stored session has is not that session renewed.
    if state == keepalive.ENDED or (state == keepalive.UNKNOWN and not user_proxy.names_of(cookie) >= user_proxy.names_of(found.cookie)):
        with _sync_lock:
            _turned_away[who] = (now, mark)
        return SyncCookieReply(ok=True, changed=False)
    user_proxy.set_cookie(store, user.id, cookie, get_store(request).root)
    keeper.note(user.id, mark, state)
    audit(request, KIND_AUTH, "library proxy cookie refreshed", {"user_id": actor.user.id})
    if state == keepalive.OK:
        _resume(request)
    return SyncCookieReply(ok=True, changed=True)


def _resume(request: Request) -> None:
    """Fetches the PDFs that waited for this sign-in."""
    from app.routes.import_resume import resume

    resume(request)


class ProxyStatus(Reply, kw_only=True):
    api_name: ClassVar[str] = "ProxyStatus"
    state: Annotated[Literal["ok", "ended", "unknown", "none"], Meta(description='"ok": signed in, so paywalled PDFs are fetched. "ended": a person must sign in again. "unknown": the proxy could not be reached. "none": no session is saved.')]
    proxy: Annotated[str, Meta(description="The proxy's domain. Empty when none is set.")]
    sign_in_url: Annotated[str, Meta(description="Where the account's owner signs in. Empty with no proxy.")]
    checked_at: Annotated[float, Meta(description="When the proxy was last asked, in Unix seconds. 0: never.")]
    waiting: Annotated[int, Meta(description="Papers saved without their PDF, which is fetched after the next sign-in.")]
    message: Annotated[str, Meta(description="What to tell the account's owner. Empty when nothing is needed.")]


@route(
    "GET /api/account/proxy/status", summary="Whether your library proxy is signed in",
    tag=TAG, mcp="proxy_status", read_only=True,
    description="Whether paywalled PDFs can be fetched through your library proxy (EZproxy) right now, checked with the "
    "proxy at most once a minute. An agent cannot sign in: when state is ended or none, pass message on to the person. "
    "Importing still works meanwhile; the PDFs follow after the sign-in. Never answers with the cookie.",
)
def proxy_status(request: Request, body: Empty) -> ProxyStatus:
    user = _fresh(request)
    session = proxy_session(request, user, LOOK_SECONDS)
    return ProxyStatus(state=session.state, proxy=proxy_for(request, user).suffix, sign_in_url=session.sign_in_url,  # type: ignore[arg-type]
                       checked_at=session.checked_at, waiting=session.waiting, message=session.message)


def proxy_for(request: Request, user: User) -> user_proxy.Proxy:
    """The person's proxy, for the import routes."""
    cfg = get_config(request)
    return user_proxy.of(user, get_store(request).root, cfg.library.proxy_url)
