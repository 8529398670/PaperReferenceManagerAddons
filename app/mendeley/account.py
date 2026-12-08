"""A user's connected Mendeley account, one record per user in
mendeley_accounts (app/core/db.py):

    {access_token, refresh_token,   sealed with PURPOSE_MENDELEY
     expires_at,                    Unix seconds
     profile_id, name,              who it is, for the Account screen
     connected_at,
     documents_since,               where the last poll of each list stopped
     annotations_since,             (Mendeley's modified_since / deleted_since)
     deleted_since,
     last}                          the last sync: {at, ok, error, report}

The tokens are sealed on top of the record's own encryption, because
server.encrypt_at_rest can be off, and are never sent back to anyone: the
Account screen hears only whether an account is connected and how the last
sync went.

mendeley_links, keyed "<user id>/<Mendeley id>", says which library record
each Mendeley document, folder, file, note and annotation became:
{kind, key, modified}. A second sync updates that record in place rather
than matching it again, and two-way sync (Mendeley 3) will need the ids.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from app.core import encryption
from app.core.db import BUCKET_MENDELEY_ACCOUNTS, BUCKET_MENDELEY_LINKS, Record, Store
from app.mendeley.client import Tokens


@dataclass(frozen=True)
class Account:
    user_id: int
    tokens: Tokens | None  # None: stored, but they will not open (a key restored from elsewhere)
    profile_id: str
    name: str
    connected_at: float
    documents_since: str
    annotations_since: str
    deleted_since: str
    last: dict[str, Any] = field(default_factory=dict)


def _seal(secret_key: str, value: str) -> str:
    return encryption.xchacha_encrypt_string(encryption.subkey(secret_key, encryption.PURPOSE_MENDELEY), value)


def _open(secret_key: str, sealed: str) -> str:
    return encryption.xchacha_decrypt_string(encryption.subkey(secret_key, encryption.PURPOSE_MENDELEY), sealed)


def get(store: Store, user_id: int, secret_key: str) -> Account | None:
    record = store.get(BUCKET_MENDELEY_ACCOUNTS, user_id)
    if record is None:
        return None
    tokens: Tokens | None
    try:
        tokens = Tokens(_open(secret_key, str(record.get("access_token") or "")),
                        _open(secret_key, str(record.get("refresh_token") or "")),
                        float(record.get("expires_at") or 0))
    except (encryption.CipherTextError, encryption.BadKeyError, ValueError):
        tokens = None
    return Account(
        user_id=user_id, tokens=tokens, profile_id=str(record.get("profile_id") or ""),
        name=str(record.get("name") or ""), connected_at=float(record.get("connected_at") or 0),
        documents_since=str(record.get("documents_since") or ""),
        annotations_since=str(record.get("annotations_since") or ""),
        deleted_since=str(record.get("deleted_since") or ""),
        last=dict(record.get("last") or {}),
    )


def connected_users(store: Store) -> list[int]:
    return sorted(int(key) for key, _ in store.all(BUCKET_MENDELEY_ACCOUNTS))


def connect(store: Store, user_id: int, tokens: Tokens, profile: dict[str, Any], secret_key: str) -> None:
    """Keeps a newly connected account. Connecting the same Mendeley
    account again keeps where its sync had got to; another one starts over."""
    profile_id = str(profile.get("id") or "")
    name = str(profile.get("display_name") or "").strip()[:200]
    with store.transaction() as tx:
        record = tx.get(BUCKET_MENDELEY_ACCOUNTS, user_id) or {}
        if record.get("profile_id") != profile_id:
            record = {}
        record.update({
            "access_token": _seal(secret_key, tokens.access), "refresh_token": _seal(secret_key, tokens.refresh),
            "expires_at": tokens.expires_at, "profile_id": profile_id, "name": name, "connected_at": time.time(),
        })
        record.setdefault("last", {})
        tx.put(BUCKET_MENDELEY_ACCOUNTS, user_id, record)


def save_tokens(store: Store, user_id: int, tokens: Tokens, secret_key: str) -> None:
    def mutate(record: Record) -> None:
        record["access_token"] = _seal(secret_key, tokens.access)
        record["refresh_token"] = _seal(secret_key, tokens.refresh)
        record["expires_at"] = tokens.expires_at

    store.update_value(BUCKET_MENDELEY_ACCOUNTS, user_id, mutate)


def set_cursors(store: Store, user_id: int, **cursors: str) -> None:
    def mutate(record: Record) -> None:
        for name, value in cursors.items():
            record[name] = value

    store.update_value(BUCKET_MENDELEY_ACCOUNTS, user_id, mutate)


def set_last(store: Store, user_id: int, last: dict[str, Any]) -> None:
    def mutate(record: Record) -> None:
        record["last"] = last

    store.update_value(BUCKET_MENDELEY_ACCOUNTS, user_id, mutate)


def disconnect(store: Store, user_id: int) -> bool:
    """Forgets the account's tokens and where its sync had got to. What it
    brought into the library stays, and so do the links, so connecting it
    again finds those papers."""
    with store.transaction() as tx:
        if tx.get(BUCKET_MENDELEY_ACCOUNTS, user_id) is None:
            return False
        tx.delete(BUCKET_MENDELEY_ACCOUNTS, user_id)
    return True


# -- links --------------------------------------------------------------------


def links(store: Store, user_id: int) -> dict[str, dict[str, Any]]:
    """Every link of the account's user, by Mendeley id."""
    prefix = f"{user_id}/"
    return {str(key)[len(prefix):]: dict(record) for key, record in store.all_prefixed(BUCKET_MENDELEY_LINKS, prefix)}


def put_links(store: Store, user_id: int, rows: dict[str, dict[str, Any]]) -> None:
    if not rows:
        return
    with store.transaction() as tx:
        for mendeley_id, record in rows.items():
            tx.put(BUCKET_MENDELEY_LINKS, f"{user_id}/{mendeley_id}", record)
