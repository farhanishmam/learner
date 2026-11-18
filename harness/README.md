# harness/ — the Python half

Everything that can be done without thinking is done here, deterministically: ingest, slice, chunk, diagrams, assemble,
recompute, render, export, check, serve. Agents only ever write `<workdir>/parts/*.json`; they never write HTML. The
orchestration lives in [pipelines/](pipelines/README.md), the role prompts in [agents/](agents/README.md), and the
harness-specific glue in [adapters/](adapters/README.md).

## Modules

| Module | Job |
|---|---|
| `ingest.py`, `inputs.py` | PDF → `work/<type>/<slug>/{source.md, toc.json, figures.json, figures/}` with caption-anchored figure crops. `inputs.py` lays out e-books (EPUB, MOBI, FB2, XPS) with PyMuPDF and sends them down the PDF path, and converts Markdown / text directly with synthetic page markers at every heading. `inputs.describe()` is what the upload panel and the batch runner call before ingesting. |
| `slice.py`, `chunk.py` | A chapter from the bookmarks (or headings, or a page range); reading chunks of a few pages each. Agents read chunks, never the whole text. |
| `diagrams.py`, `recompute.py` | Executes `plot` diagram scripts to SVG and lints Mermaid / SVG; reruns every worked example's script and lists any computed-looking number in the text the script never printed. |
| `assemble.py` | `parts/*.json` (+ `run.json`, `crosscut.json`) → `page.json`, then recompute → diagrams → render → check. If you add an agent, give it a parts file and teach this module where it goes. |
| `render.py`, `export.py`, `recall.py`, `graph.py` | Jinja2 + markdown-it → HTML, plus the book index, the home page and the deck's Anki / CSV files. `export.py` renders a page a second time with everything embedded as data: URIs. `recall.py` / `graph.py` build the slim indexes the recaller / mapper read and merge their output. |
| `check.py` | Schema, content rules, HTML audit, and with `--browser` a headless Chromium render whose KaTeX / Mermaid / console errors become issues. |
| `prefs.py` | The block catalogue (one `Toggle` per block with a plain-language blurb) and `<workdir>/prefs.json`. The upload panel's switches, its (i) tooltips and `--hide` all read it. |
| `serve.py`, `ask.py` | A stdlib HTTP server for `output/` plus `/api/upload`, `/api/jobs` (one `harness study` subprocess at a time) and `/api/ask` (highlight-and-ask: one tool-less call, grounded in the enclosing card / section and the glossary). Localhost only, no auth. |
| `projects/` | Learner Projects, the research project board (`harness projects`): one column per paper (venue, links, deadline with a time zone, stages), action items with an owner and a date, a timeline rail; its own server, atomic board store with daily backups, and Markdown / iCalendar / JSON exports, in [projects/](projects/README.md). Same look and top bar as the other two apps. |
| `general/` | Learner General, the chat tutor for any topic (`harness general`): its own server, session store, tutor turn and front end, in [general/](general/README.md). Reuses `runtime.py`, the adapters, `render.build_md` and `assets/`. |
| `study.py`, `batch.py`, `upgrade.py`, `status.py` | ingest → chunk → run → check → report in one command; the same once per document for a folder; what an existing page is missing (the `FEATURES` registry); what a run left in `parts/` and `run/`. |
| `runtime.py`, `config.py`, `tools.py` | `agent() / pipeline() / parallel() / phase()` with validation, one repair turn, a journal and `--resume`; `learner.toml`; the local tools the SDK adapter exposes. |
| `emit.py`, `doctor.py` | Regenerate `.claude/agents`, `.codex/`, `.opencode/` from `agents/*.md`; verify every flag a profile uses against the installed CLI's `--help`. |
| `schema/`, `prompts/` | The content contract: `paper.schema.json` / `book.schema.json` for a page, `schema/parts/` for what each agent call returns. `prompts/content-format.md` is the format core every role reads; `content-format-{figures,diagrams,lineage,graph,recall}.md` are read only by the role that produces that block. Keep them the single source of truth. |
| `templates/`, `assets/`, `fixtures/` | Jinja2 templates; `style.css`, `app.js` and the vendored KaTeX 0.16, highlight.js 11 and Mermaid 11; hand-written fixture pages for design iteration. |

## CLI reference

```bash
uv run harness ingest    <file> --type paper|book [--slug s] [--force]  # PDF, EPUB (MOBI, FB2, XPS) or Markdown -> work/<type>/<slug>/
uv run harness slice     work/book/<slug> --chapter N|"title"|--pages a-b   # -> work/book/<slug>/chapters/chNN/
uv run harness chunk     <workdir>            # reading chunks -> chunks/*.md + chunks.json
uv run harness diagrams  <workdir>            # run plot scripts, lint mermaid/svg -> diagrams.json
uv run harness assemble  <workdir> [--no-render]   # parts/*.json -> page.json, then recompute -> diagrams -> render -> check
uv run harness recompute <workdir> [--only id]     # rerun worked-example scripts; list numbers the script never printed
uv run harness render    <workdir> [--hide a,b|--show a,b|all] [--inline]   # page.json -> output/…html (+ indexes, deck files); flip which blocks show
uv run harness export    <workdir> [--to file.html]   # one self-contained HTML file -> output/export/
uv run harness check     <workdir> [--browser]   # schema + content + html (+ Chromium render, screenshots in <workdir>/check/)
uv run harness graph     <workdir> [--index|--derive|--remove]   # the concept map: merge parts/concept-graph.json
uv run harness recall    <workdir> [--index|--derive|--remove|--export anki|csv [--to f]]   # the active-recall deck
uv run harness upgrade   [<workdir>] [--json|--derive|--run [--adapter a]] [--only f,f]   # what existing pages are missing; --run adds it
uv run harness status    <workdir> [--json]   # what a run left on disk, and whether --resume can pick it up
uv run harness run       <workdir> [--pipeline paper|book|graph|recall] [--depth d] [--graphs] [--no-recall] [--adapter a] [--resume] [--merge]
uv run harness study     <file> [--type paper|book] [--chapter N|--pages a-b] [--depth d] [--graphs] [--no-recall] [--hide a,b] [--adapter a] [--browser] [--inline]
uv run harness batch     <folder|files...> [--type paper|book] [--chapters all|N,M] [study options] [--parallel N] [--via study|claude] [--dry-run]
uv run harness serve     [--port 8765] [--out output] [--work work] [--no-open]   # the site + upload panel + highlight-and-ask, localhost only
uv run harness general   [--port 8766] [--work work] [--data data] [--no-open] [--adapter a]   # Learner General, the chat tutor; --adapter mock = scripted, free; /?demo=1 = no server calls
uv run harness projects  [--port 8768] [--data data] [--no-open] [--allow-remote]   # Learner Projects, the research project board; /?demo=1 = sample board, no server writes
uv run harness emit      [--harness claude|codex|opencode|all] [--check]   # regenerate the generated front doors
uv run harness doctor    [--json] [--smoke]   # which harnesses are installed, which flags they really have; --smoke = one tiny real call
uv run harness fixture   paper|book --browser # render the hand-written fixture pages
uv run python -m harness.fixtures.build       # regenerate fixture JSON from harness/fixtures/build.py
```

`<workdir>` is `work/paper/<slug>` for papers and `work/book/<slug>/chapters/chNN` for book chapters: the directory
that holds `page.json`. `work/` is a cache; delete it freely, `--force` re-ingests.

## Changing things

- **Design.** Edit `assets/style.css` or `templates/`, then `uv run harness fixture paper --browser` and
  `... book --browser` and look at `work/fixtures/*/check/*.png`. Re-render existing pages with `harness render`.
  White, research-article look, light by default, dark only via the toggle. Pages must work offline.
- **Format.** Update `prompts/content-format*.md` and the schema together; they are the one document every agent reads.
- **A prompt or the DAG.** Edit `pipelines/*.py` (and `agents/*.md` for role text, then `uv run harness emit`) **and**
  make the same change in `.claude/workflows/*.js`. The parity tests fail otherwise, which is the point.
- **A new agent.** Give it a `parts/*.json` file to write and teach `assemble.py` where it goes; the assembler agent
  authors only `parts/crosscut.json`, `harness assemble` stitches the rest.
- **A new page block.** Schema + renderer + a merge command, then register it in `FEATURES` in `upgrade.py` so
  `/upgrade` can add it to pages that already exist. A feature that needs a full re-run is not finished.
- **A new block switch.** One `Toggle` in `prefs.py` and an `{% if show.<key> %}` in the template, TOC entry included.
- **A new harness.** A `[profiles.<name>]` block in `learner.toml` or one adapter file; see [adapters/](adapters/README.md).
- **Verification failures** go into `page.verification` and render on the page. Never drop one silently.
