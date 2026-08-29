---
name: book
description: Turn one chapter of a book PDF into a learning page — every subsection explained with a structural analogy, worked examples, pitfalls and quick checks, plus a ★/★★/★★★ exercise set with hidden hints and independently verified solutions. Use when the user runs /book or asks to study a chapter of a textbook PDF.
argument-hint: <book.pdf> --chapter N|"title" | --pages a-b [--depth quick|standard|deep] [--graphs]
disable-model-invocation: true
allowed-tools: Bash(uv run *), Bash(ls *), Bash(open *), Read, Glob, Grep, Workflow
---
# /book — one chapter of a book PDF → study page

Arguments: `$ARGUMENTS`

## 1. Parse arguments
- First token = the PDF. A bare filename means `book/<name>`; `ls book/` to resolve, or stop and list what exists.
- `--chapter N` (chapter number), `--chapter "title"` (substring match), or `--pages a-b` (manual range).
  If none is given, run the ingest step, then `uv run harness slice <bookdir> --chapter x` to print the available
  chapters and ask the user which one.
- `--depth` default `standard`.
- `--graphs` adds the **interactive concept map** (nodes = the chapter's ideas, arrows = explained relationships; click either).
  One extra agent (the `mapper`). **If the chapter page already exists** (`<workdir>/page.json` present), `--graphs`
  means *only add the map* — use step 3b instead of re-running the pipeline.

## 2. Ingest + slice (deterministic)
```
uv run harness ingest "<pdf>" --type book            # last line = bookdir (work/book/<slug>); cached after the first run
uv run harness slice <bookdir> --chapter N           # last line = workdir (work/book/<slug>/chapters/chNN)
```
Report the chapter title, page range, number of sections and figures from the slice output.
If the book has no bookmarks, `slice` will say so — fall back to `--pages`.

Then split the chapter into reading chunks (one per section, long sections split further):
```
uv run harness chunk <workdir>
```
Read `<workdir>/chunks.json` and keep its `chunks` array — you pass it to the workflow.

## 3. Run the agents
`Workflow({ name: "book-pipeline", args: { workdir: "<workdir>", depth: "<depth>", chunks: <the chunks array from chunks.json>, graphs: <true if --graphs> } })`
— background; wait for the completion notification. Phase 1 is always **Notes**: one `noter` per chunk writes
structured notes; the reader orients from them, each tutor reads only its own section's chunks, the exercise-writer
works from the section blocks, blind solvers verify solutions, and the assembler writes `<workdir>/page.json` and
runs diagrams → render → check itself. In `quick` depth a single writer builds the page from the notes.

With `graphs: true` the Diagram phase also runs the `graph-pipeline` sub-workflow (one `mapper` → `<workdir>/parts/concept-graph.json`)
and the assembler copies it into `page.concept_graph`.

## 3b. `--graphs` on a chapter page that already exists
```
uv run harness graph <workdir> --index        # writes <workdir>/graph-index.json
```
Then `Workflow({ name: "graph-pipeline", args: { workdir: "<workdir>" } })` (background; wait — the mapper reads the index itself),
then `uv run harness graph <workdir>` (merge → render → check). If the workflow reports `ok: false`, report that the
map could not be built (there is no mechanical fallback for chapters). Continue with step 4.

## 4. Browser check
```
uv run harness check <workdir> --browser
```
Read `<workdir>/check/light-top.png` once to confirm the page looks right.

## 5. One repair round, if needed
If `check` reports errors, spawn one `assembler` agent with the error list from `<workdir>/check.json` to fix
`page.json` and re-run diagrams → render → check; then repeat step 4 once. Report anything that still fails.

## 6. Report
1. Output path: `output/book/<slug>/chNN-<title>.html`; the book index is `output/book/<slug>/index.html`
   (prev/next links update automatically when more chapters are processed).
2. What was produced: chunks read, sections covered / expected, exercises by difficulty, how many from the book, diagrams, figures;
   with `--graphs` the concept map's node / edge counts.
3. Verification: exercises whose solutions the blind solver confirmed vs. disagreed, coverage gaps, open fidelity
   issues — verbatim from the workflow summary and `check.json`.
4. How many agents ran.
