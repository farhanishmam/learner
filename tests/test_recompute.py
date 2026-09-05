"""`harness recompute`: the example's own script is rerun and every computed-looking number in the text must have been printed."""
from __future__ import annotations

import json
from pathlib import Path

from harness import recompute as rc
from harness.check import check_recompute


def test_numbers_that_count_and_numbers_that_do_not():
    text = "Saxe et al. 2014 (p.4, §3.2, Table 2, [12]) use 3 tokens and d=2; the mean is 2.5, the sum 1000, the ratio 0.333 and the tail 1.2e-3."
    nums = [t for t in rc._numbers(text) if rc._checkable(t)]
    assert nums == ["2.5", "1000", "0.333", "1.2e-3"]          # no year, no page/section/table/ref numbers, no small integers


def test_match_tolerates_the_precision_shown(tmp_path: Path):
    code = "import numpy as np\nx = np.array([1.0, 4.0])\nprint(x.mean(), x.sum() * 200, 1/3, 0.00121)\n"
    rec = rc.check_one("mean 2.5; sum 1000; a third is 0.333; tail 1.2e-3; unseen 7.77", code, tmp_path, "t")
    assert rec["ok"] and rec["unmatched"] == ["7.77"] and rec["checked"] == 5


def test_constants_in_the_script_count_as_printed(tmp_path: Path):
    rec = rc.check_one("with d_model = 10000 the wavelength is 628.3", "import math\nprint(round(2*math.pi*100, 1))\nbase = 10000\n", tmp_path, "t")
    assert rec["ok"] and rec["unmatched"] == []


def test_failing_script_is_reported(tmp_path: Path):
    rec = rc.check_one("2.5", "raise SystemExit('boom')\n", tmp_path, "t")
    assert rec["ran"] and not rec["ok"] and "boom" in rec["error"]


def test_recompute_writes_a_report_and_check_turns_it_into_issues(tmp_path: Path):
    page = {"type": "paper", "meta": {"title": "t", "slug": "s", "domain": "ai"}, "tldr": {"eli5": "", "student": "", "expert": ""}, "big_picture": {"problem": "", "core_idea": ""},
            "self_check": [{"question": "q", "answer": "a"}],
            "concepts": [{"id": "a", "name": "A", "one_liner": "", "intuition": "", "formal": "", "worked_example": "so 0.5 and 0.25", "worked_example_code": "print(0.5, 0.25)"},
                         {"id": "b", "name": "B", "one_liner": "", "intuition": "", "formal": "", "worked_example": "so 0.5 and 0.99", "worked_example_code": "print(0.5)"},
                         {"id": "c", "name": "C", "one_liner": "", "intuition": "", "formal": "", "worked_example": "no code here 3.14"}]}
    (tmp_path / "page.json").write_text(json.dumps(page), encoding="utf-8")
    report = rc.recompute(tmp_path)
    assert report["a"]["unmatched"] == [] and report["b"]["unmatched"] == ["0.99"] and report["c"] == {"ran": False, "reason": "no worked_example_code / example_code"}
    issues: list = []
    check_recompute(page, tmp_path, issues)
    assert [(s, w) for s, w, _m in issues] == [("warn", "concept:b")]
    # --only refreshes one entry and keeps the rest
    rc.recompute(tmp_path, only="a")
    assert set(json.loads((tmp_path / "recompute.json").read_text(encoding="utf-8"))) == {"a", "b", "c"}
