# Learner Harness — Portability Gameplan (v1)

**Question answered:** *Does the learner work with other harnesses (Codex, OpenCode)?* — **Not when this was written; it does
now, by construction (§9 says exactly what is verified and what is not).** The deterministic half was always portable; the
thinking half has been moved onto a Python runtime with adapters.

**Goal of this document:** make the learner run under *any* agent harness — Claude Code, Codex CLI, OpenCode,
Gemini CLI, Cursor, Aider, or no harness at all (direct API) — **without changing what a page contains and without
losing a single one of the cost optimisations in `plan.md` §6.5.** Portability is a refactor of *where the
orchestration lives*, never of *what the agents do*.

Companion to `plan.md` (product + pipeline design). This file only covers portability. Where the two disagree about
file layout, this one wins after M2.

---

## 0. Where we stand: what is portable and what is not

| Layer | Files | Portable? | Why |
|---|---|---|---|
| Ingest / slice / chunk | `harness/{ingest,slice,chunk}.py` | ✅ **Already** | Pure Python + PyMuPDF. No model, no harness. |
| Content contract | `harness/schema/*.schema.json`, `harness/prompts/content-format.md` | ✅ **Already** | JSON Schema + a Markdown spec. Any model can be told to obey it. |
| Diagrams / render / check | `harness/{diagrams,render,check}.py`, `templates/`, `assets/` | ✅ **Already** | `page.json` → HTML is deterministic; Playwright is harness-neutral. |
| Role prompts | `.claude/agents/*.md` (10 files) | ⚠️ **Mostly** | Bodies are neutral English. Frontmatter (`tools:`, `model:`) is Claude Code's. |
| Entry points | `.claude/skills/{paper,book}/SKILL.md` | ❌ | Claude Code skill spec: `allowed-tools`, `argument-hint`, `disable-model-invocation`, `$ARGUMENTS`, and a body that calls the **Workflow tool**. |
| Orchestration | `.claude/workflows/{paper,book}-pipeline.js` | ❌ **Hard lock-in** | Runs on Claude Code's private Workflow runtime: `export const meta`, globals `agent()` / `pipeline()` / `parallel()` / `phase()` / `log()` / `args` / `budget`, `agentType` resolution, `schema:`-forced structured output, per-call `model:` / `effort:`, a 16-way concurrency cap and background execution with task notifications. Nothing outside Claude Code implements this. |

So: **~2,000 lines of Python are already harness-agnostic; ~630 lines of JavaScript plus two skill files are not.**
Everything the learner is *good at* — batched noters, tiered models, blind solvers, the never-drop-a-flag verification
block, the assembler's render→check repair loop — is expressed in that JavaScript. That is the thing to move, intact.

### 0.1 The six things the Workflow runtime gives us that a port must replace

1. **Fan-out with a concurrency cap** — `pipeline()` / `parallel()`, ≤16 concurrent agents.
2. **Forced structured output** — `schema:` makes the subagent call a `StructuredOutput` tool; the runtime validates and retries.
3. **Named roles** — `agentType: 'noter'` resolves `.claude/agents/noter.md` as that call's system prompt with its own tool allowlist.
4. **Per-call model and effort** — `model: 'haiku', effort: 'low'` is the entire cost story of §6.5.
5. **Progress + resume** — phase groups in the UI, a journal, `resumeFromRunId`.
6. **A front door** — `/paper x.pdf --depth deep` typed by a human.

Each has a portable answer (§2). None requires changing an agent prompt.

---

## 1. Decisions

### 1.1 Where orchestration lives → **Python, in `harness/`, behind adapters**

The pipeline DAG moves from `.claude/workflows/*.js` into `harness/pipelines/{paper,book}.py`, executed by a small
async runner (`harness/runtime.py`) that exposes **the same four primitives the JS uses** — `agent()`, `pipeline()`,
`parallel()`, `phase()` — so the port is a transliteration, not a redesign. A per-harness **adapter** turns one
`agent(...)` call into one non-interactive invocation of whatever agent CLI is installed.

```
uv run harness run <workdir> --pipeline paper --depth standard [--adapter claude|codex|opencode|api|mock]
```

Rejected alternatives:

- **Port the workflow to each harness's own orchestration format.** Codex and OpenCode have no deterministic
  multi-agent workflow runtime at all; we would be re-implementing fan-out N times, and the batching/tiering rules
  would drift apart immediately. This is the failure mode we are refactoring *away* from.
- **One giant prompt per harness** ("here is the paper, write page.json"). Loses chunked reading, verification, blind
  solving — i.e. loses the product. Non-starter.
- **Keep Claude Code as the only real path, others "best effort."** That is the status quo with extra documentation.

### 1.2 Claude Code keeps a native front door, loses its private executor

`/paper` and `/book` stay exactly as they feel today. The skill body changes one line: instead of
`Workflow({ name: "paper-pipeline", ... })` it runs `uv run harness run <workdir> --pipeline paper --depth <d>`.
The Claude adapter then spawns each role as a headless Claude Code invocation.

**What we lose:** the `/workflows` progress tree, background task notifications, the shared `budget` global, worktree
isolation, `resumeFromRunId`. **What replaces it:** a phase/label progress log on stdout (§2.5), a
`work/.../run/journal.jsonl` that gives us resume for *every* harness, `--concurrency`, and `--budget-tokens`.
Net: we trade one harness's UI polish for running everywhere, and gain resume on all of them.

`.claude/workflows/*.js` is **kept, frozen, and used as the parity oracle** through M3 (§4), then deleted.

### 1.3 Role prompts move out of `.claude/` and become the single source of truth

`.claude/agents/*.md` → `harness/agents/*.md`, frontmatter reduced to harness-neutral fields:

```yaml
---
name: noter
description: ...                      # unchanged
capabilities: [read, search]          # abstract, not tool names
tier: fast                            # fast | mid | frontier
effort: low                           # low | medium | high
---
```

`capabilities` are abstract (`read`, `search`, `shell`, `write`, `web`) and each adapter maps them to that harness's
tool names / permission syntax (§2.3). `.claude/agents/*.md` becomes **generated output** (§1.5), so Claude Code
users see no change.

### 1.4 Model and effort become tiers, resolved per harness by a profile

§6.5's savings are "haiku for noters, sonnet for diagrammers, frontier for explainers; low/medium/high effort."
Hard-coded model ids do not travel. The pipeline says `tier: 'fast', effort: 'low'`; `learner.toml` resolves it:

```toml
[adapter]
name = "codex"

[profiles.claude]
fast = "claude-haiku-4-5-20251001"
mid  = "claude-sonnet-5"
frontier = "claude-opus-5"
effort = { low = "low", medium = "medium", high = "high" }

[profiles.codex]
fast = "gpt-5-mini"          # verify in M0 against the installed CLI
mid  = "gpt-5"
frontier = "gpt-5"
effort = { low = "low", medium = "medium", high = "high" }   # -c model_reasoning_effort=...

[profiles.opencode]
fast = "anthropic/claude-haiku-4-5-20251001"
mid  = "anthropic/claude-sonnet-5"
frontier = "anthropic/claude-opus-5"
```

A harness with **no effort knob** collapses `effort` into tier choice and records `effort_emulated: true` in the run
log — the optimisation degrades visibly instead of silently.

### 1.5 Harness-specific glue is generated, never hand-written

```
uv run harness emit [--harness claude|codex|opencode|all]
```

reads `harness/pipelines/*` + `harness/agents/*.md` and writes:

| Harness | Generated files |
|---|---|
| Claude Code | `.claude/agents/*.md` (tools + model resolved), `.claude/skills/{paper,book}/SKILL.md` |
| Codex CLI | `.codex/prompts/{paper,book}.md` (→ `/paper`, `/book`), `AGENTS.md` section |
| OpenCode | `.opencode/command/{paper,book}.md`, `.opencode/agent/*.md`, `opencode.json` fragment |
| Any | `AGENTS.md` (the cross-harness convention), `README` usage block |

Every generated file carries `<!-- generated by `harness emit` — edit harness/agents/*.md instead -->`, and
`harness check --emitted` fails CI if a generated file is stale. **One DAG, one set of role prompts, many front doors.**

### 1.6 `AGENTS.md` becomes the project instruction file; `CLAUDE.md` points at it

Codex, OpenCode and most newer harnesses read `AGENTS.md`. Move the contents of `CLAUDE.md` there verbatim and leave
`CLAUDE.md` as a one-line include (`See @AGENTS.md`). Harness-specific notes live in short appendices.

### 1.7 Ship a zero-harness path

`--adapter api` calls a provider SDK directly (Anthropic today; OpenAI/Gemini behind the same `AgentAdapter`
interface). This is the fallback that makes the claim "works with any harness" actually true, and it is the cheapest
way to run the learner in CI or a cron job. Tools available to an `api` agent are implemented once in
`harness/tools.py` (read file, glob, grep, run python, fetch URL) — ~200 lines, and they double as the reference
definition of what each `capability` means.

---

## 2. The portability problems, one by one

### 2.1 Structured output — the biggest real gap

Claude Code's `schema:` forces a tool call and validates it. Codex/OpenCode have no universal equivalent.

**Solution (in `runtime.py`, so every adapter inherits it):**
1. Adapter declares `supports_structured_output`. If true (Claude, `api`), use it natively — unchanged behaviour.
2. If false, the runner appends a compact instruction block: *"Return ONLY a JSON object matching this schema. No prose, no code fence."* + the JSON Schema (already in `harness/schema/`, plus the per-call schemas currently inlined in the JS — those move to `harness/schema/parts/*.json`).
3. Parse leniently (strip fences, take the outermost `{...}`), validate with `jsonschema`.
4. On failure, **one** repair turn: *"Your output failed validation: `<errors>`. Return corrected JSON only."*
5. Still failing → return `None`, exactly like the JS does today (`.filter(Boolean)` already handles it), and record the failure in the run log so the assembler can report it rather than invent content.

Cost: ~1–3k extra prompt tokens on non-native harnesses, and a repair turn on maybe 5% of calls. That is the price of
portability, it is bounded, and it is measured by the conformance run (§4).

### 2.2 Sub-agents

| Harness | Mechanism |
|---|---|
| Claude Code | `--agents` / generated `.claude/agents/*.md`, one headless call per role |
| Codex CLI | no subagent concept → one `codex exec` per role, role prompt passed as the developer instruction |
| OpenCode | `.opencode/agent/<role>.md` + `--agent <role>`, or same one-shot trick |
| api | role prompt = system prompt |

Since our "subagent" is already a single stateless call that returns JSON, **one process per agent call is a faithful
port everywhere.** No harness needs a subagent feature.

### 2.3 Tools and permissions

`capabilities` → concrete permissions per adapter:

| capability | Claude Code | Codex | OpenCode | api |
|---|---|---|---|---|
| `read` | `Read, Glob` | default | `read, glob` | `harness/tools.py` |
| `search` | `Grep` | default | `grep` | ” |
| `shell` | `Bash` | `--sandbox workspace-write` | `bash` | subprocess allowlist |
| `write` | `Write, Edit` | ” | `write, edit` | ” |
| `web` | `WebSearch, WebFetch` | web-search config | plugin/MCP | HTTP client |

Only `assembler` and the `plot`-testing `diagrammer` need `shell`; only `historian` needs `web`. Keep it that way —
a narrow capability set is what makes the mapping tractable.

### 2.4 Web search (the one genuine capability difference)

`historian` is the only role that needs it, and the schema **already** models absence: `source: "unconfirmed"`,
`confidence: low`, plus a top-level `unconfirmed` list rendered on the page. So:

- Adapter reports `web: true|false` (`harness doctor` probes it).
- `web: false` → historian is told: *build `before` from the paper's own reference list only; every `after` entry is
  `unconfirmed` unless you are certain.* The page then honestly shows fewer confirmed successors.
- Optional escape hatch: a `search` MCP server or an API key in `learner.toml` restores full behaviour.

This is a **degradation, not a divergence** — and it is the only one in the whole pipeline.

### 2.5 Progress, logging and resume

`runtime.py` writes `work/.../run/journal.jsonl` — one record per agent call: `{phase, label, role, tier, effort,
prompt_hash, tokens, ms, ok, result_path}`. From it we get:

- **Progress**: `[Notes 3/6] notes:04-07 (fast/low) 12.4s ✓` on stderr; `--json` for machine consumption.
- **Resume**: `harness run --resume` replays cached results for unchanged `prompt_hash`es. Better than today's
  Claude-only `resumeFromRunId`, and it makes a mid-run session limit (the exact failure noted in `plan.md` §11) recoverable.
- **Cost report**: agent count, tokens by tier — the numbers in §6.4/§6.5 become *measured*, per harness.

### 2.6 Entry points

| Harness | `/paper` equivalent |
|---|---|
| Claude Code | skill (unchanged UX) |
| Codex | `.codex/prompts/paper.md` → `/paper` |
| OpenCode | `.opencode/command/paper.md` → `/paper` |
| none | `uv run harness study paper/x.pdf --depth standard` (ingest → chunk → run → check → report, one command) |

`harness study` is the true portable entry point; every slash command is a three-line wrapper around it.
This also finally gives us the batch runner `plan.md` §M7 wanted.

---

## 3. Target layout

```
farhan_learner/
├── learner.toml                  # NEW: adapter choice, model tier map, capability overrides
├── AGENTS.md                     # NEW: was CLAUDE.md (CLAUDE.md becomes a pointer)
├── harness/
│   ├── cli.py                    # + run, study, emit, doctor
│   ├── ingest.py slice.py chunk.py diagrams.py render.py check.py   # UNCHANGED
│   ├── schema/                   # + parts/*.json (schemas currently inline in the JS)
│   ├── prompts/content-format.md # UNCHANGED (already the single source of truth)
│   ├── agents/                   # MOVED from .claude/agents, neutral frontmatter
│   │   └── noter.md reader.md explainer.md tutor.md diagrammer.md historian.md
│   │       exercise-writer.md solver.md verifier.md assembler.md
│   ├── pipelines/
│   │   ├── paper.py              # PORT of paper-pipeline.js (same DAG, same batching)
│   │   ├── book.py               # PORT of book-pipeline.js
│   │   └── prompts.py            # the prompt builders (base(), notePrompt(), …)
│   ├── runtime.py                # agent() pipeline() parallel() phase() log(); journal; concurrency
│   ├── adapters/
│   │   ├── base.py               # AgentAdapter protocol + capability flags
│   │   ├── claude.py codex.py opencode.py api.py mock.py
│   └── emit.py                   # generates .claude/, .codex/, .opencode/, AGENTS.md
├── .claude/                      # GENERATED (agents + skills); workflows/ frozen then removed
├── .codex/prompts/               # GENERATED
├── .opencode/                    # GENERATED
```

### 3.1 The adapter interface (the whole contract)

```python
class AgentAdapter(Protocol):
    name: str
    supports_structured_output: bool
    supports_effort: bool
    capabilities: set[str]                     # {"read","search","shell","write","web"}

    def available(self) -> tuple[bool, str]: ...          # for `harness doctor`

    async def run(self, *, role: str, system: str, prompt: str,
                  schema: dict | None, tier: str, effort: str,
                  capabilities: set[str], cwd: Path,
                  timeout_s: int) -> AgentResult: ...      # .json .text .tokens .ok .error
```

Roughly 120–200 lines per adapter. Adding a new harness = one file + one `learner.toml` profile + a conformance run.
That is the whole point of the exercise.

---

## 4. Proving "no functionality or optimisation was lost"

This is the acceptance test, and it is why `mock.py` exists.

1. **Call-graph parity.** `mock` returns canned schema-valid JSON with zero model calls. Run every
   `(pipeline × depth)` under it and dump the journal. Assert against the frozen JS dry-run numbers from `plan.md` §6.4:
   paper 3/25/42, book 5/40/77 agents, **and** the batch shapes — noter batches ≤26k chars / ≤4 chunks, one diagrammer
   per 4 cards, one batched compare per round, 3 votes only in `deep`, 1:1 explainer/tutor/solver/verifier preserved.
   A diff here means the port changed the pipeline. Checked in as `tests/test_parity.py`.
2. **Tier parity.** Every agent call's `(tier, effort)` must equal the JS's `(model, effort)` after profile mapping.
   Table-driven, no model calls.
3. **Golden page parity.** Run `standard` on *Attention Is All You Need* under Claude Code before and after the port.
   `page.json` will differ in wording (models are stochastic); assert on **structure**: same concept count band,
   every required section present, `harness check` = 0 errors, verification flags surfaced not dropped.
4. **Cross-harness smoke.** Same paper, `--depth quick`, under `codex`, `opencode`, `api`. Definition of pass:
   `harness check` reports 0 errors and the page renders. Differences in prose are expected and fine.
5. **Emit freshness.** `harness check --emitted` regenerates into a temp dir and diffs; CI fails on drift.

**Definition of done for this gameplan:** items 1–2 green, item 3 green, item 4 green on at least Codex *or* OpenCode
plus `api`, and `plan.md` §6.5's table reproduced from measured journals rather than a dry run.

---

## 5. Milestones

| # | Milestone | Deliverable | Exit criterion |
|---|---|---|---|
| **P0** | **Probe** | `harness doctor` — detects installed harnesses, their non-interactive invocation, JSON output, model/effort flags, web search; writes `learner.toml` defaults | A capability table for Claude/Codex/OpenCode **verified against installed versions**, not from memory |
| **P1** | **Neutral roles** | `harness/agents/*.md` + `harness/schema/parts/*.json` + `emit.py` for Claude only | `harness emit --harness claude` reproduces today's `.claude/agents/*.md` byte-for-byte (modulo the generated banner) |
| **P2** | **Runtime + mock** | `runtime.py`, `adapters/{base,mock}.py`, `pipelines/{paper,book}.py` ported | §4.1 + §4.2 parity tests green; JS still the live path |
| **P3** | **Claude adapter** | `adapters/claude.py`, `harness run`, skills switched to it | §4.3 golden page parity on the sample paper; `.claude/workflows/*.js` moved to `archive/` |
| **P4** | **Second harness** | `adapters/codex.py` **or** `adapters/opencode.py` + generated prompts/commands | §4.4 smoke pass at `quick`, then `standard` |
| **P5** | **No-harness path** | `adapters/api.py`, `harness/tools.py`, `harness study` | Full `standard` run with no agent CLI installed |
| **P6** | **Docs + CI** | `AGENTS.md`, README matrix, `--emitted` check, measured cost table | Someone with only Codex installed can go from clone → study page by following the README |

P0–P3 is the real work (the port). P4 onward is one file at a time.

---

## 6. Risks

| Risk | Mitigation |
|---|---|
| **The port silently changes the pipeline** — a batch size drifts, a verification round disappears | §4.1/§4.2 parity tests run on every commit; the frozen JS is the oracle until P3 exits |
| **Non-Claude harnesses produce invalid JSON often enough to hurt** | Two-attempt repair loop (§2.1) + `None`-tolerant call sites (already true); if a role's failure rate stays high, pin that role to `frontier` in that harness's profile — a profile change, not a code change |
| **Cost regression on non-native harnesses** (schema text in every prompt, repair turns) | Journal records tokens per call; compare against the §6.5 baseline per harness and publish the delta rather than hide it |
| **Harness CLI flags change under us** | All invocation details live in one adapter file and are re-probed by `harness doctor`; no flags hard-coded in pipelines |
| **Two front doors drift** (skill body vs `harness study`) | Skills are generated (§1.5) and are thin wrappers; CI diffs them |
| **Losing Claude Code's nice progress UI hurts daily use** | `--json` progress + a compact phase log; if it still hurts, a *generated* thin `.claude/workflows/*.js` that shells out to `harness run` per phase can come back as a P7 nicety |
| **Scope creep into re-designing the pipeline** | This document changes *no* prompt text and *no* schema. Any pipeline improvement is a separate `plan.md` change made **after** parity is proven |

---

## 7. Decision log

| # | Decision | Rationale |
|---|---|---|
| G1 | Orchestration moves to Python, not to each harness's native format | The DAG + batching + tiering is the product's IP; it must exist once |
| G2 | Same four primitives (`agent`/`pipeline`/`parallel`/`phase`) in the Python runtime | Makes the port a transliteration, so parity is checkable line by line |
| G3 | Adapters, not conditionals | Adding a harness must never touch `pipelines/` |
| G4 | Abstract tiers + a per-harness profile, never hard-coded model ids | §6.5's savings survive a model rename or a different provider |
| G5 | Harness glue is generated from one source | Ten role prompts × four harnesses hand-maintained would diverge within a week |
| G6 | Structured output emulated by prompt + validate + one repair | The only universally available mechanism; bounded cost, already-tolerated failure mode |
| G7 | Web search degrades honestly (`unconfirmed`) instead of being faked | The schema already supports it; a wrong citation is the one thing `historian.md` forbids |
| G8 | `AGENTS.md` is the instruction file; `CLAUDE.md` points at it | The cross-harness convention; keeps Claude Code working unchanged |
| G9 | Ship `--adapter api` | Without a no-harness path, "works with any harness" is untested marketing |
| G10 | Freeze, don't delete, the JS workflows until P3 exits | They are the only executable specification of the current pipeline |

---

## 8. What explicitly does **not** change

- Any prompt text in the ten role definitions (only frontmatter is rewritten).
- `harness/schema/*.schema.json` and `harness/prompts/content-format.md`.
- `ingest` / `slice` / `chunk` / `diagrams` / `render` / `check` and their output.
- The page anatomy, the design, the depth semantics, the ★/★★/★★★ exercise ladder.
- The optimisation rules of `plan.md` §6.5 — batching, tiering, slim prompts, parts-file paths — which the parity
  tests exist specifically to enforce.
- The `/paper` and `/book` user experience inside Claude Code.


---

## 9. Status (2026-09-04)

| # | Milestone | Status | Evidence |
|---|---|---|---|
| P0 | Probe | ✅ | `harness doctor`: Claude Code 2.1.251 — all 11 flags the profile uses verified in `--help`; `--json-schema` returns `structured_output`, prompt accepted on stdin, works from inside a Claude Code session (`CLAUDECODE` stripped). Codex / OpenCode / Gemini: **not installed on this machine**, so their profiles are unverified — `doctor` reports every flag as `unchecked` until they are. |
| P1 | Neutral roles | ✅ | `harness/agents/*.md` (frontmatter `capabilities:`), `harness/schema/parts/*.json` extracted verbatim from the JS (test re-extracts with Node), `harness emit` regenerates `.claude/agents/*.md` with the same tool sets (`tests/test_emit.py`). Role text unchanged. |
| P2 | Runtime + mock | ✅ | `harness/runtime.py`, `adapters/mock.py`, `pipelines/{paper,book,graph,recall}.py`. **§4.1 + §4.2 green:** paper 3 / 25 / 42, book 5 / 40 / 77 agents (the §6.4 numbers, reproduced with the real Attention-paper chunking and one blind-solver disagreement), noter batches ≤26k/≤4, one diagrammer per 4, one comparer per round, 3 votes only in `deep`, 1:1 roles intact, every call's (tier, effort) equal to the JS's (model, effort). Plus **byte-for-byte prompt parity**: every prompt builder evaluated in Node from the frozen JS vs the Python port on identical inputs (`tests/test_prompt_parity.py`). |
| P3 | Claude adapter | 🟡 code ✅, golden run ⏳ | `adapters/claude.py`; `harness doctor --smoke` runs a bare call and a role call (noter reads a file through a pre-approved tool under `dontAsk`) end to end. The **golden page parity run (§4.3, a real `standard` run of the sample paper)** has not been done — it costs a full pipeline run — so the skills still call the frozen JS and `harness run` is the documented alternative. Switching the skills is a one-line change once §4.3 is green. |
| P4 | Second harness | 🟡 config ✅, smoke ⏳ | `adapters/command.py` (argv template) + `[profiles.codex]`, `[profiles.opencode]`, `[profiles.gemini]`; `.codex/prompts/`, `.opencode/{command,agent}/` emitted. **Unverified**: the flags were written from the CLIs' documented interfaces and `doctor` gates each one against the installed `--help`; run `harness doctor --smoke --adapter codex` on a machine that has Codex before a full run. |
| P5 | No-harness path | 🟡 code ✅, run ⏳ | `adapters/api.py` (SDK tool loop, `StructuredOutput` tool, thinking-budget effort) + `harness/tools.py`; `harness study` is the one-command entry point. Needs `uv sync --extra api` + `ANTHROPIC_API_KEY`; not exercised here (no key in this environment, by design). The server-side `web_search` tool type is configurable and off by default — verify it against the current API docs before enabling. |
| P6 | Docs + CI | 🟡 | `AGENTS.md` is the instruction file (`CLAUDE.md` = pointer), README matrix, `harness emit --check` for freshness, `uv run --group dev pytest`. The measured per-harness cost table (§4 item "measured journals") awaits real runs; `run/summary.json` already produces it per run. |

**2026-09-04, later:** the frozen-oracle phase is over — the JS workflows and the Python pipelines now evolve together (the
workflow-optimisation pass landed in both: deterministic `harness assemble`, `harness recompute`, lenses + tiebreaker at `deep`,
deck / map after assembly, per-role format files, `write` for every parts-writing role; see `plan.md` §6.5 and §11). The parity
tests keep them byte-for-byte; the skills still call the JS until the golden run (P3) is done.

Deviations from §1–§3, all deliberate: role files carry no `tier:` / `effort:` (the pipeline sets them per call, exactly as the
JS did — a role-level default would have changed behaviour); the chunk-index agent is only spawned when `chunks.json` is
absent (Python reads the file itself); the note prompt cites `harness/agents/<role>.md` instead of `.claude/agents/<role>.md`;
the skills were not regenerated by `emit` (they are hand-written Claude Code UX and still call the frozen JS — see P3).
