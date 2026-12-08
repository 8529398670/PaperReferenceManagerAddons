"""A user's connected Mendeley account, one record per user in
mendeley_accounts (app/core/db.py):

    {access_token, refresh_token,   sealed with PURPOSE_MENDELEY
     expires_at,                    Unix seconds
     profile_id, name,              who it is, for the Account screen
     connected_at,
     documents_since,               where the last poll of each list stopped
     annotations_since,             (Mendeley's modified_since / deleted_since)
     deleted_since,
     last,                          the last sync: {at, ok, error, report}
     papers,                        which papers a sync brings: all | have |
                                    missing | future | none (only those
                                    already here / only those not here yet /
                                    only those added to Mendeley after
                                    future_since / nothing)
     future_since,                  for future: when the choice was made
     approved,                      true once the first import was asked for
                                    (after its preview); syncs run only then
     auto,                          whether the hourly job syncs it
     folders,                       {Mendeley folder id: collection key |
                                    "new" | "skip"}
     unticked,                      Mendeley document ids left out by hand
     push,                          two-way sync (Mendeley 3): on once asked for
     push_approved,                 true once its first push was previewed and
                                    approved; until then a sync only pulls, as
                                    in Mendeley 2
     push_scope,                    which papers here go up: linked | linked_new
                                    | all
     push_since,                    for linked_new: papers added after it
     push_unticked,                 paper keys here left out of the push by hand
     conflicts,                     a paper edited on both sides: hold | prma |
                                    mendeley | merge
     deletions}                     trash: both | never | to_mendeley

The two-way settings take effect only once push_approved: an account that
only imports keeps Mendeley 2's rules (nothing trashed, a paper that was
here before only filled).

The preview of an import, which writes nothing, is kept apart in
mendeley_previews under the same user id (it can hold a few thousand rows),
and so is the preview of the first push ("push" inside it).

mendeley_conflicts, keyed "<user id>/<Mendeley document id>", holds a paper
edited on both sides that waits for its user: {doc_id, key, title, fields:
{name: {here, there}}, doc (Mendeley's copy), modified, at}.

The tokens are sealed on top of the record's own encryption, because
server.encrypt_at_rest can be off, and are never sent back to anyone: the
Account screen hears only whether an account is connected and how the last
sync went.

mendeley_links, keyed "<user id>/<Mendeley id>", says which library record
each Mendeley document, folder, file, note and annotation became:
{kind, key, modified, ...}. A second sync updates that record in place
rather than matching it again. For two-way sync a document's link also keeps
base_here and base_there (importer.shared() of each side when the two last
agreed), a note's base (its text), a folder's base_name, and trashed.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from app.core import encryption
from app.core.db import (
    BUCKET_MENDELEY_ACCOUNTS, BUCKET_MENDELEY_CONFLICTS, BUCKET_MENDELEY_LINKS, BUCKET_MENDELEY_PREVIEWS, Record, Store,
)
from app.mendeley.client import Tokens


PAPERS = ("all", "have", "missing", "future", "none")
FOLDER_NEW, FOLDER_SKIP = "new", "skip"
SCOPES = ("linked_new", "linked", "all")
CONFLICTS = ("hold", "prma", "mendeley", "merge")
DELETIONS = ("both", "never", "to_mendeley")


@dataclass(frozen=True)
class Choices:
    """What a sync may bring. The default brings everything."""
    papers: str = "all"
    folders: dict[str, str] = field(default_factory=dict)
    unticked: frozenset[str] = frozenset()
    since: str = ""  # future: documents created in Mendeley before it stay out


@dataclass(frozen=True)
class TwoWay:
    """Two-way sync's settings (the first of each tuple is the default)."""
    push: bool = False
    approved: bool = False
    scope: str = "linked_new"
    since: str = ""
    unticked: frozenset[str] = frozenset()
    conflicts: str = "hold"
    deletions: str = "both"

    @property
    def on(self) -> bool:
        """Whether a sync pushes, and the two-way rules apply."""
        return self.push and self.approved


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
    choices: Choices = field(default_factory=Choices)
    approved: bool = False
    auto: bool = False
    two_way: TwoWay = field(default_factory=TwoWay)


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
        choices=choices_of(record), approved=approved_of(record), auto=auto_of(record),
        two_way=two_way_of(record),
    )


def choices_of(record: Record) -> Choices:
    papers = str(record.get("papers") or "all")
    folders = record.get("folders") if isinstance(record.get("folders"), dict) else {}
    return Choices(
        papers=papers if papers in PAPERS else "all",
        folders={str(k): str(v) for k, v in folders.items() if v},
        unticked=frozenset(str(i) for i in record.get("unticked") or [] if i),
        since=str(record.get("future_since") or ""),
    )


def two_way_of(record: Record) -> TwoWay:
    def pick(name: str, allowed: tuple[str, ...]) -> str:
        value = str(record.get(name) or "")
        return value if value in allowed else allowed[0]

    return TwoWay(
        push=bool(record.get("push")), approved=bool(record.get("push_approved")),
        scope=pick("push_scope", SCOPES), since=str(record.get("push_since") or ""),
        unticked=frozenset(str(k) for k in record.get("push_unticked") or [] if k),
        conflicts=pick("conflicts", CONFLICTS), deletions=pick("deletions", DELETIONS),
    )


def set_two_way(store: Store, user_id: int, *, push: bool | None = None, approved: bool | None = None,
                scope: str | None = None, since: str | None = None, unticked: list[str] | None = None,
                conflicts: str | None = None, deletions: str | None = None) -> None:
    """Changes the settings given; the rest stay. A value not allowed is refused."""
    for value, allowed in ((scope, SCOPES), (conflicts, CONFLICTS), (deletions, DELETIONS)):
        if value is not None and value not in allowed:
            raise ValueError(f"not one of {', '.join(allowed)}: {value}")

    def mutate(record: Record) -> None:
        for name, value in (("push", push), ("push_approved", approved), ("push_scope", scope),
                            ("push_since", since), ("conflicts", conflicts), ("deletions", deletions)):
            if value is not None:
                record[name] = value
        if unticked is not None:
            record["push_unticked"] = sorted({str(k) for k in unticked if k})

    store.update_value(BUCKET_MENDELEY_ACCOUNTS, user_id, mutate)


def approved_of(record: Record) -> bool:
    # An account synced before previews existed has cursors and no flag: it
    # was approved by being synced, and kept syncing every hour.
    return bool(record.get("approved", bool(record.get("documents_since"))))


def auto_of(record: Record) -> bool:
    return bool(record.get("auto", bool(record.get("documents_since"))))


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
        tx.delete(BUCKET_MENDELEY_PREVIEWS, user_id)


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


def set_choices(store: Store, user_id: int, choices: Choices, auto: bool, approved: bool | None = None) -> None:
    def mutate(record: Record) -> None:
        record["papers"] = choices.papers
        record["folders"] = dict(choices.folders)
        record["unticked"] = sorted(choices.unticked)
        record["future_since"] = choices.since
        record["auto"] = bool(auto)
        if approved is not None:
            record["approved"] = bool(approved)

    store.update_value(BUCKET_MENDELEY_ACCOUNTS, user_id, mutate)


def set_auto(store: Store, user_id: int, auto: bool) -> None:
    def mutate(record: Record) -> None:
        record["auto"] = bool(auto)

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
        tx.delete(BUCKET_MENDELEY_PREVIEWS, user_id)
        for key, _ in tx.all_prefixed(BUCKET_MENDELEY_CONFLICTS, f"{user_id}/"):
            tx.delete(BUCKET_MENDELEY_CONFLICTS, key)
    return True


# -- previews -----------------------------------------------------------------


def preview(store: Store, user_id: int) -> dict[str, Any] | None:
    record = store.get(BUCKET_MENDELEY_PREVIEWS, user_id)
    return dict(record) if record is not None else None


def put_preview(store: Store, user_id: int, value: dict[str, Any]) -> None:
    with store.transaction() as tx:
        tx.put(BUCKET_MENDELEY_PREVIEWS, user_id, value)


def drop_preview(store: Store, user_id: int) -> None:
    with store.transaction() as tx:
        tx.delete(BUCKET_MENDELEY_PREVIEWS, user_id)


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


# -- conflicts ----------------------------------------------------------------


def conflicts(store: Store, user_id: int) -> dict[str, dict[str, Any]]:
    """Papers edited on both sides that wait for a choice, by Mendeley document id."""
    prefix = f"{user_id}/"
    return {str(key)[len(prefix):]: dict(record) for key, record in store.all_prefixed(BUCKET_MENDELEY_CONFLICTS, prefix)}


def put_conflicts(store: Store, user_id: int, rows: dict[str, dict[str, Any]]) -> None:
    if not rows:
        return
    with store.transaction() as tx:
        for doc_id, record in rows.items():
            tx.put(BUCKET_MENDELEY_CONFLICTS, f"{user_id}/{doc_id}", record)


def drop_conflicts(store: Store, user_id: int, doc_ids: list[str]) -> None:
    if not doc_ids:
        return
    with store.transaction() as tx:
        for doc_id in doc_ids:
            tx.delete(BUCKET_MENDELEY_CONFLICTS, f"{user_id}/{doc_id}")
