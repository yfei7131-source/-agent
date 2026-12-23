"""Optional OCCT backend. Use the isolated scripts/cad9.lock in addition to requirements.lock."""

import json
import math
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from shapely.geometry.polygon import orient

from integration.design9 import fixture, foil, read, require, source
from integration.native import parse


def solid(layers, name):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.BRepTools import BRepTools
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def wire(ring, z):
        poly = BRepBuilderAPI_MakePolygon()
        for x, y in ring.coords[:-1]:
            poly.Add(gp_Pnt(x, y, z))
        poly.Close()
        require(poly.IsDone(), "wire")
        return poly.Wire()

    parts = []
    for polygon, z, depth in layers:
        p = orient(polygon, sign=1.0)
        face = BRepBuilderAPI_MakeFace(wire(p.exterior, z))
        for hole in p.interiors:
            face.Add(wire(hole, z))
        require(face.IsDone() and BRepCheck_Analyzer(face.Face()).IsValid(), "face")
        parts.append(BRepPrimAPI_MakePrism(face.Face(), gp_Vec(0, 0, depth)).Shape())
    op = BRepAlgoAPI_Fuse(*parts)
    op.SimplifyResult()
    body = op.Shape()
    require(op.IsDone() and BRepCheck_Analyzer(body).IsValid(), "fuse")
    BRepTools.Write_s(body, str(name.with_suffix(".brep")))
    writer = STEPControl_Writer()
    require(
        writer.Transfer(body, STEPControl_AsIs) == IFSelect_RetDone
        and writer.Write(str(name.with_suffix(".step"))) == IFSelect_RetDone,
        "STEP export",
    )


def recheck(layers, name, ext="step"):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.BRepGProp import BRepGProp
    from OCP.gp import gp_Pnt
    from OCP.GProp import GProp_GProps
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_IN, TopAbs_OUT, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer

    if ext == "brep":
        from OCP.BRep import BRep_Builder
        from OCP.BRepTools import BRepTools
        from OCP.TopoDS import TopoDS_Shape

        shape = TopoDS_Shape()
        require(
            BRepTools.Read_s(shape, str(name.with_suffix(".brep")), BRep_Builder()),
            "BREP import",
        )
    else:
        reader = STEPControl_Reader()
        require(
            reader.ReadFile(str(name.with_suffix(".step"))) == IFSelect_RetDone
            and reader.TransferRoots() == 1,
            "STEP import",
        )
        shape = reader.OneShape()
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    require(exp.More() and BRepCheck_Analyzer(shape).IsValid(), "invalid solid")
    body = exp.Current()
    exp.Next()
    require(not exp.More(), "islands")
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    expected = sum(p.area * h for p, z, h in layers)
    require(math.isclose(props.Mass(), expected, abs_tol=1e-5, rel_tol=1e-9), "volume")
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, b, False, False)
    from shapely import union_all

    x, y, m, n = union_all([p for p, _, _ in layers]).bounds
    error = max(
        abs(a - v)
        for a, v in zip(
            (
                b.GetXMin(),
                b.GetYMin(),
                b.GetZMin(),
                b.GetXMax(),
                b.GetYMax(),
                b.GetZMax(),
            ),
            (
                x,
                y,
                min(z for _, z, _ in layers),
                m,
                n,
                max(z + h for _, z, h in layers),
            ),
            strict=True,
        )
    )
    require(error < 1e-5, "dimensions")
    classifier = BRepClass3d_SolidClassifier(body)
    probes = 0
    from shapely import Polygon

    for p, z, h in layers:
        for point, inside in [(p.representative_point(), True)] + [
            (Polygon(r).representative_point(), False) for r in p.interiors
        ]:
            classifier.Perform(gp_Pnt(point.x, point.y, z + h / 2), 1e-7)
            require(
                classifier.State() == (TopAbs_IN if inside else TopAbs_OUT),
                "section mismatch",
            )
            probes += 1
    return {
        "solids": 1,
        "valid": True,
        "volume_mm3": props.Mass(),
        "expected_mm3": expected,
        "bounds_mm": (
            b.GetXMin(),
            b.GetYMin(),
            b.GetZMin(),
            b.GetXMax(),
            b.GetYMax(),
            b.GetZMax(),
        ),
        "max_error_mm": error,
        "section_points": probes,
    }


def generate(inputs, out, config, check_only=False):
    start = time.monotonic()
    s = read(inputs) if inputs.suffix == ".json" else source(parse(inputs.read_bytes()))
    require(
        s["sha256"]
        == "e182fe56e0d8a300908f46d42a3334f43f9d56d20955b949ca31b7518b6f7a24",
        "registered study only",
    )
    out.mkdir(exist_ok=True, parents=True)
    cfg = read(config)
    report = {
        "author": "Josef Adamcik, SofleKeyboard, MIT. See NOTICE.txt",
        "source": s["sha256"],
        "release": False,
        "unit": "mm",
        "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }

    def write(path, item):
        (out / path).write_bytes((json.dumps(item, indent=1) + "\n").encode())

    if not check_only:
        write("geometry.json", s)
    for side in ("F", "B"):
        svg, result = foil(s, cfg, side)
        path = out / ("paste-" + side + ".svg")
        if not check_only:
            path.write_bytes(svg.encode())
        require(path.read_bytes() == svg.encode(), "vector mismatch")
        if not check_only:
            write("audit-" + side + ".json", result)
        report[side] = {
            "count": result["count"],
            "rejected": len(result["rejected"]),
            "min_bridge": result["min_bridge"],
        }
    for kind in ("wave", "reflow"):
        layers, meta = fixture(s, cfg, kind)
        if not check_only:
            solid(layers, out / kind)
        report[kind] = dict(meta, **recheck(layers, out / kind))
    report["seconds"] = time.monotonic() - start
    print(json.dumps(report, indent=1))
    if not check_only:
        write("readback.json", report)


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser()
    cli.add_argument("input", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument(
        "--params", type=Path, default=root / "samples/r9/design/parameters.json"
    )
    cli.add_argument("--check-only", action="store_true")
    args = cli.parse_args()
    generate(args.input, args.output, args.params, args.check_only)
