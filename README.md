<h1 align="center">Learner</h1>

<p align="center">
  <b>Turn any paper or textbook chapter into a verified, offline study page — from inside Claude Code.</b><br>
  Concept cards with worked examples · web-checked lineage · interactive concept map · exercises with blind-verified solutions
</p>

<p align="center">
  <a href="#quick-start"><img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776AB?logo=python&logoColor=white"></a>
  <a href="https://docs.astral.sh/uv/"><img alt="uv" src="https://img.shields.io/badge/packaging-uv-DE5FE9"></a>
  <a href="https://claude.com/claude-code"><img alt="Claude Code" src="https://img.shields.io/badge/runs%20in-Claude%20Code-D97757"></a>
  <a href="#license"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green"></a>
  <a href="#contributing"><img alt="PRs welcome" src="https://img.shields.io/badge/PRs-welcome-brightgreen"></a>
</p>

<p align="center">
  <img src="docs/paper-top.png" alt="A generated study page for the paper 'There Will Be a Scientific Theory of Deep Learning'" width="900">
</p>

```text
/paper attention-is-all-you-need.pdf                       # paper → output/paper/<slug>/index.html
/book  mathematics-for-machine-learning.pdf --chapter 2    # one chapter → output/book/<slug>/ch02-….html
/paper my-paper.pdf --depth deep --graphs                  # 3-vote verification + interactive concept map
```

Drop a PDF in `paper/` or `book/`, run one command, and get a clean, white, research-article-style page that
works offline, in light and dark mode, and tells you exactly which parts an independent checker could **not**
confirm.

---

## Why this exists

Asking a chatbot to "explain this paper" gives you a summary you cannot trust and cannot study from.
Learner is built around three rules that fix that:

1. **Read in pieces, never the whole PDF at once.** The document is split into reading chunks; small agents take
   structured notes on each; every later agent works from the notes plus targeted reads of the exact pages it needs.
   Bounded context per agent means fewer hallucinations and no truncated reads.
2. **Every artefact gets an adversary.** Worked examples are recomputed by a second agent told to *find problems*.
   Historical claims are grounded in the paper's own reference list and confirmed with web search. Exercise
   solutions are re-solved *blind* — the solver never sees the reference answer. Whatever fails is printed on the
   page, never dropped.
3. **Agents never write HTML.** They write schema-validated JSON with Markdown inside. A deterministic Python
   renderer turns it into one consistent design, so tokens go to content, restyling is a CSS edit, and a broken page is
   caught by a validator rather than by you.

## What you get

| Paper page | Book chapter page |
|---|---|
| TL;DR at three levels (ELI-12 / student / expert) · prerequisites with refreshers · big picture · **lineage timeline** (web-checked, each entry with confidence + source) · **concept cards** (intuition → formal → worked example with real numbers → misconceptions → depends-on) · end-to-end walkthrough · results decoded · limitations · self-check questions · glossary · cheat sheet | TL;DR ×3 · prerequisites · chapter overview + map · **one block per subsection** (core idea, structural analogy, step-by-step breakdown, formal treatment in the book's notation, worked examples, pitfalls, quick checks with hidden answers) · **★ / ★★ / ★★★ exercise ladder** with hidden hints and fully worked, blind-verified solutions · summary |
| Figures cropped from the PDF (with page numbers) + generated Mermaid / SVG / matplotlib diagrams | same |
| `--graphs`: interactive **concept map** — click a node for what an idea is, an arrow for how two ideas connect | same |
| Verification notes: unconfirmed lineage, recompute disagreements, uncovered sections — all visible | Verification notes: coverage gaps, solver disagreements, fidelity issues |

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
</table>

<details>
<summary>Dark mode</summary>
<p align="center"><img src="docs/paper-top-dark.png" alt="Dark mode" width="900"></p>
</details>

Every page is a self-contained static site: KaTeX, highlight.js and Mermaid are vendored, so `output/` opens from
disk with no network, and drops onto any static host if you want to share your library.

## Quick start

**Requirements:** [Claude Code](https://claude.com/claude-code), Python 3.12+, [uv](https://docs.astral.sh/uv/).
Chromium (via Playwright) is optional but recommended — it lets the checker render every page headlessly and catch
KaTeX / Mermaid errors before you see them.

```bash
git clone https://github.com/farhanishmam/farhan_learner.git
cd farhan_learner
uv sync --extra browser && uv run playwright install chromium
```

Then open the folder in Claude Code, drop a PDF into `paper/` or `book/`, and run:

```text
/paper attention-is-all-you-need.pdf
/book mathematics-for-machine-learning.pdf --chapter 2
```

Open `output/index.html` — the home page lists every paper and chapter you have generated and updates itself on each
run. Two sample paper pages are already in `output/` so you can see the result before spending a token.

### Options

| Flag | What it does |
|---|---|
| `--depth quick` | Noters + one writer. No verification. Fast and cheap — good for triage. |
| `--depth standard` *(default)* | Full pipeline: one explainer/tutor per concept, one verifier per card, blind solver per exercise, web-checked lineage. |
| `--depth deep` | Standard + 3-vote adversarial verification, deeper history research, and a completeness critic that patches gaps. |
| `--graphs` | Adds the interactive concept map (one extra agent). On a page that already exists it *only* adds the map — no re-run. |
| `--chapter N` / `--chapter "title"` / `--pages a-b` | Which part of the book to process (uses PDF bookmarks; falls back to page ranges). |
| `--slug name` | Override the output folder name. |

Agent counts, measured by dry run on a paper with 8 concepts and a chapter with 9 sections / 8 exercises:

| depth | paper | book chapter |
|---|---|---|
| quick | 3 | 5 |
| standard | 25 | 40 |
| deep | 42 | 77 |

Mechanical work is batched and run on cheaper models (note-taking on Haiku, diagrams on Sonnet, four cards per
diagrammer); the quality-critical agents — one explainer per concept, one tutor per subsection, one verifier per
card, one blind solver per exercise — are deliberately never batched.

## How it works

```mermaid
flowchart LR
    PDF([PDF]) --> ingest[ingest · slice · chunk<br/>PyMuPDF, deterministic]
    ingest --> notes[Notes<br/>one noter per chunk]
    notes --> spine[Interpret<br/>reader builds the spine]
    spine --> explain[Explain / Teach<br/>one agent per concept or subsection]
    explain --> verify[Verify<br/>recompute · fidelity · coverage]
    verify --> extra[Diagram · Research · Exercises<br/>diagrammer · historian · blind solvers · mapper]
    extra --> assemble[Assemble<br/>page.json]
    assemble --> render[diagrams · render · check<br/>Python, deterministic]
    render --> HTML([offline HTML])
```

The split is strict: **Python does everything that can be done without thinking, Claude does only the thinking.**

| Layer | Where | Job |
|---|---|---|
| Skills | `.claude/skills/{paper,book}/SKILL.md` | The `/paper` and `/book` front doors — parse flags, run ingest, launch the workflow, run the browser check, report. |
| Workflows | `.claude/workflows/*-pipeline.js` | Deterministic orchestration: which agents run, in what phase, on which model, with which JSON schema forced on their output. |
| Agents | `.claude/agents/*.md` | Eleven roles, one prompt each: `noter`, `reader`, `explainer`, `tutor`, `historian`, `diagrammer`, `exercise-writer`, `solver`, `verifier`, `mapper`, `assembler`. |
| Harness | `harness/` (Python) | `ingest` (text + caption-anchored figure crops), `slice` (chapters from bookmarks), `chunk`, `diagrams` (runs plot scripts, lints Mermaid/SVG), `render` (Jinja2 + markdown-it → HTML), `check` (schema · content rules · HTML audit · headless Chromium), `graph` (concept-map merge). |
| Contract | `harness/schema/*.schema.json`, `harness/prompts/content-format.md` | What a page *is*. Markdown-in-JSON with `:::callout` containers and `$math$`. The single source of truth every agent reads first. |

### What "verified" means here

- **Worked examples** — a verifier re-derives every number on a concept card; disagreements trigger a revision and a
  recheck. In `deep`, three independent verifiers vote.
- **Lineage** — the historian starts from the paper's own reference list, then confirms each entry with web search.
  Every entry carries `confidence` and a `source`; anything unconfirmed gets a visible badge.
- **Exercises** — a blind solver gets only the problem statement and solves it independently (executing code when it
  can); a comparer checks it against the reference solution. Solutions that agree are badged *verified*; the rest are
  shown as disagreements.
- **Coverage** — every subsection of a chapter must be taught; every uncovered section is listed on the page.
- **Rendering** — `harness check` validates the JSON against the schema, audits the HTML, renders it in Chromium and
  turns KaTeX / Mermaid / console errors into issues the assembler must fix before the page ships.

## Using the harness without the agents

Everything deterministic is a CLI, useful for hacking on the design or plugging in your own agent runtime:

```bash
uv run harness ingest  <pdf> --type paper|book [--slug s] [--force]   # -> work/<type>/<slug>/{source.md,toc.json,figures/}
uv run harness slice   work/book/<slug> --chapter N|"title"|--pages a-b
uv run harness chunk    <workdir>            # reading chunks -> chunks/*.md + chunks.json
uv run harness diagrams <workdir>            # run plot scripts, lint mermaid/svg
uv run harness render   <workdir>            # page.json -> output/…html (+ book index + home page)
uv run harness check    <workdir> --browser  # schema + content + html + Chromium render, screenshots in <workdir>/check/
uv run harness graph    <workdir> [--index|--derive|--remove]
uv run harness fixture  paper|book --browser # render the hand-written fixture pages (design iteration)
```

`<workdir>` is `work/paper/<slug>` or `work/book/<slug>/chapters/chNN` — the directory holding `page.json`.
`work/` is a cache; delete it freely.

## Project layout

```
paper/  book/            input PDFs
output/                  the site: index.html + assets/ + paper/<slug>/ + book/<slug>/
work/                    cache (gitignored)
harness/                 Python: ingest · slice · chunk · diagrams · render · check · graph, schema/, templates/, assets/
.claude/skills/          /paper and /book
.claude/agents/          one prompt per role
.claude/workflows/       paper-pipeline.js · book-pipeline.js · graph-pipeline.js
plan.md                  full design, decision log, quality bar
gameplan.md              portability plan: running the same pipeline on other agent harnesses
```

## Status and roadmap

Early but real. The paper pipeline has produced the two pages in `output/` (one at `quick`, one at `deep`); the book
pipeline is implemented end to end and its render path is exercised with fixture content, but expect prompt tuning as
more documents go through it — the harness surfaces every schema, diagram and render failure so the assembler can
fix them in-loop.

- [ ] `--inline` single-file export
- [ ] Anki / flashcard export from glossary + self-check
- [ ] Batch runner (`claude -p "/paper …"` over a folder)
- [ ] Run the same pipeline on other harnesses (Codex CLI, OpenCode, direct API) — see `gameplan.md`
- [ ] EPUB / Markdown input

## Contributing

Issues and PRs are welcome — especially sample PDFs that break `ingest` (two-column layouts, margin notes, scanned
pages), prompt improvements for a role, and design fixes.

- **Design changes:** edit `harness/assets/style.css` or `harness/templates/`, then
  `uv run harness fixture paper --browser` and `uv run harness fixture book --browser` and look at
  `work/fixtures/*/check/*.png`. Re-render existing pages with `uv run harness render <workdir>`.
- **Format changes:** update `harness/prompts/content-format.md` and the schema together — it is the one document
  every agent reads.
- **New agent:** give it a `parts/*.json` file to write to; the assembler is handed paths, not inline content.

Conventions are in `CLAUDE.md`; the full design and quality bar are in `plan.md`.

## License

MIT.

---

<p align="center">If this saves you an afternoon with a paper, a ⭐ helps others find it.</p>
