"""Independent set enumeration for integer gauges. Do not reuse optimizer arithmetic."""

import json
import operator
from decimal import Decimal
from pathlib import Path

import pytest

from integration.optimize import optimize_packet
from integration.planner import interpret


def solve(text, resolution=1, error=1):
    packet = json.loads(Path("samples/r7/control.json").read_bytes())
    packet.update(resolution={"oxygen": resolution}, uncertainty={"oxygen": error})
    return optimize_packet(packet, interpret(text))["checked"][0]


@pytest.mark.parametrize(
    "prefix", ["不", "不能", "不得", "不可", "不允许", "禁止", "严禁", "不应"]
)
@pytest.mark.parametrize(
    "expression,relation",
    [
        ("超过", operator.le),
        ("小于", operator.ge),
        ("大于等于", operator.lt),
        ("不超过", operator.gt),
    ],
)
def test_scope(prefix, expression, relation):
    c = solve("残氧" + prefix + expression + "100ppm")
    admissible = [
        n
        for n in range(351)
        if all(0 <= x <= 350 and relation(x, 100) for x in (n - 1, n + 1))
    ]
    assert c["feasible"] == [min(admissible), max(admissible)]
    assert c["before"] == 400 and c["after"] == max(admissible)
    assert not c["release"]


@pytest.mark.parametrize(
    "phrase,band",
    [
        ("100ppm>残氧", [1, 98]),
        ("100ppm>=残氧", [1, 99]),
        ("100ppm<残氧", [102, 349]),
        ("残氧不能高于0.01%", [1, 99]),
        ("残氧不要超过100ppm", [1, 99]),
        ("残氧不应低于40ppm且不得超过100ppm", [41, 99]),
        ("残氧至少40ppm，并且不得大于100ppm", [41, 99]),
        ("残氧40ppm至100ppm", [41, 99]),
        ("残氧范围[40,100)ppm", [41, 98]),
        ("残氧范围(40ppm,0.01%]", [42, 99]),
        ("40ppm<残氧≤100ppm", [42, 99]),
        ("100ppm>残氧>=40ppm", [41, 98]),
        ("残氧不得不小于100ppm", [1, 98]),
        ("残氧不得不超过100ppm", [102, 349]),
        ("残氧不能低于40ppm，且不能超过100ppm", [41, 99]),
        ("不用查走线，仅查残氧不能超过100ppm", [1, 99]),
    ],
)
def test_range(phrase, band):
    c = solve(phrase)
    assert c["feasible"] == band and c["after"] == band[1]


@pytest.mark.parametrize(
    "phrase",
    [
        "残氧不得低于100ppm，不得超过90ppm",
        "残氧不得超过100ppm，目标150ppm",
        "残氧范围[0,100)mm",
        "残氧不等于100ppm",
        "残氧100ppm以上或80ppm以下",
        "残氧不能小于大于100ppm",
        "残氧小于或等于100ppm或200ppm",
        "残氧100ppm与SPI面积100ppm",
        "残氧不是100ppm",
        "残氧不能超过",
        "残氧不能比100ppm高",
        "残氧不得超过0.01%XYZ",
        "残氧超过100ppm以下",
        "残氧100ppm低于",
        "残氧必须超过100ppm且不能超过100ppm",
        "只检查钢网，还要检查残氧",
        "不要查走线再查走线",
        "残氧不能超过100ppm以下",
    ],
)
def test_ambiguous(phrase):
    p = interpret(phrase)
    assert p["action"] != "plan" and not p["requires"]
    with pytest.raises(ValueError):
        optimize_packet({}, p)


def test_no_round_up_on_grid():
    c = solve("残氧禁止达到或超过100ppm", 0.1, 0.05)
    assert Decimal(str(c["after"])) + Decimal(".05") < 100 and c["after"] == 99.9
    assert solve("残氧不得超过0ppm")["after"] is None
    assert solve("残氧不得超过100ppm", error=None)["after"] is None


def test_negation_scope():
    p = interpret("不能查走线与板框，仅查残氧不能超过100ppm及SPI体积不得低于80%")
    assert p["action"] == "plan"
    assert p["excluded"] == ["gap", "outline"] and p["goals"] == [
        "oxygen",
        "spi_volume",
    ]
    assert [(x["role"], x["quantity"]) for x in p["bindings"]] == [
        ("upper", "oxygen_ppm"),
        ("lower", "spi_volume"),
    ]
    assert interpret("不要不查残氧")["goals"] == ["oxygen"]
    assert interpret("不得不查走线")["goals"] == ["gap"]
