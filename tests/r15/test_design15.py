"""Public behavior and independent checks. No models, devices, network or CAD runtime."""

import csv
from copy import deepcopy
from decimal import Decimal

import pytest

from integration.design9 import read
from integration.design15 import CONTROL, FOLDER, ROOT, design_summary
from integration.design15_fixture import solve
from integration.process12 import audit
from scripts.design15 import chamber, variants

SHA = read(FOLDER / "stencil.json")["source"]
PRIOR = read(ROOT / "evidence/r6/boards.json")["prior"]["sha256"]


@pytest.mark.parametrize("zones", [8, 10, 12])
def test_separate_windows_with_raw_measurements(zones):
    p = chamber(read(FOLDER / "process.json"), zones)
    before = deepcopy(p)
    for name, expected, trial in variants(p):
        original = deepcopy(trial)
        result = design_summary(CONTROL, "process", trial)
        assert result["status"] == "HOLD" and not result["release"]
        assert result["state"] == expected, name
        assert result["metrics"]["observations"]["profile"] == trial["profile"]
        assert trial == original
        if name == "conveyor_conflict":
            binding = {"scope": p["scope"], "digest": CONTROL}
            assert audit(p, **binding) == audit(trial, **binding)
        if name == "feasible":
            metrics = result["metrics"]
            assert metrics["synthetic"] and len(metrics["chain"]["zones"]) == zones
            assert metrics["force_N_mm_at_observed_speed"] == [0.26625, 0.4775]
            assert metrics["chain"]["feasible_mm_s"] == [9.1, 10.9]
            # Independently bound dwell at all four length-speed corners in each zone.
            for section, actual in zip(
                p["profile"]["chain"]["sections"],
                metrics["chain"]["zones"],
                strict=True,
            ):
                t = [
                    (section["length"] + e) / (10 + s)
                    for e in (-0.2, 0.2)
                    for s in (-0.1, 0.1)
                ]
                assert actual["dwell_s"] == pytest.approx([min(t), max(t)], abs=1e-10)
            metrics["observations"]["profile"].clear()
            assert trial == original
    assert p == before


@pytest.mark.parametrize(
    "fault",
    [
        "chain-unit",
        "trace-gap",
        "clock",
        "missing-zone",
        "mixed-project",
        "wrong-board",
        "zero-speed",
        "negative-length",
    ],
)
def test_invalid_measurements(fault):
    p = read(FOLDER / "process.json")
    c = p["profile"]["chain"]
    if fault == "chain-unit":
        c["units"][1] = "m/s"
    if fault == "trace-gap":
        p["oxygen"]["samples"][-1][0] = 39
    if fault == "clock":
        p["oxygen"]["at_s"] = 1
    if fault == "missing-zone":
        c["sections"].pop()
    if fault == "mixed-project":
        p["scope"][0] = "outside"
    if fault == "wrong-board":
        p["sha256"] = SHA
    if fault == "zero-speed":
        c["speed"] = c["error"]
    if fault == "negative-length":
        c["sections"][0]["length"] = -1
    assert design_summary(CONTROL, "process", p)["state"] == "BLOCKED"


def test_never_use_synthetic_for_field():
    p = read(FOLDER / "process.json")
    assert design_summary(SHA, "process")["state"] == "BLOCKED"
    assert design_summary(SHA, "process", p, scope=p["scope"])["state"] == "BLOCKED"
    assert design_summary(SHA, "process", p)["state"] == "BLOCKED"


@pytest.mark.parametrize("kind", ["stencil", "reflow", "wave"])
def test_different_revision(kind):
    item = design_summary(PRIOR, kind)
    assert item["state"] == "BLOCKED" and not item["files"] and not item["metrics"]


def test_independent_decimal_foil_check():
    item = design_summary(SHA, "stencil")
    m = item["metrics"]
    assert item["state"] == "CANDIDATE" and not item["release"]
    assert m["before"]["failed"] == 18 and len(m["trials"]) == 6
    assert m["foil_mm"] == 0.115 and m["min_bridge_mm"] == pytest.approx(0.40891)
    bounds = read(FOLDER / "stencil.json")["packages"]
    with (FOLDER / "openings.csv").open(encoding="utf8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == len({r["id"] for r in rows}) == m["openings"] == 250
    assert sum(r["shape"] == "custom" for r in rows) == m["custom"] == 116
    for r in rows:
        spec = bounds[r["package"]]
        lo, hi = (Decimal(str(x)) for x in spec["dose_mm3"])
        a = Decimal(r["area_mm2"])
        t = Decimal(r["foil_mm"])
        assert lo <= a * (t - Decimal(".002")) <= a * (t + Decimal(".002")) <= hi
        assert a >= Decimal(str(spec["min_area_ratio"])) * Decimal(
            r["perimeter_mm"]
        ) * (t + Decimal(".002"))
        assert r["board"] == SHA and r["status"] == "HOLD"


def test_no_feasible_foil_cannot_offer_stale_files():
    result = design_summary(SHA, "stencil", {"foils_mm": [0.12, 0.13]})
    assert result["state"] == "INFEASIBLE" and not result["files"]
    assert design_summary(SHA, "wave", {"source": SHA})["state"] == "BLOCKED"


@pytest.mark.parametrize("kind", ["wave", "reflow"])
def test_assembly_with_negative_witness(kind):
    result = design_summary(SHA, kind)
    m = result["metrics"]
    assert result["state"] == ("BLOCKED" if kind == "wave" else "CANDIDATE")
    assert result["status"] == "HOLD" and not result["release"]
    assert (
        m["joints"] == 140
        and m["bottom_count"] == 124
        and min(m["margin_mm"].values()) > 0
    )
    assert m["before_hits"] == [1, 2, 3] and m["seat_margin_mm"] > 0
    picked = m["selected"]
    assert picked["bottom_reserve_mm"] == pytest.approx(0.05) and picked[
        "shoe_x_mm"
    ] == [112, 141]
    assert not picked["movement"]["worst"]["affected"]
    if kind == "wave":
        assert (
            len(m["projected_conflicts_mm"])
            == len(m["nominal_projection_witnesses"])
            == 2
        )
        assert not m["seal_verified"]
    src = read(ROOT / "samples/r9/design/geometry.json")
    native = read(ROOT / "evidence/r10/native10.json")
    study = read(ROOT / "samples/r12/design/tolerances.json")
    cfg = read(FOLDER / f"{kind}.json")
    for patch in (
        {"bottom_height_mm": 3},
        {"shoe_candidates_mm": [115]},
        {"maximum_depth_mm": 3.9},
    ):
        groups, log = solve(src, native, study, cfg | patch, kind)
        assert not groups and not log["selected"]


def test_no_arbitrary_file_or_kind():
    with pytest.raises(ValueError):
        design_summary(SHA, "../stencil")
