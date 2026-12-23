"""World coordinates in mm, both sides viewed from board front. No bottom-side double reflection."""

from itertools import combinations
from math import dist, fsum

from defusedxml.ElementTree import fromstring
from shapely import Polygon, box
from shapely.affinity import rotate, scale, translate

from integration.design9 import contour, require, svg


def build(source, custom, cfg, side):
    require(
        side in ("F", "B") and 0 < cfg["scale"] <= 1 and 0 < cfg["inset_mm"] < 0.35,
        "dimensions",
    )
    openings = {}
    for p in source["pads"]:
        if p["side"] != side:
            continue
        w, h = [v / 2 for v in p["size"]]
        key = p["id"]
        pad = box(-w, -h, w, h)
        if p["shape"] == "custom":
            raw = custom[key]
            primitive = Polygon(raw["points"])
            require(primitive.is_valid and raw["width"] > 0, "primitive")
            # KiCad stores integer nanometres. Merge touching anchors before erosion.
            pad = pad.union(
                primitive.buffer(raw["width"] / 2, quad_segs=16), grid_size=1e-6
            )
            aperture = pad.buffer(-cfg["inset_mm"], quad_segs=16)
        else:
            require(p["shape"] == "rect", "shape")
            aperture = scale(pad, cfg["scale"], cfg["scale"], origin=(0, 0))
        require(
            aperture.geom_type == "Polygon"
            and not aperture.is_empty
            and aperture.is_valid
            and not aperture.interiors,
            "topology",
        )
        openings[key] = translate(
            rotate(aperture, -p["angle"], origin=(0, 0)), *p["xy"]
        )
    return svg(openings, contour(source, cfg["closure_mm"])[0].bounds)


def verify(text, side, source, cfg, native):
    """Compare independently parsed SVG to KiCad's effective polygon, not the authoring primitive."""
    doc = fromstring(text)
    ref = native["rows"]
    expected = {p["id"]: p for p in source["pads"] if p["side"] == side}
    require(
        source["sha256"] == native["sha256"] and len(ref) == len(source["pads"]),
        "different board",
    )
    x, y, u, v = contour(source, cfg["closure_mm"])[0].bounds
    require(
        doc.attrib
        == {
            "width": f"{u - x}mm",
            "height": f"{v - y}mm",
            "viewBox": f"{x} {y} {u - x} {v - y}",
        }
        and doc.tag == "{http://www.w3.org/2000/svg}svg"
        and len(doc) == 1 + len(expected)
        and doc[0].tag.endswith("}title")
        and not len(doc[0]),
        "root",
    )
    polys = {}
    rows = []
    t = cfg["foil_mm"]
    require(t > 0, "assumed thickness")
    for elem in doc[1:]:
        key = elem.get("id")
        require(
            elem.tag == "{http://www.w3.org/2000/svg}polygon"
            and not len(elem)
            and set(elem.attrib) == {"points", "id"}
            and key in expected
            and key not in polys,
            "identity",
        )
        orig = ref[key]
        pad = expected[key]
        require(
            orig["side"] == side
            and dist(pad["xy"], orig["xy"]) <= 1e-6
            and abs((orig["angle"] - pad["angle"] + 180) % 360 - 180) < 1e-6
            and orig["holes"] == 0,
            "side or transform",
        )
        pairs = [tuple(map(float, a.split(","))) for a in elem.get("points").split()]
        q = Polygon(pairs)
        copper = Polygon(orig["points"])
        require(
            q.is_valid and q.area > 0 and not q.interiors and copper.contains(q),
            "overhang or topology",
        )
        custom = pad["shape"] == "custom"
        match = (
            copper.buffer(-cfg["inset_mm"], quad_segs=16)
            if custom
            else scale(copper, cfg["scale"], cfg["scale"], origin=tuple(orig["xy"]))
        )
        error = q.boundary.hausdorff_distance(match.boundary)
        require(
            error <= (0.01 if custom else 0.000003)
            and q.centroid.distance(match.centroid) < 0.001
            and q.symmetric_difference(match).area < 0.003,
            "misregistration or mirror",
        )
        seg = list(zip(pairs, pairs[1:] + pairs[:1], strict=True))
        area = abs(fsum(a * d - b * c for (a, b), (c, d) in seg) / 2)
        length = fsum(dist(a, b) for a, b in seg)
        require(
            abs(q.area * t - area * t) < 1e-7
            and abs(q.area / (q.length * t) - area / (length * t)) < 1e-7,
            "volume or area ratio",
        )
        polys[key] = q
        rows.append(
            {
                "id": key,
                "shape": pad["shape"],
                "side": side,
                "rotation_deg": orig["angle"],
                "holes": 0,
                "area_mm2": area,
                "area_ratio": area / (length * t),
                "volume_mm3": area * t,
                "error_mm": error,
            }
        )
    require(set(polys) == set(expected), "coverage")
    gaps = {k: float("inf") for k in polys}
    for (i, a), (j, b) in combinations(polys.items(), 2):
        d = a.distance(b)
        gaps[i] = min(d, gaps[i])
        gaps[j] = min(d, gaps[j])
    for r in rows:
        r["bridge_mm"] = gaps[r["id"]]
    require(min(gaps.values()) >= cfg["bridge_mm"] > 0, "bridge or overlap")
    return {
        "count": len(rows),
        "custom": sum(r["shape"] == "custom" for r in rows),
        "bridge_mm": min(gaps.values()),
        "max_error_mm": max(r["error_mm"] for r in rows),
        "rows": rows,
        "rejected": [],
        "release": False,
    }
