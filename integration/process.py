"""Operator-supplied engineering comparisons. No built-in process limits or machine IO."""

import math
from itertools import pairwise

from shapely import Polygon

UNITS = {
    "ratio": "1",
    "volume": "mm³",
    "bridge": "mm",
    "speed": "mm/s",
    "line_force": "N/mm",
    "separation": "mm/s",
    "peak": "°C",
    "tal": "s",
    "ramp": "°C/s",
    "oxygen": "ppm",
    "spi_volume": "mm³",
    "spi_area": "mm²",
    "spi_height": "mm",
}


def number(v):
    return type(v) in (float, int) and math.isfinite(v) and abs(v) < 1e10


def present(source):
    return (
        isinstance(source, str)
        and 0 < len(source.strip()) <= 128
        and source.strip().upper() not in ("N/A", "UNKNOWN", "—")
    )


def assess(kind, value, unit, material, equipment, measurement, *, target=None):
    """Independent limits intersect in output units. SPI is percent of nominal."""
    spi = kind.startswith("spi_")
    out = {
        "metric": kind,
        "unit": "%" if spi else UNITS[kind],
        "raw_unit": unit,
        "value": None,
        "status": "UNKNOWN",
        "window": None,
        "source": [],
        "release": False,
    }
    if not (unit == UNITS[kind] and number(value) and present(measurement)):
        return out
    if (
        value < 0
        and kind not in ("peak", "ramp")
        or kind == "oxygen"
        and value > 1_000_000
    ):
        return out
    out.update(raw=value, source=[measurement])
    if spi:
        if not number(target) or target <= 0:
            return out
        out["target"] = target
        value = 100 * value / target
    if not math.isfinite(value):
        return out
    out["value"] = value
    for band in (material, equipment):
        if not isinstance(band, (tuple, list)) or len(band) != 3:
            return out
        ref, lo, hi = band
        if not (present(ref) and number(lo) and number(hi) and lo <= hi):
            return out
        out["source"].append(ref)
    lo = max(material[1], equipment[1])
    hi = min(material[2], equipment[2])
    if lo > hi:
        return dict(out, status="CONFLICT")
    # Round-off only. Never widen a process band to the verification tolerance.
    return dict(
        out,
        window=[lo, hi],
        status="PASS" if lo - 1e-12 <= value <= hi + 1e-12 else "FAIL",
    )


def rows(values, source, limits):
    out = {}
    for key, val in values.items():
        pair = limits.get(key)
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            pair = (None, None)
        out[key] = assess(key, val, UNITS[key], *pair, source)
    return out


def thermal(zones, samples, liquidus, channel, source, limits):
    """Time s and measured board °C. Linear crossings, no extrapolation."""
    blank = rows({"peak": None, "tal": None, "ramp": None}, source, limits)
    if (
        type(zones) != int
        or zones not in (8, 10, 12)
        or channel != "TC-board"
        or not present(source)
        or not isinstance(samples, (list, tuple))
        or not 2 <= len(samples) <= 100000
        or not all(
            isinstance(p, (tuple, list)) and len(p) == 2 and all(map(number, p))
            for p in samples
        )
    ):
        return blank
    slopes = []
    tal = 0
    for (t, a), (s, b) in pairwise(samples):
        if s <= t:
            return blank
        dt = s - t
        slopes.append((b - a) / dt)
        if not number(liquidus):
            continue
        if min(a, b) > liquidus:
            tal += dt
        elif max(a, b) > liquidus:
            tal += dt * (max(a, b) - liquidus) / abs(a - b)
    # An incomplete rising/falling trace cannot certify time above liquidus.
    full = number(liquidus) and max(samples[0][1], samples[-1][1]) <= liquidus
    values = {
        "peak": max(p[1] for p in samples),
        "ramp": max(slopes),
        "tal": tal if full else None,
    }
    return {
        k: dict(v, zones=zones, channel=channel, liquidus=liquidus, points=len(samples))
        for k, v in rows(values, source, limits).items()
    }


def stencil(vertices, thickness, neighbors, unit, source, limits):
    """Straight-wall polygon with local foil thickness and same-plane neighbors."""
    values = {"ratio": None, "volume": None, "bridge": None}
    if (
        unit != "mm"
        or not present(source)
        or not isinstance(neighbors, (tuple, list))
        or len(neighbors) > 4096
    ):
        return rows(values, source, limits)

    def polygon(points):
        if not isinstance(points, (tuple, list)) or not 3 <= len(points) <= 4096:
            return None
        if not all(
            isinstance(v, (tuple, list)) and len(v) == 2 and all(map(number, v))
            for v in points
        ):
            return None
        p = Polygon(points)
        return p if p.is_valid and p.area > 0 else None

    shape = polygon(vertices)
    if shape is not None:
        if number(thickness) and thickness > 0:
            values.update(
                ratio=shape.area / (shape.length * thickness),
                volume=shape.area * thickness,
            )
        others = list(map(polygon, neighbors))
        if others and all(p is not None for p in others):
            values["bridge"] = min(shape.distance(p) for p in others)
    return rows(values, source, limits)
