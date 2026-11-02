"""The learning tools a learner can ask for — the interview's multi-select, the tutor prompt and the docs all read this.

Each tool is something the tutor can actually do in a chat turn (a block type or a way of writing), so picking one
changes what the lessons contain. `default` = pre-selected when the tutor has no better guess for this learner.
"""
from __future__ import annotations

GROUPS = (
    ("see", "See it"),
    ("connect", "Connect it"),
    ("do", "Do it"),
    ("keep", "Keep it"),
)

TOOLS = (
    # see it
    {"key": "map", "group": "see", "label": "Knowledge map", "default": True,
     "blurb": "A live map of the ideas and how they connect. It grows as you learn and marks what you have mastered."},
    {"key": "diagrams", "group": "see", "label": "Diagrams", "default": True,
     "blurb": "Flowcharts, trees and structure pictures whenever a picture beats a paragraph."},
    {"key": "interactive", "group": "see", "label": "Interactive visualizations", "default": True,
     "blurb": "Sliders and small simulations you can poke at to see how a change ripples through."},
    {"key": "compare", "group": "see", "label": "Comparison tables", "default": False,
     "blurb": "The idea side by side with the ones it is most often confused with."},
    # connect it
    {"key": "analogies", "group": "connect", "label": "Analogies", "default": True,
     "blurb": "The new idea mapped onto something you already know, with where the analogy breaks."},
    {"key": "real-world", "group": "connect", "label": "Real-world cases", "default": False,
     "blurb": "Where the idea shows up in practice: products, decisions, headlines."},
    {"key": "story", "group": "connect", "label": "History & stories", "default": False,
     "blurb": "Who figured it out, what problem they were stuck on, and why it mattered."},
    {"key": "levels", "group": "connect", "label": "Three levels", "default": False,
     "blurb": "The same idea explained simply, then properly, then rigorously. Stop at the level you need."},
    # do it
    {"key": "worked-examples", "group": "do", "label": "Worked examples", "default": True,
     "blurb": "Step by step with real numbers, revealed one step at a time so you can try the next one first."},
    {"key": "socratic", "group": "do", "label": "Socratic questions", "default": False,
     "blurb": "Instead of telling you, the tutor asks the questions that lead you to the idea yourself."},
    {"key": "practice", "group": "do", "label": "Practice problems", "default": False,
     "blurb": "A short ladder from a warm-up to a stretch problem, with hints before solutions."},
    {"key": "code", "group": "do", "label": "Code", "default": False,
     "blurb": "Small snippets that make the idea run, in the language you use."},
    {"key": "teach-back", "group": "do", "label": "Teach-back", "default": False,
     "blurb": "You explain the idea in your own words; the tutor points out what is missing or off."},
    # keep it
    {"key": "checks", "group": "keep", "label": "Quick checks", "default": True,
     "blurb": "One question after each chunk, so you know it stuck before you move on."},
    {"key": "misconceptions", "group": "keep", "label": "Common traps", "default": False,
     "blurb": "The mistakes people usually make with this idea, named before you make them."},
    {"key": "recall", "group": "keep", "label": "Flashcards", "default": False,
     "blurb": "A spaced-recall deck built as you go, to practise tomorrow and next week (exports to Anki)."},
    {"key": "mnemonics", "group": "keep", "label": "Memory hooks", "default": False,
     "blurb": "Mnemonics and short rhymes for lists, orders and formulas worth memorising."},
    {"key": "cheatsheet", "group": "keep", "label": "Cheat sheet", "default": False,
     "blurb": "A one-screen summary at the end: the formulas, the rules of thumb, the traps."},
    {"key": "formal", "group": "keep", "label": "Formal notation", "default": False,
     "blurb": "The precise definitions and the maths, with derivations when they help."},
    {"key": "resources", "group": "keep", "label": "Further reading", "default": False,
     "blurb": "Where to go next: the best book chapter, course or article for your level."},
)

KEYS = tuple(t["key"] for t in TOOLS)
BY_KEY = {t["key"]: t for t in TOOLS}


def for_form() -> list[dict]:
    """The catalogue as the interview's `tools` question lists it (options carry their group)."""
    return [{"value": t["key"], "label": t["label"], "hint": t["blurb"], "group": t["group"], "recommended": t["default"]} for t in TOOLS]
