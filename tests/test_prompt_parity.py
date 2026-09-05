"""Byte-for-byte prompt parity: every prompt builder of the Python port vs the frozen JS, evaluated by Node on identical inputs.

The only permitted difference is the role-file path the note prompt cites (.claude/agents/<role>.md in the JS; the
neutral harness/agents/<role>.md in the port), which is normalised before comparing. Skipped when Node is not installed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import BOOK_CHUNKS, BOOK_WD, CFG, PAPER_CHUNKS, PAPER_WD
from harness.adapters import make
from harness.pipelines import book, graph, paper, recall
from harness.pipelines.common import FORMAT, is_refs

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node is needed to evaluate the frozen JS prompt builders")


class FakeRT:
    how_to_return = "through the StructuredOutput tool"          # what Claude Code's runtime provided, hence what the JS text says
    adapter = make("mock", CFG)

    @staticmethod
    def role_path(role: str) -> str:
        return f"harness/agents/{role}.md"


def js_eval(pipeline: str, globals_: dict, calls: list[dict]) -> dict[str, str]:
    p = subprocess.run([NODE, "tests/js_prompts.mjs", pipeline], input=json.dumps({"globals": globals_, "calls": calls}), capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert p.returncode == 0, p.stderr
    out = json.loads(p.stdout)
    return {k: v.replace(".claude/agents/", "harness/agents/") for k, v in out.items()}


def _diff(a: str, b: str, label: str) -> None:
    if a != b:
        import difflib
        diff = "\n".join(difflib.unified_diff(b.splitlines(), a.splitlines(), "js", "python", lineterm="", n=1))
        pytest.fail(f"{label}: prompts differ\n{diff[:4000]}")


# --------------------------------------------------------------------------- paper
@pytest.mark.parametrize("depth,graphs,recall_on", [("standard", False, False), ("deep", True, True), ("standard", True, True)])
def test_paper_prompts_match_js(depth, graphs, recall_on):
    m = make("mock", CFG)
    chunks = PAPER_CHUNKS
    refs = next(c for c in chunks if is_refs(c))
    notes = [m._note(c["id"]) for c in chunks if not is_refs(c)]
    spine = m._paper_spine()
    c = spine["concepts"][0]
    card = m._concept(c["id"])
    issues = m._verdict("x")  # noqa: F841  (exercise the method; use an explicit issue list below)
    issues = [{"where": "worked_example", "issue": "does not recompute", "severity": "error", "fix": "recompute"}]
    cards = [{**m._concept(x["id"]), "verification": {"ok": i != 1, "issues": [] if i != 1 else issues}} for i, x in enumerate(spine["concepts"])]
    gaps = [{"where": "concept-2", "gap": "skips a step", "fix": "add it"}]

    p = paper.Prompts(FakeRT(), PAPER_WD, depth, graphs, recall_on)
    p.set_notes(chunks, notes, refs)
    run_facts = {"depth": depth, "agents": 26, "missing": ["concept-9 Concept 9"],
                 "concepts": [{"id": x["id"], "name": x["name"], "ok": x["verification"]["ok"], "issues": x["verification"]["issues"]} for x in cards]}
    py = {
        "note": p.note(chunks[:4]), "reader": p.reader(), "explain": p.explain(c, spine), "verify": p.verify(card, c, "full"),
        "verify-fidelity": p.verify(card, c, "fidelity"), "verify-recompute": p.verify(card, c, "recompute"),
        "verify-tiebreak": p.verify(card, c, "tiebreak", issues), "verify-recheck": p.verify(card, c, "recheck", issues),
        "revise": p.revise(card, c, issues, spine), "diagram": p.diagram(cards[:4], 0), "diagram2": p.diagram(cards[4:], 1), "historian": p.historian(spine),
        "walkthrough": p.walkthrough(spine), "results": p.results(spine), "quick": p.quick(), "critique": p.critique(), "patch": p.patch(gaps),
        "assemble": p.assemble(run_facts), "assemble-empty": p.assemble({"depth": depth, "agents": 3, "missing": [], "concepts": []}),
    }
    g = {"depth": depth, "workdir": PAPER_WD, "FORMAT": FORMAT, "SCHEMA": paper.SCHEMA, "graphs": graphs, "recallOn": recall_on, "refsChunk": refs, "chunks": chunks, "notes": notes, "bookdir": None}
    calls = [{"label": "note", "fn": "notePrompt", "args": [chunks[:4]]}, {"label": "reader", "fn": "readerPrompt"}, {"label": "explain", "fn": "explainPrompt", "args": [c, spine]},
             {"label": "verify", "fn": "verifyPrompt", "args": [card, c, "full"]}, {"label": "verify-fidelity", "fn": "verifyPrompt", "args": [card, c, "fidelity"]},
             {"label": "verify-recompute", "fn": "verifyPrompt", "args": [card, c, "recompute"]}, {"label": "verify-tiebreak", "fn": "verifyPrompt", "args": [card, c, "tiebreak", issues]},
             {"label": "verify-recheck", "fn": "verifyPrompt", "args": [card, c, "recheck", issues]},
             {"label": "revise", "fn": "revisePrompt", "args": [card, c, issues, spine]}, {"label": "diagram", "fn": "diagramPrompt", "args": [cards[:4], 0]},
             {"label": "diagram2", "fn": "diagramPrompt", "args": [cards[4:], 1]}, {"label": "historian", "fn": "historianPrompt", "args": [spine]},
             {"label": "walkthrough", "fn": "walkthroughPrompt", "args": [spine]}, {"label": "results", "fn": "resultsPrompt", "args": [spine]},
             {"label": "quick", "fn": "quickPrompt"}, {"label": "critique", "fn": "critiquePrompt"}, {"label": "patch", "fn": "patchPrompt", "args": [gaps]},
             {"label": "assemble", "fn": "assemblePrompt", "args": [run_facts]},
             {"label": "assemble-empty", "fn": "assemblePrompt", "args": [{"depth": depth, "agents": 3, "missing": [], "concepts": []}]}]
    js = js_eval("paper", g, calls)
    assert set(js) == set(py)
    for label in py:
        _diff(py[label], js[label], f"paper/{label}")


def test_paper_historian_without_web_is_the_only_deviation():
    p = paper.Prompts(FakeRT(), PAPER_WD, "standard", False, False)
    p.set_notes(PAPER_CHUNKS, [], PAPER_CHUNKS[-1])
    p.web_note = paper.NO_WEB_NOTE
    assert "this harness has no web search" in p.historian(make("mock", CFG)._paper_spine())


# --------------------------------------------------------------------------- book
@pytest.mark.parametrize("depth,graphs,recall_on,book_ex", [("standard", False, False, False), ("deep", True, True, True)])
def test_book_prompts_match_js(depth, graphs, recall_on, book_ex):
    m = make("mock", CFG, scenario={"book_exercises": book_ex})
    chunks = BOOK_CHUNKS
    notes = [m._note(c["id"]) for c in chunks]
    spine = m._book_spine()
    s = spine["sections"][0]
    block = m._section(s["id"])
    issues = [{"where": "formal", "issue": "theorem misquoted", "severity": "error", "fix": "quote the book"}]
    blocks = [{**m._section(x["id"]), "verification": {"ok": i != 2, "issues": [] if i != 2 else issues}} for i, x in enumerate(spine["sections"])]
    exercises0 = [m._exercise(str(i + 1), i) for i in range(8)]
    e = exercises0[2]
    sol = {"final_answer": "41", "working": "mock"}
    cmp = {"exercise_id": "3", "agree": False, "who_is_right": "unclear", "notes": "solver got 41"}
    pairs = [{"exercise_id": x["id"], "problem": x["problem"], "reference_solution": x["solution"], "blind_answers": [sol]} for x in exercises0]
    revised = [{**e, "verifier_notes": "clarified", "verified": True}]
    exercises = [revised[0] if x["id"] == "3" else {**x, "verified": True, "verifier_notes": None} for x in exercises0]
    gaps = [{"where": "2.3", "gap": "no numbers", "fix": "add an example"}]

    p = book.Prompts(FakeRT(), BOOK_WD, depth, graphs, recall_on)
    p.set_notes(chunks, notes)
    run_facts = {"depth": depth, "agents": 41, "missing": ["2.9 Section 2.9"],
                 "sections": [{"id": x["id"], "title": x["title"], "ok": x["verification"]["ok"], "issues": x["verification"]["issues"]} for x in blocks],
                 "exercises": [{k: v for k, v in {"id": x["id"], "difficulty": x["difficulty"], "origin": x["origin"], "verified": x["verified"], "verifier_notes": x.get("verifier_notes")}.items() if v is not None} for x in exercises],
                 "revised": ["3"]}
    py = {
        "note": p.note(chunks[:3]), "reader": p.reader(), "tutor": p.tutor(s, spine), "check": p.check(block, s, "full"),
        "check-fidelity": p.check(block, s, "fidelity"), "check-recompute": p.check(block, s, "recompute"),
        "check-tiebreak": p.check(block, s, "tiebreak", issues), "check-recheck": p.check(block, s, "recheck", issues),
        "revise": p.revise(block, s, issues, spine), "diagram": p.diagram(blocks[:4], 0), "exercises": p.exercises(spine, blocks), "solve": p.solve(e, 0, 1),
        "solve3": p.solve(e, 2, 3), "compare": p.compare(pairs, "1"), "compare-tb": p.compare(pairs[:1], "1-tiebreak"), "revise-ex": p.revise_exercise(e, sol, cmp),
        "quick": p.quick(), "critique": p.critique(), "patch": p.patch(gaps), "assemble": p.assemble(run_facts),
    }
    g = {"depth": depth, "workdir": BOOK_WD, "FORMAT": FORMAT, "SCHEMA": book.SCHEMA, "graphs": graphs, "recallOn": recall_on, "refsChunk": None, "chunks": chunks, "notes": notes,
         "bookdir": "work/book/mathematics-for-machine-learning"}
    calls = [{"label": "note", "fn": "notePrompt", "args": [chunks[:3]]}, {"label": "reader", "fn": "readerPrompt"}, {"label": "tutor", "fn": "tutorPrompt", "args": [s, spine]},
             {"label": "check", "fn": "checkPrompt", "args": [block, s, "full"]}, {"label": "check-fidelity", "fn": "checkPrompt", "args": [block, s, "fidelity"]},
             {"label": "check-recompute", "fn": "checkPrompt", "args": [block, s, "recompute"]}, {"label": "check-tiebreak", "fn": "checkPrompt", "args": [block, s, "tiebreak", issues]},
             {"label": "check-recheck", "fn": "checkPrompt", "args": [block, s, "recheck", issues]},
             {"label": "revise", "fn": "revisePrompt", "args": [block, s, issues, spine]}, {"label": "diagram", "fn": "diagramPrompt", "args": [blocks[:4], 0]},
             {"label": "exercises", "fn": "exercisesPrompt", "args": [spine, blocks]}, {"label": "solve", "fn": "solvePrompt", "args": [e, 0, 1]},
             {"label": "solve3", "fn": "solvePrompt", "args": [e, 2, 3]}, {"label": "compare", "fn": "comparePrompt", "args": [pairs, "1"]},
             {"label": "compare-tb", "fn": "comparePrompt", "args": [pairs[:1], "1-tiebreak"]},
             {"label": "revise-ex", "fn": "reviseExercisePrompt", "args": [e, sol, cmp]}, {"label": "quick", "fn": "quickPrompt"}, {"label": "critique", "fn": "critiquePrompt"},
             {"label": "patch", "fn": "patchPrompt", "args": [gaps]},
             {"label": "assemble", "fn": "assemblePrompt", "args": [run_facts]}]
    js = js_eval("book", g, calls)
    assert set(js) == set(py)
    for label in py:
        _diff(py[label], js[label], f"book/{label}")


# --------------------------------------------------------------------------- graph / recall
@pytest.mark.parametrize("mod,pipeline", [(graph, "graph"), (recall, "recall")])
@pytest.mark.parametrize("workdir,index", [(PAPER_WD, None), (BOOK_WD, None),
                                           (PAPER_WD, {"type": "paper", "title": "T", "items": [{"ref": "concept:a", "name": "A"}]}),
                                           (BOOK_WD, {"type": "book_chapter", "title": "T", "items": [{"ref": "section:2.1", "name": "2.1 A"}]})])
def test_one_agent_pipelines_match_js(mod, pipeline, workdir, index):
    py, _ = mod.build_prompt(FakeRT(), workdir, index)
    js = js_eval(pipeline, {"workdir": workdir, "index": index, "FORMAT": FORMAT}, [{"label": "prompt", "fn": "prompt"}])["prompt"]
    _diff(py, js, f"{pipeline}/{workdir}")
