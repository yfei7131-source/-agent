"""Compare nominal origin/angle, never infer machine library offsets."""

from collections import Counter

from integration.registration import BoardID, Transform


def translation(parts, positions):
    """Translation hypothesis from the first three distinct non-collinear CPL controls."""
    chosen = []
    for ref, x, y, *_ in positions:
        if ref not in parts or any(z[0] == ref for z in chosen):
            continue
        if chosen and (x, -y) == chosen[0][1:]:
            continue
        if len(chosen) == 2:
            (_, a, b), (_, c, d) = chosen
            if abs((x - a) * (d - b) - (-y - b) * (c - a)) <= 0.02:
                continue
        chosen.append((ref, x, -y))
        if len(chosen) == 3:
            break
    if len(chosen) != 3:
        raise ValueError("independent controls missing")
    offsets = [
        (round(parts[k][0] - x, 6), round(parts[k][1] - y, 6)) for k, x, y in chosen
    ]
    if any(max(abs(u - x), abs(v - y)) > 0.01 for u, v in offsets for x, y in offsets):
        raise ValueError("inconsistent source frames")
    return offsets[0]


def match_placements(key: BoardID, parts, bom, positions):
    conflicts = {}
    seen = Counter(row[0] for row in positions)
    for ref, x, y, side, angle in positions:
        problems = []
        if seen[ref] != 1:
            problems.append("duplicate")
        if ref not in parts:
            problems.append("no footprint")
        if ref not in bom:
            problems.append("no BOM")
        if ref in parts:
            a, b, theta, layer, package = parts[ref]
            if package != bom.get(ref):
                problems.append("package")
            if side not in ("top", "bottom") or layer != side:
                problems.append("side")
            u, v, _ = Transform(
                "mm", "F" if side == "top" else "B", (0, 0), 0, False
            ).normalize(x, -y, angle)
            if max(abs(a - u), abs(b - v)) > 0.01:
                problems.append("xy")
            if abs((theta - angle + 180) % 360 - 180) > 0.01:
                problems.append("angle")
        if problems:
            conflicts[ref] = problems
    for ref in set(bom) - set(seen):
        conflicts[ref] = ["missing position"]
    return {
        "scope": key.scope(),
        "bom": len(bom),
        "placed": len(positions),
        "paired": sum(ref not in conflicts for ref in seen),
        "conflicts": conflicts,
        "release": False,
    }
