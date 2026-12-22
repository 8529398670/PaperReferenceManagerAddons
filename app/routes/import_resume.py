"""Fetching the PDFs that waited for a sign-in.

A paper whose PDF is behind the library proxy's sign-in is stored without it,
and remembered in the person's record (app/models/user_proxy.py wait_for),
which outlives a restart. Once a cookie that works arrives -- from the browser
connector, or the Account screen -- resume sends those papers again, and each
gets its PDF. Nobody has to retry them by hand.
"""
from __future__ import annotations

from typing import Any

from starlette.requests import Request

from app.core.security import actor_from
from app.imports import jobs
from app.models import users
from app.routes.helpers import Refused, get_store
from app.routes.imports import get_imports, importer_factory, lists_on_row, remembering


def resume(request: Request) -> int:
    """Sends the caller's waiting papers again. -> how many were queued. A
    list that is gone or locked keeps its papers waiting; nothing here is
    refused, as the caller asked for something else."""
    user = users.get_user(get_store(request), actor_from(request).user.id)
    if user is None or not user.proxy_waiting:
        return 0
    groups: dict[str, list[dict[str, Any]]] = {}
    for entry in user.proxy_waiting:
        groups.setdefault(str(entry.get("slug") or ""), []).append(entry)
    queued = 0
    for slug, entries in groups.items():
        try:
            queued += _scratch(request, slug, entries) if slug else _library(request, entries)
        except (Refused, jobs.ImportRefused):
            continue
    return queued


def _entries(entries: list[dict[str, Any]]) -> list[tuple[str, Any, list[str]]]:
    return [("url", str(e["input"]), list(e.get("lists") or [])) for e in entries if e.get("input")]


def _library(request: Request, entries: list[dict[str, Any]]) -> int:
    return get_imports(request).resume(actor_from(request).user.id, importer_factory(request), _entries(entries),
                                       remembering(request, lists_on_row(request)))


def _scratch(request: Request, slug: str, entries: list[dict[str, Any]]) -> int:
    from app.routes import scratch as routes

    record = routes.scratch_list(request, slug)
    if record.get("locked"):
        return 0
    imports, make, on_row = routes.scratch_job(request, record["slug"])
    return imports.resume(routes.job_key(request, record["slug"]), make, _entries(entries), on_row)
