"""harness/schema/parts/*.json must stay identical to the inline schema constants of the frozen JS workflows."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from harness.pipelines.schemas import PARTS, S

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
MAP = {"chunks": ("paper", "CHUNKS"), "notes-batch": ("paper", "NOTES_BATCH"), "verdict": ("paper", "VERDICT"), "diagrams": ("paper", "DIAGRAMS"),
       "summary": ("paper", "SUMMARY"), "critique": ("paper", "CRITIQUE"), "paper-spine": ("paper", "SPINE"), "concept": ("paper", "CONCEPT"),
       "lineage": ("paper", "LINEAGE"), "walkthrough": ("paper", "WALKTHROUGH"), "results": ("paper", "RESULTS"), "book-spine": ("book", "SPINE"),
       "section": ("book", "SECTION"), "exercises": ("book", "EXERCISES"), "exercise": ("book", "EXERCISE"), "solution": ("book", "SOLUTION"),
       "compares": ("book", "COMPARES"), "compare": ("book", "COMPARE"), "concept-graph": ("graph", "GRAPH"), "recall-deck": ("recall", "DECK")}
EXTRACT = r"""
import { readFileSync } from 'node:fs'
const out = {}
for (const f of ['paper', 'book', 'graph', 'recall']) {
  const src = readFileSync(`.claude/workflows/${f}-pipeline.js`, 'utf8')
  const start = src.search(/\/\/ -+ schemas?( \(structured output\))?\n/)
  const end = src.indexOf('// ----------------------------------------------------------------------------- prompt', start)
  const region = src.slice(start, end)
  const names = [...region.matchAll(/^const ([A-Z_]+) =/gm)].map(m => m[1])
  out[f] = new Function(region + `\nreturn {${names.join(',')}}`)()
}
process.stdout.write(JSON.stringify(out))
"""


def test_every_part_loads_and_is_an_object_schema():
    for name in MAP:
        s = S(name)
        assert s["type"] == "object" and "required" in s, name
    assert {p.stem for p in PARTS.glob("*.json")} == set(MAP)


@pytest.mark.skipif(not NODE, reason="node is needed to re-extract the JS schema constants")
def test_parts_are_identical_to_the_js():
    p = subprocess.run([NODE, "--input-type=module", "-e", EXTRACT], capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert p.returncode == 0, p.stderr
    js = json.loads(p.stdout)
    for name, (pipeline, const) in MAP.items():
        assert S(name) == js[pipeline][const], f"{name} drifted from {pipeline}-pipeline.js {const}"
    for const in ("CHUNKS", "NOTES_BATCH", "VERDICT", "DIAGRAMS", "SUMMARY", "CRITIQUE"):
        assert js["paper"][const] == js["book"][const], const
