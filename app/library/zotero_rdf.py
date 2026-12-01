"""Zotero RDF: Zotero's own full-fidelity export format, both ways.

to_rdf writes a library (Zotero's JSON, as app/library/native.py keeps it)
the way Zotero's "Zotero RDF" export translator does, so Zotero's
File -> Import reads it as it reads its own: every field, creators, tags,
notes, nested collections, related links and attachments with their files.
The mapping is ported from that translator (zotero/translators, "Zotero
RDF.js"): the same vocabularies, the same nodes, and every field it has no
special place for under the z: namespace, which Zotero's RDF import copies
back field for field.

parse reads the same format back into Zotero's JSON: what this module
writes, and what Zotero writes when a library is exported as Zotero RDF.

Zotero gives imported items new keys and does not keep the date an item
was added, so to_rdf adds one line to each paper's Extra,
"PRMA-Key: <key>", and parse hands that key back (and drops the line), so a
paper that went PRMA -> Zotero -> PRMA comes home under its own key.

Only the standard library. Nothing here reads files or the network; the
.zip around it is app/library/transfer.py.
"""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable
from xml.sax.saxutils import escape, quoteattr

RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
NS = {
    "rdf": RDF,
    "z": "http://www.zotero.org/namespaces/export#",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "bib": "http://purl.org/net/biblio#",
    "foaf": "http://xmlns.com/foaf/0.1/",
    "link": "http://purl.org/rss/1.0/modules/link/",
    "prism": "http://prismstandard.org/namespaces/1.2/basic/",
    "vcard": "http://nwalsh.com/rdf/vCard#",
}
Z, DC, DCT, BIB, FOAF, LINK, PRISM, VCARD = (NS[p] for p in ("z", "dc", "dcterms", "bib", "foaf", "link", "prism", "vcard"))
RDF_TYPE = RDF + "type"
RDF_VALUE = RDF + "value"

PRMA_KEY_LINE = "PRMA-Key"
_PRMA_KEY_RE = re.compile(r"^\s*PRMA-Key:\s*([A-Z0-9]{8})\s*$", re.MULTILINE)
MAX_RDF_BYTES = 512 * 1024 * 1024

# Zotero type -> (rdf:type, container type), as the translator has them.
TYPES: dict[str, tuple[str, str]] = {
    "book": (BIB + "Book", ""),
    "bookSection": (BIB + "BookSection", BIB + "Book"),
    "journalArticle": (BIB + "Article", BIB + "Journal"),
    "magazineArticle": (BIB + "Article", BIB + "Periodical"),
    "newspaperArticle": (BIB + "Article", BIB + "Newspaper"),
    "thesis": (BIB + "Thesis", ""),
    "letter": (BIB + "Letter", ""),
    "manuscript": (BIB + "Manuscript", ""),
    "interview": (BIB + "Interview", ""),
    "film": (BIB + "MotionPicture", ""),
    "artwork": (BIB + "Illustration", ""),
    "webpage": (BIB + "Document", Z + "Website"),
    "note": (BIB + "Memo", ""),
    "attachment": (Z + "Attachment", ""),
    "report": (BIB + "Report", ""),
    "bill": (BIB + "Legislation", ""),
    "case": (BIB + "Document", BIB + "CourtReporter"),
    "hearing": (BIB + "Report", ""),
    "patent": (BIB + "Patent", ""),
    "statute": (BIB + "Legislation", ""),
    "email": (BIB + "Letter", ""),
    "map": (BIB + "Image", ""),
    "blogPost": (BIB + "Document", Z + "Blog"),
    "instantMessage": (BIB + "Letter", ""),
    "forumPost": (BIB + "Document", Z + "Forum"),
    "audioRecording": (BIB + "Recording", ""),
    "presentation": (BIB + "ConferenceProceedings", ""),
    "videoRecording": (BIB + "Recording", ""),
    "tvBroadcast": (BIB + "Recording", ""),
    "radioBroadcast": (BIB + "Recording", ""),
    "podcast": (BIB + "Recording", ""),
    "computerProgram": (BIB + "Data", ""),
    "encyclopediaArticle": ("", BIB + "Book"),
    "dictionaryEntry": ("", BIB + "Book"),
    "conferencePaper": ("", BIB + "Journal"),
}
CONTAINER_TYPES = {BIB + "Book", BIB + "Journal", BIB + "Periodical", BIB + "Newspaper", BIB + "CourtReporter",
                   Z + "Website", Z + "Blog", Z + "Forum"}
TYPE_PROPERTIES = ("reportType", "videoRecordingType", "letterType", "manuscriptType", "mapType", "thesisType",
                   "websiteType", "audioRecordingType", "presentationType", "postType", "audioFileType")
PUBLISHER_FIELDS = ("publisher", "distributor", "label", "company", "institution")
BIBLIO_CREATORS = ("author", "editor", "contributor")
# Not fields, or carried elsewhere: never written as z:<name>.
NOT_FIELDS = {"key", "version", "itemType", "parentItem", "collections", "relations", "tags", "creators", "notes",
              "dateModified", "deleted", "inPublications", "md5", "mtime", "filename", "linkMode", "path",
              "contentType", "charset", "note", "section", "firstCreator", "sourceItemID", "itemID"}


@lru_cache(maxsize=1)
def schema() -> dict[str, Any]:
    """Zotero's item types, their fields (with base fields) and creator
    types, and its CSL mappings (zotero_schema.json, from
    https://api.zotero.org/schema)."""
    return json.loads((Path(__file__).with_name("zotero_schema.json")).read_text(encoding="utf-8"))


def fields_of(item_type: str) -> dict[str, str]:
    """{field: its base field or ""} for an item type."""
    return schema()["itemTypes"].get(item_type, {}).get("fields", {})


def field_for(item_type: str, name: str) -> str:
    """The field a value named by its base field (or its own name) goes in
    for this type, as Zotero maps them: "publisher" is "repository" on a
    preprint. Empty when the type has neither."""
    fields = fields_of(item_type)
    if name in fields:
        return name
    for own, base in fields.items():
        if base == name:
            return own
    return ""


def prma_key_of(extra: str) -> str:
    match = _PRMA_KEY_RE.search(extra or "")
    return match.group(1) if match else ""


def without_prma_key(extra: str) -> str:
    return "\n".join(line for line in (extra or "").splitlines() if not _PRMA_KEY_RE.match(line)).strip()


def with_prma_key(extra: str, key: str) -> str:
    rest = without_prma_key(extra)
    return f"{rest}\n{PRMA_KEY_LINE}: {key}" if rest else f"{PRMA_KEY_LINE}: {key}"


def relation_keys(data: dict[str, Any]) -> list[str]:
    """The item keys Zotero's related-items links point at."""
    related = (data.get("relations") or {}).get("dc:relation") or []
    if isinstance(related, str):
        related = [related]
    return [str(uri).rstrip("/").rsplit("/", 1)[-1] for uri in related if uri]


# -- the graph ----------------------------------------------------------------


@dataclass(frozen=True)
class Ref:
    """A resource as an object: a URI or a blank node ("_:...")."""

    id: str


class Graph:
    """Triples, in the order they were added, keyed by subject."""

    def __init__(self) -> None:
        self.out: dict[str, list[tuple[str, Any]]] = {}
        self.order: list[str] = []
        self._blank = 0

    def node(self, subject: str) -> str:
        if subject not in self.out:
            self.out[subject] = []
            self.order.append(subject)
        return subject

    def blank(self) -> str:
        self._blank += 1
        return self.node(f"_:n{self._blank}")

    def add(self, subject: str, predicate: str, obj: Any) -> None:
        if obj is None or obj == "":
            return
        self.node(subject)
        self.out[subject].append((predicate, obj if isinstance(obj, Ref) else str(obj)))

    def get(self, subject: str, predicate: str) -> list[Any]:
        return [o for p, o in self.out.get(subject, []) if p == predicate]

    def first(self, subject: str, predicate: str) -> Any:
        found = self.get(subject, predicate)
        return found[0] if found else None

    def text(self, subject: str, predicate: str) -> str:
        for value in self.get(subject, predicate):
            if isinstance(value, str):
                return value
        return ""

    def types(self, subject: str) -> list[str]:
        return [o.id for o in self.get(subject, RDF_TYPE) if isinstance(o, Ref)]

    def seq(self, subject: str) -> list[Any]:
        members = [(int(p[len(RDF) + 1:]), o) for p, o in self.out.get(subject, [])
                   if p.startswith(RDF + "_") and p[len(RDF) + 1:].isdigit()]
        return [o for _, o in sorted(members, key=lambda pair: pair[0])]

    def sources(self, obj_id: str) -> list[tuple[str, str]]:
        return [(s, p) for s, arcs in self.out.items() for p, o in arcs if isinstance(o, Ref) and o.id == obj_id]


# -- writing ------------------------------------------------------------------


def _qname(uri: str) -> str:
    for prefix, ns in NS.items():
        if uri.startswith(ns) and re.fullmatch(r"[A-Za-z_][\w.-]*", uri[len(ns):]):
            return f"{prefix}:{uri[len(ns):]}"
    raise ValueError(f"no prefix for {uri}")


def serialize(graph: Graph) -> bytes:
    """RDF/XML: each named resource at the top, a blank node used once
    nested where it is used (as Zotero's own serializer does)."""
    uses: dict[str, int] = {}
    for arcs in graph.out.values():
        for _, obj in arcs:
            if isinstance(obj, Ref):
                uses[obj.id] = uses.get(obj.id, 0) + 1
    nested = {s for s in graph.out if s.startswith("_:") and uses.get(s) == 1}
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             "<rdf:RDF\n " + "\n ".join(f"xmlns:{p}={quoteattr(ns)}" for p, ns in NS.items()) + ">"]

    def write(subject: str, depth: int) -> None:
        pad = "    " * depth
        types = graph.types(subject)
        tag = _qname(types[0]) if types else "rdf:Description"
        if subject.startswith("_:"):
            ident = "" if subject in nested else f" rdf:nodeID={quoteattr(subject[2:])}"
        else:
            ident = f" rdf:about={quoteattr(subject)}"
        arcs = [(p, o) for p, o in graph.out[subject] if not (p == RDF_TYPE and types and o == Ref(types[0]))]
        if not arcs:
            lines.append(f"{pad}<{tag}{ident}/>")
            return
        lines.append(f"{pad}<{tag}{ident}>")
        for predicate, obj in arcs:
            name = "rdf:li" if predicate.startswith(RDF + "_") and predicate[len(RDF) + 1:].isdigit() else _qname(predicate)
            if isinstance(obj, Ref):
                if obj.id in nested:
                    lines.append(f"{pad}    <{name}>")
                    write(obj.id, depth + 2)
                    lines.append(f"{pad}    </{name}>")
                elif obj.id.startswith("_:"):
                    lines.append(f"{pad}    <{name} rdf:nodeID={quoteattr(obj.id[2:])}/>")
                else:
                    lines.append(f"{pad}    <{name} rdf:resource={quoteattr(obj.id)}/>")
            else:
                lines.append(f"{pad}    <{name}>{escape(_xml_safe(obj))}</{name}>")
        lines.append(f"{pad}</{tag}>")

    for subject in graph.order:
        if subject not in nested:
            write(subject, 1)
    lines.append("</rdf:RDF>")
    return ("\n".join(lines) + "\n").encode("utf-8")


_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def _xml_safe(text: str) -> str:
    return _XML_BAD.sub("", text)


def item_resource(key: str) -> str:
    return f"#item_{key}"


def collection_resource(key: str) -> str:
    return f"#collection_{key}"


class _Writer:
    def __init__(self, items: dict[str, dict[str, Any]], paths: dict[str, str], date_added: bool) -> None:
        self.g = Graph()
        self.items = items
        self.paths = paths
        self.date_added = date_added
        self.children: dict[str, list[str]] = {}
        for key, data in items.items():
            parent = str(data.get("parentItem") or "")
            if parent and parent in items:
                self.children.setdefault(parent, []).append(key)

    def tags(self, resource: str, tags: Iterable[Any]) -> None:
        for tag in tags or []:
            if not isinstance(tag, dict) or not tag.get("tag"):
                continue
            if int(tag.get("type") or 0) == 1:
                node = self.g.blank()
                self.g.add(node, RDF_TYPE, Ref(Z + "AutomaticTag"))
                self.g.add(node, RDF_VALUE, tag["tag"])
                self.g.add(resource, DC + "subject", Ref(node))
            else:
                self.g.add(resource, DC + "subject", tag["tag"])

    def relations(self, resource: str, data: dict[str, Any]) -> None:
        for key in relation_keys(data):
            if key in self.items:
                self.g.add(resource, DC + "relation", Ref(item_resource(key)))

    def item(self, key: str, data: dict[str, Any], top: bool) -> None:
        g = self.g
        resource = g.node(item_resource(key))
        kind = str(data.get("itemType") or "")
        rdf_type, container_type = TYPES.get(kind, ("", ""))
        if rdf_type:
            g.add(resource, RDF_TYPE, Ref(rdf_type))
        g.add(resource, Z + "itemType", kind)

        section = ""
        if data.get("section"):
            section = g.blank()
            g.add(section, RDF_TYPE, Ref(BIB + "Part"))
            g.add(section, DC + "title", data["section"])
            g.add(resource, DCT + "isPartOf", Ref(section))
        container = ""
        if container_type:
            container = g.blank()
            g.add(section or resource, DCT + "isPartOf", Ref(container))
            g.add(container, RDF_TYPE, Ref(container_type))
        series = ""
        if any(data.get(f) for f in ("series", "seriesTitle", "seriesText", "seriesNumber")):
            series = g.blank()
            g.add(series, RDF_TYPE, Ref(BIB + "Series"))
            g.add(container or resource, DCT + "isPartOf", Ref(series))
        organization = ""
        if any(data.get(f) for f in (*PUBLISHER_FIELDS, "place")):
            organization = g.blank()
            g.add(organization, RDF_TYPE, Ref(FOAF + "Organization"))
            g.add(resource, DC + "publisher", Ref(organization))

        lists: dict[str, str] = {}
        for creator in data.get("creators") or []:
            if not isinstance(creator, dict):
                continue
            person = g.blank()
            g.add(person, RDF_TYPE, Ref(FOAF + "Person"))
            if creator.get("name") is not None and not creator.get("lastName"):
                g.add(person, FOAF + "surname", creator.get("name") or "")
            else:
                g.add(person, FOAF + "surname", creator.get("lastName") or "")
                g.add(person, FOAF + "givenName", creator.get("firstName") or "")
            ctype = str(creator.get("creatorType") or "author")
            predicate = (BIB if ctype in BIBLIO_CREATORS else Z) + ctype + "s"
            if predicate not in lists:
                lists[predicate] = g.blank()
                g.add(lists[predicate], RDF_TYPE, Ref(RDF + "Seq"))
                g.add(resource, predicate, Ref(lists[predicate]))
            seq = lists[predicate]
            g.add(seq, f"{RDF}_{len(g.seq(seq)) + 1}", Ref(person))

        if top:
            for child in self.children.get(key, []):
                child_data = self.items[child]
                if child_data.get("itemType") == "note":
                    note = g.node(item_resource(child))
                    g.add(note, RDF_TYPE, Ref(BIB + "Memo"))
                    g.add(note, RDF_VALUE, child_data.get("note") or "")
                    g.add(resource, DCT + "isReferencedBy", Ref(note))
                    self.relations(note, child_data)
                    self.tags(note, child_data.get("tags") or [])
            for child in self.children.get(key, []):
                child_data = self.items[child]
                if child_data.get("itemType") == "attachment":
                    g.add(resource, LINK + "link", Ref(item_resource(child)))
                    self.item(child, child_data, False)

        if kind == "attachment" and self.paths.get(key):
            g.add(resource, Z + "path", Ref(self.paths[key]))
        self.relations(resource, data)
        self.tags(resource, data.get("tags") or [])

        target = container or resource
        allowed = fields_of(kind)
        for prop, value in data.items():
            if not value or not isinstance(value, (str, int, float)) or isinstance(value, bool):
                continue
            if prop in NOT_FIELDS and not (kind == "attachment" and prop in ("contentType", "charset", "note")) \
                    and not (kind == "note" and prop == "note"):
                continue
            if kind not in ("attachment", "note") and allowed and prop not in allowed and prop != "dateAdded":
                continue
            value = str(value)
            if prop == "dateAdded":
                if self.date_added:
                    g.add(resource, Z + "dateAdded", value)
            elif prop == "title":
                g.add(resource, DC + "title", value)
            elif prop == "url":
                term = g.blank()
                g.add(term, RDF_TYPE, Ref(DCT + "URI"))
                g.add(term, RDF_VALUE, value)
                g.add(resource, DC + "identifier", Ref(term))
            elif prop == "accessionNumber":
                g.add(resource, DC + "identifier", value)
            elif prop == "rights":
                g.add(resource, DC + "rights", value)
            elif prop in ("edition", "version"):
                g.add(resource, PRISM + "edition", value)
            elif prop == "date":
                g.add(resource, DC + "date", value)
            elif prop == "accessDate":
                g.add(resource, DCT + "dateSubmitted", value)
            elif prop == "issueDate":
                g.add(resource, DCT + "issued", value)
            elif prop == "pages":
                g.add(resource, BIB + "pages", value)
            elif prop == "extra":
                g.add(resource, DC + "description", value)
            elif prop == "contentType":
                g.add(resource, LINK + "type", value)
            elif prop == "charset":
                g.add(resource, LINK + "charset", value)
            elif prop in ("ISSN", "ISBN", "DOI"):
                g.add(target, DC + "identifier", f"{prop} {value}")
            elif prop in ("publicationTitle", "reporter"):
                g.add(target, DC + "title", value)
            elif prop == "journalAbbreviation":
                g.add(target, DCT + "alternative", value)
            elif prop == "volume":
                g.add(target, PRISM + "volume", value)
            elif prop in ("issue", "number", "patentNumber"):
                g.add(target, PRISM + "number", value)
            elif prop == "callNumber":
                term = g.blank()
                g.add(term, RDF_TYPE, Ref(DCT + "LCC"))
                g.add(term, RDF_VALUE, value)
                g.add(resource, DC + "subject", Ref(term))
            elif prop == "abstractNote":
                g.add(resource, DCT + "abstract", value)
            elif prop == "series":
                g.add(series, DC + "title", value)
            elif prop == "seriesTitle":
                g.add(series, DCT + "alternative", value)
            elif prop == "seriesText":
                g.add(series, DC + "description", value)
            elif prop == "seriesNumber":
                g.add(series, DC + "identifier", value)
            elif prop in PUBLISHER_FIELDS:
                g.add(organization, FOAF + "name", value)
            elif prop == "place":
                address = g.blank()
                g.add(address, RDF_TYPE, Ref(VCARD + "Address"))
                g.add(address, VCARD + "locality", value)
                g.add(organization, VCARD + "adr", Ref(address))
            elif prop == "archiveLocation":
                g.add(resource, DC + "coverage", value)
            elif prop in ("interviewMedium", "artworkMedium"):
                g.add(resource, DCT + "medium", value)
            elif prop == "conferenceName":
                conference = g.blank()
                g.add(conference, RDF_TYPE, Ref(BIB + "Conference"))
                g.add(conference, DC + "title", value)
                g.add(resource, BIB + "presentedAt", Ref(conference))
            elif prop in TYPE_PROPERTIES:
                g.add(resource, DC + "type", value)
            elif prop == "note":
                g.add(resource, DC + "description" if kind == "attachment" else RDF_VALUE, value)
            else:
                g.add(resource, Z + prop, value)


def _unknown_to_extra(data: dict[str, Any]) -> dict[str, Any]:
    """A field this item type does not have (an older or newer schema's)
    goes into Extra as "Name: value", Zotero's own way of keeping one."""
    kind = str(data.get("itemType") or "")
    allowed = fields_of(kind)
    if kind in ("attachment", "note") or not allowed:
        return data
    unknown = [(k, v) for k, v in data.items() if k not in allowed and k not in NOT_FIELDS and k != "dateAdded"
               and isinstance(v, (str, int, float)) and not isinstance(v, bool) and str(v).strip()]
    if not unknown:
        return data
    clean = {k: v for k, v in data.items() if k not in dict(unknown)}
    lines = [str(clean.get("extra") or "").strip()] + [f"{k}: {v}" for k, v in unknown]
    clean["extra"] = "\n".join(line for line in lines if line)
    return clean


def to_rdf(items: dict[str, dict[str, Any]], collections: dict[str, dict[str, Any]],
           paths: dict[str, str] | None = None, prma_keys: bool = True, date_added: bool = True) -> bytes:
    """Zotero RDF for these items (Zotero's JSON by key: papers with their
    attachments and notes) and collections (by key, with parentCollection).

    paths: attachment key -> the file's path relative to the .rdf, for the
    attachments whose file goes along. prma_keys adds the PRMA-Key line to
    each paper's Extra. date_added writes z:dateAdded, which Zotero's import
    copies like any z: field."""
    items = {k: _unknown_to_extra(d) for k, d in items.items() if d.get("itemType") != "annotation" and not d.get("deleted")}
    if prma_keys:
        items = {k: (dict(d, extra=with_prma_key(str(d.get("extra") or ""), k))
                     if d.get("itemType") not in ("attachment", "note") else d) for k, d in items.items()}
    writer = _Writer(items, paths or {}, date_added)
    for key, data in items.items():
        parent = str(data.get("parentItem") or "")
        if parent and parent in items:
            continue
        writer.item(key, data, True)

    g = writer.g
    kept = {k: d for k, d in collections.items() if not d.get("deleted")}
    for key, data in kept.items():
        resource = g.node(collection_resource(key))
        g.add(resource, RDF_TYPE, Ref(Z + "Collection"))
        g.add(resource, DC + "title", data.get("name") or "")
    for key, data in kept.items():
        parent = str(data.get("parentCollection") or "")
        if parent and parent in kept:
            g.add(collection_resource(parent), DCT + "hasPart", Ref(collection_resource(key)))
    for key, data in items.items():
        if data.get("parentItem") and str(data.get("parentItem")) in items:
            continue
        for collection in data.get("collections") or []:
            if collection in kept:
                g.add(collection_resource(collection), DCT + "hasPart", Ref(item_resource(key)))
    return serialize(g)


# -- reading ------------------------------------------------------------------


class RdfError(ValueError):
    """A file that is not RDF this module can read."""


def parse_graph(data: bytes) -> Graph:
    """RDF/XML into a Graph: node elements typed or rdf:Description,
    rdf:about / rdf:nodeID / anonymous subjects, property attributes,
    rdf:resource / rdf:nodeID objects, nested nodes, parseType Resource and
    Literal, and rdf:li. A document type declaration is refused outright, so
    no entity is ever expanded."""
    if len(data) > MAX_RDF_BYTES:
        raise RdfError("the RDF file is too large")
    head = data[:4096].lstrip()
    if b"<!DOCTYPE" in data[:65536] or b"<!ENTITY" in data[:65536]:
        raise RdfError("the RDF file declares a document type, which is not allowed")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise RdfError(f"the RDF file is not well-formed XML ({error})") from None
    del head
    if root.tag != f"{{{RDF}}}RDF":
        raise RdfError("the file is not RDF (no rdf:RDF root)")
    graph = Graph()

    def uri(tag: str) -> str:
        return tag[1:].replace("}", "", 1) if tag.startswith("{") else tag

    def subject_of(element: ET.Element) -> str:
        about = element.get(f"{{{RDF}}}about")
        if about is not None:
            return graph.node(about)
        node_id = element.get(f"{{{RDF}}}nodeID")
        if node_id is not None:
            return graph.node("_:" + node_id)
        ident = element.get(f"{{{RDF}}}ID")
        if ident is not None:
            return graph.node("#" + ident)
        return graph.blank()

    def node(element: ET.Element) -> str:
        subject = subject_of(element)
        if element.tag != f"{{{RDF}}}Description":
            graph.add(subject, RDF_TYPE, Ref(uri(element.tag)))
        for name, value in element.attrib.items():
            if name.startswith(f"{{{RDF}}}") or name.startswith("{http://www.w3.org/XML/1998/namespace}"):
                continue
            graph.add(subject, uri(name), value)
        li = 0
        for prop in element:
            predicate = uri(prop.tag)
            if predicate == RDF + "li":
                li += 1
                predicate = f"{RDF}_{li}"
            resource = prop.get(f"{{{RDF}}}resource")
            node_id = prop.get(f"{{{RDF}}}nodeID")
            parse_type = prop.get(f"{{{RDF}}}parseType")
            if resource is not None:
                graph.add(subject, predicate, Ref(resource))
            elif node_id is not None:
                graph.add(subject, predicate, Ref("_:" + node_id))
            elif parse_type == "Resource":
                inner = graph.blank()
                wrapper = ET.Element(f"{{{RDF}}}Description", {f"{{{RDF}}}nodeID": inner[2:]})
                wrapper.extend(list(prop))
                node(wrapper)
                graph.add(subject, predicate, Ref(inner))
            elif parse_type == "Literal":
                graph.add(subject, predicate, (prop.text or "") + "".join(ET.tostring(c, encoding="unicode") for c in prop))
            elif len(prop):
                graph.add(subject, predicate, Ref(node(prop[0])))
            else:
                text = prop.text or ""
                if text:
                    graph.add(subject, predicate, text)
                elif any(not k.startswith(f"{{{RDF}}}") for k in prop.attrib):
                    inner = graph.blank()
                    for name, value in prop.attrib.items():
                        if not name.startswith(f"{{{RDF}}}"):
                            graph.add(inner, uri(name), value)
                    graph.add(subject, predicate, Ref(inner))
        return subject

    for element in root:
        node(element)
    return graph


@dataclass
class ParsedAttachment:
    resource: str
    data: dict[str, Any]
    path: str  # relative to the .rdf; empty when no file went along


@dataclass
class ParsedItem:
    resource: str
    data: dict[str, Any]
    prma_key: str = ""
    path: str = ""  # a standalone attachment's file, relative to the .rdf
    notes: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    attachments: list[ParsedAttachment] = field(default_factory=list)
    related: list[str] = field(default_factory=list)  # resources


@dataclass
class ParsedCollection:
    resource: str
    name: str
    parent: str  # resource, empty at the top
    items: list[str]  # resources


@dataclass
class Parsed:
    items: list[ParsedItem]
    collections: list[ParsedCollection]


def _strings(graph: Graph, subject: str, predicate: str) -> list[str]:
    return [o for o in graph.get(subject, predicate) if isinstance(o, str)]


def _refs(graph: Graph, subject: str, predicate: str) -> list[str]:
    return [o.id for o in graph.get(subject, predicate) if isinstance(o, Ref)]


def _put(data: dict[str, Any], kind: str, name: str, value: str) -> None:
    if not value:
        return
    target = field_for(kind, name) if kind not in ("attachment", "note") else name
    if target and not data.get(target):
        data[target] = value


def _tags(graph: Graph, subject: str, data: dict[str, Any], kind: str) -> None:
    tags: list[dict[str, Any]] = []
    for value in graph.get(subject, DC + "subject"):
        if isinstance(value, str):
            tags.append({"tag": value})
            continue
        types = graph.types(value.id)
        if Z + "AutomaticTag" in types:
            tags.append({"tag": graph.text(value.id, RDF_VALUE), "type": 1})
        elif DCT + "LCC" in types:
            _put(data, kind, "callNumber", graph.text(value.id, RDF_VALUE))
    data["tags"] = [t for t in tags if t["tag"]]


def _identifier(data: dict[str, Any], kind: str, graph: Graph, subject: str) -> None:
    for value in graph.get(subject, DC + "identifier"):
        if isinstance(value, Ref):
            if DCT + "URI" in graph.types(value.id):
                _put(data, kind, "url", graph.text(value.id, RDF_VALUE))
            continue
        for prefix in ("ISSN", "ISBN", "DOI"):
            if value.startswith(prefix + " "):
                _put(data, kind, prefix, value[len(prefix) + 1:].strip())
                break


def _fields(graph: Graph, node: str, kind: str) -> dict[str, Any]:
    """Zotero's JSON fields for one item node: the translator's mapping run
    backwards."""
    data: dict[str, Any] = {"itemType": kind}
    parts = _refs(graph, node, DCT + "isPartOf")
    section = next((p for p in parts if BIB + "Part" in graph.types(p)), "")
    if section:
        _put(data, kind, "section", graph.text(section, DC + "title"))
        parts += _refs(graph, section, DCT + "isPartOf")
    container = next((p for p in parts if CONTAINER_TYPES & set(graph.types(p))), "")
    holders = [container] if container else []
    series = next((p for p in parts + [x for h in holders for x in _refs(graph, h, DCT + "isPartOf")]
                   if BIB + "Series" in graph.types(p)), "")

    _put(data, kind, "title", graph.text(node, DC + "title"))
    creators: list[dict[str, str]] = []
    for predicate, obj in graph.out.get(node, []):
        if not isinstance(obj, Ref):
            continue
        if predicate.startswith(BIB) and predicate[len(BIB):] in ("authors", "editors", "contributors"):
            ctype = predicate[len(BIB):-1]
        elif predicate.startswith(Z) and predicate.endswith("s") and RDF + "Seq" in graph.types(obj.id):
            ctype = predicate[len(Z):-1]
        else:
            continue
        for person in graph.seq(obj.id):
            if not isinstance(person, Ref):
                continue
            last = graph.text(person.id, FOAF + "surname")
            first = graph.text(person.id, FOAF + "givenName")
            if first:
                creators.append({"creatorType": ctype, "firstName": first, "lastName": last})
            elif last:
                creators.append({"creatorType": ctype, "name": last})
    if kind not in ("attachment", "note"):
        data["creators"] = creators

    _tags(graph, node, data, kind)
    _identifier(data, kind, graph, node)
    if container:
        _identifier(data, kind, graph, container)
        _put(data, kind, "reporter" if kind == "case" else "publicationTitle", graph.text(container, DC + "title"))
        _put(data, kind, "journalAbbreviation", graph.text(container, DCT + "alternative"))
    for holder in holders + [node]:
        _put(data, kind, "volume", graph.text(holder, PRISM + "volume"))
        number = graph.text(holder, PRISM + "number")
        if number:
            _put(data, kind, "issue" if field_for(kind, "issue") else "number", number)
    _put(data, kind, "rights", graph.text(node, DC + "rights"))
    edition = graph.text(node, PRISM + "edition")
    _put(data, kind, "edition" if field_for(kind, "edition") else "versionNumber", edition)
    _put(data, kind, "date", graph.text(node, DC + "date"))
    _put(data, kind, "accessDate", graph.text(node, DCT + "dateSubmitted"))
    _put(data, kind, "issueDate" if field_for(kind, "issueDate") else "date", graph.text(node, DCT + "issued"))
    _put(data, kind, "pages", graph.text(node, BIB + "pages"))
    description = graph.text(node, DC + "description")
    if kind == "attachment":
        _put(data, kind, "note", description)
    elif kind != "note":
        _put(data, kind, "extra", description)
    _put(data, kind, "contentType", graph.text(node, LINK + "type"))
    _put(data, kind, "charset", graph.text(node, LINK + "charset"))
    _put(data, kind, "abstractNote", graph.text(node, DCT + "abstract"))
    if series:
        _put(data, kind, "series", graph.text(series, DC + "title"))
        _put(data, kind, "seriesTitle", graph.text(series, DCT + "alternative"))
        _put(data, kind, "seriesText", graph.text(series, DC + "description"))
        _put(data, kind, "seriesNumber", graph.text(series, DC + "identifier"))
    for organization in _refs(graph, node, DC + "publisher"):
        _put(data, kind, "publisher", graph.text(organization, FOAF + "name"))
        for address in _refs(graph, organization, VCARD + "adr"):
            _put(data, kind, "place", graph.text(address, VCARD + "locality"))
    for organization in _strings(graph, node, DC + "publisher"):
        _put(data, kind, "publisher", organization)
    _put(data, kind, "archiveLocation", graph.text(node, DC + "coverage"))
    medium = graph.text(node, DCT + "medium")
    _put(data, kind, "medium", medium)
    for conference in _refs(graph, node, BIB + "presentedAt"):
        _put(data, kind, "conferenceName", graph.text(conference, DC + "title"))
    _put(data, kind, "type", graph.text(node, DC + "type"))
    if kind == "note":
        data["note"] = graph.text(node, RDF_VALUE)

    for predicate, obj in graph.out.get(node, []):
        if not predicate.startswith(Z) or not isinstance(obj, str):
            continue
        name = predicate[len(Z):]
        if name in ("itemType", "path", "displayTitle", "creators"):
            continue
        if name in ("dateAdded", "linkMode"):
            data.setdefault(name, obj)
        elif kind in ("attachment", "note"):
            if name in fields_of("attachment") or name in ("contentType", "charset", "note", "filename"):
                data.setdefault(name, obj)
        else:
            _put(data, kind, name, obj)
    for name in ("accessDate", "dateAdded"):
        if isinstance(data.get(name), str) and _SQL_TIME.match(data[name]):
            data[name] = data[name].replace(" ", "T", 1) + "Z"
    return data


_SQL_TIME = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")


def parse(data: bytes) -> Parsed:
    """Zotero RDF (this module's, or Zotero's own export) into papers with
    their notes and attachments, and the collections."""
    graph = parse_graph(data)
    linked = {o.id for arcs in graph.out.values() for p, o in arcs
              if isinstance(o, Ref) and p in (LINK + "link", DCT + "isReferencedBy", DCT + "isPartOf")}
    items: list[ParsedItem] = []
    for subject in graph.order:
        kind = graph.text(subject, Z + "itemType")
        if not kind or subject in linked or kind == "annotation":
            continue
        if Z + "Collection" in graph.types(subject):
            continue
        data = _fields(graph, subject, kind)
        item = ParsedItem(subject, data)
        if kind not in ("attachment", "note"):
            item.prma_key = prma_key_of(str(data.get("extra") or ""))
            if "extra" in data:
                data["extra"] = without_prma_key(str(data["extra"]))
                if not data["extra"]:
                    del data["extra"]
        item.related = _refs(graph, subject, DC + "relation")
        for note in _refs(graph, subject, DCT + "isReferencedBy"):
            note_data = {"itemType": "note", "note": graph.text(note, RDF_VALUE)}
            _tags(graph, note, note_data, "note")
            item.notes.append((note, note_data))
        for attachment in _refs(graph, subject, LINK + "link"):
            if Z + "Attachment" not in graph.types(attachment):
                continue
            path = graph.first(attachment, Z + "path")
            path_text = path.id if isinstance(path, Ref) else (path or "")
            att = _fields(graph, attachment, "attachment")
            att["itemType"] = "attachment"
            items_path = str(path_text or "")
            item.attachments.append(ParsedAttachment(attachment, att, items_path))
        if kind == "attachment":
            path = graph.first(subject, Z + "path")
            item.path = path.id if isinstance(path, Ref) else (path or "")
        items.append(item)

    collections: list[ParsedCollection] = []
    parent_of: dict[str, str] = {}
    for subject in graph.order:
        if Z + "Collection" not in graph.types(subject) and BIB + "Collection" not in graph.types(subject):
            continue
        for child in _refs(graph, subject, DCT + "hasPart"):
            if {Z + "Collection", BIB + "Collection"} & set(graph.types(child)):
                parent_of[child] = subject
    for subject in graph.order:
        types = set(graph.types(subject))
        if not {Z + "Collection", BIB + "Collection"} & types:
            continue
        members = [c for c in _refs(graph, subject, DCT + "hasPart")
                   if not {Z + "Collection", BIB + "Collection"} & set(graph.types(c))]
        collections.append(ParsedCollection(subject, graph.text(subject, DC + "title"), parent_of.get(subject, ""), members))
    return Parsed(items, collections)
