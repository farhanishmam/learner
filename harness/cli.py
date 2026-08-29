"""uv run harness <command> ...

  ingest   <pdf> --type paper|book [--slug s] [--force]
  slice    <workdir> --chapter N|"title" | --pages a-b
  chunk    <workdir>            split source.md / section files into reading chunks -> chunks/, chunks.json
  diagrams <workdir>            execute `plot` diagrams, lint mermaid/svg
  render   <workdir> [--out output]   page.json -> HTML (+ book index)
  check    <workdir> [--browser]      schema/html checks, optional headless render + screenshots
  graph    <workdir> [--index|--derive|--remove]   concept graph: merge parts/concept-graph.json into page.json (+ render + check),
                                      write the mapper's slim index, derive a bare graph from depends_on, or remove it
  fixture  paper|book [--out output]  render the bundled fixture page (design iteration)
  assets   [--out output]             (re)copy shared assets to output/assets
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="harness", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("ingest"); s.add_argument("pdf"); s.add_argument("--type", choices=["paper", "book"], required=True)
    s.add_argument("--slug"); s.add_argument("--force", action="store_true"); s.add_argument("--work", default="work")

    s = sub.add_parser("slice"); s.add_argument("workdir"); s.add_argument("--chapter"); s.add_argument("--pages")

    s = sub.add_parser("chunk"); s.add_argument("workdir")

    s = sub.add_parser("diagrams"); s.add_argument("workdir")

    s = sub.add_parser("render"); s.add_argument("workdir"); s.add_argument("--out", default="output")

    s = sub.add_parser("check"); s.add_argument("workdir"); s.add_argument("--out", default="output")
    s.add_argument("--browser", action="store_true"); s.add_argument("--no-screenshots", action="store_true")

    s = sub.add_parser("fixture"); s.add_argument("kind", choices=["paper", "book"]); s.add_argument("--out", default="output")
    s.add_argument("--browser", action="store_true")

    s = sub.add_parser("assets"); s.add_argument("--out", default="output")

    s = sub.add_parser("graph"); s.add_argument("workdir"); s.add_argument("--out", default="output")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--index", action="store_true", help="write <workdir>/graph-index.json for the mapper agent")
    g.add_argument("--derive", action="store_true", help="papers: build a bare graph from concepts[].depends_on")
    g.add_argument("--remove", action="store_true", help="drop concept_graph from page.json")
    s.add_argument("--no-render", action="store_true", help="only touch page.json")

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
        print(render(Path(a.workdir), Path(a.out)))
    elif a.cmd == "check":
        from .check import check
        return 0 if check(Path(a.workdir), Path(a.out), browser=a.browser, screenshots=not a.no_screenshots) else 1
    elif a.cmd == "fixture":
        from .render import render_fixture
        from .check import check
        wd = render_fixture(a.kind, Path(a.out))
        return 0 if check(wd, Path(a.out), browser=a.browser, screenshots=True) else 1
    elif a.cmd == "assets":
        from .render import sync_assets
        print(sync_assets(Path(a.out)))
    elif a.cmd == "graph":
        from . import graph
        wd = Path(a.workdir)
        if a.index:
            graph.write_index(wd)
            return 0
        ok = graph.derive(wd) if a.derive else graph.remove(wd) if a.remove else graph.merge(wd)
        if not ok:
            return 1
        if not a.no_render:
            from .render import render
            from .check import check
            render(wd, Path(a.out))
            return 0 if check(wd, Path(a.out)) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
