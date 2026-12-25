"""Same-input deterministic comparisons. No field evidence or manufacturing authority."""

import hashlib
import json
import sys
import time
import tracemalloc
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
import asyncio

from integration.adjudication import ledger
from integration.joint import Joint
from integration.kit import pair
from integration.optimize import candidate
from integration.planner import interpret
from integration.process import UNITS, assess
from integration.registration import BoardID, bundle
from integration.run7 import case
from integration.tooling import generate, source
from mfg.review import load

results = {}


def measured(tag, method):
    tracemalloc.start()
    t = time.perf_counter()
    result = method()
    elapsed = time.perf_counter() - t
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    results[tag] = {
        "seconds": elapsed,
        "python_peak_bytes": peak,
        "exit": 0,
        "observed": result,
    }


def kits(strict):
    a, b = [load(root / "samples" / k) for k in "AB"]
    e = json.loads((root / "samples/r8/ecn.json").read_bytes())
    if strict:
        res = pair("demo", a, b, e, fixture=True)
        assert res["aligned"]
        return {
            "checks": [r["checks"] for r in res["revisions"]],
            "reversed": pair("demo", b, a, e, fixture=True)["aligned"],
            "field": pair("demo", a, b, e)["aligned"],
        }
    data = [
        bundle("demo", BoardID("demo", "P40", rev, "STD"), d)
        for rev, d in zip("AB", [a, b], strict=True)
    ]
    return {
        "checks": [len(t["checks"]) for t in data],
        "reversed": "N/A",
        "field": "N/A",
    }


def response(tech):
    reports = []
    for k in UNITS:
        for val in [10, 9, 13, None]:
            row = assess(
                k,
                val,
                UNITS[k],
                ["sim-M", 8, 13],
                ["sim-E", 7, 12],
                "sim-T",
                target=100,
            )
            ref = (
                None
                if val is None
                else min(
                    (v for v in range(16) if v - 1 >= 8 and v + 1 <= 12),
                    key=lambda v: abs(v - val),
                )
            )
            if tech == "projection":
                out = candidate(row, 1)["after"]
            elif tech == "enumerate":
                out = ref
            else:
                out = None
            reports.append([k, val, row["status"], out, ref])
    return {
        "records": reports,
        "candidates": sum(r[3] is not None for r in reports),
        "wrong": sum(r[3] is not None and r[3] != r[4] for r in reports),
    }


def designs(verify):
    items = {}
    for k in ["wave", "reflow", "stencil"]:
        for suffix in ("", "-invalid"):
            name = k + suffix
            spec = json.loads((root / f"samples/r8/{name}.json").read_bytes())
            try:
                if verify:
                    svg, m = generate(spec)
                    assert svg == (root / f"samples/r8/{name}.svg").read_bytes()
                    items[name] = dict(m, sha256=hashlib.sha256(svg).hexdigest())
                else:
                    items[name] = source(spec)
            except ValueError as exc:
                assert suffix == "-invalid"
                items[name] = {"rejected": str(exc)}
            assert ("rejected" in items[name]) == bool(suffix)
    return items


async def exercise():
    packet = json.loads((root / "samples/r7/control.json").read_bytes())
    packet["uncertainty"] = {k: 0.001 for k in UNITS}
    s = Joint(
        "demo", (root / "samples/r6/control.kicad_pcb").read_bytes(), packet=packet
    )
    prompt = "分析钢网开口和印刷速度并复核探针可达性及证据"
    rec = await case(s, None, prompt)
    assert rec["state"] == "complete"
    return {
        "step_order": rec["steps"],
        "plan": interpret(prompt),
        "checks": s.extras["process"],
        "ledger": ledger(s.result)["states"],
        "formats": rec["five_field_rows"],
    }


if __name__ == "__main__":
    for method in ("r7", "enumerate", "projection"):
        measured(method, lambda mode=method: response(mode))
    for flag in (False, True):
        measured("dual" if flag else "separate", lambda value=flag: kits(value))
        measured("GEOS" if flag else "analytic", lambda value=flag: designs(value))
    measured("integration", lambda: asyncio.run(exercise()))
    print(
        json.dumps(
            {
                "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "source": "synthetic only",
                "command": "python -B scripts/study8.py",
                "results": results,
            },
            indent=1,
            ensure_ascii=False,
        )
    )
