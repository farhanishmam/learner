# Learner Projects

A research project board: one kanban column per project (venue, links such as Overleaf and GitHub, the deadline), the
action items below it (who is on each, and a date), and a timeline rail beside the list that fills with ink as the
deadline gets close. Third app of the Learner family, same look as Learner Research and Learner General.

```
uv run harness projects [--port 8768] [--data data] [--no-open] [--allow-remote]     # http://127.0.0.1:8768/
```

- **Port**: `[projects] port` in `learner.toml` (default 8768); `--port` overrides it. Localhost only, no auth, no model calls: a
  `--host` that is not loopback is refused unless you add `--allow-remote` (anyone who can reach the port could then edit the
  board; the Host / Origin checks stop other *websites*, not other machines). Idle or half-sent connections are dropped after 30 s.
- **Data**: `data/projects/board.json` — kept data, not a cache (gitignored because it is personal; never delete it to clean
  up). Every change is written atomically; the first save of each day copies the previous file to
  `data/projects/backups/board-YYYY-MM-DD.json` (the newest 30 are kept). A file that is not a board (bad JSON, wrong
  shape) is moved aside to `board.corrupt-<unix>.json` and the app starts with an empty board (its `rev` carries on upward); a
  read that merely fails (too many open files, permissions) answers 500 and leaves the file alone. Two servers on one data
  folder take turns through `data/projects/.lock`. Deleted items and projects sit in a trash (the last
  50) that the Undo toast restores from. `--data` moves the whole folder.
- **Exports** (Export menu, or `GET /api/export?format=md|ics|json`): Markdown checklist, an iCalendar file (deadlines,
  stages and open items with dates) and the JSON backup — named `projects-YYYY-MM-DD.<ext>`.
- **Demo**: `/?demo=1` plays a sample board in memory; nothing is saved.
- **Keyboard**: see DESIGN.md §4.9 (`n` new item, `p` new project, `/` search, `?` the shortcut sheet).

Spec and API: `DESIGN.md`. Code: `store.py` (the board and every mutation), `server.py` (HTTP), `exports.py`, `static/`.
