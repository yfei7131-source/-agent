import json
from pathlib import Path

import pytest

from integration.adjudication import pad_distance
from integration.joint import track
from integration.planner import interpret
from integration.queue import ReviewQueue
from integration.tooling import generate, readback

base = Path("samples/r8")
kinds = ["stencil", "reflow", "wave"]


def spec(name):
    return json.loads((base / (name + ".json")).read_bytes())


@pytest.mark.parametrize("kind", kinds)
def test_regenerate(kind):
    s = spec(kind)
    data, res = generate(s)
    assert data == (base / (kind + ".svg")).read_bytes() and res["gate"] == "HOLD"
    assert res["geos"]["min_mm"] == pytest.approx(res["analytic"]["min_mm"], abs=1e-6)
    if kind == "stencil":
        assert res["analytic"]["ratio_volume"][0] == pytest.approx([1.2, 0.024])
        assert res["geos"]["min_mm"] == pytest.approx(0.4)
    else:
        assert res["geos"]["min_mm"] == pytest.approx(
            2 - (72**2 + 42**2) ** 0.5 * 0.00105
        )
        assert res["analytic"]["pin_reserve_mm"] > 0
    with pytest.raises(ValueError):
        generate(spec(kind + "-invalid"))


@pytest.mark.parametrize("kind", kinds)
@pytest.mark.parametrize(
    ("a", "b"),
    [
        (b'mm"', b'in"'),
        (b'x="0"', b'x="0.01"'),
        (b"<rect ", b'<rect transform="rotate(90)" '),
    ],
)
def test_tamper(kind, a, b):
    data = (base / (kind + ".svg")).read_bytes()
    with pytest.raises(ValueError):
        readback(data.replace(a, b, 1), spec(kind))


@pytest.mark.parametrize("kind", ["wave", "reflow"])
@pytest.mark.parametrize(
    "fault",
    [
        "heat",
        "pins",
        "clearance",
        "supports",
        "loading",
        "edge",
        "pocket",
        "hole",
        "fixture",
    ],
)
def test_constraints(kind, fault):
    s = spec(kind)
    if fault == "heat":
        s["thermal"]["limit_C"] = 229
    if fault == "pins":
        s["pins"][1][0] += 0.3
    if fault == "clearance":
        s["margin"] = 2.1
    if fault == "supports":
        s["supports"].pop()
    if fault == "loading":
        s["headroom"] = 4
    if fault == "edge":
        s["board"][0] = 0
    if fault == "pocket":
        s["pockets"][0][2] = 5
    if fault == "hole":
        s["pin_d"] = s["hole_d"]
    if fault == "fixture":
        s["vents" if kind == "wave" else "windows"] = [[2, 3, 4, 5]]
    with pytest.raises(ValueError):
        generate(s)


@pytest.mark.parametrize(
    ("key", "v"),
    [
        ("bridge_min", 0.5),
        ("ratio_min", 1.21),
        ("volume_band", [0.025, 0.04]),
        ("thickness", 0),
        ("units", "mil"),
    ],
)
def test_foil_bounds(key, v):
    s = spec("stencil")
    s[key] = v
    with pytest.raises(ValueError):
        generate(s)


def test_rotated_pad():
    p = {
        "shape": "rect",
        "kind": "smd",
        "net": 1,
        "loc": "r1",
        "xy": [0, 0],
        "local": [0, 0, 90],
        "size": [2, 1],
        "layers": ["F.Cu"],
    }
    q = dict(p, loc="c3", xy=[3, 0], local=[0, 0, 0], net=2)
    r = pad_distance([p, q, dict(p, shape="oval")])
    assert r[0] == pytest.approx(1.5) and r[1] == ["r1", "c3"] and r[-1] == 1


def test_lifecycle_with_appeal():
    a = {"id": "dfm", "comparable": True, "basis": "spec-a", "status": "FAIL"}
    assert track(a, None) == "新增" and track(a, a) == "保留"
    b = dict(a, status="PASS")
    b["ecn"] = track(b, a)
    assert b["ecn"] == "候选关闭" and track(a, b) == "复发"
    for invalid in [
        dict(b, conflict=True),
        dict(b, invalidated=True),
        dict(b, basis=""),
        dict(b, object="other"),
    ]:
        assert track(invalid, a) == "不可比"


def test_journal_recheck(tmp_path):
    path = tmp_path / "queue.json"
    path.write_text("[]")
    q = ReviewQueue(path, "z")
    q.edit("one", "withdraw")
    q.edit("two", "withdraw")
    path.write_text(path.read_text().replace("one", "other"))
    with pytest.raises(ValueError):
        q.blocked()


def test_compound_limit():
    p = interpret("分析8温区炉温并核查焊盘净距及引用")
    assert len(p["requires"]) == 8 and p["action"] == "plan"
