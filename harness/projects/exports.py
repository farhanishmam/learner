"""Learner Projects' exports: the board as Markdown, as an iCalendar file, or as the JSON backup (DESIGN.md §3).

All three read `Store.snapshot()` (the board as stored, minus the trash). Markdown lists every active project (archived ones
in a short section at the end; a project's collaborators and its dates, deadlines and waits, each on its own line). iCalendar
(RFC 5545) holds the *active* projects only: each event of a project (deadline or wait) as a VEVENT (a timed one converted to
UTC for AoE / UTC / an IANA zone, a floating local time for `local`, an all-day one when no time is set) and each open item
with a date as an all-day event; UIDs are `<id>@learner-projects`, text is escaped (`\\ ; , \\n`), lines are folded at 75
octets and end in CRLF. JSON is the file itself. The server sends each as an attachment named
projects-YYYY-MM-DD.<ext> (`filename`).
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

FORMATS = {"md": "text/markdown; charset=utf-8", "ics": "text/calendar; charset=utf-8", "json": "application/json; charset=utf-8"}
EVENT_MINUTES = 30                     # a timed event is drawn as a short one: DTEND must be later than DTSTART
KIND_WORDS = {"deadline": "deadline", "wait": "waiting"}          # the Markdown line's word
ICS_WORDS = {"deadline": "Deadline", "wait": "Waiting"}              # the .ics DESCRIPTION's first word


def filename(ext: str, today: str) -> str:
    return f"projects-{today}.{ext}"


def export(board: dict, fmt: str, *, today: str, now: float) -> tuple[bytes, str, str]:
    """(bytes, content type, filename) for `fmt`, or ValueError for a format this app does not write."""
    if fmt not in FORMATS:
        raise ValueError("format must be md, ics or json")
    text = {"md": lambda: markdown(board), "ics": lambda: icalendar(board, now), "json": lambda: json_text(board)}[fmt]()
    return text.encode("utf-8"), FORMATS[fmt], filename(fmt, today)


# ---------------------------------------------------------------------------------------------------------------- JSON
def json_text(board: dict) -> str:
    out = {k: v for k, v in board.items() if k not in ("trash", "trash_count")}
    return json.dumps(out, ensure_ascii=False, indent=2) + "\n"


# ---------------------------------------------------------------------------------------------------------- Markdown
def _who(board: dict, who: str) -> str:
    return (board.get("me") or "Me") if who == "me" else who


_MD_SPECIAL = re.compile(r"([\\`*_\[\]<>&])")
_URL_UNSAFE = re.compile(r"[<>\"{}|^`]")


_BLOCK_START = re.compile(r"^(\s*)([#+\-=~|])")
_BLOCK_NUMBER = re.compile(r"^(\s*)([0-9]{1,9})([.)])")


def esc(text: str, *, heading: bool = False, block_start: bool = False) -> str:
    """Prose for a Markdown file: backslash-escape the characters that would start emphasis, a link, raw HTML or an entity, so
    what the learner typed is shown, never run. A heading also keeps a trailing '#', which CommonMark would strip.
    `block_start` is for text that opens a block (a list item's first words, a line inside a quote): a leading `#`, `+`, `-`,
    `=`, `~`, `|` or `1.` / `1)` would otherwise become a heading, a nested list, a setext underline, a fence or a table."""
    out = _MD_SPECIAL.sub(r"\\\1", text)
    if block_start:
        out = _BLOCK_START.sub(r"\1\\\2", out)
        out = _BLOCK_NUMBER.sub(r"\1\2\\\3", out)
    return re.sub(r"#$", r"\\#", out) if heading else out


def _link(label: str, url: str) -> str:
    """[label](<url>): characters that cannot appear in a URI are percent-encoded so the address cannot leave its brackets."""
    safe = _URL_UNSAFE.sub(lambda m: f"%{ord(m.group()):02X}", url)
    return f"[{esc(label)}](<{safe}>)"


def _when(e: dict) -> str:
    """2026-11-14 23:59 AoE — the time and the zone only when a time is set."""
    zone = f" {e['tz']}" if e.get("time") and e.get("tz") else ""
    return e["date"] + (f" {e['time']}" if e.get("time") else "") + zone


def markdown(board: dict) -> str:
    projects = board.get("projects") or []
    active = [p for p in projects if not p.get("archived")]
    archived = [p for p in projects if p.get("archived")]
    out = ["# Research projects", ""]
    for p in active:
        out.append(f"## {esc(p['name'], heading=True)}")
        out.append("")
        if p.get("venue"):
            out.append(f"**Venue:** {esc(p['venue'])}  ")
        if p.get("links"):
            out.append("**Links:** " + " · ".join(_link(k["label"], k["url"]) for k in p["links"]) + "  ")
        if p.get("team"):
            out.append("**Team:** " + ", ".join(esc(n) for n in p["team"]) + "  ")
        events, start = p.get("events") or [], p.get("start")
        if events:
            out += ["", "**Dates:**", ""]
            out += [f"- {esc(e['label'], block_start=True)} ({KIND_WORDS.get(e.get('kind'), 'deadline')}) — {_when(e)}" for e in events]
            out.append("")
        if start:                                         # after the dates, so the paragraph ends their list before the items
            out.append(f"**Timeline starts:** {start}  ")
        elif events and p.get("tasks"):                   # a hand-edited file may have no start: keep the two lists apart anyway
            out.append("<!-- -->")
        out.append("")
        for t in p.get("tasks") or []:
            bits = [f"@{esc(_who(board, t['assignee']))}"] if t.get("assignee") else []
            if t.get("due"):
                bits.append(f"due {t['due']}")
            out.append(f"- [{'x' if t.get('done') else ' '}] {esc(t['text'])}" + (" — " + " · ".join(bits) if bits else ""))
            if t.get("note"):
                out.extend(f"  > {esc(line, block_start=True)}".rstrip() for line in t["note"].split("\n"))
        if p.get("tasks"):
            out.append("")
    if not active:
        out += ["No active projects.", ""]
    if archived:
        out += ["## Archived", ""]
        for p in archived:
            tasks = p.get("tasks") or []
            last = (p.get("events") or [None])[-1]
            bits = [b for b in (esc(p.get("venue") or ""), f"{esc(last['label'])} {last['date']}" if last else "",
                                f"{sum(1 for t in tasks if t.get('done'))} of {len(tasks)} done" if tasks else "") if b]
            out.append(f"- {esc(p['name'], block_start=True)}" + (" — " + " · ".join(bits) if bits else ""))
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


# ------------------------------------------------------------------------------------------------------------ iCalendar
def escape(text: str) -> str:
    """RFC 5545 TEXT: backslash, semicolon, comma and newlines."""
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n"))


def fold(line: str) -> list[str]:
    """Split a content line into physical lines of at most 75 octets (continuations start with one space, so they carry 74),
    never inside a UTF-8 character."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return [line]
    out, i, limit = [], 0, 75
    while i < len(raw):
        j = min(i + limit, len(raw))
        while j < len(raw) and (raw[j] & 0xC0) == 0x80:      # do not cut a multi-byte character
            j -= 1
        out.append(raw[i:j].decode("utf-8"))
        i, limit = j, 74
    return [out[0]] + [" " + s for s in out[1:]]


def _utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def event_span(d: dict) -> tuple[str, str]:
    """(DTSTART line suffix, DTEND suffix) for an event: ('', '') is never returned; each is e.g. ';VALUE=DATE:20261114' or
    ':20261115T075900Z'. AoE = UTC-12; `local` is a floating time; an empty time is an all-day event."""
    day = date.fromisoformat(d["date"])
    if not d.get("time"):
        return f";VALUE=DATE:{day:%Y%m%d}", f";VALUE=DATE:{day + timedelta(days=1):%Y%m%d}"
    hh, mm = (int(x) for x in d["time"].split(":"))
    naive = datetime.combine(day, dtime(hh, mm))
    tz = d.get("tz") or "AoE"
    if tz == "local":                                    # floating: no zone, so no DST to cross
        return f":{naive:%Y%m%dT%H%M%S}", f":{naive + timedelta(minutes=EVENT_MINUTES):%Y%m%dT%H%M%S}"
    if tz == "AoE":
        aware = naive.replace(tzinfo=timezone(timedelta(hours=-12)))
    elif tz == "UTC":
        aware = naive.replace(tzinfo=timezone.utc)
    else:
        aware = naive.replace(tzinfo=ZoneInfo(tz))
    start = aware.astimezone(timezone.utc)               # add the 30 minutes to the instant, not to the wall clock: a wall-clock sum
    return f":{_utc(start)}", f":{_utc(start + timedelta(minutes=EVENT_MINUTES))}"      # lands before DTSTART in a DST gap


deadline_start = event_span                                                              # the version-1 name


def _allday(iso: str) -> tuple[str, str]:
    day = date.fromisoformat(iso)
    return f";VALUE=DATE:{day:%Y%m%d}", f";VALUE=DATE:{day + timedelta(days=1):%Y%m%d}"


def icalendar(board: dict, now: float) -> str:
    stamp = _utc(datetime.fromtimestamp(now, timezone.utc))
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Learner//Projects//EN", "CALSCALE:GREGORIAN", "X-WR-CALNAME:Learner Projects"]

    def event(uid: str, span: tuple[str, str], summary: str, description: str = "") -> None:
        lines.extend(["BEGIN:VEVENT", f"UID:{uid}@learner-projects", f"DTSTAMP:{stamp}", f"DTSTART{span[0]}", f"DTEND{span[1]}",
                      f"SUMMARY:{escape(summary)}"])
        if description:
            lines.append(f"DESCRIPTION:{escape(description)}")
        lines.append("END:VEVENT")

    for p in board.get("projects") or []:
        if p.get("archived"):
            continue
        name = p["name"]
        for e in p.get("events") or []:
            at = (e["time"] + (f" {e['tz']}" if e.get("tz") else "")) if e.get("time") else ""
            desc = " · ".join(b for b in (ICS_WORDS.get(e.get("kind"), "Deadline"), p.get("venue"), at) if b and b.strip())
            event(e["id"], event_span(e), f"[{name}] {e['label']}", desc)
        for t in p.get("tasks") or []:
            if t.get("due") and not t.get("done"):
                who = f" ({_who(board, t['assignee'])})" if t.get("assignee") else ""
                event(t["id"], _allday(t["due"]), f"[{name}] {t['text']}{who}", t.get("note") or "")
    lines.append("END:VCALENDAR")
    return "".join(piece + "\r\n" for line in lines for piece in fold(line))
