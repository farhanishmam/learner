"""Learner Projects' board on disk: data/projects/board.json — one file, every mutation validated, atomic, backed up.

Kept data, not cache (like data/general/): nothing here can be regenerated and no cleanup deletes it. The shape is in
DESIGN.md §2. A missing file is an empty board; a corrupt one is renamed to board.corrupt-<unix>.json (never overwritten) and
the app starts empty; a read that merely *failed* (too many open files, permissions, I/O) is not corruption: it raises, the
request answers 500 and nothing is moved or written. `rev` never goes backwards across such a reset (an open tab ignores an
older rev). A second process on the same directory waits on `.lock` (flock) instead of overwriting its writes. Every
operation holds one process lock, reads the file, changes it, and writes it back atomically (tmp file + fsync +
os.replace); before the first save of each calendar day the current file is copied to
backups/board-YYYY-MM-DD.json (the newest 30 are kept). `rev` counts mutations so a client can notice a change. Deleted
tasks and projects go to a trash (capped at 50) that `restore` brings back from.

Validation raises ValueError with a sentence the UI can show (the API's 400); NotFound and Conflict become 404 and 409. Ids
(`p-` project, `t-` task, `s-` event, `x-` trash, then 8 hex) are matched by strict regexes before any lookup. Every public
method returns the *public* board (no trash, plus `trash_count`); the ones that create or delete return `(board, id)`.

Version 2 (events and a team per project) replaced version 1 (one deadline + stages). A version-1 file, and version-1
projects inside the trash, are migrated on read, deterministically (DESIGN.md §2 "Version 1"); the first save writes version 2
after copying the old file once to backups/board-v1.json (not a daily backup: never rotated).
"""
from __future__ import annotations

import copy
import contextlib
import functools
import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import threading
import time
import unicodedata
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, available_timezones

try:                                                   # no flock on Windows: the in-process lock still holds
    import fcntl
except ImportError:                                    # pragma: no cover
    fcntl = None

VERSION = 2
MAX_PROJECTS, MAX_TASKS, MAX_PEOPLE, MAX_LINKS, MAX_EVENTS, MAX_TEAM = 100, 500, 50, 12, 16, 20
MAX_TRASH, KEEP_BACKUPS = 50, 30
NAME_MAX, VENUE_MAX, LABEL_MAX, LINK_LABEL_MAX, EVENT_MAX = 120, 60, 60, 40, 60
EVENT_KINDS = ("deadline", "wait")
LEGACY_FIELDS = ("deadline", "stages")                  # the version-1 fields: a client still sending them is a stale page
LEGACY_MESSAGE = "This page is older than the server: reload it."
V1_BACKUP = "board-v1.json"
TEXT_MAX, NOTE_MAX, PERSON_MAX, URL_MAX = 500, 2000, 40, 2000

PREFIX = {"project": "p", "task": "t", "stage": "s", "event": "s", "trash": "x"}      # "stage" = the old name of "event"
ID_RE = {k: re.compile(rf"{p}-[0-9a-f]{{8}}") for k, p in PREFIX.items()}
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")                                      # ASCII digits only: \d would take Arabic-Indic ones
TIME_RE = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
IANA_RE = re.compile(r"[A-Za-z][A-Za-z0-9_+\-]*(?:/[A-Za-z0-9_+\-]+){0,2}")
HOST_RE = re.compile(r"[\w.\-]+")
# control characters (C0, DEL, C1 incl. NEL), LS, PS, lone surrogates (cannot be written as UTF-8) and the bidi embeddings /
# overrides / isolates (a name that reads backwards); a note may still hold \n, \r and \t
_BIDI, _SURROGATE = "\u202a-\u202e\u2066-\u2069", "\ud800-\udfff"
LINE_BAD = re.compile(rf"[\x00-\x1f\x7f-\x9f\u2028\u2029{_BIDI}{_SURROGATE}]")
NOTE_BAD = re.compile(rf"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u2028\u2029{_BIDI}{_SURROGATE}]")
URL_BAD = re.compile(rf"[\s\x00-\x1f\x7f-\x9f\u2028\u2029\\{_SURROGATE}]")
BACKUP_RE = re.compile(r"board-\d{4}-\d{2}-\d{2}\.json")
TZ_WORDS = {"aoe": "AoE", "utc": "UTC", "local": "local"}

# host (or any subdomain of it) -> the label a link without one gets
HOST_LABELS = (("overleaf.com", "Overleaf"), ("github.com", "GitHub"), ("arxiv.org", "arXiv"), ("openreview.net", "OpenReview"),
               ("docs.google.com", "Google Docs"), ("drive.google.com", "Drive"), ("wandb.ai", "W&B"),
               ("notion.so", "Notion"), ("notion.site", "Notion"), ("slack.com", "Slack"), ("gitlab.com", "GitLab"))


class NotFound(LookupError):
    pass


class Conflict(Exception):
    pass


# ================================================================== validation (module level: the tests call these too)
def valid_id(kind: str, value) -> bool:
    return isinstance(value, str) and bool(ID_RE[kind].fullmatch(value))


def is_blank(text: str) -> bool:
    """Nothing a reader can see: empty, whitespace, or only format characters (zero-width space, joiners, BOM...)."""
    return not any(not c.isspace() and unicodedata.category(c) != "Cf" for c in text)


def clean_text(value, what: str, *, maximum: int, required: bool = False, multiline: bool = False) -> str:
    """A trimmed string of at most `maximum` characters; one line unless `multiline`. None counts as empty."""
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"{what} must be text")
    if (NOTE_BAD if multiline else LINE_BAD).search(value):
        raise ValueError(f"{what} must be one line of plain text" if not multiline else f"{what} has characters that cannot be stored")
    t = value.replace("\r\n", "\n").replace("\r", "\n").strip() if multiline else value.strip()
    if required and is_blank(t):
        raise ValueError(f"{what} cannot be empty")
    if len(t) > maximum:
        raise ValueError(f"{what} is longer than {maximum} characters")
    return t


def clean_date(value, what: str = "the date") -> str:
    """YYYY-MM-DD, a real calendar day (not 2026-02-30)."""
    if not isinstance(value, str) or not DATE_RE.fullmatch(value.strip()):
        raise ValueError(f"{what} must be a date written YYYY-MM-DD")
    v = value.strip()
    try:
        d = date.fromisoformat(v)
    except ValueError:
        raise ValueError(f"{what} is not a real date: {v}") from None
    if not 1970 <= d.year <= 2200:
        raise ValueError(f"{what} must be between the years 1970 and 2200")
    return v


def clean_time(value) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("the time must be written HH:MM")
    v = value.strip()
    if v and not TIME_RE.fullmatch(v):
        raise ValueError("the time must be written HH:MM (24 hours) or left empty")
    return v


@functools.lru_cache(maxsize=1)
def _zones() -> dict[str, str]:
    """lower-case -> canonical IANA key, from the zones this machine really has (macOS' file system is case-insensitive, so
    ZoneInfo('america/los_angeles') works there and nowhere else; 'Factory' is a placeholder, not a place)."""
    return {z.lower(): z for z in available_timezones() if z != "Factory"}


def clean_tz(value) -> str:
    """AoE | UTC | local | an IANA zone name, stored in its canonical case. The name is checked against a strict pattern and
    then against the zone list before zoneinfo ever sees it (zoneinfo would otherwise try to open a path built from it)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return "AoE"
    if not isinstance(value, str):
        raise ValueError("the time zone must be text")
    v = value.strip()
    if v.lower() in TZ_WORDS:
        return TZ_WORDS[v.lower()]
    if len(v) > 40 or not IANA_RE.fullmatch(v) or ".." in v:
        raise ValueError(f"unknown time zone: {v[:40]}")
    zones = _zones()
    canon = zones.get(v.lower())
    if canon is None and not zones:                      # a machine whose zone list cannot be read: fall back to asking zoneinfo
        canon = v
    try:
        if canon is None:
            raise KeyError(v)
        ZoneInfo(canon)
    except Exception:  # noqa: BLE001 — missing, a directory, a bad key: all just "unknown"
        raise ValueError(f"unknown time zone: {v}") from None
    return canon


def clean_url(value) -> str:
    """An absolute http(s) URL with a host, no credentials, no whitespace, at most 2000 characters."""
    if not isinstance(value, str):
        raise ValueError("a link needs a web address")
    v = value.strip()
    if not v:
        raise ValueError("a link needs a web address")
    if len(v) > URL_MAX:
        raise ValueError(f"a link is longer than {URL_MAX} characters")
    if URL_BAD.search(v):
        raise ValueError("a link cannot contain spaces or control characters")
    try:
        parts = urlsplit(v)
        parts.port                                      # raises ValueError for a port that is not 0-65535
        host = parts.hostname
    except ValueError:
        raise ValueError("that is not a valid web address") from None
    if parts.scheme.lower() not in ("http", "https"):
        raise ValueError("a link must start with http:// or https://")
    if not host or not parts.netloc:
        raise ValueError("a link needs a host name, like https://github.com/me/repo")
    if "@" in parts.netloc:
        raise ValueError("a link cannot carry a user name or password")
    if not HOST_RE.fullmatch(host) and not re.fullmatch(r"[0-9a-fA-F:.]+", host):
        raise ValueError("that is not a valid host name")
    return v


def host_label(url: str) -> str:
    """'Overleaf' for an overleaf.com link, 'GitHub' for github.com, … else the bare host without www."""
    host = (urlsplit(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    for dom, label in HOST_LABELS:
        if host == dom or host.endswith("." + dom):
            return label
    return host[:LINK_LABEL_MAX]


def clean_links(value) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("links must be a list")
    if len(value) > MAX_LINKS:
        raise ValueError(f"a project can have at most {MAX_LINKS} links")
    out = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("each link needs a url and a label")
        url = clean_url(item.get("url"))
        label = clean_text(item.get("label"), "a link label", maximum=LINK_LABEL_MAX) or host_label(url)
        out.append({"label": label, "url": url})
    return out


def clean_events(value, taken: set[str]) -> list[dict]:
    """A project's dated events, sorted by (date, time) with an all-day one after the timed ones of its day (stable for ties).
    `kind` defaults to "deadline" and nothing but "deadline" / "wait" is accepted; the label is required; an event without a
    valid, unused id gets one from the server (`taken` = every id that is not this project's own)."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("dates must be a list")
    if len(value) > MAX_EVENTS:
        raise ValueError(f"a project can have at most {MAX_EVENTS} dates")
    out, seen = [], set()
    for item in value:
        if not isinstance(item, dict):
            raise ValueError("each date needs a label and a date")
        eid = item.get("id")
        if not valid_id("event", eid) or eid in seen or eid in taken:
            eid = new_id("event", taken | seen)
        seen.add(eid)
        kind = item.get("kind")
        if kind is None:
            kind = "deadline"
        if kind not in EVENT_KINDS:
            raise ValueError('a date is either a "deadline" or a "wait"')
        out.append({"id": eid, "kind": kind, "label": clean_text(item.get("label"), "a date's label", maximum=EVENT_MAX, required=True),
                    "date": clean_date(item.get("date"), "a date"), "time": clean_time(item.get("time")), "tz": clean_tz(item.get("tz"))})
    out.sort(key=_event_key)
    return out


def _event_key(e: dict) -> tuple[str, str]:
    return (e["date"], e.get("time") or "24:00")


def new_id(kind: str, taken) -> str:
    while True:
        i = f"{PREFIX[kind]}-{secrets.token_hex(4)}"
        if i not in taken:
            return i


def _index(value, what: str = "the position") -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{what} must be a whole number")
    return value


def _clamp(i: int, n: int) -> int:
    return max(0, min(i, n))


# ================================================================== the store
class Store:
    def __init__(self, root: Path | str, *, clock=None, log: bool = True):
        self.root = Path(root)                         # data/projects
        self.file = self.root / "board.json"
        self.backups = self.root / "backups"
        self.clock = clock or time.time
        self.log = log
        self._lock = threading.RLock()
        self._depth = 0                                # how many times this thread holds the file lock (the RLock re-enters)
        self._floor = 0                                # the highest rev a reset must not go below
        self.root.mkdir(parents=True, exist_ok=True)
        self._sweep()

    # ---- locking: one lock for the threads of this process, one flock for other processes on the same directory
    @contextlib.contextmanager
    def _exclusive(self):
        with self._lock:
            fd = None
            if self._depth == 0 and fcntl is not None:
                try:
                    fd = os.open(self.root / ".lock", os.O_RDWR | os.O_CREAT, 0o600)
                    fcntl.flock(fd, fcntl.LOCK_EX)
                except OSError as e:
                    self._warn(f"could not lock {self.root}: {e}; carrying on with the in-process lock only")
                    if fd is not None:
                        os.close(fd)
                    fd = None
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
                if fd is not None:
                    os.close(fd)                       # closing releases the flock

    def _sweep(self) -> None:
        """A crash between fsync and replace leaves board.json.tmp-<pid>-<tid> behind; remove those older than a minute (a
        newer one may be another process mid-write)."""
        try:
            for p in self.root.glob(f"{self.file.name}.tmp-*"):
                if time.time() - p.stat().st_mtime > 60:
                    p.unlink(missing_ok=True)
        except OSError:
            pass

    # ---- time
    def now(self) -> float:
        return float(self.clock())

    def today(self) -> str:
        return datetime.fromtimestamp(self.now()).date().isoformat()

    # ---- disk
    @staticmethod
    def empty(rev: int = 0) -> dict:
        return {"version": VERSION, "rev": rev, "me": "", "people": [], "projects": [], "trash": []}

    def _warn(self, msg: str) -> None:
        if self.log:
            print(f"[projects] {msg}", file=sys.stderr, flush=True)

    def _read(self) -> dict:
        """The board on disk. Only a file that is really not a board counts as corrupt (and is moved aside); a read that fails
        for any other reason (EMFILE, EACCES, EIO...) raises OSError, so the request fails and the healthy file stays put."""
        try:
            raw = self.file.read_text(encoding="utf-8")
        except FileNotFoundError:
            return self.empty(self._floor)
        except UnicodeDecodeError as e:
            return self._corrupt(f"{self.file.name} is not valid UTF-8 ({e})")
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError) as e:
            return self._corrupt(f"{self.file.name} is not valid JSON ({e})")
        if not self._shape_ok(data):
            return self._corrupt(f"{self.file.name} does not look like a board", data)
        board = {**self.empty(), **data}
        board["people"] = [n for n in board["people"] if isinstance(n, str) and not is_blank(n)] if isinstance(board["people"], list) else []
        board["trash"] = ([x for x in board["trash"] if isinstance(x, dict) and valid_id("trash", x.get("id"))
                           and isinstance(x.get("item"), dict) and x.get("kind") in ("task", "project")
                           and not (x["kind"] == "project" and self._unlisted(x["item"]))]
                          if isinstance(board["trash"], list) else [])
        if not isinstance(board["me"], str):
            board["me"] = ""
        if not isinstance(board["rev"], int) or isinstance(board["rev"], bool):
            board["rev"] = 0
        self._migrate(board)
        return board

    @staticmethod
    def _unlisted(item: dict) -> bool:
        """A trashed project whose `tasks` or `events` is not a list (only a hand-edit makes one): it could not be restored, so it
        is dropped like any other junk trash entry rather than failing every read. (A `stages` that is not a list is harmless:
        the migration ignores it.)"""
        return any(k in item and not isinstance(item[k], list) for k in ("tasks", "events"))

    @staticmethod
    def _shape_ok(data) -> bool:
        """Every field the app and the exporters index into has the right type (a hand-edited file may not)."""
        def text(v):
            return isinstance(v, str)

        def day(v):
            return isinstance(v, str) and bool(DATE_RE.fullmatch(v))

        def task(t):
            return (isinstance(t, dict) and valid_id("task", t.get("id")) and text(t.get("text"))
                    and all(text(t.get(k, "")) for k in ("assignee", "note")) and (t.get("due") is None or day(t["due"])))

        def stage(x):                                                  # version 1
            return isinstance(x, dict) and valid_id("stage", x.get("id")) and text(x.get("label")) and day(x.get("date"))

        def event(x):                                                  # version 2
            return (isinstance(x, dict) and valid_id("event", x.get("id")) and text(x.get("label")) and day(x.get("date"))
                    and x.get("kind", "deadline") in EVENT_KINDS and all(text(x.get(k, "")) for k in ("time", "tz")))

        def link(x):
            return isinstance(x, dict) and text(x.get("url")) and text(x.get("label", ""))

        def deadline(d):                                               # version 1
            return d is None or (isinstance(d, dict) and day(d.get("date")) and all(text(d.get(k, "")) for k in ("label", "time", "tz")))

        def dates(p):
            """`events` when the project has them (a project that also carries the old fields keeps `events` and drops the
            rest, so those are not looked at); else the version-1 deadline and stages."""
            if p.get("events") is not None:                           # `events: null` counts as absent
                return isinstance(p["events"], list) and all(event(x) for x in p["events"])
            return (isinstance(p.get("stages", []), list) and all(stage(x) for x in p.get("stages", []))
                    and deadline(p.get("deadline")))

        def project(p):
            return (isinstance(p, dict) and valid_id("project", p.get("id")) and text(p.get("name")) and text(p.get("venue", ""))
                    and isinstance(p.get("tasks"), list) and all(task(t) for t in p["tasks"])
                    and (p.get("team") is None or (isinstance(p["team"], list) and all(text(n) for n in p["team"])))
                    and isinstance(p.get("links", []), list) and all(link(x) for x in p.get("links", []))
                    and dates(p) and (p.get("start") is None or day(p["start"])))
        return isinstance(data, dict) and isinstance(data.get("projects"), list) and all(project(p) for p in data["projects"])

    # ---- version 1 -> 2, on read
    def _migrate(self, board: dict) -> None:
        """Turn every version-1 project (a `deadline` and `stages`) on the board, and inside the trash, into the version-2 shape,
        in memory and deterministically: the same file always gives the same ids, so a tab polling the board sees no churn before
        the first save writes version 2. The board then reads as version 2 whatever the file says."""
        taken = self._taken(board)
        for p in board["projects"]:
            self._migrate_project(p, taken)
        for x in board["trash"]:
            if x["kind"] == "project":
                self._migrate_project(x["item"], taken)
        board["version"] = VERSION

    @staticmethod
    def _migrate_project(p: dict, taken: set) -> None:
        """One project, in place. `taken` = every id on the board and in the trash (grown as ids are handed out)."""
        old_deadline, old_stages = p.pop("deadline", None), p.pop("stages", None)
        if not isinstance(p.get("team"), list):
            p["team"] = []
        p["team"] = [n for n in p["team"] if isinstance(n, str) and not is_blank(n)]
        if isinstance(p.get("events"), list):                          # already version 2 (or both shapes: events win)
            return
        deadline = old_deadline if isinstance(old_deadline, dict) and isinstance(old_deadline.get("date"), str) else None
        zone = (deadline.get("tz") if deadline else None) or "AoE"
        events = []
        if deadline:
            pid = p.get("id")
            eid = Store._free_id(pid, "deadline", taken)
            events.append({"id": eid, "kind": "deadline", "label": deadline.get("label") or "Deadline", "date": deadline["date"],
                           "time": deadline.get("time") or "", "tz": zone})
        for i, st in enumerate(old_stages if isinstance(old_stages, list) else []):
            if isinstance(st, dict) and isinstance(st.get("date"), str):
                sid = st.get("id") if valid_id("event", st.get("id")) else Store._free_id(p.get("id"), f"stage/{i}", taken)
                events.append({"id": sid, "kind": "deadline", "label": st.get("label") or "Date", "date": st["date"],
                               "time": "", "tz": zone})
        events.sort(key=_event_key)
        p["events"] = events

    @staticmethod
    def _free_id(pid, what: str, taken: set) -> str:
        """The id a migrated version-1 `deadline` gets (what = "deadline"): `s-` + the project id's 8 hex digits when that is free,
        else the first free `s-` + 8-hex window of sha256(project id + "/deadline"), then of the hash of that hash, and so on.
        (A stage with no usable id, which only a hand-edited trash entry can have, is numbered the same way: what = "stage/<i>".)"""
        def candidates():
            if what == "deadline" and valid_id("project", pid):
                yield "s-" + pid[2:]
            digest = hashlib.sha256(f"{pid}/{what}".encode("utf-8", "replace")).hexdigest()
            while True:
                for i in range(0, 64, 8):
                    yield "s-" + digest[i:i + 8]
                digest = hashlib.sha256(digest.encode()).hexdigest()
        for cand in candidates():
            if cand not in taken:
                taken.add(cand)
                return cand

    def _corrupt(self, why: str, data=None) -> dict:
        """Never overwrite what could not be read: move it aside and start from an empty board. The new board's rev starts
        where the old one stopped (or at the clock, when that is unknown), so an open tab never sees it go backwards."""
        rev = data.get("rev") if isinstance(data, dict) else None
        self._floor = max(self._floor, rev if isinstance(rev, int) and not isinstance(rev, bool) else int(self.now()))
        aside = self.file.with_name(f"board.corrupt-{int(self.now())}.json")
        n = 1
        while aside.exists():
            aside = self.file.with_name(f"board.corrupt-{int(self.now())}-{n}.json")
            n += 1
        try:
            os.replace(self.file, aside)
            self._warn(f"{why}; moved it to {aside.name} and started with an empty board")
        except OSError as e:
            self._warn(f"{why}; could not move it aside ({e}); starting with an empty board")
        return self.empty(self._floor)

    def _backup(self) -> None:
        """Before the first save of a calendar day: copy the file as it is now. Keeps the newest KEEP_BACKUPS."""
        if not self.file.exists():
            return
        dest = self.backups / f"board-{self.today()}.json"
        try:
            self.backups.mkdir(parents=True, exist_ok=True)
            for stale in self.backups.glob("board-*.json.tmp"):
                stale.unlink(missing_ok=True)
            if not dest.exists():
                part = dest.with_name(dest.name + ".tmp")           # copy, then rename: a crash never leaves a short "backup"
                shutil.copy2(self.file, part)
                os.replace(part, dest)
            old = sorted(p for p in self.backups.iterdir() if BACKUP_RE.fullmatch(p.name))
            for p in old[:-KEEP_BACKUPS]:
                p.unlink(missing_ok=True)
        except OSError as e:
            self._warn(f"could not write the daily backup: {e}")

    def _backup_v1(self) -> None:
        """The first save over a version-1 file (or one with no version): keep that file once as backups/board-v1.json, so the
        old shape can always be recovered. Not a daily backup (BACKUP_RE does not match it): never rotated, never overwritten.
        Unlike the daily copy this must not fail quietly: an error here stops the save, and the old file stays as it is."""
        try:
            on_disk = json.loads(self.file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (ValueError, RecursionError):                      # not a board the app could have read: _read moved it aside
            return
        if not isinstance(on_disk, dict):
            return
        version = on_disk.get("version")
        if not (version is None or (version == 1 and not isinstance(version, bool))):
            return
        dest = self.backups / V1_BACKUP
        if dest.exists():
            return
        self.backups.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".tmp")                 # copy, then rename: a crash never leaves a short "backup"
        shutil.copy2(self.file, part)
        os.replace(part, dest)
        self._warn(f"{self.file.name} is a version-1 board; copied it to backups/{V1_BACKUP} before saving version {VERSION}")

    def _write(self, board: dict) -> None:
        board["version"] = VERSION
        board["rev"] = int(board.get("rev", 0)) + 1
        self._backup_v1()
        self._backup()
        tmp = self.file.with_name(f"{self.file.name}.tmp-{os.getpid()}-{threading.get_ident()}")
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(board, f, ensure_ascii=False, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.file)
            self._sync_dir()
        finally:
            tmp.unlink(missing_ok=True)

    def _sync_dir(self) -> None:
        """fsync the directory so the rename itself survives a power cut (best effort: not every platform can open a directory)."""
        try:
            fd = os.open(self.root, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError:
            pass

    # ---- views
    @staticmethod
    def public(board: dict) -> dict:
        out = {k: copy.deepcopy(v) for k, v in board.items() if k != "trash"}
        out["trash_count"] = len(board.get("trash") or [])
        return out

    def board(self) -> dict:
        with self._lock:
            return self.public(self._read())

    def snapshot(self) -> dict:
        """The board as stored, minus the trash (what the JSON export and the other exports read)."""
        with self._lock:
            b = self._read()
        b.pop("trash", None)
        return b

    # ---- lookups
    @staticmethod
    def _project(board: dict, pid) -> dict:
        if valid_id("project", pid):
            for p in board["projects"]:
                if p["id"] == pid:
                    return p
        raise NotFound("no such project")

    @staticmethod
    def _task(board: dict, tid) -> tuple[dict, int, dict]:
        if valid_id("task", tid):
            for p in board["projects"]:
                for i, t in enumerate(p["tasks"]):
                    if t["id"] == tid:
                        return p, i, t
        raise NotFound("no such item")

    @staticmethod
    def _ids(items) -> list[str]:
        """The string ids of the dicts in `items`; anything else (not a list, a junk entry, an id that is not text) is skipped, so a
        hand-edited field of the wrong shape can never make a read fail."""
        return [x["id"] for x in items if isinstance(x, dict) and isinstance(x.get("id"), str)] if isinstance(items, list) else []

    @classmethod
    def _inner_ids(cls, p: dict) -> list[str]:
        """The ids of a project's tasks, events and (version-1) stages."""
        return [i for k in ("tasks", "events", "stages") for i in cls._ids(p.get(k))]

    @classmethod
    def _taken(cls, board: dict) -> set[str]:
        ids = set()
        for p in board["projects"]:
            ids.add(p["id"])
            ids.update(cls._inner_ids(p))
        for x in board.get("trash") or []:
            item = x.get("item")
            ids.update(i for i in (x.get("id"), item.get("id") if isinstance(item, dict) else None) if isinstance(i, str))
            if isinstance(item, dict):
                ids.update(cls._inner_ids(item))
        return ids

    def _mutate(self, fn):
        """Read the file, let `fn(board)` change it (raising to abort), save, return what fn returned beside the public board."""
        with self._exclusive():
            board = self._read()
            result = fn(board)
            self._write(board)
            return self.public(board), result

    # ---- people
    @staticmethod
    def _who(board: dict, value) -> str:
        """"" (nobody) | "me" | a canonical name; a new name joins board.people."""
        name = clean_text(value, "a name", maximum=PERSON_MAX)
        if is_blank(name):                                    # a zero-width name is nobody, not a person nobody can remove
            return ""
        if name.lower() == "me":
            return "me"
        for p in board["people"]:
            if p.lower() == name.lower():
                return p
        if len(board["people"]) >= MAX_PEOPLE:
            raise ValueError(f"at most {MAX_PEOPLE} collaborators can be listed; remove one first")
        board["people"].append(name)
        return name

    def _team(self, board: dict, value) -> list[str]:
        """A project's collaborators: names as written but trimmed, blanks dropped, "me" dropped (you are on every project), a
        name matching someone in board.people (ignoring case) stored in their spelling, a new name joins board.people, repeats
        dropped (the first spelling kept), at most MAX_TEAM."""
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("team must be a list of names")
        out, seen = [], set()
        for n in value:
            name = clean_text(n, "a collaborator's name", maximum=PERSON_MAX)
            if is_blank(name) or name.lower() == "me" or name.lower() in seen:
                continue
            seen.add(name.lower())
            out.append(self._who(board, name))
            if len(out) > MAX_TEAM:
                raise ValueError(f"a project can have at most {MAX_TEAM} collaborators")
        return out

    @staticmethod
    def _refuse_legacy(data: dict) -> None:
        """A tab still running the version-1 page sends `deadline` / `stages`: refuse, never drop its date edits silently."""
        if any(k in data for k in LEGACY_FIELDS):
            raise ValueError(LEGACY_MESSAGE)

    # ---- projects
    def create_project(self, data: dict) -> tuple[dict, str]:
        def fn(board):
            self._refuse_legacy(data)
            if len(board["projects"]) >= MAX_PROJECTS:
                raise ValueError(f"the board holds at most {MAX_PROJECTS} projects")
            taken = self._taken(board)
            now = self.now()
            p = {"id": new_id("project", taken), "name": clean_text(data.get("name"), "the project name", maximum=NAME_MAX, required=True),
                 "venue": clean_text(data.get("venue"), "the venue", maximum=VENUE_MAX),
                 "links": clean_links(data.get("links")), "team": self._team(board, data.get("team")), "events": [],
                 "start": clean_date(data["start"], "the start date") if data.get("start") else self.today(),
                 "archived": False, "created": now, "updated": now, "tasks": []}
            taken.add(p["id"])
            p["events"] = clean_events(data.get("events"), taken)
            board["projects"].append(p)
            return p["id"]
        board, pid = self._mutate(fn)
        return board, pid

    def patch_project(self, pid: str, data: dict) -> dict:
        def fn(board):
            self._refuse_legacy(data)
            p = self._project(board, pid)
            changed = False
            if "name" in data:
                p["name"] = clean_text(data["name"], "the project name", maximum=NAME_MAX, required=True); changed = True
            if "venue" in data:
                p["venue"] = clean_text(data["venue"], "the venue", maximum=VENUE_MAX); changed = True
            if "links" in data:
                p["links"] = clean_links(data["links"]); changed = True
            if "team" in data:
                p["team"] = self._team(board, data["team"]); changed = True
            if "events" in data:
                taken = self._taken(board) - {e.get("id") for e in p.get("events") or []}
                p["events"] = clean_events(data["events"], taken); changed = True
            if "start" in data:
                p["start"] = clean_date(data["start"], "the start date"); changed = True
            if "archived" in data:
                if not isinstance(data["archived"], bool):
                    raise ValueError("archived must be true or false")
                p["archived"] = data["archived"]; changed = True
            if not changed:
                raise _Unchanged
            p["updated"] = self.now()
        return self._run(fn)

    def order_projects(self, ids) -> dict:
        def fn(board):
            if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
                raise ValueError("ids must be a list of project ids")
            have = {p["id"]: p for p in board["projects"]}
            if len(set(ids)) != len(ids) or set(ids) != set(have):
                raise ValueError("ids must list every project exactly once")
            board["projects"] = [have[i] for i in ids]
        return self._run(fn)

    def delete_project(self, pid: str) -> tuple[dict, str]:
        def fn(board):
            p = self._project(board, pid)
            i = board["projects"].index(p)
            del board["projects"][i]
            return self._to_trash(board, "project", p, index=i)
        board, xid = self._mutate(fn)
        return board, xid

    # ---- tasks
    def create_task(self, pid: str, data: dict) -> tuple[dict, str]:
        def fn(board):
            p = self._project(board, pid)
            if len(p["tasks"]) >= MAX_TASKS:
                raise ValueError(f"a project holds at most {MAX_TASKS} items")
            now = self.now()
            t = {"id": new_id("task", self._taken(board)),
                 "text": clean_text(data.get("text"), "the item", maximum=TEXT_MAX, required=True),
                 "done": False, "done_at": None, "assignee": self._who(board, data.get("assignee")),
                 "due": self._due(data.get("due")), "note": clean_text(data.get("note"), "the note", maximum=NOTE_MAX, multiline=True),
                 "created": now}
            at = len(p["tasks"]) if data.get("index") is None else _clamp(_index(data["index"]), len(p["tasks"]))
            p["tasks"].insert(at, t)
            p["updated"] = now
            return t["id"]
        board, tid = self._mutate(fn)
        return board, tid

    @staticmethod
    def _due(value) -> str | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return clean_date(value, "the due date")

    def patch_task(self, tid: str, data: dict) -> dict:
        def fn(board):
            p, _, t = self._task(board, tid)
            changed = False
            if "text" in data:
                t["text"] = clean_text(data["text"], "the item", maximum=TEXT_MAX, required=True); changed = True
            if "done" in data:
                if not isinstance(data["done"], bool):
                    raise ValueError("done must be true or false")
                if data["done"] and not t["done"]:
                    t["done_at"] = self.now()
                elif not data["done"]:
                    t["done_at"] = None
                t["done"] = data["done"]; changed = True
            if "assignee" in data:
                t["assignee"] = self._who(board, data["assignee"]); changed = True
            if "due" in data:
                t["due"] = self._due(data["due"]); changed = True
            if "note" in data:
                t["note"] = clean_text(data["note"], "the note", maximum=NOTE_MAX, multiline=True); changed = True
            if not changed:
                raise _Unchanged
            p["updated"] = self.now()
        return self._run(fn)

    def move_task(self, tid: str, data: dict) -> dict:
        def fn(board):
            src, i, t = self._task(board, tid)
            to = data.get("project")
            if not valid_id("project", to):
                raise ValueError("project must be the id of a project")
            dst = self._project(board, to)
            if dst is not src and len(dst["tasks"]) >= MAX_TASKS:
                raise ValueError(f"a project holds at most {MAX_TASKS} items")
            at = _index(data.get("index"), "the position")
            del src["tasks"][i]
            dst["tasks"].insert(_clamp(at, len(dst["tasks"])), t)
            src["updated"] = dst["updated"] = self.now()
        return self._run(fn)

    def delete_task(self, tid: str) -> tuple[dict, str]:
        def fn(board):
            p, i, t = self._task(board, tid)
            del p["tasks"][i]
            p["updated"] = self.now()
            return self._to_trash(board, "task", t, project=p["id"], index=i)
        board, xid = self._mutate(fn)
        return board, xid

    # ---- trash
    def _to_trash(self, board: dict, kind: str, item: dict, **where) -> str:
        xid = new_id("trash", self._taken(board))
        board["trash"].append({"id": xid, "kind": kind, "item": item, **where, "deleted": self.now()})
        del board["trash"][:-MAX_TRASH]
        return xid

    def restore(self, xid: str) -> dict:
        def fn(board):
            if not valid_id("trash", xid):
                raise NotFound("nothing to restore")
            entry = next((x for x in board["trash"] if x.get("id") == xid), None)
            if entry is None:
                raise NotFound("nothing to restore")
            item, taken = entry["item"], self._taken({**board, "trash": []})
            inner = [item.get("id")] + self._inner_ids(item)
            if any(i in taken for i in inner):
                raise Conflict("that is already back on the board")
            if entry["kind"] == "task":
                dst = next((p for p in board["projects"] if p["id"] == entry.get("project")), None)
                if dst is None:
                    raise Conflict("the project this item was in has been deleted; restore the project first")
                if len(dst["tasks"]) >= MAX_TASKS:
                    raise ValueError(f"a project holds at most {MAX_TASKS} items")
                dst["tasks"].insert(_clamp(int(entry.get("index") or 0), len(dst["tasks"])), item)
                dst["updated"] = self.now()
            else:
                if len(board["projects"]) >= MAX_PROJECTS:
                    raise ValueError(f"the board holds at most {MAX_PROJECTS} projects")
                board["projects"].insert(_clamp(int(entry.get("index") or 0), len(board["projects"])), item)
            board["trash"].remove(entry)
        return self._run(fn)

    # ---- settings
    def settings(self, data: dict) -> dict:
        def fn(board):
            changed = False
            if "me" in data:
                board["me"] = clean_text(data["me"], "your name", maximum=PERSON_MAX); changed = True
            if "people" in data:
                if not isinstance(data["people"], list):
                    raise ValueError("people must be a list of names")
                people, seen = [], set()
                for n in data["people"]:
                    name = clean_text(n, "a name", maximum=PERSON_MAX, required=True)
                    if name.lower() == "me" or name.lower() in seen:
                        continue
                    seen.add(name.lower())
                    people.append(name)
                if len(people) > MAX_PEOPLE:
                    raise ValueError(f"at most {MAX_PEOPLE} collaborators can be listed")
                gone = {n.lower() for n in board["people"]} - {n.lower() for n in people}
                board["people"] = people; changed = True
                if gone:                                      # removing someone from the board removes them from every live team
                    now = self.now()                          # (their items stay assigned to them; trashed projects keep theirs)
                    spelling = {n.lower(): n for n in people}
                    for p in board["projects"]:
                        kept = [spelling.get(n.lower(), n) for n in p.get("team") or [] if n.lower() not in gone]
                        if kept != p.get("team"):
                            p["team"], p["updated"] = kept, now
            if not changed:
                raise _Unchanged
        return self._run(fn)

    def _run(self, fn) -> dict:
        """A mutation with no result of its own; a patch that named nothing it knows changes nothing and saves nothing."""
        try:
            return self._mutate(fn)[0]
        except _Unchanged:
            return self.board()


class _Unchanged(Exception):
    """Raised inside a mutation that turned out to change nothing: no save, no rev bump."""
