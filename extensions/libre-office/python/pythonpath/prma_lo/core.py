"""What every PRMA References command shares in LibreOffice: the text it
shows, the PRMA address and API key, calls to PRMA, the document's citation
style, and writing PRMA's formatted runs into LibreOffice text.

The address, key and default style are kept in one file per computer user,
shared with the Office add-in's install scripts (shared_settings_path(),
readable by this user only). An older prma-references.json in the
LibreOffice profile is still read when that file is missing. The key is sent only as the
Authorization header to that address, and never logged or shown.

The document's style is a user-defined document property, prma.style, so it
travels with the file (File -> Properties -> Custom Properties).
"""

import json
import os
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request

import uno

VERSION = "1.0.2"
STYLE_PROPERTY = "prma.style"
CITE_TAG = "PRMA:CITE:"
BIB_TAG = "PRMA:BIB"
SEPARATOR = "|"
KEY_PATTERN = re.compile(r"^[^\s|]{1,300}$")
# https anywhere, or plain http to this computer only (a local PRMA).
SERVER_PATTERN = re.compile(
    r"^(https://[a-z0-9.-]{1,253}(:[0-9]{1,5})?|http://(localhost|127\.0\.0\.1)(:[0-9]{1,5})?)$"
)
SETTINGS_FILE = "prma-references.json"
TIMEOUT = 30

TEXT = {
    "title": "PRMA References",
    "no_settings": "Connect to PRMA first: PRMA References → Style & Settings, then enter your PRMA address and an API key.",
    "network": "PRMA could not be reached at {server}.",
    "unauthorized": "PRMA refused the API key. Make a new one in PRMA under Account → API keys.",
    "bad_server": "The PRMA address must look like https://prma.example.org (or http://localhost:25620 for a PRMA on this computer).",
    "missing_label": "[missing: {keys}]",
    "bibliography_placeholder": "[Bibliography]",
    "bibliography_title": "References",
    "unsupported": "PRMA References works in text documents, spreadsheets and presentations.",
    "not_here": "Put the cursor where the reference goes first.",
    "select_cell": "Select a single cell for the reference first.",
    "formula_cell": "A reference cannot go in a cell that holds a formula. Select another cell.",
    "no_text_box": "Click inside a text box on a slide first, then add the reference.",
    "inside_reference": "The selection cuts into a reference. Select other text, or put the cursor beside the reference.",
    "adopt_failed": "Could not look for citations written as text: {error}",
    "adopt_unsure": "More than one paper in your library could be this one.",
    "adopt_none": "No paper in your library matched. Search for it, or leave it as text.",
    "adopt_hint": "In the pasted reference list: {entry}",
    "adopt_changed": "The text changed since it was read. Press Refresh again.",
    "adopt_stuck_changed": "The text changed since it was read. Press Refresh again.",
    "adopt_stuck_long": "Too long to find in the document. Add this reference again with Add/Edit Reference.",
    "adopt_stuck_cell": "A cell holds one reference, at the end of its text. Move this citation to the end of its cell, or to a cell of its own, and refresh.",
    "adopt_stuck_unsupported": "This kind of text cannot be made a reference here. Add it again with Add/Edit Reference.",
}


def t(key, **values):
    text = TEXT.get(key, key)
    for name, value in values.items():
        text = text.replace("{" + name + "}", str(value))
    return text


class PrmaError(Exception):
    def __init__(self, message, kind="error", status=0):
        super().__init__(message)
        self.kind = kind
        self.status = status  # the HTTP status, for kind "http"


# -- settings ------------------------------------------------------------------


def _profile_settings_path(ctx):
    subst = ctx.ServiceManager.createInstanceWithContext("com.sun.star.util.PathSubstitution", ctx)
    return os.path.join(uno.fileUrlToSystemPath(subst.substituteVariables("$(user)", True)), SETTINGS_FILE)


def shared_settings_path():
    """The settings file the install scripts write: %APPDATA%\\PRMA References
    on Windows, ~/.config/prma-references elsewhere."""
    if os.name == "nt" and os.environ.get("APPDATA"):
        return os.path.join(os.environ["APPDATA"], "PRMA References", "settings.json")
    return os.path.join(os.path.expanduser("~"), ".config", "prma-references", "settings.json")


def _read_settings(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    return {
        "server": str(data.get("server") or ""),
        "key": str(data.get("key") or ""),
        "style": str(data.get("style") or ""),
        "list": str(data.get("list") or ""),
    }


def load_settings(ctx):
    for path in (shared_settings_path(), _profile_settings_path(ctx)):
        try:
            return _read_settings(path)
        except (OSError, ValueError, AttributeError):
            continue
    return {"server": "", "key": "", "style": "", "list": ""}


def _write_settings(data):
    path = shared_settings_path()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return data


def save_search_list(ctx, slug):
    """The list the picker searches, "" for the whole library."""
    data = load_settings(ctx)
    data["list"] = str(slug or "")
    return _write_settings(data)


def save_default_style(ctx, style):
    data = load_settings(ctx)
    data["style"] = str(style or "")
    return _write_settings(data)


def clean_server(value):
    """PRMA's origin from what someone typed, or PrmaError."""
    server = str(value or "").strip().rstrip("/").lower()
    if server and "://" not in server:
        server = "https://" + server
    if not SERVER_PATTERN.match(server):
        raise PrmaError(t("bad_server"), "bad_server")
    return server


def save_settings(ctx, server, key):
    data = load_settings(ctx)
    data["server"] = clean_server(server) if str(server or "").strip() else ""
    data["key"] = str(key or "").strip()
    return _write_settings(data)


# -- calls to PRMA -------------------------------------------------------------


def api(ctx, path, body=None, settings=None):
    settings = settings or load_settings(ctx)
    if not settings["server"] or not settings["key"]:
        raise PrmaError(t("no_settings"), "no_key")
    data = None
    headers = {
        "Accept": "application/json",
        "Authorization": "Bearer " + settings["key"],
        "User-Agent": "PRMA References (LibreOffice) " + VERSION,
    }
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(settings["server"] + path, data=data, headers=headers, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT, context=ssl.create_default_context()) as response:
            return json.loads(response.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise PrmaError(t("unauthorized"), "unauthorized") from None
        message = ""
        try:
            reply = json.loads(error.read().decode("utf-8"))
            message = reply.get("error") or reply.get("message") or reply.get("detail") or ""
        except (ValueError, AttributeError, OSError):
            pass
        raise PrmaError(message if isinstance(message, str) and message else "HTTP %d" % error.code, "http", error.code) from None
    except (urllib.error.URLError, OSError, ValueError):
        raise PrmaError(t("network", server=settings["server"]), "network") from None


def cite_document(ctx, style, clusters):
    return api(ctx, "/api/cite/document", {"style": style, "clusters": clusters, "format": "runs"})


def find_adoptable(ctx, style, paragraphs, clusters, ignore):
    """POST /api/cite/adopt: the citations written as text in paragraphs
    ([{id, text, sup}]). An older PRMA answers 404 (PrmaError, status 404)."""
    return api(ctx, "/api/cite/adopt", {"style": style, "paragraphs": paragraphs, "clusters": clusters, "ignore": ignore})


def styles(ctx):
    reply = api(ctx, "/api/cite/styles")
    return [(s["id"], s["title"]) for s in reply.get("styles", []) if s.get("ok")], reply.get("default", "")


def search_lists(ctx):
    """[(slug, name, kind, count)]: the lists a search can cover, scratch lists
    last. An older PRMA answers 404 (PrmaError)."""
    return [(str(r["slug"]), str(r["name"]), str(r.get("kind") or "list"), int(r.get("count") or 0)) for r in api(ctx, "/api/papers/lists").get("lists", [])]


def _on(slug):
    return "&on=" + urllib.parse.quote(slug, safe="") if slug else ""


def recent_papers(ctx, on=""):
    return api(ctx, "/api/papers/recent?limit=30" + _on(on)).get("papers", [])


def search_papers(ctx, query, on=""):
    """The library's papers matching query, or only the list's `on` names."""
    q = urllib.parse.quote(query[:300]) + _on(on)
    papers = api(ctx, "/api/papers?limit=25&q=" + q).get("papers", [])
    if not papers:
        # A half-remembered title, typos and all, or a DOI.
        papers = api(ctx, "/api/papers?limit=25&mode=title&q=" + q).get("papers", [])
    return papers


def paper(ctx, key):
    return api(ctx, "/api/paper?key=" + urllib.parse.quote(key)).get("paper") or {"key": key, "title": key}


# -- papers and tags -----------------------------------------------------------


def paper_id(paper):
    """What a citation names a paper by: its Zotero key, else its PRMA key."""
    return str(paper.get("zkey") or paper.get("key") or "")


def paper_who(paper):
    authors = paper.get("authors") if isinstance(paper.get("authors"), list) else []
    who = str(authors[0]) if authors else ""
    if len(authors) > 2:
        who += " et al."
    elif len(authors) == 2:
        who += " & " + str(authors[1])
    if paper.get("year"):
        who += (" " if who else "") + "(%s)" % paper["year"]
    return who


def paper_line(paper):
    parts = [str(paper.get("title") or paper.get("key") or "")]
    who = paper_who(paper)
    if who:
        parts.append(who)
    if paper.get("journal"):
        parts.append(str(paper["journal"]))
    return " — ".join(parts)


def cite_tag(keys):
    return CITE_TAG + SEPARATOR.join(keys)


def keys_of(tag):
    """The paper keys in a PRMA:CITE: tag, or None for any other tag."""
    tag = str(tag or "")
    if not tag.startswith(CITE_TAG):
        return None
    return [k.strip() for k in tag[len(CITE_TAG):].split(SEPARATOR) if KEY_PATTERN.match(k.strip())]


def good_keys(keys):
    return [k for k in keys or [] if KEY_PATTERN.match(str(k))]


# -- the document's style ------------------------------------------------------


def doc_property(model, name):
    """A user-defined document property's value, or ""."""
    props = model.getDocumentProperties().getUserDefinedProperties()
    if props.getPropertySetInfo().hasPropertyByName(name):
        return str(props.getPropertyValue(name) or "")
    return ""


def save_doc_property(model, name, value):
    props = model.getDocumentProperties().getUserDefinedProperties()
    if props.getPropertySetInfo().hasPropertyByName(name):
        props.setPropertyValue(name, str(value or ""))
    else:
        removeable = uno.getConstantByName("com.sun.star.beans.PropertyAttribute.REMOVEABLE")
        props.addProperty(name, removeable, str(value or ""))
    model.setModified(True)


def doc_style(model):
    return doc_property(model, STYLE_PROPERTY)


def save_doc_style(model, style):
    save_doc_property(model, STYLE_PROPERTY, style)


# -- formatted runs ------------------------------------------------------------

_SLANT_ITALIC = uno.Enum("com.sun.star.awt.FontSlant", "ITALIC")
_BOLD = 150.0
_SUPER = 14000  # automatic superscript position
_SUB = -14000
_SMALL_CAPS = 4  # com.sun.star.style.CaseMap.SMALLCAPS
_SCRIPT_HEIGHT = 58


def missing_run(keys, after_text):
    return {"text": (" " if after_text else "") + t("missing_label", keys=", ".join(keys))}


def cluster_runs(rendered, keys):
    """A rendered citation's runs, with [missing: KEY] after them if any."""
    rendered = rendered or {"runs": [], "missing": keys}
    runs = list(rendered.get("runs") or [])
    if rendered.get("missing"):
        runs.append(missing_run(rendered["missing"], any(r.get("text") for r in runs)))
    return runs


def _set(cursor, name, value):
    if value is None:
        try:
            cursor.setPropertyToDefault(name)
        except Exception:
            pass
    else:
        cursor.setPropertyValue(name, value)


def format_cursor(cursor, run):
    """Sets a collapsed cursor's character attributes for one run. Flags that
    are off go back to the paragraph's own formatting, not to hard "normal"."""
    _set(cursor, "CharPosture", _SLANT_ITALIC if run.get("italic") else None)
    _set(cursor, "CharWeight", _BOLD if run.get("bold") else None)
    _set(cursor, "CharCaseMap", _SMALL_CAPS if run.get("smallCaps") else None)
    if run.get("superscript"):
        _set(cursor, "CharEscapement", _SUPER)
        _set(cursor, "CharEscapementHeight", _SCRIPT_HEIGHT)
    elif run.get("subscript"):
        _set(cursor, "CharEscapement", _SUB)
        _set(cursor, "CharEscapementHeight", _SCRIPT_HEIGHT)
    else:
        _set(cursor, "CharEscapement", None)
        _set(cursor, "CharEscapementHeight", None)


def write_runs(text, cursor, runs):
    """Inserts runs at a collapsed cursor, which ends after them (Writer and
    Calc; Impress ignores a collapsed cursor's attributes, so impress.py
    formats each run after inserting it). Returns
    how many characters went in, as LibreOffice counts them (UTF-16)."""
    count = 0
    for run in runs:
        value = str(run.get("text") or "")
        if not value:
            continue
        format_cursor(cursor, run)
        text.insertString(cursor, value, False)
        count += utf16_len(value)
    return count


def utf16_len(value):
    return len(value.encode("utf-16-le")) // 2


def plain(runs):
    return "".join(str(r.get("text") or "") for r in runs)


def text_and_sup(text):
    """The string of an XText (a Calc cell, an Impress shape) and the
    [start, end) character ranges of it set superscript, for adopt's `sup`.
    Paragraphs are joined by a line feed, as getString() does; if what is read
    does not equal getString() the ranges are dropped rather than trusted."""
    whole = text.getString()
    try:
        parts = []
        sup = []
        size = 0
        paragraphs = text.createEnumeration()
        while paragraphs.hasMoreElements():
            portions = paragraphs.nextElement().createEnumeration()
            if parts:
                size += 1
            parts.append("")
            while portions.hasMoreElements():
                portion = portions.nextElement()
                value = portion.getString()
                if value and portion.CharEscapement > 0:
                    if sup and sup[-1][1] == size + len(parts[-1]):
                        sup[-1][1] += len(value)
                    else:
                        sup.append([size + len(parts[-1]), size + len(parts[-1]) + len(value)])
                parts[-1] += value
            size += len(parts[-1])
        if "\n".join(parts) == whole:
            return whole, sup
    except Exception:
        pass
    return whole, []
