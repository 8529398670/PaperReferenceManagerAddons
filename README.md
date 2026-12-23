# Paper Reference Manager (PRMA)

A self-hosted research library: your papers, their full text, reading lists, citations and the literature around them, in one web app. It does what Zotero does for keeping papers, then goes further: it finds the papers you are missing, links each paper's code and datasets, crops its figures, screens it against your review criteria, and cites from it in Word, Google Docs, Google Slides and LibreOffice.

There is no index to rebuild and no pipeline to run. A paper is searchable seconds after you save it, and everything worked out from it (its citation network, methods, code and dataset links, figures, screening) fills in by itself, one paper at a time, showing as pending until it is ready.

The full feature list, and how each one replaced the old app, is in [docs/FEATURES.md](docs/FEATURES.md).

## What is in this repository

| Folder | What it is |
|---|---|
| `app/` | The server: Python, Starlette + uvicorn, one encrypted SQLite database |
| `static/` | The web app (plain JS, Bootstrap 5) and the Word add-in's pages |
| `config/` | `config.example.yaml`, UI text (`language.yaml`), citation styles, LLM prompts, screener rules, generated API and MCP docs |
| `scripts/` | Run the server locally, print login links, build the add-ons, install them (`install_prma_references.sh` / `.bat`) |
| `docker/` | Hardened Dockerfiles for the server and the optional worker, and the scripts that run them |
| `extensions/browser-connector/` | **PRMA References**, a browser extension (Chrome, Firefox) that saves the paper you are reading. See its [README](extensions/browser-connector/README.md) |
| `extensions/microsoft-office/` | **PRMA References** for Word, PowerPoint and Excel (Mac, Windows, web). See its [README](extensions/microsoft-office/README.md) |
| `extensions/gdocs-addon/` | **PRMA References** for Google Docs, Google Slides and Google Sheets. See its [README](extensions/gdocs-addon/README.md) |
| `extensions/libre-office/` | **PRMA References** for LibreOffice (text documents, spreadsheets, presentations). See its [README](extensions/libre-office/README.md) |
| `extensions/zotero/` | **PRMA References** for Zotero, sends papers from desktop Zotero to PRMA. See its [README](extensions/zotero/README.md) |
| `extensions/userscripts/` | DOI buttons with "already in your library" highlighting, and a toolbar button for Google Docs, Slides and Sheets |
| `docs/` | The feature list |

Every add-on's current version and store status is in [ADDONS.md](ADDONS.md).

## Features at a glance

- **Library.** Your papers kept on the server (records in the database, PDFs on disk), or read live from a Zotero folder. Import from and export to Zotero (Zotero RDF with files), BibTeX and CSL JSON. Each person can have their own library.
- **Search.** Full text with a boolean grammar (`AND`, `OR`, `NOT`, `-term`, `"phrase"`), relevance ranking, and fuzzy title search that forgives typos or takes a pasted DOI.
- **Paper screen.** Abstract, the text split on its headings, code and dataset links, citations, figures, summaries, and each processing stage's state.
- **Lists.** Numbered, reorderable reading lists with tags, notes, custom columns, tiers, undo/redo, version history, CSV import and export, reference import (paste, `.docx`, `.txt`), live updates across tabs and people, and an optional two-way Google Sheets mirror.
- **Missing papers.** The papers your library cites, or that cite it, that you do not have yet, from OpenAlex. Ranked by connections, with a citation-graph crawl and saved searches.
- **Code, Datasets and Figures screens.** Repositories (with GitHub and OSF details), datasets and their papers, and figure crops with method-figure matching and picks.
- **Review.** A per-paper screener with editable rules, extracted fields with the sentence each came from, and the missing pool screened on its abstracts.
- **Summaries.** Optional LLM summaries per paper section (Claude, OpenAI or Gemini), only when asked, with a rollup to `.xlsx`.
- **Citing.** CSL citations and bibliographies in Word, Google Docs, Google Slides, Google Sheets and LibreOffice, from the styles in `config/citation-styles/`.
- **Accounts.** No open signup: admins hand out login links or invite links. Roles, API keys, two-factor sign-in, sessions, activity log, backups.
- **API and MCP.** Every screen's data is on the HTTP API, and most of it is an MCP tool, so agents can search, edit lists and run the screener. See [config/api.md](config/api.md) and [config/mcp.md](config/mcp.md).

## Installing the add-ins

To cite from Word, PowerPoint, Excel or LibreOffice, run `scripts/install_prma_references.sh` (Mac, Linux) or `scripts\install_prma_references.bat` (Windows) from this repository. It finds Microsoft Office and LibreOffice, asks once for your PRMA's address, an API key (PRMA → **Account → API keys**) and the reference style for new documents, and installs PRMA References in each. Each one also has its own script: `extensions/microsoft-office/install_prma_office_addin.*` and `extensions/libre-office/install_prma_libreoffice.*`.

## Running it

### Locally

Needs Python 3.

```bash
scripts/run.sh
```

The first run creates `.venv`, writes `config/config.yaml` and `config/secret.key`, and starts the server on `http://127.0.0.1:25620`. The log streams in that terminal, and Ctrl-C stops it. Running it again from another terminal stops the first copy and takes over.

Then, in another terminal, print a login link for the owner:

```bash
scripts/login.sh
```

Other useful commands:

```bash
scripts/run.sh stop
```

```bash
scripts/run.sh manage list-users
```

```bash
scripts/run.sh manage create-login --name "Grace" --role user
```

```bash
scripts/run.sh manage create-key --user-id 1 --name "Connector"
```

```bash
scripts/run.sh manage paths
```

`scripts/run.sh manage --help` lists every admin command: users, keys, invites, backups and restore, key rotation, library import, export and verification, and the logs.

A local run is a plain process with your permissions. Use Docker for anything long-lived or reachable from the internet.

### With Docker

```bash
docker/run.sh
```

It builds the image, runs one hardened container (read-only filesystem, dropped capabilities, pid and memory limits) and waits until it is healthy. The first run writes `config/config.yaml` and stops so you can look it over. Everything about the container comes from the `docker:` section of that file; nothing is read from the environment.

```bash
docker/update.sh
```

pulls the latest `master` (fast-forward only) and redeploys. `docker/logs.sh`, `docker/restart.sh`, `docker/restore.sh` and `docker/rotate-key.sh` do what their names say.

### The optional worker

Figure crops (doclayout-yolo) and OCR for PDFs without usable text run in a separate worker, in its own venv because the ML packages want Python 3.10 to 3.12:

```bash
scripts/run.sh worker
```

In Docker it is its own container, built from `docker/Dockerfile.worker`. Without a worker, figures and OCR show as "not available" and nothing else waits.

## Configuration

Everything is in one file, `config/config.yaml`, which is gitignored. [config/config.example.yaml](config/config.example.yaml) lists every setting with its default and what it does. Each key is marked `[live]` (applies within seconds), `[restart]`, or `[scripts]` (read by `docker/run.sh` only). The owner can also change most settings from the Settings screen.

The secret key is in `config/secret.key` (mode 0600, never committed, never baked into an image). Back it up together with the app directory: the database cannot be read without it.

Settings worth knowing first:

- `server.public_url`: the address people open PRMA at, so login and API-key links are right behind a reverse proxy.
- `library.source`: where the server's library comes from: `native` (kept on this server), `local` (a Zotero folder, read only) or `remote` (a ZoteroWebDAV server).
- `enrich.github_token`, `enrich.osf_token`: let PRMA describe linked repositories.
- `llm:`: provider, model and key for summaries.

```bash
scripts/run.sh config check
```

validates the file in use.

## Getting papers in

- **PRMA References** (`extensions/browser-connector/`): click its button on an article page. It uses Zotero's site translators, so it reads the same metadata, DOI and PDF Zotero would, through your own library proxy or subscription.
- **Zotero plugin** (`extensions/zotero/`): forwards every new paper from desktop Zotero.
- **Zotero export**: Library screen → Zotero → Import, with the `.zip` Zotero writes for Export Library (Zotero RDF, with files).

Each needs an API key from **Account → API keys** in PRMA. Every person enters their own PRMA address and key; none is built into any add-on.

## Building the add-ons

```bash
scripts/build_browser_connector.sh
```

```bash
scripts/build_zotero_plugin.sh
```

```bash
scripts/gdocs_addon.sh
```

```bash
scripts/build_libreoffice_ext.sh
```

The builds land in `dist/`. Each add-on's README covers installing, releasing and signing. The Word add-in needs no build: PRMA serves it, and its manifest is at `/word/manifest.xml`.

## Development

- `python -m app` is the entry point. `app/main.py` builds the app; `app/routes/` holds the HTTP routes and `app/mcp/` the MCP server.
- The API and MCP docs are generated from the code. After changing a route or a tool, run `scripts/api_docs.sh`; a test fails until the docs match.
- All UI text is in `config/language.yaml`.
- Tests are in `app/tests/` (`python -m unittest discover app/tests`). The full suite takes over ten minutes, so run the tests for the part you changed.
- `.skill-origin.yaml` records the template this app was scaffolded from, so template updates can be brought in later.

## License

The PRMA References browser extension is built from the Zotero Connector and, like it, is under the GNU Affero General Public License v3; see [extensions/browser-connector/README.md](extensions/browser-connector/README.md#license).
