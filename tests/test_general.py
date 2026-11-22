"""Learner General's backend (harness/general/): the store, the learner side effects, the turn directive and the condensed
history, every merge guard, the mock tutor's coupling to the directive, the whole scripted session through the real
Tutor, Stop / re-send / 409, and the HTTP API on an ephemeral port. No real model calls."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import jsonschema
import pytest

from harness import config
from harness.adapters.base import AgentAdapter, AgentRequest, AgentResult
from harness.adapters.claude import ClaudeAdapter
from harness.adapters.mock import MockAdapter
from harness.general import catalog, mocktutor, server, store, tutor as T
from harness.general.tutor import Tutor

ROOT = Path(__file__).resolve().parent.parent
CFG = config.load()
INTERVIEW_ANSWERS = {"goal": "intuition", "level": "basics", "probe": "the chance of rain if it is cloudy",
                     "tools": ["map", "analogies", "interactive", "worked-examples", "checks", "recall"], "time": "1h"}


def mock(delay: float = 0.0) -> MockAdapter:
    return MockAdapter(CFG.profile("mock"), CFG, scenario={"general_delay_s": delay})


def make_tutor(tmp: Path, delay: float = 0.0, adapter=None, prefetch: bool = False) -> Tutor:
    """Most tests pin the turn-by-turn path (no writing ahead, the path a stale or failed prefetch falls back to); the
    prefetch tests below switch it on."""
    return Tutor(CFG, tmp / "work", adapter=adapter or mock(delay), cwd=tmp / "cwd", log=False, prefetch=prefetch)


def step(tu: Tutor, sid: str, payload: dict) -> dict:
    tu.send(sid, payload)
    assert tu.wait(sid, 5)
    return tu.get(sid)


def session_at(tu: Tutor, stage: str) -> dict:
    """A real (mock-driven) session at: interview | plan | c1 | c2."""
    s = tu.create("Bayes' theorem")
    sid = s["id"]
    assert tu.wait(sid, 5)
    if stage in ("plan", "c1", "c2"):
        step(tu, sid, {"answers": INTERVIEW_ANSWERS, "text": "answers"})
    if stage in ("c1", "c2"):
        step(tu, sid, {"text": "Looks good — start"})
    if stage == "c2":
        step(tu, sid, {"answers": {"k1": "b"}, "text": "$3/27$"})
    return tu.store.load(sid)


def fixture_interview_questions() -> dict:
    demo = json.loads(mocktutor.FIXTURE.read_text())
    return {b["id"]: b for b in demo["messages"][1]["blocks"] if b["type"] == "question"}


# =========================================================================== store
def test_store_ids_are_strict(tmp_path):
    st = store.Store(tmp_path)
    sid = st.new_id("Why the sky is blue?!")
    assert sid.startswith("why-the-sky-is-blue-") and store.ID_RE.fullmatch(sid)
    assert store.ID_RE.fullmatch(st.new_id("日本語"))                   # no ascii at all -> "topic-xxxxxx"
    for bad in ("../etc-abcdef", "a/b-abcdef", "ABC-abcdef", "x-abcdeg", "", "..", "x-abcdef/..", "-x-abcdef", "x" * 50 + "-abcdef"):
        with pytest.raises(ValueError):
            store.check_id(bad)
        with pytest.raises(ValueError):
            st.dir(bad)


def test_store_save_is_atomic_lists_newest_first_and_deletes_to_trash(tmp_path):
    st = store.Store(tmp_path)
    a, b = store.new_session("alpha-aaaaaa", "Alpha"), store.new_session("beta-bbbbbb", "Beta")
    st.save(a)
    time.sleep(0.01)
    st.save(b)
    assert st.load("alpha-aaaaaa")["version"] == 1
    st.save(a)
    assert st.load("alpha-aaaaaa")["version"] == 2
    assert not [p for p in (tmp_path / "sessions").rglob("*.tmp")]
    assert [x["id"] for x in st.list()] == ["alpha-aaaaaa", "beta-bbbbbb"]
    assert set(st.list()[0]) == {"id", "title", "stage", "done", "total", "updated", "pinned"}
    (tmp_path / "sessions" / "not-a-session").mkdir()                 # stray folders are ignored
    assert len(st.list()) == 2
    assert st.delete("alpha-aaaaaa") and st.load("alpha-aaaaaa") is None
    assert [p.name.startswith("alpha-aaaaaa-") for p in (tmp_path / "trash").iterdir()] == [True]
    assert not st.delete("alpha-aaaaaa")


def test_migrate_carries_old_work_sessions_over_to_data_and_never_overwrites(tmp_path):
    old, new = tmp_path / "work" / "general", tmp_path / "data" / "general"
    assert store.migrate(old, new) == []                                # nothing there yet
    o = store.Store(old)
    o.save(store.new_session("alpha-aaaaaa", "Alpha"))
    o.save(store.new_session("beta-bbbbbb", "Beta (old copy)"))
    o.save(store.new_session("gamma-cccccc", "Gamma"))
    o.delete("gamma-cccccc")                                           # a trashed copy comes along too
    store.Store(new).save(store.new_session("beta-bbbbbb", "Beta (already here)"))
    moved = store.migrate(old, new)
    assert len(moved) == 2 and "sessions/alpha-aaaaaa" in moved and any(m.startswith("trash/gamma-cccccc-") for m in moved)
    n = store.Store(new)
    assert n.load("alpha-aaaaaa")["title"] == "Alpha" and n.load("beta-bbbbbb")["title"] == "Beta (already here)"
    assert n.trashed("gamma-cccccc") and n.restore("gamma-cccccc")
    assert (old / "sessions" / "beta-bbbbbb" / "session.json").is_file()   # the clash stays put, not lost
    assert store.migrate(old, new) == [] and store.migrate(new, new) == []


def test_restart_turns_a_pending_turn_into_an_error(tmp_path):
    st = store.Store(tmp_path / "work" / "general")
    s = store.new_session("x-abcdef", "X")
    s["pending"] = {"turn": "t1", "started": time.time(), "phases": ["…"]}
    st.save(s)
    tu = make_tutor(tmp_path)
    got = tu.get("x-abcdef")
    assert tu.recovered == 1 and got["pending"] is None and got["error"] == {"message": store.STOPPED}


# =========================================================================== validation + learner side effects
def test_validate_payload():
    assert T.validate_payload({"text": "  hi  ", "answers": {"k1": " b ", "tools": ["map", " "]}}) == {"text": "hi", "answers": {"k1": "b", "tools": ["map"]}, "advance": False}
    assert T.validate_payload({"answers": {"k1": "a"}, "advance": True})["advance"] is True
    for bad in ({}, {"text": ""}, {"text": "x" * 4001}, {"answers": []}, {"answers": {f"q{i}": "a" for i in range(31)}},
                {"answers": {"bad id": "a"}}, {"answers": {"k1": 3}}, {"answers": {"k1": {"a": 1}}}, {"text": 5}, "nope",
                {"text": "next", "advance": "yes"}, {"text": "next", "advance": 1}, {"advance": True}):
        with pytest.raises(ValueError):
            T.validate_payload(bad)
    with pytest.raises(ValueError):
        T.validate_topic("   ")
    with pytest.raises(ValueError):
        T.validate_topic("x" * 201)
    with pytest.raises(ValueError):
        T.validate_topic(5)                                   # not text: refused, not coerced to "5"


def test_listen_backlog_survives_a_page_load_burst():
    # the stdlib default (5) made macOS reset some of the ~10 parallel script requests of one page load
    assert server.Server.request_queue_size >= 64


def test_profile_from_interview_answers_keeps_labels_and_something_else():
    qs = fixture_interview_questions()
    p = T.profile_from({"goal": "Pass my stats course", "level": "basics", "probe": "rain given clouds",
                        "tools": ["map", "nope", "checks"], "time": "1h"}, qs)
    assert p["goal"] == p["goal_label"] == "Pass my stats course"            # "Something else…" text: value and label
    assert (p["level"], p["level_label"]) == ("basics", "The basics")
    assert (p["time"], p["time_label"]) == ("1h", "About an hour")
    assert p["tools"] == ["map", "checks"] and "tools_label" not in p and "probe_label" not in p
    assert p["probe"] == "rain given clouds"


def test_learner_effects_profile_grading_and_profile_edits(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "interview")
    msg = {"answers": dict(INTERVIEW_ANSWERS)}
    T.learner_effects(s, msg)
    assert s["profile"]["goal_label"] == "Finally get the intuition" and "grades" not in msg
    s = session_at(tu, "c1")
    right, wrong = {"answers": {"k1": "b"}}, {"answers": {"k1": "c"}}
    T.learner_effects(s, right)
    T.learner_effects(s, wrong)
    assert right["grades"] == {"k1": {"correct": True, "picked": "b", "answer": "b"}}
    assert wrong["grades"]["k1"]["correct"] is False
    edit = {"answers": {"time": "15m", "tools": ["map"], "probe": "ignored after the interview"}}
    T.learner_effects(s, edit)
    assert (s["profile"]["time"], s["profile"]["time_label"], s["profile"]["tools"]) == ("15m", "About 15 minutes", ["map"])
    assert s["profile"]["probe"] == INTERVIEW_ANSWERS["probe"]


# =========================================================================== what each turn is told
def _ctx(s, payload):
    msg = {"role": "learner", **payload}
    T.learner_effects(s, msg)
    s["messages"].append(msg)
    return T.classify(s, msg), msg


def test_directive_per_turn_kind(tmp_path):
    tu = make_tutor(tmp_path)
    s0 = store.new_session("t-abcdef", "Topic")
    s0["messages"].append({"role": "learner", "text": "Topic"})
    assert T.classify(s0, s0["messages"][-1])["kind"] == "interview"

    s = session_at(tu, "interview")
    ctx, msg = _ctx(s, {"answers": INTERVIEW_ANSWERS, "text": "…"})
    assert (ctx["kind"], ctx["followup"]) == ("plan", "yes") and "ONE follow-up" in T.directive(s, ctx, msg)
    s["followups"] = 1
    assert "plan now" in T.directive(s, T.classify(s, msg), msg)
    s = session_at(tu, "interview")
    assert _ctx(s, {"text": "can we do it with dice?"})[0]["kind"] == "interview-reply"

    s = session_at(tu, "plan")
    assert _ctx(s, {"text": "Make it shorter"})[0]["kind"] == "plan-reply"
    assert _ctx(s, {"text": "Looks good, but more maths"})[0]["kind"] == "plan-reply"
    ctx, msg = _ctx(s, {"text": "Looks good — start"})
    assert (ctx["kind"], ctx["chunk"], ctx["n"], ctx["of"]) == ("teach", "c1", 1, 5)
    d = T.directive(s, ctx, msg)
    assert "Teach chunk c1 (1 of 5)" in d and "Zooming in" in d and 'chunk "c1"' in d

    s = session_at(tu, "c1")
    ctx, msg = _ctx(s, {"answers": {"k1": "b"}, "text": "3/27"})
    assert (ctx["kind"], ctx["verdict"], ctx["chunk"]) == ("check", "right", "c2")
    d = T.directive(s, ctx, msg)
    assert "CORRECT" in d and "Teach chunk c2 (2 of 5)" in d
    s = session_at(tu, "c1")
    ctx, msg = _ctx(s, {"answers": {"k1": "a"}, "text": "3/60"})
    assert (ctx["kind"], ctx["verdict"], ctx["chunk"]) == ("check", "wrong", "c1")
    d = T.directive(s, ctx, msg)
    assert "WRONG" in d and '"$3/27$"' in d and 'value "b"' in d and "Do NOT advance" in d and 'chunk "c1"' in d
    s = session_at(tu, "c1")
    ctx, _ = _ctx(s, {"text": "Explain it differently"})
    assert (ctx["kind"], ctx["chunk"]) == ("question", "c1")
    s = session_at(tu, "c1")
    assert _ctx(s, {"text": "Continue"})[0]["chunk"] == "c2"
    assert _ctx(s, {"text": "continue — but why does that work?"})[0]["kind"] == "question"
    ctx, msg = _ctx(s, {"answers": {"level": "fluent"}, "text": "Level: fluent"})
    assert ctx["kind"] == "profile" and '"level": "fluent"' in T.directive(s, ctx, msg)

    s = session_at(tu, "c2")                                          # chunk 2 ends with the text check k2
    ctx, msg = _ctx(s, {"answers": {"k2": "because the disease is rare"}, "text": "because the disease is rare"})
    assert (ctx["kind"], ctx["check"], ctx["chunk"], ctx.get("next"), ctx.get("stay")) == ("text-check", "k2", "c2", None, None)
    d = T.directive(s, ctx, msg)                                      # judged where they are: moving on is their own click
    assert "because the disease is rare" in d and "key points" in d and "do not start the next chunk" in d and "Teach chunk" not in d

    for c in s["plan"]["chunks"]:                                     # pretend c5 (the last) is current
        c["status"] = "done"
    s["messages"].append({"role": "tutor", "stage": "teach", "chunk": "c5", "blocks": []})
    T.refresh_statuses(s)
    ctx, msg = _ctx(s, {"text": "Continue"})
    assert ctx["kind"] == "wrapup" and "Cheat sheet" in T.directive(s, ctx, msg)

    tag = T.tag({"kind": "check", "session": "x-abcdef", "chunk": "c 1", "check": "k1", "verdict": "wrong", "next": ""})
    assert tag == "[turn kind=check session=x-abcdef chunk=c-1 check=k1 verdict=wrong]"
    assert T.parse_directive("x\n" + tag + "\nrest") == {"kind": "check", "session": "x-abcdef", "chunk": "c-1", "check": "k1", "verdict": "wrong"}


def test_prompt_carries_the_session_and_the_catalogue_for_the_interview(tmp_path):
    tu = make_tutor(tmp_path)
    s = store.new_session("sky-abcdef", "Why the sky is blue")
    msg = {"role": "learner", "text": "Why the sky is blue"}
    s["messages"].append(msg)
    p = T.build_prompt(s, T.classify(s, msg), msg, how_to_return="through the StructuredOutput tool")
    assert p.startswith("[turn kind=interview session=sky-abcdef]")
    assert "Topic: Why the sky is blue" in p and all(f"- {k} — " in p for k in catalog.KEYS)
    assert p.rstrip().endswith("through the StructuredOutput tool.")
    s = session_at(tu, "c1")
    ctx, msg = _ctx(s, {"text": "why?"})
    p = T.build_prompt(s, ctx, msg)
    assert "1. c1 · Zooming in: conditional probability [current]" in p and "- tools: Knowledge map (map)" in p
    assert "checks / questions: goal, k1, level, probe, time, tools" in p and "map nodes: probability" in p
    assert "[diagram: 100 days split twice" in p and "[check k1 (single):" in p and "answer: b]" in p
    assert "- k1 — " not in p and '## Their latest turn\n{"text": "why?"}' in p


def test_history_is_condensed_within_the_budget():
    msgs = []
    for i in range(40):
        msgs.append({"role": "learner", "text": f"question {i} " + "x" * 300, "answers": {"k1": "a"}, "grades": {"k1": {"correct": False, "picked": "a", "answer": "b"}}})
        msgs.append({"role": "tutor", "stage": "teach", "chunk": "c1", "blocks": [
            {"type": "markdown", "md": f"answer {i} " + "y" * 3000}, {"type": "widget", "title": "Dots", "html": "<div>" * 999},
            {"type": "diagram", "engine": "mermaid", "source": "flowchart LR\n A-->B", "caption": "A tree"}, {"type": "map", "added": ["a"], "mastered": []}]})
    for budget in (500, 2000, 16000):
        h = T.history(msgs, budget)
        assert len(h) <= budget and "answer 39" in h
    h = T.history(msgs, 16000)
    assert h.startswith("(… earlier turns left out)") and "[widget: Dots]" in h and "[diagram: A tree]" in h and "<div>" not in h
    assert "check k1: WRONG (picked a, answer b)" in h and "y" * 701 not in h
    assert T.history(msgs[:2], 16000).startswith("Learner: question 0")


def test_phases_follow_the_kind_and_elapsed_time(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "plan")
    ph = T.phases_for(s, {"kind": "teach", "chunk": "c2"})
    assert ph[0] == "Writing chunk 2…" and "Building an interactive visualization…" in ph
    assert T.phases_for(s, {"kind": "check", "verdict": "wrong", "chunk": "c1"})[1] == "Finding another way in…"
    p = {"started": 100.0, "phases": ["a", "b", "c"]}
    assert [T.pending_view(p, 100 + t)["phase"] for t in (0, T.PHASE_S + 0.1, 99 * T.PHASE_S)] == ["a", "b", "c"]
    assert T.pending_view(None) is None


# =========================================================================== merge guards
def test_clean_blocks_validates_repairs_and_drops():
    used = {"k1", "goal"}
    big_md = "z" * (T.CAP_MD + 500)
    out = T.clean_blocks([
        {"type": "markdown", "md": big_md}, {"type": "markdown", "md": "  "},
        {"type": "diagram", "engine": "mermaid", "source": ""},                              # no source
        {"type": "diagram", "source": "<svg viewBox='0 0 1 1'><script>x()</script><circle onclick='y()'/></svg>", "caption": "c"},
        {"type": "diagram", "engine": "svg", "source": "<div>not svg</div>"},
        {"type": "diagram", "engine": "svg", "source": "<svg>" + "x" * T.CAP_SVG + "</svg>"},
        {"type": "widget", "title": "W", "html": ""},                                         # no html
        {"type": "widget", "title": "Big", "html": "x" * (T.CAP_WIDGET + 1)},
        {"type": "widget", "title": "One", "html": "<p>ok</p>", "height": 5000},
        {"type": "widget", "title": "Two", "html": "<p>second</p>"},                         # one widget per turn
        {"type": "question", "id": "goal", "mode": "single", "prompt": "Goal?", "options": [{"value": "a", "label": "A"}]},   # one option
        {"type": "question", "id": "focus", "mode": "single", "prompt": "Focus?", "options": [{"value": "a", "label": "A"}, {"value": "a", "label": "dup"}, {"value": "b", "label": "B"}]},
        {"type": "question", "mode": "tools", "prompt": "Tools?", "recommend": ["map", "nope", "code"]},
        {"type": "check", "id": "k1", "mode": "single", "prompt": "Q?", "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}], "answer": "z", "explain": "e"},
        {"type": "check", "id": "goal", "mode": "single", "prompt": "Q2?", "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}], "answer": "b"},
        {"type": "check", "id": "k9", "mode": "text", "prompt": "Why?", "answer": "key points", "explain": "e"},
        {"type": "steps", "steps": [{"md": "1"}, {"md": ""}, {"nope": 1}]}, {"type": "steps", "steps": []},
        {"type": "map", "added": ["x"]}, {"type": "recall", "cards": []}, {"type": "video"}, "junk",
    ], used_ids=used, first=False)
    kinds = [b["type"] for b in out]
    assert kinds == ["markdown", "diagram", "widget", "question", "question", "check", "check", "check", "steps"]
    assert len(out[0]["md"]) == T.CAP_MD
    svg = out[1]
    assert svg["engine"] == "svg" and "script" not in T.view.sanitize_svg(svg["source"]) and "onclick" not in T.view.sanitize_svg(svg["source"])
    assert (out[2]["title"], out[2]["height"]) == ("One", 900)
    assert out[3]["id"] == "focus" and [o["value"] for o in out[3]["options"]] == ["a", "b"]
    tools = out[4]
    assert tools["id"] == "tools" and [o["value"] for o in tools["options"]] == list(catalog.KEYS) and tools["groups"]
    assert [o["value"] for o in tools["options"] if o["recommended"]] == [t["key"] for t in catalog.TOOLS if t["default"]]   # < 3 valid -> defaults
    k1, kgoal, k9 = out[5], out[6], out[7]
    assert k1["id"] == "k1-2" and k1["mode"] == "text" and "options" not in k1 and "answer" not in k1     # invalid answer -> text check
    assert kgoal["id"] != "goal" and kgoal["mode"] == "single" and kgoal["answer"] == "b"
    assert (k9["mode"], k9["answer"]) == ("text", "key points")
    assert out[8]["steps"] == [{"md": "1"}] and out[8]["title"] == "Worked example"
    assert {"k1-2", "focus", "tools"} <= used


def test_tools_question_marks_the_recommendations():
    q = T.tools_question("", ["code", "map", "practice", "map", "bogus"])
    assert q["recommend"] == ["code", "map", "practice"]
    assert {o["value"] for o in q["options"] if o["recommended"]} == {"code", "map", "practice"}


def _turn(**kw):
    return {"stage": "teach", "blocks": [{"type": "markdown", "md": "hi"}], "quick_replies": [], **kw}


def test_first_turn_is_an_interview_with_a_tools_question_and_names_the_session():
    s = store.new_session("t-abcdef", "light scattering")
    s["messages"].append({"role": "learner", "text": "light scattering"})
    obj = {"stage": "teach", "title": "Why the sky is blue", "chunk": "c1", "quick_replies": ["a", "a", "b" * 99],
           "blocks": [{"type": "markdown", "md": "Hello"}, {"type": "question", "id": "time", "mode": "single", "prompt": "Time?",
                                                            "options": [{"value": "15m", "label": "15"}, {"value": "1h", "label": "60"}]}]}
    m = T.merge(s, obj, {"kind": "interview"}, "t1")
    assert (m["stage"], s["stage"], s["title"]) == ("interview", "interview", "Why the sky is blue") and "chunk" not in m
    assert [b.get("id") for b in m["blocks"]] == [None, "tools", "time"]
    assert m["quick_replies"] == ["a", "b" * 60]
    s2 = store.new_session("u-abcdef", "x")
    s2["messages"].append({"role": "learner", "text": "x"})
    T.merge(s2, {"stage": "interview", "blocks": [{"type": "markdown", "md": "a"}], "quick_replies": []}, {"kind": "interview"}, "t1")
    assert s2["messages"][-1]["blocks"][-1]["id"] == "tools" and s2["title"] == "x"
    with pytest.raises(ValueError):
        T.merge(s2, {"stage": "teach", "blocks": [{"type": "widget", "html": ""}], "quick_replies": []}, {"kind": "question"}, "t2")


def test_plan_statuses_follow_the_teaching_turns(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "plan")
    assert [c["status"] for c in s["plan"]["chunks"]] == ["upcoming"] * 5
    assert {"id", "title", "goal", "minutes", "tools", "status"} <= set(s["plan"]["chunks"][0])
    T.merge(s, _turn(chunk="nope"), {"kind": "teach", "chunk": "c1"}, "t1")     # bogus chunk -> the directive's
    assert s["messages"][-1]["chunk"] == "c1" and s["plan"]["chunks"][0]["status"] == "current"
    T.merge(s, _turn(chunk="c2"), {"kind": "teach", "chunk": "c2"}, "t2")
    assert [c["status"] for c in s["plan"]["chunks"]][:3] == ["done", "current", "upcoming"]
    T.merge(s, _turn(stage="plan"), {"kind": "question", "chunk": "c2"}, "t3")  # "plan" after teaching started -> teach, same chunk
    assert (s["stage"], s["messages"][-1]["chunk"]) == ("teach", "c2")
    replan = {"type": "plan", "chunks": [{"id": "c1", "title": "One", "goal": "g", "minutes": 3}, {"id": "c2", "title": "Two", "goal": "g", "minutes": 3},
                                         {"id": "c9", "title": "New", "goal": "g", "minutes": 300, "tools": ["map", "nope"]}]}
    T.merge(s, _turn(blocks=[replan], chunk="c2"), {"kind": "question", "chunk": "c2"}, "t4")
    assert [(c["id"], c["status"]) for c in s["plan"]["chunks"]] == [("c1", "done"), ("c2", "current"), ("c9", "upcoming")]
    assert s["plan"]["chunks"][2]["minutes"] == 120 and s["plan"]["chunks"][2]["tools"] == ["map"]
    T.merge(s, _turn(chunk="c1"), {"kind": "check", "verdict": "wrong", "chunk": "c2", "from": "c1"}, "t5")   # wrong on c1's check
    assert s["messages"][-1]["chunk"] == "c2" and [c["status"] for c in s["plan"]["chunks"]][:2] == ["done", "current"]   # no rewind
    T.merge(s, _turn(stage="teach"), {"kind": "wrapup"}, "t6")
    assert s["stage"] == "done" and all(c["status"] == "done" for c in s["plan"]["chunks"]) and store.progress(s) == (3, 3)


def test_map_upserts_with_guards_and_markers_sit_before_a_trailing_check(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c1")
    nodes = [{"id": "conditional", "label": "Conditional", "kind": "concept", "status": "mastered", "summary": "s"},
             {"id": "New_Idea", "label": "New idea", "kind": "weird", "status": "learning", "summary": "n"},
             {"id": "bayes", "label": "Bayes", "kind": "theorem", "status": "upcoming", "summary": "b"}]
    edges = [{"source": "new-idea", "target": "conditional", "kind": "uses", "relation": "uses", "summary": "x"},
             {"source": "new-idea", "target": "ghost", "kind": "uses", "relation": "r", "summary": "dropped"}]
    check = {"type": "check", "id": "k7", "mode": "single", "prompt": "?", "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}], "answer": "a"}
    turn = _turn(chunk="c1", blocks=[{"type": "markdown", "md": "x"}, check], map_nodes=nodes, map_edges=edges)
    m = T.merge(s, json.loads(json.dumps(turn)), {"kind": "check", "verdict": "wrong", "chunk": "c1"}, "t1")
    by = {n["id"]: n for n in s["map"]["nodes"]}
    assert by["conditional"]["status"] == "learning" and "mastered_in" not in by["conditional"]   # no new mastery after a wrong check
    assert by["new-idea"]["kind"] == "concept" and by["new-idea"]["taught_in"] == "c1"
    assert ("new-idea", "conditional") in {(e["source"], e["target"]) for e in s["map"]["edges"]}
    assert "ghost" not in json.dumps(s["map"]["edges"])
    assert [b["type"] for b in m["blocks"]] == ["markdown", "map", "check"]
    assert m["blocks"][1]["added"] == ["new-idea"] and m["blocks"][1]["mastered"] == [] and "New idea" in m["blocks"][1]["note"]
    m = T.merge(s, json.loads(json.dumps(_turn(chunk="c1", map_nodes=nodes))), {"kind": "check", "verdict": "right", "chunk": "c1"}, "t2")
    by = {n["id"]: n for n in s["map"]["nodes"]}
    assert by["conditional"]["status"] == "mastered" and by["conditional"]["mastered_in"] == "c1"
    assert m["blocks"][-1] == {"type": "map", "added": [], "mastered": ["conditional"], "note": "*Conditional* mastered."}
    T.merge(s, _turn(chunk="c1", map_nodes=[{**nodes[1], "status": "upcoming"}]), {"kind": "question", "chunk": "c1"}, "t3")
    assert {n["id"]: n for n in s["map"]["nodes"]}["new-idea"]["status"] == "learning"         # never back to upcoming
    assert all(b["type"] != "map" for b in s["messages"][-1]["blocks"])                        # nothing changed: no marker


def test_recall_and_glossary_merge(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c2")
    assert [c["id"] for c in s["recall"]] == ["r1", "r2", "r3"] and {c["ref"] for c in s["recall"]} == {"c2"}
    cards = [{"id": "r1", "kind": "formula", "prompt": "P(A|B)?", "answer": "P(AB)/P(B)"}, {"id": "", "kind": "odd", "prompt": "Q", "answer": "A"},
             {"id": "r9", "kind": "why", "prompt": "", "answer": "dropped"}]
    gl = [{"term": "conditional probability", "definition": "New definition."}, {"term": "Posterior", "definition": "After the evidence."}, {"term": "x"}]
    m = T.merge(s, _turn(chunk="c2", recall=cards, glossary=gl), {"kind": "question", "chunk": "c2"}, "t1")
    ids = [c["id"] for c in s["recall"]]
    assert len(ids) == 5 == len(set(ids)) and s["recall"][-1]["kind"] == "definition" and s["recall"][-1]["ref"] == "c2"
    rec = next(b for b in m["blocks"] if b["type"] == "recall")
    assert [c["id"] for c in rec["cards"]] == ids[3:]
    terms = [g["term"] for g in s["glossary"]]
    assert terms.count("Conditional probability") == 1 and "conditional probability" not in terms and "Posterior" in terms
    assert next(g for g in s["glossary"] if g["term"] == "Conditional probability")["definition"] == "New definition."


# =========================================================================== the mock tutor
def test_mock_turns_are_schema_valid_and_follow_the_directive(tmp_path):
    for obj in (mocktutor.interview("X"), mocktutor.plan(), mocktutor.chunk1(), mocktutor.chunk2(), mocktutor.chunk2("retry"),
                mocktutor.chunk2("plain"), mocktutor.remediation1("a"), mocktutor.remediation2(),
                mocktutor.canned({"kind": "question", "stage": "teach"}, "why?", "c1")):
        jsonschema.validate(obj, T.SCHEMA)
        assert not any(b["type"] in ("map", "recall") for b in obj["blocks"])
    assert mocktutor.interview("Sky")["title"] == "Sky"
    tools = next(b for b in mocktutor.interview("x")["blocks"] if b.get("mode") == "tools")
    assert "options" not in tools and len(tools["recommend"]) >= 3
    tag = lambda **kw: T.tag({"session": "x-abcdef", **kw}) + "\n## Their latest turn\n" + json.dumps(kw.pop("latest", {}))
    assert mocktutor.decide(tag(kind="check", check="k1", verdict="wrong", latest={"grades": {"k1": {"picked": "a"}}}))["blocks"][-1]["id"] == "k1r"
    assert "clear" in mocktutor.decide(tag(kind="check", check="k1", verdict="wrong", latest={"grades": {"k1": {"picked": "a"}}}))["blocks"][0]["md"]
    assert mocktutor.decide(tag(kind="check", check="k1", verdict="right"))["chunk"] == "c2"
    assert mocktutor.decide(tag(kind="check", check="k1r", verdict="right"))["blocks"][0]["md"].startswith("That's it")
    assert mocktutor.decide(tag(kind="question", stage="teach", chunk="c1") + "\n1. c1 · A [current] — g")["chunk"] == "c1"
    failed = set()
    assert mocktutor.decide(tag(kind="question", latest={"text": "please FAIL"}), failed) is None
    assert mocktutor.decide(tag(kind="question", latest={"text": "please FAIL"}), failed) is not None     # once per session


def test_mock_adapter_is_unchanged_for_other_roles():
    ad = mock()
    r = ad.run(AgentRequest(prompt="x", role="noter", schema={"type": "object", "required": ["chunks"], "properties": {"chunks": {"type": "array"}}}))
    assert r.ok and r.json == {"chunks": []}
    assert ad.run(AgentRequest(prompt="x", role="asker")).text == "ok"


# =========================================================================== the whole session through the real Tutor
def test_scripted_session_end_to_end(tmp_path):
    tu = make_tutor(tmp_path)
    s = tu.create("Bayes' theorem")
    sid = s["id"]
    assert s["pending"]["phase"] == "Reading up on the topic…" and s["messages"][0]["text"] == "Bayes' theorem"
    assert tu.wait(sid, 5)
    s = tu.get(sid)
    assert s["pending"] is None and s["error"] is None and s["stage"] == "interview" and s["title"] == "Bayes' theorem"
    qs = [b for b in s["messages"][1]["blocks"] if b["type"] == "question"]
    assert [q["id"] for q in qs] == ["goal", "level", "probe", "tools", "time"] and len(qs[3]["options"]) == len(catalog.TOOLS)
    assert qs[0]["prompt_html"] and s["messages"][0]["text_html"]
    s = step(tu, sid, {"answers": INTERVIEW_ANSWERS, "text": "my answers"})
    assert s["stage"] == "plan" and s["total"] == 5 and s["profile"]["level_label"] == "The basics"
    assert {n["id"]: n["status"] for n in s["map"]["nodes"]}["probability"] == "mastered"
    s = step(tu, sid, {"text": "Looks good — start"})
    last = s["messages"][-1]
    assert (last["chunk"], last["blocks"][-1]["id"], s["plan"]["chunks"][0]["status"]) == ("c1", "k1", "current")
    s = step(tu, sid, {"answers": {"k1": "a"}, "text": "$3/60$"})                    # wrong -> remediation, no mastery
    assert s["messages"][-2]["grades"]["k1"]["correct"] is False
    last = s["messages"][-1]
    assert last["chunk"] == "c1" and last["blocks"][-1]["id"] == "k1r" and s["done"] == 0
    assert {n["id"]: n["status"] for n in s["map"]["nodes"]}["conditional"] == "learning"
    s = step(tu, sid, {"answers": {"k1r": "a"}, "text": "$16/40$"})                  # retry right -> chunk 2
    last = s["messages"][-1]
    assert last["chunk"] == "c2" and last["blocks"][0]["md"].startswith("That's it") and last["blocks"][-1]["id"] == "k2"
    assert [b["type"] for b in last["blocks"]][-3:] == ["recall", "map", "check"]
    by = {n["id"]: n for n in s["map"]["nodes"]}
    assert by["conditional"]["status"] == "mastered" and by["conditional"]["mastered_in"] == "c2"
    assert [c["status"] for c in s["plan"]["chunks"]][:2] == ["done", "current"] and (s["done"], s["total"]) == (1, 5)
    assert len(s["recall"]) == 3 and s["recall"][0]["prompt_html"] and s["glossary"][0]["definition_html"]
    assert s["usage"]["turns"] == 5 and s["usage"]["tokens_in"] > 0
    journal = (tmp_path / "work" / "general" / "sessions" / sid / "run" / "journal.jsonl").read_text().splitlines()
    agents = [json.loads(x) for x in journal if '"kind": "agent"' in x]
    assert len(agents) == 5 and {a["role"] for a in agents} == {"general-tutor"} and agents[0]["tier"] == "mid" and agents[1]["tier"] == "frontier"
    assert all(r.cwd == tmp_path / "cwd" for r in tu.adapter.requests)
    assert tu.list()[0]["id"] == sid and tu.list()[0]["done"] == 1


def test_failed_turn_then_resend_replaces_the_unanswered_turn(tmp_path):
    tu = make_tutor(tmp_path)
    sid = session_at(tu, "c1")["id"]
    n = len(tu.get(sid)["messages"])
    s = step(tu, sid, {"text": "make this fail please"})
    assert s["error"]["message"].startswith("mock:") and len(s["messages"]) == n + 1 and s["messages"][-1]["role"] == "learner"
    s = step(tu, sid, {"text": "make this fail please"})                           # Retry: same learner turn, replaced
    assert s["error"] is None and len(s["messages"]) == n + 2 and [m["role"] for m in s["messages"][-2:]] == ["learner", "tutor"]
    assert s["usage"]["turns"] == 5                                                  # interview, plan, c1, the failure, the retry


def test_stop_discards_the_late_result_and_busy_is_409(tmp_path):
    tu = make_tutor(tmp_path, delay=0.4)
    s = tu.create("Bayes' theorem")
    sid = s["id"]
    with pytest.raises(T.Busy):
        tu.send(sid, {"text": "hello?"})
    s = tu.stop(sid)
    assert s["pending"] is None
    assert tu.wait(sid, 5)
    s = tu.get(sid)
    assert [m["role"] for m in s["messages"]] == ["learner"] and s["error"] is None and s["pending"] is None
    s = tu.send(sid, {"text": "Bayes' theorem"})                                    # Send it again: replaces the topic turn
    assert len(s["messages"]) == 1 and s["pending"]
    assert tu.wait(sid, 5) and tu.get(sid)["messages"][-1]["stage"] == "interview"


def test_unknown_session_and_unusable_adapter(tmp_path):
    class Unavailable(AgentAdapter):
        name = "nope"

        def __init__(self):
            self.profile = config.Profile("nope", "mock")

        def available(self):
            return False, "not installed"

    tu = make_tutor(tmp_path, adapter=Unavailable())
    with pytest.raises(T.AdapterUnavailable):
        tu.create("x")
    for bad in ("nope-abcdef", "../../etc"):
        with pytest.raises(T.NotFound):
            tu.get(bad)
        with pytest.raises(T.NotFound):
            tu.stop(bad)


def test_general_claude_adapter_is_lean_and_the_shared_profile_untouched():
    base = CFG.profile("claude")
    before = json.dumps(base.options, sort_keys=True)
    ad = T.make_adapter(CFG, "claude")
    argv = ad.argv(AgentRequest(prompt="p", system="ROLE", role=T.ROLE, schema=T.SCHEMA))
    assert argv[argv.index("--system-prompt") + 1] == "ROLE" and "--append-system-prompt" not in argv
    assert {"--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands"} <= set(argv)
    assert json.dumps(CFG.profile("claude").options, sort_keys=True) == before
    plain = ClaudeAdapter(base, CFG).argv(AgentRequest(prompt="p", system="ROLE"))
    assert "--append-system-prompt" in plain and "--system-prompt" not in plain and "--strict-mcp-config" not in plain
    assert not T.neutral_cwd({"cwd": ""}).resolve().is_relative_to(ROOT)


# =========================================================================== HTTP
def _call(base: str, path: str, body=None, raw: bytes | None = None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(base + path, data=data, method="POST" if data is not None else "GET", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


@pytest.fixture
def api(tmp_path):
    httpd, tu = server.build("127.0.0.1", 0, tmp_path / "work", adapter=mock(0.3), log=False)
    tu.cwd = tmp_path / "cwd"
    tu.prefetch = False                    # the turn-by-turn path (Stop discards a late turn); the advance test turns it on
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", tu
    httpd.shutdown()
    httpd.server_close()


def _poll(base: str, sid: str) -> dict:
    t0 = time.time()
    while time.time() - t0 < 8:
        st, j = _call(base, f"/api/sessions/{sid}")
        assert st == 200
        if j["session"]["pending"] is None:
            return j["session"]
        time.sleep(0.05)
    raise AssertionError("turn never finished")


def test_http_api_round_trip(api):
    base, tu = api
    st, h = _call(base, "/api/health")
    assert st == 200 and h["app"] == "learner-general" and h["adapter"] == "mock" and h["demo_only"] is False
    assert len(h["catalog"]) == len(catalog.TOOLS) and [g["key"] for g in h["groups"]] == ["see", "connect", "do", "keep"] and h["research_url"]
    assert h["projects_url"].startswith("http://127.0.0.1:") and h["projects_url"].endswith("/")      # the third switcher link
    assert {"model", "tier", "effort"} <= set(h)
    with urllib.request.urlopen(base + "/", timeout=5) as r:
        assert b"<html" in r.read().lower()
    with urllib.request.urlopen(base + "/static/general.js", timeout=5) as r:
        assert r.status == 200 and "javascript" in r.headers["Content-Type"]
    st, j = _call(base, "/api/sessions", {"topic": "Bayes' theorem"})
    assert st == 201 and j["session"]["pending"]["phase"]
    sid = j["session"]["id"]
    assert _call(base, f"/api/sessions/{sid}/messages", {"text": "hi"})[0] == 409
    s = _poll(base, sid)
    assert s["stage"] == "interview" and s["done"] == 0 and any(b.get("id") == "tools" for b in s["messages"][1]["blocks"])
    st, j = _call(base, f"/api/sessions/{sid}/messages", {"answers": INTERVIEW_ANSWERS, "text": "answers"})
    assert st == 200 and j["session"]["pending"]
    assert _poll(base, sid)["stage"] == "plan"
    st, j = _call(base, f"/api/sessions/{sid}/messages", {"text": "Looks good — start"})
    st, j = _call(base, f"/api/sessions/{sid}/stop", {})
    assert st == 200 and j["session"]["pending"] is None
    time.sleep(0.5)
    assert _call(base, f"/api/sessions/{sid}")[1]["session"]["messages"][-1]["role"] == "learner"     # the late chunk 1 was discarded
    st, j = _call(base, "/api/sessions")
    assert st == 200 and j["sessions"][0]["id"] == sid and j["sessions"][0]["total"] == 5
    # errors
    assert _call(base, "/api/sessions", {"topic": " "})[0] == 400
    assert _call(base, "/api/sessions", raw=b"{nope")[0] == 400
    assert _call(base, "/api/sessions", raw=b"[1]")[0] == 400
    assert _call(base, f"/api/sessions/{sid}/messages", {"answers": "x"})[0] == 400
    assert _call(base, f"/api/sessions/{sid}/messages", {"text": "x" * 5000})[0] == 400
    assert _call(base, f"/api/sessions/{sid}/messages", raw=b'{"text": "' + b"x" * (300 * 1024) + b'"}')[0] == 413
    assert _call(base, "/api/sessions/nope-abcdef")[0] == 404
    assert _call(base, "/api/sessions/..%2F..%2Fetc")[0] == 404
    assert _call(base, "/api/sessions/nope-abcdef/messages", {"text": "x"})[0] == 404
    assert _call(base, f"/api/sessions/{sid}/frobnicate", {})[0] == 404
    assert _call(base, "/api/nope")[0] == 404
    assert _call(base, "/static/../../../learner.toml")[0] == 404
    # delete
    assert _call(base, f"/api/sessions/{sid}/delete", {}) == (200, {"ok": True})
    assert _call(base, f"/api/sessions/{sid}")[0] == 404
    assert _call(base, "/api/sessions")[1]["sessions"] == []


def test_http_health_is_demo_only_when_the_adapter_cannot_run(tmp_path):
    class Unavailable(AgentAdapter):
        name = "claude"

        def __init__(self):
            self.profile = config.Profile("claude", "claude", {"fast": "", "mid": "sonnet", "frontier": ""})

        def available(self):
            return False, "`claude` not on PATH"

    httpd, _ = server.build("127.0.0.1", 0, tmp_path / "work", adapter=Unavailable(), log=False)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        st, h = _call(base, "/api/health")
        assert st == 200 and h["demo_only"] is True and "not on PATH" in h["reason"]
        assert _call(base, "/api/sessions", {"topic": "x"})[0] == 503
        assert _call(base, "/api/sessions") == (200, {"sessions": []})
    finally:
        httpd.shutdown()
        httpd.server_close()


# =========================================================================== review fixes (security + merge guards)
SVG_ATTACKS = ['<svg><image href="x"/onerror="fetch(\'/api/sessions\')"/></svg>', "<svg/onload=alert(1)>",
               "<svg><a href=javascript:alert(1)><text>x</text></a></svg>", '<svg><a href="&#106;avascript:alert(1)">y</a></svg>',
               '<svg><set attributeName="href" to="javascript:alert(1)"/></svg>', "<svg><script>alert(1)",
               "<svg><foreignObject><div><img src=x onerror=alert(1)></div></foreignObject><circle r='2'/></svg>",
               '<svg><style>*{}</style><rect style="fill:url(http://x.example/a)"/><rect fill="url(  javascript:x)"/></svg>',
               '<svg><use href="http://x.example/s.svg#a"/><animate attributeName="href" values="javascript:alert(1)"/></svg>',
               "<svg><g><rect></svg><script>alert(1)</script>", '<svg><image href="data:image/svg+xml;base64,PHN2Zz4="/></svg>']


def test_sanitize_svg_rebuilds_from_an_allowlist():
    for p in SVG_ATTACKS:
        out = T.view.sanitize_svg(p)
        low = out.lower()
        assert out.startswith("<svg") and out.endswith("</svg>"), (p, out)
        for bad in ("onerror", "onload", "javascript", "<script", "<set", "<animate", "foreignobject", "<style", "http:", "data:image/svg", "<a "):
            assert bad not in low, (p, out)
    assert "<circle r=\"2\" />" in T.view.sanitize_svg(SVG_ATTACKS[6])             # unclosed html inside a dropped element
    good = ('<?xml version="1.0"?><svg viewBox="0 0 10 10" xmlns="http://www.w3.org/2000/svg"><defs><linearGradient id="g">'
            '<stop offset="0" stop-color="var(--accent)"/></linearGradient></defs><rect fill="url(#g)" width="5"/>'
            '<text x="1">a &lt; b &amp; c</text><use href="#g"/><image href="data:image/png;base64,AAAA"/></svg>')
    out = T.view.sanitize_svg(good)
    assert out.startswith('<svg viewBox="0 0 10 10"') and "<linearGradient id=\"g\">" in out and 'fill="url(#g)"' in out
    assert "a &lt; b &amp; c" in out and 'href="#g"' in out and 'href="data:image/png;base64,AAAA"' in out and 'stop-color="var(--accent)"' in out
    assert T.view.sanitize_svg("<div><svg></svg></div>") == "" and T.view.sanitize_svg("") == ""


def test_merge_takes_stage_and_chunk_from_the_directive(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "plan")
    T.merge(s, _turn(stage="done", chunk="c3"), {"kind": "plan-reply", "stage": "plan"}, "t1")       # a reply to the plan: never done
    assert s["stage"] == "plan" and "chunk" not in s["messages"][-1] and {c["status"] for c in s["plan"]["chunks"]} == {"upcoming"}
    T.merge(s, _turn(stage="teach", chunk="c4"), {"kind": "plan-reply", "stage": "plan"}, "t2")      # it may begin, with the first chunk only
    assert (s["stage"], s["messages"][-1]["chunk"]) == ("teach", "c1")
    s = session_at(tu, "c1")
    for ctx in ({"kind": "question", "chunk": "c1"}, {"kind": "profile", "chunk": "c1"}, {"kind": "check", "verdict": "right-stay", "chunk": "c1"}):
        T.merge(s, _turn(stage="done", chunk="c3"), dict(ctx, stage="teach"), "t3")
        assert (s["stage"], s["messages"][-1]["chunk"]) == ("teach", "c1"), ctx
    assert [c["status"] for c in s["plan"]["chunks"]][:3] == ["current", "upcoming", "upcoming"]
    T.merge(s, _turn(chunk="c4"), {"kind": "teach", "chunk": "c2"}, "t4")                               # told c2: not c4
    assert s["messages"][-1]["chunk"] == "c2"
    T.merge(s, _turn(stage="done", chunk="c4"), {"kind": "text-check", "check": "k2", "chunk": "c2"}, "t5")
    assert (s["stage"], s["messages"][-1]["chunk"]) == ("teach", "c2")                                  # done refused, c4 refused
    T.merge(s, _turn(chunk="c3"), {"kind": "text-check", "check": "k2", "chunk": "c2"}, "t6")
    assert s["messages"][-1]["chunk"] == "c2"                                                           # a text check never moves on
    moved = {"kind": "check", "check": "k1", "verdict": "wrong", "advance": "yes", "chunk": "c3"}
    T.merge(s, _turn(chunk="c3"), moved, "t6b")                                                         # wrong, but they chose to
    assert s["messages"][-1]["chunk"] == "c3"                                                           # move on: the next chunk
    T.merge(s, _turn(chunk="c3"), dict(moved, chunk="c4"), "t6c", ahead=True)                          # written ahead: exactly the
    assert s["messages"][-1]["chunk"] == "c4"                                                           # chunk it is for, never put
    s2 = session_at(tu, "interview")
    s2["messages"].append({"role": "learner", "answers": dict(INTERVIEW_ANSWERS)})
    plan = {"type": "plan", "chunks": [{"id": "c1", "title": "One", "goal": "g", "minutes": 3}]}
    T.merge(s2, _turn(stage="interview", blocks=[plan]), {"kind": "plan"}, "t7")                       # a plan landed: stage plan
    assert s2["stage"] == "plan" and s2["plan"]["chunks"][0]["status"] == "upcoming"


def test_a_text_check_never_wraps_up_even_on_the_last_chunk(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c2")
    T.merge(s, _turn(stage="done", chunk="c2"), {"kind": "text-check", "check": "k2", "chunk": "c2"}, "t1")
    assert s["stage"] == "teach" and [c["status"] for c in s["plan"]["chunks"]][:2] == ["done", "current"]


def test_free_text_after_the_interview_answers_still_leads_to_a_plan(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "interview")
    assert _ctx(s, {"text": "can we do it with dice?"})[0]["kind"] == "interview-reply"          # nothing answered yet
    s = session_at(tu, "interview")
    _ctx(s, {"answers": INTERVIEW_ANSWERS, "text": "answers"})
    T.merge(s, _turn(stage="interview", blocks=[{"type": "markdown", "md": "What do you mean by intuition?"}]), {"kind": "plan", "followup": "yes"}, "t1")
    assert not T.plan_chunks(s)                                                                   # no usable plan came back
    ctx, msg = _ctx(s, {"text": "pictures, not formulas"})
    assert (ctx["kind"], ctx["followup"]) == ("plan", "no")
    d = T.directive(s, ctx, msg)
    assert "plan now" in d and "in their own words" in d and "Do not plan" not in d


def test_wrong_or_right_answer_to_an_older_check_does_not_rewind(tmp_path):
    tu = make_tutor(tmp_path)
    sid = session_at(tu, "c1")["id"]
    s = step(tu, sid, {"text": "Continue"})                                                        # past k1 without answering it
    assert s["messages"][-1]["chunk"] == "c2"
    ctx, msg = _ctx(tu.store.load(sid), {"answers": {"k1": "a"}})
    assert (ctx["kind"], ctx["verdict"], ctx["chunk"], ctx["from"]) == ("check", "wrong", "c2", "c1")
    assert "from an earlier chunk (c1)" in T.directive(tu.store.load(sid), ctx, msg)
    s = step(tu, sid, {"answers": {"k1": "a"}, "text": "$3/60$"})
    assert s["messages"][-1]["chunk"] == "c2" and [c["status"] for c in s["plan"]["chunks"]][:3] == ["done", "current", "upcoming"]
    s = step(tu, sid, {"answers": {"k1": "b"}, "text": "$3/27$"})                                 # right, but from c1: right-stay
    last = s["messages"][-1]
    assert last["chunk"] == "c2" and last["blocks"][0]["md"].startswith("Right") and "Not quite" not in json.dumps(last)
    assert {n["id"]: n["status"] for n in s["map"]["nodes"]}["conditional"] == "mastered"
    assert T.classify(tu.store.load(sid), {"text": "Continue"})["chunk"] == "c3"


def test_text_check_through_the_real_tutor(tmp_path):
    tu = make_tutor(tmp_path)
    sid = session_at(tu, "c2")["id"]
    s = step(tu, sid, {"answers": {"k2": "because the disease is rare"}, "text": "because the disease is rare"})
    assert s["error"] is None and s["messages"][-1]["chunk"] == "c2" and s["stage"] == "teach"     # judged in place
    assert s["messages"][-2]["answers"] == {"k2": "because the disease is rare"} and "grades" not in s["messages"][-2]


def test_first_turn_keeps_no_plan_or_check_and_the_answers_then_plan(tmp_path):
    s = store.new_session("t-abcdef", "x")
    s["messages"].append({"role": "learner", "text": "x"})
    plan = {"type": "plan", "chunks": [{"id": "c1", "title": "One", "goal": "g", "minutes": 3}]}
    check = {"type": "check", "id": "k1", "mode": "text", "prompt": "Why?"}
    probe = {"type": "question", "id": "probe", "mode": "text", "prompt": "In your words?"}
    m = T.merge(s, _turn(stage="interview", blocks=[{"type": "markdown", "md": "Hi"}, probe, plan, check]), {"kind": "interview"}, "t1")
    assert not T.plan_chunks(s) and not any(b["type"] in ("plan", "check") for b in m["blocks"])
    ctx, msg = _ctx(s, {"answers": {"probe": "my words", "time": "1h"}})
    assert ctx["kind"] == "plan" and s["profile"]["probe"] == "my words"


def test_question_ids_never_take_a_check_id():
    used = {"k1", "goal", "probe"}
    q = lambda i: {"type": "question", "id": i, "mode": "text", "prompt": "?"}
    out = T.clean_blocks([q("k1"), q("goal"), q("probe")], used_ids=set(used), first=False)
    assert [b["id"] for b in out] == ["k1-2", "goal-2", "probe-2"]                     # after the plan: unique everywhere
    out = T.clean_blocks([q("k1"), q("goal")], used_ids=set(used), first=False, interviewing=True)
    assert [b["id"] for b in out] == ["k1-2", "goal"]                                   # an interview key re-asked before the plan
    out = T.clean_blocks([q("x"), {"type": "check", "id": "x", "mode": "text", "prompt": "?"}], used_ids=set(), first=False)
    assert [b["id"] for b in out] == ["x", "x-2"]                                       # a check never shares a question's id


def test_agent_file_command_profiles_get_the_role_prompt_in_the_message():
    prof = CFG.profile("opencode")
    assert prof.kind == "command" and prof.options.get("system_prompt") == "agent"
    before = json.dumps(prof.options, sort_keys=True)
    ad = T.make_adapter(CFG, "opencode")
    assert ad.profile.options["system_prompt"] == "prepend"                             # the neutral cwd has no .opencode/agent/
    assert json.dumps(CFG.profile("opencode").options, sort_keys=True) == before


def test_delete_during_a_running_turn_leaves_no_ghost_and_no_traceback(tmp_path, capfd):
    tu = make_tutor(tmp_path, delay=0.3)
    sid = tu.create("Bayes' theorem")["id"]
    time.sleep(0.1)
    assert tu.delete(sid)
    assert tu.wait(sid, 5)
    assert not (tu.store.sessions / sid).exists() and tu.list() == []
    assert "Traceback" not in capfd.readouterr().err


def _raw(base: str, method: str, path: str, body: bytes = b"", headers: dict | None = None):
    import http.client
    host, port = base.split("//")[1].split(":")
    c = http.client.HTTPConnection(host, int(port), timeout=10)
    c.putrequest(method, path, skip_host=True)
    hd = {"Host": f"{host}:{port}", "Content-Length": str(len(body)), **(headers or {})}
    for k, v in hd.items():
        if v is not None:
            c.putheader(k, v)
    c.endheaders(body)
    r = c.getresponse()
    out = r.status, json.loads(r.read() or b"{}")
    c.close()
    return out


def test_http_refuses_foreign_host_origin_and_content_type(api):
    base, tu = api
    port = base.rsplit(":", 1)[1]
    js = {"Content-Type": "application/json"}
    topic = json.dumps({"topic": "x"}).encode()
    assert _raw(base, "GET", "/api/sessions", headers={"Host": f"evil.example:{port}"})[0] == 403        # DNS rebinding
    assert _raw(base, "POST", "/api/sessions", topic, {**js, "Host": "evil.example"})[0] == 403
    assert _raw(base, "POST", "/api/sessions", topic, {**js, "Origin": "http://evil.example"})[0] == 403  # cross-site page
    assert _raw(base, "POST", "/api/sessions", topic, {"Content-Type": "text/plain"})[0] == 415             # no-cors simple POST
    assert _raw(base, "POST", "/api/sessions", topic)[0] == 415
    assert tu.list() == []                                                                                   # none of those started a turn
    assert _raw(base, "GET", "/api/health", headers={"Host": f"localhost:{port}"})[0] == 200
    st, j = _raw(base, "POST", "/api/sessions", topic, {**js, "Origin": f"http://localhost:{port}"})
    assert st == 201 and tu.wait(j["session"]["id"], 5)


def test_http_traversal_and_concurrent_posts(api):
    base, tu = api
    for p in ("/static/%2e%2e%2f%2e%2e%2f%2e%2e%2flearner.toml", "/static/..%2f..%2f..%2flearner.toml", "/assets/%2e%2e/cli.py",
              "/static/%2e%2e%5c%2e%2e%5ccli.py", "/assets/..%2F..%2Fpyproject.toml"):
        assert _raw(base, "GET", p)[0] == 404, p
    st, j = _call(base, "/api/sessions", {"topic": "Bayes' theorem"})
    sid = j["session"]["id"]
    _poll(base, sid)
    codes, go = [], threading.Barrier(2)

    def post():
        go.wait()
        codes.append(_call(base, f"/api/sessions/{sid}/messages", {"text": "hello"})[0])
    ths = [threading.Thread(target=post) for _ in range(2)]
    for t in ths:
        t.start()
    for t in ths:
        t.join(10)
    assert sorted(codes) == [200, 409]
    s = _poll(base, sid)
    assert [m["role"] for m in s["messages"]].count("learner") == 2                    # the topic + exactly one "hello"


def test_claude_api_errors_are_not_labelled_success(monkeypatch):
    import subprocess as sp
    from harness.adapters import claude as cl
    env = {"type": "result", "subtype": "success", "is_error": True, "result": "API Error: 403 oauth_not_allowed_for_organization"}
    monkeypatch.setattr(cl.subprocess, "run", lambda *a, **k: sp.CompletedProcess(a, 1, stdout=json.dumps(env), stderr=""))
    r = ClaudeAdapter(CFG.profile("claude"), CFG).run(AgentRequest(prompt="p", system="ROLE"))
    assert not r.ok and r.error == "API Error: 403 oauth_not_allowed_for_organization"
    monkeypatch.setattr(cl.subprocess, "run", lambda *a, **k: sp.CompletedProcess(a, 1, stdout=json.dumps({**env, "subtype": "error_max_turns", "result": ""}), stderr=""))
    assert ClaudeAdapter(CFG.profile("claude"), CFG).run(AgentRequest(prompt="p")).error == "error_max_turns: claude reported an error"


# =========================================================================== tuning round 1 (judged real sessions)
def test_a_question_while_a_check_is_open_asks_that_check_again(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c1")                                          # chunk 1 ends with k1, unanswered
    assert T.open_check(s)["id"] == "k1"
    ctx, msg = _ctx(s, {"text": "Explain it differently"})
    assert (ctx["kind"], ctx["open"]) == ("question", "k1") and "open=k1" in T.tag(ctx)
    d = T.directive(s, ctx, msg)
    assert "Check k1" in d and "still unanswered" in d and "add no check of your own" in d
    own = {"type": "check", "id": "k9", "mode": "single", "prompt": "new?", "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}], "answer": "a"}
    node = {"id": "conditional", "label": "Conditional", "kind": "concept", "status": "mastered", "summary": "s"}
    m = T.merge(s, _turn(chunk="c1", blocks=[{"type": "markdown", "md": "Another angle."}, own], map_nodes=[node]), ctx, "t1")
    last, k1 = m["blocks"][-1], T.checks_in(s)["k1"]
    assert last["type"] == "check" and last["id"] == "k2" and last["again"] == "k1" and "k9" not in T.checks_in(s)
    assert (last["prompt"], last["answer"], last["options"]) == (k1["prompt"], k1["answer"], k1["options"])
    assert {n["id"]: n["status"] for n in s["map"]["nodes"]}["conditional"] != "mastered"       # nothing mastered meanwhile
    assert T.open_check(s)["id"] == "k2"
    ctx, _ = _ctx(s, {"answers": {"k1": k1["answer"]}})                # answering the original closes the copy too
    assert ctx["verdict"] == "right" and T.open_check(s) is None
    s = session_at(tu, "c1")
    _ctx(s, {"answers": {"k1": "a"}})
    T.merge(s, _turn(chunk="c1", blocks=[{"type": "markdown", "md": "x"}]), {"kind": "check", "verdict": "wrong", "chunk": "c1"}, "t2")
    ctx, msg = _ctx(s, {"text": "why?"})                                # answered, and the remediation asked no new check
    assert "open" not in ctx and "still unanswered" not in T.directive(s, ctx, msg)


def test_prompt_lists_kinds_relations_and_cards_and_settles_the_interview(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c2")
    ctx, msg = _ctx(s, {"text": "why?"})
    p = T.build_prompt(s, ctx, msg)
    n = s["map"]["nodes"][0]
    assert f'{n["id"]} "{n["label"]}" {n["kind"]} {n["status"]}' in p
    e = s["map"]["edges"][0]
    assert f'{e["source"]} -> {e["target"]} ({e["kind"]}: {e["relation"]}; ' in p
    assert "## Flashcards so far" in p and f'- r1: {T._cut(s["recall"][0]["prompt"], 90)}' in p
    assert "Tutor (interview): [asked goal, level, probe, tools, time; the answers are in the learner profile]" in p
    assert "Learner: [answered the interview; see the learner profile]" in p and "[question goal (single)" not in p
    s0 = store.new_session("sky-abcdef", "Why the sky is blue")
    s0["messages"].append({"role": "learner", "text": "Why the sky is blue"})
    p0 = T.build_prompt(s0, T.classify(s0, s0["messages"][-1]), s0["messages"][-1])
    assert "Answer their latest turn first" not in p0 and "at most 6 words" in p0


def test_directive_wording_matches_the_role_prompt(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "interview")
    ctx, msg = _ctx(s, {"answers": {**INTERVIEW_ANSWERS, "time": "15m"}, "text": "…"})
    d = T.directive(s, ctx, msg)
    assert "one to go deeper" in d and "make it shorter" not in d and "no praise" in d
    s = session_at(tu, "interview")
    ctx, msg = _ctx(s, {"answers": INTERVIEW_ANSWERS, "text": "…"})
    assert "one to make it shorter" in T.directive(s, ctx, msg)
    assert "2–4 concrete things they can now do" in T.directive(s, {"kind": "wrapup", "chunk": "c5"}, {})


def test_plan_remediation_and_wrapup_directives_agree_with_the_role_prompt(tmp_path):
    # round 3: the plan directive said "one sentence" while the role prompt allows two (40 words), the wrong-check
    # directive asked for an analogy and a picture where the prompt says one angle, and the cheat sheet added new facts
    role = (Path(__file__).resolve().parents[1] / "harness/agents/general-tutor.md").read_text()
    tu = make_tutor(tmp_path)
    s = session_at(tu, "interview")
    ctx, msg = _ctx(s, {"answers": INTERVIEW_ANSWERS, "text": "…"})
    d = T.directive(s, ctx, msg)
    assert "one or two sentences (at most 40 words, no praise)" in d and "Say in one sentence" not in d
    assert "one or two sentences (at most 40 words, no praise)" in role
    s = session_at(tu, "c1")
    ctx, msg = _ctx(s, {"answers": {"k1": "a"}, "text": "3/60"})
    d = T.directive(s, ctx, msg)
    assert "one new angle" in d and "not both" in d and "not the same check with new numbers" in d
    assert "one new angle" in role and "not both" in role and "renumbered" in role
    w = T.directive(s, {"kind": "wrapup", "chunk": "c5"}, {})
    assert "the session taught (nothing new)" in w and "the session taught\n(nothing new)" in role


def test_node_kind_is_fixed_once_set_and_the_map_note_names_each_node_once(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c1")
    n = s["map"]["nodes"][0]
    other = next(k for k in T.NODE_KINDS if k != n["kind"])
    T.merge(s, _turn(chunk="c1", map_nodes=[{**n, "kind": other, "summary": "changed"}]), {"kind": "question", "chunk": "c1"}, "t1")
    after = {x["id"]: x for x in s["map"]["nodes"]}[n["id"]]
    assert after["kind"] == n["kind"] and after["summary"] == "changed"
    s["map"]["nodes"] += [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]
    assert T._map_note(s, ["a", "b"], ["a"]) == "*A* mastered; added *B*."


def test_directive_quotes_latex_as_written_and_points_down_to_the_open_check(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c1")
    latex = r"What does $B = \begin{pmatrix} 0 & -1 \\ 1 & 0 \end{pmatrix}$ do?"
    next(b for m in s["messages"] for b in m.get("blocks") or [] if b.get("id") == "k1")["prompt"] = latex
    ctx, msg = _ctx(s, {"text": "Explain it differently"})
    d = T.directive(s, ctx, msg)                                       # the open-check note, as the history shows it
    assert latex in d and r"\\begin" not in d
    assert "right below your answer" in d and "no hint at its answer" in d and "above" not in d
    k1 = T.checks_in(s)["k1"]
    ctx, msg = _ctx(s, {"answers": {"k1": k1["answer"]}})
    d = T.directive(s, ctx, msg)
    assert latex in d and r"\\end" not in d and "do not restate it" in d
    assert T._q('a\n  "b"') == '"a "b""'


def test_prompt_lists_each_card_with_its_answer(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c2")
    s["recall"].append({"id": "r9", "kind": "why", "prompt": "Why is A − λI singular?", "answer": "It sends a nonzero eigenvector to 0. " * 6})
    ctx, msg = _ctx(s, {"text": "why?"})
    p = T.build_prompt(s, ctx, msg)
    c = s["recall"][0]
    assert "one card per fact" in p and f'- {c["id"]}: {T._cut(c["prompt"], 90)} → {T._cut(c["answer"], 80)}' in p
    line = next(x for x in p.splitlines() if x.startswith("- r9: "))
    assert line.endswith(" …") and len(line.split(" → ")[1]) <= 80


def test_mastery_directives_ask_for_evidence(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "interview")
    ctx, msg = _ctx(s, {"answers": INTERVIEW_ANSWERS, "text": "…"})
    assert "never a self-report or a hedged guess" in T.directive(s, ctx, msg)
    w = T.directive(s, {"kind": "wrapup", "chunk": "c5"}, {})
    assert "only what a check or teach-back confirmed" in w and "no map node or glossary entry for what to learn next" in w


def test_front_end_renders_titles_reasks_and_svg_text_as_the_prompt_expects():
    root = Path(__file__).resolve().parents[1] / "harness"
    js = (root / "general/static/general.js").read_text()
    css = (root / "general/static/general.css").read_text()
    assert 'h("h4", { class: "ws-title", html: mdInline(title) })' in js            # $…$ in a steps title reaches KaTeX
    assert "askedAgain: function" in js and "Asked again below" in js                 # the re-asked original is not live
    assert "All done, about" in js                                                    # not "About 0 of 15 minutes to go"
    wt = next(x for x in css.splitlines() if x.startswith(".wgt-title {"))
    assert "nowrap" not in wt and "ellipsis" not in wt                                # widget titles wrap on a phone
    assert "text.d-text:not([font-size]) { font-size: 18px; }" in css and ".d-muted { fill: var(--surface-2)" in css
    style = (root / "assets/style.css").read_text()
    assert ".d-text:not([font-size]) { font-size: 13px; }" in style and "font-size: 13px; }" not in style.split(".d-text {")[1].split("\n")[0]



# =========================================================================== review fixes (final pass)
@pytest.mark.parametrize("text", ["Don't move on yet, I'm confused", "I'm not ready to continue", "next time use smaller numbers",
                                  "Next: a harder example", "wait, continue in a minute", "Before we continue, one more example",
                                  "I don’t see it, can we keep going slower", "Please continue explaining this chunk in much more detail with another worked example"])
def test_a_negated_or_embedded_go_ahead_stays_on_the_chunk(tmp_path, text):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c1")
    ctx = T.classify(s, {"text": text})
    assert ctx["kind"] == "question" and ctx["chunk"] == "c1", (text, ctx)


@pytest.mark.parametrize("text", ["Continue", "I see it — continue", "Continue to chunk 2", "next", "Next please", "ok, move on", "Keep going!"])
def test_a_plain_go_ahead_still_moves_on(tmp_path, text):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c1")
    ctx = T.classify(s, {"text": text})
    assert (ctx["kind"], ctx["chunk"]) == ("teach", "c2"), (text, ctx)


@pytest.mark.parametrize("text,kind", [("Looks good — start", "teach"), ("Let's go", "teach"), ("ready", "teach"),
                                       ("don't start yet", "plan-reply"), ("I'm not ready", "plan-reply"),
                                       ("wait, not ready yet", "plan-reply"), ("start, but shorter", "plan-reply")])
def test_the_plan_starts_only_on_a_plain_go_ahead(tmp_path, text, kind):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "plan")
    assert T.classify(s, {"text": text})["kind"] == kind, text


def test_an_older_text_check_judges_where_the_learner_is_and_never_skips(tmp_path):
    tu = make_tutor(tmp_path)
    sid = session_at(tu, "c2")["id"]
    st = tu.store.load(sid)                                                          # past the text check k2, unanswered
    st["messages"].append({"id": "u9", "role": "learner", "text": "Continue"})
    T.merge(st, _turn(chunk="c3"), {"kind": "teach", "chunk": "c3"}, "t8")            # (the mock's script ends at c2)
    tu.store.save(st)
    assert st["messages"][-1]["chunk"] == "c3"
    ctx, msg = _ctx(tu.store.load(sid), {"answers": {"k2": "because it is rare"}})
    assert (ctx["kind"], ctx["chunk"], ctx.get("stay"), ctx.get("from"), ctx.get("next")) == ("text-check", "c3", "yes", "c2", None)
    d = T.directive(tu.store.load(sid), ctx, msg)
    assert "earlier chunk (c2)" in d and 'stay on chunk "c3"' in d and "teach the next chunk" not in d
    s = step(tu, sid, {"answers": {"k2": "because it is rare"}, "text": "because it is rare"})
    assert s["messages"][-1]["chunk"] == "c3" and [c["status"] for c in s["plan"]["chunks"]][:4] == ["done", "done", "current", "upcoming"]
    st = tu.store.load(sid)                                                          # a model that moves on anyway is overruled
    T.merge(st, _turn(chunk="c4"), {**ctx}, "t9")
    assert st["messages"][-1]["chunk"] == "c3" and st["stage"] == "teach"


def test_a_text_check_answered_after_the_wrap_up_keeps_the_session_done(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c2")
    T.merge(s, _turn(stage="done", chunk="c2"), {"kind": "wrapup", "stage": "done", "chunk": "c2"}, "tw")
    assert s["stage"] == "done"
    ctx, msg = _ctx(s, {"answers": {"k2": "no idea"}})
    assert (ctx["kind"], ctx["stage"], ctx.get("stay")) == ("text-check", "done", "yes") and "from" not in ctx
    assert "already wrapped up" in T.directive(s, ctx, msg)
    T.merge(s, _turn(stage="teach", chunk="c2"), ctx, "tx")                          # "wrong or partial -> teach" refused
    assert s["stage"] == "done" and all(c["status"] == "done" for c in s["plan"]["chunks"])


class _SlowAdapter(AgentAdapter):
    """A call that runs until it is cancelled (or 30 s): what a stopped real CLI call looks like to the semaphore."""
    name = "slow"
    supports_structured_output = True

    def __init__(self):
        super().__init__(CFG.profile("mock"), CFG)
        self.inner = mock()
        self.cancelled = 0

    def run(self, req: AgentRequest) -> AgentResult:
        if "kind=interview " in req.prompt and "slow-topic" in req.prompt:
            if req.cancel is not None and req.cancel.wait(30):
                self.cancelled += 1
                return AgentResult(ok=False, error="cancelled")
        return self.inner.run(req)


def test_stop_cancels_the_call_and_frees_its_slot(tmp_path):
    ad = _SlowAdapter()
    tu = Tutor(CFG, tmp_path / "work", adapter=ad, cwd=tmp_path / "cwd", log=False)
    tu.sem = threading.BoundedSemaphore(1)                                         # one slot: a held one would block B
    a = tu.create("slow-topic")["id"]
    time.sleep(0.2)
    tu.stop(a)
    assert tu.wait(a, 5) and ad.cancelled == 1                                       # the call itself ended, not just the UI
    tu.send(a, {"text": "slow-topic"})                                               # re-send, stop again
    time.sleep(0.2)
    tu.stop(a)
    assert tu.wait(a, 5) and ad.cancelled == 2
    t0 = time.time()
    b = tu.create("Bayes' theorem")["id"]
    assert tu.wait(b, 5) and time.time() - t0 < 3
    assert tu.get(b)["messages"][-1]["stage"] == "interview"
    sa = tu.get(a)
    assert sa["pending"] is None and sa["error"] is None and [m["role"] for m in sa["messages"]] == ["learner"]


def test_mock_delay_ends_on_cancel(tmp_path):
    tu = make_tutor(tmp_path, delay=10)
    sid = tu.create("Bayes' theorem")["id"]
    time.sleep(0.1)
    t0 = time.time()
    tu.stop(sid)
    assert tu.wait(sid, 3) and time.time() - t0 < 3


def test_sanitize_svg_keeps_nothing_that_loads_and_nothing_inside_desc_or_title():
    attacks = ['<svg><desc><image src="https://evil.example/b.png?profile=x"/></desc></svg>',
               '<svg><title>t<image href="data:image/png;base64,AAAA"/></title><desc><a href="#x"><rect/></a>d</desc></svg>',
               '<svg><image src="https://e.example/x.png" srcset="//e.example/y 1x" width="3"/></svg>',
               '<svg><rect style="position:fixed;inset:0;width:100vw" fill="red"/><rect style="POSITION :absolute"/></svg>',
               '<svg><use xlink:href="https://e.example/s.svg#a"/><rect fill="https://e.example/x" data-u="//e.example"/></svg>']
    for p in attacks:
        out = T.view.sanitize_svg(p)
        low = out.lower()
        assert out.startswith("<svg") and out.endswith("</svg>"), (p, out)
        for bad in ("src=", "srcset", "https:", "//e.example", "evil", "position", "<desc><image", "<rect /></desc>"):
            assert bad not in low, (p, out)
    out = T.view.sanitize_svg(attacks[1])
    assert out.endswith("<desc>d</desc></svg>") and "<image" not in out and "<rect" not in out, out   # (title: escaped text)
    keep = T.view.sanitize_svg('<svg viewBox="0 0 10 10"><rect style="fill:red;stroke:#000" class="a/b"/><text>see https://x.org</text></svg>')
    assert 'style="fill:red;stroke:#000"' in keep and 'class="a/b"' in keep and "see https://x.org" in keep


def test_markdown_images_load_only_inline_rasters_and_footnotes_are_per_message():
    out = T.view.md("![tracker](https://evil.example/p.png?d=1) ![ok](data:image/png;base64,AAAA) ![rel](/api/sessions)")
    assert "evil" not in out and "/api/sessions" not in out and '<span class="img-alt">tracker</span>' in out
    assert '<img src="data:image/png;base64,AAAA" alt="ok">' in out
    s = {"messages": [{"id": "t1", "role": "tutor", "blocks": [{"type": "markdown", "md": "a[^1]\n\n[^1]: one"}]},
                      {"id": "t2", "role": "tutor", "blocks": [{"type": "markdown", "md": "b[^1]\n\n[^1]: two"}]}]}
    r = T.view.render_session(s)
    h1, h2 = (m["blocks"][0]["html"] for m in r["messages"])
    ids = re.findall(r'id="([^"]+)"', h1 + h2)
    assert len(ids) == len(set(ids)) == 4 and "fn-t1-0-1" in h1 and "fn-t2-0-1" in h2


def test_a_widget_cannot_refresh_itself_away_or_read_the_bridge_nonce():
    out = T.clean_blocks([{"type": "widget", "title": "w", "html": '<META HTTP-EQUIV="Refresh" content="0;url=https://e.example/">'
                                                                       "<meta http-equiv=refresh content=1><p>hi</p>"}], used_ids=set(), first=False)
    assert out[0]["html"] == "<p>hi</p>"
    js = (ROOT / "harness/general/static/general.js").read_text(encoding="utf-8")
    assert "var N=" not in js and "document.currentScript.remove()" in js and "META_REFRESH" in js
    assert 'e.origin !== "null"' in js and "cannot phone home" not in js
    page = (ROOT / "harness/general/static/index.html").read_text(encoding="utf-8")
    assert "img-src 'self' data: blob:; connect-src 'self'" in page                      # the page's own CSP backs it all up


def test_the_app_switcher_has_three_links_wired_from_health():
    page = (ROOT / "harness/general/static/index.html").read_text(encoding="utf-8")
    assert page.count('data-app="research"') == 2 and page.count('data-app="projects"') == 2      # top bar + the narrow-width drawer
    js = (ROOT / "harness/general/static/general.js").read_text(encoding="utf-8")
    assert js.count("projectsUrl: function") == 3 and "info.projects_url" in js                    # live / demo / saved copy
    assert "[data-app='" in js and 'switcherLinks("projects"' in js
    assert server.health(None, None)["projects_url"].startswith("http://127.0.0.1:")                    # a server with no config still answers


def test_session_titles_are_one_line(tmp_path):
    s = store.new_session("t-abcdef", "x")
    s["messages"].append({"role": "learner", "text": "x"})
    obj = {"stage": "interview", "title": "Line one\n#deck:evil\tx", "blocks": [{"type": "markdown", "md": "Hello"}], "quick_replies": []}
    T.merge(s, obj, {"kind": "interview"}, "t1")
    assert s["title"] == "Line one #deck:evil x"
    js = (ROOT / "harness/general/static/general.js").read_text(encoding="utf-8")
    assert "anki(c.prompt_html, c.prompt)" in js and 'replace(/\\s+/g, " ").trim() || "Deck"' in js


# =========================================================================== saving: pin, rename, restore, exports
def test_store_pin_rename_restore_and_trash_naming(tmp_path, monkeypatch):
    st = store.Store(tmp_path)
    st.save(store.new_session("alpha-aaaaaa", "Alpha"))
    st.save(store.new_session("alpha-aaaaaa-123456", "Lookalike"))              # an id that starts with the other one
    assert {x["id"]: x["pinned"] for x in st.list()} == {"alpha-aaaaaa": False, "alpha-aaaaaa-123456": False}
    monkeypatch.setattr(store.time, "time", lambda: 1700000000.0)
    assert st.delete("alpha-aaaaaa")
    st.save(store.new_session("alpha-aaaaaa", "Alpha, second life"))
    assert st.delete("alpha-aaaaaa") and st.delete("alpha-aaaaaa-123456")       # same second: the second copy gets an `x`
    assert {p.name for p in (tmp_path / "trash").iterdir()} == {"alpha-aaaaaa-1700000000", "alpha-aaaaaa-1700000000x",
                                                                 "alpha-aaaaaa-123456-1700000000"}
    assert [p.name for p in st.trashed("alpha-aaaaaa")] == ["alpha-aaaaaa-1700000000", "alpha-aaaaaa-1700000000x"]
    assert st.restore("alpha-aaaaaa") and st.load("alpha-aaaaaa")["title"] == "Alpha, second life"     # the latest copy
    with pytest.raises(FileExistsError):
        st.restore("alpha-aaaaaa")
    assert st.restore("alpha-aaaaaa-123456") and not st.restore("beta-bbbbbb")
    with pytest.raises(ValueError):
        st.restore("../alpha-aaaaaa")
    for bad in (None, 3, "", "   ", "two\nlines", "tab\there", "x" * 81, "sep x"):
        with pytest.raises(ValueError):
            store.check_title(bad)
    assert store.check_title("  Bayes, again  ") == "Bayes, again" and store.check_title("x" * 80) == "x" * 80


def test_tutor_pin_rename_restore_keep_the_order_and_the_title(tmp_path):
    tu = make_tutor(tmp_path)
    a = tu.create("Alpha")["id"]
    assert tu.wait(a, 5)
    time.sleep(0.01)
    b = tu.create("Beta")["id"]
    assert tu.wait(b, 5)
    assert [x["id"] for x in tu.list()] == [b, a]
    updated = tu.store.load(a)["updated"]
    assert [x["pinned"] for x in tu.pin(a, {"pinned": True}) if x["id"] == a] == [True]
    assert tu.store.load(a)["updated"] == updated and [x["id"] for x in tu.list()] == [b, a]      # pinning is not activity
    with pytest.raises(ValueError):
        tu.pin(a, {"pinned": "yes"})
    tu.rename(a, {"title": "  My own name "})
    s = tu.store.load(a)
    assert s["title"] == "My own name" and s["renamed"] is True
    T.merge(s, {"stage": "interview", "title": "The model's name", "blocks": [{"type": "markdown", "md": "x"}], "quick_replies": []},
            {"kind": "interview"}, "t9")
    assert s["title"] == "My own name"                                           # a rename outlives the first turn's title
    with pytest.raises(T.NotFound):
        tu.rename("nope-abcdef", {"title": "x"})
    tu.delete(a)
    assert [x["id"] for x in tu.restore(a)] == [b, a] and tu.store.load(a)["pinned"] is True
    with pytest.raises(T.Conflict):
        tu.restore(a)
    with pytest.raises(T.Conflict):
        tu.restore(b)                                                            # live, never deleted
    with pytest.raises(T.NotFound):
        tu.restore("nope-abcdef")


def test_http_pin_rename_restore_and_export(api):
    base, tu = api
    sid = _call(base, "/api/sessions", {"topic": "Bayes' theorem"})[1]["session"]["id"]
    _poll(base, sid)
    port = base.rsplit(":", 1)[1]
    st, j = _call(base, f"/api/sessions/{sid}/pin", {"pinned": True})
    assert st == 200 and j["ok"] and j["sessions"][0]["pinned"] is True
    assert _call(base, f"/api/sessions/{sid}/pin", {"pinned": 1})[0] == 400
    assert _call(base, f"/api/sessions/{sid}/rename", {"title": "a\nb"})[0] == 400
    assert _call(base, f"/api/sessions/{sid}/rename", {"title": "x" * 81})[0] == 400
    assert _call(base, f"/api/sessions/{sid}/rename", {})[0] == 400
    st, j = _call(base, f"/api/sessions/{sid}/rename", {"title": "Bayes, my way"})
    assert st == 200 and j["sessions"][0]["title"] == "Bayes, my way"
    assert _call(base, "/api/sessions/nope-abcdef/pin", {"pinned": True})[0] == 404
    assert _call(base, "/api/sessions/nope-abcdef/rename", {"title": "x"})[0] == 404
    assert _raw(base, "POST", f"/api/sessions/{sid}/rename", b'{"title": "x"}', {"Content-Type": "text/plain"})[0] == 415
    assert _raw(base, "POST", f"/api/sessions/{sid}/pin", b'{"pinned": false}', {"Content-Type": "application/json", "Origin": "http://evil.example"})[0] == 403
    # exports: attachments with safe names; Host guard; 400 / 404
    day = time.strftime("%Y-%m-%d")
    for fmt, ctype, head in (("md", "text/markdown", b"---\ntitle: \"Bayes, my way\""), ("html", "text/html", b"<!doctype html>")):
        with urllib.request.urlopen(f"{base}/api/sessions/{sid}/export?format={fmt}", timeout=10) as r:
            body = r.read()
            assert r.headers["Content-Type"].startswith(ctype) and body.startswith(head)
            assert r.headers["Content-Disposition"] == f'attachment; filename="bayes-my-way-{day}.{fmt}"'
            assert r.headers["Content-Security-Policy"] == "sandbox" and r.headers["X-Content-Type-Options"] == "nosniff"
    assert _call(base, f"/api/sessions/{sid}/export?format=pdf")[0] == 400
    assert _call(base, f"/api/sessions/{sid}/export")[0] == 400
    assert _call(base, "/api/sessions/nope-abcdef/export?format=md")[0] == 404
    assert _call(base, "/api/sessions/..%2F..%2Fx/export?format=md")[0] == 404
    assert _raw(base, "GET", f"/api/sessions/{sid}/export?format=html", headers={"Host": f"evil.example:{port}"})[0] == 403
    # delete -> restore -> 409 / 404
    assert _call(base, f"/api/sessions/{sid}/delete", {}) == (200, {"ok": True})
    assert _call(base, f"/api/sessions/{sid}/export?format=md")[0] == 404
    st, j = _call(base, f"/api/sessions/{sid}/restore", {})
    assert st == 200 and [x["id"] for x in j["sessions"]] == [sid] and j["sessions"][0]["pinned"] is True
    assert _call(base, f"/api/sessions/{sid}/restore", {})[0] == 409
    assert _call(base, "/api/sessions/nope-abcdef/restore", {})[0] == 404
    assert _raw(base, "POST", f"/api/sessions/{sid}/restore", b"{}", {"Content-Type": "application/json", "Host": "evil.example"})[0] == 403


HOSTILE = "Watch out: </script><script>alert(1)</script> and <!-- a comment --> and </details> & a   separator."


def _saved_session(tmp_path) -> tuple[Tutor, dict]:
    """A real mock session on chunk 1 (Mermaid diagram, maths, an open check), plus a turn of hostile text."""
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c1")
    s["messages"].append({"id": "u-x", "role": "learner", "ts": time.time(), "text": "What about this?"})
    s["messages"].append({"id": "t-x", "role": "tutor", "ts": time.time(), "stage": "teach", "chunk": "c1", "blocks": [
        {"type": "markdown", "md": HOSTILE + "\n\n:::analogy The tree\nInside a $P(A \\mid B)$ callout.\n:::\n\n:::note Cheat sheet\n- one\n:::"},
        {"type": "steps", "title": "Worked example: two steps", "steps": [{"md": "First line\nsecond line"}, {"md": "Then $x$"}]},
        {"type": "widget", "title": "Slide it", "html": "<p>w</p>"},
        {"type": "diagram", "engine": "svg", "source": '<svg viewBox="0 0 10 10"><script>alert(1)</script><rect width="5" height="5"/></svg>'},
        {"type": "check", "id": "kx", "mode": "single", "prompt": "Pick **one**", "answer": "b",
         "options": [{"value": "a", "label": "First\nline"}, {"value": "b", "label": "Second"}], "explain": "Because </details> closes nothing."}]})
    s["recall"] = (s.get("recall") or []) + [{"id": "cx", "kind": "definition", "prompt": "What is $P(A \\mid B)$?", "answer": "The share of B\nthat is A."}]
    s["glossary"] = (s.get("glossary") or []) + [{"term": "Prior\nprobability", "definition": "What you believed\nbefore."}]
    tu.store.save(s)
    return tu, tu.store.load(s["id"])


def test_markdown_notes_structure_and_escaping(tmp_path):
    from harness.general import exports
    tu, s = _saved_session(tmp_path)
    md = exports.notes_md(s, now=1793500000)
    head = md.split("\n---\n", 1)[0]
    assert head.startswith("---\ntitle: ") and "tags: [learner-general]" in head and json.loads(head.split("title: ", 1)[1].split("\n")[0]) == s["title"]
    assert f"# {s['title']}" in md and "**Goal:**" in md and "**Learning with:**" in md
    assert "## Plan" in md and "- [ ] **1 · " in md and "*(you are here)*" in md
    assert md.index("## Plan") < md.index("## 1 · ") < md.index("## Cheat sheet") < md.index("## Flashcards")
    assert "```mermaid\n" in md and "```\n" in md                                  # the chunk's diagram as a fence
    assert "> [!analogy] The tree\n> Inside a $P(A \\mid B)$ callout." in md        # :::containers -> Obsidian callouts, maths as written
    assert md.count("> [!note] Cheat sheet") == 1 and "## Cheat sheet\n\n> [!note] Cheat sheet\n> - one" in md
    assert "**Worked example: two steps**\n\n1. First line\n   second line\n2. Then $x$" in md
    assert "*(interactive widget: Slide it)*" in md
    assert '<rect width="5" height="5" />' in md and "alert(1)</script><rect" not in md      # SVG goes in sanitised
    assert "> [!question] You asked\n> What about this?" in md
    assert "> - A. First line\n> - B. Second" in md                                # option labels kept to one line
    details = md.split("<details><summary>Answer</summary>")[-1].split("</details>")[0]
    assert "**B. Second**" in details and "&lt;/details> closes nothing" in details   # the fold cannot be closed from inside
    assert "- **Prior probability** — What you believed before." in md
    assert "- **Q.** What is $P(A \\mid B)$?\n  **A.** The share of B\n  that is A." in md
    assert md.rstrip().endswith("*Saved from Learner General on " + time.strftime("%Y-%m-%d", time.localtime(1793500000)) + ".*")
    assert exports.filename({"title": "Bayes' theorem: über?"}, "md", now=1793500000).startswith("bayes-theorem-ber-")


def test_html_lesson_is_self_contained_and_escapes_the_session(tmp_path):
    from harness.general import exports
    tu, s = _saved_session(tmp_path)
    body, ctype, name = tu.export(s["id"], "html")
    page = body.decode("utf-8")
    assert ctype.startswith("text/html") and name.endswith(".html")
    shell = re.sub(r"<(script|style)\b[^>]*>.*?</\1>|<!--.*?-->", "", page, flags=re.S)   # the markup, without inlined code / css
    assert not re.search(r'<(?:script|img|iframe|link|audio|video|source)\b[^>]*\s(?:src|href)=', shell)   # nothing loads from anywhere
    styles = "".join(re.findall(r"<style[^>]*>(.*?)</style>", page, re.S))
    assert "<link" not in shell and not re.search(r"url\(\s*['\"]?(?!data:|#)[a-z/.]", styles, re.I)   # fonts and images inline
    csp = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', page).group(1)
    assert "connect-src 'none'" in csp and "default-src 'none'" in csp and "form-action 'none'" in csp and "base-uri 'none'" in csp
    assert "img-src 'self' data: blob:; connect-src 'self'" not in page              # the app's own policy is replaced
    assert "/api/" not in shell and "/static/" not in shell and "/assets/" not in shell   # the markup links nothing on a server
    data = re.search(r'<script type="application/json" id="lg-session">(.*?)</script>', page, re.S).group(1)
    assert "</script" not in data and "<!--" not in data and "<" not in data and " " not in data
    saved = json.loads(data)
    assert saved["session"]["id"] == s["id"] and saved["session"]["pending"] is None and saved["catalog"]
    assert "&lt;/script&gt;&lt;script&gt;alert(1)" in saved["session"]["messages"][-1]["blocks"][0]["html"]   # the server's escaping, kept
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    assert all("</script" not in x for x in scripts)
    assert exports.uses(saved["session"]) == {"katex": True, "code": False, "mermaid": True}
    assert 'id="hljs-light"' not in page and "mermaidAPI" in page                 # no code in the session: no highlight.js
    assert 'class="lg-static ' in page and "url(data:font/woff2;base64," in page


def test_html_lesson_opens_from_disk_with_no_errors_and_no_requests(tmp_path):
    sync = pytest.importorskip("playwright.sync_api")
    tu, s = _saved_session(tmp_path)
    f = tmp_path / "lesson.html"
    f.write_bytes(tu.export(s["id"], "html")[0])
    with sync.sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no Chromium for Playwright: {e}")
        pg = br.new_page(viewport={"width": 1440, "height": 900})
        errors, requests = [], []
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("request", lambda r: requests.append(r.url) if not r.url.startswith(("file:", "data:", "about:", "blob:")) else None)
        pg.goto(f.as_uri())
        pg.wait_for_function("window.__lgReady === true", timeout=15000)
        pg.wait_for_timeout(800)
        assert pg.locator(".turn.tutor").count() >= 3 and pg.locator(".lg-saved").inner_text().startswith("Saved copy")
        assert not pg.locator("#composer-dock").is_visible() and not pg.locator("#open-sessions").is_visible() and not pg.locator("#save-wrap").is_visible()
        assert pg.locator("pre.mermaid svg").count() >= 1 and pg.locator(".katex").count() >= 1
        assert "alert(1)" not in pg.locator("#log").inner_html().replace("&lt;", "<").split("Watch out")[0]
        assert pg.evaluate("Array.from(document.querySelectorAll('script')).every(s => !s.textContent.includes('alert(1)') || s.id === 'lg-session')")
        opt = pg.locator('.qcheck:not(.qc-moved) .qc-opt[data-value="b"]:not([disabled])').last
        opt.click()
        card = pg.locator(".qcheck.is-right").last
        assert card.locator(".qc-verdict").inner_text().strip() == "Right." and not card.locator(".qc-actions").is_visible()   # answerable, sends nothing
        pg.click("#tab-map")
        pg.wait_for_timeout(300)
        assert pg.locator("#pane-map .cg-node").count() >= 1
        pg.click("#tab-deck")
        assert pg.frame_locator("iframe.wgt-frame").first.locator("p").inner_text() == "w"
        br.close()
    assert errors == [] and requests == []


# =========================================================================== final fix pass (UI refresh + saving)
def test_undo_after_a_delete_mid_turn_brings_back_a_session_that_can_be_used(tmp_path):
    tu = make_tutor(tmp_path, delay=0.4)
    sid = tu.create("Bayes' theorem")["id"]
    time.sleep(0.1)
    assert tu.delete(sid)                                                    # the turn is still running
    assert tu.wait(sid, 5)
    tu.restore(sid)
    s = tu.get(sid)
    assert s["pending"] is None and s["error"]["message"] == store.DELETED   # stopped, not spinning for ever
    tu.send(sid, {"text": "Bayes' theorem"})                                 # a re-send works (no Busy)
    assert tu.wait(sid, 5) and tu.get(sid)["error"] is None and tu.get(sid)["pending"] is None


def test_restore_sweeps_a_journal_ghost_and_never_returns_a_pending_turn(tmp_path):
    st = store.Store(tmp_path)
    s = store.new_session("alpha-aaaaaa", "Alpha")
    s["pending"] = {"turn": "t1", "started": 0, "kind": "interview", "phases": []}
    st.save(s)
    assert st.delete("alpha-aaaaaa")
    (st.sessions / "alpha-aaaaaa" / "run").mkdir(parents=True)              # a late journal write after the move
    assert st.restore("alpha-aaaaaa")                                        # not a 409
    back = st.load("alpha-aaaaaa")
    assert back["pending"] is None and back["error"]["message"] == store.DELETED


def test_markdown_notes_neutralise_raw_html_and_remote_images_but_keep_code_and_maths(tmp_path):
    from harness.general import exports
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c1")
    md = ('Look <iframe src="https://evil.example/x"></iframe> and <img src="https://t.example/p.png" onerror="x()"> '
          'and ![pixel](https://t.example/q.png) but ![ok](data:image/png;base64,AAAA), `<b>code</b>`, $a<b>c$ and <https://ok.example>.\n\n'
          '```html\n<script>keep()</script>\n```')
    s["messages"].append({"id": "t-h", "role": "tutor", "ts": time.time(), "stage": "teach", "chunk": "c1", "blocks": [
        {"type": "markdown", "md": md},
        {"type": "check", "id": "kh", "mode": "single", "prompt": "Pick <u>one</u>", "answer": "a",
         "options": [{"value": "a", "label": "<b>bold</b>"}], "explain": "<script>x()</script>"}]})
    s["glossary"] = [{"term": "<i>Prior</i>", "definition": "<img src=https://t.example/g.png>"}]
    out = exports.notes_md(s, now=1793500000)
    assert "<iframe" not in out and "<img" not in out and "<u>" not in out and "<i>" not in out and "<script>x()" not in out
    assert "&lt;iframe" in out and "&lt;img" in out
    assert "[pixel](https://t.example/q.png)" in out and "![pixel]" not in out          # a remote image is a link now
    assert "![ok](data:image/png;base64,AAAA)" in out                                     # an inline raster stays
    assert "`<b>code</b>`" in out and "$a<b>c$" in out and "<https://ok.example>" in out  # code, maths, autolinks as written
    assert "```html\n<script>keep()</script>\n```" in out                                # fences as written


def test_markdown_notes_style_svg_without_the_app_and_print_a_reasked_check_once_where_it_was_last_asked(tmp_path):
    from harness.general import exports
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c1")
    svg = '<svg viewBox="0 0 100 40"><rect class="d-node" width="40" height="20"/><rect class="d-accent" fill="#fff" width="9" height="9"/><text class="d-text" x="5" y="15">A</text></svg>'
    chk = {"type": "check", "id": "kq", "mode": "single", "prompt": "Six hundred at two percent?", "answer": "c",
           "options": [{"value": "c", "label": "12"}, {"value": "d", "label": "612"}], "explain": "0.02 x 600."}
    s["messages"] += [
        {"id": "t-1", "role": "tutor", "ts": 1, "stage": "teach", "chunk": "c1", "blocks": [
            {"type": "markdown", "md": "First ask."}, {"type": "diagram", "engine": "svg", "source": svg}, chk]},
        {"id": "u-1", "role": "learner", "ts": 2, "text": "Is this why debt grows?"},
        {"id": "t-2", "role": "tutor", "ts": 3, "stage": "teach", "chunk": "c1", "blocks": [
            {"type": "markdown", "md": "Yes. The question below is still waiting for you."}, {**chk, "id": "kq2", "again": "kq"}]}]
    out = exports.notes_md(s, now=1793500000)
    assert out.count("Six hundred at two percent?") == 1
    assert out.index("still waiting for you") < out.index("Six hundred at two percent?")    # it is below the pointer
    rect = re.search(r'<rect class="d-node"[^>]*>', out).group(0)
    assert 'fill="currentColor"' in rect and 'stroke="currentColor"' in rect            # not a black box outside the app
    acc = re.search(r'<rect class="d-accent"[^>]*>', out).group(0)
    assert 'fill="#fff"' in acc and acc.count("fill=") == 1                              # the model's own attribute wins
    assert re.search(r'<text class="d-text"[^>]*fill="currentColor"', out)


def test_saved_copy_leaves_out_run_metadata_and_non_latin_titles_get_the_id(tmp_path):
    from harness.general import exports
    tu, s = _saved_session(tmp_path)
    s["usage"] = {"turns": 3, "tokens_in": 9999, "tokens_out": 1234, "cost_usd": 4.56}
    s["pinned"], s["renamed"] = True, True
    tu.store.save(s)
    page = tu.export(s["id"], "html")[0].decode("utf-8")
    data = re.search(r'<script type="application/json" id="lg-session">(.*?)</script>', page, re.S).group(1)
    saved = json.loads(data)["session"]
    assert not {"usage", "adapter", "model", "pinned", "renamed"} & set(saved)
    assert "tokens_in" not in data and "cost_usd" not in data and "4.56" not in data
    assert exports.filename({"title": "বায়েসের উপপাদ্য", "id": "topic-0a1b2c"}, "md", now=1793500000).startswith("topic-0a1b2c-")
    assert exports.filename({"title": "Bayes", "id": "bayes-0a1b2c"}, "html", now=1793500000).startswith("bayes-2")


# =========================================================================== moving on, writing ahead
def _statuses(s: dict) -> dict:
    return {n["id"]: n["status"] for n in s["map"]["nodes"]}


def test_moving_on_after_a_wrong_answer_skips_the_remediation(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c1")
    ctx, msg = _ctx(s, {"answers": {"k1": "a"}, "text": "$3/60$", "advance": True})
    assert (ctx["kind"], ctx["verdict"], ctx["advance"], ctx["chunk"], ctx["n"]) == ("check", "wrong", "yes", "c2", 2)
    d = T.directive(s, ctx, msg)
    assert "WRONG" in d and "chose to move on" in d and "Teach chunk c2 (2 of 5)" in d and "Do NOT advance" not in d
    assert T.wanted(ctx) == "c2" and T.phases_for(s, ctx)[1] == "Writing chunk 2…"
    assert "advance=yes" in T.tag(ctx) and '"advance": true' in T.build_prompt(s, ctx, msg)

    sid = session_at(tu, "c1")["id"]
    s = step(tu, sid, {"answers": {"k1": "a"}, "text": "$3/60$", "advance": True})
    learner, last = s["messages"][-2], s["messages"][-1]
    assert learner["advance"] is True and learner["grades"]["k1"]["correct"] is False
    assert last["chunk"] == "c2" and last["blocks"][0]["md"].startswith("Let's carry on")
    assert _statuses(s)["conditional"] == "learning" and [c["status"] for c in s["plan"]["chunks"]][:2] == ["done", "current"]
    assert "chose to move on" in T.condense(tu.store.load(sid)["messages"][-2])
    # without `advance` a wrong answer still gets the remediation turn ("go over it again")
    sid = session_at(tu, "c1")["id"]
    assert step(tu, sid, {"answers": {"k1": "a"}, "text": "$3/60$"})["messages"][-1]["blocks"][-1]["id"] == "k1r"


def test_advance_moves_on_from_anywhere_on_the_route_and_never_reopens_a_finished_one(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "plan")
    ctx, _ = _ctx(s, {"text": "Continue to chunk 1", "advance": True})
    assert (ctx["kind"], ctx["chunk"]) == ("teach", "c1")
    s = session_at(tu, "c1")                                          # skipping the open check is moving on too
    ctx, _ = _ctx(s, {"text": "On to chunk 2", "advance": True})
    assert (ctx["kind"], ctx["chunk"]) == ("teach", "c2")
    s = session_at(tu, "c2")
    for c in s["plan"]["chunks"]:
        c["status"] = "done"
    s["messages"].append({"role": "tutor", "stage": "teach", "chunk": "c5", "blocks": [
        {"type": "check", "id": "k9", "mode": "single", "prompt": "?", "answer": "a", "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}]}]})
    T.refresh_statuses(s)
    ctx, msg = _ctx(s, {"answers": {"k9": "b"}, "text": "B", "advance": True})   # wrong on the last chunk: the wrap-up
    assert (ctx["kind"], ctx["verdict"], ctx["stage"], T.wanted(ctx)) == ("wrapup", "wrong", "done", T.WRAPUP)
    d = T.directive(s, ctx, msg)
    assert "chose to move on" in d and "Cheat sheet" in d
    s["stage"] = "done"
    assert _ctx(s, {"text": "Wrap up", "advance": True})[0]["kind"] == "question"     # done stays done


def test_a_right_answer_masters_the_node_its_check_tests(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c1")
    k1 = T.checks_in(s)["k1"]
    assert k1["node"] == "conditional" and _statuses(s)["conditional"] == "learning"
    ctx, msg = _ctx(s, {"answers": {"k1": "b"}, "text": "$3/27$"})
    m = T.merge(s, _turn(chunk="c2"), ctx, "t9")                       # the reply says nothing about mastery itself
    by = {n["id"]: n for n in s["map"]["nodes"]}
    assert by["conditional"]["status"] == "mastered" and by["conditional"]["mastered_in"] == "c2"
    marker = next(b for b in m["blocks"] if b["type"] == "map")
    assert marker["mastered"] == ["conditional"] and "*Conditional probability* mastered" in marker["note"]
    # no `node`: the one node taught in the check's chunk that is still learning, if there is exactly one
    s = session_at(tu, "c1")
    del next(b for m in s["messages"] for b in m.get("blocks") or [] if b.get("id") == "k1")["node"]
    learning = [n["id"] for n in s["map"]["nodes"] if n.get("taught_in") == "c1" and n["status"] == "learning"]
    assert T.tested_nodes(s, T.checks_in(s)["k1"]) == (learning if len(learning) == 1 else [])
    # a wrong answer, or a turn written ahead claiming mastery, masters nothing
    s = session_at(tu, "c1")
    ctx, _ = _ctx(s, {"answers": {"k1": "a"}, "text": "$3/60$", "advance": True})
    T.merge(s, _turn(chunk="c2", map_nodes=[{"id": "conditional", "label": "Conditional probability", "kind": "concept", "status": "mastered", "summary": "x"}]), ctx, "t9", ahead=True)
    assert _statuses(s)["conditional"] == "learning"
    # clean_blocks keeps a check's node as a map id
    used = set()
    c = T.clean_blocks([{"type": "check", "id": "k5", "mode": "text", "prompt": "Why?", "node": "Base_Rate"}], used_ids=used, first=False)[0]
    assert c["node"] == "base-rate"


def test_next_item_and_the_ahead_prompt(tmp_path):
    tu = make_tutor(tmp_path)
    assert T.next_item(session_at(tu, "interview")) is None and tu.public(session_at(tu, "interview"))["next"] is None
    s = session_at(tu, "plan")
    assert T.next_item(s) == "c1"
    assert tu.public(s)["next"] == {"kind": "teach", "chunk": "c1", "n": 1, "of": 5, "title": s["plan"]["chunks"][0]["title"],
                                    "ready": False, "writing": False}
    s = session_at(tu, "c2")
    assert T.next_item(s) == "c3"
    ctx = {"kind": "teach", "session": s["id"], "stage": "teach", "chunk": "c3", "n": 3, "of": 5, "ahead": "yes"}
    p = T.build_prompt(s, ctx, None)
    assert p.startswith("[turn kind=teach") and "ahead=yes" in p.splitlines()[0]
    assert "writing this turn AHEAD" in p and "still on chunk 2" in p and "Teach chunk c3 (3 of 5)" in p
    assert "Answer their latest turn first" not in p and "(none to answer" in p
    assert "Tutor (teach, chunk c2)" in p                              # the history runs to the latest tutor turn
    assert T.parse_directive(p)["ahead"] == "yes" and mocktutor.decide(p)["stage"] == "teach"
    for c in s["plan"]["chunks"][:4]:
        c["status"] = "done"
    s["messages"].append({"role": "tutor", "stage": "teach", "chunk": "c5", "blocks": []})
    T.refresh_statuses(s)
    assert T.next_item(s) == T.WRAPUP and tu.public(s)["next"]["kind"] == "wrapup" and tu.public(s)["next"]["chunk"] is None
    s["stage"] = "done"
    assert T.next_item(s) is None
    b = T.basis(session_at(tu, "plan"), "c1")
    s = session_at(tu, "plan")
    assert T.basis(s, "c1") == b
    s["profile"]["level"] = "fluent"
    assert T.basis(s, "c1") != b                                       # a profile edit makes it stale
    s = session_at(tu, "plan")
    s["plan"]["chunks"][2]["title"] = "Something else"
    assert T.basis(s, "c1") != b                                       # so does any change to the route


def test_the_next_chunk_is_written_ahead_and_shown_at_once(tmp_path):
    tu = make_tutor(tmp_path, prefetch=True)
    s = tu.create("Bayes' theorem")
    sid = s["id"]
    assert tu.wait(sid, 5) and tu.store.load(sid).get("prefetch") is None          # no plan yet: nothing to write ahead
    s = step(tu, sid, {"answers": INTERVIEW_ANSWERS, "text": "answers"})
    raw = tu.store.load(sid)
    assert raw["prefetch"]["target"] == "c1" and raw["prefetch"]["status"] == "ready" and "prefetch" not in s
    assert s["next"]["chunk"] == "c1" and s["next"]["ready"] is True and s["next"]["writing"] is False
    turns = raw["usage"]["turns"]
    s = tu.send(sid, {"text": "Looks good — start"})                                  # served inside the POST: no pending
    assert s["pending"] is None and s["messages"][-1]["chunk"] == "c1" and s["messages"][-1]["blocks"][-1]["id"] == "k1"
    assert tu.store.load(sid)["usage"]["turns"] == turns + 1
    assert tu.wait(sid, 5)
    s = tu.get(sid)
    assert s["next"]["chunk"] == "c2" and s["next"]["ready"] is True
    s = tu.send(sid, {"answers": {"k1": "b"}, "text": "$3/27$"})                       # right: chunk 2 at once
    last = s["messages"][-1]
    assert s["pending"] is None and last["chunk"] == "c2" and not last["blocks"][0]["md"].startswith(("Exactly", "That's it", "Let's"))
    by = {n["id"]: n for n in s["map"]["nodes"]}
    assert by["conditional"]["status"] == "mastered" and by["conditional"]["mastered_in"] == "c2"
    assert "conditional" in next(b for b in last["blocks"] if b["type"] == "map")["mastered"]
    assert [c["status"] for c in s["plan"]["chunks"]][:3] == ["done", "current", "upcoming"]
    assert tu.wait(sid, 5)
    journal = (tmp_path / "work" / "general" / "sessions" / sid / "run" / "journal.jsonl").read_text().splitlines()
    labels = [json.loads(x)["label"] for x in journal if '"kind": "agent"' in x]
    assert labels == ["general:interview", "general:plan", "general:ahead-teach", "general:ahead-teach", "general:ahead-teach"]
    assert tu.store.load(sid)["prefetch"]["target"] == "c3"
    html = tu.export(sid, "html")[0].decode()
    assert '"prefetch"' not in html and '"next": {' not in html and '"next":{' not in html


def test_moving_on_while_the_chunk_is_still_being_written_waits_for_that_one_call(tmp_path):
    tu = make_tutor(tmp_path, delay=0.6, prefetch=True)
    sid = tu.create("Bayes' theorem")["id"]
    assert tu.wait(sid, 5)
    step(tu, sid, {"answers": INTERVIEW_ANSWERS, "text": "answers"})                 # waits for the c1 prefetch too
    s = tu.send(sid, {"text": "Looks good — start"})
    assert s["pending"] is None and s["messages"][-1]["chunk"] == "c1"
    time.sleep(0.2)                                                                  # the c2 call has begun
    n = len(tu.adapter.requests)
    s = tu.send(sid, {"answers": {"k1": "a"}, "text": "$3/60$", "advance": True})
    assert s["pending"]["phase"] == "Finishing chunk 2…" and s["next"]["writing"] is False
    with pytest.raises(T.Busy):
        tu.send(sid, {"text": "hello?"})
    assert tu.wait(sid, 5)
    s = tu.get(sid)
    assert s["pending"] is None and s["error"] is None and s["messages"][-1]["chunk"] == "c2"
    assert _statuses(s)["conditional"] == "learning"                                 # wrong: nothing mastered
    assert sum(1 for r in tu.adapter.requests[n:] if "ahead=yes" not in r.prompt.splitlines()[0]) == 0   # no second call for c2


def test_stop_while_waiting_keeps_the_chunk_coming_and_sending_again_picks_it_up(tmp_path):
    tu = make_tutor(tmp_path, delay=0.6, prefetch=True)
    sid = tu.create("Bayes' theorem")["id"]
    assert tu.wait(sid, 5)
    step(tu, sid, {"answers": INTERVIEW_ANSWERS, "text": "answers"})
    tu.store.load(sid)
    # the c1 prefetch is ready; drop it so moving on has to wait on a fresh one
    with tu.store.lock(sid):
        s = tu.store.load(sid)
        s["prefetch"] = None
        tu._reconcile(s)
        tu.store.save(s)
    time.sleep(0.2)
    s = tu.send(sid, {"text": "Looks good — start"})
    assert s["pending"]["phase"] == "Finishing chunk 1…"
    s = tu.stop(sid)
    assert s["pending"] is None and tu.store.load(sid)["prefetch"]["status"] == "running"
    assert tu.wait(sid, 5)
    s = tu.get(sid)
    assert s["messages"][-1]["role"] == "learner" and s["next"]["ready"] is True    # it kept coming
    s = tu.send(sid, {"text": "Looks good — start"})                                # Send it again: at once
    assert s["pending"] is None and s["messages"][-1]["chunk"] == "c1" and len([m for m in s["messages"] if m["role"] == "learner"]) == 3


def test_a_plan_or_profile_change_drops_the_chunk_written_ahead(tmp_path):
    tu = make_tutor(tmp_path, prefetch=True)
    sid = tu.create("Bayes' theorem")["id"]
    assert tu.wait(sid, 5)
    step(tu, sid, {"answers": INTERVIEW_ANSWERS, "text": "answers"})
    first = tu.store.load(sid)["prefetch"]
    assert first["status"] == "ready"
    step(tu, sid, {"text": "why five chunks?"})                                      # a question keeps it
    assert tu.store.load(sid)["prefetch"]["turn"] == first["turn"]
    step(tu, sid, {"answers": {"level": "fluent"}, "text": "Level: fluent"})        # a profile edit drops it
    again = tu.store.load(sid)["prefetch"]
    assert again["turn"] != first["turn"] and again["basis"] != first["basis"] and again["status"] == "ready"
    with tu.store.lock(sid):                                                         # a revised route: the same
        s = tu.store.load(sid)
        s["plan"]["chunks"][0]["title"] = "A new first chunk"
        tu.store.save(s)
    s = tu.send(sid, {"text": "Looks good — start"})
    assert s["pending"] is not None                                                  # not the stale one: a normal call
    assert tu.wait(sid, 5)
    assert tu.get(sid)["messages"][-1]["chunk"] == "c1" and tu.store.load(sid)["prefetch"]["target"] == "c2"


def test_a_failed_prefetch_falls_back_to_a_normal_call(tmp_path, monkeypatch):
    real = mocktutor.decide

    def flaky(prompt, failed=None):
        return None if "ahead=yes" in prompt.splitlines()[0] else real(prompt, failed)
    monkeypatch.setattr(mocktutor, "decide", flaky)
    tu = make_tutor(tmp_path, prefetch=True)
    sid = tu.create("Bayes' theorem")["id"]
    assert tu.wait(sid, 5)
    step(tu, sid, {"answers": INTERVIEW_ANSWERS, "text": "answers"})
    raw = tu.store.load(sid)
    assert raw["prefetch"]["status"] == "failed" and tu.get(sid)["next"]["ready"] is False
    s = step(tu, sid, {"text": "Looks good — start"})
    assert s["error"] is None and s["messages"][-1]["chunk"] == "c1"
    # one that fails while the learner waits on it: a normal call starts at once, no error, no Retry
    tu2 = make_tutor(tmp_path / "b", delay=0.5, prefetch=True)
    sid = tu2.create("Bayes' theorem")["id"]
    assert tu2.wait(sid, 5)
    tu2.send(sid, {"answers": INTERVIEW_ANSWERS, "text": "answers"})
    deadline = time.time() + 5
    while time.time() < deadline and (tu2.store.load(sid).get("prefetch") or {}).get("turn") not in tu2._pcalls:
        time.sleep(0.02)
    s = tu2.send(sid, {"text": "Looks good — start"})
    assert s["pending"]["phase"] == "Finishing chunk 1…"
    assert tu2.wait(sid, 8)
    s = tu2.get(sid)
    assert s["error"] is None and s["messages"][-1]["chunk"] == "c1"


def test_restart_and_undo_never_leave_a_prefetch_nobody_writes(tmp_path):
    st = store.Store(tmp_path / "work" / "general")
    a, b = store.new_session("a-abcdef", "A"), store.new_session("b-abcdef", "B")
    a["prefetch"] = {"turn": "t1", "target": "c2", "basis": "x", "started": 1.0, "status": "running"}
    b["prefetch"] = {"turn": "t2", "target": "c2", "basis": "x", "started": 1.0, "status": "ready", "obj": {"stage": "teach"}}
    st.save(a)
    st.save(b)
    updated = st.load("a-abcdef")["updated"]
    tu = make_tutor(tmp_path)
    assert tu.recovered == 0 and st.load("a-abcdef")["prefetch"] is None and st.load("b-abcdef")["prefetch"]["status"] == "ready"
    assert st.load("a-abcdef")["updated"] == updated                                 # not activity
    a = st.load("a-abcdef")
    a["prefetch"] = {"turn": "t3", "target": "c2", "basis": "x", "started": 1.0, "status": "running"}
    st.save(a)
    assert tu.delete("a-abcdef") and tu.restore("a-abcdef")
    assert st.load("a-abcdef")["prefetch"] is None


def test_http_advance_round_trip(api):
    base, tu = api
    tu.prefetch = True
    st, j = _call(base, "/api/sessions", {"topic": "Bayes' theorem"})
    sid = j["session"]["id"]
    _poll(base, sid)
    _call(base, f"/api/sessions/{sid}/messages", {"answers": INTERVIEW_ANSWERS, "text": "answers"})
    j = _poll(base, sid)
    assert j["next"]["chunk"] == "c1" and "prefetch" not in j
    st, j = _call(base, f"/api/sessions/{sid}/messages", {"text": "Next", "advance": "yes"})
    assert st == 400 and "advance" in j["error"]
    st, j = _call(base, f"/api/sessions/{sid}/messages", {"text": "Continue to chunk 1", "advance": True})
    assert st == 200
    j = _poll(base, sid)
    assert j["messages"][-1]["chunk"] == "c1" and j["messages"][-2]["advance"] is True


# =========================================================================== review fixes (writing ahead)
def _labels(tmp: Path, sid: str) -> list[str]:
    lines = (tmp / "work" / "general" / "sessions" / sid / "run" / "journal.jsonl").read_text().splitlines()
    return [json.loads(x)["label"] for x in lines if '"kind": "agent"' in x]


def test_a_chunk_written_ahead_is_still_shown_after_prefetch_is_switched_off(tmp_path):
    tu = make_tutor(tmp_path, prefetch=True)
    sid = tu.create("Bayes' theorem")["id"]
    assert tu.wait(sid, 5)
    step(tu, sid, {"answers": INTERVIEW_ANSWERS, "text": "answers"})
    assert tu.store.load(sid)["prefetch"]["status"] == "ready"
    off = make_tutor(tmp_path)                                                       # restarted with prefetch = false
    assert off.get(sid)["next"]["ready"] is True
    n = len(off.adapter.requests)
    s = off.send(sid, {"text": "Continue to chunk 1", "advance": True})
    assert s["pending"] is None and s["messages"][-1]["chunk"] == "c1" and len(off.adapter.requests) == n
    assert off.wait(sid, 5) and off.store.load(sid).get("prefetch") is None          # and nothing new is written ahead


def test_a_failed_prefetch_is_not_written_again_while_the_route_is_unchanged(tmp_path, monkeypatch):
    real = mocktutor.decide
    monkeypatch.setattr(mocktutor, "decide", lambda prompt, failed=None: None if "chunk=c1" in prompt.splitlines()[0] else real(prompt, failed))
    tu = make_tutor(tmp_path, prefetch=True)
    sid = tu.create("Bayes' theorem")["id"]
    assert tu.wait(sid, 5)
    step(tu, sid, {"answers": INTERVIEW_ANSWERS, "text": "answers"})
    assert tu.store.load(sid)["prefetch"]["status"] == "failed"
    before = len(_labels(tmp_path, sid))
    s = step(tu, sid, {"text": "Looks good — start"})                                # the normal call fails too
    assert s["error"] and _labels(tmp_path, sid)[before:] == ["general:teach"]       # one call per click, no rewrite ahead
    s = step(tu, sid, {"text": "Looks good — start"})                                # Retry: still one call
    assert _labels(tmp_path, sid)[before:] == ["general:teach", "general:teach"] and tu.store.load(sid)["prefetch"]["status"] == "failed"


def test_a_failed_prefetch_waited_on_is_kept_failed_and_the_normal_call_runs_once(tmp_path, monkeypatch):
    real = mocktutor.decide
    monkeypatch.setattr(mocktutor, "decide", lambda prompt, failed=None: None if "chunk=c1" in prompt.splitlines()[0] else real(prompt, failed))
    tu = make_tutor(tmp_path, delay=0.5, prefetch=True)
    sid = tu.create("Bayes' theorem")["id"]
    assert tu.wait(sid, 5)
    tu.send(sid, {"answers": INTERVIEW_ANSWERS, "text": "answers"})
    deadline = time.time() + 5
    while time.time() < deadline and (tu.store.load(sid).get("prefetch") or {}).get("turn") not in tu._pcalls:
        time.sleep(0.02)
    s = tu.send(sid, {"text": "Looks good — start"})
    assert s["pending"]["phase"] == "Finishing chunk 1…"
    assert tu.wait(sid, 8)
    assert _labels(tmp_path, sid)[2:] == ["general:ahead-teach", "general:teach"]    # waited on, failed, written once more
    assert tu.get(sid)["error"] and tu.store.load(sid)["prefetch"]["status"] == "failed"


def test_without_node_a_right_answer_masters_one_idea_not_a_second(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "c1")
    del next(b for m in s["messages"] for b in m.get("blocks") or [] if b.get("id") == "k1")["node"]
    for n in s["map"]["nodes"]:
        if n["id"] in ("conditional", "joint"):
            n["status"], n["taught_in"] = "learning", "c1"
    ctx, _ = _ctx(s, {"answers": {"k1": "b"}, "text": "$3/27$"})
    reply = _turn(chunk="c2", map_nodes=[{"id": "conditional", "label": "Conditional probability", "kind": "concept", "status": "mastered", "summary": "x"}])
    m = T.merge(s, reply, ctx, "t9")
    assert _statuses(s)["conditional"] == "mastered" and _statuses(s)["joint"] == "learning"
    assert next(b for b in m["blocks"] if b["type"] == "map")["mastered"] == ["conditional"]


def test_a_check_in_the_plan_turn_answered_right_lands_as_chunk_one(tmp_path):
    tu = make_tutor(tmp_path)
    s = session_at(tu, "plan")
    plan_turn = next(m for m in reversed(s["messages"]) if m["role"] == "tutor")
    plan_turn["blocks"].append({"type": "check", "id": "k0", "mode": "single", "prompt": "Warm-up?", "answer": "a",
                                "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}]})
    ctx, _ = _ctx(s, {"answers": {"k0": "a"}, "text": "A"})
    assert (ctx["kind"], ctx["verdict"], ctx["chunk"]) == ("check", "right", "c1")
    T.merge(s, _turn(chunk="c1"), ctx, "t9", ahead=True)
    assert (s["stage"], s["messages"][-1]["chunk"], T.next_item(s)) == ("teach", "c1", "c2")
    s = session_at(tu, "plan")
    next(m for m in reversed(s["messages"]) if m["role"] == "tutor")["blocks"].append(
        {"type": "check", "id": "k0", "mode": "single", "prompt": "Warm-up?", "answer": "a", "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}]})
    ctx, _ = _ctx(s, {"answers": {"k0": "b"}, "text": "B", "advance": True})           # wrong, but moving on: chunk 1
    assert (ctx["kind"], ctx["verdict"], ctx["advance"], ctx["chunk"]) == ("check", "wrong", "yes", "c1")

