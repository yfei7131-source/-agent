"""Bounded, discrete re-positioning of two-arm carriers with a raised seat."""

from shapely import Polygon

from integration.carrier10 import assembly
from integration.design9 import contour, require
from integration.fixture12 import interference, registration
from integration.process import number


def solve(source, native, study, cfg, kind):
    """Return a planar and swept-motion candidate only. No material or physical proof."""
    require(
        kind == cfg["kind"] and cfg["source"] == source["sha256"],
        "revision or process mismatch",
    )
    for key in (
        "bottom_projection_extra_mm",
        "bottom_height_mm",
        "bottom_height_error_mm",
        "rise_error_mm",
        "maximum_depth_mm",
    ):
        require(number(cfg[key]) and cfg[key] >= 0, "bottom proxy measurements")
    require(cfg["bottom_height_mm"] > 0, "positive proxy required")
    rises = cfg["rise_candidates_mm"]
    xs = cfg["shoe_candidates_mm"]
    require(
        0 < len(rises) <= 12
        and 0 < len(xs) <= 16
        and all(number(x) for x in [*rises, *xs])
        and min(rises) >= 0,
        "candidate budget",
    )
    base, check = registration(source, native, cfg, study, kind)
    initial = interference(base, cfg, study)
    pads = {
        key: Polygon(row["points"])
        for key, row in native["rows"].items()
        if row["side"] == "B"
    }
    require(
        set(pads) == {p["id"] for p in source["pads"] if p["side"] == "B"},
        "bottom geometry missing",
    )
    body, _, height = base[0][0]
    board, _ = contour(source, cfg["closure_mm"])
    seat = Polygon(body.exterior).difference(
        board.buffer(-cfg["support_mm"], join_style="mitre")
    )
    require(
        seat.geom_type == "Polygon"
        and seat.is_valid
        and body.buffer(1e-7).covers(seat),
        "unsupported seat",
    )
    xy = (
        check["disk_mm"] + check["angular_chord_mm"] + cfg["bottom_projection_extra_mm"]
    )
    remaining = min(seat.distance(p) - xy for p in pads.values())
    result = {
        "before_hits": initial["worst"]["affected"],
        "bottom_count": len(pads),
        "before_overlaps": [key for key, p in pads.items() if p.intersects(body)],
        "margin_mm": check["reserves_mm"],
        "seat_margin_mm": remaining,
        "drift_mm": check["nominal"]["drift_mm"],
        "rotation_mm": check["angular_chord_mm"],
        "joints": check["nominal"]["checked"],
        "port_rejects": len(check["port_rejects"]),
        "conflicts": check.get("conflicts", []),
        "candidates": [],
        "selected": None,
    }
    if kind == "wave":
        # A clear metal seat is not equivalent to a clear solder column.
        # Bound the assumed populated footprint against the entire projected port.
        gaps = {key: body.boundary.distance(p) - xy for key, p in pads.items()}
        result["projected_conflicts_mm"] = {
            key: gap for key, gap in gaps.items() if gap <= 1e-9
        }
        result["nominal_projection_witnesses"] = [
            key
            for key, p in pads.items()
            if not body.contains(p.buffer(cfg["bottom_projection_extra_mm"]))
        ]
        result["seal_verified"] = False
    if not check["geometric_candidate"] or remaining <= 1e-9:
        return None, result
    # Lower plate top is a constant plane. An upper spacer seats the board along its rim.
    # Rank by height and by minimum movement from the incoming clamp location.
    first, second = cfg["shoe_x_mm"]
    for rise in sorted(set(rises)):
        reserve = (
            rise
            - cfg["rise_error_mm"]
            - cfg["bottom_height_mm"]
            - cfg["bottom_height_error_mm"]
        )
        depth = height + rise
        if reserve <= 1e-9 or depth + cfg["rise_error_mm"] > cfg["maximum_depth_mm"]:
            result["candidates"].append(
                {"rise_mm": rise, "reason": "insufficient height or excessive depth"}
            )
            continue
        for x in sorted(set(xs), key=lambda x: (abs(x - first), x)):
            variant = cfg | {"base_mm": depth, "shoe_x_mm": [x, second]}
            probe = {"rise_mm": rise, "x_mm": x}
            result["candidates"].append(probe)
            try:
                groups, meta = assembly(source, variant, kind)
            except ValueError as exc:
                probe["reason"] = str(exc)
                continue
            hit = interference(groups, variant, study)
            if hit["worst"]["affected"]:
                probe.update(
                    reason="swept interference", obstacles=hit["worst"]["affected"]
                )
                continue
            # Material under the stencil, solder targets and locators must remain unchanged.
            require(groups[0][0][0].equals(body), "plate changed")
            groups[0] = [base[0][0], (seat, height, rise), groups[0][1]]
            result.update(
                selected={
                    "rise_mm": rise,
                    "depth_mm": depth,
                    "bottom_reserve_mm": reserve,
                    "shoe_x_mm": [x, second],
                    "seats": meta["shoes"],
                    "movement": hit,
                    "locator_xy": meta["locator_xy"],
                }
            )
            return groups, result
    return None, result
