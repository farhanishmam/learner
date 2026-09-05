"""Deterministic assembly (`harness assemble`), `harness status`, and the fixture pages round-tripped through parts/."""
from __future__ import annotations

import json
from pathlib import Path

from harness import assemble as asm
from harness import status
from harness.check import load_validator

FIX = Path(__file__).resolve().parent.parent / "harness" / "fixtures"


def _w(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def explode_paper(tmp: Path) -> Path:
    """The fixture page written the way a run writes it: spine + one part per agent + run.json + crosscut.json."""
    page = json.loads((FIX / "paper.json").read_text(encoding="utf-8"))
    wd = tmp / "work" / "paper" / "fixture-paper"
    parts = wd / "parts"
    meta = {k: v for k, v in page["meta"].items() if k not in ("slug", "source_file")}
    _w(parts / "spine.json", {"meta": meta, "tldr": page["tldr"], "prerequisites": page.get("prerequisites", []), "big_picture": page["big_picture"],
                              "concepts": [{"id": c["id"], "name": c["name"], "one_liner": c["one_liner"], "source_anchor": c.get("source_anchor", "p.1"), "where_to_read": "chunks/01.md"} for c in page["concepts"]],
                              "key_equations": [], "prior_work_summary": "mock", "figure_placements": [{"id": f["id"], "placement": f.get("placement"), "why_it_matters": f.get("why_it_matters")} for f in page.get("figures", [])]})
    for c in page["concepts"]:
        _w(parts / f"concept-{c['id']}.json", {**c, "verification": {"ok": True, "issues": []}})     # the run-time key must not leak onto the page
    _w(parts / "lineage.json", {**page["lineage"], "unconfirmed": ["A successor nobody could confirm"]})
    _w(parts / "walkthrough.json", page["walkthrough"])
    _w(parts / "results.json", {"results": page["results"], "limitations": page.get("limitations", [])})
    _w(parts / "diagrams-1.json", {"items": [d for d in page["diagrams"] if d["placement"] != "lineage"]})
    _w(parts / "crosscut.json", {"glossary": page["glossary"], "self_check": page["self_check"], "cheat_sheet": page["cheat_sheet"],
                                 "further_reading": page.get("further_reading", []), "diagrams": [d for d in page["diagrams"] if d["placement"] == "lineage"]})
    ids = [c["id"] for c in page["concepts"]]
    _w(parts / "run.json", {"depth": "standard", "agents": 25, "missing": [],
                            "concepts": [{"id": i, "name": i, "ok": i != ids[1], "issues": [] if i != ids[1] else [{"where": "worked_example", "issue": "row 3 does not recompute", "severity": "error", "fix": "recompute"}]} for i in ids]})
    _w(wd / "meta.json", {"source_file": page["meta"]["source_file"]})
    _w(wd / "figures.json", [{k: f.get(k) for k in ("id", "kind", "label", "page", "caption", "path")} | {"number": "1", "bbox": None, "placement": None} for f in page.get("figures", [])])
    return wd


def explode_book(tmp: Path) -> Path:
    page = json.loads((FIX / "book.json").read_text(encoding="utf-8"))
    wd = tmp / "work" / "book" / "fixture-book" / "chapters" / "ch02"
    parts = wd / "parts"
    meta = {k: v for k, v in page["meta"].items() if k not in ("slug", "tag", "source_file")}
    _w(parts / "spine.json", {"meta": meta, "tldr": page.get("tldr"), "prerequisites": page.get("prerequisites", []), "overview": page["overview"],
                              "sections": [{"id": s["id"], "title": s["title"], "file": f"sections/{s['id'].replace('.', '-')}.md", "pages": "1-2", "subsections": []} for s in page["sections"]],
                              "exercises_section": {"present": False}, "figure_placements": [{"id": f["id"], "placement": f.get("placement"), "why_it_matters": f.get("why_it_matters")} for f in page.get("figures", [])]})
    for s in page["sections"]:
        _w(parts / f"section-{s['id'].replace('.', '-')}.json", {**s, "verification": {"ok": True, "issues": []}})
    _w(parts / "exercises.json", {"items": [{k: v for k, v in e.items() if k not in ("verified", "verifier_notes")} for e in page["exercises"]]})
    _w(parts / "exercise-revised-4.json", {**{k: v for k, v in page["exercises"][3].items() if k not in ("verified", "verifier_notes")}, "problem": "REVISED " + page["exercises"][3]["problem"]})
    _w(parts / "diagrams-1.json", {"items": page.get("diagrams", [])})
    _w(parts / "crosscut.json", {"summary": page["summary"], "further_reading": page.get("further_reading", [])})
    _w(parts / "run.json", {"depth": "standard", "agents": 40, "missing": [],
                            "sections": [{"id": s["id"], "title": s["title"], "ok": True, "issues": []} for s in page["sections"]],
                            "exercises": [{"id": e["id"], "difficulty": e["difficulty"], "origin": e.get("origin"), "verified": e["id"] != "4", **({"verifier_notes": "solver still disagrees"} if e["id"] == "4" else {})} for e in page["exercises"]],
                            "revised": ["4"]})
    _w(wd / "sections.json", {"chapter_title": page["meta"]["chapter_title"], "sections": [{"id": s["id"], "title": s["title"], "file": f"sections/{s['id'].replace('.', '-')}.md", "page_start": 1, "page_end": 2, "is_exercises": False} for s in page["sections"]],
                              "figures": [{k: f.get(k) for k in ("id", "kind", "label", "page", "caption", "path")} | {"placement": None} for f in page.get("figures", [])]})
    _w(wd.parent.parent / "meta.json", {"source_file": page["meta"]["source_file"]})
    return wd


def test_paper_parts_round_trip_to_a_valid_page(tmp_path: Path):
    wd = explode_paper(tmp_path)
    fixture = json.loads((FIX / "paper.json").read_text(encoding="utf-8"))
    assert asm.assemble(wd, tmp_path / "out", render_after=False)
    page = json.loads((wd / "page.json").read_text(encoding="utf-8"))
    assert not list(load_validator("paper").iter_errors(page))
    assert [c["id"] for c in page["concepts"]] == [c["id"] for c in fixture["concepts"]] and "verification" not in page["concepts"][0]
    assert page["meta"]["slug"] == "fixture-paper" and page["meta"]["source_file"] == fixture["meta"]["source_file"]
    assert page["lineage"]["before"] == fixture["lineage"]["before"] and page["verification"]["unconfirmed_history"] == ["A successor nobody could confirm"]
    assert {d["id"] for d in page["diagrams"]} == {d["id"] for d in fixture["diagrams"]}
    assert [f["placement"] for f in page["figures"]] == [f.get("placement") for f in fixture["figures"]]
    flags = page["verification"]["fidelity_issues"]
    assert len(flags) == 1 and flags[0]["where"].startswith(f"concept:{fixture['concepts'][1]['id']}") and "Fix: recompute" in flags[0]["issue"]
    assert page["verification"]["depth"] == "standard" and page["self_check"] == fixture["self_check"]


def test_missing_card_is_an_error_flag_and_old_blocks_survive(tmp_path: Path):
    wd = explode_paper(tmp_path)
    fixture = json.loads((FIX / "paper.json").read_text(encoding="utf-8"))
    gone = fixture["concepts"][-1]["id"]
    (wd / "parts" / f"concept-{gone}.json").unlink()
    _w(wd / "page.json", {"type": "paper", "recall": {"cards": [{"id": "c1", "kind": "why", "prompt": "p", "answer": "a"}]}})   # an earlier /upgrade wrote a deck
    assert asm.assemble(wd, tmp_path / "out", render_after=False)
    page = json.loads((wd / "page.json").read_text(encoding="utf-8"))
    assert gone not in {c["id"] for c in page["concepts"]}
    assert any(f["severity"] == "error" and f["where"] == f"concept:{gone}" for f in page["verification"]["fidelity_issues"])
    assert page["recall"]["cards"][0]["id"] == "c1"                      # preserved: no parts/recall.json superseded it
    assert not any(gone in (c.get("depends_on") or []) for c in page["concepts"])   # dangling depends_on pruned


def test_paper_assemble_renders_and_checks_clean(tmp_path: Path):
    wd = explode_paper(tmp_path)
    assert asm.assemble(wd, tmp_path / "out")                            # recompute -> diagrams -> render -> check, 0 errors
    report = json.loads((wd / "check.json").read_text(encoding="utf-8"))
    assert report["errors"] == 0 and (tmp_path / "out" / "paper" / "fixture-paper" / "index.html").exists()
    rc = json.loads((wd / "recompute.json").read_text(encoding="utf-8"))
    assert rc["scaled-dot-product-attention"]["ran"] and rc["scaled-dot-product-attention"]["ok"] and rc["scaled-dot-product-attention"]["unmatched"] == []


def test_book_parts_round_trip_with_revised_exercise_and_verdicts(tmp_path: Path):
    wd = explode_book(tmp_path)
    fixture = json.loads((FIX / "book.json").read_text(encoding="utf-8"))
    assert asm.assemble(wd, tmp_path / "out", render_after=False)
    page = json.loads((wd / "page.json").read_text(encoding="utf-8"))
    assert not list(load_validator("book").iter_errors(page))
    assert page["meta"]["slug"] == "fixture-book" and page["meta"]["tag"] == "ch02" and page["type"] == "book_chapter"
    assert [s["id"] for s in page["sections"]] == [s["id"] for s in fixture["sections"]]
    ex = {e["id"]: e for e in page["exercises"]}
    assert ex["4"]["problem"].startswith("REVISED ") and ex["4"]["verified"] is False and ex["4"]["verifier_notes"] == "solver still disagrees"
    assert ex["1"]["verified"] is True and "verifier_notes" not in ex["1"]
    v = page["verification"]
    assert v["coverage"] == {"expected": len(fixture["sections"]), "covered": len(fixture["sections"]), "missing": []}
    assert len(v["exercise_disagreements"]) == 1 and v["exercise_disagreements"][0]["where"] == "exercise 4"
    assert page["summary"] == fixture["summary"]


def test_status_reports_parts_and_verdict_states(tmp_path: Path):
    wd = explode_paper(tmp_path)
    ids = [c["id"] for c in json.loads((FIX / "paper.json").read_text(encoding="utf-8"))["concepts"]]
    _w(wd / "parts" / f"verify-{ids[0]}.json", {"ok": True, "issues": []})
    _w(wd / "parts" / f"verify-{ids[1]}-fidelity.json", {"ok": True, "issues": []})
    _w(wd / "parts" / f"verify-{ids[1]}-recompute.json", {"ok": False, "issues": [{"where": "x", "issue": "y", "severity": "warn"}]})
    _w(wd / "parts" / f"verify-{ids[2]}-fidelity.json", {"ok": False, "issues": []})
    _w(wd / "parts" / f"verify-{ids[2]}-recompute.json", {"ok": False, "issues": []})
    _w(wd / "parts" / f"verify-{ids[2]}-recheck.json", {"ok": True, "issues": []})
    inv = status.inventory(wd)
    assert inv["type"] == "paper" and inv["spine"] and inv["units"]["missing"] == [] and inv["blocks"]["crosscut"] and inv["blocks"]["run"]
    assert inv["units"]["verified"] == {ids[0]: True, ids[1]: None, ids[2]: True}     # single ok / split lenses undecided / recheck wins
    assert inv["journal"] is None                                                       # a Claude Code Workflow run leaves no journal
