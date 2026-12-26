"""Conveyor inversion and co-registration for immutable process observations."""

from __future__ import annotations

from copy import deepcopy

from integration.design9 import require
from integration.process import present
from integration.process11 import _error, _limits, _map, _q
from integration.process12 import audit


def _trace(p):
    run = _map(p.get("speed")).get("run")
    require(
        isinstance(run, list) and len(run) == 3 and all(map(present, run)),
        "board run required",
    )
    for key in ("profile", "line_force", "separation", "oxygen"):
        require(_map(p.get(key)).get("run") == run, "different board run")
    shot = _map(p.get("foil")).get("run")
    require(
        isinstance(shot, list)
        and len(shot) == 3
        and all(map(present, shot))
        and shot[:2] == run[:2],
        "foil lot or cycle mismatch",
    )
    for key in ("spi_volume", "spi_area", "spi_height"):
        require(_map(p.get(key)).get("run") == shot, "SPI object mismatch")
    tc = p["profile"]
    gas = p["oxygen"]
    c = _map(tc.get("chain"))
    require(
        c.get("run") == run
        and present(c.get("source"))
        and c.get("units") == ["mm", "mm/s", "s"],
        "conveyor trace in mm, mm/s, s required",
    )
    pairs = gas["samples"]
    require(
        pairs[0][0] <= tc["samples"][0][0] and pairs[-1][0] >= tc["samples"][-1][0],
        "oxygen trace does not cover TC",
    )
    stamp = _q(gas.get("at_s"))
    require(
        any(_q(t) == stamp and _q(y) == _q(gas.get("value")) for t, y in pairs),
        "scalar oxygen must identify an analyzer sample",
    )
    return tc, c


def _speed(p):
    tc, c = _trace(p)
    sections = c.get("sections")
    require(
        isinstance(sections, list) and len(sections) == tc["zones"],
        "one residence band per zone",
    )
    metric = {"limits": {"chain": c.get("limits")}}
    lo, hi, refs = _limits(metric, "chain")
    v = _q(c.get("speed"), positive=True)
    u = _error(c, "error")
    require(v > u and lo > 0, "positive conveyor speed required")
    entry = _q(c.get("entry_s"))
    start, stop = map(_q, [tc["samples"][0][0], tc["samples"][-1][0]])
    require(start <= entry < stop, "entry outside TC trace")
    length_low = length_high = 0
    zones = []
    feasible_low, feasible_high = lo + u, hi - u
    for i, rec in enumerate(sections, 1):
        rec = _map(rec)
        length = _q(rec.get("length"), positive=True)
        err = _error(rec, "error")
        band = rec.get("dwell")
        require(
            length > err and isinstance(band, list) and len(band) == 2,
            "zone length or dwell",
        )
        a, b = (_q(x, positive=True) for x in band)
        require(a <= b, "inverted dwell")
        lower, upper = length - err, length + err
        length_low += lower
        length_high += upper
        # Entire rectangle of length and speed errors must fit each closed dwell band.
        left, right = upper / b + u, lower / a - u
        feasible_low, feasible_high = max(feasible_low, left), min(feasible_high, right)
        zones.append(
            {
                "zone": i,
                "dwell_s": [float(lower / (v + u)), float(upper / (v - u))],
                "speed_mm_s": [float(left), float(right)] if left <= right else None,
                "exit_s": [
                    float(entry + length_low / (v + u)),
                    float(entry + length_high / (v - u)),
                ],
                "inside": left <= v <= right,
            }
        )
    out = {
        "metric": "chain",
        "zones": zones,
        "source": [c["source"], *refs],
        "raw_mm_s": float(v),
        "error_mm_s": float(u),
        "feasible_mm_s": None,
        "state": "INFEASIBLE",
        "reason": "no common robust speed",
        "release": False,
    }
    if feasible_low > feasible_high:
        return out
    out.update(feasible_mm_s=list(map(float, (feasible_low, feasible_high))))
    if entry + length_high / (v - u) > stop:
        return dict(
            out, state="BLOCKED", reason="TC record ends before worst-case exit"
        )
    if not feasible_low <= v <= feasible_high:
        return dict(out, state="OUTSIDE", reason="measured speed is not robust")
    return dict(out, state="INSIDE", reason="bounded dwell at measured speed only")


def _force_window(p):
    """Solve for line force at observed print speed, without changing the observation."""
    a, b, _ = _limits(p, "line_force")
    c, d, _ = _limits(p, "impulse")
    v = _q(p["speed"]["value"], positive=True)
    speed_error = _error(p["uncertainty"], "speed")
    force_error = _error(p["uncertainty"], "line_force")
    require(v > speed_error, "vanishing print speed")
    lower = max(a, c * (v + speed_error)) + force_error
    upper = min(b, d * (v - speed_error)) - force_error
    return [float(lower), float(upper)] if lower <= upper else None


def analyze(packet, *, scope, digest):
    """Trusted caller binds project scope and digest independently of the packet."""
    result = audit(packet, scope=scope, digest=digest)
    if result["identity_matched"]:
        keys = (
            "speed",
            "line_force",
            "separation",
            "oxygen",
            "spi_volume",
            "spi_area",
            "spi_height",
            "foil",
            "profile",
            "uncertainty",
            "raw_uncertainty",
            "target_uncertainty",
            "limits",
        )
        result["observations"] = {k: deepcopy(packet[k]) for k in keys if k in packet}
    data = result["rows"] + result["coupled"]
    states = {r["state"] for r in data}
    chain = {
        "metric": "chain",
        "state": "BLOCKED",
        "reason": "missing linked measurements",
        "release": False,
    }
    if result["identity_matched"] and "BLOCKED" not in states:
        try:
            chain = _speed(packet)
            result["force_N_mm_at_observed_speed"] = _force_window(packet)
        except (
            ValueError,
            KeyError,
            TypeError,
            OverflowError,
            ZeroDivisionError,
        ) as exc:
            chain["reason"] = str(exc)
    states.add(chain["state"])
    if (
        "force_N_mm_at_observed_speed" in result
        and result["force_N_mm_at_observed_speed"] is None
    ):
        states.add("INFEASIBLE")
    state = next(
        (s for s in ("BLOCKED", "INFEASIBLE", "OUTSIDE", "RISK") if s in states),
        "INSIDE",
    )
    return dict(
        result,
        chain=chain,
        state=state,
        synthetic=bool(result["identity_matched"] and packet["type"] == "fixture"),
    )
