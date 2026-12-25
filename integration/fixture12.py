"""Angular registration, protected copper and independent moving shoe checks."""

from __future__ import annotations

import math

from shapely import Polygon, STRtree, box
from shapely.affinity import rotate

from integration.design9 import contour, require
from integration.fixture11 import margins, motion
from integration.process import number


def _joints(source):
    for (x, y), (w, h, a) in zip(source["joint_xy"], source["joint_dims"], strict=True):
        yield rotate(box(x - w / 2, y - h / 2, x + w / 2, y + h / 2), -a, origin=(x, y))


def _separation(joints, lands):
    nearest = STRtree(list(lands.values()))
    keys = list(lands)
    rows = []
    for i, j in enumerate(joints):
        index, distance = nearest.query_nearest(j, return_distance=True)
        rows.append((float(distance[0]), i, keys[index[0]]))
    return sorted(rows)


def registration(source, native, cfg, study, kind):
    """Uniform relative drift disk plus a bounded rotation at the first locating pin."""
    require(source["sha256"] == native["sha256"] == study["source"], "different board")
    angle = study["angle_deg"]
    require(number(angle) and 0 <= angle <= 180, "angle in degrees")
    groups, base = margins(source, cfg, kind, study["cut_mm"])
    body = groups[0][0][0]
    from integration.design9 import fixture

    pivot = fixture(source, cfg, kind)[1]["locator_xy"][0]
    joints = list(_joints(source))
    disk = base["drift_mm"] + study["cut_mm"]
    board, _ = contour(source, cfg["closure_mm"])

    def excursion(poly):
        return (
            max(math.dist(p, pivot) for p in poly.exterior.coords)
            * 2
            * math.sin(math.radians(angle) / 2)
        )

    move = excursion(board)
    remaining = {
        k: v - (move if k in ("support", "pocket", "pin_board") else 0)
        for k, v in base["min_reserve_mm"].items()
    }
    slack = [body.distance(j) - disk - excursion(j) for j in joints]
    remaining["port"] = min(slack)
    # Endpoint positions are independent witnesses of insufficient radial budget.
    # The chord bound above, not this finite sample, screens the continuous interval.
    witness = {}
    for a in (-angle, 0, angle):
        check = [body.distance(rotate(j, a, origin=pivot)) - disk for j in joints]
        witness[str(a)] = {
            "blocked": sum(x <= 0 for x in check),
            "minimum_mm": min(check),
        }
    result = {
        "source": source["sha256"],
        "kind": kind,
        "nominal": base,
        "angle_deg": angle,
        "pivot_mm": pivot,
        "disk_mm": disk,
        "angular_chord_mm": move,
        "port_rejects": [i for i, x in enumerate(slack) if x <= 0],
        "reserves_mm": remaining,
        "rotation_witnesses": witness,
        "release": False,
        "status": "HOLD",
    }
    if kind == "wave":
        # A selective mask cannot simultaneously uncover and cover intersecting
        # swept domains, even when tool offsets are chosen separately per joint.
        expected = {p["id"] for p in source["pads"] if p["side"] == "B"}
        copper = {
            k: Polygon(v["points"])
            for k, v in native["rows"].items()
            if v["side"] == "B"
        }
        require(
            set(copper) == expected
            and all(g.is_valid and g.area > 0 for g in copper.values()),
            "incomplete bottom copper",
        )
        pairs = _separation(joints, copper)
        openings = [Polygon(r) for r in body.interiors]

        def clearance(poly):
            if not body.contains(poly):
                return -disk - excursion(poly)
            return poly.distance(body.boundary) - disk - excursion(poly)

        safe = {k: clearance(g) for k, g in copper.items()}
        remaining["bottom_cover"] = min(safe.values())
        result.update(
            protected=len(safe),
            bottom_rejects={k: v for k, v in safe.items() if v <= 0},
            critical_gap_mm=pairs[0][0],
            uniform_disk_upper_bound_mm=pairs[0][0] / 2,
            conflicts=[[j, k, d - 2 * disk] for d, j, k in pairs if d <= 2 * disk],
            hole_count=len(openings),
            closest_pair=pairs[0][1:],
        )
    result["geometric_candidate"] = min(remaining.values()) > 1e-9
    return groups, result


def _box_contact(layers, travel, obstacle):
    """Independent 3D swept volume for one-axis travel of extruded rectangles."""
    require(sum(t != 0 for t in travel) == 1, "axis motion required")
    x, y, z, X, Y, Z = obstacle
    dx, dy, dz = travel
    polygon, start, height = layers
    a, b, c, d = polygon.bounds
    reach = box(min(a, a + dx), min(b, b + dy), max(c, c + dx), max(d, d + dy))
    return (
        reach.intersects(box(x, y, X, Y))
        and max(start, start + dz) + height >= z
        and min(start, start + dz) <= Z
    )


def interference(groups, cfg, study):
    from shapely.affinity import translate

    errors = study["shoe_error_mm"]
    require(
        len(errors) == 3 and all(number(x) and x >= 0 for x in errors),
        "relative box tolerances",
    )
    obstacles = study["obstacles_mm"]
    result = {}
    for mode, mult in [("nominal", 0), ("worst", 1)]:
        expanded = [
            [
                x + mult * (1 if i >= 3 else -1) * errors[i % 3]
                for i, x in enumerate(obs)
            ]
            for obs in obstacles
        ]
        hits = motion(groups, cfg, expanded)
        check = set()
        n = 0
        for j, obj in enumerate(expanded):
            for k, shoe in enumerate(groups[1:], 1):
                for i, (polygon, z, depth) in enumerate(shoe):
                    lifted = z + cfg["lift_mm"]
                    for stage, part, sweep in [
                        ("lift", (polygon, z, depth), (0, 0, cfg["lift_mm"])),
                        ("slide", (polygon, lifted, depth), (0, -cfg["slide_mm"], 0)),
                    ]:
                        n += 1
                        if _box_contact(part, sweep, obj):
                            check.add((j, k, i, stage))
                        shifted = (
                            translate(part[0], sweep[0], sweep[1]),
                            part[1] + sweep[2],
                            depth,
                        )
                        require(
                            _box_contact(shifted, tuple(-v for v in sweep), obj)
                            == _box_contact(part, sweep, obj),
                            "reverse sweep",
                        )
        require(
            check == {(h["obstacle"], h["shoe"], h["layer"], h["stage"]) for h in hits},
            "swept volume disagreement",
        )
        result[mode] = {
            "checks_per_direction": n,
            "hits": hits,
            "affected": sorted({x["obstacle"] for x in hits}),
        }
    return result
