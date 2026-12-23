"""PRMA References' dialogs in LibreOffice: messages, the Add/Edit Reference
picker and Style & Settings. They are built in code from LibreOffice's own
dialog controls, so they follow the user's theme and need no extra files.

Searching PRMA runs on a worker thread; its results come back to the dialog
through com.sun.star.awt.AsyncCallback, which runs them on LibreOffice's
main thread, so the dialog never freezes while PRMA answers.
"""

import threading

import uno
import unohelper
from com.sun.star.awt import XActionListener, XCallback, XItemListener, XTextListener

from . import adopt, core
from .core import PrmaError, t

UI = {
    "ok": "OK",
    "cancel": "Cancel",
    "close": "Close",
    "picker_add": "Add reference",
    "picker_edit": "Edit reference",
    "style_step": "Reference style for this document",
    "style_none": "Choose a style…",
    "search_in": "Search in",
    "whole_library": "Whole library",
    "list_count": "{name} ({count})",
    "scratch_count": "Scratch: {name} ({count})",
    "no_results_list": "No papers match on this list.",
    "search": "Search your library (title, author or DOI)",
    "recent": "Added most recently",
    "results": "Results",
    "loading": "Loading…",
    "no_results": "Nothing found.",
    "add_paper": "Add paper",
    "hint": "Double-click a paper to add it. Several papers make one reference.",
    "chosen": "Papers in this reference",
    "remove": "Remove",
    "insert": "Insert",
    "update": "Update",
    "settings": "PRMA References — Style & Settings",
    "server": "Your PRMA address",
    "key": "API key (make one in PRMA under Account → API keys)",
    "key_saved": "A key is saved. Leave this empty to keep it.",
    "key_none": "No key saved yet.",
    "saved_state": "Saved on this computer: {server}, with the API key ending …{tail}.",
    "nothing_saved": "Nothing saved on this computer yet. Type the address, paste an API key and press Save.",
    "default_style": "{title} (your default)",
    "save": "Save",
    "test": "Test connection",
    "connected": "Connected to PRMA.",
    "this_doc": "This document",
    "style": "Reference style",
    "apply_style": "Use this style",
    "refresh": "Refresh references",
    "refreshed": "References refreshed: {count}.",
    "missing": "Could not cite: {keys}. They are not in your library, or have no author.",
    "no_doc_style": "(no style chosen yet)",
    "adopted": "Made {adopted} citations written as text into references.",
    "adopt_heading": "Pasted citations to check",
    "adopt_help": "Citations written as plain text, pasted or copied without their reference. Pick the paper each one cites, or leave it as text.",
    "adopt_part": "Which paper each part of the citation names (click a part, then a paper)",
    "adopt_unchosen": "(choose a paper)",
    "adopt_papers": "Papers it may be",
    "adopt_search": "Search your library for another paper (title, author or DOI)",
    "adopt_cite": "Make it a reference",
    "adopt_leave": "Leave as text",
    "asks_left": "{count} citations written as text still need a paper picked.",
}


# What the key field shows while a key is saved: never the key itself.
KEY_MASK = "\u2022" * 8


# -- small helpers -------------------------------------------------------------


def _smgr(ctx):
    return ctx.ServiceManager


def _toolkit(ctx):
    return _smgr(ctx).createInstanceWithContext("com.sun.star.awt.Toolkit", ctx)


def message(ctx, parent, text, error=True):
    """A plain message box over the document window."""
    kind = uno.Enum("com.sun.star.awt.MessageBoxType", "ERRORBOX" if error else "INFOBOX")
    buttons = uno.getConstantByName("com.sun.star.awt.MessageBoxButtons.BUTTONS_OK")
    box = _toolkit(ctx).createMessageBox(parent, kind, buttons, t("title"), str(text))
    box.execute()
    box.dispose()


class _Dialog:
    """A dialog model plus helpers to lay controls out in dialog units."""

    def __init__(self, ctx, title, width, height):
        self.ctx = ctx
        smgr = _smgr(ctx)
        self.model = smgr.createInstanceWithContext("com.sun.star.awt.UnoControlDialogModel", ctx)
        self.model.Width = width
        self.model.Height = height
        self.model.Title = title
        self.dialog = smgr.createInstanceWithContext("com.sun.star.awt.UnoControlDialog", ctx)
        self.dialog.setModel(self.model)

    def add(self, kind, name, x, y, w, h, **props):
        control = self.model.createInstance("com.sun.star.awt.UnoControl%sModel" % kind)
        control.PositionX, control.PositionY, control.Width, control.Height = x, y, w, h
        control.Name = name
        for key, value in props.items():
            setattr(control, key, value)
        self.model.insertByName(name, control)
        return control

    def get(self, name):
        return self.dialog.getControl(name)

    def set_items(self, name, items, selected=None):
        """Fills a list through its model, which works before the dialog is
        shown as well as after (the control's own addItems does not)."""
        model = self.model.getByName(name)
        model.StringItemList = tuple(items)
        model.SelectedItems = (selected,) if selected is not None and 0 <= selected < len(items) else ()

    def run(self, parent):
        self.dialog.createPeer(_toolkit(self.ctx), parent)
        try:
            return self.dialog.execute()
        finally:
            self.dialog.dispose()

    def end(self, result):
        self.dialog.endDialog(result)


class _Listener(unohelper.Base, XActionListener, XItemListener, XTextListener):
    def __init__(self, on_action=None, on_item=None, on_text=None):
        self.on_action, self.on_item, self.on_text = on_action, on_item, on_text

    def actionPerformed(self, event):
        if self.on_action:
            self.on_action(event)

    def itemStateChanged(self, event):
        if self.on_item:
            self.on_item(event)

    def textChanged(self, event):
        if self.on_text:
            self.on_text(event)

    def disposing(self, event):
        pass


class _Callback(unohelper.Base, XCallback):
    def __init__(self, fn):
        self.fn = fn

    def notify(self, data):
        self.fn()


def _on_main_thread(ctx, fn):
    caller = _smgr(ctx).createInstanceWithContext("com.sun.star.awt.AsyncCallback", ctx)
    caller.addCallback(_Callback(fn), None)


# -- the picker ----------------------------------------------------------------


class Picker:
    """Add/Edit Reference. Returns (keys, style) from run(), style being None
    unless the document had none and one was chosen here; None if cancelled."""

    W = 300

    def __init__(self, ctx, keys, need_style):
        self.ctx = ctx
        self.chosen = list(keys)
        self.editing = bool(keys)
        self.need_style = need_style
        self.known = {}
        self.shown = []
        self.ticket = 0
        self.timer = None
        self.closed = False
        self.style_ids = []
        self.list_ids = [""]
        # The list searched, "" for the whole library: the last one used.
        self.list = core.load_settings(ctx)["list"]
        self.result = None

    def build(self):
        w = self.W
        top = 40 if self.need_style else 0
        d = self.d = _Dialog(self.ctx, UI["picker_edit" if self.editing else "picker_add"], w, 284 + top)
        if self.need_style:
            d.add("FixedText", "style_label", 6, 6, w - 12, 10, Label=UI["style_step"])
            d.add("ListBox", "style", 6, 18, w - 12, 14, Dropdown=True, LineCount=15)
        # Off until PRMA has said which lists there are (load_lists).
        d.add("FixedText", "lists_label", 6, 6 + top, w - 12, 10, Label=UI["search_in"])
        d.add("ListBox", "lists", 6, 18 + top, w - 12, 14, Dropdown=True, LineCount=15, Enabled=False)
        d.set_items("lists", [UI["whole_library"]], 0)
        top += 28
        d.add("FixedText", "search_label", 6, 6 + top, w - 12, 10, Label=UI["search"])
        d.add("Edit", "search", 6, 18 + top, w - 12, 14)
        d.add("FixedText", "list_label", 6, 37 + top, w - 12, 10, Label=UI["loading"])
        d.add("ListBox", "papers", 6, 49 + top, w - 12, 104, MultiSelection=True)
        d.add("Button", "add", 6, 157 + top, 60, 14, Label=UI["add_paper"])
        d.add("FixedText", "hint", 72, 159 + top, w - 78, 10, Label=UI["hint"])
        d.add("FixedText", "chosen_label", 6, 178 + top, w - 12, 10, Label=UI["chosen"])
        d.add("ListBox", "chosen", 6, 190 + top, w - 80, 42)
        d.add("Button", "remove", w - 68, 190 + top, 62, 14, Label=UI["remove"])
        d.add("Button", "insert", w - 136, 238 + top, 62, 14, Label=UI["update" if self.editing else "insert"], DefaultButton=True)
        d.add("Button", "cancel", w - 68, 238 + top, 62, 14, Label=UI["cancel"])

        d.get("search").addTextListener(_Listener(on_text=lambda e: self.typed()))
        d.get("lists").addItemListener(_Listener(on_item=lambda e: self.list_picked()))
        d.get("papers").addActionListener(_Listener(on_action=lambda e: self.add_selected()))
        d.get("add").addActionListener(_Listener(on_action=lambda e: self.add_selected()))
        d.get("remove").addActionListener(_Listener(on_action=lambda e: self.remove_selected()))
        d.get("insert").addActionListener(_Listener(on_action=lambda e: self.submit()))
        d.get("cancel").addActionListener(_Listener(on_action=lambda e: d.end(0)))
        if self.need_style:
            d.get("style").addItemListener(_Listener(on_item=lambda e: self.draw_chosen()))

    def run(self, parent):
        self.build()
        if self.need_style:
            self.load_styles()
        self.load_chosen()
        self.draw_chosen()
        self.start_lists()
        self.d.get("search").setFocus()
        try:
            self.d.run(parent)
        finally:
            self.closed = True
            if self.timer:
                self.timer.cancel()
        return self.result

    # -- the lists --

    def load_styles(self):
        try:
            found, default = core.styles(self.ctx)
        except PrmaError:
            found, default = [], ""
        self.style_ids = [""] + [sid for sid, _ in found]
        titles = [UI["style_none"]] + [title for _, title in found]
        self.d.set_items("style", titles, self.style_ids.index(default) if default in self.style_ids else 0)

    def start_lists(self):
        """Asks for the lists on a worker thread. The first search goes out
        now, unless a list is to be searched: then once it is known to exist."""
        saved = self.list
        if not saved:
            self.load("")

        def work():
            try:
                lists = core.search_lists(self.ctx)
            except PrmaError:
                # Too old to search a list, or not reached: the search says so.
                lists = []
            _on_main_thread(self.ctx, lambda: self.draw_lists(lists, bool(saved)))

        threading.Thread(target=work, daemon=True).start()

    def draw_lists(self, lists, search):
        if self.closed:
            return
        self.list_ids = [""] + [slug for slug, _, _, _ in lists]
        names = [UI["scratch_count" if kind == "scratch" else "list_count"].format(name=name, count=count) for _, name, kind, count in lists]
        if self.list not in self.list_ids:
            self.list = ""
        self.d.set_items("lists", [UI["whole_library"]] + names, self.list_ids.index(self.list))
        self.d.model.getByName("lists").Enabled = bool(lists)
        if search:
            self.load(self.d.get("search").getText().strip())

    def list_picked(self):
        pos = self.d.get("lists").getSelectedItemPos()
        slug = self.list_ids[pos] if 0 <= pos < len(self.list_ids) else ""
        if slug == self.list:
            return
        self.list = slug
        try:
            core.save_search_list(self.ctx, slug)
        except OSError:
            pass  # Not remembered; this search still uses it.
        if self.timer:
            self.timer.cancel()
        self.load(self.d.get("search").getText().strip())

    def chosen_style(self):
        if not self.need_style:
            return None
        pos = self.d.get("style").getSelectedItemPos()
        return self.style_ids[pos] if 0 <= pos < len(self.style_ids) else ""

    def load_chosen(self):
        for key in self.chosen:
            try:
                self.known[key] = core.paper(self.ctx, key)
            except PrmaError:
                self.known[key] = {"key": key, "title": key}

    def label(self, key):
        paper = self.known.get(key) or {"key": key, "title": key}
        who = core.paper_who(paper)
        title = str(paper.get("title") or key)
        if len(title) > 70:
            title = title[:69] + "…"
        return (who + ": " if who else "") + title

    def draw_chosen(self):
        self.d.set_items("chosen", [self.label(k) for k in self.chosen])
        self.d.get("insert").setEnable(self.ready())

    def ready(self):
        if self.need_style and not self.chosen_style():
            return False
        return bool(self.chosen) or bool(self.d.get("papers").getSelectedItemsPos())

    def draw_papers(self, papers, label):
        self.shown = papers
        for p in papers:
            self.known[core.paper_id(p)] = p
        self.d.get("list_label").getModel().Label = label if papers else UI["no_results_list" if self.list else "no_results"]
        marks = ["✓ " if core.paper_id(p) in self.chosen else "" for p in papers]
        self.d.set_items("papers", [m + core.paper_line(p) for m, p in zip(marks, papers)])

    # -- searching, off the main thread --

    def typed(self):
        if self.timer:
            self.timer.cancel()
        query = self.d.get("search").getText().strip()
        self.timer = threading.Timer(0.3, self.load, [query])
        self.timer.daemon = True
        self.timer.start()

    def load(self, query):
        self.ticket += 1
        ticket, on = self.ticket, self.list
        _on_main_thread(self.ctx, lambda: self._label_if(ticket, UI["loading"]))

        def work():
            try:
                papers = core.search_papers(self.ctx, query, on) if query else core.recent_papers(self.ctx, on)
                outcome = (papers, UI["results" if query else "recent"])
            except PrmaError as error:
                outcome = (None, str(error))
            _on_main_thread(self.ctx, lambda: self._show(ticket, outcome))

        threading.Thread(target=work, daemon=True).start()

    def _label_if(self, ticket, label):
        if not self.closed and ticket == self.ticket:
            self.d.get("list_label").getModel().Label = label

    def _show(self, ticket, outcome):
        if self.closed or ticket != self.ticket:
            return
        papers, label = outcome
        if papers is None:
            self.draw_papers([], label)
            self.d.get("list_label").getModel().Label = label
        else:
            self.draw_papers(papers, label)
        self.d.get("insert").setEnable(self.ready())

    # -- choosing --

    def add_selected(self):
        for pos in self.d.get("papers").getSelectedItemsPos():
            if 0 <= pos < len(self.shown):
                key = core.paper_id(self.shown[pos])
                if key and key not in self.chosen:
                    self.chosen.append(key)
        self.draw_papers(self.shown, self.d.get("list_label").getModel().Label)
        self.draw_chosen()
        self.d.get("search").setFocus()

    def remove_selected(self):
        pos = self.d.get("chosen").getSelectedItemPos()
        if 0 <= pos < len(self.chosen):
            del self.chosen[pos]
        self.draw_papers(self.shown, self.d.get("list_label").getModel().Label)
        self.draw_chosen()

    def submit(self):
        if not self.chosen:
            self.add_selected()
        if not self.ready() or not self.chosen:
            return
        keys = core.good_keys(self.chosen)
        if keys:
            self.result = (keys, self.chosen_style())
        self.d.end(1)


def pick(ctx, parent, keys, need_style):
    return Picker(ctx, keys, need_style).run(parent)


# -- citations written as text -----------------------------------------------------


class _Search:
    """Library searches off the main thread, one after the last typed: the
    Picker's way (a pause after typing, a worker thread, the answer handed back
    on LibreOffice's main thread), kept for the pasted-citations dialog.
    show(papers, message) is called with papers None when the search failed."""

    def __init__(self, ctx, show):
        self.ctx = ctx
        self.show = show
        self.ticket = 0
        self.timer = None
        self.closed = False

    def typed(self, query):
        if self.timer:
            self.timer.cancel()
        self.ticket += 1
        ticket = self.ticket
        if not query:
            self.show([], "")
            return
        self.timer = threading.Timer(0.3, self.run, [query, ticket])
        self.timer.daemon = True
        self.timer.start()

    def run(self, query, ticket):
        def work():
            try:
                outcome = (core.search_papers(self.ctx, query), "")
            except PrmaError as error:
                outcome = (None, str(error))
            _on_main_thread(self.ctx, lambda: self._done(ticket, outcome))

        threading.Thread(target=work, daemon=True).start()

    def _done(self, ticket, outcome):
        if not self.closed and ticket == self.ticket:
            self.show(*outcome)

    def close(self):
        self.closed = True
        if self.timer:
            self.timer.cancel()


class AdoptAsks:
    """Citations written as text that PRMA could not turn into references on
    its own. One list of them; for the one selected, a list of its parts (a
    citation can name several papers), the papers each part may be and a search
    box, then Make it a reference or Leave as text.

    cite(span, keys) makes the span a reference, refreshes, and returns the
    asks that are left (it raises PrmaError); leave(span) remembers to leave it.
    run() returns how many are still unanswered."""

    W = 330

    def __init__(self, ctx, asks, cite, leave):
        self.ctx = ctx
        self.asks = list(asks)
        self.cite = cite
        self.leave = leave
        self.chosen = []  # per ask, per part: the paper's id, or ""
        self.known = {}   # paper id -> paper
        self.current = -1
        self.part = 0
        self.shown = []   # the papers listed now
        self.found = None  # the last search's papers, or None when not searching
        self.busy = False  # a list is being filled by the code, not picked from
        self.search = _Search(ctx, self.searched)

    def build(self):
        w = self.W
        d = self.d = _Dialog(self.ctx, UI["adopt_heading"], w, 288)
        d.add("FixedText", "help", 6, 6, w - 12, 22, Label=UI["adopt_help"], MultiLine=True)
        d.add("ListBox", "spans", 6, 30, w - 12, 50)
        d.add("FixedText", "reason", 6, 83, w - 12, 20, MultiLine=True)
        d.add("FixedText", "parts_label", 6, 105, w - 12, 10, Label=UI["adopt_part"])
        d.add("ListBox", "parts", 6, 117, w - 12, 34)
        d.add("FixedText", "papers_label", 6, 155, w - 12, 10, Label=UI["adopt_papers"])
        d.add("ListBox", "papers", 6, 167, w - 12, 62)
        d.add("FixedText", "search_label", 6, 232, w - 12, 10, Label=UI["adopt_search"])
        d.add("Edit", "search", 6, 244, w - 12, 12)
        d.add("Button", "cite", 6, 262, 84, 14, Label=UI["adopt_cite"], DefaultButton=True)
        d.add("Button", "leave", 94, 262, 70, 14, Label=UI["adopt_leave"])
        d.add("Button", "close", w - 68, 262, 62, 14, Label=UI["close"])
        d.add("FixedText", "status", 6, 278, w - 12, 10)
        d.get("spans").addItemListener(_Listener(on_item=lambda e: self.span_picked()))
        d.get("parts").addItemListener(_Listener(on_item=lambda e: self.part_picked()))
        d.get("papers").addItemListener(_Listener(on_item=lambda e: self.paper_picked()))
        d.get("search").addTextListener(_Listener(on_text=lambda e: self.typed()))
        d.get("cite").addActionListener(_Listener(on_action=lambda e: self.do_cite()))
        d.get("leave").addActionListener(_Listener(on_action=lambda e: self.do_leave()))
        d.get("close").addActionListener(_Listener(on_action=lambda e: d.end(0)))

    def run(self, parent):
        self.build()
        self.load(self.asks)
        try:
            self.d.run(parent)
        finally:
            self.search.close()
        return len(self.asks)

    # -- the lists --

    def load(self, asks):
        self.asks = list(asks)
        self.chosen = []
        for span in self.asks:
            row = []
            for item in span.get("items") or []:
                candidates = [c for c in item.get("candidates") or [] if c.get("title")]
                for paper in candidates:
                    self.known[core.paper_id(paper)] = paper
                # One paper that fits is already the answer.
                row.append(core.paper_id(candidates[0]) if len(item.get("candidates") or []) == 1 and candidates else "")
            self.chosen.append(row)
        self.current = 0 if self.asks else -1
        self.draw_spans()
        if not self.asks:
            self.d.end(1)

    def label(self, span):
        text = str(span.get("text") or "")
        if len(text) > 60:
            text = text[:59] + "…"
        return "\u201c%s\u201d  %s" % (text, adopt.reason_text(span))

    def fill(self, name, items, selected):
        self.busy = True
        try:
            self.d.set_items(name, items, selected)
        finally:
            self.busy = False

    def draw_spans(self):
        self.fill("spans", [self.label(s) for s in self.asks], self.current if self.current >= 0 else None)
        self.part = 0
        self.draw_current()

    def draw_current(self):
        span = self.asks[self.current] if 0 <= self.current < len(self.asks) else None
        stuck = bool(span and span.get("stuck"))
        self.d.get("reason").getModel().Label = adopt.reason_text(span) if span else ""
        for name in ("parts", "papers", "search"):
            self.d.get(name).setEnable(bool(span) and not stuck)
        self.d.get("leave").setEnable(bool(span))
        self.d.get("search").setText("")
        self.found = None
        self.draw_parts()
        self.draw_papers()

    def part_label(self, span, index):
        item = span["items"][index]
        paper = self.known.get(self.chosen[self.current][index])
        answer = core.paper_line(paper) if paper else UI["adopt_unchosen"]
        if len(answer) > 80:
            answer = answer[:79] + "…"
        return "%s  \u2192  %s" % (item.get("text", ""), answer)

    def draw_parts(self):
        span = self.asks[self.current] if 0 <= self.current < len(self.asks) else None
        items = [self.part_label(span, i) for i in range(len(span.get("items") or []))] if span else []
        self.part = min(self.part, max(len(items) - 1, 0))
        self.fill("parts", items, self.part if items else None)
        self.d.get("cite").setEnable(bool(span) and not span.get("stuck") and bool(self.chosen[self.current]) and all(self.chosen[self.current]))

    def draw_papers(self):
        """The papers this part may be, or the search's results when searching."""
        span = self.asks[self.current] if 0 <= self.current < len(self.asks) else None
        papers = []
        if self.found is not None:
            papers = self.found
        elif span and span.get("items") and not span.get("stuck"):
            papers = [c for c in span["items"][self.part].get("candidates") or [] if c.get("title")]
        self.shown = papers
        mine = self.chosen[self.current][self.part] if span and self.chosen[self.current] else ""
        marks = ["\u2713 " if mine and core.paper_id(p) == mine else "" for p in papers]
        self.fill("papers", [m + core.paper_line(p) for m, p in zip(marks, papers)], None)
        hint = ""
        if span and span.get("items") and not papers and self.found is None:
            hint = span["items"][self.part].get("hint") or ""
        self.status(t("adopt_hint", entry=hint) if hint else "")

    def status(self, text):
        self.d.get("status").getModel().Label = str(text)

    # -- picking --

    def span_picked(self):
        if self.busy:
            return
        pos = self.d.get("spans").getSelectedItemPos()
        if 0 <= pos < len(self.asks) and pos != self.current:
            self.current = pos
            self.part = 0
            self.draw_current()

    def part_picked(self):
        if self.busy:
            return
        pos = self.d.get("parts").getSelectedItemPos()
        if pos >= 0 and pos != self.part:
            self.part = pos
            self.draw_papers()

    def paper_picked(self):
        if self.busy or self.current < 0:
            return
        pos = self.d.get("papers").getSelectedItemPos()
        if not 0 <= pos < len(self.shown) or not self.chosen[self.current]:
            return
        paper = self.shown[pos]
        key = core.paper_id(paper)
        if not key:
            return
        self.known[key] = paper
        self.chosen[self.current][self.part] = key
        self.draw_parts()
        self.draw_papers()

    def typed(self):
        self.search.typed(self.d.get("search").getText().strip()[:300])

    def searched(self, papers, message):
        if papers is None:
            self.found = []
            self.draw_papers()
            self.status(message)
            return
        self.found = papers if self.d.get("search").getText().strip() else None
        self.draw_papers()
        if self.found is not None and not papers:
            self.status(UI["no_results"])

    # -- answering --

    def do_cite(self):
        if not 0 <= self.current < len(self.asks):
            return
        ids = self.chosen[self.current]
        keys = [k for i, k in enumerate(ids) if k and ids.index(k) == i]
        if not keys or not all(ids):
            return
        self.status("")
        try:
            asks = self.cite(self.asks[self.current], keys)
        except PrmaError as error:
            self.status(error)
            return
        self.load(asks)

    def do_leave(self):
        if not 0 <= self.current < len(self.asks):
            return
        try:
            self.leave(self.asks[self.current])
        except Exception as error:
            self.status(error)
            return
        del self.asks[self.current]
        del self.chosen[self.current]
        self.current = min(self.current, len(self.asks) - 1)
        self.draw_spans()
        if not self.asks:
            self.d.end(1)


def adopt_asks(ctx, parent, asks, cite, leave):
    """Shows the dialog; returns how many citations were left unanswered."""
    return AdoptAsks(ctx, asks, cite, leave).run(parent)


# -- Style & Settings ------------------------------------------------------------


class Settings:
    """The connection (address and key) and this document's style, plus a
    Refresh that reports what could not be cited. refresh() is the host's
    refresh; it returns PRMA's reply with "count"."""

    W = 290

    def __init__(self, ctx, model, refresh, ask):
        self.ctx = ctx
        self.model = model
        self.refresh = refresh
        self.ask = ask  # ask(reply, parent): the pasted-citations dialog, over this one
        self.style_ids = []

    def build(self):
        w = self.W
        d = self.d = _Dialog(self.ctx, UI["settings"], w, 258)
        saved = core.load_settings(self.ctx)
        d.add("FixedText", "server_label", 6, 6, w - 12, 10, Label=UI["server"])
        d.add("Edit", "server", 6, 18, w - 12, 14, Text=saved["server"])
        d.add("FixedText", "key_label", 6, 37, w - 12, 10, Label=UI["key"])
        d.add("Edit", "key", 6, 49, w - 12, 14, EchoChar=0x2022, Text=KEY_MASK if saved["key"] else "")
        d.add("FixedText", "key_state", 6, 66, w - 12, 10, Label=UI["key_saved" if saved["key"] else "key_none"])
        d.add("Button", "save", 6, 80, 60, 14, Label=UI["save"])
        d.add("Button", "test", 72, 80, 80, 14, Label=UI["test"])
        d.add("FixedText", "status", 6, 99, w - 12, 20, MultiLine=True)
        d.add("FixedLine", "line", 6, 122, w - 12, 10, Label=UI["this_doc"])
        d.add("FixedText", "style_label", 6, 136, w - 12, 10, Label=UI["style"])
        d.add("ListBox", "style", 6, 148, w - 92, 14, Dropdown=True, LineCount=15)
        d.add("Button", "apply", w - 80, 148, 74, 14, Label=UI["apply_style"])
        d.add("Button", "refresh", 6, 168, 90, 14, Label=UI["refresh"])
        d.add("FixedText", "result", 6, 186, w - 12, 46, MultiLine=True)
        d.add("Button", "close", w - 68, 238, 62, 14, Label=UI["close"], DefaultButton=True)
        d.get("save").addActionListener(_Listener(on_action=lambda e: self.save()))
        d.get("test").addActionListener(_Listener(on_action=lambda e: self.test()))
        d.get("apply").addActionListener(_Listener(on_action=lambda e: self.apply_style()))
        d.get("refresh").addActionListener(_Listener(on_action=lambda e: self.do_refresh()))
        d.get("close").addActionListener(_Listener(on_action=lambda e: d.end(1)))
        self.show_saved(saved)

    def show_saved(self, saved):
        """Says what is saved, so reopening the dialog shows it."""
        if saved["server"] and saved["key"]:
            self.status(UI["saved_state"].format(server=saved["server"], tail=saved["key"][-4:]))
        else:
            self.status(UI["nothing_saved"])

    def status(self, text):
        self.d.get("status").getModel().Label = str(text)

    def result(self, text):
        self.d.get("result").getModel().Label = str(text)

    def save(self):
        server = self.d.get("server").getText()
        typed = self.d.get("key").getText().strip()
        key = typed if typed and typed != KEY_MASK else core.load_settings(self.ctx)["key"]
        try:
            saved = core.save_settings(self.ctx, server, key)
        except (PrmaError, OSError) as error:
            self.status(error)
            return False
        self.d.get("server").setText(saved["server"])
        self.d.get("key").setText(KEY_MASK if saved["key"] else "")
        self.d.get("key_state").getModel().Label = UI["key_saved" if saved["key"] else "key_none"]
        self.show_saved(saved)
        self.load_styles()
        return True

    def test(self):
        if not self.save():
            return
        try:
            core.api(self.ctx, "/api/cite/styles")
            self.status(UI["connected"])
        except PrmaError as error:
            self.status(error)

    def load_styles(self):
        current = core.doc_style(self.model)
        try:
            found, _ = core.styles(self.ctx)
        except PrmaError:
            found = [(current, current)] if current else []
        self.style_ids = [sid for sid, _ in found]
        titles = [title for _, title in found]
        # A document without a style shows the default one picked; "Use
        # this style" saves it in the document.
        default = core.load_settings(self.ctx)["style"]
        if not current and default in self.style_ids:
            titles[self.style_ids.index(default)] = UI["default_style"].format(title=titles[self.style_ids.index(default)])
            current = default
        if not current:
            self.style_ids.insert(0, "")
            titles.insert(0, UI["no_doc_style"])
        self.d.set_items("style", titles, self.style_ids.index(current) if current in self.style_ids else 0)

    def apply_style(self):
        pos = self.d.get("style").getSelectedItemPos()
        if not 0 <= pos < len(self.style_ids) or not self.style_ids[pos]:
            return
        core.save_doc_style(self.model, self.style_ids[pos])
        try:
            core.save_default_style(self.ctx, self.style_ids[pos])
        except OSError:
            pass
        self.do_refresh()

    def do_refresh(self):
        try:
            reply = self.refresh()
        except PrmaError as error:
            self.result(error)
            return
        lines = [UI["refreshed"].format(count=reply.get("count", 0))]
        if reply.get("adopted"):
            lines.append(UI["adopted"].format(adopted=reply["adopted"]))
        if reply.get("missing"):
            lines.append(UI["missing"].format(keys=", ".join(reply["missing"])))
        if reply.get("adoptError"):
            lines.append(reply["adoptError"])
        self.result("\n".join(lines))
        if reply.get("asks"):
            left = self.ask(reply, self.d.dialog.getPeer())
            if left:
                lines.append(UI["asks_left"].format(count=left))
                self.result("\n".join(lines))

    def run(self, parent):
        self.build()
        self.load_styles()
        self.d.run(parent)


def settings(ctx, parent, model, refresh, ask):
    Settings(ctx, model, refresh, ask).run(parent)
