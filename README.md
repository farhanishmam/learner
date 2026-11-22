<h1 align="center">Learner</h1>

<p align="center">
  <i>Three apps, one harness: <b>Learner Research</b> turns a paper or a book chapter into a verified study page;
  <b><a href="#learner-general-a-tutor-for-any-topic">Learner General</a></b> is a chat tutor for any topic;
  <b><a href="#learner-projects-a-board-for-your-research-projects">Learner Projects</a></b> is a board for the papers you are writing.</i>
</p>

<p align="center">
  <b>Learner Research: turn a paper or a textbook chapter into a verified, offline study page.</b><br>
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

Learner Research reads a document in pieces, has a second agent try to break every worked example, lineage claim and
exercise solution, and renders the result as a static page that opens from disk. Whatever an independent checker could
**not** confirm is printed on the page, never dropped. Everything below up to
[Learner General](#learner-general-a-tutor-for-any-topic) is about Research.

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#what-you-get">What you get</a> ·
  <a href="#why-this-exists">Why</a> ·
  <a href="#options">Options</a> ·
  <a href="#upgrading-pages-you-already-made">Upgrade</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#how-it-teaches">How it teaches</a> ·
  <a href="#learner-general-a-tutor-for-any-topic">Learner General</a> ·
  <a href="#running-on-other-harnesses">Other harnesses</a> ·
  <a href="#contributing">Contributing</a>
</p>

---

## Quick start

(Learner Research. For the chat tutor, jump to [Learner General](#learner-general-a-tutor-for-any-topic).)

You need Python 3.12+, [uv](https://docs.astral.sh/uv/) and [Claude Code](https://claude.com/claude-code)
(or [another harness](#running-on-other-harnesses)). Chromium is optional; with it the checker renders every page
headlessly and catches KaTeX / Mermaid errors before you see them.

```bash
git clone https://github.com/farhanishmam/learner.git && cd learner
uv sync --extra browser && uv run playwright install chromium
```

Then pick a front door:

| | |
|---|---|
| **Browser** | `uv run harness serve` opens the upload panel at `http://127.0.0.1:8765/`. Drop a PDF, EPUB or Markdown file, say paper or chapter, pick a depth. |
| **Claude Code** | Put the file in `paper/` or `book/`, then `/paper x.pdf` or `/book y.pdf --chapter 2`. |
| **Any shell** | `uv run harness study paper/x.pdf --browser`, or `uv run harness batch paper/ book/` for a folder. |

Open `output/index.html`. Two finished paper pages ship with the repo, so you can see the result before spending a token.

![The upload panel](docs/upload.png)

While the server runs, every page answers questions: highlight a term or a sentence, click **Ask about …**, and one
short call on the same harness replies, grounded in the passage, its concept card and the page's glossary.

## What you get

One study page per paper or chapter. A **paper page** has a TL;DR at three levels, prerequisites with refreshers, a
web-checked lineage timeline, one concept card per idea (intuition → formal → worked example with real numbers →
misconceptions), an end-to-end walkthrough, results decoded, limitations, self-check, glossary and cheat sheet. A
**chapter page** teaches one block per subsection (core idea, analogy, breakdown, the book's notation, worked examples,
pitfalls, quick checks) and ends in a ★ / ★★ / ★★★ exercise ladder with blind-verified solutions. Both carry figures
cropped from the source, generated diagrams, an active-recall deck, an optional concept map, and verification notes.

<table>
  <tr>
    <td align="center"><b>Concept card</b> — intuition, formal statement, worked example</td>
    <td align="center"><b>Walkthrough</b> — the whole method once, every number computed</td>
  </tr>
  <tr>
    <td><img src="docs/concept-card.png" alt="Concept card" width="440"></td>
    <td><img src="docs/walkthrough.png" alt="End-to-end walkthrough with real tensors" width="440"></td>
  </tr>
  <tr>
    <td align="center"><b>Lineage</b> — what it built on, what built on it; web-checked</td>
    <td align="center"><b>Concept map</b> (<code>--graphs</code>) — click nodes and arrows to read</td>
  </tr>
  <tr>
    <td><img src="docs/lineage.png" alt="Lineage timeline with confidence badges" width="440"></td>
    <td><img src="docs/concept-graph.png" alt="Interactive concept map" width="440"></td>
  </tr>
  <tr>
    <td align="center"><b>Book section</b> — analogy, breakdown, the book's own notation</td>
    <td align="center"><b>Exercises</b> — hints hidden, solutions blind-verified</td>
  </tr>
  <tr>
    <td><img src="docs/section-block.png" alt="Book section block" width="440"></td>
    <td><img src="docs/exercises.png" alt="Exercise ladder with verified solutions" width="440"></td>
  </tr>
  <tr>
    <td align="center"><b>Self-check</b> — answers hidden until you try</td>
    <td align="center"><b>Verification notes</b> — what could not be confirmed</td>
  </tr>
  <tr>
    <td><img src="docs/self-check.png" alt="Self-check questions" width="440"></td>
    <td><img src="docs/verification.png" alt="Verification notes" width="440"></td>
  </tr>
  <tr>
    <td align="center"><b>Active recall</b> — answer from memory, then grade yourself</td>
    <td align="center"><b>Between sessions</b> — due, new, resting</td>
  </tr>
  <tr>
    <td><img src="docs/recall.png" alt="An active-recall card with the answer revealed and the three grade buttons" width="440"></td>
    <td><img src="docs/recall-ready.png" alt="The recall deck start panel showing due, new and resting counts" width="440"></td>
  </tr>
</table>

Pages are a self-contained static site (KaTeX, highlight.js and Mermaid are vendored): `output/` opens from disk and
drops onto any static host. The deck downloads as an Anki file or CSV, and `uv run harness export <workdir>` folds a
page into a single HTML file for mailing or reading on a phone.

## Why this exists

Asking a chatbot to "explain this paper" gives you a summary you cannot trust and cannot study from. Three rules fix that:

1. **Read in pieces.** The document is chunked; small agents take notes on each chunk; every later agent works from
   the notes plus targeted reads of the exact pages it needs. Bounded context means fewer hallucinations.
2. **Every artefact gets an adversary.** Worked examples are recomputed by an agent told to *find problems*, lineage is
   grounded in the paper's references and confirmed by web search, exercise solutions are re-solved *blind*.
3. **Agents never write HTML.** They write schema-validated JSON; deterministic Python renders it. Tokens go to
   content, restyling is a CSS edit, and a broken page is caught by a validator rather than by you.

## Options

| Flag | What it does |
|---|---|
| `--depth quick` | Noters + one writer, no verification. Fast and cheap, good for triage. |
| `--depth standard` *(default)* | One explainer / tutor per concept, one verifier per card, a blind solver per exercise, web-checked lineage. |
| `--depth deep` | Two verifier lenses per card with a tiebreaker when they split, two blind solvers per exercise, deeper history, a completeness critic. |
| `--graphs` | Adds the interactive concept map (one extra agent). On an existing page it only adds the map. |
| `--no-recall` | Skips the active-recall deck (on by default, one agent). |
| `--hide a,b` | Leaves blocks out. Everything but `recall` / `graphs` is still generated and only hidden at render time; flip it later with `harness render <workdir> --show all`. |
| `--chapter N` / `--chapter "title"` / `--pages a-b` | Which part of the book to process (from bookmarks or headings; page ranges as fallback). |
| `--inline` | Also write the page as one self-contained HTML file under `output/export/`. |
| `--slug name` / `--force` | Override the output folder name / re-ingest and ignore an earlier run's parts. |

`harness batch` takes the same options, runs one `harness study` per document (every chapter of a book by default),
skips pages that already exist and prints a table. Agent counts per depth are in
[harness/pipelines/](harness/pipelines/README.md).

## Upgrading pages you already made

New blocks never cost a re-run of a page whose examples are already verified:

```bash
uv run harness upgrade      # what every page under work/ is missing
```
```text
/upgrade --all              # add it: one agent per missing block, then a deterministic merge, re-render, re-check
```

`harness upgrade --derive` builds the free mechanical fallback instead (a deck from the glossary, a map from the cards'
*depends on* lists), labelled as derived on the page. The *Attention Is All You Need* page in `output/` got both its
concept map and its deck this way, one agent each.

## How it works

```mermaid
flowchart LR
    PDF([PDF · EPUB · Markdown]) --> ingest[ingest · slice · chunk<br/>PyMuPDF, deterministic]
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

**Python does everything that can be done without thinking; the model does only the thinking.** Each folder has its
own README with the detail:

| Folder | What lives there |
|---|---|
| [harness/](harness/README.md) | The Python package: ingest, chunk, diagrams, assemble, recompute, render, export, check, serve. The full CLI reference and the developer notes. |
| [harness/pipelines/](harness/pipelines/README.md) | The orchestration: which agents run, in what phase, at which tier, with which schema. Agent counts per depth and what "verified" means. |
| [harness/agents/](harness/agents/README.md) | One prompt per role, fourteen roles. The source that `.claude/agents/` and `.opencode/agent/` are generated from. |
| [harness/general/](harness/general/README.md) | Learner General: the chat tutor's server, session store, turn merge, schema, catalogue and front end. [DESIGN.md](harness/general/DESIGN.md) is its spec. |
| [harness/projects/](harness/projects/README.md) | Learner Projects: the research project board's server, board store (atomic, backed up), exports (Markdown, iCalendar, JSON) and front end. [DESIGN.md](harness/projects/DESIGN.md) is its spec. |
| [harness/adapters/](harness/adapters/README.md) | How one agent call becomes one process on Claude Code, Codex, OpenCode, Gemini or the Anthropic SDK. |
| [.claude/](.claude/README.md) | The `/paper`, `/book`, `/upgrade` skills and the frozen workflows the tests compare against. |
| [output/](output/README.md) | The generated site and how to host or export it. |
| [tests/](tests/README.md) | What the suite pins, without calling a model. |
| `paper/`, `book/` | Your input documents. `work/` is a gitignored cache, safe to delete. `data/` (also gitignored) holds what you keep — the tutor's sessions, every highlight-and-ask question and answer, and the project board (`data/projects/`, with daily backups); it is not a cache, so back it up and never delete it to clean up. |
| [plan.md](plan.md), [gameplan.md](gameplan.md), [research_scope.md](research_scope.md) | The full design, the portability design, and the learning science behind each block. |

## How it teaches

Each block does one job that reading alone does badly, and `harness check` fails a page that skips it:

- **Retrieval practice and spacing.** The deck shows a prompt, nothing else, until you commit. Grade yourself and a
  known card goes quiet for 1 → 3 → 7 → 21 days; a missed one comes back before you leave.
- **Interleaving.** The deck mixes definition, formula, why, compute, compare, predict and cloze cards across concepts.
- **Worked examples, every step shown.** Every concept card ends in a computed example with real numbers; a verifier
  recomputes it.
- **Faded guidance.** Exercises reveal a hint first and the solution second, from ★ warm-up to ★★★ stretch.
- **Concept mapping.** Every arrow in the map carries a written explanation of how two ideas connect.
- **Advance organisers and analogies.** TL;DR at three levels, the big picture before any mechanism, one structural
  analogy per concept, misconceptions named outright.
- **Honest uncertainty.** Recompute disagreements, unconfirmed history and uncovered sections are printed on the page.

The definitions, with where each element lives and which agent and rule enforce it, are in
[research_scope.md](research_scope.md).

## Learner General: a tutor for any topic

The second app. No document needed: name a topic and a tutor teaches it to you in a chat.

1. **Interview.** A short stack of question cards: your goal, what you already know (a scale), a probe in your own
   words, which of 20 learning tools help you, how much time you have.
2. **Plan.** A route of 3–7 one-idea chunks, each with minutes and the tools it uses. Start it, or ask for it shorter.
3. **Teach.** One chunk per turn, with the tools you picked: analogies, Mermaid or SVG diagrams, interactive
   visualizations (small sandboxed widgets with sliders), worked examples revealed a step at a time, a quick check,
   flashcards you can export to Anki, and a **knowledge map** that marks ideas mastered, learning or upcoming as you go.
   After a wrong answer you choose: move on, or have it gone over again. The next chunk is written in the background
   while you read, so moving on is usually instant, and you can interrupt with a question at any point.
4. **Wrap-up.** A cheat sheet, the traps, and your deck.

Nothing is lost: every session is saved on your computer after each turn (the header says *Saved*). The **Save** menu
in the top bar takes it away: **the whole lesson as one HTML file** that opens offline (the turns with their diagrams,
widgets and checks, plus the map, plan, deck and notes, read-only), **study notes in Markdown** (Obsidian-friendly, maths
as `$…$`), the flashcards for Anki or as CSV, or a link back to the session. **Save map & cheat sheet to library** puts
the lesson's knowledge map (mastered / learning / upcoming kept) and its wrap-up cheat sheet on a page in your Research
library, listed on its home under *Topics*; saving again brings that page up to date. In the session list you can pin a session
to the top, rename it, and undo a delete. All three apps share one black-and-white look (plots and diagrams included), with
hover and press states on every control and an optional soft click sound (the speaker button in the top bar).

```bash
uv run harness general                  # http://127.0.0.1:8766/, localhost only
uv run harness general --adapter mock   # the whole app on scripted turns: no model calls, free
#   http://127.0.0.1:8766/?demo=1       # a scripted Bayes' theorem session, no server calls at all
```

Every turn is one tool-less call on whichever harness `learner.toml` names. The `[general]` section sets the models:
**Opus at high effort** (the frontier tier, the Claude Code CLI's default model) for the plan and the teaching, **Sonnet
at high effort** (the mid tier) for the interview turn, which only writes questions. Sessions are JSON under `data/general/` (kept, unlike the `work/` cache). The top bar switches
between the three apps. Details, the API and the merge rules are in [harness/general/](harness/general/README.md) and its
[DESIGN.md](harness/general/DESIGN.md).

## Learner Projects: a board for your research projects

A whiteboard with **one card per project**, stacked down the page (a toggle lays them out as kanban columns instead). Each card
carries the project's name, its venue, links (Overleaf, GitHub, anything else) and, optionally, the collaborators on it. Its
**dates** are every deadline it has to meet (abstract, submission, rebuttal) and every answer it is waiting for (reviews, the
decision), with a countdown that always names the next one. Then come the action items that get it submitted: a to-do list
where every item can name who is on it (you or a collaborator) and a date. Beside each list runs a quiet vertical line from
the project's start to its last date. It fills with ink as the days pass, with every date and each item's day marked on it, so
one glance shows what is coming next. A thin horizon strip above the board puts every project's next event on one axis, and a
**My tasks** tab lists what is assigned to you across the projects, by date. Same black-and-white look as the other two apps; no
model calls.

```bash
uv run harness projects                 # http://127.0.0.1:8768/, localhost only
#   http://127.0.0.1:8768/?demo=1       # a sample board in memory, nothing saved
```

The board is one JSON file under `data/projects/` (kept, unlike the `work/` cache), written atomically with a dated backup
each day and an Undo for deletes. The Export menu gives a Markdown checklist, an iCalendar file (every deadline and wait, and
open items with dates) and the JSON backup. Details and the API are in [harness/projects/](harness/projects/README.md) and its
[DESIGN.md](harness/projects/DESIGN.md).

## Running on other harnesses

The pipelines ask for an abstract *tier* (`fast` / `mid` / `frontier`) and *effort*; `learner.toml` says which harness
runs the agents and how those map onto it. What a harness lacks (structured output, effort, web search) is emulated or
recorded per call, never silently dropped.

| adapter | runs agents as | status |
|---|---|---|
| `claude` | headless `claude -p` | **verified** on Claude Code 2.1.251 |
| `codex`, `opencode`, `gemini` | `codex exec`, `opencode run`, `gemini -p` | written from the documented CLIs, not exercised yet |
| `api` | Anthropic SDK with local tools, no CLI | `uv sync --extra api`, needs `ANTHROPIC_API_KEY` |

```bash
uv run harness doctor --smoke                            # what is installed, which flags are real, one tiny test call
uv run harness study book/y.pdf --chapter 2 --adapter codex   # pick a profile per run (or LEARNER_ADAPTER=codex)
```

Details, including how to add a harness, are in [harness/adapters/](harness/adapters/README.md) and
[gameplan.md](gameplan.md).

## Contributing

Issues and PRs are welcome, especially PDFs that break `ingest` (two-column layouts, margin notes, scanned pages),
EPUBs whose navigation `slice` misreads, prompt improvements for a role, and design fixes. Developer notes (design,
format, prompt and DAG changes, adding an agent or a block) are in [harness/README.md](harness/README.md); the
conventions every harness reads are in [AGENTS.md](AGENTS.md). Run `uv run --group dev pytest` before opening a PR.

## License

[MIT](LICENSE).

---

<p align="center">If this saves you an afternoon with a paper, a ⭐ helps others find it.</p>
