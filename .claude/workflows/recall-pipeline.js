export const meta = {
  name: 'recall-pipeline',
  description: 'Active-recall deck for an existing study page: one recaller agent writes parts/recall.json (prompt + short checkable answer per card); `harness recall <workdir>` merges + renders it.',
  whenToUse: 'Called by /paper and /book (after assembly, unless --no-recall) and by /upgrade — always on a page that already exists. args: { workdir, index?: <recall-index.json contents — omit and the recaller reads <workdir>/recall-index.json itself> }',
  phases: [{ title: 'Recall', detail: 'one recaller agent, working from the slim card/section index' }],
}

// ----------------------------------------------------------------------------- args
const workdir = args && args.workdir
if (!workdir) throw new Error('args.workdir is required (the directory holding page.json or parts/)')
const index = (args && args.index) || null          // built inline by the calling pipeline; standalone runs leave it out and the recaller reads recall-index.json
const FORMAT = 'harness/prompts/content-format.md'

// ----------------------------------------------------------------------------- schema (structured output)
const MD = { type: 'string' }
const CARD = { type: 'object', required: ['id', 'kind', 'prompt', 'answer', 'ref'], properties: {
  id: { type: 'string', pattern: '^[a-z0-9][a-z0-9-]*$' },
  kind: { type: 'string', enum: ['definition', 'formula', 'why', 'compute', 'compare', 'predict', 'cloze'] },
  prompt: MD, answer: MD, hint: MD, ref: { type: ['string', 'null'] }, source_anchor: MD } }
const DECK = { type: 'object', required: ['intro', 'cards'], properties: {
  intro: MD, cards: { type: 'array', minItems: 8, maxItems: 40, items: CARD } } }

// ----------------------------------------------------------------------------- prompt
const FORMAT_RECALL = 'harness/prompts/content-format-recall.md'
const isBook = index ? index.type === 'book_chapter' : /\/chapters\//.test(workdir)
const unit = isBook ? 'section' : 'concept card'
const where = isBook
  ? `Section blocks: ${workdir}/parts/section-*.json (Glob), or the "sections" array of ${workdir}/page.json if there is no parts/ directory.`
  : `Concept cards: ${workdir}/parts/concept-*.json (Glob), or the "concepts" array of ${workdir}/page.json if there is no parts/ directory.`
const prompt = `You are the recaller (see .claude/agents/recaller.md) for a ${isBook ? 'BOOK CHAPTER' : 'PAPER'} study page.
Workdir: ${workdir}
- Read ${FORMAT_RECALL} first (and ${FORMAT} for the markdown rules); its rules are binding.
- ${where} Open a file only when the index below is not enough to state an answer exactly — never read the whole page.json.
${index ? `Index of ${unit}s (names, one-liners, gists, formal statements, examples, pitfalls, glossary terms, and the questions the page already asks):\n${JSON.stringify(index)}` : `Index: Read ${workdir}/recall-index.json (written by \`uv run harness recall ${workdir} --index\`). If it does not exist, Glob the parts files and build your own index of ids, names and one-liners first.`}
Write the deck: 1-3 cards per ${unit} (ref "${isBook ? 'section:<id>' : 'concept:<id>'}") plus a few that cross ${unit}s (the headline result, the end-to-end procedure, a comparison the page keeps making).
Every card: a prompt answerable from memory in under a minute, an answer that leads with the checkable fact (<= 60 words), a kind, a ref, and a source_anchor.
Do NOT reuse the questions listed under "already_asked" — those are the page's first-pass checks; this deck is for weeks later.
Verify any number you put in an answer by running it (Bash + Python).
Return the deck through the StructuredOutput tool AND write the same JSON to ${workdir}/parts/recall.json (create parts/ if needed).`

// ----------------------------------------------------------------------------- run
phase('Recall')
const deck = await agent(prompt, { agentType: 'recaller', schema: DECK, label: 'recall-deck', phase: 'Recall', effort: 'medium' })
if (!deck) {
  log('recaller returned nothing')
  return { ok: false, parts_file: `${workdir}/parts/recall.json`, cards: 0, agents: 1 }
}
const kinds = [...new Set(deck.cards.map(c => c.kind))]
log(`recall deck: ${deck.cards.length} cards (${kinds.join(', ')})`)
return { ok: true, parts_file: `${workdir}/parts/recall.json`, cards: deck.cards.length, kinds, agents: 1,
  next: `uv run harness recall ${workdir}` }
