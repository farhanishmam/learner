# harness/adapters/ — one agent call, any harness

The pipelines never name a model. They ask for a *tier* (`fast` / `mid` / `frontier`) and an *effort*, and the profile
`learner.toml` names resolves them for the harness you have. One agent call is one non-interactive process (or one SDK
request), and `--adapter <name>` / `LEARNER_ADAPTER=<name>` picks the profile per run.

| adapter | how an agent runs | structured output | effort | status |
|---|---|---|---|---|
| `claude` (`claude.py`) | headless `claude -p --json-schema … --effort …` | native | native | **verified** on Claude Code 2.1.251 (`harness doctor --smoke`) |
| `codex` (`command.py`) | `codex exec`, argv template in `learner.toml` | native if `--output-schema` exists, else emulated | `model_reasoning_effort` | written from the documented CLI, not exercised yet |
| `opencode` (`command.py`) | `opencode run --agent <role>`, roles from `.opencode/agent/` | emulated | none, recorded | same |
| `gemini` (`command.py`) | `gemini -p` | emulated | none, recorded | same |
| `api` (`api.py`) | Anthropic SDK + local tools from `../tools.py`, no CLI | native (a tool) | thinking budget, recorded | `uv sync --extra api`; needs `ANTHROPIC_API_KEY` |
| `mock` (`mock.py`) | canned schema-valid answers | – | – | drives the parity tests |

**Emulated** means the runtime appends the schema to the prompt, validates the reply with jsonschema, allows one repair
turn, then returns `None` for that call, exactly the contract the original Claude Code workflows had. Whatever a harness
lacks is recorded per call in `<workdir>/run/journal.jsonl` (`effort_emulated`, `structured_emulated`), never silently
dropped. A harness without web search makes the historian mark successors `unconfirmed`, which the page renders.

```bash
uv run harness doctor            # what is installed, which flags each profile really has, native vs emulated
uv run harness doctor --smoke    # one tiny real call through the configured adapter (a few cents)
```

**Adding a harness** is a `[profiles.<name>]` block in `learner.toml` with `kind = "command"` and an argv template, or
one new adapter file next to `base.py`. It is never a change to the pipelines. The design and its acceptance tests are in
[gameplan.md](../../gameplan.md).
