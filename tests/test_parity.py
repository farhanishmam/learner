"""Call-graph parity with the frozen Claude Code workflows (gameplan §4.1 / §4.2).

plan.md §6.4, measured by dry run against the JS: paper 3 / 25 / 34 agents (quick / standard / deep) and book 5 / 40 / 57,
for 8 concepts, 9 sections, 8 exercises (deep was 42 / 77 before verification became two lenses + a tiebreaker and the
recall / graph agents moved after assembly). The paper numbers assume the real Attention-paper chunking (2 noter batches);
the book numbers assume 4 noter batches and exactly one blind-solver disagreement in the first round. The mock reproduces
those inputs, and these tests pin the counts, the batch shapes, the vote shapes and every call's tier / effort.
"""
from __future__ import annotations

import math

import pytest

from conftest import BOOK_CHUNKS, PAPER_CHUNKS

# label prefix -> (role, tier, effort) exactly as the JS passed (agentType, model, effort); None = not set = harness default
EXPECTED = {
    "chunk-index": (None, "fast", "low"), "notes": ("noter", "fast", "low"), "reader": ("reader", None, None),
    "historian": ("historian", None, "high"), "walkthrough": ("explainer", None, None), "results": ("reader", None, None),
    "explain": ("explainer", None, "high"), "verify": ("verifier", None, "medium"), "revise": ("explainer", None, None), "recheck": ("verifier", "mid", "medium"),
    "diagrams": ("diagrammer", "mid", "medium"), "concept-graph": ("mapper", None, "medium"), "recall-deck": ("recaller", None, "medium"),
    "assembler": ("assembler", None, "high"), "critic": ("verifier", None, "high"), "patch": ("assembler", None, None), "quick-writer": ("assembler", None, None),
    # book
    "teach": ("tutor", None, "high"), "check": ("verifier", None, "medium"), "exercise-writer": ("exercise-writer", None, "high"),
    "solve": ("solver", None, "high"), "compare": ("verifier", "mid", "medium"), "revise-ex": ("exercise-writer", None, "high"),
}
BOOK_REVISE = {"revise": ("tutor", None, None), "recheck": ("verifier", "mid", "medium")}


def _prefix(label: str) -> str:
    return label.split(":")[0].split("#")[0]


def _check_tiers(records, overrides=None):
    table = {**EXPECTED, **(overrides or {})}
    for r in records:
        role, tier, effort = table[_prefix(r["label"])]
        assert (r["role"], r["tier"], r["effort"]) == (role, tier, effort), f"{r['label']}: got {(r['role'], r['tier'], r['effort'])}"


# --------------------------------------------------------------------------- paper
@pytest.mark.parametrize("depth,agents", [("quick", 3), ("standard", 25), ("deep", 34)])
def test_paper_agent_counts_match_plan_6_4(run, depth, agents):
    r = run("paper", depth)
    assert r.result["agents"] == agents == len(r.records)
    _check_tiers(r.records)


def test_paper_deck_and_map_are_added_after_assembly_not_inside_the_run(run):
    # standard / deep: the recaller and the mapper run on the finished page (the /upgrade path), so the pipeline itself costs the same
    base = run("paper", "standard").result["agents"]
    both = run("paper", "standard", recall=True, graphs=True)
    assert both.result["agents"] == base and not {"concept-graph", "recall-deck"} & set(both.labels)
    assert both.result["recall"].startswith("add after assembly") and both.result["concept_graph"].startswith("add after assembly")
    # quick: the single writer still produces them inline
    q = run("paper", "quick", recall=True, graphs=True)
    assert q.result["agents"] == 3 and q.result["recall"] == "written by the quick writer" and "content-format-recall.md" in q.prompt("quick-writer")


def test_paper_batching_and_one_to_one_roles(run):
    r = run("paper", "standard")
    # noters: <= 4 chunks and <= 26k chars per batch; the References chunk is never noted (the historian reads it)
    assert [l for l in r.labels if l.startswith("notes:")] == ["notes:01-04", "notes:05-07"]
    assert r.count("explain") == 8 and r.count("verify") == 8                 # 1 explainer + 1 verifier per concept, untouched
    assert r.count("diagrams") == math.ceil(8 / 4)                            # one diagrammer per 4 cards
    assert r.count("revise") == 0 and r.count("recheck") == 0 and r.count("critic") == 0
    hist = r.prompt("historian")
    assert "chunks/08-references.md — read it directly" in hist


def test_paper_deep_lenses_and_critic(run):
    r = run("paper", "deep", {"gaps": 2})
    # two verifiers with different lenses per card, no third one when they agree
    assert sorted(l for l in r.labels if l.startswith("verify:concept-1")) == ["verify:concept-1-fidelity", "verify:concept-1-recompute"]
    assert "Mode: fidelity only" in r.prompt("verify:concept-1-fidelity") and "harness recompute" in r.prompt("verify:concept-1-recompute")
    assert r.count("critic") == 1 and r.count("patch") == 1                    # the critic found gaps -> one patch round
    assert r.result["agents"] == 35
    assert "Deep mode: confirm EVERY entry" in r.prompt("historian")
    assert "harness assemble" in r.prompt("patch") and "page.json (edit in place" not in r.prompt("patch")


def test_paper_revise_recheck_loop_fires_once_per_rejected_card(run):
    r = run("paper", "standard", {"verify_fail_first": ["concept-2", "concept-5"]})
    assert r.count("revise") == 2 and r.count("recheck") == 2
    assert r.result["agents"] == 25 + 4 and r.result["unverified_cards"] == []   # rechecks pass
    assert "Issues from the verifier:" in r.prompt("revise:concept-2")


def test_paper_deep_split_lenses_summon_a_tiebreaker(run):
    # the mock fails only the FIRST verdict per card: the two lenses split -> a third verifier decides (here: accepts) -> no revise
    r = run("paper", "deep", {"verify_fail_first": ["concept-3"]})
    assert "verify:concept-3-tiebreak" in r.labels and r.count("revise") == 0 and r.result["unverified_cards"] == []
    assert "Issues raised so far:" in r.prompt("verify:concept-3-tiebreak")
    assert not any(l.startswith("verify:concept-1-tiebreak") for l in r.labels)   # agreeing lenses never pay for a third verifier


def test_paper_dead_explainer_is_retried_once(run):
    r = run("paper", "standard", {"fail_labels": ["explain:concept-7"]})
    assert "explain:concept-7#retry" in r.labels and r.result["concepts"] == 8 and r.result["agents"] == 26 and r.result["missing"] == []


def test_paper_missing_concept_is_flagged_not_hidden(run):
    r = run("paper", "standard", {"fail_labels": ["explain:concept-7", "explain:concept-7#retry"]})
    assert r.result["concepts"] == 7 and r.count("verify") == 7 and r.result["missing"] == ["concept-7 Concept 7"]
    assert '"missing":["concept-7 Concept 7"]' in r.prompt("assembler")          # lands in parts/run.json -> a flag on the page


def test_paper_dead_verifier_is_a_flag_not_a_pass(run):
    r = run("paper", "standard", {"fail_labels": ["verify:concept-2"]})
    assert r.result["unverified_cards"] == ["concept-2"] and "the verifier returned nothing" in r.prompt("assembler")


def test_paper_assembler_gets_facts_and_paths_not_content(run):
    r = run("paper", "standard")
    a = r.prompt("assembler")
    assert "parts/run.json" in a and "parts/crosscut.json" in a and "uv run harness assemble" in a
    assert '"intuition"' not in a and '"worked_example"' not in a           # cards are never inlined into the assembler


# --------------------------------------------------------------------------- book
@pytest.mark.parametrize("depth,agents", [("quick", 5), ("standard", 40), ("deep", 57)])
def test_book_agent_counts_match_plan_6_4(run, depth, agents):
    r = run("book", depth, {"disagree_first": ["3"]})
    assert r.result["agents"] == agents == len(r.records)
    _check_tiers(r.records, BOOK_REVISE)


def test_book_batching_solvers_and_batched_compare(run):
    r = run("book", "standard", {"disagree_first": ["3"]})
    assert [l for l in r.labels if l.startswith("notes:")] == ["notes:01-03", "notes:04-06", "notes:07-09", "notes:10-10"]
    assert r.count("teach") == 9 and r.count("check") == 9 and r.count("diagrams") == 3
    assert r.count("solve") == 8 + 1                                           # 1 blind solver per exercise, +1 for the revised one
    assert [l for l in r.labels if l.startswith("compare:")] == ["compare:x8", "compare:x1"]   # one comparer per round, never per exercise
    assert r.count("revise-ex") == 1
    assert r.result["exercises"] == {"total": 8, "verified": 8, "disagreed": []}
    assert r.result["sections"] == {"taught": 9, "expected": 9, "missing": []}


def test_book_deep_two_blind_solvers_and_a_third_only_when_unclear(run):
    r = run("book", "deep", {"disagree_first": ["3"]})
    assert sorted(l for l in r.labels if l.startswith("solve:1")) == ["solve:1#1", "solve:1#2"]
    assert "solve:3#3" in r.labels                                            # the comparer said 'unclear' on exercise 3 -> one more blind solver
    assert [l for l in r.labels if l.startswith("compare:")] == ["compare:x8", "compare:x1"] and r.count("revise-ex") == 0
    assert "compare-1-tiebreak.json" in r.prompt("compare:x1")
    assert r.count("check") == 18 and r.count("critic") == 1 and r.count("patch") == 0
    assert sorted(l for l in r.labels if l.startswith("check:2.1")) == ["check:2.1-fidelity", "check:2.1-recompute"]


def test_book_unresolved_disagreement_stays_visible(run):
    r = run("book", "standard", {"disagree_first": ["3"], "fail_labels": ["revise-ex:3"]})
    assert r.result["exercises"]["disagreed"] == ["3"]
    assert '"verified":false' in r.prompt("assembler")


def test_book_missing_section_is_reported_not_hidden(run):
    r = run("book", "standard", {"fail_labels": ["teach:2.4", "teach:2.4#retry"]})
    assert r.result["sections"]["missing"] == ["2.4 Section 2.4"]
    assert '"missing":["2.4 Section 2.4"]' in r.prompt("assembler")


def test_book_tutor_is_not_handed_the_notes_it_will_read_anyway(run):
    r = run("book", "standard")
    t = r.prompt("teach:2.1")
    assert "Notes already taken" not in t and "Read these chunk files fully" in t and "example_code" in t


def test_inputs_have_the_documented_shape():
    assert len(PAPER_CHUNKS) == 8 and PAPER_CHUNKS[-1]["title"] == "References"
    assert len(BOOK_CHUNKS) == 10
