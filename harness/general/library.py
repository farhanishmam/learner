"""Saving a session's knowledge map and cheat sheet into the Research library: POST /api/sessions/<id>/library.

The page is a Learner Research page, `<out>/topic/<session id>/index.html` (out = `harness general --out`, default
output/, the folder `harness serve` serves), rendered with harness/render.py's environment and templates/topic.html:

  - the knowledge map through the `concept_graph` macro — the same ConceptGraph widget the session's Map tab uses, with
    each idea's status (mastered / learning / upcoming) kept and counted in the legend;
  - the cheat sheet: the body of the last top-level `:::kind Cheat sheet` container a tutor turn wrote (the wrap-up's),
    shown like a study page's cheat sheet. Before the wrap-up the page says when it will come.

A card.json beside the page lists it on the library home (output/index.html, *Topics*; render._update_site reads it).
Saving again replaces both, so the library copy follows the session; deleting the session leaves the copy where it is.
The model's Markdown goes through view.md, as in the app: raw HTML escaped, an image that is not inline data dropped.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from markupsafe import Markup

from .. import render as rrender
from ..graph import EDGE_KINDS, NODE_KINDS
from . import view
from .exports import CLOSE, FENCE, OPEN, one_line
from .store import check_id

DIR = "topic"                                   # <out>/topic/<session id>/
STATUSES = ("mastered", "learning", "upcoming")
NOTHING = "Nothing to save yet: the knowledge map starts with the plan, the cheat sheet comes with the wrap-up."


def _cheats(md: str) -> list[str]:
    """The bodies of the top-level containers titled "Cheat sheet" in one Markdown text, nesting and code fences respected
    (the same reading as exports.callouts, which lifts them out of the notes)."""
    found: list[str] = []
    body: list[str] | None = None
    depth, fence = 0, None
    for ln in str(md or "").split("\n"):
        f = FENCE.match(ln)
        if fence or f:
            if fence and f and f.group(1) == fence:
                fence = None
            elif not fence:
                fence = f.group(1)
            if body is not None:
                body.append(ln)
            continue
        m = OPEN.match(ln)
        if m and not CLOSE.match(ln):
            if depth == 0 and one_line(m.group(2)).lower().replace(" ", "") == "cheatsheet":
                body = []
            elif body is not None:
                body.append(ln)
            depth += 1
            continue
        if CLOSE.match(ln) and depth:
            depth -= 1
            if body is not None:
                if depth == 0:
                    found.append("\n".join(body).strip("\n"))
                    body = None
                else:
                    body.append(ln)
            continue
        if body is not None:
            body.append(ln)
    if body is not None and "".join(body).strip():          # left open: keep what it has
        found.append("\n".join(body).strip("\n"))
    return [b for b in found if b.strip()]


def cheat_sheet(s: dict) -> str | None:
    """The Markdown of the latest cheat sheet any tutor turn wrote (the wrap-up's), or None before there is one."""
    last = None
    for m in s.get("messages") or []:
        if m.get("role") != "tutor":
            continue
        for b in m.get("blocks") or []:
            if b.get("type") == "markdown":
                for c in _cheats(b.get("md") or ""):
                    last = c
    return last


def graph(s: dict) -> dict | None:
    """session.map in the shape the `concept_graph` macro and app.js's ConceptGraph take (graph.prepare's), status kept."""
    m = s.get("map") or {}
    raw = [n for n in m.get("nodes") or [] if isinstance(n, dict) and n.get("id")]
    if not raw:
        return None
    seen: set[str] = set()
    nodes = []
    for n in raw:
        if n["id"] in seen:
            continue
        seen.add(n["id"])
        nodes.append({"id": n["id"], "label": one_line(n.get("label")) or n["id"],
                      "kind": n.get("kind") if n.get("kind") in NODE_KINDS else "concept",
                      "status": n.get("status") if n.get("status") in STATUSES else "upcoming",
                      "summary": view.md(n.get("summary"), f"n-{n['id']}"), "href": None, "source_anchor": None})
    edges = []
    for i, e in enumerate(m.get("edges") or [], 1):
        if not isinstance(e, dict) or e.get("source") not in seen or e.get("target") not in seen or e["source"] == e["target"]:
            continue
        edges.append({"id": f"e{i}", "source": e["source"], "target": e["target"], "relation": one_line(e.get("relation")) or "relates to",
                      "kind": e.get("kind") if e.get("kind") in EDGE_KINDS else "other",
                      "summary": view.md(e.get("summary"), f"e{i}"), "source_anchor": None})
    present = {n["kind"] for n in nodes}
    return {"heading": "Knowledge map", "noun": "ideas", "summary": "", "nodes": nodes, "edges": edges, "derived": False,
            "kinds": [k for k in NODE_KINDS if k in present], "status": {k: sum(1 for n in nodes if n["status"] == k) for k in STATUSES}}


def _day(ts) -> str:
    t = time.localtime(float(ts))
    return f"{t.tm_mday} {time.strftime('%b %Y', t)}"


def _write(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def page_path(sid: str) -> str:
    """The page's path under the library root (and under `harness serve`'s URL root)."""
    return f"{DIR}/{check_id(sid)}/index.html"


def save(s: dict, out: Path | str, *, general_url: str = "", now: float | None = None) -> dict:
    """Write (or rewrite) the session's library page and card, then the library home. Returns the card. ValueError when
    the session has neither a map nor a cheat sheet yet."""
    now = time.time() if now is None else now
    sid = check_id(s.get("id"))
    g, cheat = graph(s), cheat_sheet(s)
    if not g and not cheat:
        raise ValueError(NOTHING)
    out = Path(out)
    d = out / DIR / sid
    d.mkdir(parents=True, exist_ok=True)
    p = s.get("profile") or {}
    chunks = (s.get("plan") or {}).get("chunks") or []
    title = one_line(s.get("title") or s.get("topic")) or sid
    lesson = f"{general_url.rstrip('/')}/#s={sid}" if general_url else ""
    t = {"id": sid, "title": title, "topic": one_line(s.get("topic")), "goal": one_line(p.get("goal_label") or p.get("goal")),
         "level": one_line(p.get("level_label") or p.get("level")), "done": sum(1 for c in chunks if c.get("status") == "done"),
         "total": len(chunks), "stage": s.get("stage"), "started": _day(s.get("created") or now), "saved": _day(now), "lesson_url": lesson}
    env = rrender.build_env()
    page = env.get_template("topic.html").render(
        title=title, kind_label="topic", t=t, graph=g, cheat=Markup(view.md(cheat, "cheat")) if cheat else None,
        assets="../../assets", home="../../index.html", source_file=None, inline=None,
        has_toc=False, has_reveal=False, is_home=False)
    _write(d / "index.html", page)
    card = {"kind": "topic", "slug": sid, "session": sid, "title": title, "goal": t["goal"], "ideas": len(g["nodes"]) if g else 0,
            "mastered": g["status"]["mastered"] if g else 0, "cheat_sheet": bool(cheat), "done": t["done"], "total": t["total"],
            "saved": now, "saved_label": t["saved"], "file": page_path(sid)}
    _write(d / "card.json", json.dumps(card, indent=2, ensure_ascii=False))
    rrender.build_site(out)                                  # assets + the library home, which lists the new card
    return card
