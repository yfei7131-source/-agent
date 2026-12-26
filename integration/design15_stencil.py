"""Per-package robust thickness selection on both sides of one certified paste layout."""

import math
from collections import Counter
from itertools import combinations

from defusedxml.ElementTree import fromstring
from shapely import Polygon

from integration.design9 import read, require
from integration.paste12 import certify
from integration.process import number


def layout(root, source, native, study):
    """Recalculate R12 geometry and compare the exact same pad set before selecting foil."""
    base = root / "samples/r10/design"
    cfg = read(base / "parameters.json")
    custom = read(base / "custom.json")
    by_id = {p["id"]: p for p in source["pads"]}
    rows = []
    docs = {}
    for face in "FB":
        raw = (root / f"samples/r12/design/paste-{face}.svg").read_bytes()
        before = certify(source, custom, native, cfg, study, face, observed=raw)
        doc = fromstring(raw)
        docs[face] = doc
        for item, node in zip(before["rows"], doc[1:], strict=True):
            pad = by_id[item["id"]]
            require(
                node.get("id") == pad["id"] and pad["side"] == face, "source mapping"
            )
            poly = Polygon(
                [
                    tuple(map(float, token.split(",")))
                    for token in node.get("points").split()
                ]
            )
            rows.append(
                {
                    "id": pad["id"],
                    "package": pad["package"],
                    "ref": pad["ref"],
                    "side": face,
                    "shape": pad["shape"],
                    "changed": item["changed"],
                    "area": poly.area,
                    "perimeter": poly.length,
                    "bridge_mm": item["bridge_mm"],
                    "margin_mm": item["margin_mm"],
                }
            )
    return rows, docs, cfg["foil_mm"]


def select(rows, config, study, original):
    require(config["source"] == study["source"], "profile revision mismatch")
    spec = config["packages"]
    require(set(spec) == {p["package"] for p in rows}, "incomplete package windows")
    for item in spec.values():
        a, b = item["dose_mm3"]
        c = item["min_area_ratio"]
        require(
            all(number(x) and x > 0 for x in [a, b, c]) and a <= b,
            "dose or area ratio bound",
        )
    error = study["paste"]["foil_error_mm"]
    choices = config["foils_mm"]
    require(
        isinstance(choices, list)
        and 1 <= len(choices) <= 64
        and all(number(t) and t > error for t in choices),
        "positive thickness envelope",
    )
    require(len(set(choices)) == len(choices), "duplicate thickness")

    def trial(t):
        failed = []
        for pad in rows:
            band = spec[pad["package"]]
            lower, upper = band["dose_mm3"]
            if (
                pad["area"] / (pad["perimeter"] * (t + error)) < band["min_area_ratio"]
                or pad["area"] * (t - error) < lower
                or pad["area"] * (t + error) > upper
            ):
                failed.append(pad["id"])
        return {"foil_mm": t, "failed": len(failed), "examples": failed[:3]}

    trials = [trial(t) for t in choices]
    valid = [x["foil_mm"] for x in trials if not x["failed"]]
    out = {
        "before": trial(original),
        "trials": trials,
        "openings": len(rows),
        "custom": sum(p["shape"] == "custom" for p in rows),
        "counts": dict(Counter(p["side"] for p in rows)),
        "min_bridge_mm": min(p["bridge_mm"] for p in rows),
        "min_margin_mm": min(p["margin_mm"] for p in rows),
        "foil_mm": None,
    }
    if not valid:
        return out
    # Maximize total nominal paste volume subject to every local bound.
    foil = max(valid)
    out.update(
        foil_mm=foil,
        thickness_error_mm=error,
        min_area_ratio=min(p["area"] / (p["perimeter"] * (foil + error)) for p in rows),
        volume_mm3=math.fsum(p["area"] for p in rows) * foil,
        volume_delta_mm3=math.fsum(p["area"] for p in rows) * (foil - original),
    )
    return out


def annotate(doc, rows, face, t):
    from xml.etree.ElementTree import SubElement, tostring

    doc[0].text = f"Geometric study | {face} | {t} mm | HOLD"
    for pad, node in zip([p for p in rows if p["side"] == face], doc[1:], strict=True):
        node.set("fill", "#0c726c" if pad["shape"] == "custom" else "#1a4a91")
        node.set("data-thickness-mm", str(t))
        SubElement(
            node, "{http://www.w3.org/2000/svg}title"
        ).text = (
            f"{pad['ref']} | {pad['id']} | {pad['package']} | {pad['area'] * t:.8f} mm³"
        )
    return tostring(doc, encoding="utf-8", default_namespace=None)


def independent(observed, face, rows, study, metrics):
    """Translate to a local datum and integrate by triangles; recalculate all bridges."""
    doc = fromstring(observed)
    expected = {p["id"]: p for p in rows if p["side"] == face}
    shapes = {}
    t = metrics["foil_mm"]
    for node in doc[1:]:
        key = node.get("id")
        require(
            key in expected
            and key not in shapes
            and float(node.get("data-thickness-mm")) == t,
            "foil or ID mismatch",
        )
        p = expected[key]
        coords = [
            tuple(map(float, token.split(","))) for token in node.get("points").split()
        ]
        segments = list(zip(coords, coords[1:] + coords[:1], strict=True))
        u, v = coords[0]
        area = (
            abs(
                math.fsum(
                    (x - u) * (b - v) - (a - u) * (y - v) for (x, y), (a, b) in segments
                )
            )
            / 2
        )
        perimeter = math.fsum(math.dist(a, b) for a, b in segments)
        require(
            abs(area - p["area"]) < 1e-9 and abs(perimeter - p["perimeter"]) < 1e-9,
            "independent integral",
        )
        shapes[key] = Polygon(coords)
    require(set(shapes) == set(expected), "incomplete coverage")
    edge = study["paste"]
    gap = min(a.distance(b) for a, b in combinations(shapes.values(), 2)) - 2 * (
        edge["edge_mm"] + edge["xy_drift_mm"]
    )
    require(
        abs(gap - min(p["bridge_mm"] for p in expected.values())) < 1e-9,
        "bridge mismatch",
    )
    return {
        "side": face,
        "count": len(shapes),
        "pairs": len(shapes) * (len(shapes) - 1) // 2,
        "bridge_mm": gap,
        "volume_mm3": math.fsum(p.area for p in shapes.values()) * t,
    }
