"""The pipelines — ports of .claude/workflows/*.js onto harness/runtime.py. Same DAG, same batching, same tiers.

  paper   (paper-pipeline)   Notes -> Interpret -> Explain/Verify -> Diagram -> Research -> Assemble (crosscut + `harness assemble`)
  book    (book-pipeline)    Notes -> Orient -> Teach/Check -> Diagram -> Exercises -> Solve -> Assemble
  graph   (graph-pipeline)   one mapper           recall (recall-pipeline)   one recaller   — both run on the finished page (study / upgrade)
"""
from __future__ import annotations

import asyncio
from pathlib import Path

ALIASES = {"paper-pipeline": "paper", "book-pipeline": "book", "graph-pipeline": "graph", "recall-pipeline": "recall"}
NAMES = ("paper", "book", "graph", "recall")


def module(name: str):
    name = ALIASES.get(name, name)
    if name not in NAMES:
        raise KeyError(f"unknown pipeline '{name}' (one of: {', '.join(NAMES)})")
    from importlib import import_module
    return import_module(f".{name}", __name__)


async def run_async(name: str, rt, args: dict):
    return await module(name).run(rt, args)


def run(name: str, rt, args: dict):
    """Run a pipeline to completion and write the run summary. Returns {"result": ..., "run": ...}."""
    result = asyncio.run(run_async(name, rt, args))
    return rt.finish(result)


def detect(workdir: Path | str) -> str:
    """paper or book, from the workdir shape (work/paper/<slug> vs work/book/<slug>/chapters/chNN)."""
    return "book" if "/chapters/" in str(Path(workdir).as_posix()) + "/" else "paper"
