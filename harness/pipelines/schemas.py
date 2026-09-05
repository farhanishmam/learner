"""Per-call output schemas, loaded from harness/schema/parts/*.json (extracted verbatim from the frozen JS)."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

PARTS = Path(__file__).resolve().parent.parent / "schema" / "parts"


@lru_cache(maxsize=None)
def S(name: str) -> dict:
    return json.loads((PARTS / f"{name}.json").read_text(encoding="utf-8"))
