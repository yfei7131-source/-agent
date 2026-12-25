"""python -B scripts/fixture11.py [--generate] in the optional isolated OCCT environment."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.design9 import read, require
from integration.fixture11 import margins
from scripts.design9 import recheck, solid

out = Path("samples/r11/fixture")
old = Path("samples/r10/design")


def lower_face(name, ext, expected):
    """Rebuild the actual plate underside from independent OCCT boundary traversal."""
    from OCP.BRep import BRep_Builder, BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
    from OCP.GeomAbs import GeomAbs_Line
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_WIRE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS, TopoDS_Shape
    from shapely import Polygon

    path = str(name.with_suffix("." + ext))
    if ext == "step":
        reader = STEPControl_Reader()
        require(
            reader.ReadFile(path) == IFSelect_RetDone and reader.TransferRoots() == 1,
            "STEP",
        )
        body = reader.OneShape()
    else:
        body = TopoDS_Shape()
        require(BRepTools.Read_s(body, path, BRep_Builder()), "BREP")
    wire = TopExp_Explorer(body, TopAbs_WIRE)
    rings = []
    while wire.More():
        walk = BRepTools_WireExplorer(TopoDS.Wire(wire.Current()))
        ring = []
        while walk.More():
            vertex = BRep_Tool.Pnt_s(walk.CurrentVertex())
            if abs(vertex.Z()) > 1e-7:
                ring = []
                break
            require(
                BRepAdaptor_Curve(walk.Current()).GetType() == GeomAbs_Line,
                "curved edge",
            )
            ring.append((vertex.X(), vertex.Y()))
            walk.Next()
        if ring:
            rings.append(ring)
        wire.Next()
    rings.sort(key=lambda r: Polygon(r).area, reverse=True)
    require(len(rings) == 1 + len(expected.interiors), "underside boundary count")
    actual = Polygon(rings[0], rings[1:])
    require(actual.is_valid, "invalid underside")
    delta = actual.symmetric_difference(expected).area
    error = actual.boundary.hausdorff_distance(expected.boundary)
    require(delta < 1e-5 and error < 1e-6, "port drift")
    return {
        "holes": len(rings) - 1,
        "symmetric_difference_mm2": delta,
        "contour_delta_mm": error,
    }


def run(generate=False):
    study = read(out / "study.json")
    cfg = read(old / "parameters.json")
    src = read("samples/r9/design/geometry.json")
    require(study["revision"] == "Sofle " + src["sha256"], "source mismatch")
    edge = study["cut_edge_error_mm"]
    result = {
        "scope": "Sofle geometry. Material, temperatures, placement and cut errors assumed. HOLD.",
        "release": False,
    }
    for kind in ("wave", "reflow"):
        groups, ref = margins(src, cfg, kind, edge)
        cases = []
        if kind == "wave":
            for mm in study["test_alternatives_mm"]:
                _, case = margins(src, cfg | {"oversize_mm": mm}, kind, edge)
                cases.append(case)
            best = max(
                (c for c in cases if c["constraints_met"]),
                key=lambda c: min(c["min_reserve_mm"].values()),
            )
            require(
                best["oversize_mm"] == study["wave_oversize_mm"],
                "selected variant is not maximin",
            )
            groups, selected = margins(
                src, cfg | {"oversize_mm": best["oversize_mm"]}, kind, edge
            )
        else:
            selected = ref
        require(selected["constraints_met"], "insufficient tolerance reserve")
        result[kind] = {
            "before": ref,
            "variants": cases,
            "selected": selected,
            "reread": {},
        }
        for tag, layers in zip(["body", "shoe-a", "shoe-b"], groups, strict=True):
            changed = kind == "wave" and tag == "body"
            name = (out if changed else old) / (kind + "-" + tag)
            if generate and changed:
                require(
                    all(
                        not name.with_suffix("." + ext).exists()
                        for ext in ["step", "brep"]
                    ),
                    "use fresh destination",
                )
                solid(layers, name)
            result[kind]["reread"][str(name.as_posix())] = {
                ext: recheck(layers, name, ext) for ext in ["step", "brep"]
            }
            if tag == "body":
                for ext, entry in result[kind]["reread"][name.as_posix()].items():
                    entry["underside"] = lower_face(name, ext, layers[0][0])
    return result


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("--generate", action="store_true")
    print(json.dumps(run(arg.parse_args().generate), indent=2))
