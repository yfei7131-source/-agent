"""Never mix fixture observations or a private project with a different board."""

import json

import pytest

from integration.observations import bound
from integration.session import CONTROL

SCOPE = ["isolated", "DEMO-R6", "control", "synthetic"]
REAL = ["p", "B", "rev", "a"]


@pytest.mark.parametrize(
    "fault",
    ["project", "revision", "signature", "type", "demo", "unknown_key", "extra"],
)
def test_binding(tmp_path, monkeypatch, fault):
    packet = {
        "scope": REAL,
        "sha256": "a" * 64,
        "type": "field",
        "source": "local test scope",
    }
    monkeypatch.setenv("MFG_R7_PROJECT", "wrong" if fault == "project" else "p")
    monkeypatch.setenv("MFG_R7_OBSERVATIONS", str(tmp_path))
    if fault == "revision":
        packet = dict(packet, scope=["p", "B", "old", "a"])
    if fault == "signature":
        packet["sha256"] = "b" * 64
    if fault == "type":
        packet["type"] = "fixture"
    if fault == "extra":
        packet["status"] = "PASS"
    if fault == "unknown_key":
        packet["release"] = True
    (tmp_path / ("a" * 64 + ".json")).write_text(json.dumps(packet))
    if fault == "project":
        assert bound(REAL, "a" * 64, False) == {}
    else:
        with pytest.raises(ValueError):
            bound(REAL, "a" * 64, fault == "demo")


def test_explicit_demo():
    assert bound(SCOPE, CONTROL, False) == {}
    packet = bound(SCOPE, CONTROL, True)
    assert packet["scope"] == SCOPE and packet["type"] == "fixture"
    with pytest.raises(ValueError):
        bound(SCOPE, "b" * 64, True)
