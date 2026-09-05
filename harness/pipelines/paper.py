"""paper-pipeline — kept in lockstep with .claude/workflows/paper-pipeline.js (same DAG, same batching, same tiers, same prompts).

Paper PDF -> study page: reader builds the spine, explainers write concept cards, verifiers check them (deep: two lenses +
a tiebreaker), historian web-checks lineage, diagrammers draw as each batch of cards is ready, the assembler writes the
cross-cutting content and runs `harness assemble` (deterministic stitch -> recompute -> diagrams -> render -> check).
The recall deck and the concept map are added AFTER assembly by the recall / graph pipelines (the same path /upgrade uses).
args: { workdir: "work/paper/<slug>", depth: "quick"|"standard"|"deep", chunks?: [...], graphs: bool, recall: bool (default true) }
"""
from __future__ import annotations

import asyncio

from .common import (DEAD_VERIFIER, DIAGRAM_BATCH, FORMAT, FORMAT_DIAGRAMS, FORMAT_FIGURES, FORMAT_GRAPH, FORMAT_LINEAGE, FORMAT_RECALL, NOTE_BATCH_CHARS,
                     NOTE_BATCH_MAX, batch_by_chars, chunk_index, depth_of, format_line, groups_of, is_refs, js, load_chunks, present, slim_note)
from .schemas import S

META = {
    "name": "paper-pipeline",
    "phases": [
        {"title": "Notes", "detail": "batched noters (~26k chars each) — no agent reads the whole document"},
        {"title": "Interpret", "detail": "reader builds the shared spine"},
        {"title": "Explain", "detail": "one explainer per concept (one retry if it returns nothing)"},
        {"title": "Verify", "detail": "standard: one verifier per card; deep: fidelity + recompute lenses in parallel, a tiebreaker only when they split"},
        {"title": "Diagram", "detail": "one diagrammer per batch of 4 cards, starting as soon as that batch is verified"},
        {"title": "Research", "detail": "historian (WebSearch), walkthrough, results"},
        {"title": "Assemble", "detail": "assembler writes parts/crosscut.json + parts/run.json, then `harness assemble` (parts -> page.json -> recompute -> diagrams -> render -> check)"},
    ],
}
SCHEMA = "harness/schema/paper.schema.json"
EXTRA_FORMAT = {"reader": [FORMAT_FIGURES], "historian": [FORMAT_LINEAGE], "diagrammer": [FORMAT_DIAGRAMS], "assembler": [FORMAT_FIGURES, FORMAT_DIAGRAMS, FORMAT_LINEAGE]}
VERIFY_MODES = {
    "full": ("Modes: fidelity + recompute.",
             "Read those pages; run `uv run harness recompute {w} --only {id}` (it reruns the card's worked_example_code and lists numbers the script never printed) and recompute with Python whatever it does not cover."),
    "fidelity": ("Mode: fidelity only (deep run — a second verifier recomputes the numbers independently; do not spend effort on arithmetic).",
                 "Read those pages; quote the offending sentence and the source line for every claim the source does not support or contradicts."),
    "recompute": ("Mode: recompute only (deep run — a second verifier checks fidelity independently; do not spend effort on the prose).",
                  "Run `uv run harness recompute {w} --only {id}` first, then recompute with Python whatever the script does not cover (derivations without code, numbers quoted from the source)."),
    "tiebreak": ("Mode: tiebreak (deep run). Two verifiers with different lenses disagreed on this card; their issues are below. Check everything they checked — fidelity and recompute — and give the final verdict.",
                 "Read those pages; run `uv run harness recompute {w} --only {id}`; decide each issue below on the evidence."),
    "recheck": ("Mode: recheck (fidelity + recompute) of a card revised after the issues below — confirm each is fixed and nothing else broke.",
                "Read those pages; run `uv run harness recompute {w} --only {id}`; recompute with Python whatever it does not cover."),
}
NO_WEB_NOTE = ("\nNOTE: this harness has no web search. Build \"before\" from the paper's own reference list only; mark every \"after\" entry "
               "source \"unconfirmed\" with confidence low unless you are certain of it, and list it under unconfirmed.")


class Prompts:
    """Every prompt the pipeline sends — one method per JS builder of the same name. tests/test_prompt_parity.py evaluates
    the JS with Node on identical inputs and compares byte for byte, so keep the text verbatim."""

    def __init__(self, rt, workdir: str, depth: str, graphs: bool, recall_on: bool):
        self.rt, self.workdir, self.depth, self.graphs, self.recall_on = rt, workdir, depth, graphs, recall_on
        self.web_note = ""                        # NO_WEB_NOTE on harnesses without web search (gameplan §2.4); "" reproduces the JS
        self.chunks: list[dict] = []
        self.notes: list[dict] = []
        self.refs_chunk: dict | None = None
        self.chunk_idx = ""
        self.notes_json = ""

    def set_notes(self, chunks: list[dict], notes: list[dict], refs_chunk: dict | None = None) -> None:
        self.chunks, self.notes, self.refs_chunk = chunks, notes, refs_chunk
        self.notes_json = js([slim_note(n) for n in notes])
        self.chunk_idx = chunk_index(chunks)

    def base(self, role: str) -> str:
        w = self.workdir
        return f"""You are the {role} for a PAPER study page (depth: {self.depth}).
Workdir: {w}
{format_line(role, EXTRA_FORMAT)}
- Source text: {w}/source.md — [[page N]] markers, headings from bookmarks, [[figure ...]] markers. Equations are lossy:
  when an exact formula matters, Read the PDF (path in {w}/meta.json -> "source_file") with the pages parameter.
- Figures: {w}/figures.json; PNG crops under {w}/figures/ (Read them to see what they show).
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
Task: build the spine every later agent shares — from the per-chunk NOTES below, opening chunk files only where the notes are not precise enough.
Chunk index:
{self.chunk_idx}
NOTES: {self.notes_json}
- 5-10 concepts, ordered so dependencies come first, kebab-case ids, each with source_anchor and where_to_read.
- figure_placements: for every figure in figures.json (not tables) choose a placement key (overview | lineage |
  concept:<id> | walkthrough | results | none) and write why_it_matters.
- prior_work_summary: what the paper says about earlier work, keeping its [N] reference numbers — the historian starts there.
- reading_minutes: your estimate for the finished study page (typically 30-60).
Parts file: {self.workdir}/parts/spine.json"""

    @staticmethod
    def spine_view(spine: dict, concept_fields: tuple[str, ...]) -> str:
        return js(present(meta=spine.get("meta"), big_picture=spine.get("big_picture"), key_equations=spine.get("key_equations"),
                          concepts=[present(**{k: x.get(k) for k in concept_fields}) for x in spine["concepts"]]))

    def explain(self, c: dict, spine: dict) -> str:
        return f"""{self.base('explainer')}
Shared spine (use its names, notation and concept ids):
{self.spine_view(spine, ('id', 'name', 'one_liner'))}

Your concept: {js(c)}
Read what where_to_read points at (and the PDF page when the equation matters). Figures for this concept: {js(c.get('figure_ids') or [])}.
Write the concept card: intuition (you may include one :::intuition callout), formal (paper's notation; domain "{spine['meta']['domain']}" flavour),
worked_example (concrete numbers, every step, computed with Python), worked_example_code (the standalone script you ran — it must print every number the text shows),
misconceptions (1-3), depends_on (ids from the spine only), source_anchor.
Budget: <= 1200 words across intuition + formal + worked_example (a 4-8 minute read); every verifier and the recaller re-read this card.
Parts file: {self.workdir}/parts/concept-{c['id']}.json"""

    def verify(self, card: dict, c: dict, mode: str, issues: list | None = None) -> str:
        w = self.workdir
        head, how = VERIFY_MODES[mode]
        suffix = "" if mode == "full" else f"-{mode}"
        raised = f"\nIssues raised so far: {js(issues or [])}" if mode in ("tiebreak", "recheck") else ""
        return f"""{self.base('verifier')}
{head}{raised}
Card to check: {js(card)}
Source to check against: {c['where_to_read']} (source_anchor {c['source_anchor']}). {how.format(w=w, id=c['id'])}
ok=false if anything is unsupported by the source, contradicts it, or does not recompute.
Parts file: {w}/parts/verify-{c['id']}{suffix}.json"""

    def revise(self, card: dict, c: dict, issues: list, spine: dict) -> str:
        return f"""{self.base('explainer')}
Revise this concept card so every issue below is fixed. Keep everything that was right. Recompute numbers with Python and update worked_example_code to match.
Domain flavour: {spine['meta']['domain']}. Source: {c['where_to_read']}.
Card: {js(card)}
Issues from the verifier: {js(issues)}
Parts file: {self.workdir}/parts/concept-{c['id']}.json"""

    def diagram(self, cards: list[dict], gi: int) -> str:
        view = js([present(id=c.get("id"), name=c.get("name"), one_liner=c.get("one_liner"), intuition=c.get("intuition"), formal=c.get("formal"), worked_example=c.get("worked_example")) for c in cards])
        return f"""{self.base('diagrammer')}
You are drawing for {len(cards)} concept card(s) at once. Judge them together: do not draw the same idea twice, and skip any card where
a picture adds nothing over the text (returning fewer diagrams than cards is the normal, correct outcome).
Cards: {view}
For each diagram set placement to "concept:<that card's id>" and start its id with the card's id. Test plot scripts in Bash before returning them.
Parts file: {self.workdir}/parts/diagrams-{gi + 1}.json"""

    def historian(self, spine: dict) -> str:
        w = self.workdir
        refs = f"{w}/{self.refs_chunk['file']}" if self.refs_chunk else f"the last chunk listed in {w}/chunks.json"
        deep = " Deep mode: confirm EVERY entry on the web, including the before entries, and look for 2-3 additional successors beyond the obvious ones." if self.depth == "deep" else ""
        return f"""{self.base('historian')}
Paper: {js(spine['meta'])}
What the paper says about prior work: {spine['prior_work_summary']}
Reference list: {refs} — read it directly (it was deliberately not summarised).
Build the lineage: 3-6 "before" entries grounded in the paper's references (source "ref [N]"), 3-6 "after" entries
confirmed with WebSearch (source = URL) or marked "unconfirmed".{deep}{self.web_note}
Parts file: {w}/parts/lineage.json"""

    def walkthrough(self, spine: dict) -> str:
        return f"""{self.base('explainer')}
Role: walkthrough author. Spine: {self.spine_view(spine, ('id', 'name', 'where_to_read'))}
Write the end-to-end walkthrough: one tiny, fully concrete instance (e.g. a 3-token sentence, a 2x2 matrix, d=4) run through the paper's
method from input to output, 3-6 steps, every number computed with Python and shown. setup = what the toy instance is and why it is
enough. Each step: title + body (markdown, math, small code allowed). Optionally 1 diagram (placement "walkthrough" or "walkthrough:<step number>"; rules in {FORMAT_DIAGRAMS}).
Parts file: {self.workdir}/parts/walkthrough.json"""

    def results(self, spine: dict) -> str:
        return f"""{self.base('reader')}
Role: results interpreter. Spine summary of experiments: {spine.get('experiments_summary') or '(none provided)'}
Read the experiments / results / tables / ablation sections. For each headline claim (2-5): claim, evidence (which table/figure, actual
numbers), how_to_read (what to compare, what the metric means), caveats (what to be skeptical of). Then limitations (2-5): issue + later_work
(only what you are confident about; say "unknown" otherwise).
Parts file: {self.workdir}/parts/results.json"""

    def assemble(self, run_facts: dict) -> str:
        w = self.workdir
        return f"""{self.base('assembler')}
Schema: {SCHEMA}. Build {w}/page.json in three steps — you author only the cross-cutting content; `harness assemble` copies everything else from the parts files.
1. Write {w}/parts/run.json with EXACTLY this JSON (the run's facts; do not edit them):
{js(run_facts)}
2. Read the parts files — they hold the full content; do not retype them:
- {w}/parts/spine.json — meta, tldr, prerequisites, big_picture, figure_placements
- {w}/parts/concept-<id>.json for every id in run.json (a missing file is already a flag)
- {w}/parts/lineage.json, {w}/parts/walkthrough.json, {w}/parts/results.json
- {w}/parts/diagrams-*.json (the diagrams produced this run; ids and placements are already set)
Then write {w}/parts/crosscut.json — the only content you author: glossary, self_check (5-8 hidden-answer questions spanning the concepts; first-pass
questions — the recall deck is added after assembly by the recaller), cheat_sheet, further_reading (only items you are sure exist), diagrams (one mermaid
timeline of the lineage at placement "lineage"), optional figures overrides ({{id, placement, why_it_matters}} only where the spine's placement is wrong),
optional verification.fidelity_issues you noticed while reading (never fewer flags than run.json).
3. Run: uv run harness assemble {w}
It stitches page.json (meta.slug and source_file, figures from figures.json with the spine's placements, verification with every flag from run.json and
lineage.unconfirmed), reruns every worked_example_code, executes diagrams, renders and checks.
Fix errors by editing the parts file at fault (a card -> parts/concept-<id>.json, your content -> parts/crosscut.json) and re-running assemble; never edit
page.json (assemble overwrites it). Max 4 rounds. Do not invent content for a missing part.
Return SUMMARY: page_json path, html path, errors, warnings, open_flags (every remaining warning/flag, verbatim), notes."""

    def quick(self) -> str:
        w = self.workdir
        g = (f"\nconcept_graph (rules in {FORMAT_GRAPH}: one node per concept card with ref \"concept:<id>\", plus problem / prerequisite / result nodes, 1-3 edges per node each with a relation verb, a kind and a 2-4 sentence summary of how the two connect, and a 3-5 sentence summary of the whole map),") if self.graphs else ""
        r = (f"\nrecall (rules in {FORMAT_RECALL}: 10-25 cards, 1-3 per concept, each {{id, kind, prompt, answer (checkable fact first, <= 60 words), ref \"concept:<id>\", source_anchor}}, mixing kinds, none of them repeating a self_check question),") if self.recall_on else ""
        return f"""{self.base('assembler')}
QUICK MODE: you are the only writer. Per-chunk notes are below; open chunk files (index below) only for the parts you explain in depth. Write a complete {w}/page.json that validates against {SCHEMA}:
meta (slug = workdir folder name, source_file from meta.json, domain), tldr x3, prerequisites (2-4), big_picture, lineage (before/after from the
paper's own references only, source "ref [N]", confidence high; no web research), 4-8 concept cards each with a worked example whose numbers you
computed with Python (and its worked_example_code), walkthrough (3-5 steps), results (2-4), limitations (1-3), self_check (5-8), glossary, cheat_sheet, figures (every figure in
figures.json with a placement + why_it_matters), diagrams (one mermaid or svg per mechanism where a picture beats a paragraph; rules in {FORMAT_DIAGRAMS}),{g}{r}
verification {{ depth: "quick", fidelity_issues: [], unconfirmed_history: [], example_recheck: [] }}.
Chunk index:
{self.chunk_idx}
NOTES: {self.notes_json}
Then run: uv run harness recompute {w} && uv run harness diagrams {w} && uv run harness render {w} && uv run harness check {w}; fix errors (max 4 rounds).
Return SUMMARY."""

    def critique(self) -> str:
        g = ", an edge on the concept map (page.concept_graph) whose summary the cards do not support" if self.graphs else ""
        return f"""{self.base('verifier')}
Mode: completeness critic. Read {self.workdir}/page.json (and skim the source). List concrete gaps a learner would hit: a concept used but never
explained, a worked example that skips a step, a claim without a source anchor, a figure placed where it does not belong, a self-check question
that no card answers{g}. For each: where, gap, fix (specific). Empty list if the page is genuinely complete."""

    def patch(self, gaps: list) -> str:
        w = self.workdir
        return f"""{self.base('assembler')}
Apply these fixes by editing the parts files at fault ({w}/parts/concept-<id>.json for a card, {w}/parts/crosscut.json for glossary / self-check / cheat sheet / further reading), keeping everything else: {js(gaps)}
Then run: uv run harness assemble {w}; fix errors (max 3 rounds). Return SUMMARY."""


async def run(rt, args: dict) -> dict:
    workdir = args.get("workdir")
    depth = depth_of(args)
    graphs = bool(args.get("graphs"))                 # --graphs: the quick writer draws the map itself; standard/deep add it after assembly (graph-pipeline)
    recall_on = args.get("recall") is not False        # the deck likewise: quick writes it inline; standard/deep add it after assembly (recall-pipeline)
    if not workdir:
        raise ValueError("args.workdir is required, e.g. work/paper/<slug>")
    p = Prompts(rt, workdir, depth, graphs, recall_on)
    if "web" not in rt.adapter.capabilities:
        p.web_note = NO_WEB_NOTE

    # ----------------------------------------------------------------- notes (nobody reads the whole document at once)
    rt.phase("Notes")
    chunks = list(args["chunks"]) if isinstance(args.get("chunks"), list) and args.get("chunks") else load_chunks(workdir)
    if not chunks:   # the JS asks a haiku agent to read chunks.json; Python reads it itself and only falls back to an agent if the file is absent
        r = await rt.agent(f"Read {workdir}/chunks.json and return its \"chunks\" array unchanged (run `uv run harness chunk {workdir}` first if the file is missing).",
                           schema=S("chunks"), label="chunk-index", tier="fast", effort="low")
        chunks = list((r or {}).get("chunks") or [])
    if not chunks:
        raise RuntimeError("no chunks: run `uv run harness chunk <workdir>` first")
    refs_chunk = next((c for c in chunks if is_refs(c)), None)      # the historian reads it directly; no notes needed
    to_note = batch_by_chars([c for c in chunks if not is_refs(c)], NOTE_BATCH_CHARS, NOTE_BATCH_MAX)
    note_groups = [g for g in await rt.pipeline(to_note, lambda b, _x, _i: rt.agent(
        p.note(b), role="noter", schema=S("notes-batch"), label=f"notes:{b[0]['id']}-{b[-1]['id']}", phase="Notes", tier="fast", effort="low")) if g]
    notes = [n for g in note_groups for n in (g.get("notes") or [])]
    rt.log(f"{len(notes)}/{len(chunks) - (1 if refs_chunk else 0)} chunks noted by {len(to_note)} noter(s)")
    p.set_notes(chunks, notes, refs_chunk)

    # ----------------------------------------------------------------- quick mode
    if depth == "quick":
        rt.phase("Assemble")
        summary = await rt.agent(p.quick(), role="assembler", schema=S("summary"), label="quick-writer")
        return {**(summary or {"page_json": f"{workdir}/page.json", "html": None, "errors": -1, "warnings": -1, "open_flags": ["quick writer returned nothing"]}),
                "agents": rt.calls, "depth": depth, "chunks": len(chunks),
                "concept_graph": "written by the quick writer" if graphs else "off", "recall": "written by the quick writer" if recall_on else "off"}

    # ----------------------------------------------------------------- standard / deep
    rt.phase("Interpret")
    spine = await rt.agent(p.reader(), role="reader", schema=S("paper-spine"), label="reader")
    if not spine:
        raise RuntimeError("reader returned nothing")
    rt.log(f"spine: {len(spine['concepts'])} concepts, domain={spine['meta']['domain']}")

    # research runs concurrently with the per-concept pipeline
    research = asyncio.ensure_future(rt.parallel([
        lambda: rt.agent(p.historian(spine), role="historian", schema=S("lineage"), label="historian", phase="Research", effort="high"),
        lambda: rt.agent(p.walkthrough(spine), role="explainer", schema=S("walkthrough"), label="walkthrough", phase="Research"),
        lambda: rt.agent(p.results(spine), role="reader", schema=S("results"), label="results", phase="Research"),
    ]))

    lenses = depth == "deep"

    async def verdict(mode: str, card: dict, c: dict, issues: list | None = None):
        label = f"recheck:{c['id']}" if mode == "recheck" else f"verify:{c['id']}{'' if mode == 'full' else '-' + mode}"
        extra = {"tier": "mid"} if mode == "recheck" else {}          # the recheck confirms a fix against a named list of issues: mid tier is enough
        return await rt.agent(p.verify(card, c, mode, issues), role="verifier", schema=S("verdict"), label=label, phase="Verify", effort="medium", **extra)

    async def revise_and_recheck(card: dict, c: dict, issues: list) -> dict:
        revised = await rt.agent(p.revise(card, c, issues, spine), role="explainer", schema=S("concept"), label=f"revise:{c['id']}", phase="Verify")
        if not revised:
            return {"card": card, "ok": False, "issues": issues}
        recheck = await verdict("recheck", revised, c, issues)
        ok = bool(recheck and recheck.get("ok"))
        return {"card": revised, "ok": ok, "issues": [] if ok else (recheck["issues"] if recheck and recheck.get("issues") is not None else issues)}

    async def verify(card: dict, c: dict) -> dict:
        if not lenses:
            v = await verdict("full", card, c)
            if not v:                                                  # a verifier that returned nothing is a flag, never a pass
                return {"card": card, "ok": False, "issues": [DEAD_VERIFIER]}
            if v.get("ok"):
                return {"card": card, "ok": True, "issues": []}
            return await revise_and_recheck(card, c, v.get("issues") or [])
        # deep: two lenses in parallel; a third verifier only when they disagree (or one of them died)
        got = [v for v in await rt.parallel([lambda: verdict("fidelity", card, c), lambda: verdict("recompute", card, c)]) if v]
        raised = [i for v in got if not v.get("ok") for i in (v.get("issues") or [])]
        if len(got) == 2 and all(v.get("ok") for v in got):
            return {"card": card, "ok": True, "issues": []}
        if len(got) == 2 and not any(v.get("ok") for v in got):
            issues = raised                                            # both lenses reject: no tiebreak needed
        else:
            t = await verdict("tiebreak", card, c, raised)
            if t and t.get("ok"):
                return {"card": card, "ok": True, "issues": []}
            issues = ((t.get("issues") or []) + raised) if t else (raised + [DEAD_VERIFIER])
        return await revise_and_recheck(card, c, issues)

    rt.phase("Explain")

    async def explain(c: dict):
        card = await rt.agent(p.explain(c, spine), role="explainer", schema=S("concept"), label=f"explain:{c['id']}", phase="Explain", effort="high")
        if not card:
            rt.log(f"explain:{c['id']} returned nothing — retrying once")
            card = await rt.agent(p.explain(c, spine), role="explainer", schema=S("concept"), label=f"explain:{c['id']}#retry", phase="Explain", effort="high")
        return card

    async def make_card(c: dict):
        card = await explain(c)
        if not card:
            return None
        v = await verify(card, c)
        return {**v["card"], "verification": {"ok": v["ok"], "issues": v["issues"]}}

    async def guarded(coro, what: str):
        try:
            return await coro
        except Exception as e:  # noqa: BLE001
            rt.log(f"{what} failed: {e}")
            return None

    card_tasks = [asyncio.ensure_future(guarded(make_card(c), f"concept {c['id']}")) for c in spine["concepts"]]

    # diagrams: one diagrammer per batch of 4 cards, launched the moment that batch is verified (no barrier on the slowest card)
    async def diagram_group(idxs: list[int], gi: int):
        ready = [x for x in await asyncio.gather(*(card_tasks[i] for i in idxs)) if x]
        if not ready:
            return None
        return await rt.agent(p.diagram(ready, gi), role="diagrammer", schema=S("diagrams"), label=f"diagrams:{gi + 1}", phase="Diagram", tier="mid", effort="medium")

    diagram_tasks = [asyncio.ensure_future(guarded(diagram_group(idxs, gi), f"diagrams {gi + 1}"))
                     for gi, idxs in enumerate(groups_of(list(range(len(spine["concepts"]))), DIAGRAM_BATCH))]

    cards = [x for x in await asyncio.gather(*card_tasks) if x]
    missing = [f"{c['id']} {c.get('name')}" for c in spine["concepts"] if not any(k["id"] == c["id"] for k in cards)]
    rt.log(f"{len(cards)}/{len(spine['concepts'])} cards; {sum(1 for c in cards if not c['verification']['ok'])} with open verifier issues"
           + (f"; MISSING: {', '.join(missing)}" if missing else ""))

    rt.phase("Diagram")
    diagram_groups = [d for d in await asyncio.gather(*diagram_tasks) if d]
    diagrams = [it for d in diagram_groups for it in (d.get("items") or [])]
    rt.log(f"{len(diagrams)} diagrams from {len(diagram_groups)} diagrammer(s)")

    lineage, walkthrough, results = await research

    rt.phase("Assemble")
    run_facts = {"depth": depth, "agents": rt.calls + 1, "missing": missing,
                 "concepts": [{"id": c["id"], "name": c.get("name"), "ok": c["verification"]["ok"], "issues": c["verification"]["issues"]} for c in cards]}
    summary = await rt.agent(p.assemble(run_facts), role="assembler", schema=S("summary"), label="assembler", effort="high")

    if depth == "deep" and summary and summary.get("errors") == 0:
        critique = await rt.agent(p.critique(), role="verifier", schema=S("critique"), label="critic", phase="Assemble", effort="high")
        if critique and critique.get("gaps"):
            rt.log(f"critic found {len(critique['gaps'])} gaps; patching")
            summary = (await rt.agent(p.patch(critique["gaps"]), role="assembler", schema=S("summary"), label="patch", phase="Assemble")) or summary

    unconfirmed = (lineage or {}).get("unconfirmed") or []
    return {
        **(summary or {"page_json": f"{workdir}/page.json", "html": None, "errors": -1, "warnings": -1, "open_flags": ["assembler returned nothing"]}),
        "agents": rt.calls, "depth": depth, "chunks": len(chunks), "diagrams": len(diagrams),
        "concepts": len(cards), "missing": missing,
        "unverified_cards": [c["id"] for c in cards if not c["verification"]["ok"]],
        "unconfirmed_history": unconfirmed,
        "concept_graph": "add after assembly: graph-pipeline (harness graph --index -> mapper -> harness graph)" if graphs else "off",
        "recall": "add after assembly: recall-pipeline (harness recall --index -> recaller -> harness recall)" if recall_on else "off",
    }
