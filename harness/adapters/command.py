"""Command adapter: any agent CLI with a non-interactive mode, described by an argv template in learner.toml.

This is how Codex CLI, OpenCode, Gemini CLI (and whatever comes next) plug in without new Python: one profile each.
The pipelines are unchanged; the profile says how to spell "run this prompt as this role with this model and give me
the final message back".

    [profiles.codex]
    kind = "command"
    binary = "codex"
    argv = ["exec", "--skip-git-repo-check", "{model_args}", "{effort_args}", "{schema_args}", "-o", "{out_file}"]
    stdin = true                       # the prompt goes in on stdin; otherwise put "{prompt}" (or "{prompt_file}") in argv
    model_args  = ["-m", "{model}"]                            # spliced in only when the tier resolves to a model
    effort_args = ["-c", "model_reasoning_effort={effort}"]    # spliced in only when the profile maps the effort
    schema_args = ["--output-schema", "{schema_file}"]         # native structured output, if the CLI has it
    structured  = "auto"               # native | emulate | auto (auto: native iff schema_args[0] appears in `--help`)
    system_prompt = "prepend"          # prepend: role prompt + "---" + task prompt in one message
                                       # args:    use system_args, e.g. ["--system-prompt-file", "{system_file}"]
                                       # agent:   use agent_args, e.g. ["--agent", "{role}"] (an emitted per-role agent file)
    output = "file"                    # file: read {out_file} after the run; stdout: the whole stdout is the reply
    help_args = ["exec", "--help"]     # what `harness doctor` greps to confirm each flag exists on the installed version
    version_args = ["--version"]

Placeholders: {prompt} {prompt_file} {system} {system_file} {schema_file} {out_file} {model} {effort} {role} {cwd}.
Anything the CLI cannot do is *emulated by the runtime* (schema appended to the prompt, one repair turn) and
recorded in the run journal — never silently dropped.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

from .base import AgentAdapter, AgentRequest, AgentResult, Cancelled, extract_json, run_process

SPLICE = ("model_args", "effort_args", "schema_args", "agent_args", "system_args")


class CommandAdapter(AgentAdapter):
    def __init__(self, profile, config):
        super().__init__(profile, config)
        self.name = profile.name
        o = profile.options
        self.binary = str(o.get("binary", profile.name))
        mode = str(o.get("structured", "auto"))
        schema_args = list(o.get("schema_args", []))
        if mode == "native":
            self.supports_structured_output = bool(schema_args)
        elif mode == "emulate" or not schema_args:
            self.supports_structured_output = False
        else:  # auto: only if the installed CLI's help mentions the flag
            self.supports_structured_output = self.flag_present(schema_args[0])
        self.supports_effort = bool(o.get("effort_args")) and profile.has_effort_knob
        caps = o.get("capabilities")
        if caps:
            self.capabilities = frozenset(caps)

    # ------------------------------------------------------------------ probing (shared with `harness doctor`)
    def help_text(self) -> str:
        return _help(self.binary, tuple(self.profile.options.get("help_args", ["--help"])))

    def flag_present(self, flag: str) -> bool:
        return flag in self.help_text()

    def flags_used(self) -> list[str]:
        o = self.profile.options
        toks = list(o.get("argv", []))
        for k in SPLICE:
            toks += list(o.get(k, []))
        return sorted({t.split("=")[0] for t in toks if t.startswith("-") and not t.startswith("{")})

    def available(self):
        if not shutil.which(self.binary):
            return False, f"`{self.binary}` not on PATH"
        try:
            v = subprocess.run([self.binary, *self.profile.options.get("version_args", ["--version"])], capture_output=True, text=True, timeout=30)
            return True, (v.stdout or v.stderr).strip().splitlines()[0] if (v.stdout or v.stderr).strip() else "installed"
        except Exception as e:  # noqa: BLE001
            return True, f"installed (version probe failed: {e})"

    # ------------------------------------------------------------------ one call
    def run(self, req: AgentRequest) -> AgentResult:
        o = self.profile.options
        tmp = Path(tempfile.mkdtemp(prefix="learner-agent-"))
        try:
            mode = str(o.get("system_prompt", "prepend"))
            prompt = req.prompt
            if req.system and (mode == "prepend" or (mode == "agent" and not req.role)):
                prompt = f"{req.system}\n\n---\n\n{prompt}"
            files = {"prompt_file": tmp / "prompt.md", "system_file": tmp / "system.md", "schema_file": tmp / "schema.json"}
            files["prompt_file"].write_text(prompt, encoding="utf-8")
            files["system_file"].write_text(req.system or "", encoding="utf-8")
            if req.schema is not None:
                import json
                files["schema_file"].write_text(json.dumps(req.schema, ensure_ascii=False), encoding="utf-8")
            out_file = tmp / "last-message.md"
            values = {"prompt": prompt, "system": req.system or "", "model": self.profile.model_for(req.tier),
                      "effort": self.profile.effort_for(req.effort) if self.supports_effort else "", "role": req.role or "",
                      "cwd": str(req.cwd), "out_file": str(out_file), **{k: str(v) for k, v in files.items()}}
            use = {"model_args": bool(values["model"]), "effort_args": bool(values["effort"]),
                   "schema_args": self.supports_structured_output and req.schema is not None,
                   "agent_args": mode == "agent" and bool(req.role), "system_args": mode == "args" and bool(req.system)}
            argv = [self.binary]
            for tok in o.get("argv", []):
                key = tok.strip("{}")
                if key in SPLICE:
                    if use[key]:
                        argv += [_fill(t, values) for t in o.get(key, [])]
                else:
                    argv.append(_fill(tok, values))
            env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE",)}
            try:
                p = run_process(argv, input=prompt if o.get("stdin") else None, cwd=str(req.cwd), env=env, timeout=req.timeout_s,
                                cancel=req.cancel)
            except subprocess.TimeoutExpired:
                return AgentResult(ok=False, error=f"timeout after {req.timeout_s}s")
            except Cancelled:
                return AgentResult(ok=False, error="cancelled")
            text = out_file.read_text(encoding="utf-8") if (o.get("output", "file") == "file" and out_file.exists()) else p.stdout
            if p.returncode != 0 and not text.strip():
                return AgentResult(ok=False, error=f"{self.binary} exited {p.returncode}: {(p.stderr or '').strip()[-2000:]}")
            return AgentResult(ok=True, text=text, json=extract_json(text) if req.schema is not None else None,
                               meta={"returncode": p.returncode, "stderr_tail": (p.stderr or "").strip()[-500:]})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def _fill(tok: str, values: dict) -> str:
    for k, v in values.items():
        tok = tok.replace("{" + k + "}", v)
    return tok


@lru_cache(maxsize=None)
def _help(binary: str, help_args: tuple[str, ...]) -> str:
    if not shutil.which(binary):
        return ""
    try:
        p = subprocess.run([binary, *help_args], capture_output=True, text=True, timeout=30)
        return (p.stdout or "") + (p.stderr or "")
    except Exception:  # noqa: BLE001
        return ""
