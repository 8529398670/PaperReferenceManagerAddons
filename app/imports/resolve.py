"""One URL, DOI or dropped PDF -> a paper in the library, with its PDF when
one can be had.

A URL is first made the publisher's own (proxy.to_proper: a link copied
through EZproxy), then its DOI or arXiv id is read off it; when it carries
neither, its page is fetched for the citation_* tags publishers write for
Google Scholar. OpenAlex then gives the metadata, the same lookup the content
pipeline makes (app/content/openalex.py).

The PDF is looked for in order, first found wins:
  1. arXiv's own PDF, for an arXiv paper;
  2. the open-access copy OpenAlex knows of;
  3. the pasted page itself, through the person's proxy when they have one;
  4. the DOI's landing page, through the proxy when they have one.
A page that only sends a browser on (a meta refresh, as Elsevier's DOI links
use) is followed once. A page that is HTML is read for its citation_pdf_url and
that is tried once.
Only a body that starts %PDF- counts.

A paper the library already has (Catalogue.match: DOI, else title) is left
alone, but for one thing: matched by its DOI and without a PDF, it is given the
one found. A paper with no PDF anywhere is stored with its metadata alone. So is
one whose PDF sits behind a proxy sign-in that has run out: sent again once the
person has signed in, it gets its PDF.

Items are Zotero's JSON, stored through app/library/ingest.py like the Zotero
plugin's, so nothing here writes a library directly.
"""
from __future__ import annotations

import re
import secrets
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin, urlparse

from app.content import links
from app.content import openalex
from app.extras.logcheck import doi_in
from app.imports import browser_fetch, ieee, pdfmeta, proxy
from app.imports.fetch import MAX_PDF_BYTES, FetchError, Fetcher, Page
from app.library import ingest

ZOTERO_KEY_CHARS = "23456789ABCDEFGHIJKLMNPQRSTUVWXYZ"
ARXIV_URL_RE = re.compile(r"arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5}|[a-z][a-z.\-]+/\d{7})(?:v\d+)?", re.IGNORECASE)
ARXIV_ID_RE = re.compile(r"^(?:arxiv:)?\s*(\d{4}\.\d{4,5}|[a-z][a-z.\-]+/\d{7})(?:v\d+)?$", re.IGNORECASE)
ARXIV_DOI_RE = re.compile(r"^10\.48550/arxiv\.(.+)$", re.IGNORECASE)
PREPRINT_PREFIXES = {"10.1101": "bioRxiv", "10.64898": "bioRxiv", "10.31234": "PsyArXiv", "10.21203": "Research Square",
                     "10.20944": "Preprints", "10.48550": "arXiv", "10.31219": "OSF Preprints", "10.2139": "SSRN"}
REFRESH_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*[;,]\s*url\s*=\s*(.+)$", re.IGNORECASE | re.DOTALL)
PDF_ACCEPT = "application/pdf,text/html;q=0.8,*/*;q=0.5"
MAX_TITLE = 1000
BEHIND_SIGN_IN = "that is behind your library proxy's sign-in, and is fetched once you sign in again"
BOT_CHECK = ("{host} lets only a web browser in, so its PDF cannot be fetched here: "
             "add the PDF itself, or save the paper with the browser connector")

# What a row ends as.
ADDED = "added"          # stored with its PDF
METADATA = "metadata"    # stored without a PDF: none could be found
EXISTS = "exists"        # the library has it already
LOGIN = "login"          # its PDF is behind the proxy's sign-in: stored without it, when it could be named
FAILED = "failed"


def new_key() -> str:
    return "".join(secrets.choice(ZOTERO_KEY_CHARS) for _ in range(8))


def arxiv_of(value: str) -> str:
    """An arXiv id out of a URL, an "arXiv:" id or arXiv's DOI, or ""."""
    value = (value or "").strip()
    found = ARXIV_URL_RE.search(value) or ARXIV_ID_RE.match(value)
    if found:
        return found.group(1)
    doi = ARXIV_DOI_RE.match(value)
    return doi.group(1) if doi else ""


def bare_doi(value: str) -> str:
    """A DOI typed or pasted on its own ("10.1/x", "doi:10.1/x"), or ""."""
    value = (value or "").strip()
    if value.lower().startswith("doi:"):
        value = value[4:].strip()
    return doi_in(value) if value.startswith("10.") else ""


# -- the citation_* tags ---------------------------------------------------------------


def parse_meta(body: bytes, base: str) -> dict[str, Any]:
    """What a landing page's citation_* (and dc.*) tags say: title, doi,
    pdf_url, authors, journal, date, volume, issue, pages, abstract."""
    try:
        from lxml import html as lhtml

        tree = lhtml.fromstring(body[:2_000_000])
    except Exception:  # noqa: BLE001 - not HTML after all
        return {}
    tags: dict[str, list[str]] = {}
    for node in tree.iter("meta"):
        name = str(node.get("name") or node.get("property") or "").strip().lower()
        content = " ".join(str(node.get("content") or "").split())
        if name and content:
            tags.setdefault(name, []).append(content)

    def first(*names: str) -> str:
        for name in names:
            if tags.get(name):
                return tags[name][0]
        return ""

    pdf_url = first("citation_pdf_url")
    doi = first("citation_doi", "dc.identifier", "prism.doi", "bepress_citation_doi")
    first_page, last_page = first("citation_firstpage"), first("citation_lastpage")
    return {
        "title": first("citation_title", "dc.title", "og:title")[:MAX_TITLE],
        "doi": doi_in(doi) if doi else "",
        "pdf_url": urljoin(base, pdf_url) if pdf_url else "",
        "authors": tags.get("citation_author") or tags.get("dc.creator") or [],
        "journal": first("citation_journal_title", "citation_conference_title", "prism.publicationname"),
        "date": first("citation_publication_date", "citation_date", "citation_online_date", "dc.date"),
        "volume": first("citation_volume"),
        "issue": first("citation_issue"),
        "pages": f"{first_page}-{last_page}" if first_page and last_page else first_page,
        "abstract": first("citation_abstract", "dc.description", "description")[:20000],
    }


def refresh_url(body: bytes, base: str) -> str:
    """Where a page's <meta http-equiv="refresh"> sends a browser within 10
    seconds, or ""."""
    if b"refresh" not in body[:20_000].lower():
        return ""
    try:
        from lxml import html as lhtml

        tree = lhtml.fromstring(body[:20_000])
    except Exception:  # noqa: BLE001 - not HTML after all
        return ""
    for node in tree.iter("meta"):
        if str(node.get("http-equiv") or "").strip().lower() != "refresh":
            continue
        found = REFRESH_RE.match(str(node.get("content") or ""))
        if found and float(found.group(1)) <= 10:
            return urljoin(base, found.group(2).strip().strip("'\"").strip())
    return ""


# -- Zotero's JSON ------------------------------------------------------------------------


def _creator(name: str) -> dict[str, str]:
    name = " ".join((name or "").split())
    if "," in name:
        last, first = (part.strip() for part in name.split(",", 1))
    else:
        first, _, last = name.rpartition(" ")
    if not first:
        return {"creatorType": "author", "name": last}
    return {"creatorType": "author", "firstName": first, "lastName": last}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def item_data(key: str, *, work: dict[str, Any] | None, meta: dict[str, Any], doi: str, arxiv: str, title: str,
              url: str, source: str) -> dict[str, Any]:
    """Zotero's JSON for the paper, from OpenAlex's work where there is one,
    the page's tags otherwise."""
    work = work or {}
    location = (work.get("primary_location") or {}).get("source") or {}
    biblio = work.get("biblio") or {}
    authors = [str((a.get("author") or {}).get("display_name") or "") for a in work.get("authorships") or []]
    authors = [a for a in authors if a] or list(meta.get("authors") or [])
    first_page, last_page = biblio.get("first_page") or "", biblio.get("last_page") or ""
    pages = f"{first_page}-{last_page}" if first_page and last_page and first_page != last_page else first_page
    prefix = doi.split("/", 1)[0] if doi else ""
    repository = "arXiv" if arxiv else PREPRINT_PREFIXES.get(prefix, "")
    if repository == "bioRxiv" and "medrxiv.org" in (url or "").lower():
        repository = "medRxiv"  # openRxiv's 10.64898 DOIs cover both
    preprint = bool(arxiv) or work.get("type") == "preprint" or bool(repository)
    now = _now()
    data: dict[str, Any] = {
        "key": key,
        "itemType": "preprint" if preprint else "journalArticle",
        "title": (work.get("title") or work.get("display_name") or meta.get("title") or title or "Untitled")[:MAX_TITLE],
        "creators": [_creator(a) for a in authors[:200]],
        "abstractNote": links.abstract_from_inverted(work.get("abstract_inverted_index")) or meta.get("abstract") or "",
        "date": work.get("publication_date") or meta.get("date") or "",
        "DOI": doi,
        "url": url,
        "accessDate": now,
        "extra": f"Imported by PRMA from {source}"[:2000],
        "tags": [],
        "collections": [],
        "relations": {},
        "dateAdded": now,
        "dateModified": now,
    }
    if preprint:
        data["repository"] = location.get("display_name") or repository
        if arxiv:
            data["archiveID"] = f"arXiv:{arxiv}"
    else:
        data["publicationTitle"] = location.get("display_name") or meta.get("journal") or ""
        data["volume"] = biblio.get("volume") or meta.get("volume") or ""
        data["issue"] = biblio.get("issue") or meta.get("issue") or ""
        data["pages"] = pages or meta.get("pages") or ""
    return data


def pdf_name(data: dict[str, Any]) -> str:
    """Zotero's own way of naming the file: Author - Year - Title.pdf."""
    creators = data.get("creators") or []
    author = (creators[0].get("lastName") or creators[0].get("name") or "") if creators else ""
    year = str(data.get("date") or "")[:4]
    title = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", " ", str(data.get("title") or "paper"))
    parts = [p for p in (author, year if year.isdigit() else "", " ".join(title.split())[:120]) if p]
    return " - ".join(parts) + ".pdf"


# -- the work of one row -------------------------------------------------------------------


@dataclass
class Importer:
    """One person's import: where it goes, how it fetches, how it checks
    what the library has. Made per job (jobs.py), used from its thread."""

    fetcher: Fetcher
    target: ingest.Target | None
    match: Callable[[str, str], tuple[Any, str]] | None
    openalex: openalex.Client | None
    scratch: Path
    pause: Callable[[], None] = lambda: time.sleep(0.4)
    notes: list[str] = field(default_factory=list)
    # A real browser for the publishers that refuse this fetcher outright
    # (app/imports/browser_fetch.py). None turns it off.
    browser: browser_fetch.BrowserFetcher | None = None
    # IEEE Xplore's metadata API, asked before fetching an IEEE DOI: it gives
    # the article's Xplore number and whether it is open access
    # (app/imports/ieee.py). None, or no key, leaves only the number, read
    # from where the DOI points.
    ieee: ieee.Client | None = None
    # The Zotero key to put a PDF under, for a paper match found: "" when it
    # has one, or is not in the library this import writes. None: never.
    attach_to: Callable[[Any], str] | None = None

    @property
    def suffix(self) -> str:
        return self.fetcher.suffix

    @property
    def proxied(self) -> bool:
        """Whether to go through the proxy: only with a cookie to show it."""
        return bool(self.fetcher.suffix and self.fetcher.cookie)

    # -- lookups --

    def _work(self, doi: str, arxiv: str, title: str) -> dict[str, Any] | None:
        if self.openalex is None:
            return None
        tries: list[Callable[[], dict[str, Any]]] = []
        if doi:
            tries.append(lambda: self.openalex.by_doi(doi))
        if arxiv and not doi:
            tries.append(lambda: self.openalex.by_doi(f"10.48550/arXiv.{arxiv}"))
        if title:
            tries.append(lambda: self.openalex.by_title(title))
        for attempt in tries:
            try:
                return attempt()
            except openalex.NotFound:
                continue
            except openalex.Unavailable:
                return None
        return None

    def _exists(self, doi: str, title: str) -> tuple[Any, bool]:
        """The paper the library has already, and whether its DOI said so."""
        if self.match is None:
            return None, False
        found, _ = self.match(doi, "") if doi else (None, "")
        if found is not None:
            return found, True
        if title:
            found, _ = self.match("", title)
        return found, False

    def close(self) -> None:
        """Releases what the import held open: the browser, when it used one."""
        if self.browser is not None:
            self.browser.close()

    def _note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def _get(self, url: str, proxied: bool) -> Page | None:
        address = proxy.to_proxy(url, self.suffix) if proxied else url
        try:
            return self.fetcher.get(address, max_bytes=MAX_PDF_BYTES, accept=PDF_ACCEPT)
        except FetchError as error:
            self._note(str(error))
            return None

    def _pdf_at(self, url: str, proxied: bool, meta_out: dict[str, Any] | None = None) -> tuple[bytes | None, bool]:
        """The PDF at url, or behind its page's citation_pdf_url. ->
        (pdf, the proxy asked for a sign-in)."""
        page = self._get(url, proxied)
        if page is not None and not page.login and not page.bot_check and page.status < 400 and page.is_html:
            onward = refresh_url(page.body, page.url)
            if onward and onward != page.url:
                page = self._get(onward, proxied or proxy.under(urlparse(page.url).hostname or "", self.suffix))
        if page is None:
            return None, False
        if page.login:
            return None, True
        if page.bot_check:
            self._note(BOT_CHECK.format(host=urlparse(page.url).hostname))
            return None, False
        if page.status >= 400:
            self._note(f"{urlparse(page.url).hostname} answered {page.status}")
            return None, False
        if page.is_pdf:
            return page.body, False
        if not page.is_html:
            return None, False
        meta = parse_meta(page.body, page.url)
        if meta_out is not None:
            for name, value in meta.items():
                meta_out.setdefault(name, value)
        pdf_url = meta.get("pdf_url") or ""
        if not pdf_url or pdf_url == page.url:
            return None, False
        # citation_pdf_url on a proxied page may name the publisher's own
        # host: send it through the proxy too.
        # (to_proxy leaves an address already on the proxy as it is.)
        on_proxy = proxy.under(urlparse(page.url).hostname or "", self.suffix)
        inner = self._get(pdf_url, proxied or on_proxy)
        if inner is None:
            return None, False
        if inner.login:
            return None, True
        if inner.bot_check:
            self._note(BOT_CHECK.format(host=urlparse(inner.url).hostname))
            return None, False
        return (inner.body if inner.status < 400 and inner.is_pdf else None), False

    def _ieee(self, doi: str) -> ieee.Article | None:
        """The Xplore article for an IEEE DOI: its record from the metadata
        API when there is a key that works, otherwise just its number, from
        where the DOI points. A lookup that fails is a note, never the end of
        the import."""
        if not doi or not ieee.is_ieee(doi):
            return None
        if self.ieee is not None and self.ieee.usable:
            try:
                return self.ieee.by_doi(doi)
            except ieee.NotFound:
                pass
            except ieee.Unavailable as error:
                self._note(str(error))
        try:
            page = self.fetcher.get(ieee.handle_url(doi), accept="application/json")
        except FetchError as error:
            self._note(str(error))
            return None
        return ieee.article_from_handle(page.body, doi) if page.status == 200 else None

    def _find_pdf(self, *, arxiv: str, oa_pdf: str, page_url: str, doi: str) -> tuple[bytes | None, str, bool]:
        """-> (pdf, where it came from, the proxy asked for a sign-in)."""
        login = False
        candidates: list[tuple[str, bool, str]] = []
        # IEEE Xplore, for an IEEE DOI. Xplore's article page refuses
        # this fetcher, but its stamped-PDF endpoint answers it, so the article
        # number alone is enough to fetch the paper with no browser at all:
        # straight from Xplore when it is open access, through the proxy when it
        # is behind the subscription. The lookup also gives the browser fallback
        # the paper's own page to open, instead of following doi.org for it.
        article = self._ieee(doi)
        from_ieee: list[tuple[str, bool, str]] = []
        if article is not None:
            open_to_all = article.open_access
            for url in article.pdf_candidates():
                from_ieee.append((url, False if open_to_all else self.proxied,
                                  "IEEE" if open_to_all else ("IEEE (proxy)" if self.proxied else "IEEE")))
            page_url = page_url or article.page_url
        # An open Xplore PDF costs nothing to take, so it goes first. A
        # subscription one waits behind any free copy, so the person's library
        # session is only spent on a paper that really needs it.
        if article is not None and article.open_access:
            candidates.extend(from_ieee)
        if arxiv:
            candidates.append((f"https://arxiv.org/pdf/{arxiv}", False, "arXiv"))
        if oa_pdf:
            candidates.append((oa_pdf, False, "open access"))
        if article is not None and not article.open_access:
            candidates.extend(from_ieee)
        if page_url and urlparse(page_url).hostname not in ("doi.org", "dx.doi.org", "arxiv.org"):
            candidates.append((page_url, self.proxied, "proxy" if self.proxied else "publisher"))
        if doi:
            candidates.append((f"https://doi.org/{doi}", self.proxied, "proxy" if self.proxied else "publisher"))
        tried: set[str] = set()
        for url, proxied, via in candidates:
            if url in tried:
                continue
            tried.add(url)
            pdf, asked = self._pdf_at(url, proxied)
            login = login or asked
            if pdf:
                return pdf, via, False
            self.pause()
        # Nothing yet: try a real browser through the proxy. IEEE Xplore and
        # others answer a browser but not this fetcher, so this is where their
        # PDFs come from. A publisher that refuses an automated browser says so
        # in the row, to be saved with the connector instead.
        if self.browser is not None and self.browser.usable:
            found = self.browser.pdf(doi=doi, page_url=page_url)
            for note in self.browser.notes:
                self._note(note)
            self.browser.notes.clear()
            if found.pdf:
                return found.pdf, found.via, False
            if found.reason:
                self._note(found.reason)
            login = login or found.login
        return None, "", login

    # -- storing --

    def _store(self, data: dict[str, Any], pdf: Path | None, filename: str) -> str:
        """Stores the item, and its PDF as a child attachment. -> its key."""
        if self.target is None:
            raise ingest.IngestError(409, "there is no library to add to")
        parent = str(data["key"])
        self._write([{"key": parent, "data": data}], parent, pdf, filename, str(data.get("url") or ""))
        service = self.target.service
        if service is not None and hasattr(service, "restore_saved"):
            service.restore_saved([parent])
        return parent

    def _write(self, items: list[dict[str, Any]], parent: str, pdf: Path | None, filename: str, url: str) -> None:
        """Stores items, and the PDF as an attachment under parent, which is
        one of them or in the library already."""
        assert self.target is not None
        child = ""
        if pdf is not None:
            child = new_key()
            now = _now()
            items = [*items, {"key": child, "data": {
                "key": child, "itemType": "attachment", "parentItem": parent, "linkMode": "imported_file",
                "title": "Full Text PDF", "contentType": "application/pdf", "filename": filename,
                "url": url, "accessDate": now, "tags": [], "relations": {},
                "dateAdded": now, "dateModified": now,
            }}]
        result = ingest.store(self.target, items, [])
        failed = [r for r in result["results"] if not r.get("ok")]
        if failed:
            raise ingest.IngestError(424, str(failed[0].get("error") or "the library refused it"))
        if pdf is not None:
            size = pdf.stat().st_size
            mtime = int(time.time() * 1000)
            with open(pdf, "rb") as handle:
                for offset in range(0, size, ingest.UPLOAD_PIECE):
                    ingest.store_piece(self.target, child, filename, size, offset, mtime, handle.read(ingest.UPLOAD_PIECE))

    def _scratch_file(self, body: bytes) -> Path:
        self.scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(dir=self.scratch, suffix=".pdf", delete=False)
        with handle:
            handle.write(body)
        return Path(handle.name)

    # -- the two kinds of row --

    def url(self, raw: str) -> dict[str, Any]:
        """One pasted URL, DOI or arXiv id. -> its row."""
        self.notes = []
        row: dict[str, Any] = {"input": raw[:2000], "title": "", "doi": "", "key": "", "via": "", "state": FAILED, "message": ""}
        text = (raw or "").strip()
        doi, arxiv, url = bare_doi(text), "", ""
        if not doi:
            arxiv = arxiv_of(text)
            if text.lower().startswith(("http://", "https://")):
                url = proxy.to_proper(text, self.suffix)
                doi = doi_in(url) if not arxiv else ""
                arxiv = arxiv or arxiv_of(url)
            elif not arxiv:
                row["message"] = "not a URL, DOI or arXiv id"
                return row
        doi = doi or (f"10.48550/arXiv.{arxiv}" if arxiv else "")
        meta: dict[str, Any] = {}
        early_pdf: bytes | None = None
        login = False
        if url and not doi:
            # Nothing in the address says which paper: ask the page.
            early_pdf, login = self._pdf_at(url, self.proxied, meta)
            if early_pdf:
                found = self._pdf_ids(early_pdf)
                doi, arxiv = found["doi"], arxiv or found["arxiv"]
                meta.setdefault("title", found["title"])
            doi = doi or meta.get("doi") or ""
        work = self._work(doi, arxiv if not doi.startswith("10.48550/") else "", meta.get("title") or "")
        doi = doi or (openalex.compact(work)["doi"] if work else "")
        title = (work or {}).get("title") or meta.get("title") or ""
        row.update(doi=doi, title=title)
        if not doi and not title:
            row["message"] = "; ".join(self.notes) or ("the proxy asked to sign in again" if login else "could not tell which paper this is")
            row["state"] = LOGIN if login else FAILED
            return row
        found, by_doi = self._exists(doi, title)
        parent = ""
        if found is not None:
            # had: the row's key is the library paper's, not one just made.
            row.update(state=EXISTS, key=getattr(found, "key", ""), message="already in your library", had=True)
            # Only a DOI is proof enough to put a file under someone's paper.
            parent = self.attach_to(found) if by_doi and self.attach_to is not None else ""
            if not parent:
                return row
        pdf, via = early_pdf, ("proxy" if self.proxied else "publisher") if early_pdf else ""
        if pdf is None:
            oa_pdf = openalex.compact(work)["oa_pdf"] if work else ""
            pdf, via, asked = self._find_pdf(arxiv=arxiv, oa_pdf=oa_pdf, page_url=url, doi=doi)
            login = login or asked
        if found is not None and pdf is None:
            row.update(state=LOGIN if login else EXISTS,
                       message=f"already in your library, without its PDF: {BEHIND_SIGN_IN}" if login
                       else "already in your library, and no PDF could be found" + self._why())
            return row
        data = item_data(parent or new_key(), work=work, meta=meta, doi=doi, arxiv=arxiv, title=title, url=url or (f"https://doi.org/{doi}" if doi else ""),
                         source=text)
        row["title"] = row["title"] or data["title"]
        path = self._scratch_file(pdf) if pdf else None
        try:
            if parent:
                self._write([], parent, path, pdf_name(data), str(data["url"]))
            else:
                row["key"] = self._store(data, path, pdf_name(data))
        except ingest.IngestError as error:
            row.update(state=FAILED, message=str(error))
            return row
        finally:
            if path is not None:
                path.unlink(missing_ok=True)
        if pdf:
            row.update(state=ADDED, via=via, message="its PDF was added to the paper already in your library" if parent else "")
        elif login:
            row.update(state=LOGIN, message=f"saved without its PDF: {BEHIND_SIGN_IN}")
        else:
            row.update(state=METADATA, message="no PDF could be found" + self._why())
        return row

    def _why(self) -> str:
        return f" ({'; '.join(self.notes[-2:])})" if self.notes else ""

    def _pdf_ids(self, body: bytes) -> dict[str, str]:
        path = self._scratch_file(body)
        try:
            return pdfmeta.read(path)
        except pdfmeta.PdfError:
            return {"doi": "", "arxiv": "", "title": ""}
        finally:
            path.unlink(missing_ok=True)

    def pdf(self, path: Path, filename: str) -> dict[str, Any]:
        """One dropped PDF, staged at path. -> its row. The file is the
        caller's to remove."""
        self.notes = []
        row: dict[str, Any] = {"input": filename[:300], "title": "", "doi": "", "key": "", "via": "upload", "state": FAILED, "message": ""}
        try:
            info = pdfmeta.read(path)
        except pdfmeta.PdfError as error:
            row["message"] = str(error)
            return row
        doi, arxiv = info["doi"], info["arxiv"]
        if arxiv and not doi:
            doi = f"10.48550/arXiv.{arxiv}"
        stem = Path(filename).stem.replace("_", " ")
        guess = info["title"] or (stem if len(stem.split()) >= 4 else "")
        work = self._work(doi, "", guess)
        doi = doi or (openalex.compact(work)["doi"] if work else "")
        title = (work or {}).get("title") or info["title"] or stem
        row.update(doi=doi, title=title)
        found, _ = self._exists(doi, title if (work or info["title"]) else "")
        if found is not None:
            row.update(state=EXISTS, key=getattr(found, "key", ""), message="already in your library")
            return row
        data = item_data(new_key(), work=work, meta={}, doi=doi, arxiv=arxiv, title=title,
                         url=f"https://doi.org/{doi}" if doi else "", source=filename)
        row["title"] = data["title"]
        name = filename if filename.lower().endswith(".pdf") else pdf_name(data)
        try:
            row["key"] = self._store(data, path, name)
        except ingest.IngestError as error:
            row["message"] = str(error)
            return row
        row["state"] = ADDED
        if not work:
            row["message"] = "OpenAlex did not know it: check its details"
        return row
