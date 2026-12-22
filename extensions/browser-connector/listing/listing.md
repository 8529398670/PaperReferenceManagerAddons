# Chrome Web Store listing

Upload `dist/prma-connector-chrome-store.zip` (from `scripts/build_browser_connector.sh`), never `prma-connector-chrome.zip`. Visibility: **Unlisted**. Google reviews unlisted extensions under the same rules as public ones.

## Store listing

- **Name:** PRMA References
- **Category:** Tools
- **Language:** English
- **Icon:** `icon-128.png`
- **Screenshot (1280x800):** `screenshot-1-settings.png`
- **Homepage:** https://prma-references.5404097.org/
- **Support:** https://prma-references.5404097.org/support.html

**Description:**

> Save the paper you are reading to your own Paper Reference Manager (PRMA), with its metadata and PDF.
>
> Click the toolbar button on an article page, or on a results list to pick several papers. PRMA References finds the title, authors, DOI and PDF, and sends them to your PRMA library.
>
> It also shows which papers on a page are already in your library, adds a button that opens a paper through your own library's proxy, copies a DOI, link, citation or reference from the right-click menu, and adds a button to Google Docs for the PRMA References add-on.
>
> You need your own PRMA server and an API key from it (Account → API keys). Enter both in the extension's options.
>
> Built from the open-source Zotero Connector (GNU AGPL v3). Not affiliated with or endorsed by Zotero. Source code: https://github.com/8529398670/PaperReferenceManagerAddons

## Privacy tab

- **Privacy policy:** https://github.com/8529398670/PaperReferenceManagerAddons/blob/master/extensions/browser-connector/PRIVACY.md
- **Single purpose:** Save research papers from web pages to the user's own Paper Reference Manager library, and show which papers are already in it.

| Permission | Justification |
|---|---|
| Host permissions (all sites) | Papers are published on thousands of sites. The extension reads the page's metadata and PDF link there, downloads the PDF, and connects to the PRMA server address the user enters. |
| `tabs` | Shows in the toolbar button what can be saved from the current tab, and opens papers in tabs for "Get missing PDFs". |
| `contextMenus` | Adds the save items and the copy items (citation, reference, DOI, links, title) to the right-click menu. |
| `cookies` | Downloads PDFs with the user's existing access to the site, and passes the sign-in cookies of the library proxy the user set to the user's own PRMA server. |
| `scripting` | Runs the packaged scripts that read a page's metadata and show the saving window. |
| `offscreen` | Hosts the sandboxed page that runs the translators. |
| `webRequest` | Detects PDFs and citation files as they load, and recognizes library proxies. |
| `declarativeNetRequest` | Sets request headers when downloading a paper's files, and opens citation files in the extension. |
| `webNavigation` | Notices when a tab moves to a new page, so the button matches it. |
| `storage` | Keeps the user's settings. |
| `management` (optional) | Lists other extensions in an error report, only if the user allows it. |
| `clipboardWrite` (optional) | Copies what the user picked from the toolbar button's Copy menu, or a link without the library proxy, to the clipboard. |

- **Remote code** (the dashboard did not ask on 2026-12-21; use this if it does): Yes. Zotero's translators, the site-specific rules for reading a page's metadata, are downloaded from repo.zotero.org. They run only inside a sandboxed page (`translateHost/translateHost.html`) with no access to extension APIs.
- **Data collected:** authentication information (the PRMA API key and library proxy cookies), web history (addresses of saved pages), and website content (paper metadata, PDFs and snapshots). All of it goes only to the PRMA server the user enters.

## Notes for the reviewer

Give a demo PRMA address and a reviewer key in the **Test instructions** tab. Never put the key in this file.
