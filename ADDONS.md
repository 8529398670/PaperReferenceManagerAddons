# PRMA add-ons

Every add-on for Paper Reference Manager, the version people have now, and what is waiting. Each person connects an add-on to their own PRMA with their own API key (**Account → API keys**).

Last checked: 2026-12-22.

## Versions

| Add-on | Works in | Version in this repository | Version people get | Status |
|---|---|---|---|---|
| [Browser extension](extensions/browser-connector/README.md) | Firefox | 5.0.218.17 | [5.0.218.17](https://github.com/8529398670/PaperReferenceManagerAddons/releases/tag/prma-connector-5.0.218.17) | Released, signed by Mozilla (unlisted), updates itself |
| [Browser extension](extensions/browser-connector/README.md) | Chrome, Edge, Brave | 5.0.218.17 | [5.0.218.17](https://github.com/8529398670/PaperReferenceManagerAddons/releases/tag/prma-connector-5.0.218.17) | Released as a zip, loaded by hand. The Chrome Web Store copy (unlisted, 5.0.218.14) is in Google's review since 2026-12-21 |
| [Google add-on](extensions/gdocs-addon/README.md) | Google Docs, Slides, Sheets | 10 | [10](https://workspace.google.com/marketplace/app/prma_references/1062862108013) | Published (unlisted), all three approved. Version 10 released 2026-12-21 |
| [Microsoft Office add-in](extensions/microsoft-office/README.md) | Word, PowerPoint, Excel | 1.0.4.0 | 1.0.4.0, from your own PRMA | Works through the install script. The Microsoft store listing is in certification since 2026-12-16 |
| [LibreOffice extension](extensions/libre-office/README.md) | Writer, Calc, Impress | 1.0.2 | [1.0.0](https://github.com/8529398670/PaperReferenceManagerAddons/releases/tag/prma-libreoffice-1.0.0) | Released on GitHub. Version 1.0.2 is not released |
| [Zotero plugin](extensions/zotero/README.md) | Zotero 7 to 10 | 1.0.7 | None | Never released. Build it from this repository |
| [DOI buttons userscript](extensions/userscripts/doi-button.user.js) | Tampermonkey and similar | 1.1.6 | 1.1.6 | Updates itself from this repository. Included in the browser extension. The Chrome Web Store copy has no Sci-Hub buttons; this script adds them beside it |
| [Google Docs, Slides and Sheets button userscript](extensions/userscripts/prma-docs.user.js) | Tampermonkey and similar | 1.6.0 | 1.6.0 | Updates itself from this repository. Included in the browser extension since 5.0.218.17 |

## Waiting

| Add-on | What | Waiting on |
|---|---|---|
| Microsoft Office add-in | Store listing for 1.0.4.0 | Microsoft's certification |
| Microsoft Office add-in | PowerPoint fix for number-only references, already in the copy PRMA serves | The store copy gets it at the next website deploy, after certification |
| Browser extension | Unlisted Chrome Web Store listing | Google's review, submitted 2026-12-21. It publishes itself when approved |
| Browser extension | Version 5.0.218.17 (Get missing PDFs for a scratch list and from several publishers at once, more copy items, the button in Google Slides and Sheets) in the Chrome Web Store | The review of 5.0.218.14, then an upload |
| LibreOffice extension | Version 1.0.2: chooses which list to search, reads the settings the install script saves | A GitHub release |
| Google add-on | Version 11: chooses which list to search | Publishing |
| Microsoft Office add-in | Choosing which list to search, already in the copy PRMA serves | The store copy gets it at the next website deploy, after certification |

## Where each version is set

| Add-on | File | Release |
|---|---|---|
| Browser extension | `extensions/browser-connector/VERSION` (the last number; the rest is Zotero Connector's version) | GitHub release `prma-connector-<version>`, marked latest |
| Google add-on | Apps Script version number (`npx @google/clasp list-versions` in `extensions/gdocs-addon/`) | Point the Marketplace deployment at the version, set it for all three add-ons in Marketplace SDK → App Configuration, then **Publish** under Store Listing |
| Microsoft Office add-in | `ADDIN_VERSION` in `app/routes/word.py` | Served by PRMA; Partner Center offer `prma-references` for the store |
| LibreOffice extension | `extensions/libre-office/description.xml` | GitHub release `prma-libreoffice-<version>`, never marked latest |
| Zotero plugin | `extensions/zotero/manifest.json` | None yet |
| Userscripts | `@version` at the top of each file | Pushing to `master` |

Update this page whenever a version changes, is released, or passes or fails a store review.
