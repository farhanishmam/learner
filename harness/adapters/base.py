"""The adapter contract.

One `agent()` call in a pipeline is one `AgentAdapter.run()`: one stateless, non-interactive invocation of whatever
runs the model — a CLI (`claude -p`, `codex exec`, `opencode run`, ...), a provider SDK, or the mock. The adapter gets
the role's system prompt, the task prompt, the JSON Schema the answer must satisfy, an abstract tier/effort, and the
role's abstract capabilities; it returns text and, when it can, already-parsed JSON. Validation, the repair turn,
retries, journaling and concurrency all live in `harness/runtime.py`, so every adapter inherits them.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Abstract capabilities a role may declare (harness/agents/*.md frontmatter). Each adapter maps them to its own tools.
#   read  = read files, list files (incl. images and PDF pages)     grep  = search file contents
#   shell = run commands (uv run python ...)                          write = create / edit files
#   web   = web search + fetch                                        fetch = fetch a URL only (no search)
CAPABILITIES = ("read", "grep", "shell", "write", "web", "fetch")


@dataclass(frozen=True)
class AgentRequest:
    prompt: str
    system: str = ""                       # the role prompt (body of harness/agents/<role>.md); "" for role-less calls
    role: str | None = None
    schema: dict | None = None             # what the answer must validate against (None = free text)
    tier: str | None = None                # fast | mid | frontier | None (= harness default)
    effort: str | None = None              # low | medium | high | None (= harness default)
    capabilities: frozenset[str] = frozenset()
    cwd: Path = Path(".")
    timeout_s: int = 3600
    label: str = ""
    cancel: Any = field(default=None, compare=False, repr=False)   # a threading.Event; set = stop this call now (Learner
                                                                    # General's Stop), honoured by run_process and the SDK loop


@dataclass
class AgentResult:
    ok: bool
    json: dict | None = None               # parsed structured output when the adapter produced it natively
    text: str = ""                         # the raw final message (the runtime parses this when json is None)
    error: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float | None = None
    meta: dict = field(default_factory=dict)


class AgentAdapter:
    """Subclass, set the class attributes, implement `available()` and `run()`."""
    name = "base"
    supports_structured_output = False     # True: the harness enforces the schema itself (Claude Code --json-schema, an SDK tool)
    supports_effort = False                # True: the harness has an effort knob the profile maps onto
    capabilities: frozenset[str] = frozenset(CAPABILITIES)   # what this harness can give an agent at all

    def __init__(self, profile, config):
        self.profile = profile
        self.config = config

    def available(self) -> tuple[bool, str]:
        """(is the harness usable from here, a one-line detail for `harness doctor`)."""
        return True, ""

    def run(self, req: AgentRequest) -> AgentResult:
        raise NotImplementedError

    def describe(self) -> dict:
        return {"adapter": self.name, "kind": self.profile.kind, "structured_output": self.supports_structured_output,
                "effort": self.supports_effort and self.profile.has_effort_knob, "capabilities": sorted(self.capabilities),
                "models": dict(self.profile.models)}


# --------------------------------------------------------------------------- shared helpers
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> dict | None:
    """Lenient parse of a model's reply: the whole text, then any ```json fence, then the outermost {...}."""
    if not text:
        return None
    candidates = [text.strip()] + [m.group(1).strip() for m in _FENCE.finditer(text)]
    for cand in candidates:
        try:
            v = json.loads(cand)
        except ValueError:
            continue
        if isinstance(v, dict):
            return v
    s, e = text.find("{"), text.rfind("}")
    if 0 <= s < e:
        try:
            v = json.loads(text[s:e + 1])
        except ValueError:
            return None
        return v if isinstance(v, dict) else None
    return None


def schema_block(schema: dict) -> str:
    """Appended to the prompt on harnesses without native structured output (gameplan §2.1)."""
    return ("\n\nOUTPUT FORMAT (binding): reply with ONE JSON object that validates against this JSON Schema — no prose "
            "before or after it, no code fence. It is validated mechanically; a missing field or a wrong type fails the "
            "whole call.\n" + json.dumps(schema, ensure_ascii=False))


class Cancelled(Exception):
    """The call's `cancel` event was set while it ran: its process was killed."""


def run_process(argv: list[str], *, input: str | None = None, cwd: str | None = None, env: dict | None = None,
                timeout: float | None = None, cancel=None) -> subprocess.CompletedProcess:
    """subprocess.run(capture_output=True, text=True) that also stops when `cancel` (a threading.Event) is set: the process
    (and its process group, so a CLI's own children go too) is killed and Cancelled is raised. Without `cancel` it is
    exactly subprocess.run, so the Research pipelines keep their behaviour (TimeoutExpired included)."""
    if cancel is None:
        return subprocess.run(argv, input=input, capture_output=True, text=True, cwd=cwd, env=env, timeout=timeout)
    if cancel.is_set():
        raise Cancelled()
    p = subprocess.Popen(argv, stdin=subprocess.PIPE if input is not None else None, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, cwd=cwd, env=env, start_new_session=True)
    done = threading.Event()

    def kill() -> None:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                p.kill()
            except OSError:
                pass

    def watch() -> None:
        while not done.is_set():
            if cancel.wait(0.1):
                kill()
                return

    w = threading.Thread(target=watch, daemon=True, name="run_process-cancel")
    w.start()
    try:
        out, err = p.communicate(input, timeout=timeout)
    except subprocess.TimeoutExpired:
        kill()
        p.communicate()
        raise
    finally:
        done.set()
    if cancel.is_set():
        raise Cancelled()
    return subprocess.CompletedProcess(argv, p.returncode, out, err)
