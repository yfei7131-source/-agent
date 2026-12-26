import csv
import io
import json
from pathlib import Path
import pytest
from integration import board15 as b
from integration import native

D = Path(__file__).resolve().parents[2] / "samples/r15/sofle"


@pytest.fixture(scope="module")
def board():
    return native.parse((D / "Sofle.kicad_pcb").read_bytes())


def test_published_cam_is_not_a_build_certificate(board):
    idx = b.inspect(board, {}, published=True)
    assert idx["cam"]["state"] == "REJECT_CAM"
    assert idx["counts"]["tracks"] == 1697
    assert idx["counts"]["pads"] == 747 and idx["counts"]["holes"] == 686
    assert len(idx["rows"]) >= 1697 + 87 + 58
    assert not idx["release"]
    with pytest.raises(ValueError):
        b.inspect(
            native.parse((D / "prior.kicad_pcb").read_bytes()), {}, published=True
        )


def test_conflicting_csv_and_silent_unit_drift(board):
    c = b.template(board, "positions")
    r = list(csv.DictReader(io.StringIO(c.decode("utf-8-sig"))))
    assert len(r) == 85

    def test(rows):
        f = io.StringIO()
        w = csv.DictWriter(f, fieldnames=r[0])
        w.writeheader()
        w.writerows(rows)
        return b.inspect(board, {"positions.csv": f.getvalue().encode()})

    assert test(r)["attachments"]["positions"]["matched"] == 85
    for col, val in [("sha256", "f" * 64), ("x_mm", "NaN"), ("x_mm", "40mil")]:
        with pytest.raises(ValueError):
            test([{**r[0], col: val}])
    with pytest.raises(ValueError):
        test(r + r[:1])
    out = test([{**r[0], "x_mm": "0.0"}])
    assert out["attachments"]["positions"]["conflicts"] == 1
    assert any(x["domain"] == "DFA" and x["status"] == "FAIL" for x in out["rows"])
