"""No-harness adapter: the Anthropic Python SDK with a local tool loop (gameplan §1.7).

The role prompt is the system prompt; the role's capabilities become the tools in `harness/tools.py`; structured
output is a `StructuredOutput` tool whose input schema is the call's schema — the loop ends when the model calls it.
Effort has no direct knob on the Messages API, so the profile maps it to an extended-thinking budget and the journal
records `effort_emulated: true`.

    [profiles.api]
    kind = "api"
    fast = "claude-haiku-4-5-20251001"  mid = "claude-sonnet-5"  frontier = "claude-opus-5"
    thinking = { low = 0, medium = 4096, high = 16384 }     # budget_tokens per effort (0 = thinking off)
    max_tokens = 8192          max_iterations = 80          # tool-loop turns per agent call
    web_search = false         # true adds the server-side web_search tool for roles with the `web` capability
    web_search_tool_type = "web_search_20250305"            # verify against the current API docs before enabling
    shell_allow = ["uv run", "python3", ...]                # bash prefix allowlist (harness/tools.py)
Requires `uv sync --extra api` and ANTHROPIC_API_KEY in the environment (never in learner.toml).
"""
from __future__ import annotations

import os

from .base import AgentAdapter, AgentRequest, AgentResult
from .. import tools as T

STRUCTURED_TOOL = "StructuredOutput"


class ApiAdapter(AgentAdapter):
    name = "api"
    supports_structured_output = True
    supports_effort = False
    structured_phrase = "through the StructuredOutput tool"

    def __init__(self, profile, config):
        super().__init__(profile, config)
        if not profile.options.get("web_search"):
            self.capabilities = frozenset(c for c in self.capabilities if c != "web")   # web_fetch stays; search needs the server tool

    def available(self):
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False, "python package `anthropic` missing — `uv sync --extra api`"
        if not os.environ.get("ANTHROPIC_API_KEY"):
            return False, "ANTHROPIC_API_KEY is not set"
        return True, "anthropic SDK + API key present"

    def run(self, req: AgentRequest) -> AgentResult:
        import anthropic
        o = self.profile.options
        client = anthropic.Anthropic()
        toolset = T.definitions(req.capabilities)
        if req.schema is not None:
            toolset.append({"name": STRUCTURED_TOOL, "description": "Return your final result. Call this exactly once, when you are done; its input is your whole answer.",
                            "input_schema": req.schema})
        if "web" in req.capabilities and o.get("web_search"):
            toolset.append({"type": str(o.get("web_search_tool_type", "web_search_20250305")), "name": "web_search", "max_uses": int(o.get("web_search_max_uses", 8))})
        model = self.profile.model_for(req.tier) or self.profile.model_for("frontier") or str(o.get("default_model", ""))
        if not model:
            return AgentResult(ok=False, error="api profile: no model for tier and no frontier/default_model")
        budget = int(dict(o.get("thinking", {"low": 0, "medium": 4096, "high": 16384})).get(req.effort or "medium", 0))
        max_tokens = max(int(o.get("max_tokens", 8192)), budget + 4096)
        messages: list[dict] = [{"role": "user", "content": req.prompt}]
        result_json, texts, tin, tout, nudged = None, [], 0, 0, False
        for _ in range(int(o.get("max_iterations", 80))):
            if req.cancel is not None and req.cancel.is_set():          # Learner General's Stop: no further request
                return AgentResult(ok=False, error="cancelled", tokens_in=tin, tokens_out=tout)
            kwargs = dict(model=model, max_tokens=max_tokens, messages=messages, tools=toolset)
            if req.system:
                kwargs["system"] = req.system
            if budget > 0:
                kwargs["thinking"] = {"type": "enabled", "budget_tokens": budget}
            try:
                resp = client.messages.create(**kwargs)
            except Exception as e:  # noqa: BLE001
                return AgentResult(ok=False, error=f"API error: {e}", tokens_in=tin, tokens_out=tout)
            tin += resp.usage.input_tokens
            tout += resp.usage.output_tokens
            messages.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in resp.content]})
            tool_results = []
            for b in resp.content:
                if b.type == "text":
                    texts.append(b.text)
                elif b.type == "tool_use":
                    if b.name == STRUCTURED_TOOL:
                        result_json = dict(b.input)
                        tool_results.append({"type": "tool_result", "tool_use_id": b.id, "content": "recorded"})
                    else:
                        out = T.execute(b.name, dict(b.input), cwd=req.cwd, options=o)
                        tool_results.append({"type": "tool_result", "tool_use_id": b.id, "content": out})
            if result_json is not None:
                break
            if resp.stop_reason == "tool_use" and tool_results:
                messages.append({"role": "user", "content": tool_results})
                continue
            if req.schema is not None and not nudged:
                nudged = True
                messages.append({"role": "user", "content": f"Call the {STRUCTURED_TOOL} tool now with your final result."})
                continue
            break
        ok = result_json is not None if req.schema is not None else True
        return AgentResult(ok=ok, json=result_json, text="\n".join(texts), tokens_in=tin, tokens_out=tout,
                           error=None if ok else "the model never called StructuredOutput", meta={"model": model, "thinking_budget": budget})
