export const meta = {
  name: 'book-pipeline',
  description: 'Book chapter -> study page: reader orients, one tutor per subsection, verifiers check fidelity / coverage / numbers (deep: two lenses + a tiebreaker), diagrammers draw per batch of sections, exercise-writer builds the ★/★★/★★★ set, blind solvers verify every solution (deep: two, a third only where the comparer cannot tell), the assembler writes the cross-cutting content and runs `harness assemble`. Kept in lockstep with harness/pipelines/book.py.',
  whenToUse: 'Called by the /book skill after `uv run harness slice` + `chunk`. args: { workdir: "work/book/<slug>/chapters/chNN", depth: "quick"|"standard"|"deep", chunks: [...], graphs: true|false, recall: true|false (default true) }. The recall deck and the concept map are added AFTER this workflow by the skill (recall-pipeline / graph-pipeline, the same path /upgrade uses).',
  phases: [
    { title: 'Notes', detail: 'batched noters (~26k chars each) — no agent reads the whole chapter' },
    { title: 'Orient', detail: 'reader builds the chapter spine' },
    { title: 'Teach', detail: 'one tutor per subsection (one retry if it returns nothing)' },
    { title: 'Check', detail: 'standard: one verifier per section; deep: fidelity+coverage and recompute lenses in parallel, a tiebreaker only when they split' },
    { title: 'Diagram', detail: 'one diagrammer per batch of 4 sections, starting as soon as that batch is checked' },
    { title: 'Exercises', detail: 'exercise-writer (sees all sections)' },
    { title: 'Solve', detail: "blind solver per exercise (deep: 2, a third only where the comparer says 'unclear'), one batched comparer per round" },
    { title: 'Assemble', detail: 'assembler writes parts/crosscut.json + parts/run.json, then `harness assemble` (parts -> page.json -> recompute -> diagrams -> render -> check)' },
  ],
}

// ----------------------------------------------------------------------------- args
const workdir = args && args.workdir
const depth = (args && args.depth) || 'standard'
const graphs = !!(args && args.graphs)          // --graphs: the quick writer draws the map itself; standard/deep add it after assembly (graph-pipeline)
const recallOn = !(args && args.recall === false)  // the deck likewise
if (!workdir) throw new Error('args.workdir is required, e.g. work/book/<slug>/chapters/ch02')
if (!['quick', 'standard', 'deep'].includes(depth)) throw new Error(`unknown depth ${depth}`)
const bookdir = workdir.replace(/\/chapters\/[^/]+\/?$/, '')
const FORMAT = 'harness/prompts/content-format.md'
const SCHEMA = 'harness/schema/book.schema.json'
let agentCount = 0
const spawn = (prompt, opts) => { agentCount++; return agent(prompt, opts) }
const spent = () => { try { return (typeof budget !== 'undefined' && budget && typeof budget.spent === 'function') ? budget.spent() : null } catch (e) { return null } }
const t0 = spent() || 0
const tokensAt = {}
const mark = (name) => { const s = spent(); if (s !== null) { tokensAt[name] = s - t0; log(`[tokens] after ${name}: ${Math.round((s - t0) / 1000)}k output tokens so far`) } }
const DEAD_VERIFIER = { where: 'verifier', issue: 'the verifier returned nothing; this was not verified', severity: 'warn' }

// ----------------------------------------------------------------------------- batching helpers
const NOTE_BATCH_CHARS = 26000
const NOTE_BATCH_MAX = 4
const DIAGRAM_BATCH = 4
const IS_REFS = (c) => /^(references|bibliography)\b/i.test(c.title || '')
const groupsOf = (arr, n) => { const out = []; for (let i = 0; i < arr.length; i += n) out.push(arr.slice(i, i + n)); return out }
const batchByChars = (arr, maxChars, maxCount) => {
  const out = []; let cur = []; let size = 0
  for (const x of arr) {
    const n = x.chars || 6000
    if (cur.length && (size + n > maxChars || cur.length >= maxCount)) { out.push(cur); cur = []; size = 0 }
    cur.push(x); size += n
  }
  if (cur.length) out.push(cur)
  return out
}
const slimNote = (n) => ({ id: n.chunk_id, title: n.title, pages: n.pages, summary: n.summary, key_points: n.key_points,
  terms: n.terms, defines: (n.definitions || []).map(d => d.term), equations: (n.equations || []).map(e => `${e.name} (p.${e.page})`),
  claims: (n.claims || []).map(c => c.claim), figures: n.figures, questions: n.questions_a_learner_would_ask })
const pid = (id) => id.replace(/\./g, '-')

// ----------------------------------------------------------------------------- schemas (structured output)
const MD = { type: 'string' }
const ISSUE = { type: 'object', required: ['where', 'issue', 'severity'], properties: { where: MD, issue: MD, severity: { type: 'string', enum: ['error', 'warn', 'info'] }, fix: MD } }
const DIAGRAM = { type: 'object', required: ['id', 'kind', 'caption', 'source', 'placement'], properties: { id: MD, kind: { type: 'string', enum: ['mermaid', 'svg', 'plot'] }, title: MD, caption: MD, source: MD, placement: MD } }
const CHUNK = { type: 'object', required: ['id', 'title', 'file', 'pages'], properties: { id: MD, title: MD, file: MD, pages: MD, chars: { type: 'integer' }, figures: { type: 'array', items: MD }, section_id: MD } }
const CHUNKS = { type: 'object', required: ['chunks'], properties: { chunks: { type: 'array', items: CHUNK } } }
const NOTES = {
  type: 'object', required: ['chunk_id', 'title', 'pages', 'summary', 'key_points', 'definitions', 'equations', 'claims', 'figures', 'terms', 'questions_a_learner_would_ask'],
  properties: {
    chunk_id: MD, title: MD, pages: MD, summary: MD,
    key_points: { type: 'array', items: MD },
    definitions: { type: 'array', items: { type: 'object', required: ['term', 'definition'], properties: { term: MD, definition: MD, page: MD } } },
    equations: { type: 'array', items: { type: 'object', required: ['name', 'latex', 'page'], properties: { name: MD, latex: MD, page: MD, note: MD } } },
    claims: { type: 'array', items: { type: 'object', required: ['claim', 'evidence'], properties: { claim: MD, evidence: MD, page: MD } } },
    figures: { type: 'array', items: { type: 'object', required: ['id', 'what_it_shows'], properties: { id: MD, what_it_shows: MD } } },
    terms: { type: 'array', items: MD },
    questions_a_learner_would_ask: { type: 'array', items: MD },
  },
}
const NOTES_BATCH = { type: 'object', required: ['notes'], properties: { notes: { type: 'array', minItems: 1, items: NOTES } } }
const SPINE = { type: 'object', required: ['meta', 'overview', 'sections'], properties: { meta: { type: 'object', required: ['book_title', 'chapter_title', 'domain'], properties: { book_title: MD, authors: { type: 'array', items: MD }, chapter_number: MD, chapter_title: MD, domain: { type: 'string', enum: ['math', 'ai', 'mixed'] }, study_minutes: { type: 'integer' }, pages: MD } }, tldr: { type: 'object', required: ['eli5', 'student', 'expert'], properties: { eli5: MD, student: MD, expert: MD } }, prerequisites: { type: 'array', items: { type: 'object', required: ['name', 'refresher'], properties: { name: MD, why_needed: MD, refresher: MD } } }, overview: { type: 'object', required: ['goal', 'map'], properties: { goal: MD, builds_on: MD, map: { type: 'array', items: { type: 'object', required: ['id', 'title', 'one_liner'], properties: { id: MD, title: MD, one_liner: MD } } } } }, sections: { type: 'array', minItems: 1, items: { type: 'object', required: ['id', 'title', 'file', 'pages'], properties: { id: MD, title: MD, file: { type: 'string', description: 'path of the section markdown, e.g. work/book/<slug>/chapters/ch02/sections/2-1.md' }, pages: MD, notation_notes: MD, figure_ids: { type: 'array', items: MD }, subsections: { type: 'array', items: MD } } } }, exercises_section: { type: 'object', properties: { present: { type: 'boolean' }, file: MD, pages: MD } }, figure_placements: { type: 'array', items: { type: 'object', required: ['id', 'placement'], properties: { id: MD, placement: MD, why_it_matters: MD } } } } }
const SECTION = {
  type: 'object', required: ['id', 'title', 'core_idea', 'analogy', 'breakdown', 'examples', 'pitfalls', 'quick_check', 'source_anchor'],
  properties: { id: MD, title: MD, core_idea: MD, analogy: MD, breakdown: MD, formal: MD, examples: { type: 'array', minItems: 1, items: MD }, pitfalls: { type: 'array', items: MD },
    quick_check: { type: 'array', minItems: 1, items: { type: 'object', required: ['question', 'answer'], properties: { question: MD, answer: MD } } }, source_anchor: MD, left_out: MD, example_code: MD },
}
const VERDICT = { type: 'object', required: ['ok', 'issues'], properties: { ok: { type: 'boolean' }, issues: { type: 'array', items: ISSUE } } }
const DIAGRAMS = { type: 'object', required: ['items'], properties: { items: { type: 'array', items: DIAGRAM } } }
const EXERCISE = { type: 'object', required: ['id', 'difficulty', 'origin', 'section_ids', 'problem', 'hint', 'solution'], properties: { id: MD, difficulty: { type: 'integer', minimum: 1, maximum: 3 }, origin: { type: 'string', enum: ['generated', 'book'] }, section_ids: { type: 'array', items: MD }, title: MD, problem: MD, hint: MD, solution: MD, verifier_notes: MD } }
const EXERCISES = { type: 'object', required: ['items'], properties: { items: { type: 'array', minItems: 4, items: EXERCISE } } }
const SOLUTION = { type: 'object', required: ['final_answer', 'working'], properties: { final_answer: MD, working: MD, ambiguity: MD } }
const COMPARES = { type: 'object', required: ['verdicts'], properties: { verdicts: { type: 'array', items: { type: 'object', required: ['exercise_id', 'agree', 'who_is_right', 'notes'], properties: { exercise_id: MD, agree: { type: 'boolean' }, who_is_right: { type: 'string', enum: ['both', 'reference', 'solver', 'neither', 'unclear'] }, notes: MD } } } } }
const COMPARE = { type: 'object', required: ['agree', 'who_is_right', 'notes'], properties: { agree: { type: 'boolean' }, who_is_right: { type: 'string', enum: ['both', 'reference', 'solver', 'neither', 'unclear'] }, notes: MD } }
const SUMMARY = { type: 'object', required: ['page_json', 'html', 'errors', 'warnings', 'open_flags'], properties: { page_json: MD, html: MD, errors: { type: 'integer' }, warnings: { type: 'integer' }, open_flags: { type: 'array', items: MD }, notes: MD } }
const CRITIQUE = { type: 'object', required: ['gaps'], properties: { gaps: { type: 'array', items: { type: 'object', required: ['where', 'gap', 'fix'], properties: { where: MD, gap: MD, fix: MD } } } } }

// ----------------------------------------------------------------------------- prompt helpers
const FORMAT_FIGURES = 'harness/prompts/content-format-figures.md'
const FORMAT_DIAGRAMS = 'harness/prompts/content-format-diagrams.md'
const FORMAT_GRAPH = 'harness/prompts/content-format-graph.md'
const FORMAT_RECALL = 'harness/prompts/content-format-recall.md'
const EXTRA_FORMAT = { reader: [FORMAT_FIGURES], diagrammer: [FORMAT_DIAGRAMS], assembler: [FORMAT_FIGURES, FORMAT_DIAGRAMS] }
const formatLine = (role) => `- Read ${FORMAT} first; its format rules are binding.${(EXTRA_FORMAT[role] || []).length ? ` Also read ${EXTRA_FORMAT[role].join(' and ')}.` : ''}`
const VERIFY_MODES = {
  full: ['Modes: fidelity + coverage + recompute.',
    'Check every definition/theorem is stated faithfully (compare with the PDF page) and every subsection is covered; run `uv run harness recompute {w} --only {id}` (it reruns the block\'s example_code and lists numbers the script never printed) and recompute with Python whatever it does not cover.'],
  fidelity: ['Mode: fidelity + coverage only (deep run — a second verifier recomputes the numbers independently; do not spend effort on arithmetic).',
    'Check every definition/theorem is stated faithfully (compare with the PDF page) and every subsection is covered; quote the offending sentence and the source line.'],
  recompute: ['Mode: recompute only (deep run — a second verifier checks fidelity and coverage independently; do not spend effort on the prose).',
    'Run `uv run harness recompute {w} --only {id}` first, then recompute with Python whatever the script does not cover.'],
  tiebreak: ['Mode: tiebreak (deep run). Two verifiers with different lenses disagreed on this section; their issues are below. Check everything they checked — fidelity, coverage and recompute — and give the final verdict.',
    'Compare with the PDF page; run `uv run harness recompute {w} --only {id}`; decide each issue below on the evidence.'],
  recheck: ['Mode: recheck (fidelity + coverage + recompute) of a block revised after the issues below — confirm each is fixed and nothing else broke.',
    'Compare with the PDF page; run `uv run harness recompute {w} --only {id}`; recompute with Python whatever it does not cover.'],
}
const base = (role) => `You are the ${role} for a BOOK CHAPTER study page (depth: ${depth}).
Chapter workdir: ${workdir}   (book workdir: ${bookdir})
${formatLine(role)}
- Chapter text: ${workdir}/chapter.md; per-section files listed in ${workdir}/sections.json (sections/*.md). [[page N]] markers; > [margin] notes.
  Extracted math is lossy: Read the PDF (path in ${bookdir}/meta.json -> "source_file") with the pages parameter for definitions, theorems, equations.
- Figures for this chapter: the "figures" list in ${workdir}/sections.json; PNG crops under ${bookdir}/figures/ (Read them).
- The document is pre-split: ${workdir}/chunks.json -> chunks/*.md; per-chunk notes in ${workdir}/notes/*.json. Read chunk files, not the whole text.
- Return your result through the StructuredOutput tool. Also write the same JSON to the parts file named below.
`
const notePrompt = (batch) => `You are a noter (see harness/agents/noter.md). Read ONLY these ${batch.length} chunk file(s), one at a time, and write notes for each:
${batch.map(c => `- ${workdir}/${c.file}  (chunk ${c.id}: "${c.title}", pages ${c.pages}, figures: ${(c.figures || []).join(', ') || 'none'})`).join('\n')}
Return one notes object per chunk in "notes" (chunk_id must match), and write each to ${workdir}/notes/<chunk_id>.json.
Do not read any other file: these chunks are your whole world.`

const readerPrompt = () => `${base('reader')}
Task: orient. Read ${workdir}/sections.json; use the per-chunk NOTES below (open chunk files only where needed) to produce the chapter spine:
Chunk index:
${chunkIndex}
NOTES: ${notesJson}
meta (book_title, authors, chapter_number, chapter_title, domain, study_minutes, pages "a-b"), tldr x3, prerequisites (what earlier chapters / background
the chapter assumes, with refreshers), overview (goal, builds_on, map: one line per section), sections: EVERY teachable section from sections.json
(skip the exercises section and "Further Reading"), each with id, title, file (the sections/*.md path), pages, notation_notes (symbols/conventions the
tutor must keep), figure_ids, subsections (titles the tutor must cover). exercises_section: whether the chapter has its own exercises and which file/pages.
figure_placements: placement "section:<id>" (or overview/summary/none) + why_it_matters for each figure.
Parts file: ${workdir}/parts/spine.json`

const tutorPrompt = (s, spine) => `${base('tutor')}
Chapter spine (shared): ${JSON.stringify({ meta: spine.meta, overview: spine.overview, sections: spine.sections.map(x => ({ id: x.id, title: x.title })) })}
Your section: ${JSON.stringify(s)}
Read these chunk files fully (they ARE the section text): ${chunks.filter(c => c.section_id === s.id).map(c => workdir + '/' + c.file).join(', ') || workdir + '/' + s.file}
Open the PDF pages ${s.pages} for exact statements of definitions/theorems. Figures: ${JSON.stringify(s.figure_ids || [])}.
Write the section block (domain flavour "${spine.meta.domain}"): core_idea, analogy (structural, mandatory), breakdown, formal, examples (>=1 worked with
Python-computed numbers), example_code (the standalone script you ran — it must print every number the examples show), pitfalls, quick_check (2-3, hidden answers),
source_anchor "pp. a–b", left_out (what you skipped and why, or "nothing").
Budget: <= 2000 words across core_idea + analogy + breakdown + formal + examples; the verifier, the diagrammer, the exercise writer and the recaller all re-read this block.
Cover every subsection listed. Parts file: ${workdir}/parts/section-${pid(s.id)}.json`

const checkPrompt = (block, s, mode, issues) => {
  const [head, how] = VERIFY_MODES[mode]
  const suffix = mode === 'full' ? '' : `-${mode}`
  const raised = (mode === 'tiebreak' || mode === 'recheck') ? `\nIssues raised so far: ${JSON.stringify(issues || [])}` : ''
  return `${base('verifier')}
${head}${raised}
Section block: ${JSON.stringify(block)}
Source: ${s.file} (pages ${s.pages}); subsections that must be covered: ${JSON.stringify(s.subsections || [])}.
${how.replaceAll('{w}', workdir).replaceAll('{id}', s.id)}
Parts file: ${workdir}/parts/verify-${pid(s.id)}${suffix}.json`
}

const revisePrompt = (block, s, issues, spine) => `${base('tutor')}
Revise this section block so every issue is fixed; keep what was right; recompute numbers with Python and update example_code to match. Domain: ${spine.meta.domain}. Source: ${s.file}.
Block: ${JSON.stringify(block)}
Issues: ${JSON.stringify(issues)}
Parts file: ${workdir}/parts/section-${pid(s.id)}.json`

const diagramPrompt = (blocks, gi) => `${base('diagrammer')}
You are drawing for ${blocks.length} section(s) at once. Judge them together: do not draw the same idea twice, and skip any section where a
picture adds nothing (returning fewer diagrams than sections is the normal, correct outcome).
Sections: ${JSON.stringify(blocks.map(b => ({ id: b.id, title: b.title, core_idea: b.core_idea, breakdown: b.breakdown, formal: b.formal, examples: b.examples })))}
For each diagram set placement to "section:<that section's id>" and start its id with "sec-<id with dots as dashes>-". Test plot scripts in Bash first.
Parts file: ${workdir}/parts/diagrams-${gi + 1}.json`

const exercisesPrompt = (spine, blocks) => `${base('exercise-writer')}
Chapter spine: ${JSON.stringify({ meta: spine.meta, overview: spine.overview, exercises_section: spine.exercises_section })}
Section summaries (full blocks are in ${workdir}/parts/section-*.json — read them): ${JSON.stringify(blocks.map(b => ({ id: b.id, title: b.title, core_idea: b.core_idea, formal: (b.formal || '').slice(0, 800) })))}
${spine.exercises_section && spine.exercises_section.present ? `The chapter has its own exercises in ${spine.exercises_section.file} (pages ${spine.exercises_section.pages}): include them with origin "book", quoting faithfully, and solve them.` : 'The chapter has no exercises section of its own.'}
Write 6-12 exercises across ★/★★/★★★ (ids "1","2",...), every section represented, each with hint + fully worked, Python-checked solution.
Parts file: ${workdir}/parts/exercises.json`

const solvePrompt = (e, i, votes) => `${base('solver')}
${votes > 1 ? `You are solver ${i + 1} of ${votes}; work independently. ` : ''}Solve this problem from the chapter "${'' + (e.section_ids || []).join(', ')}" material. You are NOT given the reference solution on purpose.
Problem: ${e.problem}
(No parts file: return your answer only.)`

const comparePrompt = (pairs, rnd) => `${base('verifier')}
Mode: compare. For EACH exercise below, decide whether the blind solver's answer agrees with the reference solution's final result
(wording may differ; the result must not). Where they disagree, work out who is right — recompute with Python — and say so in notes
(who_is_right "unclear" only when you genuinely cannot tell: in a deep run that summons a third blind solver).
Return one verdict per exercise (exercise_id must match).
${JSON.stringify(pairs)}
Parts file: ${workdir}/parts/compare-${rnd}.json`

const reviseExercisePrompt = (e, sol, cmp) => `${base('exercise-writer')}
A blind solver disagreed with this exercise's reference solution. Decide who is right; fix the problem statement if it was ambiguous, fix the solution if wrong;
say which in verifier_notes. Exercise: ${JSON.stringify(e)}
Solver: ${JSON.stringify(sol)}
Verifier's comparison: ${JSON.stringify(cmp)}
Parts file: ${workdir}/parts/exercise-revised-${e.id}.json`

const assemblePrompt = (runFacts) => `${base('assembler')}
Schema: ${SCHEMA}. Build ${workdir}/page.json in three steps — you author only the cross-cutting content; \`harness assemble\` copies everything else from the parts files.
1. Write ${workdir}/parts/run.json with EXACTLY this JSON (the run's facts; do not edit them):
${JSON.stringify(runFacts)}
2. Read the parts files — they hold the full content; do not retype them:
- ${workdir}/parts/spine.json — meta, tldr, prerequisites, overview, figure_placements
- ${workdir}/parts/section-<id>.json for every id in run.json (dots in ids become dashes; a missing file is already a flag)
- ${workdir}/parts/exercises.json and ${workdir}/parts/exercise-revised-<id>.json (revised texts override; the verified flags come from run.json)
- ${workdir}/parts/diagrams-*.json (the diagrams produced this run; ids and placements are already set)
Then write ${workdir}/parts/crosscut.json — the only content you author: summary {cheat_sheet, key_terms merged from the sections, next_chapter_bridge},
further_reading (only items you are sure exist), optional diagrams (a chapter map at placement "overview" if useful), optional figures overrides
({id, placement, why_it_matters} only where the spine's placement is wrong), optional verification.fidelity_issues you noticed while reading (never fewer flags than run.json).
3. Run: uv run harness assemble ${workdir}
It stitches page.json (meta.slug / tag / source_file, figures from sections.json with the spine's placements, coverage, verification with every flag and
exercise disagreement from run.json), reruns every example_code, executes diagrams, renders and checks.
Fix errors by editing the parts file at fault (a section -> parts/section-<id>.json, an exercise -> parts/exercises.json, your content -> parts/crosscut.json)
and re-running assemble; never edit page.json (assemble overwrites it). Max 4 rounds. Do not invent content for a missing part.
Return SUMMARY (page_json, html, errors, warnings, open_flags verbatim, notes).`

const quickPrompt = () => `${base('assembler')}
QUICK MODE: you are the only writer. Read ${workdir}/sections.json; per-chunk notes are below; open chunk files (index below) section by section as you write, and PDF pages for exact statements. Write a complete
${workdir}/page.json that validates against ${SCHEMA}: meta (slug = book workdir folder name, tag = chapter folder name, source_file from
${bookdir}/meta.json, domain), tldr x3, prerequisites, overview (goal, builds_on, map), sections — EVERY teachable section (skip exercises / further
reading) each with core_idea, structural analogy, breakdown, formal, >=1 worked example with Python-computed numbers (and its example_code), pitfalls, 2 quick checks, source_anchor;
exercises (6-10 across ★/★★/★★★, include the book's own if present with origin "book", hint + fully worked solution; no verified flag), summary
(cheat_sheet, key_terms, next_chapter_bridge), figures (from sections.json with placements + why_it_matters), diagrams (at least one svg/mermaid/plot per
section where it helps; rules in ${FORMAT_DIAGRAMS}),${graphs ? `
concept_graph (rules in ${FORMAT_GRAPH}: one node per section with ref "section:<id>", plus problem / prerequisite / theorem / result nodes, 1-3 edges per node each with a relation verb, a kind and a 2-4 sentence summary of how the two connect, and a 3-5 sentence summary of the whole map),` : ''}${recallOn ? `
recall (rules in ${FORMAT_RECALL}: 12-30 cards, 1-3 per section, each {id, kind, prompt, answer (checkable fact first, <= 60 words), ref "section:<id>", source_anchor}, mixing kinds, none of them repeating a quick_check),` : ''}
verification { depth: "quick", coverage { expected, covered, missing }, fidelity_issues: [], exercise_disagreements: [] }.
Chunk index:
${chunkIndex}
NOTES: ${notesJson}
Then run: uv run harness recompute ${workdir} && uv run harness diagrams ${workdir} && uv run harness render ${workdir} && uv run harness check ${workdir}; fix errors (max 4 rounds). Return SUMMARY.`

const critiquePrompt = () => `${base('verifier')}
Mode: completeness critic. Read ${workdir}/page.json and ${workdir}/sections.json. List concrete gaps: a subsection or theorem the block never mentions,
an analogy that does not map structure, an example without numbers, an exercise whose problem is under-specified${graphs ? ', an edge on the concept map (page.concept_graph) whose summary the sections do not support' : ''}. For each: where, gap, fix. Empty list if complete.`

const patchPrompt = (gaps) => `${base('assembler')}
Apply these fixes by editing the parts files at fault (${workdir}/parts/section-<id>.json for a section, ${workdir}/parts/exercises.json for an exercise, ${workdir}/parts/crosscut.json for the summary / further reading), keeping everything else: ${JSON.stringify(gaps)}
Then run: uv run harness assemble ${workdir}; fix errors (max 3 rounds). Return SUMMARY.`

// ----------------------------------------------------------------------------- notes (nobody reads the whole chapter at once)
phase('Notes')
const chunks = (args && Array.isArray(args.chunks) && args.chunks.length)
  ? args.chunks
  : ((await spawn(`Read ${workdir}/chunks.json and return its "chunks" array unchanged (run \`uv run harness chunk ${workdir}\` first if the file is missing).`, { schema: CHUNKS, label: 'chunk-index', model: 'haiku', effort: 'low' })) || { chunks: [] }).chunks
if (!chunks.length) throw new Error('no chunks: run `uv run harness chunk <workdir>` first')
const toNote = batchByChars(chunks.filter(c => !IS_REFS(c)), NOTE_BATCH_CHARS, NOTE_BATCH_MAX)
const noteGroups = (await pipeline(toNote, (b) => spawn(notePrompt(b), { agentType: 'noter', schema: NOTES_BATCH, label: `notes:${b[0].id}-${b[b.length - 1].id}`, phase: 'Notes', model: 'haiku', effort: 'low' }))).filter(Boolean)
const notes = noteGroups.flatMap(g => g.notes || [])
log(`${notes.length} chunks noted by ${toNote.length} noter(s)`)
const notesJson = JSON.stringify(notes.map(slimNote))
const chunkIndex = chunks.map(c => `${c.id} ${c.title} — ${c.file} (pp.${c.pages}${c.section_id ? ', section ' + c.section_id : ''})`).join('\n')
mark('Notes')

// ----------------------------------------------------------------------------- quick mode
if (depth === 'quick') {
  phase('Assemble')
  const summary = await spawn(quickPrompt(), { agentType: 'assembler', schema: SUMMARY, label: 'quick-writer' })
  mark('Assemble')
  return { ...(summary || { page_json: `${workdir}/page.json`, html: null, errors: -1, warnings: -1, open_flags: ['quick writer returned nothing'] }), agents: agentCount, depth, chunks: chunks.length, output_tokens: tokensAt, concept_graph: graphs ? 'written by the quick writer' : 'off', recall: recallOn ? 'written by the quick writer' : 'off' }
}

// ----------------------------------------------------------------------------- standard / deep
phase('Orient')
const spine = await spawn(readerPrompt(), { agentType: 'reader', schema: SPINE, label: 'reader' })
if (!spine) throw new Error('reader returned nothing')
log(`spine: ${spine.sections.length} sections, domain=${spine.meta.domain}, book exercises: ${!!(spine.exercises_section && spine.exercises_section.present)}`)
mark('Orient')

const lenses = depth === 'deep'
const verdict = (mode, block, s, issues) => spawn(checkPrompt(block, s, mode, issues), {
  agentType: 'verifier', schema: VERDICT, phase: 'Check', effort: 'medium',
  label: mode === 'recheck' ? `recheck:${s.id}` : `check:${s.id}${mode === 'full' ? '' : '-' + mode}`,
  ...(mode === 'recheck' ? { model: 'sonnet' } : {}),
})
async function reviseAndRecheck(block, s, issues) {
  const revised = await spawn(revisePrompt(block, s, issues, spine), { agentType: 'tutor', schema: SECTION, label: `revise:${s.id}`, phase: 'Check' })
  if (!revised) return { block, ok: false, issues }
  const recheck = await verdict('recheck', revised, s, issues)
  return { block: revised, ok: !!(recheck && recheck.ok), issues: recheck && recheck.ok ? [] : ((recheck && recheck.issues) || issues) }
}
async function check(block, s) {
  if (!lenses) {
    const v = await verdict('full', block, s)
    if (!v) return { block, ok: false, issues: [DEAD_VERIFIER] }
    if (v.ok) return { block, ok: true, issues: [] }
    return reviseAndRecheck(block, s, v.issues || [])
  }
  const got = (await parallel([() => verdict('fidelity', block, s), () => verdict('recompute', block, s)])).filter(Boolean)
  const raised = got.filter(v => !v.ok).flatMap(v => v.issues || [])
  if (got.length === 2 && got.every(v => v.ok)) return { block, ok: true, issues: [] }
  let issues
  if (got.length === 2 && !got.some(v => v.ok)) issues = raised
  else {
    const t = await verdict('tiebreak', block, s, raised)
    if (t && t.ok) return { block, ok: true, issues: [] }
    issues = t ? [...(t.issues || []), ...raised] : [...raised, DEAD_VERIFIER]
  }
  return reviseAndRecheck(block, s, issues)
}

phase('Teach')
const teachOpts = (s, retry) => ({ agentType: 'tutor', schema: SECTION, label: `teach:${s.id}${retry ? '#retry' : ''}`, phase: 'Teach', effort: 'high' })
async function makeBlock(s) {
  let block = await spawn(tutorPrompt(s, spine), teachOpts(s, false))
  if (!block) { log(`teach:${s.id} returned nothing — retrying once`); block = await spawn(tutorPrompt(s, spine), teachOpts(s, true)) }
  if (!block) return null
  const v = await check(block, s)
  return { ...v.block, verification: { ok: v.ok, issues: v.issues } }
}
const blockPs = spine.sections.map(s => makeBlock(s).catch(e => { log(`section ${s.id} failed: ${e && e.message}`); return null }))
const diagramPs = groupsOf(spine.sections.map((_s, i) => i), DIAGRAM_BATCH).map((idxs, gi) =>
  Promise.all(idxs.map(i => blockPs[i])).then(bs => {
    const ready = bs.filter(Boolean)
    if (!ready.length) return null
    return spawn(diagramPrompt(ready, gi), { agentType: 'diagrammer', schema: DIAGRAMS, label: `diagrams:${gi + 1}`, phase: 'Diagram', model: 'sonnet', effort: 'medium' })
  }).catch(e => { log(`diagrams ${gi + 1} failed: ${e && e.message}`); return null }))
const blocks = (await Promise.all(blockPs)).filter(Boolean)
const missing = spine.sections.filter(s => !blocks.some(b => b.id === s.id)).map(s => `${s.id} ${s.title}`)
log(`${blocks.length}/${spine.sections.length} sections taught; ${blocks.filter(b => !b.verification.ok).length} with open issues${missing.length ? '; MISSING: ' + missing.join(', ') : ''}`)
mark('Check')

phase('Diagram')
const diagramGroups = (await Promise.all(diagramPs)).filter(Boolean)
const diagrams = diagramGroups.flatMap(d => d.items || [])
log(`${diagrams.length} diagrams from ${diagramGroups.length} diagrammer(s)`)
mark('Diagram')

// exercises need every section -> barrier is correct here
phase('Exercises')
const exSet = await spawn(exercisesPrompt(spine, blocks), { agentType: 'exercise-writer', schema: EXERCISES, label: 'exercise-writer', effort: 'high' })
const exercises0 = (exSet && exSet.items) || []
log(`${exercises0.length} exercises written`)
mark('Exercises')

phase('Solve')
const votes = depth === 'deep' ? 2 : 1
// blind solvers stay 1:1 per exercise (that independence IS the check); comparison is mechanical, so one agent does them all
async function solveAll(list, rnd) {
  const sols = await pipeline(list, (e) => parallel(Array.from({ length: votes }, (_, k) => () =>
    spawn(solvePrompt(e, k, votes), { agentType: 'solver', schema: SOLUTION, label: `solve:${e.id}${votes > 1 ? '#' + (k + 1) : ''}`, phase: 'Solve', effort: 'high' })))
    .then(r => ({ id: e.id, answers: r.filter(Boolean) })))
  const pairs = list.map((e, i) => ({ exercise_id: e.id, problem: e.problem, reference_solution: e.solution, blind_answers: ((sols[i] || {}).answers || []) }))
  const withAnswers = pairs.filter(p => p.blind_answers.length)
  const cmp = withAnswers.length
    ? await spawn(comparePrompt(withAnswers, rnd), { agentType: 'verifier', schema: COMPARES, label: `compare:x${withAnswers.length}`, phase: 'Solve', model: 'sonnet', effort: 'medium' })
    : { verdicts: [] }
  const byId = {}
  for (const v of (cmp && cmp.verdicts) || []) byId[v.exercise_id] = v
  if (votes > 1) {   // deep: a third blind solver only where the comparer could not tell who is right
    const unclear = list.filter(e => { const v = byId[e.id]; return v && v.who_is_right === 'unclear' && !v.agree })
    if (unclear.length) {
      const third = await pipeline(unclear, (e) => spawn(solvePrompt(e, 2, 3), { agentType: 'solver', schema: SOLUTION, label: `solve:${e.id}#3`, phase: 'Solve', effort: 'high' }))
      const pairs3 = unclear.map((e, i) => { const p0 = pairs.find(p => p.exercise_id === e.id); return { ...p0, blind_answers: [...p0.blind_answers, ...(third[i] ? [third[i]] : [])] } })
      const cmp3 = await spawn(comparePrompt(pairs3, `${rnd}-tiebreak`), { agentType: 'verifier', schema: COMPARES, label: `compare:x${pairs3.length}`, phase: 'Solve', model: 'sonnet', effort: 'medium' })
      for (const v of (cmp3 && cmp3.verdicts) || []) byId[v.exercise_id] = v
    }
  }
  return { byId, pairs }
}
const first = await solveAll(exercises0, '1')
const disagreed = exercises0.filter(e => { const v = first.byId[e.id]; return !v || !v.agree })
log(`${exercises0.length - disagreed.length}/${exercises0.length} solutions confirmed by blind solving; ${disagreed.length} to revise`)

const revisedById = {}
if (disagreed.length) {
  const revisedList = (await parallel(disagreed.map(e => () => {
    const v = first.byId[e.id] || { agree: false, who_is_right: 'unclear', notes: 'no blind solver result' }
    const sol = (first.pairs.find(p => p.exercise_id === e.id) || {}).blind_answers || []
    return spawn(reviseExercisePrompt(e, sol[0] || {}, v), { agentType: 'exercise-writer', schema: EXERCISE, label: `revise-ex:${e.id}`, phase: 'Solve', effort: 'high' })
  }))).filter(Boolean)
  const second = revisedList.length ? await solveAll(revisedList, '2') : { byId: {} }
  for (const r of revisedList) {
    const v = second.byId[r.id]
    revisedById[r.id] = { ...r, verified: !!(v && v.agree), verifier_notes: (v && v.agree) ? (r.verifier_notes || 'revised after a solver disagreement; re-verified') : ((v && v.notes) || r.verifier_notes || 'solver still disagrees') }
  }
}
const exercises = exercises0.map(e => {
  if (revisedById[e.id]) return revisedById[e.id]
  const v = first.byId[e.id]
  return { ...e, verified: !!(v && v.agree), verifier_notes: v && !v.agree ? v.notes : e.verifier_notes }
})
log(`${exercises.filter(e => e.verified).length}/${exercises.length} exercise solutions verified by blind solving`)
mark('Solve')

phase('Assemble')
const runFacts = { depth, agents: agentCount + 1, missing,
  sections: blocks.map(b => ({ id: b.id, title: b.title, ok: b.verification.ok, issues: b.verification.issues })),
  exercises: exercises.map(e => ({ id: e.id, difficulty: e.difficulty, origin: e.origin, verified: e.verified, verifier_notes: e.verifier_notes })),
  revised: Object.keys(revisedById) }
let summary = await spawn(assemblePrompt(runFacts), { agentType: 'assembler', schema: SUMMARY, label: 'assembler', effort: 'high' })

if (depth === 'deep' && summary && summary.errors === 0) {
  const critique = await spawn(critiquePrompt(), { agentType: 'verifier', schema: CRITIQUE, label: 'critic', phase: 'Assemble', effort: 'high' })
  if (critique && critique.gaps.length) {
    log(`critic found ${critique.gaps.length} gaps; patching`)
    summary = (await spawn(patchPrompt(critique.gaps), { agentType: 'assembler', schema: SUMMARY, label: 'patch', phase: 'Assemble' })) || summary
  }
}
mark('Assemble')

return {
  ...(summary || { page_json: `${workdir}/page.json`, html: null, errors: -1, warnings: -1, open_flags: ['assembler returned nothing'] }),
  agents: agentCount, depth, chunks: chunks.length, diagrams: diagrams.length, output_tokens: tokensAt,
  sections: { taught: blocks.length, expected: spine.sections.length, missing },
  unverified_sections: blocks.filter(b => !b.verification.ok).map(b => b.id),
  exercises: { total: exercises.length, verified: exercises.filter(e => e.verified).length, disagreed: exercises.filter(e => !e.verified).map(e => e.id) },
  concept_graph: graphs ? 'add after assembly: graph-pipeline (harness graph --index -> mapper -> harness graph)' : 'off',
  recall: recallOn ? 'add after assembly: recall-pipeline (harness recall --index -> recaller -> harness recall)' : 'off',
}
