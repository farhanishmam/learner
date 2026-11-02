# harness/agents/ — the role prompts

One Markdown file per role, and **this is the source**: `.claude/agents/*.md` and `.opencode/agent/*.md` are generated
from it by `uv run harness emit` (do not edit those). The frontmatter is harness-neutral: `name`, `description`, and
`capabilities` drawn from `read, grep, shell, write, web, fetch`, which `emit` maps onto each harness's tool names.
Every role that must write a `parts/*.json` file has `write`; the blind solver deliberately does not.

| Role | Tier | What it does |
|---|---|---|
| `noter` | fast | Reads **one** chunk (a few pages) and returns structured notes. Many run in parallel, so no agent ever reads a whole paper. |
| `reader` | frontier | Builds the *spine* every other agent shares: metadata, TL;DR at three levels, the list of concepts or sections with source anchors, prerequisites, which figure illustrates what. |
| `explainer` | frontier | One concept card per concept (or the end-to-end walkthrough): intuition, formal statement, a worked example with computed numbers, misconceptions, dependencies. |
| `tutor` | frontier | One subsection of a chapter: core idea, structural analogy, breakdown, the book's own notation, worked examples, pitfalls, quick checks. |
| `verifier` | frontier; mid for the comparer and the post-revision recheck | Adversarial checker: fidelity against the source, recomputed numbers, lineage sources, section coverage, or a blind solution against the reference. Defaults to "problem found". |
| `historian` | frontier | The lineage, from the paper's own references, confirmed by web search. Every entry carries a confidence and a source. |
| `diagrammer` | mid | Mermaid for processes and graphs, inline SVG for spatial figures, matplotlib scripts for plots. One per batch of four cards. |
| `exercise-writer` | frontier | The ★ / ★★ / ★★★ ladder for a chapter, each with a hint and a fully worked solution. |
| `solver` | frontier | Solves an exercise **blind** (never sees the reference solution) with full working. |
| `mapper` | frontier | The concept graph: ideas as nodes, explained relationships as edges. Runs after assembly from a slim index of the finished page. |
| `recaller` | frontier | The active-recall deck: prompt, short checkable answer, a link to where it is taught. Runs after assembly. |
| `assembler` | frontier | The last agent: glossary, self-check, cheat sheet, further reading, the lineage timeline into `parts/crosscut.json`, then `harness assemble`, then fixes whatever `check` reports. |
| `general-tutor` | frontier (mid for the interview turn) | Learner General's tutor: one tool-less call per chat turn, returning the next turn as JSON (`harness/general/turn.schema.json`): the interview questions, the plan, one chunk with its diagrams, widgets, worked steps and check, or the wrap-up. `capabilities: []`. |
| `asker` | mid | The tool-less role behind highlight-and-ask on served pages: one short answer in the page's own notation. `capabilities: []`. |

Tiers are what `learner.toml` maps onto models per harness (`fast` / `mid` / `frontier`; the frontier is the CLI's
default). The prompts each role receives are built in [pipelines/](../pipelines/README.md); the format every role must
produce is in `../prompts/content-format.md` plus the one block file its output needs.
