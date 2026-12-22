"""Parallel evidence families stay separate. No PCB or workbook leaves the workstation."""

import hashlib
import json
import sys
import time
from collections import Counter
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from integration.assembly import match_placements, translation
from integration.cam import compare_holes, drill, flashes
from integration.registration import BoardID


def sheet(raw):
    w = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        rows = [list(row) for row in w.active.values if any(row)]
        assert not any(str(item).startswith("=") for row in rows for item in row)
        return rows
    finally:
        w.close()


def main():
    start = time.monotonic()
    result = {}
    for k, r in json.loads((root / "evidence/r7/eye.json").read_bytes()).items():
        eda = json.loads((root / "runtime" / (k + ".eda.json")).read_bytes())
        assert eda["sha256"] == r["files"]["FourThirdsEye.kicad_pcb"]["sha256"]
        holes = []
        layer = {}
        bom = {}
        for path, item in r["files"].items():
            raw = (Path(sys.argv[1]) / item["blob"]).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == item["sha256"]
            if path.endswith(".drl"):
                assert "INCH" in raw.decode().splitlines()
                holes.extend(drill(raw.decode()))
            if path.endswith(".gbr"):
                layer[path.split("-")[-1]] = len(flashes(raw.decode()))
            if "CPL" in path:
                header, *pos = sheet(raw)
                assert header[:5] == [
                    "Designator",
                    "Mid X",
                    "Mid Y",
                    "Layer",
                    "Rotation",
                ]
            if "BOM" in path:
                header, *rows = sheet(raw)
                assert header[1:3] == ["Designator", "Footprint"]
                for row in rows:
                    for ref in row[1].split(","):
                        assert ref.strip() not in bom
                        bom[ref.strip()] = row[2]
        scope = BoardID("MIT", "FourThirdsEye", r["commit"], "IMX294")
        placement = match_placements(scope, eda["parts"], bom, pos)
        dif = compare_holes(eda["holes"], holes, 0.00254)
        dx, dy = translation(eda["parts"], pos)
        aligned = match_placements(
            scope,
            eda["parts"],
            bom,
            [[ref, x + dx, y - dy, side, angle] for ref, x, y, side, angle in pos],
        )
        converted = compare_holes(
            eda["holes"], [(x + dx, y + dy, a, b) for x, y, a, b in holes], 0.00254
        )
        placement["translation_hypothesis"] = {
            "mm": [dx, dy],
            "controls": 3,
            "all_CPL_matched": aligned["paired"],
            "independent_drills_matched": converted["matched"],
            "status": "candidate only",
        }
        details = placement.pop("conflicts")
        (root / "runtime" / (k + ".conflicts.json")).write_text(
            json.dumps([details, dif, aligned, converted])
        )
        result[k] = dict(
            placement,
            tool=eda["tool"],
            pads=eda["pads"],
            layers=eda["layers"],
            footprints=len(eda["parts"]),
            drill={a: len(b) if isinstance(b, list) else b for a, b in dif.items()},
            flash_counts_only=layer,
            reasons=Counter(x for reasons in details.values() for x in reasons),
            same_revision="BLOCKED",
            stencil="BLOCKED",
            gates="No approved offsets, paste is not foil, require independent ECN",
        )
    result["seconds"] = time.monotonic() - start
    result["date"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
