"""Learner General — a chat tutor for any topic, the sibling of Learner Research (papers and books -> study pages).

You name a topic; the tutor interviews you (goal, what you already know, which learning tools help you), proposes a
plan of short chunks, then teaches them one at a time with whatever helps: analogies, diagrams, interactive
visualizations, worked examples, check questions, a knowledge map that grows as you learn, and a recall deck.

  catalog.py   the learning tools a learner can pick in the interview (one list: the form, the prompt, the docs read it)
  view.py      session / message -> what the browser renders (Markdown -> HTML on the server, like the study pages)
  static/      the app's front end (index.html, general.css, general.js); shares harness/assets/ with Learner Research
  fixtures/    build_demo.py -> static/demo.json, the scripted session the front end plays with ?demo=1
"""
