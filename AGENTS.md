# Learner harness

Three apps. **Learner Research** (everything below unless noted) turns a PDF (or an EPUB / Markdown file) into a clean, offline HTML study page. Three front doors: `/paper <file>`,
`/book <file> --chapter N` (add `--graphs` for the interactive concept map, `--no-recall` to drop the practice deck,
`--inline` for a single-file copy), and `/upgrade <workdir>` (add blocks the harness grew to pages that already exist).
In Claude Code they are skills; in Codex / OpenCode they are the emitted prompts under `.codex/` / `.opencode/`; from any
shell they are `uv run harness study` / `uv run harness upgrade --run` (and `uv run harness batch <folder>` for many
documents); in a browser they are the upload panel on the home page (`uv run harness serve`, which runs `harness study`
for you).
Deterministic Python does ingest / diagrams / render / check; agents do only the thinking and write `page.json`. Agents never
write HTML. The orchestration lives in `harness/pipelines/*.py` on the runtime in `harness/runtime.py`, and runs on whichever
harness `learner.toml` names (Claude Code headless, Codex CLI, OpenCode, Gemini CLI, the Anthropic SDK, or a mock).
Full design: `plan.md`; portability design: `gameplan.md`. This file is read by every harness (Claude Code via `CLAUDE.md`).

**Learner General** (`harness/general/`, `uv run harness general`, port 8766) is the second app: a chat tutor for any topic
(interview -> plan -> one chunk per turn with diagrams, interactive widgets, checks, flashcards and a knowledge map). Spec:
`harness/general/DESIGN.md`; see its Conventions bullet below.

**Learner Projects** (`harness/projects/`, `uv run harness projects`, port 8768) is the third app: a research project board, one
card per project (stacked by default, kanban columns as a toggle: venue, Overleaf / GitHub links, collaborators, dates = deadlines
and waits with a countdown to the next one) with its action items below (who is on each, a date) and a timeline rail beside the
list that inks in as the next date nears; a second tab, *My tasks*, lists your items by date. No model calls. Spec: `harness/projects/DESIGN.md`; see its
Conventions bullet below. The three apps share one top bar with a *Research · General · Projects* switcher.

## Commands (always via uv)

```
uv run harness ingest  <file> --type paper|book [--slug s] [--force]  # PDF, EPUB (MOBI/FB2/XPS) or Markdown -> work/<type>/<slug>/{source.md,toc.json,figures.json,figures/}
uv run harness slice   work/book/<slug> --chapter N|"title"|--pages a-b # -> work/book/<slug>/chapters/chNN/{chapter.md,sections.json,sections/}
uv run harness chunk    <workdir>        # split into reading chunks -> chunks/NN-*.md + chunks.json (agents read these, never the whole text)
uv run harness diagrams <workdir>        # executes `plot` diagrams -> diagrams/*.svg, lints mermaid/svg -> diagrams.json
uv run harness render   <workdir> [--hide a,b | --show a,b|all] [--inline]   # page.json -> output/...html (+ book index, library index, the deck's
                                                #   Anki / CSV files); --hide/--show flip which blocks the page shows (<workdir>/prefs.json)
                                                #   without touching an agent; --inline also writes the single-file export
uv run harness export   <workdir> [--to file.html]   # one self-contained HTML file (styles, scripts, fonts, figures, deck downloads embedded) -> output/export/
uv run harness check    <workdir> [--browser]   # schema + content + html checks; --browser renders in Chromium, screenshots to <workdir>/check/
uv run harness graph    <workdir> [--index|--derive|--remove]  # concept map: merge parts/concept-graph.json into page.json (+render+check);
                                                #   --index writes the mapper's slim index; --derive = bare map from depends_on (papers); --remove
uv run harness recall   <workdir> [--index|--derive|--remove|--export anki|csv [--to f]]  # active-recall deck: merge parts/recall.json (+render+check);
                                                #   --index writes the recaller's slim index; --derive = deck from glossary + existing questions;
                                                #   --export = the deck as an Anki text import or CSV (render writes both next to the page anyway)
uv run harness upgrade  [<workdir>] [--derive] [--json] [--only f,f]  # what existing pages are missing since the harness grew (the /upgrade skill's input)
uv run harness assemble <workdir> [--no-render]  # parts/*.json (+ run.json, crosscut.json) -> page.json, then recompute -> diagrams -> render -> check
uv run harness recompute <workdir> [--only id]   # rerun worked_example_code / example_code; list numbers in the text the script never printed -> recompute.json
uv run harness status   <workdir> [--json]       # what a run left in parts/ and run/ — and whether `harness run --resume` can pick it up
uv run harness fixture  paper|book --browser    # render the hand-written fixture pages (design iteration)
uv run python -m harness.fixtures.build         # regenerate fixture JSON from harness/fixtures/build.py

uv run harness run     <workdir> [--pipeline paper|book|graph|recall] [--depth d] [--graphs] [--no-recall] [--adapter a] [--resume] [--merge]
                                                # the agents, on any harness (portable replacement for the Claude Code Workflow call)
uv run harness study   <file> [--type paper|book] [--chapter N|--pages a-b] [--depth d] [--graphs] [--no-recall] [--hide a,b] [--adapter a] [--browser] [--inline]
                                                # ingest -> chunk -> run -> check -> report, one command (any supported input)
uv run harness batch   <folder|files...> [--type paper|book] [--chapters all|N,M] [study options] [--parallel N] [--via study|claude] [--dry-run]
                                                # `harness study` once per document (every chapter of a book by default), pages that exist are skipped
                                                #   unless --force; logs + batch.json in work/batch/<stamp>/, a table at the end; --via claude = `claude -p "/paper …"`
uv run harness serve   [--port 8765] [--out output] [--work work] [--data data] [--no-open]   # output/ + the upload panel at http://127.0.0.1:8765/ (localhost only);
                                                #   POST /api/upload, POST /api/jobs -> one `harness study` subprocess at a time, GET /api/jobs/<id> to poll;
                                                #   POST /api/ask -> highlight-and-ask on every page (one call on the configured adapter, harness/ask.py)
uv run harness upgrade <workdir> --run [--adapter a]   # add every missing block with agents, any harness (index -> run -> merge)
uv run harness general [--port 8766] [--data data] [--no-open] [--adapter a] [--out output]   # Learner General (the chat tutor) at http://127.0.0.1:8766/;
                                                #   --adapter mock = the scripted Bayes session through the real store / merge / API, no model calls;
                                                #   /?demo=1 = the same session played by the front end alone, no server calls;
                                                #   --out = the Research library that Save -> library writes topics into
uv run harness projects [--port 8768] [--data data] [--no-open] [--allow-remote]   # Learner Projects (the research project board) at http://127.0.0.1:8768/;
                                                #   no model calls; /?demo=1 = a sample board in memory, nothing saved
uv run harness emit    [--harness claude|codex|opencode|all] [--check]   # regenerate .claude/agents, .codex/, .opencode/ from harness/agents/*.md
uv run harness doctor  [--json] [--smoke]       # which harnesses are installed, which flags they really have; --smoke = one tiny real call
uv run --group dev pytest                       # parity tests: call graph + tiers vs plan §6.4, prompts byte-for-byte vs the frozen JS (needs node)
```

`<workdir>` is `work/paper/<slug>` for papers and `work/book/<slug>/chapters/chNN` for book chapters — the directory
that holds `page.json`.

## Layout

- `paper/`, `book/` — input documents (drop PDFs, EPUBs or Markdown files here)
- `output/` — the base site: `index.html` (home: all papers + books + topics, built from each page's `card.json`), `assets/`,
  `paper/<slug>/index.html` (+ `recall.csv`, `recall-anki.txt`), `book/<slug>/index.html` + `chNN-*.html` (+ their deck
  files), `topic/<session id>/index.html` (a Learner General lesson's map + cheat sheet, written only by General's Save →
  library; gitignored like `data/`, since it is made from personal sessions), `export/` (single-file exports, written only by `harness export`)
- `work/` — cache, gitignored, safe to delete; `--force` re-ingests
- `data/` — **kept data, not a cache**, gitignored because it is personal: Learner General's sessions (`data/general/`),
  every highlight-and-ask question and answer (`data/ask/journal.jsonl`) and Learner Projects' board (`data/projects/board.json`
  + its daily `backups/`). Nothing here can be regenerated — never delete it to clean up. `harness general` / `harness serve` move anything they find at the old places (`work/general/`,
  `work/ask/journal.jsonl`) over at start (`store.migrate`, `ask.migrate_journal`); `--data` points all three elsewhere (`harness serve|general|projects --data`)
- `harness/` — Python package: `ingest.py`, `inputs.py` (EPUB / Markdown → the same work layout), `slice.py`, `diagrams.py`,
  `render.py`, `export.py` (single file), `check.py`, `cli.py`, `assemble.py` (parts → page.json), `recompute.py`, `status.py`,
  `prefs.py` (the block catalogue + `<workdir>/prefs.json`), `serve.py` (the upload panel's server), `ask.py` (highlight-and-ask),
  `batch.py` (many documents),
  `schema/` (+ `schema/parts/` = per-agent-call output schemas), `templates/`, `assets/` (style.css, app.js, vendor/),
  `fixtures/`, `prompts/content-format*.md`
- `harness/agents/*.md` — **the** role prompts (one per role, neutral frontmatter: `capabilities: [read, grep, shell, write, web, fetch]`;
  `asker.md` is the tool-less role behind highlight-and-ask);
  `harness/pipelines/{paper,book,graph,recall}.py` — the orchestration (ports of the JS workflows, same DAG / batching / tiers);
  `harness/runtime.py` — `agent() / pipeline() / parallel() / phase()` + validation, one repair turn, journal, `--resume`;
  `harness/adapters/` — `claude.py` (headless `claude -p`), `command.py` (any CLI via an argv template), `api.py` (Anthropic SDK +
  `harness/tools.py`), `mock.py`; `harness/config.py` reads `learner.toml`; `harness/emit.py`, `harness/doctor.py`, `harness/study.py`
- `learner.toml` — which adapter runs the agents and how the tiers (`fast` / `mid` / `frontier`) and efforts map per harness
- `.claude/skills/{paper,book,upgrade}/SKILL.md` — Claude Code entry points; `.claude/agents/*.md` — **generated** by `harness emit`
  (do not edit); `.claude/workflows/*.js` — the original Claude Code Workflow scripts, **frozen as the parity oracle** the tests
  compare the Python pipelines against (still runnable from the skills)
- `.codex/prompts/`, `.opencode/{command,agent}/` — generated front doors for Codex CLI and OpenCode (`harness emit --harness all`)
- `harness/general/` — Learner General: `server.py` (stdlib HTTP: static + `/api/`), `tutor.py` (one turn), `store.py` (sessions),
  `view.py` (session -> browser form), `exports.py` (Save menu files), `library.py` (Save -> library: map + cheat sheet as a
  Research topic page), `turn.schema.json`, `catalog.py` (the 20 learning tools), `mocktutor.py`, `fixtures/`
  (`demo-session.json`, `build_demo.py` -> `static/demo.json`), `static/` (`index.html`, `general.css`, `general.js`),
  `DESIGN.md` (the spec), `README.md`. `harness/agents/general-tutor.md` is the tutor's role prompt (`emit` generates its
  harness copies, like every role)
- `harness/projects/` — Learner Projects: `store.py` (the board + every mutation), `server.py` (stdlib HTTP: static + `/api/`),
  `exports.py` (Markdown / iCalendar / JSON), `static/` (`index.html`, `projects.css`, `projects.js`, `demo.json`), `DESIGN.md`
  (the spec), `README.md`; tests in `tests/test_projects.py`
- `tests/` — `test_parity.py` (agent counts 3/25/42 and 5/40/77, batch shapes, tiers), `test_prompt_parity.py` (every prompt
  byte-for-byte vs the JS via Node), `test_runtime.py`, `test_emit.py`, `test_schemas.py`

## Conventions

- Content contract = `harness/schema/*.schema.json`; Markdown-in-JSON with `:::callout` containers, `$math$`.
  Everything an agent needs to know about the format is in `harness/prompts/content-format.md` (the core every role reads)
  plus the block files only the producing role reads — `content-format-{figures,diagrams,lineage,graph,recall}.md`.
  Keep them the single source of truth and update them when the renderer changes.
- Reading is always chunked: skills run `harness chunk`, pass `chunks.json`'s array to the workflow as `args.chunks`,
  and the workflow's first phase spawns one `noter` per batch of chunks. Later agents work from the slim notes inline
  + `notes/*.json` + targeted chunk reads (every role that must write a parts file has the `write` capability).
- `--depth quick|standard|deep` controls agent count (plan §1.4, measured counts in §6.4): paper 3/25/34, book 5/40/57.
  `quick` = noters + one writer, no verification. `deep` = two verifier lenses per card / section (fidelity, recompute)
  in parallel and a tiebreaker **only when they split**; two blind solvers per exercise and a third only where the
  comparer says `unclear`; the completeness critic. A verifier that returns nothing is a flag, never a pass; an explainer
  or tutor that returns nothing is retried once, then the missing unit is flagged on the page.
- Cost design (plan §6.5): mechanical work is **batched and tiered** — noters take ~26k chars each on the `fast` tier,
  one diagrammer per 4 cards on `mid` (launched as soon as those 4 are verified, no barrier on the slowest card), one
  comparer per solving round on `mid`, the post-revision recheck on `mid`. The 1:1 quality agents (explainer per concept,
  tutor per subsection, verifier per card, blind solver per exercise) are deliberately NOT batched. Cards have a word
  budget (≤ 1,200; sections ≤ 2,000) because every downstream agent re-reads them; `check` warns above 1,600 / 2,600.
- Agents write their output to `<workdir>/parts/*.json`; **`harness assemble` stitches them into `page.json`
  deterministically** (the assembler agent authors only `parts/crosscut.json` — glossary, self-check, cheat sheet, further
  reading, lineage timeline — and copies the run's facts into `parts/run.json`). If you add an agent, give it a parts file
  and teach `harness/assemble.py` where it goes — otherwise the page cannot see its work. Fix a page by editing the part
  at fault and re-running assemble; `page.json` is overwritten every time.
- Worked examples carry their script (`worked_example_code` on cards, `example_code` on sections); `harness recompute`
  reruns it and lists every computed-looking number in the text the script never printed (→ `recompute.json`, surfaced by
  `check` and in `page.verification.example_recheck`). The verifier runs it first and spends its effort on fidelity.
- Never silently drop a verification failure: flags go into `page.verification` and render on the page.
- Resume: `harness run <workdir> --resume` replays every cached call in `<workdir>/run/`; `harness status <workdir>` says
  what a run left on disk. A Claude Code Workflow run resumes only within the session that started it.
- **Active recall** (on by default, +1 agent, `--no-recall` to skip): `page.recall` = cards (`prompt` → short checkable
  `answer`, a `kind`, a `ref` back to where it is taught). Written by the `recaller` agent **after assembly** (the same
  index → agent → merge path `/upgrade` uses; the pipelines never write it, except the quick writer), merged by `harness recall`,
  rendered by `harness/recall.py:prepare` + the `recall_deck` macro. The widget in `app.js` turns the rendered list into
  one-card-at-a-time practice with Leitner scheduling in `localStorage`; the list stays in the HTML so the deck prints
  and works with JS off. Cards are **retrieval**, not recognition, and never repeat the page's self-check questions.
- **Which blocks a page shows** (`harness/prefs.py`): one catalogue of switches with plain-language blurbs — the upload
  panel's form, its (i) tooltips and `--hide` all read it. `recall` / `graphs` are *agent* switches (pipeline flags: off =
  the agent never runs). Every other block (`tldr`, `prereq`, `lineage`, `walkthrough`, `results`, `limitations`, `selfcheck`,
  `quickcheck`, `exercises`, `diagrams`, `glossary`, `cheatsheet`, `further`, `verification`) is *always generated* and only
  shown or hidden at render time from `<workdir>/prefs.json` (`{"hide": [...]}`; no file = everything on, so old pages are
  untouched). `harness study --hide` writes the file before the run so the assembler's render respects it; `harness render
  --hide/--show` flips it later; `check` respects it too (a hidden deck is not expected to start in the browser). The
  pipelines never read it — skipping an agent for a hidden block would be a DAG change (both the JS and the Python).
  Adding a switch = one `Toggle` in the catalogue + an `{% if show.<key> %}` in the template (TOC entry included, so no
  internal link dangles).
- **The upload panel** (`harness serve`, `harness/serve.py`, the form in `templates/site.html`, the widget in `app.js`):
  a stdlib HTTP server for `output/` plus `/api/upload` (raw PDF → page count, title, chapters from bookmarks — nothing
  ingested yet), `/api/jobs` (validated options → the PDF copied into `paper/` or `book/` → one `harness study` subprocess at
  a time, log in `work/jobs/<id>/log.txt`, page URL parsed from the report) and `/api/health` (adapter, profiles, the
  catalogue). The panel is server-rendered into the home page so it exists when the site is opened from disk; there it
  shows how to start the server. Localhost only, no auth.
- **Highlight-and-ask** (`harness/ask.py`, `POST /api/ask`, the widget in `app.js`, the `asker` role): on any article page served
  by `harness serve`, selecting a word or a passage shows an "Ask about …" button; the question opens a panel docked to the
  corner and the answer comes from **one tool-less call on the adapter `learner.toml` names** (same `--adapter` /
  `LEARNER_ADAPTER` rules as everything else; `[ask]` sets the tier / effort / timeout, default `mid` / `low`). The prompt
  is grounded deterministically, no agent reads anything: the browser sends the highlighted text, the paragraph around it
  (rendered maths turned back into `$…$`), the nearest heading and the id of the enclosing block; the server maps the page
  URL back to its workdir (`find_workdir`), pulls that concept card / section / exercise (problem + hint only, never the
  solution) and the glossary entry out of `page.json`, and adds the last six turns of the chat. The answer is Markdown,
  rendered with the page's own dialect but raw HTML escaped (`build_md(allow_html=False)`), finished in the browser by
  KaTeX / highlight.js. Nothing is written to the page: the panel's transcript lives in `localStorage` per page, and the
  server keeps its own copy — every question is journaled to `data/ask/journal.jsonl` with the question, the highlighted
  text, heading, block id and paragraph, the full answer (or the error), model, tokens and cost. Opened from disk (or the single-file export) the
  panel explains how to start the server, like the upload panel. `harness/agents/asker.md` has `capabilities: []` —
  `harness emit` still generates it for every harness (OpenCode selects roles by agent file).
- **Learner General** (`harness general`, `harness/general/`, spec `harness/general/DESIGN.md` — keep it the contract): the chat
  tutor for any topic, a separate stdlib HTTP app (`server.py`, port `[general] port` = 8766, localhost only, Host / Origin /
  `application/json` guards because every POST can cost a model call) with its own front end (`static/{index,general}.{html,css,js}`;
  it reuses `harness/assets/` — style.css, KaTeX, highlight.js, Mermaid — and `app.js`'s renderers and concept-map widget through
  `window.LearnerUI`). **Store** (`store.py`): `data/general/sessions/<id>/session.json` in *source* form (`md`, never HTML;
  `view.render_session` renders on every GET), atomic writes under a per-session lock, the runtime's journal in `<id>/run/`,
  delete = move to `data/general/trash/<id>-<unix seconds>[x…]`, `restore` moves the latest copy back (409 if the id is live),
  `pinned` / a learner `title` (`renamed`, which the first turn's title no longer overrides) live in session.json; pin and
  rename save with `touch=False` so the list order (newest activity first) stays; a delete during a turn clears `pending`
  first (and `restore` sweeps a journal-only ghost and never brings back a pending turn), so Undo never restores a spinner. **Saving** (`exports.py`,
  `GET /api/sessions/<id>/export?format=html|md`, an attachment named `<title slug>-<yyyy-mm-dd>.<ext>`): `html` = the app's own
  `index.html` with every stylesheet / script inlined (only the vendored libraries the session uses, KaTeX fonts as data: URIs,
  via `harness/export.py`'s helpers), the rendered session embedded as `<script type="application/json" id="lg-session">`
  (`<`, `>`, `&`, U+2028/9 escaped) and a CSP meta with `connect-src 'none'`; `general.js` sees it and runs `StaticSource`
  (read-only: `App.readOnly`, no composer / session list / Save menu, checks answerable on the page, no sends). `md` = study
  notes from the *source* form (`:::` containers -> Obsidian callouts, Mermaid fences, sanitised SVG, checks with the answer in
  `<details>`, the cheat sheet lifted out, glossary, flashcards; raw HTML in prose escaped and remote images turned into
  links, so the notes load nothing; SVG `d-*` classes written out as `currentColor` attributes; a re-asked check printed
  once, where it was asked last). The HTML copy drops `usage` / `adapter` / `model` / `pinned` / `renamed`; a title with no
  ASCII slug names the file after the id. The top bar's Save menu offers both, the deck's Anki / CSV
  and a `#s=<id>` link (a pasted link opens in a running tab via `hashchange`); demo mode shows the server-only items disabled.
  **Save → library** (`library.py`, `POST /api/sessions/<id>/library`): the knowledge map (through Research's `concept_graph`
  macro, node `status` kept: style.css owns the status look and app.js's ConceptGraph draws the ✓) and the body of the last
  top-level `:::kind Cheat sheet` container as `<out>/topic/<id>/index.html` + `card.json` (`harness general --out`, default
  `output/`), rendered with Research's env + `templates/topic.html`, Markdown through `view.md`; `render._update_site` lists
  `topic/*/card.json` under *Topics* on the library home. `session.library` records the save (`touch=False`, private in exports);
  400 while there is neither a map nor a cheat sheet. **A turn** (`tutor.py`, one `Tutor` per server, a `[general] parallel` semaphore): the
  learner's message gets deterministic side effects (interview answers -> `profile` with labels, profile edits, `single` checks
  graded server-side against the stored `answer`), `classify` picks the kind (interview / plan / teach / check / text-check /
  question / profile / wrapup), `build_prompt` writes a `[turn kind=… chunk=… check=… verdict=…]` tag plus an explicit directive,
  the profile, plan, map ids, used ids and the condensed history (`history_chars`), and ONE tool-less call runs on a background
  thread through `Runtime.agent(role="general-tutor", schema=turn.schema.json)` (native structured output where the harness has it,
  validated, one repair turn); the browser polls `GET /api/sessions/<id>` while `pending` is set. **Moving on** is always the
  learner's click: `advance: true` on a message (the check card's *Move on*, also after a wrong answer, or the *Next* chip) asks
  for the next chunk; text checks are judged in place. **Writing ahead** (`[general] prefetch`, `prefetch_parallel`): after each
  turn lands, ONE background call writes the next chunk / the wrap-up (`tag ahead=yes`) into `session.prefetch` (never sent to
  the browser: `public` gives `next {kind, chunk, n, of, title, ready, writing}`); moving on merges it inside the POST when it is
  ready, waits on its call when running ("Finishing chunk N…"), else makes a normal call; a changed plan / profile (`basis`)
  drops it; its own mastery claims are ignored and a right single check masters its `node` server-side. **Merge guards** (`tutor.merge`,
  `clean_blocks`): blocks validated per type (one widget per turn, caps, a `single` check without a valid answer becomes `text`,
  the first turn always gets the `tools` question), SVG rebuilt from an allowlist (`view.sanitize_svg`), `stage` / `chunk` follow the
  directive not the model (no rewind, no skip, no mastery on a wrong graded check), map / deck / glossary upserted and the `map` /
  `recall` marker blocks added by the server, never the model. Stop cancels the call (`AgentRequest.cancel`, honoured by
  `adapters/base.py:run_process`) and discards a late result; a re-send replaces an unanswered
  learner turn; a restart turns a persisted `pending` into an `error`. **Role**: `harness/agents/general-tutor.md`
  (`capabilities: []`; `emit` generates the harness copies). **Config**: `[general]` in `learner.toml` (`config.GENERAL_DEFAULTS`):
  frontier/high for plan + teaching, `interview_tier` mid/high for the first turn; calls run from a neutral `cwd` outside the repo
  so this file never reaches the tutor, and a `claude` profile gets `claude_args` + `system_prompt = "replace"`. **Mock**:
  `--adapter mock` / `LEARNER_ADAPTER=mock` answers from `mocktutor.py` (the Bayes session in `fixtures/demo-session.json`, read
  off the prompt's tag) through the real store, merge and API; a learner text containing "fail" fails once. **Demo**: `/?demo=1`
  plays `static/demo.json` (`python -m harness.general.fixtures.build_demo`) with no server calls. The catalogue of learning tools
  is `catalog.py` — the interview form, the tutor prompt and the docs all read it. Changing `turn.schema.json` or a block means
  updating `view.py`'s docstring, `general-tutor.md`, `mocktutor.py` and `general.js` together.
- **Learner Projects** (`harness projects`, `harness/projects/`, spec `harness/projects/DESIGN.md` — keep it the contract): the
  project board, a separate stdlib HTTP app (port `[projects] port` = 8768, localhost only, the same Host / Origin /
  `application/json` / 256 KB guards as General) that reuses `harness/assets/` and `app.js` (theme + sound toggles) with its own
  front end (`static/{index.html,projects.css,projects.js}`, no framework). **Data** is kept, not cache: `data/projects/board.json`
  (version 2: projects -> `team`, `events` = `{id, kind: deadline|wait, label, date, time, tz}` kept sorted, tasks; people, `rev`),
  validated on every write and saved atomically under one lock, a copy of the previous
  file in `data/projects/backups/` on the first save of each day (newest 30), a corrupt file moved aside to `board.corrupt-<unix>.json`,
  deletes parked in a capped trash that the Undo toast restores. **API**: JSON, every mutation answers with the whole board
  (`GET /api/board`, `POST /api/projects[/<id>[/delete|/tasks]]`, `/api/tasks/<id>[/move|/delete]`, `/api/trash/<id>/restore`,
  `/api/settings`, `GET /api/export?format=md|ics|json`). **Events and team**: the *next* event (earliest instant still ahead, any kind) drives the countdown badge, the summary line and
  the horizon, and is named in each; a `deadline` turns the badge solid ink in its last 7 days, a `wait` never does; `tz` is AoE /
  UTC / local / IANA, no time = end of that day; `team` names are canonicalised against `people` (new ones join it, "me" is
  dropped, at most 20; events at most 16). **Version 1** (one `deadline` + `stages`) is migrated on read, deterministically
  (`s-` + the project id's hex for the deadline), the first save writes version 2 after copying the old file once to
  `backups/board-v1.json` (never rotated); a request naming `deadline` / `stages` is a 400 ("reload"), and every API answer carries read-only `deadline` / `stages` mirrors on each
  project so a tab opened before the upgrade still shows its dates (never stored or exported; `server.legacy_view`); removing a name from `people`
  also removes it from every live `team` in the same write. **The rail**: a vertical
  line beside each project's list from its start to its last event, ink up to today, a hairline after, events (diamond =
  deadline, circle = wait) and dated items marked on it, dashed in the last week before a deadline; **layout** Stacked / Columns is
  a class on the same DOM, remembered in `localStorage`; the **My tasks** tab (`#mine`) is the front end's `agenda()` over the
  same board. **App switcher**: all three apps
  show *Research · General · Projects*; the URLs come from `config.app_urls()` (never raises; `[general] port`, `research_url`,
  `[projects] port`): Research renders them into every page (`render.py` globals `general_url` / `projects_url`, the single-file
  export has no switcher), General's `/api/health` carries `research_url` / `projects_url`, Projects' carries `urls`. After
  changing the switcher, re-render existing pages (`harness render <workdir>`, `harness fixture paper|book`). `/?demo=1` plays a
  sample board in memory: no server writes (it still reads `/api/health` for the switcher; the exports need the live board). **Safety**: the board is one `board.json`; a read that fails (EMFILE, EACCES, I/O) is a 500, never "corrupt" (only unparseable / mis-shaped content is moved aside, and `rev` never goes backwards across that); writers on one data dir take `flock(.lock)`; connections time out after 30 s; a non-loopback `--host` needs `--allow-remote`; Markdown exports escape prose and percent-encode link URLs; an ICS event (deadline or wait) with a time ends 30 min after it starts, as an instant. Changing the board's shape means updating `store.py`, `exports.py`, DESIGN.md,
  `projects.js` and `demo.json` together.
- **Inputs** (`harness/inputs.py`): `ingest` takes any supported file. A PDF is the reference path. An e-book (EPUB, MOBI,
  FB2, XPS) is laid out by PyMuPDF on A4 at 11 pt and then goes down the PDF path unchanged (nav → bookmarks, headings
  matched from them, figures cropped from the layout); its page numbers are the layout's (`meta.json`: `"pages": "reflowed"`).
  A Markdown / text file is converted directly: headings keep their levels (the shallowest becomes level 1 under the
  `# title`), code fences and `$math$` pass through verbatim, images next to the file are copied into `figures/`, and a
  synthetic `[[page N]]` starts at every heading and every ~3,500 characters (`"pages": "synthetic"`), so `slice`, `chunk`
  and source anchors work unchanged. Nothing downstream reads the input file again. `inputs.describe()` is what the upload
  panel and the batch runner call before ingesting (title, page count, chapters).
- **Single-file export** (`harness/export.py`): `harness export <workdir>` renders the page a second time with
  `inline=True` — `render.page_context()` is shared with the site render — and embeds `style.css`, the vendored JS, KaTeX's
  woff2 fonts, the figures and the deck downloads as data: URIs; site navigation is left out (`{% if inline %}` in the
  templates). A first render decides which libraries the page uses so a page without Mermaid does not carry 3.4 MB of it.
  The file is audited with `check_html` and, in the tests, rendered headlessly. `render --inline` and `study --inline` call it.
- **Deck export** (`recall.py`): `render` writes `recall.csv` and `recall-anki.txt` beside every page that shows a deck
  and the deck's bar links them (`download=` names carry the slug). The Anki file is a tab-separated text import with
  file headers (`#separator`, `#html`, `#guid column`, `#tags column`, `#deck`, `#notetype:Basic`): guid `<slug>::<card id>`
  so a re-import updates the same notes, maths rewritten from KaTeX spans to MathJax `\( \)` / `\[ \]`, the hint folded on
  the front, "Taught in" on the back. CSV keeps the Markdown as written. `harness recall <workdir> --export anki|csv`.
- **Batch** (`harness/batch.py`): `harness batch` plans one item per paper and one per chapter (chapters from
  `inputs.describe`), skips items whose `page.json` exists unless `--force`, and runs `harness study` per item as a
  subprocess exactly as the upload panel does (same env, one at a time unless `--parallel`), reading the same report lines
  back. `--via claude` builds `claude -p "/paper …"` with the tool approvals of learner.toml's claude profile.
- **Upgrading existing pages**: `harness upgrade` reports what a generated page is missing (the feature registry lives in
  `harness/upgrade.py`); `/upgrade` runs one agent per missing block and merges it. Adding a feature must never require
  re-running a pipeline — register it in `FEATURES` (detect + agent workflow + merge command + optional mechanical fallback).
- **Concept map** (`--graphs`, opt-in, +1 agent): `page.concept_graph` = nodes (ideas, each `ref`-linked to its card/section)
  + edges (relationships with a written `summary`). Written by the `mapper` agent after assembly, like the deck
  (`harness/graph.py` builds its slim index; `harness graph` merges it), rendered by `harness/graph.py:prepare` + the `concept_graph` macro + the widget in
  `app.js` (layered layout, no library). The pane exists iff the block exists; a legacy Mermaid diagram at placement
  `concept-map` is hidden when it does. `harness graph --derive` gives a bare `depends_on` map for papers, labelled as derived.
- **Portability** (gameplan.md): pipelines ask for a *tier* and an *effort*, never a model id; `learner.toml` profiles resolve
  them per harness (`""` = the harness's default). Structured output is enforced natively where the harness can
  (Claude `--json-schema`, the SDK's tool) and otherwise emulated by the runtime (schema appended, jsonschema validation, one
  repair turn, then `None` — the same contract the JS had). What a harness lacks is *recorded* per call in
  `<workdir>/run/journal.jsonl` (`effort_emulated`, `structured_emulated`), never silently dropped; a harness without web search
  makes the historian mark successors `unconfirmed`. Adding a harness = a `[profiles.<name>]` block (kind `command`) or one
  adapter file — never a change to `harness/pipelines/`. `harness doctor` verifies every flag a profile uses against the
  installed CLI's `--help`; only Claude Code 2.1.251 has been verified from this repo so far.
- **Changing a prompt or the DAG**: edit `harness/pipelines/*.py` (and `harness/agents/*.md` for role text, then `harness emit`)
  **and** make the same change in `.claude/workflows/*.js` — the skills still run the JS, and `tests/test_prompt_parity.py`
  compares every prompt byte for byte while `tests/test_parity.py` pins the call graph; both fail otherwise, which is the point.
- Design: white, research-article look, light by default (dark only via toggle), **monochrome** in all three apps: ink `#111` on white (dark: `#f2f2f2` on `#0c0c0d`); `--accent` is ink, `--accent-soft` a quiet grey, primary buttons are solid ink, links are ink with a fine underline. The only hue is one restrained red (`--c-pitfall`) for wrong answers, errors and pitfalls; status is ink weight (done/mastered = solid ink + ✓, learning = ink outline, upcoming = grey dashed), callout kinds differ by label, icon and rule style, map / deck kinds by grey level (`--g1..--g6`). Matplotlib plots are drawn in the same ink and greys: the prologue (`harness/diagrams.py`) cycles greys with line styles and `render.py:mono_plot` maps a baked SVG's known colours (that cycle, the old one, tab10, the axis greys) to `--plot-*` tokens, so they follow the theme; Mermaid's section / pie / git palettes are greys too (`app.js:mermaidMono`). Flags (`.badge.warn`: solver disagreed, verify) are solid ink with a "!", never a quiet outline. Every control has a hover (firmer ink border, primary lifts 1px) and a press (scale .98) state, 150 ms, only under `(hover: hover)`, no movement under reduced motion; secondary buttons use `--btn-line` (between the hairline and `--ui-line`). `LearnerUI.sound` (app.js) synthesises a soft tick on presses and a chime / low tone for right / wrong answers (Web Audio, no files; a mouse ticks on pointerdown, touch on pointerup, a tick that would land late is dropped); the speaker button in every top bar toggles it (`localStorage['learner-sound']`, on by default). Edit `harness/assets/style.css` / templates, then `uv run harness fixture paper --browser`
  and `... book --browser` and look at `work/fixtures/*/check/*.png`. Re-render existing pages with `harness render`.
- Vendored JS (KaTeX 0.16, highlight.js 11, Mermaid 11) lives in `harness/assets/vendor/`; pages must work offline.
- Playwright Chromium is needed for `--browser`: `uv sync --extra browser && uv run playwright install chromium`.
