"""The reading view of a paper's text: a standalone HTML page for the MD and
Methods badges (GET /api/paper/text?format=html). It uses the app's own
stylesheets and, because the Content-Security-Policy allows no inline script
or style, only external files (static/css/reader.css for what is specific to
it). Every word comes from language.yaml (the reader: block); everything that
comes from a paper is escaped."""
from __future__ import annotations

import re
from html import escape
from typing import Any
from urllib.parse import quote

from app.core.language import Language

HEAD = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <title>{title}</title>
  <link rel="icon" href="/favicon.ico" sizes="32x32" />
  <link rel="icon" href="/icon.svg" type="image/svg+xml" />
  <link rel="apple-touch-icon" href="/apple-touch-icon.png" />
  <script src="/js/theme.js"></script>
  <link rel="stylesheet" href="/vendor/bootstrap.min.css" />
  <link rel="stylesheet" href="/vendor/bootstrap-icons.min.css" />
  <link rel="stylesheet" href="/css/style.css" />
  <link rel="stylesheet" href="/css/reader.css" />
</head>
"""


def meta_line(record: dict[str, Any]) -> str:
    """authors · year · journal, whichever the paper has."""
    authors = [str(a) for a in record.get("authors") or [] if a]
    shown = ", ".join(authors[:6]) + (" et al." if len(authors) > 6 else "")
    parts = [shown, str(record.get("year") or ""), str(record.get("journal") or "")]
    return " · ".join(p for p in parts if p)


def paragraphs(text: str) -> list[str]:
    """Blank lines split paragraphs; a single newline is a space."""
    out = []
    for block in re.split(r"\n{2,}", text):
        line = " ".join(part.strip() for part in block.split("\n") if part.strip())
        if line:
            out.append(line)
    return out


def heading_of(section: dict[str, Any], index: int, language: Language) -> str:
    if section.get("heading"):
        return str(section["heading"])
    if section.get("key") == "methods":
        return language.get("reader.methods_heading") or "Methods"
    label = str(section.get("key") or "").replace("_", " ").strip().capitalize()
    return label or language.get("reader.section_heading").replace("{n}", str(index + 1))


def render(language: Language, *, title: str, meta: str, key: str, part: str,
           sections: list[dict[str, Any]], has_methods: bool) -> str:
    """The page. title and meta are the paper's; sections are {key, heading,
    text}; has_methods says whether the methods-only view has anything."""
    shown_title = title or language.get("reader.untitled")
    page_title = language.get("reader.title").replace("{title}", shown_title).replace("{app}", language.get("app.title"))
    quoted = quote(key, safe="")
    raw = f"/api/paper/text?key={quoted}&part={part}&format=md"
    links = [f'<a class="btn btn-sm btn-outline-secondary" href="/paper/{quoted}">'
             f'<i class="bi bi-arrow-left" aria-hidden="true"></i> {escape(language.get("reader.back"), quote=True)}</a>']
    if part == "md" and has_methods:
        links.append(f'<a class="btn btn-sm btn-outline-secondary" href="/api/paper/text?key={quoted}&amp;part=methods&amp;format=html">'
                     f'{escape(language.get("reader.methods_only"), quote=True)}</a>')
    elif part == "methods":
        links.append(f'<a class="btn btn-sm btn-outline-secondary" href="/api/paper/text?key={quoted}&amp;part=md&amp;format=html">'
                     f'{escape(language.get("reader.whole_text"), quote=True)}</a>')
    links.append(f'<a class="btn btn-sm btn-outline-secondary ms-auto" href="{escape(raw, quote=True)}">'
                 f'{escape(language.get("reader.raw"), quote=True)}</a>')

    nav, body = [], []
    for i, section in enumerate(sections):
        heading = escape(heading_of(section, i, language), quote=True)
        nav.append(f'<li><a href="#s-{i}">{heading}</a></li>')
        paras = "\n".join(f"      <p>{escape(p, quote=True)}</p>" for p in paragraphs(section.get("text") or ""))
        body.append(f'    <section id="s-{i}" class="reader-section">\n      <h2>{heading}</h2>\n{paras}\n    </section>')

    return (
        HEAD.format(title=escape(page_title, quote=True))
        + '<body class="reader-page">\n'
        + '  <nav class="reader-bar border-bottom">\n    <div class="container-fluid d-flex flex-wrap align-items-center gap-2 py-2">\n      '
        + "\n      ".join(links)
        + "\n    </div>\n  </nav>\n"
        + '  <div class="container-fluid reader-wrap">\n'
        + f'    <h1 class="reader-title">{escape(shown_title, quote=True)}</h1>\n'
        + (f'    <p class="reader-meta text-body-secondary">{escape(meta, quote=True)}</p>\n' if meta else "")
        + '    <div class="reader-layout">\n'
        + f'      <nav class="reader-contents" aria-label="{escape(language.get("reader.contents"), quote=True)}">\n'
        + f'        <h2 class="reader-contents-title">{escape(language.get("reader.contents"), quote=True)}</h2>\n'
        + '        <ol class="list-unstyled mb-0">\n          ' + "\n          ".join(nav) + "\n        </ol>\n      </nav>\n"
        + '      <article class="reader-article">\n' + "\n".join(body) + "\n      </article>\n"
        + "    </div>\n  </div>\n</body>\n</html>\n"
    )
