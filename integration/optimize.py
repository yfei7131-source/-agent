"""Only optimize quantities supported by measured windows. No inverse thermal guess."""

from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, Decimal

from integration.process import UNITS, number, present, thermal

GROUPS = {
    "printing": ["speed", "line_force", "separation"],
    "aperture": ["ratio", "volume", "bridge"],
    "reflow": ["peak", "tal", "ramp"],
    "oxygen": ["oxygen"],
}
for metric in UNITS:
    if metric.startswith("spi_"):
        GROUPS[metric] = [metric]


def candidate(item, error):
    """Minimize |z-x| subject to [z-u,z+u] inside the material/equipment intersection."""
    value = item["value"]
    out = {
        "metric": item["metric"],
        "unit": item["unit"],
        "before": value,
        "after": None,
        "uncertainty": error,
        "source": item["source"],
        "state": "BLOCKED",
        "reason": "missing trace, bounds or absolute uncertainty in output units",
        "release": False,
    }
    if item["status"] == "CONFLICT":
        return dict(out, state="INFEASIBLE", reason="disjoint limits")
    if (
        not item["window"]
        or not number(value)
        or not number(error)
        or error < 0
        or len(item["source"]) < 3
    ):
        return out
    lo, hi = item["window"]
    if item["metric"] not in {"peak", "ramp"}:
        lo = max(0, lo)
    if item["metric"] == "oxygen":
        hi = min(1000000, hi)
    a, b = lo + error, hi - error
    if a > b:
        return dict(out, state="INFEASIBLE", reason="uncertainty exceeds window")
    proposed = min(max(value, a), b)
    return dict(
        out,
        state="INSIDE" if value == proposed else "OUTSIDE",
        after=proposed,
        band=[a, b],
        delta=proposed - value,
        reason="target response only, verify by trial",
    )


def select_run(packet, zones):
    """Rank observed trials, never derive board temperature from setpoints."""
    p = packet.get("profile", {})
    out = {
        "state": "BLOCKED",
        "reason": "no compatible measured trial",
        "release": False,
        "zones": zones,
    }
    if (
        zones not in (8, 10, 12)
        or p.get("zones") != zones
        or p.get("channel") != "TC-board"
    ):
        return out
    runs = packet.get("trials", [])
    if not isinstance(runs, list) or len(runs) > 256:
        raise ValueError("trial count")
    valid = []
    for r in runs:
        if (
            not isinstance(r, dict)
            or r.get("zones") != zones
            or r.get("channel") != "TC-board"
            or not present(r.get("source"))
        ):
            continue
        if not all(
            present(p.get(k)) and p[k] == r.get(k)
            for k in ("material", "equipment", "batch")
        ):
            continue
        settings = r.get("settings_C")
        if (
            not isinstance(settings, list)
            or len(settings) != zones
            or not all(map(number, settings))
        ):
            continue
        rows = thermal(
            zones,
            r.get("samples"),
            p.get("liquidus"),
            r["channel"],
            r["source"],
            packet.get("limits", {}),
        )
        checked = [
            candidate(x, packet.get("uncertainty", {}).get(k)) for k, x in rows.items()
        ]
        if all(x["state"] == "INSIDE" for x in checked):
            margin = min(
                min(x["before"] - x["band"][0], x["band"][1] - x["before"])
                / max(1e-12, x["band"][1] - x["band"][0])
                for x in checked
            )
            valid.append(
                {
                    "min_relative_margin": margin,
                    "measured": checked,
                    "settings_C": settings,
                    "source": r["source"],
                }
            )
    return (
        dict(
            out,
            state="CANDIDATE",
            reason="largest minimum normalized margin",
            **max(valid, key=lambda t: t["min_relative_margin"]),
        )
        if valid
        else out
    )


def constrain(c, bindings, resolution=None, nominal=()):
    if not bindings:
        return c
    c = dict(c, requests=bindings)
    if "band" not in c:
        return c
    if c["state"] == "BLOCKED":
        return c
    grid = resolution is not None
    if (
        (grid and (not number(resolution) or not 1e-9 <= resolution <= 1e9))
        or not grid
        and any(
            t["strict"]
            or (t["role"] in ("upper", "lower") and t["source"] not in nominal)
            for t in bindings
        )
    ):
        return dict(
            c,
            state="BLOCKED",
            after=None,
            delta=None,
            reason="measurement resolution required",
        )

    def dec(n):
        return Decimal(str(n))

    q = dec(resolution) if grid else Decimal(1)

    def lattice(x, mode):
        return (x / q).to_integral_value(rounding=mode) * q

    a, b = map(dec, c["band"])
    if grid:
        a, b = lattice(a, ROUND_CEILING), lattice(b, ROUND_FLOOR)
        c["resolution"] = resolution
    # R9 上限/下限 explicitly name a nominal limit. All measurement
    # comparisons require a grid, even when the endpoint is inclusive.
    u = dec(c["uncertainty"]) if grid else 0
    target = None
    role = None
    for req in bindings:
        x = dec(req["value"])
        if req["role"] == "upper":
            x -= u
            if grid:
                x = (
                    lattice(x, ROUND_CEILING) - q
                    if req["strict"]
                    else lattice(x, ROUND_FLOOR)
                )
            b = min(b, x)
        elif req["role"] == "lower":
            x += u
            if grid:
                x = (
                    lattice(x, ROUND_FLOOR) + q
                    if req["strict"]
                    else lattice(x, ROUND_CEILING)
                )
            a = max(a, x)
        elif req["role"] in ("target", "setting"):
            target = x
            role = req["role"]
    c.update(feasible=[float(a), float(b)] if a <= b else None, after=None, delta=None)
    if (
        a > b
        or target is not None
        and (not a <= target <= b or grid and target % q != 0)
    ):
        return dict(c, state="INFEASIBLE", reason="hard request outside safe band")
    if all(t["role"] == "observation" for t in bindings):
        return dict(
            c, state="OBSERVED", reason="unverified observation; trace unchanged"
        )
    before = dec(c["before"])
    if grid:
        before = lattice(before, ROUND_HALF_EVEN)
    y = float(target if target is not None else min(max(before, a), b))
    return dict(
        c,
        state=role.upper() if role else "LIMIT",
        after=y,
        delta=y - c["before"],
        reason="request checked; not production settings",
    )


def optimize_packet(packet, plan):
    from integration.joint import process_rows
    from integration.planner import bind

    goals = plan["goals"]
    if plan.get("action", "plan") != "plan":
        raise ValueError("unresolved")
    bound = {}
    flattened = {}
    for r in plan.get("bindings", []):
        k = r["quantity"]
        if (
            r["role"] not in ("target", "setting", "observation", "upper", "lower")
            or not number(r["value"])
            or bind(k, r["value"], r["role"], r["source"], r["strict"]) != r
            or r["process"] not in goals
        ):
            raise ValueError("scope")
        if k not in flattened or r["role"] in ("target", "setting"):
            flattened[k] = r["value"]
        bound.setdefault({"oxygen_ppm": "oxygen"}.get(k, k), []).append(r)
    if flattened != plan["params"] or {
        r["quantity"]: r["unit"] for r in plan.get("bindings", [])
    } != plan.get("units", {}):
        raise ValueError("binding mismatch")
    requested = plan["params"].get("zones")
    interest = {m for g in goals for m in GROUPS.get(g, [])}
    measured = process_rows(packet)
    checks = []
    for x in measured:
        k = x["metric"]
        if k not in interest:
            continue
        c = candidate(x, packet.get("uncertainty", {}).get(k))
        if k in GROUPS["reflow"] and x.get("zones") != requested:
            c = dict(
                c,
                state="BLOCKED",
                after=None,
                delta=None,
                reason="zone mismatch or missing curve",
            )
        checks.append(
            constrain(
                c,
                bound.get(k),
                packet.get("resolution", {}).get(k),
                plan.get("nominal_limits", ()),
            )
        )
    for k in ("purity_pct", "foil_mm"):
        if k in bound or (k == "purity_pct" and "purity" in goals):
            checks.append(
                {
                    "metric": k,
                    "unit": "%" if k == "purity_pct" else "mm",
                    "before": packet.get("foil", {}).get("thickness")
                    if k == "foil_mm"
                    else None,
                    "after": None,
                    "requests": bound.get(k, []),
                    "state": "BLOCKED",
                    "reason": "independent validated limits required",
                    "release": False,
                }
            )
    selection = select_run(packet, requested) if requested else None
    return {
        "checked": checks,
        "thermal": selection,
        "complete": bool(checks)
        and all(
            c["state"] in {"INSIDE", "OUTSIDE", "TARGET", "SETTING", "LIMIT"}
            for c in checks
        )
        and (not selection or selection["state"] == "CANDIDATE"),
        "release": False,
    }
