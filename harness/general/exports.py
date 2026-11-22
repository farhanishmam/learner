"""Taking a Learner General session away: GET /api/sessions/<id>/export?format=html|md (server.py -> Tutor.export -> build).

  html  The lesson as ONE offline file: the app's own front end (static/index.html, general.js, general.css, style.css,
        app.js) with the session's rendered JSON (view.render_session, as GET /api/sessions/<id> returns it) embedded in a
        `<script type="application/json" id="lg-session">`. general.js sees it and plays the session read-only
        (StaticSource): turns with their diagrams, widgets, steps and checks (still answerable on the page), maths and code,
        the Map / Plan / Deck / Notes panes (deck practice in localStorage); no composer, no session list, no network. The
        vendored libraries go in only when the session uses them (KaTeX + its woff2 fonts as data: URIs, highlight.js,
        Mermaid) — the embedding helpers are harness/export.py's, the ones Learner Research's single-file export uses. A CSP
        meta shuts every fetch (`connect-src 'none'`), so the copy cannot reach the local API even when opened next to it;
        widgets keep their own sandbox + CSP, and the Markdown is the server's escaped HTML, exactly as in the app.
  md    Study notes from the session's *source* form: front matter, goal / level / time, the plan as a task list, every
        chunk in order (Markdown as written with `:::kind Title` callouts turned into Obsidian `> [!kind] Title` callouts,
        Mermaid as ```mermaid fences, sanitised SVG inline, steps as numbered lists, checks with their options and the answer
        + explanation folded in <details>, a widget as one line), the learner's own questions as callouts, the wrap-up, the
        cheat sheet, the glossary and the flashcards. Maths stays `$…$`.

        Raw HTML the model wrote in prose is escaped (the app shows it as text too: build_md(allow_html=False)) and an
        image that is not a data: URI becomes a plain link, so opening the notes in Obsidian or an editor preview loads
        nothing; code spans, fences and `$…$` are left as written. A hand-drawn SVG carries its `d-*` classes' styling as
        presentation attributes in `currentColor` (the app's CSS is not there), so it reads in a light or a dark theme.
        A check the tutor asked again (`again`) appears once, where it was asked last.

File names: <slug of the title>-<yyyy-mm-dd>.html|md (ASCII only, so the Content-Disposition needs no encoding); a
title with no ASCII letters or digits falls back to the session id. The HTML copy leaves out the run's metadata (usage,
adapter, model, pinned / renamed, library).
"""
from __future__ import annotations

import html
import json
import re
import time
from pathlib import Path

from .. import export as rexport
from . import catalog, view
from .store import slug

HERE = Path(__file__).parent
STATIC = HERE / "static"
ASSETS = HERE.parent / "assets"
FORMATS = ("html", "md")

# what the saved file may do: run its own inline code, show inline images / fonts, frame the srcdoc widgets; nothing it
# can reach over a network (no connect, no remote src of any kind), no form posts, no <base>
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; "
       "media-src data: blob:; frame-src 'self' about: data: blob:; connect-src 'none'; object-src 'none'; base-uri 'none'; "
       "form-action 'none'")


def filename(s: dict, fmt: str, now: float | None = None) -> str:
    day = time.strftime("%Y-%m-%d", time.localtime(time.time() if now is None else now))
    base = slug(s.get("title") or s.get("topic") or "", 60, fallback="") or slug(s.get("id") or "", 60, fallback="lesson")
    return f"{base}-{day}.{fmt}"


def build(s: dict, fmt: str, rendered: dict, now: float | None = None) -> tuple[bytes, str, str]:
    now = time.time() if now is None else now
    if fmt == "md":
        return notes_md(s, now).encode("utf-8"), "text/markdown; charset=utf-8", filename(s, "md", now)
    return lesson_html(rendered, now).encode("utf-8"), "text/html; charset=utf-8", filename(s, "html", now)


# --------------------------------------------------------------------------- the lesson as one HTML file
def embed_json(obj) -> str:
    """JSON that is safe inside a <script> element: no `<`, `>` or `&` survive as characters (a "</script>" or "<!--" in a
    model's text cannot end the element), nor the two line separators old parsers choke on."""
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    for a, b in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"), (" ", "\\u2028"), (" ", "\\u2029")):
        text = text.replace(a, b)
    return text


def uses(rendered: dict) -> dict:
    text = json.dumps(rendered, ensure_ascii=False)
    mermaid = any(b.get("type") == "diagram" and b.get("engine") != "svg"
                  for m in rendered.get("messages") or [] for b in m.get("blocks") or [])
    return {"katex": "katex-src" in text or bool(re.search(r"(?<!\\)\$[^$\n]+\$", text)),
            "code": "<pre><code" in text or "<code class=" in text, "mermaid": mermaid}


PRIVATE = ("usage", "adapter", "model", "pinned", "renamed", "version", "next", "prefetch", "library")    # how it was made, not what was taught


def lesson_html(rendered: dict, now: float) -> str:
    s = {k: v for k, v in rendered.items() if k not in PRIVATE}
    s["pending"], s["error"] = None, None
    u = uses(s)
    data = {"app": "learner-general", "saved": now, "session": s, "catalog": catalog.for_form(),
            "groups": [{"key": k, "label": v} for k, v in catalog.GROUPS]}
    page = (STATIC / "index.html").read_text(encoding="utf-8")

    def asset(url: str) -> Path | None:
        for prefix, base in (("/assets/", ASSETS), ("/static/", STATIC)):
            if url.startswith(prefix):
                p = (base / url[len(prefix):]).resolve()
                return p if base.resolve() in p.parents and p.is_file() else None
        return None

    def wanted(url: str) -> bool:
        if "/vendor/katex/" in url:
            return u["katex"]
        if "/vendor/highlight/" in url:
            return u["code"]
        if "/vendor/mermaid/" in url:
            return u["mermaid"]
        return True

    def style(m: re.Match) -> str:
        url, rest = m.group(1), m.group(2)
        if not wanted(url):
            return ""
        css = rexport.katex_css() if url.endswith("katex/katex.min.css") else (asset(url) or Path("/nonexistent")).read_text(encoding="utf-8")
        ident = re.search(r'\bid="([^"]+)"', rest)
        return (f'<style id="{ident.group(1)}">' if ident else "<style>") + str(rexport._css(css)) + "</style>"

    def script(m: re.Match) -> str:
        url = m.group(1)
        if not wanted(url):
            return ""
        p = asset(url)
        if p is None:
            raise FileNotFoundError(f"the app links {url}, which is not a file under harness/")
        js = "<script>" + str(rexport._js(p.read_text(encoding="utf-8"))) + "</script>"
        if url.endswith("general.js"):           # the session goes right before the script that reads it
            js = f'<script type="application/json" id="lg-session">{embed_json(data)}</script>\n' + js
        return js

    page = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>', f'<meta http-equiv="Content-Security-Policy" content="{CSP}">', page, count=1)
    page = re.sub(r'<link rel="stylesheet" href="([^"]+)"([^>]*)>', style, page)
    page = re.sub(r'<script src="([^"]+)"></script>', script, page)
    hljs = ("<script>(function(){var k=document.documentElement.dataset.theme==='dark',l=document.getElementById('hljs-light'),"
            "d=document.getElementById('hljs-dark');if(l)l.disabled=k;if(d)d.disabled=!k;})();</script>")
    page = page.replace("</head>", (hljs if u["code"] else "") + '<meta name="learner-saved-copy" content="1">\n</head>', 1)
    page = re.sub(r"<title>[^<]*</title>", lambda m: f"<title>{html.escape(str(s.get('title') or s.get('topic') or 'Lesson'))} · Learner General</title>", page, count=1)
    page = re.sub(r'<body class="', '<body class="lg-static ', page, count=1)
    if 'id="lg-session"' not in page:
        raise RuntimeError("static/index.html no longer loads general.js with <script src>; the export cannot embed the session")
    return page


# --------------------------------------------------------------------------- study notes in Markdown
FENCE = re.compile(r"^\s*(```|~~~)")
OPEN = re.compile(r"^:::\s*([A-Za-z][\w-]*)\s*(.*?)\s*$")
CLOSE = re.compile(r"^:::\s*$")


def one_line(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def heading(text) -> str:
    return inert(one_line(text).lstrip("#").strip()) or "Untitled"


def indent(text: str, pad: str) -> str:
    lines = str(text or "").strip("\n").split("\n")
    return "\n".join([lines[0]] + [(pad + ln) if ln.strip() else "" for ln in lines[1:]])


def quote(text: str, head: str) -> str:
    """`> [!question] Quick check` followed by the text, every line quoted (a blank line stays inside the callout)."""
    body = "\n".join(("> " + ln) if ln.strip() else ">" for ln in str(text or "").strip("\n").split("\n"))
    return f"> {head}\n{body}"


PROTECT = re.compile(r"(`+)[\s\S]*?\1|\$\$[\s\S]*?\$\$|(?<![\\$])\$[^$\n]+\$")          # code spans and maths: as written
TAG = re.compile(r"<(?=/?[A-Za-z][\w:-]*(?:\s[^<>]*)?/?>|!--|!\[CDATA\[|\?)")
AUTOLINK = re.compile(r"<(?:https?://|mailto:)[^\s<>]+>")
IMAGE = re.compile(r"!\[([^\]\n]*)\]\(\s*(?!data:image/)([^)\s]+)[^)]*\)", re.I)


def inert(text) -> str:
    """Prose as the app shows it: a raw tag (`<iframe …>`, `<img src=…>`, `<!-- -->`) becomes text, an image that is not
    a data: URI becomes a link — outside code spans, fences and maths, which stay exactly as written."""
    def prose(seg: str) -> str:
        keep: list[str] = []
        seg = AUTOLINK.sub(lambda m: keep.append(m.group(0)) or f"\x00{len(keep) - 1}\x00", seg)
        seg = IMAGE.sub(lambda m: f"[{m.group(1) or 'image'}]({m.group(2)})", seg)
        seg = TAG.sub("&lt;", seg)
        return re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], seg)

    out, fence = [], None
    for ln in str(text or "").split("\n"):
        f = FENCE.match(ln)
        if fence or f:
            out.append(ln)
            if f:
                fence = None if fence and f.group(1) == fence else (fence or f.group(1))
            continue
        parts, last = [], 0
        for m in PROTECT.finditer(ln):
            parts += [prose(ln[last:m.start()]), m.group(0)]
            last = m.end()
        out.append("".join(parts) + prose(ln[last:]))
    return "\n".join(out)


SVG_STYLE = {                                   # the app's d-* classes (style.css), as attributes that follow the theme
    "d-node": {"fill": "currentColor", "fill-opacity": ".07", "stroke": "currentColor", "stroke-opacity": ".45", "stroke-width": "1.2"},
    "d-accent": {"fill": "currentColor", "fill-opacity": ".16", "stroke": "currentColor", "stroke-width": "1.6"},
    "d-edge": {"fill": "none", "stroke": "currentColor", "stroke-opacity": ".8", "stroke-width": "1.4"},
    "d-muted": {"fill": "currentColor", "stroke": "currentColor", "opacity": ".55"},
    "d-text": {"fill": "currentColor", "font-family": "sans-serif", "font-size": "18"},
    "d-label": {"fill": "currentColor", "fill-opacity": ".65", "font-family": "sans-serif", "font-size": "16"},
}
SVG_TAG = re.compile(r'<([a-zA-Z]+)((?:\s+[\w:-]+="[^"]*")*)\s*(/?)>')


def svg_for_notes(svg: str) -> str:
    """A sanitised SVG whose look came from the app's CSS classes: each d-* class's styling written onto the element
    (an attribute the model set wins), so it does not turn into black boxes outside the app."""
    def one(m: re.Match) -> str:
        tag, attrs, closed = m.group(1), m.group(2), m.group(3)
        have = dict(re.findall(r'([\w:-]+)="([^"]*)"', attrs))
        add: dict[str, str] = {}
        for c in have.get("class", "").split():
            for k, v in SVG_STYLE.get(c, {}).items():
                add.setdefault(k, v)
        if tag == "svg" and "font-family" not in have:
            add["font-family"] = "sans-serif"
        extra = "".join(f' {k}="{v}"' for k, v in add.items() if k not in have)
        return f"<{tag}{attrs}{extra}{' /' if closed else ''}>"
    return SVG_TAG.sub(one, svg)


def no_details_close(text: str) -> str:
    """Text placed inside <details>: a `</details>` of its own would close the fold early."""
    return re.sub(r"</(details|summary)", r"&lt;/\1", str(text or ""), flags=re.I)


def callouts(md: str) -> tuple[str, list[str]]:
    """`:::kind Title … :::` containers (the app's dialect) -> Obsidian callouts `> [!kind] Title`, nesting kept, code
    fences left alone. Returns (markdown, cheat sheets): a container titled "Cheat sheet" is lifted out for its own section."""
    out: list[str] = []
    cheats: list[str] = []
    stack: list[list] = []                  # [kind, title, lines] per open container
    fence = None

    def sink() -> list[str]:
        return stack[-1][2] if stack else out

    for ln in inert(md).split("\n"):
        f = FENCE.match(ln)
        if fence:
            sink().append(ln)
            if f and f.group(1) == fence:
                fence = None
            continue
        if f:
            fence = f.group(1)
            sink().append(ln)
            continue
        m = OPEN.match(ln)
        if m and not CLOSE.match(ln):
            stack.append([m.group(1).lower(), one_line(m.group(2)), []])
            continue
        if CLOSE.match(ln) and stack:
            kind, title, lines = stack.pop()
            body = "\n".join(lines).strip("\n")
            kind = "note]-" if kind == "hidden" else kind + "]"        # :::hidden (a reveal) -> a folded callout
            block = f"> [!{kind}" + (f" {title}" if title else "") + ("\n" + "\n".join(("> " + x) if x.strip() else ">" for x in body.split("\n")) if body else "")
            if not stack and re.fullmatch(r"cheat ?sheet", title, re.I):
                cheats.append(block)
                continue
            sink().extend(block.split("\n"))
            continue
        sink().append(ln)
    while stack:                             # an unclosed container keeps its text
        kind, title, lines = stack.pop()
        sink().extend([f"**{title or kind.title()}**", ""] + lines)
    return "\n".join(out).strip("\n"), cheats


CHUNK_HEAD = re.compile(r"^\s*#{2,4}\s*\d+\s*[·.:)\-—].*$", re.M)


def block_md(b: dict, cheats: list[str], first: bool = False) -> str:
    t = b.get("type")
    if t == "markdown":
        md = b.get("md") or ""
        if first:                            # the tutor's own "### 2 · …" heading: the section heading already says it
            md = CHUNK_HEAD.sub("", md, count=1)
        text, found = callouts(md)
        cheats.extend(found)
        return text
    if t == "diagram":
        cap = f"\n\n*{inert(one_line(b.get('caption')))}*" if one_line(b.get("caption")) else ""
        if b.get("engine") == "svg":
            svg = svg_for_notes(view.sanitize_svg(b.get("source") or ""))
            return (svg + cap) if svg else ""
        src = str(b.get("source") or "").strip("\n").replace("```", "'''")
        return f"```mermaid\n{src}\n```{cap}"
    if t == "widget":
        cap = f" {inert(one_line(b.get('caption')))}" if one_line(b.get("caption")) else ""
        return f"*(interactive widget: {inert(one_line(b.get('title'))) or 'Interactive'})*{cap}"
    if t == "steps":
        title = re.sub(r"^worked example\s*[:·—-]\s*", "", one_line(b.get("title")), flags=re.I) or "Worked example"
        items = [f"{i}. {indent(callouts(st.get('md') or '')[0], '   ')}" for i, st in enumerate(b.get("steps") or [], 1)]
        return f"**Worked example: {title}**\n\n" + "\n".join(items)
    if t == "check":                                    # (notes_md leaves out every copy but the last of a re-asked check)
        lines = [inert(str(b.get("prompt") or "").strip())]
        opts = b.get("options") or []
        if opts:
            lines.append("")
            lines += [f"- {chr(65 + i)}. {inert(one_line(o.get('label')))}" for i, o in enumerate(opts)]
        out = quote("\n".join(lines), "[!question] Quick check")
        right = [(chr(65 + i), o) for i, o in enumerate(opts) if o.get("value") == b.get("answer")]
        if right:
            letter, o = right[0]
            ans = f"**{letter}. {one_line(o.get('label'))}**\n\n{str(b.get('explain') or '').strip()}"
            summary = "Answer"
        else:
            ans = str(b.get("explain") or "").strip()
            summary = "What to look for"
        ans = inert(ans)
        return out + f"\n\n<details><summary>{summary}</summary>\n\n{no_details_close(ans)}\n\n</details>"
    return ""                                # question / plan / map / recall: covered by their own sections


def notes_md(s: dict, now: float | None = None) -> str:
    now = time.time() if now is None else now
    day = lambda ts: time.strftime("%Y-%m-%d", time.localtime(float(ts or now)))   # noqa: E731
    title = heading(s.get("title") or s.get("topic"))
    labels = {t["key"]: t["label"] for t in catalog.TOOLS}
    out = ["---", f"title: {json.dumps(title, ensure_ascii=False)}", f"topic: {json.dumps(one_line(s.get('topic')), ensure_ascii=False)}",
           f"created: {day(s.get('created'))}", f"saved: {day(now)}", f"source: {json.dumps('Learner General session ' + str(s.get('id')))}",
           "tags: [learner-general]", "---", "", f"# {title}", ""]
    p = s.get("profile") or {}
    about = [f"**{k}:** {inert(one_line(p.get(f + '_label') or p.get(f)))}" for k, f in (("Goal", "goal"), ("Level", "level"), ("Time", "time"))
             if one_line(p.get(f + "_label") or p.get(f))]
    if p.get("tools"):
        about.append("**Learning with:** " + ", ".join(one_line(labels.get(t, t)) for t in p["tools"]))
    if about:
        out += ["  \n".join(about), ""]                    # one line each (a Markdown hard break)

    chunks = (s.get("plan") or {}).get("chunks") or []
    order = {c.get("id"): i for i, c in enumerate(chunks, 1)}
    if chunks:
        out += ["## Plan", ""]
        for i, c in enumerate(chunks, 1):
            box = "x" if c.get("status") == "done" else " "
            here = " *(you are here)*" if c.get("status") == "current" else ""
            goal = f" — {inert(one_line(c.get('goal')))}" if one_line(c.get("goal")) else ""
            out.append(f"- [{box}] **{i} · {heading(c.get('title'))}** · ~{c.get('minutes') or '?'} min{goal}{here}")
        out.append("")

    cheats: list[str] = []
    msgs = s.get("messages") or []
    current = None
    last_ask: dict[str, int] = {}                          # a re-asked check: printed once, where it was asked last
    for i, m in enumerate(msgs):
        for j, b in enumerate(m.get("blocks") or []):
            if b.get("type") == "check":
                last_ask[b.get("again") or b.get("id")] = (i, j)

    def key(m: dict):
        if m.get("stage") == "done":
            return "wrap"
        return m.get("chunk") or current

    for i, m in enumerate(msgs):
        if m.get("role") != "tutor" or m.get("stage") not in ("teach", "done"):
            continue
        k = key(m)
        first = k != current
        if first:
            current = k
            if k == "wrap":
                out += ["## Wrap-up", ""]
            else:
                c = next((x for x in chunks if x.get("id") == k), None)
                out += [f"## {order.get(k, '?')} · {heading(c.get('title') if c else k)}" if c else "## More", ""]
        else:
            prev = msgs[i - 1] if i else None             # a question on the same chunk, not a go-ahead: keep it
            if prev and prev.get("role") == "learner" and not prev.get("answers") and str(prev.get("text") or "").strip():
                out += [quote(inert(str(prev["text"])), "[!question] You asked"), ""]
        for j, b in enumerate(m.get("blocks") or []):
            if b.get("type") == "check" and last_ask.get(b.get("again") or b.get("id"), (i, j)) != (i, j):
                continue
            text = block_md(b, cheats, first and b.get("type") == "markdown")
            if b.get("type") == "markdown" and text.strip():
                first = False
            if text.strip():
                out += [text, ""]

    if cheats:
        out += ["## Cheat sheet", ""]
        for c in cheats:
            out += [c, ""]
    gl = s.get("glossary") or []
    if gl:
        out += ["## Glossary", ""]
        out += [f"- **{inert(one_line(g.get('term')))}** — {inert(one_line(g.get('definition')))}" for g in gl]
        out.append("")
    cards = s.get("recall") or []
    if cards:
        out += ["## Flashcards", ""]
        for c in cards:
            out.append(f"- **Q.** {indent(inert(str(c.get('prompt') or '').strip()), '  ')}")
            out.append(f"  **A.** {indent(inert(str(c.get('answer') or '').strip()), '  ')}")
        out.append("")
    out += ["---", f"*Saved from Learner General on {day(now)}.*", ""]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))
