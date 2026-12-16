#!/usr/bin/env python3
"""Copy the Office add-in (static/word/) into the Firebase site for the store.

PRMA keeps serving static/word/ itself, which is what a sideloaded add-in
(GET /word/manifest.xml) uses. The Microsoft store needs the pages at a fixed
public address instead, one that is not anyone's own PRMA, so this writes a
copy into extensions/gdocs-addon/site/ at the same paths PRMA serves them at:

  /word/**             static/word/, each page marked <meta name="prma-standalone">
                       (common.js then asks for a PRMA address instead of
                       calling the page's own host)
  /js/dom.js, i18n.js  static/js/
  /vendor/bootstrap.min.css
  /api/language        the word block of config/language.yaml, as JSON
  /word/manifest.xml   the store manifest (app.routes.word.STORE_ADDIN_ID)

The copy is generated, not committed (.gitignore); firebase.json runs this as
the hosting predeploy step, so a deploy always carries the current files.

  scripts/build_office_site.sh [--origin https://prma-references.web.app]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core import language  # noqa: E402
from app.routes import word  # noqa: E402

SITE = ROOT / "extensions" / "gdocs-addon" / "site"
ORIGIN = "https://prma-references.web.app"
MARK = '<meta name="prma-standalone" content="1" />'
CHARSET = '<meta charset="utf-8" />'


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--origin", default=ORIGIN, help="the https address the site is served at")
    args = parser.parse_args()
    origin = args.origin.rstrip("/")
    if not origin.startswith("https://"):
        sys.exit("--origin must be an https address")

    for name in ("word", "js", "vendor", "api"):
        shutil.rmtree(SITE / name, ignore_errors=True)

    shutil.copytree(ROOT / "static" / "word", SITE / "word")
    for page in (SITE / "word").glob("*.html"):
        text = page.read_text(encoding="utf-8")
        if CHARSET not in text:
            sys.exit(f"{page.name}: no {CHARSET} to put the standalone mark after")
        page.write_text(text.replace(CHARSET, CHARSET + "\n  " + MARK, 1), encoding="utf-8")

    (SITE / "js").mkdir()
    for name in ("dom.js", "i18n.js"):
        shutil.copy2(ROOT / "static" / "js" / name, SITE / "js" / name)
    (SITE / "vendor").mkdir()
    shutil.copy2(ROOT / "static" / "vendor" / "bootstrap.min.css", SITE / "vendor" / "bootstrap.min.css")

    lang = language.parse((ROOT / "config" / "language.yaml").read_bytes())
    (SITE / "api").mkdir()
    (SITE / "api" / "language").write_text(json.dumps({"word": lang.values["word"]}, ensure_ascii=False), encoding="utf-8")

    manifest = word.render(origin, lang, addin_id=word.STORE_ADDIN_ID, support=origin + "/office.html", provider=word.STORE_PROVIDER)
    (SITE / "word" / "manifest.xml").write_text(manifest, encoding="utf-8")
    print(f"Office add-in copied to {SITE.relative_to(ROOT)} for {origin}")


if __name__ == "__main__":
    main()
