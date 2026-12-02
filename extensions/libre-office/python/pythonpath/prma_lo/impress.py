"""PRMA References in Impress (presentations).

The document model, the same as the PowerPoint add-in's:
- Impress text has no content controls, so each text shape keeps a list of
  its references and what PRMA last wrote for each, in the order they appear
  in its text: [{"keys": [...], "text": "...", "at": n}]. It is the shape's
  user-defined attribute prma-cites, which .odp files keep. Refresh finds
  each reference by searching the shape's text for its text, in order, each
  after the one before ("at" is only where it was last seen, tried first so
  a repeated text is not taken for another). A reference whose text is gone
  (retyped or deleted) is dropped. Delete a reference by deleting its text.
- References are numbered in reading order: slide by slide, and on a slide
  shape by shape from the top, then from the left.
- The bibliography is one or more slides whose body text box has the
  user-defined attribute prma-bib = "body" (and the title box "title"). The
  slides are named "PRMA references". A long bibliography spills onto more
  slides, added after the last one; spare ones are removed from the end when
  it shrinks. Slides that were moved stay where they are.
- A note style (Chicago full note) puts a superscript number in the text,
  between invisible word joiners (U+2060) so it is told apart from digits in
  the slide's own text, and that slide's notes in a text box along the bottom
  of the slide, marked prma-notes. Numbers start at 1 on each slide.
- A new reference goes at the text cursor of the shape being edited, in
  place of any selected text. With a text shape selected but not being
  edited, it goes at the end of the shape's text.
"""

import json

import uno
from com.sun.star.text.ControlCharacter import PARAGRAPH_BREAK

from . import core
from .core import PrmaError, t

CITES_ATTR = "prma-cites"
NOTES_ATTR = "prma-notes"
BIB_ATTR = "prma-bib"
BIB_SLIDE_NAME = "PRMA references"
PENDING = "[…]"
JOINER = "\u2060"
MARK = "\ue000"  # private use: marks the edit cursor for a moment
HANGING = 1270  # 1/100 mm: half an inch, as in the Word add-in
BIB_FONT = 14  # pt
NOTES_FONT = 10
TITLE_FONT = 28
BIB_HEIGHT = 0.72  # the fraction of a slide's height a bibliography page may fill
LAYOUT_BLANK = 20  # com.sun.star.presentation.AutoLayout AUTOLAYOUT_NONE
_ITALIC = uno.Enum("com.sun.star.awt.FontSlant", "ITALIC")
_UPRIGHT = uno.Enum("com.sun.star.awt.FontSlant", "NONE")
PT = 100 * 25.4 / 72  # 1/100 mm in a point
TEXT_SERVICE = "com.sun.star.drawing.Text"
GROUP_SERVICE = "com.sun.star.drawing.GroupShape"


# -- per-shape stores ------------------------------------------------------------


def get_attr(shape, name):
    try:
        attrs = shape.UserDefinedAttributes
        if attrs.hasByName(name):
            return str(attrs.getByName(name).Value)
    except Exception:
        pass
    return None


def set_attr(shape, name, value):
    """Sets a user-defined attribute of a shape; None removes it."""
    attrs = shape.UserDefinedAttributes
    if value is None:
        if attrs.hasByName(name):
            attrs.removeByName(name)
    else:
        data = uno.createUnoStruct("com.sun.star.xml.AttributeData")
        data.Type = "CDATA"
        data.Value = value
        if attrs.hasByName(name):
            attrs.replaceByName(name, data)
        else:
            attrs.insertByName(name, data)
    shape.UserDefinedAttributes = attrs


def parse_cites(value):
    try:
        entries = json.loads(value or "[]")
    except ValueError:
        return []
    found = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        keys = core.good_keys(entry.get("keys") if isinstance(entry.get("keys"), list) else [])
        text = entry.get("text")
        if keys and isinstance(text, str) and text:
            hint = entry.get("at")
            found.append({"keys": keys, "text": text, "at": hint if isinstance(hint, int) else -1})
    return found


def locate(string, entries):
    """Each entry with its place ("start") in the text, in order; entries
    that are not found are left out."""
    found = []
    after = 0
    for entry in entries:
        text = entry["text"]
        start = entry.get("at", -1)
        if start < after or not string.startswith(text, start):
            start = string.find(text, after)
        if start < 0:
            continue
        found.append({"keys": entry["keys"], "text": text, "start": start})
        after = start + len(text)
    return found


def save_cites(shape, entries):
    stored = [{"keys": e["keys"], "text": e["text"], "at": e["start"]} for e in entries]
    set_attr(shape, CITES_ATTR, json.dumps(stored, ensure_ascii=False) if stored else None)


# -- text in a shape ------------------------------------------------------------


def _go_right(cursor, count, select):
    while count > 0:
        step = min(count, 30000)
        cursor.goRight(step, select)
        count -= step


def _format(cursor, run):
    """Sets the selected text's character attributes for one run. Impress
    does not take "back to the shape's own" for these, so each is set."""
    cursor.setPropertyValue("CharPosture", _ITALIC if run.get("italic") else _UPRIGHT)
    cursor.setPropertyValue("CharWeight", 150.0 if run.get("bold") else 100.0)
    cursor.setPropertyValue("CharCaseMap", 4 if run.get("smallCaps") else 0)
    escapement = 14000 if run.get("superscript") else -14000 if run.get("subscript") else 0
    cursor.setPropertyValue("CharEscapement", escapement)
    cursor.setPropertyValue("CharEscapementHeight", 58 if escapement else 100)


def _write(text, cursor, runs):
    """Inserts runs at a collapsed cursor, which ends after them. Each is
    selected after it goes in, to set its formatting on exactly its text:
    core.write_runs formats the cursor instead, which Impress ignores."""
    for run in runs:
        value = str(run.get("text") or "")
        if value:
            text.insertString(cursor, value, False)
            cursor.goLeft(core.utf16_len(value), True)
            _format(cursor, run)
            cursor.collapseToEnd()


def _replace(shape, string, start, end, runs):
    """Replaces the characters start..end of the shape's text (string) with runs."""
    text = shape.getText()
    cursor = text.createTextCursor()
    cursor.gotoStart(False)
    _go_right(cursor, core.utf16_len(string[:start]), False)
    _go_right(cursor, core.utf16_len(string[start:end]), True)
    cursor.setString("")
    _write(text, cursor, runs)


def _fill(shape, paragraphs, hanging=False):
    """Replaces all of a shape's text with paragraphs, each a list of runs."""
    text = shape.getText()
    cursor = text.createTextCursor()
    cursor.gotoStart(False)
    cursor.gotoEnd(True)
    cursor.setString("")
    for index, runs in enumerate(paragraphs):
        if index:
            text.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
        _write(text, cursor, runs)
    elements = text.createEnumeration()
    while elements.hasMoreElements():
        paragraph = elements.nextElement()
        if hanging:
            paragraph.setPropertyValue("ParaLeftMargin", HANGING)
            paragraph.setPropertyValue("ParaFirstLineIndent", -HANGING)
        else:
            paragraph.setPropertyToDefault("ParaLeftMargin")
            paragraph.setPropertyToDefault("ParaFirstLineIndent")


def _size(width, height):
    return uno.createUnoStruct("com.sun.star.awt.Size", int(width), int(height))


def _point(x, y):
    return uno.createUnoStruct("com.sun.star.awt.Point", int(x), int(y))


def _points(page):
    """A slide's width and height in points."""
    return page.Width / PT, page.Height / PT


def _plain_lines(paragraphs, chars):
    return sum(max(1, -(-len(core.plain(runs)) // chars)) for runs in paragraphs)


def split_pages(paragraphs, width, height):
    """Splits the bibliography paragraphs into slide-sized pages, by an
    estimate of their lines (the same as the PowerPoint add-in's)."""
    chars = max(20, int(width * 0.88 / (BIB_FONT * 0.5)))
    room = int(height * BIB_HEIGHT / (BIB_FONT * 1.2))
    pages = [[]]
    used = 0
    for runs in paragraphs:
        lines = max(1, -(-len(core.plain(runs)) // chars)) + 0.5
        if used + lines > room and pages[-1]:
            pages.append([])
            used = 0
        pages[-1].append(runs)
        used += lines
    return pages


# -- the presentation ------------------------------------------------------------


class Box:
    """A text shape that holds references."""

    def __init__(self, shape, string, entries, stored):
        self.shape = shape
        self.string = string
        self.entries = entries
        self.changed = len(entries) != stored


class Slide:
    def __init__(self, page, index):
        self.page = page
        self.index = index
        self.boxes = []
        self.notes = []  # the shapes that are this slide's notes box
        self.bib_body = None
        self.bib_title = None

    @property
    def bib(self):
        return self.bib_body is not None or self.bib_title is not None


class Cite:
    def __init__(self, slide, box, entry):
        self.slide = slide
        self.box = box
        self.entry = entry
        self.runs = []

    @property
    def keys(self):
        return self.entry["keys"]


class Handle:
    """Names one reference to change again: its shape and its place in it."""

    def __init__(self, shape, index):
        self.shape = shape
        self.index = index


def _flatten(shapes):
    for index in range(shapes.getCount()):
        shape = shapes.getByIndex(index)
        if shape.supportsService(GROUP_SERVICE):
            yield from _flatten(shape)
        else:
            yield shape


def _reading_order(shape):
    position = shape.Position
    return position.Y, position.X


class Host:
    def __init__(self, ctx, model, controller):
        self.ctx = ctx
        self.model = model
        self.controller = controller
        self._spot = None  # where the reference goes: found once per command

    # -- reading ---------------------------------------------------------------

    def collect(self):
        """Every slide with its reference boxes: ([Slide], [Cite] in reading order)."""
        slides = []
        cites = []
        pages = self.model.getDrawPages()
        for index in range(pages.getCount()):
            slide = Slide(pages.getByIndex(index), index)
            for shape in sorted(_flatten(slide.page), key=_reading_order):
                if get_attr(shape, NOTES_ATTR) is not None:
                    slide.notes.append(shape)
                mark = get_attr(shape, BIB_ATTR)
                if mark == "body" and slide.bib_body is None:
                    slide.bib_body = shape
                elif mark == "title" and slide.bib_title is None:
                    slide.bib_title = shape
                value = get_attr(shape, CITES_ATTR)
                if value is None or not shape.supportsService(TEXT_SERVICE):
                    continue
                stored = parse_cites(value)
                string = shape.getString()
                box = Box(shape, string, locate(string, stored), len(stored))
                slide.boxes.append(box)
                cites.extend(Cite(slide, box, entry) for entry in box.entries)
            slides.append(slide)
        return slides, cites

    # -- the cursor ------------------------------------------------------------

    def _offset(self, shape, position):
        """The character offset of a text position in the shape's text."""
        cursor = shape.getText().createTextCursor()
        cursor.gotoStart(False)
        cursor.gotoRange(position, True)
        return len(cursor.getString())

    def _shape_of(self, text_range):
        """The shape whose text a text range is in, or None."""
        text = text_range.getText()
        pages = self.model.getDrawPages()
        order = list(range(pages.getCount()))
        try:
            current = self.controller.getCurrentPage()
            order.sort(key=lambda i: pages.getByIndex(i) != current)
        except Exception:
            pass
        for index in order:
            for shape in _flatten(pages.getByIndex(index)):
                if shape.supportsService(TEXT_SERVICE) and shape.getText() == text:
                    return shape
        return None

    def _target(self):
        """Where the reference goes, as (shape, start, end), or None when
        nothing in the presentation is selected or being edited."""
        try:
            selection = self.controller.getSelection()
        except Exception:
            return None
        if selection is None:
            return None
        if hasattr(selection, "getStart") and hasattr(selection, "getText"):
            # A text range, as some views report a text edit.
            shape = self._shape_of(selection)
            if shape is None:
                return None
            spot = shape, self._offset(shape, selection.getStart()), self._offset(shape, selection.getEnd())
            self._end_text_edit()
            return spot
        if hasattr(selection, "getCount") and selection.getCount() == 1:
            shape = selection.getByIndex(0)
            if shape.supportsService(TEXT_SERVICE):
                # Finding the cursor ends the text edit, so it is found once
                # per command (each command has its own Host).
                if self._spot is None or self._spot[0] != shape:
                    self._spot = self._cursor_in(shape)
                return self._spot
        return None

    def _cursor_in(self, shape):
        """The text cursor or selection in a shape that may be being edited.
        Impress reports only the shape while its text is edited, so a marker
        character is typed at the cursor (in place of any selected text),
        found, and replaced by what it replaced. Not being edited: the end
        of the shape's text."""
        before = shape.getString()
        manager = self.model.getUndoManager() if hasattr(self.model, "getUndoManager") else None
        if manager:
            manager.enterUndoContext(t("title"))
        try:
            self._dispatch(".uno:InsertSymbol", Symbols=MARK)
            after = shape.getString()
            self._end_text_edit()
            pos = 0
            while pos < min(len(before), len(after)) and before[pos] == after[pos]:
                pos += 1
            if pos >= len(after) or after[pos] != MARK:
                return shape, len(before), len(before)
            removed = len(before) + 1 - len(after)
            text = shape.getText()
            cursor = text.createTextCursor()
            cursor.gotoStart(False)
            _go_right(cursor, core.utf16_len(after[:pos]), False)
            cursor.goRight(1, True)
            cursor.setString(before[pos:pos + removed])
            return shape, pos, pos + removed
        finally:
            if manager:
                manager.leaveUndoContext()

    def _dispatch(self, command, **args):
        from com.sun.star.beans import PropertyValue

        values = []
        for name, value in args.items():
            prop = PropertyValue()
            prop.Name, prop.Value = name, value
            values.append(prop)
        try:
            frame = self.controller.getFrame()
            helper = self.ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.DispatchHelper", self.ctx)
            helper.executeDispatch(frame, command, "", 0, tuple(values))
        except Exception:
            pass  # no frame (a document without a view)

    def _end_text_edit(self):
        """Ends editing a shape's text, if one is being edited. While it is,
        the edit view owns the text and writes its own copy back when the
        edit ends, which would undo whatever a command changed. Showing the
        current slide again ends it and keeps the shape selected."""
        try:
            self.controller.setCurrentPage(self.controller.getCurrentPage())
        except Exception:
            pass

    def _entries(self, shape):
        return locate(shape.getString(), parse_cites(get_attr(shape, CITES_ATTR)))

    def citation_at_cursor(self):
        target = self._target()
        if target is None:
            return None
        shape, start, end = target
        for index, entry in enumerate(self._entries(shape)):
            last = entry["start"] + len(entry["text"])
            if start == end:
                # Beside a reference is not in it, so one can follow another.
                inside = entry["start"] < start < last
            else:
                inside = start < last and end > entry["start"]
            if inside:
                return Handle(shape, index), entry["keys"]
        return None

    # -- writing ---------------------------------------------------------------

    def place_citation(self, keys, handle, note):
        if handle is not None:
            self._end_text_edit()
            entries = self._entries(handle.shape)
            if handle.index < len(entries):
                entries[handle.index]["keys"] = keys
            save_cites(handle.shape, entries)
            return
        target = self._target()
        if target is None:
            raise PrmaError(t("no_text_box"), "place")
        shape, start, end = target
        if get_attr(shape, BIB_ATTR) is not None or get_attr(shape, NOTES_ATTR) is not None:
            raise PrmaError(t("no_text_box"), "place")
        self._end_text_edit()
        self._place_at(shape, start, end, keys)

    def _place_at(self, shape, start, end, keys):
        """A new reference in place of characters start..end of the shape's text."""
        string = shape.getString()
        entries = locate(string, parse_cites(get_attr(shape, CITES_ATTR)))
        if start != end and any(start < e["start"] + len(e["text"]) and end > e["start"] for e in entries):
            raise PrmaError(t("inside_reference"), "place")
        _replace(shape, string, start, end, [{"text": PENDING}])
        shift = len(PENDING) - (end - start)
        before = [e for e in entries if e["start"] < start]
        after = [dict(e, start=e["start"] + shift) for e in entries if e["start"] >= start]
        save_cites(shape, before + [{"keys": keys, "text": PENDING, "start": start}] + after)

    # -- citations written as text -------------------------------------------------

    def _scan(self):
        """One record per text shape, in reading order slide by slide, with its
        references blanked: [{id, text, sup, shape, entries}]. The id is
        "slide:shape", the shape's number among its slide's shapes in reading
        order. The bibliography and notes boxes are left out: PRMA wrote them."""
        self._end_text_edit()
        out = []
        pages = self.model.getDrawPages()
        for index in range(pages.getCount()):
            shapes = sorted(_flatten(pages.getByIndex(index)), key=_reading_order)
            for number, shape in enumerate(shapes):
                if not shape.supportsService(TEXT_SERVICE):
                    continue
                if get_attr(shape, BIB_ATTR) is not None or get_attr(shape, NOTES_ATTR) is not None:
                    continue
                string, sup = core.text_and_sup(shape)
                if not string.strip():
                    continue
                entries = locate(string, parse_cites(get_attr(shape, CITES_ATTR)))
                for entry in entries:
                    start, end = entry["start"], entry["start"] + len(entry["text"])
                    string = string[:start] + " " * (end - start) + string[end:]
                    sup = [[a, b] for a, b in sup if b <= start or a >= end]
                out.append({"id": "%d:%d" % (index, number), "text": string, "sup": sup, "shape": shape, "entries": entries})
        return out

    def scan_text(self):
        paragraphs = [{"id": p["id"], "text": p["text"], "sup": p["sup"]} for p in self._scan()]
        return paragraphs, [cite.keys for cite in self.collect()[1]]

    def wrap_spans(self, spans):
        """Adds a {keys, text, at} entry for each span, as _place_at does, but
        leaves the text as it is: Refresh then renders it in place."""
        records = {p["id"]: p for p in self._scan()}
        wrapped = 0
        skipped = []
        touched = {}
        for span in spans:
            record = records.get(span.get("paragraph"))
            try:
                start, end, keys = int(span["start"]), int(span["end"]), core.good_keys(span.get("keys"))
            except (KeyError, TypeError, ValueError):
                start, end, keys = 0, 0, []
            string = record["text"] if record else ""
            if not record or not keys or not 0 <= start < end <= len(string) or string[start:end] != span.get("text"):
                skipped.append((span.get("text"), "changed"))
                continue
            entries = record["entries"]
            if any(start < e["start"] + len(e["text"]) and end > e["start"] for e in entries):
                skipped.append((span.get("text"), "changed"))
                continue
            entries.append({"keys": keys, "text": span["text"], "start": start})
            entries.sort(key=lambda e: e["start"])
            touched[record["id"]] = record
            wrapped += 1
        for record in touched.values():
            save_cites(record["shape"], record["entries"])
        return wrapped, skipped

    # -- refresh ---------------------------------------------------------------

    def refresh(self):
        self._end_text_edit()
        style = core.doc_style(self.model)
        slides, cites = self.collect()
        reply = core.cite_document(self.ctx, style, [cite.keys for cite in cites])
        note = bool(reply.get("note"))
        clusters = reply.get("clusters") or []
        notes = {}
        for index, cite in enumerate(cites):
            runs = core.cluster_runs(clusters[index] if index < len(clusters) else None, cite.keys)
            if not core.plain(runs):
                runs = [{"text": PENDING}]
            if note:
                lines = notes.setdefault(cite.slide.index, [])
                lines.append(runs)
                cite.runs = [{"text": "%s%d%s" % (JOINER, len(lines), JOINER), "superscript": True}]
            else:
                cite.runs = runs
        self.model.lockControllers()
        try:
            for slide in slides:
                for box in slide.boxes:
                    self._write_box(box, cites)
                self._write_notes(slide, notes.get(slide.index, []))
            self._write_bibliography(slides, reply)
        finally:
            self.model.unlockControllers()
        reply["count"] = len(cites)
        return reply

    def _write_box(self, box, cites):
        mine = [cite for cite in cites if cite.box is box]
        # From the last reference back, so the places of earlier ones hold.
        for cite in reversed(mine):
            entry = cite.entry
            _replace(box.shape, box.string, entry["start"], entry["start"] + len(entry["text"]), cite.runs)
        shift = 0
        for cite in mine:
            entry = cite.entry
            text = core.plain(cite.runs)
            entry["start"] += shift
            shift += len(text) - len(entry["text"])
            entry["text"] = text
        save_cites(box.shape, [cite.entry for cite in mine])

    # -- notes -----------------------------------------------------------------

    def _new_text_shape(self, page, name, left, top, width, height, font):
        shape = self.model.createInstance("com.sun.star.drawing.TextShape")
        page.add(shape)
        shape.setSize(_size(width, height))
        shape.setPosition(_point(left, top))
        shape.Name = name
        shape.TextWordWrap = True
        shape.TextAutoGrowHeight = False
        shape.CharHeight = float(font)
        return shape

    def _write_notes(self, slide, lines):
        """The slide's notes box: made, rewritten, or removed when it has none."""
        shapes = list(slide.notes)
        if not lines:
            for shape in shapes:
                slide.page.remove(shape)
            return
        width, height = _points(slide.page)
        paragraphs = [[{"text": "%d. " % (index + 1)}] + runs for index, runs in enumerate(lines)]
        chars = max(20, int(width * 0.9 / (NOTES_FONT * 0.5)))
        rows = _plain_lines(paragraphs, chars)
        notes_height = min(height * 0.4, rows * NOTES_FONT * 1.25 + 8)
        left = width * 0.05 * PT
        top = (height - notes_height - height * 0.02) * PT
        if shapes:
            shape = shapes.pop(0)
            shape.setSize(_size(width * 0.9 * PT, notes_height * PT))
            shape.setPosition(_point(left, top))
        else:
            shape = self._new_text_shape(slide.page, "PRMA notes", left, top, width * 0.9 * PT, notes_height * PT, NOTES_FONT)
            shape.TextVerticalAdjust = uno.Enum("com.sun.star.drawing.TextVerticalAdjust", "BOTTOM")
            set_attr(shape, NOTES_ATTR, "1")
        for extra in shapes:
            slide.page.remove(extra)
        _fill(shape, paragraphs)

    # -- the bibliography ------------------------------------------------------

    def _bib_slide(self, index, title):
        """Adds a references slide at the index (1 or more), with its title and body boxes."""
        pages = self.model.getDrawPages()
        pages.insertNewByIndex(index - 1)  # inserts after the slide at the index
        page = pages.getByIndex(index)
        page.Layout = LAYOUT_BLANK
        for shape in [page.getByIndex(i) for i in range(page.getCount())]:
            page.remove(shape)
        number = 1
        while self._named(self._slide_name(number)):
            number += 1
        try:
            page.Name = self._slide_name(number)
        except Exception:
            pass  # the name is only for the slide sorter
        width, height = page.Width, page.Height
        head = self._new_text_shape(page, "PRMA references title", width * 0.06, height * 0.05, width * 0.88, height * 0.12, TITLE_FONT)
        set_attr(head, BIB_ATTR, "title")
        _fill(head, [[{"text": title, "bold": True}]])
        slide = Slide(page, index)
        slide.bib_title = head
        self._bib_body(slide)
        return slide

    @staticmethod
    def _slide_name(number):
        return BIB_SLIDE_NAME if number == 1 else "%s %d" % (BIB_SLIDE_NAME, number)

    def _named(self, name):
        pages = self.model.getDrawPages()
        return any(pages.getByIndex(i).Name == name for i in range(pages.getCount()))

    def _bib_body(self, slide):
        page = slide.page
        body = self._new_text_shape(page, "PRMA references", page.Width * 0.06, page.Height * 0.2, page.Width * 0.88, page.Height * 0.74, BIB_FONT)
        set_attr(body, BIB_ATTR, "body")
        _fill(body, [[{"text": t("bibliography_placeholder")}]])
        slide.bib_body = body
        return body

    def place_bibliography(self):
        self._end_text_edit()
        slides, _ = self.collect()
        existing = [slide for slide in slides if slide.bib]
        target = existing[0] if existing else self._bib_slide(self.model.getDrawPages().getCount(), t("bibliography_title"))
        try:
            self.controller.setCurrentPage(target.page)
        except Exception:
            pass  # no view to show it in
        return not existing

    def _write_bibliography(self, slides, reply):
        existing = [slide for slide in slides if slide.bib]
        if not existing:
            return
        entries = reply.get("bibliography") or []
        paragraphs = [e.get("runs") or [{"text": e.get("text", "")}] for e in entries]
        paragraphs = paragraphs or [[{"text": t("bibliography_placeholder")}]]
        width, height = _points(existing[0].page)
        pages = split_pages(paragraphs, width, height)
        title = t("bibliography_title")
        targets = list(existing)
        # More pages than slides: add slides right after the last one.
        while len(targets) < len(pages):
            last = targets[-1].page
            at = self._index_of(last) + 1
            targets.append(self._bib_slide(at, "%s (%d)" % (title, len(targets) + 1)))
        # Fewer: remove the spare ones from the end.
        for spare in targets[len(pages):]:
            self.model.getDrawPages().remove(spare.page)
        hanging = bool(reply.get("hanging")) and bool(entries)
        for slide, page_paragraphs in zip(targets, pages):
            body = slide.bib_body or self._bib_body(slide)
            _fill(body, page_paragraphs, hanging)

    def _index_of(self, page):
        pages = self.model.getDrawPages()
        for index in range(pages.getCount()):
            if pages.getByIndex(index) == page:
                return index
        return pages.getCount() - 1
