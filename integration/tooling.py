"""Rectangular engineering studies only. No CAM, G-code or release interface."""

import json
import math
import sys
from itertools import combinations
from pathlib import Path
from xml.etree import ElementTree as ET

from shapely import Point, box

from integration.process import number


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def rect(r):
    x, y, w, h = r
    require(all(map(number, r)) and min(w, h) > 0, "rectangle")
    return (x, y, x + w, y + h)


def inset(a, b):
    return min(b[0] - a[0], b[1] - a[1], a[2] - b[2], a[3] - b[3])


def gap(a, b):
    return math.hypot(
        max(0, a[0] - b[2], b[0] - a[2]), max(0, a[1] - b[3], b[1] - a[3])
    )


def shapes(s):
    yield "plate", s["plate"]
    if s["kind"] == "stencil":
        roles = ["openings"]
    else:
        yield "board", s["board"]
        roles = [
            "supports",
            "parts",
            "pockets",
            "vents" if s["kind"] == "reflow" else "windows",
            "pins",
            "holes",
        ]
        if s["kind"] == "wave":
            roles.append("targets")
    for k in roles:
        require(1 <= len(s[k]) <= 256, "objects")
        for i, r in enumerate(s[k]):
            if k in ("holes", "pins"):
                r = [*r, s[k[:-1] + "_d"] / 2]
                require(len(r) == 3 and all(map(number, r)) and r[2] > 0, "position")
            yield k + "-" + str(i), r


def source(s):
    kind = s["kind"]
    require(
        s["units"] == "mm"
        and s["basis"] == "synthetic"
        and kind in ("wave", "reflow", "stencil"),
        "scope",
    )
    g = dict(shapes(s))
    xy = {k: rect(v) for k, v in g.items() if len(v) != 3}
    plate = xy["plate"]
    require(plate[:2] == (0, 0), "origin")

    def positive(*keys):
        require(all(number(s[k]) and s[k] > 0 for k in keys), "bound")

    if kind == "stencil":
        positive("thickness", "ratio_min", "bridge_min", "edge_min")
        cuts = [rect(c) for c in s["openings"]]
        require(
            len(cuts) >= 2 and min(inset(plate, c) for c in cuts) >= s["edge_min"],
            "edge",
        )
        lo, hi = s["volume_band"]
        require(number(lo) and number(hi) and 0 < lo <= hi, "volume band")
        metrics = []
        for _x, _y, w, h in s["openings"]:
            ar = w * h / (2 * (w + h) * s["thickness"])
            v = w * h * s["thickness"]
            require(ar >= s["ratio_min"] and lo <= v <= hi, "area ratio or deposit")
            metrics.append([ar, v])
        dist = min(gap(a, b) for a, b in combinations(cuts, 2))
        require(dist >= s["bridge_min"], "bridge")
        return {"min_mm": dist, "ratio_volume": metrics}
    positive(
        "rails",
        "load_gap",
        "headroom",
        "depth",
        "part_height",
        "margin",
        "min_support_area",
        "hole_d",
        "pin_d",
    )
    board = xy["board"]
    require(inset(plate, board) >= s["rails"], "conveyor rail")
    require(
        len(s["supports"]) >= 2
        and sum(w * h for x, y, w, h in s["supports"]) >= s["min_support_area"],
        "support",
    )
    require(
        len(s["holes"]) == len(s["pins"]) == 2
        and math.dist(*s["holes"]) >= (board[2] - board[0]) * 0.75,
        "locator baseline",
    )
    require(len(s["parts"]) == len(s["pockets"]), "relief count")
    require(
        min(s["depth"], s["headroom"]) - s["part_height"] >= s["load_gap"],
        "loading height",
    )
    t = s["thermal"]
    require(
        all(number(t[k]) for k in ("ambient_C", "peak_C", "limit_C", "delta_ppm_K"))
        and t["ambient_C"] < t["peak_C"] <= t["limit_C"],
        "heat",
    )
    drift = (
        abs(t["delta_ppm_K"])
        * 1e-6
        * (t["peak_C"] - t["ambient_C"])
        * math.dist(*s["holes"])
    )
    fits = [
        (s["hole_d"] - s["pin_d"]) / 2 - math.dist(a, b) - drift
        for a, b in zip(s["holes"], s["pins"], strict=True)
    ]
    require(min(fits) > 0, "pin fit")
    features = [
        (k, v)
        for k, v in xy.items()
        if k.startswith(("supports-", "pockets-", "windows-", "vents-"))
    ]
    distances = [gap(a[1], b[1]) for a, b in combinations(features, 2)]
    for k, v in features:
        require(
            inset(board, v) >= (0 if k.startswith("supports-") else s["margin"]),
            "board edge",
        )
    for x, y in s["holes"]:
        r = s["hole_d"] / 2
        require(
            inset(board, (x - r, y - r, x + r, y + r)) >= s["margin"], "locator edge"
        )
        distances.extend(gap((x, y, x, y), v) - r for _, v in features)
    for part, pocket in zip(s["parts"], s["pockets"], strict=True):
        distances.append(inset(rect(pocket), rect(part)) - drift)
    if kind == "wave":
        positive("mask_min")
        for target, window in zip(s["targets"], s["windows"], strict=True):
            require(inset(rect(window), rect(target)) >= s["margin"], "solder window")
            require(
                min(gap(rect(window), rect(p)) for p in s["parts"])
                >= s["mask_min"] + drift,
                "mask",
            )
        require("vents" not in s, "wave mask")
    else:
        require("windows" not in s and "targets" not in s, "wrong jig")
    require(min(distances) >= s["margin"], "collision or loading interference")
    return {"min_mm": min(distances), "drift_mm": drift, "pin_reserve_mm": min(fits)}


def readback(data, s):
    """Independent XML and GEOS pass. Check every contour, area, separation and fit."""
    root = ET.fromstring(data)
    layout = dict(shapes(s))
    w, h = s["plate"][2:]
    require(
        root.tag == "{http://www.w3.org/2000/svg}svg"
        and root.attrib
        == dict(
            width=f"{w}mm",
            height=f"{h}mm",
            viewBox=f"0 0 {w} {h}",
            **{"data-gate": "HOLD"},
        )
        and len(root) == len(layout),
        "units or count",
    )
    geo = {}
    for node in root:
        k = node.attrib["id"]
        require(k in layout and k not in geo and not len(node), "unknown shape")
        fields = (
            ["cx", "cy", "r"] if len(layout[k]) == 3 else ["x", "y", "width", "height"]
        )
        require(
            node.tag
            == "{http://www.w3.org/2000/svg}"
            + ("circle" if len(fields) == 3 else "rect")
            and set(node.attrib)
            == set(fields + ["id", "fill", "stroke", "stroke-width"]),
            "shape",
        )
        coords = [float(node.attrib[f]) for f in fields]
        require(coords == layout[k], "contour drift")
        if len(coords) == 3:
            geo[k] = Point(coords[:2])
        else:
            x, y, a, b = coords
            geo[k] = box(x, y, x + a, y + b)

    def objects(prefix):
        return [v for k, v in geo.items() if k.startswith(prefix + "-")]

    if s["kind"] == "stencil":
        contours = objects("openings")
        for p in contours:
            require(
                p.area / (p.length * s["thickness"]) >= s["ratio_min"]
                and s["volume_band"][0]
                <= p.area * s["thickness"]
                <= s["volume_band"][1],
                "GEOS stencil",
            )
        d = min(x.distance(y) for x, y in combinations(contours, 2))
        require(d >= s["bridge_min"], "GEOS bridge")
    else:
        board = geo["board"]
        pads = objects("supports")
        require(
            all(board.covers(p) for p in pads)
            and sum(p.area for p in pads) >= s["min_support_area"],
            "GEOS supports",
        )
        center = board.centroid
        from shapely import union_all

        require(union_all(pads).convex_hull.contains(center), "unstable support")
        items = pads + objects("pockets") + objects("vents") + objects("windows")
        gaps = [a.distance(b) for a, b in combinations(items, 2)]
        t = s["thermal"]
        dt = (t["peak_C"] - t["ambient_C"]) * abs(t["delta_ppm_K"]) / 1000000
        drift = objects("holes")[0].distance(objects("holes")[1]) * dt
        for hole, pin in zip(objects("holes"), objects("pins"), strict=True):
            require(
                pin.distance(hole) + drift + s["pin_d"] / 2 < s["hole_d"] / 2,
                "GEOS fit",
            )
            gaps.extend(hole.distance(a) - s["hole_d"] / 2 for a in items)
        for part, pocket in zip(objects("parts"), objects("pockets"), strict=True):
            require(pocket.contains(part), "GEOS collision")
            gaps.append(pocket.boundary.distance(part) - drift)
        for target, cut in zip(objects("targets"), objects("windows"), strict=True):
            require(cut.contains(target), "GEOS mask")
        d = min(gaps)
        require(d >= s["margin"], "GEOS spacing")
    return {"contours": len(geo), "min_mm": d}


def generate(s):
    measurements = source(s)
    w, h = s["plate"][2:]
    root = ET.Element(
        "svg",
        dict(
            xmlns="http://www.w3.org/2000/svg",
            width=f"{w}mm",
            height=f"{h}mm",
            viewBox=f"0 0 {w} {h}",
            **{"data-gate": "HOLD"},
        ),
    )
    for k, v in shapes(s):
        circ = len(v) == 3
        fields = ["cx", "cy", "r"] if circ else ["x", "y", "width", "height"]
        color = (
            "#ce5b29"
            if k.startswith(("windows", "vents", "openings", "pins"))
            else "#007378"
        )
        ET.SubElement(
            root,
            "circle" if circ else "rect",
            dict(zip(fields, map(str, v), strict=True)),
            id=k,
            fill="none",
            stroke=color,
            **{"stroke-width": str(min(w, h) / 500)},
        )
    data = ET.tostring(root, encoding="utf-8") + b"\n"
    check = readback(data, s)
    require(
        abs(check["min_mm"] - measurements["min_mm"]) <= 1e-6, "analytical disagreement"
    )
    return data, {
        "analytic": measurements,
        "geos": check,
        "gate": "HOLD",
        "release": False,
    }


if __name__ == "__main__":
    path = Path(sys.argv[1])
    svg, details = generate(json.loads(path.read_bytes()))
    dest = Path("runtime/r8")
    dest.mkdir(parents=True, exist_ok=True)
    with (dest / (path.stem + ".svg")).open("xb") as f:
        f.write(svg)
    print(json.dumps(details))
