"""Tools for the no-harness (`api`) adapter — and the reference definition of what each abstract capability means.

read  -> read_file (text with line numbers, a PNG/JPEG as an image block, PDF pages via PyMuPDF), glob
grep  -> grep            shell -> bash (prefix allowlist)        write -> write_file, edit_file
web / fetch -> web_fetch (search itself is a server-side tool the adapter adds when configured)

File tools are confined to the working directory. Output is capped so a runaway `cat` cannot flood the context.
"""
from __future__ import annotations

import base64
import fnmatch
import re
import subprocess
import urllib.request
from pathlib import Path

MAX_CHARS = 30000
DEFAULT_SHELL_ALLOW = ["uv run", "MPLBACKEND=Agg uv run", "python3", "python", "ls", "cat", "mkdir", "head", "tail", "wc"]

DEFINITIONS: dict[str, dict] = {
    "read_file": {"description": "Read a file. Text files come back with line numbers (use offset/limit for a slice); PNG/JPEG come back as an image; "
                                 "for a PDF pass pages like \"3-5\" to get the text of those pages.",
                  "input_schema": {"type": "object", "properties": {"path": {"type": "string"}, "offset": {"type": "integer", "description": "1-based first line"},
                                                                     "limit": {"type": "integer"}, "pages": {"type": "string", "description": "PDF only, e.g. \"3-5\" or \"7\""}},
                                   "required": ["path"]}},
    "glob": {"description": "List files matching a glob pattern (e.g. work/paper/x/parts/concept-*.json), relative to the working directory.",
             "input_schema": {"type": "object", "properties": {"pattern": {"type": "string"}}, "required": ["pattern"]}},
    "grep": {"description": "Search file contents with a regular expression. Returns file:line: text, at most max_results lines.",
             "input_schema": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string", "description": "file or directory (default: working directory)"},
                                                                "glob": {"type": "string", "description": "only files matching, e.g. *.md"}, "max_results": {"type": "integer"}},
                              "required": ["pattern"]}},
    "bash": {"description": "Run a shell command in the working directory (e.g. `uv run python -c \"...\"`, `uv run harness check <workdir>`). Returns stdout+stderr.",
             "input_schema": {"type": "object", "properties": {"command": {"type": "string"}, "timeout_s": {"type": "integer"}}, "required": ["command"]}},
    "write_file": {"description": "Create or overwrite a file (directories are created).",
                   "input_schema": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}},
    "edit_file": {"description": "Replace one exact occurrence of old_string with new_string in a file.",
                  "input_schema": {"type": "object", "properties": {"path": {"type": "string"}, "old_string": {"type": "string"}, "new_string": {"type": "string"}},
                                   "required": ["path", "old_string", "new_string"]}},
    "web_fetch": {"description": "Fetch a URL and return its text (HTML tags stripped, capped).",
                  "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
}
CAP_TOOLS = {"read": ["read_file", "glob"], "grep": ["grep"], "shell": ["bash"], "write": ["write_file", "edit_file"],
             "web": ["web_fetch"], "fetch": ["web_fetch"]}


def definitions(capabilities) -> list[dict]:
    names = []
    for c in ("read", "grep", "shell", "write", "web", "fetch"):
        if c in capabilities:
            names += [n for n in CAP_TOOLS[c] if n not in names]
    return [{"name": n, **DEFINITIONS[n]} for n in names]


def execute(name: str, args: dict, *, cwd: Path, options: dict | None = None):
    """Returns a string, or a list of content blocks (for images). Never raises: errors come back as text."""
    options = options or {}
    try:
        fn = {"read_file": _read, "glob": _glob, "grep": _grep, "bash": _bash, "write_file": _write, "edit_file": _edit, "web_fetch": _fetch}[name]
    except KeyError:
        return f"error: unknown tool {name}"
    try:
        return fn(args, Path(cwd).resolve(), options)
    except Exception as e:  # noqa: BLE001
        return f"error: {type(e).__name__}: {e}"


# --------------------------------------------------------------------------- implementations
def _inside(cwd: Path, rel: str) -> Path:
    p = (cwd / rel).resolve() if not Path(rel).is_absolute() else Path(rel).resolve()
    if cwd not in p.parents and p != cwd:
        raise PermissionError(f"{rel} is outside the working directory")
    return p


def _cap(s: str) -> str:
    return s if len(s) <= MAX_CHARS else s[:MAX_CHARS] + f"\n... [truncated, {len(s) - MAX_CHARS} more chars]"


def _read(a, cwd, _o):
    p = _inside(cwd, a["path"])
    if not p.exists():
        return f"error: {a['path']} does not exist"
    suf = p.suffix.lower()
    if suf in (".png", ".jpg", ".jpeg"):
        media = "image/png" if suf == ".png" else "image/jpeg"
        return [{"type": "image", "source": {"type": "base64", "media_type": media, "data": base64.b64encode(p.read_bytes()).decode()}}]
    if suf == ".pdf":
        if not a.get("pages"):
            return "error: pass pages (e.g. \"3-5\") to read a PDF"
        import fitz  # PyMuPDF
        lo, _, hi = str(a["pages"]).partition("-")
        lo, hi = int(lo), int(hi or lo)
        out = []
        with fitz.open(p) as doc:
            for n in range(lo, min(hi, doc.page_count) + 1):
                out.append(f"[[page {n}]]\n" + doc[n - 1].get_text())
        return _cap("\n".join(out))
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    start = max(int(a.get("offset", 1)), 1)
    end = start - 1 + int(a["limit"]) if a.get("limit") else len(lines)
    return _cap("\n".join(f"{i}\t{ln}" for i, ln in enumerate(lines[start - 1:end], start)))


def _glob(a, cwd, _o):
    hits = sorted(str(p.relative_to(cwd)) for p in cwd.glob(a["pattern"]) if p.is_file())
    return "\n".join(hits[:500]) or "(no matches)"


def _grep(a, cwd, _o):
    rx = re.compile(a["pattern"])
    root = _inside(cwd, a.get("path") or ".")
    files = [root] if root.is_file() else [p for p in root.rglob("*") if p.is_file() and ".venv" not in p.parts and "node_modules" not in p.parts]
    if a.get("glob"):
        files = [p for p in files if fnmatch.fnmatch(p.name, a["glob"])]
    limit, out = int(a.get("max_results", 200)), []
    for p in files:
        try:
            for i, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if rx.search(ln):
                    out.append(f"{p.relative_to(cwd)}:{i}: {ln.strip()[:300]}")
                    if len(out) >= limit:
                        return _cap("\n".join(out))
        except OSError:
            continue
    return _cap("\n".join(out)) or "(no matches)"


def _bash(a, cwd, o):
    cmd = a["command"].strip()
    allow = list(o.get("shell_allow", DEFAULT_SHELL_ALLOW))
    if not any(cmd.startswith(pfx) for pfx in allow):
        return f"denied: only commands starting with one of {allow} are allowed (learner.toml shell_allow)"
    try:
        p = subprocess.run(cmd, shell=True, cwd=str(cwd), capture_output=True, text=True, timeout=int(a.get("timeout_s", 600)))
    except subprocess.TimeoutExpired:
        return "error: command timed out"
    return _cap((p.stdout or "") + (("\n[stderr]\n" + p.stderr) if p.stderr else "") + (f"\n[exit {p.returncode}]" if p.returncode else ""))


def _write(a, cwd, _o):
    p = _inside(cwd, a["path"])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(a["content"], encoding="utf-8")
    return f"wrote {len(a['content'])} chars to {a['path']}"


def _edit(a, cwd, _o):
    p = _inside(cwd, a["path"])
    t = p.read_text(encoding="utf-8")
    n = t.count(a["old_string"])
    if n != 1:
        return f"error: old_string occurs {n} times (must be exactly 1)"
    p.write_text(t.replace(a["old_string"], a["new_string"]), encoding="utf-8")
    return "edited"


def _fetch(a, _cwd, _o):
    req = urllib.request.Request(a["url"], headers={"User-Agent": "learner-harness/0.1"})
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read(2_000_000).decode("utf-8", errors="replace")
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", raw, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return _cap(re.sub(r"\s+\n", "\n", re.sub(r"[ \t]+", " ", text)).strip())
