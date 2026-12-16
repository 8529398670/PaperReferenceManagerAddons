"""Keeps each person's library proxy session awake, so a cookie saved once on
the Account screen goes on working.

EZproxy ends a session that has been idle for a while (two hours unless the
library changed it). The proxy-keepalive job opens one small page through the
proxy with each stored cookie, more often than that.

It cannot sign anyone in: the university's single sign-on does that, in a
browser. When EZproxy ends a session anyway (a limit on its whole length, a
restart, a sign-out), the proxy answers with its sign-in page. That cookie is
then left alone until the person saves another, or the server restarts.
"""
from __future__ import annotations

import hashlib
import threading
from typing import Callable

from app.core.db import Store
from app.imports import proxy
from app.imports.fetch import FetchError, Fetcher
from app.models import user_proxy, users

INTERVAL_SECONDS = 15 * 60
# A small page every library's proxy carries, since DOI links go through it.
PAGE = "https://doi.org/"


class KeepAlive:
    """One instance's proxy sessions. fetcher is replaced in tests."""

    def __init__(self, store: Store, server_link: Callable[[], str], fetcher: Callable[..., Fetcher] = Fetcher) -> None:
        self.store = store
        self.server_link = server_link
        self.fetcher = fetcher
        # user id -> a digest of the proxy and cookie that stopped working.
        self._ended: dict[int, str] = {}
        self._lock = threading.Lock()

    def job(self) -> tuple[str, str]:
        """The proxy-keepalive job: a note, and an error when a proxy could
        not be reached. Neither says whose, nor anything of the cookie."""
        awake = ended = failed = 0
        with self._lock:
            seen: set[int] = set()
            for user in users.list_users(self.store):
                if user.expired or not user.proxy_cookie:
                    continue
                found = user_proxy.of(user, self.store.root, self.server_link())
                if not found.cookie or not found.suffix:
                    continue
                seen.add(user.id)
                mark = hashlib.sha256(f"{found.suffix}\n{found.cookie}".encode()).hexdigest()
                if self._ended.get(user.id) == mark:
                    ended += 1
                    continue
                try:
                    page = self.fetcher(cookie=found.cookie, suffix=found.suffix).get(proxy.to_proxy(PAGE, found.suffix))
                except FetchError:
                    failed += 1
                    continue
                if page.login:
                    self._ended[user.id] = mark
                    ended += 1
                elif page.status >= 500:
                    failed += 1
                else:
                    self._ended.pop(user.id, None)
                    awake += 1
            for user_id in set(self._ended) - seen:
                del self._ended[user_id]
        notes = []
        if awake:
            notes.append(f"{awake} library proxy session(s) kept awake")
        if ended:
            notes.append(f"{ended} ended: sign in to the library again and save the new cookie")
        return "; ".join(notes), f"{failed} library proxy session(s) could not be checked" if failed else ""
