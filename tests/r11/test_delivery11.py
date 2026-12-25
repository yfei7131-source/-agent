import io
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from integration.npi11 import FORMS, route, workbook
from integration.observations import bound
from integration.session import CONTROL
from scripts.npi11 import inspect


def mock():
    return {
        "release": False,
        "sha256": "0" * 64,
        "meta": ["board", "rev-2", "v1"],
        "rows": [
            {
                "id": "test",
                "rule": "access",
                "domain": "DFT",
                "object": "=1+1",
                "locator": "pad",
                "status": "UNKNOWN",
                "version": "v1",
                "fix": "probe",
                "evidence": "pending",
                "note": "missing",
                "value": None,
            }
        ],
    }


@pytest.mark.parametrize("kind", FORMS)
def test_npi_readback(kind):
    r = mock()
    data = workbook(r, kind)
    assert inspect(data, r, kind)[0][1] == "=1+1"
    with ZipFile(io.BytesIO(data)) as z:
        assert b"<f>" not in z.read("xl/worksheets/sheet1.xml")
    r["meta"][1] = "other"
    with pytest.raises(AssertionError):
        inspect(data, r, kind)
    r["rows"][0]["invalidated"] = True
    with pytest.raises(ValueError):
        workbook(r, kind)


def test_approval_is_not_a_field_update():
    r = mock()
    r["release"] = True
    with pytest.raises(ValueError):
        route(r)
    r["release"] = False
    r["rows"] *= 2
    with pytest.raises(ValueError):
        route(r)


def test_instrument_fixture_only():
    scope = ["project", "DEMO-R6", "control", "synthetic"]
    sample = bound(scope, CONTROL, True)
    assert sample["resolution"]["oxygen"] == sample["uncertainty"]["oxygen"] == 1
    with pytest.raises(ValueError):
        bound(scope, "f" * 64, True)


def test_no_source_promotion():
    refs = json.loads(Path("evidence/r11/sources.json").read_bytes())["files"]
    assert all(not x["approved"] and not x["redistributed"] for x in refs)
    assert {k for x in refs for k in x["candidate_lines"]} == {"DFM", "SMT", "NPI"}
