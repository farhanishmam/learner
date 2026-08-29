# Content format — read this before writing any part of a study page

Agents write **JSON with Markdown inside strings**. The renderer (`harness render`) turns it into HTML.
You never write HTML. Schemas: `harness/schema/paper.schema.json`, `harness/schema/book.schema.json`.

## Markdown that the renderer understands

- Inline math `$\alpha$`, display math on its own lines:
  ```
  $$
  \mathrm{softmax}(z)_i = \frac{e^{z_i}}{\sum_j e^{z_j}}
  $$
  ```
  `\begin{aligned}…\end{aligned}` inside `$$` works; bare `\begin{align}` also works. KaTeX renders it — stick to
  standard LaTeX (`\mathbf`, `\mathbb`, `\operatorname`, `\begin{pmatrix}`); no `\usepackage`, no TikZ.
- Code fences with a language: ```python, ```pseudo, ```bash. Annotate tensor shapes in comments.
- Tables (GitHub style), bold/italics, lists, blockquotes, footnotes `[^1]`.
- **Callouts** — fenced containers, optional title after the name:
  ```
  :::intuition
  :::analogy
  :::example Title
  :::pitfall
  :::history
  :::definition Matrix product
  :::theorem Solution sets
  :::lemma  :::corollary  :::proposition
  :::proof            ← rendered collapsed, reader expands it
  :::why              ← "why this proof / trick works"
  :::note
  :::hidden Show the trap   ← collapsible, hidden until clicked
  ```
  Close every block with `:::` on its own line. Do not nest callouts.
- Escape rules: this is JSON, so every backslash in LaTeX is `\\` in the JSON string (`"$\\alpha$"`). When you use
  a StructuredOutput tool you write normal JSON — just be consistent.

## Domain flavours (`meta.domain`)

| | `math` | `ai` |
|---|---|---|
| formal blocks | `:::definition` / `:::theorem` / `:::proof` (+ `:::why` explaining the proof strategy), counterexamples | pseudocode **and** a runnable NumPy/PyTorch snippet with shapes in comments |
| worked examples | concrete objects (an actual 3×3 matrix, an actual ε), every algebraic step shown | tiny real tensors (3 tokens, d=4), every intermediate value printed |
| quick checks | "does it still hold if we drop hypothesis X?" | "what shape comes out? what changes if we swap the order?" |
| exercises | compute / prove / find a counterexample | derive / implement / predict-then-run |

`mixed` = use whichever fits each section.

## Worked examples — the non-negotiable rule

A worked example uses **specific numbers or objects** and shows **every intermediate step**, ending in a checkable
result. "Consider a matrix A…" is not a worked example; "Let A = [[1,2],[3,4]]… so AB = [[2,1],[4,3]]" is.
If you can compute it, compute it (you have Bash + Python: run the numbers, then paste them).

## Source anchors

`"source_anchor": "p.4 · §3.2.1 · eq. 1"` — page numbers are the physical PDF pages shown as `[[page N]]` in
`source.md`. For books use `"pp. 25–28"`.

## Reading the source — piece by piece

The document is pre-split into **chunks** (`chunks.json` → `chunks/NN-<title>.md`, each a section or a few pages
with a header line giving its page range and figure ids). A **noter** agent writes structured notes per chunk into
`notes/NN.json`. Downstream agents work from the notes and open only the chunk files they are pointed at
(`where_to_read`). Nobody reads the whole document in one context.

`source.md` / `chapter.md` (the full extracted text) still exists for `Grep`. Conventions in the text: headings from
bookmarks, `[[page N]]` markers, `[[figure figN p.N: caption]]` markers where figures sit, `> [margin]` for margin
notes. **Equations are lossy in extracted text.** When an exact formula matters, `Read` the PDF itself with the `pages`
parameter (path in `meta.json` → `source_file`). Cropped figures are PNGs in `figures/` — `Read` them to see what they show.

## Figures from the document

Reference by id from `figures.json`. In `page.figures[]` set `placement` and write `why_it_matters`
(one or two sentences: what to look at). Placement keys:

- paper: `overview`, `lineage`, `concept:<concept-id>`, `walkthrough`, `walkthrough:<step number>`, `results`
  (`concept-map` is legacy: a Mermaid map placed there is hidden whenever the page has a `concept_graph`)
- book: `overview`, `section:<section-id>`, `exercises`, `summary`
- `none` = deliberately omit (e.g. a logo). Unplaced figures still appear at the end of the page.

## Generated diagrams

Only where a picture beats a paragraph. Each diagram: `{id, kind, title, caption, source, placement}`.
The caption says *what to look at*, not what the diagram is.

**`mermaid`** — processes, dependency graphs, state machines, sequences, timelines, mind maps.
First line is the diagram type (`flowchart LR`, `sequenceDiagram`, `timeline`, `mindmap`, `stateDiagram-v2`, `graph TD`).
No `%%{init}` directives (theme is set by the page). Quote labels with special characters: `A["scores = QKᵀ/√dₖ"]`.
Keep node text short; ≤ 12 nodes.

**`svg`** — spatial things: tensor shapes, matrices with highlighted cells, number lines, geometric figures.
Rules: root `<svg viewBox="0 0 W H" xmlns="http://www.w3.org/2000/svg">` with W ≤ 800, H ≤ 500; use only these
classes for colour so dark mode works — `d-node` (box fill), `d-accent` (highlighted box), `d-edge` (lines/arrows),
`d-muted`, `d-text` (13px labels), `d-label` (11px annotations). No inline `fill="#…"`/`stroke="#…"`, no `<script>`,
no external refs. Keep every text element inside the viewBox with a 10px margin; text-anchor="middle" for centred labels.
Wrap all content in `<g class="d-text">` so text inherits the theme colour.

**`plot`** — quantitative: function curves, distributions, loss surfaces, attention heatmaps.
Python; `np` and `plt` are pre-imported and the style is preset. Create the figure with `fig, ax = plt.subplots(...)`
(figsize ≤ (8.5, 4)); do **not** call `plt.show()` or `savefig` — the harness saves it. No file or network I/O.
Font sizes ≥ 9. Label axes. Prefer 1–3 series; use linestyles, not only colour.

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

## Lineage entries (papers)

Every entry: `year, title, authors, what_it_did, relation, confidence (high|med|low), source`.
`source` is `"ref [N]"` when the paper cites it, a URL when you confirmed it on the web, `"unconfirmed"` otherwise.
Never invent a citation. `unconfirmed` entries are shown with a "verify" badge — that is fine; a fake URL is not.

## Voice

Direct, concrete, second person where natural. No throat-clearing ("In this section we will…"). Define a term the
first time it is used. Prefer one precise sentence over three vague ones. Analogies must map *structure*
(what corresponds to what), not just sound friendly.
