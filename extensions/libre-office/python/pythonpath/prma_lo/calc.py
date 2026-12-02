"""PRMA References in Calc (spreadsheets), modelled on the Excel add-in.

The document model:
- A reference lives in one cell, at the end of its text (after a space) or
  filling an empty cell. One reference per cell; it can cite several papers.
  There is no cursor inside a cell for a command to use, so a new reference
  goes into the selected cell.
- Each reference is a named range, PRMA_CITE_<random>, that refers to its
  cell. Calc moves the name with the cell when rows or columns are inserted
  or deleted or the cell is cut and pasted, and invalidates it when the cell
  is deleted.
- What each name cites, and the text PRMA last wrote in the cell, is the
  document property prma.cites: {name: {"keys": [...], "text": "..."}}.
  Refresh finds that text at the end of the cell. A reference whose cell is
  gone, now holds a formula, or no longer ends with that text (it was
  retyped) is dropped, with its name.
- Cells hold rich text, so references and bibliography entries keep PRMA's
  italics and the like.
- References are rendered in reading order: sheet by sheet in tab order, and
  on a sheet row by row, then column by column.
- A note style puts the full note in the cell: Calc has no footnotes.
- The bibliography is a sheet titled References at the end of the workbook:
  the title in A1, then one entry per row below it. It is found through the
  named range PRMA_BIB (its A1), so the sheet can be renamed or moved.
"""

import json
import os
import binascii

import uno

from . import core
from .core import PrmaError, t

CITES_PROPERTY = "prma.cites"
CITE_PREFIX = "PRMA_CITE_"
BIB_NAME = "PRMA_BIB"
PENDING = "[…]"
BIB_WIDTH = 17000  # 1/100 mm

# CellFlags for clearContents: values, dates, text, notes, formulas, rich text.
_CLEAR = 1 | 2 | 4 | 8 | 16 | 256


class Cite:
    def __init__(self, name, cell, keys, text):
        self.name = name
        self.cell = cell
        self.keys = keys
        self.text = text  # what PRMA last wrote at the end of the cell
        self.address = cell.getCellAddress()


class Host:
    def __init__(self, ctx, model, controller):
        self.ctx = ctx
        self.model = model
        self.controller = controller

    # -- the cites property ------------------------------------------------------

    def read_cites(self):
        props = self.model.getDocumentProperties().getUserDefinedProperties()
        if not props.getPropertySetInfo().hasPropertyByName(CITES_PROPERTY):
            return {}
        try:
            data = json.loads(str(props.getPropertyValue(CITES_PROPERTY) or "{}"))
        except ValueError:
            return {}
        out = {}
        if not isinstance(data, dict):
            return out
        for name, entry in data.items():
            if not name.startswith(CITE_PREFIX) or not isinstance(entry, dict):
                continue
            keys = core.good_keys(entry.get("keys") if isinstance(entry.get("keys"), list) else [])
            text = entry.get("text")
            if keys and isinstance(text, str) and text:
                out[name] = {"keys": keys, "text": text}
        return out

    def save_cites(self, cites):
        props = self.model.getDocumentProperties().getUserDefinedProperties()
        value = json.dumps(cites, ensure_ascii=False)
        if props.getPropertySetInfo().hasPropertyByName(CITES_PROPERTY):
            props.setPropertyValue(CITES_PROPERTY, value)
        else:
            removeable = uno.getConstantByName("com.sun.star.beans.PropertyAttribute.REMOVEABLE")
            props.addProperty(CITES_PROPERTY, removeable, value)
        self.model.setModified(True)

    # -- cells -------------------------------------------------------------------

    @staticmethod
    def is_formula(cell):
        return cell.getType().value == "FORMULA"

    @staticmethod
    def referred_cell(named):
        """The single cell a named range refers to, or None."""
        try:
            cells = named.getReferredCells()
            if cells is None:
                return None
            address = cells.getRangeAddress()
            if (address.StartColumn, address.StartRow) != (address.EndColumn, address.EndRow):
                return None
            return cells.getCellByPosition(0, 0)
        except Exception:
            return None

    def selected_cell(self):
        """The one cell that is selected, or PrmaError."""
        selection = self.controller.getSelection()
        if selection is None or not selection.supportsService("com.sun.star.sheet.SheetCellRange") \
                or selection.supportsService("com.sun.star.sheet.SheetCellRanges"):
            raise PrmaError(t("select_cell"), "place")
        address = selection.getRangeAddress()
        if (address.StartColumn, address.StartRow) != (address.EndColumn, address.EndRow):
            raise PrmaError(t("select_cell"), "place")
        cell = selection.getCellByPosition(0, 0)
        if self.is_formula(cell):
            raise PrmaError(t("formula_cell"), "place")
        return cell

    @staticmethod
    def same(a, b):
        return (a.Sheet, a.Column, a.Row) == (b.Sheet, b.Column, b.Row)

    # -- reading the workbook ----------------------------------------------------

    def collect(self):
        """Every reference that still stands, in reading order, and the names
        to drop: ([Cite], [name])."""
        entries = self.read_cites()
        names = self.model.NamedRanges
        live = []
        dropped = set(entries)
        for name in names.getElementNames():
            if not name.startswith(CITE_PREFIX):
                continue
            dropped.add(name)
            entry = entries.get(name)
            cell = self.referred_cell(names.getByName(name)) if entry else None
            if cell is None or self.is_formula(cell) or not cell.getString().endswith(entry["text"]):
                continue
            live.append(Cite(name, cell, entry["keys"], entry["text"]))
        live.sort(key=lambda c: (c.address.Sheet, c.address.Row, c.address.Column, c.name))
        found = []
        seen = set()
        for cite in live:
            where = (cite.address.Sheet, cite.address.Row, cite.address.Column)
            if where in seen:  # one reference per cell
                continue
            seen.add(where)
            found.append(cite)
        standing = {cite.name for cite in found}
        return found, sorted(dropped - standing)

    def drop(self, names):
        for name in names:
            if self.model.NamedRanges.hasByName(name):
                self.model.NamedRanges.removeByName(name)

    def cite_at(self, cell):
        """The reference in this cell, or None."""
        address = cell.getCellAddress()
        found, _ = self.collect()
        for cite in found:
            if self.same(cite.address, address):
                return cite
        return None

    def citation_at_cursor(self):
        cite = self.cite_at(self.selected_cell())
        return (cite.name, cite.keys) if cite else None

    # -- writing -----------------------------------------------------------------

    def _new_name(self):
        names = self.model.NamedRanges
        while True:
            name = CITE_PREFIX + binascii.hexlify(os.urandom(8)).decode().upper()
            if not names.hasByName(name):
                return name

    def _add_name(self, name, cell):
        names = self.model.NamedRanges
        if names.hasByName(name):
            names.removeByName(name)
        names.addNewByName(name, cell.AbsoluteName, cell.getCellAddress(), 0)

    def _append(self, cell, runs, spaced):
        """Writes runs at the end of the cell's text."""
        cursor = cell.createTextCursor()
        cursor.gotoEnd(False)
        if spaced:
            core.format_cursor(cursor, {})
            cell.insertString(cursor, " ", False)
        core.write_runs(cell, cursor, runs)

    def place_citation(self, keys, handle, note):
        cites = self.read_cites()
        if handle is not None:
            if handle in cites:
                cites[handle]["keys"] = list(keys)
                self.save_cites(cites)
            return
        cell = self.selected_cell()
        existing = self.cite_at(cell)
        if existing:
            cites[existing.name]["keys"] = list(keys)
            self.save_cites(cites)
            return
        name = self._new_name()
        self._append(cell, [{"text": PENDING}], bool(cell.getString()))
        self._add_name(name, cell)
        cites[name] = {"keys": list(keys), "text": PENDING}
        self.save_cites(cites)

    def _write_cite(self, cite, rendered):
        cell = cite.cell
        cursor = cell.createTextCursor()
        cursor.gotoEnd(False)
        cursor.goLeft(core.utf16_len(cite.text), True)
        cursor.setString("")
        runs = core.cluster_runs(rendered, cite.keys)
        if not core.plain(runs):
            runs = [{"text": PENDING}]
        core.write_runs(cell, cursor, runs)
        return core.plain(runs)

    def refresh(self):
        style = core.doc_style(self.model)
        found, dropped = self.collect()
        reply = core.cite_document(self.ctx, style, [cite.keys for cite in found])
        clusters = reply.get("clusters") or []
        entries = self.read_cites()
        self.model.lockControllers()
        try:
            self.drop(dropped)
            for name in dropped:
                entries.pop(name, None)
            for index, cite in enumerate(found):
                text = self._write_cite(cite, clusters[index] if index < len(clusters) else None)
                entries[cite.name] = {"keys": cite.keys, "text": text}
            if self.bib_sheet() is not None:
                self.write_bibliography(reply)
        finally:
            self.model.unlockControllers()
        self.save_cites(entries)
        reply["count"] = len(found)
        return reply

    # -- citations written as text -------------------------------------------------

    def _scan(self):
        """One record per cell that holds text (not a number or a formula), in
        reading order, with the cell's reference blanked and the bibliography
        sheet left out: [{id, text, sup, cell}]. The id is "sheet:column:row"."""
        found, _ = self.collect()
        managed = {(c.address.Sheet, c.address.Column, c.address.Row): c for c in found}
        bib = self.bib_sheet()
        skip = bib.getRangeAddress().Sheet if bib is not None else -1
        out = []
        sheets = self.model.Sheets
        for index in range(sheets.getCount()):
            if index == skip:
                continue
            sheet = sheets.getByIndex(index)
            cursor = sheet.createCursor()
            cursor.gotoEndOfUsedArea(False)
            end = cursor.getRangeAddress()
            data = sheet.getCellRangeByPosition(0, 0, end.EndColumn, end.EndRow).getDataArray()
            for row, values in enumerate(data):
                for column, value in enumerate(values):
                    # A formula's text result reads as text too; getType() tells.
                    if not isinstance(value, str) or not value.strip():
                        continue
                    cell = sheet.getCellByPosition(column, row)
                    if cell.getType().value != "TEXT":
                        continue
                    string, sup = core.text_and_sup(cell)
                    cite = managed.get((index, column, row))
                    if cite and string.endswith(cite.text):
                        size = len(cite.text)
                        string = string[:-size] + " " * size
                        sup = [[a, min(b, len(string) - size)] for a, b in sup if a < len(string) - size]
                    out.append({"id": "%d:%d:%d" % (index, column, row), "text": string, "sup": sup, "cell": cell})
        return out

    def scan_text(self):
        paragraphs = [{"id": p["id"], "text": p["text"], "sup": p["sup"]} for p in self._scan()]
        return paragraphs, [cite.keys for cite in self.collect()[0]]

    def wrap_spans(self, spans):
        """A cell holds one reference, at the end of its text: a span is
        wrapped only when it ends the cell's text (trailing blanks aside) and
        the cell has no reference yet; otherwise the reason is "cell"."""
        records = {p["id"]: p for p in self._scan()}
        cites = self.read_cites()
        found, _ = self.collect()
        taken = {(c.address.Sheet, c.address.Column, c.address.Row) for c in found}
        wrapped = 0
        skipped = []
        self.model.lockControllers()
        try:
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
                cell = record["cell"]
                where = tuple(int(part) for part in span["paragraph"].split(":"))
                if where in taken or end != len(string.rstrip()):
                    skipped.append((span.get("text"), "cell"))
                    continue
                if end < len(string):
                    # Blanks after it would stop Refresh finding the reference at the end.
                    cursor = cell.createTextCursor()
                    cursor.gotoEnd(False)
                    cursor.goLeft(core.utf16_len(string[end:]), True)
                    cursor.setString("")
                name = self._new_name()
                self._add_name(name, cell)
                cites[name] = {"keys": keys, "text": span["text"]}
                taken.add(where)
                wrapped += 1
        finally:
            self.model.unlockControllers()
        if wrapped:
            self.save_cites(cites)
        return wrapped, skipped

    # -- the bibliography --------------------------------------------------------

    def bib_sheet(self):
        """The sheet PRMA_BIB points to, or None."""
        names = self.model.NamedRanges
        if not names.hasByName(BIB_NAME):
            return None
        cell = self.referred_cell(names.getByName(BIB_NAME))
        if cell is None:
            return None
        return self.model.Sheets.getByIndex(cell.getCellAddress().Sheet)

    def _bib_title(self, sheet):
        cell = sheet.getCellByPosition(0, 0)
        cell.setString(t("bibliography_title"))
        cell.CharWeight = 150.0

    def place_bibliography(self):
        sheet = self.bib_sheet()
        if sheet is not None:
            self.controller.setActiveSheet(sheet)
            return False
        sheets = self.model.Sheets
        base = t("bibliography_title")
        title = base
        number = 1
        while sheets.hasByName(title):
            number += 1
            title = "%s %d" % (base, number)
        sheets.insertNewByName(title, sheets.getCount())
        sheet = sheets.getByName(title)
        self._bib_title(sheet)
        sheet.Columns.getByIndex(0).Width = BIB_WIDTH
        sheet.Columns.getByIndex(0).IsTextWrapped = True
        names = self.model.NamedRanges
        if names.hasByName(BIB_NAME):
            names.removeByName(BIB_NAME)
        cell = sheet.getCellByPosition(0, 0)
        names.addNewByName(BIB_NAME, cell.AbsoluteName, cell.getCellAddress(), 0)
        self.controller.setActiveSheet(sheet)
        self.model.setModified(True)
        return True

    def write_bibliography(self, reply):
        sheet = self.bib_sheet()
        cursor = sheet.createCursor()
        cursor.gotoEndOfUsedArea(False)
        last = cursor.getRangeAddress().EndRow
        if last >= 1:
            sheet.getCellRangeByPosition(0, 1, 0, last).clearContents(_CLEAR)
        entries = reply.get("bibliography") or [{"runs": [{"text": t("bibliography_placeholder")}]}]
        for index, entry in enumerate(entries):
            cell = sheet.getCellByPosition(0, index + 1)
            cell.setString("")
            at = cell.createTextCursor()
            core.write_runs(cell, at, entry.get("runs") or [{"text": entry.get("text", "")}])
