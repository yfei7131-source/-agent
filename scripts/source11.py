"""Offline, digest-pinned CAM conflict check. No origin fitting and no cross-board join."""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from integration import cam, native
from integration.session import identify


def compare(raw, files):
    name, rev, variant = identify(raw)
    if name != "Sofle" or variant != "v1":
        raise ValueError("wrong board")
    spec = json.loads((ROOT / "evidence/r11/sources.json").read_bytes())["files"]
    content = {}
    for ext in ("gtl", "gbl", "gm1", "drl"):
        [item] = [
            x for x in spec if x["version"] == rev and x["path"].endswith("." + ext)
        ]
        b = files[item["blob"]]
        if hashlib.sha256(b).hexdigest() != item["sha256"]:
            raise ValueError("CAM digest")
        content[ext] = b.decode()
    board = native.parse(raw)
    hits = cam.drill(content["drl"])
    matching = cam.compare_holes(
        [(*p["xy"], p["drill"][0], p["drill"][-1]) for p in board["holes"]], hits
    )
    edge = cam.compare_profile(content["gm1"], board["outline"])
    layers = {}
    for ext, layer, face in [("gtl", "F.Cu", "Top"), ("gbl", "B.Cu", "Bot")]:
        text = content[ext]
        if (
            "TF.FileFunction,Copper" not in text
            or ("," + face) not in text
            or "TF.SameCoordinates,Original" not in text
        ):
            raise ValueError("layer / origin")

        # Quantized flash centres are diagnostic only: vias and custom pads can differ.
        def coords(rows):
            return Counter((round(x, 6), round(y, 6)) for x, y in rows)

        flashes = coords(cam.flashes(text))
        pads = coords(
            p["xy"]
            for p in board["pads"]
            if layer in p["layers"] or "*.Cu" in p["layers"]
        )
        layers[layer] = {
            "pads": pads.total(),
            "flashes": flashes.total(),
            "same_center": (pads & flashes).total(),
        }
    mismatch = bool(
        matching["miss"]
        or matching["extra"]
        or edge["matched"] != edge["board"]
        or edge["curves_excluded"]
        or edge["lines"] != edge["matched"]
    )
    return {
        "board": name,
        "version": rev,
        "variant": variant,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "drill": matching,
        "profile": edge,
        "layers": layers,
        "precision_mm": 0.001,
        "missing": ["controlled BOM", "placement", "physical stencil", "signed ECN"],
        "status": "REJECT_CAM" if mismatch else "INCOMPLETE",
        "release": False,
    }


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    spec = json.loads((ROOT / "evidence/r11/sources.json").read_bytes())["files"]
    files = {}
    for src in spec:
        b = (folder / src["blob"]).read_bytes()
        assert len(b) == src["bytes"] and hashlib.sha256(b).hexdigest() == src["sha256"]
        files[src["blob"]] = b
    home = Path(sys.argv[2])
    measured = compare((home / "Sofle.kicad_pcb").read_bytes(), files)
    try:
        compare((home / "prior.kicad_pcb").read_bytes(), files)
    except ValueError:
        measured["wrong_version_rejected"] = True
    else:
        raise AssertionError("mixed revisions")
    assert measured["status"] == "REJECT_CAM"
    print(json.dumps(measured))
