"""Finite synthetic challenges. These are not independent blind inputs."""

import asyncio
import json
import operator
from pathlib import Path

import pytest

from integration.agent import Controller, Local, intent_plan
from integration.dialog11 import ProjectDialog
from integration.optimize import optimize_packet
from integration.planner import interpret, ready


def packet():
    p = json.loads(Path("samples/r7/control.json").read_bytes())
    limits = dict.fromkeys(
        ("oxygen", "speed", "spi_area", "spi_volume", "spi_height"), 1
    )
    p.update(resolution=limits, uncertainty=limits)
    return p


@pytest.mark.parametrize(
    "text",
    [
        "请避免残氧超过100ppm",
        "防止残氧超过100ppm",
        "残氧务必避免超过100ppm",
        "请严格防止氧浓度超过0.01%",
        "请避免氮气中残氧量大于100ppm",
        "请确保残氧不超过100ppm",
        "不要让残氧高于100ppm",
        "严禁残氧超过100ppm",
        "残氧禁止超过100ppm",
        "请防止 O₂ > 100 PPM",
        "防止含氧量超过0.01％",
    ],
)
def test_central_rewrites(text):
    p = interpret(text)
    [req] = p["bindings"]
    assert p["action"] == "plan" and (req["role"], req["strict"], req["unit"]) == (
        "upper",
        False,
        "ppm",
    )
    [row] = optimize_packet(packet(), p)["checked"]
    assert (row["before"], row["after"], row["feasible"]) == (400, 99, [1, 99])


@pytest.mark.parametrize("lead", ["防止", "请避免", "务必杜绝", "防范", "严防"])
@pytest.mark.parametrize(
    "predicate,rule",
    [
        ("超过", operator.le),
        ("低于", operator.ge),
        ("大于等于", operator.lt),
        ("小于等于", operator.gt),
        ("不超过", operator.gt),
        ("不到", operator.ge),
    ],
)
@pytest.mark.parametrize(
    "name,metric,limit,unit",
    [
        ("SPI体积", "spi_volume", 100, "%"),
        ("刮刀速度", "speed", 11, "mm/s"),
        ("残氧", "oxygen", 120, "ppm"),
    ],
)
def test_set_complement(lead, predicate, rule, name, metric, limit, unit):
    p = packet()
    plan = interpret(f"{lead}{name}{predicate}{limit}{unit}")
    [candidate] = [
        x for x in optimize_packet(p, plan)["checked"] if x["metric"] == metric
    ]
    _, lo, hi = p["limits"][metric][0]
    possible = [
        v
        for v in range(lo, hi + 1)
        if all(lo <= m <= hi and rule(m, limit) for m in (v - 1, v + 1))
    ]
    assert candidate["feasible"] == [min(possible), max(possible)]
    assert candidate["after"] == min(
        possible, key=lambda v: abs(candidate["before"] - v)
    )
    assert not candidate["release"]


@pytest.mark.parametrize(
    "text",
    [
        "残氧未超过100ppm",
        "残氧没有超过100ppm",
        "本批残氧尚未超过100ppm",
        "残氧并未高于100ppm",
        "昨天残氧曾经超过100ppm",
        "实测残氧不大于120ppm",
        "刮刀速度没超过12mm/s",
        "SPI体积从未低于95%",
        "残氧已超过0.01%",
        "残氧曾设定为80ppm",
        "残氧已经设为100ppm",
        "当前残氧120ppm",
    ],
)
def test_fact_is_nonexecutable(text):
    p = interpret(text)
    assert p["action"] == "statement" and p["speech"] == "fact"
    assert not p["params"] and not p["requires"] and not p["bindings"]
    assert not ready(p, [])
    dialog = ProjectDialog()
    dialog.preview("demo", "残氧目标90ppm")
    r = dialog.preview("demo", text)
    assert not r["instruction"] and r["memory"] == "empty"
    assert dialog.preview("demo", "100ppm")["action"] != "plan"


@pytest.mark.parametrize(
    "text",
    [
        "如果残氧超过100ppm就改为80ppm",
        "若残氧高于100ppm，请检查钢网",
        "一旦残氧超过100ppm就检查印刷",
        "残氧超过100ppm时仅查SPI面积",
        "假如残氧目标100ppm",
        "报告写着残氧目标100ppm",
        "供应商说请避免残氧超过100ppm",
        "文档原文：残氧必须超过100ppm",
        "说明书要求“残氧小于100ppm”",
        "请问残氧是否超过100ppm",
        "残氧会超过100ppm吗？",
        "残氧可能超过100ppm",
        "残氧未超过100ppm，并设定为80ppm",
        "残氧似乎应该超出100ppm",
        "建议不要避免残氧超过100ppm",
        "残氧应该介于100ppm或80ppm",
        "严禁残氧目标100ppm",
        "防止残氧80ppm",
        "残氧未超过100ppm，目标80ppm",
        "残氧绝非超过100ppm",
        "残氧未知前缀超过100ppm",
        "残氧超过100ppm待定",
        "防止残氧超过100ppm与SPI面积低于95%",
        "防止残氧与SPI面积低于95%",
        "残氧超过100ppm且低于50ppm",
        "请避免残氧超过100mm",
        "设备自动设定残氧100ppm",
        "如果残氧未超过100ppm则直接放行",
        "请避免残氧超过100ppm并启动加工",
    ],
)
def test_non_dispatch(text):
    class Forbidden(Local):
        async def stream(self, *args, **kwargs):
            pytest.fail("unexpected model call")
            yield {}

    async def drive(provider):
        async def execute(step):
            pytest.fail("unexpected tool")

        ctl = Controller("p", execute, True, lambda plan: None)
        result = [
            r async for r in intent_plan(ctl, "p", provider, asyncio.Event(), text)
        ]
        assert len(result) == 1 and result[0]["calls"] == result[0]["turns"] == 0
        assert result[0]["state"] in {"reject", "clarify", "statement"}

    p = interpret(text)
    assert p["action"] != "plan" and not p["requires"]
    with pytest.raises(ValueError):
        optimize_packet(packet(), p)
    asyncio.run(drive(None))
    asyncio.run(drive(Forbidden("http://127.0.0.1:8770/v1", "Qwen3-1.7B-Q8_0")))


def test_multiscope():
    text = "不用查走线，仅查残氧防止超过100ppm，并确保SPI面积至少98%，请避免刮刀速度低于10mm/s"
    p = interpret(text)
    assert p["action"] == "plan" and p["excluded"] == ["gap"]
    assert [(x["quantity"], x["role"], x["unit"]) for x in p["bindings"]] == [
        ("oxygen_ppm", "upper", "ppm"),
        ("spi_area", "lower", "%"),
        ("speed", "lower", "mm/s"),
    ]
    rows = {c["metric"]: c for c in optimize_packet(packet(), p)["checked"]}
    assert [rows[k]["after"] for k in ["oxygen", "spi_area", "speed"]] == [99, 100, 11]
    assert text[p["spans"][0]["start"] : p["spans"][0]["end"]] == "不用查走线"
    assert p["spans"][0]["negated"] is True
