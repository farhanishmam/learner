export const meta = {
  name: 'graph-pipeline',
  description: 'Concept graph for an existing study page: one mapper agent writes parts/concept-graph.json (nodes = ideas, edges = explained relationships); `harness graph <workdir>` merges + renders it.',
  whenToUse: 'Called by /paper and /book (after assembly, when --graphs is given) and by /upgrade — always on a page that already exists. args: { workdir, index?: <graph-index.json contents — omit and the mapper reads <workdir>/graph-index.json itself> }',
  phases: [{ title: 'Map', detail: 'one mapper agent, working from the slim card/section index' }],
}

// ----------------------------------------------------------------------------- args
const workdir = args && args.workdir
if (!workdir) throw new Error('args.workdir is required (the directory holding page.json or parts/)')
const index = (args && args.index) || null          // built inline by the calling pipeline; standalone runs leave it out and the mapper reads graph-index.json
const FORMAT = 'harness/prompts/content-format.md'

// ----------------------------------------------------------------------------- schema (structured output)
const MD = { type: 'string' }
const NODE = { type: 'object', required: ['id', 'label', 'kind', 'summary', 'ref'], properties: {
  id: { type: 'string', pattern: '^[a-z0-9][a-z0-9-]*$' }, label: MD,
  kind: { type: 'string', enum: ['concept', 'mechanism', 'theorem', 'result', 'problem', 'prerequisite'] },
  summary: MD, ref: { type: ['string', 'null'] }, source_anchor: MD } }
const EDGE = { type: 'object', required: ['source', 'target', 'relation', 'kind', 'summary'], properties: {
  source: MD, target: MD, relation: MD,
  kind: { type: 'string', enum: ['depends-on', 'uses', 'part-of', 'produces', 'motivates', 'generalizes', 'proves', 'example-of', 'contrasts-with', 'equivalent-to', 'other'] },
  summary: MD, source_anchor: MD } }
const UNSURE = { type: 'object', required: ['source', 'target', 'note'], properties: { source: MD, target: MD, note: MD } }
const GRAPH = { type: 'object', required: ['summary', 'nodes', 'edges', 'unsure'], properties: {
  summary: MD, nodes: { type: 'array', minItems: 3, items: NODE }, edges: { type: 'array', minItems: 2, items: EDGE },
  unsure: { type: 'array', items: UNSURE, description: 'edges you could not confirm in the source (empty when none)' } } }

// ----------------------------------------------------------------------------- prompt
const FORMAT_GRAPH = 'harness/prompts/content-format-graph.md'
const isBook = index ? index.type === 'book_chapter' : /\/chapters\//.test(workdir)
const where = isBook
  ? `Section blocks: ${workdir}/parts/section-*.json (Glob), or the "sections" array of ${workdir}/page.json if there is no parts/ directory.`
  : `Concept cards: ${workdir}/parts/concept-*.json (Glob), or the "concepts" array of ${workdir}/page.json if there is no parts/ directory.`
const prompt = `You are the mapper (see .claude/agents/mapper.md) for a ${isBook ? 'BOOK CHAPTER' : 'PAPER'} study page.
Workdir: ${workdir}
- Read ${FORMAT_GRAPH} first (and ${FORMAT} for the markdown rules); its rules are binding.
- ${where} Open a file only when the index below is not enough to justify an edge — never read the whole page.json.
${index ? `Index of cards/sections (ids, names, one-liners, a slice of each intuition, dependencies):\n${JSON.stringify(index)}` : `Index of cards/sections: Read ${workdir}/graph-index.json (written by \`uv run harness graph ${workdir} --index\`). If it does not exist, Glob the parts files and build your own index of ids, names and one-liners first.`}
Build the concept graph: one node per ${isBook ? 'section (ref "section:<id>")' : 'concept card (ref "concept:<id>")'} plus at most 3-4 extra nodes (problem / prerequisite / result),
1-3 edges per node, each edge with a relation verb phrase, a kind, and a 2-4 sentence summary of HOW the two connect (with a source_anchor).
List every edge you could not confirm in the source under "unsure" ({source, target, note}) — it is shown on the page as a verification flag; say so in that edge's summary too.
Return the graph through the StructuredOutput tool AND write the same JSON to ${workdir}/parts/concept-graph.json (create parts/ if needed).`

// ----------------------------------------------------------------------------- run
phase('Map')
const graph = await agent(prompt, { agentType: 'mapper', schema: GRAPH, label: 'concept-graph', phase: 'Map', effort: 'medium' })
if (!graph) {
  log('mapper returned nothing')
  return { ok: false, parts_file: `${workdir}/parts/concept-graph.json`, nodes: 0, edges: 0, agents: 1 }
}
log(`concept graph: ${graph.nodes.length} nodes, ${graph.edges.length} edges${graph.unsure.length ? `, ${graph.unsure.length} unconfirmed` : ''}`)
return { ok: true, parts_file: `${workdir}/parts/concept-graph.json`, nodes: graph.nodes.length, edges: graph.edges.length, unsure: graph.unsure.length, agents: 1,
  next: `uv run harness graph ${workdir}` }
