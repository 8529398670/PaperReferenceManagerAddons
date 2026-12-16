"""Fetches a paywalled PDF with a real browser, through the person's library
proxy, for the publishers that refuse the server's own fetcher.

app/imports/fetch.py asks with urllib and a "paper-reference-manager"
User-Agent. Several publishers answer that with a browser check rather than
the paper: IEEE Xplore returns 418 "unusual traffic", Elsevier a challenge
page. A real browser carrying the same EZproxy session cookie is let through,
because it is the same subscription and the same person -- it just runs the
page's own JavaScript, which urllib cannot.

So this is the last resort in Importer._find_pdf: it opens the DOI through the
proxy in a real browser tab, reads the PDF link the page advertises, and
downloads it with fetch() from inside that page, so the request carries the
page's own origin, referer and cookies. That is the same path the PRMA browser
connector uses (itemSaver.js fetchAttachmentInPage), for the same reason: some
publishers answer the page but refuse a background request for the same URL.

What it deliberately does not do: get around a browser check. There are no
stealth patches, navigator.webdriver stays as the browser reports it, and a
CAPTCHA or sign-in is reported, never answered. A publisher that refuses an
automated browser comes back as refused, for the person to save from their own
browser with the connector.

ScienceDirect is that case today: its article page answers an automated Chrome
with Cloudflare's "Just a moment..." and does not let go of it -- checked, it
is still the interstitial after 25 seconds -- so no PDF link is ever on the
page to read. That is reported as refused and left there. IEEE Xplore, by
contrast, loads normally and hands over its stamped PDF.

Needs Playwright and a Chrome to drive:

    pip install playwright        # or requirements-browser.txt

Chrome must run headed: a headless one says "HeadlessChrome" in its
User-Agent and publishers refuse it on sight. On a server with no screen, run
the app under Xvfb (xvfb-run -a python -m app ...). With Playwright missing or
no browser to launch, available() is False and nothing here is used: imports go
on working exactly as before.

One BrowserFetcher belongs to one import job and is used from that job's
thread only, like Fetcher. The browser starts on first use (not in __init__,
which runs on the request's thread) and close() ends it.
"""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from app.imports import proxy
from app.imports.fetch import MAX_PDF_BYTES

PAGE_TIMEOUT = 60.0
SETTLE_TIMEOUT = 15.0
CHANNEL = "chrome"

# A page that is the publisher's browser check rather than the paper.
REFUSAL_TEXT = (
    "just a moment",
    "checking your browser",
    "verify you are human",
    "are you a robot",
    "unusual traffic",
    "unable to load page",
    "problem providing the content",
    "craft/challenge",
    "access denied",
)
# The proxy's own sign-in, which means the session has run out.
LOGIN_TEXT = (
    "sign in to your library",
    "library card number",
    "single sign-on",
    "enter your username and password",
)

_PDF_LINKS_JS = """() => {
    const out = [];
    const seen = new Set();
    const add = (href, via) => {
        if (!href) return;
        let url;
        try { url = new URL(href, location.href).href; } catch (e) { return; }
        if (!/^https?:/.test(url) || seen.has(url)) return;
        seen.add(url);
        out.push([url, via]);
    };

    // What Zotero's translators read too.
    for (const m of document.querySelectorAll('meta[name="citation_pdf_url"]')) {
        add(m.getAttribute('content'), 'citation_pdf_url');
    }

    const host = location.hostname;

    // IEEE Xplore keeps the article number in a page global; its stamped PDF
    // endpoint is what the Download PDF button uses.
    if (host.includes('ieee')) {
        try {
            const meta = window.xplGlobal && xplGlobal.document && xplGlobal.document.metadata;
            if (meta) {
                if (meta.pdfPath) add(meta.pdfPath, 'ieee pdfPath');
                if (meta.articleNumber) {
                    add('/stampPDF/getPDF.jsp?tp=&arnumber=' + encodeURIComponent(meta.articleNumber), 'ieee stampPDF');
                }
            }
        } catch (e) { /* the page global is not there */ }
    }

    // ScienceDirect signs its PDF URL per article; the recommended articles
    // further down carry signed links of their own, so prefer this article's.
    if (host.includes('sciencedirect')) {
        const m = location.pathname.match(/\\/pii\\/([A-Z0-9]+)/i);
        const pii = m ? m[1] : '';
        const links = Array.from(document.querySelectorAll('a[href*="pdfft"]'));
        const mine = pii ? links.find(a => (a.getAttribute('href') || '').includes(pii)) : null;
        if (mine || links[0]) add((mine || links[0]).getAttribute('href'), 'sciencedirect signed');
    }

    // Anything else that says it is a PDF.
    for (const a of document.querySelectorAll('a[href]')) {
        const href = a.getAttribute('href') || '';
        const label = (a.getAttribute('aria-label') || a.textContent || '').trim();
        if (/\\.pdf(\\?|$)|pdfft|getPDF|\\/pdf\\b/i.test(href) || /\\bpdf\\b/i.test(label.slice(0, 40))) {
            add(href, 'page link');
        }
    }
    return out;
}"""

_FETCH_JS = """async (url) => {
    try {
        const r = await fetch(url, { credentials: 'include', redirect: 'follow' });
        const buf = new Uint8Array(await r.arrayBuffer());
        let bin = '';
        const chunk = 0x8000;
        for (let i = 0; i < buf.length; i += chunk) {
            bin += String.fromCharCode.apply(null, buf.subarray(i, i + chunk));
        }
        return { ok: true, status: r.status, type: r.headers.get('content-type') || '', b64: btoa(bin) };
    } catch (e) {
        return { ok: false, error: String((e && e.message) || e) };
    }
}"""


def available() -> bool:
    """Whether Playwright is installed. Says nothing about a browser being
    there to launch: that shows up as unavailable on the first fetch."""
    try:
        import playwright.sync_api  # noqa: F401
    except Exception:  # noqa: BLE001 - any import trouble means not available
        return False
    return True


@dataclass
class Found:
    """What one attempt came back with."""

    pdf: bytes | None = None
    via: str = ""
    reason: str = ""
    login: bool = False     # the proxy wants a fresh sign-in
    refused: bool = False   # the publisher refuses an automated browser

    def __bool__(self) -> bool:
        return self.pdf is not None


def _rank(entry: tuple[str, str]) -> int:
    url = entry[0].lower()
    if "pdfft" in url or "getpdf" in url or "stamppdf" in url:
        return 0
    if url.endswith(".pdf") or ".pdf?" in url:
        return 1
    return 2


def _is_pdf(blob: bytes) -> bool:
    return blob[:1024].lstrip().startswith(b"%PDF-")


def _says(text: str, needles: tuple[str, ...]) -> str:
    low = text.lower()
    for needle in needles:
        if needle in low:
            return needle
    return ""


@dataclass
class BrowserFetcher:
    """A real browser for one import job. cookie is "name=value; ..." for the
    proxy's hosts, as Fetcher takes it."""

    cookie: str = ""
    suffix: str = ""
    channel: str = CHANNEL
    headless: bool = False
    page_timeout: float = PAGE_TIMEOUT
    max_bytes: int = MAX_PDF_BYTES
    notes: list[str] = field(default_factory=list)

    _play: Any = field(default=None, init=False, repr=False)
    _browser: Any = field(default=None, init=False, repr=False)
    _context: Any = field(default=None, init=False, repr=False)
    _dead: bool = field(default=False, init=False, repr=False)

    @property
    def usable(self) -> bool:
        """A proxy cookie to present and Playwright to drive. Without the
        cookie this would only reach the publisher's paywall."""
        return bool(self.cookie and self.suffix and not self._dead and available())

    def _cookies(self) -> list[dict[str, Any]]:
        """The cookie header as browser cookies, on the proxy's whole domain so
        every rewritten publisher host under it is covered."""
        out = []
        for pair in self.cookie.split(";"):
            pair = pair.strip()
            if not pair or "=" not in pair:
                continue
            name, _, value = pair.partition("=")
            out.append({"name": name.strip(), "value": value.strip(), "domain": "." + self.suffix,
                        "path": "/", "secure": True, "httpOnly": True, "sameSite": "Lax"})
        return out

    def _start(self) -> bool:
        """Starts the browser on first use, from the job's own thread."""
        if self._context is not None:
            return True
        if self._dead:
            return False
        try:
            from playwright.sync_api import sync_playwright
            self._play = sync_playwright().start()
            self._browser = self._play.chromium.launch(channel=self.channel, headless=self.headless)
            self._context = self._browser.new_context(locale="en-US", viewport={"width": 1400, "height": 1000})
            self._context.set_default_timeout(self.page_timeout * 1000)
            self._context.add_cookies(self._cookies())
        except Exception as error:  # noqa: BLE001 - no browser here is not an import failure
            self._note(f"no browser to fetch with: {type(error).__name__}")
            self._dead = True
            self.close()
            return False
        return True

    def _note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def pdf(self, *, doi: str = "", page_url: str = "") -> Found:
        """The paper's PDF, fetched through the proxy in a real browser."""
        if not self.usable:
            return Found(reason="no browser fetch available")
        target = page_url or (f"https://doi.org/{doi}" if doi else "")
        if not target:
            return Found(reason="nothing to open")
        if not self._start():
            return Found(reason=self.notes[-1] if self.notes else "no browser to fetch with")
        try:
            return self._visit(proxy.to_proxy(target, self.suffix))
        except Exception as error:  # noqa: BLE001 - a broken page must not end the import
            return Found(reason=f"browser fetch failed: {type(error).__name__}")

    def _visit(self, address: str) -> Found:
        page = self._context.new_page()
        try:
            page.goto(address, wait_until="domcontentloaded", timeout=self.page_timeout * 1000)
            try:
                page.wait_for_load_state("networkidle", timeout=SETTLE_TIMEOUT * 1000)
            except Exception:  # noqa: BLE001 - a page that never goes quiet is still readable
                pass

            try:
                text = page.inner_text("body", timeout=5_000)[:4000]
            except Exception:  # noqa: BLE001
                text = ""
            try:
                title = page.title() or ""
            except Exception:  # noqa: BLE001
                title = ""
            whole = f"{title}\n{text}"

            host = urlparse(page.url).hostname or ""
            if "/login" in page.url.lower() and proxy.under(host, self.suffix):
                return Found(reason="the proxy asked to sign in again", login=True)
            if _says(whole, LOGIN_TEXT) and proxy.under(host, self.suffix):
                return Found(reason="the proxy asked to sign in again", login=True)
            said = _says(whole, REFUSAL_TEXT)
            if said:
                return Found(reason=f"{host} put up a browser check ({said}): save it with the browser connector",
                             refused=True)

            links = sorted(page.evaluate(_PDF_LINKS_JS) or [], key=_rank)
            if not links:
                return Found(reason="no PDF link on the page")

            for url, via in links[:8]:
                reply = page.evaluate(_FETCH_JS, url)
                if not reply.get("ok"):
                    continue
                blob = base64.b64decode(reply.get("b64") or "")
                if len(blob) > self.max_bytes:
                    return Found(reason=f"its PDF is larger than {self.max_bytes // (1024 * 1024)} MB")
                if _is_pdf(blob):
                    return Found(pdf=blob, via=f"browser ({via})")
                if str(reply.get("type", "")).startswith("text/html"):
                    said = _says(blob[:4000].decode("utf-8", "replace"), REFUSAL_TEXT)
                    if said:
                        return Found(reason=(f"{host} refuses its PDF to an automated browser ({said}): "
                                             "save it with the browser connector"), refused=True)
            return Found(reason=f"{len(links)} PDF link(s) on the page, none gave a PDF")
        finally:
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass

    def close(self) -> None:
        for name in ("_context", "_browser", "_play"):
            thing = getattr(self, name, None)
            if thing is None:
                continue
            try:
                thing.stop() if name == "_play" else thing.close()
            except Exception:  # noqa: BLE001 - shutting down is best effort
                pass
            setattr(self, name, None)
