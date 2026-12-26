"""Public workflow counterexamples. Images, numerical labels and approvals here are synthetic."""

import base64
from dataclasses import replace
from datetime import date
import numpy as np
import pytest
from integration import memory15, vision15
from integration.links import Key, Identity, Document, Grant, evaluate


@pytest.mark.parametrize(
    "kind,color,unit,value,scaled",
    [
        ("drawing", [27, 27, 27], "μm", "125", 0.125),
        ("equipment", [25, 240, 80], "ppm", "48", 48),
        ("equipment", [222, 56, 16], "°C", "-10", -10),
        ("defect", [230, 40, 25], "", "", None),
    ],
)
def test_pixels_vs_label(kind, color, unit, value, scaled):
    rgb = np.full((90, 130, 3), 176, dtype=np.uint8)
    rgb[11:23, 37:64] = color
    source = dict(
        width=130,
        height=90,
        rgb=base64.b64encode(rgb).decode(),
        object="pad",
        kind=kind,
        label=value + unit,
    )
    board = dict(rows=[dict(locator="pad")], sha256="0" * 64)
    x = vision15.observe(source, board)
    assert x["candidates"][0]["box"] == [37, 11, 64, 23]
    assert x["state"] == "REVIEW" and x["human_required"] and not x["release"]
    if scaled is not None:
        assert x["normalized"]["value"] == pytest.approx(scaled)
    for wrong in [
        dict(label="32"),
        dict(label="32mm³"),
        dict(object="foreign"),
        dict(width=131),
    ]:
        with pytest.raises(ValueError):
            vision15.observe(source | wrong, board)
    rgb[:] = 176
    rgb[2, 3] = color
    y = vision15.observe(source | dict(rgb=base64.b64encode(rgb).decode()), board)
    assert y["state"] == "UNKNOWN" and y["candidates"] == []


def sample(status, p="p", unit="mm"):
    row = dict(
        domain="DFM",
        status=status,
        id="a",
        version="1",
        basis="trace_min", rule="width",
        limit=0.2,
        unit=unit,
        locator="segment[1]",
        object="seg",
    )
    return dict(project=p, meta=["A", "v2", "x"], rows=[row])


@pytest.mark.parametrize(
    "state,previous,expected",
    [
        ("FAIL", ["PASS", "FAIL"], "复发"),
        ("FAIL", ["FAIL"], "延续"),
        ("FAIL", ["PASS"], "新增"),
        ("PASS", ["FAIL"], "候选关闭"),
        ("UNKNOWN", ["FAIL"], "缺证"),
    ],
)
def test_revision_and_scope(state, previous, expected):
    trial = memory15.history(sample(state), [sample(x) for x in previous])
    assert trial["counts"] == {expected: 1} and trial["closed"] == 0
    for foreign in [sample("FAIL", "q"), sample("FAIL", unit="mil")]:
        assert memory15.history(sample("PASS"), [foreign])["counts"] == {
            "无可比证据": 1
        }


def test_synthetic_grant_and_nine_denials():
    r = sample("FAIL")
    k = Key.from_row("p", tuple(r["meta"]), r["rows"][0], "DFM", "scope")
    origin = Identity("test", "fixture", "1", "1", "L1", "a" * 64)
    doc = Document(
        "p",
        origin,
        "reviewed",
        "fixture-A",
        "DFM",
        "mm",
        "scope",
        "synthetic",
        True,
        True,
    )
    g = Grant(k, origin, "fixture-B", date.max, True, False)
    assert evaluate(k, doc, g, synthetic=True).effective
    for d, h in [
        (replace(doc, state="withdrawn"), g),
        (replace(doc, rights=False), g),
        (replace(doc, intact=False), g),
        (replace(doc, unit="mil"), g),
        (replace(doc, condition="other"), g),
        (replace(doc, identity=replace(origin, revision="2")), g),
        (doc, replace(g, conflict=True)),
        (doc, replace(g, until=date.min)),
        (doc, replace(g, reviewer=doc.reviewer)),
    ]:
        assert not evaluate(k, d, h, synthetic=True).effective
    assert not evaluate(k, doc, g).effective


def test_public_candidate_not_authority(monkeypatch):
    monkeypatch.delenv("MFG_R8_QUEUE", raising=False)
    cards = memory15.cards("a")
    assert len(cards) == 6 and {x["domain"] for x in cards} == {"DFM", "SMT", "NPI"}
    assert not any(a["approved"] for a in cards)
    assert cards[0] not in memory15.cards("a", [cards[0]["id"]])

