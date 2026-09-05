"""Bring pages that already exist up to the current feature set.

  harness upgrade                      what every page under work/ is missing, and the commands that would add it
  harness upgrade <workdir>            the same for one page
  harness upgrade <workdir> --derive   add every missing feature that has a mechanical fallback, then render + check
  harness upgrade --json               the same plan as JSON — what the /upgrade skill reads before spawning agents
  harness upgrade [<workdir>] --run     add every missing feature with agents on any harness (index -> `harness run` -> merge)

A **feature** here is an optional block of `page.json` that was added to the harness after some pages were already
generated (`concept_graph`, `recall`). Each one declares how to detect it, how an agent writes it, and whether Python
can derive a weaker version alone. Adding a feature never re-runs the pipeline: the page keeps its verified content
and gains a block.

Add a feature to `FEATURES` when you add one to the schema — that is the whole registration.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import graph, recall


@dataclass(frozen=True)
class Feature:
    name: str
    title: str
    applies_to: tuple[str, ...]                       # page["type"] values
    present: Callable[[dict], bool]
    index_cmd: str | None                             # deterministic step that prepares the agent's input
    workflow: str | None                              # Claude Code: .claude/workflows/<name>.js — the agent that writes the block
    run_cmd: str | None                               # any harness: the same agent via the portable runtime (`harness run`)
    merge_cmd: str                                    # deterministic merge + render + check
    derive: Callable[[Path], bool] | None             # mechanical fallback (no agent), or None
    derive_note: str = ""
    stats: Callable[[dict], str] = field(default=lambda p: "")


FEATURES: tuple[Feature, ...] = (
    Feature(
        name="graphs", title="Interactive concept map",
        applies_to=("paper", "book_chapter"),
        present=lambda p: bool(p.get("concept_graph")),
        index_cmd="uv run harness graph {workdir} --index",
        workflow="graph-pipeline",
        run_cmd="uv run harness run {workdir} --pipeline graph",
        merge_cmd="uv run harness graph {workdir}",
        derive=graph.derive,
        derive_note="papers only: a bare map from the cards' depends_on lists",
        stats=lambda p: f"{len((p.get('concept_graph') or {}).get('nodes') or [])} nodes, "
                        f"{len((p.get('concept_graph') or {}).get('edges') or [])} edges"
                        f"{' (derived)' if (p.get('concept_graph') or {}).get('derived') else ''}",
    ),
    Feature(
        name="recall", title="Active recall deck",
        applies_to=("paper", "book_chapter"),
        present=lambda p: bool((p.get("recall") or {}).get("cards")),
        index_cmd="uv run harness recall {workdir} --index",
        workflow="recall-pipeline",
        run_cmd="uv run harness run {workdir} --pipeline recall",
        merge_cmd="uv run harness recall {workdir}",
        derive=recall.derive,
        derive_note="a deck built from the glossary and the questions the page already asks",
        stats=lambda p: f"{len((p.get('recall') or {}).get('cards') or [])} cards"
                        f"{' (derived)' if (p.get('recall') or {}).get('derived') else ''}",
    ),
)

BY_NAME = {f.name: f for f in FEATURES}


# --------------------------------------------------------------------------- discovery
def find_pages(root: Path = Path("work")) -> list[Path]:
    """Every workdir under work/ that holds a page.json, papers first, fixtures last."""
    root = Path(root)
    if not root.exists():
        return []
    dirs = sorted({p.parent for p in root.glob("**/page.json")}, key=lambda d: (("fixtures" in d.parts), str(d)))
    return dirs


def plan_for(workdir: Path, only: list[str] | None = None) -> dict:
    workdir = Path(workdir)
    page = json.loads((workdir / "page.json").read_text(encoding="utf-8"))
    kind = page.get("type", "paper")
    title = page["meta"].get("title") or page["meta"].get("chapter_title") or workdir.name
    feats = []
    for f in FEATURES:
        if kind not in f.applies_to or (only and f.name not in only):
            continue
        have = f.present(page)
        feats.append({"feature": f.name, "title": f.title, "present": have,
                      "stats": f.stats(page) if have else "",
                      "index_cmd": f.index_cmd.format(workdir=workdir) if f.index_cmd else None,
                      "workflow": f.workflow, "workflow_args": {"workdir": str(workdir)},
                      "run_cmd": f.run_cmd.format(workdir=workdir) if f.run_cmd else None,
                      "merge_cmd": f.merge_cmd.format(workdir=workdir),
                      "can_derive": bool(f.derive), "derive_note": f.derive_note})
    return {"workdir": str(workdir), "type": kind, "title": title,
            "missing": [f["feature"] for f in feats if not f["present"]], "features": feats}


def plan(workdirs: list[Path] | None = None, only: list[str] | None = None, root: Path = Path("work")) -> list[dict]:
    return [plan_for(w, only) for w in (workdirs if workdirs else find_pages(root))]


# --------------------------------------------------------------------------- actions
def apply_derived(workdir: Path, names: list[str], out: Path = Path("output")) -> bool:
    """Add every named feature that has a mechanical fallback. Returns True when the page ends up rendering clean."""
    from .check import check
    from .render import render

    workdir = Path(workdir)
    page = json.loads((workdir / "page.json").read_text(encoding="utf-8"))
    changed = []
    for name in names:
        f = BY_NAME.get(name)
        if not f or not f.derive:
            print(f"[upgrade] {name}: no mechanical fallback — run the {f.workflow if f else '?'} workflow (an agent writes it)")
            continue
        if f.present(page):
            print(f"[upgrade] {name}: already present, left alone")
            continue
        if f.derive(workdir):
            changed.append(name)
    if not changed:
        print("[upgrade] nothing derived")
        return True
    render(workdir, Path(out))
    ok = check(workdir, Path(out))
    print(f"[upgrade] {workdir}: added {', '.join(changed)} (derived)")
    return ok


def print_plan(plans: list[dict]) -> None:
    total_missing = 0
    for p in plans:
        missing = [f for f in p["features"] if not f["present"]]
        total_missing += len(missing)
        head = f"{p['workdir']}  ({p['type']}) — {p['title']}"
        print(f"\n{head}\n{'-' * min(len(head), 100)}")
        for f in p["features"]:
            if f["present"]:
                print(f"  [x] {f['feature']:<8} {f['title']}{'  ·  ' + f['stats'] if f['stats'] else ''}")
            else:
                print(f"  [ ] {f['feature']:<8} {f['title']}  — MISSING")
                if f["index_cmd"]:
                    print(f"        1. {f['index_cmd']}")
                print(f"        2. Workflow({{ name: \"{f['workflow']}\", args: {{ workdir: \"{p['workdir']}\" }} }})   (Claude Code)")
                if f.get("run_cmd"):
                    print(f"           or: {f['run_cmd']}   (any harness; --adapter to pick one)")
                print(f"        3. {f['merge_cmd']}")
                if f["can_derive"]:
                    print(f"        (or, without an agent: uv run harness upgrade {p['workdir']} --derive — {f['derive_note']})")
    print(f"\n[upgrade] {len(plans)} page(s), {total_missing} feature(s) missing."
          f"{' Run /upgrade to add them with agents.' if total_missing else ' Everything is up to date.'}")


def apply_run(workdir: Path, names: list[str], adapter: str | None, out: Path = Path("output")) -> bool:
    """Add every named feature with its agent through the portable runtime (`harness run ... --merge`), any harness."""
    from .study import FEATURE_PIPELINES, run_cmd
    ok = True
    for name in names:
        pipeline = FEATURE_PIPELINES.get(name)
        if not pipeline:
            print(f"[upgrade] {name}: no agent pipeline registered")
            ok = False
            continue
        print(f"[upgrade] {workdir}: adding {name} via `harness run --pipeline {pipeline} --merge`")
        ok = run_cmd(workdir, pipeline, merge=True, out=out, adapter=adapter) == 0 and ok
    return ok


def run(workdir: str | None, only: list[str] | None, do_derive: bool, as_json: bool, out: Path = Path("output"),
        root: Path = Path("work"), do_run: bool = False, adapter: str | None = None) -> int:
    workdirs = [Path(workdir)] if workdir else None
    if workdirs and not (workdirs[0] / "page.json").exists():
        print(f"[upgrade] {workdirs[0]}/page.json does not exist")
        return 1
    plans = plan(workdirs, only, root)
    if not plans:
        print(f"[upgrade] no pages found under {root}/ — generate one with /paper or /book first")
        return 0
    if as_json:
        print(json.dumps(plans, indent=2))
        return 0
    if do_derive or do_run:
        ok = True
        for p in plans:
            if p["missing"]:
                ok = (apply_run(Path(p["workdir"]), p["missing"], adapter, out) if do_run else apply_derived(Path(p["workdir"]), p["missing"], out)) and ok
        return 0 if ok else 1
    print_plan(plans)
    return 0
