from copy import deepcopy
from itertools import product
from pathlib import Path

import pytest

from integration.design9 import read
from integration.fixture12 import interference, registration
from integration.paste12 import certify
from integration.process12 import audit
from integration.session import CONTROL


@pytest.fixture()
def p():
    return read("samples/r12/design/process.json")


def checked(p):
    original = deepcopy(p)
    r = audit(p, scope=["demo", "DEMO-R6", "control", "synthetic"], digest=CONTROL)
    assert p == original and len(r["rows"]) == 13 and not r["release"]
    assert len(r["coupled"]) == 5 and all(not x["release"] for x in r["coupled"])
    return {x["metric"]: x for x in r["coupled"]}


@pytest.mark.parametrize(
    "patch",
    [
        {"sha256": "0" * 64},
        {"scope": ["x", "DEMO-R6", "control", "synthetic"]},
        {"type": "field"},
    ],
)
def test_identity(p, patch):
    assert all(x["state"] == "BLOCKED" for x in checked(p | patch).values())


@pytest.mark.parametrize("zone", [8, 10, 12])
@pytest.mark.parametrize(
    "peak,state", [(220, "INSIDE"), (229, "INSIDE"), (230, "RISK"), (232, "OUTSIDE")]
)
def test_multi_tc(p, zone, peak, state):
    profile = p["profile"]
    other = profile["others"][0]
    profile["zones"] = other["zones"] = zone
    other["samples"][2][1] = peak
    row = checked(p)["tc_spread"]
    assert row["state"] == state
    assert row["interval"] == [max(0, peak - 220 - 2), peak - 220 + 2]
    assert row["responses"]["peak"]["interval"] == [219, peak + 1]


@pytest.mark.parametrize(
    "patch",
    [
        {"units": ["min", "°C"]},
        {"channel": "oven"},
        {"tc_error_C": None},
        {"sensor": "TC-1"},
        {"run": []},
        {"zones": 8},
        {"samples": [[0, 130], [12, 230], [20, 150]]},
    ],
)
def test_mismatched_tc(p, patch):
    p["profile"]["others"][0].update(patch)
    assert checked(p)["tc_spread"]["state"] == "BLOCKED"


@pytest.mark.parametrize(
    "o2,expected", [(349, "INSIDE"), (350, "RISK"), (352, "OUTSIDE"), (None, "BLOCKED")]
)
def test_oxygen(p, o2, expected):
    p["oxygen"]["samples"] = [[0, 50], [2, o2], [10, 90]]
    row = checked(p)["oxygen_trace"]
    assert row["state"] == expected
    if o2 is not None:
        assert row["before"] == (50 + o2 + 4 * (90 + o2)) / 10
    p["oxygen"]["units"] = ["s", "%"]
    assert checked(p)["oxygen_trace"]["state"] == "BLOCKED"


def test_spi(p):
    r = checked(p)
    assert r["spi_balance"]["state"] == "INFEASIBLE"
    assert r["transfer_pct"]["state"] == "OUTSIDE"
    p["spi_volume"]["value"] = 0.008
    r = checked(p)
    assert r["spi_balance"]["state"] == "COMPATIBLE"
    corners = [
        100 * (0.008 + i * 0.00001) / (0.08 * (0.1 + j * 0.002))
        for i, j in product([-1, 1], repeat=2)
    ]
    assert r["transfer_pct"]["interval"] == pytest.approx([min(corners), max(corners)])
    p["spi_height"]["basis"] = "peak"
    p["foil"]["run"] = ["demo-lot", "demo-cycle", "wrong"]
    r = checked(p)
    assert r["spi_balance"]["state"] == r["transfer_pct"]["state"] == "BLOCKED"


def test_print(p):
    r = checked(p)["impulse"]
    exact = [(0.5 + i * 0.01) / (8 + j * 0.25) for i, j in product([-1, 1], repeat=2)]
    assert r["state"] == "OUTSIDE" and r["interval"] == pytest.approx(
        [min(exact), max(exact)]
    )
    p["line_force"]["value"] = 0.4
    assert checked(p)["impulse"]["state"] == "RISK"
    p["speed"]["value"] = 10
    assert checked(p)["impulse"]["state"] == "INSIDE"
    p["limits"]["impulse"] = [["A", 0, 0.02], ["B", 0.03, 0.06]]
    assert checked(p)["impulse"]["state"] == "INFEASIBLE"
    p["uncertainty"]["speed"] = 10
    assert checked(p)["impulse"]["state"] == "BLOCKED"


@pytest.fixture(scope="module")
def study():
    return (
        read("samples/r9/design/geometry.json"),
        read("evidence/r10/native10.json"),
        read("samples/r10/design/parameters.json"),
        read("samples/r12/design/tolerances.json"),
    )


@pytest.mark.parametrize("kind", ["wave", "reflow"])
def test_collision(study, kind):
    src, native, cfg, trial = study
    variant = cfg | trial["variants"]["controlled" if kind == "wave" else "R11"]
    groups, result = registration(src, native, variant, trial, kind)
    assert result["geometric_candidate"] and not result["release"]
    assert result["nominal"]["checked"] == 140
    hits = interference(groups, variant, trial)
    assert hits["nominal"]["affected"] == [1, 2] and hits["worst"]["affected"] == [
        1,
        2,
        3,
    ]
    assert hits["worst"]["checks_per_direction"] == 32
    with pytest.raises(ValueError):
        registration(src, native | {"sha256": "x"}, variant, trial, kind)


def test_infeasible_mask(study):
    src, native, cfg, trial = study
    _, ref = registration(src, native, cfg | trial["variants"]["R11"], trial, "wave")
    assert ref["nominal"]["constraints_met"] and not ref["geometric_candidate"]
    assert len(ref["bottom_rejects"]) == 2 and ref["protected"] == 124
    assert ref["rotation_witnesses"]["0.01"]["blocked"] == 104
    assert ref["critical_gap_mm"] == pytest.approx(0.25)
    assert len(ref["conflicts"]) == 2 and ref["disk_mm"] > 0.125
    _, wide = registration(src, native, cfg | trial["variants"]["wider"], trial, "wave")
    assert not wide["geometric_candidate"] and not wide["port_rejects"]


@pytest.mark.parametrize("side,total,changed", [("F", 126, 10), ("B", 124, 8)])
def test_stencil_coverage(study, side, total, changed):
    src, native, cfg, trial = study
    custom = read("samples/r10/design/custom.json")
    text = Path(f"samples/r12/design/paste-{side}.svg").read_bytes()
    r = certify(src, custom, native, cfg, trial, side, observed=text)
    assert r["count"] == total and r["custom"] == 58
    assert r["changed"] == r["witnesses_before"] == changed
    assert r["min_margin_mm"] > 0 and r["min_bridge_mm"] > 0.4
    assert r["volume_delta_mm3"] < 0 and not r["release"]
    wrong = trial | {"source": "wrong"}
    with pytest.raises(ValueError):
        certify(src, custom, native, cfg, wrong, side, observed=text)
