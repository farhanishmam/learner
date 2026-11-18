"""The upload front door: the block catalogue (harness/prefs.py), render-time visibility, and `harness serve`'s API —
options -> `harness study` argv, log parsing, and the HTTP round trip with a stand-in for the study subprocess."""
from __future__ import annotations

import json
import shutil
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from harness import prefs, serve
from harness.check import check_html
from harness.render import build_site, render

ROOT = Path(__file__).resolve().parent.parent
PAPER_PDF = ROOT / "paper" / "attention-is-all-you-need.pdf"
BOOK_PDF = ROOT / "book" / "mathematics-for-machine-learning.pdf"
FIX = ROOT / "harness" / "fixtures"


# --------------------------------------------------------------------------- catalogue + prefs
def test_catalog_is_well_formed():
    keys = [t.key for t in prefs.CATALOG]
    assert len(keys) == len(set(keys))
    for t in prefs.CATALOG:
        assert t.kind in ("agent", "shown") and set(t.applies_to) <= {"paper", "book"} and t.applies_to
        assert 40 < len(t.blurb) < 320, f"{t.key}: the (i) text should be one or two plain sentences"
        assert t.label and not t.label.endswith(".")
    assert set(prefs.AGENT_KEYS) == {"recall", "graphs"}       # the only two that are pipeline flags
    assert {d["key"] for d in prefs.DEPTHS} == {"quick", "standard", "deep"}


def test_parse_keys_accepts_aliases_and_rejects_unknown():
    assert prefs.parse_keys("tldr, Exercises,concept-map,none") == ["tldr", "exercises", "graphs"]
    assert prefs.parse_keys(["recall", "recall"]) == ["recall"]
    assert prefs.parse_keys(None) == [] and prefs.parse_keys("") == []
    assert prefs.parse_keys("all") == list(prefs.KEYS)
    with pytest.raises(ValueError, match="unknown block"):
        prefs.parse_keys("bogus")


def test_prefs_round_trip_and_update(tmp_path: Path):
    assert prefs.show_map(tmp_path) == {k: True for k in prefs.KEYS}       # no file: everything on
    assert prefs.update(tmp_path, hide="tldr,exercises") == ["tldr", "exercises"]
    assert prefs.read(tmp_path)["hide"] == ["tldr", "exercises"]
    assert prefs.update(tmp_path, show="tldr") == ["exercises"]
    assert prefs.update(tmp_path, hide="lineage", show="all") == []
    (tmp_path / prefs.FILE).write_text('{"hide": ["exercises", "nonsense"]}')
    assert prefs.read(tmp_path)["hide"] == ["exercises"]                   # unknown keys are ignored, never fatal


def _fixture_workdir(tmp: Path, kind: str) -> Path:
    wd = tmp / "work" / kind
    wd.mkdir(parents=True)
    shutil.copy2(FIX / f"{kind}.json", wd / "page.json")
    return wd


@pytest.mark.parametrize("kind,hide,gone,kept", [
    ("book", ["tldr", "exercises", "quickcheck", "glossary", "cheatsheet", "verification", "further"],
     ['id="tldr"', 'id="exercises"', "Quick check", 'id="summary"', 'id="verification"', 'id="further-reading"'], ['class="section-block"']),
    ("paper", ["lineage", "walkthrough", "results", "selfcheck", "diagrams", "recall", "graphs", "prereq", "limitations"],
     ['id="lineage"', 'id="walkthrough"', 'id="results"', 'id="self-check"', 'class="diagram ', 'id="recall"', 'id="concept-graph"', 'id="prereq"', 'id="limitations"'],
     ['class="card concept"', 'id="tldr"', 'class="figure"']),
])
def test_hidden_blocks_leave_the_html_and_links_stay_valid(tmp_path: Path, kind, hide, gone, kept):
    wd = _fixture_workdir(tmp_path, kind)
    out = tmp_path / "out"
    html_all = render(wd, out).read_text(encoding="utf-8")
    for needle in gone:
        assert needle in html_all, f"fixture should contain {needle} before hiding"
    prefs.write(wd, hide)
    html_path = render(wd, out)
    html = html_path.read_text(encoding="utf-8")
    for needle in gone:
        assert needle not in html, needle
    for needle in kept:
        assert needle in html, needle
    issues: list = []
    check_html(html_path, issues)
    assert not [i for i in issues if i[0] == "error"], issues


def test_site_index_carries_the_upload_form(tmp_path: Path):
    html = build_site(tmp_path / "out").read_text(encoding="utf-8")
    assert 'id="dropzone"' in html and 'id="pdf-input"' in html
    for t in prefs.CATALOG:                       # every toggle, with its (i) text, is on the page even when opened from disk
        assert f'value="{t.key}"' in html and t.blurb[:40] in html
    for d in prefs.DEPTHS:
        assert f'value="{d["key"]}"' in html
    assert html.count('class="info"') >= len(prefs.CATALOG) + 3


# --------------------------------------------------------------------------- options -> argv
def test_study_args_from_form_options():
    o = serve.validate_options({"type": "paper", "depth": "deep", "hide": ["graphs", "lineage", "verification"]}, ["claude", "mock"])
    args = serve.study_args("paper/x.pdf", o, Path("output"), Path("work"))
    assert args[:6] == ["study", "paper/x.pdf", "--type", "paper", "--depth", "deep"]
    assert "--graphs" not in args and "--no-recall" not in args
    assert args[args.index("--hide") + 1] == "lineage,verification"      # agent keys never go into prefs.json
    o = serve.validate_options({"type": "book", "depth": "quick", "chapter": "2", "hide": ["recall"], "adapter": "mock", "resume": True}, ["claude", "mock"])
    args = serve.study_args("book/y.pdf", o, Path("output"), Path("work"))
    assert ["--chapter", "2"] == args[args.index("--chapter"):args.index("--chapter") + 2]
    assert "--no-recall" in args and "--graphs" in args and args[args.index("--hide") + 1] == "none"
    assert ["--adapter", "mock"] == args[args.index("--adapter"):args.index("--adapter") + 2] and "--resume" in args
    o = serve.validate_options({"type": "book", "pages": " 23 - 70 "}, ["claude"])
    assert o["pages"] == "23-70" and o["chapter"] is None


@pytest.mark.parametrize("bad,msg", [
    ({"type": "thesis"}, "paper"), ({"depth": "max"}, "depth"), ({"type": "book"}, "chapter"),
    ({"type": "book", "pages": "twenty"}, "pages"), ({"hide": ["nope"]}, "unknown block"), ({"adapter": "zzz"}, "adapter"),
])
def test_validate_options_explains_what_is_wrong(bad, msg):
    with pytest.raises(ValueError, match=msg):
        serve.validate_options(bad, ["claude"])


def test_parse_log_reads_phase_agents_workdir_and_page():
    log = "\n".join([
        "$ uv run harness study paper/x.pdf",
        "[study] ingested -> work/paper/x",
        "── Notes ──",
        "[Notes] notes:01-04 (noter fast/low) 12.3s ✓ 25.1k tok $0.03",
        "[Notes] notes:05-07 (noter fast/low) 9.0s ✗ — timeout",
        "── Explain ──",
        "[Explain] explain:a (explainer default/high) 60.0s cached",
        "== learner report ==",
        "page:     output/paper/x/index.html   (library: output/index.html)",
    ])
    p = serve.parse_log(log, Path("output"))
    assert p["phase"] == "Report" and p["agents_done"] == 2 and p["agents_failed"] == 1 and p["agents_cached"] == 1
    assert p["cost_usd"] == 0.03 and p["workdir"] == "work/paper/x" and p["page_url"] == "/paper/x/index.html"
    assert serve.parse_log("── Verify ──\n", Path("output"))["phase"] == "Verify"
    assert serve.page_url_for("elsewhere/x.html", Path("output")) is None


def test_describe_pdf_lists_chapters_from_bookmarks():
    if not BOOK_PDF.exists():
        pytest.skip("book PDF not present")
    info = serve.describe_pdf(BOOK_PDF)
    assert info["pages"] > 300 and info["has_bookmarks"]
    numbers = [c["number"] for c in info["chapters"]]
    assert "2" in numbers and all(c["chapter"] for c in info["chapters"])
    assert serve.suggest_type(info) == "book"
    assert serve.safe_pdf_name("My Paper (v2).PDF") == "my-paper-v2.pdf"


# --------------------------------------------------------------------------- the HTTP round trip
FAKE_STUDY = ("import sys, time; a = sys.argv[1:]; print('[study] ingested -> work/paper/x'); print('── Notes ──'); "
              "print('[Notes] notes:01 (noter fast/low) 0.1s ✓ 1.0k tok'); sys.stdout.flush(); time.sleep(0.3); "
              "print('== learner report =='); print('page:     ' + a[a.index('--out') + 1] + '/paper/x/index.html'); print('ARGS ' + ' '.join(a))")


@pytest.fixture
def server(tmp_path: Path):
    if not PAPER_PDF.exists():
        pytest.skip("paper PDF not present")
    out, work = tmp_path / "out", tmp_path / "work"
    (out / "paper" / "x").mkdir(parents=True)
    (out / "paper" / "x" / "index.html").write_text("<html>a page</html>")
    httpd, store = serve.build("127.0.0.1", 0, out, work, argv_prefix=[sys.executable, "-c", FAKE_STUDY], root=tmp_path, data=tmp_path / "data")
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    yield base, tmp_path
    store.shutdown()
    httpd.shutdown()
    httpd.server_close()


def _call(base: str, path: str, method: str = "GET", data: bytes | None = None, ctype: str = "application/json"):
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": ctype} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def test_server_upload_job_and_static_pages(server):
    base, tmp = server
    status, health = _call(base, "/api/health")
    assert status == 200 and health["ok"] and [t["key"] for t in health["catalog"]] == list(prefs.KEYS)
    # the home page is served (with the form) and static pages under out/
    with urllib.request.urlopen(base + "/") as r:
        assert 'id="dropzone"' in r.read().decode("utf-8")
    # upload the paper: pages and a suggested type come back before anything is ingested
    status, up = _call(base, "/api/upload?name=Attention%20Is%20All%20You%20Need.pdf", "POST", PAPER_PDF.read_bytes(), "application/pdf")
    assert status == 201 and up["pages"] == 15 and up["suggested_type"] == "paper" and up["safe_name"] == "attention-is-all-you-need.pdf"
    status, err = _call(base, "/api/upload?name=x.pdf", "POST", b"\x00\x01 not a document", "application/pdf")
    assert status == 400 and "PDF" in err["error"]
    # a Markdown file is a document too: synthetic pages, chapters from its headings, and it lands in book/ with its suffix
    md = b"# 1 One\n\nsome text\n\n# 2 Two\n\nmore text\n"
    status, up_md = _call(base, "/api/upload?name=My%20Notes.md", "POST", md, "application/octet-stream")
    assert status == 201 and up_md["kind"] == "markdown" and up_md["pages_are"] == "synthetic" and up_md["safe_name"] == "my-notes.md"
    assert [c["chapter"] for c in up_md["chapters"]] == ["1", "2"]
    status, job_md = _call(base, "/api/jobs", "POST", json.dumps({"upload": up_md["upload"], "type": "book", "chapter": "2", "depth": "quick"}).encode())
    assert status == 201 and job_md["file"] == str(tmp / "book" / "my-notes.md") and (tmp / "book" / "my-notes.md").read_bytes() == md
    # a job: the PDF lands in paper/, the fake study runs, the page URL is read from its report
    body = {"upload": up["upload"], "type": "paper", "depth": "quick", "hide": ["graphs", "lineage"], "adapter": "mock"}
    status, job = _call(base, "/api/jobs", "POST", json.dumps(body).encode())
    assert status == 201 and job["status"] in ("queued", "running") and job["file"] == str(tmp / "paper" / "attention-is-all-you-need.pdf")
    assert (tmp / "paper" / "attention-is-all-you-need.pdf").stat().st_size == PAPER_PDF.stat().st_size
    for _ in range(100):
        status, j = _call(base, f"/api/jobs/{job['id']}?tail=50")
        if j["status"] in ("done", "failed", "cancelled"):
            break
        time.sleep(0.1)
    assert j["status"] == "done", j
    assert j["page_url"] == "/paper/x/index.html" and j["phase"] == "Report" and j["agents_done"] == 1 and j["workdir"] == "work/paper/x"
    assert "--hide lineage" in j["log"] and "--no-recall" not in j["log"] and "--graphs" not in j["log"] and "--adapter mock" in j["log"]
    status, lst = _call(base, "/api/jobs")
    assert {x["id"] for x in lst["jobs"]} == {job["id"], job_md["id"]} and "log" not in lst["jobs"][0]
    assert (tmp / "work" / "jobs" / job["id"] / "job.json").exists()
    # validation errors come back as messages, not tracebacks
    status, err = _call(base, "/api/jobs", "POST", json.dumps({"upload": up["upload"], "type": "book"}).encode())
    assert status == 400 and "chapter" in err["error"]
    status, err = _call(base, "/api/jobs/nope")
    assert status == 404
