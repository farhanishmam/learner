"""Scripted tutor turns for the mock adapter: the whole Learner General app runs with no model calls.

`MockAdapter.run` hands every request with role "general-tutor" to `respond()`. The turns are the Bayes' theorem
session of fixtures/demo-session.json (the same one `?demo=1` plays) in the *model's* form — turn.schema.json, no
server marker blocks, map / deck / glossary as `map_nodes` / `recall` / `glossary` — so they go through the real
validation, merge, store and API. The decision mirrors general.js's DemoSource and is read from the prompt's tag line
(`tutor.parse_directive`), never guessed from prose:

  kind=interview                      -> the interview (title = the session's topic)
  kind=plan                           -> the plan turn (map seeded: upcoming, `probability` mastered)
  kind=teach chunk=c1                 -> chunk 1 (check k1, answer "b")
  kind=check check=k1 verdict=right   -> chunk 2 (praise, conditional mastered, three flashcards, glossary)
  kind=check check=k1 verdict=wrong   -> a remediation turn on c1 with a retry check k1r (answer "a"), no mastery
  kind=check check=k1r verdict=right  -> chunk 2 (praise for the retry)
  kind=check check=k1r verdict=wrong  -> a worked answer, still on c1
  kind=teach chunk=c2                 -> chunk 2 without the praise (they continued past the check)
  kind=teach chunk=c2 ahead=yes       -> chunk 2 written ahead: no word on chunk 1's check, nothing mastered
  kind=check check=k1|k1r verdict=wrong advance=yes -> chunk 2 without the praise (they chose to move on)
  kind=check check=k1|k1r verdict=right-stay -> praise, conditional mastered, staying on the current chunk
  anything else                       -> a short canned Markdown reply that stays on the current chunk (a chunk or the
                                         wrap-up written ahead past the script: the "script ends here" note)

A latest learner text containing "fail" makes that turn fail once per session (ok=False), to exercise error / Retry.
`scenario["general_delay_s"]` (default 1.5 s, like the demo) is how long a turn "thinks"; the tests set 0.
"""
from __future__ import annotations

import copy
import json
import re
import time
from functools import lru_cache
from pathlib import Path

from ..adapters.base import AgentResult

FIXTURE = Path(__file__).parent / "fixtures" / "demo-session.json"
DELAY_S = 1.5
_LATEST = re.compile(r"^## Their latest turn\n(.*)$", re.M)
_TOPIC = re.compile(r"^Topic: (.*)$", re.M)
_CURRENT = re.compile(r"^\d+\. (\S+) · .*\[current\]", re.M)


@lru_cache(maxsize=1)
def _demo() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _script() -> list[dict]:
    return _demo()["messages"]


def _nodes(ids: dict[str, str]) -> list[dict]:
    """Fixture map nodes by id -> the model's map_nodes with the given statuses."""
    by = {n["id"]: n for n in _demo()["map"]["nodes"]}
    return [{"id": i, "label": by[i]["label"], "kind": by[i]["kind"], "status": st, "summary": by[i]["summary"]} for i, st in ids.items() if i in by]


def _edges() -> list[dict]:
    # every fixture edge, every turn: the server keeps those whose ends exist so far
    return [{k: e[k] for k in ("source", "target", "kind", "relation", "summary")} for e in _demo()["map"]["edges"]]


def _model_blocks(blocks: list[dict]) -> list[dict]:
    """Fixture blocks -> what the model would send: no marker blocks; the tools question as `recommend` keys only."""
    out = []
    for b in blocks:
        if b["type"] in ("map", "recall"):
            continue
        b = copy.deepcopy(b)
        if b["type"] == "question" and b.get("mode") == "tools":
            b = {"type": "question", "id": b["id"], "mode": "tools", "prompt": b["prompt"],
                 "recommend": [o["value"] for o in b.get("options") or [] if o.get("recommended")]}
        out.append(b)
    return out


def _turn(i: int) -> dict:
    m = _script()[i]
    t = {"stage": m["stage"], "blocks": _model_blocks(m["blocks"]), "quick_replies": list(m.get("quick_replies") or [])}
    if m.get("chunk"):
        t["chunk"] = m["chunk"]
    return t


# --------------------------------------------------------------------------- the scripted turns
def interview(topic: str) -> dict:
    t = _turn(1)
    t["title"] = (topic or _demo()["title"])[:80]
    return t


def plan() -> dict:
    t = _turn(3)
    marker = next(b for b in _script()[3]["blocks"] if b["type"] == "map")
    t["map_nodes"] = _nodes({i: "mastered" if i in marker.get("mastered", []) else "upcoming" for i in marker["added"]})
    t["map_edges"] = _edges()
    return t


def chunk1() -> dict:
    t = _turn(5)
    t["map_nodes"] = _nodes({"conditional": "learning", "joint": "learning"})
    t["map_edges"] = _edges()
    return t


def chunk2(how: str = "praise") -> dict:
    """how: praise (k1 right) | retry (k1r right) | plain (they continued without passing the check) | ahead (written
    before they answered it: no word on it, and `conditional` left as it is)."""
    t = _turn(7)
    md = t["blocks"][0]["md"]
    head, _, rest = md.partition("\n\n")
    if how == "retry":
        md = "That's it: 16 of the 40 cloudy days were dry. You fixed the frame before counting. **Conditional probability: mastered.**\n\n" + rest
    elif how == "plain":
        md = "Let's carry on. Conditional probability is not ticked off yet; it comes back in chunk 3.\n\n" + rest
    elif how == "ahead":
        md = rest
    t["blocks"][0]["md"] = md
    nodes = {"conditional": "learning" if how == "plain" else "mastered", "base-rate": "learning", "sensitivity": "learning",
             "false-positive": "learning", "base-rate-fallacy": "learning"}
    if how == "ahead":
        del nodes["conditional"]
    t["map_nodes"] = _nodes(nodes)
    t["map_edges"] = _edges()
    t["recall"] = copy.deepcopy(_demo()["recall"])
    t["glossary"] = copy.deepcopy(_demo()["glossary"])
    return t


def remediation1(pick: str) -> dict:
    why = ("You divided by the *clear* days (60). That answers a different question: of the clear days, how many were rainy?" if pick == "a"
           else "You divided by *all* 100 days, which skips the zoom entirely.")
    md = ("Not quite, and it is the classic slip, so it is worth a second look. " + why + "\n\n"
          "The question fixes the frame first: **rainy days**. Count those before anything else: $24 + 3 = 27$. Only then ask how many "
          "of them were clear: 3.\n\n"
          ":::pitfall Which world are you zoomed into?\nThe bar in $P(A \\mid B)$ reads “inside B”. The denominator is always the size of "
          "B's world:\n\n$$P(\\text{clear} \\mid \\text{rain}) = \\tfrac{3}{27} \\qquad P(\\text{rain} \\mid \\text{clear}) = \\tfrac{3}{60}$$\n\n"
          "Same three days on top, different worlds underneath.\n:::\n\nTry one more on the same tree before we move on.")
    return {"stage": "teach", "chunk": "c1", "blocks": [
        {"type": "markdown", "md": md},
        {"type": "check", "id": "k1r", "mode": "single", "prompt": "Same tree: of the **cloudy** days, what share were dry?", "answer": "a",
         "options": [{"value": "a", "label": "$16/40$"}, {"value": "b", "label": "$16/100$"}, {"value": "c", "label": "$16/73$"}],
         "explain": "Zoom in on the 40 cloudy days, then count the dry ones: 16. So $P(\\text{dry} \\mid \\text{cloudy}) = 16/40 = 0.4$. "
                    "The 73 is every dry day, cloudy or clear: that would be the other frame.", "node": "conditional"}],
        "quick_replies": ["Explain it differently", "Show me the tree again"],
        "map_nodes": _nodes({"conditional": "learning"})}


def remediation2() -> dict:
    return {"stage": "teach", "chunk": "c1", "blocks": [{"type": "markdown", "md":
            "Still not it, and that is fine: this frame-switching takes a few goes for almost everyone. The answer is $16/40$: zoom in on "
            "the 40 cloudy days, then count the 16 dry ones.\n\n:::intuition Say the frame out loud\nBefore you divide, finish the sentence "
            "“out of all the ___ days…”. Whatever fills the blank is your denominator.\n:::\n\nConditional probability stays at *learning* "
            "on your map. It comes straight back in chunk 3, so you will get more practice. Ready for the next chunk?"}],
            "quick_replies": ["Continue to chunk 2", "One more practice question"]}


def praise_stay(d: dict, current: str | None) -> dict:
    out = {"stage": d.get("stage") if d.get("stage") in ("teach", "done") else "teach", "quick_replies": ["Continue", "Explain it differently"],
           "blocks": [{"type": "markdown", "md": "Right: you fixed the frame before counting. **Conditional probability: mastered.** "
                                                 "We stay on the chunk you are on."}],
           "map_nodes": _nodes({"conditional": "mastered"})}
    if current:
        out["chunk"] = current
    return out


def canned(d: dict, text: str, current: str | None) -> dict:
    t, kind = text.lower(), d.get("kind")
    stage = "interview" if kind == "interview-reply" else "plan" if kind == "plan-reply" else (d.get("stage") if d.get("stage") in ("teach", "done") else "teach")
    qr = ["Continue", "Explain it differently"]
    if kind == "interview-reply":
        md, qr = "Thanks, that helps. The cards above are the fastest way to tell me what you need. Answer what you can and skip the rest.", []
    elif kind == "plan-reply":
        md, qr = "The mock tutor keeps the scripted route, so press *Start* when you are ready.", ["Looks good — start"]
    elif kind == "profile":
        md = "Noted. I have updated your profile, and the next chunk will follow it. You can change it again any time in *Notes*."
    elif kind == "text-check" and d.get("stay"):
        md = "That is the idea. It was a check from earlier, so we stay where you are."
    elif kind == "text-check":
        md = ("That is the idea. The disease is **rare**, so the healthy group is ninety-nine times bigger, and a small false-positive rate "
              "applied to a huge group produces more alarms than a high hit rate applied to a tiny one.\n\nNext up is chunk 3, where the same "
              "picture turns into a one-line formula.")
        qr = ["Continue to chunk 3", "Give me one more example first"]
    elif "different" in t:
        md = (":::analogy The smoke alarm\nA smoke alarm that goes off for 90% of real fires but also for 9% of burnt toast will wake you up "
              "mostly for toast, because toast happens far more often than fires.\n:::\n\nSame shape as the test: the rare thing loses to the "
              "common thing once you count the false alarms.")
    elif re.search(r"10\s*%|prevalence", t):
        md = ("With **10%** prevalence, 100 of the 1,000 people are sick: 90 true positives, and $0.09 \\times 900 = 81$ false positives.\n\n"
              "$$P(\\text{sick} \\mid +) = \\frac{90}{90 + 81} \\approx 53\\%$$")
    elif kind in ("teach", "wrapup"):
        md, qr = ("The mock tutor's script ends here: in the live app this is where the next chunk arrives. Run with a real adapter to keep "
                  "going."), ["Explain it differently", "Why does this matter in real life?"]
    else:
        md = f"Mock tutor: you said “{text}”. With a real adapter, this is where your tutor answers, staying on the chunk you are on."
    out = {"stage": stage, "blocks": [{"type": "markdown", "md": md}], "quick_replies": qr}
    if stage in ("teach", "done") and current:
        out["chunk"] = current
    return out


# --------------------------------------------------------------------------- entry
def decide(prompt: str, failed: set | None = None) -> dict | None:
    """The scripted turn for one prompt, or None when this turn should fail (a "fail" message, once per session)."""
    from .tutor import parse_directive
    d = parse_directive(prompt)
    found = _LATEST.findall(prompt)
    try:
        latest = json.loads(found[-1]) if found else {}
    except ValueError:
        latest = {}
    text = str(latest.get("text") or "")
    if failed is not None and "fail" in text.lower() and d.get("session") not in failed:
        failed.add(d.get("session"))
        return None
    kind, check, verdict = d.get("kind"), d.get("check"), d.get("verdict")
    cur = (_CURRENT.search(prompt) or [None, None])[1]
    if kind == "interview":
        tm = _TOPIC.search(prompt)
        return interview(tm.group(1).strip() if tm else "")
    if kind == "plan":
        return plan()
    if kind == "teach" and d.get("chunk") == "c1":
        return chunk1()
    if kind == "teach" and d.get("chunk") == "c2":
        return chunk2("ahead" if d.get("ahead") == "yes" else "plain")
    if kind == "check" and check in ("k1", "k1r") and verdict == "wrong" and d.get("advance") == "yes" and d.get("chunk") == "c2":
        return chunk2("plain")                                         # wrong, but they chose to move on
    if kind == "check" and check in ("k1", "k1r") and verdict == "right-stay":
        return praise_stay(d, cur)                                     # right, but they had already moved past chunk 1
    if kind == "check" and check == "k1":
        return chunk2("praise") if verdict == "right" else remediation1(((latest.get("grades") or {}).get("k1") or {}).get("picked", ""))
    if kind == "check" and check == "k1r":
        return chunk2("retry") if verdict == "right" else remediation2()
    return canned(d, text, cur)


def respond(adapter, req) -> AgentResult:
    failed = adapter.__dict__.setdefault("_general_failed", set())
    delay = float(adapter.scenario.get("general_delay_s", DELAY_S))
    if delay > 0:
        if req.cancel is not None:                                     # Stop ends the "thinking" at once, like a killed CLI
            if req.cancel.wait(delay):
                return AgentResult(ok=False, error="cancelled")
        else:
            time.sleep(delay)
    obj = decide(req.prompt, failed)
    if obj is None:
        return AgentResult(ok=False, error="mock: this turn fails on purpose (a message with 'fail' fails once per session)")
    text = json.dumps(obj, ensure_ascii=False)
    return AgentResult(ok=True, json=obj if adapter.supports_structured_output else None, text=text,
                       tokens_in=len(req.prompt) // 4, tokens_out=len(text) // 4, cost_usd=0.0)
