"""`harness doctor` — which agent harnesses are installed, and whether each profile's flags exist on that version.

Nothing here is asserted from memory: every flag a profile uses is looked up in the installed CLI's own `--help`, so the
report says "verified on <version>" or "missing" per flag. `--smoke` makes one trivial structured call through the
configured adapter (a few cents on a real harness) and shows the parsed result — the cheapest end-to-end check.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import adapters
from .config import Config

CLAUDE_FLAGS = ["-p", "--output-format", "--json-schema", "--effort", "--model", "--append-system-prompt", "--tools",
                "--allowedTools", "--permission-mode", "--no-session-persistence", "--max-budget-usd"]


def _help(argv: list[str]) -> str:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=30)
        return (p.stdout or "") + (p.stderr or "")
    except Exception:  # noqa: BLE001
        return ""


def probe_profile(name: str, config: Config) -> dict:
    prof = config.profile(name)
    rep = {"profile": name, "kind": prof.kind, "installed": False, "detail": "", "flags": {}, "structured": "n/a", "effort": "n/a", "web": "n/a", "notes": []}
    try:
        ad = adapters.make(name, config)
    except Exception as e:  # noqa: BLE001
        rep["detail"] = f"cannot build adapter: {e}"
        return rep
    ok, detail = ad.available()
    rep["installed"], rep["detail"] = ok, detail
    if prof.kind == "claude":
        binary = prof.options.get("binary", "claude")
        text = _help([binary, "--help"]) if ok else ""
        rep["flags"] = {f: ("ok" if f in text else "missing") for f in CLAUDE_FLAGS} if ok else {f: "unchecked" for f in CLAUDE_FLAGS}
        rep["structured"] = "native (--json-schema)" if rep["flags"].get("--json-schema") == "ok" else "emulated"
        rep["effort"] = "native (--effort)" if rep["flags"].get("--effort") == "ok" else "emulated"
        rep["web"] = "WebSearch/WebFetch tools"
    elif prof.kind == "command":
        flags = ad.flags_used()
        rep["flags"] = {f: ("ok" if ad.flag_present(f) else "missing") for f in flags} if ok else {f: "unchecked" for f in flags}
        rep["structured"] = "native" if ad.supports_structured_output else "emulated (schema in prompt + one repair turn)"
        rep["effort"] = "native" if ad.supports_effort else "emulated (recorded per call)"
        rep["web"] = "assumed (declare capabilities = [...] without \"web\" in the profile if the CLI cannot search)" if "web" in ad.capabilities else "off"
        if not all(prof.models.values()):
            rep["notes"].append("some tiers resolve to \"\" (the CLI's default model) — set fast/mid/frontier to tier the cost")
        rep["notes"].append("flag presence is checked against `--help`; semantics are not — do a `--smoke` run before a full one")
    elif prof.kind == "api":
        rep["structured"] = "native (StructuredOutput tool)"
        rep["effort"] = "emulated (extended-thinking budget)"
        rep["web"] = "server-side web_search tool" if prof.options.get("web_search") else "off (historian marks successors unconfirmed)"
        rep["notes"].append("API key presence is reported, never its value")
    elif prof.kind == "mock":
        rep["structured"], rep["effort"], rep["web"] = "n/a", "n/a", "n/a"
    return rep


def environment() -> dict:
    env = {"uv": shutil.which("uv") is not None, "node (schema parity test)": shutil.which("node") is not None,
           "ANTHROPIC_API_KEY set": bool(os.environ.get("ANTHROPIC_API_KEY"))}
    try:
        import anthropic  # noqa: F401
        env["anthropic package"] = True
    except ImportError:
        env["anthropic package"] = False
    try:
        import playwright  # noqa: F401
        env["playwright (check --browser)"] = True
    except ImportError:
        env["playwright (check --browser)"] = False
    return env


def report(config: Config, names: list[str] | None = None) -> dict:
    names = names or sorted(config.profiles)
    return {"config": str(config.path) if config.path else "(built-in defaults; no learner.toml)", "active": config.adapter,
            "profiles": [probe_profile(n, config) for n in names], "environment": environment()}


def print_report(rep: dict) -> None:
    print(f"learner.toml: {rep['config']}   active adapter: {rep['active']}")
    for p in rep["profiles"]:
        mark = "✓" if p["installed"] else "✗"
        print(f"\n{mark} {p['profile']} ({p['kind']}){'  <- active' if p['profile'] == rep['active'] else ''}: {p['detail']}")
        if p["flags"]:
            missing = [f for f, s in p["flags"].items() if s == "missing"]
            unchecked = [f for f, s in p["flags"].items() if s == "unchecked"]
            print(f"    flags: {len(p['flags'])} used, {len(p['flags']) - len(missing) - len(unchecked)} verified"
                  + (f", MISSING: {', '.join(missing)}" if missing else "") + (", unchecked (not installed)" if unchecked else ""))
        print(f"    structured output: {p['structured']}   effort: {p['effort']}   web: {p['web']}")
        for n in p["notes"]:
            print(f"    note: {n}")
    print("\nenvironment: " + ", ".join(f"{k}={'yes' if v else 'no'}" for k, v in rep["environment"].items()))


def smoke(config: Config, name: str | None = None) -> int:
    """One trivial structured call through the real runtime + adapter."""
    from .runtime import Runtime
    name = name or config.adapter
    ad = adapters.make(name, config)
    ok, detail = ad.available()
    if not ok:
        print(f"[smoke] {name}: not available — {detail}")
        return 1
    scratch = Path(os.environ.get("TMPDIR", "/tmp")) / "learner-smoke"
    rt = Runtime(ad, config, scratch, progress="text")
    # 1. no role, no tools: does the adapter run at all and hand back a schema-valid object?
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}, "n": {"type": "integer"}, "word": {"type": "string"}}, "required": ["ok", "n", "word"]}
    prompt = "Reply with ok=true, n=2 and word=\"parity\". Do not use any tool."
    res = asyncio.run(rt.agent(prompt, schema=schema, label="smoke:bare", tier="fast", effort="low"))
    _report(name, res, rt.records[-1])
    if not res:
        return 1
    # 2. a real role with its capabilities: does the role prompt arrive, and is a pre-approved read tool usable without prompting?
    schema2 = {"type": "object", "properties": {"line": {"type": "string"}, "role": {"type": "string"}}, "required": ["line", "role"]}
    prompt2 = ("Two things. (a) Read the file pyproject.toml in the working directory with your file-reading tool and return its first "
               "non-empty line verbatim as \"line\". (b) Return the role name your system prompt gives you (the word in bold after 'You are the') as \"role\".")
    res2 = asyncio.run(rt.agent(prompt2, role="noter", schema=schema2, label="smoke:role", tier="fast", effort="low"))
    _report(name, res2, rt.records[-1])
    ok2 = bool(res2) and res2.get("line", "").strip() == "[project]" and res2.get("role", "").lower().strip("* ") == "noter"
    if res2 and not ok2:
        print(f"[smoke] role call answered but not as expected (line={res2.get('line')!r}, role={res2.get('role')!r}) — check the tool permissions in learner.toml", file=sys.stderr)
    return 0 if ok2 else 1


def _report(name: str, res, rec: dict) -> None:
    print(f"[smoke] {name} {rec['label']}: {'OK' if res else 'FAILED'} result={json.dumps(res)} structured={'emulated' if rec['structured_emulated'] else 'native'} "
          f"effort={'emulated' if rec['effort_emulated'] else 'native'} repaired={rec.get('repaired')} tokens={rec.get('tokens_in')}+{rec.get('tokens_out')} "
          f"cost={rec.get('cost_usd')} turns={(rec.get('meta') or {}).get('num_turns')} denials={(rec.get('meta') or {}).get('permission_denials')}")
    if not res:
        print(f"[smoke] error: {rec.get('error')}", file=sys.stderr)
