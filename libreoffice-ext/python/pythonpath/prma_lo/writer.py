"""PRMA References in Writer (text documents).

The document model, the same as the Word add-in's where Writer allows it:
- Each reference is a content control tagged "PRMA:CITE:<key>|<key>" (Form
  -> Content Control in Writer's own menus). Its text is only what PRMA
  rendered. Content controls keep their tags in .odt and .docx, so a .docx
  from the Word add-in opens with its references intact, and the other way.
- The bibliography is a bookmark named PRMA_BIB around its paragraphs. Word
  documents keep it as a bookmark too.
- A note style (Chicago full note) keeps each reference in a footnote;
  switching between a note style and an in-text one moves them on refresh.
- Refresh walks the document in reading order (text, tables, footnotes),
  renders every reference together and rewrites each one and the
  bibliography.
"""

from com.sun.star.text.ControlCharacter import PARAGRAPH_BREAK

from . import core
from .core import PrmaError, t

BIB_BOOKMARK = "PRMA_BIB"
ALIAS = "PRMA reference"
PENDING = "[…]"
HANGING = 1270  # 1/100 mm: half an inch, as in the Word add-in


class Cite:
    def __init__(self, control, keys, note):
        self.control = control
        self.keys = keys
        self.note = note  # the footnote it is in, or None


class Host:
    def __init__(self, ctx, model, controller):
        self.ctx = ctx
        self.model = model
        self.controller = controller

    # -- reading ---------------------------------------------------------------

    def collect(self):
        found = []
        self._walk(self.model.getText(), found, None)
        return found

    def _walk(self, text, found, note):
        paragraphs = text.createEnumeration()
        while paragraphs.hasMoreElements():
            element = paragraphs.nextElement()
            if element.supportsService("com.sun.star.text.TextTable"):
                for name in element.getCellNames():
                    self._walk(element.getCellByName(name), found, note)
                continue
            if not element.supportsService("com.sun.star.text.Paragraph"):
                continue
            portions = element.createEnumeration()
            while portions.hasMoreElements():
                portion = portions.nextElement()
                kind = portion.TextPortionType
                if kind == "ContentControl":
                    control = portion.ContentControl
                    keys = core.keys_of(control.Tag)
                    if keys is not None:
                        found.append(Cite(control, keys, note))
                elif kind == "Footnote" and note is None:
                    footnote = portion.Footnote
                    self._walk(footnote, found, footnote)

    def citation_at_cursor(self):
        cursor = self.controller.getViewCursor()
        try:
            nested = cursor.getPropertyValue("NestedTextContent")
        except Exception:
            nested = None
        if nested is not None and nested.supportsService("com.sun.star.text.ContentControl"):
            keys = core.keys_of(nested.Tag)
            if keys is not None:
                return nested, keys
        text = cursor.getText()
        if text.supportsService("com.sun.star.text.Footnote"):
            # Anywhere in a footnote means its reference: with a note style
            # the footnote holds nothing else.
            found = []
            self._walk(text, found, text)
            if found:
                return found[0].control, found[0].keys
            return None
        controls = self.model.getContentControls()
        for index in range(controls.getCount()):
            control = controls.getByIndex(index)
            keys = core.keys_of(control.Tag)
            if keys is None:
                continue
            anchor = control.getAnchor()
            try:
                if anchor.getText() != text:
                    continue
                # compareRegion*(a, b) is 1 when a comes before b.
                if text.compareRegionStarts(anchor, cursor.getStart()) >= 0 and text.compareRegionEnds(cursor.getEnd(), anchor) >= 0:
                    return control, keys
            except Exception:
                continue
        return None

    # -- writing ---------------------------------------------------------------

    def _new_control(self, keys):
        control = self.model.createInstance("com.sun.star.text.ContentControl")
        return control

    def _tag(self, control, keys):
        control.Tag = core.cite_tag(keys)
        control.Alias = ALIAS

    def _insert_control(self, text, at, keys, content=PENDING):
        control = self._new_control(keys)
        text.insertTextContent(at, control, False)
        self._tag(control, keys)
        control.insertString(control.getEnd(), content, False)
        return control

    def _insert_note(self, text, at, keys):
        footnote = self.model.createInstance("com.sun.star.text.Footnote")
        text.insertTextContent(at, footnote, False)
        self._insert_control(footnote, footnote.getEnd(), keys)
        return footnote

    def place_citation(self, keys, handle, note):
        if handle is not None:
            self._tag(handle, keys)
            return
        cursor = self.controller.getViewCursor()
        text = cursor.getText()
        at = text.createTextCursorByRange(cursor.getEnd())
        if note:
            try:
                self._insert_note(text, at, keys)
                return
            except Exception:
                pass  # no footnotes here (a footnote, a header): put it in the text
        try:
            self._insert_control(text, at, keys)
        except Exception:
            raise PrmaError(t("not_here"), "place") from None

    def _remove_control(self, control):
        """Deletes a reference and its text. Returns a cursor where it was."""
        # removeTextContent would leave an empty control behind. Selecting
        # from just after the control back over its text and its two marks
        # deletes all of it and nothing beside it.
        anchor = control.getAnchor()
        text = anchor.getText()
        at = text.createTextCursorByRange(anchor.getEnd())
        at.goRight(1, False)
        at.goLeft(core.utf16_len(control.getString()) + 2, True)
        at.setString("")
        return text, at

    def settle_notes(self, found, note):
        """Moves references into footnotes for a note style, or out of them
        for an in-text one. Returns whether anything moved."""
        moved = False
        for cite in found:
            if note and cite.note is None:
                text, at = self._remove_control(cite.control)
                try:
                    self._insert_note(text, at, cite.keys)
                except Exception:
                    self._insert_control(text, at, cite.keys)
                moved = True
            elif not note and cite.note is not None:
                anchor = cite.note.getAnchor()
                text = anchor.getText()
                at = text.createTextCursorByRange(anchor.getStart())
                text.removeTextContent(cite.note)
                self._insert_control(text, at, cite.keys)
                moved = True
        return moved

    def _write_cite(self, cite, rendered):
        control = cite.control
        cursor = control.createTextCursor()
        cursor.gotoStart(False)
        cursor.gotoEnd(True)
        cursor.setString("")
        runs = core.cluster_runs(rendered, cite.keys)
        if not core.plain(runs):
            runs = [{"text": PENDING}]
        core.write_runs(control, cursor, runs)

    def refresh(self):
        style = core.doc_style(self.model)
        found = self.collect()
        reply = core.cite_document(self.ctx, style, [cite.keys for cite in found])
        if self.settle_notes(found, bool(reply.get("note"))):
            found = self.collect()
            reply = core.cite_document(self.ctx, style, [cite.keys for cite in found])
        clusters = reply.get("clusters") or []
        self.model.lockControllers()
        try:
            for index, cite in enumerate(found):
                self._write_cite(cite, clusters[index] if index < len(clusters) else None)
            if self.model.getBookmarks().hasByName(BIB_BOOKMARK):
                self.write_bibliography(reply)
        finally:
            self.model.unlockControllers()
        reply["count"] = len(found)
        return reply

    # -- the bibliography --------------------------------------------------------

    def _mark(self, text, cursor, count):
        """Puts the PRMA_BIB bookmark around the count characters before cursor."""
        cursor.goLeft(count, True)
        bookmark = self.model.createInstance("com.sun.star.text.Bookmark")
        bookmark.setName(BIB_BOOKMARK)
        text.insertTextContent(cursor, bookmark, True)

    def place_bibliography(self):
        bookmarks = self.model.getBookmarks()
        if bookmarks.hasByName(BIB_BOOKMARK):
            self.controller.select(bookmarks.getByName(BIB_BOOKMARK).getAnchor())
            return False
        view = self.controller.getViewCursor()
        text = view.getText()
        at = text.createTextCursorByRange(view.getEnd())
        at.gotoStartOfParagraph(False)
        at.gotoEndOfParagraph(True)
        if at.getString().strip():
            at.collapseToEnd()
            text.insertControlCharacter(at, PARAGRAPH_BREAK, False)
        else:
            at.setString("")
        count = core.write_runs(text, at, [{"text": t("bibliography_placeholder")}])
        self._mark(text, at, count)
        return True

    def write_bibliography(self, reply):
        bookmark = self.model.getBookmarks().getByName(BIB_BOOKMARK)
        anchor = bookmark.getAnchor()
        text = anchor.getText()
        at = text.createTextCursorByRange(anchor)
        text.removeTextContent(bookmark)
        at.setString("")
        entries = reply.get("bibliography") or [{"runs": [{"text": t("bibliography_placeholder")}]}]
        hanging = bool(reply.get("hanging")) and bool(reply.get("bibliography"))
        count = 0
        for index, entry in enumerate(entries):
            if index:
                text.insertControlCharacter(at, PARAGRAPH_BREAK, False)
                count += 1
            if hanging:
                at.setPropertyValue("ParaLeftMargin", HANGING)
                at.setPropertyValue("ParaFirstLineIndent", -HANGING)
            else:
                at.setPropertyToDefault("ParaLeftMargin")
                at.setPropertyToDefault("ParaFirstLineIndent")
            count += core.write_runs(text, at, entry.get("runs") or [{"text": entry.get("text", "")}])
        self._mark(text, at, count)
