"""Run using a system Python with licensed pcbnew, against the fixed raw originals."""

import hashlib
import json
import sys
from pathlib import Path

import pcbnew as pc


def xy(pos):
    return [pc.ToMM(pos.x), pc.ToMM(pos.y)]


def extract(path, sha):
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
    b = pc.LoadBoard(str(path))
    pads = []
    for fp in b.GetFootprints():
        for p in fp.Pads():
            pads.append(
                [
                    fp.GetReference(),
                    p.GetNumber(),
                    *xy(p.GetPosition()),
                    *xy(p.GetDrillSize()),
                    p.GetNetname(),
                    *xy(p.GetSize()),
                ]
            )
    tracks = []
    vias = []
    for t in b.GetTracks():
        if isinstance(t, pc.PCB_VIA):
            vias.append(
                [
                    *xy(t.GetPosition()),
                    pc.ToMM(t.GetDrillValue()),
                    pc.ToMM(t.GetWidth(pc.F_Cu)),
                    t.GetNetname(),
                ]
            )
        else:
            tracks.append(
                [
                    *xy(t.GetStart()),
                    *xy(t.GetEnd()),
                    pc.ToMM(t.GetWidth()),
                    b.GetLayerName(t.GetLayer()),
                    t.GetNetname(),
                ]
            )
    return {
        "sha256": sha,
        "tool": pc.GetBuildVersion(),
        "pads": pads,
        "tracks": tracks,
        "vias": vias,
        "copper": b.GetCopperLayerCount(),
        "nets": sorted(str(x) for x in b.GetNetsByName()),
        "profile": [
            [*xy(e.GetStart()), *xy(e.GetEnd())]
            for e in b.GetDrawings()
            if e.GetLayer() == pc.Edge_Cuts
        ],
        "parts": len(b.GetFootprints()),
        "thickness": pc.ToMM(b.GetDesignSettings().GetBoardThickness()),
    }


if __name__ == "__main__":
    base = Path(__file__).resolve().parents[1]
    reg = json.loads((base / "evidence/r6/boards.json").read_bytes())
    out = base / "runtime"
    out.mkdir(exist_ok=True)
    for k in ("prior", "Sofle"):
        r = extract(Path(sys.argv[1]) / (k + ".kicad_pcb"), reg[k]["sha256"])
        (out / (k + ".eda.json")).write_text(json.dumps(r), encoding="utf8")
        print(k, r["tool"], len(r["pads"]), len(r["profile"]), len(r["nets"]))
