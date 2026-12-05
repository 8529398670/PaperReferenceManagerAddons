"""The library proxy (EZproxy), as Zotero's proxy.js handles it, cut down to
what an import needs.

EZproxy serves a publisher's site under its own domain. With HttpsHyphens on
(every proxy that serves https sites has it) the publisher's host becomes one
label: dots turn into hyphens and hyphens into double hyphens, so

    https://www.nature.com/articles/x
 -> https://www-nature-com.ezproxy.libraries.wright.edu/articles/x

and a request there carries the person's EZproxy session cookie. The login
prefix people copy from their library ("https://login.ezproxy.example.edu/
login?url=") names the proxy's domain: drop the leading "login.".

Links pasted from a browser are often already proxied, in either form (the
rewritten host, or login?url= / login?qurl= wrapping the real address):
to_proper turns both back into the publisher's own URL.
"""
from __future__ import annotations

import re
from urllib.parse import parse_qs, unquote, urlparse, urlunparse

HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$")


def suffix_of(login: str) -> str:
    """The proxy's domain from a login prefix or any address on it:
    "https://login.ezproxy.uni.edu/login?url=" -> "ezproxy.uni.edu". A bare
    domain is taken as it is. "" when there is none."""
    value = (login or "").strip()
    if not value:
        return ""
    host = (urlparse(value if "://" in value else "https://" + value).hostname or "").lower().rstrip(".")
    if host.startswith("login."):
        host = host[len("login."):]
    return host if HOST_RE.match(host) else ""


def suffix_from_link(template: str) -> str:
    """The proxy's domain from the server's proxy link template
    (library.proxy_url, "https://doi-org.ezproxy.uni.edu/{doi}"): the host
    minus its first label, the proxied site. "" when it is not that shape."""
    host = (urlparse((template or "").replace("{doi}", "x")).hostname or "").lower()
    if "." not in host:
        return ""
    first, rest = host.split(".", 1)
    return rest if "-" in first and HOST_RE.match(rest) and rest.count(".") >= 1 else ""


def under(host: str, suffix: str) -> bool:
    """Whether host is the proxy's domain or a site served under it."""
    host = (host or "").lower().rstrip(".")
    return bool(suffix) and (host == suffix or host.endswith("." + suffix))


def _hyphenate(host: str) -> str:
    return host.replace("-", "--").replace(".", "-")


def _unhyphenate(label: str) -> str:
    return label.replace("--", "\0").replace("-", ".").replace("\0", "-")


def to_proxy(url: str, suffix: str) -> str:
    """The URL as the proxy serves it. Unchanged with no proxy, or when it is
    already on the proxy."""
    if not suffix:
        return url
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    if not host or under(host, suffix):
        return url
    netloc = f"{_hyphenate(host)}.{suffix}"
    return urlunparse(("https", netloc, parts.path or "/", parts.params, parts.query, ""))


def _wrapped(parts) -> str:
    """The real address inside a login?url= / login?qurl= link, or ""."""
    if not parts.path.rstrip("/").endswith("/login"):
        return ""
    query = parts.query
    if query.startswith("url="):
        # EZproxy's url= is usually not encoded: everything after it is the
        # address. Some links encode it all the same.
        inner = query[4:]
        return unquote(inner) if inner.lower().startswith(("http%3a", "https%3a")) else inner
    found = parse_qs(query).get("qurl")
    return found[0] if found else ""


def to_proper(url: str, suffix: str = "") -> str:
    """The publisher's own URL for a proxied one; any other URL unchanged.
    Knows the person's own proxy (suffix) and, without one, any host with an
    "ezproxy" label, as such links come from other people's notes too."""
    value = (url or "").strip()
    parts = urlparse(value)
    host = (parts.hostname or "").lower()
    if not host:
        return value
    inner = _wrapped(parts)
    if inner and (under(host, suffix) or ".ezproxy." in f".{host}"):
        return to_proper(inner, suffix)
    labels = host.split(".")
    if suffix and under(host, suffix) and host != suffix:
        site = host[: -(len(suffix) + 1)]
    else:
        at = next((i for i, label in enumerate(labels) if label.startswith("ezproxy")), -1)
        if at <= 0:
            return value
        site = ".".join(labels[:at])
    if site in ("login", "www"):
        return value
    real = _unhyphenate(site) if "." not in site else site
    if not HOST_RE.match(real):
        return value
    return urlunparse(("https", real, parts.path or "/", parts.params, parts.query, parts.fragment))


def login_page(url: str, suffix: str) -> bool:
    """Whether a URL is the proxy's sign-in page: where EZproxy sends a
    request whose session has expired or was never there."""
    parts = urlparse(url or "")
    host = (parts.hostname or "").lower()
    if not host:
        return False
    on_proxy = under(host, suffix) or ".ezproxy." in f".{host}" or host.startswith("ezproxy.")
    if not on_proxy:
        return False
    return host.startswith("login.") or parts.path.rstrip("/").endswith("/login") or parts.path.startswith("/login")
