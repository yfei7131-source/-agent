import json

import pytest

from integration.registration import BoardID, Transform, bundle
from mfg.review import ROOT, load


def test_axes():
    frame = Transform("in", "B", (1, 2), 90, True)
    assert frame.normalize(1, 0, 20) == pytest.approx((1, -23.4, 250))
    with pytest.raises(ValueError):
        Transform("px", "B", (0, 0), 90, True).normalize(1, 0, 20)


@pytest.mark.parametrize(
    "fault", ["none", "version", "missing", "offset", "content", "wrong_project"]
)
def test_chain(fault):
    f = load(ROOT / "samples/A")
    m = json.loads(f["project.json"])
    bad = m["files"]["FCu"]
    if fault == "missing":
        del f[bad["name"]]
    if fault == "version":
        bad["revision"] = "Z"
    if fault == "offset":
        bad["matrix"][2] += 5
    if fault == "content":
        f[bad["name"]] += b" "
    f["project.json"] = json.dumps(m).encode()
    key = BoardID("other" if fault == "wrong_project" else "demo", "P40", "A", "STD")
    r = bundle("demo", key, f)
    assert r["aligned"] == (fault == "none")
    assert not r["release"]
    if fault == "none":
        assert len(r["files"]) == 14 and len(r["checks"]) > 350
        assert all(x["scope"] == ["demo", "P40", "A", "STD"] for x in r["checks"])
