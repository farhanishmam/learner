# Learner — research scope: the education elements

This file defines the **education elements** the Learner harness is committed to: the learning methods a generated
study page uses, what each one is, where it lives on the page, which agent produces it, and which rule makes sure it
is actually there. It is the definitions document behind the shorter "How it teaches" section of `README.md` and the
feature menu in `plan.md` §2. When a block is added to the page format, add its element here in the same pass as
`harness/prompts/content-format.md`, the schema, and `FEATURES` in `harness/upgrade.py`.

Theory anchors below name the phenomenon or tradition an element rests on (for example *testing effect*,
*worked-example effect*). They are pointers for further reading, not citations. Verify and add full references before
using this file as a research statement.

---

## 0. Scope statement

**What Learner is.** A generator of study pages: one PDF paper or one textbook chapter becomes one offline HTML page.
It is not a course, a chat tutor, or a learning-management system. Everything pedagogical happens on that page.

**Who it is for.** A self-directed learner with the source PDF in hand, studying mathematics or machine-learning
material, who will read the page once and come back to it over the following weeks.

**Unit of learning.** For a paper: the *concept* (5–10 per paper, each a concept card). For a book chapter: the
*subsection* (one section block per subsection). Cross-cutting elements (deck, map, glossary, exercises) hang off
those units through `ref` links.

**Constraints that shape every element.**

- The page is static and offline. All learner state (revealed answers, done marks, deck progress) lives in the
  reader's browser in `localStorage` and is never sent anywhere. There is no learner model beyond that.
- Agents never write HTML. An element exists only if it is a field in `harness/schema/*.schema.json`, rendered by
  `harness/render.py` and its templates, and described in `harness/prompts/content-format.md`.
- Every element that can be checked is checked: by the schema (missing field = invalid page), by
  `harness check` (content rules), or by an adversarial agent (recompute, fidelity, coverage, blind solving).
  A page that hides its own error rate teaches false confidence, so verification failures render on the page.
- Two domain flavours, `math` and `ai` (plus `mixed`), change the *shape* of formal blocks, examples, quick checks
  and exercises without changing the set of elements.

**Two design rules.** Each element exists to do a job that reading alone does badly. And an agent that skips an
element does not produce a stylistically weaker page, it produces a page that fails `harness check`.

---

## 1. How an element is defined

Each element below carries the same fields.

| Field | Meaning |
|---|---|
| **Definition** | The learning idea, in one or two sentences, with its theory anchor |
| **On the page** | The block, widget or behaviour the learner meets |
| **Produced by** | The agent (`.claude/agents/*.md`) or the deterministic harness code |
| **Enforced by** | Schema requirement, `harness check` rule, verifier mode, or widget behaviour |
| **Availability** | `core` (schema-required, every page) · `default` (on unless opted out) · `opt-in` · `deep only` · `derived` (mechanical fallback exists, labelled on the page) · `planned` |

Elements are grouped by what the learner is doing: **A** practising, **B** reading exposition, **C** controlling the
reading environment, **D** trusting the material.

---

## 2. Group A — Practice elements (the learner produces something)

### A1. Active recall (retrieval practice)

- **Definition.** The learner answers a prompt *from memory* before seeing the answer. Retrieving a fact strengthens it
  more than re-reading it; re-reading produces the feeling of knowing without the knowing. Anchor: testing effect /
  retrieval practice.
- **On the page.** The **Active recall** deck at the end of every page. One card at a time: prompt only, nothing
  revealed until the learner commits (space or "Show answer"), then the answer, then self-grading. The rendered list
  stays in the HTML so the deck prints and works with JavaScript off. Each card links back to where it is taught
  ("Taught in: …").
- **Produced by.** The `recaller` agent writes `parts/recall.json` from a slim index of the finished cards or
  sections, including their misconceptions and the questions the page already asks. `harness recall <workdir>`
  merges it into `page.recall`. Mechanical fallback: `harness recall --derive` builds a deck from the glossary and
  the page's existing questions, labelled *derived* on the page.
- **Rules that make a card work.** Recall, not recognition: a yes/no prompt or one that contains its own answer is a
  broken card. One fact per card. Answer is the checkable fact first (≤ 60 words), then at most one sentence of why.
  Cards never repeat the page's self-check or quick-check questions (those are the first pass; the deck is the fifth
  pass, weeks later). Every number in an answer is one the agent executed.
- **Enforced by.** `harness/recall.py:recall_issues` and the browser check.

| Rule | Level |
|---|---|
| Deck size guidance: paper 10–25 cards, chapter 12–30 | agent prompt |
| Fewer than 8 or more than 40 cards | warn |
| A concept card or section with no recall card | warn |
| Answer longer than 700 characters | warn |
| Duplicate prompt, very short prompt, `ref` pointing at nothing | warn |
| Duplicate card id | error |
| Deck fails to start in headless Chromium | error |

- **Availability.** `default` (`--no-recall` removes it; +1 agent). `derived` fallback exists. Addable to old pages
  with `/upgrade`.

### A2. Spaced repetition

- **Definition.** Reviews are scheduled so each one lands just before the fact would have been forgotten. Anchor:
  spacing effect; the Leitner box system.
- **On the page.** After grading, a card moves between five Leitner boxes kept in `localStorage`. Known cards go
  quiet for one, three, seven, then twenty-one days. Missed cards return before the learner leaves the session.
  The deck's start panel shows what is due, what is new, what is resting, and when the next card comes back.

| Grade (key) | Effect on the card |
|---|---|
| Missed (1) | Back to box 0, due now, re-queued in this session (a card returns at most twice per session) |
| Hard (2) | Box is never lowered and is raised to at least 1, due in 1 day, re-queued in this session |
| Got it (3) | Box + 1 (cap 4), due after the box's interval |

| Box | Comes back after |
|---|---|
| 0 | same day |
| 1 | 1 day |
| 2 | 3 days |
| 3 | 7 days (from here on the card counts as *resting*) |
| 4 | 21 days |

- **Produced by.** The `RecallDeck` widget in `harness/assets/app.js`. Nothing about progress is written back to the
  harness.
- **Enforced by.** Widget behaviour. Progress is per browser and per page.
- **Availability.** `default`, inseparable from A1.

### A3. Interleaving

- **Definition.** Practice is mixed across concepts rather than blocked one concept at a time. Mixed practice feels
  harder and is remembered better. Anchor: interleaving effect; desirable difficulties.
- **On the page.** The deck order is a stable hash of card ids, so cards from different concepts alternate and the
  order is the same on every load (screenshots and sessions stay comparable). Due cards are practised oldest-first,
  then new cards.
- **Produced by.** `RecallDeck` in `app.js`.
- **Enforced by.** Widget behaviour.
- **Availability.** `default`, part of A1.

### A4. Generation before feedback

- **Definition.** The learner commits to a prediction before seeing the outcome. A committed wrong answer that is
  then corrected sticks; an answer shown first does not. Anchor: generation effect; hypercorrection.
- **On the page.** `predict` recall cards ("what happens if you delete the positional encodings?"); `ai`-flavour quick
  checks and exercises phrased as predict-then-run ("what shape comes out?"); hidden answers everywhere, so the
  learner has to try first.
- **Produced by.** `recaller` (cards), `tutor` (quick checks), `exercise-writer` (exercises).
- **Enforced by.** `predict` is one of the seven card kinds a deck must mix (A6). Hidden answers are native
  `<details>` elements, closed on first load.
- **Availability.** `default`.

### A5. Elaborative interrogation

- **Definition.** The learner answers *why* a fact holds, connecting it to the rest of the model instead of storing it
  loose. Anchor: elaborative interrogation; self-explanation.
- **On the page.** `why` recall cards; `:::why` boxes attached to proofs explaining the proof strategy; the deep-mode
  ablation box "what breaks if you remove this" (B13).
- **Produced by.** `recaller` (`why` cards), `tutor` and `explainer` (`:::why` in formal blocks). The ablation box
  has no producer yet (see B13).
- **Enforced by.** Card-kind mix rule (A6); `math` flavour asks for a `:::why` with every collapsed proof
  (content-format.md, agent prompts).
- **Availability.** `default` for cards and `:::why`; ablation `planned`.

### A6. Retrieval by kind (cued recall)

- **Definition.** Each card names *what* must be retrieved, and a deck must mix those kinds. A deck of twelve
  definitions drills vocabulary and nothing else.
- **On the page.** Every card carries one of seven kinds, shown as a coloured label.

| Kind | What the learner retrieves |
|---|---|
| `definition` | state a definition |
| `formula` | write an equation from memory |
| `why` | give the reason, or what breaks without it |
| `compute` | run the procedure on a tiny input |
| `compare` | separate two ideas that blur together |
| `predict` | say what happens before checking |
| `cloze` | fill the `___` blank in the prompt |

- **Produced by.** `recaller`.
- **Enforced by.** Fewer than three kinds in a non-derived deck: warn. A `cloze` prompt without `___`: warn. Unknown
  kind: warn, shown as `why`.
- **Availability.** `default`.

### A7. Metacognitive calibration

- **Definition.** The learner sees the gap between "I read it" and "I can produce it". Anchor: judgments of learning;
  monitoring accuracy.
- **On the page.** Self-grading after every card (missed / hard / got it); a first-try score at the end of a session
  ("attempted N, right on the first try M"); due / new / resting counts before a session; "Practise what you missed".
- **Produced by.** `RecallDeck` in `app.js`.
- **Enforced by.** Widget behaviour.
- **Availability.** `default`.

### A8. First-pass comprehension checks

- **Definition.** Short questions with hidden answers that test understanding right after reading, before anything is
  scheduled. Distinct from the deck: these are the first pass, the deck is the return visit.
- **On the page.** Papers: a **Self-check** section of 5–8 questions spanning the concepts. Book chapters: 2–3
  **Quick check** questions per section, written to test understanding rather than recall ("what if we drop X?",
  "what shape comes out?"). Answers are hidden until asked.
- **Produced by.** `assembler` (self-check), `tutor` (quick checks).
- **Enforced by.** Schema: `self_check` required for papers (min 1), `quick_check` required per section (min 1).
  `harness check`: fewer than 5 self-check questions: warn. The recaller receives these under `already_asked` and
  must not repeat them.
- **Availability.** `core`.

### A9. Graduated exercises with faded guidance (book chapters)

- **Definition.** A ladder of problems whose difficulty is chosen, not accidental, with support that fades: a hint
  first, the full solution second, both hidden until asked. Anchor: worked-example to problem-solving fading;
  desirable difficulties.
- **On the page.** The **Exercises** section: ★ warm-ups (one idea, one step), ★★ solid practice (combine two ideas
  or several steps), ★★★ stretch (prove, generalise, implement and explain). Each exercise names the sections it
  draws on, reveals a hint, then a worked solution, and carries a *verified* badge or a *solver disagreed* note.
  A "done" checkbox per exercise is remembered per browser.
- **Produced by.** `exercise-writer` writes 6–12 exercises at roughly 40 % ★ / 40 % ★★ / 20 % ★★★, every section
  covered. Blind `solver` agents re-solve each one without the reference (D1). Reveal and done state: `app.js`.
- **Enforced by.** Schema: `exercises` required, `difficulty` 1–3, `problem` and `solution` required. `harness check`:
  fewer than 6 exercises: warn; a missing difficulty level: warn; a solver disagreement: warn; unverified solution:
  info; no hint: info; `section_ids` pointing at an unknown section: warn.
- **Availability.** `core` for book chapters. Papers deliberately get self-check questions only (plan.md §1.10).

### A10. The book's own exercises

- **Definition.** The end-of-chapter problems the author set, solved in full, so the learner can check their own
  attempt against a worked solution rather than an answer key.
- **On the page.** Exercises marked `origin: book`, keeping the book's numbering in the title, quoted faithfully.
- **Produced by.** `exercise-writer`, when `harness slice` finds an exercises section in the chapter.
- **Enforced by.** Same rules as A9; blind-solved like any generated exercise.
- **Availability.** `core` when extractable.

---

## 3. Group B — Exposition elements (how content is taught)

### B1. Worked examples with every step shown

- **Definition.** A complete solution on specific numbers or objects, every intermediate value visible, ending in a
  result the learner can check. Studying a complete solution teaches a novice more than struggling unaided, and a
  skipped step is where the learning stops. Anchor: worked-example effect (cognitive load theory).
- **On the page.** Every concept card ends in a worked example on the smallest instance that still shows the mechanism
  (3 tokens, a 2×2 matrix, d = 2). Every book section has at least one, two if the section has two mechanisms.
  "Consider a matrix A…" is not a worked example; "Let A = [[1,2],[3,4]]… so AB = …" is.
- **Produced by.** `explainer` (papers), `tutor` (books). Both compute the numbers with Python in Bash and paste the
  output; arithmetic in the head is not allowed.
- **Enforced by.** Schema: `worked_example` required on every concept; `examples` (min 1) required on every section.
  `harness check`: a short example or one with no concrete numbers: warn (papers); no example of at least 200
  characters: warn (books). A `verifier` in *recompute* mode reruns every calculation; any mismatch, even rounding,
  is an issue that triggers a revision and recheck.
- **Availability.** `core`.

### B2. End-to-end walkthrough and step-by-step breakdown

- **Definition.** The whole method run once on a toy instance, so the learner sees how the pieces compose, not only
  each piece in isolation.
- **On the page.** Papers: a **Walkthrough** section, setup plus numbered steps, with real tensors or values at every
  step and diagrams placeable per step. Books: each section's **Breakdown** walks the subsection in the book's order
  as numbered steps, defining every new term when it first appears.
- **Produced by.** `explainer` (walkthrough is one of its assignments), `tutor` (breakdown).
- **Enforced by.** Schema: `breakdown` required per section; `walkthrough` optional for papers but its absence is a
  check warning.
- **Availability.** `core` (books), `default` (papers).

### B3. Structure-mapping analogies

- **Definition.** An analogy that says explicitly what corresponds to what, and where the mapping breaks. An analogy
  that maps structure transfers reasoning; one that only sounds friendly transfers vocabulary. Anchor:
  structure-mapping theory of analogy.
- **On the page.** One `:::analogy` per book section (mandatory), one in the paper's **Big picture**, and analogies
  inside concept cards where they help. The ELI-12 TL;DR carries one analogy.
- **Produced by.** `tutor` (section analogy), `reader` (big-picture analogy and the ELI-12 analogy, in the spine),
  `explainer` (inside concept cards).
- **Enforced by.** Schema: `analogy` required per section. `harness check`: an analogy under 80 characters: warn.
  The tutor prompt: "a decorative analogy is worse than none".
- **Availability.** `core` (books), `default` (papers).

### B4. Confronting misconceptions

- **Definition.** The wrong model is named and corrected. A wrong prior survives being ignored; it has to be stated to
  be replaced. Anchor: refutation texts; conceptual change.
- **On the page.** **Common misconceptions** (1–3 per concept card) rendered as `:::pitfall`; **Pitfalls** per book
  section, written as the actual mistakes students make here (wrong order, dropped hypothesis, shape mismatch).
  These are also the recaller's best source of cards.
- **Produced by.** `explainer`, `tutor`.
- **Enforced by.** `harness check`: a section with no pitfalls: info. The recaller's index carries each card's
  misconceptions.
- **Availability.** `default`.

### B5. Advance organisers

- **Definition.** A frame built before the details arrive, so details have something to attach to. Anchor: advance
  organisers; schema theory.
- **On the page.** **TL;DR at three levels** (ELI-12 with one analogy and no jargon; student, defining the key terms
  with one formula; expert, with hyperparameters, exact claims and what is new), shown as tabs whose choice is
  remembered. **Big picture** (problem, why it mattered, core idea) before any mechanism. For books, the **Chapter
  map** listing every subsection with a one-liner, plus an **Overview** of the goal and what it builds on.
- **Produced by.** `reader` (TL;DR, big picture and prerequisites all live in the spine), `assembler` (book overview
  and chapter map).
- **Enforced by.** Schema: `tldr` with all three levels required for papers; `big_picture` required for papers;
  `overview.goal` and `overview.map` required for books.
- **Availability.** `core`.

### B6. Activating prior knowledge

- **Definition.** New material binds to what the learner already has, so the page first checks that it is actually
  there. Anchor: prior-knowledge activation.
- **On the page.** **Before you read**: each prerequisite with why it is needed and a one-paragraph refresher.
- **Produced by.** `reader` lists prerequisites in the spine; `assembler` places them.
- **Enforced by.** Schema: each prerequisite needs a `name` and a `refresher`. Missing block: info.
- **Availability.** `default`.

### B7. Dual coding

- **Definition.** Two representations of one idea, carrying the same content, are stored better than one. Anchor:
  dual-coding theory; multimedia learning.
- **On the page.** Figures cropped from the PDF, placed next to the concept they illustrate, each with a page number
  and a **why it matters** note saying what to look at. Generated diagrams in three kinds: Mermaid for processes and
  graphs, inline SVG for spatial and tensor layouts, matplotlib plots for anything quantitative. Captions say what
  to look at, not what the diagram is. For `ai` material, the same object appears as math, as code with shapes in
  comments, and as prose.
- **Produced by.** `harness ingest` (figure crops), `reader` (which figure illustrates what), `diagrammer` (one good
  diagram per concept is the norm, two at most, none if a sentence would do), `harness diagrams` (executes plot
  scripts, lints Mermaid and SVG).
- **Enforced by.** Schema: every figure needs a caption; every diagram an id, kind, caption, source and placement.
  `harness check --browser`: Mermaid and KaTeX errors are issues; every plot script must run.
- **Availability.** `default`.

### B8. Formal treatment in the domain's own register

- **Definition.** The precise statement, in the notation the source uses, so the page and the source can be read
  together. The register follows the domain flavour.
- **On the page.** `math`: `:::definition`, `:::theorem`, `:::lemma`, `:::proof` (collapsed, learner expands) with a
  `:::why` explaining the proof strategy, and a counterexample where a hypothesis is essential. `ai`: pseudocode
  **and** a runnable NumPy/PyTorch snippet with tensor shapes in comments. Books keep the book's numbering
  (Definition 2.1, Theorem 2.3).
- **Produced by.** `explainer`, `tutor`; `reader` sets `meta.domain`.
- **Enforced by.** Schema: `formal` required per concept card. Verifier *fidelity* mode compares every definition and
  theorem against the PDF page (extracted math is lossy, so agents read the PDF for exact formulas).
- **Availability.** `core` (papers), `default` (books).

### B9. Chunking and dependency order

- **Definition.** Working memory is small. Material arrives in pieces small enough to hold, in an order where each
  piece needs only what came before it. Anchor: chunking; cognitive load.
- **On the page.** Concept cards are ordered so prerequisites come first and each card lists what it **depends on**,
  linked. Cards are sized to 4–8 minutes of reading. Book sections follow the book's order.
- **Produced by.** `reader` orders the concepts and assigns ids; `explainer` keeps `depends_on`. Upstream, the
  document itself is read in chunks by `noter` agents so no agent ever holds the whole text.
- **Enforced by.** `harness check`: a `depends_on` reference to an unknown concept: error.
- **Availability.** `core`.

### B10. Concept mapping

- **Definition.** Expertise is the graph of ideas, not the list. Nodes are the ideas a learner must own; edges are
  the relationships, each explained. Anchor: concept maps.
- **On the page.** An interactive **concept map** pane: click a node for what the idea *is* (1–3 sentences), click an
  arrow for *how* the two connect (2–4 sentences: what flows from one to the other, what breaks if the link is cut,
  where the source makes the link). The edge summaries are the point; they are the only place on the page that says
  how two ideas connect. A read-aloud summary walks the map in reading order. Layout is deterministic (layered, no
  physics), so the picture is stable.
- **Produced by.** `mapper` writes `parts/concept-graph.json` from a slim index; `harness graph <workdir>` merges it.
  Fallback: `harness graph --derive` builds a bare map from the cards' `depends_on` lists (papers only), labelled
  *derived*.

| Constraint | Value |
|---|---|
| Nodes | 6–15; one per concept card or section, plus at most 3–4 extras (the problem, a prerequisite, a headline result) |
| Edges | 1–3 per node; connected; no self-loops or duplicate pairs |
| Node kinds | concept, mechanism, theorem, result, problem, prerequisite |
| Edge kinds | depends-on, uses, part-of, produces, motivates, generalizes, proves, example-of, contrasts-with, equivalent-to, other |

- **Enforced by.** Schema (`graph_node`, `graph_edge`); `harness graph` drops dangling edges and reports them; edges
  the source never spells out are listed under `unsure` and become `info` flags in `page.verification`; the browser
  check fails a map that does not lay out.
- **Availability.** `opt-in` (`--graphs`, +1 agent). `derived` fallback for papers. Addable to old pages with
  `/upgrade`.

### B11. Narrative and historical context

- **Definition.** Ideas are remembered by where they came from and what problem forced them. Anchor: narrative
  context; situated understanding.
- **On the page.** The **Lineage** timeline (Mermaid) plus one card per entry: 3–6 works the paper built on and 3–6
  that built on it, each with what it did, the specific mechanism taken or given (never "influenced"), a confidence
  (high / med / low) and a source. Unconfirmed entries carry a *verify* badge.
- **Produced by.** `historian`, starting from the paper's own reference list, confirming successors with web search.
  In deep mode every entry is web-confirmed and 2–3 extra successors are sought.
- **Enforced by.** Schema: every entry needs `relation`, `confidence`, `source`. Verifier *lineage* mode checks each
  source resolves. Fabricating a citation, URL, year or author list is forbidden; `unconfirmed` is an acceptable
  answer and is shown.
- **Availability.** `default` (papers only). Missing block: warn.

### B12. Critical reading of results

- **Definition.** Reading evidence as a reviewer would: what is claimed, which table or figure carries it, how to
  read that table, and what to be sceptical of.
- **On the page.** **Results decoded** (claim, evidence, how to read, caveats) and **Limitations** with what later
  work fixed.
- **Produced by.** A `reader` agent in the "results interpreter" role (the paper pipeline's Research phase), which
  reads the experiments, results, tables and ablation sections and writes `parts/results.json`.
- **Enforced by.** Schema: each result needs `claim` and `evidence`. Missing block: info.
- **Availability.** `default` (papers only).

### B13. Ablation: what breaks if you remove it

- **Definition.** Understanding a component by removing it. A deeper form of elaborative interrogation (A5).
- **On the page.** A "What breaks without it" callout on a concept card, rendered whenever the card has an
  `ablation` field.
- **Produced by.** Nobody yet. The field exists in `paper.schema.json`, in the paper pipeline's concept output
  schema, and in the paper template, but no agent prompt asks for it at any depth. `plan.md` §2 and the README
  describe it as a deep-mode element; the producer still has to be added to the explainer prompt (or a dedicated
  deep-mode pass).
- **Enforced by.** Optional schema field `ablation`; no check rule.
- **Availability.** `planned` (schema and renderer done, producer missing). Intended: `deep only`, papers.

### B14. Consolidation

- **Definition.** One place to compress what was just read into something scannable later, and a pointer to what
  comes next.
- **On the page.** **Glossary** (papers) or **Key terms** (books), one definition per term even when several cards
  define it; a printable **Cheat sheet**; **Further reading** with a *why* per item; for books, a **bridge to the
  next chapter**.
- **Produced by.** `assembler`, which alone sees the whole page.
- **Enforced by.** Schema: `summary.cheat_sheet` required for books. Missing glossary: warn (papers). Further-reading
  items only when the assembler is confident they exist; URLs only when sure.
- **Availability.** `core` (book cheat sheet), `default` (rest).

---

## 4. Group C — Reader control and environment

### C1. Segmenting and self-pacing

- **Definition.** The learner controls the pace and the page remembers where they stopped. Anchor: segmenting
  principle; learner control.
- **On the page.** Sticky table of contents with scroll-spy; a thin reading-progress bar; `j` / `k` keys to move
  between sections; TL;DR tab choice, revealed answers, done marks and theme all remembered per browser.
- **Produced by.** `app.js`.
- **Availability.** `core`.

### C2. Hidden-until-asked content

- **Definition.** Answers, hints, solutions and proofs are closed on first load so the learner attempts before
  reading. The reveal is a deliberate act.
- **On the page.** Native `<details>` elements with clear summaries ("Show hint", "Show solution"), page-wide
  reveal-all / hide-all, `:::hidden` and `:::proof` callouts collapsed by default.
- **Produced by.** Templates and `app.js`.
- **Enforced by.** `harness check` HTML audit: every `<details>` must have a summary.
- **Availability.** `core`.

### C3. Traceability

- **Definition.** The page is a way into the source, never a replacement for it. Every claim can be followed back.
- **On the page.** A source anchor on every concept, section and card (`p. 4 · §3.2.1 · eq. 1`; `pp. 25–28` for
  books); a page number on every cropped figure; a provenance badge on every image (from the paper vs generated);
  "Taught in" links on recall cards; `ref` links on map nodes.
- **Produced by.** `reader` (anchors in the spine), every writing agent (kept and refined), `harness ingest`
  (figure pages).
- **Enforced by.** Quality bar (plan.md §7): every concept or section carries a `source_anchor`, every figure a page,
  every diagram a caption.
- **Availability.** `core`.

### C4. Honest uncertainty

- **Definition.** What could not be confirmed is printed, never dropped. Studying from material that hides its own
  error rate teaches false confidence.
- **On the page.** **Verification notes**: recompute disagreements, fidelity issues, unconfirmed lineage, uncovered
  sections, exercise solver disagreements, unsure map edges; the depth the page was built at.
- **Produced by.** `assembler` collects every unresolved flag into `page.verification`; merge commands add their own.
- **Enforced by.** Assembler non-negotiable: never drop a flag; never invent content to fill a required field.
- **Availability.** `core`.

### C5. Access conditions

- **Definition.** The material is usable wherever and however the learner studies.
- **On the page.** Opens from disk with no network (KaTeX, highlight.js, Mermaid vendored); light by default with a
  dark toggle that re-themes diagrams; a print stylesheet; keyboard operation of the deck (space reveals, 1 / 2 / 3
  grades) and of the page (`j` / `k`).
- **Availability.** `core`.

---

## 5. Group D — Trust guarantees behind the pedagogy

These are not learning methods, but the elements above only work if the content is right. Each is an adversary for
one kind of artefact; whatever fails surfaces in C4.

| Artefact | Check | Who | Depth behaviour |
|---|---|---|---|
| Worked example | *recompute*: rerun every number in Python | `verifier` per card | deep: 3 independent votes, rejected if ≥ 2 fail |
| Concept card / section | *fidelity*: nothing the source does not support | `verifier` | same |
| Book chapter | *coverage*: every subsection, definition and theorem taught | `verifier` + `harness check` (uncovered section = error) | same |
| Exercise solution | blind re-solve, never shown the reference; code executed for `ai` | one `solver` per exercise, one batched comparer | deep: 3 solvers |
| Lineage entry | source resolves; web-confirmed | `historian`, `verifier` *lineage* | deep: every entry confirmed |
| Whole page | completeness critic lists gaps a learner would hit, then a patch round | `verifier` as critic | deep only |
| Rendering | schema, content rules, HTML audit, headless Chromium (KaTeX, Mermaid, console, deck start, map layout) | `harness check --browser` | all |

`quick` depth skips all agent verification (noters plus one writer) and the page says so in its verification block.

---

## 6. Coverage matrix

| # | Element | Paper | Book | Availability | Enforced by |
|---|---|---|---|---|---|
| A1 | Active recall deck | ✓ | ✓ | default, derived fallback | recall rules, browser check |
| A2 | Spaced repetition (Leitner) | ✓ | ✓ | default | widget |
| A3 | Interleaving | ✓ | ✓ | default | widget |
| A4 | Generation before feedback | ✓ | ✓ | default | card kinds, hidden answers |
| A5 | Elaborative interrogation | ✓ | ✓ | default; ablation planned | card kinds, `:::why` |
| A6 | Retrieval by kind | ✓ | ✓ | default | ≥ 3 kinds warn |
| A7 | Metacognitive calibration | ✓ | ✓ | default | widget |
| A8 | Self-check / quick checks | ✓ | ✓ | core | schema, check |
| A9 | ★/★★/★★★ exercises, hint → solution | — | ✓ | core | schema, check, blind solver |
| A10 | Book's own exercises solved | — | ✓ | core when present | as A9 |
| B1 | Worked examples, every step | ✓ | ✓ | core | schema, check, recompute |
| B2 | Walkthrough / breakdown | ✓ | ✓ | default / core | schema, check |
| B3 | Structure-mapping analogy | ✓ | ✓ | default / core | schema, check |
| B4 | Misconceptions / pitfalls | ✓ | ✓ | default | check (info) |
| B5 | Advance organisers (TL;DR ×3, big picture, map) | ✓ | ✓ | core | schema |
| B6 | Prerequisites with refreshers | ✓ | ✓ | default | schema |
| B7 | Dual coding (figures, diagrams, math + code) | ✓ | ✓ | default | schema, diagrams, browser |
| B8 | Formal block in domain register | ✓ | ✓ | core / default | schema, fidelity |
| B9 | Chunking and dependency order | ✓ | ✓ | core | check (error) |
| B10 | Concept map | ✓ | ✓ | opt-in, derived fallback (papers) | schema, graph merge, browser |
| B11 | Lineage | ✓ | — | default | schema, lineage check |
| B12 | Results decoded, limitations | ✓ | — | default | schema |
| B13 | Ablation box | ✓ | — | planned (schema + renderer only; intended deep only) | schema (optional) |
| B14 | Glossary, cheat sheet, further reading, bridge | ✓ | ✓ | core / default | schema, check |
| C1 | Segmenting and self-pacing | ✓ | ✓ | core | widget |
| C2 | Hidden-until-asked | ✓ | ✓ | core | HTML audit |
| C3 | Traceability | ✓ | ✓ | core | quality bar |
| C4 | Honest uncertainty | ✓ | ✓ | core | assembler rule |
| C5 | Offline, print, dark, keyboard | ✓ | ✓ | core | browser check |

---

## 7. Boundaries

**Done since the first draft** (output formats, not new elements):

- Anki / CSV export of the recall deck (2026-09-05). `render` writes both files beside every page that shows a deck and
  the deck links them; the Anki file keeps stable note ids so a re-import after `/upgrade` updates the same notes. The
  cards are unchanged: the same prompts, answers, hints and "taught in" pointers, in a format another scheduler reads.
- A single-file copy of a page (`harness export`), so a page can be read where the library is not.

**Not in scope as of this writing.** No design or code exists for these; they are listed so the boundary is explicit
and a future decision is a conscious one.

- Recognition-style quizzes (multiple choice, true/false). The deck is defined as retrieval, and a yes/no card is
  treated as broken.
- A learner model or adaptive sequencing beyond per-card Leitner boxes. Scheduling is per page and per browser;
  there is no cross-page deck, no sync across devices, and no scheduler that reorders exposition.
- Grading or scoring beyond self-grading. The first-try score is for the learner's own calibration only.
- Gamification (streaks, points, leaderboards).
- Live tutoring on the page. Pages are static and offline; all agent work happens at generation time.
- Collaborative features (shared annotations, comments).
- Audio / video material and scanned images (plan.md §1.11). EPUB and Markdown are accepted since 2026-09-05, as
  inputs only: they reach the same work directory a PDF does, and no teaching element changes.

---

## 8. What can be measured today

Instrumentation that exists, all of it per browser and never transmitted:

- Deck progress in `localStorage`: per card, its box, number of attempts, number of misses, next due time.
- Per-session first-try score and the set of missed cards (in memory during the session).
- Revealed answers, done exercises, chosen TL;DR tab, theme.
- `window.__learnerStats` after render (card count, map node and edge count), read by `harness check --browser`.

Not measured: reading time per section, which map edges were opened, whether the deck changes retention relative to
re-reading. Any study of the elements' effect would need an explicit, consented export of the browser state; the
harness deliberately does not collect it.

---

## 9. Adding an education element

An element is finished when all of the following exist. A feature that needs a full pipeline re-run is not finished.

1. A field in `harness/schema/*.schema.json` and a section in `harness/prompts/content-format.md` or its per-block files (the single source
   of truth every agent reads).
2. A renderer path: template or macro in `harness/templates/`, styling in `harness/assets/style.css`, any widget in
   `harness/assets/app.js`, working offline, in light and dark, and in print.
3. A producer: an agent prompt in `.claude/agents/` writing a `parts/*.json` file, wired into the pipelines, or
   deterministic harness code.
4. An enforcer: a schema requirement or a `harness check` rule for what the element must contain, and where the
   element can be wrong, an adversary whose failures land in `page.verification`.
5. A merge command and an entry in `FEATURES` in `harness/upgrade.py` so `/upgrade` can add it to pages that already
   exist, with a mechanical `--derive` fallback where one is possible.
6. Its definition in this file, its row in the coverage matrix, and its line in the README's "How it teaches" table.
