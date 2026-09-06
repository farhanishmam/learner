# harness/pipelines/ — the orchestration

Four pipelines on `../runtime.py`, one per front door: `paper.py`, `book.py`, and the two single-agent add-ons
`graph.py` (the concept map) and `recall.py` (the deck), which run *after* assembly on a page that already exists. That
is the same index → agent → merge path `/upgrade` uses. `.claude/workflows/*.js` are the original Claude Code versions,
frozen as the parity oracle: `tests/test_parity.py` pins the call graph against them and `tests/test_prompt_parity.py`
compares every prompt byte for byte. Change a prompt or the DAG in both places.

## Phases

**Paper.** Notes (one `noter` per batch of chunks) → Interpret (`reader` builds the spine) → Explain (one `explainer`
per concept plus the walkthrough, one `verifier` per card, revision and recheck; the `historian` researches lineage in
parallel) → Diagram (one `diagrammer` per four verified cards, launched as soon as those four are done) → Assemble
(the `assembler` writes the cross-cutting content and runs `harness assemble`). Then Recall and, with `--graphs`, Map.

**Book.** Notes → Orient (the spine of the chapter) → Teach (one `tutor` per subsection, verifiers for fidelity and
coverage) → Diagram → Exercises (the `exercise-writer`) → Solve (one blind `solver` per exercise, one comparer per
round) → Assemble → Recall (→ Map).

**Depth** changes the width, never the shape:

| depth | paper | book chapter | what changes |
|---|---|---|---|
| `quick` | 3 | 5 | noters + one writer, no verification |
| `standard` | 26 | 41 | one verifier per card, one blind solver per exercise, web-checked lineage |
| `deep` | 35 | 58 | two verifier lenses per card (fidelity, recompute) and a tiebreaker only when they split; two blind solvers per exercise and a third only where the comparer says `unclear`; the completeness critic |

Measured by dry run on a paper with 8 concepts and a chapter with 9 sections and 8 exercises, including the `recaller`;
`--graphs` adds one, `--no-recall` removes one.

## Cost design

Mechanical work is batched and tiered: noters take ~26k characters each on the `fast` tier, one diagrammer per four
cards on `mid`, one comparer per solving round on `mid`, the post-revision recheck on `mid`. The 1:1 quality agents
(explainer per concept, tutor per subsection, verifier per card, blind solver per exercise) are deliberately never
batched. Cards have a word budget (≤ 1,200; sections ≤ 2,000) because every downstream agent re-reads them.

A verifier that returns nothing is a flag, never a pass. An explainer or tutor that returns nothing is retried once,
then the missing unit is flagged on the page.

## What "verified" means

- **Worked examples.** Every card carries the script that produced its numbers. `harness recompute` reruns it and lists
  any number the script never printed; a verifier then re-derives the example against the source. Disagreements
  trigger a revision and a recheck.
- **Lineage.** The historian starts from the paper's own references and confirms each entry with web search. Every entry
  carries a confidence and a source; anything unconfirmed gets a visible badge.
- **Exercises.** A blind solver gets only the problem statement; a comparer checks it against the reference solution.
  Agreement is badged *verified*, the rest is shown as a disagreement.
- **Coverage.** Every subsection of a chapter must be taught; every uncovered one is listed on the page.
- **Recall cards.** Every concept or section gets a card, answers stay short and checkable, no card repeats a question
  the page already asks, and every number in an answer is one the agent executed.
- **Rendering.** `harness check` validates the JSON, audits the HTML, renders it in Chromium and turns KaTeX / Mermaid /
  console errors into issues the assembler must fix before the page ships.

## Runtime

`../runtime.py` provides `agent() / pipeline() / parallel() / phase()`, enforces each call's schema (natively where the
harness can, emulated otherwise, one repair turn, then `None`), journals every call to `<workdir>/run/journal.jsonl`,
and replays cached calls on `harness run <workdir> --resume`. `harness status <workdir>` says what a run left on disk.
`schemas.py` loads the per-call schemas from `../schema/parts/`; `common.py` holds the prompt pieces both pipelines share.
