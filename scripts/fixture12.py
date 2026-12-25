"""Reproduce the optional OCCT comparison. --generate writes only missing design files."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.design9 import read, require
from integration.fixture12 import interference, registration
from scripts.design9 import recheck, solid
from scripts.fixture11 import lower_face


def run(generate=False):
    design = Path("samples/r12/design")
    study = read(design / "tolerances.json")
    source = read("samples/r9/design/geometry.json")
    native = read("evidence/r10/native10.json")
    base = Path("samples/r10/design")
    cfg = read(base / "parameters.json")
    result = {"release": False, "source": study["source"], "basis": study["basis"]}
    for kind in ("wave", "reflow"):
        variants = {}
        chosen = "controlled" if kind == "wave" else "R11"
        for tag, patch in study["variants"].items():
            if kind == "reflow" and tag != chosen:
                continue
            groups, r = registration(source, native, cfg | patch, study, kind)
            variants[tag] = r
            if tag != chosen:
                continue
            require(r["geometric_candidate"], "geometry rejected")
            r["motion"] = interference(groups, cfg | patch, study)
            r["reread"] = {}
            for tag2, layers in zip(["body", "shoe-a", "shoe-b"], groups, strict=True):
                new = kind == "wave" and tag2 == "body"
                name = (design if new else base) / (kind + "-" + tag2)
                if new and generate:
                    require(
                        all(
                            not name.with_suffix("." + fmt).exists()
                            for fmt in ("step", "brep")
                        ),
                        "no overwrite",
                    )
                    solid(layers, name)
                r["reread"][name.as_posix()] = {}
                for fmt in ["step", "brep"]:
                    inspected = recheck(layers, name, fmt)
                    if tag2 == "body":
                        inspected["underside"] = lower_face(name, fmt, layers[0][0])
                    r["reread"][name.as_posix()][fmt] = inspected
        result[kind] = variants
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--generate", action="store_true")
    print(json.dumps(run(parser.parse_args().generate), indent=2))
