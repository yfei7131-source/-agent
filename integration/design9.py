"""Board-derived design studies, dimensions in mm. HOLD. See NOTICE."""

import json
import math
from itertools import combinations
from pathlib import Path

from defusedxml.ElementTree import fromstring
from shapely import MultiPoint, Point, Polygon, box, union_all
from shapely.affinity import rotate
from shapely.ops import linemerge


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def source(board):
    parts = board["parts"]
    pads = []
    for i in board["paste"]:
        p = board["pads"][i]
        index = int(p["loc"].split("[")[1].split("]")[0])
        for side in ("F", "B"):
            if side + ".Paste" not in p["layers"]:
                continue
            pads.append(
                {
                    "id": side + ":" + p["loc"],
                    "ref": p["ref"],
                    "number": p["number"],
                    "package": parts[index]["package"],
                    "side": side,
                    "xy": p["xy"],
                    "angle": p["local"][2] if len(p["local"]) == 3 else 0,
                    "size": p["size"],
                    "shape": p["shape"],
                }
            )
    return {
        "sha256": board["sha256"],
        "unit": "mm",
        "thickness": board["thickness"][0],
        "edges": board["outline"],
        "pads": pads,
        "mounts": [h["xy"] for h in board["holes"] if h["drill"] == [4.1]],
        "joint_dims": [
            p["size"] + [(p["local"] + [0])[2]]
            for p in board["pads"]
            if p["loc"]
            in {
                v["loc"]
                for v in board["holes"]
                if v["kind"] == "thru_hole" and v["drill"] != [4.1]
            }
        ],
        "joint_xy": [
            h["xy"]
            for h in board["holes"]
            if h["kind"] == "thru_hole" and h["drill"] != [4.1]
        ],
    }


def contour(s, limit):
    line = linemerge(s["edges"])
    require(
        line.geom_type == "LineString" and line.is_simple and s["unit"] == "mm",
        "not a single linear profile",
    )
    v = list(line.coords)
    gap = math.dist(v[0], v[-1])
    require(0 <= gap <= limit <= 0.001, "open contour")
    # Candidate closure only, retain original endpoints in the source and the ledger.
    mid = tuple((x + y) / 2 for x, y in zip(v[0], v[-1]))
    board = Polygon([mid, *v[1:-1]])
    require(board.is_valid and board.area > 0, "invalid closure")
    return board, gap


def svg(polys, bounds):
    x, y, u, v = bounds
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{u - x}mm" height="{v - y}mm" viewBox="{x} {y} {u - x} {v - y}">\n<title>HOLD | candidate | mm</title>\n'
        + "".join(
            f'<polygon id="{k}" points="'
            + " ".join(f"{a:.9f},{b:.9f}" for a, b in geom.exterior.coords[:-1])
            + '"/>\n'
            for k, geom in polys.items()
        )
        + "</svg>\n"
    )


def check_foil(s, cfg, side, text):
    doc = fromstring(text)
    expected = {
        p["id"]: p for p in s["pads"] if p["side"] == side and p["shape"] == "rect"
    }
    children = doc.findall("{*}polygon")
    require(
        len(children) == len(expected) > 0
        and {c.get("id") for c in children} == set(expected),
        "missing or extra opening",
    )
    polys = {}
    rows = []
    for node in children:
        key = node.get("id")
        p = expected[key]
        q = Polygon(
            [tuple(map(float, x.split(","))) for x in node.get("points").split()]
        )
        a, b = [d * cfg["scale"] for d in p["size"]]
        t = cfg.get("foil_mm")
        require(
            q.is_valid
            and q.centroid.distance(Point(p["xy"])) <= 1e-6
            and abs(q.area - a * b) < 1e-6
            and abs(q.length - 2 * (a + b)) < 1e-6,
            "area, size or origin",
        )
        r = rotate(q, p["angle"], origin=tuple(p["xy"]))
        require(
            abs(r.bounds[2] - r.bounds[0] - a) < 1e-6
            and abs(r.bounds[3] - r.bounds[1] - b) < 1e-6,
            "rotation",
        )
        ratio = q.area / (q.length * t) if t else None
        volume = q.area * t if t else None
        if t:
            require(
                t > 0
                and abs(ratio - a * b / (2 * (a + b) * t)) <= 1e-6
                and abs(volume - a * b * t) <= 1e-6,
                "area ratio or volume",
            )
        polys[key] = q
        rows.append(
            {"id": key, "area_mm2": q.area, "area_ratio": ratio, "volume_mm3": volume}
        )
    bridge = min(x.distance(y) for x, y in combinations(polys.values(), 2))
    require(bridge >= cfg["bridge_mm"] > 0, "overlap or bridge")
    return {"side": side, "count": len(rows), "min_bridge": bridge, "rows": rows}


def foil(s, cfg, side):
    require(0 < cfg["scale"] <= 1 and side in ("F", "B"), "scale or side")
    openings = {}
    rejected = []
    for p in s["pads"]:
        if p["side"] != side:
            continue
        if p["shape"] != "rect":
            rejected.append({"id": p["id"], "reason": p["shape"]})
            continue
        x, y = p["xy"]
        w, h = [a * cfg["scale"] / 2 for a in p["size"]]
        openings[p["id"]] = rotate(box(x - w, y - h, x + w, y + h), -p["angle"])
    text = svg(openings, contour(s, cfg["closure_mm"])[0].bounds)
    return text, dict(
        check_foil(s, cfg, side, text),
        rejected=rejected,
        status="PARTIAL_HOLD",
        material_verified=False,
    )


def fixture(s, cfg, kind):
    require(kind in ("wave", "reflow"), "process")
    board, gap = contour(s, cfg["closure_mm"])
    margin = cfg["margin_mm"]
    lip = cfg["support_mm"]
    clearance = cfg["clearance_mm"]
    base = cfg["base_mm"]
    wall = cfg["pocket_mm"]
    require(
        margin > clearance > 0 and lip > 0 and base > 0 and 0 < wall < s["thickness"],
        "support depth",
    )
    inner = board.buffer(-lip, join_style="mitre")
    pocket = board.buffer(clearance, join_style="mitre")
    outer = board.buffer(margin, join_style="mitre")
    require(
        all(
            x.is_valid and x.geom_type == "Polygon" and not x.interiors
            for x in (inner, pocket, outer)
        ),
        "unsupported offsets",
    )
    expansion = (
        cfg["delta_C"]
        * abs(cfg["cte_board"] - cfg["cte_tool"])
        * 1e-6
        * math.hypot(
            board.bounds[2] - board.bounds[0], board.bounds[3] - board.bounds[1]
        )
    )
    require(
        0 <= expansion + cfg["placement_mm"] < clearance and cfg["placement_mm"] >= 0,
        "thermal and insertion clearance",
    )
    target = MultiPoint(s["joint_xy"])
    # Plate below the board. Reflow through-frame versus selective wave ports.
    d = cfg["oversize_mm"]
    require(d > 0, "solder margin")
    windows = union_all(
        [
            rotate(
                box(x - w / 2 - d, y - h / 2 - d, x + w / 2 + d, y + h / 2 + d), -angle
            )
            for (x, y), (w, h, angle) in zip(
                s["joint_xy"], s["joint_dims"], strict=True
            )
        ]
    )
    ports = inner if kind == "reflow" else windows
    require(inner.covers(ports) and ports.covers(target), "solder access")
    pins = max(
        combinations(s["mounts"], 2),
        key=lambda pair: min(Point(p).distance(windows) for p in pair),
    )
    locators = union_all(
        [Point(p).buffer(cfg["pin_hole_radius"], quad_segs=8) for p in pins]
    )
    require(
        board.contains(locators) and 0 < cfg["pin_hole_radius"] < 2.05,
        "locator interference",
    )
    if kind == "reflow":
        # Keep two bridges between the ring and the registered mounting holes.
        for pin in pins:
            from shapely.geometry import LineString as Segment

            choices = []
            for i in range(72):
                angle = math.radians(i * 5)
                path = Segment(
                    [
                        pin,
                        (
                            pin[0] + 250 * math.cos(angle),
                            pin[1] + 250 * math.sin(angle),
                        ),
                    ]
                )
                for seg in getattr(
                    path.intersection(board), "geoms", [path.intersection(board)]
                ):
                    if seg.distance(Point(pin)) > 1e-5:
                        continue
                    bridge = seg.buffer(2.7, quad_segs=4)
                    if bridge.distance(windows) > 0.05:
                        choices.append((seg.length, i, bridge))
            require(choices, "no clear locator path")
            ports = ports.difference(min(choices)[2])
    require(
        ports.buffer(1e-7).covers(windows) and locators.disjoint(ports),
        "support blocks solder or locator",
    )
    lower = outer.difference(ports.union(locators))
    top = outer.difference(pocket)
    require(
        lower.geom_type == top.geom_type == "Polygon"
        and lower.is_valid
        and top.is_valid,
        "separate islands",
    )
    ring = board.difference(inner)
    require(
        lower.buffer(1e-7).covers(ring) and top.disjoint(board),
        "support or loading collision",
    )
    return [(lower, 0, base), (top, base, wall)], {
        "kind": kind,
        "board_area": board.area,
        "gap_mm": gap,
        "closure": "endpoint midpoint for study only",
        "locator_xy": pins,
        "window_area": ports.area,
        "targets": len(s["joint_xy"]),
        "support_area": lower.intersection(board).area,
        "thermal_allowance_used": expansion + cfg["placement_mm"],
        "status": "HOLD",
        "assembly_interference": "BLOCKED: missing heights, tolerances, loading path and measured CTE",
        "release": False,
    }


def read(path):
    return json.loads(Path(path).read_bytes())
