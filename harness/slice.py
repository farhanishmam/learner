"""Select one chapter of an ingested book -> work/book/<slug>/chapters/chNN/{chapter.md, sections.json, sections/*.md}

Selection: --chapter 3 | --chapter "Linear Algebra" | --pages 23-70
Chapter boundaries come from PDF bookmarks (toc.json); sections are the next TOC level down.
Section text is split on the heading lines that ingest wrote into source.md.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PAGE_RE = re.compile(r"^\[\[page (\d+)\]\]$", re.M)
EXERCISES_RE = re.compile(r"^\s*(exercises?|problems?)\s*$", re.I)   # bookmarked at chapter level in some books


def _pages_of(source_md: str) -> dict[int, str]:
    parts = PAGE_RE.split(source_md)
    pages: dict[int, str] = {}
    for i in range(1, len(parts), 2):
        pages[int(parts[i])] = parts[i + 1]
    return pages


def _num(title: str) -> str | None:
    m = re.match(r"^(?:chapter\s+)?(\d+(?:\.\d+)*)\b", title.strip(), re.I)
    return m.group(1) if m else None


def _strip(title: str) -> str:
    return re.sub(r"^(?:chapter\s+)?\d+(?:\.\d+)*\.?\s*", "", title.strip(), flags=re.I)


def resolve_chapter(toc: dict, chapter: str | None, pages: str | None, page_count: int) -> dict:
    entries = toc["entries"]
    lvl = toc["chapter_level"]
    chapters = [(i, e) for i, e in enumerate(entries) if e["level"] == lvl]
    if pages:
        a, b = (int(x) for x in pages.split("-"))
        return {"number": None, "title": f"pages {a}-{b}", "page_start": a, "page_end": b, "toc_index": None}
    if not chapter:
        raise SystemExit("need --chapter N | --chapter \"title\" | --pages a-b")
    pick = None
    if re.fullmatch(r"\d+", chapter.strip()):
        want = chapter.strip()
        for i, e in chapters:
            if _num(e["title"]) == want:
                pick = (i, e)
                break
        if pick is None and 1 <= int(want) <= len(chapters):      # ordinal fallback
            pick = chapters[int(want) - 1]
    else:
        want = chapter.strip().lower()
        for i, e in chapters:
            if want in e["title"].lower():
                pick = (i, e)
                break
    if pick is None:
        avail = "\n".join(f"  {_num(e['title']) or '?':>3}  {e['title']}  (p.{e['page']})" for _, e in chapters if not EXERCISES_RE.match(e["title"]))
        raise SystemExit(f"chapter {chapter!r} not found. Available:\n{avail}")
    i, e = pick
    end = page_count
    for j in range(i + 1, len(entries)):
        if entries[j]["level"] <= lvl and not EXERCISES_RE.match(entries[j]["title"]):
            end = entries[j]["page"] - 1
            break
    return {"number": _num(e["title"]), "title": _strip(e["title"]), "raw_title": e["title"],
            "page_start": e["page"], "page_end": max(end, e["page"]), "toc_index": i}


def slice_chapter(workdir: Path, chapter: str | None = None, pages: str | None = None) -> Path:
    workdir = Path(workdir)
    toc = json.loads((workdir / "toc.json").read_text())
    meta = json.loads((workdir / "meta.json").read_text())
    source = (workdir / "source.md").read_text(encoding="utf-8")
    ch = resolve_chapter(toc, chapter, pages, meta["page_count"])
    tag = f"ch{int(ch['number']):02d}" if ch["number"] and ch["number"].isdigit() else f"p{ch['page_start']}-{ch['page_end']}"
    outdir = workdir / "chapters" / tag
    (outdir / "sections").mkdir(parents=True, exist_ok=True)

    pages_map = _pages_of(source)
    chapter_md = "".join(f"[[page {p}]]\n{pages_map.get(p, '')}" for p in range(ch["page_start"], ch["page_end"] + 1))

    # sections = next TOC level within the chapter's page range
    entries = toc["entries"]
    lvl = toc["chapter_level"]
    sections = []
    if ch["toc_index"] is not None:
        j = ch["toc_index"] + 1
        while j < len(entries) and (entries[j]["level"] > lvl or EXERCISES_RE.match(entries[j]["title"])):
            e = entries[j]
            if EXERCISES_RE.match(e["title"]):
                sections.append({"id": f"{ch['number']}.ex" if ch["number"] else "ex", "title": "Exercises",
                                 "raw_title": e["title"], "page_start": e["page"], "subsections": []})
            elif e["level"] == lvl + 1:
                sections.append({"id": _num(e["title"]) or f"s{len(sections) + 1}", "title": _strip(e["title"]),
                                 "raw_title": e["title"], "page_start": e["page"], "subsections": []})
            elif e["level"] == lvl + 2 and sections:
                sections[-1]["subsections"].append({"id": _num(e["title"]) or "", "title": _strip(e["title"]), "page": e["page"]})
            j += 1
    for k, s in enumerate(sections):
        s["page_end"] = sections[k + 1]["page_start"] if k + 1 < len(sections) else ch["page_end"]
        s["is_exercises"] = bool(re.search(r"exercis|problems", s["title"], re.I))

    # split chapter markdown at the section heading lines ingest produced
    def heading_pos(title: str, start_from: int) -> int:
        pat = re.compile(r"^#{1,6} .*" + re.escape(title[:40]), re.M | re.I)
        m = pat.search(chapter_md, start_from)
        return m.start() if m else -1

    cursor = 0
    positions = []
    for s in sections:
        pos = heading_pos(_strip(s["raw_title"]), cursor)
        positions.append(pos)
        if pos >= 0:
            cursor = pos + 1
    for k, s in enumerate(sections):
        a = positions[k]
        b = next((p for p in positions[k + 1:] if p >= 0), len(chapter_md))
        if a < 0:                                  # heading not matched: fall back to page slice
            text = "".join(f"[[page {p}]]\n{pages_map.get(p, '')}" for p in range(s["page_start"], s["page_end"] + 1))
            s["split"] = "pages"
        else:
            text = chapter_md[a:b]
            s["split"] = "heading"
        fname = f"{s['id'].replace('.', '-')}.md"
        (outdir / "sections" / fname).write_text(text, encoding="utf-8")
        s["file"] = f"sections/{fname}"
        s["chars"] = len(text)

    figures = json.loads((workdir / "figures.json").read_text())
    in_range = [f for f in figures if ch["page_start"] <= f["page"] <= ch["page_end"]]

    (outdir / "chapter.md").write_text(chapter_md, encoding="utf-8")
    info = {
        "book_title": meta["title"], "slug": meta["slug"], "tag": tag,
        "chapter_number": ch["number"], "chapter_title": ch["title"],
        "page_start": ch["page_start"], "page_end": ch["page_end"], "chars": len(chapter_md),
        "sections": sections, "figures": in_range,
    }
    (outdir / "sections.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    (outdir / "parts").mkdir(exist_ok=True)
    (outdir / "diagrams").mkdir(exist_ok=True)
    print(f"[slice] {tag}: '{ch['title']}' pp.{ch['page_start']}-{ch['page_end']}, "
          f"{len(sections)} sections, {len(in_range)} figures, {len(chapter_md):,} chars -> {outdir}")
    return outdir
