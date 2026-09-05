"""`uv run harness serve` — the library in a browser, with an upload panel on the home page.

Serves `output/` (what every render writes) at http://127.0.0.1:8765 and adds a small JSON API the panel talks to:

  GET  /api/health                 {ok, adapter, profiles, catalog, depths, running}
  POST /api/upload?name=x.pdf      raw PDF body -> {upload, name, size, pages, title, has_bookmarks, chapters:[...]}
                                   (chapters come straight from the PDF's bookmarks; nothing is ingested yet)
  POST /api/jobs                   {upload, type, depth, chapter | pages, hide:[...], adapter?, resume?} -> the job
                                   copies the PDF into paper/ or book/ and queues `harness study <pdf> ...`
  GET  /api/jobs                   every job this and earlier servers ran, newest first
  GET  /api/jobs/<id>[?tail=80]    {status, phase, agents, log, page_url, ...} — the panel polls this while a job runs
  POST /api/jobs/<id>/cancel

No model is called from here. Jobs run `harness study` as a subprocess exactly as a shell would (one at a time — each run
already fans out to `concurrency` agent processes), and the log the panel shows is that process's stdout + stderr.
State: work/uploads/<id>.pdf (+ .json) and work/jobs/<id>/{job.json,log.txt}. Localhost only, no auth — do not expose it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import prefs
from .ingest import chapter_level, slugify
from .slice import EXERCISES_RE, _num, _strip

MAX_UPLOAD = 500 * 1024 * 1024
DEPTH_KEYS = tuple(d["key"] for d in prefs.DEPTHS)


# --------------------------------------------------------------------------- the PDF, before ingest
def safe_pdf_name(name: str) -> str:
    """'My Paper (v2).pdf' -> 'my-paper-v2.pdf' — the stem is what ingest turns into the slug."""
    stem = Path(name or "document").stem
    return f"{slugify(stem, 80) or 'document'}.pdf"


def describe_pdf(pdf: Path) -> dict:
    """Page count, title and the chapter list (from bookmarks) — what the form needs to offer a chapter picker."""
    import pymupdf
    doc = pymupdf.open(pdf)
    toc = doc.get_toc()
    title = ((doc.metadata or {}).get("title") or "").strip()
    chapters = []
    if toc:
        lvl = chapter_level(toc)
        for level, raw, page in toc:
            if level != lvl or EXERCISES_RE.match(raw):
                continue
            num = _num(raw)
            chapters.append({"number": num, "title": _strip(raw) or raw, "page": page, "chapter": num or raw})
    return {"pages": doc.page_count, "title": title, "has_bookmarks": bool(toc), "chapters": chapters}


def suggest_type(info: dict) -> str:
    """A hint for the form, not a decision: long documents with several chapter bookmarks read like books."""
    return "book" if info.get("pages", 0) > 60 and len(info.get("chapters") or []) >= 3 else "paper"


# --------------------------------------------------------------------------- job options -> `harness study` argv
def validate_options(opts: dict, profiles: list[str]) -> dict:
    """Normalise the form's JSON; ValueError with a plain message for anything the form should not have sent."""
    kind = str(opts.get("type") or "paper").lower()
    if kind not in ("paper", "book"):
        raise ValueError("type must be 'paper' or 'book'")
    depth = str(opts.get("depth") or "standard").lower()
    if depth not in DEPTH_KEYS:
        raise ValueError(f"depth must be one of {', '.join(DEPTH_KEYS)}")
    hide = prefs.parse_keys(opts.get("hide"))
    chapter = str(opts.get("chapter") or "").strip() or None
    pages = str(opts.get("pages") or "").strip() or None
    if pages and not re.fullmatch(r"\d+\s*-\s*\d+", pages):
        raise ValueError("pages must look like 23-70")
    if pages:
        pages = "-".join(x.strip() for x in pages.split("-"))
    if kind == "book" and not (chapter or pages):
        raise ValueError("a book needs a chapter or a page range")
    adapter = str(opts.get("adapter") or "").strip() or None
    if adapter and adapter not in profiles:
        raise ValueError(f"unknown adapter {adapter!r}; learner.toml has {', '.join(profiles)}")
    return {"type": kind, "depth": depth, "hide": hide, "chapter": chapter if kind == "book" else None,
            "pages": pages if kind == "book" and not chapter else None, "adapter": adapter,
            "resume": bool(opts.get("resume")), "browser": bool(opts.get("browser"))}


def study_args(pdf: str, o: dict, out: Path, work: Path) -> list[str]:
    """The `harness study ...` arguments for validated options (the display command and the subprocess share it)."""
    args = ["study", pdf, "--type", o["type"], "--depth", o["depth"], "--out", str(out), "--work", str(work)]
    if o["type"] == "book":
        args += ["--chapter", o["chapter"]] if o["chapter"] else ["--pages", o["pages"]]
    if "recall" in o["hide"]:
        args.append("--no-recall")
    if "graphs" not in o["hide"]:
        args.append("--graphs")
    args += ["--hide", ",".join(k for k in o["hide"] if k in prefs.SHOWN_KEYS) or "none"]
    if o.get("adapter"):
        args += ["--adapter", o["adapter"]]
    if o.get("resume"):
        args.append("--resume")
    if o.get("browser"):
        args.append("--browser")
    return args


# --------------------------------------------------------------------------- reading a run's log
PHASE_RE = re.compile(r"^── (.+?) ──")
AGENT_RE = re.compile(r"^\[.+?\] \S+ \(.+?\) [\d.]+s (✓|✗|cached)(?: [\d.]+k tok)?(?: \$([\d.]+))?")
WORKDIR_RE = re.compile(r"^\[study\] (?:ingested|chapter) -> (\S+)")
PAGE_RE = re.compile(r"^page:\s+(\S+)")


def parse_log(text: str, out: Path) -> dict:
    """Progress the panel can show: the current phase, agents done / failed, spend so far, the workdir and the page URL."""
    phase, workdir, page_url = None, None, None
    done = failed = cached = 0
    cost = 0.0
    for line in text.splitlines():
        line = line.rstrip()
        m = PHASE_RE.match(line)
        if m:
            phase = m.group(1).replace(" (sub-workflow)", "")
            continue
        m = AGENT_RE.match(line)
        if m:
            mark = m.group(1)
            done += mark != "✗"
            failed += mark == "✗"
            cached += mark == "cached"
            cost += float(m.group(2) or 0)
            continue
        m = WORKDIR_RE.match(line)
        if m:
            workdir = m.group(1)
            continue
        m = PAGE_RE.match(line)
        if m:
            page_url = page_url_for(m.group(1), out)
        elif line.startswith("== learner report =="):
            phase = "Report"
    return {"phase": phase, "agents_done": done, "agents_failed": failed, "agents_cached": cached,
            "cost_usd": round(cost, 2) if cost else None, "workdir": workdir, "page_url": page_url}


def page_url_for(html_path: str | Path, out: Path) -> str | None:
    """'output/paper/x/index.html' -> '/paper/x/index.html' (the server's root is `out`)."""
    try:
        rel = Path(html_path).resolve().relative_to(Path(out).resolve())
    except ValueError:
        return None
    return "/" + rel.as_posix()


# --------------------------------------------------------------------------- jobs
class Job:
    def __init__(self, data: dict):
        self.data = data
        self.proc: subprocess.Popen | None = None

    @property
    def id(self) -> str:
        return self.data["id"]


class JobStore:
    """work/jobs/<id>/{job.json,log.txt}; one worker thread runs queued jobs in order."""

    def __init__(self, jobs_dir: Path, out: Path, work: Path, argv_prefix: list[str] | None = None):
        self.dir, self.out, self.work = Path(jobs_dir), Path(out), Path(work)
        self.argv_prefix = argv_prefix or [sys.executable, "-m", "harness.cli"]
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()
        self.queue: list[str] = []
        self.wake = threading.Event()
        self.stopping = False
        self.dir.mkdir(parents=True, exist_ok=True)
        for jf in sorted(self.dir.glob("*/job.json")):
            try:
                data = json.loads(jf.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if data.get("status") in ("queued", "running"):        # left behind by a server that is gone
                data.update(status="failed", error="the server that ran this job stopped", finished=time.time())
                jf.write_text(json.dumps(data, indent=2), encoding="utf-8")
            self.jobs[data["id"]] = Job(data)
        self.worker = threading.Thread(target=self._loop, name="learner-jobs", daemon=True)
        self.worker.start()

    # ---- state
    def _save(self, job: Job) -> None:
        d = self.dir / job.id
        d.mkdir(parents=True, exist_ok=True)
        (d / "job.json").write_text(json.dumps(job.data, indent=2, ensure_ascii=False), encoding="utf-8")

    def _log_path(self, job: Job) -> Path:
        return self.dir / job.id / "log.txt"

    def log_text(self, job: Job) -> str:
        p = self._log_path(job)
        return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""

    def view(self, job: Job, tail: int | None = 80) -> dict:
        text = self.log_text(job)
        lines = text.splitlines()
        prog = parse_log(text, self.out)
        d = dict(job.data)
        d.update({k: v for k, v in prog.items() if v is not None or k not in d})
        if d.get("page_url") is None and prog.get("page_url"):
            d["page_url"] = prog["page_url"]
        d["log_lines"] = len(lines)
        d["log"] = "\n".join(lines[-tail:] if tail else lines)
        d["queue_position"] = (self.queue.index(job.id) + 1) if job.id in self.queue else 0
        return d

    def list(self) -> list[dict]:
        with self.lock:
            jobs = sorted(self.jobs.values(), key=lambda j: j.data.get("created", 0), reverse=True)
        return [{k: v for k, v in self.view(j, tail=0).items() if k != "log"} for j in jobs]

    def get(self, job_id: str) -> Job | None:
        with self.lock:
            return self.jobs.get(job_id)

    # ---- creating
    def submit(self, pdf: Path, name: str, options: dict) -> Job:
        job_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        args = study_args(str(pdf), options, self.out, self.work)
        data = {"id": job_id, "created": time.time(), "status": "queued", "file": str(pdf), "name": name, "options": options,
                "type": options["type"], "depth": options["depth"], "chapter": options.get("chapter"), "pages": options.get("pages"),
                "command": "uv run harness " + " ".join(_sh(a) for a in args), "args": args,
                "started": None, "finished": None, "returncode": None, "page_url": None, "workdir": None, "error": None}
        job = Job(data)
        with self.lock:
            self.jobs[job_id] = job
            self.queue.append(job_id)
        self._save(job)
        self.wake.set()
        print(f"[serve] queued {job_id}: {data['command']}", flush=True)
        return job

    def cancel(self, job: Job) -> bool:
        with self.lock:
            if job.id in self.queue:
                self.queue.remove(job.id)
                job.data.update(status="cancelled", finished=time.time(), error="cancelled before it started")
                self._save(job)
                return True
            proc = job.proc
        if proc and proc.poll() is None:
            _kill(proc)
            job.data.update(status="cancelled", error="cancelled")
            self._save(job)
            return True
        return False

    # ---- running
    def _loop(self) -> None:
        while not self.stopping:
            self.wake.wait(timeout=1.0)
            self.wake.clear()
            while not self.stopping:
                with self.lock:
                    if not self.queue:
                        break
                    job = self.jobs[self.queue.pop(0)]
                self._run(job)

    def _run(self, job: Job) -> None:
        job.data.update(status="running", started=time.time())
        self._save(job)
        log = self._log_path(job)
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "MPLBACKEND": "Agg"}
        with log.open("w", encoding="utf-8") as fh:
            fh.write(f"$ {job.data['command']}\n")
            fh.flush()
            try:
                job.proc = subprocess.Popen(self.argv_prefix + job.data["args"], stdout=fh, stderr=subprocess.STDOUT, env=env,
                                            start_new_session=True)
                rc = job.proc.wait()
            except OSError as e:
                fh.write(f"\n[serve] could not start: {e}\n")
                rc = -1
        prog = parse_log(self.log_text(job), self.out)
        if job.data["status"] != "cancelled":
            job.data["status"] = "done" if rc == 0 else "failed"
            if rc != 0:
                job.data["error"] = f"harness study exited with {rc}" + (" (the page was still written; see the check report)" if prog.get("page_url") else "")
        job.data.update(finished=time.time(), returncode=rc, workdir=prog.get("workdir"), page_url=prog.get("page_url") or self._page_url_from_workdir(prog.get("workdir")))
        self._save(job)
        print(f"[serve] {job.data['status']} {job.id} rc={rc} page={job.data['page_url']}", flush=True)

    def _page_url_from_workdir(self, workdir: str | None) -> str | None:
        if not workdir or not (Path(workdir) / "page.json").exists():
            return None
        from .render import output_paths
        try:
            _, html = output_paths(json.loads((Path(workdir) / "page.json").read_text(encoding="utf-8")), self.out)
        except (KeyError, ValueError):
            return None
        return page_url_for(html, self.out) if html.exists() else None

    def shutdown(self) -> None:
        self.stopping = True
        self.wake.set()
        with self.lock:
            running = [j for j in self.jobs.values() if j.proc and j.proc.poll() is None]
        for j in running:
            _kill(j.proc)
            j.data.update(status="failed", error="the server stopped", finished=time.time())
            self._save(j)


def _kill(proc: subprocess.Popen) -> None:
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            proc.kill()


def _sh(a: str) -> str:
    return a if re.fullmatch(r"[\w./@:+=,-]+", a) else "'" + a.replace("'", "'\\''") + "'"


# --------------------------------------------------------------------------- uploads
class Uploads:
    def __init__(self, uploads_dir: Path):
        self.dir = Path(uploads_dir)
        self.dir.mkdir(parents=True, exist_ok=True)

    def save(self, name: str, reader, length: int) -> dict:
        if length <= 0:
            raise ValueError("empty upload")
        if length > MAX_UPLOAD:
            raise ValueError(f"file is larger than {MAX_UPLOAD // (1024 * 1024)} MB")
        uid = uuid.uuid4().hex[:12]
        path = self.dir / f"{uid}.pdf"
        remaining, head = length, b""
        with path.open("wb") as fh:
            while remaining > 0:
                chunk = reader.read(min(1 << 20, remaining))
                if not chunk:
                    break
                if not head:
                    head = chunk[:8]
                fh.write(chunk)
                remaining -= len(chunk)
        if remaining or not head.startswith(b"%PDF"):
            path.unlink(missing_ok=True)
            raise ValueError("that does not look like a PDF" if not head.startswith(b"%PDF") else "upload was cut short")
        try:
            info = describe_pdf(path)
        except Exception as e:  # noqa: BLE001 — a damaged PDF should answer with a message, not a traceback
            path.unlink(missing_ok=True)
            raise ValueError(f"could not open the PDF: {e}") from e
        rec = {"upload": uid, "name": Path(name or "document.pdf").name, "safe_name": safe_pdf_name(name), "size": length,
               "suggested_type": suggest_type(info), **info}
        (self.dir / f"{uid}.json").write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
        return rec

    def get(self, uid: str) -> dict | None:
        if not re.fullmatch(r"[0-9a-f]{12}", uid or ""):
            return None
        meta = self.dir / f"{uid}.json"
        if not meta.exists():
            return None
        return json.loads(meta.read_text(encoding="utf-8"))

    def place(self, uid: str, kind: str, root: Path = Path(".")) -> Path:
        """Copy an upload to paper/ or book/ (the folders the CLI front doors use). Same name, different bytes -> a suffix."""
        rec = self.get(uid)
        if not rec:
            raise ValueError("unknown upload — choose the file again")
        src = self.dir / f"{uid}.pdf"
        folder = Path(root) / kind
        folder.mkdir(parents=True, exist_ok=True)
        base = Path(rec["safe_name"])
        dst = folder / base.name
        n = 2
        while dst.exists() and not _same_file(src, dst):
            dst = folder / f"{base.stem}-{n}.pdf"
            n += 1
        if not dst.exists():
            shutil.copy2(src, dst)
        return dst


def _same_file(a: Path, b: Path) -> bool:
    if a.stat().st_size != b.stat().st_size:
        return False
    import hashlib
    h = []
    for p in (a, b):
        m = hashlib.sha256()
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                m.update(chunk)
        h.append(m.hexdigest())
    return h[0] == h[1]


# --------------------------------------------------------------------------- http
def make_handler(store: JobStore, uploads: Uploads, out: Path, profiles: list[str], adapter: str, root: Path = Path(".")):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(out), **kw)

        def end_headers(self):
            self.send_header("Cache-Control", "no-cache")
            super().end_headers()

        def log_message(self, fmt, *args):            # static hits are noise; jobs print their own lines
            if self.path.startswith("/api/jobs") and self.command == "POST":
                super().log_message(fmt, *args)

        # ---- routing
        def do_GET(self):
            if self.path.startswith("/api/"):
                return self._api()
            return super().do_GET()

        def do_POST(self):
            if self.path.startswith("/api/"):
                return self._api()
            return self._json({"error": "not found"}, 404)

        def _api(self):
            u = urlsplit(self.path)
            q = {k: v[-1] for k, v in parse_qs(u.query).items()}
            parts = [p for p in u.path.split("/") if p][1:]      # after "api"
            try:
                if self.command == "GET" and parts == ["health"]:
                    return self._json({"ok": True, "adapter": adapter, "profiles": profiles, "catalog": prefs.for_form(),
                                       "depths": list(prefs.DEPTHS), "running": sum(1 for j in store.list() if j["status"] == "running")})
                if self.command == "POST" and parts == ["upload"]:
                    length = int(self.headers.get("Content-Length") or 0)
                    return self._json(uploads.save(q.get("name", "document.pdf"), self.rfile, length), 201)
                if self.command == "GET" and parts == ["jobs"]:
                    return self._json({"jobs": store.list()})
                if self.command == "POST" and parts == ["jobs"]:
                    body = self._body()
                    opts = validate_options(body, profiles)
                    rec = uploads.get(str(body.get("upload") or ""))
                    if not rec:
                        raise ValueError("no file uploaded yet")
                    pdf = uploads.place(rec["upload"], opts["type"], root)
                    job = store.submit(pdf, rec["name"], opts)
                    return self._json(store.view(job), 201)
                if len(parts) >= 2 and parts[0] == "jobs":
                    job = store.get(parts[1])
                    if not job:
                        return self._json({"error": "no such job"}, 404)
                    if self.command == "GET" and len(parts) == 2:
                        return self._json(store.view(job, tail=int(q.get("tail") or 80)))
                    if self.command == "POST" and parts[2:] == ["cancel"]:
                        return self._json({"cancelled": store.cancel(job), **store.view(job, tail=0)})
                return self._json({"error": "not found"}, 404)
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            except Exception as e:  # noqa: BLE001 — the panel shows the message; the traceback goes to the terminal
                import traceback
                traceback.print_exc()
                return self._json({"error": f"{type(e).__name__}: {e}"}, 500)

        # ---- helpers
        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            try:
                data = json.loads(raw or b"{}")
            except ValueError as e:
                raise ValueError(f"bad JSON: {e}") from e
            if not isinstance(data, dict):
                raise ValueError("expected a JSON object")
            return data

        def _json(self, obj, status: int = 200):
            payload = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

    return Handler


def build(host: str, port: int, out: Path, work: Path, argv_prefix: list[str] | None = None, root: Path = Path(".")) -> tuple[ThreadingHTTPServer, JobStore]:
    """Everything `serve` needs, unstarted — the tests bind port 0 and drive it from a thread."""
    from . import config as cfgmod
    from .render import build_site
    build_site(out)
    cfg = cfgmod.load()
    store = JobStore(Path(work) / "jobs", Path(out), Path(work), argv_prefix)
    uploads = Uploads(Path(work) / "uploads")
    handler = make_handler(store, uploads, Path(out), sorted(cfg.profiles), cfg.adapter, root)
    httpd = ThreadingHTTPServer((host, port), handler)
    httpd.daemon_threads = True
    return httpd, store


def serve(host: str = "127.0.0.1", port: int = 8765, out: Path = Path("output"), work: Path = Path("work"), open_browser: bool = True) -> int:
    try:
        httpd, store = build(host, port, out, work)
    except OSError as e:
        print(f"[serve] cannot listen on {host}:{port}: {e}   (try --port)", file=sys.stderr)
        return 1
    url = f"http://{host}:{httpd.server_address[1]}/"
    print(f"[serve] {Path(out)}/ at {url} — upload panel on the home page; jobs log to {Path(work) / 'jobs'}/; Ctrl-C stops", flush=True)
    if open_browser:
        threading.Timer(0.6, webbrowser.open, [url]).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[serve] stopping", flush=True)
    finally:
        store.shutdown()
        httpd.server_close()
    return 0
