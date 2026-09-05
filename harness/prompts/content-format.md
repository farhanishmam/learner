# Content format — read this before writing any part of a study page

Agents write **JSON with Markdown inside strings**. The renderer (`harness render`) turns it into HTML.
You never write HTML. Schemas: `harness/schema/paper.schema.json`, `harness/schema/book.schema.json`.

This file is the core every agent needs. The block-specific rules live next to it and are read only by the roles
that produce that block (the prompt names them): `content-format-figures.md` (placing the document's own figures),
`content-format-diagrams.md` (drawing mermaid / svg / plot diagrams), `content-format-lineage.md` (lineage entries),
`content-format-graph.md` (the concept map), `content-format-recall.md` (the active-recall deck).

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

**Hand over the script.** Put the Python you ran in `worked_example_code` (concept cards) / `example_code` (section
blocks): a standalone script (import what you use) that **prints every number that appears in the text**, at the
precision you show. `harness recompute` reruns it and flags any number in the prose it did not print, so the
mechanical half of verification is free and repeatable. No file or network I/O; keep it under a few seconds.

**Length budget.** A concept card (intuition + formal + worked example) should read in 4–8 minutes: aim for
≤ 1,200 words; `harness check` warns above 1,600. A section block (core idea + analogy + breakdown + formal +
examples) aims for ≤ 2,000 words and warns above 2,600. Every downstream agent re-reads what you write, so cut
anything that does not help a learner *do* the thing.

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

## Voice

Direct, concrete, second person where natural. No throat-clearing ("In this section we will…"). Define a term the
first time it is used. Prefer one precise sentence over three vague ones. Analogies must map *structure*
(what corresponds to what), not just sound friendly.
