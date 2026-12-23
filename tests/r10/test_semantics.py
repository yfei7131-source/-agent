import json
from pathlib import Path

import pytest

from integration.optimize import optimize_packet
from integration.planner import interpret


def solve(t, step=1, u=1):
    p = json.loads(Path("samples/r7/control.json").read_bytes())
    p.setdefault("uncertainty", {})["oxygen"] = u
    if step is not None:
        p["resolution"] = {"oxygen": step}
    return optimize_packet(p, interpret(t))["checked"][0]


@pytest.mark.parametrize(
    "op,role,strict",
    [
        ("小于", "upper", True),
        ("少于", "upper", True),
        ("<", "upper", True),
        (">", "lower", True),
        ("大于", "lower", True),
        ("不小于", "lower", False),
        ("不大于", "upper", False),
        ("至少", "lower", False),
        ("至多", "upper", False),
        ("不超过", "upper", False),
        ("不低于", "lower", False),
        ("≤", "upper", False),
        ("≥", "lower", False),
    ],
)
def test_bounds(op, role, strict):
    s = "残氧" + op + "100ppm"
    b = interpret(s)["bindings"][0]
    assert (b["role"], b["strict"]) == (role, strict)
    x = solve(s)
    assert x["feasible"] == (
        [101 + int(strict), 349] if role == "lower" else [1, 99 - int(strict)]
    )


@pytest.mark.parametrize(
    "q,step,want",
    [
        ("小于100ppm", None, None),
        ("小于100ppm", 1, 98),
        ("小于100ppm", 0.1, 98.9),
        ("小于100.15ppm", 0.1, 99.1),
        ("至多100ppm", 2, 98),
        ("小于2ppm", 1, None),
        ("至多2ppm", 1, 1),
        ("至少348ppm", 1, 349),
        ("大于348ppm", 1, None),
        ("目标100ppm", 1, 100),
        ("目标800ppm", 1, None),
        ("至少50ppm，至多60ppm", 1, 59),
        ("目标100.5ppm", 1, None),
    ],
)
def test_grids(q, step, want):
    x = solve("残氧" + q, step)
    assert x["after"] == want and x["before"] == 400
    if want is None:
        assert x["state"] in ("BLOCKED", "INFEASIBLE")


@pytest.mark.parametrize(
    "q",
    [
        "残氧至少120ppm，至多100ppm",
        "残氧小于100ppm，目标100ppm",
        "残氧大于10ppm，至多10ppm",
        "不用查残氧，仅查残氧",
        "残氧100ppm和走线100ppm",
        "残氧目标0.01mm",
    ],
)
def test_conflict(q):
    assert interpret(q)["action"] != "plan"


def test_trace():
    p = interpret("不用查残氧900ppm，仅查SPI面积80%")
    assert p["excluded"] == ["oxygen"] and p["params"] == {"spi_area": 80}
    assert [i["negated"] for i in p["spans"]] == [True, False]
    assert p["spans"][1]["end"] > p["spans"][1]["start"]
