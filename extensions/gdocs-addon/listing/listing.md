# Google Workspace Marketplace listing: PRMA References

Fields for the Marketplace SDK **Store Listing** page. Paste each block as it is.

## App name

```
PRMA References
```

## Short description (max 200 characters; this one is 200)

```
Cite papers from your own Paper Reference Manager library in Google Docs™, Slides™ and Sheets™, and build the bibliography in any CSL style. You connect your own server. Nothing goes to the publisher.
```

## Detailed description (max 16000 characters, plain text)

```
PRMA References lets you cite papers from your own Paper Reference Manager (PRMA) library while you write in Google Docs™, Google Slides™ and Google Sheets™, and builds the bibliography from those references.

Features

- Add or edit a reference. Search your library by title, author or DOI, pick one or more papers, and insert the reference at the cursor. Put the cursor inside an existing reference to edit it.
- Insert a bibliography. Place the bibliography at the cursor, or bring an existing one up to date.
- Refresh references. Render every reference and the bibliography again, for example after moving or deleting references so that numbered styles renumber. Papers that could not be cited are listed.
- Reference styles. Choose any reference style your PRMA offers and change it at any time. Everything re-renders. The style is saved with the document and shared by everyone who uses the add-on on it.
- Note styles. With a note style such as Chicago full note, each reference goes in a footnote. Switching between a note style and an in-text style moves the references on the next refresh.
- Tabs. Every tab of a tabbed document is handled, and references are numbered in tab order.

In Google Slides™

- Click inside a text box and add a reference in the same way. The bibliography goes on its own slide at the end, and continues on more slides when it is long.
- With a note style, each reference is a superscript number and the slide's notes are along its bottom.
- Tables and speaker notes are not supported.

In Google Sheets™

- Select a cell and add a reference: it goes at the end of the cell's text. One reference per cell; it can cite several papers.
- The bibliography goes on its own References sheet, one entry per row.
- References are numbered sheet by sheet, then row by row. Formula cells are left alone.

How to connect

1. In your Paper Reference Manager, make an API key under Account, API keys. A user key is enough.
2. In Google Docs™, Google Slides™ or Google Sheets™, open Extensions, PRMA References, Style & settings.
3. Enter your PRMA's address (the https address you open it at) and paste the key.
4. Press Save, then Test connection.

Your data stays with you

PRMA References has no server of its own. Each person connects the add-on to their own Paper Reference Manager server with their own API key. The references are rendered by your server, and the requests go directly from your browser to your server. Nothing about your documents, your library or your key is sent to the publisher or to any third party.

Your server address and API key are kept in the add-on's own storage for your account, never in a document. Other people who use the add-on on the same document cannot see them, and Forget removes them at any time.

Requirements

A Paper Reference Manager server that is reachable over https from your browser, and an API key for it.

Support

Questions and bug reports: https://prma-references.5404097.org/support.html
Privacy policy: https://prma-references.5404097.org/privacy.html
Terms of service: https://prma-references.5404097.org/terms.html

Google Docs™, Google Slides™ and Google Sheets™ are trademarks of Google LLC.
```

## Category

Productivity. (Education is the alternative, but the main audience is anyone writing with references, so Productivity fits better.)

## Pricing

Free.

## Links and contact

| Field | Value |
| --- | --- |
| Terms of Service URL | https://prma-references.5404097.org/terms.html |
| Privacy Policy URL | https://prma-references.5404097.org/privacy.html |
| Support URL | https://prma-references.5404097.org/support.html |
| Developer website | https://prma-references.5404097.org/ |
| Developer name | PRMA References |
| Developer email | banjo.kazooie.2955@gmail.com |

## Graphics

- App icons: `icon-32.png` (32x32) and `icon-128.png` (128x128), in this folder. The 48x48 and 96x96 slots take `icon-128.png` scaled down.
- Card banner: `banner-220x140.png` (220x140), in this folder.
- Screenshots (1280x800), in this folder: `screenshot-1-picker.png`, `screenshot-2-sidebar.png`, `screenshot-3-cited.png`, `screenshot-4-slides.png`, `screenshot-5-sheets.png`. Marketplace asks for at least one, at 1280x800 or 640x400.

## OAuth verification justification

Scopes are in `src/appsscript.json`. Paste the text under each scope into the verification form.

### https://www.googleapis.com/auth/documents.currentonly (non-sensitive)

Lets the add-on read and change only the document it runs in, through DocumentApp: the cursor, inserting references and the bibliography, and the document's style property.

### https://www.googleapis.com/auth/drive.file (non-sensitive)

Lets the add-on open, through the Docs REST API (advanced Docs service), only files the person chose. The first command in a document opens Google's Picker pre-set to that document (`setFileIds`, Access.html); choosing it grants access to that one file. The REST API is needed for named ranges, footnotes, tabs and one atomic `batchUpdate` per refresh. Until 2026-12-12 the add-on used the broad `documents` scope; Google's review asked for this narrower pair.

### https://www.googleapis.com/auth/presentations.currentonly (Google Slides)

Lets the add-on read and change only the presentation it runs in, through SlidesApp: the cursor, inserting references and the references slide, and the presentation's style property.

### https://www.googleapis.com/auth/spreadsheets.currentonly (Google Sheets)

Lets the add-on read and change only the spreadsheet it runs in, through SpreadsheetApp: the current cell, inserting references and the References sheet, the named ranges that mark each reference, and the spreadsheet's style property.

### https://www.googleapis.com/auth/script.container.ui

The add-on shows its own user interface inside Google Docs, Google Slides and Google Sheets: a sidebar (Style & settings) and dialogs (the reference picker, and a small progress dialog while references are refreshed). Showing a sidebar or dialog in the document that contains the add-on requires this scope. It gives no access to any user data.

## Demo video script

Length: 60 to 90 seconds. Record the browser window at 1080p, with the Google account's address bar visible. Narrate or add captions. Upload to YouTube as Unlisted and give Google the link.

Use a test PRMA server and a test API key, and blank out the server address and key in the recording (or use a throwaway demo server). Do not show a real library address.

| Time | Shot | Scope shown |
| --- | --- | --- |
| 0:00 to 0:10 | Open a new Google Doc and open Extensions, PRMA References. Run any command. The consent screen appears. Zoom on the app name "PRMA References", the requesting account, and the two scopes listed ("See, edit, create, and delete all your Google Docs documents", and "Display and run third-party web content in prompts and sidebars inside Google applications"). Press Allow. | Both (consent) |
| 0:10 to 0:20 | Open Extensions, PRMA References, Style & settings. The sidebar opens at the side of the document. | script.container.ui |
| 0:20 to 0:32 | In the sidebar, enter the test server address and API key, press Save, then Test connection. The sidebar shows the connection works. Say that the address and key stay in the user's own add-on storage and nothing goes to the publisher. | script.container.ui |
| 0:32 to 0:48 | Type a sentence in the document. Open Extensions, PRMA References, Add/Edit reference. The picker dialog opens. Search, click a paper, press Enter. | script.container.ui |
| 0:48 to 0:58 | The reference appears at the cursor in the document, in the chosen style. | documents |
| 0:58 to 1:08 | Open Extensions, PRMA References, Insert bibliography. The bibliography appears at the cursor. | documents |
| 1:08 to 1:20 | In the sidebar, switch the reference style (for example to a numbered style, or Chicago full note). The references and bibliography re-render, and with a note style the references move into footnotes. | documents (footnotes, named ranges) |
| 1:20 to 1:30 | Close with a view of the finished document, and say that the add-on reads and writes only the open document, and nothing else. | documents |
