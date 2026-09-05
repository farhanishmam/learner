# Learner harness

Turns a PDF into a clean, offline HTML study page. Three front doors: `/paper <file.pdf>`, `/book <file.pdf> --chapter N`
(add `--graphs` for the interactive concept map, `--no-recall` to drop the practice deck), and `/upgrade <workdir>`
(add blocks the harness grew to pages that already exist). In Claude Code they are skills; in Codex / OpenCode they are the
emitted prompts under `.codex/` / `.opencode/`; from any shell they are `uv run harness study` / `uv run harness upgrade --run`.
Deterministic Python does ingest / diagrams / render / check; agents do only the thinking and write `page.json`. Agents never
write HTML. The orchestration lives in `harness/pipelines/*.py` on the runtime in `harness/runtime.py`, and runs on whichever
harness `learner.toml` names (Claude Code headless, Codex CLI, OpenCode, Gemini CLI, the Anthropic SDK, or a mock).
Full design: `plan.md`; portability design: `gameplan.md`. This file is read by every harness (Claude Code via `CLAUDE.md`).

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
uv run harness recall   <workdir> [--index|--derive|--remove]  # active-recall deck: merge parts/recall.json (+render+check);
                                                #   --index writes the recaller's slim index; --derive = deck from glossary + existing questions
uv run harness upgrade  [<workdir>] [--derive] [--json] [--only f,f]  # what existing pages are missing since the harness grew (the /upgrade skill's input)
uv run harness assemble <workdir> [--no-render]  # parts/*.json (+ run.json, crosscut.json) -> page.json, then recompute -> diagrams -> render -> check
uv run harness recompute <workdir> [--only id]   # rerun worked_example_code / example_code; list numbers in the text the script never printed -> recompute.json
uv run harness status   <workdir> [--json]       # what a run left in parts/ and run/ — and whether `harness run --resume` can pick it up
uv run harness fixture  paper|book --browser    # render the hand-written fixture pages (design iteration)
uv run python -m harness.fixtures.build         # regenerate fixture JSON from harness/fixtures/build.py

uv run harness run     <workdir> [--pipeline paper|book|graph|recall] [--depth d] [--graphs] [--no-recall] [--adapter a] [--resume] [--merge]
                                                # the agents, on any harness (portable replacement for the Claude Code Workflow call)
uv run harness study   <pdf> [--type paper|book] [--chapter N|--pages a-b] [--depth d] [--graphs] [--no-recall] [--adapter a] [--browser]
                                                # ingest -> chunk -> run -> check -> report, one command
uv run harness upgrade <workdir> --run [--adapter a]   # add every missing block with agents, any harness (index -> run -> merge)
uv run harness emit    [--harness claude|codex|opencode|all] [--check]   # regenerate .claude/agents, .codex/, .opencode/ from harness/agents/*.md
uv run harness doctor  [--json] [--smoke]       # which harnesses are installed, which flags they really have; --smoke = one tiny real call
uv run --group dev pytest                       # parity tests: call graph + tiers vs plan §6.4, prompts byte-for-byte vs the frozen JS (needs node)
```

`<workdir>` is `work/paper/<slug>` for papers and `work/book/<slug>/chapters/chNN` for book chapters — the directory
that holds `page.json`.

## Layout

- `paper/`, `book/` — input PDFs (drop files here)
- `output/` — the base site: `index.html` (home: all papers + books, built from each page's `card.json`), `assets/`,
  `paper/<slug>/index.html`, `book/<slug>/index.html` + `chNN-*.html`
- `work/` — cache, gitignored, safe to delete; `--force` re-ingests
- `harness/` — Python package: `ingest.py`, `slice.py`, `diagrams.py`, `render.py`, `check.py`, `cli.py`,
  `assemble.py` (parts → page.json), `recompute.py`, `status.py`, `schema/` (+ `schema/parts/` = per-agent-call output
  schemas), `templates/`, `assets/` (style.css, app.js, vendor/), `fixtures/`, `prompts/content-format*.md`
- `harness/agents/*.md` — **the** role prompts (one per role, neutral frontmatter: `capabilities: [read, grep, shell, write, web, fetch]`);
  `harness/pipelines/{paper,book,graph,recall}.py` — the orchestration (ports of the JS workflows, same DAG / batching / tiers);
  `harness/runtime.py` — `agent() / pipeline() / parallel() / phase()` + validation, one repair turn, journal, `--resume`;
  `harness/adapters/` — `claude.py` (headless `claude -p`), `command.py` (any CLI via an argv template), `api.py` (Anthropic SDK +
  `harness/tools.py`), `mock.py`; `harness/config.py` reads `learner.toml`; `harness/emit.py`, `harness/doctor.py`, `harness/study.py`
- `learner.toml` — which adapter runs the agents and how the tiers (`fast` / `mid` / `frontier`) and efforts map per harness
- `.claude/skills/{paper,book,upgrade}/SKILL.md` — Claude Code entry points; `.claude/agents/*.md` — **generated** by `harness emit`
  (do not edit); `.claude/workflows/*.js` — the original Claude Code Workflow scripts, **frozen as the parity oracle** the tests
  compare the Python pipelines against (still runnable from the skills)
- `.codex/prompts/`, `.opencode/{command,agent}/` — generated front doors for Codex CLI and OpenCode (`harness emit --harness all`)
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
- Design: white, research-article look, light by default (dark only via toggle). Edit `harness/assets/style.css` / templates, then `uv run harness fixture paper --browser`
  and `... book --browser` and look at `work/fixtures/*/check/*.png`. Re-render existing pages with `harness render`.
- Vendored JS (KaTeX 0.16, highlight.js 11, Mermaid 11) lives in `harness/assets/vendor/`; pages must work offline.
- Playwright Chromium is needed for `--browser`: `uv sync --extra browser && uv run playwright install chromium`.
