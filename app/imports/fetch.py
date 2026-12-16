"""The one way an import reaches outside: GET a URL someone pasted, a landing
page, a PDF.

A pasted URL is anyone's choice of address, so every hop is held to the
rules user_library.public_host keeps for a person's own library: http or
https only, and a host whose every address is public -- never this machine or
the network beside it. Redirects are followed here, one at a time, so each is
checked before it is asked (urllib's own would follow them unchecked).

The person's EZproxy cookie goes only to hosts under their proxy's domain.
Cookies the sites set along the way (publishers lean on them between
redirects) are kept for the one import and never stored.

No third-party HTTP library, like the rest of the app.
"""
from __future__ import annotations

import http.cookiejar
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urljoin, urlparse

from app.imports import proxy

# Publishers turn away a bare client name; this one still says what it is.
USER_AGENT = "Mozilla/5.0 (compatible; paper-reference-manager/1.0 import)"
TIMEOUT_SECONDS = 30
MAX_REDIRECTS = 6
MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_PDF_BYTES = 100 * 1024 * 1024
REDIRECTS = (301, 302, 303, 307, 308)
CHALLENGE_HEADERS = ("cf-mitigated", "x-amzn-waf-action")


class FetchError(Exception):
    """A fetch that could not be made or was refused. Says what, never the
    cookie."""


@dataclass
class Page:
    url: str  # where it ended, after redirects
    status: int
    content_type: str
    body: bytes
    login: bool = False  # it ended on the proxy's sign-in page
    challenged: bool = False  # the site said, in a header, that this is its browser check

    @property
    def is_pdf(self) -> bool:
        return self.body[:1024].lstrip().startswith(b"%PDF-")

    @property
    def is_html(self) -> bool:
        return "html" in self.content_type or self.body[:512].lstrip().lower().startswith((b"<!doctype html", b"<html"))

    @property
    def bot_check(self) -> bool:
        """A refusal that is a browser check (Cloudflare's "Just a moment...")
        rather than the page: only a web browser gets past it. Cloudflare and
        AWS (IEEE Xplore: a 202 with nothing in it) also say so in a header."""
        if self.challenged:
            return True
        if self.status not in (403, 429, 503) or not self.is_html:
            return False
        head = self.body[:4096].lower()
        return b"<title>just a moment" in head or b"challenge-platform" in self.body.lower() or b"cf-chl" in head


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Hands a 3xx back instead of following it, so each hop is checked."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _public(url: str) -> bool:
    from app.models.user_library import public_host

    return public_host(url)


@dataclass
class Fetcher:
    """GETs for one import. cookie is "name=value; ..." for the proxy's hosts
    (suffix); host_ok and open are replaced in tests."""

    cookie: str = ""
    suffix: str = ""
    host_ok: Callable[[str], bool] = _public
    open: Callable[..., Any] | None = None
    jar: http.cookiejar.CookieJar = field(default_factory=http.cookiejar.CookieJar)
    _checked: dict[str, bool] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.open is None:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
            self.open = opener.open

    def _allowed(self, url: str) -> bool:
        parts = urlparse(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return False
        if parts.username or parts.password:
            return False
        host = parts.hostname.lower()
        if host not in self._checked:
            self._checked[host] = bool(self.host_ok(url))
        return self._checked[host]

    def get(self, url: str, *, max_bytes: int = MAX_PAGE_BYTES, accept: str = "*/*") -> Page:
        """The page or file at url, after its redirects. FetchError when a hop
        is not allowed, it is too big, or it could not be reached. A 4xx or
        5xx is a Page with that status, not an error."""
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            if not self._allowed(current):
                raise FetchError("that address is not allowed: only public http(s) sites")
            host = (urlparse(current).hostname or "").lower()
            if proxy.login_page(current, self.suffix):
                return Page(current, 200, "text/html", b"", login=True)
            request = urllib.request.Request(current, headers={"User-Agent": USER_AGENT, "Accept": accept,
                                                               "Accept-Language": "en"})
            self.jar.add_cookie_header(request)
            if self.cookie and proxy.under(host, self.suffix):
                had = request.get_header("Cookie") or request.unredirected_hdrs.get("Cookie") or ""
                request.add_unredirected_header("Cookie", f"{had}; {self.cookie}" if had else self.cookie)
            try:
                response = self.open(request, timeout=TIMEOUT_SECONDS)
            except urllib.error.HTTPError as error:
                response = error
            except (urllib.error.URLError, OSError, ValueError) as error:
                reason = getattr(error, "reason", error)
                raise FetchError(f"could not reach {host}: {reason}") from None
            try:
                status = int(getattr(response, "status", None) or response.getcode() or 0)
                headers = response.headers
                try:
                    self.jar.extract_cookies(response, request)  # type: ignore[arg-type]
                except Exception:  # noqa: BLE001 - a bad Set-Cookie is the site's problem
                    pass
                if status in REDIRECTS:
                    location = headers.get("Location") or ""
                    if not location:
                        raise FetchError(f"{host} redirected nowhere")
                    current = urljoin(current, location)
                    continue
                kind = (headers.get("Content-Type") or "").lower()
                body = response.read(max_bytes + 1) if status < 400 else response.read(64 * 1024)
                if len(body) > max_bytes:
                    raise FetchError(f"the file at {host} is larger than {max_bytes // (1024 * 1024)} MB")
                challenged = any((headers.get(name) or "").strip().lower() in ("challenge", "captcha") for name in CHALLENGE_HEADERS)
                return Page(current, status, kind, body, challenged=challenged)
            finally:
                try:
                    response.close()
                except Exception:  # noqa: BLE001
                    pass
        raise FetchError(f"too many redirects from {urlparse(url).hostname or url}")
