"""Generated glue: the Claude Code agent files carry exactly the tool sets the roles declare — every role that writes a parts
file has Write (the original noter / mapper could not write the files their prompts named), the blind solver still cannot."""
from __future__ import annotations

from pathlib import Path

from harness import emit
from harness.runtime import parse_role

RW = {"Read", "Write", "Edit", "Grep", "Glob", "Bash"}
ORIGINAL_TOOLS = {
    "assembler": RW, "diagrammer": RW, "exercise-writer": RW, "explainer": RW, "reader": RW, "recaller": RW, "tutor": RW,
    "historian": RW | {"WebSearch", "WebFetch"}, "verifier": RW | {"WebFetch"},
    "mapper": {"Read", "Write", "Edit", "Grep", "Glob"}, "noter": {"Read", "Write", "Edit", "Grep", "Glob"},
    "solver": {"Read", "Grep", "Glob", "Bash"},
    "asker": set(),                                     # the chat popup's one-turn answer: no tools at all
    "general-tutor": set(),                             # Learner General: one tool-less call per chat turn
}


def test_claude_agents_keep_their_tool_sets():
    files = emit.render(("claude",))
    assert set(files) == {f".claude/agents/{n}.md" for n in ORIGINAL_TOOLS}
    for name, want in ORIGINAL_TOOLS.items():
        meta, body = parse_role(files[f".claude/agents/{name}.md"])
        assert {t.strip() for t in meta["tools"].split(",") if t.strip()} == want, name
        assert meta["name"] == name and body.strip()


def test_every_role_that_names_a_parts_file_can_write_it():
    for name, meta, body in emit.roles():
        if "parts" in body and name != "solver":
            assert "write" in meta["capabilities"], f"{name} is told to write a parts file but cannot"


def test_generated_body_is_the_source_body():
    for name, meta, body in emit.roles():
        assert parse_role(emit.render(("claude",))[f".claude/agents/{name}.md"])[1] == body


def test_emit_is_idempotent_and_check_detects_drift(tmp_path: Path):
    emit.write(("claude", "codex", "opencode"), root=tmp_path)
    assert emit.stale(("claude", "codex", "opencode"), root=tmp_path) == []
    (tmp_path / ".claude/agents/noter.md").write_text("tampered", encoding="utf-8")
    assert emit.stale(("claude",), root=tmp_path) == [".claude/agents/noter.md"]


def test_other_harnesses_get_front_doors_and_roles():
    files = emit.render(("codex", "opencode"))
    assert {".codex/prompts/paper.md", ".codex/prompts/book.md", ".codex/prompts/upgrade.md", ".opencode/command/paper.md", ".opencode/agent/noter.md"} <= set(files)
    assert "uv run harness study $ARGUMENTS --type paper --adapter codex" in files[".codex/prompts/paper.md"]
    assert "bash: false" in files[".opencode/agent/noter.md"] and "bash: true" in files[".opencode/agent/assembler.md"]


def test_repo_generated_files_are_current():
    assert emit.stale(("claude",)) == [], "run `uv run harness emit`"
