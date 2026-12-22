"""Hand oracles only. No production window, measured board or endorsed equipment."""

import pytest

from integration.process import UNITS, assess, stencil, thermal


@pytest.mark.parametrize("kind", list(UNITS))
@pytest.mark.parametrize("case", ["normal", "boundary", "outside", "missing"])
def test_band(kind, case):
    raw = {"normal": 10, "boundary": 12, "outside": 13, "missing": None}[case]
    opts = {}
    if kind.startswith("spi_"):
        opts["target"] = 10
    unit = UNITS[kind]
    # SPI uses percent of a distinct nominal dimension. Others compare in native units.
    factor = 10 if opts else 1
    y = assess(
        kind,
        raw,
        unit,
        ("lab material", 8 * factor, 14 * factor),
        ("lab machine", 7 * factor, 12 * factor),
        "fixture sensor",
        **opts,
    )
    assert (
        y["status"]
        == {
            "normal": "PASS",
            "boundary": "PASS",
            "outside": "FAIL",
            "missing": "UNKNOWN",
        }[case]
    )
    if raw is not None:
        assert abs(y["value"] - raw * factor) < 1e-5 and y["window"] == [
            8 * factor,
            12 * factor,
        ]
    assert not y["release"]


@pytest.mark.parametrize("zones", [8, 10, 12])
@pytest.mark.parametrize("peak", [220, 230, 235, None])
def test_profile(zones, peak):
    samples = [(0, 100), (10, 200), (20, peak), (40, 180)]
    limits = ("fixture material", 210, 230), ("fixture equipment", 205, 245)
    rows = thermal(zones, samples, 200, "TC-board", "coupon-1", {"peak": limits})
    assert rows["peak"]["status"] == (
        "UNKNOWN" if peak is None else "FAIL" if peak > 230 else "PASS"
    )
    if peak == 220:
        assert rows["tal"]["value"] == pytest.approx(20, abs=1e-5)
        assert rows["ramp"]["value"] == pytest.approx(10, abs=1e-5)
        assert rows["tal"]["status"] == "UNKNOWN"
    assert (
        thermal(zones, samples, 200, "setpoint", "oven", {"peak": limits})["peak"][
            "status"
        ]
        == "UNKNOWN"
    )


@pytest.mark.parametrize(
    ("gap", "expected"),
    [(0.2, "PASS"), (0.1, "PASS"), (0.09, "FAIL"), (None, "UNKNOWN")],
)
def test_aperture(gap, expected):
    def rect(x):
        return [(x, 0), (x + 0.4, 0), (x + 0.4, 0.2), (x, 0.2)]

    b = stencil(
        rect(0),
        0.1,
        [rect(0.4 + gap)] if gap is not None else [],
        "mm",
        "fixture artwork",
        {"bridge": (("lab", 0.1, 0.3), ("fixture", 0.08, 0.4))},
    )
    assert (
        abs(b["ratio"]["value"] - 2 / 3) < 1e-5
        and abs(b["volume"]["value"] - 0.008) < 1e-5
    )
    assert b["bridge"]["status"] == expected


def test_no_substitutions():
    a = ("lab", 1, 2)
    assert assess("speed", 1, "inch", a, a, "probe")["status"] == "UNKNOWN"
    assert (
        assess("speed", 1, "mm/s", a, ("machine", 3, 4), "probe")["status"]
        == "CONFLICT"
    )
    assert assess("speed", 1, "mm/s", a, None, "probe")["status"] == "UNKNOWN"
    assert (
        thermal(9, [(0, 0), (1, 2)], 1, "TC-board", "TC1", {})["peak"]["value"] is None
    )
    assert stencil([], 0, [], "mm", "", {})["ratio"]["status"] == "UNKNOWN"
