"""Bounded process review. Observations are immutable. No equipment settings or release.

All range comparisons use user-supplied closed limits. SPI raw and reference errors
are absolute in the original unit. TC times are exact, readings have independently
bounded absolute errors. Foil vertices describe fixed, straight-wall apertures.
"""

from __future__ import annotations

from fractions import Fraction
from itertools import pairwise
from math import fsum, isfinite

from integration.process import UNITS, number, present, stencil

SCALARS = (
    "speed",
    "line_force",
    "separation",
    "oxygen",
    "spi_volume",
    "spi_area",
    "spi_height",
)
THERMAL = ("peak", "tal", "ramp")
FOIL = ("ratio", "volume", "bridge")


def _map(x):
    return x if isinstance(x, dict) else {}


def _q(x, *, positive=False, nonnegative=False):
    if type(x) not in (int, float) or not -1e10 < x < 1e10 or not number(x):
        raise ValueError("missing or invalid number")
    if (nonnegative and x < 0) or (positive and x <= 0):
        raise ValueError("quantity outside its physical domain")
    return Fraction(str(x))


def _error(record, key):
    try:
        return _q(record.get(key), nonnegative=True)
    except ValueError as exc:
        raise ValueError("missing or invalid " + key) from exc


def _limits(packet, key):
    pair = _map(packet.get("limits")).get(key)
    if not isinstance(pair, (list, tuple)) or len(pair) != 2:
        raise ValueError("material and equipment limits required")
    ranges = []
    refs = []
    for band in pair:
        if (
            not isinstance(band, (list, tuple))
            or len(band) != 3
            or not present(band[0])
        ):
            raise ValueError("traceable limits required")
        a, b = map(_q, band[1:])
        if a > b:
            raise ValueError("inverted individual limit")
        ranges.append((a, b))
        refs.append(band[0])
    lo = max(r[0] for r in ranges)
    hi = min(r[1] for r in ranges)
    if key not in ("peak", "ramp"):
        lo = max(0, lo)
    if key == "oxygen":
        hi = min(1000000, hi)
    return lo, hi, refs


def _scalar(packet, key):
    item = _map(packet.get(key))
    if item.get("unit") != UNITS[key] or not present(item.get("source")):
        raise ValueError("reading source or units")
    raw = _q(item.get("value"), nonnegative=True)
    if key.startswith("spi_"):
        u = _error(_map(packet.get("raw_uncertainty")), key)
        t = _q(item.get("target"), positive=True)
        e = _error(_map(packet.get("target_uncertainty")), key)
        if e >= t:
            raise ValueError("SPI reference interval includes zero")
        value = 100 * raw / t
        interval = (100 * (raw - u) / (t + e), 100 * (raw + u) / (t - e))

        def feasible(a, b):
            return (a * (t + e) / 100 + u, b * (t - e) / 100 - u)
    else:
        if key == "oxygen" and raw > 1000000:
            raise ValueError("ppm outside physical domain")
        u = _error(_map(packet.get("uncertainty")), key)
        value = raw
        interval = (raw - u, raw + u)

        def feasible(a, b):
            return (a + u, b - u)

    return value, interval, item["source"], feasible


def _min_max_ramp(xy, u):
    """Minimum possible peak slope for bounded independent errors.

    For an upper slope r, the largest reachable sample at j is
    min_i(T_i+u+r*(t_j-t_i)), i<=j. It must reach T_j-u.
    Thus every earlier i supplies a lower bound. Query the steepest
    tangent to the lower convex hull of earlier upper endpoints.
    """

    def slope(a, b):
        return (b[1] - a[1]) / (b[0] - a[0])

    hull = []
    best = None
    for t, c in xy:
        target = t, c - u
        if hull:
            left, right = 0, len(hull) - 1
            while left < right:
                k = (left + right) // 2
                if slope(hull[k], target) < slope(hull[k + 1], target):
                    left = k + 1
                else:
                    right = k
            v = slope(hull[left], target)
            best = v if best is None else max(v, best)
        upper = t, c + u
        while len(hull) > 1 and slope(hull[-2], hull[-1]) >= slope(hull[-1], upper):
            hull.pop()
        hull.append(upper)
    return best


def _temperature(prof):
    samples = prof.get("samples")
    if (
        type(prof.get("zones")) is not int
        or prof.get("zones") not in (8, 10, 12)
        or prof.get("units") != ["s", "°C"]
        or prof.get("channel") != "TC-board"
        or not present(prof.get("source"))
        or not isinstance(samples, list)
        or not 2 <= len(samples) <= 100000
    ):
        raise ValueError("8/10/12-zone TC-board trace in s and °C required")
    u = _error(prof, "tc_error_C")
    liquid = _q(prof.get("liquidus"))
    xy = []
    for point in samples:
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError("invalid TC pair")
        t, c = map(_q, point)
        if xy and xy[-1][0] >= t:
            raise ValueError("nonincreasing TC time")
        xy.append((t, c))
    if max(xy[0][1], xy[-1][1]) + u > liquid:
        raise ValueError("incomplete TC trace at worst error")

    def tal(level):
        # Integrate the strictly positive part of the time axis, including flats.
        seconds = []
        for (t, c), (s, d) in pairwise(xy):
            if c > level and d > level:
                seconds.append(float(s - t))
            elif (c > level) != (d > level):
                cross = t + (s - t) * (level - c) / (d - c)
                seconds.append(float(cross - t if c > level else s - cross))
        return Fraction(str(fsum(seconds)))

    def ramp(offset):
        return max((b - a + offset) / (s - t) for (t, a), (s, b) in pairwise(xy))

    peak = max(y for _, y in xy)
    return {
        "peak": (peak, (peak - u, peak + u)),
        "tal": (tal(liquid), (tal(liquid + u), tal(liquid - u))),
        "ramp": (ramp(0), (_min_max_ramp(xy, u), ramp(2 * u))),
    }


def _foil(foil):
    vertices = foil.get("vertices")
    neighbors = foil.get("neighbors")
    if (
        not isinstance(vertices, list)
        or not isinstance(neighbors, list)
        or not 1 <= len(neighbors) <= 4096
        or any(
            not isinstance(path, list) or not 3 <= len(path) <= 4096
            for path in [vertices, *neighbors]
        )
        or sum(map(len, neighbors)) > 100000
    ):
        raise ValueError("polygon and neighboring geometry required")
    for path in [vertices, *neighbors]:
        for point in path:
            if not isinstance(point, list) or len(point) != 2:
                raise ValueError("invalid aperture point")
            _q(point[0])
            _q(point[1])
    t = _q(foil.get("thickness"), positive=True)
    u = _error(foil, "thickness_error_mm")
    shift = _error(foil, "position_error_mm")
    if t <= u:
        raise ValueError("foil thickness interval includes zero")
    evaluation = stencil(
        vertices, float(t), neighbors, foil.get("unit"), foil.get("source"), {}
    )
    a, b, g = [_q(evaluation[k]["value"], nonnegative=True) for k in FOIL]
    if not a or not b or not g:
        raise ValueError("zero area, contact or overlap")

    # Decimal axis-aligned calibration rectangles admit exact arithmetic, even
    # when binary subtraction would round a closed 0.1 mm limit downward.
    def bounds(points):
        pts = {(_q(x), _q(y)) for x, y in points}
        xs, ys = zip(*pts, strict=True)
        return min(xs), min(ys), max(xs), max(ys)

    paths = [vertices, *neighbors]
    if all(
        len(path) == 4
        and all(x == u or y == v for (x, y), (u, v) in pairwise(path + [path[0]]))
        for path in paths
    ):
        x, y, xmax, ymax = bounds(vertices)
        width, height = xmax - x, ymax - y
        b = width * height * t
        a = width * height / (2 * t * (width + height))
        gaps = []
        for points in neighbors:
            i, j, m, n = bounds(points)
            dx, dy = max(0, x - m, i - xmax), max(0, y - n, j - ymax)
            if dx and dy:
                break
            gaps.append(dx + dy)
        else:
            g = min(gaps)
    return {
        "ratio": (a, (a * t / (t + u), a * t / (t - u))),
        "volume": (b, (b * (t - u) / t, b * (t + u) / t)),
        "bridge": (g, (g - 2 * shift, g + 2 * shift)),
    }


def _num(v):
    y = float(v)
    if not isfinite(y) or (y == 0 and v != 0):
        raise ValueError("unrepresentable response")
    return y


def _review(packet, key, read):
    row = {
        "metric": key,
        "unit": "%" if key.startswith("spi_") else UNITS[key],
        "before": None,
        "interval": None,
        "window": None,
        "feasible": None,
        "source": [],
        "reason": "",
        "state": "BLOCKED",
        "release": False,
    }
    try:
        lo, hi, refs = _limits(packet, key)
        row.update(source=refs)
        if lo > hi:
            return dict(
                row,
                state="INFEASIBLE",
                reason="disjoint material/equipment or physical limits",
            )
        row["window"] = [_num(lo), _num(hi)]
        value, (a, b), source, feasible = read()
        row.update(
            before=_num(value), interval=[_num(a), _num(b)], source=[source, *refs]
        )
        if feasible:
            low, high = feasible(lo, hi)
            if low > high:
                return dict(
                    row,
                    state="INFEASIBLE",
                    reason="uncertainty exhausts measurement window",
                )
            row.update(feasible=[_num(low), _num(high)], feasible_unit=UNITS[key])
        row["margin"] = _num(min(a - lo, hi - b))
        if key == "bridge" and a <= 0:
            return dict(row, state="RISK", reason="relative drift may close bridge")
        if lo <= a and b <= hi:
            return dict(
                row, state="INSIDE", reason="bounded response inside supplied limits"
            )
        if b < lo or a > hi:
            return dict(row, state="OUTSIDE", reason="entire interval outside window")
        return dict(row, state="RISK", reason="boundary crossing possible")
    except (ValueError, OverflowError, ZeroDivisionError) as exc:
        return dict(row, reason=str(exc))


def audit(packet: dict) -> dict:
    """Thirteen response envelopes. INSIDE refers to explicit assumptions only."""
    packet = _map(packet)
    rows = [_review(packet, k, lambda key=k: _scalar(packet, key)) for k in SCALARS]
    for name, metrics, compute in [
        ("profile", THERMAL, _temperature),
        ("foil", FOIL, _foil),
    ]:
        payload = _map(packet.get(name))
        reason = "measurement required"
        try:
            data = compute(payload)
        except (ValueError, OverflowError, ZeroDivisionError) as exc:
            reason = str(exc)
            data = {}

        def get(k, data=data, reason=reason, payload=payload):
            if k not in data:
                raise ValueError(reason)
            return *data[k], payload["source"], None

        rows.extend(_review(packet, k, lambda key=k: get(key)) for k in metrics)
    z = _map(packet.get("profile")).get("zones")
    return {
        "status": "HOLD",
        "release": False,
        "rows": rows,
        "zones": z if type(z) is int and z in (8, 10, 12) else None,
    }
