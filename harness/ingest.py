"""PDF -> work/<type>/<slug>/{source.md, toc.json, figures.json, figures/*.png, meta.json}

Deterministic extraction so agents read cached markdown instead of the PDF. E-books (EPUB, MOBI, FB2, XPS) take the
same path after PyMuPDF lays them out on fixed pages; Markdown / text files are converted by harness/inputs.py — see
that module for what "page" means for each.

source.md conventions (agents rely on these):
  [[page N]]                      page marker on its own line (1-based, physical page)
  ## Heading                      headings from PDF bookmarks (TOC level L -> L+1 hashes),
                                  or font-size heuristics when no bookmarks exist
  [[figure fig3 p.5: caption]]    figure/table caption marker, in reading order
  > [margin] text                 side/margin notes (books with margin captions/notes)
"""
from __future__ import annotations

import collections
import json
import re
import shutil
from dataclasses import dataclass, asdict, field
from pathlib import Path

import pymupdf

CAPTION_RE = re.compile(r"^(Figure|Fig\.?|Table)\s*(\d+(?:\.\d+)*)[.:]?\s*(.*)", re.S | re.I)
NUMBERED_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+\S")
FIG_DPI = 200
MIN_FIG_PT = 40          # clusters smaller than this (both dims) are not figures
CLUSTER_GAP = 14         # pt; graphic rects closer than this merge into one cluster
CAPTION_MAX_DIST = 160   # pt; caption must be this close to a graphics cluster


# --------------------------------------------------------------------------- helpers
def slugify(text: str, max_len: int = 60) -> str:
    text = re.sub(r"[^A-Za-z0-9]+", "-", text.strip().lower()).strip("-")
    return text[:max_len].rstrip("-") or "document"


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def strip_number(title: str) -> str:
    return re.sub(r"^(part\s+[ivx]+|chapter\s+\d+|[\d.]+)\s*[:.]?\s*", "", title.strip(), flags=re.I).strip()


@dataclass
class Block:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    size: float          # dominant span size
    bold: bool
    page: int
    margin: bool = False   # margin/side note (split off at line level)

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def rect(self) -> pymupdf.Rect:
        return pymupdf.Rect(self.x0, self.y0, self.x1, self.y1)


@dataclass
class Figure:
    id: str
    kind: str            # figure | table
    label: str           # "Figure 3", "Table 2.1"
    number: str
    page: int
    caption: str
    path: str | None     # relative to workdir, None for tables / failed crops
    bbox: list[float] | None = None
    placement: str | None = None


# --------------------------------------------------------------------------- text blocks
def _dehyphen(text: str) -> str:
    text = re.sub(r"(\w)- (\w)", lambda m: m.group(1) + m.group(2) if m.group(2).islower() else m.group(0), text)
    return re.sub(r"\s+", " ", text).strip()


def _block_from_lines(lines: list[dict], pno: int, margin: bool = False) -> Block | None:
    sizes: collections.Counter = collections.Counter()
    bold_chars = total = 0
    texts: list[str] = []
    x0 = y0 = 1e9
    x1 = y1 = -1e9
    for line in lines:
        parts = []
        for sp in line["spans"]:
            t = sp["text"]
            if not t:
                continue
            parts.append(t)
            n = len(t.strip())
            sizes[round(sp["size"] * 2) / 2] += n
            total += n
            if ("bold" in sp["font"].lower()) or (sp["flags"] & 16):
                bold_chars += n
        lt = "".join(parts).strip()
        if lt:
            texts.append(lt)
            bx0, by0, bx1, by1 = line["bbox"]
            x0, y0, x1, y1 = min(x0, bx0), min(y0, by0), max(x1, bx1), max(y1, by1)
    text = _dehyphen(" ".join(texts))
    if not text or total == 0:
        return None
    size = sizes.most_common(1)[0][0]
    return Block(x0, y0, x1, y1, text, size, bold_chars / total > 0.6, pno + 1, margin)


def page_blocks(page: pymupdf.Page, pno: int) -> list[Block]:
    """Text blocks with dominant font size + boldness. Rotated text (watermarks) dropped;
    margin notes that PyMuPDF glued onto body lines are split off at line level."""
    out: list[Block] = []
    pw = page.rect.width
    d = page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_LIGATURES | pymupdf.TEXT_DEHYPHENATE)
    for b in d["blocks"]:
        if b.get("type") != 0 or not b["lines"]:
            continue
        lines = [l for l in b["lines"] if any(sp["text"].strip() for sp in l["spans"])]
        if not lines:
            continue
        rotated = sum(1 for l in lines if abs(l["dir"][0] - 1) > 0.01)
        if rotated > len(lines) / 2:
            continue
        main, side = lines, []
        if (b["bbox"][2] - b["bbox"][0]) > 0.5 * pw and len(lines) > 1:
            nchars = [sum(len(sp["text"]) for sp in l["spans"]) for l in lines]
            longest = lines[nchars.index(max(nchars))]
            dom_x0 = longest["bbox"][0]
            dom_x1 = max(l["bbox"][2] for l, n in zip(lines, nchars) if n >= 0.5 * max(nchars))
            main, side = [], []
            for l in lines:
                if l["bbox"][0] >= dom_x1 - 3 or l["bbox"][2] <= dom_x0 + 3:
                    side.append(l)
                else:
                    main.append(l)
            if not main:
                main, side = lines, []
        for group, is_margin in ((main, False), (side, True)):
            if group:
                blk = _block_from_lines(group, pno, is_margin)
                if blk:
                    out.append(blk)
    return out


def order_blocks(blocks: list[Block], page_w: float, page_h: float) -> tuple[list[Block], list[Block]]:
    """Reading order for 1- or 2-column pages. Returns (main_flow, margin_notes)."""
    mid = page_w / 2
    tol = 0.05 * page_w
    flagged = [b for b in blocks if b.margin]
    blocks = [b for b in blocks if not b.margin]
    left = [b for b in blocks if b.x1 <= mid + tol and b.width <= 0.6 * page_w]
    right = [b for b in blocks if b.x0 >= mid - tol and b.width <= 0.6 * page_w]
    two_col = len(left) >= 3 and len(right) >= 3

    if not two_col:
        # main column = x-range holding most characters; narrow outliers = margin notes
        weighted = sorted(blocks, key=lambda b: len(b.text), reverse=True)[: max(3, len(blocks) // 2)]
        mx0 = min(b.x0 for b in weighted) if weighted else 0
        mx1 = max(b.x1 for b in weighted) if weighted else page_w
        main, margin = [], []
        for b in blocks:
            cx = (b.x0 + b.x1) / 2
            if b.width < 0.35 * page_w and (cx < mx0 - 10 or cx > mx1 + 10):
                margin.append(b)
            else:
                main.append(b)
        return sorted(main, key=lambda b: (round(b.y0), b.x0)), sorted(margin + flagged, key=lambda b: b.y0)

    full = sorted([b for b in blocks if b not in left and b not in right], key=lambda b: b.y0)
    bands: list[tuple[float, float]] = []
    y = 0.0
    for f in full:
        bands.append((y, f.y0))
        y = f.y1
    bands.append((y, page_h + 1))
    ordered: list[Block] = []
    for i, (y0, y1) in enumerate(bands):
        for col in (left, right):
            ordered.extend(sorted([b for b in col if y0 <= (b.y0 + b.y1) / 2 < y1], key=lambda b: b.y0))
        if i < len(full):
            ordered.append(full[i])
    return ordered, sorted(flagged, key=lambda b: b.y0)


def body_font_size(doc: pymupdf.Document) -> float:
    sizes: collections.Counter = collections.Counter()
    step = max(1, doc.page_count // 30)
    for pno in range(0, doc.page_count, step):
        for b in page_blocks(doc[pno], pno):
            sizes[b.size] += len(b.text)
    return sizes.most_common(1)[0][0] if sizes else 10.0


def running_texts(pages_blocks: list[list[Block]], page_h: float) -> set[str]:
    """Headers/footers: short texts at top/bottom that repeat on many pages."""
    c: collections.Counter = collections.Counter()
    for blocks in pages_blocks:
        seen = set()
        for b in blocks:
            if (b.y1 < 0.08 * page_h or b.y0 > 0.92 * page_h) and len(b.text) < 90:
                key = re.sub(r"\d+", "#", norm(b.text))
                if key not in seen:
                    c[key] += 1
                    seen.add(key)
    n = max(1, len(pages_blocks))
    return {k for k, v in c.items() if v >= max(3, 0.25 * n)}


# --------------------------------------------------------------------------- figures
def graphic_rects(page: pymupdf.Page) -> list[pymupdf.Rect]:
    pw = page.rect.width
    rects: list[pymupdf.Rect] = []
    for info in page.get_image_info():
        r = pymupdf.Rect(info["bbox"])
        if r.width > 8 and r.height > 8:
            rects.append(r)
    try:
        drawings = page.get_drawings()
    except Exception:  # pragma: no cover - malformed content streams
        drawings = []
    for dr in drawings:
        r = pymupdf.Rect(dr["rect"])
        if r.is_empty or r.is_infinite:
            continue
        if r.height < 2.5 and r.width > 0.5 * pw:      # horizontal rules (headers, tables)
            continue
        if r.width < 1 and r.height < 1:
            continue
        rects.append(r)
    return rects


def cluster(rects: list[pymupdf.Rect], gap: float = CLUSTER_GAP) -> list[pymupdf.Rect]:
    rects = [pymupdf.Rect(r) for r in rects]
    changed = True
    while changed:
        changed = False
        out: list[pymupdf.Rect] = []
        while rects:
            r = rects.pop()
            grown = pymupdf.Rect(r.x0 - gap, r.y0 - gap, r.x1 + gap, r.y1 + gap)
            keep = []
            for o in rects:
                if grown.intersects(o):
                    r |= o
                    changed = True
                else:
                    keep.append(o)
            rects = keep
            out.append(r)
        rects = out
    return [r for r in rects if r.width >= MIN_FIG_PT and r.height >= MIN_FIG_PT]


def rect_distance(a: pymupdf.Rect, b: pymupdf.Rect) -> float:
    dx = max(b.x0 - a.x1, a.x0 - b.x1, 0)
    dy = max(b.y0 - a.y1, a.y0 - b.y1, 0)
    return (dx * dx + dy * dy) ** 0.5


def looks_like_caption(b: Block, m: re.Match, body: float, page_w: float) -> bool:
    """'Figure 3: ...' / 'Figure 1.1 text' in a margin / small font -> caption.
    'Table 2 summarizes our results ...' as a body paragraph -> not a caption."""
    after = b.text[m.end(2):].lstrip()
    punct = after[:1] in (":", ".")
    small = b.size <= body - 0.4
    narrow = b.width < 0.35 * page_w
    return punct or small or narrow or b.margin or len(b.text) < 120


def extract_figures(doc: pymupdf.Document, pages_blocks: list[list[Block]], figdir: Path, workdir: Path,
                    body: float = 10.0) -> tuple[list[Figure], dict[tuple[int, int], str]]:
    """Returns figures and a map (page, block-index) -> figure id for caption blocks."""
    figures: list[Figure] = []
    caption_map: dict[tuple[int, int], str] = {}
    figdir.mkdir(parents=True, exist_ok=True)
    for pno, blocks in enumerate(pages_blocks):
        caps = [(i, b, CAPTION_RE.match(b.text)) for i, b in enumerate(blocks)]
        page = doc[pno]
        caps = [(i, b, m) for i, b, m in caps if m and len(b.text) > 12 and looks_like_caption(b, m, body, page.rect.width)]
        if not caps:
            continue
        clusters = cluster(graphic_rects(page))
        page_rect = page.rect
        for i, b, m in caps:
            kind = "table" if m.group(1).lower().startswith("t") else "figure"
            number = m.group(2)
            fid = f"{'tab' if kind == 'table' else 'fig'}{number.replace('.', '-')}"
            if any(f.id == fid for f in figures):
                fid = f"{fid}-p{pno + 1}"
            caption = re.sub(r"\s+", " ", b.text).strip()
            path = None
            bbox = None
            if kind == "figure" and clusters:
                best = min(clusters, key=lambda c: rect_distance(c, b.rect))
                if rect_distance(best, b.rect) <= CAPTION_MAX_DIST:
                    # multi-panel figures: merge sibling clusters in the same vertical band
                    group = [best] + [c for c in clusters if c is not best
                                      and rect_distance(c, b.rect) <= CAPTION_MAX_DIST
                                      and c.y0 < best.y1 + 30 and c.y1 > best.y0 - 30]
                    region = pymupdf.Rect(best)
                    for c in group:
                        region |= c
                    clip = pymupdf.Rect(region.x0 - 6, region.y0 - 6, region.x1 + 6, region.y1 + 6) & page_rect
                    for c in group:
                        clusters.remove(c)
                    try:
                        pix = page.get_pixmap(clip=clip, dpi=FIG_DPI)
                        out = figdir / f"{fid}.png"
                        pix.save(out)
                        path = str(out.relative_to(workdir))
                        bbox = [round(v, 1) for v in clip]
                    except Exception:
                        path = None
            figures.append(Figure(fid, kind, f"{m.group(1).rstrip('.').title()} {number}", number, pno + 1, caption, path, bbox))
            caption_map[(pno, i)] = fid
    return figures, caption_map


# --------------------------------------------------------------------------- headings
def heading_level_heuristic(b: Block, body: float) -> int | None:
    t = b.text
    if len(t) > 140 or len(t) < 3:
        return None
    if t.endswith((".", ",", ";")) and not NUMBERED_RE.match(t):
        return None
    ratio = b.size / body
    if ratio >= 1.6:
        return 1
    if ratio >= 1.25:
        return 2
    if ratio >= 1.1:
        return 3
    if b.bold and NUMBERED_RE.match(t) and len(t) < 90:
        return 4
    return None


def toc_headings(toc: list[list], pages_blocks: list[list[Block]]) -> dict[tuple[int, int], int]:
    """Match TOC entries to blocks on their page -> {(page_idx, block_idx): md_level}."""
    found: dict[tuple[int, int], int] = {}
    for level, title, page in toc:
        pidx = page - 1
        if pidx < 0 or pidx >= len(pages_blocks):
            continue
        want = norm(strip_number(title))
        if not want:
            continue
        best = None
        for j, b in enumerate(pages_blocks[pidx]):
            have = norm(strip_number(b.text))
            if have == want or have.startswith(want) and len(have) < len(want) + 12:
                best = j
                break
            if want in have and len(b.text) < len(title) + 40:
                best = j
        if best is not None and (pidx, best) not in found:
            found[(pidx, best)] = min(6, level + 1)
    return found


def chapter_level(toc: list[list]) -> int:
    """TOC level whose titles are mostly numbered 'N Title' (chapters). Fallback: 1."""
    by_level: dict[int, list[str]] = collections.defaultdict(list)
    for level, title, _ in toc:
        by_level[level].append(title)
    for level in sorted(by_level):
        titles = by_level[level]
        numbered = sum(1 for t in titles if re.match(r"^(chapter\s+)?\d+\s+\S", t.strip(), re.I))
        if numbered >= max(2, 0.5 * len(titles)):
            return level
    return min(by_level) if by_level else 1


# --------------------------------------------------------------------------- main
def ingest(pdf: Path, doc_type: str, workroot: Path, slug: str | None = None, force: bool = False) -> Path:
    """Any supported input (PDF, e-book, Markdown) -> the work directory. `pdf` keeps its name for the callers."""
    from .inputs import ingest_markdown, kind_of, open_document
    pdf = Path(pdf)
    source_kind = kind_of(pdf)
    if source_kind == "markdown":
        return ingest_markdown(pdf, doc_type, workroot, slug, force)
    doc = open_document(pdf)
    slug = slug or slugify(pdf.stem)
    workdir = workroot / doc_type / slug
    if workdir.exists() and not force and (workdir / "source.md").exists():
        print(f"[ingest] cached: {workdir}")
        return workdir
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True)

    pages_blocks = [page_blocks(doc[p], p) for p in range(doc.page_count)]
    page_w, page_h = doc[0].rect.width, doc[0].rect.height
    body = body_font_size(doc)
    running = running_texts(pages_blocks, page_h)
    toc = doc.get_toc()
    heads = toc_headings(toc, pages_blocks) if toc else {}
    figures, caption_map = extract_figures(doc, pages_blocks, workdir / "figures", workdir, body)

    # title
    title = (doc.metadata or {}).get("title") or ""
    if not title.strip():
        first = pages_blocks[0] if pages_blocks else []
        top = [b for b in first if b.y0 < 0.4 * page_h and not b.margin
               and not re.search(r"arxiv|preprint|conference|copyright", b.text, re.I) and len(b.text) > 3]
        if top:
            big = max(b.size for b in top)
            title = " ".join(b.text for b in top if b.size == big)[:200]
    title = title.strip() or pdf.stem

    lines: list[str] = [f"# {title}", ""]
    for pidx, blocks in enumerate(pages_blocks):
        lines.append(f"[[page {pidx + 1}]]")
        lines.append("")
        main, margin = order_blocks(blocks, page_w, page_h)
        index_of = {id(b): j for j, b in enumerate(blocks)}
        for b in main:
            j = index_of[id(b)]
            key = re.sub(r"\d+", "#", norm(b.text))
            if key in running and len(b.text) < 90:
                continue
            if (pidx, j) in caption_map:
                fid = caption_map[(pidx, j)]
                lines.append(f"[[figure {fid} p.{pidx + 1}: {b.text}]]")
                lines.append("")
                continue
            level = heads.get((pidx, j)) if toc else heading_level_heuristic(b, body)
            if level and pidx == 0 and b.text.strip() == title.strip():
                continue
            if level:
                lines.append(f"{'#' * level} {b.text}")
            else:
                lines.append(b.text)
            lines.append("")
        for b in margin:
            j = index_of[id(b)]
            if (pidx, j) in caption_map:
                lines.append(f"[[figure {caption_map[(pidx, j)]} p.{pidx + 1}: {b.text}]]")
            else:
                lines.append(f"> [margin] {b.text}")
            lines.append("")
    (workdir / "source.md").write_text("\n".join(lines), encoding="utf-8")

    ch_level = chapter_level(toc) if toc else 1
    toc_json = {
        "source": "bookmarks" if toc else "heuristic",
        "chapter_level": ch_level,
        "entries": [{"level": l, "title": t, "page": p} for l, t, p in toc],
    }
    if not toc:
        for pidx, blocks in enumerate(pages_blocks):
            for b in blocks:
                lvl = heading_level_heuristic(b, body)
                if lvl and lvl <= 2:
                    toc_json["entries"].append({"level": lvl, "title": b.text, "page": pidx + 1})
    (workdir / "toc.json").write_text(json.dumps(toc_json, indent=2), encoding="utf-8")
    (workdir / "figures.json").write_text(json.dumps([asdict(f) for f in figures], indent=2), encoding="utf-8")

    meta = {
        "type": doc_type,
        "slug": slug,
        "title": title,
        "source_file": str(pdf),
        "source_kind": source_kind,
        "pages": "print" if source_kind == "pdf" else "reflowed",     # an e-book's pages are the fixed layout's, not an edition's
        "page_count": doc.page_count,
        "pdf_metadata": {k: v for k, v in (doc.metadata or {}).items() if v},
        "body_font_size": body,
        "has_bookmarks": bool(toc),
        "figure_count": sum(1 for f in figures if f.path),
        "table_count": sum(1 for f in figures if f.kind == "table"),
        "first_page_text": " ".join(b.text for b in pages_blocks[0])[:3000] if pages_blocks else "",
    }
    (workdir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (workdir / "parts").mkdir(exist_ok=True)
    (workdir / "diagrams").mkdir(exist_ok=True)
    print(f"[ingest] {pdf.name}: {doc.page_count} pages{' (reflowed)' if source_kind != 'pdf' else ''}, {len(toc)} bookmarks, "
          f"{meta['figure_count']} figures cropped, {meta['table_count']} tables -> {workdir}")
    return workdir
