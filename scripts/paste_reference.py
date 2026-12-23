"""Independent KiCad 9 world-space copper contours for paste-bearing pads. MIT Sofle only."""

import hashlib
import json
import math
import sys
from pathlib import Path

import pcbnew as pc


def extract(path):
    s = json.loads(Path("samples/r9/design/geometry.json").read_bytes())
    if hashlib.sha256(path.read_bytes()).hexdigest() != s["sha256"]:
        raise ValueError("raw revision")
    board = pc.LoadBoard(str(path))
    rows = {}
    used = set()
    for p in board.GetPads():
        for side, paste, cu in (("F", pc.F_Paste, pc.F_Cu), ("B", pc.B_Paste, pc.B_Cu)):
            if not p.IsOnLayer(paste):
                continue
            pos = p.GetPosition()
            xy = [pos.x / 1e6, pos.y / 1e6]
            matches = [
                d
                for d in s["pads"]
                if d["side"] == side
                and d["number"] == p.GetNumber()
                and d["ref"] == p.GetParentFootprint().GetReference()
                and math.dist(d["xy"], xy) < 1e-6
            ]
            if len(matches) != 1 or matches[0]["id"] in used:
                raise ValueError("source identity")
            k = matches[0]["id"]
            used.add(k)
            g = p.GetEffectivePolygon(cu)
            if g.OutlineCount() != 1 or g.HoleCount(0):
                raise ValueError("unsupported topology")
            r = g.Outline(0)
            rows[k] = {
                "xy": xy,
                "side": side,
                "angle": p.GetOrientationDegrees(),
                "holes": g.HoleCount(0),
                "points": [
                    [r.CPoint(i).x / 1e6, r.CPoint(i).y / 1e6]
                    for i in range(r.PointCount())
                ],
            }
    if len(rows) != len(s["pads"]):
        raise ValueError("coverage")
    return {"tool": pc.GetBuildVersion(), "sha256": s["sha256"], "rows": rows}


if __name__ == "__main__":
    data = extract(Path(sys.argv[1]))
    Path(sys.argv[2]).write_bytes((json.dumps(data, sort_keys=True) + "\n").encode())
    print(data["tool"], len(data["rows"]))
