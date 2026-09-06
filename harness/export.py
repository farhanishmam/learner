"""`harness export <workdir> [--to file.html]` — one self-contained HTML file per study page.

The site render links a page to output/assets/ (the stylesheet, the vendored KaTeX / highlight.js / Mermaid, KaTeX's
fonts) and copies its figures next to it. The export puts all of that inside the file: styles inline, scripts inline,
fonts and figures as data: URIs, the recall deck's Anki / CSV downloads as data: links, site navigation off. Only what
the page uses is embedded — Mermaid (3.4 MB) goes in only when the page has a Mermaid diagram, KaTeX only when there
is maths, highlight.js only when there is code. The file opens from anywhere (mail, a phone, a USB stick) with nothing
beside it, works offline, and passes the same HTML audit `harness check` runs on site pages.

  harness export <workdir>                 -> output/export/<slug>.html   (chapters: <slug>-chNN-<title>.html)
  harness export <workdir> --to my.html
  harness render <workdir> --inline        the normal render, then the export
  harness study  <file> ... --inline       the export at the end of a run
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from markupsafe import Markup

from .render import HERE, build_env, data_uri, md_to_html, output_paths, page_context

ASSETS = HERE / "assets"
FONT_SRC_RE = re.compile(r"url\((fonts/[^)]+)\) format\(\"(woff2|woff|truetype)\"\)")


# --------------------------------------------------------------------------- the bundle
def _css(text: str) -> Markup:
    return Markup(text.replace("</style", "<\\/style"))


def _js(text: str) -> Markup:
    """Script text that is safe inside an inline <script>: '</script' would end the element and '<!--' would put the
    parser into its escaped state; both survive as JS with a backslash the language ignores."""
    return Markup(text.replace("</script", "<\\/script").replace("<!--", "<\\!--"))


def katex_css() -> str:
    """katex.min.css with the woff2 fonts embedded; the woff / ttf fallbacks are dropped (every current browser reads woff2)."""
    css = (ASSETS / "vendor" / "katex" / "katex.min.css").read_text(encoding="utf-8")

    def font(m: re.Match) -> str:
        if m.group(2) != "woff2":
            return ""
        return f'url({data_uri(ASSETS / "vendor" / "katex" / m.group(1))}) format("woff2")'

    css = FONT_SRC_RE.sub(font, css)
    css = re.sub(r",{2,}", ",", css)
    return re.sub(r",(?=[;}])", "", css)


def bundle(html: str) -> dict:
    """What to embed, decided from a first render of the page: every asset the site links, minus the ones unused here."""
    katex = 'class="katex-src"' in html
    code = "<pre><code" in html or "<code class=" in html
    mermaid = 'class="mermaid"' in html
    css = ((katex_css() + "\n") if katex else "") + (ASSETS / "style.css").read_text(encoding="utf-8")
    scripts = []
    if katex:
        scripts.append((ASSETS / "vendor" / "katex" / "katex.min.js").read_text(encoding="utf-8"))
    if code:
        scripts.append((ASSETS / "vendor" / "highlight" / "highlight.min.js").read_text(encoding="utf-8"))
    if mermaid:
        scripts.append((ASSETS / "vendor" / "mermaid" / "mermaid.min.js").read_text(encoding="utf-8"))
    scripts.append((ASSETS / "app.js").read_text(encoding="utf-8"))
    return {
        "css": _css(css),
        "hljs_light": _css((ASSETS / "vendor" / "highlight" / "github.min.css").read_text(encoding="utf-8")) if code else Markup(""),
        "hljs_dark": _css((ASSETS / "vendor" / "highlight" / "github-dark.min.css").read_text(encoding="utf-8")) if code else Markup(""),
        "scripts": [_js(s) for s in scripts],
        "uses": {"katex": katex, "code": code, "mermaid": mermaid},
    }


# --------------------------------------------------------------------------- export
def export_name(page: dict, out: Path) -> str:
    """<slug>.html for a paper; <slug>-<chapter file stem>.html for a chapter (the site's file name, prefixed)."""
    _, html_path = output_paths(page, out)
    slug = page["meta"]["slug"]
    return f"{slug}.html" if html_path.name == "index.html" else f"{slug}-{html_path.stem}.html"


def export(workdir: Path, out: Path = Path("output"), to: Path | None = None) -> Path:
    from .check import check_html
    from .recall import inline_exports
    workdir, out = Path(workdir), Path(out)
    page = json.loads((workdir / "page.json").read_text(encoding="utf-8"))
    target = Path(to) if to else out / "export" / export_name(page, out)
    target.parent.mkdir(parents=True, exist_ok=True)
    env = build_env()
    ctx = page_context(page, workdir, target.parent, inline=True)
    if ctx["recall"]:
        ctx["recall"]["exports"] = inline_exports(page, md_to_html)
    tpl = env.get_template("paper.html" if page["type"] == "paper" else "book_chapter.html")
    ctx["inline"] = bundle(tpl.render(**ctx))            # first pass: what the page uses; second pass: embed exactly that
    target.write_text(tpl.render(**ctx), encoding="utf-8")
    issues: list = []
    stats = check_html(target, issues)
    for sev, where, msg in issues:
        if sev == "error" or "external resource" in msg and not msg.startswith("external resource data:"):
            print(f"[export] {sev.upper():<5} {where:<10} {msg}")
    uses = ", ".join(k for k, on in ctx["inline"]["uses"].items() if on) or "no libraries"
    print(f"[export] {target} ({target.stat().st_size / 1_000_000:.1f} MB; embedded: {uses}; "
          f"{stats['internal_links']} internal links checked)")
    return target
