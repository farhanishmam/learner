export const meta = {
  name: 'paper-pipeline',
  description: 'Paper PDF -> study page: reader builds the spine, explainers write concept cards, verifiers recompute, historian web-checks lineage, diagrammer draws, assembler writes page.json and renders/checks it.',
  whenToUse: 'Called by the /paper skill after `uv run harness ingest`. args: { workdir: "work/paper/<slug>", depth: "quick"|"standard"|"deep", chunks: [...], graphs: true|false }',
  phases: [
    { title: 'Notes', detail: 'batched noters (~26k chars each) — no agent reads the whole document' },
    { title: 'Interpret', detail: 'reader builds the shared spine' },
    { title: 'Explain', detail: 'one explainer per concept' },
    { title: 'Verify', detail: 'fidelity + recompute per card (deep: 3 votes)' },
    { title: 'Diagram', detail: 'one diagrammer per batch of cards (judged together, no duplicates); with --graphs the mapper draws the concept graph alongside' },
    { title: 'Research', detail: 'historian (WebSearch), walkthrough, results' },
    { title: 'Assemble', detail: 'page.json -> diagrams -> render -> check' },
  ],
}

// ----------------------------------------------------------------------------- args
const workdir = args && args.workdir
const depth = (args && args.depth) || 'standard'
const graphs = !!(args && args.graphs)          // --graphs: interactive concept map (one extra agent via graph-pipeline)
if (!workdir) throw new Error('args.workdir is required, e.g. work/paper/<slug>')
if (!['quick', 'standard', 'deep'].includes(depth)) throw new Error(`unknown depth ${depth}`)
const FORMAT = 'harness/prompts/content-format.md'
const SCHEMA = 'harness/schema/paper.schema.json'
let agentCount = 0
const spawn = (prompt, opts) => { agentCount++; return agent(prompt, opts) }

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

const graphIndex = (spine, cards) => ({ type: 'paper', domain: spine.meta.domain, title: spine.meta.title,
  items: cards.map(c => ({ ref: `concept:${c.id}`, name: c.name, one_liner: c.one_liner, gist: (c.intuition || '').slice(0, 700), depends_on: c.depends_on || [], source_anchor: c.source_anchor })),
  problem: spine.big_picture.problem, core_idea: spine.big_picture.core_idea, results: [], has_walkthrough: true })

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
  properties: { id: MD, name: MD, one_liner: MD, intuition: MD, formal: MD, worked_example: MD, misconceptions: { type: 'array', items: MD }, depends_on: { type: 'array', items: MD }, source_anchor: MD, ablation: MD },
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
const base = (role) => `You are the ${role} for a PAPER study page (depth: ${depth}).
Workdir: ${workdir}
- Read ${FORMAT} first; its format rules are binding.
- Source text: ${workdir}/source.md — [[page N]] markers, headings from bookmarks, [[figure ...]] markers. Equations are lossy:
  when an exact formula matters, Read the PDF (path in ${workdir}/meta.json -> "source_file") with the pages parameter.
- Figures: ${workdir}/figures.json; PNG crops under ${workdir}/figures/ (Read them to see what they show).
- The document is pre-split: ${workdir}/chunks.json -> chunks/*.md; per-chunk notes in ${workdir}/notes/*.json. Read chunk files, not the whole text.
- Return your result through the StructuredOutput tool. Also write the same JSON to the parts file named below.
`
const notePrompt = (batch) => `You are a noter (see .claude/agents/noter.md). Read ONLY these ${batch.length} chunk file(s), one at a time, and write notes for each:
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
worked_example (concrete numbers, every step, computed with Python), misconceptions (1-3), depends_on (ids from the spine only), source_anchor.
Parts file: ${workdir}/parts/concept-${c.id}.json`

const verifyPrompt = (card, c, i, votes) => `${base('verifier')}
Modes: fidelity + recompute.${votes > 1 ? ` You are verifier ${i + 1} of ${votes}; work independently.` : ''}
Card to check: ${JSON.stringify(card)}
Source to check against: ${c.where_to_read} (source_anchor ${c.source_anchor}). Read those pages; recompute every number in worked_example with Python.
ok=false if anything is unsupported by the source, contradicts it, or does not recompute.`

const revisePrompt = (card, c, issues, spine) => `${base('explainer')}
Revise this concept card so every issue below is fixed. Keep everything that was right. Recompute numbers with Python.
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
enough. Each step: title + body (markdown, math, small code allowed). Optionally 1 diagram (placement "walkthrough" or "walkthrough:<step number>").
Parts file: ${workdir}/parts/walkthrough.json`

const resultsPrompt = (spine) => `${base('reader')}
Role: results interpreter. Spine summary of experiments: ${spine.experiments_summary || '(none provided)'}
Read the experiments / results / tables / ablation sections. For each headline claim (2-5): claim, evidence (which table/figure, actual
numbers), how_to_read (what to compare, what the metric means), caveats (what to be skeptical of). Then limitations (2-5): issue + later_work
(only what you are confident about; say "unknown" otherwise).
Parts file: ${workdir}/parts/results.json`

const assemblePrompt = (parts) => `${base('assembler')}
Schema: ${SCHEMA}. Assemble ${workdir}/page.json. **Read the parts files** — they hold the full content; this prompt carries only the index and the flags:
- ${workdir}/parts/spine.json — meta, tldr, prerequisites, big_picture, figure_placements
- ${parts.cards.map(c => `${workdir}/parts/concept-${c.id}.json`).join('\n- ')}
- ${workdir}/parts/lineage.json, ${workdir}/parts/walkthrough.json, ${workdir}/parts/results.json
- ${parts.diagramFiles.map(f => `${workdir}/parts/${f}`).join(', ') || '(no diagram parts)'}
${graphs ? `- ${workdir}/parts/concept-graph.json — copy its {summary, nodes, edges} into page.concept_graph verbatim (see the "Concept graph" section of ${FORMAT}); fix a node ref only if it names a concept id that does not exist.${parts.graph && parts.graph.ok ? '' : ' The mapper did NOT return a graph this run: if the file is missing, leave concept_graph out and record "concept graph missing" in verification.fidelity_issues.'}` : '- (no concept graph: the run was not started with --graphs)'}
Concept order and open verifier flags (authoritative — these come from the run, not the files):
${JSON.stringify(parts.cards.map(c => ({ id: c.id, name: c.name, ok: c.verification.ok, issues: c.verification.issues })))}
Diagrams produced this run (use these exactly; ids/placements are already set): ${JSON.stringify(parts.diagrams)}
Unconfirmed history: ${JSON.stringify(parts.unconfirmed)}
If a parts file is missing or unreadable, do NOT invent its content: record it in verification.fidelity_issues and say so in your summary.
Also add: glossary, self_check (5-8 hidden-answer questions spanning the concepts), cheat_sheet, further_reading (only items you are sure exist),
figures (from ${workdir}/figures.json using the spine's figure_placements; tables get placement "none"), plus a mermaid timeline at placement
"lineage"; meta.slug = the workdir's folder name, meta.source_file from
meta.json, verification { depth: "${depth}", fidelity_issues (every open flag above), unconfirmed_history, example_recheck }.
Then run: uv run harness diagrams ${workdir} && uv run harness render ${workdir} && uv run harness check ${workdir}
Fix errors and repeat (max 4 rounds). Return SUMMARY: page_json path, html path, errors, warnings, open_flags (every remaining warning/flag, verbatim), notes.`

const quickPrompt = () => `${base('assembler')}
QUICK MODE: you are the only writer. Per-chunk notes are below; open chunk files (index below) only for the parts you explain in depth. Write a complete ${workdir}/page.json that validates against ${SCHEMA}:
meta (slug = workdir folder name, source_file from meta.json, domain), tldr x3, prerequisites (2-4), big_picture, lineage (before/after from the
paper's own references only, source "ref [N]", confidence high; no web research), 4-8 concept cards each with a worked example whose numbers you
computed with Python, walkthrough (3-5 steps), results (2-4), limitations (1-3), self_check (5-8), glossary, cheat_sheet, figures (every figure in
figures.json with a placement + why_it_matters), diagrams (one mermaid or svg per mechanism where a picture beats a paragraph),${graphs ? `
concept_graph (the "Concept graph" section of ${FORMAT}: one node per concept card with ref "concept:<id>", plus problem / prerequisite / result nodes, 1-3 edges per node each with a relation verb, a kind and a 2-4 sentence summary of how the two connect, and a 3-5 sentence summary of the whole map),` : ''}
verification { depth: "quick", fidelity_issues: [], unconfirmed_history: [], example_recheck: [] }.
Chunk index:
${chunkIndex}
NOTES: ${notesJson}
Then run: uv run harness diagrams ${workdir} && uv run harness render ${workdir} && uv run harness check ${workdir}; fix errors (max 4 rounds).
Return SUMMARY.`

const critiquePrompt = () => `${base('verifier')}
Mode: completeness critic. Read ${workdir}/page.json (and skim the source). List concrete gaps a learner would hit: a concept used but never
explained, a worked example that skips a step, a claim without a source anchor, a figure placed where it does not belong, a self-check question
that no card answers${graphs ? ', an edge on the concept map (page.concept_graph) whose summary the cards do not support' : ''}. For each: where, gap, fix (specific). Empty list if the page is genuinely complete.`

const patchPrompt = (gaps) => `${base('assembler')}
Apply these fixes to ${workdir}/page.json (edit in place; keep everything else): ${JSON.stringify(gaps)}
Then run: uv run harness diagrams ${workdir} && uv run harness render ${workdir} && uv run harness check ${workdir}; fix errors (max 3 rounds). Return SUMMARY.`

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

// ----------------------------------------------------------------------------- quick mode
if (depth === 'quick') {
  phase('Assemble')
  const summary = await spawn(quickPrompt(), { agentType: 'assembler', schema: SUMMARY, label: 'quick-writer' })
  return { ...(summary || { page_json: `${workdir}/page.json`, html: null, errors: -1, warnings: -1, open_flags: ['quick writer returned nothing'] }), agents: agentCount, depth, chunks: chunks.length, concept_graph: graphs ? 'written by the quick writer' : 'off' }
}

// ----------------------------------------------------------------------------- standard / deep
phase('Interpret')
const spine = await spawn(readerPrompt(), { agentType: 'reader', schema: SPINE, label: 'reader' })
if (!spine) throw new Error('reader returned nothing')
log(`spine: ${spine.concepts.length} concepts, domain=${spine.meta.domain}`)

// research runs concurrently with the per-concept pipeline
const researchP = parallel([
  () => spawn(historianPrompt(spine), { agentType: 'historian', schema: LINEAGE, label: 'historian', phase: 'Research', effort: 'high' }),
  () => spawn(walkthroughPrompt(spine), { agentType: 'explainer', schema: WALKTHROUGH, label: 'walkthrough', phase: 'Research' }),
  () => spawn(resultsPrompt(spine), { agentType: 'reader', schema: RESULTS, label: 'results', phase: 'Research' }),
])

const votes = depth === 'deep' ? 3 : 1
async function verify(card, c) {
  const verdicts = (await parallel(Array.from({ length: votes }, (_, i) => () =>
    spawn(verifyPrompt(card, c, i, votes), { agentType: 'verifier', schema: VERDICT, label: `verify:${c.id}${votes > 1 ? '#' + (i + 1) : ''}`, phase: 'Verify', effort: 'medium' })))).filter(Boolean)
  const failing = verdicts.filter(v => !v.ok)
  const rejected = votes === 1 ? failing.length > 0 : failing.length >= 2
  if (!rejected) return { card, ok: true, issues: [] }
  const issues = failing.flatMap(v => v.issues)
  const revised = await spawn(revisePrompt(card, c, issues, spine), { agentType: 'explainer', schema: CONCEPT, label: `revise:${c.id}`, phase: 'Verify' })
  if (!revised) return { card, ok: false, issues }
  const recheck = await spawn(verifyPrompt(revised, c, 0, 1), { agentType: 'verifier', schema: VERDICT, label: `recheck:${c.id}`, phase: 'Verify', effort: 'medium' })
  return { card: revised, ok: !!(recheck && recheck.ok), issues: recheck && recheck.ok ? [] : ((recheck && recheck.issues) || issues) }
}

phase('Explain')
const cards = (await pipeline(spine.concepts,
  c => spawn(explainPrompt(c, spine), { agentType: 'explainer', schema: CONCEPT, label: `explain:${c.id}`, phase: 'Explain', effort: 'high' }),
  async (card, c) => {
    if (!card) return null
    const v = await verify(card, c)
    return { ...v.card, verification: { ok: v.ok, issues: v.issues } }
  },
)).filter(Boolean)
log(`${cards.length}/${spine.concepts.length} cards; ${cards.filter(c => !c.verification.ok).length} with open verifier issues`)

phase('Diagram')
const graphP = graphs
  ? workflow('graph-pipeline', { workdir, index: graphIndex(spine, cards) }).catch(e => { log(`graph-pipeline failed: ${e && e.message}`); return null })
  : Promise.resolve(null)
const diagramGroups = (await parallel(groupsOf(cards, DIAGRAM_BATCH).map((g, gi) => () =>
  spawn(diagramPrompt(g, gi), { agentType: 'diagrammer', schema: DIAGRAMS, label: `diagrams:${gi + 1}`, phase: 'Diagram', model: 'sonnet', effort: 'medium' })))).filter(Boolean)
const diagrams = diagramGroups.flatMap(d => d.items || [])
log(`${diagrams.length} diagrams from ${diagramGroups.length} diagrammer(s)`)
const graph = await graphP
if (graphs) { agentCount += 1; log(graph && graph.ok ? `concept graph: ${graph.nodes} nodes, ${graph.edges} edges` : 'concept graph: mapper returned nothing') }

const [lineage, walkthrough, results] = await researchP

phase('Assemble')
let summary = await spawn(assemblePrompt({ cards, diagrams, diagramFiles: diagramGroups.map((_g, i) => `diagrams-${i + 1}.json`), unconfirmed: (lineage && lineage.unconfirmed) || [], graph }), { agentType: 'assembler', schema: SUMMARY, label: 'assembler', effort: 'high' })

if (depth === 'deep' && summary && summary.errors === 0) {
  const critique = await spawn(critiquePrompt(), { agentType: 'verifier', schema: CRITIQUE, label: 'critic', phase: 'Assemble', effort: 'high' })
  if (critique && critique.gaps.length) {
    log(`critic found ${critique.gaps.length} gaps; patching`)
    summary = (await spawn(patchPrompt(critique.gaps), { agentType: 'assembler', schema: SUMMARY, label: 'patch', phase: 'Assemble' })) || summary
  }
}

return {
  ...(summary || { page_json: `${workdir}/page.json`, html: null, errors: -1, warnings: -1, open_flags: ['assembler returned nothing'] }),
  agents: agentCount, depth, chunks: chunks.length, diagrams: diagrams.length,
  concepts: cards.length,
  unverified_cards: cards.filter(c => !c.verification.ok).map(c => c.id),
  unconfirmed_history: (lineage && lineage.unconfirmed) || [],
  concept_graph: graphs ? (graph && graph.ok ? { nodes: graph.nodes, edges: graph.edges } : 'missing') : 'off',
}
