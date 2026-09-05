"""Adapters: one class per way of running an agent. `make(name, config)` picks one by profile.

  claude   — headless `claude -p` (Claude Code)                 command — any CLI, via an argv template in learner.toml
  api      — Anthropic SDK + local tools (no harness at all)     mock    — canned schema-valid JSON (parity tests, dry runs)
"""
from __future__ import annotations

from .base import AgentAdapter, AgentRequest, AgentResult, CAPABILITIES, extract_json, schema_block  # noqa: F401


def make(name: str | None, config, **kw) -> AgentAdapter:
    profile = config.profile(name)
    kind = profile.kind
    if kind == "claude":
        from .claude import ClaudeAdapter
        return ClaudeAdapter(profile, config)
    if kind == "command":
        from .command import CommandAdapter
        return CommandAdapter(profile, config)
    if kind == "api":
        from .api import ApiAdapter
        return ApiAdapter(profile, config)
    if kind == "mock":
        from .mock import MockAdapter
        return MockAdapter(profile, config, **kw)
    raise KeyError(f"profile '{profile.name}': unknown kind '{kind}' (claude | command | api | mock)")
