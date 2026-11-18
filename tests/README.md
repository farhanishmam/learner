# tests/ — what the suite pins

`uv run --group dev pytest`. Nothing here calls a model: agents are the `mock` adapter, subprocesses are stand-ins, and
the two prompt-parity tests need Node (they are skipped without it).

| File | Pins |
|---|---|
| `test_parity.py` | The call graph of the Python pipelines against the frozen `.claude/workflows/*.js`: agent counts per depth, batch shapes, tiers. |
| `test_prompt_parity.py`, `js_prompts.mjs` | Every prompt builder, byte for byte, against the JS evaluated by Node on identical inputs. |
| `test_schemas.py` | `harness/schema/parts/*.json` stay identical to the inline schema constants of the JS workflows. |
| `test_runtime.py` | Structured-output emulation, the single repair turn, journaling, resume. |
| `test_assemble.py`, `test_recompute.py` | Deterministic assembly and `harness status`; the recompute check on worked examples. |
| `test_emit.py` | The generated agent files carry exactly the tools the roles declare, and `emit --check` detects drift. |
| `test_inputs.py` | Markdown / text and e-book inputs land in the same `work/` layout as a PDF. |
| `test_export.py` | The single-file export and the deck's Anki / CSV files. |
| `test_serve.py`, `test_ask.py` | The block catalogue and render-time visibility; the upload API; highlight-and-ask grounding and the HTTP round trip. |
| `test_general.py` | Learner General with the `mock` adapter: the store, the turn merge guards, the API (status codes, Host / Origin / Content-Type), stop and re-send, the scripted Bayes session end to end. |
| `test_projects.py` | Learner Projects: id and field validation, the board store (atomic writes, daily backups, corruption vs. a failed read, trash and restore, two processes on one folder), the exports (Markdown escaping, iCalendar times across DST), the HTTP guards and limits, `config.app_urls`, the `harness projects` command, the app switcher, the demo board, and the front end's pure functions in Chromium. |
| `test_batch.py` | The batch runner: one `harness study` per document, skipping pages that exist. |
| `conftest.py` | Synthetic chunk lists shaped like the real ingests, and the mock runner. |
