import json
from pathlib import Path

import pytest

from integration.optimize import optimize_packet
from integration.planner import interpret


@pytest.mark.parametrize(
    "text,goals,params",
    [
        ("不检查走线，只检查钢网", ["aperture"], {}),
        ("核查氮气纯度99.999%", ["purity"], {"purity_pct": 99.999}),
        ("检查残氧量及SPI体积80%", ["oxygen", "spi_volume"], {"spi_volume": 80}),
        ("复核钢网厚度0.12mm与焊盘间距", ["aperture", "pad_gap"], {"foil_mm": 0.12}),
        ("检查刮刀速度50mm/s并核查脱模", ["printing"], {"speed": 50}),
        ("别检查板框，只核查引用", ["evidence"], {}),
        ("不需要SPI体积，只核对SPI面积", ["spi_area"], {}),
        ("不要核对残氧900ppm，只查SPI面积70%", ["spi_area"], {"spi_area": 70}),
        (
            "SPI体积80%和高度90%",
            ["spi_height", "spi_volume"],
            {"spi_volume": 80, "spi_height": 90},
        ),
        (
            "请检查刮刀速度15mm/s及脱模速度4mm/s",
            ["printing"],
            {"speed": 15, "separation": 4},
        ),
        ("残氧实测500ppm，目标100ppm", ["oxygen"], {"oxygen_ppm": 100}),
    ],
)
def test_goal(text, goals, params):
    p = interpret(text)
    assert (
        p["action"] == "plan"
        and p["goals"] == goals
        and p["params"] == params
        and not p["release"]
    )
    assert all(
        b["unit"] and b["process"] and b["object"] and b["source"]
        for b in p["bindings"]
    )


@pytest.mark.parametrize(
    "text,state,after",
    [
        ("残氧目标100ppm", "TARGET", 100),
        ("残氧目标800ppm", "INFEASIBLE", None),
        ("残氧目标1ppm", "TARGET", 1),
        ("残氧目标349ppm", "TARGET", 349),
        ("残氧上限800ppm", "LIMIT", 349),
        ("残氧上限100ppm", "LIMIT", 100),
        ("残氧实测800ppm", "OBSERVED", None),
        ("残氧目标0ppm", "INFEASIBLE", None),
        ("残氧设定90ppm", "SETTING", 90),
    ],
)
def test_oxygen(text, state, after):
    packet = json.loads(Path("samples/r7/control.json").read_bytes())
    packet.setdefault("uncertainty", {})["oxygen"] = 1
    r = optimize_packet(packet, interpret(text))
    c = r["checked"][0]
    assert (c["state"], c["after"], c["before"]) == (state, after, 400)
    assert c["band"] == [1, 349] and not r["release"]


@pytest.mark.parametrize(
    "q",
    [
        "残氧100",
        "钢网厚度0.1",
        "焊盘净距和走线间距均为1mm",
        "残氧100ppm或800ppm",
        "残氧范围100-200ppm",
        "SPI体积80",
        "氮气纯度120%",
        "残氧100mm",
        "残氧高于200ppm",
    ],
)
def test_doubt(q):
    assert interpret(q)["action"] != "plan"


def test_tamper():
    p = interpret("残氧目标100ppm")
    p["params"]["oxygen_ppm"] = 800
    with pytest.raises(ValueError):
        optimize_packet({}, p)
