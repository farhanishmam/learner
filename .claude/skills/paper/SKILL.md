---
name: paper
description: Turn a paper (PDF, EPUB or Markdown) into a learning page — TL;DR at three levels, concept cards with fully worked examples, web-checked historical lineage, figures from the source plus generated diagrams, self-check questions, an active-recall deck. Use when the user runs /paper or asks to study, explain, or break down a paper.
argument-hint: <paper.pdf|.epub|.md> [--depth quick|standard|deep] [--slug name] [--graphs] [--no-recall] [--inline] [--force]
disable-model-invocation: true
allowed-tools: Bash(uv run *), Bash(ls *), Bash(open *), Read, Glob, Grep, Workflow
---
# /paper — paper (PDF, EPUB or Markdown) → study page

Arguments: `$ARGUMENTS`

## 1. Parse arguments
- First token = the document: a PDF, an EPUB (or MOBI / FB2 / XPS) or a Markdown / text file. A bare filename means
  `paper/<name>`; `ls paper/` if it does not exist and pick the closest match, or stop and say what is available.
- `--inline` means: after the check, also write the page as one self-contained file (`uv run harness export <workdir>`)
  and report its path.
- `--depth` default `standard` (`quick` = one writer, no verification; `deep` = two verifier lenses per card with a
  tiebreaker when they split, deeper history research, a completeness critic).
- `--slug` optional override for the output folder name. `--force` re-ingests and ignores an earlier run's parts.
- `--no-recall` turns off the **active-recall deck** at the end of the page (on by default, one `recaller` agent).
- `--graphs` adds the **interactive concept map** (one `mapper` agent).
  **If the page already exists** (`work/paper/<slug>/page.json` is present) and `--force` was not given, the flags
  mean *only add the missing block(s)* — that is `/upgrade <workdir> [--only graphs,recall]`; do that instead of re-running.

## 2. Ingest (deterministic)
```
uv run harness ingest "<pdf>" --type paper [--slug <slug>] [--force]
uv run harness chunk <workdir>
```
The last line of `ingest` is the workdir (`work/paper/<slug>`). Glance at `<workdir>/meta.json` (title, page count,
figure count; for an EPUB or Markdown file `pages` says `reflowed` / `synthetic` — mention it, the page numbers are the
layout's, not an edition's) and report them in one line. Read `<workdir>/chunks.json` and keep its `chunks` array for
the workflow.

**Interrupted earlier?** If `<workdir>/parts/` already exists, run `uv run harness status <workdir>` and show the user
what is on disk. A Workflow run can only resume inside the Claude Code session that started it; if that session is
gone, the portable runtime is the way to reuse the finished calls:
`uv run harness run <workdir> --depth <depth> [--graphs] [--no-recall] --resume` (it replays every cached call from
`<workdir>/run/` and runs the rest — same agents, same prompts), then continue at step 4. Otherwise carry on with step 3.

## 3. Run the agents
`Workflow({ name: "paper-pipeline", args: { workdir: "<workdir>", depth: "<depth>", chunks: <the chunks array>, graphs: <true if --graphs>, recall: <false only if --no-recall> } })`
It runs in the background — wait for its completion notification; do not re-run it while it is running.
Phases: **Notes** (batched `noter`s) → **Interpret** (`reader` builds the spine) → **Explain** (one `explainer` per
concept, one retry if it returns nothing) → **Verify** (standard: one verifier; deep: fidelity + recompute lenses, a
tiebreaker only when they split) → **Diagram** (one `diagrammer` per 4 cards, as soon as those cards are verified) →
**Research** (historian, walkthrough, results, alongside) → **Assemble**: the `assembler` writes only the cross-cutting
content (`parts/crosscut.json`) and the run's facts (`parts/run.json`), then `uv run harness assemble <workdir>`
stitches every parts file into `page.json` deterministically, reruns each card's `worked_example_code`, executes
diagrams, renders and checks. In `quick` depth a single writer builds the page from the notes.
The summary it returns includes `output_tokens` per phase and `missing` (concepts no card was written for; they are
flagged on the page).

## 3b. Add the deck and the map (standard / deep)
The pipeline does not write these; they are added to the finished page through the same path `/upgrade` uses, one agent each:
```
uv run harness upgrade <workdir> --json
```
For `recall` (unless `--no-recall`) and `graphs` (only with `--graphs`) that the plan lists under `missing`, run the
`index_cmd`, then `Workflow({ name: "<workflow>", args: { workdir: "<workdir>" } })` (launch both together; the agent
reads the index file itself — do not read it), wait, then the `merge_cmd` (merge → render → check). If a workflow
reports `ok: false`, fall back to `uv run harness upgrade <workdir> --only <feature> --derive` where the plan says
`can_derive`, and say so in the report.

## 4. Browser check (deterministic)
```
uv run harness check <workdir> --browser
```
KaTeX/Mermaid errors and console errors become issues; screenshots land in `<workdir>/check/`. Read `light-top.png`
once to confirm the page looks right.

## 5. One repair round, if needed
If `check` reports errors (not warnings): spawn one `assembler` agent with the error list from `<workdir>/check.json`.
It edits the **parts file at fault** and re-runs `uv run harness assemble <workdir>` (never `page.json` directly —
assemble overwrites it; for a quick-mode page with no `parts/` it edits `page.json` and runs diagrams → render → check).
Then repeat step 4 once. If errors remain, report them — do not loop further.

## 6. Report
With `--inline`, first run `uv run harness export <workdir>` (one self-contained HTML file under `output/export/`).
Give the user, in this order:
1. Output path: `output/paper/<slug>/index.html` (and `open output/index.html` for the library); the export's path
   when `--inline` was given. The deck's Anki / CSV files sit beside the page (`recall-anki.txt`, `recall.csv`).
2. What was produced: chunks read, concepts (and any `missing`), figures placed, diagrams, self-check questions,
   recall cards, depth; with `--graphs` the concept map's node / edge counts and whether it was derived.
3. What was verified and what was flagged: unconfirmed lineage entries, open verifier issues, cards whose
   `worked_example_code` did not reproduce a number, `check` warnings (including "card is long") — verbatim from the
   workflow summary and `check.json`. Never describe a flagged page as fully verified.
4. Cost: how many agents ran and the `output_tokens` the workflow reported.
