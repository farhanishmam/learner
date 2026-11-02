"""Claude Code adapter: one headless `claude -p` process per agent call.

Verified against Claude Code 2.1.251 (`harness doctor` re-checks the flags against whatever is installed):
  --output-format json      one JSON envelope on stdout: {type, subtype, is_error, result, structured_output, usage, total_cost_usd, ...}
  --json-schema <schema>    native structured output — the envelope's `structured_output` is the validated object
  --effort low|medium|high  native effort knob
  --model <alias|id>        haiku / sonnet / opus / a full id; omitted for the `frontier` tier ("" in the profile) so the
                            call inherits the CLI's default model, exactly as a Workflow `agent()` without `model:` did
  --append-system-prompt    the role prompt (body of harness/agents/<role>.md), on top of Claude Code's own system prompt
  --tools A,B,C             restricts the built-in tool set to the role's capabilities
  --allowedTools ...        pre-approves those tools (and the Bash patterns below) so nothing prompts
  --permission-mode dontAsk anything not pre-approved is denied instead of hanging on a prompt (unattended runs)
The prompt goes in on stdin (no ARG_MAX worries for the reader's inline notes). `CLAUDECODE` is stripped from the
child's environment so this also works when `harness run` is itself launched from inside a Claude Code session.

Profile options (learner.toml [profiles.claude]):
  binary = "claude"                       permission_mode = "dontAsk"        max_budget_usd = 0 (0 = no cap)
  allowed_tools = ["Bash(uv run *)", ...] Bash patterns approved for roles with the `shell` capability
  extra_args = ["--no-session-persistence"]
  system_prompt_mode = "append"           "append" (default): the role prompt rides on --append-system-prompt;
                                          "replace": --system-prompt instead, so Claude Code's own coding-agent
                                          prompt is dropped (Learner General sets it on its copy of the profile)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess

from .base import AgentAdapter, AgentRequest, AgentResult, Cancelled, extract_json, run_process

TOOLS = {"read": ["Read", "Glob"], "grep": ["Grep"], "shell": ["Bash"], "write": ["Write", "Edit"],
         "web": ["WebSearch", "WebFetch"], "fetch": ["WebFetch"]}
TOOL_ORDER = ["Read", "Write", "Edit", "Grep", "Glob", "Bash", "WebSearch", "WebFetch"]
DEFAULT_ALLOWED_BASH = ["Bash(uv run *)", "Bash(MPLBACKEND=Agg uv run *)", "Bash(python3 *)", "Bash(python *)",
                        "Bash(ls *)", "Bash(cat *)", "Bash(mkdir *)", "Bash(head *)", "Bash(tail *)", "Bash(wc *)"]
STRIP_ENV = ("CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION")


def tools_for(capabilities) -> list[str]:
    want = {t for c in capabilities for t in TOOLS.get(c, [])}
    return [t for t in TOOL_ORDER if t in want]


class ClaudeAdapter(AgentAdapter):
    name = "claude"
    supports_structured_output = True
    supports_effort = True
    structured_phrase = "through the StructuredOutput tool"

    @property
    def binary(self) -> str:
        return str(self.profile.options.get("binary", "claude"))

    def available(self):
        path = shutil.which(self.binary)
        if not path:
            return False, f"`{self.binary}` not on PATH"
        try:
            v = subprocess.run([self.binary, "--version"], capture_output=True, text=True, timeout=30).stdout.strip()
        except Exception as e:  # noqa: BLE001
            return False, f"`{self.binary} --version` failed: {e}"
        return True, v

    def argv(self, req: AgentRequest) -> list[str]:
        o = self.profile.options
        argv = [self.binary, "-p", "--output-format", "json"]
        model = self.profile.model_for(req.tier)
        if model:
            argv += ["--model", model]
        effort = self.profile.effort_for(req.effort)
        if effort:
            argv += ["--effort", effort]
        if req.schema is not None:
            argv += ["--json-schema", json.dumps(req.schema, ensure_ascii=False)]
        if req.system:
            flag = "--system-prompt" if o.get("system_prompt_mode", "append") == "replace" else "--append-system-prompt"
            argv += [flag, req.system]
        tools = tools_for(req.capabilities)
        argv += ["--tools", ",".join(tools)]
        argv += ["--permission-mode", str(o.get("permission_mode", "dontAsk"))]
        budget = float(o.get("max_budget_usd", 0) or 0)
        if budget > 0:
            argv += ["--max-budget-usd", str(budget)]
        argv += list(o.get("extra_args", ["--no-session-persistence"]))
        allowed = [t for t in tools if t != "Bash"]
        if "shell" in req.capabilities:
            allowed += list(o.get("allowed_tools", DEFAULT_ALLOWED_BASH))
        if allowed:
            argv += ["--allowedTools", *allowed]        # variadic: keep it last (the prompt arrives on stdin)
        return argv

    def run(self, req: AgentRequest) -> AgentResult:
        env = {k: v for k, v in os.environ.items() if k not in STRIP_ENV}
        try:
            p = run_process(self.argv(req), input=req.prompt, cwd=str(req.cwd), env=env, timeout=req.timeout_s, cancel=req.cancel)
        except subprocess.TimeoutExpired:
            return AgentResult(ok=False, error=f"timeout after {req.timeout_s}s")
        except Cancelled:
            return AgentResult(ok=False, error="cancelled")
        try:
            envelope = json.loads(p.stdout)
        except ValueError:
            tail = (p.stderr or p.stdout or "").strip()[-2000:]
            return AgentResult(ok=False, error=f"claude exited {p.returncode} without a JSON envelope: {tail}")
        text = envelope.get("result") or ""
        usage = envelope.get("usage") or {}
        meta = {"num_turns": envelope.get("num_turns"), "subtype": envelope.get("subtype"),
                "permission_denials": len(envelope.get("permission_denials") or []), "session_id": envelope.get("session_id"),
                "model_usage": sorted((envelope.get("modelUsage") or {}).keys())}
        result = AgentResult(ok=not envelope.get("is_error", False), text=text, cost_usd=envelope.get("total_cost_usd"), meta=meta,
                             tokens_in=int(usage.get("input_tokens", 0)) + int(usage.get("cache_read_input_tokens", 0)) + int(usage.get("cache_creation_input_tokens", 0)),
                             tokens_out=int(usage.get("output_tokens", 0)))
        if not result.ok:
            sub = envelope.get("subtype")                          # an API error arrives as is_error with subtype "success":
            result.error = (f"{sub}: " if sub and sub != "success" else "") + (text[:500] or "claude reported an error")   # no "success: " prefix
            return result
        so = envelope.get("structured_output")
        result.json = so if isinstance(so, dict) else extract_json(text)
        return result
