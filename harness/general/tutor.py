"""One tutor turn of Learner General: learner side effects -> prompt -> one schema-validated call -> merge -> save.

    Tutor(cfg, data)            one per server (like ask.Asker): the adapter learner.toml names, a semaphore of
                                `[general] parallel` turns, the store (data/general/sessions/<id>/session.json)
    create(topic) / send(id, payload) / stop(id) / delete(id) / get(id) / list()

A turn never blocks a request: `send` appends the learner's turn, applies its deterministic side effects (interview
answers -> profile with labels, profile edits, `single` checks graded against the stored answer), sets
`session.pending = {turn, started, kind, phases}` and starts the call on a background thread. The browser polls `get`,
which shows the phase sentence for the elapsed time. The call is `harness.runtime.Runtime.agent(role="general-tutor",
schema=turn.schema.json)` — native structured output where the harness has it, always validated, one repair turn, the
per-session journal in <session>/run/journal.jsonl. When it returns, `merge` folds the turn into the session with every
server-side guard of DESIGN.md "Backend" step 6; a turn whose `pending.turn` no longer matches (Stop, a re-send) is
discarded.

The prompt opens with a machine-readable tag `[turn kind=… session=… chunk=… check=… verdict=…]` and then the directive
in words. The tag is what mocktutor.py reads (parse_directive) so the scripted session follows the same decisions the
real tutor is told about; the words are what the model reads.

Real calls are kept lean: they run from a neutral directory outside the repo (`[general] cwd`, "" = <tmp>/learner-general)
so the tutor never sees this repo's CLAUDE.md / AGENTS.md, and for a `claude` profile the General adapter is a copy of
the profile with `claude_args` appended (no MCP servers, no slash commands) and `system_prompt_mode` from
`[general] system_prompt` ("replace" = the role prompt *is* the system prompt instead of riding on Claude Code's).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
import tempfile
import threading
import time
import traceback
from dataclasses import replace
from pathlib import Path

from .. import adapters
from .. import config as cfgmod
from ..runtime import Runtime
from . import catalog, view
from .store import DELETED, Store, check_id, check_title, new_session, progress

HERE = Path(__file__).parent
ROLE = "general-tutor"
SCHEMA = json.loads((HERE / "turn.schema.json").read_text(encoding="utf-8"))

MAX_TOPIC = 200
MAX_TEXT = 4000
MAX_ANSWERS = 30
MAX_VALUE = 4000
MAX_LIST = 30
CAP_MD = 40_000            # markdown / mermaid / prose fields per block
CAP_WIDGET = 60_000        # widget html
CAP_SVG = 200_000          # inline svg
PHASE_S = 8.0              # each phase sentence holds this long; the last one holds until the turn ends
PROFILE_KEYS = ("goal", "level", "time", "tools")
INTERVIEW_KEYS = ("goal", "level", "probe", "tools", "time")
NODE_KINDS = ("concept", "mechanism", "theorem", "result", "problem", "prerequisite")
EDGE_KINDS = ("depends-on", "uses", "part-of", "produces", "motivates", "generalizes", "proves", "example-of",
              "contrasts-with", "equivalent-to", "other")
CARD_KINDS = ("definition", "formula", "why", "compute", "compare", "predict")
STATUSES = ("mastered", "learning", "upcoming")
GROUPS = [{"key": k, "label": v} for k, v in catalog.GROUPS]

START_RE = re.compile(r"\b(start|begin|looks good|let'?s go|go ahead|ready|sounds good)\b", re.I)
CONTINUE_RE = re.compile(r"\b(continue|next chunk|move on|keep going|carry on|i see it)\b"
                         r"|^\s*next\s*(chunk|one|part|step|section|idea)?\s*(,?\s*please)?\s*[.!]*\s*$", re.I)
REVISE_RE = re.compile(r"\b(shorter|longer|more|less|instead|change|skip|add|remove|but|without)\b|\?", re.I)   # "start, but shorter"
# "don't move on yet", "I'm not ready", "wait", "before we continue…": a message that names going on only to refuse it (or
# to put something first) is a question, never a go-ahead
NEGATE_RE = re.compile(r"\b(not|never|wait|hold on|hang on|stay|yet|before|stop|confused|lost|dont|cant|wont)\b|n['\u2019]t\b", re.I)
GO_WORDS = 12                                                    # a go-ahead is a short message, not a sentence that mentions one


def says_go(text: str, rx: re.Pattern) -> bool:
    """`text` is a plain go-ahead (`rx` = START_RE / CONTINUE_RE): it matches, is short, and refuses or delays nothing."""
    return bool(rx.search(text)) and len(text.split()) <= GO_WORDS and not NEGATE_RE.search(text)
_SAFE_ID = re.compile(r"[^a-z0-9_-]+")
_META_REFRESH = re.compile(r"<meta\b[^>]*http-equiv\s*=\s*['\"]?\s*refresh[^>]*>", re.I)   # a widget never navigates itself away
_KEY = re.compile(r"[A-Za-z0-9_-]{1,64}")


class NotFound(LookupError):
    """No such session (or a malformed id — same answer, so ids cannot be probed)."""


class Busy(RuntimeError):
    """A turn is already pending for this session (409)."""


class Conflict(RuntimeError):
    """Restoring a session whose id is live again (409)."""


class AdapterUnavailable(RuntimeError):
    """The configured harness cannot run from here (503); the front end falls back to the demo."""


# =========================================================================== request validation
def validate_topic(topic) -> str:
    if topic is not None and not isinstance(topic, str):
        raise ValueError("the topic must be text")
    t = re.sub(r"\s+", " ", topic or "").strip()
    if not t:
        raise ValueError("name a topic first")
    if len(t) > MAX_TOPIC:
        raise ValueError(f"the topic is longer than {MAX_TOPIC} characters")
    return t


def validate_payload(body: dict) -> dict:
    """{text, answers} as the browser sent them; ValueError with a plain message for anything else."""
    if not isinstance(body, dict):
        raise ValueError("expected a JSON object")
    text = body.get("text")
    if text is not None and not isinstance(text, str):
        raise ValueError("text must be a string")
    text = (text or "").strip()
    if len(text) > MAX_TEXT:
        raise ValueError(f"the message is longer than {MAX_TEXT:,} characters")
    answers = body.get("answers")
    if answers is None:
        answers = {}
    if not isinstance(answers, dict):
        raise ValueError("answers must be an object {question id: value}")
    if len(answers) > MAX_ANSWERS:
        raise ValueError(f"at most {MAX_ANSWERS} answers at once")
    clean = {}
    for k, v in answers.items():
        if not isinstance(k, str) or not _KEY.fullmatch(k):
            raise ValueError(f"bad answer id {str(k)[:40]!r}")
        if isinstance(v, str):
            if len(v) > MAX_VALUE:
                raise ValueError(f"the answer to {k} is too long")
            clean[k] = v.strip()
        elif isinstance(v, list) and all(isinstance(x, str) for x in v):
            if len(v) > MAX_LIST or any(len(x) > 200 for x in v):
                raise ValueError(f"the answer to {k} has too many or too long items")
            clean[k] = [x.strip() for x in v if x.strip()]
        else:
            raise ValueError(f"the answer to {k} must be a string or a list of strings")
    advance = body.get("advance", False)
    if not isinstance(advance, bool):
        raise ValueError("advance must be true or false")
    if not text and not clean:
        raise ValueError("say something first")
    return {"text": text, "answers": clean, "advance": advance}


# =========================================================================== reading a session
def tutor_messages(s: dict) -> list[dict]:
    return [m for m in s.get("messages") or [] if m.get("role") == "tutor"]


def questions_in(s: dict) -> dict:
    """Interview question blocks by id (a later block with the same id wins — a follow-up re-asking `goal`)."""
    return {b["id"]: b for m in tutor_messages(s) for b in m.get("blocks") or [] if b.get("type") == "question" and b.get("id")}


def checks_in(s: dict) -> dict:
    """Check blocks by id, each with the chunk of the turn it was asked in (`_chunk`)."""
    out = {}
    for m in tutor_messages(s):
        for b in m.get("blocks") or []:
            if b.get("type") == "check" and b.get("id"):
                out[b["id"]] = {**b, "_chunk": m.get("chunk")}
    return out


def plan_chunks(s: dict) -> list[dict]:
    return list((s.get("plan") or {}).get("chunks") or [])


def taught_chunks(s: dict) -> list[str]:
    seen = []
    for m in tutor_messages(s):
        c = m.get("chunk")
        if c and c not in seen:
            seen.append(c)
    return seen


def current_chunk(s: dict) -> str | None:
    for m in reversed(tutor_messages(s)):
        if m.get("chunk"):
            return m["chunk"]
    return None


def open_check(s: dict) -> dict | None:
    """The check the learner left unanswered on the current chunk: the last check of the latest tutor turn that asked
    one, if that turn is on the current chunk and no later learner turn answered it (or the check it re-asks)."""
    msgs, cur = s.get("messages") or [], current_chunk(s)
    for i in range(len(msgs) - 1, -1, -1):
        m = msgs[i]
        cks = [b for b in m.get("blocks") or [] if b.get("type") == "check" and b.get("id")] if m.get("role") == "tutor" else []
        if not cks:
            continue
        if not cur or m.get("chunk") != cur:
            return None
        c, later = cks[-1], msgs[i + 1:]
        ids = {c["id"], c.get("again")} - {None}
        return None if any(ids & set(x.get("answers") or {}) for x in later if x.get("role") == "learner") else c
    return None


def next_chunk(s: dict, after: str | None) -> dict | None:
    """The first chunk after `after` (in plan order) that is not done; with no `after`, the first chunk not done."""
    chunks = plan_chunks(s)
    ids = [c["id"] for c in chunks]
    start = ids.index(after) + 1 if after in ids else 0
    for c in chunks[start:]:
        if c.get("status") != "done" and c["id"] != after:
            return c
    return None


def chunk_by_id(s: dict, cid: str | None) -> tuple[int, dict | None]:
    for i, c in enumerate(plan_chunks(s)):
        if c["id"] == cid:
            return i + 1, c
    return 0, None


WRAPUP = "wrapup"                                                     # the prefetch target that is not a chunk


def next_item(s: dict) -> str | None:
    """What moving on would show next: the chunk after the current one (the first chunk while the plan is on screen and
    nothing is taught), `WRAPUP` after the last chunk, None before a plan exists or once the session is done."""
    if not plan_chunks(s) or s.get("stage") not in ("plan", "teach"):
        return None
    cur = current_chunk(s)
    nx = next_chunk(s, cur)
    if nx:
        return nx["id"]
    return WRAPUP if cur else None


def basis(s: dict, target: str) -> str:
    """What a turn written ahead depends on: its target, the whole plan and the profile. A plan revision or a profile edit
    changes it, so a chunk written for the old route is never shown on the new one."""
    plan = [[c.get("id"), c.get("title"), c.get("goal"), c.get("minutes"), list(c.get("tools") or [])] for c in plan_chunks(s)]
    raw = json.dumps([target, plan, s.get("profile") or {}], sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def wanted(ctx: dict) -> str | None:
    """The item a classified learner turn asks the tutor to write from scratch, if it is one a prefetch can serve: a chunk
    (teach, a right answer that moves on, any answer with `advance`) or the wrap-up."""
    kind = ctx.get("kind")
    if kind == "wrapup":
        return WRAPUP
    if kind == "teach" or (kind == "check" and (ctx.get("verdict") == "right" or ctx.get("advance"))):
        return ctx.get("chunk") or None
    return None


def tested_nodes(s: dict, check: dict) -> list[str]:
    """The map node a check tests: its `node` when that node exists, else the one node taught in the check's chunk that is
    still `learning` (none when that is not exactly one)."""
    nodes = (s.get("map") or {}).get("nodes") or []
    nid = check.get("node")
    if nid and any(n["id"] == nid for n in nodes):
        return [nid]
    ch = check.get("_chunk")
    cands = [n["id"] for n in nodes if ch and n.get("taught_in") == ch and n.get("status") == "learning"]
    return cands if len(cands) == 1 else []


def refresh_statuses(s: dict) -> None:
    """Chunk statuses follow the turns: the latest teaching turn's chunk is current, earlier taught ones done, the rest
    upcoming; `stage: done` marks every chunk done."""
    taught, cur = taught_chunks(s), current_chunk(s)
    for c in plan_chunks(s):
        if s.get("stage") == "done" or (c["id"] in taught and c["id"] != cur):
            c["status"] = "done"
        elif c["id"] == cur:
            c["status"] = "current"
        else:
            c["status"] = "upcoming"


# =========================================================================== learner side effects (no model)
def profile_from(answers: dict, questions: dict, base: dict | None = None) -> dict:
    """Interview answers -> profile fields, with the option's label next to every single / scale value ("Something
    else…" text is not an option value, so it is kept as both the value and the label)."""
    p = dict(base or {})
    for k, v in answers.items():
        q = questions.get(k) or {}
        mode = q.get("mode") or ("tools" if k == "tools" else "text" if k == "probe" else "single")
        if mode in ("tools", "multi"):
            vals = v if isinstance(v, list) else [v]
            p[k] = [x for x in vals if x in catalog.BY_KEY] if mode == "tools" else list(vals)
        elif mode == "text":
            p[k] = v if isinstance(v, str) else ", ".join(v)
        else:
            val = v if isinstance(v, str) else ", ".join(v)
            p[k] = val
            p[k + "_label"] = next((o.get("label") for o in q.get("options") or [] if o.get("value") == val), None) or val
    return p


def learner_effects(s: dict, msg: dict) -> None:
    """Deterministic, before any model call: grades for `single` checks, the profile from interview answers or edits."""
    answers = msg.get("answers") or {}
    if not answers:
        return
    qs, cs = questions_in(s), checks_in(s)
    grades = {}
    for k, v in answers.items():
        c = cs.get(k)
        if c and c.get("mode") == "single" and c.get("answer"):
            grades[k] = {"correct": v == c["answer"], "picked": v, "answer": c["answer"]}
    if grades:
        msg["grades"] = grades
    if not plan_chunks(s):                                          # still interviewing (incl. a follow-up question)
        sub = {k: v for k, v in answers.items() if k in qs and k not in cs}
    else:                                                           # "Tell my tutor" from the Notes tab
        sub = {k: v for k, v in answers.items() if k in PROFILE_KEYS and k not in cs}
    if sub:
        s["profile"] = profile_from(sub, qs, s.get("profile") or {})


# =========================================================================== what this turn must do
def classify(s: dict, msg: dict) -> dict:
    """The kind of tutor turn the learner's latest message calls for, with the chunk / check it is about."""
    sid = s.get("id")
    tms = tutor_messages(s)
    if not tms:
        return {"kind": "interview", "session": sid}
    answers, text = msg.get("answers") or {}, (msg.get("text") or "").strip()
    grades = msg.get("grades") or {}
    qs, cs = questions_in(s), checks_in(s)
    followups = int(s.get("followups") or 0)
    if not plan_chunks(s):
        if any(k in qs for k in answers):
            return {"kind": "plan", "session": sid, "followup": "no" if followups else "yes"}
        answered = any(k in qs for m in s.get("messages") or [] if m is not msg and m.get("role") == "learner" for k in m.get("answers") or {})
        if answered or s.get("profile"):                             # the cards were answered but no usable plan came back
            return {"kind": "plan", "session": sid, "followup": "no"}   # (or a follow-up asked in prose): plan now, never a dead end
        return {"kind": "interview-reply", "session": sid}
    cur = current_chunk(s)
    total = len(plan_chunks(s))
    if s.get("stage") == "done":
        base = {"session": sid, "stage": "done", "chunk": cur}
    else:
        base = {"session": sid, "stage": "teach", "chunk": cur}
    adv = bool(msg.get("advance")) and s.get("stage") != "done"     # "move on": the learner's choice, right or wrong
    if grades:
        k = list(grades)[-1]
        g = grades[k]
        ch = cs[k].get("_chunk") or cur
        if adv:                                                       # answered, read the explanation, chose to move on
            out = {**base, "check": k, "verdict": "right" if g["correct"] else "wrong", "advance": "yes", **({"from": ch} if ch != cur else {})}
            nx = next_chunk(s, cur)
            if nx is None:
                return {**out, "kind": "wrapup", "stage": "done"}
            n, _ = chunk_by_id(s, nx["id"])
            return {**out, "kind": "check", "chunk": nx["id"], "n": n, "of": total}
        if not g["correct"]:                                        # remediate where the learner is, also for an older chunk's
            out = {**base, "kind": "check", "check": k, "verdict": "wrong"}   # check (no rewind: the chunk in progress stays current)
            return {**out, "from": ch} if ch != cur else out
        if ch == cur and s.get("stage") != "done":
            nx = next_chunk(s, cur)
            if nx is None:
                return {**base, "kind": "wrapup", "check": k, "verdict": "right", "stage": "done"}
            n, _ = chunk_by_id(s, nx["id"])
            return {**base, "kind": "check", "check": k, "verdict": "right", "chunk": nx["id"], "n": n, "of": total}
        return {**base, "kind": "check", "check": k, "verdict": "right-stay"}
    texts = [k for k in answers if k in cs and k not in grades]
    if texts:                                                        # a text check is judged where the learner is, never with
        k = texts[-1]                                                # the next chunk: moving on stays their own click
        ch = cs[k].get("_chunk") or cur
        out = {**base, "kind": "text-check", "check": k}
        if ch != cur or s.get("stage") == "done":                   # an older chunk's text check, or one answered after the
            out["stay"] = "yes"                                      # wrap-up: no skip, no rewind, `done` stays done
        return {**out, "from": ch} if ch != cur else out
    if any(k in PROFILE_KEYS for k in answers):
        return {**base, "kind": "profile", "stage": s.get("stage") if cur is None else base["stage"]}
    if cur is None:                                                  # the plan is on screen, nothing taught yet
        if adv or ((says_go(text, START_RE) or says_go(text, CONTINUE_RE)) and not REVISE_RE.search(text)):
            nx = next_chunk(s, None)
            if nx:
                n, _ = chunk_by_id(s, nx["id"])
                return {"kind": "teach", "session": sid, "stage": "teach", "chunk": nx["id"], "n": n, "of": total}
        return {"kind": "plan-reply", "session": sid, "stage": "plan"}
    if adv or (s.get("stage") != "done" and says_go(text, CONTINUE_RE) and "?" not in text):
        nx = next_chunk(s, cur)
        if nx is None:
            return {**base, "kind": "wrapup", "stage": "done"}
        n, _ = chunk_by_id(s, nx["id"])
        return {"kind": "teach", "session": sid, "stage": "teach", "chunk": nx["id"], "n": n, "of": total}
    oc = open_check(s) if s.get("stage") != "done" else None
    return {**base, "kind": "question", **({"open": oc["id"]} if oc else {})}


def tag(ctx: dict) -> str:
    keys = ("kind", "session", "stage", "chunk", "n", "of", "check", "verdict", "from", "next", "stay", "followup", "open", "advance", "ahead")
    vals = [f"{k}={_TAGVAL.sub('-', str(ctx[k]))}" for k in keys if ctx.get(k) not in (None, "")]
    return "[turn " + " ".join(vals) + "]"


_TAG = re.compile(r"^\[turn ([^\]\n]*)\]", re.M)
_TAGVAL = re.compile(r"[\s\]=]+")


def parse_directive(prompt: str) -> dict:
    """The tag line at the top of a tutor prompt -> {kind, session, chunk, check, verdict, ...} (what mocktutor reads)."""
    m = _TAG.search(prompt or "")
    if not m:
        return {}
    return dict(kv.split("=", 1) for kv in m.group(1).split() if "=" in kv)


def _q(s: str) -> str:
    """A quoted string for the directive's prose, as written (no JSON escaping: LaTeX keeps single backslashes, as in the history)."""
    return '"' + re.sub(r"\s+", " ", str(s if s is not None else "")).strip() + '"'


def _opt_label(block: dict, value) -> str:
    return next((o.get("label") for o in block.get("options") or [] if o.get("value") == value), None) or str(value)


def directive(s: dict, ctx: dict, msg: dict) -> str:
    """What this turn must do, in words (the model reads this first)."""
    kind = ctx["kind"]
    prof_tools = ", ".join((s.get("profile") or {}).get("tools") or []) or "(none picked yet)"

    def teach(cid: str) -> str:
        n, c = chunk_by_id(s, cid)
        c = c or {"id": cid, "title": cid, "goal": "", "tools": []}
        return (f'Teach chunk {c["id"]} ({n} of {len(plan_chunks(s))}): {_q(c.get("title"))} — goal: {c.get("goal") or "(see the plan)"}. '
                f'Tools for this chunk: {", ".join(c.get("tools") or []) or "(any of theirs)"}; the learner picked: {prof_tools}. '
                f'Open with a `### {n} · {c.get("title")}` heading and one sentence linking it to what they already have; teach the one '
                f'idea concrete-first; end with a fresh `check` if they picked quick checks; mark what it teaches `learning` on the map. '
                f'Return stage "teach", chunk "{c["id"]}".')

    def wrap() -> str:
        return ('That was the last chunk: wrap up. A `:::note Cheat sheet` callout with the formulas / rules / traps the session '
                'taught (nothing new), 2–4 '
                'concrete things they can now do, what to learn next, and (if they picked flashcards) that their deck is in the Deck tab. '
                'Mark `mastered` only what a check or teach-back confirmed; no map node or glossary entry for what to learn next. '
                f'Return stage "done"{", chunk " + _q(ctx["chunk"]) if ctx.get("chunk") else ""}.')

    if ctx.get("ahead"):                                             # a prefetch: written now, shown when they move on
        cur = current_chunk(s)
        n, c = chunk_by_id(s, cur)
        where = f'chunk {n} ({_q((c or {}).get("title"))})' if c else "the plan (nothing is taught yet)"
        head = (f'You are writing this turn AHEAD. The learner is still on {where}; this turn is shown the moment they move on, '
                'whatever they do before that (answer its check right or wrong, skip it, ask something). So: do not answer or '
                'refer to their latest turn, no praise, no grading, no mention of how any check went, and mark nothing '
                '`mastered` this turn (the app records that from their answers). ')
        return head + (wrap() if kind == "wrapup" else teach(ctx["chunk"]))
    if kind == "interview":
        opening = (msg.get("text") or "").strip()
        extra = f" Their opening message was: {_q(opening)}." if opening and opening.lower() != str(s.get("topic", "")).lower() else ""
        return (f"This is the first turn of a new session on the topic {_q(s.get('topic'))}.{extra} Write the interview: one or two "
                "sentences that frame the topic and why it matters, then the question blocks, answered together — `goal` "
                "(single, allow_other, 4–5 options specific to this topic, each with a hint), `level` (scale, 4 steps from new to "
                "fluent, hints in this topic's terms), `probe` (text, optional: one small question in their own words), `tools` "
                "(mode \"tools\": put the 4–7 catalogue keys you recommend for this topic in `recommend`; the app fills in the "
                "options), `time` (single: about 15 minutes / about an hour / a few sessions). No teaching yet. Return stage "
                "\"interview\", a short `title` for the session (the topic as a learner would name it, at most 6 words), "
                "and no quick replies.")
    if kind == "plan":
        reply = ("" if any(k in questions_in(s) for k in msg.get("answers") or {}) else
                 " Their latest turn is a message in their own words, after the interview: take it into account.")
        once = (" If one answer is genuinely ambiguous you may instead ask ONE follow-up `question` (stage \"interview\", no plan) — "
                "you can do that only once." if ctx.get("followup") == "yes" else " You already asked your one follow-up question: plan now.")
        more = ("one to go deeper" if (s.get("profile") or {}).get("time") == "15m" else "one to make it shorter")
        return ("The learner answered the interview (their answers are in the profile and in their latest turn below). In one or "
                "two sentences (at most 40 words, no praise), say what their probe answer tells you and the shape of the route, then a `plan` block: 3–7 chunks (ids c1, c2, …) that fit their time, "
                "each one idea, ordered so every chunk needs only earlier ones, skipping what they already know; a one-line `goal` "
                "phrased as what they will be able to do, `minutes`, the `tools` it uses (catalogue keys). Seed the knowledge map "
                "with the ideas on the route (`upcoming`; `mastered` only for what the probe answer shows them using correctly, never a self-report or a hedged guess). Return stage \"plan\"; quick "
                "replies: one to start, " + more + ", one specific to this plan." + reply + once)
    if kind == "interview-reply":
        return ("The learner wrote a message instead of answering the interview cards. Reply to it briefly and warmly; the "
                "interview cards from your first turn are still open for them to answer. Do not plan or teach yet. Return "
                "stage \"interview\", no new question blocks unless their message changes what you need to ask.")
    if kind == "plan-reply":
        first = (plan_chunks(s) or [{"id": "c1"}])[0]["id"]
        return ("The learner replied to the plan (their latest turn below). If it asks for a change (shorter, more maths, a "
                "different focus), send the revised whole `plan` block and say what changed — stage \"plan\". If it is a "
                "question, answer it and stay at stage \"plan\". Only if it plainly says to begin, teach the first chunk instead "
                f"(stage \"teach\", chunk \"{first}\").")
    if kind == "teach":
        return teach(ctx["chunk"])
    if kind in ("check", "wrapup") and ctx.get("check"):
        c = checks_in(s).get(ctx["check"]) or {}
        g = (msg.get("grades") or {}).get(ctx["check"]) or {}
        said = f'check {ctx["check"]} ({_q(c.get("prompt", ""))}) with {_q(_opt_label(c, g.get("picked")))} (value "{g.get("picked")}")'
        if ctx.get("verdict") == "wrong" and ctx.get("advance"):
            older = " (a check from an earlier chunk)" if ctx.get("from") else ""
            slip = (f'The learner answered {said}{older}, which is WRONG — the right answer is {_q(_opt_label(c, g.get("answer")))} '
                    f'(value "{g.get("answer")}"). They have read its explanation and chose to move on: in at most two sentences name '
                    'the slip kindly and give the right answer (no re-teaching, no check about it), and do not mark the idea it tested '
                    '`mastered`. Then move on. ')
            return slip + (wrap() if kind == "wrapup" else teach(ctx["chunk"]))
        if ctx.get("verdict") == "wrong":
            older = (f' That check was from an earlier chunk ({ctx["from"]}): re-explain that earlier point briefly, then carry on '
                     f'where they are.' if ctx.get("from") else "")
            return (f'The learner answered {said}, which is WRONG — the right answer is {_q(_opt_label(c, g.get("answer")))} (value '
                    f'"{g.get("answer")}"). Name the specific misconception kindly, re-teach that one point once from one new angle (a new '
                    'analogy or a new picture, not both; smaller numbers) and end with a fresh `check` with a new id that asks something '
                    'different, not the same check with new numbers. Do NOT advance the plan and do not '
                    f'mark anything `mastered` this turn.{older} Return stage "{ctx.get("stage") or "teach"}", chunk "{ctx["chunk"]}".')
        head = (f'The learner answered {said}, which is CORRECT. They have just read its explanation: do not restate it; one clause on '
                'what their pick shows they can now do, then mark the idea it tested `mastered`. ')
        if kind == "wrapup":
            return head + wrap()
        if ctx.get("verdict") == "right-stay":
            return head + f'That check was from an earlier chunk: stay on chunk "{ctx["chunk"]}" (stage "{ctx.get("stage", "teach")}"), do not start a new one.'
        return head + "Then move on. " + teach(ctx["chunk"])
    if kind == "wrapup":
        return wrap()
    if kind == "text-check":
        c = checks_in(s).get(ctx["check"]) or {}
        key = c.get("answer") or c.get("explain") or "(no key points stored — judge from the chunk)"
        mine = (msg.get("answers") or {}).get(ctx["check"], "")
        if ctx.get("stay"):
            stage = ctx.get("stage") or "teach"
            when = (f'it was asked in an earlier chunk ({ctx["from"]})' if ctx.get("from") else "the session is already wrapped up")
            return (f'The learner answered the text check {ctx["check"]}: {_q(c.get("prompt", ""))}; {when}. The key points to look '
                    f'for: {key}. Their answer: {_q(mine)}. Judge it. If it captures the key points, say what was right in one line '
                    f'and mark the idea `mastered`. If it is wrong or partial, name exactly what is missing and re-explain that point '
                    f'briefly. Either way do not start a new chunk and do not reopen the route: stay on chunk "{ctx.get("chunk")}" '
                    f'(stage "{stage}").')
        return (f'The learner answered the text check {ctx["check"]}: {_q(c.get("prompt", ""))}. The key points to look for: {key}. '
                f'Their answer: {_q(mine)}. Judge it. If it captures the key points, say what was right in one line and mark the idea '
                '`mastered`. If it is wrong or partial, name exactly what is missing and re-teach that point once from one new angle; '
                'you may end with a fresh check with a new id. Either way do not start the next chunk: the app offers moving on and '
                f'they choose when. Stay on chunk "{ctx.get("chunk")}" (stage "teach").')
    if kind == "profile":
        changed = {k: v for k, v in (msg.get("answers") or {}).items() if k in PROFILE_KEYS}
        where = f'stay on chunk "{ctx["chunk"]}" (stage "{ctx.get("stage") or "teach"}")' if ctx.get("chunk") else f'stage "{ctx.get("stage") or "plan"}"'
        return ("The learner edited their profile: " + json.dumps(changed, ensure_ascii=False) + ". Acknowledge it in one or two "
                "sentences and say what changes for the rest of the route. If it changes what the plan should be (time, goal, "
                "level), send the revised whole `plan` block (keep the ids of chunks already done). Do not start a new chunk; " + where + ".")
    # question / quick reply
    stage = ctx.get("stage") or "teach"
    oc = checks_in(s).get(ctx["open"]) if ctx.get("open") else None
    pending = (f' Check {ctx["open"]} ({_q(_cut(oc.get("prompt"), 200))}) is still unanswered: add no check of your own. The app '
               'shows it again right below your answer, so end with one sentence pointing them down to it ("the question below"), '
               'with no hint at its answer, and mark nothing `mastered`.' if oc else "")
    return ("The learner asked something or used a quick reply (their latest turn below). Answer it first and do exactly what it "
            "asks: explain it differently (a new angle, not a rewording), another example, go deeper, a shorter version, or the "
            f'answer to their question. Stay on chunk "{ctx.get("chunk")}" (stage "{stage}"); do not start the next chunk. If they '
            "asked to change the route (make it shorter, more maths, a new goal), revise the plan: send the whole `plan` block again."
            + pending)


# =========================================================================== the prompt
def _cut(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= n else text[: max(0, n - 2)].rstrip() + " …"


def _block_line(b: dict, md_chars: int) -> str:
    t = b.get("type")
    if t == "markdown":
        return _cut(b.get("md"), md_chars)
    if t == "diagram":
        return f"[diagram: {_cut(b.get('caption') or b.get('engine') or '', 160)}]"
    if t == "widget":
        return f"[widget: {_cut(b.get('title'), 100)}]"
    if t == "steps":
        return f"[worked example: {_cut(b.get('title'), 100)} — {len(b.get('steps') or [])} steps]"
    if t == "plan":
        return "[plan: " + "; ".join(f"{c.get('id')} {c.get('title')}" for c in b.get("chunks") or []) + "]"
    if t == "question":
        opts = ", ".join(f"{o.get('value')}={_cut(o.get('label'), 40)}" for o in (b.get("options") or [])[:8]) if b.get("mode") != "tools" else "the tools catalogue"
        return f"[question {b.get('id')} ({b.get('mode')}): {_cut(b.get('prompt'), 160)}" + (f" | options: {opts}" if opts else "") + "]"
    if t == "check":
        opts = " ".join(f"{o.get('value')}) {_cut(o.get('label'), 60)}" for o in b.get("options") or [])
        return (f"[check {b.get('id')} ({b.get('mode')}): {_cut(b.get('prompt'), 200)}" + (f" | options: {opts}" if opts else "")
                + (f" | answer: {_cut(b.get('answer'), 200)}" if b.get("answer") else "") + "]")
    if t == "map":
        return f"[map: +{', '.join(b.get('added') or []) or '-'}; mastered: {', '.join(b.get('mastered') or []) or '-'}]"
    if t == "recall":
        return f"[flashcards added: {', '.join(c.get('id', '') for c in b.get('cards') or [])}]"
    return f"[{t}]"


def condense(m: dict, md_chars: int = 700) -> str:
    if m.get("_summary"):
        return m["_summary"]
    if m.get("role") == "tutor":
        head = f"Tutor ({m.get('stage') or '?'}{', chunk ' + m['chunk'] if m.get('chunk') else ''}):"
        return head + "\n" + "\n".join("  " + _block_line(b, md_chars) for b in m.get("blocks") or [])
    out = "Learner: " + (_cut(m.get("text"), 600) or "(no text)")
    if m.get("answers"):
        out += " | answers: " + _cut(json.dumps(m["answers"], ensure_ascii=False), 700)
    for k, g in (m.get("grades") or {}).items():
        out += f" | check {k}: {'right' if g.get('correct') else 'WRONG'} (picked {g.get('picked')}, answer {g.get('answer')})"
    if m.get("advance"):
        out += " | chose to move on"
    return out


def history(messages: list[dict], budget: int) -> str:
    """The conversation before the latest turn, newest kept first, within `budget` characters (oldest dropped)."""
    note = "(… earlier turns left out)"
    picked, used = [], 0
    for m in reversed(messages):
        t = condense(m)
        if used + len(t) + 1 > budget:
            room = budget - used - len(note) - 2
            if room > 240 and not picked:
                picked.append(t[:room] + " …")
                used += len(picked[-1]) + 1
            if used + len(note) <= budget:
                picked.append(note)
            break
        picked.append(t)
        used += len(t) + 1
    return "\n".join(reversed(picked))


def settle_interview(messages: list[dict]) -> list[dict]:
    """Once a plan exists, the interview turns before it are one line each: the questions and the learner's answers are
    already in the profile (a message in the learner's own words is kept)."""
    at = next((i for i, m in enumerate(messages) if m.get("role") == "tutor" and any(b.get("type") == "plan" for b in m.get("blocks") or [])), None)
    if at is None:
        return messages
    out = []
    for i, m in enumerate(messages):
        if i < at and m.get("role") == "tutor" and m.get("stage") == "interview" and any(b.get("type") == "question" for b in m.get("blocks") or []):
            ids = ", ".join(b.get("id") or "?" for b in m["blocks"] if b.get("type") == "question")
            m = {**m, "_summary": f"Tutor (interview): [asked {ids}; the answers are in the learner profile]"}
        elif i < at and m.get("role") == "learner" and m.get("answers") and set(m["answers"]) <= set(INTERVIEW_KEYS):
            m = {**m, "_summary": "Learner: [answered the interview; see the learner profile]"}
        out.append(m)
    return out


def _profile_lines(p: dict | None) -> list[str]:
    if not p:
        return ["(not set yet)"]
    out = []
    for k in ("goal", "level", "probe", "time"):
        if p.get(k):
            lab = p.get(k + "_label")
            out.append(f"- {k}: {lab} ({p[k]})" if lab and lab != p[k] else f"- {k}: {p[k]}")
    if p.get("tools"):
        out.append("- tools: " + ", ".join(f"{catalog.BY_KEY[t]['label']} ({t})" for t in p["tools"] if t in catalog.BY_KEY))
    for k, v in p.items():
        if k not in ("goal", "level", "probe", "time", "tools") and not k.endswith("_label"):
            out.append(f"- {k}: {_cut(json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v, 300)}")
    return out


def build_prompt(s: dict, ctx: dict, msg: dict | None, *, history_chars: int = 16000, how_to_return: str = "") -> str:
    """The whole prompt for one turn. With `ctx["ahead"]` (a prefetch) there is no learner turn to answer: `msg` is None and
    the history runs to the latest tutor turn."""
    ahead = bool(ctx.get("ahead"))
    msg = msg or {}
    lines = [tag(ctx), "", "# What this turn must do", directive(s, ctx, msg)]
    if ahead:
        lines.append("Use new ids only (the ones already used are listed below).")
    elif ctx["kind"] != "interview":
        lines.append("Answer their latest turn first. Use new ids only (the ones already used are listed below).")
    lines += ["",
             "# The session", f"Topic: {s.get('topic')}", f"Title: {s.get('title') or s.get('topic')}", "",
             "## Learner profile", *_profile_lines(s.get("profile"))]
    chunks = plan_chunks(s)
    lines += ["", "## Plan"] + ([f"{i}. {c['id']} · {c.get('title')} [{c.get('status', 'upcoming')}] — {c.get('goal', '')} · "
                                 f"{c.get('minutes', '?')} min · tools: {', '.join(c.get('tools') or []) or '-'}"
                                 for i, c in enumerate(chunks, 1)] or ["(no plan yet)"])
    mp = s.get("map") or {}
    if mp.get("nodes"):
        lines += ["", "## Knowledge map", "nodes: " + "; ".join(f"{n['id']} \"{n.get('label')}\" {n.get('kind')} {n.get('status')}" for n in mp["nodes"])]
        if mp.get("edges"):
            lines.append("edges: " + "; ".join(f"{e['source']} -> {e['target']} ({e.get('kind')}: {e.get('relation') or '-'}; "
                                               f"{_cut(e.get('summary'), 80) or '-'})" for e in mp["edges"]))
    used_checks = sorted(set(checks_in(s)) | set(questions_in(s)))
    lines += ["", "## Ids already used",
              f"checks / questions: {', '.join(used_checks) or '-'}",
              f"flashcards: {', '.join(c['id'] for c in s.get('recall') or []) or '-'}",
              f"map nodes: {', '.join(n['id'] for n in mp.get('nodes') or []) or '-'}"]
    if s.get("recall"):
        lines += ["", "## Flashcards so far (prompt → answer: one card per fact)"] + [
            f"- {c['id']}: {_cut(c.get('prompt'), 90)} → {_cut(c.get('answer'), 80)}" for c in s["recall"]]
    if s.get("glossary"):
        lines += ["", "## Glossary terms already defined", ", ".join(g["term"] for g in s["glossary"])]
    if ctx["kind"] == "interview":
        lines += ["", "## The learning-tools catalogue (keys for `recommend`)"]
        lines += [f"- {t['key']} — {t['label']}: {t['blurb']}" for t in catalog.TOOLS]
    prev = (s.get("messages") or []) if ahead else (s.get("messages") or [])[:-1]
    if prev:
        lines += ["", "## The conversation so far (condensed, oldest first)", history(settle_interview(prev), history_chars)]
    if ahead:
        lines += ["", "## Their latest turn", "(none to answer: you are writing ahead, see the directive)"]
    else:
        latest = {k: msg[k] for k in ("text", "answers", "grades", "advance") if msg.get(k)}
        lines += ["", "## Their latest turn", json.dumps(latest, ensure_ascii=False)]
    lines += ["", "Return the next tutor turn " + (how_to_return or "as ONE JSON object that matches the schema") + "."]
    return "\n".join(lines)


def phases_for(s: dict, ctx: dict) -> list[str]:
    kind = ctx["kind"]
    if kind == "interview":
        return ["Reading up on the topic…", "Writing a few questions for you…"]
    if kind == "plan":
        return ["Reading your answers…", "Planning your route…", "Mapping the ideas…"]
    if kind == "interview-reply":
        return ["Reading your message…"]
    if kind == "plan-reply":
        return ["Reading your message…", "Reworking the route…"]
    if kind == "profile":
        return ["Updating your profile…", "Adjusting the route…"]
    if kind == "wrapup":
        return (["Checking your answer…"] if ctx.get("check") else []) + ["Writing your cheat sheet…", "Wrapping up…"]
    if kind == "check" and ctx.get("verdict") == "wrong" and not ctx.get("advance"):
        return ["Checking your answer…", "Finding another way in…", "Writing a fresh check…"]
    if kind == "text-check":
        return ["Reading your answer…", "Comparing it with the key idea…", "Writing the reply…"]
    if kind in ("teach", "check") and ctx.get("verdict") != "right-stay":
        n, c = chunk_by_id(s, ctx.get("chunk"))
        tools = set((c or {}).get("tools") or []) | set((s.get("profile") or {}).get("tools") or [])
        out = (["Checking your answer…"] if kind == "check" else []) + [f"Writing chunk {n}…"]
        out += [p for key, p in (("diagrams", "Drawing a diagram…"), ("interactive", "Building an interactive visualization…"),
                                 ("worked-examples", "Working an example step by step…"), ("checks", "Writing a quick check…")) if key in tools]
        return out
    return ["Thinking about your question…", "Writing an answer…"]


def pending_view(p: dict | None, now: float | None = None) -> dict | None:
    if not p:
        return None
    phases = p.get("phases") or ["Thinking…"]
    el = max(0.0, (time.time() if now is None else now) - float(p.get("started") or 0))
    return {"started": p.get("started"), "phase": phases[min(len(phases) - 1, int(el / PHASE_S))]}


# =========================================================================== merge (server-side guards)
def _sid(v, n: int = 40) -> str:
    return _SAFE_ID.sub("-", str(v or "").strip().lower()).strip("-")[:n]


def _text(v, n: int = CAP_MD) -> str:
    return str(v)[:n].strip() if isinstance(v, str) else ""


def _node_id(v) -> str:
    """A map node id as merge_map keys it (kebab-case, at most 60 characters); "" for anything else."""
    return _sid(v, 60).replace("_", "-").strip("-") if isinstance(v, str) else ""


def _options(raw) -> list[dict]:
    out, seen = [], set()
    for o in raw or []:
        if not isinstance(o, dict):
            continue
        v, lab = _text(o.get("value"), 80), _text(o.get("label"), 300)
        if not v or v in seen:
            continue
        seen.add(v)
        item = {"value": v, "label": lab or v}
        if _text(o.get("hint"), 300):
            item["hint"] = _text(o.get("hint"), 300)
        out.append(item)
    return out


def _unique(base: str, used: set, fallback: str) -> str:
    base = base or fallback
    i, cand = 2, base
    while cand in used:
        cand, i = f"{base}-{i}", i + 1
    used.add(cand)
    return cand


def tools_question(prompt: str = "", recommend=None) -> dict:
    """The `tools` question as the form shows it: the whole catalogue, the tutor's picks marked (>= 3, else the defaults)."""
    rec = []
    for k in recommend or []:
        if k in catalog.BY_KEY and k not in rec:
            rec.append(k)
    if len(rec) < 3:
        rec = [t["key"] for t in catalog.TOOLS if t["default"]]
    opts = catalog.for_form()
    for o in opts:
        o["recommended"] = o["value"] in rec
    return {"type": "question", "id": "tools", "mode": "tools", "prompt": prompt or "Which of these help you learn? Pick as many as you like.",
            "options": opts, "groups": [dict(g) for g in GROUPS], "recommend": rec}


def clean_blocks(raw: list, *, used_ids: set, first: bool, interviewing: bool = False) -> list[dict]:
    """Each block checked against its own type's fields; repaired where it can be, dropped where it cannot. The first
    (interview) turn keeps no plan and no check; a question id may repeat an earlier one only for an interview key
    re-asked before the plan (`interviewing`), so a later question can never take a check's id and be graded as it."""
    out, turn_q, widgets = [], set(), 0
    for b in raw or []:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "markdown":
            md = _text(b.get("md"))
            if md:
                out.append({"type": "markdown", "md": md})
        elif t == "diagram":
            src = b.get("source") if isinstance(b.get("source"), str) else ""
            eng = b.get("engine") if b.get("engine") in ("mermaid", "svg") else ("svg" if src.lstrip().lower().startswith(("<svg", "<?xml")) else "mermaid")
            if not src.strip() or (eng == "svg" and (len(src) > CAP_SVG or not view.sanitize_svg(src))) or (eng == "mermaid" and len(src) > CAP_MD):
                continue
            d = {"type": "diagram", "engine": eng, "source": src.strip()}
            if _text(b.get("caption"), 600):
                d["caption"] = _text(b.get("caption"), 600)
            out.append(d)
        elif t == "widget":
            html = _META_REFRESH.sub("", b.get("html")) if isinstance(b.get("html"), str) else ""
            if not html.strip() or len(html.encode("utf-8")) > CAP_WIDGET or widgets:
                continue
            widgets += 1
            h = b.get("height")
            w = {"type": "widget", "title": _text(b.get("title"), 120) or "Interactive", "html": html,
                 "height": max(120, min(900, int(h))) if isinstance(h, (int, float)) and not isinstance(h, bool) else 380}
            if _text(b.get("caption"), 600):
                w["caption"] = _text(b.get("caption"), 600)
            out.append(w)
        elif t == "question":
            mode = b.get("mode") if b.get("mode") in ("single", "multi", "scale", "text", "tools") else None
            prompt = _text(b.get("prompt"), 600)
            if not mode or (not prompt and mode != "tools"):
                continue
            if mode == "tools":
                if "tools" in turn_q:
                    continue
                q = tools_question(prompt, b.get("recommend") if isinstance(b.get("recommend"), list) else [])
                turn_q.add("tools")
                out.append(q)
                continue
            opts = _options(b.get("options"))
            if mode != "text" and len(opts) < 2:
                continue                                               # an option question without a usable option set
            base = _sid(b.get("id")) if _sid(b.get("id")) != "tools" else ""
            pool = turn_q if interviewing and base in INTERVIEW_KEYS else turn_q | used_ids
            q = {"type": "question", "id": _unique(base, pool, f"q{len(turn_q) + 1}"), "mode": mode, "prompt": prompt}
            turn_q.add(q["id"])
            if mode != "text":
                q["options"] = opts
            for k in ("allow_other", "optional"):
                if b.get(k) is True:
                    q[k] = True
            if _text(b.get("placeholder"), 200):
                q["placeholder"] = _text(b.get("placeholder"), 200)
            out.append(q)
        elif t == "check":
            prompt = _text(b.get("prompt"), 4000)
            if not prompt or first:
                continue
            c = {"type": "check", "id": _unique(_sid(b.get("id")) if _sid(b.get("id")) not in INTERVIEW_KEYS else "", used_ids | turn_q, f"k{len(used_ids) + 1}"),
                 "mode": "text", "prompt": prompt}
            used_ids.add(c["id"])
            opts, ans = _options(b.get("options")), _text(b.get("answer"), 2000)
            if b.get("mode") == "single" and len(opts) >= 2 and ans in {o["value"] for o in opts}:
                c["mode"], c["options"], c["answer"] = "single", opts, ans
            elif ans and b.get("mode") != "single":                   # a text check: `answer` = the key points to judge against
                c["answer"] = ans                                      # (a single check without a valid answer becomes text)
            c["explain"] = _text(b.get("explain"), 4000)
            node = _node_id(b.get("node"))
            if node:
                c["node"] = node                                       # the map node it tests (mastered on a right pick)
            out.append(c)
        elif t == "steps":
            steps = [{"md": _text(x.get("md"))} for x in b.get("steps") or [] if isinstance(x, dict) and _text(x.get("md"))]
            if steps:
                out.append({"type": "steps", "title": _text(b.get("title"), 200) or "Worked example", "steps": steps[:12]})
        elif t == "plan" and not first:
            chunks, seen = [], set()
            for c in b.get("chunks") or []:
                if not isinstance(c, dict) or not _text(c.get("title"), 200):
                    continue
                cid = _unique(_sid(c.get("id"), 20), seen, f"c{len(seen) + 1}")
                m = c.get("minutes")
                chunks.append({"id": cid, "title": _text(c.get("title"), 200), "goal": _text(c.get("goal"), 400),
                               "minutes": max(1, min(120, int(m))) if isinstance(m, (int, float)) and not isinstance(m, bool) else 5,
                               "tools": [k for k in (c.get("tools") or []) if isinstance(k, str) and k in catalog.BY_KEY]})
            if chunks:
                out = [x for x in out if x["type"] != "plan"]                  # one plan per turn: the last one
                out.append({"type": "plan", "chunks": chunks[:7]})
        # map / recall markers are the server's, never the model's; anything else is unknown
    for q in out:                                                      # question ids join the session's used ids
        if q["type"] == "question":
            used_ids.add(q["id"])
    if first and not any(b["type"] == "question" and b.get("mode") == "tools" for b in out):
        at = next((i for i, b in enumerate(out) if b["type"] == "question" and b.get("id") == "time"), None)
        if at is None:
            at = max([i + 1 for i, b in enumerate(out) if b["type"] == "question"] or [len(out)])
        out.insert(at, tools_question())
    return out


def merge_map(s: dict, nodes, edges, chunk: str | None, no_mastery: bool, keep_mastered: bool = False) -> tuple[list[str], list[str]]:
    """Upsert nodes and edges; returns (added ids, newly mastered ids). No node is newly mastered when `no_mastery`
    (a turn answering a wrong graded check, or one written ahead); no node falls back to `upcoming` once taught; with
    `keep_mastered` (a turn written ahead, blind to what the learner did since) no mastered node goes back to `learning`."""
    mp = s.setdefault("map", {"nodes": [], "edges": []})
    mp.setdefault("nodes", [])
    mp.setdefault("edges", [])
    by_id = {n["id"]: n for n in mp["nodes"]}
    added, mastered = [], []
    for raw in nodes or []:
        if not isinstance(raw, dict):
            continue
        nid = _sid(raw.get("id"), 60).replace("_", "-").strip("-")
        if not nid:
            continue
        status = raw.get("status") if raw.get("status") in STATUSES else "learning"
        old = by_id.get(nid)
        was = (old or {}).get("status")
        if no_mastery and status == "mastered" and was != "mastered":
            status = "learning"
        if was in ("learning", "mastered") and status == "upcoming":
            status = was
        if keep_mastered and was == "mastered":
            status = was
        n = old if old is not None else {"id": nid}
        n["label"] = _text(raw.get("label"), 80) or n.get("label") or nid
        n["kind"] = n.get("kind") or (raw.get("kind") if raw.get("kind") in NODE_KINDS else "concept")   # fixed once set
        n["status"] = status
        n["summary"] = _text(raw.get("summary"), 1200) or n.get("summary", "")
        if old is None:
            mp["nodes"].append(n)
            by_id[nid] = n
            added.append(nid)
        if status == "mastered" and was != "mastered":
            mastered.append(nid)
            if chunk:
                n["mastered_in"] = chunk
        if status in ("learning", "mastered") and chunk and not n.get("taught_in"):
            n["taught_in"] = chunk
    have = {(e["source"], e["target"]): e for e in mp["edges"]}
    ids = {e.get("id") for e in mp["edges"]}
    for raw in edges or []:
        if not isinstance(raw, dict):
            continue
        a, b = _sid(raw.get("source"), 60).replace("_", "-"), _sid(raw.get("target"), 60).replace("_", "-")
        if a not in by_id or b not in by_id or a == b:
            continue                                                   # an edge whose ends do not exist
        e = have.get((a, b))
        if e is None:
            k = len(ids) + 1
            while f"e{k}" in ids:
                k += 1
            e = {"id": f"e{k}", "source": a, "target": b}
            ids.add(e["id"])
            mp["edges"].append(e)
            have[(a, b)] = e
        e["kind"] = raw.get("kind") if raw.get("kind") in EDGE_KINDS else e.get("kind", "other")
        e["relation"] = _text(raw.get("relation"), 60) or e.get("relation", "")
        e["summary"] = _text(raw.get("summary"), 1200) or e.get("summary", "")
    return added, mastered


def merge_recall(s: dict, cards, chunk: str | None) -> list[dict]:
    deck = s.setdefault("recall", [])
    used = {c["id"] for c in deck}
    out = []
    for raw in cards or []:
        if not isinstance(raw, dict) or not _text(raw.get("prompt"), 2000) or not _text(raw.get("answer"), 2000):
            continue
        c = {"id": _unique(_sid(raw.get("id")), used, f"r{len(used) + 1}"), "kind": raw.get("kind") if raw.get("kind") in CARD_KINDS else "definition",
             "prompt": _text(raw.get("prompt"), 2000), "answer": _text(raw.get("answer"), 2000), "ref": chunk}
        deck.append(c)
        out.append(c)
    return out


def merge_glossary(s: dict, entries) -> None:
    g = s.setdefault("glossary", [])
    by = {x["term"].lower(): x for x in g}
    for raw in entries or []:
        if not isinstance(raw, dict):
            continue
        term, d = _text(raw.get("term"), 120), _text(raw.get("definition"), 1200)
        if not term or not d:
            continue
        if term.lower() in by:
            by[term.lower()]["definition"] = d
        else:
            by[term.lower()] = {"term": term, "definition": d}
            g.append(by[term.lower()])


def _map_note(s: dict, added: list[str], mastered: list[str]) -> str:
    label = {n["id"]: n.get("label") or n["id"] for n in (s.get("map") or {}).get("nodes") or []}

    def names(ids):
        xs = [f"*{label.get(i, i)}*" for i in ids[:3]]
        return ", ".join(xs) + (f" and {len(ids) - 3} more" if len(ids) > 3 else "")
    added = [a for a in added if a not in mastered]
    parts = []
    if mastered:
        parts.append(f"{names(mastered)} mastered")
    if added:
        parts.append(f"added {names(added)}")
    note = "; ".join(parts)
    return note[:1].upper() + note[1:] + "." if note else ""


def merge(s: dict, obj: dict, ctx: dict, turn_id: str, now: float | None = None, *, ahead: bool = False) -> dict:
    """Fold one validated tutor turn into the session (in place) and return the tutor message it became. `ctx` is the
    learner turn's own (classify); `ahead` = `obj` was written ahead (a prefetch), blind to what the learner did since: it
    lands exactly on the chunk `ctx` names, keeps the plan, and its own mastery claims are ignored."""
    now = time.time() if now is None else now
    first = not tutor_messages(s)
    used_ids = set(checks_in(s)) | set(questions_in(s))
    blocks = clean_blocks(obj.get("blocks") or [], used_ids=used_ids, first=first, interviewing=not plan_chunks(s))
    if ahead:
        blocks = [b for b in blocks if b["type"] != "plan"]            # written for the route as it was: never a new plan
    if not blocks:
        raise ValueError("the tutor's turn had no block the app can show")
    # the plan block -> session.plan (statuses kept for the ids that survive)
    pb = next((b for b in reversed(blocks) if b["type"] == "plan"), None)
    if pb:
        old = {c["id"]: c.get("status") for c in plan_chunks(s)}
        s["plan"] = {"chunks": [{**c, "status": old.get(c["id"], "upcoming")} for c in pb["chunks"]]}
    elif ctx.get("kind") == "plan" and any(b["type"] == "question" for b in blocks):
        s["followups"] = int(s.get("followups") or 0) + 1              # the one follow-up question before planning
    ids = [c["id"] for c in plan_chunks(s)]
    # stage / chunk: the directive decides where a turn lands; the model only chooses where the directive leaves a choice
    stage = obj.get("stage") if obj.get("stage") in ("interview", "plan", "teach", "done") else "teach"
    chunk = obj.get("chunk") if isinstance(obj.get("chunk"), str) else None
    kind, cur, started = ctx.get("kind"), current_chunk(s), bool(taught_chunks(s))
    here = cur if cur in ids else ((next_chunk(s, None) or {}).get("id") or (ids[0] if ids else None))
    if first or not ids:
        stage, chunk = "interview", None                               # no plan yet: still interviewing (a follow-up)
    elif kind == "wrapup":
        stage, chunk = "done", here
    elif not started:                                                  # the plan is on screen, nothing taught yet
        if (kind == "teach" or (kind == "check" and (ctx.get("verdict") == "right" or ctx.get("advance")))
                or (kind == "plan-reply" and stage == "teach")):          # plan-reply may begin, only with the first chunk
            stage, chunk = "teach", ctx.get("chunk") if ctx.get("chunk") in ids else here
        else:
            stage, chunk = "plan", None                                # a plan / plan-reply / profile turn: never `done`
    elif kind == "teach" or (kind == "check" and (ctx.get("verdict") == "right" or ctx.get("advance"))):
        allowed = [c for c in ((ctx.get("chunk"),) if ahead else (ctx.get("chunk"), cur)) if c in ids]   # the chunk it was told
        stage, chunk = "teach", chunk if chunk in allowed else (allowed[0] if allowed else here)        # to teach (or staying put)
    else:                                                              # question, profile, right-stay, a wrong answer, a text
        stage, chunk = ("done" if s.get("stage") == "done" else "teach"), here   # check: the directive keeps them where they are
    # a question while a check is open: the open check is asked again at the end (the model's own check, if any, dropped)
    oc = checks_in(s).get(ctx["open"]) if kind == "question" and ctx.get("open") else None
    if oc:
        blocks = [b for b in blocks if b["type"] != "check"]
        used = set(checks_in(s)) | set(questions_in(s))
        k = 1 + max([int(x[1:]) for x in used if re.fullmatch(r"k\d+", x)] or [0])
        while f"k{k}" in used:
            k += 1
        blocks.append({**{f: oc[f] for f in ("mode", "prompt", "options", "answer", "explain", "node") if f in oc},
                       "type": "check", "id": f"k{k}", "again": oc.get("again") or oc["id"]})
    # map, deck, glossary
    no_mastery = ctx.get("verdict") == "wrong" or bool(oc) or ahead
    # a right single-check answer masters the node the check tests, whoever writes the reply (the model, or a turn written
    # ahead); which node is decided on the map as the learner answered, before the reply's own changes land
    ck = checks_in(s).get(ctx["check"]) if ctx.get("check") and ctx.get("verdict") in ("right", "right-stay") else None
    tested = tested_nodes(s, ck) if ck else []
    added, mastered = merge_map(s, obj.get("map_nodes"), obj.get("map_edges"), chunk, no_mastery, keep_mastered=ahead)
    for nid in tested:
        n = next(x for x in s["map"]["nodes"] if x["id"] == nid)
        if n.get("status") != "mastered":
            n["status"] = "mastered"
            if chunk:
                n["mastered_in"] = chunk
                n.setdefault("taught_in", ck.get("_chunk") or chunk)
            mastered.append(nid)
    cards = merge_recall(s, obj.get("recall"), chunk)
    merge_glossary(s, obj.get("glossary"))
    markers = []
    if cards:
        markers.append({"type": "recall", "cards": cards})
    if added or mastered:
        markers.append({"type": "map", "added": added, "mastered": mastered, "note": _map_note(s, added, mastered)})
    if markers:
        at = len(blocks) - 1 if blocks[-1]["type"] == "check" else len(blocks)
        blocks[at:at] = markers
    qr = []
    for x in obj.get("quick_replies") or []:
        x = _text(x, 60)
        if x and x not in qr:
            qr.append(x)
    msg = {"id": turn_id, "role": "tutor", "ts": now, "stage": stage, "blocks": blocks, "quick_replies": qr[:4]}
    if chunk:
        msg["chunk"] = chunk
    s.setdefault("messages", []).append(msg)
    s["stage"] = stage
    if first and not s.get("renamed"):
        s["title"] = re.sub(r"\s+", " ", _text(obj.get("title"), 80)).strip() or s.get("title") or s.get("topic")
    refresh_statuses(s)
    return msg


# =========================================================================== the adapter General runs on
def neutral_cwd(opts: dict) -> Path:
    p = Path(opts.get("cwd") or Path(tempfile.gettempdir()) / "learner-general")
    p.mkdir(parents=True, exist_ok=True)
    return p


def make_adapter(cfg: cfgmod.Config, name: str | None = None):
    """adapters.make, but for a `claude` profile a copy with General's extra CLI args and system-prompt mode, and for a
    command profile with `system_prompt = "agent"` a copy that prepends the role prompt (the shared profile is never touched)."""
    prof = cfg.profile(name)
    if prof.kind == "claude":
        g = cfg.general
        o = dict(prof.options)
        extra = list(o.get("extra_args", ["--no-session-persistence"]))
        extra += [a for a in g.get("claude_args") or [] if a not in extra]
        o["extra_args"] = extra
        o["system_prompt_mode"] = g.get("system_prompt") or "append"
        prof = replace(prof, options=o)
        cfg = replace(cfg, profiles={**cfg.profiles, prof.name: prof})
    elif prof.kind == "command" and str(prof.options.get("system_prompt", "prepend")) == "agent":
        # OpenCode-style profiles select the role by agent file (.opencode/agent/<role>.md), which the neutral cwd cannot
        # see: General sends the role prompt in the message instead (and no --agent)
        prof = replace(prof, options={**prof.options, "system_prompt": "prepend"})
        cfg = replace(cfg, profiles={**cfg.profiles, prof.name: prof})
    return adapters.make(prof.name, cfg)


# =========================================================================== the tutor
class Tutor:
    """One per server: the adapter, the store, the semaphore; every turn runs on its own background thread."""

    def __init__(self, cfg: cfgmod.Config, data: Path | str, *, adapter_name: str | None = None, adapter=None, cwd: Path | None = None,
                 log: bool = True, prefetch: bool | None = None, library: Path | str = "output"):
        self.cfg, self.opts = cfg, {**cfgmod.GENERAL_DEFAULTS, **dict(cfg.general)}
        self.store = Store(Path(data) / "general")
        self.library = Path(library)                                    # the Research library (output/) that Save → library writes into
        self.adapter = adapter or make_adapter(cfg, adapter_name)
        self.rcfg = replace(cfg, timeout_s=int(self.opts["timeout_s"]))
        self.cwd = Path(cwd) if cwd else neutral_cwd(self.opts)
        self.sem = threading.BoundedSemaphore(max(1, int(self.opts["parallel"])))
        self.log = log
        self._ready: tuple[bool, str] | None = None
        self._threads: dict[str, threading.Thread] = {}
        self._cancels: dict[str, threading.Event] = {}                  # session id -> its running turn's cancel event
        # writing ahead: one background call per session for the next chunk / the wrap-up, on its own semaphore
        self.prefetch = bool(self.opts.get("prefetch", True)) if prefetch is None else bool(prefetch)
        self.psem = threading.BoundedSemaphore(max(1, int(self.opts.get("prefetch_parallel") or 1)))
        self._pthreads: dict[str, threading.Thread] = {}
        self._pcancels: dict[str, threading.Event] = {}                 # session id -> its prefetch's cancel event
        self._pcalls: set[str] = set()                                  # prefetch turn ids whose call has begun
        self.recovered = self.store.recover()

    # ---- info
    def tier_effort(self, kind: str) -> tuple[str | None, str | None]:
        if kind == "interview":
            return self.opts["interview_tier"] or None, self.opts["interview_effort"] or None
        return self.opts["tier"] or None, self.opts["effort"] or None

    def describe(self) -> dict:
        tier, effort = self.tier_effort("teach")
        it, ie = self.tier_effort("interview")
        return {"adapter": self.adapter.name, "model": self.adapter.profile.model_for(tier) or "(default)", "tier": tier, "effort": effort,
                "interview_tier": it, "interview_effort": ie, "interview_model": self.adapter.profile.model_for(it) or "(default)"}

    def available(self) -> tuple[bool, str]:
        if self._ready is None:
            try:
                self._ready = self.adapter.available()
            except Exception as e:  # noqa: BLE001
                self._ready = (False, f"{type(e).__name__}: {e}")
        return self._ready

    def _need_adapter(self) -> None:
        ok, detail = self.available()
        if not ok:
            raise AdapterUnavailable(f"adapter '{self.adapter.name}' is not usable here: {detail} (see `uv run harness doctor`)")

    # ---- reads
    def public(self, s: dict) -> dict:
        out = view.render_session({k: v for k, v in s.items() if k not in ("pending", "prefetch")})
        out["done"], out["total"] = progress(s)
        out["pending"] = pending_view(s.get("pending"))
        out["next"] = self.next_view(s)
        return out

    def next_view(self, s: dict) -> dict | None:
        """What moving on shows next, for the browser: {kind: teach|wrapup, chunk, n, of, title, ready, writing} or None.
        `ready` = written ahead already (moving on is instant); `writing` = being written in the background now."""
        target = next_item(s)
        if not target:
            return None
        n, c = (0, None) if target == WRAPUP else chunk_by_id(s, target)
        p = s.get("prefetch") or {}
        live = p.get("target") == target and p.get("basis") == basis(s, target)
        waited = live and (s.get("pending") or {}).get("turn") == p.get("turn")
        return {"kind": "wrapup" if target == WRAPUP else "teach", "chunk": None if target == WRAPUP else target, "n": n or None,
                "of": len(plan_chunks(s)), "title": (c or {}).get("title"), "ready": bool(live and p.get("status") == "ready"),
                "writing": bool(live and p.get("status") == "running" and not waited)}

    def _load(self, sid: str) -> dict:
        try:
            check_id(sid)
        except ValueError:
            raise NotFound("no such session") from None
        s = self.store.load(sid)
        if not s:
            raise NotFound("no such session")
        return s

    def _lock(self, sid: str):
        try:
            return self.store.lock(sid)
        except ValueError:
            raise NotFound("no such session") from None

    def get(self, sid: str) -> dict:
        return self.public(self._load(sid))

    def list(self) -> list[dict]:
        return self.store.list()

    # ---- writes
    def create(self, topic) -> dict:
        topic = validate_topic(topic)
        self._need_adapter()
        sid = self.store.new_id(topic)
        with self.store.lock(sid):
            s = new_session(sid, topic)
            d = self.describe()
            s["adapter"], s["model"] = d["adapter"], d["model"]
            msg = {"id": "u" + secrets.token_hex(4), "role": "learner", "ts": time.time(), "text": topic}
            s["messages"].append(msg)
            self._start(s, msg)
            return self.public(s)

    def send(self, sid: str, body: dict) -> dict:
        payload = validate_payload(body)
        self._need_adapter()
        with self._lock(sid):
            s = self._load(sid)
            if s.get("pending"):
                raise Busy("your tutor is still writing the last turn")
            ms = s["messages"]
            if ms and ms[-1].get("role") == "learner":
                ms.pop()                                               # a re-send replaces the unanswered learner turn
            s["error"] = None
            msg = {"id": "u" + secrets.token_hex(4), "role": "learner", "ts": time.time(), "text": payload["text"]}
            if payload["answers"]:
                msg["answers"] = payload["answers"]
            if payload["advance"]:
                msg["advance"] = True
            learner_effects(s, msg)
            ms.append(msg)
            ctx = classify(s, msg)
            self._reconcile(s, start=False)                            # a profile edit can leave the turn written ahead stale
            if not self._serve_ahead(s, ctx):
                self._start(s, msg, ctx)
            return self.public(s)

    def stop(self, sid: str) -> dict:
        """Abandon the pending turn. A turn that was waiting on the chunk written ahead only stops waiting: that call goes on
        in the background (it is the prefetch's, not this turn's), and sending again picks it up."""
        with self._lock(sid):
            s = self._load(sid)
            if s.get("pending"):
                s["pending"] = None
                self.store.save(s)
            self._cancel(sid)                                          # kill the call: its slot and its cost end now
            return self.public(s)

    def delete(self, sid: str) -> bool:
        with self._lock(sid):
            s = self._load(sid)
            self._cancel(sid)
            self._pcancel(sid)
            dirty = False
            if s.get("pending"):                                       # the turn dies with the delete: an Undo must not bring
                s["pending"], s["error"] = None, {"message": DELETED}   # back a session that spins on a call nobody runs
                dirty = True
            if (s.get("prefetch") or {}).get("status") == "running":   # nor one that waits on a prefetch nobody runs
                s["prefetch"], dirty = None, True
            if dirty:
                self.store.save(s, touch=False)
            return self.store.delete(sid)

    def pin(self, sid: str, body: dict) -> list[dict]:
        on = body.get("pinned")
        if not isinstance(on, bool):
            raise ValueError("send {\"pinned\": true} or {\"pinned\": false}")
        with self._lock(sid):
            s = self._load(sid)
            s["pinned"] = on
            self.store.save(s, touch=False)                            # pinning is not activity: the list order stays
        return self.list()

    def rename(self, sid: str, body: dict) -> list[dict]:
        title = check_title(body.get("title"))
        with self._lock(sid):
            s = self._load(sid)
            s["title"], s["renamed"] = title, True                     # `renamed`: the first turn's title no longer applies
            self.store.save(s, touch=False)
        return self.list()

    def restore(self, sid: str) -> list[dict]:
        try:
            ok = self.store.restore(check_id(sid))
        except ValueError:
            raise NotFound("no such session") from None
        except FileExistsError as e:
            raise Conflict(str(e)) from None
        if not ok:
            raise NotFound("nothing in the trash for this session")
        return self.list()

    def export(self, sid: str, fmt: str) -> tuple[bytes, str, str]:
        """(body, content type, file name) for GET /api/sessions/<id>/export?format=html|md."""
        from . import exports
        if fmt not in exports.FORMATS:
            raise ValueError("format must be html or md")
        s = self._load(sid)
        return exports.build(s, fmt, self.public(s))

    def to_library(self, sid: str) -> dict:
        """POST /api/sessions/<id>/library: the knowledge map and the cheat sheet as a page in the Research library
        (library.py), listed on its home under Topics. Saving again rewrites it. `session.library` records when (and
        where) it was last saved, without touching `updated`. Returns {library, url} — url = where Research serves it."""
        from . import library
        urls = cfgmod.app_urls(self.cfg)
        with self._lock(sid):
            s = self._load(sid)
            card = library.save(s, self.library, general_url=urls["general"])
            s["library"] = {"saved": card["saved"], "path": card["file"], "cheat_sheet": card["cheat_sheet"], "ideas": card["ideas"]}
            self.store.save(s, touch=False)                            # saving a copy is not activity: the list order stays
        if self.log:
            print(f"[general] {sid} saved to the library: {self.library / card['file']}", flush=True)
        return {"library": s["library"], "url": urls["research"].rstrip("/") + "/" + card["file"]}

    def _cancel(self, sid: str) -> None:
        ev = self._cancels.pop(sid, None)
        if ev:
            ev.set()

    def wait(self, sid: str, timeout: float = 10.0) -> bool:
        """Tests and scripts: block until the session's turn thread and its prefetch thread have finished (and any thread
        those started in turn: a prefetch that lands starts the next one, a failed one waited on starts a normal call)."""
        end = time.time() + timeout
        while True:
            alive = [t for t in (self._threads.get(sid), self._pthreads.get(sid)) if t is not None and t.is_alive()]
            if not alive:
                return True
            if time.time() >= end:
                return False
            for t in alive:
                t.join(max(0.0, end - time.time()))

    # ---- one turn
    def _start(self, s: dict, msg: dict, ctx: dict | None = None) -> None:
        ctx = ctx or classify(s, msg)
        turn_id = "t" + secrets.token_hex(4)
        tier, effort = self.tier_effort(ctx["kind"])
        how = Runtime(self.adapter, self.rcfg, self.store.dir(s["id"]), progress="none", journal=False).how_to_return
        prompt = build_prompt(s, ctx, msg, history_chars=int(self.opts["history_chars"]), how_to_return=how)
        s["pending"] = {"turn": turn_id, "started": time.time(), "kind": ctx["kind"], "phases": phases_for(s, ctx)}
        self.store.save(s)
        cancel = self._cancels[s["id"]] = threading.Event()
        t = threading.Thread(target=self._run, args=(s["id"], turn_id, prompt, tier, effort, ctx, cancel), daemon=True, name=f"general-{s['id']}")
        self._threads[s["id"]] = t
        t.start()

    def _stale(self, sid: str, turn_id: str) -> bool:
        s = self.store.load(sid)
        return not s or not s.get("pending") or s["pending"].get("turn") != turn_id

    def _run(self, sid: str, turn_id: str, prompt: str, tier, effort, ctx: dict, cancel: threading.Event | None = None) -> None:
        t0, obj, rec = time.time(), None, {}
        with self.sem:
            if cancel is not None and cancel.is_set():
                return                                                 # stopped while it waited for a slot
            with self.store.lock(sid):                                 # (under the lock, so a delete cannot land between the check
                if self._stale(sid, turn_id):                          # and Runtime() recreating <id>/run/): stopped or deleted
                    return                                             # while it waited for a slot — no call at all
                rt = Runtime(self.adapter, self.rcfg, self.store.dir(sid), progress="none", cwd=self.cwd, concurrency=1)
            try:
                obj = asyncio.run(rt.agent(prompt, role=ROLE, schema=SCHEMA, tier=tier, effort=effort, label=f"general:{ctx['kind']}",
                                         cancel=cancel))
                rec = rt.records[-1] if rt.records else {}
            except Exception as e:  # noqa: BLE001 — the learner sees the message; the traceback goes to the terminal
                if not self.store.exists(sid):                         # deleted mid-call (its journal went with it): discarded
                    self.store.sweep(sid)
                    return
                traceback.print_exc()
                rec = {"error": f"{type(e).__name__}: {e}"}
        self._finish(sid, turn_id, obj, rec, ctx, time.time() - t0)

    def _finish(self, sid: str, turn_id: str, obj, rec: dict, ctx: dict, secs: float) -> None:
        with self.store.lock(sid):
            s = self.store.load(sid)
            if not s:
                self.store.sweep(sid)                                  # deleted mid-call: nothing to merge into
                return
            u = s.setdefault("usage", {"turns": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0})
            u["tokens_in"] = int(u.get("tokens_in") or 0) + int(rec.get("tokens_in") or 0)
            u["tokens_out"] = int(u.get("tokens_out") or 0) + int(rec.get("tokens_out") or 0)
            u["cost_usd"] = round(float(u.get("cost_usd") or 0) + float(rec.get("cost_usd") or 0), 6)
            stale = not s.get("pending") or s["pending"].get("turn") != turn_id
            err = None
            if not stale:
                u["turns"] = int(u.get("turns") or 0) + 1
                s["pending"] = None
                if obj is None:
                    err = rec.get("error") or "the tutor returned nothing"
                else:
                    try:
                        merge(s, obj, ctx, turn_id)
                    except Exception as e:  # noqa: BLE001
                        traceback.print_exc()
                        err = f"the tutor's turn could not be used: {e}"
                if err:
                    s["error"] = {"message": str(err)[:600]}
                self._reconcile(s, start=err is None)                  # write the next chunk ahead while they read this one
            self.store.save(s)
        if self.log:
            tok = int(rec.get("tokens_in") or 0) + int(rec.get("tokens_out") or 0)
            mark = "discarded (stopped)" if stale else ("✓" if not err else f"✗ — {err}")
            print(f"[general] {sid} {ctx['kind']} {secs:.1f}s" + (f" {tok / 1000:.1f}k tok" if tok else "")
                  + (f" ${rec['cost_usd']:.3f}" if rec.get("cost_usd") else "") + (" (repaired)" if rec.get("repaired") else "") + f" {mark}", flush=True)

    # ---- writing ahead (the prefetch)
    def _pcancel(self, sid: str) -> None:
        ev = self._pcancels.pop(sid, None)
        if ev:
            ev.set()

    def _reconcile(self, s: dict, *, start: bool = True) -> None:
        """Under the session's lock, before the caller saves: drop a prefetch that is no longer the next item (or was written
        for another plan / profile) and, with `start`, begin writing the next item ahead. The one the learner is waiting on is
        never touched; a failed one is not retried for the same target and basis."""
        p = s.get("prefetch")
        target = next_item(s)                                          # (switched off: nothing new starts, but one written
        if p:                                                          # already, e.g. before a restart, is still shown)
            if (s.get("pending") or {}).get("turn") == p.get("turn"):
                return
            if target and p.get("target") == target and p.get("basis") == basis(s, target):
                return
            self._pcancel(s["id"])
            s["prefetch"] = None
        if start and self.prefetch and target and not s.get("pending") and self.available()[0]:
            self._start_prefetch(s, target)

    def _start_prefetch(self, s: dict, target: str) -> None:
        sid = s["id"]
        if target == WRAPUP:
            ctx = {"kind": "wrapup", "session": sid, "stage": "done", "chunk": current_chunk(s), "ahead": "yes"}
        else:
            n, _ = chunk_by_id(s, target)
            ctx = {"kind": "teach", "session": sid, "stage": "teach", "chunk": target, "n": n, "of": len(plan_chunks(s)), "ahead": "yes"}
        turn_id = "t" + secrets.token_hex(4)
        tier, effort = self.tier_effort(ctx["kind"])
        how = Runtime(self.adapter, self.rcfg, self.store.dir(sid), progress="none", journal=False).how_to_return
        prompt = build_prompt(s, ctx, None, history_chars=int(self.opts["history_chars"]), how_to_return=how)
        s["prefetch"] = {"turn": turn_id, "target": target, "basis": basis(s, target), "started": time.time(), "status": "running"}
        cancel = self._pcancels[sid] = threading.Event()
        t = threading.Thread(target=self._run_prefetch, args=(sid, turn_id, prompt, tier, effort, ctx, cancel), daemon=True,
                             name=f"general-ahead-{sid}")
        self._pthreads[sid] = t
        t.start()                                                      # it waits for the caller's lock, so the save lands first

    def _serve_ahead(self, s: dict, ctx: dict) -> bool:
        """The learner's turn asks for the item written ahead: show it now (ready), or wait on its call (running). False =
        nothing to serve, the caller makes a normal call."""
        target = wanted(ctx)
        p = s.get("prefetch")
        if not target or not p or p.get("target") != target or p.get("basis") != basis(s, target):
            return False
        sid = s["id"]
        if p.get("status") == "ready":
            s["prefetch"] = None
            try:
                merge(s, p["obj"], ctx, p["turn"], ahead=True)
            except Exception:  # noqa: BLE001 — unusable: a normal call writes the turn instead
                traceback.print_exc()
                return False
            u = s.setdefault("usage", {"turns": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0})
            u["turns"] = int(u.get("turns") or 0) + 1
            self._reconcile(s)
            self.store.save(s)
            if self.log:
                print(f"[general] {sid} {ctx['kind']} {target}: written ahead, shown at once ✓", flush=True)
            return True
        if p.get("status") == "running" and p.get("turn") in self._pcalls:
            n, _ = chunk_by_id(s, target)
            phase = "Finishing your wrap-up…" if target == WRAPUP else f"Finishing chunk {n}…"
            s["pending"] = {"turn": p["turn"], "started": time.time(), "kind": ctx["kind"], "phases": [phase], "ctx": ctx, "ahead": True}
            self.store.save(s)
            return True
        if p.get("status") == "failed":                                # kept, so it is not written again for this target
            return False
        self._pcancel(sid)                                             # still waiting for a slot: a normal call now beats
        s["prefetch"] = None                                           # queueing behind another session's
        return False

    def _pstale(self, sid: str, turn_id: str) -> bool:
        s = self.store.load(sid)
        return not s or ((s.get("prefetch") or {}).get("turn") != turn_id and (s.get("pending") or {}).get("turn") != turn_id)

    def _run_prefetch(self, sid: str, turn_id: str, prompt: str, tier, effort, ctx: dict, cancel: threading.Event) -> None:
        t0, obj, rec = time.time(), None, {}
        label = f"general:ahead-{ctx['kind']}"
        with self.psem:
            if cancel.is_set():
                return                                                 # dropped while it waited for a slot
            with self.store.lock(sid):
                if self._pstale(sid, turn_id):
                    return
                rt = Runtime(self.adapter, self.rcfg, self.store.dir(sid), progress="none", cwd=self.cwd, concurrency=1)
                self._pcalls.add(turn_id)                              # from here a learner who moves on waits for this call
            try:
                obj = asyncio.run(rt.agent(prompt, role=ROLE, schema=SCHEMA, tier=tier, effort=effort, label=label, cancel=cancel))
                rec = rt.records[-1] if rt.records else {}
            except Exception as e:  # noqa: BLE001
                if not self.store.exists(sid):
                    self._pcalls.discard(turn_id)
                    self.store.sweep(sid)
                    return
                traceback.print_exc()
                rec = {"error": f"{type(e).__name__}: {e}"}
        self._finish_prefetch(sid, turn_id, obj, rec, ctx, time.time() - t0)

    def _finish_prefetch(self, sid: str, turn_id: str, obj, rec: dict, ctx: dict, secs: float) -> None:
        with self.store.lock(sid):
            self._pcalls.discard(turn_id)
            s = self.store.load(sid)
            if not s:
                self.store.sweep(sid)                                  # deleted mid-call
                return
            u = s.setdefault("usage", {"turns": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0})
            u["tokens_in"] = int(u.get("tokens_in") or 0) + int(rec.get("tokens_in") or 0)
            u["tokens_out"] = int(u.get("tokens_out") or 0) + int(rec.get("tokens_out") or 0)
            u["cost_usd"] = round(float(u.get("cost_usd") or 0) + float(rec.get("cost_usd") or 0), 6)
            p, pend = s.get("prefetch") or {}, s.get("pending") or {}
            err = None if obj is not None else (rec.get("error") or "the tutor returned nothing")
            if pend.get("turn") == turn_id:                            # the learner moved on and is waiting for this one
                pctx = pend.get("ctx") or {}
                s["pending"] = None
                if err is None:
                    try:
                        merge(s, obj, pctx, turn_id, ahead=True)
                    except Exception as e:  # noqa: BLE001
                        traceback.print_exc()
                        err = f"the tutor's turn could not be used: {e}"
                if p.get("turn") == turn_id:                           # shown: gone; failed: kept, so it is not retried
                    s["prefetch"] = None if err is None else {**p, "status": "failed", "error": str(err)[:600], "obj": None}
                last = (s.get("messages") or [{}])[-1]
                if err is None:
                    u["turns"] = int(u.get("turns") or 0) + 1
                    self._reconcile(s)
                    self.store.save(s)
                    mark = "✓ shown"
                elif last.get("role") == "learner" and pctx.get("kind"):
                    self._start(s, last, pctx)                         # they are already waiting: write it now, no Retry needed
                    mark = f"✗ — {err} (writing it now)"
                else:
                    s["error"] = {"message": str(err)[:600]}
                    self.store.save(s)
                    mark = f"✗ — {err}"
            elif p.get("turn") == turn_id:                             # written ahead, kept until they move on
                if err is None:
                    p.update(status="ready", obj=obj)
                else:
                    p.update(status="failed", error=str(err)[:600])
                self.store.save(s, touch=False)                        # not activity: the list order stays
                mark = "✓ ready" if err is None else f"✗ — {err}"
            else:
                self.store.save(s, touch=False)                        # its cost still counts
                mark = "discarded (no longer next)"
        if self.log:
            tok = int(rec.get("tokens_in") or 0) + int(rec.get("tokens_out") or 0)
            what = "wrap-up" if ctx.get("kind") == "wrapup" else ctx.get("chunk")
            print(f"[general] {sid} ahead {what} {secs:.1f}s" + (f" {tok / 1000:.1f}k tok" if tok else "")
                  + (f" ${rec['cost_usd']:.3f}" if rec.get("cost_usd") else "") + f" {mark}", flush=True)
