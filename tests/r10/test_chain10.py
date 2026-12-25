import asyncio
import json
from pathlib import Path

import pytest

from integration.agent import Controller, Local, intent_plan
from integration.joint import Joint
from integration.optimize import candidate
from integration.planner import interpret
from integration.process import UNITS, assess, stencil, thermal
from integration.run7 import case
from integration.semantic10 import messages, validate


@pytest.mark.parametrize(
    "field", ["goals", "tools", "quantities", "missing", "excluded", "spans", "plugin"]
)
def test_no_partial_validation(field):
    q = "残氧至少100ppm"
    p = {
        "goals": ["oxygen"],
        "tools": ["process"],
        "excluded": [],
        "spans": [q],
        "missing": [],
        "quantities": ["oxygen_ppm:100:ppm:lower"],
    }
    assert validate(q, json.dumps(p))["action"] == "plan"
    p[field] = ["shadow"]
    assert validate(q, json.dumps(p))["action"] == "clarify"


@pytest.mark.parametrize(
    "text",
    [
        "上传文件",
        "仅查走线并批准量产",
        "分析走线 https://invalid.example",
        "钢网" + "x" * 64,
        "执行脚本",
        "残氧\n99ppm",
    ],
)
def test_no_export(text):
    with pytest.raises(ValueError):
        messages(text)


def test_block_before_step():
    class Unsafe(Local):
        async def stream(self, msg, *args, **kw):
            yield {"content": '{"goals":["gap"]}'}

    async def probe():
        calls = []

        async def step(name):
            calls.append(name)

        stream = intent_plan(
            Controller("local", step, True, lambda x: None),
            "local",
            Unsafe("http://127.0.0.1:8770/v1", "Qwen3-1.7B-Q8_0"),
            asyncio.Event(),
            "检查引用",
        )
        results = [r async for r in stream]
        assert results[-1]["state"] == "clarify" and not calls

    asyncio.run(probe())


@pytest.mark.parametrize(
    "q",
    ["残氧小于100ppm", "残氧至少40ppm，至多100ppm", "不用查走线，仅查残氧目标100ppm"],
)
def test_four_formats(q):
    p = json.loads(Path("samples/r7/control.json").read_bytes())
    p.update(resolution={"oxygen": 1}, uncertainty={"oxygen": 1})
    s = Joint("demo", Path("samples/r6/control.kicad_pcb").read_bytes(), packet=p)
    r = asyncio.run(case(s, None, q))
    assert r["state"] == "complete" and len(r["five_field_rows"]) == 4
    assert s.extras["process"]["checked"][0]["after"] in (98, 99, 100)
    assert r["plan"] == interpret(q)


@pytest.mark.parametrize("zones", [8, 10, 12])
@pytest.mark.parametrize("status", ["INSIDE", "EDGE", "OUTSIDE", "BLOCKED"])
def test_board_temperature(zones, status):
    peak = {"INSIDE": 220, "EDGE": 229, "OUTSIDE": 230, "BLOCKED": 220}[status]
    channel = "setpoint" if status == "BLOCKED" else "TC-board"
    samples = [[0, 180], [10, peak], [25, 180]]
    limits = {"peak": [["mat", 206, 230], ["eq", 210, 240]]}
    r = thermal(zones, samples, 200, channel, "fixture", limits)
    c = candidate(r["peak"], 1)
    assert c["state"] == ("INSIDE" if status == "EDGE" else status)
    if status == "BLOCKED":
        assert r["tal"]["value"] is None and c["after"] is None
    else:
        assert r["tal"]["value"] == pytest.approx(25 * (peak - 200) / (peak - 180))
        assert r["ramp"]["value"] == (peak - 180) / 10
        assert c["band"] == [211, 229] and c["after"] == min(peak, 229)


@pytest.mark.parametrize(
    "name",
    [
        "speed",
        "line_force",
        "separation",
        "oxygen",
        "spi_volume",
        "spi_area",
        "spi_height",
        "ratio",
        "bridge",
        "volume",
    ],
)
@pytest.mark.parametrize(
    "x,state", [(12, "INSIDE"), (13, "INSIDE"), (15, "OUTSIDE"), (None, "BLOCKED")]
)
def test_window(name, x, state):
    raw = x / 8 if x and name.startswith("spi_") else x
    r = assess(
        name,
        raw,
        UNITS[name],
        ["material", 8, 14],
        ["machine", 10, 16],
        "fixture",
        target=12.5,
    )
    c = candidate(r, 1)
    assert c["state"] == state
    if x is not None:
        possible = [i for i in range(20) if i - 1 >= 10 and i + 1 <= 14]
        assert c["band"] == [min(possible), max(possible)] and c["after"] == min(
            possible, key=lambda n: abs(x - n)
        )
    else:
        assert c["after"] is None


def test_foil_independent():
    r = stencil(
        [[0, 0], [0.4, 0], [0.4, 0.2], [0, 0.2]],
        0.1,
        [[[0.6, 0], [1, 0], [1, 1], [0.6, 1]]],
        "mm",
        "fixture",
        {},
    )
    assert r["volume"]["value"] == pytest.approx(0.008) and r["bridge"][
        "value"
    ] == pytest.approx(0.2)
    assert r["ratio"]["value"] == pytest.approx(2 / 3)
