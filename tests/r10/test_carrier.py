import pytest

from integration.carrier10 import assembly
from integration.design9 import read


@pytest.mark.parametrize("kind", ["reflow", "wave"])
@pytest.mark.parametrize(
    "patch",
    [
        {},
        {"shoe_x_mm": [132, 132]},
        {"placement_mm": 1},
        {"pin_mm": 2},
        {"support_mm": 0.01},
        {"thickness_tol_mm": 0.3},
        {"part_height_mm": 4},
        {"lift_mm": 2},
        {"slide_mm": 0.5},
        {"delta_C": 950},
        {"oversize_mm": 0},
        {"shoe_x_mm": [50, 90]},
    ],
)
def test_motion(kind, patch):
    src = read("samples/r9/design/geometry.json")
    cfg = read("samples/r10/design/parameters.json") | patch
    if patch:
        with pytest.raises(ValueError):
            assembly(src, cfg, kind)
    else:
        bodies, result = assembly(src, cfg, kind)
        assert (
            len(bodies) == 3 and result["vertical_gap_mm"] > 0 and not result["release"]
        )
