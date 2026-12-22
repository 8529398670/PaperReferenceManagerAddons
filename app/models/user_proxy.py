"""A person's library proxy (EZproxy), for fetching papers on the Import
screen the way Zotero's proxy setting does: the login prefix their library
hands out, and the session cookie EZproxy set when they signed in.

The cookie is what lets the server fetch a paywalled PDF as them, so it is
sealed in the user record with its own subkey (PURPOSE_PROXY), on top of the
record's encryption, and never sent back -- /api/me says only whether one is
set and when. It is set by the person on the Account screen, or kept fresh by
the PRMA browser connector, which sees the cookie change in their browser. The proxy-keepalive job keeps its
session from going idle (app/imports/keepalive.py).

Only cookies for the proxy's own domain are kept. EZproxy signs in through
the university's single sign-on, so a password would be no use here; when
the session ends the person signs in again in their browser. What they, or an
agent of theirs, import meanwhile is remembered (wait_for), and its PDFs are
fetched once they have signed in (app/routes/import_resume.py).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from app.core import encryption
from app.core.db import BUCKET_USERS, Record, Store
from app.imports import proxy
from app.models import to_iso, utc_now
from app.models.users import User

MAX_LOGIN = 300
MAX_COOKIE = 4096
MAX_COOKIES = 12
MAX_WAITING = 400
COOKIE_NAME_RE = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]{1,128}$")
COOKIE_VALUE_RE = re.compile(r"^[\x21\x23-\x2b\x2d-\x3a\x3c-\x5b\x5d-\x7e]*$")


class ProxyError(ValueError):
    """A setting that cannot be stored, said without the cookie."""


@dataclass(frozen=True)
class Proxy:
    login: str
    suffix: str
    cookie: str
    set_at: datetime | None


def _seal(secret_key: str, value: str) -> str:
    return encryption.xchacha_encrypt_string(encryption.subkey(secret_key, encryption.PURPOSE_PROXY), value)


def _open(secret_key: str, sealed: str) -> str:
    return encryption.xchacha_decrypt_string(encryption.subkey(secret_key, encryption.PURPOSE_PROXY), sealed)


def default_login(server_link: str) -> str:
    """A login prefix from the server's proxy link (library.proxy_url), so
    a person at the same library need change nothing."""
    suffix = proxy.suffix_from_link(server_link)
    return f"https://login.{suffix}/login?url=" if suffix else ""


def of(user: User, secret_key: str, server_link: str = "") -> Proxy:
    """The person's proxy. A cookie that will not open counts as none."""
    login = user.proxy_login or default_login(server_link)
    cookie = ""
    if user.proxy_cookie:
        try:
            cookie = _open(secret_key, user.proxy_cookie)
        except (encryption.CipherTextError, encryption.BadKeyError, ValueError):
            cookie = ""
    return Proxy(login, proxy.suffix_of(login), cookie, user.proxy_cookie_set_at if cookie else None)


def check_login(login: str) -> str:
    login = (login or "").strip()
    if not login:
        return ""
    if len(login) > MAX_LOGIN or not login.lower().startswith("https://") or not proxy.suffix_of(login):
        raise ProxyError("the login prefix must be an https:// address on your library's proxy, like https://login.ezproxy.example.edu/login?url=")
    return login


def check_cookie(cookie: str) -> str:
    """A "name=value; name=value" header value, tidied. Accepts what a
    browser's developer tools copy, a "Cookie:" prefix and all."""
    text = (cookie or "").strip()
    if text.lower().startswith("cookie:"):
        text = text[7:].strip()
    pairs: list[str] = []
    for part in text.replace("\n", ";").split(";"):
        part = part.strip()
        if not part:
            continue
        name, sep, value = part.partition("=")
        name, value = name.strip(), value.strip().strip('"')
        if not sep or not COOKIE_NAME_RE.match(name) or not COOKIE_VALUE_RE.match(value):
            raise ProxyError("that is not a cookie: paste it as name=value (several joined by ;)")
        pairs.append(f"{name}={value}")
    if not pairs:
        raise ProxyError("paste the cookie as name=value")
    if len(pairs) > MAX_COOKIES:
        raise ProxyError(f"at most {MAX_COOKIES} cookies")
    joined = "; ".join(pairs)
    if len(joined) > MAX_COOKIE:
        raise ProxyError("that cookie is too long")
    return joined


def from_browser(cookies: list[dict[str, Any]], suffix: str) -> str:
    """The cookie header from cookies a browser holds ({name, value,
    domain}), keeping only the proxy domain's. ProxyError when none is."""
    if not suffix:
        raise ProxyError("set your library proxy's login prefix first")
    kept: list[str] = []
    for cookie in cookies[:50]:
        domain = str(cookie.get("domain") or "").lstrip(".").lower()
        if not proxy.under(domain, suffix):
            continue
        kept.append(f"{cookie.get('name') or ''}={cookie.get('value') or ''}")
    if not kept:
        raise ProxyError("none of those cookies belongs to your library proxy")
    return check_cookie("; ".join(kept))


def set_login(store: Store, user_id: int, login: str) -> bool:
    def mutate(record: Record) -> None:
        if login:
            record["proxy_login"] = login
        else:
            record.pop("proxy_login", None)

    return store.update_value(BUCKET_USERS, user_id, mutate) is not None


def set_cookie(store: Store, user_id: int, cookie: str, secret_key: str) -> bool:
    def mutate(record: Record) -> None:
        record["proxy_cookie"] = _seal(secret_key, cookie)
        record["proxy_cookie_set_at"] = to_iso(utc_now())

    return store.update_value(BUCKET_USERS, user_id, mutate) is not None


def clear(store: Store, user_id: int) -> bool:
    def mutate(record: Record) -> None:
        for field in ("proxy_login", "proxy_cookie", "proxy_cookie_set_at", "proxy_waiting"):
            record.pop(field, None)

    return store.update_value(BUCKET_USERS, user_id, mutate) is not None


def sign_in_url(found: Proxy) -> str:
    """Where the person signs in to their proxy, or ""."""
    host = urlparse(found.login).hostname if found.suffix else ""
    return f"https://{host}/login" if host else ""


def names_of(cookie: str) -> set[str]:
    return {part.partition("=")[0].strip() for part in cookie.split(";") if part.strip()}


# -- papers waiting for a sign-in ------------------------------------------------


def _same(entry: dict[str, Any], source: str, slug: str) -> bool:
    return entry.get("input") == source and (entry.get("slug") or "") == slug


def wait_for(store: Store, user_id: int, source: str, lists: list[str], slug: str = "") -> None:
    """Remembers an imported URL, DOI or arXiv id whose PDF is behind the
    proxy's sign-in: the lists it joins, or the scratch list (slug) it was
    sent to. Past MAX_WAITING the oldest are forgotten."""
    def mutate(record: Record) -> None:
        kept = [e for e in record.get("proxy_waiting") or [] if not _same(e, source, slug)]
        kept.append({"input": source, "lists": list(lists), "slug": slug})
        record["proxy_waiting"] = kept[-MAX_WAITING:]

    store.update_value(BUCKET_USERS, user_id, mutate)


def stop_waiting(store: Store, user_id: int, source: str, slug: str = "") -> None:
    def mutate(record: Record) -> None:
        record["proxy_waiting"] = [e for e in record.get("proxy_waiting") or [] if not _same(e, source, slug)]

    store.update_value(BUCKET_USERS, user_id, mutate)
