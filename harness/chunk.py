"""Split an ingested document into reading chunks so agents read it piece by piece.

  paper:   work/paper/<slug>/          source.md  -> chunks/NN-<title>.md + chunks.json
  chapter: work/book/<slug>/chapters/chNN/  sections/*.md -> chunks/NN-<title>.md + chunks.json

A chunk is one paper section / one book section, split further at deeper headings or paragraph
boundaries when it is longer than MAX_CHARS, and merged with its neighbour when tiny. Every chunk
records its page range and the figure markers it contains, so agents can cite pages without
reading anything else. The "noter" agent writes structured notes per chunk; the "reader" builds
the spine from the notes and only opens the chunks it needs.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .ingest import slugify

HEADING_RE = re.compile(r"^(#{1,6}) (.+)$")
PAGE_RE = re.compile(r"^\[\[page (\d+)\]\]$")
FIG_RE = re.compile(r"^\[\[figure (\S+) p\.(\d+):")
BARE_HEADING_RE = re.compile(r"^(references|bibliography|appendix|acknowledg(e)?ments|supplementary material)\b", re.I)
TARGET_CHARS = 9000
MAX_CHARS = 14000
MIN_CHARS = 1500


def _split(text: str, split_level: int, start_page: int | None) -> list[dict]:
    """Walk lines; start a chunk at every heading of level <= split_level; sub-split long chunks."""
    chunks: list[dict] = []
    cur: dict | None = None
    page = start_page

    def new(title: str, level: int):
        nonlocal cur
        cur = {"title": title, "level": level, "lines": [], "page_start": page, "page_end": page, "figures": []}
        chunks.append(cur)

    new("Front matter", 0)
    for line in text.splitlines():
        m = PAGE_RE.match(line)
        if m:
            page = int(m.group(1))
            if cur["page_start"] is None:
                cur["page_start"] = page
            cur["page_end"] = page
            cur["lines"].append(line)
            continue
        h = HEADING_RE.match(line)
        bare = BARE_HEADING_RE.match(line.strip()) and len(line.strip()) < 40 and not h
        if (h and len(h.group(1)) <= split_level) or bare:
            new(h.group(2).strip() if h else line.strip().title(), len(h.group(1)) if h else split_level)
            if not h:
                continue
        elif h and len(cur["lines"]) and sum(len(l) for l in cur["lines"]) > TARGET_CHARS:
            # long chunk: a deeper heading is a good place to cut
            new(f"{cur['title']} — {h.group(2).strip()}", len(h.group(1)))
        elif not h and not line.strip() and sum(len(l) for l in cur["lines"]) > MAX_CHARS:
            new(f"{cur['title']} (cont.)", cur["level"])
        f = FIG_RE.match(line)
        if f:
            cur["figures"].append(f.group(1))
        cur["lines"].append(line)

    # drop empty, merge tiny into previous
    out: list[dict] = []
    for c in chunks:
        body = "\n".join(c["lines"]).strip()
        if not body:
            continue
        c["text"] = body
        if out and len(body) < MIN_CHARS and not BARE_HEADING_RE.match(c["title"]):
            prev = out[-1]
            prev["text"] += "\n\n" + body
            prev["page_end"] = c["page_end"] or prev["page_end"]
            prev["figures"] += c["figures"]
            if prev["title"] == "Front matter":
                prev["title"] = c["title"]
        else:
            out.append(c)
    return out


def _write(chunks: list[dict], outdir: Path, doc: str, extra: dict | None = None) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    for old in outdir.glob("*.md"):
        old.unlink()
    index = []
    for i, c in enumerate(chunks, 1):
        cid = f"{i:02d}"
        fname = f"{cid}-{slugify(c['title'], 40)}.md"
        pages = f"{c['page_start']}-{c['page_end']}" if c["page_start"] else "?"
        header = f"<!-- chunk {cid} · {c['title']} · pp. {pages} · figures: {', '.join(c['figures']) or 'none'} -->\n\n"
        (outdir / fname).write_text(header + c["text"] + "\n", encoding="utf-8")
        entry = {"id": cid, "title": c["title"], "file": f"chunks/{fname}", "pages": pages, "chars": len(c["text"]), "figures": c["figures"]}
        if c.get("section_id"):
            entry["section_id"] = c["section_id"]
        index.append(entry)
    info = {"doc": doc, "count": len(index), "chunks": index}
    if extra:
        info.update(extra)
    (outdir.parent / "chunks.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    return info


def chunk(workdir: Path) -> dict:
    workdir = Path(workdir)
    if (workdir / "sections.json").exists():                      # book chapter
        info = json.loads((workdir / "sections.json").read_text(encoding="utf-8"))
        chunks: list[dict] = []
        for s in info["sections"]:
            text = (workdir / s["file"]).read_text(encoding="utf-8")
            parts = _split(text, split_level=3, start_page=s["page_start"])
            for k, c in enumerate(parts):
                c["title"] = f"{s['id']} {s['title']}" + (f" — part {k + 1}" if len(parts) > 1 else "")
                c["section_id"] = s["id"]
            chunks += parts
        out = _write(chunks, workdir / "chunks", "chapter", {"chapter_title": info["chapter_title"]})
    else:                                                          # paper
        text = (workdir / "source.md").read_text(encoding="utf-8")
        chunks = _split(text, split_level=2, start_page=None)
        out = _write(chunks, workdir / "chunks", "paper")
    print(f"[chunk] {out['count']} chunks -> {workdir / 'chunks'}")
    for c in out["chunks"]:
        print(f"  {c['id']}  {c['title'][:52]:<52} pp.{c['pages']:<9} {c['chars']:>6} chars  figs={len(c['figures'])}")
    return out
