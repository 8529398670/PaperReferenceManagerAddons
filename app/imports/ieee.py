"""IEEE Xplore's metadata API, asked before a fetch for an IEEE DOI.

What it is for: IEEE Xplore answers the server's own fetcher with 418
"unusual traffic" (app/imports/fetch.py), so a subscription paper has to come
through a real browser (app/imports/browser_fetch.py). This API does not
change that -- it returns metadata, never PDF bytes -- but it answers the two
questions that decide how the fetch should go, in one cheap request:

  - the article's Xplore number, so the browser can open the paper's own page
    (/document/N/) instead of following doi.org and hoping;
  - whether the paper is open access, so an open one is fetched straight from
    Xplore with no proxy, no browser and no library session at all.

So with a key the order becomes: ask IEEE, take an open-access PDF directly,
and otherwise hand the browser the address it would have had to find for
itself. Without a key, or when the lookup fails, the article number is read from
the DOI's own registration instead (handle_url, article_from_handle): doi.org
says which Xplore page a DOI points at, and that address holds the number. It
does not say whether the paper is open access, so it is treated as a
subscription one (app/imports/resolve.py:_find_pdf).

The key is library.ieee_api_key. IEEE issues one only after reviewing the
account, so a newly registered key answers 403 with "Developer Inactive" until
they activate it; that comes back as a plain note rather than a failed import.

No third-party HTTP library: urllib is enough for a GET of JSON.
"""
from __future__ import annotations

import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

BASE = "https://ieeexploreapi.ieee.org/api/v1/search/articles"
USER_AGENT = "paper-reference-manager/1.0"
TIMEOUT_SECONDS = 20
MAX_TRIES = 3
MAX_WAIT_SECONDS = 60

# The DOI prefixes whose papers sit on IEEE Xplore. 10.1109 is IEEE's own;
# 10.23919 is the one its co-published conferences use, which Xplore hosts too.
PREFIXES = ("10.1109/", "10.23919/")

# accessType values that mean the PDF is free to anyone (Metadata API data
# fields). "Locked" is the subscription case; "Plagarized" is withdrawn.
FREE_ACCESS = ("open access", "ephemera")

# The article number in an Xplore address: /document/N/ and the older
# /xpl/articleDetails.jsp?arnumber=N.
ARTICLE_RE = re.compile(r"/document/(\d+)|[?&]arnumber=(\d+)", re.IGNORECASE)

# What 403 says while IEEE has not activated a registered key yet.
INACTIVE = "developer inactive"


class NotFound(Exception):
    """Xplore has no article with that DOI."""


class Unavailable(Exception):
    """The API could not be asked, or refused: network, 403, a 5xx."""


def is_ieee(doi: str) -> bool:
    """Whether this DOI is one Xplore would know."""
    return str(doi or "").lower().startswith(PREFIXES)


def handle_url(doi: str) -> str:
    """Where doi.org says, as JSON, which address a DOI points at."""
    return "https://doi.org/api/handles/" + urllib.parse.quote(_text(doi), safe="/") + "?type=URL"


def article_number_in(url: str) -> str:
    """The article number in an Xplore address, or "" for any other address."""
    parts = urllib.parse.urlparse(url)
    if (parts.hostname or "").lower() != "ieeexplore.ieee.org":
        return ""
    found = ARTICLE_RE.search(url)
    return (found.group(1) or found.group(2)) if found else ""


def article_from_handle(body: bytes, doi: str) -> Article | None:
    """The article a handle_url reply points at, knowing only its number, or
    None when the reply names no Xplore page."""
    try:
        values = json.loads(body)["values"]
        addresses = [_text(entry["data"]["value"]) for entry in values if entry.get("type") == "URL"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    for address in addresses:
        number = article_number_in(address)
        if number:
            return Article(article_number=number, doi=doi)
    return None


def document_url(article_number: str) -> str:
    """The article's own page on Xplore, which carries its PDF link."""
    return f"https://ieeexplore.ieee.org/document/{urllib.parse.quote(str(article_number))}/"


def stamped_pdf_url(article_number: str) -> str:
    """The stamped-PDF endpoint the Download PDF button uses. Fetched from
    inside the article's page, so it carries that page's origin and cookies."""
    return ("https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&arnumber="
            + urllib.parse.quote(str(article_number)))


@dataclass
class Article:
    """One Xplore record, reduced to what the import uses."""

    article_number: str = ""
    doi: str = ""
    title: str = ""
    access_type: str = ""
    pdf_url: str = ""
    html_url: str = ""
    abstract: str = ""
    publication_title: str = ""
    publication_year: str = ""
    volume: str = ""
    issue: str = ""
    start_page: str = ""
    end_page: str = ""
    authors: list[str] = field(default_factory=list)

    @property
    def open_access(self) -> bool:
        """Whether anyone may fetch the PDF, no subscription needed."""
        return self.access_type.strip().lower() in FREE_ACCESS

    @property
    def page_url(self) -> str:
        """Where a browser should open this paper."""
        return document_url(self.article_number) if self.article_number else self.html_url

    def pdf_candidates(self) -> list[str]:
        """The addresses worth trying for its PDF, best first. pdf_url is what
        Xplore itself advertises; the stamped endpoint is what its own Download
        button uses and is the one that answers with application/pdf."""
        out: list[str] = []
        if self.article_number:
            out.append(stamped_pdf_url(self.article_number))
        if self.pdf_url and self.pdf_url not in out:
            out.append(self.pdf_url)
        return out


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def parse_article(raw: dict[str, Any]) -> Article:
    """One "articles" entry as the import needs it. Only populated fields come
    back from IEEE, so every one is optional."""
    authors = []
    holder = raw.get("authors") or {}
    for person in (holder.get("authors") if isinstance(holder, dict) else holder) or []:
        name = _text((person or {}).get("full_name")) if isinstance(person, dict) else _text(person)
        if name:
            authors.append(name)
    return Article(
        article_number=_text(raw.get("article_number")),
        doi=_text(raw.get("doi")),
        title=_text(raw.get("title")),
        access_type=_text(raw.get("access_type") or raw.get("accessType")),
        pdf_url=_text(raw.get("pdf_url")),
        html_url=_text(raw.get("html_url")),
        abstract=_text(raw.get("abstract")),
        publication_title=_text(raw.get("publication_title")),
        publication_year=_text(raw.get("publication_year")),
        volume=_text(raw.get("volume")),
        issue=_text(raw.get("issue")),
        start_page=_text(raw.get("start_page")),
        end_page=_text(raw.get("end_page")),
        authors=authors,
    )


class Client:
    """Asks the Xplore metadata API. One per import job, like the others."""

    def __init__(self, api_key: str = "",
                 opener: Callable[[str], tuple[int, dict[str, str], bytes]] | None = None) -> None:
        self.api_key = api_key
        # Replaced in tests: url -> (status, headers, body).
        self.opener = opener or _urlopen
        self.sleep: Callable[[float], None] = time.sleep

    @property
    def usable(self) -> bool:
        return bool(self.api_key)

    def _get(self, params: dict[str, Any]) -> dict[str, Any]:
        merged = dict(params)
        merged["apikey"] = self.api_key
        merged["format"] = "json"
        url = BASE + "?" + urllib.parse.urlencode(merged)
        waited = 0.0
        last = ""
        for attempt in range(MAX_TRIES):
            try:
                status, _headers, body = self.opener(url)
            except (OSError, socket.timeout) as error:
                last = f"network: {error}"
                wait = min(2**attempt, 15)
            else:
                if status == 200:
                    try:
                        return json.loads(body)
                    except ValueError:
                        raise Unavailable("the IEEE API sent something that is not JSON") from None
                if status == 404:
                    raise NotFound()
                if status in (401, 403):
                    # A key problem, not a passing one: asking again cannot help.
                    if INACTIVE in body[:400].decode("utf-8", "replace").lower():
                        raise Unavailable("IEEE has not activated this API key yet "
                                          "(it answers \"Developer Inactive\"): ask them to activate it, "
                                          "or clear library.ieee_api_key")
                    raise Unavailable(f"the IEEE API refused this key ({status})")
                if status == 429:
                    last = "the IEEE API rate limited this key (429)"
                    wait = min(5 * 2**attempt, 30)
                elif status >= 500:
                    last = f"the IEEE API answered {status}"
                    wait = min(2**attempt, 15)
                else:
                    raise Unavailable(f"the IEEE API answered {status}")
            if waited + wait > MAX_WAIT_SECONDS:
                break
            waited += wait
            self.sleep(wait)
        raise Unavailable(last or "the IEEE API did not answer")

    def by_doi(self, doi: str) -> Article:
        """The Xplore record for this DOI. NotFound when it has none."""
        clean = _text(doi)
        if not clean:
            raise NotFound()
        # With doi set, IEEE ignores every other search parameter but
        # article_number, so this is the whole query.
        data = self._get({"doi": clean, "max_records": 1})
        articles = data.get("articles") or []
        if not articles:
            raise NotFound()
        return parse_article(articles[0] or {})


def _urlopen(url: str) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read()
    except urllib.error.HTTPError as error:
        body = b""
        try:
            body = error.read()
        except Exception:  # noqa: BLE001 - an unreadable error body is still the status
            pass
        return error.code, {k.lower(): v for k, v in (error.headers or {}).items()}, body
