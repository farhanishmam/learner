"""The portable front door.

  harness run   <workdir> [--pipeline ...]   the agents only — the replacement for Claude Code's Workflow tool call
  harness study <pdf> ...                    ingest -> (slice) -> chunk -> run -> check -> report, in one command

Every slash command (`/paper` in Claude Code, the emitted Codex / OpenCode prompts) is a thin wrapper around these two.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import adapters, pipelines, prefs
from . import config as cfgmod
from .pipelines.common import load_chunks
from .runtime import Runtime

FEATURE_PIPELINES = {"graphs": "graph", "recall": "recall"}


def make_runtime(workdir: Path, *, adapter: str | None = None, concurrency: int | None = None, resume: bool = False, progress: str = "text") -> Runtime:
    cfg = cfgmod.load()
    ad = adapters.make(adapter, cfg)
    ok, detail = ad.available()
    if not ok:
        raise SystemExit(f"[run] adapter '{ad.name}' is not usable here: {detail}   (see `uv run harness doctor`)")
    if progress != "none":
        print(f"[run] adapter {ad.name} ({ad.profile.kind}) — {detail}; structured output {'native' if ad.supports_structured_output else 'emulated'}; "
              f"effort {'native' if ad.supports_effort and ad.profile.has_effort_knob else 'emulated'}; concurrency {concurrency or cfg.concurrency}", file=sys.stderr)
    return Runtime(ad, cfg, workdir, concurrency=concurrency, resume=resume, progress=progress)


def run_agents(workdir: Path | str, pipeline: str | None = None, *, depth: str = "standard", graphs: bool = False, recall: bool = True,
               adapter: str | None = None, concurrency: int | None = None, resume: bool = False, progress: str = "text") -> dict:
    """Run one pipeline's agents. Returns {"result": <pipeline result>, "run": <journal summary>}."""
    workdir = Path(workdir)
    name = pipelines.ALIASES.get(pipeline, pipeline) if pipeline else pipelines.detect(workdir)
    if name in ("graph", "recall"):
        from . import graph, recall
        mod = graph if name == "graph" else recall
        if not (workdir / f"{name}-index.json").exists():
            mod.write_index(workdir)
        rt = make_runtime(workdir, adapter=adapter, concurrency=concurrency, resume=resume, progress=progress)
        return pipelines.run(name, rt, {"workdir": str(workdir)})
    chunks = load_chunks(workdir)
    if not chunks:
        from .chunk import chunk
        chunk(workdir)
        chunks = load_chunks(workdir)
    rt = make_runtime(workdir, adapter=adapter, concurrency=concurrency, resume=resume, progress=progress)
    return pipelines.run(name, rt, {"workdir": str(workdir), "depth": depth, "graphs": graphs, "recall": recall, "chunks": chunks})


def add_blocks(workdir: Path, *, depth: str, graphs: bool, recall: bool, adapter: str | None, out: Path = Path("output")) -> bool:
    """After a standard/deep run: the recall deck and the concept map are added to the finished page through the same
    index -> one agent -> merge path /upgrade uses (one code path for both), never inside the pipeline. Quick mode's writer
    produces them inline, so nothing is added there."""
    from .upgrade import apply_run, plan_for
    if depth == "quick" or not (workdir / "page.json").exists():
        return True
    wanted = [f for f, on in (("recall", recall), ("graphs", graphs)) if on]
    missing = [f for f in plan_for(workdir)["missing"] if f in wanted]
    if not missing:
        return True
    print(f"[run] adding after assembly: {', '.join(missing)}")
    return apply_run(workdir, missing, adapter, out)


def run_cmd(workdir: Path | str, pipeline: str | None = None, *, merge: bool = False, out: Path = Path("output"), **kw) -> int:
    """`harness run`. For graph/recall, --merge also runs the deterministic merge + render + check afterwards."""
    workdir = Path(workdir)
    name = pipelines.ALIASES.get(pipeline, pipeline) if pipeline else pipelines.detect(workdir)
    result = run_agents(workdir, name, **kw)
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    res = result["result"]
    if name in ("graph", "recall"):
        if not res.get("ok"):
            return 1
        if merge:
            from . import graph, recall
            from .check import check
            from .render import render
            mod = graph if name == "graph" else recall
            if not mod.merge(workdir):
                return 1
            render(workdir, out)
            return 0 if check(workdir, out) else 1
        return 0
    ok = res.get("errors") == 0
    if ok:
        ok = add_blocks(workdir, depth=kw.get("depth", "standard"), graphs=kw.get("graphs", False), recall=kw.get("recall", True), adapter=kw.get("adapter"), out=out)
    return 0 if ok else 1


def study(pdf: str, doc_type: str | None = None, *, chapter: str | None = None, pages: str | None = None, slug: str | None = None,
          depth: str = "standard", graphs: bool = False, recall: bool = True, adapter: str | None = None, browser: bool = False,
          force: bool = False, resume: bool = False, concurrency: int | None = None, work: Path = Path("work"), out: Path = Path("output"),
          hide: str | list | None = None, inline: bool = False) -> int:
    """`hide` (the upload form's toggles / `--hide a,b`): `recall` and `graphs` are pipeline flags — the agent never runs;
    every other key is written to <workdir>/prefs.json before the run so the assembler's render already respects it.
    `inline` writes the single-file export (`harness export`) once the page exists. `pdf` may be any supported input."""
    from .check import check
    from .chunk import chunk
    from .ingest import ingest

    hidden = prefs.parse_keys(hide)                    # ValueError on an unknown key, before anything is ingested
    if "recall" in hidden:
        recall = False
    if "graphs" in hidden:
        graphs = False
    kind = doc_type or ("book" if (chapter or pages) else "paper")
    wd = Path(ingest(Path(pdf), kind, work, slug, force))
    print(f"[study] ingested -> {wd}")
    if kind == "book":
        if not (chapter or pages):
            print(f"[study] a book needs --chapter N|\"title\" or --pages a-b. List the chapters with: uv run harness slice {wd} --chapter x")
            return 2
        from .slice import slice_chapter
        wd = Path(slice_chapter(wd, chapter, pages))
        print(f"[study] chapter -> {wd}")
    if hide is not None:                               # an explicit choice (even "none") replaces whatever an earlier run left
        shown_hidden = [k for k in hidden if k in prefs.SHOWN_KEYS]
        prefs.write(wd, shown_hidden)
        print(f"[study] prefs -> {wd / prefs.FILE}: hide {', '.join(shown_hidden) or 'nothing'}")
    chunk(wd)
    outcome = run_agents(wd, kind, depth=depth, graphs=graphs, recall=recall, adapter=adapter, concurrency=concurrency, resume=resume)
    res, run = outcome["result"], outcome["run"]
    page = wd / "page.json"
    blocks_ok = add_blocks(wd, depth=depth, graphs=graphs, recall=recall, adapter=adapter, out=out) if page.exists() else True
    ok = (check(wd, out, browser=browser) if page.exists() else False) and blocks_ok
    exported = None
    if inline and page.exists():
        from .export import export
        exported = export(wd, out)

    print("\n== learner report ==")
    if page.exists():
        from .render import output_paths
        _, html = output_paths(json.loads(page.read_text(encoding="utf-8")), out)
        print(f"page:     {html}   (library: {out}/index.html)")
        if exported:
            print(f"export:   {exported}   (one self-contained file)")
    else:
        print(f"page:     NOT written — {res.get('open_flags')}")
    produced = {k: res.get(k) for k in ("depth", "chunks", "concepts", "sections", "exercises", "diagrams", "recall", "concept_graph") if k in res}
    print(f"produced: {json.dumps(produced, ensure_ascii=False)}")
    flagged = {k: res.get(k) for k in ("unverified_cards", "unverified_sections", "unconfirmed_history", "open_flags") if res.get(k)}
    print(f"flagged:  {json.dumps(flagged, ensure_ascii=False) if flagged else 'nothing'}")
    print(f"check:    {'clean' if ok else 'issues (see ' + str(wd / 'check.json') + ')'}; assembler reported errors={res.get('errors')} warnings={res.get('warnings')}")
    tok = sum(v["in"] + v["out"] for v in run["tokens"].values())
    print(f"agents:   {run['agents']} on {run['adapter']} ({', '.join(f'{k} {v}' for k, v in run['by_role'].items())}); {tok / 1000:.0f}k tokens; "
          f"cost {run['cost_usd'] if run['cost_usd'] is not None else 'n/a'}; {run['seconds']}s; failed: {run['failed'] or 'none'}; "
          f"emulated: effort {run['effort_emulated']}, structured {run['structured_emulated']}")
    print(f"journal:  {wd / 'run' / 'journal.jsonl'}   (--resume replays unchanged calls)")
    return 0 if ok else 1
