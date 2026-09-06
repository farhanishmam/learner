---
name: book
description: Turn one chapter of a book (PDF, EPUB or Markdown) into a learning page — every subsection explained with a structural analogy, worked examples, pitfalls and quick checks, plus a ★/★★/★★★ exercise set with hidden hints and independently verified solutions, and an active-recall deck. Use when the user runs /book or asks to study a chapter of a textbook.
argument-hint: <book.pdf|.epub|.md> --chapter N|"title" | --pages a-b [--depth quick|standard|deep] [--graphs] [--no-recall] [--inline] [--force]
disable-model-invocation: true
allowed-tools: Bash(uv run *), Bash(ls *), Bash(open *), Read, Glob, Grep, Workflow
---
# /book — one chapter of a book (PDF, EPUB or Markdown) → study page

Arguments: `$ARGUMENTS`

## 1. Parse arguments
- First token = the book: a PDF, an EPUB (or MOBI / FB2 / XPS) or a Markdown / text file whose headings are the chapters.
  A bare filename means `book/<name>`; `ls book/` to resolve, or stop and list what exists.
- `--inline` means: after the check, also `uv run harness export <workdir>` (one self-contained file) and report its path.
- `--chapter N` (chapter number), `--chapter "title"` (substring match), or `--pages a-b` (manual range).
  If none is given, run the ingest step, then `uv run harness slice <bookdir> --chapter x` to print the available
  chapters and ask the user which one.
- `--depth` default `standard` (`deep` = two verifier lenses per section with a tiebreaker, two blind solvers per
  exercise with a third only where the comparer cannot tell, a completeness critic).
- `--no-recall` turns off the **active-recall deck** (on by default, one `recaller` agent). `--graphs` adds the
  **interactive concept map** (one `mapper`). **If the chapter page already exists** (`<workdir>/page.json`) and
  `--force` was not given, the flags mean *only add the missing block(s)*: `/upgrade <workdir>`.

## 2. Ingest + slice (deterministic)
```
uv run harness ingest "<pdf>" --type book            # last line = bookdir (work/book/<slug>); cached after the first run
uv run harness slice <bookdir> --chapter N           # last line = workdir (work/book/<slug>/chapters/chNN)
uv run harness chunk <workdir>
```
Report the chapter title, page range, number of sections and figures from the slice output. If the book has no
bookmarks, `slice` will say so — fall back to `--pages`. For an EPUB or Markdown book the page numbers are the layout's
/ synthetic (`meta.json` → `pages`); say so once. Read `<workdir>/chunks.json` and keep its `chunks` array.

**Interrupted earlier?** If `<workdir>/parts/` exists, run `uv run harness status <workdir>` and show what is on disk.
A Workflow run resumes only inside the session that started it; otherwise
`uv run harness run <workdir> --depth <depth> [--graphs] [--no-recall] --resume` replays every cached call from
`<workdir>/run/` and runs the rest, then continue at step 4.

## 3. Run the agents
`Workflow({ name: "book-pipeline", args: { workdir: "<workdir>", depth: "<depth>", chunks: <the chunks array>, graphs: <true if --graphs>, recall: <false only if --no-recall> } })`
— background; wait for the completion notification. Phases: **Notes** → **Orient** (`reader`) → **Teach** (one `tutor`
per section, one retry) → **Check** (standard: one verifier; deep: fidelity+coverage and recompute lenses, tiebreaker on a
split) → **Diagram** (per 4 sections, as soon as they are checked) → **Exercises** (`exercise-writer`) → **Solve**
(blind `solver` per exercise, one batched comparer per round; disagreements are revised and re-solved) → **Assemble**:
the `assembler` writes `parts/crosscut.json` + `parts/run.json`, then `uv run harness assemble <workdir>` stitches
`page.json` from the parts, reruns every `example_code`, executes diagrams, renders and checks. `quick` = one writer.

## 3b. Add the deck and the map (standard / deep)
Same as `/upgrade`: `uv run harness upgrade <workdir> --json`, then for `recall` (unless `--no-recall`) and `graphs`
(with `--graphs`) listed under `missing`: `index_cmd` → `Workflow({ name: "<workflow>", args: { workdir } })` (both
together; do not read the index yourself) → `merge_cmd`. On `ok: false`, use `--derive` where `can_derive` and say so.

## 4. Browser check
```
uv run harness check <workdir> --browser
```
Read `<workdir>/check/light-top.png` once to confirm the page looks right.

## 5. One repair round, if needed
If `check` reports errors, spawn one `assembler` agent with the error list from `<workdir>/check.json`: it fixes the
parts file at fault and re-runs `uv run harness assemble <workdir>` (a quick-mode page has no `parts/`: it edits
`page.json` and runs diagrams → render → check). Repeat step 4 once. Report anything that still fails.

## 6. Report
1. Output path: `output/book/<slug>/chNN-<title>.html`; the book index is `output/book/<slug>/index.html`
   (prev/next links update automatically when more chapters are processed).
2. What was produced: chunks read, sections covered / expected (and `missing`), exercises by difficulty, how many from
   the book, diagrams, figures, recall cards; with `--graphs` the map's node / edge counts.
3. Verification: exercises the blind solver confirmed vs. disagreed, coverage gaps, open fidelity issues, examples
   whose `example_code` did not reproduce a number, `check` warnings — verbatim from the summary and `check.json`.
4. Cost: how many agents ran and the `output_tokens` the workflow reported.
