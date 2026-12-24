"""Sofle R10 carrier recheck. All envelopes are spatial hypotheses in mm."""

from __future__ import annotations

import math

from shapely import Polygon, STRtree, box
from shapely.affinity import rotate

from integration.carrier10 import assembly
from integration.design9 import contour, require
from integration.process import number


def swept_contact(moving, obstacle, offset):
    """Closed AABB slab intersection for affine translation; t in [0,1]."""
    require(len(moving) == len(obstacle) == 6 and len(offset) == 3, "3D boxes required")
    require(
        all(number(x) for obj in (moving, obstacle, offset) for x in obj),
        "invalid coordinate",
    )
    enter, leave = 0.0, 1.0
    for i, v in enumerate(offset):
        a, b = moving[i], moving[i + 3]
        c, d = obstacle[i], obstacle[i + 3]
        require(a < b and c < d, "degenerate bounds")
        if not v:
            if b < c or d < a:
                return None
            continue
        lo, hi = sorted(((c - b) / v, (d - a) / v))
        enter, leave = max(lo, enter), min(hi, leave)
    return [enter, leave] if enter <= leave else None


def motion(groups, cfg, obstacles):
    """Global frame over the complete lift and retraction, including the reverse path.

    Obstacles are worst-case 3D envelopes including placement and height errors.
    Use both shoe solids as extruded rectangles, not their overall bounding box.
    """
    hits = []
    for shoe, layers in enumerate(groups[1:], 1):
        for layer, (polygon, z, h) in enumerate(layers):
            x0, y0, x1, y1 = polygon.bounds
            require(polygon.equals(box(x0, y0, x1, y1)), "nonrectangular shoe")
            current = [x0, y0, z, x1, y1, z + h]
            for stage, travel in [
                ("lift", [0, 0, cfg["lift_mm"]]),
                ("slide", [0, -cfg["slide_mm"], 0]),
            ]:
                for i, obs in enumerate(obstacles):
                    interval = swept_contact(current, obs, travel)
                    if interval is not None:
                        hits.append(
                            {
                                "shoe": shoe,
                                "layer": layer,
                                "obstacle": i,
                                "stage": stage,
                                "forward": interval,
                                "reverse": [1 - interval[1], 1 - interval[0]],
                            }
                        )
                current = [a + b for a, b in zip(current, travel * 2, strict=True)]
    return hits


def margins(src, cfg, kind, edge):
    """Conservative relative displacement disk. Ports checked against whole solder lands."""
    require(number(edge) and edge >= 0, "edge error")
    groups, base = assembly(src, cfg, kind)
    body = groups[0][0][0]
    board, _ = contour(src, cfg["closure_mm"])
    x, y, u, v = board.bounds
    drift = (
        math.dist((x, y), (u, v))
        * abs(cfg["cte_tool"] - cfg["cte_board"])
        * cfg["delta_C"]
        * 1e-6
        + cfg["placement_mm"]
    )
    require(
        abs(drift - base["thermal_allowance_used"]) < 1e-9,
        "inconsistent thermal assumption",
    )
    gaps = []
    for (x, y), (w, h, angle) in zip(src["joint_xy"], src["joint_dims"], strict=True):
        require(min(w, h) > 0, "joint geometry")
        land = rotate(
            box(x - w / 2, y - h / 2, x + w / 2, y + h / 2), -angle, origin=(x, y)
        )
        gaps.append(body.distance(land) - drift - edge)
    ports = [Polygon(r) for r in body.interiors]
    # Distinct holes only. This does not certify neck widths within a merged port.
    dist = STRtree(ports).query_nearest(ports, exclusive=True, return_distance=True)[1]
    budget = {
        "port": min(gaps),
        "between_holes": float(min(dist)) - 2 * edge,
        "support": cfg["support_mm"] - drift - edge,
        "pocket": cfg["clearance_mm"] - drift - edge,
        "pin_board": 2.05 - cfg["pin_mm"] - drift - edge,
        "pin_tool": cfg["pin_hole_radius"] * math.cos(math.pi / 32)
        - cfg["pin_mm"]
        - edge,
        "flex": cfg["flex_mm"] - 2 * cfg["thickness_tol_mm"],
        "loading": cfg["lift_mm"]
        - cfg["part_height_mm"]
        - cfg["height_tol_mm"]
        - cfg["standoff_mm"]
        - cfg["thickness_tol_mm"],
    }
    return groups, {
        "process": kind,
        "oversize_mm": cfg["oversize_mm"],
        "drift_mm": drift,
        "min_reserve_mm": budget,
        "ports": len(ports) - 2,
        "checked": len(gaps),
        "rejected_indices": [i for i, n in enumerate(gaps) if n <= 1e-9],
        "limiting_joint": gaps.index(min(gaps)),
        "constraints_met": min(budget.values()) > 1e-9,
        "status": "HOLD",
        "release": False,
    }
