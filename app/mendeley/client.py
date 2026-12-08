"""Mendeley's REST API (https://api.mendeley.com), as one account sees it.

OAuth 2: the authorization_code grant connects an account (scope all), and
the refresh_token grant keeps it connected; an access token lasts an hour.
The app's id and secret are the server's (config.yaml mendeley:); the tokens
are each user's (app/mendeley/account.py).

Every request goes through curl_cffi impersonating Chrome: the API sits
behind a Cloudflare check that a plain client's TLS fingerprint fails. The
opener is a parameter, so tests answer without the network.

Reads (Mendeley 2) and writes (Mendeley 3, two-way sync): a change sent to
a document carries If-Unmodified-Since, and Mendeley's 412 for a document
edited there since is raised as Conflict, so nothing made there is
overwritten. Lists come in pages of up to 500, following the Link header's
rel="next".
"""
from __future__ import annotations

import time
import urllib.parse
from dataclasses import dataclass
from typing import Any, Callable, Iterator

API = "https://api.mendeley.com"
IMPERSONATE = "chrome"
PAGE = 500
# The annotations list refuses pages over 200 ("Requested page size is too large").
ANNOTATION_PAGE = 200
TIMEOUT_SECONDS = 30
DOWNLOAD_TIMEOUT_SECONDS = 180
MAX_FILE_BYTES = 512 * 1024 * 1024
# A token this close to its end is renewed before it is used.
EXPIRY_MARGIN_SECONDS = 120
# One wait for a 429 or a 5xx before giving up until the next run.
RETRY_WAIT_SECONDS = 20

ACCEPT_DOCUMENT = "application/vnd.mendeley-document.1+json"
ACCEPT_FOLDER = "application/vnd.mendeley-folder.1+json"
ACCEPT_ANNOTATION = "application/vnd.mendeley-annotation.1+json"
ACCEPT_FILE = "application/vnd.mendeley-file.1+json"
ACCEPT_PROFILE = "application/vnd.mendeley-profiles.1+json"


class MendeleyError(Exception):
    """A request that did not work. status 0: it never got an answer."""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class AuthError(MendeleyError):
    """The account's tokens no longer work: it has to be connected again."""


class Conflict(MendeleyError):
    """A write refused because the record changed in Mendeley since it was
    last read (412 for If-Unmodified-Since)."""


@dataclass(frozen=True)
class App:
    """The OAuth app registered at dev.mendeley.com (config.yaml mendeley:)."""

    client_id: str
    client_secret: str
    redirect_uri: str

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret and self.redirect_uri)


@dataclass(frozen=True)
class Tokens:
    access: str
    refresh: str
    expires_at: float


@dataclass(frozen=True)
class Answer:
    status: int
    headers: dict[str, str]  # names lowercased
    body: bytes

    def json(self) -> Any:
        import json

        return json.loads(self.body or b"null")


# opener(method, url, params, headers, data, follow_redirects, timeout) -> Answer
# data: a form (the token endpoint), raw bytes (a JSON body or a file), or None.
Opener = Callable[[str, str, dict[str, Any] | None, dict[str, str], dict[str, str] | bytes | None, bool, float], Answer]


def curl_opener(method: str, url: str, params: dict[str, Any] | None, headers: dict[str, str],
                data: dict[str, str] | bytes | None, follow_redirects: bool, timeout: float) -> Answer:
    from curl_cffi import requests as curl
    from curl_cffi.requests.exceptions import RequestException

    try:
        response = curl.request(method, url, params=params, headers=headers, data=data,
                                allow_redirects=follow_redirects, timeout=timeout, impersonate=IMPERSONATE)
    except RequestException as error:
        raise MendeleyError(f"Mendeley did not answer: {type(error).__name__}") from None
    return Answer(response.status_code, {k.lower(): v for k, v in response.headers.items()}, response.content)


def authorize_url(app: App, state: str) -> str:
    """Where the person is sent to let this server read their library."""
    return f"{API}/oauth/authorize?" + urllib.parse.urlencode({
        "client_id": app.client_id, "redirect_uri": app.redirect_uri, "response_type": "code",
        "scope": "all", "state": state,
    })


def _token(app: App, form: dict[str, str], opener: Opener, keep_refresh: str = "") -> Tokens:
    form = dict(form, client_id=app.client_id, client_secret=app.client_secret, redirect_uri=app.redirect_uri)
    answer = opener("POST", f"{API}/oauth/token", None, {"Accept": "application/json"}, form, False, TIMEOUT_SECONDS)
    if answer.status in (400, 401):
        raise AuthError("Mendeley refused the sign-in: connect the account again", answer.status)
    if answer.status != 200:
        raise MendeleyError(f"Mendeley's token endpoint answered {answer.status}", answer.status)
    try:
        body = answer.json()
        access = str(body["access_token"])
    except (ValueError, KeyError, TypeError):
        raise MendeleyError("Mendeley's token endpoint answered without a token") from None
    refresh = str(body.get("refresh_token") or keep_refresh)
    return Tokens(access, refresh, time.time() + float(body.get("expires_in") or 3600))


def exchange_code(app: App, code: str, opener: Opener = curl_opener) -> Tokens:
    """The tokens for the code Mendeley sent back to the callback."""
    return _token(app, {"grant_type": "authorization_code", "code": code}, opener)


def refresh(app: App, refresh_token: str, opener: Opener = curl_opener) -> Tokens:
    """New tokens; Mendeley may leave the refresh token as it was."""
    if not refresh_token:
        raise AuthError("no refresh token: connect the account again")
    return _token(app, {"grant_type": "refresh_token", "refresh_token": refresh_token}, opener, keep_refresh=refresh_token)


def next_link(header: str) -> str:
    """The rel="next" address in a Link header, or ""."""
    for part in (header or "").split(","):
        pieces = part.split(";")
        if len(pieces) >= 2 and any(p.strip() == 'rel="next"' for p in pieces[1:]):
            return pieces[0].strip().strip("<>")
    return ""


def stamp(seconds: float) -> str:
    """A time as Mendeley's modified_since wants it."""
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(seconds))


def http_date(modified: str) -> str:
    """Mendeley's last_modified (2026-07-10T10:13:42.370Z) as the HTTP date
    If-Unmodified-Since wants, or "" when it is not a time. HTTP dates have
    whole seconds, so the second after it is sent: an edit within the same
    second as the last read is not caught (the next pull still sees it)."""
    import calendar

    try:
        seconds = calendar.timegm(time.strptime(str(modified)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return ""
    return time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(seconds + 1))


class Client:
    """One account's view of the API. on_tokens is told of renewed tokens,
    to keep them (sealed) before anything else happens."""

    def __init__(self, app: App, tokens: Tokens, on_tokens: Callable[[Tokens], None] = lambda _: None,
                 opener: Opener = curl_opener, sleep: Callable[[float], None] = time.sleep) -> None:
        self.app = app
        self.tokens = tokens
        self.on_tokens = on_tokens
        self.opener = opener
        self.sleep = sleep

    def _renew(self) -> None:
        self.tokens = refresh(self.app, self.tokens.refresh, self.opener)
        self.on_tokens(self.tokens)

    def request(self, url: str, accept: str, params: dict[str, Any] | None = None, follow_redirects: bool = True,
                timeout: float = TIMEOUT_SECONDS, method: str = "GET", body: bytes | None = None,
                extra: dict[str, str] | None = None) -> Answer:
        if not url.startswith("https://"):
            url = API + url
        if self.tokens.expires_at - EXPIRY_MARGIN_SECONDS < time.time():
            self._renew()
        renewed = waited = False
        while True:
            headers = {"Authorization": f"Bearer {self.tokens.access}", "Accept": accept, **(extra or {})}
            answer = self.opener(method, url, params, headers, body, follow_redirects, timeout)
            if answer.status == 401 and not renewed:
                renewed = True
                self._renew()
                continue
            # A 5xx to a write may have been carried out: only a read is sent again.
            if (answer.status == 429 or (answer.status >= 500 and method == "GET")) and not waited:
                waited = True
                try:
                    wait = min(float(answer.headers.get("retry-after") or RETRY_WAIT_SECONDS), 120.0)
                except ValueError:
                    wait = RETRY_WAIT_SECONDS
                self.sleep(wait)
                continue
            if answer.status == 401:
                raise AuthError("Mendeley no longer accepts this account's sign-in: connect it again", 401)
            if answer.status == 429:
                raise MendeleyError("Mendeley asked to slow down (429): the next sync carries on", 429)
            if answer.status == 412:
                raise Conflict(f"changed in Mendeley since it was read ({urllib.parse.urlparse(url).path})", 412)
            if answer.status >= 400:
                raise MendeleyError(f"Mendeley answered {answer.status} for {urllib.parse.urlparse(url).path}", answer.status)
            return answer

    def pages(self, path: str, accept: str, params: dict[str, Any] | None = None,
              page: int = PAGE) -> Iterator[dict[str, Any]]:
        """Every item of a list, page after page."""
        url, query = path, dict(params or {}, limit=page)
        while url:
            answer = self.request(url, accept, query)
            body = answer.json()
            if not isinstance(body, list):
                raise MendeleyError(f"Mendeley answered {path} with something other than a list")
            for item in body:
                if isinstance(item, dict):
                    yield item
            url, query = next_link(answer.headers.get("link", "")), None

    # -- what is read --------------------------------------------------------

    def profile(self) -> dict[str, Any]:
        body = self.request("/profiles/me", ACCEPT_PROFILE).json()
        return body if isinstance(body, dict) else {}

    def documents(self, modified_since: str = "") -> Iterator[dict[str, Any]]:
        params: dict[str, Any] = {"view": "all"}
        if modified_since:
            params["modified_since"] = modified_since
        return self.pages("/documents", ACCEPT_DOCUMENT, params)

    def deleted_documents(self, since: str) -> Iterator[dict[str, Any]]:
        return self.pages("/documents", ACCEPT_DOCUMENT, {"deleted_since": since})

    def folders(self) -> list[dict[str, Any]]:
        return list(self.pages("/folders", ACCEPT_FOLDER))

    def folder_documents(self, folder_id: str) -> list[str]:
        path = f"/folders/{urllib.parse.quote(folder_id, safe='')}/documents"
        return [str(d.get("id") or "") for d in self.pages(path, ACCEPT_DOCUMENT) if d.get("id")]

    def annotations(self, modified_since: str = "") -> Iterator[dict[str, Any]]:
        params = {"modified_since": modified_since} if modified_since else {}
        return self.pages("/annotations", ACCEPT_ANNOTATION, params, ANNOTATION_PAGE)

    def files(self) -> list[dict[str, Any]]:
        return list(self.pages("/files", ACCEPT_FILE))

    def download(self, file_id: str) -> bytes:
        """A file's bytes. The API answers with a redirect to where the file
        is kept, which is fetched without the account's token."""
        answer = self.request(f"/files/{urllib.parse.quote(file_id, safe='')}", ACCEPT_FILE, follow_redirects=False)
        location = answer.headers.get("location", "")
        if answer.status not in (301, 302, 303, 307) or not location.startswith("https://"):
            raise MendeleyError(f"Mendeley answered {answer.status} without the file's address")
        got = self.opener("GET", location, None, {"Accept": "*/*"}, None, True, DOWNLOAD_TIMEOUT_SECONDS)
        if got.status != 200:
            raise MendeleyError(f"the file's address answered {got.status}", got.status)
        if len(got.body) > MAX_FILE_BYTES:
            raise MendeleyError("the file is larger than 512 MB")
        return got.body

    # -- what is written (Mendeley 3) ----------------------------------------

    def _send(self, method: str, path: str, kind: str, body: dict[str, Any] | None = None,
              unmodified_since: str = "") -> Any:
        """A JSON write; the answer's body (None when there is none)."""
        import json

        extra = {"Content-Type": kind} if body is not None else {}
        if unmodified_since and http_date(unmodified_since):
            extra["If-Unmodified-Since"] = http_date(unmodified_since)
        raw = json.dumps(body, separators=(",", ":")).encode() if body is not None else None
        answer = self.request(path, kind, method=method, body=raw, extra=extra)
        return answer.json() if answer.body else None

    @staticmethod
    def _id(value: str) -> str:
        return urllib.parse.quote(value, safe="")

    def document(self, doc_id: str) -> dict[str, Any]:
        body = self.request(f"/documents/{self._id(doc_id)}", ACCEPT_DOCUMENT, {"view": "all"}).json()
        return body if isinstance(body, dict) else {}

    def create_document(self, fields: dict[str, Any]) -> dict[str, Any]:
        return self._send("POST", "/documents", ACCEPT_DOCUMENT, fields) or {}

    def patch_document(self, doc_id: str, fields: dict[str, Any], unmodified_since: str = "") -> dict[str, Any]:
        """Raises Conflict when the document changed there after unmodified_since."""
        return self._send("PATCH", f"/documents/{self._id(doc_id)}", ACCEPT_DOCUMENT, fields, unmodified_since) or {}

    def trash_document(self, doc_id: str) -> None:
        """Into Mendeley's trash, from where it can be restored."""
        self._send("POST", f"/documents/{self._id(doc_id)}/trash", ACCEPT_DOCUMENT)

    def create_folder(self, name: str, parent_id: str = "") -> dict[str, Any]:
        fields = {"name": name, **({"parent_id": parent_id} if parent_id else {})}
        return self._send("POST", "/folders", ACCEPT_FOLDER, fields) or {}

    def patch_folder(self, folder_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        return self._send("PATCH", f"/folders/{self._id(folder_id)}", ACCEPT_FOLDER, fields) or {}

    def add_to_folder(self, folder_id: str, doc_id: str) -> None:
        self._send("POST", f"/folders/{self._id(folder_id)}/documents", ACCEPT_DOCUMENT, {"id": doc_id})

    def remove_from_folder(self, folder_id: str, doc_id: str) -> None:
        self._send("DELETE", f"/folders/{self._id(folder_id)}/documents/{self._id(doc_id)}", ACCEPT_DOCUMENT)

    def upload_file(self, doc_id: str, name: str, content_type: str, body: bytes) -> dict[str, Any]:
        """A file attached to a document; the new file's record."""
        safe = name.replace('"', "").replace("\\", "") or "file"
        extra = {"Content-Type": content_type or "application/octet-stream",
                 "Content-Disposition": f'attachment; filename="{safe}"',
                 "Link": f'<{API}/documents/{self._id(doc_id)}>; rel="document"'}
        answer = self.request("/files", ACCEPT_FILE, method="POST", body=body, extra=extra,
                              timeout=DOWNLOAD_TIMEOUT_SECONDS)
        got = answer.json() if answer.body else {}
        return got if isinstance(got, dict) else {}

    def create_annotation(self, fields: dict[str, Any]) -> dict[str, Any]:
        return self._send("POST", "/annotations", ACCEPT_ANNOTATION, fields) or {}

    def patch_annotation(self, ann_id: str, fields: dict[str, Any], unmodified_since: str = "") -> dict[str, Any]:
        return self._send("PATCH", f"/annotations/{self._id(ann_id)}", ACCEPT_ANNOTATION, fields, unmodified_since) or {}

    def trashed_documents(self) -> Iterator[dict[str, Any]]:
        """What is in the account's trash now."""
        return self.pages("/trash", ACCEPT_DOCUMENT)

    def restore_document(self, doc_id: str) -> None:
        """Out of Mendeley's trash."""
        self._send("POST", f"/trash/{self._id(doc_id)}/restore", ACCEPT_DOCUMENT)
