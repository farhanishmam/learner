# harness/general/ — Learner General

The chat tutor for **any topic**, the sibling of Learner Research (which turns a paper or a book chapter into a study
page). You name a topic; the tutor interviews you, plans a short route, then teaches it one chunk per turn.
[DESIGN.md](DESIGN.md) is the authoritative spec (UX, the HTTP API, the backend rules); this page is the map.

```bash
uv run harness general                      # http://127.0.0.1:8766/  (localhost only, no auth)
uv run harness general --adapter mock       # the whole app on scripted turns: no model calls, free
open "http://127.0.0.1:8766/?demo=1"        # the scripted Bayes' theorem session, no server calls at all
```

## The flow

1. **Interview.** One turn of question cards: your goal, what you already know (a scale), a short probe in your own
   words, which learning tools help you (20 of them, in four groups: *See it / Connect it / Do it / Keep it*), time.
2. **Plan.** A roadmap of 3–7 one-idea chunks with minutes and the tools each uses. Start it or adjust it.
3. **Teach.** One chunk per turn: prose with analogies, Mermaid or SVG diagrams, interactive widgets (a sandboxed
   iframe), worked examples revealed step by step, a quick check, flashcards, and a **knowledge map** that marks ideas
   mastered / learning / upcoming as you go. Ask anything, any time. Moving on is always your call: after a wrong
   answer you can **move on** or have it gone over again, and *Next: chunk N* skips ahead whenever you like. While you
   read a chunk the next one is already being **written ahead** in the background, so moving on usually shows it at
   once (its stub says *Ready*).
4. **Wrap-up.** Cheat sheet, the traps, your deck as Anki / CSV.

Every session is saved to disk after each turn (the header says *Saved*). The top bar's **Save** menu downloads the
lesson as **one offline HTML file** (the app itself, read-only, with the session embedded: turns, widgets, checks, map,
deck, notes; no network), **study notes as Markdown** (Obsidian callouts, Mermaid fences, `$maths$`), the deck for Anki
or as CSV, or copies a link to the session (pasting it into an open tab opens that session). **Save map & cheat sheet
to library** writes the knowledge map and the wrap-up's cheat sheet as a page in the Research library
(`output/topic/<id>/index.html`, `harness general --out` to point elsewhere), listed under *Topics* on its home; the map
can go in as soon as there is a plan, the cheat sheet joins it when you save again after the wrap-up. Sessions can be pinned,
renamed, and a delete undone (the trash keeps them; a turn that was running comes back stopped, ready to send again).
The notes load nothing when opened elsewhere (raw HTML escaped, remote images as links), and the HTML copy carries no
token counts, cost or model names.

## Which model

Every turn is one tool-less call on the adapter `learner.toml` names. The `[general]` section picks the tier: the
**frontier** tier at `high` effort for the plan, the teaching and the answers (the CLI's default model, Opus on Claude
Code) and the **mid** tier at `high` for the interview turn (Sonnet). Other keys there: `timeout_s`, `port`,
`research_url` (where the app switcher's *Research* points; *Projects* points at `[projects] port`), `history_chars` (the condensed conversation in each
prompt), `parallel` (turns running at once), `prefetch` (write the next chunk ahead: that call replaces the one moving
on would make, so it costs nothing extra unless the plan or your profile changes after it was written, which wastes that one
call) and `prefetch_parallel` (those calls at once), and for a `claude` profile
`claude_args` / `system_prompt`. The calls run
from a neutral directory (`cwd`, default `<tmp>/learner-general`), so the tutor never reads this repo's `CLAUDE.md`.
With `mock` nothing leaves the machine; if the configured adapter is not installed the app says so and offers the demo.

## Files

| File | Job |
|---|---|
| `server.py` | The stdlib HTTP server: the static front end, the shared `harness/assets/`, and `/api/` (health, sessions, messages, stop, delete, restore, pin, rename, export, library). Host / Origin / Content-Type guards, so a page you happen to visit cannot start a model call. |
| `tutor.py` | One tutor turn: the learner's deterministic side effects (profile from the interview, grading single-choice checks) → the prompt with an explicit directive → one schema-validated call on a background thread → `merge` with the server-side guards → save. Stop cancels the running call (its slot is freed) and discards anything that still comes back, except a turn waiting on the chunk written ahead: Stop only stops the waiting, that call goes on and *Send it again* shows it at once. After each turn lands, one background call writes the next chunk (or the wrap-up) ahead, kept in `session.prefetch` until the learner moves on. |
| `store.py` | Sessions on disk: `data/general/sessions/<id>/session.json` (source form, atomic writes, `pinned` / `renamed`), the call journal in `run/journal.jsonl`; delete moves to `data/general/trash/`, restore brings the latest copy back; `migrate` carries sessions over from the old `work/general/`. |
| `exports.py` | The Save menu's downloads: the lesson as one self-contained HTML file (the front end + the rendered session as embedded JSON, a no-network CSP, only the libraries it uses) and study notes in Markdown. |
| `library.py` | Save → library: the knowledge map (Research's concept-map block, each idea's status kept) and the wrap-up's cheat sheet as `topic/<id>/index.html` + `card.json` in the Research library, then the library home rebuilt. |
| `turn.schema.json` | What the model returns for one turn. The contract for [`harness/agents/general-tutor.md`](../agents/general-tutor.md), the role prompt. |
| `view.py` | Session → what the browser renders: Markdown → HTML on the server, SVG rebuilt from an allowlist. Its docstring is the block contract. |
| `catalog.py` | The learning-tools catalogue: the interview form, the tutor prompt and the docs all read this one list. |
| `mocktutor.py`, `fixtures/` | Scripted turns for the `mock` adapter, and the Bayes session (`demo-session.json`) that `build_demo.py` turns into `static/demo.json` for `?demo=1`. |
| `static/` | The front end: `index.html`, `general.css`, `general.js` (three sources: live, demo, and a saved copy). It reuses `harness/assets/` (style.css, KaTeX, highlight.js, Mermaid) and the concept-map widget through `window.LearnerUI`. |

Sessions are plain JSON under `data/general/` (`--data` moves it). `data/` is gitignored because it is personal, but unlike
`work/` it is **not** a cache: nothing in it can be regenerated, so back it up and never delete it to clean up. Sessions
saved before this moved are carried over from `work/general/` when `harness general` starts. Tests:
`tests/test_general.py`, no model calls.
