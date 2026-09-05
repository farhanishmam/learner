"""book-pipeline — kept in lockstep with .claude/workflows/book-pipeline.js (same DAG, same batching, same tiers, same prompts).

Book chapter -> study page: reader orients, one tutor per subsection, verifiers check fidelity / coverage / numbers (deep: two
lenses + a tiebreaker), diagrammers draw as each batch of sections is ready, exercise-writer builds the ★/★★/★★★ set, blind solvers
verify every solution (deep: two, a third only where the comparer cannot tell who is right), the assembler writes the cross-cutting
content and runs `harness assemble`. The recall deck and the concept map are added AFTER assembly (the same path /upgrade uses).
args: { workdir: "work/book/<slug>/chapters/chNN", depth: "quick"|"standard"|"deep", chunks?: [...], graphs: bool, recall: bool (default true) }
"""
from __future__ import annotations

import asyncio
import re

from .common import (DEAD_VERIFIER, DIAGRAM_BATCH, FORMAT, FORMAT_DIAGRAMS, FORMAT_FIGURES, FORMAT_GRAPH, FORMAT_RECALL, NOTE_BATCH_CHARS, NOTE_BATCH_MAX,
                     batch_by_chars, chunk_index, depth_of, format_line, groups_of, is_refs, js, load_chunks, present, slim_note)
from .schemas import S

META = {
    "name": "book-pipeline",
    "phases": [
        {"title": "Notes", "detail": "batched noters (~26k chars each) — no agent reads the whole chapter"},
        {"title": "Orient", "detail": "reader builds the chapter spine"},
        {"title": "Teach", "detail": "one tutor per subsection (one retry if it returns nothing)"},
        {"title": "Check", "detail": "standard: one verifier per section; deep: fidelity+coverage and recompute lenses in parallel, a tiebreaker only when they split"},
        {"title": "Diagram", "detail": "one diagrammer per batch of 4 sections, starting as soon as that batch is checked"},
        {"title": "Exercises", "detail": "exercise-writer (sees all sections)"},
        {"title": "Solve", "detail": "blind solver per exercise (deep: 2, a third only where the comparer says 'unclear'), one batched comparer per round"},
        {"title": "Assemble", "detail": "assembler writes parts/crosscut.json + parts/run.json, then `harness assemble` (parts -> page.json -> recompute -> diagrams -> render -> check)"},
    ],
}
SCHEMA = "harness/schema/book.schema.json"
EXTRA_FORMAT = {"reader": [FORMAT_FIGURES], "diagrammer": [FORMAT_DIAGRAMS], "assembler": [FORMAT_FIGURES, FORMAT_DIAGRAMS]}
VERIFY_MODES = {
    "full": ("Modes: fidelity + coverage + recompute.",
             "Check every definition/theorem is stated faithfully (compare with the PDF page) and every subsection is covered; run `uv run harness recompute {w} --only {id}` (it reruns the block's example_code and lists numbers the script never printed) and recompute with Python whatever it does not cover."),
    "fidelity": ("Mode: fidelity + coverage only (deep run — a second verifier recomputes the numbers independently; do not spend effort on arithmetic).",
                 "Check every definition/theorem is stated faithfully (compare with the PDF page) and every subsection is covered; quote the offending sentence and the source line."),
    "recompute": ("Mode: recompute only (deep run — a second verifier checks fidelity and coverage independently; do not spend effort on the prose).",
                  "Run `uv run harness recompute {w} --only {id}` first, then recompute with Python whatever the script does not cover."),
    "tiebreak": ("Mode: tiebreak (deep run). Two verifiers with different lenses disagreed on this section; their issues are below. Check everything they checked — fidelity, coverage and recompute — and give the final verdict.",
                 "Compare with the PDF page; run `uv run harness recompute {w} --only {id}`; decide each issue below on the evidence."),
    "recheck": ("Mode: recheck (fidelity + coverage + recompute) of a block revised after the issues below — confirm each is fixed and nothing else broke.",
                "Compare with the PDF page; run `uv run harness recompute {w} --only {id}`; recompute with Python whatever it does not cover."),
}


def _pid(sid: str) -> str:
    return sid.replace(".", "-")


class Prompts:
    """One method per JS prompt builder of the same name; tests/test_prompt_parity.py compares them byte for byte."""

    def __init__(self, rt, workdir: str, depth: str, graphs: bool, recall_on: bool):
        self.rt, self.workdir, self.depth, self.graphs, self.recall_on = rt, workdir, depth, graphs, recall_on
        self.bookdir = re.sub(r"/chapters/[^/]+/?$", "", workdir)
        self.chunks: list[dict] = []
        self.notes: list[dict] = []
        self.chunk_idx = ""
        self.notes_json = ""

    def set_notes(self, chunks: list[dict], notes: list[dict], refs_chunk: dict | None = None) -> None:
        self.chunks, self.notes = chunks, notes
        self.notes_json = js([slim_note(n) for n in notes])
        self.chunk_idx = chunk_index(chunks)

    def base(self, role: str) -> str:
        w, b = self.workdir, self.bookdir
        return f"""You are the {role} for a BOOK CHAPTER study page (depth: {self.depth}).
Chapter workdir: {w}   (book workdir: {b})
{format_line(role, EXTRA_FORMAT)}
- Chapter text: {w}/chapter.md; per-section files listed in {w}/sections.json (sections/*.md). [[page N]] markers; > [margin] notes.
  Extracted math is lossy: Read the PDF (path in {b}/meta.json -> "source_file") with the pages parameter for definitions, theorems, equations.
- Figures for this chapter: the "figures" list in {w}/sections.json; PNG crops under {b}/figures/ (Read them).
- The document is pre-split: {w}/chunks.json -> chunks/*.md; per-chunk notes in {w}/notes/*.json. Read chunk files, not the whole text.
- Return your result {self.rt.how_to_return}. Also write the same JSON to the parts file named below.
"""

    def note(self, batch: list[dict]) -> str:
        w = self.workdir
        lines = "\n".join(f"- {w}/{c['file']}  (chunk {c['id']}: \"{c['title']}\", pages {c['pages']}, figures: {', '.join(c.get('figures') or []) or 'none'})" for c in batch)
        return f"""You are a noter (see {self.rt.role_path('noter')}). Read ONLY these {len(batch)} chunk file(s), one at a time, and write notes for each:
{lines}
Return one notes object per chunk in "notes" (chunk_id must match), and write each to {w}/notes/<chunk_id>.json.
Do not read any other file: these chunks are your whole world."""

    def reader(self) -> str:
        return f"""{self.base('reader')}
Task: orient. Read {self.workdir}/sections.json; use the per-chunk NOTES below (open chunk files only where needed) to produce the chapter spine:
Chunk index:
{self.chunk_idx}
NOTES: {self.notes_json}
meta (book_title, authors, chapter_number, chapter_title, domain, study_minutes, pages "a-b"), tldr x3, prerequisites (what earlier chapters / background
the chapter assumes, with refreshers), overview (goal, builds_on, map: one line per section), sections: EVERY teachable section from sections.json
(skip the exercises section and "Further Reading"), each with id, title, file (the sections/*.md path), pages, notation_notes (symbols/conventions the
tutor must keep), figure_ids, subsections (titles the tutor must cover). exercises_section: whether the chapter has its own exercises and which file/pages.
figure_placements: placement "section:<id>" (or overview/summary/none) + why_it_matters for each figure.
Parts file: {self.workdir}/parts/spine.json"""

    def tutor(self, s: dict, spine: dict) -> str:
        w = self.workdir
        shared = js(present(meta=spine.get("meta"), overview=spine.get("overview"), sections=[present(id=x.get("id"), title=x.get("title")) for x in spine["sections"]]))
        files = ", ".join(f"{w}/{c['file']}" for c in self.chunks if c.get("section_id") == s["id"]) or f"{w}/{s['file']}"
        return f"""{self.base('tutor')}
Chapter spine (shared): {shared}
Your section: {js(s)}
Read these chunk files fully (they ARE the section text): {files}
Open the PDF pages {s['pages']} for exact statements of definitions/theorems. Figures: {js(s.get('figure_ids') or [])}.
Write the section block (domain flavour "{spine['meta']['domain']}"): core_idea, analogy (structural, mandatory), breakdown, formal, examples (>=1 worked with
Python-computed numbers), example_code (the standalone script you ran — it must print every number the examples show), pitfalls, quick_check (2-3, hidden answers),
source_anchor "pp. a–b", left_out (what you skipped and why, or "nothing").
Budget: <= 2000 words across core_idea + analogy + breakdown + formal + examples; the verifier, the diagrammer, the exercise writer and the recaller all re-read this block.
Cover every subsection listed. Parts file: {w}/parts/section-{_pid(s['id'])}.json"""

    def check(self, block: dict, s: dict, mode: str, issues: list | None = None) -> str:
        w = self.workdir
        head, how = VERIFY_MODES[mode]
        suffix = "" if mode == "full" else f"-{mode}"
        raised = f"\nIssues raised so far: {js(issues or [])}" if mode in ("tiebreak", "recheck") else ""
        return f"""{self.base('verifier')}
{head}{raised}
Section block: {js(block)}
Source: {s['file']} (pages {s['pages']}); subsections that must be covered: {js(s.get('subsections') or [])}.
{how.format(w=w, id=s['id'])}
Parts file: {w}/parts/verify-{_pid(s['id'])}{suffix}.json"""

    def revise(self, block: dict, s: dict, issues: list, spine: dict) -> str:
        return f"""{self.base('tutor')}
Revise this section block so every issue is fixed; keep what was right; recompute numbers with Python and update example_code to match. Domain: {spine['meta']['domain']}. Source: {s['file']}.
Block: {js(block)}
Issues: {js(issues)}
Parts file: {self.workdir}/parts/section-{_pid(s['id'])}.json"""

    def diagram(self, blocks: list[dict], gi: int) -> str:
        view = js([present(id=b.get("id"), title=b.get("title"), core_idea=b.get("core_idea"), breakdown=b.get("breakdown"), formal=b.get("formal"), examples=b.get("examples")) for b in blocks])
        return f"""{self.base('diagrammer')}
You are drawing for {len(blocks)} section(s) at once. Judge them together: do not draw the same idea twice, and skip any section where a
picture adds nothing (returning fewer diagrams than sections is the normal, correct outcome).
Sections: {view}
For each diagram set placement to "section:<that section's id>" and start its id with "sec-<id with dots as dashes>-". Test plot scripts in Bash first.
Parts file: {self.workdir}/parts/diagrams-{gi + 1}.json"""

    def exercises(self, spine: dict, blocks: list[dict]) -> str:
        ex = spine.get("exercises_section") or {}
        own = (f"The chapter has its own exercises in {ex.get('file')} (pages {ex.get('pages')}): include them with origin \"book\", quoting faithfully, and solve them."
               if ex.get("present") else "The chapter has no exercises section of its own.")
        summaries = js([present(id=b.get("id"), title=b.get("title"), core_idea=b.get("core_idea"), formal=(b.get("formal") or "")[:800]) for b in blocks])
        return f"""{self.base('exercise-writer')}
Chapter spine: {js(present(meta=spine.get('meta'), overview=spine.get('overview'), exercises_section=spine.get('exercises_section')))}
Section summaries (full blocks are in {self.workdir}/parts/section-*.json — read them): {summaries}
{own}
Write 6-12 exercises across ★/★★/★★★ (ids "1","2",...), every section represented, each with hint + fully worked, Python-checked solution.
Parts file: {self.workdir}/parts/exercises.json"""

    def solve(self, e: dict, i: int, votes: int) -> str:
        return f"""{self.base('solver')}
{f'You are solver {i + 1} of {votes}; work independently. ' if votes > 1 else ''}Solve this problem from the chapter "{', '.join(e.get('section_ids') or [])}" material. You are NOT given the reference solution on purpose.
Problem: {e['problem']}
(No parts file: return your answer only.)"""

    def compare(self, pairs: list[dict], rnd: str) -> str:
        return f"""{self.base('verifier')}
Mode: compare. For EACH exercise below, decide whether the blind solver's answer agrees with the reference solution's final result
(wording may differ; the result must not). Where they disagree, work out who is right — recompute with Python — and say so in notes
(who_is_right "unclear" only when you genuinely cannot tell: in a deep run that summons a third blind solver).
Return one verdict per exercise (exercise_id must match).
{js(pairs)}
Parts file: {self.workdir}/parts/compare-{rnd}.json"""

    def revise_exercise(self, e: dict, sol: dict, cmp: dict) -> str:
        return f"""{self.base('exercise-writer')}
A blind solver disagreed with this exercise's reference solution. Decide who is right; fix the problem statement if it was ambiguous, fix the solution if wrong;
say which in verifier_notes. Exercise: {js(e)}
Solver: {js(sol)}
Verifier's comparison: {js(cmp)}
Parts file: {self.workdir}/parts/exercise-revised-{e['id']}.json"""

    def assemble(self, run_facts: dict) -> str:
        w = self.workdir
        return f"""{self.base('assembler')}
Schema: {SCHEMA}. Build {w}/page.json in three steps — you author only the cross-cutting content; `harness assemble` copies everything else from the parts files.
1. Write {w}/parts/run.json with EXACTLY this JSON (the run's facts; do not edit them):
{js(run_facts)}
2. Read the parts files — they hold the full content; do not retype them:
- {w}/parts/spine.json — meta, tldr, prerequisites, overview, figure_placements
- {w}/parts/section-<id>.json for every id in run.json (dots in ids become dashes; a missing file is already a flag)
- {w}/parts/exercises.json and {w}/parts/exercise-revised-<id>.json (revised texts override; the verified flags come from run.json)
- {w}/parts/diagrams-*.json (the diagrams produced this run; ids and placements are already set)
Then write {w}/parts/crosscut.json — the only content you author: summary {{cheat_sheet, key_terms merged from the sections, next_chapter_bridge}},
further_reading (only items you are sure exist), optional diagrams (a chapter map at placement "overview" if useful), optional figures overrides
({{id, placement, why_it_matters}} only where the spine's placement is wrong), optional verification.fidelity_issues you noticed while reading (never fewer flags than run.json).
3. Run: uv run harness assemble {w}
It stitches page.json (meta.slug / tag / source_file, figures from sections.json with the spine's placements, coverage, verification with every flag and
exercise disagreement from run.json), reruns every example_code, executes diagrams, renders and checks.
Fix errors by editing the parts file at fault (a section -> parts/section-<id>.json, an exercise -> parts/exercises.json, your content -> parts/crosscut.json)
and re-running assemble; never edit page.json (assemble overwrites it). Max 4 rounds. Do not invent content for a missing part.
Return SUMMARY (page_json, html, errors, warnings, open_flags verbatim, notes)."""

    def quick(self) -> str:
        w, b = self.workdir, self.bookdir
        g = (f"\nconcept_graph (rules in {FORMAT_GRAPH}: one node per section with ref \"section:<id>\", plus problem / prerequisite / theorem / result nodes, 1-3 edges per node each with a relation verb, a kind and a 2-4 sentence summary of how the two connect, and a 3-5 sentence summary of the whole map),") if self.graphs else ""
        r = (f"\nrecall (rules in {FORMAT_RECALL}: 12-30 cards, 1-3 per section, each {{id, kind, prompt, answer (checkable fact first, <= 60 words), ref \"section:<id>\", source_anchor}}, mixing kinds, none of them repeating a quick_check),") if self.recall_on else ""
        return f"""{self.base('assembler')}
QUICK MODE: you are the only writer. Read {w}/sections.json; per-chunk notes are below; open chunk files (index below) section by section as you write, and PDF pages for exact statements. Write a complete
{w}/page.json that validates against {SCHEMA}: meta (slug = book workdir folder name, tag = chapter folder name, source_file from
{b}/meta.json, domain), tldr x3, prerequisites, overview (goal, builds_on, map), sections — EVERY teachable section (skip exercises / further
reading) each with core_idea, structural analogy, breakdown, formal, >=1 worked example with Python-computed numbers (and its example_code), pitfalls, 2 quick checks, source_anchor;
exercises (6-10 across ★/★★/★★★, include the book's own if present with origin "book", hint + fully worked solution; no verified flag), summary
(cheat_sheet, key_terms, next_chapter_bridge), figures (from sections.json with placements + why_it_matters), diagrams (at least one svg/mermaid/plot per
section where it helps; rules in {FORMAT_DIAGRAMS}),{g}{r}
verification {{ depth: "quick", coverage {{ expected, covered, missing }}, fidelity_issues: [], exercise_disagreements: [] }}.
Chunk index:
{self.chunk_idx}
NOTES: {self.notes_json}
Then run: uv run harness recompute {w} && uv run harness diagrams {w} && uv run harness render {w} && uv run harness check {w}; fix errors (max 4 rounds). Return SUMMARY."""

    def critique(self) -> str:
        g = ", an edge on the concept map (page.concept_graph) whose summary the sections do not support" if self.graphs else ""
        return f"""{self.base('verifier')}
Mode: completeness critic. Read {self.workdir}/page.json and {self.workdir}/sections.json. List concrete gaps: a subsection or theorem the block never mentions,
an analogy that does not map structure, an example without numbers, an exercise whose problem is under-specified{g}. For each: where, gap, fix. Empty list if complete."""

    def patch(self, gaps: list) -> str:
        w = self.workdir
        return f"""{self.base('assembler')}
Apply these fixes by editing the parts files at fault ({w}/parts/section-<id>.json for a section, {w}/parts/exercises.json for an exercise, {w}/parts/crosscut.json for the summary / further reading), keeping everything else: {js(gaps)}
Then run: uv run harness assemble {w}; fix errors (max 3 rounds). Return SUMMARY."""


async def run(rt, args: dict) -> dict:
    workdir = args.get("workdir")
    depth = depth_of(args)
    graphs = bool(args.get("graphs"))                 # --graphs: the quick writer draws the map itself; standard/deep add it after assembly (graph-pipeline)
    recall_on = args.get("recall") is not False        # the deck likewise
    if not workdir:
        raise ValueError("args.workdir is required, e.g. work/book/<slug>/chapters/ch02")
    p = Prompts(rt, workdir, depth, graphs, recall_on)

    # ----------------------------------------------------------------- notes (nobody reads the whole chapter at once)
    rt.phase("Notes")
    chunks = list(args["chunks"]) if isinstance(args.get("chunks"), list) and args.get("chunks") else load_chunks(workdir)
    if not chunks:
        r = await rt.agent(f"Read {workdir}/chunks.json and return its \"chunks\" array unchanged (run `uv run harness chunk {workdir}` first if the file is missing).",
                           schema=S("chunks"), label="chunk-index", tier="fast", effort="low")
        chunks = list((r or {}).get("chunks") or [])
    if not chunks:
        raise RuntimeError("no chunks: run `uv run harness chunk <workdir>` first")
    to_note = batch_by_chars([c for c in chunks if not is_refs(c)], NOTE_BATCH_CHARS, NOTE_BATCH_MAX)
    note_groups = [g for g in await rt.pipeline(to_note, lambda b, _x, _i: rt.agent(
        p.note(b), role="noter", schema=S("notes-batch"), label=f"notes:{b[0]['id']}-{b[-1]['id']}", phase="Notes", tier="fast", effort="low")) if g]
    notes = [n for g in note_groups for n in (g.get("notes") or [])]
    rt.log(f"{len(notes)} chunks noted by {len(to_note)} noter(s)")
    p.set_notes(chunks, notes)

    # ----------------------------------------------------------------- quick mode
    if depth == "quick":
        rt.phase("Assemble")
        summary = await rt.agent(p.quick(), role="assembler", schema=S("summary"), label="quick-writer")
        return {**(summary or {"page_json": f"{workdir}/page.json", "html": None, "errors": -1, "warnings": -1, "open_flags": ["quick writer returned nothing"]}),
                "agents": rt.calls, "depth": depth, "chunks": len(chunks),
                "concept_graph": "written by the quick writer" if graphs else "off", "recall": "written by the quick writer" if recall_on else "off"}

    # ----------------------------------------------------------------- standard / deep
    rt.phase("Orient")
    spine = await rt.agent(p.reader(), role="reader", schema=S("book-spine"), label="reader")
    if not spine:
        raise RuntimeError("reader returned nothing")
    has_book_ex = bool((spine.get("exercises_section") or {}).get("present"))
    rt.log(f"spine: {len(spine['sections'])} sections, domain={spine['meta']['domain']}, book exercises: {str(has_book_ex).lower()}")

    lenses = depth == "deep"

    async def verdict(mode: str, block: dict, s: dict, issues: list | None = None):
        label = f"recheck:{s['id']}" if mode == "recheck" else f"check:{s['id']}{'' if mode == 'full' else '-' + mode}"
        extra = {"tier": "mid"} if mode == "recheck" else {}
        return await rt.agent(p.check(block, s, mode, issues), role="verifier", schema=S("verdict"), label=label, phase="Check", effort="medium", **extra)

    async def revise_and_recheck(block: dict, s: dict, issues: list) -> dict:
        revised = await rt.agent(p.revise(block, s, issues, spine), role="tutor", schema=S("section"), label=f"revise:{s['id']}", phase="Check")
        if not revised:
            return {"block": block, "ok": False, "issues": issues}
        recheck = await verdict("recheck", revised, s, issues)
        ok = bool(recheck and recheck.get("ok"))
        return {"block": revised, "ok": ok, "issues": [] if ok else (recheck["issues"] if recheck and recheck.get("issues") is not None else issues)}

    async def check(block: dict, s: dict) -> dict:
        if not lenses:
            v = await verdict("full", block, s)
            if not v:
                return {"block": block, "ok": False, "issues": [DEAD_VERIFIER]}
            if v.get("ok"):
                return {"block": block, "ok": True, "issues": []}
            return await revise_and_recheck(block, s, v.get("issues") or [])
        got = [v for v in await rt.parallel([lambda: verdict("fidelity", block, s), lambda: verdict("recompute", block, s)]) if v]
        raised = [i for v in got if not v.get("ok") for i in (v.get("issues") or [])]
        if len(got) == 2 and all(v.get("ok") for v in got):
            return {"block": block, "ok": True, "issues": []}
        if len(got) == 2 and not any(v.get("ok") for v in got):
            issues = raised
        else:
            t = await verdict("tiebreak", block, s, raised)
            if t and t.get("ok"):
                return {"block": block, "ok": True, "issues": []}
            issues = ((t.get("issues") or []) + raised) if t else (raised + [DEAD_VERIFIER])
        return await revise_and_recheck(block, s, issues)

    rt.phase("Teach")

    async def teach(s: dict):
        block = await rt.agent(p.tutor(s, spine), role="tutor", schema=S("section"), label=f"teach:{s['id']}", phase="Teach", effort="high")
        if not block:
            rt.log(f"teach:{s['id']} returned nothing — retrying once")
            block = await rt.agent(p.tutor(s, spine), role="tutor", schema=S("section"), label=f"teach:{s['id']}#retry", phase="Teach", effort="high")
        return block

    async def make_block(s: dict):
        block = await teach(s)
        if not block:
            return None
        v = await check(block, s)
        return {**v["block"], "verification": {"ok": v["ok"], "issues": v["issues"]}}

    async def guarded(coro, what: str):
        try:
            return await coro
        except Exception as e:  # noqa: BLE001
            rt.log(f"{what} failed: {e}")
            return None

    block_tasks = [asyncio.ensure_future(guarded(make_block(s), f"section {s['id']}")) for s in spine["sections"]]

    async def diagram_group(idxs: list[int], gi: int):
        ready = [x for x in await asyncio.gather(*(block_tasks[i] for i in idxs)) if x]
        if not ready:
            return None
        return await rt.agent(p.diagram(ready, gi), role="diagrammer", schema=S("diagrams"), label=f"diagrams:{gi + 1}", phase="Diagram", tier="mid", effort="medium")

    diagram_tasks = [asyncio.ensure_future(guarded(diagram_group(idxs, gi), f"diagrams {gi + 1}"))
                     for gi, idxs in enumerate(groups_of(list(range(len(spine["sections"]))), DIAGRAM_BATCH))]

    blocks = [x for x in await asyncio.gather(*block_tasks) if x]
    missing = [f"{s['id']} {s.get('title')}" for s in spine["sections"] if not any(b["id"] == s["id"] for b in blocks)]
    rt.log(f"{len(blocks)}/{len(spine['sections'])} sections taught; {sum(1 for b in blocks if not b['verification']['ok'])} with open issues"
           + (f"; MISSING: {', '.join(missing)}" if missing else ""))

    rt.phase("Diagram")
    diagram_groups = [d for d in await asyncio.gather(*diagram_tasks) if d]
    diagrams = [it for d in diagram_groups for it in (d.get("items") or [])]
    rt.log(f"{len(diagrams)} diagrams from {len(diagram_groups)} diagrammer(s)")

    # exercises need every section -> barrier is correct here
    rt.phase("Exercises")
    ex_set = await rt.agent(p.exercises(spine, blocks), role="exercise-writer", schema=S("exercises"), label="exercise-writer", effort="high")
    exercises0 = list((ex_set or {}).get("items") or [])
    rt.log(f"{len(exercises0)} exercises written")

    rt.phase("Solve")
    votes = 2 if depth == "deep" else 1

    # blind solvers stay 1:1 per exercise (that independence IS the check); comparison is mechanical, so one agent does them all
    async def solve_all(lst: list[dict], rnd: str) -> dict:
        async def solve_one(e, _item, _i):
            answers = await rt.parallel([(lambda k=k: rt.agent(p.solve(e, k, votes), role="solver", schema=S("solution"),
                                                             label=f"solve:{e['id']}{'#' + str(k + 1) if votes > 1 else ''}", phase="Solve", effort="high")) for k in range(votes)])
            return {"id": e["id"], "answers": [a for a in answers if a]}
        sols = await rt.pipeline(lst, solve_one)
        pairs = [{"exercise_id": e["id"], "problem": e.get("problem"), "reference_solution": e.get("solution"), "blind_answers": (sols[i] or {}).get("answers") or []} for i, e in enumerate(lst)]
        with_answers = [x for x in pairs if x["blind_answers"]]
        cmp = (await rt.agent(p.compare(with_answers, rnd), role="verifier", schema=S("compares"), label=f"compare:x{len(with_answers)}", phase="Solve", tier="mid", effort="medium")
               if with_answers else {"verdicts": []})
        by_id = {v["exercise_id"]: v for v in ((cmp or {}).get("verdicts") or [])}
        if votes > 1:   # deep: a third blind solver only where the comparer could not tell who is right
            unclear = [e for e in lst if (by_id.get(e["id"]) or {}).get("who_is_right") == "unclear" and not (by_id.get(e["id"]) or {}).get("agree")]
            if unclear:
                third = await rt.pipeline(unclear, lambda e, _x, _i: rt.agent(p.solve(e, 2, 3), role="solver", schema=S("solution"), label=f"solve:{e['id']}#3", phase="Solve", effort="high"))
                pairs3 = [{**next(x for x in pairs if x["exercise_id"] == e["id"]), "blind_answers": (next(x for x in pairs if x["exercise_id"] == e["id"])["blind_answers"]) + ([third[i]] if third[i] else [])}
                          for i, e in enumerate(unclear)]
                cmp3 = await rt.agent(p.compare(pairs3, f"{rnd}-tiebreak"), role="verifier", schema=S("compares"), label=f"compare:x{len(pairs3)}", phase="Solve", tier="mid", effort="medium")
                for v in ((cmp3 or {}).get("verdicts") or []):
                    by_id[v["exercise_id"]] = v
        return {"by_id": by_id, "pairs": pairs}

    first = await solve_all(exercises0, "1")
    disagreed = [e for e in exercises0 if not (first["by_id"].get(e["id"]) or {}).get("agree")]
    rt.log(f"{len(exercises0) - len(disagreed)}/{len(exercises0)} solutions confirmed by blind solving; {len(disagreed)} to revise")

    revised_by_id: dict[str, dict] = {}
    if disagreed:
        def revise_thunk(e):
            v = first["by_id"].get(e["id"]) or {"agree": False, "who_is_right": "unclear", "notes": "no blind solver result"}
            sol = next((x for x in first["pairs"] if x["exercise_id"] == e["id"]), {}).get("blind_answers") or []
            return lambda: rt.agent(p.revise_exercise(e, sol[0] if sol else {}, v), role="exercise-writer", schema=S("exercise"), label=f"revise-ex:{e['id']}", phase="Solve", effort="high")
        revised_list = [r for r in await rt.parallel([revise_thunk(e) for e in disagreed]) if r]
        second = await solve_all(revised_list, "2") if revised_list else {"by_id": {}}
        for r in revised_list:
            v = second["by_id"].get(r["id"])
            agree = bool(v and v.get("agree"))
            revised_by_id[r["id"]] = {**r, "verified": agree,
                                      "verifier_notes": (r.get("verifier_notes") or "revised after a solver disagreement; re-verified") if agree
                                      else ((v or {}).get("notes") or r.get("verifier_notes") or "solver still disagrees")}

    exercises = []
    for e in exercises0:
        if e["id"] in revised_by_id:
            exercises.append(revised_by_id[e["id"]])
            continue
        v = first["by_id"].get(e["id"])
        exercises.append({**e, "verified": bool(v and v.get("agree")), "verifier_notes": v.get("notes") if v and not v.get("agree") else e.get("verifier_notes")})
    rt.log(f"{sum(1 for e in exercises if e['verified'])}/{len(exercises)} exercise solutions verified by blind solving")

    rt.phase("Assemble")
    run_facts = {"depth": depth, "agents": rt.calls + 1, "missing": missing,
                 "sections": [{"id": b["id"], "title": b.get("title"), "ok": b["verification"]["ok"], "issues": b["verification"]["issues"]} for b in blocks],
                 "exercises": [present(id=e.get("id"), difficulty=e.get("difficulty"), origin=e.get("origin"), verified=e.get("verified"), verifier_notes=e.get("verifier_notes")) for e in exercises],
                 "revised": list(revised_by_id)}
    summary = await rt.agent(p.assemble(run_facts), role="assembler", schema=S("summary"), label="assembler", effort="high")

    if depth == "deep" and summary and summary.get("errors") == 0:
        critique = await rt.agent(p.critique(), role="verifier", schema=S("critique"), label="critic", phase="Assemble", effort="high")
        if critique and critique.get("gaps"):
            rt.log(f"critic found {len(critique['gaps'])} gaps; patching")
            summary = (await rt.agent(p.patch(critique["gaps"]), role="assembler", schema=S("summary"), label="patch", phase="Assemble")) or summary

    return {
        **(summary or {"page_json": f"{workdir}/page.json", "html": None, "errors": -1, "warnings": -1, "open_flags": ["assembler returned nothing"]}),
        "agents": rt.calls, "depth": depth, "chunks": len(chunks), "diagrams": len(diagrams),
        "sections": {"taught": len(blocks), "expected": len(spine["sections"]), "missing": missing},
        "unverified_sections": [b["id"] for b in blocks if not b["verification"]["ok"]],
        "exercises": {"total": len(exercises), "verified": sum(1 for e in exercises if e["verified"]), "disagreed": [e["id"] for e in exercises if not e["verified"]]},
        "concept_graph": "add after assembly: graph-pipeline (harness graph --index -> mapper -> harness graph)" if graphs else "off",
        "recall": "add after assembly: recall-pipeline (harness recall --index -> recaller -> harness recall)" if recall_on else "off",
    }
