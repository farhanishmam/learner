"""Concept graph: the interactive map of ideas on a study page (`page.concept_graph`).

  harness graph <workdir>            merge parts/concept-graph.json (written by the mapper agent) into page.json, render, check
  harness graph <workdir> --index    write graph-index.json — the slim card/section index the mapper works from
  harness graph <workdir> --derive   papers only: build a bare graph from concepts[].depends_on (no agent, no prose)
  harness graph <workdir> --remove   drop the graph from page.json and re-render

The pane is rendered iff page.json has `concept_graph` (opt-in via `--graphs` on /paper and /book).
`prepare()` turns the block into what the template embeds: markdown pre-rendered to HTML, refs resolved to anchors,
dangling edges dropped (harness check reports them).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Callable

NODE_KINDS = ("concept", "mechanism", "theorem", "result", "problem", "prerequisite")
EDGE_KINDS = ("depends-on", "uses", "part-of", "produces", "motivates", "generalizes", "proves", "example-of",
              "contrasts-with", "equivalent-to", "other")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")


# --------------------------------------------------------------------------- refs
def anchor_for_ref(page: dict, ref: str | None) -> str | None:
    """placement-style ref -> #anchor on the rendered page (None when it points at nothing)."""
    if not ref:
        return None
    if ref.startswith("concept:"):
        cid = ref[len("concept:"):]
        return f"#concept-{cid}" if any(c["id"] == cid for c in page.get("concepts", []) or []) else None
    if ref.startswith("section:"):
        sid = ref[len("section:"):]
        return f"#sec-{sid.replace('.', '-')}" if any(s["id"] == sid for s in page.get("sections", []) or []) else None
    paper = page.get("type") == "paper"
    fixed = ({"walkthrough": ("walkthrough", "walkthrough"), "results": ("results", "results"), "lineage": ("lineage", "lineage"),
              "overview": ("big_picture", "big-picture")} if paper else
             {"overview": ("overview", "overview"), "exercises": ("exercises", "exercises"), "summary": ("summary", "summary")})
    hit = fixed.get(ref.split(":", 1)[0])
    if not hit:
        return None
    field, anchor = hit
    return f"#{anchor}" if page.get(field) else None


# --------------------------------------------------------------------------- index for the mapper agent
def build_index(page: dict) -> dict:
    """What the mapper needs inline: ids, names, one-liners, a slice of the intuition, dependencies. Small on purpose."""
    if page["type"] == "paper":
        items = [{"ref": f"concept:{c['id']}", "name": c["name"], "one_liner": c.get("one_liner", ""),
                  "gist": (c.get("intuition") or "")[:700], "depends_on": c.get("depends_on") or [], "source_anchor": c.get("source_anchor")}
                 for c in page.get("concepts", [])]
        extra = {"problem": (page.get("big_picture") or {}).get("problem"), "core_idea": (page.get("big_picture") or {}).get("core_idea"),
                 "results": [r["claim"] for r in page.get("results", []) or []][:5], "has_walkthrough": bool(page.get("walkthrough"))}
    else:
        items = [{"ref": f"section:{s['id']}", "name": f"{s['id']} {s['title']}", "one_liner": next((m["one_liner"] for m in (page.get("overview") or {}).get("map", []) if m["id"] == s["id"]), ""),
                  "gist": (s.get("core_idea") or "")[:700], "depends_on": [], "source_anchor": s.get("source_anchor")}
                 for s in page.get("sections", [])]
        extra = {"goal": (page.get("overview") or {}).get("goal"), "builds_on": (page.get("overview") or {}).get("builds_on"),
                 "key_terms": [t["term"] for t in (page.get("summary") or {}).get("key_terms", []) or []][:20]}
    return {"type": page["type"], "domain": page["meta"].get("domain"), "title": page["meta"].get("title") or page["meta"].get("chapter_title"),
            "items": items, **extra}


# --------------------------------------------------------------------------- derive (papers, no agent)
def derive_graph(page: dict) -> dict | None:
    if page.get("type") != "paper":
        return None
    concepts = page.get("concepts", []) or []
    names = {c["id"]: c["name"] for c in concepts}
    nodes = [{"id": c["id"], "label": c["name"], "kind": "concept", "summary": c.get("one_liner") or c["name"], "ref": f"concept:{c['id']}",
              "source_anchor": c.get("source_anchor")} for c in concepts]
    edges = [{"source": c["id"], "target": d, "relation": "depends on", "kind": "depends-on",
              "summary": f"**{c['name']}** builds on **{names[d]}** — taken from the card's `depends_on` list. This graph was derived mechanically; "
                         f"run the page with `--graphs` for a written account of the relationship."}
             for c in concepts for d in (c.get("depends_on") or []) if d in names and d != c["id"]]
    if len(nodes) < 2:
        return None
    return {"summary": "A bare dependency map derived from the concept cards: an arrow from A to B means A's card lists B under *depends on*. "
                       "Click a node for its one-liner; regenerate with `--graphs` for written relationships.",
            "nodes": nodes, "edges": edges, "derived": True}


# --------------------------------------------------------------------------- validation (shared by merge + check)
def graph_issues(page: dict, g: dict | None = None) -> list[tuple[str, str, str]]:
    """(severity, where, message) — errors are things the renderer cannot show; warnings are quality."""
    g = page.get("concept_graph") if g is None else g
    out: list[tuple[str, str, str]] = []
    if not g:
        return out
    nodes, edges = g.get("nodes") or [], g.get("edges") or []
    ids: list[str] = []
    for n in nodes:
        nid = n.get("id", "")
        if nid in ids:
            out.append(("error", f"graph:node:{nid}", "duplicate node id"))
        ids.append(nid)
        if n.get("kind") and n["kind"] not in NODE_KINDS:
            out.append(("warn", f"graph:node:{nid}", f"unknown kind {n['kind']!r}; shown as 'concept'"))
        if n.get("ref") and anchor_for_ref(page, n["ref"]) is None:
            out.append(("warn", f"graph:node:{nid}", f"ref {n['ref']!r} matches nothing on the page"))
        if len(n.get("summary") or "") < 40 and not g.get("derived"):
            out.append(("warn", f"graph:node:{nid}", "summary is very short; say what it is and why it is on the map"))
    idset = set(ids)
    degree = {i: 0 for i in ids}
    seen_pairs: set[tuple[str, str]] = set()
    for i, e in enumerate(edges):
        s, t = e.get("source"), e.get("target")
        where = f"graph:edge:{i + 1}"
        if s not in idset or t not in idset:
            out.append(("error", where, f"edge {s!r} -> {t!r} references an unknown node; dropped"))
            continue
        if s == t:
            out.append(("warn", where, f"self-loop on {s!r}; dropped"))
            continue
        if (s, t) in seen_pairs:
            out.append(("warn", where, f"duplicate edge {s!r} -> {t!r}"))
        seen_pairs.add((s, t))
        degree[s] += 1
        degree[t] += 1
        if e.get("kind") and e["kind"] not in EDGE_KINDS:
            out.append(("warn", where, f"unknown kind {e['kind']!r}; shown as 'other'"))
        if len(e.get("summary") or "") < 60 and not g.get("derived"):
            out.append(("warn", where, f"relationship {s!r} -> {t!r}: summary is very short; explain how the two connect"))
    for nid, d in degree.items():
        if d == 0 and len(nodes) > 1:
            out.append(("warn", f"graph:node:{nid}", "isolated node (no edges)"))
    if len(nodes) < 3:
        out.append(("warn", "graph", f"only {len(nodes)} nodes"))
    refs = {n.get("ref") for n in nodes}
    if page["type"] == "paper":
        for c in page.get("concepts", []) or []:
            if f"concept:{c['id']}" not in refs:
                out.append(("warn", "graph", f"concept {c['id']!r} has no node on the graph"))
    else:
        for s in page.get("sections", []) or []:
            if f"section:{s['id']}" not in refs:
                out.append(("warn", "graph", f"section {s['id']!r} has no node on the graph"))
    return out


# --------------------------------------------------------------------------- prepare for the template
def prepare(page: dict, md: Callable[[str | None], str]) -> dict | None:
    g = page.get("concept_graph")
    if not g or not g.get("nodes"):
        return None
    ids = {n["id"] for n in g["nodes"]}
    nodes = [{"id": n["id"], "label": n["label"], "kind": n.get("kind") if n.get("kind") in NODE_KINDS else "concept",
              "summary": str(md(n.get("summary"))), "href": anchor_for_ref(page, n.get("ref")), "source_anchor": n.get("source_anchor")}
             for n in g["nodes"]]
    edges = []
    for i, e in enumerate(g.get("edges") or []):
        if e.get("source") not in ids or e.get("target") not in ids or e["source"] == e["target"]:
            continue
        edges.append({"id": f"e{i + 1}", "source": e["source"], "target": e["target"], "relation": e.get("relation") or "relates to",
                      "kind": e.get("kind") if e.get("kind") in EDGE_KINDS else "other", "summary": str(md(e.get("summary"))),
                      "source_anchor": e.get("source_anchor")})
    present = {n["kind"] for n in nodes}
    return {"summary": str(md(g.get("summary"))), "nodes": nodes, "edges": edges, "derived": bool(g.get("derived")),
            "kinds": [k for k in NODE_KINDS if k in present]}


# --------------------------------------------------------------------------- CLI actions
def _load(workdir: Path) -> dict:
    return json.loads((workdir / "page.json").read_text(encoding="utf-8"))


def _save(workdir: Path, page: dict) -> None:
    (workdir / "page.json").write_text(json.dumps(page, indent=2, ensure_ascii=False), encoding="utf-8")


def write_index(workdir: Path) -> Path:
    idx = build_index(_load(workdir))
    out = workdir / "graph-index.json"
    out.write_text(json.dumps(idx, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[graph] index: {len(idx['items'])} items -> {out}")
    return out


def merge(workdir: Path, parts_file: Path | None = None) -> bool:
    """parts/concept-graph.json -> page.concept_graph. Returns False when the parts file is unusable."""
    page = _load(workdir)
    src = parts_file or (workdir / "parts" / "concept-graph.json")
    if not src.exists():
        print(f"[graph] no {src} — the mapper agent did not write it (nothing merged)")
        return False
    raw = json.loads(src.read_text(encoding="utf-8"))
    g = raw.get("concept_graph", raw)                      # accept either a bare block or {concept_graph: ...}
    if not isinstance(g, dict) or not g.get("nodes"):
        print(f"[graph] {src} has no nodes (nothing merged)")
        return False
    unsure = g.get("unsure") or []                         # relationships the mapper could not confirm in the source -> verification flags
    g = {"summary": g.get("summary", ""), "nodes": g["nodes"], "edges": g.get("edges") or []}
    for n in g["nodes"]:                                   # normalise ids the way the schema wants them
        n["id"] = _slug(n.get("id") or n.get("label", ""))
        if n.get("kind") and n["kind"] not in NODE_KINDS:
            print(f"[graph] WARN  node {n['id']}: unknown kind {n['kind']!r} dropped (allowed: {', '.join(NODE_KINDS)})")
        if n.get("kind") not in NODE_KINDS:
            n.pop("kind", None)
    for e in g["edges"]:
        e["source"], e["target"] = _slug(e.get("source", "")), _slug(e.get("target", ""))
        if e.get("kind") and e["kind"] not in EDGE_KINDS:
            print(f"[graph] WARN  edge {e['source']} -> {e['target']}: unknown kind {e['kind']!r} dropped")
        if e.get("kind") not in EDGE_KINDS:
            e.pop("kind", None)
    page["concept_graph"] = g
    if unsure:
        v = page.setdefault("verification", {})
        flags = [f for f in v.get("fidelity_issues") or [] if not str(f.get("where", "")).startswith("concept_graph:")]
        for u in unsure:
            flags.append({"where": f"concept_graph: {_slug(u.get('source', ''))} -> {_slug(u.get('target', ''))}", "issue": u.get("note") or "the mapper could not confirm this relationship in the source", "severity": "info"})
        v["fidelity_issues"] = flags
        print(f"[graph] {len(unsure)} relationship(s) the mapper could not confirm -> verification.fidelity_issues (info)")
    issues = graph_issues(page, g)
    g["edges"] = [e for e in g["edges"] if e["source"] != e["target"] and {e["source"], e["target"]} <= {n["id"] for n in g["nodes"]}]
    _save(workdir, page)
    for sev, where, msg in issues:
        print(f"[graph] {sev.upper():<5} {where:<28} {msg}")
    print(f"[graph] merged {len(g['nodes'])} nodes, {len(g['edges'])} edges into {workdir / 'page.json'}")
    return True


def derive(workdir: Path) -> bool:
    page = _load(workdir)
    g = derive_graph(page)
    if not g:
        print("[graph] --derive works for papers with concepts[].depends_on; nothing derived")
        return False
    page["concept_graph"] = g
    _save(workdir, page)
    print(f"[graph] derived {len(g['nodes'])} nodes, {len(g['edges'])} edges from depends_on (no prose — a mapper agent writes better ones)")
    return True


def remove(workdir: Path) -> bool:
    page = _load(workdir)
    if page.pop("concept_graph", None) is None:
        print("[graph] page.json has no concept_graph")
        return False
    _save(workdir, page)
    print("[graph] removed concept_graph")
    return True


def _slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s if _ID.match(s) else f"n-{s}" if s else "node"
