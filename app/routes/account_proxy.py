"""Your library proxy (EZproxy), on the Account screen: the login prefix and
the session cookie the Import screen fetches paywalled PDFs with. See
app/models/user_proxy.py.

Setting, clearing and testing are for a person at the page (session only).
The one exception is POST /api/account/proxy/cookie, which the PRMA browser
connector calls with the person's own API key whenever their EZproxy cookie
changes in the browser: it can only replace that person's cookie, and only
with cookies of their own proxy's domain. Nothing here answers with the
cookie, and a refusal never repeats it.
"""
from __future__ import annotations

import threading
import time
from typing import Annotated, Any, ClassVar, Literal

from msgspec import Meta
from starlette.requests import Request

from app.apidocs import SESSION_ONLY, Reply, route
from app.apidocs import Request as RequestType
from app.core.logs import KIND_AUTH
from app.core.security import actor_from
from app.imports import proxy
from app.imports.fetch import FetchError, Fetcher
from app.models import to_iso, user_proxy, users
from app.models.users import User
from app.routes.helpers import Refused, get_config, get_store
from app.routes.logs import audit

TAG = "Account"
# A paywalled paper every university library subscribes to (Nature, 2015).
TEST_DOI = "10.1038/nature14539"
SYNC_MIN_SECONDS = 5
# (instance, user id) -> when its cookie last changed: account ids repeat
# from one instance to the next.
_last_sync: dict[tuple[str, int], tuple[float, str]] = {}
_sync_lock = threading.Lock()


class MyProxy(Reply, kw_only=True):
    """Your library proxy, for fetching papers on the Import screen."""

    api_name: ClassVar[str] = "MyProxy"
    login: Annotated[str, Meta(description="The login prefix: your own, else one made from the server's proxy link. Empty: none.")]
    own_login: Annotated[bool, Meta(description="Whether login is one you set, rather than the server's.")]
    suffix: Annotated[str, Meta(description="The proxy's domain, from the login prefix.")]
    cookie_set: Annotated[bool, Meta(description="Whether a session cookie is stored. The cookie itself is never sent back.")]
    cookie_set_at: Annotated[str, Meta(description="When the cookie was stored (ISO 8601). Empty when none is.")]


def my_proxy(request: Request, user: User) -> MyProxy:
    cfg = get_config(request)
    found = user_proxy.of(user, get_store(request).root, cfg.library.proxy_url)
    return MyProxy(login=found.login, own_login=bool(user.proxy_login), suffix=found.suffix, cookie_set=bool(found.cookie),
                   cookie_set_at=to_iso(found.set_at) or "")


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
    changed: Annotated[bool, Meta(description="false when the stored cookie was already exactly this.")]


@route(
    "POST /api/account/proxy/cookie", summary="Keep your proxy cookie fresh",
    tag=TAG, errors=(400, 429),
    description="For the PRMA browser connector: the browser's cookies for your library proxy's domain, sent "
    "whenever they change, so the Import screen keeps fetching as you. Replaces only your own stored cookie; "
    "cookies of any other domain are refused.",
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
    if cookie == found.cookie:
        return SyncCookieReply(ok=True, changed=False)
    now = time.monotonic()
    with _sync_lock:
        last = _last_sync.get((store.scope, user.id))
        if last is not None and now - last[0] < SYNC_MIN_SECONDS:
            raise Refused(429, f"at most one change every {SYNC_MIN_SECONDS} seconds")
        _last_sync[(store.scope, user.id)] = (now, "")
    user_proxy.set_cookie(store, user.id, cookie, get_store(request).root)
    audit(request, KIND_AUTH, "library proxy cookie refreshed", {"user_id": actor.user.id})
    return SyncCookieReply(ok=True, changed=True)


def proxy_for(request: Request, user: User) -> Any:
    """The person's proxy, for the import routes."""
    cfg = get_config(request)
    return user_proxy.of(user, get_store(request).root, cfg.library.proxy_url)
