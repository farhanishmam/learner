export const meta = {
  name: 'paper-pipeline',
  description: 'Paper PDF -> study page: reader builds the spine, explainers write concept cards, verifiers check them (deep: two lenses + a tiebreaker), historian web-checks lineage, diagrammers draw per batch of cards, the assembler writes the cross-cutting content and runs `harness assemble` (deterministic stitch -> recompute -> diagrams -> render -> check). Kept in lockstep with harness/pipelines/paper.py.',
  whenToUse: 'Called by the /paper skill after `uv run harness ingest` + `chunk`. args: { workdir: "work/paper/<slug>", depth: "quick"|"standard"|"deep", chunks: [...], graphs: true|false, recall: true|false (default true) }. The recall deck and the concept map are added AFTER this workflow by the skill (recall-pipeline / graph-pipeline, the same path /upgrade uses).',
  phases: [
    { title: 'Notes', detail: 'batched noters (~26k chars each) — no agent reads the whole document' },
    { title: 'Interpret', detail: 'reader builds the shared spine' },
    { title: 'Explain', detail: 'one explainer per concept (one retry if it returns nothing)' },
    { title: 'Verify', detail: 'standard: one verifier per card; deep: fidelity + recompute lenses in parallel, a tiebreaker only when they split' },
    { title: 'Diagram', detail: 'one diagrammer per batch of 4 cards, starting as soon as that batch is verified' },
    { title: 'Research', detail: 'historian (WebSearch), walkthrough, results' },
    { title: 'Assemble', detail: 'assembler writes parts/crosscut.json + parts/run.json, then `harness assemble` (parts -> page.json -> recompute -> diagrams -> render -> check)' },
  ],
}

// ----------------------------------------------------------------------------- args
const workdir = args && args.workdir
const depth = (args && args.depth) || 'standard'
const graphs = !!(args && args.graphs)          // --graphs: the quick writer draws the map itself; standard/deep add it after assembly (graph-pipeline)
const recallOn = !(args && args.recall === false)  // the deck likewise: quick writes it inline; standard/deep add it after assembly (recall-pipeline)
if (!workdir) throw new Error('args.workdir is required, e.g. work/paper/<slug>')
if (!['quick', 'standard', 'deep'].includes(depth)) throw new Error(`unknown depth ${depth}`)
const FORMAT = 'harness/prompts/content-format.md'
const SCHEMA = 'harness/schema/paper.schema.json'
let agentCount = 0
const spawn = (prompt, opts) => { agentCount++; return agent(prompt, opts) }
// telemetry: output tokens spent so far (all agents), logged at the end of every phase and returned in the summary
const spent = () => { try { return (typeof budget !== 'undefined' && budget && typeof budget.spent === 'function') ? budget.spent() : null } catch (e) { return null } }
const t0 = spent() || 0
const tokensAt = {}
const mark = (name) => { const s = spent(); if (s !== null) { tokensAt[name] = s - t0; log(`[tokens] after ${name}: ${Math.round((s - t0) / 1000)}k output tokens so far`) } }
const DEAD_VERIFIER = { where: 'verifier', issue: 'the verifier returned nothing; this was not verified', severity: 'warn' }

// ----------------------------------------------------------------------------- batching helpers
const NOTE_BATCH_CHARS = 26000      // one noter reads up to this much text (bounded context, far fewer agents)
const NOTE_BATCH_MAX = 4
const DIAGRAM_BATCH = 4             // one diagrammer sees this many cards/sections at once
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
// notes carry a lot of detail; downstream agents get the gist inline and read notes/*.json when they need more
const slimNote = (n) => ({ id: n.chunk_id, title: n.title, pages: n.pages, summary: n.summary, key_points: n.key_points,
  terms: n.terms, defines: (n.definitions || []).map(d => d.term), equations: (n.equations || []).map(e => `${e.name} (p.${e.page})`),
  claims: (n.claims || []).map(c => c.claim), figures: n.figures, questions: n.questions_a_learner_would_ask })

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
const SPINE = {
  type: 'object', required: ['meta', 'tldr', 'big_picture', 'concepts', 'prior_work_summary'],
  properties: {
    meta: { type: 'object', required: ['title', 'domain', 'one_liner'], properties: { title: MD, authors: { type: 'array', items: MD }, year: MD, venue: MD, domain: { type: 'string', enum: ['math', 'ai', 'mixed'] }, one_liner: MD, reading_minutes: { type: 'integer' } } },
    tldr: { type: 'object', required: ['eli5', 'student', 'expert'], properties: { eli5: MD, student: MD, expert: MD } },
    prerequisites: { type: 'array', items: { type: 'object', required: ['name', 'refresher'], properties: { name: MD, why_needed: MD, refresher: MD } } },
    big_picture: { type: 'object', required: ['problem', 'core_idea'], properties: { problem: MD, why_it_mattered: MD, core_idea: MD, analogy: MD } },
    concepts: { type: 'array', minItems: 3, items: { type: 'object', required: ['id', 'name', 'one_liner', 'source_anchor', 'where_to_read'], properties: { id: { type: 'string', pattern: '^[a-z0-9][a-z0-9-]*$' }, name: MD, one_liner: MD, source_anchor: MD, where_to_read: { type: 'string', description: 'chunk file(s) + page numbers the explainer must read, e.g. chunks/04-model-architecture.md pp.3-5' }, figure_ids: { type: 'array', items: MD }, depends_on: { type: 'array', items: MD } } } },
    key_equations: { type: 'array', items: { type: 'object', required: ['name', 'latex'], properties: { name: MD, latex: MD, where: MD } } },
    experiments_summary: MD,
    prior_work_summary: { type: 'string', description: 'what the paper itself says about prior work, keeping its [N] reference numbers' },
    figure_placements: { type: 'array', items: { type: 'object', required: ['id', 'placement'], properties: { id: MD, placement: MD, why_it_matters: MD } } },
  },
}
const CONCEPT = {
  type: 'object', required: ['id', 'name', 'one_liner', 'intuition', 'formal', 'worked_example', 'misconceptions', 'source_anchor'],
  properties: { id: MD, name: MD, one_liner: MD, intuition: MD, formal: MD, worked_example: MD, misconceptions: { type: 'array', items: MD }, depends_on: { type: 'array', items: MD }, source_anchor: MD, ablation: MD, worked_example_code: MD },
}
const VERDICT = { type: 'object', required: ['ok', 'issues'], properties: { ok: { type: 'boolean' }, issues: { type: 'array', items: ISSUE } } }
const DIAGRAMS = { type: 'object', required: ['items'], properties: { items: { type: 'array', items: DIAGRAM } } }
const LINEAGE_ENTRY = { type: 'object', required: ['title', 'relation', 'confidence', 'source'], properties: { year: MD, title: MD, authors: MD, what_it_did: MD, relation: MD, confidence: { type: 'string', enum: ['high', 'med', 'low'] }, source: MD } }
const LINEAGE = { type: 'object', required: ['before', 'after', 'unconfirmed'], properties: { before: { type: 'array', items: LINEAGE_ENTRY }, after: { type: 'array', items: LINEAGE_ENTRY }, unconfirmed: { type: 'array', items: MD } } }
const WALKTHROUGH = { type: 'object', required: ['setup', 'steps'], properties: { setup: MD, steps: { type: 'array', minItems: 2, items: { type: 'object', required: ['title', 'body'], properties: { title: MD, body: MD } } }, diagrams: { type: 'array', items: DIAGRAM } } }
const RESULTS = { type: 'object', required: ['results', 'limitations'], properties: { results: { type: 'array', items: { type: 'object', required: ['claim', 'evidence'], properties: { claim: MD, evidence: MD, how_to_read: MD, caveats: MD } } }, limitations: { type: 'array', items: { type: 'object', required: ['issue'], properties: { issue: MD, later_work: MD } } } } }
const SUMMARY = { type: 'object', required: ['page_json', 'html', 'errors', 'warnings', 'open_flags'], properties: { page_json: MD, html: MD, errors: { type: 'integer' }, warnings: { type: 'integer' }, open_flags: { type: 'array', items: MD }, notes: MD } }
const CRITIQUE = { type: 'object', required: ['gaps'], properties: { gaps: { type: 'array', items: { type: 'object', required: ['where', 'gap', 'fix'], properties: { where: MD, gap: MD, fix: MD } } } } }

// ----------------------------------------------------------------------------- prompt helpers
const FORMAT_FIGURES = 'harness/prompts/content-format-figures.md'    // block-specific rules, read only by the roles that produce the block
const FORMAT_DIAGRAMS = 'harness/prompts/content-format-diagrams.md'
const FORMAT_GRAPH = 'harness/prompts/content-format-graph.md'
const FORMAT_RECALL = 'harness/prompts/content-format-recall.md'
const FORMAT_LINEAGE = 'harness/prompts/content-format-lineage.md'
const EXTRA_FORMAT = { reader: [FORMAT_FIGURES], historian: [FORMAT_LINEAGE], diagrammer: [FORMAT_DIAGRAMS], assembler: [FORMAT_FIGURES, FORMAT_DIAGRAMS, FORMAT_LINEAGE] }
const formatLine = (role) => `- Read ${FORMAT} first; its format rules are binding.${(EXTRA_FORMAT[role] || []).length ? ` Also read ${EXTRA_FORMAT[role].join(' and ')}.` : ''}`
const VERIFY_MODES = {
  full: ['Modes: fidelity + recompute.',
    'Read those pages; run `uv run harness recompute {w} --only {id}` (it reruns the card\'s worked_example_code and lists numbers the script never printed) and recompute with Python whatever it does not cover.'],
  fidelity: ['Mode: fidelity only (deep run — a second verifier recomputes the numbers independently; do not spend effort on arithmetic).',
    'Read those pages; quote the offending sentence and the source line for every claim the source does not support or contradicts.'],
  recompute: ['Mode: recompute only (deep run — a second verifier checks fidelity independently; do not spend effort on the prose).',
    'Run `uv run harness recompute {w} --only {id}` first, then recompute with Python whatever the script does not cover (derivations without code, numbers quoted from the source).'],
  tiebreak: ['Mode: tiebreak (deep run). Two verifiers with different lenses disagreed on this card; their issues are below. Check everything they checked — fidelity and recompute — and give the final verdict.',
    'Read those pages; run `uv run harness recompute {w} --only {id}`; decide each issue below on the evidence.'],
  recheck: ['Mode: recheck (fidelity + recompute) of a card revised after the issues below — confirm each is fixed and nothing else broke.',
    'Read those pages; run `uv run harness recompute {w} --only {id}`; recompute with Python whatever it does not cover.'],
}
const base = (role) => `You are the ${role} for a PAPER study page (depth: ${depth}).
Workdir: ${workdir}
${formatLine(role)}
- Source text: ${workdir}/source.md — [[page N]] markers, headings from bookmarks, [[figure ...]] markers. Equations are lossy:
  when an exact formula matters, Read the PDF (path in ${workdir}/meta.json -> "source_file") with the pages parameter.
- Figures: ${workdir}/figures.json; PNG crops under ${workdir}/figures/ (Read them to see what they show).
- The document is pre-split: ${workdir}/chunks.json -> chunks/*.md; per-chunk notes in ${workdir}/notes/*.json. Read chunk files, not the whole text.
- Return your result through the StructuredOutput tool. Also write the same JSON to the parts file named below.
`
const notePrompt = (batch) => `You are a noter (see harness/agents/noter.md). Read ONLY these ${batch.length} chunk file(s), one at a time, and write notes for each:
${batch.map(c => `- ${workdir}/${c.file}  (chunk ${c.id}: "${c.title}", pages ${c.pages}, figures: ${(c.figures || []).join(', ') || 'none'})`).join('\n')}
Return one notes object per chunk in "notes" (chunk_id must match), and write each to ${workdir}/notes/<chunk_id>.json.
Do not read any other file: these chunks are your whole world.`

const readerPrompt = () => `${base('reader')}
Task: build the spine every later agent shares — from the per-chunk NOTES below, opening chunk files only where the notes are not precise enough.
Chunk index:
${chunkIndex}
NOTES: ${notesJson}
- 5-10 concepts, ordered so dependencies come first, kebab-case ids, each with source_anchor and where_to_read.
- figure_placements: for every figure in figures.json (not tables) choose a placement key (overview | lineage |
  concept:<id> | walkthrough | results | none) and write why_it_matters.
- prior_work_summary: what the paper says about earlier work, keeping its [N] reference numbers — the historian starts there.
- reading_minutes: your estimate for the finished study page (typically 30-60).
Parts file: ${workdir}/parts/spine.json`

const explainPrompt = (c, spine) => `${base('explainer')}
Shared spine (use its names, notation and concept ids):
${JSON.stringify({ meta: spine.meta, big_picture: spine.big_picture, key_equations: spine.key_equations, concepts: spine.concepts.map(x => ({ id: x.id, name: x.name, one_liner: x.one_liner })) })}

Your concept: ${JSON.stringify(c)}
Read what where_to_read points at (and the PDF page when the equation matters). Figures for this concept: ${JSON.stringify(c.figure_ids || [])}.
Write the concept card: intuition (you may include one :::intuition callout), formal (paper's notation; domain "${spine.meta.domain}" flavour),
worked_example (concrete numbers, every step, computed with Python), worked_example_code (the standalone script you ran — it must print every number the text shows),
misconceptions (1-3), depends_on (ids from the spine only), source_anchor.
Budget: <= 1200 words across intuition + formal + worked_example (a 4-8 minute read); every verifier and the recaller re-read this card.
Parts file: ${workdir}/parts/concept-${c.id}.json`

const verifyPrompt = (card, c, mode, issues) => {
  const [head, how] = VERIFY_MODES[mode]
  const suffix = mode === 'full' ? '' : `-${mode}`
  const raised = (mode === 'tiebreak' || mode === 'recheck') ? `\nIssues raised so far: ${JSON.stringify(issues || [])}` : ''
  return `${base('verifier')}
${head}${raised}
Card to check: ${JSON.stringify(card)}
Source to check against: ${c.where_to_read} (source_anchor ${c.source_anchor}). ${how.replaceAll('{w}', workdir).replaceAll('{id}', c.id)}
ok=false if anything is unsupported by the source, contradicts it, or does not recompute.
Parts file: ${workdir}/parts/verify-${c.id}${suffix}.json`
}

const revisePrompt = (card, c, issues, spine) => `${base('explainer')}
Revise this concept card so every issue below is fixed. Keep everything that was right. Recompute numbers with Python and update worked_example_code to match.
Domain flavour: ${spine.meta.domain}. Source: ${c.where_to_read}.
Card: ${JSON.stringify(card)}
Issues from the verifier: ${JSON.stringify(issues)}
Parts file: ${workdir}/parts/concept-${c.id}.json`

const diagramPrompt = (cards, gi) => `${base('diagrammer')}
You are drawing for ${cards.length} concept card(s) at once. Judge them together: do not draw the same idea twice, and skip any card where
a picture adds nothing over the text (returning fewer diagrams than cards is the normal, correct outcome).
Cards: ${JSON.stringify(cards.map(c => ({ id: c.id, name: c.name, one_liner: c.one_liner, intuition: c.intuition, formal: c.formal, worked_example: c.worked_example })))}
For each diagram set placement to "concept:<that card's id>" and start its id with the card's id. Test plot scripts in Bash before returning them.
Parts file: ${workdir}/parts/diagrams-${gi + 1}.json`

const historianPrompt = (spine) => `${base('historian')}
Paper: ${JSON.stringify(spine.meta)}
What the paper says about prior work: ${spine.prior_work_summary}
Reference list: ${refsChunk ? workdir + '/' + refsChunk.file : 'the last chunk listed in ' + workdir + '/chunks.json'} — read it directly (it was deliberately not summarised).
Build the lineage: 3-6 "before" entries grounded in the paper's references (source "ref [N]"), 3-6 "after" entries
confirmed with WebSearch (source = URL) or marked "unconfirmed".${depth === 'deep' ? ' Deep mode: confirm EVERY entry on the web, including the before entries, and look for 2-3 additional successors beyond the obvious ones.' : ''}
Parts file: ${workdir}/parts/lineage.json`

const walkthroughPrompt = (spine) => `${base('explainer')}
Role: walkthrough author. Spine: ${JSON.stringify({ meta: spine.meta, big_picture: spine.big_picture, key_equations: spine.key_equations, concepts: spine.concepts.map(x => ({ id: x.id, name: x.name, where_to_read: x.where_to_read })) })}
Write the end-to-end walkthrough: one tiny, fully concrete instance (e.g. a 3-token sentence, a 2x2 matrix, d=4) run through the paper's
method from input to output, 3-6 steps, every number computed with Python and shown. setup = what the toy instance is and why it is
enough. Each step: title + body (markdown, math, small code allowed). Optionally 1 diagram (placement "walkthrough" or "walkthrough:<step number>"; rules in ${FORMAT_DIAGRAMS}).
Parts file: ${workdir}/parts/walkthrough.json`

const resultsPrompt = (spine) => `${base('reader')}
Role: results interpreter. Spine summary of experiments: ${spine.experiments_summary || '(none provided)'}
Read the experiments / results / tables / ablation sections. For each headline claim (2-5): claim, evidence (which table/figure, actual
numbers), how_to_read (what to compare, what the metric means), caveats (what to be skeptical of). Then limitations (2-5): issue + later_work
(only what you are confident about; say "unknown" otherwise).
Parts file: ${workdir}/parts/results.json`

const assemblePrompt = (runFacts) => `${base('assembler')}
Schema: ${SCHEMA}. Build ${workdir}/page.json in three steps — you author only the cross-cutting content; \`harness assemble\` copies everything else from the parts files.
1. Write ${workdir}/parts/run.json with EXACTLY this JSON (the run's facts; do not edit them):
${JSON.stringify(runFacts)}
2. Read the parts files — they hold the full content; do not retype them:
- ${workdir}/parts/spine.json — meta, tldr, prerequisites, big_picture, figure_placements
- ${workdir}/parts/concept-<id>.json for every id in run.json (a missing file is already a flag)
- ${workdir}/parts/lineage.json, ${workdir}/parts/walkthrough.json, ${workdir}/parts/results.json
- ${workdir}/parts/diagrams-*.json (the diagrams produced this run; ids and placements are already set)
Then write ${workdir}/parts/crosscut.json — the only content you author: glossary, self_check (5-8 hidden-answer questions spanning the concepts; first-pass
questions — the recall deck is added after assembly by the recaller), cheat_sheet, further_reading (only items you are sure exist), diagrams (one mermaid
timeline of the lineage at placement "lineage"), optional figures overrides ({id, placement, why_it_matters} only where the spine's placement is wrong),
optional verification.fidelity_issues you noticed while reading (never fewer flags than run.json).
3. Run: uv run harness assemble ${workdir}
It stitches page.json (meta.slug and source_file, figures from figures.json with the spine's placements, verification with every flag from run.json and
lineage.unconfirmed), reruns every worked_example_code, executes diagrams, renders and checks.
Fix errors by editing the parts file at fault (a card -> parts/concept-<id>.json, your content -> parts/crosscut.json) and re-running assemble; never edit
page.json (assemble overwrites it). Max 4 rounds. Do not invent content for a missing part.
Return SUMMARY: page_json path, html path, errors, warnings, open_flags (every remaining warning/flag, verbatim), notes.`

const quickPrompt = () => `${base('assembler')}
QUICK MODE: you are the only writer. Per-chunk notes are below; open chunk files (index below) only for the parts you explain in depth. Write a complete ${workdir}/page.json that validates against ${SCHEMA}:
meta (slug = workdir folder name, source_file from meta.json, domain), tldr x3, prerequisites (2-4), big_picture, lineage (before/after from the
paper's own references only, source "ref [N]", confidence high; no web research), 4-8 concept cards each with a worked example whose numbers you
computed with Python (and its worked_example_code), walkthrough (3-5 steps), results (2-4), limitations (1-3), self_check (5-8), glossary, cheat_sheet, figures (every figure in
figures.json with a placement + why_it_matters), diagrams (one mermaid or svg per mechanism where a picture beats a paragraph; rules in ${FORMAT_DIAGRAMS}),${graphs ? `
concept_graph (rules in ${FORMAT_GRAPH}: one node per concept card with ref "concept:<id>", plus problem / prerequisite / result nodes, 1-3 edges per node each with a relation verb, a kind and a 2-4 sentence summary of how the two connect, and a 3-5 sentence summary of the whole map),` : ''}${recallOn ? `
recall (rules in ${FORMAT_RECALL}: 10-25 cards, 1-3 per concept, each {id, kind, prompt, answer (checkable fact first, <= 60 words), ref "concept:<id>", source_anchor}, mixing kinds, none of them repeating a self_check question),` : ''}
verification { depth: "quick", fidelity_issues: [], unconfirmed_history: [], example_recheck: [] }.
Chunk index:
${chunkIndex}
NOTES: ${notesJson}
Then run: uv run harness recompute ${workdir} && uv run harness diagrams ${workdir} && uv run harness render ${workdir} && uv run harness check ${workdir}; fix errors (max 4 rounds).
Return SUMMARY.`

const critiquePrompt = () => `${base('verifier')}
Mode: completeness critic. Read ${workdir}/page.json (and skim the source). List concrete gaps a learner would hit: a concept used but never
explained, a worked example that skips a step, a claim without a source anchor, a figure placed where it does not belong, a self-check question
that no card answers${graphs ? ', an edge on the concept map (page.concept_graph) whose summary the cards do not support' : ''}. For each: where, gap, fix (specific). Empty list if the page is genuinely complete.`

const patchPrompt = (gaps) => `${base('assembler')}
Apply these fixes by editing the parts files at fault (${workdir}/parts/concept-<id>.json for a card, ${workdir}/parts/crosscut.json for glossary / self-check / cheat sheet / further reading), keeping everything else: ${JSON.stringify(gaps)}
Then run: uv run harness assemble ${workdir}; fix errors (max 3 rounds). Return SUMMARY.`

// ----------------------------------------------------------------------------- notes (nobody reads the whole document at once)
phase('Notes')
const chunks = (args && Array.isArray(args.chunks) && args.chunks.length)
  ? args.chunks
  : ((await spawn(`Read ${workdir}/chunks.json and return its "chunks" array unchanged (run \`uv run harness chunk ${workdir}\` first if the file is missing).`, { schema: CHUNKS, label: 'chunk-index', model: 'haiku', effort: 'low' })) || { chunks: [] }).chunks
if (!chunks.length) throw new Error('no chunks: run `uv run harness chunk <workdir>` first')
const refsChunk = chunks.find(IS_REFS)                                  // the historian reads it directly; no notes needed
const toNote = batchByChars(chunks.filter(c => !IS_REFS(c)), NOTE_BATCH_CHARS, NOTE_BATCH_MAX)
const noteGroups = (await pipeline(toNote, (b, _x, i) => spawn(notePrompt(b), { agentType: 'noter', schema: NOTES_BATCH, label: `notes:${b[0].id}-${b[b.length - 1].id}`, phase: 'Notes', model: 'haiku', effort: 'low' }))).filter(Boolean)
const notes = noteGroups.flatMap(g => g.notes || [])
log(`${notes.length}/${chunks.length - (refsChunk ? 1 : 0)} chunks noted by ${toNote.length} noter(s)`)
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
phase('Interpret')
const spine = await spawn(readerPrompt(), { agentType: 'reader', schema: SPINE, label: 'reader' })
if (!spine) throw new Error('reader returned nothing')
log(`spine: ${spine.concepts.length} concepts, domain=${spine.meta.domain}`)
mark('Interpret')

// research runs concurrently with the per-concept pipeline
const researchP = parallel([
  () => spawn(historianPrompt(spine), { agentType: 'historian', schema: LINEAGE, label: 'historian', phase: 'Research', effort: 'high' }),
  () => spawn(walkthroughPrompt(spine), { agentType: 'explainer', schema: WALKTHROUGH, label: 'walkthrough', phase: 'Research' }),
  () => spawn(resultsPrompt(spine), { agentType: 'reader', schema: RESULTS, label: 'results', phase: 'Research' }),
])

const lenses = depth === 'deep'
const verdict = (mode, card, c, issues) => spawn(verifyPrompt(card, c, mode, issues), {
  agentType: 'verifier', schema: VERDICT, phase: 'Verify', effort: 'medium',
  label: mode === 'recheck' ? `recheck:${c.id}` : `verify:${c.id}${mode === 'full' ? '' : '-' + mode}`,
  ...(mode === 'recheck' ? { model: 'sonnet' } : {}),          // the recheck confirms a fix against a named list of issues: sonnet is enough
})
async function reviseAndRecheck(card, c, issues) {
  const revised = await spawn(revisePrompt(card, c, issues, spine), { agentType: 'explainer', schema: CONCEPT, label: `revise:${c.id}`, phase: 'Verify' })
  if (!revised) return { card, ok: false, issues }
  const recheck = await verdict('recheck', revised, c, issues)
  return { card: revised, ok: !!(recheck && recheck.ok), issues: recheck && recheck.ok ? [] : ((recheck && recheck.issues) || issues) }
}
async function verify(card, c) {
  if (!lenses) {
    const v = await verdict('full', card, c)
    if (!v) return { card, ok: false, issues: [DEAD_VERIFIER] }          // a verifier that returned nothing is a flag, never a pass
    if (v.ok) return { card, ok: true, issues: [] }
    return reviseAndRecheck(card, c, v.issues || [])
  }
  // deep: two lenses in parallel; a third verifier only when they disagree (or one of them died)
  const got = (await parallel([() => verdict('fidelity', card, c), () => verdict('recompute', card, c)])).filter(Boolean)
  const raised = got.filter(v => !v.ok).flatMap(v => v.issues || [])
  if (got.length === 2 && got.every(v => v.ok)) return { card, ok: true, issues: [] }
  let issues
  if (got.length === 2 && !got.some(v => v.ok)) issues = raised                 // both lenses reject: no tiebreak needed
  else {
    const t = await verdict('tiebreak', card, c, raised)
    if (t && t.ok) return { card, ok: true, issues: [] }
    issues = t ? [...(t.issues || []), ...raised] : [...raised, DEAD_VERIFIER]
  }
  return reviseAndRecheck(card, c, issues)
}

phase('Explain')
const explainOpts = (c, retry) => ({ agentType: 'explainer', schema: CONCEPT, label: `explain:${c.id}${retry ? '#retry' : ''}`, phase: 'Explain', effort: 'high' })
async function makeCard(c) {
  let card = await spawn(explainPrompt(c, spine), explainOpts(c, false))
  if (!card) { log(`explain:${c.id} returned nothing — retrying once`); card = await spawn(explainPrompt(c, spine), explainOpts(c, true)) }
  if (!card) return null
  const v = await verify(card, c)
  return { ...v.card, verification: { ok: v.ok, issues: v.issues } }
}
const cardPs = spine.concepts.map(c => makeCard(c).catch(e => { log(`concept ${c.id} failed: ${e && e.message}`); return null }))
// diagrams: one diagrammer per batch of 4 cards, launched the moment that batch is verified (no barrier on the slowest card)
const diagramPs = groupsOf(spine.concepts.map((_c, i) => i), DIAGRAM_BATCH).map((idxs, gi) =>
  Promise.all(idxs.map(i => cardPs[i])).then(cs => {
    const ready = cs.filter(Boolean)
    if (!ready.length) return null
    return spawn(diagramPrompt(ready, gi), { agentType: 'diagrammer', schema: DIAGRAMS, label: `diagrams:${gi + 1}`, phase: 'Diagram', model: 'sonnet', effort: 'medium' })
  }).catch(e => { log(`diagrams ${gi + 1} failed: ${e && e.message}`); return null }))
const cards = (await Promise.all(cardPs)).filter(Boolean)
const missing = spine.concepts.filter(c => !cards.some(k => k.id === c.id)).map(c => `${c.id} ${c.name}`)
log(`${cards.length}/${spine.concepts.length} cards; ${cards.filter(c => !c.verification.ok).length} with open verifier issues${missing.length ? '; MISSING: ' + missing.join(', ') : ''}`)
mark('Verify')

phase('Diagram')
const diagramGroups = (await Promise.all(diagramPs)).filter(Boolean)
const diagrams = diagramGroups.flatMap(d => d.items || [])
log(`${diagrams.length} diagrams from ${diagramGroups.length} diagrammer(s)`)
mark('Diagram')

const [lineage, walkthrough, results] = await researchP
mark('Research')

phase('Assemble')
const runFacts = { depth, agents: agentCount + 1, missing, concepts: cards.map(c => ({ id: c.id, name: c.name, ok: c.verification.ok, issues: c.verification.issues })) }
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
  concepts: cards.length, missing,
  unverified_cards: cards.filter(c => !c.verification.ok).map(c => c.id),
  unconfirmed_history: (lineage && lineage.unconfirmed) || [],
  concept_graph: graphs ? 'add after assembly: graph-pipeline (harness graph --index -> mapper -> harness graph)' : 'off',
  recall: recallOn ? 'add after assembly: recall-pipeline (harness recall --index -> recaller -> harness recall)' : 'off',
}
