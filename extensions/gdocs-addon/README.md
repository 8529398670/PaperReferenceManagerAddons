# PRMA References (Google Docs, Google Slides and Google Sheets add-on)

Cite papers from your Paper Reference Manager library while you write in Google Docs, Google Slides or Google Sheets, and build the bibliography from them. It does what the Word add-in (`extensions/microsoft-office/README.md`) does, in the same way. References are rendered by the same `POST /api/cite/document` call and the same CSL styles in `config/citation-styles/`.

It is a Google Workspace **Editor add-on**. It carries no PRMA address: each person points it at their own Paper Reference Manager. That PRMA must be reachable over https from the person's browser, and it must be new enough to allow the add-on (see "How it works").

## Using it

The add-on adds **Extensions → PRMA References** to Google Docs:

- **Add/Edit reference.** The first time in a document, it asks for the reference style. The style is saved with the document, and everyone who uses the add-on on it shares that style. Then a picker opens on the papers you added most recently. Type to search by title, author or DOI. **Search in**, above the search box, limits the picker to one of your lists, scratch lists included; Docs, Slides and Sheets share the last one used. A scratch paper can be cited without importing it. If it later leaves every scratch list without being imported, Refresh marks its citation as missing. Click papers to add them to the reference, then press Enter. To edit a reference, put the cursor inside it (or just after it) first.
- **Insert bibliography.** Puts the bibliography at the cursor, in its own paragraph. If the document already has one, it brings it up to date.
- **Refresh references.** Renders every reference and the bibliography again. It also lists papers that could not be cited, and picks up citations written as plain text (see below). Press it after moving or deleting references, so numbered styles renumber.
- **Style & settings.** Opens a sidebar where you change the style (everything re-renders), refresh, open the pasted citations dialog, and connect to PRMA. Before connecting, the list shows the styles shipped with the add-on, and the one you choose is saved for later; once connected, it shows your PRMA's styles.

Notes:

- With a note style (Chicago full note), each reference goes in a footnote. Switching between a note style and an in-text one moves them on the next refresh.
- A paper that is not in your library, or has no author, shows as `[missing: KEY]`.
- Each reference is a **named range** called `PRMA:CITE:` followed by the papers' Zotero keys, joined by `|`. The bibliography is named `PRMA:BIB`. Don't type inside them: a refresh rewrites their text.
- A list of keys longer than a range name can hold (256 characters) is kept in a document property instead.
- Copying references into another document copies only their text, because named ranges don't survive copy and paste. The next refresh picks the copies up again as pasted citations.
- Every tab of a tabbed document is handled. References are numbered in tab order.

### Pasted citations

Citations pasted as plain text, such as "(Smith et al., 2020)", "(Lee, 2021a; Kim, 2018)", "[3]", "[1–3]" or a superscript number, become references on the next refresh. So do references copied from another document. PRMA matches each one by its first author and year, narrowed by a second author or "et al.". It checks this document's own references first, then a reference list pasted as text in the document, then your library.

- When PRMA is sure of the paper, the text becomes a reference and is rendered in the document's style.
- When it is not sure (several papers could match, or none), the text is left alone. Refresh then opens a **Pasted citations** dialog, and **Check pasted citations** in **Style & settings** opens it again. It reads the document afresh and shows a card for each such citation, with the papers it may be (a single candidate is already picked) and a search box for finding another. Pick a paper for each citation, or tick **Leave as text** to stop asking about it in this document. **Apply** makes every fully picked citation a reference in one go and re-renders the document; the others stay as they are. **Not now** closes the dialog and changes nothing. If a reference list is pasted as text in the document, the dialog says so.
- A citation written into the sentence, such as "Smith (2020) showed", is left alone: a reference would render as "(Smith, 2020)" and change the sentence.

### In Google Slides

The menu, the picker, the styles and the connection are the same as in Docs, and one saved address and key serves both. What differs:

- Click inside a text box first. With a box selected and no cursor in it, the reference goes at the end of its text. Tables, charts and speaker notes are not supported.
- **Insert bibliography** adds a references slide at the end. A long bibliography continues on more slides after it, and spare ones are removed when it shrinks. Move the slides wherever you like.
- With a note style, each reference is a superscript number, and the slide's notes are in a small text box along its bottom. Numbers start at 1 on each slide.
- References are numbered slide by slide, and on a slide from the top, then from the left.
- Slides has no named ranges. Each text box's references are kept in a document property, `prma.box.<object id>`, with the exact text last written, and a refresh finds them by that text. Retyping a reference's text turns it back into plain text. A duplicated slide or a copied presentation loses the properties; the next refresh picks its references up as pasted citations.
- The add-on finds its own boxes by their alt text titles: `PRMA references`, `PRMA references title` and `PRMA notes`. Leave those as they are.
- For some seconds after a write, Google can give the next script an old copy of the presentation. The add-on recognises one by the text it last wrote and waits for the new copy, so a refresh right after an insert can take a few seconds longer.
- There is no file chooser on first use: `presentations.currentonly` covers the open presentation.

### In Google Sheets

It works like the Excel add-in (`static/word/excel.js`). The menu, the picker, the styles and the connection are the same as in Docs. What differs:

- Select a cell first. A new reference goes at the end of its text, and a cell holds one reference, which can cite several papers. With the cell of a reference selected, **Add/Edit reference** edits it. A formula cell is refused.
- **Insert bibliography** adds a **References** sheet at the end: a title in A1, then one entry per row. It is found by the named range `PRMA_BIB`, so you can rename or move the sheet.
- References are numbered sheet by sheet in tab order, then row by row, then column by column.
- Italic and bold are kept. A Sheets cell has no superscript or small caps, so those are written as plain text. A note style puts the full note in the cell.
- Each reference is a named range `PRMA_CITE_<random>` on its cell, and the papers it cites are in the document property `prma.cell.<name>`, with the exact text last written. Inserting or deleting rows and columns moves the names with their cells. When a reference's text is gone (deleted, retyped, or sorted into another cell), its name is removed, and the next refresh picks the text up as a pasted citation.
- A pasted citation becomes a reference only at the end of a cell that has none yet.
- There is no file chooser on first use: `spreadsheets.currentonly` covers the open spreadsheet.

## Connecting

1. Make an API key in your PRMA under **Account → API keys**. A user key is enough.
2. In Google Docs, open **Extensions → PRMA References → Style & settings**.
3. Enter your PRMA's address, the https address you open it at, with nothing after the host name or port. Paste the key.
4. Press **Save**, then **Test connection**.

The address and key are kept with your Google account, in this add-on's own user storage, so they are there in every document. They never go into a document. Other people who use the add-on on the same document can't see them, and they each connect to their own PRMA. **Forget** removes both.

## Building and installing

The code is in `extensions/gdocs-addon/src/`. `scripts/gdocs_addon.sh` builds it into `extensions/gdocs-addon/build/`, adding `Strings.js`, which is the `gdocs:` block of `config/language.yaml`, and `Styles.js`, the usable styles in `config/citation-styles/`. `clasp` uploads the build. Nothing in it names a PRMA server.

### One-time setup

1. Turn on the Apps Script API for your Google account at https://script.google.com/home/usersettings.
2. Sign in to clasp. This opens a browser:

   ```bash
   npx @google/clasp login
   ```

3. Create the Apps Script project. This writes `extensions/gdocs-addon/.clasp.json`, which is not committed:

   ```bash
   cd extensions/gdocs-addon && npx @google/clasp create --type standalone --title "PRMA References" --rootDir build
   ```

4. Build and upload:

   ```bash
   scripts/gdocs_addon.sh push
   ```

After a change, run `scripts/gdocs_addon.sh push` again.

### Trying it yourself (test deployment)

In the Apps Script editor (`npx @google/clasp open`), go to **Deploy → Test deployments → Editor add-on**. Add a test with "Installed and enabled" and pick a Google Doc, then press **Execute**. The doc opens with **Extensions → PRMA References**. The first command asks you to authorise the add-on. A test deployment works only for you, and only on the doc you picked.

### Letting other people use it (Marketplace listing)

Google only lets an add-on run for other accounts once it is published on the Google Workspace Marketplace. Until Google approves the listing, only the test deployment above works, and only for you.

A publisher with a consumer @gmail.com account can only publish with **Public** visibility. The **Unlisted** option just keeps the add-on out of Marketplace search, so people need the link. Either way, Google reviews the app before it goes live, and that takes days to weeks.

The publishing account is banjo.kazooie.2955@gmail.com, and the Cloud project is `prma-citations`.

1. **Cloud project.** In the Apps Script editor, go to **Project Settings → Google Cloud Platform project** and switch the script to the `prma-citations` project's number.
2. **Website.** The home page, privacy policy and terms are in `extensions/gdocs-addon/site/` and are hosted by Firebase Hosting at https://prma-references.5404097.org/ (a custom domain on the Firebase site `prma-references`; the same files are also at https://prma-references.web.app/, which the Microsoft store add-in uses). Google's OAuth review rejects a homepage on a shared host such as `web.app`, so the Docs add-on's links must use the custom domain, which is verified as a Search Console Domain property for `5404097.org` (DNS records in Cloudflare: a DNS-only CNAME to `prma-references.web.app`, Firebase's `_acme-challenge` TXT, and the `google-site-verification` TXT on the apex). To publish a change, run this from `extensions/gdocs-addon/`:

   ```bash
   npx firebase-tools deploy --only hosting --project prma-citations
   ```

3. **Google Auth Platform.** In the Cloud project, set up the branding and audience:
   - User type **External**.
   - App home page https://prma-references.5404097.org/, privacy policy https://prma-references.5404097.org/privacy.html, terms https://prma-references.5404097.org/terms.html.
   - Authorized domain `5404097.org`.
   - Add the scopes from `src/appsscript.json`.
4. **OAuth verification.** Google counts `script.container.ui` as sensitive, so the app must be verified before the listing can be approved. Google checks the brand (name, logo, domains) and then reviews the sensitive scope. The review needs a demo video and a justification for each scope. Both are in `extensions/gdocs-addon/listing/listing.md` (sections "OAuth verification justification" and "Demo video script"). While it is unverified, people see an "unverified app" warning when they authorise it.
5. **Marketplace SDK app configuration.** Enable the **Google Workspace Marketplace SDK**. Under **App Configuration**, choose **Editor add-on → Docs add-on**, **Slides add-on** and **Sheets add-on**, and give each the same script ID and the version number of a deployment. Adding an integration to the published listing needs a new review. Make the deployment with **Deploy → New deployment → Add-on** in the Apps Script editor.
6. **Store listing.** Under **Store Listing**, paste the fields from `extensions/gdocs-addon/listing/listing.md` (name, descriptions, category, links, contact). Upload the icons (`icon-32.png`, `icon-128.png`) and the card banner (`banner-220x140.png`) from `extensions/gdocs-addon/listing/`, and add screenshots.
7. **Visibility.** Set visibility to **Public** (required for a @gmail.com publisher), and choose **Unlisted** if you want it out of search. Submit for review.

After approval, share the listing's link. Each person installs it from there and connects it to their own PRMA, with their own API key. After a code change, make a new deployment version, then update the version number under App Configuration.

## How it works

- **Who calls PRMA.** The calls to PRMA come from the add-on's pages (the picker, the sidebar, and a small progress dialog), in the person's browser. Apps Script does not make them.
  - Apps Script could only reach addresses fixed in the published add-on's manifest (`urlFetchWhitelist`), and here every person has their own PRMA.
  - So the menu's **Refresh references** and **Insert bibliography** open a small dialog that does the work and closes itself.
- **What PRMA allows.** PRMA lets those pages in with one narrow CORS rule (`AddinCors` in `app/core/middleware.py`, shared with the Word add-in):
  - only https page origins (Google's is `https://…-script.googleusercontent.com`);
  - only the six read-only routes the add-on uses;
  - only with an API key, never with cookies.

  A PRMA older than this rule shows "could not be reached".
- **A refresh** goes in three steps:
  1. Apps Script reads the references (`docClusters`).
  2. The page asks PRMA to render them (`POST /api/cite/document` with `format: "runs"`, so nothing parses HTML in Apps Script).
  3. Apps Script writes the reply back (`applyRender`). If the document changed in between, or the references first had to move into or out of footnotes, the page simply asks again.
- **Files:**
  - `src/Main.js`: the menu and its commands. `onOpen` runs before anything is authorised, so the menu labels come from the bundled strings.
  - `src/Api.js`: each person's PRMA address and key (user properties), and the functions the pages call through `google.script.run`.
  - `src/Host.js`: which editor the add-on is running in, and that editor's functions and text.
  - `src/Slides.js`: the presentation model, with SlidesApp only.
  - `src/Sheets.js`: the spreadsheet model, with SpreadsheetApp only.
  - `src/Doc.js`: the document model.
    - DocumentApp finds the cursor, and a unique marker is put there.
    - The Docs REST API (the advanced Docs service) finds that marker's index, reads the named ranges, footnotes and tabs, and writes each refresh as one `batchUpdate`.
  - `src/Client.html`: what the pages share, including the calls to PRMA and the refresh.
  - `src/Picker.html`, `src/Sidebar.html`, `src/Work.html`, `src/Style.html`: the pages.

## Website

A small static website for the add-on (home page, privacy policy, terms of service and support links, as needed for Google OAuth verification and the Marketplace listing) is in `extensions/gdocs-addon/site/`. It is served from Firebase Hosting at https://prma-references.web.app/. Its pages link to each other with relative links only.
