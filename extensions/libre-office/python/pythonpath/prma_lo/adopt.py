"""Citations written as plain text, made references on Refresh -- the same
flow as the Word add-in's refresh() (static/word/common.js).

Each host module (writer, calc, impress) gives this module two things:

    scan_text() -> (paragraphs, clusters)
        paragraphs [{id, text, sup}], the document's text with the text of its
        managed citations (and its bibliography) blanked to spaces of the same
        length so offsets hold; clusters, its managed citations' paper keys.
    wrap_spans(spans) -> (wrapped, skipped)
        Makes each span {paragraph, start, end, text, keys} a managed citation
        of span["keys"], after checking that the text there still is span["text"].
        wrapped is how many went in; skipped is [(text, reason)] for the rest,
        reason being "changed", "long", "cell" or "unsupported".

and refresh(), the render step, which stays each host's own.

PRMA's reply to refresh() gains adopted (how many were wrapped), asks (what is
left to ask about: status "unsure" or "none", or "sure" with stuck=True and a
reason when the host could not wrap it), reflist, more and adoptError. A PRMA
too old to have /api/cite/adopt (404) just renders.
"""

import json

from . import core
from .core import PrmaError, t

IGNORE_PROPERTY = "prma.adopt.ignore"
IGNORE_LIMIT = 2000
# Without these there is nothing to render either, so they are not "adopt" errors.
UNREACHABLE = ("no_key", "unauthorized", "network")


# -- texts to leave alone ---------------------------------------------------------


def ignored(model):
    """The citation texts this document's owner chose to leave as text."""
    try:
        value = json.loads(core.doc_property(model, IGNORE_PROPERTY) or "[]")
    except ValueError:
        return []
    return [text for text in value if isinstance(text, str)][-IGNORE_LIMIT:] if isinstance(value, list) else []


def ignore(model, text):
    texts = [other for other in ignored(model) if other != text]
    texts.append(str(text))
    core.save_doc_property(model, IGNORE_PROPERTY, json.dumps(texts[-IGNORE_LIMIT:], ensure_ascii=False))


# -- looking, wrapping, rendering --------------------------------------------------


def find_pasted(ctx, host, model, style):
    paragraphs, clusters = host.scan_text()
    return core.find_adoptable(ctx, style, paragraphs, clusters, ignored(model))


def refresh(ctx, host, model):
    """Wraps the citations PRMA is sure of, renders everything, then looks
    again for what is left to ask about (the render moved text, so the first
    look's offsets are stale)."""
    style = core.doc_style(model)
    first = None
    wrapped, skipped = 0, []
    error = ""
    try:
        first = find_pasted(ctx, host, model, style)
        sure = [s for s in first.get("found") or [] if s.get("status") == "sure" and core.good_keys(s.get("keys"))]
        if sure:
            wrapped, skipped = host.wrap_spans(sure)
    except PrmaError as failure:
        if failure.kind in UNREACHABLE:
            raise
        first = None
        if failure.status != 404:
            error = t("adopt_failed", error=failure)
    reply = host.refresh()
    reply["adopted"] = wrapped
    reply["asks"] = []
    reply["reflist"] = None
    reply["adoptError"] = error
    if first and (first.get("reflist") or len(first.get("found") or []) > wrapped):
        try:
            again = find_pasted(ctx, host, model, style)
            reasons = {text: reason for text, reason in skipped}
            for span in again.get("found") or []:
                if span.get("status") != "sure":
                    reply["asks"].append(span)
                else:
                    reply["asks"].append(dict(span, stuck=True, reason=reasons.get(span.get("text"), "")))
            reply["reflist"] = again.get("reflist")
            reply["moreFound"] = bool(again.get("more"))
        except PrmaError as failure:
            reply["adoptError"] = t("adopt_failed", error=failure)
    return reply


def adopt_one(host, span, keys):
    """Makes one pasted citation, with the papers the person picked, a managed
    one. Refresh renders it afterwards."""
    wrapped, skipped = host.wrap_spans([dict(span, keys=list(keys))])
    if not wrapped:
        reason = skipped[0][1] if skipped else "changed"
        raise PrmaError(t("adopt_stuck_" + reason if ("adopt_stuck_" + reason) in core.TEXT else "adopt_changed"), "adopt")


def reason_text(span):
    """Why a pasted citation is listed: what PRMA could not decide, or why it
    could not be wrapped."""
    if span.get("stuck"):
        key = "adopt_stuck_" + str(span.get("reason") or "changed")
        return t(key if key in core.TEXT else "adopt_stuck_changed")
    return t("adopt_none" if span.get("status") == "none" else "adopt_unsure")
