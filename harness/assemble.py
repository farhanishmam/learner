"""Deterministic assembly: parts/*.json -> page.json.  `harness assemble <workdir> [--no-render]`

The agents write parts; Python stitches them. Nothing here is authored — every card, section, lineage entry, figure
and flag is copied from a file an agent wrote, so the last agent of a run (the assembler) no longer retypes a
400 KB page.json by hand. It writes only what needs a view of the whole page (`parts/crosscut.json`) and the run's
facts (`parts/run.json`, verbatim from the pipeline), then runs this.

  parts/spine.json               reader: meta, tldr, prerequisites, big_picture | overview, sections (index), figure_placements
  parts/concept-<id>.json        explainer cards (papers)          parts/section-<id>.json   tutor blocks (chapters)
  parts/lineage.json, walkthrough.json, results.json   (papers)    parts/exercises.json, exercise-revised-<id>.json (chapters)
  parts/diagrams-*.json          diagrammer batches               parts/concept-graph.json, recall.json  (mapper / recaller)
  parts/run.json                 {depth, agents, concepts|sections: [{id, ok, issues}], missing, exercises: [{id, verified, verifier_notes}]}
  parts/crosscut.json            assembler: glossary, self_check, cheat_sheet, further_reading | summary; diagrams; figures overrides; verification extras

Then: recompute (worked_example_code) -> diagrams -> render -> check, exactly as the merge commands do. page.json is
REPLACED from the parts on every run; `recall` / `concept_graph` already on the page survive when no part supersedes them.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import graph, recall

FIGURE_KEYS = ("id", "kind", "label", "page", "caption", "path", "placement", "why_it_matters")


def _read(p: Path):
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"[assemble] WARN  {p} is not valid JSON ({e}); ignored")
        return None


def pid(section_id: str) -> str:
    return section_id.replace(".", "-")


def _flag(where: str, issue: str, severity: str = "warn", fix: str | None = None) -> dict:
    text = issue + (f" Fix: {fix}" if fix else "")
    return {"where": where, "issue": text, "severity": severity if severity in ("info", "warn", "error") else "warn"}


def _run_flags(run: dict, unit: str) -> list[dict]:
    """The pipeline's verdicts (authoritative: they come from the run, not the files) -> verification issues."""
    out = []
    for c in run.get(unit) or []:
        if c.get("ok"):
            continue
        issues = c.get("issues") or []
        if not issues:
            out.append(_flag(f"{unit[:-1]}:{c.get('id')}", "the verifier rejected this and no issue text was recorded", "warn"))
        for i in issues:
            out.append(_flag(f"{unit[:-1]}:{c.get('id')} · {i.get('where', '')}".rstrip(" ·"), i.get("issue", ""), i.get("severity", "warn"), i.get("fix")))
    return out


def _figures(source: list[dict], spine: dict, crosscut: dict) -> list[dict]:
    placed = {p.get("id"): p for p in (spine.get("figure_placements") or [])}
    override = {f.get("id"): f for f in (crosscut.get("figures") or [])}
    out = []
    for f in source or []:
        fig = {k: f.get(k) for k in FIGURE_KEYS if k in f}
        p = {**(placed.get(f.get("id")) or {}), **(override.get(f.get("id")) or {})}
        if p.get("placement"):
            fig["placement"] = p["placement"]
        elif f.get("kind") == "table":
            fig["placement"] = "none"
        if p.get("why_it_matters"):
            fig["why_it_matters"] = p["why_it_matters"]
        out.append(fig)
    return out


def _diagrams(parts: Path, extra: list[list[dict] | None]) -> list[dict]:
    items: list[dict] = []
    for f in sorted(parts.glob("diagrams-*.json"), key=lambda p: (len(p.stem), p.stem)):
        d = _read(f) or {}
        items += list(d.get("items") or d.get("diagrams") or [])
    for lst in extra:
        items += list(lst or [])
    seen, out = set(), []
    for d in items:
        if not isinstance(d, dict) or not d.get("id"):
            continue
        if d["id"] in seen:
            print(f"[assemble] WARN  duplicate diagram id {d['id']!r}; keeping the first")
            continue
        seen.add(d["id"])
        out.append(d)
    return out


def _recheck_flags(workdir: Path, unit: str) -> list[dict]:
    """What `harness recompute` found, as verification issues."""
    data = _read(workdir / "recompute.json") or {}
    out = []
    for cid, st in data.items():
        if not st.get("ran"):
            continue
        where = f"{unit}:{cid} · worked_example_code"
        if not st.get("ok"):
            out.append(_flag(where, f"the example's own script failed when re-run: {str(st.get('error') or '')[:300]}", "error"))
        elif st.get("unmatched"):
            u = st["unmatched"]
            out.append(_flag(where, f"{len(u)} number(s) in the text were not printed by the example's script: {', '.join(map(str, u[:8]))}"
                                    f"{' …' if len(u) > 8 else ''}", "warn"))
    return out


# --------------------------------------------------------------------------- paper
def assemble_paper(workdir: Path, spine: dict, run: dict, crosscut: dict, old: dict) -> tuple[dict, list[str]]:
    parts = workdir / "parts"
    meta_src = _read(workdir / "meta.json") or {}
    missing: list[str] = []
    flags: list[dict] = []

    concepts = []
    for c in spine.get("concepts") or []:
        card = _read(parts / f"concept-{c['id']}.json")
        if not card or not isinstance(card, dict) or "worked_example" not in card:
            missing.append(f"{c['id']} {c.get('name', '')}".strip())
            continue
        card = {k: v for k, v in card.items() if k != "verification"}
        card["id"] = c["id"]
        card.setdefault("name", c.get("name"))
        card.setdefault("one_liner", c.get("one_liner"))
        card.setdefault("source_anchor", c.get("source_anchor"))
        concepts.append(card)
    ids = {c["id"] for c in concepts}
    for c in concepts:
        c["depends_on"] = [d for d in (c.get("depends_on") or []) if d in ids and d != c["id"]]
    for m in set(missing) | set(run.get("missing") or []):
        flags.append(_flag(f"concept:{m.split(' ')[0]}", f"no concept card was written for **{m}** (the explainer returned nothing); the concept is absent from this page", "error"))

    lineage = _read(parts / "lineage.json") or {}
    walk = _read(parts / "walkthrough.json") or {}
    results = _read(parts / "results.json") or {}
    for name, present in (("lineage", bool(lineage)), ("walkthrough", bool(walk)), ("results", bool(results))):
        if not present:
            flags.append(_flag(name, f"parts/{name}.json is missing — that block is absent from this page", "warn"))

    page = {"type": "paper",
            "meta": {**(spine.get("meta") or {}), "slug": workdir.name, **({"source_file": meta_src["source_file"]} if meta_src.get("source_file") else {})},
            "tldr": spine.get("tldr"), "prerequisites": spine.get("prerequisites") or [], "big_picture": spine.get("big_picture"),
            "lineage": {"before": lineage.get("before") or [], "after": lineage.get("after") or []} if lineage else None,
            "concepts": concepts,
            "walkthrough": {"setup": walk.get("setup"), "steps": walk.get("steps") or []} if walk else None,
            "results": results.get("results"), "limitations": results.get("limitations"),
            "self_check": crosscut.get("self_check"), "glossary": crosscut.get("glossary"), "cheat_sheet": crosscut.get("cheat_sheet"),
            "further_reading": crosscut.get("further_reading"),
            "figures": _figures(_read(workdir / "figures.json") or [], spine, crosscut),
            "diagrams": _diagrams(parts, [walk.get("diagrams"), crosscut.get("diagrams")])}
    for k in ("recall", "concept_graph"):
        if old.get(k):
            page[k] = old[k]                       # merged by an earlier upgrade; a newer parts file (below) supersedes it
    cross_v = crosscut.get("verification") or {}
    page["verification"] = {
        "depth": run.get("depth") or cross_v.get("depth") or old.get("verification", {}).get("depth") or "unknown",
        "fidelity_issues": _run_flags(run, "concepts") + flags + list(cross_v.get("fidelity_issues") or []),
        "unconfirmed_history": list(lineage.get("unconfirmed") or []) + list(cross_v.get("unconfirmed_history") or []),
        "example_recheck": _recheck_flags(workdir, "concept") + list(cross_v.get("example_recheck") or []),
    }
    return {k: v for k, v in page.items() if v is not None}, missing


# --------------------------------------------------------------------------- book chapter
def assemble_book(workdir: Path, spine: dict, run: dict, crosscut: dict, old: dict) -> tuple[dict, list[str]]:
    parts = workdir / "parts"
    bookdir = workdir.parent.parent if workdir.parent.name == "chapters" else workdir
    meta_src = _read(bookdir / "meta.json") or {}
    sections_json = _read(workdir / "sections.json") or {}
    missing: list[str] = []
    flags: list[dict] = []

    sections = []
    for s in spine.get("sections") or []:
        block = _read(parts / f"section-{pid(s['id'])}.json")
        if not block or not isinstance(block, dict) or "core_idea" not in block:
            missing.append(f"{s['id']} {s.get('title', '')}".strip())
            continue
        block = {k: v for k, v in block.items() if k != "verification"}
        block["id"], block["title"] = s["id"], block.get("title") or s.get("title")
        sections.append(block)
    for m in set(missing) | set(run.get("missing") or []):
        flags.append(_flag(f"section:{m.split(' ')[0]}", f"section **{m}** was not taught (the tutor returned nothing); it is absent from this page", "error"))

    ex_src = _read(parts / "exercises.json") or {}
    exercises = list(ex_src.get("items") if isinstance(ex_src, dict) else ex_src or [])
    revised = {}
    for f in parts.glob("exercise-revised-*.json"):
        r = _read(f)
        if r and r.get("id"):
            revised[str(r["id"])] = r
    verdicts = {str(e.get("id")): e for e in (run.get("exercises") or [])}
    out_ex = []
    for e in exercises:
        e = dict(revised.get(str(e.get("id")), e))
        v = verdicts.get(str(e.get("id")))
        if v is not None:
            e["verified"] = bool(v.get("verified"))
            if v.get("verifier_notes"):
                e["verifier_notes"] = v["verifier_notes"]
        out_ex.append(e)
    if not exercises:
        flags.append(_flag("exercises", "parts/exercises.json is missing — the exercise set is absent from this page", "warn"))

    summary = crosscut.get("summary") or {}
    page = {"type": "book_chapter",
            "meta": {**(spine.get("meta") or {}), "slug": bookdir.name, "tag": workdir.name if workdir != bookdir else (spine.get("meta") or {}).get("tag"),
                     **({"source_file": meta_src["source_file"]} if meta_src.get("source_file") else {})},
            "tldr": spine.get("tldr"), "prerequisites": spine.get("prerequisites") or [], "overview": spine.get("overview"),
            "sections": sections, "exercises": out_ex,
            "summary": {"cheat_sheet": summary.get("cheat_sheet") or crosscut.get("cheat_sheet"),
                        **({"key_terms": summary["key_terms"]} if summary.get("key_terms") else {}),
                        **({"next_chapter_bridge": summary["next_chapter_bridge"]} if summary.get("next_chapter_bridge") else {})},
            "further_reading": crosscut.get("further_reading"),
            "figures": _figures(sections_json.get("figures") or [], spine, crosscut),
            "diagrams": _diagrams(parts, [crosscut.get("diagrams")])}
    if not page["meta"].get("tag"):
        page["meta"].pop("tag", None)
    for k in ("recall", "concept_graph"):
        if old.get(k):
            page[k] = old[k]
    cross_v = crosscut.get("verification") or {}
    expected = len(spine.get("sections") or [])
    page["verification"] = {
        "depth": run.get("depth") or cross_v.get("depth") or old.get("verification", {}).get("depth") or "unknown",
        "coverage": {"expected": expected, "covered": len(sections), "missing": sorted(set(missing) | set(run.get("missing") or []))},
        "fidelity_issues": _run_flags(run, "sections") + flags + _recheck_flags(workdir, "section") + list(cross_v.get("fidelity_issues") or []),
        "exercise_disagreements": [_flag(f"exercise {e.get('id')}", e.get("verifier_notes") or "the blind solver disagreed with the reference solution", "warn")
                                   for e in out_ex if e.get("verified") is False] + list(cross_v.get("exercise_disagreements") or []),
    }
    return {k: v for k, v in page.items() if v is not None}, missing


# --------------------------------------------------------------------------- entry
def assemble(workdir: Path, out: Path = Path("output"), render_after: bool = True) -> bool:
    workdir = Path(workdir)
    parts = workdir / "parts"
    spine = _read(parts / "spine.json")
    if not spine:
        print(f"[assemble] {parts / 'spine.json'} is missing or unreadable — nothing to assemble")
        return False
    run = _read(parts / "run.json") or {}
    crosscut = _read(parts / "crosscut.json") or {}
    if not crosscut:
        print("[assemble] WARN  parts/crosscut.json is missing: glossary / self-check / cheat sheet will be absent (check reports what the schema requires)")
    old = _read(workdir / "page.json") or {}
    is_book = "sections" in spine and "overview" in spine
    page, missing = (assemble_book if is_book else assemble_paper)(workdir, spine, run, crosscut, old)
    (workdir / "page.json").write_text(json.dumps(page, indent=2, ensure_ascii=False), encoding="utf-8")
    unit = "sections" if is_book else "concepts"
    print(f"[assemble] {workdir / 'page.json'}: {len(page.get(unit) or [])} {unit}, {len(page.get('diagrams') or [])} diagrams, "
          f"{len(page.get('figures') or [])} figures, {len(page['verification'].get('fidelity_issues') or [])} flag(s)"
          + (f"; MISSING: {', '.join(missing)}" if missing else ""))
    if (parts / "concept-graph.json").exists():
        graph.merge(workdir)
    if (parts / "recall.json").exists():
        recall.merge(workdir)

    from .recompute import recompute
    recompute(workdir)                                   # reruns worked_example_code; check reads recompute.json
    page = _read(workdir / "page.json") or page          # merges may have touched the file
    page["verification"]["example_recheck" if not is_book else "fidelity_issues"] = [
        f for f in page["verification"].get("example_recheck" if not is_book else "fidelity_issues", []) if "worked_example_code" not in f.get("where", "")
    ] + _recheck_flags(workdir, "section" if is_book else "concept")
    (workdir / "page.json").write_text(json.dumps(page, indent=2, ensure_ascii=False), encoding="utf-8")
    if not render_after:
        return True
    from .check import check
    from .diagrams import process
    from .render import render
    process(workdir)
    render(workdir, out)
    return check(workdir, out)
