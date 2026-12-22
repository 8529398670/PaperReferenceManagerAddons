"""Keeps each person's library proxy session awake, so a cookie saved once on
the Account screen goes on working, and knows whether it still does.

EZproxy ends a session that has been idle for a while (two hours unless the
library changed it). The proxy-keepalive job opens one small page through the
proxy with each stored cookie, more often than that.

It cannot sign anyone in: the university's single sign-on does that, in a
browser. When EZproxy ends a session anyway (a limit on its whole length, a
restart, a sign-out), the proxy answers with its sign-in page. That cookie is
then left alone until the person saves another, or the server restarts.

What the last look found is kept here (seen, look), for the pages and the
agents to be told: a session that has ended looks the same as a working one
from the cookie alone.
"""
from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from app.core.db import Store
from app.imports import proxy
from app.imports.fetch import FetchError, Fetcher
from app.models import user_proxy, users

INTERVAL_SECONDS = 15 * 60
# A small page every library's proxy carries, since DOI links go through it.
PAGE = "https://doi.org/"

NONE = "none"        # no proxy, or no cookie saved for it
OK = "ok"            # the proxy let the cookie through
ENDED = "ended"      # the proxy asked for a sign-in
UNKNOWN = "unknown"  # not looked yet, or the proxy could not be reached


@dataclass(frozen=True)
class Seen:
    """What the last look at one cookie found. mark is a digest of the proxy
    and cookie, so a new cookie is not taken for the old one."""

    mark: str
    state: str
    at: float  # Unix seconds; 0 when it has not been looked at


def mark_of(suffix: str, cookie: str) -> str:
    return hashlib.sha256(f"{suffix}\n{cookie}".encode()).hexdigest()


class KeepAlive:
    """One instance's proxy sessions. fetcher is replaced in tests."""

    def __init__(self, store: Store, server_link: Callable[[], str], fetcher: Callable[..., Fetcher] = Fetcher) -> None:
        self.store = store
        self.server_link = server_link
        self.fetcher = fetcher
        self._seen: dict[int, Seen] = {}
        self._lock = threading.Lock()  # never held while the proxy is asked

    def try_cookie(self, cookie: str, suffix: str) -> str:
        """OK, ENDED or UNKNOWN for a cookie, by opening a page with it."""
        try:
            page = self.fetcher(cookie=cookie, suffix=suffix).get(proxy.to_proxy(PAGE, suffix))
        except FetchError:
            return UNKNOWN
        if page.login:
            return ENDED
        return UNKNOWN if page.status >= 500 else OK

    def _of(self, user: Any) -> user_proxy.Proxy:
        return user_proxy.of(user, self.store.root, self.server_link())

    def seen(self, user: Any) -> Seen:
        """What is known of the person's session, without asking the proxy."""
        found = self._of(user)
        if not found.cookie or not found.suffix:
            return Seen("", NONE, 0.0)
        mark = mark_of(found.suffix, found.cookie)
        with self._lock:
            last = self._seen.get(user.id)
        return last if last is not None and last.mark == mark else Seen(mark, UNKNOWN, 0.0)

    def look(self, user: Any, max_age: float = 0.0) -> Seen:
        """The person's session, asking the proxy unless that was done within
        max_age seconds."""
        last = self.seen(user)
        if last.state == NONE or (last.at and time.time() - last.at < max_age):
            return last
        found = self._of(user)
        return self.note(user.id, last.mark, self.try_cookie(found.cookie, found.suffix))

    def note(self, user_id: int, mark: str, state: str) -> Seen:
        now = Seen(mark, state, time.time())
        with self._lock:
            self._seen[user_id] = now
        return now

    def job(self) -> tuple[str, str]:
        """The proxy-keepalive job: a note, and an error when a proxy could
        not be reached. Neither says whose, nor anything of the cookie."""
        counts = {OK: 0, ENDED: 0, UNKNOWN: 0}
        having: set[int] = set()
        for user in users.list_users(self.store):
            if user.expired or not user.proxy_cookie:
                continue
            last = self.seen(user)
            if last.state == NONE:
                continue
            having.add(user.id)
            counts[ENDED if last.state == ENDED else self.look(user).state] += 1
        with self._lock:
            for user_id in set(self._seen) - having:
                del self._seen[user_id]
        notes = []
        if counts[OK]:
            notes.append(f"{counts[OK]} library proxy session(s) kept awake")
        if counts[ENDED]:
            notes.append(f"{counts[ENDED]} ended: sign in to the library again and save the new cookie")
        failed = counts[UNKNOWN]
        return "; ".join(notes), f"{failed} library proxy session(s) could not be checked" if failed else ""
