# PRMA References (browser extension)

PRMA References saves the paper on the page you are reading to Paper Reference Manager. It works in Chrome (and other Chromium browsers) and Firefox. You don't need desktop Zotero.

It is the [Zotero Connector](https://github.com/zotero/zotero-connectors) with one change: papers go to PRMA instead of desktop Zotero or zotero.org. So it finds things the way Zotero does. Zotero's site translators (about 700, kept up to date from Zotero's translator repository) read each page's metadata, DOI and PDF link. That includes Google Scholar and other result lists, where you pick the papers to save. The PDF is downloaded with your browser's cookies, so papers you can open through a library proxy or subscription are saved too.

## Install

Download the files from the latest **PRMA References** release: https://github.com/8529398670/PaperReferenceManagerAddons/releases (or build them yourself, see below).

**Chrome, Edge, Brave:**
1. Unzip `prma-connector-chrome.zip`, or use the `dist/prma-connector-chrome/` folder.
2. Open `chrome://extensions`, turn on **Developer mode** (top right), click **Load unpacked**, and pick the folder.
3. Keep the folder where it is: Chrome loads the extension from it each time. To update, replace the folder and click the reload arrow on the extension's card.

**Firefox:** open `prma-connector-firefox-signed.xpi` in Firefox (drag it onto a window, or use **Add-ons → gear → Install Add-on From File…**). It updates itself after that: Firefox checks the latest release for a newer version. Only the signed `.xpi` installs permanently. The unsigned one can only be loaded for testing, from `about:debugging` → **This Firefox** → **Load Temporary Add-on**, and it is gone after a restart.

## Settings

1. In PRMA, make an API key: **Account → API keys**. A user key is enough if you connected your own library.
2. Open the extension's settings: right-click its toolbar button → **Options** (Chrome) or **Manage Extension → Preferences** (Firefox).
3. Enter PRMA's address (for example `https://prma.example.org`) and paste the key. Both save as you type.
4. Click **Test connection**. It says which library your papers will go to.

Each person uses their own address and key. Nothing is built into the extension.

## Saving

Click the toolbar button, or press Ctrl+Shift+S, on an article page. Hover over the button to see what Zotero found (the translator it will use, or a plain web page). The paper, its notes, its PDF and a snapshot of the page go to PRMA, under one Zotero key each. The paper is searchable in PRMA seconds later. Saving a paper your library already has (the same DOI, or the same title once the site's name is cut off) makes no second copy: its PDF, snapshot and notes go to the paper already there, so saving again fetches a PDF the first save missed. The options under **Test connection** turn the PDF download, the snapshot, and the automatic keyword tags on or off.

Which library it goes to is decided by PRMA, the same way as for the Zotero plugin (`extensions/zotero/README.md`):
- your own ZoteroWebDAV library, if you connected one on PRMA's **Account** screen;
- otherwise the server's library, which needs `library.source: remote` and an **admin** key.

## Get missing PDFs

Some publishers (ScienceDirect, for one) give their PDFs only to a person's own browser, so PRMA's server cannot fetch them. Press **Get missing PDFs** on PRMA's Import screen, or right-click the toolbar button and pick it there. The page that opens lists the papers in your library that have a DOI but no PDF. Choose how many to do and press **Start**.

A scratch list has its own **Get missing PDFs** button, shown while any of its papers has a DOI but no PDF. Papers put on the list by reference have no copy on the scratch pad, so PRMA first fetches those itself, with their PDFs where it can. The page then lists only that list's papers. Their PDFs go to the scratch pad's copies and nothing joins your library; a paper that is already in your library gets its PDF there.

It opens each paper in a background tab, through your **Library proxy** if one is set, and saves it as the toolbar button would: PRMA puts the PDF under the paper it already has. Up to four papers are open at once, each from a different publisher (told apart by DOI prefix). Papers of one publisher go one at a time and open at least 20 seconds apart, so no publisher is asked faster than before; a run of one publisher's papers therefore gains little. A run takes as many papers as you choose, at most 50, and goes on only while the page stays open. ScienceDirect may show a small window while its PDF is prepared; it closes by itself. The paper's tab stays open until that window has finished.

It never answers a sign-in or a browser check, and leaves that tab open for you. A browser check sets only that publisher's papers aside for the run; a sign-in stops the run. Three failures in a row from one publisher set its other papers aside, and six in a row from any stop the run. Papers that failed are skipped next time unless you tick **Include papers that failed before**. The Result column says why a paper got no PDF.

After the extension's folder is updated, Chrome keeps running the old version until the extension is reloaded. The page notices that and shows **Reload the extension**, which does it and opens the page again.

The code is in `missing/`. PRMA's button only asks the extension to open the page (`prma-missing-bridge.js`), and only the PRMA address in the extension's settings may ask.

## Right-click menu

Right-click a page, a link, or selected text. These items are in the menu (Chrome groups all of an extension's items under its name). They are also under **Copy** when you right-click the toolbar button, where they act on the page you have open:
- **Copy Cit**: the in-text citation, for example `(Bodien et al., 2024)`, in PRMA's citation style.
- **Copy Ref**: the full reference in the same style.
- **Copy DOI**: the DOI in the selected text, else in the link under the pointer, else the page's own paper.
- **Copy DOI Link**: the same as a `https://doi.org/` address.
- **Copy Proxy Link**: that address through your **Library proxy**. With no DOI, it uses the link's or the page's own address.
- **Copy Title**: the title of the page's paper.

The first copy from the toolbar button makes the browser ask whether the extension may write to the clipboard.

A PDF open in the browser gives the extension no text, so its DOI is found only when the PDF's address has it.

Cit and Ref are made by PRMA from the paper in your library, so the paper must already be saved; if not, a small message says so. The result is copied to the clipboard and shown briefly at the bottom of the page.

## Google Docs, Slides and Sheets button

If you use PRMA's Google add-on (`extensions/gdocs-addon/`), the extension adds a PRMA button to the toolbar: after **Clear formatting** in Docs, **Add comment** in Slides and the zoom box in Sheets. It also adds a shortcut, Ctrl+Alt+C (Ctrl+Option+C on a Mac). Both open **Extensions → PRMA References → Add/Edit reference** for you. Right-click the button to pick another shortcut, which all three share. It only clicks through the menus: it reads nothing from the file and sends nothing anywhere.

It is the same code as `extensions/userscripts/prma-docs.user.js`, so with the extension installed you don't need Tampermonkey for it. If both are installed, only one button appears.

## DOI buttons and library highlighting

On article and search pages (publishers, Google Scholar, PubMed, Web of Science and the other sites listed in the script), the extension adds Sci-Hub and library-proxy buttons for each DOI. It also tints paper titles green if they are already in your PRMA library and orange if not, with a status badge on article pages. Saving a paper recolors it in place.

It uses the PRMA address and API key from the extension's settings, so there is nothing more to set up. The **DOI buttons** section of the extension's settings turns it all off or on, and sets your library's EZproxy `login?url=` prefix (blank turns the library button off). Changes apply to pages you open or reload afterwards. Clicking the status badge on an article page opens the same address, key and proxy settings.

It is the same code as `extensions/userscripts/doi-button.user.js`, with `prma-gm-shim.js` and `prma-gm-background.js` standing in for the userscript manager, so with the extension installed you don't need Tampermonkey at all. If the userscript is also installed, only one copy runs; uninstall it to avoid two sets of settings.

The extension never contacts desktop Zotero or zotero.org. It reads translators from `repo.zotero.org` (as the Zotero Connector does) and talks only to your PRMA and the pages you save from.

## Library proxy login for PRMA's Import screen

PRMA's Import screen can fetch paywalled PDFs through your library's EZproxy, the way Zotero's proxy setting does, using the session cookie EZproxy sets when you sign in. The extension keeps PRMA's copy of that cookie fresh: whenever it changes in your browser (you signed in to the library again), the cookies of the proxy's own domain are sent to PRMA (`POST /api/account/proxy/cookie`, with your API key). The proxy's domain is the **Library proxy** prefix in the extension's settings, less its `login.`. Nothing is sent without a PRMA address, key and proxy prefix, so blanking the prefix turns it off. No other site's cookies are read or sent. PRMA's **Account → Library proxy** shows when the cookie last arrived, and its **Test** button checks it still works.

## Look

The extension's own screens (its settings, the "Saving to PRMA" box on pages, the window for picking papers from a results list, and its dialogs) use PRMA's Wright State theme: green and gold, with PRMA's icon in the same colors (`theme/icon.svg` and `theme/icon-small.svg`; the app's own icon, `static/icon.svg`, stays blue). The colors live in `theme/*.css`, plain CSS that the build adds after Zotero's styles. Change them there; nothing in the patch needs touching.

## Releasing

1. Bump `VERSION`, then run `scripts/build_browser_connector.sh --sign`.
2. Make a GitHub release tagged `prma-connector-<version>` (the script prints the tag) and attach `dist/prma-connector-firefox-signed.xpi`, `dist/prma-connector-chrome.zip` and `dist/updates.json`. Mark it as the latest release: installed Firefox copies read `updates.json` from there.

## Building

```bash
scripts/build_browser_connector.sh
```

It needs git, node and npm, jq, perl, zip and rsvg-convert. It checks out the Zotero Connector at the commit in `UPSTREAM` into `.build/zotero-connectors/` (gitignored), applies `patches/prma.patch`, puts PRMA's icon in place of Zotero's (including on the toolbar button), adds `extensions/userscripts/prma-docs.user.js` as a content script for Google Docs, Slides and Sheets and `extensions/userscripts/doi-button.user.js` (with `prma-gm-shim.js` and `prma-gm-background.js`) as one for every page, and builds:

- `dist/prma-connector-chrome/` and `dist/prma-connector-chrome.zip`
- `dist/prma-connector-chrome-store.zip`, for the Chrome Web Store only
- `dist/prma-connector-firefox.xpi` (unsigned)

The version is upstream's release plus the build number in `VERSION`, for example `5.0.218.1`. The first three parts must stay upstream's. Zotero's translator repository chooses translators by them, and it sends none to a version it doesn't know.

### The Chrome Web Store build

`dist/prma-connector-chrome-store.zip` is the Chrome build without the Sci-Hub buttons, because the store bars extensions that enable unauthorized access to copyrighted content, unlisted ones included. `scripts/chrome_store_copy.py` removes them and stops the build if any mention is left. Every other build keeps them.

People who use the store extension can add the Sci-Hub buttons with `extensions/userscripts/doi-button.user.js`. It sees the store extension on the page and adds only those buttons.

The listing text, permission reasons and images are in `listing/`, and the privacy policy is `PRIVACY.md`.

### Signing for Firefox

Firefox only installs signed add-ons. Signing is done once per version, by one person, on addons.mozilla.org as an **unlisted** add-on. That is free, the add-on isn't listed publicly, and signing takes minutes. After that, anyone can install the signed `.xpi`.

1. Make an AMO account. Then go to **Developer Hub → Tools → Manage API Keys** and generate credentials.
2. Put them in `extensions/browser-connector/amo-key` (gitignored): the JWT issuer on line 1, the JWT secret on line 2.
3. Bump `VERSION`, because AMO signs each version only once.
4. Run `scripts/build_browser_connector.sh --sign`. It writes `dist/prma-connector-firefox-signed.xpi`.

## What the patch changes

All of it is in `patches/prma.patch`:

- `src/common/api.js` is rewritten. `createItem` posts to `POST /api/ingest/items`, `uploadAttachment` sends the file in 4 MiB pieces to `POST /api/ingest/file`, and `testConnection` asks `GET /api/ingest/target`. The key is sent as `Authorization: Bearer` from the background script and is never logged.
- `itemSaver.js` and `connector.js` always take the connector's "save to server" path and never call desktop Zotero on `127.0.0.1:23119`.
- `itemSaver.js` (`fetchAttachmentInPage`) and `messages.js` download a PDF from the page first, with the page's own cookies and origin, and fall back to the background download. Some publishers answer the page but refuse the extension's background request: their bot check sees a different request, or the translator's PDF link names another host of the same site behind the library proxy. Wiley through EZproxy is one example. The same path on the page's own host is tried too.
- `browserAttachmentMonitor_inject.js` (the ScienceDirect window) no longer answers messages meant for the background script, which made other saves and Get missing PDFs see empty replies.
- `pageSaving.js` tells the background when a save has ended and why it brought no PDF, for Get missing PDFs.
- `messages.js` and `gulpfile.js` make pages ask the background script for every save. Pages never get the key.
- The settings page has the PRMA address, key and Test connection in place of the zotero.org sign-in. Zotero-desktop-only options are hidden.
- The manifests and English strings say PRMA References, with its own Firefox id. The Google Docs integration is removed (PRMA has its own Google Docs add-on).
- `zotero_config.js` sets `CLIENT_NAME` to `PRMA`, so the toolbar tooltip, context menu and save window say "Save to PRMA" and "Saving to PRMA". Messages about desktop Zotero, zotero.org and Zotero's forums are reworded for PRMA, and the save window's error messages no longer link to zotero.org.
- Nothing is sent to zotero.org: reporting broken translators is off by default and hidden, and the settings page no longer offers to submit error reports or debug output. Translators still come from `repo.zotero.org`.
- `zotero.js` no longer signs out during upstream's one-time translator reset: it erased a PRMA key entered before a new Chrome install had finished downloading translators.

### Moving to a newer Zotero Connector

1. In `.build/zotero-connectors`, run `git fetch` and check out the new release tag.
2. Run `git submodule update --init`, then `git apply -3 ../../extensions/browser-connector/patches/prma.patch`. Fix any conflicts.
3. Write the patch back: `git diff -- . ':!icons' > ../../extensions/browser-connector/patches/prma.patch`.
4. Put the new commit in `UPSTREAM`, set `VERSION` to `1`, and rebuild.

## License

The Zotero Connector is free software under the GNU Affero General Public License v3, and so is PRMA References. Each build includes the license as `COPYING`. The source is this folder plus the upstream commit in `UPSTREAM`.
