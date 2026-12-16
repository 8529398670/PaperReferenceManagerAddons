"""Each instance's own services: its Zotero library and users' libraries, its
lists, each paper's derived content and the queues that fill it, the review
screener, saved searches, the crawl, summaries, the Sheets mirror and the
imports. A World is one instance's set; Worlds holds one per instance.

Before instances there was one of each for the whole server, built in
app/main.py over the one database. Now every instance is a closed world
(spec 14-instances.md): a World reads and writes only its own instance's
database, and its files live under that instance's directory:

    <app dir>/instances/<iid>/papers   the content queue (content.db, which the
                                       figures / OCR worker shares), each
                                       paper's results, crawl, enrich, imports
    <app dir>/instances/<iid>/cache    the search indexes, users' libraries,
                                       the PDFs fetched from a remote library

Both are derived data, so they sit beside the instance's storage/, not in
it: backups and instance exports leave them out, as they left out the old
<app dir>/papers and <app dir>/cache. app/instance_files.py says where they
are, and moves those two into the instance the old database became, once.

A request reaches its World through of(request): the World of the database
its credential is bound to (get_store). Control (the owner's own screens)
has no World. Jobs run once per active instance (Worlds.each).
"""
from __future__ import annotations

import asyncio
import threading
from typing import Any, Callable

from starlette.concurrency import run_in_threadpool

from app.core import db, housekeeping, instances
from app.boards.service import BoardService
from app.boards.sheetsync import SheetSync
from app.content.enrich import Enricher
from app.content.figures import Figures
from app.content.screens import Screens, memberships
from app.content.service import ContentService
from app.extras.crawl import Crawler
from app.extras.searches import SavedSearches
from app.extras.summaries import Summaries
from app.imports.jobs import Imports
from app.imports.keepalive import INTERVAL_SECONDS as PROXY_KEEPALIVE_SECONDS, KeepAlive
# Registers what of a person's data a copy or a mirror takes (their own
# library) and what it leaves, shared, behind.
from app.library import copying as _copying  # noqa: F401
from app.library.registry import LibraryRegistry
from app.library.scratch import Scratch, is_scratch
from app.library.service import LibraryService
from app.mendeley.service import MendeleyService
from app.review.missing import MissingReview
from app.review.service import ReviewService
from app.review.view import ReviewView
from app.instance_files import instance_config

# How often worlds are started for instances made since, and stopped for
# instances archived, purged or taken offline since.
RECONCILE_SECONDS = 30


class World:
    """One instance's services, over its database (store) and its directory."""

    def __init__(self, settings: Any, store: db.Store) -> None:
        self.store = store
        self.scope = store.scope
        cfg = instance_config(settings.boot(), store.dir)
        self.cfg = cfg
        self.started = False
        self.closed = False
        # Per-instance in-memory state the routes keep (ingest aliases,
        # library import jobs): see app/library/merge.py aliases_on and
        # app/routes/library_transfer.py.
        self.ingest_aliases: Any = None
        self.library_imports: dict[str, Any] = {}

        # The Zotero library and the lists built from it. See app/library/ and
        # app/boards/.
        library = LibraryService(cfg, store=store)
        # And every user's own library (the Account screen): a request reads its
        # user's. The content queue reads them all at once (libraries.union).
        libraries = LibraryRegistry(cfg, settings, store, library)
        # Connected Mendeley accounts, synced into their users' libraries every
        # hour; their files are downloaded when first opened. See app/mendeley/.
        # Their tokens are sealed under this instance's root key.
        mendeley = MendeleyService(store, settings, libraries, store.root)
        mendeley.register()
        # Scratch lists' papers: worked out in full, in nobody's library until
        # someone imports them. See app/library/scratch.py.
        scratch = Scratch(cfg, store, libraries.root / "scratch")
        libraries.scratch = scratch
        scratch.in_a_library = libraries.in_a_library
        boards = BoardService(store, library.catalogue)
        boards.scratch = scratch
        # Each paper's derived content, queued and filled one paper at a time.
        # See app/content/.
        content = ContentService(
            cfg.library.content_dir, cfg.library.index_path, libraries.union, store,
            cfg.config_file.parent / "modalities.yaml", lambda: settings.get().library,
        )

        def after_sync() -> None:
            content.dirty = True
            boards.library_stale()
            # Papers just saved to Zotero join the lists that asked for them.
            try:
                boards.auto_add()
            except Exception as error:  # noqa: BLE001 -- the sync itself already landed
                print(f"[lists] auto-add failed: {error!r}", flush=True)

        library.after_sync = after_sync
        libraries.after_sync = lambda: setattr(content, "dirty", True)
        scratch.content = content
        scratch.service.after_sync = lambda: setattr(content, "dirty", True)
        scratch.catalogue.text_fallback = content.ocr_text

        # Papers just saved to a user's own library join the lists that asked for
        # them too (the Zotero plugin sends to the sender's own library).
        def user_synced(service: LibraryService) -> None:
            boards.library_stale()
            boards.auto_add(service.catalogue)

        libraries.on_user_sync = user_synced
        boards.content = content
        # The scanned PDFs' text, from the worker's OCR, searched like Zotero's.
        library.catalogue.text_fallback = content.ocr_text
        libraries.text_fallback = content.ocr_text
        # The Figures screen (picks, matches, thumbnails) and the Code / Datasets
        # screens with the GitHub / OSF / archive enrichment behind them.
        figures = Figures(content, store, cfg.config_file.parent / "method-images.txt")
        content.on_figures = figures.forget
        enricher = Enricher(cfg.library.content_dir / "_enrich", lambda: (settings.get().enrich.github_token, settings.get().enrich.osf_token))
        screens = Screens(content, figures, enricher, store)
        # The review screener: papers on a list or with a picked figure, screened
        # as the content queue reaches them. See app/review/.
        review = ReviewService(store, cfg.config_file.parent / "review.yaml", content.files)
        review.candidates_fn = lambda: set(memberships(store)) | set(figures.picks_per_paper())
        content.review = review
        # The Review screen: the candidates as rows, and the missing pool screened
        # on its abstracts in a lane of its own.
        review_view = ReviewView(review, content, figures, store)
        review_missing = MissingReview(review, content.pool)

        def candidates_changed() -> None:
            review.candidates_changed()
            content.dirty = True

        boards.on_changed = candidates_changed
        figures.on_picks = candidates_changed
        screens.publish = libraries.publish
        review_missing.publish = libraries.publish

        def publish(name: str, data: dict) -> None:
            libraries.publish(name, data)
            screens.heard(name, data)
            # A paper's content moved on: the Library list shows its Code, Datasets and badges.
            boards.library_stale()

        content.publish = publish
        # Phase 7: saved searches, the citation-graph crawl, LLM summaries and the
        # Google Sheets mirror. See app/extras/ and app/boards/sheetsync.py.
        searches = SavedSearches(store, library.catalogue, lambda: content.pool, content.skipped)
        crawler = Crawler(cfg.library.content_dir / "_crawl", content, library.catalogue, searches,
                          lambda: settings.get().library.openalex_api_key, library.publish)
        summaries = Summaries(store, library.catalogue, content, cfg.config_file.parent / "llm-prompts",
                              cfg.config_file.parent / "rollup-extra-columns.yaml", lambda: settings.get().llm, library.publish)
        sheets = SheetSync(boards, lambda: settings.get().google_sheets)
        # The Import screen's URLs and PDFs (app/imports/), staged beside the
        # content cache and swept of anything left half-sent.
        imports = Imports(cfg.library.content_dir / "_import")
        imports.sweep()
        # Scratch lists' imports: one job per person and list.
        scratch_imports = Imports(cfg.library.content_dir / "_scratch_import")
        scratch.busy = scratch_imports.running

        def sweep_scratch() -> None:
            try:
                scratch.sweep()
            except Exception as error:  # noqa: BLE001 -- the list change itself already landed
                print(f"[scratch] sweep failed: {error!r}", flush=True)

        def scratch_heard(data: dict) -> None:
            # A scratch list changed (or went): papers no scratch list holds go.
            record = store.get(db.BUCKET_BOARDS, data.get("slug") or "")
            if record is None or is_scratch(record):
                threading.Thread(target=sweep_scratch, name="scratch-sweep", daemon=True).start()

        boards.listeners.append(scratch_heard)
        boards.listeners.append(sheets.heard)

        self.settings = settings
        self.library = library
        self.libraries = libraries
        self.mendeley = mendeley
        self.scratch = scratch
        self.boards = boards
        self.content = content
        self.figures = figures
        self.screens = screens
        self.review = review
        self.review_view = review_view
        self.review_missing = review_missing
        self.searches = searches
        self.crawler = crawler
        self.summaries = summaries
        self.sheets = sheets
        self.imports = imports
        self.scratch_imports = scratch_imports
        # Saved library proxy cookies, kept from going idle.
        self.proxy_keepalive = KeepAlive(store, lambda: settings.get().library.proxy_url)

    # -- jobs -------------------------------------------------------------------

    def scratch_job(self) -> tuple[str, str]:
        gone = self.scratch.sweep()
        return (f"discarded {len(gone)} scratch paper(s)" if gone else ""), ""

    # -- running ----------------------------------------------------------------

    def start(self) -> None:
        """Start the watchers, lanes and threads. Runs on the event loop."""
        if self.started or self.closed:
            return
        self.started = True
        self.library.start(self.settings)
        self.libraries.start()
        self.scratch.start(self.settings)
        self.content.start()
        self.screens.start()
        self.review_missing.start()
        self.boards.start()
        self.summaries.start()
        self.sheets.start()

    def close_streams(self) -> None:
        self.library.hub.close()
        self.boards.hub.close()

    async def stop(self) -> None:
        await self.library.stop()
        await self.libraries.stop()
        await self.scratch.stop()
        await self.content.stop()
        await self.screens.stop()
        await self.review_missing.stop()
        self.boards.stop()
        self.crawler.stop()
        await run_in_threadpool(self.imports.close)
        await run_in_threadpool(self.scratch_imports.close)
        await run_in_threadpool(self.summaries.stop)
        await run_in_threadpool(self.sheets.stop)

    def close(self) -> None:
        """Let go of the files. Once only."""
        if self.closed:
            return
        self.closed = True
        self.mendeley.unregister()
        self.library.close()
        self.libraries.close()
        self.scratch.close()
        self.content.close()


class Worlds:
    """One World per instance, made when first wanted: by a request bound to
    that instance, by a job, or at start for every active instance."""

    def __init__(self, manager: instances.Manager, settings: Any) -> None:
        self.manager = manager
        self.settings = settings
        self._lock = threading.RLock()
        self._worlds: dict[str, World] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._reconciler: asyncio.Task[None] | None = None
        self._closed = False

    def get(self, store: db.Store) -> World:
        """The World over store, an instance's database. Control has none."""
        scope = store.scope
        if scope == instances.CONTROL_SCOPE:
            raise ValueError("control.db has no papers, libraries or lists")
        with self._lock:
            if self._closed:
                raise RuntimeError("the server is stopping")
            world = self._worlds.get(scope)
            if world is None:
                world = World(self.settings, store)
                self._worlds[scope] = world
                self._start_soon(world)
            return world

    def _start_soon(self, world: World) -> None:
        """Start a new World on the event loop, once the server runs. Before
        that (and in tests without a lifespan) it serves requests unstarted,
        as the services did before."""
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            world.start()
        else:
            loop.call_soon_threadsafe(world.start)

    def held(self) -> list[World]:
        with self._lock:
            return list(self._worlds.values())

    # -- the server's life --------------------------------------------------------

    async def start(self) -> None:
        """Start a World for every active instance, and keep the set in step
        with the registry from then on."""
        self._loop = asyncio.get_running_loop()
        await run_in_threadpool(self._open_active)
        for world in self.held():
            world.start()
        self._reconciler = asyncio.create_task(self._reconcile_loop())

    def _open_active(self) -> None:
        failures = self.manager.each(lambda instance, store: self.get(store))
        for iid, error in failures.items():
            print(f"[worlds] instance {iid}: {error!r}", flush=True)

    async def _reconcile_loop(self) -> None:
        while True:
            await asyncio.sleep(RECONCILE_SECONDS)
            try:
                await self.reconcile()
            except Exception as error:  # noqa: BLE001 -- a bad pass must never take the server down
                print(f"[worlds] reconcile failed: {error!r}", flush=True)

    async def reconcile(self) -> None:
        """Stop the Worlds of instances no longer active (archived, purged, or
        offline for a restore), and start one for each active instance that
        has none yet."""
        await run_in_threadpool(self.manager.reload)
        active = {row.iid for row in self.manager.active()}
        with self._lock:
            gone = [scope for scope in self._worlds if scope and scope not in active]
            leaving = [self._worlds.pop(scope) for scope in gone]
        for world in leaving:
            await world.stop()
            await run_in_threadpool(world.close)
        await run_in_threadpool(self._open_active)

    def close_streams(self) -> None:
        for world in self.held():
            world.close_streams()

    async def stop(self) -> None:
        if self._reconciler is not None:
            self._reconciler.cancel()
            self._reconciler = None
        for world in self.held():
            await world.stop()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            worlds, self._worlds = list(self._worlds.values()), {}
        for world in worlds:
            world.close()

    # -- jobs ---------------------------------------------------------------------

    def each(self, job: Callable[[World], tuple[str, str]]) -> Callable[[], tuple[str, str]]:
        """A job run once for each active instance, with its World (spec
        INST-9). One instance failing is reported and the rest still run.
        Control has no World, so it is not visited."""

        def run() -> tuple[str, str]:
            notes: list[str] = []
            errors: dict[str, str] = {}

            def visit(instance: instances.Instance, store: db.Store) -> None:
                note, error = job(self.get(store))
                notes.append(note)
                if error:
                    errors[instance.iid] = error

            for iid, failure in self.manager.each(visit).items():
                errors[iid] = str(failure) or type(failure).__name__
            note = notes[0] if len(notes) == 1 else f"ran in {len(notes)} instances"
            return note, "; ".join(f"{iid}: {errors[iid]}" for iid in sorted(errors))

        return run

    def register_jobs(self, registry: Any) -> None:
        registry.register("library-sync", housekeeping.HOUR_SECONDS, self.each(lambda world: world.library.sync_job()))
        registry.register("mendeley-sync", housekeeping.HOUR_SECONDS, self.each(lambda world: world.mendeley.job()))
        registry.register("lists-purge", housekeeping.HOUR_SECONDS, self.each(lambda world: world.boards.purge_job()))
        registry.register("scratch-sweep", housekeeping.HOUR_SECONDS, self.each(lambda world: world.scratch_job()))
        registry.register("proxy-keepalive", PROXY_KEEPALIVE_SECONDS, self.each(lambda world: world.proxy_keepalive.job()))


def of(request: Any) -> World:
    """The World of the instance this request is bound to. Control has none:
    a control credential gets the 404 an unknown route gets."""
    from app.routes.helpers import Refused, get_store

    store = get_store(request)
    if store.scope == instances.CONTROL_SCOPE:
        raise Refused(404, "not found")
    return request.app.state.worlds.get(store)
