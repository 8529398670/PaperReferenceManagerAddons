"""Which screens fold the sidebar away once someone scrolls down them, kept per
account. None until they pick some on the Appearance screen.

The server does not know the list of screens (static/index.html does): it
checks the shape of the names, so a new screen needs no change here, and a
name that is no longer a screen does nothing."""
from __future__ import annotations

import re

from app.core.db import BUCKET_USERS, Record, Store

MAX_SCREENS = 60

_SCREEN = re.compile(r"[a-z][a-z0-9-]{0,39}")


class SidebarError(ValueError):
    """What is wrong with a set of screens, worded for the caller."""


def check(screens: object) -> list[str]:
    """The screens, each once, or SidebarError if they cannot be stored."""
    if not isinstance(screens, list):
        raise SidebarError("screens must be a list")
    if len(screens) > MAX_SCREENS:
        raise SidebarError(f"at most {MAX_SCREENS} screens")
    for name in screens:
        if not isinstance(name, str) or _SCREEN.fullmatch(name) is None:
            raise SidebarError(f"unknown screen name {name!r}")
    return list(dict.fromkeys(screens))


def set_folds(store: Store, user_id: int, screens: list[str]) -> bool:
    """Replaces the account's screens. False if there is no such account."""
    checked = check(screens)

    def mutate(record: Record) -> None:
        if checked:
            record["sidebar_folds"] = checked
        else:
            record.pop("sidebar_folds", None)

    return store.update_value(BUCKET_USERS, user_id, mutate) is not None
