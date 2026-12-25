"""Selective stencil change with independent re-read of both KiCad-derived families."""

from __future__ import annotations

import math
from itertools import combinations

from defusedxml.ElementTree import fromstring, tostring
from shapely import Polygon
from shapely.affinity import rotate

from integration.design9 import require
from integration.paste10 import build, verify
from integration.process import number


def _poly(node):
    geom = Polygon(
        [tuple(map(float, t.split(","))) for t in node.get("points").split()]
    )
    require(geom.is_valid and geom.area > 0 and not geom.interiors, "opening topology")
    return geom


def _check(geom, copper, study):
    e = study["paste"]
    a = study["angle_deg"]
    pivot = e["pivot_mm"]
    require(
        all(number(x) and x >= 0 for x in [a, e["xy_drift_mm"], e["edge_mm"]])
        and a <= 180,
        "invalid tolerances",
    )
    require(copper.contains(geom), "nominal overhang")
    # Rotation chord bound is sufficient for arbitrary concave openings.
    u = (
        2
        * math.sin(math.radians(a) / 2)
        * max(math.dist(p, pivot) for p in geom.exterior.coords)
    )
    margin = geom.distance(copper.boundary) - e["xy_drift_mm"] - e["edge_mm"] - u
    # Independent witness at either end. A negative bound alone is not failure proof.
    witness = False
    for theta in (-a, a):
        end = rotate(geom, theta, origin=pivot)
        if (
            not copper.contains(end)
            or end.distance(copper.boundary) < e["xy_drift_mm"] + e["edge_mm"]
        ):
            witness = True
    return margin, witness


def certify(src, custom, native, cfg, study, side, *, observed=None):
    require(study["source"] == native["sha256"] == src["sha256"], "mixed boards")
    e = study["paste"]
    require(0 < e["alternate_scale"] < cfg["scale"] <= 1, "alternate scale")
    require(0 <= e["foil_error_mm"] < cfg["foil_mm"], "foil thickness")
    # Both alternatives undergo the same native shape, unit and identity checks.
    original = build(src, custom, cfg, side)
    baseline = verify(original, side, src, cfg, native)
    settings = cfg | {"scale": e["alternate_scale"]}
    variant = build(src, custom, settings, side)
    verify(variant, side, src, settings, native)
    doc = fromstring(original)
    alternatives = {n.get("id"): n for n in fromstring(variant)[1:]}
    before = {}
    for i, node in enumerate(doc[1:], 1):
        k = node.get("id")
        copper = Polygon(native["rows"][k]["points"])
        margin, witness = _check(_poly(node), copper, study)
        before[k] = (margin, witness)
        if margin <= 1e-9:
            require(
                baseline["rows"][i - 1]["shape"] == "rect", "custom geometry unresolved"
            )
            doc[i] = alternatives[k]
    text = tostring(doc, encoding="utf-8", default_namespace=None)
    if observed is None:
        return text
    require(text == observed, "vector bytes differ from regeneration")
    actual = fromstring(observed)
    require(
        actual.attrib == doc.attrib and len(actual) == len(doc),
        "coordinate system or count",
    )
    by_id = {}
    for node in actual[1:]:
        k = node.get("id")
        require(k in before and k not in by_id, "duplicate or unexpected ID")
        by_id[k] = _poly(node)
    require(set(by_id) == set(before), "missing object")
    gap = {k: math.inf for k in by_id}
    for a, b in combinations(by_id, 2):
        d = by_id[a].distance(by_id[b])
        gap[a] = min(gap[a], d)
        gap[b] = min(gap[b], d)
    rows = []
    for row in baseline["rows"]:
        k = row["id"]
        geom = by_id[k]
        old, witness = before[k]
        bound, now = _check(geom, Polygon(native["rows"][k]["points"]), study)
        bridge = gap[k] - 2 * (e["edge_mm"] + e["xy_drift_mm"])
        require(
            not now and bound > 1e-9 and bridge >= cfg["bridge_mm"],
            "unresolved tolerance",
        )
        areas = geom.area
        t = cfg["foil_mm"]
        low, high = t - e["foil_error_mm"], t + e["foil_error_mm"]
        rows.append(
            {
                "id": k,
                "shape": row["shape"],
                "original_margin_mm": old,
                "witness": witness,
                "changed": old <= 1e-9,
                "margin_mm": bound,
                "bridge_mm": bridge,
                "nominal_area_ratio": areas / (geom.length * t),
                "nominal_volume_mm3": areas * t,
                "old_volume_mm3": row["volume_mm3"],
                "volume_at_thickness_bounds_mm3": [areas * low, areas * high],
            }
        )
    return {
        "count": len(rows),
        "custom": baseline["custom"],
        "changed": sum(r["changed"] for r in rows),
        "witnesses_before": sum(r["witness"] for r in rows),
        "min_margin_mm": min(r["margin_mm"] for r in rows),
        "min_bridge_mm": min(r["bridge_mm"] for r in rows),
        "volume_delta_mm3": sum(
            r["nominal_volume_mm3"] - r["old_volume_mm3"] for r in rows
        ),
        "rows": rows,
        "release": False,
    }
