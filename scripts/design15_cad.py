"""Generate the raised seat and two common shoes, then independently read all STEPs."""

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from integration.design9 import read, require
from integration.design15_fixture import solve
from scripts.design9 import recheck
from scripts.fixture11 import lower_face


def write_step(layers, path):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from shapely.geometry.polygon import orient

    def boundary(line, z):
        wire = BRepBuilderAPI_MakePolygon()
        for x, y in line.coords[:-1]:
            wire.Add(gp_Pnt(x, y, z))
        wire.Close()
        require(wire.IsDone(), "wire failed")
        return wire.Wire()

    require(not path.exists(), "use a new output location")
    result = None
    for polygon, z, depth in layers:
        shape = orient(polygon, sign=1)
        face = BRepBuilderAPI_MakeFace(boundary(shape.exterior, z))
        for ring in shape.interiors:
            face.Add(boundary(ring, z))
        require(
            face.IsDone() and BRepCheck_Analyzer(face.Face()).IsValid(), "invalid face"
        )
        piece = BRepPrimAPI_MakePrism(face.Face(), gp_Vec(0, 0, depth)).Shape()
        if result is None:
            result = piece
        else:
            op = BRepAlgoAPI_Fuse(result, piece)
            require(op.IsDone(), "fusion failed")
            op.SimplifyResult()
            result = op.Shape()
    require(BRepCheck_Analyzer(result).IsValid(), "invalid solid")
    writer = STEPControl_Writer()
    require(
        writer.Transfer(result, STEPControl_AsIs) == IFSelect_RetDone
        and writer.Write(str(path)) == IFSelect_RetDone,
        "STEP write",
    )


def run(folder, generate=False):
    started = time.perf_counter()
    source = read(ROOT / "samples/r9/design/geometry.json")
    native = read(ROOT / "evidence/r10/native10.json")
    study = read(ROOT / "samples/r12/design/tolerances.json")
    report = {
        "status": "HOLD",
        "release": False,
        "source": source["sha256"],
        "physical_test": False,
        "instances": {},
    }
    files = set()
    for kind in ("reflow", "wave"):
        cfg = read(folder / f"{kind}.json")
        groups, probe = solve(source, native, study, cfg, kind)
        require(groups is not None, "no geometric candidate")
        audit = {}
        for name, layers in zip(
            [kind + "-body", "shoe-a", "shoe-b"], groups, strict=True
        ):
            target = folder / name
            if generate and name not in files:
                write_step(layers, target.with_suffix(".step"))
            files.add(name)
            data = recheck(layers, target, "step")
            if name.endswith("-body"):
                data["underside"] = lower_face(target, "step", layers[0][0])
            audit[name] = data
        report["instances"][kind] = {"probe": probe, "step": audit}
    return dict(report, unique_files=len(files), seconds=time.perf_counter() - started)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=Path("samples/r15/design"))
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("--evidence", type=Path)
    opts = parser.parse_args()
    result = run(opts.folder, opts.generate)
    raw = json.dumps(result, indent=2, ensure_ascii=False)
    if opts.evidence:
        with opts.evidence.open("x", encoding="utf8", newline="\n") as out:
            print(raw, file=out)
    else:
        print(raw)
