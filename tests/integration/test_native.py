import hashlib
from pathlib import Path

import pytest

from integration.native import calculate, metrics, parse
from mfg.geometry import board

CONTROL = (
    Path(__file__).resolve().parents[2] / "samples/r6/control.kicad_pcb"
).read_bytes()


def test_import():
    with pytest.raises(ValueError):
        board(CONTROL)
    x = parse(CONTROL)
    assert x["sha256"] == hashlib.sha256(CONTROL).hexdigest()
    assert x["pads"][0]["xy"] == pytest.approx([12, 4], abs=1e-6)
    assert x["pads"][0]["local"] == [1, 2, 90] and x["pads"][0]["net"] == 1
    assert x["outline"][0] == [[0, 0], [20, 0]]
    assert x["copper"] == ["F.Cu", "B.Cu"]
    assert x["holes"][0]["drill"] == [0.3]
    assert len(x["paste"]) == 1 and x["closed"]
    y = calculate(x)
    assert y["gate"] == "BLOCKED" and not y["release"]
    assert {r["domain"] for r in y["rows"]} == {"DFM", "SMT", "stencil", "NPI"}
    assert y["rows"][0]["value"] == 0.19 and y["rows"][0]["status"] == "FAIL"
    assert all(r["status"] == "UNKNOWN" for r in y["rows"] if r["domain"] == "stencil")
    assert y["rows"][0]["xy"] == [1, 1]


@pytest.mark.parametrize(
    "old,new",
    [
        (b"20171130", b"20240108"),
        (b"(net 1 GND)", b"(net 3 GND)"),
        (b"0.19", b"-1"),
        (b"modules 1", b"modules 3"),
        (b"(version 20171130)", b"(version 20171130) (version 20240108)"),
    ],
)
def test_reject(old, new):
    with pytest.raises(ValueError):
        parse(CONTROL.replace(old, new, 1))


def test_exact_and_no_evidence():
    y = calculate(
        parse(CONTROL.replace(b"0.19", b"0.2").replace(b"B.Paste B.Mask", b"B.Mask"))
    )
    assert y["rows"][0]["status"] == "PASS"
    assert y["coverage"]["paste"] == 0 and y["gate"] == "BLOCKED"
    assert not any(r.get("effective") for r in y["rows"])


def test_dimension():
    a, b = metrics(0.4, 0.2, 0.1, ("mm", "mm", "mm"))
    assert abs(a - 2 / 3) < 1e-5 and abs(b - 0.008) < 1e-5
    assert metrics(400, 200, 100, ("um",) * 3) == pytest.approx((a, b))
    for x in (0, -1, float("inf"), float("nan")):
        with pytest.raises(ValueError):
            metrics(0.4, x, 0.1, ("mm",) * 3)
    with pytest.raises(ValueError):
        metrics(0.4, 200, 0.1, ("mm", "um", "mm"))


def test_gap_keeps_raw_position():
    result = calculate(parse(CONTROL.replace(b"end 0 0", b"end 0 0.0006")))
    row = next(r for r in result["rows"] if r["rule"] == "profile")
    assert row["status"] == "FAIL" and result["gap_mm"] == pytest.approx(0.0006)
    assert row["xy"] in ([0, 0], [0, 0.0006])
