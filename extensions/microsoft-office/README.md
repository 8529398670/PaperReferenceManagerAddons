# PRMA References (Word, PowerPoint and Excel add-in)

Cite papers from your Paper Reference Manager library while you write in Word, make slides in PowerPoint or keep tables in Excel, and build the bibliography from them. It does what Zotero's Word plugin does, without Zotero.

One add-in works in Word, PowerPoint and Excel, for Mac, Windows and the web. The same manifest installs it in each. PRMA serves it: the pages are `static/word/`, the manifest is `GET /word/manifest.xml`, and the references are rendered by `POST /api/cite/document` from the CSL styles in `config/citation-styles/`.

## Using it

The add-in adds a **PRMA** group to Word's **Home** tab:

- **Add/Edit Reference.** The first time in a document, it asks for the reference style. The style is saved in the document, so it travels with the file. Then a picker opens on the papers you added most recently. Type to search by title, author or DOI. **Search in**, above the search box, limits the picker to one of your lists, scratch lists included; the app remembers the last one used. A scratch paper can be cited without importing it. If it later leaves every scratch list without being imported, Refresh marks its citation as missing. Click papers to add them to the reference (several make one reference, such as "(Adams, 2019; Brown, 2018)"), then press Enter. With the cursor in an existing reference, the picker opens with its papers, so you can add or remove some.
- **Bibliography.** Puts the bibliography at the cursor, in its own paragraph. If the document already has one, it brings it up to date.
- **Refresh.** Renders every reference and the bibliography again. Adding or editing a reference refreshes on its own. Press Refresh after moving or deleting references, so numbered styles renumber. Refresh also picks up citations written as plain text (see below).
- **Style & Settings.** Opens a pane where you change the document's style (everything re-renders), refresh, see papers that could not be cited, and connect to PRMA.

### Pasted citations

Citations pasted as plain text, such as "(Smith et al., 2020)", "(Lee, 2021a; Kim, 2018)", "[3]", "[1–3]" or a superscript number, become references on the next Refresh. So do references copied from another document without their hidden marker (Paste as text, a PDF, a web page). PRMA matches each one by its first author and year, narrowed by a second author or "et al.". It checks this document's own references first, which settles 2020a / 2020b and numbers, then a reference list pasted as text in the document, then your library.

- When PRMA is sure of the paper, the text becomes a reference and is rendered in the document's style.
- When it is not sure (several papers could match, or none), Refresh opens the **Pasted citations** dialog. For each citation, pick the paper (or search for it), or press **Leave as text**, which stops asking about it in this document. **Apply** makes the chosen ones references; **Not now** leaves everything as it is, and the next Refresh asks again. Style & Settings shows how many are waiting, with a button that opens the dialog.
- A citation written into the sentence, such as "Smith (2020) showed", is left alone: a reference would render as "(Smith, 2020)" and change the sentence.
- In Word, the dialog also offers to swap a reference list pasted as text for the managed bibliography (**Replace it with the bibliography**).
- In Excel, a cell holds one reference, at the end of its text, so a pasted citation in the middle of a cell is listed instead.

Notes:

- With a note style (Chicago full note), each reference goes in a footnote. Switching between a note style and an in-text one moves the references into or out of footnotes on the next refresh.
- Papers by the same author in the same year get 2020a and 2020b, in the order you first cite them.
- A paper that is not in your library, or has no author, shows as `[missing: KEY]` and is listed in the pane. Nothing is silently dropped.
- Each reference is a content control tagged `PRMA:CITE:` followed by the papers' Zotero keys, joined by `|`. The bibliography is tagged `PRMA:BIB`. Do not type inside them: a refresh rewrites their text.

## In PowerPoint

The same **PRMA** group appears on PowerPoint's **Home** tab, with the same buttons. Needs PowerPoint 16.64 or later on Mac (PowerPoint API 1.5); superscripts need 16.96 or later.

- **Add/Edit Reference.** Click inside a text box first. The reference goes at the cursor, in place of any selected text. With the cursor inside an existing reference, the picker opens with its papers.
- **Bibliography.** Adds a **References** slide at the end of the presentation, or shows the existing one. A long bibliography spills onto more slides, and spare ones are removed when it shrinks. If you move the reference slides, they stay where you put them.
- **Refresh** and **Style & Settings** work as in Word.

Notes:

- With a note style (Chicago full note), each reference is a superscript number, and that slide's notes go in a small text box along the bottom of the slide. Numbers start at 1 on each slide.
- PowerPoint has no content controls, so each text box keeps a hidden list of its references and their text (a shape tag, `PRMACITES`). Refresh finds each reference by that text. Retyping a reference's text, or typing inside it, makes refresh lose it, and it is dropped; if what is left still reads as a citation, refresh picks it up again as a pasted one. Delete a reference by deleting its text. Text inside groups is not searched for pasted citations, and superscript numbers are not found (PowerPoint's add-in API cannot read them).
- The add-in cannot write speaker notes: PowerPoint's add-in API has no access to them.

## In Excel

The same **PRMA** group appears on Excel's **Home** tab. Needs Excel API 1.7 (Excel 2019, Microsoft 365, or Excel on the web).

- **Add/Edit Reference.** Select a cell first (not while typing in it). The reference goes at the end of the cell's text, after a space, or fills an empty cell. A cell holds one reference, which can cite several papers. Select a cell that already has one to change its papers. Cells with formulas are refused.
- **Bibliography.** Adds a **References** sheet at the end of the workbook, with one entry per row under the title, or shows the existing one. You can rename or move the sheet.
- **Refresh** and **Style & Settings** work as in Word.

Notes:

- Excel's add-in API cannot format part of a cell, so references and the bibliography are plain text (no italics or superscripts).
- With a note style (Chicago full note), the full note goes in the cell: Excel has no footnotes.
- Numbered styles count references sheet by sheet in tab order, then row by row, then column by column.
- Each reference is a workbook name, `PRMA_CITE_…`, that refers to its cell (see **Formulas → Name Manager**), so it follows the cell when rows or columns are inserted or deleted, or the cell is cut and pasted. Its papers and last text are kept in the workbook's add-in settings. Retyping a reference's text, or deleting the cell, drops it on the next refresh; a citation still at the end of the cell's text is then picked up again as a pasted one. A copied cell, which loses the name, is picked up the same way. The References sheet's title cell is the name `PRMA_BIB`.

## Connecting

The install scripts (below) ask for your PRMA address, an API key (make one in PRMA under **Account → API keys**; a user key is enough) and the reference style for new documents, and build them into the installed add-in. Word, PowerPoint and Excel then start out connected, and connect again on their own if Office loses its storage. To change them, run the script again; Enter keeps each answer from the last install, which it reads back from the installed manifest. To install in Microsoft Office and LibreOffice together, whichever this computer has, with one set of questions, use `scripts/install_prma_references.sh` (or `scripts\install_prma_references.bat` on Windows).

Without the scripts (Word on the web, or a manifest installed by hand):

1. Make an API key in PRMA under **Account → API keys**.
2. In Word, PowerPoint or Excel, open **Home → PRMA → Style & Settings**. Paste the key, press **Save**, then **Test connection**.
3. To use a different PRMA than the one the add-in was installed from, type its https address under **Your PRMA address** before pressing **Save**. Empty means the installing PRMA.

How it is kept:

- The address and key are kept on this computer only, in the add-in's own storage. The key is sent only to that address. Word, PowerPoint and Excel keep separate storage; the install script fills each.
- The script puts them in the add-in's page addresses in the installed manifest, as `?prma_setup=` (base64url JSON of server, key and style), so that manifest copy is readable by you alone. Each page applies it when it differs from the one applied last, so a change made in **Style & Settings** lasts until the script is run again. PRMA's request log masks `prma_setup`. The help link (SupportUrl) does not carry it.
- **Style & Settings** shows what is saved: the address in use, the key as dots, and a line naming the address and the key's last four characters.
- The style is still saved in each document. A document without one takes the default style instead of asking (opening **Style & Settings** saves it in the document too). Picking a style (in the picker or in **Style & Settings**) makes it the default for the next new document.

A PRMA called from another address must be new enough to allow it (`AddinCors` in `app/core/middleware.py`); an older one shows "could not be reached".

## Installing

Office loads add-ins only over **https**, so the manifest must come from an https address.

### Hosted PRMA (normal use)

The hosted PRMA's manifest is at `https://<your PRMA address>/word/manifest.xml`. It already names that https address. If `server.public_url` is set, it uses that.

The quickest way is the install script in this folder. It downloads the manifest from your PRMA and installs it in Word, PowerPoint and Excel:

- **Mac:** in Terminal, `bash install_prma_office_addin.sh` (or with `https://<your PRMA address>` to skip that question). Use `bash` rather than `./`: a downloaded copy is not executable. It asks for the address, key and style, saves the manifest in each app's `wef` folder (below) and offers to close the open Office apps (unsaved changes in them are lost). It installs only in apps that have been opened at least once, because macOS makes an app's sandbox folder on first launch and a folder made by hand can stop the app from starting; open the missing app once and run the script again.
- **Windows:** `install_prma_office_addin.bat` (or with the address) (one file: a batch file that runs its PowerShell part). It asks for the address, key and style, saves the manifest in `%LOCALAPPDATA%\PRMA References` and registers it for your Windows account under `HKCU\Software\Microsoft\Office\16.0\WEF\Developer`, as Microsoft's own add-in tools sideload one. No administrator rights are needed. It can be double-clicked: the window stays open until a key is pressed. Restart Word, PowerPoint or Excel afterwards.

Either script with `uninstall` removes it. If Office keeps showing an old version of the add-in after an update, quit the Office apps and run the script with `clear-cache` (`bash install_prma_office_addin.sh clear-cache` on a Mac, `install_prma_office_addin.bat clear-cache` on Windows). It empties Office's add-in cache (on Windows, `%LOCALAPPDATA%\Microsoft\Office\16.0\Wef` and the old web view's cache), and the installed manifest connects the add-in again. To do it by hand instead:

- **Mac:** save the manifest into `~/Library/Containers/com.microsoft.Word/Data/Documents/wef/` for Word, `~/Library/Containers/com.microsoft.Powerpoint/Data/Documents/wef/` for PowerPoint, and `~/Library/Containers/com.microsoft.Excel/Data/Documents/wef/` for Excel (create the `wef` folder if it is missing). Quit and reopen the app. The PRMA group appears on the Home tab. If it does not, look under **Insert → Add-ins → My Add-ins → Developer Add-ins**.
- **Windows:** put the manifest in a folder, share that folder, and add its `\\computer\share` path in **File → Options → Trust Center → Trust Center Settings → Trusted Add-in Catalogs** with **Show in Menu** ticked. Restart Word, then go to **Insert → My Add-ins → Shared Folder**.
- **Word on the web:** **Home → Add-ins → More Add-ins → My Add-ins → Upload My Add-in**, then pick the manifest file.

### Local development (this Mac)

```bash
scripts/run.sh
```

```bash
scripts/word_dev.sh sideload
```

`word_dev.sh` puts an https front on the local PRMA at `https://localhost:25643`, with a certificate it makes in `~/.prma-word-dev-certs`. The first run asks macOS to trust it (a "PRMA Word dev CA" in your login keychain), which shows the password dialog once. To undo that, delete the CA in Keychain Access. With `sideload`, it also writes the manifest into Word's, PowerPoint's and Excel's `wef` folders. Keep it running while you use them, then quit and reopen the app.

## The store copy

The install scripts above sideload the add-in from your own PRMA (`/word/manifest.xml`), and that keeps working. For the Microsoft store (AppSource), the same pages are also served from the Firebase site `prma-references.web.app`, which is not anyone's PRMA:

- `scripts/build_office_site.sh` copies `static/word/`, the two scripts and the stylesheet it uses, and the `word` text from `config/language.yaml` into `extensions/gdocs-addon/site/`, at the same paths PRMA serves them at. It also writes the store manifest, `site/word/manifest.xml`, which has an add-in Id of its own (`STORE_ADDIN_ID` in `app/routes/word.py`), so a sideloaded PRMA and the store add-in can be installed together.
- Each copied page carries `<meta name="prma-standalone">`. There, the pane asks for a PRMA address instead of calling the host that serves it.
- The copy is generated and not committed. `firebase deploy` (run in `extensions/gdocs-addon/`) runs the build script first.
- The support page is `site/office.html`, and the privacy policy is `site/office-privacy.html`.

## Removing Adobe Acrobat's buttons

Adobe Acrobat adds its own PDF buttons to Word, PowerPoint and Excel ("Create and Share Adobe PDF" on Mac, the Acrobat tab on Windows). These scripts turn them off without uninstalling Acrobat. Run either one again with `restore` to bring them back. An Acrobat update may turn them on again; run the script again if so.

- **Mac:** `./remove_adobe_office_addins.sh`. Acrobat's startup add-ins (`linkCreation.dotm`, `SaveAsAdobePDF.ppam`, `SaveAsAdobePDF.xlam`) are moved out of Office's Startup folder into `~/Library/Group Containers/UBF8T346G9.Office/Disabled Adobe add-ins`. Nothing is deleted, and other startup add-ins (such as Zotero's) are left alone.
- **Windows:** `remove_adobe_office_addins.bat`. It sets the PDFMaker COM add-in's `LoadBehavior` to 0 for Word, PowerPoint, Excel and Outlook. Acrobat usually registers it for all users, so right-click the file and choose **Run as administrator**. Restart the Office apps afterwards.
