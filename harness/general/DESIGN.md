# Learner General — UX spec

Learner General is the second app of the Learner family. **Learner Research** turns a paper or a book chapter into a
study page; **Learner General** teaches *any topic* through a chat with a tutor. Same house style (white,
research-article look, light by default, dark only via the toggle — `harness/assets/style.css`), same vendored
libraries (KaTeX, highlight.js, Mermaid — offline), same adapters behind the model calls.

## The flow

```
start ──► interview ──► plan ──► teach: chunk 1 ─► check ─► chunk 2 ─► … ──► wrap-up
          (one turn of     (roadmap,   (each chunk = one tutor turn; the learner can
           question cards)  approve /   interrupt any time: "explain differently",
                            adjust)     "go deeper", a free question)
```

1. **Start.** "What do you want to learn?" — one big input, a few suggestion chips across domains, recent sessions.
2. **Interview.** The tutor's first turn is a short framing paragraph plus a *stack of question cards*: goal, prior
   knowledge (a scale), an optional probe question ("in your own words, what does … mean?"), the **learning tools**
   (multi-select from `catalog.py`, grouped *See it / Connect it / Do it / Keep it*, the tutor's recommendations
   pre-selected and marked), time available. The learner answers them one at a time (Back / Next), then sends them
   all at once; the stack collapses into one compact learner bubble summarising the answers. The tutor may come back
   with one follow-up question before planning.
3. **Plan.** A roadmap card: 3–7 numbered chunks, each with a title, a one-line goal, minutes, and the tools it uses.
   Total time. Actions: **Start** (primary) and **Adjust** (puts the cursor in the composer: "make it shorter…").
   The knowledge map is seeded with the ideas on the route (all *upcoming* except what the learner already knows).
4. **Teach.** One tutor turn per chunk: a chunk header ("Chunk 2 of 5 · The base-rate trap · ~9 min"), prose with
   callouts, diagrams, an interactive widget, a worked example revealed step by step, a quick check, flashcards
   added, map changes. Quick-reply chips under the latest turn ("Explain it differently", …), led by the app's own
   **Next: chunk 3** (or *Wrap up*). Moving on is always the learner's choice: a right single-choice answer offers
   *Continue to chunk 3*; a wrong one shows the explanation and offers **Move on to chunk 3** or *Go over it again*
   (a remediation turn); a text answer is judged in place, then they move on when they choose.
   **Written ahead:** while the learner reads a chunk, the server already writes the next one (after the plan: chunk
   1; after the last chunk: the wrap-up) in the background, so moving on usually shows it at once. The stub for that
   chunk says *Ready* (or *Writing ahead* while it is being written).
5. **Wrap-up.** The tutor's closing turn: a cheat sheet, the traps, "practise your deck". The deck exports as Anki / CSV
   from the Deck tab (built in the browser from the session's cards).

## Layout

- **Top bar** — the existing `.topbar`: brand **LEARNER**, an app switcher (*Research* · *General* · *Projects*, General
  active), then *New topic*, **Save** (while a session is open), the panel toggle and the theme toggle (◐).
- **Save** — a menu button (`aria-haspopup="menu"`; Enter / Space / ↓ open it on the first item, ↑ on the last, arrows /
  Home / End move, Esc closes and returns focus to the button, Tab or a click outside closes it): *Download the lesson
  (HTML)*, *Download notes (Markdown)*, *Flashcards for Anki*, *Flashcards as CSV* (the same files as the Deck tab's
  export), *Save map & cheat sheet to library* (*Update … in library* once saved; the line under it says when, and
  "now with the cheat sheet" when the wrap-up came after the last save; the toast that confirms it has **Open**, the page
  on Research's URL), *Copy link to this session* (the `#s=<id>` URL). An item that cannot work here stays in the menu, disabled, with
  a one-line reason (no cards yet; nothing for the library before the plan; in the demo, no server). The session header carries a quiet **Saved ✓** line (the time of
  the last turn on hover or focus, always shown on a touch screen): the server writes the session after every turn.
- **Sessions rail (left)** — *+ New topic*, then each session: title, stage, a thin progress bar (chunks done /
  total), relative time. A drawer on narrow screens. Each row has **pin** (pinned sessions sit in a *Pinned* group on
  top), **rename** (the row turns into a one-line field: Enter or leaving it saves, Esc cancels; 1–80 characters) and
  **delete** (click twice), and a delete shows a toast with **Undo** that restores the session from the trash (and
  takes the focus; when the toast goes, focus moves to the composer or the start box). On a hover device rename and pin
  appear on hover / focus over a fade, so only delete (and a pinned row's pin) takes width at rest; on a touch screen the
  three sit on a line of their own under the title. A `#s=<id>` link pasted into an open tab opens that session.
- **Conversation (centre)** — the tutor writes like a study page: serif prose, no bubble, the article column width
  (~720px). The learner's turns are compact right-aligned bubbles (sans, `--accent-soft`, like `.ask-turn.q`).
  Composer pinned to the bottom: quick-reply chips, an auto-growing textarea, Send (Enter sends, Shift+Enter is a
  newline). While the tutor works: a pending row with what it is doing ("Planning your route…", "Drawing a
  diagram…") and Stop.
- **Your learning (right)** — tabs **Map · Plan · Deck · Notes**. *Map* is the concept graph widget
  (`LearnerUI.ConceptGraph`, the same one study pages use) with node status: **mastered** (solid ink, ✓),
  **learning** (ink outline), **upcoming** (grey dashed); the look is monochrome like Research (AGENTS.md, Design); node text never shrinks below ~12px: the layered layout
  (crossings reduced by barycentre sweeps over long edges' bend points) is fitted to the pane's width at that size — a narrower
  label wrap, else layers re-cut top to bottom, so the map grows taller, never wider; a map still too wide scrolls sideways
  and opens on whole nodes, and one taller than 1600px opens at that size with drag-to-pan and *fit*. The view opens on the
  ideas the current chunk added, else the map's first layer. *Plan* is the roadmap with *you are here* ("All done" once every chunk is). *Deck* is the
  flashcards (practise one at a time, Anki / CSV export); with `recall` not among the learner's tools its empty state
  says flashcards are off and how to switch them on in *Notes*. *Notes* is the glossary and the learner's profile (goal,
  level, tools — editable).
- **Responsive** — ≥ 1280px: three columns. 900–1280px: sessions rail becomes a drawer, the panel stays.
  < 900px: one column; the panel is a full-height sheet opened from the top bar ("Map"); the composer stays usable
  at 375px with the keyboard open.

## Blocks the tutor sends (the contract — `view.py` docstring is authoritative)

| block | renders as |
|---|---|
| `markdown` | serif prose; `:::analogy` / `:::intuition` / `:::pitfall` / `:::example` / `:::definition` … callouts (style.css `.callout-*`), `$maths$`, code, tables |
| `diagram` | a figure: Mermaid (`pre.mermaid`, rendered by `LearnerUI.renderMermaid`) or sanitised inline SVG, caption below (`.figure figcaption`); in SVG a `font-size` attribute wins, unsized `d-text` / `d-label` text is 18 / 16 units, and a `d-muted` shape is a faded box, not a solid one; a diagram (Mermaid or SVG) whose text would shrink below ~11px at the column's width keeps that size and scrolls sideways in its own box, with a fade and a "scroll sideways" line |
| `widget` | an interactive visualization: a titled frame around a sandboxed `<iframe sandbox="allow-scripts" srcdoc>`; the host injects the theme tokens (`--bg --surface --surface-2 --text --text-2 --muted --border --border-2 --accent --accent-soft --c-ok --c-pitfall --c-history --c-warn --sans --serif --mono`) as a `:root{}` style plus `body{background:transparent}`; height from `height`, then from `postMessage({type:"learner-widget-height", height})`. Reset and full-screen buttons; the title wraps rather than being cut off on a phone. |
| `question` | interview card (`single` = option cards, `scale` = a 4-step segmented scale with hints, `multi`/`tools` = grouped chips with (i) hints and *suggested* marks, `text` = textarea, `optional` adds Skip, `allow_other` adds "Something else…") |
| `check` | quick check card: `single` = options, instant right/wrong with `explain_html` revealed, then *Continue to chunk N* (right) or *Move on to chunk N* / *Go over it again* (wrong) on the current chunk's check; `text` = textarea + "Check my answer" (sent to the tutor, judged in place); `node` (no UI) is the map node it tests; a check the server re-asks (`again`) gets the eyebrow "Back to the question you left open", and the unanswered original above it says "Asked again below" with its options listed but not clickable |
| `steps` | worked example: step 1 shown, "Next step" reveals one more, "Show all", a counter; the title is inline Markdown (its `$…$` goes through KaTeX) |
| `plan` | the roadmap card (statuses from `session.plan`) |
| `map` | a slim marker row in the chat: "Knowledge map · +3 ideas · 1 mastered — open" (opens the Map tab, flashes the nodes) |
| `recall` | a slim marker row: "3 flashcards added — practise" (opens the Deck tab) |

Learner messages have `text` (and `text_html`), or `answers` (`{question id: value}`) for interview stacks and checks.

## Demo mode

`/?demo=1` loads `/static/demo.json` (`fixtures/build_demo.py`) and renders it with no server calls. Sending a
message in demo mode shows the pending row for ~1.5 s, then a canned tutor reply; moving on to a chunk the script has
(Start → chunk 1, an answer or *Move on* → chunk 2) shows it at once, the way the live app serves a chunk written ahead,
and `next` marks those two *Ready*. `&screen=start|interview|plan|teach`
jumps to that stage (messages cut after the first turn of that stage) — used for screenshots and design review.

## Saved copies (`exports.py`)

*Download the lesson (HTML)* is **one self-contained file**: this front end (`index.html`, `general.css`, `general.js`,
`style.css`, `app.js`) with the session's rendered JSON (`view.render_session`, exactly what `GET /api/sessions/<id>`
returns, `pending` cleared) embedded as `<script type="application/json" id="lg-session">`. `general.js` finds it and
uses a third source, `StaticSource`, next to `DemoSource` and `LiveSource`: read-only (`App.readOnly`), so there is no
composer, no session list, no Save menu, no quick replies or Start / Continue buttons; a single-choice check left open
can still be answered on the page (right / wrong and the explanation, nothing sent); widgets run in the same sandboxed
iframe with the same CSP; the Map, Plan, Deck (practice in `localStorage`) and Notes panes work; the header says
*Saved copy · <when> · read-only, works offline*. Only the vendored libraries the session uses are embedded (KaTeX with
its woff2 fonts as `data:` URIs, highlight.js, Mermaid), with the helpers Learner Research's single-file export uses
(`harness/export.py`). The file's CSP (`default-src 'none'`, `connect-src 'none'`, inline scripts / styles, `data:`
images and fonts) means it cannot fetch anything, the local API included, and the embedded JSON escapes `<`, `>`, `&`
and U+2028/9, so a `</script>` in a model's text cannot end the element.

*Download notes (Markdown)* is built from the session's source form: front matter (`title`, `topic`, `created`, `saved`,
`tags: [learner-general]`), goal / level / time / tools, the plan as a task list, each chunk in order under `## n · title`
(Markdown as written; `:::kind Title` containers become Obsidian callouts `> [!kind] Title`, `:::hidden` a folded one;
Mermaid as a ```` ```mermaid ```` fence; SVG inline after sanitising; steps as a numbered list; a check as a
`[!question]` callout with its options and the answer + explanation in a `<details>` fold; a widget as
`*(interactive widget: title)*`; the learner's own questions as `[!question] You asked`), the wrap-up, the cheat sheet
(a container titled *Cheat sheet*, lifted out), the glossary and the flashcards. Maths stays `$…$`. The notes load
nothing when opened in Obsidian or an editor preview: raw HTML the model wrote in prose is escaped (as the app shows it),
an image that is not a `data:` URI becomes a plain link, and code spans, fences and maths stay as written. A hand-drawn
SVG gets its `d-*` classes' look written onto the elements in `currentColor` (the app's CSS is not there), so it reads
in a light or a dark theme. A check the tutor asked again appears once, where it was asked last (under the "question
below" pointer). The HTML copy leaves out the run's metadata (`usage`, `adapter`, `model`, `pinned`, `renamed`, `library`); a title
with no ASCII letters or digits names both files after the session id.

## Saved to the library (`library.py`)

*Save map & cheat sheet to library* writes a page into Learner Research's library — `<out>/topic/<session id>/index.html`,
`out` = `harness general --out` (default `output/`, the folder `harness serve` serves) — rendered with Research's own
templates (`templates/topic.html`): a header (title, goal, level, *n of m chunks done*, saved / started, *Open in Learner
General* = `<general url>#s=<id>`), the **knowledge map** through the `concept_graph` macro (the same ConceptGraph widget as
the Map tab: each idea's status drawn the same way — the status rules and the ✓ live in `style.css` / `app.js` for both — and
a legend with the mastered / learning / upcoming counts), and the **cheat sheet**: the body of the last top-level
`:::kind Cheat sheet` container a tutor turn wrote (the wrap-up's), in Research's `.cheat` box. Before the wrap-up the page
says the cheat sheet comes with it; before the plan there is nothing to save (400). The model's Markdown goes through
`view.md` (raw HTML escaped, only inline raster images). A `card.json` beside the page lists the topic on the library home
(*Topics*, after Papers and Books; the top bar of every Research page links `#topics`). Saving again rewrites both and the
home; deleting the session leaves the library copy. `session.library = {saved, path, cheat_sheet, ideas}` records the last
save (written with `touch=False`, left out of the saved HTML copy).

## The API the front end talks to (live mode)

```
GET  /api/health                         {ok, app, adapter, model, tier, effort, demo_only, reason?, catalog:[tools], groups:[...], research_url, projects_url}
GET  /api/sessions                       {sessions:[{id, title, stage, done, total, updated}]}     newest first
POST /api/sessions        {topic}        -> 201 {session}        the tutor's first turn starts at once (session.pending)
GET  /api/sessions/<id>                  -> {session}            the whole rendered session (view.render_session)
POST /api/sessions/<id>/messages  {text} | {answers:{qid: value}, text}   -> {session}   the learner's turn is
                                         appended and the tutor's reply starts (session.pending)
POST /api/sessions/<id>/stop             -> {session}            abandon the pending turn
POST /api/sessions/<id>/delete           -> {ok}                 the folder moves to data/general/trash/
POST /api/sessions/<id>/restore          -> {ok, sessions}       the latest trashed copy comes back; 409 if the id is live again;
                                         a turn deleted mid-call comes back stopped (error, not pending)
POST /api/sessions/<id>/pin   {pinned}   -> {ok, sessions}       `pinned` must be a boolean
POST /api/sessions/<id>/rename {title}   -> {ok, sessions}       one line, 1–80 characters after trimming
GET  /api/sessions/<id>/export?format=html|md   an attachment (Content-Disposition, `<title slug>-<yyyy-mm-dd>.html|md`,
                                         `Content-Security-Policy: sandbox`, `nosniff`): the saved copy or the notes above
POST /api/sessions/<id>/library          -> {ok, library, url}   the map + cheat sheet into the Research library (above);
                                         `url` = Research's URL for the page; 400 before the plan
```

Status codes (JSON bodies `{error}`): 400 bad input (a bad `format`, title or `pinned` too), 403 a foreign `Host` /
`Origin`, 404 unknown session or path (or nothing in the trash to restore), 409 a turn is already pending (or a restore over
a live id), 413 a body over 256 KB, 415 a POST that is not `application/json`, 503 the configured adapter
cannot run here (create / send only: reading old sessions still works).

A tutor turn takes seconds to a minute, so it never blocks a request: while one runs, `session.pending` is
`{started, phase}` (phase is a plain sentence: "Planning your route…", "Writing chunk 2…") and the browser polls
`GET /api/sessions/<id>` (~1.5 s) until `pending` is null, then renders the new messages. A failed turn leaves
`session.error` (shown with a Retry that re-sends the last learner turn). `general.js` keeps the two sources —
`demo` (static/demo.json, canned replies) and `live` (this API) — behind one small interface, so nothing else in the
front end knows which one it is talking to; a third, `static`, plays a saved copy (above). In the demo, pin and rename
work in memory, delete / restore are switched off, and the Save menu's server items are disabled with the reason.

Two more rules the client relies on:

- **A re-send replaces the unanswered turn.** If the last message is a learner turn with no tutor reply after it
  (the learner pressed Stop, or the turn failed), the next POST to `/messages` replaces that learner message instead
  of appending a second one. That is what *Send it again* and *Retry* do.
- **Profile edits are learner turns.** After the interview, a learner turn whose `answers` use the interview's
  question ids (`goal`, `level`, `time`, `tools`) updates `session.profile`, and the tutor acknowledges it. The Notes
  tab's "Tell my tutor" sends exactly that. There is no separate profile endpoint.

**Moving on and the chunk written ahead.** `POST /messages` takes an optional `advance: true`: the learner chooses to
move on, so the reply is the next chunk (or the wrap-up) — with `answers` for a single check that is the "Move on"
button, right or wrong (a wrong answer is recorded in `grades` and masters nothing); with no answers it is the *Next*
chip (an unanswered check is simply left). The learner message keeps `advance: true`, so *Send it again* repeats it. Every
session the API returns carries

```
next: null | {kind: "teach" | "wrapup", chunk: "c3" | null, n: 3 | null, of: 5, title: "…" | null, ready, writing}
```

— what moving on shows (`null` in the interview, once `done`, with no plan; chunk 1 while the plan is on screen):
`ready` = written ahead already, `writing` = being written in the background now. When moving on is served from a chunk
written ahead, the answer to the `POST` already holds the new tutor turn with `pending: null`; when that chunk is still
being written, `pending.phase` is "Finishing chunk 3…" and the turn lands when that one call ends. A saved copy has no
`next`.

`/api/health` carries `research_url` (where Learner Research runs, from `learner.toml [general]`) and `projects_url` (where Learner Projects runs, `config.app_urls()`; both are the switcher's hrefs, and the demo and a saved copy have neither), `tier` / `effort` (the
teaching pair), and `demo_only: true` with a `reason` when the configured adapter cannot run here (not installed, or
`learner.toml` names a profile that does not exist, in which case there is no tutor at all and `POST`s answer 503). The start
screen then explains why and links to `?demo=1`.

## Backend (harness/general/)

```
server.py     the HTTP server: static files + the API above; one Tutor per server (`harness general`, port from [general])
store.py      sessions on disk: data/general/sessions/<id>/session.json (atomic writes), list, load, delete (→ data/general/trash/
              <id>-<unix seconds>, an `x` per collision), restore (the latest copy), title validation; ids are
              `<topic slug>-<6 hex>`, checked by a strict regex before they reach a path
exports.py    the Save menu's files: the lesson as one offline HTML file, study notes as Markdown
library.py    Save → library: the knowledge map + cheat sheet as a Research topic page (topic/<id>/) and its card
tutor.py      one tutor turn: learner side effects → prompt → adapter call (schema-validated, one repair turn) → merge → save
turn.schema.json   what the model returns (the contract for harness/agents/general-tutor.md)
view.py       rendering for the browser (Markdown → HTML, SVG sanitising); the store keeps the source form (`md`, not `html`)
mocktutor.py  scripted turns for the mock adapter (from fixtures/demo-session.json): the whole app runs with no model calls
catalog.py    the learning-tools catalogue (20 tools in four groups)
fixtures/     demo-session.json (the Bayes session, source form) + build_demo.py -> static/demo.json (rendered, for ?demo=1)
static/       index.html, general.css, general.js — the front end; reuses harness/assets/ (style.css, app.js via window.LearnerUI,
              KaTeX, highlight.js, Mermaid)
```

The tutor's role prompt is `harness/agents/general-tutor.md` (`capabilities: []`, one tool-less call per turn); `harness emit`
generates its `.claude/agents/` and `.opencode/agent/` copies. Configuration is `[general]` in `learner.toml`
(`config.GENERAL_DEFAULTS`): `tier` / `effort` for plan, teaching and answers (frontier / high: Opus on Claude Code),
`interview_tier` / `interview_effort` for the first turn (mid / high: Sonnet), `timeout_s` 900, `history_chars` 16000,
`parallel` 2 (a semaphore over turns running at once, across sessions), `prefetch` true (write the next chunk ahead) and
`prefetch_parallel` 2 (its own semaphore), `port` 8766, `research_url`, and, for a `claude`
profile, `claude_args` (`--strict-mcp-config --disable-slash-commands`) and `system_prompt` (`replace`: the role prompt
replaces Claude Code's own instead of riding on it). The calls run from `cwd` (default `<tmp>/learner-general`), outside
this repo, so neither `CLAUDE.md` nor `AGENTS.md` reaches the tutor.

**Session on disk** (source form, never rendered HTML):
`{id, topic, title, created, updated, version, stage, profile, plan: {chunks: [{id, title, goal, minutes, tools, status}]},
map: {nodes: [{id, label, kind, status, summary, taught_in?, mastered_in?}], edges: [{id, source, target, kind, relation, summary}]},
recall: [{id, kind, prompt, answer, ref}], glossary: [{term, definition}], messages: [...], pending, error: {message},
prefetch?, followups, adapter, model, usage: {turns, tokens_in, tokens_out, cost_usd}, pinned?, renamed?, library?}` (`pinned` puts it in the
list's *Pinned* group; `renamed` marks a learner-chosen `title`, which the first turn's title then leaves alone; neither
changes `updated`, so the list order stays newest activity first). On disk `pending` is `{turn, started, kind, phases}` (plus `ctx` / `ahead` while it waits on a
turn written ahead); the browser gets `{started, phase}`. `GET` returns
`view.render_session(session)` (without `prefetch`) plus `done` / `total` (chunks) and `next`. The tutor's call journal goes to
`data/general/sessions/<id>/run/journal.jsonl` (the runtime's journal, so cost and model per turn are on disk). `data/` is
kept data, never the regenerable `work/` cache; `harness general` moves sessions left in `work/general/` over at start.

**One turn** (`POST /messages`, or the first turn after `POST /api/sessions`):

1. Validate: a topic ≤ 200 characters; `text` ≤ 4,000 characters, `answers` a flat object of ≤ 30 ids (`[A-Za-z0-9_-]`, ≤ 64)
   → string (≤ 4,000) or list of ≤ 30 strings (≤ 200 each); at least one of text / answers. 409 if a turn
   is already pending. Replace a trailing unanswered learner turn (see above).
2. Learner side effects, deterministic, before any model call:
   - interview answers → `session.profile` (`goal`, `goal_label`, `level`, `level_label`, `probe`, `tools`, `time`,
     `time_label`; labels from the question's options; "Something else…" text kept as the value and the label);
   - after the interview, answers keyed `goal` / `level` / `time` / `tools` → update the profile;
   - a `single` check id → graded on the server against the stored `answer`; the learner message gets
     `grades: {k1: {correct, picked, answer}}`. `text` checks are judged by the tutor;
   - `advance: true` → kept on the learner message (see *Moving on* above).
3. `pending = {turn, started, kind, phases}` with a list of phase sentences for this kind of turn (they advance with
   elapsed time, 8 s each; the last one holds), saved, and the call starts on a background thread (at most `parallel` run at
   once; a turn stopped while it waited for a slot makes no call).
4. The prompt is built deterministically. It opens with a machine-readable tag line `[turn kind=… session=… chunk=… check=…
   verdict=…]` (what the mock reads; `tutor.parse_directive`) and then: what this turn must do (an explicit directive — write the interview / plan
   from these answers / teach chunk c2 "…" / the learner answered check k1 with "a", which is WRONG, the right
   answer is "b": re-teach, do not advance / … WRONG, and they chose to move on: two sentences on the slip, then teach
   chunk c3 / answer this question and stay on chunk c2 / wrap up), the profile, the
   plan with statuses, the map (ids, labels, statuses, edges), the ids already used (checks, cards, nodes), the
   glossary terms, and the recent conversation condensed (tutor prose truncated, a widget as `[widget: title]`, a
   check with its options and answer, learner turns with their answers and grades) within `history_chars`.
5. The call: `Runtime.agent(prompt, role="general-tutor", schema=turn.schema.json, tier, effort)` — tier and effort
   from `learner.toml [general]` (the interview turn, kind `interview`, has its own, cheaper pair; a reply inside the
   interview uses the teaching pair). Native structured output where the
   harness has it, otherwise emulated, always validated, one repair turn.
6. Merge, with server-side guards:
   - blocks: each checked against its type's own fields; a diagram without source (or SVG that sanitises to nothing), a
     widget without html or a second widget in one turn, an option question with fewer than two options, an unknown
     block type are dropped; sizes are capped (Markdown 40,000 characters, widget html 60,000 bytes, SVG 200,000;
     widget height clamped to 120–900); a `single` check without a valid `answer` becomes a `text` check (for a `text`
     check `answer` is the key points the tutor judges against); ids made
     unique; the `tools` question's options filled from `catalog.for_form()` with the tutor's `recommend` keys marked;
     the first turn always ends up with a `tools` question (added if the tutor forgot it);
   - `plan` block → `session.plan` (statuses kept for ids that survive); chunk statuses follow the turns: the chunk
     of the latest teaching turn is `current`, earlier taught chunks are `done`, the rest `upcoming`; `stage: done`
     marks every chunk done;
   - `map_nodes` / `map_edges` upsert (edges whose ends do not exist are dropped). A node is never newly marked
     `mastered` in a turn that answers a **wrong** graded check. A **right** single-check answer masters the node the
     check names in `node` (or, without one, the one node its chunk taught that is still `learning`), whoever writes
     the reply. `taught_in` / `mastered_in` record the chunk;
   - `recall` cards appended (ids made unique, `ref` = the chunk), `glossary` upserted by term;
   - the server appends the marker blocks: `{type: "recall", cards}` when cards were added and
     `{type: "map", added, mastered, note}` when the map changed — inserted before a trailing check so the check
     stays last;
   - `stage` and `chunk` follow the directive, not the model (`classify` decides the kind from the learner's message: a short
     start / continue message begins or advances the lesson, but not one that negates or delays it ("don't move on yet",
     "not ready", "wait", "before we continue…"); a question stays on the chunk): the first turn is `interview` (a plan or check block in
     it is dropped); before anything is taught a turn is `plan` (a plan reply may begin, with the first chunk only);
     `done` only for a wrap-up; a teaching turn's `chunk` is the one it was told (or the current one); a right answer to
     the current chunk's check, `advance`, or a plain go-ahead moves to the next chunk (also from a check asked with the
     plan: then to chunk 1); questions, profile edits, text checks, a wrong answer without `advance` and any answer to an
     earlier chunk's check without `advance` (right-stay) stay on the current chunk (no rewind, no skip); a text check from an earlier chunk, or one answered after the wrap-up, is judged
     where the learner is (tag `stay=yes`): it never advances the route and never takes a `done` session back to `teach`; question ids never reuse a check's id; `title` from the first turn names the session.
   - a question (or "explain it differently") while the current chunk's last check is unanswered: the tag carries
     `open=<id>`, the directive says to add no check, and the server drops any check the model sent and asks the open
     one again at the end under a new id (`again: <original id>`; answering either closes it); nothing is newly mastered;
   - a map node's `kind` is fixed once set; the prompt lists every node's kind, every edge's relation and summary, and
     every flashcard as prompt → answer (so the tutor can fix a stale edge and not repeat a card or a fact one already states); once a plan exists, the
     interview turns in the condensed history are one line each (the answers are in the profile).
   - free text after the interview answers, with no plan yet, is a plan turn (never a dead end); the one follow-up question
     before planning is counted in `session.followups`;
7. The API answers only requests addressed to it on localhost (`Host`), POSTs only as `application/json` and, with an
   `Origin`, only from itself (403 / 415 otherwise), so a page the learner visits cannot start model calls. Diagram SVG is
   rebuilt from an allowlist before it reaches the page (nothing in it loads from a URL; `<title>` / `<desc>` keep text
   only); a Markdown image shows only an inline raster `data:` URL (any other is its alt text); the page's own CSP limits
   images to the server and `data:` and fetches to the server. A widget runs in a scripts-only sandbox with a CSP that
   shuts fetches and loads, but CSP cannot stop a document navigating itself: the server strips `<meta http-equiv=refresh>`,
   and a widget that navigates away anyway is replaced by a note (its ping nonce is hidden from the widget's code), after
   the request has gone out.
8. **Writing ahead** (`[general] prefetch = true`, the default): after every turn lands — and right after a turn
   written ahead is shown — the server works out the next item (`tutor.next_item`: the chunk after the current one;
   chunk 1 while the plan is on screen; the wrap-up after the last chunk; nothing before a plan or once `done`) and
   starts ONE background call that writes it ahead: the tag carries `ahead=yes` and the directive says the learner is
   still on the previous chunk — answer nothing, no praise or grading, no word on how a check went, heading first,
   nothing mastered. It is kept in `session.prefetch = {turn, target, basis, started, status: running | ready | failed,
   obj?, error?}` (never sent to the browser, left out of saved copies). `basis` hashes the target, the whole plan and
   the profile: a revised plan or a profile edit drops it (a running call is cancelled) and a fresh one starts after the
   next turn; a question in between keeps it; a failed one stays on record (`failed`, also when it failed while waited
   on) and is not written again for the same target and basis, and a turn that fails starts no new one. With
   `prefetch = false` nothing new is written ahead, but one already `ready` (from before a restart) is still shown. These calls
   use the teaching tier, run on their own semaphore (`prefetch_parallel`, default 2, apart from `parallel`), add their
   tokens and cost to `usage` when they end (a turn counts in `usage.turns` only once shown), and are journaled as
   `general:ahead-teach` / `general:ahead-wrapup`. When the learner's turn asks for exactly that item (`tutor.wanted`:
   teach that chunk, a right answer that moves on, `advance`, the wrap-up) and the basis still matches: `ready` → merged
   inside the `POST` (no call at all); `running` with its call begun → `pending = {turn: <its turn>, phases: ["Finishing
   chunk 3…"], ctx}` and the turn lands when that call ends (if it fails, a normal call starts at once, no Retry
   needed); still queued for a slot, failed, or stale → a normal call. Merging a turn written ahead (`merge(…, ahead=True)`)
   lands it exactly on the chunk asked for, drops any plan block in it, ignores its own mastery claims (and never takes a
   mastered node back to `learning`); mastery comes from the learner's answers (step 6). A server restart drops a
   prefetch still `running` and keeps a `ready` one; a delete cancels a running one, and an Undo never brings it back.
9. Stop: `pending = null` at once and the call is cancelled (a CLI adapter's process group is killed, the SDK adapter
   sends no further request), so a stopped turn frees its `parallel` slot and stops costing; anything that still comes
   back is discarded (turn ids differ). A server restart turns
   any persisted `pending` into `error: {message: "The server stopped during this turn — send it again."}`. Deleting a
   session mid-turn discards the result too, and the stray journal folder goes to the trash. Stop on a turn that waits for
   the chunk written ahead only stops the waiting: that call goes on, and *Send it again* shows it once it is ready.
10. Cost bookkeeping: every call's tokens and cost add to `session.usage`; the server prints one line per turn
   (`[general] <id> <kind> 12.3s 4.1k tok $0.062 ✓`; a call written ahead: `[general] <id> ahead c3 … ✓ ready`).

**Mock**: `LEARNER_ADAPTER=mock uv run harness general` (or `--adapter mock`) runs the whole app with scripted turns
from `fixtures/demo-session.json` — the same Bayes session as `?demo=1`, but through the real store, tutor, merge and
API. A learner turn containing "fail" fails once (to exercise `error` / Retry).
