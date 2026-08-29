---
name: paper
description: Turn a paper PDF into a learning page — TL;DR at three levels, concept cards with fully worked examples, web-checked historical lineage, figures from the PDF plus generated diagrams, self-check questions. Use when the user runs /paper or asks to study, explain, or break down a paper PDF.
argument-hint: <paper.pdf> [--depth quick|standard|deep] [--slug name] [--graphs]
disable-model-invocation: true
allowed-tools: Bash(uv run *), Bash(ls *), Bash(open *), Read, Glob, Grep, Workflow
---
# /paper — paper PDF → study page

Arguments: `$ARGUMENTS`

## 1. Parse arguments
- First token = the PDF. A bare filename means `paper/<name>`; `ls paper/` if it does not exist and pick the
  closest match, or stop and say what is available.
- `--depth` default `standard` (`quick` = one agent, no verification; `deep` = 3-vote verification, deeper history research).
- `--slug` optional override for the output folder name.
- `--graphs` adds the **interactive concept map** (a pane near the top: nodes = the ideas, arrows = the relationships;
  click a node for what it is, an arrow for how the two connect). Costs one extra agent (the `mapper`).
  **If the page already exists** (`work/paper/<slug>/page.json` is present) and `--force` was not given, `--graphs`
  means *only add the map to the existing page* — go to step 3b instead of re-running the whole pipeline.

## 2. Ingest (deterministic)
```
uv run harness ingest "<pdf>" --type paper [--slug <slug>] [--force]
```
The last printed line is the workdir (`work/paper/<slug>`). Use `--force` only if the user asked to re-ingest.
Glance at `<workdir>/meta.json` (title, page count, figure count) and report them in one line.

Then split it into reading chunks so no agent has to hold the whole paper in context:
```
uv run harness chunk <workdir>
```
It prints one line per chunk (section, pages, size). Read `<workdir>/chunks.json` and keep its `chunks` array —
you pass it to the workflow.

## 3. Run the agents
Call the Workflow tool:
`Workflow({ name: "paper-pipeline", args: { workdir: "<workdir>", depth: "<depth>", chunks: <the chunks array from chunks.json>, graphs: <true if --graphs> } })`.
It runs in the background — wait for its completion notification before continuing. Do not re-run it if it is
still running. Phase 1 is always **Notes**: one small `noter` agent per chunk writes structured notes
(`<workdir>/notes/NN.json`); every later agent works from those notes and opens only the chunk files it needs.
In `quick` depth a single writer then builds the page from the notes; in `standard`/`deep` the reader builds a spine,
one explainer per concept writes cards, verifiers recompute, the historian web-checks lineage, and the assembler
writes `<workdir>/page.json` and runs `harness diagrams` → `render` → `check` itself.

With `graphs: true` the Diagram phase also runs the `graph-pipeline` sub-workflow (one `mapper` agent → `<workdir>/parts/concept-graph.json`)
and the assembler copies it into `page.concept_graph`; the renderer only shows the pane when that block exists.

## 3b. `--graphs` on a page that already exists (no full re-run)
```
uv run harness graph <workdir> --index        # writes <workdir>/graph-index.json (ids, names, one-liners, gists)
```
`Workflow({ name: "graph-pipeline", args: { workdir: "<workdir>" } })` — background; wait for it. (Do not read the index
yourself: the mapper reads `graph-index.json`.)
Then merge + render + check deterministically:
```
uv run harness graph <workdir>                # parts/concept-graph.json -> page.concept_graph, then render + check
```
If the workflow reports `ok: false` (the mapper wrote nothing), fall back to `uv run harness graph <workdir> --derive`
(a bare map from the cards' `depends_on`, clearly labelled as derived on the page) and say so in the report.
Continue with step 4.

## 4. Browser check (deterministic)
```
uv run harness check <workdir> --browser
```
This renders the page in headless Chromium: KaTeX/Mermaid errors and console errors become issues;
screenshots land in `<workdir>/check/`. Read `light-top.png` once to confirm the page looks right.

## 5. One repair round, if needed
If `check` reports errors (not warnings): spawn one `assembler` agent with the error list from
`<workdir>/check.json`, asking it to fix `page.json` and re-run diagrams → render → check. Then repeat step 4 once.
If errors remain, report them — do not loop further.

## 6. Report
Give the user, in this order:
1. Output path: `output/paper/<slug>/index.html` (and `open output/index.html` for the library).
2. What was produced: chunks read, number of concepts, figures placed, diagrams, self-check questions, depth; with `--graphs`
   the concept map's node / edge counts (from the workflow summary or `harness graph` output) and whether it was derived.
3. What was verified and what was flagged: unconfirmed lineage entries, open verifier issues, check warnings —
   verbatim from the workflow summary and `check.json`. Never describe a flagged page as fully verified.
4. Cost note: how many agents ran (from the workflow summary).
