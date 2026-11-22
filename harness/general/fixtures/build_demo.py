"""The scripted session the front end plays with ?demo=1 (and the design fixture): a learner studying Bayes' theorem,
stopped in the middle of the second chunk so every kind of block is on screen.

  uv run python -m harness.general.fixtures.build_demo     -> harness/general/fixtures/demo-session.json (source)
                                                            + harness/general/static/demo.json (rendered, what the browser loads)
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import catalog
from ..view import render_session

HERE = Path(__file__).parent
T0 = 1793450000.0                                    # a fixed clock so the fixture is reproducible


BASE_RATE_WIDGET = r"""<style>
  body { margin: 0; font-family: var(--sans); color: var(--text); font-size: 14px; }
  .ctl { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: .7rem 1.2rem; margin-bottom: .9rem; }
  label { display: flex; flex-direction: column; gap: .3rem; font-size: .76rem; font-weight: 600; color: var(--text-2); }
  label output { font-weight: 700; color: var(--accent); font-variant-numeric: tabular-nums; font-size: .9rem; }
  input[type=range] { width: 100%; accent-color: var(--accent); }
  svg { width: 100%; height: auto; display: block; }
  .key { display: flex; flex-wrap: wrap; gap: .3rem 1rem; font-size: .74rem; color: var(--text-2); margin-top: .55rem; }
  .key i { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: .35em; vertical-align: -.05em; }
  .res { margin-top: .8rem; font-size: .95rem; line-height: 1.55; }
  .res b { font-variant-numeric: tabular-nums; }
  .big { font-family: var(--serif); font-size: 1.45rem; font-weight: 600; color: var(--accent); font-variant-numeric: tabular-nums; }
</style>
<div class="ctl">
  <label>How common is the disease? <output id="pv"></output><input id="p" type="range" min="0.1" max="20" step="0.1" value="1"></label>
  <label>Sensitivity: sick people who test positive <output id="sv"></output><input id="s" type="range" min="50" max="100" step="1" value="90"></label>
  <label>False-positive rate: healthy people who test positive <output id="fv"></output><input id="f" type="range" min="0" max="30" step="0.5" value="9"></label>
</div>
<svg id="g" viewBox="0 0 492 194" role="img" aria-label="1,000 people, coloured by whether they are sick and what their test says"></svg>
<div class="key"><span><i style="background:var(--accent)"></i>sick, tests positive</span><span><i style="background:var(--c-pitfall)"></i>healthy, tests positive</span><span><i style="background:var(--c-history)"></i>sick, test misses it</span><span><i style="background:var(--border-2)"></i>healthy, tests negative</span></div>
<div class="res">Of the <b id="np"></b> people who test positive, only <b id="tp"></b> are actually sick.<br>P(sick | positive) = <span class="big" id="post"></span></div>
<script>
(function () {
  var g = document.getElementById("g"), NS = "http://www.w3.org/2000/svg", dots = [];
  for (var i = 0; i < 1000; i++) {
    var c = document.createElementNS(NS, "circle");
    c.setAttribute("cx", 6 + (i % 50) * 9.8); c.setAttribute("cy", 6 + Math.floor(i / 50) * 9.6); c.setAttribute("r", 3.6);
    g.appendChild(c); dots.push(c);
  }
  function val(id) { return +document.getElementById(id).value; }
  function upd() {
    var p = val("p"), s = val("s"), f = val("f");
    document.getElementById("pv").textContent = p + "%";
    document.getElementById("sv").textContent = s + "%";
    document.getElementById("fv").textContent = f + "%";
    var sick = Math.round(10 * p), tp = Math.round(sick * s / 100), fp = Math.round((1000 - sick) * f / 100);
    dots.forEach(function (d, i) {
      d.style.fill = i < tp ? "var(--accent)" : i < sick ? "var(--c-history)" : i < sick + fp ? "var(--c-pitfall)" : "var(--border-2)";
    });
    var post = (p * s) / (p * s + (100 - p) * f) * 100;
    document.getElementById("np").textContent = tp + fp;
    document.getElementById("tp").textContent = tp;
    document.getElementById("post").textContent = (isFinite(post) ? post.toFixed(1) : "—") + "%";
  }
  ["p", "s", "f"].forEach(function (id) { document.getElementById(id).addEventListener("input", upd); });
  upd();
})();
</script>"""


def tools_question() -> dict:
    opts = catalog.for_form()
    for o in opts:                                   # what the tutor recommends for *this* learner (intuition-first, visual)
        o["recommended"] = o["value"] in ("map", "analogies", "interactive", "worked-examples", "checks", "recall")
    return {"type": "question", "id": "tools", "mode": "tools", "prompt": "Which of these help you learn? Pick as many as you like.",
            "options": opts, "groups": [{"key": k, "label": v} for k, v in catalog.GROUPS]}


def session() -> dict:
    msgs = []

    def add(role, minutes, **kw):
        msgs.append({"id": f"m{len(msgs) + 1}", "role": role, "ts": T0 + minutes * 60, **kw})

    add("learner", 0, text="Bayes' theorem")
    add("tutor", 0.2, stage="interview", blocks=[
        {"type": "markdown", "md": "Bayes' theorem is how you **update a belief when new evidence arrives** — it sits under medical tests, spam filters and most of machine learning. Before I plan anything, a few quick questions so the lessons fit you."},
        {"type": "question", "id": "goal", "mode": "single", "allow_other": True, "prompt": "What do you want to be able to do with it?",
         "options": [{"value": "exam", "label": "Solve exam problems", "hint": "Fast, reliable setups for textbook questions"},
                     {"value": "work", "label": "Use it at work", "hint": "A/B tests, diagnostics, classifiers"},
                     {"value": "intuition", "label": "Finally get the intuition", "hint": "Why it works, not just the formula"},
                     {"value": "teach", "label": "Explain it to someone", "hint": "A clear story you can retell"},
                     {"value": "curious", "label": "Just curious"}]},
        {"type": "question", "id": "level", "mode": "scale", "prompt": "How comfortable are you with probability?",
         "options": [{"value": "new", "label": "New to it", "hint": "What does P(A) mean?"},
                     {"value": "basics", "label": "The basics", "hint": "Coin flips, dice, P(A and B)"},
                     {"value": "conditional", "label": "Conditional probability", "hint": "I can read P(A | B)"},
                     {"value": "fluent", "label": "Fluent", "hint": "Give me depth and rigour"}]},
        {"type": "question", "id": "probe", "mode": "text", "optional": True,
         "prompt": "In your own words, what does $P(\\text{rain} \\mid \\text{clouds})$ mean?", "placeholder": "Skip this if you are not sure — that tells me something too."},
        tools_question(),
        {"type": "question", "id": "time", "mode": "single", "prompt": "How much time do you have?",
         "options": [{"value": "15m", "label": "About 15 minutes"}, {"value": "1h", "label": "About an hour"}, {"value": "multi", "label": "A few sessions"}]},
    ])
    add("learner", 2.5, answers={"goal": "intuition", "level": "basics", "probe": "the chance it rains if it's already cloudy?",
                                 "tools": ["map", "analogies", "interactive", "worked-examples", "checks", "recall"], "time": "1h"},
        text="**Goal** Finally get the intuition · **Level** The basics · **Probe** “the chance it rains if it's already cloudy?” · **Tools** Knowledge map, Analogies, Interactive visualizations, Worked examples, Quick checks, Flashcards · **Time** About an hour")
    add("tutor", 3, stage="plan", blocks=[
        {"type": "markdown", "md": "Your probe answer is right: *given that it is cloudy, how likely is rain?* That is the whole foundation, so we can move quickly. Here is the route I'd take — about 35 minutes, intuition first, the formula only once it is obvious."},
        {"type": "plan", "chunks": [
            {"id": "c1", "title": "Zooming in: conditional probability", "goal": "Read $P(A \\mid B)$ as “the share of B's world where A also happens.”", "minutes": 6, "tools": ["analogies", "diagrams", "checks"]},
            {"id": "c2", "title": "The base-rate trap", "goal": "See why a 90%-accurate test can be wrong most of the time.", "minutes": 9, "tools": ["interactive", "worked-examples"]},
            {"id": "c3", "title": "Bayes' theorem, derived in one line", "goal": "Get the formula from c1 instead of memorising it.", "minutes": 7, "tools": ["diagrams", "checks"]},
            {"id": "c4", "title": "Updating beliefs, again and again", "goal": "The posterior becomes the next prior: two tests in a row.", "minutes": 8, "tools": ["interactive", "map"]},
            {"id": "c5", "title": "Wrap-up", "goal": "Cheat sheet, the traps to avoid, and your flashcards.", "minutes": 5, "tools": ["recall"]},
        ]},
        {"type": "map", "added": ["probability", "conditional", "base-rate", "bayes", "prior", "likelihood", "posterior", "updating"], "mastered": ["probability"],
         "note": "Your knowledge map starts with the ideas on this route."},
    ], quick_replies=["Looks good — start", "Make it shorter", "More maths, please"])
    add("learner", 4, text="Looks good — start")
    add("tutor", 4.3, stage="teach", chunk="c1", blocks=[
        {"type": "markdown", "md": "### 1 · Zooming in\n\nA conditional probability throws away every case where the condition is false, then asks the question again in what is left.\n\n:::analogy The zoom lens\nThink of all 100 days of a season as a photo. $P(\\text{rain})$ asks what share of the *whole photo* is rainy. $P(\\text{rain} \\mid \\text{cloudy})$ zooms in on the cloudy part and asks the same question *inside the zoom*. Nothing about the days changed — only the frame did.\n:::\n\nWith counts it is just a fraction:\n\n$$P(\\text{rain} \\mid \\text{cloudy}) = \\frac{\\text{days that are cloudy and rainy}}{\\text{days that are cloudy}} = \\frac{24}{40} = 0.6$$"},
        {"type": "diagram", "engine": "mermaid", "caption": "100 days split twice: first by sky, then by rain. Zooming in on the cloudy branch leaves 40 days, 24 of them rainy.",
         "source": "flowchart LR\n  A[\"All days · 100\"] --> C[\"Cloudy · 40\"]\n  A --> S[\"Clear · 60\"]\n  C --> CR[\"Cloudy & rain · 24\"]\n  C --> CD[\"Cloudy & dry · 16\"]\n  S --> SR[\"Clear & rain · 3\"]\n  S --> SD[\"Clear & dry · 57\"]\n  classDef zoom fill:#e8f0fe,stroke:#2f6fdf,stroke-width:2px;\n  class C,CR,CD zoom;"},
        {"type": "markdown", "md": ":::pitfall Order matters\n$P(\\text{rain} \\mid \\text{cloudy}) = 0.6$, but $P(\\text{cloudy} \\mid \\text{rain}) = 24/27 \\approx 0.89$. Same overlap, different frame. Swapping the two is the most common mistake in probability — and Bayes' theorem is exactly the tool for converting one into the other.\n:::"},
        {"type": "check", "id": "k1", "mode": "single", "prompt": "Using the tree above: of the **rainy** days, what share were clear?",
         "options": [{"value": "a", "label": "$3/60$"}, {"value": "b", "label": "$3/27$"}, {"value": "c", "label": "$3/100$"}],
         "answer": "b", "explain": "Zoom in on rainy days first: $24 + 3 = 27$ of them. Three were clear, so $P(\\text{clear} \\mid \\text{rain}) = 3/27 \\approx 0.11$. $3/60$ is the other direction, $P(\\text{rain} \\mid \\text{clear})$.", "node": "conditional"},
        {"type": "map", "added": ["joint"], "note": "Added *joint probability* — the overlap in the numerator."},
    ], quick_replies=["Continue", "Explain it differently", "Another example"])
    add("learner", 6.5, answers={"k1": "b"}, text="$3/27$")
    add("tutor", 6.8, stage="teach", chunk="c2", blocks=[
        {"type": "markdown", "md": "Exactly right — you zoomed in on the rainy days before counting. **Conditional probability: mastered.**\n\n### 2 · The base-rate trap\n\nA disease affects **1%** of people. A test catches **90%** of sick people, and wrongly flags **9%** of healthy ones. You test positive. How worried should you be?\n\nMost people say “about 90%”. Drag the sliders and watch the dots before you decide."},
        {"type": "widget", "title": "1,000 people take the test", "height": 400, "html": BASE_RATE_WIDGET,
         "caption": "Each dot is a person. Set the disease to 1%: the orange false alarms swamp the blue true positives."},
        {"type": "steps", "title": "Worked example: the numbers behind the dots", "steps": [
            {"md": "Start with **1,000 people**. At 1% prevalence, **10 are sick** and **990 are healthy**."},
            {"md": "Of the 10 sick people, 90% test positive: **9 true positives**."},
            {"md": "Of the 990 healthy people, 9% test positive anyway: $0.09 \\times 990 \\approx$ **89 false positives**."},
            {"md": "Everyone who tested positive: $9 + 89 = 98$ people."},
            {"md": "Zoom in on the positives (chunk 1!): $P(\\text{sick} \\mid +) = 9/98 \\approx$ **9%** — not 90%."},
        ]},
        {"type": "markdown", "md": ":::intuition Why the rare thing loses\nThe test is good, but healthy people outnumber sick ones 99 to 1. A small error rate applied to a huge group beats a high hit rate applied to a tiny one. That starting share — the **base rate** — is what intuition forgets.\n:::"},
        {"type": "recall", "cards": [
            {"id": "r1", "kind": "definition", "prompt": "In words, what does $P(A \\mid B)$ mean?", "answer": "The probability of $A$ counting only the cases where $B$ happened."},
            {"id": "r2", "kind": "why", "prompt": "Why can a 90%-accurate test give mostly false alarms?", "answer": "When the condition is rare, false positives from the many healthy people outnumber true positives from the few sick ones."},
            {"id": "r3", "kind": "compute", "prompt": "1% prevalence, 90% sensitivity, 9% false-positive rate. $P(\\text{sick} \\mid +)$?", "answer": "About 9% — 9 of the 98 positives."},
        ]},
        {"type": "map", "added": ["sensitivity", "false-positive", "base-rate-fallacy"], "mastered": ["conditional"], "note": "*Conditional probability* is mastered; three new ideas from the test example."},
        {"type": "check", "id": "k2", "mode": "text", "prompt": "Before we move on: in one sentence, why is the answer 9% and not 90%?",
         "explain": "A good answer mentions that the disease is rare, so the healthy group is so large that even a 9% false-positive rate produces many more positives than the sick group does."},
    ], quick_replies=["I see it — continue", "Show me with 10% prevalence", "Why does this matter in real life?"])

    nodes = [
        ("probability", "Probability", "prerequisite", "mastered", "How likely something is, from 0 (never) to 1 (always). You already know this."),
        ("conditional", "Conditional probability", "concept", "mastered", "$P(A \\mid B)$: the chance of $A$ after zooming in on the cases where $B$ is true. Passed the check in chunk 1."),
        ("joint", "Joint probability", "concept", "learning", "$P(A \\text{ and } B)$: the overlap — the numerator of every conditional probability."),
        ("base-rate", "Base rate (prior)", "concept", "learning", "How common something is *before* any evidence: here, 1% of people are sick."),
        ("sensitivity", "Sensitivity", "concept", "learning", "$P(+ \\mid \\text{sick})$: the share of sick people the test catches (90%)."),
        ("false-positive", "False-positive rate", "concept", "learning", "$P(+ \\mid \\text{healthy})$: the share of healthy people flagged anyway (9%)."),
        ("base-rate-fallacy", "Base-rate fallacy", "problem", "learning", "Judging $P(\\text{sick} \\mid +)$ by the test's accuracy alone and forgetting how rare the disease is."),
        ("bayes", "Bayes' theorem", "theorem", "upcoming", "$P(A \\mid B) = P(B \\mid A)\\,P(A) / P(B)$ — turns one conditional probability into its reverse. Chunk 3."),
        ("likelihood", "Likelihood", "concept", "upcoming", "$P(\\text{evidence} \\mid \\text{hypothesis})$: how well a hypothesis predicts what you saw."),
        ("posterior", "Posterior", "concept", "upcoming", "Your updated belief after the evidence: $P(\\text{hypothesis} \\mid \\text{evidence})$."),
        ("updating", "Sequential updating", "mechanism", "upcoming", "Today's posterior is tomorrow's prior. Chunk 4."),
    ]
    edges = [
        ("conditional", "probability", "depends-on", "builds on", "A conditional probability is an ordinary probability computed inside a smaller frame."),
        ("conditional", "joint", "uses", "is the overlap over", "$P(A \\mid B) = P(A \\text{ and } B) / P(B)$."),
        ("base-rate-fallacy", "base-rate", "depends-on", "ignores", "The fallacy is exactly forgetting the base rate."),
        ("sensitivity", "conditional", "example-of", "is a case of", "Sensitivity is $P(+ \\mid \\text{sick})$ — a conditional probability in the *test → disease* direction."),
        ("false-positive", "conditional", "example-of", "is a case of", "The false-positive rate is $P(+ \\mid \\text{healthy})$."),
        ("bayes", "conditional", "uses", "reverses", "Bayes' theorem converts $P(B \\mid A)$ into $P(A \\mid B)$."),
        ("bayes", "base-rate", "uses", "weights by", "The prior $P(A)$ in the numerator is the base rate."),
        ("bayes", "likelihood", "uses", "multiplies", "The likelihood $P(B \\mid A)$ is the other factor in the numerator."),
        ("bayes", "posterior", "produces", "outputs", "What the theorem computes is the posterior."),
        ("updating", "bayes", "uses", "repeats", "Sequential updating applies Bayes' theorem once per piece of evidence."),
        ("sensitivity", "false-positive", "contrasts-with", "vs.", "Two error rates of the same test, measured on different groups."),
    ]
    return {
        "id": "demo-bayes", "topic": "Bayes' theorem", "title": "Bayes' theorem", "created": T0, "updated": msgs[-1]["ts"],
        "stage": "teach", "adapter": "claude", "model": "(default)",
        "profile": {"goal": "intuition", "goal_label": "Finally get the intuition", "level": "basics", "level_label": "The basics",
                    "tools": ["map", "analogies", "interactive", "worked-examples", "checks", "recall"], "time": "1h", "time_label": "About an hour",
                    "notes": "Answered the probe correctly; prefers intuition before formulas."},
        "plan": {"chunks": [
            {"id": "c1", "title": "Zooming in: conditional probability", "minutes": 6, "status": "done"},
            {"id": "c2", "title": "The base-rate trap", "minutes": 9, "status": "current"},
            {"id": "c3", "title": "Bayes' theorem, derived in one line", "minutes": 7, "status": "upcoming"},
            {"id": "c4", "title": "Updating beliefs, again and again", "minutes": 8, "status": "upcoming"},
            {"id": "c5", "title": "Wrap-up", "minutes": 5, "status": "upcoming"},
        ]},
        "map": {"nodes": [{"id": i, "label": l, "kind": k, "status": s, "summary": d} for i, l, k, s, d in nodes],
                "edges": [{"id": f"e{n + 1}", "source": a, "target": b, "kind": k, "relation": r, "summary": d} for n, (a, b, k, r, d) in enumerate(edges)]},
        "recall": [c for m in msgs for b in m.get("blocks") or [] if b["type"] == "recall" for c in b["cards"]],
        "glossary": [
            {"term": "Conditional probability", "definition": "$P(A \\mid B)$, the probability of $A$ among the cases where $B$ holds."},
            {"term": "Joint probability", "definition": "$P(A \\text{ and } B)$, the probability that both happen."},
            {"term": "Base rate", "definition": "How common something is before you see any evidence."},
            {"term": "Sensitivity", "definition": "The share of true cases a test catches, $P(+ \\mid \\text{sick})$."},
            {"term": "False-positive rate", "definition": "The share of negatives a test wrongly flags, $P(+ \\mid \\text{healthy})$."},
        ],
        "messages": msgs,
    }


def sidebar() -> list[dict]:
    """Other sessions, as the sidebar lists them (summaries only)."""
    return [
        {"id": "demo-bayes", "title": "Bayes' theorem", "stage": "teach", "done": 1, "total": 5, "updated": T0 + 6.8 * 60},
        {"id": "demo-vaccines", "title": "How vaccines train the immune system", "stage": "done", "done": 4, "total": 4, "updated": T0 - 86400 * 2},
        {"id": "demo-rust", "title": "Rust ownership and borrowing", "stage": "teach", "done": 2, "total": 6, "updated": T0 - 86400 * 5},
        {"id": "demo-keynes", "title": "Keynesian vs. monetarist economics", "stage": "plan", "done": 0, "total": 5, "updated": T0 - 86400 * 9},
    ]


def main() -> None:
    s = session()
    (HERE / "demo-session.json").write_text(json.dumps(s, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    view = {"sessions": sidebar(), "session": render_session(s), "catalog": catalog.for_form(),
            "groups": [{"key": k, "label": v} for k, v in catalog.GROUPS]}
    out = HERE.parent / "static" / "demo.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(view, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {HERE / 'demo-session.json'} and {out}")


if __name__ == "__main__":
    main()
