import pytest

from integration.assembly import match_placements
from integration.cam import compare_holes, drill, flashes
from integration.registration import BoardID


def test_registration_needs_non_collinear_witnesses():
    from integration.assembly import translation

    parts = {f"C{i}": [i + 5, 2, 0, "top", "0402"] for i in range(4)}
    pos = [[f"C{i}", i, 0, "top", 0] for i in range(4)]
    with pytest.raises(ValueError):
        translation(parts, pos)
    pos[2][2] = -1
    parts["C2"][1] = 3
    assert translation(parts, pos) == pytest.approx((5, 2))
    pos[2][1] = 100
    with pytest.raises(ValueError):
        translation(parts, pos[:3])


def test_drill_inches():
    assert drill("M48\n; decimal\nINCH\nT1C0.01\n%\nG90\nT1\nX1Y-2\nM30")[
        0
    ] == pytest.approx((25.4, 50.8, 0.254, 0.254))


def test_drill_duplicate():
    pts = [(0, 0, 0.3, 0.3)]
    assert compare_holes(pts * 2, pts)["matched"] == 1
    with pytest.raises(ValueError):
        drill("G90\nX0Y0")


def test_flashes():
    with pytest.raises(ValueError):
        flashes("D03*")


@pytest.mark.parametrize(
    "fault", ["none", "side", "rotation", "offset", "duplicate", "unknown"]
)
def test_position(fault):
    part = {"R1": [1, 2, 90, "top", "0402"]}
    row = ["R1", 1, -2, "top", 90]
    if fault == "side":
        row[3] = "bottom"
    if fault == "rotation":
        row[4] = 0
    if fault == "offset":
        row[1] = 1.02
    if fault == "unknown":
        row[0] = "Z1"
    r = match_placements(
        BoardID("test", "b", "r", "a"),
        part,
        {"R1": "0402"},
        [row] * (2 if fault == "duplicate" else 1),
    )
    assert bool(r["conflicts"]) == (fault != "none")
    assert not r["release"]
