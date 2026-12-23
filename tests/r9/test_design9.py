from pathlib import Path

import pytest

from integration.design9 import check_foil, fixture, foil, read

d = Path("samples/r9/design")
s = read(d / "geometry.json")
cfg = read(d / "parameters.json")


@pytest.mark.parametrize("kind", ["reflow", "wave"])
@pytest.mark.parametrize(
    "change",
    [
        {},
        {"placement_mm": 1},
        {"base_mm": 0},
        {"pocket_mm": 2},
        {"closure_mm": 0},
        {"support_mm": 0},
        {"oversize_mm": 3},
        {"pin_hole_radius": 3},
    ],
)
def test_frame(kind, change):
    if change:
        with pytest.raises(ValueError):
            fixture(s, {**cfg, **change}, kind)
    else:
        layers, a = fixture(s, cfg, kind)
        assert len(layers) == 2 and a["targets"] == 140 and a["status"] == "HOLD"
        assert a["window_area"] == pytest.approx(
            read(d / "readback.json")[kind]["window_area"], abs=1e-6
        )


@pytest.mark.parametrize("side", ["F", "B"])
def test_stencil(side):
    doc, r = foil(s, cfg, side)
    assert len(r["rejected"]) == 58
    assert doc == (d / ("paste-" + side + ".svg")).read_text()
    assert not r["material_verified"]
    with pytest.raises(ValueError):
        check_foil(s, cfg, side, doc.replace("polygon", "invalid", 1))
    with pytest.raises(ValueError):
        check_foil(s, dict(cfg, bridge_mm=1), side, doc)
    with pytest.raises(ValueError):
        foil(s, dict(cfg, scale=2), side)
    assert foil(s, dict(cfg, foil_mm=None), side)[1]["rows"][0]["volume_mm3"] is None
