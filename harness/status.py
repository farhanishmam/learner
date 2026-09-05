"""What a run has left on disk, and whether `--resume` can pick it up.   `harness status <workdir> [--json]`

Reads two things and nothing else:
  parts/            which agent outputs exist (spine, cards / sections, verdicts, lineage, exercises, diagrams, deck, graph, crosscut, run)
  run/journal.jsonl the portable runtime's journal — how many agent calls succeeded, failed or were replayed, and how many cached
                    results `uv run harness run <workdir> --resume` would replay instead of re-spending
A run launched through Claude Code's Workflow tool leaves parts/ but no journal (its resume is same-session only); that case is
reported as such so the caller knows to use `harness run --resume` next time rather than relaunching from scratch.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

VERIFY = re.compile(r"^verify-(.+?)(?:-(fidelity|recompute|tiebreak|recheck|v\d+))?$")   # v\d+ = the pre-2026-09 three-vote files


def inventory(workdir: Path) -> dict:
    workdir = Path(workdir)
    parts = workdir / "parts"
    inv: dict = {"workdir": str(workdir), "parts_dir": parts.exists(), "page": (workdir / "page.json").exists()}
    names = sorted(p.stem for p in parts.glob("*.json")) if parts.exists() else []
    spine = None
    if "spine" in names:
        try:
            spine = json.loads((parts / "spine.json").read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            spine = None
    inv["type"] = "book_chapter" if (spine and "sections" in spine) else ("paper" if spine else ("book_chapter" if "/chapters/" in workdir.as_posix() + "/" else "paper"))
    inv["spine"] = spine is not None
    cards = [n[len("concept-"):] for n in names if n.startswith("concept-") and n != "concept-graph"]
    sections = [n[len("section-"):] for n in names if n.startswith("section-")]
    verdicts: dict[str, dict] = {}
    for n in names:
        m = VERIFY.match(n)
        if m:
            verdicts.setdefault(m.group(1), {})[m.group(2) or "single"] = _ok(parts / f"{n}.json")
    expected = [c["id"] for c in (spine or {}).get("concepts") or []] if inv["type"] == "paper" else [s["id"].replace(".", "-") for s in (spine or {}).get("sections") or []]
    have = cards if inv["type"] == "paper" else sections
    inv["units"] = {"expected": expected, "written": have, "missing": [x for x in expected if x not in have],
                    "verified": {k: _verdict_state(v) for k, v in verdicts.items()}}
    inv["blocks"] = {k: (k in names) for k in ("lineage", "walkthrough", "results", "exercises", "concept-graph", "recall", "crosscut", "run")}
    inv["diagram_batches"] = sorted(n for n in names if n.startswith("diagrams-"))
    inv["compare_rounds"] = sorted(n for n in names if n.startswith("compare-"))
    inv["revised_exercises"] = sorted(n[len("exercise-revised-"):] for n in names if n.startswith("exercise-revised-"))
    inv["journal"] = _journal(workdir / "run")
    return inv


def _ok(p: Path):
    try:
        return bool(json.loads(p.read_text(encoding="utf-8")).get("ok"))
    except Exception:  # noqa: BLE001
        return None


def _verdict_state(v: dict) -> bool | None:
    """recheck > tiebreak > single > the two lenses (both ok -> True, both failed -> False, split -> None = undecided);
    legacy v1/v2/v3 votes decide by majority."""
    for k in ("recheck", "tiebreak", "single"):
        if k in v:
            return v[k]
    votes = [x for k, x in v.items() if re.fullmatch(r"v\d+", k)]
    if votes:
        return sum(1 for x in votes if x is False) < (len(votes) + 1) // 2 if len(votes) > 1 else votes[0]
    lenses = [v[k] for k in ("fidelity", "recompute") if k in v]
    if lenses and all(x is True for x in lenses):
        return True
    if lenses and all(x is False for x in lenses):
        return False
    return None


def _journal(rundir: Path) -> dict | None:
    j = rundir / "journal.jsonl"
    if not j.exists():
        return None
    calls = Counter()
    phase = None
    for line in j.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("kind") == "phase":
            phase = rec.get("phase")
        elif rec.get("kind") == "agent":
            calls["cached" if rec.get("cached") else ("ok" if rec.get("ok") else "failed")] += 1
        elif rec.get("kind") == "run_end":
            calls["completed_runs"] += 1
    cached_results = len(list((rundir / "results").glob("*.json"))) if (rundir / "results").exists() else 0
    return {"agent_calls": dict(calls), "last_phase": phase, "cached_results": cached_results,
            "resume": f"uv run harness run {rundir.parent} --resume  (replays {cached_results} unchanged call(s))" if cached_results else None}


def print_status(inv: dict) -> None:
    print(f"{inv['workdir']}  ({inv['type']})  page.json: {'yes' if inv['page'] else 'no'}  parts/: {'yes' if inv['parts_dir'] else 'no'}")
    u = inv["units"]
    unit = "concepts" if inv["type"] == "paper" else "sections"
    print(f"  spine: {'yes' if inv['spine'] else 'NO'};  {unit}: {len(u['written'])}/{len(u['expected']) or '?'} written"
          + (f", missing: {', '.join(u['missing'])}" if u["missing"] else ""))
    if u["verified"]:
        states = Counter("verified" if v is True else "rejected" if v is False else "undecided" for v in u["verified"].values())
        print(f"  verdicts on disk: {dict(states)}")
    print("  blocks: " + ", ".join(f"{k}={'yes' if v else 'no'}" for k, v in inv["blocks"].items()))
    print(f"  diagram batches: {len(inv['diagram_batches'])}; compare rounds: {len(inv['compare_rounds'])}; revised exercises: {len(inv['revised_exercises'])}")
    j = inv["journal"]
    if j is None:
        print("  journal: none (a Claude Code Workflow run, or no run yet) — an interrupted run can only be resumed within the same Claude Code session;\n"
              "           next time run it as `uv run harness run <workdir> [--depth d]` so `--resume` can replay finished calls")
    else:
        print(f"  journal: {j['agent_calls']} — last phase {j['last_phase']!r}; {j['cached_results']} cached result(s)"
              + (f"\n  resume:  {j['resume']}" if j["resume"] else ""))


def run(workdir: str, as_json: bool) -> int:
    inv = inventory(Path(workdir))
    if as_json:
        print(json.dumps(inv, indent=2, ensure_ascii=False))
    else:
        print_status(inv)
    return 0
