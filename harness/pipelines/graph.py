"""graph-pipeline: concept graph for an existing study page — one mapper agent writes parts/concept-graph.json
(nodes = ideas, edges = explained relationships); `harness graph <workdir>` merges + renders it.
In lockstep with .claude/workflows/graph-pipeline.js. Runs on a finished page (harness study / upgrade). args: { workdir, index?: <graph-index.json contents> }"""
from __future__ import annotations

from .common import FORMAT, FORMAT_GRAPH, js
from .schemas import S

META = {"name": "graph-pipeline", "phases": [{"title": "Map", "detail": "one mapper agent, working from the slim card/section index"}]}


def build_prompt(rt, workdir: str, index: dict | None) -> tuple[str, bool]:
    """The one prompt this pipeline sends (kept verbatim from the JS; tests compare it)."""
    is_book = (index.get("type") == "book_chapter") if index else ("/chapters/" in workdir)
    where = (f"Section blocks: {workdir}/parts/section-*.json (Glob), or the \"sections\" array of {workdir}/page.json if there is no parts/ directory."
             if is_book else
             f"Concept cards: {workdir}/parts/concept-*.json (Glob), or the \"concepts\" array of {workdir}/page.json if there is no parts/ directory.")
    index_line = (f"Index of cards/sections (ids, names, one-liners, a slice of each intuition, dependencies):\n{js(index)}" if index else
                  f"Index of cards/sections: Read {workdir}/graph-index.json (written by `uv run harness graph {workdir} --index`). If it does not exist, Glob the parts files and build your own index of ids, names and one-liners first.")
    prompt = f"""You are the mapper (see {rt.role_path('mapper')}) for a {'BOOK CHAPTER' if is_book else 'PAPER'} study page.
Workdir: {workdir}
- Read {FORMAT_GRAPH} first (and {FORMAT} for the markdown rules); its rules are binding.
- {where} Open a file only when the index below is not enough to justify an edge — never read the whole page.json.
{index_line}
Build the concept graph: one node per {'section (ref "section:<id>")' if is_book else 'concept card (ref "concept:<id>")'} plus at most 3-4 extra nodes (problem / prerequisite / result),
1-3 edges per node, each edge with a relation verb phrase, a kind, and a 2-4 sentence summary of HOW the two connect (with a source_anchor).
List every edge you could not confirm in the source under "unsure" ({{source, target, note}}) — it is shown on the page as a verification flag; say so in that edge's summary too.
Return the graph {rt.how_to_return} AND write the same JSON to {workdir}/parts/concept-graph.json (create parts/ if needed)."""
    return prompt, is_book


async def run(rt, args: dict) -> dict:
    workdir = args.get("workdir")
    if not workdir:
        raise ValueError("args.workdir is required (the directory holding page.json or parts/)")
    index = args.get("index") or None          # built inline by the calling pipeline; standalone runs leave it out and the agent reads the index file itself
    prompt, _is_book = build_prompt(rt, workdir, index)

    rt.phase("Map")
    graph = await rt.agent(prompt, role="mapper", schema=S("concept-graph"), label="concept-graph", phase="Map", effort="medium")
    if not graph:
        rt.log("mapper returned nothing")
        return {"ok": False, "parts_file": f"{workdir}/parts/concept-graph.json", "nodes": 0, "edges": 0, "agents": 1}
    unsure = graph.get("unsure") or []
    rt.log(f"concept graph: {len(graph['nodes'])} nodes, {len(graph['edges'])} edges{f', {len(unsure)} unconfirmed' if unsure else ''}")
    return {"ok": True, "parts_file": f"{workdir}/parts/concept-graph.json", "nodes": len(graph["nodes"]), "edges": len(graph["edges"]),
            "unsure": len(unsure), "agents": 1, "next": f"uv run harness graph {workdir}"}
