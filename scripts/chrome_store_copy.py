"""Turn a copy of the Chrome build into the Chrome Web Store build.

    python3 scripts/chrome_store_copy.py DIR

Chrome Web Store policy bars extensions that enable unauthorized access to
copyrighted content, so the store build has no Sci-Hub buttons or links. The
library-proxy buttons and the library highlighting stay. It also marks every
page, so extensions/userscripts/doi-button.user.js, if installed, runs beside
it and adds only those buttons. Called by scripts/build_browser_connector.sh. It fails if an expected piece of code is
missing, or if any mention of Sci-Hub is left in the package.
"""

import json
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])


def edit(name, changes):
    path = root / name
    text = path.read_text(encoding="utf-8")
    for pattern, replacement in changes:
        text, count = re.subn(pattern, lambda _match: replacement, text, flags=re.M)
        if not count:
            sys.exit(f"{name}: nothing matched {pattern!r}")
    path.write_text(text, encoding="utf-8")


edit("prma-doi-button.js", [
    # The userscript header only matters to a userscript manager.
    (r"\A// ==UserScript==\n(?://.*\n)*?// ==/UserScript==\n", ""),
    (r"Sci-Hub \+ (?:library-)?proxy", "library-proxy"),
    (r"^  const SCIHUB_(?:BASE|ICON) = .*\n", ""),
    (r'"sci-hub\.[a-z]+",[ ]?', ""),
    (r"^  // PMID / PMCID get no icons.*\n  function sciHubUrlFor [\s\S]*?^  }\n\n", ""),
    (r"^    box\.appendChild\( iconLink\( SCIHUB_BASE .*\n", ""),
    (r"^      if \( href\.startsWith\( SCIHUB_BASE \) \) continue;\n", ""),
    (r"\[ sciHubUrlFor\( ref \) , SCIHUB_ICON \] , ", ""),
])
edit("preferences/preferences.html", [
    (r"Show Sci-Hub and library buttons for DOIs", "Show library buttons for DOIs"),
])

(root / "prma-store-mark.js").write_text(
    "// Tells PRMA's DOI userscript, if it is installed, that this extension is here.\n"
    'document.documentElement.setAttribute( "data-prma-store" , "" );\n',
    encoding="utf-8",
)
manifest_path = root / "manifest.json"
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
manifest["content_scripts"].append({
    "matches": ["http://*/*", "https://*/*"],
    "js": ["prma-store-mark.js"],
    "run_at": "document_start",
})
manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

left = [
    str(path.relative_to(root))
    for path in root.rglob("*")
    if path.is_file() and re.search(rb"sci-?hub", path.read_bytes(), re.I)
]
if left:
    sys.exit("Sci-Hub is still mentioned in: " + ", ".join(left))
