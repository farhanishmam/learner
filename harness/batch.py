"""`harness batch <folder|files...>` — many documents, one after another, each through `harness study`.

  uv run harness batch paper/                                every PDF / EPUB / Markdown file in paper/, as papers
  uv run harness batch book/                                 every chapter of every book (chapters from the bookmarks)
  uv run harness batch book/mml.pdf --chapters 2,3,5 --depth deep
  uv run harness batch paper/ book/ --graphs --inline        both folders; the map and a single-file export for each page
  uv run harness batch paper/ --via claude                   the Claude Code skill per document: `claude -p "/paper <file> …"`
  uv run harness batch paper/ --dry-run                      the plan and the exact commands; nothing runs

Every `harness study` option passes through (--depth, --graphs, --no-recall, --hide, --adapter, --browser, --inline,
--resume, --concurrency). A document whose page already exists is skipped unless --force — the rule the skills follow —
so a batch that was interrupted is simply run again. --parallel N runs N documents at once; the default is one, because
each run already fans out to `concurrency` agent processes. Per document: work/batch/<stamp>/<name>.log (that run's
stdout + stderr); at the end work/batch/<stamp>/batch.json and a table on stdout. Exit status 1 if any document failed.

`--via claude` is the form plan.md §M7 first named: one headless `claude -p "/paper …"` per document, the skill doing
what it does interactively. It needs Claude Code and the tools its Workflow spawns pre-approved (the allowed tools of
learner.toml's claude profile, plus the agents' own); `--via study` (default) is the portable runtime and the path
verified end to end here.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .ingest import slugify
from .inputs import SUPPORTED, describe

PAGE_LINE = re.compile(r"^page:\s+(\S+)", re.M)
EXPORT_LINE = re.compile(r"^export:\s+(\S+)", re.M)
AGENTS_LINE = re.compile(r"^agents:\s+(\d+) on (\S+) .*?cost (\S+?);", re.M)
CHECK_LINE = re.compile(r"^check:\s+(clean|issues)", re.M)


@dataclass
class Options:
    depth: str = "standard"
    graphs: bool = False
    recall: bool = True
    hide: str | None = None
    adapter: str | None = None
    browser: bool = False
    inline: bool = False
    force: bool = False
    resume: bool = False
    concurrency: int | None = None
    via: str = "study"
    work: Path = Path("work")
    out: Path = Path("output")


@dataclass
class Item:
    file: str
    kind: str                       # paper | book
    chapter: str | None
    slug: str
    workdir: str                    # where page.json lands (a guess for a chapter picked by title)
    exists: bool
    status: str = "pending"         # pending | dry-run | skipped | done | failed
    note: str = ""
    seconds: float = 0.0
    rc: int | None = None
    page: str | None = None
    export: str | None = None
    agents: int | None = None
    cost: str | None = None
    check: str | None = None
    log: str | None = None
    command: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.slug + (f"-{Path(self.workdir).name}" if self.chapter else "")


# --------------------------------------------------------------------------- the plan
def find_documents(paths: list[str | Path]) -> list[Path]:
    """Files given directly, plus every supported file in each folder (not recursive; sorted; hidden files skipped)."""
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            out += sorted((f for f in p.iterdir() if f.is_file() and f.suffix.lower() in SUPPORTED and not f.name.startswith(".")),
                          key=lambda f: f.name.lower())
        elif p.is_file():
            out.append(p)
        else:
            raise SystemExit(f"[batch] {p}: no such file or folder")
    seen: set[Path] = set()
    uniq = []
    for f in out:
        r = f.resolve()
        if r not in seen:
            seen.add(r)
            uniq.append(f)
    return uniq


def infer_type(path: Path, explicit: str | None) -> str:
    """--type wins; otherwise the folder's name says (paper/ or book/); otherwise a paper."""
    if explicit:
        return explicit
    return "book" if path.parent.name.lower() in ("book", "books", "textbook", "textbooks") else "paper"


def chapter_tag(info: dict, spec: str) -> str | None:
    """The chapters/<tag> directory `harness slice` will use for this spec, when it can be known before slicing."""
    if re.fullmatch(r"\d+", spec.strip()):
        return f"ch{int(spec):02d}"
    want = spec.strip().lower()
    for c in info.get("chapters") or []:
        if want in (c.get("title") or "").lower() and c.get("number") and str(c["number"]).isdigit():
            return f"ch{int(c['number']):02d}"
    return None


def plan(paths: list[str | Path], *, doc_type: str | None = None, chapters: str | None = None, work: Path = Path("work")) -> list[Item]:
    items: list[Item] = []
    for f in find_documents(paths):
        kind = infer_type(f, doc_type)
        slug = slugify(f.stem)
        if kind == "paper":
            wd = work / "paper" / slug
            items.append(Item(str(f), "paper", None, slug, str(wd), (wd / "page.json").exists()))
            continue
        try:
            info = describe(f)
        except Exception as e:  # noqa: BLE001 — a damaged file is one failed row, not a dead batch
            items.append(Item(str(f), "book", None, slug, str(work / "book" / slug), False, status="failed", note=f"could not open: {e}"))
            continue
        if chapters and chapters.strip().lower() != "all":
            specs = [s.strip() for s in chapters.split(",") if s.strip()]
        else:
            specs = [str(c["chapter"]) for c in info.get("chapters") or []]
        if not specs:
            items.append(Item(str(f), "book", None, slug, str(work / "book" / slug), False, status="skipped",
                              note="no chapter bookmarks; run `harness study <file> --type book --pages a-b` for a page range"))
            continue
        for spec in specs:
            tag = chapter_tag(info, spec)
            wd = work / "book" / slug / "chapters" / (tag or f"({spec})")
            items.append(Item(str(f), "book", spec, slug, str(wd), bool(tag) and (wd / "page.json").exists()))
    return items


# --------------------------------------------------------------------------- one document -> one command
def study_argv(item: Item, o: Options) -> list[str]:
    """The `harness study …` arguments (after the interpreter prefix) — exactly what a shell would type."""
    args = ["study", item.file, "--type", item.kind, "--depth", o.depth, "--out", str(o.out), "--work", str(o.work)]
    if item.chapter:
        args += ["--chapter", item.chapter]
    if o.graphs:
        args.append("--graphs")
    if not o.recall:
        args.append("--no-recall")
    if o.hide:
        args += ["--hide", o.hide]
    if o.adapter:
        args += ["--adapter", o.adapter]
    if o.browser:
        args.append("--browser")
    if o.inline:
        args.append("--inline")
    if o.force:
        args.append("--force")
    if o.resume:
        args.append("--resume")
    if o.concurrency:
        args += ["--concurrency", str(o.concurrency)]
    return args


def claude_argv(item: Item, o: Options, profile: dict | None = None) -> list[str]:
    """`claude -p "/paper <file> …"`: the Claude Code skill, headless. Tool approvals mirror learner.toml's claude profile
    (the adapter's flags) plus what the skill's Workflow agents use, so nothing waits on a prompt."""
    from .adapters.claude import DEFAULT_ALLOWED_BASH
    prof = profile or {}
    skill = f"/{item.kind} {_sh(item.file)}"
    if item.chapter:
        skill += f" --chapter {_sh(item.chapter)}"
    skill += f" --depth {o.depth}"
    if o.graphs:
        skill += " --graphs"
    if not o.recall:
        skill += " --no-recall"
    if o.force:
        skill += " --force"
    allowed = list(prof.get("allowed_tools", DEFAULT_ALLOWED_BASH)) + ["Bash(ls *)", "Bash(open *)", "Read", "Glob", "Grep",
                                                                          "Write", "Edit", "WebSearch", "WebFetch", "Workflow", "Agent"]
    argv = [str(prof.get("binary", "claude")), "-p", skill, "--permission-mode", str(prof.get("permission_mode", "dontAsk"))]
    argv += list(prof.get("extra_args", ["--no-session-persistence"]))
    return argv + ["--allowedTools", *dict.fromkeys(allowed)]


def _sh(a: str) -> str:
    return a if re.fullmatch(r"[\w./@:+=,-]+", a) else "'" + a.replace("'", "'\\''") + "'"


def read_report(text: str) -> dict:
    """What `harness study` printed under '== learner report ==' (the same lines the upload panel reads)."""
    rep: dict = {}
    m = PAGE_LINE.search(text)
    if m and m.group(1) != "NOT":
        rep["page"] = m.group(1)
    m = EXPORT_LINE.search(text)
    if m:
        rep["export"] = m.group(1)
    m = AGENTS_LINE.search(text)
    if m:
        rep["agents"], rep["adapter"], rep["cost"] = int(m.group(1)), m.group(2), m.group(3)
    m = CHECK_LINE.search(text)
    if m:
        rep["check"] = m.group(1)
    return rep


# --------------------------------------------------------------------------- running
class Batch:
    def __init__(self, items: list[Item], o: Options, argv_prefix: list[str] | None = None, stamp: str | None = None):
        self.items, self.o = items, o
        self.argv_prefix = argv_prefix or [sys.executable, "-m", "harness.cli"]
        self.dir = Path(o.work) / "batch" / (stamp or time.strftime("%Y%m%d-%H%M%S"))
        self.profile: dict = {}
        if o.via == "claude":
            from . import config as cfgmod
            prof = cfgmod.load().profiles.get("claude")
            self.profile = dict(prof.options) if prof else {}
            self.profile.setdefault("binary", getattr(prof, "binary", "claude") if prof else "claude")

    def command(self, item: Item) -> list[str]:
        if self.o.via == "claude":
            return claude_argv(item, self.o, self.profile)
        return self.argv_prefix + study_argv(item, self.o)

    def display(self, item: Item) -> str:
        argv = claude_argv(item, self.o, self.profile) if self.o.via == "claude" else ["uv", "run", "harness"] + study_argv(item, self.o)
        return " ".join(_sh(a) for a in argv)

    def run_one(self, item: Item) -> Item:
        log = self.dir / f"{item.name}.log"
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION")}
        env.update(PYTHONUNBUFFERED="1", MPLBACKEND="Agg")
        item.command = self.command(item)
        item.log = str(log)
        t0 = time.time()
        with log.open("w", encoding="utf-8") as fh:
            fh.write(f"$ {self.display(item)}\n")
            fh.flush()
            try:
                rc = subprocess.run(item.command, stdout=fh, stderr=subprocess.STDOUT, env=env).returncode
            except OSError as e:
                fh.write(f"\n[batch] could not start: {e}\n")
                rc = -1
        item.seconds = round(time.time() - t0, 1)
        item.rc = rc
        rep = read_report(log.read_text(encoding="utf-8", errors="replace"))
        item.page, item.export, item.agents, item.cost, item.check = rep.get("page"), rep.get("export"), rep.get("agents"), rep.get("cost"), rep.get("check")
        if self.o.via == "claude" and not item.page:
            wd = Path(item.workdir)
            if (wd / "page.json").exists():
                from .render import output_paths
                item.page = str(output_paths(json.loads((wd / "page.json").read_text(encoding="utf-8")), self.o.out)[1])
        item.status = "done" if rc == 0 else "failed"
        if rc != 0:
            item.note = f"exit {rc}" + (" (the page was written; see its check report)" if item.page else "")
        print(f"[batch] {item.status:<6} {item.name} in {_mmss(item.seconds)}{' — ' + item.page if item.page else ''}{' — ' + item.note if item.note and rc != 0 else ''}", flush=True)
        return item

    def run(self, parallel: int = 1, dry_run: bool = False) -> int:
        todo = []
        for it in self.items:
            if it.status != "pending":
                continue
            if it.exists and not self.o.force:
                it.status, it.note = "skipped", "page exists (--force re-runs it; /upgrade adds missing blocks)"
            elif dry_run:
                it.status, it.command = "dry-run", self.command(it)
            else:
                todo.append(it)
        if dry_run:
            for it in self.items:
                print(f"[batch] {it.status:<7} {it.name:<44} {self.display(it) if it.status == 'dry-run' else it.note}")
            print(f"[batch] dry run: {sum(1 for i in self.items if i.status == 'dry-run')} would run, "
                  f"{sum(1 for i in self.items if i.status == 'skipped')} skipped")
            return 0
        self.dir.mkdir(parents=True, exist_ok=True)
        print(f"[batch] {len(todo)} to run, {sum(1 for i in self.items if i.status == 'skipped')} skipped; logs in {self.dir}/", flush=True)
        t0 = time.time()
        if todo:
            with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
                list(pool.map(self.run_one, todo))
        self.write_summary(time.time() - t0)
        return 0 if not any(i.status == "failed" for i in self.items) else 1

    def write_summary(self, seconds: float) -> Path:
        summary = {"created": time.time(), "seconds": round(seconds, 1), "options": {**asdict(self.o), "work": str(self.o.work), "out": str(self.o.out)},
                   "items": [asdict(i) for i in self.items]}
        (self.dir / "batch.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        counts = {s: sum(1 for i in self.items if i.status == s) for s in ("done", "failed", "skipped")}
        print(f"\n== batch report == {len(self.items)} document(s): {counts['done']} done, {counts['failed']} failed, "
              f"{counts['skipped']} skipped — {_mmss(seconds)}")
        w = max(12, min(44, max(len(i.name) for i in self.items))) if self.items else 12
        print(f"  {'document':<{w}} {'type':<6} {'chapter':<10} {'status':<8} {'time':>7} {'agents':>6} {'cost':>7}  page")
        for i in self.items:
            page = i.page or (i.note if i.status in ("skipped", "failed") else "")
            print(f"  {i.name:<{w}} {i.kind:<6} {(i.chapter or '-'):<10} {i.status:<8} {_mmss(i.seconds) if i.seconds else '-':>7} "
                  f"{(i.agents if i.agents is not None else '-'):>6} {(i.cost or '-'):>7}  {page}")
        print(f"  summary: {self.dir / 'batch.json'}   (re-run the same command to pick up what failed; finished pages are skipped)")
        return self.dir / "batch.json"


def _mmss(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60}m {sec % 60:02d}s" if sec >= 60 else f"{sec}s"


def run(paths: list[str], *, doc_type: str | None, chapters: str | None, parallel: int = 1, via: str = "study", dry_run: bool = False,
        work: Path = Path("work"), out: Path = Path("output"), argv_prefix: list[str] | None = None, **opts) -> int:
    o = Options(via=via, work=Path(work), out=Path(out), **opts)
    items = plan(paths, doc_type=doc_type, chapters=chapters, work=o.work)
    if not items:
        print(f"[batch] nothing to do: no PDF, e-book or Markdown file under {', '.join(paths)}")
        return 0
    return Batch(items, o, argv_prefix).run(parallel=parallel, dry_run=dry_run)
