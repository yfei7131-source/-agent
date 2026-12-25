"""Fixed MIT reference boards only. Materialize raw board in ignored runtime for pcbnew."""

import hashlib
import json
import sys
from pathlib import Path

import pcbnew as pc
from eda_reference import xy

root = Path(__file__).resolve().parents[1]
for k, r in json.loads((root / "evidence/r7/eye.json").read_bytes()).items():
    obj = r["files"]["FourThirdsEye.kicad_pcb"]
    data = (Path(sys.argv[1]) / obj["blob"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == obj["sha256"]
    path = root / "runtime" / (k + ".kicad_pcb")
    path.write_bytes(data)
    b = pc.LoadBoard(str(path))
    parts = {}
    holes = []
    pads = 0
    for fp in b.GetFootprints():
        ref = fp.GetReference()
        if ref in parts:
            raise ValueError("duplicate footprint")
        parts[ref] = [
            *xy(fp.GetPosition()),
            fp.GetOrientationDegrees(),
            "bottom" if fp.IsFlipped() else "top",
            str(fp.GetFPID().GetLibItemName()),
        ]
        for pad in fp.Pads():
            pads += 1
            if pad.GetDrillSize().x:
                holes.append([*xy(pad.GetPosition()), *xy(pad.GetDrillSize())])
    for via in b.GetTracks():
        if isinstance(via, pc.PCB_VIA):
            d = pc.ToMM(via.GetDrillValue())
            holes.append([*xy(via.GetPosition()), d, d])
    out = {
        "sha256": obj["sha256"],
        "parts": parts,
        "pads": pads,
        "holes": holes,
        "layers": b.GetCopperLayerCount(),
        "tool": pc.GetBuildVersion(),
    }
    (root / "runtime" / (k + ".eda.json")).write_text(json.dumps(out))
    print(k, len(parts), pads, len(holes))
