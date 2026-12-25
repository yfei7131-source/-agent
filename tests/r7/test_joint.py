import asyncio
import copy

import pytest

from integration.joint import Joint, assembly, clearance, completeness, reach, track
from integration.native import parse
from integration.report_check import verify_reports
from integration.session import ROOT

raw = (ROOT / "samples/r6/control.kicad_pcb").read_bytes()


def test_dfm():
    t = parse(raw)["tracks"][0]
    inputs = [t, dict(t, loc="T2", xy=[1, 1.5], end=[4, 1.5], net=2, width=0.21)]
    assert clearance(inputs, 0.3, "lab")[0] == pytest.approx(0.3)
    for limit, out in ((0.3, "PASS"), (0.31, "FAIL"), (None, "UNKNOWN")):
        assert clearance(inputs, limit, "lab")[1] == out
    for k, v in (("layer", "B.Cu"), ("net", 1), ("net", 0)):
        assert clearance([t, dict(inputs[1], **{k: v})], 0.2, "lab")[1] == "UNKNOWN"


def test_dfa():
    p = parse(raw)["parts"]
    assert assembly(p, {"R1": ["TEST", "B.Cu"]})[1] == "PASS"
    assert assembly(p, {"R1": ["wrong", "B.Cu"]})[1] == "FAIL"
    assert assembly(p, None)[1] == "UNKNOWN"


def test_dft():
    pt = {"xy": [1, 1], "side": "F", "exposed_mm": 0.6, "masked": False}
    probe = {
        "tip_mm": 0.4,
        "keepout_mm": 0.1,
        "pitch_mm": 1,
        "side": "F",
        "source": "fixture",
        "obstacles": [(3, 1, 0.2)],
    }
    assert reach(pt, [pt], probe) == "PASS"
    for bad in (dict(pt, side="B"), dict(pt, masked=True), dict(pt, exposed_mm=0.3)):
        assert reach(bad, [bad], probe) == "FAIL"
    assert reach(pt, [pt, dict(pt, xy=[1.5, 1])], probe) == "FAIL"
    assert reach(pt, [pt], dict(probe, obstacles=[(1.1, 1, 0.3)])) == "FAIL"
    assert reach(pt, [pt], {}) == "UNKNOWN"


def test_npi():
    from mfg.review import load, review

    f = load(ROOT / "samples/A")
    assert completeness(review(f)["inventory"]) == (0, "PASS")
    del f["FCu.gbr"]
    assert completeness(review(f)["inventory"]) == (1, "FAIL")
    assert completeness(None)[1] == "UNKNOWN"


def test_ecn():
    r = {
        "status": "FAIL",
        "id": "gap/R1",
        "object": "R1",
        "version": "1",
        "unit": "mm",
        "locator": "R1",
        "limit": 0.15,
        "basis": "abc",
        "comparable": True,
    }
    assert track(r, None) == "新增"
    assert track(r, r) == "保留"
    assert track(dict(r, status="PASS"), r) == "候选关闭"
    assert track(r, dict(r, status="PASS", ecn="候选关闭")) == "复发"
    for change in (
        {"status": "UNKNOWN"},
        {"status": "CONFLICT"},
        {"object": "U1"},
        {"limit": 0.05},
        {"basis": ""},
        {"comparable": False},
        {"invalidated": True},
    ):
        assert track(dict(r, status="PASS") | change, r) == "不可比"


def test_joint_five_fields():
    s = Joint("demo", raw)

    async def run():
        for step in ("parse", "calculate", "retrieve", "cite", "report"):
            await s.step(step)

    asyncio.run(run())
    assert set(verify_reports(s.result, s.artifacts).values()) == {
        len(s.result["rows"])
    }
    assert {"DFM", "DFA", "DFT", "NPI", "SMT", "stencil"} <= {
        x["domain"] for x in s.result["rows"]
    }
    assert not s.result["release"]
    for field, value in (
        ("id", "bad"),
        ("unit", "inch"),
        ("value", 888),
        ("citation", {"source": "untrusted"}),
        ("status", "other"),
    ):
        corrupt = copy.deepcopy(s.result)
        corrupt["rows"][0][field] = value
        with pytest.raises(AssertionError):
            verify_reports(corrupt, s.artifacts)
