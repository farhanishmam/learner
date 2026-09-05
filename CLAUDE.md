@AGENTS.md

## Claude Code specifics

- `/paper`, `/book`, `/upgrade` are the skills in `.claude/skills/`. They call the Workflow scripts in `.claude/workflows/`
  (frozen; the parity oracle for the Python pipelines). The same runs on any harness — and from a `claude -p` batch — as
  `uv run harness study <pdf> ...` / `uv run harness run <workdir>` / `uv run harness upgrade <workdir> --run`.
- `.claude/agents/*.md` is **generated**: edit `harness/agents/<role>.md`, then `uv run harness emit`.
