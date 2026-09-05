"""Shared fixtures: synthetic chunk lists shaped like the real ingests (plan §6.4's dry-run inputs) and a mock runner."""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from harness import pipelines  # noqa: E402
from harness.adapters import make  # noqa: E402
from harness.config import load  # noqa: E402
from harness.runtime import Runtime  # noqa: E402

CFG = load(Path("/nonexistent-learner.toml"))     # built-in profiles only, independent of the repo's learner.toml

# Attention Is All You Need: 8 chunks, the last one References; sizes chosen so batch_by_chars(26000, 4) gives [4, 3] like the real ingest.
PAPER_CHUNKS = [{"id": f"0{i}", "title": t, "file": f"chunks/0{i}-{t.lower().replace(' ', '-')}.md", "pages": pg, "chars": ch, "figures": fg}
                for i, (t, pg, ch, fg) in enumerate([("Attention Is All You Need", "1-2", 2795, []), ("1 Introduction", "2-2", 1925, []),
                                                     ("2 Background", "2-3", 5000, []), ("3 Model Architecture", "3-5", 6819, ["fig-1", "fig-2"]),
                                                     ("4 Why Self-Attention", "6-7", 4000, []), ("5 Training", "7-8", 4000, []),
                                                     ("6 Results", "8-10", 5772, ["fig-3"]), ("References", "10-11", 4000, [])], start=1)]
# A chapter with 9 teachable sections + its exercises: 10 chunks of 8000 chars -> 4 noter batches (3, 3, 3, 1).
BOOK_CHUNKS = [{"id": f"{i:02d}", "title": f"2.{i} Section {i}", "file": f"chunks/{i:02d}-2-{i}.md", "pages": f"{10 + 3 * i}-{12 + 3 * i}", "chars": 8000,
                "figures": ["fig-2-1"] if i == 1 else [], "section_id": f"2.{i}"} for i in range(1, 10)] + \
              [{"id": "10", "title": "2.ex Exercises", "file": "chunks/10-2-ex.md", "pages": "40-41", "chars": 8000, "figures": [], "section_id": "2.ex"}]
PAPER_WD = "work/paper/attention-is-all-you-need"
BOOK_WD = "work/book/mathematics-for-machine-learning/chapters/ch02"


class Run:
    def __init__(self, name: str, depth: str, scenario: dict | None = None, *, graphs=False, recall=False, chunks=None, workdir=None):
        self.adapter = make("mock", CFG, scenario=scenario or {})
        wd = workdir or (PAPER_WD if name == "paper" else BOOK_WD)
        self.rt = Runtime(self.adapter, CFG, wd, progress="none", journal=False)
        self.out = pipelines.run(name, self.rt, {"workdir": wd, "depth": depth, "graphs": graphs, "recall": recall,
                                                 "chunks": chunks or (PAPER_CHUNKS if name == "paper" else BOOK_CHUNKS)})
        self.result = self.out["result"]
        self.records = [r for r in self.rt.records if r["kind"] == "agent"]

    @property
    def labels(self) -> list[str]:
        return [r["label"] for r in self.records]

    def count(self, prefix: str) -> int:
        return sum(1 for r in self.records if r["label"] == prefix or r["label"].startswith(prefix + ":") or r["label"].startswith(prefix + "#"))

    def roles(self) -> Counter:
        return Counter(r["role"] or "agent" for r in self.records)

    def prompt(self, label: str) -> str:
        return next(r.prompt for r in self.adapter.requests if r.label == label)


@pytest.fixture
def run():
    return Run
