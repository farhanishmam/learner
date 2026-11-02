"""The portable workflow runtime: the four primitives the pipelines use, on top of any adapter.

    agent(prompt, role=, schema=, label=, phase=, tier=, effort=)   one model call -> validated dict, or None
    pipeline(items, *stages)   each item flows through the stages as soon as its previous stage is done (no barrier)
    parallel(thunks)           run all, keep order
    phase(name) / log(msg)     progress

These are the same primitives Claude Code's Workflow tool gave `.claude/workflows/*.js`, so `harness/pipelines/*.py`
is a transliteration of those files and the parity tests can compare the two call graphs line by line.

What the runtime adds on every harness (gameplan §2):
- structured output: if the adapter cannot enforce a schema natively, the schema is appended to the prompt; every
  answer (native or not) is validated with jsonschema; one repair turn on failure; then None — the same contract the
  JS had (`.filter(Boolean)` call sites already tolerate a missing result).
- a journal (`<workdir>/run/journal.jsonl`) and cached results (`run/results/<hash>.json`) -> `--resume` replays every
  call whose (role, prompt, schema, tier, effort) is unchanged, and a per-run cost table by role and tier.
- a concurrency cap (semaphore) and a per-call timeout.
- honesty flags: `effort_emulated` / `structured_emulated` are recorded per call when the harness lacks the knob.
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import re
import sys
import time
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

import jsonschema

from .adapters.base import AgentAdapter, AgentRequest, AgentResult, extract_json, schema_block
from .config import ROOT, Config

ROLES_DIR = ROOT / "harness" / "agents"


class Runtime:
    def __init__(self, adapter: AgentAdapter, config: Config, workdir: Path | str, *, concurrency: int | None = None,
                 resume: bool = False, progress: str = "text", cwd: Path = ROOT, roles_dir: Path = ROLES_DIR, journal: bool = True):
        self.adapter, self.config = adapter, config
        self.workdir = Path(workdir)
        self.cwd, self.roles_dir = Path(cwd), Path(roles_dir)
        self.resume, self.progress = resume, progress
        self.sem = asyncio.Semaphore(concurrency or config.concurrency)
        self.current_phase: str | None = None
        self.records: list[dict] = []
        self.parent: "Runtime | None" = None
        self.started = time.time()
        self.rundir = self.workdir / "run"
        self.journal_on = journal
        self._roles: dict[str, tuple[dict, str]] = {}
        if journal:
            (self.rundir / "results").mkdir(parents=True, exist_ok=True)
            self._journal({"kind": "run_start", "adapter": adapter.describe(), "resume": resume, "concurrency": concurrency or config.concurrency})

    # ------------------------------------------------------------------ roles
    def role_path(self, role: str) -> str:
        return str((self.roles_dir / f"{role}.md").relative_to(self.cwd)) if self.roles_dir.is_relative_to(self.cwd) else str(self.roles_dir / f"{role}.md")

    def role(self, name: str) -> tuple[dict, str]:
        if name not in self._roles:
            p = self.roles_dir / f"{name}.md"
            if not p.exists():
                raise FileNotFoundError(f"no role prompt {p} (roles live in harness/agents/)")
            self._roles[name] = parse_role(p.read_text(encoding="utf-8"))
        return self._roles[name]

    @property
    def how_to_return(self) -> str:
        """Fills the '- Return your result ...' line of every prompt so it stays true on every harness."""
        phrase = getattr(self.adapter, "structured_phrase", None)
        if self.adapter.supports_structured_output and phrase:
            return phrase
        return "as ONE JSON object that matches the schema you were given (no prose around it, no code fence)"

    # ------------------------------------------------------------------ primitives
    def phase(self, name: str) -> None:
        self.current_phase = name
        self._emit(f"── {name} ──" + (" (sub-workflow)" if self.parent else ""))
        self._journal({"kind": "phase", "phase": name})

    def log(self, msg: str) -> None:
        self._emit(f"   {msg}")
        self._journal({"kind": "log", "phase": self.current_phase, "msg": msg})

    @property
    def calls(self) -> int:
        return sum(1 for r in self.records if r["kind"] == "agent")

    async def agent(self, prompt: str, *, role: str | None = None, schema: dict | None = None, label: str = "",
                    phase: str | None = None, tier: str | None = None, effort: str | None = None, cancel=None) -> dict | None:
        phase = phase or self.current_phase
        system, caps = "", frozenset()
        if role:
            meta, system = self.role(role)
            caps = frozenset(meta.get("capabilities", []))
        req = AgentRequest(prompt=prompt, system=system, role=role, schema=schema, tier=tier, effort=effort, capabilities=caps,
                           cwd=self.cwd, timeout_s=self.config.timeout_s, label=label or role or "agent", cancel=cancel)
        key = _hash(role, prompt, schema, tier, effort)
        rec = {"kind": "agent", "phase": phase, "label": req.label, "role": role, "tier": tier, "effort": effort,
               "model": self.adapter.profile.model_for(tier) or "(default)",
               "effort_emulated": bool(effort) and not (self.adapter.supports_effort and self.adapter.profile.has_effort_knob),
               "structured_emulated": schema is not None and not self.adapter.supports_structured_output,
               "prompt_hash": key, "prompt_chars": len(prompt), "capabilities": sorted(caps)}
        cached = self.rundir / "results" / f"{key}.json"
        if self.resume and self.journal_on and cached.exists():
            obj = json.loads(cached.read_text(encoding="utf-8"))["result"]
            self._record({**rec, "ok": True, "cached": True, "ms": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0})
            return obj
        t0 = time.time()
        async with self.sem:
            result, repaired = await asyncio.to_thread(self._call, req)
        ms = int((time.time() - t0) * 1000)
        ok = result.ok and (schema is None or result.json is not None)
        self._record({**rec, "ok": ok, "cached": False, "repaired": repaired, "ms": ms, "tokens_in": result.tokens_in, "tokens_out": result.tokens_out,
                      "cost_usd": result.cost_usd, "error": None if ok else (result.error or "no valid result"), "meta": result.meta})
        if not ok:
            return None
        if self.journal_on:
            cached.write_text(json.dumps({"label": req.label, "role": role, "result": result.json if schema is not None else result.text}, ensure_ascii=False), encoding="utf-8")
        return result.json if schema is not None else {"text": result.text}

    async def pipeline(self, items, *stages) -> list:
        async def one(i, item):
            x = item
            for stage in stages:
                x = await _maybe_await(stage(x, item, i))
            return x
        return list(await asyncio.gather(*(one(i, it) for i, it in enumerate(items))))

    async def parallel(self, thunks) -> list:
        return list(await asyncio.gather(*(_maybe_await(t()) for t in thunks)))

    async def workflow(self, name: str, args: dict):
        """Run a sub-pipeline in-process. It shares the adapter, the semaphore and the journal, but has its own phase."""
        import copy
        from . import pipelines
        child = copy.copy(self)
        child.parent, child.current_phase = self, None
        return await pipelines.run_async(name, child, args)

    # ------------------------------------------------------------------ the call itself (worker thread)
    def _call(self, req: AgentRequest) -> tuple[AgentResult, bool]:
        native = self.adapter.supports_structured_output
        prompt = req.prompt if (req.schema is None or native) else req.prompt + schema_block(req.schema)
        r = self.adapter.run(replace(req, prompt=prompt))
        if req.schema is None or not r.ok:
            return r, False
        obj = r.json if r.json is not None else extract_json(r.text)
        errs = validate(req.schema, obj)
        if not errs:
            r.json = obj
            return r, False
        previous = json.dumps(obj, ensure_ascii=False) if obj is not None else r.text
        repair = (prompt + "\n\nYour previous reply failed validation:\n- " + "\n- ".join(errs[:12])
                  + "\n\nPrevious reply (truncated):\n" + previous[:6000] + "\n\nReturn the corrected JSON only.")
        r2 = self.adapter.run(replace(req, prompt=repair))
        r2.tokens_in += r.tokens_in
        r2.tokens_out += r.tokens_out
        if r2.cost_usd is not None or r.cost_usd is not None:
            r2.cost_usd = (r2.cost_usd or 0) + (r.cost_usd or 0)
        if r2.ok:
            obj2 = r2.json if r2.json is not None else extract_json(r2.text)
            errs2 = validate(req.schema, obj2)
            if not errs2:
                r2.json = obj2
                return r2, True
            r2.ok, r2.json, r2.error = False, None, "invalid after one repair turn: " + "; ".join(errs2[:3])
        return r2, True

    # ------------------------------------------------------------------ journal / progress / summary
    def _record(self, rec: dict) -> None:
        self.records.append(rec)
        self._journal(rec)
        if self.progress == "none":
            return
        if self.progress == "json":
            print(json.dumps({k: v for k, v in rec.items() if k != "meta"}, ensure_ascii=False), file=sys.stderr, flush=True)
            return
        mark = "cached" if rec.get("cached") else ("✓" if rec["ok"] else "✗")
        tok = (rec.get("tokens_in", 0) or 0) + (rec.get("tokens_out", 0) or 0)
        extra = f" {tok / 1000:.1f}k tok" if tok else ""
        extra += f" ${rec['cost_usd']:.2f}" if rec.get("cost_usd") else ""
        extra += " (repaired)" if rec.get("repaired") else ""
        extra += f" — {rec['error']}" if not rec["ok"] and rec.get("error") else ""
        self._emit(f"[{rec.get('phase') or '-'}] {rec['label']} ({rec.get('role') or 'agent'} {rec.get('tier') or 'default'}/{rec.get('effort') or 'default'}) {rec['ms'] / 1000:.1f}s {mark}{extra}")

    def _emit(self, line: str) -> None:
        if self.progress == "text":
            print(line, file=sys.stderr, flush=True)

    def _journal(self, rec: dict) -> None:
        if not self.journal_on:
            return
        with (self.rundir / "journal.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": round(time.time(), 3), **rec}, ensure_ascii=False, default=str) + "\n")

    def summary(self) -> dict:
        agents = [r for r in self.records if r["kind"] == "agent"]
        by_role, by_tier = Counter(), Counter()
        tokens = defaultdict(lambda: {"in": 0, "out": 0})
        for r in agents:
            by_role[r.get("role") or "agent"] += 1
            key = f"{r.get('tier') or 'default'}/{r.get('effort') or 'default'}"
            by_tier[key] += 1
            tokens[key]["in"] += r.get("tokens_in") or 0
            tokens[key]["out"] += r.get("tokens_out") or 0
        cost = sum(r.get("cost_usd") or 0 for r in agents)
        return {"adapter": self.adapter.name, "agents": len(agents), "failed": [r["label"] for r in agents if not r["ok"]],
                "repaired": sum(1 for r in agents if r.get("repaired")), "cached": sum(1 for r in agents if r.get("cached")),
                "effort_emulated": sum(1 for r in agents if r.get("effort_emulated")), "structured_emulated": sum(1 for r in agents if r.get("structured_emulated")),
                "by_role": dict(by_role), "by_tier_effort": dict(by_tier), "tokens": dict(tokens), "cost_usd": round(cost, 4) if cost else None,
                "seconds": round(time.time() - self.started, 1)}

    def finish(self, result) -> dict:
        s = self.summary()
        out = {"result": result, "run": s}
        if self.journal_on:
            (self.rundir / "summary.json").write_text(json.dumps(out, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
            self._journal({"kind": "run_end", **s})
        return out


# --------------------------------------------------------------------------- helpers
async def _maybe_await(x):
    return await x if inspect.isawaitable(x) else x


def _hash(role, prompt, schema, tier, effort) -> str:
    h = hashlib.sha256()
    h.update(json.dumps([role, prompt, schema, tier, effort], ensure_ascii=False, sort_keys=True).encode("utf-8"))
    return h.hexdigest()[:24]


def validate(schema: dict, obj) -> list[str]:
    if obj is None:
        return ["no JSON object found in the reply"]
    v = jsonschema.Draft202012Validator(schema)
    errs = sorted(v.iter_errors(obj), key=lambda e: list(e.absolute_path))
    return [("/".join(str(p) for p in e.absolute_path) or "$") + ": " + e.message[:200] for e in errs]


_LIST = re.compile(r"^\[(.*)\]$")


def parse_role(text: str) -> tuple[dict, str]:
    """Frontmatter (name, description, capabilities: [a, b]) + body. No YAML dependency: the keys are flat scalars/lists."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    fm, body = text[3:end].strip("\n"), text[end + 4:].lstrip("\n")
    meta: dict = {}
    for line in fm.splitlines():
        if ":" not in line or line.lstrip().startswith("#"):
            continue
        k, v = line.split(":", 1)
        v = v.strip()
        m = _LIST.match(v)
        meta[k.strip()] = [x.strip() for x in m.group(1).split(",") if x.strip()] if m else v
    return meta, body
