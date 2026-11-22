"""Session / message -> what the browser renders.

The tutor writes Markdown in the page's own dialect (`$…$` maths, ```code```, `:::analogy Title` callouts — see
harness/render.py:build_md); the server turns it into HTML once, with raw HTML escaped, and the browser finishes it
with KaTeX / highlight.js / Mermaid exactly as on a study page. Source fields stay as written; every rendered field
sits next to its source with an `_html` suffix (`md` -> `html`, `prompt` -> `prompt_html`, ...).

Message blocks (the contract the tutor's structured output follows and the front end renders):

  markdown  {md}                                                     prose, callouts, tables, maths, code
  diagram   {engine: mermaid|svg, source, caption?}                  svg is rebuilt from an allowlist (sanitize_svg)
  widget    {title, html, height?, caption?}                         interactive visualization, run in a sandboxed iframe
  question  {id, prompt, mode: single|multi|scale|text|tools, options:[{value, label, hint?, group?, recommended?}],
             allow_other?, optional?, placeholder?}                  interview questions (answered together, then sent)
  check     {id, prompt, mode: single|text, options?, answer?, explain}   a quick check; `answer` = the right option's value
            node?                                                    the map node it tests (a right pick masters it, server-side)
            again?                                                   (server) the id of the open check this one re-asks
  steps     {title, steps:[{md}]}                                    a worked example revealed one step at a time
  plan      {chunks:[{id, title, goal, minutes, tools:[]}]}          the lesson plan (statuses live on the session)
  map       {added:[node id], mastered:[node id], note?}             "the knowledge map changed" marker in the chat
  recall    {cards:[{id, prompt, answer, kind}]}                     flashcards added to the session's deck

Learner messages: {text, text_html} and/or {answers: {id: value}}, `grades` (server: single checks), `advance: true` (they
chose to move on). The session itself never carries `prefetch` (the turn written ahead) to the browser: tutor.public
replaces it with `next`.
"""
from __future__ import annotations

import copy
import html
import re
from html.parser import HTMLParser

_MD = None


_RASTER_SRC = re.compile(r"data:image/(png|jpe?g|gif|webp);base64,[a-z0-9+/=\s]*$", re.I)


def _image(self, tokens, idx, options, env):
    """A Markdown image loads only an inline raster data: URL; any other source would be a request to some host the model
    named (a tracking pixel), so it is shown as its alt text instead."""
    tok = tokens[idx]
    src = str(tok.attrGet("src") or "")
    alt = self.renderInlineAsText(tok.children or [], options, env)
    if _RASTER_SRC.match(src.strip()):
        return f'<img src="{html.escape(src.strip(), quote=True)}" alt="{html.escape(alt, quote=True)}">'
    return f'<span class="img-alt">{html.escape(alt or "image", quote=False)}</span>'


def _renderer():
    global _MD
    if _MD is None:
        from ..render import build_md
        _MD = build_md(allow_html=False)
        _MD.add_render_rule("image", _image)
    return _MD


def md(text: str | None, doc_id: str | None = None) -> str:
    """Markdown -> HTML. `doc_id` (the message / block / card id) prefixes the footnote ids, so two messages that both use
    footnotes in the one chat document never share an `fn1`."""
    if not text:
        return ""
    return _renderer().render(str(text), {"docId": _SAFE_DOC.sub("-", doc_id)} if doc_id else {})


def md_inline(text: str | None) -> str:
    return _renderer().renderInline(str(text)) if text else ""


_SAFE_DOC = re.compile(r"[^A-Za-z0-9_-]+")


# --------------------------------------------------------------------------- svg
# The model's SVG goes into the page with innerHTML, so it is never passed through: it is *parsed* (html.parser, tolerant,
# entities decoded first so `&#106;avascript:` is seen as what it is) and re-serialised from an allowlist — drawing
# elements only (no script / style / foreignObject / animation, so no <set attributeName="href">), no on* handler, href
# only to "#fragment" (or a raster data: URL on <image>), no src / srcset or any other value that names a host, no url(...)
# that leaves the document, no `position` in a style (an SVG cannot cover the app), text and values escaped. <title> and
# <desc> keep their text only: <desc> is an HTML integration point, so an element inside it would be parsed as HTML
# (<image src> turns into an <img> that loads).
_SVG_TAGS = {t.lower(): t for t in (
    "svg", "g", "defs", "symbol", "use", "title", "desc", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon",
    "text", "tspan", "textPath", "marker", "linearGradient", "radialGradient", "stop", "clipPath", "mask", "pattern", "image",
    "filter", "feGaussianBlur", "feOffset", "feBlend", "feColorMatrix", "feMerge", "feMergeNode", "feFlood", "feComposite",
    "feDropShadow")}
_SVG_UNWRAP = {"a", "switch"}                                    # dropped, children kept
_SVG_ATTR_CASE = {a.lower(): a for a in (
    "viewBox", "preserveAspectRatio", "markerWidth", "markerHeight", "markerUnits", "refX", "refY", "gradientUnits",
    "gradientTransform", "patternUnits", "patternContentUnits", "patternTransform", "clipPathUnits", "maskUnits",
    "maskContentUnits", "filterUnits", "primitiveUnits", "stdDeviation", "textLength", "lengthAdjust", "startOffset",
    "pathLength", "spreadMethod", "dominant-baseline")}
_SVG_ATTR_NAME = re.compile(r"[a-z][a-z0-9_.:-]{0,63}")
_SVG_LOCAL_URL = re.compile(r"url\(\s*['\"]?#[^)]*\)", re.I)
_SVG_BAD_VALUE = re.compile(r"javascript:|vbscript:|data:|url\(|expression|@import|\\|behavior", re.I)
_SVG_RASTER = re.compile(r"data:image/(png|jpe?g|gif|webp);base64,[a-z0-9+/=\s]*$", re.I)
_SVG_HOST = re.compile(r"[a-z][a-z0-9+.-]*:/|^/|//", re.I)        # https://…, //host, /path: anything a browser would fetch
_SVG_URL_ATTRS = {"src", "srcset", "lowsrc", "dynsrc", "background", "poster", "action", "formaction", "ping", "codebase"}
_SVG_TEXT_ONLY = {"title", "desc"}


def _svg_attr(tag: str, name: str, value: str | None) -> tuple[str, str] | None:
    name = (name or "").lower()
    if not _SVG_ATTR_NAME.fullmatch(name) or name.startswith("on") or name == "xml:base":
        return None
    v = "" if value is None else str(value)
    squashed = re.sub(r"[\s\x00-\x1f]+", "", v)
    if name in ("href", "xlink:href"):
        ok = squashed.startswith("#") and not _SVG_BAD_VALUE.search(squashed) or (tag == "image" and _SVG_RASTER.match(v.strip()))
        return (name, v.strip()) if ok else None
    if name in _SVG_URL_ATTRS or name.endswith(":href"):
        return None                                              # nothing in an SVG loads from a URL but a raster href
    if _SVG_BAD_VALUE.search(_SVG_LOCAL_URL.sub("", squashed)):
        return None                                              # script schemes, external url(), CSS escapes / imports
    if _SVG_HOST.search(squashed) and name not in ("d", "points", "transform", "viewbox"):
        return None                                              # a value that names a host or a path on this one
    if name == "style" and re.search(r"position", squashed, re.I):
        return None                                              # fixed / absolute: an SVG drawn over the app's own UI
    return _SVG_ATTR_CASE.get(name, name), v


class _SvgClean(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.stack, self.skip, self.skip_tag, self.root, self.done = [], [], 0, "", None, False

    def _open(self, tag: str, attrs, closed: bool) -> None:
        if self.root is None:
            self.root = tag
        if self.done or self.root != "svg":
            return
        if self.skip:                                            # inside a dropped element: count only its own name, so
            self.skip += tag == self.skip_tag and not closed     # unclosed HTML (<img>) inside a foreignObject cannot swallow the rest
            return
        if tag in _SVG_UNWRAP:
            return
        if tag not in _SVG_TAGS or (self.stack and self.stack[-1] in _SVG_TEXT_ONLY):
            self.skip, self.skip_tag = (0 if closed else 1), tag  # a disallowed element is dropped with everything inside it
            return
        kept = [a for a in (_svg_attr(tag, k, v) for k, v in attrs) if a]
        self.out.append("<" + _SVG_TAGS[tag] + "".join(f' {k}="{html.escape(v, quote=True)}"' for k, v in kept) + (" />" if closed else ">"))
        if not closed:
            self.stack.append(tag)

    def handle_starttag(self, tag, attrs):
        self._open(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._open(tag, attrs, True)

    def handle_endtag(self, tag):
        if self.done or self.root != "svg":
            return
        if self.skip:
            self.skip -= tag == self.skip_tag
            return
        if tag in self.stack:                                    # close everything opened since (unclosed children)
            while self.stack:
                t = self.stack.pop()
                self.out.append(f"</{_SVG_TAGS[t]}>")
                if t == tag:
                    break
            self.done = not self.stack

    def handle_data(self, data):
        if self.stack and not self.skip and not self.done:
            self.out.append(html.escape(data, quote=False))

    def result(self) -> str:
        self.close()
        while self.stack:
            self.out.append(f"</{_SVG_TAGS[self.stack.pop()]}>")
        return "".join(self.out) if self.root == "svg" else ""


def sanitize_svg(svg: str) -> str:
    """Inline SVG from the model, rebuilt from an allowlist (see above). Returns "" if it is not an <svg> at all."""
    s = (svg or "").strip()
    if not re.match(r"^(<\?xml[^>]*>\s*)?(<!--.*?-->\s*|<!doctype[^>]*>\s*)*<svg\b", s, re.I | re.S):
        return ""
    p = _SvgClean()
    try:
        p.feed(s)
        return p.result()
    except Exception:  # noqa: BLE001 — anything the parser chokes on is simply not shown
        return ""


# --------------------------------------------------------------------------- blocks / messages / session
def render_block(b: dict, doc: str | None = None) -> dict:
    """One block rendered; `doc` (message id + block index) keeps its footnote ids apart from every other block's."""
    b = dict(b)
    t = b.get("type")
    if t == "markdown":
        b["html"] = md(b.get("md"), doc)
    elif t == "diagram":
        if b.get("engine") == "svg":
            b["svg"] = sanitize_svg(b.get("source") or "")
        b["caption_html"] = md_inline(b.get("caption"))
    elif t == "widget":
        b["caption_html"] = md_inline(b.get("caption"))
    elif t == "question":
        b["prompt_html"] = md_inline(b.get("prompt"))
    elif t == "check":
        b["prompt_html"] = md(b.get("prompt"), doc and doc + "q")
        b["explain_html"] = md(b.get("explain"), doc and doc + "x")
        b["options"] = [{**o, "label_html": md_inline(o.get("label"))} for o in b.get("options") or []]
    elif t == "steps":
        b["steps"] = [{**s, "html": md(s.get("md"), doc and f"{doc}s{i}")} for i, s in enumerate(b.get("steps") or [])]
    elif t == "recall":
        b["cards"] = [render_card(c) for c in b.get("cards") or []]
    return b


def render_card(c: dict) -> dict:
    cid = str(c.get("id") or "") or None
    return {**c, "prompt_html": md(c.get("prompt"), cid and "card-" + cid + "q"), "answer_html": md(c.get("answer"), cid and "card-" + cid + "a")}


def render_message(m: dict) -> dict:
    m = dict(m)
    if m.get("blocks"):
        m["blocks"] = [render_block(b, f"{m.get('id') or 'm'}-{i}") for i, b in enumerate(m["blocks"])]
    if m.get("text"):
        m["text_html"] = md(m["text"], m.get("id"))
    return m


def render_session(s: dict) -> dict:
    """The whole session as the browser loads it (messages, plan, map, deck and glossary rendered)."""
    s = copy.deepcopy(s)
    s["messages"] = [render_message(m) for m in s.get("messages") or []]
    mp = s.get("map") or {}
    mp["nodes"] = [{**n, "summary_html": md(n.get("summary"))} for n in mp.get("nodes") or []]
    mp["edges"] = [{**e, "summary_html": md(e.get("summary"))} for e in mp.get("edges") or []]
    s["map"] = mp
    s["recall"] = [render_card(c) for c in s.get("recall") or []]
    s["glossary"] = [{**g, "definition_html": md_inline(g.get("definition"))} for g in s.get("glossary") or []]
    return s
