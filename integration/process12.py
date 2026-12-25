"""Cross-check physically linked readings, keeping the original thirteen rows."""

from __future__ import annotations

import re
from itertools import pairwise

from integration.observations import validate
from integration.process import UNITS, present
from integration.process11 import _error, _foil, _limits, _map, _num, _q, _temperature
from integration.process11 import audit as independent


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _trace(record, ref):
    _require(
        record.get("run") == ref and present(record.get("source")),
        "missing trace or object/batch mismatch",
    )
    return record["source"]


def _value(packet, key, ref, positive=False):
    rec = _map(packet.get(key))
    _require(rec.get("unit") == UNITS[key], "measurement unit mismatch")
    source = _trace(rec, ref)
    x = _q(rec.get("value"), nonnegative=True)
    u = _error(
        _map(
            packet.get("raw_uncertainty" if key.startswith("spi_") else "uncertainty")
        ),
        key,
    )
    _require(
        x > u if positive else x >= u, "uncertainty reaches invalid physical domain"
    )
    return x, x - u, x + u, source


def _row(key, unit, obj, run):
    return {
        "metric": key,
        "unit": unit,
        "object": obj,
        "run": run,
        "before": None,
        "interval": None,
        "window": None,
        "source": [],
        "state": "BLOCKED",
        "reason": "missing scoped measurement",
        "release": False,
    }


def _compare(row, nominal, lo, hi, source, bounds):
    a, b, refs = bounds
    _require(lo <= nominal <= hi, "inverted envelope")
    row.update(
        before=_num(nominal), interval=[_num(lo), _num(hi)], source=[*source, *refs]
    )
    if a > b:
        return dict(row, state="INFEASIBLE", reason="limits do not intersect")
    row.update(window=[_num(a), _num(b)], margin=_num(min(lo - a, b - hi)))
    if a <= lo and hi <= b:
        return dict(
            row, state="INSIDE", reason="bounded response within supplied limits"
        )
    if hi < a or lo > b:
        return dict(row, state="OUTSIDE", reason="no overlap with supplied limits")
    return dict(row, state="RISK", reason="measurement uncertainty crosses limit")


def _printing(packet, row, ref):
    force, fl, fh, fref = _value(packet, "line_force", ref)
    speed, sl, sh, sref = _value(packet, "speed", ref, True)
    return _compare(
        row, force / speed, fl / sh, fh / sl, [fref, sref], _limits(packet, "impulse")
    )


def _closure(packet, row, ref):
    _require(
        _map(packet.get("spi_height")).get("basis") == "area-weighted-mean",
        "SPI mean height definition required",
    )
    v, vl, vh, vs = _value(packet, "spi_volume", ref)
    a, al, ah, ar = _value(packet, "spi_area", ref)
    h, hl, hh, hr = _value(packet, "spi_height", ref)
    lo, hi = vl - ah * hh, vh - al * hl
    row.update(
        before=_num(v - a * h),
        interval=[_num(lo), _num(hi)],
        window=[0, 0],
        source=[vs, ar, hr],
    )
    if not lo <= 0 <= hi:
        return dict(
            row, state="INFEASIBLE", reason="V and area times mean height are disjoint"
        )
    return dict(
        row,
        state="COMPATIBLE",
        reason="volume conservation possible, not a quality approval",
    )


def _transfer(packet, row, ref):
    v, vl, vh, vs = _value(packet, "spi_volume", ref)
    foil = _map(packet.get("foil"))
    fs = _trace(foil, ref)
    nominal, (lo, hi) = _foil(foil)["volume"]
    return _compare(
        row,
        100 * v / nominal,
        100 * vl / hi,
        100 * vh / lo,
        [vs, fs],
        _limits(packet, "transfer_pct"),
    )


def _oxygen(packet, row, ref):
    gas = _map(packet.get("oxygen"))
    source = _trace(gas, ref)
    _require(
        gas.get("units") == ["s", "ppm"]
        and gas.get("unit") == "ppm"
        and gas.get("channel") == "O2-analyzer",
        "O2 analyzer trace in seconds and ppm required",
    )
    u = _error(_map(packet.get("uncertainty")), "oxygen")
    pairs = gas.get("samples")
    _require(
        isinstance(pairs, list) and 2 <= len(pairs) <= 20000,
        "oxygen time series required",
    )
    x = []
    for pair in pairs:
        _require(isinstance(pair, list) and len(pair) == 2, "invalid analyzer record")
        t, c = map(_q, pair)
        _require(
            u <= c <= 1000000 - u and (not x or x[-1][0] < t),
            "invalid ppm range or times",
        )
        x.append((t, c))
    limit = _limits(packet, "oxygen")
    low = min(c for t, c in x)
    peak = max(c for t, c in x)
    area = sum((b - a) * (c + d) / 2 for (a, c), (b, d) in pairwise(x))
    mean = area / (x[-1][0] - x[0][0])
    row.update(
        time_mean_ppm=_num(mean),
        duration_s=_num(x[-1][0] - x[0][0]),
        sample_count=len(x),
        peak_ppm=_num(peak),
        minimum_ppm=_num(low),
    )
    r = _compare(row, mean, low - u, peak + u, [source], limit)
    if limit[0] <= limit[1] and (peak - u > limit[1] or low + u < limit[0]):
        r.update(state="OUTSIDE", reason="at least one definite excursion")
    return r


def _reflow(packet, row, ref):
    prof = _map(packet.get("profile"))
    channels = prof.get("others")
    _require(
        isinstance(channels, list) and 1 <= len(channels) <= 15,
        "two or more synchronized TC channels required",
    )
    values = []
    refs = []
    ids = []
    length = 0
    for ch in [prof, *channels]:
        ch = _map(ch)
        refs.append(_trace(ch, ref))
        _require(
            present(ch.get("sensor")) and ch["sensor"] not in ids,
            "TC IDs missing or repeated",
        )
        ids.append(ch["sensor"])
        _require(
            all(
                ch.get(k) == prof.get(k)
                for k in ("zones", "liquidus", "units", "channel")
            ),
            "TC configuration mismatch",
        )
        points = ch.get("samples")
        _require(
            isinstance(points, list) and (length := length + len(points)) <= 40000,
            "TC point budget",
        )
        values.append(_temperature(ch))
        _require(
            [p[0] for p in points] == [p[0] for p in prof["samples"]],
            "TC clocks differ",
        )
    metrics = {}
    for name in ("peak", "tal", "ramp"):
        a, b, _ = _limits(packet, name)
        norms = [x[name][0] for x in values]
        low = min(x[name][1][0] for x in values)
        high = max(x[name][1][1] for x in values)
        metrics[name] = {
            "unit": UNITS[name],
            "minimum_nominal": _num(min(norms)),
            "maximum_nominal": _num(max(norms)),
            "interval": [_num(low), _num(high)],
            "window": [_num(a), _num(b)] if a <= b else None,
            "definite_excursion": any(
                x[name][1][0] > b or x[name][1][1] < a for x in values
            ),
            "bounded": a <= low <= high <= b,
        }
    row.update(sensors=ids, zones=prof["zones"], responses=metrics)
    norm = lo = hi = 0
    channels = [prof, *channels]
    errors = [_error(ch, "tc_error_C") for ch in channels]
    for points in zip(*(ch["samples"] for ch in channels), strict=True):
        # Maximum over time is attained at a knot for piecewise linear TC differences.
        readings = [_q(p[1]) for p in points]
        bottom = [v - u for v, u in zip(readings, errors, strict=True)]
        top = [v + u for v, u in zip(readings, errors, strict=True)]
        norm = max(norm, max(readings) - min(readings))
        lo = max(lo, max(bottom) - min(top))
        hi = max(
            hi,
            max(
                x - y for i, x in enumerate(top) for j, y in enumerate(bottom) if i != j
            ),
        )
    r = _compare(row, norm, lo, hi, refs, _limits(packet, "tc_spread"))
    if any(m["window"] is None for m in metrics.values()):
        r.update(state="INFEASIBLE", reason="empty TC material/equipment intersection")
    elif r["state"] != "INFEASIBLE" and any(
        m["definite_excursion"] for m in metrics.values()
    ):
        r.update(state="OUTSIDE", reason="at least one TC response outside limits")
    elif r["state"] == "INSIDE" and not all(m["bounded"] for m in metrics.values()):
        r.update(state="RISK", reason="at least one TC envelope crosses limit")
    return r


CHECKS = [
    ("impulse", "N·s/mm²", "speed", _printing),
    ("oxygen_trace", "ppm", "oxygen", _oxygen),
    ("tc_spread", "°C", "profile", _reflow),
    ("spi_balance", "mm³", "spi_volume", _closure),
    ("transfer_pct", "%", "spi_volume", _transfer),
]


def audit(packet: dict, *, scope=None, digest=None) -> dict:
    """Product caller supplies trusted board scope and SHA256. No missing identity fallback."""
    p = _map(packet)
    verified = False
    if (
        p
        and isinstance(scope, list)
        and len(scope) == 4
        and isinstance(digest, str)
        and re.fullmatch("[0-9a-f]{64}", digest)
    ):
        try:
            validate(p, scope, digest)
            verified = True
        except (TypeError, ValueError, OverflowError):
            pass
    if not verified and (scope is not None or digest is not None):
        p = {}
    result = independent(p)
    coupled = []
    for key, unit, anchor, calc in CHECKS:
        ref = _map(p.get(anchor)).get("run")
        ok = (
            verified
            and isinstance(ref, list)
            and len(ref) == 3
            and all(present(k) for k in ref)
        )
        row = _row(key, unit, ref[2] if ok else None, ref if ok else None)
        try:
            _require(ok, "board, lot, run and object binding required")
            row = calc(p, row, ref)
        except (ValueError, OverflowError, ZeroDivisionError) as exc:
            row.update(state="BLOCKED", reason=str(exc))
        coupled.append(row)
    return dict(
        result,
        scope=scope if verified else None,
        sha256=digest if verified else None,
        identity_matched=verified,
        coupled=coupled,
        authority="HOLD",
    )
