# output/ — the generated site

`index.html` is the home page: every paper and chapter you have generated, built from each page's `card.json`, plus the
upload panel (which explains how to start the server when the site is opened from disk). `paper/<slug>/index.html` and
`book/<slug>/chNN-*.html` are the study pages, each with its `recall.csv` and `recall-anki.txt` beside it. `assets/`
holds the stylesheet, the widgets and the vendored KaTeX, highlight.js and Mermaid, so everything works offline. `topic/<id>/index.html`
is a Learner General lesson saved to the library (its knowledge map and cheat sheet, listed under *Topics*), written by
General's *Save → Save map & cheat sheet to library*; it is gitignored, like the sessions it comes from.

- **Do not edit by hand.** Pages are rewritten by `uv run harness render <workdir>` from `work/…/page.json`; fix the
  part at fault under `work/…/parts/` and re-run `harness assemble` instead.
- **Serve it:** `uv run harness serve` (adds the upload panel and highlight-and-ask). Or drop the folder on any static host.
- **Single-file copies** go to `export/`, written only by `uv run harness export <workdir>` (or `--inline`).
- **Two paper pages ship with the repo** so the result is visible before a token is spent; the `fixture-*` pages are the
  hand-written design fixtures.
