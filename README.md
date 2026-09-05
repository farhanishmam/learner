<h1 align="center">Learner</h1>

<p align="center">
  <b>Turn a paper or a textbook chapter into a verified, offline study page.</b><br>
  Concept cards with worked examples · web-checked lineage · interactive concept map · exercises with blind-verified solutions · a spaced active-recall deck<br>
  <sub>Built as Claude Code agents. The same pipeline runs on Codex CLI, OpenCode, Gemini CLI or the Anthropic API.</sub>
</p>

<p align="center">
  <a href="#quick-start"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white"></a>
  <a href="https://docs.astral.sh/uv/"><img alt="uv" src="https://img.shields.io/badge/packaging-uv-DE5FE9"></a>
  <a href="https://claude.com/claude-code"><img alt="Claude Code" src="https://img.shields.io/badge/runs%20in-Claude%20Code-D97757"></a>
  <a href="#running-on-other-harnesses"><img alt="Also: Codex · OpenCode · Gemini · API" src="https://img.shields.io/badge/also-Codex%20%C2%B7%20OpenCode%20%C2%B7%20Gemini%20%C2%B7%20API-555"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green"></a>
  <a href="#contributing"><img alt="PRs welcome" src="https://img.shields.io/badge/PRs-welcome-brightgreen"></a>
</p>

<p align="center">
  <img src="docs/paper-top.png" alt="A generated study page for the paper 'There Will Be a Scientific Theory of Deep Learning'" width="900">
</p>

```text
/paper attention-is-all-you-need.pdf                       # paper   → output/paper/<slug>/index.html
/book  mathematics-for-machine-learning.pdf --chapter 2    # chapter → output/book/<slug>/ch02-….html
/paper my-paper.pdf --depth deep --graphs                  # two verifier lenses per card + interactive concept map
/upgrade --all                                             # add newly built blocks to pages you already made
```

Drop a PDF in `paper/` or `book/`, run one command, and get a clean, research-article-style page that works
offline and tells you exactly which parts an independent checker could **not** confirm.

<p align="center">
  <a href="#why-this-exists">Why</a> ·
  <a href="#what-you-get">What you get</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#options">Options</a> ·
  <a href="#upgrading-pages-you-already-made">Upgrade</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#how-it-teaches">How it teaches</a> ·
  <a href="#running-on-other-harnesses">Other harnesses</a> ·
  <a href="#cli-reference">CLI</a> ·
  <a href="#status-and-roadmap">Roadmap</a> ·
  <a href="#contributing">Contributing</a>
</p>

---

## Why this exists

Asking a chatbot to "explain this paper" gives you a summary you cannot trust and cannot study from.
Learner is built around three rules that fix that:

1. **Read in pieces, never the whole PDF at once.** The document is split into reading chunks; small agents take
   structured notes on each; every later agent works from the notes plus targeted reads of the exact pages it needs.
   Bounded context per agent means fewer hallucinations and no truncated reads.
2. **Every artefact gets an adversary.** Worked examples are recomputed by a second agent told to *find problems*.
   Historical claims are grounded in the paper's own reference list and confirmed with web search. Exercise
   solutions are re-solved *blind*: the solver never sees the reference answer. Whatever fails is printed on the
   page, never dropped.
3. **Agents never write HTML.** They write schema-validated JSON with Markdown inside. A deterministic Python
   renderer turns it into one consistent design, so tokens go to content, restyling is a CSS edit, and a broken page is
   caught by a validator rather than by you.

## What you get

| Paper page | Book chapter page |
|---|---|
| TL;DR at three levels (ELI-12 / student / expert) · prerequisites with refreshers · big picture · **lineage timeline** (web-checked, each entry with confidence + source) · **concept cards** (intuition → formal → worked example with real numbers → misconceptions → depends-on) · end-to-end walkthrough · results decoded · limitations · self-check questions · glossary · cheat sheet | TL;DR ×3 · prerequisites · chapter overview + map · **one block per subsection** (core idea, structural analogy, step-by-step breakdown, formal treatment in the book's notation, worked examples, pitfalls, quick checks with hidden answers) · **★ / ★★ / ★★★ exercise ladder** with hidden hints and fully worked, blind-verified solutions · summary |
| Figures cropped from the PDF (with page numbers) + generated Mermaid / SVG / matplotlib diagrams | same |
| **Active-recall deck**: one prompt at a time, answered from memory, then self-graded; missed cards return in the session, known cards go quiet for a day, three days, a week, three weeks | same |
| `--graphs`: interactive **concept map**. Click a node for what an idea is, an arrow for how two ideas connect | same |
| Verification notes: unconfirmed lineage, recompute disagreements, uncovered sections, all visible | Verification notes: coverage gaps, solver disagreements, fidelity issues |

<table>
  <tr>
    <td align="center"><b>Concept card</b> — intuition, analogy, formal statement, worked example</td>
    <td align="center"><b>Walkthrough</b> — the whole method once, with every number computed</td>
  </tr>
  <tr>
    <td><img src="docs/concept-card.png" alt="Concept card" width="440"></td>
    <td><img src="docs/walkthrough.png" alt="End-to-end walkthrough with real tensors" width="440"></td>
  </tr>
  <tr>
    <td align="center"><b>Lineage</b> — what it built on, what built on it; every entry web-checked</td>
    <td align="center"><b>Concept map</b> (<code>--graphs</code>) — click nodes and arrows to read</td>
  </tr>
  <tr>
    <td><img src="docs/lineage.png" alt="Lineage timeline with confidence badges" width="440"></td>
    <td><img src="docs/concept-graph.png" alt="Interactive concept map" width="440"></td>
  </tr>
  <tr>
    <td align="center"><b>Book section block</b> — analogy, breakdown, definitions in the book's notation</td>
    <td align="center"><b>Exercises</b> — ★/★★/★★★ ladder, hints hidden, solutions blind-verified</td>
  </tr>
  <tr>
    <td><img src="docs/section-block.png" alt="Book section block" width="440"></td>
    <td><img src="docs/exercises.png" alt="Exercise ladder with verified solutions" width="440"></td>
  </tr>
  <tr>
    <td align="center"><b>Self-check</b> — answers hidden until you try</td>
    <td align="center"><b>Verification notes</b> — what could not be confirmed, shown, never dropped</td>
  </tr>
  <tr>
    <td><img src="docs/self-check.png" alt="Self-check questions" width="440"></td>
    <td><img src="docs/verification.png" alt="Verification notes" width="440"></td>
  </tr>
  <tr>
    <td align="center"><b>Active recall</b> — prompt first, answer only after you commit, then grade yourself</td>
    <td align="center"><b>Between sessions</b> — what is due, what is new, what is resting</td>
  </tr>
  <tr>
    <td><img src="docs/recall.png" alt="An active-recall card with the answer revealed and the three grade buttons" width="440"></td>
    <td><img src="docs/recall-ready.png" alt="The recall deck start panel showing due, new and resting counts" width="440"></td>
  </tr>
</table>

Every page is a self-contained static site: KaTeX, highlight.js and Mermaid are vendored, so `output/` opens from
disk with no network and drops onto any static host if you want to share your library.

## Quick start

**Requirements:** Python 3.12+, [uv](https://docs.astral.sh/uv/), and one agent harness. [Claude Code](https://claude.com/claude-code)
is the verified one; see [Running on other harnesses](#running-on-other-harnesses) for the rest. Chromium (via Playwright)
is optional but recommended: it lets the checker render every page headlessly and catch KaTeX / Mermaid errors before you see them.

```bash
git clone https://github.com/farhanishmam/learner.git
cd learner
uv sync --extra browser && uv run playwright install chromium
```

**In the browser** (the easiest way): start the local server and use the upload panel on the home page.

```bash
uv run harness serve            # opens http://127.0.0.1:8765/
```

Drop a PDF on the big upload icon, say whether it is a paper or a book chapter (chapters are listed from the PDF's
bookmarks), pick a depth, and switch the teaching blocks on or off — every switch has an (i) that explains, in plain
words, what that block is for. The run's log streams into the page and the finished study page is one click away.

![The upload panel](docs/upload.png)

**In Claude Code:** open the folder, drop a PDF into `paper/` or `book/`, and run

```text
/paper attention-is-all-you-need.pdf
/book mathematics-for-machine-learning.pdf --chapter 2
```

**From any shell** (same agents, same prompts; `learner.toml` picks which harness runs them):

```bash
uv run harness study paper/attention-is-all-you-need.pdf --browser
uv run harness study book/mathematics-for-machine-learning.pdf --chapter 2 --browser
```

Then open `output/index.html`. The home page lists every paper and chapter you have generated and updates itself on
each run. Two example PDFs and two finished paper pages ship with the repo, so you can see the result before spending
a token.

## Options

| Flag | What it does |
|---|---|
| `--depth quick` | Noters + one writer. No verification. Fast and cheap, good for triage. |
| `--depth standard` *(default)* | Full pipeline: one explainer/tutor per concept, one verifier per card, blind solver per exercise, web-checked lineage. |
| `--depth deep` | Standard + two verifier lenses per card (fidelity, recompute) with a tiebreaker only when they split, two blind solvers per exercise (a third where the comparer cannot tell), deeper history research, and a completeness critic that patches gaps. |
| `--graphs` | Adds the interactive concept map (one extra agent). On a page that already exists it *only* adds the map, no re-run. |
| `--no-recall` | Turns off the active-recall deck. It is on by default and costs one agent (the `recaller`). |
| `--hide a,b` | Leave blocks out: `recall` / `graphs` skip their agent; every other block (`tldr`, `prereq`, `lineage`, `walkthrough`, `results`, `limitations`, `selfcheck`, `quickcheck`, `exercises`, `diagrams`, `glossary`, `cheatsheet`, `further`, `verification`) is always generated and hidden at render time. What the upload panel's switches send. Change your mind later with `harness render <workdir> --hide …` / `--show all`, no agent involved. |
| `--chapter N` / `--chapter "title"` / `--pages a-b` | Which part of the book to process (uses PDF bookmarks; falls back to page ranges). |
| `--slug name` | Override the output folder name. |
| `--force` | Re-ingest and ignore an earlier run's parts. |

Agent counts, measured by dry run on a paper with 8 concepts and a chapter with 9 sections / 8 exercises
(pinned by the test suite):

| depth | paper | book chapter |
|---|---|---|
| quick | 3 | 5 |
| standard | 26 | 41 |
| deep | 35 | 58 |

Counts include the `recaller`; `--graphs` adds one more, `--no-recall` takes one away. Mechanical work is batched and
run on cheaper models (note-taking on Haiku, diagrams on Sonnet, four cards per diagrammer); the quality-critical
agents, one explainer per concept, one tutor per subsection, one verifier per card, one blind solver per exercise,
are deliberately never batched.

## Upgrading pages you already made

New blocks should not cost you a re-run of a page whose examples are already verified. `/upgrade` adds them in place:

```bash
uv run harness upgrade                  # what every page under work/ is missing, and the commands that would add it
```
```text
/upgrade work/paper/attention-is-all-you-need     # add every missing block to one page
/upgrade --all --only recall                      # just the decks, everywhere
```

One agent per missing block, then a deterministic merge, re-render and re-check. `harness upgrade --derive` builds the
mechanical fallback instead (a deck from the glossary, a map from the cards' *depends on* lists): instant, free, and
labelled as derived on the page. The feature registry lives in [`harness/upgrade.py`](harness/upgrade.py); adding a
feature there is what makes it upgradable.

The *Attention Is All You Need* page in `output/` was generated before the concept map and the recall deck existed.
Both were added to it afterwards through `/upgrade`, one agent each, no re-run.

## How it works

```mermaid
flowchart LR
    PDF([PDF]) --> ingest[ingest · slice · chunk<br/>PyMuPDF, deterministic]
    ingest --> notes[Notes<br/>one noter per chunk]
    notes --> spine[Interpret<br/>reader builds the spine]
    spine --> explain[Explain / Teach<br/>one agent per concept or subsection]
    explain --> verify[Verify<br/>recompute · fidelity · coverage]
    verify --> extra[Diagram · Research · Exercises<br/>diagrammer · historian · blind solvers]
    extra --> assemble[Assemble<br/>page.json]
    assemble --> deck[Deck · Map<br/>recaller · mapper]
    deck --> render[diagrams · render · check<br/>Python, deterministic]
    render --> HTML([offline HTML])
```

The split is strict: **Python does everything that can be done without thinking, the model does only the thinking.**

| Layer | Where | Job |
|---|---|---|
| Front doors | `.claude/skills/*/SKILL.md` (Claude Code), `.codex/prompts/*.md` (Codex CLI), `.opencode/command/*.md` (OpenCode), `uv run harness study` (any shell) | `/paper`, `/book`, `/upgrade`: parse flags, run ingest, launch the pipeline, run the browser check, report. |
| Pipelines | `harness/pipelines/{paper,book,graph,recall}.py` on `harness/runtime.py` | Deterministic orchestration: which agents run, in what phase, at which tier, with which JSON schema enforced on their output. `.claude/workflows/*.js` is the original Claude Code version, kept frozen as the parity oracle the tests compare against. |
| Adapters | `harness/adapters/*.py` + `learner.toml` | One agent call = one non-interactive process on the harness you have: `claude -p`, `codex exec`, `opencode run`, `gemini -p`, the Anthropic SDK, or a mock. |
| Agents | `harness/agents/*.md` (source; `.claude/agents/` and `.opencode/agent/` are generated from it) | Twelve roles, one prompt each: `noter`, `reader`, `explainer`, `tutor`, `historian`, `diagrammer`, `exercise-writer`, `solver`, `verifier`, `mapper`, `recaller`, `assembler`. |
| Harness | `harness/` (Python) | `ingest` (text + caption-anchored figure crops), `slice` (chapters from bookmarks), `chunk`, `diagrams` (runs plot scripts, lints Mermaid/SVG), `assemble` (parts → `page.json`), `recompute` (re-runs every worked example's script), `render` (Jinja2 + markdown-it → HTML), `check` (schema · content rules · HTML audit · headless Chromium), `graph` and `recall` (concept-map / deck merge), `upgrade` (what an existing page is missing). |
| Contract | `harness/schema/*.schema.json`, `harness/prompts/content-format*.md` | What a page *is*. Markdown-in-JSON with `:::callout` containers and `$math$`. The core file is read by every agent; each block's rules (figures, diagrams, lineage, graph, recall) live in their own file, read only by the role that produces the block. |

### What "verified" means here

- **Worked examples**: every card carries the script that produced its numbers. `harness recompute` reruns it and lists
  any number in the text the script never printed; a verifier then re-derives the example against the source.
  Disagreements trigger a revision and a recheck. In `deep`, two verifiers with different lenses check every card and a
  third breaks a split.
- **Lineage**: the historian starts from the paper's own reference list, then confirms each entry with web search.
  Every entry carries `confidence` and a `source`; anything unconfirmed gets a visible badge.
- **Exercises**: a blind solver gets only the problem statement and solves it independently (executing code when it
  can); a comparer checks it against the reference solution. Solutions that agree are badged *verified*; the rest are
  shown as disagreements.
- **Coverage**: every subsection of a chapter must be taught; every uncovered section is listed on the page.
- **Recall cards**: every concept or section must be covered by a card, answers must stay short and checkable, no card
  may repeat a question the page already asks, and every number in an answer is one the agent executed.
- **Rendering**: `harness check` validates the JSON against the schema, audits the HTML, renders it in Chromium and
  turns KaTeX / Mermaid / console errors into issues the assembler must fix before the page ships, including a deck
  that fails to start or a map that fails to lay out.

## How it teaches

A page is not a summary with decoration. Each block exists to do one job that reading alone does badly, and the
pipeline is built so that job actually gets done: a concept card without a worked example, a section without an
analogy, or a chapter with an uncovered subsection fails `harness check`.

| Method | On the page | Why it is there |
|---|---|---|
| **Retrieval practice** | The active-recall deck: one prompt at a time, nothing revealed until you commit to an answer | Pulling a fact out of memory is what strengthens it. Re-reading produces the feeling of knowing without the knowing |
| **Spaced repetition** | Grade yourself *missed / hard / got it*; a card you know goes quiet for 1 → 3 → 7 → 21 days, a card you miss comes back before you leave (Leitner boxes in `localStorage`) | The review that costs least is the one that lands just before you would have forgotten |
| **Interleaving, mixed kinds** | The deck is shuffled across concepts and must mix `definition`, `formula`, `why`, `compute`, `compare`, `predict` and `cloze` cards | Mixed practice is harder in the moment and remembered better. The kind tells you what to retrieve: state it, run it, contrast it, predict it |
| **Generation before feedback** | `predict` cards ("what happens if you delete the positional encodings?") and predict-then-run quick checks | Committing to a wrong answer first makes the correction stick |
| **Worked examples, every step shown** | Every concept card ends in a fully computed example with real numbers (a 3-token sentence, an actual 3×3 matrix) plus one end-to-end walkthrough; a verifier recomputes them | A complete solution teaches a novice more than struggling unaided; a skipped step is where the learning stops |
| **Faded guidance, graduated difficulty** | Exercises reveal a hint first, the solution second; ★ warm-up → ★★ practice → ★★★ stretch, each mapped to the sections it uses | Support that fades as you improve. The ladder ends with you doing the work |
| **Concept mapping** | The interactive map: nodes are the ideas, every arrow carries a written explanation of *how* the two connect and what breaks if the link is cut | Expertise is the graph, not the list. The edges are the part a summary never gives you |
| **Advance organisers, prior knowledge** | TL;DR at three levels, the big picture before any mechanism, a chapter map, a one-paragraph refresher per prerequisite | A frame to hang details on, built before the details arrive |
| **Analogies and named misconceptions** | One part-for-part analogy per concept or subsection; "Common misconceptions" and "Pitfalls" stated outright | An analogy that maps structure transfers reasoning. A wrong prior survives being ignored; it has to be named to be replaced |
| **Dual coding, traceability** | Diagrams drawn for the idea, figures cropped from the source, math **and** code **and** prose for one object; every block anchored to `p. 4 · §3.2.1 · eq. 1` | Two representations of one idea store better than one. The page is a way into the paper, never a replacement for it |
| **Honest uncertainty** | Verification notes: recompute disagreements, unconfirmed history, uncovered sections, solver disagreements, printed on the page | Studying from something that hides its own error rate teaches false confidence |

The full definitions, with where each element lives, which agent produces it and which rule enforces it, are in
[`research_scope.md`](research_scope.md).

## Running on other harnesses

The thinking half is not tied to Claude Code. The pipelines ask for an abstract *tier* (`fast` / `mid` / `frontier`) and
*effort*, and `learner.toml` says which harness runs the agents and how those map onto it:

| adapter | how an agent runs | structured output | effort | status |
|---|---|---|---|---|
| `claude` | headless `claude -p --json-schema … --effort …` per agent | native | native | **verified** on Claude Code 2.1.251 (`harness doctor --smoke`) |
| `codex` | `codex exec` per agent, argv template in `learner.toml` | native if `--output-schema` exists, else emulated | `model_reasoning_effort` | written from the documented CLI; not exercised yet (`harness doctor` checks every flag) |
| `opencode` | `opencode run --agent <role>` per agent, roles from `.opencode/agent/` | emulated | none (recorded) | same |
| `gemini` | `gemini -p` per agent | emulated | none (recorded) | same |
| `api` | Anthropic SDK + local tools (`harness/tools.py`), no CLI at all | native (a tool) | thinking budget (recorded) | `uv sync --extra api`; needs `ANTHROPIC_API_KEY` |
| `mock` | canned schema-valid answers | – | – | drives the parity tests |

"Emulated" means the runtime appends the schema to the prompt, validates the reply with jsonschema and allows one repair
turn, then gives up on that call exactly as the Claude Code version did. Whatever a harness lacks is recorded per call in
`<workdir>/run/journal.jsonl` (`effort_emulated`, `structured_emulated`), never silently dropped; a harness without web
search makes the historian mark successors `unconfirmed`, which the page already renders honestly.

```bash
uv run harness doctor                       # what is installed, which flags each profile really has, native vs emulated
uv run harness doctor --smoke               # one tiny real call through the configured adapter (a few cents)
uv run harness study paper/x.pdf --depth standard --browser            # any shell: ingest -> chunk -> agents -> check -> report
uv run harness study book/y.pdf --chapter 2 --adapter codex            # pick a profile per run (or LEARNER_ADAPTER=codex)
uv run harness run work/paper/x --pipeline recall --merge              # one block on an existing page
uv run harness upgrade --run                                           # every missing block on every page
uv run harness run work/paper/x --resume                               # replay unchanged calls after an interruption
uv run harness emit --harness all                                      # regenerate .claude/agents, .codex/, .opencode/ from harness/agents/*.md
uv run --group dev pytest                                              # parity: agent counts, tiers, every prompt byte-for-byte vs the frozen JS
```

Adding a harness is a `[profiles.<name>]` block with `kind = "command"` (an argv template) or one adapter file, never a
change to the pipelines. The design and its acceptance tests are in [`gameplan.md`](gameplan.md).

## CLI reference

Everything deterministic is a CLI, useful for hacking on the design or plugging in your own agent runtime.

<details>
<summary>All <code>uv run harness</code> commands</summary>

```bash
uv run harness ingest    <pdf> --type paper|book [--slug s] [--force]   # -> work/<type>/<slug>/{source.md,toc.json,figures/}
uv run harness slice     work/book/<slug> --chapter N|"title"|--pages a-b
uv run harness chunk     <workdir>            # reading chunks -> chunks/*.md + chunks.json
uv run harness diagrams  <workdir>            # run plot scripts, lint mermaid/svg
uv run harness assemble  <workdir> [--no-render]   # parts/*.json -> page.json, then recompute -> diagrams -> render -> check
uv run harness recompute <workdir> [--only id]     # rerun worked-example scripts; list numbers the script never printed
uv run harness render    <workdir> [--hide a,b|--show a,b|all]   # page.json -> output/…html (+ book index + home page); flip which blocks show
uv run harness check     <workdir> --browser  # schema + content + html + Chromium render, screenshots in <workdir>/check/
uv run harness graph     <workdir> [--index|--derive|--remove]   # the concept map
uv run harness recall    <workdir> [--index|--derive|--remove]   # the active-recall deck
uv run harness upgrade   [<workdir>] [--json|--derive|--run]     # what existing pages are missing since the harness grew
uv run harness status    <workdir> [--json]   # what a run left on disk, and whether --resume can pick it up
uv run harness run       <workdir> [--pipeline paper|book|graph|recall] [--depth d] [--graphs] [--no-recall] [--adapter a] [--resume] [--merge]
uv run harness study     <pdf> [--type paper|book] [--chapter N|--pages a-b] [--depth d] [--graphs] [--no-recall] [--hide a,b] [--adapter a] [--browser]
uv run harness serve     [--port 8765] [--out output] [--no-open]   # the library + upload panel at http://127.0.0.1:8765/ (localhost only)
uv run harness emit      [--harness claude|codex|opencode|all] [--check]
uv run harness doctor    [--json] [--smoke]
uv run harness fixture   paper|book --browser # render the hand-written fixture pages (design iteration)
```

`<workdir>` is `work/paper/<slug>` or `work/book/<slug>/chapters/chNN`, the directory holding `page.json`.
`work/` is a cache; delete it freely.

</details>

<details>
<summary>Project layout</summary>

```
paper/  book/            input PDFs
output/                  the site: index.html + assets/ + paper/<slug>/ + book/<slug>/
work/                    cache (gitignored)
harness/                 Python: ingest · slice · chunk · diagrams · assemble · recompute · render · check · graph · recall · upgrade
                         · prefs (the block catalogue + <workdir>/prefs.json) · serve (the upload panel's server),
                         schema/ (+ parts/), templates/, assets/, prompts/
harness/agents/          one prompt per role (the source; .claude/agents and .opencode/agent are generated from it)
harness/pipelines/       paper · book · graph · recall: the orchestration, on harness/runtime.py
harness/adapters/        claude · command (codex, opencode, gemini, …) · api · mock
learner.toml             which adapter runs the agents; model tier + effort map per harness
tests/                   parity tests (mock call graph vs plan §6.4; prompts vs the frozen JS via node)
.claude/                 skills (/paper, /book, /upgrade), generated agents, frozen workflows (the parity oracle)
.codex/ .opencode/       generated front doors for Codex CLI and OpenCode
plan.md                  full design, decision log, quality bar
gameplan.md              portability design + status: running the same pipeline on other agent harnesses
research_scope.md        the education elements: each learning method, where it lives, which agent and rule enforce it
```

</details>

## Status and roadmap

Early but real. The paper pipeline has produced the two pages in `output/` (one at `quick`, one at `deep`); the book
pipeline is implemented end to end and its render path is exercised with fixture content, but expect prompt tuning as
more documents go through it. The harness surfaces every schema, diagram and render failure so the assembler can fix
them in-loop. The parity tests (63, run with `uv run --group dev pytest`) pin the agent counts and compare every prompt
byte for byte against the frozen Claude Code workflows.

- [x] Run the same pipeline on other harnesses: Python runtime + adapters, parity-tested against the frozen workflows.
      The Claude Code adapter is verified end to end; the Codex / OpenCode / Gemini profiles and the direct-API adapter
      are written but await a run on a machine that has them (see `gameplan.md` §9)
- [x] Add new blocks to existing pages without a re-run (`/upgrade`)
- [ ] `--inline` single-file export
- [ ] Anki / CSV export of the recall deck (the cards are already in `page.recall`)
- [ ] Batch runner (`claude -p "/paper …"` over a folder)
- [ ] EPUB / Markdown input

## Contributing

Issues and PRs are welcome, especially sample PDFs that break `ingest` (two-column layouts, margin notes, scanned
pages), prompt improvements for a role, and design fixes.

- **Design changes:** edit `harness/assets/style.css` or `harness/templates/`, then
  `uv run harness fixture paper --browser` and `uv run harness fixture book --browser` and look at
  `work/fixtures/*/check/*.png`. Re-render existing pages with `uv run harness render <workdir>`.
- **Format changes:** update `harness/prompts/content-format*.md` and the schema together; they are the one document
  every agent reads.
- **Prompt or DAG changes:** edit `harness/pipelines/*.py` (and `harness/agents/*.md` for role text, then
  `uv run harness emit`) **and** make the same change in `.claude/workflows/*.js`. The parity tests fail otherwise,
  which is the point.
- **New agent:** give it a `parts/*.json` file to write to and teach `harness/assemble.py` where it goes; the assembler
  agent authors only `parts/crosscut.json`, `harness assemble` stitches the rest.
- **New page block:** schema + renderer + a merge command, then register it in `FEATURES` in `harness/upgrade.py` so
  `/upgrade` can add it to pages that already exist. A feature that needs a full re-run is not finished.

Conventions are in [`AGENTS.md`](AGENTS.md) (read by every harness; `CLAUDE.md` points at it); the full design and
quality bar are in [`plan.md`](plan.md).

## License

[MIT](LICENSE).

---

<p align="center">If this saves you an afternoon with a paper, a ⭐ helps others find it.</p>
