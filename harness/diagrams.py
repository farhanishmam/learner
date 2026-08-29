"""Process the `diagrams` list of a page.json:
   plot     -> execute the matplotlib script (sandboxed subprocess) -> diagrams/<id>.svg
   mermaid  -> static lint (diagram type keyword, no init directives / scripts)
   svg      -> static lint (root <svg>, viewBox, no scripts / external refs)
Writes diagrams.json {id: {ok, kind, path?, error?}} next to page.json. Real Mermaid parse errors are
caught later by `harness check --browser`.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

MERMAID_TYPES = ("graph", "flowchart", "sequenceDiagram", "classDiagram", "stateDiagram", "stateDiagram-v2",
                 "erDiagram", "journey", "gantt", "pie", "quadrantChart", "requirementDiagram", "gitGraph",
                 "mindmap", "timeline", "zenuml", "sankey-beta", "xychart-beta", "block-beta", "packet-beta",
                 "kanban", "architecture-beta", "radar-beta", "treemap-beta")

PLOT_PROLOGUE = '''import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
plt.rcParams.update({
    "figure.figsize": (6.4, 3.8), "figure.dpi": 100, "savefig.transparent": True,
    "font.family": "sans-serif", "font.size": 10,
    "axes.edgecolor": "#8b939e", "axes.labelcolor": "#7a7f87", "axes.titlecolor": "#7a7f87",
    "xtick.color": "#7a7f87", "ytick.color": "#7a7f87", "text.color": "#7a7f87",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": "#8b939e", "grid.alpha": 0.25, "grid.linestyle": "-",
    "axes.prop_cycle": matplotlib.cycler(color=["#2f6fdf", "#d9480f", "#0f9d8a", "#7c5cff", "#9a6b2f", "#4338ca"]),
    "legend.frameon": False, "axes.facecolor": "none", "figure.facecolor": "none",
})
def show(*a, **k):  # no GUI
    pass
plt.show = show
'''
PLOT_EPILOGUE = '''
import matplotlib.pyplot as _plt, os as _os
_plt.savefig(_os.environ["LEARNER_OUT"], format="svg", bbox_inches="tight", transparent=True)
'''


def lint_mermaid(src: str) -> str | None:
    s = src.strip()
    if not s:
        return "empty mermaid source"
    first = s.splitlines()[0].strip()
    if first.startswith("%%{"):
        return "init directives (%%{...}) are not allowed; theme is set by the page"
    if not any(first.startswith(t) for t in MERMAID_TYPES):
        return f"first line must be a diagram type ({', '.join(MERMAID_TYPES[:6])}, ...), got: {first[:40]!r}"
    if re.search(r"<script|javascript:|click\s+\w+\s+href", s, re.I):
        return "scripts / click handlers are not allowed"
    return None


def lint_svg(src: str) -> str | None:
    s = src.strip()
    if not s.startswith("<svg"):
        return "svg source must start with <svg"
    if not s.endswith("</svg>"):
        return "svg source must end with </svg>"
    if "viewBox" not in s.split(">", 1)[0]:
        return "root <svg> needs a viewBox"
    if re.search(r"<script|<foreignObject|xlink:href\s*=\s*\"http|href\s*=\s*\"http|@import|url\(", s, re.I):
        return "scripts, foreignObject, external references are not allowed"
    return None


def run_plot(src: str, out_svg: Path, timeout: int = 90) -> str | None:
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        script = Path(td) / "plot.py"
        script.write_text(PLOT_PROLOGUE + src + PLOT_EPILOGUE, encoding="utf-8")
        env = {"PATH": os.environ.get("PATH", ""), "MPLBACKEND": "Agg", "LEARNER_OUT": str(out_svg.resolve()),
               "MPLCONFIGDIR": td, "HOME": td, "PYTHONDONTWRITEBYTECODE": "1"}
        try:
            r = subprocess.run([sys.executable, str(script)], cwd=td, env=env, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return f"timed out after {timeout}s"
        if r.returncode != 0:
            tail = (r.stderr or r.stdout).strip().splitlines()[-6:]
            return "script failed:\n" + "\n".join(tail)
    if not out_svg.exists() or out_svg.stat().st_size < 200:
        return "script produced no SVG"
    return None


def process(workdir: Path) -> bool:
    workdir = Path(workdir)
    page = json.loads((workdir / "page.json").read_text(encoding="utf-8"))
    results: dict[str, dict] = {}
    ok_all = True
    seen: set[str] = set()
    for d in page.get("diagrams", []) or []:
        did, kind, src = d.get("id", "?"), d.get("kind"), d.get("source", "")
        if did in seen:
            results[did] = {"ok": False, "kind": kind, "error": "duplicate diagram id"}
            ok_all = False
            continue
        seen.add(did)
        err: str | None
        entry: dict = {"kind": kind}
        if kind == "mermaid":
            err = lint_mermaid(src)
        elif kind == "svg":
            err = lint_svg(src)
        elif kind == "plot":
            out = workdir / "diagrams" / f"{did}.svg"
            err = run_plot(src, out)
            if not err:
                entry["path"] = f"diagrams/{did}.svg"
        else:
            err = f"unknown kind {kind!r}"
        entry["ok"] = err is None
        if err:
            entry["error"] = err
            ok_all = False
        results[did] = entry
        print(f"[diagrams] {did:<28} {kind:<8} {'ok' if not err else 'FAIL: ' + err.splitlines()[0]}")
    (workdir / "diagrams.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    n = len(results)
    print(f"[diagrams] {sum(1 for r in results.values() if r['ok'])}/{n} ok")
    return ok_all
