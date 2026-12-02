"""The four PRMA References commands, the same in every LibreOffice app.
Each app has a host module (writer, calc, impress) with a Host class that
knows its document model:

    Host(ctx, model, controller)
    citation_at_cursor() -> (handle, keys) or None
        The PRMA reference the cursor or selection is in. handle is
        whatever place_citation needs to change that reference again.
    place_citation(keys, handle, note)
        handle None: a new reference at the cursor. Otherwise changes the
        papers of that reference. note: the style is a note style.
    place_bibliography() -> bool
        Adds the bibliography, or shows the one there is. True if added.
    refresh() -> dict
        Renders every reference and the bibliography with one call to
        POST /api/cite/document. Returns PRMA's reply plus "count".
    scan_text() -> (paragraphs, clusters)
    wrap_spans(spans) -> (wrapped, skipped)
        Citations written as text, found and made references on Refresh
        (see adopt.py, which describes both).

Host methods raise core.PrmaError with a message for the user.
"""

import traceback

from . import adopt, core, ui
from .core import PrmaError, t


def host_for(ctx, model, controller):
    if model.supportsService("com.sun.star.text.TextDocument"):
        from . import writer
        return writer.Host(ctx, model, controller)
    if model.supportsService("com.sun.star.sheet.SpreadsheetDocument"):
        from . import calc
        return calc.Host(ctx, model, controller)
    if model.supportsService("com.sun.star.presentation.PresentationDocument"):
        from . import impress
        return impress.Host(ctx, model, controller)
    raise PrmaError(t("unsupported"), "unsupported")


class _Undo:
    """Everything one command changes is one step in Edit -> Undo."""

    def __init__(self, model):
        self.manager = model.getUndoManager() if hasattr(model, "getUndoManager") else None

    def __enter__(self):
        if self.manager:
            self.manager.enterUndoContext(t("title"))

    def __exit__(self, *exc):
        if self.manager:
            self.manager.leaveUndoContext()
        return False


def add_reference(ctx, host, model, parent):
    current = host.citation_at_cursor()
    default_style = core.load_settings(ctx)["style"]
    if not core.doc_style(model) and default_style:
        core.save_doc_style(model, default_style)
    style_missing = not core.doc_style(model)
    picked = ui.pick(ctx, parent, current[1] if current else [], style_missing)
    if not picked:
        return
    keys, style = picked
    with _Undo(model):
        if style:
            core.save_doc_style(model, style)
            try:
                core.save_default_style(ctx, style)
            except OSError:
                pass
        probe = core.cite_document(ctx, core.doc_style(model), [])
        host.place_citation(keys, current[0] if current else None, bool(probe.get("note")))
        host.refresh()


def bibliography(ctx, host, model):
    with _Undo(model):
        host.place_bibliography()
        host.refresh()


def refresh(ctx, host, model):
    """Wraps the citations written as text that PRMA is sure of, then renders.
    The reply says what is left to ask about (reply["asks"], see adopt.py)."""
    with _Undo(model):
        return adopt.refresh(ctx, host, model)


def ask(ctx, host, model, parent, reply):
    """Shows the citations written as text that need a paper picked, until
    each is made a reference or left as text. Returns how many were left
    unanswered."""
    if not reply.get("asks"):
        return 0

    def cite(span, keys):
        adopt.adopt_one(host, span, keys)
        return refresh(ctx, host, model).get("asks") or []

    def leave(span):
        adopt.ignore(model, span.get("text"))

    return ui.adopt_asks(ctx, parent, reply["asks"], cite, leave)


def run(ctx, frame, command):
    """Called by the protocol handler for org.paperreferencemanager.prma:<command>."""
    parent = frame.getContainerWindow() if frame else None
    try:
        controller = frame.getController()
        model = controller.getModel()
        if command == "settings":
            # Settings must open even before PRMA is reachable.
            try:
                host = host_for(ctx, model, controller)
            except PrmaError:
                host = None
            ui.settings(
                ctx, parent, model,
                lambda: refresh(ctx, host, model) if host else {"count": 0},
                lambda reply, over: ask(ctx, host, model, over, reply),
            )
            return
        host = host_for(ctx, model, controller)
        if command == "add":
            add_reference(ctx, host, model, parent)
        elif command == "bibliography":
            bibliography(ctx, host, model)
        elif command == "refresh":
            reply = refresh(ctx, host, model)
            if reply.get("adoptError"):
                ui.message(ctx, parent, reply["adoptError"])
            ask(ctx, host, model, parent, reply)
    except PrmaError as error:
        ui.message(ctx, parent, str(error))
    except Exception as error:  # a bug: show it rather than fail silently
        ui.message(ctx, parent, "%s\n\n%s" % (error, traceback.format_exc(limit=6)))
