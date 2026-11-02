"""Mock adapter: schema-valid canned answers, zero model calls.

This is how the port is proven (gameplan §4): run every pipeline × depth under it and assert the call graph — agent
counts, batch shapes, tiers, efforts, the revise / recheck / disagreement loops — against the frozen JS workflows.
The `scenario` dict steers the shape of the run (how many concepts the reader "finds", which verifiers fail once,
which exercise a blind solver disagrees with) so both the happy path and the repair paths are exercised.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict

from .base import AgentAdapter, AgentRequest, AgentResult

DEFAULT_SCENARIO: dict = {
    "concepts": 8,            # paper spine: how many concepts the mock reader returns
    "sections": 9,            # book spine: how many teachable sections
    "exercises": 8,           # exercise-writer: how many exercises
    "book_exercises": False,  # spine.exercises_section.present
    "verify_fail_first": [],  # card / section ids whose FIRST verdict is ok=false (the recheck passes)
    "disagree_first": [],     # exercise ids the blind-solver comparison rejects in the FIRST round only
    "gaps": 0,                # completeness critic: how many gaps (deep mode) -> triggers the patch round when > 0
    "diagrams_per_group": 1,  # diagrams a diagrammer returns per batch
    "fail_labels": [],        # labels that return nothing (the runtime sees ok=false -> None, like an agent that died)
    "invalid_first": [],      # labels whose FIRST reply is not valid JSON (exercises the runtime's repair turn)
    "invalid_always": [],     # labels that never return valid JSON (the runtime gives up after one repair -> None)
    "chunks": [],             # what the chunk-index fallback call returns
}


class MockAdapter(AgentAdapter):
    name = "mock"
    supports_structured_output = True
    supports_effort = True
    structured_phrase = "through the StructuredOutput tool"

    def __init__(self, profile, config, scenario: dict | None = None):
        super().__init__(profile, config)
        self.scenario = {**DEFAULT_SCENARIO, **(profile.options.get("scenario") or {}), **(scenario or {})}
        self.supports_structured_output = bool(profile.options.get("structured", True))
        self.seen: dict[str, int] = defaultdict(int)          # label -> times called
        self.verify_rounds: dict[str, int] = defaultdict(int)  # card/section id -> verdicts issued
        self.compare_rounds: dict[str, int] = defaultdict(int)  # exercise id -> comparisons issued
        self.requests: list[AgentRequest] = []

    def available(self):
        return True, "no model calls"

    # ------------------------------------------------------------------ entry
    def run(self, req: AgentRequest) -> AgentResult:
        self.requests.append(req)
        self.seen[req.label] += 1
        if req.role == "general-tutor":                     # Learner General: the scripted Bayes session (harness/general/mocktutor.py)
            from ..general.mocktutor import respond
            return respond(self, req)
        if req.label in set(self.scenario["fail_labels"]):
            return AgentResult(ok=False, error="mock: configured failure")
        if req.schema is None:
            return AgentResult(ok=True, text="ok")
        obj = self.instance(req)
        if req.label in set(self.scenario["invalid_always"]) or (req.label in set(self.scenario["invalid_first"]) and self.seen[req.label] == 1):
            return AgentResult(ok=True, text='Sure! Here is the result:\n```json\n{"broken": true\n```')
        text = json.dumps(obj, ensure_ascii=False)
        return AgentResult(ok=True, json=obj if self.supports_structured_output else None, text=text, tokens_in=len(req.prompt) // 4, tokens_out=len(text) // 4)

    # ------------------------------------------------------------------ what to answer, by schema shape
    def instance(self, req: AgentRequest) -> dict:
        sc, schema, prompt = self.scenario, req.schema, req.prompt
        req_keys = set(schema.get("required", []))
        props = schema.get("properties", {})
        item_req = set(((props.get("items") or {}).get("items") or {}).get("required", []))

        if req_keys == {"chunks"}:
            return {"chunks": list(sc["chunks"])}
        if req_keys == {"notes"}:
            ids = re.findall(r"\(chunk (\S+): \"", prompt) or ["01"]
            return {"notes": [self._note(i) for i in ids]}
        if {"concepts", "prior_work_summary"} <= req_keys:
            return self._paper_spine()
        if {"overview", "sections"} <= req_keys:
            return self._book_spine()
        if "intuition" in req_keys:
            return self._concept(_id_after(prompt, ("Your concept: ", "Card: ")) or "concept-1")
        if "core_idea" in req_keys:
            return self._section(_id_after(prompt, ("Your section: ", "Block: ")) or "2.1")
        if req_keys == {"ok", "issues"}:
            return self._verdict(_id_after(prompt, ("Card to check: ", "Section block: ")) or "?")
        if req_keys == {"items"} and "caption" in item_req:
            return self._diagrams(prompt)
        if req_keys == {"items"} and "difficulty" in item_req:
            return {"items": [self._exercise(str(i + 1), i) for i in range(int(sc["exercises"]))]}
        if "difficulty" in req_keys:
            eid = _id_after(prompt, ("Exercise: ",)) or "1"
            e = self._exercise(eid, int(eid) - 1 if eid.isdigit() else 0)
            e["verifier_notes"] = "mock: problem statement clarified"
            return e
        if req_keys == {"final_answer", "working"}:
            return {"final_answer": "42", "working": "mock working"}
        if req_keys == {"verdicts"}:
            return self._compares(prompt)
        if req_keys == {"before", "after", "unconfirmed"}:
            e = {"title": "Prior work", "relation": "introduced the mechanism", "confidence": "high", "source": "ref [1]", "year": "2015", "what_it_did": "mock"}
            return {"before": [e], "after": [{**e, "title": "Later work", "source": "unconfirmed", "confidence": "low"}], "unconfirmed": ["Later work"]}
        if req_keys == {"setup", "steps"}:
            return {"setup": "a 2x2 toy instance", "steps": [{"title": "Step 1", "body": "mock"}, {"title": "Step 2", "body": "mock"}]}
        if req_keys == {"results", "limitations"}:
            return {"results": [{"claim": "mock claim", "evidence": "Table 1"}], "limitations": [{"issue": "mock limitation"}]}
        if "page_json" in req_keys:
            return {"page_json": "page.json", "html": "index.html", "errors": 0, "warnings": 0, "open_flags": [], "notes": "mock"}
        if req_keys == {"gaps"}:
            return {"gaps": [{"where": f"gap {i + 1}", "gap": "mock gap", "fix": "mock fix"} for i in range(int(sc["gaps"]))]}
        if req_keys == {"summary", "nodes", "edges", "unsure"}:
            nodes = [{"id": f"node-{i}", "label": f"Node {i}", "kind": "concept", "summary": "mock", "ref": None} for i in range(1, 4)]
            edges = [{"source": "node-1", "target": "node-2", "relation": "motivates", "kind": "motivates", "summary": "mock"},
                     {"source": "node-2", "target": "node-3", "relation": "produces", "kind": "produces", "summary": "mock"}]
            return {"summary": "mock graph", "nodes": nodes, "edges": edges, "unsure": []}
        if req_keys == {"intro", "cards"}:
            return {"intro": "mock deck", "cards": [{"id": f"card-{i}", "kind": "definition", "prompt": f"Prompt {i}?", "answer": "mock", "ref": None} for i in range(1, 9)]}
        return generate(schema)

    # ------------------------------------------------------------------ pieces
    @staticmethod
    def _note(cid: str) -> dict:
        return {"chunk_id": cid, "title": f"Chunk {cid}", "pages": "1-2", "summary": "mock summary", "key_points": ["p1"],
                "definitions": [{"term": "t", "definition": "d"}], "equations": [{"name": "eq", "latex": "x", "page": "1"}],
                "claims": [{"claim": "c", "evidence": "e"}], "figures": [], "terms": ["t"], "questions_a_learner_would_ask": ["why?"]}

    def _paper_spine(self) -> dict:
        n = int(self.scenario["concepts"])
        concepts = [{"id": f"concept-{i}", "name": f"Concept {i}", "one_liner": "mock", "source_anchor": f"§{i}",
                     "where_to_read": f"chunks/0{(i % 7) + 1}-x.md pp.{i}", "figure_ids": [], "depends_on": [f"concept-{i - 1}"] if i > 1 else []}
                    for i in range(1, n + 1)]
        return {"meta": {"title": "Mock Paper", "domain": "ai", "one_liner": "mock", "reading_minutes": 40},
                "tldr": {"eli5": "e", "student": "s", "expert": "x"}, "prerequisites": [],
                "big_picture": {"problem": "p", "core_idea": "c"}, "concepts": concepts, "key_equations": [],
                "experiments_summary": "mock", "prior_work_summary": "mock [1]", "figure_placements": []}

    def _book_spine(self) -> dict:
        n = int(self.scenario["sections"])
        ids = [f"2.{i}" for i in range(1, n + 1)]
        return {"meta": {"book_title": "Mock Book", "chapter_title": "Mock Chapter", "domain": "math", "chapter_number": "2", "study_minutes": 90, "pages": "1-40"},
                "tldr": {"eli5": "e", "student": "s", "expert": "x"}, "prerequisites": [],
                "overview": {"goal": "g", "builds_on": "b", "map": [{"id": i, "title": f"Section {i}", "one_liner": "mock"} for i in ids]},
                "sections": [{"id": i, "title": f"Section {i}", "file": f"sections/{i.replace('.', '-')}.md", "pages": "1-4", "subsections": [], "figure_ids": []} for i in ids],
                "exercises_section": {"present": bool(self.scenario["book_exercises"]), "file": "sections/2-ex.md", "pages": "41-42"},
                "figure_placements": []}

    @staticmethod
    def _concept(cid: str) -> dict:
        return {"id": cid, "name": f"Concept {cid}", "one_liner": "mock", "intuition": "mock", "formal": "mock", "worked_example": "2+2=4",
                "misconceptions": ["mock"], "depends_on": [], "source_anchor": "p.1"}

    @staticmethod
    def _section(sid: str) -> dict:
        return {"id": sid, "title": f"Section {sid}", "core_idea": "mock", "analogy": "mock", "breakdown": "mock", "formal": "mock",
                "examples": ["1+1=2"], "pitfalls": ["mock"], "quick_check": [{"question": f"Q {sid}?", "answer": "A"}],
                "source_anchor": "pp. 1–2", "left_out": "nothing"}

    def _verdict(self, target: str) -> dict:
        self.verify_rounds[target] += 1
        if target in set(self.scenario["verify_fail_first"]) and self.verify_rounds[target] == 1:
            return {"ok": False, "issues": [{"where": "worked_example", "issue": "mock: number does not recompute", "severity": "error", "fix": "recompute"}]}
        return {"ok": True, "issues": []}

    def _diagrams(self, prompt: str) -> dict:
        ids = re.findall(r'"id":"([^"]+)"', prompt)
        kind = "section" if '"section:' in prompt else "concept"
        items = []
        for k, cid in enumerate(ids[: int(self.scenario["diagrams_per_group"])]):
            safe = cid.replace(".", "-")
            items.append({"id": f"{'sec-' + safe if kind == 'section' else safe}-flow-{k}", "kind": "mermaid", "caption": "look at the arrow",
                          "source": "flowchart LR\n  A --> B", "placement": f"{kind}:{cid}"})
        return {"items": items}

    def _exercise(self, eid: str, i: int) -> dict:
        n = int(self.scenario["sections"])
        return {"id": eid, "difficulty": (i % 3) + 1, "origin": "generated", "section_ids": [f"2.{(i % n) + 1}"], "title": f"Exercise {eid}",
                "problem": "compute 6*7", "hint": "multiply", "solution": "42"}

    def _compares(self, prompt: str) -> dict:
        ids = re.findall(r'"exercise_id":"([^"]+)"', prompt)
        out = []
        for eid in ids:
            self.compare_rounds[eid] += 1
            disagree = eid in set(self.scenario["disagree_first"]) and self.compare_rounds[eid] == 1
            out.append({"exercise_id": eid, "agree": not disagree, "who_is_right": "unclear" if disagree else "both",
                        "notes": "mock: solver got 41" if disagree else "agree"})
        return {"verdicts": out}


def _id_after(prompt: str, markers: tuple[str, ...]) -> str | None:
    for m in markers:
        k = prompt.find(m)
        if k >= 0:
            mm = re.search(r'"id":\s*"([^"]+)"', prompt[k:])
            if mm:
                return mm.group(1)
    return None


def generate(schema: dict):
    """A minimal instance of any JSON Schema the pipelines use (objects, arrays, enums, patterns, minItems)."""
    t = schema.get("type")
    if isinstance(t, list):
        t = next((x for x in t if x != "null"), "null")
    if "enum" in schema:
        return schema["enum"][0]
    if t == "object":
        return {k: generate(v) for k, v in schema.get("properties", {}).items() if k in set(schema.get("required", []))}
    if t == "array":
        n = int(schema.get("minItems", 1))
        return [generate(schema.get("items", {"type": "string"})) for _ in range(n)]
    if t == "integer":
        return int(schema.get("minimum", 1))
    if t == "number":
        return float(schema.get("minimum", 1))
    if t == "boolean":
        return True
    if t == "null":
        return None
    return "mock-id" if "pattern" in schema else "mock"
