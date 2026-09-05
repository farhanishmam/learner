"""Helpers shared by the pipelines — transliterated from the frozen JS so the batching is identical (plan §6.5)."""
from __future__ import annotations

import json
import re
from pathlib import Path

FORMAT = "harness/prompts/content-format.md"                    # the core every agent reads
FORMAT_FIGURES = "harness/prompts/content-format-figures.md"    # block-specific rules, read only by the roles that produce the block
FORMAT_DIAGRAMS = "harness/prompts/content-format-diagrams.md"
FORMAT_GRAPH = "harness/prompts/content-format-graph.md"
FORMAT_RECALL = "harness/prompts/content-format-recall.md"
FORMAT_LINEAGE = "harness/prompts/content-format-lineage.md"
DEAD_VERIFIER = {"where": "verifier", "issue": "the verifier returned nothing; this was not verified", "severity": "warn"}
NOTE_BATCH_CHARS = 26000      # one noter reads up to this much text (bounded context, far fewer agents)
NOTE_BATCH_MAX = 4
DIAGRAM_BATCH = 4             # one diagrammer sees this many cards/sections at once
_REFS = re.compile(r"^(references|bibliography)\b", re.I)


def format_line(role: str, extra: dict[str, list[str]]) -> str:
    """The '- Read ... first' line of every base prompt: the core file, plus the block files this role needs."""
    x = extra.get(role) or []
    return f"- Read {FORMAT} first; its format rules are binding." + (f" Also read {' and '.join(x)}." if x else "")


def is_refs(c: dict) -> bool:
    return bool(_REFS.match(c.get("title") or ""))


def groups_of(arr: list, n: int) -> list[list]:
    return [arr[i:i + n] for i in range(0, len(arr), n)]


def batch_by_chars(arr: list[dict], max_chars: int, max_count: int) -> list[list[dict]]:
    out, cur, size = [], [], 0
    for x in arr:
        n = x.get("chars") or 6000
        if cur and (size + n > max_chars or len(cur) >= max_count):
            out.append(cur)
            cur, size = [], 0
        cur.append(x)
        size += n
    if cur:
        out.append(cur)
    return out


def js(obj) -> str:
    """JSON.stringify parity: compact separators, unicode kept."""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def present(**kv) -> dict:
    """An object literal whose undefined fields vanish under JSON.stringify."""
    return {k: v for k, v in kv.items() if v is not None}


def slim_note(n: dict) -> dict:
    # notes carry a lot of detail; downstream agents get the gist inline and read notes/*.json when they need more
    return present(id=n.get("chunk_id"), title=n.get("title"), pages=n.get("pages"), summary=n.get("summary"), key_points=n.get("key_points"),
                   terms=n.get("terms"), defines=[d.get("term") for d in (n.get("definitions") or [])],
                   equations=[f"{e.get('name')} (p.{e.get('page')})" for e in (n.get("equations") or [])],
                   claims=[c.get("claim") for c in (n.get("claims") or [])], figures=n.get("figures"), questions=n.get("questions_a_learner_would_ask"))


def chunk_index(chunks: list[dict]) -> str:
    return "\n".join(f"{c['id']} {c['title']} — {c['file']} (pp.{c['pages']}{', section ' + c['section_id'] if c.get('section_id') else ''})" for c in chunks)


def load_chunks(workdir: Path | str) -> list[dict]:
    p = Path(workdir) / "chunks.json"
    if not p.exists():
        return []
    return list(json.loads(p.read_text(encoding="utf-8")).get("chunks") or [])


def depth_of(args: dict) -> str:
    depth = args.get("depth") or "standard"
    if depth not in ("quick", "standard", "deep"):
        raise ValueError(f"unknown depth {depth}")
    return depth
