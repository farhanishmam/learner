"""The batch runner: a folder of documents -> one `harness study` each, skipping pages that exist, with a summary.
The study subprocess is a stand-in that prints a report shaped like the real one."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from harness import batch
from tests.test_inputs import write_epub

FAKE_STUDY = ("import sys; a = sys.argv[1:]; f = a[1]; print('[study] ingested -> work/x'); print('== learner report =='); "
              "print('page:     ' + a[a.index('--out') + 1] + '/paper/x/index.html'); "
              "print('agents:   3 on mock (noter 2, writer 1); 12k tokens; cost 0.01; 4s; failed: none; emulated: effort 0, structured 0'); "
              "print('check:    clean; assembler reported errors=0 warnings=1'); sys.exit(1 if 'fail' in f else 0)")


@pytest.fixture
def docs(tmp_path: Path) -> Path:
    (tmp_path / "paper").mkdir()
    (tmp_path / "book").mkdir()
    (tmp_path / "paper" / "b-second.md").write_text("# Second\n\ntext\n")
    (tmp_path / "paper" / "A-first.md").write_text("# First\n\ntext\n")
    (tmp_path / "paper" / "fail.md").write_text("# Fails\n\ntext\n")
    (tmp_path / "paper" / "notes.json").write_text("{}")                            # not a document
    write_epub(tmp_path / "book" / "maths.epub")
    return tmp_path


def test_plan_finds_documents_infers_types_and_expands_chapters(docs: Path):
    work = docs / "work"
    items = batch.plan([docs / "paper", docs / "book"], work=work)
    assert [(i.kind, Path(i.file).name, i.chapter) for i in items] == [
        ("paper", "A-first.md", None), ("paper", "b-second.md", None), ("paper", "fail.md", None),
        ("book", "maths.epub", "1"), ("book", "maths.epub", "2"), ("book", "maths.epub", "3")]
    assert items[4].workdir == str(work / "book" / "maths" / "chapters" / "ch02") and not items[4].exists
    items = batch.plan([docs / "book" / "maths.epub"], chapters="2, Analytic", work=work)
    assert [(i.chapter, Path(i.workdir).name) for i in items] == [("2", "ch02"), ("Analytic", "ch03")]
    assert batch.plan([docs / "book" / "maths.epub"], doc_type="paper", work=work)[0].kind == "paper"
    with pytest.raises(SystemExit, match="no such file"):
        batch.plan([docs / "nope"], work=work)


def test_study_and_claude_commands(docs: Path):
    item = batch.plan([docs / "book" / "maths.epub"], chapters="2", work=docs / "work")[0]
    o = batch.Options(depth="deep", graphs=True, recall=False, hide="tldr,lineage", adapter="mock", inline=True, work=docs / "work", out=docs / "out")
    args = batch.study_argv(item, o)
    assert args[:4] == ["study", str(docs / "book" / "maths.epub"), "--type", "book"] and ["--chapter", "2"] == args[args.index("--chapter"):args.index("--chapter") + 2]
    assert "--graphs" in args and "--no-recall" in args and "--inline" in args and ["--hide", "tldr,lineage"] == args[args.index("--hide"):args.index("--hide") + 2]
    argv = batch.claude_argv(item, o, {"binary": "claude", "allowed_tools": ["Bash(uv run *)"], "extra_args": []})
    assert argv[:3] == ["claude", "-p", f"/book {docs / 'book' / 'maths.epub'} --chapter 2 --depth deep --graphs --no-recall"]
    assert "--permission-mode" in argv and argv[argv.index("--allowedTools") + 1] == "Bash(uv run *)" and "Workflow" in argv


def test_read_report_parses_the_study_summary():
    rep = batch.read_report("== learner report ==\npage:     output/paper/x/index.html   (library)\nexport:   output/export/x.html   (one file)\n"
                            "agents:   26 on claude (noter 2); 300k tokens; cost 1.23; 600s; failed: none\ncheck:    issues (see x)\n")
    assert rep == {"page": "output/paper/x/index.html", "export": "output/export/x.html", "agents": 26, "adapter": "claude", "cost": "1.23", "check": "issues"}
    assert batch.read_report("page:     NOT written — []\n") == {}


def test_batch_runs_skips_and_summarises(docs: Path, capsys):
    work, out = docs / "work", docs / "out"
    existing = work / "paper" / "b-second"
    existing.mkdir(parents=True)
    (existing / "page.json").write_text("{}")
    rc = batch.run([docs / "paper"], doc_type=None, chapters=None, work=work, out=out, depth="quick",
                   argv_prefix=[sys.executable, "-c", FAKE_STUDY])
    assert rc == 1                                                                 # fail.md failed
    text = capsys.readouterr().out
    assert "1 done, 1 failed, 1 skipped" in text and "page exists" in text
    summaries = list((work / "batch").glob("*/batch.json"))
    assert len(summaries) == 1
    data = json.loads(summaries[0].read_text())
    by = {Path(i["file"]).name: i for i in data["items"]}
    assert by["A-first.md"]["status"] == "done" and by["A-first.md"]["page"] == str(out / "paper" / "x" / "index.html")
    assert by["A-first.md"]["agents"] == 3 and by["A-first.md"]["cost"] == "0.01" and by["A-first.md"]["check"] == "clean"
    assert by["b-second.md"]["status"] == "skipped" and by["fail.md"]["status"] == "failed" and by["fail.md"]["rc"] == 1
    log = Path(by["fail.md"]["log"]).read_text()
    assert log.startswith("$ uv run harness study") and "== learner report ==" in log
    # --force re-runs the page that exists; without it the same command only picks up what is left
    rc = batch.run([docs / "paper"], doc_type=None, chapters=None, work=work, out=out, dry_run=True, force=True)
    text = capsys.readouterr().out
    assert rc == 0 and "3 would run, 0 skipped" in text and "--force" in text


def test_dry_run_prints_commands_and_runs_nothing(docs: Path, capsys):
    rc = batch.run([docs / "paper" / "A-first.md"], doc_type="paper", chapters=None, work=docs / "work", out=docs / "out", dry_run=True, inline=True)
    text = capsys.readouterr().out
    assert rc == 0 and "dry-run" in text and "uv run harness study" in text and "--inline" in text and "would run" in text
    assert not (docs / "work" / "batch").exists()
