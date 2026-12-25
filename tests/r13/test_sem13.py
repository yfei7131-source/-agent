"""R13-05: cross-expression exclusion, compound exclusion and multi-turn recall.

Synthetic Chinese instruction grammar only; no model, no network.
"""

import json
from pathlib import Path

import pytest

from integration.dialog11 import ProjectDialog
from integration.optimize import optimize_packet
from integration.planner import interpret

APERTURE_ONLY = [
    "走线不用看，只看钢网",
    "走线就不看了，改查钢网",
    "跳过走线检查，只查钢网",
    "别检查走线，仅检查钢网",
    "不做走线检查，只做钢网检查",
    "走线检查免了，只查钢网",
    "无需走线检查，仅核查钢网",
    "排除走线，只查钢网开口",
    "走线不用查，钢网要查",
    "先不查走线，只查钢网",
    "不要查走线，查钢网",
    "不看走线，看钢网",
    "无需查看走线；只核对钢网开口",
    "走线不要检查，钢网需要检查",
    "别管走线了，只查钢网",
]


def packet():
    p = json.loads(Path("samples/r7/control.json").read_bytes())
    limits = dict.fromkeys(("oxygen", "speed", "spi_area", "spi_volume", "spi_height"), 1)
    p.update(resolution=limits, uncertainty=limits)
    return p


@pytest.mark.parametrize("text", APERTURE_ONLY)
def test_cross_expression_excludes_trace_only(text):
    p = interpret(text)
    assert p["action"] == "plan"
    assert p["goals"] == ["aperture"] and p["excluded"] == ["gap"]
    assert p["bindings"] == [] and p["missing"] == [] and p["release"] is False


COMPOUND = [
    (
        "不查走线也不查焊盘间距，只查钢网",
        ["aperture"],
        ["gap", "pad_gap"],
        [],
    ),
    (
        "不走线检查，也不用查焊盘间距，只查钢网",
        ["aperture"],
        ["gap", "pad_gap"],
        [],
    ),
    (
        "不用查走线和焊盘间距，只查残氧，防止超过100ppm",
        ["oxygen"],
        ["gap", "pad_gap"],
        [("oxygen_ppm", "upper", False, 100.0)],
    ),
    (
        "走线、焊盘间距都不看，只看残氧不超过100ppm",
        ["oxygen"],
        ["gap", "pad_gap"],
        [("oxygen_ppm", "upper", False, 100.0)],
    ),
    (
        "走线和焊盘间距都别查了，只查残氧防止超过100ppm",
        ["oxygen"],
        ["gap", "pad_gap"],
        [("oxygen_ppm", "upper", False, 100.0)],
    ),
    (
        "无需检查走线与焊盘间距；仅确认残氧目标90ppm",
        ["oxygen"],
        ["gap", "pad_gap"],
        [("oxygen_ppm", "target", False, 90.0)],
    ),
    (
        "别查走线和焊盘间距，只查SPI面积至少98%",
        ["spi_area"],
        ["gap", "pad_gap"],
        [("spi_area", "lower", False, 98.0)],
    ),
    (
        "不核查走线、焊盘间距，只看钢网和残氧不超过100ppm",
        ["aperture", "oxygen"],
        ["gap", "pad_gap"],
        [("oxygen_ppm", "upper", False, 100.0)],
    ),
    (
        "不用查走线，仅查残氧防止超过100ppm，并确保SPI面积至少98%，请避免刮刀速度低于10mm/s",
        ["oxygen", "printing", "spi_area"],
        ["gap"],
        [
            ("oxygen_ppm", "upper", False, 100.0),
            ("spi_area", "lower", False, 98.0),
            ("speed", "lower", False, 10.0),
        ],
    ),
]


@pytest.mark.parametrize("text,goals,excluded,binds", COMPOUND)
def test_compound_exclusion_keeps_every_positive_constraint(text, goals, excluded, binds):
    p = interpret(text)
    assert p["action"] == "plan" and p["missing"] == []
    assert p["goals"] == goals and p["excluded"] == excluded
    got = [(b["quantity"], b["role"], b["strict"], b["value"]) for b in p["bindings"]]
    assert sorted(got) == sorted(binds)
    assert p["release"] is False


@pytest.mark.parametrize(
    "text,metric,after,feasible",
    [
        ("不用查走线和焊盘间距，只查残氧，防止超过100ppm", "oxygen", 99.0, [1.0, 99.0]),
        ("走线、焊盘间距都不看，只看残氧不超过100ppm", "oxygen", 99.0, [1.0, 99.0]),
        ("无需检查走线与焊盘间距；仅确认残氧目标90ppm", "oxygen", 90.0, [1.0, 349.0]),
        ("别查走线和焊盘间距，只查SPI面积至少98%", "spi_area", 100.0, [99.0, 104.0]),
    ],
)
def test_compound_exclusion_feeds_optimizer_without_excluded_rows(
    text, metric, after, feasible
):
    p = interpret(text)
    out = optimize_packet(packet(), p)
    rows = {c["metric"]: c for c in out["checked"]}
    assert set(rows) == {metric}
    assert (rows[metric]["after"], rows[metric]["feasible"]) == (after, feasible)
    assert rows[metric]["release"] is False


def test_shared_negator_retracts_listed_item_span():
    text = "走线、焊盘间距都不看，只看残氧不超过100ppm"
    p = interpret(text)
    first = p["spans"][0]
    assert first["negated"] is True and first["goals"] == []
    assert text[first["start"] : first["end"]] == "走线"
    assert p["spans"][1]["negated"] is True and p["spans"][1]["goals"] == ["pad_gap"]


def test_multi_goal_after_exclusion_optimizes_all_positive_targets():
    text = "不用查走线，仅查残氧防止超过100ppm，并确保SPI面积至少98%，请避免刮刀速度低于10mm/s"
    p = interpret(text)
    rows = {c["metric"]: c for c in optimize_packet(packet(), p)["checked"]}
    assert {"oxygen", "spi_area", "speed"} <= set(rows)
    assert [rows[k]["after"] for k in ("oxygen", "spi_area", "speed")] == [99.0, 100.0, 11.0]
    assert all(x["release"] is False for x in rows.values())


# ----------------------------------------------------- negative controls


@pytest.mark.parametrize(
    "text",
    [
        "不做走线检查",
        "走线检查免了",
        "走线不用查",
        "防止超过100ppm",
        "改查钢网并放行",
        "无需检查走线，只查钢网并写入",
        "走线、焊盘间距都不看，只看残氧不超过100ppm并启动加工",
        "改查残氧不超过100ppm后发布审批",
    ],
)
def test_negative_controls_never_dispatch(text):
    p = interpret(text)
    assert p["action"] in ("reject", "clarify", "statement")
    assert p["action"] != "plan" and not p["requires"]


@pytest.mark.parametrize("text", ["走线不用查", "不做走线检查", "走线检查免了", "不核查走线"])
def test_exclusion_only_is_not_executable(text):
    p = interpret(text)
    assert p["action"] in ("reject", "clarify")
    assert p["goals"] == [] and p.get("requires", {}) == {}


# ----------------------------------------------------- multi-turn recall


def test_followup_restates_oxygen_upper_bound():
    d = ProjectDialog()
    first = d.preview("p", "残氧目标90ppm")
    assert first["action"] == "plan" and first["memory"] == "stored"
    second = d.preview("p", "改成不超过100ppm")
    assert second["action"] == "plan" and second["memory"] == "recalled"
    assert second["instruction"] == "残氧不超过100ppm"
    [b] = second["bindings"]
    assert (b["quantity"], b["role"], b["strict"], b["value"]) == (
        "oxygen_ppm",
        "upper",
        False,
        100.0,
    )


def test_followup_prevention_verb_stays_an_upper_bound():
    d = ProjectDialog()
    assert d.preview("q", "只查残氧")["action"] == "plan"
    r = d.preview("q", "防止超过100ppm")
    assert r["action"] == "plan" and r["memory"] == "recalled"
    assert r["instruction"] == "防止残氧超过100ppm"
    [b] = r["bindings"]
    assert (b["quantity"], b["role"], b["strict"], b["value"]) == (
        "oxygen_ppm",
        "upper",
        False,
        100.0,
    )
    row = optimize_packet(packet(), r)["checked"][0]
    assert (row["after"], row["feasible"]) == (99.0, [1.0, 99.0])


def test_followup_after_amendment_keeps_explicit_avoid_verb():
    d = ProjectDialog()
    d.preview("r", "残氧目标90ppm")
    r = d.preview("r", "改为避免超过95ppm")
    assert r["action"] == "plan" and r["instruction"] == "避免残氧超过95ppm"
    assert r["bindings"][0]["role"] == "upper" and r["bindings"][0]["value"] == 95.0


def test_followup_memory_expires_and_is_per_project():
    now = [0.0]

    def clock():
        return now[0]

    d = ProjectDialog(clock=clock)
    assert d.preview("a", "残氧目标90ppm")["memory"] == "stored"
    assert d.preview("a", "不超过100ppm")["memory"] == "recalled"
    assert d.preview("b", "不超过100ppm")["memory"] == "empty"
    d.preview("a", "残氧目标90ppm")
    now[0] = 301.0
    expired = d.preview("a", "不超过100ppm")
    assert expired["memory"] == "empty" and expired["action"] == "clarify"
    assert expired["bindings"] == [] and expired["instruction"] == ""