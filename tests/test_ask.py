"""Highlight-and-ask (harness/ask.py + POST /api/ask): the request is normalised, the page behind the URL is found under
work/, the prompt is grounded in the enclosing card / section and the glossary, the answer is rendered without raw HTML,
and the HTTP round trip runs on a stand-in adapter (the real one is whatever learner.toml names)."""
from __future__ import annotations

import json
import shutil
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

from harness import ask, config, serve
from harness.adapters.base import AgentAdapter, AgentResult

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "harness" / "fixtures"


class StubAdapter(AgentAdapter):
    """Answers every question with Markdown that carries maths and raw HTML; records what it was asked."""
    name = "stub"
    supports_structured_output = True

    def __init__(self, fail: bool = False, unavailable: bool = False):
        self.profile = config.Profile("stub", "mock", {"fast": "", "mid": "stub-mid", "frontier": ""})
        self.requests = []
        self.fail, self.unavailable = fail, unavailable

    def available(self):
        return (False, "not installed") if self.unavailable else (True, "stub")

    def run(self, req):
        self.requests.append(req)
        if self.fail:
            return AgentResult(ok=False, error="stub: configured failure")
        return AgentResult(ok=True, text="**Attention** weighs values by $\\mathrm{softmax}(QK^T/\\sqrt{d_k})$.\n\n<b>raw</b> stays text.",
                           tokens_in=120, tokens_out=30, cost_usd=0.002)


def _pages(tmp: Path) -> tuple[Path, Path]:
    work, out = tmp / "work", tmp / "out"
    wd = work / "paper" / "fixture-paper"
    wd.mkdir(parents=True)
    shutil.copy2(FIX / "paper.json", wd / "page.json")
    bd = work / "book" / "fixture-book" / "chapters" / "ch02"
    bd.mkdir(parents=True)
    shutil.copy2(FIX / "book.json", bd / "page.json")
    (work / "book" / "fixture-book" / "chapters" / "p23-70").mkdir()      # a page-range chapter without a page yet
    return work, out


# --------------------------------------------------------------------------- pure pieces
def test_validate_normalises_and_caps():
    r = ask.validate({"question": "  what   is\nthis? ", "term": "self-attention", "page": "paper/x/index.html", "context": "c" * 10000,
                      "history": [{"q": "a", "a": "b" * 5000}, {"q": " ", "a": "dropped"}, "junk"]})
    assert r["question"] == "what is this?" and r["page"] == "/paper/x/index.html" and r["term"] == "self-attention"
    assert len(r["context"]) <= 3500 + 2 and r["context"].endswith("…")
    assert [h["q"] for h in r["history"]] == ["a"] and len(r["history"][0]["a"]) <= ask.MAX_HISTORY_ANSWER + 2
    with pytest.raises(ValueError, match="question"):
        ask.validate({"term": "x"})
    with pytest.raises(ValueError, match="history"):
        ask.validate({"question": "q", "history": "no"})


def test_find_workdir_maps_urls_to_work_dirs_and_rejects_the_rest(tmp_path: Path):
    work, out = _pages(tmp_path)
    assert ask.find_workdir("/paper/fixture-paper/index.html", out, work) == work / "paper" / "fixture-paper"
    assert ask.find_workdir("/book/fixture-book/ch02-linear-algebra.html", out, work) == work / "book" / "fixture-book" / "chapters" / "ch02"
    assert ask.find_workdir("/book/fixture-book/p23-70-linear-algebra.html", out, work) is None      # no page.json there yet
    for bad in ("/paper/nope/index.html", "/paper/fixture-paper/other.html", "/paper/../../etc/passwd", "/book/fixture-book/", "/index.html", ""):
        assert ask.find_workdir(bad, out, work) is None, bad


def test_grounding_finds_the_card_section_exercise_and_glossary():
    paper = json.loads((FIX / "paper.json").read_text(encoding="utf-8"))
    g = ask.grounding(paper, "concept-multi-head-attention", "Multi-head attention", 6000)
    assert g["unit_label"].startswith("The concept card") and "**Concept.** Multi-head attention" in g["unit"] and "**Intuition.**" in g["unit"]
    assert g["glossary"] and g["glossary"]["term"].lower().startswith("head") or g["glossary"] is None or "head" in g["glossary"]["term"].lower()
    assert ask.grounding(paper, "concept-multi-head-attention", "x", 300)["unit"].endswith("…")        # capped on a word boundary
    assert ask.grounding(paper, "tldr", "query", 6000)["unit"] is None
    assert ask.grounding(paper, "", "Query / key / value", 6000)["glossary"]["term"] == "Query / key / value"    # exact, case-insensitive
    assert ask.grounding(paper, "", "the query vector", 6000)["glossary"] is None                                # a word alone is not a term
    book = json.loads((FIX / "book.json").read_text(encoding="utf-8"))
    g = ask.grounding(book, "sec-2-1", "inverse", 6000)
    assert g["unit_label"].startswith("The section") and "**Section.** Systems of Linear Equations" in g["unit"]
    assert g["glossary"]["term"] == "Inverse"
    g = ask.grounding(book, "ex-1", "", 6000)
    assert "hidden from you on purpose" in g["unit_label"] and "**Problem.**" in g["unit"] and "Solution" not in g["unit"]


def test_prompt_carries_everything_the_asker_needs():
    paper = json.loads((FIX / "paper.json").read_text(encoding="utf-8"))
    req = ask.validate({"question": "why divide by sqrt(d_k)?", "term": "scaled dot-product attention", "context": "The passage.", "heading": "1. Scaled dot-product attention",
                        "anchor": "concept-scaled-dot-product-attention", "history": [{"term": "head", "q": "what is a head?", "a": "One attention computation."}]})
    p = ask.build_prompt(req, paper, ask.grounding(paper, req["anchor"], req["term"], 6000))
    for needle in ('the paper "Attention Is All You Need"', "## What they highlighted\nscaled dot-product attention", "under “1. Scaled dot-product attention”",
                   "The passage.", "## The concept card this passage belongs to", "## Earlier in this chat", "Q (about “head”): what is a head?", "A: One attention computation.",
                   "## Their question\nwhy divide by sqrt(d_k)?", "No JSON"):
        assert needle in p, needle
    bare = ask.build_prompt(ask.validate({"question": "q", "title": "Some page"}), None, {"unit": None, "glossary": None})
    assert 'the study page "Some page"' in bare and "## What they highlighted" not in bare and "## Earlier" not in bare


def test_answer_html_renders_maths_and_escapes_raw_html():
    h = ask.answer_html("Weights are $\\alpha_{ij}$.\n\n<script>alert(1)</script>\n\n```python\nx = 1\n```")
    assert '<span class="katex-src" data-display="0">\\alpha_{ij}</span>' in h
    assert "<script>" not in h and "&lt;script&gt;" in h and '<code class="language-python">' in h


def test_asker_calls_the_adapter_with_the_role_and_journals(tmp_path: Path):
    work, out = _pages(tmp_path)
    data = tmp_path / "data"
    stub = StubAdapter()
    a = ask.Asker(config.load(), out, work, data=data, adapter=stub, root=tmp_path)
    assert a.describe() == {"adapter": "stub", "tier": "mid", "effort": "low", "model": "stub-mid"}
    r = a.ask({"page": "/paper/fixture-paper/index.html", "term": "multi-head attention", "question": "what is it?", "anchor": "concept-multi-head-attention"})
    assert r["answer"].startswith("**Attention**") and "katex-src" in r["answer_html"] and "&lt;b&gt;" in r["answer_html"]
    assert r["model"] == "stub-mid" and r["cost_usd"] == 0.002 and r["grounded"] == {"workdir": str(work / "paper" / "fixture-paper"), "unit": True, "glossary": True}
    req = stub.requests[-1]
    assert req.role == "asker" and req.capabilities == frozenset() and req.schema is None and req.tier == "mid" and req.effort == "low"
    assert "You are the **asker**" in req.system and req.label == "ask:fixture-paper" and req.timeout_s == 240
    assert not (work / "ask").exists()                                  # kept data, never the work/ cache
    line = json.loads((data / "ask" / "journal.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert line["kind"] == "ask" and line["ok"] and line["tokens_in"] == 120 and line["grounded"]["unit"]
    assert line["question"] == "what is it?" and line["term"] == "multi-head attention" and line["anchor"] == "concept-multi-head-attention"
    assert line["answer"] == r["answer"]                                # the conversation itself is on disk, not only its cost
    with pytest.raises(ask.AskFailed, match="configured failure"):
        ask.Asker(config.load(), out, work, data=data, adapter=StubAdapter(fail=True), root=tmp_path).ask({"question": "why?"})
    failed = json.loads((data / "ask" / "journal.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert failed["question"] == "why?" and failed["answer"] is None and "configured failure" in failed["error"]
    with pytest.raises(ask.AdapterUnavailable, match="not installed"):
        ask.Asker(config.load(), out, work, data=data, adapter=StubAdapter(unavailable=True), root=tmp_path).ask({"question": "q"})


def test_migrate_journal_moves_the_old_work_journal_to_data(tmp_path: Path):
    work, data = tmp_path / "work", tmp_path / "data"
    assert ask.migrate_journal(work, data) == 0                         # nothing to move
    (work / "ask").mkdir(parents=True)
    (work / "ask" / "journal.jsonl").write_text('{"kind": "ask", "n": 1}\n{"kind": "ask", "n": 2}', encoding="utf-8")
    (data / "ask").mkdir(parents=True)
    (data / "ask" / "journal.jsonl").write_text('{"kind": "ask", "n": 0}\n', encoding="utf-8")
    assert ask.migrate_journal(work, data) == 2
    lines = [json.loads(l)["n"] for l in (data / "ask" / "journal.jsonl").read_text(encoding="utf-8").splitlines()]
    assert lines == [0, 1, 2] and not (work / "ask").exists()
    assert ask.migrate_journal(work, data) == 0                         # a second start moves nothing


# --------------------------------------------------------------------------- the HTTP round trip
def _call(base: str, path: str, method: str = "GET", data: bytes | None = None):
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


@pytest.fixture
def server(tmp_path: Path):
    work, out = _pages(tmp_path)
    stub = StubAdapter()
    httpd, store = serve.build("127.0.0.1", 0, out, work, argv_prefix=[sys.executable, "-c", "pass"], root=tmp_path, ask_adapter=stub,
                               data=tmp_path / "data")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}", stub
    store.shutdown()
    httpd.shutdown()
    httpd.server_close()


def test_api_ask_round_trip(server, tmp_path: Path):
    base, stub = server
    status, health = _call(base, "/api/health")
    assert status == 200 and health["ask"] == {"adapter": "stub", "tier": "mid", "effort": "low", "model": "stub-mid"}
    body = {"page": "/book/fixture-book/ch02-linear-algebra.html", "title": "Linear Algebra", "term": "inverse", "question": "when does it exist?",
            "context": "A matrix has an inverse when …", "heading": "2.2 Matrices", "anchor": "sec-2-2", "history": []}
    status, r = _call(base, "/api/ask", "POST", json.dumps(body).encode())
    assert status == 200 and r["answer"].startswith("**Attention**") and "katex-src" in r["answer_html"]
    assert r["grounded"]["unit"] and r["grounded"]["glossary"] and r["adapter"] == "stub"
    prompt = stub.requests[-1].prompt
    assert 'chapter 2 "Linear Algebra" of the book "Mathematics for Machine Learning"' in prompt and "## The section this passage belongs to" in prompt
    assert "**Inverse** — $A^{-1}$" in prompt
    line = json.loads((tmp_path / "data" / "ask" / "journal.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert (line["question"], line["heading"], line["context"], line["answer"]) == (body["question"], body["heading"], body["context"], r["answer"])
    status, err = _call(base, "/api/ask", "POST", json.dumps({"term": "x"}).encode())
    assert status == 400 and "question" in err["error"]
    stub.fail = True
    status, err = _call(base, "/api/ask", "POST", json.dumps({"question": "q"}).encode())
    assert status == 502 and "configured failure" in err["error"]
    stub.fail = False
    # the page's script is served with the widget in it, and the styles with its rules
    with urllib.request.urlopen(base + "/assets/app.js") as r:
        js = r.read().decode("utf-8")
    assert "function setupAsk" in js and '"/api/ask"' in js
    with urllib.request.urlopen(base + "/assets/style.css") as r:
        assert ".ask-bubble" in r.read().decode("utf-8")
