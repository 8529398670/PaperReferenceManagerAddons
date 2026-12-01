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

from . import core
from .core import PrmaError, t

UI = {
    "ok": "OK",
    "cancel": "Cancel",
    "close": "Close",
    "picker_add": "Add reference",
    "picker_edit": "Edit reference",
    "style_step": "Reference style for this document",
    "style_none": "Choose a style…",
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
        self.result = None

    def build(self):
        w = self.W
        top = 40 if self.need_style else 0
        d = self.d = _Dialog(self.ctx, UI["picker_edit" if self.editing else "picker_add"], w, 256 + top)
        if self.need_style:
            d.add("FixedText", "style_label", 6, 6, w - 12, 10, Label=UI["style_step"])
            d.add("ListBox", "style", 6, 18, w - 12, 14, Dropdown=True, LineCount=15)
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
        self.load("")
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
        self.d.get("list_label").getModel().Label = label if papers else UI["no_results"]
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
        ticket = self.ticket
        _on_main_thread(self.ctx, lambda: self._label_if(ticket, UI["loading"]))

        def work():
            try:
                papers = core.search_papers(self.ctx, query) if query else core.recent_papers(self.ctx)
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


# -- Style & Settings ------------------------------------------------------------


class Settings:
    """The connection (address and key) and this document's style, plus a
    Refresh that reports what could not be cited. refresh() is the host's
    refresh; it returns PRMA's reply with "count"."""

    W = 290

    def __init__(self, ctx, model, refresh):
        self.ctx = ctx
        self.model = model
        self.refresh = refresh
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
        if reply.get("missing"):
            lines.append(UI["missing"].format(keys=", ".join(reply["missing"])))
        self.result("\n".join(lines))

    def run(self, parent):
        self.build()
        self.load_styles()
        self.d.run(parent)


def settings(ctx, parent, model, refresh):
    Settings(ctx, model, refresh).run(parent)
