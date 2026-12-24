"""Independent synthetic envelopes and editable geometry comparison. No manufacturing authority."""

import argparse
import json
import sys
from fractions import Fraction
from itertools import combinations
from pathlib import Path
from random import Random
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.design9 import read, require
from integration.fixture11 import margins, motion
from integration.joint import process_rows
from integration.paste10 import verify
from integration.process11 import _min_max_ramp, audit


def benchmark():
    rng = Random(1108)
    xy = [(Fraction(t), Fraction(rng.randrange(1000, 2601), 10)) for t in range(400)]
    u = Fraction(1)
    start = perf_counter()
    oracle = max((b - a - 2 * u) / (s - t) for (t, a), (s, b) in combinations(xy, 2))
    ref_time = perf_counter() - start
    start = perf_counter()
    result = _min_max_ramp(xy, u)
    query_time = perf_counter() - start
    require(result == oracle, "ramp bound differs")
    return {
        "samples": len(xy),
        "pairs": len(xy) * (len(xy) - 1) // 2,
        "exact_bound_C_per_s": str(oracle),
        "all_pairs_seconds": ref_time,
        "hull_seconds": query_time,
    }


def review():
    packet = read("samples/r11/process.json")
    current = audit(packet)
    old = {x["metric"]: x["status"] for x in process_rows(packet)}
    for row in current["rows"]:
        row["nominal_R10"] = old[row["metric"]]
    study = read("samples/r11/fixture/study.json")
    src = read("samples/r9/design/geometry.json")
    cfg = read("samples/r10/design/parameters.json")
    result = {
        "input": "samples/r11/process.json",
        "synthetic": current,
        "ramp_benchmark": benchmark(),
        "geometric": {},
        "release": False,
    }
    for kind in ["wave", "reflow"]:
        settings = (
            cfg
            if kind == "reflow"
            else cfg | {"oversize_mm": study["wave_oversize_mm"]}
        )
        groups, report = margins(src, settings, kind, study["cut_edge_error_mm"])
        obstacles = [
            [120, 35, 6, 122, 37, 8],
            [114, 36, 6.2, 115, 37, 7],
            [114, 33.4, 9, 115, 33.6, 9.2],
        ]
        report["assumed_obstacles_mm"] = obstacles
        report["contacts"] = motion(groups, settings, obstacles)
        require(
            {x["obstacle"] for x in report["contacts"]} == {1, 2}, "dynamic contact"
        )
        result["geometric"][kind] = report
    native = read("evidence/r10/native10.json")
    for face in "FB":
        text = Path(f"samples/r10/design/paste-{face}.svg").read_text("utf8")
        report = verify(text, face, src, cfg, native)
        t = cfg["foil_mm"]
        et = packet["foil"]["thickness_error_mm"]
        er = packet["foil"]["position_error_mm"]
        records = report.pop("rows")
        report["study"] = (
            "Nominal openings, synthetic thickness/XY errors only. No transfer-efficiency or material qualification."
        )
        report["foil_mm"] = [t - et, t + et]
        report["aperture_shift_radius_mm"] = er
        report["worst_min_area_ratio"] = min(
            r["area_ratio"] * t / (t + et) for r in records
        )
        report["volume_range_mm3"] = [
            min(r["area_mm2"] * (t - et) for r in records),
            max(r["area_mm2"] * (t + et) for r in records),
        ]
        report["worst_min_bridge_mm"] = report["bridge_mm"] - 2 * er
        require(
            report["worst_min_bridge_mm"] >= cfg["bridge_mm"],
            "assumed bridge violation",
        )
        result["geometric"][face] = report
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--packet", type=Path, help="local operator JSON, no machine control"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            audit(read(args.packet)) if args.packet else review(),
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
    )
