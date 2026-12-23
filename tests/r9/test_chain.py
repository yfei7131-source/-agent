import asyncio
import json
from pathlib import Path

import pytest

from integration.joint import Joint
from integration.optimize import candidate
from integration.process import UNITS, assess
from integration.run7 import case


@pytest.mark.parametrize(
    "text",
    list(json.loads(Path("evidence/r9/red.json").read_bytes())["central"])
    + [
        "残氧目标100ppm",
        "残氧目标800ppm",
        "残氧实测700ppm，目标100ppm",
        "残氧上限160ppm",
    ],
)
def test_four_reports(text):
    p = json.loads(Path("samples/r7/control.json").read_bytes())
    p.setdefault("uncertainty", {})["oxygen"] = 1
    s = Joint("demo", Path("samples/r6/control.kicad_pcb").read_bytes(), packet=p)
    result = asyncio.run(case(s, None, text))
    assert result["state"] == "complete" and len(result["five_field_rows"]) == 4
    rules = {x["rule"] for x in s.result["rows"]}
    if "不检查走线" in text:
        assert "clearance" not in rules
    if "别检查板框" in text:
        assert "profile" not in rules
    if "不需要SPI" in text:
        assert "spi_volume" not in rules
    if text.startswith("残氧"):
        x = s.extras["process"]["checked"][0]
        assert x["before"] == 400 and x["after"] == (
            None if "800" in text else 160 if "上限" in text else 100
        )


@pytest.mark.parametrize("metric", list(UNITS))
@pytest.mark.parametrize(
    "value,expected,state",
    [
        (12, 12, "INSIDE"),
        (13, 13, "INSIDE"),
        (16, 13, "OUTSIDE"),
        (None, None, "BLOCKED"),
    ],
)
def test_intersection(metric, value, expected, state):
    item = assess(
        metric,
        value,
        UNITS[metric],
        ["synthetic material", 8, 14],
        ["synthetic machine", 10, 16],
        "synthetic trace",
        target=100 if "spi_" in metric else None,
    )
    c = candidate(item, 1)
    assert (
        c["state"] == state
        and c["after"] == expected
        and c["before"] == value
        and not c["release"]
    )
    if expected:
        assert c["band"] == [11, 13]


@pytest.mark.parametrize("metric", list(UNITS))
def test_no_window(metric):
    item = assess(
        metric,
        11,
        UNITS[metric],
        ["fixture", 10, 14],
        ["fixture", 10, 14],
        "fixture",
        target=100 if metric.startswith("spi") else None,
    )
    assert candidate(item, 2.1)["state"] == "INFEASIBLE"
