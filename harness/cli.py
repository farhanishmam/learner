"""uv run harness <command> ...

  ingest   <pdf> --type paper|book [--slug s] [--force]
  slice    <workdir> --chapter N|"title" | --pages a-b
  chunk    <workdir>            split source.md / section files into reading chunks -> chunks/, chunks.json
  diagrams <workdir>            execute `plot` diagrams, lint mermaid/svg
  render   <workdir> [--out output] [--hide a,b | --show a,b|all] [--inline]   page.json -> HTML (+ book index); --hide/--show
                                      flip which blocks the page shows (<workdir>/prefs.json) without re-running an agent;
                                      --inline also writes the single-file export
  export   <workdir> [--to file.html]  one self-contained HTML file (styles, scripts, fonts, figures embedded) -> output/export/
  check    <workdir> [--browser]      schema/html checks, optional headless render + screenshots
  graph    <workdir> [--index|--derive|--remove]   concept graph: merge parts/concept-graph.json into page.json (+ render + check),
                                      write the mapper's slim index, derive a bare graph from depends_on, or remove it
  recall   <workdir> [--index|--derive|--remove|--export anki|csv [--to f]]   active-recall deck: merge parts/recall.json into
                                      page.json (+ render + check), write the recaller's slim index, derive a deck from the
                                      glossary, remove it, or export it for Anki / as CSV (render writes both next to the page)
  upgrade  [workdir] [--derive] [--json] [--only f,f]   what existing pages are missing since the harness grew; --derive adds
                                      what Python can add alone (the /upgrade skill adds the rest with agents)
  assemble <workdir> [--no-render]    parts/*.json (+ run.json, crosscut.json) -> page.json, then recompute -> diagrams -> render -> check
  recompute <workdir> [--only id]     rerun worked_example_code / example_code and list numbers in the text the script never printed
  status   <workdir> [--json]         what a run left in parts/ and run/ — and whether `harness run --resume` can pick it up
  fixture  paper|book [--out output]  render the bundled fixture page (design iteration)
  assets   [--out output]             (re)copy shared assets to output/assets

  run      <workdir> [--pipeline paper|book|graph|recall] [--depth d] [--graphs] [--no-recall] [--adapter a] [--resume] [--merge]
                                      run a pipeline's agents on any harness (learner.toml picks the adapter; the portable
                                      replacement for the Claude Code Workflow call); graph/recall + --merge also merge+render+check
  study    <file> [--type paper|book] [--chapter N|--pages a-b] [--depth d] [--graphs] [--no-recall] [--hide a,b] [--adapter a] [--browser] [--inline]
                                      ingest -> chunk -> run -> check -> report, in one command (PDF, EPUB or Markdown)
  batch    <folder|files...> [--type paper|book] [--chapters all|N,M] [study options] [--parallel N] [--via study|claude] [--dry-run]
                                      every document in a folder through `harness study` (or `claude -p "/paper …"`), one
                                      after another; pages that already exist are skipped unless --force; a table at the end
  serve    [--port 8765] [--out output] [--no-open]   the library in a browser with an upload panel: pick a PDF, choose paper/book,
                                      depth and the blocks you want, watch the run, open the page (localhost only); on every
                                      page, highlight a term and ask about it — answered by the adapter learner.toml names;
                                      every question and answer is kept in data/ask/journal.jsonl (--data to move it)
  general  [--port 8766] [--no-open] [--adapter a] [--out output]  Learner General: the chat tutor for any topic (interview -> plan -> chunked lessons,
                                      knowledge map, diagrams, interactive visualizations, flashcards); /?demo=1 = scripted demo;
                                      sessions are kept in data/general/ (--data to move them), never in the work/ cache;
                                      Save → library writes a lesson's map + cheat sheet to <out>/topic/<id>/ (the library's Topics)
  projects [--port 8768] [--data data] [--no-open] [--allow-remote]  Learner Projects: a kanban board, one column per research project (venue, links,
                                      deadline, action items with owner and date, a timeline rail); /?demo=1 = sample board;
                                      the board is kept in data/projects/board.json (--data to move it), with daily backups
  emit     [--harness claude|codex|opencode|all] [--check]   generate .claude/agents, .codex/, .opencode/ from harness/agents/*.md
  doctor   [--json] [--smoke [--adapter a]]                   which harnesses are installed and which flags they really have
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="harness", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("ingest"); s.add_argument("pdf", help="a PDF, an e-book (EPUB, MOBI, FB2, XPS) or a Markdown / text file")
    s.add_argument("--type", choices=["paper", "book"], required=True)
    s.add_argument("--slug"); s.add_argument("--force", action="store_true"); s.add_argument("--work", default="work")

    s = sub.add_parser("slice"); s.add_argument("workdir"); s.add_argument("--chapter"); s.add_argument("--pages")

    s = sub.add_parser("chunk"); s.add_argument("workdir")

    s = sub.add_parser("diagrams"); s.add_argument("workdir")

    s = sub.add_parser("render"); s.add_argument("workdir"); s.add_argument("--out", default="output")
    s.add_argument("--hide", help="comma-separated blocks to hide on this page (see `harness serve`'s form, or harness/prefs.py)")
    s.add_argument("--show", help="comma-separated blocks to show again, or 'all'")
    s.add_argument("--inline", action="store_true", help="also write the single-file export (see `harness export`)")
    s.add_argument("--to", help="with --inline: where to write the export (default output/export/<name>.html)")

    s = sub.add_parser("export"); s.add_argument("workdir"); s.add_argument("--out", default="output")
    s.add_argument("--to", help="the file to write (default output/export/<slug>.html)")

    s = sub.add_parser("check"); s.add_argument("workdir"); s.add_argument("--out", default="output")
    s.add_argument("--browser", action="store_true"); s.add_argument("--no-screenshots", action="store_true")

    s = sub.add_parser("fixture"); s.add_argument("kind", choices=["paper", "book"]); s.add_argument("--out", default="output")
    s.add_argument("--browser", action="store_true")

    s = sub.add_parser("assets"); s.add_argument("--out", default="output")

    s = sub.add_parser("assemble"); s.add_argument("workdir"); s.add_argument("--out", default="output")
    s.add_argument("--no-render", action="store_true", help="only write page.json (skip recompute/diagrams/render/check)")

    s = sub.add_parser("recompute"); s.add_argument("workdir"); s.add_argument("--only", help="one concept / section id")

    s = sub.add_parser("status"); s.add_argument("workdir"); s.add_argument("--json", action="store_true")

    s = sub.add_parser("graph"); s.add_argument("workdir"); s.add_argument("--out", default="output")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--index", action="store_true", help="write <workdir>/graph-index.json for the mapper agent")
    g.add_argument("--derive", action="store_true", help="papers: build a bare graph from concepts[].depends_on")
    g.add_argument("--remove", action="store_true", help="drop concept_graph from page.json")
    s.add_argument("--no-render", action="store_true", help="only touch page.json")

    s = sub.add_parser("recall"); s.add_argument("workdir"); s.add_argument("--out", default="output")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--index", action="store_true", help="write <workdir>/recall-index.json for the recaller agent")
    g.add_argument("--derive", action="store_true", help="build a deck from the glossary / self-check questions")
    g.add_argument("--remove", action="store_true", help="drop recall from page.json")
    g.add_argument("--export", choices=["anki", "csv"], help="write the deck as a file Anki imports, or as CSV")
    s.add_argument("--to", help="with --export: the file to write (default: next to the rendered page)")
    s.add_argument("--no-render", action="store_true", help="only touch page.json")

    s = sub.add_parser("upgrade"); s.add_argument("workdir", nargs="?"); s.add_argument("--out", default="output")
    s.add_argument("--run", action="store_true", help="add every missing feature with agents via the portable runtime (index -> run -> merge)")
    s.add_argument("--adapter", help="with --run: which learner.toml profile runs the agents")
    s.add_argument("--work", default="work", help="where to look for pages when no workdir is given")
    s.add_argument("--only", help="comma-separated feature names (see the report for what exists)")
    s.add_argument("--derive", action="store_true", help="add every missing feature that has a mechanical fallback")
    s.add_argument("--json", action="store_true", help="print the plan as JSON (what the /upgrade skill reads)")

    s = sub.add_parser("run"); s.add_argument("workdir"); s.add_argument("--pipeline", choices=["paper", "book", "graph", "recall"])
    s.add_argument("--depth", choices=["quick", "standard", "deep"], default="standard"); s.add_argument("--graphs", action="store_true")
    s.add_argument("--no-recall", action="store_true"); s.add_argument("--adapter"); s.add_argument("--concurrency", type=int)
    s.add_argument("--resume", action="store_true", help="replay cached results for unchanged calls from <workdir>/run/")
    s.add_argument("--progress", choices=["text", "json", "none"], default="text"); s.add_argument("--merge", action="store_true")
    s.add_argument("--out", default="output")

    s = sub.add_parser("study"); s.add_argument("pdf"); s.add_argument("--type", choices=["paper", "book"]); s.add_argument("--chapter"); s.add_argument("--pages")
    s.add_argument("--slug"); s.add_argument("--depth", choices=["quick", "standard", "deep"], default="standard"); s.add_argument("--graphs", action="store_true")
    s.add_argument("--no-recall", action="store_true"); s.add_argument("--adapter"); s.add_argument("--browser", action="store_true")
    s.add_argument("--force", action="store_true"); s.add_argument("--resume", action="store_true"); s.add_argument("--concurrency", type=int)
    s.add_argument("--work", default="work"); s.add_argument("--out", default="output")
    s.add_argument("--hide", help="comma-separated blocks to leave out ('recall' / 'graphs' skip the agent; the rest are hidden at render time)")
    s.add_argument("--inline", action="store_true", help="also write the single-file export when the page is done")

    s = sub.add_parser("batch"); s.add_argument("paths", nargs="+", help="folders and/or files (PDF, EPUB, Markdown)")
    s.add_argument("--type", choices=["paper", "book"], help="default: the folder's name when it is paper/ or book/, else paper")
    s.add_argument("--chapters", help="books: 'all' (default) or a comma-separated list of chapter numbers / titles")
    s.add_argument("--depth", choices=["quick", "standard", "deep"], default="standard"); s.add_argument("--graphs", action="store_true")
    s.add_argument("--no-recall", action="store_true"); s.add_argument("--hide"); s.add_argument("--adapter"); s.add_argument("--browser", action="store_true")
    s.add_argument("--inline", action="store_true"); s.add_argument("--force", action="store_true", help="re-run documents whose page already exists")
    s.add_argument("--resume", action="store_true"); s.add_argument("--concurrency", type=int)
    s.add_argument("--parallel", type=int, default=1, help="documents at once (each run already fans out to `concurrency` agents)")
    s.add_argument("--via", choices=["study", "claude"], default="study", help="`harness study` per document (default) or the Claude Code skill: `claude -p \"/paper …\"`")
    s.add_argument("--dry-run", action="store_true", help="print the plan and the commands, run nothing")
    s.add_argument("--work", default="work"); s.add_argument("--out", default="output")

    s = sub.add_parser("serve"); s.add_argument("--host", default="127.0.0.1"); s.add_argument("--port", type=int, default=8765)
    s.add_argument("--out", default="output"); s.add_argument("--work", default="work"); s.add_argument("--no-open", action="store_true")
    s.add_argument("--data", default="data", help="kept data, not cache: the highlight-and-ask journal (default: data)")

    s = sub.add_parser("general"); s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=None, help="default: learner.toml [general] port (8766)")
    s.add_argument("--work", default="work"); s.add_argument("--no-open", action="store_true")
    s.add_argument("--data", default="data", help="where sessions are kept: <data>/general/ (default: data; never the work/ cache)")
    s.add_argument("--adapter", help="which learner.toml profile runs the tutor (mock = the scripted Bayes session, no model calls)")
    s.add_argument("--out", default="output", help="the Research library that Save → library writes topics into (default: output)")

    s = sub.add_parser("projects"); s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=None, help="default: learner.toml [projects] port (8768)")
    s.add_argument("--no-open", action="store_true")
    s.add_argument("--allow-remote", action="store_true", help="listen on a non-loopback --host (the board has no sign-in: anyone who can reach the port can edit it)")
    s.add_argument("--data", default="data", help="where the board is kept: <data>/projects/board.json (default: data)")

    s = sub.add_parser("emit"); s.add_argument("--harness", choices=["claude", "codex", "opencode", "all"], default="claude")
    s.add_argument("--check", action="store_true", help="fail if any generated file is out of date")

    s = sub.add_parser("doctor"); s.add_argument("--json", action="store_true"); s.add_argument("--smoke", action="store_true"); s.add_argument("--adapter")

    a = p.parse_args(argv)
    if a.cmd == "ingest":
        from .ingest import ingest
        wd = ingest(Path(a.pdf), a.type, Path(a.work), a.slug, a.force)
        print(wd)
    elif a.cmd == "slice":
        from .slice import slice_chapter
        print(slice_chapter(Path(a.workdir), a.chapter, a.pages))
    elif a.cmd == "chunk":
        from .chunk import chunk
        chunk(Path(a.workdir))
    elif a.cmd == "diagrams":
        from .diagrams import process
        ok = process(Path(a.workdir))
        return 0 if ok else 1
    elif a.cmd == "render":
        from .render import render
        if a.hide or a.show:
            from . import prefs
            hidden = prefs.update(Path(a.workdir), a.hide, a.show)
            print(f"[render] {Path(a.workdir) / prefs.FILE}: hide {', '.join(hidden) or 'nothing'}")
        print(render(Path(a.workdir), Path(a.out)))
        if a.inline:
            from .export import export
            print(export(Path(a.workdir), Path(a.out), Path(a.to) if a.to else None))
    elif a.cmd == "export":
        from .export import export
        print(export(Path(a.workdir), Path(a.out), Path(a.to) if a.to else None))
    elif a.cmd == "check":
        from .check import check
        return 0 if check(Path(a.workdir), Path(a.out), browser=a.browser, screenshots=not a.no_screenshots) else 1
    elif a.cmd == "fixture":
        from .render import render_fixture
        from .check import check
        from .recompute import recompute
        wd = render_fixture(a.kind, Path(a.out))
        recompute(wd)
        return 0 if check(wd, Path(a.out), browser=a.browser, screenshots=True) else 1
    elif a.cmd == "assets":
        from .render import sync_assets
        print(sync_assets(Path(a.out)))
    elif a.cmd == "assemble":
        from .assemble import assemble
        return 0 if assemble(Path(a.workdir), Path(a.out), render_after=not a.no_render) else 1
    elif a.cmd == "recompute":
        from .recompute import recompute
        rep = recompute(Path(a.workdir), a.only)
        return 0 if all(r.get("ok", True) for r in rep.values()) else 1
    elif a.cmd == "status":
        from .status import run
        return run(a.workdir, a.json)
    elif a.cmd in ("graph", "recall"):
        from . import graph, recall
        mod = graph if a.cmd == "graph" else recall
        wd = Path(a.workdir)
        if a.index:
            mod.write_index(wd)
            return 0
        if a.cmd == "recall" and a.export:
            return 0 if recall.export(wd, a.export, Path(a.to) if a.to else None, Path(a.out)) else 1
        ok = mod.derive(wd) if a.derive else mod.remove(wd) if a.remove else mod.merge(wd)
        if not ok:
            return 1
        if not a.no_render:
            from .render import render
            from .check import check
            render(wd, Path(a.out))
            return 0 if check(wd, Path(a.out)) else 1
    elif a.cmd == "upgrade":
        from .upgrade import run
        return run(a.workdir, [x.strip() for x in a.only.split(",")] if a.only else None,
                   a.derive, a.json, Path(a.out), Path(a.work), do_run=a.run, adapter=a.adapter)
    elif a.cmd == "run":
        from .study import run_cmd
        return run_cmd(Path(a.workdir), a.pipeline, merge=a.merge, out=Path(a.out), depth=a.depth, graphs=a.graphs, recall=not a.no_recall,
                       adapter=a.adapter, concurrency=a.concurrency, resume=a.resume, progress=a.progress)
    elif a.cmd == "study":
        from .study import study
        return study(a.pdf, a.type, chapter=a.chapter, pages=a.pages, slug=a.slug, depth=a.depth, graphs=a.graphs, recall=not a.no_recall,
                     adapter=a.adapter, browser=a.browser, force=a.force, resume=a.resume, concurrency=a.concurrency, work=Path(a.work), out=Path(a.out),
                     hide=a.hide, inline=a.inline)
    elif a.cmd == "batch":
        from .batch import run
        return run(a.paths, doc_type=a.type, chapters=a.chapters, depth=a.depth, graphs=a.graphs, recall=not a.no_recall, hide=a.hide,
                   adapter=a.adapter, browser=a.browser, inline=a.inline, force=a.force, resume=a.resume, concurrency=a.concurrency,
                   parallel=a.parallel, via=a.via, dry_run=a.dry_run, work=Path(a.work), out=Path(a.out))
    elif a.cmd == "serve":
        from .serve import serve
        return serve(host=a.host, port=a.port, out=Path(a.out), work=Path(a.work), open_browser=not a.no_open, data=Path(a.data))
    elif a.cmd == "general":
        from . import config as cfgmod
        from .general.server import serve as serve_general
        port = a.port if a.port is not None else int(cfgmod.load().general["port"])
        return serve_general(host=a.host, port=port, data=Path(a.data), work=Path(a.work), open_browser=not a.no_open, adapter_name=a.adapter,
                             out=Path(a.out))
    elif a.cmd == "projects":
        from . import config as cfgmod
        from .projects.server import serve as serve_projects
        port = a.port if a.port is not None else int(cfgmod.load().projects["port"])
        return serve_projects(host=a.host, port=port, data=Path(a.data), open_browser=not a.no_open, allow_remote=a.allow_remote)
    elif a.cmd == "emit":
        from .emit import run
        return run(a.harness, a.check)
    elif a.cmd == "doctor":
        from . import config
        from .doctor import print_report, report, smoke
        cfg = config.load()
        if a.smoke:
            return smoke(cfg, a.adapter)
        rep = report(cfg)
        if a.json:
            print(json.dumps(rep, indent=2))
        else:
            print_report(rep)
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
