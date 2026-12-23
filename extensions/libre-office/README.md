# PRMA References (LibreOffice extension)

Cite papers from your Paper Reference Manager library in LibreOffice text documents, spreadsheets and presentations, and build the bibliography from them. It does what the Word, Excel and PowerPoint add-in (`extensions/microsoft-office/`) does, in LibreOffice Writer, Calc and Impress, on Mac, Windows and Linux.

It is one `.oxt` file. The code is Python, run by LibreOffice's own Python, and the references are rendered by PRMA (`POST /api/cite/document`, from the CSL styles in `config/citation-styles/`), so they come out the same as in Word and Google Docs. Needs LibreOffice 24.2 or later.

## Using it

The extension adds a **PRMA References** menu and a **PRMA References** toolbar (View → Toolbars if it is hidden) with four commands:

- **Add/Edit Reference.** The first time in a document, it asks for the reference style. The style is saved in the document (File → Properties → Custom Properties, `prma.style`), so it travels with the file. Then a picker opens on the papers you added most recently. Type to search by title, author or DOI. **Search in**, above the search box, limits the picker to one of your lists, scratch lists included; Writer, Calc and Impress share the last one used, and the menu is greyed out when there are no lists. A scratch paper can be cited without importing it. If it later leaves every scratch list without being imported, Refresh marks its citation as missing. Double-click papers (or select them and press **Add paper**) to add them to the reference; several make one reference, such as "(Adams, 2019; Brown, 2018)". Press Enter or **Insert**. With the cursor in an existing reference, the picker opens with its papers, so you can add or remove some.
- **Bibliography.** Adds the bibliography, or shows the one there is.
- **Refresh.** Renders every reference and the bibliography again. Adding or editing a reference refreshes on its own. Press Refresh after moving or deleting references, so numbered styles renumber. Refresh also looks for citations written as plain text (pasted or typed, like "(Smith, 2020)" or "[3]"): those PRMA matches to exactly one library paper become references, and a dialog asks about the rest (pick the paper, or leave it as text; texts left as text are kept in the document property `prma.adopt.ignore`). Needs a PRMA that has `/api/cite/adopt`; an older one just refreshes. In Calc a cell holds one reference at the end of its text, so a pasted citation elsewhere in a cell is listed but not wrapped.
- **Style & Settings.** Your PRMA address and API key, the document's style (everything re-renders when you change it), Refresh, and the papers that could not be cited.

Each command is one step in Edit → Undo. A paper that is not in your library, or has no author, shows as `[missing: KEY]`. Nothing is silently dropped.

### In text documents (Writer)

- A reference goes at the cursor. Each one is a content control tagged `PRMA:CITE:` followed by the papers' Zotero keys, joined by `|`: the same tags as the Word add-in. Content controls keep their tags in `.odt` and `.docx`, so references made in Word come through, and the other way.
- The bibliography goes at the cursor, in a paragraph of its own. It is a bookmark named `PRMA_BIB` around its paragraphs (Insert → Bookmark lists it).
- With a note style (Chicago full note), each reference goes in a footnote. Switching between a note style and an in-text one moves the references into or out of footnotes on the next refresh.
- Do not type inside a reference: a refresh rewrites its text.

### In spreadsheets (Calc)

- Select a cell first. The reference goes at the end of the cell's text, after a space, or fills an empty cell. A cell holds one reference, which can cite several papers. Select a cell that already has one to change its papers. Cells with formulas are refused.
- The bibliography is a **References** sheet at the end of the workbook, one entry per row under the title. You can rename or move the sheet.
- Each reference is a named range, `PRMA_CITE_…`, that refers to its cell (Sheet → Named Ranges and Expressions → Manage), so it follows the cell when rows or columns are inserted or deleted, or the cell is cut and pasted. Its papers and last text are kept in the document property `prma.cites`. Retyping a reference's text, or deleting the cell, drops it on the next refresh.
- With a note style the full note goes in the cell: Calc has no footnotes. Numbered styles count sheet by sheet in tab order, then row by row, then column by column.

### In presentations (Impress)

- Click inside a text box first. The reference goes at the cursor, in place of any selected text. With a text box selected but not being edited, it goes at the end of its text. With the cursor inside an existing reference, the picker opens with its papers.
- The bibliography is a **References** slide at the end of the presentation, or the existing one is shown. A long bibliography spills onto more slides, and spare ones are removed when it shrinks.
- Impress text has no content controls, so each text box keeps a hidden list of its references and their text (its `prma-cites` attribute). Refresh finds each reference by that text. Retyping a reference's text, or typing inside it, makes refresh lose it, and it is dropped. Delete a reference by deleting its text.
- With a note style, each reference is a superscript number, and that slide's notes go in a small text box along the bottom of the slide. Numbers start at 1 on each slide.
- LibreOffice does not tell extensions where the cursor is in a text box being edited, so Add/Edit Reference types an invisible marker character at the cursor for a moment to find it, then takes it out again.

## Installing and connecting

The quickest way is the install script in this folder. It asks for your PRMA's address, an API key (make one in PRMA under **Account → API keys**; a user key is enough) and the reference style for new documents, checks them with your PRMA, and saves them. Then it offers to download the newest release and install it.

- **Mac and Linux:** `./install_prma_libreoffice.sh` (or with `https://<your PRMA address>` to skip that question). On a Mac it opens the downloaded `.oxt` in LibreOffice, which asks before installing it (press **OK**); on Linux it installs it with `unopkg`.
- **Windows:** `install_prma_libreoffice.bat` (or with the address) (one file: a batch file that runs its PowerShell part). It opens the downloaded `.oxt`, so LibreOffice asks before installing it.

Restart LibreOffice afterwards. To install in Microsoft Office and LibreOffice together, whichever this computer has, with one set of questions, use `scripts/install_prma_references.sh` (or `scripts\install_prma_references.bat` on Windows). Run the script again to change the address, key or style; Enter keeps each saved value. With `uninstall`, it forgets the saved settings (remove the extension itself in **Tools → Extension Manager**).

Without the script: download `prma-references.oxt` from the newest **PRMA References for LibreOffice** release: https://github.com/8529398670/PaperReferenceManagerAddons/releases (the releases tagged `prma-libreoffice-…`). Double-click it, or in LibreOffice use **Tools → Extension Manager → Add**, then restart LibreOffice. A newer release installs over the old one the same way. Then open **PRMA References → Style & Settings**, type your PRMA's address (such as `https://prma.example.org`, or `http://localhost:25620` for a PRMA on this computer), paste the key, and press **Test connection**.

### Where the settings are kept

The address, key and default style are kept on this computer only, readable by you alone, in `~/.config/prma-references/settings.json` on Mac and Linux, or `%APPDATA%\PRMA References\settings.json` on Windows. (An older `prma-references.json` in the LibreOffice user profile is still read when that file is missing.) The key is sent only to that address. Nothing is built into the extension: everyone uses their own PRMA and key.

**Style & Settings** shows what is saved: the address, the key as dots, and a line naming the address and the key's last four characters. A document without a style takes the default style, so the picker does not ask, and **Style & Settings** shows it picked as "(your default)". Picking a style for a document makes it the default for the next new one.

### Building it yourself

Build it, then open the `.oxt` in LibreOffice:

```bash
scripts/build_libreoffice_ext.sh install
```

That builds `dist/prma-references.oxt` and opens it in LibreOffice, which asks before installing it. Restart LibreOffice afterwards. Or install the file by hand: double-click it, or **Tools → Extension Manager → Add**. To remove it, select **PRMA References** in the Extension Manager and press **Remove**.

On Linux and Windows, `install` uses `unopkg` instead. On macOS `unopkg` cannot register an extension's Python code, so the script hands the file to LibreOffice.

## Developing

- `python/prma_references.py` is the protocol handler the menu and toolbar call (`org.paperreferencemanager.prma:add`, `:bibliography`, `:refresh`, `:settings`). LibreOffice puts `python/pythonpath/` on `sys.path` for it.
- `python/pythonpath/prma_lo/`: `commands.py` runs the four commands for any app; `core.py` holds the text, settings, calls to PRMA and formatted runs; `ui.py` the dialogs; `writer.py`, `calc.py` and `impress.py` each know one kind of document (the `Host` interface in `commands.py`).
- `registry/` holds the menu, toolbar and handler registration; `icons/` is written by `scripts/build_icons.sh`.
- The version is in `description.xml` and `core.VERSION`; the build refuses to run when they differ. Bump both for a release.

## Releasing

1. Bump the version in `description.xml` and `core.py`, commit and push.
2. Run `scripts/build_libreoffice_ext.sh`.
3. Make a GitHub release tagged `prma-libreoffice-<version>` on the pushed commit, with `dist/prma-references.oxt` attached, and **not** marked as the latest release (`gh release create … --latest=false`). The browser connector's release must stay the latest: installed Firefox copies read their `updates.json` from it.
- LibreOffice caches the Python modules, so restart LibreOffice after reinstalling a new build.
