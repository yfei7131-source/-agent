"""Parameter study of two removable spring shoes per carrier, dimensions in mm."""

from math import hypot

from shapely import Point, box, union_all

from integration.design9 import contour, fixture, require


def assembly(source, cfg, kind):
    body, report = fixture(source, cfg, kind)
    board, _ = contour(source, cfg["closure_mm"])
    wall = body[1][0]
    drift = report["thermal_allowance_used"]
    height = source["thickness"]
    tol = cfg["thickness_tol_mm"]
    stem = height - cfg["pocket_mm"]
    pin = cfg["pin_mm"]
    lift = cfg["lift_mm"]
    slide = cfg["slide_mm"]
    finger = cfg["contact_mm"]
    width = cfg["tab_width_mm"]
    part = cfg["part_height_mm"] + cfg["height_tol_mm"]
    reach = cfg["standoff_mm"]
    require(
        min(width, part, stem - tol, reach, pin, cfg["arm_mm"]) > 0
        and min(tol, cfg["height_tol_mm"], cfg["part_height_mm"], cfg["delta_C"]) >= 0,
        "dimensions",
    )
    require(
        0 <= drift < 2.05 - pin
        and pin < cfg["pin_hole_radius"]
        and drift < cfg["clearance_mm"],
        "locator tolerance",
    )
    require(
        0 <= tol * 2 <= cfg["flex_mm"]
        and 0 < drift < finger
        and slide > finger + drift,
        "seating stroke",
    )
    require(
        lift > part + tol + reach and cfg["support_mm"] > drift, "loading or support"
    )
    # Conservative assumed planar keepouts only, not component courtyard data.
    parts = union_all(
        [
            Point(p["xy"]).buffer(
                hypot(*p["size"]) / 2 + (3 if p["shape"] == "custom" else reach)
            )
            for p in source["pads"]
        ]
        + [
            Point(x).buffer(hypot(w, h) / 2 + reach)
            for x, (w, h, _) in zip(
                source["joint_xy"], source["joint_dims"], strict=True
            )
        ]
    )
    outside = board.buffer(drift)
    edge = min(board.exterior.coords, key=lambda t: t[1])[1]
    z = cfg["base_mm"] + cfg["pocket_mm"]
    arms = []
    for x in cfg["shoe_x_mm"]:
        a, b = x - width / 2, x + width / 2
        foot = box(a, edge - 3, b, edge - 1.5)
        head = box(a, edge - 3, b, edge + finger)
        swept = box(a, edge - 3 - slide, b, edge + finger)
        parked = box(a, edge - 3 - slide, b, edge + finger - slide)
        contact = head.intersection(board.buffer(-drift))
        require(
            wall.contains(box(a, edge - 3 - slide, b, edge - 1.5))
            and parked.disjoint(outside)
            and contact.area > width * 0.2,
            "shoe load sweep",
        )
        require(
            parts.distance(head) > drift and all(swept.disjoint(m[2]) for m in arms),
            "component or clamp collision",
        )
        arms.append(
            (
                [(foot, z, stem), (head, z + stem, cfg["arm_mm"])],
                {
                    "x_mm": x,
                    "min_contact_mm2": contact.area,
                    "component_planar_gap_mm": head.distance(parts) - drift,
                    "park_gap_mm": parked.distance(outside),
                },
                swept,
            )
        )
    require(len(arms) == 2, "two shoes")
    report.update(
        shoes=[m[1] for m in arms],
        min_support_mm=cfg["support_mm"] - drift,
        locator_gap_mm=2.05 - pin - drift,
        vertical_gap_mm=lift - part - tol - reach,
        flex_reserve_mm=cfg["flex_mm"] - 2 * tol,
        travel="Raise by lift, retract by slide, remove shoes vertically, load board, reverse. Continuous swept boxes with assumed tolerances.",
        qualification="HOLD, board envelope and assumed component proxies only. No measured preload, 3D courtyards or thermal warp.",
    )
    return [body, *(m[0] for m in arms)], report
