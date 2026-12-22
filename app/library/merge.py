"""One paper saved twice: finding the copy the library already has, and
folding the two into one.

Two ways in:

  - redirect (POST /api/ingest/items): a paper arriving from the browser
    extension or the Zotero plugin that the library already holds is not
    stored again. Its attachments and notes go under the paper already there,
    so a second save brings the PDF the first one missed. The extension sends
    the paper first and each attachment in a later request, so the redirect is
    remembered (Aliases) for those.
  - merge (POST /api/library/merge): papers picked on the Lists screen. One
    is kept; the others' attachments and notes move under it, its empty
    fields are filled from them, their tags and collections are added to it,
    their rows on every list become its row, and they go to the trash
    (app/library/trash.py), where they can still be put back.

What counts as the same paper (same_as): the same DOI, read from the item's
DOI field, its Extra field or its URL (a publisher's page, proxied or not);
else, only when the new item has no DOI, the same title after folding, or
the same title once a site's name tail (" - Wu - 2026 - Journal - Wiley
Online Library", " | Nature") is cut off. Near titles are never merged on
their own: "Part I" and "Part II" are different papers.

Nothing here is deleted from Zotero or a ZoteroWebDAV server: the merged
papers' parents stay there, hidden by the trash; their children are moved by
writing them again with a new parentItem.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from app.extras.logcheck import doi_in
from app.imports import proxy
from app.library import ingest
from app.library.zotero import normalize_doi
from app.search import query as q

# Item types that are never a paper of their own.
CHILD_TYPES = ("attachment", "note", "annotation")
# A redirect is remembered this long: the extension sends a paper's
# attachments seconds after the paper, the Zotero plugin a later edit.
ALIAS_SECONDS = 7 * 24 * 3600
ALIAS_MAX = 5000
# A title shorter than this, folded, is too plain to match on alone.
MIN_TITLE = 20
# A site's name tail: " - ..." or " | ..." at the end of a page title.
TAIL_RE = re.compile(r"\s+[-|–—]\s+[^-|–—]+$")
EXTRA_DOI_RE = re.compile(r"^\s*DOI:\s*(\S+)", re.I | re.M)
# Fields filled on the kept paper when it has none and a merged one does.
FILL_FIELDS = ("abstractNote", "url", "date", "language", "pages", "volume", "issue", "ISSN", "publicationTitle",
               "journalAbbreviation", "DOI", "shortTitle")
# Types that have a DOI field in Zotero's schema.
DOI_TYPES = ("journalArticle", "conferencePaper", "preprint", "book", "bookSection", "report", "thesis", "dataset",
             "manuscript", "standard")
# Types a paper is better kept as than a web page.
WEAK_TYPES = ("webpage", "document")


class MergeError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


# -- the same paper? ---------------------------------------------------------


def doi_of(data: dict[str, Any]) -> str:
    """An item's DOI: its DOI field, a "DOI: ..." line in Extra, or one in its
    URL (a proxied URL made the publisher's own first). Lowercase, or ""."""
    found = normalize_doi(data.get("DOI")) or ""
    if not found:
        match = EXTRA_DOI_RE.search(str(data.get("extra") or ""))
        found = normalize_doi(match.group(1)) if match else ""
    if not found:
        url = str(data.get("url") or "").strip()
        if url.lower().startswith(("http://", "https://")):
            found = doi_in(proxy.to_proper(url))
    return (found or "").lower()


def title_variants(title: str) -> list[str]:
    """The folded title, then the folded title with each site's name tail
    cut off in turn, each long enough to match on."""
    out: list[str] = []
    current = str(title or "").strip()
    for _ in range(8):
        folded = q.fold(current)
        if len(folded) >= MIN_TITLE and folded not in out:
            out.append(folded)
        shorter = TAIL_RE.sub("", current)
        if shorter == current:
            break
        current = shorter
    return out


def same_as(catalogue: Any, data: dict[str, Any]) -> Any:
    """The paper (catalogue.Paper) the library already has for this item, or
    None. A DOI settles it on its own; a title counts only without one, and
    only exactly (after folding, and after cutting a site's name tail)."""
    doi = doi_of(data)
    if doi:
        paper, _ = catalogue.match(doi, "")
        return paper
    titles = getattr(catalogue, "_titles", {}) or {}
    for folded in title_variants(str(data.get("title") or "")):
        key = titles.get(folded)
        if key:
            paper = catalogue.get(key)
            if paper is not None:
                return paper
    return None


def _type_of(paper: Any) -> str:
    return str(paper.record.get("type") or "")


def keeper_rank(paper: Any) -> tuple[int, int, int, int, str]:
    """Higher is better to keep: has a DOI, is an article rather than a web
    page, has a PDF, has authors; then the one added first."""
    record = paper.record
    added = str(record.get("date_added") or "")
    return (1 if record.get("doi") else 0, 0 if _type_of(paper) in WEAK_TYPES else 1,
            1 if record.get("pdfs") or record.get("has_pdf") else 0, 1 if record.get("authors") else 0,
            "".join(chr(0x10FFFF - ord(c)) for c in added))


# -- the redirects the ingest route keeps ------------------------------------


@dataclass
class Aliases:
    """Incoming Zotero key -> the Zotero key of the paper it was folded into,
    per library. In memory: a restart forgets them, which only matters for a
    paper whose attachments arrive across it."""

    seen: dict[tuple[str, str], tuple[str, float]] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def get(self, library: str, key: str) -> str:
        with self.lock:
            found = self.seen.get((library, key))
            if found is None:
                return ""
            if time.time() - found[1] > ALIAS_SECONDS:
                del self.seen[(library, key)]
                return ""
            return found[0]

    def put(self, library: str, key: str, to: str) -> None:
        with self.lock:
            if len(self.seen) >= ALIAS_MAX:
                for old in sorted(self.seen, key=lambda k: self.seen[k][1])[: ALIAS_MAX // 4]:
                    del self.seen[old]
            self.seen[(library, key)] = (to, time.time())


def aliases_on(state: Any) -> Aliases:
    """The instance's one Aliases (its World, app/worlds.py), made when first
    wanted."""
    found = getattr(state, "ingest_aliases", None)
    if found is None:
        found = state.ingest_aliases = Aliases()
    return found


def redirect(catalogue: Any, library_id: str, aliases: Aliases, items: list[Any]) -> tuple[list[Any], list[dict[str, Any]], list[str]]:
    """Sorts what POST /api/ingest/items was sent. -> (items to store, results
    for the papers not stored because the library has them, the Zotero keys
    of those papers).

    A paper the library holds is dropped and remembered; children of a
    dropped (or earlier remembered) paper are pointed at the one kept. A
    paper whose copy in the library is only a web page is stored as it came:
    the web page is folded into it afterwards (fold_weak)."""
    kept: list[Any] = []
    results: list[dict[str, Any]] = []
    into: list[str] = []
    dropped: dict[str, str] = {}
    for raw in items:
        if not isinstance(raw, dict) or not isinstance(raw.get("data"), dict):
            kept.append(raw)
            continue
        key = str(raw.get("key") or "")
        data = raw["data"]
        kind = str(data.get("itemType") or "")
        parent = str(data.get("parentItem") or "")
        if kind in CHILD_TYPES or parent:
            target = dropped.get(parent) or (aliases.get(library_id, parent) if parent else "")
            if target:
                raw = {"key": key, "data": dict(data, parentItem=target)}
            kept.append(raw)
            continue
        if aliases.get(library_id, key):
            # The same paper sent again (an edit in desktop Zotero): still folded.
            to = aliases.get(library_id, key)
            dropped[key] = to
            results.append({"kind": "item", "key": key, "ok": True, "changed": False, "error": ""})
            into.append(to)
            continue
        found = same_as(catalogue, data)
        zkey = str(found.record.get("zkey") or "") if found is not None else ""
        if not zkey or zkey == key:
            kept.append(raw)
            continue
        if _type_of(found) in WEAK_TYPES and kind not in WEAK_TYPES:
            kept.append(raw)
            continue
        dropped[key] = zkey
        aliases.put(library_id, key, zkey)
        results.append({"kind": "item", "key": key, "ok": True, "changed": False, "error": ""})
        into.append(zkey)
    return kept, results, into


def onto(catalogue: Any, library_id: str, aliases: Aliases, items: list[Any], allowed: set[str]) -> tuple[list[Any], list[dict[str, Any]]]:
    """redirect for a scratch list's papers (allowed, their keys), which adds
    no paper: each paper sent must be one of them, and only what hangs off it
    is stored, under the copy already there. -> (items to store, results for
    the papers). MergeError 409 for anything else, before any is stored."""
    kept: list[Any] = []
    results: list[dict[str, Any]] = []
    sent: dict[str, str] = {}
    for raw in items:
        if not isinstance(raw, dict) or not isinstance(raw.get("data"), dict):
            raise MergeError(400, "each item must be {key, data}")
        key, data = str(raw.get("key") or ""), raw["data"]
        parent = str(data.get("parentItem") or "")
        if parent or str(data.get("itemType") or "") in CHILD_TYPES:
            to = sent.get(parent) or (aliases.get(library_id, parent) if parent else "")
            if not to:
                raise MergeError(409, "that file belongs to no paper on this list")
            kept.append({"key": key, "data": dict(data, parentItem=to)})
            continue
        found = same_as(catalogue, data)
        zkey = str(found.record.get("zkey") or "") if found is not None and found.key in allowed else ""
        if not zkey:
            raise MergeError(409, "that paper is not on this list")
        sent[key] = zkey
        results.append({"kind": "item", "key": key, "ok": True, "changed": False, "error": ""})
    for key, zkey in sent.items():
        aliases.put(library_id, key, zkey)
    return kept, results


# -- folding papers together -------------------------------------------------


def _filled(keep: dict[str, Any], others: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The kept paper's data with its empty fields filled and the others'
    tags and collections added, or None when nothing changes."""
    data = dict(keep)
    changed = False
    kind = str(data.get("itemType") or "")
    for other in others:
        for name in FILL_FIELDS:
            if name not in other or str(data.get(name) or "").strip():
                continue
            if name == "DOI" and kind not in DOI_TYPES:
                continue
            if name not in data and name not in ("abstractNote", "url", "date", "language", "shortTitle"):
                continue  # not a field of this item type, as far as its data says
            value = other.get(name)
            if isinstance(value, str) and value.strip():
                data[name] = value
                changed = True
        tags = list(data.get("tags") or [])
        have = {str(t.get("tag") or "") for t in tags if isinstance(t, dict)}
        for tag in other.get("tags") or []:
            if isinstance(tag, dict) and tag.get("tag") and str(tag["tag"]) not in have:
                tags.append({"tag": str(tag["tag"]), **({"type": tag["type"]} if tag.get("type") else {})})
                have.add(str(tag["tag"]))
                changed = True
        data["tags"] = tags
        collections = list(data.get("collections") or [])
        for collection in other.get("collections") or []:
            if collection not in collections:
                collections.append(collection)
                changed = True
        data["collections"] = collections
    return data if changed else None


def _rekey_rows(rows: list[dict[str, Any]], keep: Any, gone: set[str]) -> int:
    """A list's rows (items or staging): each merged paper's row becomes the
    kept paper's, or is folded into it when the kept paper is there already."""
    keep_key = keep.key
    have = next((row for row in rows if row.get("key") == keep_key), None)
    changed = 0
    out: list[dict[str, Any]] = []
    for row in rows:
        if row.get("key") not in gone:
            out.append(row)
            continue
        changed += 1
        if have is None:
            row = dict(row, key=keep_key, doi=keep.record.get("doi") or row.get("doi") or "",
                       title=keep.record.get("title") or row.get("title") or "")
            have = row
            out.append(row)
            continue
        for tag in row.get("tags") or []:
            if tag not in (have.get("tags") or []):
                have.setdefault("tags", []).append(tag)
        for name, value in (row.get("fields") or {}).items():
            if value and not (have.get("fields") or {}).get(name):
                have.setdefault("fields", {})[name] = value
    rows[:] = out
    return changed


def fold_lists(boards: Any, keep: Any, gone: set[str], by: str) -> int:
    """Every stored list's rows of the merged papers become the kept paper's.
    -> how many lists changed. A view-only list is left as it is."""
    if boards is None:
        return 0
    from app.boards import store as board_store

    def change(doc: dict[str, Any]) -> int:
        count = 0
        for part in ("items", "staging"):
            rows = doc.get(part)
            if isinstance(rows, list):
                count += _rekey_rows(rows, keep, gone)
        return count

    changed = 0
    for row in board_store.list_boards(boards.store):
        done = boards.absorb(row["slug"], change, by)
        if isinstance(done, int) and done:
            changed += 1
    boards.library_stale()
    return changed


def merge(service: Any, target: ingest.Target, keys: list[str], keep_key: str, boards: Any, by: str) -> dict[str, Any]:
    """Folds the papers keys into one: keep_key, else the best to keep
    (keeper_rank). -> {kept, merged, moved, lists}. MergeError when there are
    not two papers to merge."""
    catalogue = service.catalogue
    library = getattr(service, "library", None)
    if not hasattr(library, "children_of"):
        raise MergeError(409, "papers can only be merged in a ZoteroWebDAV library or one this server keeps")
    papers = []
    for key in dict.fromkeys(str(k) for k in keys):
        paper = catalogue.get(key)
        if paper is None:
            raise MergeError(404, f"the library has no paper {key}")
        papers.append(paper)
    if keep_key and keep_key not in {p.key for p in papers}:
        paper = catalogue.get(keep_key)
        if paper is None:
            raise MergeError(404, f"the library has no paper {keep_key}")
        papers.insert(0, paper)
    if len(papers) < 2:
        raise MergeError(400, "pick at least two papers to merge")
    keep = next((p for p in papers if p.key == keep_key), None) if keep_key else None
    keep = keep or max(papers, key=keeper_rank)
    others = [p for p in papers if p is not keep]
    keep_zkey = str(keep.record.get("zkey") or "")
    keep_data = library.item_data(keep_zkey) if keep_zkey else None
    if keep_data is None:
        raise MergeError(409, "the paper to keep is not in the library's records yet: try again in a minute")
    records: list[dict[str, Any]] = []
    other_data: list[dict[str, Any]] = []
    moved = 0
    for other in others:
        zkey = str(other.record.get("zkey") or "")
        data = library.item_data(zkey) if zkey else None
        if data is not None:
            other_data.append(data)
        for child_key, child in library.children_of(zkey) if zkey else []:
            records.append({"key": child_key, "data": dict(child, parentItem=keep_zkey)})
            moved += 1
    filled = _filled(keep_data, other_data)
    if filled is not None:
        records.insert(0, {"key": keep_zkey, "data": filled})
    if records:
        result = ingest.store(target, records, [])
        failed = [r for r in result["results"] if not r.get("ok")]
        if failed:
            raise MergeError(424, str(failed[0].get("error") or "the library refused the merge"))
    gone = {p.key for p in others}
    lists = fold_lists(boards, keep, gone, by)
    service.trash_papers(sorted(gone), by)
    return {"kept": keep.key, "merged": sorted(gone), "moved": moved, "lists": lists}


def weak_copies(catalogue: Any, data: dict[str, Any]) -> list[Any]:
    """The web-page papers in the library that are copies of this item: a
    DOI in their URL that is this item's, or their title, once a site's name
    tail is cut off, this item's title."""
    doi = doi_of(data)
    title = q.fold(data.get("title"))
    if not doi and len(title) < MIN_TITLE:
        return []
    found = []
    for paper in catalogue.all():
        if _type_of(paper) not in WEAK_TYPES or paper.record.get("zkey") == data.get("key"):
            continue
        record = paper.record
        if doi and doi_of({"url": record.get("url") or "", "DOI": record.get("doi") or ""}) == doi:
            found.append(paper)
        elif title and title in title_variants(str(record.get("title") or "")):
            found.append(paper)
    return found


def fold_weak(service: Any, target: ingest.Target, stored: list[Any], boards: Any, by: str) -> list[str]:
    """After a save: web-page copies of a paper just stored (redirect leaves a
    real paper whose copy is only a web page for here) are merged into it,
    once the library has read the new paper. -> the keys merged away. Run in
    a thread; does nothing when the new paper does not arrive in a minute."""
    catalogue = service.catalogue
    done: list[str] = []
    for raw in stored:
        data = raw.get("data") if isinstance(raw, dict) else None
        if not isinstance(data, dict) or data.get("parentItem"):
            continue
        kind = str(data.get("itemType") or "")
        if kind in CHILD_TYPES or kind in WEAK_TYPES:
            continue
        weak = weak_copies(catalogue, dict(data, key=raw.get("key")))
        if not weak:
            continue
        fresh = None
        for _ in range(20):
            fresh = next((p for p in catalogue.all() if p.record.get("zkey") == raw.get("key")), None)
            if fresh is not None:
                break
            time.sleep(3)
        if fresh is None:
            continue
        keys = [p.key for p in weak if p.key != fresh.key]
        if not keys:
            continue
        try:
            merge(service, target, [fresh.key, *keys], fresh.key, boards, by)
            done.extend(keys)
        except MergeError:
            continue
    return done
