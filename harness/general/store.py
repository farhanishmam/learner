"""Learner General's sessions on disk: data/general/sessions/<id>/session.json, one folder per session.

They live under data/, not work/: work/ is a cache that can be rebuilt from the input documents and is safe to delete, a
conversation cannot be rebuilt. data/ is gitignored too (the sessions are personal) — back it up like any other folder.
Sessions saved before this moved are carried over from work/general/ by `migrate`, which `harness general` runs at start.

The file holds the *source* form (`md`, never rendered HTML — view.render_session renders on every GET), so a change to
the renderer re-renders every old session. Writes are atomic (tmp file + os.replace) and every read-modify-write runs
under the session's own lock, so the HTTP thread and the tutor's background thread never interleave a save. The tutor's
call journal sits next to it (`<id>/run/journal.jsonl`, written by harness.runtime). Deleting moves the folder to
data/general/trash/<id>-<unix seconds>/ (an `x` appended per collision) — nothing is ever removed for good from here, and
`restore` moves the latest trashed copy of an id back. `pinned` and a learner-chosen `title` (`renamed`) live in session.json.

Ids are `<slug of the topic>-<6 hex>` and every path that reaches the store goes through `check_id` (a strict regex,
no dots, no slashes), so a URL can never name a folder outside sessions/.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

ID_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?-[0-9a-f]{6}")
TITLE_MAX = 80
STOPPED = "The server stopped during this turn — send it again."
DELETED = "This turn was stopped when the session was deleted — send it again."


def slug(text: str, n: int = 32, fallback: str = "topic") -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")[:n].strip("-")
    return s or fallback


def check_id(sid: str) -> str:
    """The id itself, or ValueError — the only gate between a URL and the file system."""
    if not isinstance(sid, str) or not ID_RE.fullmatch(sid):
        raise ValueError("bad session id")
    return sid


def check_title(title) -> str:
    """A learner-chosen title: one line, 1-80 characters after trimming, or ValueError (the API's 400)."""
    if not isinstance(title, str):
        raise ValueError("the title must be a string")
    if re.search(r"[\x00-\x1f\x7f\u2028\u2029]", title):
        raise ValueError("the title must be one line")
    t = title.strip()
    if not t:
        raise ValueError("the title cannot be empty")
    if len(t) > TITLE_MAX:
        raise ValueError(f"the title is longer than {TITLE_MAX} characters")
    return t


def new_session(sid: str, topic: str, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    return {"id": sid, "topic": topic, "title": topic, "created": now, "updated": now, "version": 0, "stage": "interview",
            "profile": None, "plan": {"chunks": []}, "map": {"nodes": [], "edges": []}, "recall": [], "glossary": [],
            "messages": [], "pending": None, "error": None, "usage": {"turns": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0}}


def migrate(old: Path | str, new: Path | str) -> list[str]:
    """Move every session folder (and trashed copy) from `old` (work/general, where sessions lived before data/) into `new`.
    A name that already exists under `new` stays where it is, so a run never overwrites a session. Returns what moved."""
    old, new = Path(old), Path(new)
    if not old.is_dir() or (new.exists() and old.resolve() == new.resolve()):
        return []
    moved = []
    for sub in ("sessions", "trash"):
        src, dst = old / sub, new / sub
        for d in sorted(src.iterdir()) if src.is_dir() else []:
            if d.is_dir() and not (dst / d.name).exists():
                dst.mkdir(parents=True, exist_ok=True)
                shutil.move(str(d), str(dst / d.name))
                moved.append(f"{sub}/{d.name}")
    for d in (old / "sessions", old / "trash", old):                  # leave no empty shell behind (anything else stays)
        try:
            d.rmdir()
        except OSError:
            pass
    return moved


def _writing(s: dict) -> bool:
    """A prefetch (the next chunk written ahead, tutor.py) whose call was still running when this copy was saved."""
    return (s.get("prefetch") or {}).get("status") == "running"


def progress(s: dict) -> tuple[int, int]:
    chunks = (s.get("plan") or {}).get("chunks") or []
    return sum(1 for c in chunks if c.get("status") == "done"), len(chunks)


class Store:
    def __init__(self, root: Path | str):
        self.root = Path(root)                         # data/general
        self.sessions = self.root / "sessions"
        self.trash = self.root / "trash"
        self.sessions.mkdir(parents=True, exist_ok=True)
        self._locks: dict[str, threading.RLock] = {}
        self._guard = threading.Lock()

    # ---- paths / locks
    def dir(self, sid: str) -> Path:
        return self.sessions / check_id(sid)

    def lock(self, sid: str) -> threading.RLock:
        check_id(sid)
        with self._guard:
            return self._locks.setdefault(sid, threading.RLock())

    def new_id(self, topic: str) -> str:
        while True:
            sid = f"{slug(topic)}-{secrets.token_hex(3)}"
            if not (self.sessions / sid).exists():
                return sid

    # ---- read / write
    def load(self, sid: str) -> dict | None:
        p = self.dir(sid) / "session.json"
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def save(self, s: dict, *, touch: bool = True) -> dict:
        """Atomic write; bumps `version` (and `updated`, unless touch=False)."""
        d = self.dir(s["id"])
        with self.lock(s["id"]):
            d.mkdir(parents=True, exist_ok=True)
            s["version"] = int(s.get("version") or 0) + 1
            if touch:
                s["updated"] = time.time()
            tmp = d / f".session.{os.getpid()}.{threading.get_ident()}.tmp"
            tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, d / "session.json")
        return s

    def list(self) -> list[dict]:
        """Every session, newest first — what the sessions rail shows."""
        out = []
        for d in self.sessions.iterdir() if self.sessions.is_dir() else []:
            if not d.is_dir() or not ID_RE.fullmatch(d.name):
                continue
            s = self.load(d.name)
            if not s:
                continue
            done, total = progress(s)
            out.append({"id": s["id"], "title": s.get("title") or s.get("topic") or s["id"], "stage": s.get("stage") or "interview",
                        "done": done, "total": total, "updated": s.get("updated") or 0, "pinned": bool(s.get("pinned"))})
        return sorted(out, key=lambda x: -float(x["updated"] or 0))

    def exists(self, sid: str) -> bool:
        return (self.dir(sid) / "session.json").is_file()

    def delete(self, sid: str) -> bool:
        d = self.dir(sid)
        with self.lock(sid):
            if not d.is_dir():
                return False
            self.trash.mkdir(parents=True, exist_ok=True)
            dest = self.trash / f"{sid}-{int(time.time())}"
            while dest.exists():
                dest = dest.with_name(dest.name + "x")
            shutil.move(str(d), str(dest))
        return True

    def trashed(self, sid: str) -> list[Path]:
        """Every trashed copy of `sid` (folders <id>-<unix seconds>[x…] holding a session.json), oldest first."""
        check_id(sid)
        pat = re.compile(re.escape(sid) + r"-(\d+)(x*)")
        found = []
        for d in self.trash.iterdir() if self.trash.is_dir() else []:
            m = pat.fullmatch(d.name)
            if m and d.is_dir() and (d / "session.json").is_file():
                found.append(((int(m.group(1)), len(m.group(2))), d))
        return [d for _, d in sorted(found)]

    def restore(self, sid: str) -> bool:
        """Move the latest trashed copy of `sid` back. False when there is none; FileExistsError when a live session has the id.
        A folder with no session.json under the id (a late journal write after the delete) is swept first, not a conflict;
        a copy that went to the trash mid-turn comes back with that turn marked stopped, never still `pending`."""
        with self.lock(sid):
            self.sweep(sid)
            if self.dir(sid).exists():
                raise FileExistsError("a session with this id exists already")
            copies = self.trashed(sid)
            if not copies:
                return False
            shutil.move(str(copies[-1]), str(self.dir(sid)))
            s = self.load(sid)
            if s and (s.get("pending") or _writing(s)):
                if s.get("pending"):
                    s["pending"], s["error"] = None, {"message": DELETED}
                if _writing(s):
                    s["prefetch"] = None                   # its call died with the delete; a finished one comes back usable
                self.save(s, touch=False)
        return True

    def sweep(self, sid: str) -> None:
        """A folder with no session.json (a turn that was still writing its journal when the session was deleted) goes to
        the trash too, so a delete never leaves a ghost behind."""
        with self.lock(sid):
            if self.dir(sid).is_dir() and not self.exists(sid):
                self.delete(sid)

    def recover(self) -> int:
        """At startup: a turn that was pending when the last server died will never finish — say so instead of spinning.
        A chunk that was being written ahead is dropped (no thread will finish it); one written already stays usable."""
        n = 0
        for x in self.list():
            with self.lock(x["id"]):
                s = self.load(x["id"])
                if s and (s.get("pending") or _writing(s)):
                    if s.get("pending"):
                        s["pending"], s["error"] = None, {"message": STOPPED}
                        n += 1
                    if _writing(s):
                        s["prefetch"] = None
                    self.save(s, touch=False)
        return n
