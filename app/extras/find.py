"""Searching the paper sites for new papers: OpenAlex, arXiv, PubMed, Crossref
and OpenReview, one site and one page a call, every answer in one shape.

The missing pool (app/content/pool.py) only holds works the library's papers
cite, or that cite them. This asks the sites themselves, so a preprint nothing
links to yet is found too. Nothing is stored.

Each site's own query syntax is passed on as it is. The hosts are fixed here:
a caller chooses a site by name and never an address. Each site is asked one
request at a time with the pause it wants between two (PAUSE_SECONDS), shared
by every caller of this process.
"""
from __future__ import annotations

import http.client
import json
import re
import threading
import time
import urllib.parse
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from app.content import openalex
from app.library.zotero import normalize_doi

SOURCES = ("openalex", "arxiv", "pubmed", "crossref", "openreview")
NAMES = {"openalex": "OpenAlex", "arxiv": "arXiv", "pubmed": "PubMed", "crossref": "Crossref", "openreview": "OpenReview"}

ARXIV = "https://export.arxiv.org/api/query"
PUBMED = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
CROSSREF = "https://api.crossref.org/works"
OPENREVIEW = "https://api2.openreview.net/notes/search"

# Between two requests to one site. arXiv asks for 3 seconds, OpenReview
# allows 20 requests a minute, PubMed 3 a second without a key.
PAUSE_SECONDS = {"openalex": 0.2, "arxiv": 3.0, "pubmed": 0.4, "crossref": 0.5, "openreview": 3.5}
# The longest a caller waits for its turn at one site.
TURN_SECONDS = 60
TIMEOUT_SECONDS = 45
MAX_TRIES = 3
# The longest pause a site may ask for (Retry-After) before the search gives up.
MAX_RETRY_WAIT = 20
MAX_BYTES = 30 * 1024 * 1024
MAX_AUTHORS = 30
# PubMed's esearch reaches no further than this.
PUBMED_REACH = 9999

DOI = re.compile(r"10\.\d{4,9}/\S+")
WID = re.compile(r"W\d+")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


class SearchFailed(Exception):
    """The site could not be asked, or refused the search. The message is for
    the caller."""


class BadSearch(Exception):
    """The search itself is wrong, and no site was asked."""


@dataclass
class Query:
    source: str
    q: str = ""
    since: str = ""
    until: str = ""
    cites: list[str] = field(default_factory=list)
    publisher: str = ""
    page: int = 1
    limit: int = 50
    abstracts: bool = True


@dataclass
class Found:
    works: list[dict[str, Any]]
    total: int


def parse_day(value: str, name: str) -> str:
    value = value.strip()
    if not value:
        return ""
    try:
        if not DAY.fullmatch(value):
            raise ValueError
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise BadSearch(f"{name} must be a date like 2026-12-19") from None
    return value


def check(query: Query) -> None:
    """Raises BadSearch. Tidies the dates."""
    if query.source not in SOURCES:
        raise BadSearch("source must be one of: " + ", ".join(SOURCES))
    query.q = " ".join(query.q.split())
    query.since = parse_day(query.since, "since")
    query.until = parse_day(query.until, "until")
    if query.since and query.until and query.since > query.until:
        raise BadSearch("since is after until")
    if (query.cites or query.publisher) and query.source != "openalex":
        raise BadSearch("cites and publisher work with source openalex only")
    if any(not WID.fullmatch(wid) for wid in query.cites) or len(query.cites) > 50:
        raise BadSearch("cites takes at most 50 OpenAlex work ids, such as W2741809807")
    if query.publisher and not re.fullmatch(r"P\d+", query.publisher):
        raise BadSearch("publisher is an OpenAlex publisher id, such as P4310319965")
    if not query.q and not query.cites:
        raise BadSearch("give a search in q" + (" or work ids in cites" if query.source == "openalex" else ""))


def work(source: str, title: Any, doi: Any = "", ident: Any = "", date: Any = "", venue: Any = "", authors: list[str] | None = None,
         abstract: Any = "", url: Any = "", kind: Any = "") -> dict[str, Any]:
    date = str(date or "")
    return {
        "source": source,
        "id": str(ident or ""),
        "title": " ".join(str(title or "").split()),
        "doi": normalize_doi(str(doi or "")) or "",
        "year": int(date[:4]) if date[:4].isdigit() else None,
        "date": date,
        "journal": " ".join(str(venue or "").split()),
        "authors": [a for a in (authors or []) if a][:MAX_AUTHORS],
        "abstract": " ".join(str(abstract or "").split()),
        "url": str(url or ""),
        "type": str(kind or ""),
    }


def _open(url: str) -> tuple[int, dict[str, str], bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": openalex.USER_AGENT, "Accept": "application/json, application/xml;q=0.9, */*;q=0.1"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise SearchFailed("the answer was too large")
            return response.status, {k.lower(): v for k, v in response.headers.items()}, body
    except urllib.error.HTTPError as error:
        return error.code, {k.lower(): v for k, v in (error.headers or {}).items()}, error.read(2000)


class Finder:
    """One for the process (FINDER below): it holds each site's turn."""

    def __init__(self, opener: Callable[[str], tuple[int, dict[str, str], bytes]] | None = None, sleep: Callable[[float], None] = time.sleep) -> None:
        # Both replaced in tests.
        self.opener = opener or _open
        self.sleep = sleep
        self._turns = {source: threading.Lock() for source in SOURCES}
        self._last = dict.fromkeys(SOURCES, 0.0)

    def search(self, query: Query, openalex_key: str = "") -> Found:
        """BadSearch, SearchFailed."""
        check(query)
        turn = self._turns[query.source]
        if not turn.acquire(timeout=TURN_SECONDS):
            raise SearchFailed(f"{NAMES[query.source]} is busy with other searches, try again in a minute")
        try:
            if query.source == "openalex":
                return self._openalex(query, openalex_key)
            return getattr(self, "_" + query.source)(query)
        except (ValueError, KeyError, TypeError, AttributeError, ET.ParseError):
            raise SearchFailed(f"{NAMES[query.source]} sent something that could not be read") from None
        finally:
            turn.release()

    # -- one request ---------------------------------------------------------------

    def _get(self, source: str, url: str, params: dict[str, Any]) -> bytes:
        if params:
            url += "?" + urllib.parse.urlencode(params)
        name, last = NAMES[source], "no answer"
        for attempt in range(MAX_TRIES):
            early = self._last[source] + PAUSE_SECONDS[source] - time.monotonic()
            if early > 0:
                self.sleep(early)
            wait = 2.0 ** attempt
            try:
                status, headers, body = self.opener(url)
            except (OSError, http.client.HTTPException) as error:
                last = type(error).__name__
            else:
                if status == 200:
                    return body
                if status == 404:
                    raise SearchFailed(f"{name} has no such record")
                if status != 429 and status < 500:
                    raise SearchFailed(f"{name} refused the search ({status}); check its syntax")
                last = f"it answered {status}"
                asked = headers.get("retry-after", "")
                if asked.isdigit():
                    wait = float(asked)
            finally:
                self._last[source] = time.monotonic()
            if wait > MAX_RETRY_WAIT:
                break
            if attempt + 1 < MAX_TRIES:
                self.sleep(wait)
        raise SearchFailed(f"{name} could not be searched: {last}")

    def _json(self, source: str, url: str, params: dict[str, Any]) -> dict[str, Any]:
        data = json.loads(self._get(source, url, params))
        if not isinstance(data, dict):
            raise ValueError
        return data

    # -- the sites -----------------------------------------------------------------

    def _openalex(self, query: Query, key: str) -> Found:
        filters = []
        if query.q:
            # A comma separates filters, so one in the search would end it.
            filters.append("title_and_abstract.search:" + query.q.replace(",", " "))
        if query.cites:
            filters.append("cites:" + "|".join(query.cites))
        if query.publisher:
            filters.append("primary_location.source.host_organization_lineage:" + query.publisher)
        if query.since:
            filters.append("from_publication_date:" + query.since)
        if query.until:
            filters.append("to_publication_date:" + query.until)
        params = {"filter": ",".join(filters), "sort": "publication_date:desc", "per-page": query.limit, "page": query.page,
                  "select": openalex.COMPACT_FIELDS}
        if key:
            params["api_key"] = key
        data = self._json("openalex", openalex.BASE, params)
        works = []
        for raw in data.get("results") or []:
            c = openalex.compact(raw)
            works.append(work("openalex", c["title"], c["doi"], c["wid"], c["pubdate"] or c["year"], c["journal"], [a[1] for a in c["authors"]],
                              c["abstract"], "https://openalex.org/" + c["wid"], c["type"]))
        return Found(works, int((data.get("meta") or {}).get("count") or 0))

    def _arxiv(self, query: Query) -> Found:
        search = query.q
        if query.since or query.until:
            since = (query.since or "1991-01-01").replace("-", "")
            until = (query.until or datetime.now(timezone.utc).strftime("%Y-%m-%d")).replace("-", "")
            search = f"({search}) AND submittedDate:[{since}0000 TO {until}2359]"
        body = self._get("arxiv", ARXIV, {"search_query": search, "sortBy": "submittedDate", "sortOrder": "descending",
                                         "start": (query.page - 1) * query.limit, "max_results": query.limit})
        atom, meta, own = "{http://www.w3.org/2005/Atom}", "{http://a9.com/-/spec/opensearch/1.1/}", "{http://arxiv.org/schemas/atom}"
        root = ET.fromstring(body)
        works = []
        for entry in root.findall(atom + "entry"):
            link = (entry.findtext(atom + "id") or "").strip()
            if "/api/errors" in link:
                raise SearchFailed("arXiv refused the search: " + " ".join((entry.findtext(atom + "summary") or "").split())[:200])
            ident = re.sub(r"v\d+$", "", link.split("/abs/", 1)[-1])
            works.append(work("arxiv", entry.findtext(atom + "title"), f"10.48550/arXiv.{ident}", ident, (entry.findtext(atom + "published") or "")[:10],
                              entry.findtext(own + "journal_ref") or "arXiv", [(a.findtext(atom + "name") or "").strip() for a in entry.findall(atom + "author")],
                              entry.findtext(atom + "summary"), f"https://arxiv.org/abs/{ident}", "preprint"))
        return Found(works, int(root.findtext(meta + "totalResults") or 0))

    def _pubmed(self, query: Query) -> Found:
        start = (query.page - 1) * query.limit
        if start + query.limit > PUBMED_REACH:
            raise BadSearch(f"PubMed shows only the first {PUBMED_REACH} results; narrow the search")
        params: dict[str, Any] = {"db": "pubmed", "term": query.q, "retmode": "json", "retmax": query.limit, "retstart": start, "sort": "pub_date"}
        if query.since or query.until:
            # edat is when PubMed got the record, so a paper indexed late is not missed.
            params |= {"datetype": "edat", "mindate": (query.since or "1900-01-01").replace("-", "/"),
                       "maxdate": (query.until or datetime.now(timezone.utc).strftime("%Y-%m-%d")).replace("-", "/")}
        result = self._json("pubmed", PUBMED + "/esearch.fcgi", params)["esearchresult"]
        if result.get("ERROR"):
            raise SearchFailed("PubMed refused the search: " + str(result["ERROR"])[:200])
        ids = [str(i) for i in result.get("idlist") or []]
        total = int(result.get("count") or 0)
        if not ids:
            return Found([], total)
        root = ET.fromstring(self._get("pubmed", PUBMED + "/efetch.fcgi", {"db": "pubmed", "id": ",".join(ids), "retmode": "xml"}))
        works = [self._pubmed_work(article) for article in root.findall("PubmedArticle")]
        return Found(works, total)

    @staticmethod
    def _pubmed_work(node: ET.Element) -> dict[str, Any]:
        def text(found: ET.Element | None) -> str:
            return "" if found is None else "".join(found.itertext())

        pmid = text(node.find("MedlineCitation/PMID"))
        article = node.find("MedlineCitation/Article")
        if article is None:
            return work("pubmed", "", "", pmid, url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/")
        doi = next((text(i) for i in node.findall("PubmedData/ArticleIdList/ArticleId") if i.get("IdType") == "doi"), "")
        when = article.find("ArticleDate")
        if when is None:
            when = node.find("PubmedData/History/PubMedPubDate[@PubStatus='entrez']")
        date = ""
        if when is not None:
            date = "-".join(text(when.find(part)).strip().zfill(2) for part in ("Year", "Month", "Day"))
        authors = [" ".join(filter(None, (text(a.find("ForeName")), text(a.find("LastName"))))) or text(a.find("CollectiveName"))
                   for a in article.findall("AuthorList/Author")]
        abstract = " ".join(text(part) for part in article.findall("Abstract/AbstractText"))
        return work("pubmed", text(article.find("ArticleTitle")), doi, pmid, date, text(article.find("Journal/Title")), authors, abstract,
                    f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/", "article")

    def _crossref(self, query: Query) -> Found:
        doi = normalize_doi(query.q) or ""
        if DOI.fullmatch(doi):
            # Checking one DOI: its record, or "has no such record".
            data = self._json("crossref", f"{CROSSREF}/{urllib.parse.quote(doi, safe='')}", {})
            return Found([self._crossref_work(data["message"])], 1)
        params: dict[str, Any] = {"query.bibliographic": query.q, "rows": query.limit, "offset": (query.page - 1) * query.limit}
        filters = [f"from-pub-date:{query.since}"] if query.since else []
        if query.until:
            filters.append(f"until-pub-date:{query.until}")
        if filters:
            params["filter"] = ",".join(filters)
        message = self._json("crossref", CROSSREF, params)["message"]
        return Found([self._crossref_work(item) for item in message.get("items") or []], int(message.get("total-results") or 0))

    @staticmethod
    def _crossref_work(item: dict[str, Any]) -> dict[str, Any]:
        parts = [str(p).zfill(2) for p in (((item.get("issued") or {}).get("date-parts") or [[]])[0] or []) if p]
        authors = [" ".join(filter(None, (a.get("given"), a.get("family")))) or a.get("name") or "" for a in item.get("author") or []]
        abstract = re.sub(r"<[^>]+>", " ", item.get("abstract") or "")
        return work("crossref", (item.get("title") or [""])[0], item.get("DOI"), item.get("DOI"), "-".join(parts), (item.get("container-title") or [""])[0],
                    authors, abstract, item.get("URL"), item.get("type"))

    def _openreview(self, query: Query) -> Found:
        data = self._json("openreview", OPENREVIEW, {"term": query.q, "limit": query.limit, "offset": (query.page - 1) * query.limit, "source": "forum"})

        def day(ms: Any) -> str:
            return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d") if isinstance(ms, (int, float)) else ""

        works = []
        for note in data.get("notes") or []:
            content = {k: v.get("value") if isinstance(v, dict) else v for k, v in (note.get("content") or {}).items()}
            date = day(note.get("pdate") or note.get("cdate"))
            # The site has no date filter: a page can come back short of limit.
            if (query.since and date < query.since) or (query.until and date > query.until):
                continue
            authors = content.get("authors")
            authors = [str(a.get("fullname") or a.get("name") or "") if isinstance(a, dict) else str(a) for a in authors] if isinstance(authors, list) else []
            ident = note.get("forum") or note.get("id")
            works.append(work("openreview", content.get("title"), "", ident, date, content.get("venue"), authors, content.get("abstract"),
                              f"https://openreview.net/forum?id={ident}", "submission"))
        return Found(works, int(data.get("count") or 0))


FINDER = Finder()
