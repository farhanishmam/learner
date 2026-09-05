"""What a study page shows — the pedagogical blocks a learner can switch on or off.

One catalogue, two kinds of switch:

  - **agent** blocks (`recall`, `graphs`) are written by an extra agent after assembly. Off means the agent never runs
    (the `--no-recall` / `--graphs` pipeline flags). Turning one on later is `/upgrade`'s job.
  - **shown** blocks are produced by every standard/deep run and shown or hidden *at render time*. Flip them whenever
    you like — `uv run harness render <workdir> --hide exercises,tldr` / `--show all` — without re-running an agent.

The only state is `<workdir>/prefs.json` = {"hide": [...]}. No file means everything is on, so pages generated before
this module existed render exactly as they did. The blurbs are the plain-language text behind the (i) icons on the
upload form (`harness serve`); keep them short and free of jargon.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

DEPTHS: tuple[dict, ...] = (
    {"key": "quick", "label": "Quick", "tag": "cheapest",
     "blurb": "A fast first draft: note-takers plus one writer. Nothing is double-checked against the source. "
              "Good for deciding whether a document is worth a proper read."},
    {"key": "standard", "label": "Standard", "tag": "recommended",
     "blurb": "The full page. Every concept (or section) gets its own explainer, and a separate checker compares it with the "
              "source and re-runs the numbers. Diagrams, lineage and the cross-cutting summaries are all included."},
    {"key": "deep", "label": "Deep", "tag": "most careful",
     "blurb": "Standard, plus a second independent checker on every card, two blind solvers on every exercise, and a critic "
              "who looks for gaps at the end. Slowest and most expensive; the most trustworthy."},
)


@dataclass(frozen=True)
class Toggle:
    key: str
    label: str
    blurb: str                       # what the (i) icon says — simple words, two sentences at most
    applies_to: tuple[str, ...]      # "paper", "book"
    kind: str                        # "agent" (a pipeline flag) or "shown" (render-time visibility)
    default: bool = True
    note: str = ""                   # tiny caption under the label on the form


CATALOG: tuple[Toggle, ...] = (
    Toggle("recall", "Active recall deck",
           "A deck of flashcard-style prompts you answer from memory a day later and a week later. Pulling an answer out "
           "of your head is what makes it stick — far stronger than re-reading.",
           ("paper", "book"), "agent", True, "+1 agent"),
    Toggle("graphs", "Interactive concept map",
           "A clickable diagram of the ideas in the document and how they connect, each linked to where it is explained. "
           "Good for seeing the big picture and which idea depends on which.",
           ("paper", "book"), "agent", False, "+1 agent"),
    Toggle("tldr", "Summary at three levels",
           "The same summary told three ways: for a 12-year-old, for a student, and for an expert. Start at the level that "
           "feels comfortable and move up.",
           ("paper", "book"), "shown"),
    Toggle("prereq", "Before you read",
           "What the document assumes you already know, each with a short refresher, so you can fill gaps before you start.",
           ("paper", "book"), "shown"),
    Toggle("lineage", "Lineage timeline",
           "A timeline of the work this paper built on and the work that later built on it, with a confidence tag on every "
           "entry so you know what was actually confirmed.",
           ("paper",), "shown"),
    Toggle("walkthrough", "End-to-end walkthrough",
           "The method traced from input to output, step by step, so you see how the separate concepts fit together into "
           "one procedure.",
           ("paper",), "shown"),
    Toggle("results", "Results, decoded",
           "Each headline claim with its evidence, how to read the table or plot it comes from, and what to be skeptical about.",
           ("paper",), "shown"),
    Toggle("limitations", "Limitations",
           "What the paper admits it cannot do, and which later work addressed each limitation.",
           ("paper",), "shown"),
    Toggle("selfcheck", "Self-check questions",
           "Questions with hidden answers at the end of the page. Try each one before revealing: it tests whether you "
           "understood, not just whether the words look familiar.",
           ("paper",), "shown"),
    Toggle("quickcheck", "Quick checks per section",
           "Two or three questions with hidden answers after every section, so you catch a gap while the material is still fresh.",
           ("book",), "shown"),
    Toggle("exercises", "Exercises with solutions",
           "A ladder of problems from warm-ups to stretch, each with a hint and a fully worked solution. A second agent "
           "solves each one blind so mistakes in the solutions get caught.",
           ("book",), "shown"),
    Toggle("diagrams", "Generated diagrams",
           "Pictures drawn for the page — flow charts, sketches and plots — wherever a picture beats a paragraph. Figures "
           "cropped from the PDF itself are always kept.",
           ("paper", "book"), "shown"),
    Toggle("glossary", "Glossary",
           "Short definitions of every term the page introduces, collected in one place.",
           ("paper", "book"), "shown"),
    Toggle("cheatsheet", "Cheat sheet",
           "A one-screen summary of the formulas, rules and facts worth remembering — and, for a book, the bridge to the next chapter.",
           ("paper", "book"), "shown"),
    Toggle("further", "Further reading",
           "Where to go next: the most useful references, with a line on why each one is worth your time.",
           ("paper", "book"), "shown"),
    Toggle("verification", "Verification notes",
           "A section listing what the independent checks could not confirm, so you can judge for yourself. Hiding it does "
           "not remove the small 'verify' badges inside the text.",
           ("paper", "book"), "shown"),
)

BY_KEY: dict[str, Toggle] = {t.key: t for t in CATALOG}
KEYS: tuple[str, ...] = tuple(t.key for t in CATALOG)
AGENT_KEYS: tuple[str, ...] = tuple(t.key for t in CATALOG if t.kind == "agent")
SHOWN_KEYS: tuple[str, ...] = tuple(t.key for t in CATALOG if t.kind == "shown")
FILE = "prefs.json"


# --------------------------------------------------------------------------- parsing
def parse_keys(spec: str | list | tuple | None) -> list[str]:
    """'a,b' | ['a', 'b'] -> validated keys. 'none' / '' -> []. 'all' -> every key. Unknown keys raise ValueError."""
    if spec is None:
        return []
    items = spec if isinstance(spec, (list, tuple)) else [x for x in str(spec).replace(";", ",").split(",")]
    keys: list[str] = []
    for raw in items:
        k = str(raw).strip().lower().replace("-", "").replace("_", "")
        if not k or k == "none":
            continue
        if k == "all":
            return list(KEYS)
        alias = {"graph": "graphs", "conceptmap": "graphs", "map": "graphs", "recalldeck": "recall", "summary": "tldr",
                 "prerequisites": "prereq", "selfchecks": "selfcheck", "quickchecks": "quickcheck", "exercise": "exercises",
                 "cheat": "cheatsheet", "furtherreading": "further", "verify": "verification"}.get(k, k)
        if alias not in BY_KEY:
            raise ValueError(f"unknown block {raw!r}; choose from {', '.join(KEYS)}")
        if alias not in keys:
            keys.append(alias)
    return keys


# --------------------------------------------------------------------------- state
def read(workdir: Path | str) -> dict:
    p = Path(workdir) / FILE
    if not p.exists():
        return {"hide": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"hide": []}
    hide = data.get("hide") if isinstance(data, dict) else None
    return {"hide": [k for k in (hide or []) if k in BY_KEY]}


def write(workdir: Path | str, hide: list[str] | tuple[str, ...] | set[str]) -> Path:
    p = Path(workdir) / FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    keys = [k for k in KEYS if k in set(hide)]
    p.write_text(json.dumps({"hide": keys}, indent=2) + "\n", encoding="utf-8")
    return p


def update(workdir: Path | str, hide: str | list | None = None, show: str | list | None = None) -> list[str]:
    """Apply --hide / --show to prefs.json and return the resulting hidden list. `--show all` clears everything."""
    current = set(read(workdir)["hide"])
    current |= set(parse_keys(hide))
    current -= set(parse_keys(show))
    write(workdir, current)
    return [k for k in KEYS if k in current]


def show_map(workdir: Path | str | None) -> dict[str, bool]:
    """key -> whether the renderer should show that block. No workdir / no file -> everything on."""
    hidden = set(read(workdir)["hide"]) if workdir else set()
    return {k: k not in hidden for k in KEYS}


# --------------------------------------------------------------------------- for the UI
def for_form() -> list[dict]:
    """The catalogue as the upload form (and /api/health) sees it."""
    return [{**asdict(t), "applies_to": list(t.applies_to)} for t in CATALOG]
