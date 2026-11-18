"""Ask about a term: the chat popup on every study page (live under `harness serve`).

A reader highlights a word or a passage, a small "Ask about …" button appears, the question goes to

  POST /api/ask   {page, title, term, question, context, heading, anchor, history:[{q, a}]}
                  -> {answer, answer_html, adapter, model, tier, effort, ms, tokens_in, tokens_out, cost_usd, grounded}

and the answer shows in a panel in the corner of the page. One model call per question, on **whichever adapter
learner.toml names** (Claude Code headless, Codex, OpenCode, the SDK, the mock — `--adapter` / LEARNER_ADAPTER as
everywhere else), with the `asker` role prompt (harness/agents/asker.md, no tools) on the `[ask]` tier and effort.

The prompt is grounded in the page, deterministically and without tool calls, so an answer takes one short turn:
- the passage the reader highlighted, sent by the browser (the paragraph and its neighbours, capped);
- when the page's page.json can be found under work/ — the concept card / section / exercise the passage sits in
  (`anchor` is the id of the enclosing block) and the page's glossary entry for the term.
Nothing is written to the page; the panel's transcript lives in the reader's browser (localStorage). The server keeps its
own copy: every question is journaled to data/ask/journal.jsonl — the question, the highlighted text, the heading and
block it sat in, the answer in full (or the error), plus adapter, model, tokens, cost, ms. data/ is kept data, not the
work/ cache; `harness serve` first moves a journal left at work/ask/journal.jsonl over (`migrate_journal`).
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from . import adapters
from . import config as cfgmod
from .adapters.base import AgentRequest
from .runtime import ROLES_DIR, parse_role

ROLE = "asker"
MAX_TERM = 400
MAX_QUESTION = 2000
MAX_HISTORY_ANSWER = 1500
_ANSWER_MD = None


# --------------------------------------------------------------------------- request
def validate(body: dict, limits: dict | None = None) -> dict:
    """Normalise the browser's JSON; ValueError with a plain message for anything the panel should not have sent."""
    limits = {**cfgmod.ASK_DEFAULTS, **(limits or {})}
    q = _clean(body.get("question"), MAX_QUESTION)
    if not q:
        raise ValueError("type a question first")
    term = _clean(body.get("term"), MAX_TERM)
    page = str(body.get("page") or "").strip()
    if page and not page.startswith("/"):
        page = "/" + page
    hist_in = body.get("history") or []
    if not isinstance(hist_in, list):
        raise ValueError("history must be a list of {q, a}")
    history = []
    for h in hist_in[-int(limits["history_turns"]):]:
        if isinstance(h, dict) and _clean(h.get("q"), MAX_QUESTION):
            history.append({"term": _clean(h.get("term"), MAX_TERM), "q": _clean(h.get("q"), MAX_QUESTION), "a": _cut(str(h.get("a") or ""), MAX_HISTORY_ANSWER)})
    return {"page": page, "title": _clean(body.get("title"), 300), "term": term, "question": q,
            "context": _cut(str(body.get("context") or ""), int(limits["context_chars"])),
            "heading": _clean(body.get("heading"), 200), "anchor": _clean(body.get("anchor"), 120), "history": history}


def _clean(v, n: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def _cut(text: str, n: int) -> str:
    text = (text or "").strip()
    if len(text) <= n:
        return text
    cut = text[:n]
    if " " in cut[n - 80:]:
        cut = cut[: cut.rfind(" ")]
    return cut + " …"


# --------------------------------------------------------------------------- the page behind the URL
def find_workdir(page_url: str, out: Path, work: Path) -> Path | None:
    """'/paper/<slug>/index.html' -> work/paper/<slug>; '/book/<slug>/<tag>-<title>.html' -> work/book/<slug>/chapters/<tag>.
    The URL is what the browser sent: only the shape is trusted, and only a directory holding page.json is returned."""
    parts = [p for p in page_url.split("?")[0].split("#")[0].split("/") if p]
    if len(parts) != 3 or parts[0] not in ("paper", "book") or not _SAFE.fullmatch(parts[1]) or not _SAFE.fullmatch(parts[2]):
        return None
    kind, slug, name = parts
    work = Path(work)
    if kind == "paper":
        wd = work / "paper" / slug
        return wd if name == "index.html" and (wd / "page.json").exists() else None
    chapters = work / "book" / slug / "chapters"
    if not chapters.is_dir():
        return None
    best = None
    for d in chapters.iterdir():                       # tags: ch02, p23-70 — the longest one the file name starts with
        if d.is_dir() and name.startswith(d.name + "-") and (d / "page.json").exists() and (best is None or len(d.name) > len(best.name)):
            best = d
    return best


_SAFE = re.compile(r"[A-Za-z0-9._-]+")


def grounding(page: dict, anchor: str, term: str, unit_chars: int) -> dict:
    """What the page itself says about the highlighted place: the enclosing card / section / exercise and the glossary entry."""
    g = {"unit_label": None, "unit": None, "glossary": None}
    if page.get("type") == "paper":
        for c in page.get("concepts") or []:
            if anchor == f"concept-{c.get('id')}":
                g["unit_label"] = "The concept card this passage belongs to"
                g["unit"] = _cut(_fields(c, [("name", "Concept"), ("one_liner", "In one line"), ("intuition", "Intuition"), ("formal", "Formal statement"),
                                             ("worked_example", "Worked example"), ("misconceptions", "Misconceptions")]), unit_chars)
        terms = page.get("glossary") or []
    else:
        for s in page.get("sections") or []:
            if anchor == "sec-" + str(s.get("id", "")).replace(".", "-"):
                g["unit_label"] = "The section this passage belongs to"
                g["unit"] = _cut(_fields(s, [("title", "Section"), ("core_idea", "Core idea"), ("analogy", "Analogy"), ("breakdown", "Breakdown"),
                                             ("formal", "Formal treatment"), ("examples", "Worked examples"), ("pitfalls", "Pitfalls")]), unit_chars)
        for e in page.get("exercises") or []:
            if anchor == f"ex-{e.get('id')}":
                g["unit_label"] = "The exercise this passage belongs to (its solution is hidden from you on purpose)"
                g["unit"] = _cut(_fields(e, [("title", "Exercise"), ("problem", "Problem"), ("hint", "Hint")]), unit_chars)
        terms = (page.get("summary") or {}).get("key_terms") or []
    g["glossary"] = _glossary_match(terms, term)
    return g


def _fields(obj: dict, spec: list[tuple[str, str]]) -> str:
    out = []
    for key, label in spec:
        v = obj.get(key)
        if not v:
            continue
        if isinstance(v, list):
            v = "\n".join(f"- {x}" if isinstance(x, str) else f"- {json.dumps(x, ensure_ascii=False)}" for x in v)
        out.append(f"**{label}.** {v}")
    return "\n\n".join(out)


def _glossary_match(terms: list, term: str) -> dict | None:
    t = _norm(term)
    if not t:
        return None
    best = None
    for g in terms:
        name = g.get("term") if isinstance(g, dict) else str(g)
        definition = g.get("definition") if isinstance(g, dict) else ""
        n = _norm(name)
        if not n or not definition:
            continue
        if n == t:
            return {"term": name, "definition": definition}
        if (len(n) >= 4 and n in t) or (len(t) >= 4 and t in n):
            if best is None or len(n) > len(_norm(best["term"])):
                best = {"term": name, "definition": definition}
    return best


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


# --------------------------------------------------------------------------- the prompt
def build_prompt(req: dict, page: dict | None, g: dict) -> str:
    meta = (page or {}).get("meta") or {}
    if page and page.get("type") == "paper":
        what = f'the study page for the paper "{meta.get("title", "")}"'
    elif page:                                                                       # type "book_chapter"
        what = f'the study page for chapter {meta.get("chapter_number") or "?"} "{meta.get("chapter_title", "")}" of the book "{meta.get("book_title", "")}"'
    else:
        what = f'the study page "{req["title"]}"' if req["title"] else "a study page"
    lines = [f"A reader of {what} highlighted something and asked a question. Answer it for them."]
    if req["term"]:
        lines += ["", "## What they highlighted", req["term"]]
    if req["context"]:
        lines += ["", "## The passage it sits in" + (f" (under “{req['heading']}”)" if req["heading"] else ""), req["context"]]
    if g.get("unit"):
        lines += ["", f"## {g['unit_label']}", g["unit"]]
    if g.get("glossary"):
        lines += ["", "## The page's glossary entry", f"**{g['glossary']['term']}** — {g['glossary']['definition']}"]
    if req["history"]:
        lines += ["", "## Earlier in this chat"]
        for h in req["history"]:
            lines.append(f"Q{' (about “' + h['term'] + '”)' if h.get('term') else ''}: {h['q']}")
            lines.append(f"A: {h['a']}" if h.get("a") else "A: (no answer)")
    lines += ["", "## Their question", req["question"], "",
              "Reply with the answer only, in Markdown (`$…$` inline maths, `$$…$$` display maths on its own lines, fenced code for code). No JSON, no preamble."]
    return "\n".join(lines)


def answer_html(markdown: str) -> str:
    """The answer as HTML the page's script finishes (KaTeX spans, highlight.js). Raw HTML in the reply is escaped, not passed through."""
    global _ANSWER_MD
    if _ANSWER_MD is None:
        from .render import build_md
        _ANSWER_MD = build_md(allow_html=False)
    return _ANSWER_MD.render(markdown or "")


# --------------------------------------------------------------------------- the call
class Asker:
    """One per server: the adapter learner.toml names, a small concurrency cap, and the journal."""

    def __init__(self, cfg: cfgmod.Config, out: Path, work: Path, *, data: Path = Path("data"), adapter_name: str | None = None, adapter=None,
                 root: Path = Path("."), parallel: int = 2):
        self.cfg, self.out, self.work, self.data, self.root = cfg, Path(out), Path(work), Path(data), Path(root)
        self.adapter = adapter or adapters.make(adapter_name, cfg)
        self.opts = dict(cfg.ask)
        self.sem = threading.BoundedSemaphore(max(1, parallel))
        self._ready: tuple[bool, str] | None = None
        meta, self.system = parse_role((ROLES_DIR / f"{ROLE}.md").read_text(encoding="utf-8"))
        self.capabilities = frozenset(meta.get("capabilities", []))

    def describe(self) -> dict:
        return {"adapter": self.adapter.name, "tier": self.opts["tier"], "effort": self.opts["effort"],
                "model": self.adapter.profile.model_for(self.opts["tier"]) or "(default)"}

    def available(self) -> tuple[bool, str]:
        if self._ready is None:
            self._ready = self.adapter.available()
        return self._ready

    def ask(self, body: dict) -> dict:
        req = validate(body, self.opts)
        ok, detail = self.available()
        if not ok:
            raise AdapterUnavailable(f"adapter '{self.adapter.name}' is not usable here: {detail} (see `uv run harness doctor`)")
        page, workdir = None, find_workdir(req["page"], self.out, self.work) if req["page"] else None
        if workdir:
            try:
                page = json.loads((workdir / "page.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                page = None
        g = grounding(page, req["anchor"], req["term"], int(self.opts["unit_chars"])) if page else {"unit": None, "glossary": None}
        prompt = build_prompt(req, page, g)
        tier, effort = self.opts["tier"] or None, self.opts["effort"] or None
        slug = (page or {}).get("meta", {}).get("slug") or (req["page"].strip("/").split("/")[1] if req["page"].count("/") >= 2 else "page")
        areq = AgentRequest(prompt=prompt, system=self.system, role=ROLE, schema=None, tier=tier, effort=effort, capabilities=self.capabilities,
                            cwd=self.root, timeout_s=int(self.opts["timeout_s"]), label=f"ask:{slug}")
        t0 = time.time()
        with self.sem:
            res = self.adapter.run(areq)
        ms = int((time.time() - t0) * 1000)
        text = (res.text or "").strip()
        ok = bool(res.ok and text)
        rec = {"kind": "ask", "ts": round(time.time(), 3), "page": req["page"], "title": req["title"], "heading": req["heading"],
               "anchor": req["anchor"], "term": req["term"], "question": req["question"], "context": req["context"],
               "answer": text if ok else None, "question_chars": len(req["question"]),
               "prompt_chars": len(prompt), "adapter": self.adapter.name, "model": self.adapter.profile.model_for(tier) or "(default)",
               "tier": tier, "effort": effort, "ok": ok, "ms": ms, "tokens_in": res.tokens_in, "tokens_out": res.tokens_out, "cost_usd": res.cost_usd,
               "error": None if ok else (res.error or "the model returned nothing"),
               "grounded": {"workdir": str(workdir) if workdir else None, "unit": bool(g.get("unit")), "glossary": bool(g.get("glossary"))}}
        self._journal(rec)
        tok = (res.tokens_in or 0) + (res.tokens_out or 0)
        print(f"[ask] {req['term'][:40]!r} on {req['page'] or '?'} — {ms / 1000:.1f}s {'✓' if ok else '✗'}"
              + (f" {tok / 1000:.1f}k tok" if tok else "") + (f" ${res.cost_usd:.3f}" if res.cost_usd else "") + ("" if ok else f" — {rec['error']}"), flush=True)
        if not ok:
            raise AskFailed(rec["error"])
        return {"answer": text, "answer_html": answer_html(text), "term": req["term"], "question": req["question"],
                **{k: rec[k] for k in ("adapter", "model", "tier", "effort", "ms", "tokens_in", "tokens_out", "cost_usd", "grounded")}}

    def _journal(self, rec: dict) -> None:
        try:
            d = self.data / "ask"
            d.mkdir(parents=True, exist_ok=True)
            with (d / "journal.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        except OSError:
            pass


def migrate_journal(work: Path, data: Path) -> int:
    """Move a journal left at work/ask/journal.jsonl (where it lived before data/) to data/ask/journal.jsonl, appending
    when the new one exists already. The number of lines moved."""
    old, new = Path(work) / "ask" / "journal.jsonl", Path(data) / "ask" / "journal.jsonl"
    if not old.is_file() or (new.exists() and old.resolve() == new.resolve()):
        return 0
    text = old.read_text(encoding="utf-8")
    new.parent.mkdir(parents=True, exist_ok=True)
    with new.open("a", encoding="utf-8") as f:
        f.write(text if not text or text.endswith("\n") else text + "\n")
    old.unlink()
    try:
        old.parent.rmdir()
    except OSError:
        pass
    return len(text.splitlines())


class AskFailed(RuntimeError):
    """The adapter ran but produced no answer (the panel shows the message and offers a retry)."""


class AdapterUnavailable(RuntimeError):
    """The configured harness cannot run from here (not installed, no API key)."""
