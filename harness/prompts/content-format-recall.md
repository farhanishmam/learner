# Content format — the active-recall deck

Read with `content-format.md` (the core rules). This file is for the recaller (and the quick-mode writer).
## Active recall (`recall`) — the deck at the end of the page

The page ends with a practice deck: one prompt at a time, answered **from memory**, then revealed and self-graded.
Missed cards come back in the same session; known cards go quiet for a day, three days, a week, three weeks
(Leitner boxes, kept in the reader's browser). Written by the `recaller` agent into `parts/recall.json`;
`harness recall <workdir>` merges it. On by default; `--no-recall` turns it off.

```json
"recall": {
  "intro": "md — 1-3 sentences telling this page's reader how to use the deck",
  "cards": [
    {"id": "attn-why-scale", "kind": "why",
     "prompt": "md — the question side; it must be answerable from memory in under a minute",
     "answer": "md — the checkable fact FIRST (<= 60 words), then at most one sentence of why",
     "hint": "md — optional; a way in, never the answer",
     "ref": "concept:scaled-dot-product-attention", "source_anchor": "p.4 · footnote 4"}
  ]
}
```

Rules
- `id`: kebab-case, unique. `ref` links the card to where it is taught: `concept:<id>` / `section:<id>`, or
  `overview`, `walkthrough`, `results`, `lineage`, `exercises`, `summary`, `glossary`, `cheat-sheet`; `null` if it has
  no home on the page (rare — prefer a card you can point at).
- `kind` picks what the reader must retrieve, and colours the card: `definition` (state a definition),
  `formula` (write an equation from memory), `why` (give the reason / what breaks without it), `compute` (run the
  procedure on a tiny input), `compare` (separate two ideas that blur together), `predict` (say what happens before
  checking), `cloze` (fill the `___` blank — the prompt must contain `___`).
- 10–25 cards for a paper, 12–30 for a chapter; 1–3 per concept card / section, and **every** card/section gets at
  least one. Mix the kinds: a deck of twelve `definition` cards drills vocabulary and nothing else.
- **Recall, not recognition.** A prompt whose answer is yes/no, or that contains its own answer, is a broken card.
  One fact per card: if the answer needs three paragraphs, it is three cards.
- Do not restate the page's `self_check` / `quick_check` questions. Those are the first pass; the deck is the fifth
  pass, weeks later. The misconceptions and pitfalls on the cards are the best source of prompts.
- Every answer must be supported by the page itself, and every number in an answer must be one you ran.
