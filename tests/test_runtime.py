"""The runtime's own guarantees: structured-output emulation, the single repair turn, journaling and resume."""
from __future__ import annotations

import asyncio
import json

from conftest import CFG
from harness.adapters import make
from harness.adapters.base import extract_json
from harness.runtime import Runtime, parse_role, validate

SCHEMA = {"type": "object", "required": ["ok", "issues"], "properties": {"ok": {"type": "boolean"}, "issues": {"type": "array"}}}


def _emulating_mock(scenario=None):
    ad = make("mock", CFG, scenario=scenario or {})
    ad.supports_structured_output = False          # behaves like a CLI that only returns text
    return ad


def test_extract_json_is_lenient():
    assert extract_json('{"a": 1}') == {"a": 1}
    assert extract_json('Sure!\n```json\n{"a": 1}\n```\nDone.') == {"a": 1}
    assert extract_json('prose {"a": {"b": 2}} trailing') == {"a": {"b": 2}}
    assert extract_json("no json here") is None
    assert extract_json("[1, 2]") is None


def test_validate_reports_paths():
    errs = validate(SCHEMA, {"ok": "yes"})
    assert any(e.startswith("$: 'issues' is a required property") for e in errs) and any(e.startswith("ok:") for e in errs)
    assert validate(SCHEMA, None) == ["no JSON object found in the reply"]


def test_emulated_structured_output_appends_schema_and_parses_text(tmp_path):
    ad = _emulating_mock()
    rt = Runtime(ad, CFG, tmp_path, progress="none")
    res = asyncio.run(rt.agent("Card to check: {\"id\":\"c\"}", role="verifier", schema=SCHEMA, label="verify:c", effort="medium"))
    assert res == {"ok": True, "issues": []}
    assert "OUTPUT FORMAT (binding)" in ad.requests[0].prompt          # the schema block was appended
    assert rt.records[-1]["structured_emulated"] is True and rt.records[-1]["repaired"] is False


def test_one_repair_turn_then_success(tmp_path):
    ad = _emulating_mock({"invalid_first": ["verify:c"]})
    rt = Runtime(ad, CFG, tmp_path, progress="none")
    res = asyncio.run(rt.agent("Card to check: {\"id\":\"c\"}", role="verifier", schema=SCHEMA, label="verify:c"))
    assert res == {"ok": True, "issues": []}
    assert len(ad.requests) == 2 and "failed validation" in ad.requests[1].prompt
    assert rt.records[-1]["repaired"] is True and rt.records[-1]["ok"] is True


def test_gives_up_after_one_repair(tmp_path):
    ad = _emulating_mock({"invalid_always": ["verify:c"]})
    rt = Runtime(ad, CFG, tmp_path, progress="none")
    res = asyncio.run(rt.agent("Card to check: {\"id\":\"c\"}", role="verifier", schema=SCHEMA, label="verify:c"))
    assert res is None and len(ad.requests) == 2
    assert rt.records[-1]["ok"] is False and "invalid after one repair turn" in rt.records[-1]["error"]


def test_native_result_is_still_validated(tmp_path):
    ad = make("mock", CFG)                        # native structured output
    ad.instance = lambda req: {"ok": "not-a-bool", "issues": []}   # a "native" answer that violates the schema
    rt = Runtime(ad, CFG, tmp_path, progress="none")
    assert asyncio.run(rt.agent("x", role="verifier", schema=SCHEMA, label="v")) is None
    assert rt.records[-1]["repaired"] is True


def test_journal_and_resume(tmp_path):
    ad = make("mock", CFG)
    rt = Runtime(ad, CFG, tmp_path, progress="none")
    first = asyncio.run(rt.agent("Card to check: {\"id\":\"c\"}", role="verifier", schema=SCHEMA, label="verify:c"))
    journal = [json.loads(l) for l in (tmp_path / "run" / "journal.jsonl").read_text().splitlines()]
    assert [j["kind"] for j in journal] == ["run_start", "agent"]
    assert len(list((tmp_path / "run" / "results").glob("*.json"))) == 1
    ad2 = make("mock", CFG)
    rt2 = Runtime(ad2, CFG, tmp_path, resume=True, progress="none")
    again = asyncio.run(rt2.agent("Card to check: {\"id\":\"c\"}", role="verifier", schema=SCHEMA, label="verify:c"))
    assert again == first and ad2.requests == [] and rt2.records[-1]["cached"] is True
    changed = asyncio.run(rt2.agent("Card to check: {\"id\":\"d\"}", role="verifier", schema=SCHEMA, label="verify:d"))
    assert changed and len(ad2.requests) == 1                          # a different prompt is not served from the cache
    s = rt2.finish({"done": True})
    assert s["run"]["cached"] == 1 and (tmp_path / "run" / "summary.json").exists()


def test_role_prompt_and_capabilities_reach_the_adapter(tmp_path):
    ad = make("mock", CFG)
    rt = Runtime(ad, CFG, tmp_path, progress="none", journal=False)
    asyncio.run(rt.agent("x", role="historian", schema=SCHEMA, label="h"))
    req = ad.requests[0]
    assert req.system.startswith("You are the **historian**") and req.capabilities == frozenset({"read", "grep", "shell", "write", "web"})
    asyncio.run(rt.agent("x", schema=SCHEMA, label="bare"))
    assert ad.requests[1].system == "" and ad.requests[1].capabilities == frozenset()


def test_pipeline_and_parallel_keep_order_and_pass_nulls(tmp_path):
    rt = Runtime(make("mock", CFG), CFG, tmp_path, progress="none", journal=False)

    async def go():
        seen = []
        out = await rt.pipeline([1, 2, 3], lambda x, item, i: None if x == 2 else x * 10, lambda x, item, i: (seen.append(item), x)[1])
        par = await rt.parallel([lambda: 1, lambda: asyncio.sleep(0, result=2)])
        return out, seen, par
    out, seen, par = asyncio.run(go())
    assert out == [10, None, 30] and seen == [1, 2, 3] and par == [1, 2]


def test_parse_role():
    meta, body = parse_role("---\nname: x\ndescription: a: b, c\ncapabilities: [read, grep]\n# a comment\n---\nBody line\n")
    assert meta == {"name": "x", "description": "a: b, c", "capabilities": ["read", "grep"]} and body == "Body line\n"


def test_run_process_is_subprocess_run_without_cancel_and_kills_on_cancel():
    import subprocess
    import sys
    import threading
    import time

    import pytest

    from harness.adapters.base import Cancelled, run_process
    p = run_process([sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"], input="hi")
    assert p.returncode == 0 and p.stdout.strip() == "HI"
    p = run_process([sys.executable, "-c", "print('x')"], cancel=threading.Event())
    assert p.stdout.strip() == "x"
    with pytest.raises(subprocess.TimeoutExpired):
        run_process([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.3, cancel=threading.Event())
    ev = threading.Event()
    threading.Timer(0.3, ev.set).start()
    t0 = time.time()
    with pytest.raises(Cancelled):
        run_process([sys.executable, "-c", "import time; time.sleep(30)"], cancel=ev)
    assert time.time() - t0 < 5
