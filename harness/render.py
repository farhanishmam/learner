"""page.json -> HTML. Agents never write HTML; this is the single place UI is produced.

  render(workdir, out)          workdir holds page.json (+ diagrams.json, figures)
  render_fixture(kind, out)     renders harness/fixtures/<kind>.json (design iteration)
  sync_assets(out)              copies harness/assets -> out/assets
  output_paths(page, out)       where a page lands (shared with check.py)
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import threading
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup
from markdown_it import MarkdownIt
from mdit_py_plugins.amsmath import amsmath_plugin
from mdit_py_plugins.container import container_plugin
from mdit_py_plugins.deflist import deflist_plugin
from mdit_py_plugins.dollarmath import dollarmath_plugin
from mdit_py_plugins.footnote import footnote_plugin

from . import prefs
from .graph import prepare as prepare_graph
from .ingest import slugify
from .recall import prepare as prepare_recall

HERE = Path(__file__).resolve().parent
CALLOUTS = {
    "intuition": "Intuition", "analogy": "Analogy", "example": "Example", "pitfall": "Pitfall", "history": "History",
    "definition": "Definition", "theorem": "Theorem", "lemma": "Lemma", "corollary": "Corollary", "proposition": "Proposition",
    "proof": "Proof", "note": "Note", "why": "Why this works", "hidden": "Hidden",
}
COLLAPSED = {"proof", "hidden"}


# --------------------------------------------------------------------------- markdown
def _math_inline(self, tokens, idx, options, env):
    return f'<span class="katex-src" data-display="0">{html.escape(tokens[idx].content)}</span>'


def _math_block(self, tokens, idx, options, env):
    return f'<div class="katex-src" data-display="1">{html.escape(tokens[idx].content)}</div>\n'


def _make_container(kind: str, md: MarkdownIt):
    def render(self, tokens, idx, options, env):
        tok = tokens[idx]
        if tok.nesting == 1:
            info = tok.info.strip()
            title = info[len(kind):].strip() if info.lower().startswith(kind) else ""
            label = CALLOUTS[kind]
            # the title is inline Markdown like body text ($maths$, `code`, *em*), through a parser of the same dialect that
            # always escapes raw HTML (as titles always were: "vector<int>" stays text on a Research page too); its own
            # env, so a title never touches the footnotes
            title = md.renderInline(title, {}).strip() if title else ""
            t = f'<span class="t">{title}</span>' if title else ""
            if kind == "hidden":
                return f'<details class="reveal"><summary>{title or "Show"}</summary><div class="reveal-body">'
            if kind in COLLAPSED:
                return f'<details class="callout callout-{kind}"><summary><div class="callout-title">{label}{t}</div></summary><div class="callout-body">'
            return f'<aside class="callout callout-{kind}"><div class="callout-title">{label}{t}</div>'
        if kind == "hidden":
            return "</div></details>\n"
        if kind in COLLAPSED:
            return "</div></details>\n"
        return "</aside>\n"
    return render


def build_md(allow_html: bool = True) -> MarkdownIt:
    """The page's Markdown dialect. `allow_html=False` escapes raw HTML instead of passing it through (chat answers)."""
    md = MarkdownIt("commonmark", {"html": allow_html, "typographer": True}).enable(["table", "strikethrough"])
    md.use(dollarmath_plugin, allow_space=True, allow_digits=True, double_inline=True)
    md.use(amsmath_plugin)
    md.use(footnote_plugin)
    md.use(deflist_plugin)
    titles = md if not allow_html else build_md(allow_html=False)   # callout titles: inline Markdown, raw HTML escaped
    for kind in CALLOUTS:
        md.use(container_plugin, name=kind, render=_make_container(kind, titles))
    md.add_render_rule("math_inline", _math_inline)
    md.add_render_rule("math_inline_double", _math_block)
    md.add_render_rule("math_block", _math_block)
    md.add_render_rule("math_block_label", _math_block)
    md.add_render_rule("amsmath", _math_block)
    md.add_render_rule("table_open", lambda self, t, i, o, e: '<div class="table-wrap"><table>')
    md.add_render_rule("table_close", lambda self, t, i, o, e: "</table></div>")
    return md


_MD = build_md()


def md_to_html(text: str | None) -> Markup:
    if not text:
        return Markup("")
    return Markup(_MD.render(str(text)))


def md_inline(text: str | None) -> Markup:
    if not text:
        return Markup("")
    return Markup(_MD.renderInline(str(text)))


# --------------------------------------------------------------------------- env
def general_url() -> str:
    """Where Learner General runs (`[general] port` in learner.toml, default 8766), for the top bar's app switcher."""
    from . import config
    return config.app_urls()["general"]                  # never raises: a broken learner.toml falls back to the defaults


def projects_url() -> str:
    """Where Learner Projects runs (`[projects] port`, default 8768), for the same switcher."""
    from . import config
    return config.app_urls()["projects"]


def build_env() -> Environment:
    env = Environment(loader=FileSystemLoader(str(HERE / "templates")), autoescape=select_autoescape(["html"]), trim_blocks=True, lstrip_blocks=True)
    env.filters["md"] = md_to_html
    env.filters["md_inline"] = md_inline
    env.globals["general_url"] = general_url()           # the app switcher's way to Learner General (base.html)
    env.globals["projects_url"] = projects_url()         # ... and to Learner Projects
    return env


def sync_assets(out: Path) -> Path:
    dst = Path(out) / "assets"
    src = HERE / "assets"
    dst.mkdir(parents=True, exist_ok=True)
    for f in src.rglob("*"):
        if f.is_dir():
            continue
        rel = f.relative_to(src)
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.stat().st_mtime < f.stat().st_mtime or target.stat().st_size != f.stat().st_size:
            shutil.copy2(f, target)
    return dst


# --------------------------------------------------------------------------- paths / media
def output_paths(page: dict, out: Path) -> tuple[Path, Path]:
    out = Path(out)
    meta = page["meta"]
    if page["type"] == "paper":
        d = out / "paper" / meta["slug"]
        return d, d / "index.html"
    tag = meta.get("tag") or (f"ch{int(meta['chapter_number']):02d}" if str(meta.get("chapter_number", "")).isdigit() else "chapter")
    d = out / "book" / meta["slug"]
    return d, d / f"{tag}-{slugify(meta['chapter_title'], 40)}.html"


def _resolve(workdir: Path, rel: str) -> Path | None:
    for base in (workdir, workdir.parent, workdir.parent.parent, workdir.parent.parent.parent):
        p = base / rel
        if p.exists():
            return p
    return None


def data_uri(path: Path) -> str:
    """A file as a data: URI (what the single-file export embeds instead of linking)."""
    import base64
    import mimetypes
    mime = mimetypes.guess_type(path.name)[0] or {"woff2": "font/woff2", "woff": "font/woff", "ttf": "font/ttf"}.get(path.suffix[1:], "application/octet-stream")
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def build_media(page: dict, workdir: Path, outdir: Path, valid_placements: set[str], skip: set[str] | None = None,
                diagrams: bool = True, inline: bool = False) -> tuple[dict[str, list], list]:
    """Figures (PDF crops) and generated diagrams keyed by placement. `diagrams=False` (prefs.json hides them) leaves the
    figures and drops every generated diagram. `inline=True` embeds each figure as a data: URI instead of copying it
    next to the page (the single-file export)."""
    media: dict[str, list] = {}
    leftovers: list = []
    skip = skip or set()
    if not inline:
        (outdir / "figures").mkdir(parents=True, exist_ok=True)
    for f in page.get("figures", []) or []:
        item = {"kind": "figure", "id": f["id"], "label": f.get("label"), "page": f.get("page"), "caption": f.get("caption", ""),
                "why_it_matters": f.get("why_it_matters"), "src": None}
        if f.get("path"):
            src = _resolve(workdir, f["path"])
            if src and inline:
                item["src"] = data_uri(src)
            elif src:
                dst = outdir / "figures" / src.name
                if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                    shutil.copy2(src, dst)
                item["src"] = f"figures/{src.name}"
        if not item["src"] and f.get("kind") == "table":
            continue                                  # tables: text is already in the page
        pl = f.get("placement")
        if pl and pl in valid_placements:
            media.setdefault(pl, []).append(item)
        elif pl != "none":
            leftovers.append(item)
    status = {}
    if (workdir / "diagrams.json").exists():
        status = json.loads((workdir / "diagrams.json").read_text(encoding="utf-8"))
    for d in (page.get("diagrams", []) or []) if diagrams else []:
        st = status.get(d["id"], {})
        item = {"kind": "diagram", "id": f"diagram-{d['id']}", "dkind": d["kind"], "title": d.get("title"), "caption": d.get("caption", ""), "html": None, "error": None}
        if st and not st.get("ok", False):
            item["error"] = st.get("error", "failed")
        elif d["kind"] == "mermaid":
            item["html"] = f'<pre class="mermaid">{html.escape(d["source"])}</pre>'
        elif d["kind"] == "svg":
            item["html"] = d["source"]
        elif d["kind"] == "plot":
            svg = workdir / "diagrams" / f"{d['id']}.svg"
            if svg.exists():
                s = svg.read_text(encoding="utf-8")
                s = s[s.index("<svg"):] if "<svg" in s else s
                item["html"] = mono_plot(s)
            else:
                item["error"] = "plot not executed — run `harness diagrams <workdir>` first"
        pl = d.get("placement", "")
        if pl in skip:
            print(f"[render] diagram {d['id']} at {pl!r} not shown: superseded by the interactive concept graph")
        elif pl in valid_placements:
            media.setdefault(pl, []).append(item)
        else:
            leftovers.append(item)
    return media, leftovers


# Plot colours -> the page's theme tokens (style.css --plot-*), so a baked matplotlib SVG is ink and greys in light and
# in dark: the prologue's cycle (harness/diagrams.py), the cycle before it, matplotlib's tab10 (a script that names
# "C0"…"C9" or "tab:blue") and the axis / text greys. Matplotlib writes colours in style="" properties, where var() works.
_PLOT_SERIES = (("#111111", "#2f6fdf", "#1f77b4", "#9467bd"), ("#5c5c5c", "#d9480f", "#ff7f0e", "#8c564b"),
                ("#9c9c9c", "#0f9d8a", "#2ca02c", "#e377c2"), ("#3a3a3a", "#7c5cff", "#d62728", "#17becf"),
                ("#7c7c7c", "#9a6b2f", "#bcbd22"), ("#bdbdbd", "#4338ca", "#7f7f7f"))
_PLOT_MAP = {c: f"var(--plot-{i})" for i, cs in enumerate(_PLOT_SERIES, 1) for c in cs}
_PLOT_MAP.update({c: "var(--plot-text)" for c in ("#7a7f87", "#696969")})
_PLOT_MAP.update({c: "var(--plot-axis)" for c in ("#8b939e", "#8a8a8a")})
_PLOT_HEX = re.compile(r"(?<=[:\s])#[0-9a-fA-F]{6}\b")


def mono_plot(svg: str) -> str:
    """A plot SVG with its known colours (inside style properties) turned into theme tokens; others are left alone."""
    def style(m: re.Match) -> str:
        return 'style="' + _PLOT_HEX.sub(lambda h: _PLOT_MAP.get(h.group(0).lower(), h.group(0)), m.group(1)) + '"'
    return re.sub(r'style="([^"]*)"', style, svg)


def valid_placements_for(page: dict) -> set[str]:
    v = {"overview", "lineage", "results", "walkthrough", "summary", "exercises", "concept-map"}
    if page["type"] == "paper":
        v |= {f"concept:{c['id']}" for c in page.get("concepts", [])}
        v |= {f"walkthrough:{i + 1}" for i in range(len((page.get("walkthrough") or {}).get("steps", [])))}
    else:
        v |= {f"section:{s['id']}" for s in page.get("sections", [])}
    return v


def has_verification(page: dict) -> bool:
    v = page.get("verification") or {}
    return bool(v.get("fidelity_issues") or v.get("example_recheck") or v.get("exercise_disagreements") or v.get("unconfirmed_history")
                or (v.get("coverage") or {}).get("missing"))


# --------------------------------------------------------------------------- render
def page_context(page: dict, workdir: Path, outdir: Path, *, inline: bool = False) -> dict:
    """Everything the page templates need, minus what only the site render adds (book nav, site links).
    `inline=True` is the single-file export: figures embedded, site links off."""
    show = prefs.show_map(workdir)                      # <workdir>/prefs.json: which blocks this page shows (all, by default)
    graph = prepare_graph(page, md_to_html) if show["graphs"] else None
    recall = prepare_recall(page, md_to_html) if show["recall"] else None
    media, leftovers = build_media(page, workdir, outdir, valid_placements_for(page), {"concept-map"} if graph else set(),
                                   diagrams=show["diagrams"], inline=inline)
    ctx = {
        "page": page, "media": media, "leftovers": leftovers, "assets": "../../assets", "home": "../../index.html",
        "graph": graph, "cg_refs": {n["href"]: n["id"] for n in (graph["nodes"] if graph else []) if n["href"]},
        "recall": recall, "show": show, "inline": None,
        "source_file": page["meta"].get("source_file"), "has_verification": has_verification(page) and show["verification"],
        "source_kind": "paper" if page["type"] == "paper" else "book",
        "has_toc": True, "has_reveal": True, "is_home": False,
    }
    hidden = [k for k, on in show.items() if not on]
    if hidden:
        print(f"[render] hidden by {workdir / prefs.FILE}: {', '.join(hidden)}")
    if page["type"] == "paper":
        ctx.update(title=page["meta"]["title"], kind_label="paper",
                   concept_names={c["id"]: c["name"] for c in page["concepts"]},
                   placed_figures=sum(1 for f in page.get("figures", []) or [] if f.get("path")))
    else:
        ctx.update(title=f"{page['meta']['chapter_title']} — {page['meta']['book_title']}", kind_label="book chapter",
                   nav={"prev": None, "next": None})
    return ctx


def render(workdir: Path, out: Path = Path("output")) -> Path:
    workdir, out = Path(workdir), Path(out)
    page = json.loads((workdir / "page.json").read_text(encoding="utf-8"))
    env = build_env()
    sync_assets(out)
    outdir, html_path = output_paths(page, out)
    outdir.mkdir(parents=True, exist_ok=True)
    ctx = page_context(page, workdir, outdir)
    if ctx["recall"]:                                   # the deck as files next to the page: Anki (tab-separated) and CSV
        from .recall import write_exports
        ctx["recall"]["exports"] = write_exports(page, outdir, html_path, md_to_html)
    if page["type"] == "paper":
        tpl = env.get_template("paper.html")
        html_path.write_text(tpl.render(**ctx), encoding="utf-8")
        m = page["meta"]
        (outdir / "card.json").write_text(json.dumps({
            "kind": "paper", "slug": m["slug"], "title": m["title"], "authors": ", ".join(m.get("authors") or []),
            "year": m.get("year"), "venue": m.get("venue"), "one_liner": m.get("one_liner"), "reading_minutes": m.get("reading_minutes"),
            "concepts": len(page["concepts"]), "file": f"paper/{m['slug']}/index.html"}, indent=2), encoding="utf-8")
    else:
        chapters = _update_book_index(page, outdir, html_path, env)
        idx = next((i for i, c in enumerate(chapters) if c["file"] == html_path.name), 0)
        ctx["nav"] = {"prev": _navlink(chapters[idx - 1]) if idx > 0 else None,
                      "next": _navlink(chapters[idx + 1]) if idx + 1 < len(chapters) else None}
        tpl = env.get_template("book_chapter.html")
        html_path.write_text(tpl.render(**ctx), encoding="utf-8")
    _update_site(out, env)
    print(f"[render] {html_path}")
    return html_path


def _navlink(c: dict) -> dict:
    return {"file": c["file"], "label": f"Ch. {c['number']}" if c.get("number") else c["title"]}


def _update_book_index(page: dict, outdir: Path, html_path: Path, env: Environment) -> list[dict]:
    meta = page["meta"]
    idx_file = outdir / "chapters.json"
    chapters = json.loads(idx_file.read_text(encoding="utf-8")) if idx_file.exists() else []
    entry = {"tag": meta.get("tag"), "number": meta.get("chapter_number"), "title": meta["chapter_title"], "file": html_path.name,
             "sections": len(page["sections"]), "exercises": len(page["exercises"]), "study_minutes": meta.get("study_minutes")}
    chapters = [c for c in chapters if c["file"] != html_path.name] + [entry]
    def key(c):
        n = c.get("number")
        try:
            return (0, float(n))
        except (TypeError, ValueError):
            return (1, str(c.get("tag") or c["title"]))
    chapters.sort(key=key)
    idx_file.write_text(json.dumps(chapters, indent=2), encoding="utf-8")
    book = {"title": meta["book_title"], "authors": meta.get("authors") or []}
    (outdir / "index.html").write_text(env.get_template("book_index.html").render(
        title=meta["book_title"], kind_label="book", book=book, chapters=chapters, assets="../../assets", home="../../index.html",
        source_file=meta.get("source_file"), has_toc=False, has_reveal=False, is_home=False), encoding="utf-8")
    (outdir / "card.json").write_text(json.dumps({"kind": "book", "slug": meta["slug"], "title": meta["book_title"],
        "authors": ", ".join(book["authors"]), "dir": f"book/{meta['slug']}", "file": f"book/{meta['slug']}/index.html", "chapters": chapters}, indent=2), encoding="utf-8")
    return chapters


def _cards(folder: Path) -> list[dict]:
    out = []
    for c in sorted(folder.glob("*/card.json")) if folder.exists() else []:
        try:
            out.append(json.loads(c.read_text(encoding="utf-8")))
        except (OSError, ValueError):                  # a card half-written by another process: skip it this time
            continue
    return sorted(out, key=lambda x: (x.get("title") or "").lower())


def _update_site(out: Path, env: Environment) -> None:
    """The base site: output/index.html lists every paper and book (from the card.json each render writes) and every topic
    saved from Learner General (topic/<id>/card.json, harness/general/library.py) under the upload panel (`harness serve`
    makes it live; opened from disk it explains how)."""
    papers, books, topics = _cards(out / "paper"), _cards(out / "book"), _cards(out / "topic")
    page = env.get_template("site.html").render(
        title="Learner Research", papers=papers, books=books, topics=topics, assets="assets", home="index.html", source_file=None,
        catalog=prefs.for_form(), depths=list(prefs.DEPTHS),
        has_toc=False, has_reveal=False, is_home=True)
    tmp = out / f".index.html.{os.getpid()}.{threading.get_ident()}.tmp"   # two apps may rebuild it at once (render, General's Save)
    tmp.write_text(page, encoding="utf-8")
    os.replace(tmp, out / "index.html")


def build_site(out: Path = Path("output")) -> Path:
    """(Re)write output/index.html + assets without touching any page — what `harness serve` does on start so the upload
    panel exists even in a library with no pages yet."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    sync_assets(out)
    _update_site(out, build_env())
    return out / "index.html"


def _title_of(html_file: Path) -> str | None:
    if not html_file.exists():
        return None
    m = re.search(r"<title>(.*?)</title>", html_file.read_text(encoding="utf-8"), re.S)
    return html.unescape(m.group(1)).split(" — ")[0].strip() if m else None


# --------------------------------------------------------------------------- fixtures
def render_fixture(kind: str, out: Path = Path("output")) -> Path:
    from .diagrams import process
    src = HERE / "fixtures" / f"{kind}.json"
    workdir = Path("work") / "fixtures" / kind
    workdir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, workdir / "page.json")
    fig = workdir / "figures"
    fig.mkdir(exist_ok=True)
    _placeholder_png(fig / "fixture-fig.png")
    process(workdir)
    render(workdir, out)
    return workdir


def _placeholder_png(path: Path) -> None:
    if path.exists():
        return
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    fig, ax = plt.subplots(figsize=(5, 3))
    x = np.linspace(0, 6, 200)
    for k in (1, 2, 3):
        ax.plot(x, np.sin(k * x) / k, label=f"k={k}")
    ax.set_title("placeholder figure (stands in for a PDF crop)")
    ax.legend()
    fig.savefig(path, dpi=110, bbox_inches="tight")
    plt.close(fig)
