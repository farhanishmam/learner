# Content format — figures from the document

Read with `content-format.md` (the core rules). This file is for the reader (placements) and the assembler (overrides).
## Figures from the document

Reference by id from `figures.json`. In `page.figures[]` set `placement` and write `why_it_matters`
(one or two sentences: what to look at). Placement keys:

- paper: `overview`, `lineage`, `concept:<concept-id>`, `walkthrough`, `walkthrough:<step number>`, `results`
  (`concept-map` is legacy: a Mermaid map placed there is hidden whenever the page has a `concept_graph`)
- book: `overview`, `section:<section-id>`, `exercises`, `summary`
- `none` = deliberately omit (e.g. a logo). Unplaced figures still appear at the end of the page.
