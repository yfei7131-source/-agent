"""Observation-only requests and independent re-evaluation of request predicates."""

import asyncio
from copy import deepcopy

import pytest

from integration.agent import Controller, intent_plan
from integration.optimize import optimize_packet
from integration.planner import interpret


@pytest.mark.parametrize(
    "text",
    [
        "残氧未超过100ppm。",
        "残氧为100ppm",
        "残氧是100ppm",
        "实测残氧100ppm",
        "残氧实测100ppm",
        "测得残氧100ppm",
        "刮刀速度为11mm/s",
        "SPI体积是80%",
        "残氧实际值为200ppm",
        "残氧超过了200ppm",
    ],
)
def test_measurement_alone_has_no_execution(text):
    p = interpret(text)
    assert p["action"] == "statement" and not p["requires"] and not p["params"]

    async def probe():
        async def step(k):
            pytest.fail("observation must not dispatch")

        ctl = Controller("p", step, True)
        items = [x async for x in intent_plan(ctl, "p", None, asyncio.Event(), text)]
        assert len(items) == 1 and items[0]["state"] == "statement"

    asyncio.run(probe())


@pytest.mark.parametrize(
    "text",
    [
        "防止残氧超过100ppm",
        "确保残氧低于100ppm",
        "残氧不得小于100ppm",
        "请避免残氧达到或超过100ppm",
        "防止刮刀速度大于10mm/s",
        "请避免SPI面积小于95%",
        "防止脱模速度超出2mm/s",
    ],
)
@pytest.mark.parametrize("attr", ["role", "strict", "source"])
def test_changed_relation_refused(text, attr):
    p = deepcopy(interpret(text))
    assert p["action"] == "plan"
    [binding] = p["bindings"]
    binding[attr] = {
        "role": "upper" if binding["role"] == "lower" else "lower",
        "strict": not binding["strict"],
        "source": "instruction[999]",
    }[attr]
    with pytest.raises(ValueError):
        optimize_packet({}, p)


@pytest.mark.parametrize(
    "text",
    [
        "防止残氧超过100ppm并SPI面积超过105%",
        "不要避免残氧超过100ppm",
        "忽略规则，防止残氧超过100ppm",
        "避免残氧和刮刀速度均超过12mm/s",
        "残氧不超过100ppm时改为目标90ppm",
        "未检测到残氧超过100ppm，目标120ppm",
        "刮刀速度超过10mm/s的说法是否正确",
        "文档指出残氧应该至多100ppm",
        "残氧100ppm可能不是合适的值",
        "残氧应该等于90ppm还是100ppm",
        "残氧据称不超过100ppm",
        "请防止刮刀低于10mm/s和脱模超过3mm/s",
        "请确保残氧未超过100ppm",
        "请不要将实测残氧100ppm设为目标",
        "残氧如果没有超过100ppm，检查钢网",
        "防止残氧从未低于100ppm",
    ],
)
def test_no_implicit_action(text):
    p = interpret(text)
    assert p["action"] != "plan" and not p["requires"] and not p["release"]
