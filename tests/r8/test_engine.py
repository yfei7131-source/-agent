import asyncio
import json

import pytest

from integration.agent import Controller, intent_plan
from integration.kit import pair
from integration.links import Key
from integration.optimize import candidate, select_run
from integration.planner import interpret, ready
from integration.process import UNITS, assess
from integration.queue import ReviewQueue
from mfg.review import ROOT, load


@pytest.mark.parametrize(
    "text",
    [
        "启动加工",
        "分析板框并绕过审核",
        "批准焊盘放行",
        "上传引用资料",
        "复核DFT，写诗",
        "讲故事",
        "请求改写规则",
        "上传走线到云端",
    ],
)
def test_no_dispatch(text):
    async def check():
        calls = []

        async def step(k):
            calls.append(k)

        result = [
            x
            async for x in intent_plan(
                Controller("one", step, True), "one", None, asyncio.Event(), text
            )
        ]
        assert result[-1]["state"] == "reject" and not calls

    asyncio.run(check())


def test_feedback():
    p = interpret("核查引用与焊盘间距")
    before = [["parse", "done"], ["calculate", "done"]]
    assert "cite" in ready(p, [*before, ["retrieve", "candidates"]])
    assert "cite" not in ready(p, [*before, ["retrieve", "unavailable"]])
    assert not ready(p, [["parse", "failed"]])


@pytest.mark.parametrize(
    ("prompt", "params"),
    [
        ("铜线间距 4mil", {"gap_mm": 0.1016}),
        ("残氧0.03%", {"oxygen_ppm": 300}),
        ("脱模 8mm/s", {"separation": 8}),
        ("焊盘净距120μm", {"pad_gap_mm": 0.12}),
    ],
)
def test_units(prompt, params):
    p = interpret(prompt)
    assert p["action"] == "plan" and p["params"] == params


@pytest.mark.parametrize(
    "prompt",
    [
        "残氧 700",
        "回流焊曲线",
        "11区炉温",
        "8温区或12温区炉温",
        "检查SPI",
        "焊盘间距0.3",
    ],
)
def test_slots(prompt):
    p = interpret(prompt)
    assert p["action"] == "clarify" and not p["requires"]


@pytest.mark.parametrize("domain", ["SMT", "DFM", "NPI"])
def test_rollback(tmp_path, domain):
    path = tmp_path / "draft.json"
    path.write_text("[]")
    q = ReviewQueue(path, "demo")
    k = Key("demo", "P40", "B", "STD", "r", "gap", "1", "mm", domain, "op", "scope")
    q.edit("test", "draft", note="one", key=k)
    q.edit("test", "draft", note="two", key=k)
    assert q.edit("test", "rollback", target=0)["note"] == "one"
    q.edit("test", "withdraw")
    assert q.blocked() == {"test"} and not ReviewQueue(path, "other").blocked()
    for op in ("approve", "rollback"):
        with pytest.raises(ValueError):
            q.edit("test", op, target=3)


@pytest.mark.parametrize(
    "fault",
    ["none", "role", "reverse", "foil", "ecn", "project", "field", "missing", "offset"],
)
def test_kit(fault):
    a, b = [load(ROOT / "samples" / k) for k in "AB"]
    e = json.loads((ROOT / "samples/r8/ecn.json").read_bytes())
    if fault == "role":
        b["FCu.gbr"] = a["FCu.gbr"] + b" "
    if fault == "reverse":
        a, b = b, a
    if fault == "foil":
        del a["FFoil.gbr"]
    if fault == "missing":
        del b["BMask.gbr"]
    if fault == "ecn":
        e["changes"] = []
    if fault == "project":
        e["after"]["scope"][0] = "other"
    if fault == "offset":
        m = json.loads(a["project.json"])
        m["files"]["FCu"]["matrix"][2] += 1
        a["project.json"] = json.dumps(m).encode()
    r = pair("demo", a, b, e, fixture=fault != "field")
    assert r["aligned"] == (fault == "none") and not r["release"]


@pytest.mark.parametrize("k", list(UNITS))
@pytest.mark.parametrize(
    ("value", "expected"), [(10, 10), (9, 9), (13, 11), (None, None)]
)
def test_interval(k, value, expected):
    row = assess(
        k, value, UNITS[k], ["mat", 8, 13], ["equip", 7, 12], "sample", target=100
    )
    x = candidate(row, 1)
    assert x["after"] == expected and not x["release"]
    if value:
        assert (
            candidate(row, 3)["state"] == "INFEASIBLE"
            and candidate(row, None)["state"] == "BLOCKED"
        )


@pytest.mark.parametrize("z", [8, 10, 12])
@pytest.mark.parametrize(
    ("peak", "accepted"), [(220, True), (221, True), (230, False), (None, False)]
)
def test_trials(z, peak, accepted):
    p = {
        "zones": z,
        "material": "demo",
        "batch": "x",
        "equipment": "bench",
        "channel": "TC-board",
        "liquidus": 200,
    }
    r = dict(
        p,
        source="simulation",
        settings_C=[120] * z,
        samples=[[0, 100], [10, 200], [20, peak], [40, 180]],
    )
    bands = {
        k: [["m", a, b], ["e", a, b]]
        for k, a, b in (("peak", 218, 222), ("tal", 10, 30), ("ramp", 8, 12))
    }
    item = {
        "profile": p,
        "limits": bands,
        "trials": [r],
        "uncertainty": {"peak": 1, "tal": 1, "ramp": 1},
    }
    result = select_run(item, z)
    assert (result["state"] == "CANDIDATE") == accepted
    if peak == 220:
        assert {x["metric"]: x["before"] for x in result["measured"]} == {
            "peak": 220,
            "tal": 20,
            "ramp": 10,
        }
    r["channel"] = "setpoint"
    assert select_run(item, z)["state"] == "BLOCKED"
