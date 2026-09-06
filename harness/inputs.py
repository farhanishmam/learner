"""Inputs that are not PDFs: e-books (EPUB and the other formats MuPDF reflows) and Markdown / plain text.

  uv run harness ingest <file.epub|.md|.txt> --type paper|book       the same work/<type>/<slug>/ layout a PDF gets

Two routes, chosen by `kind_of(path)`:

  ebook     EPUB, MOBI, FB2, XPS, CBZ. PyMuPDF lays the book out on fixed pages (A4 at 11 pt, so the pagination is
            reproducible), then ingest.py's PDF path runs unchanged: the nav becomes the TOC, headings are matched from
            it, figures are cropped from the layout. Page numbers are those of that layout, not of any print edition —
            meta.json says "pages": "reflowed", and the page still cites them as p.N.
  markdown  Converted here, without a layout engine. Headings keep their levels, code fences and $math$ pass through
            verbatim, images that resolve next to the file are copied into figures/. Pages are synthetic: a new
            [[page N]] starts at every heading and every PAGE_CHARS characters, so slice / chunk / source anchors work
            exactly as for a PDF — meta.json says "pages": "synthetic".

Everything downstream (slice, chunk, the agents, render) reads the work directory only and never learns the difference.
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict
from pathlib import Path

PDF = {".pdf"}
EBOOK = {".epub", ".mobi", ".fb2", ".xps", ".cbz"}
MARKDOWN = {".md", ".markdown", ".mdown", ".txt", ".text"}
SUPPORTED = PDF | EBOOK | MARKDOWN
LAYOUT = {"width": 595, "height": 842, "fontsize": 11}     # A4 at 11 pt: the reflow every e-book is laid out with
PAGE_CHARS = 3500                                          # a synthetic Markdown page: about one printed page of prose

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
SETEXT_RE = re.compile(r"^(=+|-+)\s*$")
FENCE_RE = re.compile(r"^(\s{0,3})(```|~~~)")
IMAGE_RE = re.compile(r"^\s*!\[(?P<alt>[^\]]*)\]\((?P<src>[^)\s]+)(?:\s+\"(?P<title>[^\"]*)\")?\)\s*$")
HTML_IMG_RE = re.compile(r"^\s*<img\b[^>]*\bsrc=[\"'](?P<src>[^\"']+)[\"'][^>]*>\s*$", re.I)
ALT_RE = re.compile(r"\balt=[\"']([^\"']*)[\"']", re.I)
CAPTION_RE = re.compile(r"^(Figure|Fig\.?|Table)\s*(\d+(?:\.\d+)*)[.:]?\s*(.*)", re.S | re.I)
FRONT_MATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)


# --------------------------------------------------------------------------- what is this file
def kind_of(path: Path | str) -> str:
    """'pdf' | 'ebook' | 'markdown', from the suffix, else from the first bytes. ValueError for anything else."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in PDF:
        return "pdf"
    if suffix in EBOOK:
        return "ebook"
    if suffix in MARKDOWN:
        return "markdown"
    try:
        head = path.read_bytes()[:4096]
    except OSError:
        head = b""
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        return "ebook"
    try:
        head.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{path.name}: not a PDF, an e-book ({', '.join(sorted(EBOOK))}) or a Markdown / text file") from None
    return "markdown"


def open_document(path: Path | str):
    """A PyMuPDF document: a PDF as is; a reflowable e-book laid out on LAYOUT pages so page numbers are reproducible."""
    import pymupdf
    doc = pymupdf.open(str(path))
    if doc.is_reflowable:
        doc.layout(rect=pymupdf.Rect(0, 0, LAYOUT["width"], LAYOUT["height"]), fontsize=LAYOUT["fontsize"])
    return doc


# --------------------------------------------------------------------------- markdown
def _front_matter(text: str) -> tuple[dict, str]:
    m = FRONT_MATTER_RE.match(text)
    if not m:
        return {}, text
    meta: dict = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip().strip("\"'")
    return meta, text[m.end():]


def _title_from_stem(path: Path) -> str:
    return re.sub(r"[-_]+", " ", path.stem).strip() or "document"


def parse_markdown(text: str, path: Path | None = None) -> dict:
    """Markdown -> {title, lines (with [[page N]] markers), toc, figures, page_count, authors}. Pure: copies nothing."""
    front, text = _front_matter(text)
    raw = text.splitlines()

    # pass 1: headings (ATX and setext) outside code fences, image lines, everything else verbatim
    items: list[tuple] = []                     # ("h", level, title) | ("img", alt, src, title) | ("line", text) | ("fence", text)
    in_fence: str | None = None
    i = 0
    while i < len(raw):
        line = raw[i]
        f = FENCE_RE.match(line)
        if in_fence:
            items.append(("fence", line))
            if f and f.group(2) == in_fence:
                in_fence = None
            i += 1
            continue
        if f:
            in_fence = f.group(2)
            items.append(("fence", line))
            i += 1
            continue
        h = HEADING_RE.match(line)
        if h:
            items.append(("h", len(h.group(1)), h.group(2).strip()))
            i += 1
            continue
        if line.strip() and i + 1 < len(raw) and SETEXT_RE.match(raw[i + 1]) and not line.lstrip().startswith(("-", "*", ">", "|")):
            items.append(("h", 1 if raw[i + 1].startswith("=") else 2, line.strip()))
            i += 2
            continue
        m = IMAGE_RE.match(line) or HTML_IMG_RE.match(line)
        if m:
            alt = m.groupdict().get("alt")
            if alt is None:
                am = ALT_RE.search(line)
                alt = am.group(1) if am else ""
            items.append(("img", alt or "", m.group("src"), m.groupdict().get("title") or ""))
            i += 1
            continue
        items.append(("line", line))
        i += 1

    # the title: front matter, else a single leading H1, else the file name
    heads = [(k, it) for k, it in enumerate(items) if it[0] == "h"]
    title = front.get("title") or ""
    if not title and heads and heads[0][1][1] == 1 and sum(1 for _, it in heads if it[1] == 1) == 1 \
            and all(it[0] in ("line",) and not it[1].strip() for it in items[:heads[0][0]]):
        title = heads[0][1][2]                  # a single leading H1 is the document's title, not a section
        items.pop(heads[0][0])
    title = title or (_title_from_stem(path) if path else "document")
    # toc level 1 = the shallowest heading left ("# Chapter" or "## Section" alike); written one level deeper, under the "# title"
    shift = min((it[1] for it in items if it[0] == "h"), default=1) - 1
    authors = [a.strip() for a in re.split(r"[;,]|\band\b", front.get("author") or front.get("authors") or "") if a.strip()]

    # pass 2: paginate — a new page at every heading and every PAGE_CHARS at a paragraph break (never inside a fence)
    lines: list[str] = [f"# {title}", ""]
    toc: list[dict] = []
    figures: list[dict] = []
    page = 0
    chars = 0
    fig_n = 0

    def new_page() -> None:
        nonlocal page, chars
        page += 1
        chars = 0
        if lines and lines[-1] != "":
            lines.append("")
        lines.append(f"[[page {page}]]")
        lines.append("")

    new_page()
    for it in items:
        if it[0] == "fence":                    # code lines never start a page: a break only happens on a blank prose line
            lines.append(it[1])
            chars += len(it[1])
            continue
        if it[0] == "h":
            level = max(1, it[1] - shift)
            if chars:
                new_page()
            toc.append({"level": min(6, level), "title": it[2], "page": page})
            lines.append(f"{'#' * min(6, level + 1)} {it[2]}")
            lines.append("")
            chars += len(it[2])
            continue
        if it[0] == "img":
            alt, src, ttl = it[1], it[2], it[3]
            caption = (ttl or alt or "").strip()
            m = CAPTION_RE.match(caption)
            if m:
                kind = "table" if m.group(1).lower().startswith("t") else "figure"
                number = m.group(2)
            else:
                fig_n += 1
                kind, number = "figure", str(fig_n)
                caption = f"Figure {number}: {caption}" if caption else f"Figure {number}"
            fid = f"{'tab' if kind == 'table' else 'fig'}{number.replace('.', '-')}"
            if any(f["id"] == fid for f in figures):
                fid = f"{fid}-{len(figures) + 1}"
            figures.append({"id": fid, "kind": kind, "label": f"{'Table' if kind == 'table' else 'Figure'} {number}", "number": number,
                            "page": page, "caption": caption, "path": None, "bbox": None, "placement": None, "src": src})
            lines.append(f"[[figure {fid} p.{page}: {caption}]]")
            lines.append("")
            continue
        text = it[1]
        if not text.strip() and chars >= PAGE_CHARS:
            new_page()
            continue
        lines.append(text)
        chars += len(text)
    return {"title": title, "authors": authors, "lines": lines, "toc": toc, "figures": figures, "page_count": page, "front": front}


def ingest_markdown(path: Path, doc_type: str, workroot: Path, slug: str | None = None, force: bool = False) -> Path:
    """Markdown / text -> work/<type>/<slug>/{source.md, toc.json, figures.json, figures/, meta.json} (same layout as a PDF)."""
    from .ingest import chapter_level, slugify
    path = Path(path)
    slug = slug or slugify(path.stem)
    workdir = Path(workroot) / doc_type / slug
    if workdir.exists() and not force and (workdir / "source.md").exists():
        print(f"[ingest] cached: {workdir}")
        return workdir
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True)
    doc = parse_markdown(path.read_text(encoding="utf-8", errors="replace"), path)

    figdir = workdir / "figures"
    figures = []
    for f in doc["figures"]:
        src = f.pop("src")
        candidate = Path(src) if Path(src).is_absolute() else path.parent / src
        if not re.match(r"^[a-z]+:", src) and candidate.exists() and candidate.is_file():
            figdir.mkdir(exist_ok=True)
            dst = figdir / f"{f['id']}{candidate.suffix.lower() or '.png'}"
            shutil.copy2(candidate, dst)
            f["path"] = str(dst.relative_to(workdir))
        figures.append(f)
    (workdir / "source.md").write_text("\n".join(doc["lines"]).rstrip() + "\n", encoding="utf-8")
    toc_list = [[e["level"], e["title"], e["page"]] for e in doc["toc"]]
    (workdir / "toc.json").write_text(json.dumps({"source": "headings", "chapter_level": chapter_level(toc_list) if toc_list else 1,
                                                  "entries": doc["toc"]}, indent=2), encoding="utf-8")
    (workdir / "figures.json").write_text(json.dumps(figures, indent=2), encoding="utf-8")
    body = "\n".join(l for l in doc["lines"] if not l.startswith(("[[page", "#")))
    meta = {
        "type": doc_type, "slug": slug, "title": doc["title"], "source_file": str(path), "source_kind": "markdown",
        "pages": "synthetic", "page_count": doc["page_count"],
        "pdf_metadata": {k: v for k, v in doc["front"].items() if v}, "body_font_size": None,
        "has_bookmarks": bool(doc["toc"]), "figure_count": sum(1 for f in figures if f["path"]),
        "table_count": sum(1 for f in figures if f["kind"] == "table"),
        "first_page_text": re.sub(r"\s+", " ", body)[:3000],
    }
    if doc["authors"]:
        meta["authors"] = doc["authors"]
    (workdir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (workdir / "parts").mkdir(exist_ok=True)
    (workdir / "diagrams").mkdir(exist_ok=True)
    print(f"[ingest] {path.name}: {doc['page_count']} synthetic pages, {len(doc['toc'])} headings, "
          f"{meta['figure_count']} figures copied, {meta['table_count']} tables -> {workdir}")
    return workdir


# --------------------------------------------------------------------------- describe (the upload panel, the batch runner)
def describe(path: Path | str) -> dict:
    """Page count, title, and the chapter list — for any supported input, before anything is ingested.
    Returns {kind, pages, title, has_bookmarks, chapters: [{number, title, page, chapter}], pages_are}."""
    from .ingest import chapter_level
    from .slice import EXERCISES_RE, _num, _strip
    path = Path(path)
    kind = kind_of(path)
    if kind == "markdown":
        doc = parse_markdown(path.read_text(encoding="utf-8", errors="replace"), path)
        toc = [[e["level"], e["title"], e["page"]] for e in doc["toc"]]
        title, pages, pages_are = doc["title"], doc["page_count"], "synthetic"
    else:
        d = open_document(path)
        toc = d.get_toc()
        title = ((d.metadata or {}).get("title") or "").strip()
        pages, pages_are = d.page_count, ("print" if kind == "pdf" else "reflowed")
    chapters = []
    if toc:
        lvl = chapter_level(toc)
        for level, raw, page in toc:
            if level != lvl or EXERCISES_RE.match(raw):
                continue
            num = _num(raw)
            chapters.append({"number": num, "title": _strip(raw) or raw, "page": page, "chapter": num or raw})
    return {"kind": kind, "pages": pages, "pages_are": pages_are, "title": title, "has_bookmarks": bool(toc), "chapters": chapters}
