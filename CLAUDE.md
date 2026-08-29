# Learner harness

Turns a PDF into a clean, offline HTML study page. Two skills: `/paper <file.pdf>` and `/book <file.pdf> --chapter N`
(add `--graphs` for the interactive concept map).
Deterministic Python does ingest / diagrams / render / check; Claude agents (via `.claude/workflows/*-pipeline.js`)
do only the thinking and write `page.json`. Agents never write HTML. Full design: `plan.md`.

## Commands (always via uv)

```
uv run harness ingest  <pdf> --type paper|book [--slug s] [--force]   # -> work/<type>/<slug>/{source.md,toc.json,figures.json,figures/}
uv run harness slice   work/book/<slug> --chapter N|"title"|--pages a-b # -> work/book/<slug>/chapters/chNN/{chapter.md,sections.json,sections/}
uv run harness chunk    <workdir>        # split into reading chunks -> chunks/NN-*.md + chunks.json (agents read these, never the whole text)
uv run harness diagrams <workdir>        # executes `plot` diagrams -> diagrams/*.svg, lints mermaid/svg -> diagrams.json
uv run harness render   <workdir>        # page.json -> output/...html (+ book index, library index)
uv run harness check    <workdir> [--browser]   # schema + content + html checks; --browser renders in Chromium, screenshots to <workdir>/check/
uv run harness graph    <workdir> [--index|--derive|--remove]  # concept map: merge parts/concept-graph.json into page.json (+render+check);
                                                #   --index writes the mapper's slim index; --derive = bare map from depends_on (papers); --remove
uv run harness fixture  paper|book --browser    # render the hand-written fixture pages (design iteration)
uv run python -m harness.fixtures.build         # regenerate fixture JSON from harness/fixtures/build.py
```

`<workdir>` is `work/paper/<slug>` for papers and `work/book/<slug>/chapters/chNN` for book chapters — the directory
that holds `page.json`.

## Layout

- `paper/`, `book/` — input PDFs (drop files here)
- `output/` — the base site: `index.html` (home: all papers + books, built from each page's `card.json`), `assets/`,
  `paper/<slug>/index.html`, `book/<slug>/index.html` + `chNN-*.html`
- `work/` — cache, gitignored, safe to delete; `--force` re-ingests
- `harness/` — Python package: `ingest.py`, `slice.py`, `diagrams.py`, `render.py`, `check.py`, `cli.py`,
  `schema/`, `templates/`, `assets/` (style.css, app.js, vendor/), `fixtures/`, `prompts/content-format.md`
- `.claude/skills/{paper,book}/SKILL.md` — entry points; `.claude/agents/*.md` — one prompt per role;
  `.claude/workflows/{paper,book}-pipeline.js` — orchestration; `graph-pipeline.js` — the one-agent concept-map
  workflow (called as a sub-workflow by both pipelines when `--graphs`, or standalone to add a map to an existing page)

## Conventions

- Content contract = `harness/schema/*.schema.json`; Markdown-in-JSON with `:::callout` containers, `$math$`.
  Everything an agent needs to know about the format is in `harness/prompts/content-format.md` — keep it the
  single source of truth and update it when the renderer changes.
- Reading is always chunked: skills run `harness chunk`, pass `chunks.json`'s array to the workflow as `args.chunks`,
  and the workflow's first phase spawns one `noter` per chunk. Later agents work from `notes/*.json` + targeted chunk reads.
- `--depth quick|standard|deep` controls agent count (plan §1.4, measured counts in §6.4): paper 3/25/42, book 5/40/77.
  `quick` = noters + one writer, no verification.
- Cost design (plan §6.5): mechanical work is **batched and tiered** — noters take ~26k chars each on `haiku`/`low`,
  one diagrammer per 4 cards on `sonnet`, one verifier compares all blind solutions at once. The 1:1 quality agents
  (explainer per concept, tutor per subsection, verifier per card, blind solver per exercise) are deliberately NOT batched.
- Agents write their output to `<workdir>/parts/*.json`; the assembler is given **paths, not inline content**. If you add
  an agent, give it a parts file — otherwise the assembler cannot see its work.
- Never silently drop a verification failure: flags go into `page.verification` and render on the page.
- **Concept map** (`--graphs`, opt-in, +1 agent): `page.concept_graph` = nodes (ideas, each `ref`-linked to its card/section)
  + edges (relationships with a written `summary`). Written by the `mapper` agent (`harness/graph.py` builds its slim
  index; `harness graph` merges it), rendered by `harness/graph.py:prepare` + the `concept_graph` macro + the widget in
  `app.js` (layered layout, no library). The pane exists iff the block exists; a legacy Mermaid diagram at placement
  `concept-map` is hidden when it does. `harness graph --derive` gives a bare `depends_on` map for papers, labelled as derived.
- Design: white, research-article look, light by default (dark only via toggle). Edit `harness/assets/style.css` / templates, then `uv run harness fixture paper --browser`
  and `... book --browser` and look at `work/fixtures/*/check/*.png`. Re-render existing pages with `harness render`.
- Vendored JS (KaTeX 0.16, highlight.js 11, Mermaid 11) lives in `harness/assets/vendor/`; pages must work offline.
- Playwright Chromium is needed for `--browser`: `uv sync --extra browser && uv run playwright install chromium`.
