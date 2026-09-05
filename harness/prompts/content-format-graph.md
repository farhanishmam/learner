# Content format — the concept graph

Read with `content-format.md` (the core rules). This file is for the mapper (and the quick-mode writer).
## Concept graph (`concept_graph`, opt-in via `--graphs`)

An interactive map of the ideas: nodes are things a learner must own, edges are the relationships between them.
The page renders it as a pane — click a node and its `summary` appears; click an arrow and the edge's `summary`
appears. **The edge summaries are the point**: they are the only place on the page that says *how* two ideas connect.
Written by the `mapper` agent into `parts/concept-graph.json`; `harness graph <workdir>` merges it.

```json
"concept_graph": {
  "summary": "md — the graph read aloud in 3-5 sentences: 'Start at X; it motivates Y, which needs Z …'",
  "nodes": [
    {"id": "scaled-dot-product-attention", "label": "Scaled dot-product attention", "kind": "mechanism",
     "summary": "md — 1-3 sentences: what it IS and why it is on the map (not a copy of the one-liner)",
     "ref": "concept:scaled-dot-product-attention", "source_anchor": "p.4 · §3.2.1"}
  ],
  "edges": [
    {"source": "scaled-dot-product-attention", "target": "positional-encoding", "relation": "needs", "kind": "depends-on",
     "summary": "md — 2-4 sentences: HOW they connect — what flows from one to the other, what breaks if the link is cut, where the source makes the link",
     "source_anchor": "p.6 · §3.5"}
  ]
}
```

Rules
- `id`: kebab-case, unique. `label`: 2–5 words as it should appear in the box. `relation`: a verb phrase read as
  *"source relation target"* (`motivates`, `is one head of`, `is computed by`), ≤ 4 words.
- Node `kind` (colour + legend): `concept` (default), `mechanism` (a procedure / operation / algorithm), `theorem`
  (a proved statement), `result` (an empirical or final outcome), `problem` (what is being solved), `prerequisite`
  (assumed background). Edge `kind` (arrow style + layout direction): `depends-on`, `uses`, `part-of`, `produces`,
  `motivates`, `generalizes`, `proves`, `example-of`, `contrasts-with` / `equivalent-to` (drawn undirected, dashed), `other`.
- `ref` links the node to where it is explained: `concept:<id>` / `section:<id>` (every concept card / section gets
  exactly one node with its ref), or `overview`, `walkthrough`, `results`, `lineage`, `exercises`, `summary`; `null`
  for ideas with no home on the page. Add at most 3–4 nodes beyond the cards/sections: the problem, a prerequisite
  the cards keep leaning on, a headline result.
- 6–15 nodes, 1–3 edges per node, connected, no self-loops or duplicate pairs. Do not invent a relationship the
  cards do not support; if the source never spells a link out, say so in the edge summary **and** list the edge under
  `"unsure": [{"source", "target", "note"}]` — the merge step turns those into `info` flags in `page.verification`.
