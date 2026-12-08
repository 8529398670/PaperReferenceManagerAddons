"""Mendeley in the running server: connected accounts synced every hour (the
mendeley-sync job) or now (the Account screen's Sync now), one run per
account at a time, and the files they list downloaded when first wanted
(registered with app/library/native.py as the "mendeley" fetcher).

A sync writes to the library its user's papers go to (app/library/ingest.py
target_for): their own library kept here, or, for an admin with none, the
server's when it is kept here (library.source native). Anything else (a
ZoteroWebDAV server, a local Zotero folder) is refused with a reason the
Account screen shows.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable

from app.core.db import Store
from app.library import ingest
from app.library import native as native_library
from app.mendeley import account, importer
from app.mendeley.client import App, AuthError, Client, MendeleyError, Opener, Tokens, curl_opener
from app.models import users


class MendeleyService:
    def __init__(self, store: Store, settings: Any, libraries: Any, secret_key: str,
                 opener: Opener = curl_opener) -> None:
        self.store = store
        self.settings = settings
        self.libraries = libraries
        self.secret_key = secret_key
        self.opener = opener
        self._lock = threading.Lock()
        self._running: dict[int, str] = {}  # user id -> progress line

    # -- config --------------------------------------------------------------

    def app(self) -> App:
        section = self.settings.get().mendeley
        return App(section.client_id.strip(), section.client_secret.strip(), section.redirect_uri.strip())

    def register(self) -> None:
        native_library.FETCHERS[importer.FETCH_SCHEME] = self.fetch

    # -- accounts ------------------------------------------------------------

    def client_for(self, user_id: int) -> Client:
        held = account.get(self.store, user_id, self.secret_key)
        if held is None:
            raise AuthError("no Mendeley account is connected")
        if held.tokens is None:
            raise AuthError("the stored sign-in no longer opens (a different secret key): connect again")

        def keep(tokens: Tokens) -> None:
            account.save_tokens(self.store, user_id, tokens, self.secret_key)

        return Client(self.app(), held.tokens, keep, self.opener)

    def target(self, user_id: int) -> ingest.Target:
        user = users.get_user(self.store, user_id)
        if user is None or user.disabled:
            raise MendeleyError("the account is gone or disabled")
        if self.libraries is None:
            raise MendeleyError("this server has no library registry")
        try:
            found = ingest.target_for(self.libraries, user, user.is_admin, self.secret_key,
                                      self.settings.get().library.source)
        except ingest.IngestError as refused:
            raise MendeleyError(str(refused)) from None
        if found.native is None:
            raise MendeleyError("Mendeley papers can only go to a library kept on this server: "
                                "choose \"Kept on this server\" under Your library")
        return found

    def running(self, user_id: int) -> str | None:
        """The run's progress line while one runs for the user, else None."""
        with self._lock:
            return self._running.get(user_id)

    # -- syncing -------------------------------------------------------------

    def run(self, user_id: int) -> dict[str, Any]:
        """One sync, here and now. Returns what it kept as the last sync."""
        with self._lock:
            if user_id in self._running:
                return {"at": time.time(), "ok": False, "error": "a sync is already running", "report": {}}
            self._running[user_id] = "starting"

        def log(line: str) -> None:
            with self._lock:
                self._running[user_id] = line

        started = time.time()
        last: dict[str, Any]
        try:
            if not self.app().configured:
                raise MendeleyError("Mendeley is not set up on this server (config.yaml mendeley:)")
            target = self.target(user_id)
            assert target.native is not None
            report = importer.sync(target.native, self.store, user_id, self.client_for(user_id), log)
            target.poke()
            last = {"at": started, "seconds": round(time.time() - started, 1), "ok": True, "error": "", "report": report}
        except (MendeleyError, OSError) as error:
            last = {"at": started, "seconds": round(time.time() - started, 1), "ok": False,
                    "error": str(error) or type(error).__name__, "needs_connect": isinstance(error, AuthError), "report": {}}
        finally:
            with self._lock:
                self._running.pop(user_id, None)
        account.set_last(self.store, user_id, last)
        return last

    def start(self, user_id: int) -> bool:
        """A sync in the background. False when one is running already."""
        if self.running(user_id) is not None:
            return False
        threading.Thread(target=self.run, args=(user_id,), name=f"mendeley-{user_id}", daemon=True).start()
        return True

    def job(self) -> tuple[str, str]:
        """The mendeley-sync job: every connected account, one after another."""
        if not self.app().configured:
            return "", ""
        synced, failed = [], []
        for user_id in account.connected_users(self.store):
            if self.running(user_id) is not None:
                continue
            last = self.run(user_id)
            if last.get("ok"):
                report = last.get("report") or {}
                synced.append(f"user {user_id}: {report.get('new', 0)} new, {report.get('updated', 0)} updated")
            else:
                failed.append(f"user {user_id}: {last.get('error')}")
        return "; ".join(synced), "; ".join(failed)

    # -- files ---------------------------------------------------------------

    def fetch(self, fetch: str, dest: Path) -> None:
        """A file a sync listed ("mendeley:<user id>:<file id>"), written to
        dest whole."""
        _, user, file_id = (fetch.split(":", 2) + ["", ""])[:3]
        if not user.isdigit() or not file_id:
            raise MendeleyError("not a Mendeley file")
        body = self.client_for(int(user)).download(file_id)
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        dest.write_bytes(body)


def service_of(state: Any) -> MendeleyService | None:
    return getattr(state, "mendeley", None)


