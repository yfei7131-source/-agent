from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "module,symbol",
    [
        ("planner", "interpret"),
        ("queue", "ReviewQueue"),
        ("kit", "pair"),
        ("optimize", "candidate"),
        ("adjudication", "assess_row"),
        ("tooling", "generate"),
    ],
)
def test_public_interface(module, symbol):
    from importlib import import_module

    assert callable(getattr(import_module("integration." + module), symbol))


def test_planning_api():
    from integration import routes

    assert hasattr(routes, "PlanRequest")


def test_regression_matrix():
    assert 'cases("r8"' in Path("scripts/regression.py").read_text("utf-8")


@pytest.mark.parametrize(
    "text,expected",
    list(
        zip(
            [
                "给出10温区回流焊参数",
                "检查SPI体积和高度",
                "分析氮气残氧量",
                "检查钢网开口",
                "检查焊盘间距并核查引用来源",
            ],
            [
                ["reflow"],
                ["spi_height", "spi_volume"],
                ["oxygen"],
                ["aperture"],
                ["evidence", "pad_gap"],
            ],
            strict=True,
        )
    ),
)
def test_central(text, expected):
    from integration.planner import interpret

    p = interpret(text)
    assert p["action"] == "plan" and p["goals"] == expected
    if "reflow" in expected:
        assert p["params"] == {"zones": 10}
