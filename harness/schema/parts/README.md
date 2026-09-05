# Per-call output schemas

One JSON Schema per agent call — what an agent must return *to the pipeline* (not the page schema; that is
`../paper.schema.json` / `../book.schema.json`). They were extracted verbatim from the inline schema constants of the
frozen `.claude/workflows/*-pipeline.js` files, so the Python pipelines in `harness/pipelines/` validate exactly what
the Claude Code workflows validated. `tests/test_schemas.py` re-extracts them with Node and fails on drift.

| file | JS constant | used by |
|---|---|---|
| `chunks.json` | `CHUNKS` | chunk-index fallback call (both pipelines) |
| `notes-batch.json` | `NOTES_BATCH` | noter (both) |
| `verdict.json` | `VERDICT` | verifier fidelity / coverage / recheck (both) |
| `diagrams.json` | `DIAGRAMS` | diagrammer (both) |
| `summary.json` | `SUMMARY` | assembler, quick writer, patch (both) |
| `critique.json` | `CRITIQUE` | completeness critic, deep only (both) |
| `paper-spine.json`, `concept.json`, `lineage.json`, `walkthrough.json`, `results.json` | `SPINE`, `CONCEPT`, `LINEAGE`, `WALKTHROUGH`, `RESULTS` | paper pipeline |
| `book-spine.json`, `section.json`, `exercises.json`, `exercise.json`, `solution.json`, `compares.json`, `compare.json` | `SPINE`, `SECTION`, `EXERCISES`, `EXERCISE`, `SOLUTION`, `COMPARES`, `COMPARE` | book pipeline |
| `concept-graph.json` | `GRAPH` | graph pipeline (mapper) |
| `recall-deck.json` | `DECK` | recall pipeline (recaller) |
