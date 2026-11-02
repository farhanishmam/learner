# Content format — generated diagrams

Read with `content-format.md` (the core rules). This file is for the diagrammer, the walkthrough author and the assembler (the lineage timeline).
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
Font sizes ≥ 9. Label axes. Prefer 1–3 series; use linestyles, not only colour — the page draws every plot in
ink and greys (the preset cycle already alternates line styles), so a series named only by its colour is lost.
