"""Offline R15 cross-check. All process windows are synthetic. No production output."""

import argparse
import csv
import json
import sys
import time
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from integration.design9 import read, require, source
from integration.design15 import SAMPLE_SCOPE
from integration.design15_fixture import solve
from integration.design15_process import analyze
from integration.design15_stencil import annotate, independent, layout, select
from integration.native import parse
from integration.process12 import audit
from integration.session import CONTROL

FOLDER = ROOT / "samples/r15/design"


def chamber(demo, zones):
    p = deepcopy(demo)
    profile = p["profile"]
    for channel in [profile, *profile["others"]]:
        channel["zones"] = zones
    chain = profile["chain"]
    base = chain["sections"]
    chain["sections"] = [deepcopy(base[i % len(base)]) for i in range(zones)]
    return p


def variants(p):
    yield "feasible", "INSIDE", p
    for field in ("line_force", "oxygen", "spi_area"):
        trial = deepcopy(p)
        limits = trial["limits"][field]
        limits[1][1:] = [limits[0][2] + 1, limits[0][2] + 2]
        yield field + "_conflict", "INFEASIBLE", trial
        trial = deepcopy(p)
        trial.pop(field)
        yield field + "_missing", "BLOCKED", trial
    trial = deepcopy(p)
    trial["profile"]["chain"]["sections"][0]["dwell"] = [8, 9]
    yield "conveyor_conflict", "INFEASIBLE", trial
    trial = deepcopy(p)
    trial["profile"].pop("chain")
    yield "conveyor_missing", "BLOCKED", trial
    trial = deepcopy(p)
    trial["profile"]["chain"]["speed"] = 9.1
    yield "conveyor_closed_lower", "INSIDE", trial
    trial = deepcopy(p)
    trial["line_force"]["value"] = 0.4775
    yield "impulse_closed_upper", "INSIDE", trial
    trial = deepcopy(p)
    trial["oxygen"]["samples"][1][1] = 349
    yield "oxygen_closed_upper", "INSIDE", trial
    trial = deepcopy(p)
    trial["spi_volume"]["value"] = 0.0084
    trial["spi_height"]["value"] = 0.105
    trial["raw_uncertainty"].update(spi_volume=0, spi_height=0)
    yield "spi_closed_upper", "INSIDE", trial
    trial = deepcopy(p)
    trial["profile"]["others"][0]["samples"][2][1] = 270
    yield "tc_disagreement", "OUTSIDE", trial
    trial = deepcopy(p)
    trial["spi_height"]["value"] = 0.103
    yield "spi_conservation", "INFEASIBLE", trial
    trial = deepcopy(p)
    trial["oxygen"]["samples"][1][1] = 400
    yield "oxygen_pulse", "OUTSIDE", trial
    trial = deepcopy(p)
    trial["oxygen"]["run"][0] = "other-lot"
    yield "mixed_lot", "BLOCKED", trial
    trial = deepcopy(p)
    trial["profile"]["chain"]["sections"][0]["length"] = 38
    trial["profile"]["chain"]["speed"] = 9.1
    yield "late_exit", "BLOCKED" if p["profile"]["zones"] == 12 else "OUTSIDE", trial
    trial = deepcopy(p)
    trial["profile"]["chain"]["sections"][0]["dwell"] = [2, 3]
    trial["profile"]["chain"]["speed"] = 9.1
    yield "dwell_violation", "OUTSIDE", trial


def process_study(demo):
    records = {}
    bind = {"scope": SAMPLE_SCOPE, "digest": CONTROL}
    for zones in (8, 10, 12):
        p = chamber(demo, zones)
        result = {}
        original = audit(p, **bind)
        for case, expected, trial in variants(p):
            before = deepcopy(trial)
            linked = analyze(trial, **bind)
            require(before == trial, "measurement changed")
            require(
                expected == linked["state"],
                f"{zones} {case} {linked['state']} expected {expected}",
            )
            if case == "conveyor_conflict":
                require(original == audit(trial, **bind), "legacy baseline changed")
            result[case] = {
                "expected": expected,
                "actual": linked["state"],
                "chain": linked["chain"]["state"],
                "red": case == "conveyor_conflict",
                "observations_sha256": sha256(
                    json.dumps(trial, sort_keys=True).encode()
                ).hexdigest(),
            }
        records[zones] = {"cases": result, "reference": analyze(p, **bind)}
    return records


def artifacts(folder, generate):
    src = read(ROOT / "samples/r9/design/geometry.json")
    native = read(ROOT / "evidence/r10/native10.json")
    study = read(ROOT / "samples/r12/design/tolerances.json")
    cfg = read(folder / "stencil.json")
    rows, docs, old = layout(ROOT, src, native, study)
    metrics = select(rows, cfg, study, old)
    t = metrics["foil_mm"]
    require(t is not None, "no candidate foil")
    result = {"foil": metrics, "sides": {}, "sha256": src["sha256"]}
    for face in "FB":
        svg = folder / f"stencil-{face}.svg"
        payload = annotate(docs[face], rows, face, t)
        if generate:
            with svg.open("xb") as out:
                out.write(payload)
        require(svg.read_bytes() == payload, "stale SVG")
        result["sides"][face] = independent(
            svg.read_bytes(), face, rows, study, metrics
        )
    require(
        abs(
            sum(x["volume_mm3"] for x in result["sides"].values())
            - metrics["volume_mm3"]
        )
        < 1e-8,
        "sum volume mismatch",
    )
    csv_file = folder / "openings.csv"
    data = []
    error = metrics["thickness_error_mm"]
    for p in rows:
        item = {k: p[k] for k in ("id", "package", "side", "ref", "shape", "changed")}
        item.update(
            foil_mm=t,
            area_mm2=p["area"],
            perimeter_mm=p["perimeter"],
            ratio_low=p["area"] / ((t + error) * p["perimeter"]),
            volume_mm3=p["area"] * t,
            minimum_mm3=p["area"] * (t - error),
            maximum_mm3=p["area"] * (t + error),
            bridge_mm=p["bridge_mm"],
            margin_mm=p["margin_mm"],
            board=src["sha256"],
            status="HOLD",
        )
        data.append(
            {
                k: f"{v:.10f}" if isinstance(v, float) else str(v)
                for k, v in item.items()
            }
        )
    if generate:
        with csv_file.open("x", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=list(data[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
    with csv_file.open(newline="", encoding="utf8") as stored:
        require(list(csv.DictReader(stored)) == data, "CSV fields")
    names = [
        "process.json",
        "stencil.json",
        "reflow.json",
        "wave.json",
        "stencil-F.svg",
        "stencil-B.svg",
        "openings.csv",
        "reflow-body.step",
        "wave-body.step",
        "shoe-a.step",
        "shoe-b.step",
    ]
    assets = {name: sha256((folder / name).read_bytes()).hexdigest() for name in names}
    manifest = folder / "assets.json"
    if generate:
        with manifest.open("x", encoding="utf8", newline="\n") as out:
            print(json.dumps(assets, indent=2), file=out)
    require(read(manifest) == assets, "asset integrity")
    result["negative"] = {}
    for kind in ("reflow", "wave"):
        cfg = read(folder / f"{kind}.json")
        groups, ev = solve(src, native, study, cfg | {"bottom_height_mm": 3.0}, kind)
        require(groups is None and ev["selected"] is None, "infeasible rise accepted")
        result["negative"][kind] = ev["candidates"]
    return result


def paired(boards):
    if boards is None:
        return {"tested": False, "required": "authorized MIT Sofle revisions"}
    ref = read(ROOT / "samples/r9/design/geometry.json")
    results = {}
    for stem in ("prior", "Sofle"):
        observed = source(parse((boards / f"{stem}.kicad_pcb").read_bytes()))
        digest = read(ROOT / "evidence/r6/boards.json")[stem]["sha256"]
        require(observed["sha256"] == digest, "board revision")
        same = [k for k, v in observed.items() if v == ref[k] and k != "sha256"]
        require(len(same) == len(ref) - 1, "changed geometric field")
        results[stem] = {
            "digest": digest,
            "equal_fields": same,
            "pads": len(observed["pads"]),
            "joints": len(observed["joint_xy"]),
            "same_revision": digest == ref["sha256"],
        }
    return {"tested": True, "boards": results}


def run(folder, boards, generate):
    start = time.perf_counter()
    samples = process_study(read(folder / "process.json"))
    result = {
        "geometric_study": artifacts(folder, generate),
        "synthetic": samples,
        "paired": paired(boards),
        "release": False,
        "status": "HOLD",
        "seconds": time.perf_counter() - start,
    }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=FOLDER)
    parser.add_argument("--boards", type=Path)
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("--evidence", type=Path)
    opts = parser.parse_args()
    raw = json.dumps(
        run(opts.folder, opts.boards, opts.generate), indent=2, ensure_ascii=False
    )
    if opts.evidence:
        with opts.evidence.open("x", encoding="utf8", newline="\n") as out:
            print(raw, file=out)
    else:
        print(raw)
