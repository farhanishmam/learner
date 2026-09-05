---
name: upgrade
description: Bring study pages that already exist up to the current feature set — add the active-recall deck, the interactive concept map, or whatever else the harness has grown since the page was generated, without re-running the pipeline. Use when the user runs /upgrade or asks to add a new feature to pages they already made.
argument-hint: [<workdir>|--all] [--only recall,graphs] [--derive]
disable-model-invocation: true
allowed-tools: Bash(uv run *), Bash(ls *), Bash(open *), Read, Glob, Grep, Workflow
---
# /upgrade — add new features to pages that already exist

Arguments: `$ARGUMENTS`

A generated page is expensive: it holds verified worked examples, web-checked lineage and blind-solved exercises.
When the harness grows a new block (the active-recall deck, the concept map), those pages should gain it **without**
re-running the pipeline. That is this skill: one agent per missing block, then a deterministic merge. It is also the
path every full `/paper` and `/book` run takes for the deck and the map — they are added after assembly, never inside
the pipeline — so there is one code path for both.

## 1. Find out what is missing

```
uv run harness upgrade --json                 # every page under work/
uv run harness upgrade <workdir> --json       # one page
```

Each entry gives `workdir`, `type`, `title`, `missing` (feature names), and per feature the exact `index_cmd`,
`workflow` and `merge_cmd`. Trust that list — it is generated from the same registry the harness validates against,
so it never goes stale. Without `--json` the same thing prints as a readable report; use that when the user only
asked what is out of date.

Parse the arguments first:
- A workdir (e.g. `work/paper/attention-is-all-you-need`) limits it to that page; `--all` or nothing means every page.
- `--only recall,graphs` limits which features to add.
- `--derive` means: skip the agents, take the mechanical fallback (`uv run harness upgrade <workdir> --derive`).
  Cheap and instant, visibly worse, and labelled as derived on the page. Only when the user asks.

If nothing is missing, say so in one line and stop. Do not re-generate a block that is already there.

## 2. Add each missing feature

For every page, and every feature in its `missing` list, in this order:

```
<index_cmd>                                   # e.g. uv run harness recall <workdir> --index
```
then the workflow it names, one per feature (they are independent — launch them together and wait for all):
`Workflow({ name: "<workflow>", args: { workdir: "<workdir>" } })`
Both `recall-pipeline` and `graph-pipeline` run one agent that reads the index file itself, so do **not** read the
index into your own context.

They run in the background; wait for the completion notifications before continuing. Then merge each one:

```
<merge_cmd>                                   # uv run harness recall <workdir>  |  uv run harness graph <workdir>
```
The merge writes the block into `page.json`, re-renders the page and re-runs `check`.

If a workflow reports `ok: false` (the agent wrote nothing), fall back to
`uv run harness upgrade <workdir> --only <feature> --derive` where the plan says `can_derive`, and say in the report
that the block is the derived one. If it cannot be derived, report the failure — never hand-write the block yourself.

### Portable path
`uv run harness upgrade <workdir> --run [--adapter a]` does steps 1–2 (index → agent → merge → render → check) for every missing
feature on any harness; each plan entry also carries the equivalent `run_cmd`.

## 3. Browser check

```
uv run harness check <workdir> --browser
```
New blocks are interactive, so this matters: it catches a deck that does not mount and a map that does not lay out.
Look at `<workdir>/check/light-top.png` once. If `check` reports errors, spawn one `assembler` agent with the error
list from `<workdir>/check.json`, then repeat this step once. Do not loop further.

## 4. Report

1. Which pages were upgraded and with what (cards / nodes / edges), and their output paths.
2. Anything still missing and why (agent returned nothing, derived fallback used).
3. Warnings from `check.json`, verbatim. A derived block is always called out as derived.
4. How many agents ran (one per feature per page).
