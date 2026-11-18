# Learner Projects — spec

The third app of the Learner family, beside **Learner Research** (papers and books → study pages) and **Learner General**
(a tutor for any topic). **Learner Projects** is a research project board: a whiteboard of kanban columns, **one column
per project** (a paper on its way to a venue), each holding the project's identity at the top (name, venue, links such
as Overleaf and GitHub, the deadline) and its **action items** below: a to-do list where every item can carry **who is
on it** (you or a collaborator) and **a date**. Beside each list runs a **timeline rail**: a quiet vertical line from
the project's start to its deadline that fills with ink as the days pass, with the stages (abstract, supplementary,
rebuttal…) and each item's date marked on it, so a glance shows how close the deadline is and what is due before it.

Same house style as the other two (`harness/assets/style.css`: white, research-article look, monochrome ink, light by
default, dark only via the toggle; one red for errors / overdue only), same top bar, same sound and theme toggles, same
stdlib-server pattern as Learner General (localhost only, Host / Origin / JSON guards), data kept under `data/`.

`uv run harness projects [--port 8768] [--data data] [--no-open] [--allow-remote]` → http://127.0.0.1:8768/
(`[projects] port` in learner.toml). The board has no sign-in, so a `--host` that is not loopback is refused unless
`--allow-remote` is given (then a loud warning). `/?demo=1` plays a sample board in memory with no server writes.

---------------------------------------------------------------------------------------------------------------------

## 1. Files

```
harness/projects/
  __init__.py        one-paragraph docstring (what this app is)
  DESIGN.md          this file — the contract; keep it current
  README.md          short user-facing notes (how to run, where data lives, keyboard)
  store.py           the board on disk + every mutation (validated, under one lock, atomic writes, rev counter, trash, backups)
  server.py          stdlib HTTP: static + /api/ (guards copied from harness/general/server.py's pattern)
  exports.py         Markdown / iCalendar / JSON exports
  static/
    index.html       the app shell (top bar, header, horizon, board, dialogs) — title "Learner Projects"
    projects.css     layered on /assets/style.css
    projects.js      the whole front end (no framework, no build step, ES5-style IIFE like general.js / app.js)
    demo.json        the sample board for /?demo=1 (dates shifted so they stay relative to today)
tests/test_projects.py
```

Shared: `/assets/` serves `harness/assets/` (style.css, app.js — app.js gives the theme toggle, the sound toggle and
`LearnerUI.sound`). The page does not load KaTeX / highlight.js / Mermaid (app.js guards for their absence).

## 2. Data — `data/projects/board.json`

Kept data, not cache (like `data/general/`): never deleted by any cleanup. Atomic writes (tmp + fsync + `os.replace`)
under one process lock, plus an `flock` on `data/projects/.lock` so a second server on the same directory waits instead of
overwriting. Before the first save of each calendar day the current file is copied to
`data/projects/backups/board-YYYY-MM-DD.json`; the newest 30 backups are kept, older ones removed. A missing file = an
empty board (`projects: []`). Only a file that is really not a board (bad UTF-8, bad JSON, the wrong shape) counts as
corrupt: it is never overwritten but renamed to `board.corrupt-<unix>.json`, and the app starts empty with a warning. A
read that merely *fails* (too many open files, permissions, I/O) is not corruption: the request answers 500 and nothing is
moved or written. `rev` never goes backwards across a reset (the new board starts above the old one's rev), so an open tab
never mistakes it for an older state.

```jsonc
{
  "version": 1,                       // schema version of this file
  "rev": 42,                          // bumped by every successful mutation; the client compares it to notice changes
  "me": "",                           // the learner's own name ("" = shown as "Me"); tasks assigned to "me" follow it
  "people": ["Rahim", "Dr. Lee"],     // collaborators offered in the assignee picker (also auto-added on assignment)
  "projects": [
    {
      "id": "p-1a2b3c4d",             // p- + 8 hex
      "name": "Sparse attention for long video",   // 1-120 chars, one line
      "venue": "CVPR 2027",           // 0-60 chars, one line
      "links": [                      // 0-12; url http(s) only, <= 2000 chars; label 0-40 (empty = derived from the host)
        {"label": "Overleaf", "url": "https://www.overleaf.com/project/abc"},
        {"label": "GitHub", "url": "https://github.com/me/repo"}
      ],
      "deadline": {                   // or null
        "label": "Paper submission",  // 0-60 (empty = "Deadline")
        "date": "2026-11-14",         // YYYY-MM-DD, a real date
        "time": "23:59",              // "" or HH:MM (24 h); "" = end of that day
        "tz": "AoE"                   // "AoE" (UTC-12) | "UTC" | "local" (the viewer's own zone) | an IANA zone name
      },
      "stages": [                     // 0-12 milestones, kept sorted by date
        {"id": "s-9f8e7d6c", "label": "Abstract", "date": "2026-11-07"}
      ],
      "start": "2026-09-01",          // where the timeline begins; defaults to the creation day
      "archived": false,
      "created": 1789000000.0, "updated": 1789000000.0,   // unix seconds
      "tasks": [                      // ordered as shown; 0-500 per project
        {
          "id": "t-0a1b2c3d",
          "text": "Run the ablations on K400",   // 1-500 chars, one line
          "done": false,
          "done_at": null,                      // unix seconds when ticked, else null
          "assignee": "me",                     // "" (nobody) | "me" | a name (1-40 chars, one line; "Me"/"me" in any case → "me")
          "due": "2026-11-10",                  // YYYY-MM-DD or null
          "note": "",                           // 0-2000 chars, may be multi-line
          "created": 1789000000.0
        }
      ]
    }
  ],
  "trash": [                          // newest last, capped at 50; GET /api/board never includes it (only "trash_count")
    {"id": "x-77aa88bb", "kind": "task", "item": { /* the task */ }, "project": "p-1a2b3c4d", "index": 3, "deleted": 1789000000.0},
    {"id": "x-11223344", "kind": "project", "item": { /* the project */ }, "index": 0, "deleted": 1789000000.0}
  ]
}
```

Validation is the store's job and raises `ValueError` with a sentence the UI can show (the API's 400). Unknown fields in
a request are ignored. Strings are trimmed; one-line fields reject control characters, U+2028 and U+2029. Ids are
matched by strict regexes (`p-[0-9a-f]{8}`, `t-…`, `s-…`, `x-…`) before any lookup. Limits: 100 projects (archived
included), 500 tasks per project, 50 people. A name added to `people` is deduplicated case-insensitively and never "me".

## 3. API (all JSON; every mutation answers with the whole board, which is small)

```
GET  /api/health                         {ok, app: "learner-projects", urls: {research, general, projects}, data: "<dir>"}
GET  /api/board                          {board}                       board = the file minus trash, plus trash_count
POST /api/projects            {name, venue?, links?, deadline?, stages?, start?}   -> 201 {board, id}
POST /api/projects/order      {ids: [all project ids, in the new order]}           -> {board}
POST /api/projects/<pid>      {any of: name, venue, links, deadline, stages, start, archived}  -> {board}  (a patch)
POST /api/projects/<pid>/delete                                          -> {board, trash_id}
POST /api/projects/<pid>/tasks {text, assignee?, due?, note?, index?}    -> 201 {board, id}    (index: insert position; default = end)
POST /api/tasks/<tid>         {any of: text, done, assignee, due, note}  -> {board}  (a patch)
POST /api/tasks/<tid>/move    {project: <pid>, index: n}                 -> {board}  (same or another project; index clamped)
POST /api/tasks/<tid>/delete                                             -> {board, trash_id}
POST /api/trash/<xid>/restore                                            -> {board}  (a task goes back to its project at its
                                                                          old index, clamped; 409 if that project is gone)
POST /api/settings            {me?, people?}                             -> {board}
GET  /api/export?format=md|ics|json      an attachment: projects-YYYY-MM-DD.md / .ics / .json
```

- A patch sets only the fields it names; `deadline: null` clears the deadline, `due: null` clears a date.
- Setting `done: true` stamps `done_at`; `false` clears it. Assigning a new name adds it to `people`.
- Status codes as Learner General: 400 bad input, 403 foreign Host / Origin, 404 unknown id or path, 409 restore
  conflict, 413 body over 256 KB, 415 a POST that is not `application/json`. Every `/api/` request must carry a
  `Host` naming this server (127.0.0.1 / localhost / [::1] + port); a POST with an `Origin` must come from this server.
- `GET /api/board` may be polled; it is cheap (one file read under the lock).
- Exports: **md** = every active project (archived ones in a short section at the end): `## Name` + venue, links, the
  deadline, stages, then `- [ ] text — @who · due YYYY-MM-DD` items (done ones `- [x]`), notes indented. **ics** =
  one VCALENDAR (`PRODID:-//Learner//Projects//EN`): each project's deadline as a timed event (converted to UTC when
  `tz` is AoE / UTC / an IANA zone, a floating local time for `local`, an all-day event when `time` is ""), each stage
  and each open task's due date as an all-day event (`SUMMARY: [Project] text (who)`); stable `UID`s
  (`<id>@learner-projects`), RFC 5545 escaping (`\\ ; , \n`) and line folding at 75 octets, CRLF line ends.
  **json** = the board as stored (minus trash). All three are served with `Content-Disposition: attachment`,
  `X-Content-Type-Options: nosniff`, `Content-Security-Policy: sandbox`.

**As built (backend decisions the spec left open):**
- A malformed id in a URL (`/api/projects/nonsense`) is a 404, like an unknown one; a malformed id inside a body (`move`'s
  `project`, `order`'s `ids`) is a 400. A well-formed but unknown `project` in a move body is a 404.
- A patch (`/api/projects/<pid>`, `/api/tasks/<tid>`, `/api/settings`) that names no field it knows changes nothing: no save,
  no `rev` bump. Rejected requests change nothing at all (each mutation reads, validates, then writes once).
- A deadline with no `tz` (or an empty one) gets `"AoE"`; `aoe` / `utc` / `LOCAL` are normalised to `AoE` / `UTC` / `local`.
  `date` must lie in 1970–2200. A stage needs a 1–60 character label.
- `index` on create-task / move-task is clamped into range (negative = the start); it must be an integer (not a bool or string).
  Move's `index` is the final position in the destination list.
- Restoring a task whose project is gone is a 409 and the trash entry stays, so it can come back once the project does. A
  trash entry restores once. Deleting a project leaves its tasks' own trash entries alone.
- Link URLs: http(s) only, a host, no credentials (`user:pw@`), no whitespace / control characters / backslashes, ≤ 2000
  characters; surrounding whitespace is trimmed.
- The `.ics` holds **active** projects only (archived ones are left out); a timed deadline is a 30-minute event whose DTEND
  is DTSTART + 30 min as an *instant* (UTC arithmetic, so a wall time in a DST gap or overlap never yields an inverted or
  90-minute event; such a wall time resolves like Python's zoneinfo, fold=0); all-day ones span one day; done items and items
  without a date are not exported.
- The Markdown export escapes Markdown and raw HTML in every prose field (names, venue, labels, item text, notes; a heading's
  trailing `#` too), percent-encodes characters a URI cannot hold inside `[label](<url>)`, and writes note lines only when
  there is a note. `me` is printed as the board's `me` name (else "Me").
- Stage ids are unique across the whole board and the trash: a client-sent id that is already taken is replaced by a fresh
  one. IANA zone names are stored in their canonical case.
- Each request has a 30 s socket timeout, so an idle or short-bodied connection cannot hold a thread; JSON nested too deeply
  is a 400.
- `GET /api/health` → `data` is the `--data` directory as given; the board file is `<data>/projects/board.json`.
- `harness.config`: `PROJECTS_DEFAULTS`, `Config.projects`, and `app_urls(cfg=None, *, projects=None)` for the three app
  switcher URLs (never raises).

## 4. The page

### 4.1 Top bar (the same `.topbar` as Learner General's)
Left: brand **LEARNER** (links to `./`) and the app switcher `.app-switch` — *Research* · *General* · *Projects*
(Projects `aria-current="page"`; Research and General hrefs come from `/api/health` `urls`, like General's
`research_url`; the demo asks `/api/health` too when it is served, so its switcher links the same way; with no answer a
click toasts how to start that app). Right: **New project** (`.btn` with a + icon, label hides under 640 px), **Export**
menu (Markdown, Calendar (.ics), JSON backup, each with a one-line explanation — the same menu pattern as General's Save
menu: `aria-haspopup="menu"`, ArrowDown / ArrowUp open it, arrows / Home / End / Esc inside), the **people** button
(settings popover), the sound toggle and the theme toggle (◐) — both `data-action` buttons that app.js wires.
Export is disabled while the board has no projects ("Nothing to export yet"); in the demo its three entries are disabled
with "Needs the server: uv run harness projects" in place of the explanation. With no server, New project, Export and the
people button are disabled.

### 4.2 Board header
A compact header for a working board (no eyebrow: the top bar already names the app), left-aligned to the board's padding
(24 px above, 16 px to the toolbar):
- the serif title **Projects** (h1, 2rem, serif 500 like the other apps' h1s) and, on the same baseline, one quiet summary
  line in sans: `4 active · 23 open items · 6 yours · next deadline: CVPR 2027 in 12 days` (the project name is a button
  that scrolls to its column). The summary is empty on an empty board, where the card says it all. In the demo a dashed
  pill `Demo — changes are not saved` follows the summary.
- a toolbar row, every label in one size (.78rem, the top bar's): a search field (`/` focuses it; Esc clears, then
  leaves; Enter jumps to the first matching row), a **people filter** (segmented chips: *Everyone* · *Me n* · each
  collaborator with open items *Name n*, plus anyone who still has open items after being removed from the list), a
  *Hide done* switch (the `.switch` from style.css), and an *Archived (n)* toggle button when any project is archived.
- Search matches item text, notes, assignee names, project names and venues (a project whose name or venue matches shows
  all its items). Pressing the active person chip returns to *Everyone*. An item edited or added under a filter stays in
  view until the filters change. *Hide done* and *Archived* are remembered (`localStorage['learner-projects:filters']`);
  the search and the person filter start empty on every load.

### 4.3 The horizon (board-level timeline)
A thin horizontal strip under the header (~64 px, full board width): an axis in `--ui-line` (the family's chart-axis
tone) from **today** (left) to the farthest upcoming deadline or stage (at least 4 weeks, at most 26), Monday ticks with
small day/month labels (10.5 px, every other one when the weeks are narrow), a solid ink "TODAY" marker at the left, and
for every active project its upcoming deadline as a small filled diamond with a label (`CVPR 2027 · 12d`, `· 31h` under
two days) and its upcoming stages as hollow diamonds without labels. Labels stack on up to 3 rows, row 0 nearest the
axis; a label takes the first row where it overlaps no label, its stem crosses no label on a row nearer the axis, and no
stem from a higher label runs through it; past that it lives in the tooltip only. Labels carry a knock-out halo in the
page colour, so a line behind one breaks cleanly. Tooltips: `CVPR 2027 · Paper submission · Fri 14 Nov, 23:59 AoE · in 12
days`, `CVPR 2027 · Abstract · Fri 7 Nov`. Pointing at any marker brings that project's markers forward and fades the
others to 30 %; clicking one scrolls the board to the column and flashes its header. Hidden when no project has a future
date. The strip is decorative (`aria-hidden`): the same facts are in text and reachable by keyboard — the summary's next
deadline button and each column's countdown badge and deadline line.

### 4.4 The board (the whiteboard)
- A horizontally scrolling row of columns (`scroll-snap-type: x proximity`), the page's full width, with a very faint
  dot grid on the board background (radial-gradient dots, 20 px pitch) — the "whiteboard" feel. Vertical scroll is the
  page's; each column grows with its content (no inner scroll), aligned to the top.
- Column width 360 px (300 px under 640 px; then columns snap one per view). Gap 20 px (16 px on phones). Board padding
  matches the header.
- After the last column: a dashed ghost column "**+ New project**" (same height as a short column) that opens the project
  dialog; hidden while a search or person filter is on.
- Board states, each a centred card in the board area (serif title, one sentence, buttons):
  - empty board: an illustration of two mini columns, "Your research board", "One column per paper: its venue, links and
    deadline on top, the action items that get it there below, and a timeline that shows how close the deadline is.",
    **New project** (primary) and *See an example* (`./?demo=1`);
  - every project archived: "Every project is archived" — **Show archived**, *New project*;
  - a filter matching nothing: "Nothing to show" (`Nothing matches "…" for Rahim.`) — *Clear the filters*;
  - no server: see §4.8.
- With *Archived* on, archived columns appear in their place, header content dimmed, an `Archived` badge where the
  countdown would be.

### 4.5 A project column
A `.card`-like surface (`--surface`, 1 px `--border`, radius 12 px; `--shadow-1` on hover, `--shadow-2` while dragged;
in dark a 2.5 % ink lift over the page). The column's internal grid: 16 px side padding, so the venue, name, links,
deadline, progress bar and the rail's 2 px line all start on the same x. Top to bottom:

**Header** (padding 16 px 16 px 12 px):
1. Row: venue as an eyebrow (`.7rem`, 700, letter-spacing .12em, uppercase, `--text-2`; omitted when empty) · on the
   right the **countdown badge** and a `⋯` icon button opening the project menu: *Edit project*, *Add a stage*, *Add a
   deadline* / *Change the deadline* (the dialog, focused on that field), *Archive* / *Unarchive*, a separator, *Delete
   project…*. Archive shows `Archived "…" — Undo` (Undo unarchives). *Delete project…* opens a small confirm popover
   (`role="alertdialog"`: "Delete this project and its 12 items? Undo is available for a while." — *Keep* focused,
   *Delete* in red) and then the delete toast with Undo. A drag grip (six dots, `--muted`) appears at the far left on
   hover — the column's handle.
2. Project name: serif, 1.2rem, 600, `--text`, wraps; click (or Enter when focused) edits it inline (an input styled
   the same; Enter saves, Esc cancels, blur saves; an empty name is refused).
3. Links: small chips (`.72rem`, 1 px `--btn-line`, radius 999px, transparent, a 12 px monochrome glyph + label) —
   Overleaf (a leaf glyph), GitHub / GitLab (a branch glyph), arXiv / OpenReview / Google Docs / Notion (a document
   glyph), Drive (a folder), W&B (a chart), Slack (a speech bubble), anything else → a link glyph + the host name. Open
   in a new tab (`rel="noopener noreferrer"`); only http(s) hrefs without credentials are ever rendered. A trailing
   dashed `+` chip adds a link (a small popover: URL field, label auto-filled from the host until edited, Enter adds;
   "Edit or remove links in Edit project"). Labels are generic text, not brand logos.
4. Deadline line (`.8rem`, `--text-2`): `Paper submission · Fri 14 Nov, 23:59 AoE` (date in the viewer's locale,
   short weekday; time + zone only when set; a long label wraps). No deadline → a quiet `+ Add deadline` text button.
5. Progress: a 3 px hairline bar of the open/done ratio (`--border` track, ink fill) with `7 of 12 done` at its right
   in `.72rem` `--muted`. Omitted while there are no items.

**Countdown badge** (the `.badge` shape from style.css), by time left to the deadline instant:
- more than 30 days → `in 6 wk` (quiet outline badge);
- 8–30 days → `23 days` (quiet outline);
- 2–7 days → `5 days` solid ink (`.badge.warn` look without the "!": ink background, `--bg` text);
- under 48 h → `31 h left` solid ink; under 1 h → `Due now`;
- passed → `Passed` (muted text only), and the rail shows it fully inked.
Its tooltip gives the deadline, the viewer's own time and the days and hours left.

**Body** = the rail (left, 32 px gutter) + the item list (right). Padding 4 px 16 px 16 px 32 px; `min-height` 180 px so
the rail always has length.

**The timeline rail** (the heart of the design; subtle):
- An absolutely positioned SVG in the body's left gutter, spanning the body's height, redrawn on resize
  (ResizeObserver) and on every render. Its 2 px line sits flush with the header's text.
- The axis runs top = `start` → bottom = the **end**: the latest of the deadline and the stages. The scale bends at
  today so the time that matters gets the room: the days left get at least 22 px each (up to 60 % of the rail), the week
  just gone at least 14 px a day (up to 18 %), each never less than its linear share (so the ink still grows every day);
  the older weeks share what is left. Linear when today is outside `start`…`end`.
- The line: from the top to **today** solid 2 px ink (`--text`), the elapsed part; from today to the end a 1 px
  `--ui-line` hairline (the time left, visible at ≥ 3:1). When 7 days or fewer remain, the part up to the deadline becomes
  a 1.5 px ink dashed line (dash 3 / gap 3) — "getting close" without colour; past the deadline (a later stage) it is the
  hairline again.
- **Today**: a 7 px ink dot with a soft halo (`--accent-soft`), its `<title>`: "Today · 12 days to the deadline".
- **Deadline**: a 9 px filled ink diamond, `<title>` = "Paper submission · Fri 14 Nov" (no label in the narrow gutter:
  the header carries the deadline text).
- **Stages**: 7 px hollow diamonds (1.5 px ink stroke, column-coloured fill; past stages filled `--text-2`), `<title>` =
  label + date.
- **Items' dates**: a 5 px dot per *visible* open row with a due date, at noon of its day (`--g4`; overdue → `--c-pitfall`).
  Dates before `start` clamp to the top; after the end, a small chevron under the rail. Dots that would collide are
  spread apart: each stays on its own side of today, every stage and the deadline (an overdue dot never slips below
  today), 7 px from its neighbours where the room allows, as near its own date as it can be. Done items draw no dot.
- **The map**: hovering or focusing a row enlarges its dot to 7 px ink and draws a dotted leader (round dots, `--g4`;
  red for an overdue item) from the dot along a lane just right of the rail to the row's drag grip; hovering a rail dot
  lights its row (`--surface-2`) and shows that grip; clicking a dot focuses the row.
- No deadline → a dotted 1 px `--border-2` hairline (dash 2 / gap 4: deliberately "no timeline"), no markers.
- Reduced motion: no transitions on the rail.

**Items** (the to-do list):
- Each row is **one Tab stop** (`li tabindex=0`; its checkbox, chips and buttons are `tabindex=-1`, reached by the keys
  of §4.9 or the pointer). A round 18 px checkbox (1.5 px `--ui-line` ring; checked = ink fill with a `--bg` ✓, the
  stroke drawn in 150 ms), the text (sans `.9rem`, `--text`, wraps), and a meta line under it (`.74rem`): the **assignee
  chip** and the **date chip**, both buttons opening popovers. Without either, a hover / focus shows faint `+ who` /
  `+ date` buttons and a `⋯` at the right, over a fade in the row's own colour (no layout shift); on touch the `⋯` is
  always there.
- **Ticking off**: the sound `right`, an announcement, the tick and the strike-through land for 340 ms, then the edit is
  sent and the row moves to the done list. One pending tick per item: a second toggle inside that window (a quick double
  click, Space twice) cancels it and nothing is sent; the same change twice is ignored. Unticking is sent at once.
- **Assignee chip**: an 18 px avatar circle + the short name (`Me` for "me"). Me = solid ink: your initials when your
  name is set, else a person glyph. Collaborators take one of four looks by a stable hash of the name, every one with
  AA-contrast initials (9 px, 700): solid `--g2`, solid `--g3` (both with `--bg` initials), a `--surface-2` disc with a
  `--ui-line` ring and ink initials, a transparent disc with a 1.5 px `--g3` ring and `--text-2` initials.
- **Date chip** states: no date → hidden; more than 7 days away → `--muted` text `28 Nov`; within 7 days → ink text
  `Thu · 3d`; tomorrow → ink `Tomorrow`; today → `TODAY` in the countdown badge's shape (solid ink, radius 4, uppercase
  .64rem), never heavier than the red; overdue and open → `--c-pitfall` text `2d overdue` (the only red on the board);
  done → muted, no relative part. A date-only meta line lines its label up with the item text.
- Click the text to edit inline (input, same metrics; Enter saves, Esc cancels; empty + Enter = delete with Undo, empty
  + blur keeps the item).
- The `⋯` menu: *Edit* (E), *Add a note* / *Edit note*, *Assign…* / *Assigned to Rahim* (A), *Set a date…* / *Due 28 Nov*
  (D), then a *Move to* heading with every other active project listed inline (venue at the right), then *Delete* (Del).
  A note, when present, shows as a one-line muted excerpt under the meta line; clicking it opens a textarea (⌘/Ctrl
  Enter or blur saves, Esc cancels).
- Done items sit under a `3 done` disclosure at the bottom of the list (collapsed by default per project, remembered in
  `localStorage['learner-projects:done-open']`); with *Hide done* on it is hidden entirely. A done row: muted text,
  line-through, no grip.
- **Add an item**: at the end of the list a ghost row `+ Add an action item` → an inline input. Enter adds and keeps the
  input open for the next one; Esc closes; an empty input closes on blur. With a person filter on, a new item is assigned
  to that person unless `@name` says otherwise. Smart tokens, previewed live as chips under the input and removed from
  the text (with the comma, full stop or colon that closed them):
  - `@name` — the first `@` that names someone: an existing name or `me`, longest first, ignoring case, dots and extra
    spaces (`@dr lee` is "Dr. Lee"), followed by a space, punctuation or `'s` (dropped); else a new name — one word, or an
    honorific and the word after it (`@Dr. Lee`), added to the people list on save. `@a@b.com` is left alone.
  - `!date` — the first `!` that reads as a date: `!today` / `!tod`, `!tomorrow` / `!tom` / `!tmr` / `!tmrw`, a weekday
    (any 3+ letter prefix: `!fri`, `!thurs`; the next one, a week ahead on that same weekday), `!nov 12` / `!12 nov` /
    `!november 12th` (any 3+ letter month prefix, ordinals allowed; this year, or next year if already past),
    `!2026-11-12`, `!+3d`, `!+2w`.
  - A `!` token that looks like a date but is none (`!nov 31`, `!feb 29` in a non-leap year, `!2026-02-30`, `!mar`) shows
    `!nov 31 is not a date` in red and Enter does not add the item until it is fixed or removed; a `!word` that is no
    weekday or month (`!important`) is ordinary text. Tokens with no words left show `Add a few words too`, and Enter
    waits for them.

**Popovers** (one shared component, `role="dialog"` / `role="menu"` / `role="alertdialog"` as fits):
- Placed under the trigger, else over it, else on the roomier side kept inside the window; at most min(70 vh, 520 px)
  tall, scrolling inside (a long *Move to* list never grows the page). Esc, an outside press, or the board scrolling its
  trigger away closes them. Focus moves into them and back to the trigger (or the row) on Esc; Tab past the last control
  (Shift+Tab before the first, or Tab anywhere in a menu) closes them and returns focus the same way; focus moved
  anywhere else closes them quietly, so a popover never lingers and holds the board's updates back.
- *Assignee*: `Me` (with your name at the right if set, truncated), each person, `Nobody` (the current one ticked), and an
  input "Someone else…" (Enter assigns and adds the name). Arrows move, Home / End jump, Enter picks.
- *Date*: quick picks — Today, Tomorrow, Friday (*Next Friday* on a Friday), Next Monday, A week before the deadline
  (only while that day is still ahead), The deadline day (the last two only with a deadline) — each with its date at the
  right and the current one ticked; a native `<input type="date">` with a *Set* button (Enter sets too); *Clear the date*
  only when the item has one.
- In a picker the details line up whether or not a row is ticked (the tick has its own 16 px column at the right).
- Destructive entries (*Delete*, *Delete project…*) are ink at rest and turn red only when pointed at or focused.
- Phones (< 640 px): every popover is a bottom sheet with a grab handle, a scrim and its own focus trap.
- Dark: popovers, sheets and the dialog sit one step above the columns (`--surface-2`, `--border-2`); their inputs stay
  `--surface`, inset.

**Drag and drop** (pointer events, not HTML5 DnD, so it works with touch and pen):
- Items: drag by the grip (or long-press 300 ms on touch) within a column or into another column; a 2 px ink insertion
  line (with a ring at its left end) shows the drop slot; the dragged row follows the pointer as a lifted ghost
  (`--shadow-2`, 2° tilt, no tilt under reduced motion); the board auto-scrolls horizontally near its edges and the page
  vertically near the window edges. Drop → `POST /move` (dropping a row on its own place sends nothing).
- Columns: drag by the header grip; the other columns slide aside (transform transitions) and the dropped one glides
  into its slot; the lifted column stays between the first and the last slot and the board never scrolls past the last
  column. Drop → `POST /order`.
- While dragging, nothing under the pointer shows its hover look (rows, grips, actions, the name's underline, the column
  shadow): the insertion line is the one signal. Esc cancels a drag.
- Keyboard equivalents: focused item → `Alt+↑/↓` reorders, `Alt+←/→` moves to the neighbouring column; focused column
  name → `Alt+←/→` reorders columns. Announced through an `aria-live` region ("Moved to ICLR 2027, position 2",
  "Already in the last column.", "Already the first column.").

### 4.6 The project dialog (new / edit)
A centred modal (own focus trap, Esc closes and returns focus, a scrim of `color-mix(--text 30%)` in light and
`rgba(0,0,0,.55)` in dark — an ink wash would lighten a dark page), width min(560px, 100vw-32px), radius 14px,
`--shadow-2`; on phones a full-width sheet from the bottom. Title: serif "New project" / "Edit project". Fields (label at
the left, a quiet hint at the right; hints hide on phones):
- **Name*** (autofocus).
- **Venue** with a `<datalist>` of common venues (CVPR, ICCV, ECCV, NeurIPS, ICML, ICLR, AAAI, IJCAI, ACL, EMNLP, NAACL,
  COLING, KDD, WWW, SIGIR, CHI, WACV, BMVC, MICCAI + this year and next; TPAMI, IJCV, TMLR, JMLR, Nature, Science, arXiv
  without a year) — names only, no dates: deadlines are typed by the user.
- **Links**: rows of [URL] [label (auto from the host until edited)] [remove]; buttons *+ Overleaf*, *+ GitHub*, *+ Link*
  (prefilled stubs; an untouched stub is dropped on save). At most 12.
- **Deadline**: label (placeholder "Paper submission"); date; time — a text field (`inputmode="numeric"`, placeholder
  23:59) that normalises on blur (`9` → `09:00`, `930` / `9.30` / `9h30` → `09:30`); zone select (Anywhere on Earth (AoE),
  Pacific (Los Angeles), Eastern (New York), UTC, Central Europe (Paris), China (Shanghai), Your local time; a stored zone
  outside the list is offered too); a *Clear* button that empties all four. A live line under it: "Fri 14 Nov 2026, 23:59
  AoE = Sat 15 Nov, 17:59 your time · in 12 days".
- **Stages**: rows of [label] [date] [remove], *+ Stage* (suggested labels in a datalist: Abstract, Full paper,
  Supplementary, Rebuttal, Camera-ready, Internal review, Draft to advisor). Enter in a stage label moves to its date.
- **Timeline starts**: date (default today for a new project; "Where the rail begins").
- Footer: left — *Archive* / *Unarchive* (edit only; Archive shows the same Undo toast as the menu) and *Delete…* (grey at
  rest; it turns the footer into an inline confirm, "Delete this project and its 12 items? Undo is available for a
  while." with *Keep* and a red *Delete project*); right — *Cancel*, **Create project** / **Save** (primary). ⌘/Ctrl
  Enter saves from any field.
- Validation errors show inline under the field in `--c-pitfall` and focus the first one; the server's 400 shows at the
  top of the form ("Not saved. …").
- Editing sends only the fields changed in the dialog, so a change another tab made to any other field survives. If
  another tab changed one of those same fields while the dialog was open, the first Save does not overwrite it: the top
  of the form says "Changed elsewhere. Another tab changed the links while this was open. Save again to use what is here
  instead, or Cancel to keep that version." Saving with nothing changed just closes.

### 4.7 Settings popover (the people button)
"You" — a name field ("Shown for items assigned to Me"; saved on change or Enter); "Collaborators" — the list with a
remove × each (their items stay assigned) and an "Add a name, then Enter" field (a name already there, or "me", is
refused inline). Each add or remove is applied to the board as it is when the edit is sent, so a name another tab added
meanwhile stays (`POST /api/settings`).

### 4.8 Feedback, sync, errors
- Optimistic: every edit updates the local board at once, then the request; the response's board replaces the local one
  once every pending edit has answered. Edits go out one at a time, in the order they were made. The edits that rewrite a
  whole list (adding a link from the `+` chip, adding / removing a person, reordering columns) build that list from a
  board fetched as the edit goes out, so they never undo another tab's change made since the last poll. A failed request
  → a red-marked toast with the server's message and a refetch.
- Deleting a task or a project shows a toast `Deleted "…" — Undo` (General's `.toast` + `.toast-act` look, bottom
  centre, 6 s; ⌘/Ctrl Z works too while it shows) → `POST /api/trash/<id>/restore`.
- Sync: poll `GET /api/board` every 15 s while the tab is visible and on `focus` / `visibilitychange`; a board with a new
  `rev` re-renders. A poll that was in flight while an edit was sent or answered is dropped (it is older than that edit's
  answer). Re-renders wait while an inline editor, popover, dialog, drag or pending tick is open, and while a pointer is
  pressed (so the row under a click is never rebuilt before the click lands); they run when the last one lets go. Every
  minute the countdowns, today and the overdue states refresh.
- No server: when the page is served but `/api/health` cannot be reached, a calm centred panel — "The board needs its
  server. Start it with `uv run harness projects`, then reload." — with *Reload* and *See an example*; New project, Export
  and the people button are disabled and the app switcher toasts how to start each app. The page loads its styles and
  scripts by relative paths, so opened from disk (`file://…/harness/projects/static/index.html`) it still styles itself
  and shows the same panel, worded for a file ("open the address it prints"), without the demo link (the demo needs the
  server too).
- `/?demo=1`: loads `static/demo.json` and shifts every date by (today − `anchor`) days, then runs entirely in memory
  (every mutation applies locally through the same operations as the optimistic copy; only `GET /api/health` reaches the
  server). Four projects: a CVPR paper 5 days out (12 items: overdue, today, tomorrow, this week, a done list, notes,
  two stages), an ACL paper ~6 weeks out, a thesis chapter with no deadline (the dotted rail), and an archived, passed
  EMNLP paper; four collaborators. The dashed pill says changes are not saved; exports are disabled. Used for screenshots
  and tests. The page sets `window.__pjReady` when the first board (or the no-server panel) is on screen, and
  `window.LearnerProjects` exposes `parseSmart`, `instantOf` (a Date) and `countdown` for tests.
- Deadline instants: AoE = UTC-12, UTC, the viewer's own zone (`local`), or an IANA zone; no time = the end of that day.
  A wall time the clocks skip or repeat is resolved as Python's zoneinfo does (PEP 495 fold=0, like the `.ics` export):
  a repeated time is its earlier instant, a skipped one is read with the offset before the change (and named by it).

### 4.9 Keyboard
Tab order: the top bar, the toolbar, then each column — its name, links, ⋯ and buttons, then **one stop per item row**,
then the add row. Every control has a visible focus ring (style.css's). The `?` sheet lists:
- Anywhere: `N` new item in this column (the focused one, else the first; on an empty board the project dialog), `P` new project, `/` search, `?` this sheet,
  `⌘/Ctrl Z` undo the last delete (while its toast shows), `Esc` close or cancel.
- On a focused item: `Space` / `X` tick off (or back), `Enter` / `E` edit, `A` assign, `D` date, `M` (also the
  ContextMenu key and Shift+F10) more: note, move, delete; `Delete` / `Backspace` delete (with Undo); `↑` / `↓` / `Home` /
  `End` move between rows (↓ past the last row reaches the add button, ↑ from it comes back); `Alt+↑/↓` reorder;
  `Alt+←/→` move to the neighbouring column.
- On a project name: `Enter` rename; `Alt+←/→` move the column.
- In the add box: `@name` assign, `!fri` `!nov 12` `!+3d` date.
- In popovers: arrows / Home / End move, Enter picks, Esc closes; Tab leaves (and closes). In the dialog: Tab stays inside,
  ⌘/Ctrl Enter saves; in a note, ⌘/Ctrl Enter saves.

### 4.10 Visual language (non-negotiable)
- Monochrome: ink `--text` on `--bg`; greys from the tokens; **red only** for overdue items and errors
  (`--c-pitfall`): the overdue chip, dot and leader, `!… is not a date`, form errors, the error toast's mark, and the armed
  delete confirm. Destructive entries are ink or grey at rest and turn red only on hover / focus. Status by ink weight,
  never hue. Dark mode via the toggle (all colours from tokens, so it follows).
- Type: serif (Charter stack) for the page title, column names, dialog and sheet titles and the state cards; sans for
  everything else. The smallest text is the `.badge`'s .64rem (avatar initials, 9 px bold, aside).
- Hover: firmer ink border or a `--surface-2` wash; primary buttons lift 1 px (`--lift`); press: scale .98 (.94 for the
  18 px checkbox ring) — all 150 ms `--ease`. Every hover look, including a row's revealed grip and actions, is under
  `(hover: hover)` so nothing sticks after a tap; none of the movement under `prefers-reduced-motion`. Reuse `.btn`,
  `.btn.primary`, `.badge`, `.switch`, `.eyebrow`, `.app-switch`, `.topbar`, `.sound-btn`, `.toast` from style.css; add
  only what the board needs.
- Spacing on a 4 px grid; radii 4 (badges) / 6 (controls) / 8 (rows) / 12 (columns, popovers) / 14 (dialog, cards);
  shadows `--shadow-1` / `--shadow-2` (defined as general.css does).
- Mobile (< 640 px): the summary wraps under the title, the toolbar scrolls horizontally with a fade, columns 300 px with
  mandatory snap, the top bar's buttons become icons, popovers become bottom sheets, the dialog a full-width sheet.
- Accessibility: columns are `<section aria-labelledby>`; the list is a `<ul>`; checkboxes are real
  `<input type="checkbox">` (custom-styled) with labels; rows carry `aria-describedby` help naming their keys; the rail
  and the horizon are `aria-hidden` with the same facts in text (the countdown badge, the deadline line, date chips, the
  summary); moves, ticks and saves are announced through `aria-live`; contrast ≥ 4.5:1 for text (avatars included) and
  ≥ 3:1 for control boundaries and the rail's hairline.
