// Evaluate the prompt builders of a frozen .claude/workflows/<pipeline>-pipeline.js on given inputs.
// usage: node tests/js_prompts.mjs paper|book|graph|recall  < '{"globals": {...}, "calls": [{"label": "...", "fn": "verifyPrompt", "args": [...]}]}'
// Prints {label: prompt}. Used by tests/test_prompt_parity.py to compare the Python port byte for byte.
import { readFileSync } from 'node:fs'
const [pipeline] = process.argv.slice(2)
const src = readFileSync(`.claude/workflows/${pipeline}-pipeline.js`, 'utf8')
const { globals: g, calls } = JSON.parse(readFileSync(0, 'utf8'))
const region = (a, b) => {
  const i = src.indexOf(a); const j = src.indexOf(b, i)
  if (i < 0 || j < 0) throw new Error(`region ${a} .. ${b} not found in ${pipeline}`)
  return src.slice(i, j)
}
let fns
if (pipeline === 'paper' || pipeline === 'book') {
  const helpers = region('// ----------------------------------------------------------------------------- batching helpers', '// ----------------------------------------------------------------------------- schemas')
  const prompts = region('// ----------------------------------------------------------------------------- prompt helpers', '// ----------------------------------------------------------------------------- notes (nobody reads')
  const names = [...prompts.matchAll(/^const (\w+) = /gm)].map(m => m[1])
  const notesJson = src.match(/^const notesJson = (.*)$/m)[1]
  const chunkIndex = src.match(/^const chunkIndex = (.*)$/m)[1]
  const params = ['depth', 'workdir', 'FORMAT', 'SCHEMA', 'graphs', 'recallOn', 'refsChunk', 'chunks', 'notes', 'bookdir']
  const body = `${helpers}\n${prompts}\nconst notesJson = ${notesJson}\nconst chunkIndex = ${chunkIndex}\nreturn {${names.join(',')}}`
  fns = new Function(...params, body)(...params.map(p => g[p]))
} else {
  const body = region('// ----------------------------------------------------------------------------- prompt', '// ----------------------------------------------------------------------------- run')
  fns = { prompt: () => new Function('workdir', 'index', 'FORMAT', `${body}\nreturn prompt`)(g.workdir, g.index, g.FORMAT) }
}
const out = {}
for (const c of calls) out[c.label] = fns[c.fn](...(c.args || []))
process.stdout.write(JSON.stringify(out))
