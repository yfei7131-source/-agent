"""Independent limits, nominal geometry and deliberately adversarial process records."""

from copy import deepcopy
from itertools import combinations, product
from random import Random

import pytest

from integration.design9 import read
from integration.fixture11 import margins, motion, swept_contact
from integration.process import thermal
from integration.process11 import audit


@pytest.fixture()
def packet():
    return read("samples/r11/process.json")


def rows(packet):
    original = deepcopy(packet)
    result = audit(packet)
    assert original == packet and not result["release"] and result["status"] == "HOLD"
    assert len(result["rows"]) == 13 and not any(x["release"] for x in result["rows"])
    return {r["metric"]: r for r in result["rows"]}


@pytest.mark.parametrize(
    "key",
    [
        "speed",
        "line_force",
        "separation",
        "oxygen",
        "spi_area",
        "spi_volume",
        "spi_height",
    ],
)
@pytest.mark.parametrize(
    "value,expected",
    [(10, "INSIDE"), (11, "INSIDE"), (12, "RISK"), (14, "OUTSIDE"), (None, "BLOCKED")],
)
def test_interval(packet, key, value, expected):
    spi = key.startswith("spi_")
    packet["limits"][key] = [["M", 7, 12], ["E", 8, 13]]
    packet[key].update(value=value, target=100)
    packet["raw_uncertainty" if spi else "uncertainty"][key] = 1
    packet["target_uncertainty"][key] = 0
    row = rows(packet)[key]
    assert row["state"] == expected
    if value is not None:
        exact = [x for x in range(16) if all(8 <= x + i <= 12 for i in (-1, 1))]
        assert row["feasible"] == [min(exact), max(exact)]
    packet[key]["unit"] = "unexpected"
    assert rows(packet)[key]["state"] == "BLOCKED"


@pytest.mark.parametrize(
    "key",
    [
        "speed",
        "line_force",
        "separation",
        "oxygen",
        "spi_volume",
        "spi_height",
        "spi_area",
    ],
)
def test_no_overlap(packet, key):
    packet["limits"][key] = [["M", 1, 2], ["E", 3, 4]]
    row = rows(packet)[key]
    assert row["state"] == "INFEASIBLE" and row["feasible"] is None


def test_spi_joint(packet):
    r = rows(packet)
    assert r["spi_area"]["state"] == "INFEASIBLE"
    assert r["oxygen"]["before"] == 400 and r["oxygen"]["feasible"] == [1, 349]
    for k in ["spi_area", "spi_volume", "spi_height"]:
        x, t = packet[k]["value"], packet[k]["target"]
        u, e = packet["raw_uncertainty"][k], packet["target_uncertainty"][k]
        ratios = [
            100 * (x + i * u) / (t + j * e) for i, j in product([-1, 1], repeat=2)
        ]
        assert r[k]["interval"] == pytest.approx([min(ratios), max(ratios)])
        packet["target_uncertainty"][k] = t
        assert rows(packet)[k]["state"] == "BLOCKED"


@pytest.mark.parametrize("z", [8, 10, 12])
@pytest.mark.parametrize(
    "peak,expected",
    [
        (220, "INSIDE"),
        (229, "INSIDE"),
        (230, "RISK"),
        (232, "OUTSIDE"),
        (None, "BLOCKED"),
    ],
)
def test_measured(packet, z, peak, expected):
    p = packet["profile"]
    p.update(zones=z, samples=[[0, 180], [12, peak], [40, 180]])
    r = rows(packet)
    assert r["peak"]["state"] == expected
    if peak is not None:
        tal = [40 * (peak + d - 200) / (peak - 180) for d in [-1, 1]]
        assert r["tal"]["interval"] == pytest.approx(tal, abs=1e-10)
        assert r["ramp"]["interval"] == pytest.approx(
            [(peak - 182) / 12, (peak - 178) / 12]
        )
    p.update(channel="setpoint")
    assert rows(packet)["peak"]["state"] == "BLOCKED"


@pytest.mark.parametrize(
    "change",
    [
        {"samples": [[0, 200], [2, 220], [4, 180]]},
        {"samples": [[0, 100], [0, 101]]},
        {"units": ["min", "°C"]},
        {"tc_error_C": -1},
        {"zones": 9},
    ],
)
def test_thermal_invalid(packet, change):
    packet["profile"].update(change)
    assert all(rows(packet)[k]["state"] == "BLOCKED" for k in ["peak", "tal", "ramp"])


def test_convex_hull_bound(packet):
    rng = Random(117)
    for _ in range(40):
        samples = [
            [0, 120],
            *[[i * i, rng.randint(140, 270)] for i in range(1, 18)],
            [350, 165],
        ]
        u = rng.randint(0, 8)
        packet["profile"].update(samples=samples, tc_error_C=u)
        r = rows(packet)
        lo = max(
            (b - a - 2 * u) / (s - t) for (t, a), (s, b) in combinations(samples, 2)
        )
        hi = max(
            (b - a + 2 * u) / (s - t) for (t, a), (s, b) in combinations(samples, 2)
        )
        assert r["ramp"]["interval"] == pytest.approx([lo, hi], abs=1e-10)
        for i in [-1, 1]:
            trial = [[t, y + i * u] for t, y in samples]
            tal = thermal(10, trial, 200, "TC-board", "test", {})["tal"]["value"]
            assert r["tal"]["interval"][int(i > 0)] == pytest.approx(tal, abs=1e-10)


def test_foil(packet):
    r = rows(packet)
    assert r["bridge"]["state"] == "RISK"
    assert r["volume"]["interval"] == pytest.approx([0.08 * 0.098, 0.08 * 0.102])
    assert r["ratio"]["interval"] == pytest.approx(
        [0.08 / (1.2 * 0.102), 0.08 / (1.2 * 0.098)]
    )
    assert r["bridge"]["interval"] == pytest.approx([0.09, 0.11])
    packet["foil"].update(thickness_error_mm=0.1)
    assert rows(packet)["ratio"]["state"] == "BLOCKED"


@pytest.mark.parametrize("kind", ["wave", "reflow"])
def test_fixture(kind):
    src = read("samples/r9/design/geometry.json")
    cfg = read("samples/r10/design/parameters.json")
    study = read("samples/r11/fixture/study.json")
    if kind == "wave":
        _, ref = margins(src, cfg, kind, 0)
        assert len(ref["rejected_indices"]) == 140
        _, thin = margins(src, cfg | {"oversize_mm": 0.24}, kind, 0.02)
        assert (
            not thin["constraints_met"] and thin["min_reserve_mm"]["between_holes"] < 0
        )
        cfg["oversize_mm"] = study["wave_oversize_mm"]
    groups, r = margins(src, cfg, kind, 0.02)
    assert r["constraints_met"] and not r["release"] and r["checked"] == 140
    if kind == "wave":
        assert r["min_reserve_mm"]["port"] == pytest.approx(
            0.225 - 0.02 - r["drift_mm"]
        )
    _, bad = margins(src, cfg | {"placement_mm": 0.18}, kind, 0.09)
    assert not bad["constraints_met"]
    assert not motion(groups, cfg, [[120, 35, 6, 122, 37, 8]])
    # Both end poses clear. Mid-lift interference with a hypothetical overhang.
    hits = motion(groups, cfg, [[114, 36, 6.2, 115, 37, 7.0]])
    assert any(
        h["stage"] == "lift" and 0 < h["forward"][0] < h["forward"][1] < 1 for h in hits
    )
    assert any(
        h["stage"] == "slide"
        for h in motion(groups, cfg, [[114, 33.4, 9, 115, 33.6, 9.2]])
    )


def test_interval_intersection():
    assert swept_contact([0] * 3 + [1] * 3, [2, 0, 0, 3, 1, 1], [4, 0, 0]) == [
        0.25,
        0.75,
    ]
    assert swept_contact([0] * 3 + [1] * 3, [2, 5, 0, 3, 6, 1], [4, 4, 0]) is None
    with pytest.raises(ValueError):
        swept_contact([0] * 6, [0] * 6, [0] * 3)


def test_equal_foil_limit(packet):
    packet["foil"].update(position_error_mm=0)
    assert rows(packet)["bridge"]["state"] == "INSIDE"
