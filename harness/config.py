"""learner.toml — which agent harness runs the thinking half, and how the pipelines' abstract tiers map onto it.

The pipelines never name a model. They ask for a *tier* (`fast` for mechanical work such as note-taking, `mid` for
diagramming, `frontier` for everything that changes what a page says) and an *effort* (`low` / `medium` / `high`).
A profile in `learner.toml` resolves both for one harness. `""` means "leave it to the harness's default" — for the
Claude Code profile that reproduces what the frozen workflows did (a call without `model:` inherits the session's).

    [adapter]
    name = "claude"            # which [profiles.<name>] runs the agents; LEARNER_ADAPTER=... or --adapter overrides
    concurrency = 6            # concurrent agent processes (Claude Code's own runtime allowed 16)
    timeout_s = 3600           # per agent call

    [profiles.<name>]
    kind = "claude" | "command" | "api" | "mock"     # which adapter class (harness/adapters/)
    fast = "..."  mid = "..."  frontier = "..."      # model per tier ("" = the harness's default)
    effort = { low = "...", medium = "...", high = "..." }   # harness values ({} = no knob: effort is emulated/recorded)
    ...                                               # anything else is adapter-specific (see the adapter's docstring)

    [ask]                      # the chat popup on study pages (highlight a term -> ask); harness/ask.py
    tier = "mid"  effort = "low"  timeout_s = 240   # one tool-less call per question on the same adapter

    [general]                  # Learner General, the chat tutor (harness/general/, `harness general`)
    tier = "frontier"  effort = "high"              # plan, teaching, answers: one tool-less call per tutor turn
    interview_tier = "mid"  interview_effort = "high"   # the first turn (the interview questions only)
    timeout_s = 900  port = 8766  research_url = "http://127.0.0.1:8765/"
    history_chars = 16000  parallel = 2              # condensed conversation in each prompt; turns running at once
    prefetch = true  prefetch_parallel = 2           # write the next chunk / the wrap-up in the background (calls at once)
    cwd = ""                                       # where the tutor's calls run ("" = <tmp>/learner-general: outside
                                                     #   the repo, so no CLAUDE.md / AGENTS.md reaches the tutor)
    claude_args = ["--strict-mcp-config", "--disable-slash-commands"]   # appended to a `claude` profile's extra_args
    system_prompt = "replace"                        # claude: the role prompt replaces Claude Code's own ("append" = on top)

    [projects]                 # Learner Projects, the research project board (harness/projects/, `harness projects`)
    port = 8768                                      # no model calls: this app has no adapter
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = ROOT / "learner.toml"
TIERS = ("fast", "mid", "frontier")
EFFORTS = ("low", "medium", "high")

# What you get with no learner.toml at all: Claude Code with the tiering the frozen workflows used, and the mock.
BUILTIN_PROFILES: dict[str, dict] = {
    "claude": {"kind": "claude", "fast": "haiku", "mid": "sonnet", "frontier": "",
               "effort": {"low": "low", "medium": "medium", "high": "high"}},
    "mock": {"kind": "mock"},
}

# `[ask]` — the chat popup on every study page (harness/ask.py): one short, tool-less call per question on the same adapter.
ASK_DEFAULTS: dict = {"tier": "mid", "effort": "low", "timeout_s": 240, "context_chars": 3500, "unit_chars": 6000, "history_turns": 6}

# `[general]` — Learner General (harness/general/): one tool-less tutor call per turn on the same adapter. The interview
# turn only writes questions, so it gets its own (cheaper) tier; `research_url` is where the app switcher points.
GENERAL_DEFAULTS: dict = {"tier": "frontier", "effort": "high", "interview_tier": "mid", "interview_effort": "high",
                          "timeout_s": 900, "history_chars": 16000, "parallel": 2, "prefetch": True, "prefetch_parallel": 2, "port": 8766,
                          "research_url": "http://127.0.0.1:8765/", "cwd": "",
                          "claude_args": ["--strict-mcp-config", "--disable-slash-commands"], "system_prompt": "replace"}

# `[projects]` — Learner Projects (harness/projects/): a kanban board of research projects, no model calls.
PROJECTS_DEFAULTS: dict = {"port": 8768}


@dataclass(frozen=True)
class Profile:
    name: str
    kind: str
    models: dict[str, str] = field(default_factory=dict)      # tier -> model id ("" = harness default)
    effort: dict[str, str] = field(default_factory=dict)      # low/medium/high -> harness value
    options: dict = field(default_factory=dict)               # adapter-specific

    def model_for(self, tier: str | None) -> str:
        return self.models.get(tier, "") if tier else ""

    def effort_for(self, effort: str | None) -> str:
        return self.effort.get(effort, "") if effort else ""

    @property
    def has_effort_knob(self) -> bool:
        return any(self.effort.values())


@dataclass(frozen=True)
class Config:
    adapter: str
    concurrency: int
    timeout_s: int
    profiles: dict[str, Profile]
    path: Path | None
    ask: dict = field(default_factory=lambda: dict(ASK_DEFAULTS))
    general: dict = field(default_factory=lambda: dict(GENERAL_DEFAULTS))
    projects: dict = field(default_factory=lambda: dict(PROJECTS_DEFAULTS))

    def profile(self, name: str | None = None) -> Profile:
        name = name or self.adapter
        if name not in self.profiles:
            raise KeyError(f"no profile '{name}' in {self.path or 'the built-in defaults'} "
                           f"(have: {', '.join(sorted(self.profiles))})")
        return self.profiles[name]


def _profile(name: str, raw: dict) -> Profile:
    raw = dict(raw)
    kind = str(raw.pop("kind", name))
    models = {t: str(raw.pop(t, "")) for t in TIERS}
    effort = {str(k): str(v) for k, v in dict(raw.pop("effort", {})).items()}
    return Profile(name=name, kind=kind, models=models, effort=effort, options=raw)


def load(path: Path | str | None = None) -> Config:
    p = Path(path) if path else DEFAULT_PATH
    data = tomllib.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    a = data.get("adapter", {})
    merged = {**BUILTIN_PROFILES, **data.get("profiles", {})}
    profiles = {n: _profile(n, r) for n, r in merged.items()}
    ask = {**ASK_DEFAULTS, **{k: v for k, v in dict(data.get("ask", {})).items() if k in ASK_DEFAULTS}}
    general = {**GENERAL_DEFAULTS, **{k: v for k, v in dict(data.get("general", {})).items() if k in GENERAL_DEFAULTS}}
    projects = {**PROJECTS_DEFAULTS, **{k: v for k, v in dict(data.get("projects", {})).items() if k in PROJECTS_DEFAULTS}}
    return Config(adapter=os.environ.get("LEARNER_ADAPTER") or str(a.get("name", "claude")),
                  concurrency=int(a.get("concurrency", 6)), timeout_s=int(a.get("timeout_s", 3600)),
                  profiles=profiles, path=p if p.exists() else None, ask=ask, general=general, projects=projects)


def app_urls(cfg: Config | None = None, *, projects: str | None = None) -> dict[str, str]:
    """Where the three apps live, for the app switchers: {research, general, projects}. `projects` is the asking server's own
    URL when it knows it (a port picked on the command line wins over learner.toml). Never raises: a missing or broken
    learner.toml falls back to the defaults."""
    if cfg is None:
        try:
            cfg = load()
        except Exception:  # noqa: BLE001 — a switcher link must not take a page down
            cfg = None
    gen = dict(getattr(cfg, "general", None) or GENERAL_DEFAULTS)
    proj = dict(getattr(cfg, "projects", None) or PROJECTS_DEFAULTS)
    return {"research": str(gen.get("research_url") or GENERAL_DEFAULTS["research_url"]),
            "general": f"http://127.0.0.1:{gen.get('port') or GENERAL_DEFAULTS['port']}/",
            "projects": projects or f"http://127.0.0.1:{proj.get('port') or PROJECTS_DEFAULTS['port']}/"}
