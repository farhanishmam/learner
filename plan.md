# Learner Harness — Plan (v2)

A Claude Code harness that turns a PDF into a clean, offline HTML **study page**. The product is two skills you invoke from Claude Code:

| Skill | Input | Output |
|---|---|---|
| `/paper <file.pdf> [--depth …]` | one paper in `paper/` | `output/paper/<slug>/index.html` — whole-paper interpretation, concept cards with very detailed worked examples, historical lineage (web-checked), extracted figures **and** Claude-drawn diagrams, self-check questions |
| `/book <file.pdf> --chapter N [--depth …]` | one chapter of a book in `book/` | `output/book/<slug>/chNN-<title>.html` — every subsection broken down with analogies, examples, pitfalls, diagrams, and ★/★★/★★★ exercises whose hints and solutions stay hidden until revealed |

Guiding principle: **deterministic code does the plumbing (ingest, figure extraction, diagram execution, render, validate); Claude agents do only the thinking.** Agents never write HTML — they write schema-validated JSON with Markdown bodies, and a renderer turns it into one consistent, learning-first UI.

---

## 1. Decisions (brainstormed, now settled)

### 1.1 Where the harness lives → **Claude Code native**
Skills (`.claude/skills/paper`, `.claude/skills/book`) are the entry points; `.claude/workflows/paper-pipeline.js` and `book-pipeline.js` orchestrate multi-agent fan-out via the Workflow tool; `.claude/agents/*.md` hold one prompt per role. A thin Python package `harness/` does the deterministic work. Batchable later with `claude -p "/paper paper/x.pdf"`.

Rejected: standalone Agent-SDK script (re-implements orchestration, loses `/paper` UX); one giant prompt (quality collapses on long docs, no verification).

*Revised 2026-09-04 (gameplan.md):* the orchestration now lives in `harness/pipelines/*.py` on a small Python runtime with the same
four primitives, so the identical DAG runs on Claude Code (headless), Codex CLI, OpenCode, the Anthropic SDK or a mock. The
`/paper` UX is unchanged; `.claude/workflows/*.js` is frozen as the parity oracle the tests compare the port against.

### 1.2 Who writes the HTML → **the renderer, never the agents**
Agents emit `page.json` (structure) + Markdown (prose). One JSON schema per document type (§4.3). Benefits: one place for UI, restyle every page at once, schema validation catches missing parts, tokens go to content.

### 1.3 How Claude reads the PDF → **PyMuPDF extraction, cached**
`harness ingest` → `work/<slug>/source.md` (page anchors, headings from font sizes, figure markers), `toc.json` (from PDF bookmarks), `figures/*.png`. PyMuPDF is already installed. Fallback for garbled pages: agents `Read` the specific PDF page.

### 1.4 One agent or many → **`--depth quick | standard | deep`**
| depth | what runs |
|---|---|
| `quick` | one reader → one writer; no verification; ~2 agents. Smoke tests only. |
| **`standard`** (default) | reader → parallel writers per concept/subsection + diagrammer + historian (**with WebSearch**) → one verifier per artifact → blind solver per exercise → assembler |
| `deep` | standard + 3-vote adversarial verification, historian does deeper web research, completeness critic |

### 1.5 Stack → **Python via `uv`; vendored client-side JS**
`pymupdf`, `jinja2`, `markdown-it-py` + `mdit-py-plugins`, `jsonschema`, `matplotlib`, `numpy`; dev: `playwright` (render check + screenshots), optional `torch` (CPU) so the solver can execute AI-exercise code. Vendored into `output/assets/`: KaTeX, highlight.js, Mermaid. Pages work offline.

### 1.6 Assets → **shared `output/assets/`**, plus a single-file export.
*Done 2026-09-05:* `harness export <workdir>` (also `render --inline`, `study --inline`) writes one HTML file with the
stylesheet, the vendored JS, KaTeX's fonts, the figures and the deck downloads embedded — only the libraries the page
uses — and no site navigation. `harness/export.py`; the templates carry `{% if inline %}` branches.

### 1.7 Historical ties → **web-verified in `standard`**
The historian (a) grounds itself in the paper's own related-work and reference list, (b) adds from model knowledge, (c) **uses `WebSearch` to confirm every entry** (existence, year, authors, relation). Each lineage entry carries `confidence` and `source` (`ref [12]`, URL, or "unconfirmed"). Unconfirmed entries render with a visible "verify" badge; they are never silently dropped.

### 1.8 Figures & diagrams → **both: extract the paper's, and draw our own**
- **Extracted figures** (`harness ingest`): find caption blocks matching `^(Figure|Fig\.|Table)\s*\d+`, locate the image/vector-drawing region above the caption, render that clip at 200 dpi → `figures/fig2.png` with caption + page. `source.md` gets `[FIGURE fig2 p.5: caption…]` markers so agents know what exists and where. Fallback: raw embedded images via `page.get_images()`.
- **Generated diagrams** (a `diagrammer` agent) in three kinds, chosen by what the picture needs:

| kind | used for | how it renders |
|---|---|---|
| `mermaid` | processes, dependency graphs, state machines, sequences, **lineage timelines** (`timeline`), mind maps | vendored `mermaid.min.js`, client-side, themed for dark mode |
| `svg` | spatial things: tensor shapes, matrices with highlighted cells, number lines, geometric constructions, layer diagrams | agent writes inline SVG under constraints (viewBox ≤ 800×500, only theme CSS classes `.d-node .d-edge .d-accent .d-muted`, no inline colours) |
| `plot` | quantitative: function curves, loss surfaces, distributions, attention heatmaps | agent writes a matplotlib/numpy script; `harness diagrams` executes it in a sandbox → SVG; failure is fed back to the agent once |

- **Auto diagrams** (no agent): lineage timeline from `lineage`, chapter section map.
- **Interactive concept map** (`--graphs`, opt-in): `page.concept_graph` — nodes (ideas, `kind`-coloured, `ref`-linked to their card / section) and
  edges (relationships, each with a written `summary`). A `mapper` agent writes it from a slim index of the finished cards (`harness graph --index`);
  the renderer embeds it as JSON and a dependency-free widget in `app.js` lays it out (layered: earlier idea → later idea, orientation chosen to fit
  the pane) with click-to-read node / edge panels, drag, pan, zoom. `harness graph --derive` produces a bare `depends_on` map for papers without an
  agent, labelled as derived. Replaces the old Mermaid `concept-map` diagram.
- Rule in the diagrammer prompt: *one diagram only where a picture beats a paragraph; never decorate.* Each diagram has a caption that says what to look at.

### 1.9 Domain flavours → **`math` and `ai`** (reader sets `meta.domain`; `mixed` allowed)

| | `math` | `ai` |
|---|---|---|
| "Formal" block | `:::definition` / `:::theorem` / `:::lemma` / `:::proof` blocks; proof collapsible with a **"why this proof works"** strategy note; counterexamples | pseudocode **plus a runnable NumPy/PyTorch snippet** with tensor shapes annotated in comments |
| Worked example | concrete objects (a specific matrix, a specific ε), every algebraic step shown | tiny real tensors (3 tokens, d=4), every intermediate value printed |
| Quick checks | "does the theorem still hold if we drop hypothesis X?" | "what shape comes out? what changes if we swap the order?" |
| Book exercises | compute / prove / find a counterexample | derive / implement / predict-then-run |
| How the solver verifies | re-derives blind, checks each step, reports the first step it cannot justify | **executes** the solution code with `uv run` and compares outputs — deterministic |

Papers get the same flavours (an AI paper gets code walkthroughs; a math paper gets theorem blocks).

### 1.10 Exercises on paper pages → **self-check questions only**
Papers get 5–8 self-check questions with hidden answers, not a graded exercise set. Full ★/★★/★★★ sets are a book-only feature.

### 1.11 Inputs → **PDF first; EPUB and Markdown since 2026-09-05.**
v1 was PDF only. `harness/inputs.py` now routes e-books (EPUB, MOBI, FB2, XPS) through PyMuPDF's reflow onto fixed
A4 pages and then down the unchanged PDF path, and converts Markdown / text files directly with synthetic pages at
every heading. Everything after `ingest` reads the work directory only. Still out: audio / video, scanned images (OCR).

### 1.12 Reading → **piece by piece, never the whole document in one context**
`harness chunk` splits the document into chunks (one paper section / one book section; long ones split further at
deeper headings; page range + figure ids recorded per chunk). Every run starts with a **Notes** phase: one small
`noter` agent per chunk writes structured notes (summary, key points, definitions, equations with pages, claims,
figures, terms, learner questions) to `notes/NN.json`. The reader builds the spine from the notes and opens only the
chunks it needs; explainers/tutors get `where_to_read` pointing at specific chunk files; the quick-mode writer works
from the notes plus targeted chunk reads. Bounded context per agent → fewer hallucinations, no truncated reads.

### 1.14 Cost → **batch the mechanical agents, tier the models, slim the prompts**
See §6.5. Roughly half the agents of the first design at the same capability; the quality-critical 1:1 agents
(explainer per concept, tutor per subsection, verifier per card, blind solver per exercise) are untouched.

### 1.13 One base site → **`output/index.html` is the product; articles are added to it**
Every render writes a `card.json` next to the page and regenerates the home page from all cards: papers (title,
authors, venue, year, one-liner, concepts, study time) and books with their processed chapters. Design: white
background, research-article aesthetic — serif display titles, distill-style byline grid (Authors / Published /
Study time / Contents / Verification), a slim contents rail on wide screens that folds into a "Contents" button
below 1180px, sticky minimal top bar (Learner · Papers · Books · Reveal/Hide · theme). Light by default; dark only
via the toggle.

---

## 2. Learning-feature menu (✅ = v1)

| Feature | Paper | Book | Notes |
|---|---|---|---|
| Chunked reading with per-chunk notes (no agent reads the whole document) | ✅ | ✅ | `harness chunk` + `noter` agents |
| TL;DR at three levels (ELI5 / student / expert) | ✅ | ✅ | tabs; forces real understanding |
| Prerequisites with one-paragraph refreshers | ✅ | ✅ | "before you read" |
| Concept cards: intuition → formal → **worked example** → misconceptions → depends-on | ✅ | ✅ | core of the paper page |
| Historical lineage timeline, web-verified, with confidence + source | ✅ | — | Mermaid `timeline` + cards |
| End-to-end toy walkthrough with real numbers / tensors | ✅ | ✅ | "very detailed examples" |
| Extracted figures from the PDF, placed next to the concept they illustrate | ✅ | ✅ | badge: "from the paper, Fig. 2, p. 5" |
| Claude-drawn diagrams (mermaid / svg / plot) | ✅ | ✅ | badge: "generated" |
| Interactive concept map — click a node (what it is) or an arrow (how they connect) | ✅ | ✅ | `--graphs`; `mapper` agent + `harness graph` |
| **Active-recall deck** — one prompt at a time, answer from memory, self-grade; Leitner spacing in `localStorage` | ✅ | ✅ | on by default (`--no-recall`); `recaller` agent + `harness recall` |
| **Upgrading existing pages** — add a block the harness grew without re-running the pipeline | ✅ | ✅ | `harness upgrade` + `/upgrade` |
| Results decoded: what each table claims, how to read it, what to be skeptical of | ✅ | — | |
| Limitations + what later work fixed | ✅ | — | |
| Analogy per subsection (mandatory) | — | ✅ | |
| Quick checks per section, hidden answers | — | ✅ | |
| Self-check questions, hidden answers | ✅ | — | 5–8 per paper |
| Exercise set ★/★★/★★★, hint → solution ladder, hidden by default, blind-verified | — | ✅ | |
| Book's own end-of-chapter exercises solved (marked `origin: book`) | — | ✅ | when extractable |
| Glossary / notation table | ✅ | ✅ | merged by assembler |
| Cheat-sheet summary card (printable) | ✅ | ✅ | |
| "What breaks if you remove X" ablation box | ✅ | — | `deep` only |
| Further reading with *why* | ✅ | ✅ | |
| Progress in `localStorage` (revealed / marked-done) | ✅ | ✅ | |
| Flashcards export (Anki / CSV) | ✓ | ✓ | `render` writes both beside every page with a deck; `harness recall --export anki\|csv` |

---

## 3. Page anatomy

### 3.1 Paper page

```
┌ sticky TOC ────────┬─────────────────────────────────────────────────────┐
│ • TL;DR            │ Title · authors · venue · year · ⏱ reading time     │
│ • Before you read  │ TL;DR   [ELI5] [Student] [Expert]                   │
│ • Big picture      │ Before you read — prerequisites + refreshers        │
│ • Lineage          │ Big picture — problem · why it mattered · core idea │
│ • Concepts (n)     │           · one analogy                             │
│   – …              │ Lineage — timeline diagram, then one card per node  │
│ • Walkthrough      │ Concept cards ×N                                    │
│ • Results decoded  │   intuition · formal · [figure/diagram] · worked    │
│ • Limitations      │   example · misconceptions · depends on · source ↗  │
│ • Self-check       │ Walkthrough — toy example, step by step             │
│ • Glossary         │ Results decoded · Limitations & later fixes         │
│ • Further reading  │ Self-check ▸ (answers hidden) · Glossary            │
└────────────────────┤ Concept map · Further reading · Cheat sheet         │
                     └─────────────────────────────────────────────────────┘
```

### 3.2 Book chapter page

```
Header: book · chapter N · title · ⏱ study time · ◀ prev | index | next ▶
Chapter map — every subsection with a one-liner (links) + section-map diagram
Overview — what the chapter builds toward; what it assumes from earlier chapters

For each subsection, in book order:
  Core idea (plain language)
  ┃ Analogy                                 ← always present
  Breakdown (step by step)
  Formal — math: definition/theorem/proof blocks · ai: pseudocode + runnable snippet
  [figure from the book] / [generated diagram]
  Worked example(s)
  ┃ Pitfalls
  Quick check ▸ (answer hidden)

Exercises  ★ / ★★ / ★★★                      [Reveal all] [Hide all]
  Problem
  ▸ Hint
  ▸ Solution (full, worked; ✔ verified badge, or ⚠ "solver disagreed" note)
Summary / cheat sheet · Key terms · Bridge to next chapter
```

`output/book/<slug>/index.html` lists processed chapters; regenerated every run.

### 3.3 UI principles

- Reading-first typography: the column fills the viewport up to 1,200px with the contents rail beside it (rail + column centred as one unit, a 1.5rem edge either side; the rail becomes a drawer below 1180px; home 760–1040px), generous line-height, serif body / sans headings, no clutter.
- Callouts: thin coloured left border + small icon, never loud fills. Kinds: `intuition`, `analogy`, `example`, `pitfall`, `history`, `definition`, `theorem`, `lemma`, `proof`, `note`.
- Hidden content is native `<details>` with clear summaries ("Show hint", "Show solution"); global reveal/hide; state in `localStorage`.
- Figures and diagrams in a consistent figure card: image/diagram · caption · provenance badge.
- KaTeX math, highlight.js code with copy button and shape comments preserved.
- Dark mode (`prefers-color-scheme` + toggle; Mermaid re-themed), print stylesheet, zero network.
- Sticky TOC with scroll-spy, thin reading-progress bar, `j`/`k` section navigation.
- Every concept/section shows a source anchor (`p. 4 · §3.1 · eq. 2`).

---

## 4. Architecture

### 4.1 Directory layout

```
farhan_learner/
├── paper/                        # drop paper PDFs here
├── book/                         # drop book PDFs here
├── output/
│   ├── assets/                   # style.css, app.js, vendor/{katex,highlight,mermaid}
│   ├── paper/<slug>/index.html, figures/, diagrams/
│   └── book/<slug>/index.html, chNN-<title>.html, figures/, diagrams/
├── work/                         # cache (gitignored)
│   └── {paper,book}/<slug>/source.md, toc.json, figures.json, figures/,
│                          chapters/chNN/{chapter.md,sections.json},
│                          spine.json, parts/*.json, page.json, check.json, log/
├── harness/                      # Python package (uv)
│   ├── cli.py                    # uv run harness ingest | slice | diagrams | render | check
│   ├── ingest.py                 # pdf → source.md, toc.json, figures/
│   ├── slice.py                  # chapter N → chapter.md + sections.json
│   ├── diagrams.py               # run `plot` scripts → svg; lint mermaid/svg
│   ├── render.py                 # page.json → html (jinja2 + markdown-it + containers)
│   ├── check.py                  # schema · links · details · katex · mermaid (playwright --browser) · screenshots
│   ├── schema/paper.schema.json, book.schema.json
│   ├── templates/base.html, paper.html, book_chapter.html, book_index.html, partials/
│   └── assets/                   # source of output/assets
├── .claude/
│   ├── skills/paper/SKILL.md     # the /paper skill (see §5)
│   ├── skills/book/SKILL.md      # the /book skill
│   ├── agents/reader.md historian.md explainer.md tutor.md diagrammer.md
│   │          exercise-writer.md solver.md verifier.md assembler.md
│   └── workflows/paper-pipeline.js book-pipeline.js
├── CLAUDE.md · pyproject.toml · .gitignore · plan.md
```

### 4.2 Data flow

```
 PDF ─ingest─▶ source.md + toc.json + figures/ ─(book: slice)─▶ chapter.md + sections.json
                                                   │
                                                   ▼
                                   [ workflow: agents ] ─▶ page.json (schema-validated)
                                                   │
                            plot scripts ─diagrams─┤
                                                   ▼
                                     render ─▶ html ─check─▶ report + screenshots
```

The skill is the conductor: ingest → workflow → diagrams → render → check → (one repair round if check fails) → report.

### 4.3 Content contract (sketch; real schemas in `harness/schema/`)

Shared shapes:

```jsonc
"figure":  { "id": "fig2", "page": 5, "caption": "md", "path": "figures/fig2.png", "placement": "concept:attention" }
"diagram": { "id": "d-attn-flow", "kind": "mermaid|svg|plot", "title", "caption": "md", "source": "…", "placement": "concept:attention|section:15.2|walkthrough:3|lineage" }
```

```jsonc
// paper page.json
{
  "type": "paper",
  "meta": { "title", "authors": [], "year", "venue", "slug", "domain": "math|ai|mixed", "reading_minutes", "source_file" },
  "tldr": { "eli5": "md", "student": "md", "expert": "md" },
  "prerequisites": [ { "name", "why_needed": "md", "refresher": "md" } ],
  "big_picture": { "problem": "md", "why_it_mattered": "md", "core_idea": "md", "analogy": "md" },
  "lineage": {
    "before": [ { "year", "title", "authors", "what_it_did": "md", "relation": "md",
                  "confidence": "high|med|low", "source": "ref [12] | https://… | unconfirmed" } ],
    "after":  [ /* same */ ]
  },
  "concepts": [ { "id", "name", "one_liner", "intuition": "md", "formal": "md", "worked_example": "md",
                  "misconceptions": [ "md" ], "depends_on": [ "id" ], "source_anchor": "p.3 §3.1 eq.1" } ],
  "walkthrough": { "setup": "md", "steps": [ { "title", "body": "md" } ] },
  "results": [ { "claim": "md", "evidence": "md", "how_to_read": "md", "caveats": "md" } ],
  "limitations": [ { "issue": "md", "later_work": "md" } ],
  "self_check": [ { "question": "md", "answer": "md" } ],
  "glossary": [ { "term", "definition": "md" } ],
  "further_reading": [ { "title", "why": "md", "url" } ],
  "figures": [ figure ], "diagrams": [ diagram ],
  "verification": { "fidelity_issues": [], "unconfirmed_history": [], "example_recheck": [] }
}
```

```jsonc
// book chapter page.json
{
  "type": "book_chapter",
  "meta": { "book_title", "authors", "chapter_number", "chapter_title", "slug", "domain", "study_minutes", "pages": "359-397" },
  "overview": { "goal": "md", "builds_on": "md", "map": [ { "id", "title", "one_liner" } ] },
  "sections": [ { "id": "15.2", "title", "core_idea": "md", "analogy": "md", "breakdown": "md", "formal": "md",
                  "examples": [ "md" ], "pitfalls": [ "md" ], "quick_check": [ { "question": "md", "answer": "md" } ],
                  "source_anchor": "pp. 362-366" } ],
  "exercises": [ { "id", "difficulty": 1, "origin": "generated|book", "section_ids": [], "problem": "md", "hint": "md",
                   "solution": "md", "verified": true, "verifier_notes": "md" } ],
  "summary": { "cheat_sheet": "md", "key_terms": [ { "term", "definition": "md" } ], "next_chapter_bridge": "md" },
  "figures": [ figure ], "diagrams": [ diagram ],
  "verification": { "coverage": { "expected": 6, "covered": 6 }, "fidelity_issues": [], "exercise_disagreements": [] }
}
```

Markdown inside strings: `$…$` / `$$…$$` math, fenced code with language (`python`, `pseudo`), fenced callouts:

```
:::theorem Cauchy–Schwarz
For all $u, v$ … 
:::
:::proof
…
:::
```

---

## 5. The skills (what "scaffold = a skill" means concretely)

Each skill is a thin, deterministic recipe. Claude reads it and drives the tools; the heavy lifting is in `harness/` and the workflow scripts. Frontmatter fields below follow the current Claude Code skill spec (see §5.3 for the verified field list).

### 5.1 `.claude/skills/paper/SKILL.md`

```markdown
---
name: paper
description: Turn a paper PDF into a learning page (concept cards, lineage, worked examples, figures, diagrams, self-checks). Use for /paper or "study this paper".
argument-hint: <paper.pdf> [--depth quick|standard|deep]
disable-model-invocation: true          # expensive: only runs when you type /paper
allowed-tools: Bash(uv run *), Read, Write, Workflow, WebSearch, WebFetch
---
# /paper — steps
1. Parse `$ARGUMENTS`: PDF path (relative to `paper/` if bare), `--depth` (default `standard`).
2. `uv run harness ingest "<pdf>" --type paper` → prints `work/paper/<slug>/`.
3. Run the workflow: `Workflow({ name: "paper-pipeline", args: { workdir, depth } })`.
   (`quick` → workflow runs a single reader+writer agent; no verification.)
4. `uv run harness diagrams <workdir>` → executes `plot` diagrams, lints mermaid/svg.
5. `uv run harness render <workdir>` → `output/paper/<slug>/index.html`.
6. `uv run harness check <workdir> --browser` → schema, links, details, KaTeX, Mermaid, screenshots.
7. If check fails: hand `check.json` to the `assembler` agent once; re-run 4–6.
8. Report: output path, unconfirmed lineage entries, verifier flags, screenshot path.
```

### 5.2 `.claude/skills/book/SKILL.md`

Same shape, with `--chapter N | --chapter "title" | --pages a-b`, an extra `uv run harness slice` step, and the book index regenerated at render. Both skills end by printing exactly what was verified and what was flagged — no silent success.

### 5.3 Verified file conventions (checked against current Claude Code docs, 2026-08-26)

**Skills** — `.claude/skills/<name>/SKILL.md`; directory name is the `/command`.
- Frontmatter we use: `name`, `description` (≤1,536 chars incl. `when_to_use`), `argument-hint`, `disable-model-invocation: true`, `allowed-tools` (supports `Bash(uv run *)` patterns), optional `model` / `effort`.
- Body placeholders: `$ARGUMENTS` (all args; `$0`, `$1` positional), `${CLAUDE_SKILL_DIR}`, `${CLAUDE_PROJECT_DIR}`.
- Skills may bundle `scripts/` and `references/` and reference them via `${CLAUDE_SKILL_DIR}/…`; we keep shared code in `harness/` instead because both skills use it.
- `context: fork` exists (runs the skill in an isolated subagent) — not used: the skill must stay in the main session to call the Workflow tool.

**Subagents** — `.claude/agents/<name>.md`; frontmatter `name` (lowercase-hyphen), `description`, `tools`, optional `model`, `maxTurns`, `permissionMode`, `skills`. Body = system prompt. Referenced from workflows via `agent(prompt, { agentType: 'historian' })`.

**Workflows** — `.claude/workflows/<name>.js`; must start with `export const meta = { name, description, phases }`; receives `args`; uses `agent()` / `pipeline()` / `parallel()` / `phase()`. Also invocable directly as `/<name>`, which is why the files are named `paper-pipeline` / `book-pipeline` — `paper` and `book` are reserved for the skills.

**Skill → workflow hand-off** — the Workflow tool accepts `{ name, args }` and treats "a skill whose instructions tell Claude to call Workflow" as the user's explicit multi-agent opt-in. So the skill body says *run `paper-pipeline` with these args*, and Claude does. `quick` depth bypasses the workflow and uses one `agent()` call.

**Limits** — up to 16 concurrent agents per workflow run (fewer on small CPUs), 1,000 per run; the session's ~15-agent size *guideline* is separate and adjustable in `/config`.

---

## 6. Workflows

### 6.1 `paper-pipeline.js`

| Phase | Who | Produces |
|---|---|---|
| Interpret | **reader** (whole `source.md` incl. figure markers) | `spine.json`: meta + domain, 3-level TL;DR, problem, contributions, 5–10 concepts with source anchors + which figure illustrates each, prerequisites, key equations, experiments summary. Every later agent gets the spine, so voice and notation stay consistent. |
| Explain ∥ | **explainer** ×N (one per concept, spine + excerpt + its figure) | concept card |
| Explain ∥ | **historian** (spine + related-work + references; `WebSearch`) | lineage with confidence + source |
| Explain ∥ | **explainer** (walkthrough role) | toy example end-to-end |
| Explain ∥ | **reader** (results role) | results decoded, limitations |
| Explain ∥ | **diagrammer** (spine + finished concept cards, pipelined) | 1 diagram per concept that needs one; walkthrough diagram |
| Verify | **verifier** per artifact, pipelined (no barrier) | fidelity vs source; recomputes numbers in worked examples; checks each lineage entry's `source` resolves |
| Assemble (barrier) | **assembler** | merges, dedupes glossary, orders concepts by `depends_on`, writes `page.json` |

```js
phase('Interpret')
const spine = await agent(readerPrompt(src), { schema: SPINE })
phase('Explain')
const concepts = await pipeline(spine.concepts,
  c => agent(explainPrompt(c, spine, excerpt(c)), { schema: CONCEPT, phase: 'Explain' }),
  (card, c) => agent(verifyPrompt(card, excerpt(c)), { schema: VERDICT, phase: 'Verify' }).then(v => ({ ...card, verification: v })),
  card => agent(diagramPrompt(card, spine), { schema: DIAGRAMS, phase: 'Diagram' }).then(d => ({ ...card, diagrams: d.items })))
const [lineage, walkthrough, results] = await parallel([
  () => agent(historianPrompt(spine, src), { schema: LINEAGE }),       // uses WebSearch
  () => agent(walkthroughPrompt(spine, src), { schema: WALKTHROUGH }),
  () => agent(resultsPrompt(spine, src), { schema: RESULTS }),
])
phase('Assemble')                                                      // barrier is correct: glossary dedupe needs everything
return agent(assemblePrompt({ spine, concepts, lineage, walkthrough, results }), { schema: PAGE })
```

### 6.2 `book-pipeline.js`

| Phase | Who | Produces |
|---|---|---|
| Orient | **reader** (`chapter.md`, `sections.json`, figure markers) | chapter spine: goal, builds-on, section map, `domain`, figure→section mapping |
| Teach ∥ | **tutor** ×N (one per subsection; spine + that text + its figures) | section block (analogy mandatory; formal block per domain flavour) |
| Diagram ∥ | **diagrammer** per section (pipelined after tutor) | diagrams where warranted |
| Check ∥ | **verifier** per section (pipelined) | fidelity; coverage vs `sections.json` |
| Exercises (barrier) | **exercise-writer** (all section summaries) | 6–12 exercises over ★/★★/★★★ mapped to sections; the book's own exercises if present |
| Solve blind ∥ | **solver** per exercise (problem only) | independent solution; for `ai` domain it **runs the code** |
| Compare ∥ | **verifier** | agree → `verified`; disagree → one regeneration, else flagged on page |
| Assemble | **assembler** | `page.json`, then render + book index |

### 6.3 Agent roster (`.claude/agents/*.md`)

| Agent | Job | Non-negotiables in its prompt |
|---|---|---|
| `reader` | document → spine | cite page/section for every concept; pick the domain flavour; map figures to concepts; no explaining yet |
| `explainer` | concept → card | worked example with concrete values and *every* step; one misconception; honour domain flavour |
| `historian` | lineage | ground in the paper's refs; **WebSearch to confirm each entry**; `confidence` + `source` always; never invent a citation |
| `tutor` | subsection → block | analogy mandatory; use the book's notation; quick checks test understanding not recall |
| `diagrammer` | card/section → diagrams | only where a picture beats a paragraph; pick kind by need (mermaid / svg / plot); caption says what to look at; obey svg constraints |
| `exercise-writer` | chapter → exercises | difficulty ladder; hint never gives the answer; solutions fully worked; mix per flavour (prove/compute vs derive/implement) |
| `solver` | problem → solution, blind | sees only the problem; executes code when it can |
| `verifier` | refute mode | "default to *problem found* when uncertain"; recompute; check coverage; resolve sources |
| `assembler` | merge → `page.json` | dedupe glossary; order by dependencies; keep every flag visible |
| `mapper` | cards → concept graph | edges carry the explanation; never invent a link the cards do not support |
| `recaller` | cards → recall deck | retrieval not recognition; one fact per card; answer ≤ 60 words; never repeat the self-check |

### 6.4 Agent counts (measured by dry-run, 8 concepts / 9 sections / 8 exercises)

| depth | paper | book |
|---|---|---|
| quick | 3 | 5 |
| standard | **25** (was 37) | **40** (was 81) |
| deep | **34** (was 54, then 42) | **57** (was 164, then 77) |

Pinned by `tests/test_parity.py` against the mock runtime. The 2026-09-04 drop at `deep` comes from verification becoming two
lenses (fidelity, recompute) per card / section with a tiebreaker only on a split (3 → ~2 verifiers), and from two blind
solvers per exercise with a third only where the comparer says `unclear` (3 → ~2). `--graphs` and the recall deck each
add exactly one agent (`mapper`, `recaller`) **after assembly**, through the same index → agent → merge path `/upgrade`
uses; the pipelines no longer spawn them (the quick writer still produces both inline). So a standard paper run is 25 + 1
(+1 with `--graphs`), a standard chapter 40 + 1 (+1).

### 6.5 Optimisations (§1.14) — where the savings come from

| change | before | after | why it is not a capability loss |
|---|---|---|---|
| **Batched note-taking** — one noter per ~26k chars (≤4 chunks) instead of per chunk, on `haiku` + `low` effort | 1 agent/chunk | 1 per 3–4 chunks | Each noter still reads only bounded text; extraction from a few pages is mechanical work that does not need a frontier model. The References chunk is skipped entirely — the historian reads it directly. |
| **Batched diagramming** — one diagrammer per 4 cards/sections, `sonnet` + `medium` | 1 agent/concept | 1 per 4 | *Better* output: the diagrammer sees several cards at once, so it will not draw the same idea twice and can skip cards where a picture adds nothing. |
| **Batched comparison** — one verifier compares every blind solution at once | 1 compare agent/exercise (×votes, ×2 on revision) | 1 per round | The *solvers* stay 1:1 and blind — that independence is the actual check. Comparing a reference answer with a blind answer is mechanical. |
| **Slim prompts** — the assembler is given parts-file *paths* + the verification flag table, not every card inline | ~50k chars of inline JSON | ~3k chars | Agents already write `parts/*.json`; the assembler reads what it needs. Flags stay inline because they originate in the run, not in a file. Trade-off: if an agent fails to write its parts file the assembler must report it rather than invent content — it is instructed to do exactly that. |
| **Effort tiering** — `high` on explainers/tutors/solvers/exercise-writer/assembler, `medium` on verifiers/diagrammers, `low` on noters | uniform | tiered | Effort is spent where reasoning quality changes the page. |

| **Deterministic assembly** (2026-09-04) — `harness assemble` stitches `parts/*.json` into `page.json`; the assembler agent authors only `parts/crosscut.json` (glossary, self-check, cheat sheet, further reading, lineage timeline) and copies the run's facts into `parts/run.json` | one agent re-read ~350 KB of parts and re-emitted a ~400 KB page.json, then looped render/check up to 4× | the agent writes ~10 KB; Python copies the rest byte for byte | Nothing an agent wrote is retyped, so cards cannot drift in the copy; a missing part is a flag, not a hole; fixes go to the part at fault and assemble reruns. |
| **Mechanical recompute** — cards carry `worked_example_code` / `example_code`; `harness recompute` reruns it and lists every computed-looking number the script never printed | every verifier (×3 in deep) re-derived every number by hand | the script runs for free; the verifier reads the report and spends its effort on fidelity | The numbers are checked *more* often (every assemble, every check), and the check is repeatable. |
| **Lenses + tiebreaker instead of 3 votes** (deep) — fidelity and recompute verifiers in parallel; a third only when they split | 3 identical verifiers per card / section | 2, occasionally 3 | The 2-of-3 rule only ever needed the third vote on a split; the lenses catch different failure modes (perspective-diverse verify). Same for blind solvers: 2, a third only on `unclear`. |
| **Early diagrams** — one diagrammer per batch of 4 cards, launched the moment that batch is verified | a barrier on the slowest card before any diagram | no barrier | Wall-clock only; same agent count. |
| **Word budget** — cards ≤ 1,200 words, sections ≤ 2,000 (`check` warns above 1,600 / 2,600) | measured cards ran 2,400–3,500 words | bounded | Every verifier, diagrammer and the recaller re-reads what the explainer wrote; a shorter card is also a better card (the prompt already asked for 4–8 minutes). |
| **Per-role format files** — `content-format.md` (core) + one file per block; each role reads only what it produces | every agent read the whole 12 KB format | ~5 KB + the role's block | Same rules, read by the roles that need them. |
| **Deck and map after assembly** — `recall-pipeline` / `graph-pipeline` run on the finished page (the `/upgrade` path) | two index builders (JS inline vs Python) that had drifted; the deck written before `self_check` existed | one code path | The recaller now sees the real `self_check` and glossary; one implementation to maintain. |
| **Tier moves** — the comparer, the post-revision recheck on `mid` | frontier | mid | Comparing two answers against a named result, or confirming a fix against a named issue list, is not where reasoning quality changes the page. |

Untouched on purpose: one explainer per concept, one tutor per subsection, one verifier per card/section (two lenses in deep), one blind solver per exercise (two in deep), historian web-checking, the revise-and-recheck loop.
Also fixed while measuring: a verifier that returned nothing used to count as a pass (now a flag); an explainer / tutor that returns nothing is retried once and the missing unit is flagged on the page; the `noter` and `mapper` roles could not write the files their prompts named.

---

## 7. Quality bar — definition of done for a page

**Both**
- `page.json` validates; `check --browser` reports 0 KaTeX errors, 0 Mermaid errors, 0 broken links, every `<details>` has a summary; every `plot` script ran.
- Opens offline; dark mode (incl. diagrams) works; prints cleanly.
- Every concept/section carries a `source_anchor`; every figure a page number; every diagram a caption.

**Paper**
- Every concept card has a worked example with concrete inputs and all intermediate steps, reproduced by the verifier.
- Every lineage entry has `confidence` + `source`; `unconfirmed` entries carry the "verify" badge.
- 5–8 self-check questions, answers hidden; a recall deck of 10–25 cards, every concept card covered by at least one, no card repeating a self-check question.
- Verifier: 0 unresolved contradictions with the source.

**Book**
- 100 % of subsections in `sections.json` covered; each has ≥1 analogy, ≥1 worked example, ≥1 quick check, and a domain-appropriate formal block.
- ≥6 exercises across three difficulties; every solution reproduced by the blind solver (executed, for `ai`); disagreements shown, never dropped.
- Hints and solutions hidden on first load.

---

## 8. Milestones

| # | Deliverable | Done when |
|---|---|---|
| M0 | Scaffold: dirs, `pyproject.toml` (uv), `CLAUDE.md`, `.gitignore`, `git init`; verified skill/agent/workflow conventions (§5.3) | `uv run harness --help`; `/paper` and `/book` appear in Claude Code and echo their parsed args |
| M1 | `ingest.py` + `slice.py`: `source.md`, `toc.json`, **figure extraction with captions**, chapter slicing | runs on one sample paper + one sample book; figures land with correct captions; slice matches TOC |
| M2 | **Design first**: schemas, renderer, templates, CSS/JS, vendored KaTeX/hljs/Mermaid, `diagrams.py`, `check.py --browser` with screenshots — driven by **hand-written fixture `page.json` files** (one `math`, one `ai`) | you approve both page types from screenshots before any agent tokens are spent |
| M3 | `/paper` in `quick` mode end-to-end | real paper → real page |
| M4 | `/book` in `quick` mode end-to-end, incl. index + prev/next | real chapter → real page |
| M5 | `standard`: `paper-pipeline.js`, `book-pipeline.js`, full agent roster incl. diagrammer + historian WebSearch + blind solver (code execution for `ai`) | §7 passes on the samples |
| M6 | `deep`: 3-vote verification, deeper history research, completeness critic | fewer flags than standard on the same doc |
| M7 | Polish: `--inline` export, progress persistence, batch runner via `claude -p`, Anki export | |

---

## 9. Risks & mitigations

| Risk | Mitigation |
|---|---|
| Two-column / equation-dense PDFs extract badly | block-level extraction with `sort=True`; agents `Read` the original page as fallback; equations re-typed from the page image |
| Figure crop picks the wrong region | caption-anchored bbox, column-aware; fallback to embedded images; reader confirms mapping; unmatched figures still listed at the end of the page |
| Hallucinated history | grounded in refs + WebSearch confirmation + confidence/source badges (§1.7) |
| Wrong worked examples / solutions | verifier recompute; blind solver; code execution for `ai`; disagreements visible |
| Ugly or broken diagrams | constrained svg palette/size; `diagrams.py` lint; browser check; diagrammer told to abstain when a picture adds nothing |
| Long chapters blow one context | per-subsection agents get only their excerpt + spine |
| Cost creep | `--depth`; counts in §6.4; `quick` for triage |
| Books without PDF bookmarks | heading-size heuristics, then `--pages a-b` |
| Inconsistent voice across parallel agents | shared spine + shared style rules; assembler smooths glossary/notation |

---

## 10. Decision log

| Date | Decision |
|---|---|
| 2026-08-26 | Book domains: **math-heavy** and **AI-heavy** → two formal flavours (§1.9) |
| 2026-08-26 | Historian uses **WebSearch in `standard`** (§1.7) |
| 2026-08-26 | **Diagrams**: Claude generates mermaid / svg / plot diagrams **and** figures are extracted from the PDF (§1.8) |
| 2026-08-26 | The scaffold's product is **two Claude Code skills** (§5) |
| 2026-08-26 | Papers get **self-check questions only**, no exercise sets (§1.10) |
| 2026-08-26 | Inputs are **PDF only** (§1.11) |

| 2026-08-26 | File conventions verified (§5.3); workflows named `*-pipeline` to avoid colliding with the skills |
| 2026-09-05 | **Single-file export** is a second render of the same templates with `inline=True`, not a post-processor: `harness export` (§1.6). Only the libraries a page uses are embedded |
| 2026-09-05 | **Deck export** is an output format of `page.recall`, written by `render` beside every page (Anki text import with stable guids + CSV) and linked from the deck; never new content |
| 2026-09-05 | **Batch runner** = `harness study` per document via subprocess (`harness batch`), the same path the upload panel takes; `--via claude` keeps the original `claude -p "/paper …"` form |
| 2026-09-05 | **EPUB via PyMuPDF's reflow** on the PDF path (fixed A4 layout, page numbers are the layout's); **Markdown converted natively** with synthetic pages so `slice` / `chunk` / anchors stay untouched (§1.11) |

Remaining before M0: drop one sample paper PDF and one sample book PDF (ideally one math, one AI, with PDF bookmarks) into `paper/` and `book/`.

---

## 11. Implementation status (2026-08-26, updated 2026-09-04)

| Milestone | Status | Notes |
|---|---|---|
| M0 scaffold | ✅ | `pyproject.toml` (uv), `CLAUDE.md`, `README.md`, `.gitignore`, git initialised (no commits yet) |
| M1 ingest + slice + chunk | ✅ | PyMuPDF; TOC-matched headings; two-column + margin-note handling; caption-anchored figure crops (margin captions, multi-panel figures); chapter slicing folds bookmarked "Exercises" in; `harness chunk` splits into reading chunks. Tested on *Attention Is All You Need* (8 chunks) and *MML* ch. 2 (11 chunks) |
| M2 design first | ✅ | schemas, `render.py`, `check.py` (schema · content · HTML · headless Chromium + screenshots), `diagrams.py`; fixtures for both page types pass at 0 errors on the **white research-article design** with the base site home page (§1.13) |
| M3 `/paper` skill + quick mode | ✅ (code) | skill runs ingest → chunk → workflow (Notes → writer) → browser check → report |
| M4 `/book` skill + quick mode | ✅ (code) | same shape with slice; render/check exercised with fixture content in a real chapter workdir |
| M5 standard mode | ✅ (code) | ten agents in `.claude/agents/` (incl. `noter`); both pipelines: Notes → spine → per-concept/section explain → verify → revise → batched diagrams; historian WebSearch; blind solver + batched compare; assembler renders + checks. **Optimised (§6.5): 81 → 40 agents for a book chapter, 37 → 25 for a paper**, verified by dry-run against a mock agent runtime |
| M6 deep mode | ✅ (code) | 3-vote verification, deeper history research, completeness critic + patch round |
| M7 polish | ✅ | **Active recall** (`recall` block, `recaller` agent, `harness recall`, spaced practice widget) and the **upgrade path** (`harness upgrade` + `/upgrade`: add a newly-built block to a page that already exists, one agent per block); progress persistence, home page, book index, prev/next. 2026-09-05: **`--inline` single-file export** (`harness export`), **Anki / CSV export of the deck** (written beside every page, linked from the deck, `harness recall --export`), **batch runner** (`harness batch`, `--via claude` for the `claude -p` form), and **EPUB / Markdown input** (`harness/inputs.py`) — all covered by tests that run without a model |

| Portability (gameplan P0–P5) | ✅ code | `harness/runtime.py` + `adapters/{claude,command,api,mock}.py` + `pipelines/*.py` (ports of the JS), `learner.toml`, `harness emit/doctor/study/run`, `upgrade --run`. **Parity tests green** (48): agent counts 3/25/42 and 5/40/77 reproduced under the mock, tiers per call, every prompt byte-for-byte vs the JS via Node, schema parts identical. Claude adapter verified end to end by `doctor --smoke`; Codex / OpenCode / Gemini profiles and the `api` adapter written but not yet exercised (not installed here). Golden real-run parity (P3 exit) still to do. |

The *Attention Is All You Need* page has since been upgraded in place with a mapper-written concept map (10 nodes,
14 edges) and a recaller-written deck (20 cards) — `check --browser` clean at 0 errors, 0 warnings — which is the
`/upgrade` path exercised on a real page.

**The full pipelines are still not exercised with real agents.** A quick-mode end-to-end run on the sample paper was launched but the
subagent was terminated by the account's session limit before writing `page.json`. The first real runs are therefore
still to do: `/paper attention-is-all-you-need.pdf --depth quick`, then `standard`, then
`/book mathematics-for-machine-learning.pdf --chapter 2`. Expect prompt tuning after the first run (that is normal);
the harness surfaces every schema/diagram/render failure so the assembler can fix it in-loop.

**2026-09-04 — workflow evaluation, optimisations landed.** The one real `deep` run on disk (the learning-mechanics paper) was
killed by usage limits after ~55 agents, 30 of them verifiers; its assembler would have had to re-emit a 397 KB page.json by
hand. Every item of that evaluation is now in: deterministic `harness assemble` (+ `parts/crosscut.json` / `parts/run.json`),
`harness recompute` with `worked_example_code` / `example_code`, `harness status`, lenses + tiebreaker at `deep`, one retry for
a dead explainer / tutor, dead-verifier = flag, missing concepts flagged, early diagram batches, deck and map after assembly (one
code path with `/upgrade`), the tutor no longer handed notes it re-reads anyway, per-role format files, word budgets with `check`
warnings, `write` capability for every role that writes a parts file, mid-tier comparer and recheck, per-phase output-token
logging in the JS. Counts: paper 3 / 25 / 34, book 5 / 40 / 57 (§6.4), pinned by the tests; JS and Python pipelines stay
byte-for-byte on every prompt. Not done, deliberately: no real end-to-end run was launched (it costs a full pipeline), so the
first `standard` run after this change should be watched for prompt tuning — `harness assemble` and `recompute` are unit-tested
on both fixtures and on the interrupted run's parts.
