"""Rerun the code behind worked examples and compare what it prints with what the text says.
  harness recompute <workdir> [--only <id>]   -> <workdir>/recompute.json

Explainers and tutors compute their numbers in Python and paste them. When they also hand over the script
(`worked_example_code` on a concept card, `example_code` on a section block), this reruns it and lists every
"computed-looking" number in the prose that the script never printed. That turns the mechanical half of
verification — "do the numbers recompute?" — into a deterministic step; the verifier agent keeps the other half
(is the text faithful to the source?) and reads this report first. `harness check` turns the report into issues.

Numbers that count: anything with a decimal point or exponent, or an integer >= 100. Small integers (indices,
dimensions, "3 tokens"), years, page / section / equation / figure references are ignored. A number in the text
matches when the script printed (or its source contains) a value that rounds to it at the precision shown.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

NUM = re.compile(r"(?<![\w.])[-+]?(?:\d+\.\d+|\d+)(?:[eE][-+]?\d+)?(?![\w.]?\d)")
IGNORE = [
    r"\[\[page \d+\]\]", r"\bpp?\.\s?\d+(?:\s?[–-]\s?\d+)?", r"§\s?\d+(?:\.\d+)*", r"\[\d+(?:,\s*\d+)*\]",
    r"\b(?:Figure|Fig\.|Table|Eq\.|eq\.|Equation|Section|Chapter|Theorem|Definition|Lemma|Corollary|Proposition|Example|Exercise|Step)\s?\d+(?:\.\d+)*",
    r"\b(?:19|20)\d\d\b",                    # years
    r"https?://\S+",
]
TIMEOUT_S = 120


def _numbers(text: str) -> list[str]:
    text = text.replace("−", "-").replace("×", "*")
    for pat in IGNORE:
        text = re.sub(pat, " ", text)
    return NUM.findall(text)


def _checkable(tok: str) -> bool:
    if "." in tok or "e" in tok.lower():
        return True
    try:
        return abs(int(tok)) >= 100
    except ValueError:
        return False


def _matches(tok: str, candidates: list[float], raw_out: str) -> bool:
    if tok in raw_out:
        return True
    try:
        t = float(tok)
    except ValueError:
        return False
    if "e" in tok.lower():
        mant, ex = tok.lower().split("e")
        tol = 0.5 * 10 ** (int(ex) - (len(mant.split(".")[1]) if "." in mant else 0)) * (1 + 1e-9)
        return any(abs(c - t) <= tol for c in candidates)
    decimals = len(tok.split(".")[1]) if "." in tok else 0
    tol = 0.5 * 10 ** (-decimals) * (1 + 1e-9) + 1e-12
    return any(abs(c - t) <= tol for c in candidates)


def run_script(code: str, cwd: Path, name: str) -> tuple[bool, str, str, float]:
    cwd = Path(cwd).resolve()                       # the child runs inside cwd, so the script path must be absolute
    cwd.mkdir(parents=True, exist_ok=True)
    script = cwd / f"{name}.py"
    script.write_text(code, encoding="utf-8")
    env = {**os.environ, "MPLBACKEND": "Agg", "PYTHONHASHSEED": "0"}
    t0 = time.time()
    try:
        p = subprocess.run([sys.executable, str(script)], cwd=str(cwd), env=env, capture_output=True, text=True, timeout=TIMEOUT_S)
        return p.returncode == 0, p.stdout, (p.stderr.strip().splitlines() or [""])[-1] if p.returncode else "", time.time() - t0
    except subprocess.TimeoutExpired:
        return False, "", f"timed out after {TIMEOUT_S}s", time.time() - t0


def check_one(text: str, code: str, cwd: Path, name: str) -> dict:
    ok, out, err, secs = run_script(code, cwd, name)
    rec = {"ran": True, "ok": ok, "seconds": round(secs, 2)}
    if not ok:
        rec["error"] = err or "non-zero exit"
        return rec
    candidates = []
    for tok in _numbers(out) + _numbers(code):
        try:
            candidates.append(float(tok))
        except ValueError:
            pass
    text_nums = [t for t in _numbers(text) if _checkable(t)]
    unmatched = sorted({t for t in text_nums if not _matches(t, candidates, out)}, key=lambda s: (len(s), s))
    rec.update({"checked": len(set(text_nums)), "unmatched": unmatched, "printed": len(set(_numbers(out)))})
    return rec


def _items(workdir: Path, only: str | None) -> list[tuple[str, str, str | None]]:
    """(id, text, code) for every concept / section that could be recomputed."""
    parts = workdir / "parts"
    page = json.loads((workdir / "page.json").read_text(encoding="utf-8")) if (workdir / "page.json").exists() else None
    out: list[tuple[str, str, str | None]] = []

    def add_concept(c: dict) -> None:
        out.append((c["id"], c.get("worked_example") or "", c.get("worked_example_code")))

    def add_section(s: dict) -> None:
        out.append((s["id"], "\n".join(s.get("examples") or []), s.get("example_code")))

    if only:
        for cand in (parts / f"concept-{only}.json", parts / f"section-{only.replace('.', '-')}.json"):
            if cand.exists():
                d = json.loads(cand.read_text(encoding="utf-8"))
                (add_concept if "worked_example" in d else add_section)(d)
                return out
    if page:
        for c in page.get("concepts") or []:
            if not only or c["id"] == only:
                add_concept(c)
        for s in page.get("sections") or []:
            if not only or s["id"] == only:
                add_section(s)
        return out
    for f in sorted(parts.glob("concept-*.json")) if parts.exists() else []:
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("id") and (not only or d["id"] == only):
            add_concept(d)
    for f in sorted(parts.glob("section-*.json")) if parts.exists() else []:
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("id") and (not only or d["id"] == only):
            add_section(d)
    return out


def recompute(workdir: Path, only: str | None = None) -> dict:
    workdir = Path(workdir)
    report_path = workdir / "recompute.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if (only and report_path.exists()) else {}
    items = _items(workdir, only)
    if only and not items:
        print(f"[recompute] no concept or section with id {only!r} in {workdir}")
    for cid, text, code in items:
        if not code or not code.strip():
            report[cid] = {"ran": False, "reason": "no worked_example_code / example_code"}
            continue
        rec = check_one(text, code, workdir / "recompute", re.sub(r"[^A-Za-z0-9_-]", "-", cid))
        report[cid] = rec
        if not rec["ok"]:
            print(f"[recompute] ERROR {cid}: {rec['error']}")
        elif rec["unmatched"]:
            print(f"[recompute] WARN  {cid}: {len(rec['unmatched'])} number(s) in the text not printed by the script: {', '.join(rec['unmatched'][:8])}")
        else:
            print(f"[recompute] ok    {cid}: {rec['checked']} number(s) in the text all recompute")
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    ran = sum(1 for r in report.values() if r.get("ran"))
    print(f"[recompute] {ran}/{len(report)} example(s) had code; report -> {report_path}")
    return report
