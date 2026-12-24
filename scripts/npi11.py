"""Read independent OOXML cells back against a joint snapshot (no Excel formula evaluation)."""

import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path

from defusedxml import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.npi11 import workbook


def inspect(data, report, kind):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None

        def read(index):
            doc = ET.fromstring(z.read(f"xl/worksheets/sheet{index}.xml"))
            assert not doc.findall(".//{*}f")
            return [
                {re.sub(r"\d", "", c.attrib["r"]): "".join(c.itertext()) for c in row}
                for row in doc.findall(".//{*}row")
            ]

        rows = read(1)
        assert (
            kind in rows[0]["A"]
            and "HOLD" in rows[0]["A"]
            and rows[1]["A"].split("  /  ") == list(report["meta"])
        )
        assert rows[2]["A"].endswith(report["sha256"])
        stages = read(2)
        assert len(stages) == 7 and all(s["B"] == "HOLD" for s in stages[1:])
        for cells, row in zip(rows[4:], report["rows"], strict=True):
            assert [cells[k] for k in "ABCD"] == [
                row[k] for k in ("id", "object", "locator", "status")
            ]
            assert (
                cells["F"] == row["fix"]
                and cells["H"] == row["evidence"]
                and cells["K"] == row["version"]
            )
            assert all(cells[k] for k in "EGI") and not cells["L"]
            if kind == "FAI":
                assert not any(cells[k] for k in "PQR")
                assert cells["M"] == ("" if row["value"] is None else str(row["value"]))
            if kind == "8D":
                assert not any(cells[k] for k in "PRST")
        return [[row[k] for k in "ABCDEFGHIJKL"] for row in rows[4:]]


def generate(report, out, check=False):
    common = None
    counts = {}
    for kind in ("PFMEA", "SOP", "Control", "FAI", "8D"):
        dest = out / (kind + ".xlsx")
        data = dest.read_bytes() if check else workbook(report, kind)
        rows = inspect(data, report, kind)
        if common is not None:
            assert rows == common
        common = rows
        if not check:
            with dest.open("xb") as f:
                f.write(data)
        counts[kind] = {"rows": len(rows), "sha256": hashlib.sha256(data).hexdigest()}
    return counts


if __name__ == "__main__":
    out = Path(sys.argv[2])
    out.mkdir(exist_ok=True, parents=True)
    print(
        json.dumps(
            generate(
                json.loads(Path(sys.argv[1]).read_bytes()), out, "--check" in sys.argv
            )
        )
    )
