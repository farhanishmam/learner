"""Active recall: the spaced-practice deck at the end of a study page (`page.recall`).

  harness recall <workdir>            merge parts/recall.json (written by the recaller agent) into page.json, render, check
  harness recall <workdir> --index    write recall-index.json — the slim index the recaller works from
  harness recall <workdir> --derive   build a deck mechanically from glossary / self-check / quick-checks (no agent)
  harness recall <workdir> --remove   drop the deck from page.json and re-render
  harness recall <workdir> --export anki|csv [--to f]   the deck as a file other tools import (render writes both next to the page)

The section renders iff page.json has `recall`. A card is one retrieval attempt: a prompt the reader answers from
memory, then the answer to check against. `prepare()` turns the block into what the template embeds: markdown
pre-rendered to HTML, refs resolved to anchors and to the name of the card's home on the page.

Scheduling lives in the browser (`app.js`, Leitner boxes in localStorage) — nothing about a reader's progress is
ever written back here.
"""
from __future__ import annotations

import csv
import html as _html
import io
import json
import re
from pathlib import Path
from typing import Callable

from .graph import anchor_for_ref as _graph_anchor

KINDS = ("definition", "formula", "why", "compute", "compare", "predict", "cloze")
KIND_LABEL = {"definition": "define", "formula": "state", "why": "why", "compute": "compute",
              "compare": "compare", "predict": "predict", "cloze": "fill in"}
_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
MIN_CARDS, MAX_CARDS = 8, 40
LONG_ANSWER = 700


# --------------------------------------------------------------------------- refs
def anchor_for_ref(page: dict, ref: str | None) -> str | None:
    """Same placement-style refs the concept graph uses, plus the study-aid sections a card can point at."""
    if not ref:
        return None
    extra = {"glossary": ("glossary", "glossary"), "cheat-sheet": ("cheat_sheet", "cheat-sheet"),
             "self-check": ("self_check", "self-check"), "prerequisites": ("prerequisites", "prereq")}
    hit = extra.get(ref.split(":", 1)[0])
    if hit:
        field, anchor = hit
        if page.get("type") != "paper" and field in ("glossary", "cheat_sheet"):
            return "#summary" if page.get("summary") else None
        return f"#{anchor}" if page.get(field) else None
    return _graph_anchor(page, ref)


def label_for_ref(page: dict, ref: str | None) -> str | None:
    """Human name of where the card is taught, shown under the answer ('Taught in: …')."""
    if not ref:
        return None
    if ref.startswith("concept:"):
        return next((c["name"] for c in page.get("concepts", []) or [] if c["id"] == ref[8:]), None)
    if ref.startswith("section:"):
        sid = ref[8:]
        return next((f"{s['id']} {s['title']}" for s in page.get("sections", []) or [] if s["id"] == sid), None)
    key = ref.split(":", 1)[0]
    if page.get("type") != "paper" and key in ("glossary", "cheat-sheet"):
        return "Summary"                                   # books keep both inside the summary section
    return {"walkthrough": "Walkthrough", "results": "Results", "lineage": "Lineage", "overview": "Overview",
            "exercises": "Exercises", "summary": "Summary", "glossary": "Glossary", "cheat-sheet": "Cheat sheet",
            "self-check": "Self-check", "prerequisites": "Before you read"}.get(key)


# --------------------------------------------------------------------------- index for the recaller agent
def build_index(page: dict) -> dict:
    """What the recaller needs inline: what the page teaches, what it already asks, and the terms it defines."""
    paper = page["type"] == "paper"
    if paper:
        items = [{"ref": f"concept:{c['id']}", "name": c["name"], "one_liner": c.get("one_liner", ""),
                  "gist": (c.get("intuition") or "")[:600], "formal": (c.get("formal") or "")[:600],
                  "example": (c.get("worked_example") or "")[:400], "misconceptions": (c.get("misconceptions") or [])[:3],
                  "source_anchor": c.get("source_anchor")} for c in page.get("concepts", [])]
        terms = page.get("glossary", []) or []
        asked = [q["question"] for q in page.get("self_check", []) or []]
        extra = {"core_idea": (page.get("big_picture") or {}).get("core_idea"),
                 "results": [r["claim"] for r in page.get("results", []) or []][:5],
                 "cheat_sheet": (page.get("cheat_sheet") or "")[:1500]}
    else:
        items = [{"ref": f"section:{s['id']}", "name": f"{s['id']} {s['title']}", "one_liner": "",
                  "gist": (s.get("core_idea") or "")[:600], "formal": (s.get("formal") or "")[:600],
                  "example": (s.get("examples") or [""])[0][:400], "misconceptions": (s.get("pitfalls") or [])[:3],
                  "source_anchor": s.get("source_anchor")} for s in page.get("sections", [])]
        terms = (page.get("summary") or {}).get("key_terms", []) or []
        asked = [q["question"] for s in page.get("sections", []) or [] for q in s.get("quick_check", []) or []]
        extra = {"goal": (page.get("overview") or {}).get("goal"),
                 "cheat_sheet": ((page.get("summary") or {}).get("cheat_sheet") or "")[:1500]}
    return {"type": page["type"], "domain": page["meta"].get("domain"),
            "title": page["meta"].get("title") or page["meta"].get("chapter_title"),
            "items": items, "terms": [{"term": t["term"], "definition": t["definition"][:300]} for t in terms],
            "already_asked": asked, **extra}


# --------------------------------------------------------------------------- derive (no agent)
def _clip(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def derive_recall(page: dict) -> dict | None:
    """A deck built mechanically from what the page already has: glossary terms and the questions it already asks.

    Worse than a written deck (the prompts are recognition-shaped), but it costs nothing and is clearly labelled."""
    cards: list[dict] = []
    seen: set[str] = set()

    def add(card: dict) -> None:
        cid = _slug(card["id"])
        while cid in seen:
            cid += "-2"
        seen.add(cid)
        cards.append({**card, "id": cid})

    paper = page["type"] == "paper"
    terms = (page.get("glossary") if paper else (page.get("summary") or {}).get("key_terms")) or []
    for t in terms:
        add({"id": f"def-{_slug(t['term'])}", "kind": "definition", "prompt": f"Define **{t['term']}**.",
             "answer": _clip(t["definition"], 400), "ref": "glossary" if paper else "summary"})
    if paper:
        for i, q in enumerate(page.get("self_check", []) or []):
            add({"id": f"sc-{i + 1}", "kind": "why", "prompt": q["question"], "answer": _clip(q["answer"], 600),
                 "ref": "self-check"})
        for c in page.get("concepts", []) or []:
            add({"id": f"idea-{c['id']}", "kind": "why", "prompt": f"What is **{c['name']}**, and why does the paper need it?",
                 "answer": _clip(c.get("one_liner", ""), 400), "ref": f"concept:{c['id']}", "source_anchor": c.get("source_anchor")})
    else:
        for s in page.get("sections", []) or []:
            for i, q in enumerate(s.get("quick_check", []) or []):
                add({"id": f"qc-{_slug(s['id'])}-{i + 1}", "kind": "why", "prompt": q["question"],
                     "answer": _clip(q["answer"], 600), "ref": f"section:{s['id']}", "source_anchor": s.get("source_anchor")})
    if len(cards) < 3:
        return None
    return {"intro": "A deck assembled mechanically from this page's glossary and its existing questions. It tests the "
                     "same material, but the prompts are the ones already written elsewhere on the page — regenerate the "
                     "page with the `recaller` agent for prompts written to be answered from memory.",
            "cards": cards, "derived": True}


# --------------------------------------------------------------------------- validation (shared by merge + check)
def recall_issues(page: dict, r: dict | None = None) -> list[tuple[str, str, str]]:
    """(severity, where, message) — errors are things the renderer cannot show; warnings are quality."""
    r = page.get("recall") if r is None else r
    out: list[tuple[str, str, str]] = []
    if not r:
        return out
    cards = r.get("cards") or []
    derived = bool(r.get("derived"))
    ids: set[str] = set()
    covered: set[str] = set()
    prompts: dict[str, str] = {}
    for c in cards:
        cid = c.get("id", "")
        where = f"recall:{cid or '?'}"
        if cid in ids:
            out.append(("error", where, "duplicate card id"))
        ids.add(cid)
        if c.get("kind") and c["kind"] not in KINDS:
            out.append(("warn", where, f"unknown kind {c['kind']!r}; shown as 'why'"))
        if c.get("ref"):
            covered.add(c["ref"])
            if anchor_for_ref(page, c["ref"]) is None:
                out.append(("warn", where, f"ref {c['ref']!r} matches nothing on the page"))
        else:
            out.append(("info", where, "no ref: the card does not link back to where it is taught"))
        key = re.sub(r"\W+", " ", (c.get("prompt") or "").lower()).strip()
        if key and key in prompts:
            out.append(("warn", where, f"prompt duplicates card {prompts[key]!r}"))
        prompts[key] = cid
        if len(c.get("answer") or "") > LONG_ANSWER and not derived:
            out.append(("warn", where, f"answer is {len(c['answer'])} chars; a recall answer is one checkable fact, not a lesson"))
        if len(c.get("prompt") or "") < 12:
            out.append(("warn", where, "prompt is very short"))
        if c.get("kind") == "cloze" and "___" not in (c.get("prompt") or ""):
            out.append(("warn", where, "cloze prompt has no ___ blank"))
    if len(cards) < MIN_CARDS:
        out.append(("warn", "recall", f"only {len(cards)} cards; aim for {MIN_CARDS}-{MAX_CARDS}"))
    if len(cards) > MAX_CARDS:
        out.append(("warn", "recall", f"{len(cards)} cards; more than {MAX_CARDS} is a reading list, not a deck"))
    key = "concepts" if page["type"] == "paper" else "sections"
    prefix = "concept:" if page["type"] == "paper" else "section:"
    for item in page.get(key, []) or []:
        if f"{prefix}{item['id']}" not in covered:
            out.append(("warn", "recall", f"{key[:-1]} {item['id']!r} has no recall card"))
    kinds = {c.get("kind") for c in cards}
    if not derived and len(kinds) < 3:
        out.append(("warn", "recall", f"cards use only {len(kinds)} kind(s); mix definition / formula / why / compute / predict"))
    return out


# --------------------------------------------------------------------------- prepare for the template
def prepare(page: dict, md: Callable[[str | None], str]) -> dict | None:
    r = page.get("recall")
    if not r or not r.get("cards"):
        return None
    cards = []
    for c in r["cards"]:
        kind = c.get("kind") if c.get("kind") in KINDS else "why"
        cards.append({"id": c["id"], "kind": kind, "kind_label": KIND_LABEL[kind],
                      "prompt": str(md(c.get("prompt"))), "answer": str(md(c.get("answer"))),
                      "hint": str(md(c["hint"])) if c.get("hint") else None,
                      "href": anchor_for_ref(page, c.get("ref")), "where": label_for_ref(page, c.get("ref")),
                      "source_anchor": c.get("source_anchor")})
    present = {c["kind"] for c in cards}
    return {"intro": str(md(r.get("intro"))), "cards": cards, "derived": bool(r.get("derived")),
            "kinds": [k for k in KINDS if k in present]}


# --------------------------------------------------------------------------- export: Anki / CSV
# The cards already live in page.recall; these are output formats, not new content (research_scope.md §7).
CSV_COLUMNS = ("id", "kind", "prompt", "answer", "hint", "ref", "taught_in", "source_anchor")
_KATEX_SPAN = re.compile(r'<(span|div) class="katex-src" data-display="([01])">(.*?)</\1>', re.S)


def export_rows(page: dict) -> list[dict]:
    """One flat row per card, Markdown as written, plus the human name of where it is taught."""
    rows = []
    for c in (page.get("recall") or {}).get("cards") or []:
        rows.append({"id": c["id"], "kind": c.get("kind") if c.get("kind") in KINDS else "why",
                     "prompt": c.get("prompt") or "", "answer": c.get("answer") or "", "hint": c.get("hint") or "",
                     "ref": c.get("ref") or "", "taught_in": label_for_ref(page, c.get("ref")) or "",
                     "source_anchor": c.get("source_anchor") or ""})
    return rows


def to_csv(page: dict) -> str:
    """RFC 4180 CSV with a header row; Markdown and $math$ kept as written (what a spreadsheet or another SRS reads)."""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(export_rows(page))
    return buf.getvalue()


def html_for_anki(text: str | None, md: Callable[[str | None], str]) -> str:
    """Markdown -> one line of HTML with the maths as MathJax delimiters (Anki renders \\( \\) and \\[ \\]), not KaTeX spans."""
    h = str(md(text))
    h = _KATEX_SPAN.sub(lambda m: (r"\[" + m.group(3) + r"\]") if m.group(2) == "1" else (r"\(" + m.group(3) + r"\)"), h)
    return re.sub(r"\s*\n\s*", " ", h).strip()


def deck_name(page: dict) -> str:
    m = page["meta"]
    if page["type"] == "paper":
        return f"Learner::{m['title']}"
    num = f"Ch. {m['chapter_number']} " if m.get("chapter_number") else ""
    return f"Learner::{m['book_title']}::{num}{m['chapter_title']}"


def note_prefix(page: dict) -> str:
    """Stable per page: the note guid is <prefix>::<card id>, so re-importing after an /upgrade updates the same notes."""
    m = page["meta"]
    return m["slug"] if page["type"] == "paper" else f"{m['slug']}-{m.get('tag') or _slug(m['chapter_title'])}"


def _tag(s: str) -> str:
    return re.sub(r"\s+", "_", s.strip()).replace(":", "::").replace("::::", "::")


def to_anki(page: dict, md: Callable[[str | None], str]) -> str:
    """Anki's text import (File -> Import) with file headers: tab-separated, HTML on, a guid column so a second import
    updates rather than duplicates, tags, and the deck to create. Columns: guid, front, back, tags. The hint sits on
    the front inside a <details> the learner can open; the back ends with where the page teaches it."""
    prefix = note_prefix(page)
    lines = ["#separator:tab", "#html:true", "#guid column:1", "#tags column:4", "#notetype:Basic",
             f"#deck:{deck_name(page).replace(chr(9), ' ')}", "#columns:guid\tfront\tback\ttags"]
    for row in export_rows(page):
        front = html_for_anki(row["prompt"], md)
        if row["hint"]:
            front += f' <details class="hint"><summary>Hint</summary>{html_for_anki(row["hint"], md)}</details>'
        back = html_for_anki(row["answer"], md)
        where = " · ".join(x for x in (row["taught_in"], row["source_anchor"]) if x)
        if where:
            back += f' <div class="where"><small>Taught in: {_html.escape(where)}</small></div>'
        tags = " ".join(_tag(t) for t in ("learner", prefix, f"kind::{row['kind']}", f"ref::{row['ref']}" if row["ref"] else "") if t)
        lines.append("\t".join(x.replace("\t", " ") for x in (f"{prefix}::{row['id']}", front, back, tags)))
    return "\n".join(lines) + "\n"


def export_files(page: dict, html_path: Path) -> dict:
    """The two file names next to a page (recall.csv / recall-anki.txt; chapters carry the chapter file's stem) and the
    names a browser saves them under."""
    base = "recall" if html_path.name == "index.html" else f"{html_path.stem}-recall"
    dl = note_prefix(page)
    return {"csv": {"file": f"{base}.csv", "download": f"{dl}-recall.csv", "mime": "text/csv"},
            "anki": {"file": f"{base}-anki.txt", "download": f"{dl}-recall-anki.txt", "mime": "text/plain"}}


def write_exports(page: dict, outdir: Path, html_path: Path, md: Callable[[str | None], str]) -> dict:
    """render(): write both files beside the page; returns {fmt: {href, download}} for the deck's Export links."""
    files = export_files(page, html_path)
    (outdir / files["csv"]["file"]).write_text(to_csv(page), encoding="utf-8")
    (outdir / files["anki"]["file"]).write_text(to_anki(page, md), encoding="utf-8")
    return {k: {"href": v["file"], "download": v["download"]} for k, v in files.items()}


def inline_exports(page: dict, md: Callable[[str | None], str]) -> dict:
    """The single-file export: the same two downloads as data: URIs, so the file needs nothing beside it."""
    import base64
    files = export_files(page, Path("index.html"))
    texts = {"csv": to_csv(page), "anki": to_anki(page, md)}
    return {k: {"href": f"data:{v['mime']};charset=utf-8;base64,{base64.b64encode(texts[k].encode('utf-8')).decode('ascii')}",
                "download": v["download"]} for k, v in files.items()}


# --------------------------------------------------------------------------- CLI actions
def _load(workdir: Path) -> dict:
    return json.loads((workdir / "page.json").read_text(encoding="utf-8"))


def _save(workdir: Path, page: dict) -> None:
    (workdir / "page.json").write_text(json.dumps(page, indent=2, ensure_ascii=False), encoding="utf-8")


def write_index(workdir: Path) -> Path:
    idx = build_index(_load(workdir))
    out = workdir / "recall-index.json"
    out.write_text(json.dumps(idx, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[recall] index: {len(idx['items'])} items, {len(idx['terms'])} terms -> {out}")
    return out


def merge(workdir: Path, parts_file: Path | None = None) -> bool:
    """parts/recall.json -> page.recall. Returns False when the parts file is unusable."""
    page = _load(workdir)
    src = parts_file or (workdir / "parts" / "recall.json")
    if not src.exists():
        print(f"[recall] no {src} — the recaller agent did not write it (nothing merged)")
        return False
    raw = json.loads(src.read_text(encoding="utf-8"))
    r = raw.get("recall", raw)                             # accept either a bare block or {recall: ...}
    if not isinstance(r, dict) or not r.get("cards"):
        print(f"[recall] {src} has no cards (nothing merged)")
        return False
    cards, seen = [], set()
    for c in r["cards"]:
        if not (c.get("prompt") or "").strip() or not (c.get("answer") or "").strip():
            print(f"[recall] WARN  card {c.get('id')!r} has an empty prompt or answer; dropped")
            continue
        cid = _slug(c.get("id") or c.get("prompt", "")[:40])
        while cid in seen:
            cid += "-2"
        seen.add(cid)
        if c.get("kind") not in KINDS:
            print(f"[recall] WARN  card {cid}: kind {c.get('kind')!r} is not one of {', '.join(KINDS)}; recorded as 'why'")
            c["kind"] = "why"                              # required by the schema — never drop it
        cards.append({k: v for k, v in {**c, "id": cid}.items() if k in ("id", "kind", "prompt", "answer", "hint", "ref", "source_anchor")})
    if not cards:
        print("[recall] every card was unusable (nothing merged)")
        return False
    page["recall"] = {k: v for k, v in {"intro": r.get("intro", ""), "cards": cards}.items() if v}
    _save(workdir, page)
    for sev, where, msg in recall_issues(page):
        print(f"[recall] {sev.upper():<5} {where:<28} {msg}")
    print(f"[recall] merged {len(cards)} cards into {workdir / 'page.json'}")
    return True


def derive(workdir: Path) -> bool:
    page = _load(workdir)
    r = derive_recall(page)
    if not r:
        print("[recall] nothing to derive from: the page has no glossary, self-check or quick-check questions")
        return False
    page["recall"] = r
    _save(workdir, page)
    print(f"[recall] derived {len(r['cards'])} cards from the glossary and existing questions "
          f"(a recaller agent writes better prompts)")
    return True


def remove(workdir: Path) -> bool:
    page = _load(workdir)
    if page.pop("recall", None) is None:
        print("[recall] page.json has no recall deck")
        return False
    _save(workdir, page)
    print("[recall] removed recall")
    return True


def export(workdir: Path, fmt: str, to: Path | None = None, out: Path = Path("output")) -> Path | None:
    """`harness recall <workdir> --export anki|csv [--to file]`. Without --to, the file lands next to the rendered page
    (the same file the page's Export link points at)."""
    from .render import md_to_html, output_paths
    page = _load(workdir)
    if not (page.get("recall") or {}).get("cards"):
        print("[recall] page.json has no recall deck to export (add one with /upgrade, or `harness recall <workdir> --derive`)")
        return None
    if fmt not in ("anki", "csv"):
        raise ValueError("format must be 'anki' or 'csv'")
    outdir, html_path = output_paths(page, out)
    files = export_files(page, html_path)
    target = Path(to) if to else outdir / files[fmt]["file"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(to_csv(page) if fmt == "csv" else to_anki(page, md_to_html), encoding="utf-8")
    n = len(page["recall"]["cards"])
    print(f"[recall] {n} cards -> {target}" + (" (Anki: File -> Import; maths renders through MathJax)" if fmt == "anki" else ""))
    return target


def _slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:60].strip("-")
    return s if _ID.match(s) else f"c-{s}" if s else "card"
