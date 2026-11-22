"""Learner General → the Research library: a session's knowledge map and cheat sheet saved as a topic page
(harness/general/library.py, POST /api/sessions/<id>/library, the library home's Topics)."""
from __future__ import annotations

import json
import threading
import time

import pytest

from harness import config, render
from harness.general import exports, library, server
from harness.general.tutor import Tutor

from tests.test_general import CFG, _call, mock, session_at

WRAP = ("That is the route done.\n\n:::note Cheat sheet\n**Bayes in one line**\n\n- $P(A \\mid B) = P(B \\mid A)P(A) / P(B)$\n"
        "- Trap: forgetting the base rate <script>alert(1)</script>\n\n```\n:::not a container\n```\n:::\n\nNow practise your deck.")


def tutor_with_library(tmp_path) -> Tutor:
    return Tutor(CFG, tmp_path / "data", adapter=mock(), cwd=tmp_path / "cwd", log=False, prefetch=False, library=tmp_path / "out")


def add_wrapup(tu: Tutor, sid: str, md: str = WRAP) -> None:
    with tu.store.lock(sid):
        s = tu.store.load(sid)
        s["messages"].append({"id": "m-wrap", "role": "tutor", "stage": "done", "ts": time.time(), "blocks": [{"type": "markdown", "md": md}]})
        s["stage"] = "done"
        tu.store.save(s, touch=False)


def test_cheat_sheet_is_the_last_top_level_container_with_fences_and_nesting_respected():
    md = (":::note Cheat sheet\nold\n:::\n\n:::example Not this\n:::note Cheat sheet\nnested: not a top-level sheet\n:::\n:::\n\n"
          ":::summary cheatsheet\n- new\n\n:::pitfall Trap\ninside\n:::\n\n~~~\n:::\n~~~\n:::")
    assert library._cheats(md) == ["old", "- new\n\n:::pitfall Trap\ninside\n:::\n\n~~~\n:::\n~~~"]
    s = {"messages": [{"role": "learner", "blocks": [{"type": "markdown", "md": ":::note Cheat sheet\nmine\n:::"}]},
                      {"role": "tutor", "blocks": [{"type": "markdown", "md": md}]}]}
    assert library.cheat_sheet(s).startswith("- new")                       # the tutor's latest, never the learner's
    assert library.cheat_sheet({"messages": []}) is None
    assert library._cheats(":::note Cheat sheet\nleft open") == ["left open"]


def test_graph_keeps_status_and_drops_what_the_widget_cannot_draw():
    s = {"map": {"nodes": [{"id": "a", "label": "A", "kind": "theorem", "status": "mastered", "summary": "**a** <b>x</b>"},
                           {"id": "b", "label": "B", "kind": "bogus", "status": "weird", "summary": ""},
                           {"id": "a", "label": "dup"}],
                 "edges": [{"source": "a", "target": "b", "kind": "uses", "relation": "uses", "summary": "s"},
                           {"source": "a", "target": "zz", "kind": "uses", "relation": "x"},
                           {"source": "b", "target": "b", "kind": "uses", "relation": "self"}]}}
    g = library.graph(s)
    assert [(n["id"], n["kind"], n["status"]) for n in g["nodes"]] == [("a", "theorem", "mastered"), ("b", "concept", "upcoming")]
    assert "<strong>a</strong>" in g["nodes"][0]["summary"] and "<b>" not in g["nodes"][0]["summary"]     # raw HTML escaped
    assert [(e["source"], e["target"]) for e in g["edges"]] == [("a", "b")]
    assert g["status"] == {"mastered": 1, "learning": 0, "upcoming": 1} and g["heading"] == "Knowledge map"
    assert library.graph({"map": {"nodes": []}}) is None


def test_save_writes_the_topic_page_its_card_and_the_library_home(tmp_path):
    tu = tutor_with_library(tmp_path)
    s0 = session_at(tu, "c1")
    sid, out = s0["id"], tmp_path / "out"
    with pytest.raises(ValueError):                                         # a bad id never reaches a path
        library.save({**s0, "id": "../x"}, out)

    r = tu.to_library(sid)
    page = out / "topic" / sid / "index.html"
    assert r["url"] == config.app_urls(CFG)["research"].rstrip("/") + f"/topic/{sid}/index.html"
    html = page.read_text(encoding="utf-8")
    assert "Knowledge map" in html and 'class="st-key" data-status="mastered"' in html and "cgraph-data" in html
    assert "No cheat sheet yet" in html and f"#s={sid}" in html
    assert "../../assets/style.css" in html and (out / "assets" / "app.js").exists()
    card = json.loads((out / "topic" / sid / "card.json").read_text(encoding="utf-8"))
    assert card["kind"] == "topic" and card["file"] == f"topic/{sid}/index.html" and card["ideas"] == len(s0["map"]["nodes"])
    assert card["cheat_sheet"] is False
    home = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="topics"' in home and f'href="topic/{sid}/index.html"' in home and "no cheat sheet yet" in home

    s1 = tu.store.load(sid)
    assert s1["library"]["path"] == card["file"] and s1["updated"] == s0["updated"]      # recorded, not counted as activity
    assert "library" not in json.loads(exports.lesson_html(tu.public(s1), time.time()).split('id="lg-session">')[1].split("</script>")[0])["session"]

    add_wrapup(tu, sid)                                                    # the wrap-up arrives: saving again brings it in
    tu.to_library(sid)
    html = page.read_text(encoding="utf-8")
    assert "No cheat sheet yet" not in html and "Bayes in one line" in html and 'class="katex-src"' in html
    assert "<script>alert" not in html and "&lt;script&gt;alert" in html               # the model's raw HTML stays text
    assert "That is the route done" not in html                            # only the sheet, not the turn around it
    assert json.loads((out / "topic" / sid / "card.json").read_text(encoding="utf-8"))["cheat_sheet"] is True


def test_nothing_to_save_before_the_plan(tmp_path):
    tu = tutor_with_library(tmp_path)
    sid = session_at(tu, "interview")["id"]
    with pytest.raises(ValueError, match="Nothing to save yet"):
        tu.to_library(sid)
    assert not (tmp_path / "out" / "topic").exists()


def test_http_library_route(tmp_path):
    httpd, tu = server.build("127.0.0.1", 0, tmp_path / "data", adapter=mock(), log=False, out=tmp_path / "out")
    tu.cwd, tu.prefetch = tmp_path / "cwd", False
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        sid = session_at(tu, "interview")["id"]
        st, j = _call(base, f"/api/sessions/{sid}/library", {})
        assert st == 400 and "Nothing to save yet" in j["error"]
        assert _call(base, "/api/sessions/nope-abcdef/library", {})[0] == 404
        tu.send(sid, {"answers": {"goal": "intuition", "level": "basics", "tools": ["map"], "time": "1h"}, "text": "answers"})
        assert tu.wait(sid, 5)
        st, j = _call(base, f"/api/sessions/{sid}/library", {})
        assert st == 200 and j["ok"] and j["url"].endswith(f"/topic/{sid}/index.html") and j["library"]["ideas"] > 0
        st, j = _call(base, f"/api/sessions/{sid}")
        assert j["session"]["library"]["path"] == f"topic/{sid}/index.html"           # the Save menu reads it ("Update …")
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_library_home_lists_topics_and_says_how_when_there_are_none(tmp_path):
    out = tmp_path / "out"
    render.build_site(out)
    home = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="topics"' in home and "No topics yet" in home and 'href="index.html#topics"' in home
    (out / "topic" / "b-topic-abcdef").mkdir(parents=True)
    (out / "topic" / "b-topic-abcdef" / "card.json").write_text(json.dumps({"kind": "topic", "title": "B topic", "file": "topic/b-topic-abcdef/index.html",
                                                                            "ideas": 3, "mastered": 1, "cheat_sheet": True, "saved_label": "1 Jan 2026"}))
    (out / "topic" / "half-written-abcdef").mkdir()
    (out / "topic" / "half-written-abcdef" / "card.json").write_text("{")     # another process mid-write: skipped, not a crash
    render.build_site(out)
    home = (out / "index.html").read_text(encoding="utf-8")
    assert "B topic" in home and "3 ideas · 1 mastered" in home and "No topics yet" not in home
    assert not list(out.glob(".index.html.*.tmp"))
