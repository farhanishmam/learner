"""harness check <workdir> [--browser]

  1. page.json validates against the schema
  2. content rules (coverage, worked examples have numbers, exercises verified, ...)
  3. rendered HTML: every <details> has a <summary>, #links resolve, images/assets exist
  4. --browser: headless Chromium renders the page; KaTeX / Mermaid errors and console errors are
     collected; light + dark screenshots are written to <workdir>/check/
Writes <workdir>/check.json. Returns True when there are no errors (warnings allowed).
"""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import jsonschema
from referencing import Registry, Resource

from . import prefs
from .graph import graph_issues
from .recall import recall_issues
from .render import output_paths, valid_placements_for

HERE = Path(__file__).resolve().parent
Issue = tuple[str, str, str]   # severity, where, message


def load_validator(kind: str) -> jsonschema.Draft202012Validator:
    reg = Registry()
    for f in (HERE / "schema").glob("*.schema.json"):
        s = json.loads(f.read_text(encoding="utf-8"))
        reg = reg.with_resource(s["$id"], Resource.from_contents(s))
    schema = json.loads((HERE / "schema" / f"{kind}.schema.json").read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema, registry=reg)


# --------------------------------------------------------------------------- content rules
def _has_numbers(text: str) -> bool:
    return bool(re.search(r"\d", text or ""))


def _words(*texts) -> int:
    return sum(len(str(t or "").split()) for t in texts)


# reading budgets (words). A card should take 4-8 minutes; the JS/Python prompts ask for <= CARD_TARGET and check warns above CARD_MAX.
CARD_TARGET, CARD_MAX = 1200, 1600
SECTION_TARGET, SECTION_MAX = 2000, 2600


def check_recompute(page: dict, workdir: Path, issues: list[Issue]) -> None:
    """What `harness recompute` found about the examples' own scripts (worked_example_code / example_code)."""
    rc = workdir / "recompute.json"
    data = json.loads(rc.read_text(encoding="utf-8")) if rc.exists() else None
    units = [("concept", c["id"], c.get("worked_example_code")) for c in page.get("concepts", []) or []] + \
            [("section", s["id"], s.get("example_code")) for s in page.get("sections", []) or []]
    for kind, uid, code in units:
        where = f"{kind}:{uid}"
        if not code:
            continue
        st = (data or {}).get(uid)
        if not st or not st.get("ran"):
            issues.append(("warn", where, "has worked-example code that was not re-run — `harness recompute <workdir>`"))
        elif not st.get("ok"):
            issues.append(("error", where, f"worked-example code fails when re-run: {str(st.get('error') or '')[:200]}"))
        elif st.get("unmatched"):
            u = st["unmatched"]
            issues.append(("warn", where, f"{len(u)} number(s) in the example were not printed by its script: {', '.join(map(str, u[:8]))}"))


def check_paper(page: dict, issues: list[Issue]) -> None:
    concepts = page.get("concepts", [])
    ids = {c["id"] for c in concepts}
    if len(concepts) < 3:
        issues.append(("warn", "concepts", f"only {len(concepts)} concepts; expected 5-10 for a paper"))
    for c in concepts:
        w = c.get("worked_example", "")
        if len(w) < 300:
            issues.append(("warn", f"concept:{c['id']}", f"worked example is short ({len(w)} chars); show every intermediate step"))
        if not _has_numbers(w):
            issues.append(("warn", f"concept:{c['id']}", "worked example has no concrete numbers"))
        n = _words(c.get("intuition"), c.get("formal"), w)
        if n > CARD_MAX:
            issues.append(("warn", f"concept:{c['id']}", f"card is long ({n} words; target <= {CARD_TARGET}, about 6 minutes) — cut what does not help a learner do the thing"))
        for d in c.get("depends_on", []) or []:
            if d not in ids:
                issues.append(("error", f"concept:{c['id']}", f"depends_on references unknown concept id {d!r}"))
    if len(page.get("self_check", [])) < 5:
        issues.append(("warn", "self_check", f"{len(page.get('self_check', []))} questions; expected 5-8"))
    for side in ("before", "after"):
        for e in (page.get("lineage") or {}).get(side, []) or []:
            if e.get("source") == "unconfirmed":
                issues.append(("info", f"lineage:{side}", f"unconfirmed: {e.get('title')}"))
    for key, sev in (("walkthrough", "warn"), ("glossary", "warn"), ("results", "info"), ("lineage", "warn"), ("prerequisites", "info")):
        if not page.get(key):
            issues.append((sev, key, "missing"))


def check_book(page: dict, workdir: Path, issues: list[Issue]) -> None:
    sections = page.get("sections", [])
    have = {s["id"] for s in sections}
    sj = workdir / "sections.json"
    if sj.exists():
        info = json.loads(sj.read_text(encoding="utf-8"))
        expected = [s for s in info["sections"] if not s.get("is_exercises") and not re.search(r"further reading|bibliograph", s["title"], re.I)]
        missing = [f"{s['id']} {s['title']}" for s in expected if s["id"] not in have]
        for m in missing:
            issues.append(("error", "coverage", f"section not covered: {m}"))
    for s in sections:
        if len(s.get("analogy", "")) < 80:
            issues.append(("warn", f"section:{s['id']}", "analogy is very short"))
        if not any(len(e) >= 200 for e in s.get("examples", [])):
            issues.append(("warn", f"section:{s['id']}", "no substantial worked example (>=200 chars)"))
        if not s.get("pitfalls"):
            issues.append(("info", f"section:{s['id']}", "no pitfalls listed"))
        n = _words(s.get("core_idea"), s.get("analogy"), s.get("breakdown"), s.get("formal"), *(s.get("examples") or []))
        if n > SECTION_MAX:
            issues.append(("warn", f"section:{s['id']}", f"section block is long ({n} words; target <= {SECTION_TARGET}) — cut what does not help a learner do the thing"))
    ex = page.get("exercises", [])
    if len(ex) < 6:
        issues.append(("warn", "exercises", f"only {len(ex)} exercises; expected 6-12"))
    diffs = {e.get("difficulty") for e in ex}
    for d in (1, 2, 3):
        if d not in diffs:
            issues.append(("warn", "exercises", f"no {'★' * d} exercises"))
    for e in ex:
        if e.get("verified") is False:
            issues.append(("warn", f"exercise:{e['id']}", "solver disagreed with the solution"))
        elif "verified" not in e:
            issues.append(("info", f"exercise:{e['id']}", "solution not independently verified"))
        if not e.get("hint"):
            issues.append(("info", f"exercise:{e['id']}", "no hint"))
        for sid in e.get("section_ids", []) or []:
            if sid not in have:
                issues.append(("warn", f"exercise:{e['id']}", f"section_ids references unknown section {sid!r}"))


def check_media(page: dict, issues: list[Issue]) -> None:
    valid = valid_placements_for(page)
    for f in page.get("figures", []) or []:
        pl = f.get("placement")
        if pl and pl != "none" and pl not in valid:
            issues.append(("warn", f"figure:{f['id']}", f"placement {pl!r} matches nothing; shown under 'More figures'"))
    seen = set()
    for d in page.get("diagrams", []) or []:
        if d["id"] in seen:
            issues.append(("error", f"diagram:{d['id']}", "duplicate id"))
        seen.add(d["id"])
        if d.get("placement") not in valid:
            issues.append(("warn", f"diagram:{d['id']}", f"placement {d.get('placement')!r} matches nothing; shown under 'More figures'"))


# --------------------------------------------------------------------------- html
class _Audit(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.hrefs: list[str] = []
        self.srcs: list[str] = []
        self.details_stack: list[bool] = []
        self.details_without_summary = 0
        self.katex = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "a" and a.get("href", "").startswith("#"):
            self.hrefs.append(a["href"][1:])
        if tag in ("img", "script") and a.get("src"):
            self.srcs.append(a["src"])
        if tag == "link" and a.get("href") and a.get("rel") == "stylesheet":
            self.srcs.append(a["href"])
        if tag == "details":
            self.details_stack.append(False)
        if tag == "summary" and self.details_stack:
            self.details_stack[-1] = True
        if "katex-src" in (a.get("class") or ""):
            self.katex += 1

    def handle_endtag(self, tag):
        if tag == "details" and self.details_stack:
            if not self.details_stack.pop():
                self.details_without_summary += 1


def check_html(html_path: Path, issues: list[Issue]) -> dict:
    p = _Audit()
    p.feed(html_path.read_text(encoding="utf-8"))
    for h in p.hrefs:
        if h and h not in p.ids:
            issues.append(("error", "html", f"broken internal link #{h}"))
    for s in p.srcs:
        if s.startswith(("http:", "https:", "data:")):
            issues.append(("warn", "html", f"external resource {s} (pages should be offline-only)"))
        elif not (html_path.parent / s).exists():
            issues.append(("error", "html", f"missing file {s}"))
    if p.details_without_summary:
        issues.append(("error", "html", f"{p.details_without_summary} <details> without <summary>"))
    return {"ids": len(p.ids), "internal_links": len(p.hrefs), "katex_spans": p.katex}


# --------------------------------------------------------------------------- browser
def browser_check(html_path: Path, checkdir: Path, screenshots: bool, issues: list[Issue], page: dict | None = None,
                  show: dict[str, bool] | None = None) -> dict | None:
    page = page or {}
    show = show or prefs.show_map(None)          # blocks prefs.json hides are not on the page, so they cannot be expected to start
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        issues.append(("warn", "browser", "playwright not installed: uv sync --extra browser && uv run playwright install chromium"))
        return None
    checkdir.mkdir(parents=True, exist_ok=True)
    console: list[str] = []
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1280, "height": 1000})
        pg.on("console", lambda m: console.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: console.append(f"pageerror: {e}"))
        pg.goto(html_path.resolve().as_uri())
        try:
            pg.wait_for_function("window.__learnerReady === true", timeout=120000)
        except Exception as e:  # noqa: BLE001
            issues.append(("error", "browser", f"page never signalled ready: {e}"))
        stats = pg.evaluate("window.__learnerStats || {}")
        stats["consoleErrors"] = console
        stats["scrollHeight"] = pg.evaluate("document.documentElement.scrollHeight")
        if stats.get("katexErrors"):
            bad = pg.evaluate("[...document.querySelectorAll('.katex-error')].map(e => e.title + ' :: ' + e.textContent.slice(0, 90))")
            for x in bad:
                issues.append(("error", "katex", x))
        if stats.get("mermaidErrors"):
            bad = pg.evaluate("[...document.querySelectorAll('.mermaid-error')].map(e => e.title + ' :: ' + e.textContent.slice(0, 90))")
            for x in bad:
                issues.append(("error", "mermaid", x))
        for c in console:
            issues.append(("warn", "console", c[:300]))
        if page.get("concept_graph") and show.get("graphs", True):
            g = stats.get("graph") or {}
            if not g.get("nodes"):
                issues.append(("error", "concept_graph", "the interactive graph did not lay out in the browser (see console errors)"))
        if page.get("recall") and show.get("recall", True):
            r = stats.get("recall") or {}
            if not r.get("cards"):
                issues.append(("error", "recall", "the practice deck did not start in the browser (see console errors)"))
        if screenshots:
            pg.screenshot(path=str(checkdir / "light-top.png"))
            pg.screenshot(path=str(checkdir / "light-full.png"), full_page=True)
            pg.evaluate("window.__learnerSetTheme('dark')")
            pg.wait_for_timeout(400)
            pg.screenshot(path=str(checkdir / "dark-top.png"))
            pg.screenshot(path=str(checkdir / "dark-full.png"), full_page=True)
            stats["screenshots"] = [str(checkdir / n) for n in ("light-top.png", "light-full.png", "dark-top.png", "dark-full.png")]
        b.close()
    return stats


# --------------------------------------------------------------------------- main
def check(workdir: Path, out: Path = Path("output"), browser: bool = False, screenshots: bool = True) -> bool:
    workdir, out = Path(workdir), Path(out)
    issues: list[Issue] = []
    page = json.loads((workdir / "page.json").read_text(encoding="utf-8"))
    kind = "paper" if page.get("type") == "paper" else "book"
    v = load_validator(kind)
    for err in sorted(v.iter_errors(page), key=lambda e: list(map(str, e.path))):
        where = "/".join(str(x) for x in err.path) or "$"
        issues.append(("error", f"schema:{where}", err.message[:240]))
    if kind == "paper":
        check_paper(page, issues)
    else:
        check_book(page, workdir, issues)
    check_media(page, issues)
    check_recompute(page, workdir, issues)
    if page.get("concept_graph"):
        issues.extend(graph_issues(page))
    else:
        issues.append(("info", "concept_graph", "no concept graph (run with --graphs, or `harness graph <workdir> --derive` for papers)"))
    if page.get("recall"):
        issues.extend(recall_issues(page))
    else:
        issues.append(("info", "recall", "no active-recall deck (add one with `/upgrade`, or `harness recall <workdir> --derive`)"))
    dj = workdir / "diagrams.json"
    if dj.exists():
        for did, st in json.loads(dj.read_text(encoding="utf-8")).items():
            if not st.get("ok"):
                issues.append(("error", f"diagram:{did}", st.get("error", "failed")))
    elif page.get("diagrams"):
        issues.append(("warn", "diagrams", "diagrams.json missing — run `harness diagrams <workdir>`"))
    outdir, html_path = output_paths(page, out)
    html_stats = None
    if html_path.exists():
        html_stats = check_html(html_path, issues)
    else:
        issues.append(("error", "html", f"not rendered yet: {html_path}"))
    show = prefs.show_map(workdir)
    hidden = [k for k, on in show.items() if not on]
    if hidden:
        issues.append(("info", "prefs", f"hidden by {workdir / prefs.FILE}: {', '.join(hidden)} (`harness render {workdir} --show all` restores them)"))
    stats = browser_check(html_path, workdir / "check", screenshots, issues, page, show) if browser and html_path.exists() else None
    errors = [i for i in issues if i[0] == "error"]
    warns = [i for i in issues if i[0] == "warn"]
    report = {"ok": not errors, "html": str(html_path), "errors": len(errors), "warnings": len(warns),
              "issues": [{"severity": s, "where": w, "message": m} for s, w, m in issues], "html_stats": html_stats, "browser": stats}
    (workdir / "check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for s, w, m in issues:
        print(f"[check] {s.upper():<5} {w:<28} {m}")
    print(f"[check] {'OK' if not errors else 'FAIL'}: {len(errors)} errors, {len(warns)} warnings -> {workdir / 'check.json'}")
    if stats and stats.get("screenshots"):
        print(f"[check] screenshots: {', '.join(stats['screenshots'])}")
    return not errors
