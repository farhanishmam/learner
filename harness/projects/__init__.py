"""Learner Projects — the third app of the Learner family: a research project board. One card per project (a paper on its way
to a venue), stacked down the page or as kanban columns: its links, its collaborators and its dates (deadlines to meet, answers
to wait for, with a countdown to whichever comes next) on top, action items below (who is on each, and a date), and a timeline
rail that shows what is coming next; a second tab lists your own items by date. Stdlib HTTP server (`uv run harness
projects`), the board kept in data/projects/board.json (version 2; a version-1 file is migrated on read), no model calls. The
spec is DESIGN.md; the logic is store.py, the HTTP layer server.py."""
