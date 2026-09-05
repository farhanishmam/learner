"""recall-pipeline: active-recall deck for an existing study page — one recaller agent writes parts/recall.json
(prompt + short checkable answer per card); `harness recall <workdir>` merges + renders it.
In lockstep with .claude/workflows/recall-pipeline.js. Runs on a finished page (harness study / upgrade). args: { workdir, index?: <recall-index.json contents> }"""
from __future__ import annotations

from .common import FORMAT, FORMAT_RECALL, js
from .schemas import S

META = {"name": "recall-pipeline", "phases": [{"title": "Recall", "detail": "one recaller agent, working from the slim card/section index"}]}


def build_prompt(rt, workdir: str, index: dict | None) -> tuple[str, bool]:
    """The one prompt this pipeline sends (kept verbatim from the JS; tests compare it)."""
    is_book = (index.get("type") == "book_chapter") if index else ("/chapters/" in workdir)
    unit = "section" if is_book else "concept card"
    where = (f"Section blocks: {workdir}/parts/section-*.json (Glob), or the \"sections\" array of {workdir}/page.json if there is no parts/ directory."
             if is_book else
             f"Concept cards: {workdir}/parts/concept-*.json (Glob), or the \"concepts\" array of {workdir}/page.json if there is no parts/ directory.")
    index_line = (f"Index of {unit}s (names, one-liners, gists, formal statements, examples, pitfalls, glossary terms, and the questions the page already asks):\n{js(index)}" if index else
                  f"Index: Read {workdir}/recall-index.json (written by `uv run harness recall {workdir} --index`). If it does not exist, Glob the parts files and build your own index of ids, names and one-liners first.")
    prompt = f"""You are the recaller (see {rt.role_path('recaller')}) for a {'BOOK CHAPTER' if is_book else 'PAPER'} study page.
Workdir: {workdir}
- Read {FORMAT_RECALL} first (and {FORMAT} for the markdown rules); its rules are binding.
- {where} Open a file only when the index below is not enough to state an answer exactly — never read the whole page.json.
{index_line}
Write the deck: 1-3 cards per {unit} (ref "{'section:<id>' if is_book else 'concept:<id>'}") plus a few that cross {unit}s (the headline result, the end-to-end procedure, a comparison the page keeps making).
Every card: a prompt answerable from memory in under a minute, an answer that leads with the checkable fact (<= 60 words), a kind, a ref, and a source_anchor.
Do NOT reuse the questions listed under "already_asked" — those are the page's first-pass checks; this deck is for weeks later.
Verify any number you put in an answer by running it (Bash + Python).
Return the deck {rt.how_to_return} AND write the same JSON to {workdir}/parts/recall.json (create parts/ if needed)."""
    return prompt, is_book


async def run(rt, args: dict) -> dict:
    workdir = args.get("workdir")
    if not workdir:
        raise ValueError("args.workdir is required (the directory holding page.json or parts/)")
    index = args.get("index") or None          # built inline by the calling pipeline; standalone runs leave it out and the agent reads the index file itself
    prompt, _is_book = build_prompt(rt, workdir, index)

    rt.phase("Recall")
    deck = await rt.agent(prompt, role="recaller", schema=S("recall-deck"), label="recall-deck", phase="Recall", effort="medium")
    if not deck:
        rt.log("recaller returned nothing")
        return {"ok": False, "parts_file": f"{workdir}/parts/recall.json", "cards": 0, "agents": 1}
    kinds = list(dict.fromkeys(c["kind"] for c in deck["cards"]))
    rt.log(f"recall deck: {len(deck['cards'])} cards ({', '.join(kinds)})")
    return {"ok": True, "parts_file": f"{workdir}/parts/recall.json", "cards": len(deck["cards"]), "kinds": kinds, "agents": 1,
            "next": f"uv run harness recall {workdir}"}
