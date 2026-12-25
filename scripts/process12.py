"""Reproduce the R12 process and stencil studies without equipment or network access."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.design9 import read, require
from integration.paste12 import certify
from integration.process12 import audit
from integration.session import CONTROL


def run(generate=False):
    design = Path("samples/r12/design")
    study = read(design / "tolerances.json")
    source = read("samples/r9/design/geometry.json")
    native = read("evidence/r10/native10.json")
    base = Path("samples/r10/design")
    cfg = read(base / "parameters.json")
    custom = read(base / "custom.json")
    demo = read(design / "process.json")
    records = {}
    for z in (8, 10, 12):
        for prof in [demo["profile"], *demo["profile"]["others"]]:
            prof["zones"] = z
        report = audit(
            demo, scope=["demo", "DEMO-R6", "control", "synthetic"], digest=CONTROL
        )
        require(
            [r["state"] for r in report["coupled"]]
            == ["OUTSIDE", "OUTSIDE", "OUTSIDE", "INFEASIBLE", "OUTSIDE"],
            "coupled study discrepancy",
        )
        records[z] = report["coupled"]
    masks = {}
    for side in "FB":
        dst = design / f"paste-{side}.svg"
        if generate:
            with dst.open("xb") as out:
                out.write(certify(source, custom, native, cfg, study, side))
        masks[side] = certify(
            source, custom, native, cfg, study, side, observed=dst.read_bytes()
        )
    return {
        "release": False,
        "synthetic": records,
        "Sofle_geometry_only": masks,
        "source": study["source"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--generate", action="store_true")
    print(json.dumps(run(parser.parse_args().generate), indent=2, ensure_ascii=False))
