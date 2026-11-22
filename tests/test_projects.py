"""Learner Projects: the store (validation, mutations, trash, backups, corruption), the exports and the HTTP server.

The store tests drive `harness.projects.store.Store` directly with an injected clock; the HTTP tests bind port 0 with a
temporary data directory (nothing touches the real data/)."""
from __future__ import annotations

import http.client
import json
import re
import threading
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from harness import config
from harness.projects import exports, server
from harness.projects.store import Conflict, NotFound, Store, clean_url, host_label

T0 = datetime(2026, 11, 16, 12, 0, 0).timestamp()          # local noon, so "today" is 2026-11-16 in any zone


class Clock:
    def __init__(self, t: float = T0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def days(self, n: float) -> None:
        self.t += n * 86400


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path, clock):
    return Store(tmp_path / "projects", clock=clock, log=False)


def mk(store: Store, name="Sparse attention", **kw) -> str:
    return store.create_project({"name": name, **kw})[1]


def proj(board: dict, pid: str) -> dict:
    return next(p for p in board["projects"] if p["id"] == pid)


# =============================================================================================== ids and validation
def test_ids_are_strict(store):
    pid = mk(store)
    assert re.fullmatch(r"p-[0-9a-f]{8}", pid)
    tid = store.create_task(pid, {"text": "x"})[1]
    assert re.fullmatch(r"t-[0-9a-f]{8}", tid)
    for bad in ("", "p-1", "p-ZZZZZZZZ", "p-0123456789", "t-0a1b2c3d", "../x", "p-0a1b2c3d/../x", "p-0a1b2c3d\n", None, 5):
        with pytest.raises(NotFound):
            store.patch_project(bad, {"name": "x"})
    for bad in ("", "t-1", pid, "t-0a1b2c3D", "t-0a1b2c3d\n"):
        with pytest.raises(NotFound):
            store.patch_task(bad, {"text": "x"})
    with pytest.raises(NotFound):
        store.patch_project("p-00000000", {"name": "x"})
    with pytest.raises(NotFound):
        store.restore("x-0a1b2c3d")
    with pytest.raises(NotFound):
        store.restore("../board")


def test_name_and_text_validation(store):
    for bad in ("", "   ", "a" * 121, "two\nlines", "tab\there", "nul\x00", "ls\u2028x", "ps\u2029x", 5, None, ["a"]):
        with pytest.raises(ValueError):
            store.create_project({"name": bad})
    assert store.create_project({"name": "  padded  "})[0]["projects"][0]["name"] == "padded"
    assert store.create_project({"name": "a" * 120})[0]["projects"][1]["name"] == "a" * 120
    with pytest.raises(ValueError, match="venue"):
        store.create_project({"name": "x", "venue": "v" * 61})
    with pytest.raises(ValueError):
        store.create_project({"name": "x", "venue": "a\nb"})
    pid = store.board()["projects"][0]["id"]
    for bad in ("", "x" * 501, "a\nb", "a\u2028b"):
        with pytest.raises(ValueError):
            store.create_task(pid, {"text": bad})
    with pytest.raises(ValueError, match="note"):
        store.create_task(pid, {"text": "x", "note": "n" * 2001})
    with pytest.raises(ValueError):
        store.create_task(pid, {"text": "x", "note": "bad\x00char"})
    b, tid = store.create_task(pid, {"text": "x", "note": "line one\r\nline two\n"})
    assert proj(b, pid)["tasks"][0]["note"] == "line one\nline two"          # multi-line allowed, normalised, trimmed


def test_url_validation():
    for ok in ("https://www.overleaf.com/project/abc", "http://localhost:8080/x?y=1#z", "https://[::1]:9/x", "HTTPS://Example.COM/a"):
        assert clean_url(ok) == ok
    for bad in ("javascript:alert(1)", "JavaScript:alert(1)", "data:text/html,<b>x</b>", "ftp://x.org/a", "file:///etc/passwd",
                "//evil.com/x", "/relative/path", "relative.com/x", "https://", "https:///x", "https://user:pw@example.com/",
                "https://user@example.com/", "https://exa mple.com/", "https://example.com/a b", "https://example.com/\nx", "https://:80/", "https://[::1/x", "https://a.b:abc/",
                "https://example.com\\@evil.com", "https://example.com:99999/", "https://ex_ample!.com/", "", "  ", None, 5,
                "https://example.com/" + "a" * 2000):
        with pytest.raises(ValueError):
            clean_url(bad)


def test_links_and_labels(store):
    links = [{"label": "", "url": "https://www.overleaf.com/project/1"}, {"url": "https://github.com/me/repo"},
             {"label": "", "url": "https://arxiv.org/abs/1"}, {"label": "", "url": "https://openreview.net/forum?id=a"},
             {"label": "", "url": "https://docs.google.com/document/d/1"}, {"label": "", "url": "https://drive.google.com/x"},
             {"label": "", "url": "https://wandb.ai/me/run"}, {"label": "", "url": "https://www.notion.so/page"},
             {"label": "", "url": "https://www.example.org/x"},
             {"label": "", "url": "https://acme.slack.com/archives/C1"}, {"label": "", "url": "https://gitlab.com/me/repo"},
             {"label": "My paper", "url": "https://github.com/me/other"}]
    b, pid = store.create_project({"name": "x", "links": links})
    assert [k["label"] for k in proj(b, pid)["links"]] == ["Overleaf", "GitHub", "arXiv", "OpenReview", "Google Docs", "Drive",
                                                           "W&B", "Notion", "example.org", "Slack", "GitLab", "My paper"]
    assert host_label("https://evilgithub.com/x") == "evilgithub.com"       # a suffix of the name is not the domain
    with pytest.raises(ValueError):
        store.create_project({"name": "x", "links": [{"label": "l" * 41, "url": "https://a.org"}]})
    with pytest.raises(ValueError):
        store.create_project({"name": "x", "links": [{"label": "bad\nlabel", "url": "https://a.org"}]})
    with pytest.raises(ValueError, match="at most 12"):
        store.create_project({"name": "x", "links": [{"url": f"https://a{i}.org"} for i in range(13)]})
    with pytest.raises(ValueError):
        store.create_project({"name": "x", "links": [{"url": "javascript:alert(1)"}]})
    with pytest.raises(ValueError):
        store.create_project({"name": "x", "links": "https://a.org"})
    with pytest.raises(ValueError):
        store.create_project({"name": "x", "links": ["https://a.org"]})
    assert len(store.board()["projects"]) == 1                      # rejected requests created nothing


@pytest.mark.parametrize("bad", ["2026-02-30", "2026-13-01", "2026-1-1", "26-01-01", "2026/01/01", "2026-01-01T00:00", "", "tomorrow",
                                 " 2026-02-30", "0001-01-01", "9999-12-31", 20260101, None])
def test_bad_dates_rejected(store, bad):
    pid = mk(store)
    with pytest.raises(ValueError):
        store.create_project({"name": "x", "start": bad if bad else "nope"})
    with pytest.raises(ValueError):
        store.create_task(pid, {"text": "x", "due": bad if bad not in (None, "") else "nope"})
    with pytest.raises(ValueError):
        store.patch_project(pid, {"events": [{"label": "x", "date": bad, "time": "10:00", "tz": "UTC"}]})


def ev(label="Paper submission", date="2026-11-18", time="23:59", tz="AoE", kind="deadline", **kw) -> dict:
    return {"kind": kind, "label": label, "date": date, "time": time, "tz": tz, **kw}


def test_event_validation(store):
    pid = mk(store)
    ok = store.patch_project(pid, {"events": [ev()]})
    got = proj(ok, pid)["events"]
    assert len(got) == 1 and re.fullmatch(r"s-[0-9a-f]{8}", got[0]["id"])
    assert {k: v for k, v in got[0].items() if k != "id"} == ev()
    for bad in ({"date": "2026-11-18", "time": "24:00"}, {"date": "2026-11-18", "time": "9:00"}, {"date": "2026-11-18", "time": "23:60"},
                {"date": "2026-11-18", "time": "noon"}, {"date": "2026-11-18", "time": 5},
                {"date": "2026-11-18", "time": "10:00", "tz": "../etc/passwd"}, {"date": "2026-11-18", "time": "10:00", "tz": "/etc/localtime"},
                {"date": "2026-11-18", "time": "10:00", "tz": "Europe/Nowhere"}, {"date": "2026-11-18", "time": "10:00", "tz": "Europe"},
                {"date": "2026-11-18", "time": "10:00", "tz": "UTC+3"}, {"date": "2026-11-18", "tz": "Europe/../Paris"},
                {"date": "2026-11-18", "tz": "a" * 41}, {"date": "2026-11-18", "tz": 3}, {"date": "2026-11-18", "label": "x" * 61},
                {"date": "2026-11-18", "label": ""}, {"date": "2026-11-18", "label": "   "}, {"date": "2026-11-18", "label": "a\nb"},
                {"date": "2026-11-18", "label": 5}, {"date": "2026-11-18", "label": None}, {"label": "x", "time": "10:00"}, {"label": "x", "date": None}):
        with pytest.raises(ValueError):
            store.patch_project(pid, {"events": [{"label": "x", **bad} if "label" not in bad else bad]})
    for notalist in ("2026-11-18", {"date": "2026-11-18"}, 5):
        with pytest.raises(ValueError, match="list"):
            store.patch_project(pid, {"events": notalist})
    for notadict in (["2026-11-18"], [None], [[1]]):
        with pytest.raises(ValueError):
            store.patch_project(pid, {"events": notadict})
    assert proj(store.board(), pid)["events"][0]["date"] == "2026-11-18"                       # a rejected patch applied nothing
    # words are normalised, IANA names kept, a missing time is allowed (end of day), a missing zone defaults to AoE
    for given, want in (("aoe", "AoE"), ("utc", "UTC"), ("LOCAL", "local"), ("Europe/Paris", "Europe/Paris"),
                        ("America/Argentina/Buenos_Aires", "America/Argentina/Buenos_Aires"), (None, "AoE"), ("", "AoE")):
        e = proj(store.patch_project(pid, {"events": [ev(time="08:00", tz=given)]}), pid)["events"][0]
        assert e["tz"] == want
    e = proj(store.patch_project(pid, {"events": [{"label": "Reviews", "date": "2026-11-18"}]}), pid)["events"][0]
    assert (e["kind"], e["time"], e["tz"]) == ("deadline", "", "AoE")                           # kind defaults to "deadline"
    assert proj(store.patch_project(pid, {"events": []}), pid)["events"] == []
    assert proj(store.patch_project(pid, {"events": None}), pid)["events"] == []


def test_event_kinds(store):
    pid = mk(store)
    b = store.patch_project(pid, {"events": [ev(kind="wait", label="Reviews", date="2027-01-20", time=""), ev()]})
    assert [(e["kind"], e["label"]) for e in proj(b, pid)["events"]] == [("deadline", "Paper submission"), ("wait", "Reviews")]
    for bad in ("Deadline", "waiting", "stage", "", 5, ["deadline"], True):
        with pytest.raises(ValueError, match="deadline"):
            store.patch_project(pid, {"events": [ev(kind=bad)]})
    e = {"label": "x", "date": "2026-11-18", "kind": None}                                         # null = missing = "deadline"
    assert proj(store.patch_project(pid, {"events": [e]}), pid)["events"][0]["kind"] == "deadline"


def test_events_sorted_by_date_then_time_ids_assigned(store):
    events = [ev("Rebuttal", "2026-12-20", "", kind="deadline"), ev("Abstract", "2026-11-07", ""), ev("Full paper", "2026-11-14", "", id="s-aaaaaaaa"),
              ev("Also", "2026-11-07", "", id="bad"), ev("Early bird", "2026-11-07", "09:00"), ev("Late", "2026-11-07", "23:59"),
              ev("Reviews", "2026-11-07", "", kind="wait")]
    b, pid = store.create_project({"name": "x", "events": events})
    got = proj(b, pid)["events"]
    # by date; on one day the timed ones by time, then the all-day ones (their order kept)
    assert [e["label"] for e in got] == ["Early bird", "Late", "Abstract", "Also", "Reviews", "Full paper", "Rebuttal"]
    assert all(re.fullmatch(r"s-[0-9a-f]{8}", e["id"]) for e in got) and len({e["id"] for e in got}) == 7
    assert next(e for e in got if e["label"] == "Full paper")["id"] == "s-aaaaaaaa"             # a valid id is kept
    dup = store.patch_project(pid, {"events": [ev("A", "2026-01-02", id="s-bbbbbbbb"), ev("B", "2026-01-01", id="s-bbbbbbbb")]})
    ids = [e["id"] for e in proj(dup, pid)["events"]]
    assert len(set(ids)) == 2 and [e["label"] for e in proj(dup, pid)["events"]] == ["B", "A"]
    assert proj(dup, pid)["events"][1]["id"] == "s-bbbbbbbb"                                    # the first use of an id keeps it


def test_the_event_limit(store):
    pid = mk(store)
    sixteen = [ev(f"e{i}", "2026-12-01", "") for i in range(16)]
    assert len(proj(store.patch_project(pid, {"events": sixteen}), pid)["events"]) == 16
    with pytest.raises(ValueError, match="at most 16"):
        store.patch_project(pid, {"events": sixteen + [ev("one more", "2026-12-02")]})
    with pytest.raises(ValueError, match="at most 16"):
        store.create_project({"name": "y", "events": sixteen + [ev("one more", "2026-12-02")]})
    assert len(proj(store.board(), pid)["events"]) == 16 and len(store.board()["projects"]) == 1


def test_default_start_is_today(store, clock):
    b, pid = store.create_project({"name": "x"})
    assert proj(b, pid)["start"] == "2026-11-16"
    clock.days(3)
    assert proj(store.create_project({"name": "y"})[0], store.board()["projects"][1]["id"])["start"] == "2026-11-19"
    b, pid = store.create_project({"name": "z", "start": "2026-09-01"})
    assert proj(b, pid)["start"] == "2026-09-01"


# =============================================================================================== projects
def test_project_crud_and_restore(store):
    b, pid = store.create_project({"name": "A", "venue": "CVPR 2027"})
    assert b["rev"] == 1 and b["trash_count"] == 0 and "trash" not in b
    p = proj(b, pid)
    assert (p["archived"], p["tasks"], p["links"], p["events"], p["team"]) == (False, [], [], [], [])
    assert "deadline" not in p and "stages" not in p
    assert p["created"] == p["updated"] == T0
    b = store.patch_project(pid, {"name": "A2", "venue": "", "archived": True, "bogus": 1})
    assert (proj(b, pid)["name"], proj(b, pid)["venue"], proj(b, pid)["archived"]) == ("A2", "", True)
    with pytest.raises(ValueError):
        store.patch_project(pid, {"archived": "yes"})
    with pytest.raises(ValueError):
        store.patch_project(pid, {"name": ""})
    pid2 = mk(store, "B")
    store.create_task(pid, {"text": "keep me"})
    b, xid = store.delete_project(pid)
    assert [p["id"] for p in b["projects"]] == [pid2] and b["trash_count"] == 1 and re.fullmatch(r"x-[0-9a-f]{8}", xid)
    with pytest.raises(NotFound):
        store.delete_project(pid)
    b = store.restore(xid)
    assert [p["id"] for p in b["projects"]] == [pid, pid2]                      # back at its old position, tasks and all
    assert proj(b, pid)["tasks"][0]["text"] == "keep me" and b["trash_count"] == 0
    with pytest.raises(NotFound):
        store.restore(xid)                                                       # a trash entry restores once


def test_project_order(store):
    ids = [mk(store, n) for n in "ABC"]
    b = store.order_projects([ids[2], ids[0], ids[1]])
    assert [p["id"] for p in b["projects"]] == [ids[2], ids[0], ids[1]]
    for bad in ([ids[0], ids[1]], ids + ["p-00000000"], [ids[0], ids[0], ids[1]], ids + [ids[0]], [], "abc", None, [1, 2, 3], ids[:2] + [5]):
        with pytest.raises(ValueError):
            store.order_projects(bad)
    assert [p["id"] for p in store.board()["projects"]] == [ids[2], ids[0], ids[1]]


def test_limits(store, tmp_path):
    # projects: build the file directly (100 API calls would only re-test the same thing)
    pid = mk(store)
    board = json.loads(store.file.read_text())
    tmpl = board["projects"][0]
    board["projects"] = [{**tmpl, "id": f"p-{i:08x}"} for i in range(100)]
    store.file.write_text(json.dumps(board))
    with pytest.raises(ValueError, match="at most 100"):
        store.create_project({"name": "one too many"})
    board["projects"] = [{**tmpl, "id": pid, "tasks": [{"id": f"t-{i:08x}", "text": "x", "done": False, "done_at": None, "assignee": "",
                                                        "due": None, "note": "", "created": 0} for i in range(500)]}]
    store.file.write_text(json.dumps(board))
    with pytest.raises(ValueError, match="at most 500"):
        store.create_task(pid, {"text": "one too many"})
    pid2 = mk(store, "other")
    with pytest.raises(ValueError, match="at most 500"):
        store.create_task(pid, {"text": "x"})
    b = store.move_task("t-00000001", {"project": pid2, "index": 0})                 # leaving a full project is fine
    assert len(proj(b, pid)["tasks"]) == 499 and len(proj(b, pid2)["tasks"]) == 1
    store.create_task(pid, {"text": "fits again"})
    with pytest.raises(ValueError, match="at most 500"):
        store.move_task(proj(store.board(), pid2)["tasks"][0]["id"], {"project": pid, "index": 0})


def test_people_limit(store):
    pid = mk(store)
    store.settings({"people": [f"P{i}" for i in range(50)]})
    with pytest.raises(ValueError, match="at most 50"):
        store.create_task(pid, {"text": "x", "assignee": "One More"})
    with pytest.raises(ValueError):
        store.settings({"people": [f"P{i}" for i in range(51)]})
    assert len(store.board()["people"]) == 50 and store.board()["projects"][0]["tasks"] == []


# =============================================================================================== tasks
def test_task_create_defaults_and_index(store):
    pid = mk(store)
    b, t1 = store.create_task(pid, {"text": " first "})
    t = proj(b, pid)["tasks"][0]
    assert t == {"id": t1, "text": "first", "done": False, "done_at": None, "assignee": "", "due": None, "note": "", "created": T0}
    _, t2 = store.create_task(pid, {"text": "second"})
    _, t0 = store.create_task(pid, {"text": "zeroth", "index": 0})
    _, tm = store.create_task(pid, {"text": "middle", "index": 2})
    _, te = store.create_task(pid, {"text": "clamped", "index": 99})
    _, tn = store.create_task(pid, {"text": "negative", "index": -5})
    order = [t["id"] for t in proj(store.board(), pid)["tasks"]]
    assert order == [tn, t0, t1, tm, t2, te]
    for bad in ("1", 1.5, True, [0]):
        with pytest.raises(ValueError):
            store.create_task(pid, {"text": "x", "index": bad})
    with pytest.raises(NotFound):
        store.create_task("p-00000000", {"text": "x"})


def test_assignee_normalisation_and_people(store):
    pid = mk(store)
    got = {}
    for given in ("Me", "me", " ME ", "mE"):
        got[given] = proj(store.create_task(pid, {"text": "x", "assignee": given})[0], pid)["tasks"][-1]["assignee"]
    assert set(got.values()) == {"me"} and store.board()["people"] == []
    store.create_task(pid, {"text": "x", "assignee": "Rahim"})
    store.create_task(pid, {"text": "x", "assignee": "rahim"})            # same person, any case: the stored spelling wins
    b = store.create_task(pid, {"text": "x", "assignee": "RAHIM"})[0]
    assert [t["assignee"] for t in proj(b, pid)["tasks"][-3:]] == ["Rahim"] * 3 and b["people"] == ["Rahim"]
    tid = proj(b, pid)["tasks"][0]["id"]
    b = store.patch_task(tid, {"assignee": "Dr. Lee"})
    assert proj(b, pid)["tasks"][0]["assignee"] == "Dr. Lee" and b["people"] == ["Rahim", "Dr. Lee"]
    for empty in ("", None, "   "):
        assert proj(store.patch_task(tid, {"assignee": empty}), pid)["tasks"][0]["assignee"] == ""
    for bad in ("x" * 41, "two\nlines", 5, ["a"]):
        with pytest.raises(ValueError):
            store.patch_task(tid, {"assignee": bad})
    assert store.board()["people"] == ["Rahim", "Dr. Lee"]


def test_settings(store):
    b = store.settings({"me": "  Farhan ", "people": ["Rahim", "rahim", "Me", "ME", "Dr. Lee", "dr. lee"]})
    assert b["me"] == "Farhan" and b["people"] == ["Rahim", "Dr. Lee"]            # deduplicated, never "me"
    assert store.settings({"me": ""})["me"] == ""
    for bad in ({"me": "x" * 41}, {"me": "a\nb"}, {"people": "Rahim"}, {"people": [""]}, {"people": [5]}, {"people": ["a\nb"]}):
        with pytest.raises(ValueError):
            store.settings(bad)
    rev = store.board()["rev"]
    assert store.settings({"nothing": 1})["rev"] == rev                            # naming nothing known changes nothing


def test_done_at_stamping(store, clock):
    pid = mk(store)
    tid = store.create_task(pid, {"text": "x"})[1]
    get = lambda: proj(store.board(), pid)["tasks"][0]                              # noqa: E731
    clock.days(1)
    store.patch_task(tid, {"done": True})
    assert get()["done"] is True and get()["done_at"] == clock.t
    stamp = clock.t
    clock.days(1)
    store.patch_task(tid, {"done": True, "text": "edited"})                         # already done: the stamp stays
    assert get()["done_at"] == stamp and get()["text"] == "edited"
    store.patch_task(tid, {"done": False})
    assert get()["done"] is False and get()["done_at"] is None
    for bad in ("true", 1, None):
        with pytest.raises(ValueError):
            store.patch_task(tid, {"done": bad})


def test_task_patch_due_note_text(store):
    pid = mk(store)
    tid = store.create_task(pid, {"text": "x", "due": "2026-11-20"})[1]
    t = lambda: proj(store.board(), pid)["tasks"][0]                                # noqa: E731
    assert t()["due"] == "2026-11-20"
    store.patch_task(tid, {"due": None})
    assert t()["due"] is None
    store.patch_task(tid, {"due": "2026-12-01", "note": "a\nb"})
    assert (t()["due"], t()["note"]) == ("2026-12-01", "a\nb")
    store.patch_task(tid, {"due": ""})
    assert t()["due"] is None
    with pytest.raises(ValueError):
        store.patch_task(tid, {"due": "2026-02-30"})
    with pytest.raises(ValueError):
        store.patch_task(tid, {"text": ""})
    assert t()["text"] == "x"                                                       # a rejected patch applies nothing at all
    with pytest.raises(ValueError):
        store.patch_task(tid, {"note": "fine", "due": "nope"})
    assert t()["note"] == "a\nb"


def test_move_within_and_across_projects(store):
    a, b_ = mk(store, "A"), mk(store, "B")
    ta = [store.create_task(a, {"text": f"a{i}"})[1] for i in range(4)]
    tb = [store.create_task(b_, {"text": f"b{i}"})[1] for i in range(2)]
    ids = lambda pid: [t["id"] for t in proj(store.board(), pid)["tasks"]]         # noqa: E731
    store.move_task(ta[0], {"project": a, "index": 2})                              # within: index is the final position
    assert ids(a) == [ta[1], ta[2], ta[0], ta[3]]
    store.move_task(ta[3], {"project": a, "index": 0})
    assert ids(a) == [ta[3], ta[1], ta[2], ta[0]]
    store.move_task(ta[3], {"project": a, "index": 99})                             # clamped to the end
    assert ids(a) == [ta[1], ta[2], ta[0], ta[3]]
    store.move_task(ta[3], {"project": a, "index": -4})                             # clamped to the start
    assert ids(a)[0] == ta[3]
    store.move_task(ta[1], {"project": b_, "index": 1})                             # across
    assert ids(b_) == [tb[0], ta[1], tb[1]] and ta[1] not in ids(a)
    store.move_task(ta[2], {"project": b_, "index": 50})
    assert ids(b_)[-1] == ta[2]
    for bad in ({"project": "p-00000000", "index": 0}, ):
        with pytest.raises(NotFound):
            store.move_task(ta[0], bad)
    for bad in ({"project": "nope", "index": 0}, {"index": 0}, {"project": a}, {"project": a, "index": "0"}, {"project": a, "index": True}):
        with pytest.raises(ValueError):
            store.move_task(ta[0], bad)
    with pytest.raises(NotFound):
        store.move_task("t-00000000", {"project": a, "index": 0})
    flat = ids(a) + ids(b_)
    assert sorted(flat) == sorted(ta + tb)                                          # nothing lost or duplicated
    assert proj(store.board(), a)["updated"] == T0                                  # (clock never advanced)


def test_delete_restore_task_and_conflict(store):
    pid = mk(store)
    ts = [store.create_task(pid, {"text": f"t{i}"})[1] for i in range(4)]
    b, xid = store.delete_task(ts[2])
    assert ts[2] not in [t["id"] for t in proj(b, pid)["tasks"]] and b["trash_count"] == 1
    store.delete_task(ts[0])
    b = store.restore(xid)
    ids = [t["id"] for t in proj(b, pid)["tasks"]]
    assert ids == [ts[1], ts[3], ts[2]]                                              # its old index (2) is clamped by what is left
    assert b["trash_count"] == 1
    # the project is gone: 409, the entry stays so it can come back after the project does
    b, xt = store.delete_task(ts[1])
    b, xp = store.delete_project(pid)
    with pytest.raises(Conflict):
        store.restore(xt)
    assert store.board()["trash_count"] == 3
    store.restore(xp)
    b = store.restore(xt)
    assert ts[1] in [t["id"] for t in proj(b, pid)["tasks"]]
    # restoring clamps a stale index
    pid2 = mk(store, "B")
    t_a, t_b = (store.create_task(pid2, {"text": n})[1] for n in "ab")
    _, xa = store.delete_task(t_b)
    store.delete_task(t_a)
    b = store.restore(xa)
    assert [t["id"] for t in proj(b, pid2)["tasks"]] == [t_b]


def test_trash_cap(store):
    pid = mk(store)
    tasks = [store.create_task(pid, {"text": f"t{i}"})[1] for i in range(55)]
    xids = [store.delete_task(t)[1] for t in tasks]
    b = store.board()
    assert b["trash_count"] == 50
    with pytest.raises(NotFound):
        store.restore(xids[0])                                                       # the oldest five fell off
    b = store.restore(xids[-1])
    assert tasks[-1] in [t["id"] for t in proj(b, pid)["tasks"]]
    assert json.loads(store.file.read_text())["trash"][0]["id"] == xids[5]


def test_rev_increments_and_noops(store):
    assert store.board()["rev"] == 0
    pid = mk(store)
    assert store.board()["rev"] == 1
    tid = store.create_task(pid, {"text": "x"})[1]
    store.patch_task(tid, {"done": True})
    store.move_task(tid, {"project": pid, "index": 0})
    store.delete_task(tid)
    assert store.board()["rev"] == 5
    with pytest.raises(ValueError):
        store.patch_project(pid, {"name": ""})
    assert store.board()["rev"] == 5                                                 # a rejected mutation is not a mutation
    assert store.patch_project(pid, {"unknown": 1})["rev"] == 5
    assert json.loads(store.file.read_text())["rev"] == 5


def test_public_board_is_a_copy(store):
    pid = mk(store)
    b = store.board()
    b["projects"][0]["name"] = "mutated"
    b["people"].append("x")
    assert store.board()["projects"][0]["name"] == "Sparse attention" and store.board()["people"] == []
    assert "trash" not in b and b["version"] == 2 and b["me"] == "" and pid


# =============================================================================================== disk
def test_atomic_write_leaves_no_temp_files(store):
    mk(store)
    assert [p.name for p in store.root.iterdir() if p.name != ".lock"] == ["board.json"]       # (.lock = the cross-process lock)
    data = json.loads(store.file.read_text())
    assert data["version"] == 2 and set(data) >= {"rev", "me", "people", "projects", "trash"}


def test_failed_write_keeps_the_old_file(store, monkeypatch):
    mk(store)
    before = store.file.read_text()
    import harness.projects.store as S
    monkeypatch.setattr(S.os, "replace", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        store.create_project({"name": "never lands"})
    monkeypatch.undo()
    assert store.file.read_text() == before
    assert [p.name for p in store.root.iterdir() if p.name.startswith("board.json.tmp")] == []


def test_daily_backup_and_rotation(store, clock):
    assert not store.backups.exists()
    mk(store, "first")                                    # nothing existed before the first save: nothing to back up
    assert not store.backups.exists() or not list(store.backups.iterdir())
    mk(store, "second")                                   # first save of a day with a file already there
    day1 = store.backups / "board-2026-11-16.json"
    assert day1.exists() and [p["name"] for p in json.loads(day1.read_text())["projects"]] == ["first"]
    mk(store, "third")
    assert [p["name"] for p in json.loads(day1.read_text())["projects"]] == ["first"]          # once per day: not overwritten
    for _ in range(40):                                   # 40 more days
        clock.days(1)
        store.settings({"me": f"day {clock.t:.0f}"})                                # any save counts
    names = sorted(p.name for p in store.backups.iterdir())
    assert len(names) == 30
    assert names[-1] == f"board-{(date(2026, 11, 16) + timedelta(days=40)).isoformat()}.json"
    assert names[0] == f"board-{(date(2026, 11, 16) + timedelta(days=11)).isoformat()}.json"   # the oldest were removed
    (store.backups / "notes.txt").write_text("keep")
    clock.days(1)
    store.settings({"me": "after the loop"})
    assert (store.backups / "notes.txt").exists()                                             # only board-*.json is rotated


def test_corrupt_file_is_moved_aside(tmp_path, clock, capsys):
    root = tmp_path / "projects"
    root.mkdir()
    (root / "board.json").write_text("{ this is not json")
    s = Store(root, clock=clock, log=True)
    b = s.board()
    assert b["projects"] == [] and b["rev"] == int(T0)            # the reset never takes `rev` backwards (an open tab would ignore it)
    aside = list(root.glob("board.corrupt-*.json"))
    assert len(aside) == 1 and aside[0].read_text() == "{ this is not json"
    assert not (root / "board.json").exists() and "board.json is not valid JSON" in capsys.readouterr().err
    pid = mk(s)                                           # the app carries on and saves a fresh file; the old one is untouched
    assert (root / "board.json").exists() and aside[0].read_text() == "{ this is not json" and pid
    (root / "board.json").write_text(json.dumps({"projects": [{"id": "nope", "tasks": []}]}))       # valid JSON, wrong shape
    assert s.board()["projects"] == [] and len(list(root.glob("board.corrupt-*.json"))) == 2
    (root / "board.json").write_text("[1, 2]")
    assert s.board()["projects"] == [] and len(list(root.glob("board.corrupt-*.json"))) == 3


def test_missing_file_is_an_empty_board(store):
    b = store.board()
    assert b == {"version": 2, "rev": 0, "me": "", "people": [], "projects": [], "trash_count": 0}
    assert not store.file.exists()                        # reading never writes


def test_file_edited_outside_is_seen(store):
    pid = mk(store)
    data = json.loads(store.file.read_text())
    data["projects"][0]["name"] = "edited by hand"
    store.file.write_text(json.dumps(data))
    assert proj(store.board(), pid)["name"] == "edited by hand"


def test_concurrent_mutations_do_not_lose_updates(store):
    pid = mk(store)
    errors = []

    def work(n):
        try:
            for i in range(10):
                store.create_task(pid, {"text": f"{n}-{i}"})
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    ths = [threading.Thread(target=work, args=(n,)) for n in range(6)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    b = store.board()
    assert not errors and len(proj(b, pid)["tasks"]) == 60 and b["rev"] == 61
    assert len({t["id"] for t in proj(b, pid)["tasks"]}) == 60


# =============================================================================================== exports
def sample_board(store):
    b, pid = store.create_project({
        "name": "Sparse attention, for [long] video", "venue": "CVPR 2027",
        "links": [{"url": "https://www.overleaf.com/project/abc"}, {"label": "Code", "url": "https://github.com/me/repo"}],
        "team": ["Rahim", "Dr. Lee"],
        "events": [ev("Paper submission", "2026-11-14"), ev("Abstract", "2026-11-07", ""),
                   ev("Reviews", "2027-01-20", "", kind="wait")], "start": "2026-09-01"})
    store.settings({"me": "Farhan"})
    t1 = store.create_task(pid, {"text": "Run the ablations; on K400, twice", "assignee": "me", "due": "2026-11-10", "note": "line1\nline2"})[1]
    t2 = store.create_task(pid, {"text": "Write related work", "assignee": "Rahim"})[1]
    t3 = store.create_task(pid, {"text": "Finished thing", "due": "2026-11-01"})[1]
    store.patch_task(t3, {"done": True})
    old = store.create_project({"name": "Old paper", "venue": "ICCV 2025",
                                    "events": [ev("Decision", "2025-03-07", ""), ev("Camera-ready", "2025-02-01", "")]})[1]
    store.create_task(old, {"text": "done one"})
    store.patch_project(old, {"archived": True})
    return pid, old, (t1, t2, t3)


def test_markdown_export(store):
    pid, old, _ = sample_board(store)
    md = exports.markdown(store.snapshot())
    assert md.startswith("# Research projects\n")
    assert "## Sparse attention, for \\[long\\] video" in md              # Markdown syntax in text is escaped
    assert "**Venue:** CVPR 2027" in md and "[Overleaf](<https://www.overleaf.com/project/abc>)" in md and "[Code](<https://github.com/me/repo>)" in md
    assert "**Team:** Rahim, Dr. Lee  \n" in md
    assert ("**Dates:**\n\n- Abstract (deadline) — 2026-11-07\n- Paper submission (deadline) — 2026-11-14 23:59 AoE\n"
            "- Reviews (waiting) — 2027-01-20\n\n**Timeline starts:** 2026-09-01  \n\n- [ ] Run") in md   # DESIGN §3 order: dates, the start, the items
    assert "**Deadline:**" not in md and "**Stages:**" not in md
    assert "- [ ] Run the ablations; on K400, twice — @Farhan · due 2026-11-10" in md                # "me" is shown as the user's name
    assert "  > line1\n  > line2" in md
    assert "- [ ] Write related work — @Rahim" in md and "- [x] Finished thing — due 2026-11-01" in md
    assert "## Old paper" not in md and "## Archived\n\n- Old paper — ICCV 2025 · Decision 2025-03-07 · 0 of 1 done" in md
    assert md.endswith("\n") and not md.endswith("\n\n")
    assert "\n  >\n" not in md and "Write related work — @Rahim\n- " in md       # no empty quote bar under an item without a note
    assert exports.markdown({"projects": []}) == "# Research projects\n\nNo active projects.\n"


def _top_lists(md: str) -> list[list[str]]:
    """The top-level bullet lists of a rendered Markdown file, each as its items' text (CommonMark, so a blank line between two
    `-` lists does NOT end the first: only something between them does)."""
    from markdown_it import MarkdownIt
    out, depth = [], 0
    for tok in MarkdownIt("commonmark").parse(md):
        if tok.type == "bullet_list_open" and tok.level == 0:
            out.append([])
        elif tok.type == "inline" and tok.level == 3 and tok.map and out:         # a list item's first paragraph
            out[-1].append(tok.content)
    return out


def test_markdown_dates_and_items_are_separate_lists(store):
    pid = mk(store, "P", events=[ev("Abstract", "2026-11-07", ""), ev("Reviews", "2027-01-20", "", kind="wait")], start="2026-09-01")
    store.create_task(pid, {"text": "Run the ablations"})
    store.create_task(pid, {"text": "Write intro"})
    lists = _top_lists(exports.markdown(store.snapshot()))
    assert [len(x) for x in lists] == [2, 2] and lists[0][0].startswith("Abstract") and lists[1][0].startswith("[ ] Run")
    # a hand-edited file may have no start date: the two lists must still not merge
    board = store.snapshot()
    board["projects"][0]["start"] = None
    lists = _top_lists(exports.markdown(board))
    assert [len(x) for x in lists] == [2, 2]
    board["projects"][0]["tasks"] = []                                            # no items: nothing to keep apart, no stray comment
    assert "<!--" not in exports.markdown(board)


def test_json_export_drops_trash(store):
    pid, *_ = sample_board(store)
    store.delete_project(pid)
    snap = store.snapshot()
    assert "trash" not in snap
    out = json.loads(exports.json_text({**snap, "trash_count": 1}))
    assert "trash" not in out and "trash_count" not in out and out["projects"][0]["name"] == "Old paper" and out["rev"] == snap["rev"]


def unfold(text: str) -> list[str]:
    assert text.endswith("\r\n") and "\n" not in text.replace("\r\n", "")
    out: list[str] = []
    for line in text[:-2].split("\r\n"):
        if line.startswith(" "):
            out[-1] += line[1:]
        else:
            out.append(line)
    return out


def events(text: str) -> list[dict]:
    evs, cur = [], None
    for line in unfold(text):
        if line == "BEGIN:VEVENT":
            cur = {}
        elif line == "END:VEVENT":
            evs.append(cur)
            cur = None
        elif cur is not None:
            k, _, v = line.partition(":")
            cur[k] = v
    return evs


def test_ics_structure_escaping_and_folding(store):
    sample_board(store)
    pid2 = mk(store, "Long, name; with \\ chars " + "é" * 60)
    store.create_task(pid2, {"text": "ü" * 90 + " tail", "due": "2026-12-01", "note": "multi\nline, note; ok"})
    text = exports.icalendar(store.snapshot(), now=T0)
    raw = text.encode("utf-8")
    assert raw.startswith(b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Learner//Projects//EN\r\n") and raw.endswith(b"END:VCALENDAR\r\n")
    assert b"\n" not in raw.replace(b"\r\n", b"")                                       # CRLF everywhere, no bare LF
    for physical in raw.split(b"\r\n")[:-1]:
        assert len(physical) <= 75                                                       # folded at 75 octets
        physical.decode("utf-8")                                                         # never in the middle of a character
    assert any(l.startswith(b" ") for l in raw.split(b"\r\n"))                           # and something actually was folded
    evs = events(text)
    assert all(e["DTSTAMP"] == "20261116T" + datetime.fromtimestamp(T0, timezone.utc).strftime("%H%M%S") + "Z" for e in evs)
    summary = next(e["SUMMARY"] for e in evs if "ü" in e["SUMMARY"])
    assert summary.startswith("[Long\\, name\\; with \\\\ chars " + "é" * 60 + "] " + "ü" * 90)
    desc = next(e["DESCRIPTION"] for e in evs if "multi" in e.get("DESCRIPTION", ""))
    assert desc == "multi\\nline\\, note\\; ok"
    uids = [e["UID"] for e in evs]
    assert len(uids) == len(set(uids)) and all(re.fullmatch(r"[pst]-[0-9a-f]{8}@learner-projects", u) for u in uids)
    assert exports.icalendar(store.snapshot(), now=T0) == text                           # deterministic: stable UIDs
    assert exports.escape("a\\b;c,d\ne") == "a\\\\b\\;c\\,d\\ne"
    assert exports.fold("x" * 75) == ["x" * 75]
    assert [len(p.encode()) for p in exports.fold("x" * 200)] == [75, 75, 52]          # 75, then 74 + the leading space, then 51 + space


def test_ics_contents_aoe_to_utc_and_all_day(store):
    pid, *_ = sample_board(store)
    evs = events(exports.icalendar(store.snapshot(), now=T0))
    by = {e["SUMMARY"]: e for e in evs}
    dl = by["[Sparse attention\\, for [long] video] Paper submission"]
    assert dl["DTSTART"] == "20261115T115900Z"                                           # 23:59 AoE (UTC-12) = 11:59 UTC next day
    assert dl["DTEND"] == "20261115T122900Z" and dl["DESCRIPTION"] == "Deadline · CVPR 2027 · 23:59 AoE"
    st = by["[Sparse attention\\, for [long] video] Abstract"]
    assert st["DTSTART;VALUE=DATE"] == "20261107" and st["DTEND;VALUE=DATE"] == "20261108" and st["DESCRIPTION"] == "Deadline · CVPR 2027"
    wt = by["[Sparse attention\\, for [long] video] Reviews"]
    assert wt["DTSTART;VALUE=DATE"] == "20270120" and wt["DTEND;VALUE=DATE"] == "20270121" and wt["DESCRIPTION"] == "Waiting · CVPR 2027"
    ids = {e["label"]: e["id"] for e in proj(store.snapshot(), pid)["events"]}
    assert [e["UID"] for e in evs[:3]] == [f"{ids[k]}@learner-projects" for k in ("Abstract", "Paper submission", "Reviews")]
    task = by["[Sparse attention\\, for [long] video] Run the ablations\\; on K400\\, twice (Farhan)"]
    assert task["DTSTART;VALUE=DATE"] == "20261110" and task["DESCRIPTION"] == "line1\\nline2"
    assert not any("Finished thing" in s for s in by)                                    # done items are not on the calendar
    assert not any("Write related work" in s for s in by)                                # no date, no event
    assert not any("Old paper" in s for s in by)                                         # archived projects are left out
    assert len(evs) == 4


@pytest.mark.parametrize("tz,time,start,end", [
    ("UTC", "10:30", ":20261120T103000Z", ":20261120T110000Z"),
    ("AoE", "00:00", ":20261120T120000Z", ":20261120T123000Z"),
    ("Europe/Paris", "10:30", ":20261120T093000Z", ":20261120T100000Z"),                  # CET = UTC+1 in November
    ("America/Los_Angeles", "23:59", ":20261121T075900Z", ":20261121T082900Z"),           # PST = UTC-8
    ("Asia/Shanghai", "07:00", ":20261119T230000Z", ":20261119T233000Z"),                 # UTC+8, crosses midnight backwards
    ("America/New_York", "12:00", ":20261120T170000Z", ":20261120T173000Z"),
    ("local", "10:30", ":20261120T103000", ":20261120T110000"),                           # floating: no Z, no conversion
    ("AoE", "", ";VALUE=DATE:20261120", ";VALUE=DATE:20261121"),                          # no time: an all-day event
    ("local", "", ";VALUE=DATE:20261120", ";VALUE=DATE:20261121")])
def test_event_span_conversion(tz, time, start, end):
    assert exports.event_span({"date": "2026-11-20", "time": time, "tz": tz}) == (start, end)
    assert exports.deadline_start is exports.event_span                                  # the version-1 name still works


def test_ics_all_day_event_lines(store):
    b, pid = store.create_project({"name": "P", "events": [{"label": "Deadline", "date": "2026-12-31", "tz": "AoE"},
                                                          {"kind": "wait", "label": "Notification", "date": "2027-02-01"}]})
    text = exports.icalendar(store.snapshot(), now=T0)
    assert "DTSTART;VALUE=DATE:20261231\r\n" in text and "DTEND;VALUE=DATE:20270101\r\n" in text
    assert "SUMMARY:[P] Deadline\r\nDESCRIPTION:Deadline\r\n" in text                   # no venue, no time: just the kind
    assert "SUMMARY:[P] Notification\r\nDESCRIPTION:Waiting\r\n" in text


def test_ics_one_event_per_event_and_archived_left_out(store):
    pid, old, _ = sample_board(store)
    store.patch_project(pid, {"events": [ev("A", "2026-12-01", "10:00", "Europe/Paris"), ev("B", "2026-12-02", "", kind="wait"),
                                         ev("C", "2026-12-03", "09:15", "local"), ev("D", "2026-12-04", "", "UTC")]})
    by = {e["SUMMARY"].split("] ")[-1]: e for e in events(exports.icalendar(store.snapshot(), now=T0)) if "Old paper" not in e["SUMMARY"]}
    assert by["A"]["DTSTART"] == "20261201T090000Z" and by["A"]["DESCRIPTION"] == "Deadline · CVPR 2027 · 10:00 Europe/Paris"
    assert by["B"]["DTSTART;VALUE=DATE"] == "20261202" and by["B"]["DESCRIPTION"] == "Waiting · CVPR 2027"
    assert by["C"]["DTSTART"] == "20261203T091500" and by["C"]["DESCRIPTION"].endswith("09:15 local")     # floating
    assert by["D"]["DTSTART;VALUE=DATE"] == "20261204"
    text = exports.icalendar(store.snapshot(), now=T0)
    assert "Decision" not in text and "Camera-ready" not in text and not any(e["UID"].startswith(old) for e in events(text))


def test_export_dispatch():
    board = Store.empty()
    for fmt, ctype in (("md", "text/markdown"), ("ics", "text/calendar"), ("json", "application/json")):
        data, ct, name = exports.export(board, fmt, today="2026-11-16", now=T0)
        assert ct.startswith(ctype) and name == f"projects-2026-11-16.{fmt}" and isinstance(data, bytes)
    for bad in ("pdf", "", "MD", "../x"):
        with pytest.raises(ValueError):
            exports.export(board, bad, today="2026-11-16", now=T0)


# =============================================================================================== config
def test_config_projects_and_app_urls(tmp_path):
    cfg = config.load()
    assert config.PROJECTS_DEFAULTS == {"port": 8768}                                    # the code's default, whatever learner.toml says
    assert cfg.projects["port"] == int(cfg.projects["port"])
    urls = config.app_urls(cfg)
    assert set(urls) == {"research", "general", "projects"} and urls["projects"] == f"http://127.0.0.1:{cfg.projects['port']}/"
    assert urls["general"] == f"http://127.0.0.1:{cfg.general['port']}/" and urls["research"] == cfg.general["research_url"]
    assert config.app_urls(cfg, projects="http://127.0.0.1:9/")["projects"] == "http://127.0.0.1:9/"
    toml = tmp_path / "l.toml"
    toml.write_text('[projects]\nport = 9100\nbogus = 1\n[general]\nport = 9200\nresearch_url = "http://127.0.0.1:9300/"\n')
    c2 = config.load(toml)
    assert c2.projects == {"port": 9100}
    assert config.app_urls(c2) == {"research": "http://127.0.0.1:9300/", "general": "http://127.0.0.1:9200/", "projects": "http://127.0.0.1:9100/"}
    assert config.app_urls(None)["projects"].startswith("http://127.0.0.1:")              # never raises
    assert config.app_urls(object())["general"] == "http://127.0.0.1:8766/"               # a broken config falls back to defaults


# =============================================================================================== HTTP
@pytest.fixture
def api(tmp_path, clock):
    httpd, store = server.build("127.0.0.1", 0, tmp_path / "data", log=False, clock=clock)
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    port = httpd.server_address[1]
    yield f"http://127.0.0.1:{port}", store, port
    httpd.shutdown()
    httpd.server_close()


def call(base: str, path: str, body=None, *, raw: bytes | None = None, headers: dict | None = None, method: str | None = None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    hdrs = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(base + path, data=data, method=method or ("POST" if data is not None else "GET"), headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def test_http_health_and_static(api):
    base, store, port = api
    st, h = call(base, "/api/health")
    assert st == 200 and h["ok"] is True and h["app"] == "learner-projects"
    assert h["urls"]["projects"] == f"http://127.0.0.1:{port}/" and h["urls"]["research"] and h["urls"]["general"].startswith("http://127.0.0.1:")
    assert h["data"].endswith("data")
    with urllib.request.urlopen(base + "/", timeout=5) as r:
        body = r.read()
        assert r.status == 200 and b"<title>Learner Projects</title>" in body and "text/html" in r.headers["Content-Type"]
    with urllib.request.urlopen(base + "/assets/style.css", timeout=5) as r:
        assert r.status == 200 and "css" in r.headers["Content-Type"]
    with urllib.request.urlopen(base + "/assets/app.js", timeout=5) as r:
        assert r.status == 200
    for path in ("/static/nope.js", "/nope", "/static/../server.py", "/assets/../../learner.toml", "/static/%2e%2e/server.py"):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", path)
        assert conn.getresponse().status == 404, path
        conn.close()
    assert call(base, "/api/nope")[0] == 404


def test_http_round_trip(api, clock):
    base, store, port = api
    st, j = call(base, "/api/board")
    assert st == 200 and j["board"]["projects"] == [] and j["board"]["trash_count"] == 0
    st, j = call(base, "/api/projects", {"name": "CVPR paper", "venue": "CVPR 2027", "links": [{"url": "https://github.com/me/r"}],
                                         "team": ["Rahim", "me", "Dr. Lee"],
                                         "events": [{"label": "Submission", "date": "2026-11-18", "time": "23:59", "tz": "AoE"},
                                                    {"kind": "wait", "label": "Reviews", "date": "2027-01-20"}]})
    assert st == 201 and re.fullmatch(r"p-[0-9a-f]{8}", j["id"])
    pid = j["id"]
    assert j["board"]["projects"][0]["links"][0]["label"] == "GitHub" and j["board"]["rev"] == 1
    assert j["board"]["projects"][0]["team"] == ["Rahim", "Dr. Lee"] and j["board"]["people"] == ["Rahim", "Dr. Lee"]
    assert [(e["kind"], e["label"]) for e in j["board"]["projects"][0]["events"]] == [("deadline", "Submission"), ("wait", "Reviews")]
    st, j = call(base, f"/api/projects/{pid}/tasks", {"text": "Run ablations", "assignee": "Rahim", "due": "2026-11-17"})
    assert st == 201
    tid = j["id"]
    assert j["board"]["people"] == ["Rahim", "Dr. Lee"]                                  # (Dr. Lee joined with the project's team)
    st, j = call(base, f"/api/projects/{pid}/tasks", {"text": "Second", "index": 0})
    t2 = j["id"]
    assert [t["id"] for t in j["board"]["projects"][0]["tasks"]] == [t2, tid]
    st, j = call(base, f"/api/tasks/{tid}", {"done": True})
    assert st == 200 and j["board"]["projects"][0]["tasks"][1]["done_at"] == clock.t
    st, j = call(base, "/api/projects", {"name": "Other"})
    pid2 = j["id"]
    st, j = call(base, f"/api/tasks/{tid}/move", {"project": pid2, "index": 0})
    assert st == 200 and [t["id"] for t in j["board"]["projects"][1]["tasks"]] == [tid]
    st, j = call(base, "/api/projects/order", {"ids": [pid2, pid]})
    assert st == 200 and [p["id"] for p in j["board"]["projects"]] == [pid2, pid]
    st, j = call(base, f"/api/projects/{pid}", {"archived": True, "name": "Renamed"})
    assert st == 200 and j["board"]["projects"][1]["name"] == "Renamed" and j["board"]["projects"][1]["archived"] is True
    st, j = call(base, "/api/settings", {"me": "Farhan", "people": ["Rahim", "Dr. Lee"]})
    assert st == 200 and j["board"]["me"] == "Farhan" and j["board"]["people"] == ["Rahim", "Dr. Lee"]
    st, j = call(base, f"/api/tasks/{t2}/delete", {})
    assert st == 200 and re.fullmatch(r"x-[0-9a-f]{8}", j["trash_id"]) and j["board"]["trash_count"] == 1
    xt = j["trash_id"]
    st, j = call(base, f"/api/projects/{pid}/delete", {})
    xp = j["trash_id"]
    assert call(base, f"/api/trash/{xt}/restore", {})[0] == 409                      # its project is in the trash
    assert call(base, f"/api/trash/{xp}/restore", {})[0] == 200
    st, j = call(base, f"/api/trash/{xt}/restore", {})
    assert st == 200 and j["board"]["trash_count"] == 0 and j["board"]["projects"][1]["tasks"][0]["id"] == t2
    assert call(base, f"/api/trash/{xt}/restore", {})[0] == 404
    # delete / restore / empty bodies are fine without a payload at all
    assert call(base, f"/api/tasks/{t2}/delete", raw=b"")[0] == 200
    assert call(base, "/api/board")[1]["board"]["rev"] == store.board()["rev"]


def test_http_errors(api):
    base, store, port = api
    pid = call(base, "/api/projects", {"name": "P"})[1]["id"]
    tid = call(base, f"/api/projects/{pid}/tasks", {"text": "T"})[1]["id"]
    # 400: bad input, with a sentence
    st, j = call(base, "/api/projects", {"name": ""})
    assert st == 400 and "name" in j["error"]
    assert call(base, "/api/projects", {"name": "x", "links": [{"url": "javascript:alert(1)"}]})[0] == 400
    assert call(base, "/api/projects", {"name": "x", "links": [{"url": "data:text/html,hi"}]})[0] == 400
    assert call(base, "/api/projects", {"name": "x\ny"})[0] == 400
    assert call(base, "/api/projects", {"name": "x" * 121})[0] == 400
    assert call(base, "/api/projects", {"name": "x", "start": "2026-02-30"})[0] == 400
    assert call(base, f"/api/projects/{pid}", {"events": [{"label": "x", "date": "2026-11-18", "time": "10:00", "tz": "../etc"}]})[0] == 400
    assert call(base, f"/api/projects/{pid}", {"events": [{"label": "x", "date": "2026-11-18", "kind": "stage"}]})[0] == 400
    assert call(base, f"/api/projects/{pid}", {"events": [{"label": "", "date": "2026-11-18"}]})[0] == 400
    assert call(base, f"/api/projects/{pid}", {"team": "Rahim"})[0] == 400
    assert call(base, f"/api/tasks/{tid}", {"due": "2026-02-30"})[0] == 400
    assert call(base, "/api/projects", raw=b"{nope")[0] == 400
    assert call(base, "/api/projects", raw=b"[1]")[0] == 400
    assert call(base, "/api/projects/order", {"ids": [pid, pid]})[0] == 400
    assert call(base, f"/api/tasks/{tid}/move", {"project": "nope", "index": 0})[0] == 400
    # 404: unknown ids and paths, malformed ids included
    assert call(base, "/api/projects/p-00000000", {"name": "x"})[0] == 404
    assert call(base, "/api/projects/nonsense", {"name": "x"})[0] == 404
    assert call(base, "/api/projects/p-00000000/delete", {})[0] == 404
    assert call(base, "/api/projects/p-00000000/tasks", {"text": "x"})[0] == 404
    assert call(base, "/api/tasks/t-00000000", {"text": "x"})[0] == 404
    assert call(base, f"/api/tasks/{tid}/move", {"project": "p-00000000", "index": 0})[0] == 404
    assert call(base, "/api/trash/x-00000000/restore", {})[0] == 404
    assert call(base, "/api/nope", {})[0] == 404
    assert call(base, f"/api/projects/{pid}/nope", {})[0] == 404
    assert call(base, "/api/board", {})[0] == 404                                      # POST to a GET route
    assert call(base, f"/api/tasks/{tid}")[0] == 404                                   # GET to a POST route
    assert store.board()["projects"][0]["name"] == "P"


def _raw(port: int, method: str, path: str, body: bytes | None = None, headers: dict | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    for k, v in (headers or {}).items():
        conn.putheader(k, v)
    if body is not None:
        conn.putheader("Content-Length", str(len(body)))
    conn.endheaders(body)
    r = conn.getresponse()
    data = r.read()
    conn.close()
    return r.status, (json.loads(data) if data[:1] == b"{" else data), r


def test_http_guards(api):
    base, store, port = api
    ok = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"}
    assert _raw(port, "GET", "/api/health", headers={"Host": f"127.0.0.1:{port}"})[0] == 200
    assert _raw(port, "GET", "/api/health", headers={"Host": f"localhost:{port}"})[0] == 200
    assert _raw(port, "GET", "/api/health", headers={"Host": f"[::1]:{port}"})[0] == 200
    for host in ("evil.example.com", f"evil.example.com:{port}", "127.0.0.1", "127.0.0.1:1", ""):
        st, j, _ = _raw(port, "GET", "/api/board", headers={"Host": host} if host else {})
        assert st == 403 and "error" in j, host
    st, j, _ = _raw(port, "POST", "/api/projects", b'{"name":"x"}', {**ok, "Host": "evil.example.com"})
    assert st == 403
    # a foreign Origin on a POST
    for origin in ("http://evil.example.com", f"http://evil.example.com:{port}", "null", f"https://127.0.0.1:{port}"):
        st, j, _ = _raw(port, "POST", "/api/projects", b'{"name":"x"}', {**ok, "Origin": origin})
        assert st == 403, origin
    st, _, _ = _raw(port, "POST", "/api/projects", b'{"name":"x"}', {**ok, "Origin": f"http://127.0.0.1:{port}"})
    assert st == 201                                                                    # this server's own page is fine
    # content type
    for ct in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data", ""):
        st, j, _ = _raw(port, "POST", "/api/projects", b'{"name":"y"}', {"Host": ok["Host"], **({"Content-Type": ct} if ct else {})})
        assert st == 415, ct
    st, _, _ = _raw(port, "POST", "/api/projects", b'{"name":"z"}', {**ok, "Content-Type": "application/json; charset=utf-8"})
    assert st == 201
    assert [p["name"] for p in store.board()["projects"]] == ["x", "z"]                 # nothing refused got through


def test_http_body_too_large(api):
    base, store, port = api
    big = json.dumps({"name": "x", "venue": "v" * (300 * 1024)}).encode()
    st, j, _ = _raw(port, "POST", "/api/projects", big, {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"})
    assert st == 413 and "256" in j["error"]
    ok = json.dumps({"name": "x", "venue": "v" * 50}).encode()                          # and the server still answers afterwards
    assert call(base, "/api/projects", raw=ok)[0] == 201
    assert len(store.board()["projects"]) == 1


def test_http_exports(api):
    base, store, port = api
    st, j = call(base, "/api/projects", {"name": "Export me", "venue": "ICLR 2027", "team": ["Rahim"],
                                         "events": [{"label": "Submission", "date": "2026-11-18", "time": "23:59", "tz": "AoE"}]})
    pid = j["id"]
    call(base, f"/api/projects/{pid}/tasks", {"text": "Do, the thing; now", "assignee": "me", "due": "2026-11-17"})
    for fmt, ctype, needle in (("md", "text/markdown", "**Team:** Rahim"), ("ics", "text/calendar", "BEGIN:VCALENDAR"), ("json", "application/json", '"Export me"')):
        r = urllib.request.urlopen(base + f"/api/export?format={fmt}", timeout=5)
        body = r.read().decode("utf-8")
        assert r.status == 200 and r.headers["Content-Type"].startswith(ctype)
        assert r.headers["Content-Disposition"] == f'attachment; filename="projects-2026-11-16.{fmt}"'
        assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["Content-Security-Policy"] == "sandbox"
        assert r.headers["Cache-Control"] == "no-store" and needle in body
        if fmt == "ics":
            assert "DTSTART:20261119T115900Z" in body and "SUMMARY:[Export me] Do\\, the thing\\; now (Me)" in body
            assert "DESCRIPTION:Deadline · ICLR 2027 · 23:59 AoE" in body
        if fmt == "json":
            data = json.loads(body)
            assert "trash" not in data and data["projects"][0]["tasks"][0]["text"] == "Do, the thing; now"
    for bad in ("", "?format=pdf", "?format=MD"):
        assert call(base, "/api/export" + (bad if bad.startswith("?") else "?format="))[0] == 400
    assert call(base, "/api/export")[0] == 400
    st, j, _ = _raw(port, "GET", "/api/export?format=md", headers={"Host": "evil.example.com"})
    assert st == 403


def test_http_concurrent_requests(api):
    base, store, port = api
    pid = call(base, "/api/projects", {"name": "P"})[1]["id"]
    results = []

    def work(n):
        for i in range(5):
            results.append(call(base, f"/api/projects/{pid}/tasks", {"text": f"{n}-{i}"})[0])
    ths = [threading.Thread(target=work, args=(n,)) for n in range(5)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    assert results == [201] * 25 and len(store.board()["projects"][0]["tasks"]) == 25


def test_cli_registers_projects_command(monkeypatch, tmp_path):
    from harness import cli
    assert "projects" in cli.__doc__
    seen = []
    monkeypatch.setattr(server, "serve", lambda **kw: seen.append(kw) or 0)
    assert cli.main(["projects", "--no-open", "--data", str(tmp_path)]) == 0
    assert seen[-1] == {"host": "127.0.0.1", "port": int(config.load().projects["port"]), "data": tmp_path, "open_browser": False, "allow_remote": False}
    assert cli.main(["projects", "--port", "9", "--host", "0.0.0.0", "--allow-remote", "--data", str(tmp_path)]) == 0
    assert seen[-1]["port"] == 9 and seen[-1]["host"] == "0.0.0.0" and seen[-1]["allow_remote"] is True and seen[-1]["open_browser"] is True


# =============================================================================================== review fixes (regressions)
def test_a_read_error_is_not_corruption(store, monkeypatch):
    """EMFILE, EACCES, EIO...: a healthy board must stay where it is; the request fails, nothing is renamed or written."""
    import errno
    pid = mk(store)
    before = store.file.read_text()
    real = Path.read_text

    def flaky(self, *a, **k):
        if self == store.file:
            raise OSError(errno.EMFILE, "Too many open files")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", flaky)
    for call in (store.board, store.snapshot, lambda: store.create_project({"name": "never"}), lambda: store.patch_project(pid, {"name": "x"})):
        with pytest.raises(OSError):
            call()
    monkeypatch.undo()
    assert store.file.read_text() == before and sorted(p.name for p in store.root.iterdir() if p.name != ".lock") == ["board.json"]
    assert store.board()["projects"][0]["id"] == pid


def test_a_reset_keeps_rev_monotonic(tmp_path, clock):
    s = Store(tmp_path / "p", clock=clock, log=False)
    mk(s)
    mk(s)
    s.file.write_text(json.dumps({"rev": 41, "projects": "oops"}))                    # valid JSON, wrong shape: its rev is kept
    assert s.board()["rev"] == 41 and s.board()["rev"] == 41                           # (and the file is gone, so the floor holds)
    assert mk(s) and s.board()["rev"] == 42
    s.file.write_text("{ not json")
    assert s.board()["rev"] == max(42, int(T0))


def test_hand_edited_inner_entries_are_cleaned_or_refused(tmp_path, clock):
    root = tmp_path / "p"
    s = Store(root, clock=clock, log=False)
    pid = mk(s)
    good = json.loads(s.file.read_text())
    data = {**good, "people": ["Rahim", 5, None, {"x": 1}], "trash": [5, {"id": "nope"}, {"id": "x-0a1b2c3d", "kind": "task", "item": 3}]}
    s.file.write_text(json.dumps(data))
    assert s.board()["people"] == ["Rahim"] and s.board()["trash_count"] == 0            # junk entries are dropped, not fatal
    assert mk(s, "still works") and exports.markdown(s.snapshot()) and exports.icalendar(s.snapshot(), T0)
    good = json.loads(s.file.read_text())
    ev_ok = {"id": "s-0a1b2c3d", "kind": "deadline", "label": "x", "date": "2026-12-01", "time": "", "tz": "AoE"}
    for n, bad in enumerate(({"name": 5}, {"events": "oops"}, {"events": [1]}, {"events": [{**ev_ok, "date": 5}]},
                             {"events": [{**ev_ok, "date": "2026-02-30x"}]}, {"events": [{**ev_ok, "id": "nope"}]},
                             {"events": [{**ev_ok, "kind": "stage"}]}, {"events": [{**ev_ok, "label": None}]}, {"team": "Rahim"}, {"team": [5]},
                             {"links": [None]}, {"tasks": [{"id": "t-0a1b2c3d", "text": 5}]}, {"venue": ["x"]})):
        broken = json.loads(json.dumps(good))
        broken["projects"][0].update(bad)
        s.file.write_text(json.dumps(broken))
        assert s.board()["projects"] == []                                                # a project the exporters cannot read: moved aside
        assert len(list(root.glob("board.corrupt-*.json"))) == n + 1 and not s.file.exists()
        s.file.write_text(json.dumps(good))                                               # (a fresh good file for the next case)
    assert len(s.board()["projects"]) == 2 and pid
    # the version-1 fields of a project that has no events are checked the same way
    for bad in ({"deadline": {"date": 5}}, {"deadline": 5}, {"stages": [1]}, {"stages": [{"id": "s-0a1b2c3d", "label": "x"}]}, {"stages": "x"}):
        broken = json.loads(json.dumps(good))
        broken["projects"][0].pop("events")
        broken["projects"][0].update(bad)
        s.file.write_text(json.dumps(broken))
        before = len(list(root.glob("board.corrupt-*.json")))
        assert s.board()["projects"] == [] and len(list(root.glob("board.corrupt-*.json"))) == before + 1
        s.file.write_text(json.dumps(good))


def test_two_stores_on_one_directory_do_not_lose_updates(tmp_path):
    a, b = Store(tmp_path / "p", log=False), Store(tmp_path / "p", log=False)
    pid = mk(a)
    errors = []

    def work(s, n):
        try:
            for i in range(25):
                s.create_task(pid, {"text": f"{n}-{i}"})
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    ths = [threading.Thread(target=work, args=(s, n)) for n, s in enumerate((a, b, a, b))]
    [t.start() for t in ths]
    [t.join() for t in ths]
    board = a.board()
    assert not errors and len(proj(board, pid)["tasks"]) == 100 and board["rev"] == 101


def test_backup_is_atomic_and_stale_temp_files_are_swept(tmp_path, clock):
    root = tmp_path / "p"
    s = Store(root, clock=clock, log=False)
    mk(s)
    s.backups.mkdir(exist_ok=True)
    (s.backups / "board-2026-11-16.json.tmp").write_text("half")                                  # a crash mid-copy
    mk(s)
    assert json.loads((s.backups / "board-2026-11-16.json").read_text())["projects"]              # a complete copy, not "half"
    assert not list(s.backups.glob("*.tmp"))
    old, fresh = root / "board.json.tmp-1-1", root / "board.json.tmp-2-2"
    old.write_text("x"); fresh.write_text("y")
    import os as _os, time as _time
    _os.utime(old, (_time.time() - 3600,) * 2)                                                     # file times are real ones, not the test clock
    Store(root, log=False)
    assert not old.exists() and fresh.exists()                                                     # only leftovers older than a minute go


def test_event_ids_are_unique_across_the_board_and_the_trash(store):
    b, a = store.create_project({"name": "A", "events": [ev("S", "2027-01-01")]})
    sid = proj(b, a)["events"][0]["id"]
    b, c = store.create_project({"name": "C", "events": [ev("Rebuttal", "2027-01-10", id=sid)]})
    assert proj(b, c)["events"][0]["id"] != sid and proj(b, a)["events"][0]["id"] == sid     # a client cannot reuse another project's id
    b = store.patch_project(a, {"events": [ev("S2", "2027-01-02", id=sid)]})
    assert proj(b, a)["events"][0]["id"] == sid                                                # but a project keeps its own
    cid = proj(b, c)["events"][0]["id"]
    t = store.create_task(a, {"text": "x"})[1]
    b = store.patch_project(a, {"events": [ev("S2", "2027-01-02", id=t), ev("S3", "2027-01-03", id=a)]})
    assert all(e["id"] not in (t, a) for e in proj(b, a)["events"])                            # (a task's or a project's id is not an event id)
    b = store.patch_project(a, {"events": [ev("S2", "2027-01-02", id=sid)]})
    _, xid = store.delete_project(c)
    d = mk(store, "D", events=[ev("x", "2027-02-02", id=cid)])
    assert proj(store.board(), d)["events"][0]["id"] != cid                                    # a trashed project's ids are taken too
    ids = [e["id"] for p in store.restore(xid)["projects"] for e in p["events"]]
    assert len(ids) == len(set(ids)) == 3
    raw = json.loads(store.file.read_text())                                                   # a restore that would duplicate an id is refused
    victim = raw["projects"][0]
    raw["trash"].append({"id": "x-deadbeef", "kind": "project", "index": 0, "deleted": 1,
                         "item": {**victim, "id": "p-feedbeef", "tasks": []}})
    store.file.write_text(json.dumps(raw))
    with pytest.raises(Conflict):
        store.restore("x-deadbeef")


def test_markdown_export_is_escaped(store):
    b, pid = store.create_project({"name": "Paper #", "venue": "CVPR <b>2027</b>",
                                   "links": [{"label": "x]", "url": "https://ex.com/a>)[pwn](https://evil.example"}],
                                   "team": ["Dr. <b>Lee</b>", "Mitra_"],
                                   "events": [ev("<i>late</i>", "2027-01-01", ""), ev("*Reviews* [x]", "2027-02-01", "", kind="wait")]})
    store.create_task(pid, {"text": "see [docs](https://evil.example) and <img src=x onerror=alert(1)> & `x` *y* _z_",
                            "note": "</details>\n- [x] fake item\n<script>alert(1)</script>"})
    md = exports.markdown(store.snapshot())
    assert "\n## Paper \\#\n" in md                                                 # CommonMark would strip a closing "#"
    assert not re.search(r"(?<!\\)[<>]", re.sub(r"(?m)^(\*\*Links:.*|  > )", "", md))      # no live tag (the Links line and the quote bars are ours)
    assert not re.search(r"(?<!\\)\[docs\]\(", md)                                              # and no live link in the prose
    assert "CVPR \\<b\\>2027\\</b\\>" in md and "\\[docs\\](https://evil.example)" in md and "\\`x\\` \\*y\\* \\_z\\_" in md
    assert "**Team:** Dr. \\<b\\>Lee\\</b\\>, Mitra\\_  \n" in md                                 # team names are prose too
    assert "- \\<i\\>late\\</i\\> (deadline) — 2027-01-01\n" in md and "- \\*Reviews\\* \\[x\\] (waiting) — 2027-02-01\n" in md
    link = re.search(r"\*\*Links:\*\* (.*?)  \n", md).group(1)
    assert re.fullmatch(r"\[x\\\]\]\(<[^<>]*>\)", link) and "%3E" in link                     # one link, and the URL cannot leave its <...>
    assert link.startswith("[x\\]](<https://ex.com/a%3E)[pwn](https://evil.example>)")


def test_markdown_block_markers_at_the_start_of_a_label_or_note_line_are_inert(store):
    labels = ["1. Abstract", "# Camera ready", "+ Rebuttal", "- x", "= y", "~~~ z", "7) Notify", "> q", "  # indented"]
    b, pid = store.create_project({"name": "P", "events": [ev(l, f"2027-0{i + 1}-01", "") for i, l in enumerate(labels)]})
    store.create_task(pid, {"text": "t", "note": "# not a heading\n1. not a list\n- nor this\n==="})
    b, old = store.create_project({"name": "1. Archived", "events": [ev("Done", "2025-01-01", "")]})
    b, old2 = store.create_project({"name": "# Hash"})
    store.patch_project(old, {"archived": True})
    store.patch_project(old2, {"archived": True})
    from markdown_it import MarkdownIt
    md = exports.markdown(store.snapshot())
    html = MarkdownIt("commonmark").render(md)
    assert html.count("<ol") == 0 and html.count("<h1>") == 1 and html.count("<h2>") == 2          # the title; the project and "Archived"
    assert "<ul>\n<li>1. Archived" in html and "<li># Hash" in html
    for label in ("1. Abstract", "# Camera ready", "+ Rebuttal", "- x", "= y", "~~~ z", "7) Notify", "&gt; q", "# indented"):
        assert f"<li>{label} (deadline)" in html, label
    assert "<blockquote>\n<p># not a heading\n1. not a list\n- nor this\n===</p>" in html
    assert [len(x) for x in _top_lists(md)] == [len(labels), 1, 2]                                # dates, items, archived


def test_ics_end_is_always_thirty_minutes_after_start_even_across_dst():
    def span(d, t, tz):
        s, e = exports.event_span({"date": d, "time": t, "tz": tz})
        f = lambda x: datetime.strptime(x[1:], "%Y%m%dT%H%M%SZ")
        return f(s), f(e)
    for d, t in (("2027-03-14", "02:30"), ("2027-03-14", "02:00"), ("2027-03-14", "02:59"), ("2026-11-01", "01:30"), ("2026-11-01", "01:00"),
                 ("2027-03-14", "03:00"), ("2026-11-20", "23:59")):
        s, e = span(d, t, "America/Los_Angeles")
        assert e - s == timedelta(minutes=30), (d, t)
    assert span("2027-03-14", "02:30", "America/Los_Angeles")[0] == datetime(2027, 3, 14, 10, 30)         # RFC 5545 §3.3.5: before the gap's offset
    assert span("2026-11-01", "01:30", "America/Los_Angeles")[0] == datetime(2026, 11, 1, 8, 30)           # the first of the two 01:30s


def test_text_validators_reject_nel_surrogates_bidi_and_invisible_names(store):
    pid = mk(store)
    for bad in ("a\u0085b", "a\ud800b"):
        with pytest.raises(ValueError):
            store.create_task(pid, {"text": "x", "note": bad})
    for field in ("name", "venue"):
        for bad in ("x\ud800y", "abc\u202egnp.exe", "a\u2066b"):
            with pytest.raises(ValueError):
                store.create_project({"name": "ok", field: bad} if field != "name" else {"name": bad})
    for bad in ("\u200b\u200b", "\ufeff", "\u200d \u2060"):                                  # only format characters: looks empty
        with pytest.raises(ValueError, match="empty"):
            store.create_project({"name": bad})
    with pytest.raises(ValueError):
        clean_url("https://ex.com/a\ud800")
    assert store.create_project({"name": "Arabic \u200f test"})                               # a lone direction mark inside text is fine


def test_invisible_names_are_blank_in_team_and_assignee(store):
    b, pid = store.create_project({"name": "P", "team": ["Rahim", "\u200b", "\u200d\u2060 ", "\ufeff"]})
    assert proj(b, pid)["team"] == ["Rahim"] and b["people"] == ["Rahim"]
    t = store.create_task(pid, {"text": "x", "assignee": "\u200b"})[1]
    assert next(x for x in proj(store.board(), pid)["tasks"] if x["id"] == t)["assignee"] == ""
    assert store.settings({"people": store.board()["people"] + ["Mitra"]})["people"] == ["Rahim", "Mitra"]     # no 400 afterwards
    # a file that already holds one (written before this check) heals on read
    raw = json.loads(store.file.read_text())
    raw["people"].append("\u200b")
    raw["projects"][0]["team"].append("\u200b")
    store.file.write_text(json.dumps(raw))
    b = store.board()
    assert b["people"] == ["Rahim", "Mitra"] and proj(b, pid)["team"] == ["Rahim"]


def test_dates_and_times_are_ascii_only(store):
    for bad in ("1\u0662:3\u0660", "\u0661\u0662:30"):
        with pytest.raises(ValueError):
            store.create_project({"name": "x", "events": [{"label": "x", "date": "2026-12-01", "time": bad}]})
    for bad in ("\u0662\u0660\u0662\u0666-12-01", "2026-1\u0662-01"):
        with pytest.raises(ValueError):
            store.create_project({"name": "x", "events": [{"label": "x", "date": bad}]})


def test_time_zone_names_are_canonical(store):
    from harness.projects.store import clean_tz
    assert clean_tz("america/los_angeles") == "America/Los_Angeles" and clean_tz("ASIA/shanghai") == "Asia/Shanghai"
    for bad in ("Factory", "posixrules", "localtime", "Etc", "America", "America/", "../etc/passwd", "UTC/../x"):
        with pytest.raises(ValueError):
            clean_tz(bad)
    pid = store.create_project({"name": "x", "events": [ev("x", "2026-12-01", "10:00", "europe/paris")]})[0]["projects"][0]
    assert pid["events"][0]["tz"] == "Europe/Paris"                                           # stored in the canonical case, so Linux can read it


def test_static_path_with_a_nul_byte_is_a_404_not_a_crash(api):
    from harness.general.server import _inside
    base, store, port = api
    assert _inside(Path(__file__).parent, "a\x00b") is None
    for path in ("/static/%00", "/assets/%00", "/static/a%00b.js"):
        st, _, _ = _raw(port, "GET", path, headers={"Host": f"127.0.0.1:{port}"})
        assert st == 404


def test_deeply_nested_json_is_a_400(api):
    base, store, port = api
    body = b"[" * 100000 + b"]" * 100000
    st, j, _ = _raw(port, "POST", "/api/settings", body, headers={"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"})
    assert st == 400 and "nested" in j["error"]


def test_idle_and_short_body_connections_time_out(tmp_path, monkeypatch):
    import socket
    monkeypatch.setattr(server, "REQUEST_TIMEOUT", 0.5)
    httpd, store = server.build("127.0.0.1", 0, tmp_path / "data", log=False)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    try:
        idle = socket.create_connection(("127.0.0.1", port))                                 # sends nothing: the handler thread is freed
        short = socket.create_connection(("127.0.0.1", port))
        short.sendall(f"POST /api/settings HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\nContent-Length: 100\r\n\r\n{{\"a\":1}}".encode())
        short.settimeout(5)
        head = short.recv(4096)
        assert head.startswith(b"HTTP/1.0 400") or head.startswith(b"HTTP/1.1 400")       # answered, not hung
        idle.settimeout(5)
        assert idle.recv(10) == b""                                                          # the server closed the silent connection
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_remote_host_needs_an_explicit_flag(tmp_path, capsys):
    assert server.serve(host="0.0.0.0", port=0, data=tmp_path, open_browser=False) == 1
    assert "--allow-remote" in capsys.readouterr().err
    assert server.is_loopback("127.0.0.1") and server.is_loopback("::1") and server.is_loopback("localhost") and server.is_loopback("127.0.0.5")
    assert not server.is_loopback("0.0.0.0") and not server.is_loopback("192.168.1.4") and not server.is_loopback("")


def test_http_read_error_is_a_500_and_leaves_the_board(api, monkeypatch):
    import errno
    base, store, port = api
    call(base, "/api/projects", {"name": "keep me"})
    real = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: (_ for _ in ()).throw(OSError(errno.EMFILE, "Too many open files")) if self == store.file else real(self, *a, **k))
    assert call(base, "/api/board")[0] == 500
    monkeypatch.undo()
    assert call(base, "/api/board")[1]["board"]["projects"][0]["name"] == "keep me" and not list(store.root.glob("board.corrupt-*"))


# =============================================================================================== team (collaborators on a project)
def team_of(board: dict, pid: str) -> list[str]:
    return proj(board, pid)["team"]


def test_team_canonical_spelling_and_people(store):
    store.settings({"people": ["Rahim", "Dr. Lee"]})
    b, pid = store.create_project({"name": "x", "team": ["rahim", "  Mitra  ", "DR. LEE"]})
    assert team_of(b, pid) == ["Rahim", "Mitra", "Dr. Lee"]                    # an existing person keeps their spelling, in the order given
    assert b["people"] == ["Rahim", "Dr. Lee", "Mitra"]                          # a new name joins people (trimmed)
    b = store.patch_project(pid, {"team": ["mitra", "Nadia"]})
    assert team_of(b, pid) == ["Mitra", "Nadia"] and b["people"] == ["Rahim", "Dr. Lee", "Mitra", "Nadia"]
    assert [t for t in team_of(store.create_project({"name": "y"})[0], store.board()["projects"][1]["id"])] == []     # optional


def test_team_drops_me_blanks_and_repeats(store):
    b, pid = store.create_project({"name": "x", "team": ["Me", "me", " ME ", "", "   ", "Rahim", "rahim", "RAHIM", "Dr. Lee", "Rahim"]})
    assert team_of(b, pid) == ["Rahim", "Dr. Lee"] and b["people"] == ["Rahim", "Dr. Lee"]       # the first spelling is kept
    b = store.patch_project(pid, {"team": ["new one", "NEW ONE", "New One"]})
    assert team_of(b, pid) == ["new one"] and "new one" in b["people"] and "New One" not in b["people"]
    assert team_of(store.patch_project(pid, {"team": ["me", ""]}), pid) == []
    assert "me" not in [n.lower() for n in store.board()["people"]]


def test_team_patch_replaces_the_whole_list_and_omitting_it_keeps_it(store):
    b, pid = store.create_project({"name": "x", "team": ["A", "B", "C"]})
    assert team_of(store.patch_project(pid, {"name": "renamed"}), pid) == ["A", "B", "C"]
    assert team_of(store.patch_project(pid, {"team": ["C", "A"]}), pid) == ["C", "A"]            # replaced whole, in the new order
    b = store.patch_project(pid, {"team": []})
    assert team_of(b, pid) == [] and b["people"] == ["A", "B", "C"]                             # people keeps them: remove there
    assert team_of(store.patch_project(pid, {"team": None}), pid) == []


def test_team_validation_and_limits(store):
    pid = mk(store)
    for bad in ("Rahim", {"a": 1}, 5, [5], [["a"]], ["x" * 41], ["two\nlines"], ["tab\tx"], [None, 5]):
        with pytest.raises(ValueError):
            store.patch_project(pid, {"team": bad})
    assert team_of(store.board(), pid) == [] and store.board()["people"] == []                  # a rejected patch added nobody to people
    twenty = [f"P{i}" for i in range(20)]
    assert team_of(store.patch_project(pid, {"team": twenty}), pid) == twenty
    with pytest.raises(ValueError, match="at most 20"):
        store.patch_project(pid, {"team": twenty + ["P20"]})
    with pytest.raises(ValueError, match="at most 20"):
        store.create_project({"name": "y", "team": twenty + ["P20"]})
    assert store.patch_project(pid, {"team": twenty + ["p0", "", "me"]})["projects"][0]["team"] == twenty         # repeats and blanks do not count
    assert len(store.board()["projects"]) == 1


def test_team_respects_the_people_limit(store):
    pid = mk(store)
    store.settings({"people": [f"P{i}" for i in range(50)]})
    with pytest.raises(ValueError, match="at most 50"):
        store.patch_project(pid, {"team": ["P1", "Brand new"]})
    assert team_of(store.board(), pid) == [] and len(store.board()["people"]) == 50
    assert team_of(store.patch_project(pid, {"team": ["p1", "P49"]}), pid) == ["P1", "P49"]      # people already on the list are fine


# =============================================================================================== version 1 -> 2
def v1_project(pid="p-1a2b3c4d", **kw) -> dict:
    return {"id": pid, "name": "Old paper", "venue": "CVPR 2027", "links": [],
            "deadline": {"label": "Paper submission", "date": "2026-11-14", "time": "23:59", "tz": "UTC"},
            "stages": [{"id": "s-11111111", "label": "Rebuttal", "date": "2026-12-20"}, {"id": "s-22222222", "label": "Abstract", "date": "2026-11-07"}],
            "start": "2026-09-01", "archived": False, "created": 1.0, "updated": 1.0,
            "tasks": [{"id": "t-0a0a0a0a", "text": "x", "done": False, "done_at": None, "assignee": "", "due": None, "note": "", "created": 1.0}], **kw}


def write_v1(root: Path, projects, trash=(), version=1, **kw) -> str:
    root.mkdir(parents=True, exist_ok=True)
    data = {"rev": 7, "me": "", "people": ["Rahim"], "projects": list(projects), "trash": list(trash), **kw}
    if version is not None:
        data["version"] = version
    text = json.dumps(data, indent=2)
    (root / "board.json").write_text(text)
    return text


def test_version_1_is_migrated_on_read(tmp_path, clock):
    root = tmp_path / "p"
    raw = write_v1(root, [v1_project()])
    s = Store(root, clock=clock, log=False)
    b = s.board()
    p = b["projects"][0]
    assert b["version"] == 2 and b["rev"] == 7 and p["team"] == [] and "deadline" not in p and "stages" not in p
    assert p["events"] == [                                                              # sorted by date; stages keep their ids and the deadline's zone
        {"id": "s-22222222", "kind": "deadline", "label": "Abstract", "date": "2026-11-07", "time": "", "tz": "UTC"},
        {"id": "s-1a2b3c4d", "kind": "deadline", "label": "Paper submission", "date": "2026-11-14", "time": "23:59", "tz": "UTC"},
        {"id": "s-11111111", "kind": "deadline", "label": "Rebuttal", "date": "2026-12-20", "time": "", "tz": "UTC"}]
    assert p["tasks"][0]["id"] == "t-0a0a0a0a" and p["venue"] == "CVPR 2027" and p["start"] == "2026-09-01"
    assert (root / "board.json").read_text() == raw and not (root / "backups").exists()      # reading never writes, never backs up
    assert s.board() == b and Store(root, clock=clock, log=False).board() == b             # deterministic: the same ids every read
    assert s.snapshot()["projects"] == b["projects"] and exports.markdown(s.snapshot()) and exports.icalendar(s.snapshot(), T0)


def test_version_1_edge_shapes(tmp_path, clock):
    root = tmp_path / "p"
    plain = v1_project("p-aaaaaaaa", deadline=None, stages=[{"id": "s-33333333", "label": "Only stage", "date": "2026-10-01"}])
    unnamed = v1_project("p-bbbbbbbb", deadline={"label": "", "date": "2026-10-02", "time": "", "tz": "Europe/Paris"}, stages=[])
    none = v1_project("p-cccccccc", deadline=None, stages=[])
    no_stages_key = {k: v for k, v in v1_project("p-dddddddd").items() if k != "stages"}
    mixed = v1_project("p-eeeeeeee", events=[{"id": "s-44444444", "kind": "wait", "label": "Reviews", "date": "2027-01-01", "time": "", "tz": "AoE"}],
                       deadline={"date": 5}, stages=[1], team=["Rahim"])
    write_v1(root, [plain, unnamed, none, no_stages_key, mixed], version=None)             # a file with no version at all is version 1
    got = {p["id"]: p for p in Store(root, clock=clock, log=False).board()["projects"]}
    assert got["p-aaaaaaaa"]["events"] == [{"id": "s-33333333", "kind": "deadline", "label": "Only stage", "date": "2026-10-01", "time": "", "tz": "AoE"}]
    assert got["p-bbbbbbbb"]["events"] == [{"id": "s-bbbbbbbb", "kind": "deadline", "label": "Deadline", "date": "2026-10-02", "time": "", "tz": "Europe/Paris"}]
    assert got["p-cccccccc"]["events"] == [] and [e["label"] for e in got["p-dddddddd"]["events"]] == ["Paper submission"]
    assert got["p-eeeeeeee"]["events"][0]["label"] == "Reviews" and len(got["p-eeeeeeee"]["events"]) == 1      # both shapes: events win
    assert got["p-eeeeeeee"]["team"] == ["Rahim"] and "deadline" not in got["p-eeeeeeee"] and "stages" not in got["p-eeeeeeee"]
    assert all("team" in p and "deadline" not in p for p in got.values())


def test_version_1_deadline_id_collision_falls_back_to_hash_windows(tmp_path, clock):
    import hashlib
    digest = hashlib.sha256(b"p-1a2b3c4d/deadline").hexdigest()
    other = v1_project("p-99999999", deadline=None, stages=[{"id": "s-1a2b3c4d", "label": "Squatter", "date": "2026-10-01"},
                                                            {"id": f"s-{digest[:8]}", "label": "Second squatter", "date": "2026-10-02"}])
    root = tmp_path / "p"
    write_v1(root, [v1_project(), other])
    s = Store(root, clock=clock, log=False)
    p = proj(s.board(), "p-1a2b3c4d")
    assert next(e for e in p["events"] if e["label"] == "Paper submission")["id"] == f"s-{digest[8:16]}"      # the first free window
    assert [e["id"] for e in proj(s.board(), "p-99999999")["events"]] == ["s-1a2b3c4d", f"s-{digest[:8]}"]    # stages keep theirs
    ids = [e["id"] for q in s.board()["projects"] for e in q["events"]]
    assert len(ids) == len(set(ids)) == 5
    assert Store(root, clock=clock, log=False).board() == s.board()                                         # and it is stable


def test_version_1_trash_items_are_migrated_and_restorable(tmp_path, clock):
    root = tmp_path / "p"
    trashed = v1_project("p-77777777", stages=[{"id": "s-aaaa0001", "label": "Rebuttal", "date": "2026-12-20"},
                                               {"id": "s-aaaa0002", "label": "Abstract", "date": "2026-11-07"},
                                               {"id": "s-77777777", "label": "Collides with the deadline id", "date": "2026-10-05"}],
                         tasks=[])
    trash = [{"id": "x-11111111", "kind": "project", "item": trashed, "index": 0, "deleted": 5.0},
             {"id": "x-22222222", "kind": "task", "project": "p-1a2b3c4d", "index": 0, "deleted": 6.0,
              "item": {"id": "t-5a5a5a5a", "text": "gone", "done": False, "done_at": None, "assignee": "", "due": None, "note": "", "created": 1.0}}]
    write_v1(root, [v1_project()], trash)
    s = Store(root, clock=clock, log=False)
    assert s.board()["trash_count"] == 2
    new = mk(s, "New project", events=[ev("x", "2027-01-01", id="s-aaaa0001"), ev("y", "2027-01-02", id="s-aaaa0002")])
    assert all(e["id"] not in ("s-aaaa0001", "s-aaaa0002") for e in proj(s.board(), new)["events"])       # ids still in the version-1 trash are taken
    b = s.restore("x-11111111")
    p = proj(b, "p-77777777")
    assert "deadline" not in p and "stages" not in p and p["team"] == []
    ids = [e["id"] for e in p["events"]]
    assert len(ids) == len(set(ids)) == 4 and all(re.fullmatch(r"s-[0-9a-f]{8}", i) for i in ids)
    assert [e["label"] for e in p["events"]] == ["Collides with the deadline id", "Abstract", "Paper submission", "Rebuttal"]
    assert next(e for e in p["events"] if e["label"].startswith("Collides"))["id"] == "s-77777777"             # the stage kept its id, the deadline moved
    assert next(e for e in p["events"] if e["label"] == "Paper submission")["id"] != "s-77777777"
    assert json.loads((root / "board.json").read_text())["version"] == 2
    b = s.restore("x-22222222")
    assert proj(b, "p-1a2b3c4d")["tasks"][0]["id"] == "t-5a5a5a5a" and b["trash_count"] == 0


def test_the_first_save_writes_version_2_and_keeps_the_old_file_once(tmp_path, clock):
    root = tmp_path / "p"
    raw = write_v1(root, [v1_project()])
    s = Store(root, clock=clock, log=False)
    s.board()
    assert not (root / "backups").exists()
    pid = mk(s, "second")
    disk = json.loads((root / "board.json").read_text())
    assert disk["version"] == 2 and disk["rev"] == 8 and all("events" in p and "deadline" not in p for p in disk["projects"])
    kept = root / "backups" / "board-v1.json"
    assert kept.read_text() == raw                                                           # exactly what was on disk, byte for byte
    assert (root / "backups" / "board-2026-11-16.json").read_text() == raw                   # (the daily copy of that moment too)
    assert not list((root / "backups").glob("*.tmp"))
    mk(s, "third")                                                                           # a version-2 file is not backed up again
    assert kept.read_text() == raw
    other = write_v1(root, [v1_project(name="A different version-1 file")])                  # even if a version-1 file appears again
    mk(s, "fourth")
    assert kept.read_text() == raw and other != raw                                          # the first copy is never overwritten
    assert pid


def test_the_version_1_backup_is_never_rotated(tmp_path, clock):
    from harness.projects.store import BACKUP_RE
    root = tmp_path / "p"
    raw = write_v1(root, [v1_project()])
    s = Store(root, clock=clock, log=False)
    mk(s, "first save")
    assert not BACKUP_RE.fullmatch("board-v1.json") and BACKUP_RE.fullmatch("board-2026-11-16.json")
    for _ in range(45):
        clock.days(1)
        s.settings({"me": f"day {clock.t:.0f}"})
    names = sorted(p.name for p in s.backups.iterdir())
    assert "board-v1.json" in names and len([n for n in names if BACKUP_RE.fullmatch(n)]) == 30
    assert (s.backups / "board-v1.json").read_text() == raw


def test_a_failed_version_1_backup_stops_the_save(tmp_path, clock, monkeypatch):
    root = tmp_path / "p"
    raw = write_v1(root, [v1_project()])
    s = Store(root, clock=clock, log=False)
    import harness.projects.store as S
    real = S.shutil.copy2
    monkeypatch.setattr(S.shutil, "copy2", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    with pytest.raises(OSError):
        mk(s, "never saved")
    monkeypatch.undo()
    assert (root / "board.json").read_text() == raw and real                                  # the old file is untouched
    mk(s, "now it works")
    assert json.loads((root / "board.json").read_text())["version"] == 2 and (root / "backups" / "board-v1.json").read_text() == raw


def test_a_version_2_file_makes_no_version_1_backup(store):
    mk(store)
    mk(store)
    assert not (store.backups / "board-v1.json").exists()


# =============================================================================================== the legacy fields are refused
def test_deadline_and_stages_in_a_request_are_a_400(store):
    pid = mk(store)
    rev = store.board()["rev"]
    msg = "This page is older than the server: reload it."
    for body in ({"deadline": {"label": "x", "date": "2026-11-18"}}, {"deadline": None}, {"stages": []}, {"stages": [{"label": "x", "date": "2026-11-18"}]},
                 {"name": "fine", "deadline": None}, {"events": [], "stages": []}):
        with pytest.raises(ValueError) as e:
            store.patch_project(pid, body)
        assert str(e.value) == msg
        with pytest.raises(ValueError) as e:
            store.create_project({"name": "x", **body})
        assert str(e.value) == msg
    assert store.board()["rev"] == rev and len(store.board()["projects"]) == 1 and proj(store.board(), pid)["name"] == "Sparse attention"


def test_http_answers_carry_read_only_version_1_mirrors(api):
    """A tab opened before the upgrade must keep showing its dates (and open its dialogs), not look wiped."""
    base, store, port = api
    ev1, ev2, ev3 = (ev("Sub", "2026-11-14", "23:59"), ev("Reviews", "2027-01-20", "", kind="wait"), ev("Rebuttal", "2027-02-01", "", "UTC"))
    st, j = call(base, "/api/projects", {"name": "P", "events": [ev1, ev2, ev3]})
    assert st == 201
    for board in (j["board"], call(base, "/api/board")[1]["board"]):
        p = board["projects"][0]
        assert p["deadline"] == {"label": "Sub", "date": "2026-11-14", "time": "23:59", "tz": "AoE"}
        assert [(s["label"], s["date"]) for s in p["stages"]] == [("Reviews", "2027-01-20"), ("Rebuttal", "2027-02-01")]
        assert all(set(s) == {"id", "label", "date"} and s["id"].startswith("s-") for s in p["stages"])
    pid = j["id"]
    q = call(base, "/api/projects", {"name": "Only waits", "events": [ev("Reviews", "2027-01-20", "", kind="wait")]})[1]["board"]["projects"][1]
    assert q["deadline"] is None and [s["label"] for s in q["stages"]] == ["Reviews"]
    assert call(base, "/api/projects", {"name": "None"})[1]["board"]["projects"][2]["deadline"] is None
    # mirrors are answers only: never stored, never exported, and echoing them back is the 400
    stored = store.snapshot()["projects"][0]
    assert "deadline" not in stored and "stages" not in stored
    exported = json.loads(exports.json_text(store.snapshot()))["projects"][0]
    assert "deadline" not in exported and "stages" not in exported
    echoed = call(base, "/api/board")[1]["board"]["projects"][0]
    st, j = call(base, f"/api/projects/{pid}", {"deadline": echoed["deadline"], "stages": echoed["stages"]})
    assert st == 400 and j["error"] == "This page is older than the server: reload it."
    assert [e["label"] for e in store.board()["projects"][0]["events"]] == ["Sub", "Reviews", "Rebuttal"]


def test_http_legacy_fields_are_a_400(api):
    base, store, port = api
    pid = call(base, "/api/projects", {"name": "P"})[1]["id"]
    for body in ({"deadline": {"label": "x", "date": "2026-11-18"}}, {"stages": []}, {"deadline": None, "name": "renamed"}):
        st, j = call(base, f"/api/projects/{pid}", body)
        assert st == 400 and j["error"] == "This page is older than the server: reload it."
        st, j = call(base, "/api/projects", {"name": "x", **body})
        assert st == 400 and j["error"] == "This page is older than the server: reload it."
    assert [p["name"] for p in store.board()["projects"]] == ["P"]


def test_a_read_survives_hand_edited_lists_in_projects_and_the_trash(store):
    """A field of the wrong shape on a trashed project, or leftover version-1 fields on a project that has events, must never
    make every request a 500 (the trash is not visible in the app, so nobody could fix it)."""
    b, pid = store.create_project({"name": "Kept", "events": [ev("Sub", "2026-11-14")]})
    store.create_task(pid, {"text": "a"})
    ids = {}
    for name in ("stages", "tasks", "events", "ok"):
        ids[name] = store.delete_project(mk(store, name))[1]
    raw = json.loads(store.file.read_text())
    for x in raw["trash"]:
        item = x["item"]
        if item["name"] == "stages":
            item["stages"] = 5                                   # harmless: the migration ignores it
        elif item["name"] == "tasks":
            item["tasks"] = 5
        elif item["name"] == "events":
            item["events"] = 7
    raw["projects"][0]["stages"] = 5                            # events win; the stray v1 field goes
    raw["projects"][0]["deadline"] = "soon"
    store.file.write_text(json.dumps(raw))
    board = store.board()
    assert board["trash_count"] == 2 and [p["name"] for p in board["projects"]] == ["Kept"]
    assert "stages" not in board["projects"][0] and "deadline" not in board["projects"][0]
    assert [e["label"] for e in board["projects"][0]["events"]] == ["Sub"]
    store.create_task(pid, {"text": "b"})                       # a mutation works too
    assert store.restore(ids["stages"])["projects"][-1]["name"] == "stages"
    with pytest.raises(NotFound):
        store.restore(ids["tasks"])                              # the unrestorable ones were dropped like any junk entry
    # unhashable / non-text ids inside leftover v1 stages do not crash the id scan either
    raw = json.loads(store.file.read_text())
    raw["projects"][0]["stages"] = [{"id": ["x"]}, {"id": 3}, 4, None]
    store.file.write_text(json.dumps(raw))
    assert store.create_task(pid, {"text": "c"})[1]


def test_removing_a_collaborator_removes_them_from_every_team(store):
    b, p1 = store.create_project({"name": "One", "team": ["Rahim", "Nadia", "Omar"]})
    p2 = mk(store, "Two", team=["rahim", "Omar"])
    t = store.create_task(p1, {"text": "ask", "assignee": "Rahim"})[1]
    p3 = mk(store, "Gone", team=["Rahim"])
    store.delete_project(p3)                                       # a trashed project keeps its team
    b = store.settings({"people": ["Nadia", "omar"]})              # Rahim removed; Omar re-spelled
    assert b["people"] == ["Nadia", "omar"]
    assert proj(b, p1)["team"] == ["Nadia", "omar"] and proj(b, p2)["team"] == ["omar"]      # in the list's spelling
    assert next(x for x in proj(b, p1)["tasks"] if x["id"] == t)["assignee"] == "Rahim"      # items stay assigned
    # an unrelated team save does not bring him back, and the settings list never lists him
    b = store.patch_project(p1, {"team": ["Nadia", "Omar", "Mitra"]})
    assert b["people"] == ["Nadia", "omar", "Mitra"] and proj(b, p1)["team"] == ["Nadia", "omar", "Mitra"]
    assert "Rahim" not in proj(b, p1)["team"]
    store.settings({"people": ["Nadia", "omar", "Mitra"]})         # nobody removed: teams untouched
    assert proj(store.board(), p2)["team"] == ["omar"]
    raw = json.loads(store.file.read_text())
    assert raw["trash"][0]["item"]["team"] == ["Rahim"]


def test_markdown_dates_team_and_archived_summary(store):
    b, pid = store.create_project({"name": "P", "events": [ev("Reviews", "2027-01-20", "", kind="wait"), ev("Submission", "2026-11-14", "12:00", "UTC")]})
    md = exports.markdown(store.snapshot())
    assert "**Team:**" not in md                                                              # no collaborators, no line
    assert "**Dates:**\n\n- Submission (deadline) — 2026-11-14 12:00 UTC\n- Reviews (waiting) — 2027-01-20\n" in md
    b, q = store.create_project({"name": "Nothing dated"})
    assert "**Dates:**" not in exports.markdown(store.snapshot()).split("## Nothing dated")[1]
    store.patch_project(pid, {"archived": True})
    store.patch_project(q, {"archived": True})
    md = exports.markdown(store.snapshot())
    assert "## Archived\n\n- P — Reviews 2027-01-20\n- Nothing dated\n" in md                  # the last event of an archived project; none, nothing


# ---- the front end: the pieces the other two apps pin with string checks (the switcher, the demo, the pure functions)
STATIC = Path(server.__file__).parent / "static"


def test_the_app_switcher_is_wired_from_health():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert page.count('data-app="research"') == 1 and page.count('data-app="general"') == 1
    assert re.search(r'<a href="\./" aria-current="page"[^>]*>Projects</a>', page)
    js = (STATIC / "projects.js").read_text(encoding="utf-8")
    assert "function linkApps(info)" in js and "info.urls" in js and "App.src.health().then(linkApps" in js
    assert "Learner Projects</title>" in page


def test_the_demo_board_passes_the_stores_own_validators(tmp_path, clock):
    from harness.projects import store as S
    demo = json.loads((STATIC / "demo.json").read_text(encoding="utf-8"))
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", demo.pop("anchor"))
    root = tmp_path / "p"
    root.mkdir()
    (root / "board.json").write_text(json.dumps({**demo, "trash": []}))
    s = Store(root, clock=clock, log=False)
    board = s.board()
    assert demo["version"] == 2 and board["version"] == 2
    assert len(board["projects"]) == len(demo["projects"]) >= 2 and not list(root.glob("board.corrupt-*"))
    assert not (root / "backups" / "board-v1.json").exists() and s.snapshot()["projects"] == demo["projects"]          # nothing to migrate
    ids = []
    for p in board["projects"]:
        S.clean_text(p["name"], "n", maximum=S.NAME_MAX, required=True); S.clean_text(p["venue"], "v", maximum=S.VENUE_MAX)
        assert S.clean_links(p["links"]) == p["links"] and S.clean_events(p["events"], set()) == p["events"] and S.clean_date(p["start"])
        assert "deadline" not in p and "stages" not in p
        with_taken = Store(tmp_path / "t", clock=clock, log=False)
        assert with_taken._team({"people": list(board["people"])}, p["team"]) == p["team"] and set(p["team"]) <= set(board["people"])
        assert {e["kind"] for e in p["events"]} <= {"deadline", "wait"}
        for t in p["tasks"]:
            S.clean_text(t["text"], "t", maximum=S.TEXT_MAX, required=True); S.clean_text(t.get("note"), "n", maximum=S.NOTE_MAX, multiline=True)
            assert t["due"] is None or S.clean_date(t["due"])
            assert t["assignee"] in ("", "me") or t["assignee"] in board["people"]
            ids.append(t["id"])
        ids += [p["id"]] + [x["id"] for x in p["events"]]
    assert len(ids) == len(set(ids))
    assert exports.markdown(s.snapshot()) and exports.icalendar(s.snapshot(), T0)             # and every exporter reads it


def test_the_front_ends_pure_functions_in_chromium(api):
    sync = pytest.importorskip("playwright.sync_api")
    base, store, port = api
    with sync.sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"no Chromium for Playwright: {e}")
        pg = br.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(base + "/?demo=1")
        pg.wait_for_function("window.LearnerProjects && window.LearnerProjects.App && window.LearnerProjects.App.board", timeout=15000)
        hrefs = pg.evaluate("Array.from(document.querySelectorAll('[data-app]')).map(a => [a.dataset.app, a.getAttribute('href')])")
        assert dict(hrefs)["general"].startswith("http://127.0.0.1:") and dict(hrefs)["research"].startswith("http")
        inst = "new Date(window.LearnerProjects.instantOf({kind:'deadline',label:'x',date:'%s',time:'%s',tz:'%s'})).toISOString()"
        assert pg.evaluate(inst % ("2026-11-20", "23:59", "AoE")) == "2026-11-21T11:59:00.000Z"
        assert pg.evaluate(inst % ("2026-11-20", "10:00", "UTC")) == "2026-11-20T10:00:00.000Z"
        assert pg.evaluate(inst % ("2026-11-20", "", "UTC")) == "2026-11-20T23:59:59.000Z"                  # no time = the end of that day
        cd = "window.LearnerProjects.countdown({events: [{id: 's-00000001', kind: 'deadline', label: 'Submission', date: '2026-11-20', time: '12:00', tz: 'UTC'}]}, Date.UTC(2026, 10, %s))"
        assert pg.evaluate(cd % "20, 11, 30")["cls"] == "urgent" and pg.evaluate(cd % "20, 5")["text"] == "7 h left"
        assert pg.evaluate(cd % "21")["text"] == "Passed" and pg.evaluate(cd % "1")["cls"] == "mid" and pg.evaluate(cd % "18")["cls"] == "near"
        assert pg.evaluate(cd % "20, 5")["cls"] == "urgent" and pg.evaluate(cd % "20, 5")["ev"]["label"] == "Submission"
        assert pg.evaluate(cd % "21")["cls"] == "passed" and pg.evaluate(cd % "21")["ev"]["label"] == "Submission"      # the latest event
        assert pg.evaluate("window.LearnerProjects.countdown({events: []}, Date.UTC(2026, 10, 1))") is None
        wait = "window.LearnerProjects.countdown({events: [{id: 's-00000002', kind: 'wait', label: 'Reviews', date: '2026-11-20', time: '12:00', tz: 'UTC'}]}, Date.UTC(2026, 10, %s))"
        got = pg.evaluate(wait % "15, 12")
        assert got["cls"] == "mid" and got["text"] == "5 days" and got["ev"]["kind"] == "wait"                # a wait is never solid
        assert pg.evaluate(wait % "20, 5")["text"] == "in 7 h" and pg.evaluate(wait % "20, 11, 30")["text"] == "Within 1 h"
        assert pg.evaluate(wait % "1")["text"] == "19 days" and pg.evaluate(wait % "21")["text"] == "Passed"
        three = ("{events: [{id: 's-00000003', kind: 'deadline', label: 'Late', date: '2026-11-25', time: '', tz: 'UTC'},"
                 "{id: 's-00000004', kind: 'wait', label: 'Soonest', date: '2026-11-18', time: '', tz: 'UTC'},"
                 "{id: 's-00000005', kind: 'deadline', label: 'Middle', date: '2026-11-22', time: '', tz: 'UTC'},"
                 "{id: 's-00000006', kind: 'deadline', label: 'Gone', date: '2026-11-01', time: '', tz: 'UTC'}]}")
        assert pg.evaluate(f"window.LearnerProjects.nextEvent({three}, Date.UTC(2026, 10, 16))")["label"] == "Soonest"
        assert pg.evaluate(f"window.LearnerProjects.nextEvent({three}, Date.UTC(2026, 10, 19))")["label"] == "Middle"
        assert pg.evaluate(f"window.LearnerProjects.nextEvent({three}, Date.UTC(2026, 11, 30))") is None
        assert pg.evaluate("window.LearnerProjects.nextEvent({events: []}, 0)") is None
        assert pg.evaluate("typeof window.LearnerProjects.agenda") == "function"                              # the My tasks tab
        groups = pg.evaluate("window.LearnerProjects.agenda()")
        assert isinstance(groups, list) and groups
        keys = ["overdue", "today", "tomorrow", "week", "later", "none", "done"]
        for g in groups:
            assert g["key"] in keys and isinstance(g["title"], str) and g["rows"]
            assert all(r["kind"] in ("task", "event") and r["id"] for r in g["rows"])
        order = [keys.index(g["key"]) for g in groups]
        assert order == sorted(order)                                                                       # the groups come in the fixed order
        assert pg.evaluate("typeof window.LearnerProjects.parseSmart('buy milk !fri @me')") == "object"
        assert pg.evaluate("window.LearnerProjects.parseSmart('write intro !2026-11-12').due") == "2026-11-12"
        assert pg.evaluate("window.LearnerProjects.parseSmart('write intro !2026-11-12').text") == "write intro"
        assert not errors
        br.close()
